"""Focused release tests using small temporary Git repositories."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from check_repository import check, check_task_routes, MANIFESTS, REQUIRED_FILES, REPO, SOURCE_ARCHIVE
from prepare_release import check_npm, package_npm, prepare
from package_release import build_release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ugc release test ")
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.root = self.base / "repository with spaces"
        self.root.mkdir()
        self.notes = self.base / "notes.md"
        self.notes.write_text("Synthetic release. Host not checked.\n", encoding="utf-8")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.root), *args], stderr=subprocess.STDOUT
        )

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def fixture(self, version="1.2.3"):
        self.git("init", "--quiet")
        self.git("config", "user.name", "Release Test")
        self.git("config", "user.email", "release@example.invalid")
        for name in REQUIRED_FILES:
            self.write(name, "Fixture\n")
        asset = f"Miliastra-Wonderland-{version}-windows-x64.zip"
        install = f"https://raw.githubusercontent.com/{REPO}/v{version}/install.ps1"
        releases = f"https://github.com/{REPO}/releases"
        self.write(
            "README.md",
            f"**当前版本 `{version}`**\n[ZIP]({releases}/download/v{version}/{asset})\n"
            f"```powershell\nInstall from {install}\n```\n",
        )
        self.write(
            "docs/installation.md",
            f"[Release]({releases}/tag/v{version})\n"
            f"```powershell\nInstall from {install}\n"
            f"Install from {asset}\nRollback -Version 0.1.0\n```\n",
        )
        self.write("CHANGELOG.md", f"# Fixture\n\n## {version}\n")
        for name in MANIFESTS:
            metadata = {"name": "fixture", "version": version}
            if name == "plugin.json":
                metadata["$schema"] = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
            else:
                metadata["skills"] = "./skills/"
            self.write(name, json.dumps(metadata))
        self.write(
            "mcp.json",
            json.dumps(
                {
                    "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
                    "mcpServers": {"fixture": {"type": "stdio", "command": "node"}},
                }
            ),
        )
        self.write("install.ps1", f"param([string]$Version = '{version}')\n")
        self.write(
            "skills/fixture/SKILL.md", "---\nname: fixture\ndescription: Neutral fixture\n---\n"
        )
        self.write("vendor/beyond/node_modules/fixture/index.js", "export const value = 1;\n")
        self.write("runtime/fixture.bin", "neutral binary input\n")
        self.write("references/中文 文件.txt", "Unicode fixture\n")
        self.write(".gitignore", ".venv/\n")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "fixture")
        self.write(".venv/private.txt", "must never be packaged")

    def test_public_regression_references_need_real_test_files_and_methods(self):
        self.fixture()
        self.write(
            "scripts/test_available.py",
            "import unittest\nclass Example(unittest.TestCase):\n    def test_working(self):\n        pass\n",
        )
        registry = {
            "schema": 1,
            "public_checks": {
                "knowledge": {"cases": ["test_available.py::Example.test_working"], "gap": "scope"}
            },
        }
        self.write("scripts/validation-contract.json", json.dumps(registry))
        self.assertEqual(check(self.root), [])

        registry["public_checks"]["knowledge"]["cases"] += [
            "test_available.py::Example.test_missing",
            "test_missing.py::Example.test_case",
            "../test_available.py::Example.test_working",
        ]
        self.write("scripts/validation-contract.json", json.dumps(registry))
        failures = check(self.root)
        self.assertTrue(
            any(
                "missing case test_available.py::Example.test_missing" in error
                for error in failures
            )
        )
        self.assertTrue(any("cannot read test_missing.py" in error for error in failures))
        self.assertTrue(
            any("invalid case selector ../test_available.py" in error for error in failures)
        )

    def test_complete_deterministic_assets(self):
        for version in ("1.2.3", "4.5.6"):
            with self.subTest(version=version):
                self.fixture(version)
                first = self.base / (version + " first")
                second = self.base / (version + " second")
                report = prepare(self.root, first, self.notes)
                again = prepare(self.root, second, self.notes)
                self.assertEqual(report, again)
                self.assertFalse(report["published"])
                self.assertEqual(
                    report["source_commit"], self.git("rev-parse", "HEAD").decode().strip()
                )
                for name, sha in report["assets"].items():
                    self.assertEqual(hashlib.sha256((first / name).read_bytes()).hexdigest(), sha)
                    self.assertEqual((first / name).read_bytes(), (second / name).read_bytes())
                filename = f"Miliastra-Wonderland-{version}-agent-plugins-windows-x64.zip"
                self.assertEqual(set(report["assets"]), {filename})
                self.assertEqual(report["package"]["layout"], "agent-plugins")
                self.assertEqual(
                    {p.name for p in first.iterdir()},
                    {filename, "release-notes.md", "release-review.json"},
                )
                with zipfile.ZipFile(first / filename) as archive:
                    names = archive.namelist()
                    expected = {
                        "plugin.json",
                        "mcp.json",
                        "skills/fixture/SKILL.md",
                        "runtime/fixture.bin",
                        "vendor/beyond/node_modules/fixture/index.js",
                        "references/中文 文件.txt",
                    }
                    self.assertTrue(expected.issubset(names))
                    self.assertFalse(any("/.git/" in n or "/.venv/" in n for n in names))
                    self.assertEqual(
                        archive.read("install.ps1"), (self.root / "install.ps1").read_bytes()
                    )
                with self.assertRaisesRegex(ValueError, "new directory"):
                    prepare(self.root, first, self.notes)

    def test_direct_package_excludes_local_settings(self):
        self.fixture()
        excluded = {
            '.codex/config.toml',
            '.claude/settings.local.json',
            'AGENTS.override.md',
            'CLAUDE.local.md',
            '.git-credentials',
            '.env',
            'assets/.env.production',
        }
        for name in excluded | {'.env.example', 'assets/.env.sample'}:
            self.write(name, 'Synthetic fixture')
        output = self.base / 'direct.zip'
        build_release(self.root, output, archive_root='Fixture')
        with zipfile.ZipFile(output) as archive:
            names = {name.removeprefix('Fixture/') for name in archive.namelist()}
        self.assertFalse(names & excluded)
        self.assertTrue({'.env.example', 'assets/.env.sample'} <= names)

    def test_zip_verification_failure_keeps_target_absent(self):
        self.fixture()
        output = self.base / 'failed.zip'
        with patch.object(zipfile.ZipFile, 'testzip', return_value='bad entry'):
            with self.assertRaisesRegex(ValueError, 'CRC'):
                build_release(self.root, output, archive_root='Fixture')
        self.assertFalse(output.exists())
        self.assertEqual(list(self.base.glob('.ugc-package-*')), [])
        output.write_bytes(b'original')
        with self.assertRaises(FileExistsError):
            build_release(self.root, output, archive_root='Fixture')
        self.assertEqual(output.read_bytes(), b'original')

    def test_link_checks_cover_first_party_and_skip_code_and_snapshots(self):
        self.fixture()
        self.write('references/中文 文件(例).md', '# 中文 `API`\n## 同名\n## 同名\n')
        self.write(
            'skills/fixture/reference.md',
            '[valid](<../../references/中文 文件(例).md#中文-api> "title")\n'
            '[duplicate heading](<../../references/中文 文件(例).md#同名-1>)\n'
            '[stale anchor](<../../references/中文 文件(例).md#同名-2>)\n'
            '~~~md\n[example](absent.md)\n~~~\n'
            '```md\n[example](absent.md)\n```\n'
            '    [indented example](absent.md)\n'
            '[bad]: missing.md\n',
        )
        self.write('references/platform/official/raw.md', '[raw](absent.md)')
        self.write('references/platform/7.2/raw.md', '[raw](absent.md)')
        self.write('references/platform/README.md', '[bad](absent.md)')
        self.write('references/registered.md', '[raw](absent.md)')
        self.write(
            'PUBLIC_SOURCES.json',
            json.dumps(
                {
                    'groups': {'fixture': {}},
                    'permission_unverified_files': [
                        {
                            'path': 'references/registered.md',
                            'group': 'fixture',
                            'sha256': hashlib.sha256(
                                (self.root / 'references/registered.md').read_bytes()
                            ).hexdigest(),
                            'status': 'redistribution_permission_unverified',
                        }
                    ],
                }
            ),
        )
        self.write("ROADMAP.md", "[bad](file:///C:/work/notes.md)")
        self.write("scripts/README.md", "[bad](C:/work/notes.md)")
        self.write(".github/PULL_REQUEST_TEMPLATE.md", "[bad](../missing.md)")
        errors = check(self.root)
        self.assertEqual(len(errors), 6, errors)
        self.assertEqual(sum('missing Markdown anchor' in error for error in errors), 1, errors)
        for path in (
            "skills/fixture/reference.md",
            "references/platform/README.md",
            "ROADMAP.md",
            "scripts/README.md",
            ".github/PULL_REQUEST_TEMPLATE.md",
        ):
            self.assertTrue(any(error.startswith(f"{Path(path)}:") for error in errors), errors)
        self.write('references/registered.md', '# Changed source')
        self.assertIn(
            'references/registered.md: file missing or differs from recorded source digest',
            check(self.root),
        )

    def test_task_routes_are_bound_to_registered_commands_and_guides(self):
        from capability_index import TASK_ENTRYPOINTS

        root = Path(__file__).resolve().parents[1]
        self.assertEqual(check_task_routes(root), [])
        with patch.dict(TASK_ENTRYPOINTS, broken={
            'domain': 'unknown', 'cli': ['missing-cli ITEM'], 'mcp': ['missing_tool'],
        }):
            self.assertEqual(len(check_task_routes(root)), 3)

    def test_active_install_documentation_versions(self):
        self.fixture()
        self.assertEqual(check(self.root), [])
        readme = (self.root / "README.md").read_text(encoding="utf-8")
        install = (self.root / "docs/installation.md").read_text(encoding="utf-8")
        for file, text, old, new, label in (
            ("README.md", readme, "当前版本 `1.2.3`", "当前版本 `1.2.2`", "current version"),
            ("README.md", readme, "download/v1.2.3", "download/v1.2.2", "download tag"),
            ("docs/installation.md", install, "/tag/v1.2.3", "/tag/v1.2.2", "release tag"),
            (
                "docs/installation.md",
                install,
                "/v1.2.3/install.ps1",
                "/v1.2.2/install.ps1",
                "install command tag",
            ),
            (
                "docs/installation.md",
                install,
                "Miliastra-Wonderland-1.2.3-",
                "Miliastra-Wonderland-1.2.2-",
                "ZIP filename",
            ),
        ):
            with self.subTest(file=file, label=label):
                self.write(file, text.replace(old, new))
                self.assertTrue(any(label in error for error in check(self.root)))
                self.write(file, text)
        self.write("docs/contributing/guide.md", "[bad](missing.md)")
        self.assertTrue(any("missing.md" in error for error in check(self.root)))

    def test_source_release_verifies_tags_and_accepts_a_generic_local_package_name(self):
        self.fixture('1.0.0')
        release = f'https://github.com/{REPO}/releases/tag/v1.0.0'
        for source in (SOURCE_ARCHIVE, release):
            with self.subTest(source=source):
                self.write('README.md', f'**当前版本 `1.0.0`**\n[Source]({source})\n')
                self.write(
                    'docs/installation.md',
                    f'[Source]({source})\n`Miliastra-Wonderland-1.0.0-windows-x64.zip`\n',
                )
                self.assertEqual(check(self.root), [])
                self.write(
                    'docs/installation.md',
                    f'[Source]({source})\n`miliastra-wonderland-windows-x64.zip`\n',
                )
                self.assertEqual(check(self.root), [])
                self.write(
                    'docs/installation.md',
                    f'[Source]({source})\n`Miliastra-Wonderland-1.0.0-agent-plugins-windows-x64.zip`\n',
                )
                self.assertEqual(check(self.root), [])
        self.write(
            'docs/installation.md',
            f'[Source]({release})\n`Miliastra-Wonderland-4.1.2-agent-plugins-windows-x64.zip`\n',
        )
        self.assertTrue(any('local ZIP filename' in error for error in check(self.root)))
        for extension in ('zip', 'tar.gz'):
            with self.subTest(extension=extension):
                archive = f'https://github.com/{REPO}/archive/refs/tags/v4.1.2.{extension}'
                self.write('docs/installation.md', f'[Release]({release})\n[Source]({archive})\n')
                self.assertTrue(any('source archive tag' in error for error in check(self.root)))
                self.write(
                    'docs/installation.md',
                    f'[Release]({release})\n[Source]({archive.replace("v4.1.2", "v1.0.0")})\n',
                )
                self.assertEqual(check(self.root), [])

    def test_dirty_input_rejected_without_output(self):
        self.fixture()
        self.write("pending.txt", "uncommitted")
        output = self.base / "output"
        with self.assertRaisesRegex(ValueError, "pending changes"):
            prepare(self.root, output, self.notes)
        self.assertFalse(output.exists())

    def test_selected_version_and_changelog_notes_are_bound_to_the_commit(self):
        self.fixture()
        self.write("CHANGELOG.md", "# Changes\n\n## Unreleased\n\nPreview text\n\n"
                   "## 1.2.3\n\n- Release notes.\n\n## 1.2.2\n\nOlder text.\n")
        self.git("commit", "-am", "release notes")
        refused = self.base / "wrong version"
        with self.assertRaisesRegex(ValueError, "Expected release 1.2.4"):
            prepare(self.root, refused, expected_version="1.2.4")
        self.assertFalse(refused.exists())
        candidate = self.base / "release candidate"
        report = prepare(self.root, candidate, expected_version="1.2.3")
        self.assertEqual(report["tag"], "v1.2.3")
        self.assertEqual((candidate / "release-notes.md").read_text(encoding="utf-8"),
                         "- Release notes.")

    def test_archive_checks_use_the_canonical_output_parent(self):
        self.fixture()
        actual = self.base / "actual release parent"
        actual.mkdir()
        alias = self.base / "alias"
        if os.name == "nt":
            subprocess.run(
                ["cmd.exe", "/d", "/c", "mklink", "/J", str(alias), str(actual)],
                check=True, capture_output=True,
            )
        else:
            alias.symlink_to(actual, target_is_directory=True)
        report = prepare(self.root, alias / "release", self.notes)
        self.assertTrue((actual / "release" / "release-review.json").is_file())
        for name, digest in report["assets"].items():
            self.assertEqual(hashlib.sha256((actual / "release" / name).read_bytes()).hexdigest(),
                             digest)

    def test_npm_preview_uses_only_committed_files_and_discards_output(self):
        self.fixture()
        self.write("README.en.md", "Committed documentation")
        self.write("public-files.txt", "README.en.md\n")
        self.git("add", "README.en.md", "public-files.txt")
        self.git("commit", "--quiet", "-m", "add English README")
        self.write("README.en.md", "Local edits")
        self.write("README.local.md", "Not part of the commit")

        def pack(tree, output, version):
            self.assertEqual(version, "1.2.3")
            self.assertEqual((tree / "README.en.md").read_text(), "Committed documentation")
            self.assertFalse((tree / "README.local.md").exists())
            (output / "preview.tgz").touch()
            return {"files": 1}

        with patch("prepare_release.package_npm", side_effect=pack) as npm:
            self.assertEqual(check_npm(self.root), {"files": 1})
        self.assertFalse(npm.call_args.args[1].exists())
        self.assertEqual((self.root / "README.en.md").read_text(), "Local edits")

    def test_wrong_npm_name_cannot_be_packed_for_release(self):
        self.fixture()
        self.write("package.json", '{"name":"miliastra-wonderland","version":"1.2.3"}')
        with self.assertRaisesRegex(ValueError, "Expected npm manifest dsh-miliastra-wonderland"):
            package_npm(self.root, self.base, "1.2.3")
        self.assertFalse(list(self.base.glob("*.tgz")))

    def test_npm_cannot_omit_an_approved_runtime_source(self):
        self.fixture()
        manifest = {"name": "dsh-miliastra-wonderland", "version": "1.2.3", "files": ["scripts/"]}
        self.write("package.json", json.dumps(manifest))
        self.write("scripts/scene.py", "# An approved runtime source\n")
        self.write("public-files.txt", "README.md\npackage.json\npublic-files.txt\nscripts/scene.py\n")
        self.write("distribution.json", '{"schema": 1, "exclude_prefixes": [], "exclude_files": []}')
        self.write("vendor/beyond/native-canvas.json", '{"files": {}}')
        with tarfile.open(self.base / "dsh-miliastra-wonderland-1.2.3.tgz", "w:gz") as archive:
            for path in ("README.md", "package.json"):
                archive.add(self.root / path, arcname=f"package/{path}")
        with (
            patch("prepare_release.shutil.which", return_value="npm"),
            patch("prepare_release.subprocess.run"),
            self.assertRaisesRegex(ValueError, r"Missing approved path: 'scripts/scene\.py'"),
        ):
            package_npm(self.root, self.base, "1.2.3")

    def test_installer_version_and_manifest_errors(self):
        self.fixture()
        self.write("install.ps1", "param([string]$Version = '9.0.0')")
        self.assertTrue(any("default version" in e for e in check(self.root)))
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "mismatch")
        with self.assertRaisesRegex(ValueError, "default version"):
            prepare(self.root, self.base / "output", self.notes)
        self.assertFalse((self.base / "output").exists())
        for invalid in ([], {"version": []}, {"version": "broken"}):
            self.write("plugin.json", json.dumps(invalid))
            self.assertTrue(check(self.root))

    def test_source_registry_version_follows_the_plugin_version(self):
        self.fixture()
        registry = {"schema": 1, "version": "1.2.3", "groups": {},
                    "permission_unverified_files": []}
        self.write("PUBLIC_SOURCES.json", json.dumps(registry))
        self.assertFalse([e for e in check(self.root) if "PUBLIC_SOURCES" in e])
        registry["version"] = "1.2.2"
        self.write("PUBLIC_SOURCES.json", json.dumps(registry))
        self.assertTrue(any("PUBLIC_SOURCES.json: version" in e for e in check(self.root)))

    def test_generated_skills_keep_rules_that_protect_creator_work(self):
        from marketplace_release import marketplace_files

        files = marketplace_files(Path(__file__).resolve().parents[1])
        gil = files["skills/miliastra-gil/SKILL.md"]
        self.assertTrue(gil.startswith("---\nname: miliastra-gil\n"))
        self.assertIn("读档重置", gil)
        self.assertIn("native_plan", gil)
        self.assertIn("未查到规则依据", files["skills/miliastra-editor/SKILL.md"])
        for name in ("miliastra-editor", "miliastra-graph-code", "miliastra-gil", "miliastra-assets"):
            self.assertIn("\n- ", files[f"skills/{name}/SKILL.md"])

    def test_packaging_failure_is_not_committed(self):
        self.fixture()
        output = self.base / "failed"
        with patch("prepare_release.build_release", side_effect=ValueError("test failure")):
            with self.assertRaisesRegex(ValueError, "test failure"):
                prepare(self.root, output, self.notes)
        self.assertFalse(output.exists())
        with self.assertRaisesRegex(ValueError, "outside"):
            prepare(self.root, self.root / "release", self.notes)


if __name__ == "__main__":
    unittest.main()

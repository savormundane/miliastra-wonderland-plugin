"""Offline CI and release checks. Tests never run npm, create tags or upload packages."""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

import ci_plan
import release


class CiPlan(unittest.TestCase):
    def test_repository_only(self):
        fast = ("", False)
        self.assertEqual(ci_plan.plan("pull_request", ["install.ps1"], draft=True), fast)
        self.assertEqual(ci_plan.plan("pull_request", ["docs/a.md", "site/build.py", "README.en.md"]), fast)
        self.assertEqual(ci_plan.plan("push", ["plugin.json", "scripts/mcp_worker.py"]), fast)

    def test_npm_preview_stays_in_the_repository_job(self):
        for path in ("README.md", "README.en.md", "README.fr.md", "package.json", "plugin.json",
                     "public-files.txt", "distribution.json", "PUBLIC_SOURCES.json", "scripts/prepare_release.py",
                     "scripts/package_release.py", "scripts/marketplace_release.py", "scripts/check_public_scope.py"):
            with self.subTest(path=path):
                self.assertTrue(ci_plan.needs_npm_check([path]))
                self.assertFalse(ci_plan.plan("pull_request", [path])[1])
        self.assertFalse(ci_plan.needs_npm_check(["docs/README.md", "site/build.py", "scripts/playtest_session.py"]))
        with patch.object(ci_plan.subprocess, "check_output", return_value=b"README.en.md\0public-files.txt\0"):
            selection, paths = ci_plan.for_revision("pull_request", "a" * 40)
            self.assertEqual(selection, ("", False))
            self.assertTrue(ci_plan.needs_npm_check(paths))
            for event, draft in (("pull_request", True), ("schedule", False), ("workflow_dispatch", False)):
                _, paths = ci_plan.for_revision(event, "a" * 40, draft=draft)
                self.assertFalse(ci_plan.needs_npm_check(paths))

    def test_component_consumers_and_mcp_selection(self):
        component = "scripts/miliastra/client/components.py"
        expected = {"test_components", "test_compositions", "test_game_build", "test_interfaces"}
        selected, packages = ci_plan.plan("pull_request", [component])
        self.assertFalse(packages)
        self.assertEqual(set(selected.split()), expected | {ci_plan.MCP_CAPABILITIES})
        mixed, _ = ci_plan.plan("pull_request", [component, "scripts/mcp_worker.py", "scripts/test_game_build.py"])
        self.assertEqual(mixed.split(), sorted(expected | {"test_mcp_native_workflow"}))

    def test_targeted_suites_and_shared_code(self):
        paths = ["scripts/miliastra/client/regressions.py", "scripts/test_components.py", "README.md"]
        self.assertEqual(ci_plan.plan("pull_request", paths), ("test_components test_game_build test_interfaces test_playtest", False))
        for path in ("scripts/new_shared.py", "scripts/test_removed.py"):
            self.assertEqual(ci_plan.plan("pull_request", [path]), ("all", False))
        for group in ci_plan.SUITES:
            for selector in group.split():
                module = selector.partition(".")[0]
                self.assertTrue((Path(__file__).resolve().parents[1] / "scripts" / f"{module}.py").is_file(), selector)

    def test_prs_use_offline_contracts_even_for_installer_and_host_changes(self):
        packaging = ["scripts/prepare_release.py", "scripts/check_repository.py"]
        self.assertEqual(ci_plan.plan("pull_request", packaging), ("test_distribution test_release", False))
        for path in ("docs/dsh/overview.zh.md", "scripts/mcp_launcher.cjs", "scripts/test_dsh_host.py",
                     "uv.lock", "plugin.json", "install.ps1"):
            self.assertEqual(ci_plan.plan("pull_request", [path]), ("test_agent_protocols", False))
        paths = ["scripts/mcp_worker.py", "scripts/miliastra/client/regressions.py", "scripts/mcp_launcher.cjs"]
        self.assertEqual(ci_plan.plan("pull_request", paths),
                         ("test_agent_protocols test_game_build test_interfaces test_mcp_native_workflow test_playtest", False))

    def test_overlapping_suites_preserve_game_regressions(self):
        for path, expected in {
            "game_play.py": {"test_play", "test_game_build"},
            "game_existing.py": {"test_game_existing", "test_game_build"},
            "game_systems.py": {"test_game_systems", "test_game_build"},
            "lua_host.py": {"test_play", "test_client_types"},
            "joint_simulator.py": {"test_play", "test_playtest"},
            "miliastra/native/readback.py": {"test_game_existing", "test_native_lint"},
        }.items():
            with self.subTest(path=path):
                selected, _ = ci_plan.plan("pull_request", ["scripts/" + path])
                self.assertTrue(expected <= set(selected.split()), selected)

    def test_full_ci_events(self):
        self.assertEqual(ci_plan.plan("push", version_changed=True), ("all", True))
        self.assertEqual(ci_plan.plan("workflow_dispatch"), ("all", True))
        self.assertEqual(ci_plan.plan("schedule"), ("all", False))

    def test_version_is_compared_only_after_merge(self):
        with patch.object(ci_plan.subprocess, "check_output", side_effect=[
            b"plugin.json\0install.ps1\0", b'{"version":"1.0.0"}', b'{"version":"1.0.1"}',
        ]):
            self.assertEqual(ci_plan.for_revision("pull_request", "a" * 40)[0], ("test_agent_protocols", False))
            self.assertEqual(ci_plan.for_revision("push", "a" * 40)[0], ("all", True))


class Candidate(unittest.TestCase):
    def setUp(self):
        self.run = {
            "id": 7,
            "head_sha": "revision",
            "head_branch": "dev",
            "head_repository": {"full_name": release.REPO},
            "path": ".github/workflows/ci.yml",
            "event": "push",
            "status": "completed",
            "conclusion": "success",
        }
        self.jobs = [
            {"name": "Build and exercise packages", "conclusion": "success"},
            {"name": "Repository and workflows", "conclusion": "success"},
            {"name": "Windows and Python 3.12.10", "conclusion": "success"},
        ]
        self.artifact = {"id": 9, "name": "release-candidate", "expired": False}
        mock = patch.object(release, "api", side_effect=self.api)
        mock.start()
        self.addCleanup(mock.stop)

    def api(self, path):
        if path.startswith("workflows/ci.yml/runs?"):
            return {"workflow_runs": [self.run]}
        if path == "runs/7":
            return self.run
        if path.startswith("runs/7/jobs"):
            return {"jobs": self.jobs}
        if path.startswith("runs/7/artifacts"):
            return {"artifacts": [self.artifact]}
        self.fail(path)

    def test_only_successful_main_ci_for_this_commit(self):
        self.assertEqual(release.select("revision"), (7, 9))
        for changed in (
            {"head_sha": "other"},
            {"head_branch": "feature"},
            {"event": "pull_request"},
            {"head_repository": {"full_name": "fork/project"}},
            {"conclusion": "failure"},
            {"path": ".github/workflows/unrelated.yml"},
            {"status": "in_progress"},
        ):
            with (
                self.subTest(changed=changed),
                patch.dict(self.run, changed),
                self.assertRaises(ValueError),
            ):
                release.select("revision")
        for item, key, value in (
            (self.jobs[0], "conclusion", "skipped"),
            (self.jobs[0], "name", "other"),
            (self.artifact, "expired", True),
            (self.artifact, "name", "other"),
        ):
            with patch.dict(item, {key: value}), self.assertRaises(ValueError):
                release.select("revision")

    def test_npm_recovery_checks_original_run(self):
        self.assertEqual(release.select("revision", "7"), (7, 9))
        self.run.update(
            path=".github/workflows/release.yml", event="workflow_dispatch", conclusion="failure"
        )
        with self.assertRaises(ValueError):
            release.select("revision", "7")
        self.jobs[0]["name"] = "github-release"
        self.assertEqual(release.select("revision", "7"), (7, 9))
        with self.assertRaises(ValueError):
            release.select("other", "7")

    def test_both_archives_and_notes_are_bound_to_the_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            version = "1.2.3"
            tgz = f"{release.PACKAGE}-{version}.tgz"
            digest = hashlib.sha256(b"data").hexdigest()
            assets = {tgz: digest, release.agent_plugins_zip_name(version): digest}
            report = {
                "version": version,
                "tag": "v1.2.3",
                "source_commit": "revision",
                "notes_sha256": digest,
                "assets": assets,
                "npm": {"filename": tgz},
            }
            (root / "release-review.json").write_text(json.dumps(report))
            for name in assets:
                (root / f"{name}.sha256").write_text(f"{digest}  {name}\n")
                (root / name).write_bytes(b"data")
            (root / "release-notes.md").write_bytes(b"data")
            release.verify(root, version, "revision")
            with self.assertRaises(ValueError):
                release.verify(root, version, "other")
            for name in [*assets, "release-notes.md", f"{tgz}.sha256"]:
                file = root / name
                original = file.read_bytes()
                file.write_bytes(b"changed")
                with self.assertRaises(ValueError):
                    release.verify(root, version, "revision")
                file.write_bytes(original)


class Registry(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive = Path(folder.name) / f"{release.PACKAGE}-1.2.3.tgz"
        self.archive.write_bytes(b"checked")
        self.history = {"name": release.PACKAGE, "versions": {}}
        self.metadata = {
            "name": release.PACKAGE,
            "version": "1.2.3",
            "dist": {
                "attestations": {"provenance": True},
                "tarball": f"{release.REGISTRY}/-/{self.archive.name}",
            },
            "_npmUser": {
                "trustedPublisher": {"id": "github"},
                "email": "npm-oidc-no-reply@github.com",
            },
        }
        self.missing = HTTPError(release.REGISTRY, 404, "not ready", {}, None)
        for name, module, attr in (
            ("upload", release.subprocess, "run"),
            ("fetch", release, "read_registry"),
            ("sleep", release.time, "sleep"),
        ):
            mock = patch.object(module, attr)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def publish(self, *responses):
        self.fetch.side_effect = [json.dumps(self.history), *responses]
        release.publish_npm(self.archive, "1.2.3", "approved")

    def test_version_precedes_tarball_and_latest(self):
        self.publish(
            self.missing,
            self.missing,
            json.dumps(self.metadata),
            self.missing,
            b"checked",
            '{"version":"1.2.2"}',
            b"checked",
            '{"version":"1.2.3"}',
        )
        self.upload.assert_called_once()
        self.assertEqual(self.sleep.call_count, 3)

    def test_only_the_exact_hosted_build_path_survives_download(self):
        repo = "miliastra-wonderland-plugin"
        self.metadata["_resolved"] = (
            f"/home/runner/work/{repo}/{repo}/candidate/{self.archive.name}"
        )
        self.publish(json.dumps(self.metadata), b"checked", '{"version":"1.2.3"}')
        self.metadata["_resolved"] = f"/home/runner/work/other/other/candidate/{self.archive.name}"
        with self.assertRaisesRegex(ValueError, "source path"):
            self.publish(json.dumps(self.metadata))
        self.upload.assert_not_called()

    def test_existing_version_never_republished(self):
        self.history["versions"]["1.2.3"] = {}
        self.publish(self.missing, json.dumps(self.metadata), b"checked", '{"version":"1.2.3"}')
        self.upload.assert_not_called()

    def test_integrity_and_provenance_errors_stop_immediately(self):
        with self.assertRaisesRegex(ValueError, "bytes"):
            self.publish(json.dumps(self.metadata), b"unexpected")
        self.metadata.pop("_npmUser")
        with self.assertRaisesRegex(ValueError, "provenance"):
            self.publish(json.dumps(self.metadata))
        self.upload.assert_not_called()
        self.sleep.assert_not_called()

    def test_availability_timeout_does_not_retry_publish(self):
        with self.assertRaises(TimeoutError):
            self.publish(*([self.missing] * 36))
        self.upload.assert_called_once()

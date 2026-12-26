"""Manual release check: actual ZIP structure, extraction and content identity."""

from pathlib import Path, PureWindowsPath
import hashlib, json, shutil, subprocess, sys, tempfile, unittest, zipfile
from check_repository import check, MANIFESTS, REPO, REQUIRED_FILES
from marketplace_release import marketplace_files
from package_release import build_release, validate_windows_names
from install_plugin import AGENTS, extract, read_json


WINDOWS_TEST_PROFILE = PureWindowsPath('C:/Users') / ('a' * 24)


class ReleaseTests(unittest.TestCase):
    def assert_legacy_windows_paths_fit(self, root, members):
        paths = (str(root / member) for member in members)
        length, longest = max((len(path.encode('utf-16-le')) // 2, path) for path in paths)
        self.assertLess(length, 260, longest)

    def test_git_files_fit_claude_windows_paths(self):
        root = Path(__file__).resolve().parents[1]
        git = shutil.which('git')
        if not git or not (root / '.git').exists():
            self.skipTest('Git checkout required for tracked path checks')
        tracked = subprocess.check_output([git, 'ls-files', '-z'], cwd=root, timeout=60)
        members = tracked.decode('utf-8').rstrip('\0').split('\0')
        self.assertTrue(members[0])
        # Chat and Cowork account marketplaces accept at most 5,000 files per plugin.
        self.assertLessEqual(len(members), 5_000, 'Claude account marketplace file limit')
        marketplace = read_json(root / '.claude-plugin/marketplace.json')
        (plugin,) = marketplace['plugins']
        version = read_json(root / '.claude-plugin/plugin.json')['version']
        plugins = WINDOWS_TEST_PROFILE / '.claude/plugins'
        self.assert_legacy_windows_paths_fit(
            plugins / 'marketplaces' / marketplace['name'], members
        )
        repository = read_json(root / 'plugin.json')['repository'].rstrip('/')
        clone_name = '-'.join(repository.rsplit('/', 2)[-2:]) + '..clone'
        self.assert_legacy_windows_paths_fit(plugins / 'marketplaces' / clone_name, members)
        isolated_config = PureWindowsPath(
            'C:/Users/abcde/AppData/Local/Temp/mw-claude-market-12345678'
        )
        self.assert_legacy_windows_paths_fit(
            isolated_config / 'plugins/marketplaces' / clone_name, members
        )
        cache = plugins / 'cache' / marketplace['name'] / plugin['name'] / version
        self.assert_legacy_windows_paths_fit(cache, members)

    def test_shared_zip_and_cordis_exclusions(self):
        npm = shutil.which('npm.cmd' if sys.platform == 'win32' else 'npm')
        if not npm:
            self.skipTest('npm required to check the Cordis pack list')
        with tempfile.TemporaryDirectory(prefix='ugc distribution ') as temporary:
            root = Path(temporary)
            source = root / 'source'
            plugin = {
                'name': 'fixture',
                'version': '1.2.3',
                'license': 'GPL-3.0-only',
                'author': {'name': 'Distribution fixture'},
            }
            policy = {
                'schema': 1,
                'exclude_prefixes': [
                    '.ruff_cache/',
                    'node_modules/',
                    'samples/seeds/',
                    'vendor/tool/demo/',
                ],
                'exclude_files': ['assets/private.txt'],
            }
            omitted = {
                '.ruff_cache/fixture',
                'node_modules/local/index.js',
                'samples/seeds/input.txt',
                'vendor/tool/demo/index.js',
                'assets/private.txt',
            }
            retained = {
                'README.md',
                'VISION.md',
                'samples/seeds-guide.txt',
                'vendor/tool/index.js',
                'assets/private-example.txt',
                'vendor/tool/node_modules/runtime/index.js',
            }
            inputs = {
                'plugin.json': json.dumps(
                    {**plugin, 'extensions': {'com.openai': {'interface': {'displayName': 'Fixture'}}}}
                ),
                '.claude-plugin/plugin.json': json.dumps({'description': 'Test plugin'}),
                'distribution.json': json.dumps(policy),
                'skills/fixture/SKILL.md': '---\nname: fixture\ndescription: Distribution fixture\n---\n',
                **dict.fromkeys(omitted | retained, 'Test content'),
            }
            for name, content in inputs.items():
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding='utf-8')
            manifests = marketplace_files(source)
            claude = json.loads(manifests['.claude-plugin/marketplace.json'])
            self.assertEqual(claude['metadata']['description'], 'Test plugin')
            self.assertEqual(claude['plugins'][0]['source'], './')
            self.assertNotIn('displayName', claude['plugins'][0])
            (source / 'package.json').write_text(manifests['package.json'], encoding='utf-8')
            zip_path = root / 'fixture.zip'
            build_release(source, zip_path, archive_root='fixture')
            with zipfile.ZipFile(zip_path) as archive:
                zip_paths = {name.removeprefix('fixture/') for name in archive.namelist()}
            packed = subprocess.run(
                [
                    npm,
                    'pack',
                    '--dry-run',
                    '--offline',
                    '--ignore-scripts',
                    '--json',
                    '--cache',
                    str(root / 'npm-cache'),
                ],
                cwd=source,
                check=True,
                capture_output=True,
                encoding='utf-8',
                timeout=60,
            )
            cordis_paths = {entry['path'] for entry in json.loads(packed.stdout)[0]['files']}
            for paths in (zip_paths, cordis_paths):
                self.assertTrue(retained <= paths)
                self.assertFalse(omitted & paths)

            policy['exclude_files'] = ['assets/private[1].txt']
            (source / 'distribution.json').write_text(json.dumps(policy), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'literal paths'):
                marketplace_files(source)

    def test_windows_archive_names_and_roundtrip(self):
        for names in (
            ['Bundle/ /file'],
            ['Bundle/ leading/file'],
            ['Bundle/file '],
            ['Bundle/trailing./file'],
            ['Bundle/CON.txt'],
            ['Bundle/good//file'],
            ['Bundle/Foo/a', 'Bundle/foo/b'],
            ['Bundle/file', 'Bundle/FILE/child'],
        ):
            with self.subTest(names=names), self.assertRaises(ValueError):
                validate_windows_names(names)
        with tempfile.TemporaryDirectory(prefix='ugc zip names ') as temporary:
            root = Path(temporary)
            source = root / 'source'
            source.mkdir()
            (source / 'SKILL.md').write_text(
                '---\nname: neutral\ndescription: Neutral test\n---\n', encoding='utf-8'
            )
            (source / '中文 文件.txt').write_bytes(b'contents\r\n')
            result = build_release(source, root / 'bundle.zip', archive_root='Bundle')
            self.assertTrue(result['extracted_names_verified'])
            self.assertEqual(result['skills'], 1)
            self.assertEqual(result['utf8_entries'], 1)
            (source / ' bad.txt').touch()
            with self.assertRaisesRegex(ValueError, 'Invalid Windows archive path'):
                build_release(source, root / 'bad.zip', archive_root='Bundle')
            self.assertFalse((root / 'bad.zip').exists())

    def test_changelog_check(self):
        with tempfile.TemporaryDirectory(prefix='ugc release version ') as temporary:
            root = Path(temporary)
            for name in MANIFESTS + REQUIRED_FILES:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                manifest = {'name': 'miliastra-wonderland', 'version': '1.2.3'}
                path.write_text(
                    json.dumps(manifest) if name in MANIFESTS else '# Neutral\n', encoding='utf-8'
                )
            github = f'https://github.com/{REPO}/releases'
            install = f'https://raw.githubusercontent.com/{REPO}/v1.2.3/install.ps1'
            zip_name = 'Miliastra-Wonderland-1.2.3-windows-x64.zip'
            (root / 'README.md').write_text(
                f'**当前版本 `1.2.3`**\n{github}/download/v1.2.3/{zip_name}\n',
                encoding='utf-8',
            )
            (root / 'docs/installation.md').write_text(
                f'{github}/tag/v1.2.3\n{install}\n{zip_name}\n',
                encoding='utf-8',
            )
            (root / 'install.ps1').write_text("param([string]$Version = '1.2.3')", encoding='utf-8')
            changelog = root / 'CHANGELOG.md'
            changelog.write_text(
                '# Changes\n\n## Unreleased\n\n## 1.2.2\n\n## 1.2.3\n', encoding='utf-8'
            )
            self.assertTrue(any('CHANGELOG.md' in error for error in check(root)))
            changelog.write_text('# Changes\n\n## Unreleased\n\n## 1.2.3\n', encoding='utf-8')
            self.assertEqual(check(root), [])

    def test_complete_bundle(self):
        root = Path(__file__).resolve().parents[1]
        plugin = read_json(root / 'plugin.json')
        with tempfile.TemporaryDirectory(prefix='ugc release space ') as td:
            temp = Path(td)
            zip_path = temp / 'plugin.zip'
            result = build_release(root, zip_path, layout='agent-plugins')
            restored = extract(zip_path, result['sha256'], temp / 'extracted', plugin['version'])
            with zipfile.ZipFile(zip_path) as archive:
                members = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
                versions = WINDOWS_TEST_PROFILE / 'AppData/Local/Miliastra Wonderland/versions'
                for agent in AGENTS:
                    with self.subTest(agent=agent):
                        self.assert_legacy_windows_paths_fit(
                            versions / agent / plugin['version'] / plugin['name'], members
                        )
                for entry in archive.infolist():
                    relative = Path(entry.filename)
                    self.assertNotIn('.git', relative.parts)
                    self.assertNotIn('marketplace', relative.parts)
                    self.assertNotEqual(relative.name, 'marketplace.json')
                    self.assertFalse(entry.filename.endswith('GE_IMG_Tool.exe'))
                    self.assertFalse(entry.filename.endswith('Invoke-Geimg.ps1'))
                    self.assertFalse(entry.filename.endswith('GEIMG LOGO.png'))
                    self.assertEqual((restored / relative).read_bytes(), (root / relative).read_bytes())
            sources = read_json(restored / 'PUBLIC_SOURCES.json')
            latest = {
                change['path']: change['sha256'] for change in sources['distribution_changes']
            }
            for change in sources['distribution_changes']:
                if 'excluded_files_sha256' not in change:
                    continue
                self.assertEqual(
                    hashlib.sha256((restored / change['path']).read_bytes()).hexdigest(),
                    latest[change['path']],
                )
                for path, digest in change['excluded_files_sha256'].items():
                    self.assertFalse((restored / path).exists(), path)
                    self.assertFalse((root / path).exists(), path)
                    self.assertRegex(digest, r'^[a-f0-9]{64}$')
            runtime = restored / 'scripts/miliastra/client/runtime'
            for path in ('lua/lua.wasm', 'lua/LICENSE', 'lua/host.c', 'api.json', 'runtime.mjs', 'session.mjs'):
                self.assertTrue((runtime / path).is_file(), path)
            self.assertFalse((restored / 'vendor/beyond').exists())

if __name__ == '__main__':
    unittest.main()

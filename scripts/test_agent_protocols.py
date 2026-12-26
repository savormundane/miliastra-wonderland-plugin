"""Test the published descriptors and installer-owned preparation contract."""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import venv
import zipfile

import install_plugin as installer
from runtime_policy import PYTHON_MAX


ROOT = Path(__file__).resolve().parents[1]
PLUGIN_SCHEMA = 'https://agent-plugins.org/schemas/1.0.0/plugin.schema.json'
WINDOWS_TOOLS = (sys.platform == 'win32' and shutil.which('node') and shutil.which('powershell.exe'))


def isolated_windows_path(path, root):
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith(('MILIASTRA_WONDERLAND_', 'UGC_', 'PYLAUNCHER_'))
           and key.upper() not in ('PATH', 'VIRTUAL_ENV', 'PYTHONHOME', 'PYTHONPATH')}
    return {**env, 'PATH': str(path), 'MILIASTRA_WONDERLAND_INSTALL_ROOT': str(root)}


def powershell_install(env, **arguments):
    env = {**env, 'MILIASTRA_TEST_INSTALLER': str(ROOT / 'install.ps1'),
           'MILIASTRA_TEST_INSTALL_ARGS': json.dumps(arguments)}
    return subprocess.run([
        shutil.which('powershell.exe'), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
        '-Command',
        '[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)\n'
        'Import-Module (Join-Path $PSHOME "Modules/Microsoft.PowerShell.Utility/Microsoft.PowerShell.Utility.psd1")\n'
        '$installArgs = @{}\n'
        'foreach ($property in (ConvertFrom-Json $env:MILIASTRA_TEST_INSTALL_ARGS).PSObject.Properties) '
        '{ $installArgs[$property.Name] = $property.Value }\n'
        '& $env:MILIASTRA_TEST_INSTALLER @installArgs\n'
        'exit $LASTEXITCODE',
    ], env=env, capture_output=True, encoding='utf-8', errors='replace', timeout=120)


@unittest.skipUnless(WINDOWS_TOOLS, 'Windows Node.js and PowerShell required')
class WindowsRuntimeTests(unittest.TestCase):
    def test_py_discovery_in_installer_self_check_and_stdio(self):
        import mcp
        from mcp import Client, StdioServerParameters

        with tempfile.TemporaryDirectory(prefix='miliastra Python 查找 ') as temporary:
            root = Path(temporary)
            binaries = root / 'bin'
            binaries.mkdir()
            launcher = binaries / 'py.exe'
            source = root / 'probe.cs'
            source.write_text("""
using System;
using System.Diagnostics;
using System.IO;
class Probe {
    static int Main(string[] args) {
        if (Path.GetFileNameWithoutExtension(Environment.GetCommandLineArgs()[0]) == "uv") {
            if (args.Length == 1 && args[0] == "--version") {
                Console.WriteLine("uv fixture");
                return 0;
            }
            if (args.Length != 11 || args[0] != "run" || args[1] != "--project" || args[3] != "--locked" ||
                args[4] != "--no-build" || args[5] != "python" || args[6] != "-I" || args[7] != "-X" ||
                args[8] != "utf8" || args[9] != "-B" || !args[10].EndsWith("runtime_policy.py")) return 2;
            string environment = Environment.GetEnvironmentVariable("UV_PROJECT_ENVIRONMENT");
            File.AppendAllText(Environment.GetEnvironmentVariable("MILIASTRA_TEST_UV_LOG"), environment + "\\n");
            string python = Path.Combine(environment, "Scripts", "python.exe");
            if (!File.Exists(python)) return 5;
            using (var child = Process.Start(new ProcessStartInfo(python, "-I -X utf8 -B " + (char)34 + args[10] + (char)34) {
                UseShellExecute = false, CreateNoWindow = true
            })) {
                child.WaitForExit();
                return child.ExitCode;
            }
        }
        if (Environment.GetEnvironmentVariable("PYLAUNCHER_ALLOW_INSTALL") != null ||
            Environment.GetEnvironmentVariable("PYLAUNCHER_ALWAYS_INSTALL") != null ||
            Environment.GetEnvironmentVariable("PYTHON_MANAGER_AUTOMATIC_INSTALL") != "false") return 3;
        File.AppendAllText(Environment.GetEnvironmentVariable("MILIASTRA_TEST_PY_LOG"), args[0] + "\\n");
        string candidate = Environment.GetEnvironmentVariable("MILIASTRA_TEST_PY_" + args[0].Substring(3));
        if (candidate == null) return 4;
        Console.WriteLine(candidate);
        return 0;
    }
}
""", encoding='utf-8')
            compile_env = {**os.environ, 'MILIASTRA_TEST_CSHARP_SOURCE': str(source),
                           'MILIASTRA_TEST_CSHARP_EXE': str(launcher)}
            subprocess.run([
                shutil.which('powershell.exe'), '-NoProfile', '-NonInteractive', '-Command',
                '$ErrorActionPreference = "Stop"; Add-Type -Path $env:MILIASTRA_TEST_CSHARP_SOURCE '
                '-OutputAssembly $env:MILIASTRA_TEST_CSHARP_EXE -OutputType ConsoleApplication',
            ], env=compile_env, check=True, capture_output=True, timeout=45)
            log = root / 'py-probes.txt'
            highest = PYTHON_MAX[1] - 1
            highest_key = f'MILIASTRA_TEST_PY_{highest}'
            ready_key = f'MILIASTRA_TEST_PY_{highest - 1}'
            env = {**isolated_windows_path(binaries, root / 'installed'),
                   'MILIASTRA_TEST_PY_LOG': str(log), highest_key: 'invalid probe response',
                   ready_key: json.dumps(sys.executable),
                   'PYLAUNCHER_ALLOW_INSTALL': '1', 'PYLAUNCHER_ALWAYS_INSTALL': '1',
                   'PYTHON_MANAGER_AUTOMATIC_INSTALL': 'true'}

            selectors = [f'-3.{highest}', f'-3.{highest - 1}']
            for prefix in ('miliastra-wonderland/', ''):
                with self.subTest(wrapped=bool(prefix)):
                    archive = root / 'bootstrap.zip'
                    log.write_text('', encoding='utf-8')
                    with zipfile.ZipFile(archive, 'w') as zip_file:
                        zip_file.writestr(prefix + 'scripts/install_plugin.py',
                                          'import json, sys\nprint(json.dumps(sys.executable))\n')
                        for name in ('plugin.json', 'pyproject.toml', 'scripts/runtime_policy.py'):
                            zip_file.write(ROOT / name, prefix + name)
                    setup = powershell_install(
                        env, Archive=str(archive), Sha256=installer.archive_sha256(archive),
                        Project=str(root), Outputs=str(root / 'outputs'), Root=str(root / 'installed'),
                    )
                    self.assertEqual(setup.returncode, 0, setup.stderr)
                    self.assertEqual(setup.stderr, '')
                    self.assertEqual(Path(json.loads(setup.stdout)), Path(sys.executable))
                    self.assertEqual(log.read_text(encoding='utf-8').splitlines(), selectors)

            # Give the first selector a real CPython environment without the locked dependencies.
            incomplete = root / 'incomplete'
            venv.EnvBuilder(with_pip=False).create(incomplete)
            env[highest_key] = json.dumps(str(incomplete / 'Scripts/python.exe'))
            command = [shutil.which('node'), str(ROOT / 'scripts/mcp_launcher.cjs')]
            log.write_text('', encoding='utf-8')
            check = subprocess.run([*command, '--check'], env=env, capture_output=True, encoding='utf-8', timeout=30)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertIn(sys.executable, check.stdout)
            self.assertEqual(log.read_text(encoding='utf-8').splitlines(), selectors)

            async def lookup():
                async with Client(StdioServerParameters(command=command[0], args=command[1:], env=env)) as client:
                    outcome = await client.call_tool('nodes_lookup', {'query': '创建实体', 'scope': 'server'})
                    self.assertFalse(outcome.is_error, outcome)
                    self.assertTrue(outcome.structured_content['result']['nodes'])

            asyncio.run(lookup())
            self.assertEqual(log.read_text(encoding='utf-8').splitlines(), selectors * 2)

            shutil.copyfile(launcher, binaries / 'uv.exe')
            rejected = subprocess.run([*command, '--check'], capture_output=True, encoding='utf-8', timeout=30,
                                      env={**env, 'MILIASTRA_WONDERLAND_PYTHON': str(root / 'missing.exe')})
            self.assertEqual(rejected.returncode, 2)
            self.assertIn('[runtime.python]', rejected.stderr)
            self.assertEqual(log.read_text(encoding='utf-8').splitlines(), selectors * 2)
            del env[ready_key]
            uv = subprocess.run([*command, '--check'], env=env, capture_output=True, encoding='utf-8', timeout=30)
            self.assertEqual(uv.returncode, 0, uv.stderr)
            self.assertIn('下次启动会由 uv', uv.stdout)
            self.assertIn('Python 依赖版本需匹配锁定版本', uv.stdout)
            self.assertFalse((root / 'installed').exists())

            env['MILIASTRA_TEST_UV_LOG'] = str(root / 'uv-setup.txt')
            lock = (ROOT / 'uv.lock').read_text(encoding='utf-8')
            digest = hashlib.sha256(lock.encode('utf-8')).hexdigest()[:16]
            managed = root / 'installed/env' / digest
            ready = managed / '.miliastra-ready'
            setup = subprocess.run([*command, '--setup'], env=env, capture_output=True, encoding='utf-8', timeout=30)
            self.assertEqual(setup.returncode, 5, setup.stderr)
            self.assertIn('[runtime.uv]', setup.stderr)
            self.assertFalse(ready.exists())

            venv.EnvBuilder(with_pip=False).create(managed)
            site_packages = Path(mcp.__file__).resolve().parents[1]
            (managed / 'Lib/site-packages/fixture.pth').write_text(
                f'import site; site.addsitedir({ascii(str(site_packages))})\n', encoding='utf-8',
            )
            setup = subprocess.run([*command, '--setup'], env=env, capture_output=True, encoding='utf-8', timeout=30)
            self.assertEqual(setup.returncode, 0, setup.stderr)
            self.assertIn(str(managed / 'Scripts/python.exe'), setup.stdout)
            self.assertEqual(Path(env['MILIASTRA_TEST_UV_LOG']).read_text(encoding='utf-8').splitlines(),
                             [str(managed), str(managed)])
            self.assertTrue(ready.is_file())

            # The prepared environment serves MCP directly even when the original uv is unavailable.
            (binaries / 'uv.exe').unlink()
            log.write_text('', encoding='utf-8')
            asyncio.run(lookup())
            self.assertEqual(log.read_text(encoding='utf-8'), '')

    def test_powershell_recovery_reuses_valid_python_and_checks_target_before_registration(self):
        import mcp

        with tempfile.TemporaryDirectory(prefix='miliastra 保留版本 ') as temporary:
            root = Path(temporary)
            project, outputs = root / '工程', root / '产物'
            project.mkdir()
            outputs.mkdir()
            node = shutil.which('node')
            env = {**isolated_windows_path(Path(node).parent, root), 'MILIASTRA_TEST_NODE': node}
            old, current = '1.0.0', '1.1.0'
            records = {}
            for version in (old, current):
                retained = root / 'versions/codex' / version
                scripts = retained / 'miliastra-wonderland/scripts'
                scripts.mkdir(parents=True)
                shutil.copyfile(ROOT / 'pyproject.toml', scripts.parent / 'pyproject.toml')
                runtime = retained / 'runtime'
                python = runtime / 'Scripts/python.exe'
                config = retained / 'runtime.json'
                records[version] = {'version': version, 'home': str(retained), 'config': str(config),
                                    'python': str(python), 'marketplace': version}
                installer.save(config, {'schema': 1, 'python': str(python),
                                        'project_root': str(project), 'output_root': str(outputs)})
                # Run the actual state transitions against a test registry, with the real target smoke.
                (scripts / 'install_plugin.py').write_text(f"""
import argparse, json, os, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, {str(ROOT / 'scripts')!r})
import install_plugin as installer

args = argparse.Namespace(action=sys.argv[1], project=None, outputs=None, **{{
    key[2:]: value for key, value in zip(sys.argv[2::2], sys.argv[3::2])
}})
registry = Path(args.root) / 'test-registration.json'

def mark(action, record):
    state = installer.read_json(registry)
    getattr(state, action)(record['version'])
    installer.save(registry, state)

with patch.object(installer, 'preflight', return_value=('test-client', os.environ['MILIASTRA_TEST_NODE'])), \\
     patch.object(installer, 'ensure_codex_active', side_effect=lambda _, row: mark('append', row)), \\
     patch.object(installer, 'retire_codex_registration', side_effect=lambda _, row: mark('remove', row)):
    result = installer.operate(args)
print(json.dumps({{'bootstrap': sys.executable, **result}}))
""", encoding='utf-8')
                if version == old:
                    venv.EnvBuilder(with_pip=False).create(runtime)
                    site_packages = Path(mcp.__file__).resolve().parents[1]
                    (runtime / 'Lib/site-packages/test-dependencies.pth').write_text(
                        f'import site; site.addsitedir({ascii(str(site_packages))})\n', encoding='utf-8',
                    )
                    marker = scripts / 'fail-smoke'
                    marker.touch()
                    (scripts / 'install_smoke.py').write_text(f"""
import json, runpy, sys
from pathlib import Path
if Path(__file__).with_name('fail-smoke').exists():
    sys.exit('injected target smoke failure')
config = Path(sys.argv[sys.argv.index('--config') + 1])
assert Path(sys.executable) == Path(json.loads(config.read_text(encoding='utf-8'))['python'])
sys.path.insert(0, {str(ROOT / 'scripts')!r})
runpy.run_path({str(ROOT / 'scripts/install_smoke.py')!r}, run_name='__main__')
""", encoding='utf-8')
                else:
                    self.assertFalse(python.exists())

            state = root / 'codex.json'
            registry = root / 'test-registration.json'
            installer.save(state, {'schema': 1, 'current': records[current], 'history': [records[old]]})
            installer.save(registry, [current])
            original = state.read_bytes()
            rollback = {'Agent': 'codex', 'Root': str(root), 'Action': 'rollback', 'Version': old}
            smoke_failed = powershell_install(env, **rollback)
            self.assertNotEqual(smoke_failed.returncode, 0)
            self.assertIn('injected target smoke failure', smoke_failed.stderr)
            self.assertEqual(state.read_bytes(), original)
            self.assertEqual(installer.read_json(registry), [current])

            marker.unlink()
            explicit_failed = powershell_install(env, **rollback, Python=str(root / 'missing.exe'))
            self.assertNotEqual(explicit_failed.returncode, 0)
            self.assertIn('[runtime.python]', explicit_failed.stderr)
            self.assertIn(f"-Version '{old}'", explicit_failed.stderr)
            self.assertEqual(state.read_bytes(), original)

            broken = Path(records[current]['python'])
            broken.parent.mkdir(parents=True)
            broken.write_bytes(b'invalid executable for the recovery test')
            recovered = powershell_install(env, **rollback)
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            receipts = [json.loads(line) for line in recovered.stdout.splitlines() if line.startswith('{')]
            self.assertEqual(receipts[-2]['stdio'], 'passed', recovered.stdout)
            self.assertEqual(Path(receipts[-1]['bootstrap']).resolve(), Path(records[old]['python']).resolve())
            self.assertEqual(receipts[-1]['rolled_back'], old)
            self.assertEqual(installer.read_json(state)['current'], records[old])
            self.assertEqual(installer.read_json(registry), [old])

            target_python = Path(records[old]['python'])
            target_python.rename(target_python.with_suffix('.disabled'))
            system_env = {**env, 'PATH': os.pathsep.join([env['PATH'], str(Path(sys.executable).parent)])}
            uninstall = {'Agent': 'codex', 'Root': str(root), 'Action': 'uninstall'}
            for next_env, options in ((system_env, {}), (env, {'Python': sys.executable})):
                removed = powershell_install(next_env, **uninstall, **options)
                self.assertEqual(removed.returncode, 0, removed.stderr)
                result = json.loads(removed.stdout.splitlines()[-1])
                self.assertTrue(result['registration_removed'])
                self.assertEqual(Path(result['bootstrap']), Path(sys.executable))
                self.assertIsNone(installer.read_json(state)['current'])
                self.assertEqual(installer.read_json(registry), [])


class ProtocolTests(unittest.TestCase):
    def test_locked_targets_are_separate_from_interpreter_dependency_checks(self):
        import runtime_policy

        with patch.object(runtime_policy.sys, 'platform', 'linux'), \
                patch.object(runtime_policy.platform, 'machine', return_value='x86_64'), \
                patch.object(runtime_policy.platform, 'libc_ver', return_value=('glibc', '2.39')) as libc:
            self.assertTrue(runtime_policy.supported_platform())
            libc.return_value = ('musl', '1.2')
            self.assertFalse(runtime_policy.supported_platform())
        with patch.object(runtime_policy, 'version', return_value='0'):
            with self.assertRaisesRegex(ValueError, 'mcp=='):
                runtime_policy.probe()

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_launcher_discovers_virtualenv_path_and_prepared_runtime(self):
        import mcp
        from miliastra.mcp.workspace import data_directory

        with tempfile.TemporaryDirectory(prefix='miliastra 启动 ') as temporary:
            home = Path(temporary)
            env = isolated_windows_path(home, home / 'explicit')
            env.pop('MILIASTRA_WONDERLAND_INSTALL_ROOT')
            env.update(LOCALAPPDATA=temporary, HOME=temporary, XDG_DATA_HOME=str(home / 'xdg'))
            windows = os.name == 'nt'
            root = home / 'Miliastra Wonderland' if windows else home / 'xdg/miliastra-wonderland'
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(data_directory(), root)
                if not windows:
                    os.environ['XDG_DATA_HOME'] = 'relative'
                    self.assertEqual(data_directory(), home / '.local/share/miliastra-wonderland')

            digest = hashlib.sha256((ROOT / 'uv.lock').read_text('utf-8').encode()).hexdigest()[:16]
            managed = root / ('env' if windows else 'env/linux-x64') / digest
            venv.EnvBuilder(with_pip=False).create(managed)
            exe = managed / ('Scripts/python.exe' if windows else 'bin/python')
            command = [shutil.which('node'), str(ROOT / 'scripts/mcp_launcher.cjs'), '--check']

            def check(**variables):
                return subprocess.run(command, env={**env, **variables}, capture_output=True,
                                      encoding='utf-8', timeout=30)

            # An explicit interpreter with missing packages must fail even when PATH has a good one.
            broken = check(MILIASTRA_WONDERLAND_PYTHON=str(exe), PATH=str(Path(sys.executable).parent))
            self.assertEqual(broken.returncode, 2, broken.stderr)
            self.assertIn('Python 依赖版本需匹配锁定版本', broken.stderr)
            installed = Path(mcp.__file__).resolve().parents[1]
            site = managed / ('Lib' if windows else f'lib/python{sys.version_info.major}.{sys.version_info.minor}')
            (site / 'site-packages/fixture.pth').write_text(
                f'import site; site.addsitedir({ascii(str(installed))})\n', encoding='utf-8',
            )
            for options in ({'VIRTUAL_ENV': str(managed)}, {'PATH': str(exe.parent)}):
                result = check(**options)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(str(exe.parent), result.stdout)
            (managed / '.miliastra-ready').touch()
            prepared = check()
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            self.assertIn(str(exe), prepared.stdout)

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_bound_python_probe_can_be_slow_without_extending_discovery(self):
        with tempfile.TemporaryDirectory(prefix='miliastra-python-probe-') as temporary:
            folder = Path(temporary)
            python = folder / ('python.exe' if os.name == 'nt' else 'python3')
            python.touch()
            binding = folder / 'runtime.json'
            binding.write_text(json.dumps({'schema': 1, 'python': str(python)}), encoding='utf-8')
            preload = folder / 'probe.cjs'
            preload.write_text(
                """
const child = require('node:child_process');
child.spawnSync = (file, args, options) => {
  if (file !== process.env.MW_FIXTURE_PYTHON) return {status: null, error: new Error('missing')};
  if (process.env.MW_FIXTURE_DELAY === 'error') return {status: 1, stderr: 'fixture version conflict'};
  if (options.timeout < Number(process.env.MW_FIXTURE_DELAY)) {
    return {status: null, error: Object.assign(new Error('fixture timeout'), {code: 'ETIMEDOUT'})};
  }
  return {status: 0, stdout: JSON.stringify(file)};
};
""", encoding='utf-8',
            )
            node = shutil.which('node')
            env = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('MILIASTRA_WONDERLAND_', 'UGC_'))
                   and key.upper() not in ('PATH', 'VIRTUAL_ENV', 'NODE_OPTIONS')}
            env.update(PATH=temporary, MILIASTRA_WONDERLAND_INSTALL_ROOT=temporary,
                       MW_FIXTURE_PYTHON=str(python))
            selected = {'MILIASTRA_WONDERLAND_PYTHON': str(python)}
            configured = {'MILIASTRA_WONDERLAND_RUNTIME_CONFIG': str(binding)}
            cases = [
                ('explicit path', selected, '6000', ''),
                ('runtime binding', configured, '6000', ''),
                ('discovery', {}, '6000', '5 秒内未完成（ETIMEDOUT）'),
                ('configured timeout', selected, '16000', '15 秒内未完成（ETIMEDOUT）'),
                ('dependency error', selected, 'error', 'fixture version conflict'),
            ]
            command = [node, '--require', str(preload), str(ROOT / 'scripts/mcp_launcher.cjs'), '--check']
            for name, config, delay, failure in cases:
                with self.subTest(name=name):
                    result = subprocess.run(command, env={**env, **config, 'MW_FIXTURE_DELAY': delay},
                                            capture_output=True, encoding='utf-8', timeout=10)
                    if failure:
                        self.assertEqual(result.returncode, 2, result.stderr)
                        self.assertIn('[runtime.python]', result.stderr)
                        self.assertIn(failure, result.stderr)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertIn('Python 环境通过版本、依赖和导入检查', result.stdout)

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_launcher_rejects_invalid_explicit_python(self):
        with tempfile.TemporaryDirectory(prefix='ugc launcher ') as temporary:
            env = {**os.environ, 'MILIASTRA_WONDERLAND_INSTALL_ROOT': temporary, 'MILIASTRA_WONDERLAND_PYTHON': 'relative.exe'}
            env.pop('MILIASTRA_WONDERLAND_RUNTIME_CONFIG', None)
            env.pop('MILIASTRA_WONDERLAND_PLUGIN_DATA', None)
            result = subprocess.run(['node', str(ROOT / 'scripts/mcp_launcher.cjs')],
                                    env=env, capture_output=True, text=True, encoding='utf-8', timeout=10)
            self.assertEqual((result.returncode, result.stdout), (2, ''))
            self.assertIn('指定的 Python 路径无效', result.stderr)
            self.assertIn('MILIASTRA_WONDERLAND_PYTHON 需使用绝对路径', result.stderr)

    @unittest.skipUnless(sys.platform == 'win32' and shutil.which('node'), 'Windows Node.js required')
    def test_launcher_skips_unusable_retained_version_directory(self):
        with tempfile.TemporaryDirectory(prefix='ugc 版本目录 ') as temporary:
            root = Path(temporary).resolve()
            install = root / 'install'
            stray = install / 'versions' / 'codex'
            stray.parent.mkdir(parents=True)
            stray.write_text('not a directory', encoding='ascii')
            binding = root / 'runtime.json'
            installer.save(binding, {'schema': 1, 'python': sys.executable})
            command = [shutil.which('node'), str(ROOT / 'scripts/mcp_launcher.cjs'), '--check']
            env = isolated_windows_path(root, install)
            env['MILIASTRA_WONDERLAND_RUNTIME_CONFIG'] = str(binding)
            result = subprocess.run(command, env=env, capture_output=True, encoding='utf-8', timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Python 环境通过版本、依赖和导入检查', result.stdout)
            self.assertEqual(stray.read_text(encoding='ascii'), 'not a directory')

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_standalone_check_reuses_runtime_failure(self):
        with tempfile.TemporaryDirectory(prefix='ugc 自检 ') as temporary:
            env = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('MILIASTRA_WONDERLAND_', 'UGC_'))
                   and key.upper() not in ('PATH', 'VIRTUAL_ENV')}
            env.update(PATH=temporary, MILIASTRA_WONDERLAND_INSTALL_ROOT=str(Path(temporary) / 'install'))
            command = [shutil.which('node'), str(ROOT / 'scripts/mcp_launcher.cjs')]
            serve = subprocess.run(command, env=env, capture_output=True, encoding='utf-8', timeout=15)
            check = subprocess.run([*command, '--check'], env=env, capture_output=True, encoding='utf-8', timeout=15)
            self.assertEqual((serve.returncode, check.returncode, serve.stdout), (2, 2, ''))
            self.assertEqual(serve.stderr, check.stderr)
            self.assertIn('插件启动文件齐全', check.stdout)
            self.assertIn('未找到可用的 uv', check.stdout)
            self.assertIn('[runtime.python] 未找到可用的 Python 运行环境', check.stderr)
            self.assertIn('uv --version', check.stderr)
            if os.name == 'nt':
                self.assertIn('PATH 上未找到可探测的 python.exe', check.stderr)
                self.assertIn('PATH 上未找到 py.exe', check.stderr)
            else:
                self.assertIn('PATH 上未找到可探测的 python3 或 python', check.stderr)
                self.assertNotIn('py.exe', check.stderr)
            self.assertFalse((Path(temporary) / 'install').exists())

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_runtime_binding_supplies_environment_the_client_did_not_pass(self):
        # Codex starts MCP servers with a fixed set of variables, so runtime.json carries the rest.
        script = "process.argv[2]='--check';require(process.env.LAUNCHER)"
        with tempfile.TemporaryDirectory(prefix='miliastra-binding-') as temporary:
            data = Path(temporary)
            base = {key: value for key, value in os.environ.items() if not key.startswith('MILIASTRA_WONDERLAND_')}
            base.update(LAUNCHER=str(ROOT / 'scripts/mcp_launcher.cjs'), LOCALAPPDATA=temporary,
                        MILIASTRA_WONDERLAND_PLUGIN_DATA=temporary)

            def check(environment, **client):
                (data / 'runtime.json').write_text(json.dumps({'schema': 1, 'environment': environment}),
                                                   encoding='utf-8')
                return subprocess.run([shutil.which('node'), '-e', script], env={**base, **client},
                                      capture_output=True, encoding='utf-8', timeout=30).stderr

            relative = {'MILIASTRA_WONDERLAND_INSTALL_ROOT': 'relative-root'}
            self.assertIn('MILIASTRA_WONDERLAND_INSTALL_ROOT 需使用绝对路径', check(relative))
            self.assertNotIn('需使用绝对路径', check(relative, MILIASTRA_WONDERLAND_INSTALL_ROOT=temporary))
            self.assertIn('environment 只能填写', check({'PATH': temporary}))

    @unittest.skipUnless(shutil.which('node'), 'Node.js required')
    def test_standalone_check_reports_incomplete_plugin(self):
        with tempfile.TemporaryDirectory(prefix='ugc 不完整插件 ') as temporary:
            scripts = Path(temporary) / 'scripts'
            scripts.mkdir()
            launcher = scripts / 'mcp_launcher.cjs'
            shutil.copyfile(ROOT / 'scripts' / launcher.name, launcher)
            result = subprocess.run(['node', str(launcher), '--check'], capture_output=True,
                                    encoding='utf-8', timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertIn('不完整插件', result.stdout)
            self.assertIn('[install.files] 插件缺少启动所需文件', result.stderr)
            self.assertIn('pyproject.toml', result.stderr)

    @unittest.skipUnless(sys.platform == 'win32' and shutil.which('powershell.exe'), 'Windows PowerShell required')
    def test_standalone_check_resolves_node_without_module_autoload(self):
        with tempfile.TemporaryDirectory(prefix='ugc 自检 PATH ') as temporary:
            root = Path(temporary)
            binaries = root / 'bin'
            binaries.mkdir()
            module = root / 'modules' / 'LookupFixture'
            module.mkdir(parents=True)
            marker = root / 'module-imported'
            (module / 'LookupFixture.psm1').write_text(
                "[IO.File]::WriteAllText($env:MILIASTRA_LOOKUP_MARKER, 'imported')\n"
                "function node { }\nExport-ModuleMember -Function node\n",
                encoding='ascii',
            )
            powershell = shutil.which('powershell.exe')
            env = isolated_windows_path(binaries, root / 'install')
            env.update(
                PSMODULEPATH=os.pathsep.join((str(module.parent), str(Path(powershell).parent / 'Modules'))),
                PSMODULEANALYSISCACHEPATH=str(root / 'module-cache'),
                PATHEXT='.COM;.EXE;.BAT;.CMD',
                MILIASTRA_LOOKUP_MARKER=str(marker),
            )
            script = ROOT / 'scripts' / 'check-install.ps1'
            incomplete = root / 'incomplete' / script.name
            incomplete.parent.mkdir()
            shutil.copyfile(script, incomplete)
            command = [powershell, '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File']
            shim = ('@echo off\r\nif not "%~2"=="--check" exit /b 3\r\n'
                    'echo Node shim received --check\r\nexit /b 17\r\n')
            missing = ('[runtime.node] 当前 PowerShell 的 PATH 找不到 Node.js', 'node --version')
            cases = (
                ('missing launcher', incomplete, 2, ('[install.files] 插件缺少 MCP 启动脚本',)),
                ('missing Node', script, 2, missing),
                ('node.cmd', script, 17, ('Node shim received --check',)),
            )
            for name, entry, exit_code, messages in cases:
                with self.subTest(case=name):
                    marker.unlink(missing_ok=True)
                    if name == 'node.cmd':
                        (binaries / name).write_bytes(shim.encode('ascii'))
                    # File output lets us wait for PowerShell's exit without waiting for pipe EOF.
                    # TemporaryFile also defers deletion until inherited handles are closed.
                    timed_out = None
                    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
                        try:
                            result = subprocess.run(
                                [*command, str(entry)], env=env, stdin=subprocess.DEVNULL,
                                stdout=stdout, stderr=stderr, timeout=15,
                            )
                        except subprocess.TimeoutExpired as exc:
                            timed_out = exc.timeout
                        stdout.seek(0)
                        stderr.seek(0)
                        output = stdout.read()
                        errors = stderr.read()
                    if timed_out is not None:
                        self.fail(
                            f'PowerShell -File {entry.name} did not exit within {timed_out}s.\n'
                            f'Stdout: {output.decode("utf-8", errors="replace")}\n'
                            f'Stderr: {errors.decode("utf-8", errors="replace")}'
                        )
                    self.assertEqual(result.returncode, exit_code, errors.decode('utf-8'))
                    text = output.decode('utf-8')
                    for message in messages:
                        self.assertIn(message, text)
                    self.assertFalse(marker.exists(), 'Node lookup imported an unrelated PowerShell module')

    def test_release_descriptors(self):
        core = installer.read_json(ROOT / 'plugin.json')
        self.assertEqual(core['$schema'], PLUGIN_SCHEMA)
        self.assertEqual(core['name'], 'miliastra-wonderland')
        version = core['version']
        claude = installer.read_json(ROOT / '.claude-plugin/plugin.json')
        self.assertEqual((claude['name'], claude['version']), (core['name'], version))
        self.assertEqual(set(core['extensions']), {'com.openai'})
        self.assertEqual(core['extensions']['com.openai']['interface']['displayName'], 'Miliastra Wonderland')
        bundle = installer.read_json(ROOT / 'package.json')
        self.assertEqual((bundle['name'], bundle['version']), ('dsh-miliastra-wonderland', version))
        self.assertEqual(bundle['publishConfig']['access'], 'public')
        self.assertEqual(bundle['exports']['./locale/*.json'], './locale/*.json')
        english = installer.read_json(ROOT / 'locale/en.json')['meta']
        chinese = installer.read_json(ROOT / 'locale/zh.json')['meta']
        self.assertEqual(set(english), set(chinese))
        self.assertEqual(english['title'], 'Miliastra Wonderland')
        self.assertEqual(chinese['title'], '千星奇域开发插件')
        self.assertEqual(english['description'], bundle['description'])
        self.assertNotRegex(english['description'], r'[\u3400-\u9fff]')
        self.assertRegex(chinese['description'], r'[\u3400-\u9fff]')
        for relative, anchor, data in (
            ('mcp.json', '${PLUGIN_ROOT}', '${PLUGIN_DATA}'),
            ('.mcp.json', '${CLAUDE_PLUGIN_ROOT}', '${CLAUDE_PLUGIN_DATA}'),
        ):
            with self.subTest(config=relative):
                descriptor = installer.read_json(ROOT / relative)
                if relative == 'mcp.json':
                    self.assertEqual(set(descriptor), {'$schema', 'mcpServers'})
                    self.assertEqual(descriptor['$schema'], installer.MCP_SCHEMA)
                expected = {
                    'type': 'stdio', 'command': 'node',
                    'args': [anchor + '/scripts/mcp_launcher.cjs'],
                    'env': {'MILIASTRA_WONDERLAND_PLUGIN_DATA': data},
                }
                self.assertEqual(descriptor['mcpServers'], {installer.MCP_NAME: expected})
        names = {'miliastra-editor': 'Miliastra Editor', 'miliastra-graph-code': 'Miliastra Graph Code',
                 'miliastra-gil': 'Miliastra GIL', 'miliastra-assets': 'Miliastra Assets'}
        self.assertEqual({path.parent.name for path in (ROOT / 'skills').glob('*/SKILL.md')}, names.keys())
        for identity, title in names.items():
            skill = ROOT / 'skills' / identity
            self.assertIn(f'name: {identity}\n', (skill / 'SKILL.md').read_text(encoding='utf-8'))
            self.assertIn(f'display_name: "{title}"', (skill / 'agents/openai.yaml').read_text(encoding='utf-8'))
        for identity in ('miliastra-editor', 'miliastra-graph-code', 'miliastra-gil'):
            rules = (ROOT / 'skills' / identity / 'SKILL.md').read_text(encoding='utf-8')
            self.assertIn('「局内存档」', rules, identity)
            self.assertIn('读档重置', rules, identity)
        self.assertTrue((ROOT / 'scripts/mcp_launcher.cjs').is_file())
        self.assertTrue((ROOT / 'references/README.md').is_file())

    def test_generated_configs_preserve_native_contracts(self):
        home = Path.cwd() / 'prepared with spaces 托管'
        config = home / 'runtime.json'
        node = str(home / 'bin/node.exe')
        for agent in installer.AGENTS:
            with self.subTest(agent=agent):
                market, files = installer.marketplace_files(agent, '3.8.0', node, config)
                if agent == 'claude-code':
                    self.assertIn(Path('.claude-plugin/marketplace.json'), files)
                    server, = files[Path('miliastra-wonderland/.mcp.json')]['mcpServers'].values()
                    self.assertEqual(server['args'], ['${CLAUDE_PLUGIN_ROOT}/scripts/mcp_launcher.cjs'])
                    self.assertEqual(server['env']['MILIASTRA_WONDERLAND_RUNTIME_CONFIG'], str(config))
                    self.assertNotIn(Path('miliastra-wonderland/mcp.json'), files)
                else:
                    data = files[Path('miliastra-wonderland/mcp.json')]
                    self.assertEqual(data['$schema'], installer.MCP_SCHEMA)
                    server, = data['mcpServers'].values()
                    self.assertEqual(server['command'], 'node')
                    self.assertEqual(server['env']['MILIASTRA_WONDERLAND_RUNTIME_CONFIG'], str(config))
                    if agent == 'agent-plugins':
                        self.assertIsNone(market)
                        self.assertEqual(len(files), 1)
                    else:
                        self.assertIn(Path('.claude-plugin/marketplace.json'), files)
                        self.assertEqual(len(files), 2)

    @unittest.skipUnless(sys.platform == 'win32', 'Windows installer required')
    def test_uninstall_recovers_client_registration_without_node(self):
        for agent, command in (('codex', 'codex'), ('claude-code', 'claude')):
            with self.subTest(agent=agent), tempfile.TemporaryDirectory(prefix='ugc 卸载 ') as temporary:
                root = Path(temporary)
                state = root / (agent + '.json')
                record = {'version': '1.3.3', 'marketplace': 'miliastra-test'}
                installer.save(state, {'schema': 1, 'current': record, 'history': []})
                args = argparse.Namespace(
                    action='uninstall', agent=agent, root=root, version=record['version'],
                    project=None, outputs=None, resume=False,
                )
                with (
                    patch.object(installer.shutil, 'which',
                                 side_effect=lambda name: 'client' if name == command else None) as which,
                    patch.object(installer, 'run') as run,
                    patch.object(installer, 'retire_codex_registration') as retire_codex,
                    patch.object(installer, 'retire_claude_registration') as retire_claude,
                ):
                    self.assertTrue(installer.operate(args)['registration_removed'])
                    which.assert_called_once_with(command)
                    retire = retire_codex if agent == 'codex' else retire_claude
                    retire.assert_called_once_with('client', record)
                    # Only the preflight probe runs; registration changes go through the retire helper.
                    run.assert_called_once_with(['client', 'plugin', '--help'], capture_output=True)
                self.assertEqual(installer.read_json(state), {'schema': 1, 'current': None, 'history': [record]})

    def fake_claude(self, markets, plugins, changes, failures=()):
        failures = list(failures)

        def run(command, **kwargs):
            if command[0] != 'claude':
                return subprocess.CompletedProcess(command, 0)
            action = tuple(command[2:])
            if action == ('marketplace', 'list', '--json'):
                return subprocess.CompletedProcess(command, 0, json.dumps(markets))
            if action == ('list', '--json'):
                return subprocess.CompletedProcess(command, 0, json.dumps(plugins))
            if failures and action == failures[0]:
                failures.pop(0)
                raise subprocess.CalledProcessError(1, command, stderr='interrupted')
            changes.append(action)
            if action[:2] == ('marketplace', 'add'):
                name = 'miliastra-' + Path(action[2]).name
                markets.append({'name': name, 'source': 'directory', 'path': action[2]})
            elif action[0] == 'install':
                version = action[1].rsplit('-', 1)[-1]
                plugins.append({'id': action[1], 'version': version, 'scope': 'user', 'enabled': True})
            elif action[0] == 'uninstall':
                plugins[:] = [row for row in plugins if row['id'] != action[1]]
            elif action[:2] == ('marketplace', 'remove'):
                markets[:] = [row for row in markets if row['name'] != action[2]]
            return subprocess.CompletedProcess(command, 0)
        return run

    def claude_records(self, root, *versions):
        records = []
        for version in versions:
            home = root / 'versions/claude-code' / version
            home.mkdir(parents=True)
            (home / 'runtime.json').write_text('{}', encoding='utf-8')
            records.append({'version': version, 'home': str(home), 'config': str(home / 'runtime.json'),
                            'python': 'python', 'marketplace': 'miliastra-' + version})
        return records

    def test_claude_uninstall_tolerates_registration_removed_in_client(self):
        for removed in ('plugin', 'both'):
            with self.subTest(removed=removed), tempfile.TemporaryDirectory(prefix='ugc 卸载 ') as temporary:
                root = Path(temporary).resolve()
                record, = self.claude_records(root, '1.4.3')
                state = root / 'claude-code.json'
                installer.save(state, {'schema': 1, 'current': record, 'history': []})
                markets = [] if removed == 'both' else [
                    {'name': record['marketplace'], 'source': 'directory', 'path': record['home']}]
                changes = []
                args = argparse.Namespace(action='uninstall', agent='claude-code', root=root,
                                          version=record['version'], project=None, outputs=None, resume=False)
                with (
                    patch.object(installer, 'preflight', return_value=('claude', None)),
                    patch.object(installer, 'run', side_effect=self.fake_claude(markets, [], changes)),
                ):
                    self.assertTrue(installer.operate(args)['registration_removed'])
                expected = [] if removed == 'both' else [('marketplace', 'remove', record['marketplace'])]
                self.assertEqual(changes, expected)
                self.assertEqual(markets, [])
                self.assertEqual(installer.read_json(state), {'schema': 1, 'current': None, 'history': [record]})

    def test_claude_rollback_resumes_interrupted_retirement(self):
        with tempfile.TemporaryDirectory(prefix='ugc 回退 ') as temporary:
            root = Path(temporary).resolve()
            old, new = self.claude_records(root, '1.4.2', '1.4.3')
            state = root / 'claude-code.json'
            installer.save(state, {'schema': 1, 'current': new, 'history': [old]})
            markets = [{'name': new['marketplace'], 'source': 'directory', 'path': new['home']}]
            new_id = installer.MCP_NAME + '@' + new['marketplace']
            plugins = [{'id': new_id, 'version': new['version'], 'scope': 'user', 'enabled': True}]
            changes = []
            args = argparse.Namespace(action='rollback', agent='claude-code', root=root, version=old['version'],
                                      project=None, outputs=None, resume=False)
            fake = self.fake_claude(markets, plugins, changes, failures=[('uninstall', new_id)])
            with (
                patch.object(installer, 'preflight', return_value=('claude', 'node')),
                patch.object(installer, 'run', side_effect=fake),
            ):
                with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                    installer.operate(args)
                journal = installer.read_json(state)
                self.assertEqual(journal['current'], old)
                self.assertEqual(journal['pending_rollback_retirement'], new)
                args.action = 'uninstall'
                with self.assertRaisesRegex(ValueError, 'Claude Code 回退'):
                    installer.operate(args)
                args.action = 'rollback'
                self.assertEqual(installer.operate(args)['rolled_back'], old['version'])
            self.assertEqual([row['name'] for row in markets], [old['marketplace']])
            self.assertEqual([row['id'] for row in plugins], [installer.MCP_NAME + '@' + old['marketplace']])
            self.assertEqual(installer.read_json(state), {'schema': 1, 'current': old, 'history': [new]})

    def test_same_version_install_distinguishes_active_and_retained(self):
        version = installer.read_json(ROOT / 'plugin.json')['version']
        for agent in ('codex', 'claude-code'):
            with self.subTest(agent=agent), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary).resolve()
                root = directory / "安装 '工作区' ’"
                relative_script = Path('versions') / agent / version / 'miliastra-wonderland/install.ps1'
                script = root / relative_script
                script.parent.mkdir(parents=True)
                shutil.copyfile(ROOT / 'install.ps1', script)
                archive = directory / 'bundle.zip'
                with zipfile.ZipFile(archive, 'w') as output:
                    output.write(script, 'install.ps1')
                config = script.parent.parent / 'runtime.json'
                original_config = {'project_root': str(directory / 'project'), 'output_root': str(directory / 'outputs')}
                installer.save(config, original_config)
                args = argparse.Namespace(
                    action='install', agent=agent, root=root, version=version, resume=False,
                    archive=archive, sha256=installer.archive_sha256(archive),
                    project=original_config['project_root'], outputs=original_config['output_root'],
                )
                record = {'version': version, 'home': str(config.parent), 'config': str(config),
                          'marketplace': 'miliastra-wonderland-download-' + agent, 'archive_sha256': args.sha256}
                state_path = root / (agent + '.json')
                active = {'schema': 1, 'current': record, 'history': []}
                installer.save(state_path, active)

                with (
                    patch.object(installer, 'preflight', return_value=('client', 'node')),
                    patch.object(installer, 'run') as run,
                    patch.object(installer, 'retire_codex_registration'),
                    patch.object(installer, 'retire_claude_registration'),
                ):
                    with self.assertRaises(ValueError) as enabled:
                        installer.operate(args)
                    self.assertIn(f'版本 {version} 已启用', str(enabled.exception))
                    self.assertNotIn('-Action rollback', str(enabled.exception))
                    self.assertEqual(installer.read_json(state_path), active)
                    run.assert_not_called()

                    args.action = 'uninstall'
                    self.assertTrue(installer.operate(args)['registration_removed'])
                    retained = {'schema': 1, 'current': None, 'history': [record]}
                    self.assertEqual(installer.read_json(state_path), retained)
                    run.reset_mock()

                    args.action = 'install'
                    with self.assertRaises(ValueError) as stopped:
                        installer.operate(args)
                    message = str(stopped.exception)
                    self.assertIn(f'版本 {version} 已停用，安装文件仍保留', message)
                    quoted_root = str(root).replace("'", "''").replace('’', '’’')
                    quoted_script = Path(quoted_root) / relative_script
                    self.assertEqual(
                        message.splitlines()[-1],
                        f"& '{quoted_script}' -Agent {agent} -Action rollback -Version {version} -Root '{quoted_root}'",
                    )
                    self.assertEqual(installer.read_json(state_path), retained)
                    self.assertEqual(installer.read_json(config), original_config)
                    self.assertEqual(script.read_bytes(), (ROOT / 'install.ps1').read_bytes())
                    run.assert_not_called()

    @staticmethod
    def installer_fixture(root, *extras):
        archive = root / 'bundle.zip'
        requirements = ['plugin.json', '.claude-plugin/plugin.json',
                        'mcp.json', '.mcp.json', 'LICENSE', 'scripts/runtime-requirements.lock',
                        'scripts/mcp_launcher.cjs', 'vendor/beyond/bundle.json', *extras]
        with zipfile.ZipFile(archive, 'w') as output:
            for relative in requirements:
                output.write(ROOT / relative, 'miliastra-wonderland/' + relative)
            for skill in (ROOT / 'skills').glob('*/SKILL.md'):
                output.write(skill, 'miliastra-wonderland/' + skill.relative_to(ROOT).as_posix())
        return archive

    def test_claude_activation_resumes_without_repeating_registration(self):
        self.exercise_claude_recovery(upgrade=False)

    def test_failed_registration_query_does_not_echo_other_plugins(self):
        failure = subprocess.CalledProcessError(1, ['claude'], output='unrelated plugin configuration')
        with patch.object(installer, 'run', side_effect=failure), self.assertRaises(RuntimeError) as caught:
            installer.run_plugin('claude', 'Claude Code', 'list', '--json')
        self.assertNotIn(failure.stdout, str(caught.exception))
        self.assertIn('退出码 1', str(caught.exception))

    def test_claude_upgrade_finishes_retirement_without_duplicate_history(self):
        self.exercise_claude_recovery(upgrade=True)

    def exercise_claude_recovery(self, *, upgrade):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='安装恢复 '))).resolve()
        archive = self.installer_fixture(directory)
        version = installer.read_json(ROOT / 'plugin.json')['version']
        args = argparse.Namespace(action='install', agent='claude-code', root=directory / 'installed',
                                  version=version, project=directory / 'project', outputs=directory / 'outputs',
                                  archive=archive, sha256=installer.archive_sha256(archive), resume=False)
        args.project.mkdir()
        home = args.root / 'versions' / args.agent / version
        journal, config = home / 'installation-pending.json', home / 'runtime.json'
        state = args.root / 'claude-code.json'
        market, _ = installer.marketplace_files(args.agent, version, 'node', config)
        selector = installer.MCP_NAME + '@' + market
        changes, markets, plugins = [], [], []
        failures = [('marketplace', 'add'), ('install', selector)]
        if upgrade:
            old_home = home.parent / '1.0.0'
            old_home.mkdir(parents=True)
            old_market, _ = installer.marketplace_files(args.agent, old_home.name, 'node', old_home / 'runtime.json')
            old_selector = installer.MCP_NAME + '@' + old_market
            old = {'version': old_home.name, 'marketplace': old_market, 'home': str(old_home)}
            markets.append({'name': old_market, 'source': 'directory', 'path': str(old_home)})
            plugins.append({'id': old_selector, 'version': old_home.name, 'scope': 'user', 'enabled': True})
            installer.save(state, {'schema': 1, 'current': old, 'history': []})
            failures.append(('marketplace', 'remove'))
        before = state.read_bytes() if upgrade else None

        def run(command, **kwargs):
            if command[0] != 'claude':
                if Path(command[4]).name == 'configure_runtime.py':
                    installer.save(config, {'project_root': str(args.project), 'output_root': str(args.outputs),
                                            'python': str(home / 'runtime/Scripts/python.exe')})
                return
            action = tuple(command[2:])
            if action == ('marketplace', 'list', '--json'):
                return subprocess.CompletedProcess(command, 0, json.dumps(markets))
            if action == ('list', '--json'):
                return subprocess.CompletedProcess(command, 0, json.dumps(plugins))
            if failures and action[:2] == failures[0]:
                failures.pop(0)
                raise subprocess.CalledProcessError(1, command, stderr='interrupted')
            changes.append(action)
            if action == ('marketplace', 'add', str(home)):
                markets.insert(0, {'name': market, 'source': 'directory', 'path': str(home)})
            elif action == ('install', selector):
                plugins.insert(0, {'id': selector, 'version': version, 'scope': 'user', 'enabled': True,
                                   'readFromFolder': str(home / installer.MCP_NAME)})
            elif upgrade and action == ('uninstall', old_selector):
                self.assertEqual(plugins.pop()['id'], old_selector)
            elif upgrade and action == ('marketplace', 'remove', old_market):
                self.assertEqual(markets.pop()['name'], old_market)
            else:
                self.fail(f'Unexpected registration change: {action}')
            return subprocess.CompletedProcess(command, 0)

        self.enterContext(patch.object(installer, 'preflight', return_value=('claude', 'node')))
        self.enterContext(patch.object(installer, 'run', side_effect=run))
        with self.assertRaisesRegex(ValueError, 'Claude Code.*-Resume'):
            installer.operate(args)
        self.assertEqual(installer.read_json(journal)['phase'], 'activation')
        self.assertEqual(state.read_bytes() if state.exists() else None, before)
        with self.assertRaisesRegex(ValueError, '版本目录已存在'):
            installer.operate(args)
        args.resume = True
        with self.assertRaisesRegex(ValueError, 'interrupted'):
            installer.operate(args)
        self.assertEqual(changes, [('marketplace', 'add', str(home))])

        markets[0]['path'] = str(directory)
        with self.assertRaisesRegex(ValueError, '来源不一致'):
            installer.operate(args)
        markets[0]['path'] = str(home)
        descriptor = home / 'miliastra-wonderland/.mcp.json'
        original = descriptor.read_bytes()
        installer.save(descriptor, {})
        with self.assertRaisesRegex(ValueError, '与 ZIP 或安装器配置不一致'):
            installer.operate(args)
        descriptor.write_bytes(original)

        save = installer.save

        def interrupt_state_write(path, data):
            if path == state:
                raise OSError('state interrupted')
            save(path, data)

        with patch.object(installer, 'save', side_effect=interrupt_state_write):
            with self.assertRaisesRegex(ValueError, 'state interrupted'):
                installer.operate(args)
        self.assertEqual(state.read_bytes() if state.exists() else None, before)
        plugins[0]['scope'] = 'project'
        with self.assertRaisesRegex(ValueError, '安装范围'):
            installer.operate(args)
        plugins[0]['scope'] = 'user'
        expected = [('marketplace', 'add', str(home)), ('install', selector)]
        if upgrade:
            with self.assertRaisesRegex(ValueError, 'interrupted'):
                installer.operate(args)
            self.assertEqual(installer.read_json(state)['current']['marketplace'], market)
            self.assertTrue(journal.exists())
            expected.extend([('uninstall', old_selector), ('marketplace', 'remove', old_market)])
        self.assertEqual(installer.operate(args)['installed'], version)
        self.assertEqual(changes, expected)
        self.assertEqual(installer.read_json(state)['current']['marketplace'], market)
        self.assertEqual(installer.read_json(state)['history'], [old] if upgrade else [])
        self.assertFalse(journal.exists())

    def test_manual_modes_do_not_register_or_overwrite(self):
        for agent in installer.MANUAL_AGENTS:
            with self.subTest(agent=agent), tempfile.TemporaryDirectory(prefix='ugc 准备 ') as temp:
                root = Path(temp)
                writeback_template = Path('scripts/native-nodes.json')
                archive = self.installer_fixture(root, writeback_template.as_posix())
                project = root / 'test project'
                project.mkdir()
                args = argparse.Namespace(action='install', agent=agent, root=root / 'installed',
                                          version=installer.read_json(ROOT / 'plugin.json')['version'],
                                          project=project, outputs=root / 'outputs', archive=archive,
                                          sha256='0' * 64, resume=False)
                with patch.object(installer, 'preflight', return_value=(None, 'node')), \
                        patch.object(installer, 'ensure_claude_active') as claude_activate, \
                        patch.object(installer, 'ensure_codex_active') as codex_activate, \
                        patch.object(installer, 'extract', wraps=installer.extract) as extract, \
                        patch.object(installer, 'run') as run:
                    with self.assertRaisesRegex(ValueError, 'SHA-256 校验失败'):
                        installer.operate(args)
                    self.assertFalse(args.root.exists())
                    args.sha256 = installer.archive_sha256(archive)
                    run.side_effect = [None, RuntimeError('smoke failed')]
                    with self.assertRaisesRegex(RuntimeError, 'smoke failed'):
                        installer.operate(args)
                    home = args.root / 'versions' / agent / args.version
                    self.assertFalse((home / 'preparation.json').exists())
                    self.assertFalse((args.root / (agent + '.json')).exists())
                    args.resume = True
                    run.side_effect = None
                    result = installer.operate(args)
                    self.assertEqual(result['registration'], 'pending_host_registration')
                    self.assertEqual(result['agent_host_load'], 'not_checked')
                    self.assertEqual(Path(result['plugin_directory']), home / 'miliastra-wonderland')
                    self.assertEqual((home / 'miliastra-wonderland' / writeback_template).read_bytes(),
                                     (ROOT / writeback_template).read_bytes())
                    self.assertEqual(extract.call_count, 2)
                    windows_root = PureWindowsPath('C:/Users') / ('a' * 8) / 'AppData/Local/Miliastra Wonderland'
                    for call in extract.call_args_list:
                        staging = call.args[2]
                        self.assertFalse(staging.exists())
                        projected = windows_root / staging.relative_to(args.root.resolve()).as_posix()
                        sample = projected / 'miliastra-wonderland' / writeback_template.as_posix()
                        self.assertLess(len(str(sample).encode('utf-16-le')) // 2, 260, str(sample))
                    self.assertIn('--adapter', run.call_args.args[0])
                    self.assertFalse((home / 'installation-pending.json').exists())
                    with self.assertRaisesRegex(ValueError, '文件已准备好'):
                        installer.operate(args)
                    claude_activate.assert_not_called()
                    codex_activate.assert_not_called()


if __name__ == '__main__':
    unittest.main()

"""Optional LuaLS type check of client Lua: annotations, line wrapping and report shape."""

import asyncio
import hashlib
import json
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lua_host import compile_errors, lua_execute
from miliastra.client import luals
from miliastra.client.check import check
from miliastra.mcp.bridge import Bridge

ROOT = Path(__file__).resolve().parents[1]
ANNOTATIONS = ROOT / 'vendor/miliastra-lua-api'


class AnnotationSourceTest(unittest.TestCase):
    def test_bundled_files_match_recorded_source(self):
        source = json.loads((ANNOTATIONS / 'SOURCE.json').read_text('utf-8'))
        self.assertEqual(source['license'], 'MIT')
        bundled = {
            path.relative_to(ANNOTATIONS).as_posix()
            for path in ANNOTATIONS.rglob('*')
            if path.is_file() and path.name != 'SOURCE.json'
        }
        self.assertEqual(bundled, set(source['files']))
        self.assertIn('LICENSE', bundled)
        for name, digest in source['files'].items():
            data = (ANNOTATIONS / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest['sha256'], name)


class WrapLongLinesTest(unittest.TestCase):
    def test_short_code_is_unchanged(self):
        code = 'local a = {1, 2}\nprint(a)\n'
        text, positions, long_line = luals.wrap_long_lines(code)
        self.assertEqual(text, code)
        self.assertEqual(positions, [(1, 0), (2, 0), (3, 0)])
        self.assertFalse(long_line)

    def test_long_line_breaks_only_outside_strings_and_comments(self):
        head = 'local s = "a,b,\\\n,c" .. [==[x,]]y,]==] -- c,d\n'
        data = 'local t = {' + ','.join(['"x,y"'] * 3000) + '}; missing()\n'
        code = head + data
        text, positions, long_line = luals.wrap_long_lines(code)
        self.assertFalse(long_line)
        self.assertEqual(text.replace('\n', ''), code.replace('\n', ''))
        self.assertLess(max(len(line) for line in text.split('\n')), luals.LINE_LIMIT)
        self.assertEqual(text.split('\n')[:2], code.split('\n')[:2])
        self.assertEqual(compile_errors([text]), [None])
        # Every new line maps back to the original line and column.
        lines = code.split('\n')
        for number, piece in enumerate(text.split('\n')):
            line, offset = positions[number]
            self.assertEqual(lines[line - 1][offset:offset + len(piece)], piece)

    def test_single_long_string_is_reported(self):
        code = 'local s = "' + 'a' * 12000 + '"\n'
        text, _, long_line = luals.wrap_long_lines(code)
        self.assertEqual(text, code)
        self.assertTrue(long_line)


class ReportTest(unittest.TestCase):
    CODE = b'local box = game.InstantiateClientUIControl(1, nil)\nbox:SetVisible("yes")\n'

    def test_type_check_is_opt_in(self):
        report = check(self.CODE, 'lua')
        self.assertEqual(report['checks']['types'], 'not_checked')
        self.assertNotIn('type_check', report)
        self.assertNotIn('luals_missing', {step['code'] for step in report['next_steps']})

    def test_missing_luals_is_not_checked_and_keeps_status(self):
        with patch.object(luals, 'find', return_value=(None, 'not_found')):
            report = check(self.CODE, 'lua', check_types=True)
        self.assertEqual(report['status'], 'passed')
        self.assertEqual(report['checks']['types'], 'not_checked')
        self.assertEqual(report['type_check']['reason'], 'not_found')
        self.assertIn('luals_missing', {step['code'] for step in report['next_steps']})

    def test_syntax_errors_skip_type_check(self):
        with patch.object(luals, 'find', return_value=(None, 'not_found')):
            report = check(b'function broken(', 'lua', check_types=True)
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['checks']['types'], 'not_applicable')

    def test_only_completed_checks_produce_a_verdict(self):
        diagnostic = {'message': 'unknown', 'code': 'undefined-global',
                      'range': {'start': {'line': 0, 'character': 1}}}
        uri = 'file:///workspace/script_0.lua'
        cases = [
            (2, None, 'not_checked'), (2, '[]', 'not_checked'),
            (1, '{}', 'not_checked'), (0, None, 'not_checked'), (0, '', 'not_checked'),
            (0, 'null', 'not_checked'), (0, '[{}]', 'not_checked'),
            (1, json.dumps({uri: [{'range': None}]}), 'not_checked'),
            (1, json.dumps({'file:///other.lua': [diagnostic]}), 'not_checked'),
            (1, json.dumps({uri: [diagnostic]}), 'warnings'), (0, '[]', 'passed'),
        ]
        for code, output, expected in cases:
            def run(command, **kwargs):
                if output is not None:
                    logs = Path(kwargs['cwd']) / 'logs'
                    logs.mkdir()
                    (logs / 'check.json').write_text(output, encoding='utf-8')
                return subprocess.CompletedProcess(command, code)

            with (self.subTest(code=code, output=output),
                  patch.object(luals, 'find', return_value=(Path('lua-language-server'), 'env')),
                  patch.object(luals, '_version', return_value='3.19.4'),
                  patch.object(luals.subprocess, 'run', side_effect=run)):
                report = check(self.CODE, 'lua', check_types=True)
                self.assertEqual(report['status'], 'passed')
                self.assertEqual(report['checks']['types'], expected)
                if expected == 'not_checked':
                    self.assertNotIn('types', report['scripts'][0])
                    self.assertIn(report['type_check']['reason'], ('check_failed', 'unreadable_output'))

    def test_mcp_discovers_luals_outside_worker(self):
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as home:
            script = Path(folder) / 'test.lua'
            script.write_bytes(self.CODE)
            (Path(home) / '.vscode/extensions').mkdir(parents=True)
            # Node runs the Lua compiler; the language server must still not be found on PATH.
            env = {'HOME': home, 'USERPROFILE': home, 'PATH': folder + os.pathsep + str(Path(shutil.which('node')).parent)}
            for configured, reason in (('', 'not_found'), (str(script.with_suffix('.missing')), 'env_invalid')):
                with self.subTest(reason=reason), patch('os.environ', {**os.environ, **env, luals.ENV: configured}):
                    report = asyncio.run(Bridge(folder, folder).call('client_check', {
                        'input': str(script), 'check_types': True,
                    }))
                    self.assertEqual(report['status'], 'passed', report.get('error'))
                    self.assertEqual(report['result']['type_check']['reason'], reason)

    def test_luals_findings_are_advisory(self):
        if luals.find()[0] is None:
            self.skipTest('lua-language-server is not installed')
        report = check(self.CODE + b'undefinedThing()\n', 'lua', check_types=True)
        self.assertEqual(report['status'], 'passed')
        self.assertEqual(report['checks']['types'], 'warnings')
        found = {(d['code'], d['line']) for d in report['scripts'][0]['types']['diagnostics']}
        self.assertIn(('param-type-mismatch', 2), found)
        self.assertIn(('undefined-global', 3), found)
        self.assertEqual(report['type_check']['annotations']['name'], 'miliastra-lua-api')
        clean = check(b'local box = game.InstantiateClientUIControl(1, nil)\nbox:SetVisible(true)\n',
                      'lua', check_types=True)
        self.assertEqual(clean['checks']['types'], 'passed')
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'test.lua'
            script.write_bytes(self.CODE + b'undefinedThing()\n')
            with patch('os.environ', {**os.environ, luals.ENV: str(luals.find()[0])}):
                mcp = asyncio.run(Bridge(folder, folder).call('client_check', {
                    'input': str(script), 'check_types': True,
                }))
            self.assertEqual(mcp['status'], 'passed', mcp.get('error'))
            self.assertEqual(mcp['result']['type_check']['tool']['found_by'], 'env')
            self.assertEqual(mcp['result']['scripts'][0]['types'], report['scripts'][0]['types'])


if __name__ == '__main__':
    unittest.main()

"""Playback over the real software worker. No UI automation or native game required."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from authoring_io import PLUGIN, read_json, sha_file, write_json
from beyond_backend import run
from beyond_native import extract_native_archive, NATIVE_BINARY, read_native_lock
from playtest_session import _digest, read_recording


class RecordingTests(unittest.TestCase):
    def test_invalid_input_is_not_forwarded_to_studio(self):
        with tempfile.TemporaryDirectory() as td:
            file = Path(td) / 'recording.json'
            binding = {'kind': 'project', 'backend_sha256': 'b'*64, 'spec_sha256': 'a'*64,
                       'artifact_sha256': 'c'*64}
            data = {'format': 'miliastra-playtest', 'schema': 1, 'binding': binding,
                    'timeline': {'canvas': {'id': 'pc-16-9', 'width': 1600, 'height': 900},
                                 'case': {'format': 'qxqy-autotest', 'version': 1, 'asserts': [],
                                          'events': [], 'playerCount': 1, 'duration': 0},
                                 'points': [{'kind': k, 'event': 0, 'note': None, 'paint': '0'*64, 'image': None,
                                             'frame': 0, 'at': 0, 'pointer': None, 'recent_logs': [], 'text_sha256': 'f'*64,
                                             'changes': [], 'change_count': 0}
                                            for k in ('start', 'end')], 'batches': [[0, 0, None]]}}
            write_json(file, {**data, 'checksum': _digest(data)})
            self.assertEqual(read_recording(file, binding, False)[1], sha_file(file))
            for changes in [
                {'case': {**data['timeline']['case'], 'asserts': [{'kind': 'lua', 'source': 'invalid'}]}},
                {'batches': [[0, 1, None]]},
                {'batches': [[-1, 0, None]]},
                {'points': []},
                {'points': [{**p, 'image': '../outside'} for p in data['timeline']['points']]},
                {'points': [{**p, 'pointer': 'bad'} for p in data['timeline']['points']]},
                {'points': [{**p, 'at': -1} for p in data['timeline']['points']]},
                {'case': {**data['timeline']['case'], 'steps': []}},
            ]:
                changed = {**data, 'timeline': {**data['timeline'], **changes}}
                write_json(file, {**changed, 'checksum': _digest(changed)})
                with self.assertRaises(ValueError):
                    read_recording(file, binding, True)
            write_json(file, {**data, 'checksum': 'wrong'})
            with self.assertRaisesRegex(ValueError, '校验值'):
                read_recording(file, binding, False)


class SoftwarePlaytestTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='mw-play-')
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = self.root / '界面'
        shutil.copytree(PLUGIN / 'samples/beyond-button', self.project)
        self.spec = self.project / 'preview.json'
        self.recorded = self.project / '记录'
        self.recording = self.recorded / 'recording.json'
        self.output = self.root / 'outputs'
        self.output.mkdir()
        archive = os.environ.get('MILIASTRA_TEST_BEYOND_ARCHIVE')
        backend = PLUGIN / 'vendor/beyond'
        if archive:
            native = self.root / 'native'
            extract_native_archive(read_native_lock(backend), Path(archive), native)
            self.enterContext(patch('os.environ', {**os.environ, 'MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT': str(native)}))
        elif not (backend / NATIVE_BINARY).is_file():
            self.skipTest('Provide the pinned Canvas ZIP for Studio playback tests.')

    def capture(self, chunks):
        def play(command, env, *, record):
            lines = ''.join(json.dumps(request) + '\n' for request in chunks)
            proc = subprocess.run(command, input=lines, capture_output=True, encoding='utf-8',
                                  env=env, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout.splitlines()[-1]), {'saved': True})
            return record, False

        with patch('preview_player.play_window', play):
            return run(self.spec, None, None, preview=True, interactive=True, record=self.recorded)

    def test_same_tick_drag_mark_and_exact_replay(self):
        comment = '位置 </script><script>throw Error()</script>'
        receipt = self.capture([
            {'start': True, 'events': []},
            {'events': [['down', 800, 450], ['up', 800, 450]], 'note': comment},
            {'events': [['down', 800, 450], ['move', 830, 459]]},
            {'events': [['up', 900, 499]], 'save': True},
        ])
        self.assertEqual(receipt['status'], 'closed')
        self.assertEqual(receipt['recording_sha256'], sha_file(self.recording))
        self.assertEqual(receipt['event_count'], 5)
        self.assertEqual(receipt['mark_count'], 1)
        self.assertEqual(receipt['release_count'], 2)
        self.assertEqual(receipt['gameplay'], 'not_checked')
        self.assertNotIn(comment, (self.recorded / 'review.html').read_text(encoding='utf-8'))
        case = read_json(self.recorded / 'case.json')
        self.assertEqual(case['asserts'], [])
        self.assertEqual(case['events'][0]['t'], case['events'][1]['t'])
        report = read_json(self.recorded / 'review.json')
        self.assertEqual(report['format'], 'miliastra-playtest-review')
        self.assertEqual(report['points'][1]['recent_logs'][-1]['text'], 'Button clicked')
        self.assertEqual(report['points'][1]['pointer']['down']['control']['name'], 'Action')
        self.assertEqual(report['points'][2]['note'], comment)
        self.assertEqual(report['points'][3]['pointer']['x'], 900)
        target = self.output / 'again'
        rerun = run(self.spec, None, target, preview=True, recording=self.recording)
        self.assertEqual(rerun['difference_count'], 0)
        self.assertEqual(rerun['recording_sha256'], receipt['recording_sha256'])
        self.assertEqual(rerun['original_recording_sha256'], receipt['recording_sha256'])
        self.assertEqual((rerun['host'], rerun['editor']), ('not_checked', 'not_checked'))
        with self.assertRaises(ValueError):
            run(self.spec, None, target, preview=True, recording=self.recording)

    def test_canvas_change_is_rejected_even_for_comparison(self):
        self.capture([{'events': [], 'start': True}, {'events': [], 'save': True}])
        path = self.project / 'project.json'
        write_json(path, {**read_json(path), 'canvasId': 'mobile-16-9'})
        target = self.output / 'compare'
        with self.assertRaisesRegex(ValueError, '画布'):
            run(self.spec, None, target, preview=True, recording=self.recording, compare=True)
        self.assertFalse(target.exists())

    def test_text_can_change_without_any_pixels_changing(self):
        from level_authoring import compile_spec

        def build(value):
            script = self.project / 'label.lua'
            script.write_text(f'''function OnStart()
                local label = game.InstantiateClientUIControl(TEMPLATES.Caption, script.object)
                label.name = "ShortLabel"
                label:SetSizeDelta(250, 8)
                label:SetActive(true)
                label:SetVisible(true)
                label.adaptiveFontSize = false
                label.fontSize = 36
                label.text = "{value}"
            end''', encoding='utf-8')
            raw, bindings = compile_spec({
                'schema': 'miliastra-level-spec/v1', 'id': 'label', 'root_script': script.name,
                'scripts': [{'name': script.name, 'source': script.name, 'templates_as': 'TEMPLATES'}],
                'templates': [{'name': 'Caption', 'kind': 'text', 'size': [250, 8]}],
            }, self.project)
            level = self.project / 'level.gil'
            level.write_bytes(raw)
            mount = {'source': level.name, 'sha256': sha_file(level)}
            root = bindings['root_guid']
            write_json(self.spec, {'schema': 2, 'case': {},
                                  'gil': {**mount, 'canvas': 'pc-16-9', 'root_guid': root, 'template_names': ['Caption']},
                                  'scripts': [{**mount, 'mapping': script.name, 'control_guid': root, 'path': 'label'}]})

        build('1')
        self.capture([{'start': True, 'events': []}, {'save': True, 'events': []}])
        build('3')
        result = run(self.spec, None, self.output / 'text', preview=True, recording=self.recording, compare=True)
        self.assertEqual(result['first_difference']['fields'], ['control_text'])
        self.assertEqual(result['original']['image'], result['observation']['image'])
        self.assertTrue(result['observation']['changes'][0]['no_visible_lines'])

    def test_unrecorded_and_discarded_sessions_have_no_output(self):
        with patch('preview_player.play_window', return_value=None):
            for record in (None, self.recorded):
                result = run(self.spec, None, None, preview=True, interactive=True, record=record)
                self.assertNotIn('recording', result)
                self.assertFalse(self.recorded.exists())

    def test_mcp_rejects_stale_build_and_compares_same_input(self):
        from mcp import Client, StdioServerParameters
        self.capture([{'events': [], 'start': True},
                      {'events': [['down', 800, 450], ['up', 800, 450]], 'save': True}])
        path = self.project / 'project.json'
        scene = read_json(path)
        button = scene['root']['children'][0]['children'][0]
        button['transformByPlatform']['KEYBOARD']['offset']['x'] = 300
        write_json(path, scene)
        server = StdioServerParameters(
            command=sys.executable,
            args=['-B', '-X', 'utf8', str(PLUGIN / 'scripts/qianxing.py'), 'mcp', 'serve',
                  '--project', str(self.project), '--output-root', str(self.output)],
            env={**os.environ, 'MILIASTRA_WONDERLAND_PLUGIN_DATA': str(self.root / 'data')},
        )

        async def exercise():
            async with Client(server) as client:
                args = {'spec': self.spec.name, 'sha256': sha_file(self.spec), 'preview': True,
                        'recording': str(self.recording), 'recording_sha256': sha_file(self.recording),
                        'output': '对照'}
                for invalid in ({}, {'recording_sha256': '0'*64}, {'preview': False},
                                {'recording': str(self.root / 'outside.json')}):
                    result = await client.call_tool('simulate', {**args, **invalid})
                    if invalid:
                        self.assertTrue(result.is_error, result)
                    else:
                        self.assertEqual(result.structured_content['status'], 'failed', result)
                        self.assertIn('--compare', result.structured_content['error'])
                    self.assertFalse((self.output / '对照').exists())
                outcome = await client.call_tool('simulate', {**args, 'compare': True})
                response = outcome.structured_content
                self.assertEqual(response['status'], 'passed', response)
                self.assertEqual(sum(block.type == 'image' for block in outcome.content), 2)
                self.assertIn('首处差异', outcome.content[-2].text)
                self.assertIn('picture', response['result']['first_difference']['fields'])
                self.assertEqual(response['result']['first_target_difference']['index'], 1)
                changes = read_json(self.output / '对照/review.json')['differences']
                self.assertTrue(any('pressed_control' in d['fields'] for d in changes))
                self.assertNotIn('qianxing-mcp-', json.dumps(response))
                self.assertEqual(response['outputs_sha256']['review.html'],
                                 sha_file(self.output / '对照/review.html'))
        asyncio.run(exercise())


if __name__ == '__main__':
    unittest.main()

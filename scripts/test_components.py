"""Behavior factories, independent overrides and real GIL observations for anonymous controls."""
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from authoring_io import PLUGIN, read_json, sha, sha_file, write_json
from beyond_backend import run
from beyond_native import extract_native_archive, NATIVE_BINARY, read_native_lock
from miliastra.client.components import compile_components, revise
from miliastra.client.component_review import compare_instances
from production_core import start_project, inspect_client_project, produce


def blueprint(mounts='bind(COMPONENTS.one, -200)\n    bind(COMPONENTS.two, 200)'):
    return {
        'id': 'IndependentControls',
        'templates': [{'kind': 'text', 'name': 'Label'}, {'kind': 'area', 'name': 'Area'}],
        'case': {'events': [], 'asserts': [{'kind': 'log', 'contains': 'mounted'}]},
        'components': {'instances': {
            name: {'type': 'counter@1', 'controls': {'input': name+'Input', 'value': name+'Value'}}
            for name in ('one', 'two')}},
        'lua': '''
local function bind(item, x, action)
    local function create(template, name)
        local c = game.InstantiateClientUIControl(template, script.object)
        c.name = name
        c:SetAnchorMin(0.5,0.5)
        c:SetAnchorMax(0.5,0.5)
        c:SetPivot(0.5,0.5)
        c:SetSizeDelta(180,100)
        c:SetAnchoredPosition(x,0)
        c:SetActive(true)
        c:SetVisible(true)
        return c
    end
    local text = create(TEMPLATES.Label, item.controls.value)
    text.text = tostring(item.get())
    local input = create(TEMPLATES.Area, item.controls.input)
    input.raycastTarget = true
    input:AddCursorEventListener(Enum.CursorEventType.CursorClick, function()
        text.text = tostring((action or item.trigger)())
    end)
end
function OnStart()
    script.object.showCursor = true
    ''' + mounts + '''
    print("mounted")
end
''',
    }


class ComponentTests(unittest.TestCase):
    def test_mcp_instances_drop_only_recoverable_fields(self):
        from miliastra.mcp.bridge import compact_instances
        with tempfile.TemporaryDirectory() as directory:
            full = start_project('kit', Path(directory)/'v1', game={'kit': 'confirm@1'})['instances']
        compact = compact_instances(full)
        self.assertLess(len(json.dumps(compact)), len(json.dumps(full)))
        self.assertNotIn('definition_sha256', json.dumps(compact))
        goal = compact['Track']['parameters']['goal']
        self.assertEqual((goal['value'], goal['source'], goal['definition_default']), (6, 'project', 4))
        amount = compact['Track']['parameters']['amount']
        self.assertNotIn('definition_default', amount)
        self.assertEqual(amount['default'], full['Track']['parameters']['amount']['definition_default'])
        self.assertEqual(compact['Track']['interface'], full['Track']['interface'])
        self.assertEqual(compact['Track']['members']['gate']['parameters']['initial']['definition_default'], False)

    def test_factories_are_private_and_reset_preserves_other_parameters(self):
        from lupa.lua53 import LuaRuntime
        spec = revise(None, {'components': {
            'defaults': {'counter@1': {'step': 2}},
            'instances': {'a': {'type': 'counter@1'}, 'b': {'type': 'counter@1', 'overrides': {'initial': 7}},
                          'flag': {'type': 'toggle@1', 'overrides': {'initial': True}}},
        }})
        edited = revise(spec, {'edits': {'b': {'set': {'step': 4}}, 'flag': {'set': {'initial': False}}}})
        raw, meta = compile_components(edited, b'return COMPONENTS')
        items = LuaRuntime().execute(raw)
        self.assertEqual((items.a.trigger(), items.b.trigger(), items.a.get()), (2, 11, 2))
        self.assertIs(items.flag.get(), False)
        self.assertIs(items.flag.trigger(), True)
        self.assertEqual(items.b.reset(), 7)
        self.assertEqual(items.b.trigger(), 11)  # Gameplay reset retains the authored step.
        self.assertEqual(meta['instances']['b']['parameters']['step']['source'], 'override')
        self.assertEqual(meta['instances']['b']['parameters']['step']['default_source'], 'project')
        restored = revise(edited, {'edits': {'b': {'reset': ['step']}}})
        raw, meta = compile_components(restored, b'return COMPONENTS')
        self.assertEqual(LuaRuntime().execute(raw).b.trigger(), 9)
        self.assertEqual(meta['instances']['b']['parameters']['step']['source'], 'project')
        self.assertEqual(restored['instances']['b']['overrides'], {'initial': 7})
        self.assertEqual(edited['instances']['b']['overrides']['step'], 4)
        self.assertEqual(spec['instances']['flag']['overrides']['initial'], True)

    def test_custom_definition_and_hostile_string_are_data(self):
        from lupa.lua53 import LuaRuntime
        text = '引号 "\\\n"); error("not executable") --'
        spec = revise(None, {'components': {
            'definitions': {'tag@2': {
                'parameters': {'title': {'type': 'string', 'default': text},
                               'ratio': {'type': 'number', 'default': 0.25, 'min': 0, 'max': 1}},
                'lua': 'return {title = params.title, ratio = params.ratio}'}},
            'instances': {'first': {'type': 'tag@2'}},
        }})
        spec = revise(spec, {'edits': {'next': {'add': {'type': 'tag@2', 'overrides': {'ratio': 0.7}}}}})
        items = LuaRuntime().execute(compile_components(spec, b'return COMPONENTS')[0])
        self.assertEqual((items.first.title, items.first.ratio, items.next.ratio), (text, 0.25, 0.7))

    def test_invalid_parameters_and_conflicting_operations_are_atomic(self):
        spec = revise(None, blueprint())
        original = deepcopy(spec)
        for edit in [{'absent': {'set': {'step': 2}}}, {'two': {'set': {'unexpected': 0}}},
                     {'two': {'reset': ['initial']}}, {'two': {'set': {'step': 7}, 'reset': ['step']}},
                     {'two': {'add': {'type': 'counter@1'}}}, {'new': {'add': {'type': 'counter@2'}}},
                     {'extra': {'add': {'type': 'toggle@1', 'controls': {'hit': 'twoInput'}}}},
                     *({'two': {'set': {'step': value}}} for value in (True, 1.5, 0, '2', None, 2**54))]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                compile_components(revise(spec, {'edits': edit}), b'')
            self.assertEqual(spec, original)

    def test_stale_files_and_edited_generated_lua_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'
            receipt = start_project('components', source, game=blueprint())
            revision = receipt['revision_arguments']
            edit = {'edits': {'two': {'set': {'step': 6}}}}
            with self.assertRaisesRegex(ValueError, '不匹配'):
                start_project(out=root/'stale', game={**edit, 'base_script_sha256': '0'*64}, **revision)
            compiled = source / 'compiled.lua'
            compiled.write_bytes(compiled.read_bytes()+b'\n-- hand edit\n')
            with self.assertRaises(ValueError):
                start_project(out=root/'revision', game=edit, **revision)
            with self.assertRaisesRegex(ValueError, 'compiled.lua'):
                inspect_client_project(source/'job.json')
            with self.assertRaisesRegex(ValueError, 'compiled.lua'):
                produce(source/'job.json', root/'build')
            self.assertEqual(list(root.iterdir()), [source])
            self.assertTrue(compiled.read_bytes().endswith(b'-- hand edit\n'))

    def test_unexpected_changes_and_missing_observations_are_explicit(self):
        spec = revise(None, blueprint())
        def binding(value):
            _, data = compile_components(value, b'')
            return {'component_map': {**data, 'project': 'demo', 'layout_sha256': '0'*64}}
        a = binding(spec)
        b = binding(revise(spec, {'edits': {'two': {'set': {'step': 2}}}}))
        base = {'controls': {name+slot: {'state': 'old', 'status': 'observed', 'pressed': slot=='Input'}
                             for name in ('one','two') for slot in ('Input','Value')}}
        changed = deepcopy(base)
        changed['controls']['twoValue']['state'] = 'new'
        def compare():
            return compare_instances(a, b, [base], [changed])
        self.assertEqual(compare()['status'], 'within_observations')
        changed['controls']['twoInput']['pressed'] = False
        self.assertEqual(compare()['status'], 'incomplete')
        changed['controls']['twoInput']['pressed'] = True
        changed['controls']['oneValue']['state'] = 'unexpected'
        self.assertEqual((compare()['status'], compare()['outside']), ('outside', ['one']))
        for status in ('ambiguous','missing'):
            changed['controls']['oneValue'] = {'status': status}
            self.assertEqual(compare()['status'], 'incomplete')
        changed = deepcopy(base)
        self.assertEqual(compare()['status'], 'no_effect')
        changed['controls']['oneInput']['pressed'] = False
        base['controls']['oneInput']['pressed'] = False
        self.assertEqual(compare()['status'], 'incomplete')
        b['component_map']['host_sha256'] = 'f'*64
        self.assertEqual(compare()['status'], 'not_comparable')

    def test_override_shields_instance_from_changed_project_default(self):
        spec = revise(None, blueprint())
        spec['instances']['one']['overrides'] = {'step': 4}
        def mapping(default):
            _, data = compile_components({**spec, 'defaults': {'counter@1': {'step': default}}}, b'')
            return {'component_map': {**data, 'project': 'test', 'layout_sha256': '0'*64}}
        a, b = mapping(1), mapping(3)
        before = {'controls': {name+role: {'state': 'old', 'status': 'observed', 'pressed': role == 'Input'}
                               for name in ('one', 'two') for role in ('Input', 'Value')}}
        after = deepcopy(before)
        after['controls']['twoValue']['state'] = 'new'
        result = compare_instances(a, b, [before], [after])
        self.assertEqual(len(result['changes']), 2)
        self.assertEqual(result['targets'], ['two'])
        self.assertEqual(result['status'], 'within_observations')
        after['controls']['oneValue']['state'] = 'unexpected'
        self.assertEqual(compare_instances(a, b, [before], [after])['outside'], ['one'])
        # An explicit override equal to the inherited value changes the origin alone.
        c = mapping(4)
        del spec['instances']['one']['overrides']
        restored = compare_instances(c, mapping(4), [before], [before])
        self.assertEqual(restored['status'], 'same')
        self.assertEqual(restored['targets'], [])
        self.assertEqual(restored['changes'][0]['after']['source'], 'project')

    def test_mcp_create_edit_restore_and_replay(self):
        self._roundtrip(blueprint(), (600, 1000, 600, 1000), 'step', 'two')

    def test_mcp_composition_member_scope_and_restore(self):
        from test_compositions import combined_blueprint
        self._roundtrip(combined_blueprint(), (600, 1000, 600, 1000, 300, 1300), 'amount', 'two/meter')

    def _roundtrip(self, initial, positions, parameter, target_member):
        from mcp import Client, StdioServerParameters
        with tempfile.TemporaryDirectory(prefix='component-') as tmp:
            root = Path(tmp)
            project = root/'project'
            project.mkdir()
            outputs = root/'out'
            outputs.mkdir()
            backend = PLUGIN/'vendor/beyond'
            env = dict(os.environ)
            if archive := env.get('MILIASTRA_TEST_BEYOND_ARCHIVE'):
                extract_native_archive(read_native_lock(backend), Path(archive), root/'native')
                env['MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT'] = str(root/'native')
            elif not (backend / NATIVE_BINARY).is_file():
                self.skipTest('Provide the pinned Canvas ZIP for Studio playback tests.')
            env['MILIASTRA_WONDERLAND_PLUGIN_DATA'] = str(root/'data')
            server = StdioServerParameters(command=sys.executable, env=env, args=[
                '-B', '-X','utf8',str(PLUGIN/'scripts/qianxing.py'), 'mcp','serve',
                '--project', str(project),'--output-root',str(outputs)])

            def drive(command, env, *, record):
                events = [[kind,x,450] for x in positions for kind in ('down','up')]
                messages = [{'start': True, 'events': []}, {'events': events,'save': True}]
                subprocess.run(command, input=''.join(json.dumps(m)+'\n' for m in messages),
                               encoding='utf-8', capture_output=True, env=env, timeout=30, check=True)
                return record, False

            async def exercise():
                async with Client(server) as client:
                    async def call(tool, arguments):
                        response = await client.call_tool(tool, arguments)
                        self.assertFalse(response.is_error, response)
                        self.assertEqual(response.structured_content['status'], 'passed', response)
                        return response.structured_content['result']
                    args = {'starter': 'components'}
                    hashes = []
                    for version, game in [('original', initial), ('delta', {'edits': {'two': {'set': {parameter: 3}}}}),
                                          ('reset', {'edits': {'two': {'reset': [parameter]}}})]:
                        source = await call('project_start', {**args, 'output': version, 'game': game})
                        args = source['revision_arguments']
                        self.assertEqual(len(args['expected_files']), 5)
                        view = await call('project_inspect', {'scope':'source', 'input':args['spec'], 'summary':True})
                        self.assertEqual(view['instances'], source['instances'])
                        if version == 'original' and view['composition_types']:
                            extracted = await call('project_inspect', {
                                'input': args['spec'], 'scope': 'source', 'expected_files': args['expected_files'],
                                'composition': view['composition_types'][0]})
                            self.assertEqual(extracted['recipe'], {'compositions': initial['components']['compositions']})
                        build = await call('produce', source['produce_arguments'])
                        self.assertEqual(build['continuation']['revision_arguments'], args)
                        play = build['play_arguments']
                        hashes.append(build['continuation']['level']['sha256'])
                        if version == 'original':
                            from level_authoring import compile_spec
                            host, bindings = compile_spec({
                                'schema': 'miliastra-level-spec/v1', 'id': 'container',
                                'templates': [{'name': 'Title', 'kind': 'text'}],
                            }, project)
                            target = project/'container.gil'
                            target.write_bytes(host)
                            receipt = build['continuation']['integration_report']
                            plan = await call('native_plan', {
                                'input': str(target), 'sha256': sha(host), 'output': 'proposal',
                                'patch': {'schema': 2, 'prototype': {
                                    'report': receipt['path'], 'sha256': receipt['sha256'],
                                    'mount_guid': bindings['root_guid']}},
                            })
                            apply = plan['apply_arguments']
                            self.assertEqual(sha_file(apply['plan']), apply['plan_sha256'])
                            self.assertEqual(target.read_bytes(), host)
                            with patch('os.environ',env), patch('preview_player.play_window',drive):
                                run(play['spec'], None, None, preview=True, interactive=True, record=project/'take')
                            continue
                        recording = project/'take/recording.json'
                        result = await call('simulate', {**play,'recording':str(recording),
                            'recording_sha256':sha_file(recording),'compare':True,'output':'inspect-'+version})
                        scope = result['component_scope']
                        self.assertEqual(scope['outside'], [])
                        if version == 'delta':
                            self.assertEqual(scope['status'], 'within_observations')
                            self.assertEqual(scope['changed'], [target_member])
                            members = {row['instance']: row for row in scope['instances']}
                            self.assertEqual(members[target_member]['first_difference']['index'], 2)
                            if 'compositions' in scope:
                                self.assertEqual(scope['compositions']['one']['changed'], [])
                                self.assertEqual(scope['compositions']['two']['targets'], [target_member])
                                self.assertEqual(scope['composition_changes'][0]['parameter'], parameter)
                                self.assertEqual(source['member_changes'][0]['instance'], target_member)
                            report = read_json(outputs/'inspect-delta/review.json')
                            self.assertEqual(report['points'][-1]['controls']['oneValue']['text'], '2')
                            self.assertEqual(report['points'][-1]['controls']['twoValue']['text'], '6')
                        else:
                            self.assertEqual((scope['status'], result['difference_count']), ('same',0))
                    self.assertEqual(hashes[0], hashes[2])
                    self.assertNotEqual(hashes[0], hashes[1])
                    config = read_json(play['spec'])
                    config['component_map']['instances']['two']['parameters'][parameter]['value'] = 42
                    write_json(Path(play['spec']).with_name('mismatch.json'), config)
                    with self.assertRaisesRegex(ValueError, '不匹配'):
                        run(Path(play['spec']).with_name('mismatch.json'), None, root/'mismatch', preview=True,
                            recording=recording, compare=True)
            asyncio.run(exercise())


if __name__ == '__main__':
    unittest.main()

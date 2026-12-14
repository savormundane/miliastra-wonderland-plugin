"""Standalone template expansion, sealed-build checks and same-input review."""
import asyncio
from copy import deepcopy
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
from delivery_verify import verify
from miliastra.client.starter_kits import kit_definition, kit_summary
from production_core import ProductionError, inspect_client_project, produce, start_project


class KitEnvironment:
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='starter-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def environment(self):
        backend = PLUGIN/'vendor/beyond'
        env = dict(os.environ)
        if archive := env.get('MILIASTRA_TEST_BEYOND_ARCHIVE'):
            extract_native_archive(read_native_lock(backend), Path(archive), self.root/'native')
            env['MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT'] = str(self.root/'native')
        elif not (backend/NATIVE_BINARY).is_file():
            self.skipTest('Provide the pinned Canvas ZIP for Studio playback tests.')
        env['MILIASTRA_WONDERLAND_PLUGIN_DATA'] = str(self.root/'data')
        return env

    def record_clicks(self, spec, destination, clicks, *, final_gil=None):
        def drive(command, env, *, record):
            events = [[kind,x,y] for x,y in clicks for kind in ('down','up')]
            messages = [{'start': True, 'events': []}, {'events': events, 'save': True}]
            subprocess.run(command, input=''.join(json.dumps(m)+'\n' for m in messages),
                           encoding='utf-8', capture_output=True, env=env, timeout=30, check=True)
            return record, False

        with patch('preview_player.play_window', drive):
            run(spec, None, None, preview=True, interactive=True, record=destination, final_gil=final_gil)
        return destination/'recording.json'


class StarterKitTests(KitEnvironment, unittest.TestCase):
    def test_standalone_revision(self):
        summary = kit_summary()['progress@1']['instances']['Track']
        self.assertEqual(summary['controls']['pause'], 'Track/pause')
        self.assertEqual(summary['parameters']['goal']['max'], 8)
        kit = kit_definition('progress@1')
        kit.update(type='portable@3', id='Independent')
        kit['recipes'].extend([deepcopy(kit['recipes'][0]), kit_definition('confirm@1')['recipes'][1]])
        options = {'kit': kit, 'defaults': {'track@1': {'amount': 2}},
                   'edits': {'Track': {'bind': {'advance': 'Tap'}, 'set': {'amount': 3}}}}
        untouched = deepcopy(options)
        creation = start_project('kit', self.root/'source', game=options)
        self.assertEqual(options, untouched)
        self.assertEqual(creation['kit']['type'], 'portable@3')
        self.assertEqual(creation['kit']['editor'], 'not_checked')
        self.assertEqual(creation['revision_arguments']['starter'], 'components')
        self.assertEqual(set(creation['editable_files']), {'game.lua','compiled.lua','job.json','level.json','play.json'})
        project = shutil.copytree(self.root/'source', self.root/'moved')
        with patch('miliastra.client.starter_catalog.KITS', {}):
            view = inspect_client_project(project/'job.json')
            self.assertEqual(view['composition_types'], ['track@1'])
            self.assertEqual(view['game']['regressions'], kit['regressions'])
            self.assertEqual(view['game']['components']['defaults'], {'track@1': {'amount': 2, 'goal': 4}})
            recipe = inspect_client_project(project/'job.json', composition='track@1')['recipe']
            self.assertEqual(recipe, kit['recipes'][0])
            row = view['instances']['Track']['members']['meter']
            self.assertEqual(row['controls']['input'], 'Tap')
            self.assertEqual(row['parameters']['step']['value'], 3)
            restored = start_project(**view['revision_arguments'], out=self.root/'reset',
                                     game={'edits': {'Track': {'reset': ['amount']}}})
            track = restored['instances']['Track']
            self.assertEqual(track['parameters']['amount']['source'], 'project')
            self.assertEqual(track['members']['meter']['parameters']['step']['value'], 2)
            self.assertEqual(track['controls']['advance'], 'Tap')
            self.assertEqual(restored['editable_files']['play.json'], creation['editable_files']['play.json'])
            (project/'play.json').write_bytes(b'{}')
            with self.assertRaises(ValueError):
                start_project(**view['revision_arguments'], out=self.root/'stale', game={'lua': kit['lua']})
            self.assertFalse((self.root/'stale').exists())

    def test_source_play_and_review_bind_the_supplied_level(self):
        src, build = self.root/'src', self.root/'build'
        start_project('kit', src, game={'kit': 'progress@1'})
        level = build/'level.gil'
        with patch('os.environ', self.environment()):
            produce(src/'job.json', build)
            take = self.record_clicks(src/'play.json', self.root/'take', [(568, 297), (857, 297)], final_gil=level)
            self.assertEqual(read_json(take)['binding']['component_map'], read_json(build/'play.json')['component_map'])
            for name, config in (('repeat', src), ('compare', build)):
                report = run(config/'play.json', None, self.root/name, preview=True, final_gil=level,
                             recording=take, compare=name == 'compare')
                self.assertEqual(report['regressions']['status'], 'passed')
                self.assertEqual(report['rules']['observed'], 2)
            layout = read_json(src/'level.json')
            layout['map_size'] = [9, 10]
            write_json(src/'level.json', layout)
            with self.assertRaisesRegex(ValueError, '--level'):
                run(src/'play.json', None, self.root/'stale', preview=True, final_gil=level,
                    recording=take, compare=True)
            self.assertFalse((self.root/'stale').exists())

    def test_numeric_override_round_trips_with_compiled_source(self):
        kit = kit_definition('progress@1')
        params = kit['recipes'][0]['definitions']['bounded@1']['parameters']
        params['extra'] = {'type': 'number', 'default': 0}
        kit['instances']['Track']['member_overrides'] = {'meter': {'extra': 1}}
        project = start_project('kit', self.root/'src', game={'kit': kit})
        for name, value in (('float', 1.0), ('integer', 1)):
            edit = {'edits': {'Track': {'members': {'meter': {'set': {'extra': value}}}}}}
            project = start_project(**project['revision_arguments'], out=self.root/name, game=edit)
            self.assertEqual(project['member_changes'][0]['parameter'], 'extra')
            view = inspect_client_project(self.root/name/'job.json')
            saved = view['game']['components']['instances']['Track']['member_overrides']['meter']
            self.assertIs(type(saved['extra']), type(value))

    def test_reassemble_from_edited_files_without_catalog(self):
        source, rebuilt = self.root/'source', self.root/'rebuilt'
        start_project('kit', source, game={'kit': 'progress@1'})
        host = source/'game.lua'
        host.write_bytes(host.read_bytes() + b'\n-- hand edited\n')
        job = read_json(source/'job.json')
        job['components']['defaults']['track@1']['amount'] = 3
        (source/'job.json').write_text(json.dumps(job), encoding='utf-8')
        before = {f.name: sha_file(f) for f in source.iterdir()}
        with patch('miliastra.client.starter_catalog.KITS', {}):
            with self.assertRaisesRegex(ValueError, 'compiled.lua'):
                inspect_client_project(source/'job.json')
            result = start_project('components', rebuilt, from_source=source/'job.json')
            self.assertEqual({f.name: sha_file(f) for f in source.iterdir()}, before)
            self.assertEqual(inspect_client_project(rebuilt/'job.json')['instances'], result['instances'])
            self.assertEqual(result['instances']['Track']['parameters']['amount']['value'], 3)
            self.assertTrue((rebuilt/'compiled.lua').read_bytes().endswith(host.read_bytes()))
            four = self.root/'sources'
            shutil.copytree(source, four, ignore=shutil.ignore_patterns('compiled.lua'))
            other = start_project('components', self.root/'copy', from_source=four/'job.json')
            self.assertEqual(result['editable_files'], other['editable_files'])
            (four/'game.lua').write_bytes(b'function invalid(')
            with self.assertRaisesRegex(ValueError, 'Lua'):
                start_project('components', self.root/'invalid', from_source=four/'job.json')
            self.assertFalse((self.root/'invalid').exists())

    def test_invalid_template_is_atomic(self):
        kit = kit_definition('progress@1')
        conflict = deepcopy(kit['recipes'][0])
        conflict['definitions']['bounded@1']['lua'] = 'return {}'
        for index, game in enumerate((
            {'kit': 'progress@2'}, {'kit': {**kit, 'schema': True}}, {'kit': {**kit, 'instances': {}}},
            {'kit': {**kit, 'recipes': [*kit['recipes'], conflict]}},
            {'kit': {**kit, 'instances': {'X': {'type': 'track@2'}}}},
            {'kit': {**kit, 'instances': {'Track': {'type': 'track@1', 'controls': []}}},
             'edits': {'Track': {'bind': {'advance': 'Tap'}}}},
            {'kit': kit, 'defaults': {'track@1': {'goal': 0}}},
            {'kit': kit, 'edits': {'Track': {'bind': {'pause': 'Advance'}}}},
            {'kit': kit, 'regressions': {}},
            {'kit': kit, 'regressions': {'empty': {'events': [], 'asserts': []}}},
            {'kit': kit, 'regressions': {'wrong': {'events': [], 'asserts': [
                {'kind': 'control', 'binding': ['Track', 'missing'], 'field': 'text', 'equals': '0'}]}}},
        )):
            with self.subTest(index=index):
                with self.assertRaises(ValueError):
                    start_project('kit', self.root/'invalid', game=game)
                self.assertFalse((self.root/'invalid').exists())

    def test_use_extracted_recipe_without_builtin_kit(self):
        from test_compositions import combined_blueprint

        env = self.environment()
        game = combined_blueprint()
        original = self.root/'origin'
        start_project('components', original, game=game)
        recipe = inspect_client_project(original/'job.json', composition='pair@1')['recipe']
        components = game.pop('components')
        kit = {**game, 'type': 'custom@2', 'schema': 1, 'title': 'Independent controls',
               'recipes': [recipe], 'instances': components['instances'], 'defaults': {'pair@1': {'amount': 2}},
               'regressions': {'local': {
                   'events': [{'kind': 'click', 'binding': ['one','press']}],
                   'asserts': [{'kind': 'control', 'binding': [name,'readout'], 'field': 'text', 'equals': value}
                               for name, value in [('one', '3'), ('two', '0')]]}}}
        with patch('miliastra.client.starter_catalog.KITS', {}), patch('os.environ', env):
            source = self.root/'portable'
            start_project('kit', source, game={'kit': kit, 'edits': {
                'one': {'set': {'amount': 3}, 'bind': {'press': 'Pulse', 'readout': 'Total'}}}})
            result = produce(source/'job.json', self.root/'out')
            self.assertEqual(result['evidence']['regressions']['cases'][0]['executed'], 2)

    def test_regression_failure_blocks_delivery(self):
        env = self.environment()
        kit = kit_definition('progress@1')
        kit['regressions']['pause']['asserts'][0]['equals'] = '99'
        source = self.root/'source'
        start_project('kit', source, game={'kit': kit})
        with patch('os.environ', env), patch('miliastra.client.starter_catalog.KITS', {}):
            with self.assertRaises(ProductionError) as error:
                produce(source/'job.json', self.root/'bad')
            self.assertFalse((self.root/'bad').exists())
            diagnostic = error.exception.diagnostics[0]
            self.assertEqual(diagnostic['code'], 'regression_failed')
            cases = {case['id']: case for case in diagnostic['cases']}
            self.assertEqual(cases['pause']['failure']['index'], 1)
            self.assertEqual(cases['pause']['failure']['expected'], '99')
            self.assertEqual(cases['restart']['status'], 'passed')
            good = deepcopy(kit['regressions'])
            good['pause']['asserts'][0]['equals'] = '0'
            start_project(**inspect_client_project(source/'job.json')['revision_arguments'],
                          out=self.root/'fixed', game={'regressions': good})
            report = produce(self.root/'fixed/job.json', self.root/'build')
            suite = report['evidence']['regressions']
            self.assertEqual(suite['artifact_scope'], 'final_gil')
            self.assertEqual(suite['artifact_sha256'], sha_file(self.root/'build/level.gil'))
            self.assertTrue(verify(self.root/'build')['passed'])
            sealed = read_json(self.root/'build/play.json')
            sealed['regressions'] = kit['regressions']
            override = self.root/'build/negative.json'
            write_json(override, sealed)
            preview = run(override, None, self.root/'preview', preview=True)
            self.assertEqual(preview['status'], 'failed')
            self.assertEqual(preview['checks']['regressions']['status'], 'failed')
            self.assertEqual(preview['checks']['assertions']['status'], 'passed')

    def test_mcp_kit_production_and_replay(self):
        from mcp import Client, StdioServerParameters
        project, output = self.root/'project', self.root/'output'
        project.mkdir()
        output.mkdir()
        env = self.environment()
        server = StdioServerParameters(command=sys.executable, env=env, args=[
            '-B', '-X', 'utf8', str(PLUGIN/'scripts/qianxing.py'), 'mcp', 'serve',
            '--project', str(project), '--output-root', str(output)])

        async def exercise():
            async with Client(server) as client:
                async def call(tool, **arguments):
                    response = await client.call_tool(tool, arguments)
                    self.assertFalse(response.is_error, response)
                    self.assertEqual(response.structured_content['status'], 'passed', response)
                    return response.structured_content['result']

                first = await call('project_start', starter='kit', output='initial', game={
                    'kit': 'confirm@1', 'defaults': {'track@1': {'goal': 7}},
                    'edits': {'Track': {'bind': {'advance': 'Tap', 'count': 'Value'}}}})
                args = first['revision_arguments']
                info = await call('project_inspect', input=args['spec'], scope='source', summary=True)
                expected = set(kit_summary()['confirm@1']['regressions'])
                self.assertEqual(set(info['regression_cases']), expected)
                self.assertEqual(info['composition_types'], ['confirmation@1', 'track@1'])
                build = await call('produce', **first['produce_arguments'], summary=True)
                self.assertEqual(build['checks']['regressions']['status'], 'passed')
                wiring = build['checks']['wiring']
                self.assertEqual(wiring['startup'], {'status': 'passed', 'control_count': 10})
                self.assertEqual(wiring['artifact_sha256'], build['outputs_sha256']['level.gil'])
                self.assertEqual(wiring['undeclared'], [])
                self.assertTrue(wiring['trace'])
                play = build['play_arguments']
                simulated = await call('simulate', **play, output='repeat')
                suite = simulated['checks']['regressions']
                self.assertEqual({row['id'] for row in suite['cases']}, expected)
                self.assertTrue(all(r['executed'] == r['expected'] > 0 for r in suite['cases']))
                with patch('os.environ', env):
                    take = self.record_clicks(play['spec'], project/'take', [
                        (568,297), (857,297), (568,297), (857,297), (600,108), (1000,108)])
                initial = read_json(project/'take/review.json')
                self.assertEqual(initial['regressions']['status'], 'passed')
                self.assertNotIn('regressions', read_json(take))
                delta = await call('project_start', **args, output='changed',
                                   game={'edits': {'Track': {'set': {'amount': 2}}}})
                revised = await call('produce', **delta['produce_arguments'])
                result = await call('simulate', **revised['play_arguments'], output='compare',
                                    recording=str(take), recording_sha256=sha_file(take), compare=True)
                scope = result['component_scope']
                self.assertEqual(result['regressions']['status'], 'passed')
                self.assertEqual(result['regressions']['artifact_sha256'], revised['continuation']['level']['sha256'])
                self.assertEqual(scope['status'], 'within_observations')
                self.assertEqual(scope['changed'], ['Track/meter'])
                self.assertEqual(scope['outside'], [])
                controls = read_json(output/'compare/review.json')['points'][-1]['controls']
                self.assertEqual(controls['Value']['text'], '2')
                self.assertEqual(controls['Confirm/result']['text'], '暂不可确认')
                # A clean replay can still violate an independently written requirement.
                plan = read_json(play['spec'])
                plan['regressions']['finish']['asserts'][0]['equals'] = 'wrong'
                negative = Path(play['spec']).with_name('negative.json')
                write_json(negative, plan)
                with patch('os.environ', env):
                    check = run(negative, None, self.root/'failed-case', preview=True, recording=take, compare=True)
                self.assertEqual(check['difference_count'], 0)
                self.assertEqual(check['regressions']['status'], 'failed')
                self.assertEqual([c['id'] for c in check['regressions']['cases'] if 'failure' in c], ['finish'])

        asyncio.run(exercise())


if __name__ == '__main__':
    unittest.main()

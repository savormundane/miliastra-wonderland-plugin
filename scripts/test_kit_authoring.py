"""Template selection, source pinning and independent consumption of one exported file."""
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from authoring_io import DiagnosticError, PLUGIN, read_json, sha_file
from beyond_backend import run
from miliastra.client.kit_authoring import project_kit
from miliastra.client.starter_kits import kit_definition
from production_core import inspect_client_project, produce, start_project
from test_compositions import combined_blueprint
from test_starter_kits import KitEnvironment


class KitAuthoringTests(KitEnvironment, unittest.TestCase):
    def source(self, game=None):
        source = self.root/'original'
        if game is None:
            start_project('kit', source, game={'kit': 'confirm@1'})
        else:
            start_project('components', source, game=game)
        path = source/'job.json'
        draft = project_kit(path, self.root/'draft')
        self.assertEqual(draft['selection'], read_json(self.root/'draft/selection.json'))
        return path, draft['selection']

    def test_selection_is_bound_to_source(self):
        source, plan = self.source()
        for field in ('compiled.lua', 'game.lua', 'level.json', 'play.json', 'job.json'):
            with self.subTest(field=field):
                changed = deepcopy(plan)
                changed['expected_files'][field] = '0'*64
                with self.assertRaisesRegex(ValueError, field):
                    project_kit(source, self.root/'old', selection=changed)
        with self.assertRaises(ValueError):
            project_kit(source, self.root/'old', selection={**plan, 'expected_files': {}})
        (source.parent/'play.json').write_bytes((source.parent/'play.json').read_bytes()+b' ')
        with self.assertRaisesRegex(ValueError, 'play.json'):
            project_kit(source, self.root/'old', selection=plan)
        self.assertFalse((self.root/'old').exists())

    def test_reject_dangling_roles_and_invalid_selection(self):
        source, plan = self.source()
        first = plan['instances']['Track']
        for delta in (
            {'schema': True}, {'instances': {}}, {'instances': {'Track': {**first, 'type': 'track@2'}}},
            {'instances': {'Track': first}}, {'regressions': []}, {'regressions': ['missing']},
            {'regressions': ['pause','pause']}, {'additional_regressions': {'pause': {}}},
            {'defaults': {'track@1': {'amount': 0}}}, {'entry': {'lua': 'return {}'}},
            {'instances': {**plan['instances'], 'Track': {**first, 'controls': {'advance': 'Submit'}}}},
        ):
            with self.subTest(fields=list(delta)):
                with self.assertRaises(ValueError):
                    project_kit(source, self.root/'invalid', selection={**plan, **delta})
                self.assertFalse((self.root/'invalid').exists())
        with self.assertRaises(ValueError):
            project_kit(source, self.root/'draft', selection=plan)

    def test_draft_treats_script_and_labels_as_data(self):
        game = combined_blueprint()
        game['lua'] += '\n-- </script><script>untrusted()</script>'
        game['components']['instances']['one']['controls']['readout'] = '</script><script>bad()</script>'
        game['components']['instances']['single'] = {'type': 'toggle@1'}
        source, plan = self.source(game)
        self.assertEqual(set(plan['instances']), {'one','two'})
        page = (self.root/'draft/creator.html').read_text(encoding='utf-8')
        self.assertNotIn('<script>bad()', page)
        self.assertNotIn('<script>untrusted()', page)
        self.assertNotIn(str(source.parent), page)
        self.assertNotIn('lua', plan)
        self.assertEqual(plan['regressions'], [])

    def test_repeated_instances_sparse_defaults_and_new_cases(self):
        game = combined_blueprint()
        game['components']['defaults'] = {'pair@1': {'amount': 4}}
        game['regressions'] = {'named': {
            'events': [{'kind': 'click', 'payload': {'name': 'one/press'}}],
            'asserts': [{'kind': 'control', 'name': 'oneValue', 'field': 'text', 'equals': '3'}]}}
        source, plan = self.source(game)
        plan.update(type='reader@3', title='Pair', id='Fresh', defaults={'pair@1': {'amount': 2}})
        plan['instances']['one'].update(controls={'press':'Next', 'readout':'Display'},
                                        member_overrides={'meter': {'step': 3}})
        plan['additional_regressions'] = {'advance': {
            'events': [{'kind':'click','binding':[k,'press']} for k in ('one','two')],
            'asserts': [{'kind':'control','binding':[k,'readout'],'field':'text','equals':v}
                        for k,v in [('one','3'),('two','2')]]}}
        untouched = deepcopy(plan)
        with patch('os.environ', self.environment()), patch('miliastra.client.starter_catalog.KITS', {}):
            result = project_kit(source, self.root/'library', selection=plan)
            self.assertEqual(plan, untouched)
            self.assertEqual(result['regressions']['status'], 'passed')
            portable = read_json(self.root/'library/kit.json')
            self.assertEqual(len(portable['recipes']), 1)
            self.assertEqual(portable['instances'], plan['instances'])
            named = portable['regressions']['named']
            self.assertEqual(named['events'][0]['binding'], ['one', 'press'])
            self.assertEqual(named['asserts'][0]['binding'], ['one', 'readout'])
            self.assertNotIn('expected_files', portable)
            self.assertNotIn('IndependentControls', json.dumps(portable))
            project = start_project(**result['start_arguments'], out=self.root/'consumer')
            self.assertEqual(project['kit']['sha256'], result['kit']['sha256'])
            self.assertEqual(project['instances']['one']['members']['meter']['parameters']['step']['value'], 3)
            self.assertEqual(project['instances']['two']['parameters']['amount']['value'], 2)
            self.assertEqual(inspect_client_project(source)['game']['components']['defaults'], {'pair@1': {'amount': 4}})

    def test_incomplete_entry_and_wrong_expectation_block_save(self):
        source, plan = self.source()
        del plan['instances']['Confirm']
        plan['regressions'] = ['finish']
        with patch('os.environ', self.environment()):
            with self.assertRaises(DiagnosticError) as missing:
                project_kit(source, self.root/'unusable', selection=plan)
            self.assertEqual(missing.exception.diagnostics[0]['code'], 'kit.validation_failed')
            self.assertFalse((self.root/'unusable').exists())
            template = kit_definition('progress@1')
            plan['entry'] = {k: template[k] for k in ('lua', 'templates', 'case')}
            plan['additional_regressions'] = {'wrong': {'events': [], 'asserts': [
                {'kind': 'control','binding':['Track','count'],'field':'text','equals':'99'}]}}
            with self.assertRaises(DiagnosticError) as wrong:
                project_kit(source, self.root/'broken', selection=plan)
            self.assertIn('wrong', str(wrong.exception))
            self.assertFalse((self.root/'broken').exists())

    def test_mcp_select_save_and_reopen_portable_file(self):
        from mcp import Client, StdioServerParameters
        project, out = self.root/'project', self.root/'out'
        project.mkdir()
        out.mkdir()
        env = self.environment()
        server = StdioServerParameters(command=sys.executable, env=env, args=[
            '-B','-X','utf8',str(PLUGIN/'scripts/qianxing.py'),'mcp','serve',
            '--project',str(project),'--output-root',str(out)])

        async def exercise():
            async with Client(server) as client:
                async def call(tool, **args):
                    response = await client.call_tool(tool, args)
                    self.assertFalse(response.is_error, response)
                    self.assertEqual(response.structured_content['status'], 'passed', response)
                    return response.structured_content['result']

                original = await call('project_start', starter='kit', game={'kit':'confirm@1'}, output='original')
                spec = original['revision_arguments']['spec']
                draft = await call('project_kit', input=spec, output='draft')
                plan = draft['selection']
                self.assertEqual(plan['expected_files'], original['editable_files'])
                self.assertTrue(Path(draft['creator']).is_file())
                plan.update(type='compact@1', title='Minimal', id='Compact', regressions=['pause','finish'])
                del plan['instances']['Confirm']
                plan['instances']['Track']['controls'] = {'advance':'Pulse'}
                template = kit_definition('progress@1')
                plan['entry'] = {k: template[k] for k in ('lua','case','templates')}
                choice = project/'selection.json'
                choice.write_text(json.dumps(plan, ensure_ascii=False), encoding='utf-8')
                saved = await call('project_kit', input=spec, spec=str(choice), spec_sha256=sha_file(choice),
                                   output='library')
                self.assertEqual(saved['composition_types'], ['track@1'])
                self.assertEqual(saved['editor'], 'not_checked')
                self.assertEqual(saved['host'], 'not_checked')
                kit = Path(saved['start_arguments']['spec'])
                self.assertEqual(sha_file(kit), saved['kit_file_sha256'])
                data = read_json(kit)
                self.assertNotIn('Confirm', json.dumps(data))
                self.assertEqual(set(data['regressions']), {'pause','finish'})
                clone = await call('project_start', **saved['start_arguments'], output='clone')
                self.assertEqual(clone['instances']['Track']['controls']['advance'], 'Pulse')
                self.assertEqual(clone['instances']['Track']['controls']['count'], 'Track/count')
                changed = await client.call_tool('project_start', {
                    **saved['start_arguments'], 'sha256': '0'*64, 'output':'stale'})
                self.assertTrue(changed.is_error)
                self.assertFalse((out/'stale').exists())
                return kit, saved['regressions']['artifact_sha256']

        file, digest = asyncio.run(exercise())
        with patch('os.environ', env), patch('miliastra.client.starter_catalog.KITS', {}):
            with tempfile.TemporaryDirectory() as folder:
                portable = Path(folder)/'portable.json'
                shutil.copyfile(file, portable)
                created = start_project('kit', self.root/'detached', game={'kit':read_json(portable)})
            report = produce(self.root/'detached/job.json', self.root/'built')
            self.assertEqual(report['evidence']['regressions']['artifact_sha256'], digest)
            take = self.record_clicks(self.root/'built/play.json', self.root/'take', [(568,297),(857,297)])
            args = created['revision_arguments']
            for name, edit in [('delta', {'set': {'amount': 2}}), ('restored', {'reset': ['amount']})]:
                folder = self.root/name
                copy = start_project(**args, out=folder, game={'edits': {'Track': edit}})
                args = copy['revision_arguments']
                produce(folder/'job.json', folder/'build')
                review = run(folder/'build/play.json', None, folder/'review', preview=True, recording=take, compare=True)
                self.assertEqual(review['regressions']['status'], 'passed')
                if name == 'delta':
                    self.assertEqual(review['component_scope']['changed'], ['Track/meter'])
                    self.assertEqual(review['component_scope']['status'], 'within_observations')
                else:
                    self.assertEqual(review['difference_count'], 0)
                    self.assertEqual(sha_file(folder/'build/level.gil'), digest)


if __name__ == '__main__':
    unittest.main()

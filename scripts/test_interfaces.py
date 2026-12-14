"""Negative cases for explicit ports, rule observations and portable source history."""
from copy import deepcopy
import json
import os
import shutil
import subprocess
import unittest
from unittest.mock import patch

from authoring_io import DiagnosticError, read_json, sha_file
from beyond_backend import run
from miliastra.client.kit_authoring import project_kit
from miliastra.client.starter_kits import kit_definition
from production_core import ProductionError, inspect_client_project, produce, start_project
from test_starter_kits import KitEnvironment


class InterfaceTests(KitEnvironment, unittest.TestCase):
    def test_reusable_rules_with_and_without_controls(self):
        from lupa.lua53 import LuaRuntime
        from miliastra.client.components import compile_components, library_summary, revise
        from test_components import blueprint

        game = blueprint('''local a, b, once = COMPONENTS.first, COMPONENTS.second, COMPONENTS.once
    bind(a, -200, function()
        local accepted = a.trigger()
        if once.trigger(accepted) then b.trigger() end
        return a.get()
    end)''')
        game['components'] = {'instances': {
            'first': {'type': 'core.capacity@1', 'controls': {'input': 'Tap', 'value': 'Readout'}},
            'second': {'type': 'core.capacity@1', 'overrides': {'limit': 1}},
            'once': {'type': 'core.once@1'}}}
        game['wiring'] = {'required': ['first', 'once', 'second'], 'links': [
            {'from': 'first', 'to': 'once', 'reason': 'Accept only a valid request'},
            {'from': 'once', 'to': 'second', 'reason': 'Only the first accepted request propagates'}]}
        game['regressions'] = {'firstOnly': {
            'events': [{'kind':'click', 'binding':['first','input'], 't': 0.1} for _ in range(2)],
            'asserts': [{'kind':'control','at':0.1,'binding':['first','value'],'field':'text','equals':'1'}]}}
        self.assertIn('release', library_summary()['core.capacity@1']['methods'])
        code, _ = compile_components(revise(None, game), b'return COMPONENTS')
        self.assertNotIn(b'MW.ACTION.1', code)
        items = LuaRuntime().execute(code)
        self.assertFalse(items.once.trigger(False))
        self.assertTrue(items.once.trigger(True))
        self.assertFalse(items.once.trigger(True))
        items.once.reset()
        self.assertTrue(items.once.trigger(True))
        self.assertFalse(items.second.release())
        self.assertTrue(items.second.trigger())
        self.assertFalse(items.second.trigger())
        self.assertEqual(items.first.get(), 3)
        self.assertEqual(items.second.reset(), 1)
        game['wiring']['trace'] = True
        first = start_project('components', self.root/'first', game=game)
        delta = start_project(**first['revision_arguments'], out=self.root/'delta',
                              game={'edits': {'second': {'set': {'limit': 5}}}})
        start_project(**delta['revision_arguments'], out=self.root/'restored',
                      game={'edits': {'second': {'reset': ['limit']}}})
        # Reset follows the definition for a removed local override. The first instance never changes.
        saved = inspect_client_project(self.root/'restored/job.json')
        self.assertEqual(saved['instances']['second']['parameters']['limit']['value'], 3)
        with patch('os.environ', self.environment()):
            produce(self.root/'first/job.json', self.root/'build')
            produce(self.root/'delta/job.json', self.root/'next')
            take = self.record_clicks(self.root/'build/play.json', self.root/'take', [(600,450), (600,450)])
            result = run(self.root/'next/play.json', None, self.root/'compare',
                         preview=True, recording=take, compare=True)
        self.assertEqual(result['component_scope']['status'], 'within_observations')
        self.assertEqual(result['component_scope']['changed'], ['second'])
        self.assertEqual(result['visual_difference_count'], 0)
        self.assertEqual(result['rules']['rejected'], 1)

    def test_source_declarations_and_removal(self):
        source = self.root/'source'
        created = start_project('kit', source, game={'kit': 'confirm@1'})
        self.assertEqual(created['wiring']['status'], 'declared')
        self.assertTrue(created['wiring']['links'])
        self.assertEqual(created['instances']['Track']['interface']['actions']['advance']['owner'], 'meter')
        path = shutil.copytree(source, self.root/'moved')/'job.json'
        view = inspect_client_project(path)
        self.assertEqual(view['kit'], created['kit'])
        self.assertNotIn(created['kit']['sha256'], (path.parent/'compiled.lua').read_text(encoding='utf-8'))
        self.assertNotIn('kit_origin', read_json(path.parent/'play.json'))
        changed = start_project(**view['revision_arguments'], out=self.root/'next',
                                game={'edits': {'Track': {'set': {'amount': 2}}}})
        self.assertEqual(changed['kit'], created['kit'])
        draft = project_kit(self.root/'next/job.json', self.root/'draft')
        self.assertEqual(draft['selection']['editor_checks'], created['kit']['editor_checks'])
        self.assertEqual(draft['origin']['editor'], 'not_checked')
        self.assertNotIn(str(source), (self.root/'draft/creator.html').read_text(encoding='utf-8'))
        with self.assertRaisesRegex(ValueError, 'Confirm'):
            start_project(**view['revision_arguments'], out=self.root/'bad',
                          game={'edits': {'Confirm': {'remove': True}}})
        self.assertFalse((self.root/'bad').exists())
        entry = kit_definition('progress@1')
        reduced = start_project(**view['revision_arguments'], out=self.root/'reduced',
                                game={'edits': {'Confirm': {'remove': True}},
                                      **{k: entry[k] for k in ('wiring', 'lua', 'regressions')}})
        self.assertEqual(list(reduced['instances']), ['Track'])
        self.assertEqual(inspect_client_project(path), view)

    def test_invalid_interface_and_links(self):
        for field, delta in [
            ('interface', {'startup': ['missing']}), ('interface', {'reset': 'missing'}),
            ('interface', {'actions': {'commit': {'owner': 'nonexistent'}}}),
            ('interface', {'actions': {'commit': {'feedback': ['wrong']}}}),
            ('wiring', {'optional': ['Track']}), ('wiring', {'required': ['Missing']}),
            ('wiring', {'trace': 1}),
            ('wiring', {'links': [{'from': 'Track/meter', 'to': 'Missing', 'reason': 'blocked'}]}),
        ]:
            with self.subTest(field=field, delta=delta):
                kit = kit_definition('progress@1')
                target = kit['wiring'] if field == 'wiring' else kit['recipes'][0]['compositions']['track@1']['interface']
                target.update(delta)
                with self.assertRaises(ValueError):
                    start_project('kit', self.root/'bad', game={'kit': kit})
                self.assertFalse((self.root/'bad').exists())

    def test_unbound_clone_and_dropped_dependency(self):
        created = start_project('kit', self.root/'source', game={'kit': 'progress@1'})
        extra = start_project(**created['revision_arguments'], out=self.root/'two',
                              game={'edits': {'Extra': {'add': {'type': 'track@1'}}}})
        self.assertEqual(extra['wiring']['undeclared'], ['Extra'])
        job = self.root/'two/job.json'
        plan = project_kit(job, self.root/'draft')['selection']
        with patch('os.environ', self.environment()):
            with self.assertRaisesRegex(DiagnosticError, 'Extra') as failure:
                project_kit(job, self.root/'invalid', selection=plan)
            self.assertIn('startup_failed', str(failure.exception.diagnostics[0]['details']))
            self.assertFalse((self.root/'invalid').exists())
        # A required dependency used only in a late callback may not be exercised by the selected cases.
        kit = kit_definition('progress@1')
        kit['instances']['Aux'] = {'type': 'track@1'}
        kit['wiring']['required'].append('Aux')
        kit['lua'] = kit['lua'].replace('track.reset()', 'COMPONENTS.Aux.reset() track.reset()')
        start_project('kit', self.root/'late', game={'kit': kit})
        late = self.root/'late/job.json'
        subset = project_kit(late, self.root/'late-draft')['selection']
        del subset['instances']['Aux']
        subset['regressions'] = ['finish']
        with self.assertRaisesRegex(DiagnosticError, 'Aux'):
            project_kit(late, self.root/'broken', selection=subset)
        self.assertFalse((self.root/'broken').exists())

    def test_first_step_and_bounds(self):
        kit = kit_definition('confirm@1')
        meter = kit['recipes'][0]['definitions']['bounded@1']
        old = 'value + params.step,'
        self.assertIn(old, meter['lua'])
        meter['lua'] = meter['lua'].replace(old, 'value + params.step + 1,')
        start_project('kit', self.root/'mutated', game={'kit': kit})
        with patch('os.environ', self.environment()):
            with self.assertRaises(ProductionError) as wrong:
                produce(self.root/'mutated/job.json', self.root/'bad')
            self.assertFalse((self.root/'bad').exists())
            cases = wrong.exception.diagnostics[0]['cases']
            result = next(c['failure'] for c in cases if c['id'] == 'finish')
            self.assertEqual((result['at'], result['expected'], result['actual']), (0.1, '1', '2'))
            for step in (3, 8):
                folder = self.root/f'step-{step}'
                start_project('kit', folder, game={'kit': 'progress@1', 'defaults': {'track@1': {'goal': 7}},
                                                   'edits': {'Track': {'members': {'meter': {'set': {'step': step}}}}}})
                report = produce(folder/'job.json', folder/'out')
                self.assertEqual(report['evidence']['wiring']['startup']['status'], 'passed')
                self.assertEqual(report['evidence']['regressions']['status'], 'passed')
                self.assertEqual(report['evidence']['wiring']['artifact_sha256'], sha_file(folder/'out/level.gil'))

    def test_reject_invalid_expectations(self):
        kit = kit_definition('progress@1')
        for value in ({'parameter': ['Missing', 'amount']}, {'parameter': ['Track', 'bogus']},
                      {'parameter': ['Track/meter', 'step'], 'times': True},
                      {'parameter': ['Track/gate', 'initial']}, {'expression': 'not code'}):
            bad = deepcopy(kit)
            bad['regressions']['finish']['asserts'][1]['expected_from'] = value
            with self.assertRaises(ValueError):
                start_project('kit', self.root/'bad', game={'kit': bad})
            self.assertFalse((self.root/'bad').exists())

    def _compare(self, kit, clicks):
        v1 = start_project('kit', self.root/'v1', game={'kit': kit})
        start_project(**v1['revision_arguments'], out=self.root/'v2',
                      game={'edits': {'Track': {'set': {'amount': 2}}}})
        with patch('os.environ', self.environment()):
            for version in ('v1', 'v2'):
                produce(self.root/version/'job.json', self.root/(version+'-build'))
            take = self.record_clicks(self.root/'v1-build/play.json', self.root/'take', clicks)
            result = run(self.root/'v2-build/play.json', None, self.root/'compare', preview=True,
                         recording=take, compare=True)
            replay = run(self.root/'v1-build/play.json', None, self.root/'repeat', preview=True, recording=take)
        self.assertEqual(replay['difference_count'], 0)
        self.assertEqual(result['gameplay'], 'not_checked')
        return result, read_json(self.root/'compare/review.json')

    def test_rule_change_despite_identical_visuals(self):
        kit = kit_definition('progress@1')
        kit['lua'] = kit['lua'].replace('count.text = tostring(meter.get())', 'count.text = "0"').replace(
            'local width = math.max(4, 768 * meter.get() / meter.goal())', 'local width = 4')
        # This host shows only a phase. Keep its independent pause assertion.
        kit['regressions'] = {'pause': kit['regressions']['pause']}
        result, report = self._compare(kit, [(568,297), (857,297)])
        self.assertEqual((result['visual_difference_count'], result['rule_difference_count']), (0, 1))
        self.assertIn('rule', result['first_difference']['fields'])
        self.assertEqual(result['component_scope']['status'], 'within_observations')
        self.assertEqual(report['previous'][1]['actions'][0]['after'], 1)
        self.assertEqual(report['points'][1]['actions'][0]['after'], 2)
        self.assertFalse(report['points'][2]['actions'][0]['after'])
        self.assertEqual(report['points'][-1]['actions'], [])

    def test_decision_and_linked_feedback(self):
        result, report = self._compare('confirm@1', [
            (568,297), (857,297), (568,297), (857,297), (568,297), (568,297), (600,108), (1000,108)])
        rejected = report['points'][3]['actions'][0]
        self.assertIs(rejected['accepted'], False)
        self.assertEqual((rejected['reason'], rejected['before'], rejected['after']), ('已暂停', 2, 2))
        self.assertEqual(result['rules']['first_rejection'], 3)
        self.assertEqual(result['rules']['rejected'], 1)
        self.assertEqual(report['previous'][-2]['actions'][0]['reason'], '尚未达标')
        self.assertTrue(report['points'][-2]['actions'][0]['accepted'])
        scope = result['component_scope']
        self.assertEqual(scope['status'], 'linked')
        self.assertEqual(scope['linked']['Confirm/approval'][0]['from'], 'Track/meter')
        self.assertEqual(scope['outside'], [])
        self.assertEqual(scope['changed'], ['Confirm/approval', 'Track/meter'])
        self.assertEqual(result['regressions']['status'], 'passed')

    def test_interruption_captures_diagnostic_only(self):
        from preview_player import PlayWindowError
        kit = kit_definition('progress@1')
        kit['lua'] = kit['lua'].replace('track.reset()', 'error("reset probe")')
        del kit['regressions']['restart']
        start_project('kit', self.root/'source', game={'kit': kit})
        t = self.root/'incident'
        def drive(command, env):
            messages = [{'start': True, 'events': []},
                        {'events': [['down',568,297], ['up',568,297]], 'note': '<b>check</b>'},
                        {'events': [['down',1089,297], ['up',1089,297]]}]
            result = subprocess.run(command, input=''.join(json.dumps(m)+'\n' for m in messages),
                                    encoding='utf-8', capture_output=True, env=env, timeout=30)
            self.assertNotEqual(result.returncode, 0)
            raise PlayWindowError(result.stderr, t)

        with patch('os.environ', self.environment()), patch('preview_player.play_window', drive):
            produce(self.root/'source/job.json', self.root/'build')
            spec = self.root/'build/play.json'
            with self.assertRaises(DiagnosticError) as failure:
                run(spec, None, None, preview=True, interactive=True)
            self.assertEqual(failure.exception.diagnostics[0]['code'], 'playtest.interrupted')
            info = read_json(t/'incident.json')
            self.assertEqual(info['artifact_sha256'], sha_file(self.root/'build/level.gil'))
            self.assertIn('reset probe', info['error'])
            self.assertEqual(info['marks'][0]['note'], '<b>check</b>')
            self.assertEqual(info['pending_input']['target'], 'Reset')
            self.assertEqual(info['last_valid']['event'], 2)
            self.assertEqual(info['last_valid']['image'], sha_file(t/'last.png'))
            self.assertFalse((t/'recording.json').exists())
            self.assertNotIn('<b>check</b>', (t/'incident.html').read_text(encoding='utf-8'))
            with self.assertRaises(ValueError):
                run(spec, None, self.root/'review', preview=True, recording=t/'incident.json')
            self.assertFalse((self.root/'review').exists())

    def test_add_decision_without_overwriting_any_case(self):
        old = self.root/'old'
        first = start_project('kit', old, game={'kit': 'progress@1'})
        events = [{'kind': 'click', 't': i/10, 'binding': ['Track', slot]}
                  for i, slot in enumerate(['advance', 'pause', 'advance'], start=1)]
        decision = {'kind': 'decision', 'action': ['Track', 'advance'], 'occurrence': 2, 'at': 0.3, 'equals': False}
        addition = {'base_script_sha256': first['editable_files']['compiled.lua'],
                    'additional_regressions': {'issue': {'events': events, 'asserts': [decision]}}}
        before = deepcopy(addition)
        with self.assertRaisesRegex(ValueError, 'wiring.trace'):
            start_project(**first['revision_arguments'], out=self.root/'disabled',
                          game={'additional_regressions': addition['additional_regressions'], 'wiring': {'trace': False}})
        self.assertFalse((self.root/'disabled').exists())
        second = start_project(**first['revision_arguments'], out=self.root/'fixed', game=addition)
        self.assertEqual(addition, before)
        self.assertEqual(second['regression_cases'], [*first['regression_cases'], 'issue'])
        with self.assertRaisesRegex(ValueError, '标识'):
            start_project(**second['revision_arguments'], out=self.root/'duplicate', game=addition)
        with self.assertRaisesRegex(ValueError, '脚本'):
            start_project(**first['revision_arguments'], out=self.root/'stale',
                          game={**addition, 'base_script_sha256': '0'*64})
        with patch('os.environ', self.environment()):
            report = produce(self.root/'fixed/job.json', self.root/'build')
            self.assertEqual(report['evidence']['regressions']['status'], 'passed')
            decision['equals'] = True
            start_project(**first['revision_arguments'], out=self.root/'wrong', game=addition)
            with self.assertRaises(ProductionError) as error:
                produce(self.root/'wrong/job.json', self.root/'bad')
            failure = next(c['failure'] for c in error.exception.diagnostics[0]['cases'] if c['id'] == 'issue')
            self.assertEqual((failure['kind'], failure['expected'], failure['actual']), ('decision', True, False))
            self.assertIn('Track.advance', failure['message'])
        decision['action'] = ['Other', 'advance']
        with self.assertRaisesRegex(ValueError, '动作'):
            start_project(**first['revision_arguments'], out=self.root/'missing', game=addition)

    def test_invalid_action_report_keeps_diagnostic_without_a_pass(self):
        kit = kit_definition('progress@1')
        group = kit['recipes'][0]['compositions']['track@1']
        group['lua'] = group['lua'].replace('observe("advance"', 'observe("unknown"')
        start_project('kit', self.root/'bad', game={'kit': kit})
        target = self.root/'incident'
        with patch('os.environ', self.environment()):
            produce(self.root/'bad/job.json', self.root/'build')
            with self.assertRaises(DiagnosticError) as error:
                self.record_clicks(self.root/'build/play.json', target, [(568,297)])
        self.assertEqual(error.exception.diagnostics[0]['code'], 'playtest.interrupted')
        incident = read_json(target/'incident.json')
        self.assertIn('observe', incident['error'])
        self.assertEqual(len(incident['inputs']), 2)
        self.assertFalse((target/'recording.json').exists())

    def test_decision_requires_a_complete_report_not_a_plain_log_fragment(self):
        kit = kit_definition('progress@1')
        kit['lua'] += '\nprint("note", "MW.ACTION.1", "Track", "advance", 1, "b0", "example")\n'
        kit['regressions'] = {'attempt': {'events': [{'kind': 'click', 't': 0.1, 'binding': ['Track', 'advance']}],
            'asserts': [{'kind': 'decision', 'action': ['Track', 'advance'], 'occurrence': 1,
                         'at': 0.1, 'equals': False}]}}
        start_project('kit', self.root/'bad', game={'kit': kit})
        with patch('os.environ', self.environment()), self.assertRaises(ProductionError) as error:
            produce(self.root/'bad/job.json', self.root/'build')
        failure = error.exception.diagnostics[0]['cases'][0]['failure']
        self.assertEqual((failure['kind'], failure['expected'], failure['actual']), ('decision', False, True))

    def test_later_action_cannot_satisfy_an_earlier_decision(self):
        kit = kit_definition('progress@1')
        kit['lua'] += '\nprint("note", "MW.ACTION.1", "Track", "advance", 1, "b1", "example")\n'
        decision = {'kind': 'decision', 'action': ['Track', 'advance'], 'occurrence': 1, 'equals': True}
        event = {'kind': 'click', 't': 0.5, 'binding': ['Track', 'advance']}
        kit['regressions'] = {
            'early': {'events': [event], 'asserts': [{**decision, 'at': 0.1}]},
            'onTime': {'events': [event], 'asserts': [{**decision, 'at': 0.5}]},
        }
        start_project('kit', self.root/'source', game={'kit': kit})
        with patch('os.environ', self.environment()), self.assertRaises(ProductionError) as error:
            produce(self.root/'source/job.json', self.root/'build')
        rows = {r['id']: r for r in error.exception.diagnostics[0]['cases']}
        failure = rows['early']['failure']
        self.assertEqual((failure['kind'], failure['expected'], failure['actual']), ('decision', True, None))
        self.assertIn('未观察到', failure['message'])
        self.assertEqual(rows['onTime']['status'], 'passed')

    def test_composition_owned_action_survives_noisy_log_and_preserves_dependency(self):
        kit = kit_definition('progress@1')
        group = kit['recipes'][0]['compositions']['track@1']
        group['interface']['actions']['advance'].pop('owner')
        group['lua'] = group['lua'].replace('observe("advance"', 'for n=1,130 do print(n) end\n        observe("advance"')
        kit['wiring']['links'].append({'from': 'Track/meter', 'to': 'Track', 'reason': '衍生组合状态'})
        result, report = self._compare(kit, [(568,297), (857,297), (568,297)])
        self.assertEqual(result['rules']['observed'], 3)
        self.assertEqual(result['original_rules']['rejected'], 1)
        self.assertEqual(report['points'][1]['actions'][0]['owner'], 'Track')
        scope = result['component_scope']
        self.assertEqual(scope['status'], 'linked')
        self.assertIn('Track', scope['linked'])
        self.assertEqual(scope['compositions']['Track']['changed'], ['Track', 'Track/meter'])

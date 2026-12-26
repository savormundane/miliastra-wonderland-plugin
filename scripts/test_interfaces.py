"""Declared interfaces, wiring, action reports and decision cases in a game description."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from authoring_io import read_json, write_json

GATE = {
    'parameters': {'amount': {'label': '增量', 'type': 'integer', 'default': 1}},
    'members': {
        'meter': {'type': 'counter@1', 'parameters': {'step': 'amount'}, 'controls': {'input': 'press', 'value': 'display'}},
        'lock': {'type': 'toggle@1', 'controls': {'input': 'switch', 'value': 'status'}},
    },
    'interface': {
        'startup': ['press', 'display'],
        'actions': {'advance': {'label': '推进', 'owner': 'meter', 'input': 'press', 'feedback': ['display']},
                    'reset': {'label': '重置', 'owner': 'meter', 'feedback': ['display']}},
        'reset': 'reset',
    },
    'lua': '''return {
    advance = function()
        local before = members.meter.get()
        if members.lock.get() then observe("advance", false, "已暂停", before, before) return before end
        local after = members.meter.trigger()
        observe("advance", true, nil, before, after)
        return after
    end,
    reset = function()
        local before = members.meter.get()
        members.meter.reset()
        observe("reset", true, nil, before, members.meter.get())
    end}''',
}

SCREEN = '''function OnStart()
    local g = COMPONENTS.Gate
    g.advance()
    g.members.lock.trigger()
    g.advance()
    g.members.lock.trigger()
    g.reset()
    print("done " .. g.advance())
end
'''


def game(**ui):
    return {'schema': 'miliastra-game/v1', 'name': '接口',
            'ui': {'script': 'screen.lua', 'templates': [{'name': 'Tap', 'kind': 'area', 'size': [100, 100]}], **ui}}


def components(**extra):
    return {'compositions': {'gate@1': deepcopy(GATE)}, 'instances': {'Gate': {'type': 'gate@1'}}, **extra}


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / 'screen.lua').write_text(SCREEN, encoding='utf-8')

    def expand(self, value, name='source'):
        from game_build import expand

        write_json(self.root / 'game.json', value)
        return expand(self.root / 'game.json', self.root / name)

    def test_rules_without_controls(self):
        from lua_host import lua_execute
        from miliastra.client.components import compile_components, library_summary, revise

        spec = revise(None, {'components': {'instances': {
            'first': {'type': 'core.capacity@1'},
            'second': {'type': 'core.capacity@1', 'overrides': {'limit': 1}},
            'once': {'type': 'core.once@1'}}}})
        self.assertIn('release', library_summary()['core.capacity@1']['methods'])
        code, _ = compile_components(spec, b'return COMPONENTS')
        self.assertNotIn(b'MW.ACTION.1', code)
        items = lua_execute(code)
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

    def test_traced_actions_report_accept_reject_and_reset(self):
        from client_simulator import check_startup
        from production_core import produce

        write_json(self.root / 'game.json', game(components=components(), wiring={'required': ['Gate'], 'trace': True}))
        produce(self.root / 'game.json', self.root / 'out')
        logs = check_startup(self.root / 'out' / 'level' / 'level.gil')['logs']
        actions = [line.split('\t')[1:6] for line in logs if line.startswith('MW.ACTION.1')]
        self.assertEqual(actions, [['Gate', 'advance', '1', 'b1', '-'], ['Gate', 'advance', '2', 'b0', 's已暂停'],
                                   ['Gate', 'reset', '1', 'b1', '-'], ['Gate', 'advance', '3', 'b1', '-']])
        self.assertEqual(logs[-1], 'done 1')
        mapping = read_json(self.root / 'out' / 'level' / 'play.json')['component_map']
        self.assertEqual(mapping['instances']['Gate']['interface']['actions']['advance']['owner'], 'meter')

    def test_trace_off_keeps_the_rules_silent(self):
        from client_simulator import check_startup
        from production_core import produce

        write_json(self.root / 'game.json', game(components=components()))
        produce(self.root / 'game.json', self.root / 'out')
        logs = check_startup(self.root / 'out' / 'level' / 'level.gil')['logs']
        self.assertEqual(logs, ['done 1'])

    def test_invalid_interface_and_wiring_are_refused_before_anything_is_written(self):
        for field, delta in [
            ('interface', {'startup': ['missing']}), ('interface', {'reset': 'missing'}),
            ('interface', {'actions': {'advance': {'owner': 'nonexistent'}}}),
            ('interface', {'actions': {'advance': {'feedback': ['wrong']}}}),
            ('wiring', {'optional': ['Gate'], 'required': ['Gate']}), ('wiring', {'required': ['Missing']}),
            ('wiring', {'trace': 1}),
            ('wiring', {'links': [{'from': 'Gate/meter', 'to': 'Missing', 'reason': 'blocked'}]}),
        ]:
            with self.subTest(field=field, delta=delta):
                spec, wiring = components(), {'required': ['Gate']}
                if field == 'wiring':
                    wiring.update(delta)
                else:
                    spec['compositions']['gate@1']['interface'].update(delta)
                with self.assertRaises(ValueError):
                    self.expand(game(components=spec, wiring=wiring), name=f'bad-{field}-{len(str(delta))}')

    def test_undeclared_instances_and_links_are_reported(self):
        from miliastra.client.interfaces import wiring_report

        spec = components()
        spec['instances']['Extra'] = {'type': 'toggle@1'}
        self.expand(game(components=spec, wiring={
            'required': ['Gate'], 'links': [{'from': 'Gate/lock', 'to': 'Gate/meter', 'reason': '暂停时不推进'}]}))
        mapping = read_json(self.root / 'source' / 'ui' / 'component-map.json')
        report = wiring_report(mapping['instances'], mapping['wiring'])
        self.assertEqual((report['status'], report['undeclared']), ('pending', ['Extra']))
        self.assertEqual(report['links'][0]['reason'], '暂停时不推进')

    def test_decision_cases_need_trace_and_a_declared_action(self):
        click = {'kind': 'click', 't': 0.1, 'binding': ['Gate', 'press']}
        decision = {'kind': 'decision', 'action': ['Gate', 'advance'], 'occurrence': 1, 'at': 0.1, 'equals': True}
        case = {'events': [], 'asserts': [{'kind': 'log', 'contains': 'done'}]}
        regressions = {'first': {'events': [click], 'asserts': [decision]}}
        with self.assertRaisesRegex(ValueError, 'wiring.trace'):
            self.expand(game(components=components(), case=case, regressions=regressions), name='untraced')
        bad = deepcopy(regressions)
        bad['first']['asserts'][0]['action'] = ['Other', 'advance']
        with self.assertRaisesRegex(ValueError, '动作'):
            self.expand(game(components=components(), wiring={'trace': True}, case=case, regressions=bad), name='unknown')
        with self.assertRaisesRegex(ValueError, 'ui.case'):
            self.expand(game(components=components(), wiring={'trace': True}, regressions=regressions), name='no-case')
        job = self.expand(game(components=components(), wiring={'trace': True}, case=case, regressions=regressions))
        # The case and the regressions run on the finished level; their roles resolve against this map.
        self.assertEqual(job['beyond'], {'spec': 'play.json', 'component_map': 'ui/component-map.json'})
        play = read_json(self.root / 'source' / 'play.json')
        self.assertEqual((play['gil']['source'], play['scripts'][0]['sha256']), ('@level', '@level'))
        self.assertEqual(play['regressions'], regressions)

    def test_expectations_are_checked_against_declared_parameters(self):
        from miliastra.client.regressions import resolve_regressions

        self.expand(game(components=components()))
        mapping = read_json(self.root / 'source' / 'ui' / 'component-map.json')
        good = {'kind': 'control', 'at': 0.1, 'binding': ['Gate', 'display'], 'field': 'text',
                'expected_from': {'parameter': ['Gate/meter', 'step'], 'times': 2}}
        resolved = resolve_regressions({'twice': {'events': [], 'asserts': [good]}}, mapping)
        self.assertEqual(resolved['twice']['asserts'][0]['equals'], '2')
        for value in ({'parameter': ['Missing', 'amount']}, {'parameter': ['Gate', 'bogus']},
                      {'parameter': ['Gate/meter', 'step'], 'times': True},
                      {'parameter': ['Gate/lock', 'initial']}, {'expression': 'not code'}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                resolve_regressions({'bad': {'events': [], 'asserts': [{**good, 'expected_from': value}]}}, mapping)

    def test_review_adds_cases_without_overwriting_any(self):
        from game_update import update
        from production_core import produce

        case = {'events': [], 'asserts': [{'kind': 'log', 'contains': 'done'}]}
        first = {'events': [], 'asserts': [{'kind': 'log', 'contains': 'done'}]}
        (self.root / 'screen.lua').write_text('function OnStart() print("done") end', encoding='utf-8')
        counters = {'instances': {'score': {'type': 'counter@1'}}}
        write_json(self.root / 'game.json', game(components=counters, case=case, regressions={'first': first}))
        build = self.root / 'build' / 'level'
        produce(self.root / 'game.json', build.parent)
        digest = read_json(build / 'play.json')['component_map']['script_sha256']
        write_json(self.root / 'addition.json', {'base_script_sha256': digest,
                                                 'additional_regressions': {'issue': first}})
        report = update(self.root / 'game.json', build.parent, self.root / 'v2', review=self.root / 'addition.json')
        self.assertEqual(report['review_applied'], ['回归用例 issue'])
        self.assertEqual(sorted(read_json(self.root / 'game.json')['ui']['regressions']), ['first'])
        revised = self.root / 'v2/source/game.json'
        self.assertEqual(sorted(read_json(revised)['ui']['regressions']), ['first', 'issue'])
        with self.assertRaisesRegex(ValueError, '标识'):
            update(revised, self.root / 'v2', self.root / 'v3', review=self.root / 'addition.json')


if __name__ == '__main__':
    unittest.main()

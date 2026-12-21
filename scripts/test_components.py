"""Behavior factories, independent overrides and real GIL observations for anonymous controls."""
from copy import deepcopy
import unittest

from miliastra.client.components import compile_components, revise
from miliastra.client.component_review import compare_instances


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
    def test_factories_are_private_and_reset_preserves_other_parameters(self):
        from lua_host import lua_execute
        spec = revise(None, {'components': {
            'defaults': {'counter@1': {'step': 2}},
            'instances': {'a': {'type': 'counter@1'}, 'b': {'type': 'counter@1', 'overrides': {'initial': 7}},
                          'flag': {'type': 'toggle@1', 'overrides': {'initial': True}}},
        }})
        edited = revise(spec, {'edits': {'b': {'set': {'step': 4}}, 'flag': {'set': {'initial': False}}}})
        raw, meta = compile_components(edited, b'return COMPONENTS')
        items = lua_execute(raw)
        self.assertEqual((items.a.trigger(), items.b.trigger(), items.a.get()), (2, 11, 2))
        self.assertIs(items.flag.get(), False)
        self.assertIs(items.flag.trigger(), True)
        self.assertEqual(items.b.reset(), 7)
        self.assertEqual(items.b.trigger(), 11)  # Gameplay reset retains the authored step.
        self.assertEqual(meta['instances']['b']['parameters']['step']['source'], 'override')
        self.assertEqual(meta['instances']['b']['parameters']['step']['default_source'], 'project')
        restored = revise(edited, {'edits': {'b': {'reset': ['step']}}})
        raw, meta = compile_components(restored, b'return COMPONENTS')
        self.assertEqual(lua_execute(raw).b.trigger(), 9)
        self.assertEqual(meta['instances']['b']['parameters']['step']['source'], 'project')
        self.assertEqual(restored['instances']['b']['overrides'], {'initial': 7})
        self.assertEqual(edited['instances']['b']['overrides']['step'], 4)
        self.assertEqual(spec['instances']['flag']['overrides']['initial'], True)

    def test_custom_definition_and_hostile_string_are_data(self):
        from lua_host import lua_execute
        text = '引号 "\\\n"); error("not executable") --'
        spec = revise(None, {'components': {
            'definitions': {'tag@2': {
                'parameters': {'title': {'type': 'string', 'default': text},
                               'ratio': {'type': 'number', 'default': 0.25, 'min': 0, 'max': 1}},
                'lua': 'return {title = params.title, ratio = params.ratio}'}},
            'instances': {'first': {'type': 'tag@2'}},
        }})
        spec = revise(spec, {'edits': {'next': {'add': {'type': 'tag@2', 'overrides': {'ratio': 0.7}}}}})
        items = lua_execute(compile_components(spec, b'return COMPONENTS')[0])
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


if __name__ == '__main__':
    unittest.main()

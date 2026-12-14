"""Composition factories and parameter provenance independent of any game or scene."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from lupa.lua53 import LuaRuntime

from authoring_io import read_json, sha
from miliastra.client.component_review import compare_instances, verify_map
from miliastra.client.components import compile_components, revise
from production_core import inspect_client_project, start_project


def composition():
    return {
        'parameters': {'amount': {'type': 'integer', 'default': 1, 'label': '增量'}},
        'members': {
            'meter': {'type': 'counter@1', 'parameters': {'step': 'amount'},
                      'controls': {'input': 'press', 'value': 'readout'}},
            'gate': {'type': 'toggle@1', 'defaults': {'initial': True},
                     'controls': {'input': 'switch', 'value': 'state'}},
        },
        'lua': '''return {advance = function()
    if members.gate.get() then return members.meter.trigger() end
    return members.meter.get()
end}''',
    }


def combined_blueprint():
    from test_components import blueprint
    host = blueprint('''local a, b = COMPONENTS.one, COMPONENTS.two
    bind(a.members.meter, -200, a.advance)
    bind(b.members.meter, 200, b.advance)
    bind(a.members.gate, -500)
    bind(b.members.gate, 500)''')
    host['components'] = {
        'compositions': {'pair@1': composition()},
        'instances': {key: {'type': 'pair@1', 'controls': {'readout': key+'Value'}} for key in ('one', 'two')},
    }
    return host


def execute(spec):
    script, _ = compile_components(spec, b'return COMPONENTS')
    return LuaRuntime().execute(script)


def mapping(spec):
    code, data = compile_components(spec, b'')
    return {'component_map': {**data, 'project': 'test', 'layout_sha256': '0'*64,
                              'script_sha256': sha(code), 'artifact_sha256': '1'*64}}


class CompositionTests(unittest.TestCase):
    def test_add_reuse_and_reset_locally(self):
        game = combined_blueprint()
        second = game['components']['instances'].pop('two')
        game['components']['defaults'] = {'pair@1': {'amount': 2}, 'counter@1': {'step': 8}}
        original = revise(None, game)
        spec = revise(original, {'edits': {'two': {'add': second}}})
        self.assertNotIn('two', original['instances'])
        items = execute(spec)
        self.assertEqual(items.two.members.gate.controls.input, 'two/switch')
        self.assertEqual(items.one.members.meter.controls.value, 'oneValue')
        self.assertFalse(items.one.members.gate.trigger())
        self.assertEqual((items.one.advance(), items.two.advance()), (0, 2))
        self.assertTrue(items.two.members.gate.get())
        edited = revise(spec, {'edits': {'two': {
            'set': {'amount': 3}, 'bind': {'press': 'newControl'},
            'members': {'meter': {'set': {'step': 6, 'initial': 7}}}}}})
        items = execute(edited)
        self.assertEqual(items.two.members.meter.controls.input, 'newControl')
        self.assertEqual((items.one.advance(), items.two.advance()), (2, 13))
        restored = revise(edited, {'edits': {'two': {
            'unbind': ['press'], 'members': {'meter': {'reset': ['step']}}}}})
        self.assertEqual(execute(restored).two.advance(), 10)
        self.assertEqual(restored['instances']['two']['member_overrides'], {'meter': {'initial': 7}})
        final = revise(restored, {'edits': {'two': {
            'reset': ['amount'], 'members': {'meter': {'reset': ['initial']}}}}})
        self.assertEqual(final, spec)
        self.assertEqual(compile_components(final, b''), compile_components(spec, b''))
        self.assertEqual(edited['instances']['two']['controls']['press'], 'newControl')

    def test_one_parameter_drives_multiple_behaviors(self):
        spec = revise(None, combined_blueprint())
        spec['definitions'] = {'scale@2': {
            'parameters': {'factor': {'type': 'integer', 'default': 1, 'max': 5}},
            'lua': 'return {apply = function(x) return params.factor * x end}'}}
        group = spec['compositions']['pair@1']
        group['members']['scale'] = {'type': 'scale@2', 'parameters': {'factor': 'amount'}}
        new = revise(spec, {'edits': {'two': {'set': {'amount': 4}}}})
        amount = mapping(new)['component_map']['instances']['two']['parameters']['amount']
        self.assertEqual((amount['min'], amount['max']), (1, 5))
        items = execute(new)
        self.assertEqual(items.two.members.scale.apply(items.two.advance()), 16)
        self.assertEqual(items.one.members.scale.apply(items.one.advance()), 1)
        for bad in (0, 6, False):
            with self.assertRaises(ValueError):
                execute(revise(spec, {'edits': {'one': {'set': {'amount': bad}}}}))

    def test_invalid_links_do_not_write_an_output(self):
        game = combined_blueprint()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)/'new'
            for field, invalid in [('type', 'pair@1'), ('type', 'counter@3'),
                                   ('parameters', {'step': 'absent'}), ('parameters', {'unknown': 'amount'}),
                                   ('defaults', {'step': 2}), ('controls', {'input': 'switch'}),
                                   ('controls', {'input': 'a/b'})]:
                bad = deepcopy(game)
                bad['components']['compositions']['pair@1']['members']['meter'][field] = invalid
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    start_project('components', target, game=bad)
                self.assertFalse(target.exists())
            for edit in [{'bind': {'press': 'oneValue'}}, {'bind': {'missing': 'extra'}},
                         {'bind': {'press': 'btn'}, 'unbind': ['press']}, {'unbind': ['press']},
                         {'members': {'meter': {'set': {'step': 0}}}},
                         {'members': {'absent': {'set': {'step': 1}}}}]:
                with self.subTest(edit=edit), self.assertRaises(ValueError):
                    execute(revise(revise(None, game), {'edits': {'two': edit}}))

    def test_sibling_changes_are_outside_scope(self):
        spec = revise(None, combined_blueprint())
        a = mapping(spec)
        b = mapping(revise(spec, {'edits': {'two': {'set': {'amount': 3}}}}))
        before = {'controls': {value: {'status': 'observed', 'state': 'old', 'pressed': slot in ('press', 'switch')}
                               for row in a['component_map']['instances'].values()
                               for slot, value in row['controls'].items()}}
        after = deepcopy(before)
        after['controls']['twoValue']['state'] = 'new'
        def compare():
            return compare_instances(a, b, [before], [after])
        self.assertEqual(compare()['targets'], ['two/meter'])
        self.assertEqual(compare()['status'], 'within_observations')
        after['controls']['two/state']['state'] = 'unexpected'
        self.assertEqual(compare()['status'], 'outside')
        self.assertEqual(compare()['compositions']['two']['outside'], ['two/gate'])
        self.assertEqual(compare()['compositions']['one']['changed'], [])
        b = mapping(revise(spec, {'edits': {'two': {'bind': {'press': 'Button'}}}}))
        self.assertEqual(compare()['status'], 'not_comparable')
        self.assertEqual(compare()['binding_changes'][0]['slot'], 'press')
        b = mapping(revise(spec, {'edits': {'two': {'set': {'amount': 3},
                     'members': {'meter': {'set': {'step': 1}}}}}}))
        self.assertEqual(compare()['targets'], [])
        self.assertEqual(compare()['outside'], ['two/gate', 'two/meter'])

    def test_source_revision_and_map_are_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            start = start_project('components', root/'first', game=combined_blueprint())
            args = start['revision_arguments']
            view = inspect_client_project(args['spec'], args['expected_files'])
            self.assertEqual(view['game']['components'], combined_blueprint()['components'])
            change = {'base_script_sha256': args['expected_files']['compiled.lua'], 'edits': {'two': {
                'bind': {'state': 'status'}, 'members': {'meter': {'set': {'step': 4}}}}}}
            new = start_project(out=root/'second', game=change, **args)
            self.assertEqual(new['parameter_changes'], [])
            self.assertEqual(new['member_changes'][0]['instance'], 'two/meter')
            self.assertEqual(new['binding_changes'][0]['after'], 'status')
            with self.assertRaises(ValueError):
                start_project(out=root/'wrong', game=change, **new['revision_arguments'])
            self.assertFalse((root/'wrong').exists())
            spec = read_json(root/'second/job.json')['components']
            config = mapping(spec)['component_map']
            code = compile_components(spec, b'')[0].decode()
            self.assertEqual(len(verify_map(config, '1'*64, code)), 8)
            config['instances']['two']['members']['gate']['controls']['value'] = 'oneValue'
            with self.assertRaises(ValueError):
                verify_map(config, '1'*64, code)

    def test_extraction_drops_project_bindings_and_unrelated_definitions(self):
        game = combined_blueprint()
        spec = game['components']
        spec['definitions'] = {'local@2': {'parameters': {}, 'lua': 'return {value=42}'},
                               'unused@1': {'parameters': {}, 'lua': 'return {}'}}
        spec['compositions']['pair@1']['members']['extra'] = {'type': 'local@2'}
        spec['defaults'] = {'pair@1': {'amount': 4}}
        spec['instances']['two']['overrides'] = {'amount': 6}
        with tempfile.TemporaryDirectory() as tmp:
            receipt = start_project('components', Path(tmp)/'first', game=game)
            job = receipt['revision_arguments']['spec']
            recipe = inspect_client_project(job, composition='pair@1')['recipe']
            self.assertEqual(recipe, {'compositions': spec['compositions'],
                                      'definitions': {'local@2': spec['definitions']['local@2']}})
            other = revise(None, {'components': {**recipe, 'instances': {'fresh': {'type': 'pair@1'}}}})
            item = execute(other).fresh
            self.assertEqual((item.advance(), item.members.extra.value), (1, 42))
            self.assertEqual(item.members.meter.controls.value, 'fresh/readout')
            with self.assertRaises(ValueError):
                inspect_client_project(job, composition='pair@2')


if __name__ == '__main__':
    unittest.main()

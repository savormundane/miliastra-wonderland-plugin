"""Meaningful static export checks against the separate Skill decoder."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import export_gia
import grouped_export
import static_export


class StaticExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'scene.gia'
        self.input = {
            'entities': [{
                'entity_id': 123, 'prefab_id': 10009001, 'name': '独立实体',
                'position': {'x': 3.125, 'y': -2.25, 'z': 7.5},
                'rotation': {'x': 11, 'y': -42, 'z': 4},
                'scale': {'x': .7, 'y': 1.2, 'z': 2.3},
                'appearance': {
                    'custom_color_enabled': True, 'color_argb': 0xB9823117,
                    'color_rgb': 0x123456, 'opacity': 44.25, 'blend_mode': 6701,
                    'custom_material_enabled': True, 'fill_material': 6710,
                },
                'collision': {'is_active': False, 'penetrable': True},
            }]
        }
        self.entities = export_gia.normalize_input_document(self.input)[0]

    def test_independent_static_fields_and_compare(self):
        result = static_export.build(self.entities, self.path, source_name='generated\\final.gia')
        data = self.path.read_bytes()
        actual = export_gia.decode_gia_bytes(data)
        self.assertEqual(actual['source_path'], 'generated\\final.gia')
        self.assertTrue(result['verification']['passed'])
        self.assertEqual(len(actual['entities']), 1)
        self.assertEqual(actual['parent_dep_links'], {})
        self.assertEqual(actual['parent_ref_links'], {})
        entity = actual['entities'][0]
        self.assertIsNone(entity['gia_parent_id'])
        self.assertTrue(entity['unit']['is_static'])
        self.assertEqual(entity['appearance']['color_argb'], 0xB9823117)
        self.assertEqual(entity['appearance']['color_rgb'], 0x123456)
        self.assertEqual(entity['appearance']['opacity'], 44.25)
        self.assertEqual(entity['appearance']['blend_mode'], 6701)
        self.assertEqual(entity['appearance']['fill_material'], 6710)
        self.assertEqual(entity['collision'], {'is_active': False, 'penetrable': True})
        self.assertTrue(static_export.check_static_gia(data, self.entities)['passed'])
        changed = copy.deepcopy(self.entities)
        changed[0]['appearance']['color_argb'] = 123
        self.assertFalse(static_export.check_static_gia(data, changed)['passed'])
        for key, value in [('gia_parent_id', 22), ('unit', {'is_static': False}),
                           ('visibility', {'model_visible': False}), ('display', {'display_type': 1})]:
            changed = copy.deepcopy(self.entities)
            changed[0][key] = value
            self.assertFalse(static_export.check_static_gia(data, changed)['passed'], key)

    def test_more_than_999_need_no_host(self):
        entities = []
        for i in range(1001):
            ent = copy.deepcopy(self.entities[0])
            ent['entity_id'] = i + 1
            ent['name'] = f'unit_{i}'
            entities.append(ent)
        result = static_export.build(entities, self.path)
        self.assertEqual(result['verification']['entity_count'], 1001)
        self.assertEqual(result['verification']['primary_count'], 1001)
        self.assertEqual(result['verification']['decoration_count'], 0)
        self.assertTrue(export_gia.verify_gia_roundtrip(result['expected_entities'], self.path.read_bytes())['passed'])

    def test_unsupported_semantics_are_rejected(self):
        cases = [
            ('gia_parent_id', 22),
            ('unit', {'is_static': False}),
            ('visibility', {'model_visible': False}),
            ('display', {'display_type': 1}),
            ('prefab_id', 10005018),
        ]
        for key, value in cases:
            with self.subTest(field=key):
                ent = copy.deepcopy(self.entities[0])
                ent[key] = value
                with self.assertRaises(ValueError):
                    static_export.build([ent], self.path)
                self.assertFalse(self.path.exists())

    def test_grouped_file_is_not_static(self):
        grouped = export_gia.pack_standalone_into_hosts(self.entities)
        grouped_export.build({'entities': grouped}, self.path, quiet=True)
        with self.assertRaisesRegex(ValueError, 'decoration assets'):
            static_export.check_static_gia(self.path.read_bytes())


if __name__ == '__main__':
    unittest.main()

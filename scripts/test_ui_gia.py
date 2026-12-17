"""Interface image-group GIA and classic/beyond mode conversion over vendored upstream code."""
import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from authoring_io import PLUGIN, read_json, write_json
from miliastra.assets.fit import build
from miliastra.native.ui_gia import (MAX_GROUP_CONTROLS, convert_mode, gia_mode, image_group_gia, main,
                                     normalize, top_level)

DRAWING = {'schema': 1, 'size': [8, 6], 'shapes': [
    {'kind': 'rect', 'box': [0, 0, 3, 1], 'color': [40, 150, 170, 255]},
    {'kind': 'ellipse', 'box': [4, 2, 7, 5], 'color': [255, 204, 80, 128]},
    {'kind': 'line', 'points': [0, 5, 3, 5], 'width': 1, 'color': [250, 247, 231, 255]},
]}


class UiGiaTests(unittest.TestCase):
    def test_vendored_files_match_recorded_upstream(self):
        for folder, licence in (('miliastra-image-editor', 'GPL-3.0'), ('miliastra-primitive-shape', 'MIT')):
            root = PLUGIN / 'vendor' / folder
            source = read_json(root / 'SOURCE.json')
            self.assertEqual(source['license'], licence)
            bundled = {p.name for p in root.iterdir() if p.is_file() and p.name != 'SOURCE.json'}
            self.assertEqual(bundled, set(source['files']))
            for name, digest in source['files'].items():
                self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest['sha256'], name)
            self.assertTrue((PLUGIN / source.get('license_file', f'vendor/{folder}/LICENSE')).is_file())

    def test_basic_shapes_map_to_centre_origin_interface_elements(self):
        rect, ellipse, line = normalize(DRAWING)['elements']
        self.assertEqual((rect['type'], rect['center'], rect['size']),
                         ('rectangle', {'x': -2.0, 'y': 2.0}, {'width': 4.0, 'height': 2.0}))
        self.assertEqual(rect['packed_color'], 0xFF2896AA)
        self.assertEqual((ellipse['type'], ellipse['center'], ellipse['size']),
                         ('ellipse', {'x': 2.0, 'y': -1.0}, {'rx': 2.0, 'ry': 2.0}))
        self.assertEqual(ellipse['packed_color'] >> 24, 128)
        self.assertEqual((line['type'], line['rotation'], line['size']),
                         ('rectangle', {'z': 0.0}, {'width': 4.0, 'height': 1.0}))

    def test_one_node_per_element_and_mode_round_trip(self):
        source = {'elements': [
            {'type': 'five_point_star', 'size': {'width': 40, 'height': 40}, 'color': '#FFCC00'},
            {'type': 'ring', 'center': {'x': 10, 'y': -5}, 'size': {'width': 30, 'height': 30},
             'rotation': 15, 'color': '#3366FF', 'alpha': 0.8},
            {'type': 'textbox', 'size': {'width': 120, 'height': 40}, 'textbox': {'text': '千星奇域', 'font_size': 24}},
        ], 'mask': {'shape': 'ellipse', 'size': {'width': 200, 'height': 100}}}
        beyond, count = image_group_gia(source, '标题牌')
        classic, _ = image_group_gia(source, '标题牌', 'classic')
        self.assertEqual(count, 3)
        self.assertEqual(sum(1 for field, _, _ in top_level(beyond) if field == 2), 3)
        self.assertEqual((gia_mode(beyond), gia_mode(classic)), ('beyond', 'classic'))
        self.assertEqual(convert_mode(classic, 'beyond'), beyond)
        self.assertEqual(convert_mode(beyond, 'classic'), classic)
        self.assertEqual(convert_mode(beyond, 'beyond'), beyond)

    def test_rejections(self):
        too_many = {'elements': [{'type': 'rectangle', 'size': {'width': 1, 'height': 1}}] * (MAX_GROUP_CONTROLS + 1)}
        cases = [
            (too_many, '1000'),
            ({'elements': [{'type': 'hexagon', 'size': {'width': 1, 'height': 1}}]}, 'type'),
            ({'elements': [{'type': 'rectangle', 'size': {'width': 0, 'height': 1}}]}, '正数'),
            ({'elements': [{'type': 'rectangle', 'size': {'width': 1, 'height': 1}, 'color': [1, 2, 3, 4], 'alpha': 9}]},
             '透明度'),
            ({'elements': [{'type': 'rectangle', 'size': {'width': 1, 'height': 1}, 'textbox': {'text': 'x'}}]},
             'textbox'),
        ]
        for source, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                normalize(source)
        with self.assertRaisesRegex(ValueError, 'GIA'):
            gia_mode(b'not a gia file at all, sorry')

    def test_cli_and_fit_write_the_requested_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'drawing.json'
            source.write_text(json.dumps(DRAWING), encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['ui-gia', str(source), '--out', str(root / 'ui'), '--mode', 'classic']), 0)
            manifest = read_json(root / 'ui/manifest.json')
            self.assertEqual((manifest['controls'], manifest['mode']), (3, 'classic'))
            self.assertTrue((root / 'ui/preview.png').is_file())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(['gia-mode', str(root / 'ui/asset.gia'), '--to', 'beyond', '--out',
                                       str(root / 'back')]), 0)
            back = (root / 'back/asset.gia').read_bytes()
            self.assertEqual(back, image_group_gia(DRAWING, 'drawing')[0])

            spec = root / 'fit.json'
            write_json(spec, {'schema': 2, 'budget': 8, 'max_controls': 40, 'work': 50, 'gia': True,
                              'gia_mode': 'classic'})
            build(source, spec, root / 'fit')
            self.assertEqual(gia_mode((root / 'fit/image/asset.gia').read_bytes()), 'classic')
            write_json(spec, {'schema': 2, 'gia_mode': 'classic'})
            with self.assertRaisesRegex(ValueError, 'gia=true'):
                build(source, spec, root / 'refused')
            self.assertFalse((root / 'refused').exists())


if __name__ == '__main__':
    unittest.main()

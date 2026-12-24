"""Interface image-group GIA and classic/beyond mode conversion."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from authoring_io import read_json, write_json
from miliastra.assets.fit import build
from miliastra.native.pictures import MOST, read
from miliastra.native.ui_gia import convert_mode, gia_mode, image_group_gia, main, top_level

DRAWING = {'schema': 1, 'size': [8, 6], 'shapes': [
    {'kind': 'rect', 'box': [0, 0, 3, 1], 'color': [40, 150, 170, 255]},
    {'kind': 'ellipse', 'box': [4, 2, 7, 5], 'color': [255, 204, 80, 128]},
    {'kind': 'line', 'points': [0, 5, 3, 5], 'width': 1, 'color': [250, 247, 231, 255]},
]}


class UiGiaTests(unittest.TestCase):
    def test_basic_shapes_become_elements_around_the_middle(self):
        rect, ellipse, line = read(DRAWING)['elements']
        self.assertEqual((rect['image'], rect['position_px'], rect['size_px'], rect['color']), (100001, [-2, 2], [4, 2], '#2896AA'))
        self.assertEqual((ellipse['image'], ellipse['position_px'], ellipse['size_px']), (100002, [2, -1], [4, 4]))
        self.assertAlmostEqual(ellipse['opacity'], 128 / 255)
        self.assertEqual((line['image'], line['rotation_deg'], line['size_px']), (100001, 0, [4, 1]))
        slope = read({'schema': 1, 'size': [6, 6], 'shapes': [{'kind': 'line', 'points': [0, 5, 3, 2], 'width': 1, 'color': [0, 0, 0, 255]}]})
        self.assertAlmostEqual(slope['elements'][0]['rotation_deg'], 45)  # counter-clockwise, y up

    def test_composite_shapes_are_cut_into_the_shapes_controls_have(self):
        def pieces(**row):
            return read({'elements': [row]})['elements']

        corners = pieces(type='rounded_rect', name='btn', center=[10, 20], size=[40, 20], radius=5, color='#336699')
        self.assertEqual(sorted(p['image'] for p in corners), [100001] * 2 + [100002] * 4)
        self.assertEqual(sorted(tuple(p['position_px']) for p in corners if p['image'] == 100002), [(-5, 15), (-5, 25), (25, 15), (25, 25)])
        self.assertTrue(all(p['name'].startswith('btn_') for p in corners))
        capsule = pieces(type='capsule', size=[60, 20])
        self.assertEqual(sorted(p['position_px'][0] for p in capsule), [-20, 0, 20])
        corner = pieces(type='polygon', points=[[0, 0], [30, 0], [30, 10], [10, 10], [10, 30], [0, 30]])
        self.assertEqual([p['image'] for p in corner], [100001, 100001])
        slope = pieces(type='polygon', points=[[0, 0], [30, 0], [0, 40]])
        self.assertEqual([p['image'] for p in slope], [100003, 100003])
        self.assertAlmostEqual(sum(p['size_px'][0] * p['size_px'][1] / 2 for p in slope), 600, places=3)
        with self.assertRaisesRegex(ValueError, '不透明'):
            pieces(type='rounded_rect', size=[10, 10], radius=2, alpha=.5)

    def test_one_node_per_element_and_mode_round_trip(self):
        source = read({'elements': [
            {'type': 'five_point_star', 'size': [40, 40], 'color': '#FFCC00'},
            {'type': 'ring', 'center': [10, -5], 'size': [30, 30], 'rotation': 15, 'color': '#3366FF', 'alpha': 0.8},
            {'type': 'text', 'size': [120, 40], 'text': '千星奇域', 'font_size': 24},
        ], 'mask': {'shape': 'ellipse', 'size': [200, 100]}})
        beyond, count = image_group_gia(source, '标题牌')
        classic, _ = image_group_gia(source, '标题牌', 'classic')
        self.assertEqual(count, 3)
        self.assertEqual(sum(1 for field, _, _ in top_level(beyond) if field == 2), 3)
        self.assertEqual((gia_mode(beyond), gia_mode(classic)), ('beyond', 'classic'))
        self.assertEqual(convert_mode(classic, 'beyond'), beyond)
        self.assertEqual(convert_mode(beyond, 'classic'), classic)
        self.assertEqual(convert_mode(beyond, 'beyond'), beyond)

    def test_rejections(self):
        square = {'type': 'rectangle', 'size': [1, 1]}
        for row, message in (([square] * (MOST + 1), '1000'), ([{**square, 'type': 'hexagon'}], 'type'), ([{**square, 'size': [0, 1]}], '正数|大于'),
                             ([{**square, 'alpha': 9}], 'alpha|透明'), ([{**square, 'text': 'x'}], 'text')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                read({'elements': row})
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
            self.assertEqual(back, image_group_gia(read(DRAWING), 'drawing')[0])

            spec = root / 'fit.json'
            write_json(spec, {'schema': 2, 'max_controls': 40, 'gia': True, 'gia_mode': 'classic'})
            build(source, spec, root / 'fit')
            self.assertEqual(gia_mode((root / 'fit/image/asset.gia').read_bytes()), 'classic')
            write_json(spec, {'schema': 2, 'gia_mode': 'classic'})
            with self.assertRaisesRegex(ValueError, 'gia=true'):
                build(source, spec, root / 'refused')
            self.assertFalse((root / 'refused').exists())


if __name__ == '__main__':
    unittest.main()

"""Upstream tools bundled unchanged: GIL script export and graph layout, composite interface
shapes, the 2D image and sound index, the Lua webui library and picture-to-block scenes."""
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from authoring_io import PLUGIN, read_json
from level_authoring import export_scripts, graph_layout, register_script
from miliastra.client.webui import install
from miliastra.native.scene import read_gia
from miliastra.native.ui_gia import normalize
import resource_catalogue

VENDORED = {
    'miliastra-gil-toolkit': 'MIT',
    'qianxing-pintu-algorithm': 'MIT',
    'miliastra-2d-lua-skill': 'MIT',
    'genshin-ugc-webui': 'MIT',
    'ugc-file-generate-utils': 'Apache-2.0',
    'genshin-miliastra-mcp-models': 'MIT',
    'miliastra-crazyworld': 'GPL-3.0',
}
ENTRANCE = PLUGIN / 'samples' / 'creator-demos' / 'gil' / 'entrance.gil'
GRAPHS = PLUGIN / 'vendor' / 'ayaya' / 'assets' / 'gil-templates' / 'server' / 'direct_export_smoke_test.gil'


def element(kind, **fields):
    return normalize({'elements': [dict(type=kind, **fields)]})['elements']


class VendoredFilesTests(unittest.TestCase):
    def test_vendored_files_match_recorded_upstream(self):
        for folder, licence in VENDORED.items():
            root = PLUGIN / 'vendor' / folder
            source = read_json(root / 'SOURCE.json')
            self.assertEqual(source['license'], licence, folder)
            bundled = {p.relative_to(root).as_posix() for p in root.rglob('*')
                   if p.is_file() and '__pycache__' not in p.parts} - {'SOURCE.json'}
            self.assertEqual(bundled, set(source['files']), folder)
            self.assertIn('LICENSE', bundled, folder)
            for name, record in source['files'].items():
                data = (root / name).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), record['sha256'], name)
                blob = hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()
                self.assertEqual(blob, record['git_blob_sha1'], name)

    def test_unbundled_upstream_parts_stay_out(self):
        pintu = PLUGIN / 'vendor' / 'qianxing-pintu-algorithm'
        self.assertEqual({p.suffix for p in pintu.iterdir()} - {'', '.json', '.py'}, set())
        self.assertFalse((PLUGIN / 'vendor' / 'genshin-ugc-webui' / 'install.py').exists())


class LevelScriptTests(unittest.TestCase):
    def test_scripts_export_with_safe_unique_names(self):
        data, _ = register_script(ENTRANCE.read_bytes(), 'main.lua', b'print("a")\n')
        data, _ = register_script(data, '../evil.lua', b'print("b")\n')
        with tempfile.TemporaryDirectory() as tmp:
            level = Path(tmp) / 'level.gil'
            level.write_bytes(data)
            out = Path(tmp) / 'scripts'
            result = export_scripts(level, out)
            files = {row['name']: row['file'] for row in result['scripts']}
            self.assertEqual(files['main.lua'], 'main.lua')
            self.assertRegex(files['../evil.lua'], r'^script-\d+\.lua$')
            self.assertEqual((out / 'main.lua').read_bytes(), b'print("a")\n')
            index = json.loads((out / 'scripts.json').read_text(encoding='utf-8'))
            self.assertEqual(index['input_sha256'], hashlib.sha256(data).hexdigest())
            self.assertEqual(sorted(p.name for p in out.iterdir()),
                             sorted(['scripts.json', *files.values()]))
            with self.assertRaises(Exception):
                export_scripts(level, out)

    def test_graph_layout_lists_node_coordinates(self):
        layout = graph_layout(GRAPHS)
        self.assertEqual(layout['schema'], 'qianxing-graph-layout/v1')
        self.assertGreater(layout['graph_count'], 0)
        node = layout['graphs'][0]['nodes'][0]
        self.assertEqual(set(node), {'nodeIndex', 'nodeId', 'x', 'y'})
        self.assertEqual(graph_layout(ENTRANCE)['graph_count'], 0)


class CompositeShapeTests(unittest.TestCase):
    def test_rounded_rectangle_is_two_rectangles_and_four_corners(self):
        parts = element('rounded_rect', name='btn', center={'x': 10, 'y': 20}, size={'width': 40, 'height': 20}, radius=5, color='#336699')
        kinds = sorted(p['type'] for p in parts)
        self.assertEqual(kinds, ['ellipse'] * 4 + ['rectangle'] * 2)
        corners = sorted((p['center']['x'], p['center']['y']) for p in parts if p['type'] == 'ellipse')
        self.assertEqual(corners, [(-5.0, 15.0), (-5.0, 25.0), (25.0, 15.0), (25.0, 25.0)])
        self.assertTrue(all(p['name'].startswith('btn_') for p in parts))

    def test_horizontal_capsule_keeps_its_ends_on_the_x_axis(self):
        parts = element('capsule', center={'x': 0, 'y': 0}, size={'width': 60, 'height': 20}, color='#FFFFFF')
        ends = sorted(p['center']['x'] for p in parts if p['type'] == 'ellipse')
        self.assertEqual(ends, [-20.0, 20.0])
        body = next(p for p in parts if p['type'] == 'rectangle')
        self.assertAlmostEqual(abs(body['rotation']['z']) % 180, 90)

    def test_composites_must_be_opaque(self):
        with self.assertRaisesRegex(ValueError, '不透明'):
            element('rounded_rect', center={'x': 0, 'y': 0}, size={'width': 10, 'height': 10}, radius=2, color='#FFFFFF', alpha=128)

    def test_polygon_triangles_cover_the_outline(self):
        outline = [[0, 0], [30, 0], [30, 10], [10, 10], [10, 30], [0, 30]]
        triangles = element('polygon', points=outline, color='#00FF00')
        self.assertTrue(all(p['type'] == 'triangle' for p in triangles))
        area = sum(p['size']['width'] * p['size']['height'] / 2 for p in triangles)
        self.assertAlmostEqual(area, 500, delta=5)

    def test_line_rotation_is_counter_clockwise_with_y_up(self):
        drawing = {'schema': 1, 'size': [6, 6], 'shapes': [
            {'kind': 'line', 'points': [0, 5, 3, 2], 'width': 1, 'color': [0, 0, 0, 255]}]}
        line, = normalize(drawing)['elements']
        self.assertAlmostEqual(line['rotation']['z'], 45)


class TwoDIndexTests(unittest.TestCase):
    def test_images_and_sounds_are_searchable(self):
        images = resource_catalogue.search('7.3', '金币', resource_type='image')['resources']
        self.assertTrue(images)
        self.assertTrue(all(r['evidence'] == 'third_party_index' for r in images))
        self.assertIn('ui_role', images[0]['usage'])
        sounds = resource_catalogue.search('7.3', '', resource_type='sound')['resources']
        self.assertEqual(len({r['id'] for r in sounds}), len(sounds))
        described = [r for r in sounds if r.get('description')]
        self.assertGreater(len(described), 1000)
        self.assertEqual({r['description_basis'] for r in described}, {'ai_generated_listening_note'})


class WebuiTests(unittest.TestCase):
    def test_install_copies_library_sample_and_readme(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'webui'
            install(out, name='ui_page.lua')
            names = {p.name for p in out.iterdir()}
            self.assertIn('ui_page.lua', names)
            self.assertIn('README-webui.md', names)
            self.assertIn('webui.lua', names)
            self.assertEqual(read_json(out / 'manifest.json')['kind'], 'webui-library')
            with self.assertRaises(Exception):
                install(out)
        with self.assertRaises(ValueError):
            install(Path(tempfile.gettempdir()) / 'never-written', name='webui_x.lua')


class PixelArtTests(unittest.TestCase):
    def test_picture_becomes_static_blocks_that_read_back(self):
        from PIL import Image
        from scene_pixel_art import build
        with tempfile.TemporaryDirectory() as tmp:
            picture = Path(tmp) / 'p.png'
            image = Image.new('RGBA', (4, 3), (230, 30, 30, 255))
            image.putpixel((0, 2), (30, 60, 230, 255))
            image.putpixel((3, 0), (0, 0, 0, 0))
            image.save(picture)
            out = Path(tmp) / 'out'
            build(picture, out)
            records = read_gia((out / 'pixel-art.gia').read_bytes(), static_only=True)
            self.assertEqual(len(records), 11)
            blocks = read_json(out / 'blocks.json')
            bottom_left = next(b for b in blocks['blocks'] if b['name'] == 'Pixel_0_0')
            others = {b['template_id'] for b in blocks['blocks'] if b['name'] != 'Pixel_0_0'}
            self.assertEqual(len(others), 1)
            self.assertNotIn(bottom_left['template_id'], others)
            self.assertTrue(math.isclose(bottom_left['position_m'][1], 0, abs_tol=1e-6))


if __name__ == '__main__':
    unittest.main()

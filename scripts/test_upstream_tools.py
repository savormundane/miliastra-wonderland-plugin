"""Upstream tools bundled unchanged: GIL script export and graph layout, the 2D image
and sound index, and picture-to-block scenes."""
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path
from editor_levels import editor_level

from authoring_io import PLUGIN, read_json
from level_authoring import export_scripts, graph_layout, register_script
from miliastra.native.scene import read_gia
import resource_catalogue

VENDORED = {
    'miliastra-2d-lua-skill': 'MIT',
    'genshin-miliastra-mcp-models': 'MIT',
    'miliastra-crazyworld': 'GPL-3.0',
}
ENTRANCE = PLUGIN / 'samples' / 'creator-demos' / 'gil' / 'entrance.gil'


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
        layout = graph_layout(editor_level('graphs'))
        self.assertEqual(layout['schema'], 'miliastra-graph-layout/v1')
        self.assertGreater(layout['graph_count'], 0)
        node = layout['graphs'][0]['nodes'][0]
        self.assertEqual(set(node), {'nodeIndex', 'nodeId', 'x', 'y'})
        self.assertEqual(graph_layout(ENTRANCE)['graph_count'], 0)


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

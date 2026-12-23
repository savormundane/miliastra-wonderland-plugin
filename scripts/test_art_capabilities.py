"""Whitebox elements, the bundled object catalogue, any-colour pixel art and one-run levels with scenery."""
import json
import tempfile
import unittest
from pathlib import Path

from authoring_io import read_json, write_json
from level_authoring import initial_level
from level_inventory import container, fields, unique, vals
from miliastra.native import model_gia
from miliastra.native.scene import ordinary_object, read_gia
from miliastra.native.scene_settings import inspect_settings

BENCH = {'schema': 1, 'name': '长凳', 'parts': [
    {'name': '座板', 'shape': 'cube', 'position_m': [0, 0.42, 0], 'scale': [1.8, 0.08, 0.48], 'color': '#AD7146'},
    {'name': '左腿', 'shape': '长方体', 'position_m': [-0.64, 0.19, 0], 'scale': [0.14, 0.38, 0.42],
     'color': [66, 86, 80], 'opacity': 80, 'solid': False},
    {'name': '灯', 'template_id': 20002125, 'position_m': [0.64, 0.6, 0], 'rotation_deg': [0, 45, 0]},
]}


class ElementGiaTests(unittest.TestCase):
    def test_parts_read_back_with_colour_and_collision(self):
        elements = model_gia.normalize(BENCH)
        back = model_gia.decode(model_gia.encode(elements))
        self.assertEqual(model_gia.comparable(back), model_gia.comparable(elements))
        seat, leg, lamp = back[0]['parts']
        self.assertEqual(seat['colour'], {'rgb': 0xAD7146, 'opacity': 100.0, 'blend': 'cover'})
        self.assertEqual((leg['colour']['opacity'], leg['solid']), (80.0, False))
        self.assertIsNone(lamp['colour'])
        self.assertEqual(lamp['template_id'], 20002125)

    def test_host_matches_the_editor_element_layout(self):
        element, = model_gia.normalize({'schema': 1, 'name': 'White Square', 'parts': [
            {'name': 'Decoration_1', 'shape': 'cube', 'scale': [10, 0.01, 10], 'color': '#FFFFFF'}]})
        _, root = container(model_gia.encode([element]))
        asset = fields(unique(root, 1))
        self.assertEqual(unique(asset, 5, 0), 1)
        core = fields(unique(fields(unique(asset, 11)), 1))
        self.assertEqual((unique(core, 2, 0), unique(core, 10, 0)), (model_gia.HOST, 1))
        props = sorted(unique(fields(raw), 1, 0) for raw in vals(core, 6))
        comps = sorted(unique(fields(raw), 1, 0) for raw in vals(core, 7))
        self.assertEqual(props, [1, 13, 14, 38, 40, 61, 62, 111])
        self.assertEqual(comps, [1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 16, 17, 19, 20, 22])

    def test_several_elements_and_limits(self):
        spec = {'schema': 1, 'elements': [
            {'key': 'a', 'name': 'A', 'parts': [{'shape': 'sphere'}]},
            {'key': 'b', 'name': 'B', 'parts': [{'shape': 'cone'}, {'shape': 'cylinder'}]}]}
        back = model_gia.decode(model_gia.encode(model_gia.normalize(spec)))
        self.assertEqual([len(e['parts']) for e in back], [1, 2])
        for bad, message in (({'schema': 1, 'parts': [{'shape': 'torus'}]}, '未知白盒形状'),
                             ({'schema': 1, 'parts': [{'shape': 'cube'}] * 1000}, '1–999'),
                             ({'schema': 1, 'parts': [{'shape': 'cube', 'scale': [1, 0, 1]}]}, '缩放必须为正'),
                             ({'schema': 1, 'parts': [{'shape': 'cube', 'opacity': 50}]}, 'color'),
                             ({'schema': 1, 'parts': [{'shape': 'cube', 'template_id': 1}]}, '二选一')):
            with self.assertRaisesRegex(ValueError, message):
                model_gia.normalize(bad)

    def test_elements_and_instances_go_into_a_level(self):
        from miliastra.native.core import audit
        from miliastra.native.prefabs import author_objects

        data, mapping = model_gia.add_elements_to_gil(initial_level('t'), model_gia.normalize(BENCH))
        data, made = author_objects(data, {'op': 'instantiate_object_templates', 'instances': [
            {'key': 'one', 'name': '长凳', 'template_id': mapping['model'], 'position_m': [3, 0, 2]}]}, '.')
        self.assertEqual(len(made['instances'][0]['decoration_ids']), 3)
        self.assertEqual(audit(data)['status'], 'passed')


class SceneTests(unittest.TestCase):
    def test_catalogue_models_and_coloured_shapes_build(self):
        from scene_authoring import build

        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / 'scene.json'
            write_json(spec, {'schema': 1, 'version': '7.2', 'mode': 'beyond', 'objects': [
                {'key': 'wall', 'name': '石质围墙', 'template_id': 20001117, 'position_m': [0, 0, 0]},
                {'key': 'ball', 'name': '红球', 'shape': 'sphere', 'position_m': [2, 0.5, 0],
                 'color': '#CC2222', 'solid': False}]})
            result = build(spec, Path(tmp) / 'out')
            self.assertEqual(result['catalogue_listed_templates'], [10009002, 20001117])
            ball, wall = read_gia((Path(tmp) / 'out/scene.gia').read_bytes(), static_only=True)
            self.assertEqual((ball['colour']['rgb'], ball['solid']), (0xCC2222, False))
            self.assertNotIn('colour', wall)
            self.assertTrue((Path(tmp) / 'out/preview.png').exists())

    def test_catalogue_search_finds_scenery_with_sizes(self):
        from resource_catalogue import search

        rows = search('7.2', '石质围墙', 'model')['resources']
        wall = next(r for r in rows if r['id'] == 20001117)
        self.assertEqual((wall['selection'], wall['dimensions_verified']), ('catalogue_listed', False))
        self.assertEqual(wall['dimensions'], [1.401, 2.502, 3.581])


class PixelArtTests(unittest.TestCase):
    def test_whitebox_pixels_keep_exact_colours_and_merge_runs(self):
        from PIL import Image
        from scene_pixel_art import build

        with tempfile.TemporaryDirectory() as tmp:
            picture = Path(tmp) / 'p.png'
            image = Image.new('RGBA', (4, 2), (12, 200, 90, 255))
            image.putpixel((3, 0), (250, 10, 10, 255))
            image.putpixel((0, 1), (0, 0, 0, 0))
            image.save(picture)
            result = build(picture, Path(tmp) / 'out', blocks_kind='whitebox', width=4)
            records = read_gia((Path(tmp) / 'out/pixel-art.gia').read_bytes(), static_only=True)
            self.assertEqual(result['block_count'], 3)
            self.assertEqual(sorted(r['colour']['rgb'] for r in records), [0x0CC85A, 0x0CC85A, 0xFA0A0A])
            self.assertEqual(max(r['scale'][0] for r in records), 0.30000001192092896)


    def test_whitebox_pixels_merge_into_rectangles(self):
        from PIL import Image
        from scene_pixel_art import build

        with tempfile.TemporaryDirectory() as tmp:
            picture = Path(tmp) / 'p.png'
            Image.new('RGBA', (3, 3), (40, 60, 200, 255)).save(picture)
            result = build(picture, Path(tmp) / 'out', blocks_kind='whitebox', width=3)
            self.assertEqual(result['block_count'], 1)
            record = read_gia((Path(tmp) / 'out/pixel-art.gia').read_bytes(), static_only=True)[0]
            self.assertEqual([round(v, 3) for v in record['scale']], [0.3, 0.3, 0.1])


class BuilderScriptTests(unittest.TestCase):
    SCRIPT = (
        'from scene_builder import Assembly, MiliastraSceneBuilder, P_BOX\n'
        'def build():\n'
        '    b = MiliastraSceneBuilder("哨塔")\n'
        '    b.box("base", "塔基", -1, 1, -1, 1, 0, 0.6, color=(0.5, 0.5, 0.5, 1))\n'
        '    arm = Assembly("arm").box("臂", 0.5, 1.5, -0.1, 0.1, 2, 2.2, (1, 0, 0, 1))\n'
        '    b.place_assembly("arms", "R.", arm, 0, 0, 0)\n'
        '    b.place_assembly("arms", "L.", arm, 0, 0, 0, mirror_x=True)\n'
        '    for i in range(COUNT):\n'
        '        b.box("dots", f"点{i}", 3 + i * 0.02, 3.01 + i * 0.02, 0, 0.01, 0, 0.01, color=(0, 0, 1, 1))\n'
        '    return b\n')

    def test_builder_script_becomes_an_element(self):
        from scene_authoring import model

        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'tower.py'
            script.write_text(self.SCRIPT.replace('COUNT', '0'), encoding='utf-8')
            model(script, Path(tmp) / 'out')
            spec = read_json(Path(tmp) / 'out/model.json')
            element = spec['elements'][0]
            self.assertEqual((element['key'], element['name']), ('tower', '哨塔'))
            base, right, left = element['parts']
            self.assertEqual(base['position_m'], [0.0, 0.3, 0.0])   # Blender Z up becomes native Y
            self.assertEqual(base['scale'], [2.0, 0.6, 2.0])
            self.assertEqual((right['position_m'][0], left['position_m'][0]), (1.0, -1.0))
            self.assertEqual(right['color'], '#FF0000')
            for name in ('model.gia', 'preview.png', 'hero.png'):
                self.assertTrue((Path(tmp) / 'out' / name).exists(), name)

    def test_large_builds_split_into_elements(self):
        from scene_authoring import builder_spec

        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'big.py'
            script.write_text(self.SCRIPT.replace('COUNT', '1000'), encoding='utf-8')
            spec = builder_spec(script)
            self.assertEqual([len(e['parts']) for e in spec['elements']], [999, 4])
            self.assertEqual(len(model_gia.normalize(spec)), 2)


    def test_scene_objects_can_come_from_a_builder_script(self):
        from scene_authoring import build

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'garden.py').write_text(
                'from scene_builder import MiliastraSceneBuilder\n'
                'def build():\n'
                '    b = MiliastraSceneBuilder("小院")\n'
                '    b.box("ground", "草地", -5, 5, -5, 5, -0.2, 0, (0.4, 0.55, 0.3, 1))\n'
                '    b.fit("plants", "灌木", 20001187, 1, 2, 0, anchor="bottom")\n'
                '    return b\n', encoding='utf-8')
            write_json(root / 'scene.json', {'schema': 1, 'version': '7.2', 'mode': 'beyond', 'builder': 'garden.py',
                                             'objects': [{'key': 'lamp', 'name': '石灯', 'shape': 'cube',
                                                          'position_m': [0, 0.5, 0]}]})
            result = build(root / 'scene.json', root / 'out')
            self.assertEqual(result['object_count'], 3)
            records = read_gia((root / 'out/scene.gia').read_bytes(), static_only=True)
            shrub = next(r for r in records if r['template_id'] == 20001187)
            # Builder (X, Y, Z up) becomes native (x, y up, z); fit() lifts the pivot onto the ground.
            self.assertEqual([round(v, 2) for v in shrub['position_m']], [1.0, 0.11, 2.0])
            self.assertIn(str(root / 'garden.py'), read_json(root / 'out/manifest.json')['inputs'])


class CoplanarTests(unittest.TestCase):
    def test_flush_faces_are_separated_and_the_floor_clears_the_ground(self):
        from miliastra.native import coplanar

        panel = {'template_id': 10009001, 'position_m': [0, 1, 0], 'rotation_deg': [0, 0, 0], 'scale': [2, 2, 0.2]}
        trim = {'template_id': 10009001, 'position_m': [0, 1, 0.05], 'rotation_deg': [0, 0, 0], 'scale': [0.4, 0.4, 0.1]}
        self.assertEqual(len(coplanar.find([panel, trim])), 1)       # both front faces at z = 0.1
        parts, moved = coplanar.separate([panel, trim])
        self.assertEqual(len(moved), 1)
        self.assertEqual(coplanar.find(parts), [])
        self.assertGreater(parts[1]['position_m'][2] + parts[1]['scale'][2] / 2, 0.1 + 0.005)
        self.assertEqual(parts[0], dict(panel, scale=list(panel['scale']), position_m=list(panel['position_m'])))

    def test_scene_floor_at_height_zero_is_lifted(self):
        from scene_authoring import build

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'scene.json', {'schema': 1, 'version': '7.2', 'mode': 'beyond', 'objects': [
                {'key': 'floor', 'name': '地面', 'shape': 'cube', 'position_m': [0, -0.25, 0], 'scale': [10, 0.5, 10]}]})
            result = build(root / 'scene.json', root / 'out')
            self.assertEqual(result['coplanar_faces_separated'], 1)
            floor = read_gia((root / 'out/scene.gia').read_bytes(), static_only=True)[0]
            self.assertGreater(floor['position_m'][1] + floor['scale'][1] / 2, 0.005)


class PreviewTests(unittest.TestCase):
    def test_front_view_follows_the_left_handed_game_frame(self):
        from PIL import Image
        from model_preview import render, triangles

        part = {'template_id': 10009001, 'position_m': [2, 0, 0], 'rotation_deg': [0, 0, 0], 'scale': [1, 1, 1],
                'colour': {'rgb': 0xFF0000, 'opacity': 100.0, 'blend': 'cover'}}
        centre = dict(part, position_m=[0, 0, 0], colour={'rgb': 0x0000FF, 'opacity': 100.0, 'blend': 'cover'})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'p.png'
            render(triangles([part, centre]), path, size=100)
            front = Image.open(path).crop((100, 0, 200, 100)).convert('RGB')
            reds = [x for x in range(100) for y in range(100)
                    if (px := front.getpixel((x, y)))[0] > 100 and px[0] > 3 * px[2]]
            # Seen from +Z, the game's +X lies on the viewer's left.
            self.assertTrue(reds and max(reds) < 50)


    def test_prism_edges_point_backwards_like_the_editor(self):
        # Editor thumbnails show the edge of the unrotated prism at -Z; the pivot is the centre of the triangle.
        from model_preview import MESHES
        for template, low, high in ((10009004, -0.5, 0.25), (10009006, -0.5, 0.25), (10009005, -0.5, 0.4045)):
            depth = [p[2] for tri in MESHES[template] for p in tri]
            self.assertAlmostEqual(min(depth), low, places=3)
            self.assertAlmostEqual(max(depth), high, places=3)


class MechSampleTests(unittest.TestCase):
    def test_mech_sample_fits_one_element_and_reads_back(self):
        from scene_authoring import builder_spec
        spec = builder_spec(Path(__file__).resolve().parents[1] / 'samples/creator-demos/mech/mech.py')
        element, = spec['elements']
        self.assertEqual(len(element['parts']), 994)
        elements = model_gia.normalize(spec)
        self.assertEqual(model_gia.comparable(model_gia.decode(model_gia.encode(elements))),
                         model_gia.comparable(elements))


class WebPreviewTests(unittest.TestCase):
    def test_glb_mirrors_z_and_groups_by_colour(self):
        import struct
        from model_web import glb
        parts = [
            {'template_id': 10009001, 'position_m': [0, 0.5, 2], 'rotation_deg': [0, 0, 0], 'scale': [1, 1, 1],
             'colour': {'rgb': 0xFF0000, 'opacity': 100.0, 'blend': 'cover'}},
            {'template_id': 10009002, 'position_m': [3, 0.5, 0], 'rotation_deg': [0, 0, 0], 'scale': [1, 1, 1],
             'colour': {'rgb': 0x0000FF, 'opacity': 100.0, 'blend': 'cover'}},
        ]
        data = glb(parts)
        magic, version, length = struct.unpack_from('<III', data)
        self.assertEqual((magic, version, length), (0x46546C67, 2, len(data)))
        size, kind = struct.unpack_from('<II', data, 12)
        self.assertEqual(kind, 0x4E4F534A)
        document = json.loads(data[20:20 + size])
        self.assertEqual(sum(len(m['primitives']) for m in document['meshes']), 2)
        boxes = sorted((a['min'], a['max']) for a in document['accessors'])
        # The red box sits at game z = +2, so the glTF copy sits at z = -2.
        red = [b for b in boxes if b[0][0] < 0][0]
        self.assertAlmostEqual(red[0][2], -2.5, places=5)
        self.assertAlmostEqual(red[1][2], -1.5, places=5)

    def test_model_writes_a_self_contained_page(self):
        from scene_authoring import model
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'bench.json', BENCH)
            model(root / 'bench.json', root / 'out')
            page = (root / 'out/preview.html').read_text(encoding='utf-8')
            self.assertIn('长凳', page)
            self.assertIn('MiliastraViewer', page)
            self.assertNotIn('__GLB_BASE64__', page)


class MotionTests(unittest.TestCase):
    def test_motions_become_path_waypoints(self):
        from miliastra.native.motion import mover, waypoints
        steps, loop = waypoints({'spin': {'axis': 'z', 'seconds': 8}})
        self.assertEqual(loop, 'restart')
        self.assertEqual([s['rotation_deg'][2] for s in steps], [90, 180, 270, 360])
        self.assertEqual(sum(s['seconds'] for s in steps), 8)
        steps, _ = waypoints({'swing': {'axis': 'x', 'angle_deg': 30, 'seconds': 4}})
        self.assertEqual([s['rotation_deg'][0] for s in steps], [30, 0, -30, 0])
        steps, _ = waypoints({'move': {'offset_m': [0, 2, 0], 'seconds': 6}})
        self.assertEqual([s['position_m'] for s in steps], [[0, 2, 0], [0, 0, 0]])
        self.assertEqual(mover({'spin': {'axis': 'y', 'seconds': 4}}, '转台')['active'], True)
        for bad in ({'spin': {'axis': 'w', 'seconds': 4}}, {'fly': {}}, {'spin': {'axis': 'y', 'seconds': 0}},
                    {'spin': {'axis': 'y', 'seconds': 4}, 'move': {'offset_m': [0, 1, 0], 'seconds': 2}}):
            with self.assertRaises(ValueError):
                waypoints(bad)

    def test_moving_elements_get_a_mover_in_the_level(self):
        from production_core import produce
        from miliastra.native.scene import typed_record
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fan = {'key': 'fan', 'name': '风扇', 'parts': [
                {'name': '叶', 'shape': 'cube', 'position_m': [0, 0, 0], 'scale': [2, 0.2, 0.05], 'color': '#DDDDDD'}]}
            write_json(root / 'models.json', {'schema': 1, 'elements': [fan, {'key': 'bench', 'name': '长凳', 'parts': BENCH['parts']}]})
            objects = [
                {'key': 'ground', 'name': '地面', 'shape': 'cube', 'position_m': [0, -0.25, 0], 'scale': [6, 0.5, 6]},
                {'key': 'fan-1', 'name': '风扇', 'model': 'fan', 'position_m': [0, 2, 0],
                 'motion': {'spin': {'axis': 'z', 'seconds': 4}}},
                {'key': 'bench-1', 'name': '长凳', 'model': 'bench', 'position_m': [2, 0, 0]}]
            write_json(root / 'scene.json', {'schema': 1, 'name': '风扇', 'version': '7.2', 'mode': 'beyond',
                                             'models': 'models.json', 'objects': objects})
            write_json(root / 'level.json', {'schema': 'miliastra-level-spec/v1', 'id': 'fan', 'templates': []})
            write_json(root / 'job.json', {'schema': 2, 'level': {'spec': 'level.json'}, 'scene': {'spec': 'scene.json'}})
            produce(root / 'job.json', root / 'out')
            elements = read_json(root / 'out/scene/level-placement.json')['elements']
            _, level = container((root / 'out/level.gil').read_bytes())
            templates = {fields(raw)[0][2]: raw for raw in vals(fields(unique(level, 4)), 1)}
            self.assertIsNotNone(typed_record(templates[elements['fan']], 8, 4))
            self.assertIsNone(typed_record(templates[elements['bench']], 8, 4))
            # The fan already placed carries its own copy of the mover, as every editor-made placement does.
            placed = [raw for raw in vals(fields(unique(level, 5)), 1)
                      if unique(fields(unique(fields(raw), 2, default=b'')), 1, 0) == elements['fan']]
            self.assertEqual(len(placed), 1)
            self.assertEqual(typed_record(placed[0], 7, 4), typed_record(templates[elements['fan']], 8, 4))
            page = (root / 'out/scene/preview.html').read_text(encoding='utf-8')
            self.assertIn('"node":"move:0"', page)
            # Two placements of one element cannot move differently.
            objects.append({'key': 'fan-2', 'name': '风扇', 'model': 'fan', 'position_m': [3, 2, 0]})
            write_json(root / 'scene.json', {'schema': 1, 'version': '7.2', 'mode': 'beyond',
                                             'models': 'models.json', 'objects': objects})
            from scene_authoring import build
            with self.assertRaisesRegex(ValueError, '同一个元件'):
                build(root / 'scene.json', root / 'again')


class TerrainTests(unittest.TestCase):
    def test_regions_in_metres_become_cells_and_layers(self):
        from miliastra.native.atmosphere import DEFAULT_ORIGIN, normalize, terrain_op
        env = normalize({'terrain': [
            {'from_m': [-4, -4], 'to_m': [4, 4], 'top_m': 5, 'material': 'snow'},
            {'from_m': [8, 0], 'to_m': [12, 4], 'top_m': -2.5, 'water_top_m': 0}]})
        self.assertEqual(env['terrain'][0]['layers'], 3)
        self.assertEqual((env['terrain'][1]['layers'], env['terrain'][1]['water_layers']), (0, 1))
        op = terrain_op(env, 7, DEFAULT_ORIGIN)
        # Cells are 5 m with edges on multiples of 5; a region too thin for any centre takes the cell under it.
        self.assertEqual([c['index'] for c in op['cells']], [[109, 109], [109, 110], [110, 109], [110, 110], [112, 110]])
        for bad in ({'terrain': [{'from_m': [0, 0], 'top_m': 1}]}, {'terrain': [{'from_m': [0, 0]}]},
                    {'terrain': [{'from_m': [0, 0], 'top_m': 0, 'water_top_m': 0}]}, {'hour': 9, 'terrain': []}):
            with self.assertRaises(ValueError):
                normalize(bad)

    def test_produce_writes_terrain_into_the_level(self):
        from production_core import produce
        from miliastra.native.scene_settings import terrain_settings
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'scene.json', {'schema': 1, 'version': '7.2', 'mode': 'beyond', 'objects': [
                {'key': 'rock', 'name': '石', 'shape': 'cube', 'position_m': [0, 5.5, -20]}],
                'environment': {'terrain': [{'from_m': [-5, -25], 'to_m': [5, -15], 'top_m': 5, 'material': 'stone_wall'}]}})
            write_json(root / 'level.json', {'schema': 'miliastra-level-spec/v1', 'id': 'hill', 'templates': []})
            write_json(root / 'job.json', {'schema': 2, 'level': {'spec': 'level.json'}, 'scene': {'spec': 'scene.json'}})
            produce(root / 'job.json', root / 'out')
            self.assertEqual(read_json(root / 'out/scene/level-placement.json')['environment'], {'terrain_cells': 4})
            _, level = container((root / 'out/level.gil').read_bytes())
            cells = terrain_settings(vals(fields(unique(level, 7)), 1)[0])['cells']
            raised = [c for c in cells if c['layers'] == 3]
            self.assertEqual(len(raised), 4)
            self.assertTrue(all(c['top_m'] == 5 and c['material'] == 4 for c in raised))


class UnpackTests(unittest.TestCase):
    def test_element_gia_and_level_read_back_into_an_editable_model(self):
        from production_core import produce
        from scene_authoring import model, unpack
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'bench.json', BENCH)
            model(root / 'bench.json', root / 'built')
            unpack(root / 'built/model.gia', root / 'back')
            spec = read_json(root / 'back/model.json')
            seat, leg, lamp = spec['elements'][0]['parts']
            self.assertEqual((seat['shape'], seat['color']), ('cube', '#AD7146'))
            self.assertEqual((leg['opacity'], leg['solid']), (80.0, False))
            self.assertEqual((lamp['template_id'], 'color' in lamp), (20002125, False))
            self.assertTrue((root / 'back/rebuilt/model.gia').exists())
            self.assertTrue((root / 'back/rebuilt/preview.html').exists())
            # From a level: the element library is read back the same way.
            write_json(root / 'models.json', {'schema': 1, 'elements': [
                {'key': 'bench', 'name': '长凳', 'parts': BENCH['parts']}]})
            write_json(root / 'scene.json', {'schema': 1, 'version': '7.2', 'mode': 'beyond', 'models': 'models.json',
                                             'objects': [{'key': 'b', 'name': '长凳', 'model': 'bench',
                                                          'position_m': [0, 0, 0]}]})
            write_json(root / 'level.json', {'schema': 'miliastra-level-spec/v1', 'id': 'bench', 'templates': []})
            write_json(root / 'job.json', {'schema': 2, 'level': {'spec': 'level.json'}, 'scene': {'spec': 'scene.json'}})
            produce(root / 'job.json', root / 'level')
            unpack(root / 'level/level.gil', root / 'from-level')
            again = read_json(root / 'from-level/model.json')['elements']
            self.assertEqual([e['name'] for e in again], ['长凳'])
            self.assertEqual([p['name'] for p in again[0]['parts']], ['座板', '左腿', '灯'])


class InterfacePreviewTests(unittest.TestCase):
    def test_element_groups_get_a_software_preview(self):
        from PIL import Image
        from miliastra.native.ui_gia import run_image_group

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'group.json', {'canvas': {'width': 400, 'height': 200}, 'elements': [
                {'type': 'rectangle', 'center': {'x': 100, 'y': 0}, 'size': {'width': 80, 'height': 40},
                 'color': '#D03020'},
                {'type': 'rounded_rect', 'center': {'x': -100, 'y': 0}, 'size': {'width': 120, 'height': 60},
                 'radius': 12, 'color': '#2050C0'}]})
            run_image_group(root / 'group.json', root / 'out')
            with Image.open(root / 'out/preview.png') as preview:
                self.assertEqual(preview.size, (400, 200))
                # Centre origin, Y up: x = +100 is right of the middle.
                self.assertEqual(preview.convert('RGB').getpixel((300, 100)), (208, 48, 32))
                self.assertEqual(preview.convert('RGB').getpixel((100, 100)), (32, 80, 192))


class OfficialLookTests(unittest.TestCase):
    def test_measured_looks_cover_the_catalogue(self):
        from model_looks import BANDS, looks
        measured = looks()
        self.assertGreater(len(measured), 2000)
        tree = measured[20001200]  # a cherry tree: a thin trunk under a wider pink crown
        self.assertEqual(len(tree), BANDS)
        self.assertLess(tree[0][0], max(w for w, _ in tree))
        red, green, blue = (int(tree[-2][1][i:i + 2], 16) for i in (0, 2, 4))
        self.assertGreater(red, green)
        self.assertGreater(blue, green)

    def test_official_models_draw_their_look_or_only_their_size(self):
        from model_preview import UNKNOWN, triangles
        from model_web import _official_note
        from scene_authoring import _listed_sizes
        sizes = _listed_sizes()
        part = lambda ident: {'template_id': ident, 'position_m': [0, 0, 0], 'rotation_deg': [0, 0, 0],
                              'scale': [1, 1, 1]}
        looked = {rgb for _, rgb in triangles([part(20001200)], sizes)}
        self.assertGreater(len(looked), 3)
        self.assertNotIn(UNKNOWN, looked)
        self.assertNotIn('look', sizes[20001472])  # no thumbnail upstream
        plain = triangles([part(20001472)], sizes)
        self.assertEqual({rgb for _, rgb in plain}, {UNKNOWN})
        ys = [p[1] for tri, _ in plain for p in tri]
        self.assertAlmostEqual(max(ys) - min(ys), sizes[20001472]['hi'][1] - sizes[20001472]['lo'][1])
        note = _official_note([part(20001200), part(20001472)], sizes)
        self.assertEqual(len(note), 2)
        self.assertIn('1 个', note[1])


class OneRunLevelTests(unittest.TestCase):
    def test_level_scene_and_models_make_one_gil(self):
        from production_core import produce

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_json(root / 'models.json', {'schema': 1, 'elements': [
                {'key': 'bench', 'name': '长凳', 'parts': BENCH['parts']}]})
            write_json(root / 'scene.json', {'schema': 1, 'version': '7.2', 'mode': 'beyond', 'models': 'models.json',
                                             'objects': [
                {'key': 'ground', 'name': '地面', 'shape': 'cube', 'position_m': [0, -0.25, 0],
                 'scale': [10, 0.5, 10], 'color': '#6E9B5B'},
                {'key': 'bench-1', 'name': '长凳', 'model': 'bench', 'position_m': [1, 0, 1]},
                {'key': 'bench-2', 'name': '长凳', 'model': 'bench', 'position_m': [-1, 0, 1],
                 'rotation_deg': [0, 180, 0]}]})
            write_json(root / 'level.json', {'schema': 'miliastra-level-spec/v1', 'id': 'bench-yard', 'templates': []})
            write_json(root / 'job.json', {'schema': 2, 'level': {'spec': 'level.json'},
                                           'scene': {'spec': 'scene.json'}})
            produce(root / 'job.json', root / 'out')
            placement = read_json(root / 'out/scene/level-placement.json')
            self.assertEqual(len(placement['objects']), 3)
            self.assertEqual(list(placement['elements']), ['bench'])
            _, level = container((root / 'out/level.gil').read_bytes())
            placed = [o for raw in vals(fields(unique(level, 5)), 1) if (o := ordinary_object(raw))]
            self.assertIn('地面', [o['name'] for o in placed])
            self.assertTrue((root / 'out/scene/model.gia').exists())

    def test_elements_keep_their_size_in_metres(self):
        # The editor multiplies every decoration by its host's scale.
        from miliastra.native.scene import read_templates
        element, = model_gia.normalize({'schema': 1, 'elements': [{'key': 'bench', 'name': '长凳', 'parts': BENCH['parts']}]})
        level, ids = model_gia.add_elements_to_gil(initial_level('size'), [element])
        self.assertEqual(read_templates(container(level)[1])[ids['bench']]['transform']['scale'], [1, 1, 1])
        part, = model_gia.apply_host_scale([{'position_m': [1, 2, 3], 'rotation_deg': [0, 90, 0], 'scale': [1, 1, 4]}],
                                           [0.5, 1, 1])
        self.assertEqual(part['position_m'], [0.5, 2, 3])
        self.assertEqual([round(v, 6) for v in part['scale']], [1, 1, 2])  # its long side runs along world X

    def test_a_spawn_inside_a_showpiece_is_noticed_not_changed(self):
        from production_core import produce

        def level(objects, spawn=None):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                write_json(root / 'scene.json', {'schema': 1, 'version': '7.2', 'mode': 'beyond', 'objects': objects,
                                                 **({'spawn': spawn} if spawn else {})})
                write_json(root / 'level.json', {'schema': 'miliastra-level-spec/v1', 'id': 'spawn', 'templates': []})
                write_json(root / 'job.json', {'schema': 2, 'level': {'spec': 'level.json'},
                                               'scene': {'spec': 'scene.json'}})
                report = produce(root / 'job.json', root / 'out')
                _, gil = container((root / 'out/level.gil').read_bytes())
                point, = [p for p in inspect_settings(gil)['points'] if p['spawn']]
                notes = report['checks']['native_static_scene'].get('spawn_notices', []) if 'checks' in report \
                    else report['evidence']['native_static_scene'].get('spawn_notices', [])
                return [round(v, 2) for v in point['position_m']], notes

        cube = lambda key, at, scale: {'key': key, 'name': key, 'shape': 'cube', 'position_m': at, 'scale': scale}
        ground = cube('地面', [0, -0.25, 0], [30, 0.5, 30])
        statue = cube('雕像', [0, 3, 0], [2, 6, 2])
        self.assertEqual(level([ground]), ([0, 0, 0], []))
        position, (note,) = level([ground, cube('底座', [0, 0.15, 0], [4, 0.3, 4]), statue])
        self.assertEqual(position, [0, 0, 0])                       # the level stays as described
        self.assertIn('雕像', note['inside'])
        self.assertGreater(note['suggestion']['position_m'][2], 4)  # in front of it, looking back at it
        self.assertAlmostEqual(note['suggestion']['rotation_deg'][1], 180)
        _, (note,) = level([cube('台面', [0, 0.5, 0], [20, 1, 20])])
        self.assertEqual(note['suggestion'], {'position_m': [0, 1.05, 0]})  # only a floor is in the way
        self.assertEqual(level([ground, statue], {'position_m': [0, 0.1, -8]}), ([0, 0.1, -8], []))
        position, notes = level([ground, statue], {'position_m': [0.5, 0.1, 0.5]})
        self.assertEqual((position, len(notes)), ([0.5, 0.1, 0.5], 1))


if __name__ == '__main__':
    unittest.main()

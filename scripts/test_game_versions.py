"""Version tests that start from a real delivery and a separate edited export."""
from pathlib import Path
import shutil
import tempfile
import unittest
from zipfile import ZipFile

from authoring_io import PLUGIN, read_json, sha, write_json
from game_history import archive_sources, resume
from game_merge import Conflict
from game_update import update, UpdateRefused
from level_inventory import container, vals
from miliastra.native.core import apply
from miliastra.native.scene import spatial_objects
from miliastra.native.scene_edits import read_path_movers
from miliastra.native.scene_settings import set_scene_camera, inspect_settings
from production_core import produce


class GameVersions(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.spec = self.root / 'game.json'
        self.first = self.root / '原版'
        self.live = self.root / '手工导出.gil'
        self.next = self.root / '新版本'
        self.script = self.root / 'screen.lua'

    def start(self):
        self.game = {
            'name': '微光', 'schema': 'miliastra-game/v1',
            'intent': {'request': '点亮航标', 'keep': ['独立的奖励']},
            'players': {'variables': [{'name': '奖励', 'type': 'integer', 'default': 50}]},
            'scene': {'objects': [{'key': 'dock', 'name': '浮台', 'shape': 'cube',
                                   'position_m': [0, 0, 2], 'scale': [2, 1, 2], 'color': '#448877'}]},
            'ui': {'script': 'screen.lua', 'templates': [{'name': 'Title', 'kind': 'text', 'size': [300, 44]}]},
        }
        write_json(self.spec, self.game)
        self.script.write_text('function OnStart() print("Award") end', encoding='utf-8')
        produce(self.spec, self.first)
        self.original = (self.first / 'level/level.gil').read_bytes()
        ids = read_json(self.first / 'level/bindings.json')['bindings']
        self.obj = ids['entity:dock']['id']
        data, _ = apply(self.original, {
            'schema': 2, 'allowed_top_level_fields': [4, 5], 'base_sha256': sha(self.original),
            'operations': [
                {'op': 'set_custom_variable_default', 'section': 4, 'entity_id': ids['template:player']['id'],
                 'name': '奖励', 'value': 72},
                {'op': 'set_object_transform', 'section': 5, 'entity_id': self.obj,
                 'rotation_deg': [0, 41, 0], 'position_m': [0, 0, 6]}]}, self.root)
        self.edit = data.replace(b'Award', b'Prize')
        self.assertNotEqual(data, self.edit)
        self.live.write_bytes(self.edit)

    def test_conflicts_are_scoped_and_bound_to_the_actual_values(self):
        from game_read import contents
        self.start()
        self.game['players']['variables'][0]['default'] = 80
        write_json(self.spec, self.game)
        self.script.write_text('function OnStart() print("Three") end', encoding='utf-8')
        with self.assertRaises(Conflict) as error:
            update(self.spec, self.first, self.next, base=self.live)
        reward, screen = error.exception.diagnostics[0]['conflicts']
        self.assertEqual([reward['before'], reward['current'], reward['requested']], [50, 72, 80])
        self.assertEqual(screen['field'], 'screen/screen.lua')
        self.assertFalse(self.next.exists())

        # Only the explicitly confirmed reward is changed. Choosing 80 cannot silently authorize 81.
        self.script.write_text('function OnStart() print("Award") end', encoding='utf-8')
        self.game['players']['variables'][0]['default'] = 81
        write_json(self.spec, self.game)
        with self.assertRaises(Conflict):
            update(self.spec, self.first, self.next, base=self.live, decisions=[reward['decision']])
        self.game['players']['variables'][0]['default'] = 80
        write_json(self.spec, self.game)
        report = update(self.spec, self.first, self.next, base=self.live, decisions=[reward['decision']])
        self.assertEqual(report['decisions'], [reward])
        actual = (self.next / 'level/level.gil').read_bytes()
        self.assertIn(b'Prize', actual)
        self.assertEqual(next(v for v in contents(actual)['variables'] if v['name'] == '奖励')['default'], 80)
        self.assertEqual(self.live.read_bytes(), self.edit)
        self.assertEqual((self.next / 'history/working.gil').read_bytes(), self.edit)
        self.assertEqual((self.next / 'history/level.gil').read_bytes(), self.original)

    def test_move_one_axis_and_protect_the_other_axis_and_a_later_edit_after_relocation(self):
        self.start()
        self.game['scene']['objects'][0]['position_m'][0] = 7
        write_json(self.spec, self.game)
        report = update(self.spec, self.first, self.next, base=self.live)
        self.assertEqual(report['preserved']['player/奖励']['current'], 72)
        actual = (self.next / 'level/level.gil').read_bytes()
        transform = spatial_objects(*container(actual))['entity', self.obj]['transform']
        self.assertEqual(transform['position_m'], [7, 0, 6])
        self.assertEqual(transform['rotation_deg'], [0, 41, 0])
        moved = self.root / '搬家'
        shutil.copytree(self.next, moved)
        state = resume(moved, include_sources=True)
        self.assertEqual(state['version']['parent'], resume(self.first)['version']['revision'])
        self.assertEqual(state['current']['game']['intent']['keep'], ['独立的奖励'])
        self.assertFalse(state['unbuilt_changes'])
        self.assertTrue(state['previous_available'])
        self.assertEqual(state['previous']['game']['scene']['objects'][0]['position_m'][0], 0)
        draft = read_json(moved / 'source/game.json')
        draft['players']['variables'][0]['default'] = 80
        write_json(moved / 'source/game.json', draft)
        self.assertEqual(resume(moved)['unbuilt_changes'], ['game.json'])
        with self.assertRaisesRegex(Conflict, '奖励.*50.*72.*80'):
            update(moved / 'source/game.json', moved, self.root / '冲突')
        self.assertFalse((self.root / '冲突').exists())
        (moved / 'history/level.gil').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, '恢复文件'):
            resume(moved)

    def test_manifest_drift_and_untrusted_duplicate_archives_never_overwrite_the_base(self):
        self.start()
        (self.first / 'level/level.gil').write_bytes(self.edit)
        with self.assertRaisesRegex(ValueError, '交付记录'):
            update(self.spec, self.first, self.next)
        self.assertFalse(self.next.exists())
        self.assertEqual(self.live.read_bytes(), self.edit)
        path = self.root / 'bad.zip'
        with ZipFile(path, 'w') as archive:
            archive.writestr('game.json', '{}')
            archive.writestr('Game.json', '{}')
        with self.assertRaisesRegex(ValueError, '路径'):
            archive_sources(path.read_bytes(), self.root / 'bad')

    def test_add_a_second_pressure_plate_with_no_files_from_the_prior_session(self):
        from game_draft import create
        from miliastra.native.gameplay import set_native_player_group

        sample = PLUGIN / 'samples/creator-demos/ferry'
        produce(sample / 'game.json', self.first)
        raw = (self.first / 'level/level.gil').read_bytes()
        recovered = resume(self.first, include_sources=True)['current']
        self.assertIsInstance(recovered['game']['scene']['models'], dict)
        game = read_json(sample / 'together.json')
        earlier = read_json(self.first / 'level/bindings.json')['bindings']
        # Same float32 point with a different decimal spelling, as in a recovered older draft.
        game['scene']['models']['elements'][0]['parts'][-1]['position_m'][1] = 7.819999999999999
        create(game, self.next, input=self.first / 'level/manifest.json')
        report = read_json(self.next / 'level/trials.json')
        self.assertEqual(report['status'], 'passed')
        page = resume(self.next)['playtest']
        self.assertEqual((page['scope'], page['players']), ('local_walk', [2]))
        rows = {row['name']: row for row in report['cases']}
        actual = rows['同一时刻反向到达']['steps']
        self.assertEqual(actual[0]['at'], actual[1]['at'])
        self.assertEqual([s['state']['result'] for s in actual[-2:]], ['win', 'win'])
        ids = read_json(self.next / 'level/bindings.json')['bindings']
        for original in ('entity:bridge', 'entity:near', 'entity:exit', 'template:beacon'):
            self.assertEqual(earlier[original]['id'], ids[original]['id'])
        self.assertIn('entity:switch2', ids)
        self.assertEqual(resume(self.next, include_sources=True)['previous'], recovered)
        manual, _ = set_native_player_group(raw, {'min_players': 1, 'max_players': 3})
        self.live.write_bytes(manual)
        refused = self.root / '不要覆盖三人版'
        with self.assertRaises(Conflict) as e:
            update(sample / 'together.json', self.first, refused, base=self.live)
        self.assertEqual(e.exception.diagnostics[0]['conflicts'][0]['field'], 'players/count')
        self.assertFalse(refused.exists())
        self.assertEqual(self.live.read_bytes(), manual)

    def test_retime_just_the_bridge_and_keep_the_hand_edited_camera(self):
        game = read_json(PLUGIN / 'samples/creator-demos/ferry/game.json')
        write_json(self.spec, game)
        produce(self.spec, self.first)
        before = (self.first / 'level/level.gil').read_bytes()
        camera = inspect_settings(container(before)[1])['cameras'][0]
        work, _ = set_scene_camera(before, {'op': 'set_scene_camera', 'camera_id': camera['camera_id'],
                                            'distance_m': 8, 'fov_deg': 59})
        self.live.write_bytes(work)
        bridge = next(o for o in game['scene']['objects'] if o['key'] == 'bridge')
        bridge['motion']['path']['waypoints'][0]['seconds'] = 4.4
        write_json(self.spec, game)
        report = update(self.spec, self.first, self.next, base=self.live)
        self.assertEqual(report['native_operations'], ['retime_path_mover'])
        after = (self.next / 'level/level.gil').read_bytes()
        changed = [k for k in {r[0] for r in container(after)[1]}
                   if vals(container(work)[1], k) != vals(container(after)[1], k)]
        self.assertEqual(set(changed), {4, 5})
        ids = read_json(self.next / 'level/bindings.json')['bindings']
        for section, key in ((4, 'template:drawbridge'), (5, 'entity:bridge')):
            path, = read_path_movers(after, ids[key]['id'], section)
            self.assertFalse(path['active'])
            self.assertAlmostEqual(path['waypoints'][0]['seconds'], 4.4, places=5)
        self.assertEqual(inspect_settings(container(after)[1])['cameras'][0]['fov_deg'], 59)
        bridge['motion']['path']['waypoints'][0]['rotation_deg'] = [68, 0, 0]
        write_json(self.spec, game)
        with self.assertRaisesRegex(UpdateRefused, '路径'):
            update(self.spec, self.first, self.root / 'bad', base=self.live)
        self.assertFalse((self.root / 'bad').exists())

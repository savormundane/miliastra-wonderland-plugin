"""Commission-to-artifact tests. These do not pass a scene, an owner or a script to the runner."""
from pathlib import Path
import tempfile
import unittest

from authoring_io import PLUGIN, read_json, sha, write_json
from game_trials import run
from game_update import update, UpdateRefused
from miliastra.native.mounted import Box
from production_core import produce


DEMOS = PLUGIN / 'samples/creator-demos'


class GameTrials(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.version = self.root / '初版'
        self.spec = self.root / 'game.json'

    def create(self, name):
        spec = DEMOS / name / 'game.json'
        self.game = read_json(spec)
        result = produce(spec, self.version)
        report = read_json(self.version / 'level/trials.json')
        self.raw = (self.version / 'level/level.gil').read_bytes()
        self.assertEqual(report['level_sha256'], sha(self.raw))
        self.assertEqual(report['status'], 'passed')
        self.assertFalse(report['host_tested'] or report['editor_tested'])
        self.assertEqual(sum(row['assertions'] for row in report['cases']), result['trials']['assertions'])
        for row in report['cases']:
            self.assertTrue(row['nodes'] and row['mounts'] and row['client_mounts'])
            actual = {(m['graph_id'], m['owner_entity']) for m in row['mounts'] if m['origins']}
            self.assertTrue(all((node['graph'], node['owner']) in actual for node in row['nodes']))
        return {row['name']: row for row in report['cases']}

    def test_player_identity_teleport_late_hud_and_final_results(self):
        cases = self.create('relay')
        case = cases['第二位玩家先完成']
        second = case['players'][1]
        entered = [e for e in case['events'] if e['kind'] == 'enter']
        self.assertEqual([e['box'] for e in entered], ['旗台', '折返区', '出口'])
        self.assertTrue(all((e['player'], e['character']) ==
                            (second['entity'], second['character_handle']) for e in entered))
        self.assertEqual([f['delivered'] for f in cases['消息乱序']['faults']], [1, 2])
        self.assertEqual([step['state']['result'] for step in cases['一起超时']['steps'][-2:]], ['lose', 'lose'])
        bad = run(self.raw, {
            '中途传走': {'steps': [{'to': '出口', 'expect': {'result': 'playing'}}]},
            '凭空加人': {'players': 3, 'steps': [{'expect': {'result': 'playing'}}]},
            '未收到消息': {'steps': [{'wait': 2, 'expect': {'result': 'playing'}}],
                            'faults': [{'signal': 'sync', 'player': 1, 'occurrence': 1, 'action': 'drop'}]},
            '预期写错': {'steps': [{'to': '旗台', 'expect': {'variables': {'flags': True}}}]},
        })
        self.assertEqual([c['status'] for c in bad['cases']], ['failed', 'not_checked', 'not_checked', 'failed'])
        self.assertIn('中途', bad['cases'][0]['message'])
        self.assertEqual(bad['cases'][-1]['difference']['actual'], 1)

    def test_shuttle_through_zone_just_touches_boundary_then_restarts(self):
        cases = self.create('shuttle')
        case = cases['擦边不算进区']
        self.assertEqual([e['kind'] for e in case['events'] if e['kind'] in ('enter', 'exit')], ['enter', 'exit'])
        self.assertEqual(cases['超时']['steps'][-1]['state']['result'], 'lose')
        self.assertEqual(cases['停留和折返']['steps'][-1]['state']['result'], 'win')
        self.assertEqual(len([e for e in cases['补发与重建']['events'] if e['kind'] == 'client_start']), 2)

    def test_orchard_failed_expectation_cannot_replace_a_verified_level(self):
        self.create('orchard')
        # Force the sender to be recompiled. A graph-only update used to drop its
        # native send-to-client target and silently leave the last UI text frozen.
        self.game['behaviors'][1]['on_enter'][0]['if'] = {'var': 'carry', '>': 0}
        write_json(self.spec, self.game)
        candidate = self.root / '换了掉果条件'
        update(self.spec, self.version, candidate)
        passed = read_json(candidate / 'level/trials.json')
        self.assertEqual(passed['status'], 'passed')
        self.assertNotEqual(passed['level_sha256'], sha(self.raw))
        story = self.game['trials']['左右两条路都能送']
        story['steps'][-1]['expect']['result'] = 'lose'
        write_json(self.spec, self.game)
        refused = self.root / '失败候选'
        with self.assertRaisesRegex(ValueError, '左右两条路都能送'):
            update(self.spec, self.version, refused)
        self.assertFalse(refused.exists())
        del self.game['trials']['左右两条路都能送']
        write_json(self.spec, self.game)
        with self.assertRaisesRegex(UpdateRefused, '左右两条路都能送'):
            update(self.spec, self.version, refused)
        self.assertFalse(refused.exists())
        self.assertEqual((self.version / 'level/level.gil').read_bytes(), self.raw)

    def test_open_box_never_counts_only_a_corner(self):
        box = Box(1, 1, '边缘', (0, 1, 1), (2, 2, 2))
        self.assertEqual(box.intervals([0, 1, -1], [2, 1, 1]), [])
        self.assertEqual(box.intervals([0, 1, -1], [0, 1, 3]), [(.25, 'enter'), (.75, 'exit')])
        self.assertEqual(box.intervals([0, 1, 1], [0, 1, 1]), [])

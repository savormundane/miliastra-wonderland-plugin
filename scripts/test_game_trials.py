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
        back = cases['中途回来']['steps']
        self.assertEqual(back[2]['state']['text'], {'关卡': '正在找回进度', '计时': ''})
        self.assertEqual(back[3]['state']['text'], back[4]['state']['text'])
        self.assertEqual(back[4]['state']['text'], {'关卡': '已过 1 / 2', '计时': '剩余 34 秒'})
        self.assertEqual(back[5]['state']['text'], {'关卡': '已过 0 / 2', '计时': '剩余 34 秒'})
        bad = run(self.raw, {
            '中途传走': {'steps': [{'to': '出口', 'expect': {'result': 'playing'}}]},
            '凭空加人': {'players': 3, 'steps': [{'expect': {'result': 'playing'}}]},
            '未收到消息': {'steps': [{'wait': 2, 'expect': {'result': 'playing'}}],
                            'faults': [{'signal': 'sync', 'player': 1, 'occurrence': 4, 'action': 'drop'}]},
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
        cases = self.create('orchard')
        self.assertEqual(cases['亲自送两趟']['steps'][-1]['state']['result'], 'win')
        for expected in ({}, {'movement': {'reached': True}}):
            report = run(self.raw, {'撞筐': {'steps': [
                {'walk': '红果田'}, {'walk': [3, 1]}, {'walk': [3, 9]},
                {'walk': [2.46, 10.94], 'expect': expected}]}})
            self.assertEqual(report['status'], 'failed')
            case = report['cases'][0]
            self.assertIn('果筐', case['message'])
            failure = case['difference']['movement']
            self.assertEqual(failure['reason'], 'obstacle')
            self.assertEqual(failure['blocked_by'][0]['name'], '果筐1')
            self.assertLess(failure['blocked_at_m'][1], 10.94)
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

    def test_a_moving_bridge_is_not_evidence_of_a_walkable_bridge(self):
        cases = self.create('ferry')
        normal = cases['等落稳再走']
        self.assertIn('落桥', normal['steps'][-1]['state']['movement']['surfaces'])
        trial = {'steps': [
            {'to': '踏灯'},
            {'wait': 1.2, 'expect': {'objects': {'落桥': {'rotation_deg': [45, 0, 0]}}}},
            {'wait': 1.199, 'expect': {'level': {'bridge_phase': 1}}},
            {'wait': .001, 'expect': {'level': {'bridge_phase': 2}}},
            {'walk': '归岸印', 'expect': {'movement': {'reached': True}, 'result': 'win'}},
        ]}
        self.assertEqual(run(self.raw, {'时刻': trial})['status'], 'passed')
        # A poster blocks the bank. A direct jump to the exit would conceal that.
        self.game['scene']['objects'].append({'key': 'poster', 'name': '广告牌', 'shape': 'cube',
                                               'position_m': [0, 2, 14.7], 'scale': [3, 4, .65], 'color': '#66FF11'})
        self.game['trials']['等落稳再走']['steps'][-1] = {'to': '归岸印', 'expect': {'result': 'win'}}
        write_json(self.spec, self.game)
        with self.assertRaisesRegex(UpdateRefused, '等落稳再走.*实际步行'):
            update(self.spec, self.version, self.root / '绕过检查')
        self.assertFalse((self.root / '绕过检查').exists())
        self.game['scene']['objects'].pop()
        self.game.pop('trials')
        parts = self.game['scene']['models']['elements'][0]['parts']
        for part in parts:
            part['position_m'][1] *= .75
            part['scale'][1] *= .75
        write_json(self.spec, self.game)
        broken = self.root / '少两米'
        produce(self.spec, broken)
        report = run((broken / 'level/level.gil').read_bytes(), {'时刻': trial})
        self.assertEqual(report['status'], 'failed')
        final = report['cases'][0]['steps'][-1]['state']
        self.assertEqual(final['text']['航标'], '桥已落稳，走到对岸的双灯下')
        self.assertEqual(final['movement']['reason'], 'gap')
        self.assertEqual(final['result'], 'playing')

    def test_last_kite_both_arrival_orders_and_failed_sale(self):
        cases = self.create('kite')
        for step in cases['开张前柜台']['steps']:
            self.assertEqual(step['state']['text']['松果'], '剩余 5 枚松果  ·  库存 1')
        for name in ('同刻先到一号', '同刻先到二号'):
            first, second = cases[name]['steps'][:2]
            self.assertEqual(first['at'], second['at'])
            self.assertEqual(first['state']['variables']['pine'], 2)
            self.assertEqual(second['state']['variables']['pine'], 5)
            self.assertFalse(first['state']['objects']['在售风筝']['visible'])
            won, missed = cases[name]['steps'][-2:]
            self.assertEqual((won['state']['result'], missed['state']['result']), ('win', 'lose'))
            self.assertEqual(won['state']['text']['摊主'], '风筝飞起来了！')
            self.assertFalse(won['state']['objects']['风筝']['moving'])
        before, landed = cases['同刻先到二号']['steps'][-3:-1]
        self.assertTrue(before['state']['objects']['风筝']['moving'])
        self.assertAlmostEqual(before['at'], 2.0499)
        self.assertAlmostEqual(landed['at'], 2.05)
        # Re-introduce overselling after a successful delivery.
        self.game['behaviors'][0]['on_enter'][0]['if'] = {'var': 'stock', '>=': 0}
        write_json(self.spec, self.game)
        with self.assertRaisesRegex(ValueError, 'stock'):
            update(self.spec, self.version, self.root / '超卖')
        self.assertFalse((self.root / '超卖').exists())

    def test_multi_leg_durations_respect_decimal_stop_times(self):
        import struct
        from miliastra.native.space import decimal_duration

        for durations, expected in [([.1, .6, .2], .9), ([.75, .5, .8], 2.05), ([4.4], 4.4)]:
            waypoints = [{'seconds': struct.unpack('<f', struct.pack('<f', v))[0]} for v in durations]
            self.assertEqual(decimal_duration(waypoints), expected)

    def test_the_walk_page_matches_the_gil_and_refuses_invalid_feedback(self):
        from game_history import resume
        from miliastra.client.feedback import review
        from miliastra.native.mounted import CoverageGap
        from miliastra.play import document, package, verify

        cases = self.create('ferry')
        level = self.version / 'level'
        play = resume(self.version)['playtest']
        self.assertEqual((play['scope'], play['players']), ('local_walk', [1]))
        self.assertEqual(play['sha256'], sha((level / 'play.html').read_bytes()))
        report = read_json(level / 'manifest.json')
        self.assertEqual(report['playtest']['verified_cases'], len(cases))
        title = '</title><script>fake()</script>'
        scene = package(self.raw, read_json(level / 'trials.json'), title, report['version'])
        self.assertNotIn(title, document(scene))
        datum = scene['tests'][0]['steps'][0]['state']
        initial = datum['result']
        datum['result'] = 'other'
        with self.assertRaisesRegex(CoverageGap, '逐步对照'):
            verify(scene)
        datum['result'] = initial
        scene['spawn'] = [0, 100, 0]
        with self.assertRaisesRegex(CoverageGap, '步行起点'):
            verify(scene)
        info = {'schema': 'miliastra-feedback/v1', **scene['id'], 'note': '等的时候想看倒计时'}
        note = self.root / 'note.json'

        def play_back(name):
            write_json(note, info)
            return review(self.version, note, self.root / name)

        self.assertEqual(play_back('comment')['replay'], 'not_recorded')
        seen = {'position_m': [0, .175, 2.9], 'result': 'playing', 'text': {'航标': '桥正在落下，请稍等'}}
        info['trace'] = dict(mode='walk', players=1, ticks=26, actions=[[26, 0, 1000]], observed=[seen])
        report = play_back('first')
        self.assertEqual(report['replay'], 'matched_walk')
        self.assertEqual([e['box'] for e in report['route']], ['踏灯'])
        seen['result'] = 'win'
        mismatch = play_back('lie')
        self.assertEqual(mismatch['replay'], 'different_walk')
        self.assertEqual(mismatch['observed'][0]['result'], 'playing')
        self.assertEqual(mismatch['differences'], [{'player': 1, 'field': 'result'}])
        for i, tamper in enumerate([{'ticks': 25}, {'ticks': 2401}, {'players': 2}, {'players': True},
                                    {'actions': [[26, 800, 800]]}, {'actions': [[26, 1, False]]},
                                    {'observed': [dict(seen, position_m=[0, 0, '1'])]}, {'source': 'extra'}]):
            trace = info['trace']
            info['trace'] = {**trace, **tamper}
            dest = f'fault-{i}'
            with self.assertRaises(ValueError):
                play_back(dest)
            self.assertFalse((self.root / dest).exists())
            info['trace'] = trace
        (level / 'play.html').write_text('edited')
        self.assertNotIn('playtest', resume(self.version))

    def test_open_box_never_counts_only_a_corner(self):
        box = Box(1, 1, '边缘', (0, 1, 1), (2, 2, 2))
        self.assertEqual(box.intervals([0, 1, -1], [2, 1, 1]), [])
        self.assertEqual(box.intervals([0, 1, -1], [0, 1, 3]), [(.25, 'enter'), (.75, 'exit')])
        self.assertEqual(box.intervals([0, 1, 1], [0, 1, 1]), [])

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
        # A stale description cannot quietly remove the moved dock, even in a later revision.
        self.game['scene']['objects'].clear()
        write_json(self.spec, self.game)
        with self.assertRaisesRegex(UpdateRefused, 'dock.*删除'):
            update(self.spec, self.next, self.root / '误删')
        self.assertFalse((self.root / '误删').exists())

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

    def test_readback_keeps_record_ids_and_graphs_when_only_the_description_is_sent(self):
        from game_read import read

        read(PLUGIN / 'scripts/test-levels/notify-server.gil', self.first)
        game = resume(self.first, include_sources=True)['current']['game']
        graph = next(row['source'] for row in game['existing']['graphs'] if 'source' in row)
        game['players'] = {'variables': [{'name': '声望', 'type': 'integer', 'default': 9}]}
        game['goals'] = {'win': {'variable': '声望', '>=': 9}}
        write_json(self.spec, game)
        result = update(self.spec, self.first, self.next)
        self.assertTrue((self.next / 'source' / graph).is_file())
        known = self.first / 'level/records.json'
        self.assertEqual((self.next / 'history/records.json').read_bytes(), known.read_bytes())
        self.assertEqual(read_json(self.next / 'level/trial.json')['requested_goals'], game['goals'])
        self.assertEqual(read_json(self.next / 'level/manifest.json')['trial'], result['trial'])
        self.assertTrue(resume(self.next)['previous_available'])
        write_json(known, {})
        with self.assertRaisesRegex(ValueError, 'records.json'):
            update(self.spec, self.first, self.root / '冲突')
        self.assertFalse((self.root / '冲突').exists())

    def test_hud_art_travels_with_a_file_project_and_stays_out_of_inline_drafts(self):
        from game_build import expand
        from game_draft import validate

        game = {'name': '提示牌', 'schema': 'miliastra-game/v1',
                'goals': {'win': {'text': '靠岸'}}, 'cameras': [{'key': '俯视', 'mode': 'top_down', 'distance_m': 18}]}
        validate(game)
        art = self.root / '横幅.json'
        write_json(art, {'canvas': [200, 60], 'elements': [{'type': 'capsule', 'size': [200, 60], 'color': '#204060'}]})
        game['ui'] = {'hud': [{'name': '牌子', 'picture': str(art), 'anchor': 'top'}]}
        with self.assertRaisesRegex(ValueError, '外部文件'):
            validate(game)
        write_json(self.spec, game)
        expand(self.spec, self.first)
        art.unlink()
        expand(self.first / 'game.json', self.next, self.first)
        self.assertEqual(read_json(self.next / 'native.json'), read_json(self.first / 'native.json'))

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
        together = rows['两人从各自的灯直走']['steps']
        self.assertEqual([step['state']['result'] for step in together[-2:]], ['win', 'win'])
        from miliastra.native.world import read_world
        bridge = earlier['entity:bridge']['id']
        before = read_world(raw)[bridge]['parts']
        after = read_world((self.next / 'level/level.gil').read_bytes())[bridge]['parts']
        self.assertEqual([p['id'] for p in before], [p['id'] for p in after])
        self.assertAlmostEqual(after[0]['scale'][0], 4.85, places=5)
        self.assertGreater(after[0]['scale'][0], before[0]['scale'][0])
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

    def test_two_held_directions_show_both_rails_then_clear_after_a_local_edit(self):
        """Replay the two independent controls from a failed browser crossing."""
        from miliastra.native.scene_edits import set_decoration
        from miliastra.native.world import read_world
        from miliastra.play.feedback import replay

        sample = PLUGIN / 'samples/creator-demos/ferry'
        single = read_json(sample / 'game.json')
        game = read_json(sample / 'together.json')
        game['scene']['models']['elements'][0] = single['scene']['models']['elements'][0]
        before = {o['key']: o for o in single['scene']['objects']}
        for o in game['scene']['objects']:
            if o['key'] in ('leftHinge', 'rightHinge', 'farLP', 'farLL', 'farRP', 'farRL'):
                o['position_m'] = before[o['key']]['position_m']
        del game['trials']['两人从各自的灯直走']
        write_json(self.spec, game)
        produce(self.spec, self.first)
        raw = (self.first / 'level/level.gil').read_bytes()
        trace = {'mode': 'walk', 'players': 2, 'ticks': 288,
                 'actions': [[6, -1000, 0, 1000, 0], [22, 0, 1000, 0, 1000],
                             [91, 0, 0, 0, 0], [169, 0, 1000, 0, 1000]],
                 'observed': [{'result': 'playing', 'text': {'航标': '桥已落稳，走到对岸的双灯下'},
                               'position_m': [x, .18, 4.9666667]} for x in (-1.2, 1.2)]}
        result = replay(raw, trace, [2], self.root)
        self.assertEqual(result['replay'], 'matched_walk')
        hits = result['interruptions']
        self.assertEqual([(e['player'], e['attempts']) for e in hits], [(1, 155), (2, 155)])
        self.assertEqual([e['blocked_by'][0]['part'] for e in hits], ['左栏', '右栏'])
        left = hits[0]['blocked_by'][0]
        rail = {'op': 'set_decoration', 'section': 5, 'entity_id': left['entity_id'],
                'decoration_id': left['part_id']}
        # A hand-moved left railing conflicts. A repainted one can keep the new paint.
        moved, _ = set_decoration(raw, {**rail, 'position_m': [-1.9, 4, -.76]})
        self.live.write_bytes(moved)
        with self.assertRaises(Conflict):
            update(sample / 'together.json', self.first, self.next, base=self.live)
        self.assertFalse(self.next.exists())
        self.assertEqual(moved, self.live.read_bytes())
        tinted, _ = set_decoration(raw, {**rail, 'color_rgb': '#003399'})
        self.live.write_bytes(tinted)
        update(sample / 'together.json', self.first, self.next, base=self.live)
        fixed = (self.next / 'level/level.gil').read_bytes()
        parts = read_world(fixed)[left['entity_id']]['parts']
        self.assertEqual([p['color'] for p in parts if p['id'] == left['part_id']], ['#003399'])
        from miliastra.client.feedback import review
        version = read_json(self.first / 'level/manifest.json')['version']
        mark = {'schema': 'miliastra-feedback/v1', 'note': '两边都过不去',
                **{key: version[key] for key in ('work_id', 'revision', 'level_sha256')}}
        file = self.root / '反馈.json'
        dest = self.root / '两个版本'
        for mistake in ({'work_id': 'x'}, {'level_sha256': 'y'}, {'revision': 'z'}, {}):
            write_json(file, {**mark, **({'trace': trace} if mistake else {}), **mistake})
            with self.assertRaises(ValueError):
                review(self.next, file, dest, compare=True)
            self.assertFalse(dest.exists())
        fake = [{**p, 'result': 'win'} for p in trace['observed']]
        write_json(file, dict(mark, trace=dict(trace, observed=fake)))
        with self.assertRaisesRegex(ValueError, '未能在上一版复现'):
            review(self.next, file, dest, compare=True)
        self.assertFalse(dest.exists())
        write_json(file, dict(mark, trace=trace))
        current = review(self.next, file, dest, compare=True)
        self.assertEqual(current['replay'], 'compared_walk')
        self.assertEqual(current['original']['interruptions'], hits)
        self.assertFalse(current['intent_checked'])
        for row in (current, current['original']):
            used = read_json(dest / row['replay_file'])
            self.assertEqual(used['ticks'], sum(t[0] for t in used['actions']))
        self.assertEqual(current['interruptions'], [])
        self.assertEqual([p['result'] for p in current['observed']], ['win', 'win'])
        self.assertEqual(current['ticks'], 188)
        self.assertEqual(self.live.read_bytes(), tinted)
        self.assertEqual((self.first / 'level/level.gil').read_bytes(), raw)

    def test_add_a_personal_message_to_the_shared_bridge_without_moving_an_old_port(self):
        from level_authoring import set_section
        from level_inventory import fields, unique
        from miliastra.native.core import get, model, put, replace_message
        from miliastra.native.signal_update import extensions, prepare, verify

        produce(PLUGIN / 'samples/creator-demos/ferry/together.json', self.first)
        game = resume(self.first, include_sources=True)['current']['game']
        raw = (self.first / 'level/level.gil').read_bytes()
        old = model(raw)
        scene = container(raw)[1]
        before = old['signals'][0]
        fields_now = game['signals'][0]['fields']
        fields_now.append({'name': 'done', 'type': 'integer'})
        label = game['ui']['labels'][0]
        message = '漂亮！你到岸了，等等同伴吧'
        # Both have won takes priority over the individual done status.
        won = label['cases'].pop()
        label['cases'][:0] = [won, {'field': 'done', '==': 1, 'text': message}]
        game['intent']['request'] = '想给先上岸的人一句鼓励'
        for name, index in [('同一时刻反向到达', 5), ('等落稳再走', 9)]:
            game['trials'][name]['steps'][index]['expect']['text']['航标'] = message
        write_json(self.spec, game)
        result = update(self.spec, self.first, self.next)
        self.assertGreater(result['signal_receipts']['crossing']['received'], 0)
        level = self.next / 'level'
        trials = read_json(level / 'trials.json')
        route = next(c for c in trials['cases'] if c['name'] == '等落稳再走')['steps']
        self.assertEqual([s['state']['text']['航标'] for s in route[9:11]], [message, '一人已上岸，等同伴过桥'])
        after = (level / 'level.gil').read_bytes()
        new = model(after)
        for field in {k for k, *_ in scene} - {10, 50}:
            self.assertEqual(vals(scene, field), vals(container(after)[1], field))
        current = new['signals'][0]
        self.assertEqual(vals(fields(current), 4)[:-1], vals(fields(before), 4))
        for k in (1, 2, 7, 9):
            self.assertEqual(get(current, k), get(before, k))
        old_graphs = {g['id']: g['raw'] for g in old['graphs']}
        different = {g['name'] for g in new['graphs'] if g['raw'] != old_graphs[g['id']]}
        self.assertEqual(different, {'drawbridge运动结束规则', '关卡规则'})

        # Even with the correct declaration, leaving the old senders behind
        # would pass the generic native audit. Inspect the actual message pins.
        source = self.next / 'source'
        extension = {'crossing': ['done']}
        prior = self.first / 'source'
        screen = {'mapping': 'screen.lua'}
        with self.assertRaisesRegex(UpdateRefused, '未覆盖'):
            prepare(raw, raw, prior, source, extension, {'关卡规则'}, screen, self.root / 'partial')
        stale = prepare(raw, raw, prior, source, extension, different, screen, self.root / 'all')
        with self.assertRaisesRegex(UpdateRefused, '完整'):
            verify(stale, read_json(source / 'job.json'), extension, trials)
        with self.assertRaisesRegex(UpdateRefused, '收到'):
            verify(after, read_json(source / 'job.json'), extension, {'cases': []})
        # A foreign field in a hand-edited declaration must survive an attempted upgrade.
        section = unique(scene, 10)
        registry = replace_message(get(section, 5), 3, before, put(before, 99, b'keep'))
        edited = set_section(raw, 10, put(section, 5, registry))
        self.live.write_bytes(edited)
        with self.assertRaisesRegex(UpdateRefused, '原信号'):
            update(self.spec, self.first, self.root / 'conflict', base=self.live)
        self.assertFalse((self.root / 'conflict').exists())
        self.assertEqual(self.live.read_bytes(), edited)

        # Replay a later tweak after moving the folder. An unrelated file next
        # to a generated declaration must never be carried into the new game.
        moved = self.next.rename(self.root / '换个位置')
        notes = moved / 'level/protocol-graph-resources/personal.txt'
        notes.write_text('keep private')
        label['font_size'] = 34
        write_json(self.spec, game)
        again = self.root / 'smaller'
        update(self.spec, moved, again)
        generated = again / 'level/protocol-graph-resources'
        self.assertEqual(len(list(generated.rglob('*.py'))), 1)
        self.assertFalse((generated / 'personal.txt').exists())
        self.assertEqual(notes.read_text(), 'keep private')
        fields_now.reverse()
        with self.assertRaisesRegex(UpdateRefused, '末尾'):
            extensions(read_json(prior / 'game.json'), game)

    def test_easier_race_keeps_hand_edited_camera_and_protects_timer_conflicts(self):
        from game_adjustments import point
        from miliastra.native.hud import player_countdown, set_player_countdown
        from miliastra.native.scene_edits import read_box_trigger, set_box_trigger
        from miliastra.native.world import read_world

        game = read_json(PLUGIN / 'samples/creator-demos/relay/game.json')
        write_json(self.spec, game)
        produce(self.spec, self.first)
        raw = (self.first / 'level/level.gil').read_bytes()
        names = read_json(self.first / 'level/bindings.json')['bindings']
        player, pad = names['template:player']['id'], names['entity:旗台']['id']
        camera = inspect_settings(container(raw)[1])['cameras'][0]
        live, _ = set_scene_camera(raw, {'op': 'set_scene_camera', 'camera_id': camera['camera_id'],
                                         'fov_deg': 61, 'distance_m': 8.5})
        game['spawn'] = {'position_m': [0, 0, 1]}
        game['players']['timer']['seconds'] = 60
        game['level']['variables'][1]['default'] = 60
        platform = next(o for o in game['scene']['objects'] if o['key'] == '旗台')
        platform.update(scale=[3, .1, 2], color='#FFB532')
        game['behaviors'][0]['trigger']['size_m'][0] = 3
        game['trials']['抄近道']['steps'].insert(0, {'to': [2.2, 1, 1.9]})
        game['trials']['踩宽出来的一侧'] = {'steps': [
            {'expect': {'position_m': [0, 0, 1], 'text': {'计时': '剩余 60 秒'}}},
            {'walk': [1.25, 1.2]}, {'walk': [1.25, 4], 'expect': {'variables': {'flags': 1}}}]}
        for case in game['trials'].values():
            for step in case['steps']:
                check = step.get('expect', {})
                clock = check.get('text', {}).get('计时')
                if clock and clock not in ('剩余 0 秒', '剩余 60 秒'):
                    check['text']['计时'] = f"剩余 {int(clock.split()[1]) + 15} 秒"
                if '剩余秒' in check.get('level', {}):
                    check['level']['剩余秒'] += 15
        game['trials']['一起超时']['steps'][1:2] = [
            {'wait': 32.5, 'expect': {'result': 'playing', 'text': {'计时': '剩余 15 秒'}}},
            {'wait': 14.95, 'expect': {'result': 'playing', 'text': {'计时': '剩余 1 秒'}}},
            {'wait': .05, 'expect': {'result': 'lose', 'text': {'计时': '剩余 0 秒', '关卡': '时间到，差一点！'}}}]
        write_json(self.spec, game)
        timer, _ = set_player_countdown(live, {'op': 'set_player_countdown', 'player_template_id': player,
                                                'name': '限时', 'seconds': 50})
        self.live.write_bytes(timer)
        with self.assertRaises(Conflict) as caught:
            update(self.spec, self.first, self.next, base=self.live)
        conflict, = caught.exception.diagnostics[0]['conflicts']
        self.assertEqual((conflict['before'], conflict['current'], conflict['requested']), (45, 50, 60))
        self.assertFalse(self.next.exists())
        own, _ = set_box_trigger(live, {'op': 'set_box_trigger', 'section': 5,
                                        'entity_id': pad, 'size_m': [1.25, 2, 2]})
        self.live.write_bytes(own)
        with self.assertRaisesRegex(UpdateRefused, '单独改变'):
            update(self.spec, self.first, self.next, base=self.live)
        self.assertFalse(self.next.exists())

        # A wider pad with its old poles passes a point test but obstructs the player.
        self.live.write_bytes(live)
        with self.assertRaisesRegex(ValueError, '路标10'):
            update(self.spec, self.first, self.next, base=self.live)
        self.assertFalse(self.next.exists())
        for obj in game['scene']['objects']:
            if obj['key'] in ('flag10', 'flag30'):
                obj['position_m'][0] = 2.02 if obj['position_m'][0] > 0 else -2.02
        write_json(self.spec, game)
        update(self.spec, self.first, self.next, base=self.live)
        self.assertEqual((self.first / 'level/level.gil').read_bytes(), raw)
        self.assertEqual(self.live.read_bytes(), live)
        after = (self.next / 'level/level.gil').read_bytes()
        scene = container(after)
        self.assertEqual(inspect_settings(scene[1])['cameras'], inspect_settings(container(live)[1])['cameras'])
        self.assertEqual(point(after)['position_m'], [0, 0, 1])
        self.assertEqual(player_countdown(after, player, '限时')[2], 60)
        self.assertEqual(read_box_trigger(after, pad, 1)[1], [3, 2, 2])
        part, = read_world(after, spatial_objects(*scene))[pad]['parts']
        self.assertEqual((part['scale'][0], part['color']), (3, '#FFB532'))
        self.assertEqual(read_json(self.next / 'level/trials.json')['status'], 'passed')
        self.assertTrue((self.next / 'level/play.html').is_file())
        self.assertEqual((self.next / 'history/working.gil').read_bytes(), live)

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

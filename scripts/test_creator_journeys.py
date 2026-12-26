"""End-to-end regressions from creator requests. All inputs live in private test folders."""
import os
from pathlib import Path
import shutil
import tempfile
from textwrap import indent
import unittest
from unittest.mock import patch

from authoring_io import PLUGIN, read_json, sha, write_json
from delivery_verify import verify
from game_read import read
from game_update import main as game_cli, update
from miliastra.native.core import apply
from production_core import produce


class CreatorJourneys(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.description = self.root / 'game.json'
        self.script = self.root / 'score.lua'
        self.first = self.root / '初版'
        self.next = self.root / '改版'

    def scoreboard(self, components=False):
        """给雾桥做一个计分牌，过关给五十分。"""
        ui = {'script': self.script.name, 'templates': [{'name': 'Score', 'kind': 'text', 'size': [300, 40]}]}
        if components:
            ui['components'] = {'instances': {'taps': {'type': 'counter@1', 'overrides': {'step': 2}}}}
        write_json(self.description, {
            'schema': 'miliastra-game/v1', 'name': '雾桥计分牌', 'ui': ui,
            'players': {'variables': [{'name': '通关积分', 'type': 'integer', 'default': 50}]},
        })
        action = 'COMPONENTS.taps.trigger()' if components else '"New scoreboard"'
        self.script.write_text(f'function OnStart() print({action}) end\n', encoding='utf-8')
        produce(self.description, self.first)

    def use_canvas(self):
        from beyond_native import NATIVE_BINARY, extract_native_archive, read_native_lock
        if os.environ.get('MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT'):
            return
        archive = os.environ.get('MILIASTRA_TEST_BEYOND_ARCHIVE')
        backend = PLUGIN / 'vendor/beyond'
        if archive:
            native_root = self.root / 'canvas'
            extract_native_archive(read_native_lock(backend), Path(archive), native_root)
            # Restoring the whole process environment via patch.dict would lose
            # empty Windows Git settings in unrelated tests that run afterwards.
            self.enterContext(patch('os.environ', {**os.environ, 'MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT': str(native_root)}))
        elif not (backend / NATIVE_BINARY).is_file():
            self.skipTest('Provide MILIASTRA_TEST_BEYOND_ARCHIVE or the bundled Canvas payload')

    def test_drafts_are_inline_only_and_have_bounded_size(self):
        from game_draft import MAX_SOURCE_BYTES, validate
        game = read_json(PLUGIN / 'samples/creator-demos/lantern/game.json')
        for fields in ({'scene': '../a.json'}, {'scene': {'models': 'a.py'}}, {'scene': {'builder': 'a.py'}},
                       {'players': {'logic': 'a.py'}}, {'existing': {}}, {'ui': {'script': '../a.lua'}},
                       {'name': '灯' * MAX_SOURCE_BYTES}, {'schema': 'miliastra-game-update/v1'}):
            with self.assertRaises(ValueError):
                validate({**game, **fields}, 'function OnStart() end')
        for source in [None, '   ', '\0', 'x' * (MAX_SOURCE_BYTES + 1)]:
            with self.assertRaises(ValueError):
                validate(game, source)
        validate(read_json(PLUGIN / 'samples/creator-demos/ferry/game.json'))

    def test_join_bonus_and_pickup_reach_the_right_player_screen(self):
        """两人入场各得一枚金币，只有走过去捡到第二枚的人看到终点提示。"""
        from joint_simulator import evaluate
        from test_game_build import COIN, game

        self.use_canvas()
        write_json(self.root / 'models.json', COIN)
        write_json(self.description, game(rules=[
            {'when': 'join', 'do': [{'add': 'score'}, {'notify': 'score_changed'}]}]))
        produce(self.description, self.first)
        path = 'level/level.gil'
        # Number clients in the opposite order to their players.
        clients = [{'id': ident, 'source': path, 'mapping': 'screen.lua', 'player': number}
                   for ident, number in [('A', 2), ('B', 1)]]

        def expect(client, text):
            return {'op': 'expect', 'client': client, 'control': '进度', 'path': 'text', 'equals': text}

        scene = {'schema': 2, 'clients': clients, 'server': {'source': path, 'players': 2},
                 'steps': [expect('A', '金币 1 / 2'), {'op': 'walk', 'player': 2, 'to': [8, 0, 0]},
                           {'op': 'tick', 'dt': 4}, expect('A', '去终点'), expect('B', '金币 1 / 2'),
                           {'op': 'screen', 'client': 'B'}],
                 'assertions': [{'entity': 'player:2', 'path': 'variable', 'variable': 'score', 'equals': 2}]}
        result = evaluate(scene, self.first, capture=True)
        self.assertEqual(result['status'], 'passed', result['diagnostics'])
        self.assertEqual(result['scope'], 'level_model')
        self.assertEqual([frame['player'] for frame in result['keyframes']], [2, 2, 1])
        self.assertEqual(result['screens'][0]['player'], 1)
        self.assertEqual([packet['target'] for packet in result['journal'] if packet['time'] > 0], ['A'])

    def test_first_light_real_taps_do_not_award_a_stale_press(self):
        """两人各抢到一次。上一轮迟到的点击和重复的回信不能再得分。"""
        from miliastra.native.model import NativeModel

        self.use_canvas()
        folder = self.root / '抢光'
        shutil.copytree(PLUGIN / 'samples/creator-demos/first-light', folder)
        produce(folder / 'job.json', self.first)
        report = read_json(self.first / 'simulation.json')
        self.assertEqual(report['provenance']['scope'], 'mounted_model')
        self.assertEqual(report['checks']['assertions']['executed'], 24)
        self.assertEqual(report['rendered_text_checks'], 16)
        self.assertEqual([row['status'] for row in report['faults']], ['passed'] * 3)
        self.assertEqual(len(report['keyframes']), 14)
        self.assertEqual(report['server_variables']['1094713345']['胜场'], 2)
        from miliastra.client.feedback import review
        from miliastra.native.mounted import CoverageGap
        from miliastra.play.panel import check, package
        from miliastra.play.panel_feedback import scenario as feedback_scenario

        manifest = read_json(self.first / 'manifest.json')
        interactive = manifest['evidence']['playtest']
        self.assertTrue(interactive['interactive'])
        self.assertEqual(interactive['session_sha256'], manifest['files']['panel-session.json'])
        self.assertEqual(interactive['players'], 2)
        page = (self.first / 'play.html').read_text(encoding='utf8')
        self.assertIn(interactive['level_sha256'], page)
        self.assertNotIn(str(self.root), page)
        self.assertNotIn('@@DATA@@', page)
        session = read_json(self.first / 'panel-session.json')
        # Real two-seat browser capture; inputs are queued at fixed 50 ms ticks.
        trace = {'ticks': 81, 'actions': [[1, 'tap', 1, 800, 497], [30, 'tap', 1, 800, 495],
                 [30, 'tap', 2, 800, 495], [81, 'tap', 2, 800, 497], [81, 'tap', 1, 800, 497]],
                 'observed': [['第 2 轮', '我抢到了 1 次', '差一点，等下一束光'],
                              ['第 2 轮', '我抢到了 1 次', '这束光是你的！']]}
        for action in ([82, 'tap', 1, 800, 450], [1, 'return', 1], [1, 'invoke', 1], [1, 'tap', 0, 1, 1],
                       [1, 'tap', 2, 1600, 0], [1, 'tap', 2, True, 900]):
            with self.assertRaises(ValueError):
                feedback_scenario(dict(trace, actions=[action]), session)
        feedback = self.root / '留言.json'
        note = {'schema': 'miliastra-panel-feedback/v1', 'level_sha256': manifest['files']['level.gil'],
                'session_sha256': interactive['session_sha256'], 'note': '慢一点也给点鼓励'}
        write_json(feedback, note)
        self.assertEqual(review(self.first, feedback, self.root / '只有留言')['replay'], 'not_recorded')
        write_json(feedback, dict(note, trace=trace))
        replay = review(self.first, feedback, self.root / '当时')
        self.assertEqual(replay['replay'], 'matched_text')
        self.assertEqual(replay['matched'], [True, True])
        for s in replay['screens']:
            image = self.root / '当时' / s['file']
            self.assertEqual(s['image'], sha(image.read_bytes()))
        write_json(feedback, dict(note, trace=trace, session_sha256='0'*64))
        with self.assertRaisesRegex(ValueError, '版本不符'):
            review(self.first, feedback, self.root / '另一版')
        scenario = read_json(folder / 'check.json')
        clients = [c['id'] for c in scenario['clients']]
        raw = (self.first / 'level.gil').read_bytes()
        self.assertTrue(verify(self.first)['passed'])
        with self.assertRaisesRegex(CoverageGap, '连接'):
            package(raw, dict(scenario, server=dict(scenario['server'], instances=[])), report, sha(raw))
        data = package(raw, scenario, report, sha(raw))
        data['test']['journal'] = []
        with self.assertRaisesRegex(CoverageGap, '对照'):
            check(data)
        native = NativeModel(raw, graph_ids=scenario['server']['graph_ids'], mounted_only=True)
        for bad in ([], [clients[0]] * 2, ['1'], [1094713345], [1], [False]):
            with self.assertRaises(ValueError):
                native.bind_participants(bad)
        native.bind_participants(clients[::-1])
        self.assertEqual(native.participants, tuple(clients[::-1]))
        with self.assertRaises(ValueError):
            native.bind_participants(clients)

        graph = folder / 'light.py'
        code = graph.read_text(encoding='utf-8')
        graph.write_text(code.replace('if 所见轮次 == 轮次:', 'if 轮次 == 轮次:'), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '第 21 步'):
            produce(folder / 'job.json', self.next)
        self.assertFalse(self.next.exists())
        self.assertEqual((self.first / 'level.gil').read_bytes(), raw)

    def test_real_lighthouse_button_saves_once_and_survives_a_fresh_client(self):
        """灯塔多点一次只算一次，离开再回来记住值班次数。"""
        from copy import deepcopy
        from joint_simulator import evaluate
        from production_core import ProductionError

        self.use_canvas()
        # Both controls are local to the real script. A call by Lua variable name won't work.
        source = """local tx, status
function OnStart()
    local hit=game.InstantiateClientUIControl(UI.Hit,script.object)
    hit.name='值班'
    hit:SetActive(true) hit:SetVisible(true) hit.raycastTarget=true
    status=game.InstantiateClientUIControl(UI.Count,script.object)
    status.name='记录' status:SetActive(true) status:SetVisible(true)
    status:SetAnchoredPosition(0,100)
    tx=Ledger(game,script,1,.1,1)
    tx:read()
    hit:AddCursorEventListener(Enum.CursorEventType.CursorClick,function()
        if tx.ready and not tx.pending then tx:write({tx.cache[1]+1}) end
    end)
    script:EnableUpdate(true)
end
function OnUpdate(dt)
    tx:tick(dt)
    status.text=tx.pending and '正在核对' or tx.ready and '值班 '..tostring(tx.cache[1])..' 次' or '暂时无法确认'
end
"""
        self.script.write_text(source, encoding='utf-8')
        write_json(self.root / 'level.json', {
            'schema': 'miliastra-level-spec/v1', 'id': 'Lighthouse',
            'scripts': [{'name': 'watch.lua', 'source': self.script.name, 'templates_as': 'UI'}],
            'templates': [{'name': 'Hit', 'kind': 'area', 'size': [300, 100]},
                          {'name': 'Count', 'kind': 'text', 'size': [400, 60]}],
            'root_script': 'watch.lua'})
        write_json(self.root / 'profile.json', {
            'schema': 3, 'name': 'Watch', 'graph_id': 1074100100, 'struct_id': 1074100101,
            'template_id': 1074100102, 'slots': 1, 'capacity_bytes': 96,
            'fields': [{'name': 'visits', 'type': 'integer', 'default': 0, 'confirm': 'equal'}]})
        job = {'schema': 2, 'level': {'spec': 'level.json'},
               'storage': {'spec': 'profile.json', 'client_as': 'Ledger'}, 'simulation': {'spec': 'route.json'}}
        write_json(self.description, job)
        first, second = 1086324737, 1086324738
        clients = [{'id': i, 'mapping': 'watch.lua', 'source': '@level'} for i in (first, second)]
        tap = {'op': 'tap', 'client': first, 'x': 930, 'y': 450, 'hit': '值班'}
        tick = {'op': 'tick', 'dt': .03}

        def expect(text, client=first):
            return {'op': 'expect', 'client': client, 'path': 'text', 'control': '记录', 'equals': text}

        route = {'schema': 2, 'clients': clients, 'server': {'source': '@level', 'graph_ids': [1074100100]},
                 'faults': [{'name': 'Watch_v3_write_1_reply', 'target': first, 'action': 'drop', 'occurrence': 1}],
                 'steps': [tick, expect('值班 0 次'), tap, tap, tick, expect('正在核对'),
                           {'op': 'tick', 'dt': .11}, tick, expect('值班 1 次'), expect('值班 0 次', second),
                           {'op': 'settle'}, {'op': 'reenter'}, {'op': 'restart_client', 'client': first},
                           tick, expect('值班 1 次'), expect('值班 0 次', second)],
                 'assertions': [{'entity': first, 'path': 'variable', 'variable': 'Watch_slot_1',
                                 'equals': [{'qx_record_version': 1, 'qx_protocol': 3, 'qx_request': 0,
                                             'qx_revision': 3, 'qx_session': 2, 'visits': 1}]}]}
        write_json(self.root / 'route.json', route)
        built = produce(self.description, self.first)
        self.assertEqual(built['evidence']['storage_client']['scope'], 'bound_script')
        self.assertTrue(built['evidence']['playtest']['interactive'], built['evidence']['playtest'])
        self.assertEqual(read_json(self.first / 'panel-session.json')['rejoin'], [1])
        model = read_json(self.first / 'simulation.json')
        self.assertEqual(model['checks']['assertions']['executed'], 7)
        self.assertEqual(model['rendered_text_checks'], 6)
        self.assertNotIn('_screen_images', model)
        replay = built['evidence']['replay']
        self.assertFalse(replay['interactive'])
        self.assertEqual(replay['level_sha256'], built['files']['level.gil'])
        html = (self.first / replay['path']).read_text(encoding='utf-8')
        self.assertNotIn('@' + '@STEPS@@', html)
        self.assertNotIn('function OnUpdate(', html)
        self.assertNotIn(self.root.name, html)
        self.assertIn('值班 1 次', html)
        self.assertIn(replay['level_sha256'], html)
        self.assertEqual(model['evidence']['real_storage_reentry'], 'not_checked')
        self.assertEqual(model['scope'], 'mounted_model')
        self.assertTrue(all(c['root_guid'] in c['control_guids'] for c in model['provenance']['clients']))
        self.assertEqual(model['faults'][0]['dropped'], 1)
        self.assertEqual(sha(self.script.read_bytes()), sha(source.replace('\n', os.linesep).encode()))
        # Keep the same script but move the hit outside the template's actual rectangle.
        scenario = deepcopy(route)
        for item in scenario['clients'] + [scenario['server']]:
            item['source'] = 'level.gil'
        scenario['steps'][2]['x'] = 970
        rejected = evaluate(scenario, self.first)
        self.assertEqual(rejected['diagnostics'][0]['code'], 'joint.target_missed')
        self.assertEqual(rejected['diagnostics'][0]['step_index'], 3)
        from joint_simulator import script_from_gil
        from level_authoring import replace_lua
        raw = (self.first / 'level.gil').read_bytes()
        source, _ = script_from_gil(raw, 'watch.lua')
        scenario['steps'][2]['x'] = 930
        # Transparent fill alone still draws the glyph outline in the default template.
        changed = source.replace("status.name='记录'",
                                 "status.name='记录' status.enableOutline=false status.fontColor=Color(0,0,0,0)")
        hidden = self.root / 'hidden.gil'
        hidden.write_bytes(replace_lua(raw, 'watch.lua', changed.encode()))
        for item in scenario['clients'] + [scenario['server']]:
            item['source'] = hidden.name
        rejected = evaluate(scenario, self.root)
        self.assertEqual(rejected['diagnostics'][0]['code'], 'joint.text_not_visible')
        self.assertEqual(rejected['diagnostics'][0]['step_index'], 2)
        wrong = deepcopy(route)
        wrong['steps'][5]['equals'] = '存好了'
        write_json(self.root / 'route.json', wrong)
        with self.assertRaises(ProductionError) as exc:
            produce(self.description, self.next)
        self.assertEqual(exc.exception.diagnostics[0]['actual'], '正在核对')
        self.assertEqual(exc.exception.diagnostics[0]['code'], 'joint.step_mismatch')
        self.assertFalse(self.next.exists())
        self.assertTrue(verify(self.first, artifacts_only=True)['passed'])

    def test_mailbox_rejects_bad_revisions_on_real_pointer_and_paint_results(self):
        self.use_canvas()
        sample = PLUGIN / 'samples/creator-demos/post-office'
        game = read_json(sample / 'game.json')
        source = (sample / 'post.lua').read_text(encoding='utf-8')
        script = self.root / 'post.lua'
        write_json(self.description, game)
        script.write_text(source, encoding='utf-8')
        produce(self.description, self.first)
        level = self.first / 'level/level.gil'
        original = level.read_bytes()
        run = read_json(self.first / 'level/beyond/external-simulation.json')
        self.assertEqual(run['gil_binding']['sha256'], sha(original))
        self.assertEqual(run['checks']['assertions']['executed'], 17)
        cases = run['checks']['regressions']['cases']
        self.assertEqual(sum(c['executed'] for c in cases), 22)
        self.assertTrue(all(c['render_assertions']['status'] == 'passed' for c in cases))
        for number, (was, now, case, kind, message) in enumerate([
            ('(lock>0 and route[n]==i)', 'lock>0', 'quick', 'control', '已送达  1 / 5'),
            ('(lock>0 and route[n]==i)', 'false', 'same', 'control', '已送达  3 / 5'),
            ("..i,x,-186,219,231", "..i,x+350,-186,219,231", 'miss', 'hit', 'Box1'),
            ('378,610,100', '378,610,25', 'miss', 'render', '文字没有完整排下'),
            ('    progress=text', '    rect(0,378,610,102,paper)\n    progress=text', 'miss', 'render', '没有改变最终画面'),
        ]):
            with self.subTest(fault=now):
                self.assertIn(was, source)
                script.write_text(source.replace(was, now), encoding='utf-8')
                target = self.root / f'refused-{number}'
                with self.assertRaisesRegex(ValueError, '回归用例未通过') as raised:
                    if number == 2:
                        produce(self.description, target)
                    else:
                        update(self.description, self.first, target)
                problems = raised.exception.diagnostics[0]['cases']
                failure = next(c['failure'] for c in problems if c['id'] == case)
                self.assertEqual(failure['kind'], kind)
                self.assertIn(message, str(failure))
                self.assertFalse(target.exists())
                self.assertEqual(level.read_bytes(), original)
        from game_update import UpdateRefused
        script.write_text(source.replace('378,610,100', '378,610,25'), encoding='utf-8')
        weakened = read_json(sample / 'game.json')
        for row in [weakened['ui'], *weakened['ui']['regressions'].values()]:
            row['render_checks'] = [item for item in row['render_checks'] if item['name'] != 'Name']
        write_json(self.description, weakened)
        with self.assertRaisesRegex(UpdateRefused, '文字完整可见 Name'):
            update(self.description, self.first, self.next)
        self.assertFalse(self.next.exists())
        self.assertEqual(level.read_bytes(), original)
        write_json(self.description, game)
        script.write_text(source.replace('0.45, true', '0.38, true'), encoding='utf-8')
        update(self.description, self.first, self.next)
        changed = (self.next / 'level/level.gil').read_bytes()
        self.assertNotEqual(changed, original)
        rerun = read_json(self.next / 'level/beyond/external-simulation.json')
        self.assertEqual(rerun['gil_binding']['sha256'], sha(changed))
        self.assertEqual(rerun['checks']['regressions']['status'], 'passed')

    def test_finish_and_clock_on_the_actual_screen(self):
        from beyond_backend import run

        self.use_canvas()
        for policy in ('snapshot', 'ordered'):
            game = {'schema': 'miliastra-game/v1', 'name': '风标冲刺',
                    'players': {'variables': [{'name': 'flags', 'type': 'integer'}]},
                    'rules': [{'when': 'start', 'do': [{'each_player': [{'notify': 'sync'}]}]}],
                    'signals': [{'name': 'sync', 'policy': policy, 'to': 'viewer', 'fields': [
                        {'name': 'viewer', 'type': 'entity'}, {'name': 'flags', 'type': 'integer'}]}],
                    'ui': {'labels': [
                        {'name': '关卡', 'size': [440, 64], 'text': '已过 {flags} / 2', 'on': 'sync',
                         'cases': [{'field': 'flags', '==': 2, 'text': '冲向出口'}]},
                        {'name': '计时', 'size': [300, 60], 'text': '剩余 {left} 秒', 'countdown': 45,
                         'anchor': 'top', 'offset_px': [0, -120]}]}}
            write_json(self.description, game)
            target = self.root / policy
            produce(self.description, target)
            path = target / 'level' / 'play.json'
            play = read_json(path)
            def packet(t, turn, seq, value, session='sync'):
                return dict(t=t, kind='serverSend', name='sync', params=[session, turn, seq, 1, value])

            def check(t, name, text):
                return dict(at=t, kind='control', name=name, field='text', equals=text)

            play['case'].update(duration=46, events=[
                packet(.1, 1, 1, 1), packet(.2, 1, 3, 2), packet(.6, 1, 2, 2),
                packet(.7, 1, 2, 1), packet(.8, 1, 1, 0), packet(.9, 1, 4, 0, 'other'),
                packet(2, 2, 1, 1), packet(2.1, 1, 5, 2), packet(2.2, 2, 2, 'bad'),
                packet(3, 2, 2, 2)
            ], asserts=[
                check(.05, '计时', '剩余 45 秒'),
                check(.4, '关卡', '冲向出口' if policy == 'snapshot' else '已过 1 / 2'),
                check(1.4, '关卡', '冲向出口'), check(1.4, '计时', '剩余 44 秒'),
                check(2.5, '关卡', '已过 1 / 2'), check(4, '关卡', '冲向出口'),
                check(12.5, '计时', '剩余 33 秒'), check(45.5, '计时', '剩余 0 秒')])
            case = path.with_name('trial.json')
            write_json(case, play)
            result = run(case, None, self.root / (policy + '-play'), preview=True)
            self.assertEqual(result['status'], 'passed', result['diagnostics'])
            self.assertEqual(result['checks']['assertions']['executed'], 8)

    def test_only_finished_files_inherit_the_desktop_output_directory(self):
        from authoring_io import _inherit_and_commit
        root = self.root / 'finished'
        nested = root / 'level'
        nested.mkdir(parents=True)
        (nested / 'play.html').write_text('一局', encoding='utf-8')
        neighbor = self.root / 'request.json'
        neighbor.write_text('private', encoding='utf-8')
        original = shutil.copyfileobj
        with patch('shutil.copyfileobj', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            _inherit_and_commit(root, self.first)
        with patch('shutil.copyfileobj', return_value=None), self.assertRaisesRegex(ValueError, '交付副本'):
            _inherit_and_commit(root, self.first)
        self.assertFalse(self.first.exists())

        def race(*args):
            original(*args)
            self.next.mkdir()
            (self.next / '用户手稿').write_text('原样', encoding='utf-8')

        with patch('shutil.copyfileobj', side_effect=race), self.assertRaisesRegex(ValueError, '已存在'):
            _inherit_and_commit(root, self.next)
        self.assertEqual((self.next / '用户手稿').read_text(encoding='utf-8'), '原样')
        _inherit_and_commit(root, self.first)
        self.assertEqual((self.first / 'level/play.html').read_bytes(), (nested / 'play.html').read_bytes())
        self.assertFalse((self.first / 'request.json').exists())
        self.assertEqual(neighbor.read_text(encoding='utf-8'), 'private')
        self.assertFalse(list(self.root.glob('.mw-*')))

    def test_offline_game_and_marker_cannot_switch_version_or_supply_code(self):
        import json
        from game_history import resume
        from miliastra.client.browser import build_page
        self.use_canvas()
        demo = PLUGIN / 'samples/creator-demos/lantern'
        game = read_json(demo / 'game.json')
        source = (demo / 'screen.lua').read_text(encoding='utf-8')
        attack = '</script><script>throw "injected"</script>'
        (self.root / 'screen.lua').write_text(source + '\n-- ' + attack, encoding='utf-8')
        write_json(self.description, game)
        report = produce(self.description, self.first)
        level = self.first / 'level'
        play = level / 'play.html'
        original = play.read_bytes()
        self.assertEqual(report['files']['play.html'], sha(original))
        self.assertEqual(report['playtest']['feedback_default'], 'off')
        html = original.decode()
        self.assertNotIn(attack, html)
        self.assertIn("connect-src 'none'", html)
        self.assertNotIn(str(self.root), html)
        packet = json.loads(html.split('id="data">')[1].split('</script>')[0])
        self.assertIn(attack, packet['game']['scripts'][0]['source'])
        self.assertIn('studio/play/session.js', dict(packet['runtime']['modules']))
        self.assertEqual(resume(self.first)['playtest']['sha256'], sha(original))
        version = report['version']
        build_page(level, version)
        self.assertEqual(play.read_bytes(), original)
        path = self.root / 'feedback.json'
        value = {'schema': 'miliastra-feedback/v1', **packet['game']['id'], 'note': '灯再亮些'}

        def run(mark, name):
            write_json(path, mark)
            return game_cli(['feedback', str(self.first), str(path), '--out', str(self.root / name)])

        self.assertEqual(run(value, '留言')['replay'], 'not_recorded')
        trace = {'tick': 6, 'events': [{'tick': 2, 'action': action, 'x': 800, 'y': 450}
                                      for action in ('down', 'up')], 'labels': ['错误文字']}
        mismatched = run(dict(value, trace=trace), '文字不符')
        self.assertEqual(mismatched['replay'], 'different_text')
        self.assertIn('灯亮了，再点一次熄灯', mismatched['observed_text'])
        trace['labels'] = mismatched['observed_text']
        reproduced = run(dict(value, trace=trace), '重现')
        self.assertEqual(reproduced['replay'], 'matched_text')
        self.assertEqual(reproduced['replay_inputs']['duration'], 0.2)
        self.assertNotIn('asserts', reproduced['replay_inputs'])
        self.assertTrue((self.root / '重现/preview.png').is_file())
        for bad in [dict(value, revision='0' * 64), dict(value, trace=dict(trace, tick=3601)),
                    dict(value, trace=dict(trace, events=[{'action': 'serverSend'}])),
                    dict(value, trace=dict(trace, events=trace['events'][1:])),
                    dict(value, trace=dict(trace, events=[dict(trace['events'][0], x=float('nan'))])),
                    dict(value, spec='../game.json')]:
            with self.assertRaises(ValueError):
                run(bad, '拒绝')
            self.assertFalse((self.root / '拒绝').exists())
        # The direct successor carries the exact prior build, even after a directory move.
        new_line = '窗前的灯亮了，轻点就能熄灭'
        old_line = trace['labels'][-1]
        write_json(self.description, json.loads(json.dumps(game, ensure_ascii=False).replace(old_line, new_line)))
        (self.root / 'screen.lua').write_text(source.replace(old_line, new_line), encoding='utf-8')
        update(self.description, self.first, self.next)
        write_json(path, dict(value, trace=trace))
        comparison = self.root / '重玩'
        compare = ['feedback', str(self.next), str(path), '--out', str(comparison)]
        with self.assertRaisesRegex(ValueError, '另一版'):
            game_cli(compare)
        changed = game_cli([*compare, '--compare'])
        self.assertEqual(changed['replay'], 'compared_text')
        self.assertIn(new_line, changed['observed_text'])
        self.assertIn(old_line, changed['original']['observed_text'])
        self.assertFalse(changed['same_observations'])
        self.assertFalse(changed['intent_checked'])
        self.assertNotEqual((comparison / changed['preview']).read_bytes(),
                            (comparison / changed['original']['preview']).read_bytes())
        play.write_text('edited', encoding='utf-8')
        self.assertNotIn('playtest', resume(self.first))
        game['scene'] = {'objects': [{'name': 'Bridge'}]}
        write_json(self.first / 'source/game.json', game)
        self.assertIsNone(build_page(level, version))

    def test_read_never_owns_an_adjacent_directory(self):
        marker = self.root / '改版.reading' / '作者手稿.txt'
        marker.parent.mkdir()
        marker.write_text('请保留', encoding='utf-8')
        fixture = PLUGIN / 'scripts/test-levels/signals.gil'
        with patch('miliastra.native.graph_file.write_all', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                read(fixture, self.next)
        self.assertFalse(self.next.exists())
        self.assertTrue(marker.is_file())
        read(fixture, self.next)
        self.assertEqual(marker.read_text(encoding='utf-8'), '请保留')
        self.assertEqual((self.next / 'level/level.gil').read_bytes(), fixture.read_bytes())

    def test_losing_a_race_never_cleans_the_other_export(self):
        from game_build import keep_baseline

        fixture = PLUGIN / 'scripts/test-levels/signals.gil'
        marker = self.next / '其他会话.txt'

        def race(source, level):
            keep_baseline(source, level)
            self.next.mkdir()
            marker.write_text('另一版', encoding='utf-8')

        with patch('game_build.keep_baseline', race), self.assertRaisesRegex(ValueError, '已存在'):
            read(fixture, self.next)
        self.assertEqual(list(self.next.iterdir()), [marker])
        self.assertEqual(marker.read_text(encoding='utf-8'), '另一版')

    def test_replay_edits_apply_only_to_the_delivered_copy(self):
        self.scoreboard(components=True)
        old = self.description.read_bytes()
        play = read_json(self.first / 'level/play.json')
        review = self.root / 'edits.json'
        write_json(review, {'base_script_sha256': play['component_map']['script_sha256'],
                            'edits': {'taps': {'set': {'step': 3}}}})
        command = ['update', str(self.description), '--from', str(self.first), '--review', str(review),
                   '--out', str(self.next)]
        self.next.mkdir()
        with self.assertRaises(ValueError):
            game_cli(command)
        self.assertEqual(self.description.read_bytes(), old)
        self.next.rmdir()
        with patch('game_build.keep_baseline', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            game_cli(command)
        self.assertEqual(self.description.read_bytes(), old)
        self.assertFalse(self.next.exists())
        report = game_cli(command)
        self.assertEqual(report['review_applied'], ['组件参数 taps'])
        self.assertEqual(self.description.read_bytes(), old)
        revised = read_json(self.next / 'source/game.json')
        self.assertEqual(revised['ui']['components']['instances']['taps']['overrides']['step'], 3)
        revised['ui']['components']['instances']['taps']['overrides']['step'] = 7
        write_json(self.description, revised)
        with self.assertRaisesRegex(ValueError, '冲突'):
            game_cli([*command[:-1], str(self.root / '冲突版')])
        self.assertEqual(read_json(self.description), revised)

    def test_broken_revisions_are_never_playable_deliveries(self):
        self.scoreboard()
        for label, source, error in [('syntax', 'function OnStart() print("Countdown")', 'Lua'),
                                    ('startup', 'function OnStart() local score = nil; print(score + 1) end', '启动')]:
            self.script.write_text(source, encoding='utf-8')
            for mode in ('build', 'update'):
                with self.subTest(source=source, mode=mode):
                    target = self.root / (label + mode)
                    with self.assertRaisesRegex(ValueError, error):
                        if mode == 'build':
                            produce(self.description, target)
                        else:
                            update(self.description, self.first, target)
                    self.assertFalse(target.exists())
        self.script.write_text('function OnStart() print("Updated") end', encoding='utf-8')
        self.assertEqual(update(self.description, self.first, self.next)['status'], 'passed')
        self.assertIn(b'Updated', (self.next / 'level/level.gil').read_bytes())

    def test_manifest_moves_with_the_delivered_source(self):
        self.scoreboard()
        self.script.write_text('function OnStart() print("Updated") end', encoding='utf-8')
        update(self.description, self.first, self.next)
        for version in (self.first, self.next):
            with self.subTest(version=version.name):
                moved = version.with_name(version.name + '副本')
                shutil.move(version, moved)
                self.assertTrue(verify(moved / 'level')['passed'])
                (moved / 'source/game.json').write_text('{}', encoding='utf-8')
                self.assertEqual(verify(moved / 'level')['source_check'], 'failed')
                self.assertTrue(verify(moved / 'level', artifacts_only=True)['passed'])

    def test_template_permission_does_not_confer_instance_permission(self):
        """八个位置跟着改为八十分，单独调过的八十八分保留。"""
        from project_index import build

        def edit(raw, allowed, *operations):
            return apply(raw, {'schema': 2, 'base_sha256': sha(raw), 'allowed_top_level_fields': allowed,
                               'operations': list(operations)}, self.root)

        template = 1086324737
        name = '通关积分'
        create = {'op': 'add_native_variables', 'template_id': template,
                  'variables': [{'name': name, 'type': 'integer', 'default': 50}]}
        change = {'op': 'set_custom_variable_default', 'name': name, 'section': 4, 'entity_id': template, 'value': 80}
        raw = (PLUGIN / 'scripts/test-levels/signals.gil').read_bytes()
        before, _ = edit(raw, [4, 5], create, dict(change, section=5, entity_id=template + 1, value=88))
        with self.assertRaises(ValueError) as caught:
            edit(before, [4], change)
        self.assertEqual(caught.exception.diagnostics[0]['code'], 'native.protected_bytes_changed')
        self.assertEqual(caught.exception.diagnostics[0]['unexpected_top_level_fields'], [5])
        after, report = edit(before, [4, 5], change)
        self.assertTrue(report['protected_fields_unchanged'])
        self.assertEqual(sum(row['changed'] for row in report['instance_changes']), 8)
        values = {v['entity_id']: v['default_value'] for v in build(after, include_defaults=True)['objects']
                  if v.get('name') == name and v['scope'][0] == 'entity'}
        self.assertEqual(values.pop(template + 1), 88)
        self.assertEqual(list(values.values()), [80] * 8)

    def test_portable_inventory_is_a_positive_list(self):
        from portable_trust import toolchain_inventory

        root = self.root / 'plugin'
        for name in ('scripts/qianxing.py', 'work/draft-demo.txt', 'notes/side-demo.txt', 'scripts/draft.py'):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('synthetic', encoding='utf-8')
        approved = ['distribution.json', 'public-files.txt', 'scripts/qianxing.py']
        (root / 'public-files.txt').write_text('\n'.join(approved), encoding='utf-8')
        write_json(root / 'distribution.json', {'schema': 1, 'exclude_prefixes': []})
        self.assertEqual(sorted(toolchain_inventory(root)), approved)

    def test_queue_remembers_the_original_head_and_count(self):
        """先记住队首和人数，插队、离队或清空后，仍能按原队列发奖。"""
        from game_read import contents
        from joint_simulator import evaluate
        from level_authoring import compile_spec
        from miliastra.native.core import model
        from node_build import build

        base, _ = compile_spec({'schema': 'miliastra-level-spec/v1', 'id': 'queue'}, self.root)
        owner = contents(base)['builtin']['entity:level']
        (self.root / 'base.gil').write_bytes(base)
        write_json(self.description, {
            'schema': 1, 'graphs': [{'source': 'queue.py'}], 'formats': ['gil', 'gia'], 'base_gil': 'base.gil',
            'mounts': [{'graph_name': '排队发奖', 'section': 5, 'entity_id': owner}],
        })
        save = '设置自定义变量(self.game, 目标实体=事件源实体, 变量名="{}", 变量值={}, 是否触发事件=False)'
        stored = save.format('排队', '[2,3]') + '\n队列: "整数列表" = 获取自定义变量(self.game, 目标实体=事件源实体, 变量名="排队")'
        literal = '队列 = [2, 3]'
        scenarios = [
            (literal, '旧值 = len(队列)\n队列.append(5)', '旧值', 2),
            (literal, '旧值 = len(队列) + 10\n队列.append(5)', '旧值', 12),
            (literal, '旧值 = 队列[0]\n队列[0] = 8', '旧值', 2),
            (literal, '旧值 = 队列[0]\n队列.pop(0)', '旧值', 2),
            (literal, '旧值 = 队列[1]\n队列.clear()', '旧值', 3),
            (stored, '旧值 = len(队列)\n队列.append(4)', '旧值', 2),
            (literal, '队列.append(5)', 'len(队列)', 3),
            (literal, '别名 = 队列\n旧值 = len(队列)\n别名.append(5)', '旧值 * 10 + len(队列)', 23),
        ]
        for i, (setup, actions, expression, expected) in enumerate(scenarios):
            with self.subTest(actions=actions):
                body = '\n'.join([setup, actions, save.format('结果', expression)])
                (self.root / 'queue.py').write_text(
                    '"""\ngraph_id: queue\ngraph_name: 排队发奖\ngraph_type: server\n"""\n'
                    'class Queue:\n    def on_实体创建时(self, 事件源实体, 事件源GUID):\n'
                    + indent(body, '        ') + '\n', encoding='utf-8')
                out = self.root / f'queue-{i}'
                result = build(self.description, out)
                self.assertTrue(read_json(result['report'])['mount_contract_checked'])
                graph, = model((out / 'level.gil').read_bytes())['graphs']
                report = evaluate({
                    'schema': 2, 'clients': [], 'server': {'source': 'level.gil', 'graph_ids': [graph['id']]},
                    'steps': [{'op': 'entity_created', 'entity': owner}],
                    'assertions': [{'entity': owner, 'path': 'variable', 'variable': '结果', 'equals': expected}],
                }, out)
                self.assertEqual(report['status'], 'passed', report['diagnostics'])

    def test_native_timer_rounding_preserves_the_minimum_interval(self):
        from struct import pack, unpack
        from miliastra.native.timers import TimerClock

        for offset in (0.1, 0.2, 1, 2):
            clock = TimerClock()
            endpoints = list(unpack('ff', pack('ff', offset, offset + .03)))
            clock.command('start', 1, 'beat', False, endpoints, serialized=True)
            fired = []
            clock.tick(3, lambda *event: fired.append(event))
            self.assertEqual([event[2] for event in fired], [1, 2])
        for times in ([0.1, 0.12], [1, 1.02999999], [2, 2], [2, 1]):
            with self.assertRaisesRegex(ValueError, '0.03'):
                TimerClock().command('start', 1, 'beat', False, times)

    def test_find_the_plate_that_teleports_even_when_another_plate_is_named_teleport(self):
        from miliastra.native.effects import search_effects
        from miliastra.native.scene_edits import set_object_look

        for case, jumps in [('original', [1]), ('decoy', [1]), ('first', [0]), ('both', [0, 1]), ('none', [])]:
            with self.subTest(case=case):
                objects, rules = [], []
                names = ['传送板', '普通板'] if case == 'decoy' else ['甲', '乙']
                for i, name in enumerate(names):
                    objects.append({'key': name, 'name': name, 'shape': 'cube', 'color': '#74BFA0',
                                    'scale': [2, 0.1, 2], 'position_m': [0, 0, 4 + 5 * i]})
                    steps = [{'add': 'flags'}]
                    if i in jumps:
                        steps.append({'teleport': [0, 1, 7 + 6 * i]})
                    rules.append({'object': name, 'trigger': {'size_m': [2, 2, 2], 'offset_m': [0, 1, 0]},
                                  'on_enter': [{'if': {'var': 'flags', '==': i}, 'then': steps}]})
                write_json(self.description, {'schema': 'miliastra-game/v1', 'name': '风标',
                    'players': {'variables': [{'name': 'flags', 'type': 'integer'}]},
                    'scene': {'objects': objects}, 'behaviors': rules})
                dest = self.root / case
                produce(self.description, dest)
                source = dest / 'level/level.gil'
                raw = source.read_bytes()
                found = search_effects(raw, '传送')
                self.assertEqual(found['resolution'], ('no_match', 'unique', 'multiple')[len(jumps)])
                self.assertEqual([m['name'] for m in found['matches']], [names[i] for i in jumps])
                for i, item in zip(jumps, found['matches']):
                    self.assertEqual(item['inputs']['目标位置'], [0, 1, 7 + 6 * i])
                    self.assertEqual(item['conditions'][0]['dependencies'][0]['inputs']['输入2'], i)
                    self.assertEqual(item['dependencies'][0]['operation'], '获取角色归属的玩家实体')
                if case == 'both':
                    brief = search_effects(raw, 'Teleport', limit=1)
                    self.assertEqual(brief['resolution'], 'multiple')
                    self.assertTrue(brief['truncated'])
                    found = search_effects(raw, '传送', near_m=[0, 0, 9], radius_m=1)
                    self.assertEqual(found['resolution'], 'unique')
                    self.assertEqual(found['matches'][0]['name'], '乙')
                if found['resolution'] == 'unique':
                    ident = found['matches'][0]['entity_id']
                    copy, _ = set_object_look(raw, {'op': 'set_object_look', 'section': 5, 'entity_id': ident,
                                                   'color': '#F4BD36'})
                    self.assertNotEqual(copy, raw)
                    self.assertEqual(search_effects(copy, '传送')['matches'],
                                     search_effects(raw, '传送')['matches'])
                    if case == 'decoy':
                        from scene_preview import preview
                        from miliastra.native.world import read_world, world_parts
                        painted = self.root / 'gold.gil'
                        painted.write_bytes(copy)
                        view = self.root / 'view'
                        preview(painted, view, before=source)
                        changes = [r for r in read_json(view / 'layout.json')['changes'] if 'unresolved' not in r['kinds']]
                        self.assertEqual([(r['key'], r['kinds']) for r in changes],
                                         [(found['matches'][0]['key'], ['appearance_changed'])])
                        self.assertNotEqual((view / 'appearance.png').read_bytes(),
                                            (view / 'before-appearance.png').read_bytes())
                        colors = {p['entity_id']: p['colour']['rgb'] for p in world_parts(read_world(copy))}
                        self.assertEqual(colors.pop(ident), 0xf4bd36)
                        self.assertEqual(list(colors.values()), [0x74bfa0])
                self.assertEqual(source.read_bytes(), raw)

    def test_ferry_waits_for_the_bridge_it_placed(self):
        from miliastra.native.core import model
        from miliastra.native.graph_file import Words, write
        from miliastra.native.scene_edits import read_box_trigger, read_path_movers

        game = read_json(PLUGIN / 'samples/creator-demos/ferry/game.json')
        write_json(self.description, game)
        produce(self.description, self.first)
        level = self.first / 'level'
        data = (level / 'level.gil').read_bytes()
        ids = {key: row['id'] for key, row in read_json(level / 'bindings.json')['bindings'].items()}
        for key in ('switch', 'exit'):
            expected = next(b['trigger'] for b in game['behaviors'] if b.get('object') == key)
            offset, size = read_box_trigger(data, ids['entity:' + key], 1)
            self.assertEqual(offset, expected['offset_m'])
            self.assertEqual([round(n, 3) for n in size], expected['size_m'])
        bridge = ids['entity:bridge']
        path, = read_path_movers(data, bridge)
        self.assertEqual([path], read_path_movers(data, ids['template:drawbridge'], 4))
        self.assertFalse(path['active'])
        self.assertEqual(path['loop'], 'once')
        end, = path['waypoints']
        self.assertAlmostEqual(end['seconds'], 2.4, places=5)
        self.assertEqual(end['rotation_deg'], [90, 0, 0])
        actual = model(data)
        graphs = {g['id']: write(g, Words(actual))[0] for g in actual['graphs']}
        attached = {m['entity_id']: graphs[m['graph_id']] for m in actual['mounts'] if m['section'] == 5}
        start = attached[ids['entity:switch']]
        self.assertIn(f'GUID={bridge}), 运动器名称="落桥"', start)
        self.assertIn(f"GUID={ids['entity:switchlit']}", start)
        self.assertIn('是否激活=True', start)
        self.assertIn('是否激活=False', attached[ids['entity:level']])
        self.assertIn('if 运动器名称 == "落桥"', attached[bridge])
        self.assertIn('if bridge_phase == 2', attached[ids['entity:exit']])
        self.assertIn('结算状态="胜利"', attached[ids['entity:exit']])
        next(o for o in game['scene']['objects'] if o['key'] == 'bridge')['motion']['active'] = True
        write_json(self.description, game)
        with self.assertRaisesRegex(ValueError, '等待触发'):
            produce(self.description, self.next)
        self.assertFalse(self.next.exists())

    def test_door_size_and_offset_survive_logic_and_repainting(self):
        from game_read import contents
        from level_inventory import container
        from miliastra.native.scene import spatial_objects

        gate = {'template_id': 20001757, 'size_m': [5, 3, 1.5]}
        scene = {'objects': [dict(gate, key='west', name='西门', position_m=[-10, 0, 6]),
                             dict(gate, key='east', name='东门', position_m=[10, 0, 6]),
                             dict(shape='cube', key='step', name='台阶', position_m=[6, 0, 2])]}
        game = {'schema': 'miliastra-game/v1', 'name': '双门试炼', 'scene': scene, 'behaviors': [
            {'object': 'east', 'trigger': {'size_m': [5, 3, 2], 'offset_m': [0, 1.5, 0]},
             'on_enter': [{'finish': 'win'}]}]}
        write_json(self.description, game)
        produce(self.description, self.first)
        scene['offset_m'] = [10, 0, 0]
        scene['objects'][2]['color'] = '#FF7777'
        write_json(self.description, game)
        update(self.description, self.first, self.next)
        data = (self.next / 'level/level.gil').read_bytes()
        placed = {o['name']: o for (kind, _), o in spatial_objects(*container(data)).items() if kind == 'entity'}
        self.assertEqual(placed['西门']['transform']['scale'],
                         placed['东门']['decorations'][0]['transform']['scale'])
        self.assertEqual([placed[n]['transform']['position_m'][0] for n in ['西门', '东门', '台阶']], [0, 20, 16])
        self.assertEqual(next(o for o in contents(data)['objects'] if o['name'] == '台阶')['color'], '#FF7777')
        scene['objects'][2]['name'] = '朱红台阶'
        write_json(self.description, game)
        blocked = self.root / '混合修改'
        with self.assertRaises(ValueError):
            update(self.description, self.first, blocked)
        self.assertFalse(blocked.exists())

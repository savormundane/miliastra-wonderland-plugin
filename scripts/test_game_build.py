"""One game description to one complete level: scene, behaviours, rule graphs, signals and screen."""
import json
import tempfile
import unittest
from pathlib import Path

from authoring_io import read_json, write_json
from game_build import expand
from game_rules import ENTER, Book, RuleError, World, screen_script

COIN = {'schema': 1, 'elements': [{'key': 'coin', 'name': '金币', 'parts': [
    {'name': '币面', 'shape': 'cylinder', 'position_m': [0, 1, 0], 'rotation_deg': [90, 0, 0],
     'scale': [0.8, 0.12, 0.8], 'color': '#F2C230'}]}]}
SIGNAL = {'name': 'score_changed', 'to': 'viewer',
          'fields': [{'name': 'viewer', 'type': 'entity'}, {'name': 'score', 'type': 'integer'}]}


def game(**extra):
    value = {
        'schema': 'miliastra-game/v1', 'name': '金币收集',
        'scene': {'models': 'models.json', 'objects': [
            {'key': 'ground', 'name': '草地', 'shape': 'cube', 'position_m': [0, -0.25, 0], 'scale': [30, 0.5, 30]},
            {'key': 'coin0', 'name': '金币', 'model': 'coin', 'position_m': [8, 0, 0]},
            {'key': 'coin1', 'name': '金币', 'model': 'coin', 'position_m': [-8, 0, 0]},
            {'key': 'gate', 'name': '终点门', 'shape': 'cube', 'position_m': [0, 1.5, 12], 'scale': [4, 3, 0.4]},
            {'key': 'goal', 'name': '终点', 'shape': 'cube', 'position_m': [0, 0.05, 14], 'scale': [4, 0.1, 2]},
        ]},
        'players': {'variables': [{'name': 'score', 'type': 'integer'}]},
        'behaviors': [
            {'element': 'coin', 'trigger': {'size_m': [1.5, 2, 1.5], 'offset_m': [0, 1, 0]},
             'on_enter': [{'add': 'score'}, {'notify': 'score_changed'}, {'destroy': 'self'},
                          {'if': {'var': 'score', '>=': 2}, 'then': [{'hide': 'gate'}]}]},
            {'object': 'goal', 'trigger': {'size_m': [4, 2, 2]},
             'on_enter': [{'if': {'var': 'score', '>=': 2}, 'then': [{'finish': 'win'}]}]},
        ],
        'signals': [SIGNAL],
        'ui': {'labels': [{'name': '进度', 'text': '金币 {score} / 2', 'size': [360, 80], 'anchor': 'top',
                           'on': 'score_changed', 'cases': [{'field': 'score', '>=': 2, 'text': '去终点'}]}]},
    }
    value.update(extra)
    return value


class ExpandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        write_json(self.tmp / 'models.json', COIN)

    def expand(self, value):
        write_json(self.tmp / 'game.json', value)
        source = self.tmp / f'source-{len(list(self.tmp.iterdir()))}'
        return expand(self.tmp / 'game.json', source), source

    def test_one_job_names_everything_by_key(self):
        job, source = self.expand(game())
        self.assertEqual(set(job), {'schema', 'level', 'scene', 'native', 'graphs', 'protocol', 'protocol_native'})
        native = read_json(source / 'native.json')
        refs = [op.get('entity_id', op.get('template_id')) for op in native['operations']]
        self.assertIn({'ref': 'template:coin'}, refs)
        self.assertIn({'ref': 'template:goal·物件'}, refs)
        self.assertIn({'ref': 'template:player'}, refs)
        variables = next(op for op in native['operations'] if op['op'] == 'add_native_variables')['variables']
        self.assertEqual([v['name'] for v in variables], ['score', '信号序号'])
        graphs = read_json(source / 'graphs.json')
        self.assertEqual([m['entity_id'] for m in graphs['mounts']],
                         [{'ref': 'template:coin'}, {'ref': 'template:goal·物件'}])
        self.assertTrue(all((source / g['source']).is_file() for g in graphs['graphs']))
        self.assertEqual(job['protocol']['signals'][0]['target'], 'field:viewer')

    def test_acting_static_object_becomes_its_own_element_in_place(self):
        _, source = self.expand(game())
        scene = read_json(source / 'scene.json')
        goal = next(o for o in scene['objects'] if o['key'] == 'goal')
        self.assertEqual(goal, {'key': 'goal', 'name': '终点', 'position_m': [0, 0.05, 14], 'model': 'goal·物件'})
        models = read_json(source / scene['models'])
        element = next(e for e in models['elements'] if e['key'] == 'goal·物件')
        self.assertEqual(element['parts'], [{'shape': 'cube', 'scale': [4, 0.1, 2]}])
        gate = next(o for o in scene['objects'] if o['key'] == 'gate')
        self.assertEqual(gate['shape'], 'cube')  # no behaviour, stays static scenery

    def test_single_placement_of_a_shared_element_is_refused(self):
        value = game(behaviors=[{'object': 'coin0', 'trigger': {'size_m': [1, 1, 1]}}])
        with self.assertRaisesRegex(ValueError, '共用元件'):
            self.expand(value)

    def test_unknown_keys_are_named(self):
        with self.assertRaisesRegex(ValueError, '不认识的字段 colour'):
            self.expand(game(players={'variables': [{'name': 'score', 'type': 'integer', 'colour': 1}]}))
        with self.assertRaisesRegex(ValueError, '没有叫 door 的物件'):
            self.expand(game(behaviors=[{'object': 'door', 'trigger': {'size_m': [1, 1, 1]}}]))


class RuleTests(unittest.TestCase):
    signals = {'score_changed': SIGNAL}

    def rule(self, actions, variables=None):
        world = World(variables or {'score': 'integer'}, self.signals, {'gate'})
        book = Book(world)
        sheet = book.sheet('g', '规则', 'g')
        book.add(sheet, ENTER, actions, 'on_enter', visitor='进入者实体')
        return sheet.code('g'), world.uses_sequence

    def test_actions_become_ordinary_graph_code(self):
        code, uses = self.rule([{'add': 'score', 'by': 2}, {'notify': 'score_changed'},
                                {'if': {'var': 'score', '>=': 10}, 'then': [{'hide': 'gate'}, {'finish': 'win'}],
                                 'else': [{'teleport': [0, 2, 0]}]}])
        self.assertTrue(uses)
        compile(code, 'rule.py', 'exec')
        self.assertIn('变量值=值1 + 2', code)
        self.assertIn('sequence_id=值3 + 1, viewer=玩家, score=值2', code)
        self.assertIn('if 值4 > 9:', code)  # >= 10 on integers
        self.assertIn('native_id("entity:gate")', code)
        self.assertIn('结算状态="胜利"', code)
        self.assertIn('传送玩家_超限(self.game, 玩家实体=玩家, 目标位置=(0.0, 2.0, 0.0)', code)

    def test_comparisons_reduce_to_equal_and_greater(self):
        for op, bound, expected in (('<', 3, '3 > 值1'), ('<=', 3, '4 > 值1'), ('==', 3, '值1 == 3'), ('>', 3, '值1 > 3')):
            code, _ = self.rule([{'if': {'var': 'score', op: bound}, 'then': [{'destroy': 'self'}]}])
            self.assertIn(f'if {expected}:', code)

    def test_mistakes_point_at_the_action(self):
        with self.assertRaisesRegex(RuleError, r'on_enter\[1\]：玩家没有叫 \'lives\''):
            self.rule([{'add': 'lives'}])
        with self.assertRaisesRegex(RuleError, '没有叫 \'door\' 的物件'):
            self.rule([{'hide': 'door'}])
        with self.assertRaisesRegex(RuleError, 'finish 须是 win 或 lose'):
            self.rule([{'finish': 'draw'}])


class TimerAndSpawnTests(ExpandTests):
    def test_spawn_and_countdown_become_native_operations_and_a_player_graph(self):
        value = game(spawn={'position_m': [-9, 0.1, -9]},
                     players={'variables': [{'name': 'score', 'type': 'integer'}],
                              'timer': {'name': '倒计时', 'seconds': 60,
                                        'on_end': [{'if': {'var': 'score', '>=': 2}, 'then': [{'finish': 'win'}],
                                                    'else': [{'finish': 'lose'}]}]}})
        job, source = self.expand(value)
        ops = {op['op']: op for op in read_json(source / 'native.json')['operations']}
        self.assertEqual(ops['set_scene_point']['position_m'], [-9, 0.1, -9])
        self.assertEqual(ops['add_native_global_timer'],
                         {'op': 'add_native_global_timer', 'name': '倒计时', 'seconds': 60, 'countdown': True,
                          'section': 4, 'entity_id': {'ref': 'template:player'}})
        code = (source / 'logic' / 'rules' / 'player-timer.py').read_text(encoding='utf-8')
        self.assertIn('启动全局计时器(self.game, 目标实体=self.owner_entity, 计时器名称="倒计时")', code)
        self.assertIn('结算状态="失败"', code)
        mounts = read_json(source / 'graphs.json')['mounts']
        self.assertIn({'graph_name': '倒计时结束规则', 'section': 4, 'entity_id': {'ref': 'template:player'}}, mounts)

    def test_trigger_off_closes_the_objects_own_trigger(self):
        value = game()
        value['behaviors'][0]['on_enter'] = [{'trigger_off': 'self'}]
        _, source = self.expand(value)
        code = next((source / 'logic' / 'rules').glob('coin-*-enter.py')).read_text(encoding='utf-8')
        self.assertIn('激活关闭碰撞触发器(self.game, 目标实体=self.owner_entity, 触发器序号=1, 是否激活=False)', code)


class ScreenTests(unittest.TestCase):
    def test_countdown_label_counts_on_the_screen(self):
        import ast
        import game_rules

        ast.parse(Path(game_rules.__file__).read_text(encoding='utf-8'), feature_version=(3, 11))
        code, _ = screen_script([{'name': '时间', 'text': '剩余 {left} 秒', 'size': [300, 60], 'countdown': 60}], {}, {})
        self.assertIn('labels["时间"].text = "剩余 " .. 60 .. " 秒"', code)
        self.assertIn('function OnUpdate(deltaTime)', code)
        self.assertIn('script:EnableUpdate(true)', code)
        self.assertIn('math.ceil(60 - elapsed - 1e-6)', code)

    def test_labels_follow_signal_fields(self):
        code, templates = screen_script([
            {'name': '进度', 'text': '金币 {score}', 'size': [300, 60], 'anchor': 'top-left', 'offset_px': [20, -20],
             'font_size': 32, 'on': 'score_changed', 'cases': [{'field': 'score', '>=': 5, 'text': '满了'}]},
            {'name': '标题', 'text': '收集金币', 'size': [300, 60]},
        ], {'score_changed': SIGNAL}, {'score': 0})
        self.assertEqual(templates, [{'name': 'Label1', 'kind': 'text', 'size': [300, 60]},
                                     {'name': 'Label2', 'kind': 'text', 'size': [300, 60]}])
        self.assertIn('labels["进度"].text = "金币 0"', code)
        self.assertIn('local values = {["viewer"] = params[4], ["score"] = params[5]}', code)
        self.assertIn('if values["score"] >= 5 then', code)
        self.assertIn('"金币 " .. tostring(values["score"])', code)
        self.assertIn('place(SCREEN.Label1, "进度", 0, 1, 20, -20, 300, 60)', code)
        self.assertIn('script:UnregisterServerSignalHandler("score_changed")', code)

    def test_labels_use_the_first_matching_case_before_any_signal_arrives(self):
        label = {'name': '路标', 'text': '还没出发', 'size': [300, 60], 'on': 'score_changed',
                 'cases': [{'field': 'score', '>=': 2, 'text': '带着 {score} 颗去交货'},
                           {'field': 'score', '>': 0, 'text': '再找一颗'}]}
        for score, text in [(0, '还没出发'), (1, '再找一颗'), (3, '带着 3 颗去交货')]:
            code, _ = screen_script([label], {'score_changed': SIGNAL}, {'score': score})
            self.assertIn(f'labels["路标"].text = "{text}"', code)
        code, _ = screen_script([label | {'waiting': '同步中'}], {'score_changed': SIGNAL}, {'score': 3})
        self.assertIn('labels["路标"].text = "同步中"', code)
        for bad in [{'waiting': True}, {'text': None}, {'cases': {}}, {'cases': [{'field': 'score', '>': True, 'text': '走'}]}]:
            with self.assertRaises(RuleError):
                screen_script([label | bad], {'score_changed': SIGNAL}, {})

    def test_labels_are_made_once_the_screen_has_started(self):
        # The client gives no controls during OnInit; every playable script creates them in OnStart.
        code, _ = screen_script([{'name': '标题', 'text': '收集金币', 'size': [300, 60]}], {}, {})
        made = code.index('labels["标题"] = place(')
        self.assertNotIn('OnInit', code)
        self.assertLess(code.index('function OnStart()'), made)

    def test_changing_text_needs_a_signal(self):
        with self.assertRaisesRegex(RuleError, '须写 on'):
            screen_script([{'name': 'a', 'text': '{score}', 'size': [1, 1]}], {}, {})


@unittest.skipUnless(__import__('capabilities').doctor()['node'], 'native production needs Node')
class ProduceTests(unittest.TestCase):
    def test_description_produces_one_level_with_graphs_mounted(self):
        from production_core import produce

        tmp = Path(tempfile.mkdtemp())
        write_json(tmp / 'models.json', COIN)
        write_json(tmp / 'game.json', game())
        report = produce(tmp / 'game.json', tmp / 'out')
        self.assertEqual(report['output_directory'], str((tmp / 'out' / 'level').resolve()))
        self.assertTrue((tmp / 'out' / 'level' / 'level.gil').is_file())
        evidence = report['evidence']
        for name in ('native_apply', 'graphs', 'mounts', 'protocol_native', 'native_audit', 'client_check', 'client_startup'):
            self.assertEqual(evidence[name]['status'], 'passed', name)
        self.assertEqual(evidence['mounts']['count'], 2)
        placement = read_json(tmp / 'out' / 'level' / 'scene' / 'level-placement.json')
        self.assertIn('goal', {row['key'] for row in placement['objects']})
        self.assertIn('gate', {row['key'] for row in placement['objects']})
        # Like editor-made levels, each placement of an element lists the element's graphs too.
        from level_inventory import container, entity_graph_ids, fields, unique, vals

        _, root = container((tmp / 'out' / 'level' / 'level.gil').read_bytes())
        graphs = {unique(fields(e), 1, 0): set(entity_graph_ids(e, 4)) for e in vals(fields(unique(root, 4)), 1)}
        placed = [(unique(fields(unique(fields(e), 2)), 1, 0), set(entity_graph_ids(e, 5)))
                  for e in vals(fields(unique(root, 5)), 1) if isinstance(unique(fields(e), 2), bytes)]
        coins = [ids for template, ids in placed if graphs.get(template)]
        self.assertTrue(coins)
        self.assertTrue(all(ids == graphs[t] for t, ids in placed if graphs.get(t)))

    def test_a_screen_that_fails_to_start_is_not_delivered(self):
        from production_core import produce

        tmp = Path(tempfile.mkdtemp())
        write_json(tmp / 'models.json', COIN)
        (tmp / 'screen.lua').write_text(
            'function OnInit()\n'
            '  assert(game.InstantiateClientUIControl(SCREEN.Tip, script.object))\n'
            'end\n', encoding='utf-8')
        ui = {'script': 'screen.lua', 'templates': [{'name': 'Tip', 'kind': 'text', 'size': [200, 80]}],
              'templates_as': 'SCREEN'}
        write_json(tmp / 'game.json', game(ui=ui))
        with self.assertRaisesRegex(ValueError, '客户端 Lua 启动时出错：.*第 2 行'):
            produce(tmp / 'game.json', tmp / 'out')
        self.assertFalse((tmp / 'out').exists())  # the same folder can be used again after the fix

    def test_screen_components_keep_their_own_state_in_the_level(self):
        from client_simulator import check_startup
        from production_core import produce

        tmp = Path(tempfile.mkdtemp())
        write_json(tmp / 'models.json', COIN)
        (tmp / 'screen.lua').write_text(
            'function OnStart()\n'
            '  print("taps " .. COMPONENTS.taps.trigger() .. " " .. COMPONENTS.taps.trigger())\n'
            '  print("bonus " .. COMPONENTS.bonus.trigger())\n'
            'end\n', encoding='utf-8')
        ui = {'script': 'screen.lua', 'templates': [{'name': 'Tap', 'kind': 'area', 'size': [200, 80]}],
              'components': {'defaults': {'counter@1': {'step': 2}},
                             'instances': {'taps': {'type': 'counter@1'},
                                           'bonus': {'type': 'counter@1', 'overrides': {'initial': 10}}}}}
        write_json(tmp / 'game.json', game(ui=ui))
        produce(tmp / 'game.json', tmp / 'out')
        level = tmp / 'out' / 'level' / 'level.gil'
        startup = check_startup(level)
        self.assertEqual(startup['status'], 'passed', startup['diagnostics'])
        self.assertEqual(startup['logs'], ['taps 2 4', 'bonus 12'])
        description = read_json(tmp / 'out' / 'source' / 'game.json')
        self.assertEqual(description['ui']['script'], 'ui/screen.lua')
        # The delivered play.json binds this level and its component map, so playtest review can read instances.
        from joint_simulator import script_from_gil
        from miliastra.client.component_review import verify_map

        play = read_json(tmp / 'out' / 'level' / 'play.json')
        code, _ = script_from_gil(level.read_bytes(), play['scripts'][0]['mapping'])
        self.assertEqual(sorted(play['component_map']['instances']), ['bonus', 'taps'])
        verify_map(play['component_map'], play['gil']['sha256'], code)

        # A replay edit belongs to the new version, never to the original draft.
        from game_update import update

        write_json(tmp / 'edits.json', {'base_script_sha256': 'stale', 'edits': {'taps': {'set': {'step': 3}}}})
        with self.assertRaisesRegex(ValueError, '另一版界面脚本'):
            update(tmp / 'game.json', tmp / 'out', tmp / 'v2', review=tmp / 'edits.json')
        write_json(tmp / 'edits.json', {'base_script_sha256': play['component_map']['script_sha256'],
                                        'edits': {'taps': {'set': {'step': 3}}}})
        report = update(tmp / 'game.json', tmp / 'out', tmp / 'v2', review=tmp / 'edits.json')
        self.assertEqual(report['review_applied'], ['组件参数 taps'])
        self.assertNotIn('overrides', read_json(tmp / 'game.json')['ui']['components']['instances']['taps'])
        self.assertEqual(read_json(tmp / 'v2/source/game.json')['ui']['components']['instances']['taps']['overrides'], {'step': 3})
        self.assertEqual(report['changes'], ['更新界面脚本 screen-components.lua'])
        again = check_startup(tmp / 'v2' / 'level' / 'level.gil')
        self.assertEqual(again['logs'], ['taps 3 6', 'bonus 12'])
        self.assertEqual(read_json(tmp / 'v2' / 'level' / 'play.json')['component_map']['instances']['taps']
                         ['parameters']['step']['value'], 3)
        # The delivered source/ is where the creator edits next; the update still sees what changed.
        screen = tmp / 'v2' / 'source' / 'ui' / 'screen.lua'
        screen.write_text(screen.read_text(encoding='utf-8').replace('"bonus "', '"extra "'), encoding='utf-8')
        update(tmp / 'v2' / 'source' / 'game.json', tmp / 'v2', tmp / 'v3')
        self.assertEqual(check_startup(tmp / 'v3' / 'level' / 'level.gil')['logs'], ['taps 3 6', 'extra 12'])

    def test_components_need_a_screen_script(self):
        with self.assertRaisesRegex(ValueError, 'ui.components 配合 ui.script'):
            expand_into(game(ui={'labels': [], 'components': {'instances': {}}}))


def expand_into(value):
    tmp = Path(tempfile.mkdtemp())
    write_json(tmp / 'models.json', COIN)
    write_json(tmp / 'game.json', value)
    return expand(tmp / 'game.json', tmp / 'source')


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(__import__('capabilities').doctor()['node'], 'native production needs Node')
class UpdateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from production_core import produce

        cls.tmp = Path(tempfile.mkdtemp())
        write_json(cls.tmp / 'models.json', COIN)
        write_json(cls.tmp / 'game.json', game())
        produce(cls.tmp / 'game.json', cls.tmp / 'first')

    def changed(self, edit):
        value = read_json(self.tmp / 'first' / 'source' / 'game.json')
        edit(value)
        path = self.tmp / f'changed-{len(list(self.tmp.iterdir()))}.json'
        write_json(path, value)
        # The normalized description points at copies inside the previous source/.
        for name in ('models',):
            target = self.tmp / name
            if not target.exists():
                import shutil
                shutil.copytree(self.tmp / 'first' / 'source' / name, target)
        return path

    def test_changes_go_into_the_existing_level(self):
        from game_update import update
        from level_inventory import inspect_file
        from miliastra.native.bindings import _identities

        def edit(value):
            objects = value['scene']['objects']
            next(o for o in objects if o['key'] == 'gate')['scale'] = [6, 3, 0.4]
            objects.append({'key': 'coin2', 'name': '金币', 'model': 'coin', 'position_m': [0, 0, 6]})
            objects.append({'key': 'bridge', 'name': '桥', 'shape': 'cube', 'position_m': [0, 0.2, 9], 'scale': [3, 0.4, 2]})
            value['behaviors'][0]['on_enter'][0] = {'add': 'score', 'by': 2}
            value['ui']['labels'][0]['text'] = '分数 {score}'
        out = self.tmp / 'second'
        report = update(self.changed(edit), self.tmp / 'first', out)
        self.assertEqual(report['changes'], ['新增物件 bridge、coin2', '调整物件 gate', '更新逻辑 coin进入规则',
                                             '更新界面脚本 screen.lua'])
        before = (self.tmp / 'first' / 'level' / 'level.gil').read_bytes()
        after = (out / 'level' / 'level.gil').read_bytes()
        old = {(k, i) for _, k, i in _identities(before)}
        new = {(k, i) for _, k, i in _identities(after)}
        self.assertTrue(old <= new)
        self.assertEqual(len(new - old), 2)
        graphs = {g['name']: g['id'] for g in inspect_file(out / 'level' / 'level.gil')['graphs']}
        first = {g['name']: g['id'] for g in inspect_file(self.tmp / 'first' / 'level' / 'level.gil')['graphs']}
        self.assertEqual(graphs, first)  # replaced in place, same IDs
        self.assertIn(b'\xe5\x88\x86\xe6\x95\xb0 ', after)  # '分数 ' in the new screen script
        self.assertTrue((out / 'level' / 'scene' / 'preview.html').is_file())

    def test_unsupported_changes_are_named_and_nothing_is_written(self):
        from game_update import UpdateRefused, update

        def edit(value):
            value['scene']['objects'] = [o for o in value['scene']['objects'] if o['key'] != 'coin1']
            value['signals'][0]['fields'].append({'name': 'lives', 'type': 'integer'})
            value['players']['variables'].append({'name': 'lives', 'type': 'integer', 'default': 3})
        out = self.tmp / 'refused'
        with self.assertRaisesRegex(UpdateRefused, '改了信号'):
            update(self.changed(edit), self.tmp / 'first', out)
        self.assertFalse(out.exists())


class ReadTests(unittest.TestCase):
    """A level made anywhere is read back into a description and changed like a generated one."""

    @classmethod
    def setUpClass(cls):
        from game_read import read
        from production_core import produce

        cls.tmp = Path(tempfile.mkdtemp())
        write_json(cls.tmp / 'models.json', COIN)
        write_json(cls.tmp / 'game.json', game())
        produce(cls.tmp / 'game.json', cls.tmp / 'made')
        cls.report = read(cls.tmp / 'made' / 'level' / 'level.gil', cls.tmp / 'read', name='读回')
        cls.description = read_json(cls.tmp / 'read' / 'source' / 'game.json')

    def test_elements_objects_variables_and_graphs_are_named(self):
        existing = self.description['existing']
        self.assertIn('金币', [e['name'] for e in existing['elements']])
        self.assertTrue(all(e.get('trigger') for e in existing['elements']))
        self.assertEqual({'element': '金币', 'position_m': [8.0, 0.0, 0.0]},
                         {k: next(o for o in existing['objects'] if o['position_m'][0] == 8.0)[k]
                          for k in ('element', 'position_m')})
        self.assertIn('coin进入规则', [g['name'] for g in existing['graphs']])
        self.assertEqual(['score', '信号序号'], [v['name'] for v in self.description['players']['variables']])
        self.assertTrue((self.tmp / 'read' / 'level' / 'protocol-graph-resources').is_dir())
        self.assertIn('score_changed', (self.tmp / 'read' / 'README.md').read_text(encoding='utf-8'))

    def test_moves_new_objects_and_rules_go_into_the_level(self):
        from game_read import read
        from game_update import update

        value = json.loads(json.dumps(self.description))
        coin = next(o for o in value['existing']['objects'] if o['position_m'][0] == 8.0)
        coin['position_m'] = [9.0, 0.0, 0.0]
        value['scene']['objects'] = [{'key': 'extra', 'name': '新金币', 'model': '金币', 'position_m': [0, 0, 5]},
                                     {'key': 'step', 'name': '台阶', 'shape': 'cube', 'position_m': [3, 0, 3], 'scale': [1, 1, 1]}]
        value['players']['variables'].append({'name': 'bonus', 'type': 'integer'})
        value['behaviors'] = [{'element': '金币', 'on_enter': [{'add': 'bonus'}]}]
        write_json(self.tmp / 'changed.json', value)
        report = update(self.tmp / 'changed.json', self.tmp / 'read', self.tmp / 'changed')
        self.assertEqual('passed', report['status'])
        again = read(self.tmp / 'changed' / 'level' / 'level.gil', self.tmp / 'again')
        self.assertEqual(again['objects'], self.report['objects'] + 2)
        back = read_json(self.tmp / 'again' / 'source' / 'game.json')
        self.assertIn([9.0, 0.0, 0.0], [o['position_m'] for o in back['existing']['objects']])
        self.assertIn('金币进入规则', [g['name'] for g in back['existing']['graphs']])
        self.assertIn('bonus', [v['name'] for v in back['players']['variables']])

    def test_graphs_come_back_as_code_and_changes_go_into_the_level(self):
        from game_read import read
        from game_update import UpdateRefused, update

        made = self.tmp / 'made' / 'level' / 'level.gil'
        read(made, self.tmp / 'graphs')
        description = self.tmp / 'graphs' / 'source' / 'game.json'
        row = next(g for g in read_json(description)['existing']['graphs'] if g['name'] == 'coin进入规则')
        code = self.tmp / 'graphs' / 'source' / row['source']
        original = code.read_text(encoding='utf-8')
        self.assertIn('变量名="score"', original)
        self.assertIn(' + 1', original)
        code.write_text(original.replace(' + 1', ' + 5', 1), encoding='utf-8')
        report = update(description, self.tmp / 'graphs', self.tmp / 'five')
        self.assertEqual(['改已有节点图 coin进入规则'], report['changes'])
        self.assertEqual(['edit_graph'], report['native_operations'])
        # The same file goes on working against the new result, and undoing the edit gives back the first level.
        code.write_text(original, encoding='utf-8')
        update(description, self.tmp / 'five', self.tmp / 'one')
        self.assertEqual(made.read_bytes(), (self.tmp / 'one' / 'level' / 'level.gil').read_bytes())
        # A graph changed in the editor since is not overwritten with old code.
        code.write_text(original.replace(' + 1', ' + 7', 1), encoding='utf-8')
        with self.assertRaisesRegex(UpdateRefused, '重新读回'):
            update(description, self.tmp / 'graphs', self.tmp / 'seven', base=self.tmp / 'five' / 'level' / 'level.gil')
        code.write_text(original.replace('def ', 'def 1', 1), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '第 \\d+ 行'):
            update(description, self.tmp / 'graphs', self.tmp / 'broken')

    def test_existing_content_is_not_built_again_and_can_be_taken_out(self):
        from game_build import build
        from game_update import update

        write_json(self.tmp / 'fresh.json', self.description)
        with self.assertRaisesRegex(ValueError, 'game update'):
            build(self.tmp / 'fresh.json', self.tmp / 'fresh')
        value = json.loads(json.dumps(self.description))
        gone = value['existing']['objects'].pop()['key']
        write_json(self.tmp / 'removed.json', value)
        report = update(self.tmp / 'removed.json', self.tmp / 'read', self.tmp / 'removed')
        self.assertEqual([f'删掉物件 {gone}'], report['changes'])
        self.assertEqual([gone], [name.partition(':')[2] for name in set(read_json(self.tmp / 'read' / 'level' / 'bindings.json')['bindings'])
                                  - set(read_json(self.tmp / 'removed' / 'level' / 'bindings.json')['bindings'])])


class EntryTests(unittest.TestCase):
    def test_every_command_sits_in_one_group_of_the_overview(self):
        import qianxing

        _, choices = qianxing.command_parser()
        grouped = [name for _, rows in qianxing.GROUPS for name, _ in rows]
        self.assertEqual(sorted(grouped), sorted(choices))
        self.assertEqual(len(grouped), len(set(grouped)))

    def test_level_specs_with_the_earlier_schema_name_still_read(self):
        from level_authoring import SCHEMA, SCHEMAS

        self.assertEqual('miliastra-level-spec/v1', SCHEMA)
        self.assertIn('qianxing-level-spec/v1', SCHEMAS)

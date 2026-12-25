"""Levels that run here: made ones are played to both ends, and mistakes put into them on purpose are found."""
import shutil
import tempfile
import unittest
from pathlib import Path

from authoring_io import read_json, write_json
from game_play import checked_goals, play
from test_game_build import COIN, game

HEAD = '"""\ngraph_id: server_{0}\ngraph_name: {0}\ngraph_type: server\n"""\n'
BROKEN = {
    '从不停下': '''class 图:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity

    def on_实体创建时(self, 事件源实体, 事件源GUID):
        设置自定义变量(self.game, 目标实体=self.owner_entity, 变量名="圈数", 变量值=1, 是否触发事件=True)

    def on_自定义变量变化时(self, 事件源实体, 事件源GUID, 变量名, 变化前值, 变化后值: "整数"):
        下一圈: "整数" = 加法运算(self.game, 左值=变化后值, 右值=1)
        设置自定义变量(self.game, 目标实体=self.owner_entity, 变量名="圈数", 变量值=下一圈, 是否触发事件=True)

    def register_handlers(self):
        self.game.register_event_handler("实体创建时", self.on_实体创建时, owner=self.owner_entity)
        self.game.register_event_handler("自定义变量变化时", self.on_自定义变量变化时, owner=self.owner_entity)
''',
    '写错变量': '''class 图:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity

    def on_实体创建时(self, 事件源实体, 事件源GUID):
        设置自定义变量(self.game, 目标实体=self.owner_entity, 变量名="没有的变量", 变量值=1, 是否触发事件=False)

    def register_handlers(self):
        self.game.register_event_handler("实体创建时", self.on_实体创建时, owner=self.owner_entity)
''',
    '等不到': '''class 图:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity

    def on_定时器触发时(self, 事件源实体, 事件源GUID, 定时器名称, 定时器序列序号, 循环次数):
        设置自定义变量(self.game, 目标实体=self.owner_entity, 变量名="圈数", 变量值=0, 是否触发事件=False)

    def register_handlers(self):
        self.game.register_event_handler("定时器触发时", self.on_定时器触发时, owner=self.owner_entity)
''',
}


def made(root, value, files=()):
    from game_build import build

    write_json(root / 'models.json', COIN)
    write_json(root / 'game.json', value)
    for name, text in dict(files).items():
        (root / name).write_text(text, encoding='utf-8')
    return build(root / 'game.json', root / 'out')


def timed(needed):
    """The coin game with a clock: enough coins in time win, too few lose."""
    return game(behaviors=game()['behaviors'][:1], players={
        'variables': [{'name': 'score', 'type': 'integer'}, {'name': '圈数', 'type': 'integer'}],
        'timer': {'name': '倒计时', 'seconds': 40, 'on_end': [{'if': {'var': 'score', '>=': needed}, 'then': [{'finish': 'win'}], 'else': [{'finish': 'lose'}]}]}})


@unittest.skipUnless(__import__('capabilities').doctor()['node'], 'native production needs Node')
class PlayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_report_cannot_replace_a_level_or_goal_input(self):
        level = self.tmp / 'level/level.gil'
        level.parent.mkdir()
        shutil.copyfile(Path(__file__).parents[1] / 'samples/creator-demos/gil/entrance.gil', level)
        description = self.tmp / 'source/game.json'
        description.parent.mkdir()
        goals = self.tmp / 'goals.json'
        write_json(goals, {'win': {'variable': 'score', '>=': 1}})
        write_json(description, {'goals': read_json(goals)})
        alias = self.tmp / 'alias.json'
        alias.hardlink_to(level)
        for source, out, given in ((level, level, None), (level, alias, None), (level, goals, goals),
                                   (self.tmp, description, None), (self.tmp, level, None)):
            with self.subTest(out=out):
                original = out.read_bytes()
                with self.assertRaisesRegex(ValueError, '不能覆盖'):
                    play(source, out, goals=given)
                self.assertEqual(original, out.read_bytes())

    def test_goal_changes_alone_refresh_the_trial_without_changing_the_level(self):
        from game_update import update

        value = game(behaviors=[{'element': 'coin', 'trigger': game()['behaviors'][0]['trigger'],
                                 'on_enter': [{'add': 'score'}, {'destroy': 'self'}]}])
        del value['ui'], value['signals']
        made(self.tmp, value)
        previous = self.tmp / 'out'
        original = (previous / 'level/level.gil').read_bytes()
        for target in (1, 2, None):
            if target is None:
                del value['goals']
            else:
                value['goals'] = {'win': {'variable': 'score', '>=': target}}
            write_json(self.tmp / 'game.json', value)
            out = self.tmp / f'goal-{target}'
            report = update(self.tmp / 'game.json', previous, out)
            self.assertEqual(['更新试玩胜负条件'], report['changes'])
            self.assertEqual(original, (out / 'level/level.gil').read_bytes())
            self.assertEqual(value.get('goals'), read_json(out / 'source/game.json').get('goals'))
            trial = read_json(out / 'level/trial.json')
            self.assertEqual(value.get('goals', {}), trial['goals'])
            if target:
                self.assertTrue(trial['endings']['win']['reached'])
            self.assertNotIn('lost_ending', [row['kind'] for row in trial['problems']])
            previous = out

    def test_old_trials_without_goal_provenance_are_replayed(self):
        from game_play import played
        import hashlib

        level = self.tmp / 'level.gil'
        shutil.copyfile(Path(__file__).parents[1] / 'samples/creator-demos/gil/entrance.gil', level)
        stale = {'level_sha256': hashlib.sha256(level.read_bytes()).hexdigest(), 'goals': {'win': {'text': '旧目标'}}}
        write_json(self.tmp / 'trial.json', stale)
        with played(level, None, 3) as result:
            self.assertEqual({}, result()['goals'])

    def test_a_made_game_is_played_to_both_ends(self):
        report = made(self.tmp, timed(2))
        self.assertEqual(report['trial']['errors'], 0, report['trial'])
        trial = read_json(self.tmp / 'out' / 'level' / 'trial.json')
        self.assertTrue(trial['endings']['win']['reached'], trial)
        self.assertTrue(trial['endings']['lose']['reached'], trial)
        self.assertIn('waits', [row['manner'] for row in trial['plays'] if row['ending'] == 'lose'])
        steps = next(row for row in trial['plays'] if row['ending'] == 'win')['steps']
        self.assertTrue(any('金币' in step for step in steps), steps)

        # The same level in a scene written step by step.
        from joint_simulator import evaluate

        scene = {'schema': 2, 'clients': [], 'server': {'source': 'out/level/level.gil'}, 'steps': [
            {'op': 'walk', 'to': [8, 0, 0]}, {'op': 'tick', 'dt': 4},
            {'op': 'observe', 'entity': 'player:1', 'path': 'variable', 'variable': 'score', 'name': '第一枚'},
            {'op': 'walk', 'to': [-8, 0, 0]}, {'op': 'tick', 'dt': 40}],
            'assertions': [{'entity': 'level', 'path': 'ended', 'equals': True}, {'entity': 'player:1', 'path': 'result', 'equals': 'win'}]}
        result = evaluate(scene, self.tmp)
        self.assertEqual((result['status'], result['observations']), ('passed', {'第一枚': 1}), result.get('error'))
        scene['steps'][3]['to'] = [0, 0, 0]
        result = evaluate(scene, self.tmp)
        self.assertEqual((result['status'], result['diagnostics'][0]['actual']), ('failed', 'lose'))
        scene['steps'] = [{'op': 'option', 'entity': '草地', 'number': 1}]
        self.assertIn('选不到', evaluate(scene, self.tmp)['error'])

    def test_planted_mistakes_are_found(self):
        import asyncio
        import subprocess
        import sys
        from authoring_io import sha_file
        from miliastra.mcp.bridge import Bridge

        value = timed(5)
        value['players']['logic'] = [f'{name}.py' for name in BROKEN]
        report = made(self.tmp, value, {f'{name}.py': HEAD.format(name) + text for name, text in BROKEN.items()})
        trial = read_json(self.tmp / 'out' / 'level' / 'trial.json')
        found = {row['kind']: row for row in trial['problems']}
        self.assertFalse(trial['endings']['win']['reached'])
        self.assertIn('要和 4 比', trial['endings']['win']['why'])        # five coins wanted, two there
        self.assertTrue(trial['endings']['lose']['reached'])
        self.assertEqual((found['endless_events']['level'], found['endless_events']['where']), ('error', '从不停下'))
        self.assertEqual((found['failing_node']['level'], found['failing_node']['where']), ('warning', '写错变量'))
        self.assertIn('没有的变量', found['failing_node']['text'])
        self.assertEqual(found['silent_graph']['where'], '等不到')
        self.assertIn('没有节点启动定时器', found['silent_graph']['text'])
        self.assertEqual(report['trial']['errors'], 1)
        level = self.tmp / 'out/level/level.gil'
        cli = self.tmp / 'failed.json'
        process = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('qianxing.py')),
                                  'game', 'play', str(level), '--out', str(cli)], capture_output=True)
        self.assertEqual(process.returncode, 1, process.stderr)
        self.assertEqual(read_json(cli)['status'], 'failed')
        outputs = self.tmp / 'outputs'
        outputs.mkdir()
        response = asyncio.run(Bridge(self.tmp / 'out', outputs).call('simulate', {
            'spec': str(level), 'sha256': sha_file(level), 'output': 'failed-trial'}))
        self.assertEqual(response['status'], 'failed')
        saved = read_json(outputs / 'failed-trial/simulation.json')
        self.assertEqual(saved['status'], 'failed')
        self.assertIn('endless_events', [p['kind'] for p in saved['problems'] if p['level'] == 'error'])
        self.assertTrue(any(line.startswith('胜利：没有玩到') for line in report['trial']['found']))

    def test_a_change_answers_only_for_what_it_broke(self):
        from game_update import update

        value = timed(2)
        value['players']['logic'] = ['写错变量.py']
        made(self.tmp, value, {'写错变量.py': HEAD.format('写错变量') + BROKEN['写错变量']})
        value['scene']['objects'][0]['position_m'][1] -= .1
        write_json(self.tmp / 'game.json', value)
        first = update(self.tmp / 'game.json', self.tmp / 'out', self.tmp / 'second')['trial']
        self.assertEqual((first['errors'], first['warnings']), (0, 0), first)
        self.assertIn('改之前就有的问题 1 个，没有逐条列出', first['found'])

        value['behaviors'][0]['on_enter'] = [{'add': 'score', 'by': -1}]       # coins take away what they should give
        write_json(self.tmp / 'game.json', value)
        second = update(self.tmp / 'game.json', self.tmp / 'second', self.tmp / 'third')['trial']
        self.assertEqual(second['errors'], 1, second)
        self.assertTrue(any(line.startswith('错误：改之前能玩到胜利，现在玩不到') for line in second['found']), second)

    def test_a_script_game_is_won_and_lost_by_its_goals(self):
        script = '''local board, text, order, count
function OnStart()
    script.object.showCursor = true
    text = game.InstantiateClientUIControl(UI.Label, script.object); text.name = "Text"; text.text = "从小到大点"
    order, count = {2, 3, 1}, 0
    for k = 1, 3 do
        local b = game.InstantiateClientUIControl(UI.Hit, script.object)
        b.name = "B" .. k; b.anchoredPositionX = k * 200 - 400
        b:AddCursorEventListener(Enum.CursorEventType.CursorClick, function()
            if text.text == "赢啦" or text.text == "没点对" then return end
            count = count + 1
            text.text = order[k] ~= count and "没点对" or count == 3 and "赢啦" or "第" .. count
        end)
    end
    local again = game.InstantiateClientUIControl(UI.Hit, script.object)
    again.name = "Again"; again.anchoredPositionY = -300
    again:AddCursorEventListener(Enum.CursorEventType.CursorClick, function() count = 0; text.text = "从小到大点" end)
end
'''
        value = {'schema': 'miliastra-game/v1', 'name': '按顺序点', 'goals': {'win': {'text': '赢啦'}, 'lose': {'text': '没点对'}},
                 'ui': {'script': 'order.lua', 'templates_as': 'UI', 'fullscreen': True,
                        'templates': [{'name': 'Label', 'kind': 'text', 'size': [300, 80]}, {'name': 'Hit', 'kind': 'area', 'size': [120, 120]}]}}
        report = made(self.tmp, value, {'order.lua': script})
        trial = read_json(self.tmp / 'out' / 'level' / 'trial.json')
        self.assertTrue(trial['endings']['win']['reached'] and trial['endings']['lose']['reached'], trial)
        self.assertEqual(report['trial']['errors'], 0, trial)
        again = play(self.tmp / 'out', self.tmp / 'again.json', budget=10)
        self.assertTrue(again['endings']['win']['reached'])
        self.assertEqual(read_json(self.tmp / 'again.json')['found'], again['found'])

        # Without a pointer nobody can click, which the report says.
        shutil.rmtree(self.tmp / 'out')
        made(self.tmp, value, {'order.lua': script.replace('script.object.showCursor = true', '')})
        problem = read_json(self.tmp / 'out' / 'level' / 'trial.json')['problems'][0]
        self.assertEqual((problem['level'], problem['kind']), ('error', 'no_pointer'))
        self.assertIn('B1', problem['text'])

    def test_goals_are_checked(self):
        for goals, why in (({'draw': {'text': '平'}}, 'win 和 lose'), ({'win': {'text': '赢', 'variable': 'a'}}, '中的一个'),
                           ({'win': {'variable': '分数'}}, '比较'), ({'win': {'text': []}}, '一段或几段')):
            with self.assertRaisesRegex(ValueError, why):
                checked_goals(goals)
        self.assertEqual(checked_goals({'win': {'variable': '分数', '>=': 3}})['win']['>='], 3)


if __name__ == '__main__':
    unittest.main()

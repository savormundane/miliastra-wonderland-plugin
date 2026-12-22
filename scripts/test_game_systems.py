"""Enemies, skills, shops, choices, buttons, teams and skies: from one description into a level, and changed there later."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from authoring_io import read_json, write_json
from game_build import expand
from game_rules import CREATED, ENTER, Book, RuleError, World

BOX = lambda key, *position: {'key': key, 'name': key, 'parts': [
    {'name': key, 'shape': 'cube', 'position_m': [0, 0.5, 0], 'scale': [1, 1, 1], 'color': '#B08050'}]}
GAME = {
    'schema': 'miliastra-game/v1', 'name': '守住营地',
    'scene': {'models': {'schema': 1, 'elements': [BOX('camp'), BOX('stall'), BOX('arrow')]}, 'objects': [
        {'key': 'ground', 'name': '草地', 'shape': 'cube', 'position_m': [0, -0.25, 0], 'scale': [60, 0.5, 60]},
        {'key': 'camp0', 'name': '营地', 'model': 'camp', 'position_m': [20, 0, 0]},
        {'key': 'stall0', 'name': '摊位', 'model': 'stall', 'position_m': [0, 0, 6]}],
        'environment': {'sky': {'hour': 20, 'stars': True}, 'lights': [{'position_m': [0, 3, 0]}]}},
    'players': {'variables': [{'name': '击杀', 'type': 'integer'}], 'count': {'min': 1, 'max': 4}, 'class': {'health': 500, 'attack': 50},
                'skills': ['挥剑', {'skill': '射箭', 'slot': 2}]},
    'level': {'variables': [{'name': '营地血量', 'type': 'integer', 'default': 10}], 'ranking': 'high_first'},
    'economy': {'currencies': [{'key': '金币'}], 'items': [{'key': '药水', 'description': '回血'}],
                'shops': [{'key': '杂货', 'sell': [{'item': '药水', 'currency': '金币', 'price': 5}]}], 'start': {'金币': 10}},
    'statuses': [{'key': '减速', 'seconds': 3, 'effects': {'speed_percent': -30}}],
    'paths': [{'key': '进攻', 'points': [[-20, 0, 0], [0, 0, 0], [20, 0, 0]]}],
    'skills': [{'key': '挥剑', 'cooldown_seconds': 1, 'hit': {'coefficient': 1, 'radius_m': 4}},
               {'key': '射箭', 'cooldown_seconds': 3, 'shoot': 'arrow'}],
    'creatures': [{'key': '小兵', 'creature': '打手丘丘人', 'health': 80, 'attack': 10, 'idle': {'path': '进攻'},
                   'attacks': [{'coefficient': 1, 'range_m': 2}], 'placed': [{'position_m': [-20, 0, 0]}]}],
    'skies': [{'key': '清晨', 'hour': 6}],
    'behaviors': [
        {'element': 'camp', 'trigger': {'radius_m': 3, 'targets': ['creature']},
         'on_enter': [{'destroy': 'visitor'}, {'add': '营地血量', 'by': -1}]},
        {'element': 'stall', 'shop': '杂货', 'options': [{'text': '买东西', 'do': [{'open_shop': 'self'}]}]},
        {'element': 'arrow', 'projectile': {'velocity': [0, 0, 20]}, 'strike': {'damage': 30}},
        {'element': '小兵', 'on_defeated': [{'add': '击杀'}, {'give': '金币', 'amount': 2}]}],
    'rules': [{'when': {'every': 5}, 'do': [{'spawn': '小兵', 'at': [-20, 0, 0]}]},
              {'when': {'var': '营地血量', '<=': 0}, 'do': [{'finish': 'lose'}]},
              {'when': {'skill': '挥剑'}, 'do': [{'effect': '白色烟尘'}]}],
    'ui': {'hud': [{'name': '下一波', 'button': '下一波', 'anchor': 'bottom-right', 'offset_px': [-120, 80], 'do': [{'spawn': '小兵', 'at': [-20, 0, 0]}]}],
           'choices': [{'key': '奖励', 'title': '选一个', 'cards': [{'title': '金币', 'do': [{'give': '金币', 'amount': 5}]},
                                                               {'title': '回血', 'do': [{'heal': 100}]}]}]},
}


def code_of(actions, event=ENTER, **world):
    book = Book(World({'分数': 'integer'}, {}, {'门'}, **world))
    sheet = book.sheet('g', '规则', 'g')
    book.add(sheet, event, actions, 'do', player=event is ENTER, visitor='进入者实体' if event is ENTER else None)
    code = sheet.code('g')
    compile(code, 'rule.py', 'exec')
    return code


class RuleWritingTests(unittest.TestCase):
    def test_new_actions_become_nodes(self):
        code = code_of([{'give': '金币', 'amount': {'random': [3, 8]}}, {'status': '减速'}, {'choose': '奖励'}, {'if': {'item': '钥匙', '>=': 1}, 'then': [{'open_shop': 'self'}]}],
                       names={'currency': {'金币'}, 'item': {'钥匙'}, 'status': {'减速'}, 'card_selector': {'奖励': {'count': 2, 'seconds': 30}}})
        for part in ('native_id("currency:金币")', '获取随机整数(', 'native_id("status:减速")', 'native_id("card_selector:奖励")', 'native_id("item:钥匙")'):
            self.assertIn(part, code)

    def test_places_left_of_the_origin_are_built_from_three_numbers(self):
        self.assertIn('创建三维向量(self.game, X分量=-8.0, Y分量=0.0, Z分量=1.0)', code_of([{'teleport': [-8, 0, 1]}]))

    def test_a_level_rule_has_no_player_and_no_self(self):
        with self.assertRaises(RuleError):
            code_of([{'teleport': [0, 0, 0]}], CREATED)
        self.assertIn('获取在场玩家实体列表', code_of([{'each_player': [{'teleport': [0, 0, 0]}]}], CREATED))

    def test_names_that_are_not_there_are_named(self):
        with self.assertRaisesRegex(RuleError, "没有叫 '银币'.*金币"):
            code_of([{'give': '银币'}], names={'currency': {'金币'}})


class DescriptionTests(unittest.TestCase):
    def expand(self, edit=lambda value: None):
        value = copy.deepcopy(GAME)
        edit(value)
        tmp = Path(tempfile.mkdtemp())
        write_json(tmp / 'game.json', value)
        expand(tmp / 'game.json', tmp / 'source')
        return tmp / 'source'

    def test_each_section_becomes_operations_and_graphs(self):
        source = self.expand()
        kinds = [op['op'] for op in read_json(source / 'native.json')['operations']]
        for kind in ('native_unit_status', 'native_path', 'native_sky', 'add_point_light', 'native_skill', 'native_creature', 'place_creatures',
                     'economy_config', 'native_economy_binding', 'native_hud', 'native_card_selector', 'set_native_class', 'set_level_settings'):
            self.assertIn(kind, kinds)
        sheets = {p.name for p in (source / 'logic' / 'rules').iterdir()}
        self.assertLessEqual({'player.py', 'level.py', 'character.py'}, sheets)
        player = (source / 'logic' / 'rules' / 'player.py').read_text(encoding='utf-8')
        self.assertIn('native_id("control:下一波")', player)      # the button does what its do says
        self.assertIn('on_卡牌选择器完成时', player)

    def test_the_example_in_the_guide_is_a_working_description(self):
        guide = (Path(__file__).resolve().parents[1] / 'references/workflows/game-systems.md').read_text(encoding='utf-8')
        example = json.loads(guide.split('```json\n')[1].split('```')[0])
        example['scene']['models'] = {'schema': 1, 'elements': [BOX('camp'), BOX('arrow')]}
        self.expand(lambda value: (value.clear(), value.update(example)))

    def test_mistakes_name_the_place_and_what_there_is(self):
        def wrong(edit, message):
            with self.assertRaisesRegex(ValueError, message):
                self.expand(edit)
        wrong(lambda g: g['creatures'][0].update(creature='打手丘丘'), '打手丘丘')
        wrong(lambda g: g['players']['skills'].append('飞天'), 'skills 里没有 飞天')
        wrong(lambda g: g['skills'][0].update(effect='白色烟'), '白色烟尘')
        wrong(lambda g: g['behaviors'].append({'element': 'arrow', 'on_hit': []}), 'hurtbox')


@unittest.skipUnless(__import__('capabilities').doctor()['node'], 'native production needs Node')
class LevelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from game_build import build

        cls.tmp = Path(tempfile.mkdtemp())
        write_json(cls.tmp / 'game.json', GAME)
        cls.report = build(cls.tmp / 'game.json', cls.tmp / 'first')

    def ids(self, out):
        return {name: row['id'] for name, row in read_json(out / 'level' / 'bindings.json')['bindings'].items()}

    def record(self, out, section, ident):
        from level_inventory import container, fields, unique, vals
        from miliastra.native.core import get

        _, root = container((out / 'level' / 'level.gil').read_bytes())
        return next(row for row in vals(fields(unique(root, section)), 1) if get(row, 1, 0) == ident)

    def test_placed_units_hold_what_their_template_holds(self):
        """The editor keeps a full copy on every placed unit; a level that only fills the template runs without it."""
        from level_inventory import container, fields, unique, vals
        from miliastra.native.core import get
        from miliastra.native.scene import typed_record

        _, root = container((self.tmp / 'first' / 'level' / 'level.gil').read_bytes())
        templates = {get(row, 1, 0): row for row in vals(fields(unique(root, 4)), 1)}
        held = 0
        for unit in vals(fields(unique(root, 5)), 1):
            template = templates.get(get(get(unit, 2, default=b''), 1, 0))
            if template is None or get(get(unit, 2, default=b''), 2, 0, 0):
                continue
            for kind in (1, 3, 5, 12, 17, 19):     # variables, graphs, trigger, hit detection, options, hurtbox
                block = typed_record(template, 8, kind)
                if block is not None:
                    self.assertEqual(typed_record(unit, 7, kind), block)
                    held += 1
        self.assertGreater(held, 5)

    def test_numbers_and_prices_change_in_the_level_under_the_same_ids(self):
        from game_update import UpdateRefused, update

        value = copy.deepcopy(GAME)
        value['creatures'][0].update(health=200)
        value['economy']['shops'][0]['sell'][0]['price'] = 8
        value['skills'][0].update(cooldown_seconds=2, hit={'coefficient': 2, 'radius_m': 6})
        value['ui']['hud'][0]['offset_px'] = [-200, 90]
        value['ui']['choices'][0]['title'] = '挑一个奖励'
        value['level']['variables'][0]['default'] = 20
        value['statuses'].append({'key': '狂暴', 'seconds': 5, 'effects': {'attack_percent': 50}})
        write_json(self.tmp / 'changed.json', value)
        report = update(self.tmp / 'changed.json', self.tmp / 'first', self.tmp / 'second')
        said = '；'.join(report['changes'])
        for part in ('新增单位状态 狂暴', '改了造物 小兵', '改了商店 杂货', '改了技能 挥剑', '改了界面控件 下一波', '改了选择卡牌 奖励', '改了变量 关卡 的 营地血量'):
            self.assertIn(part, said)
        first, second = self.ids(self.tmp / 'first'), self.ids(self.tmp / 'second')
        self.assertEqual({k: second[k] for k in first}, first)
        self.assertEqual(set(second) - set(first), {'status:狂暴'})

        # Writing over something the creator has changed since is refused.
        value['creatures'][0].update(health=300)
        write_json(self.tmp / 'again.json', value)
        with self.assertRaisesRegex(UpdateRefused, '小兵'):
            update(self.tmp / 'again.json', self.tmp / 'first', self.tmp / 'third', base=self.tmp / 'second' / 'level' / 'level.gil')
        del value['statuses'][0]
        write_json(self.tmp / 'less.json', value)
        with self.assertRaisesRegex(UpdateRefused, '去掉了单位状态 减速'):
            update(self.tmp / 'less.json', self.tmp / 'first', self.tmp / 'fourth')

    def test_enemies_and_buttons_go_into_a_level_made_elsewhere(self):
        from game_read import read
        from game_update import update

        read(self.tmp / 'first' / 'level' / 'level.gil', self.tmp / 'read', name='别人的关卡')
        path = self.tmp / 'read' / 'source' / 'game.json'
        value = read_json(path)
        value['creatures'] = [{'key': '守卫', 'creature': '打手丘丘人', 'health': 60, 'idle': {'wander_m': 4}, 'placed': [{'position_m': [3, 0, 3]}]}]
        value['behaviors'] = [{'element': '守卫', 'on_defeated': [{'chance': 50, 'then': [{'heal': 20}]}]}]
        value['ui'] = {'hud': [{'name': '求救', 'button': '求救', 'do': [{'heal': 100}]}]}
        value['existing']['objects'][0]['color'] = '#FF0000'
        write_json(path.with_name('more.json'), value)
        report = update(path.with_name('more.json'), self.tmp / 'read', self.tmp / 'more')
        said = '；'.join(report['changes'])
        for part in ('新增造物 守卫', '新增界面控件 求救', '换颜色或材质'):
            self.assertIn(part, said)
        read(self.tmp / 'more' / 'level' / 'level.gil', self.tmp / 'again', name='改过的关卡')
        self.assertEqual(read_json(self.tmp / 'again' / 'source' / 'game.json')['existing']['objects'][0]['color'], '#FF0000')


class OlderSaveTests(unittest.TestCase):
    def test_a_variable_whose_type_is_only_in_its_default_is_sound(self):
        from level_authoring import integer, msg, text
        from miliastra.native.variables import audit

        raw = text(2, '开门') + integer(3, 4) + msg(4, integer(1, 4) + msg(14)) + integer(5, 1)
        row = {'section': 4, 'entity_id': 1, 'name': '开门', 'type_id': 4, 'group_field': 8, 'group_index': 0, 'index': 0,
               'raw': raw, 'descriptor': None, 'value': integer(1, 4) + msg(14)}
        self.assertEqual(audit({'custom_variables': {'records': [row], 'issues': [], 'unresolved': []}, 'structs': []}), ([], []))


if __name__ == '__main__':
    unittest.main()

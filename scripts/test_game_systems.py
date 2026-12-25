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
        report = update(self.tmp / 'less.json', self.tmp / 'first', self.tmp / 'fourth')
        self.assertIn('删掉状态 减速', report['changes'])
        self.assertNotIn('status:减速', self.ids(self.tmp / 'fourth'))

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


EFFECTS = {'effect': '黄色球形光晕', 'offset_m': [0, 1, 0]}
FULL = {
    'schema': 'miliastra-game/v1', 'name': '试验场',
    'scene': {'models': {'schema': 1, 'elements': [BOX(k) for k in ('crate', 'car', 'potion', 'sword', 'arrow')]}, 'objects': [
        {'key': 'ground', 'name': '地面', 'shape': 'cube', 'position_m': [0, -0.25, 0], 'scale': [60, 0.5, 60]},
        {'key': 'crate1', 'name': '木箱', 'model': 'crate', 'position_m': [5, 0, 5]},
        {'key': 'car1', 'name': '车', 'model': 'car', 'position_m': [0, 0, 10]},
        {'key': 'potion1', 'name': '药', 'model': 'potion', 'position_m': [3, 0, -3]}]},
    'cameras': [{'key': '背后', 'mode': 'over_shoulder'}, {'key': '俯视', 'mode': 'top_down', 'distance_m': 18}, {'key': '跟车', 'mode': 'object'}],
    'records': {'leaderboards': [{'key': '用时', 'shows': 'time'}, {'key': '总分'}], 'achievements': [{'key': '百箱斩', 'goal': 100, 'rarity': 'gold'}]},
    'players': {'variables': [{'name': '积分', 'type': 'integer'}], 'class': {'health': 300, 'camera': '背后'}, 'skills': ['三连斩', '连环拳', '重击', '瞄准']},
    'economy': {'currencies': [{'key': '金币'}],
                'items': [{'key': '药水', 'rarity': 'green', 'drop': 'potion', 'cooldown_seconds': 3, 'on_use': [{'heal': 100}]}],
                'equipment': [{'key': '铁剑', 'type': '武器', 'stats': {'attack': 20, 'speed_percent': 10}, 'drop': 'sword'}],
                'shops': [{'key': '铺子', 'sell': [{'item': '铁剑', 'currency': '金币', 'price': 5}]}], 'start': {'药水': 2}},
    'creatures': [{'key': '小兵', 'creature': '打手丘丘人', 'health': 80, 'loot': {'药水': 1}, 'placed': [{'position_m': [-10, 0, 0]}]}],
    'skills': [
        {'key': '三连斩', 'combo': {'weapon': 'sword'}, 'hit': {'coefficient': 1}, 'held': '单手剑01'},
        {'key': '连环拳', 'combo': {'weapon': 'fists', 'steps': [{'hit': {'damage': 10}}, {'hit': {'damage': 40, 'level': 'launch'}}]}},
        {'key': '重击', 'hold': {'longest_seconds': 5, 'charged': {'after_seconds': 1.5, 'hit': {'damage': 100, 'level': 'heavy'}}}, 'hit': {'damage': 30, 'level': 'none'}},
        {'key': '瞄准', 'aim': {'fov_deg': 40}, 'shoot': 'arrow'}],
    'behaviors': [
        {'element': 'crate', 'hurtbox': {'size_m': [1, 1, 1]}, 'health': 50, 'hit_effects': {'hit': '白色烟尘'}, 'trigger_source': {'size_m': [1, 1, 1]},
         'loot': {'铁剑': 1}, 'effects': [EFFECTS], 'sounds': [{'sound': 10024, 'active': False}], 'scan': {'range_m': [0, 12]}, 'cursor_box': {'size_m': [1, 1, 1]},
         'on_hit': [{'achieve': '百箱斩'}, {'sound_on': 'self'}, {'leaderboard': '总分', 'value': '积分'}]},
        {'element': 'car', 'camera': '跟车', 'options': [{'text': '坐上去', 'do': [{'camera': '跟车', 'on': 'car1'}]}, {'text': '下来', 'do': [{'camera': 'back'}]}]},
        {'element': 'arrow', 'projectile': {'velocity': [0, 0, 20]}, 'strike': {'damage': 30}}],
    'rules': [{'when': 'join', 'do': [{'if': {'achieved': '百箱斩'}, 'then': [{'camera': '俯视'}]}]},
              {'when': {'use': '药水'}, 'do': [{'effect': '白色烟尘', 'on': 'car1'}]}],
}


class WiderDescriptionTests(unittest.TestCase):
    def test_mistakes_with_cameras_records_gear_and_skills(self):
        def wrong(edit, message):
            value = copy.deepcopy(FULL)
            edit(value)
            tmp = Path(tempfile.mkdtemp())
            write_json(tmp / 'game.json', value)
            with self.assertRaisesRegex(ValueError, message):
                expand(tmp / 'game.json', tmp / 'source')
        wrong(lambda g: g['players']['class'].update(camera='跟车'), '跟着物件')
        wrong(lambda g: g['rules'][0]['do'].append({'camera': '跟车'}), '要写 on')
        wrong(lambda g: g['records'].update(score_groups=[{'key': '默认组', 'win': 10, 'lose': -5}]), '只能用一种')
        wrong(lambda g: g['economy']['items'][0].pop('on_use'), 'on_use')
        wrong(lambda g: g['creatures'][0].update(loot={'金币': 1}), 'loot')
        wrong(lambda g: g['skills'][0].update(hold=True), '只写一种')
        wrong(lambda g: g['skills'][1]['combo'].update(steps=[{'hit': {}}] * 4), '1–3')
        wrong(lambda g: g['skills'][2]['hold']['charged'].update(after_seconds=9), '不超过 5')


@unittest.skipUnless(__import__('capabilities').doctor()['node'], 'native production needs Node')
class WiderLevelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from game_build import build

        cls.tmp = Path(tempfile.mkdtemp())
        write_json(cls.tmp / 'game.json', FULL)
        build(cls.tmp / 'game.json', cls.tmp / 'first')

    def test_the_level_holds_every_part(self):
        from level_inventory import container, fields, unique, vals
        from miliastra.native.core import get
        from miliastra.native.scene import typed_record

        _, root = container((self.tmp / 'first' / 'level' / 'level.gil').read_bytes())
        self.assertLessEqual({'背后', '俯视', '跟车'}, {get(get(row, 2), 1).decode() for row in vals(fields(unique(root, 18)), 1)})
        kept = unique(root, 25)
        self.assertEqual([get(row, 4).decode() for row in vals(fields(get(kept, 4)), 3)], ['用时', '总分'])   # the empty example is gone
        self.assertEqual([get(row, 2).decode() for row in vals(fields(get(kept, 3)), 4)], ['百箱斩'])
        ids = {name: row['id'] for name, row in read_json(self.tmp / 'first' / 'level' / 'bindings.json')['bindings'].items()}
        templates = {get(row, 1, 0): row for row in vals(fields(unique(root, 4)), 1)}
        crate = templates[ids['template:crate']]
        for kind in (6, 23, 29, 39, 45):     # effects, trigger source, sounds, scan tags, cursor box
            self.assertIsNotNone(typed_record(crate, 8, kind), kind)
        self.assertIsNotNone(typed_record(templates[ids['template:car']], 8, 13))
        self.assertIsNotNone(typed_record(templates[ids['template:car']], 8, 6))     # a rule shows an effect on it
        self.assertEqual(get(templates[ids['template:potion']], 9, 0), 2)     # something to pick up

    def test_all_of_it_changes_in_place(self):
        from game_update import update

        value = copy.deepcopy(FULL)
        value['cameras'][1]['distance_m'] = 25
        value['records']['achievements'][0]['goal'] = 50
        value['economy']['equipment'][0]['stats']['attack'] = 35
        value['skills'][2]['hold']['charged']['after_seconds'] = 1
        value['skills'][1]['combo']['steps'].append({'hit': {'damage': 60}})
        write_json(self.tmp / 'changed.json', value)
        said = '；'.join(update(self.tmp / 'changed.json', self.tmp / 'first', self.tmp / 'second')['changes'])
        for part in ('改了镜头 俯视', '改了成就 百箱斩', '铁剑', '重击', '连环拳'):
            self.assertIn(part, said)


class PictureTests(unittest.TestCase):
    """Pictures of the interface: on the screen and as the face of a button, drawn with controls and changed in place."""

    def test_pictures_go_into_the_level_and_change_under_the_same_ids(self):
        from PIL import Image, ImageDraw
        from game_build import build
        from game_update import update
        from level_inventory import container, fields, unique, vals
        from miliastra.native.core import get

        tmp = Path(tempfile.mkdtemp())
        icon = Image.new('RGBA', (32, 32))
        ImageDraw.Draw(icon).ellipse((3, 3, 28, 28), fill=(200, 60, 40, 255))
        icon.save(tmp / 'icon.png')
        drawing = {'canvas': [200, 60], 'elements': [{'type': 'capsule', 'size': [200, 60], 'color': '#204060'}, {'type': 'text', 'size': [160, 40], 'text': '守住营地'}]}
        write_json(tmp / 'banner.json', drawing)
        game = {'schema': 'miliastra-game/v1', 'name': '画面', 'ui': {'hud': [
            {'name': '徽章', 'picture': 'icon.png', 'shapes': 4, 'size': [64, 64], 'anchor': 'top-left', 'offset_px': [80, -80]},
            {'name': '横幅', 'picture': 'banner.json', 'anchor': 'top', 'hidden': True},
            {'name': '开始', 'button': '开始', 'picture': 'icon.png', 'shapes': 4, 'size': [96, 96], 'do': [{'show_ui': '横幅'}, {'hide_ui': '徽章'}]}]}}
        write_json(tmp / 'game.json', game)
        build(tmp / 'game.json', tmp / 'first')

        def ids(out):
            return {name: row['id'] for name, row in read_json(tmp / out / 'level' / 'bindings.json')['bindings'].items() if name.startswith('control')}

        def members(out, group):
            _, root = container((tmp / out / 'level' / 'level.gil').read_bytes())
            record = next(row for row in vals(fields(unique(root, 9)), 502) if get(row, 501, 0) == group)
            return get(record, 503)

        first = ids('first')
        self.assertLessEqual({'control_group:徽章', 'control_group:横幅', 'control:开始'}, set(first))
        self.assertTrue(members('first', first['control_group:徽章']))
        made = tmp / 'first/source/pictures'
        self.assertEqual(len([p for p in made.glob('*.json') if p.with_suffix('.png').is_file()]), 3)   # each with a preview

        game['ui']['hud'][0]['offset_px'] = [120, -80]
        drawing['elements'][1]['text'] = '再来一局'
        write_json(tmp / 'banner.json', drawing)
        write_json(tmp / 'game.json', game)
        said = '；'.join(update(tmp / 'game.json', tmp / 'first', tmp / 'second')['changes'])
        self.assertIn('徽章', said)
        self.assertIn('横幅', said)
        self.assertNotIn('开始', said)
        self.assertEqual(ids('second'), first)

        for change, message in (({'shapes': 0}, 'shapes'), ({'picture': 'missing.png'}, 'missing')):
            write_json(tmp / 'wrong.json', {**game, 'ui': {'hud': [{**game['ui']['hud'][0], **change}]}})
            with self.assertRaisesRegex((ValueError, OSError), message):
                build(tmp / 'wrong.json', tmp / 'wrong')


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

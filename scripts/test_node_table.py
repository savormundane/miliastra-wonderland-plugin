"""The 7.3 node table: what it holds, what the audit reads from it and what Graph Code writes with it."""

from pathlib import Path
import tempfile
import unittest

from authoring_io import PLUGIN, write_json
from compiler_table import current_spelling, library
from level_authoring import integer, msg, text
from level_inventory import fields, vals
from miliastra.native import core
from node_build import build
from node_contracts import catalog
from node_table import enum_values, nodes, options, specialisations

BASE = PLUGIN / 'samples/creator-demos/gil/entrance.gil'


def locator(ident):
    return integer(1, 10001) + integer(2, 20000) + integer(3, 22000) + integer(5, ident)


def edge(source, kind):
    return msg(5, integer(1, source) + msg(2, integer(1, kind)) + msg(3, integer(1, kind)))


def pin(kind, index, vtype=None, value=None, link=b''):
    slot = integer(1, kind) + (integer(2, index) if index else b'')
    body = msg(1, slot) + msg(2, slot)
    if value is not None:
        body += msg(3, value)
    if vtype is not None:
        body += integer(4, vtype)
    return msg(4, body + link)


def node(ident, generic, *pins):
    return integer(1, ident) + msg(2, locator(generic)) + msg(3, locator(generic)) + b''.join(pins)


def level(nodes):
    return {
        'format': 'gil', 'composite_graphs': [], 'definitions': {}, 'structs': [], 'signals': [],
        'graphs': [{'raw': b'', 'kind': 'ordinary', 'id': 1073741825, 'name': 'G', 'nodes': nodes}],
        'mounts': [], 'entities': [], 'graph_library': [], 'storage_templates': [], 'resources': [],
        'custom_variables': {'records': [], 'issues': [], 'unresolved': []},
    }


GRAPH = '''"""
graph_id: {scope}_{name}
graph_name: {name}
graph_type: {scope}
graph_category: {category}
description: test
"""
from __future__ import annotations
from app.runtime.engine.graph_prelude_{scope} import *


class {name}:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity

    def on_{event}:
{body}
'''

SERVER = '''
        余: "整数" = 模运算(self.game, 被模数=7, 模数=3)
        if 余 > 0:
            修改玩家背景音乐(self.game, 目标实体=事件源实体, 背景音乐索引=1, 开始时间=0.0, 结束时间=1.0, 音量=100, 是否循环播放=True, 循环播放间隔=1.0, 播放速度=1.0, 是否允许渐入渐出=True)
        凭证: "玩家凭证" = 获取目标玩家凭证(self.game, 目标玩家=事件源实体)
        凭证列表: "玩家凭证列表" = 拼装列表(self.game, 凭证)
        请求玩家昵称(self.game, 玩家凭证列表=凭证列表, 昵称请求事件名称="昵称")
        return
'''
SKILL = '''
        自身 = 获取自身实体(self.game)
        总数: "整数" = 0
        for i in range(5):
            总数 = 总数 + 1
            if 总数 > 3:
                break
        种类 = 获取实体的类型(self.game, 目标实体=自身)
        是造物: "布尔值" = 枚举匹配(self.game, 枚举1=种类, 枚举2="造物")
        if 是造物:
            打断当前技能(self.game)
        玩家们: "实体列表" = 获取在场玩家实体列表(self.game)
        for 玩家 in 玩家们:
            清空指定实体的仇恨列表(self.game, 目标实体=玩家)
        match 总数:
            case 1:
                完成当前预瞄准(self.game)
            case 4:
                打断当前技能(self.game)
            case _:
                pass
        位置: "三维向量" = 获取实体位置(self.game, 实体=自身)
        特定位置打球形攻击盒(self.game, 目标阵营筛选="敌对阵营", 位置=位置, 旋转=(0.0, 90.0, 0.0), 伤害系数=1.5, 攻击盒为球体时的半径=2.5, 受击等级="轻受击")
        return
'''
FILTER = '''
        自身 = 获取自身实体(self.game)
        位置: "三维向量" = 获取实体位置(self.game, 实体=自身)
        长: "浮点数" = 三维向量模运算(self.game, 三维向量=位置)
        结果: "布尔值" = 是否大于(self.game, 左值=长, 右值=3.0)
        return 结果
'''


def source(name, scope, body, category=''):
    event = '实体创建时(self, 事件源实体, 事件源GUID)' if scope == 'server' else '节点图开始(self)'
    return GRAPH.format(name=name, scope=scope, category=category, event=event, body=body.strip('\n'))


class NodeTableTests(unittest.TestCase):
    def test_table_holds_the_game_nodes(self):
        table = nodes()
        self.assertEqual(len(table), 832)
        self.assertEqual(table[818]['zh'], '设置玩家镜头跟随实体')
        self.assertEqual([pin[:2] for pin in table[818]['in'][:2]], [['玩家实体', 'Ety'], ['跟随实体', 'Ety']])
        for ident, row in table.items():
            for side in ('in', 'out'):
                for pin in row.get(side, ()):
                    if pin[1].startswith('E<') and 'default' in options(pin) and not options(pin).get('hidden'):
                        self.assertIn(str(options(pin)['default']), {'0', *enum_values(pin[1])}, (ident, pin))

    def test_graph_code_offers_each_node_once_with_its_table_ports(self):
        rows = library()
        self.assertEqual(len({(row['scope'], row['call']) for row in rows}), len(rows))
        for row in rows:
            for side in ('in', 'out'):
                pins = nodes()[row['id']].get(side, ())
                for name, index in row['ports'][side].items():
                    self.assertFalse(options(pins[index]).get('hidden'), (row['id'], name))

    def test_generic_nodes_keep_one_kernel_for_each_type(self):
        for ident, row in nodes().items():
            kinds = [tuple(sorted(types.items())) for types in specialisations(ident).values()]
            self.assertEqual(len(kinds), len(set(kinds)), row['zh'])

    def test_lookup_answers_present_and_former_names(self):
        for query, name in (('取余运算', '取余运算'), ('模运算', '取余运算'), ('请求玩家昵称', '请求玩家昵称')):
            node, = catalog(query, 'server', 1)['nodes']
            self.assertEqual(node['name'], name)
        self.assertEqual(catalog('特定位置打球形攻击盒', 'client', 1)['nodes'][0]['graphs'], ['技能节点图'])

    def test_former_names_are_rewritten_in_place(self):
        code = 'a = 模运算(game, 被模数=1, 模数=2)\nb = "模运算"  # 模运算\n'
        self.assertEqual(current_spelling(code, 'server'), code.replace('a = 模运算(', 'a = 取余运算('))


class AuditTests(unittest.TestCase):
    def test_camera_follow_graph_passes_audit(self):
        # Same shape as a community 7.2 level: self entity follows an entity found by GUID
        # through a named camera template, then the camera is reset.
        camera = (integer(1, 5) + integer(2, 1) + msg(4, integer(1, 1) + msg(100, integer(1, 6)))
                  + msg(105, text(1, '物件镜头_1')))
        nodes = {
            1: node(1, 73),
            2: node(2, 75),
            3: node(3, 818, pin(2, 0, link=edge(4, 1)), pin(3, 0, 1, link=edge(1, 4)),
                    pin(3, 1, 1, link=edge(2, 4)), pin(3, 2, 6, camera)),
            4: node(4, 819, pin(3, 0, 1, link=edge(1, 4))),
        }
        report = core.audit_model(level(nodes), 'test')
        self.assertEqual((report['status'], report['issues'], report['unresolved']), ('passed', [], []))

    def test_initiate_attack_takes_the_ability_unit_owner(self):
        # Same shape as the official 7.3 template 据点防卫•奇术阵线: the attack's initiator and
        # the ability unit's owner both come from one entity. A tenth input is still unknown.
        def attack(*extra):
            return node(2, 303, pin(3, 0, 1, link=edge(1, 4)), pin(3, 7, 1, link=edge(1, 4)), *extra)
        report = core.audit_model(level({1: node(1, 73), 2: attack(pin(3, 8, 1, link=edge(1, 4)))}), 'test')
        self.assertEqual((report['status'], report['issues'], report['unresolved']), ('passed', [], []))
        report = core.audit_model(level({1: node(1, 73), 2: attack(pin(3, 9, 1, link=edge(1, 4)))}), 'test')
        self.assertEqual([i['port'] for i in report['issues']], [[3, 9]])

    def test_motion_device_event_graph_passes_audit(self):
        # When a player follows a control motion device: query the device the player follows,
        # make the player follow it again, then leave it.
        nodes = {
            1: node(1, 843, pin(2, 0, link=edge(2, 1))),
            2: node(2, 837, pin(2, 0, link=edge(4, 1)), pin(3, 0, 1, link=edge(1, 4)),
                    pin(3, 1, 1, link=edge(3, 4))),
            3: node(3, 841, pin(3, 0, 1, link=edge(1, 4))),
            4: node(4, 838, pin(3, 0, 1, link=edge(1, 4))),
        }
        report = core.audit_model(level(nodes), 'test')
        self.assertEqual((report['status'], report['issues'], report['unresolved']), ('passed', [], []))

    def test_port_types_are_checked(self):
        nodes = {
            1: node(1, 843, pin(2, 0, link=edge(2, 1))),
            2: node(2, 838, pin(3, 0, 6, text(1, 'x'))),
        }
        report = core.audit_model(level(nodes), 'test')
        self.assertEqual(report['status'], 'failed')


class WritingTests(unittest.TestCase):
    """Skill and filter graphs in the form the editor stores, the same in a module and in a level."""

    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory(prefix='节点 ')
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        for name, code in (('服务', source('服务', 'server', SERVER)),
                           ('技能', source('技能', 'client', SKILL, '技能节点图')),
                           ('过滤', source('过滤', 'client', FILTER, '布尔过滤器节点图'))):
            (cls.root / f'{name}.py').write_text(code, encoding='utf-8')
        write_json(cls.root / 'job.json', {
            'schema': 1, 'formats': ['gia', 'gil'], 'base_gil': str(BASE),
            'graphs': [{'source': f'{name}.py'} for name in ('服务', '技能', '过滤')]})
        build(cls.root / 'job.json', cls.root / 'out')
        cls.level = (cls.root / 'out/level.gil').read_bytes()
        cls.graphs = {graph['name']: graph for graph in core.model(cls.level)['graphs']}

    def nodes_of(self, name):
        return [(core.ref(core.get(raw, 2)), raw) for raw in self.graphs[name]['nodes'].values()]

    def test_level_and_module_hold_the_same_nodes(self):
        self.assertEqual(core.audit(self.level)['status'], 'passed')
        for path in (self.root / 'out/gia').glob('*.gia'):
            for graph in core.model(path.read_bytes())['graphs']:
                self.assertEqual(list(graph['nodes'].values()), list(self.graphs[graph['name']]['nodes'].values()))

    def test_skill_control_flow_uses_the_skill_nodes(self):
        found = dict(self.nodes_of('技能'))
        # Counted loop and its break, loop over entities, branch, enum comparison, sphere hit box.
        self.assertLessEqual({200079, 200080, 200055, 200264, 200005, 200111}, set(found))
        for ident, raw in found.items():
            self.assertEqual(core.get(core.get(raw, 2), 2, 0), 20002, nodes()[ident]['zh'])
            stored = [core.slot(pin) for pin in vals(fields(raw), 4)]
            self.assertEqual([index for kind, index in stored if kind == 3], list(range(len(nodes()[ident].get('in', ())))))
        labels, = [pin for pin in vals(fields(found[200264]), 4) if core.slot(pin) == (3, 1)]
        items = core.get(core.get(core.get(core.get(labels, 3), 110), 2), 109)
        self.assertEqual([core.get(core.get(item, 102), 1, 0) for item in vals(fields(items), 1)], [1, 4])

    def test_filter_holds_only_what_it_returns(self):
        found = [ident for ident, _ in self.nodes_of('过滤')]
        self.assertIn(200000, found)
        self.assertNotIn(200042, found)
        self.assertEqual({core.get(core.get(raw, 2), 2, 0) for _, raw in self.nodes_of('过滤')}, {20001})

    def test_server_nodes_new_in_73_and_former_names(self):
        self.assertLessEqual({208, 597}, {ident for ident, _ in self.nodes_of('服务')})

    def test_wrong_graph_kind_names_the_node(self):
        path = self.root / '误用.py'
        path.write_text(source('误用', 'client', """
        自身 = 获取自身实体(self.game)
        清空指定实体的仇恨列表(self.game, 目标实体=自身)
        return True
""", '布尔过滤器节点图'), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '清空指定实体的仇恨列表.*不能用在过滤器节点图里'):
            build(path, self.root / 'misuse')


if __name__ == '__main__':
    unittest.main()

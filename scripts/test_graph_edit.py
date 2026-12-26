"""Stored node graphs as Graph Code: reading them, changing them, and leaving the rest of the graph alone."""
from pathlib import Path
import textwrap
import unittest

from level_inventory import fields, vals
from miliastra.native.core import audit, get, model
from miliastra.native.graph_edit import apply_edit, edit
from miliastra.native.graph_file import read_variable, variable_bytes, with_version, write
from miliastra.native.graph_source import SourceError
from miliastra.native.graph_file import kind_of
from miliastra.native.graph_words import Words
from editor_levels import editor_level

PLUGIN = Path(__file__).resolve().parents[1]
ENTRANCE = PLUGIN / 'samples/creator-demos/gil/entrance.gil'


def kept_issues(test, before, after):
    """An edit may not add audit problems to a level the editor saved."""
    old = audit(before)['issues']
    test.assertFalse([issue for issue in audit(after)['issues'] if issue not in old])


class Level:
    def __init__(self, path, name=None):
        self.data = path.read_bytes()
        self.words = Words(model(self.data))
        self.record = next(graph for graph in self.words.contents['graphs']
                           if (graph['name'] == name if name else kind_of(graph) == 'server'))
        self.code = write(self.record, self.words)[0]

    def put(self, code):
        """The level with the edited graph, that graph, and the report."""
        data, report = apply_edit(self.data, self.words.contents, code)
        contents = model(data)
        return data, next(graph for graph in contents['graphs'] if graph['id'] == self.record['id']), Words(contents), report


def event(body, name='on_实体销毁时'):
    return f'\n    def {name}(self, 事件源实体: "实体", 事件源GUID: "GUID"):\n' + textwrap.indent(textwrap.dedent(body).strip('\n'), ' ' * 8) + '\n'


class RoundTripTests(unittest.TestCase):
    def test_text_without_an_edit_gives_back_the_same_bytes(self):
        for path in [*map(editor_level, ('small', 'structures', 'signals', 'variables', 'client')), ENTRANCE]:
            words = Words.read(path.read_bytes())
            for record in words.contents['graphs'] + words.contents['composite_graphs']:
                with self.subTest(path=path.name, graph=record['name']):
                    raw, report = edit(record, write(record, words)[0], words)
                    self.assertEqual(record['raw'], raw)
                    self.assertFalse(any(report.values()))

    def test_every_node_can_be_written_again_from_its_text(self):
        for path in (editor_level('structures'), ENTRANCE, editor_level('variables')):
            words = Words.read(path.read_bytes())
            for record in words.contents['graphs'] + words.contents['composite_graphs']:
                if record['name'] == '新建过滤器节点图':  # Holds nodes whose type nobody has chosen.
                    continue
                with self.subTest(path=path.name, graph=record['name']):
                    empty = {**record, 'raw': b''.join(raw for number, _, _, raw in fields(record['raw']) if number not in (3, 4, 7))}
                    # edit() reads its result again and compares every node with the text.
                    _, report = edit(empty, with_version(write(record, words)[0], empty), words)
                    self.assertEqual(len(record['nodes']), report['added'])

    def test_variables_keep_type_value_and_exposure(self):
        words = Words.read(editor_level('variables').read_bytes())
        count = 0
        for record in words.contents['graphs']:
            for raw in filter(None, vals(fields(record['raw']), 6)):
                variable = read_variable(raw, words)
                if 'Struct' in variable.type:
                    continue
                count += 1
                self.assertEqual(variable, read_variable(variable_bytes(variable, words), words))
        self.assertGreater(count, 10)


class EditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.level = Level(editor_level('signals'))

    def assert_kept(self, graph, but=()):
        for ident, raw in self.level.record['nodes'].items():
            if ident not in but:
                self.assertEqual(raw, graph['nodes'][ident])

    def test_new_steps_branches_and_loops(self):
        code = self.level.code + event('''
            # 倒着数
            总数 = 获取列表长度(self.game, 列表=[3, 5, 8])
            for 序号 in range(0, 总数 - 1):
                if 序号 >= 2:
                    break
                打印字符串(self.game, 字符串="还在数")
            match 总数:
                case 3:
                    self.流程_收尾()
                case 5 | 8:
                    打印字符串(self.game, 字符串="不会到")
                case _:
                    self.流程_收尾()
            设置节点图变量(self.game, 变量名="新变量", 变量值=(1.0, 0.0, 2.0), 是否触发事件=False)
        ''') + '''
    def 流程_收尾(self):
        打印字符串(self.game, 字符串="收尾")
'''
        data, graph, words, report = self.level.put(code)
        kept_issues(self, self.level.data, data)
        self.assert_kept(graph)
        self.assertEqual((0, 0), (report['changed'], report['removed']))
        again = write(graph, words)[0]
        for line in ('# 倒着数', 'break', 'case 5:', 'case _:', '获取列表长度(self.game, 列表=拼装列表(self.game, 3, 5, 8))', 'range(0, 长度 - 1)'):
            self.assertIn(line, again)
        self.assertEqual(1, again.count('打印字符串(self.game, 字符串="收尾")'))
        places = {(get(raw, 5, 5), get(raw, 6, 5)) for raw in graph['nodes'].values()}
        self.assertEqual(len(graph['nodes']), len(places))

    def test_a_changed_value_touches_one_node(self):
        _, graph, _, _ = self.level.put(self.level.code + event('打印字符串(self.game, 字符串="一")\n打印字符串(self.game, 字符串="二")'))
        level = Level.__new__(Level)
        level.data, _ = apply_edit(self.level.data, self.level.words.contents, self.level.code + event(
            '打印字符串(self.game, 字符串="一")\n打印字符串(self.game, 字符串="二")'))
        level.words = Words(model(level.data))
        level.record = next(g for g in level.words.contents['graphs'] if g['id'] == graph['id'])
        level.code = write(level.record, level.words)[0]
        _, changed, _, report = level.put(level.code.replace('"二"', '"三"'))
        self.assertEqual({'added': 0, 'changed': 1, 'removed': 0, 'variables': 0}, {k: report[k] for k in ('added', 'changed', 'removed', 'variables')})
        self.assertEqual(1, sum(changed['nodes'][ident] != raw for ident, raw in level.record['nodes'].items()))
        _, wrapped, _, report = level.put(level.code.replace(
            '        打印字符串(self.game, 字符串="二")', '        if 事件源实体 != 事件源实体:\n            打印字符串(self.game, 字符串="二")'))
        self.assertEqual((3, 1, 0), (report['added'], report['changed'], report['removed']))
        _, _, _, report = level.put(level.code.replace('        打印字符串(self.game, 字符串="一")\n', ''))
        self.assertEqual((0, 1, 1), (report['added'], report['changed'], report['removed']))

    def test_variables_can_be_added_and_changed(self):
        with_variables = Level(editor_level('variables'))
        code = with_variables.code.replace('GRAPH_VARIABLES = [\n', 'GRAPH_VARIABLES = [\n'
                                           '    GraphVariableConfig(name="新的", variable_type="字符串-整数字典", default_value={"甲": 1}, is_exposed=True),\n')
        data, graph, words, report = with_variables.put(code)
        self.assertEqual(1, report['variables'])
        added = read_variable(vals(fields(graph['raw']), 6)[0], words)
        self.assertEqual(('新的', 'D<Str,Int>', {'甲': 1}, True), (added.name, added.type, added.value, added.exposed))
        kept_issues(self, with_variables.data, data)

    def test_wrong_code_names_the_line(self):
        last = len(self.level.code.splitlines()) + 2
        for body, message in {
            '打印(self.game, 字符串="x")': '没有「打印」这个节点',
            '打印字符串(self.game, 文字="x")': '没有输入「文字」，可用：字符串',
            '打印字符串(self.game, 字符串=3)': '这里要字符串',
            '打印字符串(self.game, 字符串=事件源实体)': '给出的是实体',
            '打印字符串(self.game, 字符串=没有)': '还没有定义「没有」',
            '获取自定义变量(self.game, 目标实体=事件源实体, 变量名="x")': '类型没法确定',
            '获取自定义变量(self.game, 目标实体=事件源实体, 变量名="x", 类型=None)': '还没有选定类型',
            '发送信号(self.game, 信号名="没有")': '关卡里没有信号「没有」',
            'while True:\n    pass': '不能用「while」',
        }.items():
            with self.subTest(body=body), self.assertRaisesRegex(SourceError, message) as caught:
                self.level.put(self.level.code + event(body))
            self.assertGreater(caught.exception.line, last)

    def test_a_name_may_take_another_value_in_a_branch(self):
        data, graph, words, _ = self.level.put(self.level.code + event('''
            名次 = "1"
            if 事件源实体 == 事件源实体:
                名次 = "2"
            打印字符串(self.game, 字符串=名次)
        '''))
        kept_issues(self, self.level.data, data)
        self.assertIn('设置局部变量(', write(graph, words)[0])

    def test_a_file_belongs_to_the_graph_it_was_read_from(self):
        data, _ = apply_edit(self.level.data, self.level.words.contents, self.level.code + event('打印字符串(self.game, 字符串="x")'))
        with self.assertRaisesRegex(SourceError, '又改过'):
            apply_edit(data, model(data), self.level.code)
        with self.assertRaisesRegex(SourceError, 'graph_name'):
            self.level.put(self.level.code.replace('graph_name: ', 'graph_name: 改'))
        with self.assertRaisesRegex(SourceError, '没有编号'):
            self.level.put(self.level.code.replace(f"graph_id: {self.level.record['id']}", 'graph_id: 5'))


class DeclaredNodeTests(unittest.TestCase):
    def test_structures(self):
        level = Level(editor_level('structures'))
        name, members = next((words_name, ident) for ident, words_name in level.words.structs.items()
                             if words_name in level.words.struct_ids and any(
                                 level.words.declaration_kind(k) == 1004 and level.words.subject(k) == ident for k in level.words.definitions))
        data, graph, words, report = level.put(level.code + event(f'''
            数据: "结构体:{name}" = 获取自定义变量(self.game, 目标实体=事件源实体, 变量名="数据")
            全部: "结构体列表:{name}" = 获取自定义变量(self.game, 目标实体=事件源实体, 变量名="全部")
            设置自定义变量(self.game, 目标实体=事件源实体, 变量名="数据", 变量值=全部[0], 是否触发事件=False)
            设置自定义变量(self.game, 目标实体=事件源实体, 变量名="备份", 变量值=数据, 是否触发事件=False)
        '''))
        before = audit(level.data)
        self.assertFalse([issue for issue in audit(data)['issues'] if issue not in before['issues']])
        # The graph lists each kind of node that takes a structure once, and every such node repeats the entry's key.
        listed = {get(item, 1) for item in vals(fields(graph['raw']), 7)}
        used = {get(raw, 10) for raw in graph['nodes'].values()} - {None}
        self.assertTrue(used <= listed)
        self.assertGreaterEqual(len(used), 4)
        self.assertIn(f'"结构体列表:{name}"', write(graph, words)[0])

    def test_signals(self):
        level = Level(editor_level('signals'))
        kinds = {level.words.declaration_kind(ident): ident for ident in level.words.definitions}
        name = level.words.subject(kinds[1001])
        data, graph, words, report = level.put(level.code + f'''
    @监听信号("{name}")
    def on_收到信号(self, 信号来源实体: "实体"):
        发送信号(self.game, 信号名="{name}")
''')
        kept_issues(self, level.data, data)
        again = write(graph, words)[0]
        self.assertIn(f'@监听信号("{name}")', again)
        self.assertIn(f'发送信号(self.game, 信号名="{name}"', again)


if __name__ == '__main__':
    unittest.main()

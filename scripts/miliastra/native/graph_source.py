"""Reads Graph Code into plain nodes, against the signals, structures and composites of the file it belongs to."""
import ast
from dataclasses import dataclass, field
import difflib
import io
import re
import tokenize

from graph_language import assembly, fill_ins, former_ports, identifier, spellings
from miliastra.native.graph_frame import ENTRY, EXIT, INPUTS, OUTPUT, frame_row, role
from miliastra.native.graph_ir import CLASSES, Constant, Link, Node, base
from miliastra.native.graph_sugar import LOOKUPS, plain_calls
from miliastra.native.graph_text import (BRANCH, BREAKS, WAYS, OPERATORS, RANGES, RETURNS, SWITCH, WALKS, automatic, flow_node, visible)
from miliastra.native.graph_types import Typed, generic_names, infer, literal_type, stored_value
from miliastra.native.graph_words import (COMPOSITE, KINDS, LISTEN, MODIFY, PACK, SEND, SEND_SCRIPT, SIGNALS, UNPACK)
from node_table import enum_values, fill, nodes, option_number, options, plain

CATEGORIES = {'server': 20000, 'filter': 20001, 'skill': 20002, 'creation_skill': 20002, 'creation_decision': 20007,
              'creation_status': 20007}
NO_NODE = {
    ast.IfExp: '「a if 条件 else b」要先存成变量：写成 x = a if 条件 else b，再用 x。',
    ast.Slice: '列表不能切片。请用 range 循环按序号取值。',
    ast.JoinedStr: '不能用 f 字符串。文字里带数值请分开显示，或者用 str(数值)。',
    (ast.ListComp, ast.GeneratorExp, ast.DictComp, ast.SetComp): '不能用推导式。请用 for 循环一项一项放进列表。',
}
GRAPH_NAMES = {'server': '服务器节点图', 'skill': '技能节点图', 'filter': '过滤器节点图', 'creation_skill': '造物技能节点图',
               'creation_decision': '造物状态决策节点图', 'creation_status': '造物状态节点图'}
SIGNS = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/', ast.Eq: '==', ast.Gt: '>', ast.GtE: '>=', ast.Lt: '<',
         ast.LtE: '<=', ast.And: 'and', ast.Or: 'or'}
DECLARED_CALLS = {'发送信号': SEND, '向服务器节点图发送信号': SEND, '发送客户端脚本信号': SEND_SCRIPT, '拼装结构体': PACK,
                  '拆分结构体': UNPACK, '修改结构体': MODIFY}
STATEMENTS = {'While': 'while', 'AugAssign': '+=', 'With': 'with', 'Try': 'try', 'Raise': 'raise', 'Delete': 'del', 'Assert': 'assert',
              'FunctionDef': 'def', 'Global': 'global', 'Import': 'import', 'ImportFrom': 'import'}
SKIPPED = {'__init__', 'register_handlers'}
KEEP, READ = '设置局部变量', '获取局部变量'
# Steps that change the list they are given, so the list needs a place of its own to live in.
CHANGE_LIST = {'对列表设置值', '对列表移除值', '对列表插入值', '清除列表', '拼接列表', '列表排序'}
CHANGE_DICT = {'对字典设置或新增键值对', '以键对字典移除键值对', '清空字典'}
BY_CONTAINER = {'取值': ('获取列表对应值', '以键查询字典值'), '改值': ('对列表设置值', '对字典设置或新增键值对'),
                '删值': ('对列表移除值', '以键对字典移除键值对'), '包含': ('列表是否包含该值', '查询字典是否包含特定键'),
                '清空': ('清除列表', '清空字典'), 'len': ('获取列表长度', '查询字典长度')}


OPEN_TYPES = {'泛型', '列表', '泛型列表', '字典', '泛型字典', '结构体', '结构体列表', '枚举', '局部变量'}


class SourceError(ValueError):
    """What is wrong with the code, and where. more: what else is wrong further down."""

    def __init__(self, message, item=None, line=None, code='graph.code'):
        self.line, self.code, self.more = line or getattr(item, 'lineno', None), code, []
        self.text = message
        super().__init__(f'第 {self.line} 行：{message}' if self.line else message)


# A value node is worked out again each time it is used. What it gives can have changed by then.
STORES = {'获取自定义变量': '自定义变量', '设置自定义变量': '自定义变量', '获取节点图变量': '节点图变量', '设置节点图变量': '节点图变量'}
CHANCE = {'获取随机整数', '获取随机浮点数', '获取随机数', '权重随机'}
# Reading and writing a variable of the graph: which pin carries its value.
GRAPH_VARIABLES = {337: ('out', 0), 323: ('in', 1)}
OLD_STRUCT_PORTS = {'结构体实例'}


class Unusable(Exception):
    """A line needs a value whose own line is already wrong."""


class Reassigned(Exception):
    """A name turns out to hold different values on different ways, so it has to be a local variable of the graph."""


@dataclass
class Whole:
    """Every output of one node, before the code picks one."""
    node: int


@dataclass
class Named:
    """self.名字, which another method may define further down."""
    name: str
    port: str = None
    line: int = 0


@dataclass
class Result:
    """self.数据_…(): what another method returns."""
    name: str
    port: str = None
    line: int = 0


@dataclass
class Literal:
    value: object


@dataclass
class Method:
    name: str
    entries: list = field(default_factory=list)
    returned: object = None
    loose: list = field(default_factory=list)
    event: int = None


def remarks(code):
    """Line number -> the comment lines right above it."""
    found, block = {}, []
    for token in tokenize.generate_tokens(io.StringIO(code).readline):
        if token.type == tokenize.COMMENT and not token.line[:token.start[1]].strip():
            block.append(re.sub('^# ?', '', token.string).rstrip())
        elif token.type not in (tokenize.NL, tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE):
            if block:
                found[token.start[0]] = '\n'.join(line for line in block if line)
            block = []
    return found


class Reader:
    def __init__(self, code, words, kind, composite=None, variables=(), tree=None, fresh=False, gives=None):
        self.fresh = fresh         # a graph of its own, not one read from a level and changed
        self.gives = gives         # what a filter graph returns, where its kind says so
        self.words, self.kind, self.composite, self.lines = words, kind, composite, code.splitlines()
        self.variables = {item.name: item.type for item in variables}
        if tree is None:
            try:
                tree = ast.parse(code)
            except SyntaxError as exc:
                raise SourceError(exc.msg, line=exc.lineno) from exc
        self.remarks = remarks(code)
        self.calls, self.symbols = words.vocabulary(kind)[0], {}
        self.former = spellings('server' if kind == 'server' else 'client')
        for name, ident in self.calls.items():
            row = nodes().get(ident)
            if row and row['zh'] in OPERATORS:
                self.symbols.setdefault(OPERATORS[row['zh']], ident)
        own = {item.name for item in ast.walk(tree) if isinstance(item, ast.FunctionDef)}
        self.tree = plain_calls(tree, {*self.calls, *own})
        self.kept = set()          # (method, name) of what lives in a local variable
        self.start()

    def start(self):
        self.graph, self.spots, self.methods, self.fields, self.hints = {}, {}, {}, {}, {}
        self.edge, self.scopes, self.closed, self.loop = {}, [set()], {}, None
        self.mismatches = {}       # (node, input) -> why the link does not fit. An edit may keep one its graph already had.
        self.places, self.shared, self.instances, self.events, self.called = {}, {}, {}, {}, set()
        self.wrong = []
        self.clock, self.writes, self.born, self.used = 0, {}, {}, []

    # ---- the file ----

    def read(self):
        while True:
            try:
                return self.read_class()
            except Reassigned as found:
                self.kept.add(found.args[0])
                self.start()

    def read_class(self):
        shared = {}
        classes = [item for item in self.tree.body if isinstance(item, ast.ClassDef)]
        if len(classes) != 1:
            raise SourceError('一个文件写一张节点图，也就是一个 class。')
        for item in (*self.tree.body, *classes[0].body):
            target = item.targets[0] if isinstance(item, ast.Assign) else item.target if isinstance(item, ast.AnnAssign) else None
            if isinstance(target, ast.Name) and target.id not in ('GRAPH_VARIABLES',):
                self.env, self.pending, self.method = shared, [], None
                shared[target.id] = value = self.expression(item.value) if item.value is not None else None
                if not isinstance(value, Literal):
                    raise SourceError('方法外面只能写常量，节点要写在方法里。', item)
            elif item in classes[0].body and not isinstance(item, (ast.FunctionDef, ast.Pass)) \
                    and not (isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant)):
                raise SourceError('节点要写在 def 方法里面。', item)
        functions = [item for item in classes[0].body if isinstance(item, ast.FunctionDef) and item.name not in SKIPPED]
        for item in functions:
            if item.name in self.methods:
                raise SourceError(f'方法 {item.name} 写了两次，后一个会盖掉前一个，请改名。', item)
            self.methods[item.name] = Method(item.name)
        for item in classes[0].body:
            if isinstance(item, ast.FunctionDef) and item.name in SKIPPED:
                self.set_up(item)
        for item in functions:
            before = max(self.graph, default=0)
            try:
                self.read_method(item, dict(shared))
            except SourceError as exc:
                self.wrong.append(exc)
            event = self.methods[item.name].event
            if event is not None and event > before:
                self.graph[event].note = self.remarks.get(min([item.lineno, *(found.lineno for found in item.decorator_list)]), '')
        if self.wrong:
            self.wrong.sort(key=lambda exc: exc.line or 0)
            self.wrong[0].more = self.wrong[1:]
            raise self.wrong[0]
        self.resolve_flows()
        self.resolve_values()
        if self.fresh:
            self.complete()
        self.resolve_types()
        self.resolve_constants()
        return self.graph

    def set_up(self, item):
        """__init__ names constants and composites, register_handlers says which event a method is for."""
        for line in item.body:
            if isinstance(line, ast.Assign) and isinstance(line.targets[0], ast.Attribute) and self.is_self(line.targets[0].value):
                name, value = line.targets[0].attr, line.value
                if name in ('game', 'owner_entity'):
                    continue
                if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and self.words.composite_call(value.func.id):
                    self.instances[name] = value.func.id
                    continue
                self.env, self.pending, self.method = {}, [], None
                made = self.expression(value)
                if not isinstance(made, Literal):
                    raise SourceError('__init__ 里只能写常量和复合节点，其他节点要写在方法里。', line)
                self.fields[name] = made
            call = line.value if isinstance(line, ast.Expr) else None
            if isinstance(call, ast.Call) and getattr(call.func, 'attr', '') == 'register_event_handler' and len(call.args) > 1 \
                    and isinstance(call.args[1], ast.Attribute):
                self.events[call.args[1].attr] = self.plain_text(call.args[0])

    def read_method(self, item, env):
        method = self.method = self.methods[item.name]
        self.writes, self.born, self.used = {}, {}, []
        self.env, self.loop, self.scopes, self.closed = env, None, [set(env)], {}
        self.returns = item.returns
        parameters = item.args.args[1:]
        if (item.name.startswith('on_') or item.name in self.events) and not self.is_start(item):
            row = self.event_row(item)
            node = self.new(row, item)
            method.event = node.id
            self.pending = [(node.id, 0)]
            names = {name: index for index, name in self.words.ports(row['id'])['out'].items()}
            for position, parameter in enumerate(parameters):
                output = names.get(parameter.arg)
                output = names.get(self.former_port(row, parameter.arg)) if output is None else output
                if output is None and position < len(names) and re.sub(r'_\d+$', '', parameter.arg) in names:
                    output = names[re.sub(r'_\d+$', '', parameter.arg)]
                if output is None:
                    raise SourceError(f"「{row['zh']}」没有输出「{parameter.arg}」，可用：{'、'.join(names)}。", parameter)
                self.env[parameter.arg] = Link(node.id, output)
                self.scopes[0].add(parameter.arg)
                if parameter.annotation is not None and generic_names(row):
                    self.hints.setdefault(node.id, {})['out', output] = self.annotation(parameter.annotation, 'out', row, output)
            for parameter in parameters:
                if (item.name, parameter.arg) in self.kept:
                    self.keep(parameter.arg, self.env[parameter.arg], parameter)
        elif self.composite is not None and item.name.startswith(ENTRY + '_'):
            node = self.edge_node(ENTRY, 'flow_in', item.name.removeprefix(ENTRY + '_'), item)
            if node.id == method.event or node.flows:
                raise SourceError('这个入口已经写过了。', item)
            method.event = node.id
            self.pending = [(node.id, 0)]
        else:
            if parameters:
                raise SourceError('只有事件方法能带参数，其他方法请直接用 self.名字 取值。', item)
            self.pending = [('entry', item.name)]
        self.block(item.body)

    def edge_node(self, part, side=None, name=None, item=None):
        """A pin of the composite this graph is the inside of."""
        index = 0
        if side:
            ports = {port: index for index, port in self.words.ports(self.composite)[side].items()}
            if name not in ports:
                raise SourceError(f"复合节点没有「{name}」这个端口，可用：{'、'.join(ports) or '没有端口'}。", item)
            index = ports[name]
        if (part, index) not in self.edge:
            node = self.new(frame_row(self.words, self.composite, part, index), item)
            self.edge[part, index] = node.id
        return self.graph[self.edge[part, index]]

    def is_start(self, item):
        """A filter graph has no start node: its only method returns the result."""
        return self.kind == 'filter' and re.sub(r'_\d+$', '', item.name) == 'on_节点图开始'

    def event_row(self, item):
        for decorator in item.decorator_list:
            if isinstance(decorator, ast.Call) and getattr(decorator.func, 'id', '') == '监听信号' and decorator.args:
                return self.declaration(LISTEN, self.plain_text(decorator.args[0]), item)
        name = item.name.removeprefix('on_')
        if name.startswith('信号_'):
            return self.declaration(LISTEN, name.removeprefix('信号_'), item)
        for spelling in dict.fromkeys((self.events.get(item.name, name), name, re.sub(r'_\d+$', '', name))):
            ident = self.calls.get(identifier(spelling)) or self.former.get(spelling, {}).get('id')
            row = self.row(ident) if ident else None
            if row and row.get('flow_out') and not row.get('flow_in'):
                return row
            if self.words.signal(spelling):
                return self.declaration(LISTEN, spelling, item)
        events = [call for call, ident in self.calls.items() if self.row(ident).get('flow_out') and not self.row(ident).get('flow_in')]
        events = events if len(events) < 9 else difflib.get_close_matches(name, events, 3, 0.5)
        raise SourceError(f'没有「{name}」这个事件，也没有这个名称的信号' + (f"，可用的事件有：{'、'.join(events)}。" if events else '。'),
                          item, code='graph.event')

    def plain_text(self, item):
        try:
            return ast.literal_eval(item)
        except ValueError as exc:
            raise SourceError('这里要直接写名称，不能用变量。', item) from exc

    def declaration(self, kind, subject, item):
        category = CATEGORIES[self.kind]
        if kind in SIGNALS:
            subject = self.words.signal(subject) or subject
        for ident, row in self.words.rows.items():
            if self.words.declaration_kind(ident) != kind or self.words.category(ident) != category:
                continue
            if self.words.subject(ident) == subject:
                return {**row, 'id': ident}
        what = f'信号「{subject}」' if kind in SIGNALS else f'结构体「{self.words.structs.get(subject, subject)}」'
        raise SourceError(f'关卡里没有{what}在这类节点图里用的声明，请先在关卡中建好。', item, code='graph.declaration')

    def row(self, ident):
        declared = self.words.rows.get(ident)
        return {**(declared or nodes()[ident]), 'id': ident}

    def builtin(self, idents, item):
        """The node a branch or loop stands for in this kind of graph."""
        found = next((ident for ident in self.calls.values() if ident in idents), None)
        if found is None:
            raise SourceError('这类节点图没有流程，不能写分支和循环，请直接算出结果再 return。', item)
        return self.row(found)

    def new(self, row, item):
        node = Node(max(self.graph, default=0) + 1, row, CATEGORIES[self.kind])
        node.open = set()
        self.graph[node.id] = node
        self.spots[node.id] = (item.lineno, item.col_offset, row['id'])
        return node

    # ---- flows ----

    def connect(self, target, into=0):
        for source in self.pending:
            if source[0] == 'entry':
                self.methods[source[1]].entries.append((target, into))
            else:
                self.graph[source[0]].flows.setdefault(source[1], []).append((target, into))

    def step(self, node, into=0):
        if self.fresh and not self.pending:
            raise SourceError('这一行永远执行不到，请检查前面的 return、continue 或 break。', line=self.spots[node.id][0])
        self.connect(node.id, into)
        self.pending = [(node.id, 0)] if node.row.get('flow_out') else []
        if node.row['zh'] in STORES and 'definition' not in node.row:
            self.clock += 1
            self.writes[self.store_key(node)] = self.clock
        if node.row['zh'] in CHANGE_LIST | CHANGE_DICT and 'definition' not in node.row:
            # Aliases may refer to the same list through different local or custom
            # variable nodes. Invalidate derived values, never the reference itself.
            self.clock += 1
            kind = 'L<' if node.row['zh'] in CHANGE_LIST else 'D<'
            self.writes[kind, None] = self.clock

    # ---- values that change while the graph runs ----

    @staticmethod
    def store_key(node):
        """Which variable a node reads or writes. One named by a node could be any."""
        order = [index for index, pin in enumerate(node.row['in']) if '变量名' in pin[0]]
        given = node.inputs.get(order[0]) if order else None
        return STORES[node.row['zh']], given.value if isinstance(given, Literal) else None

    def reads(self, value):
        """Everything changeable a value is worked out from."""
        found, waiting, seen = set(), [value], set()
        while waiting:
            value = waiting.pop()
            if not isinstance(value, (Link, Whole)) or value.node in seen:
                continue
            seen.add(value.node)
            node = self.graph[value.node]
            if flow_node(node.row) or node.id in self.shared or node.id in {place for place, _ in self.places.values()}:
                continue
            if node.row['zh'] in CHANCE:
                found.add('chance')
            elif node.row['zh'] in STORES:
                found.add(self.store_key(node))
            # A pure query (length, item, membership, etc.) is evaluated on demand.
            # Record it before stopping at a local place or a shared reference.
            for index, pin in enumerate(node.row.get('in', ())):
                if index in node.inputs and pin[1].startswith(('L<', 'D<')):
                    found.add((pin[1][:2], None))
            waiting += node.inputs.values()
        return found

    def changed(self, keys, since):
        return any(at > since and any(key != 'chance' and key[0] == kind and (name is None or key[1] is None or key[1] == name) for key in keys)
                   for (kind, name), at in self.writes.items())

    def look_up(self, name, item):
        """A name is read. In a new graph it gives what it was given, even when that has changed meanwhile."""
        if not self.fresh or KEEP not in self.calls or name not in self.born or (self.method.name, name) in self.kept:
            return
        since, keys, uses = self.born[name]
        self.born[name] = since, keys, uses + 1
        self.used.append(name)
        if self.changed(keys, since) or 'chance' in keys and uses:
            self.need_place(name, item)

    def after_loop(self, names, since, used, item):
        """What was named before a loop and is read in it must not follow the changes the loop makes."""
        for name in dict.fromkeys(self.used[used:]):
            if name in names and (self.changed(names[name][1], since) or 'chance' in names[name][1]):
                self.need_place(name, item)

    def block(self, body):
        for item in body:
            self.statement(item)

    def inside(self, body, pending, names=()):
        """Read an indented block that these outputs lead into."""
        self.pending = pending
        self.scopes.append(set(names))
        self.block(body)
        for name in self.scopes.pop():
            values = self.closed.setdefault(name, [])
            if self.env[name] not in values:
                values.append(self.env[name])
        result, self.pending = self.pending, []
        return result

    def statement(self, item):
        before = max(self.graph, default=0)
        try:
            self.write_statement(item)
        except (SourceError, Unusable) as exc:
            if isinstance(exc, SourceError):
                self.wrong.append(exc)
            for target in ast.walk(item):   # What this line would have set is not known, which is no mistake of the lines that use it.
                if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store) and target.id not in self.env:
                    self.env[target.id] = Unusable
                elif isinstance(target, ast.Attribute) and isinstance(target.ctx, ast.Store) and self.is_self(target.value):
                    self.fields.setdefault(target.attr, Unusable)
            return
        note = self.remarks.get(item.lineno)
        made = [node for ident, node in self.graph.items() if ident > before] if note else []
        if made:  # The comment above a line is the note of the node the line stands for.
            flows = [node for node in made if flow_node(node.row) and self.spots[node.id][0] == item.lineno]
            (flows or made[-1:])[0].note = note

    def write_statement(self, item):
        if isinstance(item, ast.Pass) or isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant):
            return
        if isinstance(item, ast.Expr):
            return self.expression_statement(item.value)
        if isinstance(item, (ast.Assign, ast.AnnAssign)):
            return self.assign(item)
        if isinstance(item, ast.If):
            test = self.expression(item.test)
            if isinstance(test, Literal) and not isinstance(test.value, bool):
                raise SourceError('if 后面要写布尔值或比较，例如 a > 0。', item)
            node = self.new(self.builtin(BRANCH, item), item)
            self.give(node, visible(node.row)[0], test)
            self.connect(node.id)
            before = dict(self.writes)
            taken = self.inside(item.body, [(node.id, 0)])
            one, self.writes = self.writes, before
            self.pending = taken + self.inside(item.orelse, [(node.id, 1)])
            self.writes = {key: max(one.get(key, 0), self.writes.get(key, 0)) for key in {**one, **self.writes}}
            return
        if isinstance(item, ast.For):
            return self.loop_statement(item)
        if isinstance(item, ast.Match):
            return self.match(item)
        if isinstance(item, ast.Return):
            if item.value is not None:
                self.method.returned = self.expression(item.value, self.annotation(self.returns))
                if self.method.event is not None or self.is_start(self.method):
                    return self.finish(item)
            self.pending = []
            return
        if isinstance(item, ast.Continue):
            if self.loop is None:
                raise SourceError('continue 只能写在循环里。', item)
            self.pending = []
            return
        if isinstance(item, ast.Break):
            if self.loop is None:
                raise SourceError('break 只能写在循环里。', item)
            if len(self.graph[self.loop].row['flow_in']) < 2:
                raise SourceError('「遍历实体列表」不能中途跳出，需要 break 时请改用 for … in range(…)。', item)
            node = self.new(self.builtin(BREAKS, item), item)
            self.connect(node.id)
            node.flows[0] = [(self.loop, 1)]
            self.pending = []
            return
        name = type(item).__name__
        raise SourceError(f'这里不能用「{STATEMENTS.get(name, name)}」。', item)

    def finish(self, item):
        """return in a filter: the node that hands the result over."""
        if self.kind != 'filter':
            raise SourceError('只有过滤器图能用 return 返回结果。', item)
        rows = [self.row(ident) for ident in self.calls.values() if ident in RETURNS]
        node = self.new(rows[0], item)
        self.give(node, visible(node.row)[0], self.method.returned)
        node.choices = {row['in'][0][1]: row for row in rows}
        self.method.returned = Whole(node.id)
        self.pending = []

    def expression_statement(self, value):
        called = getattr(value.func, 'id', None) if isinstance(value, ast.Call) else None
        if self.composite is not None and called == EXIT and len(value.args) == 1:
            node = self.edge_node(EXIT, 'flow_out', self.plain_text(value.args[0]), value)
            self.connect(node.id)
            return
        if self.composite is not None and called == OUTPUT and len(value.args) == 2:
            node = self.edge_node(OUTPUT, 'out', self.plain_text(value.args[0]), value)
            if node.inputs:
                raise SourceError('一个输出只能给一次值。', value)
            self.give(node, 0, self.expression(value.args[1]))
            self.method.loose.append(node.id)
            return
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute) and self.is_self(value.func.value) \
                and value.func.attr in self.methods and not self.returns_value(value.func.attr):
            into = self.plain_text(value.args[0]) if value.args else None
            self.connect(('method', value.func.attr, into, value.lineno))
            self.called.add(value.func.attr)
            return
        result = self.expression(value)
        if isinstance(result, Whole) and not flow_node(self.graph[result.node].row):
            self.method.loose.append(result.node)

    def returns_value(self, name):
        if not hasattr(self, '_returning'):
            self._returning = {
                item.name for item in ast.walk(self.tree) if isinstance(item, ast.FunctionDef)
                and any(isinstance(child, ast.Return) and child.value is not None for child in ast.walk(item))}
        return name in self._returning

    def loop_statement(self, item):
        call = item.iter
        if isinstance(call, ast.Call) and getattr(call.func, 'id', '') == 'range':
            if not 1 <= len(call.args) <= 2:
                raise SourceError('range 写一个或两个边界，两端都会取到。', call)
            bounds = [self.expression(argument) for argument in call.args]
            if len(bounds) == 1:
                bounds.insert(0, Literal(0))
            wanted = {ident for ident in RANGES if ident not in WALKS}
        else:
            bounds, wanted = [self.expression(call)], WALKS
        node = self.new(self.builtin(wanted, item), item)
        for index, value in zip(visible(node.row), bounds):
            self.give(node, index, value)
        body, after = RANGES[node.row['id']]
        self.connect(node.id)
        if not isinstance(item.target, ast.Name):
            raise SourceError('循环变量写一个名字。', item)
        name = item.target.id
        named, since, used = dict(self.born), self.clock, len(self.used)
        outer, self.loop = self.loop, node.id
        if (self.method.name, name) in self.kept:
            self.pending = [(node.id, body)]
            self.keep(name, Link(node.id, 0), item.target)
            self.inside(item.body, self.pending)
        else:
            self.name(name, Link(node.id, 0), item.target)
            self.scopes[-1].discard(name)
            self.inside(item.body, [(node.id, body)], [name])
        self.loop = outer
        self.after_loop(named, since, used, item)
        if item.orelse:
            raise SourceError('循环不支持 else，请把后续步骤写在循环下面。', item.orelse[0])
        self.pending = [(node.id, after)]

    def match(self, item):
        subject = item.subject
        if isinstance(subject, ast.Attribute) and self.is_self(subject.value) and subject.attr == WAYS:
            if self.method.event is None or self.pending != [(self.method.event, 0)]:
                raise SourceError(f'match self.{WAYS} 写在事件方法的第一行。', item)
            return self.outlets(item, self.graph[self.method.event])
        call = subject if isinstance(subject, ast.Call) and isinstance(subject.func, ast.Name) else None
        row = self.row(self.calls[call.func.id]) if call and call.func.id in self.calls else None
        if row and len(row.get('flow_out', ())) > 1 and row['id'] not in SWITCH:
            return self.outlets(item, self.call_node(call, row))
        switch = self.builtin(SWITCH, item)
        if row and row['id'] in SWITCH:
            node = self.new(row, item)
            arguments = [argument for argument in call.args if not self.is_game(argument)]
            self.give(node, 0, self.expression(arguments[0]))
            self.type_keyword(node, next((keyword.value for keyword in call.keywords if keyword.arg == '类型'), None))
        else:
            value = self.expression(subject)
            made = self.fields.get(value.name) if isinstance(value, Named) else value
            if isinstance(made, Whole) and self.pending == [(made.node, 0)] and len(self.graph[made.node].row['flow_out']) > 1:
                return self.outlets(item, self.graph[made.node])
            node = self.new(switch, item)
            self.give(node, 0, value)
        self.connect(node.id)
        values, after = [], []
        for case in item.cases:
            outputs = []
            for pattern in case.pattern.patterns if isinstance(case.pattern, ast.MatchOr) else [case.pattern]:
                if isinstance(pattern, ast.MatchAs) and pattern.pattern is None:
                    outputs.append(0)
                elif isinstance(pattern, ast.MatchClass) and getattr(pattern.cls, 'id', '') == '出口':
                    outputs.append(pattern.patterns[0].value.value)
                elif isinstance(pattern, ast.MatchValue):
                    values.append(self.plain_text(pattern.value))
                    outputs.append(len(values))
                else:
                    raise SourceError('case 后面写一个整数或字符串，默认分支写 case _。', pattern)
            after += self.inside(case.body, [(node.id, output) for output in outputs])
        if values:
            node.inputs[1] = Literal(values)
        self.pending = after

    def outlets(self, item, node):
        """case "出口名": for each way out of a node that has several."""
        row = node.row
        ports = {port: index for index, port in self.words.ports(row['id'])['flow_out'].items()}
        after = []
        for case in item.cases:
            if isinstance(case.pattern, ast.MatchAs) and case.pattern.pattern is None and all(isinstance(line, ast.Pass) for line in case.body):
                continue
            patterns = case.pattern.patterns if isinstance(case.pattern, ast.MatchOr) else [case.pattern]
            try:
                outputs = [ports[pattern.value.value] for pattern in patterns]
            except (KeyError, AttributeError) as exc:
                raise SourceError(f"「{row['zh']}」的出口是：{'、'.join(ports)}。", case.pattern) from exc
            after += self.inside(case.body, [(node.id, output) for output in outputs])
        self.pending = after

    # ---- values ----

    def annotation(self, item, side=None, row=None, index=None):
        """A type written in the code. Words that leave it open (泛型, 列表, 字典, 结构体) count as not written."""
        if item is None:
            return None
        text = item.value if isinstance(item, ast.Constant) else getattr(item, 'id', None)
        if not isinstance(text, str):
            raise SourceError('类型写成文字，例如 "整数"。', item)
        if text in OPEN_TYPES:
            return None
        try:
            return self.words.type_token(text)
        except ValueError as exc:
            raise SourceError(str(exc), item) from exc

    def assign(self, item):
        targets = item.targets if isinstance(item, ast.Assign) else [item.target]
        hint = self.annotation(item.annotation) if isinstance(item, ast.AnnAssign) else None
        if item.value is None:
            return
        value = self.expression(item.value, hint)
        # A literal plugged into two different ports would be assembled twice. Give
        # aliases one common container before either name is used to mutate it.
        shared_literal = self.fresh and (isinstance(value, Literal) and isinstance(value.value, list)
                                         or isinstance(value, Whole) and assembly(self.graph[value.node].row))
        if shared_literal and isinstance(item.value, ast.Name):
            self.need_place(item.value.id, item)
        if shared_literal and len(targets) > 1 and isinstance(targets[0], ast.Name):
            first, *targets = targets
            if (self.method.name, first.id) not in self.kept:
                self.need_place(first.id, item)
            self.store(first, value, hint)
            value = self.env[first.id]
        for target in targets:
            if isinstance(target, (ast.Tuple, ast.List)):
                for index, part in enumerate(target.elts):
                    if not (isinstance(part, ast.Name) and part.id == '_'):
                        self.store(part, self.pick(value, index, part))
            else:
                self.store(target, value, hint)

    def pick(self, value, index, item):
        if isinstance(value, Whole):
            if index >= len(self.graph[value.node].row.get('out', ())):
                raise SourceError(f"「{self.graph[value.node].row['zh']}」没有第 {index + 1} 个输出。", item)
            return Link(value.node, index)
        if isinstance(value, (Result, Named)):
            return type(value)(value.name, index, item.lineno)
        raise SourceError('这个值不能拆成几个。', item)

    def store(self, target, value, hint=None):
        if isinstance(target, ast.Name):
            self.name(target.id, value, target, hint)
        elif isinstance(target, ast.Attribute) and self.is_self(target.value):
            if target.attr in self.fields and self.fields[target.attr] != value:
                raise SourceError(f'self.{target.attr} 只能赋值一次，请换个名字。', target)
            self.fields[target.attr] = value
        else:
            raise SourceError('赋值的左边写变量名或 self.名字。', target)

    def name(self, name, value, item, hint=None):
        """A variable names an output. One that takes another value depending on the way the flow goes is kept in a local variable."""
        key = self.method.name if self.method else None, name
        if key in self.kept:
            return self.keep(name, value, item, hint)
        moving = isinstance(value, Link) and any(value.node == place for place, _ in self.places.values())
        if moving or any(name in scope for scope in self.scopes[:-1]):
            self.need_place(name, item)
        self.env[name] = value
        self.scopes[-1].add(name)
        if self.fresh:
            self.born[name] = self.clock, self.reads(value), 0

    def need_place(self, name, item):
        if KEEP not in self.calls:
            raise SourceError(f'「{name}」在外层已经有值，这类节点图没有局部变量，不能在分支或循环里改。', item)
        raise Reassigned((self.method.name, name))

    def keep(self, name, value, item, hint=None):
        """Store a value in the local variable that stands for a name, which is made the first time."""
        key = self.method.name, name
        server = self.kind == 'server'
        if value is None:
            raise SourceError(f'「{name}」要写一个值。', item)
        if key not in self.places:
            place = self.new(self.row(self.calls[READ]), item)
            self.places[key] = place.id, server
            if hint:
                self.hints.setdefault(place.id, {})['out', int(server)] = hint
            self.env[name] = Link(place.id, int(server))
            self.scopes[0].add(name)
            if not server:
                place.inputs[0] = Literal(name)
            elif isinstance(value, Literal) and self.loop is None:   # The value it starts with. A loop has to set it again each time.
                place.inputs[0] = value
                return
        place = self.places[key][0]
        node = self.new(self.row(self.calls[KEEP]), item)
        node.inputs[0] = Link(place, 0) if server else Literal(name)
        node.inputs[1] = value
        self.shared.setdefault(place, []).append(node.id)
        self.step(node)

    @staticmethod
    def is_self(item):
        return isinstance(item, ast.Name) and item.id == 'self'

    def is_game(self, item):
        return isinstance(item, ast.Attribute) and self.is_self(item.value) and item.attr == 'game'

    def expression(self, item, hint=None):
        """A Link, Whole, Named, Result or Literal; None for an input left open."""
        if isinstance(item, ast.Constant):
            return None if item.value is None else Literal(item.value)
        if isinstance(item, ast.UnaryOp) and isinstance(item.op, ast.USub) and isinstance(item.operand, ast.Constant):
            return Literal(-item.operand.value)
        if isinstance(item, ast.List):
            parts = [self.expression(part) for part in item.elts]
            if all(isinstance(part, Literal) for part in parts):
                return Literal([part.value for part in parts])
            node = self.new(self.row(self.calls['拼装列表']), item)
            for index, part in zip(visible(node.row), parts):
                self.give(node, index, part)
            return self.hinted(node, hint)
        if isinstance(item, ast.Tuple):
            parts = [self.expression(part) for part in item.elts]
            if all(isinstance(part, Literal) for part in parts):
                return Literal(tuple(float(self.constant(part)) for part in item.elts))
            if len(parts) != 3:
                raise SourceError('向量写三个数：(x, y, z)。', item)
            return Whole(self.operation(self.calls['创建三维向量'], item, parts, None).id)
        if isinstance(item, ast.Dict):
            node = self.new(self.row(self.calls['拼装字典']), item)
            parts = [part for pair in zip(item.keys, item.values) for part in pair]
            for index, part in zip(visible(node.row), parts):
                self.give(node, index, self.expression(part))
            return self.hinted(node, hint)
        if isinstance(item, ast.Name):
            if item.id not in self.env:
                raise SourceError(f'还没有定义「{item.id}」。', item)
            if len(self.closed.get(item.id, ())) > 1 and not any(item.id in scope for scope in self.scopes):
                self.need_place(item.id, item)
            if self.env[item.id] is Unusable:
                raise Unusable
            self.look_up(item.id, item)
            return self.env[item.id]
        if isinstance(item, ast.Attribute):
            if self.is_self(item.value):
                if item.attr == INPUTS and self.composite is not None:
                    return Whole(self.edge_node(INPUTS, item=item).id)
                if item.attr == 'owner_entity':
                    return Whole(self.new(self.row(self.calls['获取自身实体']), item).id)
                return Named(item.attr, None, item.lineno)
            value = self.expression(item.value)
            if isinstance(value, Whole):
                return Link(value.node, self.output(self.graph[value.node].row, item.attr, item))
            if isinstance(value, (Named, Result)):
                return type(value)(value.name, item.attr, item.lineno)
            raise SourceError(f'取不到「{item.attr}」。', item)
        if isinstance(item, ast.UnaryOp) and isinstance(item.op, ast.Not):
            node = self.operation(self.calls['逻辑非运算'], item, [self.expression(item.operand)], hint)
            return Whole(node.id)
        if isinstance(item, ast.BinOp) and type(item.op) in SIGNS:
            return self.binary(SIGNS[type(item.op)], [item.left, item.right], item, hint)
        if isinstance(item, ast.BoolOp):
            sign, values = SIGNS[type(item.op)], item.values
            result = self.expression(values[0])
            for value in values[1:]:
                result = Whole(self.operation(self.symbols[sign], item, [result, self.expression(value)], hint).id)
            return result
        if isinstance(item, ast.Compare) and len(item.ops) == 1 and isinstance(item.ops[0], ast.NotEq):
            same = self.binary('==', [item.left, item.comparators[0]], item, None)
            return Whole(self.operation(self.calls['逻辑非运算'], item, [same], hint).id)
        if isinstance(item, ast.Compare):
            if len(item.ops) != 1 or type(item.ops[0]) not in SIGNS:
                raise SourceError('比较写成 a == b、a > b 这样；要判断有没有实体，用「查询实体是否在场」。' if isinstance(item.ops[0], (ast.Is, ast.IsNot))
                                  else '比较写成 a == b、a > b 这样的单个判断。', item)
            return self.binary(SIGNS[type(item.ops[0])], [item.left, item.comparators[0]], item, hint)
        if isinstance(item, ast.Subscript):
            return self.by_container('取值', [item.value, item.slice], item, hint)
        if isinstance(item, ast.Call):
            return self.call(item, hint)
        raise SourceError(next((text for kind, text in NO_NODE.items() if isinstance(item, kind)), '这种写法不能变成节点。'), item)

    def binary(self, sign, operands, item, hint):
        if sign not in self.symbols:
            raise SourceError(f'这类节点图没有「{sign}」对应的节点。', item)
        return Whole(self.operation(self.symbols[sign], item, [self.expression(operand) for operand in operands], hint).id)

    def by_container(self, what, arguments, item, hint=None):
        """The node for a list or for a dictionary, whichever the first argument is."""
        given = [argument for argument in arguments]
        first = self.expression(given[0])
        name = BY_CONTAINER[what][(self.known(first) or '').startswith('D<')]
        if name not in self.calls:
            raise SourceError(f'这类节点图没有「{name}」。', item)
        node = self.new(self.row(self.calls[name]), item)
        order = visible(node.row)
        holder = next(index for index in order if node.row['in'][index][1].startswith(('L<', 'D<')))
        if self.changes_list(node.row, given[0], first):
            self.need_place(given[0].id, item)
        for index, argument in zip([holder, *(index for index in order if index != holder)], given):
            self.give(node, index, first if index == holder else self.expression(argument))
        if flow_node(node.row):
            self.step(node)
        return self.hinted(node, hint)

    def changes_list(self, row, item, value):
        """Whether a step changes a list that would be put together anew each time it is read."""
        if row['zh'] not in CHANGE_LIST | CHANGE_DICT or 'definition' in row or not isinstance(item, ast.Name) or (self.method.name, item.id) in self.kept:
            return False
        return isinstance(value, Literal) or self.fresh and isinstance(value, Whole) and assembly(self.graph[value.node].row)

    def known(self, value):
        """The type of a value, as far as the lines above settle it."""
        if isinstance(value, Literal):
            return literal_type(value.value)
        if isinstance(value, Named):
            return self.known(self.fields[value.name]) if value.name in self.fields and value.port is None else None
        if isinstance(value, Whole):
            value = Link(value.node, 0)
        if not isinstance(value, Link):
            return None
        node, hints = self.graph[value.node], self.hints.get(value.node, {})
        if hints.get(('out', value.output)):
            return hints['out', value.output]
        if node.declared or not generic_names(node.row):
            return node.pin_type('out', value.output)
        found = {key: token for key, token in hints.items() if isinstance(key, tuple) and token}
        found.update({('in', index): self.known(given) for index, given in node.inputs.items()})
        token = fill(node.row['out'][value.output][1], infer(node.row, {key: token for key, token in found.items() if token}) or {})
        return None if 'R<' in token else token

    def operation(self, ident, item, values, hint):
        node = self.new(self.row(ident), item)
        for index, value in zip(visible(node.row), values):
            self.give(node, index, value)
        self.hinted(node, hint)
        return node

    def hinted(self, node, hint):
        if hint and len(node.row.get('out', ())) == 1:
            self.hints.setdefault(node.id, {})['out', 0] = hint
        return Whole(node.id)

    def constant(self, item):
        value = self.expression(item)
        if not isinstance(value, Literal):
            raise SourceError('列表和向量里只能写常量；要放节点算出的值，请用「拼装列表」或「创建三维向量」。', item)
        return value.value

    def output(self, row, name, item):
        names = {port: index for index, port in self.words.ports(row['id'])['out'].items()}
        if isinstance(name, int):
            return name
        if name not in names:
            raise SourceError(f"「{row['zh']}」没有输出「{name}」，可用：{'、'.join(names)}。", item)
        return names[name]

    def no_node(self, name):
        """Why a name cannot be called here: a node of other graphs, or a slip of the pen."""
        here, places = GRAPH_NAMES[self.kind], []
        for kind in GRAPH_NAMES:
            if name in self.words.vocabulary(kind)[0] or name in spellings('server' if kind == 'server' else 'client'):
                places.append(GRAPH_NAMES[kind])
        if places and here not in places:
            return f"「{name}」不能用在{here}里，它是{'、'.join(places)}的节点。"
        near = difflib.get_close_matches(name, [*self.calls, *DECLARED_CALLS], 3, 0.6)
        return f'没有「{name}」这个节点' + (f"，相近的有：{'、'.join(near)}。" if near else '。')

    def call(self, item, hint):
        owner = item.func.value if isinstance(item.func, ast.Attribute) else None
        if isinstance(owner, ast.Attribute) and self.is_self(owner.value) and owner.attr in self.instances:
            return self.composite_call(item, self.instances[owner.attr], hint)
        if isinstance(item.func, ast.Attribute) and self.is_self(item.func.value):
            if item.func.attr not in self.methods or not self.returns_value(item.func.attr):
                raise SourceError(f'没有会返回值的方法 {item.func.attr}。', item)
            return Result(item.func.attr, None, item.lineno)
        if not isinstance(item.func, ast.Name):
            raise SourceError(f'没有「.{item.func.attr}(…)」这种写法。列表能用 append、insert、pop 和 clear，其余请调用节点。'
                              if isinstance(item.func, ast.Attribute) else '这里只能调用节点或本类的方法。', item)
        name = item.func.id
        if (name == 'len' or name in LOOKUPS) and name not in self.calls:
            return self.by_container(name, item.args, item, hint)
        if name not in self.calls and name in self.former and name not in DECLARED_CALLS:
            row = self.row(self.former[name]['id'])
            return self.hinted(self.call_node(item, row), hint)
        if name in DECLARED_CALLS and (name not in self.calls or any(
                keyword.arg in ('信号名', '结构体名') for keyword in item.keywords)):
            return Whole(self.call_node(item, self.declared_row(name, item), hint).id)
        if name in self.calls:
            node = self.call_node(item, self.row(self.calls[name]))
            cast = getattr(item, 'cast', None)
            return self.hinted(node, self.words.type_token(cast) if cast else hint)
        try:
            token = self.words.type_token(name)
        except ValueError:
            raise SourceError(self.no_node(name), item) from None
        if token.startswith('L<'):
            return Literal(Typed((token, [stored_value(self.constant(part)) for part in item.args])))
        if len(item.args) != 1:
            raise SourceError(f'{name} 写一个值，例如 {name}(1)。', item)
        return Literal(Typed((token, self.constant(item.args[0]))))

    def declared_row(self, name, item):
        kind = DECLARED_CALLS[name]
        label = '信号名' if kind in SIGNALS else '结构体名'
        found = next((keyword.value for keyword in item.keywords if keyword.arg == label), None)
        if found is None:
            raise SourceError(f'「{name}」要写明 {label}。', item)
        subject = self.plain_text(found)
        if kind not in SIGNALS:
            subject = self.words.struct(str(subject)) or subject
        return self.declaration(kind, subject, item)

    def composite_call(self, item, name, hint):
        """self.求和.计算(…): the method says which way in the call takes."""
        ident, entry = self.words.composite_call(name), self.words.entry(name, item.func.attr)
        call = ast.copy_location(ast.Call(func=ast.Name(id=name), args=item.args, keywords=item.keywords), item)
        return self.hinted(self.call_node(call, self.row(ident), into=entry), hint)

    def former_port(self, row, name):
        return former_ports(row).get(name, name) if 'definition' not in row or name in OLD_STRUCT_PORTS else name

    def call_node(self, item, row, hint=None, into=0):
        ports = {name: index for index, name in self.words.ports(row['id'])['in'].items()}
        values, kind, written = {}, None, {}
        positional = [argument for argument in item.args if not self.is_game(argument)]
        order = visible(row)
        if len(positional) > len(order):
            raise SourceError(f"「{row['zh']}」没有这么多输入。", item)
        for index, argument in zip(order, positional):
            values[index], written[index] = self.expression(argument), argument
        for keyword in item.keywords:
            if keyword.arg not in ports and keyword.arg:
                keyword = ast.copy_location(ast.keyword(arg=self.former_port(row, keyword.arg), value=keyword.value), keyword)
            if keyword.arg == '类型' and generic_names(row) and 'definition' not in row:
                kind = keyword.value
            elif keyword.arg == '流程入':
                entries = {name: index for index, name in self.words.ports(row['id'])['flow_in'].items()}
                into = entries.get(self.plain_text(keyword.value))
                if into is None:
                    raise SourceError(f"「{row['zh']}」的入口是：{'、'.join(entries)}。", keyword)
            elif 'definition' in row and self.words.declaration_kind(row['id']) == UNPACK and keyword.arg in self.words.ports(row['id'])['out'].values():
                continue        # Older code repeats the members here, which says nothing.
            elif keyword.arg in ('信号名', '结构体名') and 'definition' in row and keyword.arg not in ports:
                continue
            elif keyword.arg in ports:
                values[ports[keyword.arg]], written[ports[keyword.arg]] = self.expression(keyword.value), keyword.value
            else:
                shown = '、'.join(name for name in ports if not name.startswith('_'))
                raise SourceError(f"「{row['zh']}」没有输入「{keyword.arg}」，可用：{shown or '没有输入'}。", keyword)
        first = next(iter(order), None)
        if first in written and self.changes_list(row, written[first], values[first]):
            self.need_place(written[first].id, item)
        node = self.new(row, item)
        for index, value in values.items():
            self.give(node, index, value)
        self.type_keyword(node, kind)
        if row['id'] in GRAPH_VARIABLES and isinstance(values.get(0), Literal) and values[0].value in self.variables:
            side = GRAPH_VARIABLES[row['id']]
            self.hints.setdefault(node.id, {}).setdefault(side, self.variables[values[0].value])
        if flow_node(row):
            if not row.get('flow_in'):
                raise SourceError(f"「{row['zh']}」是事件，请写成 on_ 开头的方法。", item)
            self.step(node, into)
        return node

    def type_keyword(self, node, item):
        if item is None:
            return
        parts = item.elts if isinstance(item, ast.Tuple) else [item]
        for name, part in zip(generic_names(node.row), parts):
            self.hints.setdefault(node.id, {})[name] = \
                None if isinstance(part, ast.Constant) and part.value is None else self.annotation(part)

    def give(self, node, index, value):
        if value is None:
            node.open.add(index)       # written as None: left empty on purpose
        else:
            node.inputs[index] = value

    # ---- afterwards ----

    def resolve_flows(self):
        def targets(entry, seen):
            target, into = entry
            if not isinstance(target, tuple):
                return [entry]
            _, name, port, line = target
            method = self.methods[name]
            if name in seen or not method.entries:
                raise SourceError(f'{name} 里还没有执行节点，不能跳过去。', line=line)
            found = [found for inner in method.entries for found in targets(inner, seen | {name})]
            if port is not None:
                ports = {text: index for index, text in self.words.ports(self.graph[found[0][0]].row['id'])['flow_in'].items()}
                if port not in ports:
                    raise SourceError(f"入口是：{'、'.join(ports)}。", line=line)
                found = [(target, ports[port]) for target, _ in found]
            return found

        for node in self.graph.values():
            for output, entries in node.flows.items():
                node.flows[output] = list(dict.fromkeys(found for entry in entries for found in targets(entry, set())))
        for node in self.graph.values():
            if role(node.row) == ENTRY and any(role(self.graph[target].row) for targets in node.flows.values() for target, _ in targets):
                raise SourceError('复合节点的入口不能直接接到出口，中间至少要有一个节点。', line=self.spots[node.id][0])

    def settle(self, value, seen=()):
        """Follow names and methods to the output they stand for."""
        if isinstance(value, (Named, Result)):
            source = self.fields.get(value.name) if isinstance(value, Named) else self.methods[value.name].returned
            if source is None or (type(value), value.name) in seen:
                raise SourceError(f'没有找到 self.{value.name} 的值。', line=value.line)
            found = self.settle(source, (*seen, (type(value), value.name)))
            if value.port is None:
                return found
            if not isinstance(found, Whole):
                raise SourceError('这个值不能再取输出。', line=value.line)
            return Link(found.node, self.output(self.graph[found.node].row, value.port, None))
        return value

    def resolve_values(self):
        for node in self.graph.values():
            for index, value in list(node.inputs.items()):
                value = self.settle(value)
                line = self.spots[node.id][0]
                if isinstance(value, Whole):
                    outputs = self.graph[value.node].row.get('out', ())
                    if len(outputs) != 1:
                        text = '、'.join(self.words.ports(self.graph[value.node].row['id'])['out'].values())
                        raise SourceError(f"「{self.graph[value.node].row['zh']}」" + (f'有几个输出，请写明用哪个：{text}。' if outputs else '没有输出。'), line=line)
                    value = Link(value.node, 0)
                if role(node.row) == OUTPUT and not (isinstance(value, Link) and not role(self.graph[value.node].row)):
                    raise SourceError('复合节点的输出要接里面某个节点算出的值。', line=line)
                node.inputs[index] = value

    def complete(self):
        """Fill in what a new graph may leave out, and say what it may not."""
        for name, method in self.methods.items():
            if method.event is None and method.entries and name not in self.called:
                raise SourceError(f'方法 {name} 里有要执行的步骤，请在开头写 流程入("流程入")。' if self.composite else
                                  f'方法 {name} 没有被任何事件用到。事件方法写成 on_事件名，其他方法用 self.{name}() 调用。',
                                  line=self.spots[method.entries[0][0]][0])
        for node in self.graph.values():
            if role(node.row):
                continue
            names, line = self.words.ports(node.row['id'])['in'], self.spots[node.id][0]
            if node.declared:
                missing = [name for index, name in names.items() if index not in node.inputs and index not in node.open]
                if missing and self.words.declaration_kind(node.row['id']) in SIGNALS:
                    raise SourceError(f"发送信号「{self.words.subject(node.row['id'])}」缺少参数：{'、'.join(missing)}。", line=line)
                continue
            values = fill_ins(node.row)
            for index in visible(node.row) if not assembly(node.row) else ():
                if index in node.inputs or index in node.open:
                    continue
                if names[index] in values:
                    value = values[names[index]] if values[names[index]] is not None else options(node.row['in'][index]).get('default')
                    if value is not None:
                        node.inputs[index] = Literal(value)
                elif node.id not in self.shared:
                    raise SourceError(f"「{node.row['zh']}」缺少输入「{names[index]}」。", line=line)

    def pin_type(self, link):
        return self.graph[link.node].pin_type('out', link.output)

    def partners(self, ident):
        """The nodes that read and write the same local variable, which all have its type."""
        for place, writers in self.shared.items():
            if ident == place or ident in writers:
                return [other for other in (place, *writers) if other != ident]
        return []

    def resolve_types(self):
        waiting = [node for node in self.graph.values() if not node.declared and generic_names(node.row)]
        users = {}
        for node in self.graph.values():
            for index, value in node.inputs.items():
                if isinstance(value, Link):
                    users.setdefault(value.node, []).append((node, index, value.output))
        for backward in (False, True):
            changed = True
            while changed:
                changed = False
                for node in waiting:
                    if len(node.types) == len(generic_names(node.row)):
                        continue
                    hints = self.hints.get(node.id, {})
                    known = {key: value for key, value in hints.items() if isinstance(key, tuple)}
                    for index, value in node.inputs.items():
                        found = self.pin_type(value) if isinstance(value, Link) else literal_type(value.value)
                        if found:
                            known['in', index] = found
                    if backward:
                        for user, index, output in users.get(node.id, ()):
                            found = user.pin_type('in', index)
                            if found:
                                known.setdefault(('out', output), found)
                    fixed = {name: value for name, value in hints.items() if isinstance(name, str) and value}
                    for other in self.partners(node.id):
                        fixed.update(self.graph[other].types)
                    found = infer(node.row, known)
                    if found is None and not fixed and None not in hints.values():
                        raise SourceError(f"「{node.row['zh']}」的类型对不上：{self.clash(node, known)}。", line=self.spots[node.id][0])
                    found = {name: value for name, value in {**(found or {}), **fixed}.items() if hints.get(name, value)}
                    if len(found) > len(node.types):
                        node.types, changed = found, True
        for node in self.graph.values():
            if hasattr(node, 'choices'):
                given = node.inputs.get(visible(node.row)[0], Constant(None))
                found = self.pin_type(given) if isinstance(given, Link) else literal_type(given.value)
                wanted = [self.gives] if self.gives else list(node.choices)
                if found not in wanted and (found or self.fresh):       # Stored graphs may leave the result open.
                    names = '或'.join(map(self.words.type_text, wanted))
                    raise SourceError(f"这张过滤器图要 return {names}，这里给出的是{self.words.type_text(found) if found else '没有类型的值'}。",
                                      line=self.spots[node.id][0])
                node.row = node.choices[found if found in wanted else wanted[0]]
                self.spots[node.id] = (*self.spots[node.id][:2], node.row['id'])

    def needs_list(self, node, index, token, value):
        """A server graph has no constant lists except the cases of a branch, so a list written out becomes a node."""
        return token.startswith('L<') and self.kind == 'server' and node.row['id'] not in SWITCH and not role(node.row) and bool(value.value)

    def add_list(self, node, index, token, value, line):
        items = value.value[1] if isinstance(value.value, Typed) else value.value
        made = self.new(self.row(self.calls['拼装列表']), ast.Constant(None, lineno=line, col_offset=self.spots[node.id][1]))
        order = visible(made.row)
        if len(items) > len(order):
            raise SourceError(f'一个列表最多直接写 {len(order)} 项，更长的请分几次接起来。', line=line)
        made.types = {'T': token[2:-1]}
        for position, item in zip(order, items):
            made.inputs[position] = Constant(self.stored(token[2:-1], item))
        made.inputs[0] = Constant(len(items))
        node.inputs[index] = Link(made.id, 0)

    def clash(self, node, known):
        """Which pins of a generic node disagree."""
        names = self.words.ports(node.row['id'])
        shown = [f"「{names[side][index]}」是{self.words.type_text(found)}" for (side, index), found in sorted(known.items())
                 if found and 'R<' in node.row[side][index][1]]
        return '，'.join(shown[:4])

    def resolve_constants(self):
        made = {}
        for node in self.graph.values():
            line = self.spots[node.id][0]
            for index, value in list(node.inputs.items()):
                token = node.pin_type('in', index)
                if token is None and isinstance(value, Link) and all(self.left_open(node, name) for name in generic_names(node.row)):
                    continue
                if token is None:
                    raise SourceError(f"「{node.row['zh']}」的类型没法确定，请给变量加上类型标注，或者写明 类型=\"整数\"。", line=line)
                if isinstance(value, Link):
                    self.check_link(node, index, value, token, line)
                else:
                    try:
                        if self.needs_list(node, index, token, value):
                            made[node.id, index] = token, value, line
                            continue
                        node.inputs[index] = Constant(self.stored(token, value.value))
                    except ValueError as exc:
                        name = self.words.ports(node.row['id'])['in'][index]
                        raise SourceError(f"「{node.row['zh']}」的「{name}」：{exc}", line=line) from exc
            missing = [name for name in generic_names(node.row) if name not in node.types and not self.left_open(node, name)] if not node.declared else []
            if missing:
                raise SourceError(f"「{node.row['zh']}」的类型没法确定，请给变量加上类型标注，或者写明 类型=\"整数\"。", line=line)
            if node.declared:
                if self.words.declaration_kind(node.row['id']) == MODIFY:
                    for index in range(2, len(node.row['in']), 2):
                        if index - 1 in node.inputs:
                            node.inputs.setdefault(index, Constant(True))
            else:
                for index, expected in automatic(node).items():
                    if expected is not None and assembly(node.row):
                        node.inputs.setdefault(index, Constant(expected))

        for (ident, index), (token, value, line) in made.items():
            self.add_list(self.graph[ident], index, token, value, line)

    def left_open(self, node, name):
        """Whether the text says that nobody has chosen this type yet."""
        return self.hints.get(node.id, {}).get(name, '') is None or node.row['id'] in WALKS and not node.inputs

    def check_link(self, node, index, value, token, line):
        found = self.pin_type(value)
        if found is None or plain(base(found)) == plain(base(token)):
            return
        source = self.graph[value.node]
        self.mismatches[node.id, index] = (f"「{source.row['zh']}」给出的是{self.words.type_text(found)}，"
                          f"「{node.row['zh']}」的「{self.words.ports(node.row['id'])['in'][index]}」要{self.words.type_text(token)}。", line)

    def stored(self, token, value):
        """A literal as the constant its pin stores, or a plain reason why it does not fit."""
        if isinstance(value, Typed):
            if plain(base(value[0])) != plain(base(token)):
                raise ValueError(f'这里要{self.words.type_text(token)}。')
            value = value[1]
        if token.startswith('L<'):
            if not isinstance(value, (list, tuple)):
                raise ValueError(f'这里要{self.words.type_text(token)}，写成 [ … ]。')
            return tuple(self.stored(token[2:-1], item) for item in value)
        if token.startswith('E<'):
            if isinstance(value, str) and not enum_values(token):
                raise ValueError('这个选项只能写编号。')
            return option_number(token, value)
        kind = CLASSES.get(plain(base(token)))
        if kind in (1, 2) and isinstance(value, str) and value.isdigit():
            value = int(value)          # a number of the level, which code may keep as text
        if kind is None:
            raise ValueError(f'{self.words.type_text(token)}只能来自别的节点，不能直接填写。')
        fits = {1: int, 2: int, 4: (int, float), 5: str, 6: (bool, int), 7: tuple}[kind]
        if not isinstance(value, fits) or isinstance(value, bool) and kind != 6 or kind == 7 and len(value) != 3:
            raise ValueError(f'这里要{self.words.type_text(token)}。')
        return float(value) if kind == 4 else int(value) if kind == 6 else value


__all__ = ['COMPOSITE', 'KINDS', 'Reader', 'SourceError', 'options']

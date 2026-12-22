"""Reads Graph Code into plain nodes, against the signals, structures and composites of the file it belongs to."""
import ast
from dataclasses import dataclass, field
import io
import re
import tokenize

from miliastra.native.graph_frame import ENTRY, EXIT, INPUTS, OUTPUT, frame_row, role
from miliastra.native.graph_ir import CLASSES, Constant, Link, Node, base
from miliastra.native.graph_text import (BRANCH, BREAKS, WAYS, OPERATORS, RANGES, RETURNS, SWITCH, WALKS, automatic, flow_node, visible)
from miliastra.native.graph_types import Typed, generic_names, infer, literal_type, stored_value
from miliastra.native.graph_words import (COMPOSITE, KINDS, LISTEN, MODIFY, PACK, SEND, SEND_SCRIPT, SIGNALS, UNPACK, assembly)
from node_table import enum_values, nodes, option_number, options, plain

CATEGORIES = {'server': 20000, 'filter': 20001, 'skill': 20002, 'creation_skill': 20002, 'creation_decision': 20007,
              'creation_status': 20007}
SIGNS = {ast.Add: '+', ast.Sub: '-', ast.Mult: '*', ast.Div: '/', ast.Eq: '==', ast.Gt: '>', ast.GtE: '>=', ast.Lt: '<',
         ast.LtE: '<=', ast.And: 'and', ast.Or: 'or'}
DECLARED_CALLS = {'发送信号': SEND, '向服务器节点图发送信号': SEND, '发送客户端脚本信号': SEND_SCRIPT, '拼装结构体': PACK,
                  '拆分结构体': UNPACK, '修改结构体': MODIFY}
STATEMENTS = {'While': 'while', 'AugAssign': '+=', 'With': 'with', 'Try': 'try', 'Raise': 'raise', 'Delete': 'del', 'Assert': 'assert',
              'FunctionDef': 'def', 'Global': 'global', 'Import': 'import', 'ImportFrom': 'import'}
SKIPPED = {'__init__', 'register_handlers'}


class SourceError(ValueError):
    def __init__(self, message, item=None, line=None):
        self.line = line or getattr(item, 'lineno', None)
        super().__init__(f'第 {self.line} 行：{message}' if self.line else message)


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
    def __init__(self, code, words, kind, composite=None):
        self.words, self.kind, self.graph, self.spots = words, kind, {}, {}
        self.methods, self.fields, self.lines, self.hints = {}, {}, code.splitlines(), {}
        try:
            self.tree = ast.parse(code)
        except SyntaxError as exc:
            raise SourceError(exc.msg, line=exc.lineno) from exc
        self.remarks = remarks(code)
        self.calls = words.vocabulary(kind)[0]
        self.symbols, self.composite, self.edge, self.scopes, self.closed = {}, composite, {}, [set()], {}
        self.mismatches = {}   # (node, input) -> why the link does not fit. An edit may keep one its graph already had.
        for name, ident in self.calls.items():
            row = nodes().get(ident)
            if row and row['zh'] in OPERATORS:
                self.symbols.setdefault(OPERATORS[row['zh']], ident)

    # ---- the file ----

    def read(self):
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
        for item in functions:
            before = max(self.graph, default=0)
            self.read_method(item, dict(shared))
            event = self.methods[item.name].event
            if event is not None and event > before:
                self.graph[event].note = self.remarks.get(min([item.lineno, *(found.lineno for found in item.decorator_list)]), '')
        self.resolve_flows()
        self.resolve_values()
        self.resolve_types()
        self.resolve_constants()
        return self.graph

    def read_method(self, item, env):
        method = self.method = self.methods[item.name]
        self.env, self.loop, self.scopes, self.closed = env, None, [set(env)], {}
        self.returns = item.returns
        parameters = item.args.args[1:]
        if item.name.startswith('on_') and not self.is_start(item):
            row = self.event_row(item)
            node = self.new(row, item)
            method.event = node.id
            self.pending = [(node.id, 0)]
            names = {name: index for index, name in self.words.ports(row['id'])['out'].items()}
            for position, parameter in enumerate(parameters):
                output = names.get(parameter.arg)
                if output is None and position < len(names) and re.sub(r'_\d+$', '', parameter.arg) in names:
                    output = names[re.sub(r'_\d+$', '', parameter.arg)]
                if output is None:
                    raise SourceError(f"「{row['zh']}」没有输出「{parameter.arg}」，可用：{'、'.join(names)}。", parameter)
                self.env[parameter.arg] = Link(node.id, output)
                self.scopes[0].add(parameter.arg)
                if parameter.annotation is not None:
                    self.hints.setdefault(node.id, {})['out', output] = self.annotation(parameter.annotation)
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
        for spelling in (name, re.sub(r'_\d+$', '', name)):
            row = self.row(self.calls[spelling]) if spelling in self.calls else None
            if row and row.get('flow_out') and not row.get('flow_in'):
                return row
        raise SourceError(f'没有「{name}」这个事件。', item)

    def plain_text(self, item):
        try:
            return ast.literal_eval(item)
        except ValueError as exc:
            raise SourceError('这里要直接写名称，不能用变量。', item) from exc

    def declaration(self, kind, subject, item):
        category = CATEGORIES[self.kind]
        for ident, row in self.words.rows.items():
            if self.words.declaration_kind(ident) != kind or self.words.category(ident) != category:
                continue
            if self.words.subject(ident) == subject:
                return {**row, 'id': ident}
        what = f'信号「{subject}」' if kind in SIGNALS else f'结构体「{self.words.structs.get(subject, subject)}」'
        raise SourceError(f'关卡里没有{what}在这类节点图里用的声明，请先在关卡中建好。', item)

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
        self.connect(node.id, into)
        self.pending = [(node.id, 0)] if node.row.get('flow_out') else []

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
        self.write_statement(item)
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
            node = self.new(self.builtin(BRANCH, item), item)
            self.give(node, visible(node.row)[0], test)
            self.connect(node.id)
            taken = self.inside(item.body, [(node.id, 0)])
            self.pending = taken + self.inside(item.orelse, [(node.id, 1)])
            return
        if isinstance(item, ast.For):
            return self.loop_statement(item)
        if isinstance(item, ast.Match):
            return self.match(item)
        if isinstance(item, ast.Return):
            if item.value is not None:
                self.method.returned = self.expression(item.value, self.annotation(self.returns))
                if self.method.name.startswith('on_'):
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
        self.name(item.target.id, Link(node.id, 0), item.target)
        self.scopes[-1].discard(item.target.id)
        outer, self.loop = self.loop, node.id
        self.inside(item.body, [(node.id, body)], [item.target.id])
        self.loop = outer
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

    def annotation(self, item):
        if item is None:
            return None
        text = item.value if isinstance(item, ast.Constant) else getattr(item, 'id', None)
        if not isinstance(text, str):
            raise SourceError('类型写成文字，例如 "整数"。', item)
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
        for target in targets:
            if isinstance(target, (ast.Tuple, ast.List)):
                for index, part in enumerate(target.elts):
                    if not (isinstance(part, ast.Name) and part.id == '_'):
                        self.store(part, self.pick(value, index, part))
            else:
                self.store(target, value)

    def pick(self, value, index, item):
        if isinstance(value, Whole):
            if index >= len(self.graph[value.node].row.get('out', ())):
                raise SourceError(f"「{self.graph[value.node].row['zh']}」没有第 {index + 1} 个输出。", item)
            return Link(value.node, index)
        if isinstance(value, (Result, Named)):
            return type(value)(value.name, index, item.lineno)
        raise SourceError('这个值不能拆成几个。', item)

    def store(self, target, value):
        if isinstance(target, ast.Name):
            self.name(target.id, value, target)
        elif isinstance(target, ast.Attribute) and self.is_self(target.value):
            if target.attr in self.fields and self.fields[target.attr] != value:
                raise SourceError(f'self.{target.attr} 只能赋值一次，请换个名字。', target)
            self.fields[target.attr] = value
        else:
            raise SourceError('赋值的左边写变量名或 self.名字。', target)

    def name(self, name, value, item):
        """A variable only names an output, so it cannot take another value depending on the way the flow goes."""
        if any(name in scope for scope in self.scopes[:-1]):
            raise SourceError(f'「{name}」在外层已经有值，不能在分支或循环里改。会变的值请存进节点图变量或局部变量。', item)
        self.env[name] = value
        self.scopes[-1].add(name)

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
            return Literal([self.constant(part) for part in item.elts])
        if isinstance(item, ast.Tuple):
            return Literal(tuple(float(self.constant(part)) for part in item.elts))
        if isinstance(item, ast.Name):
            if item.id not in self.env:
                raise SourceError(f'还没有定义「{item.id}」。', item)
            if len(self.closed.get(item.id, ())) > 1 and not any(item.id in scope for scope in self.scopes):
                raise SourceError(f'「{item.id}」在几个分支里取了不同的值，后面不能再用。会变的值请存进节点图变量或局部变量。', item)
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
                raise SourceError('比较写成 a == b、a > b 这样的单个判断。', item)
            return self.binary(SIGNS[type(item.ops[0])], [item.left, item.comparators[0]], item, hint)
        if isinstance(item, ast.Subscript):
            index = item.slice
            node = self.new(self.row(self.calls['获取列表对应值']), item)
            ports = {name: number for number, name in self.words.ports(node.row['id'])['in'].items()}
            self.give(node, next(number for name, number in ports.items() if '列表' in name), self.expression(item.value))
            self.give(node, ports['序号'], self.expression(index))
            return self.hinted(node, hint)
        if isinstance(item, ast.Call):
            return self.call(item, hint)
        raise SourceError('这种写法不能变成节点。', item)

    def binary(self, sign, operands, item, hint):
        if sign not in self.symbols:
            raise SourceError(f'这类节点图没有「{sign}」对应的节点。', item)
        return Whole(self.operation(self.symbols[sign], item, [self.expression(operand) for operand in operands], hint).id)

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

    def call(self, item, hint):
        if isinstance(item.func, ast.Attribute) and self.is_self(item.func.value):
            if item.func.attr not in self.methods or not self.returns_value(item.func.attr):
                raise SourceError(f'没有会返回值的方法 {item.func.attr}。', item)
            return Result(item.func.attr, None, item.lineno)
        if not isinstance(item.func, ast.Name):
            raise SourceError('这里只能调用节点或本类的方法。', item)
        name = item.func.id
        if name == 'len' and name not in self.calls:
            node = self.new(self.row(self.calls['获取列表长度']), item)
            self.give(node, visible(node.row)[0], self.expression(item.args[0]))
            return Whole(node.id)
        if name in DECLARED_CALLS and (name not in self.calls or any(
                keyword.arg in ('信号名', '结构体名') for keyword in item.keywords)):
            return Whole(self.call_node(item, self.declared_row(name, item), hint).id)
        if name in self.calls:
            return self.hinted(self.call_node(item, self.row(self.calls[name])), hint)
        try:
            token = self.words.type_token(name)
        except ValueError:
            raise SourceError(f'没有「{name}」这个节点，或者它不能用在这类节点图里。', item) from None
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
            subject = self.words.struct_ids.get(subject) or (int(subject) if str(subject).isdigit() else subject)
        return self.declaration(kind, subject, item)

    def call_node(self, item, row, hint=None):
        ports = {name: index for index, name in self.words.ports(row['id'])['in'].items()}
        values, kind, into = {}, None, 0
        positional = [argument for argument in item.args if not self.is_game(argument)]
        order = visible(row)
        if len(positional) > len(order):
            raise SourceError(f"「{row['zh']}」没有这么多输入。", item)
        for index, argument in zip(order, positional):
            values[index] = self.expression(argument)
        for keyword in item.keywords:
            if keyword.arg == '类型' and generic_names(row) and 'definition' not in row:
                kind = keyword.value
            elif keyword.arg == '流程入':
                entries = {name: index for index, name in self.words.ports(row['id'])['flow_in'].items()}
                into = entries.get(self.plain_text(keyword.value))
                if into is None:
                    raise SourceError(f"「{row['zh']}」的入口是：{'、'.join(entries)}。", keyword)
            elif keyword.arg in ('信号名', '结构体名') and 'definition' in row and keyword.arg not in ports:
                continue
            elif keyword.arg in ports:
                values[ports[keyword.arg]] = self.expression(keyword.value)
            else:
                shown = '、'.join(name for name in ports if not name.startswith('_'))
                raise SourceError(f"「{row['zh']}」没有输入「{keyword.arg}」，可用：{shown or '没有输入'}。", keyword)
        node = self.new(row, item)
        for index, value in values.items():
            self.give(node, index, value)
        self.type_keyword(node, kind)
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
        if value is not None:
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

    def pin_type(self, link):
        return self.graph[link.node].pin_type('out', link.output)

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
                    found = infer(node.row, known)
                    if found is None and not fixed and None not in hints.values():
                        raise SourceError(f"「{node.row['zh']}」两边的类型不一致。", line=self.spots[node.id][0])
                    found = {name: value for name, value in {**(found or {}), **fixed}.items() if hints.get(name, value)}
                    if len(found) > len(node.types):
                        node.types, changed = found, True
        for node in self.graph.values():
            if hasattr(node, 'choices'):
                given = node.inputs.get(visible(node.row)[0], Constant(None))
                found = self.pin_type(given) if isinstance(given, Link) else literal_type(given.value)
                node.row = node.choices.get(found, node.row)
                self.spots[node.id] = (*self.spots[node.id][:2], node.row['id'])

    def resolve_constants(self):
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
        if kind is None:
            raise ValueError(f'{self.words.type_text(token)}只能来自别的节点，不能直接填写。')
        fits = {1: int, 2: int, 4: (int, float), 5: str, 6: (bool, int), 7: tuple}[kind]
        if not isinstance(value, fits) or isinstance(value, bool) and kind != 6 or kind == 7 and len(value) != 3:
            raise ValueError(f'这里要{self.words.type_text(token)}。')
        return float(value) if kind == 4 else int(value) if kind == 6 else value


__all__ = ['COMPOSITE', 'KINDS', 'Reader', 'SourceError', 'options']

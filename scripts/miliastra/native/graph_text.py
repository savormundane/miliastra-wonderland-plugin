"""Writes a stored node graph as Graph Code.

Every node, constant and link of the graph has its place in the text, so graph_source.py can read the text back
into the same graph. Chains that several flows share, that loop back, or that hang beside another one on the same
output become methods called self.流程_…().
"""
from dataclasses import dataclass, field
import json
import keyword

from graph_language import assembly, identifier
from miliastra.native.graph_frame import ENTRY, EXIT, INPUTS, OUTPUT, role
from miliastra.native.graph_ir import Constant, Link
from miliastra.native.graph_types import Typed, generic_names, infer, literal_type
from miliastra.native.graph_words import MODIFY, SELECTORS, enum_text
from node_table import options

BRANCH, SWITCH = {2, 200056, 200125}, {3, 200264}
RANGES, WALKS = {5: (0, 1), 200079: (0, 1), 509: (0, 1), 200055: (1, 0)}, {509, 200055}  # node -> body, after
BREAKS = {6, 200080}
RETURNS = {200000, 200122}
OPERATORS = {
    '加法运算': '+', '减法运算': '-', '乘法运算': '*', '除法运算': '/', '是否相等': '==', '数值大于': '>', '数值大于等于': '>=',
    '数值小于': '<', '数值小于等于': '<=', '是否大于': '>', '是否大于等于': '>=', '是否小于': '<', '是否小于等于': '<=',
    '逻辑与运算': 'and', '逻辑或运算': 'or',
}
WAYS = '出口'  # self.出口: which way an event with several exits goes on
TYPED = {'Gid', 'Cfg', 'Pfb', 'Fct', 'Cred'}


def flow_node(row):
    return bool(row.get('flow_in') or row.get('flow_out'))


def operator(row):
    return None if 'definition' in row else OPERATORS.get(row['zh'])


def visible(row, side='in'):
    return [index for index, pin in enumerate(row.get(side, ())) if not options(pin).get('hidden')]


def used_slots(node):
    """How many inputs a list or dictionary assembly shows, which its hidden count repeats."""
    return max((index for index in node.inputs if index), default=0)


def automatic(node):
    """Hidden inputs that follow from the rest of the node, so the text leaves them out."""
    row = node.row
    first = next(iter(row.get('in', ())), None)
    if first and options(first).get('hidden') and first[0].casefold() == 'count':
        return {0: used_slots(node)}
    if row['id'] == 180 or row['id'] == 200022:  # 数据类型转换 carries the operator of its two types.
        return {index: None for index, pin in enumerate(row['in']) if options(pin).get('hidden')}
    plain = lambda value: tuple(map(float, value)) if isinstance(value, list) else value
    return {index: plain(options(pin).get('default')) for index, pin in enumerate(row.get('in', ())) if options(pin).get('hidden')}


@dataclass
class Statement:
    node: object = None           # the flow node, or None for a line of its own
    text: str = ''
    blocks: list = field(default_factory=list)   # [(what leads into it, Block)]
    before: list = field(default_factory=list)   # value nodes named on the lines above
    result: object = None         # the value node a line of its own returns or holds


@dataclass
class Block:
    statements: list = field(default_factory=list)


class Shared(Exception):
    """A node that is already written in place turns out to need a method of its own."""


class Writer:
    def __init__(self, graph, words, kind):
        self.graph, self.words, self.kind = graph, words, kind
        self.forced = set()
        self.reset()

    def reset(self):
        graph = self.graph
        self.incoming, self.uses = {}, {}
        for node in graph.values():
            for output, targets in node.flows.items():
                for target, into in targets:
                    self.incoming.setdefault(target, []).append((node.id, output, into))
            for index, given in node.inputs.items():
                if isinstance(given, Link):
                    self.uses.setdefault(given.node, []).append((node.id, index, given.output))
        self.methods = {}      # first node -> method name
        self.queue = []
        self.where = {}        # flow node -> (method, path of (block, position))
        self.taken = {}        # method -> names in use
        self.names = {}        # (node, output) -> how its value is written
        self.fields = set()    # self.… names in use
        self.bodies = {}
        self.trail = []

    # ---- flows ----

    def name_method(self, wanted):
        name, number = wanted, 2
        while name in self.bodies or name in self.methods.values():
            name, number = f'{wanted}_{number}', number + 1
        return name

    def method_for(self, ident):
        if ident not in self.methods:
            node = self.graph[ident]
            wanted = identifier(node.note) if 0 < len(node.note) <= 12 and identifier(node.note) else self.words.call_name(node, self.kind)
            self.methods[ident] = self.name_method('流程_' + wanted)
            self.queue.append(ident)
        return self.methods[ident]

    def entries(self, ident):
        return [edge for edge in self.incoming.get(ident, ()) if not (edge[2] == 1 and self.graph[ident].row['id'] in RANGES)]

    def reach(self, start, stop=None):
        seen, stack = set(), list(start)
        while stack:
            ident = stack.pop()
            if ident in seen or ident == stop:
                continue
            seen.add(ident)
            stack += [target for targets in self.graph[ident].flows.values() for target, _ in targets]
        return seen

    def meeting(self, ident, branches):
        """The node where every branch that goes on comes together again, if nothing else leads there."""
        order, queue, seen = [], [target for branch in branches for target in branch], set()
        while queue:
            current = queue.pop(0)
            if current in seen:
                continue
            seen.add(current)
            order.append(current)
            queue += [target for _, targets in sorted(self.graph[current].flows.items()) for target, _ in targets]
        ways = [self.reach(branch) for branch in branches if branch]
        for candidate in order:
            edges = self.entries(candidate)
            if len(edges) < 2 or role(self.graph[candidate].row) or candidate in self.methods or candidate in self.forced or candidate == ident:
                continue
            if sum(candidate in way for way in ways) < 2:
                continue
            inside = self.reach([target for branch in branches for target in branch], stop=candidate) | {ident}
            if ident in self.reach([candidate]) or any(source not in inside for source, _, _ in edges):
                continue
            if any(into for _, _, into in edges):
                continue
            # An edge that is one of several on its output cannot end a branch.
            if any(self.graph[source].flows[output][-1][0] != candidate for source, output, _ in edges):
                continue
            return candidate
        return None

    def chain(self, targets, block, follow, loop, path, method):
        """Write what an output leads to at the end of a block. follow: the node the text goes on with afterwards."""
        while True:
            for target, into in targets[:-1]:
                block.statements.append(self.call(target, into))
            if not targets:
                if follow is not None:
                    block.statements.append(Statement(text='continue' if loop else 'return'))
                return
            target, into = targets[-1]
            if target == follow and not into:
                return
            node = self.graph[target]
            if node.row['id'] in RANGES and into == 1 or role(node.row) or target in self.methods or target in self.where or target in self.forced or len(self.entries(target)) != 1:
                block.statements.append(self.call(target, into))
                if follow is not None:
                    block.statements.append(Statement(text='continue' if loop else 'return'))
                return
            targets = self.step(node, block, follow, loop, path, method, into)
            if targets is None:
                return

    def call(self, target, into):
        if role(self.graph[target].row) == EXIT:
            return Statement(text=f"{EXIT}({self.render(self.words.ports(self.graph[target].row['id'])['flow_in'][0])})")
        name = self.method_for(target)
        port = self.words.ports(self.graph[target].row['id'])['flow_in'].get(into) if into else None
        return Statement(text=f'self.{name}({port!r})' if port else f'self.{name}()')

    def step(self, node, block, follow, loop, path, method, into=0):
        """Write one flow node. Returns where its last output leads, or None when the block ends with it."""
        statement = Statement(node=node)
        here = (*path, (id(block), len(block.statements)))
        block.statements.append(statement)
        self.where[node.id] = method, here
        statement.into = into
        ident = node.row['id']
        flows = node.flows
        if ident in BREAKS and loop and flows == {0: [(loop, 1)]}:
            statement.text = 'break'
            return None

        def branch(label, output, after, inside=loop):
            inner = Block()
            statement.blocks.append((label, inner))
            self.chain(flows.get(output, []), inner, after, inside, (*here, output), method)

        outputs = len(node.row.get('flow_out', ()))
        if ident in RANGES:
            body, after = RANGES[ident]
            inner = Block()
            statement.blocks.append(('for', inner))
            self.chain(flows.get(body, []), inner, None, node.id, (*here, body), method)
            return flows.get(after, [])
        if outputs < 2:
            return flows.get(0, [])
        meeting = self.meeting(node.id, [[target for target, _ in targets] for targets in flows.values()])
        after = follow if meeting is None else meeting
        if ident in BRANCH:
            labels = [('if', 0), ('else', 1)]
        elif ident in SWITCH:
            cases = node.inputs.get(1)
            count = max([len(cases.value) if isinstance(cases, Constant) else 0, *flows])
            labels = [(index, index) for index in range(1, count + 1)] + [('_', 0)]
        else:
            labels = [(index, index) for index in range(outputs) if flows.get(index)]
        for label, output in labels:
            branch(label, output, after)
        return None if meeting is None else [(meeting, 0)] if self.claim(meeting) else None

    def claim(self, ident):
        """The meeting point follows its branches in the same block, whatever else leads there."""
        self.incoming[ident] = self.incoming[ident][:1]
        return True

    # ---- the whole graph ----

    def layout(self):
        while True:
            try:
                return self.arrange()
            except Shared as exc:
                self.forced.add(exc.args[0])
                self.reset()

    def arrange(self):
        roots = [node for node in self.graph.values() if flow_node(node.row) and not self.entries(node.id)]
        events = [node for node in roots if not node.row.get('flow_in')]
        loose = [node for node in roots if node.row.get('flow_in')]
        for node in events:
            entry = role(node.row) == ENTRY
            name = self.name_method(f"{ENTRY}_{self.words.ports(node.row['id'])['flow_out'][0]}" if entry else 'on_' + self.event_name(node))
            self.start(name, node, event=True)
        self.drain()
        for node in loose:
            if node.id not in self.where:
                name = self.name_method('未接入_' + self.words.call_name(node, self.kind))
                self.methods[node.id] = name
                self.start(name, node)
                self.drain()
        for node in self.graph.values():  # Loops nothing leads into.
            if flow_node(node.row) and node.id not in self.where and not role(node.row):
                self.method_for(node.id)
                self.drain()

    def drain(self):
        while self.queue:
            ident = self.queue.pop(0)
            if ident in self.where:
                raise Shared(ident)
            self.start(self.methods[ident], self.graph[ident])

    def start(self, name, node, event=False):
        block = Block()
        self.bodies[name] = {'node': node, 'event': event, 'block': block}
        self.taken[name] = set()
        if event:
            self.where[node.id] = name, ((id(block), -1),)
            targets = node.flows.get(0, [])
            if len(node.row['flow_out']) > 1:
                ways = Statement(text=f'match self.{WAYS}:')
                block.statements.append(ways)
                for output in sorted(output for output, found in node.flows.items() if found):
                    inner = Block()
                    ways.blocks.append((self.render(self.words.ports(node.row['id'])['flow_out'][output]), inner))
                    self.chain(node.flows[output], inner, None, None, ((id(block), 0), output), name)
                if not ways.blocks:
                    block.statements.pop()
                targets = None
        else:
            targets = self.step(node, block, None, None, (), name)
        if targets is not None:
            self.chain(targets, block, None, None, (), name)

    def event_name(self, node):
        if node.declared:
            subject = self.words.subject(node.row['id'])
            return '信号_' + (identifier(subject) or '未命名')
        return self.words.call_name(node, self.kind)

    # ---- values ----

    def place_values(self):
        """Decide for each value node whether it is written in place, named first, or shared between methods."""
        self.home, self.inline = {}, set()
        values = [ident for ident, node in self.graph.items() if not flow_node(node.row) and role(node.row) != INPUTS]
        remaining, order = set(values), []
        while remaining:
            ready = [ident for ident in values if ident in remaining
                     and not any(user in remaining for user, _, _ in self.uses.get(ident, ()))]
            if not ready:
                raise ValueError('取值节点互相引用，无法写成代码。')
            order += ready
            remaining -= set(ready)
        for ident in order:
            node = self.graph[ident]
            spots = [self.where[user] if user in self.where else self.home[user] for user, _, _ in self.uses.get(ident, ())]
            methods = {method for method, _ in spots}
            if len(methods) != 1:
                self.home[ident] = self.own_line(ident, bool(spots))
                continue
            path = spots[0][1]
            for _, other in spots[1:]:
                path = self.common(path, other)
            self.home[ident] = spots[0][0], path
            if len(spots) == 1 and self.can_inline(node):
                self.inline.add(ident)
        self.order = order

    def own_line(self, ident, shared):
        """A value several methods use, the result of a filter, or one nothing uses: a statement of its own."""
        node = self.graph[ident]
        if shared:
            name = self.name_method('数据_' + self.valid(self.value_name(node, 0)))
            self.names[ident] = f'self.{name}()'
        else:
            name = 'on_节点图开始' if node.row['id'] in RETURNS else '输出' if role(node.row) == OUTPUT else '未接入'
        body = self.bodies.setdefault(name, {'node': node, 'event': False, 'block': Block(), 'shared': shared})
        self.taken.setdefault(name, set())
        block = body['block']
        block.statements.append(Statement(result=ident))
        return name, ((id(block), len(block.statements) - 1),)

    @staticmethod
    def common(first, second):
        """The latest place that comes before both."""
        shared = []
        for one, two in zip(first, second):
            if one == two:
                shared.append(one)
                continue
            if isinstance(one, tuple) and isinstance(two, tuple) and one[0] == two[0]:
                shared.append(min(one, two))
            break
        while shared and not isinstance(shared[-1], tuple):
            shared.pop()
        return tuple(shared)

    def can_inline(self, node):
        return not node.note.strip() and not self.missing_types(node, None)

    def source_type(self, link):
        return self.graph[link.node].pin_type('out', link.output)

    def known_types(self, node):
        known = {}
        for index, given in node.inputs.items():
            if isinstance(given, Link):
                known['in', index] = self.source_type(given)
            elif index in visible(node.row):
                known['in', index] = literal_type(self.literal(node, index, given))
        return known

    def missing_types(self, node, annotation):
        """The generic types the text would not settle by itself."""
        names = generic_names(node.row)
        if not names or node.declared:
            return []
        known = self.known_types(node)
        if annotation:
            known['out', 0] = annotation
        if node.row['id'] in SWITCH and isinstance(node.inputs.get(1), Constant):
            known['in', 1] = literal_type(self.literal(node, 1, node.inputs[1]))
        found = infer(node.row, known) or {}
        return [name for name in names if name not in node.types or found.get(name) != node.types[name]]

    # ---- names ----

    @staticmethod
    def valid(wanted):
        return wanted if wanted and wanted.isidentifier() and not keyword.iskeyword(wanted) else '值'

    def new_name(self, method, wanted):
        taken = self.taken.setdefault(method, set())
        wanted = self.valid(wanted)
        name, number = wanted, 2
        while name in taken:
            name, number = f'{wanted}_{number}', number + 1
        taken.add(name)
        return name

    def new_field(self, wanted):
        wanted = self.valid(wanted)
        name, number = wanted, 2
        while name in self.fields:
            name, number = f'{wanted}_{number}', number + 1
        self.fields.add(name)
        return 'self.' + name

    def value_name(self, node, output):
        """A telling name: the variable a query reads, or the port."""
        name = self.words.ports(node.row['id'])['out'].get(output, '')
        for index, given in node.inputs.items():
            if isinstance(given, Constant) and isinstance(given.value, str) and given.value and len(node.row.get('out', ())) == 1:
                port = self.words.ports(node.row['id'])['in'].get(index, '')
                if '变量名' in port and identifier(given.value):
                    return identifier(given.value)
        return name

    def user_methods(self, ident):
        found = set()
        for user, _, _ in self.uses.get(ident, ()):
            found.add((self.where.get(user) or self.home[user])[0])
        return found

    def assign_names(self):
        self.whole = {}
        for name, body in self.bodies.items():
            node = body['node']
            if body['event']:
                self.name_outputs(node, name, event=True)
        for ident in self.reading_order():
            node = self.graph[ident]
            if ident in self.where:
                self.name_outputs(node, self.where[ident][0])
            elif ident not in self.names and ident not in self.inline and self.uses.get(ident):
                self.name_outputs(node, self.home[ident][0])

    def reading_order(self):
        def visit(block):
            for statement in block.statements:
                yield from statement.before
                if statement.result is not None:
                    yield statement.result
                if statement.node is not None:
                    yield statement.node.id
                for _, inner in statement.blocks:
                    yield from visit(inner)
        for body in self.bodies.values():
            yield from visit(body['block'])

    def name_outputs(self, node, method, event=False):
        used = sorted({output for _, _, output in self.uses.get(node.id, ())})
        outputs = range(len(node.row.get('out', ())))
        abroad = {output for output in used if any((self.where.get(user) or self.home[user])[0] != method
                                                   for user, _, out in self.uses[node.id] if out == output)}
        if event:
            shown = [output for output in outputs if output in used or not options(node.row['out'][output]).get('hidden')]
            for output in shown:
                self.names[node.id, output] = self.new_name(method, self.words.ports(node.row['id'])['out'][output])
            self.bodies[method]['params'] = {output: self.names[node.id, output] for output in shown}
            self.bodies[method]['fields'] = []
            for output in sorted(abroad):
                local = self.names[node.id, output]
                self.names[node.id, output, 'field'] = shared = self.new_field(local)
                self.bodies[method]['fields'].append((shared, local))
            return
        if not used:
            return
        if (len(outputs) > 3 or len(node.row.get('flow_out', ())) > 1) and node.row['id'] not in RANGES:
            wanted = self.words.call_name(node, self.kind) + '结果'
            self.whole[node.id] = self.new_field(wanted) if abroad else self.new_name(method, wanted)
            return
        for output in used:
            wanted = self.value_name(node, output)
            if output in abroad:
                self.names[node.id, output] = self.new_field(wanted)
            else:
                self.names[node.id, output] = self.new_name(method, wanted)

    # ---- expressions ----

    def literal(self, node, index, given):
        """A constant as the value its text shows."""
        found = node.pin_type('in', index)
        generic = not node.declared and 'R<' in node.row['in'][index][1]
        return self.shown(found, given.value, generic)

    def shown(self, token, value, generic):
        if token.startswith('L<'):
            items = [self.shown(token[2:-1], item, generic) for item in value or ()]
            return items if items or not generic else Typed((token, []))
        if token.startswith('E<'):
            return enum_text(token, value) or value
        if token == 'Bol':
            return bool(value)
        if generic and token in TYPED:
            return Typed((token, value))
        return value

    def render(self, value):
        if isinstance(value, Typed):
            token, content = value
            return f"{self.words.type_text(token)}({'' if isinstance(content, list) else self.render(content)})"
        if isinstance(value, list):
            return '[' + ', '.join(map(self.render, value)) + ']'
        if isinstance(value, str):
            return json.dumps(value, ensure_ascii=False)
        if isinstance(value, float):
            return repr(value)
        if isinstance(value, tuple):
            return '(' + ', '.join(map(self.render, value)) + ')'
        return repr(value)

    def value(self, link, method):
        ident, output = link.node, link.output
        node = self.graph[ident]
        if role(node.row) == INPUTS:
            return f"self.{INPUTS}.{self.words.ports(node.row['id'])['out'][output]}"
        if ident in self.inline:
            text = self.expression(node, method)
            return text if len(node.row['out']) == 1 else f"{text}.{self.words.ports(node.row['id'])['out'][output]}"
        if ident in self.whole:
            return f"{self.whole[ident]}.{self.words.ports(node.row['id'])['out'][output]}"
        if ident in self.names:
            many = len(node.row['out']) > 1
            return self.names[ident] + (f".{self.words.ports(node.row['id'])['out'][output]}" if many else '')
        shared = self.names.get((ident, output, 'field'))
        if shared and self.where[ident][0] != method:
            return shared
        return self.names[ident, output]

    def argument(self, node, index, method):
        given = node.inputs.get(index)
        if given is None:
            return 'None'
        if isinstance(given, Link):
            return self.value(given, method)
        return self.render(self.literal(node, index, given))

    def hidden_text(self, node, method):
        """Hidden inputs that hold something the rest of the node does not explain."""
        if node.declared:
            if self.words.declaration_kind(node.row['id']) != MODIFY:
                return []
            switches = {index: index - 1 in node.inputs for index in range(2, len(node.row['in']), 2)}
        else:
            switches = automatic(node)
        names = self.words.ports(node.row['id'])['in']
        result = []
        for index, expected in switches.items():
            given = node.inputs.get(index)
            if isinstance(given, Constant) and expected is not None and given.value == expected or given is None and not node.declared:
                continue
            if node.declared and (given is None and not expected or isinstance(given, Constant) and bool(given.value) == expected):
                continue
            if node.row['id'] in SWITCH or node.row['id'] in (180, 200022):
                continue
            if given is None:
                result.append(f'{names[index]}=False')
            elif isinstance(given, Link):
                result.append(f'{names[index]}={self.value(given, method)}')
            else:
                result.append(f'{names[index]}={self.render(self.shown(node.pin_type("in", index), given.value, False))}')
        return result

    def arguments(self, node, method, annotation=None, into=0):
        ident = node.row['id']
        names = self.words.ports(ident)['in']
        result = ['self.game']
        kind = self.words.declaration_kind(ident) if node.declared else None
        if kind in SELECTORS:
            subject = self.words.subject(ident)
            result.append(f"{SELECTORS[kind]}={self.render(subject if isinstance(subject, str) else self.words.struct_text(subject))}")
        shown = visible(node.row)
        if kind == MODIFY:
            shown = [index for index in shown if not index or index % 2]
        if not node.declared and assembly(node.row):
            result += [self.argument(node, index, method) for index in range(1, used_slots(node) + 1)]
        else:
            result += [f'{names[index]}={self.argument(node, index, method)}' for index in shown if index in node.inputs]
        result += self.hidden_text(node, method)
        if into:
            result.append(f"流程入={self.words.ports(ident)['flow_in'][into]!r}")
        missing = self.missing_types(node, annotation)
        if missing:
            result.append(self.type_argument(node))
        return result

    def type_argument(self, node):
        """None stands for a type nobody has chosen yet."""
        texts = [self.render(self.words.type_text(node.types[name])) if name in node.types else 'None'
                 for name in generic_names(node.row)]
        return '类型=' + (texts[0] if len(texts) == 1 else f"({', '.join(texts)})")

    def expression(self, node, method, annotation=None):
        sign = operator(node.row)
        shown = visible(node.row)
        if sign and len(shown) == 2 and all(index in node.inputs for index in shown) and not self.hidden_text(node, method) \
                and not self.missing_types(node, annotation):
            first, second = (self.operand(node, index, method) for index in shown)
            return f'{first} {sign} {second}'
        if node.row['zh'] == '逻辑非运算' and not node.declared and shown[0] in node.inputs and not self.hidden_text(node, method):
            return 'not ' + self.operand(node, shown[0], method)
        return self.call_text(node, method, annotation)

    def operand(self, node, index, method):
        text = self.argument(node, index, method)
        given = node.inputs[index]
        if isinstance(given, Link) and given.node in self.inline:
            source = self.graph[given.node]
            if self.expression(source, method) == text and text != self.call_text(source, method):
                return f'({text})'
        return text

    def call_text(self, node, method, annotation=None, into=0):
        name = self.words.call_name(node, self.kind)
        arguments = self.arguments(node, method, annotation, into)
        text = f"{name}({', '.join(arguments)})"
        return text

    # ---- lines ----

    def assignment(self, node, method, expression):
        """name = expression for a node whose outputs are used, or the bare expression."""
        if node.id in self.whole:
            return f'{self.whole[node.id]} = {expression(None)}'
        outputs = range(len(node.row.get('out', ())))
        named = [self.names.get((node.id, output)) for output in outputs]
        if not any(named):
            return expression(None)
        if len(named) == 1:
            token = node.pin_type('out', 0)
            return f'{named[0]}: "{self.words.type_text(token)}" = {expression(token)}'
        while not named[-1]:
            named.pop()
        return f"{', '.join(name or '_' for name in named)}{',' if len(named) == 1 else ''} = {expression(None)}"

    def attach_values(self):
        """Put every named value on the line before the first statement that needs it."""
        statements = {}

        def visit(block):
            for position, statement in enumerate(block.statements):
                statements[id(block), position] = statement
                for _, inner in statement.blocks:
                    visit(inner)
        for body in self.bodies.values():
            visit(body['block'])
        for ident in self.order:
            statement = statements[self.home[ident][1][-1]]
            if ident not in self.inline and statement.result != ident:
                statement.before.insert(0, ident)

    def lines(self, block, method, indent):
        result, pad = [], '    ' * indent
        for statement in block.statements:
            for ident in statement.before:
                result += self.value_lines(ident, method, pad)
            node = statement.node
            if statement.result is not None:
                result += self.result_lines(self.graph[statement.result], method, pad)
                continue
            if node is None:
                result.append(pad + statement.text)
                for label, inner in statement.blocks:
                    result += [f'{pad}    case {label}:'] + self.lines(inner, method, indent + 2)
                continue
            result += self.notes(node, pad)
            if statement.text:
                result.append(pad + statement.text)
                continue
            result += self.flow_lines(statement, node, method, indent)
        return result or [pad + 'pass']

    def notes(self, node, pad):
        return [f'{pad}# {line}' for line in node.note.splitlines() if line.strip()]

    def result_lines(self, node, method, pad):
        if self.bodies[method].get('shared'):
            token = node.pin_type('out', 0) if len(node.row['out']) == 1 else None
            if token and self.missing_types(node, None) and not self.missing_types(node, token):
                self.bodies[method]['returns'] = token
            else:
                token = None
            text = 'return ' + self.expression(node, method, token)
        elif role(node.row) == OUTPUT:
            text = f"{OUTPUT}({self.render(self.words.ports(node.row['id'])['in'][0])}, {self.argument(node, 0, method)})"
        elif node.row['id'] in RETURNS:
            text = 'return ' + self.argument(node, visible(node.row)[0], method)
        else:
            text = self.expression(node, method)
        return self.notes(node, pad) + [pad + text]

    def value_lines(self, ident, method, pad):
        node = self.graph[ident]
        return self.notes(node, pad) + [pad + self.assignment(node, method, lambda token: self.expression(node, method, token))]

    def flow_lines(self, statement, node, method, indent):
        pad, ident = '    ' * indent, node.row['id']
        blocks = dict((label, inner) for label, inner in statement.blocks)
        into = getattr(statement, 'into', 0)
        if ident in RANGES:
            shown = visible(node.row)
            name = self.names.get((node.id, 0), '_')
            local = self.new_name(method, name.removeprefix('self.')) if name.startswith('self.') else name
            if ident in WALKS:
                source = self.argument(node, shown[0], method)
                if shown[0] not in node.inputs and node.types:
                    source = self.words.type_text(node.pin_type('in', shown[0])) + '()'
            else:
                source = f"range({', '.join(self.argument(node, index, method) for index in shown)})"
            result = [f'{pad}for {local} in {source}:']
            if local != name and name != '_':
                result.append(f'{pad}    {name} = {local}')
            return result + self.lines(blocks['for'], method, indent + 1)
        if ident in BRANCH:
            result = [f'{pad}if {self.argument(node, visible(node.row)[0], method)}:'] + self.lines(blocks['if'], method, indent + 1)
            if blocks['else'].statements:
                result += [f'{pad}else:'] + self.lines(blocks['else'], method, indent + 1)
            return result
        if ident in SWITCH:
            cases = node.inputs.get(1)
            values = self.literal(node, 1, cases) if isinstance(cases, Constant) else []
            values = [] if isinstance(values, Typed) else values
            subject = self.argument(node, 0, method)
            if self.missing_types(node, None):
                subject = f"{self.words.call_name(node, self.kind)}(self.game, {subject}, {self.type_argument(node)})"
            result = [f'{pad}match {subject}:']
            for label, inner in statement.blocks:
                if label == '_' and not inner.statements and values:
                    continue
                shown = '_' if label == '_' else self.render(values[label - 1]) if label <= len(values) else f'出口({label})'
                result += [f'{pad}    case {shown}:'] + self.lines(inner, method, indent + 2)
            return result
        if len(node.row.get('flow_out', ())) > 1:
            ports = self.words.ports(ident)['flow_out']
            result, call = [], self.call_text(node, method, None, into)
            if node.id in self.whole:
                result.append(f'{pad}{self.whole[node.id]} = {call}')
                call = self.whole[node.id]
            result.append(f'{pad}match {call}:')
            for label, inner in statement.blocks:
                result += [f'{pad}    case {self.render(ports[label])}:'] + self.lines(inner, method, indent + 2)
            if not statement.blocks:
                result += [f'{pad}    case _:', f'{pad}        pass']
            return result
        return [pad + self.assignment(node, method, lambda token: self.call_text(node, method, token, into))]

    def write(self):
        """The methods of the graph's class, one list of lines each."""
        self.layout()
        self.place_values()
        self.attach_values()
        self.assign_names()
        result = []
        for name, body in self.bodies.items():
            node, lines = body['node'], []
            if body['event']:
                parameters = [f'{param}: "{self.words.type_text(node.pin_type("out", output))}"'
                              for output, param in body['params'].items()]
                lines += self.notes(node, '    ')
                if node.declared:
                    lines.append(f"    @监听信号({self.render(self.words.subject(node.row['id']))})")
                lines.append(f"    def {name}({', '.join(['self', *parameters])}):")
                lines += [f'        {shared} = {local}' for shared, local in body['fields']]
                inside = self.lines(body['block'], name, 2)
                if body['fields'] and not body['block'].statements:
                    inside = []
                lines += inside
            else:
                inside = self.lines(body['block'], name, 2)
                returns = f' -> "{self.words.type_text(body["returns"])}"' if body.get('returns') else ''
                lines += [f'    def {name}(self){returns}:', *inside]
            result.append(lines)
        return result

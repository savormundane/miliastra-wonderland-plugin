"""A composite written as a class of its own, as the pins of its node and the graph inside it.

The class says its pins with 流程入, 流程出, 数据入 and 数据出. For the reader each entry becomes a method 入口_…, a
parameter becomes self.输入.…, and what leaves the composite becomes 流程出("…") and 数据出("…", 值).
"""
import ast
from dataclasses import dataclass, field

from graph_language import port_identifier
from miliastra.native.graph_frame import ENTRY, EXIT, INPUTS, OUTPUT
from miliastra.native.graph_source import SourceError

MARKS = {'流程入': 'flow_in', '流程入引脚': 'flow_in', '流程出': 'flow_out', '流程出引脚': 'flow_out', '数据入': 'in', '数据出': 'out'}
SIDES = ('flow_in', 'flow_out', 'in', 'out')


@dataclass
class Composite:
    name: str
    call: str                                      # the class name, by which graphs use it
    tree: ast.Module
    pins: dict = field(default_factory=lambda: {side: [] for side in SIDES})   # side -> [(name, type text)]
    entries: dict = field(default_factory=dict)    # method -> name of its way in

    def pin(self, side, name, kind, item):
        known = dict(self.pins[side])
        if name not in known:
            self.pins[side].append((name, kind))
        elif kind and known[name] != kind:
            raise SourceError(f'复合节点的端口「{name}」写了两种类型：{known[name]} 和 {kind}。', item)


def mark(item):
    """(side, name, type, variable) of a line that declares a pin."""
    call = item.value if isinstance(item, ast.Expr) else None
    if not isinstance(call, ast.Call) or getattr(call.func, 'id', None) not in MARKS:
        return None
    side = MARKS[call.func.id]
    try:
        given = [ast.literal_eval(value) for value in call.args]
        named = {keyword.arg: ast.literal_eval(keyword.value) for keyword in call.keywords}
    except ValueError as exc:
        raise SourceError('端口的名称和类型要直接写成文字。', item) from exc
    name = given[0] if given else named.get('pin_name', call.func.id[:3] if side.startswith('flow') else None)
    if not isinstance(name, str) or not name:
        raise SourceError('端口要写名称。', item)
    return side, name, given[1] if len(given) > 1 else named.get('pin_type') if not side.startswith('flow') else None, named.get('variable')


def call(item, name, *values):
    made = ast.Expr(ast.Call(ast.Name(name, ast.Load()), list(values), []))
    return ast.fix_missing_locations(ast.copy_location(made, item))


class Inner(ast.NodeTransformer):
    """The body of one entry, with its pins in the reader's form."""

    def __init__(self, parameters, way_out):
        self.parameters, self.way_out, self.loops = parameters, way_out, 0

    def visit_Name(self, item):
        if item.id not in self.parameters or not isinstance(item.ctx, ast.Load):
            return item
        source = ast.Attribute(ast.Name('self', ast.Load()), INPUTS, ast.Load())
        return ast.fix_missing_locations(ast.copy_location(ast.Attribute(source, self.parameters[item.id], ast.Load()), item))

    def visit_For(self, item):
        self.loops += 1
        self.generic_visit(item)
        self.loops -= 1
        return item

    def visit_Return(self, item):
        if item.value is not None:
            raise SourceError('复合节点只能在方法最后 return 结果。', item)
        return [call(item, EXIT, ast.Constant(port_identifier(self.way_out))), item] if self.way_out else item

    def visit_Expr(self, item):
        found = mark(item)
        if found is None:
            return self.generic_visit(item)
        if found[0] != 'flow_out':
            return ast.copy_location(ast.Pass(), item)
        leave = call(item, EXIT, ast.Constant(port_identifier(found[1])))
        return leave if self.loops else [leave, ast.copy_location(ast.Return(), item)]


def read_composite(code, head):
    """The composite a file defines, ready to be read into a level."""
    tree = ast.parse(code)
    classes = [item for item in tree.body if isinstance(item, ast.ClassDef)]
    if len(classes) != 1:
        raise SourceError('一个文件写一个复合节点，也就是一个 class。', line=1)
    found = Composite(head['node_name'], classes[0].name, tree)
    methods = [item for item in classes[0].body if isinstance(item, ast.FunctionDef) and any(
        getattr(getattr(one, 'func', one), 'id', None) == 'flow_entry' for one in item.decorator_list)]
    if not methods:
        raise SourceError('复合节点至少要有一个标了 @flow_entry() 的方法。', classes[0])
    for method in methods:
        convert(found, method)
    for side, pins in found.pins.items():
        spelled = [port_identifier(name) for name, _ in pins]
        if len(set(spelled)) != len(spelled):
            raise SourceError(f"复合节点有重名的端口：{'、'.join(spelled)}。", classes[0])
    if not found.pins['flow_in'] and not found.pins['out']:
        raise SourceError('复合节点要有流程入，或者至少一个数据出。', classes[0])
    classes[0].decorator_list = []
    return found


def convert(found, method):
    marks = [(item, mark(item)) for item in ast.walk(method) if isinstance(item, ast.Expr) and mark(item)]
    marks.sort(key=lambda pair: pair[0].lineno)
    ways_in = [one[1] for _, one in marks if one[0] == 'flow_in']
    if len(ways_in) > 1:
        raise SourceError('一个方法只写一个流程入，多个入口请分成几个方法。', method)
    written = {one[1]: one[2] for _, one in marks if one[0] == 'in'}
    for parameter in method.args.args[1:]:
        kind = parameter.annotation.value if isinstance(parameter.annotation, ast.Constant) else None
        kind = written.pop(parameter.arg, None) or kind
        if not kind:
            raise SourceError(f'参数「{parameter.arg}」要写类型，例如 {parameter.arg}: "整数"。', parameter)
        found.pin('in', parameter.arg, kind, parameter)
    if written:
        raise SourceError(f"数据入「{next(iter(written))}」要同时写成方法的参数。", method)
    for name in ways_in:
        found.pin('flow_in', name, None, method)
    # A way out named inside a branch is taken there. The first one named only at the top is taken at the end.
    inside = {one[1] for item, one in marks if one[0] == 'flow_out' and item not in method.body}
    first_out = next((one[1] for item, one in marks if one[0] == 'flow_out' and item in method.body and one[1] not in inside), None)
    outputs = []
    for item, (side, name, kind, variable) in marks:
        if side == 'flow_out':
            found.pin('flow_out', name, None, item)
        elif side == 'out':
            if not kind:
                raise SourceError(f'数据出「{name}」要写 pin_type，例如 pin_type="整数"。', item)
            found.pin('out', name, kind, item)
            outputs.append((item, name, variable))
    ending = method.body.pop() if isinstance(method.body[-1], ast.Return) else None
    results = [] if ending is None or ending.value is None else list(ending.value.elts) if isinstance(ending.value, ast.Tuple) else [ending.value]
    if results and len(results) != len(outputs):
        raise SourceError(f'return 了 {len(results)} 个值，数据出写了 {len(outputs)} 个。', ending)
    inner = Inner({name: name for name in (parameter.arg for parameter in method.args.args[1:])}, first_out)
    top = [item for item, one in marks if item in method.body]
    body = [ast.copy_location(ast.Pass(), item) if item in top else inner.visit(item) for item in method.body]
    body = [line for part in body for line in (part if isinstance(part, list) else [part])]
    for position, (item, name, variable) in enumerate(outputs):
        value = ast.copy_location(ast.Name(variable, ast.Load()), item) if variable else results[position] if results else None
        if value is None:
            raise SourceError(f'数据出「{name}」没有值，请写 variable="变量名" 或者在最后 return。', item)
        body.append(call(ending or item, OUTPUT, ast.Constant(port_identifier(name)), inner.visit(value)))
    if first_out:
        body.append(call(ending or method.body[-1], EXIT, ast.Constant(port_identifier(first_out))))
    method.body = body
    method.args.args, method.decorator_list = method.args.args[:1], []
    found.entries[method.name] = ways_in[0] if ways_in else None
    method.name = f'{ENTRY}_{port_identifier(ways_in[0])}' if ways_in else method.name


__all__ = ['Composite', 'read_composite']

"""Finishes compiled graphs so that every builtin node is stored the way the editor stores it.

Server graphs: a node with generic ports gets the kernel its types stand for.
Skill and filter graphs: the bundled compiler writes them in the server's form. This pass keeps what the author
chose (types, constants and links) and writes each node again from the node table: fixed kernel, client type
numbers, every input including the hidden ones, and the execution pin.
"""
import re
import struct

from level_authoring import integer, msg, pack
from level_inventory import container, fields, vals
from miliastra.native.core import get, model, put, ref, rewrite, slot
from miliastra.native.ports import CLIENT_CONVERSIONS
from node_table import (SIDES, CLIENT_TYPES, SERVER_TYPES, choice, fill, nodes, option_number, options, plain,
                        specialisations, split_types)

SHELL = 22000
# Send Signal, Monitor Signal and the structure nodes.
DECLARED = range(300000, 300006)
# Which node family each graph kind stores its nodes in: boolean and integer filters, then skills.
FAMILIES = {20001: 20001, 20006: 20001, 20002: 20002}
KINDS = {20001: ('filter', '过滤器节点图'), 20002: ('skill', '技能节点图')}
# The compiler writes `match` as the server's branch node.
SERVER_BRANCH, BRANCH = 3, 200264
START, CONVERT, MATCH_ENUM, LAUNCH = 200042, 200022, 200005, 200052
# Variable nodes mark the value type of a dictionary differently from dictionary nodes.
VARIABLE_NODES = {200016, 200081, 200082}
CLASSES = {'Gid': 1, 'Fct': 1, 'Cfg': 1, 'Pfb': 1, 'Cred': 1, 'Int': 2, 'Flt': 4, 'Str': 5, 'Bol': 6,
           'Enum': 6, 'Vec': 7}
LIST, MAP, VARIANT = 10002, 10003, 10000
SERVER_NAMES = {number: name for name, number in SERVER_TYPES.items()}


def descriptor(name):
    number = CLIENT_TYPES[name]
    return msg(4, integer(1, 2) + msg(101, integer(2, number)))


def map_types(token):
    key, value = split_types(token[2:-1])
    return integer(1, CLIENT_TYPES[plain(key)]) + integer(2, CLIENT_TYPES[plain(value)]) + integer(4, 1)


def blank(token, *, output=False):
    """The value of a pin nobody filled in."""
    name = plain(token)
    if name == 'D':
        binding = msg(101, map_types(token) + integer(5, 2))
        return (integer(1, MAP) + msg(4, integer(1, 2) + msg(101, integer(2, CLIENT_TYPES['D']) + integer(3, 2) + binding))
                + msg(112))
    if name.startswith('L<'):
        return descriptor(name) if output else integer(1, LIST) + descriptor(name) + msg(109)
    kind = CLASSES.get(name)
    if kind is None:
        return descriptor(name)
    return integer(1, kind) + descriptor(name) + msg(100 + kind, msg(1) if name == 'Vec' else b'')


def vector(components):
    """The editor leaves zero components out."""
    return msg(1, b''.join(msg_float(field, number) for field, number in enumerate(components, 1) if number))


def present(content):
    """A value without its zero numbers and empty texts, which the editor leaves out."""
    return b''.join(raw for _, _, value, raw in fields(content) if value not in (0, b'', bytes(4)))


def msg_float(field, number):
    return bytes([field << 3 | 5]) + struct.pack('<f', number)


def literal(token, number):
    """A value the table itself gives, such as the operator a comparison node carries."""
    name = plain(token)
    kind = CLASSES[name]
    if name == 'Vec':
        return integer(1, kind) + descriptor(name) + msg(107, vector(number))
    return integer(1, kind) + descriptor(name) + msg(100 + kind, integer(1, number) if number else b'')


def convert(token, value):
    """An author's constant with its type renumbered. Entities have no constant of their own."""
    name = plain(token)
    kind = get(value, 1, 0)
    if kind == VARIANT:
        return convert(token, get(get(value, 110, default=b''), 2, default=b''))
    if name in ('Ety', 'D', 'Struct'):
        raise ValueError(f'{name} 类型的端口只能连线，不能填写常量。')
    if name.startswith('L<'):
        items = [convert(name[2:-1], item) for item in vals(fields(get(value, 109, default=b'')), 1)]
        return integer(1, LIST) + integer(2, 1) + descriptor(name) + msg(109, b''.join(msg(1, item) for item in items))
    if token.startswith('E<'):
        value = selected(token, value)
    expected = CLASSES[name]
    if kind != expected:
        raise ValueError(f'填写的常量与端口类型 {name} 不符。')
    content = get(value, 100 + kind, default=b'')
    if name == 'Vec':
        content = rewrite(content, 1, present)
    else:
        content = present(content)
    return integer(1, kind) + integer(2, 1) + descriptor(name) + msg(100 + kind, content)


def selected(token, value):
    """An enum constant on a generic port. The compiler could not know the enum yet and left the option's name."""
    number = option_number(token, get(get(value, 106, default=b''), 1, 0, 0))
    return put(value, 106, integer(1, number) if number else b'')


def variant(row, token, types, inner):
    position = choice(row, token, types)
    filled = fill(token, types)
    pair = b''
    if filled.startswith('D<'):
        marker = integer(5, 1 if row['id'] in VARIABLE_NODES else 2)
        pair = msg(5, integer(4, 1) + msg(100, msg(1, integer(1, MAP) + msg(102, map_types(filled) + marker))))
    return integer(1, VARIANT) + integer(2, 1) + msg(
        110, (integer(1, position) if position else b'') + msg(2, inner) + pair)


def conversion(types):
    """Data Type Conversion carries the operator its two types stand for."""
    wanted = CLIENT_TYPES[plain(types['K'])], CLIENT_TYPES[plain(types['V'])]
    number = next((number for number, pair in CLIENT_CONVERSIONS.items() if pair == wanted), None)
    if number is None:
        raise ValueError(f"数据类型转换不支持从 {types['K']} 到 {types['V']}。")
    return integer(1, VARIANT) + msg(110, integer(1, 2 ** 64 - 1) + msg(2, literal('E<200009>', number)))


def signature(kind, index):
    return integer(1, kind) + (integer(2, index) if index else b'')


def pin(kind, shell, kernel, body):
    return msg(4, msg(1, signature(kind, shell)) + msg(2, signature(kind, kernel)) + body)


def kernel_index(row, side, index):
    pins = row.get(side, ())
    return options(pins[index]).get('kernel', index) if index < len(pins) else index


def type_message(token):
    return integer(4, CLIENT_TYPES[plain(token)])


def execution(ident, token):
    if token:
        body = msg(3, blank(token)) + type_message(token)
    else:
        body = msg(3, msg(4, integer(1, 2) + msg(101)))
    return pin(5, 0, 0, body + msg(6, integer(1, 5) + integer(2, 1) + msg(100, integer(1, ident))))


def kernel(row, types):
    for number, fixed in specialisations(row['id']).items():
        if fixed == types:
            return number
    return row.get('kernel')


def store(row, category, types, values, links, flows):
    """The locator and pins of one node.

    types: chosen generic types; values: input index -> client value; links: input index -> stored link messages;
    flows: output flow index -> stored link messages.
    """
    ident = row['id']
    locator = lambda number: (integer(1, 10001) + integer(2, category) + integer(3, SHELL)
                              + (integer(5, number) if number else b''))
    result = [msg(2, locator(ident)), msg(3, locator(kernel(row, types)))]
    for index in sorted(flows):
        result.append(pin(2, index, kernel_index(row, 'flow_out', index), b''.join(msg(5, link) for link in flows[index])))
    for side, kind in (('in', 3), ('out', 4)):
        for index, entry in enumerate(row.get(side, ())):
            token = fill(entry[1], types)
            marks = options(entry)
            value = values.get(index) if side == 'in' else None
            if row['id'] == CONVERT and entry[0] == 'op':
                result.append(pin(kind, index, index, msg(3, conversion(types)) + type_message(token)))
                continue
            if row['id'] == LAUNCH and token == 'Pfb':  # The editor's own picker for the projectile.
                picker = msg(3, integer(1, 3) + msg(102, integer(1, 50000)))
                value = blank(token) if value is None else value
                cut = value.index(descriptor(token))
                value = value[:cut] + picker + value[cut:]
            if value is None:
                value = (literal(token, marks['default']) if marks.get('hidden') and 'default' in marks
                         else blank(token, output=side == 'out'))
            if token != entry[1]:
                value = variant(row, entry[1], types, value)
            connected = b''.join(msg(5, link) for link in links.get(index, ())) if side == 'in' else b''
            result.append(pin(kind, index, marks.get('kernel', index), msg(3, value) + type_message(token) + connected))
    for token in row.get('exec', ()):
        result.append(execution(ident, token))
    return b''.join(result)


def server_type(value, number):
    """The type name of a pin in the server's form. A dictionary names its two types in its value."""
    if number == SERVER_TYPES['D']:
        inner = value
        while get(inner, 1, 0) == VARIANT:
            inner = get(get(inner, 110, default=b''), 2, default=b'')
        pair = get(get(get(inner, 4, default=b''), 100, default=b''), 101, default=b'')
        names = [SERVER_NAMES.get(get(pair, field, 0)) for field in (1, 2)]
        return f'D<{names[0]},{names[1]}>' if all(names) else None
    return SERVER_NAMES.get(number)


def infer(row, pins, enum_of):
    """The types chosen for a generic node, read from its pins."""
    types = {}
    for side, kind in (('out', 4), ('in', 3)):
        for index, entry in enumerate(row.get(side, ())):
            stored = pins.get((kind, index))
            if stored is None or 'R<' not in entry[1]:
                continue
            found = server_type(get(stored, 3, default=b''), get(stored, 4, 0))
            if found is None:
                continue
            if entry[1].startswith('R<'):
                types.setdefault(entry[1][2], found)
            elif entry[1].startswith('L<R<') and found.startswith('L<'):
                types.setdefault(entry[1][4], found[2:-1])
            elif entry[1].startswith('D<') and found.startswith('D<'):
                key, value = split_types(found[2:-1])
                types.setdefault('K', key)
                types.setdefault('V', value)
    if 'Enum' in types.values():
        found = {enum_of(link) for index in range(len(row['in'])) for link in vals(fields(pins.get((3, index), b'')), 5)}
        if len(found - {None}) != 1:
            raise ValueError('枚举匹配需要连接一个枚举输出，才能确定比较的是哪种枚举。')
        types['T'] = (found - {None}).pop()
    return types


def lookups(raw, *, client=False):
    """How to find the builtin node a link leads to, and the enum it carries."""
    records, table = {get(n, 1, 0): n for n in vals(fields(raw), 3)}, nodes()

    def builtin(n):
        generic = get(n, 2, default=b'') if n is not None else b''
        if not generic or get(generic, 1, 0) != 10001:
            return None
        return table.get(BRANCH if client and ref(generic) == SERVER_BRANCH else ref(generic))

    def enum_of(link):
        row = builtin(records.get(get(link, 1, 0)))
        index = get(get(link, 2, default=b''), 2, 0, 0)
        return row['out'][index][1] if row and row['out'][index][1].startswith('E<') else None

    return records, builtin, enum_of


def stored_pins(n):
    """A node without the pins the editor never stores: execution inputs and outputs that lead nowhere."""
    def kept(p):
        kind = slot(p)[0]
        return kind != 1 and (kind != 2 or vals(fields(p), 5))

    return b''.join(raw for number, _, value, raw in fields(n) if number != 4 or kept(value))


def fix_kernels(raw):
    """One generated server graph whose generic nodes name the kernel of the types they use."""
    _, builtin, enum_of = lookups(raw)

    def node(n):
        n = stored_pins(n)
        row = builtin(n)
        if row is None or row['side'] != 'server' or not row.get('kernels'):
            return n
        pins = {slot(p): p for p in vals(fields(n), 4)}
        try:
            types = infer(row, pins, enum_of)
            number = next((kernel for kernel, fixed in specialisations(row['id']).items() if fixed == types), None)
            if number is None:
                return n  # Structures have no kernel of their own; their binding comes from the declaration.

            def generic(p):
                kind, index = slot(p)
                side = SIDES.get(kind)
                if get(p, 4) == SERVER_TYPES['Snapshot']:  # Only ever linked, so the editor stores no value.
                    return b''.join(record for number, _, _, record in fields(p) if number != 3)
                if side is None or index >= len(row.get(side, ())) or get(p, 3) is None:
                    return p
                token, value = row[side][index][1], get(p, 3)
                if 'R<' not in token or get(value, 1, 0) != VARIANT:
                    return p
                inner, position = get(value, 110, default=b''), choice(row, token, types)
                if fill(token, types).startswith('E<') and filled(value):
                    inner = put(inner, 2, selected(fill(token, types), get(inner, 2)))
                rest = b''.join(record for number, _, _, record in fields(inner) if number != 1)
                return put(p, 3, put(value, 110, (integer(1, position) if position else b'') + rest))

            return put(rewrite(n, 4, generic), 3, put(get(n, 3, default=get(n, 2)), 5, number, 0))
        except ValueError as exc:
            raise ValueError(f"节点「{row['zh']}」：{exc}") from exc

    return rewrite(raw, 3, node)


def lower_graph(raw):
    """One generated client graph with every builtin node in the editor's form."""
    family = FAMILIES.get(get(get(raw, 1, default=b''), 2, 0))
    if family is None:
        return raw
    graph_kind, graph_name = KINDS[family]
    records, builtin, enum_of = lookups(raw, client=True)

    def relink(link, side):
        """Links name both pins of the peer, so they follow the peer's kernel order too."""
        row = builtin(records.get(get(link, 1, 0)))
        shell = get(link, 2, default=b'')
        if row is None:
            return link
        kind, index = get(shell, 1, 0), get(shell, 2, 0, 0)
        if kind == 1 and index >= len(row['flow_in']):
            raise ValueError(f"连到的「{row['zh']}」不能中途跳出；需要 break 时请改用 for … in range(…)。")
        return integer(1, get(link, 1, 0)) + msg(2, signature(kind, index)) + msg(
            3, signature(kind, kernel_index(row, side, index)))

    def node(n):
        row = builtin(n)
        if row is None or row['side'] != 'client':
            return n
        if row['id'] == START and graph_kind == 'filter':
            return None  # The compiler's entry; a filter only computes what it returns.
        if graph_kind not in row['graphs']:
            raise ValueError(f"节点「{row['zh']}」不能用在{graph_name}里。")
        pins = {slot(p): p for p in vals(fields(n), 4)}
        try:
            types = infer(row, pins, enum_of)
            if set(row.get('choices', ())) - set(types):
                raise ValueError('无法确定泛型端口的类型，请给变量加上类型标注。')
            links, flows, values = {}, {}, {}
            for (kind, index), stored in pins.items():
                connected = vals(fields(stored), 5)
                if kind == 2 and connected:
                    flows[index] = [relink(link, 'flow_in') for link in connected]
                elif kind == 3:
                    if connected:
                        if options(row['in'][index]).get('literal'):
                            raise ValueError(f"「{row['in'][index][0]}」只能填写常量，不能连线。")
                        links[index] = [relink(link, 'out') for link in connected]
                    elif filled(get(stored, 3)):
                        try:
                            values[index] = convert(fill(row['in'][index][1], types), get(stored, 3))
                        except ValueError as exc:
                            raise ValueError(f"「{row['in'][index][0]}」{exc}") from exc
            first = next(iter(row.get('in', ())), None)
            if first and options(first).get('hidden') and first[0].casefold() == 'count':
                used = max([0, *values, *links])
                if used != options(first).get('default'):
                    values[0] = integer(1, 2) + integer(2, 1) + descriptor('Int') + msg(102, integer(1, used))
            body = store(row, family, types, values, links, flows)
        except ValueError as exc:
            raise ValueError(f"节点「{row['zh']}」：{exc}") from exc
        head = [raw for number, _, _, raw in fields(n) if number == 1]
        tail = [raw for number, _, _, raw in fields(n) if number not in (1, 2, 3, 4)]
        context = [msg(8, integer(1, 6))] if row['id'] == START and get(n, 8) is None else []
        return b''.join([*head, body, *tail, *context])

    return b''.join(record if number != 3 else msg(3, stored) if (stored := node(value)) is not None else b''
                    for number, _, value, record in fields(raw))


def filled(value):
    """Whether the author gave this pin a constant. The compiler marks one, also inside a generic wrapper."""
    while value is not None and get(value, 1, 0) == VARIANT:
        value = get(get(value, 110, default=b''), 2)
    return value is not None and get(value, 2, 0, 0) == 1


def finish_graphs(data, names):
    """Finish the named graphs of a compiled GIA, and the composites they bring along."""
    header, rows = container(data)

    def graph(raw):
        name = get(raw, 2, default=b'').decode('utf-8')
        composite = get(get(raw, 1, default=b''), 3, 0) == 21002
        if name not in names and not composite:
            return raw
        try:
            return fix_kernels(lower_graph(raw))
        except ValueError as exc:
            raise ValueError(f'节点图「{name}」：{exc}') from exc

    def unit(raw):
        return rewrite(raw, 13, lambda wrapper: rewrite(wrapper, 1, lambda inner: rewrite(inner, 1, graph)))

    body = b''.join(raw for _, _, _, raw in rows)
    for key in (1, 2):
        body = rewrite(body, key, unit)
    return pack(body, header[1:4])


def composite_names(contents):
    """Composite graph number -> the name its declaration carries, which both containers share."""
    return {ref(get(get(raw, 4, default=b''), 4, default=b'')): get(raw, 200, default=b'')
            for raw in contents['definitions'].values() if get(get(raw, 107, default=b''), 1, 0) == 1000}


def declared(n):
    """Whether a node takes its ports from a signal, structure or composite declaration, whose numbers it repeats."""
    locators = [get(n, 2, default=b''), get(n, 3, default=get(n, 2, default=b''))]
    return any(get(locator, 1, 0) != 10001 or ref(locator) in DECLARED for locator in locators) or any(
        get(p, 7) is not None or get(p, 7, 0) is not None for p in vals(fields(n), 4))


def adopt_graphs(level, modules, names):
    """The level with its new graphs holding the finished nodes and variables of the compiled GIA modules.

    The level writer registers graphs, composites and signals under numbers of its own, so a node that refers to
    one of those declarations keeps the level's version.
    """
    finished = {}
    for contents in map(model, modules):
        composites = composite_names(contents)
        finished.update({graph['name'].encode('utf-8'): graph['raw'] for graph in contents['graphs']})
        finished.update({(1000, composites[graph['id']]): graph['raw'] for graph in contents['composite_graphs']})
    composites = composite_names(model(level))

    def graph(raw, key):
        source = finished.get(key)
        if source is None:
            return raw
        kept = {get(n, 1, 0): n for n in vals(fields(raw), 3)}
        nodes_ = b''.join(
            msg(3, kept[get(n, 1, 0)] if declared(n) else n) for n in vals(fields(source), 3))
        variables = b''.join(msg(6, row) for row in vals(fields(source), 6) if row)
        rest = [(number, record) for number, _, _, record in fields(raw) if number not in (3, 6)]
        return b''.join([*(record for number, record in rest if number < 3), nodes_,
                         *(record for number, record in rest if 3 < number < 6), variables,
                         *(record for number, record in rest if number > 6)])

    def ordinary(raw):
        name = get(raw, 2, default=b'')
        return graph(raw, name) if name.decode('utf-8') in names else raw

    def composite(raw):
        return graph(raw, (1000, composites.get(ref(get(raw, 1, default=b'')))))

    header, rows = container(level)
    body = b''.join(raw for _, _, _, raw in rows)
    for key, adopt in ((1, ordinary), (4, composite)):
        body = rewrite(body, 10, lambda section: rewrite(section, key, lambda row: rewrite(row, 1, adopt)))
    return pack(body, header[1:4])

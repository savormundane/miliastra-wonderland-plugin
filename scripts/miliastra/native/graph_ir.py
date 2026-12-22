"""Node graphs as plain data: what each node is, the types and constants it holds and where its pins lead.

decode() reads a stored graph, node_bytes() stores one node the way the editor does. Everything the plain form
does not name (positions, notes, leftover constants under a link) stays with the stored node.
"""
from dataclasses import dataclass, field
import re
import struct

from level_authoring import integer, msg
from level_inventory import fields, vals
from miliastra.native import generated_nodes as client
from miliastra.native.core import get, put, ref, slot
from node_table import CLIENT_TYPES, SERVER_TYPES, choice, fill, nodes, options, plain, specialisations, split_types

SERVER, SHELL, DECLARED = 20000, 22000, 22001
LIST, STRUCT, MAP, VARIANT = 10002, 10001, 10003, 10000
CLASSES = client.CLASSES
SERVER_NAMES = {number: name for name, number in SERVER_TYPES.items()}
CLIENT_NAMES = {number: name for name, number in CLIENT_TYPES.items()}
UNSIGNED = 2 ** 64


@dataclass(frozen=True)
class Constant:
    """A value typed into a pin. extra keeps the editor's own marks beside it, such as which picker chose it."""
    value: object
    extra: bytes = b''


@dataclass(frozen=True)
class Link:
    node: int
    output: int = 0


@dataclass
class Node:
    id: int
    row: dict                 # the table row, or a Declaration's row
    category: int             # which kind of graph stores it: 20000 server, 20001 and so on for client graphs
    types: dict = field(default_factory=dict)    # generic name -> chosen type, 'Struct' types carry '#id'
    inputs: dict = field(default_factory=dict)   # input index -> Constant or Link
    flows: dict = field(default_factory=dict)    # output flow index -> [(node, input flow index)]
    note: str = ''
    position: tuple = (0.0, 0.0)
    raw: bytes = b''

    @property
    def declared(self):
        return 'definition' in self.row

    def pin_type(self, side, index):
        """The type a pin has here, or None when the node chose none for it."""
        pins = self.row.get(side, ())
        if index >= len(pins):
            return None
        found = fill(pins[index][1], self.types)
        return None if 'R<' in found else found


def base(token):
    """A type without the identity of its structure."""
    return re.sub(r'#\d+', '', token)


def struct_of(token):
    found = re.search(r'Struct#(\d+)', token)
    return int(found[1]) if found else None


def short_float(raw):
    """The shortest decimal that stores as these four bytes."""
    value = struct.unpack('<f', raw)[0]
    for digits in range(1, 10):
        text = float(f'{value:.{digits}g}')
        if struct.pack('<f', text) == raw:
            return text
    return value


def read_value(value):
    """The content of a stored constant."""
    kind = get(value, 1, 0)
    if kind == VARIANT:
        return read_value(get(get(value, 110, default=b''), 2, default=b''))
    if kind in (LIST, STRUCT):
        return tuple(read_value(item) for item in vals(fields(get(value, 109 if kind == LIST else 108, default=b'')), 1))
    if kind == MAP:
        return tuple(tuple(read_value(get(get(pair, 111, default=b''), side, default=b'')) for side in (1, 2))
                     for pair in vals(fields(get(value, 112, default=b'')), 1))
    if kind is None:
        return None
    content = get(value, 100 + kind, default=b'')
    if kind in (1, 2, 6):
        number = get(content, 1, 0, 0)
        return number - UNSIGNED if kind == 2 and number >= UNSIGNED // 2 else number
    if kind == 4:
        return short_float(get(content, 1, 5, bytes(4)))
    if kind == 5:
        return get(content, 1, default=b'').decode('utf-8')
    if kind == 7:
        inner = get(content, 1, default=b'')
        return tuple(short_float(get(inner, axis, 5, bytes(4))) for axis in (1, 2, 3))
    raise ValueError(f'Unknown constant class {kind}')


def inner_value(value):
    while get(value, 1, 0) == VARIANT:
        value = get(get(value, 110, default=b''), 2, default=b'')
    return value


def is_set(value):
    """Whether an author typed this value, as opposed to the blank a pin starts with."""
    value = inner_value(value)
    if get(value, 2, 0, 0) == 1:
        return True
    content = b''.join(body for number, wire, body, _ in fields(value) if number >= 100 and wire == 2)
    return bool(content) and content != msg(1, b'')


def with_struct(name, ident):
    """Add which structure a type means."""
    return name.replace('Struct', f'Struct#{ident}') if ident else name


def stored_type(value, number, is_client):
    """The exact type of a stored pin, with the two types of a dictionary and the identity of a structure."""
    names = CLIENT_NAMES if is_client else SERVER_NAMES
    name = names.get(number)
    if name is None:
        return None
    item = get(inner_value(value), 4, default=b'') if value is not None else b''
    if name == 'D':
        if is_client:
            pair = get(get(item, 101, default=b''), 101, default=b'')
        else:
            pair = get(get(item, 100, default=b''), 101, default=b'')
        key, content = (names.get(get(pair, side, 0)) for side in (1, 2))
        return f'D<{key},{with_struct(content, get(pair, 3, 0))}>' if key and content else None
    if name in ('Struct', 'L<Struct>'):
        ident = get(get(get(item, 101 if is_client else 100, default=b''), 100, default=b''), 1, 0)
        return with_struct(name, ident)
    return name


def match_types(token, found, types):
    """Read the generic names of a table type off the type a pin really has."""
    if token.startswith('R<'):
        types.setdefault(token[2], found)
    elif token.startswith('L<R<') and found.startswith('L<'):
        types.setdefault(token[4], found[2:-1])
    elif token.startswith('D<') and found.startswith('D<'):
        for side, content in zip(split_types(token[2:-1]), split_types(found[2:-1])):
            match_types(side, content, types)


def generic_types(row, pins, is_client):
    types = {}
    for side, kind in (('out', 4), ('in', 3)):
        for index, entry in enumerate(row.get(side, ())):
            stored, token = pins.get((kind, index)), entry[1]
            if stored is None or 'R<' not in token or get(stored, 3) is None:
                continue
            names = re.findall(r'R<(\w)>', token)
            found = stored_type(get(stored, 3), get(stored, 4, 0), is_client)
            if found is None:
                continue
            order = row.get('choices', {}).get(names[0], ()) if len(names) == 1 else ()
            position = get(get(get(stored, 3), 110, default=b''), 1, 0, 0)
            if position < len(order) and plain(order[position]) == 'Enum':
                types.setdefault(names[0], order[position])
            elif base(found).startswith('L<Enum') or found == 'Enum':
                continue
            else:
                match_types(token, found, types)
    return types


def declared_type(port, names):
    """The type a signal, structure or composite declaration gives one of its pins. names: the numbering in use."""
    descriptor = get(port, 4, default=b'')
    number = get(descriptor, 3, 0)
    enum = get(get(descriptor, 101, default=b''), 1, 0)
    if number is not None and number >= 10000:
        return f'E<{number - 10000}>'
    if names is SERVER_NAMES and get(descriptor, 1, 0) == 6 and get(descriptor, 4, 0) == 14 and enum:
        return f'E<{enum}>'
    name = names.get(number if number is not None else get(descriptor, 4, 0))
    if name == 'D':
        pair = get(descriptor, 105, default=b'') or get(descriptor, 103, default=b'')
        both = [names.get(get(get(pair, side, default=b''), 3, 0) or get(pair, side, 0)) for side in (1, 2)] \
            if pair else [None, None]
        return f'D<{both[0]},{with_struct(both[1], get(pair, 5, 0))}>' if all(both) else 'D'
    if name in ('Struct', 'L<Struct>'):
        from miliastra.native.core import descriptor_structure_id
        ident = descriptor_structure_id(descriptor)
        return name.replace('Struct', f'Struct#{ident}') if ident else name
    return name


def declaration_row(definition):
    """A declaration in the shape of a table row, so that both kinds of node read alike."""
    from miliastra.native.ports import declared_ports

    ports = declared_ports(definition)
    category = get(get(get(definition, 4, default=b''), 1, default=b''), 2, 0)
    names = SERVER_NAMES if category == SERVER else CLIENT_NAMES
    row = {'definition': definition, 'zh': get(definition, 200, default=b'').decode('utf-8'), 'uids': {}, 'graphs': ()}
    for kind, side in ((1, 'flow_in'), (2, 'flow_out'), (3, 'in'), (4, 'out'), (5, 'meta')):
        found = {index: port for (number, index), port in ports.items() if number == kind}
        rows = []
        for index in range(max(found, default=-1) + 1):
            port = found.get(index)
            name = get(port, 1, default=b'').decode('utf-8') if port is not None else ''
            rows.append([name, declared_type(port, names) if port is not None else None])
            if port is not None:
                row['uids'][kind, index] = get(port, 8, 0)
        row[side] = rows
    return row


def place(p, row):
    """Which pin of the row a stored pin is. A declaration can gain members, so its pins go by their own number."""
    if 'definition' not in row:
        return slot(p)
    number = get(p, 7, 0)
    found = next((key for key, uid in row['uids'].items() if uid == number), None) if number is not None else None
    return found or (get(get(p, 2, default=get(p, 1, default=b'')), 1, 0, 0), get(get(p, 2, default=get(p, 1, default=b'')), 2, 0, 0))


def decode_node(n, definitions, rows):
    """definitions: declaration number -> message; rows: the declaration rows already made."""
    generic = get(n, 2, default=b'')
    ident = ref(generic)
    if ident in definitions:
        row = rows.get(ident) or rows.setdefault(ident, declaration_row(definitions[ident]))
    else:
        row = nodes().get(ident)
        if row is None:
            raise ValueError(f'未知节点 {ident}')
    is_client = get(generic, 2, 0) != SERVER
    pins = {place(p, row): p for p in vals(fields(n), 4)}
    node = Node(get(n, 1, 0), {**row, 'id': ident}, get(generic, 2, 0), raw=n,
                note=get(get(n, 7, default=b''), 1, default=b'').decode('utf-8'),
                position=tuple(struct.unpack('<f', get(n, axis, 5, bytes(4)))[0] for axis in (5, 6)))
    if not node.declared:
        node.types = generic_types(row, pins, is_client)
    for (kind, index), p in pins.items():
        links = vals(fields(p), 5)
        if kind == 2 and links:
            node.flows[index] = [(get(link, 1, 0), get(get(link, 2, default=b''), 2, 0, 0)) for link in links]
        elif kind == 3:
            if links:
                if len(links) != 1:
                    raise ValueError(f'节点 {node.id} 的输入 {index} 有多条连线')
                node.inputs[index] = Link(get(links[0], 1, 0), get(get(links[0], 2, default=b''), 2, 0, 0))
            elif get(p, 3) is not None and is_set(get(p, 3)):
                value = inner_value(get(p, 3))
                extra = b''.join(raw for number, _, _, raw in fields(value) if number == 3)
                node.inputs[index] = Constant(read_value(value), extra)
        elif kind == 5 and links:
            raise ValueError(f'节点 {node.id} 的选择端口带有连线')
        elif kind == 4 and links:
            raise ValueError(f'节点 {node.id} 的输出端口带有连线')
    return node


def decode(raw, definitions, rows=None):
    """One graph: node number -> Node, in stored order."""
    rows = {} if rows is None else rows
    graph = {node.id: node for node in (decode_node(n, definitions, rows) for n in vals(fields(raw), 3))}
    for node in graph.values():
        for target in [given.node for given in node.inputs.values() if isinstance(given, Link)] + [
                target for targets in node.flows.values() for target, _ in targets]:
            if target not in graph:
                raise ValueError(f'节点 {node.id}「{node.row["zh"]}」连到了不存在的节点 {target}。')
    return graph


# ---- storing one node ----

def server_item(token):
    """The type mark inside a stored server value."""
    number = SERVER_TYPES[plain(base(token))]
    body = integer(1, number)
    if token.startswith('D<'):
        body += integer(2, 2) + msg(101, server_pair(token))
    elif struct_of(token):
        body += integer(2, 1) + msg(100, integer(1, struct_of(token)))
    return msg(4, integer(1, 1) + msg(100, body))


def server_pair(token):
    key, value = split_types(token[2:-1])
    return (integer(1, SERVER_TYPES[plain(base(key))]) + integer(2, SERVER_TYPES[plain(base(value))])
            + (integer(3, struct_of(value)) if struct_of(value) else b'') + integer(4, 1) + integer(5, 1))


def number_body(value):
    return integer(1, value % UNSIGNED) if value else b''


def float_body(value):
    raw = struct.pack('<f', value)
    return bytes([1 << 3 | 5]) + raw if raw != bytes(4) else b''


def server_value(token, constant=None):
    """A pin's value; without a constant, the blank the editor starts with."""
    name = plain(base(token))
    mark = integer(2, 1) if constant is not None else b''
    value = constant.value if constant is not None else None
    extra = constant.extra if constant is not None else b''
    if name.startswith('L<'):
        items = b''.join(msg(1, server_value(token[2:-1], Constant(item))) for item in value or ())
        return integer(1, LIST) + mark + extra + server_item(token) + msg(109, items)
    if name in ('Struct', 'D'):
        if constant is not None:
            raise ValueError('结构体和字典端口只能连线，不能填写常量。')
        return integer(1, STRUCT if name == 'Struct' else MAP) + server_item(token) + msg(108 if name == 'Struct' else 112)
    kind = CLASSES.get(name)
    if kind is None:
        if constant is not None:
            raise ValueError(f'{name} 类型的端口只能连线，不能填写常量。')
        return server_item(token)
    if kind in (1, 2, 6):
        content = number_body(int(value or 0))
    elif kind == 4:
        content = float_body(value or 0.0)
    elif kind == 5:
        content = msg(1, value.encode('utf-8')) if value else b''
    else:
        axes = value or (0.0, 0.0, 0.0)
        content = msg(1, b''.join(bytes([axis << 3 | 5]) + struct.pack('<f', number)
                                  for axis, number in enumerate(axes, 1) if struct.pack('<f', number) != bytes(4)))
    return integer(1, kind) + mark + extra + server_item(token) + msg(100 + kind, content)


def struct_tail(token):
    """Which structure a generic pin takes, repeated beside its value."""
    ident = integer(1, struct_of(token))
    shape = integer(1, LIST) + integer(2, STRUCT) + msg(101, ident) if token.startswith('L<') else integer(1, STRUCT) + msg(100, ident)
    return msg(5, integer(4, 1) + msg(100, msg(1, shape)))


def server_variant(row, token, types, value):
    filled = fill(token, types)
    position = choice(row, token, {name: base(found) for name, found in types.items()}) or 0
    tail = b''
    if filled.startswith('D<'):
        tail = msg(5, integer(4, 1) + msg(100, msg(1, integer(1, MAP) + msg(102, server_pair(filled)))))
    elif struct_of(filled):
        tail = struct_tail(filled)
    return integer(1, VARIANT) + integer(2, 1) + msg(110, (integer(1, position) if position else b'') + msg(2, value) + tail)


def signature(kind, index):
    return integer(1, kind) + (integer(2, index) if index else b'')


def link_message(target, kind, index, kernel=None):
    return msg(5, integer(1, target) + msg(2, signature(kind, index)) + msg(3, signature(kind, index if kernel is None else kernel)))


def kernel_of(graph, ident, side, index):
    """The second number a link names a pin by. Client nodes number their pins twice."""
    row = graph[ident].row
    pins = row.get(side, ())
    return options(pins[index]).get('kernel', index) if index < len(pins) else index


def server_kernel(row, types):
    """The fixed kernel of the chosen types, or None when a structure has none of its own."""
    if not row.get('kernels'):
        return row.get('kernel', row['id'])
    if any(struct_of(found) or found in ('Struct', 'L<Struct>') for found in types.values()):
        return None
    return next((number for number, fixed in specialisations(row['id']).items() if fixed == types), None)


def server_pins(node, graph):
    row, types, result = node.row, node.types, []
    for index in sorted(node.flows):
        result.append(((2, index), msg(1, signature(2, index)) + msg(2, signature(2, index))
                       + b''.join(link_message(target, 1, into) for target, into in node.flows[index])))
    for side, kind in (('in', 3), ('out', 4)):
        for index, entry in enumerate(row.get(side, ())):
            token, given = entry[1], node.inputs.get(index) if side == 'in' else None
            generic, found = 'R<' in token, fill(token, types)
            if not generic and given is None:
                continue
            if 'R<' in found:
                raise ValueError(f"节点「{row['zh']}」的「{entry[0]}」还没有确定类型。")
            constant = given if isinstance(given, Constant) else None
            body = msg(1, signature(kind, index)) + msg(2, signature(kind, options(entry).get('kernel', index)))
            if generic:
                body += msg(3, server_variant(row, token, types, server_value(found, constant)))
            elif constant is not None:
                body += msg(3, server_value(found, constant))
            body += integer(4, SERVER_TYPES[plain(base(found))])
            if isinstance(given, Link):
                body += link_message(given.node, 4, given.output, kernel_of(graph, given.node, 'out', given.output))
            result.append(((kind, index), body))
    return result


def client_value(token, constant):
    """A typed constant in the client's form."""
    name = plain(base(token))
    if name.startswith('L<'):
        items = b''.join(msg(1, client_value(token[2:-1], Constant(item))) for item in constant.value or ())
        return integer(1, LIST) + integer(2, 1) + client.descriptor(name) + msg(109, items)
    kind = CLASSES.get(name)
    if kind is None:
        raise ValueError(f'{name} 类型的端口只能连线，不能填写常量。')
    value = constant.value
    if kind in (1, 2, 6):
        content = number_body(int(value))
    elif kind == 4:
        content = float_body(value)
    elif kind == 5:
        content = msg(1, value.encode('utf-8')) if value else b''
    else:
        content = client.vector(value)
    return integer(1, kind) + integer(2, 1) + constant.extra + client.descriptor(name) + msg(100 + kind, content)


def client_blank(token):
    if struct_of(token) and not token.startswith('D<'):
        single = not token.startswith('L<')
        kind = integer(2, CLIENT_TYPES[base(token)]) + integer(3, 1) + msg(100, integer(1, struct_of(token)))
        return integer(1, STRUCT if single else LIST) + msg(4, integer(1, 2) + msg(101, kind)) + msg(108 if single else 109)
    return client.blank(base(token))


def client_node(node, graph):
    """Locators and pins of a client node, through the writer the compiler uses."""
    row, types = node.row, {name: base(found) for name, found in node.types.items()}
    links, values = {}, {}
    for index, given in node.inputs.items():
        if isinstance(given, Link):
            target = signature(4, given.output)
            inside = signature(4, kernel_of(graph, given.node, 'out', given.output))
            links[index] = [integer(1, given.node) + msg(2, target) + msg(3, inside)]
        else:
            values[index] = client_value(fill(row['in'][index][1], types), given)
    flows = {output: [integer(1, target) + msg(2, signature(1, into))
                      + msg(3, signature(1, kernel_of(graph, target, 'flow_in', into))) for target, into in targets]
             for output, targets in node.flows.items()}
    body = client.store(row, node.category, types, values, links, flows)
    if not any(map(struct_of, node.types.values())):
        return body
    result = []
    for number, _, p, raw in fields(body):
        token = node.pin_type({3: 'in', 4: 'out'}.get(slot(p)[0]), slot(p)[1]) if number == 4 else None
        if token and struct_of(token):
            position = choice(row, row[{3: 'in', 4: 'out'}[slot(p)[0]]][slot(p)[1]][1], types)
            raw = msg(4, put(p, 3, integer(1, VARIANT) + integer(2, 1) + msg(
                110, integer(1, position) + msg(2, client_blank(token)) + struct_tail(token))))
        result.append(raw)
    return b''.join(result)


# ---- signals, structures and composites ----

COMPOSITE, SEND, LISTEN, PACK, UNPACK, MODIFY, SEND_SCRIPT = range(1000, 1007)


def declaration_subject(definition):
    """What a declaration is about: (kind, the raw signal name or structure number)."""
    detail = get(definition, 107, default=b'')
    content = next((value for number, wire, value, _ in fields(detail) if number > 100 and wire == 2), b'')
    kind = get(detail, 1, 0)
    return kind, get(content, 1) if kind in (SEND, LISTEN, SEND_SCRIPT) else get(content, 1, 0)


def shell_index(node, index):
    """The first number an input goes by. When a structure is changed the editor counts the object itself twice."""
    return index + (index > 0 and node.declared and declaration_subject(node.row['definition'])[0] == MODIFY)


def declared_node(node, graph):
    """Locators and pins of a node that the level itself declares."""
    row, definition = node.row, node.row['definition']
    is_client = node.category != SERVER
    locators = get(definition, 4, default=b'')
    result = [msg(2, get(locators, 1, default=b'')), msg(3, get(locators, 2, default=b''))]
    for index in sorted(node.flows):
        if node.flows[index]:
            result.append(msg(4, msg(1, signature(2, index)) + msg(2, signature(2, index))
                              + b''.join(link_message(target, 1, into) for target, into in node.flows[index])
                              + integer(7, row['uids'][2, index])))
    for index, (_, token) in enumerate(row['in']):
        given = node.inputs.get(index)
        if token is None or given is None and not is_client:
            continue
        body = msg(1, signature(3, shell_index(node, index))) + msg(2, signature(3, index))
        constant = given if isinstance(given, Constant) else None
        if is_client:
            body += msg(3, client_blank(token) if constant is None else client_value(token, constant))
        elif constant is not None:
            body += msg(3, server_value(token, constant))
        body += integer(4, (CLIENT_TYPES if is_client else SERVER_TYPES)[plain(base(token))])
        if isinstance(given, Link):
            body += link_message(given.node, 4, given.output, kernel_of(graph, given.node, 'out', given.output))
        result.append(msg(4, body + integer(7, row['uids'][3, index])))
    for index, (_, token) in enumerate(row['out'] if is_client else ()):
        result.append(msg(4, msg(1, signature(4, index)) + msg(2, signature(4, index)) + msg(3, client_blank(token))
                          + integer(4, CLIENT_TYPES[plain(base(token))]) + integer(7, row['uids'][4, index])))
    return b''.join(result + [msg(4, meta_pin(definition, port, is_client)) for port in vals(fields(definition), 106)])


def meta_pin(definition, port, is_client):
    """The pins that hold the signal a node stands for."""
    subject = declaration_subject(definition)[1]
    index = get(get(port, 3, default=b''), 2, 0, 0)
    picker = msg(6, get(port, 5, default=b''))
    if not is_client:
        value = integer(1, 5) + integer(2, 1) + msg(4, integer(1, 1) + msg(100)) + msg(105, msg(1, subject))
        return msg(1, signature(5, index)) + msg(3, value) + picker + integer(7, get(port, 8, 0))
    head = msg(1, signature(5, index)) + msg(2, signature(5, index))
    if get(get(port, 4, default=b''), 1, 0) == CLASSES['Str']:
        value = integer(1, 5) + integer(2, 1) + client.descriptor('Str') + msg(105, msg(1, subject))
        return head + msg(3, value) + integer(4, CLIENT_TYPES['Str']) + picker + integer(7, get(port, 8, 0))
    return head + msg(3, client.blank('Int')) + integer(4, CLIENT_TYPES['Int']) + picker + integer(7, get(port, 8, 0))


def node_body(node, graph):
    """Locators and pins of any node."""
    if node.declared:
        return declared_node(node, graph)
    if node.category != SERVER:
        return client_node(node, graph)
    locator = lambda number: integer(1, 10001) + integer(2, SERVER) + integer(3, SHELL) + integer(5, number)
    kernel = server_kernel(node.row, node.types)
    return (msg(2, locator(node.row['id'])) + (msg(3, locator(kernel)) if kernel is not None else b'')
            + b''.join(msg(4, body) for _, body in server_pins(node, graph)))

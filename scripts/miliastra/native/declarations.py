"""Puts signals, structures and composites into a level: the declarations its graphs refer to.

A signal or structure is one record and the nodes made for it, a composite is one node and the graph inside it.
All of them share one numbering, and every port has a number of its own across the level.
"""
from dataclasses import dataclass
import struct

from level_authoring import flt, integer, msg, set_section, text
from level_inventory import container, fields, unique, vals
from miliastra.native.core import get, model, put, ref, rewrite
from miliastra.native.graph_ir import (CLASSES, COMPOSITE, LIST, LISTEN, MAP, MODIFY, PACK, SEND, SEND_SCRIPT, SERVER, SERVER_NAMES, STRUCT, UNPACK,
                                       base, struct_of)
from node_table import CLIENT_TYPES, SERVER_TYPES, plain, split_types

SECTION, FIRST, FIRST_STRUCT, FIRST_INNER = 10, 2 ** 30, 0x40400000, 0x60000000
FLOW_IN, FLOW_OUT, IN, OUT, META = range(1, 6)
SKILL, SEND_TO_SERVER, SIGNAL_NUMBER = 20002, 2000, 200124
CLIENTS = (20001, 20002, 20007)      # the client graphs that may take a structure apart
CLIENT_KERNELS = {PACK: 1060, UNPACK: 1061}
MADE_WITH = {PACK: '拼装结构体', UNPACK: '拆分结构体', MODIFY: '修改结构体'}
# What a port of a structure's node is for.
WHOLE, SWITCH, MEMBER, SPARE = 13, 14, 15, 16
FIXED = (('事件源实体', 'Ety'), ('事件源GUID', 'Gid'), ('信号来源实体', 'Ety'))


@dataclass
class Numbers:
    """The next free declaration and port numbers of a level."""
    declaration: int
    graph: int
    port: int

    @classmethod
    def after(cls, contents):
        ports = [get(port, 8, 0, 0) for raw in contents['definitions'].values()
                 for number, wire, port, _ in fields(raw) if wire == 2 and number in (100, 101, 102, 103, 106)]
        return cls(max(contents['definitions'], default=FIRST),
                   max((graph['id'] for graph in contents['composite_graphs'] if graph['id'] > FIRST_INNER), default=FIRST_INNER), max(ports, default=0))

    def next(self, name):
        setattr(self, name, getattr(self, name) + 1)
        return getattr(self, name)


def descriptor(token, client=False, switch=1):
    """The type of a port. switch: the options a client's yes or no is listed under."""
    types, name = CLIENT_TYPES if client else SERVER_TYPES, plain(base(token))
    number = types[name]
    both = integer(3, number) + integer(4, number)
    if token.startswith('E<'):
        options = int(token[2:-1])
        return integer(1, CLASSES['Bol']) + integer(3, 10000 + options) + integer(4, types['Enum']) + msg(101, integer(1, options))
    if token.startswith('L<'):
        return integer(1, LIST) + both + msg(102, msg(1, descriptor(token[2:-1], client, switch)))
    if token.startswith('D<'):
        key, content = split_types(token[2:-1])
        pair = integer(3, types[plain(base(key))]) + integer(4, types[plain(base(content))])
        return integer(1, MAP) + both + msg(105, pair + (integer(5, struct_of(token)) if struct_of(token) else b''))
    if struct_of(token):
        return integer(1, STRUCT) + both + msg(104, integer(2, struct_of(token)))
    if name == 'Bol':
        return integer(1, CLASSES[name]) + both + msg(101, integer(1, switch if client else 1))
    return (b'' if name == 'Ety' else integer(1, CLASSES[name])) + both


def port(kind, index, number, name='', kind_of=b'', purpose=b''):
    side = {FLOW_IN: 100, FLOW_OUT: 101, IN: 102, OUT: 103, META: 106}[kind]
    return msg(side, (text(1, name) if name else b'') + integer(2, 1) + msg(3, integer(1, kind) + (integer(2, index) if index else b''))
               + msg(4, kind_of) + purpose + integer(8, number))


def locator(ident, category=SERVER, kernel=None):
    return integer(1, 10001) + integer(2, category) + integer(3, 22000 if kernel else 22001) + integer(5, kernel or ident)


# ---- signals ----

def signal_records(name, parameters, idents, ports, version=1):
    """The nodes of one signal by number, and its record.

    idents: send, listen, send from a skill graph and send to client scripts. ports gives the next port number.
    """
    send, listen, skill, script = idents
    peers = {send: (listen, skill, script), listen: (send, skill, script), skill: (listen, send, script), script: (send, skill, listen)}
    category = lambda ident: SKILL if ident == skill else SERVER

    def names(index=0, client=False):
        """The port that holds which signal the node is for."""
        text_type = integer(4, CLIENT_TYPES['Str']) if client else b''
        item = integer(1, 2) + msg(101, integer(2, CLIENT_TYPES['Str'])) if client else integer(1, 1) + msg(100)
        value = integer(1, CLASSES['Str']) + integer(2, 1) + msg(4, item) + msg(105, text(1, name))
        place = integer(2, 1) + msg(3, integer(1, META) + integer(2, index)) if client else b''
        return msg(106, text(1, '信号名') + place + msg(4, integer(1, CLASSES['Str']) + msg(2, value) + text_type + integer(6, 1)
                                                      + msg(7, integer(1, 4)))
                   + msg(5, integer(1, 6) + integer(2, 1)) + integer(8, ports()))

    flows = lambda: port(FLOW_IN, 0, ports()) + port(FLOW_OUT, 0, ports())
    outer, inner = {}, {}
    outer[send], outer[send, META] = flows(), names()
    outer[listen], outer[listen, META] = port(FLOW_OUT, 0, ports()), names()
    outer[listen] += b''.join(port(OUT, index, ports(), label, descriptor(token)) for index, (label, token) in enumerate(FIXED))
    outer[skill] = flows()
    number = ports()
    outer[skill, META] = port(META, 0, number, '', integer(1, CLASSES['Int']) + integer(4, CLIENT_TYPES['Int']),
                              msg(5, integer(1, 5) + integer(2, 1) + msg(100, integer(1, SIGNAL_NUMBER)))) + names(1, True)
    outer[script], outer[script, META] = flows(), names()
    outer[script] += port(IN, 0, ports(), '目标玩家', descriptor('Ety'))
    rows = []
    for index, (label, token) in enumerate(parameters):
        numbers = [ports() for _ in idents]
        for ident, side, offset, value in zip(idents, (IN, OUT, IN, IN), (0, len(FIXED), 0, 1), numbers):
            inner[ident] = inner.get(ident, b'') + port(side, index + offset, value, label, descriptor(token, ident == skill))
        rows.append(msg(4, text(1, label) + integer(2, SERVER_TYPES[plain(token)]) + integer(3, 1)
                        + b''.join(integer(at, value) for at, value in enumerate(numbers, 4))))
    made = {}
    for ident, kind, content, title in zip(idents, (SEND, LISTEN, SEND, SEND_SCRIPT), (101, 102, 101, 108),
                                           ('发送信号', '监听信号', '向服务器节点图发送信号', '发送客户端脚本信号')):
        others = b''.join(msg(at, locator(peer, category(peer))) for at, peer in enumerate(peers[ident], 2))
        made[ident] = (msg(4, msg(1, locator(ident, category(ident))) + msg(2, locator(ident, category(ident), SEND_TO_SERVER if ident == skill else None))
                           + msg(4) + integer(5, version))
                       + outer[ident] + inner.get(ident, b'') + outer[ident, META]
                       + msg(107, integer(1, kind) + msg(content, text(1, name) + others))
                       + text(200, title) + integer(203, 2 if kind == LISTEN else 1) + integer(204, 8))
    return made, (msg(1, locator(send)) + msg(2, locator(listen)) + text(3, name) + b''.join(rows) + integer(6, version)
                  + msg(7, locator(skill, SKILL)) + msg(9, locator(script)))


# ---- structures ----

def member_type(token):
    number = SERVER_TYPES[plain(base(token))]
    if token.startswith('D<'):
        key, content = split_types(token[2:-1])
        detail = integer(502, SERVER_TYPES[plain(base(key))]) + integer(503, SERVER_TYPES[plain(base(content))])
        return integer(1, number) + msg(2, detail + (integer(504, struct_of(token)) if struct_of(token) else b''))
    return integer(1, number) + msg(2, integer(1, 1) + integer(2, struct_of(token)) if struct_of(token) else b'')


def number_text(value):
    """An integer the way a packed list holds it."""
    value, out = value % 2 ** 64, bytearray()
    while value > 127:
        out.append(value & 127 | 128)
        value >>= 7
    return bytes(out + bytes([value]))


def member_value(token, value=None):
    """The value a member starts with, in the form structures keep."""
    number, name = SERVER_TYPES[plain(base(token))], plain(base(token))
    if struct_of(token) and value:
        raise ValueError('结构体里的结构体没有默认值，请在节点图里赋值。')
    if token.startswith('D<') and value:
        raise ValueError('结构体里的字典没有默认值，请在节点图里赋值。')
    kind = CLASSES.get(plain(base(token[2:-1])) if token.startswith('L<') else name)
    if token.startswith('L<'):
        items = value or []
        if kind == CLASSES['Int'] and name != 'L<Cfg>' or kind == CLASSES['Bol']:
            body = msg(1, b''.join(number_text(int(item)) for item in items)) if items else b''
        elif kind == CLASSES['Flt']:
            body = msg(1, b''.join(struct.pack('<f', item) for item in items)) if items else b''
        elif kind == CLASSES['Str']:
            body = b''.join(msg(1, item.encode('utf-8')) for item in items)
        elif kind == CLASSES['Vec']:
            body = b''.join(msg(1, axes(item)) for item in items)
        else:
            body = b''.join(msg(1, integer(1, item) if item else b'') for item in items)
    elif kind == CLASSES['Int'] or kind == CLASSES['Bol']:
        body = integer(1, int(value) % 2 ** 64) if value else b''
    elif kind == CLASSES['Flt']:
        body = flt(1, value) if value else b''
    elif kind == CLASSES['Str']:
        body = text(1, value) if value else b''
    elif kind == CLASSES['Vec']:
        body = msg(1, axes(value or (0, 0, 0)))
    elif name in ('Cfg', 'Pfb'):
        body = msg(1, integer(1, value) if value else b'')
    elif struct_of(token) and name == 'Struct':
        body = integer(501, struct_of(token))
    else:
        body = integer(1, value) if value else b''
    return integer(1, number) + msg(2, member_type(token)) + msg(10 + number, body)


def axes(value):
    return b''.join(flt(axis, float(number)) for axis, number in enumerate(value, 1) if number)


def structure_record(name, ident, members, saved=False):
    """A structure itself. saved: it is a slot of the level's own save data."""
    rows = b''.join(msg(3, msg(1, member_type(token)) + msg(3, member_value(token, value)) + text(5, label) + text(501, label)
                        + integer(502, SERVER_TYPES[plain(base(token))]) + integer(503, index))
                    for index, (label, token, value) in enumerate(members, 1))
    body = integer(1, ident) + (integer(2, 2) if saved else b'') + rows + text(501, name) + integer(502, 1) + integer(503, len(members))
    return msg(1, body) + msg(2, body) + integer(3, len(members)) + integer(4, len(members)) + integer(5, 1)


def structure_nodes(name, ident, members, idents, ports):
    """The nodes the editor makes for one structure, by (what they do, kind of graph)."""
    made = {}
    for (kind, category), number in idents.items():
        client, whole = category != SERVER, f'Struct#{ident}'

        def value(side, index, label, token, purpose=None):
            return port(side, index, ports(), label, descriptor(token, client, 200001), msg(5, integer(1, purpose)) if purpose else b'')

        if kind == MODIFY:
            body = (port(FLOW_IN, 0, ports()) + port(FLOW_OUT, 0, ports()) + value(IN, 0, name, whole, WHOLE)
                    + msg(102, text(1, '修改对象') + msg(4) + msg(5, integer(1, SPARE)) + integer(8, ports())))
            for index, (label, token) in enumerate(members):
                switch = integer(1, CLASSES['Bol']) + integer(4, SERVER_TYPES['Bol']) + msg(101, integer(1, 1))
                body += (value(IN, 2 * index + 1, label, token, MEMBER)
                         + port(IN, 2 * index + 2, ports(), f'是否设置_{label}', switch, msg(5, integer(1, SWITCH))))
        else:
            parts = [value(IN if kind == PACK else OUT, index, label, token) for index, (label, token) in enumerate(members)]
            parts.insert(len(members) if kind == PACK else 0, value(OUT if kind == PACK else IN, 0, name, whole, WHOLE))
            body = b''.join(parts)
        kernel = CLIENT_KERNELS[kind] if client else None
        made[number] = (msg(4, msg(1, locator(number, category)) + msg(2, locator(number, category, kernel)) + msg(4)) + body
                        + msg(107, integer(1, kind) + msg(kind - 899, integer(1, ident))) + text(200, MADE_WITH[kind])
                        + integer(203, 1 if kind == MODIFY else 5) + integer(204, 3 if kind == MODIFY else 4))
    return made


# ---- composites ----

def composite_node(name, ident, graph, pins, ports):
    """The node that stands for a composite. pins: side -> [(name, type)], flows without a type."""
    body = b''.join(port(kind, index, ports(), label, descriptor(token) if token else b'')
                    for kind, side in ((FLOW_IN, 'flow_in'), (FLOW_OUT, 'flow_out'), (IN, 'in'), (OUT, 'out'))
                    for index, (label, token) in enumerate(pins[side]))
    place = msg(1, locator(ident)) + msg(2, locator(ident)) + msg(4, inner_locator(graph))
    return msg(4, place) + body + msg(107, integer(1, COMPOSITE)) + text(200, name) + integer(203, 6)


def inner_locator(graph):
    return integer(1, 10000) + integer(2, SERVER) + integer(3, 21002) + integer(5, graph)


# ---- putting them into a level ----

def insert(data, definitions=(), structures=(), graphs=(), signals=(), listed=()):
    """Add records to the graph section, each group behind the ones of its kind."""
    _, root = container(data)
    rows = fields(unique(root, SECTION, default=b''))
    registry = next((value for number, wire, value, _ in rows if number == 5), None)
    if signals:
        known = fields(registry or b'')
        registry = b''.join([*(row[3] for row in known if row[0] < 3), *(msg(2, place) for place in listed),
                             *(row[3] for row in known if row[0] >= 3), *(msg(3, record) for record in signals)])
    parts = {}
    for number, _, _, raw in rows:
        parts.setdefault(number, []).append(raw)
    parts.setdefault(2, []).extend(msg(2, msg(1, raw)) for raw in definitions)
    parts.setdefault(4, []).extend(msg(4, msg(1, raw)) for raw in graphs)
    parts.setdefault(6, []).extend(msg(6, raw) for raw in structures)
    if signals:
        parts[5] = [msg(5, registry)]
    return set_section(data, SECTION, b''.join(raw for number in sorted(parts) for raw in parts[number]))


def add_signals(data, signals):
    """signals: [(name, [(parameter, type)])]"""
    contents = model(data)
    numbers = Numbers.after(contents)
    definitions, records, listed = [], [], []
    for name, parameters in signals:
        idents = [numbers.next('declaration') for _ in range(4)]
        made, record = signal_records(name, parameters, idents, lambda: numbers.next('port'))
        definitions += made.values()
        records.append(record)
        listed += [get(get(made[ident], 4), 1) for ident in idents]
    return insert(data, definitions, signals=records, listed=listed) if records else data


def add_script_senders(data, names):
    """Older levels lack the node that sends a signal to client scripts. Give it to these signals."""
    contents = model(data)
    numbers, definitions, changed, listed = Numbers.after(contents), [], {}, []
    for record in contents['signals']:
        name = get(record, 3, default=b'').decode('utf-8')
        if name not in names or get(record, 9) is not None:
            continue
        idents = [ref(get(record, at)) for at in (1, 2, 7)] + [numbers.next('declaration')]
        rows = vals(fields(record), 4)
        parameters = [(get(row, 1).decode('utf-8'), SERVER_NAMES[get(row, 2, 0)]) for row in rows]
        made, whole = signal_records(name, parameters, idents, lambda: numbers.next('port'), get(record, 6, 0, 1))
        rows = [msg(4, put(row, 7, get(new, 7, 0), 0)) for row, new in zip(rows, vals(fields(whole), 4))]
        changed[record] = (b''.join(raw for number, _, _, raw in fields(record) if number != 4) + b''.join(rows)
                           + msg(9, get(whole, 9)))
        definitions.append(made[idents[3]])
        listed.append(get(whole, 9))
    if not changed:
        return data
    section = get(container(data)[1], SECTION)
    section = rewrite(section, 5, lambda registry: b''.join(msg(2, place) for place in listed)
                      + rewrite(registry, 3, lambda record: changed.get(record, record)))
    return insert(set_section(data, SECTION, section), definitions)


def add_structures(data, structures):
    """structures: [(name, number or None, [(member, type, starting value)], whether it is save data)]. Returns the level and their numbers."""
    contents = model(data)
    numbers = Numbers.after(contents)
    used = {get(get(raw, 1, default=b''), 1, 0) for raw in contents['structs']}
    definitions, records, idents = [], [], []
    for name, ident, members, saved in structures:
        if ident is None or ident in used or not FIRST <= ident < 2 ** 31:
            ident = max([FIRST_STRUCT, *used]) + 1
        used.add(ident)
        idents.append(ident)
        records.append(structure_record(name, ident, members, saved))
        definitions += structure_helpers(name, ident, [(label, token) for label, token, _ in members], numbers)
    return insert(data, definitions, records) if records else data, idents


def structure_helpers(name, ident, members, numbers):
    idents = {(kind, SERVER): numbers.next('declaration') for kind in (PACK, UNPACK, MODIFY)}
    idents.update({(kind, category): numbers.next('declaration') for category in CLIENTS for kind in (PACK, UNPACK)})
    return structure_nodes(name, ident, members, idents, lambda: numbers.next('port')).values()


def add_composite(data, name, pins):
    """An empty composite: (level, number of its node, number of its graph)."""
    numbers = Numbers.after(model(data))
    ident, graph = numbers.next('declaration'), numbers.next('graph')
    node = composite_node(name, ident, graph, pins, lambda: numbers.next('port'))
    return insert(data, [node], graphs=[msg(1, inner_locator(graph))]), ident, graph


__all__ = ['add_composite', 'add_script_senders', 'add_signals', 'add_structures', 'structure_helpers', 'Numbers', 'insert']

"""How a client graph stores the nodes of the table: fixed kernel, client type numbers, every input and the execution pin."""
import struct

from level_authoring import integer, msg
from miliastra.native.ports import CLIENT_CONVERSIONS
from node_table import CLIENT_TYPES, choice, fill, options, plain, specialisations, split_types

SHELL = 22000
CONVERSIONS, LAUNCH = {200022, 200189}, 200052      # 数据类型转换 and the node that launches a projectile
# Variable nodes mark the value type of a dictionary differently from dictionary nodes.
VARIABLE_NODES = {200016, 200081, 200082}
CLASSES = {'Gid': 1, 'Fct': 1, 'Cfg': 1, 'Pfb': 1, 'Cred': 1, 'Int': 2, 'Flt': 4, 'Str': 5, 'Bol': 6,
           'Enum': 6, 'Vec': 7}
LIST, MAP, VARIANT = 10002, 10003, 10000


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


def msg_float(field, number):
    return bytes([field << 3 | 5]) + struct.pack('<f', number)


def literal(token, number):
    """A value the table itself gives, such as the operator a comparison node carries."""
    name = plain(token)
    kind = CLASSES[name]
    if name == 'Vec':
        return integer(1, kind) + descriptor(name) + msg(107, vector(number))
    return integer(1, kind) + descriptor(name) + msg(100 + kind, integer(1, number) if number else b'')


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
            if row['id'] in CONVERSIONS and entry[0] == 'op':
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

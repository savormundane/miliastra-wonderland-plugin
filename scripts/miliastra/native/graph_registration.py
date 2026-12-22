"""How a graph registers builtin nodes that take a structure.

Such a node has no fixed kernel. The graph lists the variant once, and the node repeats the variant's key.
"""
from functools import lru_cache
import json

from authoring_io import PLUGIN
from level_authoring import integer, msg
from miliastra.native.graph_ir import CLASSES, LIST, MAP, SERVER, SERVER_TYPES, SHELL, STRUCT, base, signature, struct_of
from node_table import fill, nodes, options, plain, split_types

# The editor's number for each node in this list. It writes 1 for nodes that have none.
FAMILIES = {22: 27, 50: 23, 128: 73, 135: 76, 142: 79, 153: 77, 169: 47, 509: 8, 1158: 320, 3360: 427}
QUERY = 1158              # 以键查询字典值 lists the key and value types a dictionary takes
KEYS, VALUES = 7, 22      # how many key types, and value types for each, the editor counts
INNER = {36, 323, 337, 509}   # nodes the editor builds from smaller ones, whose inner graph it stores along
GRAPH_VARIABLE = {323, 337}
TABLE = PLUGIN / 'scripts/native-struct-nodes.json'


@lru_cache(maxsize=1)
def inner_graphs():
    return json.loads(TABLE.read_text(encoding='utf-8'))['nodes']


def dictionary_number(token):
    """The place of a dictionary among all pairs of key and value types."""
    key, value = split_types(token[2:-1])
    choices = nodes()[QUERY]['choices']
    return choices['K'].index(plain(base(key))) * VALUES + choices['V'].index(plain(base(value)))


def variant_number(row, types):
    if len(types) > 1:
        return dictionary_number(f"D<{types['K']},{types['V']}>")
    (name, found), = types.items()
    order = row['choices'][name]
    if found.startswith('D<'):
        return order.index('D') + dictionary_number(found)
    position = order.index(base(found))
    return position + KEYS * VALUES - 1 if 'D' in order and order.index('D') < position else position


def dictionary_of(types):
    if len(types) > 1:
        return f"D<{types['K']},{types['V']}>"
    return next((found for found in types.values() if found.startswith('D<')), None)


def key(row, types):
    """The variant's key, or None for a node without a structure."""
    ident = next((struct_of(found) for found in types.values() if struct_of(found)), None)
    if ident is None:
        return None
    pair = dictionary_of(types)
    shell = msg(1, integer(1, 10001) + integer(2, SERVER) + integer(3, SHELL) + integer(5, row['id']))
    if pair is None:
        return shell + integer(2, variant_number(row, types)) + integer(3, 1) + msg(100, integer(1, ident))
    first, second = split_types(pair[2:-1])
    return (shell + integer(2, variant_number(row, types)) + integer(3, 2)
            + msg(101, integer(1, SERVER_TYPES[plain(base(first))]) + integer(2, SERVER_TYPES[plain(base(second))]) + integer(3, ident)))


def port_type(row, side, index, types):
    name = row[side][index][0]
    token = fill(row[side][index][1], types)
    number = SERVER_TYPES[plain(base(token))]
    same = integer(3, number) + integer(4, number)
    if token.startswith('D<'):
        first, second = split_types(token[2:-1])
        pair = integer(3, SERVER_TYPES[plain(base(first))]) + integer(4, SERVER_TYPES[plain(base(second))])
        return integer(1, MAP) + same + msg(105, pair + integer(5, struct_of(token)))
    if token.startswith('L<') and struct_of(token):
        return integer(1, LIST) + same + msg(102, msg(1, integer(1, STRUCT) + msg(104, integer(2, struct_of(token)))))
    if struct_of(token):
        return integer(1, STRUCT) + same + msg(104, integer(2, struct_of(token)))
    if token.startswith('L<'):
        return integer(1, LIST) + same
    kind = CLASSES.get(plain(token))
    result = integer(1, kind) if kind else b''
    marks = options(row[side][index])
    if marks.get('hidden') and 'default' in marks and name.casefold() == 'count':
        blank = integer(1, kind) + integer(2, 1) + msg(4, integer(1, 1) + msg(100, integer(1, number))) + msg(102, integer(1, marks['default']))
        return result + msg(2, blank) + same
    if plain(token) != 'Bol':
        return result + same + (msg(7, integer(1, 2)) if row['id'] in GRAPH_VARIABLE and name == '变量名' else b'')
    if name == '是否触发事件':
        blank = integer(1, kind) + integer(2, 1) + msg(4, integer(1, 1) + msg(100, integer(1, number))) + msg(106, integer(1, 1))
        return result + msg(2, blank) + same + integer(6, 1) + msg(101, integer(1, 1))
    return result + same + msg(101, integer(1, 1))


def registration(row, types):
    """The entry in the graph's list."""
    inner = b''
    if row['id'] in INNER:
        stored = inner_graphs().get(f"{row['id']}:{variant_number(row, types)}")
        if stored is None:
            shown = '、'.join(types.values())
            raise ValueError(f"「{row['zh']}」还不能新写成 {shown} 类型，请改用实体上的自定义变量。")
        ident = next(struct_of(found) for found in types.values() if struct_of(found))
        inner = bytes.fromhex(stored.replace('S', integer(1, ident)[1:].hex()))
    ports = b''
    for side, number, kind in (('flow_in', 100, 1), ('flow_out', 101, 2), ('in', 102, 3), ('out', 103, 4)):
        for index in range(len(row.get(side, ()))):
            entry = integer(2, 1) + msg(3, signature(kind, index))
            if kind > 2:
                entry += msg(4, port_type(row, side, index, types))
            ports += msg(number, entry)
    return msg(1, key(row, types)) + msg(2, integer(1, FAMILIES.get(row['id'], 1))) + msg(3, ports) + inner

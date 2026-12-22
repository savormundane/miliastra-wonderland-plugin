"""The plugin's one table of builtin graph nodes (game 7.3), shared by lookup, compiler and audit.

scripts/native-nodes.json holds every node the game defines, client and server: names, pins in the order a
file stores them, types, enums and the fixed kernel of each typed variant. prepare_node_table.py rebuilds it.
"""
from functools import lru_cache
import json
import re

from authoring_io import PLUGIN

TABLE = PLUGIN / 'scripts/native-nodes.json'
# Type numbers a server graph stores.
SERVER_TYPES = {
    'Ety': 1, 'Gid': 2, 'Int': 3, 'Bol': 4, 'Flt': 5, 'Str': 6, 'L<Gid>': 7, 'L<Int>': 8, 'L<Bol>': 9,
    'L<Flt>': 10, 'L<Str>': 11, 'Vec': 12, 'L<Ety>': 13, 'Enum': 14, 'L<Vec>': 15, 'Loc': 16, 'Fct': 17,
    'L<Enum>': 18, 'Cfg': 20, 'Pfb': 21, 'L<Cfg>': 22, 'L<Pfb>': 23, 'L<Fct>': 24, 'Struct': 25,
    'L<Struct>': 26, 'D': 27, 'Snapshot': 28, 'Cred': 30, 'L<Cred>': 31,
}
# Type numbers a client graph stores. The two sets share no numbering.
CLIENT_TYPES = {
    'Ety': 1, 'L<Ety>': 2, 'Int': 3, 'L<Int>': 4, 'Bol': 5, 'L<Bol>': 6, 'Flt': 7, 'L<Flt>': 8, 'Str': 9,
    'L<Str>': 10, 'Vec': 11, 'L<Vec>': 12, 'Enum': 13, 'Gid': 14, 'L<Gid>': 15, 'Fct': 16, 'L<Enum>': 17,
    'Cfg': 18, 'Pfb': 19, 'L<Cfg>': 20, 'L<Pfb>': 21, 'Struct': 22, 'L<Struct>': 23, 'D': 24, 'L<Fct>': 25,
    'Cred': 26, 'L<Cred>': 27,
}
SIDES = {3: 'in', 4: 'out'}
FLOWS = {1: 'flow_in', 2: 'flow_out'}


@lru_cache(maxsize=1)
def table():
    data = json.loads(TABLE.read_text(encoding='utf-8'))
    if data['schema'] != 1:
        raise ValueError('Unknown node table schema')
    data['nodes'] = {row['id']: row for row in data['nodes']}
    return data


def nodes():
    return table()['nodes']


def enum_values(token):
    """'E<2>' -> {'100': '比较运算_相等', …}"""
    return table()['enums'].get(token[2:-1], {}).get('values', {})


OPTION_NAMES = 900_000_000


@lru_cache(maxsize=1)
def _option_names():
    names = {name for row in table()['enums'].values() for name in row['values'].values()}
    return sorted(names | {name.rsplit('_', 1)[-1] for name in names})


def named_option(text):
    """A number that stands for an option's name until the enum of its port is known."""
    names = _option_names()
    return OPTION_NAMES + names.index(text) if text in names else None


def option_number(token, value):
    """The stored number of an enum option given by name, by short name or already by number."""
    if isinstance(value, int):
        if value < OPTION_NAMES:
            return value
        value = _option_names()[value - OPTION_NAMES]
    values = enum_values(token)
    found = next((int(number) for number, name in values.items() if value in (name, name.rsplit('_', 1)[-1])), None)
    if found is None:
        raise ValueError(f"没有「{value}」这个选项，可选：{'、'.join(values.values())}。")
    return found


def plain(token):
    """A type as files number it: enums are one type, and so are dictionaries."""
    if token.startswith('E<'):
        return 'Enum'
    if token.startswith('L<E<'):
        return 'L<Enum>'
    if token.startswith('D<'):
        return 'D'
    return token


def type_number(token, client):
    """The stored type number of a fixed type, or None for a generic one."""
    name = plain(token)
    return None if 'R<' in name else (CLIENT_TYPES if client else SERVER_TYPES).get(name)


def pin(ident, kind, index):
    row = nodes().get(ident)
    pins = row.get(SIDES.get(kind) or FLOWS.get(kind), ()) if row else ()
    return pins[index] if index < len(pins) else None


def options(value):
    """The marks of a table pin: hidden, default, literal, kernel."""
    return value[-1] if value and isinstance(value[-1], dict) else {}


def split_types(text):
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth += (ch == '<') - (ch == '>')
        if ch == ',' and not depth:
            parts.append(text[start:i])
            start = i + 1
    return [*parts, text[start:]]


@lru_cache(maxsize=None)
def specialisations(ident):
    """kernel -> the types it fixes, such as {30: {'T': 'Int'}}"""
    row = nodes()[ident]
    names = list(row.get('choices', ()))
    return {kernel: dict(zip(names, split_types(key))) for key, kernel in row.get('kernels', {}).items()}


def fill(token, types):
    """Put the chosen types into a generic one: L<R<T>> with T=Int is L<Int>."""
    return re.sub(r'R<(\w)>', lambda m: types.get(m[1], m[0]), token)


def choice(row, token, types):
    """The position a generic value stores: where its type stands in the game's list of choices."""
    if token.startswith('D<') and 'R<' in token:
        return 0
    names = re.findall(r'R<(\w)>', token)
    if len(names) != 1 or names[0] not in types:
        return None
    order = row.get('choices', {}).get(names[0], [])
    wanted = types[names[0]]
    wanted = 'D' if wanted.startswith('D<') else wanted
    return order.index(wanted) if wanted in order else None


@lru_cache(maxsize=1)
def catalogue():
    """The table as audit rows keyed by node number, and the server type numbers by name."""
    rows = {}
    for ident, row in nodes().items():
        generic = row.get('choices') or any('R<' in p[1] for side in SIDES.values() for p in row.get(side, ()))
        entry = {
            'ID': ident, 'Name': re.sub(r'[^0-9A-Za-z]+', '_', row['en']).strip('_'),
            'Translations': {'en': row['en'], 'zh': row['zh']},
            'Type': 'Generic' if generic else 'Simple', 'Range': row['side'].capitalize(), 'Class': row['class'],
            'Inputs': [p[1] for p in row.get('in', ())], 'Outputs': [p[1] for p in row.get('out', ())],
            'TypeMappings': [],
        }
        if 'kernel' in row:
            entry['ConcreteID'] = row['kernel']
        for kernel, types in specialisations(ident).items():
            entry['TypeMappings'].append({
                'ConcreteId': kernel, 'Type': 'S<' + ','.join(f'{k}:{v}' for k, v in types.items()) + '>',
                'InputsIndexOfConcrete': [choice(row, token, types) for token in entry['Inputs']],
                'OutputsIndexOfConcrete': [choice(row, token, types) for token in entry['Outputs']],
            })
        rows[ident] = entry
    return rows, dict(SERVER_TYPES)

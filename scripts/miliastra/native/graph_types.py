"""Which types a generic node takes, worked out the same way when a graph is written as code and read back."""
import re

from miliastra.native.graph_ir import Constant, match_types
from node_table import SIDES, options, plain


class Typed(tuple):
    """A constant whose text names its type: 配置ID(3) is Typed(('Cfg', 3))."""


def literal_type(value):
    """The type a bare literal stands for, or None when the text leaves it open."""
    if isinstance(value, Typed):
        return value[0]
    if isinstance(value, bool):
        return 'Bol'
    if isinstance(value, int):
        return 'Int'
    if isinstance(value, float):
        return 'Flt'
    if isinstance(value, str):
        return 'Str'
    if isinstance(value, tuple):
        return 'Vec'
    if isinstance(value, list):
        kinds = {literal_type(item) for item in value}
        return f'L<{kinds.pop()}>' if len(kinds) == 1 and None not in kinds else None
    return None


def allowed(row, name, found):
    order = row.get('choices', {}).get(name)
    return not order or plain(re.sub(r'#\d+', '', found)) in {plain(entry) for entry in order} and (
        not found.startswith('E<') or found in order)


def infer(row, known):
    """known: (side, index) -> type. Returns generic name -> type, or None for a contradiction."""
    types = {}
    for (side, index), found in sorted(known.items(), key=lambda item: item[0][0] == 'out'):
        pins = row.get(side, ())
        if found is None or index >= len(pins) or 'R<' not in pins[index][1]:
            continue
        here = {}
        match_types(pins[index][1], found, here)
        for name, value in here.items():
            if not allowed(row, name, value):
                continue
            if types.setdefault(name, value) != value:
                return None
    return types


def generic_names(row):
    return sorted({name for side in SIDES.values() for pin in row.get(side, ())
                   for name in re.findall(r'R<(\w)>', pin[1] or '')})


def stored_value(value):
    """The content of a literal as a stored constant holds it."""
    if isinstance(value, Typed):
        return stored_value(value[1])
    return tuple(map(stored_value, value)) if isinstance(value, list) else value


__all__ = ['Constant', 'Typed', 'generic_names', 'infer', 'literal_type', 'options', 'stored_value']

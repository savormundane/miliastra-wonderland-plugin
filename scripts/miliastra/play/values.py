"""Values as node graphs handle them: what an empty pin holds, comparing, turning into text, vectors and directions."""
import math

from node_table import split_types

ZERO = {'Int': 0, 'Flt': 0.0, 'Str': '', 'Bol': False, 'Vec': (0.0, 0.0, 0.0), 'Gid': 0, 'Fct': 0, 'Cfg': 0, 'Pfb': 0, 'Enum': 0}
NOWHERE = (0.0, 0.0, 0.0)


class Fault(Exception):
    """A node that cannot do its work. The game skips it and goes on with the next one."""


def zero(token, words=None):
    """What a pin of this type holds when nothing gives it a value."""
    if not token:
        return None
    if token.startswith('L<'):
        return []
    if token.startswith('D<') or token == 'D':
        return {}
    if token.startswith('E<'):
        return 0
    if token.startswith('Struct#') and words is not None:
        return {name: zero(kind, words) for name, kind in members(words, int(token[7:]))}
    return ZERO.get(token)


def members(words, ident):
    from miliastra.native.graph_file import members as listed

    held = words.__dict__.setdefault('_members', {})
    if ident not in held:
        held[ident] = listed(words, ident)
    return held[ident]


def typed(token, value, words):
    """A stored constant as a running graph holds it: lists and dictionaries can change, structures have named members."""
    if token is None or value is None or token == 'Ety':      # no entity can be written into a graph
        return zero(token, words)
    if token.startswith('L<'):
        return [typed(token[2:-1], one, words) for one in value]
    if token.startswith('D<'):
        key, content = split_types(token[2:-1])
        pairs = value.items() if isinstance(value, dict) else value
        return {typed(key, one, words): typed(content, two, words) for one, two in pairs}
    if token.startswith('Struct#'):
        if isinstance(value, dict):
            return dict(value)
        listed = members(words, int(token[7:]))
        return {name: typed(kind, one, words) for (name, kind), one in zip(listed, tuple(value) + (None,) * (len(listed) - len(value)))}
    if token == 'Bol':
        return bool(value)
    if token == 'Flt':
        return float(value)
    return value


def equal(one, two):
    if one is two:
        return True
    if isinstance(one, float) or isinstance(two, float):
        return isinstance(one, (int, float)) and isinstance(two, (int, float)) and abs(one - two) < 1e-5
    if isinstance(one, tuple) and isinstance(two, tuple):
        return len(one) == len(two) and all(map(equal, one, two))
    return one == two


def text(value):
    if isinstance(value, bool):
        return 'True' if value else 'False'
    if isinstance(value, float):
        return f'{value:.6g}' if abs(value) < 1e15 else repr(value)
    if isinstance(value, tuple):
        return '(' + ', '.join(f'{one:.2f}' for one in value) + ')'
    return '' if value is None else str(value)


def whole(value):
    """A number as a 64 bit integer."""
    return (int(value) + (1 << 63)) % (1 << 64) - (1 << 63)


# ---- vectors: x right, y up, z ahead; rotations in degrees around x, y and z ----

def add(a, b):
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def times(a, k):
    return a[0] * k, a[1] * k, a[2] * k


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def unit(a):
    size = math.hypot(*a)
    return times(a, 1 / size) if size > 1e-9 else NOWHERE


class Rows(dict):
    """A set that keeps the order things came in, so that a play goes the same way every time."""

    def add(self, one):
        self[one] = True

    def discard(self, one):
        self.pop(one, None)


def flat(a, b):
    """How far two places are apart on the ground."""
    return math.hypot(a[0] - b[0], a[2] - b[2])


def turned(rotation, vector):
    """VECTOR of something turned by ROTATION, seen from the world. Turns around z first, then x, then y."""
    x, y, z = vector
    if rotation[2]:
        c, s = math.cos(math.radians(rotation[2])), math.sin(math.radians(rotation[2]))
        x, y = x * c - y * s, x * s + y * c
    if rotation[0]:
        c, s = math.cos(math.radians(rotation[0])), math.sin(math.radians(rotation[0]))
        y, z = y * c - z * s, y * s + z * c
    if rotation[1]:
        c, s = math.cos(math.radians(rotation[1])), math.sin(math.radians(rotation[1]))
        x, z = x * c + z * s, -x * s + z * c
    return x, y, z


def back(rotation, vector):
    """The world's VECTOR as something turned by ROTATION sees it."""
    x, y, z = vector
    if rotation[1]:
        c, s = math.cos(math.radians(rotation[1])), math.sin(math.radians(rotation[1]))
        x, z = x * c - z * s, x * s + z * c
    if rotation[0]:
        c, s = math.cos(math.radians(rotation[0])), math.sin(math.radians(rotation[0]))
        y, z = y * c + z * s, -y * s + z * c
    if rotation[2]:
        c, s = math.cos(math.radians(rotation[2])), math.sin(math.radians(rotation[2]))
        x, y = x * c + y * s, -x * s + y * c
    return x, y, z


def facing(ahead, up=(0.0, 1.0, 0.0)):
    """The rotation of something that looks AHEAD."""
    ahead = unit(ahead)
    if ahead == NOWHERE:
        return NOWHERE
    pitch, yaw = -math.degrees(math.asin(max(-1.0, min(1.0, ahead[1])))), math.degrees(math.atan2(ahead[0], ahead[2]))
    tilted = back((pitch, yaw, 0.0), up)
    return pitch, yaw, math.degrees(math.atan2(-tilted[0], tilted[1])) if math.hypot(tilted[0], tilted[1]) > 1e-6 else 0.0


def joined(one, two):
    """The rotation of something turned by TWO that stands on something turned by ONE."""
    return facing(turned(one, turned(two, (0.0, 0.0, 1.0))), turned(one, turned(two, (0.0, 1.0, 0.0))))

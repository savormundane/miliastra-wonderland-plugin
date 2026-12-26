"""What the settings of a level's own records are called: statuses, skills, items, shops, cameras and the rest.

The names are those of a game description, so a setting reads the same whether the plugin or the editor made the
record. Numbers whose meaning is not known are not named here; `rest` in readback lists them.
"""
from __future__ import annotations

from level_authoring import integer, msg
from level_inventory import fields, vals
from miliastra.native import cameras, economy, skills, sky, standings, statuses
from miliastra.native.components import UNITS, Problem, area as area_bytes
from miliastra.native.core import get
from miliastra.native.gameplay import config_ref
from miliastra.native.views import (Choice, Colour, Flag, Kinds, Named, Numbers, One, Part, Real, Ref, Rows, Setting, Text, Twin,
                                    Vector, View, Whole, edit, same, walk)

ITEM = ('item', 'equipment')


def at(place, value):
    return Setting(place, value)


class Mounted(Named):
    """A graph hung on something: {1: 1, 2: graph, 501: kind of graph}. The kind stays when there is no graph."""
    wire = 2

    def __init__(self, category=None):
        super().__init__('graph')
        self.category = category

    def get(self, parent, number, ctx):
        raw = walk(parent, str(number))
        found = get(raw, 2, 0) if raw else None
        return ctx.name(self.kinds, found) if found else None

    def put(self, parent, number, value, label, ctx):
        ident = ctx.number(self.kinds, value, label, category=self.category) if value is not None else None
        head = integer(1, 1) + integer(2, ident) if ident else b''
        return edit(parent, str(number), lambda raw: head + b''.join(row[3] for row in fields(raw) if row[0] not in (1, 2)))


class Numbered(Whole):
    """The numbers the editor gives clips, events and branches of a timeline, counted from one."""
    none = None

    def __init__(self, first):
        super().__init__(1)
        self.first = first

    def load(self, raw, ctx):
        return (raw - self.first) // skills.STEP + 1 if raw >= self.first and (raw - self.first) % skills.STEP == 0 else raw

    def store(self, value, label, ctx):
        return super().store(self.first + skills.STEP * (value - 1) if type(value) is int and 0 < value < 1000000 else value, label, ctx)


class Seconds(Whole):
    """Milliseconds, said in seconds."""

    def load(self, raw, ctx):
        return raw / 1000 if raw % 1000 else raw // 1000

    def store(self, value, label, ctx):
        return super().store(round(value * 1000) if type(value) in (int, float) else value, label, ctx)


class NumbersOf(Numbers):
    """A packed list of other records."""

    def __init__(self, kind):
        super().__init__()
        self.kind = kind

    def load(self, raw, ctx):
        return [ctx.name((self.kind,), n) for n in super().load(raw, ctx)]

    def store(self, value, label, ctx):
        return super().store([ctx.number((self.kind,), v, label) for v in value] if isinstance(value, list) else value, label, ctx)


# ---- areas ----

class Area:
    """A box, a sphere or an upright capsule. Another shape is a new area under the same number."""
    shapes = {0: ('11', View(offset_m=at('1', Vector()), size_m=at('2', Vector()), rotation_deg=at('3', Vector()))),
              1: ('12', View(offset_m=at('1', Vector()), radius_m=at('2', Real(0, 500)))),
              2: ('13', View(offset_m=at('1', Vector()), rotation_deg=at('2', Vector()), radius_m=at('3', Real(0, 500)), height_m=at('4', Real(0, 500))))}

    def read(self, record, ctx):
        place, view = self.shapes.get(get(record, 1, 0, 0), ('', View()))
        return view.read(walk(record, place) or b'', ctx)

    def write(self, record, was, now, label, ctx):
        place, view = self.shapes.get(get(record, 1, 0, 0), ('', View()))
        if isinstance(now, dict) and {k for k in now if k.endswith('_m') and k != 'offset_m'} == {k for k in was if k.endswith('_m') and k != 'offset_m'}:
            return edit(record, place, lambda inner: view.write(inner, was, now, label, ctx))
        return b''.join(row[3] for row in fields(area_bytes(now, get(record, 503, 0, 1), label)) if row[0] < 100) \
            + b''.join(row[3] for row in fields(record) if row[0] >= 100)

    def strip(self, record):
        place, view = self.shapes.get(get(record, 1, 0, 0), ('', View()))
        record = edit(record, place, view.strip) if place and walk(record, place) is not None else record
        return b''.join(row[3] for row in fields(record) if row[0] != 1)


def make_area(row, label, ctx, rows):
    return area_bytes(row, max([get(r, 503, 0, 0) for r in rows], default=0) + 1, label)


def areas(place):
    return Rows(place, Area(), make=make_area)


# ---- statuses ----

def _parameter(raw):
    kind = get(raw, 1, 0)
    if kind == 3:
        return Whole().load(get(raw, 4, 0, 0), None)
    if kind == 4:
        return Real().get(raw, 5, None)
    if kind == 5:
        return bool(get(raw, 6, 0, 0))
    if kind == 6:
        return get(raw, 7, default=b'').decode('utf-8')
    if kind == 7:
        return Vector().get(raw, 10, None)
    if kind == 11:
        inner = get(raw, 13, default=b'')
        return {'override': Text().get(inner, 1, None), 'value': Real().get(inner, 2, None)}
    raise Problem(f'参数种类 {kind}')


def _parameter_bytes(raw, value, label):
    kind = get(raw, 1, 0)
    number, codec = {3: (4, Whole()), 4: (5, Real()), 5: (6, Flag()), 6: (7, Text()), 7: (10, Vector())}.get(kind, (None, None))
    if number:
        return codec.put(raw, number, value, label, None)
    if kind == 11 and isinstance(value, dict):
        return edit(raw, '13', lambda inner: Real().put(Text().put(inner, 1, value.get('override', ''), label, None), 2, value.get('value', 0), label, None))
    raise Problem(f'{label} 的这个参数还不能改')


# Effects the plugin does not write yet but the platform names.
MORE_EFFECTS = {520001: 'no_element_attached_by_it', 560001: 'taunt_immune', 570001: 'no_movement', 690001: 'no_struggle_button', 700001: 'hurtbox_while_sprinting',
                300001: 'elemental_mastery', 980001: 'less_damage_taken_percent'}
OVERRIDES = {1720001: 'speed_percent',        # the same effect with a value a graph can replace
             **{1930000 + n: f'{word}_resistance_percent' for word, n in statuses.IMMUNE.items()}}
FILTERED = 1100001                          # an effect only some players see


class Effects:
    """The effects of a status, one after another as the editor lists them: {"speed_percent": 20}.

    An effect this plugin has no word for reads as {"number": 520001, "values": [...]}; its values can still be changed.
    """
    percent = {name for name, row in statuses.EFFECTS.items() if row[2].__qualname__.startswith(('_percent', '_amount'))}
    switch = {name for name, row in statuses.EFFECTS.items() if row[2] is statuses._switch}
    names = {row[0]: name for name, row in statuses.EFFECTS.items()}
    elements = {statuses.ATTACHED + n: ('attach', word) for word, n in statuses.ELEMENTS.items()} \
        | {statuses.IMMUNITY + n: ('immune', word) for word, n in statuses.IMMUNE.items()}

    def one(self, row, ctx):
        number, given = get(row, 1, 0), vals(fields(row), 2)
        seen_by = lambda raw: {'seen_by': ctx.name(('graph',), get(get(raw, 12, default=b''), 2, 0))} if get(get(raw, 12, default=b''), 2, 0) else {}
        name = self.names.get(number)
        try:
            if number == statuses.SHIELD:
                return {'shield': ctx.name(('shield',), get(get(given[0], 12), 2, 0))}
            if number in self.elements:
                return {self.elements[number][0]: self.elements[number][1]}
            if number in MORE_EFFECTS:
                return {MORE_EFFECTS[number]: _parameter(given[0]) if given else True}
            if number in OVERRIDES:
                return {OVERRIDES[number]: _parameter(given[0])}
            if number == FILTERED:
                name = 'effect'
            if name in self.switch and not given:
                return {name: True}
            if name in self.percent:
                return {name: _parameter(given[0])}
            if name == 'super_jump':
                return {name: [_parameter(p) for p in given]}
            if name == 'effect':
                ident, point, _, _, offset, turn, scale = (_parameter(p) for p in given[:7])
                return {name: {'id': ident, **(seen_by(given[8]) if number == FILTERED else {}), 'at': point, **({'offset_m': offset} if any(offset) else {}), **({'rotation_deg': turn} if any(turn) else {}),
                               **({'scale': scale} if scale != 1 else {})}}
            if name in ('outline', 'see_through'):
                colour, who = (*given, b'')[:2] if name == 'outline' else given[::-1]       # older levels hold the colour alone
                words = {n: word for word, n in statuses.COLOURS.items()}
                return {name: {'color': words.get(_parameter(colour), _parameter(colour)), **seen_by(who)}}
            if name == 'hidden':
                return {name: {**seen_by(given[0]), 'mute_effects': _parameter(given[1]), 'mute_sounds': _parameter(given[2])}}
            if name == 'invisible':
                who = seen_by(given[0])
                return {name: {'unseen_by': who['seen_by']} if who else {}}
        except (Problem, ValueError, IndexError, TypeError):
            pass
        values = []
        for raw in given:
            try:
                values.append(_parameter(raw))
            except Problem:
                values.append(None)       # a choice among other records, or a list
        return {'number': number, 'values': values}

    def read(self, record, ctx):
        return [self.one(row, ctx) for row in vals(fields(walk(record, '3') or b''), 1)]

    def made(self, row, label, ctx):
        if not isinstance(row, dict) or len(row) != 1:
            raise Problem(f'{label} 写一个效果，例如 {{"speed_percent": 20}}')
        (name, value), = row.items()
        if name == 'shield':
            return integer(1, statuses.SHIELD) + msg(2, statuses._filter(ctx.number(('shield',), value, label)))
        if name in ('attach', 'immune'):
            words, start = (statuses.ELEMENTS, statuses.ATTACHED) if name == 'attach' else (statuses.IMMUNE, statuses.IMMUNITY)
            if value not in words:
                raise Problem(f"{label}.{name} 须是 {'、'.join(words)} 之一")
            return integer(1, start + words[value]) + msg(2, statuses._int(1000) if name == 'attach' else statuses._bool(True))
        if name not in statuses.EFFECTS:
            raise Problem(f"{label} 没有 {name} 这个效果，可写 {'、'.join((*statuses.EFFECTS, 'shield', 'attach', 'immune'))}")
        number, _, write = statuses.EFFECTS[name]
        return integer(1, number) + b''.join(msg(2, p) for p in write(value, f'{label}.{name}', ctx.data))

    def changed(self, held, was, now, label, ctx):
        if isinstance(now, dict) and 'number' in was and now.get('number') == was['number']:
            values = now.get('values')
            if not isinstance(values, list) or len(values) != len(was['values']) or set(now) != {'number', 'values'}:
                raise Problem(f"{label}.values 须是 {len(was['values'])} 项")
            rows, k = [], 0
            for n, w, v, raw in fields(held):
                if (n, w) == (2, 2):
                    rows.append(raw if values[k] == was['values'][k] else msg(2, _parameter_bytes(v, values[k], f'{label}.values[{k + 1}]')))
                    k += 1
                else:
                    rows.append(raw)
            return b''.join(rows)
        kind = get(held, 1, 0)
        if (kind in MORE_EFFECTS or kind in OVERRIDES) and isinstance(now, dict) and list(was) == list(now) and len(vals(fields(held), 2)) == 1:
            return b''.join(msg(2, _parameter_bytes(v, next(iter(now.values())), label)) if n == 2 else raw for n, _, v, raw in fields(held))
        if kind == FILTERED and isinstance(now, dict) and list(now) == ['effect']:
            plain = lambda row: {'effect': {k: v for k, v in row['effect'].items() if k != 'seen_by'}}
            if was['effect'].get('seen_by') != now['effect'].get('seen_by'):
                raise Problem(f'{label}.effect 的 seen_by 请在编辑器里改')
            before, after = (vals(fields(self.made(plain(row), label, ctx)), 2)[:7] for row in (was, now))
            mine = vals(fields(held), 2)
            return integer(1, FILTERED) + b''.join(msg(2, a if b != a else m) for m, b, a in zip(mine, before, after)) + b''.join(msg(2, m) for m in mine[7:])
        fresh = self.made(now, label, ctx)
        if list(was) != list(now) or get(fresh, 1, 0) != get(held, 1, 0):
            return fresh
        # Only the parameters that differ are written; the others keep what the editor chose.
        try:
            before = vals(fields(self.made(was, label, ctx)), 2)
        except (Problem, ValueError):
            before = []
        after, mine = vals(fields(fresh), 2), vals(fields(held), 2)
        if len(before) != len(after) or len(mine) < len(after):
            return fresh
        after += mine[len(after):]
        kept = [m if k < len(before) and before[k] == a else a for k, (m, a) in enumerate(zip(mine, after))]
        return integer(1, get(held, 1, 0)) + b''.join(msg(2, p) for p in kept)

    def write(self, record, was, now, label, ctx):
        listing = Rows('3.1', self, make=lambda row, where, ctx, rows: self.made(row, where, ctx))
        rows = Rows.__new__(Rows)
        rows.__dict__.update(listing.__dict__)
        rows.view = type('Row', (), {'write': staticmethod(self.changed)})()
        return rows.write(record, was, now, label, ctx)

    def strip(self, record):
        def left(held):
            out = b''
            for n, _, row, raw in fields(held):
                if n != 1:
                    out += raw
                elif 'number' in (seen := self.one(row, Nameless())):
                    out += msg(1, integer(1, seen['number']))
            return out
        return edit(record, '3', left) if walk(record, '3') is not None else record

    def empty(self, value):
        return False


class Nameless:
    """Stands in for the names of a level where only the shape matters."""
    data = b''

    def name(self, kinds, number):
        return number

    def number(self, kinds, value, label, category=None):
        return value


class Lasting:
    """seconds, or nothing for a status that stays until it is taken away."""

    def read(self, record, ctx):
        return None if walk(record, '1') is None or get(walk(record, '1'), 4, 0, 0) else Real().get(walk(record, '1'), 1, ctx)

    def write(self, record, was, now, label, ctx):
        def change(head):
            head = Flag().put(head, 4, now is None, label, ctx)
            return head if now is None else Real(0.001, 86400).put(head, 1, now, label, ctx)
        return edit(record, '1', change)

    def strip(self, record):
        return at('1.1', Real()).strip(at('1.4', Flag()).strip(record))

    def empty(self, value):
        return value is None


def status_of(row, label, ctx, rows):
    return integer(1, 1) + integer(2, ctx.number(('status',), row['status'], label))


STATUS = View(usual={'stack_limit': 1, 'refreshes_when_full': True, 'longer_seconds': 1, 'most_from_others': 1}, seconds=Lasting(), stack_limit=at('1.5', Whole(1, 9999)), icon=at('6', Whole(1)), graph=at('1.2', Mounted(20003)),
              refreshes_when_full=at('1.6', Flag()), shares_time=at('1.7', Flag()), longer_seconds=at('1.9', Real(0)), longest_seconds=at('1.8', Real(0)), keeps_longest=at('1.10', Flag()),
              most_from_others=at('2.4', Whole(1)),
              units=at('3.2', Numbers(UNITS)), effects=Effects(),
              gives_way_to=One(Rows('4.1', View(status=at('2', Named('status'))), make=status_of), 'status'),
              replaces_statuses=One(Rows('5.1', View(status=at('2', Named('status'))), make=status_of), 'status'))
SHIELD = View(usual={'share': 1, 'ratio': 1}, amount=at('2.2', Real(0)), share=at('1.2', Real(0, 1)), ratio=at('4.2', Real(0, 1000)))


# ---- skills ----

CLIP, EVENT, BRANCH, TRACK = (Numbered(first) for first in (skills.CLIP, skills.EVENT, skills.BRANCH, skills.GRAPH_TRACK))
SKILL_GRAPH = lambda place: at(place, Named('graph'))


class Marks:
    """Several fields that are on or off, as the list of those that are on."""

    def __init__(self, parent, words):
        self.parent, self.words = parent, words

    def read(self, record, ctx):
        held = walk(record, self.parent) or b''
        return [word for word, number in self.words.items() if get(held, number, 0, 0)]

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, list) or any(v not in self.words for v in now):
            raise Problem(f"{label} 须是列表，可写 {'、'.join(map(str, self.words))}")

        def change(held):
            for word, number in self.words.items():
                held = Flag().put(held, number, word in now, label, ctx) if (word in now) != (word in (was or [])) else held
            return held
        return edit(record, self.parent, change)

    def strip(self, record):
        return edit(record, self.parent, lambda held: b''.join(row[3] for row in fields(held) if row[0] not in self.words.values())) if walk(record, self.parent) is not None else record

    def empty(self, value):
        return not value


SHOWN = View(usual={'scale': 1, 'at': 'GI_RootNode'}, id=at('1', Whole(1)), at=at('2', Text(40)), offset_m=at('3', Vector()), rotation_deg=at('4', Vector()),
             scale=at('5', Real(0, 50)))
class Merged:
    """The settings of a part shown among those of its owner."""

    def __init__(self, part):
        self.part, self.parts = part, part.view.parts

    def read(self, record, ctx):
        return self.part.read(record, ctx) or {}

    def write(self, record, was, now, label, ctx):
        return self.part.write(record, was, now, label, ctx)

    def strip(self, record):
        return self.part.strip(record)


STATES = {'effect': (1, Merged(Part('21.11', View(usual=SHOWN.usual, **{**SHOWN.parts, 'id': Twin('1', Whole(1), ('8.2', Whole(), same))})))), 'turn': (2, Merged(Part('21.12', View(deg_per_second=at('1', Real()))))),
          'free': (4, Merged(Part('21.14', View(by=Marks('', {'moving': 4, 1: 1, 2: 2, 3: 3}), blend_seconds=at('5', Real(0, 60)))))), 'free_for_skills': (5, View()),
          'aim': (8, Merged(Part('21.18', View(fov_deg=at('1', Real(1, 179)), offset_m=at('2', Vector()), enter_seconds=at('3', Real(0, 60)), leave_seconds=at('4', Real(0, 60)),
                                               lowest_pitch_deg=at('5', Real(-89, 89)), highest_pitch_deg=at('6', Real(-89, 89)))))),
          'crosshair': (9, View()), 'turn_to_target': (11, Merged(Part('21.21', View(point=at('2', Text(40)), deg_per_second=at('6', Real(0)))))),
          }
STATE = Kinds('21.1', STATES,
              common=View(clip=at('7', CLIP), start_ms=at('3', Real(0, 600000)), ms=at('4', Real(0, 1e6))))
WINDOW = lambda number, word: View(**{word: at('1', number), 'from': at('2', Real(0, 1)), 'to': at('3', Real(0, 1))})
TIMELINE = {
    'clips': Rows('1.3', View(usual={'portion': 1}, number=at('6', CLIP), animation=at('2', Whole(1)), portion=at('3', Real(0, 600)), slot=at('1', Whole(0, 100)), branch=at('5', BRANCH),
                              starts_at=at('7', Real(0, 1)), speed=at('8', Real(0, 100)))),
    'at_start': Rows('1.4', View(graph=SKILL_GRAPH('1'), clip=at('4', CLIP))),
    'at_end': Rows('1.5', View(graph=SKILL_GRAPH('1'), clip=at('4', CLIP))),
    'events': Rows('1.6', View(graph=SKILL_GRAPH('1'), clip=at('6', CLIP), at_ms=at('4', Real(0, 1e6)))),
    'states': Rows('1.7', STATE),
    'branches': Rows('1.11', View(number=at('1', BRANCH), name=at('2', Text(40)))),
    'branch_windows': Rows('1.14.21.16.1', WINDOW(BRANCH, 'branch')),
    'combo_windows': Rows('1.13', View(usual={'to': 1}, clip=at('3', CLIP), open=at('21.17.1', Real(0, 1)), goes=Rows('21.17.2', WINDOW(CLIP, 'clip')), begins=at('5', Real(0, 1)), to=at('6', Real(0, 1)),
                                       blend_seconds=at('21.17.4', Real(0, 60)))),
}


def timeline(line=1):
    """The settings of one line of a skill; a combo keeps its charged ending in a line of its own."""
    move = lambda rows: Rows(f"4[35].45.{line}{('1.' + rows.place)[3:]}", rows.view)
    return {name: move(rows) for name, rows in TIMELINE.items()}

MODES = Choice({'instant': 0, 'hold': 1, 'normal': 2, 'combo': 3, 'aim': 4})
class OfCombo(Setting):
    """A setting of combos. The editor keeps it on in other skills too, where it does nothing."""

    def read(self, record, ctx):
        return super().read(record, ctx) if get(walk(record, '4[21].30.1.1') or b'', 4, 0) == 3 else None


SKILL = View(
    usual={'mode': None, 'icon': 20001, 'charges': 1, 'total_uses': 1},
    mode=at('4[21].30.1.1.4', MODES), icon=at('4[21].30.1.1.7', Whole(1)), keeps_from_edges=at('4[21].30.1.2.2', Flag()), in_air=at('4[21].30.1.2.3', Flag()), clears_speed=at('4[21].30.1.2.5', Flag()),
    also_while=Marks('4[21].30.1.2', {'hit': 6, 'hit_in_air': 7, 'swimming': 8, 'climbing': 9}), note=at('4[21].30.1.2.4', Text(200)),
    has_cooldown=at('4[21].30.1.3.2', Flag()), cooldown_seconds=at('4[21].30.1.3.3', Seconds(0, 86400000)), limited=at('4[21].30.1.3.4', Flag()), charges=at('4[21].30.1.3.5', Whole(1, 9999)),
    costs=at('4[21].30.1.3.6', Flag()), cost=at('4[21].30.1.3.8', Real(0)), resource=at('4[21].30.1.3.17', Named('skill_resource')),
    group=at('4[21].30.1.3.19', Named('skill_group')),
    goes_when_used_up=at('4[21].30.1.4.1', Flag()), total_uses=at('4[21].30.1.4.2', Whole(1, 9999)),
    graphs=One(Rows('4[21].30.1.5', View(graph=SKILL_GRAPH('1'))), 'graph'), can_move=at('4[21].30.1.6.2', Flag()), own_launch_time=at('4[21].30.1.6.3', Flag()), launch_seconds=at('4[21].30.1.6.4', Real(0, 60)),
    can_charge=OfCombo('4[21].30.1.7.1', Flag()), charge_shares_windup=OfCombo('4[21].30.1.7.2', Flag()),
    **timeline(), charged=Part('', View(**timeline(4))))
CREATURE_SKILL = View(usual={'icon': 20001, 'when_reachable': True, 'when_unreachable': True}, icon=at('4[73].78.1.1.1', Whole(1)), interrupts=at('4[73].78.1.3.1', Flag()), face_target=at('4[73].78.1.3.2', Flag()), without_target=at('4[73].78.1.3.3', Flag()),
                      when_reachable=at('4[73].78.1.3.4', Flag()), when_unreachable=at('4[73].78.1.3.5', Flag()),
                      creature=at('4[73].78.1.2.1', Whole(1)),
                      **timeline())


class Search:
    """How a skill looks for its target: a cylinder, or a fan with an angle."""
    base = '4[21].30.1.3'

    def fields(self, record):
        return (11, 12, 13) if get(walk(record, self.base) or b'', 9, 0) == 1 else (15, 16, None)

    def read(self, record, ctx):
        numbers, held = self.fields(record), walk(record, self.base)
        return {} if held is None else {name: Real().get(held, n, ctx) for name, n in zip(('radius_m', 'height_m', 'angle_deg'), numbers) if n}

    def write(self, record, was, now, label, ctx):
        fan = 'angle_deg' in (now or {})
        if not isinstance(now, dict) or set(now) - {'radius_m', 'height_m', 'angle_deg'}:
            raise Problem(f'{label} 可写 radius_m、height_m、angle_deg')

        def change(held):
            held = Whole().put(held, 9, 1 if fan else 2, label, ctx)
            for name, n in zip(('radius_m', 'height_m', 'angle_deg'), (11, 12, 13) if fan else (15, 16)):
                if name in now and now[name] != (was or {}).get(name) or fan != ('angle_deg' in (was or {})):
                    held = Real(0, 500).put(held, n, now.get(name, 1), label + '.' + name, ctx)
            return held
        return edit(record, self.base, change)

    def strip(self, record):
        return edit(record, self.base, lambda held: b''.join(row[3] for row in fields(held) if row[0] not in (9, 11, 12, 13, 15, 16)))

    def empty(self, value):
        return value in ({}, {'radius_m': 1, 'height_m': 1})


SKILL.parts['target'] = Search()
SKILL_RESOURCE = View(most=at('4[24].33.1.1', Real(0)), grows=at('4[24].33.1.2', Choice({'always': 0, 'kept': 1, 'lost': 2})))
SKILL_GROUP = View(animation_speed=at('4[74].83.1.1', Real(0)), cooldown=at('4[74].83.1.2', Real(0)))


# ---- items, shops, backpacks ----

def holding(row, label, ctx, rows):
    return msg(1, config_ref(ctx.number(('item', 'equipment', 'currency'), row.get('what'), label + '.what'))) + integer(2, row.get('amount', 1))


def holdings(place):
    return Rows(place, View(what=at('1', Ref('item', 'equipment', 'currency')), amount=at('2', Whole(0))), make=holding)


def price(row, label, ctx):
    return economy.price_record(ctx.number(('currency',), row.get('currency'), label + '.currency'), row.get('price', 1))


def sold(row, label, ctx, rows):
    return (integer(1, max([get(r, 1, 0, 0) for r in rows], default=0) + 1) + msg(2, config_ref(ctx.number(ITEM, row.get('item'), label + '.item'))) + integer(3, 1) + integer(4, 1)
            + msg(5, price(row, label, ctx)) + (integer(7, 1) + integer(8, row['stock']) if 'stock' in row else integer(8, 1)))


def bought(row, label, ctx, rows):
    return msg(1, config_ref(ctx.number(ITEM, row.get('item'), label + '.item'))) + integer(2, 1) + integer(3, 1) + msg(4, price(row, label, ctx))


DROPS_FOR = Choice({'everyone': 4350, 'each': 4351})      # one for all players, or one for each


def basics(place):
    return dict(icon_id=at(f'{place}.4', Whole(1)), max_stack=at(f'{place}.1.1', Whole(1)), rarity=at(f'{place}.1.4', Choice(economy.RARITY)),
                tab=at(f'{place}.1.5', Choice({'equipment': 4300, 'valuable': 4301, 'material': 4302, 'consumable': 4303})), description=at(f'{place}.1.501', Text()),
                worth=Rows(f'{place}.1.2', View(currency=at('1', Ref('currency')), amount=at('2', Whole(0)))), graph=at(f'{place}.1.6', Mounted(20005)),
                drop=at(f'{place}.2.1.4', Ref('template')), drops_for=at(f'{place}.2.1.3', DROPS_FOR), has_worth=at(f'{place}.1.3', Flag()),
                shows_worth=at(f'{place}.1.502', Flag()), can_destroy=at(f'{place}.3.1', Flag()), can_trade=at(f'{place}.3.2', Flag()), can_use=at(f'{place}.3.3', Flag()),
                use_many=at(f'{place}.3.4', Flag()), auto_use=at(f'{place}.3.5', Flag()), cooldown_seconds=at(f'{place}.3.6', Real(0, 3600)),
                group_cooldown_seconds=at(f'{place}.3.7', Real(0, 3600)))


_item = basics('4[39].49.1')
_usual = {'can_destroy': True, 'can_trade': True, 'drops_for': 'everyone', 'has_worth': True, 'shows_worth': True}
_worn = dict(type=at('4[39].49.1.11.3', Ref('equipment_type')), affix_group=at('4[39].49.1.11.4', Ref('affix_group')),
             affixes=One(Rows('4[39].49.1.11.5', View(affix=at('2', Named('affix'))),
                              make=lambda row, label, ctx, rows: config_ref(ctx.number(('affix',), row['affix'], label))), 'affix'))
ITEM_VIEW = View(usual={**_usual, 'max_stack': 999, 'rarity': 'green', 'tab': 'valuable'}, **_item, **_worn)
EQUIPMENT_VIEW = View(usual={**_usual, 'max_stack': 9999, 'tab': 'equipment'}, **_item, **_worn)
CURRENCY = View(icon_id=at('4[41].54.1.1', Whole(1)))
BACKPACK = View(usual={'capacity': 10}, capacity=at('4[42].55.1.1', Whole(1)))
SHOP = View(usual={'sells_from': 'list'}, sells_from=at('4[48].58.1.4', Choice({'list': 1, 'backpack': 2})), sell=Rows('4[48].58.1.6.1', View(usual={'on_sale': True}, number=at('1', Whole(1)), item=at('2', Ref(*ITEM)), currency=at('5.1', Ref('currency')), price=at('5.2', Whole(0)), tab=at('3', Whole(1)), on_sale=at('4', Flag()), limited=at('7', Flag()),
                                             stock=at('8', Whole(0)), order=at('6', Whole())), make=sold),
            buy=Rows('4[48].58.1.5.1', View(usual={'on_sale': True, 'order': 1}, order=at('2', Whole()), on_sale=at('3', Flag()), item=at('1', Ref(*ITEM)), currency=at('4.1', Ref('currency')), price=at('4.2', Whole(0))), make=bought),
            backpack_items=One(Rows('4[48].58.1.7.1', View(item=at('1', Ref(*ITEM)))), 'item'))
AFFIX = View(text=at('4[43].51.1.501.501', Text(100)), least=at('4[43].51.1.4.1', Real()), most=at('4[43].51.1.4.2', Real()), status=at('4[43].51.1.1.53.1', Ref('status')))
EQUIPMENT_SLOTS = View(slots=Rows('4[46].56.1.2.1', View(name=at('5', Text(20)), type=at('4', Ref('equipment_type')), icon_id=at('3', Whole(1)))))


# ---- classes ----

class Levels:
    """Experience needed for each level."""
    rows = One(Rows('4[9].17.1.6', View(needed=at('2', Whole(0))), make=lambda row, label, ctx, rows: integer(1, max([get(r, 1, 0, 0) for r in rows], default=0) + 1)
                    + integer(2, row['needed'])), 'needed')

    def read(self, record, ctx):
        found = self.rows.read(record, ctx)
        while found and found[-1] == 500:       # what the editor fills in up to the last level it can hold
            found.pop()
        return found

    def write(self, record, was, now, label, ctx):
        many = len(self.rows.read(record, ctx))
        if not isinstance(now, list):
            raise Problem(f'{label} 须是每一级需要的经验')
        full = lambda value: value + [500] * (max(many, len(now)) - len(value))
        return self.rows.write(record, was + [500] * (many - len(was)), full(now), label, ctx)

    def strip(self, record):
        return edit(record, '4[9].17.1', lambda held: b''.join(row[3] for row in fields(held) if row[0] != 6)) if walk(record, '4[9].17.1') is not None else record

    def empty(self, value):
        return not value


class Holder(Text):
    """Who carries the graphs of a class."""
    words = {'AvatarBP': 'character', 'PlayerBP': 'player'}

    def load(self, raw, ctx):
        return self.words.get(raw.decode('utf-8'), raw.decode('utf-8'))

    def store(self, value, label, ctx):
        return super().store({v: k for k, v in self.words.items()}.get(value, value), label, ctx)


class SkillSlots:
    """Which skill each button of the character casts. In the air a slot may cast another one."""
    place = '4[25].34.1'
    keys = {'normal': 0, 'sprint': 2, '1': 11, '2': 12, '3': 13, '4': 14, **{f'custom_{n}': 20 + n for n in range(1, 16)}}
    words = {n: word for word, n in keys.items()}

    def _spot(self, number, row):
        """The word for one row of the lists."""
        word = self.words.get(get(row, 1, 0, 0) % 100)
        return {2: 'normal', 8: 'sprint'}.get(number) or (('air_' if number == 10 else '') + word if word else None)

    def read(self, record, ctx):
        found = {}
        for number, wire, row, _ in fields(walk(record, self.place) or b''):
            if wire == 2 and number in (2, 4, 6, 8, 10) and get(row, 2, 0) and self._spot(number, row):
                found[self._spot(number, row)] = ctx.name(('skill',), get(row, 2, 0))
        return found

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, dict):
            raise Problem(f'{label} 须是对象，如 {{"1": "技能名"}}')
        was, wanted = was or {}, {word: now.get(word) for word in {*(was or {}), *now} if (was or {}).get(word) != now.get(word)}

        def change(held):
            out = b''
            for number, wire, row, raw in fields(held):
                word = self._spot(number, row) if wire == 2 and number in (2, 4, 6, 8, 10) else None
                if word in wanted:
                    value = wanted.pop(word)
                    row = Named('skill').put(row, 2, value, f'{label}.{word}', ctx)
                    if number == 8 and value is not None:
                        row = Whole().put(row, 1, 2, label, ctx)       # a sprint of its own
                    raw = msg(number, row)
                out += raw
            if wanted:
                raise Problem(f"{label} 没有 {'、'.join(wanted)} 这个位置")
            return out
        return edit(record, self.place, change)

    def strip(self, record):
        def left(held):
            return b''.join(raw for number, wire, row, raw in fields(held) if not (wire == 2 and number in (2, 4, 6, 8, 10) and (self._spot(number, row) or not row)))
        return edit(record, self.place, left) if walk(record, self.place) is not None else record

    def empty(self, value):
        return not value


CLASS = View(
    usual={'scan_by': 'view'},
    layout=at('4[8].16.1.2', Named('layout')), camera=at('4[8].16.1.1', Named('camera')),
    jump=at('4[8].16.1.3', Flag()), sprint=at('4[8].16.1.4', Flag()), climb=at('4[8].16.1.5', Flag()), glide=at('4[8].16.1.6', Flag()),
    level=at('4[9].17.1.1', Whole(1)), highest_level=at('4[9].17.1.2', Whole(1)), experience=Levels(),
    health=at('4[10].18.1.1', Real(0)), attack=at('4[10].18.1.2', Real(0)), defence=at('4[10].18.1.3', Real(0)), stamina=at('4[10].18.1.5', Real(0)),
    growth=at('4[10].18.1.4', Choice({'none': 10200001, 'default': 10300001, 'custom': 10400001})), growth_curve=at('4[10].18.1.501', Named('curve')),
    statuses=at('4[11].19.1.1', NumbersOf('status')),
    skills=SkillSlots(), scan_by=at('4[8].16.1.7', Choice({'view': 5100, 'distance': 5101})),
    graphs=Rows('5[3].13.1', View(on=at('501', Holder()), graphs=One(Rows('1', View(graph=at('2', Named('graph')))), 'graph'))), interrupt_limit=at('4[27].36.1.2', Real(0)),
    interrupt_decay=at('4[27].36.1.3', Real(0)), interrupt_seconds=at('4[27].36.1.4', Real(0)))


# ---- the rest of the shared settings ----

SCAN_TAG = View(icon_id=at('4[55].67.1.502.501', Whole(1)), nearest_m=at('4[55].67.1.501.507.1', Real(0, 500)), farthest_m=at('4[55].67.1.501.507.2', Real(0, 500)),
                view_width=at('4[55].67.1.503.502', Real(0, 1)), view_height=at('4[55].67.1.503.503', Real(0, 1)))
LIGHT = View(usual={'kind': 'point'}, kind=at('4[69].74.1.1.1', Choice({'point': 0, 'spot': 1})), position_m=at('4[69].74.1.1.3', Vector()), rotation_deg=at('4[69].74.1.1.4', Vector()), range_m=at('4[69].74.1.1.2', Real(0)),
             radius_m=at('4[69].74.1.1.51.2', Real(0)), intensity=at('4[69].74.1.1.51.3', Real(0)), color=at('4[69].74.1.1.51.4', Colour()),
             spot=Part('4[69].74.1.1.52', View(reach_m=at('2', Real(0)), angle_deg=at('3', Real(0, 180)), intensity=at('4', Real(0)), color=at('5', Colour()))))


# ---- records with a section of their own ----

class CameraLook:
    """Angles and zoom of a camera as pairs."""

    def __init__(self, first, second, base='2'):
        self.pair, self.base = (first, second), base

    def read(self, record, ctx):
        held = walk(record, self.base) or b''
        return [Real().get(held, n, ctx) for n in self.pair]

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, list) or len(now) != 2:
            raise Problem(f'{label} 须是 [最小, 最大]')
        return edit(record, self.base, lambda held: Real().put(Real().put(held, self.pair[0], now[0], label, ctx), self.pair[1], now[1], label, ctx))

    def strip(self, record):
        return edit(record, self.base, lambda held: b''.join(row[3] for row in fields(held) if row[0] not in self.pair)) if walk(record, self.base) is not None else record

    def empty(self, value):
        return value == [0, 0]


CAMERA = View(mode=at('2.12', Choice({name: row['number'] for name, row in cameras.MODES.items()})), distance_m=at('2.2', Real(0, 500)), zoom_m=CameraLook(5, 6),
              fov_deg=at('2.3', Real(1, 179)), offset_m=at('2.4', Vector()), yaw_deg=CameraLook(15, 16), pitch_deg=CameraLook(17, 18), fixed_yaw_deg=at('2.20', Real(-360, 360)),
              ignore_collision=at('2.19', Flag()), turns_with=at('2.13', Flag()), follows_turning=at('2.21', Flag()), only_while_moving=at('2.22', Flag()),
              return_deg_per_second=at('2.23', Real(0, 360)), damped=at('2.32', Flag()), damping=at('2.33', Vector()))
PATH = View(points=One(Rows('4[54].64.1.3', View(point=at('2', Vector()))), 'point'))
LEADERBOARD = View(priority=at('2', Whole(0, 999)), resets=at('3', Flag()), shows=at('5', Choice(standings.SHOWS)), high_first=at('6', Flag()))
ACHIEVEMENT = View(usual={'goal': 1}, goal=at('6', Whole(1)), description=at('4', Text(60)), rarity=at('7', Choice(standings.RARITY)))
SCORE_GROUP = View(win=at('2', Whole()), lose=at('3', Whole()), draw=at('4', Whole()), escape=at('5', Whole()), players=at('501', Numbers()))
TIMER = View(seconds=at('2', Real(0)))

class Sky:
    """天空. A sky that stands still keeps every curve's value at its hour, so the writer of skies does the changes."""
    parts = dict.fromkeys(sky.WORDS)

    def read(self, record, ctx):
        found = {'follow_clock': True} if get(record, 3, 0, 0) else {'hour': get(record, 58, 0, 0) or get(record, 6, 0, 0) or 0}
        curved = any(row[0] in sky.CURVES for row in fields(record))
        for name, numbers in sky.SKY.items():
            if get(record, numbers[0], 0, 0):
                found[name] = {key: sky.read_look(record, number, usual=False) if curved else Real().get(record, plain, ctx)
                               for (group, key), (plain, number) in sky.AMOUNTS.items() if group == name}
                if name == 'milky_way' and curved and (colour := sky.read_look(record, sky.MILKY)):
                    found[name]['color'] = colour
        angle = Vector().load(get(record, 8, default=b''), ctx)
        if angle != list(sky.ANGLE):
            found['light_angle_deg'] = angle
        for name in sky.LOOKS:
            held = {label.rpartition('.')[2]: value for label, number, _ in sky.spread(name, None) if (value := sky.read_look(record, number)) is not None}
            if held:
                found[name] = held if isinstance(sky.LOOKS[name], dict) else held[name]
        return found

    def write(self, record, was, now, label, ctx):
        if was == now:
            return record
        if not isinstance(now, dict) or set(now) - set(self.parts):
            raise Problem(f"{label} 可写 {'、'.join(self.parts)}")
        op = {k: v for k, v in now.items() if was.get(k) != v} | {k: False if k in sky.SKY else None for k in was if k not in now and k not in ('hour', 'follow_clock')}
        if 'hour' in op or 'follow_clock' in op:       # every curve moves to the new time; what was set by hand stays
            op |= {k: v for k, v in now.items() if k not in ('hour', 'follow_clock')}
        return sky.painted(record, op)

    def strip(self, record):
        told = {3, 6, 8, 9, 10, 58, 60, 502, sky.MILKY, *(n for numbers in sky.SKY.values() for n in numbers), *(n for _, n in sky.AMOUNTS.values()),
                *(n for name in sky.LOOKS for _, n, _ in sky.spread(name, None))}
        return b''.join(row[3] for row in fields(record) if row[0] not in told)


# kind -> (view, how its content lies in the record). Config records of section 15 by their native number.
CONFIGS = {
    'status': (1, STATUS, '4[6].21.1'), 'class': (4, CLASS, ''), 'skill': (6, SKILL, ''), 'skill_resource': (7, SKILL_RESOURCE, ''), 'item': (9, ITEM_VIEW, ''),
    'equipment': (10, EQUIPMENT_VIEW, ''), 'equipment_type': (14, View(), ''), 'currency': (11, CURRENCY, ''), 'backpack': (12, BACKPACK, ''), 'equipment_slots': (13, EQUIPMENT_SLOTS, ''),
    'affix': (16, AFFIX, ''), 'shop': (17, SHOP, ''), 'scan_tag': (18, SCAN_TAG, ''), 'shield': (22, SHIELD, '4[51].61.1'), 'light': (27, LIGHT, ''), 'environment': (26, Sky(), '4[70].75.1.1'),
    'creature_skill': (28, CREATURE_SKILL, ''), 'skill_group': (31, SKILL_GROUP, ''),
}

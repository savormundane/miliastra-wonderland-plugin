"""What the parts of an element, a creature or a placed object are called: graphs, variables, components and combat numbers.

Names are those `native_components` takes. Where the editor stores one thing twice, both places are written.
"""
from __future__ import annotations

from level_authoring import integer, msg, text
from level_inventory import fields, vals
from miliastra.native import components as C, creatures
from miliastra.native.components import Problem, tag
from miliastra.native.core import get
from miliastra.native.record_views import DROPS_FOR, Area, Merged, Mounted, areas, at, holdings
from miliastra.native.value_views import Variable
from miliastra.native.views import (Choice, Colour, Flag, Kinds, Named, Numbers, One, Part, Real, Ref, Rows, Setting, Text, Twin, Value, Vector, View, Whole,
                                    edit, same, walk)


class Inside:
    """A view of the message at a place within each entry."""

    def __init__(self, place, view):
        self.place, self.view = place, view

    def read(self, record, ctx):
        return self.view.read(walk(record, self.place) or b'', ctx)

    def write(self, record, was, now, label, ctx):
        return edit(record, self.place, lambda inner: self.view.write(inner, was, now, label, ctx))

    def strip(self, record):
        return edit(record, self.place, self.view.strip)


class Targets:
    """Which units a trigger answers to: the wanted ones in 503, the others in 3."""
    words = {number: word for word, number in C.TARGETS.items()}

    def read(self, record, ctx):
        left = get(record, 3)
        return [self.words[n] for n in range(3) if n not in (left or b'')]

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, list) or not now or any(v not in C.TARGETS for v in now):
            raise Problem(f"{label} 须是列表，可写 {'、'.join(C.TARGETS)}")
        wanted = {C.TARGETS[v] for v in now}
        record = Numbers().put(record, 3, [n for n in range(3) if n not in wanted], label, ctx)
        return Numbers().put(record, 503, sorted(wanted), label, ctx)

    def strip(self, record):
        return b''.join(row[3] for row in fields(record) if row[0] not in (3, 503))

    def empty(self, value):
        return False


def graph_mount(kind):
    return lambda row, label, ctx, rows: msg(1, integer(1, 1) + integer(2, ctx.number(('graph',), row['graph'], label, category=kind)) + integer(501, kind))


EFFECT = View(usual={'scale': 1, 'at': C.ROOT_POINT, 'turns_with': True}, id=Twin('1', Whole(1), ('10.2', Whole(), same)), at=at('2', Text(40)), turns_with=at('4', Flag()),
              offset_m=at('5', Vector()), rotation_deg=at('6', Vector()), scale=at('7', Real(0, 50)))


def effect_row(row, label, ctx, rows):
    C.keys(row, C.EFFECT, ('id',), label)
    number = max([get(r, 502, 0, 0) for r in rows], default=0) + 1
    return C.shown_effect(row, number, label, name=f'特效({number})', looping=True)


class Words:
    """A list of plain words."""

    def __init__(self, number, inner=None):
        self.number, self.inner = number, inner

    def read(self, record, ctx):
        return [(get(v, self.inner, default=b'') if self.inner else v).decode('utf-8') for v in vals(fields(record), self.number)]

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, list) or any(not isinstance(v, str) or not v for v in now):
            raise Problem(f'{label} 须是文字的列表')
        rows = fields(record)
        place = next((k for k, row in enumerate(rows) if row[0] >= self.number), len(rows))
        return b''.join(row[3] for row in rows[:place]) + b''.join(msg(self.number, text(self.inner, v)) if self.inner else text(self.number, v) for v in now) + b''.join(row[3] for row in rows[place:] if row[0] != self.number)

    def strip(self, record):
        return b''.join(row[3] for row in fields(record) if row[0] != self.number)

    def empty(self, value):
        return not value


def through(name):
    """New entries come from the writer that makes the whole component."""
    def make(row, label, ctx, rows):
        made = C.COMPONENTS[name][1]([row], label)
        made = made[0] if isinstance(made, tuple) else made
        number = 501 if name in ('nameplates', 'bubbles') else 1
        body = next(iter(vals(fields(made), number)))
        ident = 501 if name in ('nameplates', 'bubbles') else 1
        return edit_number(body, ident, max([get(r, ident, 0, 0) for r in rows], default=0) + 1)
    return make


def edit_number(record, number, value):
    return b''.join(integer(number, value) if row[0] == number and row[1] == 0 else row[3] for row in fields(record))


TRIGGERS = View(rows=Rows('1', View(number=at('1', Whole(1)), active=at('2', Flag()), targets=Targets(), area=areas('4')), make=through('triggers')))
HURTBOX = View(area=areas('1.3'), active=at('1.2', Flag()))
COLLISION = View(rows=Rows('1', View(active=at('2', Flag()), climbable=at('3', Flag()), area=areas('4')), make=through('collision')))
FOLLOW = View(usual={'point': C.ROOT_POINT}, target=at('1', Named('entity', 'template')), point=at('2', Text(40)), offset_m=at('3', Vector()), rotation_deg=at('4', Vector()),
              space=at('5', Choice({'target': 1200, 'world': 1201})), position_only=Twin('6', Choice({False: 1100, True: 1101}), ('502', Text(), lambda v: '跟随位置' if v else '完全跟随')),
              delay_seconds=at('7.12.1', Real(0, 600)), speed=at('7.13.1', Real(0, 1000)), acceleration=at('7.13.2', Real(-1000, 1000)), acceleration_seconds=at('7.13.3', Real(0, 600)),
              turn_speed=at('7.13.5', Real()), arrive_m=at('7.13.501', Real(0, 500)))
_push = dict(velocity=at('1', Vector()), acceleration=at('2', Real(-1000, 1000)), acceleration_seconds=at('3', Real(0, 600)))
PROJECTILE = Kinds('1.1', {'straight': (1, Merged(Part('1.11', View(**_push)))), 'arc': (2, Merged(Part('1.12', View(velocity=at('1', Vector()), gravity=at('2', Real(0, 1000)))))),
                           'homing': (3, Merged(Part('1.13', View(**_push, turn_deg_per_second=at('5', Real(0)), target_point=at('8', Text(40)), snap_range_m=at('9', Real(0)),
                                                           snap_seconds=at('10', Real(0))))))})
HIT = View(area=areas('1'), once=at('3', Choice({True: 2101, False: 2102})), delay_seconds=at('4', Real(0, 600)), abilities=Words(5),
           graph=at('6', Mounted()), layers=at('13', Numbers(C.LAYERS)), units=at('9', Numbers(C.UNITS)), hostile_only=at('8', Choice({True: 2002, False: 2005})),
           keeps_seconds=at('11', Real(0)), continuous=Part('7', View(speed_above=at('3', Real(0)), radius_m=at('5', Real(0, 500)))))


SPEEDS = lambda place, twin: Twin(place, Real(-1000, 1000), (twin, Real(-1000, 1000), abs))
DISTURB = View(area=areas('1.2'), active=at('1.1', Flag()), graph=at('1.5', Mounted()),
               launcher=Part('1.13', View(radial=at('1', Choice({True: 1810, False: 1811})), speed=SPEEDS('2', '501'), direction=at('4', Vector()), fade_seconds=at('5', Real(0, 60)),
                                          hold_seconds=at('6', Real(0, 60)))),
               force_field=Part('1.12', View(radial=at('2', Choice({True: 1810, False: 1811})), direction=at('3', Vector()), outer_radius_m=at('5', Real(0, 500)),
                                             inner_radius_m=at('6', Real(0, 500)), outer_speed=SPEEDS('7', '505'), speed=SPEEDS('8', '506'))))


def option_row(row, label, ctx, rows):
    C.keys(row, ('number', 'text', 'icon', 'active', 'order', 'graph'), ('text',), label)
    number = max([get(r, 1, 0, 0) for r in rows], default=0) + 1
    shown = C.words(row['text'], label + '.text')
    guard = Mounted().put(msg(6), 6, row['graph'], label, ctx) if row.get('graph') else msg(6)
    return (integer(1, number) + text(2, shown) + C.on(3, row.get('active', True)) + integer(4, C.whole(row.get('icon', 1), label + '.icon', 1))
            + integer(5, C.whole(row.get('order', 1), label + '.order', 1)) + guard + text(503, f'{shown}  序号: {number}') + integer(504, 13))


class OptionText(Setting):
    """What an option says; the editor's label of the row repeats it."""

    def write(self, record, was, now, label, ctx):
        record = super().write(record, was, now, label, ctx)
        shown = get(record, 503, default=b'').decode('utf-8')
        return Text().put(record, 503, now + shown[len(was or ''):], label, ctx) if shown.startswith(was or '') and shown else record


OPTIONS = View(area=areas('1'), items=Rows('2', View(usual={'icon': 1, 'order': 1}, number=at('1', Whole(1)), text=OptionText('2', Text(40)), active=at('3', Flag()), icon=at('4', Whole(1)),
                                                     order=at('5', Whole()), graph=at('6', Mounted())), make=option_row))
HIT_EFFECTS = View(hit=Part('9', EFFECT, shown=lambda raw: get(raw, 1, 0)), defeated=Part('10', EFFECT, shown=lambda raw: get(raw, 1, 0)), at=at('11', Text(40)))
LIFETIME = View(distance_m=at('1', Real(0, 1e6)), abilities=Words(2), seconds=at('5', Real(0, 1e6)), height_m=at('6', Real(0, 1e6)))
POINTS = View(rows=Rows('501', View(name=at('1', Text(40)), offset_m=at('2', Vector()), rotation_deg=at('3', Vector()), title=at('502', Text(40)))))
TRIGGER_SOURCE = View(area=Rows('1', Area()))
SOUNDS = View(usual={}, rows=Rows('1', View(
    usual={'volume': 100, 'speed': 1, 'at': C.ROOT_POINT, 'falloff': 'even'}, number=at('1', Whole(1)), id=at('2', Whole(1)), volume=at('3', Whole(1, 100)), speed=at('4', Real(0, 10)),
    active=at('5', Flag()), every_seconds=at('6', Real(0, 3600)), loop=at('7', Flag()), in_space=at('8', Flag()), radius_m=at('9', Real(0, 500)), at=at('10', Text(40)),
    falloff=at('11', Choice(C.FALLOFF)), offset_m=at('12', Vector())), make=through('sounds')))
SCAN = View(tags=One(Rows('2', View(tag=at('2', Ref('scan_tag')))), 'tag'))
CURSOR = View(area=areas('1.3'), active=at('1.2', Flag()))
CAMERA = View(name=Twin('4.1', Text(40), ('4.2', Text(), same)), at=at('4.3', Text(40)), camera=at('4.502', Named('camera')))
MARKER = View(name=at('501.504', Text(30)), description=Twin('501.516.501', Text(60), ('501.516.502.502', Text(), same)), icon=at('501.509.501', Whole(1)))
STATUSES = View(rows=Rows('1', View(usual={'layers': 1}, status=at('1', Ref('status')), layers=at('2', Whole(1))),
                          make=lambda row, label, ctx, rows: msg(1, integer(1, 1) + integer(2, ctx.number(('status',), row.get('status'), label))) + integer(2, row.get('layers', 1))))
LOOT = View(usual={'drops_for': 'everyone'}, drop=at('3', Ref('template')), items=holdings('4.1'), drops_for=at('5', DROPS_FOR))
LINES = Rows('509', View(text=at('503.501', Text(200)), font_size=at('502', Whole(1, 200)), seconds=at('504', Real(0, 600))))
BUBBLES = View(rows=Rows('501', View(usual={'point': C.ROOT_POINT}, number=at('501', Whole(1)), active=at('502', Flag()), point=at('503', Text(40)), radius_m=at('505', Real(0, 1e6)),
                                     offset=at('506', Vector(501, 2)), loop=at('507', Flag()), end_event=at('508', Flag()), lines=LINES, font_size=at('511', Whole(1, 200))),
                         make=through('bubbles')))


# ---- nameplates: every line stores the blocks of all kinds and says which one it is ----

BOUND = lambda place: at(place + '.502', Text(200))
PLATE = Kinds('501', {
    'text': (0, View(text=at('502.504.501', Text(200)), font_size=at('502.502', Whole(1, 200)), size=at('502.503', Vector(501, 2)), offset=at('502.505', Vector(501, 2)),
                     color=at('502.506', Colour()))),
    'icon': (1, View(icon=at('503.502', Whole(1)), size=at('503.504', Vector(501, 2)), offset=at('503.505', Vector(501, 2)))),
    'bar': (2, View(current=BOUND('504.504'), min=BOUND('504.505'), max=BOUND('504.506'), size=at('504.509', Vector(501, 2)), offset=at('504.510', Vector(501, 2)))),
    'health': (4, View(size=at('506.503', Vector(501, 2)), offset=at('506.502', Vector(501, 2)), numbers=at('506.504', Choice({False: 1, True: 2})),
                       color=at('506.506', Choice(C.HEALTH_COLOURS))))}, common=View(place=at('602', Whole())))
NAMEPLATES = View(rows=Rows('501', View(usual={'point': C.ROOT_POINT}, number=at('501', Whole(1)), active=at('502', Flag()), point=at('503', Text(40)), radius_m=at('505', Real(0, 1e6)),
                                        offset_m=at('506', Vector(501)), items=Rows('512', PLATE)), make=through('nameplates')))


# ---- abilities ----

CAMPS = Choice({'nobody': 2000, 'friendly': 2001, 'hostile': 2002, 'self': 2003, 'own_side': 2004, 'all': 2005, 'all_but_self': 2006, 'friendly_and_own_side': 2007})
ELEMENTS = Choice({'none': 1300, 'fire': 1301, 'water': 1302, 'wind': 1303, 'thunder': 1304, 'grass': 1305, 'ice': 1306, 'rock': 1307})
DAMAGE = View(usual={'element': 'none', 'strike': 'default', 'attack': 'default'},
              coefficient=at('2', Real()), damage=at('3', Real()), element=at('4', ELEMENTS), element_strength=at('5', Real()),
              strike=at('6', Choice({'none': 2200, 'default': 2201, 'slash': 2202, 'blunt': 2203, 'projectile': 2204, 'pierce': 2205})),
              attack=at('7', Choice({'none': 2300, 'melee': 2301, 'ranged': 2302, 'default': 2303})), interrupt=at('8', Real()), absolute=at('10', Flag()), tags=Words(11, 1),
              by_distance=Rows('25.1', View(share=at('1', Real()), distance_m=at('2', Real()))), shield_damage=at('26', Real()), shield_pierce=at('27', Real()))
IMPACT = View(usual={'effect_scale': 1, 'pushes': 'attacker_to_hit'}, effect=Twin('1', Whole(), ('8.2', Whole(), same)), effect_scale=at('5', Real()),
              pushes=at('3', Choice({'attacker_to_hit': 2501, 'box': 2502, 'owner_to_hit': 2503, 'around': 2504, 'back': 2505, 'attacker_facing': 2506, 'hit_to_attacker': 2507})),
              no_numbers=at('4', Flag()), look=at('10', Whole()), level=at('11', Whole()), push=at('12', Real()), lift=at('13', Real()))
ABILITY = Kinds('2', {
    'area_attack': (1, View(usual={'hits': 'hostile', 'layers': 'hurtbox', 'once': False}, damage=Part('11.10', DAMAGE), impact=Part('11.11', IMPACT), at=at('11.6', Text(40)), offset_m=at('11.7', Vector()),
                            rotation_deg=at('11.8', Vector()), shape=at('11.4.1', Choice({'box': 400, 'sphere': 401, 'cylinder': 402})), size_m=at('11.4.11.1', Vector()),
                            radius_m=at('11.4.12.1', Real(0)), cylinder_radius_m=at('11.4.13.1', Real(0)), cylinder_height_m=at('11.4.13.2', Real(0)), hits=at('11.1', CAMPS), units=at('11.2', Numbers(C.UNITS)),
                            once=at('11.3', Choice({True: 2101, False: 2102})), layers=at('11.5', Choice({'hurtbox': 2601, 'scene': 2602, 'all': 2604})), scene_effect=Twin('11.9', Whole(), ('11.22.2', Whole(), same)),
                            scene_effect_scale=at('11.13', Real()))),
    'attack': (2, View(damage=Part('12.4', DAMAGE), impact=Part('12.5', IMPACT), at=at('12.1', Text(40)))),
    'play_effect': (21, View(effect=at('17.1', Whole()), scale=at('17.3', Real()))),
    'destroy': (23, View(delay_seconds=at('13.1', Real(0)))),
    'heal': (24, View(heal=at('18.1', Real(0))))}, common=View(name=at('4', Text(40))))
ABILITIES = View(rows=Rows('1.1', ABILITY))


# ---- movers ----

class Movers:
    """基础运动器. The editor keeps each mover in 3; the ones the game runs are repeated in 1."""
    PATH, SPIN = '513.502', '512'
    LOOPS = Choice({'once': 1000, 'bounce': 1001, 'restart': 1002})
    point = View(position_m=at('2', Vector()), rotation_deg=at('3', Vector()), seconds=at('4', Real(0, 600)), curved=at('5', Choice({False: 900, True: 901})),
                 tells_graph=at('6', Flag()))
    straight = View(seconds=at('1', Real(0)), velocity=at('2', Vector()))
    spin = View(seconds=at('1', Real(0)), deg_per_second=at('2', Real()), axis=at('3', Vector()))
    kinds = {0: ('straight', '11', straight), 1: ('spin', '12', spin), 2: ('path', '502', View(loop=at('2', LOOPS), points=Rows('501', point)))}

    def kind(self, mover):
        return self.kinds.get(get(get(mover, 511, default=b''), 1, 0, 0))

    def read(self, record, ctx):
        found = []
        for mover in vals(fields(record), 3):
            row, kind = {'name': get(mover, 1, default=b'').decode('utf-8'), 'active': bool(get(mover, 2, 0, 0))}, self.kind(mover)
            if kind:
                body = get(mover, 511, default=b'')
                row = {**row, 'kind': kind[0], **kind[2].read(get(body, int(kind[1]), default=b''), ctx)}
            else:
                row['kind'] = get(get(mover, 511, default=b''), 1, 0, 0)
            found.append(row)
        return found

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, list) or [r.get('name') for r in now if isinstance(r, dict)] != [r['name'] for r in was]:
            raise Problem(f'{label}：运动器的个数、顺序和名字请在编辑器里改')
        given = {b['name']: (b, n) for b, n in zip(was, now) if b != n}
        out = b''
        for number, _, mover, raw in fields(record):
            name = get(mover, 1, default=b'').decode('utf-8') if number in (1, 3) else None
            if name in given:
                before, after = given[name]
                where, kind = f'{label}「{name}」', self.kind(mover) if number == 3 else next(
                    (k for k in self.kinds.values() if k[0] == before['kind']), None)
                if not kind or set(after) - {'name', 'active', 'kind', *kind[2].parts} or after.get('kind') != before['kind']:
                    raise Problem(f"{where} 可改 active{'、' + '、'.join(kind[2].parts) if kind else ''}")
                plain = lambda row: {k: v for k, v in row.items() if k in kind[2].parts}
                mover = Flag().put(mover, 2, after.get('active', False), where, ctx)
                place = ('511.' if number == 3 else '') + kind[1]
                if walk(mover, place) is not None:
                    mover = edit(mover, place, lambda body: kind[2].write(body, plain(before), plain(after), where, ctx))
                    if kind[0] == 'straight':     # how far it gets, shown in the editor
                        far = [round(v * after.get('seconds', 0), 4) for v in after.get('velocity', [0, 0, 0])]
                        mover = edit(mover, place, lambda body: Vector().put(body, 501, far, where, ctx) if get(body, 501) is not None else body)
                raw = msg(number, mover)
            out += raw
        return out

    def strip(self, record):
        return b''.join(row[3] for row in fields(record) if row[0] not in (1, 3)) + b''.join(
            msg(3, integer(1, get(get(m, 511, default=b''), 1, 0, 0))) for m in vals(fields(record), 3) if not self.kind(m))

    def empty(self, value):
        return not value


# ---- what stands on every unit ----

class Growth(Value):
    """How health and attack grow with the level: a word, or the name of a curve of the level."""
    words = {'none': 10200001, 'default': 10200002, 'custom': 10400002}

    def load(self, raw, ctx):
        number = get(raw, 2, 0)
        return ctx.name(('curve',), number) if get(raw, 1, 0) else next((word for word, n in self.words.items() if n == number), number)

    def store(self, value, label, ctx):
        if value in self.words:
            return integer(2, self.words[value])
        return integer(1, 1) + integer(2, ctx.number(('curve',), value, label))


RESISTANCE = {'fire': 8, 'grass': 9, 'water': 10, 'thunder': 11, 'wind': 12, 'ice': 13, 'rock': 14, 'physical': 15}
FIGHT = View(health=at('1', Real(0)), attack=at('2', Real(0)), defence=at('3', Real(0)), cannot_be_hit=at('4', Flag()), level=at('5', Whole(1)),
             growth=at('6', Growth()),
             resistance=Part('', View(usual=dict.fromkeys(RESISTANCE, .1), **{word: at(str(n), Real(-10, 10)) for word, n in RESISTANCE.items()}), shown=lambda held: any(get(held, n, 5) is not None for n in RESISTANCE.values())))
MOUNT = lambda kind: One(Rows('1', View(graph=at('1.2', Named('graph'))), make=graph_mount(kind)), 'graph')
SKILLS = View(rows=Rows('1.1', View(number=at('1', Whole(1)), skill=at('2', Ref('creature_skill')), first_least=at('3.1', Real(0)), first_most=at('3.2', Real(0)), cooldown_least=at('3.3', Real(0)),
                                    cooldown_most=at('3.4', Real(0)), title=at('12', Text(40)))), shared_cooldown_seconds=at('1.2.1', Real(0)))
MIND = View(rows=Rows('1.1', View(name=at('3', Text(40)), notice_m=at('4.2', Real(0)), notice_height_m=at('4.4', Real(0)), call_m=at('4.5', Real(0)), leave_m=at('5.1', Real(0)),
                                  leaves_without_way=at('5.2', Flag()),
                                  leave_seconds=at('5.3', Real(0)), territory_m=at('6.2', Real(0)), territory_height_m=at('6.3', Real(0)), outside_seconds=at('6.6', Real(0)))))
# The same for the simpler 造物, whose ways are ready made.
PATROLS = View(rows=Rows('1.2', View(number=at('1', Whole(1)), name=at('2', Text(40)), trip=at('3.2', Choice(creatures.TRIPS)), path=at('4.1', Named('path')),
                                     points=Rows('4.2', View(number=at('1', Whole(1)), pace=at('2', Choice(creatures.PACES)), arrive_m=at('4', Real(0, 100)))))))
WAYS = {   # block: its settings
    'behaviour': (30, View(mode=at('1.1', Whole(1)), idle=at('1.2', Whole()))),
    'roaming': (31, View(radius_m=at('1.1', Real(0)), wait_least=at('1.2', Real(0)), wait_most=at('1.3', Real(0)), step_least_m=at('1.4', Real(0)), step_most_m=at('1.5', Real(0)))),
    'leaving': (32, View(leave_m=at('1.1', Real(0)), leaves_without_way=at('1.2', Flag()), leave_seconds=at('1.3', Real(0)))),
    'noticing': (33, View(notice_m=at('1.2', Real(0)), notice_height_m=at('1.4', Real(0)), call_m=at('1.5', Real(0)))),
    'territory': (34, View(territory_m=at('1.2', Real(0)), territory_height_m=at('1.3', Real(0)), outside_seconds=at('1.6', Real(0)))),
    'attacks': (47, View(rows=Rows('1.2', View(skill=at('1', Whole(1)), cooldown_least=at('2', Real(0)), cooldown_most=at('6', Real(0)), first_least=at('3', Real(0)), first_most=at('7', Real(0)))))),
}
SIDE = View(faction=at('1', Named('faction')))

# name: (carrier in a template, kind, view, the list to show in place of an object that holds only that list)
PARTS = {
    **{name: (6, kind, view, 'rows' if name == 'attacks' else None) for name, (kind, view) in WAYS.items()},
    'created_at_start': (7, 4, View(usual={'on': True}, on=at('1', Flag())), 'on'), 'solid': (7, 5, View(on=at('1', Flag()), climbable=at('2', Flag())), None),
    'sleeps_far_away': (7, 12, View(on=Twin('1', Flag(), ('501', Flag(), lambda on: not on))), 'on'),
    'faction': (7, 6, SIDE, 'faction'), 'combat': (7, 7, FIGHT, None), 'graphs': (7, 3, View(rows=MOUNT(20000)), 'rows'),
    'variables': (8, 1, View(rows=Rows('1', Variable(), make=Variable.make)), 'rows'), 'movers': (8, 4, View(rows=Movers()), 'rows'), 'triggers': (8, 5, TRIGGERS, 'rows'),
    'effects': (8, 6, View(rows=Rows('1', EFFECT, make=effect_row)), 'rows'), 'collision': (8, 8, COLLISION, 'rows'), 'follow': (8, 9, FOLLOW, None), 'projectile': (8, 11, PROJECTILE, None),
    'hit_detection': (8, 12, HIT, None), 'camera': (8, 13, CAMERA, None), 'statuses': (8, 14, STATUSES, 'rows'), 'disturbance': (8, 15, DISTURB, None),
    'timers': (8, 16, View(rows=Words(1)), 'rows'), 'options': (8, 17, OPTIONS, None), 'hit_effects': (8, 18, HIT_EFFECTS, None), 'hurtbox': (8, 19, HURTBOX, None),
    'lifetime': (8, 20, LIFETIME, None), 'points': (8, 21, POINTS, 'rows'), 'trigger_source': (8, 23, TRIGGER_SOURCE, 'area'), 'nameplates': (8, 27, NAMEPLATES, 'rows'),
    'bubbles': (8, 28, BUBBLES, 'rows'), 'sounds': (8, 29, SOUNDS, 'rows'), 'marker': (8, 32, MARKER, None), 'backpack': (8, 33, View(backpack=at('1', Ref('backpack')), items=holdings('3.1')), None),
    'equipment_slots': (8, 34, View(slots=at('1', Ref('equipment_slots'))), 'slots'), 'shop': (8, 35, View(shop=at('1.2', Ref('shop')), title=Twin('1.3', Text(40), ('1.501', Text(), same))), None),
    'pickup': (8, 36, View(items=holdings('7.1'), area=areas('8')), None), 'loot': (8, 37, LOOT, None), 'scan_tags': (8, 39, SCAN, 'tags'), 'cursor_box': (8, 45, CURSOR, None),
    'path_blocks': (8, 41, View(rows=Rows('1', View(active=at('2', Flag()), area=Rows('502', Inside('501', Area()), make=lambda row, label, ctx, rows: msg(501, C.area(row, len(rows) + 1, label)))))), 'rows'),
    'abilities': (6, 14, ABILITIES, 'rows'), 'decision_graph': (6, 80, View(graph=at('1', Mounted(20007))), 'graph'), 'skills': (6, 81, SKILLS, None), 'senses': (6, 82, MIND, 'rows'),
    'patrols': (6, 65, PATROLS, 'rows'), 'model_scale': (6, 38, View(usual={'size': 1}, size=at('1', Real(0, 50))), 'size'),
    'revive': (6, 5, View(usual={'allowed': True, 'limited': True, 'point': 'nearest'}, allowed=at('4', Flag()), limited=at('5', Flag()),
                          point=at('1', Choice({'nearest': 1601, 'newest': 1602, 'highest_priority': 1603, 'random': 1604})), fall_loss_percent=at('2', Real(0, 100)), health_percent=at('3', Real(0, 100)), lives=at('6', Whole(0)), delay_seconds=at('7', Whole(0)), automatic=at('8', Flag()),
                          show_screen=at('9', Flag()), respawns=at('10', Numbers())), None),
    'player': (6, 3, View(players=at('4', Numbers()), first_class=at('5', Named('class')), level=at('6', Whole(1))), None),
}


class Block:
    """One typed part of a record, shown under its name."""

    def __init__(self, section, carrier, kind, view, single):
        lower = carrier - (section == 5)      # the parts of a placed object lie one field lower
        self.record = f'{lower}[{kind}]'
        self.place = f'{self.record}.{INNER[kind] if carrier == 6 else tag(kind)}'
        self.view, self.single = view, single

    def _in(self, value):
        return {} if value is None else {self.single: value} if self.single else value

    def read(self, record, ctx):
        inner = walk(record, self.place)
        if inner is None:
            return None
        found = self.view.read(inner, ctx)
        if self.single:
            return found.get(self.single)
        return found or None

    def write(self, record, was, now, label, ctx):
        if walk(record, self.record) is None:
            raise Problem(f'{label}：它还没有这项功能，新功能写在 behaviors 里')
        return edit(record, self.place, lambda inner: self.view.write(inner, self._in(was), self._in(now), label, ctx))

    def strip(self, record):
        return edit(record, self.place, self.view.strip) if walk(record, self.place) is not None else record

    def empty(self, value):
        return value in (None, [], {})


# The content of a property block, by its kind; components follow `tag`.
INNER = {3: 12, 5: 14, 30: 40, 31: 41, 32: 42, 33: 43, 34: 44, 47: 57, 14: 23, 38: 48, 65: 70, 80: 79, 81: 80, 82: 81}


class Unit(View):
    """The settings of a template (section 4) or of a placed object (section 5)."""

    def __init__(self, section):
        super().__init__(**{name: Block(section, *row) for name, row in PARTS.items()})
        self.names = {(row[0] - (section == 5), row[1]): name for name, row in PARTS.items()}

    def read(self, record, ctx):
        # Thousands of objects stand in a level, so their blocks are gone through once.
        found = {}
        for number, wire, value, raw in fields(record):
            name = self.names.get((number, get(value, 1, 0))) if wire == 2 and 5 <= number <= 8 else None
            if name:
                seen = self.parts[name].read(raw, ctx)
                if not self.parts[name].empty(seen):
                    found[name] = seen
        return found

    def has(self, name, record):
        return walk(record, self.parts[name].record) is not None

    def write(self, record, was, now, label, ctx):
        record = super().write(record, was, now, label, ctx)
        if was.get('lifetime') != now.get('lifetime') and walk(record, '6[23].32') is not None:
            # A projectile of the library repeats how long it lives among its own settings.
            given = LIFETIME.read(walk(record, '8[20].30') or b'', ctx)
            for number, name in ((3, 'seconds'), (4, 'distance_m'), (5, 'height_m')):
                record = Setting(f'6[23].32.2.{number}', Real()).write(record, None, given.get(name, 0), label, ctx)
            record = edit(record, '6[23].32.3', lambda held: Words(1).write(held, None, given.get('abilities', []), label, ctx))
        return record


UNIT, PLACED = Unit(4), Unit(5)

__all__ = ['PARTS', 'PLACED', 'UNIT']

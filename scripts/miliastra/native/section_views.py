"""What the settings of the whole level and the controls on the screen are called."""
from __future__ import annotations

from level_authoring import integer, msg, text
from level_inventory import fields, vals
from miliastra.native import hud
from miliastra.native.components import Problem, space, words
from miliastra.native.core import get
from miliastra.native.record_views import at
from miliastra.native.scene import encode_vector
from miliastra.native.views import Choice, Colour, Flag, Named, Numbers, Real, Rows, Setting, Text, Twin, Vector, View, Whole, edit, same, walk

# ---- 关卡设置 ----


class Foes:
    """The factions a faction is hostile to; the friendly ones are kept beside them."""

    def read(self, record, ctx):
        return [ctx.name(('faction',), n) for n in Numbers().get(record, 13, ctx)]

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, list):
            raise Problem(f'{label} 须是阵营的列表')
        foes = {ctx.number(('faction',), v, label) for v in now}
        before = set(Numbers().get(record, 13, ctx))
        friends = [n for n in Numbers().get(record, 12, ctx) if n not in foes] + sorted(before - foes)
        return Numbers().put(Numbers().put(record, 12, sorted(set(friends)), label, ctx), 13, sorted(foes), label, ctx)

    def strip(self, record):
        return b''.join(row[3] for row in fields(record) if row[0] not in (12, 13))

    def empty(self, value):
        return False


class Ranking:
    """8.3 says that there is one, 8.4 whether the high number comes first."""

    def read(self, record, ctx):
        held = walk(record, '8') or b''
        return 'none' if not get(held, 3, 0, 0) else 'high_first' if get(held, 4, 0, 0) else 'low_first'

    def write(self, record, was, now, label, ctx):
        if now not in ('none', 'high_first', 'low_first'):
            raise Problem(f'{label} 写 high_first、low_first 或 none')
        change = lambda held: Whole().put(Whole().put(held, 3, int(now != 'none'), label, ctx), 4, int(now == 'high_first') if now != 'none' else get(held, 4, 0, 0), label, ctx)
        return edit(record, '8', change)

    def strip(self, record):
        return edit(record, '8', lambda held: b''.join(row[3] for row in fields(held) if row[0] not in (3, 4))) if walk(record, '8') is not None else record

    def empty(self, value):
        return False


def new_point(row, label, ctx, rows):
    number = max([get(r, 1, 0, 0) for r in rows], default=0x40000000) + 1
    turn = encode_vector(space(row.get('rotation_deg', [0, 0, 0]), label + '.rotation_deg'))
    ctx.add('point', number, row['name'])
    return (integer(1, number) + msg(2, encode_vector(space(row.get('position_m'), label + '.position_m'))) + msg(3, turn) + text(501, words(row.get('name'), label + '.name'))
            + integer(502, 1))


def new_respawn(row, label, ctx, rows):
    return integer(1, max([get(r, 1, 0, 0) for r in rows], default=0) + 1) + integer(2, ctx.number(('point',), row.get('point'), label)) + text(501, words(row.get('name'), label + '.name'))


SETTINGS = View(
    title=at('7.2', Text()), shared_spawns=at('3.1', Flag()), introduction=at('7.3', Text(20000)), start_hour=at('1.17', Whole(0, 23)), minutes_per_second=at('1.18', Real(0, 60)),
    aggro=at('1.13', Choice({'default': 0, 'custom': 1})), settle_by=at('8.2', Choice({'player': 0, 'team': 1})), ranking=Ranking(),
    factions=Rows('2.1', View(name=at('1', Text(40)), id=at('2', Whole(1)), players=at('4', Numbers()), starts_with=at('11', Numbers({'player': 0, 'object': 1, 'creature': 2})), hostile_to=Foes())),
    points=Rows('5.1', View(name=at('501', Text(40)), position_m=at('2', Vector()), rotation_deg=at('3', Vector())), make=new_point),
    spawns=Rows('3.2', View(name=at('501', Text(40)), point=at('2', Named('point')), templates=at('502', Numbers()))),
    respawns=Rows('4.1', View(name=at('501', Text(40)), point=at('2', Named('point')), priority=at('3', Whole(0))), make=new_respawn),
    groups=Rows('6.1', View(required=at('2', Flag()), least_players=at('3', Whole(1, 16)), most_players=at('502', Whole(1, 16)), players=at('4', Numbers()), may_vary=at('501', Flag()))))


# ---- 界面控件 ----

FRAME = View(usual={'anchor': [.5, .5], 'anchor_to': [.5, .5], 'pivot': [.5, .5], 'scale': [1, 1, 1]}, anchor=at('502', Vector(501, 2)), anchor_to=at('503', Vector(501, 2)),
             position_px=at('504', Vector(501, 2)), size_px=at('505', Vector(501, 2)), pivot=at('506', Vector(501, 2)), scale=at('501', Vector()), rotation_deg=at('508.3', Real()))


class Frames:
    """Where a control stands. The editor keeps it once for every kind of device; devices that differ from the first are named."""
    place, devices = '505[502=12].503.13.12', ('pc', 'touch', 'gamepad', 'other')

    def _all(self, record):
        return vals(fields(walk(record, self.place) or b''), 501)

    def read(self, record, ctx):
        found = [FRAME.read(get(row, 502, default=b''), ctx) for row in self._all(record)]
        if not found:
            return None
        return {**found[0], **{self.devices[k]: row for k, row in enumerate(found) if k and row != found[0]}}

    def write(self, record, was, now, label, ctx):
        rows = self._all(record)
        if not isinstance(now, dict) or not rows:
            raise Problem(f'{label} 须是对象')
        own = lambda side, k: {n: v for n, v in side.items() if n not in self.devices} if not k or self.devices[k] not in side else side[self.devices[k]]
        after = [msg(501, edit(row, '502', lambda frame: FRAME.write(frame, own(was, k), own(now, k), label, ctx))) for k, row in enumerate(rows)]

        def change(held):
            k, out = iter(after), b''
            for row in fields(held):
                out += next(k) if row[0] == 501 else row[3]
            return out
        return edit(record, self.place, change)

    def strip(self, record):
        return edit(record, self.place, lambda held: b''.join(row[3] for row in fields(held) if row[0] != 501)) if walk(record, self.place) is not None else record

    def empty(self, value):
        return not value


BOUND = lambda place: at(place + '.502', Text(200))
BAR = View(usual={'shows': 'percent', 'shape': 'horizontal'}, shape=at('501', Choice(hud.BAR_SHAPES)), shows=at('502', Choice(hud.BAR_SHOWS)), preset_color=at('503', Whole()),
           current=BOUND('504'), minimum=BOUND('505'), maximum=BOUND('506'), back_color=at('511', Colour()), color=at('512', Colour()), font_size=Twin('514', Whole(1, 999), ('516', Whole(), same)),
           text_color=at('517', Colour()))
FACE = '505[502=50].503.43.502'
CONTENTS = {   # kind of the part that holds the content: word, its tag, the settings
    25: ('text', 19, View(text=at('505.501', Text(20000)), font_size=at('502', Whole(1, 999)), align=at('503', Choice({'left': 0, 'center': 1, 'right': 2})),
                          align_vertical=at('504', Choice({'top': 0, 'middle': 1, 'bottom': 2})), dark_back=at('501', Flag()), color=at('510', Colour()),
                          back_color=at('511', Colour()), outline_color=at('515', Colour()))),
    38: ('image', 31, View(image=at('2', Whole(1)), image_from=BOUND('3'), color=at('4', Colour()), stretch=at('5', Flag()), mask_ratio_from=at('7', Text()))),
    22: ('button', 16, View(key_index=at('501', Whole(1)), icon=at('504', Whole(1)), gamepad_key=at('502', Whole()), cooldown_seconds=at('506', Real(0, 3600)), count_from=BOUND('509'))),
    52: ('custom_button', 44, View(cooldown_seconds=at('505', Real(0, 3600)), key=at('501', Whole()), gamepad_key=at('502', Whole()), sound=at('503', Whole()))),
    26: ('progress', 20, BAR), 27: ('timer', 21, View(timer=at('503', Text()), warn_seconds=at('502', Real(0)))),
    28: ('scoreboard', 22, View(style=at('502', Whole()), columns=Rows('510', View(number=at('501', Whole()), variable=at('502.502', Text()))),
                                teams=Rows('511', View(number=at('501', Whole()), variable=at('502.502', Text()))))),
    24: ('popup', 18, View(title=at('501.501', Text(20000)), title_from=at('501.502.502', Text(20000)), text=at('502.501', Text(20000)), text_from=at('502.502.502', Text(20000)))),
    35: ('item_button', 28, View(cooldown_from=BOUND('507'), item_from=BOUND('511'), amount_from=BOUND('514'), money_from=BOUND('516'))),
    56: ('round_mask', 47, View()), 39: ('effect', 32, View(effect=at('502', Whole(1)))),
    84: ('client_text', 75, View(text=at('510.501', Text(20000)), font_size=at('512', Whole(10, 512)), color=at('504', Colour()))),
    96: ('client_image', 84, View(image=at('503', Whole(1)), color=at('502', Colour()))),
    82: ('client_layer', 73, View()), 91: ('client_container', 79, View()), 85: ('client_area', 76, View()), 93: ('client_button', 81, View()),
}
BUTTON_FACE = View(text=at(FACE + '.502.505.501', Text(200)), font_size=at(FACE + '.502.502', Whole(1, 999)), image=at(FACE + '.501.502', Whole(1)), color=at(FACE + '.501.503', Colour()),
                   look=at(FACE + '.503', Choice(hud.LOOKS)))
del BUTTON_FACE.parts['image']      # shown as `icon`, the word a plain button uses
BUTTON_FACE.parts['icon'] = at(FACE + '.501.502', Whole(1))


class Control:
    """One control in a layout."""
    hidden, frames, name = Setting('505[502=23].503.14.502', Flag()), Frames(), Setting('505[502=15].12.501', Text(40))

    def kind(self, record):
        held = [get(block, 502, 0) for block in vals(fields(record), 505)]
        number = next((k for k in CONTENTS if k in held), None)
        return number, 'group' if any(get(meta, 502, 0) == 13 for meta in vals(fields(record), 502)) else CONTENTS[number][0] if number else held

    def views(self, record):
        number, _ = self.kind(record)
        if number is None:
            return []
        inner = View(**{name: Setting(f'505[502={number}].503.{CONTENTS[number][1]}.' + (f'{part.parent}.' if part.parent else '') + str(part.number), part.value) if isinstance(part, Setting)
                        else Rows(f'505[502={number}].503.{CONTENTS[number][1]}.{part.number}', part.view) for name, part in CONTENTS[number][2].parts.items()})
        inner.usual = CONTENTS[number][2].usual
        return [inner] + ([BUTTON_FACE] if number == 52 else [])

    def read(self, record, ctx):
        row = {'kind': self.kind(record)[1]}
        if self.hidden.read(record, ctx):
            row['hidden'] = True
        if frame := self.frames.read(record, ctx):
            row['place'] = frame
        for view in self.views(record):
            row.update(view.read(record, ctx))
        return row

    def write(self, record, was, now, label, ctx):
        views = self.views(record)
        known = {'kind', 'hidden', 'place', *(name for view in views for name in view.parts)}
        if not isinstance(now, dict) or set(now) - known - set(was) or now.get('kind') != was.get('kind'):
            raise Problem(f"{label} 可改 {'、'.join(sorted(known - {'kind'}))}")
        if was.get('hidden', False) != now.get('hidden', False):
            record = self.hidden.write(record, None, now.get('hidden', False), label + '.hidden', ctx)
        if was.get('place') != now.get('place'):
            record = self.frames.write(record, was.get('place'), now.get('place'), label + '.place', ctx)
        for view in views:
            own = lambda side: {k: v for k, v in side.items() if k in view.parts}
            record = view.write(record, own(was), own(now), label, ctx)
        return record

    def strip(self, record):
        record = self.frames.strip(self.hidden.strip(self.name.strip(record)))
        for view in self.views(record):
            record = view.strip(record)
        return record


CONTROL = Control()
__all__ = ['CONTROL', 'SETTINGS']

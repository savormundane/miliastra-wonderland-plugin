"""Editor components a dynamic element or object can carry, written from plain settings in metres and seconds.

Each component is one record {1: kind, 2: 1, tag: content} on the object. The tag is kind+10 up to
kind 20 and kind+11 from 21 on. Defaults are the values the editor gives a new component.
"""
import math

from level_authoring import flt, integer, msg, set_section, text, vi
from level_inventory import fields, vals
from miliastra.native.core import get, replace_message
from miliastra.native.scene import encode_vector, typed_record, vector
from miliastra.native.scene_edits import dynamic_target, patch_fields

NONE = 0xffffffffffffffff
UNITS = {'character': 1404, 'creature': 1405, 'object': 1402}
TARGETS = {'character': 0, 'object': 1, 'creature': 2}
ROOT_POINT = 'GI_RootNode'


class Problem(ValueError):
    pass


def tag(kind):
    return kind + (10 if kind <= 20 else 11)


def keys(value, allowed, required, label):
    """Say which keys are unknown or missing, in the words of the game description."""
    if not isinstance(value, dict):
        raise Problem(f"{label} 须是对象，可写 {'、'.join(allowed)}")
    unknown, missing = sorted(set(value) - set(allowed)), [key for key in required if key not in value]
    if unknown or missing:
        parts = ([f"不认识 {'、'.join(unknown)}"] if unknown else []) + ([f"缺少 {'、'.join(missing)}"] if missing else [])
        raise Problem(f"{label}：{'；'.join(parts)}（可写 {'、'.join(allowed)}）")
    return value


def listed(value, label, most=20):
    if not isinstance(value, list) or not 1 <= len(value) <= most:
        raise Problem(f'{label} 须是 1–{most} 项的列表')
    return value


def real(value, label, low=0.0, high=1e6, *, above=False):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high or (above and value <= low):
        raise Problem(f"{label} 须是{'大于' if above else '不小于'} {low:g}、不超过 {high:g} 的数")
    return float(value)


def whole(value, label, low=0, high=0x7fffffff):
    if type(value) is not int or not low <= value <= high:
        raise Problem(f'{label} 须是 {low}–{high} 的整数')
    return value


def flag(value, label):
    if type(value) is not bool:
        raise Problem(f'{label} 须是 true 或 false')
    return value


def words(value, label, most=40):
    if not isinstance(value, str) or not value or '\0' in value or len(value) > most:
        raise Problem(f'{label} 须是 1–{most} 个字')
    return value


def one_of(value, table, label):
    if value not in table:
        raise Problem(f"{label} 须是 {'、'.join(map(str, table))} 之一")
    return table[value] if isinstance(table, dict) else value


def space(value, label, *, positive=False):
    try:
        return vector(value, label, positive=positive)
    except ValueError as exc:
        raise Problem(f"{label} 须是三个{'大于 0 的' if positive else ''}数 [x, y, z]") from exc


def pair(value, label='大小'):
    if not isinstance(value, (list, tuple)) or len(value) != 2 or any(type(v) not in (int, float) for v in value):
        raise Problem(f'{label} 须是两个数')
    return b''.join(flt(n, v) for n, v in zip((501, 502), value) if v)


def on(number, value):
    return integer(number, 1) if value else b''


# ---- areas ----

def area(spec, index, label):
    """A box, a sphere or an upright capsule, as triggers, option tabs, hurt boxes and the rest hold it."""
    keys(spec, ('size_m', 'radius_m', 'height_m', 'offset_m', 'rotation_deg'), (), label)
    if ('size_m' in spec) == ('radius_m' in spec) or 'height_m' in spec and 'radius_m' not in spec:
        raise Problem(f'{label} 写 size_m（长方体）、radius_m（球体）或 radius_m 加 height_m（胶囊体）')
    centre = encode_vector(space(spec.get('offset_m', [0, 0, 0]), label + '.offset_m'))
    turn = encode_vector(space(spec.get('rotation_deg', [0, 0, 0]), label + '.rotation_deg'))
    tail = text(502, f'区域{index}') + integer(503, index)
    if 'radius_m' in spec:
        radius = real(spec['radius_m'], label + '.radius_m', 0, 500, above=True)
        if 'height_m' in spec:
            height = real(spec['height_m'], label + '.height_m', 0, 500, above=True)
            return integer(1, 2) + msg(13, msg(1, centre) + msg(2, turn) + flt(3, radius) + flt(4, height) + msg(5)) + tail
        if turn:
            raise Problem(f'{label}：球体没有 rotation_deg')
        return integer(1, 1) + msg(12, msg(1, centre) + flt(2, radius)) + tail
    size = space(spec['size_m'], label + '.size_m', positive=True)
    if max(size) > 500:
        raise Problem(f'{label}.size_m 每边不能超过 500 米')
    return msg(11, msg(1, centre) + msg(2, encode_vector(size)) + msg(3, turn)) + tail


def areas(spec, number, label):
    rows = spec if isinstance(spec, list) else [spec]
    return b''.join(msg(number, area(row, n, f'{label}[{n}]' if len(rows) > 1 else label))
                    for n, row in enumerate(listed(rows, label), 1))


# ---- components ----

def options(spec, label):
    """选项卡: a list of choices shown to a character inside the area."""
    keys(spec, ('area', 'items'), ('area', 'items'), label)
    rows, items = [], listed(spec['items'], label + '.items', 10)
    for n, item in enumerate(items, 1):
        where = f'{label}.items[{n}]'
        keys(item, ('text', 'icon', 'active', 'filter_graph'), ('text',), where)
        shown = words(item['text'], where + '.text')
        guard = whole(item['filter_graph'], where + '.filter_graph', 1) if 'filter_graph' in item else None
        rows.append(msg(2, integer(1, n) + text(2, shown) + on(3, flag(item.get('active', True), where + '.active'))
                        + integer(4, whole(item.get('icon', 1), where + '.icon', 1))
                        + integer(5, len(items) + 1 - n)  # 排序等级: a higher one stands first, so the list keeps its order
                        + msg(6, integer(1, 1) + integer(2, guard) if guard else b'')
                        + text(503, f'{shown}  序号: {n}') + integer(504, 13)))
    return areas(spec['area'], 1, label + '.area') + b''.join(rows)


def triggers(spec, label):
    """碰撞触发器, each with its own areas and the kinds of unit it reacts to."""
    result = b''
    for n, item in enumerate(listed(spec, label), 1):
        where = f'{label}[{n}]'
        keys(item, ('area', 'targets', 'active'), ('area',), where)
        wanted = sorted({one_of(t, TARGETS, where + '.targets') for t in listed(item.get('targets', ['character']), where + '.targets', 3)})
        left = bytes(k for k in range(3) if k not in wanted)
        result += msg(1, integer(1, n) + on(2, flag(item.get('active', True), where + '.active')) + (msg(3, left) if left else b'')
                      + areas(item['area'], 4, where + '.area') + text(502, f'触发器 序号:{n}') + msg(503, bytes(wanted)))
    return result


def hurtbox(spec, label):
    """受击盒: without one an object cannot be hit."""
    return msg(1, integer(1, 1) + integer(2, 1) + areas(spec, 3, label) + text(502, '受击盒1'))


def collision(spec, label):
    """额外碰撞: shapes that stop units whatever the model looks like."""
    return msg(1, integer(1, 1) + integer(2, 1) + areas(spec, 4, label) + text(502, '额外碰撞  序号 : 1'))


def direction(value, label):
    d = space(value, label)
    length = math.hypot(*d)
    if not length:
        raise Problem(f'{label} 不能是零向量')
    return encode_vector([round(v / length, 6) for v in d])


def launcher(spec, label):
    """角色扰动装置·弹射器: a character entering the area is thrown."""
    keys(spec, ('area', 'speed', 'direction', 'hold_seconds', 'fade_seconds'), ('area', 'speed'), label)
    speed = real(spec['speed'], label + '.speed', 0, 200, above=True)
    aim = spec.get('direction', [0, 1, 0])
    radial = aim in ('away', 'toward')
    signed = -speed if aim == 'toward' else speed
    way = 1810 if radial else 1811
    fade = real(spec.get('fade_seconds', 0), label + '.fade_seconds', 0, 60)
    side = NONE if aim == 'toward' else 1
    push = (integer(1, way) + flt(2, signed) + msg(4, encode_vector([0, 0, 1]) if radial else direction(aim, label + '.direction'))
            + (flt(5, fade) if fade else b'') + flt(6, real(spec.get('hold_seconds', .25), label + '.hold_seconds', 0, 60))
            + integer(7, 1) + integer(8, 1) + flt(501, speed) + integer(502, side) + integer(503, side) + integer(507, way))
    return disturbance(spec['area'], 1802, 13, push, label)


def force_field(spec, label):
    """角色扰动装置·力场器: pushes for as long as the character is inside."""
    keys(spec, ('area', 'direction', 'speed', 'inner_radius_m', 'outer_radius_m', 'outer_speed'), ('area', 'direction', 'speed'), label)
    inner = real(spec.get('inner_radius_m', 1), label + '.inner_radius_m', 0, 500, above=True)
    outer = real(spec.get('outer_radius_m', 2), label + '.outer_radius_m', inner, 500)
    near = real(spec['speed'], label + '.speed', 0, 200)
    far = real(spec.get('outer_speed', near), label + '.outer_speed', 0, 200)
    push = (msg(1) + integer(2, 1811) + msg(3, direction(spec['direction'], label + '.direction')) + flt(5, outer) + flt(6, inner)
            + flt(7, far) + flt(8, near) + b''.join(integer(n, 1) for n in (501, 502, 503, 504)) + flt(505, far) + flt(506, near)
            + integer(507, 1811))
    return disturbance(spec['area'], 1801, 12, push, label)


def disturbance(where, kind, slot, push, label):
    return (msg(1, integer(1, 1) + areas(where, 2, label + '.area') + integer(3, kind) + msg(5) + msg(slot, push)
                + integer(502, 1) + integer(503, 1) + text(504, '角色扰动装置 序号：1') + integer(505, 13)) + integer(2, 1))


def projectile(spec, label):
    """投射运动器: the thing flies from the moment it exists. z is forward, y is up."""
    keys(spec, ('kind', 'velocity', 'gravity', 'acceleration', 'acceleration_seconds', 'turn_deg_per_second', 'target_point',
                'snap_range_m', 'snap_seconds'), ('velocity',), label)
    kind = spec.get('kind', 'straight')
    speed = msg(1, encode_vector(space(spec['velocity'], label + '.velocity')))
    push = (flt(2, real(spec['acceleration'], label + '.acceleration', -1000, 1000))
            + flt(3, real(spec.get('acceleration_seconds', 1), label + '.acceleration_seconds', 0, 600))) if 'acceleration' in spec else b''
    if kind == 'straight':
        number, name, body = 1, '直线投射', speed + push
    elif kind == 'arc':
        number, name, body = 2, '抛物线投射', speed + flt(2, real(spec.get('gravity', 9.8), label + '.gravity', 0, 1000))
    elif kind == 'homing':
        number, name = 3, '追踪投射'
        body = (speed + push + flt(5, real(spec.get('turn_deg_per_second', 9999), label + '.turn_deg_per_second'))
                + text(8, spec.get('target_point', ROOT_POINT)) + flt(9, real(spec.get('snap_range_m', 1), label + '.snap_range_m'))
                + flt(10, real(spec.get('snap_seconds', 1), label + '.snap_seconds')) + integer(11, 2) + integer(1002, 1))
    else:
        raise Problem(f'{label}.kind 须是 straight、arc 或 homing')
    return msg(1, integer(1, number) + msg(10 + number, body) + text(502, name)) + integer(501, number)


LAYERS = {'hurtbox': 2601, 'scene': 2602, 'object': 2605}


def hit_detection(spec, label):
    """命中检测: tells when the thing touches something, and may use ability units on it at once."""
    keys(spec, ('area', 'once', 'delay_seconds', 'abilities', 'layers', 'hostile_only', 'continuous'), ('area',), label)
    layers = [one_of(name, LAYERS, label + '.layers') for name in listed(spec.get('layers', list(LAYERS)), label + '.layers', 3)]
    delay = real(spec.get('delay_seconds', 0), label + '.delay_seconds', 0, 600)
    fast = b''
    if 'continuous' in spec:
        row = keys(spec['continuous'], ('radius_m', 'speed_above'), ('radius_m',), label + '.continuous')
        fast = (integer(1, 1) + flt(3, real(row.get('speed_above', 0), label + '.continuous.speed_above'))
                + flt(5, real(row['radius_m'], label + '.continuous.radius_m', 0, 500, above=True)))
    return (areas(spec['area'], 1, label + '.area') + integer(3, 2101 if flag(spec.get('once', False), label + '.once') else 2102)
            + (flt(4, delay) if delay else b'') + b''.join(text(5, words(name, label + '.abilities')) for name in spec.get('abilities', []))
            + msg(6) + msg(7, fast) + integer(8, 2002 if flag(spec.get('hostile_only', False), label + '.hostile_only') else 2005)
            + msg(9, b''.join(vi(UNITS[k]) for k in ('creature', 'character', 'object'))) + msg(13, b''.join(map(vi, layers)))
            + integer(501, 1) + integer(503, 13) + integer(1002, 1))


def follow(spec, label):
    """跟随运动器: stays with the unit a graph names: at once, with a delay, or at a speed."""
    keys(spec, ('delay_seconds', 'speed', 'acceleration', 'acceleration_seconds', 'arrive_m', 'point', 'offset_m', 'rotation_deg',
                'position_only'), (), label)
    if 'delay_seconds' in spec and 'speed' in spec:
        raise Problem(f'{label}：delay_seconds（延时追踪）和 speed（定速追踪）只写一个')
    track = msg(11)
    if 'delay_seconds' in spec:
        track = integer(1, 1) + msg(12, flt(1, real(spec['delay_seconds'], label + '.delay_seconds', 0, 600, above=True)))
    if 'speed' in spec:
        track = integer(1, 2) + msg(13, flt(1, real(spec['speed'], label + '.speed', 0, 1000))
                                    + flt(2, real(spec.get('acceleration', 1), label + '.acceleration', -1000, 1000))
                                    + flt(3, real(spec.get('acceleration_seconds', 10), label + '.acceleration_seconds', 0, 600))
                                    + integer(4, 1) + flt(501, real(spec.get('arrive_m', 1), label + '.arrive_m', 0, 500)) + integer(502, 1))
    only = flag(spec.get('position_only', False), label + '.position_only')
    return (text(2, spec.get('point', ROOT_POINT)) + msg(3, encode_vector(space(spec.get('offset_m', [0, 0, 0]), label + '.offset_m')))
            + msg(4, encode_vector(space(spec.get('rotation_deg', [0, 0, 0]), label + '.rotation_deg'))) + integer(5, 1200)
            + integer(6, 1101 if only else 1100) + msg(7, track) + text(502, '跟随位置' if only else '完全跟随'))


def marker(spec, label):
    """小地图标识, shown to everyone from the start."""
    keys(spec, ('name', 'description', 'icon'), ('name',), label)
    about = spec.get('description', '')
    if not isinstance(about, str) or len(about) > 60:
        raise Problem(f'{label}.description 最多 60 个字')
    plain = integer(502, 101)
    detail = text(501, about) + msg(502, msg(12) + integer(501, 1) + text(502, about)) if about else b''
    return msg(501, integer(501, 1) + integer(502, 1) + msg(503) + text(504, words(spec['name'], label + '.name', 30))
               + integer(505, 1) + integer(506, 1) + integer(507, 1)
               + msg(509, integer(501, whole(spec.get('icon', 12046), label + '.icon', 1)) + integer(503, 101))
               + b''.join(msg(n, plain) for n in (510, 511, 512, 513)) + integer(514, 1) + integer(515, 1) + msg(516, detail)
               + text(517, '标记'))


def attach_points(points, existing=None):
    """自定义挂接点: named places that move with the thing. Points of other names stay."""
    names = [name for name, _ in points]
    kept = [raw for raw in vals(fields(existing or b''), 501) if get(raw, 1, default=b'').decode('utf-8') not in names]
    first = max([1000, *(get(raw, 501, 0, 0) for raw in kept)]) + 1
    return (b''.join(msg(501, raw) for raw in kept)
            + b''.join(msg(501, text(1, name) + msg(2, encode_vector(offset)) + msg(3) + integer(501, first + n) + text(502, name)
                           + integer(504, 1)) for n, (name, offset) in enumerate(points)))


def height_point(height):
    return f'above_{round(height, 2):g}'.replace('.', '_')


def hung(spec, label):
    """Where a bubble or nameplate hangs: a height over the foot of the thing gets an attach point of its own."""
    height = real(spec.get('height_m', 0), label + '.height_m', -500, 500)
    return (height_point(height), [0.0, height, 0.0]) if height else (ROOT_POINT, None)


def bubbles(spec, label):
    """文本气泡: lines said one after another to whoever is within the radius. The first can show from the start."""
    result, points = b'', []
    rows = listed(spec if isinstance(spec, list) else [spec], label)
    for n, item in enumerate(rows, 1):
        where = f'{label}[{n}]'
        keys(item, ('lines', 'height_m', 'radius_m', 'loop', 'active', 'end_event', 'font_size', 'offset'), ('lines',), where)
        active = flag(item.get('active', n == 1), where + '.active')
        if active and n > 1:
            raise Problem(f'{where}：同时只显示一个气泡，开局就显示的须是第一个')
        point, offset = hung(item, where)
        if offset:
            points.append((point, offset))
        lines = b''
        for k, line in enumerate(listed(item['lines'], where + '.lines'), 1):
            line = {'text': line} if isinstance(line, str) else line
            keys(line, ('text', 'seconds'), ('text',), f'{where}.lines[{k}]')
            lines += msg(509, integer(502, 18) + msg(503, text(501, words(line['text'], f'{where}.lines[{k}].text', 200)))
                         + flt(504, real(line.get('seconds', 2), f'{where}.lines[{k}].seconds', 0, 600, above=True)) + integer(601, k))
        result += msg(501, integer(501, n) + on(502, active) + text(503, point) + msg(504)
                      + flt(505, real(item.get('radius_m', 20), where + '.radius_m', 0, 500, above=True)) + msg(506, pair(item.get('offset', [0, 0])))
                      + on(507, flag(item.get('loop', True), where + '.loop')) + on(508, flag(item.get('end_event', False), where + '.end_event'))
                      + lines + integer(511, whole(item.get('font_size', 30), where + '.font_size', 1, 200))
                      + text(601, f'文本气泡 配置ID{n}') + integer(602, 1001) + msg(603) + integer(605, 13))
    if not rows[0].get('active', True):
        result += integer(502, NONE)
    return result, points


HEALTH_COLOURS = {'green': 0, 'red': 1, 'yellow': 2, 'blue': 3, 'white': 4}


def plate_item(item, place, label):
    """One line of a nameplate. Every item stores the blocks of all kinds and says which one it is."""
    kinds = {'text': 0, 'icon': 1, 'bar': 2, 'health': 4}
    chosen = [kind for kind in kinds if kind in item] if isinstance(item, dict) else []
    if len(chosen) != 1:
        raise Problem(f'{label} 写 text、icon、bar 或 health 之一')
    kind = chosen[0]
    keys(item, (kind, 'offset', 'size', *(('font_size',) if kind == 'text' else ())), (), label)
    offset, size, empty = pair(item.get('offset', [0, 0]), label + '.offset'), item.get('size'), msg(501)
    shown = integer(502, 18) + msg(503, pair([100, 30])) + msg(504) + msg(505)
    if kind == 'text':
        shown = (integer(502, whole(item.get('font_size', 24), label + '.font_size', 1, 200)) + msg(503, pair(size or [200, 40], label + '.size'))
                 + msg(504, text(501, words(item['text'], label + '.text', 200))) + msg(505, offset) + integer(507, 1) + integer(508, 1))
    icon = integer(502, 11001) + msg(504, pair([32, 32])) + msg(505)
    if kind == 'icon':
        icon = integer(502, whole(item['icon'], label + '.icon', 1)) + msg(504, pair(size or [32, 32], label + '.size')) + msg(505, offset)
    unbound = integer(501, NONE)
    bar = b''.join(msg(n, unbound) for n in (504, 505, 506)) + integer(508, 1) + msg(509, pair([100, 5])) + msg(510) + flt(511, 1)
    if kind == 'bar':
        row = keys(item['bar'], ('current', 'min', 'max'), ('current', 'min', 'max'), label + '.bar')
        bar = (b''.join(msg(n, integer(501, 201) + text(502, words(row[k], f'{label}.bar.{k}'))) for n, k in ((504, 'current'), (505, 'min'), (506, 'max')))
               + integer(508, 1) + msg(509, pair(size or [100, 10], label + '.size')) + msg(510, offset) + flt(511, .5))
    health = msg(502) + msg(503, pair([100, 5])) + integer(504, 1) + flt(508, 100)
    if kind == 'health':
        row = keys({} if item['health'] is True else item['health'], ('color', 'numbers'), (), label + '.health')
        tone = one_of(row.get('color', 'green'), HEALTH_COLOURS, label + '.health.color')
        health = (msg(502, offset) + msg(503, pair(size or [100, 8], label + '.size'))
                  + integer(504, 2 if flag(row.get('numbers', False), label + '.health.numbers') else 1)
                  + (integer(506, tone) if tone else b'') + flt(508, 100))
    return msg(512, (integer(501, kinds[kind]) if kinds[kind] else b'') + msg(502, shown) + msg(503, icon) + msg(504, bar)
               + msg(505, integer(501, 1) + msg(506)) + msg(506, health) + msg(507, empty + msg(502, pair([100, 5])) + integer(504, 2))
               + integer(602, place))


def nameplates(spec, label):
    """铭牌: text, icons and bars over the thing, for characters within the radius."""
    result, points = b'', []
    for n, item in enumerate(listed(spec if isinstance(spec, list) else [spec], label), 1):
        where = f'{label}[{n}]'
        keys(item, ('items', 'height_m', 'radius_m', 'offset_m', 'active'), ('items',), where)
        point, offset = hung(item, where)
        if offset:
            points.append((point, offset))
        shift = space(item.get('offset_m', [0, 0, 0]), where + '.offset_m')
        result += msg(501, integer(501, n) + on(502, flag(item.get('active', True), where + '.active')) + text(503, point) + msg(504)
                      + flt(505, real(item.get('radius_m', 5), where + '.radius_m', 0, 500, above=True))
                      + msg(506, b''.join(flt(500 + a, v) for a, v in enumerate(shift, 1) if v)) + flt(507, 20) + flt(508, 1)
                      + b''.join(plate_item(row, k, f'{where}.items[{k}]') for k, row in enumerate(listed(item['items'], where + '.items', 10), 1))
                      + msg(515) + text(602, f'铭牌 配置ID{n}') + msg(604) + integer(605, 13))
    return result, points


def shown_effect(item, number, label, *, name, looping):
    """One effect as every component of the editor holds it: what, where on the thing, and how large."""
    ident = whole(item['id'], label + '.id', 1)
    return (integer(1, ident) + text(2, words(item.get('at', ROOT_POINT), label + '.at')) + integer(3, 1)
            + on(4, flag(item.get('turns_with', True), label + '.turns_with'))
            + msg(5, encode_vector(space(item.get('offset_m', [0, 0, 0]), label + '.offset_m')))
            + msg(6, encode_vector(space(item.get('rotation_deg', [0, 0, 0]), label + '.rotation_deg')))
            + flt(7, real(item.get('scale', 1), label + '.scale', 0, 50, above=True)) + msg(8) + msg(10, integer(2, ident)) + integer(11, 1)
            + (integer(502, number) if number else b'') + text(503, name) + (integer(505, 1) + integer(506, 1) if looping else b'') + integer(507, 13))


EFFECT = ('id', 'at', 'turns_with', 'offset_m', 'rotation_deg', 'scale')


def effects(spec, label):
    """特效播放: looping effects that are there from the start. Empty, it lets graphs show effects on the thing."""
    rows = spec if isinstance(spec, list) else [spec]
    return b''.join(msg(1, shown_effect(keys(item, EFFECT, ('id',), f'{label}[{n}]'), n, f'{label}[{n}]', name=f'特效({n})', looping=True))
                    for n, item in enumerate(listed(rows, label) if rows else (), 1))


FALLOFF = {'even': 3400, 'fast_first': 3401, 'slow_first': 3402}


def sounds(spec, label):
    """音效播放器: sounds that play from the start, or wait until a graph starts them by their number."""
    result = b''
    for n, item in enumerate(listed(spec if isinstance(spec, list) else [spec], label), 1):
        where = f'{label}[{n}]'
        keys(item, ('id', 'volume', 'speed', 'loop', 'every_seconds', 'active', 'radius_m', 'falloff', 'at', 'offset_m'), ('id',), where)
        near = 'radius_m' in item
        pause = real(item.get('every_seconds', 0), where + '.every_seconds', 0, 3600)
        result += msg(1, integer(1, n) + integer(2, whole(item['id'], where + '.id', 1)) + integer(3, whole(item.get('volume', 100), where + '.volume', 1, 100))
                      + flt(4, real(item.get('speed', 1), where + '.speed', 0, 10, above=True)) + on(5, flag(item.get('active', True), where + '.active'))
                      + (flt(6, pause) if pause else b'') + on(7, flag(item.get('loop', True), where + '.loop')) + on(8, near)
                      + flt(9, real(item.get('radius_m', 20), where + '.radius_m', 0, 500, above=True)) + text(10, words(item.get('at', ROOT_POINT), where + '.at'))
                      + integer(11, one_of(item.get('falloff', 'even'), FALLOFF, where + '.falloff'))
                      + msg(12, encode_vector(space(item.get('offset_m', [0, 0, 0]), where + '.offset_m'))) + text(501, f'音效播放器{n}'))
    return result


def trigger_source(spec, label):
    """碰撞触发源: lets an object set off the trigger zones of others. Characters and creatures have one of their own."""
    return msg(1, b''.join(row[3] for row in fields(area(spec, 1, label)) if row[0] not in (502, 503)) + text(502, '碰撞触发源') + integer(503, 1))


def cursor_box(spec, label):
    """光标碰撞盒: what the player's cursor can point at."""
    return msg(1, integer(1, 1) + integer(2, 1) + areas(spec, 3, label) + text(502, '光标碰撞1'))


def lifetime(spec, label):
    """投射物生命周期: a flying thing goes away after this long, or this far from where it started."""
    keys(spec, ('seconds', 'distance_m', 'height_m', 'ability'), (), label)
    ending = text(2, words(spec['ability'], label + '.ability')) if 'ability' in spec else b''
    return (flt(1, real(spec.get('distance_m', 100), label + '.distance_m', 0, 1e4, above=True)) + ending
            + flt(5, real(spec.get('seconds', 10), label + '.seconds', 0, 3600, above=True)) + flt(6, real(spec.get('height_m', 50), label + '.height_m', 0, 1e4, above=True)))


def camera(spec, label):
    """物件镜头: a camera that rides on the thing, for graphs to give to a player by its name."""
    keys(spec, ('camera_id', 'name', 'at'), ('camera_id', 'name'), label)
    name = words(spec['name'], label + '.name')
    return msg(4, text(1, name) + text(2, name) + text(3, words(spec.get('at', ROOT_POINT), label + '.at')) + integer(501, 1)
               + integer(502, whole(spec['camera_id'], label + '.camera_id', 1)))


def scan_tags(spec, label):
    """扫描标签: which tag templates the thing can be picked out by. The first is the one in force."""
    looks = b''.join(msg(n, msg(5) + msg(6) + msg(8) + msg(10) + integer(11, 1) + integer(507, 13)) for n in (63, 65, 67))
    return integer(1, 1) + b''.join(
        msg(2, integer(1, n) + msg(2, integer(1, 1) + integer(2, whole(ident, f'{label}[{n}]', 1))) + msg(3) + msg(25) + looks
            + integer(501, n) + text(502, f'扫描标签_{n}') + integer(503, 13)) for n, ident in enumerate(listed(spec, label, 10), 1))


# Name in the settings -> component kind and what writes its content.
COMPONENTS = {'triggers': (5, triggers), 'collision': (8, collision), 'follow': (9, follow), 'projectile': (11, projectile),
              'hit_detection': (12, hit_detection), 'launcher': (15, launcher), 'force_field': (15, force_field),
              'options': (17, options), 'hurtbox': (19, hurtbox), 'nameplates': (27, nameplates), 'bubbles': (28, bubbles),
              'marker': (32, marker), 'effects': (6, effects), 'sounds': (29, sounds), 'trigger_source': (23, trigger_source),
              'cursor_box': (45, cursor_box), 'lifetime': (20, lifetime), 'camera': (13, camera), 'scan_tags': (39, scan_tags)}


PARTS = ('combat', 'abilities', 'hit_effects')   # written into blocks every object has
HIT_EFFECTS = {'hit': (9, '受击特效'), 'defeated': (10, '被击倒特效')}


def hit_effects(target, carrier, spec, label):
    """战斗设置: the effects shown when the thing is hit and when it goes down. Its other settings stay."""
    keys(spec, tuple(HIT_EFFECTS), (), label)
    held = get(typed_record(target, carrier, 18) or b'', 28, default=b'')
    plain = lambda name: msg(5) + msg(6) + msg(8) + msg(10) + text(503, name) + integer(507, 13)
    rows = {number: get(held, number) or plain(name) for number, name in HIT_EFFECTS.values()}
    for key, item in spec.items():
        number, name = HIT_EFFECTS[key]
        where = f'{label}.{key}'
        rows[number] = shown_effect(keys(item, EFFECT, ('id',), where), 0, where, name=name, looping=False)
    return patch_fields(held, {n: (2, row) for n, row in rows.items()})


def abilities(spec, label):
    """能力单元: attacks and heals that a hit detection or a graph uses by name."""
    units, names = b'', set()
    scale = flt(1, 1) + integer(3, 3200)
    for n, item in enumerate(listed(spec, label), 1):
        where = f'{label}[{n}]'
        keys(item, ('name', 'attack', 'heal'), ('name',), where)
        name = words(item['name'], where + '.name', 30)
        if name in names or ('attack' in item) == ('heal' in item):
            raise Problem(f'{where}：名字不能重复，写 attack 或 heal 之一')
        names.add(name)
        if 'heal' in item:
            units += msg(1, integer(2, 24) + text(4, name) + msg(18, flt(1, real(item['heal'], where + '.heal', 0, above=True)) + integer(3, 1) + msg(7, scale)))
            continue
        row = keys(item['attack'], ('coefficient', 'damage', 'absolute'), (), where + '.attack')
        added = real(row.get('damage', 0), where + '.attack.damage')
        times = real(row.get('coefficient', 0 if added else 1), where + '.attack.coefficient')
        damage = ((flt(2, times) if times else b'') + (flt(3, added) if added else b'') + integer(4, 1300) + integer(6, 2201) + integer(7, 2303))
        impact = integer(1, 191) + integer(3, 2501) + flt(5, 1) + msg(6) + msg(7) + integer(10, 2)
        units += msg(1, integer(2, 2) + text(4, name) + msg(12, text(1, ROOT_POINT) + msg(2) + msg(3) + msg(4, damage) + msg(5, impact)
                                                           + integer(6, 3000) + msg(7, scale)))
    return msg(1, units + text(3, '能力单元'))


def combat(spec, label):
    """基础战斗属性: health and the numbers a hit is worked out from. What is left out stays as it is."""
    keys(spec, ('health', 'attack', 'defence'), ('health',), label)
    values = {1: (5, real(spec['health'], label + '.health', 0, above=True)), 4: (0, None)}
    values.update({n: (5, real(spec[key], f'{label}.{key}') or None) for n, key in ((2, 'attack'), (3, 'defence')) if key in spec})
    return values


def put_record(target, carrier, kind, content, *, slot=None, marked=True):
    """Set one typed block of an object, adding it in the place the editor lists it when there is none."""
    existing = typed_record(target, carrier, kind, strict=True)
    number = slot or tag(kind)
    if existing is not None:
        return replace_message(target, carrier, existing, patch_fields(existing, {number: (2, content)}))
    record = msg(carrier, integer(1, kind) + (integer(2, 1) if marked else b'') + msg(number, content))
    rows = fields(target)
    at = next((n for n, row in enumerate(rows) if row[0] > carrier), len(rows))
    return b''.join(row[3] for row in rows[:at]) + record + b''.join(row[3] for row in rows[at:])


def native_components(data, op):
    """Give a dynamic element (section 4) or placed object (section 5) any of the components above."""
    keys(op, ('op', 'section', 'entity_id', 'replaces', *PARTS, *COMPONENTS), ('entity_id',), 'native_components')
    again = flag(op.get('replaces', False), 'replaces')   # write components it already has anew
    wanted = [name for name in COMPONENTS if name in op]
    if not wanted and not set(PARTS) & set(op):
        raise Problem('native_components 至少要写一个组件')
    if len({COMPONENTS[name][0] for name in wanted}) != len(wanted):
        raise Problem('一个对象只能挂一个角色扰动装置：launcher 或 force_field')
    number, section, target, inherited = dynamic_target(data, op)
    carrier, properties = (8, 6) if number == 4 else (7, 5)
    if get(target, 9, 0) == 4 and 'hurtbox' in op:
        raise Problem('造物自带受击盒，不用再写 hurtbox')
    updated, points = target, []
    for name in wanted:
        kind, write = COMPONENTS[name]
        held = typed_record(target, carrier, kind)
        if name == 'effects' and not op[name] and held is not None and not again:
            continue   # it can show effects already
        if again and held is None:
            raise Problem(f'这个对象自己没有 {name} 组件，没有可以改的')
        if not again and (held is not None and get(held, tag(kind), default=b'')) or get(typed_record(inherited, 8, kind) or b'', tag(kind), default=b''):
            raise Problem(f'这个对象已经有 {name} 组件（自己的或从元件继承的）')
        content = write(op[name], name)
        if isinstance(content, tuple):
            content, more = content
            points += [point for point in more if point not in points]
        updated = put_record(updated, carrier, kind, content)
    if points:
        held = get(typed_record(updated, carrier, 21) or b'', 32)
        updated = put_record(updated, carrier, 21, attach_points(points, held))
    if 'combat' in op:
        numbers = typed_record(updated, 7 if number == 4 else 6, 7, strict=True)
        if numbers is None:
            raise Problem('这个对象没有基础战斗属性')
        fresh = patch_fields(numbers, {17: (2, patch_fields(get(numbers, 17, default=b''), combat(op['combat'], 'combat')))})
        updated = replace_message(updated, 7 if number == 4 else 6, numbers, fresh)
    if 'hit_effects' in op:
        updated = put_record(updated, carrier, 18, hit_effects(updated, carrier, op['hit_effects'], 'hit_effects'))
    if 'abilities' in op:
        units = get(get(typed_record(target, properties, 14) or b'', 23, default=b''), 1, default=b'')
        if vals(fields(units), 1) and not again:
            raise Problem('这个对象已经有能力单元')
        updated = put_record(updated, properties, 14, abilities(op['abilities'], 'abilities'), marked=False, slot=23)
    return set_section(data, number, replace_message(section, 1, target, updated)), {
        'section': number, 'entity_id': op['entity_id'], 'components': wanted + [name for name in PARTS if name in op]}


COMPONENT_EDITS = {'native_components': native_components}

"""天空: environment configurations. A level shows one from the start and a graph can switch players to another.

A sky either follows the level clock or stands at one hour. Newer saves keep brightness and colours
as curves over the day; a sky that stands still stores each curve's value at its hour.
"""
import re
import struct

from level_authoring import flt, integer, msg, set_section, text
from level_inventory import container, fields, unique, vals
from miliastra.native.components import Problem, flag, keys, real, whole, words
from miliastra.native.core import get
from miliastra.native.gameplay import config_name, config_payload, config_record, config_records, next_config_id, replace_payload
from miliastra.native.scene_edits import append_library_entries

ANCHOR = 0x46c00000
CURVES = range(24, 58)
SKY = {'stars': (13, 14, 15), 'milky_way': (16, 17), 'clouds': (19, 20)}
# What the curves are: the settings of the editor's page in its order. Saves that hold a setting in the old way and as a
# curve have the same number in both, for the light, the stars and the clouds.
LOOKS = {
    'brightness': 24, 'blur': 25, 'light_color': 26, 'halo_color': 27, 'halo': 28, 'horizon': 29,
    'backdrop': {'sunward_top': 30, 'sunward_low': 31, 'away_top': 32, 'away_low': 33},
    'ambient': {'top': 34, 'side': 35, 'ground': 36},
    'sun': {'color': 37, 'brightness': 38, 'angle_deg': 39, 'tilt_deg': 40, 'size': 41},
    'moon': {'brightness': 42, 'angle_deg': 43, 'tilt_deg': 44, 'size': 45, 'phase': 46, 'color': 47},
}
COLOURS = {26, 27, *range(30, 38), 47, 51, *range(54, 58)}
AMOUNTS = {('stars', 'density'): (14, 48), ('stars', 'strength'): (15, 49), ('milky_way', 'strength'): (17, 50), ('clouds', 'strength'): (20, 52)}
MILKY = 51                              # the colour of the milky way
PLAIN = {24: 9, 25: 10}                 # where saves without curves keep the same
ANGLE = (117, 138, -180)
# The curves of a sky nobody changed: one value for the whole day, or (minute of the day, value).
USUAL = {
    24: ((0, 1.2), (287, 1.4), (440, 1.6), (795, 1.5), (842, 1.5), (1032, 1.6097351), (1159, 1.316077), (1439, 1.2)),
    25: ((3, 0.55), (288, 0.55), (435, 0.3), (971, 0.3), (1110, 0.55), (1437, 0.55)),
    26: ((318, 0xff6eb7ea), (381, 0xfffff49b), (510, 0xffffefbd), (810, 0xfffff4d3), (960, 0xffffe29d), (1050, 0xffff904a), (1110, 0xffff9263), (1156, 0xff78bbea)),
    27: 0,
    28: 0,
    29: ((0, 0), (272, 0.016601562), (365, 0.6958771), (455, 0.2524824), (995, 0.2567379), (1080, 2.5624275), (1167, 0), (1435, 0)),
    30: ((301, 0xff182945), (332, 0xff008c92), (421, 0xff0f6cec), (661, 0xff27537f), (810, 0xff27537f), (960, 0xff0f72bd), (1050, 0xff5b679d), (1140, 0xff182945)),
    31: ((332, 0xff41587d), (361, 0xffffb736), (418, 0xff468cc6), (655, 0xff329dff), (810, 0xff1798e5), (963, 0xff68c1ff), (1042, 0xffff6e00), (1114, 0xff41587d)),
    32: ((277, 0xff182945), (358, 0xff2b6983), (572, 0xff478dd2), (809, 0xff338be1), (960, 0xff365694), (1050, 0xff5c5b74), (1080, 0xff1e5870), (1150, 0xff182945)),
    33: ((285, 0xff41587d), (368, 0xff347fa5), (496, 0xff55bfff), (661, 0xffa3dcff), (810, 0xff85ccff), (963, 0xff5ea3d5), (1050, 0xffbc9475), (1142, 0xff41587d)),
    34: ((265, 0xff80c3fd), (420, 0xff98cceb), (479, 0xffadcbee), (810, 0xff68bdf0), (960, 0xff9fbddd), (1050, 0xffabafcc), (1110, 0xffffbdb5), (1141, 0xff80c3fd)),
    35: ((305, 0xff6379a5), (420, 0xff78b9d4), (479, 0xff7c94bb), (792, 0xff89aecd), (960, 0xff92aed1), (1050, 0xff727b99), (1110, 0xff7b8797), (1166, 0xff6379a5)),
    36: ((303, 0xff3e6497), (420, 0xff39709f), (479, 0xff6793bf), (810, 0xff768da4), (960, 0xff5d7994), (1050, 0xff595e7e), (1110, 0xff4a679f), (1140, 0xff3e6497)),
    37: ((353, 0xff000000), (367, 0xffffda90), (720, 0xfffffdd9), (977, 0xfffffbec), (1020, 0xffffe8a6), (1080, 0xfff27150), (1094, 0xff000000)),
    38: ((0, 0), (293, 0), (335, 6.752713), (699, 10), (1086, 7.298399), (1149, 6.62624), (1183, 0), (1439, 0)),
    39: 85,
    40: 21,
    41: ((0, 0.35), (340, 0.25), (690, 0.2), (1066, 0.25), (1415, 0.35)),
    42: 3.298973,
    43: 75,
    44: 33.6,
    45: 0.18814468,
    46: 0.5,
    47: ((270, 0xff94d2ff), (331, 0xff6d788c), (944, 0xff6f798d), (1031, 0xff89b8de), (1104, 0xff3c4145), (1159, 0xff83bae1)),
    48: 50,
    49: ((0, 0.003), (310, 0.003), (380, 0), (1041, 0), (1172, 0.003), (1439, 0.003)),
    50: ((239, 1), (308, 0), (1109, 0), (1185, 1)),
    51: 0xffffffff,
    52: 1,
    53: 0,
    54: ((301, 0xff405a67), (334, 0xff9f4a24), (421, 0xff9bc0d2), (724, 0xffb0b7bb), (990, 0xff9bc0d2), (1048, 0xff9b7354), (1081, 0xffdf5e2f), (1133, 0xff405a67)),
    55: ((302, 0xff003561), (359, 0xff165479), (426, 0xff569ec2), (720, 0xff4fa6d2), (990, 0xff8e99ce), (1048, 0xff97553d), (1080, 0xff7d3c3c), (1131, 0xff003561)),
    56: ((330, 0xff5aadf1), (361, 0xfff9f298), (418, 0xffc1e0f7), (724, 0xffd0edfb), (988, 0xffb4d1e6), (1038, 0xffff8535), (1109, 0xffffac8e), (1138, 0xff5aadf1)),
    57: ((301, 0xff29436a), (361, 0xff2b80aa), (388, 0xff2985b3), (947, 0xff2985b3), (1021, 0xffc78daa), (1080, 0xff38599b), (1111, 0xff5677a5), (1133, 0xff29436a)),
}
WORDS = ('hour', 'follow_clock', *SKY, 'light_angle_deg', *LOOKS)


def short(raw):
    """A stored number as somebody would write it."""
    value = struct.unpack('<f', raw)[0]
    text = next((one for one in (float(f'{value:.{digits}g}') for digits in range(1, 10)) if struct.pack('<f', one) == raw), value)
    return int(text) if text == int(text) else text


def single(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def spread(name, value):
    """(words, number) of the settings under a name of LOOKS, with what VALUE says about each."""
    if isinstance(LOOKS[name], int):
        return [(name, LOOKS[name], value)]
    given = {} if value is None else keys(value, tuple(LOOKS[name]), (), name)
    return [(f'{name}.{word}', number, given.get(word)) for word, number in LOOKS[name].items()]


def said(number, value):
    return f'#{value & 0xffffff:06x}{value >> 24 & 0xff:02x}' if number in COLOURS else value


def stored(number, value, label):
    if number in COLOURS:
        if not isinstance(value, str) or not re.fullmatch('#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?', value):
            raise Problem(f'{label} 须是 "#rrggbb" 或带不透明度的 "#rrggbbaa"')
        return int(value[7:] or 'ff', 16) << 24 | int(value[1:7], 16)
    return real(value, label, -360 if number in (39, 40, 43, 44) else 0, 360 if number in (39, 40, 43, 44) else 100)


def points_of(curve):
    """((minute, value), ...) of a curve, or the one value it has all day."""
    found = []
    for raw in vals(fields(curve), 3):
        time, value, colour = get(raw, 2, default=b''), get(raw, 1, 5), get(raw, 1, 0)
        found.append((get(time, 1, 0, 0) * 60 + get(time, 2, 0, 0), short(value) if value is not None else colour or 0))
    return found[0][1] if found and len({value for _, value in found}) == 1 else tuple(found)


def one_point(number, minute, value):
    held = (integer(1, value) if number in COLOURS else flt(1, value)) if value else b''
    hour, rest = divmod(minute, 60)
    return msg(3, held + msg(2, (integer(1, hour) if hour else b'') + (integer(2, rest) if rest else b'')))


def curve_of(number, value):
    """The points of a curve from (minute, value) pairs or from one value for the whole day."""
    return b''.join(one_point(number, *row) for row in (value if isinstance(value, tuple) else ((0, value), (1439, value))))


def read_look(sky, number, usual=True):
    """A setting as the description says it: a value, [["6:30", value], ...] over the day, or None when it is the usual one."""
    curve = get(sky, number)
    if curve is None:
        plain = get(sky, PLAIN[number], 5) if number in PLAIN else None
        value = short(plain) if plain is not None else None
        return None if usual and value == {24: 1.8, 25: .3}.get(number) else value
    if get(sky, 3, 0, 0):
        points = points_of(curve)
        if usual and points == USUAL[number]:
            return None
        return [[f'{at // 60}:{at % 60:02d}', said(number, value)] for at, value in points] if isinstance(points, tuple) else said(number, points)
    held = b''.join(row[3] for row in fields(curve) if row[0] == 2)
    if usual and held == curve_at(curve_of(number, USUAL[number]), get(sky, 58, 0, 0) * 60):
        return None
    value, colour = get(curve, 2, 5), get(curve, 2, 0)
    return said(number, short(value) if value is not None else colour or 0)


def write_look(curve, number, value, follows, minute, label):
    """A curve with a new value, or as the editor has it when VALUE is None. A sky that stands still takes the value of its hour."""
    kept = lambda wanted: b''.join(row[3] for row in fields(curve) if row[0] == wanted)
    if value is None:
        points = USUAL[number]
    elif isinstance(value, list):
        points = []
        for k, row in enumerate(value, 1):
            found = re.fullmatch(r'(\d{1,2}):(\d\d)', row[0]) if isinstance(row, list) and len(row) == 2 and isinstance(row[0], str) else None
            if not found or int(found[1]) > 23 or int(found[2]) > 59:
                raise Problem(f'{label} 第 {k} 项写 ["6:30", 值]')
            points.append((int(found[1]) * 60 + int(found[2]), stored(number, row[1], label)))
        if not 1 <= len(points) <= 24 or [at for at, _ in points] != sorted({at for at, _ in points}):
            raise Problem(f'{label} 写 1 到 24 个时间点，从早到晚，不重复')
        points = tuple(points)
    else:
        points = stored(number, value, label)
        if not follows:
            return ((integer(2, points) if number in COLOURS else flt(2, points)) if points else b'') + kept(3)
    points = curve_of(number, points)
    return integer(1, 1) + kept(2) + points if follows else curve_at(points, minute) + points


def curve_at(curve, minute):
    """The value field of a curve as the editor writes it when the sky stops at this minute of the day."""
    points = []
    for raw in vals(fields(curve), 3):
        time = get(raw, 2, default=b'')
        value, colour = get(raw, 1, 5), get(raw, 1, 0)
        points.append((get(time, 1, 0, 0) * 60 + get(time, 2, 0, 0), struct.unpack('<f', value)[0] if value is not None else colour or 0, colour is not None))
    if not points:
        return b''.join(row[3] for row in fields(curve) if row[0] == 2)
    first = next((p for p in reversed(points) if p[0] <= minute), (points[-1][0] - 1440, *points[-1][1:]))
    then = next((p for p in points if p[0] > minute), (points[0][0] + 1440, *points[0][1:]))
    t = (minute - first[0]) / (then[0] - first[0]) if then[0] != first[0] else 0
    if any(p[2] for p in points) or get(curve, 2, 0) is not None:
        a, b = int(first[1]), int(then[1])
        mixed = sum(int((a >> s & 255) + ((b >> s & 255) - (a >> s & 255)) * t // 1) << s for s in (0, 8, 16, 24))
        return integer(2, mixed) if mixed else b''
    # Step by step in single precision, as the editor does it.
    t = single(t)
    smooth = single(single(t * t) * single(3 - single(2 * t)))
    value = single(first[1] + single(single(then[1] - first[1]) * smooth))
    return flt(2, value) if value else b''


def curved_sky(sky):
    """A sky an older editor saved, with the curves the editor gives it when it opens the level."""
    hour, follows = get(sky, 6, 0, 0), get(sky, 3, 0, 0)
    held = {PLAIN[n]: n for n in PLAIN} | {plain: number for (group, _), (plain, number) in AMOUNTS.items() if get(sky, SKY[group][0], 0, 0)}
    own = {number: value for plain, number in held.items() if (raw := get(sky, plain, 5)) is not None and (value := short(raw)) != {24: 1.8, 25: .3}.get(number)}
    curves = b''
    for number in USUAL:
        points = curve_of(number, own.get(number, USUAL[number]))
        curves += msg(number, (integer(1, 1) if follows else curve_at(points, hour * 60)) + points)
    return b''.join(row[3] for row in fields(sky) if row[0] < 24) + curves + (integer(58, hour) if hour else b'') + integer(60, 1) + integer(502, 1)


def painted(sky, op):
    """The settings of a sky with the wanted changes, in the order the editor keeps them."""
    lists = lambda value: isinstance(value, list) or isinstance(value, dict) and any(isinstance(one, list) for one in value.values())
    if not any(n in CURVES and w == 2 for n, w, _, _ in fields(sky)) and any(
            lists(value) or name in LOOKS and name not in ('brightness', 'blur') or isinstance(value, dict) and 'color' in value
            for name, value in op.items() if name != 'light_angle_deg' and value is not None):
        sky = curved_sky(sky)
    rows = [(n, w, v, raw) for n, w, v, raw in fields(sky)]
    curved = any(n in CURVES and w == 2 for n, w, _, _ in rows)
    drop, add = set(), []
    if 'hour' in op or 'follow_clock' in op:
        if ('hour' in op) == ('follow_clock' in op):
            raise Problem('天空写 hour（固定在几点）或 follow_clock（跟着关卡时间走），二选一')
        if 'hour' in op:
            hour = whole(op['hour'], 'hour', 0, 23)
            drop |= {3, 6, 58}
            add += [(58 if curved else 6, integer(58 if curved else 6, hour))] if hour else []
            if curved:
                kept = lambda v: b''.join(row[3] for row in fields(v) if row[0] == 3)
                rows = [(n, w, v, msg(n, curve_at(v, hour * 60) + kept(v)) if n in CURVES and w == 2 else raw) for n, w, v, raw in rows]
            else:
                rows = [(n, w, v, msg(8) if n == 8 and w == 2 else raw) for n, w, v, raw in rows]
        elif flag(op['follow_clock'], 'follow_clock'):
            drop.add(3)
            add.append((3, integer(3, 1)))
            if curved:
                kept = lambda v: b''.join(row[3] for row in fields(v) if row[0] != 1)
                rows = [(n, w, v, msg(n, integer(1, 1) + kept(v)) if n in CURVES and w == 2 else raw) for n, w, v, raw in rows]
        else:
            raise Problem('follow_clock 只写 true；要固定时间写 hour')
    follows, minute, change = 'hour' not in op and ('follow_clock' in op or get(sky, 3, 0, 0)), op.get('hour', get(sky, 58, 0, 0)) * 60, {}
    for name, numbers in SKY.items():
        if name not in op:
            continue
        spec = op[name]
        shown = spec if type(spec) is bool else True
        spec = {} if type(spec) is bool else keys(spec, {'stars': ('density', 'strength'), 'milky_way': ('strength', 'color')}.get(name, ('strength',)), (), name)
        drop.add(numbers[0])
        if not shown:
            continue
        add.append((numbers[0], integer(numbers[0], 1)))
        amounts = ([(14, 'density', 100, 100)] if name == 'stars' else []) + [(numbers[-1], 'strength', {'clouds': 1}.get(name, .5), 10)]
        for number, key, default, top in amounts:
            if curved and isinstance(spec.get(key), list):      # only a curve can change over the day
                continue
            if key in spec or not any(n == number for n, *_ in rows):
                drop.add(number)
                add.append((number, flt(number, real(spec.get(key, default), f'{name}.{key}', 0, top))))
        for (group, key), (_, number) in AMOUNTS.items():
            if curved and group == name and (key in spec or type(op[name]) is bool):
                usual = {'stars.density': 100, 'clouds.strength': 1}.get(f'{group}.{key}', .5)
                change[number] = f'{group}.{key}', spec.get(key, usual)
        if 'color' in spec:
            change[MILKY] = 'milky_way.color', spec['color']
    if 'light_angle_deg' in op:
        angle = op['light_angle_deg'] if op['light_angle_deg'] is not None else list(ANGLE)
        if not isinstance(angle, list) or len(angle) != 3:
            raise Problem('light_angle_deg 须是 3 个角度')
        drop.add(8)
        add.append((8, msg(8, b''.join(flt(k, real(v, 'light_angle_deg', -360, 360)) for k, v in enumerate(angle, 1) if v))))
    for name in LOOKS:
        if name in op:
            change.update({number: (label, value) for label, number, value in spread(name, op[name])})
    for number, (label, value) in change.items():
        if curved:
            held = next((v for n, w, v, _ in rows if n == number and w == 2), b'')
            drop.add(number)
            add.append((number, msg(number, write_look(held, number, value, follows, minute, label))))
        elif number in PLAIN:          # the other settings of an older sky were none before and are none now
            drop.add(PLAIN[number])
            value = stored(number, value if value is not None else {24: 1.8, 25: .3}[number], label)
            add.append((PLAIN[number], flt(PLAIN[number], value)))
    order = [(n, raw) for n, _, _, raw in rows if n not in drop] + add
    return b''.join(raw for _, raw in sorted(order, key=lambda row: row[0]))


def native_sky(data, op):
    """Change a sky (environment_id, or the level's own) or make another one from it (key and name)."""
    keys(op, ('op', 'key', 'name', 'environment_id', *WORDS), (), 'native_sky')
    if 'environment_id' in op and 'name' in op:
        raise Problem('native_sky 写 environment_id（改这一个）或 name（新建一个），都不写就改关卡自己的天空')
    _, root = container(data)
    section = unique(root, 15, default=b'')
    held = [row for row in config_records(section) if get(row, 2, 0) == 26]
    if not held:
        raise Problem('关卡里没有环境配置')
    original = config_record(section, op['environment_id'], 26) if 'environment_id' in op else held[0]
    _, _, body = config_payload(original, 70, 75)
    sky = painted(get(body, 1, default=b''), op)
    if 'name' not in op:
        fresh = b''.join(msg(1, sky) if n == 1 else raw for n, _, _, raw in fields(body))
        changed = replace_payload(original, 70, 75, fresh)
        out = b''.join(msg(1, changed) if v == original else raw for _, _, v, raw in fields(section))
        return set_section(data, 15, out), {'environment_id': get(original, 1, 0), 'changes': {k: op[k] for k in WORDS if k in op}}
    name = words(op['name'], '天空 name')
    if any(config_name(row) == name for row in held):
        raise Problem(f'关卡里已经有叫 {name} 的环境配置')
    ident = next_config_id(section, ANCHOR)
    sky = b''.join(row[3] for row in fields(sky) if not (row[0] == 1 and row[1] == 2))   # nobody starts under it
    record = (integer(1, ident) + integer(2, 26) + msg(4, integer(1, 1) + msg(11, text(1, name)))
              + msg(4, integer(1, 70) + msg(75, msg(1, msg(1, sky) + msg(2) + msg(3)))))
    data = set_section(data, 15, section + msg(1, record))
    data = set_section(data, 6, append_library_entries(unique(root, 6, default=b''), 56, 5400, [ident], create=True))
    return data, {'environment_id': ident, 'name': name, **({'key': op['key']} if 'key' in op else {})}


SKY_EDITS = {'native_sky': native_sky}

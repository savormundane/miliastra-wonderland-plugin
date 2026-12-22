"""天空: environment configurations. A level shows one from the start and a graph can switch players to another.

A sky either follows the level clock or stands at one hour. Newer saves keep brightness and colours
as curves over the day; a sky that stands still stores each curve's value at its hour.
"""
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


def single(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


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


def painted(sky, op):
    """The settings of a sky with the wanted changes, in the order the editor keeps them."""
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
    for name, numbers in SKY.items():
        if name not in op:
            continue
        spec = op[name]
        shown = spec if type(spec) is bool else True
        spec = {} if type(spec) is bool else keys(spec, ('density', 'strength') if name == 'stars' else ('strength',), (), name)
        drop.add(numbers[0])
        if not shown:
            continue
        add.append((numbers[0], integer(numbers[0], 1)))
        amounts = ([(14, 'density', 100, 100)] if name == 'stars' else []) + [(numbers[-1], 'strength', {'clouds': 1}.get(name, .5), 10)]
        for number, key, default, top in amounts:
            if key in spec or not any(n == number for n, *_ in rows):
                drop.add(number)
                add.append((number, flt(number, real(spec.get(key, default), f'{name}.{key}', 0, top))))
    order = [(n, raw) for n, _, _, raw in rows if n not in drop] + add
    return b''.join(raw for _, raw in sorted(order, key=lambda row: row[0]))


def native_sky(data, op):
    """Change a sky (environment_id, or the level's own) or make another one from it (key and name)."""
    looks = ('hour', 'follow_clock', *SKY)
    keys(op, ('op', 'key', 'name', 'environment_id', *looks), (), 'native_sky')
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
        return set_section(data, 15, out), {'environment_id': get(original, 1, 0), 'changes': {k: op[k] for k in looks if k in op}}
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

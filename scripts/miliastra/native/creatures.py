"""Creatures whose behaviour is written as node graphs (复杂造物), and the paths they walk.

The creature is a template like an element. A decision graph picks a status graph, the status graph
moves the creature and plays its skills by number. Numbers are stored as given: the template uses
the growth curve without growth, so 500 health is 500 health.
"""
from functools import lru_cache
import json
from pathlib import Path

from level_authoring import flt, integer, msg, set_section, text, vi
from level_inventory import container, fields, unique, vals
from miliastra.native.components import Problem, keys, listed, real, space, whole, words
from miliastra.native.core import get
from miliastra.native.gameplay import config_name, config_record, put_config, select_graph
from miliastra.native.scene import encode_vector, typed_record
from miliastra.native.scene_edits import CREATURE_ID_END, CREATURE_ID_START, append_library_entries, rename_transform_object, select_record

SCRIPTS = Path(__file__).resolve().parents[2]
FIRST_PATH = 0x40000001
NO_GROWTH = 10200001
PACES, TRIPS = {'walk': 3601, 'run': 3602}, {'once': 3800, 'loop': 3801}


@lru_cache(1)
def models():
    """Asset number -> name of every creature that runs node graphs."""
    rows = json.loads((SCRIPTS.parent / 'vendor/genshin-miliastra-mcp-models/asset-catalog.json').read_text(encoding='utf-8'))['assets']
    return {row['id']: row['name'] for row in rows if row.get('group') == '怪物(AI版)'}


@lru_cache(1)
def animations():
    """Asset number -> {animation name: (number, seconds, loops)}, for the creatures whose list has been read."""
    rows = json.loads((SCRIPTS.parent / 'vendor/genshin-miliastra-mcp-models/creature-animations.json').read_text(encoding='utf-8'))['creatures']
    return {int(asset): {name: (ident, seconds, bool(loops)) for ident, name, seconds, loops in found} for asset, found in rows.items()}


@lru_cache(1)
def body_table():
    return json.loads((SCRIPTS / 'native-creatures.json').read_text(encoding='utf-8'))


def model_of(value, label='造物'):
    """The asset number of a creature given by number or by its name in the editor."""
    if value in models():
        return value
    found = [ident for ident, name in models().items() if name == value]
    if len(found) != 1:
        close = [name for name in models().values() if isinstance(value, str) and set(value) & set(name)][:8]
        raise Problem(f'{label}：没有能写逻辑的造物 {value!r}' + (f"，相近的有 {'、'.join(close)}" if close else ''))
    return found[0]


def animation_of(asset, value, label):
    if type(value) is int:
        return whole(value, label, (asset - 20000000) % 10000 * 1000 + 1, 0x7fffffff)
    known = animations().get(asset, {})
    if value not in known:
        raise Problem(f'{label}：{models()[asset]} 没有叫 {value!r} 的动作' + (f"，可用 {'、'.join(known)}" if known else '，这个造物请写动作编号'))
    return known[value][0]


def native_path(data, op):
    """路径: points a creature walks through one after another."""
    keys(op, ('op', 'key', 'replaces', 'name', 'points'), ('name', 'points'), 'native_path')
    name, points = words(op['name'], '路径 name'), [space(p, f'路径的第 {n} 个点') for n, p in enumerate(listed(op['points'], '路径 points', 100), 1)]
    if len(points) < 2:
        raise Problem(f'路径 {name} 至少要两个点')
    _, root = container(data)
    held = vals(fields(unique(root, 32, default=b'')), 1)
    if 'replaces' in op and op['replaces'] not in {get(row, 1, 0) for row in held}:
        raise Problem('关卡里没有要改的那条路径')
    if any(config_name(row) == name and get(row, 1, 0) != op.get('replaces') for row in held):
        raise Problem(f'关卡里已经有叫 {name} 的路径')
    ident = op.get('replaces') or max((get(row, 1, 0) for row in held), default=FIRST_PATH - 1) + 1
    body = integer(1, ident)
    for n, point in enumerate(points):
        body += msg(3, integer(1, n + 1) + msg(2, encode_vector(point)) + msg(3) + (integer(501, n) if n else b''))
    record = (integer(1, ident) + msg(4, integer(1, 1) + msg(11, text(1, name))) + msg(4, integer(1, 54) + msg(64, msg(1, body + integer(501, 1))))
              + msg(5, integer(1, 1) + msg(11, msg(1) + msg(2) + msg(3, encode_vector([1, 1, 1])) + integer(501, 0xffffffff))))
    data = set_section(data, 32, put_config(unique(root, 32, default=b''), record))
    data = set_section(data, 6, append_library_entries(unique(root, 6, default=b''), 36, 4900, [ident], create=True))
    return data, {'path_id': ident, 'name': name, 'points': len(points), **({'key': op['key']} if 'key' in op else {})}


def patrols(root, spec, label):
    """巡逻模板: number 1 is the first in the list; a status graph walks one by its number."""
    out = b''
    for n, item in enumerate(listed(spec, label, 20), 1):
        where = f'{label}[{n}]'
        keys(item, ('path_id', 'pace', 'trip', 'arrive_m'), ('path_id',), where)
        path = next((row for row in vals(fields(unique(root, 32, default=b'')), 1) if get(row, 1, 0) == item['path_id']), None)
        if path is None:
            raise Problem(f'{where}：关卡里没有这条路径')
        pace, trip = item.get('pace', 'walk'), item.get('trip', 'once')
        if pace not in PACES or trip not in TRIPS:
            raise Problem(f"{where}：pace 写 {'、'.join(PACES)}，trip 写 {'、'.join(TRIPS)}")
        near = real(item.get('arrive_m', 1), where + '.arrive_m', 0, 100, above=True)
        points = [get(p, 1, 0) for p in vals(fields(get(get(typed_record(path, 4, 54), 64), 1)), 3)]
        walk = b''.join(msg(2, integer(1, p) + integer(2, PACES[pace]) + integer(3, 3700) + flt(4, near) + msg(6)) for p in points)
        out += msg(2, integer(1, n) + text(2, f'模板_{n}') + msg(3, integer(2, TRIPS[trip]) + integer(4, 1)) + msg(4, integer(1, item['path_id']) + walk))
    return out


def _keep_given(held, fresh):
    """FRESH with what the creature got besides its own description: variables, graphs and components."""
    blocks = lambda record: {(n, get(v, 1, 0)): raw for n, _, v, raw in fields(record) if n in (6, 7, 8)}
    given, made = blocks(held), blocks(fresh)
    made.update({at: raw for at, raw in given.items() if at not in made or at in ((8, 1), (8, 3))})
    head = b''.join(row[3] for row in fields(fresh) if row[0] < 6)
    return head + b''.join(raw for _, raw in sorted(made.items(), key=lambda row: row[0][0])) + b''.join(row[3] for row in fields(fresh) if row[0] > 8)


def native_creature(data, op):
    keys(op, ('op', 'key', 'replaces', 'name', 'creature', 'scale', 'health', 'attack', 'defence', 'decision_graph', 'skills', 'shared_cooldown_seconds',
              'senses', 'patrols'), ('name', 'creature', 'decision_graph'), 'native_creature')
    name = words(op['name'], '造物 name')
    where = f'造物 {name} 的 '
    asset = model_of(op['creature'], where + 'creature')
    _, root = container(data)
    section = unique(root, 4, default=b'')
    records = vals(fields(section), 1)
    if any(get(get(typed_record(row, 6, 1) or b'', 11, default=b''), 1, default=b'').decode('utf-8') == name
           and get(row, 1, 0) != op.get('replaces') for row in records):
        raise Problem(f'关卡里已经有叫 {name} 的元件')
    ident = max((get(row, 1, 0) for row in records if CREATURE_ID_START <= (get(row, 1, 0) or 0) <= CREATURE_ID_END), default=CREATURE_ID_START - 1) + 1
    while vi(ident) in data:
        ident += 1
    if 'replaces' in op:
        ident = op['replaces']
        if get(select_record(section, 1, ident, 'Creature template'), 2, 0) != asset:
            raise Problem(f'{where}creature 换了：换成另一种造物请新写一个')
    scale = real(op.get('scale', 1), where + 'scale', 0, 50, above=True)
    health, attack, defence = (real(op.get(key, default), where + key, 0, above=key == 'health')
                               for key, default in (('health', 100), ('attack', 10), ('defence', 0)))
    skills = b''
    for n, item in enumerate(listed(op['skills'], where + 'skills', 20) if 'skills' in op else (), 1):
        row = f'{where}skills[{n}]'
        keys(item, ('skill_id', 'cooldown_seconds', 'first_seconds'), ('skill_id',), row)
        record = config_record(unique(root, 15, default=b''), item['skill_id'], 28)
        model = get(get(get(get(typed_record(record, 4, 73), 78), 1), 2, default=b''), 1, 0)
        if model != asset - 20000000:
            raise Problem(f'{row}：技能 {config_name(record)} 的动作属于另一种造物')
        timing = b''
        for number, key, default in ((1, 'first_seconds', 0), (3, 'cooldown_seconds', 3)):
            value = item.get(key, default)
            low, high = (value if isinstance(value, list) and len(value) == 2 else (value, value))
            low, high = (real(v, f'{row}.{key}', 0, 3600) for v in (low, high))
            if low > high:
                raise Problem(f'{row}.{key} 写秒数，或 [最短, 最长]')
            timing += (flt(number, low) if low else b'') + (flt(number + 1, high) if high else b'')
        skills += msg(1, integer(1, n) + msg(2, integer(1, 1) + integer(2, item['skill_id'])) + msg(3, timing + integer(6, 1)) + text(12, f'技能_{n}'))
    skills += msg(2, flt(1, real(op.get('shared_cooldown_seconds', 1), where + 'shared_cooldown_seconds', 0, 3600)))
    senses = keys(op.get('senses', {}), ('notice_m', 'call_m', 'leave_m', 'leave_seconds', 'territory_m'), (), where + 'senses')
    near, call, later, home = (real(senses.get(k, d), f'{where}senses.{k}', 0, 1000) for k, d in
                               (('notice_m', 8), ('call_m', 0.01), ('leave_seconds', 3), ('territory_m', 50)))
    # A target further off than the distance of leaving combat is dropped the moment it is noticed.
    far = real(senses.get('leave_m', near + 6), where + 'senses.leave_m', near, 1000)
    mind = (integer(1, 1) + integer(2, 1) + text(3, '模板_1')
            + msg(4, msg(1, b'\0') + flt(2, near) + integer(3, 1) + flt(4, 10) + flt(5, call) + integer(7, 1) + integer(10, 1) + integer(11, 1) + integer(13, 1))
            + msg(5, flt(1, far) + integer(2, 1) + flt(3, later)) + msg(6, integer(1, 1) + flt(2, home) + flt(3, 10) + flt(6, .01)))
    known = body_table()['creatures'].get(str(asset), {})
    points = b''.join(msg(1, text(1, code) + msg(2) + msg(3) + text(502, label) + integer(504, 1) + text(505, bone))
                      for code, label, bone in known.get('points', body_table()['common']))
    held = msg(1, integer(1, known['held'][0]) + integer(2, known['held'][1])) if 'held' in known else b''
    fight = flt(1, health) + flt(2, attack) + (flt(3, defence) if defence else b'') + integer(5, 1) + msg(6, integer(2, NO_GROWTH))
    block = lambda field, kind, tag, body=b'': msg(field, integer(1, kind) + msg(tag, body))
    record = lambda kind, tag, body=b'': msg(8, integer(1, kind) + integer(2, 1) + msg(tag, body))
    shine = b''.join(msg(n, msg(5) + msg(6) + msg(8) + msg(10) + text(503, label) + integer(507, 13)) for n, label in ((9, '受击特效'), (10, '被击倒特效')))
    raw = (integer(1, ident) + integer(2, asset)
           + block(6, 1, 11, text(1, name)) + block(6, 13, 22, integer(4, 0xffffffff)) + block(6, 38, 48, flt(1, 1) + integer(2, 1)) + block(6, 40, 50)
           + block(6, 111, 93) + block(6, 61, 65) + block(6, 62, 66)
           + block(6, 80, 79, msg(1, integer(1, 1) + integer(2, select_graph(data, op['decision_graph'], 20007)['id']) + integer(501, 20007)))
           + block(6, 81, 80, msg(1, skills)) + block(6, 65, 70, msg(1, patrols(root, op['patrols'], where + 'patrols') if 'patrols' in op else b''))
           + block(6, 82, 81, msg(1, msg(1, mind)))
           + block(7, 1, 11, msg(1) + msg(2) + msg(3, encode_vector([scale] * 3)) + integer(501, 0xffffffff)) + block(7, 3, 13) + block(7, 4, 14, integer(1, 1))
           + block(7, 6, 16) + block(7, 7, 17, fight) + block(7, 11, 21, points) + block(7, 12, 22, integer(1, 1)) + block(7, 16, 26) + block(7, 17, 27)
           + block(7, 19, 29, integer(1, 1)) + block(7, 20, 30, integer(1, 1)) + block(7, 21, 31, held)
           + record(18, 28, shine) + record(1, 11) + record(3, 13) + record(6, 16) + record(14, 24) + record(26, 37)
           + integer(9, 4) + integer(10, 1))
    if 'replaces' in op:   # variables and graphs given to it since then stay on it
        held = select_record(section, 1, ident, 'Creature template')
        raw = _keep_given(held, raw)
    data = set_section(data, 4, put_config(section, raw))
    data = set_section(data, 6, append_library_entries(unique(root, 6, default=b''), 18, 2700, [ident], create=True))
    return data, {'template_id': ident, 'name': name, 'creature': models()[asset], 'asset_id': asset, **({'key': op['key']} if 'key' in op else {})}


def place_creatures(data, op):
    """Stand creatures in the scene from the start. A graph can also make them with 创建元件."""
    keys(op, ('op', 'instances'), ('instances',), 'place_creatures')
    _, root = container(data)
    section, templates, library = (unique(root, n, default=b'') for n in (5, 4, 6))
    used, placed = {get(row, 1, 0) for number in (4, 5) for row in vals(fields(unique(root, number, default=b'')), 1)}, []
    ident = max((i for i in used if i and CREATURE_ID_START <= i <= CREATURE_ID_END), default=CREATURE_ID_START - 1)
    for n, item in enumerate(listed(op['instances'], 'instances', 200), 1):
        where = f'instances[{n}]'
        if isinstance(item, dict) and 'replaces' in item:   # one that already stands there moves
            keys(item, ('key', 'replaces', 'name', 'template_id', 'position_m', 'rotation_deg', 'scale'), ('key', 'name', 'template_id'), where)
            target = select_record(section, 1, item['replaces'], 'Placed creature')
            if get(get(target, 2, default=b''), 1, 0) != item['template_id']:
                raise Problem(f'{where} 摆的是另一种造物，请新摆一个')
            moved = rename_transform_object(target, words(item['name'], where + '.name'), {k: item[k] for k in ('position_m', 'rotation_deg', 'scale') if k in item})
            section = put_config(section, moved)
            placed.append({'key': item['key'], 'name': item['name'], 'entity_id': item['replaces'], 'template_id': item['template_id']})
            continue
        keys(item, ('key', 'name', 'template_id', 'position_m', 'rotation_deg', 'scale'), ('key', 'name', 'template_id', 'position_m'), where)
        template = select_record(templates, 1, item['template_id'], 'Creature template')
        if get(template, 9, 0) != 4 or not CREATURE_ID_START <= item['template_id'] <= CREATURE_ID_END:
            raise Problem(f'{where} 的 template_id 须是造物')
        ident += 1
        while vi(ident) in data:
            ident += 1
        own = b''.join(msg(number - 1, body) for number, _, body, _ in fields(template) if number in (6, 7, 8))
        raw = (integer(1, ident) + msg(2, integer(1, item['template_id'])) + own + b''.join(msg(5, integer(1, k) + msg(t)) for k, t in ((19, 28), (52, 62)))
               + integer(8, get(template, 2, 0)))
        raw = b''.join(row[3] for row in sorted(fields(raw), key=lambda row: row[0]))
        raw = rename_transform_object(raw, words(item['name'], where + '.name'), {k: item[k] for k in ('position_m', 'rotation_deg', 'scale') if k in item})
        section += msg(1, raw)
        placed.append({'key': item['key'], 'name': item['name'], 'entity_id': ident, 'template_id': item['template_id']})
    data = set_section(data, 5, section)
    data = set_section(data, 6, append_library_entries(library, 3, 400, [row['entity_id'] for row in placed]))
    return data, {'instances': placed}


CREATURE_EDITS = {f.__name__: f for f in (native_path, native_creature, place_creatures)}

"""Scoped changes to difficulty, spawn, hit boxes and single-piece devices in a generated game.

Apply through the same native transaction as ordinary game updates. Compare what the
author changed with what is on screen now, down to each independently editable axis.
"""
from collections import defaultdict

from game_merge import UpdateRefused, _same, only_instance
from level_inventory import container, fields, unique, vals
from miliastra.native.core import get
from miliastra.native.hud import player_countdown
from miliastra.native.model_gia import model_id
from miliastra.native.scene import typed_record, vector
from miliastra.native.scene_edits import (
    decoration_links, describe_decoration, read_box_trigger, read_object_look, select_record,
)
from miliastra.native.scene_settings import inspect_settings


def timing_and_spawn(old, new, changes, blocked):
    if old.get('spawn') != new.get('spawn'):
        if 'existing' in old or 'spawn' not in new or any(
                isinstance(g.get('scene'), dict) and 'spawn' in g['scene'] for g in (old, new)):
            blocked.append('无法确认唯一的出生点，保留现有位置')
        else:
            changes['spawn'] = (old.get('spawn', {}), new['spawn'])

    def timer(game):
        return {k: v for k, v in game.get('players', {}).get('timer', {}).items() if k != 'on_end'}

    prior, after = timer(old), timer(new)
    if prior == after:
        return
    if not prior or not after or prior['name'] != after['name']:
        blocked.append('可以调整原有倒计时的时长，不能直接增删或改名')
        return
    labels = {l['name']: l.get('countdown') for l in old.get('ui', {}).get('labels', [])}
    for label in new.get('ui', {}).get('labels', []):
        if labels.get(label['name']) == prior['seconds'] and label.get('countdown') == prior['seconds']:
            blocked.append(f"限时已改为 {after['seconds']} 秒，但「{label['name']}」仍从 {prior['seconds']} 秒倒数")
    changes['timer'] = prior, after


def part_changes(key, old, new, old_scene, new_scene):
    """Edit named parts on an independent placement. Never infer a part from a similar shape."""
    if not all(isinstance(e, dict) and e.get('parts') for e in (old, new)):
        return None
    a, b = old['parts'], new['parts']
    if len(a) != len(b) or len(a) > 128:
        return None
    if any(old.get(k) != new.get(k) for k in old.keys() | new.keys() if k not in ('name', 'parts')):
        return None
    placements = [[o['key'] for o in scene.get('objects', []) if o.get('model') == key]
                  for scene in (old_scene, new_scene)]
    if len(placements[0]) != 1 or placements[0] != placements[1]:
        return None
    names = [p.get('name') for p in a]
    result = []
    for prior, after in zip(a, b):
        diff = {f for f in prior.keys() | after.keys() if prior.get(f) != after.get(f)}
        if not diff:
            continue
        if not diff <= {'position_m', 'scale', 'rotation_deg', 'color'}:
            return None
        if 'color' in diff and not ('color' in prior and 'color' in after):
            return None
        name = prior.get('name')
        if len(a) > 1 and (not name or names.count(name) != 1):
            return None
        result.append({'name': name, 'before': prior, 'after': after})
    if result:
        return {'key': placements[0][0], 'model': key, 'parts': result, 'count': len(a)}
    return None


def _vector_change(merge, key, label, old, actual, new):
    old, new = vector(old, label), vector(new, label)
    return [merge.field(key + '/' + axis, f'{label} {axis}', a, b, c, changed=a != c)
            for axis, a, b, c in zip('XYZ', old, actual, new)]


def point(data):
    from game_build import spawn_point

    points = [p for p in inspect_settings(container(data)[1])['points'] if p['spawn']]
    if len(points) != 1 or points[0]['point_id'] != spawn_point():
        raise UpdateRefused('当前出生点或分组已经改变，请按实际位置重新定位')
    return points[0]


def _parts(root, section, owner):
    record = select_record(unique(root, section), 1, owner, '机关')
    _, ids = decoration_links(record, section)
    results = {}
    index = defaultdict(list)
    for row in vals(fields(unique(root, 27)), section - 3):
        index[get(row, 1, 0)].append(row)
    for part_id in ids:
        matches = index[part_id]
        if len(matches) != 1:
            raise UpdateRefused('关卡里的零件没有唯一记录')
        part = describe_decoration(matches[0])
        if part['owner_id'] != owner:
            raise UpdateRefused('零件的实际归属已经改变')
        results[part_id] = part, get(get(matches[0], 12, default=b''), 1, 0)
    return results, record


def _part_ops(data, merge, ident, change):
    name = change['key']
    template, placed = only_instance(data, ident, change['model'], name)
    root = container(data)[1]
    masters, originals = _parts(root, 4, template)
    copies, instances = _parts(root, 5, placed)
    if (len(masters) != change['count'] or len(copies) != change['count'] or
            {parent for _, parent in copies.values()} != masters.keys()):
        raise UpdateRefused(f'「{name}」的零件数量或摆放关系已经改变')
    for edit in change['parts']:
        old, new = edit['before'], edit['after']
        targets = [(part, origin) for part, origin in masters.values()
                   if not edit['name'] or part['name'] == edit['name']]
        if len(targets) != 1:
            raise UpdateRefused(f"「{name}」里找不到唯一的「{edit['name']}」")
        original, _ = targets[0]
        copy = next(part for part, parent in copies.values() if parent == original['decoration_id'])
        if (copy['name'] != original['name'] or copy['model_id'] != original['model_id']
                or original['model_id'] != model_id(old, name)):
            raise UpdateRefused(f'「{name}」的造型或归属已变动，请重新读回实际零件')
        for section, owner, current, record in ((4, template, original, originals), (5, placed, copy, instances)):
            part = current['decoration_id']
            op = {'op': 'set_decoration', 'section': section, 'entity_id': owner, 'decoration_id': part}
            key = f'part/{section}/{part}/'
            label = name + ('原型' if section == 4 else '摆放') + '的' + current['name']
            for field, title, default in (('position_m', '位置', [0] * 3), ('scale', '尺寸', [1] * 3),
                                          ('rotation_deg', '朝向', [0] * 3)):
                if old.get(field) != new.get(field):
                    op[field] = _vector_change(merge, key + field, label + title, old.get(field, default),
                                               current[field], new.get(field, default))
            if old.get('color') != new.get('color'):
                if 'color' in read_object_look(record, 7 if section == 4 else 6):
                    raise UpdateRefused(f'「{name}」上另有覆盖色，需要按实际外观调整')
                op['color_rgb'] = merge.field(key + 'color', label + '颜色', old['color'].upper(), current['color_rgb'],
                                              new['color'].upper(), changed=True)
            yield op


def _box_op(data, merge, ident, change):
    name, old, new = change['key'], change['before'], change['after']
    template, placed = only_instance(data, ident, change['model'], name)
    root = container(data)[1]
    original, copy = (typed_record(select_record(unique(root, n), 1, owner, name), 12 - n, 5, strict=True)
                      for n, owner in ((4, template), (5, placed)))
    if not original or copy is not None and copy != original:
        raise UpdateRefused(f'「{name}」的感应范围已单独改变，先保留这次调整')
    offset, size = read_box_trigger(data, placed, 1)
    op = {'op': 'set_box_trigger', 'section': 4, 'entity_id': template}
    for field, actual, title in (('size_m', size, '大小'), ('offset_m', offset, '偏移')):
        op[field] = _vector_change(merge, f'box/{placed}/{field}', f'{name} 感应范围{title}',
                                   old.get(field, [0] * 3), actual, new.get(field, [0] * 3))
    return op


def adjusted_operations(data, merge, ident, changes):
    if 'spawn' in changes:
        old, new = changes['spawn']
        current = point(data)
        op = {'op': 'set_scene_point', 'point_id': current['point_id']}
        for field, label in (('position_m', '出发位置'), ('rotation_deg', '出发朝向')):
            if old.get(field) != new.get(field):
                op[field] = _vector_change(merge, 'spawn/' + field, label, old.get(field, [0] * 3),
                                           current[field], new.get(field, [0] * 3))
        yield op
    if 'timer' in changes:
        old, new = changes['timer']
        player = ident('template:player')
        actual = player_countdown(data, player, old['name'])[2]
        sec = merge.field('timer/' + old['name'], old['name'] + '时长（秒）', old['seconds'], actual,
                          new['seconds'], changed=True)
        yield {'op': 'set_player_countdown', 'player_template_id': player, 'name': old['name'], 'seconds': sec}
    for change in changes['parts']:
        yield from _part_ops(data, merge, ident, change)
    for change in changes['boxes']:
        yield _box_op(data, merge, ident, change)


def verify_adjustments(data, operations, changes, ident):
    parts = {}
    targets = {ident('template:' + change['model']): ident('entity:' + change['key']) for change in changes['boxes']}
    for op in operations:
        if op['op'] == 'set_box_trigger':
            offset, size = read_box_trigger(data, targets[op['entity_id']], 1)
            if (offset, size) != (op['offset_m'], op['size_m']):
                raise UpdateRefused('成品的实际感应范围没有同步')
        elif op['op'] == 'set_decoration':
            key = op['section'], op['entity_id']
            if key not in parts:
                parts[key] = _parts(container(data)[1], *key)[0]
            actual = parts[key].get(op['decoration_id'], ({},))[0]
            if any(actual.get(k) != op[k] for k in ('position_m', 'scale', 'rotation_deg', 'color_rgb', 'decoration_id')
                   if k in op):
                raise UpdateRefused('成品的部件外观与预期不符')
        elif op['op'] == 'set_scene_point':
            actual = point(data)
            if any(actual[k] != op[k] for k in ('position_m', 'rotation_deg') if k in op):
                raise UpdateRefused('成品的出发位置或朝向与预期不符')
        elif op['op'] == 'set_player_countdown':
            actual = player_countdown(data, op['player_template_id'], op['name'])[2]
            if not _same(actual, op['seconds']):
                raise UpdateRefused('成品倒计时与预期不符')

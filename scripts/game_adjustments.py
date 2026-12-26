"""Scoped changes to difficulty, spawn, hit boxes and single-piece devices in a generated game.

Apply through the same native transaction as ordinary game updates. Compare what the
author changed with what is on screen now, down to each independently editable axis.
"""
from game_merge import UpdateRefused, _same, only_instance
from level_inventory import container, unique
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


def single_part(key, old, new, old_scene, new_scene):
    """Only the element that game_build synthesized for this single object."""
    if not key.endswith('·物件') or not all(
            isinstance(e, dict) and len(e.get('parts', ())) == 1 for e in (old, new)):
        return None
    name = key.removesuffix('·物件')
    for scene in (old_scene, new_scene):
        if [obj['key'] for obj in scene.get('objects', []) if obj.get('model') == key] != [name]:
            return None
    a, b = old['parts'][0], new['parts'][0]
    diff = {f for f in a.keys() | b.keys() if a.get(f) != b.get(f)}
    if not diff <= {'scale', 'rotation_deg', 'color'} or 'color' in diff and not ('color' in a and 'color' in b):
        return None
    return {'key': name, 'model': key, 'before': a, 'after': b}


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


def _part(data, section, owner):
    root = container(data)[1]
    record = select_record(unique(root, section), 1, owner, '机关')
    _, ids = decoration_links(record, section)
    if len(ids) != 1:
        raise UpdateRefused('机关的零件数已改变，需保留其他零件')
    row = select_record(unique(root, 27), section - 3, ids[0], '机关零件')
    part = describe_decoration(row)
    if part['owner_id'] != owner:
        raise UpdateRefused('零件的实际归属已经改变')
    return part, get(get(row, 12, default=b''), 1, 0), record


def _part_ops(data, merge, ident, change):
    name, old, new = change['key'], change['before'], change['after']
    template, placed = only_instance(data, ident, change['model'], name)
    master = None
    for section, owner in ((4, template), (5, placed)):
        current, parent, record = _part(data, section, owner)
        if current['model_id'] != model_id(old, name) or section == 5 and parent != master:
            raise UpdateRefused(f'「{name}」的造型或归属已变动，不能套用原尺寸')
        master = current['decoration_id']
        op = {'op': 'set_decoration', 'section': section, 'entity_id': owner, 'decoration_id': master}
        key = f'part/{section}/{master}/'
        label = name + ('原型' if section == 4 else '摆放')
        for field, title, default in (('scale', '尺寸', [1] * 3), ('rotation_deg', '朝向', [0] * 3)):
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
    targets = {ident('template:' + change['model']): ident('entity:' + change['key']) for change in changes['boxes']}
    for op in operations:
        if op['op'] == 'set_box_trigger':
            offset, size = read_box_trigger(data, targets[op['entity_id']], 1)
            if (offset, size) != (op['offset_m'], op['size_m']):
                raise UpdateRefused('成品的实际感应范围没有同步')
        elif op['op'] == 'set_decoration':
            actual, _, _ = _part(data, op['section'], op['entity_id'])
            if any(actual[k] != op[k] for k in ('scale', 'rotation_deg', 'color_rgb', 'decoration_id') if k in op):
                raise UpdateRefused('成品的部件外观与预期不符')
        elif op['op'] == 'set_scene_point':
            actual = point(data)
            if any(actual[k] != op[k] for k in ('position_m', 'rotation_deg') if k in op):
                raise UpdateRefused('成品的出发位置或朝向与预期不符')
        elif op['op'] == 'set_player_countdown':
            actual = player_countdown(data, op['player_template_id'], op['name'])[2]
            if not _same(actual, op['seconds']):
                raise UpdateRefused('成品倒计时与预期不符')

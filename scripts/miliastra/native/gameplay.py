"""Native character, skill and player settings with format-specific field selection."""
import struct

from authoring_io import schema
from level_authoring import integer, msg, set_section, stream, text, vi
from level_inventory import container, fields, unique, vals
from miliastra.native.core import get, model, replace_message
from miliastra.native.scene import typed_record
from miliastra.native.scene_edits import one, patch_fields, select_record


def name_value(value):
    if not isinstance(value, str) or not value.strip() or '\0' in value:
        raise ValueError('Native record name must be nonempty text')
    return value


def int_range(value, label, minimum=1, maximum=0x7fffffff):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'{label} must be an integer in {minimum}..{maximum}')
    return value


def number(value, label, minimum=0):
    if type(value) not in (int, float) or not minimum <= value <= 3.4028234663852886e38:
        raise ValueError(f'{label} must be a finite float32 >= {minimum}')
    return struct.unpack('<f', struct.pack('<f', value))[0]


def config_records(section):
    return vals(fields(section), 1)


def config_record(section, ident, kind):
    row = select_record(section, 1, ident, 'Gameplay resource')
    if get(row, 2, 0) != kind:
        raise ValueError(f'Resource {ident} does not have native kind {kind}')
    return row


def config_name(row, carrier=4):
    block = typed_record(row, carrier, 1)
    return get(get(block or b'', 11, default=b''), 1, default=b'').decode('utf-8')


def next_config_id(section, anchor):
    existing = {get(row, 1, 0) for row in config_records(section)}
    return int_range(max((i for i in existing if i is not None and anchor < i < anchor + 0x400000),
                         default=anchor) + 1, 'Gameplay resource ID', anchor + 1, anchor + 0x3fffff)


def put_config(section, record):
    """The section with this record in the place of the one that has its ID, or at the end."""
    ident = get(record, 1, 0)
    rows = [(number, value, raw) for number, _, value, raw in fields(section)]
    if not any(number == 1 and get(value, 1, 0) == ident for number, value, _ in rows):
        return section + msg(1, record)
    return b''.join(msg(1, record) if number == 1 and get(value, 1, 0) == ident else raw for number, value, raw in rows)


def config_payload(row, block_type, payload_field, *, carrier=4):
    block = typed_record(row, carrier, block_type, strict=True)
    wrapper = get(block or b'', payload_field)
    payload = get(wrapper or b'', 1)
    if payload is None:
        raise ValueError(f'Expected gameplay block {block_type} with field {payload_field}/1')
    return block, wrapper, payload


def replace_payload(row, block_type, payload_field, updated, *, carrier=4):
    block, wrapper, payload = config_payload(row, block_type, payload_field, carrier=carrier)
    new_block = replace_message(block, payload_field, wrapper, replace_message(wrapper, 1, payload, updated))
    return replace_message(row, carrier, block, new_block)


def config_ref(ident):
    return integer(1, 1) + integer(2, ident)


def set_native_class(data, op):
    attrs = {'health': 1, 'attack': 2, 'defence': 3, 'stamina': 5}
    movement = {'jump': 3, 'sprint': 4, 'climb': 5, 'glide': 6}
    schema(op, ('op', 'class_id', 'attributes', 'movement', 'layout_id', 'camera_id'), ())
    _, root = container(data)
    section = unique(root, 15, default=b'')
    classes = [row for row in config_records(section) if get(row, 2, 0) == 4]
    original = config_record(section, op['class_id'], 4) if 'class_id' in op else one(classes, 'Character class')
    class_id = get(original, 1, 0)
    row, changed = original, {}
    for group, mapping, block_kind, tag, wire in (('attributes', attrs, 10, 18, 5),
                                                  ('movement', movement, 8, 16, 0)):
        values = op.get(group, {})
        schema(values, mapping, ())
        if not values:
            continue
        _, _, payload = config_payload(row, block_kind, tag)
        updates = {}
        for key, value in values.items():
            if wire == 5:
                value = number(value, key)
                if key == 'health' and value <= 0:
                    raise ValueError('Character class health must be positive')
            elif type(value) is not bool:
                raise ValueError(f'{key} must be boolean')
            updates[mapping[key]] = wire, value if wire == 5 else 1 if value else None
        observed = patch_fields(payload, updates)
        row = replace_payload(row, block_kind, tag, observed)
        changed[group] = {key: (struct.unpack('<f', get(observed, mapping[key], 5))[0] if wire == 5
                                else bool(get(observed, mapping[key], 0))) for key in values}
    for key, field in (('layout_id', 2), ('camera_id', 1)):
        if key not in op:
            continue
        ident = int_range(op[key], key)
        if key == 'layout_id':
            layouts = [r for r in vals(fields(unique(root, 9, default=b'')), 502)
                       if get(r, 501, 0) == ident and any(get(b, 502, 0) == 7 for b in vals(fields(r), 502))]
            one(layouts, 'Native HUD layout')
        else:
            select_record(unique(root, 18, default=b''), 1, ident, 'Native camera')
        _, _, payload = config_payload(row, 8, 16)
        row = replace_payload(row, 8, 16, patch_fields(payload, {field: (0, ident)}))
        changed[key] = ident
    if not changed:
        raise ValueError('Provide at least one class setting')
    return set_section(data, 15, replace_message(section, 1, original, row)), {'class_id': class_id, **changed}


def add_respawn_points(data, op):
    schema(op, ('op', 'player_template_id', 'points'), ('player_template_id', 'points'))
    if not isinstance(op['points'], list) or not op['points']:
        raise ValueError('Provide at least one respawn point')
    _, root = container(data)
    level = unique(root, 11)
    source = unique(root, 4)
    template = select_record(source or b'', 1, op['player_template_id'], 'Player template')
    if get(template, 2, 0) != 1000000 or get(level or b'', 4) is None:
        raise ValueError('Calibrated player template and level respawn list required')
    revive = typed_record(template, 6, 5, strict=True)
    settings = get(revive or b'', 14)
    if settings is None:
        raise ValueError('No native revive settings on this player template')
    listed = get(settings, 10, default=b'')
    respawns = get(level, 4)
    presets = get(level, 5, default=b'')
    existing = vals(fields(respawns), 1)
    used_ids = [get(r, 1, 0, 0) for r in existing]
    used_names = {get(r, 501, default=b'').decode('utf-8') for r in existing}
    used_points = {get(r, 2, 0) for r in existing}
    if len(used_ids) != len(set(used_ids)) or not set(stream(listed)).issubset(used_ids):
        raise ValueError('Existing respawn references are inconsistent')
    result = []
    for item in op['points']:
        schema(item, ('point_id', 'name', 'initially_active'), ('point_id', 'name'))
        name = name_value(item['name'])
        point = int_range(item['point_id'], 'Preset point ID')
        if name in used_names or point in used_points:
            raise ValueError('Respawn name and preset point must each be unique')
        select_record(presets, 1, point, 'Respawn preset point')
        active = item.get('initially_active', False)
        if type(active) is not bool:
            raise ValueError('initially_active must be boolean')
        ident = int_range(max(used_ids, default=0) + 1, 'Respawn ID')
        respawns += msg(1, integer(1, ident) + integer(2, point) + text(501, name))
        used_names.add(name)
        used_points.add(point)
        used_ids.append(ident)
        if active:
            listed += vi(ident)
        result.append({'respawn_id': ident, 'point_id': point, 'name': name, 'initially_active': active})
    new_revive = replace_message(revive, 14, settings, patch_fields(settings, {10: (2, listed or None)}))
    new_template = replace_message(template, 6, revive, new_revive)
    data = set_section(data, 4, replace_message(source, 1, template, new_template))
    return set_section(data, 11, patch_fields(level, {4: (2, respawns)})), {'respawn_points': result}


def set_native_player_group(data, op):
    schema(op, ('op', 'group_id', 'min_players', 'max_players'), ('min_players', 'max_players'))
    _, root = container(data)
    level = unique(root, 11, default=b'')
    groups = get(level, 6, default=b'')
    target = (select_record(groups, 1, op['group_id'], 'Player group') if 'group_id' in op
              else one(vals(fields(groups), 1), 'Player group'))
    slots = list(stream(get(target, 4, default=b'')))
    if not slots or len(set(slots)) != len(slots) or min(slots) < 1 or max(slots) > 16:
        raise ValueError('A calibrated player group with an explicit list of slots is required')
    upper = int_range(op['max_players'], 'Maximum players', 1, 16)
    lower = int_range(op['min_players'], 'Minimum players', 1, upper)
    # 3 is the least number of players, 4 the slots of the group (as many as the most), 501 says that the
    # number may vary, 502 is the most (twenty editor levels agree with their own player counts on this).
    slots = list(range(1, upper + 1))
    group = patch_fields(target, {3: (0, lower), 4: (2, b''.join(map(vi, slots))), 501: (0, 1 if lower < upper else None), 502: (0, upper)})
    payload = replace_message(groups, 1, target, group)
    return set_section(data, 11, replace_message(level, 6, groups, payload)), {
        'group_id': get(target, 1, 0), 'slots': slots, 'min_players': get(group, 3, 0), 'max_players': get(group, 502, 0)}


def set_native_revive(data,op):
    options={'fall_loss_percent':(2,5),'health_percent':(3,5),'lives':(6,0),'delay_seconds':(7,0),
             'automatic':(8,0),'show_screen':(9,0)}
    schema(op,('op','player_template_id',*options),('player_template_id',))
    _,root=container(data)
    section=unique(root,4,default=b'')
    target=select_record(section,1,op['player_template_id'],'Player template')
    record=typed_record(target,6,5,strict=True)
    existing=get(record or b'',14)
    if get(target,2,0)!=1000000 or existing is None:
        raise ValueError('Calibrated player revive settings required')
    fields_to_write,changes={},{}
    for name,(tag,wire) in options.items():
        if name not in op:continue
        value=op[name]
        if wire==5:
            value=number(value,name)
            if value>100:raise ValueError('Revive percentages must be between 0 and 100')
        elif name in ('automatic','show_screen'):
            if type(value)is not bool:raise ValueError(name+' must be boolean')
        else:
            value=int_range(value,name,0)
        fields_to_write[tag]=(wire,int(value) if type(value) is bool and value else value or None)
        changes[name]=value
    if not changes:raise ValueError('Provide at least one revive setting')
    edited=replace_message(record,14,existing,patch_fields(existing,fields_to_write))
    player=replace_message(target,6,record,edited)
    return set_section(data,4,replace_message(section,1,target,player)),{
        'player_template_id':op['player_template_id'],'changes':changes}


def select_graph(data, selection, category):
    graphs = model(data)['graphs']
    matches = [g for g in graphs if (g['name'] if isinstance(selection, str) else g['id']) == selection
               and get(get(g['raw'], 1), 2, 0) == category]
    return one(matches, 'Graph for category ' + str(category))


def set_native_faction_relations(data, op):
    schema(op, ('op', 'faction_id', 'hostile_to'), ('faction_id', 'hostile_to'))
    _, root = container(data)
    level = unique(root, 11, default=b'')
    factions = get(level, 2, default=b'')
    records = vals(fields(factions), 1)
    target_id = int_range(op['faction_id'], 'Faction ID')
    target = one((r for r in records if get(r, 2, 0) == target_id), 'Faction')
    others = [get(r, 2, 0) for r in records if r != target]
    hostile = op['hostile_to']
    if (not isinstance(hostile, list) or len(others) != len(set(others))
            or any(type(i) is not int or i not in others for i in hostile) or len(hostile) != len(set(hostile))):
        raise ValueError('Hostile factions must be unique existing faction IDs other than the source')
    friendly = sorted(set(others) - set(hostile))
    members = {12: friendly, 13: sorted(hostile)}
    edited = patch_fields(target, {n: (2, b''.join(vi(i) for i in ids) or None) for n,ids in members.items()})
    updated = replace_message(factions, 1, target, edited)
    return set_section(data, 11, replace_message(level, 2, factions, updated)), {
        'faction_id': target_id, 'friendly_to': friendly, 'hostile_to': sorted(hostile)}


GAMEPLAY_EDITS = {f.__name__: f for f in (set_native_class, add_respawn_points, set_native_player_group,
                                         set_native_faction_relations, set_native_revive)}

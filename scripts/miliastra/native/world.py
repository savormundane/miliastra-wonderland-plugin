"""Software view of calibrated placed whiteboxes. Read only the final GIL, never the source layout."""
from collections import Counter

from level_inventory import container, fields, vals
from miliastra.native.core import get
from miliastra.native.model_gia import apply_host_scale
from miliastra.native.scene import spatial_objects, typed_record
from miliastra.native.scene_edits import WHITEBOX, read_object_look


def _indexed(root, section, number):
    items = [record for group in vals(root, section) for record in vals(fields(group), number)]
    counts = Counter(get(item, 1, 0) for item in items)
    return {ident: item for item in items if counts[ident := get(item, 1, 0)] == 1}


def _look(record, carrier):
    result = read_object_look(record, carrier)
    hit = typed_record(record, carrier, 5, strict=True)
    if hit is not None:
        switches = get(hit, 15, default=b'')
        result['solid'] = all(get(switches, i, 0) == 1 for i in (1, 2))
    return result


def read_world(data, objects=None):
    """Return host transforms with owner-local parts. Skip unsupported models rather than inventing geometry."""
    header, root = container(data)
    if objects is None:
        objects = spatial_objects(header, root)
    placements = _indexed(root, 5, 1)
    decorations = _indexed(root, 27, 2)
    result = {}
    for (kind, ident), obj in objects.items():
        if kind != 'entity' or obj['transform']['space'] != 'world' or ident not in placements:
            continue
        model = obj['model']['id']
        try:
            host = _look(placements[ident], 6)
            parts = []
            for part in obj.get('decorations', ()):
                if part['model']['id'] in WHITEBOX and part['id'] in decorations:
                    parts.append({'id': part['id'], 'template_id': part['model']['id'], 'name': part['name'],
                                  **part['transform'], **_look(decorations[part['id']], 5)})
        except (ValueError, OverflowError):
            continue
        if model in WHITEBOX:
            parts.append({'id': None, 'template_id': model, 'name': obj['name'], 'position_m': [0, 0, 0],
                          'rotation_deg': [0, 0, 0], 'scale': [1, 1, 1]})
        if parts:
            result[ident] = {'transform': obj['transform'], 'name': obj['name'], 'look': host, 'parts': parts}
    return result


def world_parts(world, *, transforms=None, hidden=()):
    """Apply placements to geometry; caller may provide observed visibility and motion for a sampled frame."""
    from model_preview import _rotate, compose

    result = []
    for ident, owner in world.items():
        if ident in hidden:
            continue
        pose = {**owner['transform'], **(transforms or {}).get(ident, {})}
        look = owner['look']
        for part in apply_host_scale(owner['parts'], pose['scale']):
            offset = _rotate(part['position_m'], pose['rotation_deg'])
            item = {'entity_id': ident, 'part_id': part['id'], 'template_id': part['template_id'],
                    'position_m': [p + d for p, d in zip(pose['position_m'], offset)],
                    'rotation_deg': compose(pose['rotation_deg'], part['rotation_deg']), 'scale': part['scale'],
                    'solid': False if look.get('solid') is False else part.get('solid', look.get('solid'))}
            tint = look if 'color' in look else part
            if 'color' in tint:
                item['colour'] = {'rgb': int(tint['color'][1:], 16), 'opacity': tint.get('opacity', 100),
                                  'blend': tint.get('blend', 'cover')}
            result.append(item)
    return result

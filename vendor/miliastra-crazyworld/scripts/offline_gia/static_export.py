"""Independent static native entities for scenery; no dynamic wrapper/decorations.

Field mapping and the unmodified ordinary-entity template come from GPL-3.0
Miliastra-Tools commit 44db6abd01ac80d135ad3c06b3ea388e879b5b69,
miliastra_core/export/builder.py and Template/GPT2Gia_entities.gia.
The template contains primitive entities. For another native model, its three
known template-ID references and companion flag are replaced; unknown fields
are preserved. This does not establish each model's official entity defaults.
Binary checks do not measure in-game load or establish native acceptance.
"""
import copy
import hashlib
import math
import struct
import sys
from pathlib import Path

if __package__:
    from .prefab_id import HOST_PREFAB_ID, is_prefab_id
else:
    from prefab_id import HOST_PREFAB_ID, is_prefab_id


ROOT = Path(__file__).resolve().parent / 'vendor_sources'
sys.path.insert(0, str(ROOT / 'vendor' / 'format_support'))
from format_core.protobuf import wire as w

ENTITY_DOMAIN = 0x40400000
DOMAIN_MASK = 0xfff00000
LOW_MASK = 0xfffff
TEMPLATE = ROOT / 'vendor/format_support/Template/entity_template.gia'
TEMPLATE_SHA256 = '0f16b5f34764888810ea002b5eaf4efa3be4f446308a7d6ff39e5bb4fcc6baa1'
SOURCE_COMMIT = '44db6abd01ac80d135ad3c06b3ea388e879b5b69'


def _message(parent, number):
    raw = w.first_bytes(parent, number)
    if raw is None:
        raise ValueError(f'普通实体模板缺少消息字段 {number}')
    return w.parse_fields(raw)


def _typed_slot(core, field, kind, payload):
    matches = []
    for index, item in enumerate(core):
        if item.number == field and item.wire_type == 2:
            fields = w.parse_fields(item.value)
            if w.first_varint(fields, 1) == kind:
                matches.append((index, fields))
    if len(matches) != 1:
        raise ValueError(f'普通实体模板组件不唯一：{field}/{kind}')
    index, fields = matches[0]
    return index, fields, _message(fields, payload)


def _change_slot(core, field, kind, payload, update):
    index, fields, data = _typed_slot(core, field, kind, payload)
    update(data)
    w.set_bytes(fields, payload, w.rebuild_message(data))
    core[index] = core[index].with_value(w.rebuild_message(fields))


def _vector(parent, number, values):
    w.set_bytes(parent, number, w.rebuild_message([
        w.fixed32_field(index, value) for index, value in enumerate(values, 1)]))


def _create_asset(template, obj, ident, name):
    asset = copy.deepcopy(template)
    meta = _message(asset, 1)
    w.set_varint(meta, 4, ident)
    w.set_bytes(asset, 1, w.rebuild_message(meta))
    w.set_bytes(asset, 3, name.encode('utf-8'))
    entity = _message(asset, 12)
    w.set_varint(entity, 2, obj['shell_id'])
    w.set_varint(entity, 3, obj['variant'])
    core = _message(entity, 1)
    tid = obj['template_id']
    w.set_varint(core, 1, ident)
    reference = _message(core, 2)
    w.set_varint(reference, 1, tid)
    w.set_varint(reference, 2, 1)
    w.set_bytes(core, 2, w.rebuild_message(reference))
    w.set_varint(core, 8, tid)
    w.set_varint(entity, 4, tid)

    def naming(data):
        w.set_bytes(data, 1, name.encode('utf-8'))
        w.set_varint(data, 2, 1)
    _change_slot(core, 5, 1, 11, naming)

    def transform(data):
        for index, key in enumerate(('position', 'rotation', 'scale'), 1):
            _vector(data, index, obj[key])
        w.set_varint(data, 501, 0xffffffff)
    _change_slot(core, 6, 1, 11, transform)
    _change_slot(core, 6, 4, 14, lambda data: w.set_varint(data, 1, 1))

    def collider(data):
        # False is proto3's absent scalar, matching the upstream builder.
        data[:] = [field for field in data if field.number not in (1, 2)]
        if obj.get('collision', True):
            w.set_varint(data, 1, 1)
        if obj.get('climb', False):
            w.set_varint(data, 2, 1)
    _change_slot(core, 6, 5, 15, collider)

    def model_display(data):
        data[:] = [field for field in data if field.number not in (1, 3, 4, 5, 6, 9)]
    _change_slot(core, 6, 22, 32, model_display)
    _change_slot(core, 6, 12, 22,
                 lambda data: data.__setitem__(slice(None), [w.varint_field(501, 1)]))
    _change_slot(core, 6, 20, 30, lambda data: data.clear())
    if any(field.number == 2 for field in asset):
        raise ValueError('普通实体模板不应含有父子依赖')
    if _typed_slot(core, 5, 40, 50)[2]:
        raise ValueError('普通实体模板不应含有装饰物列表')
    w.set_bytes(entity, 1, w.rebuild_message(core))
    w.set_bytes(asset, 12, w.rebuild_message(entity))
    return w.rebuild_message(asset)


# Deliberately separate wire decoder: validation never calls the encoder reader.
def _decode_varint(data, position):
    value = shift = 0
    while position < len(data) and shift < 70:
        byte = data[position]
        position += 1
        value |= (byte & 127) << shift
        if byte < 128:
            if value > 0xffffffffffffffff:
                raise ValueError('GIA varint 超出 uint64')
            return value, position
        shift += 7
    raise ValueError('GIA varint 无效或被截断')


def _decode(data):
    fields = []
    position = 0
    while position < len(data):
        key, position = _decode_varint(data, position)
        number, wire = key >> 3, key & 7
        if not 0 < number < (1 << 29):
            raise ValueError('GIA protobuf 字段编号无效')
        if wire == 0:
            value, position = _decode_varint(data, position)
        elif wire == 2:
            size, position = _decode_varint(data, position)
            value = data[position:position + size]
            if len(value) != size:
                raise ValueError('GIA 消息被截断')
            position += size
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            value = data[position:position + size]
            if len(value) != size:
                raise ValueError('GIA 固定长度字段被截断')
            position += size
        else:
            raise ValueError(f'不支持的 GIA wire type {wire}')
        fields.append((number, wire, value))
    return fields


def _single(fields, number, wire, default=None):
    matches = [value for n, t, value in fields if n == number and t == wire]
    if len(matches) > 1:
        raise ValueError(f'GIA 标量字段重复：{number}')
    return matches[0] if matches else default


def _nested(fields, number):
    raw = _single(fields, number, 2)
    if raw is None:
        raise ValueError(f'GIA 缺少必要消息：{number}')
    return _decode(raw)


def _slot(core, field, kind, payload):
    matches = []
    for number, wire, value in core:
        if number == field and wire == 2:
            parsed = _decode(value)
            if _single(parsed, 1, 0) == kind:
                matches.append(_nested(parsed, payload))
    if len(matches) != 1:
        raise ValueError(f'GIA 缺少或重复组件：{field}/{kind}')
    return matches[0]


def _container(blob):
    if len(blob) < 24:
        raise ValueError('GIA 文件过短')
    if struct.unpack('>5I', blob[:20]) != (len(blob) - 4, 1, 0x326, 3, len(blob) - 24):
        raise ValueError('GIA 文件头或长度错误')
    if blob[-4:] != bytes.fromhex('00000679'):
        raise ValueError('GIA 文件尾标记错误')
    return _decode(blob[20:-4])


def check_static_gia(blob, expected_entities=None, *, match_ids=False):
    """Independently decode static world-space entities and compare fields."""
    collection = _container(blob)
    if any(n == 2 for n, _, _ in collection):
        raise ValueError('Static export cannot contain decoration assets')
    assets = [_decode(v) for n, t, v in collection if n == 1 and t == 2]
    if not assets:
        raise ValueError('Static export cannot be empty')
    errors = []
    expected_by_id = {}
    if expected_entities is not None and len(expected_entities) != len(assets):
        errors.append('Static entity count mismatch')
    if expected_entities is not None:
        expected_by_id = {entity['entity_id']: entity for entity in expected_entities}
        if len(expected_by_id) != len(expected_entities):
            errors.append('Duplicate entity_id found in comparison input')
    seen = set()
    max_errors = {'position': 0.0, 'rotation': 0.0, 'scale': 0.0}
    colored = material = 0
    for index, asset in enumerate(assets):
        if _single(asset, 5, 0) != 3 or any(n == 2 for n, _, _ in asset):
            raise ValueError('Static entity contains a parent dependency or has wrong type')
        ident = _single(_nested(asset, 1), 4, 0)
        if not isinstance(ident, int) or ident in seen or ident & DOMAIN_MASK != ENTITY_DOMAIN or not ident & LOW_MASK:
            raise ValueError('Invalid or duplicate static entity ID')
        seen.add(ident)
        entity = _nested(asset, 12)
        core = _nested(entity, 1)
        reference = _nested(core, 2)
        tid = _single(entity, 4, 0)
        if not is_prefab_id(tid) or tid == HOST_PREFAB_ID:
            raise ValueError('Invalid prefab ID or empty-model host in static export')
        if (_single(core, 1, 0) != ident or _single(reference, 1, 0) != tid
                or _single(core, 8, 0) != tid or _single(reference, 2, 0) != 1):
            raise ValueError('Entity ID or native prefab references do not match')
        naming = _slot(core, 5, 1, 11)
        name_bytes = _single(asset, 3, 2)
        if not name_bytes or _single(naming, 1, 2) != name_bytes or _single(naming, 2, 0) != 1:
            raise ValueError('Entity name or static flag invalid')
        name = name_bytes.decode('utf-8')
        if _slot(core, 5, 40, 50):
            raise ValueError('Static entity has decoration references')
        if _single(_slot(core, 6, 4, 14), 1, 0) != 1:
            raise ValueError('Static entity initial creation not enabled')
        collider = _slot(core, 6, 5, 15)
        collision_bits = [_single(collider, key, 0, 0) for key in (1, 2)]
        if any(bit not in (0, 1) for bit in collision_bits):
            raise ValueError('Invalid collision or climb flag')
        collision = {'is_active': bool(collision_bits[0]), 'penetrable': bool(collision_bits[1])}
        if _single(_slot(core, 6, 8, 18), 1, 0, 0) != 1:
            raise ValueError('Static entity is not visible')
        if _slot(core, 6, 12, 22) != [(501, 0, 1)] or _slot(core, 6, 20, 30):
            raise ValueError('Unexpected range behavior in static entity')
        appearance = _slot(core, 6, 22, 32)
        enabled = bool(_single(appearance, 1, 0, 0))
        material_enabled = bool(_single(appearance, 7, 0, 0))
        colored += enabled
        material += material_enabled
        actual_app = {
            'custom_color_enabled': enabled,
            'override_decor_color': bool(_single(appearance, 2, 0, 0)),
            'color_argb': _single(appearance, 3, 0),
            'opacity': struct.unpack('<f', _single(appearance, 4, 5, struct.pack('<f', 100)))[0],
            'color_rgb': _single(appearance, 5, 0),
            'blend_mode': _single(appearance, 6, 0),
            'custom_material_enabled': material_enabled,
            'override_decor_material': bool(_single(appearance, 8, 0, 0)),
            'fill_material': _single(appearance, 9, 0),
        }
        if enabled and not 0 <= actual_app['opacity'] <= 100:
            raise ValueError('Opacity must be between 0 and 100')
        transform = _slot(core, 6, 1, 11)
        if _single(transform, 501, 0) != 0xffffffff:
            raise ValueError('Static transform marker invalid')
        coords = {}
        for number, key in enumerate(('position', 'rotation', 'scale'), 1):
            value = _nested(transform, number)
            coords[key] = {axis: struct.unpack('<f', _single(value, n, 5, bytes(4)))[0]
                           for n, axis in enumerate('xyz', 1)}
            if any(not math.isfinite(v) for v in coords[key].values()):
                raise ValueError('Non-finite transform')
        if min(coords['scale'].values()) <= 0:
            raise ValueError('Non-positive scale')
        if expected_entities is None:
            continue
        if match_ids:
            expected = expected_by_id.get(ident)
            if expected is None:
                errors.append(f'Static entity ID {ident} missing from comparison input')
                continue
        else:
            if index >= len(expected_entities):
                continue
            expected = expected_entities[index]
        if (expected.get('gia_parent_id') is not None or not expected['unit']['is_static']
                or not expected['visibility']['model_visible'] or expected['display']['display_type'] != 0):
            errors.append(f'Entity {index + 1} contains unsupported source semantics')
        for label, actual, wanted in (
            ('prefab', tid, expected['prefab_id']),
            ('name', name, expected['name']), ('shell', _single(entity, 2, 0, 1402), expected['shell_id']),
            ('variant', _single(entity, 3, 0, 0), expected['variant']),
            ('collision', collision, expected['collision'])):
            if actual != wanted:
                errors.append(f'Entity {index + 1} {label} mismatch')
        exp_app = expected['appearance']
        for key in ('custom_color_enabled', 'override_decor_color', 'custom_material_enabled', 'override_decor_material'):
            if bool(actual_app[key]) != bool(exp_app[key]):
                errors.append(f'Entity {index + 1} appearance.{key} mismatch')
        if enabled:
            for key in ('color_argb', 'color_rgb', 'blend_mode'):
                if actual_app[key] != exp_app[key]:
                    errors.append(f'Entity {index + 1} appearance.{key} mismatch')
            if not math.isclose(actual_app['opacity'], exp_app['opacity'], abs_tol=1e-3):
                errors.append(f'Entity {index + 1} opacity mismatch')
        if material_enabled and actual_app['fill_material'] != exp_app['fill_material']:
            errors.append(f'Entity {index + 1} material mismatch')
        for key in coords:
            for axis in 'xyz':
                error = abs(coords[key][axis] - expected[key][axis])
                max_errors[key] = max(max_errors[key], error)
                if error > max(1e-4, abs(expected[key][axis]) * 2e-7):
                    errors.append(f'Entity {index + 1} {key}.{axis} mismatch')
    return {
        'passed': not errors, 'errors': errors[:20], 'compared_input': expected_entities is not None,
        'entity_count': len(assets),
        'primary_count': len(assets), 'decoration_count': 0,
        'colored_count': colored, 'material_count': material,
        'max_pos_err': max_errors['position'], 'max_rot_err': max_errors['rotation'],
        'max_scl_err': max_errors['scale'],
        'container': {'file_size': len(blob), 'sha256': hashlib.sha256(blob).hexdigest()},
    }


def build(entities, output, *, overwrite=False, source_name=None):
    """Export normalized, unparented native-space entities as ordinary static assets.

    The returned expected_entities contain remapped native entity IDs and can be
    used with check_static_gia. Unsupported hierarchy and non-static behavior
    are rejected instead of silently flattened or discarded.
    """
    from grouped_export import edit_appearance

    if not entities or len(entities) > LOW_MASK:
        raise ValueError('Static export requires 1..1048575 entities')
    template_blob = TEMPLATE.read_bytes()
    if hashlib.sha256(template_blob).hexdigest() != TEMPLATE_SHA256:
        raise ValueError('Ordinary entity template SHA256 differs from pinned source')
    _container(template_blob)
    collection = w.parse_fields(template_blob[20:-4])
    templates = {}
    for field in collection:
        if field.number == 1 and field.wire_type == 2:
            asset = w.parse_fields(field.value)
            templates.setdefault(w.first_varint(_message(asset, 12), 4), asset)
    if 10009001 not in templates:
        raise ValueError('Ordinary entity template missing base primitive')
    assets, expected, mapping = [], [], []
    original_ids = set()
    for index, ent in enumerate(entities, 1):
        original_id = ent['entity_id']
        if original_id in original_ids:
            raise ValueError('Duplicate source entity ID')
        original_ids.add(original_id)
        if ent.get('gia_parent_id') is not None:
            raise ValueError('Parented entities require explicit, verified hierarchy flattening')
        if ent['prefab_id'] == HOST_PREFAB_ID:
            raise ValueError('Empty-model hosts are not supported by independent static export')
        if not is_prefab_id(ent['prefab_id']):
            raise ValueError('Static entity requires a valid native prefab ID')
        if not ent['unit']['is_static']:
            raise ValueError('Dynamic entities cannot be converted to static without semantic loss')
        if not ent['visibility']['model_visible']:
            raise ValueError('Hidden entities are not supported by static export')
        if ent['display']['display_type'] != 0:
            raise ValueError('Non-default out-of-range display not supported by static export')
        if not ent['name']:
            raise ValueError('Static entity needs a name')
        for key in ('position', 'rotation', 'scale'):
            if any(not math.isfinite(float(ent[key][axis])) for axis in 'xyz'):
                raise ValueError(f'Non-finite {key}')
        if min(ent['scale'].values()) <= 0:
            raise ValueError('Static entity scale must be positive')
        app = ent['appearance']
        if not 0 <= float(app['opacity']) <= 100:
            raise ValueError('Opacity must be between 0 and 100')
        ident = ENTITY_DOMAIN + index
        obj = {'template_id': ent['prefab_id'],
               'shell_id': ent['shell_id'], 'variant': ent['variant'],
               'collision': ent['collision']['is_active'], 'climb': ent['collision']['penetrable'],
               **{key: [ent[key][axis] for axis in 'xyz'] for key in ('position', 'rotation', 'scale')}}
        template = templates.get(ent['prefab_id'], templates[10009001])
        raw_asset = _create_asset(template, obj, ident, ent['name'])
        raw_asset = edit_appearance(raw_asset, True, app)
        assets.append(w.len_field(1, raw_asset))
        target = copy.deepcopy(ent)
        target['entity_id'] = ident
        expected.append(target)
        mapping.append({'source_id': original_id, 'gia_id': ident, 'kind': 'static_entity'})
    output = Path(output)
    rest = [field for field in collection if field.number not in (1, 2, 3)]
    rest.append(w.len_field(3, (source_name or 'generated\\' + output.name).encode('utf-8')))
    payload = w.rebuild_message(assets + rest)
    blob = struct.pack('>5I', len(payload) + 20, 1, 0x326, 3, len(payload)) + payload + template_blob[-4:]
    # Compare source fields in order, then verify remapped IDs on the saved file.
    verification = check_static_gia(blob, entities)
    if not verification['passed']:
        raise ValueError('Static export readback failed: ' + '; '.join(verification['errors']))
    if output.exists() and not overwrite:
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(blob)
    verification = check_static_gia(output.read_bytes(), expected, match_ids=True)
    if not verification['passed']:
        raise ValueError('Saved static export readback failed: ' + '; '.join(verification['errors']))
    return {'expected_entities': expected, 'mapping': mapping, 'verification': verification,
            'entity_count': len(expected), 'parent_count': 0, 'decoration_count': 0}



"""Whitebox models as element (元件) GIA: one empty-model host per element, up to 999 decorations.

Each decoration is a whitebox shape or a native model with its own local
transform, colour, opacity and collision. Several elements can share one file,
as an asset pack exported from the editor does.

The record layout mirrors element GIA files exported by the editor itself
(public samples in Interverse/miliastra-3d-model-to-gia, commit 29932424,
reference-samples/), the colour record of genshin-miliastra-mcp (MIT,
src/scene/shapes.mjs) and the decoration notes of the GPL-3.0
miliastra-crazyworld-3d-modeling exporter. This module is written for the
plugin; editor import and in-game appearance are not checked here.
"""
import math
import struct

from level_authoring import flt, integer, msg, pack, text
from level_inventory import STATIC_GIA_HEADER, container, fields, unique, vals

HOST = 10005018
MAX_PARTS = 999
ELEMENT_START = 0x40400001
ELEMENT_END = 0x404FFFFF
DECORATION_START = 0x40000001
DECORATION_END = 0x400FFFFF
OPAQUE = 100.0
BLEND = {'cover': 6700, 'multiply': 6701}
SHAPES = {
    'cube': 10009001, 'box': 10009001, '长方体': 10009001,
    'sphere': 10009002, '球体': 10009002,
    'plane': 10009003, '平面': 10009003,
    'prism': 10009004, '三棱柱': 10009004,
    'pentagonal_prism': 10009005, '五棱柱': 10009005,
    'pyramid': 10009006, '三棱锥': 10009006,
    'pentagonal_pyramid': 10009007, '五棱锥': 10009007,
    'cylinder': 10009008, '圆柱': 10009008,
    'cone': 10009009, '圆锥': 10009009,
}
ELEMENT_KEYS = ('key', 'name', 'parts')
PART_KEYS = ('name', 'template_id', 'shape', 'position_m', 'rotation_deg', 'scale',
             'color', 'opacity', 'blend', 'solid')


def _vector(value, label, default, positive=False):
    value = default if value is None else value
    if (not isinstance(value, (list, tuple)) or len(value) != 3
            or any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1e6 for v in value)):
        raise ValueError(label + ' 需要三个有限数值')
    value = [struct.unpack('<f', struct.pack('<f', float(v)))[0] for v in value]
    if positive and min(value) <= 0:
        raise ValueError(label + ' 的缩放必须为正')
    return value


def colour_record(item, label):
    """Normalize color / opacity / blend into {rgb, opacity, blend}, or None for the model's own colour."""
    raw = item.get('color')
    for key in ('opacity', 'blend'):
        if key in item and raw is None:
            raise ValueError(label + f'：{key} 需要和 color 一起写')
    if raw is None:
        return None
    rgb = None
    if isinstance(raw, str) and len(raw.strip().lstrip('#')) == 6:
        try:
            rgb = int(raw.strip().lstrip('#'), 16)
        except ValueError:
            rgb = None
    elif isinstance(raw, (list, tuple)) and len(raw) == 3 and all(type(c) is int and 0 <= c <= 255 for c in raw):
        rgb = (raw[0] << 16) | (raw[1] << 8) | raw[2]
    if rgb is None:
        raise ValueError(label + '：color 写成 "#RRGGBB" 或 [R,G,B]')
    opacity = item.get('opacity', OPAQUE)
    if type(opacity) not in (int, float) or not 0 <= opacity <= 100:
        raise ValueError(label + '：opacity 为 0–100 的百分比')
    blend = item.get('blend', 'cover')
    if blend not in BLEND:
        raise ValueError(label + '：blend 为 cover 或 multiply')
    return {'rgb': rgb, 'opacity': float(math.floor(opacity)), 'blend': blend}


def model_id(item, label):
    has_shape, has_template = 'shape' in item, 'template_id' in item
    if has_shape == has_template:
        raise ValueError(label + '：shape 和 template_id 二选一')
    if has_shape:
        if item['shape'] not in SHAPES:
            raise ValueError(label + '：未知白盒形状 ' + repr(item['shape']))
        return SHAPES[item['shape']]
    ident = item['template_id']
    if type(ident) is not int or not 0 < ident <= 0xffffffff:
        raise ValueError(label + '：template_id 需为正整数')
    return ident


def _name(value, label):
    if not isinstance(value, str) or not value.strip() or '\0' in value or len(value) > 60:
        raise ValueError(label + '：名称需为 1–60 字的非空文字')
    return value


def _solid(item, label):
    value = item.get('solid', True)
    if type(value) is not bool:
        raise ValueError(label + '：solid 为 true 或 false')
    return value


def _unknown(item, keys, label):
    if not isinstance(item, dict):
        raise ValueError(label + ' 需为对象')
    extra = set(item) - set(keys)
    if extra:
        raise ValueError(label + ' 含未知字段：' + ', '.join(sorted(extra)))


def normalize(spec):
    """Validate a schema 1 model spec: one element (parts) or several (elements)."""
    _unknown(spec, ('schema', 'name', 'elements', 'parts'), '模型配置')
    if spec.get('schema') != 1:
        raise ValueError('模型配置需要 "schema": 1')
    if ('elements' in spec) == ('parts' in spec):
        raise ValueError('模型配置写 parts（一个元件的零件）或 elements（多个元件），二选一')
    if 'parts' in spec:
        raw_elements = [{'key': 'model', 'name': spec.get('name', '白盒模型'), 'parts': spec['parts']}]
    else:
        raw_elements = spec['elements']
    if not isinstance(raw_elements, list) or not raw_elements:
        raise ValueError('elements 需为非空列表')
    if len(raw_elements) > ELEMENT_END - ELEMENT_START + 1:
        raise ValueError('元件数超过编号范围')
    elements, keys, decoration = [], set(), DECORATION_START
    for index, raw in enumerate(raw_elements):
        label = f'elements[{index}]'
        _unknown(raw, ELEMENT_KEYS, label)
        key = raw.get('key', f'element-{index + 1}')
        if not isinstance(key, str) or not key.strip() or key in keys:
            raise ValueError(label + '：key 需唯一')
        keys.add(key)
        parts = raw.get('parts')
        if not isinstance(parts, list) or not 1 <= len(parts) <= MAX_PARTS:
            raise ValueError(label + f'：parts 需为 1–{MAX_PARTS} 个零件，更多零件请拆成多个元件')
        element = {'key': key, 'record_id': ELEMENT_START + index,
                   'name': _name(raw.get('name', key), label), 'parts': []}
        for number, part in enumerate(parts):
            plabel = f'{label}.parts[{number}]'
            _unknown(part, PART_KEYS, plabel)
            if decoration > DECORATION_END:
                raise ValueError('装饰物数超过编号范围')
            element['parts'].append({
                'record_id': decoration, 'name': _name(part.get('name', f'零件{number + 1}'), plabel),
                'template_id': model_id(part, plabel),
                'position_m': _vector(part.get('position_m'), plabel + '.position_m', [0, 0, 0]),
                'rotation_deg': _vector(part.get('rotation_deg'), plabel + '.rotation_deg', [0, 0, 0]),
                'scale': _vector(part.get('scale'), plabel + '.scale', [1, 1, 1], positive=True),
                'colour': colour_record(part, plabel), 'solid': _solid(part, plabel),
            })
            decoration += 1
        # Faces flush with each other flicker in the game; move the later one out a few millimetres.
        from miliastra.native.coplanar import separate
        element['parts'], moved = separate(element['parts'])
        element['coplanar_fixed'] = len(moved)
        elements.append(element)
    return elements


def _varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7f
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def _vec(values, *, skip_zero=False):
    return b''.join(flt(axis, value) for axis, value in enumerate(values, 1) if not (skip_zero and value == 0))


def appearance(colour):
    """Component 22, the custom colour record the editor writes."""
    if colour is None:
        body = integer(3, 0xffffffff) + flt(4, OPAQUE) + integer(5, 0xffffff) + integer(6, BLEND['cover'])
    else:
        alpha = round(colour['opacity'] * 2.55)
        body = (integer(1, 1) + integer(3, (alpha << 24) | colour['rgb']) + flt(4, colour['opacity'])
                + (integer(5, colour['rgb']) if colour['rgb'] else b'') + integer(6, BLEND[colour['blend']]))
    return integer(1, 22) + msg(32, body)


def collision(solid):
    """Component 5: native collision on ({1:1, 2:1}) or walk-through (empty)."""
    return integer(1, 5) + msg(15, integer(1, 1) + integer(2, 1) if solid else b'')


def _meta(kind, ident):
    return integer(2, 1) + integer(3, kind) + integer(4, ident)


def _host(element):
    core = host_core(element)
    children = [part['record_id'] for part in element['parts']]
    asset = msg(1, _meta(1, element['record_id'])) + b''.join(msg(2, _meta(14, child)) for child in children)
    return asset + text(3, element['name']) + integer(5, 1) + msg(11, msg(1, core))


def host_core(element, *, static=True):
    ident = element['record_id']
    children = [part['record_id'] for part in element['parts']]
    props = (
        integer(1, 1) + msg(11, text(1, element['name']) + (integer(2, 1) if static else b'')),
        integer(1, 13) + msg(22, integer(4, 0xffffffff)),
        integer(1, 14) + msg(23, msg(1, text(3, 'MPActionGroup'))),
        integer(1, 38) + msg(48, flt(1, 1.0)),
        integer(1, 40) + msg(50, msg(501, b''.join(_varint(child) for child in children))),
        integer(1, 111) + msg(93),
        integer(1, 61) + msg(65),
        integer(1, 62) + msg(66),
    )
    # The host's scale multiplies every decoration on it, so it stays at 1 to keep the parts in metres.
    transform = msg(1) + msg(2) + msg(3, _vec([1.0, 1.0, 1.0])) + integer(501, 0xffffffff)
    comps = (
        integer(1, 1) + msg(11, transform),
        integer(1, 2) + msg(12), integer(1, 3) + msg(13),
        integer(1, 4) + msg(14, integer(1, 1)),
        collision(True), integer(1, 6) + msg(16),
        integer(1, 7) + msg(17, flt(1, 1000.0) + flt(3, 500.0) + integer(4, 1) + integer(5, 1)
                           + msg(6, integer(2, 10200002)) + b''.join(flt(n, 0.1) for n in range(8, 16))),
        integer(1, 8) + msg(18, integer(1, 1) + integer(501, 1)),
        integer(1, 11) + msg(21, msg(1, text(1, 'GI_RootNode') + msg(2) + msg(3) + text(502, 'Center Origin')
                                     + integer(504, 1) + text(505, 'RootNode'))),
        integer(1, 12) + msg(22, integer(501, 1)),
        integer(1, 16) + msg(26), integer(1, 17) + msg(27),
        integer(1, 19) + msg(29, integer(1, 1)), integer(1, 20) + msg(30),
        appearance(None),
    )
    return (integer(1, ident) + integer(2, HOST) + b''.join(msg(6, p) for p in props)
            + b''.join(msg(7, c) for c in comps) + integer(10, 1))


def _decoration(part, owner):
    body = decoration_body(part, owner)
    return msg(1, _meta(14, part['record_id'])) + text(3, part['name']) + integer(5, 28) + msg(21, msg(1, body))


def decoration_body(part, owner):
    transform = (msg(1, _vec(part['position_m'], skip_zero=True)) + msg(2, _vec(part['rotation_deg'], skip_zero=True))
                 + msg(3, _vec(part['scale'])))
    body = (integer(1, part['record_id']) + integer(2, part['template_id']) + integer(3, 1)
            + msg(4, integer(1, 1) + msg(11, text(1, part['name'])))
            + msg(4, integer(1, 40) + msg(50, integer(502, owner)))
            + msg(4, integer(1, 111) + msg(93))
            + msg(5, integer(1, 1) + msg(11, transform))
            + msg(5, collision(part['solid'])) + msg(5, integer(1, 2) + msg(12))
            + msg(5, appearance(part['colour'])) + msg(11))
    return body


def encode(elements, source_name='generated\\model.gia'):
    payload = b''.join(msg(1, _host(element)) for element in elements)
    payload += b''.join(msg(2, _decoration(part, element['record_id']))
                        for element in elements for part in element['parts'])
    return pack(payload + text(3, source_name) + text(5, '6.7.0'), STATIC_GIA_HEADER)


# ---- readback ---------------------------------------------------------------

def _floats(raw):
    return {n: struct.unpack('<f', v)[0] for n, w, v, _ in fields(raw or b'') if w == 5}


def _vec_back(raw, default):
    values = _floats(raw)
    return [values.get(axis, default) for axis in (1, 2, 3)]


def _typed(entries, kind):
    found = [raw for raw in entries if unique(fields(raw), 1, 0) == kind]
    if len(found) != 1:
        raise ValueError(f'回读：组件 {kind} 不唯一')
    return fields(found[0])


def read_colour(record):
    custom = unique(record, 1, 0) == 1
    if not custom:
        return None
    blend = {v: k for k, v in BLEND.items()}.get(unique(record, 6, 0))
    if blend is None:
        raise ValueError('回读：未知颜色叠加模式')
    opacity = _floats(b''.join(raw for n, w, _, raw in record if n == 4)).get(4, OPAQUE)
    return {'rgb': unique(record, 5, 0, 0), 'opacity': opacity, 'blend': blend}


def _packed(raw):
    out, value, shift = [], 0, 0
    for byte in raw:
        value |= (byte & 0x7f) << shift
        shift += 7
        if not byte & 0x80:
            out.append(value)
            value, shift = 0, 0
    return out


def apply_host_scale(parts, scale):
    """Parts at the size they have in the level: the host's scale multiplies its decorations.

    With an uneven scale on turned parts the editor also skews them, which a part cannot store; their
    sizes along their own axes are kept.
    """
    if all(v == 1 for v in scale):
        return parts
    from miliastra.native.coplanar import _rotate
    sized = []
    for part in parts:
        axes = [_rotate(axis, part['rotation_deg']) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
        stretch = [math.sqrt(sum((a * s) ** 2 for a, s in zip(axis, scale))) for axis in axes]
        sized.append({**part, 'position_m': [p * s for p, s in zip(part['position_m'], scale)],
                      'scale': [v * k for v, k in zip(part['scale'], stretch)]})
    return sized


def decode(data):
    """Read elements and their decorations back into the normalized form."""
    header, root = container(data)
    if header[1:4] != STATIC_GIA_HEADER:
        raise ValueError('回读：不是支持的 GIA 容器')
    hosts, decorations = [], {}
    for asset in vals(root, 1):
        record = fields(asset)
        if unique(record, 5, 0) != 1:
            raise ValueError('回读：不是元件资产')
        core = fields(unique(fields(unique(record, 11)), 1))
        props = [raw for n, w, raw, _ in core if n == 6 and w == 2]
        if unique(core, 2, 0) != HOST or unique(core, 10, 0) != 1:
            raise ValueError('回读：元件主体须为静态空模型')
        label = fields(unique(_typed(props, 1), 11))
        placed = fields(unique(_typed([raw for n, w, raw, _ in core if n == 7 and w == 2], 1), 11))
        children = _packed(unique(fields(unique(_typed(props, 40), 50)), 501, default=b''))
        listed = [unique(fields(raw), 4, 0) for raw in vals(record, 2)]
        if listed != children:
            raise ValueError('回读：元件依赖与装饰物列表不一致')
        hosts.append({'record_id': unique(core, 1, 0), 'name': unique(label, 1).decode('utf-8'),
                      'children': children, 'scale': _vec_back(unique(placed, 3, default=b''), 1.0)})
    for asset in vals(root, 2):
        record = fields(asset)
        body = fields(unique(fields(unique(record, 21)), 1))
        props = [raw for n, w, raw, _ in body if n == 4 and w == 2]
        comps = [raw for n, w, raw, _ in body if n == 5 and w == 2]
        transform = fields(unique(_typed(comps, 1), 11))
        hit = fields(unique(_typed(comps, 5), 15, default=b''))
        ident = unique(body, 1, 0)
        decorations[ident] = {
            'record_id': ident, 'owner': unique(fields(unique(_typed(props, 40), 50)), 502, 0),
            'name': unique(fields(unique(_typed(props, 1), 11)), 1).decode('utf-8'),
            'template_id': unique(body, 2, 0),
            'position_m': _vec_back(unique(transform, 1, default=b''), 0.0),
            'rotation_deg': _vec_back(unique(transform, 2, default=b''), 0.0),
            'scale': _vec_back(unique(transform, 3, default=b''), 1.0),
            'colour': read_colour(fields(unique(_typed(comps, 22), 32))),
            'solid': unique(hit, 1, 0) == 1 and unique(hit, 2, 0) == 1,
        }
    result = []
    for host in hosts:
        parts, scale = [], host.pop('scale')
        for child in host.pop('children'):
            part = decorations.pop(child, None)
            if part is None or part.pop('owner') != host['record_id']:
                raise ValueError('回读：装饰物归属不一致')
            parts.append(part)
        result.append({**host, 'parts': apply_host_scale(parts, scale)})
    if decorations:
        raise ValueError('回读：有未挂到元件上的装饰物')
    return result


def comparable(elements):
    """The fields that readback must reproduce exactly."""
    keep = ('record_id', 'name', 'template_id', 'position_m', 'rotation_deg', 'scale', 'colour', 'solid')
    return [{'record_id': e['record_id'], 'name': e['name'],
             'parts': [{k: p[k] for k in keep} for p in e['parts']]} for e in elements]


def add_elements_to_gil(data, elements):
    """Write elements into a GIL's element library (section 4) with their decorations (section 27).

    Identities are reassigned to free ones in the GIL. Returns the new data and, per
    element key, its template ID in this GIL.
    """
    from level_authoring import set_section
    from miliastra.native.core import get
    from miliastra.native.scene import read_templates
    from miliastra.native.scene_edits import append_library_entries, decoration_links, next_object_ids

    _, root = container(data)
    available = next_object_ids(data, root)
    decorations = unique(root, 27, default=b'')
    taken = {get(row, 1, 0) for field in (1, 2) for row in vals(fields(decorations), field)}
    next_part = max((i for i in taken if i and DECORATION_START <= i <= DECORATION_END), default=DECORATION_START - 1) + 1
    hosts, bodies, mapping = [], [], {}
    for element in elements:
        ident = next(available, None)
        if ident is None:
            raise ValueError('元件编号已用完')
        parts = []
        for part in element['parts']:
            if next_part > DECORATION_END:
                raise ValueError('装饰物编号已用完')
            parts.append({**part, 'record_id': next_part})
            next_part += 1
        renamed = {**element, 'record_id': ident, 'parts': parts}
        # A GIL project template can acquire graphs, triggers and movers. Its label
        # is copied to placements, where the standalone GIA flag means static.
        hosts.append(msg(1, host_core(renamed, static=False)))
        bodies += [msg(1, decoration_body(part, ident)) for part in parts]
        mapping[element['key']] = ident
    library = append_library_entries(unique(root, 6, default=b''), 6, 100, list(mapping.values()))
    output = set_section(data, 4, unique(root, 4, default=b'') + b''.join(hosts))
    output = set_section(output, 27, decorations + b''.join(bodies))
    output = set_section(output, 6, library)
    _, check = container(output)
    templates = read_templates(check)
    section = unique(check, 4, default=b'')
    for element in elements:
        ident = mapping[element['key']]
        record = next((r for r in vals(fields(section), 1) if get(r, 1, 0) == ident), None)
        if ident not in templates or record is None or len(decoration_links(record, 4)[1]) != len(element['parts']):
            raise ValueError('写入关卡的元件回读不一致：' + element['name'])
    return output, mapping

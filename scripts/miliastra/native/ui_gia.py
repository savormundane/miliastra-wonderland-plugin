"""Interface image-group GIA and classic/beyond mode conversion.

Both builders reuse vendored upstream code unchanged:
vendor/miliastra-image-editor/json_to_gia.py writes UI image nodes into the
upstream image template, and vendor/miliastra-primitive-shape converts the
top-level mode flag. This module only validates inputs, maps the plugin's
basic-shape source, and reads the result back before writing it.
"""
import argparse
import importlib.util
import json
import math
from pathlib import Path

from authoring_io import PLUGIN, finish, output_directory, read_json, sha

IMAGE_EDITOR = PLUGIN / 'vendor' / 'miliastra-image-editor'
PRIMITIVE_SHAPE = PLUGIN / 'vendor' / 'miliastra-primitive-shape'
PINTU = PLUGIN / 'vendor' / 'qianxing-pintu-algorithm'
TEMPLATE = IMAGE_EDITOR / 'image_template.gia'
GIA_TAIL = b'\0\0\x06\x79'
MODES = ('beyond', 'classic')
# 奇匠学院《编辑项范围限制》：单个界面控件组内的界面控件最多 1,000 个。
MAX_GROUP_CONTROLS = 1000
SHAPES = ('rectangle', 'ellipse', 'triangle', 'four_point_star', 'five_point_star', 'ring', 'textbox')
ELEMENT_KEYS = {'type', 'name', 'center', 'size', 'rotation', 'color', 'alpha', 'image_asset_ref', 'image_type', 'textbox'}
TEXTBOX_KEYS = {'text', 'font_size', 'color'}
# Composite shapes are split into basic controls by vendored qianxing-pintu-algorithm geometry.
COMPOSITES = {'rounded_rect': {'type', 'name', 'center', 'size', 'radius', 'rotation', 'color', 'alpha'},
              'capsule': {'type', 'name', 'center', 'size', 'rotation', 'color', 'alpha'},
              'polygon': {'type', 'name', 'points', 'color', 'alpha'}}
PINTU_SHAPES = {'rect': 'rectangle', 'ellipse': 'ellipse', 'triangle': 'triangle'}
_MODULES = {}


def _vendored(name, path):
    if name not in _MODULES:
        spec = importlib.util.spec_from_file_location('miliastra_vendored_' + name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULES[name] = module
    return _MODULES[name]


def _varint(data, offset):
    value = shift = 0
    while True:
        if offset >= len(data):
            raise ValueError('GIA 顶层字段被截断')
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
        shift += 7
        if shift > 63:
            raise ValueError('GIA 顶层整数过长')


def top_level(data):
    """Return (field, wire, value-or-length) rows of a GIA container, checking its framing."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 24:
        raise ValueError('不是 GIA 文件：长度不足')
    total, *_, length = (int.from_bytes(data[i:i + 4], 'big') for i in range(0, 20, 4))
    if total != length + 20 or len(data) != length + 24 or data[20 + length:] != GIA_TAIL:
        raise ValueError('不是 GIA 文件：文件头、长度或结尾标记不符')
    content = data[20:20 + length]
    rows = []
    offset = 0
    while offset < len(content):
        key, offset = _varint(content, offset)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, offset = _varint(content, offset)
        elif wire == 2:
            value, offset = _varint(content, offset)
            offset += value
        elif wire in (1, 5):
            value = None
            offset += 8 if wire == 1 else 4
        else:
            raise ValueError('GIA 顶层含不支持的字段类型')
        if offset > len(content):
            raise ValueError('GIA 顶层字段被截断')
        rows.append((field, wire, value))
    return rows


def gia_mode(data):
    """Classic files carry top-level field 4 = 1; beyond files omit it."""
    flags = [value for field, wire, value in top_level(data) if field == 4]
    if not flags:
        return 'beyond'
    if flags == [1]:
        return 'classic'
    raise ValueError('GIA 模式标记无法识别')


def convert_mode(data, mode):
    if mode not in MODES:
        raise ValueError('模式只能是 classic 或 beyond')
    current = gia_mode(data)
    if current == mode:
        return bytes(data)
    if mode == 'classic':
        result = _vendored('classic', PRIMITIVE_SHAPE / 'convert_to_classic.py').convert_gia_bytes_to_classic(bytes(data))
    else:
        result = _vendored('overlimit', PRIMITIVE_SHAPE / 'convert_to_overlimit.py').convert_gia_bytes_to_overlimit(bytes(data))
    before = [row for row in top_level(data) if row[0] != 4]
    after = [row for row in top_level(result) if row[0] != 4]
    if gia_mode(result) != mode or before != after:
        raise ValueError('模式转换后回读不一致，未写出结果')
    return result


def _number(value, label, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e6 or (positive and value <= 0):
        raise ValueError(label + (' 必须是正数' if positive else ' 必须是有限数值'))
    return float(value)


def _point(value, label, positive=False, keys=('x', 'y')):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError(label + ' 需要 ' + '、'.join(keys))
    return {key: _number(value[key], label + '.' + key, positive) for key in keys}


def _packed(value, alpha):
    """Pack #RRGGBB or [R,G,B(,A)] as ARGB; alpha defaults to opaque."""
    if isinstance(value, str) and len(value.lstrip('#')) in (3, 6):
        digits = value.lstrip('#')
        digits = ''.join(c * 2 for c in digits) if len(digits) == 3 else digits
        try:
            rgb = [int(digits[i:i + 2], 16) for i in (0, 2, 4)]
        except ValueError:
            rgb = None
    elif isinstance(value, list) and len(value) in (3, 4) and all(type(c) == int and 0 <= c <= 255 for c in value):
        rgb = value[:3]
        if len(value) == 4:
            if alpha is not None:
                raise ValueError('color 已含透明度时不要再写 alpha')
            alpha = value[3]
    else:
        rgb = None
    if rgb is None:
        raise ValueError('color 需为 #RRGGBB 或 0–255 的 [R,G,B(,A)]')
    if alpha is None:
        alpha = 255
    elif type(alpha) == float and 0 <= alpha <= 1:
        alpha = round(alpha * 255)
    elif type(alpha) != int or not 0 <= alpha <= 255:
        raise ValueError('alpha 需为 0–255 整数或 0–1 小数')
    return (alpha << 24) | (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]


def _element(raw, index):
    label = f'elements[{index}]'
    if not isinstance(raw, dict) or set(raw) - ELEMENT_KEYS or 'type' not in raw:
        raise ValueError(label + ' 含未知字段或缺少 type')
    kind = raw['type']
    if kind not in SHAPES:
        raise ValueError(label + ' 的 type 只能是 ' + '、'.join(SHAPES + tuple(COMPOSITES)))
    element = {'type': kind, 'center': _point(raw.get('center', {'x': 0, 'y': 0}), label + '.center')}
    size_keys = ('rx', 'ry') if kind == 'ellipse' else ('width', 'height')
    element['size'] = _point(raw.get('size'), label + '.size', True, size_keys)
    rotation = raw.get('rotation', 0)
    element['rotation'] = {'z': _number(rotation, label + '.rotation')}
    if 'name' in raw:
        if not isinstance(raw['name'], str) or not raw['name'].strip() or len(raw['name']) > 64:
            raise ValueError(label + '.name 需为 1–64 字的文字')
        element['name'] = raw['name']
    try:
        color = _packed(raw.get('color', '#FFFFFF'), raw.get('alpha'))
    except ValueError as exc:
        raise ValueError(label + '：' + str(exc)) from None
    if kind == 'textbox':
        # A text box draws its text colour; the image tint has no visible effect there.
        color = 0x4CFF0000
    element['packed_color'] = color
    if 'image_asset_ref' in raw:
        ref = raw['image_asset_ref']
        if type(ref) != int or not 1 <= ref <= 2**31 - 1:
            raise ValueError(label + '.image_asset_ref 需为正整数图片资源 ID')
        element['image_asset_ref'] = ref
    if 'image_type' in raw:
        if raw['image_type'] not in (0, 1) or type(raw['image_type']) != int:
            raise ValueError(label + '.image_type 只能是 0（基础）或 1（拉伸）')
        element['image_type'] = raw['image_type']
    if kind == 'textbox':
        box = raw.get('textbox')
        if not isinstance(box, dict) or set(box) - TEXTBOX_KEYS or not isinstance(box.get('text'), str):
            raise ValueError(label + '.textbox 需要 text，可选 font_size、color')
        font = box.get('font_size', 20)
        if type(font) != int or not 1 <= font <= 200:
            raise ValueError(label + '.textbox.font_size 需为 1–200 的整数')
        try:
            text_color = _packed(box.get('color', '#FFFFFF'), None)
        except ValueError as exc:
            raise ValueError(label + '.textbox：' + str(exc)) from None
        element['textbox'] = {'text': box['text'], 'font_size': font, 'packed_color': text_color}
    elif 'textbox' in raw:
        raise ValueError(label + ' 只有 textbox 类型可以带 textbox 字段')
    return element


def _expand(raw, index):
    """Split a composite shape into basic shapes; basic shapes pass through unchanged."""
    if not isinstance(raw, dict) or raw.get('type') not in COMPOSITES:
        return [raw]
    kind, label = raw['type'], f'elements[{index}]'
    if set(raw) - COMPOSITES[kind]:
        raise ValueError(label + ' 含未知字段：' + '、'.join(sorted(set(raw) - COMPOSITES[kind])))
    try:
        packed = _packed(raw.get('color', '#FFFFFF'), raw.get('alpha'))
    except ValueError as exc:
        raise ValueError(label + '：' + str(exc)) from None
    if kind != 'polygon' and packed >> 24 != 0xFF:
        raise ValueError(label + f' 的 {kind} 由互相重叠的图形拼成，半透明会在重叠处变深，请用不透明颜色')
    geometry = _vendored('pintu_geometry', PINTU / '几何工具.py')
    drawing = geometry.Drawing('shape')
    rgb = [(packed >> 16) & 0xFF, (packed >> 8) & 0xFF, packed & 0xFF]
    # The upstream geometry uses screen axes (Y down, clockwise); interface controls use Y up, counter-clockwise.
    try:
        if kind == 'polygon':
            points = raw.get('points')
            if not isinstance(points, list) or not 3 <= len(points) <= 128:
                raise ValueError(label + '.points 需要 3–128 个点')
            screen = []
            for i, point in enumerate(points):
                if isinstance(point, list) and len(point) == 2:
                    point = {'x': point[0], 'y': point[1]}
                p = _point(point, f'{label}.points[{i}]')
                screen.append((p['x'], -p['y']))
            optimisation = _vendored('pintu_optimisation', PINTU / '图元优化.py')
            for x, y, w, h, rotation in optimisation.contour_ops(screen):
                drawing.add('shape', 'piece', 'triangle', x, y, w, h, rgb, rotation=rotation)
        else:
            centre = _point(raw.get('center', {'x': 0, 'y': 0}), label + '.center')
            size = _point(raw.get('size'), label + '.size', True, ('width', 'height'))
            rotation = -_number(raw.get('rotation', 0), label + '.rotation')
            width, height = size['width'], size['height']
            if kind == 'rounded_rect':
                drawing.rounded_box('shape', 'piece', centre['x'], -centre['y'], width, height,
                                    _number(raw.get('radius'), label + '.radius'), rgb, rotation=rotation)
            else:
                if width > height:
                    width, height, rotation = height, width, rotation - 90
                drawing.capsule('shape', 'piece', centre['x'], -centre['y'], width, height, rgb, rotation=rotation)
    except ValueError as exc:
        message = str(exc)
        raise ValueError(message if message.startswith(label) else label + '：' + message) from None
    alpha = packed >> 24
    out = []
    for n, piece in enumerate(drawing.elements, 1):
        kind_out = PINTU_SHAPES[piece['shape']]
        w, h = piece['width'], piece['height']
        element = {'type': kind_out, 'center': {'x': piece['x'], 'y': -piece['y']},
                   'size': {'rx': w / 2, 'ry': h / 2} if kind_out == 'ellipse' else {'width': w, 'height': h},
                   'rotation': -piece['rotation'], 'color': rgb + [alpha]}
        if 'name' in raw:
            element['name'] = f"{raw['name']}_{n}"[:64]
        out.append(element)
    return out


def from_basic_shapes(spec):
    """Map a schema-1 basic-shape source onto centre-origin, Y-up interface coordinates."""
    from miliastra.assets.pipeline import procedural
    procedural(spec)
    width, height = spec['size']
    elements = []
    for shape in spec['shapes']:
        r, g, b, a = shape['color']
        if shape['kind'] == 'line':
            x0, y0, x1, y1 = shape['points']
            dx, dy = x1 - x0, y1 - y0
            element = {'type': 'rectangle', 'size': {'width': math.hypot(dx, dy) + 1, 'height': shape['width']},
                       # Pixel rows grow downwards; interface rotation is counter-clockwise with Y up.
                       'rotation': -math.degrees(math.atan2(dy, dx)),
                       'center': {'x': (x0 + x1 + 1) / 2 - width / 2, 'y': height / 2 - (y0 + y1 + 1) / 2}}
        else:
            x0, y0, x1, y1 = shape['box']
            w, h = x1 - x0 + 1, y1 - y0 + 1
            element = {'type': 'rectangle' if shape['kind'] == 'rect' else 'ellipse',
                       'size': {'width': w, 'height': h} if shape['kind'] == 'rect' else {'rx': w / 2, 'ry': h / 2},
                       'center': {'x': x0 + w / 2 - width / 2, 'y': height / 2 - (y0 + h / 2)}}
        element['color'] = [r, g, b, a]
        elements.append(element)
    return {'canvas': {'width': width, 'height': height}, 'elements': elements}


def normalize(source):
    """Accept a schema-1 basic-shape source or an interface element list."""
    if isinstance(source, dict) and 'shapes' in source:
        source = from_basic_shapes(source)
    if not isinstance(source, dict) or set(source) - {'name', 'canvas', 'elements', 'mask'} or 'elements' not in source:
        raise ValueError('需要基础图形 JSON（schema=1、size、shapes），或含 elements 的界面图形 JSON')
    raw = source['elements']
    if not isinstance(raw, list) or not raw:
        raise ValueError('elements 不能为空')
    raw = [piece for i, item in enumerate(raw) for piece in _expand(item, i)]
    if len(raw) > MAX_GROUP_CONTROLS:
        raise ValueError(f'{len(raw)} 个图形超过单个界面控件组 {MAX_GROUP_CONTROLS} 个控件的上限，请拆成多份')
    document = {'elements': [_element(item, i) for i, item in enumerate(raw)]}
    if 'canvas' in source:
        document['canvas'] = {k: v for k, v in _point(source['canvas'], 'canvas', True, ('width', 'height')).items()}
    if 'mask' in source:
        mask = source['mask']
        if not isinstance(mask, dict) or set(mask) - {'enabled', 'shape', 'center', 'size'}:
            raise ValueError('mask 只接受 enabled、shape、center、size')
        if mask.get('shape', 'rect') not in ('rect', 'ellipse') or type(mask.get('enabled', True)) != bool:
            raise ValueError('mask.shape 只能是 rect 或 ellipse，enabled 为布尔值')
        document['mask'] = {'enabled': mask.get('enabled', True), 'shape_type': mask.get('shape', 'rect'),
                            'position': _point(mask.get('center', {'x': 0, 'y': 0}), 'mask.center'),
                            'size': {'x': _point(mask.get('size'), 'mask.size', True, ('width', 'height'))['width'],
                                     'y': _point(mask['size'], 'mask.size', True, ('width', 'height'))['height']}}
    return document


def image_group_gia(source, name, mode='beyond'):
    """Write an interface image-group GIA with one UI image (or text box) node per element."""
    if not isinstance(name, str) or not name.strip() or len(name) > 64:
        raise ValueError('名称需为 1–64 字的文字')
    document = normalize(source)
    document['group_name'] = name.strip()
    builder = _vendored('json_to_gia', IMAGE_EDITOR / 'json_to_gia.py')
    data = builder.convert_json_to_gia_bytes(document, str(TEMPLATE), mode=builder.MODE_IMAGE)
    nodes = [value for field, wire, value in top_level(data) if field == 2]
    if len(nodes) != len(document['elements']):
        raise ValueError('生成的界面图片节点数与输入不一致，未写出结果')
    return convert_mode(data, mode), len(nodes)


def _input(path):
    path = Path(path).resolve()
    return path, path.read_bytes()


def run_image_group(source, out, name=None, mode='beyond'):
    path, raw = _input(source)
    spec = read_json(path)
    name = name or path.stem
    data, count = image_group_gia(spec, name, mode)
    with output_directory(out) as stage:
        (stage / 'asset.gia').write_bytes(data)
        if isinstance(spec, dict) and 'shapes' in spec:
            from miliastra.assets.pipeline import procedural
            procedural(spec).save(stage / 'preview.png')
        else:
            from miliastra.native.ui_kit import render
            document = normalize(spec)
            size = (document['canvas']['width'], document['canvas']['height']) if 'canvas' in document else None
            render(document, size).convert('RGB').save(stage / 'preview.png')
        return finish(stage, {str(path): sha(raw)}, kind='ui-image-group', name=name, mode=mode,
                      controls=count, max_group_controls=MAX_GROUP_CONTROLS,
                      generator='vendor/miliastra-image-editor/json_to_gia.py (image mode)')


def run_convert(source, out, mode):
    path, raw = _input(source)
    data = convert_mode(raw, mode)
    with output_directory(out) as stage:
        (stage / path.name).write_bytes(data)
        return finish(stage, {str(path): sha(raw)}, kind='gia-mode', mode=mode, source_mode=gia_mode(raw),
                      changed=data != raw)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='qianxing.py assets', description=__doc__)
    sub = parser.add_subparsers(dest='op', required=True)
    group = sub.add_parser('ui-gia', help='Write an interface image-group GIA from shapes')
    group.add_argument('source', help='基础图形 JSON 或界面图形 JSON')
    group.add_argument('--out', required=True)
    group.add_argument('--name')
    group.add_argument('--mode', choices=MODES, default='beyond')
    kit = sub.add_parser('ui-kit', help='Write a themed interface kit: one GIA and preview per component and screen')
    kit.add_argument('source', help='界面套件 JSON')
    kit.add_argument('--out', required=True)
    kit.add_argument('--mode', choices=MODES, default='beyond')
    kit.add_argument('--backdrop', help='界面预览垫在这张图上（例如场景截图），只影响预览图')
    convert = sub.add_parser('gia-mode', help='Convert a GIA between classic and beyond mode')
    convert.add_argument('source')
    convert.add_argument('--to', dest='mode', choices=MODES, required=True)
    convert.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    if args.op == 'ui-gia':
        result = run_image_group(args.source, args.out, args.name, args.mode)
    elif args.op == 'ui-kit':
        from miliastra.native.ui_kit import run_kit
        result = run_kit(args.source, args.out, args.mode, args.backdrop)
    else:
        result = run_convert(args.source, args.out, args.mode)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

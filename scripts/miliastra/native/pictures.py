"""Pictures made of interface controls: what a drawing says, and the controls that show it in a level or in a GIA file.

A drawing lists elements from back to front, from the middle of the picture, y up, angles counter-clockwise. Inside the
plugin every element is one of
  {'image': platform image, 'position_px', 'size_px', 'rotation_deg', 'color', 'opacity'} and
  {'text': words, 'position_px', 'size_px', 'font_size', 'color'}.
"""
import math

from level_authoring import component, flt, integer, msg, self_meta, text
from miliastra.native.shape_pieces import capsule, polygon, rounded_rect

SHAPES = {'rectangle': 100001, 'ellipse': 100002, 'triangle': 100003, 'four_point_star': 100004, 'five_point_star': 100005, 'ring': 100006}
PIECES = {'rect': 100001, 'ellipse': 100002, 'triangle': 100003}
MOST = 1000                    # 奇匠学院《编辑项范围限制》：单个界面控件组内的界面控件最多 1,000 个。
FIELDS = {'type', 'name', 'center', 'size', 'rotation', 'color', 'alpha', 'image', 'stretch'}
KINDS = {**{kind: FIELDS for kind in SHAPES}, 'text': {'type', 'name', 'center', 'size', 'text', 'font_size', 'color'},
         'rounded_rect': FIELDS - {'image', 'stretch'} | {'radius'}, 'capsule': FIELDS - {'image', 'stretch'},
         'polygon': {'type', 'name', 'points', 'color', 'alpha'}}


def number(value, label, *, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1e5 or positive and value <= 0:
        raise ValueError(label + (' 须是正数' if positive else ' 须是有限的数'))
    return float(value)


def pair(value, label, *, positive=False):
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f'{label} 写两个数')
    return [number(v, label, positive=positive) for v in value]


def colour(value, alpha, label):
    """'#RRGGBB' and an opacity, from what a drawing may write."""
    if isinstance(value, str) and len(value) == 7 and value[0] == '#' and all(c in '0123456789abcdefABCDEF' for c in value[1:]):
        rgb = value.upper()
    elif isinstance(value, list) and len(value) in (3, 4) and all(type(c) is int and 0 <= c <= 255 for c in value):
        rgb = '#%02X%02X%02X' % tuple(value[:3])
        if len(value) == 4:
            if alpha is not None:
                raise ValueError(f'{label}：color 已经带透明度，不要再写 alpha')
            alpha = value[3] / 255
    else:
        raise ValueError(f'{label}：color 写 "#RRGGBB" 或 0–255 的 [R, G, B] 或 [R, G, B, A]')
    alpha = 1 if alpha is None else alpha
    if type(alpha) not in (int, float) or not 0 <= alpha <= 1:
        raise ValueError(f'{label}：alpha 须在 0–1 之间')
    return rgb, alpha


def element(row, label):
    """One line of a drawing as the elements that show it."""
    kind = row.get('type') if isinstance(row, dict) else None
    if kind not in KINDS:
        raise ValueError(f"{label} 的 type 须是 {'、'.join(KINDS)} 之一")
    if set(row) - KINDS[kind]:
        raise ValueError(f"{label}：{kind} 不认识 {'、'.join(sorted(set(row) - KINDS[kind]))}")
    name = {'name': str(row['name'])[:40]} if row.get('name') else {}
    if kind == 'text':
        if not isinstance(row.get('text'), str) or not row['text']:
            raise ValueError(f'{label} 要写 text')
        font = row.get('font_size', 20)
        if type(font) is not int or not 1 <= font <= 200:
            raise ValueError(f'{label}.font_size 须是 1–200 的整数')
        return [{'text': row['text'], 'position_px': pair(row.get('center', [0, 0]), label + '.center'), 'size_px': pair(row.get('size'), label + '.size', positive=True),
                 'font_size': font, 'color': colour(row.get('color', '#FFFFFF'), None, label)[0], **name}]
    rgb, opacity = colour(row.get('color', '#FFFFFF'), row.get('alpha'), label)
    paint = {'color': rgb, 'opacity': opacity}
    if kind == 'polygon':
        points = row.get('points')
        if not isinstance(points, list) or not 3 <= len(points) <= 128:
            raise ValueError(f'{label}.points 写 3–128 个 [x, y]')
        pieces = polygon([pair(p, f'{label}.points[{n}]') for n, p in enumerate(points, 1)])
    else:
        x, y = pair(row.get('center', [0, 0]), label + '.center')
        w, h = pair(row.get('size'), label + '.size', positive=True)
        turn = number(row.get('rotation', 0), label + '.rotation')
        if kind in SHAPES:
            image = row.get('image', SHAPES[kind])
            if type(image) is not int or not 100001 <= image <= 0x7fffffff:
                raise ValueError(f'{label}.image 填平台图片素材编号')
            return [{'image': image, 'position_px': [x, y], 'size_px': [w, h], 'rotation_deg': turn, **paint, **({'stretch': True} if row.get('stretch') else {}), **name}]
        if opacity < 1:
            raise ValueError(f'{label}：{kind} 由互相重叠的图形拼成，半透明会在重叠处变深，请用不透明的颜色')
        pieces = rounded_rect(x, y, w, h, number(row.get('radius'), label + '.radius', positive=True), turn) if kind == 'rounded_rect' else capsule(x, y, w, h, turn)
    return [{'image': PIECES[k], 'position_px': [x, y], 'size_px': [w, h], 'rotation_deg': turn, **paint, **({'name': f"{name['name']}_{n}"} if name else {})}
            for n, (k, x, y, w, h, turn) in enumerate(pieces, 1)]


def read(drawing):
    """A drawing {canvas?, elements, mask?} or basic shapes {schema, size, shapes}: its elements, its size and its mask."""
    if isinstance(drawing, dict) and 'shapes' in drawing:
        return basic(drawing)
    if not isinstance(drawing, dict) or set(drawing) - {'canvas', 'elements', 'mask'} or not isinstance(drawing.get('elements'), list) or not drawing['elements']:
        raise ValueError('图形文件写 {"elements": […]}（可加 canvas、mask），或基础图形 {"schema": 1, "size": […], "shapes": […]}')
    made = [piece for n, row in enumerate(drawing['elements'], 1) for piece in element(row, f'elements[{n}]')]
    if len(made) > MOST:
        raise ValueError(f'{len(made)} 个图元超过一个界面控件组 {MOST} 个的上限，请拆成多份')
    mask = None
    if 'mask' in drawing:
        spec = drawing['mask']
        if not isinstance(spec, dict) or set(spec) - {'shape', 'center', 'size'} or spec.get('shape', 'rectangle') not in ('rectangle', 'ellipse'):
            raise ValueError('mask 写 shape（rectangle 或 ellipse）、center 和 size')
        mask = {'shape': spec.get('shape', 'rectangle'), 'center': pair(spec.get('center', [0, 0]), 'mask.center'), 'size': pair(spec.get('size'), 'mask.size', positive=True)}
    return {'elements': made, 'size': pair(drawing['canvas'], 'canvas', positive=True) if 'canvas' in drawing else span(made), **({'mask': mask} if mask else {})}


def basic(drawing):
    """Rectangles, ellipses and lines on pixels, from the top left corner."""
    from miliastra.assets.pipeline import procedural

    procedural(drawing)
    width, height = drawing['size']
    made = []
    for row in drawing['shapes']:
        r, g, b, a = row['color']
        x0, y0, x1, y1 = row['points'] if row['kind'] == 'line' else row['box']
        size, turn = [abs(x1 - x0) + 1, abs(y1 - y0) + 1], 0
        if row['kind'] == 'line':
            size, turn = [math.hypot(x1 - x0, y1 - y0) + 1, row['width']], -math.degrees(math.atan2(y1 - y0, x1 - x0))
        made.append({'image': 100002 if row['kind'] == 'ellipse' else 100001, 'position_px': [(x0 + x1 + 1 - width) / 2, (height - y0 - y1 - 1) / 2],
                     'size_px': size, 'rotation_deg': turn, 'color': '#%02X%02X%02X' % (r, g, b), 'opacity': a / 255})
    return {'elements': made, 'size': [width, height]}


def span(elements):
    """How large a frame around the middle holds every element."""
    far = [0, 0]
    for row in elements:
        turn = math.radians(row.get('rotation_deg', 0))
        w, h = (v / 2 for v in row['size_px'])
        far = [max(far[0], abs(row['position_px'][0]) + abs(w * math.cos(turn)) + abs(h * math.sin(turn))),
               max(far[1], abs(row['position_px'][1]) + abs(w * math.sin(turn)) + abs(h * math.cos(turn)))]
    return [round(2 * v, 3) for v in far]


def scaled(drawing, size):
    """The same drawing in a frame of another size, keeping its proportions."""
    k = min(size[0] / drawing['size'][0], size[1] / drawing['size'][1])
    if abs(k - 1) < 1e-9:
        return drawing
    many = lambda row, name: {name: [round(v * k, 3) for v in row[name]]}
    made = [{**row, **many(row, 'position_px'), **many(row, 'size_px'), **({'font_size': max(1, round(row['font_size'] * k))} if 'text' in row else {})} for row in drawing['elements']]
    mask = {'mask': {**drawing['mask'], **many(drawing['mask'], 'center'), **many(drawing['mask'], 'size')}} if 'mask' in drawing else {}
    return {'elements': made, 'size': [v * k for v in drawing['size']], **mask}


def look(path, size=None, shapes=None):
    """A picture file as a drawing: an image is taken apart into shapes, a drawing is read as it is."""
    import json
    from pathlib import Path

    path = Path(path)
    if path.suffix.lower() == '.json':
        if shapes is not None:
            raise ValueError(f'{path.name} 已经是图形，不用写 shapes（拆成多少个图元）')
        drawing = read(json.loads(path.read_text(encoding='utf-8-sig')))
        return scaled(drawing, size) if size else drawing
    from miliastra.assets.core import open_single_image
    from miliastra.assets.shapes import drawing as drawn

    with open_single_image(path, 16_777_216) as image:
        image = image.convert('RGBA')
    size = size or list(image.size)
    k = min(size[0] / image.width, size[1] / image.height)
    size = [image.width * k, image.height * k]
    if image.getchannel('A').getbbox() is None:
        raise ValueError(f'{path.name} 是完全透明的图片')
    return drawn(image, shapes or 120, size)


# ---- records ----

NONE = 0xffffffffffffffff


def argb(rgb, opacity=1):
    return round(opacity * 255) << 24 | int(rgb[1:], 16)


def frame(ident, position, size, turn, kind):
    """Where a control stands, once for each of the four kinds of device."""
    xy = lambda v: b''.join(flt(n, c) for n, c in enumerate(v, 501) if c)
    half = flt(501, .5) + flt(502, .5)
    body = (msg(501, flt(1, 1) + flt(2, 1) + flt(3, 1)) + msg(502, half) + msg(503, half) + msg(504, xy(position)) + msg(505, xy(size)) + msg(506, half)
            + msg(508, flt(3, turn) if turn else b''))
    rect = b''.join(msg(501, (integer(501, n) if n else b'') + msg(502, body)) for n in range(4))
    rect += (integer(502, kind) if kind else b'') + integer(504, 1)
    return msg(505, component(ident, 1, 12, 11, msg(12) + integer(501, 2), 4, 13, msg(12, rect) + integer(501, 2)))


def titled(name):
    return msg(505, msg(12, text(501, name)) + integer(501, 2) + integer(502, 15))


def shown(ident):
    value = msg(15) + integer(501, 5)
    return msg(505, component(ident, 4, 23, 14, value, 5, 14, value))


def image_payload(row):
    return (integer(2, row['image']) + msg(3, integer(501, NONE)) + integer(4, argb(row['color'], row['opacity']))
            + (integer(5, 1) if row.get('stretch') else b'') + msg(6) + msg(10))


def text_payload(row):
    return (integer(502, row['font_size']) + integer(503, 1) + integer(504, 1) + msg(505, text(501, row['text'])) + integer(506, 1) + integer(507, 12)
            + integer(510, argb(row['color'])) + integer(511, 0xffffff) + integer(512, 260326) + integer(515, 0x33333333))


def member(ident, parent, row, name, extra=b''):
    """One control of a picture group (界面素材组). A GIA file numbers its records in `extra`."""
    content = (component(ident, 9, 25, 19, b'', 10, 19, text_payload(row)) if 'text' in row
               else component(ident, 21, 38, 31, b'', 22, 31, image_payload(row)))
    return (integer(501, ident) + msg(502, self_meta(ident)) + extra + integer(504, parent) + titled(row.get('name', name)) + shown(ident)
            + frame(ident, row['position_px'], row['size_px'], row.get('rotation_deg', 0), 3 if 'text' in row else 9) + msg(505, content))


def group(ident, name, size, members, mask=None, extra=None):
    """The picture group itself. Members are listed from front to back."""
    from level_authoring import locator, vi

    kind = msg(16, msg(11) + integer(501, 1)) + integer(501, 6) + integer(502, 55)
    if extra is None:       # in a level: a group of the library, for buttons to use
        kind += msg(503, msg(46, integer(501, 1)) + integer(501, 39) + integer(502, 55) + integer(503, 1) + msg(504, locator(ident)))
    xy = lambda v: b''.join(flt(n, c) for n, c in enumerate(v, 501) if c)
    window = msg(1) + msg(2, xy([50, 50])) + integer(3, 2)
    if mask:
        window = msg(1, xy(mask['center'])) + msg(2, xy(mask['size'])) + integer(3, {'rectangle': 1, 'ellipse': 2}[mask['shape']]) + integer(4, 1)
    place = frame(ident, [0, 0], size, 0, 0) + shown(ident) if extra is None else b''      # a file carries no place of its own
    return (integer(501, ident) + msg(502, kind) + msg(502, self_meta(ident)) + (extra or b'') + msg(503, b''.join(map(vi, members))) + titled(name)
            + place + msg(505, component(ident, 38, 56, 46, b'', 40, 47, window)))


def picture_group(first, name, drawing):
    """A group and its members as records with IDs from `first` on, the group first."""
    rows = drawing['elements'][::-1]
    ids = [first + n for n in range(1, len(rows) + 1)]
    return [group(first, name, drawing['size'], ids, drawing.get('mask'))] + [member(i, first, row, f'图元{len(rows) - n}') for n, (i, row) in enumerate(zip(ids, rows))]


def picture_gia(name, drawing, *, first=1073742407):
    """The picture group as a file the editor imports into its library of interface controls."""
    from level_authoring import kind_meta, locator, reverse_meta

    rows = drawing['elements'][::-1]
    ids = [first + n for n in range(1, len(rows) + 1)]
    made = group(first, name, drawing['size'], ids, drawing.get('mask'), msg(502, kind_meta(1)) + msg(502, reverse_meta([first - 1])))
    body = msg(1, msg(1, locator(first)) + b''.join(msg(2, locator(i)) for i in ids) + text(3, name) + integer(5, 61) + msg(19, msg(1, made)))
    body += text(3, f'1-1-1-\\{name}.gia') + text(5, '6.5.0')
    body += b''.join(msg(2, msg(1, locator(i)) + integer(5, 15) + msg(19, msg(1, member(i, first, row, f'图元{len(rows) - n}', msg(502, kind_meta(n + 2))))))
                     for n, (i, row) in enumerate(zip(ids, rows)))
    return b''.join(n.to_bytes(4, 'big') for n in (len(body) + 20, 1, 0x326, 3, len(body))) + body + b'\0\0\x06\x79'

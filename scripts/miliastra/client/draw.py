"""Draw what the client runtime says is on the screen (its paint list) into a PNG, with Pillow and a system font.

Each item has a box in its own space and a matrix to the screen (pixels, y down). Text is laid out here, so the
same layout answers whether a label shows all of its words.
"""
from functools import lru_cache
import io
import math
from pathlib import Path
import re
import sys

FONTS = {
    'win32': ['C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/msyhbd.ttc', 'C:/Windows/Fonts/simhei.ttf', 'C:/Windows/Fonts/simsun.ttc'],
    'darwin': ['/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/Hiragino Sans GB.ttc', '/System/Library/Fonts/STHeiti Medium.ttc'],
    'linux': ['/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc',
              '/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc', '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
              '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc', '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf'],
}
LINE = 1.2
# Official pictures our own picture code draws shapes with (miliastra/assets/shapes.py).
SHAPES = {100001: 'rect', 100002: 'ellipse', 100003: 'triangle'}
TAG = re.compile(r'<(/?)(color|b|i|size)(?:=([^>]*))?>', re.I)


@lru_cache(None)
def font_file():
    for path in FONTS.get(sys.platform, []) + FONTS['linux']:
        if Path(path).is_file():
            return path
    return None


@lru_cache(512)
def font(size):
    from PIL import ImageFont
    path = font_file()
    size = max(1, int(round(size)))
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size)


def rgba(argb, fallback=(255, 255, 255, 255)):
    if argb is None:
        return fallback
    argb = int(argb) & 0xFFFFFFFF
    return (argb >> 16) & 255, (argb >> 8) & 255, argb & 255, argb >> 24


def runs(text, color):
    """Rich text as runs of (text, colour, size scale); tags the game shows as plain text stay out."""
    out, colors, sizes, at = [], [color], [None], 0
    for m in TAG.finditer(text):
        if m.start() > at:
            out.append((text[at:m.start()], colors[-1], sizes[-1]))
        at = m.end()
        closing, tag, value = m.group(1), m.group(2).lower(), m.group(3)
        if tag == 'color':
            if closing:
                colors.pop() if len(colors) > 1 else None
            else:
                colors.append(_hex(value, colors[-1]))
        elif tag == 'size':
            if closing:
                sizes.pop() if len(sizes) > 1 else None
            else:
                try:
                    sizes.append(float(value))
                except (TypeError, ValueError):
                    sizes.append(sizes[-1])
    if at < len(text):
        out.append((text[at:], colors[-1], sizes[-1]))
    return out


def _hex(value, fallback):
    value = (value or '').strip().strip('"').lstrip('#')
    try:
        if len(value) == 6:
            return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), fallback[3]
        if len(value) == 8:
            return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16), int(value[6:8], 16)
    except ValueError:
        pass
    return fallback


def layout(item, size=None):
    """Lines of the text in its box: [[(text, colour, size)]], the size used, whether it all fits and how many lines show."""
    width, height = item['box']['width'], item['box']['height']
    size = size or item.get('fontSize') or 20
    base = rgba(item.get('fontColor'))
    text = str(item.get('text') or '').replace('\r\n', '\n').replace('\\n', '\n')
    parts = runs(text, base)
    rich = len(parts) > 1 or (parts and parts[0][1] != base)
    lines, line, used = [], [], 0.0
    for chunk, color, scale in parts:
        each = scale or size
        for piece in re.split(r'(\n)', chunk):
            if piece == '\n':
                lines.append(line)
                line, used = [], 0.0
                continue
            for word in re.findall(r'[A-Za-z0-9_.,!?\'"%:;-]+\s*|\s+|.', piece):
                w = font(each).getlength(word)
                if used + w > width + 0.5 and line and word.strip():
                    lines.append(line)
                    line, used = [], 0.0
                    if not word.strip():
                        continue
                line.append((word, color, each))
                used += w
    lines.append(line)
    heights = [max([s for _, _, s in row] or [size]) * LINE for row in lines]
    visible, total = 0, 0.0
    for h in heights:
        if total + h > height + 0.5:
            break
        total += h
        visible += 1
    fits = visible == len(lines)
    if not fits and item.get('adaptive') and size > (item.get('minimumFontSize') or 10):
        return layout(item, max(item.get('minimumFontSize') or 10, size - 1))
    return {'lines': lines, 'size': size, 'fits': fits, 'visible': visible, 'heights': heights, 'rich': bool(rich),
            'plain': [''.join(t for t, _, _ in row) for row in lines]}


def _local_text(item, scale, blank=None):
    from PIL import Image, ImageDraw
    box = item['box']
    w, h = max(1, math.ceil(box['width'] * scale)), max(1, math.ceil(box['height'] * scale))
    image = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    bg = rgba(item.get('bgColor'), (0, 0, 0, 0))
    if bg[3]:
        draw.rectangle([0, 0, w, h], fill=bg)
    shape = layout(item)
    total = sum(shape['heights'][:shape['visible']])
    valign = item.get('valign') or 'Top'
    y = 0 if valign == 'Top' else (box['height'] - total) / 2 if valign == 'Middle' else box['height'] - total
    outline = item.get('outline')
    for k, row in enumerate(shape['lines'][:shape['visible']]):
        if blank == k:
            y += shape['heights'][k]
            continue
        width = sum(font(s).getlength(t) for t, _, s in row)
        align = item.get('align') or 'Left'
        x = 0 if align == 'Left' else (box['width'] - width) / 2 if align == 'Middle' else box['width'] - width
        for text, color, size in row:
            f = font(size * scale)
            top = (y + (shape['heights'][k] - size * LINE) / 2 + size * 0.1) * scale
            kwargs = {'stroke_width': max(1, round(scale)), 'stroke_fill': rgba(outline)} if outline is not None else {}
            draw.text((x * scale, top), text, font=f, fill=color, **kwargs)
            x += font(size).getlength(text)
        y += shape['heights'][k]
    return image, shape


def _local_image(item, scale):
    from PIL import Image, ImageDraw
    box = item['box']
    w, h = max(1, math.ceil(box['width'] * scale)), max(1, math.ceil(box['height'] * scale))
    # Shapes our own picture code draws with come out in their colour. The art of other official pictures is not
    # at hand: they show as panels in the picture's tint, with an edge.
    r, g, b, a = rgba(item.get('color'))
    shape = SHAPES.get(item.get('imageId'))
    color = (r, g, b, a) if shape else (int(r * .45 + 50), int(g * .45 + 56), int(b * .45 + 66), int(a * .9))
    edge = (min(255, color[0] + 60), min(255, color[1] + 60), min(255, color[2] + 60), a)
    image = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    fill = item.get('fill')
    if shape == 'ellipse' and not fill:
        draw.ellipse([0, 0, w - 1, h - 1], fill=color)
        return image
    if shape == 'triangle' and not fill:
        draw.polygon([(w / 2, 0), (w - 1, h - 1), (0, h - 1)], fill=color)
        return image
    if not fill:
        draw.rectangle([0, 0, w - 1, h - 1], fill=color, outline=None if shape else edge if min(w, h) > 6 and w * h < 2_000_000 else None)
        return image
    amount = max(0.0, min(1.0, float(fill.get('amount', 1))))
    kind = fill['type']
    if kind == 'Horizontal':
        part = w * amount
        draw.rectangle([0, 0, part, h] if fill.get('horizontal') != 'Right' else [w - part, 0, w, h], fill=color)
    elif kind == 'Vertical':
        part = h * amount
        draw.rectangle([0, h - part, w, h] if fill.get('vertical') != 'Top' else [0, 0, w, part], fill=color)
    else:
        sweep = {'Radial90': 90, 'Radial180': 180}.get(kind, 360) * amount
        start = {'Bottom': 90, 'Top': 270, 'Left': 180, 'Right': 0, 'BottomLeft': 90, 'TopLeft': 180, 'TopRight': 270, 'BottomRight': 0}
        origin = fill.get('radial90' if kind == 'Radial90' else 'radial') or 'Bottom'
        r = max(w, h) * (2 if kind == 'Radial90' else 1)
        cx = {'Radial90': 0 if 'Left' in origin else w}.get(kind, w / 2)
        cy = {'Radial90': h if 'Bottom' in origin else 0}.get(kind, h / 2)
        layer = Image.new('L', (w, h), 0)
        a0 = start.get(origin, 90)
        ImageDraw.Draw(layer).pieslice([cx - r, cy - r, cx + r, cy + r], a0, a0 + sweep, fill=255)
        image.paste(Image.new('RGBA', (w, h), color), (0, 0), layer)
    return image


def _local_key(item, scale):
    from PIL import Image, ImageDraw
    box = item['box']
    w, h = max(1, math.ceil(box['width'] * scale)), max(1, math.ceil(box['height'] * scale))
    image = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=min(w, h) // 5, fill=(30, 30, 30, 200), outline=(230, 230, 230, 255))
    name = str(item.get('keyName') or '')
    f = font(max(8, min(h * 0.5, 24 * scale)))
    draw.text((w / 2, h / 2), name.replace('Keyboard', '')[:8], font=f, fill=(255, 255, 255, 255), anchor='mm')
    return image


def _place(canvas, local, item, scale, clips):
    """Put the local drawing of one item on the canvas through its matrix, inside the boxes that clip it."""
    from PIL import Image
    a, b, c, d, e, f = item['matrix']
    box = item['box']
    corners = _corners(item['matrix'], box)
    x0, y0 = max(0, math.floor(min(p[0] for p in corners))), max(0, math.floor(min(p[1] for p in corners)))
    x1, y1 = min(canvas.width, math.ceil(max(p[0] for p in corners))), min(canvas.height, math.ceil(max(p[1] for p in corners)))
    det = a * d - b * c
    if x1 <= x0 or y1 <= y0 or abs(det) < 1e-9:
        return
    # From a screen pixel back to the local picture, whose row 0 is the top of the box.
    ia, ib, ic, id_ = d / det, -b / det, -c / det, a / det
    ie, if_ = -(ia * e + ic * f), -(ib * e + id_ * f)

    def to_local(x, y):
        lx, ly = ia * x + ic * y + ie, ib * x + id_ * y + if_
        return (lx - box['left']) * scale, (box['bottom'] + box['height'] - ly) * scale

    ox, oy = to_local(x0, y0)
    px, py = to_local(x0 + 1, y0)
    qx, qy = to_local(x0, y0 + 1)
    tile = local.transform((x1 - x0, y1 - y0), Image.AFFINE, (px - ox, qx - ox, ox, py - oy, qy - oy, oy), resample=Image.BILINEAR)
    if clips:
        mask = Image.new('L', (x1 - x0, y1 - y0), 255)
        from PIL import ImageChops, ImageDraw
        for clip in clips:
            shape = Image.new('L', mask.size, 0)
            points = _corners(clip['matrix'], clip['box'])
            ImageDraw.Draw(shape).polygon([(x - x0, y - y0) for x, y in (points[0], points[1], points[3], points[2])], fill=255)
            mask = ImageChops.multiply(mask, shape)
        alpha = ImageChops.multiply(tile.getchannel('A'), mask)
        tile.putalpha(alpha)
    canvas.alpha_composite(tile, (x0, y0))


def _corners(matrix, box):
    a, b, c, d, e, f = matrix
    return [(a * x + c * y + e, b * x + d * y + f) for x, y in
            ((box['left'], box['bottom']), (box['left'] + box['width'], box['bottom']),
             (box['left'], box['bottom'] + box['height']), (box['left'] + box['width'], box['bottom'] + box['height']))]


def _scale(matrix):
    a, b, c, d = matrix[:4]
    return max(0.25, min(4.0, math.sqrt(abs(a * d - b * c)) or 1.0))


def render(items, width, height, *, background=None, blank=None):
    """The PNG bytes of the screen and the text layout of each text item by id. blank: (id, line) to leave out."""
    from PIL import Image
    canvas = Image.new('RGBA', (int(width), int(height)), background or (0, 0, 0, 0))
    layouts = {}
    for item in items:
        scale = _scale(item['matrix'])
        if item['kind'] in ('textbox', 'textwindow'):
            local, shape = _local_text(item, scale, blank[1] if blank and blank[0] == item['id'] else None)
            layouts[item['id']] = shape
        elif item['kind'] == 'image':
            local = _local_image(item, scale)
        elif item['kind'] == 'keyhint':
            local = _local_key(item, scale)
        else:
            continue
        _place(canvas, local, item, scale, item.get('clips'))
    out = io.BytesIO()
    canvas.save(out, 'PNG', optimize=False)
    return out.getvalue(), layouts


def check_drawing(snap, checks, png=None, layouts=None):
    """The first expectation about the drawing that does not hold, or None. A text has to show every line."""
    if png is None:
        png, layouts = render(snap['paint'], snap['canvasWidth'], snap['canvasHeight'])
    for check in checks:
        matches = [p for p in snap['paint'] if p['name'] == check['name']]
        where = {'target': check['name'], 'frame': snap.get('frame'), 'time': snap.get('time')}
        if len(matches) != 1:
            return {**where, 'code': 'render_target', 'message': '要检查的画面控件缺失或重名：' + check['name'],
                    'expected': 1, 'actual': len(matches)}
        item = matches[0]
        for field, expected in check.items():
            if field == 'name':
                continue

            def failure(actual, reason=''):
                return {**where, 'code': 'render_assertion_failed', 'field': field, 'expected': expected, 'actual': actual,
                        'message': '画面检查未通过：' + check['name'] + '.' + field + (('，' + reason) if reason else '')}
            if field != 'visible_text':
                actual = item.get(field)
                if isinstance(expected, (int, float)) and isinstance(actual, (int, float)) and not isinstance(expected, bool):
                    if abs(actual - expected) > 0.5:
                        return failure(actual)
                elif actual != expected:
                    return failure(actual)
                continue
            shape = (layouts or {}).get(item['id'])
            if item.get('text') != expected:
                return failure(item.get('text'), '文字不符')
            if item['kind'] != 'textbox' or not shape or shape['rich'] or not shape['plain']:
                return failure(None, '无法确认可见行，请使用普通文本控件')
            if not shape['fits'] or ''.join(shape['plain']).replace(' ', '') != re.sub(r'\s', '', expected):
                return failure(shape['plain'][:shape['visible']], '文字没有完整排下')
            for k, line in enumerate(shape['plain']):
                if not line.strip():
                    continue
                without, _ = render(snap['paint'], snap['canvasWidth'], snap['canvasHeight'], blank=(item['id'], k))
                if without == png:
                    return failure({'line': k + 1, 'drawn': False}, f'第 {k + 1} 行没有改变最终画面，检查遮挡、透明度和位置')
    return None

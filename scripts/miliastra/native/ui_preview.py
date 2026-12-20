"""Software preview of interface image-group elements (the normalized input of ``assets ui-gia``).

Draws rectangles, ellipses, triangles, stars, rings and text boxes with Pillow, centre origin and Y up,
so a group can be checked before it is imported. Fonts and fine detail follow the editor.
"""
import math
from pathlib import Path


def _font(size):
    from PIL import ImageFont
    for path in ('C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf',
                 '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                 '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
                 '/System/Library/Fonts/PingFang.ttc'):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _star(points, w, h):
    out = []
    for i in range(points * 2):
        a = math.pi / 2 + i * math.pi / points
        k = 1.0 if i % 2 == 0 else (0.38 if points == 5 else 0.3)
        out.append((math.cos(a) * w / 2 * k, math.sin(a) * h / 2 * k))
    return out


def render(document, size=None, scale=1.0, background=(16, 20, 28)):
    """Draw normalized interface elements (Y up, origin at the centre) onto an RGBA image."""
    from PIL import Image, ImageDraw
    elements = document['elements']
    if size is None:
        xs, ys = [], []
        for e in elements:
            w, h = (e['size']['rx'] * 2, e['size']['ry'] * 2) if e['type'] == 'ellipse' else (e['size']['width'], e['size']['height'])
            r = math.hypot(w, h) / 2
            xs += [e['center']['x'] - r, e['center']['x'] + r]
            ys += [e['center']['y'] - r, e['center']['y'] + r]
        half_w = max(abs(v) for v in xs) + 16
        half_h = max(abs(v) for v in ys) + 16
        size = (2 * half_w, 2 * half_h)
    width, height = int(size[0] * scale), int(size[1] * scale)
    image = Image.new('RGBA', (width, height), (0, 0, 0, 0) if background is None else background + (255,))
    for e in elements:
        layer = Image.new('RGBA', image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        cx, cy = e['center']['x'], e['center']['y']
        if e['type'] == 'ellipse':
            w, h = e['size']['rx'] * 2, e['size']['ry'] * 2
        else:
            w, h = e['size']['width'], e['size']['height']
        rot = math.radians(e['rotation']['z'])
        packed = e['packed_color']
        rgba = ((packed >> 16) & 255, (packed >> 8) & 255, packed & 255, packed >> 24)
        kind = e['type']
        if kind == 'rectangle':
            local = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
        elif kind == 'ellipse':
            local = [(math.cos(i * math.pi / 48) * w / 2, math.sin(i * math.pi / 48) * h / 2) for i in range(96)]
        elif kind == 'triangle':
            local = [(0, h / 2), (-w / 2, -h / 2), (w / 2, -h / 2)]
        elif kind == 'four_point_star':
            local = _star(4, w, h)
        elif kind == 'five_point_star':
            local = _star(5, w, h)
        elif kind == 'ring':
            local = None
        else:
            local = None
        if local is not None:
            pts = []
            for x, y in local:
                rx = x * math.cos(rot) - y * math.sin(rot) + cx
                ry = x * math.sin(rot) + y * math.cos(rot) + cy
                pts.append((width / 2 + rx * scale, height / 2 - ry * scale))
            draw.polygon(pts, fill=rgba)
        elif kind == 'ring':
            box = [width / 2 + (cx - w / 2) * scale, height / 2 - (cy + h / 2) * scale,
                   width / 2 + (cx + w / 2) * scale, height / 2 - (cy - h / 2) * scale]
            draw.ellipse(box, outline=rgba, width=max(1, int(min(w, h) * 0.12 * scale)))
        if kind == 'textbox':
            box = e['textbox']
            tp = box['packed_color']
            font = _font(max(1, int(box['font_size'] * scale)))
            lines = box['text'].split('\n')
            heights = [draw.textbbox((0, 0), line or ' ', font=font) for line in lines]
            total = sum(b[3] - b[1] for b in heights) + 4 * (len(lines) - 1)
            y = height / 2 - cy * scale - total / 2
            for line, b in zip(lines, heights):
                lw = b[2] - b[0]
                draw.text((width / 2 + cx * scale - lw / 2 - b[0], y - b[1]), line, font=font,
                          fill=((tp >> 16) & 255, (tp >> 8) & 255, tp & 255, 255))
                y += b[3] - b[1] + 4
        image = Image.alpha_composite(image, layer)
    return image

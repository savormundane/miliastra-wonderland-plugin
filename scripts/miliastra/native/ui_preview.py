"""Software preview of a picture made of interface controls. Fonts and fine detail follow the game."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONTS = ('C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf', '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
         '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc', '/System/Library/Fonts/PingFang.ttc')


def _font(size):
    return next((ImageFont.truetype(path, size) for path in FONTS if Path(path).exists()), None) or ImageFont.load_default(size)


def _star(points, inner):
    return [(math.cos(a) / 2 * k, math.sin(a) / 2 * k) for n in range(points * 2)
            for a, k in [(math.pi / 2 + n * math.pi / points, 1 if n % 2 == 0 else inner)]]


ROUND = [(math.cos(n * math.pi / 48) / 2, math.sin(n * math.pi / 48) / 2) for n in range(96)]
OUTLINES = {100001: [(-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5)], 100002: ROUND, 100003: [(0, .5), (-.5, -.5), (.5, -.5)],
            100004: _star(4, .3), 100005: _star(5, .38), 100006: ROUND}


def _fill(layer, points, color):
    """Colour the pixels whose middle lies inside the outline."""
    crossings = {}
    for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
        if y0 > y1:
            x0, y0, x1, y1 = x1, y1, x0, y0
        for y in range(max(0, math.ceil(y0 - .5)), min(layer.height, math.ceil(y1 - .5))):
            crossings.setdefault(y, []).append(x0 + (y + .5 - y0) * (x1 - x0) / (y1 - y0))
    for y, found in crossings.items():
        found.sort()
        for left, right in zip(found[::2], found[1::2]):
            first, last = max(0, math.ceil(left - .5)), min(layer.width, math.ceil(right - .5))
            if last > first:
                layer.paste(color, (first, y, last, y + 1))


def render(drawing, size=None):
    """The drawing on a transparent picture of its own size. Other platform pictures are shown as plain rectangles."""
    size = [max(1, math.ceil(v)) for v in size or drawing['size']]
    fine = 4 if max(size) <= 512 else 2
    picture = Image.new('RGBA', (size[0] * fine, size[1] * fine))
    for row in drawing['elements']:
        cx, cy = row['position_px']
        paint = tuple(int(row['color'][n:n + 2], 16) for n in (1, 3, 5))
        middle = ((size[0] / 2 + cx) * fine, (size[1] / 2 - cy) * fine)
        if 'text' in row:
            layer = Image.new('RGBA', picture.size)
            ImageDraw.Draw(layer).multiline_text(middle, row['text'], font=_font(row['font_size'] * fine), fill=(*paint, 255), anchor='mm', align='center')
            picture.alpha_composite(layer)
            continue
        turn, (w, h) = math.radians(row['rotation_deg']), row['size_px']
        # Only the part of the picture the shape reaches is painted.
        reach = math.hypot(w, h) / 2 * fine + 1
        left, top = max(0, math.floor(middle[0] - reach)), max(0, math.floor(middle[1] - reach))
        right, bottom = min(picture.width, math.ceil(middle[0] + reach)), min(picture.height, math.ceil(middle[1] + reach))
        if right <= left or bottom <= top:
            continue
        layer = Image.new('RGBA', (right - left, bottom - top))
        place = lambda points, k=1: [(middle[0] - left + (x * w * k * math.cos(turn) - y * h * k * math.sin(turn)) * fine,
                                      middle[1] - top - (x * w * k * math.sin(turn) + y * h * k * math.cos(turn)) * fine) for x, y in points]
        _fill(layer, place(OUTLINES.get(row['image'], OUTLINES[100001])), (*paint, round(row['opacity'] * 255)))
        if row['image'] == 100006:
            _fill(layer, place(ROUND, .76), (0, 0, 0, 0))
        picture.alpha_composite(layer, (left, top))
    if 'mask' in drawing:
        mask = Image.new('L', picture.size)
        (x, y), (w, h) = drawing['mask']['center'], drawing['mask']['size']
        box = [(size[0] / 2 + x - w / 2) * fine, (size[1] / 2 - y - h / 2) * fine, (size[0] / 2 + x + w / 2) * fine, (size[1] / 2 - y + h / 2) * fine]
        getattr(ImageDraw.Draw(mask), drawing['mask']['shape'])(box, fill=255)
        picture = Image.composite(picture, Image.new('RGBA', picture.size), mask)
    return picture.convert('RGBa').resize(tuple(size), Image.Resampling.BOX).convert('RGBA')

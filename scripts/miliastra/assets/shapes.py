"""Draw a picture with interface image controls: turned rectangles, ellipses and triangles.

The search runs in Node (shapes.mjs). It places shapes where the picture is most wrong, gives each the colour that
fits best, and keeps moving all of them, knowing what lies over and under each one. The same input always gives the same drawing.
"""
import json
import math
import subprocess
from pathlib import Path

from PIL import Image

SEARCH = Path(__file__).with_name('shapes.mjs')
# Shape -> image of the platform's own library that has it.
IMAGES = {'rect': 100001, 'ellipse': 100002, 'triangle': 100003}
MOST = 1000                 # one interface control group holds this many
PLAIN = 65536               # pixels of an image that is first tried as plain rectangles
SIDE = 224                  # the picture is studied at this size
BORDER = 12
SOFT = Image.Resampling


def fit(image, count, *, effort=None):
    """The shapes [kind, x, y, width, height, degrees, r, g, b, a], bottom to top, on a canvas of the image's size (y down, clockwise)."""
    if type(count) is not int or not 1 <= count <= MOST:
        raise ValueError(f'图元数须是 1–{MOST} 的整数')
    from lua_host import node_command

    image = image.convert('RGBA')
    longest = max(image.size)
    size = tuple(max(1, round(n * SIDE / longest)) for n in image.size)
    small = image if size == image.size else image.convert('RGBa').resize(size, SOFT.BOX if SIDE < longest else SOFT.BICUBIC).convert('RGBA')
    # An empty border: a shape that sticks out of the picture shows there, so it counts as wrong.
    framed = Image.new('RGBA', (size[0] + 2 * BORDER, size[1] + 2 * BORDER))
    framed.paste(small, (BORDER, BORDER))
    ask = {'width': framed.width, 'height': framed.height, 'count': count, 'effort': effort or min(1500, max(200, 4 * count)),
           'least': .05 * max(1, size[0] * size[1] / (image.width * image.height))}
    result = subprocess.run([node_command(), str(SEARCH)], input=json.dumps(ask).encode() + b'\n' + framed.tobytes(), capture_output=True, timeout=600)
    if result.returncode:
        raise RuntimeError('图元拟合没有完成：' + result.stderr.decode('utf-8', 'replace').strip()[-400:])
    kx, ky = image.width / size[0], image.height / size[1]
    k = (kx + ky) / 2
    return [[kind, round((x - BORDER) * kx, 2), round((y - BORDER) * ky, 2), round(w * k, 2), round(h * k, 2), t, r, g, b, a]
            for kind, x, y, w, h, t, r, g, b, a in json.loads(result.stdout)['shapes']]


def elements(shapes, canvas, size=None):
    """The same drawing in the terms of an interface: from the middle, y up, turning the other way."""
    size = size or canvas
    kx, ky = size[0] / canvas[0], size[1] / canvas[1]
    k = (kx + ky) / 2
    return [{'image': IMAGES[kind], 'position_px': [round((x - canvas[0] / 2) * kx, 2), round((canvas[1] / 2 - y) * ky, 2)],
             'size_px': [round(w * k, 2), round(h * k, 2)], 'rotation_deg': round(-degrees, 2), 'color': '#%02X%02X%02X' % (r, g, b), 'opacity': round(a / 255, 4)}
            for kind, x, y, w, h, degrees, r, g, b, a in shapes]


def drawing(image, count, size=None):
    """An image as a drawing: plain rectangles when few enough of them show it exactly, else fitted shapes."""
    from miliastra.assets.core import rectangle_data

    exact = rectangle_data(image, limit=count) if image.width * image.height <= PLAIN else None
    if exact is None:
        rows = fit(image, min(count, MOST))
    else:
        rows = [['rect', x + w / 2, y + h / 2, w, h, 0, *exact['palette'][index - 1]] for x, y, w, h, index in exact['rects']]
    size = list(size or image.size)
    return {'elements': elements(rows, image.size, size), 'size': size}


def pack(drawing):
    """The drawing as rows for a script: image, centre from the upper left corner, width, height, degrees, colour in the palette."""
    width, height = drawing['size']
    palette, rows = {}, []
    for row in drawing['elements']:
        color = (*(int(row['color'][n:n + 2], 16) for n in (1, 3, 5)), round(row['opacity'] * 255))
        (x, y), (w, h) = row['position_px'], row['size_px']
        rows.append([row['image'], round(x + width / 2, 2), round(height / 2 - y, 2), w, h, row['rotation_deg'], palette.setdefault(color, len(palette) + 1)])
    return {'palette': [list(color) for color in palette], 'shapes': rows}


def unpack(data, size):
    """The rows of `pack` as a drawing again."""
    made = []
    for n, row in enumerate(data['shapes'], 1):
        fine = isinstance(row, list) and len(row) == 7 and all(type(v) in (int, float) and math.isfinite(v) for v in row)
        if not fine or type(row[0]) is not int or min(row[3:5]) <= 0 or type(row[6]) is not int or not 1 <= row[6] <= len(data['palette']):
            raise ValueError(f'第 {n} 个图元要有图片编号、中心、宽高、角度和调色板编号')
        image, x, y, w, h, degrees, color = row
        r, g, b, a = data['palette'][color - 1]
        made.append({'image': image, 'position_px': [x - size[0] / 2, size[1] / 2 - y], 'size_px': [w, h], 'rotation_deg': degrees,
                     'color': '#%02X%02X%02X' % (r, g, b), 'opacity': a / 255})
    return {'elements': made, 'size': list(size)}

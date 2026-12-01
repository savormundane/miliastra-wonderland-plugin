"""Rasterize the documented source-pixel GEIMG ellipse records on an explicit canvas."""

import math
from PIL import Image, ImageDraw


def rasterize(spec, size, max_pixels):
    if (not isinstance(size, list) or len(size) != 2
            or any(type(v) is not int or v < 1 for v in size) or math.prod(size) > max_pixels):
        raise ValueError(f'GEIMG 图层的 canvas 需为 [宽, 高]，总像素不超过 {max_pixels}。')
    if (not isinstance(spec, dict) or spec.get('format') != 'geimg-shapes'
            or type(spec.get('format_version')) is not int or spec['format_version'] != 1
            or spec.get('space') != 'source_image_pixels'):
        raise ValueError('需提供 geimg-shapes v1、source_image_pixels 坐标的图元文件。')
    shapes = spec.get('shapes')
    if (not isinstance(shapes, list) or len(shapes) > 10000
            or ('count' in spec and (type(spec['count']) is not int or spec['count'] != len(shapes)))):
        raise ValueError('GEIMG shapes 须为最多 10000 项的数组，count 应与数组长度一致。')
    canvas = Image.new('RGBA', tuple(size))
    scale = 4
    for index, shape in enumerate(shapes):
        kind = shape.get('t') if isinstance(shape, dict) else None
        if kind not in ('circle', 'ellipse', 'line'):
            raise ValueError(f'GEIMG 第 {index+1} 项需要 circle、ellipse 或 line。')
        fields = ('x', 'y', 'r') if kind == 'circle' else ('x', 'y', 'rx', 'ry', 'a')
        if any(type(shape.get(k)) not in (int, float) or not math.isfinite(shape[k]) for k in fields):
            raise ValueError(f'GEIMG 第 {index+1} 项缺少有效坐标、半轴或弧度。')
        cx, cy = shape['x'], shape['y']
        rx, ry, angle = (shape['r'], shape['r'], 0) if kind == 'circle' else (
            shape['rx'], shape['ry'], shape['a'])
        color = shape.get('rgba')
        if (min(rx, ry) <= 0 or not isinstance(color, list) or len(color) != 4
                or any(type(v) is not int or not 0 <= v <= 255 for v in color)):
            raise ValueError(f'GEIMG 第 {index+1} 项需要正半径及四个 RGBA 字节。')
        if color[3] == 0:
            continue
        co, si = math.cos(angle), math.sin(angle)
        ex, ey = math.hypot(rx * co, ry * si), math.hypot(rx * si, ry * co)
        x0, x1 = math.floor(max(0, cx - ex)), math.ceil(min(size[0], cx + ex))
        y0, y1 = math.floor(max(0, cy - ey)), math.ceil(min(size[1], cy + ey))
        if x0 >= x1 or y0 >= y1:
            continue
        # Each horizontal subpixel scan intersects the rotated ellipse in an interval.
        # Fill only its clipped bounding box to keep the working surface local.
        width, height = x1 - x0, y1 - y0
        mask = Image.new('L', (width * scale, height * scale))
        draw = ImageDraw.Draw(mask)
        for row in range(height * scale):
            v = ((row + 0.5) / scale + y0 - cy) / ey
            if abs(v) >= 1:
                continue
            center = (cx - x0) + v * (rx * co * (rx * si / ey) - ry * si * (ry * co / ey))
            half = rx * (ry / ey) * math.sqrt(1 - v * v)
            left = math.ceil(max(0, (center - half) * scale - 0.5))
            right = math.floor(min(width * scale - 1, (center + half) * scale - 0.5))
            if left <= right:
                draw.line((left, row, right, row), fill=color[3])
        tile = Image.new('RGBA', (width, height), tuple(color))
        tile.putalpha(mask.resize(tile.size, Image.Resampling.BOX))
        canvas.alpha_composite(tile, dest=(x0, y0))
    return canvas


def native_ellipses(spec, size):
    """Lower validated source shapes to tinted, rotated image instances in drawing order."""
    colors = {}
    ellipses = []
    for shape in spec['shapes']:
        color = tuple(shape['rgba'])
        if color[3] == 0:
            continue
        cx, cy = shape['x'], shape['y']
        rx, ry, angle = ((shape['r'], shape['r'], 0) if shape['t'] == 'circle' else
                         (shape['rx'], shape['ry'], shape['a']))
        co, si = math.cos(angle), math.sin(angle)
        ex = math.hypot(rx * co, ry * si)
        ey = math.hypot(rx * si, ry * co)
        if cx + ex <= 0 or cx - ex >= size[0] or cy + ey <= 0 or cy - ey >= size[1]:
            continue
        # Native image controls draw outside the source canvas unless separately masked.
        if cx - ex < 0 or cy - ey < 0 or cx + ex > size[0] or cy + ey > size[1]:
            return None
        index = colors.setdefault(color, len(colors) + 1)
        ellipses.append([cx - rx, cy - ry, 2 * rx, 2 * ry, index, -math.degrees(angle)])
    return {'palette': [list(color) for color in colors], 'ellipses': ellipses}

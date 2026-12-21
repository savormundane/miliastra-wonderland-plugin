"""Terrain for a level made in one run.

A scene may carry `"environment": {"terrain": [...]}`. When `produce` writes the scene into a
new level, each terrain region becomes a `set_terrain_cells` edit of the level's terrain grid
(5 m cells, 2.5 m layers). The time of day is not written: the sky of a level made by
`produce` stores its own sun angles, a form whose hour field is not calibrated yet.
Regions are given in metres on the ground (`from_m` and `to_m` as [x, z]) and heights as the
top of the ground and of the water, so they line up with the objects of the same scene.
"""
import math

from authoring_io import schema

CELL = 5.0
LAYER = 2.5
MATERIALS = ('grass', 'tile', 'sand', 'stone_wall', 'snow')
SLOPES = ('flat', '+x', '-x', '+z', '-z')
# The grid of a level made by `produce`: 20 x 20 cells of 5 m around the origin, ground top at 0.
DEFAULT_ORIGIN = (-547.5, -2.5, -547.5)
DEFAULT_INDEX = (100, 119)
PREVIEW_COLOURS = {'grass': (110, 150, 80), 'tile': (176, 170, 160), 'sand': (214, 196, 150),
                   'stone_wall': (140, 136, 128), 'snow': (236, 240, 244)}
WATER = (80, 140, 190)


def _height(value, label, low):
    if type(value) not in (int, float) or value < low or value > 47.5 or abs(value / LAYER - round(value / LAYER)) > 1e-6:
        raise ValueError(f'{label} 需为 2.5 米的整数倍，范围 {low}–47.5')
    return round(value / LAYER)


def normalize(environment, label='environment'):
    """Checked copy: terrain regions with layers worked out from heights."""
    schema(environment, ('terrain',), ('terrain',))
    out = {}
    regions = environment['terrain']
    if not isinstance(regions, list):
        raise ValueError(label + '.terrain 需为区域列表')
    out['terrain'] = []
    for i, region in enumerate(regions):
        where = f'{label}.terrain[{i}]'
        schema(region, ('from_m', 'to_m', 'top_m', 'water_top_m', 'material', 'path', 'slope'), ('from_m',))
        corners = []
        for key in ('from_m', 'to_m'):
            value = region.get(key, region['from_m'])
            if not isinstance(value, list) or len(value) != 2 or any(type(v) not in (int, float) for v in value):
                raise ValueError(f'{where}.{key} 需为地面上的 [x, z] 米')
            corners.append([float(v) for v in value])
        row = {'from_m': corners[0], 'to_m': corners[1]}
        if 'top_m' in region:
            row['layers'] = _height(region['top_m'], where + '.top_m', -2.5) + 1
        if 'water_top_m' in region:
            top = region.get('top_m', 0.0)
            water = _height(region['water_top_m'], where + '.water_top_m', -2.5) + 1 - (row.get('layers', 1))
            if water < 1:
                raise ValueError(where + '.water_top_m 要高于地面顶部 top_m')
            row['water_layers'] = water
            row.setdefault('layers', _height(top, where + '.top_m', -2.5) + 1)
        if 'material' in region:
            if region['material'] not in MATERIALS:
                raise ValueError(where + '.material 只能是 ' + '、'.join(MATERIALS))
            row['material'] = region['material']
        if 'path' in region:
            if type(region['path']) is not bool:
                raise ValueError(where + '.path 需为 true 或 false')
            row['path'] = region['path']
        if 'slope' in region:
            if region['slope'] not in SLOPES:
                raise ValueError(where + '.slope 只能是 ' + '、'.join(SLOPES))
            row['slope'] = region['slope']
        if len(row) == 2:
            raise ValueError(where + ' 至少要改高度、水面、材质、道路或斜坡中的一项')
        out['terrain'].append(row)
    return out


def _span(a, b, origin):
    """Cells whose centres lie in [a, b]; the one cell under the middle when none does."""
    lo, hi = sorted((a, b))
    first = math.ceil((lo - origin) / CELL - 1e-9)
    last = math.floor((hi - origin) / CELL + 1e-9)
    if first > last:
        first = last = math.floor(((lo + hi) / 2 - origin) / CELL + 0.5)
    return first, last


def cells(region, origin=DEFAULT_ORIGIN):
    """Cell index box ([x0, z0], [x1, z1]) that a region covers: every cell whose centre lies in it,
    or the cell under it for a region smaller than one cell."""
    x0, x1 = _span(region['from_m'][0], region['to_m'][0], origin[0])
    z0, z1 = _span(region['from_m'][1], region['to_m'][1], origin[2])
    return [x0, z0], [x1, z1]


def terrain_op(environment, terrain_id, origin):
    """The `set_terrain_cells` operation for the regions, later regions winning where they overlap."""
    chosen = {}
    for region in environment['terrain']:
        (x0, z0), (x1, z1) = cells(region, origin)
        change = {k: region[k] for k in ('layers', 'water_layers', 'material', 'path', 'slope') if k in region}
        for x in range(x0, x1 + 1):
            for z in range(z0, z1 + 1):
                chosen.setdefault((x, z), {}).update(change)
    edits = [{'index': [x, z], **change} for (x, z), change in sorted(chosen.items())]
    return {'op': 'set_terrain_cells', 'terrain_id': terrain_id, 'version': '7.2', 'mode': 'beyond', 'cells': edits}


def preview_parts(environment):
    """Boxes standing for the edited cells in the sketches, on the default grid of a new level."""
    parts = []
    op = terrain_op(environment, 0, DEFAULT_ORIGIN)
    edited = {tuple(cell['index']) for cell in op['cells']}
    low, high = DEFAULT_INDEX
    rgb = PREVIEW_COLOURS['grass']
    # The untouched grass around them, one box per run of cells in a row, so the edits read in context.
    for z in range(low, high + 1):
        x = low
        while x <= high:
            if (x, z) in edited:
                x += 1
                continue
            end = x
            while end + 1 <= high and (end + 1, z) not in edited:
                end += 1
            parts.append({'template_id': 10009001, 'rotation_deg': [0, 0, 0],
                          'position_m': [DEFAULT_ORIGIN[0] + CELL * (x + end) / 2, DEFAULT_ORIGIN[1] - LAYER / 2,
                                         DEFAULT_ORIGIN[2] + CELL * z],
                          'scale': [CELL * (end - x + 1), 2 * LAYER, CELL],
                          'colour': {'rgb': (rgb[0] << 16) | (rgb[1] << 8) | rgb[2], 'opacity': 100.0, 'blend': 'cover'}})
            x = end + 1
    for cell in op['cells']:
        x, z = (DEFAULT_ORIGIN[0] + CELL * cell['index'][0], DEFAULT_ORIGIN[2] + CELL * cell['index'][1])
        layers = cell.get('layers', 1)
        bottom = DEFAULT_ORIGIN[1] - LAYER  # draw a little below the lowest layer so a dug cell still shows
        top = DEFAULT_ORIGIN[1] + LAYER * layers
        rgb = PREVIEW_COLOURS[cell.get('material', 'grass')]
        if top > bottom:
            parts.append({'template_id': 10009001, 'position_m': [x, (top + bottom) / 2, z], 'rotation_deg': [0, 0, 0],
                          'scale': [CELL, top - bottom, CELL],
                          'colour': {'rgb': (rgb[0] << 16) | (rgb[1] << 8) | rgb[2], 'opacity': 100.0, 'blend': 'cover'}})
        water = cell.get('water_layers', 0)
        if water:
            parts.append({'template_id': 10009001, 'position_m': [x, top + LAYER * water / 2, z],
                          'rotation_deg': [0, 0, 0], 'scale': [CELL, LAYER * water, CELL],
                          'colour': {'rgb': (WATER[0] << 16) | (WATER[1] << 8) | WATER[2], 'opacity': 100.0,
                                     'blend': 'cover'}})
    return parts

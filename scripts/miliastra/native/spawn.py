"""Notice a spawn point that starts the player inside whitebox solids, and suggest a free place.

A new level spawns players at the origin, which is also where a showpiece usually stands. This only tells:
the level is written as described, since starting inside something can be what the creator wants.
Whitebox shapes are tested; of official models the plugin knows the outer box, not whether it is hollow.
"""
import math

from level_inventory import container, fields, unique, vals
from miliastra.native.coplanar import _rotate
from miliastra.native.core import get
from miliastra.native.scene_settings import CELL_METRES, point_settings, spawn_references, terrain_settings

RADIUS, HEIGHT = 0.35, 1.8   # metres of room a standing character needs
ROOM = 0.8                   # metres of free space around a place the plugin suggests
WIDE = 3.0                   # metres across from which a part under the spawn counts as a floor
STEP = 0.45                  # metres above the ground up to which a part is floor, not an obstacle
SOLE = 0.06                  # a sole this deep in a floor is contact, not overlap
BOX, SPHERE, CONE = 10009001, 10009002, 10009009
SIDES = {10009004: 3, 10009005: 5, 10009006: 3, 10009007: 5}
TAPERED = (10009006, 10009007, CONE)
SHAPES = {BOX, SPHERE, 10009008, CONE, *SIDES}


def solid(part):
    """A part as (name, template, position, axes, scale, low corner, high corner)."""
    axes = [_rotate(axis, part['rotation_deg']) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    position, scale = part['position_m'], [abs(v) for v in part['scale']]
    half = [sum(abs(axes[j][i]) * scale[j] / 2 for j in range(3)) for i in range(3)]
    return (part.get('owner') or part.get('name', ''), part['template_id'], position, axes, scale,
            [position[i] - half[i] for i in range(3)], [position[i] + half[i] for i in range(3)])


def holds(item, point):
    """Whether a whitebox part contains a world point."""
    _, template, position, axes, scale, low, high = item
    if any(point[i] < low[i] or point[i] > high[i] for i in range(3)):
        return False
    d = [point[i] - position[i] for i in range(3)]
    x, y, z = (sum(axes[j][i] * d[i] for i in range(3)) / scale[j] for j in range(3))
    if abs(y) > 0.5 or abs(x) > 0.5 or abs(z) > 0.5:
        return False
    if template == BOX:
        return True
    if template == SPHERE:
        return x * x + y * y + z * z <= 0.25
    reach = 0.5 * (0.5 - y) if template in TAPERED else 0.5
    if template not in SIDES:
        return math.hypot(x, z) <= reach
    n = SIDES[template]  # a regular polygon with one corner at -Z
    return all(x * math.sin(a) - z * math.cos(a) <= reach * math.cos(math.pi / n)
               for a in ((2 * i + 1) * math.pi / n for i in range(n)))


def blockers(solids, feet, radius=RADIUS):
    """The parts within `radius` of a character standing at `feet`."""
    x, y, z = feet
    near = [s for s in solids if s[5][0] <= x + radius and s[6][0] >= x - radius and s[5][2] <= z + radius
            and s[6][2] >= z - radius and s[5][1] <= y + HEIGHT and s[6][1] >= y + SOLE]
    spots = [(r * math.sin(a), r * math.cos(a)) for r in (RADIUS / 2, RADIUS, radius) for a in
             (i * math.pi / 6 for i in range(12))] + [(0.0, 0.0)]
    levels = [SOLE + (HEIGHT - SOLE) * i / 12 for i in range(13)]
    return [s for s in near if any(holds(s, (x + dx, y + up, z + dz)) for up in levels for dx, dz in spots)]


def standing_height(solids, x, z, floor, radius=RADIUS):
    """The lowest height from `floor` up where a character has room over (x, z); None when there is none."""
    tops = sorted(s[6][1] for s in solids if s[5][0] <= x <= s[6][0] and s[5][2] <= z <= s[6][2] and s[6][1] > floor)
    return next((h for h in [floor, *tops] if not blockers(solids, (x, h, z), radius)), None)


def _terrain(root):
    cells = {}
    for record in vals(fields(unique(root, 7, default=b'')), 1):
        for cell in terrain_settings(record)['cells']:
            if cell['water_top_m'] is None and not cell['slope']:
                cells[tuple(math.floor(v / CELL_METRES) for v in cell['center_xz_m'])] = cell['top_m']
    return lambda x, z: cells.get((math.floor(x / CELL_METRES), math.floor(z / CELL_METRES)))


def _yaw(at, target):
    # Yaw 0 looks along +Z: the official templates turn their spawns towards the middle of the map this way.
    return round(math.degrees(math.atan2(target[0] - at[0], target[2] - at[2])) % 360, 2)


def _free_place(solids, ground, x0, z0):
    """(position, rotation) of a free place looking at what stands at (x0, z0), its +Z front first."""
    floor = ground(x0, z0) or 0.0
    height = standing_height(solids, x0, z0, floor, ROOM)
    over = [s for s in solids if s[5][0] <= x0 <= s[6][0] and s[5][2] <= z0 <= s[6][2] and s[6][1] > floor]
    if height is not None and all(min(s[6][0] - s[5][0], s[6][2] - s[5][2]) >= WIDE and s[6][1] <= height for s in over):
        return [x0, round(height + 0.05, 2), z0], None  # only a floor is in the way: stand on it
    # Look at the whole object, not at the plinth under it.
    middle = [s for s in solids if s[5][0] <= x0 + 1 and s[6][0] >= x0 - 1 and s[5][2] <= z0 + 1 and s[6][2] >= z0 - 1]
    owners = {s[0] for s in middle if s[6][1] > floor + STEP} or {s[0] for s in middle}
    shown = [s for s in solids if s[0] in owners]
    low = [min(s[5][i] for s in shown) for i in range(3)]
    high = [max(s[6][i] for s in shown) for i in range(3)]
    centre = [(low[i] + high[i]) / 2 for i in range(3)]
    view = max(4.0, 0.8 * (high[1] - floor))
    for gap in (view, view * 0.6, view * 1.5, 2.0):
        for x, z in ((centre[0], high[2] + gap), (high[0] + gap, centre[2]), (low[0] - gap, centre[2]),
                     (centre[0], low[2] - gap)):
            floor = ground(x, z)
            height = None if floor is None else standing_height(solids, x, z, floor, ROOM)
            if height is not None:
                at = [round(x, 2), round(height + 0.05, 2), round(z, 2)]
                return at, [0.0, _yaw(at, centre), 0.0]
    return None, None


def notices(raw, parts):
    """One note for each spawn point where the player would overlap whitebox parts."""
    _, root = container(raw)
    solids = [solid(p) for p in parts if p.get('solid', True) and p['template_id'] in SHAPES]
    level = unique(root, 11, default=b'')
    named = spawn_references(level)
    found = []
    for record in vals(fields(get(level, 5, default=b'')), 1):
        point = point_settings(record, named)
        hit = blockers(solids, point['position_m']) if point['spawn'] else []
        if not hit:
            continue
        names = '、'.join(dict.fromkeys(s[0] for s in hit))
        x, y, z = (round(v, 2) for v in point['position_m'])
        note = {'position_m': [x, y, z], 'inside': names,
                'note': f'出生点 {[x, y, z]} 和「{names}」重叠，玩家进关卡可能走不动。不是有意这样的话，用 spawn 换个位置'}
        position, rotation = _free_place(solids, _terrain(root), x, z)
        if position is not None:
            note['suggestion'] = {'position_m': position, **({'rotation_deg': rotation} if rotation else {})}
        found.append(note)
    return found

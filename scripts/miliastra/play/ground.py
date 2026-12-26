"""What a character can stand on and what stands in its way, as far as the level file tells.

Placed whiteboxes are read from the level, where the running level has them now. An upright flat box carries a
character; every other solid shape only blocks, by its outer box. Flat land of the terrain carries too. Something that
moves cannot be stood on. Official models are not whiteboxes: of them only the outer box is known, not whether one can
walk through, so a level with them in it, or with sloped land or water, is walked without looking at the ground.
"""
import math

from level_inventory import container, fields, unique, vals
from miliastra.native.scene_settings import CELL_METRES, terrain_settings
from miliastra.native.spawn import BOX, HEIGHT, RADIUS, SOLE, STEP, solid

STRIDE = .10                    # metres between two looks at the ground
SPEED = 4.                      # metres a second
EPS = 1e-6
FOOT = [(0, 0)] + [(RADIUS * .8 * math.cos(i * math.pi / 4), RADIUS * .8 * math.sin(i * math.pi / 4)) for i in range(8)]


def _terrain(raw):
    """A function from (x, z) to the height of flat land there, or None when some land is not flat."""
    _, root = container(raw)
    cells, uneven = {}, False
    for record in vals(fields(unique(root, 7, default=b'')), 1):
        for cell in terrain_settings(record)['cells']:
            if cell['water_top_m'] is not None or cell['slope']:
                uneven = True
            else:
                cells[tuple(math.floor(v / CELL_METRES) for v in cell['center_xz_m'])] = cell['top_m']
    if uneven:
        return None
    return lambda x, z: cells.get((math.floor(x / CELL_METRES), math.floor(z / CELL_METRES)))


class Ground:
    """The ground of one running level. `unknown` says why it cannot be looked at."""

    def __init__(self, world):
        from miliastra.native.world import read_world

        self.world, self.unknown = world, None
        raw = world.book.raw
        self.shapes = read_world(raw)
        placed = [unit for unit in world.units.values() if unit.kind == 'object' and unit.record is not None]
        strange = [unit.name for unit in placed if unit.id not in self.shapes]
        self.land = _terrain(raw)
        if strange:
            self.unknown = f"关卡里有不是白盒的模型（{'、'.join(dict.fromkeys(strange[:3]))}），没有核对脚下和挡路"
        elif self.land is None:
            self.unknown = '关卡的地形有坡或水面，没有核对脚下和挡路'
        self.frame = self.parts = None

    def _parts(self):
        """(low corner, high corner, middle, flat footprint or None, owner, part) of every solid part as it stands now."""
        from miliastra.native.world import world_parts

        units = self.world.units
        key = tuple((ident, units[ident].pos, units[ident].rot, getattr(units[ident], 'solid', None), bool(units[ident].movers))
                    for ident in self.shapes if ident in units)
        if key == self.frame:
            return self.parts
        here = {ident: self.shapes[ident] for ident in self.shapes if ident in units}
        poses = {ident: {'position_m': list(units[ident].pos), 'rotation_deg': list(units[ident].rot)} for ident in here}
        found = []
        for part in world_parts(here, transforms=poses):
            unit = units[part['entity_id']]
            switched = getattr(unit, 'solid', None)
            if switched is False or not (part['solid'] if switched is None else True):
                continue
            _, shape, pos, axes, scale, low, high = solid(part)
            flat = shape == BOX and any(abs(axis[1]) > 1 - 1e-10 for axis in axes) and not unit.movers
            plane = [(a[0], a[2], length / 2) for a, length in zip(axes, scale) if abs(a[1]) < 1e-5]
            found.append((low, high, pos, plane if flat and len(plane) == 2 else None, part['entity_id'], part['part_id']))
        self.frame, self.parts = key, found
        return found

    def stand(self, x, z, height, start=False):
        """(height, 'clear', what carries) where a character can stand at (x, z), else (None, why, what blocks)."""
        tops, near = [], []
        for lo, hi, pos, axes, owner, part in self._parts():
            if lo[0] > x + RADIUS or hi[0] < x - RADIUS or lo[2] > z + RADIUS or hi[2] < z - RADIUS \
                    or hi[1] < height - (1.25 if start else STEP) or lo[1] > height + HEIGHT + STEP:
                continue
            if axes:
                uv = [(a, b, a * (x - pos[0]) + b * (z - pos[2]), length) for a, b, length in axes]
                if sum(max(0., abs(u) - length) ** 2 for a, b, u, length in uv) > RADIUS ** 2:
                    continue
                if hi[1] <= height + STEP + EPS:
                    tops.append((hi[1], owner, uv))
            near.append((lo[1], hi[1], owner, part))
        covers = []
        for dx, dz in FOOT:
            hits = [(y, owner) for y, owner, uv in tops if all(abs(u + dx * a + dz * b) <= limit + EPS for a, b, u, limit in uv)]
            land = self.land(x + dx, z + dz) if self.land else None
            if land is not None and height - (1.25 if start else STEP) <= land <= height + STEP + EPS:
                hits.append((land, None))
            if not hits:
                return None, 'gap', set()
            covers.append(max(hits, key=lambda row: row[0]))
        # The edge of the body meets a low step before a foot does: it steps up onto it.
        y = max([row[0] for row in tops] + [row[0] for row in covers])
        if y - min(row[0] for row in covers) > STEP + EPS:
            return None, 'step', set()
        blocked = [(owner, part) for lo, hi, owner, part in near if lo < y + HEIGHT and hi > y + SOLE]
        if blocked:
            return None, 'obstacle', set(blocked)
        return y, 'clear', {owner for _, owner in covers if owner is not None}

    def named(self, found):
        """What blocks, by name, for a report."""
        rows = []
        for ident, part in sorted(found, key=lambda row: (row[0], row[1] or 0)):
            shape = self.shapes[ident]
            row = {'name': shape['name'], 'entity_id': ident}
            if part is not None:
                row.update(part_id=part, part=next(p['name'] for p in shape['parts'] if p['id'] == part))
            rows.append(row)
        return rows


__all__ = ['Ground', 'SPEED', 'STRIDE']

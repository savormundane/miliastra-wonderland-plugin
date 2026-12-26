"""Observed state of placed whiteboxes and one-shot motion devices in a GIL trial."""
from functools import cached_property
import math
import struct

from miliastra.native.mounted import CoverageGap, only
from miliastra.native.scene_edits import read_path_movers
from miliastra.native.world import read_world, world_parts


def decimal_duration(waypoints):
    """Sum the shortest decimal durations that round to the actual float32s.

    Each waypoint is stored separately. Rounding the sum to float32 can put
    the requested endpoint in a different bin, even for 0.1 + 0.6 + 0.2.
    Only advance the clock to the stored deadline once this boundary is reached.
    """
    def decimal(seconds):
        for precision in range(1, 10):
            value = float(format(seconds, f'.{precision}g'))
            if struct.unpack('<f', struct.pack('<f', value))[0] == seconds:
                return value
        return seconds
    return math.fsum(decimal(point['seconds']) for point in waypoints)


def offset(steps, elapsed):
    before = {'rotation_deg': [0, 0, 0], 'position_m': [0, 0, 0]}
    for point in steps:
        if elapsed < point['seconds']:
            t = max(0, elapsed / point['seconds'])
            return {key: [a + (b - a) * t for a, b in zip(before[key], point[key])]
                    for key in ('rotation_deg', 'position_m')}
        elapsed -= point['seconds']
        before = point
    return before


class Space:
    def __init__(self, actions):
        self.actions = actions
        self.server = actions.server
        self.paths = {}
        self.active = set()

    @cached_property
    def world(self):
        return read_world(self.server.scene_data, self.server.scene_objects)

    def start(self, owner, name):
        entity = self.server.scene_objects.get(('entity', owner))
        if (not entity or entity['static'] or entity['transform']['space'] != 'world'
                or owner in self.paths or owner in self.server.linear_motions):
            raise CoverageGap('仅支持放置在世界中的动态物件首次启动一段路径')
        try:
            paths = read_path_movers(self.server.scene_data, owner)
        except ValueError as exc:
            raise CoverageGap('无法从成品核实运动器。' + str(exc)) from exc
        motion = only([m for m in paths if m['name'] == name], '目标运动器 ' + str(name))
        if motion['loop'] != 'once' or any(m['active'] for m in paths):
            raise CoverageGap('暂时只检查等待启动、播完即停的运动器')
        duration = math.fsum(s['seconds'] for s in motion['waypoints'])
        self.paths[owner] = dict(motion, start=self.actions.time, due=self.actions.time + duration,
                                 boundary=decimal_duration(motion['waypoints']))
        self.active.add(owner)
        self.actions.log('motion_start', entity=owner, name=name, seconds=duration,
                         waypoints=motion['waypoints'])

    def end_time(self, end):
        requested = end
        for owner in self.active:
            path = self.paths[owner]
            if requested < path['due'] and requested + 1e-10 >= path['start'] + path['boundary']:
                end = max(end, path['due'])
        return end

    def fire(self):
        for owner in sorted(self.active):
            path = self.paths[owner]
            if not self.actions.finished and path['due'] <= self.actions.time:
                self.active.remove(owner)
                self.actions.log('motion_stop', entity=owner, name=path['name'])
                yield from self.actions.dispatch(owner, 89, {'name': path['name']})

    def pose(self, ident):
        from model_preview import compose

        base = self.server.scene_objects['entity', ident]['transform']
        point, turn = base['position_m'], base['rotation_deg']
        if ident in self.paths:
            path = self.paths[ident]
            delta = offset(path['waypoints'], self.actions.time - path['start'])
            point = [a + b for a, b in zip(point, delta['position_m'])]
            turn = compose(turn, delta['rotation_deg'])
        elif ident in self.server.linear_motions:
            point = self.server.position_m(ident)
        return {'position_m': point, 'rotation_deg': turn}

    def state(self, ident):
        return {**self.pose(ident),
                'visible': self.server.model_visibility.get(ident, True),
                'collision': self.actions.collision.get(ident, self.world[ident]['look'].get('solid')),
                'moving': ident in self.active or self.linear(ident)}

    def linear(self, ident):
        motion = self.server.linear_motions.get(ident)
        return bool(motion and self.actions.time < motion['time'] + motion['seconds'])

    def observe(self, names):
        if not isinstance(names, dict):
            raise ValueError('物件检查需写明物件名及要核对的属性')
        return {name: self.state(only((i for i, p in self.world.items() if p['name'] == name),
                                      '物件 ' + name)) for name in names}

    def parts(self):
        """Visibility and collision switches are independent. Keep invisible solids."""
        placements = {i: self.pose(i) for i in self.paths.keys() | self.server.linear_motions.keys()}
        for part in world_parts(self.world, transforms=placements):
            owner = part['entity_id']
            if self.actions.collision.get(owner) is False:
                part['solid'] = False
            elif self.actions.collision.get(owner) and part['part_id'] is None:
                part['solid'] = True
            part['visible'] = self.server.model_visibility.get(owner, True)
            yield part

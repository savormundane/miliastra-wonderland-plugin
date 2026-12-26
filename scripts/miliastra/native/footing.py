"""A conservative walking probe over placed whiteboxes, not the host physics engine."""
import math

from miliastra.native.mounted import CoverageGap, only
from miliastra.native.scene import typed_record
from miliastra.native.scene_edits import read_path_movers
from miliastra.native.spawn import BOX, HEIGHT, RADIUS, SOLE, STEP, solid

STRIDE = .10
SPEED = 4.
EPS = 1e-6
FOOT = [(0, 0)] + [(RADIUS * .8 * math.cos(i * math.pi / 4),
                    RADIUS * .8 * math.sin(i * math.pi / 4)) for i in range(8)]


def check_world(space):
    entities = {i for (kind, i) in space.server.scene_objects if kind == 'entity'}
    if not entities or entities != space.world.keys():
        raise CoverageGap('存在无法读回完整形状的摆放物件，无法验证步行')
    if sum(len(e['parts']) for e in space.world.values()) > 1024:
        raise CoverageGap('本地步行仅校准了至多 1024 个部件的场景')
    for ident, owner in space.world.items():
        actual = space.server.scene_objects['entity', ident]
        if len(actual.get('decorations', ())) > sum(p['id'] is not None for p in owner['parts']):
            raise CoverageGap('物件含未覆盖的装饰，无法验证步行 ' + owner['name'])
    moving, following = space.actions.mounted.motion_targets
    if following & entities:
        raise CoverageGap('暂不验证带跟随运动的物件')
    for ident in moving & entities:
        try:
            if any(m['active'] for m in read_path_movers(space.server.scene_data, ident)):
                raise CoverageGap('尚未校准开局自动播放的运动')
        except ValueError as exc:
            raise CoverageGap(f'无法确认 {ident} 的初始运动。{exc}') from exc


def motion_targets(rows, parents, templates):
    targets = {4: set(), 9: set()}
    for ident, record in rows.items():
        template = templates.get(parents.get(ident))
        for kind in (4, 9):
            local = typed_record(record, 7, kind, strict=True)
            if local is not None or (template and typed_record(template, 8, kind, strict=True) is not None):
                targets[kind].add(ident)
    return targets[4], targets[9]


class Floor:
    """Require support at nine foot samples and free headroom at each stride.

    Upright flat boxes can support the walker (including a quarter-turned
    drawbridge). Other shapes only obstruct, using their enclosing bounds.
    """

    def __init__(self, space):
        self.parts = []
        for part in space.parts():
            if part['solid'] is None:
                raise CoverageGap('没有可确认的物件碰撞开关')
            if not part['solid']:
                continue
            owner = part['entity_id']
            _, shape, pos, axes, scale, low, high = solid(part)
            flat = shape == BOX and any(abs(axis[1]) > 1 - 1e-10 for axis in axes)
            if owner in space.active or space.linear(owner):
                flat = False
            # Test a horizontal disk against the oriented footprint of each box.
            plane = [(a[0], a[2], length / 2) for a, length in zip(axes, scale) if abs(a[1]) < 1e-5]
            self.parts.append((low, high, pos, plane if flat and len(plane) == 2 else None, owner, part['part_id']))

    def land(self, x, z, height, *, initial=False):
        tops, near = [], []
        for lo, hi, pos, axes, owner, part in self.parts:
            if (lo[0] > x + RADIUS or hi[0] < x - RADIUS or lo[2] > z + RADIUS
                    or hi[2] < z - RADIUS or hi[1] < height - (1.25 if initial else STEP)
                    or lo[1] > height + HEIGHT + STEP):
                continue
            if axes:
                uv = [(a, b, a * (x - pos[0]) + b * (z - pos[2]), length)
                      for a, b, length in axes]
                if sum(max(0., abs(u) - length) ** 2 for a, b, u, length in uv) > RADIUS ** 2:
                    continue
                if hi[1] <= height + STEP + EPS:
                    tops.append((hi[1], owner, uv))
            near.append((lo[1], hi[1], owner, part))
        covers = []
        for dx, dz in FOOT:
            hits = [(y, owner) for y, owner, uv in tops if all(
                abs(u + dx * a + dz * b) <= limit + EPS for a, b, u, limit in uv)]
            if not hits:
                return None, 'gap', set()
            covers.append(max(hits))
        # Lift the leading edge when the body first meets a low step. The
        # outside of the disk can meet a plank before one of its foot samples.
        y = max(p[0] for p in tops)
        if y - min(p[0] for p in covers) > STEP + EPS:
            return None, 'step', set()
        blockers = [(owner, part) for lo, hi, owner, part in near if lo < y + HEIGHT and hi > y + SOLE]
        if blockers:
            return None, 'obstacle', blockers
        return y, 'clear', {ident for _, ident in covers}


class Walker:
    def __init__(self, trial):
        self.trial = trial
        self.space = trial.actions.space
        check_world(self.space)
        self.frame = None
        self.floor = None

    def ground(self):
        space = self.space
        key = (space.actions.time if space.active or space.server.linear_motions else None,
               tuple(space.active), tuple(space.paths), tuple(space.actions.collision.items()))
        if self.frame != key:
            self.frame, self.floor = key, Floor(space)
        return self.floor

    def blockers(self, hits):
        result = []
        for ident, part in sorted(hits, key=lambda hit: (hit[0], hit[1] or 0)):
            owner = self.space.world[ident]
            obj = {'name': owner['name'], 'entity_id': ident}
            if part is not None:
                obj.update(part_id=part, part=next(p['name'] for p in owner['parts'] if p['id'] == part))
            result.append(obj)
        return result

    def destination(self, target):
        if isinstance(target, str):
            if target == '@spawn':
                point = self.trial.level.spawn
            else:
                point = only((b.center for b in self.trial.level.boxes.values() if b.name == target),
                             '触发区 ' + target)
            return point[0], point[2]
        if (not isinstance(target, list) or len(target) != 2 or
                any(type(v) not in (int, float) or not -1e5 < v < 1e5 for v in target)):
            raise ValueError('步行目标需要明确的触发区名称或水平坐标 [x, z]')
        return target

    def walk(self, player, target, *, advance=True):
        trial, space = self.trial, self.space
        x, h, z = trial.positions[player]
        tx, tz = self.destination(target)
        distance = math.hypot(tx - x, tz - z)
        if distance > 100:
            raise CoverageGap('单段本地步行最长 100 米')
        if trial.actions.finished:
            raise ValueError('此局已结束')
        y, status, supports = self.ground().land(x, z, h, initial=True)
        if y is None:
            names = '、'.join(obj.get('part', obj['name']) for obj in self.blockers(supports))
            why = f'身体与「{names}」重叠' if names else '没有可验证的落脚处'
            raise CoverageGap(f'步行起点 [{x:.2f}, {z:.2f}] {why}')
        count = max(1, math.ceil(distance / STRIDE))
        dt = distance / (count * SPEED) if advance else 0.
        reached = False
        blocked = {}
        for index in range(1, count + 1):
            if dt:
                at = trial.positions[player]
                trial.wait(dt)
                if trial.actions.finished or at != trial.positions[player]:
                    status = 'settled' if trial.actions.finished else 'teleported'
                    break
            ax = x + (tx - x) * index / count
            az = z + (tz - z) * index / count
            y, status, under = self.ground().land(ax, az, y)
            if y is None:
                blocked = {'blocked_at_m': [ax, az], 'blocked_by': self.blockers(under)}
                break
            supports.update(under)
            end = [ax, y + .02, az]
            first_event = len(trial.actions.events)
            interrupted = trial.move(player, end)
            if interrupted:
                reached = isinstance(target, str) and any(
                    e['kind'] == 'enter' and e['box'] == target and e['player'] == player
                    for e in trial.actions.events[first_event:])
                status = interrupted
                break
            reached = index == count
        if reached and status == 'clear' and isinstance(target, str) and target != '@spawn':
            if not any(trial.level.boxes[i].name == target for i in trial.inside[player]):
                reached, status = False, 'missed'
        result = {'reached': reached, 'reason': status, **blocked,
                  'surfaces': sorted({space.world[i]['name'] for i in supports})}
        trial.actions.log('walk', player=player, target=target, position_m=trial.positions[player], **result)
        return result

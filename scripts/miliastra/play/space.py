"""Where units are: walking, movers, projectiles, and the areas that notice who comes in.

There is no ground and nothing blocks the way. Everything walks in straight lines, as high as the place it walks to.
"""
import math

from miliastra.play.values import NOWHERE, Fault, Rows, add, back, facing, flat, joined, sub, times, turned, unit as one_long

ENTERED, LEFT, STOPPED, WAYPOINT, OPTION, HIT_SEEN, TELEPORTED = 92, 91, 89, 177, 307, 253, 289
RUN = 5.2                                  # metres a second, a character that runs
TARGETS = ('character', 'object', 'creature')


def boxes(world_unit, area):
    """Middle, rotation and size of an area of a unit as it stands in the level."""
    k = world_unit.stretch or (world_unit.scale,) * 3
    offset = area.get('offset_m', NOWHERE)
    return add(world_unit.pos, turned(world_unit.rot, (offset[0] * k[0], offset[1] * k[1], offset[2] * k[2]))), k


def body(unit):
    """What of a unit touches areas: points along it and how thick it is around them."""
    source = unit.parts.get('trigger_source')
    if source and unit.kind not in ('character', 'creature'):
        found, k = [], None
        for area in source:
            middle, k = boxes(unit, area)
            size = area.get('size_m') or (area.get('radius_m', .5) * 2,) * 3
            found.append((middle, sum(size[n] * k[n] for n in range(3)) / 6))
        return found
    if unit.kind == 'character':
        return [(add(unit.pos, (0, height, 0)), .35) for height in (.35, .9, 1.45)]
    if unit.kind == 'creature':
        return [(add(unit.pos, (0, height * unit.scale, 0)), .5 * unit.scale) for height in (.5, 1.2)]
    return []


def within(holder, area, point, margin=0.0):
    middle, k = boxes(holder, area)
    away = back(holder.rot, sub(point, middle))
    if 'rotation_deg' in area:
        away = back(area['rotation_deg'], away)
    if 'radius_m' in area and 'height_m' not in area:
        return math.hypot(*away) <= area['radius_m'] * max(k) + margin
    if 'height_m' in area or 'radius_m' in area:
        radius, half = area.get('radius_m', .5) * max(k[0], k[2]), max(0.0, area.get('height_m', 1) * k[1] / 2)
        return math.hypot(away[0], away[2]) <= radius + margin and abs(away[1]) <= half + margin
    size = area.get('size_m', (1, 1, 1))
    return all(abs(away[n]) <= size[n] * k[n] / 2 + margin for n in range(3))


def longest(area):
    """How far an area goes at most from its middle."""
    size, radius, height = area.get('size_m'), area.get('radius_m'), area.get('height_m')
    if radius is not None or height is not None:
        return math.hypot(.5 if radius is None else radius, 0 if height is None else height / 2)
    return math.hypot(*(size or (1, 1, 1))) / 2


def span(unit, name, areas):
    """How far from where a unit stands these areas of it go, whichever way it is turned."""
    found = unit.spans.get(name)
    if found is None:
        k = max(map(abs, unit.stretch or (unit.scale,)))
        found = unit.spans[name] = max(((math.hypot(*area.get('offset_m', NOWHERE)) + longest(area)) * k for area in areas), default=0.0) + 1e-6
    return found


def girth(unit, points):
    """How far from where a unit stands what POINTS gives of it goes. Boxes grow by the thickness on every side, so their corners reach further."""
    found = unit.spans.get(points)
    if found is None:
        found = unit.spans[points] = max((math.dist(point, unit.pos) + thick * 1.7321 for point, thick in points(unit)), default=0.0) + 1e-6
    return found


def touches(holder, areas, unit):
    return any(within(holder, area, point, margin) for area in areas for point, margin in body(unit))


def near_line(a, b, point):
    """How far POINT is from the line between A and B."""
    way = sub(b, a)
    long = way[0] ** 2 + way[1] ** 2 + way[2] ** 2
    t = max(0.0, min(1.0, sum((point[n] - a[n]) * way[n] for n in range(3)) / long)) if long > 1e-12 else 0.0
    return math.dist(point, add(a, times(way, t)))


class Mover:
    """A 基础运动器 at work."""

    def __init__(self, unit, name, kind, seconds=0.0, **more):
        self.unit, self.name, self.kind, self.seconds, self.more = unit, name, kind, seconds, more
        self.gone, self.paused, self.start, self.turn = 0.0, False, unit.pos, unit.rot
        self.leg, self.ahead = 0, True
        self.at = None                        # when it last moved on

    def length(self):
        """How long it goes before it stops by itself, or None."""
        if self.kind == 'path':
            return sum(max(row.get('seconds', 0), 1e-3) for row in self.more['points']) if self.more.get('loop', 'once') == 'once' else None
        return self.seconds if self.seconds > 0 else None

    def step(self, dt, space):
        """Move on. True while it has further to go."""
        if self.paused:
            return True
        unit, more = self.unit, self.more
        left = self.seconds - self.gone if self.kind != 'path' else dt
        part = min(dt, max(0.0, left))
        self.gone += dt
        if self.kind == 'straight':
            space.move(unit, add(unit.pos, times(more['velocity'], part)))
        elif self.kind == 'spin':
            axis = more['axis']
            space.move(unit, unit.pos, add(unit.rot, times(axis, more['speed'] * part)))
        elif self.kind == 'to':
            share = min(1.0, self.gone / self.seconds) if self.seconds > 0 else 1.0
            goal, turn = more.get('goal'), more.get('turn')
            space.move(unit, add(self.start, times(sub(goal, self.start), share)) if goal is not None else unit.pos,
                       add(self.turn, tuple(((turn[n] - self.turn[n] + 180) % 360 - 180) * share for n in range(3))) if turn is not None else unit.rot)
        elif self.kind == 'path':
            return self._path(dt, space)
        return self.gone < self.seconds - 1e-6

    def _path(self, dt, space):
        points = self.more['points']
        spots = [(NOWHERE, NOWHERE)] + [(tuple(p.get('position_m', NOWHERE)), tuple(p.get('rotation_deg', NOWHERE))) for p in points]
        while dt > 1e-9:
            if not 0 <= self.leg < len(points):
                return False
            row = points[self.leg]
            seconds = max(row.get('seconds', 0), 1e-3)
            rest = seconds - self.gone_leg if hasattr(self, 'gone_leg') else seconds
            part = min(dt, rest)
            self.gone_leg = seconds - rest + part
            dt -= part
            share = self.gone_leg / seconds
            a, b = (spots[self.leg], spots[self.leg + 1]) if self.ahead else (spots[self.leg + 1], spots[self.leg])
            space.move(self.unit, add(self.start, turned(self.turn, add(a[0], times(sub(b[0], a[0]), share)))), add(self.turn, add(a[1], times(sub(b[1], a[1]), share))))
            if share < 1 - 1e-9:
                return True
            del self.gone_leg
            if row.get('tells_graph'):
                space.world.emit(self.unit, WAYPOINT, self.unit, self.unit.guid, self.name, 1, self.leg + 1)
            self.leg += 1 if self.ahead else -1
            loop = self.more.get('loop', 'once')
            if not 0 <= self.leg < len(points):
                if loop == 'restart':
                    self.leg = 0
                elif loop == 'bounce':
                    self.ahead = not self.ahead
                    self.leg = len(points) - 1 if not self.ahead else 0
                else:
                    return False
        return True


class Space:
    def __init__(self, world):
        self.world = world
        self.moving, self.shots, self.stirred, self.holders, self.walkers, self.hitters, self.following = {}, Rows(), Rows(), Rows(), {}, Rows(), Rows()

    def equip(self, unit):
        parts = unit.parts
        unit.triggers = {row.get('number', k): {'active': row.get('active', False), 'targets': row.get('targets') or list(TARGETS), 'area': row.get('area', ())} for k, row in enumerate(parts.get('triggers', ()), 1)}
        unit.inside = {number: Rows() for number in unit.triggers}
        unit.options = {row['number']: row.get('active', False) for row in parts.get('options', {}).get('items', ())}
        unit.follow, unit.velocity, unit.born, unit.touched, unit.shot = None, None, self.world.now, set(), None
        unit.source_on = True
        if unit.kind == 'player':
            revive = parts.get('revive') or {}
            unit.lives = revive['lives'] if revive.get('limited', True) and 'lives' in revive else None
            unit.can_revive, unit.revive_delay, unit.revive_tick = revive.get('allowed', True), None, None
            unit.spots = list(revive.get('respawns') or range(1, len(self.world.settings.get('respawns', ())) + 1))

    def begin(self, unit):
        parts, w = unit.parts, self.world
        self.stirred.add(unit)
        if unit.triggers:
            self.holders.add(unit)
        for row in parts.get('movers', ()):
            if row.get('active'):
                self.start_mover(unit, row['name'])
        follow = parts.get('follow')
        if follow:
            unit.follow = {'target': w.units.get(follow.get('target')) or unit.owner, 'on': True, 'offset': tuple(follow.get('offset_m', NOWHERE)), 'turn': tuple(follow.get('rotation_deg', NOWHERE)),
                           'space': follow.get('space', 'target'), 'mode': 1101 if follow.get('position_only') else 1100, 'speed': follow.get('speed') or 0, 'delay': follow.get('delay_seconds') or 0,
                           'faster': follow.get('acceleration') or 0, 'since': w.now}
            self.following.add(unit)
        if parts.get('projectile') or parts.get('hit_detection'):
            self.hitters.add(unit)
            self._launch(unit, parts.get('projectile') or {})
        life = parts.get('lifetime') or {}
        if life.get('seconds'):
            w.later(life['seconds'], lambda: self._expire(unit))

    def _launch(self, unit, shot):
        if shot:
            unit.velocity = turned(unit.rot, tuple(shot.get('velocity', NOWHERE)))
            unit.shot = shot

    def _expire(self, unit):
        if unit.alive:
            for name in unit.parts.get('lifetime', {}).get('abilities', ()):
                self.world.skills.ability(unit, name, unit, unit)
            self.world.remove(unit)

    def gone(self, unit):
        for held in (self.holders, self.stirred, self.hitters, self.following):
            held.discard(unit)
        self.moving.pop(unit, None)
        self.walkers.pop(unit, None)
        for holder in self.holders:
            for number, inside in holder.inside.items():
                if unit in inside:
                    inside.discard(unit)
                    self.world.emit(holder, LEFT, unit, unit.guid, holder, holder.guid, number)

    # ---- moving ----

    def move(self, unit, pos, rot=None):
        unit = unit.here()
        pos = tuple(map(float, pos))
        if pos != unit.pos:
            self.stirred.add(unit)
            unit.pos = pos
        if rot is not None:
            unit.rot = tuple((float(a) + 180) % 360 - 180 for a in rot)
        if unit.player is not None:
            unit.player.pos, unit.player.rot = unit.pos, unit.rot

    def pace(self, unit):
        """How fast someone walks right now, and where to."""
        order = self.walkers.get(unit)
        if order is None:
            return [0.0, NOWHERE]
        speed = self.world.combat.speed(unit, order[1])
        return [speed, times(one_long(sub(order[0], unit.pos)), speed)]

    def teleport(self, player, pos, rot=None):
        self.walkers.pop(player.here(), None)
        self.move(player, pos, rot)
        self.world.emit(player.player or player, TELEPORTED, player.player or player, (player.player or player).guid)

    def walk(self, unit, goal, speed=RUN, near=.05, then=None):
        """Send a unit straight to a place."""
        self.walkers[unit] = [tuple(map(float, goal)), speed, near, then]

    def stand(self, unit):
        self.walkers.pop(unit, None)

    def start_mover(self, unit, name):
        """Switch on a mover the unit was given in the editor."""
        row = next((row for row in unit.parts.get('movers', ()) if row['name'] == name), None)
        if row is None:
            raise Fault(f'实体上没有基础运动器「{name}」')
        kind = row.get('kind')
        if kind == 'straight':
            mover = Mover(unit, name, 'straight', row.get('seconds', 0), velocity=tuple(row.get('velocity', NOWHERE)))
        elif kind == 'spin':
            mover = Mover(unit, name, 'spin', row.get('seconds', 0), speed=row.get('deg_per_second', 0), axis=one_long(tuple(row.get('axis', (0, 1, 0)))))
        elif kind == 'path':
            mover = Mover(unit, name, 'path', loop=row.get('loop', 'once'), points=row.get('points', ()))
        else:
            raise Fault(f'基础运动器「{name}」是还不会模拟的种类')
        self.add_mover(mover)

    def add_mover(self, mover):
        unit = mover.unit
        if unit.kind in ('character', 'player', 'creature', 'level'):
            raise Fault('基础运动器只能推动物件')
        unit.movers[mover.name] = mover
        self.moving[unit] = unit.movers
        mover.at = self.world.now
        length = mover.length()
        if length:      # it stops when it is due, not at the next look
            self.world.later(length, lambda: self._advance(unit, mover))

    def catch_up(self):
        """Movers where they are this very moment, between two looks."""
        for unit in list(self.moving):
            for mover in list(unit.movers.values()):
                self._advance(unit, mover)
            if not unit.movers:
                self.moving.pop(unit, None)

    def _advance(self, unit, mover):
        """Move a mover on to now; it stops there when it has gone all the way."""
        if not unit.alive or unit.movers.get(mover.name) is not mover:
            return
        gone, mover.at = self.world.now - mover.at, self.world.now
        if not mover.step(gone, self) and unit.movers.get(mover.name) is mover:
            del unit.movers[mover.name]
            self.world.emit(unit, STOPPED, unit, unit.guid, mover.name)
        if not unit.movers:
            self.moving.pop(unit, None)

    def stop_mover(self, unit, name=None):
        for held in [name] if name is not None else list(unit.movers):
            if unit.movers.pop(held, None):
                self.world.emit(unit, STOPPED, unit, unit.guid, held)

    # ---- every tenth of a second ----

    def step(self, dt):
        self.catch_up()
        for unit, order in list(self.walkers.items()):
            self._walk(unit, order, dt)
        for unit in list(self.following):
            self._follow(unit, dt)
        for unit in sorted(self.hitters, key=lambda u: u.id):
            if unit.alive:
                self._fly(unit, dt)
        self._look()
        self._lost()

    def _lost(self):
        """There is no ground here, so what a graph lets fall would fall for ever."""
        w = self.world
        if not hasattr(self, 'ground'):
            self.ground = min((spot['position_m'][1] for _, spot, _ in w.placed.values()), default=0.0) - 80
        if int(w.now * 10) % 20 == 0:
            for unit in list(w.units.values()):
                if unit.kind == 'object' and unit.record is None and unit.pos[1] < self.ground:
                    w.remove(unit)

    def _walk(self, unit, order, dt):
        goal, speed, near, then = order
        if unit.down or not unit.alive:
            self.walkers.pop(unit, None)
            return
        speed = self.world.combat.speed(unit, speed)
        away = flat(goal, unit.pos)
        if away <= near:
            self.walkers.pop(unit, None)
            self.move(unit, (unit.pos[0], goal[1], unit.pos[2]))
            if then:
                then()
            return
        share = min(1.0, speed * dt / away)
        self.move(unit, add(unit.pos, times(sub(goal, unit.pos), share)), facing((goal[0] - unit.pos[0], 0, goal[2] - unit.pos[2])))

    def _follow(self, unit, dt):
        row = unit.follow
        target = row and row['target']
        if not row or not row['on'] or target is None or not target.alive or self.world.now - row['since'] < row['delay']:
            return
        target = target.here()
        offset = turned(target.rot, row['offset']) if row['space'] in ('target', 1200) else row['offset']
        goal = add(target.pos, offset)
        turn = joined(target.rot, row['turn']) if row['mode'] in (1100, 1102) else None
        if row['mode'] == 1102:
            goal = unit.pos
        if row['speed']:
            away = math.dist(goal, unit.pos)
            reach = max(0.0, row['speed'] + row['faster'] * (self.world.now - row['since'] - row['delay'])) * dt
            goal = goal if away <= reach else add(unit.pos, times(sub(goal, unit.pos), reach / away))
        self.move(unit, goal, turn)

    def _fly(self, unit, dt):
        was, shot = unit.pos, unit.shot
        if unit.velocity is not None:
            speed, age = math.hypot(*unit.velocity), self.world.now - unit.born
            if shot.get('kind') == 'arc':
                unit.velocity = add(unit.velocity, (0, -shot.get('gravity', 0) * dt, 0))
            elif shot.get('acceleration') and age <= shot.get('acceleration_seconds', 0) and speed:
                unit.velocity = times(unit.velocity, max(0.0, speed + shot['acceleration'] * dt) / speed)
            if shot.get('kind') == 'homing' and unit.prey is not None and unit.prey.alive:
                goal = add(unit.prey.here().pos, (0, .9, 0))
                want, have = one_long(sub(goal, unit.pos)), one_long(unit.velocity)
                between = math.degrees(math.acos(max(-1, min(1, sum(a * b for a, b in zip(want, have))))))
                most = shot.get('turn_deg_per_second', 360) * dt
                share = 1.0 if between <= most or math.dist(goal, unit.pos) <= shot.get('snap_range_m', 0) else most / between
                way = one_long(add(times(have, 1 - share), times(want, share)))
                unit.velocity = times(way, math.hypot(*unit.velocity))
            self.move(unit, add(unit.pos, times(unit.velocity, dt)), facing(unit.velocity) if shot.get('kind') != 'straight' else None)
            if math.dist(unit.pos, unit.home[0]) > unit.parts.get('lifetime', {}).get('distance_m', 1000):
                self._expire(unit)
                return
        hit = unit.parts.get('hit_detection')
        if hit and self.world.now - unit.born >= hit.get('delay_seconds', 0) and not (hit.get('once') and unit.touched):
            self._hits(unit, hit, was)

    def _hits(self, unit, hit, was):
        combat, x, y, z = self.world.combat, *unit.pos
        way = max((max(area.get('radius_m', 0), max(area.get('size_m', (0,))) / 2) * unit.scale for area in hit.get('area', ())), default=0) + math.dist(was, unit.pos)
        for target in list(self.world.among('hurt', lambda one: one.kind in TARGETS)):
            pos, far = target.pos, way + (target.spans.get(hurt_body) or girth(target, hurt_body))
            if (pos[0] - x) ** 2 + (pos[1] - y) ** 2 + (pos[2] - z) ** 2 > far * far:
                continue
            if target is unit or target in unit.touched or not target.alive or not combat.can_be_hit(target) or target.kind not in (hit.get('units') or TARGETS):
                continue
            if hit.get('hostile_only') and not combat.hostile(unit.faction, target.faction) or hit.get('layers') == ['scene']:
                continue
            for area in hit.get('area', ()):
                reach = max(area.get('radius_m', 0), max(area.get('size_m', (0,))) / 2) * unit.scale
                found = next((point for point, thick in hurt_body(target) if near_line(was, unit.pos, point) <= reach + thick), None)
                if found is not None and self.world.skills.passes(hit.get('graph'), unit, target):
                    unit.touched.add(target)
                    self.world.emit(unit, HIT_SEEN, unit, unit.guid, True, target, found)
                    for name in hit.get('abilities', ()):
                        self.world.skills.ability(unit, name, target, unit)
                    if hit.get('once'):
                        return
                    break

    def _look(self):
        """Tell the areas who came in and who went out."""
        if not self.stirred:
            return
        stirred, self.stirred = self.stirred, Rows()
        units = [u for u in self.world.among('sources', lambda u: u.kind in ('character', 'creature') or u.parts.get('trigger_source')) if u.source_on]
        movers = [u for u in units if u in stirred]
        for holder in sorted(self.holders, key=lambda u: u.id):
            for unit in units if holder in stirred else movers:
                if unit is not holder and unit.alive and holder.alive:
                    self._check(holder, unit)

    def _check(self, holder, unit):
        near = None
        for number, row in holder.triggers.items():
            if not row['active'] or unit.kind not in row['targets']:
                continue
            if near is None:
                near = math.dist(holder.pos, unit.pos) - girth(unit, body)
            now, was = near <= span(holder, number, row['area']) and touches(holder, row['area'], unit), unit in holder.inside[number]
            if now != was:
                (holder.inside[number].add if now else holder.inside[number].discard)(unit)
                self.world.emit(holder, ENTERED if now else LEFT, unit, unit.guid, holder, holder.guid, number)

    def switch_trigger(self, unit, number, on):
        row = unit.triggers.get(number)
        if row is None:
            raise Fault(f'实体上没有序号为 {number} 的碰撞触发器')
        row['active'] = on
        if on:
            self.stirred.add(unit)
        else:
            for other in unit.inside[number]:
                self.world.emit(unit, LEFT, other, other.guid, unit, unit.guid, number)
            unit.inside[number].clear()

    # ---- options ----

    def offers(self, character, far=False):
        """(unit, number, words) for each option the character can choose where it stands, or anywhere with FAR."""
        found = []
        for unit in self.world.among('options', lambda one: one.parts.get('options')):
            rows = unit.parts['options']
            if unit is character or not far and math.dist(unit.pos, character.pos) > span(unit, 'options', rows.get('area', ())) + girth(character, body):
                continue
            for row in rows.get('items', ()):
                if unit.options.get(row['number']) and (far or any(within(unit, area, point, margin) for area in rows.get('area', ()) for point, margin in body(character))) \
                        and self.world.skills.passes(row.get('graph'), unit, character):
                    found.append((unit, row['number'], row.get('text', '')))
        return found

    def choose(self, character, unit, number):
        self.world.emit(unit, OPTION, unit, unit.guid, number, character, character.guid)

    # ---- coming back ----

    def revive_rules(self, player):
        row = player.parts.get('revive') or {}
        return {'allowed': player.can_revive, 'lives': player.lives, 'delay': row.get('delay_seconds', 0), 'health': row.get('health_percent', 100)}

    def revive_spot(self, player):
        rows = self.world.settings.get('respawns', ())
        points = self.world.points
        found = [(number, rows[number - 1]) for number in player.spots if 0 < number <= len(rows)]
        found = [(number, row, points[row['point']]) for number, row in found if row.get('point') in points]
        if not found:
            return player.character.home
        how = (player.parts.get('revive') or {}).get('point', 'nearest')
        place = lambda row: row[2]['pos']
        best = {'nearest': lambda: min(found, key=lambda row: math.dist(place(row), player.character.pos)), 'newest': lambda: found[-1],
                'highest_priority': lambda: max(found, key=lambda row: row[1].get('priority', 0)), 'random': lambda: self.world.rng.choice(found)}[how]()
        return best[2]['pos'], best[2]['rot']


def solid(unit):
    """Whether it is something to fight: an object only when it was given a body to hit."""
    return unit.kind in ('creature', 'character') or unit.kind == 'object' and bool(unit.parts.get('hurtbox'))


def hurt_body(unit):
    """What of a unit can be hit."""
    box = unit.parts.get('hurtbox') or {}
    if box.get('area') and unit.kind == 'object':
        found = []
        for area in box['area']:
            middle, k = boxes(unit, area)
            size = area.get('size_m') or (area.get('radius_m', .5) * 2, area.get('height_m', area.get('radius_m', .5) * 2), area.get('radius_m', .5) * 2)
            found.append((middle, sum(size[n] * k[n] for n in range(3)) / 6))
        return found
    if unit.kind == 'object':
        return [(add(unit.pos, (0, .5 * unit.scale, 0)), .6 * unit.scale)]
    return body(unit)

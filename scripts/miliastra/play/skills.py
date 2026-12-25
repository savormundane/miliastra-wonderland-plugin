"""Skills, the graphs they run, attack areas and projectiles, and the abilities of elements.

A skill graph runs when its clip reaches the moment set for it. How long the clips of a character last is not in the level,
so a clip counts as SECONDS long; those of creatures are known.
"""
from functools import lru_cache
import math

from miliastra.play.combat import ELEMENT_WORDS
from miliastra.play.machine import Instance
from miliastra.play.space import TARGETS, girth, hurt_body
from miliastra.play.values import NOWHERE, Fault, add, back, facing, flat, joined, sub, turned

SECONDS = .8
SLOTS = {'normal': 3100, 'sprint': 3102, 'jump': 3103, '1': 3111, '2': 3112, '3': 3113, '4': 3114, **{f'custom_{n}': 3120 + n for n in range(1, 16)}}
KINDS = {1402: 'object', 1404: 'character', 1405: 'creature'}
CALLED, START, CLASS_CHANGED, LEVEL_CHANGED, CLASS_LEFT = 392, 200042, 385, 386, 764
RAISED = {'GI_RootNode': 0.0, 'RootNode': 0.0, 'GI_AvatarRoot': 0.0, 'GI_MonsterRoot': .9, 'GI_NamePlate': 1.9, 'GI_MoveHead': 1.7, 'GI_Head': 1.5, 'GI_HeadMark': 1.8,
          'GI_Neck': 1.4, 'GI_Chest': 1.2, 'GI_ChestMark': 1.2, 'GI_Body': 1.1, 'GI_Waist': .9, 'GI_WeaponR': 1.0, 'GI_WeaponL': 1.0, 'GI_HandR': 1.0, 'GI_HandL': 1.0}


@lru_cache(1)
def lengths():
    """Number of a creature's animation -> its seconds."""
    from miliastra.native.creatures import animations

    return {ident: seconds for rows in animations().values() for ident, seconds, _ in rows.values()}


class Held:
    """A skill in a slot of a character."""

    def __init__(self, ident, config, slot):
        self.id, self.config, self.slot, self.ready, self.uses, self.presses, self.stock = ident, config, slot, 0.0, 0, 0, None


class Skills:
    def __init__(self, world):
        self.world, self.serial = world, 0

    # ---- classes ----

    def become(self, player, job, level=None, keep=False):
        """Give a player a class: its numbers, statuses, graphs and skills."""
        w, character = self.world, player.character
        old = getattr(player, 'job', 0)
        row = w.config('class', job) if job else None
        for inst in getattr(player, 'job_graphs', ()):
            if inst in inst.unit.graphs:
                inst.unit.forget(inst)
        for status in getattr(player, 'job_statuses', ()):
            w.combat.take_off(character, status, why=1510)
        player.job, player.job_graphs, player.job_statuses = job or 0, [], []
        player.job_level = level or (row or {}).get('level', 1)
        if not hasattr(character, 'skills') or not keep:
            character.skills = {}
        if row is None:
            return
        character.level = player.job_level
        for name in ('health', 'attack', 'defence'):
            if name in row:
                character.base[name] = float(row[name])
        character.health = w.combat.full(character) if not character.down else 0.0
        for holder in row.get('graphs', ()):
            unit = character if holder.get('on') == 'character' else player
            for graph in holder.get('graphs', ()):
                inst = w.mount(unit, graph)
                if inst:
                    player.job_graphs.append(inst)
        for word, skill in (row.get('skills') or {}).items():
            if word in SLOTS:
                self.give(character, skill, SLOTS[word])
        for status in row.get('statuses') or ():
            player.job_statuses.append(status)
            if w.now > 0 or character.id in w.units and hasattr(w, 'screens'):
                w.combat.add(w.level, character, status)
            else:
                character.parts = {**character.parts, 'statuses': [*character.parts.get('statuses', ()), {'status': status}]}
        if hasattr(w, 'screens'):
            w.emit(player, CLASS_CHANGED, player, player.guid, old, player.job)

    def level(self, player, level):
        row = self.world.config('class', player.job) or {}
        if not 1 <= level <= row.get('highest_level', 200):
            raise Fault(f'等级 {level} 超出职业的范围')
        was, player.job_level, player.character.level = player.job_level, level, level
        if was != level:
            self.world.emit(player, LEVEL_CHANGED, player, player.guid, was, level)

    def learn(self, player, points):
        """Experience: it lifts the class as far as it reaches."""
        row, needed = self.world.config('class', player.job) or {}, 0
        steps = row.get('experience') or []
        player.experience = getattr(player, 'experience', 0) + max(0, points)
        level = player.job_level
        while level - 1 < len(steps) and level < row.get('highest_level', 200):
            needed = steps[level - 1]
            if player.experience < needed or needed <= 0:
                break
            player.experience -= needed
            level += 1
        if level != player.job_level:
            self.level(player, level)

    # ---- the skills of a character ----

    def give(self, unit, skill, slot, how=2810):
        """Put a skill into a slot. Gives back the number of the one it took the place of."""
        config = self.world.config('skill', skill)
        if config is None:
            raise Fault(f'关卡里没有编号为 {skill} 的技能')
        self.serial += 1
        old = unit.skills.get(slot, [])
        unit.skills[slot] = [Held(self.serial, skill, slot)] + (old if how == 2811 else [])
        return old[0].id if old else 0

    def every(self, unit):
        return [held for rows in getattr(unit, 'skills', {}).values() for held in rows]

    def find(self, unit, ident):
        held = next((held for held in self.every(unit) if held.id == ident), None)
        if held is None:
            raise Fault(f'角色上没有编号为 {ident} 的技能实例')
        return held

    def ready(self, unit, held):
        row = self.world.config('skill', held.config)
        if unit.down or self.world.now < max(held.ready, getattr(unit, 'busy', 0)) or self.world.combat.has(unit, 'struggling'):
            return False
        return not row.get('costs') or self.world.bags.resource(unit, row.get('resource')) >= row.get('cost', 0)

    def use(self, unit, held, target=None, aim=None):
        """A character uses a skill. False when it cannot now."""
        w, row = self.world, self.world.config('skill', held.config)
        if not self.ready(unit, held):
            return False
        if row.get('costs'):
            w.bags.add_resource(unit, row.get('resource'), -row.get('cost', 0))
        held.uses += 1
        most = row.get('charges', 1) or 1
        if row.get('has_cooldown') and row.get('cooldown_seconds'):
            held.stock = (most if held.stock is None else held.stock) - 1
            w.later(row['cooldown_seconds'], lambda: setattr(held, 'stock', min(most, (held.stock or 0) + 1)))
            if held.stock <= 0:
                held.ready = w.now + row['cooldown_seconds'] / most
        search = row.get('target') or {}
        if target is None:
            target = self.nearest(unit, search.get('radius_m', 8), search.get('height_m', 5))
        if target is not None:
            w.space.move(unit, unit.pos, facing((target.pos[0] - unit.pos[0], 0, target.pos[2] - unit.pos[2])))
        context = {'target': target, 'aim': aim or (add(target.pos, (0, .9, 0)) if target else None), 'skill': held}
        self.play(unit, row, context, held)
        if row.get('goes_when_used_up') and held.uses >= row.get('total_uses', 1) and held in unit.skills.get(held.slot, ()):
            unit.skills[held.slot].remove(held)
        return True

    def play(self, unit, row, context, held=None):
        """Run the graphs of a skill at their moments."""
        w = self.world
        for graph in row.get('graphs', ()):
            self.graph(unit, graph, context)
        clips = [c for c in row.get('clips', ()) if c.get('branch', 1) == 1]
        if not clips:
            return
        if row.get('mode') == 'combo' and held is not None:      # every press plays the next clip
            clips = [clips[held.presses % len(clips)]]
            held.presses += 1
        starts, at = {}, 0.0
        for clip in sorted(clips, key=lambda c: c.get('slot', 0)):
            starts[clip['number']] = at
            at += lengths().get(clip.get('animation'), SECONDS) * (clip.get('portion') or 1) / (clip.get('speed') or 1)
        unit.busy = w.now + (min(at, 1.5) if held is not None else at)
        moments = [(starts[r['clip']], r['graph']) for r in row.get('at_start', ()) if r.get('clip') in starts and r.get('graph')]
        moments += [(starts[r['clip']] + r.get('at_ms', 0) / 1000, r['graph']) for r in row.get('events', ()) if r.get('clip') in starts and r.get('graph')]
        ends = {n: min((s for s in [*starts.values(), at] if s > start), default=at) for n, start in starts.items()}
        moments += [(ends[r['clip']], r['graph']) for r in row.get('at_end', ()) if r.get('clip') in ends and r.get('graph')]
        for moment, graph in sorted(moments, key=lambda pair: pair[0]):
            w.later(moment, lambda graph=graph: self.graph(unit, graph, context) if unit.alive and not unit.down else None)

    def graph(self, unit, graph, context):
        plan = self.world.machine.plans.get(graph)
        if plan is None:
            return
        inst = Instance(plan, unit, self.world.words, context)
        for site in plan.events.get(START, ()):
            self.world.machine.start(inst, site, ())

    def passes(self, graph, unit, target, usual=True):
        """What a filter graph says of a unit."""
        plan = self.world.machine.plans.get(graph) if graph else None
        if plan is None:
            return usual
        machine = self.world.machine
        site = next((site for site in plan.sites.values() if site.number in (200000, 200122, 200104)), None)
        if site is None:
            return usual
        inst, held = Instance(plan, unit, self.world.words, {'target': target, 'viewer': target}), []
        machine.turn += 1
        machine._bounded(inst, lambda: held.append(machine.pull(inst.frame, site, 0)))
        machine.turn += 1
        site.runs += 1
        return held[0] if held else usual

    def nearest(self, unit, radius, height=5, camp=2002):
        w = self.world
        found = [t for t in w.units.values() if w.combat.can_be_hit(t) and t is not unit and w.combat.fits(unit, t, camp) and not w.combat.has(t, 'no_lock_on')
                 and flat(t.pos, unit.pos) <= radius and abs(t.pos[1] - unit.pos[1]) <= height]
        return min(found, key=lambda t: math.dist(t.pos, unit.pos), default=None)

    # ---- hits ----

    def point(self, unit, name, offset=NOWHERE, turn=NOWHERE):
        """Where a named point of a unit is, and which way it looks."""
        unit = unit.here()
        own = next((row for row in unit.parts.get('points', ()) if row.get('name') == name), None)
        spot = tuple(own.get('offset_m', NOWHERE)) if own else (0.0, RAISED.get(name, 1.0) * unit.scale, 0.0)
        rot = joined(unit.rot, tuple(own.get('rotation_deg', NOWHERE))) if own and own.get('rotation_deg') else unit.rot
        return add(add(unit.pos, turned(unit.rot, spot)), turned(rot, offset)), joined(rot, turn) if any(turn) else rot

    def swing(self, by, middle, turn, shape, size, damage, camp=2002, kinds=(), holder=None, tags=None):
        """An attack area: everything in it that fits is hit once. SHAPE: 400 box, 401 sphere, 402 fan."""
        w, hits = self.world, []
        wanted = [KINDS.get(kind, kind) for kind in kinds] or TARGETS
        x, y, z = middle
        way = size['radius'] if shape == 401 else math.hypot(size['radius'], size['height'] / 2) if shape == 402 else math.hypot(*size['box']) / 2
        for unit in w.among('hurt', lambda one: one.kind in TARGETS):
            pos, far = unit.pos, way + (unit.spans.get(hurt_body) or girth(unit, hurt_body))
            if (pos[0] - x) ** 2 + (pos[1] - y) ** 2 + (pos[2] - z) ** 2 > far * far:
                continue
            if unit.kind not in wanted or not w.combat.can_be_hit(unit) or not w.combat.fits(by.here(), unit, camp):
                continue
            if any(self._in(middle, turn, shape, size, point, thick) for point, thick in hurt_body(unit)):
                hits.append(unit)
        for unit in hits:
            w.combat.strike(by, unit, damage, holder)
        return hits

    @staticmethod
    def _in(middle, turn, shape, size, point, thick):
        away = back(turn, sub(point, middle))
        if shape == 401:
            return math.hypot(*away) <= size['radius'] + thick
        if shape == 402:
            on = math.hypot(away[0], away[2])
            if abs(away[1]) > size['height'] / 2 + thick or on > size['radius'] + thick or on < size.get('inner', 0) - thick:
                return False
            return size['angle'] >= 360 or on <= thick or abs(math.degrees(math.atan2(away[0], away[2]))) <= size['angle'] / 2 + math.degrees(math.asin(min(1, thick / on)))
        return all(abs(away[n]) <= size['box'][n] / 2 + thick for n in range(3))

    def ability(self, unit, name, target, by=None):
        """能力单元: something an element can do, by its name."""
        row = next((row for row in unit.parts.get('abilities', ()) if row.get('name') == name), None)
        if row is None:
            raise Fault(f'「{unit.name}」上没有能力单元「{name}」')
        self.do(unit, row, target, by)

    def do(self, unit, row, target, by=None, damage=None):
        w, kind = self.world, row.get('kind')
        damage = {**row.get('damage', {}), 'level': (row.get('impact') or {}).get('level', 0), **(damage or {})}
        if kind == 'area_attack':
            middle, turn = self.point(target or unit, row.get('at', 'GI_RootNode'), tuple(row.get('offset_m', NOWHERE)), tuple(row.get('rotation_deg', NOWHERE)))
            shape = {'box': 400, 'sphere': 401, 'cylinder': 402}.get(row.get('shape', 'box'), 400)
            size = {'box': row.get('size_m', (1, 1, 1)), 'radius': row.get('radius_m', 1) if shape == 401 else row.get('cylinder_radius_m', 1), 'height': row.get('cylinder_height_m', 1), 'angle': 360}
            camp = {'nobody': 2000, 'friendly': 2001, 'hostile': 2002, 'self': 2003, 'own_side': 2004, 'all': 2005, 'all_but_self': 2006, 'friendly_and_own_side': 2007}.get(row.get('hits', 'hostile'), row.get('hits'))
            self.swing(by or unit, middle, turn, shape, size, damage, camp, row.get('units') or (), holder=unit)
        elif kind == 'attack' and target is not None:
            w.combat.strike(by or unit, target, damage, unit)
        elif kind == 'heal' and target is not None:
            w.combat.heal(target, row.get('heal', 0), by or unit)
        elif kind == 'destroy':
            w.later(row.get('delay_seconds', 0), lambda: w.remove(unit, destroyed=True))

    def shoot(self, by, template, pos, rot, target=None, faction=0):
        """A projectile a skill graph sends off."""
        w = self.world
        w.serial += 1
        if template not in w.templates:
            raise Fault(f'关卡里没有编号为 {template} 的投射物')
        unit = w._unit(2_000_000_000 + w.serial, 'object', template, w.parts_of(template), pos, rot, name=w.template_name(template))
        unit.owner, unit.prey, unit.faction, unit.untouchable = by, target, faction or by.faction, True
        w.begin(unit)
        return unit


def element_word(number):
    return ELEMENT_WORDS.get(number, 'none')

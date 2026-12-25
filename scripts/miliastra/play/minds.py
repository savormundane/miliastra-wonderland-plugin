"""What creatures do: notice someone, walk up to them and use their skills.

The ready made creatures follow one simple rule here, not their moves of the game: they go for the unit they hate most,
stop as far away as their kind fights from and hit it every few seconds. Creatures with graphs of their own follow those.
"""
from functools import lru_cache
import math

from miliastra.play.space import TARGETS
from miliastra.play.values import NOWHERE, add, facing, flat, sub, times, unit as one_long

WALK, RUN = 1.6, 4.5                 # metres a second, as measured of 打手丘丘人
MELEE, RANGED = 2.6, 7.0
ASLEEP = 60.0                        # further than this from every player nothing moves
THROWERS = ('火箭', '萨满', '法师', '斥候', '药剂', '咏者', '引索客', '大型冰史莱姆', '大型火史莱姆', '大型水史莱姆', '大型岩史莱姆', '重机', '骗骗花', '沙中净水', '冰铳', '火铳')
STILL, ROAMS, PATROLS = 1, 2, 5


@lru_cache(1)
def names():
    import json
    from pathlib import Path

    rows = json.loads((Path(__file__).resolve().parents[3] / 'vendor/genshin-miliastra-mcp-models/asset-catalog.json').read_text(encoding='utf-8'))['assets']
    return {row['id']: row['name'] for row in rows if str(row.get('group', '')).startswith('怪物')}


class Minds:
    def __init__(self, world):
        self.world, self.awake, self.chosen, self.wait = world, set(), False, 0.0

    def begin(self, unit):
        if unit.kind != 'creature':
            return
        parts, w = unit.parts, self.world
        sense = (parts.get('senses') or [{}])[0]
        see = {**parts.get('noticing', {}), **parts.get('territory', {}), **parts.get('leaving', {}), **sense}
        unit.notice, unit.call = see.get('notice_m', 8), see.get('call_m', 0)
        unit.leave, unit.land = see.get('leave_m', 0), see.get('territory_m', 40)
        model = w.book.models.get(unit.template, unit.template)
        unit.model = names().get(model) or names().get(model + 20000000, '')
        unit.reach = RANGED if any(word in unit.model for word in THROWERS) else MELEE
        unit.casting, unit.busy, unit.order, unit.last, unit.state, unit.was_state, unit.lost = 0, 0.0, None, None, 0, 0, 0.0
        unit.cooldowns, unit.shared, unit.patrol = {}, 0.0, None
        graph = parts.get('decision_graph')
        unit.brain = w.machine.plans.get(graph)
        unit.brain_inst = None
        rows = parts.get('skills', {}).get('rows', ()) if unit.brain else parts.get('attacks', ())
        for k, row in enumerate(rows, 1):
            number = row.get('number', k) if unit.brain else k
            unit.cooldowns[number] = w.now + w.rng.uniform(row.get('first_least', 0), max(row.get('first_least', 0), row.get('first_most', 0)))
        self.awake.add(unit)

    def gone(self, unit):
        self.awake.discard(unit)

    def step(self, dt):
        w, self.marks = self.world, {}
        for unit in sorted(self.awake, key=lambda u: u.id):
            if not unit.alive or not any(flat(p.pos, unit.pos) <= ASLEEP for p in w.players):
                continue
            if unit.casting and w.now >= unit.busy:
                unit.casting = 0
            if w.combat.has(unit, 'struggling') or w.combat.has(unit, 'floating') and not unit.brain:
                continue
            self._notice(unit)
            self._leave(unit, dt)
            if unit.brain is not None:
                self._think(unit)
            elif unit.prey is not None:
                self._fight(unit)
            elif not unit.casting:
                self._idle(unit)

    def _notice(self, unit):
        w = self.world
        if unit.fighting or unit.notice <= 0:
            return
        marks = self.marks.get(unit.faction)
        if marks is None:
            marks = self.marks[unit.faction] = [t for t in w.units.values() if t.kind in TARGETS and w.combat.can_be_hit(t) and w.combat.hostile(unit.faction, t.faction)
                                                and (t.kind != 'object' or t.parts.get('hurtbox')) and not w.combat.has(t, 'no_lock_on')]
        found = [t for t in marks if t.alive and not t.down and flat(t.pos, unit.pos) <= unit.notice and abs(t.pos[1] - unit.pos[1]) <= 10]
        if found:
            w.combat.anger(unit, min(found, key=lambda t: flat(t.pos, unit.pos)), 1)
            for friend in self.awake:
                if friend is not unit and friend.faction == unit.faction and not friend.fighting and flat(friend.pos, unit.pos) <= unit.call:
                    w.combat.anger(friend, unit.prey, 1)

    def _leave(self, unit, dt):
        """Give up on one who is too far away."""
        if unit.prey is None or self.world.combat.custom:
            return
        far = unit.land and flat(unit.pos, unit.home[0]) > unit.land or unit.leave and flat(unit.prey.pos, unit.pos) > max(unit.leave, unit.notice)
        unit.lost = unit.lost + dt if far else 0.0
        if unit.lost > 5:
            unit.lost = 0.0
            self.world.combat.calm(unit)

    def go_home(self, unit):
        if unit.alive and unit.kind == 'creature' and unit.brain is None:
            self.world.space.walk(unit, unit.home[0], RUN, .3)

    def _fight(self, unit):
        w, prey = self.world, unit.prey
        away = flat(prey.pos, unit.pos) - (.4 if prey.kind == 'character' else .8 * prey.scale)
        if unit.casting:
            return
        if away > unit.reach:
            w.space.walk(unit, sub(prey.pos, times(one_long(sub(prey.pos, unit.pos)), unit.reach * .8)), RUN)
            return
        w.space.stand(unit)
        w.space.move(unit, unit.pos, facing((prey.pos[0] - unit.pos[0], 0, prey.pos[2] - unit.pos[2])))
        rows = unit.parts.get('attacks') or [{'cooldown_least': 3, 'cooldown_most': 5}]
        for k, row in enumerate(rows, 1):
            if w.now >= unit.cooldowns.get(k, 0):
                least = max(row.get('cooldown_least', 3), 1.0)
                unit.cooldowns[k] = w.now + 1.2 + w.rng.uniform(least, max(least, row.get('cooldown_most', least)))
                unit.casting, unit.busy = k, w.now + 1.2
                w.later(.7, lambda: self._land(unit, prey))
                return

    def _land(self, unit, prey):
        if unit.alive and prey.alive and flat(prey.pos, unit.pos) <= unit.reach + 1.5:
            self.world.combat.strike(unit, prey, {'coefficient': 1.0, 'level': 2})

    def _idle(self, unit):
        w, row = self.world, unit.parts.get('roaming') or {}
        way = (unit.parts.get('behaviour') or {}).get('idle')
        if unit in w.space.walkers or w.now < getattr(unit, 'rest', 0):
            return
        if unit.patrol or way == PATROLS and unit.parts.get('patrols'):
            self.walk_path(unit, unit.patrol or 1)
        elif way == ROAMS and row.get('radius_m'):
            unit.rest = w.now + w.rng.uniform(row.get('wait_least', 3), max(row.get('wait_least', 3), row.get('wait_most', 6)))
            turn, far = w.rng.uniform(0, 2 * math.pi), w.rng.uniform(0, row['radius_m'])
            w.space.walk(unit, add(unit.home[0], (math.sin(turn) * far, 0, math.cos(turn) * far)), WALK)

    def path(self, number):
        row = self.world.config('path', number)
        return [tuple(p) for p in row.get('points', ())] if row else []

    def walk_path(self, unit, number, nearest=False):
        """巡逻: go on to the next point of a patrol. False when there is none."""
        row = next((row for row in unit.parts.get('patrols', ()) if row.get('number') == number), None)
        points = self.path(row.get('path')) if row else []
        if not points:
            return False
        if getattr(unit, 'patrolling', None) != number:
            unit.patrolling = number
            unit.waypoint = min(range(len(points)), key=lambda k: flat(points[k], unit.pos)) if nearest else 0
        if unit in self.world.space.walkers:
            return True
        if unit.waypoint >= len(points):
            if row.get('trip') != 'loop':
                return False
            unit.waypoint = 0
        k = unit.waypoint
        pace = next((p.get('pace') for p in row.get('points', ()) if p.get('number') == k + 1), 'walk')

        def there():
            unit.waypoint = k + 1
            self.world.emit(unit, 620, unit, unit.guid, number, row.get('path'), k + 1, k + 2 if k + 1 < len(points) else 1)
        self.world.space.walk(unit, points[k], RUN if pace == 'run' else WALK, .3, there)
        return True

    # ---- creatures with graphs ----

    def _think(self, unit):
        from miliastra.play.machine import Instance

        w = self.world
        if unit.brain_inst is None:
            unit.brain_inst = Instance(unit.brain, unit, w.words, {'target': None})
        unit.brain_inst.context['target'] = unit.prey
        unit.was_state, self.chosen = unit.state, False
        self.run_brain(unit, unit.brain_inst)
        if not self.chosen and not unit.casting:
            w.space.stand(unit)

    def run_brain(self, unit, inst):
        for site in inst.plan.sites.values():
            if site.number == 200126:
                self.world.machine._bounded(inst, lambda: self.world.machine.run([(inst.frame, site, 0)]))

    def tried(self, m, f, site, branch):
        """Whether one way of a brain found something to do."""
        self.chosen = False
        m.run([(f, target, entry) for target, entry in reversed(site.flows.get(branch, ()))])
        return self.chosen

    def enter(self, unit, graph):
        """Follow a graph of a state."""
        from miliastra.play.machine import Instance

        w = self.world
        plan = w.machine.plans.get(graph)
        if plan is None:
            return False
        unit.state = graph
        held = unit.__dict__.setdefault('states', {})
        inst = held.get(graph) or held.setdefault(graph, Instance(plan, unit, w.words, {'target': unit.prey}))
        inst.context['target'] = unit.prey
        for site in plan.sites.values():
            if site.number == 200126:
                w.machine.run([(inst.frame, site, 0)])
        self.chosen = True
        return True

    def cast(self, unit, number):
        """Use a skill of the creature by its number."""
        w, held = self.world, unit.parts.get('skills') or {}
        row = next((row for row in held.get('rows', ()) if row.get('number') == number), None)
        if row is None or unit.casting or w.now < max(unit.cooldowns.get(number, 0), unit.shared):
            return False
        config = w.config('creature_skill', row.get('skill'))
        if config is None or not (unit.prey or config.get('without_target')):
            return False
        if config.get('face_target') and unit.prey:
            w.space.move(unit, unit.pos, facing((unit.prey.pos[0] - unit.pos[0], 0, unit.prey.pos[2] - unit.pos[2])))
        w.space.stand(unit)
        unit.casting, unit.busy = number, w.now
        w.skills.play(unit, config, {'target': unit.prey, 'aim': add(unit.prey.pos, (0, .9, 0)) if unit.prey else None, 'skill': None})
        least = row.get('cooldown_least', 0)
        unit.cooldowns[number] = unit.busy + w.rng.uniform(least, max(least, row.get('cooldown_most', least)))
        unit.shared = unit.busy + held.get('shared_cooldown_seconds', 0)
        return True


__all__ = ['Minds', 'NOWHERE']

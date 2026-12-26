"""Health, statuses, damage and who is angry at whom.

Damage follows the official formula: (attack x coefficient + extra) x more damage x critical x defence x resistance.
Against characters and things the defence part is 1 - defence / (defence + 500 + 5 x level of the attacker), which is what
hits measured in the game come to; of creatures only the levels count.
"""
from miliastra.play.values import Fault

ALL, FASTEST = 1540, 1541
FAILED, GIVES_WAY, FULL, NOT_ADDED, NEW, MORE = 1500, 1501, 1502, 1503, 1504, 1505
REPLACED, RAN_OUT, DISPELLED, CLASS_CHANGED, SHIELD_GONE = 1506, 1507, 1508, 1510, 1512
FROM_GRAPH, KNOCKED_DOWN, FELL = 1605, 1606, 1607
HIT, HITS, DOWN, UP, ALL_DOWN, ALL_UP, SHIELD_HIT, HEALED, HEALS = 304, 305, 280, 281, 284, 286, 643, 584, 585
STATUS_CHANGED, STATUS_ENDED = 300, 299
SHIELDED = ('object', 'creature', 'character')


class Status:
    """A status on a unit, of one source, in one slot."""

    def __init__(self, ident, source, slot, now):
        self.id, self.source, self.slot, self.began, self.updated = ident, source, slot, now, now
        self.layers = []           # when each layer ends; None for a layer that stays
        self.values = {}           # what a graph put in place of the values of the effects
        self.shield, self.tick, self.inst = 0.0, None, None

    @property
    def count(self):
        return len(self.layers)

    def left(self, now):
        ends = [end for end in self.layers if end is not None]
        return max(0.0, max(ends) - now) if ends else 0.0


class Combat:
    def __init__(self, world):
        self.world = world
        self.custom = world.settings.get('aggro') == 'custom'
        self.foes = {row['id']: set(row.get('hostile_to', ())) for row in world.settings.get('factions', ())}
        self.shares = {}

    # ---- what every unit has ----

    def equip(self, unit):
        fight = unit.parts.get('combat') or {}
        unit.level = fight.get('level', 1) or 1
        unit.base = {'health': float(fight.get('health', 1000 if unit.kind == 'creature' else 100)), 'attack': float(fight.get('attack', 1)), 'defence': float(fight.get('defence', 500))}
        unit.untouchable = bool(fight.get('cannot_be_hit')) or unit.kind == 'object' and not (fight or unit.parts.get('hurtbox'))
        unit.resist = fight.get('resistance') or {}
        unit.statuses = []
        unit.health = unit.base['health']
        unit.hate, unit.prey, unit.fighting, unit.hurt_by = {}, None, False, None

    def begin(self, unit):
        for row in unit.parts.get('statuses', ()):
            self.add(self.world.level, unit, row.get('status'), row.get('layers', 1))

    def effects(self, unit):
        for status in unit.statuses:
            for effect in (self.world.config('status', status.id) or {}).get('effects', ()):
                for name, given in effect.items():
                    if isinstance(given, dict) and set(given) == {'override', 'value'}:
                        given = status.values.get(given['override'], given['value']) * (100 if name.endswith('_percent') else 1)
                    yield name, given, status

    def has(self, unit, name):
        return any(found == name for found, _, _ in self.effects(unit))

    def total(self, unit, name):
        """An effect that is a number, summed over the statuses and their layers."""
        return sum(given * status.count for found, given, status in self.effects(unit) if found == name and isinstance(given, (int, float)))

    def stat(self, unit, name):
        return max(0.0, unit.base[name] * (1 + self.total(unit, f"{'max_' if name == 'health' else ''}{name}_percent") / 100) + self.total(unit, f"{'max_' if name == 'health' else ''}{name}"))

    def full(self, unit):
        return max(1.0, self.stat(unit, 'health'))

    def speed(self, unit, usual):
        if any(self.has(unit, name) for name in ('rooted', 'no_movement', 'struggling')):
            return 0.0
        return usual * (1 + max(-100, min(40, self.total(unit, 'speed_percent'))) / 100)

    # ---- sides ----

    def hostile(self, one, other):
        """Whether the faction ONE may attack OTHER. A level that says nothing has only enemies."""
        listed = self.foes.get(one)
        return other in listed if listed is not None else one != other

    def fits(self, unit, target, camp):
        """Whether TARGET is among what an attack of UNIT looks for."""
        same, foe = unit.faction == target.faction, self.hostile(unit.faction, target.faction)
        return {2000: False, 2001: not foe and target is not unit, 2002: foe and target is not unit, 2003: target is unit, 2004: same, 2005: True, 2006: target is not unit, 2007: not foe}.get(camp, foe)

    def can_be_hit(self, unit):
        return unit.alive and not unit.down and not unit.untouchable and unit.kind in SHIELDED

    # ---- statuses ----

    def add(self, source, unit, ident, layers=1, values=None):
        """Put a status on a unit. Gives back how it went and the slot."""
        w, row = self.world, self.world.config('status', ident)
        if row is None and ident // 1000000 == 10:            # one of the ready made ones: what it does is not in the level
            row = {}
        if row is None:
            raise Fault(f'关卡里没有编号为 {ident} 的单位状态')
        unit = unit.here()
        if not unit.alive:
            return FAILED, 0
        kinds = row.get('units')
        if kinds and unit.kind not in kinds:
            return FAILED, 0
        have = [status for status in unit.statuses if status.id == ident]
        if any(status.id in row.get('gives_way_to', ()) for status in unit.statuses):
            return GIVES_WAY, 0
        for status in [s for s in unit.statuses if s.id in row.get('replaces_statuses', ()) and s.id != ident]:
            self.drop(unit, status, REPLACED, source)
        shared = 'most_from_others' not in row        # sources add to one another unless each has a slot of its own
        mine = next((s for s in have if s.source is source), None) or (have[0] if shared and have else None)
        limit, lasts, layers = row.get('stack_limit', 1), row.get('seconds'), max(1, layers)
        fresh = mine is None
        if fresh:
            if len(have) >= row.get('most_from_others', 1):
                return FULL, 0
            slot = next(k for k in range(1, 1000) if k not in {s.slot for s in have})
            mine = Status(ident, source, slot, w.now)
            unit.statuses.append(mine)
            graph = row.get('graph')
            if graph and not any(s.inst for s in have):
                mine.inst = w.mount(unit, graph, context=mine)
        before, end = mine.count, None if lasts is None else w.now + lasts
        old = self.full(unit)
        if row.get('shares_time') and lasts is not None:
            left = mine.left(w.now)
            if not fresh:
                left += row.get('longer_seconds', 1) * layers
                if row.get('keeps_longest'):
                    left = min(left, row.get('longest_seconds', left))
                end = w.now + left
            mine.layers = [end] * min(limit, mine.count + layers)
        else:
            room = max(0, limit - mine.count)
            mine.layers += [end] * min(room, layers)
            if layers > room:
                if not row.get('refreshes_when_full', True) and not room:
                    return NOT_ADDED, mine.slot
                over = min(layers - room, limit)
                mine.layers = mine.layers[over:] + [end] * over
        mine.updated = w.now
        if values:
            mine.values.update(values)
        self._shields(mine, row, fresh or layers)
        self._wait(unit, mine)
        self._health_moves(unit, old)
        w.emit(unit, STATUS_CHANGED, unit, unit.guid, ident, source, lasts is None, mine.left(w.now), mine.count, before, mine.slot)
        if fresh and mine.inst:
            for number in (71,):
                for inst, site in unit.listeners.get(number, ()):
                    if inst is mine.inst:
                        w.queue.append((inst, site, (unit, unit.guid), (number, (unit, unit.guid))))
        return (NEW if fresh else MORE), mine.slot

    def _shields(self, status, row, _):
        for effect in row.get('effects', ()):
            if 'shield' in effect:
                shield = self.world.config('shield', effect['shield']) or {}
                status.shield = float(shield.get('amount', 0)) * status.count

    def _wait(self, unit, status):
        if status.tick:
            status.tick.cancel()
            status.tick = None
        ends = [end for end in status.layers if end is not None]
        if ends:
            status.tick = self.world.later(min(ends) - self.world.now, lambda: self._ran_out(unit, status))

    def _ran_out(self, unit, status):
        if status not in unit.statuses:
            return
        before = status.count
        status.layers = [end for end in status.layers if end is None or end > self.world.now + 1e-9]
        if not status.layers:
            self.drop(unit, status, RAN_OUT, None, before)
        elif status.count != before:
            self.world.emit(unit, STATUS_CHANGED, unit, unit.guid, status.id, status.source, False, status.left(self.world.now), status.count, before, status.slot)
        self._wait(unit, status) if status.layers else None

    def drop(self, unit, status, why, by, before=None):
        if status not in unit.statuses:
            return
        old = self.full(unit)
        before = before or status.count
        outs = unit, unit.guid, status.id, status.source, all(end is None for end in status.layers) and why != RAN_OUT, status.left(self.world.now)
        unit.statuses.remove(status)
        if status.tick:
            status.tick.cancel()
        self.world.emit(unit, STATUS_CHANGED, *outs, 0, before, status.slot)
        self.world.emit(unit, STATUS_ENDED, *outs, 0, by, why, status.slot)
        if status.inst:
            twin = next((s for s in unit.statuses if s.id == status.id), None)
            if twin:
                twin.inst = status.inst
            else:
                self.world.settle_later(lambda inst=status.inst: unit.forget(inst) if inst in unit.graphs else None)
        self._health_moves(unit, old)

    def take_off(self, unit, ident, how=ALL, why=DISPELLED, by=None):
        unit = unit.here()
        have = [status for status in unit.statuses if status.id == ident]
        if how == FASTEST and have:
            status = min(have, key=lambda s: min((end for end in s.layers if end is not None), default=1e18))
            if status.count > 1:
                before = status.count
                status.layers.remove(min(status.layers, key=lambda end: 1e18 if end is None else end))
                self._wait(unit, status)
                self.world.emit(unit, STATUS_CHANGED, unit, unit.guid, ident, status.source, False, status.left(self.world.now), status.count, before, status.slot)
                return
            have = [status]
        for status in have:
            self.drop(unit, status, why or DISPELLED, by)

    def _health_moves(self, unit, old):
        """More room for health brings the health with it, in the same share."""
        new = self.full(unit)
        if abs(new - old) > 1e-6 and not unit.down:
            unit.health = min(new, unit.health * new / old if old else new)

    # ---- damage ----

    def defence(self, by, unit, damage):
        if unit.kind == 'creature':
            return (100 + by.level) / (200 + by.level + unit.level)
        armour = self.stat(unit, 'defence')
        return 1 - armour / (armour + 500 + 5 * by.level)

    def strike(self, by, unit, damage, holder=None):
        """One hit. DAMAGE has the words of an ability: coefficient, damage, element, tags, absolute ..."""
        w, unit = self.world, unit.here()
        if not self.can_be_hit(unit):
            return 0.0
        by = by if by is not None and by.alive else holder or w.level
        body = by.here()
        amount = self.stat(body, 'attack') * damage.get('coefficient', 0) + damage.get('damage', 0)
        element, critical = damage.get('element', 'none'), False
        if self.has(unit, 'invincible') or any(name == 'immune' and given in (element, 'physical' if element == 'none' else '') for name, given, _ in self.effects(unit)):
            return 0.0
        if not damage.get('absolute'):
            word = 'physical' if element == 'none' else element
            amount *= max(0.0, 1 + self.total(body, 'damage_percent') / 100) * self.defence(body, unit, damage)
            amount *= max(0.0, 1 - unit.resist.get(word, .1 if unit.kind == 'creature' else 0) - self.total(unit, f'{word}_resistance_percent') / 100)
            amount *= max(0.0, 1 - self.total(unit, 'less_damage_taken_percent') / 100)
        amount = max(0.0, amount)
        left = self._through_shields(unit, by, amount)
        tags, element, strength = list(damage.get('tags', ())), ELEMENTS.get(element, 1300), float(damage.get('element_strength', 0))
        w.emit(unit, HIT, unit, unit.guid, by, amount, tags, element, strength, critical, {0: 3900, 1: 3901, 2: 3902, 3: 3903, 4: 3904}.get(damage.get('level', 0), 3900))
        w.emit(by, HITS, by, by.guid, unit, amount, tags, element, strength, critical)
        w.hits += 1
        self.anger(unit, by, amount * damage.get('hate', 1) + damage.get('more_hate', 0))
        self.lose(unit, left, by)
        return amount

    def _through_shields(self, unit, by, amount):
        for status in list(unit.statuses):
            if status.shield > 0 and amount > 0:
                before, layers = status.shield, status.count
                taken = min(amount, status.shield)
                status.shield, amount = status.shield - taken, amount - taken
                self.world.emit(unit, SHIELD_HIT, unit, unit.guid, by, by.guid if by else 0, status.id, layers, status.count, before, status.shield)
                if status.shield <= 0:
                    self.drop(unit, status, SHIELD_GONE, by)
        return amount

    def lose(self, unit, amount, by=None, deadly=True, through_invincible=True, through_lock=False):
        unit = unit.here()
        if unit.down or not unit.alive or amount <= 0 or unit.kind not in SHIELDED:
            return
        if not through_invincible and self.has(unit, 'invincible') or not through_lock and self.has(unit, 'health_locked'):
            return
        floor = max((given for name, given, _ in self.effects(unit) if name == 'health_floor_percent' and isinstance(given, (int, float))), default=0) / 100 * self.full(unit)
        unit.health = max(unit.health - amount, floor, 0.0 if deadly else min(unit.health, 1.0))
        unit.hurt_by = by
        if unit.health <= 0:
            self.fall(unit, by)

    def heal(self, unit, amount, by=None, tags=(), plain=False):
        unit = unit.here()
        if unit.down or not unit.alive or unit.kind not in SHIELDED:
            return
        if self.has(unit, 'no_healing'):
            return
        amount = max(0.0, amount)
        gained = min(self.full(unit), unit.health + amount) - unit.health
        unit.health += gained
        self.world.emit(unit, HEALED, unit, unit.guid, by, gained, list(tags))
        if by is not None:
            self.world.emit(by, HEALS, by, by.guid, unit, gained, list(tags))
            for owner in list(self.world.units.values()):
                if unit in owner.hate and by is not unit:
                    self.anger(owner, by, gained)

    # ---- going down and coming back ----

    def fall(self, unit, by=None, why=KNOCKED_DOWN):
        w = self.world
        if unit.kind != 'character':
            w.bags.drop_loot(unit)
            w.remove(unit, destroyed=True, by=by)
            return
        if unit.down:
            return
        unit.health, unit.down = 0.0, True
        w.falls += 1
        for owner in list(w.units.values()):
            self.forget(owner, unit)
        for status in list(unit.statuses):
            if (w.config('status', status.id) or {}).get('seconds') is not None:
                self.drop(unit, status, 1509, by)
        w.emit(unit, DOWN, unit, why, by)
        w.emit(unit.player, ALL_DOWN, unit.player, why)
        revive = w.space.revive_rules(unit.player)
        if revive['allowed'] and (revive['lives'] is None or revive['lives'] > 0):
            wait = unit.player.revive_delay if unit.player.revive_delay is not None else revive['delay']
            unit.player.revive_delay = None
            unit.player.revive_tick = w.later(wait, lambda: self.rise(unit.player, spend=True))

    def rise(self, player, spend=False, here=False):
        w, unit = self.world, player.character
        if not unit.down:
            return
        if spend and player.lives is not None:
            player.lives = max(0, player.lives - 1)
        if player.revive_tick:
            player.revive_tick.cancel()
            player.revive_tick = None
        unit.down = False
        unit.health = self.full(unit) * w.space.revive_rules(player)['health'] / 100 or 1.0
        if not here:
            spot = w.space.revive_spot(player)
            if spot:
                w.space.move(unit, *spot)
        w.emit(unit, UP, unit)
        w.emit(player, ALL_UP, player)

    # ---- hate ----

    def keeps_hate(self, unit):
        return unit.kind == 'creature' or unit.kind == 'object' and self.custom and bool(unit.parts.get('records_hate'))

    def share(self, unit):
        return 1.0

    def anger(self, unit, by, amount):
        """UNIT remembers what BY did to it."""
        if by is None or not self.keeps_hate(unit) or not unit.alive:
            return
        by = by.owner.here() if by.kind == 'object' and by.owner is not None and by.owner.kind in ('player', 'character', 'creature') else by.here()
        if by is unit or not by.alive or by.down or not self.hostile(unit.faction, by.faction):
            return
        unit.hate[by] = max(1.0, unit.hate.get(by, 0) + amount * self.share(by))
        self.choose(unit)

    def set_hate(self, unit, target, amount):
        target = target.here()
        if not self.keeps_hate(unit) or not self.hostile(unit.faction, target.faction) or target.down:
            return
        unit.hate[target] = max(1.0, float(amount))
        self.choose(unit)

    def taunt(self, by, unit):
        by = by.here()
        if self.has(unit, 'taunt_immune') or unit.prey is by:
            return
        self.set_hate(unit, by, unit.hate.get(unit.prey, 0) * self.world.settings.get('hate_moves', 1.2) + 1 if unit.prey else 1)
        unit.hate and self.turn(unit, by if by in unit.hate else unit.prey)

    def forget(self, unit, target):
        if target in unit.hate:
            del unit.hate[target]
            self.choose(unit)

    def calm(self, unit):
        unit.hate.clear()
        self.choose(unit)

    def choose(self, unit):
        """Who a unit goes for: it changes its mind when another is hated clearly more."""
        for target in [t for t in unit.hate if not t.alive or t.down]:
            del unit.hate[target]
        best = max(unit.hate, key=unit.hate.get, default=None)
        if unit.prey in unit.hate and unit.hate[best] < unit.hate[unit.prey] * 1.2:
            best = unit.prey
        self.turn(unit, best)

    def turn(self, unit, target):
        w, was = self.world, unit.prey
        fighting = target is not None
        if fighting and not unit.fighting:
            unit.fighting = True
            w.emit(unit, 612 if self.custom else 374, unit, unit.guid)
        if was is not target:
            unit.prey = target
            if self.custom:
                w.emit(unit, 611, unit, unit.guid, was, target)
        if not fighting and unit.fighting:
            unit.fighting = False
            w.emit(unit, 613 if self.custom else 375, unit, unit.guid)
            w.minds.go_home(unit)

    def in_fight(self, unit):
        unit = unit.here()
        return unit.fighting if self.keeps_hate(unit) else any(unit in owner.hate for owner in self.world.units.values())

    def gone(self, unit):
        for status in unit.statuses:
            if status.tick:
                status.tick.cancel()
        for owner in list(self.world.units.values()):
            if unit in owner.hate:
                self.forget(owner, unit)


ELEMENTS = {'none': 1300, 'fire': 1301, 'water': 1302, 'wind': 1303, 'thunder': 1304, 'grass': 1305, 'ice': 1306, 'rock': 1307}
ELEMENT_WORDS = {number: word for word, number in ELEMENTS.items()}

"""A level that runs on this computer: its units, its clock and the events its graphs listen to.

Everything comes from the level file, read with the same views `game read` uses, with numbers in place of names.
What a computer cannot know is left out and listed in `LEFT_OUT`.
"""
from collections import Counter, deque
import heapq
import random

from miliastra.native.core import get
from miliastra.native.readback import CHARACTER_MODEL, LEVEL_ENTITY, PLAYER_MODEL
from miliastra.native.scene import is_creature_id
from miliastra.play.book import Book, held
from miliastra.play.machine import Instance, Machine
from miliastra.play.values import NOWHERE, Fault, equal, zero

STEP = .1                       # seconds between two looks at who moved where
STORM = 4000                    # events in one moment before they are called endless
LEFT_OUT = ('画面和手感', '地形、碰撞和寻路', '官方怪物每一招的动作', '元素反应', '联机延迟')
CREATED, GONE, DESTROYED, CHANGED, ENTER, LEAVE, TIMER, CLOCK = 71, 72, 373, 36, 92, 91, 83, 315
OF_KIND = {'level': 1401, 'object': 1402, 'player': 1403, 'character': 1404, 'creature': 1405}


class Unit:
    """An entity: the level itself, a player, a character, a creature or a thing."""

    def __init__(self, world, ident, kind, template, parts, pos=NOWHERE, rot=NOWHERE, scale=1.0, name='', guid=0):
        self.world, self.id, self.kind, self.template, self.parts, self.name, self.guid = world, ident, kind, template, parts, name, guid
        self.pos, self.rot, self.scale = tuple(map(float, pos)), tuple(map(float, rot)), scale
        self.home = self.pos, self.rot
        self.alive, self.down, self.shown = True, False, True
        self.owner = self.player = self.character = None
        self.number = 0                       # of a player, from 1
        self.vars, self.tokens, self.presets, self.tags, self.graphs, self.listeners = {}, {}, {}, [], [], {}
        self.timers, self.clocks, self.movers = {}, {}, {}
        self.faction = 0
        self.record = self.stretch = None     # the placed object it came from, and how it is stretched
        self.spans = {}                       # how far its areas go, once somebody asked
        world.combat.equip(self)
        world.space.equip(self)
        world.bags.equip(self)

    def __repr__(self):
        return f'<{self.kind} {self.name or self.id}>'

    def here(self):
        """The body that stands somewhere: a player is where the character is."""
        return self.character or self if self.kind == 'player' else self

    def listen(self, inst):
        for number, sites in inst.plan.events.items():
            self.listeners.setdefault(number, []).extend((inst, site) for site in sites)
        for name, sites in inst.plan.signals.items():
            self.world.hearing.setdefault(name, []).extend((inst, site) for site in sites)

    def forget(self, inst):
        inst.alive = False
        self.graphs.remove(inst)
        for number in inst.plan.events:
            self.listeners[number] = [row for row in self.listeners[number] if row[0] is not inst]
        for name in inst.plan.signals:
            self.world.hearing[name] = [row for row in self.world.hearing[name] if row[0] is not inst]


class Tick:
    """Something that is to happen later and can be called off."""
    __slots__ = ('time', 'serial', 'fn')

    def __init__(self, time, serial, fn):
        self.time, self.serial, self.fn = time, serial, fn

    def __lt__(self, other):
        return (self.time, self.serial) < (other.time, other.serial)

    def cancel(self):
        self.fn = None


class World:
    def __init__(self, raw, players=None, seed=1, strict=False, scripts=True, ran=None, saved=None):
        from miliastra.play.combat import Combat
        from miliastra.play.minds import Minds
        from miliastra.play.bags import Bags
        from miliastra.play.screen import Screen
        from miliastra.play.skills import Skills
        from miliastra.play.space import Space

        self.book = book = raw if isinstance(raw, Book) else Book(raw)
        self.strict, self.seed, self.rng = strict, seed, random.Random(seed)
        self.now, self.serial, self.heap, self.queue = 0.0, 0, [], deque()
        self.units, self.hearing, self.players, self.lists = {}, {}, [], {}
        self.ended = None                     # (time, why) once the level is over
        self.results, self.team_results, self.ranks, self.scores, self.log, self.problems, self.lags = {}, {}, {}, {}, [], {}, Counter()
        self.signals, self.at_once, self.same_time, self.after = Counter(), 0, -1.0, []
        self.hits = self.falls = 0            # what happened so far, for whoever plays
        self.counts, self.boards, self.absent, self.sent = Counter(), {}, {}, Counter()
        self.words, self.settings, self.points, self.templates = book.words, book.settings, book.points, book.templates
        self.config, self.label, self.parts_of, self.members = book.config, book.label, book.parts_of, book.members
        self.groups = {ident: dict(row) for ident, row in book.groups.items()}
        self.daytime, self.day_speed = float(self.settings.get('start_hour', 12)), self.settings.get('minutes_per_second', 0) / 60
        self.machine = Machine(book, self, ran)
        self.combat, self.space, self.bags, self.skills, self.minds = Combat(self), Space(self), Bags(self), Skills(self), Minds(self)
        self.kept = saved
        self._place(players)
        self.screens = {player: Screen(self, player, scripts) for player in self.players}
        self._first()

    # ---- setting up ----

    def _variables(self, unit, section, ident):
        for name, token, value in self.book.declared.get((section, ident), ()):
            unit.tokens[name] = token
            try:
                unit.vars[name] = held(value)
            except (ValueError, TypeError, KeyError):
                unit.vars[name] = zero(token)

    def kind_of(self, template):
        return 'creature' if is_creature_id(template) or template and template // 1000000 == 30 else 'object'

    def _place(self, count):
        book = self.book
        self.level = self._unit(LEVEL_ENTITY, 'level', None, book.placed_as(LEVEL_ENTITY), name='关卡', guid=LEVEL_ENTITY, section=5)
        self.placed = {ident: row for ident, row in book.placed.items() if book.models.get(row[0]) not in (PLAYER_MODEL, CHARACTER_MODEL)}
        grouped = {guid for row in self.groups.values() if row['active'] for guid in row['holds']}
        for ident in self.placed:
            if ident in grouped or book.placed_as(ident).get('created_at_start') is not False:
                self.put(ident)
        players = [ident for ident, found in book.models.items() if found == PLAYER_MODEL]
        heroes = [ident for ident, found in book.models.items() if found == CHARACTER_MODEL]
        for number in range(1, count + 1) if count else book.seats():
            own = next((p for p in players if number - 1 in self.parts_of(p).get('player', {}).get('players', ())), players[0] if players else None)
            hero = heroes[players.index(own)] if own in players and len(heroes) == len(players) else heroes[0] if heroes else None
            self._player(number, own, hero)

    def _player(self, number, own, hero):
        spot = self._spawn(number, own)
        player = self._unit(1000 + number, 'player', own, self.parts_of(own), *spot, name=f'玩家{number}', guid=1000 + number, section=4)
        character = self._unit(1100 + number, 'character', hero, self.parts_of(hero), *spot, name=f'玩家{number}的角色', guid=1100 + number, section=4)
        self.book.saved(player)
        if self.kept and number in self.kept:          # what a player had when the last session ended
            from copy import deepcopy
            player.vars.update(deepcopy(self.kept[number]))
        player.character, character.player, character.owner, player.number, character.number = character, player, player, number, number
        side = next((row['id'] for row in self.settings.get('factions', ()) if number in row.get('players', ())), self.usual_faction('player'))
        player.faction = character.faction = side
        self.players.append(player)
        first = player.parts.get('player', {})
        self.skills.become(player, first.get('first_class'), first.get('level', 1))

    def _spawn(self, number, own):
        spawns = [row for row in self.settings.get('spawns', ()) if own in row.get('templates', (own,))] or self.settings.get('spawns', [])
        if spawns:
            row = spawns[(number - 1) % len(spawns)]
            point = self.points.get(row.get('point'))
            if point:
                return point['pos'], point['rot']
        return NOWHERE, NOWHERE

    def usual_faction(self, kind):
        return next((row['id'] for row in self.settings.get('factions', ()) if kind in row.get('starts_with', ())), 0)

    def _unit(self, ident, kind, template, parts, pos=NOWHERE, rot=NOWHERE, scale=1.0, name='', guid=0, section=4, source=None):
        unit = Unit(self, ident, kind, template, parts, pos, rot, scale, name, guid)
        self._variables(unit, section, source if source is not None else template if section == 4 else ident)
        unit.faction = parts.get('faction') or self.usual_faction(kind)
        unit.tags = list(parts.get('unit_tags', ()))
        self.units[ident] = unit
        self.lists.clear()
        for graph in dict.fromkeys(parts.get('graphs', ())):
            self.mount(unit, graph)
        return unit

    def mount(self, unit, graph, context=None):
        plan = self.machine.plans.get(graph)
        if plan is None:
            return None
        inst = Instance(plan, unit, self.words, context)
        unit.graphs.append(inst)
        unit.listen(inst)
        return inst

    def among(self, name, test):
        """The units TEST holds for, kept until one comes or goes: TEST looks only at what a unit is given at its start."""
        found = self.lists.get(name)
        if found is None:
            found = self.lists[name] = [unit for unit in self.units.values() if test(unit)]
        return found

    # ---- units come and go ----

    def put(self, guid, tags=()):
        """Set up an object that was placed in the editor."""
        if guid not in self.placed or guid in self.units:
            return self.units.get(guid)
        template, spot, name = self.placed[guid]
        parts = self.book.placed_as(guid)
        scale = spot['scale'][0] if len(set(spot['scale'])) == 1 else 1.0
        unit = self._unit(guid, self.kind_of(template) if not is_creature_id(guid) else 'creature', template, parts, spot['position_m'], spot['rotation_deg'], scale, name, guid, section=5)
        unit.stretch = tuple(spot['scale'])
        unit.record = guid
        unit.tags += [tag for tag in tags if tag not in unit.tags]
        return unit

    def bring(self, guid, tags=()):
        """Create a placed object while the level runs."""
        if guid not in self.placed:
            raise Fault(f'关卡里没有布设 GUID 为 {guid} 的实体')
        if guid not in self.units:
            self.begin(self.put(guid, tags))
        return self.units[guid]

    def create(self, template, pos=NOWHERE, rot=NOWHERE, owner=None, level=None, tags=()):
        self.serial += 1
        parts = self.parts_of(template)
        if len(self.units) > 6000:
            self.problem('too_many_units', None, f'场上的实体超过了 6000 个，最后创建的是 {self.template_name(template)}')
            return None
        unit = self._unit(2_000_000_000 + self.serial, self.kind_of(template), template, parts, pos, rot, name=self.template_name(template))
        unit.owner, unit.tags = owner, unit.tags + list(tags)
        if level:
            unit.level = level
        self.begin(unit)
        return unit

    def template_name(self, template):
        return self.book.template_names.get(template) or str(template)

    def begin(self, unit):
        """What happens to every unit the moment it is there."""
        for name in unit.parts.get('timers', ()):
            self.start_clock(unit, name)
        self.combat.begin(unit)
        self.space.begin(unit)
        self.minds.begin(unit)
        self.emit(unit, CREATED, unit, unit.guid)

    def _first(self):
        for unit in list(self.units.values()):
            self.begin(unit)
        self.later(STEP, self._step)
        for screen in self.screens.values():
            screen.begin()
        self.settle_queue()

    def remove(self, unit, destroyed=False, by=None):
        if unit is None or not unit.alive or unit.kind in ('level', 'player', 'character'):
            return
        unit.alive = False
        if destroyed:
            self.emit(self.level, DESTROYED, unit, unit.guid, unit.pos, unit.rot, OF_KIND[unit.kind], unit.faction, by, unit.owner, dict(unit.vars))
        self.emit(self.level, GONE, unit.guid)
        self.space.gone(unit)
        self.combat.gone(unit)
        self.minds.gone(unit)
        for timer in [*unit.timers.values(), *unit.clocks.values()]:
            timer.stop()
        for inst in list(unit.graphs):
            unit.forget(inst)
        del self.units[unit.id]
        self.lists.clear()

    # ---- events ----

    def emit(self, unit, number, *outs, token=None):
        """Tell the graphs of a unit. TOKEN: the type of a changed variable; only listeners of that type hear it."""
        for inst, site in unit.listeners.get(number, ()):
            if token is None or not site.outs or site.outs[-1] in (None, token) or token.startswith(('L<', 'D', 'Struct')) and (site.outs[-1] or '').startswith(token[:2]):
                self.queue.append((inst, site, outs, (number, outs)))

    def signal(self, name, source, given):
        self.signals[name] += 1
        for inst, site in list(self.hearing.get(name, ())):
            outs = (inst.unit, inst.unit.guid, source, *given)
            self.queue.append((inst, site, outs, (name, outs)))

    def forward(self, inst, target):
        if inst.source is None:
            return
        key, outs = inst.source
        rows = target.listeners.get(key, ()) if isinstance(key, int) else [row for row in self.hearing.get(key, ()) if row[0].unit is target]
        for other, site in rows:
            self.queue.append((other, site, outs, inst.source))

    def settle_queue(self):
        """Run every event that waits, and those they cause."""
        if self.now != self.same_time:
            self.same_time, self.at_once = self.now, 0
        while self.queue:
            inst, site, outs, source = self.queue.popleft()
            if not inst.alive:
                continue
            self.at_once += 1
            if self.at_once > STORM:
                self.problem('endless_events', inst.plan, f'同一时刻触发了 {STORM} 多次事件，最后一次是「{site.name}」')
                self.queue.clear()
                return
            self.machine.start(inst, site, outs, source)
            if not self.queue and self.after:
                late, self.after = self.after, []
                for fn in late:
                    fn()

    def settle_later(self, fn):
        """Do something once every event of this moment was heard."""
        self.after.append(fn) if self.queue else fn()

    # ---- the clock ----

    def later(self, seconds, fn):
        self.serial += 1
        tick = Tick(self.now + max(0.0, seconds), self.serial, fn)
        heapq.heappush(self.heap, tick)
        return tick

    def _step(self):
        self.minds.step(STEP)
        self.space.step(STEP)
        self.later(STEP, self._step)

    def run(self, until, stop=None):
        """Let time pass until UNTIL, the end of the level or what STOP waits for."""
        self.settle_queue()
        self.settle_screens()
        while self.heap and self.heap[0].time <= until + 1e-9 and self.ended is None:
            if stop is not None and stop():
                return
            tick = heapq.heappop(self.heap)
            if tick.fn is None:
                continue
            self.now = max(self.now, tick.time)
            fn, tick.fn = tick.fn, None
            fn()
            self.settle_queue()
            if not self.heap or self.heap[0].time > self.now + 1e-9:
                self.settle_screens()
        if self.ended is None:
            self.now = max(self.now, until)

    def settle_screens(self):
        """The scripts draw 30 times a second; a look every tenth is enough to hear what they say."""
        for screen in self.screens.values():
            screen.settle()
        self.settle_queue()

    # ---- timers ----

    def start_clock(self, unit, name):
        from miliastra.play.timers import Clock

        row = next((record for ident, record in self.book.records.tables['timer'] if ident == name), None)
        if row is None:
            return False
        if name in unit.clocks:
            unit.clocks[name].stop()
        unit.clocks[name] = Clock(self, unit, name, float(self.config('timer', name).get('seconds', 0)), down=bool(get(row, 3, 0, 0)))
        return True

    # ---- the end ----

    def end(self, why):
        if self.ended is None:
            self.ended = round(self.now, 2), why

    def outcome(self, player):
        """Whether a player won when the level was over."""
        if self.settings.get('settle_by') == 'team':
            return self.team_results.get(player.faction, 4100)
        return self.results.get(player, 4100)

    # ---- what the report is made of ----

    def said(self, inst, line):
        if len(self.log) < 2000:
            self.log.append((round(self.now, 2), inst.plan.name, line))

    def problem(self, kind, plan, text):
        key = kind, plan.name if plan is not None else '', text
        row = self.problems.setdefault(key, [0, round(self.now, 2)])
        row[0] += 1

    def missing(self, plan, unit, name):
        """A graph looked for a custom variable that is not there."""
        key = plan.name, OF_KIND[unit.kind], name
        self.absent.setdefault(key, [0, round(self.now, 2), unit.name])[0] += 1

    def script_problem(self, text):
        self.problem('script', None, text)

    def from_script(self, player, name, given):
        """A signal a script sent to the server."""
        self.sent[name] += 1
        listeners = self.hearing.get(name, ())
        if not listeners:
            self.problem('unheard_signal', None, f'脚本发出的信号「{name}」没有节点图监听')
            return
        tokens = [token for token in listeners[0][1].outs[3:]]
        self.signal(name, player, [self._from_script(token, one) for token, one in zip(tokens, list(given) + [None] * len(tokens))])

    def _from_script(self, token, one):
        if one is None:
            return zero(token, self.words)
        if isinstance(one, dict) and token == 'Vec':
            return tuple(float(one.get(k, 0)) for k in 'xyz')
        if token == 'Ety':
            return self.units.get(one)
        if token and token.startswith('L<'):
            return [self._from_script(token[2:-1], row) for row in (one.values() if isinstance(one, dict) else one)]
        return float(one) if token == 'Flt' else int(one) if token in ('Int', 'Gid', 'Cfg', 'Pfb', 'Fct') and not isinstance(one, str) else one

    def loads(self, plan, count):
        second = int(self.now)
        self.machine.load[second] += count
        if count > self.machine.longest.get(plan.name, 0):
            self.machine.longest[plan.name] = count

    def to_script(self, name, player, given):
        if player is not None and player.kind == 'character':
            player = player.player
        if player in self.screens:
            self.screens[player].receive(name, given)

    def change(self, unit, name, value, tells):
        """A custom variable of a unit gets a new value. Only a declared one can."""
        if name not in unit.vars:
            raise Fault(f"{'关卡' if unit.kind == 'level' else dict(player='玩家', character='角色').get(unit.kind, unit.name or '实体')}上没有自定义变量「{name}」")
        if unit.tokens.get(name) == 'Ety' and value.__class__ is int:
            value = None
        old, unit.vars[name] = unit.vars[name], value
        token = unit.tokens.get(name)
        plain = not isinstance(value, (list, dict))
        if tells and not (plain and equal(old, value)):
            self.emit(unit, CHANGED, unit, unit.guid, name, old if plain else None, value if plain else None, token=token)


__all__ = ['LEFT_OUT', 'OF_KIND', 'STEP', 'Unit', 'World']

"""Plays a level the way people do who see it for the first time.

A player walks to the areas and options there are, fights what is hostile, picks things up, presses buttons, picks cards,
buys and clicks what a script draws. What was not tried yet comes first, and what set something new in motion is done again.
Several plays go one after another with different manners, so that a level is both played well and played badly.
"""
import math
import re
import time

from miliastra.play.space import within
from miliastra.play.values import flat

BACK = re.compile('重来|再来|重新|重开|退出|返回|离开|关闭|跳过|restart|again|exit|close|quit|back|cancel', re.I)      # what takes somebody out of what they are doing
WAIT = 1.0                           # somebody else may still be moving when the screen just changed
BEAT = .5                            # seconds between two decisions
RUN = 5.2
NEAR, REACH = 2.2, 9.0
# How somebody plays: what they do and what they leave alone.
MANNERS = {
    'plays': {'walks', 'fights', 'presses', 'chooses', 'buys', 'takes'},
    'waits': set(),
    'careless': {'walks', 'chooses', 'presses', 'takes'},
    'fights': {'fights', 'walks', 'chooses', 'takes'},
    'clicks': {'presses', 'chooses', 'buys'},
}


class Memory:
    """What was tried in all plays of a level and whether it set something new in motion."""

    def __init__(self):
        self.uses, self.finds, self.harm, self.ran, self.sights = {}, {}, {}, set(), set()
        self.dead, self.open = set(), set()     # rows of clicks that led to a game that was not won, and all rows so far

    def worth(self, key, rng, careless=False):
        uses = self.uses.get(key, 0)
        return (1 + 4 * self.finds.get(key, 0) / (1 + uses / 4)) / (1 + uses) * rng.uniform(.5, 1.5) / (1 if careless else 1 + 5 * self.harm.get(key, 0))

    def used(self, key):
        self.uses[key] = self.uses.get(key, 0) + 1


class Hand:
    """One player at work."""

    def __init__(self, world, player, memory, manner, rng):
        self.world, self.player, self.memory, self.does, self.rng = world, player, memory, MANNERS[manner], rng
        self.careless, self.sight, self.idle, self.path = manner == 'careless', None, set(), ()      # IDLE: what did nothing as long as the screen looks like this
        self.goal, self.since, self.last, self.bound, self.been, self.card_since, self.fallen, self.moved, self.scene, self.calm = None, 0.0, None, None, {}, {}, False, None, None, 0.0
        self.done = []                      # (time, what) of this play

    # ---- what there is to do ----

    def beat(self):
        w = self.world
        if w.ended or not self.does:
            return
        self._learn()
        self._cards()
        self._shop()
        if 'presses' in self.does:
            self._press()
        hero = self.player.character
        if hero.down:
            self.goal = None
            return
        if 'chooses' in self.does:
            self._options(hero)
        if 'takes' in self.does:
            for pile in w.bags.near(hero):
                self._did(('take', w.label('element', pile.template)), '捡起掉落物')
                w.bags.take(hero, pile)
        if 'fights' in self.does and self._fight(hero):
            return
        if 'walks' in self.does:
            self._walk(hero)

    def worth(self, key):
        return self.memory.worth(key, self.rng, self.careless)

    def _learn(self):
        """What ran for the first time since the last thing done goes to the credit of that."""
        w, memory = self.world, self.memory
        down = self.player.character.down
        if down and not self.fallen and self.bound:
            memory.harm[self.bound] = memory.harm.get(self.bound, 0) + 1
        self.fallen = down
        if w.machine.news:
            if self.last:
                memory.finds[self.last] = memory.finds.get(self.last, 0) + len(w.machine.news)
            w.machine.news.clear()
        screen = w.screens[self.player]
        if screen.host:
            sight = screen.words()
            if sight != self.sight:
                self.sight, self.idle = sight, set()
                if self.moved is not None:
                    self.path += self.moved,
                    memory.open.add(self.path)
            self.moved = None
            sight = re.sub(r'[\d\s:.%]+', ' ', sight)
            if sight != self.scene:
                self.scene, self.calm = sight, w.now
            if sight not in memory.sights and len(memory.sights) < 400:
                memory.sights.add(sight)
                if self.last and self.last[0] in ('click', 'key', 'button'):
                    memory.finds[self.last] = memory.finds.get(self.last, 0) + 1

    def _did(self, key, words):
        self.last = key
        self.memory.used(key)
        if not self.done or self.done[-1][1] != words:
            self.done.append((round(self.world.now, 1), words))

    def _cards(self):
        w, screen = self.world, self.world.screens[self.player]
        for choice in list(screen.cards):
            began = self.card_since.setdefault(id(choice), w.now)
            if w.now - began < 1.5:
                continue
            count = max(choice.least, min(1, len(choice.results), choice.most or 1))
            ways = list(range(len(choice.results)))
            ways.sort(key=lambda k: -self.worth(('card', choice.index, choice.results[k])))
            picked = [choice.results[k] for k in ways[:count]]
            for one in picked:
                self._did(('card', choice.index, one), f'选了卡牌 {one}')
            screen.answer(choice, picked)

    def _shop(self):
        w, screen = self.world, self.world.screens[self.player]
        if not screen.shop:
            return
        unit, number = screen.shop
        shelf, bought = unit.shops.get(number), 0
        if shelf and 'buys' in self.does and unit.alive:
            goods = sorted(shelf['goods'], key=lambda good: -self.worth(('buy', unit.template, good)))
            for good in goods[:3]:
                if w.bags.buy(self.player, unit, number, good):
                    self._did(('buy', unit.template, good), f"买了{w.label(('item', 'equipment'), shelf['goods'][good]['item'])}")
                    bought += 1
            for item in list(shelf['buys']):
                if not bought and w.bags.sell(self.player, unit, number, item):
                    self._did(('sell', unit.template, item), f"卖了{w.label(('item', 'equipment'), item)}")
        screen.shop = None

    def _press(self):
        """One button or one place of the script every beat, the least tried first."""
        w, screen = self.world, self.world.screens[self.player]
        ways = [(('button', ident), name, ident, None) for ident, name in screen.buttons()]
        if screen.host and w.now >= screen.looked and (w.now - self.calm >= WAIT or w.now - screen.looked > 5):
            screen.looked = w.now + (.5 if screen.sent or not screen.quiet else 3.0)
            found = screen.offers()
            ways += [(('click', row['name']), row['text'] or row['name'], row, None) for row in found['controls'] if not row['covered']]
            ways += [(('key', name), name, None, name) for name in found['keys'] if not name.endswith('Up')]
        hero = self.player.character
        ways += [(('skill', held.config), w.label('skill', held.config), held, None) for slot, rows in getattr(hero, 'skills', {}).items() if slot not in (0, 3102, 3103) for held in rows[:1]
                 if not hero.down and w.skills.ready(hero, held)]
        for page, rows in screen.pages.items():
            ways.append((('page', page), str(page), (page, rows), None))
        ways = [way for way in ways if way[0] not in self.idle] or ways
        if not ways:
            return
        if self.path or screen.host:                # not into what already led to a lost game
            fresh = [way for way in ways if self.path + (way[0],) not in self.memory.dead]
            if self.path and not [way for way in fresh if not BACK.search(way[1])]:
                self.memory.dead.add(self.path)
            known = [way for way in fresh if self.path + (way[0],) in self.memory.open and not BACK.search(way[1])]
            ways = known or fresh or ways
        best = max(ways, key=lambda way: self.worth(way[0]) * (.1 if BACK.search(way[1]) else 1))
        key, name, what, press = best
        if self.rng.random() > max(.6 if key[0] == 'click' else .05, 3 * self.worth(key)):      # it did nothing new for long
            return
        if key[0] == 'click':
            self.idle.add(key)
            self.moved = key
            if BACK.search(name):
                self.memory.dead.add(self.path)
                self.path, self.moved = (), None
        self._did(key, {'key': f'按键 {name}', 'skill': f'用了技能「{name}」'}.get(key[0], f'按了「{name}」'))
        if key[0] == 'skill':
            w.skills.use(hero, what)
        elif key[0] == 'button':
            screen.press(what)
        elif key[0] == 'click':
            big = what['width'] > 400 and what['height'] > 400
            screen.click(what['id'], (self.rng.uniform(.05, .95), self.rng.uniform(.05, .95)) if big else (.5, .5))
        elif key[0] == 'key':
            screen.key(press)
        else:
            page, rows = what
            entry = self.rng.choice(sorted(rows) or [1])
            shown = rows.get(entry, [])
            w.emit(self.player, 826, self.player, self.player.guid, page, 1, [entry], shown[:1])

    def _options(self, hero):
        w = self.world
        found = [row for row in w.space.offers(hero) if w.now - self.been.get(('option', row[0].id, row[1]), -99) > 4]
        if not found:
            return
        unit, number, words = max(found, key=lambda row: self.worth(('option', row[0].template, row[1])))
        self.been['option', unit.id, number] = w.now
        self._did(('option', unit.template, number), f"在{unit.name or '物件'}上选了「{words or number}」")
        w.space.choose(hero, unit, number)

    # ---- fighting ----

    def foes(self, hero):
        w = self.world
        return [unit for unit in w.units.values() if unit.kind in ('creature', 'character', 'object') and unit is not hero and w.combat.can_be_hit(unit) and w.combat.hostile(hero.faction, unit.faction)
                and (unit.kind != 'object' or unit.parts.get('hurtbox')) and not w.combat.has(unit, 'no_lock_on')]

    def _fight(self, hero):
        w = self.world
        skills = [held for slot, rows in getattr(hero, 'skills', {}).items() if slot not in (0, 3102, 3103) for held in rows[:1]]
        if not skills:
            return False
        foes = self.foes(hero)
        if not foes:
            return False
        foe = min(foes, key=lambda unit: flat(unit.pos, hero.pos) + (0 if hero in unit.hate else 6))
        away = flat(foe.pos, hero.pos)
        if away > REACH * 4 and self.rng.random() < .7 and not foe.fighting:
            return False
        ready = [held for held in skills if w.skills.ready(hero, held)]
        close = NEAR + .5 * (foe.scale if foe.kind == 'object' else 1)
        if away > close:
            step = (foe.pos[0] + (hero.pos[0] - foe.pos[0]) / away * close * .8, foe.pos[1], foe.pos[2] + (hero.pos[2] - foe.pos[2]) / away * close * .8)
            w.space.walk(hero, step, RUN, .2)
            ready = [held for held in ready if away <= REACH]
        if ready:
            held = max(ready, key=lambda one: self.worth(('skill', one.config)) + (.3 if one.slot != 3100 else 0))
            if w.skills.use(hero, held, foe):
                self._did(('skill', held.config), f"用了技能「{w.label('skill', held.config)}」")
        return True

    # ---- going somewhere ----

    def places(self, hero):
        """(key, unit, place, words) of everything worth walking to."""
        w, found = self.world, []
        for unit in w.units.values():
            if unit is hero or unit.kind in ('level', 'player') or not unit.alive:
                continue
            for number, row in unit.triggers.items():
                if row['active'] and 'character' in row['targets'] and row['area'] and unit.listeners:
                    found.append((('area', unit.template, number), unit, ('area', number), f"走进{unit.name or '物件'}的触发区"))
            if 'chooses' in self.does and any(unit.options.values()):
                found.append((('options', unit.template), unit, ('options', 0), f"走到{unit.name or '物件'}"))
            if unit.pile and 'takes' in self.does:
                found.append((('pile', unit.template), unit, ('pile', 0), '走向掉落物'))
        if 'fights' not in self.does:
            found += [(('foe', unit.template), unit, ('pile', 0), f'走向{unit.name}') for unit in self.foes(hero) if unit.kind == 'creature']
        return found

    def _spot(self, unit, what):
        from miliastra.play.space import boxes

        kind, number = what
        areas = unit.triggers[number]['area'] if kind == 'area' and number in unit.triggers else (unit.parts.get('options') or {}).get('area') if kind == 'options' else None
        if not areas:
            return unit.pos
        middle = boxes(unit, areas[0])[0]
        if kind == 'area':                         # stand so that the body is inside, whatever the height of the area
            for low in (-.9, 0.0, -1.6, .9):
                spot = middle[0], middle[1] + low, middle[2]
                if within(unit, areas[0], (spot[0], spot[1] + .9, spot[2]), .3):
                    return spot
        return middle[0], middle[1] - .9, middle[2]

    def _walk(self, hero):
        w = self.world
        if self.goal is not None:
            unit, what = self.goal
            if not unit.alive or w.now - self.since > 60:
                self.goal = None
            else:
                spot = self._spot(unit, what)
                if math.dist((spot[0], 0, spot[2]), (hero.pos[0], 0, hero.pos[2])) > .3:
                    w.space.walk(hero, spot, RUN, .1)
                    return
                self.goal = None
        found = [row for row in self.places(hero) if w.now - self.been.get((row[1].id, row[2]), -999) > 15 and (self.careless or not self.memory.harm.get(row[0]))]
        if not found:
            return
        key, unit, what, words = max(found, key=lambda row: self.worth(row[0]) / (1 + math.dist(row[1].pos, hero.pos) / 25))
        self.been[unit.id, what] = w.now
        self.goal, self.since, self.bound = (unit, what), w.now, key
        self._did(key, words)
        w.space.walk(hero, self._spot(unit, what), RUN, .1)


class Play:
    """One play of a level from the start to its end or until SECONDS are over."""

    def __init__(self, raw, memory, manner='plays', seed=1, players=None, seconds=300.0, scripts=True, strict=False, goals=None, wall=None):
        import random

        from miliastra.play.world import World

        self.manner, self.seed, self.wall = manner, seed, wall
        self.world = w = World(raw, players=players, seed=seed, strict=strict, scripts=scripts, ran=memory.ran)
        rng = random.Random(seed * 7919 + 13)
        self.hands = [Hand(w, player, memory, manner if player is w.players[0] or manner != 'waits' else 'plays', rng) for player in w.players]
        self.goals, self.reached, self.seconds, self.usual = goals or {}, {}, seconds, set()      # USUAL: goals that already hold when the level opens

    def run(self):
        w, began = self.world, time.time()
        try:
            while w.ended is None and w.now < self.seconds and 'win' not in self.reached and (self.wall is None or time.time() - began < self.wall):
                w.run(w.now + BEAT)
                for hand in self.hands:
                    hand.beat()
                w.settle_queue()
                self._look()
        finally:
            for screen in w.screens.values():
                screen.close()
        return self

    def _look(self):
        """Whether one of the goals of the description is reached."""
        w = self.world
        for name, goal in self.goals.items():
            held = meets(w, w.players[0], goal)
            if w.now <= 1.0 and held:
                self.usual.add(name)
            elif held and name not in self.usual:
                self.reached.setdefault(name, round(w.now, 1))      # a script goes on after a lost game
            elif not held:
                self.usual.discard(name)

    def endings(self):
        """How it ended for everybody: in a match one side wins and the other loses."""
        if self.reached or self.world.ended is None:
            return set(self.reached)
        return {{4101: 'win', 4102: 'lose'}.get(self.world.outcome(player), 'over') for player in self.world.players}

    def ending(self):
        """'win', 'lose', 'over' for an end without a result, or None when it did not end."""
        if self.reached:
            return 'win' if 'win' in self.reached else 'lose'
        if self.world.ended is None:
            return None
        return {4101: 'win', 4102: 'lose'}.get(self.world.outcome(self.world.players[0]), 'over')


def meets(world, player, goal):
    """GOAL: {'text': words on the screen of the script} or {'variable': name, '==' and the like: number, 'on': 'level'}."""
    if 'text' in goal:
        wanted = goal['text'] if isinstance(goal['text'], list) else [goal['text']]
        shown = world.screens[player].words()
        return any(words in shown for words in wanted)
    unit = world.level if goal.get('on') == 'level' else player
    held = unit.vars.get(goal.get('variable'))
    if held is None:
        return False
    return all({'==': held == number, '>=': held >= number, '<=': held <= number, '>': held > number, '<': held < number}[sign] for sign, number in goal.items() if sign in ('==', '>=', '<=', '>', '<'))


__all__ = ['MANNERS', 'Memory', 'Play']

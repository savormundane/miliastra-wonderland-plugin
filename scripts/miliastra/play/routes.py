"""Routes: one or two players go, step by step, where whoever made a level says, and what they should see is checked.

A route starts a new game of the level, in the same model the automatic plays use. A step moves one player, waits,
presses something on the screen or opens the screen again, and may say what should hold afterwards. Messages from the
level to a screen can be told to come late, twice or never. Nothing from the route reaches the level but what a player
does: the level decides with its own nodes and scripts.
"""
import math

from authoring_io import require_fields
from miliastra.play.ground import SPEED, STRIDE, Ground
from miliastra.play.space import ENTERED, LEFT, boxes
from miliastra.play.values import NOWHERE

ACTIONS = ('to', 'walk', 'wait', 'press', 'reconnect')
WHY = {'obstacle': '挡住去路', 'gap': '脚下没有足够的支撑', 'step': '地面高差超出可迈范围', 'missed': '到了地方却没有进入区域',
       'teleported': '途中被传送走了', 'settled': '途中关卡已经结算'}
RESULTS = {4101: 'win', 4102: 'lose'}


class Stop(ValueError):
    """The route cannot go on: what was expected does not hold."""

    def __init__(self, text, difference=None):
        super().__init__(text)
        self.difference = difference


def checked(routes):
    """`routes` of a game description: {name: {"players": 1 or 2, "faults": [...], "steps": [...]}}."""
    if not isinstance(routes, dict) or not 1 <= len(routes) <= 40:
        raise ValueError('routes 写 1 到 40 条路线，每条一个名字')
    for name, route in routes.items():
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValueError('路线要有名字，最多 100 个字')
        label = f'路线「{name}」'
        require_fields(route, ('players', 'faults', 'steps'), ('steps',))
        if route.get('players', 1) not in (1, 2) or type(route.get('players', 1)) is not int:
            raise ValueError(f'{label}的 players 是 1 或 2')
        steps = route['steps']
        if not isinstance(steps, list) or not 1 <= len(steps) <= 256:
            raise ValueError(f'{label}要有 1 到 256 步')
        for number, step in enumerate(steps, 1):
            require_fields(step, ('player', *ACTIONS, 'expect'))
            if sum(key in step for key in ACTIONS) > 1 or not set(step) - {'player'}:
                raise ValueError(f'{label}第 {number} 步只做一件事，或者只写 expect')
            if step.get('player', 1) not in range(1, route.get('players', 1) + 1) or type(step.get('player', 1)) is not int:
                raise ValueError(f'{label}第 {number} 步的 player 超出了人数')
            if 'wait' in step and (type(step['wait']) not in (int, float) or not 0 <= step['wait'] <= 3600):
                raise ValueError(f'{label}第 {number} 步等 0 到 3600 秒')
            if 'reconnect' in step and step['reconnect'] is not True:
                raise ValueError(f'{label}第 {number} 步的 reconnect 写 true')
            if 'press' in step and (not isinstance(step['press'], str) or not step['press'].strip()):
                raise ValueError(f'{label}第 {number} 步的 press 写按钮上的字或控件名')
            if not isinstance(step.get('expect', {}), dict):
                raise ValueError(f'{label}第 {number} 步的 expect 写要核对的结果')
        faults = route.get('faults', [])
        if not isinstance(faults, list) or len(faults) > 64:
            raise ValueError(f'{label}的 faults 最多 64 条')
        for fault in faults:
            require_fields(fault, ('player', 'signal', 'occurrence', 'action', 'seconds'), ('signal', 'occurrence', 'action'))
            if fault.get('player', 1) not in range(1, route.get('players', 1) + 1) or type(fault['occurrence']) is not int or fault['occurrence'] < 1 \
                    or fault['action'] not in ('drop', 'duplicate', 'delay') or not isinstance(fault['signal'], str) \
                    or (fault['action'] == 'delay') != ('seconds' in fault) or type(fault.get('seconds', 0)) not in (int, float) or not 0 <= fault.get('seconds', 0) <= 120:
                raise ValueError(f'{label}的消息故障写 signal、occurrence（第几次）、action（drop、duplicate 或 delay，delay 再写 seconds），可写 player')
    return routes


def same(actual, expected):
    if type(expected) in (int, float) and type(actual) in (int, float):
        return math.isclose(actual, expected, abs_tol=1e-4, rel_tol=0)
    if isinstance(expected, list):
        return isinstance(actual, (list, tuple)) and len(actual) == len(expected) and all(same(a, b) for a, b in zip(actual, expected))
    return type(actual) is type(expected) and actual == expected


def compare(expected, state, prefix=''):
    """How many values were checked. Raises Stop at the first one that is not as expected."""
    count = 0
    for key, value in expected.items():
        field = prefix + key
        if key not in state:
            raise Stop(f'没有可以核对的「{field}」', {'field': field, 'expected': value, 'actual': None})
        if isinstance(state[key], dict) and key != 'movement' or isinstance(value, dict):
            if not isinstance(value, dict) or not value or not isinstance(state[key], dict):
                raise Stop(f'「{field}」写要核对的各项', {'field': field, 'expected': value, 'actual': state[key]})
            count += compare(value, state[key], field + '.')
            continue
        if not same(state[key], value):
            raise Stop(f'{field} 应为 {value!r}，实际是 {state[key]!r}', {'field': field, 'expected': value, 'actual': state[key]})
        count += 1
    return count


class Run:
    """One route: a new game of the level and the players in it."""

    def __init__(self, book, players=1, faults=()):
        from miliastra.play.screen import plain
        from miliastra.play.world import World

        run = self
        self.events, self.faults, self.seen, self.serial = [], [{'rule': rule, 'hits': 0, 'delivered': 0} for rule in faults], {}, 0

        class Played(World):
            def __init__(world, *given, **more):
                run.world = world
                World.__init__(world, *given, **more)

            def to_script(world, name, player, given):
                if player is not None and player.kind == 'character':
                    player = player.player
                if player in world.screens:
                    run.message(player, name, [plain(one) for one in given], given)

            def emit(world, unit, number, *outs, token=None):
                if number in (ENTERED, LEFT) and outs and getattr(outs[0], 'player', None) is not None:
                    run.log('enter' if number == ENTERED else 'exit', player=outs[0].player.number, area=unit.name)
                return World.emit(world, unit, number, *outs, token=token)

        self.world = w = Played(book, players=players, seed=1)
        self.ground, self.footing, self.carried, self.blocked = Ground(w), {}, set(), {}
        w.space._look()
        w.settle_queue()
        w.settle_screens()

    # ---- what happens ----

    def log(self, kind, **detail):
        if len(self.events) < 4000:
            self.events.append({'at': round(self.world.now, 3), 'kind': kind, **detail})

    def message(self, player, name, params, given):
        """The level sends a message to a screen; a fault may hold it back, send it twice or lose it."""
        number = player.number
        self.seen[number, name] = self.seen.get((number, name), 0) + 1
        copies, later, fault = 1, 0.0, None
        for row in self.faults:
            rule = row['rule']
            if rule.get('player', 1) == number and rule['signal'] == name and rule['occurrence'] == self.seen[number, name]:
                fault = row
                row['hits'] += 1
                copies = {'drop': 0, 'duplicate': 2, 'delay': 1}[rule['action']]
                later = rule.get('seconds', 0)
        self.log('send', player=number, name=name, params=params, copies=copies)
        for _ in range(copies):
            deliver = lambda: self._deliver(player, name, params, given, fault)
            self.world.later(later, deliver) if later else deliver()

    def _deliver(self, player, name, params, given, fault):
        screen = self.world.screens.get(player)
        if screen is None:
            return
        screen.receive(name, given)
        self.log('receive', player=player.number, name=name, params=params)
        if fault:
            fault['delivered'] += 1

    # ---- where ----

    def areas(self):
        """name -> middle of the first area of every unit that notices who comes in."""
        found = {}
        for unit in self.world.units.values():
            for number, row in unit.triggers.items():
                if row['area']:
                    found.setdefault(unit.name, []).append((unit, number, boxes(unit, row['area'][0])[0]))
                    break
        return found

    def target(self, player, where):
        """A point for a step: an area by the name of its unit, '@spawn', [x, z] or [x, y, z]."""
        character = player.character
        if where == '@spawn':
            return tuple(character.home[0]), None
        if isinstance(where, str):
            rows = self.areas().get(where, [])
            if len(rows) != 1:
                raise ValueError(f'关卡里{"没有" if not rows else "有几个"}名叫「{where}」的触发区')
            return rows[0][2], rows[0][:2]
        if isinstance(where, list) and len(where) in (2, 3) and all(type(v) in (int, float) and abs(v) < 1e5 for v in where):
            return (where[0], character.pos[1], where[1]) if len(where) == 2 else tuple(where), None
        raise ValueError('目标写触发区的名字、@spawn、[x, z] 或 [x, y, z]')

    def inside(self, player):
        character = player.character
        return sorted({unit.name for unit in self.world.space.holders for inside in unit.inside.values() if character in inside})

    def _place(self, player, point):
        """Put a character there at once and let the areas notice. A string when the level took it elsewhere or ended."""
        w = self.world
        w.space.move(player.character, point)
        w.space._look()
        w.settle_queue()
        if w.ended is not None:
            return 'settled'
        if math.dist(player.character.pos, point) > 1e-6:
            return 'teleported'
        return None

    def to(self, player, where):
        """Straight there in no time, through whatever is on the way, noticing every area crossed."""
        goal, area = self.target(player, where)
        start = player.character.pos
        count = max(1, math.ceil(math.dist(start, goal) / STRIDE))
        for k in range(1, count + 1):
            point = tuple(a + (b - a) * k / count for a, b in zip(start, goal))
            interrupted = self._place(player, point)
            if interrupted:
                if area and player.character not in area[0].inside[area[1]]:
                    raise Stop(f'没有到「{where}」，{WHY[interrupted]}')
                return
        if area and player.character not in area[0].inside[area[1]]:
            raise Stop(f'到了「{where}」的中间，却没有进入它的触发区')

    def step(self, player, ax, az):
        """One small step to (ax, az) on what carries, in no time. None when it was taken, else why not."""
        ground, character = self.ground, player.character
        self.world.space.catch_up()
        self.blocked = {}
        if ground.unknown:
            ay = character.pos[1]
        else:
            at, standing = self.footing.get(player, (None, None))
            if at != character.pos:            # put down or moved by the level: find the ground again
                standing, status, under = ground.stand(character.pos[0], character.pos[2], character.pos[1], start=True)
                if standing is None:
                    self.blocked = {'blocked_at_m': [round(character.pos[0], 3), round(character.pos[2], 3)], 'blocked_by': ground.named(under)}
                    return 'gap' if status == 'gap' else status
            ay, status, under = ground.stand(ax, az, standing)
            if ay is None:
                self.blocked = {'blocked_at_m': [round(ax, 3), round(az, 3)], 'blocked_by': ground.named(under)}
                return status
            self.carried |= under
            point = (ax, ay + .02, az)
            interrupted = self._place(player, point)
            if not interrupted:
                self.footing[player] = character.pos, ay
            return interrupted
        return self._place(player, (ax, ay, az))

    def walk(self, player, where):
        """Walk there at 4 metres a second, on what carries and around nothing."""
        w, ground = self.world, self.ground
        goal, area = self.target(player, where)
        character = player.character
        x, _, z = character.pos
        distance = math.hypot(goal[0] - x, goal[2] - z)
        if distance > 100:
            raise ValueError('一步最多走 100 米')
        count = max(1, math.ceil(distance / STRIDE))
        seconds = distance / (count * SPEED)
        self.carried, status, reached = set(), 'clear', False
        for k in range(1, count + 1):
            was = character.pos
            w.run(w.now + seconds)
            if w.ended is not None or character.pos != was:
                status = 'settled' if w.ended is not None else 'teleported'
                break
            reason = self.step(player, x + (goal[0] - x) * k / count, z + (goal[2] - z) * k / count)
            if reason:
                status = reason
                break
            reached = k == count
        if area:
            reached = character in area[0].inside[area[1]]
            if not reached and status == 'clear':
                status = 'missed'
        movement = {'reached': reached, 'reason': status, **(self.blocked if status in ('gap', 'step', 'obstacle') else {}),
                    'surfaces': sorted({ground.shapes[ident]['name'] for ident in self.carried})}
        if ground.unknown:
            movement['ground'] = ground.unknown
        self.log('walk', player=player.number, target=where, reached=reached, reason=status)
        return movement

    def press(self, player, words):
        """Press a button of the editor or a control a script draws, by its words or its name."""
        screen = self.world.screens[player]
        screen.settle()
        buttons = [ident for ident, said in screen.buttons() if said == words or screen.controls[ident]['name'] == words]
        drawn = [row for row in screen.offers()['controls'] if words in (row.get('text'), row.get('name'))]
        if len(buttons) + len(drawn) != 1:
            raise Stop(f'画面上{"没有" if not buttons and not drawn else "有几个"}写着「{words}」的按钮')
        screen.press(buttons[0]) if buttons else screen.click(drawn[0]['id'])
        self.log('press', player=player.number, control=words)
        self.world.settle_queue()
        self.world.settle_screens()

    def reconnect(self, player):
        """The screen of a player opens again from nothing, as after coming back to the game."""
        from miliastra.play.screen import Screen

        w = self.world
        w.screens[player].close()
        w.screens[player] = screen = Screen(w, player)
        screen.begin()
        self.log('client_start', player=player.number)
        w.settle_queue()

    # ---- what holds ----

    def objects(self, names):
        self.world.space.catch_up()
        found = {}
        for name in names:
            units = [unit for unit in self.world.units.values() if unit.kind == 'object' and unit.name == name]
            if len(units) != 1:
                raise Stop(f'关卡里{"没有" if not units else "有几个"}名叫「{name}」的物件')
            unit = units[0]
            look = self.ground.shapes.get(unit.id, {}).get('look', {})
            found[name] = {'visible': unit.shown, 'collision': unit.solid if getattr(unit, 'solid', None) is not None else bool(look.get('solid', True)),
                           'moving': bool(unit.movers), 'position_m': [round(v, 4) for v in unit.pos], 'rotation_deg': [round(v, 4) for v in unit.rot]}
        return found

    def state(self, player, objects=()):
        from miliastra.play.screen import plain

        w = self.world
        screen = w.screens[player]
        labels = screen.host.request('labels', soft=True).get('labels', []) if screen.host else []
        text = {}
        for row in labels:
            text.setdefault(row['name'], row['text'])
        found = {'variables': {k: plain(v) for k, v in player.vars.items()}, 'level': {k: plain(v) for k, v in w.level.vars.items()},
                 'text': text, 'position_m': [round(v, 4) for v in player.character.pos], 'inside': self.inside(player),
                 'result': 'playing' if w.ended is None else RESULTS.get(w.outcome(player), 'unspecified')}
        if objects:
            found['objects'] = self.objects(objects)
        return found

    def close(self):
        for screen in self.world.screens.values():
            screen.close()


def run(book, name, route):
    """Play one route. The report says how far it got and what differed."""
    players = route.get('players', 1)
    report = {'name': name, 'players': players, 'status': 'passed', 'checked': 0, 'steps': []}
    game = None
    try:
        game = Run(book, players, route.get('faults', ()))
        w = game.world
        for number, step in enumerate(route['steps'], 1):
            player = w.players[step.get('player', 1) - 1]
            row = {'step': number, 'player': player.number, 'input': step}
            report['steps'].append(row)
            if w.ended is not None and set(step) & set(ACTIONS) - {'wait'}:
                raise Stop('关卡已经结算，后面的事要另起一条路线')
            movement = None
            if 'to' in step:
                game.to(player, step['to'])
            elif 'walk' in step:
                movement = game.walk(player, step['walk'])
            elif 'wait' in step:
                w.run(w.now + step['wait'])
            elif 'press' in step:
                game.press(player, step['press'])
            elif 'reconnect' in step:
                game.reconnect(player)
            expect = step.get('expect', {})
            row.update(at=round(w.now, 3), state=game.state(player, expect.get('objects', ())))
            if movement:
                row['state']['movement'] = movement
                wanted = expect.get('movement', {})
                if not movement['reached'] and wanted.get('reached') is not False:
                    where = f"在 {movement['blocked_at_m']} 附近" if 'blocked_at_m' in movement else ''
                    names = '、'.join(f"「{b['name']}」" + (f"的「{b['part']}」" if 'part' in b else '') for b in movement.get('blocked_by', ()))
                    raise Stop(f"没有走到「{step['walk']}」，{where}{names}{WHY.get(movement['reason'], movement['reason'])}",
                               {'field': 'movement.reached', 'expected': True, 'actual': False, 'movement': movement})
            report['checked'] += compare(expect, row['state'])
        missed = [row['rule'] for row in game.faults if not row['hits']]
        if missed:
            raise Stop(f"消息「{missed[0]['signal']}」没有发到第 {missed[0]['occurrence']} 次，安排的故障没有发生")
    except Stop as stop:
        report.update(status='failed', message=str(stop))
        if stop.difference:
            report['difference'] = stop.difference
    except ValueError as exc:
        report.update(status='failed', message=str(exc))
    finally:
        if game:
            game.close()
            report.update(time=round(game.world.now, 3), events=game.events, faults=game.faults,
                          problems=[text for (_, _, text) in game.world.problems][:20])
    if report['status'] == 'failed' and report['steps']:
        report['message'] = f"第 {report['steps'][-1]['step']} 步：" + report['message']
    return report


def play(book, routes):
    return [run(book, name, route) for name, route in routes.items()]


__all__ = ['checked', 'play', 'run']

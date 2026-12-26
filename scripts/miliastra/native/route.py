"""Run a path through a mounted level without calling a trigger by name or injecting its result."""
from copy import deepcopy

from miliastra.native.actions import Actions
from miliastra.native.mounted import MountedLevel, CoverageGap, only
from miliastra.native.scene import vector
from miliastra.native.screens import Screens


class Trial:
    def __init__(self, raw, players=1, faults=()):
        self.level = level = MountedLevel(raw, players)
        self.actions = Actions(level)
        self.server = level.server
        self.positions = {p: list(level.spawn) for p in level.players}
        self.inside = {p: set() for p in level.players}
        self.screens = Screens(raw, self.actions, faults)
        self.walker = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.screens.close()

    def seat(self, number):
        if type(number) is not int or not 1 <= number <= len(self.level.players):
            raise ValueError('无效的本局参与者')
        return self.level.players[number - 1]

    def start(self):
        # Stable offline order. Host creation order is not established by this test.
        owners = dict.fromkeys([self.level.level, *self.level.players, *(o for _, o in self.server.instances)])
        for owner in owners:
            self.screens.receive(self.actions.dispatch(owner, 71, {'lifecycle': 'entity_created'}))
        self.flush_moves()
        for owner in self.level.players:
            self.place(owner, self.positions[owner])
            self.flush_moves()

    def place(self, player, target):
        """An arrival or teleport only touches boxes at the destination, never the intervening segment."""
        self.positions[player] = list(target)
        for entering in (False, True):
            for owner, box in self.level.boxes.items():
                if box.inside(target) == entering and (owner in self.inside[player]) != entering:
                    self.touch(player, box, 'enter' if entering else 'exit')
                    if self.actions.finished or self.actions.pending_moves:
                        return

    def touch(self, player, box, action):
        inside = self.inside[player]
        if (box.owner in inside) == (action == 'enter'):
            raise CoverageGap('触发区内外状态与路径不一致')
        (inside.add if action == 'enter' else inside.remove)(box.owner)
        character = -(self.level.players.index(player) + 1)
        self.actions.log(action, player=player, box=box.name, entity=box.owner, character=character,
                         position_m=self.positions[player].copy())
        packets = self.actions.dispatch(box.owner, 92 if action == 'enter' else 91,
                                        {'collision_enter': (character, box.number)})
        self.screens.receive(packets)

    def flush_moves(self):
        for _ in range(64):
            if not self.actions.pending_moves or self.actions.finished:
                return
            player, point = self.actions.pending_moves.pop(0)
            self.place(player, point)
        raise CoverageGap('传送反复触发，无法到达稳定的落点')

    def move(self, player, target):
        if self.actions.finished:
            raise ValueError('关卡已结算，请用新的一局测试后续路径')
        intended = None
        if isinstance(target, str):
            if target == '@spawn':
                target = self.level.spawn
            else:
                intended = only((b for b in self.level.boxes.values() if b.name == target), '触发区 ' + target)
                target = intended.center
                if intended.owner in self.inside[player]:
                    intended = None
                target = list(target)
        end = vector(target, '路径位置')
        start = self.positions[player]
        events = sorted((t, action == 'enter', box.owner, action)
                        for box in self.level.boxes.values() for t, action in box.intervals(start, end))
        for t, _, owner, action in events:
            self.positions[player] = [a + (b - a) * t for a, b in zip(start, end)]
            self.touch(player, self.level.boxes[owner], action)
            if intended and owner == intended.owner and action == 'enter':
                intended = None
            if self.actions.finished or self.actions.pending_moves:
                self.flush_moves()
                if intended and intended.owner not in self.inside[player]:
                    raise ValueError('中途传送或结算，没有到达指定触发区 ' + intended.name)
                return 'settled' if self.actions.finished else 'teleported'
        self.positions[player] = end
        if intended:
            raise CoverageGap('未能验证指定触发区 ' + intended.name)

    def walk(self, player, target, *, advance=True):
        if self.walker is None:
            from miliastra.native.footing import Walker
            self.walker = Walker(self)
        return self.walker.walk(player, target, advance=advance)

    def wait(self, seconds):
        if type(seconds) not in (float, int) or not 0 <= seconds <= 3600:
            raise ValueError('等待时间应在 0 到 3600 秒之间')
        end = self.actions.space.end_time(self.actions.time + seconds)
        for _ in range(10000):
            if self.actions.finished:
                return
            deadlines = [end, *self.actions.deadlines()]
            if self.screens.queue:
                deadlines.append(self.screens.queue[0][0])
            dt = max(0, min(deadlines) - self.actions.time)
            if dt:
                self.screens.tick(dt)
            self.screens.receive(self.server.tick(dt))
            self.screens.receive(self.actions.fire())
            self.flush_moves()
            if self.actions.time >= end:
                return
        raise CoverageGap('单次等待中的事件过多')

    def state(self, player, objects=None):
        return {
            **({'objects': self.actions.space.observe(objects)} if objects is not None else {}),
            'variables': deepcopy(self.server.db.get(str(player), {})),
            'level': deepcopy(self.server.db.get(str(self.level.level), {})),
            'text': self.screens.text(player),
            'position_m': list(self.positions[player]),
            'inside': sorted(self.level.boxes[o].name for o in self.inside[player]),
            'result': self.actions.results.get(player, 'unspecified') if self.actions.finished else 'playing',
        }

    def summary(self):
        return {
            'time': self.actions.time,
            'players': [{'slot': i, 'entity': player, 'character_handle': -i}
                        for i, player in enumerate(self.level.players, 1)],
            'mounts': self.server.mount_origins, 'character_prototype': self.level.prototype,
            'client_mounts': self.screens.mounts, 'mapping': self.screens.mapping,
            'boxes': [vars(box) for box in self.level.boxes.values()],
            'events': self.actions.events, 'faults': self.screens.faults,
            'nodes': [{'graph': g, 'owner': o, 'node': n, 'operation': op, 'visits': hits}
                      for (g, o, n, op), hits in sorted(self.actions.visits.items())],
        }

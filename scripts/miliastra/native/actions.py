"""Execute only calibrated actions of the selected GIL, retaining exact graph provenance."""
from collections import Counter
import math

from level_inventory import fields, vals
from miliastra.native.core import definition_id, slot
from miliastra.native.mounted import CoverageGap
from miliastra.native.ports import server_builtin


class Actions:
    """Adapter for state that belongs to the level, outside an individual graph call."""

    def __init__(self, mounted):
        self.mounted = mounted
        self.server = mounted.server
        self.server.level_run = self
        self.players = mounted.players
        self.visits = Counter()
        self.last = None
        self.events = []
        self.pending_moves = []
        self.results = {}
        self.finished = False
        self.countdowns = {}
        self.collision = {}
        from miliastra.native.space import Space
        self.space = Space(self)

    @property
    def time(self):
        return self.server.timers.time

    def log(self, kind, **detail):
        if len(self.events) >= 10000:
            raise CoverageGap('本局事件过多')
        self.events.append({'at': self.time, 'kind': kind, **detail})

    def visit(self, graph, owner, node, raw):
        code = definition_id(raw, self.server.model['definitions'])
        self.last = {'graph': graph, 'owner': owner, 'node': node, 'operation': code}
        self.visits[graph, owner, node, code] += 1
        if self.server.work > 100000:
            raise CoverageGap('本局计算超出预算')
        if code not in self.server.roles and (code in self.server.model['definitions'] or not server_builtin(raw, code)):
            raise CoverageGap(f'未校准的原生节点 {code}，图 {graph}，节点 {node}')

    def participant(self, value):
        if type(value) is not int or value not in self.players:
            raise CoverageGap(f'目标 {value} 不是本局参赛玩家')
        return value

    def entity(self, value):
        if (type(value) is not int or value not in self.server.entities or value in self.server.removed_entities
                or value == self.mounted.prototype):
            raise CoverageGap(f'无法定位本局中的实际实体 {value}')
        return value

    def writing(self, entity, key, value):
        before = self.server.variable(self.entity(entity), key)
        if type(before) != type(value):
            raise CoverageGap(f'变量 {key} 的读写类型不一致')
        self.log('write', entity=entity, variable=key, before=before, after=value)

    def query(self, node, index, arg):
        code = definition_id(node, self.server.model['definitions'])
        if code not in (75, 248, 259):
            return NotImplemented
        if index != 0:
            raise CoverageGap(f'未知的查询输出 {code}/{index}')
        if code == 75:
            return self.entity(arg(0))
        if code == 248:
            return self.players.copy()
        character = arg(0)
        if type(character) is not int or character not in self.mounted.characters:
            raise CoverageGap('归属查询没有拿到本局角色')
        return self.mounted.characters[character]

    def action(self, node, arg):
        code = definition_id(node, self.server.model['definitions'])
        if code == 311:
            owner, name = self.entity(arg(0)), arg(1)
            duration = self.mounted.clocks.get((owner, name))
            if duration is None or not 0 < duration <= 86400:
                raise CoverageGap(f'未从成品确认该实体上的倒计时 {name}')
            self.countdowns[owner, name] = self.time + duration
            self.log('clock_start', entity=owner, name=name, seconds=duration)
        elif code == 652:
            target, mark = self.participant(arg(0)), arg(1)
            if mark not in (4101, 4102):
                raise CoverageGap(f'未知的结算标记 {mark}')
            self.results[target] = 'win' if mark == 4101 else 'lose'
            self.log('mark', player=target, result=self.results[target])
        elif code == 77:
            if not self.results or any(slot(p) == (3, 0) for p in vals(fields(node), 4)):
                raise CoverageGap('当前只校准了先设置玩家成功状态、再触发关卡结算的路径')
            if self.finished:
                raise ValueError('同一局触发了两次结算')
            self.finished = True
            self.log('settle', results=dict(self.results))
        elif code == 288:
            player, location, rotation = self.participant(arg(0)), arg(1), arg(2)
            if any(not isinstance(v, dict) or set(v) != {'x', 'y', 'z'}
                   or not all(math.isfinite(a) for a in v.values()) for v in (location, rotation)):
                raise CoverageGap('传送缺少正确的位置或旋转向量')
            point = [location[k] for k in 'xyz']
            self.pending_moves.append((player, point))
            self.log('teleport', player=player, position_m=point, rotation_deg=[rotation[k] for k in 'xyz'])
        elif code == 267:
            self.space.start(self.entity(arg(0)), arg(1))
        elif code == 240:
            target, enabled = self.entity(arg(0)), arg(1)
            if type(enabled) is not bool:
                raise CoverageGap('碰撞开关不是布尔值')
            self.collision[target] = enabled
            self.log('collision', entity=target, enabled=enabled)
        else:
            return False
        return True

    def dispatch(self, owner, code, change):
        pending = [(graph, entity, ident, None, [], change)
                   for graph, entity in self.server.instances if entity == owner
                   for ident, node in graph['nodes'].items() if self.server.builtin_event(node, code)]
        if not pending:
            return []
        self.log('event', entity=owner, event=code, graphs=[g['id'] for g, *_ in pending])
        return self.server._dispatch(pending)

    def deadlines(self):
        yield from self.countdowns.values()
        for owner in self.space.active:
            yield self.space.paths[owner]['due']
        timer = self.server.timers.deadline()
        if timer is not None:
            yield timer

    def fire(self):
        yield from self.space.fire()
        for (owner, name), due in list(self.countdowns.items()):
            if not self.finished and due <= self.time and self.countdowns.get((owner, name)) == due:
                del self.countdowns[owner, name]
                self.log('clock_end', entity=owner, name=name)
                yield from self.dispatch(owner, 315, {'name': name})

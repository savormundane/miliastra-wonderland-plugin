"""Local text observations and controlled delivery of actual server packets to one Lua VM per seat."""
from collections import Counter
import heapq

from authoring_io import require_fields
from joint_simulator import Client, script_from_gil
from level_authoring import inspect_bindings
from miliastra.native.mounted import CoverageGap, only


class Screens:
    def __init__(self, raw, actions, faults=()):
        self.actions = actions
        self.queue, self.serial, self.seen = [], 0, Counter()
        self.clients = {}
        self.faults = []
        for fault in faults:
            require_fields(fault, ('player', 'signal', 'occurrence', 'action', 'seconds'),
                           ('player', 'signal', 'occurrence', 'action'))
            n, which, delay = fault['player'], fault['occurrence'], fault.get('seconds', 0)
            if (type(n) is not int or not 1 <= n <= len(actions.players) or type(which) is not int or which < 1
                    or fault['action'] not in ('drop', 'duplicate', 'delay')
                    or type(delay) not in (int, float) or not 0 <= delay <= 120
                    or (fault['action'] == 'delay') != bool(delay) or not isinstance(fault['signal'], str)):
                raise ValueError('无效的消息故障条件')
            self.faults.append({'rule': fault, 'hits': 0, 'delivered': 0})

        bindings = inspect_bindings(raw)
        self.mounts = []
        self.mapping = None
        if not bindings['scripts'] and not bindings['script_bindings']:
            return
        script = only(bindings['scripts'], '本关的客户端脚本')
        for row in bindings['script_bindings']:
            if not row['mapping_found'] or row['script_guid'] != script['id']:
                raise CoverageGap('成品界面挂载指向其他脚本')
            only((c for c in bindings['controls'] if c['guid'] == row['control_guid']), '已挂载控件')
            self.mounts.append(row['control_guid'])
        if not self.mounts or len(set(self.mounts)) != len(self.mounts):
            raise CoverageGap('成品界面脚本没有可确认的控件挂载')
        self.mapping = script['name']
        self.source, self.bindings = script_from_gil(raw, self.mapping, bindings=bindings)
        try:
            for player in actions.players:
                self.create(player)
        except BaseException:
            self.close()
            raise

    def close(self):
        for client in self.clients.values():
            client.close()
        self.clients.clear()

    def create(self, target):
        if target in self.clients:
            self.clients.pop(target).close()
        if self.mapping is None:
            raise CoverageGap('本关没有已挂载的客户端脚本')
        self.clients[target] = Client(self.source, self.bindings, self.mapping, timeout=10)
        self.actions.log('client_start', player=target, script=self.mapping)
        self.check_requests()

    def check_requests(self):
        for client in self.clients.values():
            if client.packets():
                raise CoverageGap('此关界面需要客户端主动发出请求，单向传送模型无法证明此路径')

    def text(self, player):
        if player not in self.clients:
            return {}
        result = {}
        for item in self.clients[player].host.labels():
            if item['name'] in result:
                raise CoverageGap('同名界面文字不能唯一核对 ' + item['name'])
            result[item['name']] = item['text']
        return result

    def receive(self, packets):
        for packet in packets:
            player, name = self.actions.participant(packet['target']), packet['name']
            if player not in self.clients:
                raise CoverageGap('没有可接收信号的挂载脚本')
            self.seen[player, name] += 1
            when, copies, applied = self.actions.time, 1, None
            for item in self.faults:
                rule = item['rule']
                if (self.actions.players[rule['player'] - 1] == player and rule['signal'] == name
                        and rule['occurrence'] == self.seen[player, name]):
                    if applied is not None:
                        raise ValueError('同一个包只能指定一种故障')
                    applied = item
                    item['hits'] += 1
                    copies = {'duplicate': 2, 'delay': 1, 'drop': 0}[rule['action']]
                    when += rule.get('seconds', 0)
            self.actions.log('send', player=player, name=name, params=packet['params'], copies=copies, due=when)
            for _ in range(copies):
                self.serial += 1
                heapq.heappush(self.queue, (when, self.serial, packet, applied))
        while self.queue and self.queue[0][0] <= self.actions.time + 1e-9:
            _, _, packet, item = heapq.heappop(self.queue)
            player = packet['target']
            self.clients[player].host.receive(packet['name'], packet['params'])
            self.actions.log('receive', player=player, name=packet['name'], params=packet['params'])
            if item:
                item['delivered'] += 1
        self.check_requests()

    def tick(self, dt):
        for client in self.clients.values():
            client.host.tick(dt)

    def verify(self):
        if self.queue:
            raise CoverageGap('还有未送达的测试消息')
        if any(not f['hits'] for f in self.faults):
            raise CoverageGap('没有实际触发预期的消息故障')

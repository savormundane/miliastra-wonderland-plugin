"""Synthetic sessions through the shipped adapter and the mounted save graph, on the level as it runs here."""
from contextlib import closing
from copy import deepcopy

from authoring_io import DiagnosticError, canonical, sha, write_json
from joint_simulator import Client, Server
from miliastra.assets.pipeline import lua
from miliastra.storage_history import Release, read_release, require_safe


def require(condition, message):
    if not condition:
        raise DiagnosticError('storage.rehearsal_failed', '本地存档演练未通过。' + message, phase='storage_rehearsal')


def examples(spec, seed):
    """Use distinct small values. Stay inside both the field and record limits."""
    free = spec['capacity_bytes'] - 40 - sum({'integer': 8, 'boolean': 1, 'integer_list': 0}[f['type']]
                                            for f in spec['fields'])
    values = []
    for i, field in enumerate(spec['fields']):
        value = seed + i
        if field['type'] == 'boolean':
            value = not field['default'] if seed % 2 else field['default']
        elif field['type'] == 'integer_list':
            size = min(free // 8, field.get('max_items', 2), 2)
            value = [seed + i + n for n in range(size)]
            free -= 8 * size
        values.append(value)
    return values


class Store:
    """The level with its save graph. A session ends with `settle`; `reenter` starts the next with what was saved."""

    def __init__(self, release):
        from miliastra.play.book import Book

        self.spec, self.book = release.spec, Book(release.data)
        self.variable = self.spec['name'] + '_slot_1'
        self.events = []
        self._open()
        mounted = [inst for unit in self.server.world.units.values() for inst in unit.graphs if inst.plan.id == self.spec['graph_id']]
        require(len(mounted) == 1 and self.players, '缺少唯一的存档挂载或玩家')

    def _open(self):
        self.server = Server(self.book, 2, 1, 0)
        self.players = [player.number for player in self.server.world.players]

    def values(self, seat=0):
        from miliastra.play.screen import plain

        return {name: plain(value) for name, value in self.server.player(self.players[seat]).vars.items()}

    def send(self, action, payload, seat=0, slot=1):
        player = self.players[seat]
        name = f"{self.spec['name']}_v3_{action}_{slot}"
        self.server.packets()
        self.server.request(player, name, payload)
        replies = self.server.packets()
        require(len(replies) == 1 and replies[0][0] == player and replies[0][1] == name + '_reply', '没有唯一回给本人的消息')
        p = replies[0][2]
        require(p[0] == payload[0] and type(p[1]) is bool, '回执与请求不对应')
        self.events.append({'seat': seat + 1, 'slot': slot, 'action': action, 'request': p[0],
                            'accepted': p[1], 'session': p[2], 'revision': p[3]})
        return {'target': player, 'name': replies[0][1], 'params': p}

    def record(self):
        rows = self.values().get(self.variable)
        require(isinstance(rows, list) and len(rows) == 1, '找不到唯一的测试记录')
        return deepcopy(rows[0])

    @property
    def saved(self):
        return self.server.saved

    def settle(self):
        self.server.settle()

    def reenter(self):
        saved = self.server.saved
        self._open()
        self.server.saved = saved
        self.server.reenter(0)

    def accept(self, client, kind, *, deliver=True):
        packets = client.packets()
        name = f"{self.spec['name']}_v3_{kind}_1"
        require(len(packets) == 1 and packets[0]['name'] == name, '客户端未发出预期的 ' + kind)
        response = self.send(kind, packets[0]['params'])
        if deliver:
            client.host.receive(response['name'], response['params'])
        return packets[0], response

    def open(self, client, expected):
        self.accept(client, 'read')
        self.accept(client, 'open')
        require(client.host.evaluate('return tx.ready and not tx.error') and canonical(cache(client, self.spec)) == canonical(expected),
                '重进后数据不一致')
        require(self.record()['qx_record_version'] == self.spec.get('record_version', 1), '升级后版本号不符')


def cache(client, spec):
    values = client.host.evaluate('return tx.cache')
    require(isinstance(values, list) and len(values) == len(spec['fields']), '读回字段数量不符')
    # Empty Lua tables have no list/dictionary tag across the host boundary.
    return [[] if value == {} and f['type'] == 'integer_list' else value
            for f, value in zip(spec['fields'], values)]


def upgrade(previous, store, values):
    """Let the actual former graph create the row. No script from the former directory runs."""
    old = Store(previous)
    for kind, params in [('read', [1]), ('open', [2, 1, 0]), ('write', [3, 1, 1, *values])]:
        require(old.send(kind, params)['params'][1], '旧版未能保存合成进度')
    old.settle()
    store.settle()
    store.saved[store.players[0]][store.variable] = deepcopy(old.saved[old.players[0]][old.variable])
    store.reenter()
    return old.events


def rehearse(release, code, previous=None):
    """Exercise the private transaction state in the generated adapter on fully synthetic data."""
    spec = release.spec
    store = Store(release)
    defaults = [f['default'] for f in spec['fields']]
    initial = examples(spec, 32) if previous else defaults
    changed = examples(spec, 131)
    prior = upgrade(previous, store, initial) if previous else []
    script = ("local make=(function()\n" + code + "\nend)()\n"
              "function OnStart() tx=make(game,script,1,.1,1) tx:read() end")

    def issue(client, data):
        client.host.evaluate('return tx:write(' + lua(data) + ',true)')

    checks = []
    with closing(Client(script)) as first:
        store.open(first, initial)
        checks.append('previous_progress' if previous else 'initial_values')
        issue(first, changed)
        # Commit the first message, lose the acknowledgement, then retry.
        packet, response = store.accept(first, 'write', deliver=False)
        saved = store.record()
        first.host.evaluate('return tx:tick(.2)')
        repeat, reply = store.accept(first, 'write')
        require(packet == repeat and response == reply and reply['params'][1] and store.record() == saved,
                '丢失回执后重试改变了已确认的进度')
        require(canonical(cache(first, spec)) == canonical(changed)
                and first.host.evaluate('return tx.ready and not tx.pending'),
                '客户端没有确认写回结果')
        checks.append('lost_ack_single_write')
        if len(store.players) > 1:
            require(store.send('read', [1], seat=1)['params'][4:] == defaults, '进度影响了其他玩家')
            checks.append('player_isolation')
        if spec['slots'] > 1:
            require(store.send('read', [1], slot=spec['slots'])['params'][4:] == defaults, '进度影响了其他槽位')
            checks.append('last_slot_isolation')
        store.settle()
        store.reenter()
        with closing(Client(script)) as second:
            store.open(second, changed)
            checks.append('new_session_readback')
            baseline = store.record()
            issue(first, defaults)
            _, late = store.accept(first, 'write')
            require(not late['params'][1] and store.record() == baseline and first.host.evaluate('return not tx.ready'),
                    '旧会话可以覆盖新进度')
            checks.append('stale_session_rejected')
            # Lose all outbound writes before they reach the graph. No success,
            # then read/open again and verify the previously saved row.
            issue(second, defaults)
            pending = second.packets()
            second.host.evaluate('return tx:tick(.2)')
            require(pending and pending == second.packets(), '超时重试使用了新请求')
            second.host.evaluate('return tx:tick(.2)')
            require(second.host.evaluate("return tx.error=='timeout' and not tx.ready and not tx.pending and not tx.exit")
                    and canonical(cache(second, spec)) == canonical(changed),
                    '没有回执却向玩家确认了保存')
            second.host.evaluate('return tx:read()')
            store.open(second, changed)
            checks.append('timeout_recovery')
    # Inaccessible progress must never be interpreted as a brand-new account.
    # Mutate only the synthetic checkpoint, never the old release or live data.
    last = store.record()
    store.settle()
    for bad in ([dict(last, qx_protocol=2)], [last, last], [dict(last, qx_record_version=65536)]):
        store.saved[store.players[0]][store.variable] = deepcopy(bad)
        store.reenter()
        for kind, params in [('read', [1]), ('open', [2, last['qx_session'] + 1, last['qx_revision']])]:
            require(not store.send(kind, params)['params'][1]
                    and store.values()[store.variable] == bad, '无法识别的进度被当作新玩家或被覆盖')
    checks.append('invalid_progress_preserved')
    return {'checks': checks, 'previous_events': prior, 'events': store.events,
            'graph': spec['graph_id'], 'slot': 1, 'synthetic': True}


def finalize(ctx):
    """Run only on final bytes and the just-generated local adapter."""
    path = ctx.stage / 'level.gil'
    if not path.is_file():
        ctx.evidence['storage_layout'] = {'status': 'not_checked', 'scope': 'no_level'}
        return
    prev = ctx.previous_storage
    prior = read_release(prev) if prev else None
    raw = path.read_bytes()
    current = Release(raw, ctx.storage_spec, 'server' if ctx.storage_server else 'client')
    current.check()
    if ctx.job['storage'].get('client_as'):
        from level_authoring import inspect_bindings
        binding = inspect_bindings(raw)
        screen = ctx.storage_screen
        if (screen not in binding['scripts'] or not any(row['script_guid'] == screen['id'] and row['mapping_found']
                                                        for row in binding['script_bindings'])):
            raise DiagnosticError('storage.client_changed', '接入存档后的界面脚本已被换掉或未挂载')
        ctx.evidence['storage_client'] = {'status': 'passed', 'scope': 'bound_script',
                                          'mapping': screen['name'], 'sha256': screen['sha256'],
                                          'adapter_sha256': ctx.storage_report['files']['client_adapter.lua']}
    comparison = require_safe(prior, current)
    if comparison:
        write_json(ctx.stage / 'storage-comparison.json', comparison)
        ctx.evidence['storage_comparison'] = {'status': comparison['status'], 'scope': 'storage_layout',
                                              'report': 'storage-comparison.json'}
    ctx.evidence['storage_layout'] = {'status': 'passed', 'scope': 'current_level'}
    if ctx.storage_server or current.spec['schema'] != 3 or not ctx.environment['lua_runtime']:
        ctx.evidence['storage_rehearsal'] = {'status': 'not_checked', 'scope': 'requires_v3_client_runtime'}
        return
    code = (ctx.stage / 'storage/client_adapter.lua').read_bytes()
    require(ctx.storage_report['files']['client_adapter.lua'] == sha(code), '刚制作的存档客户端发生变化')
    proof = rehearse(current, code.decode('utf-8'), prior)
    write_json(ctx.stage / 'storage-rehearsal.json', {
        'schema': 'miliastra-storage-trial/v1', 'status': 'passed', 'scope': 'generated_adapter_and_mounted_graph',
        'previous_sha256': prior.fingerprint() if prior else None, 'level_sha256': sha(raw), 'adapter_sha256': sha(code),
        'real_storage_reentry': 'not_checked', 'editor_tested': False, 'host_tested': False, **proof})
    ctx.evidence['storage_rehearsal'] = {
        'status': 'passed', 'scope': 'synthetic_sessions', 'cases': proof['checks'], 'report': 'storage-rehearsal.json'}

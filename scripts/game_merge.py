"""Protect independent edits between the last finished level, a newer export and the requested revision."""
from collections import Counter
import struct

from authoring_io import canonical, read_json, sha
from level_authoring import script_records
from level_inventory import container, fields, unique, vals
from miliastra.native.core import get, model
from miliastra.native.scene import spatial_objects
from miliastra.native.scene_edits import read_object_look
from miliastra.native.variables import scalar_default, scalar_payload


class UpdateRefused(ValueError):
    pass


class Conflict(UpdateRefused):
    def __init__(self, base, rows):
        text = []
        for row in rows:
            def show(value):
                return str(value) if len(str(value)) < 48 else str(value)[:12] + '…'
            text.append(f"{row['label']}（原来 {show(row['before'])}，现在 {show(row['current'])}，本次 {show(row['requested'])}）")
        super().__init__('发现同时修改，未写入。' + '、'.join(text) + '。可保留当前效果，或只对明确要求的改动重新比对。')
        self.diagnostics = [{'code': 'game.concurrent_edit', 'message': str(self), 'base_sha256': base,
                             'conflicts': rows}]


def unique_rows(rows, key):
    counts = Counter(key(row) for row in rows)
    return {key(row): row for row in rows if counts[key(row)] == 1}


def _values(data, player):
    header, root = container(data)
    full = model(data)
    variables = {}
    for name, row in unique_rows([x for x in full['custom_variables']['records']
                                  if x['section'] == 4 and x['entity_id'] == player], lambda x: x['name']).items():
        try:
            variables[name] = (row['type_id'], scalar_default(scalar_payload(row), row['type_id']))
        except ValueError:
            continue
    scripts = unique_rows(script_records(data), lambda x: x['name'])
    graphs = unique_rows(full['graphs'], lambda g: g['name'])
    objects = spatial_objects(header, root)
    placed = unique_rows(vals(fields(unique(root, 5, default=b'')), 1), lambda r: get(r, 1, 0))
    group = get(unique(root, 11, default=b''), 6, default=b'')
    return variables, scripts, graphs, objects, placed, group


def _same(one, other):
    if type(one) in (float, int) and type(other) in (float, int) and float in (type(one), type(other)):
        return struct.pack('<f', one) == struct.pack('<f', other)
    return type(one) is type(other) and one == other


def _axes(folder):
    game = read_json(folder / 'game.json')
    scene = read_json(folder / 'scene.json')
    offset = scene.get('offset_m', [0, 0, 0])
    result = {}
    for group, delta in ((scene, offset), (game.get('existing', {}), [0, 0, 0])):
        for obj in group.get('objects', []):
            result[obj['key']] = {**obj, 'position_m': [p + d for p, d in zip(obj['position_m'], delta)],
                                  'rotation_deg': obj.get('rotation_deg', [0, 0, 0]), 'scale': obj.get('scale', [1, 1, 1])}
    return result


def only_instance(data, ident, element, key):
    """Do not extend a single-device request to other placements of its template."""
    template = ident('template:' + element)
    placed = ident('entity:' + key)
    shared = []
    for obj in vals(fields(unique(container(data)[1], 5)), 1):
        loc = get(obj, 2, default=b'')
        if get(loc, 1, 0) == template and not get(loc, 2, 0, 0):
            shared.append(get(obj, 1, 0))
    if shared != [placed]:
        raise UpdateRefused(f'「{key}」还关联其他物件或已被替换，需要先确认改动范围')
    return template, placed


def retime_operation(change, data, ident):
    from miliastra.native.scene import vector
    from miliastra.native.scene_edits import read_path_movers

    template, placed = only_instance(data, ident, change['model'], change['key'])
    expected = change['before']
    for section, owner in ((4, template), (5, placed)):
        movers = read_path_movers(data, owner, section)
        paths = [p for p in movers if p['name'] == expected['name']]
        if len(paths) == 1:
            path, = paths
            if (all(path[k] == expected[k] for k in ('active', 'loop'))
                    and len(path['waypoints']) == len(expected['waypoints'])
                    and all(_same(step['seconds'], prior['seconds'])
                            and all(step[k] == vector(prior[k], k) for k in ('position_m', 'rotation_deg'))
                            for step, prior in zip(path['waypoints'], expected['waypoints']))):
                continue
        raise UpdateRefused(f"{change['key']} 的动作已经单独改变，请保留实际路径再改时长")
    return {'op': 'retime_path_mover', 'section': 4, 'entity_id': template,
            'name': expected['name'], 'seconds': change['seconds']}


def verify_retiming(data, changes, ident):
    from miliastra.native.scene_edits import read_path_movers

    for change in changes:
        current = read_path_movers(data, ident('entity:' + change['key']))
        matches = [p for p in current if p['name'] == change['before']['name']]
        if (len(matches) != 1 or len(matches[0]['waypoints']) != len(change['seconds'])
                or not all(_same(w['seconds'], seconds)
                           for w, seconds in zip(matches[0]['waypoints'], change['seconds']))):
            raise UpdateRefused('摆放物件的运动时长没有同步，未保存')


class Merge:
    """A resolved choice is valid only for these exact inputs, target field and requested value."""
    def __init__(self, previous, live, version, decisions, ids):
        self.base = sha(live)
        self.preserved = dict(version.get('preserved', {}))
        self.conflicts, self.applied = [], []
        if decisions is None:
            decisions = []
        if not isinstance(decisions, list) or any(not isinstance(d, str) for d in decisions):
            raise ValueError('decisions 需要逐项指明当前比对结果')
        self.decisions = set(decisions)
        self.ids = ids
        self.left = self.right = None
        if previous != live or self.preserved:
            self.left = _values(previous, ids.get('template:player'))
            self.right = self.left if previous == live else _values(live, ids.get('template:player'))

    def field(self, key, label, before, now, wanted=None, *, changed=False):
        """Preserve editor-only differences across intermediate updates, even with stale source text."""
        anchor = self.preserved.get(key, {}).get('before', before)
        if _same(anchor, now) or changed and _same(now, wanted):
            self.preserved.pop(key, None)
        elif changed:
            row = {'field': key, 'label': label, 'before': anchor, 'current': now, 'requested': wanted}
            token = sha(canonical([self.base, row]).encode())
            if token not in self.decisions:
                self.conflicts.append({**row, 'decision': token})
                return now
            self.applied.append({**row, 'decision': token})
            self.preserved.pop(key, None)
        else:
            self.preserved[key] = {'label': label, 'before': anchor, 'current': now}
        return wanted if changed else now

    def reconcile(self, baseline, source, operations, screen, graph_files):
        if self.left is not None:
            self._players(operations)
            self._variables(operations)
            self._screens(screen)
            self._objects(baseline, source, operations)
            self._graphs(graph_files)
        if self.conflicts:
            raise Conflict(self.base, self.conflicts)
        if self.decisions != {row['decision'] for row in self.applied}:
            raise UpdateRefused('冲突选择已过期，当前版本或目标值发生变化，请重新比对')

    def _players(self, operations):
        from miliastra.native.gameplay import stream

        def group(data):
            rows = vals(fields(data), 1)
            if len(rows) != 1:
                return None
            slots = list(stream(get(rows[0], 4, default=b'')))
            return {'min': get(rows[0], 3, 0, 1), 'max': get(rows[0], 502, 0, len(slots)),
                    'slots': slots}

        op = next((o for o in operations if o['op'] == 'set_native_player_group'), None)
        old, live = self.left[5], self.right[5]
        if not op and old == live:
            return
        before, now = group(old), group(live)
        if not before or not now:
            if op:
                raise UpdateRefused('无法唯一核对原来的参赛人数，请重新读回关卡')
            return
        target = ({'min': op['min_players'], 'max': op['max_players'],
                   'slots': list(range(1, op['max_players'] + 1))} if op else None)
        self.field('players/count', '可参加的人数与席位', before, now, target, changed=bool(op))

    def _variables(self, operations):
        old, live = self.left[0], self.right[0]
        writes = {op['name']: op['value'] for op in operations if op['op'] == 'set_custom_variable_default'
                  and op['section'] == 4 and op['entity_id'] == self.ids.get('template:player')}
        for name in sorted(old.keys() | writes.keys()):
            if name not in old or name not in live or old[name][0] != live[name][0]:
                if name in writes:
                    raise UpdateRefused(f'无法唯一确认玩家数值 {name} 的类型和归属')
                continue
            self.field('player/' + name, name, old[name][1], live[name][1], writes.get(name), changed=name in writes)

    def _screens(self, screen):
        old, live = self.left[1], self.right[1]
        for name in sorted(old.keys() | screen.keys()):
            if name not in old or name not in live or old[name]['id'] != live[name]['id']:
                if name in screen:
                    raise UpdateRefused(f'无法唯一确认原来使用的界面 {name}')
                continue
            self.field('screen/' + name, '界面 ' + name, old[name]['sha256'], live[name]['sha256'],
                       screen.get(name), changed=name in screen)

    def _graphs(self, names):
        old, live = self.left[2], self.right[2]
        for name in sorted(old.keys() | names):
            if name not in old or name not in live or old[name]['id'] != live[name]['id']:
                if name in names:
                    raise UpdateRefused(f'不能确认 {name} 还是原来的逻辑，请重新读回')
                continue
            key = 'graph/' + name
            self.field(key, '玩法 ' + name, sha(old[name]['raw']), sha(live[name]['raw']))
            if name in names and key in self.preserved:
                raise UpdateRefused(f'{name} 已在当前关卡里另行改动，请重新读回并合并逻辑')

    def _objects(self, baseline, source, operations):
        old, live = self.left[3], self.right[3]
        prior, new = _axes(baseline), _axes(source)
        moves = {o['entity_id']: o for o in operations if o['op'] in ('set_entity_transform', 'set_object_transform')}
        paints = {o['entity_id']: o for o in operations if o['op'] == 'set_object_look' and o['section'] == 5}
        for key, obj in prior.items():
            ident = self.ids.get('entity:' + key)
            loc = ('entity', ident)
            if (loc not in old or loc not in live or
                    any(old[loc][k] != live[loc][k] for k in ('name', 'template', 'model'))):
                if ident in moves or ident in paints:
                    raise UpdateRefused(f'无法确认「{key}」仍是同一个物件，请重新读回后按行为与位置定位')
                continue
            label = old[loc]['name'] or key
            target = new.get(key, {})
            move = moves.get(ident, {})
            for name in ('position_m', 'rotation_deg', 'scale'):
                a, b = (row[loc]['transform'][name] for row in (old, live))
                for i, axis in enumerate('XYZ'):
                    changed = name in move and obj[name][i] != target[name][i]
                    value = self.field(f'entity/{ident}/{name}/{axis}', f'{label} {name} {axis}', a[i], b[i],
                                       move[name][i] if changed else None, changed=changed)
                    if name in move:
                        move[name][i] = value
                if name in move and all(_same(x, y) for x, y in zip(move[name], b)):
                    del move[name]
            if move and not set(move).intersection(('position_m', 'rotation_deg', 'scale')):
                operations.remove(move)
            paint = paints.get(ident)
            a, b = (read_object_look(rows[4][ident], 6) for rows in (self.left, self.right))
            for name in ('color', 'opacity', 'blend', 'material'):
                changed = paint is not None and obj.get(name) != target.get(name)
                value = self.field(f'entity/{ident}/{name}', f'{label} {name}', a.get(name), b.get(name),
                                   paint.get(name) if changed else None, changed=changed)
                if paint is not None and value is not None:
                    paint[name] = value

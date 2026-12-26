"""Package the supported subset of one mounted final GIL for a local browser.

The browser has no file or network access. Never serialize source paths, scripts
from the authoring workspace, supplied owner overrides or expected game logic.
"""
from authoring_io import sha
from joint_simulator import script_from_gil
from level_authoring import inspect_bindings
from level_inventory import container, fields, vals
from miliastra.native.actions import Actions
from miliastra.native.core import definition_id, get, port_type, slot
from miliastra.native.footing import check_world, HEIGHT, RADIUS, SOLE, STEP, SPEED, STRIDE
from miliastra.native.model import constant, default_value
from miliastra.native.model_gia import apply_host_scale
from miliastra.native.mounted import CoverageGap, MountedLevel, only
from miliastra.native.ports import server_builtin
from miliastra.native.scene_edits import read_path_movers
from miliastra.native.scene_settings import inspect_settings
from miliastra.native.space import decimal_duration

# Intentionally small. Unknown nodes anywhere on an attached graph prevent an
# interactive offer, even if a particular walk-through did not exercise them.
BUILTINS = {2, 14, 18, 19, 22, 36, 50, 71, 73, 75, 77, 79, 83, 89, 91, 92, 169,
            200, 232, 240, 248, 259, 267, 288, 308, 311, 315, 509, 652}


# Clickable UIs have no 3-D world. They accept request listeners and value records.
PANEL_OPS = {2, 14, 18, 19, 22, 36, 50, 71, 73, 79, 83, 128, 142, 169,
             200, 226, 229, 230, 231, 232, 233, 248, 509}


def record_ports(node, direction):
    fields_by_pin = {}
    for field in vals(fields(node), direction):
        index = get(get(field, 3, default=b''), 2, 0, 0)
        name = get(field, 1, default=b'').decode('utf8')
        if not name or name in fields_by_pin.values() or index in fields_by_pin:
            raise CoverageGap('无法唯一对应结构体字段')
        fields_by_pin[index] = name
    if not fields_by_pin:
        raise CoverageGap('找不到结构体字段')
    return fields_by_pin


def graph_program(server, graph, *, panel=False):
    """Take flow edges, data providers and literal pins from the checked graph."""
    definitions = server.model['definitions']
    inputs = server.data_edges[graph['id']]
    result = {}
    for ident, raw in graph['nodes'].items():
        code = definition_id(raw, definitions)
        row = {'op': code, 'next': {}, 'pins': {}, 'links': {}}
        if code in server.roles:
            name, role, params = server.roles[code]
            if role == 3:
                row.update(op='send', signal=name, size=len(params))
            elif panel and role == 1:
                row.update(op='request:' + name, signal=name, size=len(params))
            else:
                raise CoverageGap('浏览器未覆盖该方向的消息')
        elif panel and code in definitions and server.title(raw) in ('拼装结构体', 'Assembly_Structure'):
            row.update(op='pack', ports=record_ports(definitions[code], 102))
        elif panel and code in definitions and server.title(raw) in ('拆分结构体', 'Split_Structure'):
            row.update(op='unpack', ports=record_ports(definitions[code], 103))
        elif code not in (PANEL_OPS if panel else BUILTINS) or code in definitions or not server_builtin(raw, code):
            raise CoverageGap(f'浏览器暂不执行节点 {code}')
        if panel and code == 50:
            try:
                row['default'] = default_value(port_type(raw, 4, 0, definitions))
            except ValueError as exc:
                raise CoverageGap('无法确认该变量的默认值') from exc
        if code in (22, 36):
            row['type'] = port_type(raw, 3, 2, definitions) if code == 22 else port_type(raw, 4, 3, definitions)
        for pin in vals(fields(raw), 4):
            kind, index = slot(pin)
            if kind == 2:
                row['next'][index] = [get(edge, 1, 0) for edge in vals(fields(pin), 5)]
            elif kind == 3 and (ident, index) not in inputs:
                value = constant(get(pin, 3, default=b''))
                row['pins'][index] = bool(value) if get(pin, 4, 0) == 4 else value
        result[ident] = row
    for (ident, index), edge in inputs.items():
        if panel and edge[1] == 1:
            op = result[edge[0]]['op']
            if op in (36, 71, 83) or str(op).startswith('request:'):
                raise CoverageGap('事件依赖未校准的实例 GUID')
        result[ident]['links'][index] = list(edge)
    return result


def _world(space):
    check_world(space)
    owners, paths = {}, {}
    for ident, obj in space.world.items():
        base, look = obj['transform'], obj['look']
        if ident in space.actions.mounted.motion_targets[0]:
            path = only(read_path_movers(space.server.scene_data, ident), '运动器')
            if path['loop'] != 'once' or path['active'] or any(base['rotation_deg']):
                raise CoverageGap('该运动器需要在编辑器里试玩')
            paths[ident] = dict(path, boundary=decimal_duration(path['waypoints']))
        if look.get('solid') is None:
            raise CoverageGap('无法核对物件碰撞')
        parts = []
        for part in apply_host_scale(obj['parts'], base['scale']):
            shape = part['template_id']
            if shape not in (10009001, 10009008):
                raise CoverageGap(f'尚未校准形状 {shape} 的交互显示')
            tint = look if 'color' in look else part
            if tint.get('opacity', 100) != 100 or 'material' in tint:
                raise CoverageGap('当前交互显示不支持带透明度或特殊材质的物件')
            parts.append({**{k: part[k] for k in ('position_m', 'rotation_deg', 'scale')},
                          'shape': 'box' if shape == 10009001 else 'cylinder',
                          'color': tint.get('color', '#DADFD8'), 'solid': part.get('solid', True),
                          'decoration': part['id'] is not None, 'id': part['id'], 'name': part['name']})
        owners[ident] = {'name': obj['name'], 'parts': parts, 'solid': look['solid'],
                         'position_m': base['position_m'], 'rotation_deg': base['rotation_deg']}
    return owners, paths


def client(raw):
    bindings = inspect_bindings(raw)
    if not bindings['scripts'] and not bindings['script_bindings']:
        return None
    row = only(bindings['scripts'], '界面脚本')
    if not bindings['script_bindings'] or any(
            not b['mapping_found'] or b['script_guid'] != row['id'] for b in bindings['script_bindings']):
        raise CoverageGap('找不到成品脚本的实际挂载')
    code, _ = script_from_gil(raw, row['name'], bindings=bindings)
    templates = [{'id': t['template_guid'], 'name': t['name'], 'kind': t.get('kind', 'container')}
                 for t in bindings.get('templates', [])]
    return {'name': row['name'], 'source': code, 'templates': templates}


def events(case):
    selected = {'enter': ('player', 'box'), 'exit': ('player', 'box'),
                'send': ('player', 'name', 'params'), 'receive': ('player', 'name', 'params'),
                'write': ('entity', 'variable', 'before', 'after')}
    return [[e['kind'], e['at'], *(e[key] for key in selected[e['kind']])]
            for e in case['events'] if e['kind'] in selected]


def package(raw, report, title, version):
    if report.get('status') != 'passed' or report['level_sha256'] != sha(raw) or version['level_sha256'] != sha(raw):
        raise ValueError('试玩记录与本版成品不一致')
    seats = sorted({len(c['players']) for c in report['cases']})
    if not seats or max(seats) > 2:
        raise CoverageGap('离线试玩仅提供实际验过的单人或双人局')
    scene = {'schema': 1, 'name': title, 'id': {k: version[k] for k in ('work_id', 'revision', 'level_sha256')},
             'seats': seats, 'client': client(raw), 'groups': {}, 'programs': {},
             'walk': dict(height=HEIGHT, radius=RADIUS, sole=SOLE, step=STEP, stride=STRIDE, speed=SPEED)}
    for count in seats:
        level = MountedLevel(raw, count)
        server = level.server
        pairs = []
        for graph, owner in server.instances:
            if graph['id'] not in scene['programs']:
                scene['programs'][graph['id']] = graph_program(server, graph)
            pairs.append([graph['id'], owner])
        scene['groups'][count] = {'players': level.players, 'mounts': pairs,
                                  'clocks': [[owner, name, duration] for (owner, name), duration in level.clocks.items()]}
    if server.uncalibrated_variables:
        raise CoverageGap('部分变量无法读取')
    owners, paths = _world(Actions(level).space)
    if not level.boxes:
        raise CoverageGap('没有可步行触发的区域')
    scene.update(level=level.level, spawn=level.spawn, db=server.db, owners=owners, paths=paths,
                 boxes=[vars(box) for box in level.boxes.values()])
    settings = inspect_settings(container(raw)[1])
    scene['view'] = {'environments': settings['environments'], 'cameras': settings['cameras'],
                     'lights': settings['point_lights']}
    # Client inputs and all observed values are test oracles. They never drive gameplay.
    scene['tests'] = [{'name': c['name'], 'evidence': events(c), 'players': len(c['players']), 'faults': [f['rule'] for f in c['faults']],
                       'steps': [{'input': s['input'], 'at': s['at'], 'state': s['state']} for s in c['steps']]}
                      for c in report['cases']]
    return scene

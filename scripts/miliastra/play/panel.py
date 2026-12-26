"""Create a one- or two-seat screen from a checked, mounted production.

Only the selected UI, calibrated graph operations and regression observations
travel with the page. Control templates are decoded by the bundled Studio. A
trace is an oracle for the startup test and never the live source of a reply.
"""
import json
import subprocess

from authoring_io import canonical, sha
from beyond_backend import BUNDLED, read_bundle_revision
from beyond_gil import interactive_subtree
from beyond_native import native_canvas_environment, native_library_path
from joint_simulator import script_from_gil
from lua_host import node_command
from miliastra.client.browser import _adapt, _base64, _json, _runtime, RENDERER, SESSION
from miliastra.native.model import NativeModel
from miliastra.native.mounted import CoverageGap
from miliastra.play import HERE, LUA
from miliastra.play.scene import graph_program


def package(raw, spec, report, digest):
    if not digest or digest != sha(raw) or report['acceptance']['status'] != 'passed':
        raise ValueError('关卡与本次联测不符')
    clients, service = spec['clients'], spec.get('server', {})
    if not (1 <= len(clients) <= (2 if service else 1)):
        raise CoverageGap('只支持本机一人或两人界面')
    if spec.get('clock', {}).get('start', 0) != 0 or spec.get('expected_pending_packets', 0):
        raise CoverageGap('试玩需要完整的一局和初始时钟')
    if any(set(c) - {'id', 'canvas', 'mapping', 'source'} for c in clients):
        raise CoverageGap('只能从成品启动，不能额外指定变量或参数')
    if set(service) - {'source', 'graph_ids', 'required_timers'}:
        raise CoverageGap('需要由关卡自身确定连接与初值')
    players = [c['id'] for c in clients]
    mappings = {c.get('mapping', 'main.lua') for c in clients}
    canvases = {tuple(c.get('canvas', [1600, 900])) for c in clients}
    if len(mappings) != 1 or len(canvases) != 1 or any(type(v) is not int or not 0 < v <= 2**32 for v in players):
        raise CoverageGap('试玩暂时需要相同的画布与主界面')
    mapping, canvas = mappings.pop(), list(canvases.pop())
    text, bindings = script_from_gil(raw, mapping)
    if len(bindings['scripts']) != 1:
        raise CoverageGap('试玩只运行一个根脚本')
    ui = interactive_subtree(raw, bindings, mapping, canvas)
    programs, mounts, db = {}, [], {}
    if not service:
        from miliastra.native.core import model
        if model(raw)['graphs']:
            raise CoverageGap('该关卡还有未纳入试玩的服务端逻辑')
    else:
        if report['provenance']['scope'] != 'mounted_model':
            raise CoverageGap('需要实测已挂载的关卡图')
        server = NativeModel(raw, graph_ids=service['graph_ids'], mounted_only=True)
        if ({g['id'] for g in server.model['graphs']} != set(service['graph_ids'])
                or server.uncalibrated_variables or server.db):
            raise CoverageGap('试玩仅用于完全覆盖且不含外部初始数据的界面关卡')
        server.bind_participants(players)
        for graph, owner in server.instances:
            mounts.append([graph['id'], owner])
            programs[graph['id']] = graph_program(server, graph, panel=True)
    steps = [s for s in spec['steps'] if s['op'] != 'screen']
    unsupported = {s['op'] for s in steps} - {'entity_created', 'expect', 'tap', 'tick',
                                               'restart_client', 'reenter', 'settle'}
    if unsupported:
        raise CoverageGap('未支持的试玩动作 ' + ', '.join(sorted(unsupported)))
    if any('control' not in a and a['path'] != 'variable' for a in [*spec.get('assertions', []),
           *(s for s in steps if s['op'] == 'expect')]):
        raise CoverageGap('需要可见文字或关卡变量作为依据')
    if (not all(any(s['op'] == 'expect' and s.get('client') == p and s.get('equals') for s in steps)
                for p in players) or not any(s['op'] == 'tap' and s.get('hit') for s in steps)):
        raise CoverageGap('需要有命中目标的实际点击和每个画面的可见结果')
    init = [s['entity'] for s in steps if s['op'] == 'entity_created']
    if (any(s['op'] != 'entity_created' for s in steps[:len(init)])
            or set(init) != {owner for gid, owner in mounts
                             if any(node['op'] == 71 for node in programs[gid].values())}):
        raise CoverageGap('启动事件没有覆盖成品中的创建逻辑')
    return {'level': digest, 'players': players, 'groups': {len(players): {
        'players': players, 'mounts': mounts, 'clocks': []}}, 'init': init,
        'programs': programs, 'db': db, 'root': ui['root_guid'], 'canvas': canvas,
        'mapping': mapping, 'source': text, 'subtree': ui,
        'test': {'steps': steps, 'faults': spec.get('faults', []), 'assertions': spec.get('assertions', []),
                 'journal': report['journal'], 'db': report.get('server_variables', {}),
                 'timers': report.get('timer_events', []), 'checks': report['checks']['assertions']['executed']}}


def check(data):
    encoded = _json(data)
    if len(encoded.encode()) > 3 * 1024 * 1024:
        raise CoverageGap('超出本地试玩容量')
    try:
        result = subprocess.run([node_command(), str(HERE / 'check_panel.mjs')], input=encoded,
                                env=native_canvas_environment(native_library_path(BUNDLED)),
                                capture_output=True, timeout=30, text=True, encoding='utf8', errors='replace')
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CoverageGap('浏览器模型未能完成对照') from exc
    if result.returncode:
        reason = next((line[7:200] for line in result.stderr.splitlines() if line.startswith('Error: ')), '')
        raise CoverageGap('浏览器关卡模型未通过对照。' + reason)
    try:
        result = json.loads(result.stdout)
    except ValueError as exc:
        raise CoverageGap('浏览器关卡模型没有返回有效结果') from exc
    if result['level'] != data['level'] or result['checks'] != data['test']['checks']:
        raise CoverageGap('浏览器模型未覆盖本次验收')
    data.pop('subtree')
    data['layout'] = result['layout']
    return data


def recipe(data):
    steps = data['test']['steps']
    rejoin = []
    for i, s in enumerate(steps):
        if (i >= 2 and s['op'] == 'restart_client'
                and [a['op'] for a in steps[i-2:i]] == ['settle', 'reenter']):
            seat = data['players'].index(s['client']) + 1
            if seat not in rejoin:
                rejoin.append(seat)
    return {'schema': 1, 'level_sha256': data['level'], 'players': data['players'],
            'canvas': data['canvas'], 'mapping': data['mapping'], 'init': data['init'],
            'graphs': list(data['programs']), 'rejoin': rejoin}


def document(data):
    from miliastra.client.browser import offline_worker
    pin, files = read_bundle_revision(BUNDLED)
    runtime = _runtime(pin, files, entries=(LUA, SESSION, RENDERER))
    native = (HERE / 'native.mjs').read_text(encoding='utf8').replace('export ', '')
    interaction = (HERE / 'panel.mjs').read_text(encoding='utf8')
    interaction = _adapt(interaction, "import {Native, Screen, requireValue as need} from './native.mjs'",
                         'const need = requireValue').replace('export ', '')
    worker = (HERE / 'panel_worker.mjs').read_text(encoding='utf8')
    code = offline_worker('\n'.join((native, interaction, worker)))
    config = recipe(data)
    data['session'] = sha(canonical(config).encode('utf8'))
    data['rejoin'] = config['rejoin']
    body = _json({'scene': data, 'program': code, 'runtime': runtime})
    view = (HERE / 'panel.html').read_text(encoding='utf8')
    boot = view.split('<script>', 1)[1].split('</script>', 1)[0]
    view = _adapt(view, '@@HASH@@', _base64(bytes.fromhex(sha(boot.encode('utf8')))))
    return _adapt(view, '@@DATA@@', body)


def export(level, spec, report, digest):
    """Do not demote a checked playback if interaction has no faithful browser model."""
    try:
        data = check(package((level / 'level.gil').read_bytes(), spec, report, digest))
        page = document(data)
    except CoverageGap as gap:
        return {'status': 'not_checked', 'reason': str(gap), 'interactive': False}
    (level / 'play.html').write_bytes(page.encode('utf8'))
    (level / 'panel-session.json').write_bytes(canonical(recipe(data)).encode('utf8'))
    return {'status': 'passed', 'scope': 'local_mounted_ui', 'level_sha256': digest,
            'assertions': data['test']['checks'], 'players': len(data['players']),
            'interactive': True, 'path': 'play.html', 'requires_browser_self_test': True,
            'feedback_default': 'off', 'session_sha256': data['session']}

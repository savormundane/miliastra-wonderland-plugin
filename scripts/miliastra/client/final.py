"""The bytes about to ship, including scripts that never existed as loose files."""
from authoring_io import canonical, read_json, write_json
from miliastra.client.check import inspect


def inspect_outputs(stage, *, contract=None, mappings=None):
    level = stage / 'level.gil'
    target = level if level.is_file() else stage / 'build/client.lua'
    if contract is not None:
        if not target.exists():
            raise ValueError('接口约定检查需要最终 GIL 或客户端 Lua')
        write_json(stage / 'client-api-contract.json', contract)
    reports = []
    if level.is_file():
        path = stage / 'source-map.json'
        source_map = read_json(path) if path.is_file() else None
        for name in ([None] if mappings is None else mappings):
            reports.append({'artifact': 'level.gil', **inspect(level, mapping=name, source_map=source_map, contract=contract)})
    if mappings is None:
        for path in sorted(stage.rglob('*.lua')):
            if 'graphs' not in path.relative_to(stage).parts:
                reports.append({'artifact': path.relative_to(stage).as_posix(),
                                **inspect(path, contract=contract if path == target else None)})
    states = {r['status'] for r in reports}
    status = next((s for s in ('failed', 'not_checked') if s in states),
                  'passed' if any(r['scripts'] for r in reports) else 'not_applicable')
    api = next((r['checks']['api'] for r in reports if 'contract_sha256' in r), 'not_checked')
    report = {'schema': 2, 'status': status, 'layer': 'static', 'artifacts': reports, 'api': api,
              'references': 'not_checked', 'editor': 'not_checked', 'host': 'not_checked'}
    if mappings is not None:
        report['scope'] = 'game_screen'
        report['mappings'] = mappings
    write_json(stage / 'client-check.json', report)
    return target, report


def require_valid(report):
    if report['status'] in ('failed', 'not_checked'):
        raise ValueError('最终 Lua 检查没有通过：' + canonical(report))


def startup(stage, doctor, *, mappings=None):
    """Start the requested scripts from the final GIL, independent of any preview case."""
    from client_simulator import check_startup
    from level_authoring import inspect_bindings

    path = stage / 'level.gil'
    if not path.is_file():
        return []
    if mappings is None:
        mappings = list(dict.fromkeys(s['name'] for s in inspect_bindings(path.read_bytes())['scripts']))
    if not mappings:
        return []
    if not doctor()['lua_runtime']:
        raise ValueError('检查客户端 Lua 的启动需要 Node 22 和随包的 Lua 运行时')
    reports = [check_startup(path, name) for name in mappings]
    for report in reports:
        report['source'] = 'level.gil'
    write_json(stage / 'client-startup.json', reports)
    failed = [r for r in reports if r['status'] != 'passed']
    if failed:
        raise ValueError('客户端 Lua 启动时出错：' + '；'.join(
            f"{r['mapping']} 第 {d.get('line', '?')} 行：{d.get('message', '无法启动')}"
            for r in failed for d in (r.get('diagnostics') or [{}])))
    return reports

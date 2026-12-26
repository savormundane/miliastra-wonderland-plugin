"""Named, repeatable creator journeys. All game logic is obtained from level.gil."""
import json
import math
from pathlib import Path

from authoring_io import DiagnosticError, output_directory, require_fields, finish, sha, write_json
from miliastra.native.mounted import CoverageGap
from miliastra.native.route import Trial


def same(actual, expected):
    if type(expected) in (int, float):
        return type(actual) in (int, float) and math.isclose(actual, expected, abs_tol=1e-5, rel_tol=0)
    if isinstance(expected, list):
        return (isinstance(actual, list) and len(actual) == len(expected)
                and all(same(a, b) for a, b in zip(actual, expected)))
    return type(actual) is type(expected) and actual == expected


def check(report, expected, state, prefix=''):
    require_fields(expected, state.keys())
    if not expected:
        raise ValueError('至少写一项实际要核对的结果')
    for key, value in expected.items():
        if isinstance(state[key], dict):
            if not isinstance(value, dict) or not value:
                raise ValueError('请写明要核对的字段及结果 ' + key)
            check(report, value, state[key], prefix + key + '.')
            continue
        field, actual = prefix + key, state[key]
        if value is None or not same(actual, value):
            report['difference'] = {'field': field, 'expected': value, 'actual': actual}
            raise ValueError(f'{field} 预期 {value!r}，实际 {actual!r}')
        report['assertions'] += 1


def interrupted_walk(target, movement):
    where = ''
    if 'blocked_at_m' in movement:
        x, z = movement['blocked_at_m']
        where = f'行至 [{x:.2f}, {z:.2f}] 附近，'
    names = '、'.join(f"「{o['name']}」" + (f"的「{o['part']}」" if o.get('part') else '')
                     for o in movement.get('blocked_by', ()))
    why = {'obstacle': names + '挡住去路', 'gap': '脚下没有足够的支撑', 'step': '地面高差超出可迈范围',
           'missed': '到达水平坐标却未进入目标区域', 'teleported': '途中触发了传送',
           'settled': '途中已结算'}.get(movement['reason'], movement['reason'])
    return f'未走到「{target}」。{where}{why}。'


def play_case(raw, name, case):
    require_fields(case, ('players', 'faults', 'steps'), ('steps',))
    steps = case['steps']
    if not isinstance(steps, list) or not 1 <= len(steps) <= 256:
        raise ValueError('每局需要 1 到 256 步')
    if not isinstance(case.get('faults', []), list) or len(case.get('faults', [])) > 64:
        raise ValueError('消息故障须为至多 64 项的列表')
    report = {'name': name, 'status': 'not_checked', 'assertions': 0, 'steps': []}
    trial = None
    try:
        with Trial(raw, case.get('players', 1), case.get('faults', [])) as trial:
            trial.start()
            for i, step in enumerate(steps, 1):
                require_fields(step, ('player', 'to', 'walk', 'wait', 'reconnect', 'expect'))
                if (sum(key in step for key in ('to', 'walk', 'wait', 'reconnect')) > 1
                        or not set(step) - {'player'}):
                    raise ValueError('每步只能有一个动作，也可单独检查')
                number = step.get('player', 1)
                player = trial.seat(number)
                row = {'step': i, 'player': number, 'input': step}
                report['steps'].append(row)
                movement = None
                if 'walk' in step:
                    movement = trial.walk(player, step['walk'])
                elif 'to' in step:
                    trial.move(player, step['to'])
                elif 'wait' in step:
                    trial.wait(step['wait'])
                elif 'reconnect' in step:
                    if step['reconnect'] is not True or trial.actions.finished:
                        raise ValueError('界面重建只接受进行中的一局')
                    trial.screens.create(player)
                expected = step.get('expect', {})
                if not isinstance(expected, dict):
                    raise ValueError('预期应为需要核对的结果及数值')
                row.update(at=trial.actions.time, state=trial.state(player, expected.get('objects')))
                if movement:
                    row['state']['movement'] = movement
                    intended = expected.get('movement')
                    if not movement['reached'] and not (isinstance(intended, dict) and intended.get('reached') is False):
                        report['difference'] = {'field': 'movement.reached', 'expected': True, 'actual': False,
                                                'target': step['walk'], 'movement': movement}
                        raise ValueError(interrupted_walk(step['walk'], movement))
                if 'expect' in step:
                    check(report, step['expect'], row['state'])
            trial.screens.verify()
            if not report['assertions'] or not trial.actions.visits:
                raise CoverageGap('本局没有核对结果或没有执行原生节点')
            if trial.actions.finished and set(trial.actions.results) != set(trial.level.players):
                raise CoverageGap('关卡已经结算，部分参赛玩家没有明确结果。请检查结算规则中的 others')
            report['status'] = 'passed'
    except (ValueError, RecursionError) as exc:
        unsupported = isinstance(exc, CoverageGap) or str(exc).startswith('Unsupported native')
        report.update(status='not_checked' if unsupported else 'failed', message=str(exc))
        if trial and trial.actions.last:
            report['last_node'] = trial.actions.last
    if trial:
        report.update(trial.summary())
    return report


def run(raw, cases):
    if not isinstance(cases, dict) or not 1 <= len(cases) <= 40:
        raise ValueError('trials 需要 1 至 40 个独立的具名试玩用例')
    results = []
    for name, case in cases.items():
        if not isinstance(name, str) or not name.strip() or len(name) > 100:
            raise ValueError('试玩用例名称无效')
        results.append(play_case(raw, name, case))
    status = next((s for s in ('failed', 'not_checked') if any(r['status'] == s for r in results)), 'passed')
    return {'schema': 'miliastra-trials/v1', 'status': status, 'level_sha256': sha(raw), 'cases': results,
            'scope': 'mounted_graphs_and_local_lua', 'editor_tested': False, 'host_tested': False,
            'limits': ['point_routes', 'sampled_whitebox_walk', 'no_host_physics', 'local_character_handles', 'deterministic_order',
                       'logical_text_only', 'no_real_network', 'no_platform_storage']}


def summary(report):
    cases = report['cases']
    return {key: value for key, value in report.items() if key != 'cases'} | {
        'assertions': sum(c['assertions'] for c in cases),
        'cases': [{k: v for k, v in c.items() if k in ('name', 'status', 'assertions', 'message', 'difference', 'last_node')}
                  | {'steps': len(c['steps']), 'node_count': len(c.get('nodes', []))} for c in cases]}


def verify(level, cases):
    report = run((level / 'level.gil').read_bytes(), cases)
    if report['status'] != 'passed':
        details = summary(report)
        case = next(c for c in details['cases'] if c['status'] == report['status'])
        reason = '尚未覆盖' if case['status'] == 'not_checked' else '未通过'
        raise DiagnosticError('game.trial_' + case['status'],
                              f"本局路线{reason}。{case['name']}，第 {case['steps']} 步。{case['message']}",
                              phase='mounted_playtest', details=details)
    write_json(level / 'trials.json', report)
    return summary(report)


def inspect_level(path, cases, out):
    """Run on an existing artifact. Cases never supply scripts, mounts or variable overrides."""
    path = Path(path).resolve()
    if path.is_dir():
        path = path / 'level/level.gil'
    raw = path.read_bytes()
    book = Path(cases).resolve()
    scenario = book.read_bytes()
    report = run(raw, json.loads(scenario.decode('utf-8-sig')))
    with output_directory(out) as stage:
        write_json(stage / 'trials.json', report)
        finish(stage, {str(path): sha(raw), str(book): sha(scenario)}, kind='mounted-playtest', status=report['status'])
    return summary(report)

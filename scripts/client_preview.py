"""Play a screen of client controls and scripts in the plugin's runtime: preview it, check a case, or try it with the mouse.

A spec (schema 2) names the controls (`gil`: a client root of a level; `project`: a control tree in JSON), every
script with its SHA-256, and a qxqy-autotest case. `@level` binds the final GIL of a build.
"""
from pathlib import Path
import hashlib
import json
import subprocess
import tempfile

from authoring_io import DiagnosticError, finish, output_directory, read_json, resolve, schema, sha, write_json

HERE = Path(__file__).resolve().parent
RUNTIME = HERE / 'miliastra/client/runtime'
WORKER = HERE / 'client_worker.mjs'


def runtime_digest():
    """One SHA-256 for the runtime that plays screens: its Lua build, its API table and its code."""
    digest = hashlib.sha256()
    for path in sorted([*RUNTIME.rglob('*.mjs'), RUNTIME / 'api.json', RUNTIME / 'lua/lua.wasm', WORKER]):
        digest.update(path.relative_to(HERE).as_posix().encode() + b'\0' + path.read_bytes())
    return digest.hexdigest()


def first_difference(problem):
    """A short repair target without the whole control tree."""
    when = problem.get('at', problem.get('time'))
    target = problem.get('target') or problem.get('kind') or '画面'
    parts = [f'{when:.3g} 秒' if type(when) in (int, float) else '检查时', str(target)]
    if 'expected' in problem or 'actual' in problem:
        parts.append(f"预期 {str(problem.get('expected'))[:100]}，实际 {str(problem.get('actual'))[:100]}")
    if problem.get('message'):
        parts.append(problem['message'][:180])
    return ' '.join(parts)


def node():
    from lua_host import node_command
    return node_command()


def load(path, final_gil=None):
    """The spec with every source read and checked: the project, the scripts and what the inputs were."""
    path = Path(path).resolve()
    raw = path.read_bytes()
    spec = json.loads(raw.decode('utf-8-sig'))
    schema(spec, ('schema', 'project', 'gil', 'scripts', 'case', 'regressions', 'render', 'render_checks', 'component_map'), ('scripts', 'case'))
    if ('project' in spec) == ('gil' in spec):
        raise ValueError('在 project 和 gil 中选择一项')
    if not isinstance(spec['scripts'], list) or not spec['scripts']:
        raise ValueError('scripts 至少声明一个脚本')
    if not isinstance(spec['case'], dict):
        raise ValueError('case 需要是对象')
    inputs, bound = {str(path): sha(raw)}, []
    for item in ([spec['gil']] if 'gil' in spec else []) + spec['scripts']:
        if item.get('source') == '@level':
            if final_gil is None or not Path(final_gil).is_file():
                raise ValueError('@level 需要本次制作的最终 GIL')
            final_gil = Path(final_gil).resolve()
            digest = sha(final_gil.read_bytes())
            if item.get('sha256') not in ('@level', digest):
                raise ValueError('最终 GIL 的校验值与声明不符')
            item['source'], item['sha256'] = str(final_gil), digest
            bound.append({'source': 'level.gil', 'sha256': digest, 'mapping': item.get('mapping'), 'control_guid': item.get('control_guid', item.get('root_guid'))})
        elif item.get('sha256') == '@level':
            raise ValueError('@level 校验值需要 @level 来源')
    scripts, binding = [], None
    if 'gil' in spec:
        from miliastra.client.ui_tree import project as screen
        g = spec['gil']
        schema(g, ('source', 'sha256', 'root_guid', 'canvas'), ('source', 'sha256', 'root_guid', 'canvas'))
        source = resolve(path.parent, g['source'])
        data = source.read_bytes()
        if sha(data) != g['sha256']:
            raise ValueError('GIL 校验值不符')
        inputs[str(source)] = g['sha256']
        project, mounts, _ = screen(data, g['root_guid'], g['canvas'])
        binding = {'source': 'level.gil' if any(b['source'] == 'level.gil' for b in bound) else str(source), 'sha256': g['sha256'], 'root_guid': g['root_guid']}
        for item in spec['scripts']:
            schema(item, ('source', 'sha256', 'mapping', 'control_guid', 'path'), ('source', 'sha256', 'mapping', 'control_guid', 'path'))
            if resolve(path.parent, item['source']) != source or item['sha256'] != g['sha256']:
                raise ValueError('界面和脚本要来自同一份 GIL')
            match = [m for m in mounts if m['mapping'] == item['mapping'] and m['control'] == item['control_guid']]
            if len(match) != 1:
                raise ValueError(f"脚本 {item['mapping']} 没有挂在控件 {item['control_guid']} 上")
            scripts.append({'control': item['control_guid'], 'path': item['path'], 'source': match[0]['source']})
        if {(m['control'], m['mapping']) for m in mounts} != {(s['control_guid'], s['mapping']) for s in spec['scripts']}:
            raise ValueError('需要声明所选界面上挂载的全部脚本')
    else:
        source = resolve(path.parent, spec['project'])
        data = source.read_bytes()
        inputs[str(source)] = sha(data)
        project = json.loads(data.decode('utf-8-sig'))
        schema(project, ('canvas', 'root', 'templates', 'files', 'variables', 'device'), ('root',))
        for item in spec['scripts']:
            schema(item, ('source', 'sha256', 'mapping', 'control', 'path', 'params'), ('source', 'sha256', 'path'))
            file = resolve(path.parent, item['source'])
            body = file.read_bytes()
            if sha(body) != item['sha256']:
                raise ValueError('脚本校验值不符：' + item['source'])
            inputs[str(file)] = item['sha256']
            if file.suffix.lower() == '.gil':
                from joint_simulator import script_from_gil
                code, _ = script_from_gil(body, item['mapping'])
            else:
                code = body.decode('utf-8-sig')
            scripts.append({k: item[k] for k in ('control', 'path', 'params') if k in item} | {'source': code})
    project.setdefault('canvas', {'id': 'pc-16-9', 'width': 1600, 'height': 900})
    return spec, project, scripts, inputs, bound, binding


def run(path, out, *, final_gil=None, preview=False, interactive=False, record=None, recording=None, compare=False, component_map=None):
    if ((record is not None and not interactive) or (compare and recording is None)
            or recording is not None and (interactive or out is None or not preview)):
        raise ValueError('请分别使用 play 记录、review 复盘，跨版本对照需要提供记录。')
    spec, project, scripts, inputs, bound, binding = load(path, final_gil)
    if type(spec.get('render', False)) is not bool:
        raise ValueError('render 需要是布尔值')
    from miliastra.client.regressions import pointer_events, validate_paint
    render = preview or spec.get('render', False)
    if 'render_checks' in spec:
        if not render:
            raise ValueError('画面检查需要 render')
        validate_paint(spec['render_checks'])
    if out is not None and Path(out).exists():
        raise ValueError('输出目录已存在，请换一个新目录')
    if not preview and not spec['case'].get('asserts'):
        raise ValueError('检查需要非空的 case.asserts')
    if 'component_map' in spec:
        from miliastra.client.component_review import verify_map
        if binding is None or len(scripts) != 1:
            raise ValueError('组件复盘需要当前单脚本 GIL。')
        observed = verify_map(spec['component_map'], binding['sha256'], scripts[0]['source'])
        component_map = spec['component_map']
    digest = runtime_digest()
    job = {'project': project, 'scripts': scripts, 'case': pointer_events(spec['case'])}
    if component_map:
        from miliastra.client.interfaces import startup_controls
        if controls := startup_controls(component_map['instances']):
            job['startupControls'] = controls
    if 'regressions' in spec:
        from miliastra.client.regressions import resolve_regressions
        job['regressions'] = resolve_regressions(spec['regressions'], component_map)
    with tempfile.TemporaryDirectory(prefix='miliastra-screen-') as td:
        td = Path(td)
        command = [node(), str(WORKER), str(td / 'job.json'), str(td / 'result.json')]
        if interactive or recording is not None:
            from playtest_session import run_session
            session_binding = {'kind': 'gil' if binding else 'project', 'spec_sha256': inputs[str(Path(path).resolve())],
                               'runtime_sha256': digest, 'artifact_sha256': binding['sha256'] if binding else inputs[str(resolve(Path(path).resolve().parent, spec['project']))],
                               'mounts': [{k: v for k, v in item.items() if k != 'source'} for item in spec['scripts']]}
            if 'component_map' in spec:
                session_binding['component_map'] = spec['component_map']
                job['observedControls'] = observed
                job['traceActions'] = spec['component_map'].get('wiring', {}).get('trace', False)
            done = run_session(command, None, job, inputs, session_binding, out, record=record, recording=recording, compare=compare)
            return done or {'status': 'closed', 'layer': 'interactive_software_preview', 'gil_binding': binding}
        write_json(td / 'job.json', job)
        proc = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=90)
        if proc.returncode:
            raise ValueError('界面运行失败：' + proc.stderr[-3000:])
        result = read_json(td / 'result.json')
    return report(result, spec, project, inputs, bound, binding, digest, out, preview=preview, render=render)


def finish_regressions(regressions, diagnostics=None):
    """Settle the cases the worker passed whose drawing still has to be checked here."""
    from miliastra.client.draw import check_drawing
    for row in regressions.get('cases', ()):
        if row['status'] != 'drawing':
            continue
        problem = check_drawing(row.pop('snapshot'), row.pop('render_checks'))
        row['render_assertions'] = {'status': 'failed' if problem else 'passed'}
        row['status'] = 'failed' if problem else 'passed'
        if problem:
            row['failure'] = {'kind': 'render', **problem}
            if diagnostics is not None:
                diagnostics.append({'code': 'regression_failed', 'case': row['id'], **problem})
    regressions['status'] = 'passed' if all(r['status'] == 'passed' for r in regressions['cases']) else 'failed'
    return regressions


def report(result, spec, project, inputs, bound, binding, digest, out, *, preview, render):
    from miliastra.client.draw import check_drawing, render as draw
    diagnostics, checks = result['diagnostics'], result['checks']
    snap = result['snapshot']
    if regressions := checks.get('regressions'):
        finish_regressions(regressions, diagnostics)
    rendering, picture = 'not_checked', None
    if render and snap:
        picture, layouts = draw(snap['paint'], snap['canvasWidth'], snap['canvasHeight'])
        if result['passed'] and spec.get('render_checks'):
            problem = check_drawing(snap, spec['render_checks'], picture, layouts)
            rendering = 'failed' if problem else 'passed'
            if problem:
                diagnostics.append(problem)
    passed = result['passed'] and not diagnostics
    if not preview and checks.get('startup', {}).get('status') == 'failed':
        problems = [d for d in diagnostics if d['code'] in ('startup_control', 'startup_failed')]
        raise DiagnosticError('startup_failed', '请检查入口接线。' + '、'.join(d['message'] for d in problems), phase='screen', details=problems)
    if regressions and not preview and regressions['status'] != 'passed':
        failures = [r for r in regressions['cases'] if r['status'] != 'passed']
        first = failures[0]
        raise DiagnosticError('regression_failed', '回归用例未通过。' + '、'.join(r['id'] for r in failures) + '。' + first['name'] + ' '
                              + first_difference(first.get('failure', {})), phase='screen', cases=regressions['cases'], details=diagnostics)
    if not preview and (not passed or checks['assertions']['executed'] == 0):
        problem = next(iter(diagnostics), {'message': '未执行任何断言'})
        raise DiagnosticError('scenario_failed', '试玩未通过。' + first_difference(problem), phase='screen', details=diagnostics, checks=checks)
    status = 'passed' if passed else 'failed'
    checks['render_assertions'] = {'status': rendering}
    checks['preview'] = {'generated': picture is not None}
    summary = {'status': status, 'final_gil_bindings': bound, 'gil_binding': binding, 'layer': 'client_runtime', 'runtime_sha256': digest,
               'checks': checks, 'diagnostics': diagnostics, 'logs': result['logs'], 'results': result['results'],
               'editor': 'not_checked', 'host': 'not_checked', 'rendering': rendering, 'preview_generated': picture is not None,
               'render_layer': 'software_preview'}
    if out is None:
        return {**summary, 'inputs': inputs, 'output': None, 'diagnostics_output': None}
    destination = Path(out).resolve()
    if not passed:
        destination = destination.with_name(destination.name + '.diagnostics')
        if destination.exists():
            summary['diagnostics'].append({'code': 'diagnostics_output_exists', 'message': '诊断目录已存在，请换一个新的 --out。', 'path': str(destination)})
            return {**summary, 'inputs': inputs, 'output': None, 'diagnostics_output': None}
    with output_directory(destination) as stage:
        summary['artifacts'] = {}
        if picture is not None:
            (stage / 'preview.png').write_bytes(picture)
            write_json(stage / 'render.json', {'layer': 'software_preview', 'checks': spec.get('render_checks', []), 'status': rendering,
                                               'width': snap['canvasWidth'], 'height': snap['canvasHeight'], 'paint': snap['paint'], 'tree': snap['tree']})
            summary['artifacts'] = {'screenshot': 'preview.png', 'render': 'render.json'}
        write_json(stage / 'project.json', project)
        write_json(stage / 'screen.json', summary)
        manifest = finish(stage, inputs, kind='screen', status=status, runtime_sha256=digest)
    if preview:
        return {**summary, 'inputs': inputs, 'output': str(destination) if passed else None, 'diagnostics_output': str(destination) if not passed else None}
    return manifest

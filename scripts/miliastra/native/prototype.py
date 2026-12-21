"""Carry a produced client gameplay module and its replay into a reviewed GIL edit."""
import json
import os
from pathlib import Path

from authoring_io import schema, sha, sha_file


def input_path(base, value, roots):
    if not isinstance(value, str) or not value:
        raise ValueError('接入原型需要有效的输入文件路径。')
    raw = Path(os.path.abspath(Path(base) / value))
    if roots is None:
        return raw.resolve()
    from miliastra.mcp.workspace import mounted_path

    path = mounted_path(raw, roots, detail='Linked prototype source refused')
    if path is None:
        raise ValueError('原型及其工程源文件必须位于已绑定的工程或输出目录中。')
    return path


def prepare(spec, base, roots):
    schema(spec, ('schema', 'base_sha256', 'prototype'), ('schema', 'prototype'))
    request = spec['prototype']
    schema(request, ('report', 'sha256', 'mount_guid', 'target_template_names'), ('report', 'sha256', 'mount_guid'))
    if type(request['mount_guid']) is not int:
        raise ValueError('请从目标 GIL 的界面索引中选定挂载容器的 GUID。')
    extra_names = request.get('target_template_names', [])
    if not isinstance(extra_names, list) or any(not isinstance(x, str) or not x.strip() for x in extra_names):
        raise ValueError('target_template_names 需要列出目标界面已使用的动态模板名称。')
    receipt = input_path(base, request['report'], roots)
    raw = receipt.read_bytes()
    if sha(raw) != request['sha256']:
        raise ValueError('原型制作报告校验值不一致，请使用本轮制作结果。')
    report = json.loads(raw)
    if (not isinstance(report, dict) or report.get('kind') != 'production'
            or not all(isinstance(report.get(key), dict) for key in ('inputs', 'files', 'evidence'))):
        raise ValueError('需要 produce 生成的 production-report.json。')
    simulation = report['evidence'].get('external_simulation', {})
    preview = report['evidence'].get('external_software_preview', {})
    level_digest = report['files'].get('level.gil')
    if (not level_digest or any(not isinstance(row, dict) or row.get('artifact_scope') != 'final_gil'
                                or row.get('artifact_sha256') != level_digest for row in (simulation, preview))
            or simulation.get('status') != 'passed' or simulation.get('final_gil_status') != 'passed'
            or preview.get('status') not in ('passed', 'not_checked')
            or preview.get('final_gil_status') != preview['status']):
        raise ValueError('需要最终 GIL 的回放通过；如果设置了画面断言，也须通过后再接入。')
    image_name = 'beyond/preview.png'
    image = input_path(receipt.parent, image_name, roots)
    image_digest = report['files'].get(image_name)
    if not image_digest or not image.is_file() or sha_file(image) != image_digest:
        raise ValueError('制作报告中的试玩截图缺失或校验值不一致，请重新运行原型预览。')
    bindings = {'report': (receipt, sha(raw))}

    def verified(role, path):
        content = path.read_bytes()
        expected = level_digest if role == 'gil' else report['inputs'].get(str(path))
        if expected != sha(content):
            raise ValueError(f'原型输入 {path.name} 与已试玩版本不一致，请先重新制作。')
        bindings[role] = (path, expected)
        return content

    verified('gil', input_path(receipt.parent, 'level.gil', roots))
    job_path = input_path(receipt.parent, report.get('specification'), roots)
    job = json.loads(verified('job', job_path))
    if not isinstance(job, dict) or set(job) - {'components'} != {'schema', 'level', 'beyond'} or job['schema'] != 2:
        raise ValueError('此接入方式支持独立的客户端界面玩法。含节点图、服务端、场景或其他制作阶段时，请分别审阅这些内容。')
    for step in ('level', 'beyond'):
        schema(job[step], ('spec',), ('spec',))
    layout = input_path(job_path.parent, job['level']['spec'], roots)
    level = json.loads(verified('layout', layout))
    if not isinstance(level, dict):
        raise ValueError('原型的关卡制作配置须为 JSON 对象。')
    scripts = level.get('scripts', [])
    if (level.get('schema') not in ('miliastra-level-spec/v1', 'qianxing-level-spec/v1') or not isinstance(scripts, list) or len(scripts) != 1
            or not isinstance(scripts[0], dict) or scripts[0].get('name') != level.get('root_script')):
        raise ValueError('当前可接入一个挂在根容器上的客户端玩法脚本及其控件模板；其他脚本须另行审阅。')
    script = scripts[0]
    if not isinstance(script.get('name'), str) or not isinstance(level.get('templates'), list):
        raise ValueError('原型关卡须声明 Lua 映射名与控件模板。')
    source = input_path(layout.parent, script.get('source'), roots)
    compiled = verified('lua', source)
    resolved = None
    if 'components' in job:
        from miliastra.client.components import compile_components
        host = verified('component_host', input_path(job_path.parent, 'game.lua', roots))
        generated, resolved = compile_components(job['components'], host)
        if generated != compiled:
            raise ValueError('组件源与已试玩脚本不一致，请重新生成后再审阅。')
    replay_path = input_path(job_path.parent, job['beyond']['spec'], roots)
    replay = json.loads(verified('replay', replay_path))
    schema(replay, ('schema', 'gil', 'scripts', 'case', 'regressions', 'render', 'render_checks'), ('schema', 'gil', 'scripts', 'case'))
    if 'regressions' in replay:
        from miliastra.client.regressions import resolve_regressions
        replay['regressions'] = resolve_regressions(replay['regressions'], resolved)
    original = replay['gil']
    schema(original, ('source', 'sha256', 'root_guid', 'canvas', 'template_names'), ('source', 'sha256', 'root_guid', 'canvas'))
    mounts = replay.get('scripts', [])
    if (not isinstance(mounts, list) or len(mounts) != 1 or not isinstance(mounts[0], dict)
            or any(item.get('source') != '@level' or item.get('sha256') != '@level' for item in (original, mounts[0]))
            or not isinstance(mounts[0].get('path'), str) or mounts[0].get('mapping') != script['name']
            or mounts[0].get('control_guid') != original['root_guid']):
        raise ValueError('原型试玩须使用同一最终 GIL 的根容器和实际挂载的脚本。')
    operation = {'op': 'append_client_ui', 'mount_guid': request['mount_guid'], 'mapping': script['name'],
                 'source': str(source), 'templates': level['templates'], 'templates_as': script.get('templates_as')}
    patch = {'schema': 2, 'allowed_top_level_fields': [9, 50], 'operations': [operation]}
    if 'base_sha256' in spec:
        patch['base_sha256'] = spec['base_sha256']
    source_names = original.get('template_names', [])
    if not isinstance(source_names, list) or any(not isinstance(n, str) or not n.strip() for n in source_names):
        raise ValueError('原型的动态模板名称列表无效，请核对试玩配置。')
    replay['gil'] = {**original, 'root_guid': request['mount_guid'],
                     'template_names': list(dict.fromkeys([*source_names, *extra_names]))}
    return patch, replay, bindings, {'replay': 'passed', 'render_assertions': preview['status'], 'sha256': image_digest}


def target_replay(data, replay):
    from beyond_gil import convert

    digest = sha(data)
    gil = {**replay['gil'], 'source': 'level.gil', 'sha256': digest}
    scene = convert(data, gil, include_mounted_templates=True)
    gil['template_names'] = list(scene.get('template_indices', {}))
    names = {script['id']: script['name'] for script in scene['scripts']}
    new_script, = replay['scripts']
    scripts = []
    for binding in scene['bindings']:
        mapping = names[binding['script_guid']]
        path = new_script['path'] if mapping == new_script['mapping'] else mapping
        scripts.append({'source': 'level.gil', 'sha256': digest, 'mapping': mapping,
                        'control_guid': binding['control_guid'], 'path': path})
    return {**replay, 'gil': gil, 'scripts': scripts}

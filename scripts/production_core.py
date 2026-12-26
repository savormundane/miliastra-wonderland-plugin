"""Compose shared production stages and dispatch saved jobs by schema."""

from pathlib import Path
import json
import math
import re
import shutil
import tempfile
from typing import Any
from authoring_io import PLUGIN, commit_output, read_json as load, require_fields as keys, sha
from knowledge import search_api_text as api  # compatibility import
from level_authoring import replace_lua
from miliastra.assets.core import ASSET_GENERATOR
from protocol_types import validate_protocol as protocol


def positive(v):
    if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
        raise ValueError('须是有限的正数')


def input_path(value, base):
    if not isinstance(value, str) or not value:
        raise ValueError('须是输入文件路径')
    p = (base / value).resolve()
    return p


def animation(spec, base):
    keys(spec, ('frames', 'max_controls'), ('frames',))
    if not isinstance(spec['frames'], list) or not spec['frames']:
        raise ValueError('动画需要 frames')
    frames = []
    target = None
    maximum = 0
    sources = {}
    for frame in spec['frames']:
        keys(frame, ('asset', 'duration', 'anchor'), ('asset', 'duration', 'anchor'))
        positive(frame['duration'])
        anchor = frame['anchor']
        if (
            not isinstance(anchor, list)
            or len(anchor) != 2
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in anchor)
        ):
            raise ValueError('anchor 写法不对')
        path = input_path(frame['asset'], base)
        asset = load(path)
        if asset.get('schema') != 1 or asset.get('generator') != ASSET_GENERATOR:
            raise ValueError('须是原生素材的 asset.json')
        size = asset.get('grid_size')
        if (
            not isinstance(size, list)
            or len(size) != 2
            or any(type(v) != int or v < 1 for v in size)
        ):
            raise ValueError('帧网格写法不对')
        current = asset.get('target')
        if current not in ('rectangles', 'text') or target not in (None, current):
            raise ValueError('同一动画里混用了不同格式')
        target = current
        data = asset['data']
        if target == 'rectangles':
            keys(data, ('palette', 'rects'), ('palette', 'rects'))
            palette = data['palette']
            if not isinstance(palette, list) or any(
                not isinstance(c, list)
                or len(c) != 4
                or any(type(v) != int or not 0 <= v <= 255 for v in c)
                for c in palette
            ):
                raise ValueError('帧调色板写法不对')
            items = data['rects']
            if not isinstance(items, list):
                raise ValueError('rects 须是列表')
            for item in items:
                if (
                    not isinstance(item, list)
                    or len(item) != 5
                    or any(type(v) != int for v in item)
                ):
                    raise ValueError('矩形写法不对')
                x, y, w, h, c = item
                if (
                    min(x, y) < 0
                    or min(w, h) < 1
                    or x + w > size[0]
                    or y + h > size[1]
                    or not 1 <= c <= len(palette)
                ):
                    raise ValueError('矩形超出了帧范围或调色板')
        else:
            keys(data, ('tiles',), ('tiles',))
            items = data['tiles']
            if not isinstance(items, list):
                raise ValueError('tiles 须是列表')
            for item in items:
                if (
                    not isinstance(item, dict)
                    or not isinstance(item.get('text'), str)
                    or any(
                        type(item.get(k)) not in (int, float) or not math.isfinite(item[k])
                        for k in ('x', 'y', 'width', 'height', 'font_size')
                    )
                    or min(item['width'], item['height'], item['font_size']) <= 0
                ):
                    raise ValueError('文字块写法不对')
        if not isinstance(items, list) or (
            type(asset.get('controls')) != int or asset.get('controls') != len(items)
        ):
            raise ValueError('帧的控件数量不对')
        maximum = max(maximum, len(items))
        sources[str(path)] = sha(path.read_bytes())
        frames.append(
            {'duration': frame['duration'], 'anchor': anchor, 'grid_size': size, 'data': data}
        )
    positive(sum(f['duration'] for f in frames))
    if 'max_controls' in spec:
        if (
            type(spec['max_controls']) != int
            or spec['max_controls'] < 1
            or maximum > spec['max_controls']
        ):
            raise ValueError('动画控件池超出预算')
    return {
        'schema': 1,
        'target': target,
        'pool_size': maximum,
        'frames': frames,
        'source_sha256': sources,
    }


def _produce(spec_path, out, evidence, *, include_runtime=True, fallback_gil=None):
    """Dispatch the saved public job by version."""
    path = Path(spec_path).resolve()
    job_bytes = path.read_bytes()
    job = json.loads(job_bytes.decode('utf-8-sig'))
    if not isinstance(job, dict):
        raise ValueError('制作任务配置必须是 JSON 对象。')
    job_digest = sha(job_bytes)
    from game_build import is_game
    from game_read import from_job as read_job, is_read
    from game_update import from_job, is_update

    if is_read(job):
        # An existing level read back into a game description beside a copy of the level.
        return read_job(path, out)
    if is_update(job):
        # A changed description written into an existing level; nothing else of the level moves.
        return from_job(path, out)
    if is_game(job):
        # One game description: expand it, then run the staged chain on the expansion.
        from game_build import build as build_game

        evidence['v3_pipeline'] = {'status': 'not_checked', 'reason': 'in_progress'}
        return build_game(path, out, evidence=evidence)
    if job.get('schema') == 2:
        from miliastra.production import produce as produce_v2

        evidence['v3_pipeline'] = {'status': 'not_checked', 'reason': 'in_progress'}
        return produce_v2(path, out, evidence, job=job, job_digest=job_digest)
    if job.get('schema') == 1:
        raise ValueError('顶层 schema 1 制作配置已停用。请按 schema 2 改写：各阶段写在 level、scene、native、graphs、client 等字段下，'
                         '用法见 references/workflows/produce.md')
    return build_stages(path, job, job_digest, out, evidence, include_runtime=include_runtime,
                        fallback_gil=fallback_gil)


def build_stages(path, job, job_digest, out, evidence, *, include_runtime=True, fallback_gil=None):
    """Run the shared asset, graph and Lua phases of an already loaded job."""
    from miliastra.assets.pipeline import lua
    from authoring_io import ProductionInputs, require_active_baseline

    base = path.parent
    keys(
        job,
        (
            'schema',
            'client',
            'protocol',
            'protocol_native',
            'assets',
            'animation',
            'graphs',
            'gil',
            'level',
        ),
        ('schema',),
    )
    if type(job['schema']) != int or job['schema'] != 1 or len(job) == 1:
        raise ValueError('制作配置里没有任何阶段')
    if 'protocol_native' in job and (type(job['protocol_native']) != bool or 'protocol' not in job):
        raise ValueError('protocol_native 须是 true 或 false，并且要有 protocol')
    out = Path(out).resolve()
    if out.exists():
        raise ValueError(
            '输出目录已存在：'
            + str(out)
            + '；可用 produce --next 创建新编号目录，或指定新的 --out；原目录不会被覆盖'
        )
    evidence['specification'] = {'status': 'passed', 'reason': ''}
    inputs = ProductionInputs({str(path): job_digest})
    stages = []

    def read(value):
        p = input_path(str(value) if isinstance(value, Path) else value, base)
        raw = p.read_bytes()
        inputs.bind(p, sha(raw), 'production')
        return raw

    def emit(dest, v):
        dest.write_text(json.dumps(v, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ugc-production-', dir=out.parent) as td:
        stage = Path(td) / 'result'
        stage.mkdir()
        client = None
        layout = None
        graph_report = None
        generated_assets = {}

        def state(name, status, reason='', **details):
            evidence[name] = {'status': status, 'reason': reason, **details}

        if 'client' in job:
            state('client_source', 'not_checked', 'in_progress')
            keys(job['client'], ('source',), ('source',))
            client = read(job['client']['source'])
            if not client:
                raise ValueError('客户端源码是空的')
            client.decode('utf-8-sig')
            (stage / 'client.lua').write_bytes(client)
            stages.append('client_source')
            state('client_source', 'passed')
        if 'level' in job:
            from level_authoring import compile_spec

            state('level_generation', 'not_checked', 'in_progress')
            keys(job['level'], ('spec',), ('spec',))
            level_path = input_path(job['level']['spec'], base)
            data, binding = compile_spec(
                json.loads(read(level_path).decode('utf-8-sig')), level_path.parent
            )
            inputs.merge(binding['source_sha256'], 'level')
            (stage / 'level.gil').write_bytes(data)
            emit(stage / 'client-bindings.json', binding)
            (stage / 'template_indices.lua').write_text(
                'return ' + lua(binding['template_indices']) + '\n', encoding='utf-8'
            )
            stages.append('native_level_generation')
            state('level_generation', 'passed')
            state('client_bindings', 'passed')
        if 'assets' in job:
            state('assets', 'not_checked', 'in_progress')
            from miliastra.assets.pipeline import generate

            if not isinstance(job['assets'], list):
                raise ValueError('assets 须是列表')
            for item in job['assets']:
                keys(item, ('name', 'source', 'options'), ('name', 'source'))
                name = item['name']
                if (
                    not isinstance(name, str)
                    or not re.fullmatch(r'[A-Za-z0-9_-]+', name)
                    or name in generated_assets
                ):
                    raise ValueError('素材名写法不对或重复')
                src = inputs.track(input_path(item['source'], base), 'assets')
                destination = stage / 'assets' / name
                asset = generate(src, destination, **item.get('options', {}))
                inputs.bind(src, asset['source_sha256'], 'assets')
                generated_assets[name] = destination / 'asset.json'
            stages.append('asset_generation')
            state('assets', 'passed', count=len(generated_assets))
        else:
            state('assets', 'not_applicable')
        if include_runtime:
            runtime = PLUGIN / 'scripts/production_runtime.lua'
            (stage / 'runtime.lua').write_bytes(runtime.read_bytes())
        if 'protocol' in job:
            state('protocol_contract', 'not_checked', 'in_progress')
            v = protocol(job['protocol'])
            emit(stage / 'protocol.json', v)
            (stage / 'protocol.lua').write_text('return ' + lua(v) + '\n', encoding='utf-8')
            stages.append('protocol_validation_and_export')
            from protocol_codegen import generate

            state('protocol_contract', 'passed')
            if job.get('protocol_native'):
                layout = generate(v, stage / 'protocol-native')
                state('protocol_native', 'not_checked', 'No built GIL to inspect yet')
        if 'animation' in job:
            state('animation', 'not_checked', 'in_progress')
            animation_spec = json.loads(json.dumps(job['animation']))
            for frame in animation_spec.get('frames', []):
                name = frame.get('asset', '')
                if isinstance(name, str) and name.startswith('@asset:'):
                    key = name[7:]
                    if key not in generated_assets:
                        raise ValueError('没有这个生成素材：' + key)
                    frame['asset'] = str(generated_assets[key])
            v = animation(animation_spec, base)
            inputs.merge(
                {
                    k: h
                    for k, h in v.pop('source_sha256').items()
                    if not Path(k).is_relative_to(stage)
                },
                'animation',
            )
            emit(stage / 'animation.json', v)
            (stage / 'animation.lua').write_text('return ' + lua(v) + '\n', encoding='utf-8')
            stages.append('animation_validation_and_export')
            state('animation', 'passed')
        active_gil = stage / 'level.gil' if 'level' in job else fallback_gil
        if 'graphs' in job:
            state('graphs', 'not_checked', 'in_progress')
            from node_build import build

            keys(job['graphs'], ('spec',), ('spec',))
            p = input_path(job['graphs']['spec'], base)
            graph_spec = json.loads(read(p).decode('utf-8-sig'))
            if layout is not None:
                resources = stage / 'protocol-resources'
                from graph_resources import merge_resources

                roots = (
                    [input_path(graph_spec['project_resources'], p.parent)]
                    if graph_spec.get('project_resources')
                    else []
                )
                receipt = merge_resources([*roots, stage / 'protocol-native/resources'], resources)
                inputs.merge(
                    {
                        key: value
                        for key, value in receipt.items()
                        if not Path(key).is_relative_to(stage)
                    },
                    'graph_resources',
                )
                graph_spec['project_resources'] = str(resources)
            for item in graph_spec['graphs']:
                item['source'] = str(input_path(item['source'], p.parent))
            if graph_spec.get('base_gil'):
                requested = input_path(graph_spec['base_gil'], p.parent)
                require_active_baseline(
                    read(requested),
                    active_gil.read_bytes() if active_gil else None,
                    'graphs.base_gil',
                    requested,
                    active_gil,
                )
                graph_spec['base_gil'] = str(requested)
            elif active_gil:
                graph_spec['base_gil'] = str(active_gil)
            if graph_spec.get('project_resources'):
                graph_spec['project_resources'] = str(
                    input_path(graph_spec['project_resources'], p.parent)
                )
            if graph_spec.get('bindings'):
                graph_spec['bindings'] = str(input_path(graph_spec['bindings'], p.parent))
            generated = stage / 'graph-job.json'
            emit(generated, graph_spec)
            build(generated, stage / 'graphs')
            stages.append('strict_graph_build')
            graph_report = load(stage / 'graphs/build-report.json')
            state('graphs', 'passed', report='graphs/build-report.json')
            inputs.merge(
                {
                    p: h
                    for p, h in graph_report.get('inputs_sha256', {}).items()
                    if not Path(p).is_relative_to(stage)
                },
                'graphs',
            )
            if (stage / 'graphs/level.gil').exists():
                active_gil = stage / 'graphs/level.gil'
                if 'level' in job:
                    shutil.copyfile(active_gil, stage / 'level.gil')
            if layout is not None and (stage / 'graphs/level.gil').exists():
                from protocol_codegen import check_gil

                state('protocol_native', 'not_checked', 'in_progress')
                evidence['protocol_native'] = check_gil(stage / 'graphs/level.gil', layout)
            state(
                'mounts',
                'passed' if graph_report.get('mount_contract_checked') else 'not_checked',
                '' if graph_report.get('mount_contract_checked') else 'No required_mounts contract',
                count=(graph_report.get('gil') or {}).get('required_mounts_verified', 0),
            )
        if 'gil' in job:
            state('lua_writeback', 'not_checked', 'in_progress')
            g = job['gil']
            keys(g, ('base', 'use_graph_output', 'mapping', 'source'), ('mapping',))
            if not isinstance(g['mapping'], str) or not g['mapping']:
                raise ValueError('缺少 Lua 映射名')
            if 'use_graph_output' in g and type(g['use_graph_output']) != bool:
                raise ValueError('节点图输出选择写法不对')
            if g.get('use_graph_output'):
                if 'base' in g or 'graphs' not in job:
                    raise ValueError('节点图的 GIL 输入缺失或不唯一')
                raw = (stage / 'graphs/level.gil').read_bytes()
            else:
                if 'base' in g:
                    raw = read(g['base'])
                    require_active_baseline(
                        raw,
                        active_gil.read_bytes() if active_gil else None,
                        'gil.base',
                        input_path(g['base'], base),
                        'graphs/level.gil'
                        if active_gil == stage / 'graphs/level.gil'
                        else active_gil,
                    )
                elif active_gil:
                    raw = active_gil.read_bytes()
                else:
                    raise ValueError('需要gil.base或level生成配置')
            code = read(g['source']) if 'source' in g else client
            if 'level' in job and g['mapping'] in binding.get('template_aliases', {}):
                from level_authoring import with_template_alias

                code = with_template_alias(
                    code, binding['template_aliases'][g['mapping']], binding['template_indices']
                )
            output = replace_lua(raw, g['mapping'], code)
            (stage / 'level.gil').write_bytes(output)
            stages.append('protected_lua_writeback')
            state('lua_writeback', 'passed')
        from lua_host import compile_errors

        state('client_syntax', 'not_checked', 'in_progress')
        files = [f for f in stage.rglob('*.lua') if 'graphs' not in f.relative_to(stage).parts]
        for f, error in zip(files, compile_errors(f.read_text(encoding='utf-8-sig') for f in files)):
            if error:
                raise ValueError('Lua 语法错误：' + str(f.relative_to(stage)) + ': ' + error)
        state('client_syntax', 'passed', files=[f.relative_to(stage).as_posix() for f in files])
        inputs.verify()
        for name in (
            'client_syntax',
            'protocol_contract',
            'protocol_native',
            'graphs',
            'mounts',
            'editor',
            'host',
        ):
            if name not in evidence:
                state(
                    name,
                    'not_checked'
                    if name in ('client_syntax', 'editor', 'host')
                    else 'not_applicable',
                )
        state('lua_writeback', 'passed' if 'gil' in job else 'not_applicable')
        report = {
            'schema': 2,
            'output_directory': str(out),
            'specification': str(path),
            'stages': stages,
            'source_sha256': inputs,
            'files_sha256': {
                p.relative_to(stage).as_posix(): sha(p.read_bytes())
                for p in stage.rglob('*')
                if p.is_file()
            },
            'evidence': evidence,
            'client_lua_syntax_checked': evidence['client_syntax']['status'] == 'passed',
            'protocol_native_nodes_generated': evidence['protocol_native']['status'] == 'passed',
            'mount_verified': evidence['mounts']['status'] == 'passed',
            'editor_imported': False,
            'host_tested': False,
        }
        emit(stage / 'production-report.json', report)
        commit_output(stage, out)
    return report


def produce_summary(report):
    if report.get('kind') in ('miliastra-game-update', 'miliastra-game-read'):
        return report
    files = report.get('files', report.get('files_sha256', {}))
    selected = ['level.gil', 'bindings.json', 'scene/scene.gia', 'whitebox/whitebox.gia', 'beyond/preview.png', 'play.html', 'trials.json',
                'storage-comparison.json', 'storage-rehearsal.json', 'replay.html']
    selected.extend(name for name in files if name.startswith('fitted-assets/')
                    and name.endswith(('/mounted.lua', '/catalog.json')))
    inputs = report.get('inputs', report.get('source_sha256', {}))
    spec = report.get('specification')
    checks = {name: {k: row[k] for k in ('status', 'layer', 'report', 'scope', 'cases', 'spawn_notices') if k in row}
              for name, row in report['evidence'].items()}
    if 'wiring' in checks:
        wiring = report['evidence']['wiring']
        startup = wiring['startup']
        checks['wiring'].update(trace=wiring['trace'], undeclared=wiring['undeclared'],
                                link_count=len(wiring['links']), artifact_sha256=wiring['artifact_sha256'],
                                startup={'status': startup['status'], 'control_count': len(startup['controls'])})
    return {
        'schema': report['schema'],
        'status': 'passed',
        'output_directory': report['output_directory'],
        'report': 'production-report.json',
        'stages': report['stages'],
        'spec_sha256': inputs.get(spec),
        'input_count': len(inputs),
        'outputs_sha256': {name: files[name] for name in selected if name in files},
        'file_count': len(files),
        **{k: report[k] for k in ('version', 'playtest', 'playtest_unavailable', 'trials') if k in report},
        'checks': checks,
        **({'trial': report['trial']} if 'trial' in report else {}),
        'diagnostics': [],
    }


class ProductionError(ValueError):
    def __init__(self, message, evidence, diagnostics=None):
        super().__init__(message)
        self.production_evidence = evidence
        if diagnostics is not None:
            self.diagnostics = diagnostics


def produce(spec_path: str | Path, out: str | Path, next_output: bool = False) -> dict[str, Any]:
    """Produce a job: schema 2 stages, a game description, or a game read or update task."""
    out = Path(out).resolve()
    if next_output:
        requested = out
        index = 2
        while out.exists():
            out = requested.with_name(requested.name + '-' + str(index))
            index += 1
    evidence = {'specification': {'status': 'not_checked', 'reason': 'in_progress'}}
    try:
        report = _produce(spec_path, out, evidence)
        # A game build keeps its expanded configs beside the level; the delivery is OUT/level.
        directory = out / 'level' if 'game' in report or report.get('kind') in ('miliastra-game-update', 'miliastra-game-read') else out
        return {**report, 'output_directory': str(directory)}
    except (ValueError, OSError, TypeError, KeyError) as exc:
        diagnostics = getattr(exc, 'diagnostics', None)
        if diagnostics and any(
            item.get('code') == 'production.input_changed' for item in diagnostics
        ):
            evidence['source_integrity'] = {
                'status': 'failed',
                'layer': 'static',
                'reason': str(exc),
            }
        for value in evidence.values():
            if value.get('reason') == 'in_progress':
                value.update(status='failed', reason=str(exc))
        raise ProductionError(str(exc), evidence, diagnostics) from exc

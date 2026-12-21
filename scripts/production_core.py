"""Compose shared production stages and dispatch saved jobs by schema."""

from pathlib import Path
import json
import math
import os
import re
import shutil
import tempfile
from typing import Any
from authoring_io import PLUGIN, canonical, output_directory, read_json as load, require_fields as keys, sha
from knowledge import search_api_text as api  # compatibility import
from level_authoring import replace_lua
from miliastra.assets.core import ASSET_GENERATORS
from protocol_types import validate_protocol as protocol


PROJECT_JOB = {'schema': 2, 'level': {'spec': 'level.json'}, 'beyond': {'spec': 'play.json'}}


def _client_project(path, expected_files=None, *, source_only=False):
    """Read only the named roles of a recognized single-script, final-GIL starter."""
    from level_authoring import SCHEMAS
    from miliastra.mcp.workspace import directory, linked

    if path.name != 'job.json':
        raise ValueError('请选择客户端玩法起步工程的 job.json。')
    directory(path.parent)
    if expected_files is not None and not isinstance(expected_files, dict):
        raise ValueError('expected_files 需要工程文件名及对应的 SHA-256。')

    def read(name):
        member = path.parent / name
        if linked(member) or not member.is_file():
            raise ValueError(f'工程缺少 {name} 或该文件是链接，请选择原工程文件。')
        data = member.read_bytes()
        if expected_files is not None and sha(data) != expected_files.get(name):
            raise ValueError(f'{name} 的 SHA-256 与上一版不符。请先按当前工程重新制作，再用新的校验值修改。')
        return data

    contents = {n: read(n) for n in ('job.json', 'level.json', 'play.json')}
    job = json.loads(contents['job.json'])
    if not isinstance(job, dict) or {k: v for k, v in job.items() if k != 'components'} != PROJECT_JOB:
        raise ValueError('此工程含自定义制作阶段。请沿用原制作配置和源文件修改。')
    level, play = (json.loads(contents[n]) for n in ('level.json', 'play.json'))
    if not isinstance(play, dict) or 'project' in play:
        raise ValueError('此回放使用独立场景；请沿用原工程配置修改。客户端起步工程要求回放本次生成的 GIL。')
    keys(level, ('schema','id','scripts','root_script','templates','map_size'), ('schema','id','scripts','root_script','templates'))
    keys(play, ('schema','gil','scripts','case','regressions','render','render_checks'), ('schema','gil','scripts','case','render'))
    if (level['schema'] not in SCHEMAS or play['schema'] != 2 or play['render'] is not True
            or not isinstance(level['scripts'], list) or len(level['scripts']) != 1
            or not isinstance(play['scripts'], list) or len(play['scripts']) != 1):
        raise ValueError('可续改的客户端起步工程需要单脚本及其实际关卡回放。请沿用原工程的独立配置修改。')
    script, mount, gil = level['scripts'][0], play['scripts'][0], play['gil']
    keys(script, ('name','source','templates_as'), ('name','source'))
    keys(mount, ('source','sha256','mapping','control_guid','path'), ('source','sha256','mapping','control_guid','path'))
    keys(gil, ('source','sha256','root_guid','canvas','template_names'), ('source','sha256','root_guid','canvas'))
    source = script['source']
    allowed = ('compiled.lua',) if 'components' in job else ('game.lua', 'board.lua')
    if (source not in allowed or script['name'] != level['root_script']
            or mount['mapping'] != script['name'] or mount['control_guid'] != gil['root_guid']
            or (mount['source'], mount['sha256'], gil['source'], gil['sha256']) != ('@level',) * 4):
        raise ValueError('此配置未将同目录玩法 Lua 挂载和回放在同一最终 GIL。请沿用原配置修改。')
    if gil['canvas'] not in ('pc-16-9', 'mobile-16-9'):
        raise ValueError('当前可续改的试玩画布支持 pc-16-9 和 mobile-16-9。')
    if source_only:
        if 'components' not in job or expected_files is not None:
            raise ValueError('从源码装配需要组件工程的 job.json。')
        # Do not read or trust a stale generated file. start_project validates and rebuilds it.
        contents['game.lua'] = read('game.lua')
        return contents, level, play, None
    contents[source] = read(source)
    resolved = None
    if 'components' in job:
        from miliastra.client.components import compile_components
        contents['game.lua'] = read('game.lua')
        generated, resolved = compile_components(job['components'], contents['game.lua'])
        if generated != contents[source]:
            raise ValueError('compiled.lua 与组件定义或 game.lua 不一致。请核对手写修改后用 project assemble 另存生成。')
    if 'regressions' in play:
        from miliastra.client.regressions import resolve_regressions
        resolve_regressions(play['regressions'], resolved)
    if expected_files is not None and set(expected_files) != set(contents):
        raise ValueError('请提供该玩法全部工程文件的完整校验值。')
    return contents, level, play, resolved


def component_project(path):
    """Bind production and local replay to the same verified source and component map."""
    contents, level, _, mapping = _client_project(path)
    if mapping is None:
        raise ValueError('请选择与关卡对应的组件工程。')
    mapping.update(project=level['id'], layout_sha256=sha(canonical(level).encode()),
                   script_sha256=sha(contents['compiled.lua']))
    return contents, level, mapping


def inspect_client_project(path, expected_files=None, *, summary=False, checksum=None, composition=None):
    path = Path(path)
    contents, level, play, resolved = _client_project(path, expected_files)
    files = {n: sha(v) for n, v in contents.items()}
    if checksum is not None and files['job.json'] != checksum:
        raise ValueError('job.json 的 SHA-256 与本次读取依据不一致。')
    spec = json.loads(contents['job.json'])['components'] if resolved else None
    if composition is not None:
        from miliastra.client.components import composition_recipe
        if not spec or not isinstance(composition, str) or not composition or summary:
            raise ValueError('提取组合需要组件工程、确定的组合类型与版本，不能同时要求摘要。')
        return {'status': 'passed', 'recipe': composition_recipe(spec, composition)}
    script = level['scripts'][0]
    starter = 'components' if resolved else 'custom' if script['source'] == 'game.lua' else 'board'
    result = {'status': 'passed', 'id': level['id'], 'template_alias': script.get('templates_as'),
              'source_bytes': sum(map(len, contents.values())),
              'revision_arguments': {'starter': starter, 'spec': str(path.resolve()),
                                     'sha256': files['job.json'], 'expected_files': files}}
    if resolved:
        from miliastra.client.interfaces import wiring_report
        result['instances'] = resolved['instances']
        result['composition_types'] = sorted(spec.get('compositions', {}))
        result['wiring'] = wiring_report(resolved['instances'], resolved.get('wiring', {}))
        if 'kit_origin' in spec:
            result['kit'] = {**spec['kit_origin'], 'editor': 'not_checked', 'host': 'not_checked'}
    if 'regressions' in play:
        result['regression_cases'] = list(play['regressions'])
    if not summary:
        source = 'game.lua' if resolved else script['source']
        result['game'] = {'id': level['id'], 'lua': contents[source].decode('utf-8-sig'),
                          'templates': level['templates'], 'canvas': play['gil']['canvas'],
                          'case': play['case'], 'render_checks': play.get('render_checks', [])}
        if resolved:
            result['game']['components'] = {k: v for k, v in spec.items()
                                            if k not in ('schema', 'source', 'wiring', 'kit_origin')}
            if 'wiring' in spec:
                result['game']['wiring'] = spec['wiring']
        if 'regressions' in play:
            result['game']['regressions'] = play['regressions']
    return result


def project_revision_arguments(spec, inputs):
    """Identify the fixed editable roles using only files bound by this build."""
    if spec.name != 'job.json':
        return None
    for sources in (('compiled.lua', 'game.lua'), ('game.lua',), ('board.lua',)):
        names = (*sources, 'level.json', 'play.json', 'job.json')
        hashes = {n: inputs[str(spec.parent / n)] for n in names if str(spec.parent / n) in inputs}
        if len(hashes) != len(names):
            continue
        try:
            return inspect_client_project(spec, hashes, summary=True)['revision_arguments']
        except (ValueError, OSError):
            continue  # Other production recipes can use the same filenames.
    return None


def client_entry(game, previous_play=None):
    """Check the same portable entry fields for a new kit, a merged upgrade or a project revision."""
    if previous_play is None:
        if not {'id', 'lua', 'templates', 'case'} <= game.keys():
            raise ValueError('新建自定义玩法需要 game.id、lua、templates 和包含验收断言的 case。')
        if not isinstance(game['id'], str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', game['id']):
            raise ValueError('game.id 用英文字母开头，可包含字母、数字、下划线和连字符。')
        previous_play = {}
    if 'lua' in game and (not isinstance(game['lua'], str) or not game['lua'].strip()):
        raise ValueError('game.lua 需要非空的千星客户端 Lua 正文。')
    if 'templates' in game and (not isinstance(game['templates'], list) or not game['templates']):
        raise ValueError('至少声明一个控件模板。')
    case = game.get('case', previous_play.get('case'))
    if not isinstance(case, dict) or not isinstance(case.get('asserts'), list) or not case['asserts']:
        raise ValueError('game.case.asserts 至少要有一个能观察玩法结果的回放断言。')
    canvas = game.get('canvas', previous_play.get('gil', {}).get('canvas', 'pc-16-9'))
    if canvas not in ('pc-16-9', 'mobile-16-9'):
        raise ValueError('画布支持 pc-16-9 和 mobile-16-9。')
    checks = game.get('render_checks', previous_play.get('render_checks', []))
    if not isinstance(checks, list):
        raise ValueError('render_checks 需要一组控件画面检查。')
    return case, canvas, checks


def start_project(starter, out, *, destination=None, game=None, spec=None, sha256=None, expected_files=None,
                  from_source=None, kit_origin=None):
    """Write or revise a self-contained client game in a fresh directory."""
    from level_authoring import SCHEMA, compile_spec

    if starter not in ('custom', 'board', 'components', 'kit'):
        raise ValueError('请选择 custom、board、components 或 kit。')
    if game is None:
        game = {}
    if from_source is not None and (
        starter != 'components' or game or spec is not None or sha256 is not None or expected_files is not None
    ):
        raise ValueError('从当前组件源码另存时，请单独提供 job.json 和新输出目录。')
    kit = kit_origin
    if starter == 'kit':
        from miliastra.client.starter_kits import expand
        if expected_files is not None or (spec is None) != (sha256 is None):
            raise ValueError('模板仅用于新建。续改请使用生成工程返回的 components 修订参数。')
        if spec is not None:
            if not isinstance(game, dict) or 'kit' in game:
                raise ValueError('请只指定一个模板来源。')
            raw = Path(spec).read_bytes()
            if sha(raw) != sha256:
                raise ValueError('Starter Kit 文件与提供的 SHA-256 不匹配。')
            template = json.loads(raw)
            if not isinstance(template, dict):
                raise ValueError('模板文件需要完整的 Starter Kit 对象。')
            game = {**game, 'kit': template}
            spec = sha256 = None
        game, kit = expand(game)
        starter = 'components'
    component_project = starter == 'components'
    fields = ('id', 'lua', 'templates', 'case', 'regressions', 'render_checks', 'canvas')
    keys(game, fields + (('components', 'edits', 'base_script_sha256', 'wiring', 'additional_regressions')
                         if component_project else ()))
    source = 'board.lua' if starter == 'board' else 'game.lua'
    names = (source, 'level.json', 'play.json', 'job.json')
    entry = 'compiled.lua' if component_project else source
    if component_project:
        names += (entry,)
    previous = None
    job = dict(PROJECT_JOB)
    contents = {}
    if from_source is not None:
        contents, level, play, _ = _client_project(Path(from_source), source_only=True)
    elif spec is not None:
        path = Path(spec)
        if path.name != 'job.json' or not isinstance(expected_files, dict) or set(expected_files) != set(names) or sha256 != expected_files['job.json']:
            raise ValueError('请使用上一版返回的 revision_arguments 和完整的工程文件校验值。')
        if not game:
            raise ValueError('请在 game 中提供这次要修改的内容。')
        contents, level, play, previous = _client_project(path, expected_files)
    elif sha256 is not None or expected_files is not None:
        raise ValueError('修订需要提供原工程的 job.json 路径和校验值。')
    elif starter == 'board':
        contents, level, play, _ = _client_project(PLUGIN / 'samples/creator-demos/board/job.json')

    case, canvas, checks = client_entry(game, play if contents else None)
    if contents:
        if 'id' in game and game['id'] != level['id']:
            raise ValueError('修订时保留原玩法 id；新玩法请另行创建工程。')
    else:
        mapping = game['id'] + '.lua'
        level = {'schema': SCHEMA, 'id': game['id'], 'root_script': mapping,
                 'scripts': [{'name': mapping, 'source': entry, 'templates_as': 'TEMPLATES'}]}
        play = {}
    if 'lua' in game:
        contents[source] = game['lua'].encode('utf-8')
    if 'templates' in game:
        level['templates'] = game['templates']
    details = {}
    if kit:
        details['kit'] = kit
    if component_project:
        from miliastra.client.components import behaviors, binding_changes, compile_components, parameter_changes, revise
        from miliastra.client.interfaces import wiring_report
        from miliastra.client.check import check
        original = json.loads(contents['job.json'])['components'] if contents.get('job.json') else None
        if 'base_script_sha256' in game and (
            not previous or not game.keys() & {'edits', 'additional_regressions'}
            or game['base_script_sha256'] != sha(contents[entry])
        ):
            raise ValueError('参数修改或追加用例与这版组件脚本不匹配，请选择导出修改时使用的工程。')
        if 'additional_regressions' in game:
            from miliastra.client.regressions import add_regressions
            if not previous or 'regressions' in game:
                raise ValueError('追加回归用例需要在原工程上续改，不能同时替换全部用例。')
            game = {**game, 'regressions': add_regressions(play.get('regressions', {}), game['additional_regressions'])}
        # The three-way upgrade already merged all wiring, including deliberate removals.
        job['components'] = revise(None if kit_origin is not None else original, game)
        if kit:
            job['components']['kit_origin'] = {k: kit[k] for k in ('type', 'title', 'sha256', 'editor_checks')}
        elif 'kit_origin' in job['components']:
            details['kit'] = {**job['components']['kit_origin'], 'editor': 'not_checked', 'host': 'not_checked'}
        contents[entry], resolved = compile_components(job['components'], contents[source])
        syntax = check(contents[entry], 'lua')
        if syntax['checks']['syntax'] == 'failed':
            raise ValueError('生成的 Lua 语法错误。' + str(syntax['scripts'][0]['diagnostics']))
        details['instances'] = resolved['instances']
        details['wiring'] = wiring_report(resolved['instances'], resolved.get('wiring', {}))
        if previous:
            before, after = previous['instances'], resolved['instances']
            details['parameter_changes'] = parameter_changes(before, after)
            details['binding_changes'] = binding_changes(before, after)
            details['member_changes'] = [item for item in parameter_changes(behaviors(before), behaviors(after))
                                         if '/' in item['instance']]
    if 'regressions' in game or 'regressions' in play:
        from miliastra.client.regressions import resolve_regressions
        suite = game.get('regressions', play.get('regressions'))
        resolve_regressions(suite, resolved if component_project else None)
        details['regression_cases'] = list(suite)
    with output_directory(out) as stage:
        (stage / source).write_bytes(contents[source])
        if component_project:
            (stage / entry).write_bytes(contents[entry])
        # Compile the declared primitives and select the root actually allocated for this level.
        _, bindings = compile_spec(level, stage)
        mapping = level['root_script']
        root = bindings['root_guid']
        preview = play or {'schema': 2, 'gil': {'source': '@level', 'sha256': '@level', 'root_guid': root,
                     'canvas': 'pc-16-9'},
                   'scripts': [{'source': '@level', 'sha256': '@level', 'mapping': mapping,
                                'control_guid': root, 'path': mapping.removesuffix('.lua')}],
                   'render': True}
        if preview['gil']['root_guid'] != root:
            raise ValueError('原回放的挂载根与生成器实际根不同，请先核对原回放配置。')
        if 'templates' in game or from_source is not None:
            preview['gil']['template_names'] = [item['name'] for item in level['templates']]
        preview['gil']['canvas'] = canvas
        preview['case'] = case
        if 'regressions' in game:
            preview['regressions'] = game['regressions']
        if checks:
            preview['render_checks'] = checks
        else:
            preview.pop('render_checks', None)
        for name, value in (('level.json', level), ('play.json', preview), ('job.json', job)):
            # Match the JSON used by component hashes and compiled.lua, including 1 vs 1.0.
            if name not in contents or canonical(json.loads(contents[name])) != canonical(value):
                contents[name] = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')
            (stage / name).write_bytes(contents[name])
    files = {name: sha(contents[name]) for name in names}
    directory = Path(destination or out).resolve()
    return {
        'status': 'passed', 'starter': starter, 'project_directory': str(directory),
        'editable_files': files, **details,
        'revision_arguments': {'starter': starter, 'spec': str(directory / 'job.json'),
                               'sha256': files['job.json'], 'expected_files': files},
        'produce_arguments': {'spec': str(directory / 'job.json'), 'sha256': files['job.json'],
                              'output': str(directory / 'first')},
    }


def positive(v):
    if type(v) not in (int, float) or not math.isfinite(v) or v <= 0:
        raise ValueError('Expected finite positive value')


def input_path(value, base):
    if not isinstance(value, str) or not value:
        raise ValueError('Expected input path')
    p = (base / value).resolve()
    return p


def animation(spec, base):
    keys(spec, ('frames', 'max_controls'), ('frames',))
    if not isinstance(spec['frames'], list) or not spec['frames']:
        raise ValueError('Animation requires frames')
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
            raise ValueError('Invalid anchor')
        path = input_path(frame['asset'], base)
        asset = load(path)
        if asset.get('schema') != 1 or asset.get('generator') not in ASSET_GENERATORS:
            raise ValueError('Expected native asset.json')
        size = asset.get('grid_size')
        if (
            not isinstance(size, list)
            or len(size) != 2
            or any(type(v) != int or v < 1 for v in size)
        ):
            raise ValueError('Invalid frame grid')
        current = asset.get('target')
        if current not in ('rectangles', 'text') or target not in (None, current):
            raise ValueError('Mixed animation formats')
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
                raise ValueError('Invalid frame palette')
            items = data['rects']
            if not isinstance(items, list):
                raise ValueError('rects must be a list')
            for item in items:
                if (
                    not isinstance(item, list)
                    or len(item) != 5
                    or any(type(v) != int for v in item)
                ):
                    raise ValueError('Invalid rectangle')
                x, y, w, h, c = item
                if (
                    min(x, y) < 0
                    or min(w, h) < 1
                    or x + w > size[0]
                    or y + h > size[1]
                    or not 1 <= c <= len(palette)
                ):
                    raise ValueError('Rectangle outside frame or palette')
        else:
            keys(data, ('tiles',), ('tiles',))
            items = data['tiles']
            if not isinstance(items, list):
                raise ValueError('tiles must be a list')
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
                    raise ValueError('Invalid text tile')
        if not isinstance(items, list) or (
            type(asset.get('controls')) != int or asset.get('controls') != len(items)
        ):
            raise ValueError('Invalid frame control count')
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
            raise ValueError('Animation pool exceeds budget')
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
        raise ValueError('No production stages')
    if 'protocol_native' in job and (type(job['protocol_native']) != bool or 'protocol' not in job):
        raise ValueError('protocol_native requires boolean and protocol')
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
                raise ValueError('Empty client source')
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
                raise ValueError('assets must be a list')
            for item in job['assets']:
                keys(item, ('name', 'source', 'options'), ('name', 'source'))
                name = item['name']
                if (
                    not isinstance(name, str)
                    or not re.fullmatch(r'[A-Za-z0-9_-]+', name)
                    or name in generated_assets
                ):
                    raise ValueError('Invalid/duplicate asset name')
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
                        raise ValueError('Unknown generated asset: ' + key)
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
                graph_spec['include_sections'] = list(
                    dict.fromkeys(graph_spec.get('include_sections', ['graphs']) + ['signals'])
                )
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
                raise ValueError('Missing Lua mapping')
            if 'use_graph_output' in g and type(g['use_graph_output']) != bool:
                raise ValueError('Invalid graph output selection')
            if g.get('use_graph_output'):
                if 'base' in g or 'graphs' not in job:
                    raise ValueError('Ambiguous or missing graph GIL input')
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
        try:
            from lupa.lua53 import LuaRuntime
        except ImportError:
            state('client_syntax', 'not_checked', 'Lua 5.3 interpreter unavailable')
        else:
            runtime = LuaRuntime(register_eval=False, register_builtins=False)
            check = runtime.eval('function(s) local f,e=load(s);return f~=nil,e end')
            state('client_syntax', 'not_checked', 'in_progress')
            checked = []
            for f in stage.rglob('*.lua'):
                if 'graphs' in f.relative_to(stage).parts:
                    continue
                ok, error = check(f.read_text(encoding='utf-8-sig'))
                if not ok:
                    raise ValueError('Lua syntax: ' + str(f.relative_to(stage)) + ': ' + str(error))
                checked.append(f.relative_to(stage).as_posix())
            state('client_syntax', 'passed', files=checked)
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
        os.rename(stage, out)
    return report


def produce_summary(report):
    if report.get('kind') in ('miliastra-game-update', 'miliastra-game-read'):
        return report
    files = report.get('files', report.get('files_sha256', {}))
    selected = ['level.gil', 'bindings.json', 'scene/scene.gia', 'whitebox/whitebox.gia', 'beyond/preview.png']
    selected.extend(name for name in files if name.startswith('fitted-assets/')
                    and name.endswith(('/mounted.lua', '/catalog.json')))
    inputs = report.get('inputs', report.get('source_sha256', {}))
    spec = report.get('specification')
    checks = {name: {k: row[k] for k in ('status', 'layer', 'report', 'scope', 'cases') if k in row}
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
        'checks': checks,
        'diagnostics': [],
    }


class ProductionError(ValueError):
    def __init__(self, message, evidence, diagnostics=None):
        super().__init__(message)
        self.production_evidence = evidence
        if diagnostics is not None:
            self.diagnostics = diagnostics


def produce(spec_path: str | Path, out: str | Path, next_output: bool = False) -> dict[str, Any]:
    """Produce a job. Public schema 1 jobs are deprecated, with removal planned for V2.0.0."""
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

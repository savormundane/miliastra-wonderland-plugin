"""Schema-2 executable production with final auditing and source-bound evidence."""

from pathlib import Path
import json
import re
import shutil
from typing import Any
from authoring_io import (
    PLUGIN,
    DiagnosticError,
    ProductionInputs,
    canonical,
    finish,
    inventory,
    output_directory,
    read_json,
    require_active_baseline,
    resolve,
    schema,
    sha,
    sha_file,
    write_json,
)


def produce(
    path: str | Path,
    out: str | Path,
    evidence: dict[str, Any] | None = None,
    *,
    job: dict[str, Any] | None = None,
    job_digest: str | None = None,
) -> dict[str, Any]:
    from types import SimpleNamespace

    from miliastra.production import prepare, client, scene, native, logic, checks, deliver

    ctx = SimpleNamespace(path=path, out=out, evidence=evidence, job=job, job_digest=job_digest)
    from production_core import build_stages
    ctx.build_stages = build_stages
    from miliastra.native.bindings import Bindings, bindings_for_gil, read_bindings
    ctx.Bindings = Bindings; ctx.bindings_for_gil = bindings_for_gil; ctx.read_bindings = read_bindings

    ctx.path = Path(ctx.path).resolve()
    ctx.base = ctx.path.parent
    if ctx.job is None:
        ctx.job_bytes = ctx.path.read_bytes()
        ctx.job = json.loads(ctx.job_bytes.decode('utf-8-sig'))
        ctx.job_digest = sha(ctx.job_bytes)
    if 'portable' in ctx.job:
        from portable_delivery import produce as produce_portable
        ctx.produce_portable = produce_portable

        return ctx.produce_portable(
            ctx.path, ctx.out, {} if ctx.evidence is None else ctx.evidence, job=ctx.job, job_digest=ctx.job_digest
        )
    schema(
        ctx.job,
        (
            'schema',
            'client',
            'components',
            'client_check',
            'level',
            'storage',
            'native',
            'assets',
            'protocol',
            'protocol_native',
            'animation',
            'graphs',
            'gil',
            'simulation',
            'experiment',
            'platform',
            'project',
            'ui',
            'resources',
            'beyond',
            'scene',
        ),
        ('schema',),
    )
    if len(ctx.job) == 1:
        raise ValueError('制作配置里没有任何阶段')
    ctx.evidence = {} if ctx.evidence is None else ctx.evidence
    ctx.inputs = ProductionInputs({str(ctx.path): ctx.job_digest})
    ctx.component_map = None
    if 'components' in ctx.job:
        from production_core import component_project
        ctx.component_project = component_project

        ctx.contents, ctx._, ctx.component_map = ctx.component_project(ctx.path)
        for ctx.name, ctx.content in ctx.contents.items():
            ctx.inputs.bind(ctx.base / ctx.name, sha(ctx.content), 'components')
    ctx.stages = []
    ctx.executions = []
    ctx.previous_outputs = {}
    ctx.previous_inputs = set()
    ctx.inventory_cache = {}

    def track(p):
        return ctx.inputs.track(p, 'production')
    ctx.track = track

    def read_input(p, phase):
        data = p.read_bytes()
        ctx.inputs.bind(p, sha(data), phase)
        return data
    ctx.read_input = read_input

    def state(name):
        ident = str(len(ctx.stages)) + ':' + name
        current = inventory(ctx.stage, cache=ctx.inventory_cache)
        outputs = {
            file: digest for file, digest in current.items() if ctx.previous_outputs.get(file) != digest
        }
        ctx.executions.append(
            {
                'id': ident,
                'name': name,
                'depends_on': [ctx.executions[-1]['id']] if ctx.executions else [],
                'inputs_added': sorted(ctx.inputs.keys() - ctx.previous_inputs),
                'outputs': outputs,
                'outputs_scope': 'changed',
                'removed_outputs': sorted(ctx.previous_outputs.keys() - current.keys()),
                'status': 'passed',
            }
        )
        ctx.previous_inputs.update(ctx.inputs)
        ctx.previous_outputs = current
        ctx.stages.append(name)
        ctx.evidence[name] = {'status': 'passed', 'layer': 'static'}
    ctx.state = state

    # Resolve external inputs and required executors before generating anything.
    from capabilities import doctor
    ctx.doctor = doctor

    ctx.environment = ctx.doctor()
    if (
        any(k in ctx.job for k in ('level', 'native', 'graphs', 'gil', 'storage'))
        and not ctx.environment['node']
    ):
        raise ValueError('原生制作需要 Node.js')
    if 'graphs' in ctx.job or 'storage' in ctx.job:
        if not ctx.environment['python_supported'] or not ctx.environment['ayaya']:
            raise ValueError('随包后端需要受支持的 Python 和 Ayaya 源码')
    if 'experiment' in ctx.job and not ctx.environment['lua53']:
        raise ValueError('配置里的实验需要 lupa.lua53')
    if ctx.job.get('assets') and not ctx.environment['pillow']:
        raise ValueError('生成素材需要 Pillow')
    ctx.platform_report = None
    ctx.platform_configuration = None
    ctx.client_contract = None
    ctx.ui_spec = None
    ctx.scene_path = None
    ctx.whitebox = None
    ctx.final_patch = None
    ctx.storage_server = False
    if 'scene' in ctx.job:
        ctx.scene_job = ctx.job['scene']
        schema(ctx.scene_job, ('spec', 'whitebox', 'into_level'))
        if type(ctx.scene_job.get('into_level', True)) is not bool:
            raise ValueError('scene.into_level 须是 true 或 false')
        if not ctx.scene_job:
            raise ValueError('scene 阶段需要布局或白盒导出')
        if 'spec' in ctx.scene_job:
            ctx.scene_path = ctx.track(resolve(ctx.base, ctx.scene_job['spec']))
            ctx.scene_models = read_json(ctx.scene_path).get('models')
            if isinstance(ctx.scene_models, str):
                ctx.track(resolve(ctx.scene_path.parent, ctx.scene_models))
            ctx.scene_builder = read_json(ctx.scene_path).get('builder')
            if isinstance(ctx.scene_builder, str):
                ctx.track(resolve(ctx.scene_path.parent, ctx.scene_builder))
        if 'whitebox' in ctx.scene_job:
            ctx.whitebox = ctx.scene_job['whitebox']
            schema(ctx.whitebox, ('source', 'template_id'), ('source', 'template_id'))
            if ctx.whitebox['source'] != '@level':
                ctx.track(resolve(ctx.base, ctx.whitebox['source']))
    ctx.resource_check = None
    if 'resources' in ctx.job:
        from resource_catalogue import check as check_resources
        ctx.check_resources = check_resources
        from platform_profiles import CATALOGUE
        ctx.CATALOGUE = CATALOGUE

        schema(ctx.job['resources'], ('spec',), ('spec',))
        ctx.resource_check = ctx.check_resources(ctx.track(resolve(ctx.base, ctx.job['resources']['spec'])))
        ctx.track(ctx.CATALOGUE)
        ctx.inputs.merge(ctx.resource_check['inputs'], 'resources')
        if ctx.resource_check['status'] != 'passed':
            raise ValueError(
                'Resource contract incomplete: '
                + canonical(ctx.resource_check['errors'] + ctx.resource_check['unresolved'])
            )
    if 'ui' in ctx.job:
        schema(ctx.job['ui'], ('spec',), ('spec',))
        ctx.ui_spec = read_json(ctx.track(resolve(ctx.base, ctx.job['ui']['spec'])))
    if 'client_check' in ctx.job:
        from miliastra.client.api import PARSER, PARSER_FILES
        ctx.PARSER = PARSER; ctx.PARSER_FILES = PARSER_FILES
        from knowledge import REGISTRY, sources
        ctx.REGISTRY = REGISTRY; ctx.sources = sources

        schema(ctx.job['client_check'], ('spec',), ('spec',))
        ctx.client_contract = read_json(ctx.track(resolve(ctx.base, ctx.job['client_check']['spec'])))
        ctx.track(ctx.REGISTRY)
        ctx.track(PLUGIN / ctx.sources()['client_api']['path'])
        ctx.track(ctx.PARSER / 'SOURCE.json')
        ctx.track(PLUGIN / 'scripts/client_ast.cjs')
        for ctx.name in ctx.PARSER_FILES:
            ctx.track(ctx.PARSER / ctx.name)
        if not ctx.environment['node']:
            raise ValueError('客户端接口检查需要 Node.js')
    if ctx.resource_check is not None and ctx.resource_check['check_client'] and ctx.client_contract is None:
        raise ValueError('客户端资源交叉检查需要 client_check 约定')
    if 'project' in ctx.job:
        schema(ctx.job['project'], ('spec',), ('spec',))
        ctx.track(resolve(ctx.base, ctx.job['project']['spec']))
    if 'platform' in ctx.job:
        from platform_profiles import check, CATALOGUE
        ctx.check = check; ctx.CATALOGUE = CATALOGUE

        schema(ctx.job['platform'], ('spec',), ('spec',))
        ctx.config = ctx.track(resolve(ctx.base, ctx.job['platform']['spec']))
        ctx.platform_configuration = read_json(ctx.config)
        ctx.platform_report = ctx.check(ctx.platform_configuration)
        ctx.track(ctx.CATALOGUE)
        for ctx.source in ctx.platform_report['sources'].values():
            ctx.track(PLUGIN / ctx.source['path'])
        if ctx.platform_report['status'] != 'passed':
            ctx.evidence['platform_configuration'] = {
                'status': ctx.platform_report['status'],
                'layer': 'static',
                'scope': 'declared_configuration',
                'report': ctx.platform_report,
            }
            ctx.blockers = [row for row in ctx.platform_report['checks'] if row['status'] != 'passed']
            ctx.first = next((row for row in ctx.blockers if row['status'] == 'failed'), ctx.blockers[0] if ctx.blockers else None)
            ctx.message = '请提供要检查的平台对象。'
            if ctx.first:
                ctx.message = ctx.first.get('message') or f"请核对对象 {ctx.first['object']} 的 {ctx.first['rule']} 配置。"
            ctx.source_ids = {ident for row in ctx.blockers for ident in row['source_ids']}
            raise DiagnosticError(
                'platform.configuration_incomplete', ctx.message, phase='platform_configuration',
                detail='Platform configuration acceptance incomplete', checks=ctx.blockers,
                sources={ident: row for ident, row in ctx.platform_report['sources'].items() if ident in ctx.source_ids},
            )
    if 'client' in ctx.job:
        ctx.c = ctx.job['client']
        if 'assembly' in ctx.c:
            from miliastra.client.assembly import assemble
            ctx.assemble = assemble

            ctx.cp = ctx.track(resolve(ctx.base, ctx.c['assembly']))
            ctx._, ctx.mapping = ctx.assemble(read_json(ctx.cp), ctx.cp.parent)
            ctx.inputs.merge(ctx.mapping['inputs'], 'client_assembly')
        elif 'source' in ctx.c:
            ctx.track(resolve(ctx.base, ctx.c['source']))
    if 'level' in ctx.job:
        ctx.lp = ctx.track(resolve(ctx.base, ctx.job['level']['spec']))
        ctx.level = read_json(ctx.lp)
        for ctx.item in ctx.level.get('scripts', []):
            if 'source' in ctx.item:
                ctx.track(resolve(ctx.lp.parent, ctx.item['source']))
    if 'native' in ctx.job:
        from miliastra.native.changes import operation_sources
        ctx.operation_sources = operation_sources

        ctx.native = ctx.job['native']
        schema(ctx.native, ('base', 'spec', 'plan', 'after_graphs'), ())
        if ('spec' in ctx.native) == ('plan' in ctx.native):
            raise ValueError('native 阶段写 spec 或 plan，二选一')
        if 'base' in ctx.native:
            ctx.track(resolve(ctx.base, ctx.native['base']))
        elif 'level' not in ctx.job or 'plan' in ctx.native:
            # Without an existing baseline the spec edits the level this run creates.
            raise ValueError('native 阶段需要 base，除非 level 阶段先生成关卡（只适用于 spec）')
        ctx.np = ctx.track(resolve(ctx.base, ctx.native.get('spec', ctx.native.get('plan'))))
        ctx.patch = read_json(ctx.np)
        if ctx.patch.get('schema') != 2:
            raise ValueError('原生改动配置或计划须是 schema 2')
        if 'plan' in ctx.native:
            for ctx.item in ctx.patch['inputs'].values():
                ctx.track(resolve(ctx.np.parent, ctx.item['source']))
        else:
            for ctx.op in ctx.patch['operations']:
                for ctx.field in ctx.operation_sources(ctx.op):
                    if ctx.field == 'source' and ctx.op[ctx.field] == '@scene':
                        if ctx.scene_path is None or ctx.op['op'] != 'place_static_scene':
                            raise ValueError('@scene 需要 scene 阶段和 place_static_scene 操作')
                    elif ctx.field == 'source' and isinstance(ctx.op[ctx.field], str) and ctx.op[ctx.field].startswith('@asset:'):
                        if ctx.op['op'] != 'bind_client_lua' or 'fit_catalog' in ctx.op:
                            raise ValueError('@asset: 需要 bind_client_lua 和拟合生成的素材目录')
                    else:
                        ctx.track(resolve(ctx.np.parent, ctx.op[ctx.field]))
        if 'after_graphs' in ctx.native:
            if 'graphs' not in ctx.job and 'storage' not in ctx.job:
                raise ValueError('native.after_graphs 需要先编译节点图')
            ctx.fp = ctx.track(resolve(ctx.base, ctx.native['after_graphs']))
            ctx.final_patch = (ctx.fp, read_json(ctx.fp))
            if ctx.final_patch[1].get('base_sha256') != '@level':
                raise ValueError('native.after_graphs 的基底须是 @level')
            for ctx.op in ctx.final_patch[1]['operations']:
                for ctx.field in ctx.operation_sources(ctx.op):
                    ctx.track(resolve(ctx.fp.parent, ctx.op[ctx.field]))
    if 'storage' in ctx.job:
        from miliastra.storage import validate
        ctx.validate = validate

        ctx.storage = ctx.job['storage']
        schema(ctx.storage, ('spec', 'base', 'transport', 'host_section'), ('spec',))
        ctx.mode = ctx.storage.get('transport', 'client')
        if ctx.mode not in ('client', 'server'):
            raise ValueError('存档传输须是 client 或 server')
        ctx.storage_server = ctx.mode == 'server'
        if type(ctx.storage.get('host_section', 5)) is not int or ctx.storage.get(
            'host_section', 5
        ) not in (4, 5):
            raise ValueError('存档宿主的段须是 4（元件）或 5（实体）')
        if ctx.storage_server and ctx.storage.get('host_section') != 4:
            raise ValueError(
                'Server storage mounts one copy per player. Use host_section: 4 and a player template ID'
            )
        ctx.sp = ctx.track(resolve(ctx.base, ctx.storage['spec']))
        ctx.validate(read_json(ctx.sp))
        if ctx.storage.get('base'):
            ctx.track(resolve(ctx.base, ctx.storage['base']))
    for ctx.item in ctx.job.get('assets', []):
        ctx.track(resolve(ctx.base, ctx.item['source']))
        if 'spec' in ctx.item:
            ctx.track(resolve(ctx.base, ctx.item['spec']))
    if 'protocol' in ctx.job:
        from protocol_types import validate_protocol
        ctx.validate_protocol = validate_protocol

        ctx.validate_protocol(ctx.job['protocol'])
        if ctx.client_contract is not None:
            if 'protocol' in ctx.client_contract and ctx.client_contract['protocol'] != ctx.job['protocol']:
                raise ValueError('客户端协议和制作配置里的协议不一致')
            ctx.client_contract = {**ctx.client_contract, 'protocol': ctx.job['protocol']}
    if 'graphs' in ctx.job:
        schema(ctx.job['graphs'], ('spec', 'include_sources'), ('spec',))
        if type(ctx.job['graphs'].get('include_sources', False)) is not bool:
            raise ValueError('include_sources 须是 true 或 false')
        ctx.gp = ctx.track(resolve(ctx.base, ctx.job['graphs']['spec']))
        ctx.graph = read_json(ctx.gp)
        if ctx.graph.get('schema') not in (1, 2):
            raise ValueError('不认识的节点图配置版本')
        for ctx.item in ctx.graph['graphs']:
            ctx.track(resolve(ctx.gp.parent, ctx.item['source']))
        if ctx.graph.get('base_gil'):
            ctx.track(resolve(ctx.gp.parent, ctx.graph['base_gil']))
        if ctx.graph.get('bindings'):
            ctx.track(resolve(ctx.gp.parent, ctx.graph['bindings']))
        if ctx.graph.get('project_resources'):
            for ctx.p in resolve(ctx.gp.parent, ctx.graph['project_resources']).rglob('*'):
                if ctx.p.is_file():
                    ctx.track(ctx.p)
    for ctx.frame in ctx.job.get('animation', {}).get('frames', []):
        if not ctx.frame['asset'].startswith('@asset:'):
            ctx.track(resolve(ctx.base, ctx.frame['asset']))
    for ctx.name in ('base', 'source'):
        if ctx.name in ctx.job.get('gil', {}):
            ctx.track(resolve(ctx.base, ctx.job['gil'][ctx.name]))
    if 'simulation' in ctx.job:
        ctx.sp = ctx.track(resolve(ctx.base, ctx.job['simulation']['spec']))
        ctx.scene = read_json(ctx.sp)
        if ctx.scene.get('schema') != 2:
            raise ValueError('联合模拟须是 schema 2')
        if ctx.scene['clients'] and not ctx.environment['lua53']:
            raise ValueError('配置里的 Lua 模拟需要 lupa.lua53')
        for ctx.item in ctx.scene['clients'] + ([ctx.scene['server']] if ctx.scene.get('server') else []):
            if ctx.item['source'] != '@level':
                ctx.track(resolve(ctx.sp.parent, ctx.item['source']))
    if 'experiment' in ctx.job:
        ctx.ep = ctx.track(resolve(ctx.base, ctx.job['experiment']['spec']))
        ctx.experiment = read_json(ctx.ep)
        if ctx.experiment.get('schema') != 2:
            raise ValueError('不认识的实验配置版本')
        ctx.track(resolve(ctx.ep.parent, ctx.experiment['source']))
    if not ctx.environment['lua53']:
        from level_authoring import script_records
        ctx.script_records = script_records

        ctx.lua_inputs = any(
            Path(p).suffix.lower() == '.lua'
            or Path(p).suffix.lower() == '.gil'
            and ctx.script_records(Path(p).read_bytes())
            for p in ctx.inputs
        )
        if (
            ctx.lua_inputs
            or ('storage' in ctx.job and not ctx.storage_server)
            or any(k in ctx.job for k in ('client', 'assets', 'animation', 'protocol'))
        ):
            raise ValueError('最终 Lua 编译需要 lupa.lua53')
    for ctx.p in (PLUGIN / 'scripts').glob('*'):
        if ctx.p.is_file():
            ctx.track(ctx.p)
    if 'graphs' in ctx.job or 'storage' in ctx.job:
        for ctx.p in (PLUGIN / 'vendor/ayaya').rglob('*'):
            if ctx.p.is_file() and '__pycache__' not in ctx.p.parts and ctx.p.suffix not in ('.pyc', '.pyo'):
                ctx.track(ctx.p)
    with output_directory(ctx.out) as ctx.stage:
        prepare.run(ctx)
        client.run(ctx)
        scene.run(ctx)
        native.run(ctx)
        logic.run(ctx)
        checks.run(ctx)
        deliver.run(ctx)
    return ctx.report

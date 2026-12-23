"""检查：工程引用、白盒导出、最终 Lua 和资源检查、模拟、实验和超限场景。"""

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


def run(ctx):
    if (ctx.stage / 'level.gil').exists():
        if 'client' in ctx.job and 'gil' not in ctx.job:
            raise ValueError('把客户端写进关卡需要明确写 gil.mapping')
        if ctx.job.get('protocol_native') and ctx.job.get('protocol', {}).get('schema') == 2:
            from miliastra.client.signal_binding import bind_replies
            ctx.bind_replies = bind_replies

            ctx.outgoing = [
                s for s in ctx.job['protocol']['signals'] if s['direction'] == 'server_to_client'
            ]
            if ctx.outgoing:
                ctx.raw, ctx.bound = ctx.bind_replies(
                    (ctx.stage / 'level.gil').read_bytes(),
                    [s['name'] for s in ctx.outgoing],
                    {s['name']: s.get('target', 'signal_source') for s in ctx.outgoing},
                )
                (ctx.stage / 'level.gil').write_bytes(ctx.raw)
                write_json(ctx.stage / 'protocol-client-targets.json', ctx.bound)
        if ctx.job.get('protocol_native'):
            from protocol_codegen import check_gil
            ctx.check_gil = check_gil

            ctx.evidence['protocol_native'] = ctx.check_gil(
                ctx.stage / 'level.gil', read_json(ctx.stage / 'resources/protocol-native/wire.json')
            )
        if ctx.storage_spec is not None:
            ctx.s = ctx.storage_spec
            ctx.raw = (ctx.stage / 'level.gil').read_bytes()
            if not ctx.storage_server:
                from miliastra.client.signal_binding import bind_replies
                ctx.bind_replies = bind_replies

                ctx.prefix = ctx.s['name'] + ('_v3_' if ctx.s['schema'] == 3 else '_')
                ctx.replies = [
                    ctx.prefix + kind + '_' + str(i) + '_reply'
                    for i in range(1, ctx.s['slots'] + 1)
                    for kind in (
                        ('read', 'open', 'write') if ctx.s['schema'] == 3 else ('read', 'write')
                    )
                ]
                ctx.replies += [
                    ctx.s['name'] + '_achievement_' + str(a['id']) + '_reply'
                    for a in ctx.s.get('achievements', [])
                ]
                ctx.raw, ctx.bound = ctx.bind_replies(ctx.raw, ctx.replies)
                write_json(ctx.stage / 'client-replies.json', ctx.bound)
            from miliastra.native.core import apply, model
            ctx.apply = apply; ctx.model = model

            ctx.graphs = [g for g in ctx.model(ctx.raw)['graphs'] if g['name'] == ctx.s['name']]
            if len(ctx.graphs) != 1:
                raise ValueError('没有找到生成的存档节点图')
            ctx.section = ctx.job['storage'].get('host_section', 5)
            ctx.patch = {
                'schema': 2,
                'base_sha256': sha(ctx.raw),
                'allowed_top_level_fields': [ctx.section, 6],
                'operations': [
                    {
                        'op': 'mount',
                        'section': ctx.section,
                        'entity_id': ctx.storage_host,
                        'graph_id': ctx.graphs[0]['id'],
                    }
                ],
            }
            ctx.raw, ctx.mounted = ctx.apply(ctx.raw, ctx.patch, ctx.stage)
            (ctx.stage / 'level.gil').write_bytes(ctx.raw)
            write_json(ctx.stage / 'storage-mount.json', ctx.mounted)
            ctx.evidence['mounts'] = {
                'status': 'passed',
                'report': 'storage-mount.json',
                'verified_generated_graphs': 1,
                'transport': 'server' if ctx.storage_server else 'client',
            }
        if ctx.final_patch is not None:
            from miliastra.native.changes import difference
            ctx.difference = difference
            from miliastra.native.core import apply
            ctx.apply = apply

            ctx.fp, ctx.patch = ctx.final_patch
            ctx.baseline = (ctx.stage / 'level.gil').read_bytes()
            ctx.bound = {**ctx.patch, 'base_sha256': sha(ctx.baseline)}
            ctx.raw, ctx.report = ctx.apply(ctx.baseline, ctx.bound, ctx.fp.parent, bindings=ctx.bindings)
            ctx.bindings.merge(ctx.report.get('bindings', {}).get('bindings', {}))
            ctx.layout_keys.update(ctx.report.get('layout_bindings', {}).get('bindings', {}))
            for ctx.operation in ctx.report['operations']:
                for ctx.relative, ctx.digest in ctx.operation.get('platform_sources', {}).items():
                    ctx.inputs.bind(PLUGIN / ctx.relative, ctx.digest, 'native_after_graphs')
            (ctx.stage / 'level.gil').write_bytes(ctx.raw)
            write_json(ctx.stage / 'native-final-report.json', ctx.report)
            write_json(
                ctx.stage / 'native-final-diff.json',
                ctx.difference(ctx.baseline, ctx.raw, ctx.bound['allowed_top_level_fields']),
            )
            ctx.state('native_after_graphs')
        from miliastra.native.core import audit
        ctx.audit = audit

        ctx.result = ctx.audit((ctx.stage / 'level.gil').read_bytes())
        write_json(ctx.stage / 'native-audit.json', ctx.result)
        if ctx.result['status'] != 'passed':
            from project_index import write_audit_error
            ctx.write_audit_error = write_audit_error

            raise ctx.write_audit_error(
                ctx.result, 'result', 'Final native audit failed', code='native.result_audit_failed'
            )
        ctx.state('native_audit')
        if ctx.ui_spec is not None:
            from miliastra.native.ui import layout
            ctx.layout = layout

            ctx.final_ui = (ctx.stage / 'level.gil').read_bytes()
            ctx.compared, ctx.ui_report = ctx.layout(ctx.final_ui, {**ctx.ui_spec, 'base_sha256': sha(ctx.final_ui)})
            if ctx.compared != ctx.final_ui:
                raise ValueError('最终的原生界面和配置的布局不一致')
            write_json(ctx.stage / 'ui-report.json', ctx.ui_report)
            ctx.evidence['native_ui'].update(
                report='ui-report.json',
                scope=ctx.ui_report['scope'],
                parent_geometry_verified=False,
            )
        from level_authoring import inspect_bindings
        ctx.inspect_bindings = inspect_bindings

        write_json(
            ctx.stage / 'client-bindings.json', ctx.inspect_bindings((ctx.stage / 'level.gil').read_bytes())
        )
        if 'gil' in ctx.legacy:
            from joint_simulator import script_from_gil
            ctx.script_from_gil = script_from_gil

            ctx.g = ctx.legacy['gil']
            ctx.code, ctx._ = ctx.script_from_gil((ctx.stage / 'level.gil').read_bytes(), ctx.g['mapping'])
            ctx.expected = (
                Path(ctx.g.get('source', ctx.legacy.get('client', {}).get('source', '')))
                .read_bytes()
                .decode('utf-8-sig')
            )
            if ctx.code != ctx.expected:
                raise ValueError('关卡里的 Lua 和所选客户端源码不一致')
            (ctx.stage / 'client.lua').write_text(ctx.code, encoding='utf-8', newline='\n')
            if (ctx.stage / 'source-map.json').exists():
                ctx.source_map = read_json(ctx.stage / 'source-map.json')
                ctx.source_map.update(
                    embedded_source_sha256=sha(ctx.code.encode('utf-8')),
                    embedded_mapping=ctx.g['mapping'],
                )
                write_json(ctx.stage / 'source-map.json', ctx.source_map)
    if ctx.platform_configuration is not None and 'native_bindings' in ctx.platform_configuration:
        from platform_native import check as check_platform_native
        ctx.check_platform_native = check_platform_native

        if not (ctx.stage / 'level.gil').exists():
            raise ValueError('平台原生绑定需要最终的 GIL')
        ctx.native_platform = ctx.check_platform_native(
            (ctx.stage / 'level.gil').read_bytes(), ctx.platform_configuration
        )
        write_json(ctx.stage / 'platform-native-report.json', ctx.native_platform)
        if ctx.native_platform['status'] != 'passed':
            raise ValueError(
                'Final platform native binding incomplete: '
                + canonical(ctx.native_platform['checks'])
            )
        ctx.state('platform_native')
        ctx.evidence['platform_native'].update(
            layer='readback',
            scope=ctx.native_platform['scope'],
            report='platform-native-report.json',
            whole_artifact_verified=False,
        )
    if 'project' in ctx.job or (ctx.stage / 'level.gil').exists():
        from project_index import (
            build as index_native,
            inspect as inspect_project,
            write_audit_error,
        )
        ctx.index_native = index_native; ctx.inspect_project = inspect_project; ctx.write_audit_error = write_audit_error

        ctx.final = (ctx.stage / 'level.gil').read_bytes() if (ctx.stage / 'level.gil').exists() else None
        if 'project' in ctx.job and ctx.final is not None:
            ctx.project_spec = read_json(resolve(ctx.base, ctx.job['project']['spec']))
            if sum(a.get('source') == '@level' for a in ctx.project_spec.get('artifacts', [])) != 1:
                raise ValueError('工程检查需要恰好一个 @level 最终关卡')
        ctx.project_report = (
            ctx.inspect_project(resolve(ctx.base, ctx.job['project']['spec']), ctx.final)
            if 'project' in ctx.job
            else ctx.index_native(ctx.final)
        )
        ctx.inputs.merge(ctx.project_report.get('inputs', {}), 'project_references')
        write_json(ctx.stage / 'project-report.json', ctx.project_report)
        if ctx.project_report['status'] != 'passed':
            from miliastra.native.gameplay_index import require_gameplay
            ctx.require_gameplay = require_gameplay

            ctx.require_gameplay(ctx.project_report, 'project_references')
            raise ctx.write_audit_error(
                ctx.project_report,
                'project_references',
                'Final project reference check failed',
                code='native.result_reference_failed',
            )
        ctx.state('project_references')
        ctx.evidence['project_references'].update(
            scope=ctx.project_report['scope'],
            complete_reference_index=False,
            report='project-report.json',
        )
    if ctx.whitebox is not None:
        from scene_authoring import export_whitebox
        ctx.export_whitebox = export_whitebox

        ctx.whitebox_source = (
            ctx.stage / 'level.gil'
            if ctx.whitebox['source'] == '@level'
            else ctx.track(resolve(ctx.base, ctx.whitebox['source']))
        )
        if not ctx.whitebox_source.is_file():
            raise ValueError('白盒导出需要 @level 的最终 GIL 或源文件')
        if isinstance(ctx.whitebox['template_id'], dict) and ctx.whitebox['source'] != '@level':
            raise ValueError('白盒元件绑定需要 source 为 @level')
        ctx.template_id = ctx.bindings.reference(
            ctx.whitebox['template_id'], ('template',), phase='whitebox', field='template_id'
        )
        ctx.result = ctx.export_whitebox(ctx.whitebox_source, ctx.template_id, ctx.stage / 'whitebox')
        if ctx.whitebox['source'] != '@level':
            ctx.inputs.merge(ctx.result['inputs'], 'whitebox')
        ctx.state('whitebox_geometry')
        ctx.evidence['whitebox_geometry'].update(
            report='whitebox/manifest.json', parts=ctx.result['part_count']
        )
    # Inspect the final container after every native mutation and Lua writeback,
    # including mappings that were never materialized as loose .lua files.
    from miliastra.client.check import inspect as inspect_client
    ctx.inspect_client = inspect_client

    ctx.client_reports = []
    ctx.api_target = (
        ctx.stage / 'level.gil' if (ctx.stage / 'level.gil').exists() else ctx.stage / 'build/client.lua'
    )
    if ctx.client_contract is not None:
        if not ctx.api_target.exists():
            raise ValueError('接口约定检查需要最终 GIL 或客户端 Lua')
        write_json(ctx.stage / 'client-api-contract.json', ctx.client_contract)
    if (ctx.stage / 'level.gil').exists():
        ctx.source_map = (
            read_json(ctx.stage / 'source-map.json')
            if (ctx.stage / 'source-map.json').exists()
            else None
        )
        ctx.client_reports.append(
            {
                'artifact': 'level.gil',
                **ctx.inspect_client(
                    ctx.stage / 'level.gil', source_map=ctx.source_map, contract=ctx.client_contract
                ),
            }
        )
    for ctx.source in sorted(ctx.stage.rglob('*.lua')):
        if 'graphs' in ctx.source.relative_to(ctx.stage).parts:
            continue
        ctx.client_reports.append(
            {
                'artifact': ctx.source.relative_to(ctx.stage).as_posix(),
                **ctx.inspect_client(
                    ctx.source, contract=ctx.client_contract if ctx.source == ctx.api_target else None
                ),
            }
        )
    ctx.client_status = (
        'failed'
        if any(r['status'] == 'failed' for r in ctx.client_reports)
        else 'not_checked'
        if any(r['status'] == 'not_checked' for r in ctx.client_reports)
        else 'passed'
        if any(r['scripts'] for r in ctx.client_reports)
        else 'not_applicable'
    )
    ctx.api_status = next(
        (r['checks']['api'] for r in ctx.client_reports if 'contract_sha256' in r), 'not_checked'
    )
    ctx.client_report = {
        'schema': 2,
        'status': ctx.client_status,
        'layer': 'static',
        'artifacts': ctx.client_reports,
        'api': ctx.api_status,
        'references': 'not_checked',
        'editor': 'not_checked',
        'host': 'not_checked',
    }
    write_json(ctx.stage / 'client-check.json', ctx.client_report)
    ctx.state('client_check')
    ctx.evidence['client_check'].update(
        status=ctx.client_status, report='client-check.json', scope='final_embedded_and_loose_Lua'
    )
    ctx.executions[-1]['status'] = ctx.client_status
    ctx.syntax_status = (
        'failed'
        if any(r['checks']['syntax'] == 'failed' for r in ctx.client_reports)
        else 'passed'
        if any(r['scripts'] for r in ctx.client_reports)
        else 'not_applicable'
    )
    ctx.evidence['client_syntax'] = {
        'status': ctx.syntax_status,
        'layer': 'static',
        'report': 'client-check.json',
        'scope': 'final_embedded_and_loose_Lua',
    }
    ctx.evidence['client_api'] = {
        'status': ctx.api_status,
        'layer': 'static',
        'report': 'client-check.json',
        'scope': 'contract_bound_final_client',
    }
    if ctx.client_status in ('failed', 'not_checked'):
        raise ValueError('最终 Lua 检查没有通过：' + canonical(ctx.client_report))
    if (ctx.stage / 'level.gil').exists():
        # Every script in the level runs its OnInit and OnStart once, on any system, before delivery.
        from client_simulator import check_startup
        from level_authoring import inspect_bindings

        ctx.startup_mappings = list(dict.fromkeys(
            s['name'] for s in inspect_bindings((ctx.stage / 'level.gil').read_bytes())['scripts']))
        if ctx.startup_mappings and not ctx.doctor()['lua_runtime']:
            raise ValueError('检查客户端 Lua 的启动需要 Node 22 和随包的 Lua 运行时')
        ctx.startup_reports = [check_startup(ctx.stage / 'level.gil', mapping) for mapping in ctx.startup_mappings]
        for report in ctx.startup_reports:
            report['source'] = 'level.gil'
        if ctx.startup_reports:
            write_json(ctx.stage / 'client-startup.json', ctx.startup_reports)
            failed = [d for r in ctx.startup_reports if r['status'] != 'passed' for d in r['diagnostics']]
            if failed:
                raise ValueError('客户端 Lua 启动时出错：' + '；'.join(
                    f"{d.get('mapping')} 第 {d.get('line', '?')} 行：{d['message']}" for d in failed))
            ctx.evidence['client_startup'] = {'status': 'passed', 'layer': 'lua_model',
                                              'report': 'client-startup.json', 'scope': 'every_embedded_script'}
    if ctx.resource_check is not None and ctx.resource_check['check_client']:
        from resource_catalogue import check_client as check_client_resources
        ctx.check_client_resources = check_client_resources

        ctx.target_name = ctx.api_target.relative_to(ctx.stage).as_posix()
        ctx.target_report = next(r for r in ctx.client_reports if r['artifact'] == ctx.target_name)
        ctx.references = ctx.check_client_resources(ctx.target_report, ctx.resource_check)
        write_json(ctx.stage / 'client-resource-report.json', ctx.references)
        if ctx.references['status'] != 'passed':
            raise ValueError('最终客户端资源检查没有完成：' + canonical(ctx.references))
        ctx.state('client_resource_references')
        ctx.evidence['client_resource_references'].update(
            scope=ctx.references['scope'],
            report='client-resource-report.json',
            complete_reference_index=False,
        )
    ctx.final_gil_path = ctx.stage / 'level.gil'
    ctx.final_gil_sha256 = (
        sha_file(ctx.final_gil_path)
        if ('simulation' in ctx.job or 'beyond' in ctx.job) and ctx.final_gil_path.is_file()
        else None
    )
    if 'simulation' in ctx.job:
        from joint_simulator import run
        ctx.run = run

        ctx.sp = ctx.track(resolve(ctx.base, ctx.job['simulation']['spec']))
        ctx.scene = read_json(ctx.sp)
        ctx.server = ctx.scene.get('server')
        ctx.staged_level = str(ctx.final_gil_path)
        for ctx.item in ctx.scene['clients'] + ([ctx.server] if ctx.server else []):
            ctx.item['source'] = (
                ctx.staged_level
                if ctx.item['source'] == '@level'
                else str(ctx.track(resolve(ctx.sp.parent, ctx.item['source'])))
            )
        ctx.result = ctx.run(ctx.scene, ctx.sp.parent, ctx.job['simulation'].get('timeout', 30))
        ctx.inputs.merge(
            {p: h for p, h in ctx.result['inputs'].items() if not Path(p).is_relative_to(ctx.stage)},
            'simulation',
        )
        if ctx.result['acceptance']['status'] != 'passed':
            ctx.evidence['simulation'] = {'status': 'failed', 'coverage': ctx.result['acceptance']}
            raise ValueError(
                'Required simulation acceptance incomplete: '
                + str(ctx.result['acceptance']['gaps'])
            )
        # The simulator reads the staged file; published references resolve from the delivery.
        ctx.artifact_names = {ctx.staged_level: ctx.final_gil_path.name}
        ctx.report_inputs = {
            ctx.artifact_names.get(source, source): digest
            for source, digest in ctx.result['inputs'].items()
        }
        write_json(ctx.stage / 'simulation.json', {**ctx.result, 'inputs': ctx.report_inputs})
        ctx.state('simulation')
        ctx.evidence['simulation']['layer'] = (
            'lua_model' if ctx.scene['clients'] else 'native_graph_model'
        )
        ctx.clients = [
            {
                'client': item['id'],
                'source': ctx.artifact_names.get(item['source'], item['source']),
                'sha256': ctx.result['inputs'][item['source']],
                'mapping': item.get('mapping', 'main.lua')
                if Path(item['source']).suffix.lower() == '.gil'
                else None,
            }
            for item in ctx.scene['clients']
        ]
        ctx.servers = (
            [{
                'source': ctx.artifact_names.get(ctx.server['source'], ctx.server['source']),
                'sha256': ctx.result['inputs'][ctx.server['source']],
            }]
            if ctx.server
            else []
        )
        for ctx.layer, ctx.sources in (('lua_model', ctx.clients), ('native_graph_model', ctx.servers)):
            ctx.model_status = ctx.result['evidence'][ctx.layer]
            ctx.bound = bool(
                ctx.final_gil_sha256
                and ctx.sources
                and all(
                    item['sha256'] == ctx.final_gil_sha256
                    and (ctx.layer != 'lua_model' or item['mapping'])
                    for item in ctx.sources
                )
            )
            ctx.evidence[ctx.layer] = {
                'status': ctx.model_status if ctx.bound or not ctx.sources else 'not_checked',
                'model_status': ctx.model_status,
                'report': 'simulation.json' if ctx.sources else None,
                'artifact_scope': 'final_gil'
                if ctx.bound
                else 'external_or_mixed'
                if ctx.sources
                else 'not_applicable',
                'artifact_sha256': ctx.final_gil_sha256 if ctx.bound else None,
                'bindings': ctx.sources,
            }
        ctx.final_scene = all(
            ctx.evidence[layer]['artifact_scope'] != 'external_or_mixed'
            for layer in ('lua_model', 'native_graph_model')
        )
        ctx.evidence['simulation'].update(
            artifact_scope='final_gil' if ctx.final_scene else 'external_or_mixed',
            artifact_sha256=ctx.final_gil_sha256 if ctx.final_scene else None,
            report='simulation.json',
        )
    if 'experiment' in ctx.job:
        from experiments import execute
        ctx.execute = execute

        ctx.ep = ctx.track(resolve(ctx.base, ctx.job['experiment']['spec']))
        ctx.r = ctx.execute(read_json(ctx.ep), ctx.ep.parent)
        ctx.inputs.merge(ctx.r['inputs'], 'experiment')
        write_json(ctx.stage / 'experiment.json', ctx.r)
        if not ctx.r['passed']:
            ctx.evidence['experiment'] = {'status': 'failed', 'observations': ctx.r}
            raise ValueError('实验有失败项，详见制作证据')
        ctx.state('experiment')
        ctx.evidence['experiment']['layer'] = 'simulation'
    if 'beyond' in ctx.job:
        from beyond_backend import run as run_beyond
        ctx.run_beyond = run_beyond

        schema(ctx.job['beyond'], ('spec', 'backend', 'component_map'), ('spec',))
        ctx.external = ctx.track(resolve(ctx.base, ctx.job['beyond']['spec']))
        if 'component_map' in ctx.job['beyond']:
            # The game description's component map: startup controls and regression roles resolve against it.
            ctx.component_map = json.loads(ctx.read_input(ctx.track(resolve(ctx.base, ctx.job['beyond']['component_map'])), 'beyond'))
        ctx.outcome = ctx.run_beyond(
            ctx.external,
            resolve(ctx.base, ctx.job['beyond']['backend']) if 'backend' in ctx.job['beyond'] else None,
            ctx.stage / 'beyond',
            final_gil=ctx.final_gil_path,
            component_map=ctx.component_map,
        )
        ctx.inputs.merge(
            {p: h for p, h in ctx.outcome['inputs'].items() if not Path(p).is_relative_to(ctx.stage)},
            'beyond',
        )
        ctx.preview = read_json(ctx.stage / 'beyond/external-simulation.json')
        ctx.binding = ctx.preview['gil_binding']
        ctx.bound = bool(ctx.final_gil_sha256 and ctx.binding and ctx.binding['sha256'] == ctx.final_gil_sha256)
        if ctx.bound and 'backend' not in ctx.job['beyond']:
            # The UI and every selected script were read from the same verified GIL.
            # Keep this round playable after the editable project is moved or changed.
            ctx.playable = json.loads(ctx.read_input(ctx.external, 'beyond'))
            for ctx.mount in [ctx.playable['gil'], *ctx.playable['scripts']]:
                ctx.mount.update(source='level.gil', sha256=ctx.final_gil_sha256)
            if ctx.component_map is not None:
                ctx.playable['component_map'] = {**ctx.component_map, 'artifact_sha256': ctx.final_gil_sha256}
            write_json(ctx.stage / 'play.json', ctx.playable)
        ctx.attribution = {
            'artifact_scope': 'final_gil' if ctx.bound else 'external_or_mixed',
            'artifact_sha256': ctx.final_gil_sha256 if ctx.bound else None,
        }
        ctx.state('external_simulation')
        ctx.evidence['external_simulation'].update(
            layer='external_lua_model',
            report='beyond/external-simulation.json',
            final_gil_status=ctx.preview['status'] if ctx.bound else 'not_checked',
            **ctx.attribution,
        )
        if 'regressions' in ctx.preview['checks']:
            ctx.evidence['regressions'] = {
                **ctx.preview['checks']['regressions'], **ctx.attribution, 'layer': 'external_lua_model',
                'report': 'beyond/external-simulation.json',
            }
        if ctx.component_map:
            from miliastra.client.interfaces import wiring_report
            ctx.wiring_report = wiring_report

            ctx.evidence['wiring'] = {
                **ctx.wiring_report(ctx.component_map['instances'], ctx.component_map.get('wiring', {})),
                'startup': ctx.preview['checks'].get('startup', {'status': 'not_checked', 'controls': []}),
                **ctx.attribution, 'layer': 'external_lua_model',
            }
        ctx.evidence['external_software_preview'] = {
            'status': ctx.preview['rendering'],
            'layer': 'software_preview',
            'report': 'beyond/render.json' if ctx.preview['preview_generated'] else None,
            'final_gil_status': ctx.preview['rendering'] if ctx.bound else 'not_checked',
            **ctx.attribution,
        }
    for ctx.name in ('lua_model', 'native_graph_model', 'compilation_readback', 'software_preview'):
        ctx.evidence.setdefault(ctx.name, {'status': 'not_applicable'})
    if ctx.graph_spec:
        ctx.evidence['compilation_readback'] = {
            'status': 'passed',
            'report': 'build/graphs/build-report.json',
        }
    if any(item.get('kind') == 'gia' for item in ctx.job.get('assets', [])):
        ctx.evidence['software_preview'] = {'status': 'passed', 'path': 'native-assets'}
    if ctx.fitted_assets:
        ctx.evidence['fitted_software_preview'] = {
            'status': 'passed',
            'layer': 'software_preview',
            'path': 'fitted-assets',
        }
        ctx.outcomes = [a['target_reached'] for a in ctx.fitted_assets.values()]
        ctx.quality_status = 'failed' if False in ctx.outcomes else 'not_checked' if None in ctx.outcomes else 'passed'
        ctx.evidence['asset_fit_quality'] = {
            'status': ctx.quality_status,
            'layer': 'software_preview',
            'assets': ctx.fitted_assets,
        }
    ctx.evidence['editor'] = {'status': 'not_checked'}
    ctx.evidence['host'] = {'status': 'not_checked'}
    ctx.evidence['real_storage_reentry'] = {'status': 'not_checked'}
    ctx.evidence['v3_pipeline'] = {'status': 'passed'}
    # Copy only stable reviewable artifacts; internal jobs contain temporary paths.

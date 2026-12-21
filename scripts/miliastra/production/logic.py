"""逻辑：编译节点图、存档图和协议，把客户端 Lua 写回关卡。"""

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
    if 'graphs' in ctx.job:
        ctx.gp = ctx.track(resolve(ctx.base, ctx.job['graphs']['spec']))
        ctx.graph_spec = read_json(ctx.gp)
        for ctx.i, ctx.item in enumerate(ctx.graph_spec['graphs'], 1):
            ctx.source = ctx.track(resolve(ctx.gp.parent, ctx.item['source']))
            ctx.item['source'] = str(ctx.source)
            if ctx.job['graphs'].get('include_sources'):
                ctx.target = ctx.stage / 'graph-source' / str(ctx.i) / ctx.source.name
                ctx.target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ctx.source, ctx.target)
        if ctx.graph_spec.get('base_gil'):
            ctx.p = resolve(ctx.gp.parent, ctx.graph_spec['base_gil'])
            ctx.graph_baseline = ctx.read_input(ctx.p, 'graphs')
            require_active_baseline(ctx.graph_baseline, ctx.raw, 'graphs.base_gil', ctx.p, ctx.active_stage)
            ctx.graph_spec['base_gil'] = str(ctx.p)
        elif ctx.raw is not None:
            ctx.graph_spec['base_gil'] = str(ctx.stage / 'base.gil')
        if ctx.graph_spec.get('bindings'):
            ctx.source = resolve(ctx.gp.parent, ctx.graph_spec['bindings'])
            ctx.external, ctx.digest = ctx.read_bindings(ctx.source, ctx.graph_baseline)
            ctx.inputs.bind(ctx.source, ctx.digest, 'graph_bindings')
            ctx.bindings.merge(ctx.external.ids)
            ctx.evidence['graph_binding_identity'] = {
                'status': 'passed' if ctx.graph_baseline is not None else 'not_checked',
                'layer': 'static',
                'scope': 'external_gil_binding',
            }
        for ctx.mount in ctx.graph_spec.get('mounts', []):
            if 'entity_key' in ctx.mount:
                if 'entity_id' in ctx.mount or ctx.mount.get('section') != 5 or ctx.raw is None:
                    raise ValueError(
                        'Graph mount entity_key requires the generated placed-object baseline'
                    )
                ctx.mount['entity_id'] = {'ref': 'entity:' + ctx.mount.pop('entity_key')}
            ctx.expected = ('template',) if ctx.mount.get('section') == 4 else ('entity',)
            if 'entity_id' in ctx.mount:
                ctx.mount['entity_id'] = ctx.bindings.reference(
                    ctx.mount['entity_id'], ctx.expected, phase='graph_mount', field='entity_id'
                )
        if ctx.graph_spec.get('project_resources'):
            ctx.graph_spec['project_resources'] = str(
                resolve(ctx.gp.parent, ctx.graph_spec['project_resources'])
            )
    ctx.generated_roots = []
    if ctx.storage_spec is not None and ctx.raw is not None:
        if ctx.graph_spec is None:
            ctx.graph_spec = {
                'schema': 2,
                'graphs': [],
                'base_gil': str(ctx.stage / 'base.gil'),
                'formats': ['gia', 'gil'],
                'allowed_top_level_fields': [10, 6, 11, 35],
            }
        ctx.generated_roots.append(ctx.stage / 'storage/resources')
        ctx.graph_spec['graphs'].append(
            {'source': str(ctx.stage / 'storage/storage.py'), 'scope': 'server'}
        )
        # Native structures/helper declarations were already authored into
        # this baseline. Resources supply Graph Code type information;
        # avoid a second importer rewriting those authoritative declarations.
        ctx.graph_spec['include_sections'] = list(
            dict.fromkeys(ctx.graph_spec.get('include_sections', ['graphs']) + ['signals'])
        )
        ctx.graph_spec.setdefault('struct_bindings', []).append(
            {'graph_name': ctx.storage_spec['name'], 'struct_id': ctx.storage_spec['struct_id']}
        )
        ctx.graph_spec.setdefault('graph_ids', {})[ctx.storage_spec['name']] = ctx.storage_spec['graph_id']
    if ctx.graph_spec and ctx.job.get('protocol_native'):
        ctx.generated_roots.append(ctx.stage / 'resources/protocol-native/resources')
        ctx.graph_spec['include_sections'] = list(
            dict.fromkeys(ctx.graph_spec.get('include_sections', ['graphs']) + ['signals'])
        )
    if ctx.graph_spec and ctx.generated_roots:
        from graph_resources import merge_resources
        ctx.merge_resources = merge_resources

        ctx.resources = ctx.stage / (
            'protocol-graph-resources' if ctx.job.get('protocol_native') else 'merged-resources'
        )
        ctx.roots = [ctx.graph_spec['project_resources']] if ctx.graph_spec.get('project_resources') else []
        ctx.receipt = ctx.merge_resources([*ctx.roots, *ctx.generated_roots], ctx.resources)
        ctx.inputs.merge(
            {
                path: digest
                for path, digest in ctx.receipt.items()
                if not Path(path).is_relative_to(ctx.stage)
            },
            'graph_resources',
        )
        ctx.graph_spec['project_resources'] = str(ctx.resources)
    if ctx.graph_spec:
        if ctx.bindings.ids:
            ctx.graph_bindings = ctx.stage / 'graph-bindings.json'
            write_json(
                ctx.graph_bindings,
                ctx.bindings_for_gil(ctx.graph_baseline, ctx.bindings)
                if ctx.graph_baseline is not None
                else ctx.bindings.payload(),
            )
            ctx.graph_spec['bindings'] = str(ctx.graph_bindings)
        else:
            ctx.graph_spec.pop('bindings', None)
        write_json(ctx.stage / 'graph-job.json', ctx.graph_spec)
        ctx.legacy['graphs'] = {'spec': str(ctx.stage / 'graph-job.json')}
    if 'gil' in ctx.job:
        ctx.g = {**ctx.job['gil']}
        if 'base' in ctx.g:
            ctx.g['base'] = str(ctx.track(resolve(ctx.base, ctx.g['base'])))

        if 'source' in ctx.g:
            ctx.g['source'] = str(ctx.track(resolve(ctx.base, ctx.g['source'])))
        if ctx.binding and ctx.g['mapping'] in ctx.binding.get('template_aliases', {}):
            from level_authoring import with_template_alias
            ctx.with_template_alias = with_template_alias

            ctx.source = Path(ctx.g['source'] if 'source' in ctx.g else ctx.legacy['client']['source'])
            ctx.original = ctx.source.read_bytes()
            ctx.patched = ctx.with_template_alias(
                ctx.original, ctx.binding['template_aliases'][ctx.g['mapping']], ctx.binding['template_indices']
            )
            (ctx.stage / 'bound-client.lua').write_bytes(ctx.patched)
            ctx.g['source'] = str(ctx.stage / 'bound-client.lua')
            if (ctx.stage / 'source-map.json').exists():
                ctx.mapping = read_json(ctx.stage / 'source-map.json')
                ctx.offset = ctx.patched[: len(ctx.patched) - len(ctx.original)].count(b'\n')
                for ctx.segment in ctx.mapping['segments']:
                    ctx.segment['start'] += ctx.offset
                    ctx.segment['end'] += ctx.offset
                ctx.mapping['generated_prefix_lines'] = ctx.offset
                write_json(ctx.stage / 'source-map.json', ctx.mapping)
        ctx.legacy['gil'] = ctx.g
    if ctx.raw is not None and 'gil' not in ctx.legacy:
        (ctx.stage / 'level.gil').write_bytes(ctx.raw)
    if len(ctx.legacy) > 1:
        ctx.phase_job = ctx.stage / 'legacy-job.json'
        write_json(ctx.phase_job, ctx.legacy)
        ctx.r = ctx.build_stages(
            ctx.phase_job,
            ctx.legacy,
            sha_file(ctx.phase_job),
            ctx.stage / 'build',
            {},
            include_runtime=set(ctx.legacy) != {'schema', 'graphs'},
            fallback_gil=ctx.stage / 'base.gil' if ctx.raw is not None else None,
        )
        ctx.inputs.merge(
            {p: h for p, h in ctx.r['source_sha256'].items() if not Path(p).is_relative_to(ctx.stage)},
            'production',
        )
        for ctx.k, ctx.v in ctx.r['evidence'].items():
            ctx.evidence[ctx.k] = ctx.v
        ctx.final = ctx.stage / 'build/level.gil'
        if not ctx.final.exists():
            ctx.final = ctx.stage / 'build/graphs/level.gil'
        if ctx.final.exists():
            shutil.copyfile(ctx.final, ctx.stage / 'level.gil')
        ctx.state('production')

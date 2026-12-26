"""客户端、存档、素材、动画和资源包：界面和素材这一侧的产物。"""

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
    if 'client' in ctx.job:
        ctx.c = ctx.job['client']
        if set(ctx.c) == {'assembly'}:
            from miliastra.client.assembly import assemble
            ctx.assemble = assemble

            ctx.ap = ctx.track(resolve(ctx.base, ctx.c['assembly']))
            ctx.code, ctx.mapping = ctx.assemble(read_json(ctx.ap), ctx.ap.parent)
            ctx.inputs.merge(ctx.mapping['inputs'], 'client_assembly')
            (ctx.stage / 'assembled.lua').write_text(ctx.code, encoding='utf-8', newline='\n')
            write_json(ctx.stage / 'source-map.json', ctx.mapping)
            ctx.legacy['client'] = {'source': str(ctx.stage / 'assembled.lua')}
            ctx.state('client_assembly')
        elif set(ctx.c) == {'source'}:
            ctx.legacy['client'] = {'source': str(ctx.track(resolve(ctx.base, ctx.c['source'])))}
        else:
            raise ValueError('client 写 source 或 assembly，二选一')
    if 'storage' in ctx.job:
        from miliastra.storage import build, attach
        ctx.build = build; ctx.attach = attach

        ctx.sp = ctx.track(resolve(ctx.base, ctx.job['storage']['spec']))
        ctx.storage_spec = read_json(ctx.sp)
        ctx.previous_storage = (resolve(ctx.base, ctx.job['storage']['previous'])
                                if 'previous' in ctx.job['storage'] else None)
        ctx.storage_report = ctx.build(ctx.sp, ctx.stage / 'storage', server_only=ctx.storage_server,
                                       previous=ctx.previous_storage)
        ctx.inputs.merge(ctx.storage_report['inputs'], 'storage')
        ctx.state('storage_generation')
    ctx.fitted_assets = {}
    if 'assets' in ctx.job:
        ctx.legacy['assets'] = []
        ctx.asset_names = set()
        for ctx.item in ctx.job['assets']:
            if (
                not isinstance(ctx.item.get('name'), str)
                or not re.fullmatch(r'[A-Za-z0-9_-]+', ctx.item['name'])
                or ctx.item['name'] in ctx.asset_names
            ):
                raise ValueError('素材名须唯一，且只用字母、数字、下划线或短横线')
            ctx.asset_names.add(ctx.item['name'])
            if ctx.item.get('kind') == 'fit':
                schema(
                    ctx.item,
                    ('name', 'kind', 'source', 'spec', 'require_target'),
                    ('name', 'kind', 'source', 'spec'),
                )
                ctx.require_target = ctx.item.get('require_target', False)
                if type(ctx.require_target) is not bool:
                    raise ValueError('require_target 须是 true 或 false')
                from miliastra.assets.fit import build
                ctx.build = build

                ctx.result = ctx.build(
                    ctx.track(resolve(ctx.base, ctx.item['source'])),
                    ctx.track(resolve(ctx.base, ctx.item['spec'])),
                    ctx.stage / 'fitted-assets' / ctx.item['name'],
                )
                ctx.inputs.merge(ctx.result['inputs'], 'asset_fit')
                ctx.quality = ctx.result['quality']
                ctx.fitted_assets[ctx.item['name']] = {
                    'report': f"fitted-assets/{ctx.item['name']}/catalog.json",
                    **ctx.quality,
                }
                if ctx.require_target and not ctx.quality['target_reached']:
                    ctx.unmeasured = ctx.quality['target_reached'] is None
                    ctx.layers = [
                        {key: row[key] for key in ('name', 'error', 'stop_reason')}
                        for row in ctx.result['layers']
                        if not row['target_reached']
                    ]
                    ctx.evidence['asset_fit_quality'] = {
                        'status': 'not_checked' if ctx.unmeasured else 'failed',
                        'layer': 'software_preview',
                        'assets': ctx.fitted_assets,
                    }
                    raise DiagnosticError(
                        'asset.fit_target_unmeasured' if ctx.unmeasured else 'asset.fit_target_unmet',
                        (f"素材 {ctx.item['name']} 有直接绘制的图层，需用挂载脚本查看实际画面。"
                         '若要求每层达到像素拟合误差目标，请改用矩形拟合（文本层移除 render，原生图元移除 circle_image_id）。'
                         if ctx.unmeasured else f"Fitted asset {ctx.item['name']} exceeds the declared error target"),
                        phase='asset_fit',
                        object=ctx.item['name'],
                        expected=ctx.quality['target_error'],
                        actual=ctx.layers,
                    )
                ctx.state('asset_fit')
            elif ctx.item.get('kind') == 'gia':
                from miliastra.native.assets import build
                ctx.build = build

                ctx.source = ctx.track(resolve(ctx.base, ctx.item['source']))
                ctx.sp = ctx.track(resolve(ctx.base, ctx.item['spec']))
                ctx.result = ctx.build(ctx.source, ctx.sp, ctx.stage / 'native-assets' / ctx.item['name'])
                ctx.inputs.merge(ctx.result['inputs'], 'native_assets')
                ctx.state('native_assets')
            elif ctx.item.get('kind') == 'batch':
                from miliastra.assets.batch import generate
                ctx.generate = generate

                schema(ctx.item, ('name', 'kind', 'source'), ('name', 'kind', 'source'))
                ctx.relative = f"asset-batches/{ctx.item['name']}"
                ctx.result = ctx.generate(ctx.track(resolve(ctx.base, ctx.item['source'])), ctx.stage / ctx.relative)
                ctx.inputs.merge(ctx.result['inputs'], 'asset_batch')
                ctx.state('asset_batch')
                ctx.evidence.setdefault(
                    'asset_batch_budget',
                    {'status': 'passed', 'layer': 'software_preview', 'batches': {}},
                )['batches'][ctx.item['name']] = {
                    'catalog': ctx.relative + '/' + ctx.result['catalog'],
                    'controls': ctx.result['controls'],
                    'max_controls': ctx.result['max_controls'],
                }
            else:
                ctx.legacy['assets'].append(
                    {**ctx.item, 'source': str(ctx.track(resolve(ctx.base, ctx.item['source'])))}
                )
        if not ctx.legacy['assets']:
            ctx.legacy.pop('assets')
    if 'animation' in ctx.legacy:
        for ctx.frame in ctx.legacy['animation']['frames']:
            if not ctx.frame['asset'].startswith('@asset:'):
                ctx.frame['asset'] = str(ctx.track(resolve(ctx.base, ctx.frame['asset'])))
    ctx.resource_job = {
        k: ctx.legacy.pop(k)
        for k in ('assets', 'protocol', 'protocol_native', 'animation')
        if k in ctx.legacy
    }
    if ctx.resource_job:
        ctx.resource_job['schema'] = 1
        ctx.phase_job = ctx.stage / 'resource-job.json'
        write_json(ctx.phase_job, ctx.resource_job)
        ctx.resource_report = ctx.build_stages(ctx.phase_job, ctx.resource_job, sha_file(ctx.phase_job), ctx.stage / 'resources', {})
        ctx.inputs.merge(
            {
                p: h
                for p, h in ctx.resource_report['source_sha256'].items()
                if not Path(p).is_relative_to(ctx.stage)
            },
            'resources',
        )
        ctx.evidence.update(ctx.resource_report['evidence'])
        ctx.state('resource_generation')

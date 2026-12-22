"""原生改动：按 native 配置或计划修改关卡，写原生界面和服务端存档。"""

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
    if 'native' in ctx.job:
        if ctx.raw is not None and 'base' in ctx.job['native']:
            raise ValueError('level 生成和 native 基底只能选一个')
        from miliastra.native.core import apply
        ctx.apply = apply

        ctx.p = ctx.track(resolve(ctx.base, ctx.job['native']['base'])) if 'base' in ctx.job['native'] else None
        if 'plan' in ctx.job['native']:
            from miliastra.native.changes import apply_plan
            ctx.apply_plan = apply_plan

            ctx.sp = ctx.track(resolve(ctx.base, ctx.job['native']['plan']))
            ctx.record = read_json(ctx.sp)
            ctx.raw, ctx.r = ctx.apply_plan(ctx.read_input(ctx.p, 'native'), ctx.record, ctx.sp.parent)
            ctx.inputs.merge(ctx.r['inputs'], 'native')
            write_json(ctx.stage / 'native-diff.json', ctx.r['difference'])
            write_json(ctx.stage / 'native-plan.json', ctx.record)
        else:
            ctx.sp = ctx.track(resolve(ctx.base, ctx.job['native']['spec']))
            ctx.spec = read_json(ctx.sp)
            for ctx.op in ctx.spec['operations']:
                ctx.source = ctx.op.get('source')
                if isinstance(ctx.source, str) and ctx.source.startswith('@asset:'):
                    ctx.name = ctx.source.removeprefix('@asset:')
                    if ctx.name not in ctx.fitted_assets:
                        raise ValueError('找不到已生成的拟合素材 ' + ctx.name)
                    ctx.catalogue = ctx.stage / ctx.fitted_assets[ctx.name]['report']
                    ctx.mount = read_json(ctx.catalogue).get('mount') or {}
                    ctx.binding = ctx.mount.get('gil_binding')
                    if not ctx.binding:
                        raise ValueError('拟合素材须先绑定实际 GIL 的图片模板和挂载容器 ' + ctx.name)
                    ctx.control = ctx.binding['control_guid']
                    if 'control_guid' in ctx.op and ctx.op['control_guid'] != ctx.control:
                        raise ValueError('挂载目标与拟合素材绑定的控件不一致 ' + ctx.name)
                    ctx.op.update(source=str(ctx.catalogue.parent / ctx.mount['script']),
                              fit_catalog=str(ctx.catalogue), control_guid=ctx.control)
                    continue
                for ctx.field in ctx.operation_sources(ctx.op):
                    if ctx.field == 'source' and ctx.op[ctx.field] == '@scene':
                        if ctx.scene_path is None or ctx.op['op'] != 'place_static_scene':
                            raise ValueError(
                                '@scene 需要 scene 阶段和 place_static_scene 操作'
                            )
                        ctx.op[ctx.field] = str((ctx.stage / 'scene/scene.gia').resolve())
                    else:
                        ctx.track(resolve(ctx.sp.parent, ctx.op[ctx.field]))
            if ctx.p is None:
                # Same run as the level: bind the spec to the GIL just generated.
                ctx.spec = {**ctx.spec, 'base_sha256': sha(ctx.raw)}
                ctx.raw, ctx.r = ctx.apply(ctx.raw, ctx.spec, ctx.sp.parent, bindings=ctx.bindings)
            else:
                ctx.raw, ctx.r = ctx.apply(ctx.read_input(ctx.p, 'native'), ctx.spec, ctx.sp.parent)
        ctx.bindings.merge(ctx.r.get('bindings', {}).get('bindings', {}))
        ctx.layout_keys.update(ctx.r.get('layout_bindings', {}).get('bindings', {}))
        for ctx.operation in ctx.r['operations']:
            for ctx.relative, ctx.digest in ctx.operation.get('platform_sources', {}).items():
                ctx.inputs.bind(PLUGIN / ctx.relative, ctx.digest, 'native')
        write_json(ctx.stage / 'native-report.json', ctx.r)
        ctx.state('native_apply')
        ctx.active_stage = 'native_apply'
    if getattr(ctx, 'spawn_parts', None):
        from miliastra.native.spawn import notices
        ctx.spawn_notices = notices(ctx.raw, ctx.spawn_parts)
        if ctx.spawn_notices:
            ctx.evidence['native_static_scene']['spawn_notices'] = ctx.spawn_notices
    if ctx.ui_spec is not None:
        from miliastra.native.ui import layout
        ctx.layout = layout

        if ctx.raw is None:
            raise ValueError('ui 阶段需要生成的关卡或 native 基底')
        ctx.bound = (
            {**ctx.ui_spec, 'base_sha256': sha(ctx.raw)}
            if ctx.ui_spec.get('base_sha256') == '@level'
            else ctx.ui_spec
        )
        ctx.raw, ctx.ui_report = ctx.layout(ctx.raw, ctx.bound)
        write_json(ctx.stage / 'ui-report.json', ctx.ui_report)
        ctx.state('native_ui')
        ctx.active_stage = 'native_ui'
    if ctx.storage_spec is not None:
        if ctx.job['storage'].get('base'):
            ctx.p = resolve(ctx.base, ctx.job['storage']['base'])
            ctx.requested = ctx.read_input(ctx.p, 'storage')
            require_active_baseline(ctx.requested, ctx.raw, 'storage.base', ctx.p, ctx.active_stage)
            if ctx.raw is None:
                ctx.raw = ctx.requested
        if ctx.raw is None and ctx.storage_server:
            raise ValueError('服务端存档需要 native 基底')
        ctx.storage_host = ctx.storage_spec.get('host_entity_id')
        if ctx.storage_server:
            from miliastra.native.core import get
            ctx.get = get
            from miliastra.native.scene_edits import select_record
            ctx.select_record = select_record

            ctx.player = ctx.select_record(
                ctx.get(ctx.raw[20:-4], 4, default=b''),
                1,
                ctx.storage_host,
                'Server storage player template',
            )
            if ctx.get(ctx.player, 2, 0) != 1000000:
                raise ValueError('服务端存档的宿主须是玩家模板')
        if ctx.raw is not None:
            ctx.raw = ctx.attach(ctx.raw, ctx.storage_spec)
            ctx.active_stage = 'storage'
        if ctx.storage_host is None and 'level' in ctx.job:
            from miliastra.native.core import get
            ctx.get = get
            from level_inventory import fields, vals
            ctx.fields = fields; ctx.vals = vals

            ctx.candidates = []
            for ctx.e in ctx.vals(ctx.fields(ctx.get(ctx.raw[20:-4], 5, default=b'')), 1):
                ctx.kinds = {ctx.get(c, 1, 0) for c in ctx.vals(ctx.fields(ctx.e), 6)}
                if ctx.kinds == {1, 3, 4, 7}:
                    ctx.candidates.append(ctx.get(ctx.e, 1, 0))
            if len(ctx.candidates) != 1:
                raise ValueError('生成的控制器定位不唯一')
            ctx.storage_host = ctx.candidates[0]
        if ctx.raw is not None and ctx.storage_host is None:
            raise ValueError('已有存档基底需要 host_entity_id')
    if ctx.raw is not None:
        (ctx.stage / 'base.gil').write_bytes(ctx.raw)
    ctx.graph_spec = None
    ctx.graph_baseline = ctx.raw

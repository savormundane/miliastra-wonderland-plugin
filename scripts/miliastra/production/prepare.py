"""制作开始：核对资源检查、场景布局路径和平台配置。"""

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
    if ctx.resource_check is not None:
        write_json(ctx.stage / 'resource-report.json', ctx.resource_check)
        ctx.resource_rows = [
            {**row, 'source': {k: v for k, v in row['source'].items() if k != 'path'}}
            for row in ctx.resource_check['resources']
        ]
        write_json(
            ctx.stage / 'resource-catalogue.json',
            {
                'schema': 2,
                'version': ctx.resource_check['version'],
                'resources': ctx.resource_rows,
                'complete_platform_catalogue': False,
            },
        )
        ctx.state('resource_contract')
        ctx.evidence['resource_contract'].update(
            scope='declared_resource_uses',
            artifact_references_verified=False,
            report='resource-report.json',
        )
    write_json(ctx.stage / 'environment.json', ctx.environment)
    if ctx.scene_path is not None:
        from scene_authoring import build as build_scene
        ctx.build_scene = build_scene

        ctx.result = ctx.build_scene(ctx.scene_path, ctx.stage / 'scene')
        ctx.inputs.merge(ctx.result['inputs'], 'scene')
        ctx.state('native_static_scene')
        ctx.evidence['native_static_scene'].update(
            report='scene/manifest.json', objects=ctx.result['object_count']
        )
    if ctx.platform_report is not None:
        write_json(ctx.stage / 'platform-configuration.json', ctx.platform_configuration)
        write_json(ctx.stage / 'platform-report.json', ctx.platform_report)
        ctx.state('platform_configuration')
        ctx.evidence['platform_configuration'].update(
            scope='declared_configuration',
            artifact_verified=False,
            report='platform-report.json',
        )
    ctx.legacy = {k: v for k, v in ctx.job.items() if k in ('protocol', 'protocol_native', 'animation')}
    ctx.legacy['schema'] = 1
    ctx.raw = None
    ctx.active_stage = None
    ctx.storage_spec = None
    ctx.binding = None
    ctx.storage_host = None
    ctx.bindings = ctx.Bindings()
    ctx.layout_keys = set()

"""交付：复制可审阅的产物，写出绑定表和报告。"""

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
    if ctx.graph_baseline is not None and ctx.bindings.ids and (ctx.stage / 'level.gil').is_file():
        ctx.sealed = ctx.bindings_for_gil((ctx.stage / 'level.gil').read_bytes(), ctx.bindings)
        write_json(ctx.stage / 'bindings.json', ctx.sealed)
        if ctx.layout_keys:
            write_json(
                ctx.stage / 'layout-bindings.json',
                {
                    **ctx.sealed,
                    'bindings': {
                        name: ctx.sealed['bindings'][name] for name in sorted(ctx.layout_keys)
                    },
                },
            )
    for ctx.file in (
        'legacy-job.json',
        'graph-job.json',
        'graph-bindings.json',
        'resource-job.json',
    ):
        if (ctx.stage / ctx.file).exists():
            (ctx.stage / ctx.file).unlink()
    ctx.state('source_integrity')
    ctx.final_files = inventory(ctx.stage)
    ctx.graph_file = ctx.stage / 'dependency-graph.json'
    write_json(
        ctx.graph_file,
        {
            'schema': 3,
            'executions': ctx.executions,
            'external_and_tool_inputs': ctx.inputs,
            'final_artifacts': ctx.final_files.copy(),
        },
    )
    ctx.final_files[ctx.graph_file.name] = sha_file(ctx.graph_file)
    ctx.report = finish(
        ctx.stage,
        ctx.inputs,
        files=ctx.final_files,
        kind='production',
        specification=str(ctx.path),
        stages=ctx.stages,
        evidence=ctx.evidence,
    )
    write_json(ctx.stage / 'production-report.json', ctx.report)
    from delivery_artifacts import roles
    ctx.roles = roles

    ctx.report['files'] = {
        **ctx.final_files,
        'production-report.json': sha_file(ctx.stage / 'production-report.json'),
    }
    ctx.report['artifacts'] = ctx.roles(ctx.report['files'])
    write_json(ctx.stage / 'manifest.json', ctx.report)

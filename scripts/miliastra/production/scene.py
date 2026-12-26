"""关卡和场景：新建关卡、摆放静态场景、白盒元件、地形和运动器。"""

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


def place_spawn(ctx):
    """Put the player where the layout says, and keep the placed parts for the overlap notice."""
    from miliastra.native.scene_settings import inspect_settings, set_scene_point
    from model_preview import _rotate, compose

    parts = [dict(obj, owner=obj['name']) for obj in getattr(ctx, 'objects', [])]
    elements = {e['key']: e for e in getattr(ctx, 'elements', [])}
    for item in getattr(ctx, 'instances', []):
        for part in elements[item['model']]['parts']:
            turned = _rotate(part['position_m'], item['rotation_deg'])
            parts.append(dict(part, owner=item['name'],
                              position_m=[a + b for a, b in zip(turned, item['position_m'])],
                              rotation_deg=compose(item['rotation_deg'], part['rotation_deg'])))
    ctx.spawn_parts = parts
    named = read_json(ctx.scene_path).get('spawn')
    if named is not None:
        from level_inventory import container
        schema(named, ('position_m', 'rotation_deg'), ('position_m',), 'spawn')
        point = next(p for p in inspect_settings(container(ctx.raw)[1])['points'] if p['spawn'])
        ctx.raw, _ = set_scene_point(ctx.raw, {'op': 'set_scene_point', 'point_id': point['point_id'], **named})


def run(ctx):
    if 'level' in ctx.job:
        from level_authoring import compile_spec
        ctx.compile_spec = compile_spec

        ctx.lp = ctx.track(resolve(ctx.base, ctx.job['level']['spec']))
        alias = ctx.job.get('storage', {}).get('client_as')
        preamble = b''
        if alias:
            adapter = (ctx.stage / 'storage/client_adapter.lua').read_bytes()
            if sha(adapter) != ctx.storage_report['files']['client_adapter.lua']:
                raise ValueError('接入界面前存档适配器发生变化')
            preamble = b'local ' + alias.encode() + b'=(function()\n' + adapter + b'\nend)()\n'
        ctx.raw, ctx.binding = ctx.compile_spec(read_json(ctx.lp), ctx.lp.parent, root_preamble=preamble)
        if alias:
            ctx.storage_screen = next(item for item in ctx.binding['scripts'] if item['name'] == ctx.level['root_script'])
        ctx.inputs.merge(ctx.binding['source_sha256'], 'level')
        write_json(ctx.stage / 'client-bindings.json', ctx.binding)
        ctx.state('level_generation')
        ctx.active_stage = 'level_generation'
        # The platform objects every generated level carries, reachable by name in later stages.
        from miliastra.native.gameplay_index import build_gameplay
        ctx.build_gameplay = build_gameplay

        ctx.builtin = {('template', '默认模版'): 'player', ('template', '默认模版(角色编辑)'): 'character',
                   ('entity', '关卡实体'): 'level'}
        for ctx.row in ctx.build_gameplay(ctx.raw)['objects']:
            ctx.name = ctx.builtin.get((ctx.row['kind'], ctx.row.get('name')))
            if ctx.name and f"{ctx.row['kind']}:{ctx.name}" not in ctx.bindings.ids:
                ctx.bindings.add(ctx.row['kind'], ctx.name, ctx.row['id'])
        if ctx.scene_path is not None and ctx.job['scene'].get('into_level', True):
            # One complete level: the scenery of this run goes straight into the new GIL.
            from miliastra.native.scene import read_gia
            ctx.read_gia = read_gia
            from miliastra.native.scene_edits import place_generated_objects
            ctx.place_generated_objects = place_generated_objects

            ctx.placed, ctx.elements_placed = [], {}
            if (ctx.stage / 'scene/scene.gia').exists():
                ctx.objects = ctx.read_gia((ctx.stage / 'scene/scene.gia').read_bytes(), static_only=True)
                # The GIA keeps record IDs only; the scene report pairs each with its layout key.
                ctx.keyed = {row['record_id']: row['key'] for row in
                         read_json(ctx.stage / 'scene/scene-resources.json')['objects'] if 'record_id' in row}
                ctx.objects = [dict(obj, key=ctx.keyed[obj['record_id']]) if obj.get('record_id') in ctx.keyed else obj
                           for obj in ctx.objects]
                ctx.raw, ctx.placed = ctx.place_generated_objects(ctx.raw, ctx.objects)
            if (ctx.stage / 'scene/model.gia').exists():
                from miliastra.native.model_gia import add_elements_to_gil, normalize
                ctx.add_elements_to_gil = add_elements_to_gil; ctx.normalize = normalize
                from miliastra.native.prefabs import author_objects
                ctx.author_objects = author_objects

                ctx.scene_spec_raw = read_json(ctx.scene_path)
                ctx.model_path = resolve(ctx.scene_path.parent, ctx.scene_spec_raw['models'])
                if ctx.model_path.suffix == '.py':
                    from scene_authoring import builder_spec
                    ctx.builder_spec = builder_spec
                    ctx.model_spec = ctx.builder_spec(ctx.model_path)
                else:
                    ctx.model_spec = read_json(ctx.model_path)
                ctx.elements = ctx.normalize(ctx.model_spec)
                ctx.raw, ctx.elements_placed = ctx.add_elements_to_gil(ctx.raw, ctx.elements)
                ctx.instances = read_json(ctx.stage / 'scene/model-instances.json')['instances']
                if ctx.instances:
                    ctx.raw, ctx.made = ctx.author_objects(ctx.raw, {'op': 'instantiate_object_templates', 'instances': [
                        {'key': i['key'], 'name': i['name'], 'template_id': ctx.elements_placed[i['model']],
                         'position_m': i['position_m'], 'rotation_deg': i['rotation_deg']}
                        for i in ctx.instances]}, ctx.base)
                    ctx.model_of = {i['key']: i['model'] for i in ctx.instances}
                    # Motion lives on the element template, so every placement of that element moves alike.
                    ctx.moving = {i['model']: i for i in ctx.instances if 'motion' in i}
                    if ctx.moving:
                        from miliastra.native.motion import mover
                        ctx.mover = mover
                        from miliastra.native.scene_edits import add_native_movers
                        ctx.add_native_movers = add_native_movers
                        from miliastra.native.instances import follow_templates
                        ctx.unmoved = ctx.raw
                        for ctx.element, ctx.item in ctx.moving.items():
                            ctx.raw, ctx._ = ctx.add_native_movers(ctx.raw, {
                                'op': 'add_native_movers', 'section': 4, 'entity_id': ctx.elements_placed[ctx.element],
                                'version': '7.2', 'mode': 'beyond',
                                'motions': [ctx.mover(ctx.item['motion'], ctx.item['name'], ctx.item['key'] + '.motion')]})
                        # The placements are already in the level: each holds its own copy of the element's movers.
                        ctx.raw = follow_templates(ctx.unmoved, ctx.raw)
                    ctx.placed += [{'key': m['key'], 'entity_id': m['entity_id'], 'name': m['name'],
                                'element': ctx.model_of[m['key']]} for m in ctx.made['instances']]
            ctx.scene_spec_env = read_json(ctx.scene_path).get('environment')
            ctx.applied = {}
            if ctx.scene_spec_env is not None:
                # The scene's terrain regions go into the level's own terrain grid.
                from level_inventory import container as gil_container, fields as gil_fields, unique as gil_unique, vals as gil_vals
                ctx.gil_container = gil_container; ctx.gil_fields = gil_fields; ctx.gil_unique = gil_unique; ctx.gil_vals = gil_vals
                from miliastra.native.atmosphere import normalize as environment, terrain_op
                ctx.environment = environment; ctx.terrain_op = terrain_op
                from miliastra.native.scene_settings import set_terrain_cells, terrain_header
                ctx.set_terrain_cells = set_terrain_cells; ctx.terrain_header = terrain_header
                ctx.env = ctx.environment(ctx.scene_spec_env)
                ctx._, ctx.gil_root = ctx.gil_container(ctx.raw)
                ctx.grids = ctx.gil_vals(ctx.gil_fields(ctx.gil_unique(ctx.gil_root, 7, default=b'')), 1)
                if len(ctx.grids) != 1:
                    raise ValueError('关卡里需要正好一块地形才能改地形')
                ctx.header = ctx.terrain_header(ctx.grids[0])
                ctx.raw, ctx.edited = ctx.set_terrain_cells(ctx.raw, ctx.terrain_op(ctx.env, ctx.header['terrain_id'], ctx.header['origin_m']))
                ctx.applied['terrain_cells'] = len(ctx.edited['cells'])
            # Every scene key becomes a name later stages can reference: objects as entities,
            # elements as templates, so triggers, movers and graph mounts need no numeric IDs.
            for ctx.row in ctx.placed:
                ctx.bindings.add('entity', ctx.row['key'], ctx.row['entity_id'])
            for ctx.key, ctx.ident in ctx.elements_placed.items():
                ctx.bindings.add('template', ctx.key, ctx.ident)
            place_spawn(ctx)
            write_json(ctx.stage / 'scene/level-placement.json',
                       {'schema': 1, 'objects': ctx.placed, 'elements': ctx.elements_placed,
                        **({'environment': ctx.applied} if ctx.applied else {})})
            ctx.evidence['native_static_scene'].update(placed_in_level=len(ctx.placed),
                                                   elements_in_level=len(ctx.elements_placed))

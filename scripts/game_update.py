"""Carry a changed game description onto a level the creator may have edited since.

The previous build keeps its expanded description (source/) and the IDs every key got
(level/bindings.json). Given the new description and the level as it is now, this module
works out what changed between the two descriptions and writes only that into the level:
moved or resized objects, new objects, new player variables, new or changed rules and
logic, and new screen text. Whatever else the creator did in the editor stays as it is.
A change that cannot be carried over this way is named, and nothing is written.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

from authoring_io import read_json, sha, write_json

TRANSFORM = ('position_m', 'rotation_deg', 'scale')
NATIVE_FIELDS = [4, 5, 6, 12, 15, 16, 27]
GRAPH_FIELDS = [4, 5, 6, 10, 11, 35]


class UpdateRefused(ValueError):
    pass


def _objects(scene: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {o['key']: o for o in scene.get('objects', [])}


def _elements(source: Path, scene: dict[str, Any]) -> dict[str, Any]:
    models = scene.get('models')
    if not models:
        return {}
    path = source / models
    if path.suffix != '.json':
        return {Path(models).stem: path.read_bytes().hex()}
    spec = read_json(path)
    rows = spec['elements'] if 'elements' in spec else [{'key': 'model', 'parts': spec['parts']}]
    return {row['key']: row for row in rows}


def _files(source: Path, relative: list[str]) -> dict[str, bytes]:
    return {name: (source / name).read_bytes() for name in relative}


def _identities(data: bytes) -> set[tuple[str, int]]:
    from miliastra.native.bindings import _identities as rows

    return {(kind, ident) for _, kind, ident in rows(data)}


def plan(previous: Path, source: Path, level: bytes) -> dict[str, Any]:
    """Compare the previous and the new expansion and list what to write, or what blocks the update."""
    old_scene, new_scene = read_json(previous / 'scene.json'), read_json(source / 'scene.json')
    old_game, new_game = read_json(previous / 'game.json'), read_json(source / 'game.json')
    blocked: list[str] = []
    changes: dict[str, Any] = {'static_added': [], 'instances_added': [], 'static_moved': [],
                               'instances_moved': [], 'variables_added': [], 'variable_defaults': [],
                               'triggers_added': [], 'graphs_replaced': [], 'graphs_added': [], 'screen': None}

    for field in ('environment', 'builder'):
        if old_scene.get(field) != new_scene.get(field):
            blocked.append(f'场景的 {field} 改了')
    old_elements, new_elements = _elements(previous, old_scene), _elements(source, new_scene)
    for key in sorted(set(old_elements) | set(new_elements)):
        if key not in new_elements:
            blocked.append(f'删掉了元件 {key}')
        elif key not in old_elements:
            blocked.append(f'新增了元件 {key}（新元件或新加行为的普通物件要重新生成关卡）')
        elif {k: v for k, v in old_elements[key].items() if k != 'name'} != {k: v for k, v in new_elements[key].items() if k != 'name'}:
            blocked.append(f'改了元件 {key} 的零件')

    old_objects, new_objects = _objects(old_scene), _objects(new_scene)
    for key in sorted(set(old_objects) - set(new_objects)):
        blocked.append(f'删掉了物件 {key}')
    for key, obj in new_objects.items():
        if key not in old_objects:
            if 'model' in obj:
                if obj['model'] not in old_elements:
                    continue  # reported with the new element
                changes['instances_added'].append(obj)
            else:
                changes['static_added'].append(obj)
            continue
        before = old_objects[key]
        if {k: v for k, v in before.items() if k not in TRANSFORM + ('name',)} != \
                {k: v for k, v in obj.items() if k not in TRANSFORM + ('name',)}:
            blocked.append(f'改了物件 {key} 的外观或类型')
            continue
        moved = {k: obj.get(k) for k in TRANSFORM if before.get(k) != obj.get(k)}
        if moved:
            if 'model' in obj and 'scale' in moved:
                blocked.append(f'改了元件摆放 {key} 的缩放（元件摆放只能改位置和朝向）')
                continue
            changes['instances_moved' if 'model' in obj else 'static_moved'].append(key)

    old_vars = {v['name']: v for v in old_game.get('players', {}).get('variables', [])}
    for var in new_game.get('players', {}).get('variables', []):
        if var['name'] not in old_vars:
            changes['variables_added'].append(var)
        elif old_vars[var['name']]['type'] != var['type']:
            blocked.append(f"改了玩家变量 {var['name']} 的类型")
        elif old_vars[var['name']].get('default') != var.get('default'):
            changes['variable_defaults'].append(var)
    for name in set(old_vars) - {v['name'] for v in new_game.get('players', {}).get('variables', [])}:
        blocked.append(f'删掉了玩家变量 {name}')
    if old_game.get('signals') != new_game.get('signals'):
        blocked.append('改了信号')

    def triggers(game):
        return {(b.get('element'), b.get('object')): b.get('trigger') for b in game.get('behaviors', [])}

    old_triggers, new_triggers = triggers(old_game), triggers(new_game)
    for target, trigger in new_triggers.items():
        name = target[0] or target[1]
        if target not in old_triggers:
            if target[1] is not None:
                blocked.append(f'给物件 {name} 新加了行为（要重新生成关卡）')
            elif trigger:
                changes['triggers_added'].append((name, trigger))
        elif old_triggers[target] != trigger:
            if old_triggers[target] is None and trigger:
                changes['triggers_added'].append((name, trigger))
            else:
                blocked.append(f'改了 {name} 的触发区')
    for target in set(old_triggers) - set(new_triggers):
        blocked.append(f'删掉了 {target[0] or target[1]} 的行为')

    # Graphs: same file in both expansions compares by content; mounts must agree.
    old_graphs = read_json(previous / 'graphs.json') if (previous / 'graphs.json').exists() else {'graphs': [], 'mounts': []}
    new_graphs = read_json(source / 'graphs.json') if (source / 'graphs.json').exists() else {'graphs': [], 'mounts': []}
    old_sources = {g['source'] for g in old_graphs['graphs']}
    new_sources = {g['source'] for g in new_graphs['graphs']}
    for name in sorted(old_sources - new_sources):
        blocked.append(f'删掉了逻辑 {name}')
    old_mounts = {json.dumps(m, sort_keys=True, ensure_ascii=False) for m in old_graphs['mounts']}
    for g in new_graphs['graphs']:
        if g['source'] not in old_sources:
            changes['graphs_added'].append(g['source'])
        elif (previous / g['source']).read_bytes() != (source / g['source']).read_bytes():
            changes['graphs_replaced'].append(g['source'])
    new_mounts = [m for m in new_graphs['mounts'] if json.dumps(m, sort_keys=True, ensure_ascii=False) not in old_mounts]
    from node_build import metadata

    added_names = {metadata(source / g)['graph_name'] for g in changes['graphs_added']}
    for mount in new_mounts:
        if mount['graph_name'] not in added_names:
            blocked.append(f"把逻辑 {mount['graph_name']} 挂到了新的位置")
    changes['mounts_added'] = new_mounts
    for relative in changes['graphs_replaced']:
        if metadata(previous / relative)['graph_name'] != metadata(source / relative)['graph_name']:
            blocked.append(f'改了逻辑 {relative} 的图名')

    old_level, new_level = read_json(previous / 'level.json'), read_json(source / 'level.json')
    if old_level.get('templates') != new_level.get('templates') or \
            [s['name'] for s in old_level.get('scripts', [])] != [s['name'] for s in new_level.get('scripts', [])]:
        blocked.append('界面的控件数量或脚本名改了（界面文字可以改，增减文字要重新生成关卡）')
    else:
        for script in new_level.get('scripts', []):
            if (previous / script['source']).read_bytes() != (source / script['source']).read_bytes():
                changes['screen'] = {'mapping': script['name'], 'source': script['source'],
                                     'alias': script.get('templates_as')}
    return {'changes': changes, 'blocked': blocked}


def _summary(changes: dict[str, Any]) -> list[str]:
    lines = []
    if changes['static_added'] or changes['instances_added']:
        lines.append('新增物件 ' + '、'.join(o['key'] for o in changes['static_added'] + changes['instances_added']))
    if changes['static_moved'] or changes['instances_moved']:
        lines.append('调整物件 ' + '、'.join(changes['static_moved'] + changes['instances_moved']))
    if changes['variables_added']:
        lines.append('新增玩家变量 ' + '、'.join(v['name'] for v in changes['variables_added']))
    if changes['variable_defaults']:
        lines.append('改了玩家变量初始值 ' + '、'.join(v['name'] for v in changes['variable_defaults']))
    if changes['triggers_added']:
        lines.append('新加触发区 ' + '、'.join(name for name, _ in changes['triggers_added']))
    if changes['graphs_replaced']:
        lines.append('更新逻辑 ' + '、'.join(Path(g).name for g in changes['graphs_replaced']))
    if changes['graphs_added']:
        lines.append('新增逻辑 ' + '、'.join(Path(g).name for g in changes['graphs_added']))
    if changes['screen']:
        lines.append('更新界面脚本 ' + changes['screen']['mapping'])
    return lines


def update(description: str | Path, previous: str | Path, out: str | Path, *, base: str | Path | None = None) -> dict[str, Any]:
    """Write the difference between the previous build's description and DESCRIPTION into BASE (default: the previous level)."""
    from game_build import expand
    from level_authoring import replace_lua, with_template_alias
    from miliastra.native.bindings import Bindings, bindings_for_gil
    from miliastra.native.core import apply, audit

    previous = Path(previous).resolve()
    out = Path(out).resolve()
    if out.exists():
        raise ValueError('输出目录已存在，请指定新目录：' + str(out))
    for needed in ('source/game.json', 'level/level.gil', 'level/bindings.json'):
        if not (previous / needed).is_file():
            raise ValueError(f'上次的制作目录里缺少 {needed}；请传 produce 游戏描述得到的输出目录')
    base_path = Path(base).resolve() if base else previous / 'level' / 'level.gil'
    raw = base_path.read_bytes()
    original_sha = sha(raw)
    work = Path(tempfile.mkdtemp(prefix='game-update-'))
    try:
        source = work / 'source'
        expand(description, source)
        result = plan(previous / 'source', source, raw)
        changes, blocked = result['changes'], result['blocked']
        if blocked:
            raise UpdateRefused('这些改动不能直接写进现有关卡：' + '；'.join(blocked)
                                + '。可以改用 produce 按新描述重新生成整关（编辑器里做过的改动不会保留）。')
        summary = _summary(changes)
        if not summary:
            raise UpdateRefused('新描述和上次相比没有可写入的改动')

        # Keys of the previous build, kept only where the same object is still in this level.
        previous_ids = {name: row['id'] for name, row in read_json(previous / 'level' / 'bindings.json')['bindings'].items()}
        present = _identities(raw)
        kept = {n: i for n, i in previous_ids.items() if (n.partition(':')[0], i) in present}
        gone = sorted(set(previous_ids) - set(kept))
        bindings = Bindings(kept)

        def ident(name: str) -> int:
            if name not in bindings.ids:
                raise UpdateRefused(f'关卡里找不到 {name.partition(":")[2]}，可能已在编辑器里删除或替换')
            return bindings.ids[name]

        # Full scene build: positions after the anti-flicker offsets, and the new preview.
        from scene_authoring import build as build_scene

        scene_dir = work / 'scene'
        build_scene(source / 'scene.json', scene_dir)
        built = {row['key']: row for row in read_json(scene_dir / 'scene-resources.json')['objects']}
        placed = {row['key']: row for row in read_json(scene_dir / 'model-instances.json')['instances']} \
            if (scene_dir / 'model-instances.json').exists() else {}

        if changes['static_added']:
            from miliastra.native.scene import read_gia
            from miliastra.native.scene_edits import place_generated_objects

            layout = {k: v for k, v in read_json(source / 'scene.json').items() if k != 'models'}
            layout['objects'] = changes['static_added']
            write_json(work / 'added.json', layout)
            build_scene(work / 'added.json', work / 'added')
            keyed = {row['record_id']: row['key'] for row in read_json(work / 'added' / 'scene-resources.json')['objects']}
            objects = [dict(obj, key=keyed[obj['record_id']])
                       for obj in read_gia((work / 'added' / 'scene.gia').read_bytes(), static_only=True)]
            # Same offsets as in the full layout, so new pieces line up with the rest.
            for obj in objects:
                for k in TRANSFORM:
                    obj[k] = built[obj['key']][k]
            raw, made = place_generated_objects(raw, objects)
            for row in made:
                bindings.add('entity', row['key'], row['entity_id'])

        operations: list[dict[str, Any]] = []
        for key in changes['static_moved']:
            operations.append({'op': 'set_object_transform', 'section': 5, 'entity_id': ident('entity:' + key),
                               **{k: built[key][k] for k in TRANSFORM}})
        for key in changes['instances_moved']:
            operations.append({'op': 'set_entity_transform', 'section': 5, 'entity_id': ident('entity:' + key),
                               'position_m': placed[key]['position_m'], 'rotation_deg': placed[key]['rotation_deg']})
        if changes['instances_added']:
            operations.append({'op': 'instantiate_object_templates', 'instances': [
                {'key': o['key'], 'name': o.get('name', o['key']), 'template_id': ident('template:' + o['model']),
                 'position_m': placed[o['key']]['position_m'], 'rotation_deg': placed[o['key']]['rotation_deg']}
                for o in changes['instances_added']]})
        defaults = {'integer': 0, 'boolean': False, 'float': 0.0, 'string': ''}
        new_variables = [{'name': v['name'], 'type': v['type'], 'default': v.get('default', defaults[v['type']])}
                         for v in changes['variables_added']]
        native = read_json(source / 'native.json') if (source / 'native.json').exists() else {'operations': []}
        generated = next((op for op in native['operations'] if op['op'] == 'add_native_variables'), None)
        old_names = {v['name'] for v in read_json(previous / 'source' / 'game.json').get('players', {}).get('variables', [])}
        if generated:  # rules may need the sequence counter for the first time
            new_variables += [v for v in generated['variables'] if v['name'] not in old_names
                              and v['name'] not in {n['name'] for n in new_variables}
                              and not _player_has(raw, ident('template:player'), v['name'])]
        if new_variables:
            operations.append({'op': 'add_native_variables', 'template_id': ident('template:player'), 'variables': new_variables})
        for var in changes['variable_defaults']:
            operations.append({'op': 'set_custom_variable_default', 'section': 4, 'entity_id': ident('template:player'),
                               'name': var['name'], 'value': var['default']})
        for name, trigger in changes['triggers_added']:
            operations.append({'op': 'add_box_trigger', 'section': 4, 'entity_id': ident('template:' + name), **trigger})
        native_report = None
        if operations:
            spec = {'schema': 2, 'base_sha256': sha(raw), 'allowed_top_level_fields': NATIVE_FIELDS, 'operations': operations}
            raw, native_report = apply(raw, spec, source, bindings=bindings)
            bindings.merge(native_report.get('bindings', {}).get('bindings', {}))

        graph_report = None
        if changes['graphs_replaced'] or changes['graphs_added']:
            from level_inventory import inspect_file
            from miliastra.native.build import build as build_graphs
            from node_build import metadata

            (work / 'base.gil').write_bytes(raw)
            existing = {g['name']: g['id'] for g in inspect_file(work / 'base.gil')['graphs']}
            replace = []
            for relative in changes['graphs_replaced']:
                name = metadata(source / relative)['graph_name']
                if name not in existing:
                    raise UpdateRefused(f'关卡里找不到节点图 {name}，可能已在编辑器里删除或改名')
                replace.append({'graph_id': existing[name], 'graph_name': name})
            mounts = [{'graph_name': m['graph_name'], 'section': m['section'],
                       'entity_id': ident(m['entity_id']['ref'])} for m in changes['mounts_added']]
            write_json(work / 'bindings.json', bindings_for_gil(raw, bindings))
            spec = {'schema': 2, 'graphs': [{'source': str(source / g), 'scope': 'server'}
                                             for g in changes['graphs_replaced'] + changes['graphs_added']],
                    'formats': ['gia', 'gil'], 'base_gil': str(work / 'base.gil'),
                    'allowed_top_level_fields': GRAPH_FIELDS, 'bindings': str(work / 'bindings.json')}
            resources = previous / 'level' / 'protocol-graph-resources'
            if resources.is_dir():
                spec.update(project_resources=str(resources), include_sections=['graphs'])
            if replace:
                spec['replace_graphs'] = replace
            if mounts:
                spec['mounts'] = mounts
            write_json(work / 'graphs-update.json', spec)
            graph_report = build_graphs(work / 'graphs-update.json', work / 'graphs')
            raw = (work / 'graphs' / 'level.gil').read_bytes()

        if changes['screen']:
            screen = changes['screen']
            code = (source / screen['source']).read_bytes()
            if screen['alias']:
                code = with_template_alias(code, screen['alias'], _alias_indices(raw, screen['mapping'], screen['alias']))
            raw = replace_lua(raw, screen['mapping'], code)

        checked = audit(raw)
        if checked['status'] != 'passed':
            raise ValueError('写入后的原生审计没有通过，未保存结果')
        out.mkdir(parents=True)
        shutil.copytree(source, out / 'source')
        level_dir = out / 'level'
        level_dir.mkdir()
        (level_dir / 'level.gil').write_bytes(raw)
        shutil.copytree(scene_dir, level_dir / 'scene')
        resources = previous / 'level' / 'protocol-graph-resources'
        if resources.is_dir():
            shutil.copytree(resources, level_dir / 'protocol-graph-resources')
        write_json(level_dir / 'bindings.json', bindings_for_gil(raw, bindings))
        write_json(level_dir / 'native-audit.json', checked)
        report = {'schema': 1, 'kind': 'miliastra-game-update', 'status': 'passed',
                  'base': str(base_path), 'base_sha256': original_sha, 'level_sha256': sha(raw),
                  'changes': summary, 'keys_missing_in_base': gone,
                  'native_operations': [op['op'] for op in (native_report or {}).get('operations', [])],
                  'graphs_written': [Path(g).name for g in changes['graphs_replaced'] + changes['graphs_added']],
                  'checks': {'native_audit': 'passed', 'editor': 'not_checked', 'host': 'not_checked'},
                  'output_directory': str(level_dir)}
        write_json(level_dir / 'update-report.json', report)
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _player_has(data: bytes, player: int, name: str) -> bool:
    from level_inventory import container
    from miliastra.native.variables import read as read_variables

    _, root = container(data)
    return any(r['name'] == name and (r['section'], r['entity_id']) == (4, player) for r in read_variables(root)['records'])


def _alias_indices(data: bytes, mapping: str, alias: str) -> dict[str, int]:
    """The template table the level's current script was given, read from its first lines."""
    import re

    from level_inventory import container, fields, unique, vals

    _, root = container(data)
    for entry in vals(fields(unique(root, 50, default=b'')), 1):
        rows = fields(entry)
        if unique(rows, 3, default=b'').decode('utf-8', 'replace') != mapping:
            continue
        body = unique(rows, 5, default=b'').decode('utf-8')
        match = re.search(r'^local ' + re.escape(alias) + r' = \{(.*)\}$', body, re.M)
        if match:
            return {k: int(v) for k, v in re.findall(r'\["([^"]+)"\]=(\d+)', match.group(1))}
    raise UpdateRefused(f'关卡里的脚本 {mapping} 没有找到控件模板表，可能已在编辑器里改写')


UPDATE_SCHEMA = 'miliastra-game-update/v1'


def is_update(value: Any) -> bool:
    return isinstance(value, dict) and value.get('schema') == UPDATE_SCHEMA


def from_job(path: str | Path, out: str | Path) -> dict[str, Any]:
    """A small job file names the new description, the previous build and the level to write into."""
    from authoring_io import resolve

    path = Path(path).resolve()
    job = read_json(path)
    unknown = set(job) - {'schema', 'description', 'previous', 'base'}
    missing = {'description', 'previous'} - set(job)
    if unknown or missing:
        raise ValueError('更新任务写 description（新游戏描述）、previous（上次的制作目录），可选 base（现在的关卡 GIL）')
    return update(resolve(path.parent, job['description']), resolve(path.parent, job['previous']), out,
                  base=resolve(path.parent, job['base']) if job.get('base') else None)


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description='Build or update a level from a game description')
    sub = parser.add_subparsers(dest='operation', required=True)
    build = sub.add_parser('build', help='Produce a complete level from a game description')
    build.add_argument('description')
    build.add_argument('--out', required=True)
    change = sub.add_parser('update', help='Write the changes of a new description into an existing level')
    change.add_argument('description')
    change.add_argument('--from', dest='previous', required=True, help='Output directory of the previous build')
    change.add_argument('--base', help='The level as it is now, e.g. re-exported from the editor (default: the previous level)')
    change.add_argument('--out', required=True)
    args = parser.parse_args(argv)
    if args.operation == 'build':
        from production_core import produce, produce_summary

        return produce_summary(produce(args.description, args.out))
    return update(args.description, args.previous, args.out, base=args.base)

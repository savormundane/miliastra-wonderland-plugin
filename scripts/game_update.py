"""Carry a changed game description onto a level the creator may have edited since.

The previous build keeps its expanded description (source/) and the IDs every key got
(level/bindings.json). Given the new description and the level as it is now, this module
works out what changed between the two descriptions and writes only that into the level:
moved or resized objects, new objects, new or changed variables, enemies, skills, statuses,
items, prices, controls and components, new or changed rules and logic, and new screen
text. Whatever else the creator did in the editor stays as it is.
A change that cannot be carried over this way is named, and nothing is written.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from authoring_io import output_directory, read_json, sha, sha_file, write_json
from game_merge import Merge, UpdateRefused, retime_operation, verify_retiming
from game_adjustments import adjusted_operations, part_changes, timing_and_spawn, verify_adjustments

TRANSFORM = ('position_m', 'rotation_deg', 'scale')
LOOK = ('color', 'opacity', 'blend', 'material')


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


def _geometry(row):
    """Scene transforms are stored as float32. Decimal spelling can change on a round trip."""
    from miliastra.native.scene import vector

    return {k: vector(value, k) if k in TRANSFORM and isinstance(value, list) else value
            for k, value in row.items()}


def _element_parts(element):
    if not isinstance(element, dict):
        return element
    return {k: [_geometry(p) for p in value] if k == 'parts' else value
            for k, value in element.items() if k != 'name'}


def _files(source: Path, relative: list[str]) -> dict[str, bytes]:
    return {name: (source / name).read_bytes() for name in relative}


def _identities(data: bytes) -> set[tuple[str, int]]:
    from miliastra.native.bindings import _identities as rows

    return {(kind, ident) for _, kind, ident in rows(data)}


def plan(previous: Path, source: Path, level: bytes) -> dict[str, Any]:
    """Compare the previous and the new expansion and list what to write, or what blocks the update."""
    removed: list[tuple[str, str, str]] = []        # (kind, key, binding) of whole things the new description no longer has
    old_scene, new_scene = read_json(previous / 'scene.json'), read_json(source / 'scene.json')
    old_game, new_game = read_json(previous / 'game.json'), read_json(source / 'game.json')
    blocked: list[str] = []
    changes: dict[str, Any] = {'static_added': [], 'instances_added': [], 'static_moved': [],
                               'instances_moved': [], 'variables_added': [], 'variable_defaults': [],
                               'elements_added': [], 'triggers_added': [], 'graphs_replaced': [], 'graphs_added': [], 'screen': None,
                               'existing_moved': [], 'existing_graphs': [], 'painted': [], 'retimed': [],
                               'parts': [], 'boxes': []}

    # What the level already had when it was read back: only moved or resized here, never rebuilt.
    old_existing, new_existing = old_game.get('existing', {}), new_game.get('existing', {})
    old_kept = {e['key']: e for e in old_existing.get('elements', [])}
    new_kept = {e['key']: e for e in new_existing.get('elements', [])}
    for key in sorted(set(old_kept) | set(new_kept)):
        if key not in new_kept:
            continue        # taken out, see game_existing
        elif key not in old_kept:
            blocked.append(f'在 existing 里新加了元件 {key}（existing 只列读回时已有的内容）')
        elif old_kept[key] != new_kept[key]:
            blocked.append(f'改了已有元件 {key} 的名字')
    from miliastra.native.graph_file import without_version

    for row in old_existing.get('graphs', []):
        before, after = (folder / row['source'] if 'source' in row else None for folder in (previous, source))
        if row in new_existing.get('graphs', []) and after is not None and after.is_file() and \
                without_version(before.read_text(encoding='utf-8')) != without_version(after.read_text(encoding='utf-8')):
            changes['existing_graphs'].append((row['name'], row['source']))
    old_placed = {o['key']: o for o in old_existing.get('objects', [])}
    new_placed = {o['key']: o for o in new_existing.get('objects', [])}
    for key in sorted(set(old_placed) | set(new_placed)):
        if key not in new_placed:
            continue
        if key not in old_placed:
            blocked.append(f'在 existing 里新加了物件 {key}（新物件写在 scene.objects）')
            continue
        before, after = old_placed[key], new_placed[key]
        if {k: v for k, v in before.items() if k not in TRANSFORM + LOOK} != {k: v for k, v in after.items() if k not in TRANSFORM + LOOK}:
            blocked.append(f'改了已有物件 {key} 的名字、元件或 locked')
            continue
        moved = {k: after[k] for k in TRANSFORM if before[k] != after[k]}
        if moved and before.get('locked'):
            blocked.append(f'已有物件 {key} 标了 locked，它的位置不能从这里改')
        elif moved:
            changes['existing_moved'].append((key, moved))
        if any(before.get(k) != after.get(k) for k in LOOK):
            changes['painted'].append((key, {k: after[k] for k in LOOK if k in after}))
    timing_and_spawn(old_game, new_game, changes, blocked)
    from game_existing import compare as compare_existing, load as load_existing

    changes['existing'] = compare_existing(load_existing(previous), load_existing(source), old_existing, new_existing)
    blocked += changes['existing'].pop('blocked')

    for field in ('environment', 'builder', 'spawn', 'catalogues', 'version', 'mode'):
        if old_scene.get(field) != new_scene.get(field):
            blocked.append(f'场景的 {field} 改了')
    old_elements, new_elements = _elements(previous, old_scene), _elements(source, new_scene)
    for key in set(old_kept) & set(new_kept):  # existing elements take new placements like generated ones
        old_elements.setdefault(key, {'existing': True})
        new_elements.setdefault(key, {'existing': True})
    for key in sorted(set(old_elements) | set(new_elements)):
        if key not in new_elements:
            if key not in old_kept:
                removed.append(('element', key, 'template:' + key))
        elif key not in old_elements:
            if not isinstance(new_elements[key], dict) or 'parts' not in new_elements[key]:
                blocked.append(f'新增的元件 {key} 需要可核对的零件清单')
            else:
                changes['elements_added'].append(key)
        elif _element_parts(old_elements[key]) != _element_parts(new_elements[key]):
            converted = part_changes(key, old_elements[key], new_elements[key], old_scene, new_scene)
            if converted is None:
                blocked.append(f'改了元件 {key} 的零件')
            else:
                changes['parts'].append(converted)

    shifted = old_scene.get('offset_m', [0, 0, 0]) != new_scene.get('offset_m', [0, 0, 0])
    if shifted and new_scene.get('builder'):
        blocked.append('场景脚本产生的物件不能安全地整体平移')
    old_objects, new_objects = _objects(old_scene), _objects(new_scene)
    removed += [('object', key, 'entity:' + key) for key in sorted(set(old_objects) - set(new_objects))]
    for key, obj in new_objects.items():
        if key not in old_objects:
            if 'model' in obj:
                if 'motion' in obj:
                    blocked.append(f'新增的 {key} 带有运动，可能改变同元件的其他摆放')
                if obj['model'] not in new_elements:
                    blocked.append(f'无法确认 {key} 的元件')
                changes['instances_added'].append(obj)
            else:
                changes['static_added'].append(obj)
            continue
        before = old_objects[key]
        if before.get('name') != obj.get('name'):
            blocked.append(f'改了物件 {key} 的名称')
        if before.get('motion') != obj.get('motion'):
            from miliastra.native.motion import mover
            if 'motion' in before and 'motion' in obj and 'model' in obj:
                old_move, new_move = (mover(row['motion'], row['name']) for row in (before, obj))
                def untimed(item):
                    return {**item, 'waypoints': [dict(step, seconds=None) for step in item['waypoints']]}
                if untimed(old_move) == untimed(new_move):
                    changes['retimed'].append({'key': key, 'model': obj['model'], 'before': old_move,
                                               'seconds': [p['seconds'] for p in new_move['waypoints']]})
                else:
                    blocked.append(f'改了 {key} 的运动路径或启动方式，目前可单独改时长')
            else:
                blocked.append(f'增删了 {key} 的运动')
        if {k: v for k, v in before.items() if k not in TRANSFORM + LOOK + ('name', 'motion')} != \
                {k: v for k, v in obj.items() if k not in TRANSFORM + LOOK + ('name', 'motion')}:
            blocked.append(f'改了物件 {key} 的模型或类型')
            continue
        if any(before.get(k) != obj.get(k) for k in LOOK):
            changes['painted'].append((key, {k: obj[k] for k in LOOK if k in obj}))
        a, b = _geometry(before), _geometry(obj)
        moved = {k: obj.get(k) for k in TRANSFORM if a.get(k) != b.get(k)}
        if moved or shifted:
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
    from miliastra.native.signal_update import extensions
    try:
        changes['signal_fields'] = extensions(old_game, new_game)
    except UpdateRefused as exc:
        blocked.append(str(exc))

    def triggers(game):
        return {(b.get('element'), b.get('object')): b.get('trigger') for b in game.get('behaviors', [])}

    def boxed(trigger):
        """A plain box is written here; other zones are a component of the element."""
        return bool(trigger) and set(trigger) <= {'size_m', 'offset_m'}

    old_triggers, new_triggers = triggers(old_game), triggers(new_game)
    for target, trigger in new_triggers.items():
        name = target[0] or target[1]
        if target not in old_triggers:
            if target[1] is not None:
                element = new_objects.get(name, {}).get('model')
                if name in old_objects or element not in changes['elements_added']:
                    blocked.append(f'给已有物件 {name} 新加行为会改变它的元件或其他摆放')
                elif boxed(trigger):
                    changes['triggers_added'].append((element, trigger))
            elif boxed(trigger):
                changes['triggers_added'].append((name, trigger))
        elif old_triggers[target] != trigger:
            if old_triggers[target] is None and trigger:
                if boxed(trigger):
                    element = new_objects[name]['model'] if target[1] is not None else name
                    changes['triggers_added'].append((element, trigger))
            elif target[1] is not None and boxed(old_triggers[target]) and boxed(trigger):
                element = old_objects[name]['model']
                if [o['key'] for o in new_objects.values() if o.get('model') == element] != [name]:
                    blocked.append(f'「{name}」的感应范围还关联其他物件')
                else:
                    changes['boxes'].append({'key': name, 'model': element, 'before': old_triggers[target],
                                             'after': trigger})
            elif boxed(old_triggers[target]) or boxed(trigger):
                blocked.append(f'改了 {name} 的触发区')
    # Everything the native stage makes: enemies, skills, items, controls, components. The player's own
    # variables were compared above, by the names in the description.
    from game_changes import compare, load
    from game_rules import SEQUENCE

    aside = {('variable', 'template:player', v['name']) for game in (old_game, new_game) for v in game.get('players', {}).get('variables', [])}
    if ('template:player', SEQUENCE) in player_has(level):  # a level read back may have had rules before
        aside.add(('variable', 'template:player', SEQUENCE))
    records = compare(load(previous), load(source), previous, source, aside=aside, leaving={binding for _, _, binding in removed})
    blocked += records['blocked']
    changes['records'] = records
    removed += records['removed']
    gone = {binding for _, _, binding in removed} | {'template:' + key for kind, key in changes['existing']['deleted'] if kind == 'element'}
    for element, obj in set(old_triggers) - set(new_triggers):
        if 'template:' + (element or obj + '·物件') not in gone:
            blocked.append(f'删掉了 {element or obj} 的行为')

    # Graphs: same file in both expansions compares by content; mounts must agree.
    old_graphs = read_json(previous / 'graphs.json') if (previous / 'graphs.json').exists() else {'graphs': [], 'mounts': []}
    new_graphs = read_json(source / 'graphs.json') if (source / 'graphs.json').exists() else {'graphs': [], 'mounts': []}
    old_sources = {g['source'] for g in old_graphs['graphs']}
    new_sources = {g['source'] for g in new_graphs['graphs']}
    from node_build import metadata

    for name in sorted(old_sources - new_sources):
        title = metadata(previous / name)['graph_name']
        if all(m['entity_id']['ref'] in gone for m in old_graphs['mounts'] if m['graph_name'] == title):
            removed.append(('graph', title, title))      # it goes with the thing it was hung on
        else:
            blocked.append(f'删掉了逻辑 {name}')
    changes['removed'] = removed
    old_mounts = {json.dumps(m, sort_keys=True, ensure_ascii=False) for m in old_graphs['mounts']}
    for g in new_graphs['graphs']:
        if g['source'] not in old_sources:
            changes['graphs_added'].append(g['source'])
        elif (previous / g['source']).read_bytes() != (source / g['source']).read_bytes():
            changes['graphs_replaced'].append(g['source'])
    new_mounts = [m for m in new_graphs['mounts'] if json.dumps(m, sort_keys=True, ensure_ascii=False) not in old_mounts]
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
    # Playtest cases live next to the level, not in it: only play.json changes.
    play_keys = ('case', 'regressions', 'render_checks')
    changes['play'] = any(old_game.get('ui', {}).get(k) != new_game.get('ui', {}).get(k) for k in play_keys)
    old_ui, new_ui = (g.get('ui', {}) for g in (old_game, new_game))
    if old_ui.get('case') and not new_ui.get('case'):
        blocked.append('去掉了原来的试玩检查')
    changes['routes'] = old_game.get('routes') != new_game.get('routes')
    lost = set(old_game.get('routes', {})) - set(new_game.get('routes', {}))
    if lost:
        blocked.append('缺少原来的路线 ' + '、'.join(sorted(lost)))
    retired = set(old_ui.get('regressions', {})) - set(new_ui.get('regressions', {}))
    if retired:
        blocked.append('缺少原来的回归用例 ' + '、'.join(sorted(retired)))
    if old_ui.get('render_checks') and not new_ui.get('render_checks'):
        blocked.append('去掉了原来的画面检查')
    if not blocked and (changes['routes'] or changes['play']):
        from game_history import missing_evidence
        blocked.extend(missing_evidence(old_game, new_game)[:8])
    changes['goals'] = old_game.get('goals') != new_game.get('goals')
    return {'changes': changes, 'blocked': blocked}


def _summary(changes: dict[str, Any], source: Path) -> list[str]:
    from game_rules import SEQUENCE
    from node_build import metadata

    def graph(relative: str) -> str:
        return metadata(source / relative)['graph_name']
    lines = []
    if changes['elements_added']:
        lines.append('新增元件 ' + '、'.join(changes['elements_added']))
    if changes['static_added'] or changes['instances_added']:
        lines.append('新增物件 ' + '、'.join(o['key'] for o in changes['static_added'] + changes['instances_added']))
    moved = changes['static_moved'] + changes['instances_moved'] + [key for key, _ in changes['existing_moved']]
    if moved:
        lines.append('调整物件 ' + '、'.join(moved))
    if 'spawn' in changes:
        lines.append('调整出发位置或朝向')
    if 'timer' in changes:
        before, after = changes['timer']
        lines.append(f"倒计时从 {before['seconds']} 秒改为 {after['seconds']} 秒")
    if changes['parts']:
        lines.append('调整机关外观 ' + '、'.join(c['key'] for c in changes['parts']))
    if changes['boxes']:
        lines.append('调整感应范围 ' + '、'.join(c['key'] for c in changes['boxes']))
    if changes['retimed']:
        lines.append('调整运动时长 ' + '、'.join(c['key'] for c in changes['retimed']))
    if changes['painted']:
        lines.append('换颜色或材质 ' + '、'.join(key for key, _ in changes['painted']))
    if changes['variables_added']:
        lines.append('新增玩家变量 ' + '、'.join(v['name'] for v in changes['variables_added']))
    if changes['variable_defaults']:
        lines.append('改了玩家变量初始值 ' + '、'.join(v['name'] for v in changes['variable_defaults']))
    if changes['triggers_added']:
        lines.append('新加触发区 ' + '、'.join(name for name, _ in changes['triggers_added']))
    from game_existing import lines as existing_lines

    lines += existing_lines(changes['existing'])
    lines += existing_lines({'written': [], 'deleted': [(kind, key) for kind, key, _ in changes['removed'] if kind != 'graph']})
    if changes['existing_graphs']:
        lines.append('改已有节点图 ' + '、'.join(name for name, _ in changes['existing_graphs']))
    lines += [line for line in changes['records']['lines'] if not line.endswith(SEQUENCE)]
    for name, fields in changes.get('signal_fields', {}).items():
        lines.append(f"为 {name} 追加消息字段 " + '、'.join(fields))
    if changes['graphs_replaced']:
        lines.append('更新逻辑 ' + '、'.join(graph(g) for g in changes['graphs_replaced']))
    if changes['graphs_added']:
        lines.append('新增逻辑 ' + '、'.join(graph(g) for g in changes['graphs_added']))
    if changes['screen']:
        lines.append('更新界面脚本 ' + changes['screen']['mapping'])
    if changes.get('play'):
        lines.append('更新试玩用例')
    if changes.get('routes'):
        lines.append('更新路线')
    if changes.get('goals'):
        lines.append('更新试玩胜负条件')
    return lines


def update(description: str | Path, previous: str | Path, out: str | Path, *,
           base: str | Path | None = None, review: str | Path | None = None, decisions=None) -> dict[str, Any]:
    """Write the difference between the previous build's description and DESCRIPTION into BASE (default: the previous level)."""
    destination = Path(out).absolute()
    with output_directory(destination) as stage:
        return _update(Path(description).resolve(), Path(previous).resolve(), stage, destination, base, review, decisions)


def _update(description, previous, out, destination, base, review, decisions):
    from game_history import archive_sources, read_snapshot
    from game_build import BASELINE, NATIVE_FIELDS, expand, keep_baseline
    from game_changes import resolved, touched_since
    from game_existing import KNOWN, delete as delete_existing, opened, write as write_existing
    from level_authoring import replace_lua, with_template_alias
    from miliastra.native.bindings import Bindings, bindings_for_gil
    from miliastra.native.components import Problem
    from miliastra.native.core import apply, audit

    for needed in ('level/' + BASELINE, 'level/level.gil', 'level/bindings.json'):
        if not (previous / needed).is_file():
            raise ValueError(f'上次的制作目录里缺少 {needed}；请传 produce 游戏描述得到的输出目录')
    base_path = Path(base).resolve() if base else previous / 'level' / 'level.gil'
    snapshot = read_snapshot(previous)
    parent = snapshot[0]['level.gil']
    original = raw = base_path.read_bytes() if base else parent
    original_sha = sha(raw)
    work = Path(tempfile.mkdtemp(prefix='game-update-'))
    try:
        # Compare with what the previous level was made from, not with previous/source, which the creator may have edited.
        baseline = work / 'built'
        archive_sources(snapshot[0][BASELINE], baseline)
        source = work / 'source'
        applied = []
        candidate = read_json(description)
        earlier = read_json(baseline / 'game.json')
        if earlier.get('intent'):
            from game_history import validate_intent
            validate_intent(candidate.get('intent', {}))
            candidate['intent'] = {**earlier['intent'], **candidate.get('intent', {})}
        if review:
            candidate, applied = apply_review(candidate, previous, review, read_json(baseline / 'game.json'), raw)
        expand(description, source, baseline, candidate=candidate)
        result = plan(baseline, source, raw)
        changes, blocked = result['changes'], result['blocked']
        if blocked:
            raise UpdateRefused('这些改动不能直接写进现有关卡：' + '；'.join(blocked)
                                + '。未写入。请保留已有改动和检查，缩小变更范围后重试。')
        summary = _summary(changes, source)
        if not summary:
            raise UpdateRefused('新描述和上次相比没有可写入的改动')

        # Keys of the previous build, kept only where the same object is still in this level.
        previous_ids = {name: row['id'] for name, row in json.loads(snapshot[0]['bindings.json'])['bindings'].items()}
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
        layout = read_json(source / 'scene.json')
        # New placements of elements the level already had are written where the description puts them;
        # the scene build only knows the elements it makes itself.
        kept_elements = {e['key'] for e in read_json(source / 'game.json').get('existing', {}).get('elements', [])}
        from miliastra.native.scene import vector
        offset = vector(layout.get('offset_m', [0, 0, 0]), 'Scene offset')
        direct = {o['key']: {'position_m': [v + d for v, d in zip(vector(o['position_m'], o['key']), offset)],
                             'rotation_deg': o.get('rotation_deg', [0, 0, 0])}
                  for o in layout.get('objects', []) if o.get('model') in kept_elements}
        if direct:
            layout['objects'] = [o for o in layout['objects'] if o['key'] not in direct]
            for field in ('models', 'builder'):
                if isinstance(layout.get(field), str):
                    layout[field] = str(source / layout[field])
            write_json(work / 'scene-build.json', layout)
        if layout.get('objects') or layout.get('models') or layout.get('builder'):
            build_scene(work / 'scene-build.json' if direct else source / 'scene.json', scene_dir)
            built = {row['key']: row for row in read_json(scene_dir / 'scene-resources.json')['objects']}
            placed = {row['key']: row for row in read_json(scene_dir / 'model-instances.json')['instances']} \
                if (scene_dir / 'model-instances.json').exists() else {}
        else:  # a level read back with nothing new placed yet
            scene_dir.mkdir()
            built, placed = {}, {}
        placed.update(direct)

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

        if changes['elements_added']:
            from miliastra.native.model_gia import add_elements_to_gil, normalize
            # Append only the new definitions. Replacing the library would also
            # replace hand-edited parts on every existing placement.
            wanted = set(changes['elements_added'])
            expanded = read_json(source / 'scene.json')
            selected = [e for e in normalize(read_json(source / expanded['models'])) if e['key'] in wanted]
            if len(selected) != len(wanted) or {e['key'] for e in selected} != wanted:
                raise UpdateRefused('新元件的清单与场景不一致')
            raw, made = add_elements_to_gil(raw, selected)
            for key, value in made.items():
                bindings.add('template', key, value)

        operations = [retime_operation(change, raw, ident) for change in changes['retimed']]
        for key, moved in changes['existing_moved']:
            operations.append({'op': 'set_entity_transform', 'section': 5, 'entity_id': ident('entity:' + key), **moved})
        for key in changes['static_moved']:
            operations.append({'op': 'set_object_transform', 'section': 5, 'entity_id': ident('entity:' + key),
                               **{k: built[key][k] for k in TRANSFORM}})
        for key in changes['instances_moved']:
            operations.append({'op': 'set_entity_transform', 'section': 5, 'entity_id': ident('entity:' + key),
                               'position_m': placed[key]['position_m'], 'rotation_deg': placed[key]['rotation_deg']})
        for key, look in changes['painted']:
            operations.append({'op': 'set_object_look', 'section': 5, 'entity_id': ident('entity:' + key), **look})
        alive = {e['key'] for e in read_json(source / 'game.json').get('existing', {}).get('elements', []) if e.get('creature')}
        for made, op in ((False, 'instantiate_object_templates'), (True, 'place_creatures')):
            rows = [{'key': o['key'], 'name': o.get('name', o['key']), 'template_id': ident('template:' + o['model']),
                     'position_m': placed[o['key']]['position_m'], 'rotation_deg': placed[o['key']]['rotation_deg']}
                    for o in changes['instances_added'] if (o['model'] in alive) is made]
            if rows:
                operations.append({'op': op, 'instances': rows})
        defaults = {'integer': 0, 'boolean': False, 'float': 0.0, 'string': ''}
        new_variables = [{'name': v['name'], 'type': v['type'], 'default': v.get('default', defaults[v['type']])}
                         for v in changes['variables_added']]
        if new_variables:
            operations.append({'op': 'add_native_variables', 'template_id': ident('template:player'), 'variables': new_variables})
        for var in changes['variable_defaults']:
            operations.append({'op': 'set_custom_variable_default', 'section': 4, 'entity_id': ident('template:player'),
                               'name': var['name'], 'value': var.get('default', defaults[var['type']])})
        for name, trigger in changes['triggers_added']:
            operations.append({'op': 'add_box_trigger', 'section': 4, 'entity_id': ident('template:' + name), **trigger})
        records = changes['records']
        if records['changed']:
            touched = touched_since(records['changed'], parent, raw, ident)
            if touched:
                raise UpdateRefused('这些内容在编辑器里又改过，照新描述写会盖掉那些改动：' + '、'.join(touched) + '。请把编辑器里的改动写进描述，或在编辑器里直接改。')
        operations += resolved(records['operations'], ident)
        for name, relative in changes['existing_graphs']:
            _rebase_graph(name, source / relative, parent, raw)
            operations.append({'op': 'edit_graph', 'source': relative})
        from node_build import metadata
        merge = Merge(parent, original, snapshot[1], decisions, previous_ids)
        adjustments = list(adjusted_operations(raw, merge, ident, changes))
        operations.extend(adjustments)
        screens = {}
        if screen := changes['screen']:
            code = (source / screen['source']).read_bytes()
            if screen['alias']:
                code = with_template_alias(code, screen['alias'], _alias_indices(raw, screen['mapping'], screen['alias']))
            screens[screen['mapping']] = sha(code)
        merge.reconcile(baseline, source, operations, screens,
                        {metadata(source / relative)['graph_name'] for relative in changes['graphs_replaced']})
        native_report = None
        if operations:
            # The level may already carry findings from the editor or an earlier tool; keep those, add none.
            spec = {'schema': 2, 'base_sha256': sha(raw), 'allowed_top_level_fields': NATIVE_FIELDS,
                    'existing_issues': 'keep', 'operations': operations}
            raw, native_report = apply(raw, spec, source, bindings=bindings)
            bindings.merge(native_report.get('bindings', {}).get('bindings', {}))

        # The parent GIL is the checked authority. Never copy or compile a directory
        # of extra files someone may have put beside an old generated signal.
        resources = work / 'resources'
        if changes['signal_fields']:
            from miliastra.native.signal_update import prepare
            raw = prepare(raw, parent, baseline, source, changes['signal_fields'],
                          {metadata(source / path)['graph_name'] for path in changes['graphs_replaced']},
                          screen, resources)
        else:
            from game_read import signal_resources
            signal_resources(raw, resources)
        graph_report, targets = None, []
        if changes['graphs_replaced'] or changes['graphs_added']:
            from level_inventory import inspect_file
            from node_build import build as build_graphs, metadata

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
            spec = {'schema': 1, 'graphs': [{'source': str(source / g), 'scope': 'server'}
                                             for g in changes['graphs_replaced'] + changes['graphs_added']],
                    'formats': ['gia', 'gil'], 'base_gil': str(work / 'base.gil'),
                    'bindings': str(work / 'bindings.json')}
            if resources.is_dir():
                spec['project_resources'] = str(resources)
            if replace:
                spec['replace_graphs'] = replace
            if mounts:
                spec['mounts'] = mounts
            write_json(work / 'graphs-update.json', spec)
            graph_report = build_graphs(work / 'graphs-update.json', work / 'graphs')
            raw = (work / 'graphs' / 'level.gil').read_bytes()
            from miliastra.client.signal_binding import bind_protocol
            written = {g['id'] for g in read_json(graph_report['report'])['graphs']}
            raw, targets = bind_protocol(raw, read_json(source / 'job.json'), graph_ids=written)

        if screen:
            raw = replace_lua(raw, screen['mapping'], code)

        known = json.loads(snapshot[0].get(KNOWN, b'{}'))
        existing_changes = changes['existing']
        if existing_changes['written'] or existing_changes['deleted'] or changes['removed']:
            try:
                raw = write_existing(opened(raw, bindings.ids, known), existing_changes)
                if existing_changes['deleted'] or changes['removed']:
                    level = opened(raw, bindings.ids, known)
                    wanted = _leaving(level, existing_changes, changes['removed'], previous_ids, baseline)
                    _protect_deletions(level, wanted, parent, original, merge.preserved)
                    out_of = {(kind, level.records.get((kind, key))) for kind, key in wanted}
                    raw = delete_existing(level, wanted)
                    left = _identities(raw)
                    bindings.ids = {n: i for n, i in bindings.ids.items() if (n.partition(':')[0], i) in left}
                    known = {kind: {key: number for key, number in rows.items() if (kind, number) not in out_of} for kind, rows in known.items()}
            except Problem as error:
                raise UpdateRefused(str(error)) from None

        verify_retiming(raw, changes['retimed'], ident)
        verify_adjustments(raw, adjustments, changes, ident)
        checked = audit(raw)
        if checked['status'] != 'passed':
            # What the level already had when it came is the creator's; the update may add nothing.
            def found(report):
                return Counter((field, json.dumps(row, sort_keys=True, ensure_ascii=False))
                               for field in ('issues', 'unresolved') for row in report[field])

            if found(checked) - found(audit(original)):
                raise ValueError('写入后的原生审计没有通过，未保存结果')
        from capabilities import doctor
        from miliastra.client.final import inspect_outputs, require_valid, startup

        level_dir = out / 'level'
        level_dir.mkdir()
        probe = level_dir / 'level.gil'
        probe.write_bytes(raw)
        # A read-back project can contain other people's scripts. Only start the screen
        # supplied by this game's description. Leave unrelated embedded mappings alone.
        mappings = [script['name'] for script in read_json(source / 'level.json').get('scripts', [])]
        _, client = inspect_outputs(level_dir, mappings=mappings)
        require_valid(client)
        started = startup(level_dir, doctor, mappings=mappings)
        cases = 'not_applicable'
        if (source / 'play.json').is_file():
            # Same playtest case and regression cases as a fresh build, on the updated level.
            from beyond_backend import run as run_beyond

            mapping = source / 'ui' / 'component-map.json'
            run_beyond(source / 'play.json', None, level_dir / 'beyond', final_gil=probe,
                       component_map=read_json(mapping) if mapping.is_file() else None)
            cases = 'passed'
        _mark_graphs(source, raw)
        shutil.copytree(source, out / 'source')
        if sha_file(probe) != sha(raw):
            raise UpdateRefused('检查期间成品发生变化，未保存结果')
        keep_baseline(source, level_dir)
        shutil.copytree(scene_dir, level_dir / 'scene')
        if resources.is_dir():
            shutil.copytree(resources, level_dir / 'protocol-graph-resources')
        write_json(level_dir / 'bindings.json', bindings_for_gil(raw, bindings))
        if known:
            write_json(level_dir / KNOWN, known)
        write_json(level_dir / 'native-audit.json', checked)
        if targets:
            write_json(level_dir / 'protocol-client-targets.json', targets)
        from game_build import write_play
        from game_play import trial

        write_play(out / 'source', level_dir)
        game = read_json(out / 'source' / 'game.json')
        tried = trial(level_dir / 'level.gil', game.get('goals'), game.get('routes'), base=base_path)
        report = {'schema': 1, 'kind': 'miliastra-game-update', 'status': 'passed',
                  'base': str(base_path), 'base_sha256': original_sha, 'level_sha256': sha(raw),
                  'changes': summary, 'keys_missing_in_base': gone,
                  'preserved': merge.preserved, 'decisions': merge.applied,
                  'native_operations': [op['op'] for op in (native_report or {}).get('operations', [])],
                  'graphs_written': [Path(g).name for g in changes['graphs_replaced'] + changes['graphs_added']],
                  'checks': {'native_audit': checked['status'], 'playtest_cases': cases, 'client_check': client['status'],
                             'client_startup': 'passed' if started else 'not_applicable', 'checked_mappings': mappings,
                             'editor': 'not_checked', 'host': 'not_checked'},
                  'trial': tried, 'output_directory': str(destination / 'level')}
        if applied:
            report['review_applied'] = applied
        if sha_file(base_path) != original_sha:
            raise UpdateRefused('写入期间原关卡已更改，请按当前版本重试')
        write_json(level_dir / 'update-report.json', report)
        from game_delivery import seal
        if read_snapshot(previous)[0] != snapshot[0]:
            raise UpdateRefused('制作期间上一版发生变化，请重新比对')
        deliver = seal(out, kind=report['kind'], parent=original_sha, signal_fields=changes['signal_fields'],
                       revision={'snapshot': snapshot, 'base': original, 'changes': summary,
                                 'preserved': merge.preserved, 'decisions': merge.applied})
        report.update({k: deliver[k] for k in ('version', 'playtest', 'playtest_unavailable', 'signal_receipts') if k in deliver})
        return report
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _protect_deletions(level, wanted, parent, current, preserved):
    """Compare the two inputs, before this update's own writes. Deleting a whole record touches every field."""
    from miliastra.native.core import model
    from miliastra.native.readback import Level

    if parent == current and not preserved:
        return
    pair = [Level(data) for data in (parent, current)] if parent != current else []
    graphs = None
    for kind, key in wanted:
        if kind == 'graph':
            if graphs is None:
                graphs = [{g['id']: g for g in model(data)['graphs']} for data in (parent, current)]
            rows = [by_id.get(level.graphs[key], {}) for by_id in graphs]
            changed = rows[0].get('raw') != rows[1].get('raw') or 'graph/' + rows[1].get('name', '') in preserved
        elif (kind, key) in level.records:
            number = level.records[kind, key]
            table = level.view(kind, key)[2]
            changed = bool(pair) and pair[0].tables[table].get(number) != pair[1].tables[table].get(number)
            if kind == 'object' and any(name.startswith(f'entity/{number}/') for name in preserved):
                changed = True
        else:
            continue  # delete_existing reports missing records.
        if changed:
            raise UpdateRefused(f'「{key}」已在当前关卡里另行修改，不能按旧描述直接删除。请先重新读回当前关卡')


def _leaving(level, existing: dict[str, Any], removed: list[tuple[str, str, str]], ids: dict[str, int], baseline: Path) -> list[tuple[str, str]]:
    """The records of the level that go: (kind, key) with the keys LEVEL has for them."""
    from miliastra.native.core import model
    from miliastra.native.graph_edit import target
    from miliastra.native.graph_words import Words

    wanted = list(existing['deleted'])
    contents = model(level.data) if existing['graphs'] or any(kind == 'graph' for kind, *_ in removed) else None
    for key, file in existing['graphs'].items():
        level.graphs[key] = target((baseline / file).read_text(encoding='utf-8'), Words(contents))['id']
    keys = {(kind, number): key for (kind, key), number in level.records.items()}
    for kind, key, binding in removed:
        if kind == 'graph':
            found = [graph['id'] for graph in contents['graphs'] if graph['id'] == ids.get(binding) or graph['name'] == binding]
            if len(found) == 1:
                level.graphs[key] = found[0]
                wanted.append((kind, key))
            continue
        for one in ('item', 'equipment') if kind == 'item' else (kind,):
            if (one, ids.get(binding)) in keys:      # otherwise the creator has taken it out already
                wanted.append((one, keys[one, ids[binding]]))
    return wanted


def _rebase_graph(name: str, path: Path, before: bytes, now: bytes) -> None:
    """Mark an edited graph file as belonging to the level it goes into, if the graph is still the one it was read from."""
    from miliastra.native.core import model
    from miliastra.native.graph_edit import target
    from miliastra.native.graph_file import with_version
    from miliastra.native.graph_words import Words

    code = path.read_text(encoding='utf-8')
    old, new = (target(code, Words(model(data))) for data in (before, now))
    if old['raw'] != new['raw']:
        raise UpdateRefused(f'节点图 {name} 在现在的关卡里又改过，照旧代码写回会盖掉那些改动。请重新读回这个关卡再改。')
    path.write_text(with_version(code, new), encoding='utf-8', newline='\n')


def _mark_graphs(source: Path, level: bytes) -> None:
    """The graph files kept with the result belong to the level as written."""
    from miliastra.native.core import model
    from miliastra.native.graph_edit import target
    from miliastra.native.graph_file import with_version
    from miliastra.native.graph_words import Words

    files = [source / row['source'] for row in read_json(source / 'game.json').get('existing', {}).get('graphs', []) if 'source' in row]
    if not files:
        return
    words = Words(model(level))
    for path in filter(Path.is_file, files):
        code = path.read_text(encoding='utf-8')
        path.write_text(with_version(code, target(code, words)), encoding='utf-8', newline='\n')


def player_has(data: bytes) -> set[tuple[str, str]]:
    """The variables players of the level have, whoever wrote them."""
    from level_inventory import container, fields, unique, vals
    from miliastra.native.core import get
    from miliastra.native.variables import read as read_variables

    _, root = container(data)
    players = {get(row, 1, 0) for row in vals(fields(unique(root, 4, default=b'')), 1) if get(row, 2, 0) == 1000000}
    return {('template:player', r['name']) for r in read_variables(root)['records'] if r['section'] == 4 and r['entity_id'] in players}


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


def apply_review(description, previous, review, baseline, level):
    """Return a candidate only. Relative references still resolve beside the original draft."""
    from copy import deepcopy
    from joint_simulator import script_from_gil
    from miliastra.client.component_review import verify_map
    from miliastra.client.components import revise
    from miliastra.client.regressions import add_regressions

    export = read_json(review)
    kinds = [k for k in ('edits', 'additional_regressions') if k in export]
    if set(export) - {'base_script_sha256', 'edits', 'additional_regressions'} or len(kinds) != 1 \
            or 'base_script_sha256' not in export:
        raise ValueError('复盘导出需要是复盘页导出的组件修改或新增用例文件')
    play = previous / 'level' / 'play.json'
    if not play.is_file() or 'component_map' not in read_json(play):
        raise ValueError('上次的制作里没有界面组件，复盘导出用不上')
    playback = read_json(play)
    if playback['component_map']['script_sha256'] != export['base_script_sha256']:
        raise ValueError('这份复盘导出来自另一版界面脚本；请在复盘页切到 --from 这一版再导出')
    code, _ = script_from_gil(level, playback['scripts'][0]['mapping'])
    verify_map(playback['component_map'], playback['gil']['sha256'], code)
    game = deepcopy(description)
    ui = game.get('ui', {})
    if 'components' not in ui:
        raise ValueError('游戏描述的 ui 里没有 components')
    if kinds == ['edits']:
        components = baseline['ui']['components']
        edits = {'edits': export['edits']}
        target = revise(revise(None, {'components': components}), edits)
        revised = revise(revise(None, {'components': ui['components']}), edits)
        for name in export['edits']:
            before = components['instances'].get(name)
            current = ui['components']['instances'].get(name)
            if before != current and current != target['instances'].get(name) and revised['instances'].get(name) != current:
                # A separate parameter may have changed; compare only leaves the review overwrites.
                _check_review_change(name, before, current, revised['instances'].get(name))
        ui['components']['instances'] = revised['instances']
        done = ['组件参数 ' + '、'.join(sorted(export['edits']))]
    else:
        ui['regressions'] = add_regressions(ui.get('regressions', {}), export['additional_regressions'])
        done = ['回归用例 ' + '、'.join(sorted(export['additional_regressions']))]
    return game, done


def _check_review_change(name, before, current, revised):
    if before == current or current == revised:
        return
    if isinstance(current, dict) and isinstance(revised, dict) and (before is None or isinstance(before, dict)):
        if (before or {}).get('type') == current.get('type'):
            for key in current.keys() | revised.keys():
                _check_review_change(f'{name}.{key}', (before or {}).get(key), current.get(key), revised.get(key))
            return
    raise UpdateRefused(f'复盘与手稿冲突：{name} 已从 {before!r} 改为 {current!r}，复盘想改为 {revised!r}')


def is_update(value: Any) -> bool:
    return isinstance(value, dict) and value.get('schema') == UPDATE_SCHEMA


def from_job(path: str | Path, out: str | Path) -> dict[str, Any]:
    """A small job file names the new description, the previous build and the level to write into."""
    from authoring_io import resolve

    path = Path(path).resolve()
    job = read_json(path)
    unknown = set(job) - {'schema', 'description', 'previous', 'base', 'review', 'decisions'}
    missing = {'description', 'previous'} - set(job)
    if unknown or missing:
        raise ValueError('更新任务写 description（新游戏描述）、previous（上次的制作目录），'
                         '可选 base（现在的关卡 GIL）和 review（复盘页的导出）')
    description, previous = resolve(path.parent, job['description']), resolve(path.parent, job['previous'])
    return update(description, previous, out, base=resolve(path.parent, job['base']) if job.get('base') else None,
                  review=resolve(path.parent, job['review']) if job.get('review') else None, decisions=job.get('decisions'))


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description='游戏描述：出整关、读回已有关卡、把改动写回关卡')
    sub = parser.add_subparsers(dest='operation', required=True)
    build = sub.add_parser('build', help='按游戏描述出一个完整关卡')
    build.add_argument('description')
    build.add_argument('--out', required=True)
    change = sub.add_parser('update', help='把新描述相对上次的改动写进现有关卡')
    change.add_argument('description')
    change.add_argument('--from', dest='previous', required=True, help='上次 build 或 read 的输出目录')
    change.add_argument('--base', help='现在的关卡，例如从编辑器重新导出的 GIL（默认用上次的关卡）')
    change.add_argument('--review', help='复盘页导出的组件修改或新增用例，仅写入新版本的 source/game.json')
    change.add_argument('--decide', action='append', help='仅采纳已核对且符合明确意图的本次冲突选择，可重复')
    change.add_argument('--out', required=True)
    reading = sub.add_parser('read', help='把已有关卡读回成游戏描述，之后用 update 写回改动')
    reading.add_argument('level', help='关卡 GIL，编辑器导出的或其他工具做的都可以')
    reading.add_argument('--name', help='关卡名，默认用文件名')
    reading.add_argument('--out', required=True, help='新目录')
    opening = sub.add_parser('resume', help='读取作品版本、已保留的改动、旧版差异和本地未制作的草稿')
    opening.add_argument('folder')
    opening.add_argument('--sources', action='store_true', help='包含两版描述和自包含的界面脚本')
    feedback = sub.add_parser('feedback', help='核对试玩反馈来自哪一版，有记录时在原版复现操作')
    feedback.add_argument('folder')
    feedback.add_argument('recording')
    feedback.add_argument('--compare', action='store_true', help='用新版目录对照紧邻上一版的操作，先复现原结果')
    feedback.add_argument('--out', required=True)
    trying = sub.add_parser('play', help='试玩：把关卡从头玩到尾，再按写好的路线走，报告走不到的结局、出错的节点、没有运行的图和没走通的路线')
    trying.add_argument('level', help='关卡 GIL，或者 build、update 的输出目录')
    trying.add_argument('--goals', help='怎样算赢和输的 JSON，默认用游戏描述里的 goals')
    trying.add_argument('--routes', help='要走的路线 JSON，默认用游戏描述里的 routes')
    trying.add_argument('--players', type=int, help='几个人玩，默认按关卡要求的最少人数')
    trying.add_argument('--seconds', type=float, default=900, help='每一遍最多玩多久（关卡里的秒数）')
    trying.add_argument('--budget', type=float, default=45, help='一共最多花多久（秒）')
    trying.add_argument('--out', help='完整报告写到这个 JSON')
    trying.add_argument('--open', action='store_true', help='在本机浏览器里亲手玩：关卡在电脑上运行，页面画白盒、脚本文字和按钮')
    trying.add_argument('--port', type=int, default=0, help='--open 用的本机端口，默认自动挑选')
    trying.add_argument('--no-browser', action='store_true', help='--open 时只打印地址，不自动打开浏览器')
    args = parser.parse_args(argv)
    if args.operation == 'play' and args.open:
        from game_play import open_page

        return open_page(args.level, port=args.port, browser=not args.no_browser)
    if args.operation == 'play':
        from game_play import play

        report = play(args.level, args.out, goals=args.goals, routes=args.routes, seconds=args.seconds, budget=args.budget, players=args.players)
        return {key: report[key] for key in ('status', 'error', 'level', 'found', 'plays', 'nodes', 'left_out') if key in report}
    if args.operation == 'feedback':
        from miliastra.client.feedback import review
        return review(args.folder, args.recording, args.out, compare=args.compare)
    if args.operation == 'resume':
        from game_history import resume
        return resume(args.folder, include_sources=args.sources)
    if args.operation == 'read':
        from game_read import read

        return read(args.level, args.out, name=args.name)
    if args.operation == 'build':
        from production_core import produce, produce_summary

        return produce_summary(produce(args.description, args.out))
    return update(args.description, args.previous, args.out, base=args.base, review=args.review, decisions=args.decide)

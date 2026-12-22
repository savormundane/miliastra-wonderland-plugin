"""One game description in, one complete level out.

A game description names everything by key: the scene (objects, elements, terrain),
what objects do (trigger zones and the logic that runs on them), player variables,
signals from the server to each player's screen, and the screen itself. This module
turns it into the staged production configs, writes them to OUT/source so they stay
readable and editable, and runs the production chain into OUT/level. Nothing in the
description is a numeric ID; the chain resolves keys after it has created the objects.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from authoring_io import read_json, resolve


def schema(value: Any, allowed: tuple, required: tuple = (), label: str = '游戏描述') -> None:
    """Name the section and the exact keys, so whoever writes the description can fix it in one go."""
    from authoring_io import field_problems

    shown = {k: v for k, v in value.items() if k != 'schema'} if isinstance(value, dict) else value
    problem = field_problems(shown, tuple(a for a in allowed if a != 'schema'), tuple(r for r in required if r != 'schema'))
    if problem:
        raise ValueError(f'{label}：{problem}')

SCHEMA = 'miliastra-game/v1'
VERSION, MODE = '7.2', 'beyond'
# A fresh level carries nothing to protect, so the stages may write every section they own.
NATIVE_FIELDS = [4, 5, 6, 7, 9, 11, 12, 15, 16, 27]


def spawn_point() -> int:
    """The one preset point a generated level has, which its spawn refers to (platform LEVEL_SETTINGS)."""
    import platform_schema

    for field in platform_schema.LEVEL_SETTINGS:
        if field[0] == 5:  # preset points
            return next(row[2] for row in field[2][0][2] if row[0] == 1)
    raise ValueError('生成的关卡没有出生预设点')
GRAPH_FIELDS = [4, 5, 6, 10, 11, 35]
VARIABLE_TYPES = ('integer', 'boolean', 'float', 'string')
SIGNAL_TYPES = ('integer', 'number', 'boolean', 'string', 'vector3', 'guid', 'entity', 'prefab_id', 'config_id')
CONTROL_KINDS = ('text', 'image', 'area', 'container', 'button')


def is_game(value: Any) -> bool:
    return isinstance(value, dict) and value.get('schema') == SCHEMA


def _write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def _copy(source: Path, target: Path) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    return target.name


def _graph_name(path: Path) -> str:
    from node_build import metadata

    meta = metadata(path)
    if meta.get('graph_type') != 'server':
        raise ValueError(f'{path.name}：挂到物件、玩家或关卡上的逻辑须是服务端图（graph_type: server）')
    return meta['graph_name']


def _key(value: Any, label: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r'[^\s:]{1,64}', value):
        raise ValueError(f'{label} 须是 1–64 个字符、不含空格和冒号的名字')
    return value


def expand(path: str | Path, source_dir: str | Path) -> dict[str, Any]:
    """Write the staged configs for a game description into source_dir and return the job."""
    path = Path(path).resolve()
    base = path.parent
    game = read_json(path)
    original = json.loads(json.dumps(game))
    schema(game, ('schema', 'name', 'scene', 'existing', 'spawn', 'players', 'behaviors', 'logic', 'signals', 'ui'), ('schema', 'name'))
    if not isinstance(game['name'], str) or not game['name'].strip():
        raise ValueError('游戏描述需要 name')
    out = Path(source_dir)
    out.mkdir(parents=True, exist_ok=False)
    logic_dir = out / 'logic'
    copied: dict[Path, str] = {}

    def take(value: Any, label: str, folder: Path) -> str:
        if not isinstance(value, str):
            raise ValueError(f'{label} 须是文件路径')
        src = resolve(base, value)
        if not src.is_file():
            raise ValueError(f'找不到 {label}：{value}')
        if src not in copied:
            name = src.name
            if (folder / name).exists():
                name = f'{len(copied)}-{name}'
            copied[src] = f'{folder.name}/{_copy(src, folder / name)}'
        return copied[src]

    # Scene: the layout format of `scene build`, with version and mode set here.
    # A game that lives on the screen alone, like a board game, has no scene.
    scene = game.setdefault('scene', {'objects': []})
    original.setdefault('scene', {'objects': []})
    if isinstance(scene, str):
        scene_path = resolve(base, scene)
        scene = read_json(scene_path)
        scene_base = scene_path.parent
    else:
        scene_base = base
    if not isinstance(scene, dict) or not isinstance(scene.get('objects', []), list):
        raise ValueError('scene 须是布局对象或布局文件路径')
    scene = {k: v for k, v in scene.items() if k not in ('schema', 'version', 'mode', 'name')}
    if isinstance(scene.get('models'), str):
        scene['models'] = take(str(resolve(scene_base, scene['models'])), 'scene.models', out / 'models')
    elif isinstance(scene.get('models'), dict):
        _write(out / 'models' / 'models.json', scene['models'])
        scene['models'] = 'models/models.json'
    object_keys = {o.get('key') for o in scene.get('objects', []) if isinstance(o, dict)}
    element_keys: set[str] = set()
    model_spec = None
    if scene.get('models'):
        models = scene['models']
        model_path = out / models
        if model_path.suffix == '.json':
            model_spec = read_json(model_path)
            if 'parts' in model_spec:
                model_spec = {'schema': 1, 'elements': [{'key': 'model', 'name': model_spec.get('name', '白盒模型'),
                                                         'parts': model_spec['parts']}]}
            element_keys = {e.get('key') for e in model_spec.get('elements', [])}
        else:
            element_keys = {Path(models).stem}
    else:
        model_spec = {'schema': 1, 'elements': []}

    # What a level read back with `game read` already holds: named here so the rest can refer to it,
    # never built again. Only `game update` writes a description that has it.
    existing = game.get('existing', {})
    schema(existing, ('elements', 'objects', 'graphs'), (), 'existing')
    for row in existing.get('graphs', []):
        schema(row, ('name', 'source', 'composite'), ('name',), 'existing.graphs')
        # A description kept away from its files leaves the graphs as they were.
        if 'source' in row and resolve(base, row['source']).is_file():
            _copy(resolve(base, row['source']), out / 'graphs' / Path(row['source']).name)
    taken_graphs = {row['name'] for row in existing.get('graphs', []) if not row.get('composite')}  # new logic avoids these names

    def fresh(name: str) -> str:
        n, candidate = 1, name
        while candidate in taken_graphs:
            n += 1
            candidate = f'{name}{n}'
        taken_graphs.add(candidate)
        return candidate
    for row in existing.get('elements', []):
        schema(row, ('key', 'name', 'static', 'trigger'), ('key',), 'existing.elements')
        key = _key(row['key'], 'existing.elements.key')
        if key in element_keys:
            raise ValueError(f'元件名 {key} 重复')
        element_keys.add(key)
    existing_elements = {row['key']: row for row in existing.get('elements', [])}
    for row in existing.get('objects', []):
        schema(row, ('key', 'name', 'element', 'official', 'position_m', 'rotation_deg', 'scale', 'locked'),
               ('key', 'position_m', 'rotation_deg', 'scale'), 'existing.objects')
        key = _key(row['key'], 'existing.objects.key')
        if key in object_keys:
            raise ValueError(f'物件名 {key} 重复')
        if ('element' in row) == ('official' in row):
            raise ValueError(f'existing.objects 的 {key} 须写 element（摆的是哪个已有元件）或 official（官方物件编号）之一')
        if 'element' in row and row['element'] not in existing_elements:
            raise ValueError(f"existing.objects 的 {key}：existing.elements 里没有元件 {row['element']}")
        object_keys.add(key)
    existing_objects = {row['key'] for row in existing.get('objects', [])}

    # Static scenery cannot carry triggers or logic in the editor. An object that has a behaviour
    # becomes its own one-part element, placed where it stood, so it can.
    acting = {b.get('object') for b in game.get('behaviors', []) if isinstance(b, dict)} - {None}
    converted = []
    for obj in scene.get('objects', []):
        if not isinstance(obj, dict) or obj.get('key') not in acting or 'model' in obj:
            continue
        if model_spec is None:
            raise ValueError(f"物件 {obj['key']} 要挂行为，但元件写在建模脚本里；请把它做成元件再在 behaviors 里用 element")
        element = obj['key'] + '·物件'
        if element in element_keys:
            raise ValueError(f'元件名 {element} 已被占用')
        part = {k: obj[k] for k in ('shape', 'template_id', 'scale', 'color', 'opacity', 'blend', 'solid', 'rotation_deg')
                if k in obj}
        model_spec['elements'].append({'key': element, 'name': obj.get('name', obj['key']), 'parts': [part]})
        element_keys.add(element)
        placed = {k: obj[k] for k in ('key', 'name', 'position_m', 'motion') if k in obj}
        obj.clear()
        obj.update(placed, model=element)
        converted.append(element)
    if converted:
        # The creator's own element file stays as it was; the extra one-part elements go beside it.
        _write(out / 'models' / 'with-objects.json', model_spec)
        scene['models'] = 'models/with-objects.json'
    _write(out / 'scene.json', {'schema': 1, 'name': game['name'], 'version': VERSION, 'mode': MODE, **scene})

    operations: list[dict[str, Any]] = []
    mounts: list[dict[str, Any]] = []
    graphs: list[dict[str, Any]] = []
    graph_names: dict[str, str] = {}

    def mount(logic: Any, label: str, section: int, ref: str) -> None:
        files = [logic] if isinstance(logic, str) else logic
        if not isinstance(files, list) or not files:
            raise ValueError(f'{label}.logic 须是一个或多个服务端图文件')
        for item in files:
            relative = take(item, f'{label}.logic', logic_dir)
            if relative not in graph_names:
                graph_names[relative] = _graph_name(out / relative)
                if graph_names[relative] in taken_graphs:
                    raise ValueError(f'{label}：关卡里已经有叫 {graph_names[relative]} 的节点图，新逻辑请换个 graph_name')
                graphs.append({'source': relative, 'scope': 'server'})
            mounts.append({'graph_name': graph_names[relative], 'section': section, 'entity_id': {'ref': ref}})

    # Players: variables live on the player template; logic mounted there runs once per player.
    players = game.get('players', {})
    schema(players, ('variables', 'logic', 'timer'), (), 'players')
    variables = players.get('variables', [])
    if variables:
        for item in variables:
            schema(item, ('name', 'type', 'default'), ('name', 'type'), 'players.variables')
            if item['type'] not in VARIABLE_TYPES:
                raise ValueError('玩家变量类型须是 ' + '、'.join(VARIABLE_TYPES))
        defaults = {'integer': 0, 'boolean': False, 'float': 0.0, 'string': ''}
        operations.append({'op': 'add_native_variables', 'template_id': {'ref': 'template:player'},
                           'variables': [{'name': v['name'], 'type': v['type'],
                                          'default': v.get('default', defaults[v['type']])} for v in variables]})
    if 'logic' in players:
        mount(players['logic'], 'players', 4, 'template:player')

    if 'spawn' in game:
        spawn = game['spawn']
        schema(spawn, ('position_m', 'rotation_deg'), ('position_m',), 'spawn')
        operations.append({'op': 'set_scene_point', 'point_id': spawn_point(), **spawn})
    timer = players.get('timer')
    if timer is not None:
        schema(timer, ('name', 'seconds', 'on_end'), ('name', 'seconds', 'on_end'), 'players.timer')
        operations.append({'op': 'add_native_global_timer', 'name': timer['name'], 'seconds': timer['seconds'],
                           'countdown': True, 'section': 4, 'entity_id': {'ref': 'template:player'}})

    # Behaviours: what one element (every placement of it) or one placed object does.
    rules: list[tuple[str, int, str, Any, str]] = []
    for i, item in enumerate(game.get('behaviors', []), 1):
        label = f'behaviors[{i}]'
        schema(item, ('element', 'object', 'trigger', 'logic', 'on_enter'), (), label)
        if ('element' in item) == ('object' in item):
            raise ValueError(f'{label} 须写 element（元件，所有摆放一起生效）或 object（单个物件）之一')
        kept = None
        if 'element' in item:
            key, section, ref = _key(item['element'], label + '.element'), 4, 'template:' + item['element']
            if key not in element_keys:
                raise ValueError(f'{label}：场景里没有叫 {key} 的元件')
            kept = existing_elements.get(key)
            if kept and kept.get('static'):
                raise ValueError(f'{label}：已有元件 {key} 是静态物件或没有节点图组件，不能挂行为')
            if kept and kept.get('trigger') and 'trigger' in item:
                raise ValueError(f'{label}：已有元件 {key} 已经有触发区，规则直接用它，不用再写 trigger')
        else:
            key = _key(item['object'], label + '.object')
            if key in existing_objects:
                raise ValueError(f'{label}：{key} 是关卡里已有的物件，行为请挂到它的元件上（behaviors 写 element）')
            if key not in object_keys:
                raise ValueError(f'{label}：场景里没有叫 {key} 的物件')
            if key + '·物件' not in converted:
                # Placed instances carry no graph component of their own; the element template does.
                raise ValueError(f'{label}：{key} 是共用元件的一次摆放，不能单独挂行为。'
                                 '给元件挂（behaviors 写 element，所有摆放一起生效），或给它单独做一个元件')
            section, ref = 4, 'template:' + key + '·物件'
        if 'trigger' in item:
            trigger = item['trigger']
            schema(trigger, ('size_m', 'offset_m'), ('size_m',), label + '.trigger')
            operations.append({'op': 'add_box_trigger', 'section': section, 'entity_id': {'ref': ref}, **trigger})
        if 'logic' in item:
            mount(item['logic'], label, section, ref)
        if 'on_enter' in item:
            if 'trigger' not in item and not (kept and kept.get('trigger')):
                raise ValueError(f'{label}：on_enter 需要同时写 trigger（触发区大小）')
            rules.append((key, section, ref, item['on_enter'], label + '.on_enter'))
        if not ({'trigger', 'logic', 'on_enter'} & set(item)):
            raise ValueError(f'{label} 至少要有 trigger、logic 或 on_enter')

    # Rules become ordinary Graph Code files under source/logic/rules, mounted like hand-written logic.
    if rules or timer is not None:
        from game_rules import SEQUENCE, enter_rule, timer_rule

        declared = {v['name']: v['type'] for v in variables}
        signal_rows = {row['name']: row for row in game.get('signals', []) if isinstance(row, dict)}
        sequence = False
        for key, section, ref, actions, label in rules:
            ident = re.sub(r'[^0-9A-Za-z_]', '_', key)
            rule_name = fresh(f'{key}进入规则')
            code, uses = enter_rule(f"game_rule_{section}_{ident}_{hashlib.sha256(rule_name.encode('utf-8')).hexdigest()[:8]}", rule_name, actions,
                                    variables=declared, signals=signal_rows,
                                    objects={k for k in object_keys if k}, label=label)
            sequence |= uses
            relative = f"logic/rules/{ident}-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:8]}-enter.py"
            (out / relative).parent.mkdir(parents=True, exist_ok=True)
            (out / relative).write_text(code, encoding='utf-8')
            graph_names[relative] = _graph_name(out / relative)
            graphs.append({'source': relative, 'scope': 'server'})
            mounts.append({'graph_name': graph_names[relative], 'section': section, 'entity_id': {'ref': ref}})
        if timer is not None:
            timer_name = fresh(f"{timer['name']}结束规则")
            code, uses = timer_rule(f"game_timer_{hashlib.sha256(timer_name.encode('utf-8')).hexdigest()[:8]}",
                                    timer_name, timer['name'], timer['on_end'], variables=declared,
                                    signals=signal_rows, objects={k for k in object_keys if k},
                                    label='players.timer.on_end')
            sequence |= uses
            relative = 'logic/rules/player-timer.py'
            (out / relative).parent.mkdir(parents=True, exist_ok=True)
            (out / relative).write_text(code, encoding='utf-8')
            graph_names[relative] = _graph_name(out / relative)
            graphs.append({'source': relative, 'scope': 'server'})
            mounts.append({'graph_name': graph_names[relative], 'section': 4, 'entity_id': {'ref': 'template:player'}})
        if sequence:
            if SEQUENCE in declared:
                raise ValueError(f'玩家变量名 {SEQUENCE} 由规则使用，请换个名字')
            extra = {'name': SEQUENCE, 'type': 'integer', 'default': 0}
            row = next((op for op in operations if op['op'] == 'add_native_variables'), None)
            if row is None:
                operations.insert(0, {'op': 'add_native_variables', 'template_id': {'ref': 'template:player'},
                                      'variables': [extra]})
            else:
                row['variables'].append(extra)

    # Level-wide logic runs on the level entity.
    if 'logic' in game:
        mount(game['logic'], 'logic', 5, 'entity:level')

    # Signals: server to one player's screen. The envelope fields are added by the protocol.
    protocol = None
    if game.get('signals'):
        rows = []
        for item in game['signals']:
            schema(item, ('name', 'fields', 'to', 'policy'), ('name', 'fields'), 'signals')
            fields = item['fields']
            if not isinstance(fields, list) or not fields:
                raise ValueError(f"信号 {item['name']} 需要 fields")
            for field in fields:
                schema(field, ('name', 'type'), ('name', 'type'), f"信号 {item['name']} 的字段")
                if field['type'] not in SIGNAL_TYPES:
                    raise ValueError(f"信号字段类型须是 {'、'.join(SIGNAL_TYPES)}")
            to = item.get('to', 'source')
            if to != 'source' and not any(f['name'] == to and f['type'] == 'entity' for f in fields):
                raise ValueError(f"信号 {item['name']} 的 to 须是 source 或一个 entity 类型字段名")
            rows.append({'name': item['name'], 'direction': 'server_to_client',
                         'policy': item.get('policy', 'snapshot'),
                         **({} if to == 'source' else {'target': 'field:' + to}),
                         'fields': fields, 'phases': ['ready']})
        protocol = {'schema': 2, 'signals': rows}

    # Screen: one Lua script on the client root with named control templates.
    level: dict[str, Any] = {'schema': 'miliastra-level-spec/v1', 'id': re.sub(r'[^0-9A-Za-z_-]', '', game.get('id', '')) or 'game',
                             'templates': []}
    if 'ui' in game:
        ui = game['ui']
        schema(ui, ('script', 'templates', 'templates_as', 'labels', 'components', 'wiring', 'fullscreen', 'case', 'regressions', 'render_checks'), (), 'ui')
        if 'fullscreen' in ui and not isinstance(ui['fullscreen'], bool):
            raise ValueError('ui.fullscreen 须为 true 或 false')
        if ('regressions' in ui or 'render_checks' in ui) and 'case' not in ui:
            raise ValueError('ui.regressions 和 ui.render_checks 配合 ui.case 使用：制作时先跑 case，再逐条跑回归用例')
        if 'case' in ui:
            _write(out / 'play-case.json', ui['case'])
        if 'regressions' in ui:
            if 'components' not in ui:
                from miliastra.client.regressions import resolve_regressions

                resolve_regressions(ui['regressions'], None)
            _write(out / 'play-regressions.json', ui['regressions'])
        if 'render_checks' in ui:
            _write(out / 'play-render-checks.json', ui['render_checks'])
        if 'regressions' in ui and 'components' not in ui:
            raise ValueError('ui.regressions 按组件实例核对，需要 ui.components')
        if ('script' in ui) == ('labels' in ui):
            raise ValueError('ui 写 labels（随信号更新的文字），或写 script（自己的 Lua 界面），二选一')
        if ('components' in ui or 'wiring' in ui) and 'script' not in ui:
            raise ValueError('ui.components 配合 ui.script 使用：script 里通过 COMPONENTS 调用这些组件')
        if 'labels' in ui:
            from game_rules import screen_script

            if 'templates' in ui or 'templates_as' in ui:
                raise ValueError('ui.labels 自动生成控件模板，不需要 templates')
            signal_rows = {row['name']: row for row in game.get('signals', []) if isinstance(row, dict)}
            code, made = screen_script(ui['labels'], signal_rows, {v['name']: v.get('default', 0) for v in variables})
            (out / 'ui').mkdir(parents=True, exist_ok=True)
            (out / 'ui' / 'screen.lua').write_text(code, encoding='utf-8')
            ui = {'script': None, 'templates': made, 'templates_as': 'SCREEN'}
            script = 'ui/screen.lua'
        else:
            script = take(ui['script'], 'ui.script', out / 'ui')
            if 'components' in ui:
                # Reusable client behaviors: each instance keeps its own state and parameters;
                # the screen script reaches them through COMPONENTS.
                from miliastra.client.components import compile_components, revise

                spec = revise(None, {'components': ui['components'], **({'wiring': ui['wiring']} if 'wiring' in ui else {})})
                code, component_map = compile_components(spec, (out / script).read_bytes())
                script = 'ui/' + Path(script).stem + '-components.lua'
                (out / script).write_bytes(code)
                component_map['script_sha256'] = hashlib.sha256(code).hexdigest()
                if 'regressions' in ui:
                    from miliastra.client.regressions import resolve_regressions

                    resolve_regressions(ui['regressions'], component_map)  # refuse unknown roles now, not at play time
        templates = ui.get('templates', [])
        for t in templates:
            schema(t, ('name', 'kind', 'size', 'image'), ('name', 'kind', 'size'), 'ui.templates')
            if t['kind'] not in CONTROL_KINDS:
                raise ValueError('界面模板种类须是 ' + '、'.join(CONTROL_KINDS))
        name = Path(script).name
        level.update(scripts=[{'name': name, 'source': script, 'templates_as': ui.get('templates_as', 'UI')}],
                     root_script=name, templates=templates, **({'hide_hud': True} if ui.get('fullscreen') else {}))
        if 'components' in ui:
            # Playtest review reads each instance's parameters and controls from this map.
            from authoring_io import canonical

            component_map.update(project=level['id'], layout_sha256=hashlib.sha256(canonical(level).encode()).hexdigest())
            _write(out / 'ui' / 'component-map.json', component_map)
    _write(out / 'level.json', level)

    job: dict[str, Any] = {'schema': 2, 'level': {'spec': 'level.json'}}
    if (out / 'play-case.json').is_file():
        # The playtest case and regression cases run on the finished level, every build.
        _write(out / 'play.json', play_spec(out, '@level', '@level'))
        job['beyond'] = {'spec': 'play.json'}
        if (out / 'ui' / 'component-map.json').is_file():
            job['beyond']['component_map'] = 'ui/component-map.json'
    if scene.get('objects') or scene.get('builder') or scene.get('environment'):
        job['scene'] = {'spec': 'scene.json'}
    if operations:
        _write(out / 'native.json', {'schema': 2, 'allowed_top_level_fields': NATIVE_FIELDS, 'operations': operations})
        job['native'] = {'spec': 'native.json'}
    if graphs:
        _write(out / 'graphs.json', {'schema': 2, 'graphs': graphs, 'formats': ['gia', 'gil'],
                                     'allowed_top_level_fields': GRAPH_FIELDS, 'mounts': mounts})
        job['graphs'] = {'spec': 'graphs.json', 'include_sources': True}
    if protocol is not None:
        job['protocol'] = protocol
        job['protocol_native'] = True
    _write(out / 'job.json', job)
    _write(out / 'game.json', _normalized(original, base, scene_base, copied, out))
    return job


def _normalized(game: dict[str, Any], base: Path, scene_base: Path, copied: dict[Path, str], out: Path) -> dict[str, Any]:
    """The description as written, with file paths pointing at the copies in source/, so it rebuilds alone."""
    def local(value: Any, root: Path) -> Any:
        return copied.get(resolve(root, value), value) if isinstance(value, str) else value

    def logic(value: Any) -> Any:
        return [local(v, base) for v in value] if isinstance(value, list) else local(value, base)

    game = json.loads(json.dumps(game))
    if isinstance(game['scene'], str):
        scene_path = resolve(base, game['scene'])
        game['scene'] = {k: v for k, v in read_json(scene_path).items() if k not in ('schema', 'version', 'mode', 'name')}
    scene = game['scene']
    if isinstance(scene.get('models'), str):
        scene['models'] = local(str(resolve(scene_base, scene['models'])), base)
    elif isinstance(scene.get('models'), dict):
        scene['models'] = 'models/models.json'
    if isinstance(game.get('players'), dict) and 'logic' in game['players']:
        game['players']['logic'] = logic(game['players']['logic'])
    for item in game.get('behaviors', []):
        if 'logic' in item:
            item['logic'] = logic(item['logic'])
    if 'logic' in game:
        game['logic'] = logic(game['logic'])
    if isinstance(game.get('ui'), dict) and 'script' in game['ui']:
        game['ui']['script'] = local(game['ui']['script'], base)
    return game


def build(path: str | Path, out: str | Path, *, evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """Expand a game description into OUT/source and produce the level into OUT/level."""
    from miliastra.production import produce

    out = Path(out).resolve()
    if out.exists():
        raise ValueError('输出目录已存在，请指定新目录：' + str(out))
    if read_json(Path(path)).get('existing'):
        raise ValueError('这份描述来自读回的关卡（含 existing），请用 game update 把改动写回那个关卡')
    source = out / 'source'
    expand(path, source)
    report = produce(source / 'job.json', out / 'level', evidence)
    keep_baseline(source, out / 'level')
    report['game'] = {'schema': SCHEMA, 'description': str(Path(path).resolve()), 'source': 'source',
                      'level': 'level/level.gil', 'preview': 'level/scene/preview.html'}
    if write_play(source, out / 'level'):
        report['game']['play'] = 'level/play.json'
    return report


BASELINE = 'built-source.zip'


def keep_baseline(source: Path, level_dir: Path) -> None:
    """The expansion this level was made from. `game update` compares against it, so source/ can be edited in place."""
    import zipfile

    with zipfile.ZipFile(level_dir / BASELINE, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(source.rglob('*')):
            if path.is_file():
                archive.write(path, path.relative_to(source).as_posix())


def write_play(source: Path, level_dir: Path) -> bool:
    """Beside a level with a screen, a play.json for `simulate play`, `preview` and `review` bound to that exact file."""
    import hashlib

    if not read_json(source / 'level.json').get('root_script'):
        return False
    digest = hashlib.sha256((level_dir / 'level.gil').read_bytes()).hexdigest()
    play = play_spec(source, 'level.gil', digest)
    if (source / 'ui' / 'component-map.json').is_file():
        play['component_map'] = {**read_json(source / 'ui' / 'component-map.json'), 'artifact_sha256': digest}
    _write(level_dir / 'play.json', play)
    return True


def play_spec(source: Path, gil: str, digest: str) -> dict[str, Any]:
    """The screen, case and regression cases of SOURCE, bound to GIL (a file next to it, or @level while producing)."""
    from level_authoring import compile_spec

    spec = read_json(source / 'level.json')
    _, binding = compile_spec(spec, source)
    root, mapping = binding['root_guid'], spec['root_script']
    case = read_json(source / 'play-case.json') if (source / 'play-case.json').is_file() else {
        'format': 'qxqy-autotest', 'version': 1, 'name': '开局', 'events': [], 'asserts': []}
    play = {'schema': 2,
            'gil': {'source': gil, 'sha256': digest, 'root_guid': root, 'canvas': 'pc-16-9',
                    'template_names': [t['name'] for t in spec.get('templates', [])]},
            'scripts': [{'source': gil, 'sha256': digest, 'mapping': mapping, 'control_guid': root,
                         'path': Path(mapping).stem}],
            'case': case}
    if (source / 'play-regressions.json').is_file():
        play['regressions'] = read_json(source / 'play-regressions.json')
    if (source / 'play-render-checks.json').is_file():
        play['render'] = True
        play['render_checks'] = read_json(source / 'play-render-checks.json')
    return play

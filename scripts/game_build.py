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
from game_history import BASELINE, validate_intent
from game_rules import (COUNTDOWN, CREATED, ENTER, HIT, KIND, LEAVE, MINE, MOTION_STOP, OPTION, SEQUENCE, TEAM, Book, World, vector)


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
NATIVE_FIELDS = [4, 5, 6, 7, 9, 10, 11, 12, 15, 16, 18, 25, 27, 32]


def spawn_point() -> int:
    """The one preset point a generated level has, which its spawn refers to (platform LEVEL_SETTINGS)."""
    import platform_schema

    for field in platform_schema.LEVEL_SETTINGS:
        if field[0] == 5:  # preset points
            return next(row[2] for row in field[2][0][2] if row[0] == 1)
    raise ValueError('生成的关卡没有出生预设点')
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


def expand(path: str | Path, source_dir: str | Path, earlier: Path | None = None, *,
           candidate: dict[str, Any] | None = None) -> dict[str, Any]:
    """Write the staged configs for a game description into source_dir and return the job. `earlier` is what the previous build was made from."""
    path = Path(path).resolve()
    base = path.parent
    game = read_json(path) if candidate is None else candidate
    original = json.loads(json.dumps(game))
    from game_play import checked_goals
    from miliastra.play.routes import checked
    from game_systems import BEHAVIOUR_PARTS, SECTIONS, Systems, look_up, music_seconds

    validate_intent(game.get('intent', {}))
    schema(game, ('schema', 'name', 'intent', 'routes', 'scene', 'existing', 'spawn', 'players', 'behaviors', 'rules', 'logic', 'signals', 'ui', 'goals', *SECTIONS), ('schema', 'name'))
    if 'goals' in game:
        checked_goals(game['goals'])
    if 'routes' in game:
        checked(game['routes'])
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
    if scene.get('version', VERSION) != VERSION or scene.get('mode', MODE) != MODE:
        raise ValueError(f'场景仅支持 {VERSION} {MODE}，无法保留指定的场景版本或模式')
    scene = {k: v for k, v in scene.items() if k not in ('schema', 'version', 'mode', 'name')}
    # The ground belongs to the scene; the sky and the lights are records of the level.
    around = scene.get('environment', {})
    sky, lights = (around.get(k) if isinstance(around, dict) else None for k in ('sky', 'lights'))
    if sky is not None or lights is not None:
        scene['environment'] = {k: v for k, v in around.items() if k not in ('sky', 'lights')}
        if not scene['environment']:
            del scene['environment']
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
    schema(existing, ('elements', 'objects', 'graphs', 'records'), (), 'existing')
    earlier_names = _existing_records(existing.get('records', {}), base, out, earlier)
    for row in existing.get('graphs', []):
        schema(row, ('name', 'source', 'composite'), ('name',), 'existing.graphs')
        # A description kept away from its files leaves the graphs as they were.
        if 'source' in row:
            src = resolve(base, row['source'])
            if not src.is_file() and earlier:
                src = earlier / 'graphs' / src.name
            if src.is_file():
                _copy(src, out / 'graphs' / src.name)
    taken_graphs = {row['name'] for row in existing.get('graphs', []) if not row.get('composite')}  # new logic avoids these names

    def fresh(name: str) -> str:
        n, candidate = 1, name
        while candidate in taken_graphs:
            n += 1
            candidate = f'{name}{n}'
        taken_graphs.add(candidate)
        return candidate
    for row in existing.get('elements', []):
        schema(row, ('key', 'name', 'static', 'trigger', 'creature'), ('key',), 'existing.elements')
        key = _key(row['key'], 'existing.elements.key')
        if key in element_keys:
            raise ValueError(f'元件名 {key} 重复')
        element_keys.add(key)
    existing_elements = {row['key']: row for row in existing.get('elements', [])}
    for row in existing.get('objects', []):
        schema(row, ('key', 'name', 'element', 'official', 'position_m', 'rotation_deg', 'scale', 'locked', 'color', 'opacity', 'blend', 'material'),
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
    acting.update(o['key'] for o in scene.get('objects', []) if isinstance(o, dict) and 'motion' in o and 'key' in o)
    converted = []
    dimensions = None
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
        if 'size_m' in obj:
            from miliastra.native.model_gia import model_id
            from resource_catalogue import catalogue
            from scene_authoring import object_scale

            if dimensions is None:
                resources = catalogue(VERSION, [resolve(scene_base, p) for p in scene.get('catalogues', [])],
                                      include_model_candidates=True)
                dimensions = {row['id']: row for row in resources['resources'] if row['type'] == 'model'}
            part['scale'] = object_scale(obj, dimensions.get(model_id(obj, obj['key']), {}))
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
    schema(players, ('variables', 'logic', 'timer', 'count', 'class', 'revive', 'teams', 'skills'), (), 'players')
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

    # Variables of the round, shared by everyone, live on the level.
    level_spec = game.get('level', {})
    level_variables = level_spec.get('variables', []) if isinstance(level_spec, dict) else []
    for item in level_variables:
        schema(item, ('name', 'type', 'default'), ('name', 'type'), 'level.variables')
        if item['type'] not in VARIABLE_TYPES or item['name'] in {v['name'] for v in variables}:
            raise ValueError(f"level.variables 的 {item['name']}：类型须是 {'、'.join(VARIABLE_TYPES)}，名字不能和玩家变量相同")
    if level_variables:
        operations.append({'op': 'add_native_variables', 'entity_id': {'ref': 'entity:level'},
                           'variables': [{'name': v['name'], 'type': v['type'],
                                          'default': v.get('default', {'integer': 0, 'boolean': False, 'float': 0.0, 'string': ''}[v['type']])}
                                         for v in level_variables]})

    systems = Systems(game, out, take, fresh, earlier)
    for kind, names in earlier_names.items():       # new content can use what the level already has
        if kind in systems.names:
            systems.names[kind] |= names
    for section, build_section in (('statuses', systems.statuses), ('cameras', systems.cameras), ('records', systems.records), ('paths', systems.paths),
                                   ('skies', systems.skies)):
        if section in game:
            build_section(game[section])
    if 'economy' in game:
        systems.economy(game['economy'], element_keys)
    systems.surroundings(sky, lights)
    if 'skills' in game:
        systems.skills(game['skills'], element_keys)
    if 'creatures' in game:
        systems.enemies(game['creatures'], element_keys)
    systems.players(players)
    if level_spec or 'teams' in players:
        systems.level(level_spec)
    creature_keys = set(systems.creatures)
    parts: list[dict[str, Any]] = []

    # Behaviours: what one element (every placement of it) or one placed object does.
    rules: list[tuple[str, int, str, dict[str, Any], str, bool]] = []
    HEARD = ('on_enter', 'on_leave', 'options', 'on_hit', 'on_defeated', 'on_motion_stop')
    for i, item in enumerate(game.get('behaviors', []), 1):
        label = f'behaviors[{i}]'
        schema(item, ('element', 'object', 'trigger', 'logic', *HEARD, *BEHAVIOUR_PARTS), (), label)
        if ('element' in item) == ('object' in item):
            raise ValueError(f'{label} 须写 element（元件，所有摆放一起生效）或 object（单个物件）之一')
        kept = None
        if 'element' in item:
            key, section, ref = _key(item['element'], label + '.element'), 4, 'template:' + item['element']
            if key not in element_keys | creature_keys:
                raise ValueError(f'{label}：没有叫 {key} 的元件或造物')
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
            schema(trigger, ('size_m', 'offset_m', 'radius_m', 'height_m', 'rotation_deg', 'targets'), (), label + '.trigger')
            if set(trigger) <= {'size_m', 'offset_m'}:
                schema(trigger, ('size_m', 'offset_m'), ('size_m',), label + '.trigger')
                operations.append({'op': 'add_box_trigger', 'section': section, 'entity_id': {'ref': ref}, **trigger})
        if 'logic' in item:
            mount(item['logic'], label, section, ref)
        made = systems.parts(item, label, key)
        if made:
            parts.append({'op': 'native_components', 'section': section, 'entity_id': {'ref': ref}, **made})
        if 'shop' in item:
            if item['shop'] not in systems.names['shop']:
                raise ValueError(f"{label}.shop：economy.shops 里没有 {item['shop']}")
            parts.append({'op': 'native_economy_binding', 'kind': 'shop', 'section': section, 'entity_id': {'ref': ref},
                          'resource_id': {'ref': 'shop:' + item['shop']}})
        if 'loot' in item:
            parts.append(systems.loot(item['loot'], {'ref': ref}, label + '.loot'))
        heard = {k: item[k] for k in HEARD if k in item}
        if {'on_enter', 'on_leave'} & set(heard) and 'trigger' not in item and not (kept and kept.get('trigger')):
            raise ValueError(f"{label}：{'on_enter' if 'on_enter' in heard else 'on_leave'} 需要同时写 trigger（触发区大小）")
        if {'on_hit', 'on_defeated'} & set(heard) and not (key in creature_keys or 'hurtbox' in item or kept):
            raise ValueError(f'{label}：on_hit 和 on_defeated 需要同时写 hurtbox（受击范围）')
        if 'on_defeated' in heard and key not in creature_keys:
            parts.append({'op': 'add_native_variables', 'template_id': {'ref': ref}, 'variables': [{'name': KIND, 'type': 'string', 'default': key}]})
        if heard:
            rules.append((key, section, ref, heard, label, 'character' in item.get('trigger', {}).get('targets', ['character'])))
        if not ({'trigger', 'logic', *BEHAVIOUR_PARTS, *HEARD} & set(item)):
            raise ValueError(f"{label} 至少要写一项，例如 {'、'.join(('trigger', 'logic', *HEARD))}")

    # What the player sees of the platform's own controls, and the cards players choose from.
    declared = {v['name']: v['type'] for v in variables}
    ui_spec = game.get('ui', {})
    controls, chosen = systems.screen(ui_spec, declared, timer['name'] if timer else None) if {'hud', 'choices'} & set(ui_spec) else ([], [])

    # A level read back lists them among its own variables; there they are simply used again.
    if {SEQUENCE, TEAM} & set(declared) and 'existing' not in game:
        raise ValueError(f'玩家变量名 {SEQUENCE} 和 {TEAM} 由规则使用，请换个名字')

    # Rules become ordinary Graph Code files under source/logic/rules, mounted like hand-written logic.
    world = World(declared, {row['name']: row for row in game.get('signals', []) if isinstance(row, dict)}, {k for k in object_keys if k},
                  level={v['name']: v['type'] for v in level_variables}, look_up=look_up,
                  names={**systems.names, 'template': element_keys | creature_keys, 'control': set(controls) | earlier_names.get('control', set()),
                         'element': creature_keys | {key for key, _, _, heard, _, _ in rules if 'on_defeated' in heard}})
    world.music_seconds, world.riding = music_seconds, systems.riding
    world.pictures = {op['key'] for op in systems.after if op['op'] == 'native_picture'}
    # A single component is shared by every placement of the same element.
    # Resolve its name the same way as the native scene writer.
    moving = {}
    for obj in scene.get('objects', []):
        if 'motion' in obj:
            from miliastra.native.motion import mover
            if not all(obj.get(k) for k in ('key', 'model', 'name')):
                raise ValueError('运动物件需要 key、name 和可用的模型')
            mover(obj['motion'], obj['name'], obj['key'] + '.motion')
            moving[obj['model']] = obj
    for obj in scene.get('objects', []):
        motion = moving.get(obj.get('model'))
        if motion and motion['motion'].get('active', True) is False:
            world.motions[obj['key']] = motion['name']
    listed_rules = game.get('rules', [])
    if not isinstance(listed_rules, list):
        raise ValueError('rules 须是列表，每项写 when 和 do')
    world.watched = {row['when']['var'] for row in listed_rules if isinstance(row, dict) and isinstance(row.get('when'), dict)
                     and isinstance(row['when'].get('var'), str)}
    book = Book(world, fresh)
    mounted: dict[str, tuple[str, str, int, str]] = {}   # sheet -> file, graph ID stem, section and unit it runs on

    def digest(text: str) -> str:
        return hashlib.sha256(text.encode('utf-8')).hexdigest()[:8]

    for key, section, ref, heard, label, by_player in rules:
        ident = re.sub(r'[^0-9A-Za-z_]', '_', key)

        def answer(event: tuple, part: str, title: str, actions: Any, visitor: str | None, *, test: str | None = None, player: bool = True) -> None:
            sheet = book.sheet(f'{key}/{part}', f'{key}{title}', key)
            mounted[f'{key}/{part}'] = (f'logic/rules/{ident}-{digest(key)}-{part}.py', f'game_rule_{section}_{ident}', section, ref)
            opening = None if player else []
            book.add(sheet, event, actions, f'{label}.on_{part}' if part != 'option' else f'{label}.options', test=test, player=player, opening=opening, visitor=visitor)

        if 'on_enter' in heard:
            answer(ENTER, 'enter', '进入规则', heard['on_enter'], '进入者实体', player=by_player)
        if 'on_leave' in heard:
            answer(LEAVE, 'leave', '离开规则', heard['on_leave'], '离开者实体', player=by_player)
        if 'on_motion_stop' in heard:
            element = ref.removeprefix('template:')
            if element not in moving:
                raise ValueError(f'{label}.on_motion_stop 需要给元件设置 motion')
            name = json.dumps(moving[element]['name'], ensure_ascii=False)
            answer(MOTION_STOP, 'motion_stop', '运动结束规则', heard['on_motion_stop'], None,
                   player=False, test=f'运动器名称 == {name}')
        for n, option in enumerate(heard.get('options', []), 1):
            answer(OPTION, 'option', '选项规则', option['do'], '选择者实体', test=f'选项卡序号 == {n}')
        if 'on_hit' in heard:
            answer(HIT, 'hit', '受击规则', heard['on_hit'], '攻击者实体')
        if 'on_defeated' in heard:
            book.when({'when': {'defeated': key}, 'do': heard['on_defeated']}, label + '.on_defeated')
    if timer is not None:
        sheet = book.sheet('timer', f"{timer['name']}结束规则", 'player')
        name = json.dumps(timer['name'], ensure_ascii=False)
        sheet.on(*CREATED, [], None, [f'启动全局计时器(self.game, 目标实体=self.owner_entity, 计时器名称={name})'])
        book.add(sheet, COUNTDOWN, timer['on_end'], 'players.timer.on_end', test=f'计时器名称 == {name}', opening=MINE)
    if systems.teams:
        places = [f'序号: "整数" = 根据玩家GUID获取玩家序号(self.game, 玩家GUID=以实体查询GUID(self.game, 实体=玩家))']
        for number, slots in enumerate(systems.teams, 1):
            for slot in slots:
                places += [f'if 序号 == {slot}:', f'    设置自定义变量(self.game, 目标实体=玩家, 变量名="{TEAM}", 变量值={number}, 是否触发事件=False)']
        for slots, position, rotation in systems.starts:
            for slot in slots:
                places += [f'if 序号 == {slot}:', f'    传送玩家_超限(self.game, 玩家实体=玩家, 目标位置={vector(position)}, 目标旋转={vector(rotation)})']
        book.player().on(*CREATED, MINE, None, places)
    for skill, slot in systems.slots:
        book.character().on(*CREATED, ['玩家 = 获取角色归属的玩家实体(self.game, self.owner_entity)'], None, [
            f'添加角色技能(self.game, 目标实体=self.owner_entity, 技能配置ID=native_id({json.dumps("skill:" + skill, ensure_ascii=False)}), 技能槽位="{slot}", 原槽位技能处理="销毁")'])
    for n, rule in enumerate(listed_rules, 1):
        book.when(rule, f'rules[{n}]')
    for n, item in enumerate(ui_spec.get('hud', []), 1):
        if 'do' in item:
            book.when({'when': {'button': item['name']}, 'do': item['do']}, f'ui.hud[{n}]')
    for name, actions, where in systems.used:
        book.when({'when': {'use': name}, 'do': actions}, where + '.on_use')
    for item in chosen:
        book.choices(item['key'], item['cards'], item['label'])
    # Effects a graph shows on a thing need the thing to have an effect player; characters and creatures come with one.
    models = {obj['key']: obj.get('model') for obj in scene.get('objects', []) if isinstance(obj, dict) and 'key' in obj}
    models.update({row['key']: row.get('element') for row in existing.get('objects', [])})
    shown = {models.get(name, name) for name in world.shows_effects} & element_keys
    able = {op['entity_id']['ref'] for op in parts if 'effects' in op}
    parts += [{'op': 'native_components', 'section': 4, 'entity_id': {'ref': 'template:' + name}, 'effects': []}
              for name in sorted(shown) if 'template:' + name not in able]
    mounted.update({'timer': ('logic/rules/player-timer.py', 'game_timer', 4, 'template:player'), 'player': ('logic/rules/player.py', 'game_player', 4, 'template:player'),
                    'character': ('logic/rules/character.py', 'game_character', 4, 'template:character'), 'level': ('logic/rules/level.py', 'game_level', 5, 'entity:level')})
    for key, sheet in book.sheets.items():
        relative, stem, section, ref = mounted[key]
        (out / relative).parent.mkdir(parents=True, exist_ok=True)
        (out / relative).write_text(sheet.code(f'{stem}_{digest(sheet.name)}'), encoding='utf-8')
        graph_names[relative] = _graph_name(out / relative)
        graphs.append({'source': relative, 'scope': 'server'})
        mounts.append({'graph_name': graph_names[relative], 'section': section, 'entity_id': {'ref': ref}})
    for sequence in sorted(world.sequences - set(declared)):
        extra = {'name': sequence, 'type': 'integer', 'default': 0}
        row = next((op for op in operations if op['op'] == 'add_native_variables'
                    and op.get('template_id') == {'ref': 'template:player'}), None)
        if row is None:
            operations.insert(0, {'op': 'add_native_variables', 'template_id': {'ref': 'template:player'},
                                  'variables': [extra]})
        else:
            row['variables'].append(extra)
    operations += [*systems.before, *parts, *systems.after]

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
    if set(game.get('ui', {})) - {'hud', 'choices'}:
        ui = game['ui']
        schema(ui, ('hud', 'choices', 'script', 'templates', 'templates_as', 'labels', 'components', 'wiring', 'fullscreen', 'case', 'regressions', 'render_checks'), (), 'ui')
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
        if ('script' in ui) == ('labels' in ui):
            raise ValueError('ui 写 labels（随信号更新的文字），或写 script（自己的 Lua 界面），二选一')
        if ('components' in ui or 'wiring' in ui) and 'script' not in ui:
            raise ValueError('ui.components 配合 ui.script 使用：script 里通过 COMPONENTS 调用这些组件')
        if 'labels' in ui:
            from game_rules import screen_script

            if 'templates' in ui or 'templates_as' in ui:
                raise ValueError('ui.labels 自动生成控件模板，不需要 templates')
            signal_rows = {row['name']: row for row in game.get('signals', []) if isinstance(row, dict)}
            # A shared counter can be visible before the first server message.
            initial = {v['name']: v.get('default', 0) for v in [*variables, *level_variables]}
            code, made = screen_script(ui['labels'], signal_rows, initial)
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
        _write(out / 'graphs.json', {'schema': 1, 'graphs': graphs, 'formats': ['gia', 'gil'], 'mounts': mounts})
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
    for item in game.get('skills', []):
        if 'graph' in item:
            item['graph'] = local(item['graph'], base)
    if 'records' in game.get('existing', {}):
        game['existing']['records'] = {name: f'records/{name}.json' for name in game['existing']['records']}
    if 'logic' in game:
        game['logic'] = logic(game['logic'])
    if isinstance(game.get('ui'), dict) and 'script' in game['ui']:
        game['ui']['script'] = local(game['ui']['script'], base)
    for item in game.get('ui', {}).get('hud', []):
        if 'picture' in item:
            item['picture'] = local(item['picture'], base)
    return game


def build(path: str | Path, out: str | Path, *, evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    """Expand a game description into OUT/source and produce the level into OUT/level."""
    from authoring_io import output_directory
    from game_delivery import seal
    from game_play import trial
    from miliastra.production import produce

    if read_json(Path(path)).get('existing'):
        raise ValueError('这份描述来自读回的关卡（含 existing），请用 game update 把改动写回那个关卡')
    with output_directory(out) as stage:
        source = stage / 'source'
        expand(path, source)
        report = produce(source / 'job.json', stage / 'level', evidence)
        keep_baseline(source, stage / 'level')
        report['game'] = {'schema': SCHEMA, 'description': 'source/game.json', 'source': 'source',
                          'level': 'level/level.gil', 'preview': 'level/scene/preview.html'}
        if write_play(source, stage / 'level'):
            report['game']['play'] = 'level/play.json'
        game = read_json(source / 'game.json')
        report['trial'] = trial(stage / 'level' / 'level.gil', game.get('goals'), game.get('routes'))
        return seal(stage, report)


def _existing_records(files: Any, base: Path, out: Path, earlier: Path | None) -> dict[str, set[str]]:
    """Copy the files of what the level already has. Returns the keys new content can name, by kind."""
    from game_existing import FILES, FOLDER, KIND_OF, USABLE

    if not isinstance(files, dict) or set(files) - set(KIND_OF):
        raise ValueError('existing.records 可写 ' + '、'.join(FILES.values()))
    names: dict[str, set[str]] = {}
    for name, path in files.items():
        source = resolve(base, path)
        if not source.is_file() and earlier:    # a description kept away from its files leaves them as they were
            source = earlier / FOLDER / f'{name}.json'
        rows = read_json(source)
        if not isinstance(rows, dict) or name != 'settings' and any(not isinstance(row, dict) for row in rows.values()):
            raise ValueError(f'{path} 须是“名字：设置”的对象')
        _copy(source, out / FOLDER / f'{name}.json')
        if KIND_OF[name] in USABLE:
            names.setdefault(USABLE[KIND_OF[name]], set()).update(rows)
    return names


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

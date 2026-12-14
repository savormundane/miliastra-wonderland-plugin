"""Expand a versioned template once. The resulting component project has no kit runtime."""
from copy import deepcopy

from authoring_io import canonical, require_fields, sha
from miliastra.client.components import _names, compile_components, revise


def kit_definition(key):
    from miliastra.client.starter_catalog import KITS

    if not isinstance(key, str) or key not in KITS:
        raise ValueError('找不到这个版本的 Starter Kit。请先查看 project kits。')
    return deepcopy(KITS[key])


def kit_summary():
    from miliastra.client.starter_catalog import KITS

    catalog = {}
    for key, kit in KITS.items():
        game, _ = expand({'kit': key})
        # Show the actual slots and intersected parameter limits even without an explicit override.
        _, resolved = compile_components(revise(None, {'components': game['components']}), b'')
        instances = {}
        for name, row in resolved['instances'].items():
            rules = {k: {f: v for f, v in p.items() if f in ('label', 'type', 'min', 'max', 'value')}
                     for k, p in row['parameters'].items()}
            instances[name] = {'type': row['type'], 'controls': row['controls'], 'parameters': rules}
        catalog[key] = {'title': kit['title'], 'description': kit.get('description', ''),
                        'wiring': game.get('wiring', {}), 'editor_checks': kit.get('editor_checks', []),
                        'defaults': game['components']['defaults'], 'instances': instances,
                        'regressions': list(kit['regressions'])}
    return catalog


def _selected(recipes, instances):
    """Link exact type versions and their direct dependencies, without retaining unrelated recipes."""
    if not isinstance(recipes, list) or not recipes:
        raise ValueError('模板需要至少一份可复用组合定义。')
    _names(instances, 'instances')
    compositions, definitions = {}, {}
    for recipe in recipes:
        require_fields(recipe, ('compositions', 'definitions'), ('compositions',))
        for field, dest in (('compositions', compositions), ('definitions', definitions)):
            entries = recipe.get(field, {})
            _names(entries, field, versioned=True)
            for kind, value in entries.items():
                if kind in dest and canonical(dest[kind]) != canonical(value):
                    raise ValueError(f'模板中的 {kind} 同版本定义冲突。请先核对内容或升级版本。')
                dest[kind] = value
    if compositions.keys() & definitions.keys():
        raise ValueError('模板的组合和基础行为不能共用同一个类型与版本。')
    selected, needed = {}, set()
    for name, instance in instances.items():
        kind = instance.get('type') if isinstance(instance, dict) else None
        if not isinstance(kind, str) or kind not in compositions:
            raise ValueError(f'模板实例 {name} 需要指定 recipes 中已声明的组合类型与版本。')
        group = compositions[kind]
        if not isinstance(group, dict) or not isinstance(group.get('members'), dict):
            raise ValueError(f'模板组合 {kind} 缺少成员。')
        selected[kind] = group
        for member in group['members'].values():
            if not isinstance(member, dict) or not isinstance(member.get('type'), str):
                raise ValueError(f'模板组合 {kind} 的成员缺少基础行为。')
            needed.add(member['type'])
    if not selected:
        raise ValueError('模板至少要实例化一个组合。')
    return {'compositions': selected, 'definitions': {k: definitions[k] for k in sorted(needed & definitions.keys())},
            'instances': instances}


def expand(game):
    """Expand authoring data once. Only source metadata retains the portable kit identity."""
    fields = ('id', 'lua', 'templates', 'case', 'regressions', 'render_checks', 'canvas', 'wiring')
    require_fields(game, ('kit', 'defaults', 'edits', *fields), ('kit',))
    raw = game['kit']
    kit = kit_definition(raw) if isinstance(raw, str) else deepcopy(raw)
    required = ('schema', 'type', 'title', 'id', 'recipes', 'instances', 'lua', 'templates', 'case', 'regressions')
    require_fields(kit, (*required, 'defaults', 'description', 'editor_checks', 'render_checks', 'canvas', 'wiring'), required)
    if type(kit['schema']) is not int or kit['schema'] != 1 or not isinstance(kit['type'], str):
        raise ValueError('Starter Kit 需要 schema 1 和带版本的 type。')
    _names({kit['type']: None}, 'kit.type', versioned=True)
    for field in ('title', 'description'):
        if field in kit and (not isinstance(kit[field], str) or not kit[field].strip()):
            raise ValueError(f'模板需要有效的 {field}。')
    checks = kit.get('editor_checks', [])
    if not isinstance(checks, list) or any(not isinstance(s, str) or not s.strip() for s in checks):
        raise ValueError('editor_checks 需要列出在千星编辑器中核对的事项。')
    components = _selected(kit['recipes'], kit['instances'])
    defaults = {}
    for data in (kit.get('defaults', {}), game.get('defaults', {})):
        _names(data, 'defaults', versioned=True)
        for kind, values in data.items():
            _names(values, f'defaults.{kind}')
            defaults.setdefault(kind, {}).update(values)
    components['defaults'] = defaults
    if 'edits' in game:
        # Template authors select the instance set. Creation options only configure these slots.
        edits = game['edits']
        _names(edits, 'edits')
        for name, edit in edits.items():
            if not isinstance(edit, dict) or edit.keys() & {'add', 'remove'}:
                raise ValueError(f'请在模板 instances 中声明组合 {name}，创建后可用 add 另存新增实例。')
        # Only apply sparse edits to a checked base, as with an ordinary project revision.
        compile_components(revise(None, {'components': components}), b'')
        components = revise(components, {'edits': edits})
    result = {key: game[key] if key in game else kit[key] for key in fields if key in game or key in kit}
    receipt = {'type': kit['type'], 'title': kit['title'], 'sha256': sha(canonical(kit).encode()),
               'editor_checks': checks, 'editor': 'not_checked', 'host': 'not_checked'}
    return {**result, 'components': components}, receipt

"""Resolve versioned client behaviors into ordinary Lua, with one factory call per instance."""
from copy import deepcopy
import math
import re

from authoring_io import canonical, require_fields, sha
from miliastra.assets.pipeline import lua
from miliastra.client.interfaces import (check_interface, check_methods, observer_source, validate_origin,
                                         wiring_report)

# No template, player, input, timer or settlement is assumed by these factories.
LIBRARY = {
    'counter@1': {
        'parameters': {
            'initial': {'label': '初始值', 'type': 'integer', 'default': 0},
            'step': {'label': '步长', 'type': 'integer', 'default': 1, 'min': 1},
        },
        'lua': '''local value = params.initial
return {
    get = function() return value end,
    trigger = function() value = value + params.step return value end,
    reset = function() value = params.initial return value end,
}''',
    },
    'toggle@1': {
        'parameters': {'initial': {'label': '初始状态', 'type': 'boolean', 'default': False}},
        'lua': '''local value = params.initial
return {
    get = function() return value end,
    trigger = function() value = not value return value end,
    reset = function() value = params.initial return value end,
}''',
    },
    'core.capacity@1': {
        'parameters': {'limit': {'label': '容量', 'type': 'integer', 'default': 3, 'min': 1}},
        'interface': {'actions': {'trigger': {'label': '占用一次'}, 'release': {'label': '归还一次'},
                                  'reset': {'label': '恢复全部容量'}}, 'reset': 'reset'},
        'lua': '''local left = params.limit
return {
    get = function() return left end,
    trigger = function()
        local before = left
        local accepted = left > 0
        if accepted then left = left - 1 end
        observe("trigger", accepted, not accepted and "容量不足" or nil, before, left)
        return accepted
    end,
    release = function()
        local before = left
        local accepted = left < params.limit
        if accepted then left = left + 1 end
        observe("release", accepted, not accepted and "已全部归还" or nil, before, left)
        return accepted
    end,
    reset = function()
        local before = left
        left = params.limit
        observe("reset", true, nil, before, left)
        return left
    end,
}''',
    },
    'core.once@1': {
        'parameters': {},
        'interface': {'actions': {'trigger': {'label': '尝试触发'}, 'reset': {'label': '允许再次触发'}},
                      'reset': 'reset'},
        'lua': '''local used = false
return {
    get = function() return used end,
    trigger = function(allowed)
        local before = used
        local reason = nil
        if used then reason = "已经触发"
        elseif allowed ~= true then reason = "前置条件未满足"
        else used = true end
        observe("trigger", reason == nil, reason, before, used)
        return reason == nil
    end,
    reset = function()
        local before = used
        used = false
        observe("reset", true, nil, before, used)
        return used
    end,
}''',
    },
}


def library_summary():
    result = {}
    for kind, definition in LIBRARY.items():
        interface = definition.get('interface')
        methods = ['get', *interface['actions']] if interface else ['get', 'trigger', 'reset']
        result[kind] = {'parameters': definition['parameters'], 'methods': methods}
        if interface:
            result[kind]['interface'] = interface
    return result


def _names(values, role, *, versioned=False):
    pattern = r'[A-Za-z][A-Za-z0-9_.-]*' + (r'@[1-9][0-9]*' if versioned else '')
    if not isinstance(values, dict) or any(not isinstance(k, str) or not re.fullmatch(pattern, k) for k in values):
        raise ValueError(f'{role} 需要用稳定标识作为键。组件类型还需包含 @ 和正整数版本号。')


def _number(value):
    return (type(value) is int and abs(value) <= 2**53 - 1 or
            type(value) is float and math.isfinite(value))


def validate_parameter(name, rule, value):
    kind = rule['type']
    if kind in ('integer', 'number'):
        if (not _number(value) or kind == 'integer' and type(value) is not int
                or 'min' in rule and value < rule['min'] or 'max' in rule and value > rule['max']):
            raise ValueError(f'{name} 的值不符合 {kind} 类型或范围约束。')
    elif kind == 'boolean' and type(value) is bool:
        return
    elif kind == 'string' and isinstance(value, str) and '\0' not in value:
        return
    else:
        raise ValueError(f'{name} 的值不符合参数类型 {kind}。')


def _rules(kind, parameters):
    _names(parameters, 'parameters')
    for key, rule in parameters.items():
        require_fields(rule, ('label', 'type', 'default', 'min', 'max'), ('type', 'default'))
        if 'label' in rule and (not isinstance(rule['label'], str) or not rule['label'].strip()):
            raise ValueError(f'{kind}.{key} 的显示名称不能为空。')
        for bound in ('min', 'max'):
            if bound in rule and (rule['type'] not in ('integer', 'number') or not _number(rule[bound])
                                  or rule['type'] == 'integer' and type(rule[bound]) is not int):
                raise ValueError(f'{kind}.{key} 需要与参数类型一致的数值边界。')
        validate_parameter(f'{kind}.{key}', rule, rule['default'])


def _definitions(custom, compositions):
    _names(custom, 'definitions', versioned=True)
    _names(compositions, 'compositions', versioned=True)
    if custom.keys() & LIBRARY.keys() or compositions.keys() & (LIBRARY.keys() | custom.keys()):
        raise ValueError('组件与组合的类型和版本不能重复。')
    for kind, definition in custom.items():
        require_fields(definition, ('parameters', 'lua', 'interface'), ('parameters', 'lua'))
        if not isinstance(definition['lua'], str) or not definition['lua'].strip():
            raise ValueError(f'{kind} 需要返回实例表的 Lua 函数体。')
        _rules(kind, definition['parameters'])
    library = {**LIBRARY, **custom}
    groups = {}
    for kind, group in compositions.items():
        require_fields(group, ('members', 'parameters', 'lua', 'interface'), ('members',))
        if 'lua' in group and (not isinstance(group['lua'], str) or not group['lua'].strip()):
            raise ValueError(f'{kind} 的 Lua 需返回组合方法表。')
        members = group['members']
        _names(members, 'members')
        if not members:
            raise ValueError(f'{kind} 缺少成员。')
        parameters = deepcopy(group.get('parameters', {}))
        _rules(kind, parameters)
        used, slots = set(), set()
        for name, member in members.items():
            require_fields(member, ('type', 'defaults', 'parameters', 'controls'), ('type',))
            child = member['type']
            if not isinstance(child, str) or child not in library:
                raise ValueError(f'{kind}/{name} 需要已知版本的基础组件，不能嵌套组合。')
            rules = library[child]['parameters']
            values, links = member.get('defaults', {}), member.get('parameters', {})
            _values(f'{kind}/{name}', rules, values)
            _names(links, 'parameters')
            if links.keys() & values.keys():
                raise ValueError(f'{kind}/{name} 的同一参数不能同时接入公开参数和固定默认值。')
            for key, public in links.items():
                if key not in rules or not isinstance(public, str) or public not in parameters:
                    raise ValueError(f'{kind}/{name}.{key} 需要已声明的成员参数和公开参数。')
                rule, target = parameters[public], rules[key]
                if rule['type'] != target['type']:
                    raise ValueError(f'{kind}.{public} 与 {name}.{key} 参数类型不同。')
                # Every consumer constrains the shared control in the inspector.
                for bound, choose in (('min', max), ('max', min)):
                    if bound in target:
                        rule[bound] = choose(rule.get(bound, target[bound]), target[bound])
                validate_parameter(f'{kind}.{public}', rule, rule['default'])
                used.add(public)
            controls = member.get('controls', {})
            _names(controls, 'controls')
            if 'interface' in library[child]:
                check_interface(f'{kind}/{name}', library[child]['interface'], controls)
            for slot in controls.values():
                if not isinstance(slot, str) or slot in slots:
                    raise ValueError(f'{kind}/{name} 的控件角色必须唯一。')
                _names({slot: None}, '控件角色')
                slots.add(slot)
        if used != parameters.keys():
            raise ValueError(f'{kind} 存在未接入成员的公开参数。')
        if 'interface' in group:
            check_interface(kind, group['interface'], slots, members)
        groups[kind] = {**group, 'parameters': parameters}
    return {**library, **groups}


def _values(name, rules, values):
    if not isinstance(values, dict) or not values.keys() <= rules.keys():
        raise ValueError(f'{name} 含未声明的参数。')
    for key, value in values.items():
        validate_parameter(f'{name}.{key}', rules[key], value)


def _edit_values(name, previous, changes, reset):
    if (not isinstance(changes, dict) or not isinstance(reset, list)
            or not all(isinstance(k, str) for k in reset) or len(set(reset)) != len(reset)
            or changes.keys() & set(reset) or not (changes or reset)):
        raise ValueError(f'{name} 需要明确且互不重复的修改和恢复项。')
    result = {**previous, **changes}
    for key in reset:
        if key not in previous:
            raise ValueError(f'{name}.{key} 没有可恢复的局部覆盖。')
        del result[key]
    return result


def revise(previous, game):
    """Edits are relative to the prior sparse overrides. Never write through to a definition."""
    if 'components' in game:
        if 'edits' in game:
            raise ValueError('请分别使用完整组件配置或局部修改。')
        spec = game['components']
        require_fields(spec, ('definitions', 'compositions', 'defaults', 'instances'), ('instances',))
        result = {'schema': 1, 'source': 'game.lua', **deepcopy(spec)}
        for key in ('wiring', 'kit_origin'):
            if key in (previous or {}):
                result[key] = deepcopy(previous[key])
    elif previous is None:
        raise ValueError('组件工程需要 game.components.instances。')
    else:
        result = deepcopy(previous)
    if 'wiring' in game:
        result['wiring'] = deepcopy(game['wiring'])
    if 'edits' not in game:
        return result
    edits = game['edits']
    _names(edits, 'edits')
    if not edits:
        raise ValueError('请指定要修改的实例。')
    instances = result['instances']
    for name, edit in edits.items():
        require_fields(edit, ('set', 'reset', 'add', 'remove', 'members', 'bind', 'unbind'))
        if 'add' in edit:
            if len(edit) != 1 or name in instances:
                raise ValueError(f'请为新增实例 {name} 使用独立且尚未使用的标识。')
            instances[name] = deepcopy(edit['add'])
            continue
        if name not in instances:
            raise ValueError(f'找不到组件实例 {name}。')
        if 'remove' in edit:
            if len(edit) != 1 or edit['remove'] is not True:
                raise ValueError(f'移除 {name} 需要单独指定 remove 为 true。')
            del instances[name]
            continue
        instance = instances[name]
        if not edit:
            raise ValueError(f'{name} 缺少要修改的内容。')
        if edit.keys() & {'bind', 'unbind', 'members'} and instance['type'] not in result.get('compositions', {}):
            raise ValueError(f'{name} 不是组合实例。')
        for field, change, reset in (('overrides', 'set', 'reset'), ('controls', 'bind', 'unbind')):
            if change in edit or reset in edit:
                values = _edit_values(name, instance.get(field, {}), edit.get(change, {}), edit.get(reset, []))
                if values:
                    instance[field] = values
                else:
                    instance.pop(field, None)
        if 'members' in edit:
            _names(edit['members'], 'members')
            if not edit['members']:
                raise ValueError(f'{name} 缺少要修改的成员。')
            local = instance.setdefault('member_overrides', {})
            for member, delta in edit['members'].items():
                require_fields(delta, ('set', 'reset'))
                values = _edit_values(f'{name}/{member}', local.get(member, {}),
                                      delta.get('set', {}), delta.get('reset', []))
                if values:
                    local[member] = values
                else:
                    local.pop(member, None)
            if not local:
                instance.pop('member_overrides')
    return result


def _resolve(name, kind, definition, defaults, local, controls, *, member=None, public=None):
    rules = definition['parameters']
    _values(name, rules, local)
    shared = defaults.get(kind, {})
    parameters = {}
    for key, rule in sorted(rules.items()):
        default = shared.get(key, rule['default'])
        inherited = 'project' if key in shared else 'definition'
        via = {}
        if member and key in member.get('parameters', {}):
            link = member['parameters'][key]
            default, inherited = public[link]['value'], 'composition'
            via = {'via': link}
        elif member and key in member.get('defaults', {}):
            default, inherited = member['defaults'][key], 'composition'
        parameters[key] = {**rule, **via, 'default': default, 'default_source': inherited,
                           'definition_default': rule['default'], 'value': local.get(key, default),
                           'source': 'override' if key in local else inherited}
    extra = {}
    if 'interface' in definition:
        if 'members' not in definition:
            check_interface(name, definition['interface'], controls)
        extra['interface'] = deepcopy(definition['interface'])
    return {**extra, 'type': kind, 'definition_sha256': sha(canonical(definition).encode()),
            'parameters': parameters, 'controls': dict(sorted(controls.items()))}


def _members(name, group, row, instance, library, defaults):
    overrides = instance.get('member_overrides', {})
    _names(overrides, 'member_overrides')
    if not overrides.keys() <= group['members'].keys():
        raise ValueError(f'{name} 引用了未声明的组合成员。')
    links, children = {}, {}
    for key, member in sorted(group['members'].items()):
        controls = {}
        for role, slot in sorted(member.get('controls', {}).items()):
            # These are names for controls created by the host, never native object identifiers.
            default = f'{name}/{slot}'
            links[slot] = {'member': key, 'role': role, 'default': default,
                           'source': 'override' if slot in row['controls'] else 'composition'}
            controls[role] = row['controls'].setdefault(slot, default)
        kind = member['type']
        children[key] = _resolve(f'{name}/{key}', kind, library[kind], defaults, overrides.get(key, {}),
                                 controls, member=member, public=row['parameters'])
    if row['controls'].keys() != links.keys():
        raise ValueError(f'{name} 引用了未声明的组合控件角色。')
    row.update(members=children, bindings=links)


def _create(name, row):
    values = {key: param['value'] for key, param in row['parameters'].items()}
    observer = f', observer({lua(name)})' if 'interface' in row else ''
    return f"create({lua(row['type'])}, {lua(values)}, {lua(row['controls'])}{observer})"


def _assemble(library, instances, trace):
    groups, leaves, calls = set(), set(), []
    for name, row in instances.items():
        kind = row['type']
        if 'members' not in row:
            leaves.add(kind)
            target = f'COMPONENTS[{lua(name)}]'
            calls.append(f'{target} = {_create(name, row)}')
            calls.extend(check_methods(name, row, target))
            continue
        groups.add(kind)
        calls.extend(['do', '    local members = {}'])
        for key, child in row['members'].items():
            leaves.add(child['type'])
            path, target = f'{name}/{key}', f'members[{lua(key)}]'
            calls.append(f'    {target} = {_create(path, child)}')
            calls.extend(check_methods(path, child, target))
        observer = f', observer({lua(name)})' if 'interface' in row else ''
        calls.extend([f"    local controls = {lua(row['controls'])}",
                      f'    local group = compositions[{lua(kind)}](members, controls{observer})',
                      f'    assert(type(group) == "table", {lua(kind)})',
                      *check_methods(name, row, 'group'),
                      '    group.members, group.controls = members, controls',
                      f'    COMPONENTS[{lua(name)}] = group', 'end'])

    lines = ['local COMPONENTS = {}', 'do', 'local factories = {}']
    traced = any('interface' in library[k] for k in leaves | groups)
    if traced:
        lines.append(observer_source(trace))
    for kind in sorted(leaves):
        arg = ', observe' if 'interface' in library[kind] else ''
        lines.extend([f'factories[{lua(kind)}] = function(params, controls{arg})', library[kind]['lua'], 'end'])
    if groups:
        lines.append('local compositions = {}')
        for kind in sorted(groups):
            arg = ', observe' if 'interface' in library[kind] else ''
            lines.extend([f'compositions[{lua(kind)}] = function(members, controls{arg})',
                          library[kind].get('lua', 'return {}'), 'end'])
    arg = ', observe' if traced else ''
    lines.extend([f'local function create(kind, params, controls{arg})',
                  f'    local instance = factories[kind](params, controls{arg})',
                  '    assert(type(instance) == "table", kind)',
                  '    instance.controls = controls', '    return instance', 'end', *calls, 'end'])
    return lines


def compile_components(spec, host):
    """Return deterministic source and the exact parameter origins used for this build."""
    require_fields(spec, ('schema', 'source', 'definitions', 'compositions', 'defaults', 'instances',
                          'wiring', 'kit_origin'),
                   ('schema', 'source', 'instances'))
    if type(spec['schema']) is not int or spec['schema'] != 1 or spec['source'] != 'game.lua':
        raise ValueError('组件制作源需要 schema 1 和同目录的 game.lua。')
    if 'kit_origin' in spec:
        validate_origin(spec['kit_origin'])
    library = _definitions(spec.get('definitions', {}), spec.get('compositions', {}))
    defaults, instances = spec.get('defaults', {}), spec['instances']
    _names(defaults, 'defaults', versioned=True)
    _names(instances, 'instances')
    if not instances or not defaults.keys() <= library.keys():
        raise ValueError('请至少声明一个实例，并检查默认值引用的组件版本。')
    for kind, values in defaults.items():
        _values(kind, library[kind]['parameters'], values)

    result, owners = {}, {}
    for name, instance in sorted(instances.items()):
        require_fields(instance, ('type', 'overrides', 'controls', 'member_overrides'), ('type',))
        kind = instance['type']
        if not isinstance(kind, str) or kind not in library:
            raise ValueError(f'{name} 引用了未知的组件类型或版本。')
        definition = library[kind]
        controls = instance.get('controls', {})
        _names(controls, 'controls')
        row = _resolve(name, kind, definition, defaults, instance.get('overrides', {}), controls)
        if 'members' in definition:
            _members(name, definition, row, instance, library, defaults)
        elif 'member_overrides' in instance:
            raise ValueError(f'{name} 不是组合实例。')
        for role, control in row['controls'].items():
            if not isinstance(control, str) or not control.strip() or '\0' in control:
                raise ValueError(f'{name}.{role} 需要实际控件名称。')
            if control in owners:
                raise ValueError(f'控件 {control} 已绑定到 {owners[control]}，无法唯一归属。')
            owners[control] = f'{name}.{role}'
        result[name] = row

    resolved = {'schema': 1, 'host_sha256': sha(host), 'instances': result}
    if 'wiring' in spec:
        wiring_report(result, spec['wiring'])
        resolved['wiring'] = deepcopy(spec['wiring'])
    lines = ['-- Component map: ' + sha(canonical(resolved).encode()),
             '-- Generated from job.json and game.lua.', *_assemble(library, result, spec.get('wiring', {}).get('trace')),
             '-- game.lua', host.decode('utf-8-sig')]
    return '\n'.join(lines).encode('utf-8'), resolved


def composition_recipe(spec, kind):
    """Extract a checked definition with only the custom behavior factories it uses."""
    group = spec.get('compositions', {}).get(kind)
    if group is None:
        raise ValueError(f'工程没有声明组合 {kind}。请先查看 composition_types。')
    used = {member['type'] for member in group['members'].values()}
    result = {'compositions': {kind: group}}
    custom = {key: value for key, value in spec.get('definitions', {}).items() if key in used}
    if custom:
        result['definitions'] = custom
    return deepcopy(result)


def behaviors(instances):
    """Stable identities for the units that own state and observable controls."""
    result = {}
    for name, row in instances.items():
        if 'members' in row:
            result.update({f'{name}/{key}': member for key, member in row['members'].items()})
        else:
            result[name] = row
    return result


def binding_changes(before, after):
    changes = []
    for name in sorted(before.keys() & after.keys()):
        a, b = before[name]['controls'], after[name]['controls']
        for slot in sorted(a.keys() | b.keys()):
            if a.get(slot) != b.get(slot):
                changes.append({'instance': name, 'slot': slot, 'before': a.get(slot), 'after': b.get(slot)})
    return changes


def parameter_changes(before, after):
    changes = []
    for name in sorted(before.keys() | after.keys()):
        left, right = before.get(name), after.get(name)
        if not left or not right or left['type'] != right['type']:
            changes.append({'instance': name, 'before': left and left['type'], 'after': right and right['type']})
            continue
        for key in sorted(left['parameters'].keys() | right['parameters'].keys()):
            a, b = left['parameters'].get(key), right['parameters'].get(key)
            if canonical(a) != canonical(b):
                changes.append({'instance': name, 'parameter': key, 'before': a, 'after': b})
    return changes

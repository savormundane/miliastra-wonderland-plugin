"""Author-supplied client interfaces. Wiring describes dependencies, never runs a second dispatch loop."""
from copy import deepcopy
import re

from authoring_io import require_fields
from miliastra.assets.pipeline import lua


def _ids(values, label):
    if (not isinstance(values, list) or any(not isinstance(v, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*', v)
                                           for v in values) or len(values) != len(set(values))):
        raise ValueError(f'{label} 需要不重复的稳定标识列表。')
    return set(values)


def check_interface(name, interface, slots, members=()):
    require_fields(interface, ('actions', 'reset', 'startup'), ('actions',))
    actions = interface['actions']
    if not isinstance(actions, dict) or not actions:
        raise ValueError(f'{name} 至少需要声明一个动作。')
    _ids(list(actions), f'{name}.actions')
    if 'reset' in interface and (not isinstance(interface['reset'], str) or interface['reset'] not in actions):
        raise ValueError(f'{name} 的重置动作未声明。')
    needed = _ids(interface.get('startup', []), f'{name}.startup')
    for action, port in actions.items():
        require_fields(port, ('label', 'owner', 'input', 'feedback'))
        if 'label' in port and (not isinstance(port['label'], str) or not port['label'].strip()):
            raise ValueError(f'{name}.{action} 的动作名称无效。')
        if 'owner' in port and (not isinstance(port['owner'], str) or port['owner'] not in members):
            raise ValueError(f'{name}.{action} 的状态归属需要指向组合成员。')
        if 'input' in port:
            needed.update(_ids([port['input']], f'{name}.{action}.input'))
        needed.update(_ids(port.get('feedback', []), f'{name}.{action}.feedback'))
    if missing := needed.difference(slots):
        raise ValueError(f'{name} 缺少接口所需控件角色 ' + '、'.join(sorted(missing)) + '。')


def action_index(instances):
    """Map reported actions to the state owner, independently of pointer targets."""
    result = {}
    for name, row in instances.items():
        items = {name: row, **{f'{name}/{k}': v for k, v in row.get('members', {}).items()}}
        for path, item in items.items():
            for action, port in item.get('interface', {}).get('actions', {}).items():
                owner = f"{path}/{port['owner']}" if 'owner' in port else path
                result[path, action] = {'owner': owner, 'label': port.get('label', action)}
    return result


def wiring_report(instances, wiring):
    """Check explicit edges. Untyped legacy hosts remain inspectable with unknown coverage."""
    require_fields(wiring, ('required', 'optional', 'links', 'trace'))
    required = _ids(wiring.get('required', []), 'wiring.required')
    optional = _ids(wiring.get('optional', []), 'wiring.optional')
    if required & optional or type(wiring.get('trace', False)) is not bool:
        raise ValueError('必需与可选实例不能重复，trace 需要布尔值。')
    if absent := required - instances.keys():
        raise ValueError('入口缺少必需实例 ' + '、'.join(sorted(absent)) + '。请检查所选组合或更换入口。')
    links = wiring.get('links', [])
    if not isinstance(links, list):
        raise ValueError('wiring.links 需要依赖列表。')
    paths = {f'{name}/{member}' for name, row in instances.items() for member in row.get('members', {})}
    paths.update(name for name, row in instances.items() if 'members' not in row)
    paths.update(port['owner'] for port in action_index(instances).values())
    edges = set()
    for link in links:
        require_fields(link, ('from', 'to', 'reason'), ('from', 'to', 'reason'))
        if any(not isinstance(v, str) or not v.strip() for v in link.values()):
            raise ValueError('依赖需要来源、目标和联动原因。')
        edge = link['from'], link['to']
        if edge in edges or edge[0] == edge[1] or not set(edge) <= paths:
            raise ValueError(f'请核对依赖 {edge[0]} → {edge[1]}。两端需是不同的实例、组合成员或有独立状态的组合，且不能重复。')
        edges.add(edge)
    pending = sorted(instances.keys() - required - optional)
    return {'status': 'pending' if pending else 'declared', 'required': sorted(required),
            'optional': sorted(optional), 'undeclared': pending, 'links': deepcopy(links),
            'trace': wiring.get('trace', False)}


def startup_controls(instances):
    checks = {}
    for name, row in instances.items():
        items = {name: row, **{f'{name}/{k}': v for k, v in row.get('members', {}).items()}}
        for path, item in items.items():
            for role in item.get('interface', {}).get('startup', []):
                checks[item['controls'][role]] = {'instance': path, 'role': role}
    return checks


def validate_origin(origin):
    """Keep portable authoring metadata separate from the generated Lua and the playable file."""
    require_fields(origin, ('type', 'title', 'sha256', 'editor_checks'), ('type', 'title', 'sha256', 'editor_checks'))
    if (not isinstance(origin['type'], str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*@[1-9][0-9]*', origin['type'])
            or not isinstance(origin['title'], str) or not origin['title'].strip()
            or not isinstance(origin['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', origin['sha256'])
            or not isinstance(origin['editor_checks'], list)
            or any(not isinstance(c, str) or not c.strip() for c in origin['editor_checks'])):
        raise ValueError('模板来源需要版本、标题、内容摘要和待验事项。')


# Ordinary Lua. No custom globals, input interception, runtime plugin or native API extension.
# Each participating definition calls observe(action, accepted, reason, before, after) itself.
_TRACE = r'''local observationIndex = 0
local function observationValue(value)
    local kind = type(value)
    if kind == "boolean" then return value and "b1" or "b0" end
    if kind == "number" then return "n" .. tostring(value) end
    if kind == "string" and #value <= 512 then
        return "s" .. string.gsub(value, "[%%\t\r\n%z]", function(c)
            return string.format("%%%02X", string.byte(c))
        end)
    end
    return "-"
end
local function observer(path)
    local counts = {}
    return function(action, accepted, reason, before, after)
        observationIndex = observationIndex + 1
        counts[action] = (counts[action] or 0) + 1
        print("MW.ACTION.1", path, action, counts[action], observationValue(accepted),
              observationValue(reason), observationValue(before), observationValue(after), observationIndex)
    end
end'''


def observer_source(enabled):
    return _TRACE if enabled else 'local function observer(path) return function() end end'


def check_methods(path, row, variable):
    return [f'    assert(type({variable}[{lua(key)}]) == "function", {lua(path + "." + key)})'
            for key in sorted(row.get('interface', {}).get('actions', {}))]

"""Prepare independent, author-specified checks against one final client build."""
from copy import deepcopy
import json
import math

from authoring_io import require_fields
from miliastra.client.components import _names
from miliastra.client.interfaces import action_index


def _reference(instances, path, key):
    name, _, member = path.partition('/')
    row = instances.get(name, {})
    if member:
        row = row.get('members', {}).get(member, {})
    if key not in row.get('parameters', {}):
        raise ValueError(f'断言引用了不存在的参数 {path}.{key}。')
    return row['parameters'][key]['value']


def expectation_refs(rule):
    """Allow only author-declared references and bounded integer arithmetic, never expressions."""
    require_fields(rule, ('parameter', 'times', 'limit'), ('parameter',))
    refs = [rule['parameter']]
    if 'limit' in rule:
        refs.append(rule['limit'])
    for ref in refs:
        if (not isinstance(ref, list) or len(ref) != 2 or not all(isinstance(k, str) and k for k in ref)
                or any(not k for k in ref[0].split('/'))):
            raise ValueError('预期参数需使用 [实例或实例/成员, 参数名]。')
    return refs


def _resolve_expectation(row, instances):
    rule = row.pop('expected_from')
    if row.get('kind') != 'control' or row.get('field') != 'text' or 'equals' in row:
        raise ValueError('expected_from 只适用于控件文字断言，并与 equals 二选一。')
    values = [_reference(instances, *ref) for ref in expectation_refs(rule)]
    times = rule.get('times', 1)
    if type(times) is not int or times < 0 or any(type(v) is not int for v in values):
        raise ValueError('expected_from 需要整数参数和非负整数倍数。')
    value = values[0] * times
    if len(values) == 2:
        value = min(value, values[1])
    if abs(value) > 2**53 - 1:
        raise ValueError('预期值超过可精确比较的整数范围。')
    row['equals'] = str(value)


# The backend's log assertion matches substrings. Its query assertion sees the exact
# snapshot at the requested step, even during a pause or with later events pending.
_DECISION_QUERY = r'''
local actual = "missing"
for _, line in ipairs(query.logs()) do
    if line:sub(1, #prefix) == prefix then
        if actual ~= "missing" then actual = "invalid" break end
        actual = line:sub(#prefix + 1):match("^(b[01])\t[^\t]+\t[^\t]+\t[^\t]+\t[1-9]%d*$") or "invalid"
    end
end
if actual ~= expected then error(prefix .. expected .. "\t" .. actual, 0) end
'''


def _resolve_decision(row, actions):
    """Check one complete, unambiguous action report at assertion time."""
    fields = ('kind', 'at', 'action', 'occurrence', 'equals')
    require_fields(row, fields, fields)
    action, occurrence, accepted = row['action'], row['occurrence'], row['equals']
    if (not isinstance(action, list) or len(action) != 2 or not all(isinstance(k, str) for k in action)
            or tuple(action) not in actions or type(occurrence) is not int or occurrence < 1
            or type(accepted) is not bool):
        raise ValueError('判定断言需要已声明的 [实例, 动作]、从 1 开始的次数以及接受或拒绝的布尔预期。')
    prefix = '\t'.join(('MW.ACTION.1', *action, str(occurrence), ''))
    expected = 'b1' if accepted else 'b0'
    source = f'local prefix, expected = {json.dumps(prefix, ensure_ascii=False)}, "{expected}"\n'
    at = row['at']
    row.clear()
    row.update(kind='lua', at=at, source=source + _DECISION_QUERY)


def add_regressions(existing, extra):
    _names(extra, 'additional_regressions')
    if not extra or existing.keys() & extra.keys():
        raise ValueError('请提供新增回归用例，并使用与现有用例不同的标识。')
    return {**existing, **extra}


def validate_paint(checks):
    if not isinstance(checks, list) or not checks:
        raise ValueError('Render checks require rendering and a nonempty list')
    for check in checks:
        require_fields(check, ('name', 'width', 'height', 'left', 'bottom', 'text', 'visible_text'), ('name',))
        if not isinstance(check['name'], str) or not check['name'] or len(check) == 1:
            raise ValueError('Named render expectation required')
        if 'visible_text' in check and (not isinstance(check['visible_text'], str) or
                                        not check['visible_text'].strip() or 'text' in check):
            raise ValueError('visible_text 需要预期看到的非空文字，不能同时设置 text。')


def pointer_events(case):
    """Expand a position into a real down/up pair. Never look up where a named button moved to."""
    if not isinstance(case, dict) or not isinstance(case.get('events'), list):
        return case
    events = []
    for event in case['events']:
        if not isinstance(event, dict) or event.get('kind') != 'tap':
            events.append(event)
            continue
        required = ('kind', 'x', 'y', 't')
        require_fields(event, required, required)
        if any(type(event[k]) not in (int, float) or not math.isfinite(event[k])
               for k in ('x', 'y', 't')) or event['t'] < 0:
            raise ValueError('tap 需要画面坐标 x、y 和非负时间 t。')
        for action in ('down', 'up'):
            events.append({'kind': 'pointer', 'source': 'desktop', 't': event['t'],
                           'payload': {'type': action, 'x': event['x'], 'y': event['y']}})
    return {**case, 'events': events}


def resolve_regressions(cases, mapping):
    """Resolve explicit [instance, role] references for this build. Never derive expected values from playback."""
    _names(cases, 'regressions')
    if not cases:
        raise ValueError('regressions 需要至少一条命名用例。')
    instances = mapping.get('instances', {}) if mapping else {}
    actions = action_index(instances) if mapping and mapping.get('wiring', {}).get('trace') else None
    result = deepcopy(cases)
    for key, case in result.items():
        require_fields(case, ('name', 'events', 'asserts', 'dt', 'duration', 'format', 'version', 'playerCount', 'render_checks'),
                       ('events', 'asserts'))
        if 'render_checks' in case:
            validate_paint(case['render_checks'])
        if 'name' in case and not isinstance(case['name'], str):
            raise ValueError(f'回归用例 {key} 的名称需要是文本。')
        players = case.get('playerCount', 1)
        if (not isinstance(case['events'], list) or not isinstance(case['asserts'], list)
                or not case['asserts'] or type(players) is not int or players != 1):
            raise ValueError(f'回归用例 {key} 需要单人事件列表和非空断言。')
        for rows, kind in ((case['events'], 'click'), (case['asserts'], 'control')):
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError(f'回归用例 {key} 的事件与断言需要是对象。')
                if kind == 'control' and row.get('kind') == 'decision':
                    if actions is None:
                        raise ValueError(f'回归用例 {key} 需要判定报告。请在入口设置 wiring.trace 为 true，或改用控件断言。')
                    _resolve_decision(row, actions)
                    continue
                if 'expected_from' in row:
                    if kind != 'control':
                        raise ValueError('事件不能设置 expected_from。')
                    _resolve_expectation(row, instances)
                if 'binding' not in row:
                    continue
                ref = row.pop('binding')
                if (row.get('kind') != kind or row.keys() & {'name', 'id', 'payload'}
                        or not isinstance(ref, list) or len(ref) != 2 or not all(isinstance(x, str) for x in ref)):
                    raise ValueError(f'用例 {key} 的 binding 只用于点击和控件断言，需单独指定 [实例名, 角色]。')
                instance, role = ref
                if instance not in instances or role not in instances[instance]['controls']:
                    raise ValueError(f'用例 {key} 找不到绑定 {instance}/{role}。')
                row['name'] = instances[instance]['controls'][role]
    return {name: pointer_events(case) for name, case in result.items()}

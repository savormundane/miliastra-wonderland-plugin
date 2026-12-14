"""Compare only the controls explicitly associated with a particular build and instance."""
import re

from authoring_io import canonical, require_fields, sha
from miliastra.client.components import behaviors, binding_changes, parameter_changes, validate_parameter
from miliastra.client.interfaces import check_interface, wiring_report
from miliastra.client.observations import decisions


def _hash(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)


def _row(row, *, group=False):
    fields = ('type', 'definition_sha256', 'parameters', 'controls')
    if group:
        fields += ('members', 'bindings')
    require_fields(row, (*fields, 'interface'), fields)
    if (not isinstance(row['type'], str) or not _hash(row['definition_sha256'])
            or not isinstance(row['parameters'], dict) or not isinstance(row['controls'], dict)):
        raise ValueError('实例映射字段无效。')
    if 'interface' in row:
        check_interface(row['type'], row['interface'], row['controls'], row.get('members', ()))
    for key, param in row['parameters'].items():
        if (not isinstance(param, dict) or not {'type', 'value', 'default', 'source'} <= param.keys()
                or param['source'] not in ('definition', 'project', 'composition', 'override')):
            raise ValueError('实例参数来源无效。')
        validate_parameter(key, param, param['value'])
        validate_parameter(key, param, param['default'])


def _group(name, row):
    members, bindings = row['members'], row['bindings']
    if (not isinstance(members, dict) or not members or not isinstance(bindings, dict)
            or bindings.keys() != row['controls'].keys()):
        raise ValueError('组合成员或控件角色不匹配。')
    expected = {}
    for child, detail in members.items():
        if not child or '/' in child:
            raise ValueError('组合成员标识无效。')
        _row(detail)
        for role, control in detail['controls'].items():
            expected[child, role] = control
        for param in detail['parameters'].values():
            if 'via' in param:
                public = row['parameters'].get(param['via'])
                if not public or public['value'] != param['default'] or public['type'] != param['type']:
                    raise ValueError('组合参数与成员的继承值不匹配。')
    for slot, link in bindings.items():
        fields = ('member', 'role', 'source', 'default')
        require_fields(link, fields, fields)
        if (link['default'] != f'{name}/{slot}' or link['source'] not in ('composition', 'override')
                or link['source'] == 'composition' and row['controls'][slot] != link['default']
                or expected.pop((link['member'], link['role']), None) != row['controls'][slot]):
            raise ValueError('组合控件与成员绑定不一致。')
    if expected:
        raise ValueError('组合控件缺少成员绑定。')


def _controls(mapping, artifact):
    fields = ('schema', 'instances', 'project', 'host_sha256', 'layout_sha256', 'script_sha256', 'artifact_sha256')
    require_fields(mapping, (*fields, 'wiring'), fields)
    if (type(mapping['schema']) is not int or mapping['schema'] != 1 or mapping['artifact_sha256'] != artifact
            or not isinstance(mapping['project'], str) or not isinstance(mapping['instances'], dict)
            or not mapping['instances'] or not all(_hash(mapping[key]) for key in fields if key.endswith('_sha256'))):
        raise ValueError('组件映射与本次关卡不一致。')
    names = set()
    for name, row in mapping['instances'].items():
        if not name or '/' in name or not isinstance(row, dict):
            raise ValueError('实例标识或映射无效。')
        _row(row, group='members' in row)
        for control in row['controls'].values():
            if not isinstance(control, str) or not control.strip() or control in names:
                raise ValueError('组件观察需要唯一的控件名。')
            names.add(control)
        if 'members' in row:
            _group(name, row)
    if 'wiring' in mapping:
        wiring_report(mapping['instances'], mapping['wiring'])
    return names


def verify_map(mapping, artifact, code):
    names = _controls(mapping, artifact)
    source = code.split('\n', 2)[-1] if code.startswith('-- qianxing-template-alias: ') else code
    meta = {k: mapping[k] for k in ('schema', 'host_sha256', 'instances', 'wiring') if k in mapping}
    header = '-- Component map: ' + sha(canonical(meta).encode()) + '\n'
    if not source.startswith(header) or sha(source.encode()) != mapping['script_sha256']:
        raise ValueError('组件参数或观察绑定与关卡挂载脚本不匹配，请使用原始成品。')
    return sorted(names)


def validate_observations(binding, points):
    names = _controls(binding['component_map'], binding['artifact_sha256'])
    for point in points:
        states = point.get('controls', {})
        if not isinstance(states, dict) or states.keys() != names:
            raise ValueError('关键帧与实例观察列表不匹配。')
        for state in states.values():
            if not isinstance(state, dict) or state.get('status') not in ('observed', 'missing', 'ambiguous'):
                raise ValueError('关键帧中的实例观察无效。')
            if state['status'] == 'observed' and (
                not _hash(state.get('state')) or type(state.get('pressed')) is not bool
                or state.get('text') is not None and not isinstance(state['text'], str)
            ):
                raise ValueError('关键帧中的控件状态无效。')


def _instance(name, controls, previous, points):
    row = {'instance': name, 'first_difference': None, 'presses': 0, 'original_presses': 0, 'unresolved': [],
           'actions': 0, 'original_actions': 0, 'first_rule_difference': None}
    for index, (before, after) in enumerate(zip(previous, points)):
        left, right = decisions(before, name), decisions(after, name)
        row['original_actions'] += len(left)
        row['actions'] += len(right)
        if left != right and row['first_rule_difference'] is None:
            row['first_rule_difference'] = index
            if not row['first_difference']:
                row['first_difference'] = {'index': index, 'kind': 'rule'}
        for slot, control in controls.items():
            a, b = before['controls'][control], after['controls'][control]
            if a['status'] != 'observed' or b['status'] != 'observed':
                if control not in row['unresolved']:
                    row['unresolved'].append(control)
                continue
            row['presses'] += int(b['pressed'])
            row['original_presses'] += int(a['pressed'])
            if not row['first_difference'] and (a['state'], a['pressed']) != (b['state'], b['pressed']):
                row['first_difference'] = {'index': index, 'control': control, 'role': slot,
                                           'before': a.get('text'), 'after': b.get('text')}
    exercised = (row['actions'] or row['presses']) and (row['original_actions'] or row['original_presses'])
    row['status'] = ('incomplete' if row['unresolved'] or not controls and not exercised else
                     'not_exercised' if not exercised else
                     'changed' if row['first_difference'] else 'same')
    return row


def _downstream(links, targets, observed):
    """Reachability is a declared relationship, not evidence of causation."""
    paths = {target: [] for target in sorted(targets)}
    pending = list(paths)
    for current in pending:
        for link in links:
            target = link['to']
            if link['from'] == current and target not in paths:
                paths[target] = [*paths[current], link]
                pending.append(target)
    return {name: paths[name] for name in sorted(observed - targets) if name in paths}


def _compatible(left, right):
    return (left.keys() == right.keys() and all(
        left[key]['parameters'].keys() == right[key]['parameters'].keys() and
        all(left[key][field] == right[key][field] for field in ('type', 'controls', 'definition_sha256'))
        for key in left))


def compare_instances(original, binding, previous, points):
    a, b = original.get('component_map'), binding.get('component_map')
    if not a or not b or a['project'] != b['project']:
        return {'status': 'not_comparable', 'reason': '缺少同一工程的两份组件映射。'}
    roots_a, roots_b = a['instances'], b['instances']
    bindings = binding_changes(roots_a, roots_b)
    if bindings:
        return {'status': 'not_comparable', 'binding_changes': bindings,
                'reason': '控件绑定发生变化，无法单独归因到参数。保留原坐标逐帧对照。'}
    left, right = behaviors(roots_a), behaviors(roots_b)
    if (a['host_sha256'] != b['host_sha256'] or a['layout_sha256'] != b['layout_sha256']
            or a.get('wiring') != b.get('wiring')
            or not _compatible(roots_a, roots_b) or not _compatible(left, right)):
        return {'status': 'not_comparable', 'reason': '手写脚本、布局、组件定义或接线已变，保留逐帧对照。'}
    changes = parameter_changes(left, right)
    # A local override may shield an instance from a change to the project default.
    targets = {change['instance'] for change in changes
               if canonical(change['before']['value']) != canonical(change['after']['value'])}
    rows = [_instance(name, instance['controls'], previous, points) for name, instance in sorted(right.items())]
    # A composition can own an action independently. Its controls already belong to the individual members.
    reported = {event['owner'] for take in (previous, points) for point in take for event in point.get('actions', [])}
    rows.extend(_instance(name, {}, previous, points) for name in sorted(reported - right.keys()))
    observed = {row['instance'] for row in rows if row['first_difference']}
    linked = _downstream(b.get('wiring', {}).get('links', []), targets, observed)
    outside = observed - targets - linked.keys()
    if outside:
        status = 'outside'
    elif any(row['status'] in ('incomplete', 'not_exercised') for row in rows):
        status = 'incomplete'
    elif targets - observed:
        status = 'no_effect'
    elif linked:
        status = 'linked'
    else:
        status = 'within_observations' if targets else 'same'
    result = {'status': status, 'changes': changes, 'instances': rows, 'targets': sorted(targets),
              'outside': sorted(outside), 'changed': sorted(observed), 'linked': linked}
    groups = {}
    for name, row in roots_b.items():
        if 'members' in row:
            paths = {f'{name}/{key}' for key in row['members']}
            owners = paths | {name}
            groups[name] = {'members': sorted(paths), 'targets': sorted(paths & targets),
                            'changed': sorted(owners & observed), 'outside': sorted(owners & outside),
                            'linked': sorted(owners & linked.keys())}
    if groups:
        result['compositions'] = groups
        result['composition_changes'] = [c for c in parameter_changes(roots_a, roots_b) if c['instance'] in groups]
    return result

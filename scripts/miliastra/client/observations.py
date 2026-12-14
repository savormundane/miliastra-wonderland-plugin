"""Read opt-in action reports from the bound script. Plain log lines are never rule assertions."""
from collections import Counter
import math
from urllib.parse import unquote

from authoring_io import require_fields
from miliastra.client.interfaces import action_index


def _scalar(value):
    if value == '-':
        return None
    if value in ('b0', 'b1'):
        return value == 'b1'
    if value.startswith('s'):
        return unquote(value[1:], errors='strict')
    if value.startswith('n'):
        number = float(value[1:])
        if math.isfinite(number):
            return int(number) if number.is_integer() and abs(number) < 2**53 else number
    raise ValueError('无效的动作观察值。')


def collect_actions(binding, points):
    """Replace the private wire format with scalar observations. Replays collect fresh events."""
    mapping = binding.get('component_map', {})
    if not mapping.get('wiring', {}).get('trace'):
        return
    ports = action_index(mapping['instances'])
    seq = 0
    for point in points:
        events = point['actions'] = []
        for at, line in point.pop('action_logs'):
            try:
                _, path, action, occurrence, decision, reason, before, after, number = line.split('\t')
                if int(number) != seq + 1:
                    raise ValueError('动作序号不连续')
                seq += 1
                port = ports[path, action]
                events.append({'at': at, 'instance': path, 'action': action, 'occurrence': int(occurrence), **port,
                               'accepted': _scalar(decision), 'reason': _scalar(reason),
                               'before': _scalar(before), 'after': _scalar(after)})
            except (KeyError, ValueError, OverflowError) as exc:
                raise ValueError(f'第 {point["frame"]} 帧的动作记录与声明不符。请检查 observe 的动作名和参数。') from exc


def _value(value):
    return (value is None or type(value) is bool or isinstance(value, str) and len(value) <= 512
            or type(value) in (float, int) and math.isfinite(value))


def validate_actions(binding, points):
    mapping = binding.get('component_map', {})
    trace = mapping.get('wiring', {}).get('trace', False)
    ports = action_index(mapping['instances']) if trace else {}
    fields = ('at', 'instance', 'action', 'occurrence', 'owner', 'label', 'accepted', 'reason', 'before', 'after')
    seen = Counter()
    last = 0
    for point in points:
        if ('actions' in point) != trace or 'action_logs' in point or not isinstance(point.get('actions', []), list):
            raise ValueError('动作记录与此版本的观察设置不匹配。')
        for event in point.get('actions', []):
            require_fields(event, fields, fields)
            if not all(isinstance(event[k], str) for k in ('instance', 'action', 'owner', 'label')):
                raise ValueError('动作记录缺少动作或状态归属。')
            key = (event['instance'], event['action'])
            seen[key] += 1
            port = ports.get(key)
            if (not port or any(port[k] != event[k] for k in ('owner', 'label'))
                    or type(event['occurrence']) is not int or event['occurrence'] != seen[key]
                    or type(event['at']) not in (float, int) or not last <= event['at'] <= point['at'] + 1e-7
                    or type(event['accepted']) is not bool
                    or event['reason'] is not None and not isinstance(event['reason'], str)
                    or not all(_value(event[k]) for k in ('before', 'after', 'reason'))):
                raise ValueError('动作记录的接口、判定、状态或时间不符合本次声明。')
            last = event['at']
        last = point['at']


def action_summary(binding, points):
    mapping = binding.get('component_map', {})
    ports = action_index(mapping.get('instances', {}))
    events = [event for p in points for event in p.get('actions', [])]
    seen = Counter((row['instance'], row['action']) for row in events)
    return {'enabled': mapping.get('wiring', {}).get('trace', False),
            'observed': len(events), 'rejected': sum(not event['accepted'] for event in events),
            'unobserved': [f'{path}.{action}' for path, action in sorted(ports.keys() - seen.keys())],
            'first_rejection': next((i for i, p in enumerate(points)
                                     if any(not row['accepted'] for row in p.get('actions', []))), None)}


def decisions(point, owner=None):
    """Compare ordered, typed observations within an input interval, not log text or frame numbers."""
    return [tuple((type(e[k]), e[k]) for k in ('instance', 'action', 'accepted', 'reason', 'before', 'after'))
            for e in point.get('actions', []) if owner is None or e['owner'] == owner]

"""Motion for placed elements: spin, swing, back-and-forth and free paths.

Every kind becomes a native path mover (`add_native_movers`): a list of waypoints, each
an offset from the starting position in metres, a rotation from the starting rotation
in degrees (Unity order, z then x then y) and the seconds taken to reach it, plus how the
path repeats. The web preview plays the same waypoints, so what moves there is what was
written into the level.
"""

AXES = {'x': 0, 'y': 1, 'z': 2}
LOOPS = ('once', 'bounce', 'restart')


def _seconds(value, label):
    if type(value) not in (int, float) or not 0 < value <= 2400:
        raise ValueError(f'{label} 需为 0–2400 秒之间的数')
    return float(value)


def _axis(value, label):
    if value not in AXES:
        raise ValueError(f'{label} 的 axis 只能是 x、y 或 z')
    return AXES[value]


def _turn(axis, degrees):
    rotation = [0.0, 0.0, 0.0]
    rotation[axis] = float(degrees)
    return rotation


def _fields(spec, allowed, required, label):
    """Name the motion and the exact keys, the way the rest of the layout reports mistakes."""
    if not isinstance(spec, dict):
        raise ValueError(f'{label} 需为对象，可写 ' + '、'.join(allowed))
    unknown, missing = sorted(set(spec) - set(allowed)), [k for k in required if k not in spec]
    if unknown or missing:
        parts = ([f"不认识 {'、'.join(unknown)}"] if unknown else []) + ([f"缺少 {'、'.join(missing)}"] if missing else [])
        raise ValueError(f"{label}：{'；'.join(parts)}（可写 {'、'.join(allowed)}）")


def waypoints(motion, label='motion'):
    """(waypoints, loop) for a motion; each waypoint has position_m, rotation_deg and seconds."""
    if isinstance(motion, dict) and 'active' in motion:
        if type(motion['active']) is not bool:
            raise ValueError(f'{label}.active 须为 true 或 false')
        motion = {k: v for k, v in motion.items() if k != 'active'}
    if not isinstance(motion, dict) or len(motion) != 1:
        raise ValueError(f'{label} 只写一种：spin、swing、move 或 path')
    (kind, spec), = motion.items()
    if kind == 'spin':
        _fields(spec, ('axis', 'seconds', 'reverse'), ('axis', 'seconds'), label + '.spin')
        axis, period = _axis(spec['axis'], label), _seconds(spec['seconds'], label + '.spin.seconds')
        sign = -1 if spec.get('reverse', False) is True else 1
        if type(spec.get('reverse', False)) is not bool:
            raise ValueError(label + '.spin.reverse 需为 true 或 false')
        steps = [{'position_m': [0.0, 0.0, 0.0], 'rotation_deg': _turn(axis, sign * 90 * k), 'seconds': period / 4}
                 for k in range(1, 5)]
        return steps, 'restart'
    if kind == 'swing':
        _fields(spec, ('axis', 'angle_deg', 'seconds'), ('axis', 'angle_deg', 'seconds'), label + '.swing')
        axis, period = _axis(spec['axis'], label), _seconds(spec['seconds'], label + '.swing.seconds')
        angle = spec['angle_deg']
        if type(angle) not in (int, float) or not 0 < angle <= 170:
            raise ValueError(label + '.swing.angle_deg 需在 0–170 度之间')
        steps = [{'position_m': [0.0, 0.0, 0.0], 'rotation_deg': _turn(axis, a), 'seconds': period / 4}
                 for a in (angle, 0, -angle, 0)]
        return steps, 'restart'
    if kind == 'move':
        _fields(spec, ('offset_m', 'seconds'), ('offset_m', 'seconds'), label + '.move')
        offset = spec['offset_m']
        if (not isinstance(offset, list) or len(offset) != 3 or any(type(v) not in (int, float) for v in offset)
                or not any(offset)):
            raise ValueError(label + '.move.offset_m 需为非零的 [x, y, z] 米')
        period = _seconds(spec['seconds'], label + '.move.seconds')
        steps = [{'position_m': [float(v) for v in offset], 'rotation_deg': [0.0, 0.0, 0.0], 'seconds': period / 2},
                 {'position_m': [0.0, 0.0, 0.0], 'rotation_deg': [0.0, 0.0, 0.0], 'seconds': period / 2}]
        return steps, 'restart'
    if kind == 'path':
        _fields(spec, ('waypoints', 'loop'), ('waypoints',), label + '.path')
        loop = spec.get('loop', 'restart')
        if loop not in LOOPS:
            raise ValueError(label + '.path.loop 只能是 once、bounce 或 restart')
        steps = []
        if not isinstance(spec['waypoints'], list) or not 1 <= len(spec['waypoints']) <= 20:
            raise ValueError(label + '.path.waypoints 需有 1–20 个点')
        for i, step in enumerate(spec['waypoints']):
            _fields(step, ('position_m', 'rotation_deg', 'seconds'), ('seconds',), label + '.path.waypoints')
            row = {}
            for key in ('position_m', 'rotation_deg'):
                value = step.get(key, [0, 0, 0])
                if not isinstance(value, list) or len(value) != 3 or any(type(v) not in (int, float) for v in value):
                    raise ValueError(f'{label}.path.waypoints[{i}].{key} 需为三个数')
                row[key] = [float(v) for v in value]
            row['seconds'] = _seconds(step['seconds'], f'{label}.path.waypoints[{i}].seconds')
            steps.append(row)
        return steps, loop
    raise ValueError(f'{label} 只能是 spin、swing、move 或 path')


def mover(motion, name, label='motion'):
    """One named path mover with its initial activation state."""
    steps, loop = waypoints(motion, label)
    for step in steps:
        if step['seconds'] > 600:
            raise ValueError(label + ' 每段不能超过 600 秒，请缩短周期')
    return {'name': name, 'active': motion.get('active', True), 'waypoints': steps, 'loop': loop}

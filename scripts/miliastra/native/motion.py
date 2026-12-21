"""Motion for placed elements: spin, swing, back-and-forth and free paths.

Every kind becomes a native path mover (`add_native_movers`): a list of waypoints, each
an offset from the starting position in metres, a rotation from the starting rotation
in degrees (Unity order, z then x then y) and the seconds taken to reach it, plus how the
path repeats. The web preview plays the same waypoints, so what moves there is what was
written into the level.
"""
from authoring_io import schema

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


def waypoints(motion, label='motion'):
    """(waypoints, loop) for a motion; each waypoint has position_m, rotation_deg and seconds."""
    if not isinstance(motion, dict) or len(motion) != 1:
        raise ValueError(f'{label} 只写一种：spin、swing、move 或 path')
    (kind, spec), = motion.items()
    if kind == 'spin':
        schema(spec, ('axis', 'seconds', 'reverse'), ('axis', 'seconds'))
        axis, period = _axis(spec['axis'], label), _seconds(spec['seconds'], label + '.spin.seconds')
        sign = -1 if spec.get('reverse', False) is True else 1
        if type(spec.get('reverse', False)) is not bool:
            raise ValueError(label + '.spin.reverse 需为 true 或 false')
        steps = [{'position_m': [0.0, 0.0, 0.0], 'rotation_deg': _turn(axis, sign * 90 * k), 'seconds': period / 4}
                 for k in range(1, 5)]
        return steps, 'restart'
    if kind == 'swing':
        schema(spec, ('axis', 'angle_deg', 'seconds'), ('axis', 'angle_deg', 'seconds'))
        axis, period = _axis(spec['axis'], label), _seconds(spec['seconds'], label + '.swing.seconds')
        angle = spec['angle_deg']
        if type(angle) not in (int, float) or not 0 < angle <= 170:
            raise ValueError(label + '.swing.angle_deg 需在 0–170 度之间')
        steps = [{'position_m': [0.0, 0.0, 0.0], 'rotation_deg': _turn(axis, a), 'seconds': period / 4}
                 for a in (angle, 0, -angle, 0)]
        return steps, 'restart'
    if kind == 'move':
        schema(spec, ('offset_m', 'seconds'), ('offset_m', 'seconds'))
        offset = spec['offset_m']
        if (not isinstance(offset, list) or len(offset) != 3 or any(type(v) not in (int, float) for v in offset)
                or not any(offset)):
            raise ValueError(label + '.move.offset_m 需为非零的 [x, y, z] 米')
        period = _seconds(spec['seconds'], label + '.move.seconds')
        steps = [{'position_m': [float(v) for v in offset], 'rotation_deg': [0.0, 0.0, 0.0], 'seconds': period / 2},
                 {'position_m': [0.0, 0.0, 0.0], 'rotation_deg': [0.0, 0.0, 0.0], 'seconds': period / 2}]
        return steps, 'restart'
    if kind == 'path':
        schema(spec, ('waypoints', 'loop'), ('waypoints',))
        loop = spec.get('loop', 'restart')
        if loop not in LOOPS:
            raise ValueError(label + '.path.loop 只能是 once、bounce 或 restart')
        steps = []
        if not isinstance(spec['waypoints'], list) or not 1 <= len(spec['waypoints']) <= 20:
            raise ValueError(label + '.path.waypoints 需有 1–20 个点')
        for i, step in enumerate(spec['waypoints']):
            schema(step, ('position_m', 'rotation_deg', 'seconds'), ('seconds',))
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
    """One entry for `add_native_movers`: a named, active path mover."""
    steps, loop = waypoints(motion, label)
    for step in steps:
        if step['seconds'] > 600:
            raise ValueError(label + ' 每段不能超过 600 秒，请缩短周期')
    return {'name': name, 'active': True, 'waypoints': steps, 'loop': loop}

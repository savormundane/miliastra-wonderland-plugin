"""Camera templates (主镜头管理): how the player sees the game, by class or switched by a graph, and cameras that ride on objects."""
from level_authoring import flt, integer, msg, set_section, text
from level_inventory import container, fields, unique, vals
from miliastra.native.components import Problem, flag, keys, on, real, space, words
from miliastra.native.core import get
from miliastra.native.gameplay import put_config
from miliastra.native.scene import encode_vector

FIRST = 1073741825
LOOK = ('mode', 'distance_m', 'zoom_m', 'fov_deg', 'offset_m', 'yaw_deg', 'pitch_deg', 'ignore_collision', 'turns_with', 'only_while_moving',
        'return_deg_per_second', 'damping')
# What the editor fills in for a new template of each mode. `zoom` is how near and far the player may go.
MODES = {
    'over_shoulder': {'number': 1, 'distance': 3, 'zoom': (1.5, 4), 'offset': (.6, .1, 0), 'turns': True, 'ignore': False},
    'top_down': {'number': 2, 'distance': 15, 'zoom': (10, 15), 'offset': (0, 0, 0), 'turns': True, 'ignore': True},
    'first_person': {'number': 3, 'distance': .1, 'zoom': (.1, .1), 'offset': (0, .3, 0), 'turns': False, 'ignore': False},
    'third_person': {'number': 4, 'distance': 6, 'zoom': (1, 30), 'offset': (0, 0, 0), 'turns': False, 'ignore': False},
    'object': {'number': 10, 'distance': 6, 'zoom': (1, 30), 'offset': (0, 0, 0), 'turns': True, 'ignore': False},
}
OBJECT_ONLY = ('only_while_moving', 'return_deg_per_second', 'damping')


def between(value, label, low, high):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem(f'{label} 须是 [最小, 最大]')
    first, last = (real(v, label, low, high) for v in value)
    if first > last:
        raise Problem(f'{label} 的最小值不能大于最大值')
    return first, last


def camera_body(op, label):
    mode = op.get('mode', 'third_person')
    if mode not in MODES:
        raise Problem(f"{label}.mode 须是 {'、'.join(MODES)} 之一")
    usual, object_camera, fixed = MODES[mode], mode == 'object', mode == 'top_down'
    if not object_camera and set(OBJECT_ONLY) & set(op):
        raise Problem(f"{label}：{'、'.join(OBJECT_ONLY)} 只用于 object（跟着物件的镜头）")
    distance = real(op.get('distance_m', usual['distance']), label + '.distance_m', 0, 500, above=True)
    near, far = between(op['zoom_m'], label + '.zoom_m', 0, 500) if 'zoom_m' in op else usual['zoom']
    if 'zoom_m' in op and not near <= distance <= far:
        raise Problem(f'{label}：distance_m 要在 zoom_m 的范围内')
    if 'zoom_m' not in op and 'distance_m' in op:
        near, far = (distance, distance) if fixed or mode == 'first_person' else (min(near, distance), max(far, distance))
    offset = space(op.get('offset_m', list(usual['offset'])), label + '.offset_m')
    if fixed:
        # The view of this camera cannot be turned: one way it looks and one tilt.
        pitch = real(op.get('pitch_deg', 45), label + '.pitch_deg', -89, 89)
        yaw = real(op.get('yaw_deg', 0), label + '.yaw_deg', -180, 180)
        turning = flt(17, pitch) + flt(18, pitch)
    else:
        yaw = 0
        (left, right), (down, up) = (between(op.get(k, [-most, most]), f'{label}.{k}', -most, most) for k, most in (('yaw_deg', 180), ('pitch_deg', 89)))
        turning = flt(15, left) + flt(16, right) + flt(17, down) + flt(18, up)
    turns = flag(op.get('turns_with', usual['turns']), label + '.turns_with')
    ride = b''
    if object_camera:
        speed = real(op.get('return_deg_per_second', 30), label + '.return_deg_per_second', 0, 360)
        ride = on(21, turns) + on(22, flag(op.get('only_while_moving', True), label + '.only_while_moving')) + flt(23, speed) + flt(24, speed)
    damping = space(op['damping'], label + '.damping', positive=True) if 'damping' in op else None
    return (flt(2, distance) + flt(3, real(op.get('fov_deg', 45), label + '.fov_deg', 1, 179)) + msg(4, encode_vector(offset))
            + flt(5, near) + flt(6, far) + integer(12, usual['number']) + on(13, turns and not object_camera) + flt(14, .8 if fixed else 1) + turning
            + on(19, flag(op.get('ignore_collision', usual['ignore']), label + '.ignore_collision')) + (flt(20, yaw) if yaw else b'') + ride
            + on(32, damping is not None) + msg(33, encode_vector(damping) if damping else b'') + integer(37, 1))


def native_camera(data, op):
    """A new camera template, or one written anew under its ID. Graphs switch to a template by its name."""
    keys(op, ('op', 'key', 'replaces', 'name', *LOOK), ('name',), 'native_camera')
    name = words(op['name'], '镜头 name')
    _, root = container(data)
    section = unique(root, 18, default=b'')
    rows = {get(row, 1, 0): get(get(row, 2, default=b''), 1, default=b'').decode('utf-8') for row in vals(fields(section), 1)}
    if any(held == name and ident != op.get('replaces') for ident, held in rows.items()):
        raise Problem(f'关卡里已经有叫 {name} 的镜头')
    if 'replaces' in op and op['replaces'] not in rows:
        raise Problem(f"关卡里没有编号 {op['replaces']} 的镜头")
    ident = op.get('replaces') or max([FIRST - 1, *rows]) + 1
    record = integer(1, ident) + msg(2, text(1, name) + camera_body(op, '镜头 ' + name))
    return set_section(data, 18, put_config(section, record)), {'camera_id': ident, 'name': name, **({'key': op['key']} if 'key' in op else {})}


CAMERA_EDITS = {'native_camera': native_camera}

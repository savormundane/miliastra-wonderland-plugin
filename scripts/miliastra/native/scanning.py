"""Scan tag templates (扫描标签): what makes a thing something the player can pick out by looking at it."""
from level_authoring import flt, integer, msg, set_section, text
from level_inventory import container, unique
from miliastra.native.cameras import between
from miliastra.native.components import EFFECT, ROOT_POINT, Problem, keys, real, shown_effect, whole, words
from miliastra.native.core import get
from miliastra.native.gameplay import config_name, config_record, config_records, next_config_id, put_config
from miliastra.native.scene_edits import append_library_entries

KIND, ANCHOR, BLOCK, TAG, TAB, CODE = 18, 1161822208, 55, 67, 37, 5000
STATES = {'active': (504, '激活状态特效'), 'available': (505, '可用状态特效'), 'disabled': (506, '禁用状态特效')}


def native_scan_tag(data, op):
    keys(op, ('op', 'key', 'replaces', 'name', 'icon_id', 'range_m', 'view', 'effects'), ('name',), 'native_scan_tag')
    name = words(op['name'], '扫描标签 name')
    near, far = between(op.get('range_m', [0, 10]), f'扫描标签 {name} 的 range_m', 0, 500)
    across, tall = (real(v, f'扫描标签 {name} 的 view', 0, 1, above=True) for v in op.get('view', [.7, .7]))
    _, root = container(data)
    section, library = unique(root, 15, default=b''), unique(root, 6, default=b'')
    earlier = config_record(section, op['replaces'], KIND) if 'replaces' in op else None
    if any(get(row, 2, 0) == KIND and config_name(row) == name and row != earlier for row in config_records(section)):
        raise Problem(f'关卡里已经有叫 {name} 的扫描标签')
    point = lambda n: text(n, ROOT_POINT)
    rules = (msg(501) + integer(502, 1) + point(503) + integer(505, 1) + point(506) + msg(507, (flt(1, near) if near else b'') + flt(2, far))
             + point(508) + integer(512, 13))
    icon = integer(501, whole(op.get('icon_id', 120001), f'扫描标签 {name} 的 icon_id', 1)) + point(502) + msg(503)
    shown = keys(op.get('effects', {}), tuple(STATES), (), f'扫描标签 {name} 的 effects')
    looks = b''
    for state, (number, label) in STATES.items():
        plain = text(2, ROOT_POINT) + integer(3, 1) + msg(5) + msg(6) + flt(7, 1) + msg(8) + msg(10) + integer(11, 1) + text(503, label) + integer(506, 1) + integer(507, 13)
        looks += msg(number, shown_effect(keys(shown[state], EFFECT, ('id',), f'effects.{state}'), 0, f'effects.{state}', name=label, looping=True) if state in shown else plain)
    body = msg(501, rules) + msg(502, icon) + msg(503, point(501) + flt(502, across) + flt(503, tall)) + looks
    ident = op.get('replaces') or next_config_id(section, ANCHOR)
    record = integer(1, ident) + integer(2, KIND) + msg(4, integer(1, 1) + msg(11, text(1, name))) + msg(4, integer(1, BLOCK) + msg(TAG, msg(1, body)))
    data = set_section(data, 15, put_config(section, record))
    return set_section(data, 6, append_library_entries(library, TAB, CODE, [ident], create=True)), {
        'scan_tag_id': ident, 'name': name, **({'key': op['key']} if 'key' in op else {})}


SCAN_EDITS = {'native_scan_tag': native_scan_tag}

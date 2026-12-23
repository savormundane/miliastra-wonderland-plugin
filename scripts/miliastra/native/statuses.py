"""Unit statuses (单位状态) from a table of effects, and the shields a status can carry.

A status is one record in section 15 with a copy in section 16. Each effect works on some kinds of
unit; the units of a status are those all its effects work on. Effect numbers and parameters are read
from the editor's own levels.
"""
from level_authoring import flt, integer, msg, set_section, text, vi
from level_inventory import container, fields, unique, vals
from miliastra.native.components import ROOT_POINT, UNITS, Problem, flag, keys, listed, one_of, real, space, whole, words
from miliastra.native.core import get
from miliastra.native.gameplay import config_name, config_record, config_records, next_config_id, put_config, select_graph
from miliastra.native.scene import encode_vector, typed_record
from miliastra.native.scene_edits import append_library_entries

STATUS_ANCHOR, SHIELD_ANCHOR = 0x40400000, 0x45000000
EVERYONE, LIVING, HERO, THING = ('character', 'creature', 'object'), ('character', 'creature'), ('character',), ('object',)
COLOURS = {'red': 1, 'green': 6, 'blue': 10, 'white': 14}
ELEMENTS = {'fire': 1, 'water': 2, 'thunder': 4, 'ice': 5}
IMMUNE = {'fire': 2, 'water': 3, 'thunder': 5, 'ice': 6}
ALL_ELEMENTS = bytes.fromhex('950a960a970a980a990a9a0a9b0a940a')
TAIL = msg(10) + msg(12) + msg(13)


def _int(value):
    return integer(1, 3) + (integer(4, value % (1 << 64)) if value else b'') + TAIL


def _float(value):
    return integer(1, 4) + flt(5, value) + TAIL


def _bool(value):
    return integer(1, 5) + (integer(6, 1) if value else b'') + TAIL


def _vector(value):
    return integer(1, 7) + msg(10, encode_vector(value)) + msg(12) + msg(13)


def _filter(ident=None):
    return integer(1, 10) + msg(10) + msg(12, integer(1, 1) + integer(2, ident) if ident else b'') + msg(13)


def _percent(low, high):
    def write(value, where, data):
        return [_int(whole(value, where, low, high))]
    return write


def _amount(low=-1e6):
    def write(value, where, data):
        return [_float(real(value, where, low))]
    return write


def _switch(value, where, data):
    if flag(value, where) is not True:
        raise Problem(f'{where} 只能写 true，不需要时去掉这一项')
    return []


def _colour(value, where):
    return whole(value, where, 0, 200) if type(value) is int else one_of(value, COLOURS, where)


def _seen_by(data, name):
    return _filter(select_graph(data, name, 20001)['id'] if name else None)


def _outline(value, where, data):
    row = value if isinstance(value, dict) else {'color': value}
    keys(row, ('color', 'seen_by'), ('color',), where)
    return [_int(_colour(row['color'], where + '.color')), _seen_by(data, row.get('seen_by'))]


def _see_through(value, where, data):
    return list(reversed(_outline(value, where, data)))


def _hidden(value, where, data):
    """Without a filter graph nobody sees the character; with one, those it says yes for do."""
    row = {} if value is True else value
    keys(row, ('seen_by', 'mute_effects', 'mute_sounds'), (), where)
    return [_seen_by(data, row.get('seen_by')), _bool(flag(row.get('mute_effects', True), where + '.mute_effects')),
            _bool(flag(row.get('mute_sounds', True), where + '.mute_sounds'))]


def _invisible(value, where, data):
    """The object is gone from sight for those the filter graph says yes for."""
    keys(value, ('unseen_by',), ('unseen_by',), where)
    return [_seen_by(data, value['unseen_by'])]


def _effect(value, where, data):
    row = {'id': value} if type(value) is int else value
    keys(row, ('id', 'at', 'offset_m', 'rotation_deg', 'scale'), ('id',), where)
    return [_int(whole(row['id'], where + '.id', 1)), integer(1, 6) + text(7, words(row.get('at', ROOT_POINT), where + '.at')) + TAIL,
            _bool(True), _bool(True), _vector(space(row.get('offset_m', [0, 0, 0]), where + '.offset_m')),
            _vector(space(row.get('rotation_deg', [0, 0, 0]), where + '.rotation_deg')),
            _float(real(row.get('scale', 1), where + '.scale', 0, 50, above=True)), _bool(True), _filter()]


def _super_jump(value, where, data):
    if not isinstance(value, list) or len(value) != 2:
        raise Problem(f'{where} 写 [平面倍率, 高度倍率]')
    return [_float(real(v, where, 0, 10, above=True)) for v in value]


# Name in the settings -> effect number, units it works on, what writes its parameters.
EFFECTS = {
    'speed_percent': (20001, LIVING, _percent(-100, 40)),
    'stamina_cost_percent': (70001, HERO, _percent(-100, 1000)),
    'stamina_recovery_percent': (90001, HERO, _percent(-100, 1000)),
    'interrupt_percent': (100001, LIVING, _percent(0, 1000)),
    'fall_damage_percent': (120001, HERO, _percent(-100, 1000)),
    'max_health_percent': (140001, EVERYONE, _percent(-99, 1000)),
    'max_health': (150001, EVERYONE, _amount()),
    'defence_percent': (160001, EVERYONE, _percent(-100, 1000)),
    'defence': (170001, EVERYONE, _amount()),
    'attack_percent': (180001, EVERYONE, _percent(-100, 1000)),
    'attack': (190001, EVERYONE, _amount()),
    'damage_percent': (240001, EVERYONE, _percent(-100, 1000)),
    'effect': (380001, EVERYONE, _effect),
    'invincible': (410001, EVERYONE, _switch),
    'no_lock_on': (420001, EVERYONE, _switch),
    'health_locked': (450001, EVERYONE, _switch),
    'struggling': (460001, LIVING, _switch),
    'health_floor_percent': (480001, EVERYONE, _percent(1, 100)),
    'super_jump': (510001, HERO, _super_jump),
    'knockback_percent': (540001, LIVING, _percent(-100, 1000)),
    'no_jump': (590001, HERO, _switch),
    'no_sprint': (610001, HERO, _switch),
    'no_glide': (620001, HERO, _switch),
    'no_climb': (660001, HERO, _switch),
    'nameplate_hidden': (680001, EVERYONE, _switch),
    'outline': (710002, EVERYONE, _outline),
    'marker_hidden': (730001, EVERYONE, _switch),
    'see_through': (760002, EVERYONE, _see_through),
    'hidden': (770001, HERO, _hidden),
    'invisible': (780001, THING, _invisible),
    'floating': (2210001, ('creature',), _switch),
    'rooted': (2230001, HERO, _switch),
}
SHIELD, ATTACHED, IMMUNITY = 640001, 400000, 350000


def _shield(data, name, spec, where, held=None):
    """护盾配置: how much each layer of the status soaks up."""
    keys(spec, ('amount', 'share', 'ratio'), ('amount',), where)
    share, ratio = (real(spec.get(k, 1), f'{where}.{k}', 0, top, above=True) for k, top in (('share', 1), ('ratio', 1000)))
    amount = real(spec['amount'], where + '.amount', 0, above=True)
    _, root = container(data)
    section, library = unique(root, 15, default=b''), unique(root, 6, default=b'')
    ident = held or next_config_id(section, SHIELD_ANCHOR)
    body = (msg(1, text(1, '覆写标签_1') + flt(2, share)) + msg(2, text(1, '覆写标签_2') + flt(2, amount))
            + msg(4, text(1, '覆写标签_3') + flt(2, ratio)) + msg(10, ALL_ELEMENTS) + integer(11, 1) + integer(13, 1) + integer(501, 4))
    record = (integer(1, ident) + integer(2, 22) + msg(4, integer(1, 1) + msg(11, text(1, name)))
              + msg(4, integer(1, 51) + msg(61, msg(1, body))))
    data = set_section(data, 15, put_config(section, record))
    return set_section(data, 6, append_library_entries(library, 34, 4700, [ident], create=True)), ident


def _shield_of(record):
    """The 护盾配置 a status uses, if it has one."""
    held = get(get(get(typed_record(record, 4, 6), 21), 1), 3, default=b'')
    used = [get(p, 12) for row in vals(fields(held), 1) if get(row, 1, 0) == SHIELD for p in vals(fields(row), 2)]
    return next((get(p, 2, 0) for p in used if p), None)


def native_unit_status(data, op):
    keys(op, ('op', 'key', 'replaces', 'name', 'seconds', 'stack_limit', 'effects', 'graph'), ('name', 'effects'), 'native_unit_status')
    name = words(op['name'], '单位状态 name')
    wanted = op['effects']
    if not isinstance(wanted, dict) or not wanted:
        raise Problem(f'单位状态 {name} 的 effects 至少写一项：' + '、'.join((*EFFECTS, 'shield', 'attach', 'immune')))
    _, root = container(data)
    known = config_records(unique(root, 15, default=b''))
    earlier = config_record(unique(root, 15, default=b''), op['replaces'], 1) if 'replaces' in op else None
    if any(get(row, 2, 0) == 1 and config_name(row) == name and row != earlier for row in known):
        raise Problem(f'关卡里已经有叫 {name} 的单位状态')
    seconds = real(op['seconds'], f'单位状态 {name} 的 seconds', 0, 86400, above=True) if 'seconds' in op else None
    stacks = whole(op.get('stack_limit', 1), f'单位状态 {name} 的 stack_limit', 1, 9999)
    units, rows, shield = set(UNITS), [], None
    for key, value in wanted.items():
        where = f'单位状态 {name} 的 {key}'
        if key == 'shield':
            data, shield = _shield(data, name, value, where, _shield_of(earlier) if earlier else None)
            rows.append((SHIELD, [_filter(shield)]))
            continue
        if key in ('attach', 'immune'):
            table, start = (ELEMENTS, ATTACHED) if key == 'attach' else (IMMUNE, IMMUNITY)
            rows += [(start + one_of(element, table, where), [_int(1000) if key == 'attach' else _bool(True)])
                     for element in listed(value if isinstance(value, list) else [value], where)]
            continue
        if key not in EFFECTS:
            raise Problem(f'{where}：没有这个效果，可写 ' + '、'.join((*EFFECTS, 'shield', 'attach', 'immune')))
        number, works_on, write = EFFECTS[key]
        units &= set(works_on)
        rows.append((number, write(value, where, data)))
    if not units:
        raise Problem(f'单位状态 {name} 的效果没有共同适用的单位，请拆成几个状态')
    graph = select_graph(data, op['graph'], 20003)['id'] if 'graph' in op else None
    _, root = container(data)
    section, mirrors, library = (unique(root, n, default=b'') for n in (15, 16, 6))
    ident = op.get('replaces') or next_config_id(section, STATUS_ANCHOR)
    if earlier is None and any(get(row, 1, 0) == ident for row in config_records(mirrors)):
        raise Problem('单位状态编号和副本段不一致')
    head = (flt(1, 1 if seconds is None else seconds) + msg(2, (integer(1, 1) + integer(2, graph) if graph else b'') + integer(501, 20003))
            + (integer(4, 1) if seconds is None else b'') + integer(5, stacks) + integer(6, 1) + flt(9, 1))
    held = b''.join(msg(1, integer(1, number) + b''.join(msg(2, p) for p in parameters)) for number, parameters in rows)
    held += msg(2, b''.join(vi(UNITS[unit]) for unit in UNITS if unit in units))
    body = msg(1, head) + msg(2, integer(1, 1) + integer(3, 1) + integer(4, 1)) + msg(3, held) + msg(4) + msg(5) + integer(6, 30001)
    blocks = [integer(1, 1) + msg(11, text(1, name)), integer(1, 6) + msg(21, msg(1, body))]
    data = set_section(data, 15, put_config(section, integer(1, ident) + integer(2, 1) + b''.join(msg(4, b) for b in blocks)))
    data = set_section(data, 16, put_config(mirrors, integer(1, ident) + integer(2, ident) + b''.join(msg(3, b) for b in blocks)))
    data = set_section(data, 6, append_library_entries(library, 11, 1900, [ident], create=True))
    report = {'status_id': ident, 'name': name, 'units': [unit for unit in UNITS if unit in units], 'effects': list(wanted)}
    if shield:
        report['shield_id'] = shield
    return data, {**report, **({'key': op['key']} if 'key' in op else {})}


STATUS_EDITS = {'native_unit_status': native_unit_status}

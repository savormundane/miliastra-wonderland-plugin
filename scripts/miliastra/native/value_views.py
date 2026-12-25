"""Custom variables of every type as plain values: numbers, lists, structures and dictionaries."""
from __future__ import annotations

import struct

from level_authoring import integer, msg, stream, text, vi
from level_inventory import fields, vals
from miliastra.native.components import Problem
from miliastra.native.core import get
from miliastra.native.views import UNSIGNED, Flag, Real, Text, Vector, Whole, _short, edit

TYPES = {'entity': 1, 'guid': 2, 'integer': 3, 'boolean': 4, 'float': 5, 'string': 6, 'guid_list': 7, 'integer_list': 8, 'boolean_list': 9, 'float_list': 10,
         'string_list': 11, 'vector': 12, 'entity_list': 13, 'vector_list': 15, 'faction': 17, 'config': 20, 'element': 21, 'config_list': 22, 'element_list': 23,
         'faction_list': 24, 'struct': 25, 'struct_list': 26, 'dict': 27}
WORDS = {number: word for word, number in TYPES.items()}
SINGLE = {2: Whole(0), 3: Whole(), 4: Flag(), 5: Real(-3.5e38, 3.5e38), 6: Text(100000), 12: Vector(), 17: Whole(0)}
REFS = {20: (), 21: ('template',), 22: (), 23: ('template',)}
CONFIGS = ('status', 'skill', 'creature_skill', 'item', 'equipment', 'currency', 'shop', 'backpack', 'class', 'affix', 'equipment_type', 'equipment_slots',
           'skill_resource', 'skill_group', 'scan_tag', 'shield', 'environment', 'light')


def _kinds(typ):
    return REFS[typ] or CONFIGS


def _signed(n):
    return n - UNSIGNED if n >= UNSIGNED // 2 else n


def read_value(value, ctx):
    typ = get(value, 1, 0)
    held = get(value, typ + 10, default=b'')
    if typ in SINGLE:
        return SINGLE[typ].get(held, 1, ctx)
    if typ == 1:
        return None
    if typ in (20, 21):
        return ctx.name(_kinds(typ), get(get(held, 1, default=b''), 2, 0)) if get(get(held, 1, default=b''), 2, 0) else None
    if typ in (7, 8, 9, 24):
        found = [_signed(n) for n in stream(get(held, 1, default=b''))]
        return [bool(n) for n in found] if typ == 9 else found
    if typ == 10:
        raw = get(held, 1, default=b'')
        return [_short(raw[k:k + 4]) for k in range(0, len(raw), 4)]
    rows = vals(fields(held), 1)
    if typ == 11:
        return [row.decode('utf-8') for row in rows]
    if typ == 13:
        return []
    if typ == 15:
        return [Vector().load(row, ctx) for row in rows]
    if typ in (22, 23):
        return [ctx.name(_kinds(typ), get(row, 2, 0)) if get(row, 2, 0) else None for row in rows]
    if typ == 25:
        return {get(row, 501, default=b'').decode('utf-8'): read_value(row, ctx) for row in rows}
    if typ == 26:
        return [read_value(row, ctx) for row in rows]
    if typ == 27:
        return [[read_value(side, ctx) for side in vals(fields(get(row, 35, default=b'')), 1)] for row in rows]
    raise Problem(f'变量类型 {typ}')


def _list(value, label, check=lambda v: True):
    if not isinstance(value, list) or not all(check(v) for v in value):
        raise Problem(f'{label} 的值和类型不符')
    return value


def write_value(value, was, now, label, ctx):
    """The stored value with what differs written in."""
    if was == now and type(was) is type(now):
        return value
    typ = get(value, 1, 0)
    inside = lambda change: edit(value, str(typ + 10), change)

    def rest(held):
        return b''.join(row[3] for row in fields(held) if row[0] != 1)
    if typ in SINGLE:
        return inside(lambda held: SINGLE[typ].put(held, 1, now, label, ctx))
    ref = lambda v: integer(1, 1) + integer(2, ctx.number(_kinds(typ), v, label)) if v is not None else b''
    if typ in (20, 21):
        return inside(lambda held: edit(held, '1', lambda old: b''.join(row[3] for row in fields(old) if row[0] != 2) + integer(2, ctx.number(_kinds(typ), now, label)))
                      if now is not None and get(held, 1) else msg(1, ref(now)) + rest(held))
    if typ in (7, 8, 9, 24):
        _list(now, label, lambda v: type(v) is (bool if typ == 9 else int))
        return inside(lambda held: (msg(1, b''.join(vi(int(v) % UNSIGNED) for v in now)) if now else b'') + rest(held))
    if typ == 10:
        _list(now, label, lambda v: type(v) in (int, float))
        return inside(lambda held: (msg(1, b''.join(struct.pack('<f', v) for v in now)) if now else b'') + rest(held))
    if typ in (11, 15, 22, 23):
        _list(now, label)
        make = {11: lambda v: Text(100000).store(v, label, ctx), 15: lambda v: Vector().store(v, label, ctx)}.get(typ, ref)
        return inside(lambda held: b''.join(msg(1, make(v)) for v in now) + rest(held))
    if typ == 25:
        if not isinstance(now, dict) or set(now) != set(was):
            raise Problem(f"{label} 的成员须是 {'、'.join(was)}")

        def members(held):
            return b''.join(msg(1, write_value(v, was[name], now[name], f'{label}.{name}', ctx)) if n == 1 and (name := get(v, 501, default=b'').decode('utf-8')) in now else raw
                            for n, _, v, raw in fields(held))
        return inside(members)
    if typ == 26:
        if not isinstance(now, list) or len(now) != len(was):
            raise Problem(f'{label} 不能从这里增减条数，请在编辑器里改')

        def entries(held):
            out, k = b'', 0
            for n, _, v, raw in fields(held):
                out += msg(1, write_value(v, was[k], now[k], f'{label}[{k + 1}]', ctx)) if n == 1 else raw
                k += n == 1
            return out
        return inside(entries)
    if typ == 27:
        # Every pair is stored three times: as a pair, among the keys and among the values.
        if not isinstance(now, list) or len(now) != len(was) or any(not isinstance(row, list) or len(row) != 2 for row in now):
            raise Problem(f'{label} 写 [[键, 值], …]，条数不能从这里增减')

        def pairs(held):
            out, at = b'', {1: 0, 501: 0, 502: 0}
            for n, _, v, raw in fields(held):
                if n not in at or at[n] >= len(now):
                    out += raw
                    continue
                k = at[n]
                at[n] += 1
                if n == 1:
                    sides = iter((0, 1))
                    raw = msg(1, edit(v, '35', lambda two: b''.join(
                        msg(1, write_value(x, was[k][s := next(sides)], now[k][s], f'{label}[{k + 1}]', ctx)) if m == 1 else row for m, _, x, row in fields(two))))
                else:
                    raw = msg(n, write_value(v, was[k][n - 501], now[k][n - 501], f'{label}[{k + 1}]', ctx))
                out += raw
            return out
        return inside(pairs)
    raise Problem(f'{label}：这种变量没有可写的初始值')


class Variable:
    """One custom variable: {"name", "type", "default"}."""

    def read(self, record, ctx):
        typ = get(record, 3, 0)
        row = {'name': get(record, 2, default=b'').decode('utf-8'), 'type': WORDS.get(typ, typ)}
        value = read_value(get(record, 4, default=b''), ctx) if typ in WORDS and get(record, 4) else None
        return row if value is None else {**row, 'default': value}

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, dict) or set(now) - {'name', 'type', 'default'}:
            raise Problem(f'{label} 可写 name、type、default')
        if now.get('name') != was['name'] or now.get('type') != was['type']:
            raise Problem(f'{label}：已有变量的名字和类型不能改，节点图按它们找这个变量')
        return edit(record, '4', lambda value: write_value(value, was.get('default'), now.get('default'), f'{label} {was["name"]}', ctx))

    def strip(self, record):
        return b''

    @staticmethod
    def make(row, label, ctx, rows):
        if not isinstance(row, dict) or set(row) - {'name', 'type', 'default'} or not isinstance(row.get('name'), str) or not 1 <= len(row['name']) <= 20:
            raise Problem(f'{label} 写 name（1–20 字）、type、default')
        if any(get(r, 2, default=b'').decode('utf-8') == row['name'] for r in rows):
            raise Problem(f"{label}：变量 {row['name']} 重名")
        typ = TYPES.get(row.get('type'))
        if typ is None or typ >= 25:
            raise Problem(f"{label}：type 可写 {'、'.join(w for w, n in TYPES.items() if n < 25)}")
        kind = integer(1, typ) + msg(2)
        value = integer(1, typ) + msg(2, kind) + msg(typ + 10)
        if 'default' in row:
            value = write_value(value, read_value(value, ctx), row['default'], label, ctx)
        return text(2, row['name']) + integer(3, typ) + msg(4, value) + integer(5, 1) + msg(6, kind)


__all__ = ['TYPES', 'Variable', 'read_value', 'write_value']

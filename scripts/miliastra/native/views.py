"""Records of a level as plain settings, in both directions.

A view names the settings of one kind of record and says where each is stored. Reading walks the places and gives a
dictionary; writing takes the dictionary as it was read and as it is wanted, and touches only the places that differ.
Whatever a view does not name stays in the record byte for byte.

A place is written as field numbers from the outside in: `4[6].21.1.1` is the entry of field 4 whose field 1 is 6, then
its field 21, and so on. `505[502=25]` picks the entry by another of its fields.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from functools import lru_cache
import json
import math
import re
import struct

from level_authoring import flt, integer, msg, stream, vi
from level_inventory import fields
from miliastra.native.components import Problem

UNSIGNED = 1 << 64


@lru_cache(None)
def steps(place):
    """'4[6].21' -> ((4, 1, 6), (21, None, None))"""
    found = []
    for part in place.split('.') if place else ():
        match = re.fullmatch(r'(\d+)(?:\[(?:(\d+)=)?(\d+)\])?', part)
        number, by, value = match.groups()
        found.append((int(number), int(by or 1) if value else None, int(value) if value else None))
    return tuple(found)


def _is(value, by, wanted):
    if by is None:
        return True
    rows = [v for n, w, v, _ in fields(value) if n == by and w == 0]
    return (rows[-1] if rows else 0) == wanted


def _find(rows, step, wire=2):
    number, by, wanted = step
    hits = [at for at, (n, w, v, _) in enumerate(rows) if n == number and w == wire and (wire != 2 or _is(v, by, wanted))]
    if len(hits) > 1:
        raise Problem(f'这里有不止一项 {number}，分不清要读哪一项')
    return hits[0] if hits else None


def walk(record, place):
    """The message at a place, or None."""
    for step in steps(place):
        rows = fields(record)
        at = _find(rows, step)
        if at is None:
            return None
        record = rows[at][2]
    return record


def _join(rows):
    return b''.join(row[3] for row in rows)


def _insert(rows, number, raw):
    at = next((k for k, row in enumerate(rows) if row[0] > number), len(rows))
    return rows[:at] + [(number, 2, b'', raw)] + rows[at:]


def edit(record, place, change):
    """The record with the message at a place put through `change`; messages on the way are made when missing."""
    path = steps(place)
    if not path:
        return change(record)

    def go(raw, left):
        if not left:
            return change(raw)
        step, rows = left[0], fields(raw)
        at = _find(rows, step)
        if at is None:
            if step[1] is not None:
                raise Problem('这一项在关卡里没有对应的设置，不能从这里加')
            made = go(b'', left[1:])
            return _join(_insert(rows, step[0], msg(step[0], made))) if made else raw
        now = go(rows[at][2], left[1:])
        if now == rows[at][2]:
            return raw
        rows[at] = (step[0], 2, now, msg(step[0], now))
        return _join(rows)
    return go(record, path)


# ---- values ----

class Value:
    """One stored value. `none` is what the absence of the field means; that value is stored by leaving the field out."""
    wire, none = 2, None

    def load(self, raw, ctx):
        raise NotImplementedError

    def store(self, value, label, ctx):
        raise NotImplementedError

    def get(self, parent, number, ctx):
        rows = fields(parent)
        at = _find(rows, (number, None, None), self.wire)
        return self.none if at is None else self.load(rows[at][2], ctx)

    def put(self, parent, number, value, label, ctx):
        rows = fields(parent)
        at = _find(rows, (number, None, None), self.wire)
        raw = b'' if value is None or value == self.none and type(value) is type(self.none) else self.store(value, label, ctx)
        if self.wire != 2 or raw:
            raw = raw and self.frame(number, raw)
        if at is not None:
            return _join(rows[:at]) + raw + _join(rows[at + 1:])
        return _join(_insert(rows, number, raw)) if raw else parent

    @staticmethod
    def frame(number, raw):
        return msg(number, raw)


def _short(raw):
    value = struct.unpack('<f', raw)[0]
    for digits in range(1, 10):
        text = float(f'{value:.{digits}g}')
        if struct.pack('<f', text) == raw:
            return int(text) if text == int(text) and abs(text) < 1e9 else text
    return value


class Real(Value):
    wire, none = 5, 0

    def __init__(self, low=-3.4e38, high=3.4e38):
        self.low, self.high = low, high

    def load(self, raw, ctx):
        return _short(raw)

    def store(self, value, label, ctx):
        if type(value) not in (int, float) or not math.isfinite(value) or not self.low <= value <= self.high:
            raise Problem(f'{label} 须是 {self.low:g} 到 {self.high:g} 的数')
        return struct.pack('<f', value)

    @staticmethod
    def frame(number, raw):
        return vi(number * 8 + 5) + raw


class Whole(Value):
    wire, none = 0, 0

    def __init__(self, low=-(1 << 63), high=(1 << 63) - 1):
        self.low, self.high = low, high

    def load(self, raw, ctx):
        return raw - UNSIGNED if raw >= UNSIGNED // 2 else raw

    def store(self, value, label, ctx):
        if type(value) is not int or not self.low <= value <= self.high:
            raise Problem(f'{label} 须是 {self.low}–{self.high} 的整数')
        return vi(value % UNSIGNED)

    @staticmethod
    def frame(number, raw):
        return vi(number * 8) + raw


class Flag(Whole):
    none = False

    def load(self, raw, ctx):
        return bool(raw)

    def store(self, value, label, ctx):
        if type(value) is not bool:
            raise Problem(f'{label} 须是 true 或 false')
        return vi(1)


class Choice(Whole):
    """A number the editor shows as a word. Numbers without a word are given as they are."""

    def __init__(self, table, none=None):
        self.table, self.names = table, {number: word for word, number in table.items()}
        self.none = self.names.get(0, none)

    def load(self, raw, ctx):
        return self.names.get(raw, raw)

    def store(self, value, label, ctx):
        if type(value) is int:
            return vi(value)
        if value not in self.table:
            raise Problem(f"{label} 须是 {'、'.join(self.table)} 之一")
        return vi(self.table[value])


class Text(Value):
    none = ''

    def __init__(self, most=2000):
        self.most = most

    def load(self, raw, ctx):
        return raw.decode('utf-8')

    def store(self, value, label, ctx):
        if not isinstance(value, str) or '\0' in value or len(value) > self.most:
            raise Problem(f'{label} 须是不超过 {self.most} 个字的文字')
        return value.encode('utf-8')


class Vector(Value):
    """Numbers kept side by side in one message. An empty message is all zeros, and so is no message."""

    def __init__(self, first=1, size=3):
        self.first, self.size, self.none = first, size, [0] * size

    def load(self, raw, ctx):
        found = {n: _short(v) for n, w, v, _ in fields(raw) if w == 5}
        return [found.get(self.first + k, 0) for k in range(self.size)]

    def store(self, value, label, ctx):
        if not isinstance(value, list) or len(value) != self.size or any(type(v) not in (int, float) or not math.isfinite(v) for v in value):
            raise Problem(f'{label} 须是 {self.size} 个数的列表')
        return b''.join(flt(self.first + k, v) for k, v in enumerate(value) if v)

    def put(self, parent, number, value, label, ctx):
        rows = fields(parent)
        at = _find(rows, (number, None, None))
        body = self.store(value, label, ctx) if value is not None else b''
        if at is None:
            return _join(_insert(rows, number, msg(number, body))) if body else parent
        kept = _join(row for row in fields(rows[at][2]) if not self.first <= row[0] < self.first + self.size)
        rows[at] = (number, 2, b'', msg(number, body + kept))
        return _join(rows)


class Numbers(Value):
    """A packed list of numbers."""
    none = []

    def __init__(self, table=None):
        self.table, self.names = table or {}, {number: word for word, number in (table or {}).items()}

    def load(self, raw, ctx):
        return [self.names.get(n, n) for n in stream(raw)]

    def store(self, value, label, ctx):
        if not isinstance(value, list) or any(type(v) is not int and v not in self.table for v in value):
            raise Problem(f"{label} 须是列表" + (f"，可写 {'、'.join(self.table)}" if self.table else '，每项是编号'))
        return b''.join(vi(self.table.get(v, v) % UNSIGNED) for v in value)


class Colour(Whole):
    """0xAARRGGBB as '#rrggbbaa'."""
    none = '#00000000'

    def load(self, raw, ctx):
        return f'#{raw & 0xffffff:06x}{raw >> 24 & 0xff:02x}'

    def store(self, value, label, ctx):
        if not isinstance(value, str) or not re.fullmatch('#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?', value):
            raise Problem(f'{label} 须是 "#rrggbb" 或带不透明度的 "#rrggbbaa"')
        return vi(int(value[7:] or 'ff', 16) << 24 | int(value[1:7], 16))


class Named(Whole):
    """The number of another record, shown as its name."""
    none = None

    def __init__(self, *kinds):
        self.kinds = kinds

    def load(self, raw, ctx):
        return ctx.name(self.kinds, raw)

    def store(self, value, label, ctx):
        return vi(ctx.number(self.kinds, value, label))


class Ref(Named):
    """The same behind the message {1: 1, 2: number} that settings use for their own records."""
    wire = 2

    def load(self, raw, ctx):
        found = {n: v for n, w, v, _ in fields(raw) if w == 0}
        return ctx.name(self.kinds, found[2]) if found.get(2) else None

    def store(self, value, label, ctx):
        return integer(1, 1) + integer(2, ctx.number(self.kinds, value, label))

    frame = staticmethod(msg)

    def put(self, parent, number, value, label, ctx):
        # An empty choice keeps its message: the editor stores one for every slot.
        rows = fields(parent)
        at = _find(rows, (number, None, None))
        if value is None and at is not None:
            rows[at] = (number, 2, b'', msg(number))
            return _join(rows)
        return super().put(parent, number, value, label, ctx)


# ---- settings ----

class Setting:
    def __init__(self, place, value):
        self.parent, _, last = place.rpartition('.')
        self.number, self.value = int(last), value

    def read(self, record, ctx):
        parent = walk(record, self.parent)
        return self.value.none if parent is None else self.value.get(parent, self.number, ctx)

    def write(self, record, was, now, label, ctx):
        return edit(record, self.parent, lambda parent: self.value.put(parent, self.number, now, label, ctx))

    def strip(self, record):
        """The record without what this setting explains."""
        return edit(record, self.parent, lambda parent: b''.join(row[3] for row in fields(parent) if row[0] != self.number)) \
            if walk(record, self.parent) is not None else record

    def empty(self, value):
        return value is None or value == self.value.none and type(value) is type(self.value.none)


class Twin(Setting):
    """A setting the editor also keeps in other places. Each of `also` is (place, value, what to store there)."""

    def __init__(self, place, value, *also):
        super().__init__(place, value)
        self.also = [(Setting(where, kind), then) for where, kind, then in also]

    def write(self, record, was, now, label, ctx):
        record = super().write(record, was, now, label, ctx)
        for other, then in self.also:
            if walk(record, other.parent) is not None:
                record = other.write(record, None, then(now), label, ctx)
        return record

    def strip(self, record):
        record = super().strip(record)
        for other, _ in self.also:
            record = other.strip(record)
        return record


same = lambda value: value


class Part:
    """Settings of their own under one name, at a place of their own."""

    def __init__(self, place, view, *, shown=None):
        self.place, self.view, self.shown = place, view, shown

    def read(self, record, ctx):
        inner = walk(record, self.place)
        if inner is None or self.shown and not self.shown(inner):
            return None
        return self.view.read(inner, ctx) or None

    def write(self, record, was, now, label, ctx):
        return edit(record, self.place, lambda inner: self.view.write(inner, was or {}, now or {}, label, ctx))

    def strip(self, record):
        return edit(record, self.place, self.view.strip) if walk(record, self.place) is not None else record

    def empty(self, value):
        return not value


class Rows:
    """A list: every entry of a repeated field. `make(row, label, ctx, rows)` gives the bytes of a new entry."""

    def __init__(self, place, view, *, make=None, where=None):
        self.parent, _, last = place.rpartition('.')
        self.place, self.number, self.view, self.make, self.where = place, int(last), view, make, where

    def mine(self, row):
        return row[0] == self.number and row[1] == 2 and (self.where is None or self.where(row[2]))

    def read(self, record, ctx):
        parent = walk(record, self.parent)
        return [self.view.read(row[2], ctx) for row in fields(parent) if self.mine(row)] if parent is not None else []

    def write(self, record, was, now, label, ctx):
        was = was or []
        if not isinstance(now or [], list):
            raise Problem(f'{label} 须是列表')
        now = now or []

        def change(parent):
            rows = fields(parent)
            at = [k for k, row in enumerate(rows) if self.mine(row)]
            if len(at) != len(was):
                raise Problem(f'{label}：关卡里的条数和读出来时不一样')
            held = [rows[k][2] for k in at]
            text = [[json.dumps(row, sort_keys=True, ensure_ascii=False) for row in side] for side in (was, now)]
            result = []
            for tag, a, b, c, d in SequenceMatcher(None, *text, autojunk=False).get_opcodes():
                if tag == 'equal':
                    result += held[a:b]
                    continue
                pairs = min(b - a, d - c)
                result += [self.view.write(held[a + k], was[a + k], now[c + k], f'{label}[{c + k + 1}]', ctx) for k in range(pairs)]
                for k in range(c + pairs, d):
                    if self.make is None:
                        raise Problem(f'{label} 不能从这里加新的一项')
                    result.append(self.make(now[k], f'{label}[{k + 1}]', ctx, held + result))
            fresh = [(self.number, 2, raw, msg(self.number, raw)) for raw in result]
            place = at[0] if at else next((k for k, row in enumerate(rows) if row[0] > self.number), len(rows))
            before = [row for k, row in enumerate(rows[:place])]
            if at and at == list(range(at[0], at[0] + len(at))):
                return _join(before + fresh + rows[at[-1] + 1:])
            if len(fresh) == len(at):      # entries with others between them keep their places
                for k, row in zip(at, fresh):
                    rows[k] = row
                return _join(rows)
            return _join(before + fresh + [row for k, row in enumerate(rows) if k >= place and k not in at])
        return edit(record, self.parent, change)

    def strip(self, record):
        if walk(record, self.parent) is None:
            return record

        def change(parent):
            out = b''
            for row in fields(parent):
                if self.mine(row):
                    left = self.view.strip(row[2])
                    out += msg(self.number, left) if left else b''
                else:
                    out += row[3]
            return out
        return edit(record, self.parent, change)

    def empty(self, value):
        return not value


class One:
    """A list that holds a single plain value in each entry, shown without names."""

    def __init__(self, rows, name):
        self.rows, self.name = rows, name

    def read(self, record, ctx):
        part = self.rows.view.parts[self.name]
        usual = part.value.none if isinstance(part, Setting) else None
        return [row.get(self.name, usual) for row in self.rows.read(record, ctx)]

    def write(self, record, was, now, label, ctx):
        if not isinstance(now or [], list):
            raise Problem(f'{label} 须是列表')
        return self.rows.write(record, *([{self.name: v} for v in side or []] for side in (was, now)), label, ctx)

    def strip(self, record):
        return self.rows.strip(record)

    def empty(self, value):
        return not value


class View:
    """Named settings of one message. `usual` leaves a setting unsaid while it has that value."""

    def __init__(self, usual=None, **parts):
        self.parts, self.usual = parts, usual or {}

    def read(self, record, ctx):
        found = {}
        for name, part in self.parts.items():
            value = part.read(record, ctx)
            if name in self.usual:
                if value != self.usual[name]:
                    found[name] = value
            elif not part.empty(value):
                found[name] = value
        return found

    def value(self, row, name):
        return row[name] if name in row else self.usual.get(name)

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, dict):
            raise Problem(f'{label} 须是对象')
        unknown = set(now) - set(self.parts) - set(was)
        if unknown:
            raise Problem(f"{label} 不认识 {'、'.join(sorted(unknown))}（可写 {'、'.join(self.parts)}）")
        for name, part in self.parts.items():
            before, after = self.value(was, name), self.value(now, name)
            if before != after or type(before) is not type(after):
                record = part.write(record, before, after, f'{label}.{name}' if label else name, ctx)
        return record

    def strip(self, record):
        for part in self.parts.values():
            record = part.strip(record)
        return record


class Kinds:
    """A message that is one of several kinds: a number says which, and each kind has settings of its own."""

    def __init__(self, place, table, common=None):
        """table: word -> (number, view)"""
        self.which, self.table = Setting(place, Whole()), table
        self.names = {number: word for word, (number, _) in table.items()}
        self.common = common or View()

    def read(self, record, ctx):
        number = self.which.read(record, ctx)
        word = self.names.get(number, number)
        view = self.table[word][1] if word in self.table else View()
        return {'kind': word, **self.common.read(record, ctx), **view.read(record, ctx)}

    def write(self, record, was, now, label, ctx):
        if not isinstance(now, dict) or was.get('kind') != now.get('kind'):
            raise Problem(f'{label} 的 kind 不能改，请换成新的一项')
        view = self.table[now['kind']][1] if now['kind'] in self.table else View()
        unknown = set(now) - {'kind'} - set(self.common.parts) - set(view.parts) - set(was)
        if unknown:
            raise Problem(f"{label} 不认识 {'、'.join(sorted(unknown))}（可写 {'、'.join((*self.common.parts, *view.parts))}）")
        for side in (self.common, view):
            pick = lambda row: {k: v for k, v in row.items() if k in side.parts}
            record = side.write(record, pick(was), pick(now), label, ctx)
        return record

    def strip(self, record):
        number = self.which.read(record, None)
        word = self.names.get(number)
        record = self.common.strip(record)
        return self.which.strip(self.table[word][1].strip(record)) if word else record


__all__ = ['Choice', 'Colour', 'Flag', 'Kinds', 'Named', 'Numbers', 'One', 'Part', 'Real', 'Ref', 'Rows', 'Setting', 'Text', 'Twin',
           'Value', 'Vector', 'View', 'Whole', 'edit', 'same', 'steps', 'walk']

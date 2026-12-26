"""Everything a level holds, as records with a kind, a key of their own and plain settings, and the way back.

`Level` reads; `Level.write` puts a changed record into the level again. Only the places that differ are written,
in the record itself, in the copy the editor keeps of it, and in the placed things that repeat it.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import struct

from level_authoring import msg, set_section
from level_inventory import container, fields, unique, vals
from miliastra.native.component_views import PARTS, PLACED, UNIT
from miliastra.native.components import Problem
from miliastra.native.core import get
from miliastra.native.record_views import ACHIEVEMENT, CAMERA, CONFIGS, LEADERBOARD, PATH, SCORE_GROUP, TIMER
from miliastra.native.scene_edits import patch_fields
from miliastra.native.section_views import CONTROL, SETTINGS
from miliastra.native.views import Setting, Text, Whole, _short, edit, walk

# What a placed object does not repeat of its element.
TEMPLATE_ONLY = {name for name, row in PARTS.items() if row[0] == 6 and name not in ('abilities',)}


def keys(known=()):
    """Keys for things by their names; KNOWN ones are given away already."""
    taken = Counter(known)

    def make(name, fallback):
        base = re.sub(r'[\s:]+', '_', name.strip())[:56] or fallback
        taken[base] += 1
        made = base if taken[base] == 1 else f'{base}-{taken[base]}'
        return made if made == base or made not in taken else make(name, fallback)
    return make


class Names:
    """Numbers of records and the keys that stand for them in a description."""

    def __init__(self, data=b''):
        self.data, self.by_number, self.by_key, self.asked = data, {}, {}, None

    def add(self, kind, number, key, category=None):
        self.by_number.setdefault((kind, number), key)
        self.by_key.setdefault((kind, key), []).append((number, category))

    def name(self, kinds, number):
        if number is None:
            return None
        if self.asked is not None:
            self.asked.update((kind, number) for kind in kinds)
        return next((self.by_number[kind, number] for kind in kinds if (kind, number) in self.by_number), number)

    def number(self, kinds, value, label, category=None):
        if type(value) is int and value > 0:
            return value
        rows = [row for kind in kinds for row in self.by_key.get((kind, value), ())] if isinstance(value, str) else []
        if category and len(rows) > 1:
            rows = [row for row in rows if row[1] == category]
        if len(rows) != 1:
            raise Problem(f'{label} 找不到 {value}' if not rows else f'{label} 有不止一个 {value}，请改成编号')
        return rows[0][0]


# ---- where every kind of record is kept ----

LEVEL_ENTITY, PLAYER_MODEL, CHARACTER_MODEL = 1094713345, 1000000, 1000001
# table: (section, the page inside it, the field of its rows, the field of a row's number)
TABLES = {'template': (4, None, 1, 1), 'entity': (5, None, 1, 1), 'stage': (8, None, 1, 1), 'config': (15, None, 1, 1), 'mirror': (16, None, 1, 2), 'camera': (18, None, 1, 1),
          'path': (32, None, 1, 1), 'timer': (12, None, 1, None), 'score_group': (25, 2, 501, 1), 'achievement': (25, 3, 4, 1), 'leaderboard': (25, 4, 3, 1),
          'control': (9, None, 502, 501)}
CONFIG_NAME, OWN_NAME = Setting('4[1].11.1', Text(56)), {'camera': Setting('2.1', Text(56)), 'path': Setting('4[1].11.1', Text(56)), 'score_group': Setting('502', Text(56)),
                                                         'achievement': Setting('2', Text(56)), 'leaderboard': Setting('4', Text(56))}
SIMPLE = {'camera': CAMERA, 'path': PATH, 'timer': TIMER, 'score_group': SCORE_GROUP, 'achievement': ACHIEVEMENT, 'leaderboard': LEADERBOARD}
# kind of record -> the list of the description it is read into
LISTS = {'status': 'statuses', 'shield': 'shields', 'skill': 'skills', 'creature_skill': 'creature_skills', 'skill_resource': 'skill_resources', 'skill_group': 'skill_groups',
         'item': 'items', 'equipment': 'equipment', 'equipment_type': 'equipment_types', 'equipment_slots': 'equipment_slots', 'affix': 'affixes', 'currency': 'currencies',
         'shop': 'shops', 'backpack': 'backpacks', 'class': 'classes', 'camera': 'cameras', 'path': 'paths', 'timer': 'timers', 'scan_tag': 'scan_tags', 'light': 'lights',
         'environment': 'skies', 'leaderboard': 'leaderboards', 'achievement': 'achievements', 'score_group': 'score_groups', 'control': 'controls'}
UNITS = ('player', 'character', 'level')
WORDS = {'status': '状态', 'shield': '护盾', 'skill': '技能', 'creature_skill': '造物技能', 'skill_resource': '技能资源', 'skill_group': '技能属性组', 'item': '道具', 'equipment': '装备',
         'equipment_type': '装备类型', 'equipment_slots': '装备栏', 'affix': '词条', 'currency': '货币', 'shop': '商店', 'backpack': '背包', 'class': '职业', 'camera': '镜头', 'path': '路径',
         'timer': '计时器', 'scan_tag': '扫描标签', 'light': '光源', 'environment': '环境配置', 'leaderboard': '排行榜', 'achievement': '成就', 'score_group': '计分组', 'control': '界面控件',
         'element': '元件', 'object': '物件', 'unit': '', 'settings': '关卡设置', 'graph': '节点图', 'script': '脚本'}
# What a number in the code of a graph is called when it stands for a kind of record.
CALLED = {'element': '元件', 'object': 'GUID', 'control': '界面控件', 'timer': '计时器', 'camera': '镜头', 'path': '路径', 'leaderboard': '排行榜', 'achievement': '成就'}
# kind -> the codes under which the library of the editor lists it (section 6)
LISTED = {'status': (1900,), 'shield': (4700,), 'skill': (2800,), 'creature_skill': (6900,), 'item': (3100,), 'equipment': (3100,), 'equipment_type': (3500,), 'equipment_slots': (3900,),
          'affix': (3400,), 'currency': (3700,), 'shop': (4000,), 'backpack': (3800,), 'class': (1800,), 'path': (4900,), 'scan_tag': (5000,), 'light': (5300,), 'environment': (5400,),
          'element': (100, 101, 102, 1700, 2500, 2700, 3300, 4100, 4600), 'object': (200, 400), 'camera': (4400,), 'graph': (800, 2100, 2200, 2300, 2400, 4300, 6300, 6600, 6700, 6800, 7900)}


class Table:
    """The rows of one list of the level. A row that is not touched goes back as the bytes it came in."""

    def __init__(self, root, section, page, field, number):
        self.section, self.page, self.field = section, page, field
        self.held = unique(root, section, default=b'')
        body = self.held if page is None else get(self.held, page, default=b'')
        self.rows = fields(body)
        self.at, self.changed, self.number = {}, False, number
        for k, row in enumerate(self.rows):
            if row[0] == field and row[1] == 2:
                ident = get(row[2], number, 0) if number else get(row[2], 1, default=b'').decode('utf-8')
                self.at.setdefault(ident, k)

    def __iter__(self):
        return ((ident, self.rows[k][2]) for ident, k in self.at.items() if self.rows[k])

    def get(self, ident):
        return self.rows[self.at[ident]][2] if ident in self.at and self.rows[self.at[ident]] else None

    def put(self, ident, raw):
        if raw != self.get(ident):
            self.rows[self.at[ident]], self.changed = (self.field, 2, raw, msg(self.field, raw)), True

    def drop(self, ident):
        self.rows[self.at.pop(ident)], self.changed = None, True

    def body(self):
        return b''.join(row[3] for row in self.rows if row)


def merge(was, now, own):
    """OWN with the change from WAS to NOW, where it still says what WAS said."""
    if own == was and type(own) is type(was):
        return now
    if isinstance(was, dict) and isinstance(now, dict) and isinstance(own, dict):
        found = {}
        for key in dict.fromkeys((*own, *now)):
            if key in own and key in was and own[key] != was[key]:
                value = merge(was[key], now[key], own[key]) if key in now else own[key]
            elif key in was and key not in own:        # it does without what the other had
                continue
            elif key in now:
                value = now[key]
            elif key in was:
                continue
            else:
                value = own[key]
            found[key] = value
        return found
    if all(isinstance(side, list) for side in (was, now, own)) and all(isinstance(row, dict) for side in (was, now, own) for row in side):
        mark = next((k for k in ('name', 'number') if all(k in row for side in (was, now, own) for row in side)
                     and all(len({row[k] for row in side}) == len(side) for side in (was, now, own))), None)
        if mark:
            old, new, found = {row[mark]: row for row in was}, {row[mark]: row for row in now}, []
            for row in own:
                key = row[mark]
                if key in old and key in new:
                    found.append(merge(old[key], new[key], row))
                elif key not in old or row != old[key]:
                    found.append(row)
            have = {row[mark] for row in own}
            return found + [row for row in now if row[mark] not in old and row[mark] not in have]
    if all(isinstance(side, list) for side in (was, now, own)) and len(was) == len(now) == len(own):
        return [merge(a, b, c) for a, b, c in zip(was, now, own)]
    return own


def _swap(record):
    """The copy of a record in section 16 keeps in 3 what the record itself keeps in 4."""
    return b''.join(msg({3: 4, 4: 3}.get(n, n), v) if n in (3, 4) and w == 2 else raw for n, w, v, raw in fields(record))


class Level:
    def __init__(self, data, known=None):
        """KNOWN: (kind, key) -> number, the keys an earlier reading or a description already gave."""
        self.data, self.known = data, known or {}
        self.known_numbers = {(kind, number): key for (kind, key), number in self.known.items()}
        self.gone = {}          # kind -> numbers taken out of the level
        self.header, self.root = container(data)
        self.tables = {name: Table(self.root, *place) for name, place in TABLES.items()}
        self.settings = unique(self.root, 11, default=b'')
        self.graphs = {}        # key -> number, for the graphs someone wants to take out
        self.ctx = Names(data)
        self.records = {}       # (kind, key) -> number
        self._name_everything()

    # ---- names ----

    def _name_everything(self):
        from level_inventory import graph_records_from_container
        from miliastra.native.core import ref

        ctx = self.ctx
        for kind, row in graph_records_from_container(self.header, self.root):
            if kind == 'ordinary':
                place = get(row, 1, default=b'')
                ctx.add('graph', ref(place), get(row, 2, default=b'').decode('utf-8'), get(place, 2, 0))
        for kind in ('graph',):       # a name that stands for two graphs says too little
            for (k, name), rows in list(ctx.by_key.items()):
                if k == kind and len({row[0] for row in rows}) > 1:
                    for number, _ in rows:
                        ctx.by_number.pop((k, number), None)
        for row in vals(fields(get(self.settings, 2, default=b'')), 1):
            ctx.add('faction', get(row, 2, 0), get(row, 1, default=b'').decode('utf-8'))
        for row in vals(fields(get(self.settings, 5, default=b'')), 1):
            ctx.add('point', get(row, 1, 0), get(row, 501, default=b'').decode('utf-8'))
        by_native = {native: kind for kind, (native, _, _) in CONFIGS.items()}
        fresh = {}
        for ident, row in self.tables['config']:
            kind = by_native.get(get(row, 2, 0))
            if kind:
                self._add(kind, ident, CONFIG_NAME.read(row, ctx), fresh)
            elif get(row, 2, 0) in (5, 15):
                ctx.add({5: 'curve', 15: 'affix_group'}[get(row, 2, 0)], ident, CONFIG_NAME.read(row, ctx))
        for kind in SIMPLE:
            for ident, row in self.tables[kind]:
                if ident:
                    self._add(kind, ident, ident if kind == 'timer' else OWN_NAME[kind].read(row, ctx), fresh)
        self._controls(fresh)

    def _add(self, kind, ident, name, fresh):
        make = fresh.setdefault(kind, keys(key for k, key in self.known if k == kind))
        key = self.known_numbers.get((kind, ident)) or make(name or f'{kind}{ident}', f'{kind}{ident}')
        if kind != 'layout':
            self.records[kind, key] = ident
        self.ctx.add(kind, ident, key)

    def _controls(self, fresh):
        """Controls that stand in a layout. The template and the copy in the library follow the one that is shown."""
        rows = dict(self.tables['control'])
        layouts = {ident for ident, row in rows.items() if any(get(block, 502, 0) == 7 for block in vals(fields(row), 502))}
        slots, self.copies, self.layout_of = {}, {}, {}
        top = {}
        for ident, row in rows.items():
            at, seen = ident, set()
            while at in rows and at not in seen and get(rows[at], 504, 0):
                seen.add(at)
                at = get(rows[at], 504, 0)
            top[ident] = at
            slot = next((get(get(block, 12, default=b''), 501, 0) for block in vals(fields(row), 502) if get(block, 502, 0) == 6), None)
            slots.setdefault(slot, []).append(ident)
        for ident in sorted(layouts):
            self._add('layout', ident, CONTROL.name.read(rows[ident], self.ctx), fresh)
        for slot, family in slots.items():
            shown = [i for i in family if top[i] in layouts and i not in layouts]
            if slot is None:
                shown, family = [i for i in shown if any(get(b, 502, 0) == 12 for b in vals(fields(rows[i]), 505))], []
            for ident in shown:
                self._add('control', ident, CONTROL.name.read(rows[ident], self.ctx), fresh)
                self.layout_of[ident] = top[ident]
                self.copies[ident] = [i for i in family if i not in shown]

    def name_units(self, elements, objects, player, character):
        """The keys the description gives to elements and placed objects."""
        for ident, key in elements.items():
            self.ctx.add('template', ident, key)
            self.records['element', key] = ident
        for ident, key in objects.items():
            self.ctx.add('entity', ident, key)
            self.records['object', key] = ident
        for key, ident in (('player', player), ('character', character)):
            if ident:
                self.ctx.add('template', ident, key)
                self.records['unit', key] = ident
        if self.tables['entity'].get(LEVEL_ENTITY) is not None:
            self.records['unit', 'level'] = LEVEL_ENTITY

    # ---- reading ----

    def view(self, kind, key=None):
        if kind in CONFIGS:
            return CONFIGS[kind][1], CONFIGS[kind][2], 'config'
        if kind in SIMPLE:
            return SIMPLE[kind], '', kind
        if kind == 'control':
            return CONTROL, '', 'control'
        return (PLACED, '', 'entity') if kind == 'object' or key == 'level' else (UNIT, '', 'template')

    def _read(self, view, place, record):
        return view.read(record if not place else walk(record, place) or b'', self.ctx)

    def read(self, kind, key):
        if kind == 'settings':
            return SETTINGS.read(self.settings, self.ctx)
        view, place, table = self.view(kind, key)
        ident = self.records[kind, key]
        found = self._read(view, place, self.tables[table].get(ident))
        if kind == 'control':
            parent = self.ctx.name(('control', 'layout'), get(self.tables['control'].get(ident), 504, 0))
            found = {'in': parent, **found}
        if kind == 'object':
            source = get(get(self.tables['entity'].get(ident), 2, default=b''), 1, 0)
            model = self.tables['template'].get(source)
            if model is not None:
                base = UNIT.read(model, self.ctx)
                found = {**{k: v for k, v in found.items() if base.get(k) != v}, **{k: None for k in base if k not in found and k not in TEMPLATE_ONLY}}
        return found

    def unread(self, kind, key):
        if kind == 'settings':
            return unread(kind, self.settings, SETTINGS)
        view, place, table = self.view(kind, key)
        return unread(table_of(kind, key), self.tables[table].get(self.records[kind, key]), view, place)

    def name_of(self, kind, key):
        ident = self.records[kind, key]
        if kind == 'control':
            return CONTROL.name.read(self.tables['control'].get(ident), self.ctx)
        if kind in OWN_NAME:
            return OWN_NAME[kind].read(self.tables[kind].get(ident), self.ctx)
        return key if kind == 'timer' or kind not in CONFIGS else CONFIG_NAME.read(self.tables['config'].get(ident), self.ctx)

    # ---- writing ----

    def _apply(self, view, place, record, was, now, label):
        return edit(record, place, lambda inner: view.write(inner, was, now, label, self.ctx))

    def write(self, kind, key, was, now, label=None):
        """Change one record from what `read` said to NOW."""
        label = label or f'{key}'
        if kind == 'settings':
            self.settings = SETTINGS.write(self.settings, was, now, label, self.ctx)
            return
        view, place, table = self.view(kind, key)
        rows, ident = self.tables[table], self.records[kind, key]
        if kind == 'control':
            if was.get('in') != now.get('in'):
                raise Problem(f'{label} 不能从这里换到别的分组或布局')
            was, now = ({k: v for k, v in side.items() if k != 'in'} for side in (was, now))
        record, said = rows.get(ident), now
        if kind == 'object':
            # A setting no longer said of an object is what its element has.
            full, model = PLACED.read(record, self.ctx), self.tables['template'].get(get(get(record, 2, default=b''), 1, 0))
            base = {k: v for k, v in (UNIT.read(model, self.ctx) if model is not None else {}).items() if k in was and k not in now and (k not in TEMPLATE_ONLY or PLACED.has(k, record))}
            was, now = full, {**{k: v for k, v in full.items() if k not in was or k in now}, **base, **{k: v for k, v in now.items() if v is not None}}
            now = {k: v for k, v in now.items() if k not in said or said[k] is not None}
        rows.put(ident, self._apply(view, place, record, was, now, label))
        if table == 'config':
            copy = self.tables['mirror'].get(ident)
            if copy is not None and any(row[0] == 3 for row in fields(copy)):
                turned = _swap(copy)
                own = self._read(view, place, turned)
                self.tables['mirror'].put(ident, _swap(self._apply(view, place, turned, own, merge(was, now, own), label)))
        elif kind == 'control':
            for other in self.copies.get(ident, ()):
                own = CONTROL.read(rows.get(other), self.ctx)
                if own.get('kind') == was['kind']:
                    rows.put(other, CONTROL.write(rows.get(other), own, merge(was, now, own), label, self.ctx))
        elif table == 'template':
            changed = [name for name in PARTS if was.get(name) != now.get(name)]
            only, names = lambda side: {k: v for k, v in side.items() if k in changed}, lambda side: {v['name'] for v in side.get('variables', ())}
            fresh, without = names(now) - names(was), []
            for table, placed in self._placed(ident) if changed else ():
                record = self.tables[table].get(placed)
                own = only(PLACED.read(record, self.ctx))
                # What an object sets for itself stays; the rest follows its element.
                follows = lambda k: own.get(k) == was.get(k) and (k not in TEMPLATE_ONLY or PLACED.has(k, record))
                wanted = {k: side[k] for k in changed for side in [now if follows(k) else own] if k in side}
                if wanted != own:
                    self.tables[table].put(placed, PLACED.write(self.tables[table].get(placed), own, wanted, label, self.ctx))
                if fresh - names(wanted) and table == 'entity':
                    without.append(self.ctx.name(('entity',), placed))
            if without:
                raise Problem(f"{label} 新加了变量 {'、'.join(sorted(fresh))}，物件 {'、'.join(map(str, without))} 的 variables 是自己的一份，也要加上")

    def _placed(self, template):
        """Where an element stands: in the scene, and on the stage the editor shows elements on."""
        if not hasattr(self, 'placed'):
            self.placed = {}
            for table in ('entity', 'stage'):
                for ident, row in self.tables[table]:
                    self.placed.setdefault(get(get(row, 2, default=b''), 1, 0), []).append((table, ident))
        return self.placed.get(template, ())

    def rename(self, kind, key, name):
        """The number stays, so everything that uses the record still finds it."""
        ident, label = self.records[kind, key], f'{key} 的 name'
        if kind in CONFIGS:
            self.tables['config'].put(ident, CONFIG_NAME.write(self.tables['config'].get(ident), None, name, label, self.ctx))
            if kind == 'equipment_type':      # it says its name twice
                self.tables['config'].put(ident, Setting('4[44].52.1.1', Text(56)).write(self.tables['config'].get(ident), None, name, label, self.ctx))
            copy = self.tables['mirror'].get(ident)
            if copy is not None and any(row[0] == 3 for row in fields(copy)):
                self.tables['mirror'].put(ident, _swap(CONFIG_NAME.write(_swap(copy), None, name, label, self.ctx)))
        elif kind in OWN_NAME:
            self.tables[kind].put(ident, OWN_NAME[kind].write(self.tables[kind].get(ident), None, name, label, self.ctx))
        elif kind == 'control':
            for other in (ident, *self.copies.get(ident, ())):
                self.tables['control'].put(other, CONTROL.name.write(self.tables['control'].get(other), None, name, label, self.ctx))
        else:
            raise Problem(f'{key} 的名字请在编辑器里改')

    # ---- taking out ----

    def users(self, wanted):
        """For each of the (kind, key) in WANTED, what else in the level uses it."""
        found, numbers = {at: [] for at in wanted}, {}
        for kind, key in wanted:
            numbers.setdefault(self.graphs[key] if kind == 'graph' else self.records[kind, key], []).append((kind, key))
        leaving = set(wanted) | {('control', child) for at in wanted if at[0] == 'control' for child in self._inside(at[1])}
        for at in [*self.records, ('settings', '')]:
            if at in leaving:
                continue
            self.ctx.asked = set()
            self.read(*at)
            for kind, number in self.ctx.asked:
                for one in numbers.get(number, ()):
                    if one[0] == kind or (one[0], kind) == ('element', 'template') or (one[0], kind) == ('object', 'entity'):
                        if not (at[0] == 'control' and one[0] == 'control' and self.tables['control'].get(self.records[at]) is None):
                            found[one].append((WORDS[at[0]] + ' ' + at[1]).strip())
        self.ctx.asked = None
        leaving_graphs = {self.graphs[key] for kind, key in wanted if kind == 'graph'}
        for one in wanted:
            if one[0] == 'element':
                standing = [ident for table, ident in self._placed(self.records[one]) if table == 'entity']
                names = {number: key for (kind, key), number in self.records.items() if kind == 'object'}
                found[one] = [f'物件 {names.get(i, i)}' for i in standing if ('object', names.get(i)) not in leaving] + [u for u in found[one] if not u.startswith('物件 ')]
        called = {number for number in numbers if isinstance(number, str)}      # timers are used by name
        for name, code, own in self._code():
            if own in leaving_graphs:
                continue
            for number in called:
                if f'"{number}"' in code:
                    for one in numbers[number]:
                        found[one].append(name)
            for number in {int(n) for n in re.findall(r'(?<![\w.])\d{1,10}(?![\w.])', code)} & set(numbers):
                calls = set(re.findall(r'(?:([^\s(),=\[\]]+)=)?(?<![\w.])%d(?![\w.])' % number, code))
                for one in (at for at in numbers[number] if at[0] != 'graph'):     # graphs are hung on things, not named in code
                    own = CALLED.get(one[0], '配置')
                    if number < 10 ** 6 and not any(own in call for call in calls):
                        continue        # a small number says nothing unless it is called by the kind
                    if any(own in call or not any(word in call for word in {*CALLED.values(), '配置'}) for call in calls):
                        found[one].append(name)
        return {at: list(dict.fromkeys(rows)) for at, rows in found.items() if rows}

    def _code(self):
        """Every graph and script of the level as text, with what to call it."""
        from miliastra.native.core import model
        from miliastra.native.graph_file import write
        from miliastra.native.graph_words import Words

        contents = model(self.data)
        words = Words(contents)
        for record in contents['graphs'] + contents['composite_graphs']:
            try:
                code = write(record, words)[0]
            except (ValueError, KeyError):
                code = ' '.join(str(value) for _, value in leaves(record['raw']))     # its numbers, without what they are
            yield f"节点图 {record['name'] or ''}", code, record['id']
        for page in vals(self.root, 50):
            for row in vals(fields(page), 1):
                yield '脚本 ' + get(row, 3, default=b'').decode('utf-8', 'replace'), get(row, 5, default=b'').decode('utf-8', 'replace'), None

    def _inside(self, key):
        """The controls inside a group, all the way down."""
        ident, found = self.records['control', key], []
        for (kind, other), number in self.records.items():
            if kind == 'control' and get(self.tables['control'].get(number) or b'', 504, 0) == ident:
                found += [other, *self._inside(other)]
        return found

    def delete(self, wanted):
        """Take records out of the level, with the copies the editor keeps of them."""
        for kind, key in list(wanted):
            if kind == 'control':
                wanted = [*wanted, *(('control', child) for child in self._inside(key))]
        wanted = list(dict.fromkeys(wanted))
        for kind, key in wanted:
            ident = self.graphs.pop(key) if kind == 'graph' else self.records.pop((kind, key))
            self.gone.setdefault(kind, set()).add(ident)
            if kind in CONFIGS:
                self.tables['config'].drop(ident)
                if self.tables['mirror'].get(ident) is not None:
                    self.tables['mirror'].drop(ident)
            elif kind in SIMPLE:
                self.tables[kind].drop(ident)
            elif kind == 'control':
                family = [ident, *self.copies.pop(ident, ())]
                rows = self.tables['control']
                shared = any(set(family[1:]) & set(others) for others in self.copies.values())
                for one in family[:1] if shared else family:
                    above = get(rows.get(one), 504, 0)
                    if above and rows.get(above) is not None:
                        rows.put(above, _without(rows.get(above), one))
                    rows.drop(one)
            elif kind == 'object':
                self.tables['entity'].drop(ident)
            elif kind == 'element':
                self.tables['template'].drop(ident)
                for table, placed in self._placed(ident):
                    if table == 'stage':
                        self.tables['stage'].drop(placed)
                        self.gone.setdefault('object', set()).add(placed)

    def result(self):
        data, pages = self.data, {}
        for table in self.tables.values():
            if table.changed and table.page is None:
                data = set_section(data, table.section, table.body())
            elif table.changed:
                pages[table.page] = (2, table.body())
        if pages:
            data = set_section(data, 25, patch_fields(unique(self.root, 25, default=b''), pages))
        if self.settings != unique(self.root, 11, default=b''):
            data = set_section(data, 11, self.settings)
        if self.gone.get('graph'):
            from miliastra.native.core import ref

            held = unique(self.root, 10, default=b'')
            data = set_section(data, 10, b''.join(raw for n, w, row, raw in fields(held) if not (n == 1 and w == 2 and ref(get(get(row, 1), 1, default=b'')) in self.gone['graph'])))
        if self.gone:
            listed = {(code, ident) for kind, numbers in self.gone.items() for code in LISTED.get(kind, ()) for ident in numbers}
            data = set_section(data, 6, _unlisted(unique(self.root, 6, default=b''), listed))
            parts = unique(self.root, 27, default=b'')       # decorations hang on an element (1) or on a placed object (2)
            owners = {1: self.gone.get('element', ()), 2: self.gone.get('object', ())}
            kept = b''.join(raw for n, w, row, raw in fields(parts) if not (n in owners and w == 2 and OWNER.read(row, self.ctx) in owners[n]))
            data = set_section(data, 27, kept) if kept != parts else data
        return data


OWNER = Setting('4[40].50.502', Whole())


def _without(group, child):
    """A group of controls whose list of members no longer has CHILD."""
    from level_authoring import vi
    from miliastra.native.views import Numbers

    return b''.join(msg(503, b''.join(vi(n) for n in Numbers().load(row[2], None) if n != child)) if row[0] == 503 and row[1] == 2 else row[3] for row in fields(group))


def _unlisted(library, gone):
    """The library without the entries (code, number) in GONE, in whatever folder they lie."""
    def cleaned(held):
        out = b''
        for number, wire, value, raw in fields(held):
            if number == 5 and wire == 2 and (get(value, 1, 0), get(value, 2, 0)) in gone:
                continue
            if number in (2, 3, 4) and wire == 2:
                less = cleaned(value)
                raw = raw if less == value else msg(number, less)
            out += raw
        return out
    return b''.join(msg(1, cleaned(row[2])) if row[0] == 1 and row[1] == 2 else row[3] for row in fields(library))


# ---- what is left over ----

@lru_cache(1)
def usual_values():
    """What the editor writes beside the settings: numbers of its own lists, labels, values that never vary."""
    return json.loads((Path(__file__).resolve().parents[2] / 'native-usual-values.json').read_text(encoding='utf-8'))


def leaves(record, place=''):
    for number, wire, value, _ in fields(record):
        at = f'{place}.{number}' if place else str(number)
        if wire != 2:
            yield at, _short(value) if wire == 5 else value
            continue
        inner = []
        if value:
            try:
                word = value.decode('utf-8')
                if len(word) > 2 and word.isprintable():
                    yield at, word
                    continue
            except UnicodeDecodeError:
                pass
            try:
                inner = list(leaves(value, at))
            except (ValueError, IndexError, struct.error):
                yield at, value.hex()
                continue
        yield from inner


def table_of(kind, key):
    """Which list of usual values a record goes by: players and characters are elements, the level itself is like nothing else."""
    return kind if kind != 'unit' else 'level' if key == 'level' else 'element'


def unread(kind, record, view, place=''):
    """The places of a record that hold something the description does not say."""
    table, found = usual_values(), {}
    known = {**table['every'], **table.get(kind, {})}
    if not place or walk(record, place) is not None:
        record = edit(record, place, view.strip)
    for at, value in leaves(record):
        steps = at.split('.')
        if any(known.get('.'.join(steps[:n])) == '*' for n in range(1, len(steps) + 1)) or value in known.get(at, ()):
            continue
        found.setdefault(at, value)
    return found

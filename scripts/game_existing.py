"""The records an existing level already has (skills, statuses, items, controls, settings of elements ...), as files of
a description that was read back, and the way a change in them goes into the level.

`source/records/` holds one file per kind, each a map from the key of a record to its settings. What a file does not
say is either the usual value of the editor or listed as unread; both stay in the level as they are.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from miliastra.native.bindings import KINDS, _identities
from miliastra.native.components import Problem
from miliastra.native.core import get
from miliastra.native.readback import CHARACTER_MODEL, LEVEL_ENTITY, LISTS, PLAYER_MODEL, UNITS, WORDS, Level, merge

FOLDER, KNOWN = 'records', 'records.json'
FILES = {**LISTS, 'element': 'elements', 'object': 'objects', 'unit': 'units', 'settings': 'settings'}
KIND_OF = {name: kind for kind, name in FILES.items()}
SCALARS = ('integer', 'boolean', 'float', 'string')
# Records a rule or a new thing can name by key: kind here -> kind of the name there.
USABLE = {'currency': 'currency', 'item': 'item', 'equipment': 'item', 'shop': 'shop', 'status': 'status', 'path': 'path', 'skill': 'skill', 'environment': 'environment',
          'camera': 'camera', 'leaderboard': 'leaderboard', 'achievement': 'achievement', 'score_group': 'score_group', 'control': 'control'}


def opened(raw: bytes, ids: dict[str, int], known: dict[str, dict[str, Any]] | None = None) -> Level:
    """The level with the keys the description uses. IDS are its bindings, KNOWN the keys given when it was read."""
    names = {(kind, key): number for kind, rows in (known or {}).items() for key, number in rows.items()}
    taken = {(kind, number) for (kind, _), number in names.items()}
    elements, objects = {}, {}
    for name, number in ids.items():
        kind, _, key = name.partition(':')
        if kind == 'template' and key not in UNITS:
            elements[number] = key
        elif kind == 'entity' and number != LEVEL_ENTITY:
            objects[number] = key
        elif kind == 'control_group':
            names.setdefault(('control', key), number)
        elif kind in LISTS and (kind, number) not in taken and not (kind == 'item' and ('equipment', number) in taken):
            names.setdefault((kind, key), number)
    level = Level(raw, names)
    players = {get(row, 2, 0): ident for ident, row in reversed(list(level.tables['template'])) if get(row, 2, 0) in (PLAYER_MODEL, CHARACTER_MODEL)}
    level.name_units(elements, objects, players.get(PLAYER_MODEL), players.get(CHARACTER_MODEL))
    return level


def _shown(kind: str, key: str, row: dict[str, Any]) -> dict[str, Any]:
    """The plain variables of players are said in players.variables of the description."""
    if (kind, key) != ('unit', 'player') or 'variables' not in row:
        return row
    rest = [v for v in row['variables'] if v.get('type') not in SCALARS]
    return {**{k: v for k, v in row.items() if k != 'variables'}, **({'variables': rest} if rest else {})}


def files(level: Level, still: set[str]) -> dict[str, dict[str, Any]]:
    """What goes into every file. Elements in STILL are scenery: they and what stands of them have nothing to say."""
    found: dict[str, dict[str, Any]] = {}
    for kind, key in level.records:
        if kind == 'element' and key in still:
            continue
        row = _shown(kind, key, level.read(kind, key))
        if kind in ('element', 'object'):
            if row:
                found.setdefault(FILES[kind], {})[key] = row
            continue
        name = level.name_of(kind, key) if kind in LISTS else key
        found.setdefault(FILES[kind], {})[key] = {**({'name': name} if name and name != key else {}), **row}
    found['settings'] = level.read('settings', '')
    return found


def known_keys(level: Level) -> dict[str, dict[str, Any]]:
    keys: dict[str, dict[str, Any]] = {}
    for (kind, key), number in level.records.items():
        if kind in LISTS:
            keys.setdefault(kind, {})[key] = number
    return keys


def bind(level: Level, raw: bytes, bindings) -> None:
    """Records that new rules and new content can name."""
    present = {(kind, number) for _, kind, number in _identities(raw)}
    for (kind, key), number in level.records.items():
        for name in (USABLE.get(kind), 'control_group' if kind == 'control' else None):
            if name in KINDS and (name, number) in present and f'{name}:{key}' not in bindings.ids:
                bindings.add(name, key, number)


def unread(level: Level, still: set[str]) -> dict[str, dict[str, dict[str, Any]]]:
    """File -> key -> place in the record: value, for everything the files do not say and that is not the usual."""
    found: dict[str, dict[str, dict[str, Any]]] = {}
    for kind, key in [*level.records, ('settings', '')]:
        if kind == 'object' or kind == 'element' and key in still:
            continue
        left = level.unread(kind, key)
        if left:
            found.setdefault(FILES[kind], {})[key or 'settings'] = left
    return found


# ---- a change ----

def load(folder: Path) -> dict[str, dict[str, Any]]:
    """The files of a description, or nothing when it was not read from a level."""
    game = json.loads((folder / 'game.json').read_text(encoding='utf-8'))
    return {name: json.loads((folder / path).read_text(encoding='utf-8')) for name, path in game.get('existing', {}).get('records', {}).items()}


def compare(old: dict[str, Any], new: dict[str, Any], old_existing: dict[str, Any], new_existing: dict[str, Any]) -> dict[str, Any]:
    """{'written': [(kind, key, was, now)], 'deleted': [(kind, key)], 'graphs': {key: its file}, 'blocked': [...]}"""
    written, deleted, blocked = [], [], []
    if set(old) != set(new):
        blocked.append('改了 existing.records 的文件名单（要改内容请改它指向的文件）')
        return {'written': [], 'deleted': [], 'graphs': {}, 'blocked': blocked}
    for name, before in old.items():
        kind, after = KIND_OF[name], new[name]
        if kind == 'settings':
            if before != after:
                written.append((kind, '', before, after))
            continue
        for key in before:
            if key in after:
                if before[key] != after[key]:
                    written.append((kind, key, before[key], after[key]))
            elif kind == 'object':
                written.append((kind, key, before[key], {}))
            elif kind in ('element', 'unit'):
                if kind == 'unit' or any(row['key'] == key for row in new_existing.get('elements', [])):
                    blocked.append(f'从 records/{name}.json 里去掉了 {key}' + ('（要删这个元件，请从 existing.elements 里去掉它）' if kind == 'element' else ''))
            else:
                deleted.append((kind, key))
        for key in after:
            if key in before:
                continue
            if kind in ('element', 'object') and any(row['key'] == key for row in new_existing.get(name, [])):
                written.append((kind, key, {}, after[key]))
            else:
                blocked.append(f'在 records/{name}.json 里新加了 {key}（这里只列关卡里已有的内容，新内容写在描述的其他部分）')
    for name, kind in (('elements', 'element'), ('objects', 'object')):
        kept = {row['key'] for row in new_existing.get(name, [])}
        deleted += [(kind, row['key']) for row in old_existing.get(name, []) if row['key'] not in kept]
    gone, graphs = set(deleted), {}
    kept = {json.dumps(row, sort_keys=True) for row in new_existing.get('graphs', [])}
    for row in old_existing.get('graphs', []):
        if json.dumps(row, sort_keys=True) not in kept:
            if 'source' not in row or row.get('composite'):
                blocked.append(f"复合节点或读不成代码的节点图 {row['name']} 请在编辑器里删")
                continue
            graphs[row['name'] if row['name'] not in graphs else row['source']] = row['source']
            deleted.append(('graph', next(reversed(graphs))))
    if len(old_existing.get('graphs', [])) - len(graphs) != len(new_existing.get('graphs', [])) and not blocked:
        blocked.append('在 existing.graphs 里新加或改了一条（要改逻辑请改 source 指向的代码文件）')
    return {'written': [row for row in written if row[:2] not in gone], 'deleted': deleted, 'graphs': graphs, 'blocked': blocked}


def lines(changes: dict[str, Any]) -> list[str]:
    said: dict[tuple[str, str], list[str]] = {}
    for kind, key, was, now in changes['written']:
        if kind == 'settings':
            key = '、'.join(k for k in dict.fromkeys((*was, *now)) if was.get(k) != now.get(k))
        said.setdefault(('改了', {'unit': '内置单位'}.get(kind, WORDS[kind])), []).append(key)
    for kind, key in changes['deleted']:
        said.setdefault(('删掉', WORDS[kind]), []).append(key)
    return [f'{verb}{word} ' + '、'.join(names) for (verb, word), names in said.items()]


def write(level: Level, changes: dict[str, Any]) -> bytes:
    """Put the changes into the level. A place the creator has changed since the reading is refused, not overwritten."""
    touched = []
    order = {'object': 0, 'element': 2, 'unit': 2}      # an object says how it differs, so it comes before its element
    for kind, key, was, now in sorted(changes['written'], key=lambda row: order.get(row[0], 1)):
        label = f'{WORDS[kind]} {key}'.strip()
        if kind != 'settings' and (kind, key) not in level.records:
            raise Problem(f'{label} 在现在的关卡里找不到，可能已在编辑器里删除')
        if not isinstance(now, dict):
            raise Problem(f'{label} 须是对象')
        rename = False
        if kind in LISTS:
            was, now = dict(was), dict(now)
            old_name, new_name = was.pop('name', key), now.pop('name', key)
            rename = old_name != new_name
        full = level.read(kind, key)
        own = _shown(kind, key, full)
        changed = [k for k in dict.fromkeys((*was, *now)) if was.get(k) != now.get(k) or (k in was) != (k in now)]
        moved = [k for k in changed if own.get(k) != was.get(k)]
        if rename and (level.name_of(kind, key) or key) != old_name:
            moved.append('name')
        if moved:
            touched.append(f"{label} 的 {'、'.join(moved)}")
            continue
        if rename:
            level.rename(kind, key, new_name)
        wanted = {k: v for k, v in full.items() if k not in changed or k in now}
        wanted.update({k: now[k] for k in changed if k in now})
        if own is not full and 'variables' in changed:
            rows = {v['name']: v for v in now.get('variables', [])}
            mine = {v['name'] for v in own.get('variables', [])}
            wanted['variables'] = [rows.pop(v['name'], v) for v in full['variables'] if v['name'] in rows or v['name'] not in mine] + list(rows.values())
        level.write(kind, key, full, wanted, label)
    if touched:
        raise Problem('这些内容在编辑器里又改过，照新描述写会盖掉那些改动：' + '；'.join(touched) + '。请重新读回这个关卡再改。')
    return level.result()


def delete(level: Level, wanted: list[tuple[str, str]]) -> bytes:
    missing = [f'{WORDS[kind]} {key}' for kind, key in wanted if key not in level.graphs and (kind, key) not in level.records]
    if missing:
        raise Problem('现在的关卡里已经没有 ' + '、'.join(missing))
    skies = [key for kind, key in level.records if kind == 'environment' and (kind, key) not in wanted]
    if not skies and any(kind == 'environment' for kind, _ in wanted):
        raise Problem('关卡至少要留一份环境配置')
    users = level.users(wanted)
    if users:
        raise Problem('还有地方在用，先改掉这些地方再删：' + '；'.join(f"{WORDS[kind]} {key}（{'、'.join(rows[:6])}{' 等' if len(rows) > 6 else ''}）" for (kind, key), rows in users.items()))
    level.delete(wanted)
    return level.result()


__all__ = ['FILES', 'FOLDER', 'KNOWN', 'USABLE', 'bind', 'compare', 'delete', 'files', 'known_keys', 'lines', 'load', 'merge', 'opened', 'unread', 'write']

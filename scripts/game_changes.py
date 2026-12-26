"""What changed between the native operations of two expansions, as operations for the level that already exists.

A description becomes one list of operations for a fresh level. Here two such lists are taken apart into
the single things they make (a skill, an enemy, a button, a variable) and compared by key. A new thing keeps
its operation, a changed one is written anew under the ID it has, and what cannot be carried over is named.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from miliastra.native.components import COMPONENTS, PARTS as BLOCKS

# operation -> kind of the key it binds
MADE = {'native_unit_status': 'status', 'native_skill': 'skill', 'native_path': 'path', 'native_creature': 'template',
        'native_card_selector': 'card_selector', 'native_picture': 'control_group', 'native_sky': 'environment', 'add_graph': 'graph', 'native_camera': 'camera',
        'native_scan_tag': 'scan_tag', 'native_leaderboard': 'leaderboard', 'native_achievement': 'achievement', 'native_score_group': 'score_group',
        'native_pickup': 'pickup_template'}
WORDS = {'status': '单位状态', 'skill': '技能', 'creature_skill': '造物技能', 'path': '路径', 'template': '造物', 'card_selector': '选择卡牌',
         'environment': '天空', 'graph': '技能和造物的节点图', 'currency': '货币', 'item': '道具', 'shop': '商店', 'backpack': '背包', 'control': '界面控件', 'control_group': '图片',
         'entity': '造物', 'light': '灯', 'component': '组件', 'variable': '变量', 'binding': '背包、商店或掉落', 'camera': '镜头', 'scan_tag': '扫描标签', 'leaderboard': '排行榜',
         'achievement': '成就', 'score_group': '计分组', 'pickup_template': '掉落物', 'affix': '装备效果', 'equipment_type': '装备类型', 'equipment_slots': '装备栏'}
OWNED = ('currency', 'item', 'shop', 'backpack', 'affix', 'equipment_type', 'equipment_slots')
PARTS = {'triggers': '触发区', 'collision': '碰撞', 'follow': '跟随', 'projectile': '投射物运动', 'hit_detection': '命中检测', 'launcher': '弹射',
         'force_field': '力场', 'options': '选项', 'hurtbox': '受击范围', 'nameplates': '铭牌', 'bubbles': '气泡', 'marker': '小地图标识',
         'combat': '生命和攻防', 'abilities': '伤害', 'shop': '商店', 'backpack': '背包', 'hit_effects': '受击特效', 'effects': '特效', 'sounds': '音效', 'trigger_source': '触发源',
         'cursor_box': '光标碰撞盒', 'lifetime': '飞行时限', 'camera': '物件镜头', 'scan_tags': '扫描标签', 'loot': '战利品', 'equipment_slots': '装备栏'}
SETTERS = {'set_native_player_group': '人数', 'set_native_class': '职业属性', 'set_native_revive': '复苏', 'set_level_settings': '关卡设置',
           'set_native_teams': '队伍', 'native_sky': '开场的天空'}
OUTSIDE = {'score_group': (2, 501), 'achievement': (3, 4), 'leaderboard': (4, 3)}   # page and list of section 25
# Written by the parts of the update that compare the scene and the player's own variables.
ELSEWHERE = {'add_box_trigger', 'set_scene_point', 'add_native_global_timer'}
PLACE = ('position_m', 'rotation_deg')
# Whole things that can go from the level when the description no longer has them: kind here -> kind of record.
REMOVABLE = {**{kind: kind for kind in ('status', 'skill', 'creature_skill', 'path', 'camera', 'scan_tag', 'leaderboard', 'achievement', 'score_group', 'environment', 'currency', 'item', 'shop',
                                        'affix', 'control', 'graph')}, 'control_group': 'control', 'template': 'element', 'entity': 'object', 'pickup_template': 'element'}


def _owner(op: dict[str, Any]) -> str:
    return next(op[k]['ref'] for k in ('template_id', 'entity_id') if k in op)


def _name(ref: str) -> str:
    known = {'template:player': '玩家', 'template:character': '角色', 'entity:level': '关卡'}
    return known.get(ref, ref.partition(':')[2].removesuffix('·物件'))


def things(operations: list[dict[str, Any]]) -> dict[tuple[str, ...], Any]:
    """Every single thing the operations make: (kind, key) -> what is said about it, in the order it is made."""
    found: dict[tuple[str, ...], Any] = {}
    for op in operations:
        kind = op['op']
        if kind in ELSEWHERE:
            continue
        if kind == 'economy_config':
            found.update({(row['kind'], row['key']): row for row in op['resources']})
        elif kind == 'native_hud':
            found.update({('control', row['key']): row for row in op['controls']})
        elif kind == 'place_creatures':
            found.update({('entity', row['key']): row for row in op['instances']})
        elif kind == 'add_native_variables':
            found.update({('variable', _owner(op), row['name']): row for row in op['variables']})
        elif kind == 'native_components':
            found.update({('component', _owner(op), name): op[name] for name in (*COMPONENTS, *BLOCKS) if name in op})
        elif kind == 'native_economy_binding':
            found['binding', _owner(op), op['kind']] = op
        elif kind == 'add_point_light':
            found['light', op['name']] = op
        elif kind in MADE and 'key' in op:
            found['creature_skill' if 'creature' in op and kind == 'native_skill' else MADE[kind], op['key']] = op
        elif kind in SETTERS:
            found['set', kind] = op
        else:
            raise ValueError(f'更新还不认识 {kind}')
    return found


def _fewer(before: Any, after: Any) -> bool:
    """Something said before is no longer said, so writing only what is said now would leave it behind."""
    if isinstance(before, dict) and isinstance(after, dict):
        return bool(set(before) - set(after))
    return False


def compare(old: list[dict[str, Any]], new: list[dict[str, Any]], old_dir: Path, new_dir: Path, *,
            aside: set[tuple[str, ...]] = frozenset(), leaving: set[str] = frozenset()) -> dict[str, Any]:
    """Operations (keys still by name), the changed things to check first, lines for people, and what blocks the update."""
    before, after = things(old), things(new)
    operations: list[dict[str, Any]] = []
    changed: list[tuple[str, ...]] = []
    added: dict[str, list[str]] = {}
    altered: dict[str, list[str]] = {}
    blocked: list[str] = []

    def say(table: dict[str, list[str]], at: tuple[str, ...]) -> None:
        shown = _name(at[1]) if at[0] in ('variable', 'component', 'binding') else at[1]
        name = SETTERS[at[1]] if at[0] == 'set' else f'{shown} 的{PARTS.get(at[2], " " + at[2])}' if at[0] in ('variable', 'component') else shown
        table.setdefault('' if at[0] == 'set' else WORDS[at[0]], []).append(name)

    removed = [(REMOVABLE[at[0]], at[1], f'{at[0]}:{at[1]}') for at in before if at not in after and at[0] in REMOVABLE]
    gone = leaving | {binding for _, _, binding in removed}       # what hung on them goes with them
    for at in before:
        if at not in after and at not in aside and at[0] not in REMOVABLE and not (at[0] in ('variable', 'component', 'binding') and at[1] in gone):
            what = SETTERS[at[1]] if at[0] == 'set' else WORDS[at[0]] + ' ' + (at[1] if at[0] not in ('variable', 'component', 'binding') else f'{_name(at[1])} 的{PARTS.get(at[2], " " + at[2])}')
            blocked.append(f'去掉了{what}（已有内容请在编辑器里删）')

    def redone(path: str) -> bool:
        """A creature carries the points of the paths it walks, so a new path reaches it only by writing it again."""
        return before.get(('path', path)) != after.get(('path', path))

    given: dict[str, dict[str, Any]] = {}   # components of one unit go into one operation
    for at, row in after.items():
        kind, key = at[0], at[1]
        if at in aside:
            continue
        fresh = at not in before
        same = not fresh and before[at] == row
        if kind == 'graph' and same:
            same = (old_dir / row['source']).read_bytes() == (new_dir / row['source']).read_bytes()
        if kind == 'template' and same and any(redone(p['path_id']['ref'].partition(':')[2]) for p in row.get('patrols', [])):
            same = False
        if same:
            continue
        again = {} if fresh else {'replaces': {'ref': f'{kind}:{key}'}}
        if not fresh and kind not in ('set', 'variable', 'entity'):
            changed.append(at)
        say(added if fresh else altered, at)
        if kind == 'set':
            if not fresh and (key == 'set_native_teams' or _fewer(before[at], row)):
                blocked.append(f'改了{SETTERS[key]}里已经写进关卡、又不能覆盖的部分')
            operations.append(row)
        elif kind == 'variable':
            section, target = (4, 'template_id') if key.startswith('template:') else (5, 'entity_id')
            if fresh:
                operations.append({'op': 'add_native_variables', target: {'ref': key}, 'variables': [row]})
            elif before[at]['type'] != row['type']:
                blocked.append(f'改了 {_name(key)} 的变量 {row["name"]} 的类型')
            else:
                operations.append({'op': 'set_custom_variable_default', 'section': section, 'entity_id': {'ref': key},
                                   'name': row['name'], 'value': row['default']})
        elif kind == 'component':
            slot = key + ('' if fresh else '!')
            if slot not in given:
                given[slot] = {'op': 'native_components', 'section': 4, 'entity_id': {'ref': key}, **({} if fresh else {'replaces': True})}
                operations.append(given[slot])
            given[slot][at[2]] = row
        elif kind == 'entity':
            if fresh:
                operations.append({'op': 'place_creatures', 'instances': [row]})
            elif {k: v for k, v in before[at].items() if k not in (*PLACE, 'name')} != {k: v for k, v in row.items() if k not in (*PLACE, 'name')}:
                blocked.append(f'造物 {key} 换成了另一种')
            else:
                operations.append({'op': 'place_creatures', 'instances': [{'rotation_deg': [0, 0, 0], **row, **again}]})
        elif kind in OWNED:
            offers = lambda spec, side: {offer['item']['ref'] for offer in spec.get(side, [])}
            if not fresh and (_fewer(before[at], row) or any(offers(before[at], side) - offers(row, side) for side in ('sell', 'buy'))):
                blocked.append(f'从{WORDS[kind]} {key} 里去掉了内容（请在编辑器里删）')
            operations.append({'op': 'economy_config', 'resources': [{**row, **({} if fresh else {'resource_id': {'ref': f'{kind}:{key}'}})}]})
        elif kind == 'control':
            operations.append({'op': 'native_hud', 'player_template_id': {'ref': 'template:player'}, 'controls': [{**row, **again}]})
        elif kind == 'pickup_template':
            operations.append(row)
        elif kind in ('light', 'binding'):
            if not fresh:
                blocked.append(f'改了{WORDS[kind]} {_name(key) if kind == "binding" else key}（请在编辑器里改）')
            operations.append(row)
        elif kind == 'environment' and not fresh:
            if _fewer(before[at], row):
                blocked.append(f'从天空 {key} 里去掉了内容')
            operations.append({**{k: v for k, v in row.items() if k not in ('key', 'name')}, 'environment_id': {'ref': f'environment:{key}'}})
        else:
            operations.append({**row, **again})
            if kind == 'template' and not fresh and before[at].get('scale') != row.get('scale'):
                operations += [{'op': 'place_creatures', 'instances': [{'key': spot[1], 'replaces': {'ref': f'entity:{spot[1]}'}, 'name': placed['name'],
                                                                        'template_id': placed['template_id'], 'scale': [row.get('scale', 1)] * 3}]}
                               for spot, placed in before.items() if spot[0] == 'entity' and placed['template_id'] == {'ref': f'template:{key}'}]
    lines = [f'{verb}{word} ' + '、'.join(dict.fromkeys(names)) if word else f'{verb}' + '、'.join(names)
             for verb, table in (('新增', added), ('改了', altered)) for word, names in table.items()]
    return {'operations': operations, 'changed': changed, 'lines': lines, 'blocked': blocked, 'removed': removed}


def touched_since(changed: list[tuple[str, ...]], before: bytes, now: bytes, ident) -> list[str]:
    """Which of the things about to be written anew are no longer as they were made: writing would undo that work."""
    from level_inventory import container, fields, unique, vals
    from miliastra.native.core import get, model
    from miliastra.native.components import COMPONENTS
    from miliastra.native.hud import faces_of
    from miliastra.native.scene import typed_record

    roots = [container(data)[1] for data in (before, now)]
    graphs = [{graph['id']: graph['raw'] for graph in model(data)['graphs']} for data in (before, now)] if any(at[0] == 'graph' for at in changed) else None

    def record(root: bytes, section: int | tuple, number: int) -> bytes | None:
        if isinstance(section, tuple):
            page, listing = section
            rows = vals(fields(get(unique(root, 25, default=b''), page, default=b'')), listing)
            return next((row for row in rows if get(row, 1, 0) == number), None)
        rows, identity = (vals(fields(unique(root, section, default=b'')), 502), 501) if section == 9 else (vals(fields(unique(root, section, default=b'')), 1), 1)
        one = next((row for row in rows if get(row, identity, 0) == number), None)
        if section != 9 or one is None:
            return one
        # A picture is its members, and a button what it looks like.
        looks = faces_of(one)
        return one + b''.join(row for row in rows if get(row, 504, 0) in {number, *looks} or get(row, 501, 0) in looks)

    found = []
    for at in changed:
        kind, key = at[0], at[1]
        if kind in ('light', 'binding'):
            continue
        if kind == 'graph':
            number = ident(f'graph:{key}')
            pair = [table.get(number) for table in graphs]
        elif kind == 'component':
            carrier, block = {'combat': (7, 7), 'abilities': (6, 14), 'hit_effects': (8, 18)}.get(at[2]) or (8, COMPONENTS[at[2]][0])
            pair = [typed_record(record(root, 4, ident(key)) or b'', carrier, block) for root in roots]
        else:
            section = {'path': 32, 'template': 4, 'pickup_template': 4, 'control': 9, 'control_group': 9, 'card_selector': 9, 'camera': 18, **OUTSIDE}.get(kind, 15)
            pair = [record(root, section, ident(f'{kind}:{key}')) for root in roots]
        if pair[0] != pair[1]:
            found.append(f'{WORDS[kind]} ' + (f'{_name(key)} 的{PARTS[at[2]]}' if kind == 'component' else key))
    return found


def resolved(value: Any, ident) -> Any:
    """The operations with `replaces`, and the resource_id of a resource written anew, as numbers; the native stage resolves every other key itself."""
    if isinstance(value, dict):
        return {k: ident(v['ref']) if (k == 'replaces' or k == 'resource_id' and 'kind' in value and 'key' in value) and isinstance(v, dict) and set(v) == {'ref'} else resolved(v, ident) for k, v in value.items()}
    return [resolved(v, ident) for v in value] if isinstance(value, list) else value


def load(folder: Path) -> list[dict[str, Any]]:
    path = folder / 'native.json'
    return json.loads(path.read_text(encoding='utf-8'))['operations'] if path.exists() else []


__all__ = ['compare', 'load', 'resolved', 'things', 'touched_since']

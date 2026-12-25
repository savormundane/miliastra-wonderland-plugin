"""The systems of a game description beyond scene and rules: who plays, the economy, statuses, skills,
creatures, paths, skies and the platform's own on-screen controls.

Each section becomes operations of the native stage, in an order where everything a record needs is
already there. Skills and creatures also need client node graphs; those are written here as Graph Code,
next to the rules, so they can be read and edited like any other.
"""
from __future__ import annotations

from difflib import get_close_matches
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from authoring_io import canonical, read_json, sha, write_json
from game_rules import KIND, TEAM, RuleError
from miliastra.native.cameras import LOOK
from miliastra.native.components import COMPONENTS, EFFECT, HIT_EFFECTS, keys, listed, one_of, real, space, whole, words
from miliastra.native.sky import WORDS as SKY_WORDS

MODELS = Path(__file__).resolve().parents[1] / 'vendor/genshin-miliastra-mcp-models'
PLAYER, CHARACTER, LEVEL = {'ref': 'template:player'}, {'ref': 'template:character'}, {'ref': 'entity:level'}
SLOTS = ('技能1-E', '技能2-Q', '技能3-R', '技能4-T')
NUMBERS = ('health', 'attack', 'defence', 'stamina')
MOVES = ('jump', 'sprint', 'climb', 'glide')
REVIVE = ('delay_seconds', 'lives', 'health_percent', 'fall_loss_percent', 'automatic', 'show_screen')
SECTIONS = ('level', 'economy', 'statuses', 'paths', 'skills', 'creatures', 'skies', 'cameras', 'records')
WORN = {'attack': '攻击力', 'defence': '防御力', 'max_health': '生命上限', 'attack_percent': '攻击力', 'defence_percent': '防御力',
        'max_health_percent': '生命上限', 'speed_percent': '移动速度', 'damage_percent': '造成的伤害', 'stamina_cost_percent': '体力消耗'}


@lru_cache(4)
def _library(kind: str) -> dict[str, tuple[int, float]]:
    """Name -> (number, seconds) of the platform's effects, sounds and music."""
    data = json.loads((MODELS / {'effect': 'effects.json', 'loop': 'effects.json', 'sound': 'sounds.json', 'music': 'music.json'}[kind]).read_text(encoding='utf-8'))
    rows = data[{'effect': 'timed', 'loop': 'looping'}.get(kind, 'rows')]
    found: dict[str, tuple[int, float]] = {}
    for ident, name, *rest in rows:
        found.setdefault(name, (ident, rest[0] if kind in ('effect', 'music') and rest else 0))
    return found


def look_up(kind: str, value: Any, label: str) -> int:
    """A number of the platform's library, or a name in it."""
    if type(value) is int and value > 0:
        return value
    rows = _library(kind)
    if value in rows:
        return rows[value][0]
    word = {'effect': '限时特效', 'loop': '循环特效', 'sound': '音效', 'music': '背景音乐'}[kind]
    near = [name for name in rows if isinstance(value, str) and value and value in name][:6] or get_close_matches(str(value), rows, 6, .3)
    raise RuleError(f"{label}：平台素材库里没有叫 {value!r} 的{word}" + (f"，相近的有 {'、'.join(near)}" if near else ''))


def music_seconds(ident: int) -> float:
    return next((float(seconds) for number, seconds in _library('music').values() if number == ident and seconds), 600.0)


def _heading(name: str, category: str) -> str:
    return f'"""\ngraph_type: client\ngraph_category: {category}\ngraph_name: {name}\ndescription: 由游戏描述生成，可直接改写\n"""\n\n\n'


def _class(name: str) -> str:
    kept = ''.join(c if c.isidentifier() or c.isdigit() else '_' for c in name)
    return kept if kept.isidentifier() else 'G_' + kept


CASTS = ('graph', 'hit', 'shoot', 'effect')
# Weapon -> its swings and the hand it is in. A swing: animation, when it lands, when the player may move again, its length (ms),
# and between which parts of it the next press goes on. Timings of combos creators made in the editor.
WEAPONS = {
    'sword': (((1001, 130, 634, 2006, .26, .379), (1002, 121, 741, 2029, .204, .404), (1003, 209, 744, 2650, .156, 1)), 'GI_WeaponR'),
    'claymore': (((1006, 96, 758, 2750, .149, .667), (1007, 355, 1628, 3156, .317, .667), (1008, 289, 1371, 3330, .213, 1)), 'GI_WeaponR'),
    'polearm': (((1047, 139, 895, 2592, .165, .384), (1048, 169, 1007, 2992, .124, .351), (1049, 456, 1755, 3460, .393, 1)), 'GI_WeaponR'),
    'catalyst': (((1036, 133, 401, 2658, .135, .45), (1037, 254, 645, 2636, .218, .42), (1038, 627, 1209, 3000, .109, 1)), 'GI_WeaponR'),
    'bow': (((1033, 185, 544, 2011, .139, .603), (1034, 214, 622, 2180, .092, .525), (1035, 330, 736, 2400, .114, 1)), 'GI_WeaponL'),
    'dual': (((1053, 117, 539, 3146, .132, .27), (1054, 254, 676, 3116, .186, .418), (1055, 500, 1221, 3500, .184, 1)), 'GI_WeaponR'),
    'fists': (((1042, 126, 508, 3508, .06, .329), (1043, 129, 595, 3398, .121, .317), (1044, 266, 809, 3410, .07, 1)), 'GI_HandR')}
# Way of holding -> the clip it starts with (animation, how much of it, ms), the one that loops (animation, ms), those after letting go,
# and when it fires, when the player may move again and for how long that holds.
HELD = {'hold': ((1018, 1, 50), (1019, 1000), (1020, 1021), 250, 494, 957), 'aim': ((1030, .4, 183), (1031, 2490), (1032,), 65, 300, 600)}
STRIKE = ('damage', 'coefficient', 'radius_m', 'angle_deg', 'height_m', 'forward_m', 'effect', 'level')
LEVELS = {'none': '无效果', 'light': '轻颤', 'heavy': '击退受击', 'launch': '挑飞'}


def strike(spec: Any, label: str, *, everyone: bool = False) -> str:
    """One swing: a sector in front of whoever swings (or a full circle)."""
    row = keys(spec, STRIKE, (), label)
    damage = real(row.get('damage', 0), label + '.damage')
    times = real(row.get('coefficient', 0 if damage else 1), label + '.coefficient', 0, 1000)
    radius, height = real(row.get('radius_m', 3), label + '.radius_m', 0, 100, above=True), real(row.get('height_m', 3), label + '.height_m', 0, 100, above=True)
    angle = real(row.get('angle_deg', 120), label + '.angle_deg', 0, 360, above=True)
    effect = look_up('effect', row['effect'], label + '.effect') if 'effect' in row else 1
    level = one_of(row.get('level', 'light'), LEVELS, label + '.level')
    zero, one = '(0.0, 0.0, 0.0)', 1.0
    return (f'特定位置打攻击盒(self.game, 目标阵营筛选="敌对阵营", 位置=获取实体位置(self.game, 实体=自身实体), 旋转=获取实体旋转(self.game, 实体=自身实体), '
            f'伤害系数={times!r}, 伤害增量={damage!r}, 触发类型="每个实体只触发一次", 命中场景特效=2, 攻击盒类型="扇形", 攻击盒为扇形时的高度={height!r}, '
            f'攻击盒为扇形时的扇角度={angle!r}, 攻击盒为扇形时的扇半径={radius!r}, 攻击盒为扇形时的内半径=0.0, 攻击盒为扇形时的检测方向="由内向外", 攻击层筛选="只命中受击盒", '
            f'元素类型="元素类型_无", 元素攻击强效=0.0, 打击类型="默认", 攻击类型="近战攻击", 打断值=100.0, 是否是绝对伤害=False, 命中特效={effect}, 受击击退朝向="攻击者与受击点的连线", '
            f'是否屏蔽伤害跳字=False, 命中场景特效偏移={zero}, 命中场景特效旋转={zero}, 命中场景特效缩放={one}, 命中特效偏移={zero}, 命中特效旋转={zero}, 命中特效缩放={one}, '
            f'本次攻击的仇恨倍率=1.0, 本次攻击的仇恨增量=0, 受击等级="{level}", 命中水平冲量=100.0, 命中垂直冲量=100.0)')


def shoot(element: str, point: str, *, aimed: bool = False) -> list[str]:
    """Send a flying element the way whoever shoots is facing, or at what the camera looks at."""
    if aimed:
        return [f'出手位置: "三维向量" = 三维向量加法(self.game, 三维向量1=获取目标挂接点位置(self.game, 目标实体=自身实体, 挂接点名称="{point}"), 三维向量2=(0.0, 1.2, 0.0))',
                '瞄准 = 镜头朝向检测数据(self.game, 目标类型="敌对阵营", 出射位置=出手位置, 最近距离=0.5, 最远距离=100.0)',
                f'定点发射投射物(self.game, 投射物的元件ID=native_id({json.dumps("template:" + element, ensure_ascii=False)}), 创建位置=出手位置, 创建旋转=瞄准.目标旋转, '
                '投射物阵营=查询实体阵营(self.game, 目标实体=自身实体))']
    return [f'定点发射投射物(self.game, 投射物的元件ID=native_id({json.dumps("template:" + element, ensure_ascii=False)}), '
            f'创建位置=获取目标挂接点位置(self.game, 目标实体=自身实体, 挂接点名称="{point}"), 创建旋转=获取实体旋转(self.game, 实体=自身实体), '
            '投射物阵营=查询实体阵营(self.game, 目标实体=自身实体))']


class Systems:
    """Turns the sections into native operations. `take` copies a file of the creator's into source/."""

    def __init__(self, game: dict[str, Any], out: Path, take, fresh, earlier: Path | None = None):
        self.game, self.out, self.take, self.fresh, self.earlier = game, out, take, fresh, earlier
        self.before: list[dict[str, Any]] = []   # operations that come before the behaviours of elements
        self.after: list[dict[str, Any]] = []    # and after them
        self.names: dict[str, Any] = {kind: set() for kind in ('currency', 'item', 'shop', 'status', 'path', 'skill', 'environment', 'camera', 'leaderboard', 'achievement',
                                                         'score_group')}
        self.names['card_selector'] = {}
        self.names['team'] = {}
        self.creatures: list[str] = []
        self.slots: list[tuple[str, str]] = []
        self.starts: list[tuple[list[int], list[float], list[float]]] = []
        self.teams: list[list[int]] = []
        self.shells = 0
        self.riding: dict[str, bool] = {}        # camera key -> whether it rides on an object
        self.used: list[tuple[str, Any, str]] = []   # items with something to do when used
        self.dropped: dict[str, str] = {}        # item key -> the element it lies on the ground as

    def key(self, row: Any, kind: str, label: str) -> str:
        from game_build import _key

        if not isinstance(row, dict) or 'key' not in row:
            raise ValueError(f'{label} 须写 key')
        name = _key(row['key'], label + '.key')
        if name in self.names[kind]:
            raise ValueError(f'{label}：名字 {name} 重复')
        return name

    def graph(self, name: str, category: str, body: str, key: str) -> str:
        """Write a client graph file and the operation that puts it into the level."""
        name = self.fresh(name)
        relative = f"logic/client/{hashlib.sha256(key.encode('utf-8')).hexdigest()[:10]}.py"
        path = self.out / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_heading(name, category) + f'class {_class(name)}:\n' + body, encoding='utf-8')
        self.before.append({'op': 'add_graph', 'source': relative, 'key': key})
        return name

    def own_graph(self, value: str, category: str, key: str, label: str) -> str:
        """A client graph the creator wrote."""
        from miliastra.native.graph_file import heading_of

        relative = self.take(value, label, self.out / 'logic')
        head = heading_of((self.out / relative).read_text(encoding='utf-8'))
        if head.get('graph_type') != 'client' or head.get('graph_category') != category or not head.get('graph_name'):
            raise ValueError(f'{label} 须是 graph_type: client、graph_category: {category} 的节点图，并写 graph_name')
        self.before.append({'op': 'add_graph', 'source': relative, 'key': key})
        return head['graph_name']

    def pictures(self, wanted: list[tuple[Any, str, Any, Any]]) -> list[dict[str, Any]]:
        """Picture files taken apart into interface shapes. One taken apart the same way for the previous build is used again."""
        from concurrent.futures import ThreadPoolExecutor

        from miliastra.native.pictures import look, pair
        from miliastra.native.ui_preview import render

        made, files, jobs = self.out / 'pictures', [], {}
        for value, label, size, shapes in wanted:
            source = self.out / self.take(value, label, made)
            size = pair(size, label + ' 的 size', positive=True) if size else None
            if shapes is not None:
                whole(shapes, label + ' 的 shapes', 1, 1000)
            said = {'sha256': sha(source.read_bytes()), 'size': size, 'shapes': shapes}
            name = sha(canonical(said).encode())[:16] + '.json'
            files.append(made / name)
            held = self.earlier / 'pictures' / name if self.earlier else None
            if held is not None and held.is_file():
                write_json(made / name, read_json(held))
            elif name not in jobs:
                jobs[name] = (source, label, said)

        def work(job: tuple[Path, str, dict[str, Any]]) -> dict[str, Any]:
            source, label, said = job
            try:
                return {**said, 'drawing': look(source, said['size'], said['shapes'])}
            except (ValueError, OSError) as exc:
                raise ValueError(f'{label}：{exc}') from exc

        with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
            for name, result in zip(jobs, pool.map(work, jobs.values())):
                write_json(made / name, result)
        drawings = [read_json(path)['drawing'] for path in files]
        for path, drawing in zip(files, drawings):
            render(drawing).save(path.with_suffix('.png'))
        return drawings

    # ---- the round and who plays ----

    def players(self, players: dict[str, Any]) -> None:
        if 'count' in players:
            row = keys(players['count'], ('min', 'max'), ('max',), 'players.count')
            most = whole(row['max'], 'players.count.max', 1, 16)
            self.before.append({'op': 'set_native_player_group', 'min_players': whole(row.get('min', 1), 'players.count.min', 1, most), 'max_players': most})
        if 'class' in players:
            row = keys(players['class'], (*NUMBERS, *MOVES, 'camera'), (), 'players.class')
            parts = {name: {k: row[k] for k in group if k in row} for name, group in (('attributes', NUMBERS), ('movement', MOVES))}
            look = {}
            if 'camera' in row:
                if self.riding.get(row['camera'], True):
                    raise ValueError(f"players.class.camera：cameras 里没有叫 {row['camera']} 的镜头，或它是跟着物件的镜头")
                look['camera_id'] = {'ref': 'camera:' + row['camera']}
            self.before.append({'op': 'set_native_class', **{k: v for k, v in parts.items() if v}, **look})
        if 'revive' in players:
            keys(players['revive'], REVIVE, (), 'players.revive')
            self.before.append({'op': 'set_native_revive', 'player_template_id': PLAYER, **players['revive']})
        if 'teams' in players:
            teams = listed(players['teams'], 'players.teams', 16)
            for n, team in enumerate(teams, 1):
                keys(team, ('name', 'players', 'spawn'), ('name', 'players'), f'players.teams[{n}]')
                self.names['team'][team['name']] = n
                self.teams.append(team['players'])
                if 'spawn' in team:
                    spot = keys(team['spawn'], ('position_m', 'rotation_deg'), ('position_m',), f'players.teams[{n}].spawn')
                    self.starts.append((team['players'], spot['position_m'], spot.get('rotation_deg', [0, 0, 0])))
            if TEAM not in {v.get('name') for v in players.get('variables', []) if isinstance(v, dict)}:
                self.before.append({'op': 'add_native_variables', 'template_id': PLAYER, 'variables': [{'name': TEAM, 'type': 'integer', 'default': 0}]})
            self.before.append({'op': 'set_native_teams', 'teams': [{k: t[k] for k in ('name', 'players')} for t in teams]})
        for n, item in enumerate(listed(players['skills'], 'players.skills', 4) if 'skills' in players else (), 1):
            row = {'skill': item} if isinstance(item, str) else keys(item, ('skill', 'slot'), ('skill',), f'players.skills[{n}]')
            slot = whole(row.get('slot', n), f'players.skills[{n}].slot', 1, 4)
            if row['skill'] not in self.names['skill']:
                raise ValueError(f"players.skills[{n}]：skills 里没有 {row['skill']}")
            if any(taken == SLOTS[slot - 1] for _, taken in self.slots):
                raise ValueError(f'players.skills[{n}]：技能槽 {slot} 已经放了别的技能')
            self.slots.append((row['skill'], SLOTS[slot - 1]))

    def level(self, spec: dict[str, Any]) -> None:
        keys(spec, ('variables', 'ranking', 'settle_by', 'start_hour', 'minutes_per_second'), (), 'level')
        changes = {k: spec[k] for k in ('start_hour', 'minutes_per_second', 'settle_by', 'ranking') if k in spec}
        if 'teams' in self.game.get('players', {}):
            changes.setdefault('settle_by', 'team')
        if changes:
            self.before.append({'op': 'set_level_settings', **changes})

    # ---- what the player sees through, and what stays after the round ----

    def cameras(self, spec: Any) -> None:
        for n, item in enumerate(listed(spec, 'cameras', 50), 1):
            name = self.key(item, 'camera', f'cameras[{n}]')
            keys(item, ('key', *LOOK), ('key',), f'cameras[{n}]')
            self.names['camera'].add(name)
            self.riding[name] = item.get('mode') == 'object'
            self.before.append({'op': 'native_camera', 'name': name, **item})

    def records(self, spec: dict[str, Any]) -> None:
        keys(spec, ('leaderboards', 'achievements', 'score_groups', 'in_rooms'), (), 'records')
        if 'leaderboards' in spec and 'score_groups' in spec:
            raise ValueError('records：排行榜 leaderboards 和竞技段位 score_groups 在一个关卡里只能用一种')
        rooms = {'in_rooms': spec['in_rooms']} if 'in_rooms' in spec else {}
        for section, kind, options, needed in (
                ('leaderboards', 'leaderboard', ('shows', 'first', 'priority', 'resets'), ()),
                ('achievements', 'achievement', ('goal', 'description', 'rarity'), ()),
                ('score_groups', 'score_group', ('win', 'lose', 'draw', 'escape', 'players'), ('win', 'lose'))):
            for n, item in enumerate(listed(spec[section], f'records.{section}', 100) if section in spec else (), 1):
                name = self.key(item, kind, f'records.{section}[{n}]')
                keys(item, ('key', *options), ('key', *needed), f'records.{section}[{n}]')
                self.names[kind].add(name)
                self.before.append({'op': 'native_' + kind, 'name': name, **item, **rooms})

    # ---- things to own ----

    def economy(self, spec: dict[str, Any], elements: set[str]) -> None:
        keys(spec, ('currencies', 'items', 'equipment', 'slots', 'shops', 'start', 'capacity'), (), 'economy')
        rows, worn, statuses = [], [], []
        look = ('name', 'icon', 'description', 'rarity', 'drop')
        plain = {'currencies': ('currency', ('name', 'icon')), 'items': ('item', (*look, 'max_stack', 'on_use', 'cooldown_seconds', 'auto_use')),
                 'equipment': ('item', (*look, 'type', 'stats', 'status', 'text')), 'shops': ('shop', ('name', 'sell', 'buy'))}
        for section, (kind, options) in plain.items():
            for n, item in enumerate(spec.get(section, []), 1):
                label = f'economy.{section}[{n}]'
                name = self.key(item, kind, label)
                keys(item, ('key', *options), ('key', 'type') if section == 'equipment' else ('key',), label)
                self.names[kind].add(name)
                row = {('icon_id' if k == 'icon' else k): v for k, v in item.items() if k not in ('on_use', 'drop', 'type', 'stats', 'status', 'text')}
                if 'on_use' in item:
                    row['usable'] = True
                    self.used.append((name, item['on_use'], label))
                elif {'cooldown_seconds', 'auto_use'} & set(item):
                    raise ValueError(f'{label}：cooldown_seconds 和 auto_use 要和 on_use（使用时做什么）一起写')
                if 'drop' in item:
                    if item['drop'] not in elements or item['drop'] in self.dropped.values():
                        raise ValueError(f"{label}.drop：场景里没有叫 {item['drop']} 的元件，或它已经是别的道具的掉落物")
                    self.dropped[name] = item['drop']
                if section == 'equipment':
                    worn.append((name, item, row, label))
                for side in ('sell', 'buy'):
                    if side in row:
                        row[side] = [{**offer, 'item': {'ref': f"item:{offer.get('item')}"}, 'currency': {'ref': f"currency:{offer.get('currency')}"}}
                                     for offer in listed(row[side], f'{label}.{side}', 100)]
                rows.append({'kind': kind, **row})
        if not rows:
            raise ValueError('economy 至少写一种 currencies、items 或 equipment')
        # What is worn gives its wearer a status; the plugin makes that status from the numbers.
        types = list(dict.fromkeys(words(item['type'], label + '.type', 20) for _, item, _, label in worn))
        extra = [{'kind': 'equipment_type', 'key': name} for name in types]
        for name, item, row, label in worn:
            affixes = []
            if 'stats' in item:
                stats = keys(item['stats'], tuple(WORN), (), label + '.stats')
                statuses.append({'op': 'native_unit_status', 'key': f'{name}·属性', 'name': f'{name}·属性', 'effects': stats})
                shown = '，'.join(f"{WORN[k]}{v:+g}{'%' if k.endswith('_percent') else ''}" for k, v in stats.items())
                affixes.append((f'{name}·属性', {'status_id': {'ref': f'status:{name}·属性'}, 'text': item.get('text', shown)}))
            if 'status' in item:
                if item['status'] not in self.names['status']:
                    raise ValueError(f"{label}.status：statuses 里没有 {item['status']}")
                if 'text' not in item and 'stats' not in item:
                    raise ValueError(f'{label}：带 status 的装备要写 text（告诉玩家它有什么用）')
                affixes.append((f'{name}·效果', {'status_id': {'ref': f"status:{item['status']}"}, 'text': item.get('text', item['status'])}))
            extra += [{'kind': 'affix', 'key': key, **made} for key, made in affixes]
            row['equipment'] = {'type': {'ref': f"equipment_type:{item['type']}"}, 'affixes': [{'ref': 'affix:' + key} for key, _ in affixes]}
        counts = keys(spec.get('slots', {}), tuple(types), (), 'economy.slots')
        start = spec.get('start', {})
        unknown = set(start) - self.names['currency'] - self.names['item']
        if unknown:
            raise ValueError(f"economy.start：没有叫 {'、'.join(sorted(unknown))} 的货币或道具")
        self.before += statuses
        if extra:
            slots = [{'type': {'ref': 'equipment_type:' + name}, 'name': name} for name in types for _ in range(whole(counts.get(name, 1), f'economy.slots.{name}', 1, 10))]
            self.before.append({'op': 'economy_config', 'resources': extra})
            self.before.append({'op': 'economy_config', 'resources': [{'kind': 'equipment_slots', 'key': '装备栏', 'slots': slots}]})
            self.before.append({'op': 'native_economy_binding', 'kind': 'equipment_slots', 'section': 4, 'entity_id': CHARACTER, 'resource_id': {'ref': 'equipment_slots:装备栏'}})
        # A shop names items and currencies made just before it, so it waits for its own operation.
        self.before.append({'op': 'economy_config', 'resources': [{'kind': 'backpack', 'key': '背包', 'capacity': whole(spec.get('capacity', 20), 'economy.capacity', 1, 999)},
                                                                  *(row for row in rows if row['kind'] != 'shop')]})
        shops = [row for row in rows if row['kind'] == 'shop']
        if shops:
            self.before.append({'op': 'economy_config', 'resources': shops})
        # The character carries the backpack: that is who items and currencies are given to.
        self.before.append({'op': 'native_economy_binding', 'kind': 'backpack', 'section': 4, 'entity_id': CHARACTER, 'resource_id': {'ref': 'backpack:背包'},
                            'holdings': [{'resource_id': {'ref': f"{'currency' if name in self.names['currency'] else 'item'}:{name}"},
                                          'amount': whole(amount, f'economy.start.{name}', 1)} for name, amount in start.items()]})
        self.before += [{'op': 'native_pickup', 'key': name, 'template_id': {'ref': 'template:' + element}, 'item_id': {'ref': 'item:' + name}}
                        for name, element in self.dropped.items()]

    def loot(self, spec: Any, ref: dict[str, str], label: str) -> dict[str, Any]:
        """What a unit leaves on the ground when it goes down."""
        rows = [(name, whole(amount, f'{label}.{name}', 1, 999)) for name, amount in keys(spec, tuple(sorted(self.dropped)), (), label).items()]
        if not rows:
            raise ValueError(f'{label} 写 {{"道具": 数量}}，道具要先在 economy 里写 drop（掉在地上的样子）')
        return {'op': 'native_economy_binding', 'kind': 'loot', 'section': 4, 'entity_id': ref, 'drop_template_id': {'ref': 'pickup_template:' + rows[0][0]},
                'holdings': [{'resource_id': {'ref': 'item:' + name}, 'amount': amount} for name, amount in rows]}

    def parts(self, item: dict[str, Any], label: str, key: str) -> dict[str, Any]:
        """The components of a behaviour with names of effects, sounds and cameras turned into what the level holds."""
        made = element_parts(item, label)

        def look(row: Any, kind: str, where: str) -> dict[str, Any]:
            row = {'effect': row} if type(row) in (str, int) else keys(row, ('effect', *EFFECT[1:]), ('effect',), where)
            return {'id': look_up(kind, row['effect'], where + '.effect'), **{k: v for k, v in row.items() if k != 'effect'}}

        if 'effects' in item:
            made['effects'] = [look(row, 'loop', f'{label}.effects[{n}]') for n, row in enumerate(listed(item['effects'], label + '.effects'), 1)]
        if 'hit_effects' in item:
            made['hit_effects'] = {state: look(row, 'effect', f'{label}.hit_effects.{state}')
                                   for state, row in keys(item['hit_effects'], tuple(HIT_EFFECTS), (), label + '.hit_effects').items()}
        if 'sounds' in item:
            made['sounds'] = []
            for n, row in enumerate(listed(item['sounds'], label + '.sounds'), 1):
                if not isinstance(row, dict) or 'sound' not in row:
                    raise ValueError(f'{label}.sounds[{n}] 要写 sound（音效的名字或编号）')
                made['sounds'].append({'id': look_up('sound', row['sound'], f'{label}.sounds[{n}].sound'), **{k: v for k, v in row.items() if k != 'sound'}})
        if 'camera' in item:
            if not self.riding.get(item['camera'], False):
                raise ValueError(f"{label}.camera：cameras 里没有叫 {item['camera']}、mode 为 object 的镜头")
            made['camera'] = {'camera_id': {'ref': 'camera:' + item['camera']}, 'name': item['camera']}
        if 'scan' in item:
            spec = keys(item['scan'], ('icon', 'range_m', 'view', 'effects'), (), label + '.scan')
            tag = {('icon_id' if k == 'icon' else k): v for k, v in spec.items() if k != 'effects'}
            if 'effects' in spec:
                tag['effects'] = {state: look(row, 'loop', f'{label}.scan.effects.{state}') for state, row in spec['effects'].items()}
            self.before.append({'op': 'native_scan_tag', 'key': key, 'name': key, **tag})
            made['scan_tags'] = [{'ref': 'scan_tag:' + key}]
        return made

    # ---- statuses, paths, skies ----

    def statuses(self, spec: Any) -> None:
        for n, item in enumerate(listed(spec, 'statuses', 200), 1):
            name = self.key(item, 'status', f'statuses[{n}]')
            keys(item, ('key', 'name', 'seconds', 'stack_limit', 'effects'), ('key', 'effects'), f'statuses[{n}]')
            effects = dict(item['effects']) if isinstance(item['effects'], dict) else item['effects']
            if isinstance(effects, dict) and 'effect' in effects:
                shown = effects['effect'] if isinstance(effects['effect'], dict) else {'id': effects['effect']}
                effects['effect'] = {**shown, 'id': look_up('effect', shown.get('id'), f'statuses[{n}].effects.effect')}
            self.names['status'].add(name)
            self.before.append({'op': 'native_unit_status', 'name': name, **item, 'effects': effects})

    def paths(self, spec: Any) -> None:
        for n, item in enumerate(listed(spec, 'paths', 100), 1):
            name = self.key(item, 'path', f'paths[{n}]')
            keys(item, ('key', 'name', 'points'), ('key', 'points'), f'paths[{n}]')
            self.names['path'].add(name)
            self.before.append({'op': 'native_path', 'name': name, **item})

    def skies(self, spec: Any) -> None:
        for n, item in enumerate(listed(spec, 'skies', 50), 1):
            name = self.key(item, 'environment', f'skies[{n}]')
            self.names['environment'].add(name)
            self.before.append({'op': 'native_sky', 'name': name, **item})

    def surroundings(self, sky: Any, lights: Any) -> None:
        """The sky the level opens under, and lights standing in the scene."""
        if sky is not None:
            self.before.append({'op': 'native_sky', **keys(sky, SKY_WORDS, (), 'scene.environment.sky')})
        for n, light in enumerate(listed(lights, 'scene.environment.lights', 100) if lights is not None else (), 1):
            row = keys(light, ('name', 'position_m', 'radius_m', 'range_m', 'intensity'), ('position_m',), f'scene.environment.lights[{n}]')
            self.before.append({'op': 'add_point_light', 'name': f'灯{n}', **row})

    # ---- skills ----

    def cast(self, spec: dict[str, Any], label: str, elements: set[str], title: str, key: str, tell: tuple[str, str], *, aimed: bool = False) -> str:
        """The graph of one moment of a skill: the creator's own, or one written from hit, shoot and effect."""
        if 'graph' in spec:
            if {'hit', 'shoot', 'effect'} & set(spec):
                raise ValueError(f'{label} 写自己的技能图 graph，或写 hit、shoot、effect 让插件生成，二选一')
            return self.own_graph(spec['graph'], 'skill', key, label + '.graph')
        lines = []
        if 'effect' in spec:
            lines.append(f"播放限时特效(self.game, 特效资产配置ID={look_up('effect', spec['effect'], label + '.effect')}, 位置=获取实体位置(self.game, 实体=自身实体), "
                         '旋转=获取实体旋转(self.game, 实体=自身实体), 缩放倍率=1.0, 是否播放默认音效=True)')
        if 'hit' in spec:
            lines.append(strike(spec['hit'], label + '.hit'))
        if 'shoot' in spec:
            if spec['shoot'] not in elements:
                raise ValueError(f"{label}.shoot：场景里没有叫 {spec['shoot']} 的元件")
            lines += shoot(spec['shoot'], 'GI_RootNode', aimed=aimed)
        # The rules of the game hear of every use by the skill's key.
        body = '    def on_节点图开始(self):\n' + ('        自身实体: "实体" = 获取自身实体(self.game)\n' if lines else '')
        body += ''.join(f'        {line}\n' for line in lines)
        body += f'        通知服务器节点图(self.game, 字符串1={json.dumps(tell[0], ensure_ascii=False)}, 字符串2={json.dumps(tell[1], ensure_ascii=False)}, 字符串3="")\n'
        return self.graph(title, 'skill', body, key)

    def skills(self, spec: Any, elements: set[str]) -> None:
        for n, item in enumerate(listed(spec, 'skills', 50), 1):
            label = f'skills[{n}]'
            name = self.key(item, 'skill', label)
            keys(item, ('key', 'name', *CASTS, 'animations', 'at_ms', 'hold', 'aim', 'combo', 'held', 'cooldown_seconds', 'charges', 'in_air', 'icon', 'note', 'target'),
                 ('key',), label)
            self.names['skill'].add(name)
            ways = [k for k in ('animations', 'hold', 'aim', 'combo') if k in item]
            if len(ways) > 1:
                raise ValueError(f"{label}：{'、'.join(ways)} 只写一种")
            if 'held' in item and ways not in (['hold'], ['aim'], ['combo']):
                raise ValueError(f'{label}.held（手里拿的东西）只用于 hold、aim 和 combo')
            settings = {k: item[k] for k in ('cooldown_seconds', 'charges', 'in_air', 'icon', 'note', 'target') if k in item}
            if ways == ['combo']:
                settings.update(self.combo(item, name, label, elements))
            elif ways in (['hold'], ['aim']):
                settings.update(self.held_down(item, ways[0], name, label, elements))
            else:
                graph = self.cast({k: item[k] for k in CASTS if k in item}, label, elements, f'技能·{name}', f'skill·{name}', (name, ''))
                if ways:
                    clips = listed(item['animations'], label + '.animations', 10)
                    settings.update(clips=clips, events=[{'graph': graph, 'at_ms': real(item.get('at_ms', 0), label + '.at_ms', 0, 600000)}])
                else:
                    settings['graph'] = graph
            self.before.append({'op': 'native_skill', 'key': name, 'name': item.get('name', name), **settings})

    def in_hand(self, item: dict[str, Any], label: str, usual: str, spans: list[tuple[int, float]]) -> dict[str, Any]:
        """What the character holds while the skill goes on: a looping effect that looks like a weapon."""
        if 'held' not in item:
            return {}
        row = {'effect': item['held']} if type(item['held']) in (str, int) else keys(item['held'], ('effect', 'at', 'scale'), ('effect',), label + '.held')
        ident = look_up('loop', row['effect'], label + '.held')
        return {'effects': [{'id': ident, 'at': row.get('at', usual), 'scale': row.get('scale', 1), 'clip': clip, 'ms': ms} for clip, ms in spans]}

    def combo(self, item: dict[str, Any], name: str, label: str, elements: set[str]) -> dict[str, Any]:
        """连招: every press goes on to the next swing of one weapon, and a pause starts again from the first."""
        spec = keys(item['combo'], ('weapon', 'steps'), ('weapon',), label + '.combo')
        if spec['weapon'] not in WEAPONS:
            raise ValueError(f"{label}.combo.weapon 须是 {'、'.join(WEAPONS)} 之一")
        swings, usual = WEAPONS[spec['weapon']]
        shared = {k: item[k] for k in CASTS if k in item}
        if ('steps' in spec) == bool(shared):
            raise ValueError(f'{label}：每一下都一样时写 hit、shoot、effect 或 graph；各不相同时写 combo.steps')
        steps = listed(spec['steps'], label + '.combo.steps', len(swings)) if 'steps' in spec else [shared] * len(swings)
        one = None if 'steps' in spec else self.cast(shared, label, elements, f'技能·{name}', f'skill·{name}', (name, ''))
        clips, events, free, windows, spans = [], [], [], [], []
        for n, (step, (animation, at_ms, free_ms, length, opens, back)) in enumerate(zip(steps, swings), 1):
            where = f'{label}.combo.steps[{n}]'
            keys(step, (*CASTS, 'at_ms'), (), where)
            graph = one or self.cast({k: step[k] for k in CASTS if k in step}, where, elements, f'技能·{name}·{n}', f'skill·{name}·{n}', (name, str(n)))
            clips.append({'animation': animation, 'slot': n})
            events.append({'graph': graph, 'clip': n, 'at_ms': real(step.get('at_ms', at_ms), where + '.at_ms', 0, length)})
            free += [{'clip': n, 'start_ms': free_ms, 'ms': length - free_ms, 'by': by} for by in ('moving', 'others')]
            windows.append({'clip': n, 'open': opens, **({'back': back} if n < len(steps) else {})})
            spans.append((n, length))
        return {'mode': 'combo', 'clips': clips, 'events': events, 'free': free, 'windows': windows, **self.in_hand(item, label, usual, spans)}

    def held_down(self, item: dict[str, Any], mode: str, name: str, label: str, elements: set[str]) -> dict[str, Any]:
        """长按 and 瞄准: something happens when the button is let go."""
        options = ('longest_seconds', 'charged') if mode == 'hold' else ('longest_seconds', 'charged', 'fov_deg', 'offset_m', 'can_move')
        spec = keys({} if item[mode] is True else item[mode], options, (), f'{label}.{mode}')
        longest = real(spec.get('longest_seconds', 10), f'{label}.{mode}.longest_seconds', .5, 60)
        begin, loop, release, at_ms, free_ms, free_for = HELD[mode]
        (first, part, first_ms), (second, loop_ms) = begin, loop
        rounds = longest * 1000 / loop_ms
        casts = [({k: item[k] for k in CASTS if k in item}, label, '', 1.0)]
        if 'charged' in spec:
            more = keys(spec['charged'], ('after_seconds', *CASTS), ('after_seconds',), f'{label}.{mode}.charged')
            after = real(more['after_seconds'], f'{label}.{mode}.charged.after_seconds', 0, longest, above=True) / longest
            if after >= 1:
                raise ValueError(f'{label}.{mode}.charged.after_seconds 要小于 longest_seconds（最长按多久，现在是 {longest:g} 秒）')
            casts = [(*casts[0][:3], after), ({k: more[k] for k in CASTS if k in more}, f'{label}.{mode}.charged', '·蓄满', 1.0)]
        clips = [{'animation': first, 'portion': part, 'slot': 0}, {'animation': second, 'portion': rounds, 'slot': 1}]
        events, branches, free = [], [], []
        for n, (made, where, tail, until) in enumerate(casts, 1):
            graph = self.cast(made, where, elements, f'技能·{name}{tail}', f'skill·{name}{tail}', (name, '蓄满' if tail else ''), aimed=mode == 'aim')
            at = len(clips) + 1
            clips += [{'animation': animation, 'slot': k, 'branch': n} for k, animation in enumerate(release, 2)]
            events.append({'graph': graph, 'clip': at, 'at_ms': real(item.get('at_ms', at_ms), label + '.at_ms', 0, 600000)})
            branches.append({'name': '蓄满' if tail else '松手', 'until': until})
            free += [{'clip': at, 'start_ms': free_ms, 'ms': free_for, 'by': by} for by in ('moving', 'others')]
        held_ms = first_ms + longest * 1000
        return {'mode': mode, 'clips': clips, 'events': events, 'branches': branches, 'free': free, **self.in_hand(item, label, 'GI_WeaponR', [(1, held_ms)]),
                **({'aim': {'ms': held_ms, **{k: spec[k] for k in ('fov_deg', 'offset_m') if k in spec}}, 'can_move': spec.get('can_move', True)} if mode == 'aim' else {})}

    # ---- creatures ----

    def enemies(self, spec: Any, elements: set[str]) -> None:
        from miliastra.native.creatures import animation_of, animations, model_of

        for n, item in enumerate(listed(spec, 'creatures', 100), 1):
            label = f'creatures[{n}]'
            name = item.get('key') if isinstance(item, dict) else None
            keys(item, ('key', 'name', 'creature', 'scale', 'health', 'attack', 'defence', 'attacks', 'idle', 'chase', 'senses', 'placed', 'loot'), ('key', 'creature'), label)
            if name in elements or name in self.creatures:
                raise ValueError(f'{label}：名字 {name} 和别的元件或造物重复')
            self.creatures.append(name)
            asset = model_of(item['creature'], label + '.creature')
            skills, fight = [], []
            attacks = listed(item['attacks'], label + '.attacks', 5) if 'attacks' in item else []
            for k, attack in enumerate(attacks, 1):
                where = f'{label}.attacks[{k}]'
                keys(attack, ('animation', 'at_ms', 'range_m', 'cooldown_seconds', 'shoot', *STRIKE), (), where)
                known = animations().get(asset, {})
                chosen = attack.get('animation') or next((a for a in known if '攻击' in a), None)
                if chosen is None:
                    raise ValueError(f'{where} 要写 animation（攻击动作的名字或编号）')
                clip = animation_of(asset, chosen, where + '.animation')
                seconds = next((s for i, s, _ in known.values() if i == clip), 2)
                blow = shoot(attack['shoot'], 'GI_RootNode') if 'shoot' in attack else [strike({k2: v for k2, v in attack.items() if k2 in STRIKE}, where)]
                if 'shoot' in attack and attack['shoot'] not in elements:
                    raise ValueError(f"{where}.shoot：场景里没有叫 {attack['shoot']} 的元件")
                graph = self.graph(f'{name}·攻击{k}', 'creation_skill', '    def on_节点图开始(self):\n        自身实体: "实体" = 获取自身实体(self.game)\n'
                                   + ''.join(f'        {line}\n' for line in blow), f'{name}·攻击{k}')
                skill = f'{name}·攻击{k}'
                self.before.append({'op': 'native_skill', 'key': skill, 'name': skill, 'creature': asset, 'clips': [clip],
                                    'events': [{'graph': graph, 'at_ms': real(attack.get('at_ms', round(seconds * 400)), where + '.at_ms', 0, 600000)}]})
                skills.append({'skill_id': {'ref': 'creature_skill:' + skill}, 'cooldown_seconds': attack.get('cooldown_seconds', 3)})
                reach = real(attack.get('range_m', 15 if 'shoot' in attack else max(1, attack.get('radius_m', 3) - .5)), where + '.range_m', 0, 200, above=True)
                fight.append(self.unless(f'if 查询自身距离目标的距离(self.game) <= {reach!r}:', [f'执行技能(self.game, 是否执行=True, 技能序号={k})']))
            idle, patrols = self.idle(item.get('idle', 'stand'), label + '.idle')
            still = self.graph(f'{name}·平时', 'creation_status', self.cases([idle]), f'{name}·平时')
            chase = keys(item.get('chase', {}), ('pace', 'stop_m'), (), label + '.chase')
            if attacks:
                pace = one_of(chase.get('pace', 'run'), {'walk': '走', 'run': '跑'}, label + '.chase.pace')
                near = real(chase.get('stop_m', 2), label + '.chase.stop_m', 0, 100, above=True)
                fight.append(self.unless(f'if 查询自身距离目标的距离(self.game) > {near + 1!r}:', [
                    f'战术_地面追击(self.game, 是否执行=True, 触发追击的最小距离={near + 1!r}, 触发追击的最大距离=60.0, 停止追击距离={near!r}, 外圈追击速度="{pace}", 内圈半径=1.0, '
                    f'内圈追击速度="{pace}", 单次追击持续时间=999.0, 战术实例冷却时间=0.5, 是否可以打断技能=False)'], [
                    '战术_旋转朝向目标实体(self.game, 是否执行=True, 目标实体=获取目标实体(self.game), 水平旋转角速度=120.0, 是否使用旋转动画=True)']))
                battle = self.graph(f'{name}·战斗', 'creation_status', self.cases(fight), f'{name}·战斗')
            switch = lambda graph: (f'切换自身执行状态(self.game, 是否执行=True, 状态节点图配置ID=native_id({json.dumps("graph:" + graph, ensure_ascii=False)}), 自主逻辑参数序号=1)')
            choice = [switch(f'{name}·平时')] if not attacks else [
                'if 查询自身是否处于交战中(self.game):', '    ' + switch(f'{name}·战斗'), 'else:', '    ' + switch(f'{name}·平时')]
            mind = self.graph(f'{name}·决策', 'creation_decision', self.cases([choice]), f'{name}·决策')
            senses = dict(item.get('senses', {}))
            self.before.append({'op': 'native_creature', 'key': name, 'name': item.get('name', name), 'creature': asset, 'decision_graph': mind,
                                **{k: item[k] for k in ('scale', 'health', 'attack', 'defence') if k in item}, **({'skills': skills} if skills else {}),
                                **({'senses': senses} if senses else {}), **({'patrols': patrols} if patrols else {})})
            self.names_of(4, 'template:' + name, name)
            if 'loot' in item:
                self.before.append(self.loot(item['loot'], {'ref': 'template:' + name}, label + '.loot'))
            placed = [{'key': spot['key'] if 'key' in spot else f'{name}{k}', 'name': f"{item.get('name', name)}{k}", 'template_id': {'ref': 'template:' + name},
                       **{p: spot[p] for p in ('position_m', 'rotation_deg') if p in keys(spot, ('key', 'position_m', 'rotation_deg'), ('position_m',), f'{label}.placed[{k}]')}}
                      for k, spot in enumerate(listed(item['placed'], label + '.placed', 200) if 'placed' in item else (), 1)]
            if placed:
                self.after.append({'op': 'place_creatures', 'instances': placed})

    def names_of(self, section: int, ref: str, name: str) -> None:
        """Leave a unit its key, so the level can tell what went down."""
        self.before.append({'op': 'add_native_variables', 'template_id': {'ref': ref}, 'variables': [{'name': KIND, 'type': 'string', 'default': name}]})

    @staticmethod
    def unless(test: str, then: list[str], other: list[str] | None = None) -> list[str]:
        """Only with a target and while no skill is under way."""
        lines = ['if 是否相等(self.game, 输入1=获取目标实体(self.game)):', '    pass', 'else:', '    if 查询自身是否正在释放技能(self.game).是否正在释放技能:', '        pass',
                 '    else:', '        ' + test, *('            ' + line for line in then)]
        return lines + (['        else:', *('            ' + line for line in other)] if other else [])

    @staticmethod
    def cases(blocks: list[list[str]]) -> str:
        """The entry of decision and status graphs: every block in turn, each time the creature thinks."""
        text = '    def on_按顺序唯一执行(self):\n        match self.出口:\n'
        for n, lines in enumerate(blocks, 1):
            text += f'            case "_{n}":\n' + ''.join(f'                {line}\n' for line in lines)
        return text

    def idle(self, spec: Any, label: str) -> tuple[list[str], list[dict[str, Any]]]:
        """What a creature does while nobody bothers it: stand, wander about, or walk a path."""
        if spec == 'stand':
            return ['战术_静止不动(self.game, 是否执行=True)'], []
        row = keys(spec, ('wander_m', 'path', 'pace', 'trip'), (), label)
        if ('wander_m' in row) == ('path' in row):
            raise ValueError(f'{label} 写 "stand"，或 wander_m（原地附近闲逛的半径），或 path（沿哪条路径走）')
        pace = one_of(row.get('pace', 'walk'), {'walk': '走', 'run': '跑'}, label + '.pace')
        if 'path' in row:
            if row['path'] not in self.names['path']:
                raise ValueError(f"{label}.path：paths 里没有 {row['path']}")
            return ['战术_执行巡逻(self.game, 是否执行=True, 巡逻模板序号=1)'], [
                {'path_id': {'ref': 'path:' + row['path']}, 'pace': row.get('pace', 'walk'), 'trip': row.get('trip', 'once')}]
        radius = real(row['wander_m'], label + '.wander_m', 0, 200, above=True)
        return [f'战术_地面闲逛(self.game, 是否执行=True, 速度="{pace}", 闲逛半径={radius!r}, 闲逛最小间隔时长=1.0, 闲逛最大间隔时长=3.0, 单次最小闲逛距离={min(1.0, radius)!r}, '
                f'单次最大闲逛距离={radius!r}, 是否可以打断技能=False)'], []

    # ---- on screen ----

    def screen(self, ui: dict[str, Any], variables: dict[str, str], timer: str | None) -> tuple[list[str], list[dict[str, Any]]]:
        """The platform's own controls. Returns the names rules may show or hide, and the choices with what each card does."""
        controls, pictures, limits, chosen = [], [], [], []
        shapes = {'button': ('image', 'picture', 'shapes', 'color', 'font_size', 'look', 'cooldown_seconds'), 'image': ('color', 'opacity'), 'picture': ('shapes',), 'timer': (),
                  'bar': ('max', 'min', 'shape', 'shows', 'color', 'back_color', 'back_opacity', 'text_color', 'font_size'), 'scoreboard': ('players',)}
        sizes = {'button': [180, 52], 'image': [100, 100], 'timer': [160, 48], 'bar': [320, 24], 'scoreboard': [260, 160]}
        items = listed(ui['hud'], 'ui.hud', 60) if 'hud' in ui else []
        drawn = iter(self.pictures([(item['picture'], f'ui.hud[{n}].picture', item.get('size', sizes['button'] if 'button' in item else None), item.get('shapes'))
                                    for n, item in enumerate(items, 1) if isinstance(item, dict) and 'picture' in item]))
        for n, item in enumerate(items, 1):
            label = f'ui.hud[{n}]'
            kinds = set(shapes) & set(item) if isinstance(item, dict) else set()
            if 'button' in kinds and kinds <= {'button', 'image', 'picture'}:
                kinds = {'button'}
            if len(kinds) != 1:
                raise ValueError(f"{label} 写 {'、'.join(shapes)} 之一（一段文字写在 ui.labels）")
            kind = kinds.pop()
            keys(item, ('name', kind, 'anchor', 'offset_px', 'size', 'hidden', *shapes[kind], *(('do',) if kind == 'button' else ())), ('name',), label)
            name = words(item['name'], label + '.name')
            if kind == 'picture':
                pictures.append({'op': 'native_picture', 'key': name, 'name': name, 'drawing': next(drawn),
                                 **{k: item[k] for k in ('anchor', 'offset_px', 'hidden') if k in item}})
                continue
            row = {'kind': {'bar': 'progress'}.get(kind, kind), 'key': name, 'name': name, 'anchor': item.get('anchor', 'center'),
                   'position_px': item.get('offset_px', [0, 0]), 'size_px': item.get('size', sizes[kind]),
                   **{k: item[k] for k in ('hidden', *shapes[kind]) if k in item and k not in ('max', 'min', 'players', 'picture', 'shapes')}}
            if kind == 'button':
                row['text'] = item['button']
                if 'picture' in item:
                    if {'image', 'look', 'color'} & set(item):
                        raise ValueError(f'{label}：按钮用 picture 当外观时不写 image、look 和 color')
                    row['face'] = self.face(next(drawn), row)
                    row.pop('font_size', None)
            elif kind == 'image':
                row['image'] = whole(item['image'], label + '.image', 1)
            elif kind == 'timer':
                if item['timer'] != timer:
                    raise ValueError(f"{label}.timer 写 players.timer 的 name")
                row['timer'] = timer
            elif kind == 'scoreboard':
                row.update(variable=item['scoreboard'], player_count=whole(item.get('players', 4), label + '.players', 1, 8))
            else:
                # The platform reads all three numbers of a bar from the player, so fixed limits become variables.
                row['current'] = item['bar']
                for end, side, default, tail in (('maximum', 'max', 100, '上限'), ('minimum', 'min', 0, '下限')):
                    limit = item.get(side, default)
                    if type(limit) is int:
                        limits.append({'name': f'{name}{tail}', 'type': 'integer', 'default': limit})
                        limit = f'{name}{tail}'
                    row[end] = limit
            for variable in (row.get('current'), row.get('variable'), row.get('maximum'), row.get('minimum')):
                if variable is not None and variables.get(variable) != 'integer' and variable not in {v['name'] for v in limits}:
                    raise ValueError(f'{label}：玩家没有叫 {variable} 的整数变量')
            controls.append(row)
        if limits:
            self.before.insert(0, {'op': 'add_native_variables', 'template_id': PLAYER, 'variables': limits})
        if controls:
            self.after.append({'op': 'native_hud', 'player_template_id': PLAYER, 'controls': controls})
        self.after += pictures
        for n, item in enumerate(listed(ui['choices'], 'ui.choices', 50) if 'choices' in ui else (), 1):
            label = f'ui.choices[{n}]'
            name = self.key(item, 'card_selector', label)
            keys(item, ('key', 'title', 'cards', 'seconds', 'can_close'), ('key', 'cards'), label)
            cards = listed(item['cards'], label + '.cards', 30)
            shown = [{k: v for k, v in keys(card, ('title', 'description', 'icon', 'button', 'do'), ('title',), f'{label}.cards[{k2}]').items() if k != 'do'}
                     for k2, card in enumerate(cards, 1)]
            self.names['card_selector'][name] = {'count': len(cards), 'seconds': whole(item.get('seconds', 30), label + '.seconds', 1, 3600)}
            self.after.append({'op': 'native_card_selector', 'key': name, 'name': name, 'title': item.get('title', name), 'cards': shown,
                               'seconds': self.names['card_selector'][name]['seconds'], 'can_close': item.get('can_close', False)})
            chosen.append({'key': name, 'cards': cards, 'label': label})
        return [row['name'] for row in controls + pictures], chosen

    @staticmethod
    def face(drawing: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
        """The picture of a button with its text over it."""
        words = [{'text': row['text'], 'position_px': [0, 0], 'size_px': row['size_px'], 'font_size': row.get('font_size', 20), 'color': '#FFFFFF'}] if row['text'] else []
        return {**drawing, 'size': row['size_px'], 'elements': drawing['elements'] + words}


# Components written from another word of the description, or with names to look up first.
GIVEN = ('triggers', 'options', 'effects', 'sounds', 'camera', 'scan_tags')


def element_parts(item: dict[str, Any], label: str) -> dict[str, Any]:
    """The components a behaviour gives its element, in the terms of native_components."""
    parts = {name: item[name] for name in COMPONENTS if name in item and name not in GIVEN}
    trigger = item.get('trigger', {})
    if 'options' in item:
        around = {k: trigger[k] for k in ('size_m', 'offset_m') if k in trigger} or {'radius_m': 3}
        parts['options'] = {'area': around, 'items': [{k: v for k, v in keys(row, ('text', 'icon', 'do'), ('text', 'do'), f'{label}.options[{n}]').items() if k != 'do'}
                                                      for n, row in enumerate(listed(item['options'], label + '.options', 10), 1)]}
    if 'targets' in trigger or 'radius_m' in trigger:
        parts['triggers'] = [{'area': {k: v for k, v in trigger.items() if k != 'targets'}, **({'targets': trigger['targets']} if 'targets' in trigger else {})}]
    if 'projectile' in item:
        parts.setdefault('lifetime', {})   # what flies goes away some time, or shots pile up
    if 'health' in item:
        if 'hurtbox' not in item:
            raise ValueError(f'{label}：有 health 的东西要能被打到，请同时写 hurtbox（受击范围）')
        parts['combat'] = {'health': item['health']}
    if 'strike' in item:
        # A thing that hurts what it touches: a flying arrow, a spike.
        row = keys(item['strike'], ('radius_m', 'damage', 'coefficient', 'once'), (), label + '.strike')
        parts['abilities'] = [{'name': '碰到就打', 'attack': {k: row[k] for k in ('damage', 'coefficient') if k in row} or {'coefficient': 1}}]
        parts['hit_detection'] = {'area': {'radius_m': row.get('radius_m', .5)}, 'once': row.get('once', True), 'abilities': ['碰到就打'], 'hostile_only': True}
    return parts


BEHAVIOUR_PARTS = tuple(name for name in COMPONENTS if name not in ('triggers', 'options', 'hit_detection', 'scan_tags')) + ('health', 'strike', 'shop', 'hit_effects', 'scan', 'loot')
__all__ = ['Systems', 'element_parts', 'look_up', 'music_seconds', 'BEHAVIOUR_PARTS', 'SECTIONS', 'space']

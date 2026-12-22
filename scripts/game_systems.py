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
from pathlib import Path
from typing import Any

from game_rules import KIND, TEAM, RuleError
from miliastra.native.components import COMPONENTS, keys, listed, one_of, real, space, whole, words

MODELS = Path(__file__).resolve().parents[1] / 'vendor/genshin-miliastra-mcp-models'
PLAYER, CHARACTER, LEVEL = {'ref': 'template:player'}, {'ref': 'template:character'}, {'ref': 'entity:level'}
SLOTS = ('技能1-E', '技能2-Q', '技能3-R', '技能4-T')
NUMBERS = ('health', 'attack', 'defence', 'stamina')
MOVES = ('jump', 'sprint', 'climb', 'glide')
REVIVE = ('delay_seconds', 'lives', 'health_percent', 'fall_loss_percent', 'automatic', 'show_screen')
SECTIONS = ('level', 'economy', 'statuses', 'paths', 'skills', 'creatures', 'skies')


@lru_cache(3)
def _library(kind: str) -> dict[str, tuple[int, float]]:
    """Name -> (number, seconds) of the platform's effects, sounds and music."""
    data = json.loads((MODELS / {'effect': 'effects.json', 'sound': 'sounds.json', 'music': 'music.json'}[kind]).read_text(encoding='utf-8'))
    rows = data['timed'] if kind == 'effect' else data['rows']
    found: dict[str, tuple[int, float]] = {}
    for ident, name, *rest in rows:
        found.setdefault(name, (ident, rest[0] if kind != 'sound' and rest else 0))
    return found


def look_up(kind: str, value: Any, label: str) -> int:
    """A number of the platform's library, or a name in it."""
    if type(value) is int and value > 0:
        return value
    rows = _library(kind)
    if value in rows:
        return rows[value][0]
    word = {'effect': '特效', 'sound': '音效', 'music': '背景音乐'}[kind]
    near = [name for name in rows if isinstance(value, str) and value and value in name][:6] or get_close_matches(str(value), rows, 6, .3)
    raise RuleError(f"{label}：平台素材库里没有叫 {value!r} 的{word}" + (f"，相近的有 {'、'.join(near)}" if near else ''))


def music_seconds(ident: int) -> float:
    return next((float(seconds) for number, seconds in _library('music').values() if number == ident and seconds), 600.0)


def _heading(name: str, category: str) -> str:
    return f'"""\ngraph_type: client\ngraph_category: {category}\ngraph_name: {name}\ndescription: 由游戏描述生成，可直接改写\n"""\n\n\n'


def _class(name: str) -> str:
    kept = ''.join(c if c.isidentifier() or c.isdigit() else '_' for c in name)
    return kept if kept.isidentifier() else 'G_' + kept


STRIKE = ('damage', 'coefficient', 'radius_m', 'angle_deg', 'height_m', 'forward_m', 'effect', 'level')
LEVELS = {'none': '无受击', 'light': '轻颤', 'heavy': '击退', 'launch': '击飞'}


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


def shoot(element: str, point: str) -> list[str]:
    """Send a flying element the way whoever shoots is facing."""
    return [f'定点发射投射物(self.game, 投射物的元件ID=native_id({json.dumps("template:" + element, ensure_ascii=False)}), '
            f'创建位置=获取目标挂接点位置(self.game, 目标实体=自身实体, 挂接点名称="{point}"), 创建旋转=获取实体旋转(self.game, 实体=自身实体), '
            '投射物阵营=查询实体阵营(self.game, 目标实体=自身实体))']


class Systems:
    """Turns the sections into native operations. `take` copies a file of the creator's into source/."""

    def __init__(self, game: dict[str, Any], out: Path, take, fresh):
        self.game, self.out, self.take, self.fresh = game, out, take, fresh
        self.before: list[dict[str, Any]] = []   # operations that come before the behaviours of elements
        self.after: list[dict[str, Any]] = []    # and after them
        self.names: dict[str, Any] = {kind: set() for kind in ('currency', 'item', 'shop', 'status', 'path', 'skill', 'environment')}
        self.names['card_selector'] = {}
        self.names['team'] = {}
        self.creatures: list[str] = []
        self.slots: list[tuple[str, str]] = []
        self.starts: list[tuple[list[int], list[float], list[float]]] = []
        self.teams: list[list[int]] = []
        self.shells = 0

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

    # ---- the round and who plays ----

    def players(self, players: dict[str, Any]) -> None:
        if 'count' in players:
            row = keys(players['count'], ('min', 'max'), ('max',), 'players.count')
            most = whole(row['max'], 'players.count.max', 1, 16)
            self.before.append({'op': 'set_native_player_group', 'min_players': whole(row.get('min', 1), 'players.count.min', 1, most), 'max_players': most})
        if 'class' in players:
            row = keys(players['class'], (*NUMBERS, *MOVES), (), 'players.class')
            parts = {name: {k: row[k] for k in group if k in row} for name, group in (('attributes', NUMBERS), ('movement', MOVES))}
            self.before.append({'op': 'set_native_class', **{k: v for k, v in parts.items() if v}})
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

    # ---- things to own ----

    def economy(self, spec: dict[str, Any]) -> None:
        keys(spec, ('currencies', 'items', 'shops', 'start', 'capacity'), (), 'economy')
        rows = []
        plain = {'currencies': ('currency', ('name', 'icon')), 'items': ('item', ('name', 'icon', 'description', 'max_stack')),
                 'shops': ('shop', ('name', 'sell', 'buy'))}
        for section, (kind, options) in plain.items():
            for n, item in enumerate(spec.get(section, []), 1):
                label = f'economy.{section}[{n}]'
                name = self.key(item, kind, label)
                keys(item, ('key', *options), ('key',), label)
                self.names[kind].add(name)
                row = {('icon_id' if k == 'icon' else k): v for k, v in item.items()}
                for side in ('sell', 'buy'):
                    if side in row:
                        row[side] = [{**offer, 'item': {'ref': f"item:{offer.get('item')}"}, 'currency': {'ref': f"currency:{offer.get('currency')}"}}
                                     for offer in listed(row[side], f'{label}.{side}', 100)]
                rows.append({'kind': kind, **row})
        if not rows:
            raise ValueError('economy 至少写一种 currencies 或 items')
        start = spec.get('start', {})
        unknown = set(start) - self.names['currency'] - self.names['item']
        if unknown:
            raise ValueError(f"economy.start：没有叫 {'、'.join(sorted(unknown))} 的货币或道具")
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
            self.before.append({'op': 'native_sky', **keys(sky, ('hour', 'follow_clock', 'stars', 'milky_way', 'clouds'), (), 'scene.environment.sky')})
        for n, light in enumerate(listed(lights, 'scene.environment.lights', 100) if lights is not None else (), 1):
            row = keys(light, ('name', 'position_m', 'radius_m', 'range_m', 'intensity'), ('position_m',), f'scene.environment.lights[{n}]')
            self.before.append({'op': 'add_point_light', 'name': f'灯{n}', **row})

    # ---- skills ----

    def skills(self, spec: Any, elements: set[str]) -> None:
        for n, item in enumerate(listed(spec, 'skills', 50), 1):
            label = f'skills[{n}]'
            name = self.key(item, 'skill', label)
            keys(item, ('key', 'name', 'graph', 'hit', 'shoot', 'effect', 'animations', 'at_ms', 'cooldown_seconds', 'charges', 'in_air', 'icon', 'note', 'target'),
                 ('key',), label)
            self.names['skill'].add(name)
            if 'graph' in item:
                if {'hit', 'shoot', 'effect'} & set(item):
                    raise ValueError(f'{label} 写自己的技能图 graph，或写 hit、shoot、effect 让插件生成，二选一')
                graph = self.own_graph(item['graph'], 'skill', f'skill·{name}', label + '.graph')
            else:
                lines = []
                if 'effect' in item:
                    lines.append(f"播放限时特效(self.game, 特效资产配置ID={look_up('effect', item['effect'], label + '.effect')}, 位置=获取实体位置(self.game, 实体=自身实体), "
                                 '旋转=获取实体旋转(self.game, 实体=自身实体), 缩放倍率=1.0, 是否播放默认音效=True)')
                if 'hit' in item:
                    lines.append(strike(item['hit'], label + '.hit'))
                if 'shoot' in item:
                    if item['shoot'] not in elements:
                        raise ValueError(f"{label}.shoot：场景里没有叫 {item['shoot']} 的元件")
                    lines += shoot(item['shoot'], 'GI_RootNode')
                # The rules of the game hear of every use by the skill's key.
                body = '    def on_节点图开始(self):\n' + ('        自身实体: "实体" = 获取自身实体(self.game)\n' if lines else '')
                body += ''.join(f'        {line}\n' for line in lines) + f'        通知服务器节点图(self.game, 字符串1={json.dumps(name, ensure_ascii=False)}, 字符串2="", 字符串3="")\n'
                graph = self.graph(f'技能·{name}', 'skill', body, f'skill·{name}')
            settings = {k: item[k] for k in ('cooldown_seconds', 'charges', 'in_air', 'icon', 'note', 'target') if k in item}
            if 'animations' in item:
                clips = listed(item['animations'], label + '.animations', 10)
                settings.update(clips=clips, events=[{'graph': graph, 'at_ms': real(item.get('at_ms', 0), label + '.at_ms', 0, 600000)}])
            else:
                settings['graph'] = graph
            self.before.append({'op': 'native_skill', 'key': name, 'name': item.get('name', name), **settings})

    # ---- creatures ----

    def enemies(self, spec: Any, elements: set[str]) -> None:
        from miliastra.native.creatures import animation_of, animations, model_of

        for n, item in enumerate(listed(spec, 'creatures', 100), 1):
            label = f'creatures[{n}]'
            name = item.get('key') if isinstance(item, dict) else None
            keys(item, ('key', 'name', 'creature', 'scale', 'health', 'attack', 'defence', 'attacks', 'idle', 'chase', 'senses', 'placed'), ('key', 'creature'), label)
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
        lines = ['if 是否相等(self.game, 端口1=获取目标实体(self.game)):', '    pass', 'else:', '    if 查询自身是否正在释放技能(self.game).是否正在释放技能:', '        pass',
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
        controls, limits, chosen = [], [], []
        shapes = {'button': ('image', 'color', 'font_size', 'look', 'cooldown_seconds'), 'image': ('color', 'opacity'), 'timer': (),
                  'bar': ('max', 'min', 'shape', 'shows', 'color', 'back_color', 'back_opacity', 'text_color', 'font_size'), 'scoreboard': ('players',)}
        sizes = {'button': [180, 52], 'image': [100, 100], 'timer': [160, 48], 'bar': [320, 24], 'scoreboard': [260, 160]}
        for n, item in enumerate(listed(ui['hud'], 'ui.hud', 60) if 'hud' in ui else (), 1):
            label = f'ui.hud[{n}]'
            kinds = set(shapes) & set(item) if isinstance(item, dict) else set()
            if kinds == {'button', 'image'}:
                kinds = {'button'}
            if len(kinds) != 1:
                raise ValueError(f"{label} 写 {'、'.join(shapes)} 之一（一段文字写在 ui.labels）")
            kind = kinds.pop()
            keys(item, ('name', kind, 'anchor', 'offset_px', 'size', 'hidden', *shapes[kind], *(('do',) if kind == 'button' else ())), ('name',), label)
            name = words(item['name'], label + '.name')
            row = {'kind': {'bar': 'progress'}.get(kind, kind), 'key': name, 'name': name, 'anchor': item.get('anchor', 'center'),
                   'position_px': item.get('offset_px', [0, 0]), 'size_px': item.get('size', sizes[kind]),
                   **{k: item[k] for k in ('hidden', *shapes[kind]) if k in item and k not in ('max', 'min', 'players')}}
            if kind == 'button':
                row['text'] = item['button']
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
        return [row['name'] for row in controls], chosen


def element_parts(item: dict[str, Any], label: str) -> dict[str, Any]:
    """The components a behaviour gives its element, in the terms of native_components."""
    parts = {name: item[name] for name in COMPONENTS if name in item and name not in ('triggers', 'options')}
    trigger = item.get('trigger', {})
    if 'options' in item:
        around = {k: trigger[k] for k in ('size_m', 'offset_m') if k in trigger} or {'radius_m': 3}
        parts['options'] = {'area': around, 'items': [{k: v for k, v in keys(row, ('text', 'icon', 'do'), ('text', 'do'), f'{label}.options[{n}]').items() if k != 'do'}
                                                      for n, row in enumerate(listed(item['options'], label + '.options', 10), 1)]}
    if 'targets' in trigger or 'radius_m' in trigger:
        parts['triggers'] = [{'area': {k: v for k, v in trigger.items() if k != 'targets'}, **({'targets': trigger['targets']} if 'targets' in trigger else {})}]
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


BEHAVIOUR_PARTS = tuple(name for name in COMPONENTS if name not in ('triggers', 'options', 'hit_detection')) + ('health', 'strike', 'shop')
__all__ = ['Systems', 'element_parts', 'look_up', 'music_seconds', 'BEHAVIOUR_PARTS', 'SECTIONS', 'space']

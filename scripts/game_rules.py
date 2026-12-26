"""Write server Graph Code for the rules of a game description.

A rule says when something happens (a character steps into an object's trigger, a button is
pressed, an enemy goes down, the clock strikes) and what follows: variables change, currency and
items move, creatures appear, the round is settled. Every place rules run on gets ordinary Graph
Code files that the usual checker and compiler handle, so a creator can open, read and keep
editing them by hand.
"""
from __future__ import annotations

import copy
import hashlib
import json
import operator
import re
from typing import Any

from miliastra.native.hud import ANCHORS

SEQUENCE = '信号序号'  # per-player counter that keeps snapshot signals strictly increasing
TEAM = '队伍序号'     # which team of players.teams a player is in, counted from 1
KIND = '元件名'        # what a unit is, read by the level when the unit is gone
COMPARE = ('==', '>', '>=', '<', '<=')
OUTCOMES = {'win': '胜利', 'lose': '失败'}
ENDINGS = {**OUTCOMES, 'draw': '未定', 'escape': '逃跑'}


class RuleError(ValueError):
    pass


class NoPlayer(RuleError):
    """The action is about a player and the rule runs for nobody in particular."""


class NoOwner(RuleError):
    """The action says self and the graph runs on another unit."""


def _num(value: Any, label: str) -> str:
    if type(value) is not int:
        raise RuleError(f'{label} 须是整数')
    return str(value)


def _float(value: Any, label: str, low: float = 0, high: float = 1e6) -> str:
    if type(value) not in (int, float) or not low <= value <= high:
        raise RuleError(f'{label} 须是 {low:g}–{high:g} 的数')
    return repr(float(value))


def _vec(value: Any, label: str) -> str:
    if not isinstance(value, list) or len(value) != 3 or any(type(v) not in (int, float) for v in value):
        raise RuleError(f'{label} 须是三个数 [x, y, z]')
    return vector(value)


def vector(value: Any) -> str:
    x, y, z = (float(v) + 0.0 for v in value)
    if min(x, y, z) >= 0:
        return f'({x!r}, {y!r}, {z!r})'
    # A vector constant takes no minus sign; the node that builds one from three numbers does.
    return f'创建三维向量(self.game, X分量={x!r}, Y分量={y!r}, Z分量={z!r})'


def _text(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


class World:
    """The names rules may use. Everything else in a rule is a number or a text."""

    def __init__(self, variables: dict[str, str], signals: dict[str, dict[str, Any]], objects: set[str], *,
                 level: dict[str, str] | None = None, names: dict[str, set[str]] | None = None, look_up=None):
        self.variables = dict(variables, **{SEQUENCE: 'integer', TEAM: 'integer'})   # player variable name -> type
        self.level = level or {}                                    # level variable name -> type
        self.signals, self.objects = signals, objects
        self.names = names or {}        # currency, item, status, element, control, card_selector, environment -> keys
        self.pictures: set[str] = set()     # pictures on the screen
        self.riding: dict[str, bool] = {}   # camera -> whether it rides on an object
        self.look_up = look_up or (lambda kind, value, label: value)
        self.music_seconds = lambda ident: 600.0
        self.watched: set[str] = set()  # variables whose changes some rule waits for
        self.uses_sequence = False
        self.sequences: set[str] = set()
        self.motions: dict[str, str] = {}
        self.shows_effects: set[str] = set()   # objects and elements an effect is shown on

    def sequence_for(self, signal):
        """Snapshot channels can skip numbers. An ordered channel must have its own counter."""
        key = SEQUENCE
        if signal.get('policy') == 'ordered':
            key += '·' + hashlib.sha256(signal['name'].encode()).hexdigest()[:12]
            if key in self.variables and key not in self.sequences:
                raise RuleError(f'玩家变量 {key} 与有序信号计数器重名')
            self.variables[key] = 'integer'
        self.uses_sequence = True
        self.sequences.add(key)
        return key

    def known(self, kind: str, value: Any, label: str, word: str) -> str:
        if value not in self.names.get(kind, ()):
            have = '、'.join(sorted(self.names.get(kind, ()))) or '还没有'
            raise RuleError(f'{label}：没有叫 {value!r} 的{word}（{have}）')
        if kind == 'control' and value in self.pictures:
            kind = 'control_group'      # a picture is a group of controls
        return f'native_id({_text(kind + ":" + value)})'


class Sheet:
    """One Graph Code file: the events it answers, on one unit."""

    def __init__(self, name: str, place: str):
        self.name, self.place = name, place   # place: player, level, character or an element's key
        self.events: dict[str, tuple[str, list[str], list[tuple[str | None, list[str]]]]] = {}
        self.count = 0
        self.graph_variables: list[tuple[str, str]] = []

    def on(self, key: str, signature: str, opening: list[str], test: str | None, body: list[str]) -> None:
        """Answer an event. Several answers to the same event follow each other, each under its own test."""
        self.events.setdefault(key, (signature, opening, []))[2].append((test, body))

    def code(self, graph_id: str) -> str:
        head = ['"""', f'graph_id: {graph_id}', f'graph_name: {self.name}', 'graph_type: server',
                'description: 由游戏描述的规则生成，可直接改写', '"""',
                'from app.runtime.engine.graph_prelude_server import *', '']
        if self.graph_variables:
            head += ['GRAPH_VARIABLES: list[GraphVariableConfig] = [',
                     *(f'    GraphVariableConfig(name={_text(name)}, variable_type={_text(kind)}),' for name, kind in self.graph_variables), ']', '']
        head += ['', 'class Rule:', '    def __init__(self, game, owner_entity):', '        self.game = game',
                 '        self.owner_entity = owner_entity', '']
        blocks = []
        for signature, opening, answers in self.events.values():
            lines = ['    ' + signature]
            lines += ['        ' + line for line in opening]
            for test, body in answers:
                if test is None:
                    lines += ['        ' + line for line in body]
                else:
                    lines += [f'        if {test}:', *('            ' + line for line in body)]
            blocks.append('\n'.join(lines))
        return '\n'.join(head) + '\n' + '\n\n'.join(blocks) + '\n\n    def register_handlers(self):\n        return\n'


ENTER = ('enter', 'def on_进入碰撞触发器时(self, 进入者实体, 进入者实体GUID, 触发器实体, 触发器实体GUID, 触发器序号):',
         ['玩家 = 获取角色归属的玩家实体(self.game, 进入者实体)'])
LEAVE = ('leave', 'def on_离开碰撞触发器时(self, 离开者实体, 离开者实体GUID, 触发器实体, 触发器实体GUID, 触发器序号):',
         ['玩家 = 获取角色归属的玩家实体(self.game, 离开者实体)'])
OPTION = ('option', 'def on_选项卡选中时(self, 事件源实体, 事件源GUID, 选项卡序号, 选择者实体):',
          ['玩家 = 获取角色归属的玩家实体(self.game, 选择者实体)'])
HIT = ('hit', 'def on_受到攻击时(self, 事件源实体, 事件源GUID, 攻击者实体, 伤害量, 攻击标签列表, 元素类型, 元素攻击强效):',
       ['玩家 = 获取角色归属的玩家实体(self.game, 攻击者实体)'])
CREATED = ('created', 'def on_实体创建时(self, 事件源实体, 事件源GUID):')
TIMER = ('timer', 'def on_定时器触发时(self, 事件源实体, 事件源GUID, 定时器名称, 定时器序列序号, 循环次数):')
MOTION_STOP = ('motion_stop', 'def on_基础运动器停止时(self, 事件源实体, 事件源GUID, 运动器名称):')
COUNTDOWN = ('countdown', 'def on_全局计时器触发时(self, 事件源实体, 事件源GUID, 计时器名称):')
BUTTON = ('button', 'def on_界面控件组触发时(self, 事件源实体, 事件源GUID, 界面控件组组合索引, 界面控件组索引):')
CHOSEN = ('chosen', 'def on_卡牌选择器完成时(self, 目标玩家, 选择结果列表, 完成原因, 卡牌选择器索引):')
DOWN = ('down', 'def on_玩家所有角色倒下时(self, 玩家实体, 原因):')
REVIVED = ('revived', 'def on_玩家所有角色复苏时(self, 玩家实体):')
CHANGED = ('changed', 'def on_自定义变量变化时(self, 事件源实体, 事件源GUID, 变量名, 变化前值: "整数", 变化后值: "整数"):')
GONE = ('gone', 'def on_实体销毁时(self, 事件源实体, 事件源GUID, 位置, 朝向, 实体类型, 阵营, 伤害来源, 归属者实体, 自定义变量组件快照):')
USED = ('used', 'def on_背包内道具被使用时(self, 道具持有者实体, 道具持有者GUID, 道具配置ID, 使用数量):')
CAST = ('cast', 'def on_技能节点调用时(self, 调用者实体, 调用者GUID, 参数1, 参数2, 参数3):')
MINE = ['玩家 = self.owner_entity']


class Book:
    """All rule graphs of a game. Rules are added one by one; blocks that run later find their own place."""

    def __init__(self, world: World, fresh=lambda name: name):
        self.world, self.fresh = world, fresh
        self.sheets: dict[str, Sheet] = {}

    def sheet(self, key: str, name: str, place: str) -> Sheet:
        if key not in self.sheets:
            self.sheets[key] = Sheet(self.fresh(name), place)
        return self.sheets[key]

    def player(self) -> Sheet:
        return self.sheet('player', '玩家规则', 'player')

    def level(self) -> Sheet:
        return self.sheet('level', '关卡规则', 'level')

    def character(self) -> Sheet:
        return self.sheet('character', '角色规则', 'character')

    def body(self, sheet: Sheet, actions: Any, label: str, *, player: bool = True, visitor: str | None = None) -> list[str]:
        writer = Writer(self, sheet, player=player, visitor=visitor)
        writer.actions(actions, 0, label)
        return writer.lines

    def add(self, sheet: Sheet, event: tuple, actions: Any, label: str, *, test: str | None = None, opening: list[str] | None = None,
            player: bool = True, visitor: str | None = None) -> None:
        key, signature, *rest = event
        opening = opening if opening is not None else rest[0] if rest else []
        sheet.on(key, signature, opening, test, self.body(sheet, actions, label, player=player, visitor=visitor))

    def when(self, rule: dict[str, Any], label: str) -> None:
        """A rule of the top-level list: {"when": …, "do": […]}."""
        if not isinstance(rule, dict) or set(rule) != {'when', 'do'}:
            raise RuleError(f'{label} 写 when（什么时候）和 do（做什么）')
        when, do, world = rule['when'], rule['do'], self.world
        if when == 'start':
            return self.add(self.level(), CREATED, do, label + '.do', player=False)
        if when in ('join', 'down', 'revived'):
            return self.add(self.player(), {'join': CREATED, 'down': DOWN, 'revived': REVIVED}[when], do, label + '.do', opening=MINE)
        kinds = {'button', 'every', 'var', 'defeated', 'skill', 'use'}
        kind = next(iter(set(when) & kinds), None) if isinstance(when, dict) else None
        if kind is None:
            raise RuleError(f'{label}.when 写 "start"、"join"、"down"、"revived"，或 {{"button": …}}、{{"every": 秒}}、{{"var": …, ">=": …}}、'
                            '{"defeated": …}、{"skill": …}、{"use": …}')
        if kind != 'var' and set(when) != {kind}:
            raise RuleError(f"{label}.when：{kind} 不认识 {'、'.join(sorted(set(when) - {kind}))}")
        if kind == 'button':
            control = world.known('control', when['button'], label + '.when', '按钮')
            self.add(self.player(), BUTTON, do, label + '.do', test=f'界面控件组索引 == {control}', opening=MINE)
        elif kind == 'every':
            seconds, sheet = _float(when['every'], label + '.when.every', .1, 86400), self.level()
            sheet.count += 1
            name = _text(f'每隔{sheet.count}')
            sheet.on(*CREATED, [], None, [f'启动定时器(self.game, 目标实体=self.owner_entity, 定时器名称={name}, 是否循环=True, 定时器序列=[{seconds}])'])
            self.add(sheet, TIMER, do, label + '.do', test=f'定时器名称 == {name}', player=False)
        elif kind == 'defeated':
            who = when['defeated']
            world.known('element', who, label + '.when', '元件或造物')
            sheet = self.level()
            if ('击败者', '实体') not in sheet.graph_variables:
                sheet.graph_variables += [('击败者', '实体'), ('空实体', '实体')]
                # Whoever dealt the last blow; when no character did (a tower, a trap), the first player.
                sheet.on(*GONE, [f'种类: "字符串" = 查询自定义变量快照(self.game, 自定义变量组件快照=自定义变量组件快照, 变量名={_text(KIND)})'], None, [
                    '在场玩家: "实体列表" = 获取在场玩家实体列表(self.game)', '出手玩家: "实体" = 获取角色归属的玩家实体(self.game, 伤害来源)',
                    '第一名玩家: "实体" = 获取列表对应值(self.game, 列表=在场玩家, 序号=0)',
                    'if 列表是否包含该值(self.game, 列表=在场玩家, 值=出手玩家):',
                    '    设置节点图变量(self.game, 变量名="击败者", 变量值=出手玩家, 是否触发事件=False)',
                    'else:',
                    '    设置节点图变量(self.game, 变量名="击败者", 变量值=第一名玩家, 是否触发事件=False)'])
            # A unit taken away by a graph has no source of damage: that is not a defeat.
            body = self.body(sheet, do, label + '.do')
            sheet.on(*GONE, [], f'种类 == {_text(who)}', [
                '空实体: "实体" = 获取节点图变量(self.game, 变量名="空实体")', 'if 伤害来源 == 空实体:', '    pass', 'else:',
                '    玩家: "实体" = 获取节点图变量(self.game, 变量名="击败者")', *('    ' + line for line in body)])
        elif kind == 'skill':
            world.known('skill', when['skill'], label + '.when', '技能')
            self.add(self.character(), CAST, do, label + '.do', test=f'参数1 == {_text(when["skill"])}',
                     opening=['玩家 = 获取角色归属的玩家实体(self.game, self.owner_entity)'])
        elif kind == 'use':
            used = world.known('item', when['use'], label + '.when', '道具')
            self.add(self.character(), USED, do, label + '.do', test=f'道具配置ID == 配置ID({used})', opening=['玩家 = 获取角色归属的玩家实体(self.game, self.owner_entity)'])
        else:
            name = when['var']
            sheet = self.level() if name in world.level else self.player()
            writer = Writer(self, sheet, player=name not in world.level)
            writer.scope(name, label + '.when')
            world.watched.add(name)
            now, before = (_compare(when, f'{value}', label + '.when', extra=('var',)) for value in ('变化后值', '变化前值'))
            # Only the change that makes it true counts, not every later one.
            body = [f'if {now}:', f'    if {before}:', '        pass', '    else:',
                    *('        ' + line for line in self.body(sheet, do, label + '.do', player=name not in world.level))]
            sheet.on(*CHANGED, [] if name in world.level else MINE, f'变量名 == {_text(name)}', body)

    def choices(self, key: str, cards: list[Any], label: str) -> None:
        """What each card of a card selector does for the player who took it."""
        shown = self.world.known('card_selector', key, label, '选择')
        body = []
        for n, card in enumerate(cards, 1):
            if 'do' in card:
                body += [f'if 选择 == {n}:', *('    ' + line for line in self.body(self.player(), card['do'], f'{label}.cards[{n}].do'))]
        if body:
            self.player().on(*CHOSEN, MINE, f'卡牌选择器索引 == {shown}', [
                'if 获取列表长度(self.game, 列表=选择结果列表) > 0:',
                '    选择: "整数" = 获取列表对应值(self.game, 列表=选择结果列表, 序号=0)', *('    ' + line for line in body)])

    def later(self, sheet: Sheet, seconds: str, actions: Any, label: str, player: bool) -> list[str]:
        """Run ACTIONS some time on. The wait belongs to whoever they are about: the unit itself, or the player."""
        problem: RuleError | None = None
        for own in (True, False):
            if not own and not player:
                break
            place = sheet if own else self.player()
            about = place.place == 'player'
            trial = copy.deepcopy(self)
            try:
                trial.body(trial._same(place), actions, label, player=about)
            except (NoPlayer, NoOwner) as exc:
                problem = problem or exc
                continue
            place.count += 1
            name = _text(f'{place.name}·稍后{place.count}')
            self.add(place, TIMER, actions, label, test=f'定时器名称 == {name}', opening=MINE if about else [], player=about)
            return [f'启动定时器(self.game, 目标实体={"self.owner_entity" if own else "玩家"}, 定时器名称={name}, 是否循环=False, 定时器序列=[{seconds}])']
        raise RuleError(f'{label}：等一会儿再做的事不能既用 self 又针对这名玩家，请拆成两段') from problem

    def _same(self, sheet: Sheet) -> Sheet:
        return next(s for s in self.sheets.values() if s.name == sheet.name)


def _compare(rule: dict[str, Any], value: str, label: str, *, extra: tuple = ()) -> str:
    ops = [op for op in COMPARE if op in rule]
    if len(ops) != 1 or set(rule) - set(ops) - set(extra):
        raise RuleError(f'{label}：条件须写一个比较 ' + ' '.join(COMPARE))
    op = ops[0]
    bound = int(_num(rule[op], label))
    # Graph Code compares with == and >; integer bounds turn the rest into those two.
    return {'==': f'{value} == {bound}', '>': f'{value} > {bound}', '>=': f'{value} > {bound - 1}',
            '<': f'{bound} > {value}', '<=': f'{bound + 1} > {value}'}[op]


class Writer:
    def __init__(self, book: Book, sheet: Sheet, *, player: bool, visitor: str | None = None):
        self.book, self.world, self.sheet, self.player = book, book.world, sheet, player
        self.visitor = visitor          # who came, left, hit or chose: the unit itself, not its player
        self.lines: list[str] = []
        self.count = 0

    def fresh(self, stem: str) -> str:
        self.count += 1
        return f'{stem}{self.count}'

    def emit(self, depth: int, text: str) -> None:
        self.lines.append('    ' * depth + text)

    def someone(self, label: str) -> str:
        if not self.player:
            raise NoPlayer(f'{label}：这条规则不针对某一名玩家，请放进 {{"each_player": […]}}')
        return '玩家'

    def scope(self, name: Any, label: str) -> str:
        """The unit an integer variable is on: this player, or the level."""
        if self.world.variables.get(name) == 'integer':
            return self.someone(label)
        if self.world.level.get(name) == 'integer':
            return 'self.owner_entity' if self.sheet.place == 'level' else '以GUID查询实体(self.game, GUID=native_id("entity:level"))'
        raise RuleError(f'{label}：玩家没有叫 {name!r} 的整数变量，请先在 players.variables 声明（整局共用的写在 level.variables）')

    def target(self, value: Any, depth: int, label: str) -> str:
        if value == 'self':
            if self.sheet.place in ('player', 'level', 'character'):
                raise NoOwner(f'{label}：这里没有 self，请写物件的 key')
            return 'self.owner_entity'
        if value == 'visitor':
            if self.visitor is None:
                raise NoOwner(f'{label}：visitor（来的那个单位）只在 on_enter、on_leave、options、on_hit 里有')
            return self.visitor
        if value not in self.world.objects:
            raise RuleError(f'{label}：场景里没有叫 {value!r} 的物件（写 self 表示自己）')
        name = self.fresh('目标')
        self.emit(depth, f'{name} = 以GUID查询实体(self.game, GUID=native_id({_text("entity:" + value)}))')
        return name

    def empty(self, kind: str) -> str:
        """An empty list: Graph Code writes none as such, a list variable without a value is one."""
        name = '空的' + kind
        if (name, kind) not in self.sheet.graph_variables:
            self.sheet.graph_variables.append((name, kind))
        return f'获取节点图变量(self.game, 变量名="{name}")'

    def everyone(self, depth: int) -> str:
        name = self.fresh('在场玩家')
        self.emit(depth, f'{name}: "实体列表" = 获取在场玩家实体列表(self.game)')
        return name

    def hero(self, depth: int, label: str) -> str:
        """The player's character: it holds the health, the backpack and the statuses."""
        name = self.fresh('角色')
        self.emit(depth, f'{name}: "实体" = 获取列表对应值(self.game, 列表=获取指定玩家所有角色实体(self.game, 玩家实体={self.someone(label)}), 序号=0)')
        return name

    def unit(self, action: dict[str, Any], depth: int, label: str) -> str:
        return self.target(action['on'], depth, label + '.on') if 'on' in action else self.hero(depth, label)

    def read(self, variable: str, depth: int, label: str = '') -> str:
        name = self.fresh('值')
        self.emit(depth, f'{name}: "整数" = 获取自定义变量(self.game, 目标实体={self.scope(variable, label)}, 变量名={_text(variable)})')
        return name

    def write(self, variable: str, expression: str, depth: int, label: str = '') -> None:
        tell = variable in self.world.watched
        self.emit(depth, f'设置自定义变量(self.game, 目标实体={self.scope(variable, label)}, 变量名={_text(variable)}, '
                         f'变量值={expression}, 是否触发事件={tell})')

    def value(self, spec: Any, depth: int, label: str) -> str:
        """A whole number, the value of a variable, or a random whole number between two."""
        if isinstance(spec, str):
            return self.read(spec, depth, label)
        if isinstance(spec, dict):
            bounds = spec.get('random')
            if set(spec) != {'random'} or not isinstance(bounds, list) or len(bounds) != 2 or any(type(v) is not int for v in bounds) or bounds[0] > bounds[1]:
                raise RuleError(f'{label} 写整数、变量名或 {{"random": [最小, 最大]}}')
            name = self.fresh('随机')
            self.emit(depth, f'{name}: "整数" = 获取随机整数(self.game, 下限={bounds[0]}, 上限={bounds[1]})')
            return name
        return _num(spec, label)

    def condition(self, rule: Any, depth: int, label: str) -> str:
        if isinstance(rule, dict) and set(rule) == {'team'}:
            return f'{self.read(TEAM, depth, label)} == {self.team(rule["team"], label)}'
        if isinstance(rule, dict) and set(rule) == {'achieved'}:
            name = self.fresh('完成')
            self.emit(depth, f'{name}: "布尔值" = 查询成就是否完成(self.game, 目标实体={self.someone(label)}, 成就序号={self.world.known("achievement", rule["achieved"], label, "成就")})')
            return name
        if not isinstance(rule, dict) or len({'var', 'item', 'currency'} & set(rule)) != 1:
            raise RuleError(f'{label}：条件写 var（变量）、item（道具）或 currency（货币）之一，再写一个比较；或只写 team（玩家在哪一队）、achieved（完成了哪个成就）')
        if 'var' in rule:
            return _compare(rule, self.read(rule['var'], depth, label), label, extra=('var',))
        kind = 'item' if 'item' in rule else 'currency'
        node, port, word = {'item': ('获取背包道具数量', '道具配置ID', '道具'), 'currency': ('获取背包货币数量', '货币配置ID', '货币')}[kind]
        ident, holder, name = self.world.known(kind, rule[kind], label, word), self.hero(depth, label), self.fresh('数量')
        self.emit(depth, f'{name}: "整数" = {node}(self.game, 背包持有者实体={holder}, {port}={ident})')
        return _compare(rule, name, label, extra=(kind,))

    def team(self, name: Any, label: str) -> int:
        self.world.known('team', name, label, '队伍')
        return self.world.names['team'][name]

    def actions(self, items: Any, depth: int, label: str) -> None:
        if not isinstance(items, list) or not items:
            raise RuleError(f'{label} 须是动作列表')
        for i, action in enumerate(items, 1):
            self.action(action, depth, f'{label}[{i}]')

    def action(self, action: Any, depth: int, label: str) -> None:
        if not isinstance(action, dict) or len(set(action) & set(ACTIONS)) != 1:
            raise RuleError(f'{label} 须是一个动作：' + '、'.join(sorted(ACTIONS)))
        kind = next(iter(set(action) & set(ACTIONS)))
        extra = set(action) - {kind} - set(ACTIONS[kind])
        if extra:
            raise RuleError(f"{label}：{kind} 不认识 {'、'.join(sorted(extra))}")
        getattr(self, 'do_' + kind)(action[kind], action, depth, label)

    # ---- numbers and flow ----

    def do_add(self, value, action, depth, label):
        self.scope(value, label)
        current = self.read(value, depth, label)
        self.write(value, f"{current} + {self.value(action.get('by', 1), depth, label + '.by')}", depth, label)

    def do_set(self, value, action, depth, label):
        self.scope(value, label)
        self.write(value, self.value(action.get('to'), depth, label + '.to'), depth, label)

    def branch(self, test, action, depth, label):
        self.emit(depth, f'if {test}:')
        self.actions(action.get('then'), depth + 1, label + '.then')
        if 'else' in action:
            self.emit(depth, 'else:')
            self.actions(action['else'], depth + 1, label + '.else')

    def do_if(self, value, action, depth, label):
        self.branch(self.condition(value, depth, label), action, depth, label)

    def do_chance(self, value, action, depth, label):
        percent = int(_num(value, label))
        if not 1 <= percent <= 99:
            raise RuleError(f'{label}：chance 写 1–99 的百分数')
        self.branch(f'{percent + 1} > {self.value({"random": [1, 100]}, depth, label)}', action, depth, label)

    def do_after(self, value, action, depth, label):
        for line in self.book.later(self.sheet, _float(value, label + '.after', .1, 86400), action.get('do'), label + '.do', self.player):
            self.emit(depth, line)

    def do_start_motion(self, value, action, depth, label):
        if not isinstance(value, str) or value not in self.world.motions:
            raise RuleError(f'{label}：{value!r} 没有配置等待触发的运动（motion.active 为 false）')
        target = self.target(value, depth, label)
        self.emit(depth, f'激活实体组件上的基础运动器(self.game, 目标实体={target}, 运动器名称={_text(self.world.motions[value])})')

    def do_each_player(self, value, action, depth, label):
        if self.player:
            raise RuleError(f'{label}：这条规则已经针对一名玩家，each_player 只写在不针对玩家的规则里；要影响所有人用 finish 的 others 或关卡变量')
        self.emit(depth, f'for 玩家 in {self.everyone(depth)}:')
        self.player = True
        self.actions(value, depth + 1, label + '.each_player')
        self.player = False

    # ---- objects and places ----

    def do_destroy(self, value, action, depth, label):
        self.emit(depth, f'销毁实体(self.game, 目标实体={self.target(value, depth, label)})')

    def seen(self, value, shown, depth, label):
        target = self.target(value, depth, label)
        self.emit(depth, f'激活关闭模型显示(self.game, 目标实体={target}, 是否激活={shown})')
        self.emit(depth, f'激活关闭原生碰撞(self.game, 目标实体={target}, 是否激活={shown})')

    def do_hide(self, value, action, depth, label):
        self.seen(value, False, depth, label)

    def do_show(self, value, action, depth, label):
        self.seen(value, True, depth, label)

    def do_trigger_off(self, value, action, depth, label):
        self.emit(depth, f'激活关闭碰撞触发器(self.game, 目标实体={self.target(value, depth, label)}, 触发器序号=1, 是否激活=False)')

    def do_trigger_on(self, value, action, depth, label):
        self.emit(depth, f'激活关闭碰撞触发器(self.game, 目标实体={self.target(value, depth, label)}, 触发器序号=1, 是否激活=True)')

    def do_teleport(self, value, action, depth, label):
        rotation = _vec(action.get('rotation_deg', [0, 0, 0]), label + '.rotation_deg')
        self.emit(depth, f'传送玩家_超限(self.game, 玩家实体={self.someone(label)}, 目标位置={_vec(value, label)}, 目标旋转={rotation})')

    def do_spawn(self, value, action, depth, label):
        ident = self.world.known('template', value, label, '元件或造物')
        count = int(_num(action.get('count', 1), label + '.count'))
        if not 1 <= count <= 20 or 'at' not in action:
            raise RuleError(f'{label}：spawn 要写 at（位置 [x, y, z] 或 "self"），count 写 1–20')
        nothing = self.empty('整数列表')
        spread, turn = float(_float(action.get('spread_m', 1.5), label + '.spread_m', 0, 100)), _vec(action.get('rotation_deg', [0, 0, 0]), label + '.rotation_deg')
        here = None
        if action['at'] == 'self':
            here = self.fresh('位置')
            self.emit(depth, f'{here}, _ = 获取实体位置与旋转(self.game, 目标实体={self.target("self", depth, label + ".at")})')
        for n in range(count):
            # Side by side, centred on the place.
            shift = (n - (count - 1) / 2) * spread
            if here:
                at = here if not shift else f'三维向量加法(self.game, 三维向量1={here}, 三维向量2={vector([shift, 0, 0])})'
            else:
                _vec(action['at'], label + '.at')
                x, y, z = action['at']
                at = vector([x + shift, y, z])
            self.emit(depth, f'创建元件(self.game, 元件ID={ident}, 位置={at}, 旋转={turn}, 拥有者实体=self.owner_entity, 是否覆写等级=False, 等级=1, 单位标签索引列表={nothing})')

    # ---- health, things and choices ----

    def do_heal(self, value, action, depth, label):
        unit = self.unit(action, depth, label)
        self.emit(depth, f'直接恢复生命(self.game, 恢复发起实体={unit}, 恢复目标实体={unit}, 恢复量={_float(value, label)}, 是否忽略恢复量调整=True, 产生仇恨的倍率=0.0, 产生仇恨的增量=0.0, 治疗标签列表={self.empty("字符串列表")})')

    def do_hurt(self, value, action, depth, label):
        self.emit(depth, f'损失生命(self.game, 目标实体={self.unit(action, depth, label)}, 生命损失量={_float(value, label)}, 是否致命=True, 是否可被无敌抵挡=True, 是否可被锁定生命值抵挡=True, 伤害跳字类型="普通跳字")')

    def do_revive(self, value, action, depth, label):
        if value is not True:
            raise RuleError(f'{label}：写 {{"revive": true}}')
        self.emit(depth, f'复苏玩家所有角色(self.game, 玩家实体={self.someone(label)}, 是否扣除复苏次数=False)')

    def do_status(self, value, action, depth, label):
        ident, unit = self.world.known('status', value, label, '状态'), self.unit(action, depth, label)
        layers = _num(action.get('layers', 1), label + '.layers')
        self.emit(depth, f'添加单位状态(self.game, 施加者实体={unit}, 施加目标实体={unit}, 单位状态配置ID={ident}, 施加层数={layers}, 单位状态参数字典=拼装字典(self.game, "占位", 0.0))')

    def do_clear_status(self, value, action, depth, label):
        ident, unit = self.world.known('status', value, label, '状态'), self.unit(action, depth, label)
        self.emit(depth, f'移除单位状态(self.game, 移除目标实体={unit}, 单位状态配置ID={ident}, 移除方式="所有同名并存状态", 移除者实体={unit})')

    def move(self, value, amount, sign, depth, label):
        money, things = (self.world.names.get(kind, ()) for kind in ('currency', 'item'))
        if value not in money and value not in things:
            raise RuleError(f"{label}：没有叫 {value!r} 的货币或道具（{'、'.join(sorted({*money, *things})) or '还没有'}）")
        kind = 'currency' if value in money else 'item'
        ident = self.world.known(kind, value, label, '货币或道具')
        holder, number = self.hero(depth, label), self.value(amount, depth, label + '.amount')
        node, port = ('增加背包货币数量', '货币配置ID') if kind == 'currency' else ('增加背包道具数量', '道具配置ID')
        self.emit(depth, f"{node}(self.game, 背包持有者实体={holder}, {port}={ident}, 增加值={number if sign > 0 else f'-{number}' if number.isdigit() else f'0 - {number}'})")

    def do_give(self, value, action, depth, label):
        self.move(value, action.get('amount', 1), 1, depth, label)

    def do_take(self, value, action, depth, label):
        self.move(value, action.get('amount', 1), -1, depth, label)

    def do_open_shop(self, value, action, depth, label):
        self.emit(depth, f'打开商店(self.game, 玩家实体={self.someone(label)}, 商店归属者实体={self.target(value, depth, label)}, 商店序号=1)')

    def do_choose(self, value, action, depth, label):
        ident = self.world.known('card_selector', value, label, '选择')
        cards = self.world.names['card_selector'][value]
        order = '[' + ', '.join(str(n) for n in range(1, cards['count'] + 1)) + ']'
        self.emit(depth, f'唤起卡牌选择器(self.game, 目标玩家={self.someone(label)}, 卡牌选择器索引={ident}, 选择时长={float(cards["seconds"])!r}, 选择结果对应列表={order}, '
                         f'选择显示对应列表={order}, 选择数量下限=1, 选择数量上限=1, 刷新方式="不可刷新", 刷新数量下限=0, 刷新数量上限=0, 默认返回选择={self.empty("整数列表")})')

    # ---- what players see and hear ----

    def ui(self, value, state, depth, label):
        self.emit(depth, f'设置界面控件_组_状态(self.game, 目标玩家={self.someone(label)}, 界面控件_组_索引={self.world.known("control", value, label, "界面控件")}, 显示状态="{state}")')

    def do_show_ui(self, value, action, depth, label):
        self.ui(value, '界面控件组状态_开启', depth, label)

    def do_hide_ui(self, value, action, depth, label):
        self.ui(value, '界面控件组状态_关闭', depth, label)

    def do_sound(self, value, action, depth, label):
        self.emit(depth, f'玩家播放单次2D音效(self.game, 目标实体={self.someone(label)}, 音效资产索引={self.world.look_up("sound", value, label)}, 音量=100, 播放速度=1.0)')

    def do_music(self, value, action, depth, label):
        ident = self.world.look_up('music', value, label)
        self.emit(depth, f'设置玩家背景音乐(self.game, 目标实体={self.someone(label)}, 背景音乐索引={ident}, 开始时间=0.0, 结束时间={self.world.music_seconds(ident)!r}, 音量=100, 是否循环播放=True, 循环播放间隔=0.0, 播放速度=1.0, 是否允许渐入渐出=True)')

    def do_effect(self, value, action, depth, label):
        ident, unit = self.world.look_up('effect', value, label), self.unit(action, depth, label)
        if 'on' in action:
            self.world.shows_effects.add(self.sheet.place if action['on'] == 'self' else action['on'])
        self.emit(depth, f'播放限时特效(self.game, 特效资产={ident}, 目标实体={unit}, 挂接点名称="GI_RootNode", 是否跟随目标运动=True, 是否跟随目标旋转=True, '
                         f'位置偏移=(0.0, 0.0, 0.0), 旋转偏移=(0.0, 0.0, 0.0), 缩放倍率={_float(action.get("scale", 1), label + ".scale", .01, 50)}, 是否播放自带的音效=True)')

    def do_sound_on(self, value, action, depth, label, on=True):
        """The sounds of a thing itself, by their place in its list."""
        self.emit(depth, f'启动暂停指定音效播放器(self.game, 目标实体={self.target(value, depth, label)}, 音效播放器序号={_num(action.get("number", 1), label + ".number")}, 是否恢复={on})')

    def do_sound_off(self, value, action, depth, label):
        self.do_sound_on(value, action, depth, label, False)

    def do_camera(self, value, action, depth, label):
        """Another camera for this player. One that rides on an object also says which object."""
        if value == 'back':
            return self.emit(depth, f'重置玩家镜头跟随实体(self.game, 玩家实体={self.someone(label)})')
        self.world.known('camera', value, label, '镜头')
        if self.world.riding.get(value, False) != ('on' in action):
            raise RuleError(f'{label}：mode 为 object 的镜头要写 on（跟着哪个物件），其他镜头不写')
        if 'on' in action:
            return self.emit(depth, f'设置玩家镜头跟随实体(self.game, 玩家实体={self.someone(label)}, 跟随实体={self.target(action["on"], depth, label + ".on")}, 物件镜头名称={_text(value)})')
        self.emit(depth, f'切换主镜头模板(self.game, 目标玩家列表=[{self.someone(label)}], 镜头模板名称={_text(value)})')

    def do_sky(self, value, action, depth, label):
        ident = self.world.known('environment', value, label, '天空')
        self.emit(depth, f'设置环境配置(self.game, 环境配置索引={ident}, 目标玩家列表=获取在场玩家实体列表(self.game), 是否启用天气配置=False, 天气配置序号=1)')

    def do_clock(self, value, action, depth, label):
        self.emit(depth, f'设置当前环境时间(self.game, 环境时间={_float(value, label, 0, 24)})')

    def do_notify(self, name, action, depth, label):
        signal = self.world.signals.get(name)
        if signal is None:
            raise RuleError(f'{label}：没有叫 {name!r} 的信号，请先在 signals 声明')
        arguments = []
        for field in signal['fields']:
            if field['type'] == 'entity':
                arguments.append(f"{field['name']}={self.someone(label)}")
            elif 'integer' == field['type'] and 'integer' in (self.world.variables.get(field['name']), self.world.level.get(field['name'])):
                arguments.append(f"{field['name']}={self.read(field['name'], depth, label)}")
            else:
                raise RuleError(f"{label}：信号 {name} 的字段 {field['name']} 须是实体，或同名的玩家整数变量")
        channel = self.world.sequence_for(signal)
        sequence = self.read(channel, depth, label)
        self.write(channel, f'{sequence} + 1', depth, label)
        self.emit(depth, f'发送信号(self.game, 信号名={_text(name)}, session_key={_text(name)}, round_id=1, sequence_id={sequence} + 1, ' + ', '.join(arguments) + ')')

    # ---- settling the round ----

    def outcome(self, value, label):
        if value not in OUTCOMES:
            raise RuleError(f'{label}：finish 须是 win 或 lose')
        return OUTCOMES[value]

    def do_rank(self, value, action, depth, label):
        self.emit(depth, f'设置玩家结算排名数值(self.game, 玩家实体={self.someone(label)}, 排名数值={self.value(value, depth, label)})')

    def do_leaderboard(self, value, action, depth, label):
        board = self.world.known('leaderboard', value, label, '排行榜')
        if 'value' not in action:
            raise RuleError(f'{label}：写 {{"leaderboard": "排行榜", "value": 变量名或整数}}')
        slot = self.fresh('玩家序号')
        self.emit(depth, f'{slot}: "整数" = 根据玩家GUID获取玩家序号(self.game, 玩家GUID=以实体查询GUID(self.game, 实体={self.someone(label)}))')
        self.emit(depth, f'以整数设置玩家排行榜分数(self.game, 玩家序号列表=[{slot}], 排行榜分数={self.value(action["value"], depth, label + ".value")}, 排行榜序号={board})')

    def do_achieve(self, value, action, depth, label):
        one, who = self.world.known('achievement', value, label, '成就'), self.someone(label)
        if 'to' in action:
            return self.emit(depth, f'设置成就进度计数(self.game, 设置实体={who}, 成就序号={one}, 进度计数={self.value(action["to"], depth, label + ".to")})')
        self.emit(depth, f'增加成就进度计数(self.game, 变更实体={who}, 成就序号={one}, 进度计数增加值={self.value(action.get("by", 1), depth, label + ".by")})')

    def do_score_group(self, value, action, depth, label):
        self.emit(depth, f'切换玩家竞技段位生效的计分组(self.game, 玩家实体={self.someone(label)}, 计分组序号={self.world.known("score_group", value, label, "计分组")})')

    def do_rank_points(self, value, action, depth, label):
        """What this player's ranked points change by when the round ends so for them."""
        if action.get('for') not in ENDINGS:
            raise RuleError(f"{label}：for 写哪种结局时给这个分数：{'、'.join(ENDINGS)}")
        self.emit(depth, f'设置玩家段位变化分数(self.game, 玩家实体={self.someone(label)}, 结算状态="{ENDINGS[action["for"]]}", 变化分数={self.value(value, depth, label)})')

    def do_result(self, value, action, depth, label):
        """A line of the player's row on the final scoreboard."""
        if not isinstance(value, str) or not value or 'value' not in action:
            raise RuleError(f'{label}：写 {{"result": "名称", "value": 变量名或整数}}')
        self.emit(depth, f"设置玩家结算计分板展示数据(self.game, 设置实体={self.someone(label)}, 数据顺序={_num(action.get('order', 1), label + '.order')}, 数据名称={_text(value)}, 数据值={self.value(action['value'], depth, label + '.value')})")

    def finish_team(self, number: int, result: str, depth: int, label: str) -> None:
        """One team by name has the result, every other team the opposite."""
        if self.player:
            raise RuleError(f'{label}：这条规则已经针对一名玩家，写 "team": true 按他的队伍结算')
        self.emit(depth, f'for 每名玩家 in {self.everyone(depth)}:')
        self.emit(depth + 1, f'所在队伍: "整数" = 获取自定义变量(self.game, 目标实体=每名玩家, 变量名={_text(TEAM)})')
        for word, mark in ((f'if 所在队伍 == {number}:', result), ('else:', {'胜利': '失败', '失败': '胜利'}[result])):
            self.emit(depth + 1, word)
            self.emit(depth + 2, f'设置阵营结算成功状态(self.game, 阵营=查询实体阵营(self.game, 目标实体=每名玩家), 结算状态="{mark}")')
            self.emit(depth + 2, f'设置玩家结算成功状态(self.game, 玩家实体=每名玩家, 结算状态="{mark}")')
        self.emit(depth, '结算关卡(self.game)')

    def do_finish(self, value, action, depth, label):
        mine = self.outcome(value, label)
        by_team = action.get('team', False)
        if isinstance(by_team, str):
            return self.finish_team(self.team(by_team, label + '.team'), mine, depth, label)
        if type(by_team) is not bool:
            raise RuleError(f'{label}.team 写 true（这名玩家的队伍）或队伍名')
        rest = self.outcome(action['others'], label + '.others') if 'others' in action else None
        settle = lambda who, result: ([f'设置阵营结算成功状态(self.game, 阵营=查询实体阵营(self.game, 目标实体={who}), 结算状态="{result}")'] if by_team else []) + [
            f'设置玩家结算成功状态(self.game, 玩家实体={who}, 结算状态="{result}")']
        if not self.player:
            if rest or by_team:
                raise NoPlayer(f'{label}：others 和 team 要从某名玩家出发')
            self.emit(depth, f'for 每名玩家 in {self.everyone(depth)}:')
            for line in settle('每名玩家', mine):
                self.emit(depth + 1, line)
        else:
            if rest or by_team:
                self.emit(depth, f'for 每名玩家 in {self.everyone(depth)}:')
                if by_team:
                    # The winner's own team shares the result.
                    self.emit(depth + 1, 'if 查询实体阵营(self.game, 目标实体=每名玩家) == 查询实体阵营(self.game, 目标实体=玩家):')
                    self.emit(depth + 2, settle('每名玩家', mine)[-1])
                    self.emit(depth + 1, 'else:')
                    for line in settle('每名玩家', rest or {'胜利': '失败', '失败': '胜利'}[mine]):
                        self.emit(depth + 2, line)
                else:
                    self.emit(depth + 1, settle('每名玩家', rest)[-1])
            for line in settle('玩家', mine):
                self.emit(depth, line)
        self.emit(depth, '结算关卡(self.game)')


ACTIONS = {'add': ('by',), 'set': ('to',), 'if': ('then', 'else'), 'chance': ('then', 'else'), 'after': ('do',), 'each_player': (),
           'start_motion': (),
           'destroy': (), 'hide': (), 'show': (), 'trigger_off': (), 'trigger_on': (), 'teleport': ('rotation_deg',),
           'spawn': ('at', 'count', 'spread_m', 'rotation_deg'),
           'heal': ('on',), 'hurt': ('on',), 'revive': (), 'status': ('on', 'layers'), 'clear_status': ('on',),
           'give': ('amount',), 'take': ('amount',), 'open_shop': (), 'choose': (),
           'show_ui': (), 'hide_ui': (), 'sound': (), 'music': (), 'effect': ('on', 'scale'), 'sky': (), 'clock': (), 'notify': (),
           'sound_on': ('number',), 'sound_off': ('number',), 'camera': ('on',),
           'leaderboard': ('value',), 'achieve': ('by', 'to'), 'score_group': (), 'rank_points': ('for',),
           'rank': (), 'result': ('value', 'order'), 'finish': ('others', 'team')}


LABEL_KEYS = ('name', 'text', 'size', 'anchor', 'offset_px', 'font_size', 'on', 'cases', 'countdown', 'waiting')
CASE_COMPARE = {'==': operator.eq, '>': operator.gt, '>=': operator.ge, '<': operator.lt, '<=': operator.le}


def _lua_text(template: str, fields: list[str], values: str, label: str) -> str:
    """Turn 'coins {score} / 10' into a Lua concatenation over the signal's field values."""
    parts, at = [], 0
    for match in re.finditer(r'\{([^{}]+)\}', template):
        if match.start() > at:
            parts.append(json.dumps(template[at:match.start()], ensure_ascii=False))
        name = match.group(1)
        if name not in fields:
            raise RuleError(f'{label}：文字里的 {{{name}}} 不是这个信号的字段')
        parts.append(f'tostring({values}[{json.dumps(name, ensure_ascii=False)}])')
        at = match.end()
    if at < len(template):
        parts.append(json.dumps(template[at:], ensure_ascii=False))
    return ' .. '.join(parts) or '""'


def screen_script(labels: Any, signals: dict[str, dict[str, Any]], defaults: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    """Lua for text labels that show signal values. Returns the script and the control templates it uses."""
    if not isinstance(labels, list) or not labels:
        raise RuleError('ui.labels 须是非空列表')
    import math

    templates, lines, handlers, names, counters = [], [], {}, set(), []
    lines += ['local labels = {}', '', 'local function place(template, name, ax, ay, x, y, w, h)',
              '    local control = assert(game.InstantiateClientUIControl(template, script.object))',
              '    control.name = name', '    control:SetAnchorMin(ax, ay)', '    control:SetAnchorMax(ax, ay)',
              '    control:SetPivot(ax, ay)', '    control:SetSizeDelta(w, h)', '    control:SetAnchoredPosition(x, y)',
              '    control:SetActive(true)', '    control:SetVisible(true)', '    return control', 'end', '',
              # Controls exist from OnStart on: the client returns nothing for them during OnInit.
              'function OnStart()']
    for i, label in enumerate(labels, 1):
        where = f'ui.labels[{i}]'
        if not isinstance(label, dict) or set(label) - set(LABEL_KEYS) or not {'name', 'text', 'size'} <= set(label):
            raise RuleError(f"{where}：须有 name、text、size，可写 {'、'.join(LABEL_KEYS)}")
        name = label['name']
        if not isinstance(name, str) or not name or name in names:
            raise RuleError(f'{where}：name 须唯一')
        names.add(name)
        if not isinstance(label['text'], str) or not isinstance(label.get('cases', []), list):
            raise RuleError(f'{where}：text 需要文字，cases 需要按顺序列出的规则')
        if 'waiting' in label and (not label.get('on') or not isinstance(label['waiting'], str)):
            raise RuleError(f'{where}：waiting 是首条消息前的提示文字，需要同时写 on')
        size = label['size']
        if not isinstance(size, list) or len(size) != 2 or any(type(v) not in (int, float) or v <= 0 for v in size):
            raise RuleError(f'{where}：size 须是 [宽, 高] 像素')
        anchor = label.get('anchor', 'center')
        if anchor not in ANCHORS:
            raise RuleError(f"{where}：anchor 须是 {'、'.join(ANCHORS)}")
        offset = label.get('offset_px', [0, 0])
        if not isinstance(offset, list) or len(offset) != 2 or any(type(v) not in (int, float) for v in offset):
            raise RuleError(f'{where}：offset_px 须是 [x, y] 像素')
        template = f'Label{i}'
        templates.append({'name': template, 'kind': 'text', 'size': [size[0], size[1]]})
        ax, ay = ANCHORS[anchor]
        key = json.dumps(name, ensure_ascii=False)
        lines.append(f'    labels[{key}] = place(SCREEN.{template}, {key}, {ax}, {ay}, {offset[0]}, {offset[1]}, {size[0]}, {size[1]})')
        if 'font_size' in label:
            if type(label['font_size']) is not int or not 1 <= label['font_size'] <= 200:
                raise RuleError(f'{where}：font_size 须是 1–200 的整数')
            lines.append(f"    labels[{key}].adaptiveFontSize = false")
            lines.append(f"    labels[{key}].fontSize = {label['font_size']}")
        if 'countdown' in label:
            seconds = label['countdown']
            if type(seconds) not in (int, float) or not 0 < seconds <= 86400 or 'on' in label or 'cases' in label:
                raise RuleError(f'{where}：countdown 写倒计时秒数，不和 on、cases 同用')
            if set(re.findall(r'\{([^{}]+)\}', label['text'])) - {'left'}:
                raise RuleError(f'{where}：倒计时文字只能用 {{left}}（剩余秒数）')
            counters.append((key, seconds, label['text']))
            initial_text = _lua_text(label['text'], ['left'], 'values', where)
            initial_text = initial_text.replace('tostring(values["left"])', str(math.ceil(seconds)))
            lines.append(f'    labels[{key}].text = {initial_text}')
            continue
        signal_name = label.get('on')
        if signal_name is None:
            if '{' in label['text'] or 'cases' in label:
                raise RuleError(f'{where}：文字要随数值变化时须写 on（哪个信号来更新它）')
            lines.append(f"    labels[{key}].text = {json.dumps(label['text'], ensure_ascii=False)}")
            continue
        signal = signals.get(signal_name)
        if signal is None:
            raise RuleError(f'{where}：没有叫 {signal_name!r} 的信号')
        fields = [f['name'] for f in signal['fields']]
        start = {f: defaults.get(f, 0) for f in fields}
        # Before the first message (and again on reconnect) resolve the same
        # first matching case using the declared player and level defaults.
        initial = None
        body = []
        for j, case in enumerate(label.get('cases', []), 1):
            cwhere = f'{where}.cases[{j}]'
            ops = [op for op in CASE_COMPARE if op in case] if isinstance(case, dict) else []
            if (len(ops) != 1 or set(case) != {'field', 'text', ops[0]} or case.get('field') not in fields
                    or not isinstance(case['text'], str)):
                raise RuleError(f'{cwhere}：写 field（信号字段）、一个比较和 text')
            op = ops[0]
            if type(case[op]) not in (int, float) or not math.isfinite(case[op]):
                raise RuleError(f'{cwhere}：比较值须是有限数字')
            value = start[case['field']]
            if initial is None and type(value) in (int, float) and CASE_COMPARE[op](value, case[op]):
                initial = case['text']
            word = 'if' if j == 1 else 'elseif'
            body.append(f"        {word} values[{json.dumps(case['field'], ensure_ascii=False)}] {op} {case[op]} then")
            body.append(f"            labels[{key}].text = {_lua_text(case['text'], fields, 'values', cwhere)}")
        initial = label['text'] if initial is None else initial
        for f, v in start.items():
            initial = initial.replace('{' + f + '}', str(v))
        initial = label.get('waiting', initial)
        lines.append(f'    labels[{key}].text = {json.dumps(initial, ensure_ascii=False)}')
        text = _lua_text(label['text'], fields, 'values', where)
        if body:
            body += ['        else', f'            labels[{key}].text = {text}', '        end']
        else:
            body = [f'        labels[{key}].text = {text}']
        handlers.setdefault(signal_name, (fields, []))[1].extend(body)
    for signal_name, (fields, body) in handlers.items():
        key = json.dumps(signal_name, ensure_ascii=False)
        # Three envelope values come first; the declared fields follow in order.
        unpack = ', '.join(f'[{json.dumps(f, ensure_ascii=False)}] = params[{3 + n}]' for n, f in enumerate(fields, 1))
        # Each subscription has independent state. Reject a stale or malformed packet
        # before it changes either the screen or the last accepted sequence.
        lines += ['    do', '    local session, round, last = nil, -1, 0',
                  f'    script:RegisterServerSignalHandler({key}, function(_, params)',
                  '        local channel, turn, seq = params[1], params[2], params[3]',
                  '        if type(channel) ~= "string" or (session and session ~= channel) then return end',
                  '        if type(turn) ~= "number" or turn < 0 or turn % 1 ~= 0 or turn < round then return end',
                  '        if type(seq) ~= "number" or seq < 1 or seq > 2147483647 or seq % 1 ~= 0 then return end',
                  '        local previous = turn == round and last or 0']
        if signals[signal_name].get('policy') == 'ordered':
            lines.append('        if seq ~= previous + 1 then return end')
        else:
            lines.append('        if seq <= previous then return end')
        for n, field in enumerate(signals[signal_name]['fields'], 4):
            p = f'params[{n}]'
            if field['type'] == 'integer':
                lines.append(f'        if type({p}) ~= "number" or {p} % 1 ~= 0 then return end')
            else:
                lines.append(f'        if {p} == nil then return end')
        lines += ['        session, round, last = channel, turn, seq',
                  f'        local values = {{{unpack}}}', *body, '    end)', '    end']
    lines += ['end', '']
    if counters:
        # Counted on the player's screen from the moment it opens; the server keeps its own timer.
        lines.insert(0, 'local elapsed = 0')
        start = lines.index('function OnStart()') + 1
        lines[start:start] = ['    elapsed = 0', '    script:EnableUpdate(true)']
        lines += ['function OnUpdate(deltaTime)', '    elapsed = elapsed + deltaTime']
        for key, seconds, text in counters:
            lines += ['    do', f'        local values = {{["left"] = math.max(0, math.ceil({seconds} - elapsed - 1e-6))}}',
                      f"        local text = {_lua_text(text, ['left'], 'values', 'countdown')}",
                      f'        if labels[{key}].text ~= text then labels[{key}].text = text end', '    end']
        lines.append(f'    if elapsed >= {max(c[1] for c in counters)} then script:EnableUpdate(false) end')
        lines += ['end', '']
    lines += ['function OnDestroy()']
    lines += [f'    script:UnregisterServerSignalHandler({json.dumps(s, ensure_ascii=False)})' for s in handlers]
    lines += ['end', '']
    return '\n'.join(lines), templates

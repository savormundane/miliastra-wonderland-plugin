"""Write server Graph Code for the common rules of a game description.

A rule says what happens when something occurs: a character steps into an object's
trigger, for now. Its actions change player variables, tell the player's screen,
remove or hide objects, move the player, and end the round. Each rule becomes one
ordinary Graph Code file that the usual checker and compiler handle, so a creator can
open it, read it and keep editing it by hand.
"""
from __future__ import annotations

import json
from typing import Any

SEQUENCE = '信号序号'  # per-player counter that keeps snapshot signals strictly increasing
COMPARE = ('==', '>', '>=', '<', '<=')
OUTCOMES = {'win': '胜利', 'lose': '失败'}


class RuleError(ValueError):
    pass


def _num(value: Any, label: str) -> str:
    if type(value) is not int:
        raise RuleError(f'{label} 须是整数')
    return str(value)


def _vec(value: Any, label: str) -> str:
    if not isinstance(value, list) or len(value) != 3 or any(type(v) not in (int, float) for v in value):
        raise RuleError(f'{label} 须是三个数 [x, y, z]')
    return '(' + ', '.join(repr(float(v)) for v in value) + ')'


class Writer:
    def __init__(self, variables: dict[str, str], signals: dict[str, dict[str, Any]], objects: set[str]):
        self.variables = variables  # player variable name -> type
        self.signals = signals
        self.objects = objects
        self.lines: list[str] = []
        self.count = 0
        self.uses_sequence = False

    def fresh(self, stem: str) -> str:
        self.count += 1
        return f'{stem}{self.count}'

    def emit(self, depth: int, text: str) -> None:
        self.lines.append('    ' * depth + text)

    def integer_var(self, name: Any, label: str) -> str:
        if self.variables.get(name) != 'integer':
            raise RuleError(f'{label}：玩家没有叫 {name!r} 的整数变量，请先在 players.variables 声明')
        return name

    def target(self, value: Any, depth: int, label: str) -> str:
        if value == 'self':
            return 'self.owner_entity'
        if value not in self.objects:
            raise RuleError(f'{label}：场景里没有叫 {value!r} 的物件（写 self 表示自己）')
        name = self.fresh('目标')
        self.emit(depth, f'{name} = 以GUID查询实体(self.game, GUID=native_id({json.dumps("entity:" + value, ensure_ascii=False)}))')
        return name

    def read(self, variable: str, depth: int) -> str:
        name = self.fresh('值')
        self.emit(depth, f'{name}: "整数" = 获取自定义变量(self.game, 目标实体=玩家, 变量名={json.dumps(variable, ensure_ascii=False)})')
        return name

    def write(self, variable: str, expression: str, depth: int) -> None:
        self.emit(depth, f'设置自定义变量(self.game, 目标实体=玩家, 变量名={json.dumps(variable, ensure_ascii=False)}, '
                         f'变量值={expression}, 是否触发事件=False)')

    def condition(self, rule: dict[str, Any], depth: int, label: str) -> str:
        variable = self.integer_var(rule.get('var'), label)
        ops = [op for op in COMPARE if op in rule]
        if len(ops) != 1:
            raise RuleError(f'{label}：条件须写一个比较 ' + ' '.join(COMPARE))
        op = ops[0]
        bound = int(_num(rule[op], label))
        value = self.read(variable, depth)
        # Graph Code compares with == and >; integer bounds turn the rest into those two.
        return {'==': f'{value} == {bound}', '>': f'{value} > {bound}', '>=': f'{value} > {bound - 1}',
                '<': f'{bound} > {value}', '<=': f'{bound + 1} > {value}'}[op]

    def actions(self, items: Any, depth: int, label: str) -> None:
        if not isinstance(items, list) or not items:
            raise RuleError(f'{label} 须是动作列表')
        for i, action in enumerate(items, 1):
            self.action(action, depth, f'{label}[{i}]')

    def action(self, action: Any, depth: int, label: str) -> None:
        if not isinstance(action, dict) or len(set(action) & ACTIONS) != 1:
            raise RuleError(f'{label} 须是一个动作：' + '、'.join(sorted(ACTIONS)))
        kind = next(iter(set(action) & ACTIONS))
        extra = set(action) - {kind} - set(ACTION_OPTIONS.get(kind, ()))
        if extra:
            raise RuleError(f"{label}：{kind} 不认识 {'、'.join(sorted(extra))}")
        value = action[kind]
        if kind == 'add':
            variable = self.integer_var(value, label)
            current = self.read(variable, depth)
            self.write(variable, f"{current} + {_num(action.get('by', 1), label + '.by')}", depth)
        elif kind == 'set':
            variable = self.integer_var(value, label)
            self.write(variable, _num(action.get('to'), label + '.to'), depth)
        elif kind == 'notify':
            self.notify(value, depth, label)
        elif kind == 'destroy':
            target = self.target(value, depth, label)
            self.emit(depth, f'销毁实体(self.game, 目标实体={target})')
        elif kind in ('hide', 'show'):
            target = self.target(value, depth, label)
            flag = 'True' if kind == 'show' else 'False'
            self.emit(depth, f'激活关闭模型显示(self.game, 目标实体={target}, 是否激活={flag})')
            self.emit(depth, f'激活关闭原生碰撞(self.game, 目标实体={target}, 是否激活={flag})')
        elif kind == 'trigger_off':
            target = self.target(value, depth, label)
            self.emit(depth, f'激活关闭碰撞触发器(self.game, 目标实体={target}, 触发器序号=1, 是否激活=False)')
        elif kind == 'teleport':
            rotation = _vec(action.get('rotation_deg', [0, 0, 0]), label + '.rotation_deg')
            self.emit(depth, f'传送玩家(self.game, 玩家实体=玩家, 目标位置={_vec(value, label)}, 目标旋转={rotation})')
        elif kind == 'finish':
            if value not in OUTCOMES:
                raise RuleError(f'{label}：finish 须是 win 或 lose')
            self.emit(depth, f'设置玩家结算成功状态(self.game, 玩家实体=玩家, 结算状态="{OUTCOMES[value]}")')
            self.emit(depth, '结算关卡(self.game)')
        elif kind == 'if':
            test = self.condition(value, depth, label)
            self.emit(depth, f'if {test}:')
            self.actions(action.get('then'), depth + 1, label + '.then')
            if 'else' in action:
                self.emit(depth, 'else:')
                self.actions(action['else'], depth + 1, label + '.else')

    def notify(self, name: Any, depth: int, label: str) -> None:
        signal = self.signals.get(name)
        if signal is None:
            raise RuleError(f'{label}：没有叫 {name!r} 的信号，请先在 signals 声明')
        arguments = []
        for field in signal['fields']:
            if field['type'] == 'entity':
                arguments.append(f"{field['name']}=玩家")
            elif self.variables.get(field['name']) == field['type'] == 'integer':
                arguments.append(f"{field['name']}={self.read(field['name'], depth)}")
            else:
                raise RuleError(f"{label}：信号 {name} 的字段 {field['name']} 须是实体，或同名的玩家整数变量")
        self.uses_sequence = True
        sequence = self.read(SEQUENCE, depth)
        self.write(SEQUENCE, f'{sequence} + 1', depth)
        self.emit(depth, f'发送信号(self.game, 信号名={json.dumps(name, ensure_ascii=False)}, '
                         f'session_key={json.dumps(name, ensure_ascii=False)}, round_id=1, sequence_id={sequence} + 1, '
                         + ', '.join(arguments) + ')')


ACTIONS = {'add', 'set', 'notify', 'destroy', 'hide', 'show', 'trigger_off', 'teleport', 'finish', 'if'}
ACTION_OPTIONS = {'add': ('by',), 'set': ('to',), 'teleport': ('rotation_deg',), 'if': ('then', 'else')}


def _graph(graph_id: str, graph_name: str, handlers: list[str]) -> str:
    head = ['"""', f'graph_id: {graph_id}', f'graph_name: {graph_name}', 'graph_type: server',
            'description: 由游戏描述的规则生成，可直接改写', '"""',
            'from app.runtime.engine.graph_prelude_server import *', '', '', 'class Rule:',
            '    def __init__(self, game, owner_entity):', '        self.game = game',
            '        self.owner_entity = owner_entity', '']
    tail = ['', '    def register_handlers(self):', '        return', '']
    return '\n'.join(head + handlers + tail)


def timer_rule(graph_id: str, graph_name: str, timer: str, actions: Any, *, variables: dict[str, str],
               signals: dict[str, dict[str, Any]], objects: set[str], label: str) -> tuple[str, bool]:
    """Graph Code on the player template: start the countdown when the player appears, act when it ends."""
    writer = Writer(dict(variables, **{SEQUENCE: 'integer'}), signals, objects)
    writer.actions(actions, 2, label)
    name = json.dumps(timer, ensure_ascii=False)
    handlers = ['    def on_实体创建时(self, 事件源实体, 事件源GUID):',
                f'        启动全局计时器(self.game, 目标实体=self.owner_entity, 计时器名称={name})', '',
                '    def on_全局计时器触发时(self, 事件源实体, 事件源GUID, 计时器名称):',
                '        玩家 = self.owner_entity',
                f'        if 计时器名称 == {name}:',
                *['    ' + line for line in writer.lines]]
    return _graph(graph_id, graph_name, handlers), writer.uses_sequence


def enter_rule(graph_id: str, graph_name: str, actions: Any, *, variables: dict[str, str],
               signals: dict[str, dict[str, Any]], objects: set[str], label: str) -> tuple[str, bool]:
    """Graph Code for: a character enters this object's trigger, then the actions run for its player."""
    writer = Writer(dict(variables, **{SEQUENCE: 'integer'}), signals, objects)
    writer.actions(actions, 2, label)
    head = [
        '"""',
        f'graph_id: {graph_id}',
        f'graph_name: {graph_name}',
        'graph_type: server',
        'description: 由游戏描述的规则生成，可直接改写',
        '"""',
        'from app.runtime.engine.graph_prelude_server import *',
        '',
        '',
        'class Rule:',
        '    def __init__(self, game, owner_entity):',
        '        self.game = game',
        '        self.owner_entity = owner_entity',
        '',
        '    def on_进入碰撞触发器时(self, 进入者实体, 进入者实体GUID, 触发器实体, 触发器实体GUID, 触发器序号):',
        '        玩家 = 获取角色归属的玩家实体(self.game, 进入者实体)',
    ]
    tail = ['', '    def register_handlers(self):', '        return', '']
    return '\n'.join(head + writer.lines + tail), writer.uses_sequence


ANCHORS = {
    'center': (0.5, 0.5), 'top': (0.5, 1), 'bottom': (0.5, 0), 'left': (0, 0.5), 'right': (1, 0.5),
    'top-left': (0, 1), 'top-right': (1, 1), 'bottom-left': (0, 0), 'bottom-right': (1, 0),
}
LABEL_KEYS = ('name', 'text', 'size', 'anchor', 'offset_px', 'font_size', 'on', 'cases', 'countdown')
CASE_COMPARE = {'==': '==', '>': '>', '>=': '>=', '<': '<', '<=': '<='}


def _lua_text(template: str, fields: list[str], values: str, label: str) -> str:
    """Turn 'coins {score} / 10' into a Lua concatenation over the signal's field values."""
    import re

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
    import re

    templates, lines, handlers, names, counters = [], [], {}, set(), []
    lines += ['local labels = {}', '', 'local function place(template, name, ax, ay, x, y, w, h)',
              '    local control = assert(game.InstantiateClientUIControl(template, script.object))',
              '    control.name = name', '    control:SetAnchorMin(ax, ay)', '    control:SetAnchorMax(ax, ay)',
              '    control:SetPivot(ax, ay)', '    control:SetSizeDelta(w, h)', '    control:SetAnchoredPosition(x, y)',
              '    control:SetActive(true)', '    control:SetVisible(true)', '    return control', 'end', '',
              'function OnInit()']
    for i, label in enumerate(labels, 1):
        where = f'ui.labels[{i}]'
        if not isinstance(label, dict) or set(label) - set(LABEL_KEYS) or not {'name', 'text', 'size'} <= set(label):
            raise RuleError(f"{where}：须有 name、text、size，可写 {'、'.join(LABEL_KEYS)}")
        name = label['name']
        if not isinstance(name, str) or not name or name in names:
            raise RuleError(f'{where}：name 须唯一')
        names.add(name)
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
            lines.append(f"    labels[{key}].text = {_lua_text(label['text'], ['left'], 'values', where).replace('tostring(values["left"])', str(math.ceil(seconds)))}")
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
        initial = label['text']
        for f, v in start.items():
            initial = initial.replace('{' + f + '}', str(v))
        lines.append(f'    labels[{key}].text = {json.dumps(initial, ensure_ascii=False)}')
        body = []
        for j, case in enumerate(label.get('cases', []), 1):
            cwhere = f'{where}.cases[{j}]'
            ops = [op for op in CASE_COMPARE if op in case] if isinstance(case, dict) else []
            if len(ops) != 1 or set(case) - {'field', 'text', ops[0]} or case.get('field') not in fields:
                raise RuleError(f'{cwhere}：写 field（信号字段）、一个比较和 text')
            op = ops[0]
            if type(case[op]) not in (int, float):
                raise RuleError(f'{cwhere}：比较值须是数字')
            word = 'if' if j == 1 else 'elseif'
            body.append(f"        {word} values[{json.dumps(case['field'], ensure_ascii=False)}] {op} {case[op]} then")
            body.append(f"            labels[{key}].text = {_lua_text(case['text'], fields, 'values', cwhere)}")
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
        lines += [f'    script:RegisterServerSignalHandler({key}, function(_, params)',
                  f'        local values = {{{unpack}}}', *body, '    end)']
    lines += ['end', '']
    if counters:
        # Counted on the player's screen from the moment it opens; the server keeps its own timer.
        lines.insert(0, 'local elapsed = 0')
        lines += ['function OnUpdate(deltaTime)', '    elapsed = elapsed + deltaTime']
        for key, seconds, text in counters:
            lines += [f'    do', f'        local values = {{["left"] = math.max(0, math.ceil({seconds} - elapsed))}}',
                      f"        labels[{key}].text = {_lua_text(text, ['left'], 'values', 'countdown')}", '    end']
        lines += ['end', '']
    lines += ['function OnDestroy()']
    lines += [f'    script:UnregisterServerSignalHandler({json.dumps(s, ensure_ascii=False)})' for s in handlers]
    lines += ['end', '']
    return '\n'.join(lines), templates

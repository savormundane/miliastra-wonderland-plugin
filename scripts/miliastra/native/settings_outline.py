"""What can be written for every record of a level that was read back, as a page beside the description."""
from __future__ import annotations

import json

from miliastra.native import record_views as R, section_views as S, views as V
from miliastra.native.component_views import PARTS, Block, Inside, Movers, Targets, Words as Tags
from miliastra.native.value_views import Variable
from miliastra.native.readback import CONFIGS, SIMPLE, WORDS

KINDS = {'graph': '节点图', 'template': '元件', 'entity': '物件', 'faction': '阵营', 'point': '预设点', 'curve': '数值曲线', 'affix_group': '词条组', 'layout': '界面布局'}
# Settings that are put together in a way of their own.
OWN = {R.Area: '{"kind": "box" / "sphere" / "capsule", 尺寸和偏移照读出来的写}', R.Effects: '效果列表，每项 {"效果名": 值}，如 {"speed_percent": 20}', R.Lasting: '秒数，一直有效时不写',
       R.Search: '{"radius_m", "height_m", "angle_deg"} 等索敌范围', R.Levels: '每级需要的经验，数字列表', R.CameraLook: '[左右, 上下]', Targets: '对谁生效的列表', Tags: '文字列表', Variable: '{"name", "type", "default"}，类型不能改', Movers: '运动列表，照读出来的写',
       S.Foes: '敌对阵营名的列表', S.Ranking: '排名规则，照读出来的写'}


def _ways(value):
    if isinstance(value, V.Vector):
        return {2: '两个数', 3: '三个数'}[value.size]
    if isinstance(value, (V.Named, V.Ref)):
        return '、'.join(dict.fromkeys(KINDS.get(kind) or WORDS.get(kind, kind) for kind in value.kinds)) + '的名字或编号'
    if isinstance(value, V.Choice) or getattr(value, 'table', None) and isinstance(value.table, dict):
        words = '、'.join(json.dumps(word, ensure_ascii=False) if not isinstance(word, str) else word for word in value.table)
        return words if isinstance(value, V.Choice) else f'列表，可写 {words}'
    for kind, word in ((V.Colour, '颜色 #rrggbb 或 #rrggbbaa'), (V.Flag, '开关'), (V.Numbers, '编号或名字的列表'), (V.Text, '文字'), (R.Seconds, '秒数'), (V.Whole, '整数'), (V.Real, '数字')):
        if isinstance(value, kind):
            return word
    return '照读出来的写'


def _rows(view, depth, only=None):
    usual = getattr(view, 'usual', {})
    for name, part in view.parts.items():
        if only is not None and name not in only:
            continue
        said, inner = ('蓄力那一段，写法和从 `clips` 到 `combo_windows` 的一样', None) if part is R.SKILL.parts['charged'] else _part(part)
        if usual.get(name) is not None:
            said = f'{said}（默认 {json.dumps(usual[name], ensure_ascii=False)}）' if said else said
        yield '  ' * depth + f'- `{name}`' + (f'：{said}' if said else '')
        if inner is not None:
            yield from _inside(inner, depth + 1)


def _inside(view, depth):
    if isinstance(view, V.Kinds):
        yield from _rows(view.common, depth)
        for word, (_, own) in view.table.items():
            names = list(_rows(own, depth + 1)) if hasattr(own, 'parts') and own.parts else []
            yield '  ' * depth + f'- `"kind": "{word}"`'
            yield from names
    elif hasattr(view, 'parts') and all(part is not None for part in view.parts.values()):
        yield from _rows(view, depth)


def _part(part):
    """The words for a setting, and the view of what it holds."""
    if isinstance(part, Block):
        return _part(part.view.parts[part.single]) if part.single else ('', part.view)
    if type(part) in OWN:
        return OWN[type(part)], None
    if isinstance(part, V.One):
        return '列表，每项 ' + _part(part.rows.view.parts[part.name])[0], None
    if isinstance(part, V.Rows):
        view = part.view.view if isinstance(part.view, Inside) else part.view
        return (OWN[type(view)] + ' 的列表', None) if type(view) in OWN else ('列表，每项', view)
    if isinstance(part, (V.Part, R.Merged)):
        view = part.view if isinstance(part, V.Part) else part.part.view
        return (OWN[type(view)], None) if type(view) in OWN else ('', view)
    if isinstance(part, R.Marks):
        return '列表，可写 ' + '、'.join(map(str, part.words)), None
    if isinstance(part, R.SkillSlots):
        return '{"按键": "技能名"}，按键可写 ' + '、'.join(part.keys) + '，前面加 air_ 是在空中时', None
    return (_ways(part.value), None) if isinstance(part, V.Setting) else ('照读出来的写', None)


def outline(files):
    """FILES: the settings that were read, file by file."""
    from game_existing import KIND_OF

    lines = ['# 每类能写的设置', '', '`source/records/` 的文件里，没写出来的设置就是默认值，或者关掉、没有。要改哪一项就写哪一项，其余原样保留。`name` 是编辑器里的名字，和左边的名字相同时不写。',
             '列表可以加项、删项、改项。写错名字或超出范围时，更新会指出是哪一处，不写进关卡。']
    for file, rows in files.items():
        kind = KIND_OF[file]
        if kind == 'unit':
            continue
        lines += ['', f"## {file}.json：{ {'element': '元件的设置', 'object': '和元件不同的物件'}.get(kind, WORDS[kind]) }", '']
        if kind == 'object':
            lines.append('只列物件和它的元件不同的设置，能写的和 elements.json 一样；去掉一项就和元件相同，写 null 表示元件有而它没有。')
        elif kind == 'control':
            lines += ['- `in`：所在的分组或布局（只读）', '- `hidden`：开关', '- `place`：', *_rows(S.FRAME, 1), '  - `touch`、`gamepad`、`other`：手机、手柄和其他设备上和电脑不同时，各写一份', '- 内容，看 `kind`：']
            present = {row['kind'] for row in rows.values() if isinstance(row.get('kind'), str)}
            for word, _, view in S.CONTENTS.values():
                if word in present and (view.parts or word == 'custom_button'):
                    lines += [f'  - `"kind": "{word}"`', *_rows(view, 2), *(_rows(S.BUTTON_FACE, 2) if word == 'custom_button' else ())]
        elif kind == 'element':
            units = files.get('units', {})
            present = {name for side in (rows, units, files.get('objects', {})) for row in side.values() for name in row}
            lines += ['这里列的是这个关卡的元件、物件、玩家、角色和关卡实体用到的功能。', '', *_rows(V.View(**{name: Block(4, *PARTS[name]) for name in PARTS if name in present}), 0)]
        elif kind == 'environment':
            lines += [*SKY, '', '没列出来的项是编辑器新建环境的默认值。跟着时间走的天空，数字和颜色都可以写成一天里的时间表：`[["6:30", 2], ["12:00", 0]]`；固定在几点时只用那个时刻的值。']
        else:
            view = S.SETTINGS if kind == 'settings' else CONFIGS[kind][1] if kind in CONFIGS else SIMPLE[kind]
            lines += list(_rows(view, 0)) or ['只有名字。']
    return '\n'.join(lines) + '\n'


SKY = ('- `hour`：固定在几点，0 到 23', '- `follow_clock`：true 跟着关卡时间走，和 hour 二选一',
       '- `stars`：{"density": 0 到 100, "strength": 数字}，不写就没有', '- `milky_way`：{"strength": 数字, "color": 颜色}，不写就没有', '- `clouds`：{"strength": 数字}，不写就没有',
       '- `light_angle_deg`：主光源的角度，[x, y, z]', '- `brightness`、`blur`、`light_color`：主光源的强度、模糊程度、受光颜色', '- `halo_color`、`halo`：光晕颜色和强度', '- `horizon`：天际线强度',
       '- `backdrop`：天空背景色，向阳一侧上下层 `sunward_top`、`sunward_low`，背阳一侧上下层 `away_top`、`away_low`', '- `ambient`：环境颜色，顶面 `top`、侧面 `side`、地面 `ground`',
       '- `sun`：太阳的 `color`、`brightness`、`angle_deg`、轨迹倾斜 `tilt_deg`、`size`', '- `moon`：月亮的 `color`、`brightness`、`angle_deg`、`tilt_deg`、`size`、圆缺 `phase`')


__all__ = ['outline']

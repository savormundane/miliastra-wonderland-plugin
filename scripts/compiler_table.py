"""Binds the node table to the bundled Graph Code compiler: which nodes it offers, their ports and their stored form."""
from functools import lru_cache
import ast
import re

from ayaya_bridge import bundled_specs, native_semantic_mapping
from node_table import TABLE, enum_values, nodes, options

TYPES = {
    'Ety': '实体', 'Gid': 'GUID', 'Int': '整数', 'Bol': '布尔值', 'Flt': '浮点数', 'Str': '字符串', 'Vec': '三维向量',
    'Fct': '阵营', 'Cfg': '配置ID', 'Pfb': '元件ID', 'Struct': '结构体', 'Cred': '玩家凭证', 'Loc': '局部变量',
    'Snapshot': '自定义变量快照', 'Enum': '枚举',
}
CATEGORIES = {'Execution': '执行节点', 'Query': '查询节点', 'Arithmetic': '运算节点', 'Trigger': '事件节点', 'Control': '流程控制节点'}
# Graph kinds the compiler writes. A node outside them is readable and audited only.
WRITABLE = {'server': {'server'}, 'client': {'filter', 'skill'}}
# The bundled definition of 创建实体 returns an entity the game node does not have.
ABSENT = {(70, 'out', '创建后实体')}
# Names the game used between the bundled definitions and the table.
FORMER = {208: ('余运算',)}
# Graph Code writes these as `return`, and the compiler builds the node under its own name and port.
RETURNS = {200000, 200122}
# Signals and structures take their ports from a declaration, so the table does not fix them.
DECLARED = {300000, 300001, 300002, 300003, 300004}
# Readable and audited, but bound to a declaration the compiler cannot make yet.
UNBOUND = {300005, 200124, 200160, 200161, 833, 4553, 4556, 4560}

# A hit box has over thirty ports. These have a neutral value, which the editor also fills in or leaves blank.
HIT_BOXES = range(200111, 200117)
ORIGIN = (0.0, 0.0, 0.0)
NEUTRAL = {
    '伤害增量': 0.0, '攻击盒实体类型筛选列表': None, '触发类型': '每个实体只触发一次', '攻击盒为扇形时的内半径': 0.0,
    '攻击层筛选': '只命中受击盒', '攻击标签列表': None, '元素类型': '元素类型_无', '元素攻击强效': 0.0, '打击类型': '默认',
    '攻击类型': '近战攻击', '打断值': 0.0, '是否是绝对伤害': False, '受击击退朝向': '攻击者与受击点的连线',
    '是否屏蔽伤害跳字': False, '命中场景特效': None, '命中场景特效偏移': ORIGIN, '命中场景特效旋转': ORIGIN,
    '命中场景特效缩放': 1.0, '命中特效': None, '命中特效偏移': ORIGIN, '命中特效旋转': ORIGIN, '命中特效缩放': 1.0,
    '本次攻击的仇恨倍率': 1.0, '本次攻击的仇恨增量': 0, '命中水平冲量': 0.0, '命中垂直冲量': 0.0,
}


def identifier(text):
    """The spelling Graph Code uses: 激活/关闭寻路阻挡 -> 激活关闭寻路阻挡, 三维向量：上方 -> 三维向量_上方"""
    text = re.sub(r'\W+', '_', text.replace('/', '')).strip('_')
    return '_' + text if text[:1].isdigit() else text


def port_identifier(text):
    return identifier(text.replace('/', '_'))


def type_text(token):
    """'L<Int>' -> 整数列表, 'D<Cred,Str>' -> 玩家凭证-字符串字典"""
    if token.startswith('E<'):
        return '枚举'
    if token.startswith('R<'):
        return '泛型'
    if token.startswith('L<'):
        return type_text(token[2:-1]) + '列表'
    if token.startswith('D<'):
        if 'R<' in token:
            return '泛型字典'
        key, value = token[2:-1].split(',', 1)
        return f'{type_text(key)}-{type_text(value)}字典'
    return TYPES[token]


def compatible(declared, token):
    """Whether a bundled port type can stand for a table type."""
    found = type_text(token)
    return (declared == found or '泛型' in found and ('泛型' in declared or declared in ('字典', '枚举'))
            or found == '枚举列表' and declared in ('枚举', '阵营列表'))


def visible(row, side):
    return [(index, pin) for index, pin in enumerate(row.get(side, ())) if not options(pin).get('hidden')]


def bind_ports(row, side, declared):
    """Table position of each bundled port, by name first and by order among the rest."""
    pins = visible(row, side)
    bound, free = {}, []
    by_name = {}
    for index, pin in pins:
        by_name.setdefault(port_identifier(pin[0]), (index, pin))
        by_name.setdefault(pin[0], (index, pin))
    for name, kind in declared:
        hit = by_name.get(name)
        if hit and compatible(kind, hit[1][1]) and hit[0] not in bound.values():
            bound[name] = hit[0]
        else:
            free.append((name, kind))
    rest = [(index, pin) for index, pin in pins if index not in bound.values()]
    for name, kind in free:
        match = next(((index, pin) for index, pin in rest if compatible(kind, pin[1])), None)
        if match is None:
            raise ValueError(f'{row["id"]} {row["zh"]}: {name} {kind} has no table port')
        rest.remove(match)
        bound[name] = match[0]
    return bound, rest


def choice_texts(row, token):
    """The concrete types a generic port accepts, as Graph Code writes them."""
    result = []
    for name in re.findall(r'R<(\w)>', token):
        for choice in row.get('choices', {}).get(name, ()):
            if choice.startswith('E<'):
                continue
            text = '字典' if choice == 'D' else type_text(choice)
            result.append(text + '列表' if token.startswith('L<') else text)
    return list(dict.fromkeys(result))


def default_text(token, value):
    if token.startswith('E<'):
        return enum_values(token).get(str(value))
    return tuple(map(float, value)) if token == 'Vec' else value


@lru_cache(maxsize=1)
def library():
    """Every node Graph Code can use, one row per scope and node: the bundled definition where there is one,
    completed and renamed by the table, and a definition made from the table for the rest."""
    table = nodes()
    offered = {(row['side'], row['zh']): ident for ident, row in table.items()
               if WRITABLE[row['side']] & set(row['graphs']) and ident not in UNBOUND}
    known = {(entry['scope'], entry['graph_generater_node_name']): int(ident)
             for ident, entry in native_semantic_mapping().items()}
    rows = {}
    for scope, call, spec, *source in bundled_specs('all'):
        key = scope, spec['name']
        ident = offered.get(key) or known.get(key)
        if ident not in table or offered.get((scope, table[ident]['zh'])) != ident:
            continue
        rows[ident] = _merge(table[ident], [call], spec), source
    for ident in offered.values():
        if ident not in rows:
            rows[ident] = _merge(table[ident], [], {}), (TABLE, table_line(ident))
    return [
        {'id': ident, 'scope': table[ident]['side'], 'source': source,
         **{key: spec.pop(key) for key in ('call', 'ports', 'former_names', 'former_ports')}, 'spec': spec}
        for ident, (spec, source) in rows.items()
    ]


@lru_cache(maxsize=1)
def _table_lines():
    found = (re.match(r'\s*\{"id": ?(\d+)', line) for line in TABLE.read_text(encoding='utf-8').splitlines())
    return {int(hit[1]): number for number, hit in enumerate(found, 1) if hit}


def table_line(ident):
    return _table_lines()[ident]


def _merge(row, spellings, bundled):
    spec = {
        'name': bundled['name'] if row['id'] in RETURNS else row['zh'], 'category': bundled.get('category') or CATEGORIES[row['class']],
        'description': bundled.get('description') or row.get('usage', ''), 'scopes': [row['side']], 'call': identifier(row['zh']),
        **{key: bundled[key] for key in ('semantic_id', 'dynamic_port_type') if key in bundled},
    }
    old_names = {bundled.get('name', row['zh']), *spellings, *bundled.get('aliases', ()), *FORMER.get(row['id'], ())}
    spec['former_names'] = sorted({row['zh'], *old_names} - {spec['name'], spec['call']})
    spec['former_ports'] = former_ports = {}
    ports = {}
    for side, key, singular in (('in', 'inputs', 'input'), ('out', 'outputs', 'output')):
        declared = [tuple(pin) for pin in bundled.get(key, ())]
        flows = [name for name, kind in declared if kind == '流程']
        if not flows or len(flows) < len(row['flow_' + side]) and 'dynamic_port_type' not in bundled:
            flows = [name[0] or ('流程入' if side == 'in' else '流程出') for name in row.get('flow_' + side, ())]
        values = [pin for pin in declared if pin[1] != '流程' and (row['id'], side, pin[0]) not in ABSENT]
        former = former_ports if side == 'in' else {}
        if side == 'in':
            for name, old in (bundled.get('input_port_aliases') or {}).items():
                former.update(dict.fromkeys(old, name))
        constraints = dict(bundled.get(singular + '_generic_constraints') or {})
        enums = dict(bundled.get(singular + '_enum_options') or {})
        defaults = dict(bundled.get('input_defaults') or {}) if side == 'in' else {}
        ports[side] = positions = {}
        if row['id'] in DECLARED:
            data = values
        else:
            data = _variadic(row, side, values, positions, enums)
            if data is None:
                data = _fixed(row, side, values, bool(bundled), positions, former, constraints, enums, defaults)
        spec[key] = [(name, '流程') for name in flows] + data
        for field, value in ((singular + '_generic_constraints', constraints),
                             (singular + '_enum_options', enums), ('input_defaults', defaults)):
            if value:
                spec[field] = value
    spec['ports'] = ports
    return spec


def _variadic(row, side, values, positions, enums):
    """Assembly nodes: a hidden count, then numbered inputs, written in Graph Code as one repeated port."""
    first = next(iter(row.get(side, ())), None)
    if side == 'out' or first is None or first[0].casefold() != 'count' or not options(first).get('hidden'):
        return None
    pins = visible(row, side)
    for index, pin in pins:
        positions[pin[0]] = index
    prefixes = dict.fromkeys(re.sub(r'\d+$', '', pin[0]) for _, pin in pins)
    result = []
    for prefix in prefixes:
        numbers = [int(pin[0][len(prefix):]) for _, pin in pins if re.fullmatch(re.escape(prefix) + r'\d+', pin[0])]
        name = f'{prefix}{min(numbers)}~{max(numbers)}'
        token = next(pin[1] for _, pin in pins if pin[0].startswith(prefix))
        result.append((name, type_text(token)))
        if token.startswith('E<'):
            enums[name] = list(enum_values(token).values())
    return [next((pin for pin in values if pin[0] == name), (name, kind)) for name, kind in result]


def _fixed(row, side, values, existing, positions, former, constraints, enums, defaults):
    bound, rest = bind_ports(row, side, values)
    data = []
    for old, _ in values:
        index = bound[old]
        data.append((index, old if row['id'] in RETURNS else port_identifier(row[side][index][0] or old), old))
    data += [(index, port_identifier(pin[0]) or f'端口{index}', None) for index, pin in rest]
    data.sort()
    for index, name, old in data:
        token = row[side][index][1]
        positions[name] = index
        if old and old != name:
            former[old] = name
            for mapping in (constraints, enums, defaults):
                if old in mapping:
                    mapping[name] = mapping.pop(old)
        if token.startswith('E<') and enum_values(token):
            enums[name] = list(enum_values(token).values())
        allowed = choice_texts(row, token) if 'R<' in token and not token.startswith('D<') else []
        if allowed:
            if name not in constraints:
                constraints[name] = allowed
            else:
                constraints[name] = [*constraints[name], *(t for t in allowed if '玩家凭证' in t)]
        if side == 'in' and name not in defaults:
            if row['id'] in HIT_BOXES and name in NEUTRAL:
                defaults[name] = NEUTRAL[name]
            elif 'default' in options(row[side][index]):
                defaults[name] = default_text(token, options(row[side][index])['default'])
            elif existing and old is None and row['side'] == 'server':
                defaults[name] = None  # A port newer than existing Graph Code: left empty, as an old graph has it.
    selector = {name for name, index in positions.items() if row[side][index][1] == 'R<T>'
                and row['choices']['T'][0].startswith('E<')}
    return [(name, '枚举' if name in selector else type_text(row[side][index][1])) for index, name, _ in data]


@lru_cache(maxsize=None)
def _spellings(scope):
    """Every callable name of a scope -> its node row."""
    result = {}
    for row in library():
        if row['scope'] == scope:
            for name in (*map(identifier, row['former_names']), row['call']):
                result[name] = row
    return result


def current_spelling(code, scope):
    """Graph Code with renamed nodes and ports in the game's present names, line for line."""
    spellings, edits = _spellings(scope), []
    for item in ast.walk(ast.parse(code)):
        if not isinstance(item, ast.Call) or not isinstance(item.func, ast.Name) or item.func.id not in spellings:
            continue
        row = spellings[item.func.id]
        if item.func.id != row['call']:
            edits.append((item.func.lineno, item.func.col_offset, item.func.id, row['call']))
        for keyword in item.keywords:
            name = row['former_ports'].get(keyword.arg)
            if name:
                edits.append((keyword.lineno, keyword.col_offset, keyword.arg, name))
    lines = code.encode('utf-8').splitlines(keepends=True)
    for line, column, old, new in sorted(edits, reverse=True):
        raw, old = lines[line - 1], old.encode('utf-8')
        if raw[column:column + len(old)] != old:
            raise ValueError(f'第 {line} 行的名称无法更新为当前写法。')
        lines[line - 1] = raw[:column] + new.encode('utf-8') + raw[column + len(old):]
    return b''.join(lines).decode('utf-8')

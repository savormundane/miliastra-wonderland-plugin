"""Rebuild scripts/native-nodes.json, the plugin's one node table (maintainers only).

Inputs are read as data:
  --nodes     miliastra-search data/nodes.json (pins, types, kernels, names, enums)
  --palette   genshin-ts resources/client_node_pools_extracted.json (which editor palette offers a node)
  --static    genshin-ts resources/client_node_static_metadata.json (order of typed variants, literal-only pins)
  --samples   genshin-ts resources/client_node_metadata.json (what a freshly placed client node stores)
  --guide     a folder with the official node documents as Markdown (what a node does)
  --levels    levels the editor saved, such as the asset hub's official templates (what Graph Code writes for a port it leaves out)

With --code-only and --levels, only the Graph Code part of the present table is worked out again.
"""
from collections import defaultdict
from pathlib import Path
import argparse
import json
import re

from authoring_io import PLUGIN, sha

OUTPUT = PLUGIN / 'scripts/native-nodes.json'
KINDS = {'in_flow': 'flow_in', 'out_flow': 'flow_out', 'in_param': 'in', 'out_param': 'out'}
# Editor palettes that offer client nodes, by the graph category a file stores.
PALETTES = {'filter': (3, 13), 'skill': (4,), 'creation_skill': (10, 16), 'creation_status': (11, 17),
            'creation_decision': (9, 15), 'control_skill': (18,)}
SERVER_PALETTES = (1, 12)
# Every graph of these kinds starts or ends with its own fixed node, so no palette lists it.
FIXED = {200000: ['filter'], 200122: ['filter'], 200042: ['skill', 'creation_skill', 'control_skill'],
         200126: ['creation_status', 'creation_decision']}
# Server nodes that game 7.3 added after the palettes above were read (7.2). Each has an official 7.3 entry.
ADDED = {863, 864, *range(4547, 4552), *range(4553, 4562)}
CATEGORY = {'Execution': '执行节点', 'Trigger': '事件节点', 'Control': '流程控制节点', 'Query': '查询节点',
            'Arithmetic': '运算节点'}
CLIENT_TYPES = {1: 'Ety', 2: 'L<Ety>', 3: 'Int', 4: 'L<Int>', 5: 'Bol', 6: 'L<Bol>', 7: 'Flt', 8: 'L<Flt>',
                9: 'Str', 10: 'L<Str>', 11: 'Vec', 12: 'L<Vec>', 13: 'Enum', 14: 'Gid', 15: 'L<Gid>', 16: 'Fct',
                17: 'L<Enum>', 18: 'Cfg', 19: 'Pfb', 20: 'L<Cfg>', 21: 'L<Pfb>', 22: 'Struct', 23: 'L<Struct>',
                24: 'D', 25: 'L<Fct>'}
# The game's own type lists also hold choices without a fixed kernel, which the source does not list.
# Checked against editor files: a list element puts Struct after ten basic types, a variable value puts
# Struct and its list after the dictionaries, a dictionary value has Struct after ten basic types and its
# list after the other lists.
STRUCT_SLOTS = {
    ('Int', 'Str', 'Ety', 'Gid', 'Flt', 'Vec', 'Bol', 'Cfg', 'Pfb', 'Fct'): {10: 'Struct'},
    ('Bol', 'Ety', 'Flt', 'Gid', 'Int', 'Str', 'Vec', 'Cfg', 'Pfb', 'Fct'): {10: 'Struct'},  # the list loop
}


def split(text):
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth += (ch == '<') - (ch == '>')
        if ch == ',' and not depth:
            parts.append(text[start:i])
            start = i + 1
    return [*parts, text[start:]]


def constraint(text):
    """'C<K:Ety,V:L<Int>>' -> {'K': 'Ety', 'V': 'L<Int>'}"""
    return dict(part.split(':', 1) for part in split(text[2:-1]))


def variant_order(rows):
    """Per type parameter, the game's list of choices. A value stores its position in that list."""
    order = defaultdict(list)
    for row in rows:
        for name, token in constraint(row['c']).items():
            token = 'D' if token.startswith('D<') else token
            if token not in order[name]:
                order[name].append(token)
    return dict(order)


def with_gaps(name, order, dictionary):
    """Put back the choices that have no fixed kernel, so that positions match what files store."""
    if 'E<15>' in order:
        for token, after in (('E<16>', 'E<15>'), ('E<35>', 'E<34>')):
            order = [*order[:order.index(after) + 1], token, *order[order.index(after) + 1:]]
        return ['E<1>', *order]
    if dictionary and name == 'V' and 'L<Ety>' in order:
        order = [*order[:10], 'Struct', *order[10:]]
        lists = next((i for i, t in enumerate(order) if t == 'Cred'), len(order))
        return [*order[:lists], 'L<Struct>', *order[lists:]]
    if 'D' in order:
        at = order.index('D') + 1
        return [*order[:at], 'Struct', 'L<Struct>', *order[at:]]
    for prefix, extra in STRUCT_SLOTS.items():
        if tuple(order[:len(prefix)]) == prefix:
            return [*order[:10], extra[10], *order[10:]]
    return order


def documents(folder):
    """Official node documents: one {node name: what it does} per page."""
    result = {}
    if folder is None:
        return result
    for path in sorted(Path(folder).glob('*节点.md')):
        text = path.read_text(encoding='utf-8-sig')
        for block in re.split(r'^#+ ', text, flags=re.M)[1:]:
            title, _, body = block.partition('\n')
            title = clean_name(re.sub(r'^[\s*]*\d+\\?[.、]\s*|\*', '', title))
            match = re.search(r'\*\*节点功能\*\*\s*(.*?)(?=\*\*节点参数\*\*|\Z)', body, re.S)
            if match:
                usage = re.sub(r'!\[[^\]]*\]\([^)]*\)|\[([^\]]*)\]\([^)]*\)|[*\\]|^_+$', r'\1', match[1], flags=re.M)
                usage = re.sub(r'\s*\n\s*', '\n', usage).strip()
                result.setdefault(path.name, {}).setdefault(title, usage)
    return result


def usages(rows, pages):
    """Several graph kinds have a node of the same name. Take the page that describes the node's own kind."""
    families = {(row['side'], kind) for row in rows for kind in row['graphs']}
    names = {f: {clean_name(r['zh']) for r in rows if r['side'] == f[0] and f[1] in r['graphs']} for f in families}
    best = {page: max(families, key=lambda f: (len(names[f] & set(usage)), -len(names[f])))
            for page, usage in pages.items()}
    for row in rows:
        name = clean_name(row['zh'])
        found = [(best[page][0] == row['side'], best[page][1] in row['graphs'], usage[name])
                 for page, usage in pages.items() if name in usage]
        found = [f for f in found if f[0]]
        if found and row['graphs']:
            row['usage'] = max(found, key=lambda f: f[1])[2]


def clean_name(text):
    return re.sub(r'\s+', '', text).replace('（', '(').replace('）', ')')


def pin_row(pin, *, sample=None, literal=False):
    row = [(pin.get('names') or {}).get('CHS') or '', pin.get('type') or '']
    extra = {}
    if pin.get('hidden'):
        extra['hidden'] = True
    if pin.get('default') is not None:
        extra['default'] = pin['default']
    elif sample is not None:
        extra['default'] = sample
    if literal:
        extra['literal'] = True
    return row, extra


def build(args):
    raw = Path(args.nodes).read_bytes()
    source = json.loads(raw)
    if source['formatVersion'] != 2:
        raise ValueError('Unknown node database format')
    palettes = {g['key']: {n['genericId'] for n in g['nodes']}
                for g in json.loads(Path(args.palette).read_text(encoding='utf-8'))['groups']}
    static = {n['genericId']: {(p['kind'], p['index']): p for p in n['pins']}
              for n in json.loads(Path(args.static).read_text(encoding='utf-8'))['nodes']}
    samples, execution = {}, {}
    for row in json.loads(Path(args.samples).read_text(encoding='utf-8')):
        for pin in row['inputs']:
            if pin.get('type') == 'enum' and pin.get('defaultValue'):
                samples.setdefault((row['genericId'], pin['index']), pin['defaultValue'])
        entries = [CLIENT_TYPES.get(p.get('clientVarType'), '') for p in row['flows'] if p['kind'] == 'client_exec']
        if entries:
            execution[row['genericId']] = entries
    nodes, enums = [], set()
    for key in sorted(source['nodes'], key=int):
        node = source['nodes'][key]
        ident, client = node['id'], node['sys'] == 'Client'
        row = {'id': ident, 'side': node['sys'].lower(), 'class': node['dom'],
               'zh': node['names']['CHS'], 'en': node['names']['EN']}
        if client:
            row['graphs'] = [name for name, keys in PALETTES.items()
                             if any(ident in palettes[k] for k in keys)] or FIXED.get(ident, [])
        else:
            row['graphs'] = ['server'] if ident in ADDED or any(ident in palettes[k] for k in SERVER_PALETTES) else []
        groups = defaultdict(list)
        for name, pin in node['pins'].items():
            kind, index = name.split(':')
            index = int(index)
            if len(groups[kind]) != index:
                raise ValueError(f'Pins of {ident} are not listed in order: {name}')
            known = static.get(ident, {}).get((('input' if kind == 'in_param' else 'output'), index), {})
            value, extra = pin_row(pin, sample=samples.get((ident, index)) if kind == 'in_param' else None,
                                   literal=client and kind == 'in_param' and bool(known) and not known.get('connectable'))
            if pin.get('slot', index) != index:
                extra['kernel'] = pin['slot']
            enums.update(int(e) for e in re.findall(r'E<(\d+)>', value[1]))
            if kind.endswith('flow'):
                value = value[:1]
            groups[kind].append([*value, extra] if extra else value)
        for kind, name in KINDS.items():
            if groups.get(kind):
                row[name] = groups[kind]
        if client and groups.get('client_exec'):
            row['exec'] = execution.get(ident, [''])
        if node.get('kernel') is not None:
            row['kernel'] = node['kernel']
        typed = [v for v in node.get('variants') or [] if 'c' in v]
        for v in node.get('variants') or []:
            if 'c' not in v:
                row['kernel'] = v['kernel']
        if typed:
            order = variant_order(typed)
            if client:
                order = client_order(ident, node, static, order)
            else:
                order = {k: with_gaps(k, v, 'K' in order) for k, v in order.items()}
            row['choices'] = order
            row['kernels'] = {','.join(constraint(v['c']).values()): v['kernel'] for v in typed}
            enums.update(int(e) for e in re.findall(r'E<(\d+)>', json.dumps(order)))
        elif client and any('R<' in p[1] for side in ('in', 'out') for p in row.get(side, ())):
            order = client_order(ident, node, static, {})
            if order:
                row['choices'] = order
        nodes.append(row)
    keep_code(nodes, args.levels)
    usages(nodes, documents(args.guide))
    table = {
        'schema': 1, 'game': source['sources'][0]['gameVersion'],
        'enums': {str(e): {'zh': source['enums'][str(e)]['names'].get('CHS', ''),
                           'values': {v: item['names'].get('CHS', '') for v, item in source['enums'][str(e)]['values'].items()}}
                  for e in sorted(enums) if str(e) in source['enums']},
        'nodes': nodes,
    }
    write_table(table)
    return {'nodes': len(nodes), 'enums': len(table['enums']), 'source_sha256': sha(raw),
            'bytes': OUTPUT.stat().st_size, 'usage': sum('usage' in n for n in nodes)}


# Graph Code names for ports the game leaves unnamed or names twice.
BINARY = {'0': '左值', '1': '右值'}
CLIENT_BINARY = {'1': '左值', '2': '右值'}
PORT_NAMES = {
    **dict.fromkeys((200, 202, 204, 206), BINARY), 208: {'0': '被模数', '1': '模数'},
    **dict.fromkeys((200006, 200179), {'1': '输入1', '2': '输入2'}),
    **dict.fromkeys((*range(200007, 200015), *range(200180, 200188)), CLIENT_BINARY),
    **dict.fromkeys((200000, 200122), {'0': '结果'}), **dict.fromkeys((300003, 300004), {'0': '结构体'}),
}
# What a node does, where the official documents say nothing.
USAGE = {2: '条件为真走「是」，为假走「否」。', 3: '按输入的值走对应的分支，都不对应时走默认分支。'}
# Ports Graph Code may leave out. What it then writes is the value most levels the editor saved hold there (--levels).
ATTACK = ('伤害增量 攻击盒实体类型筛选列表 触发类型 命中场景特效 攻击盒为长方体时的缩放 攻击盒为球体时的半径 攻击盒为扇形时的高度 '
          '攻击盒为扇形时的扇角度 攻击盒为扇形时的扇半径 攻击盒为扇形时的内半径 攻击盒为扇形时的检测方向 攻击层筛选 攻击标签列表 元素类型 '
          '元素攻击强效 打击类型 攻击类型 打断值 是否是绝对伤害 命中特效 受击击退朝向 是否屏蔽伤害跳字 命中场景特效偏移 命中场景特效旋转 '
          '命中场景特效缩放 命中特效偏移 命中特效旋转 命中特效缩放 本次攻击的仇恨倍率 本次攻击的仇恨增量 命中水平冲量 命中垂直冲量').split()
TACTICS = (*range(200130, 200132), *range(200133, 200142), 200246, 200303, *range(200308, 200312))
OPTIONAL = {
    14: ('输入2',), 200179: ('输入2',), 70: ('单位标签索引列表',), 252: ('旋转', '拥有者实体'), 256: ('拥有者实体', '追踪目标', '单位标签索引列表'),
    297: ('施加者实体', '单位状态参数字典'), 301: ('移除者实体',), 303: ('能力单元所属实体', '发起者实体'), 617: ('铭牌配置ID列表',),
    632: ('默认返回选择',), 697: ('发起者实体',), 698: ('治疗标签列表',), 757: ('旋转', '归属者实体', '单位标签索引列表'),
    200039: ('字符串1', '字符串2', '字符串3'), 200052: ('追踪目标',),
    **dict.fromkeys((200051, 200059, *range(200111, 200117)), ATTACK), **dict.fromkeys(TACTICS, ('战术上下文',)),
}


def write_table(table):
    head = {k: v for k, v in table.items() if k not in ('nodes', 'enums')}
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    lines = [dump(head)[:-1] + ',"enums":{']
    lines.append(',\n'.join(f'{dump(k)}:{dump(v)}' for k, v in table['enums'].items()))
    lines.append('},"nodes":[')
    lines.append(',\n'.join(map(dump, table['nodes'])))
    lines.append(']}')
    OUTPUT.write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')


def refresh_code(levels):
    table = json.loads(OUTPUT.read_text(encoding='utf-8'))
    keep_code(table['nodes'], levels)
    write_table(table)
    return {'nodes': len(table['nodes']), 'with_code': sum('code' in row for row in table['nodes'])}


def keep_code(nodes, levels=None):
    """What Graph Code adds to a node: names of unnamed ports, a description, and what to write for a port left out."""
    before = {row['id']: row.get('code', {}).get('defaults', {}) for row in json.loads(OUTPUT.read_text(encoding='utf-8'))['nodes']}
    held = usual_inputs(nodes, levels) if levels else None
    for row in nodes:
        row.pop('code', None)
        names = {PORT_NAMES.get(row['id'], {}).get(str(index)) or port[0] for index, port in enumerate(row.get('in', ()))
                 if not (len(port) > 2 and port[2].get('hidden'))}
        left_out = [name for name in OPTIONAL.get(row['id'], ()) if name in names]
        code = {**({'names': PORT_NAMES[row['id']]} if row['id'] in PORT_NAMES else {}),
                **({'usage': USAGE[row['id']]} if row['id'] in USAGE and not row.get('usage') else {})}
        if left_out:
            code['defaults'] = {name: (held(row, name) if held else before.get(row['id'], {}).get(name)) for name in left_out}
        if code:
            row['code'] = code


def usual_inputs(nodes, levels):
    """For a port left out, the value most saved nodes of its kind hold there: half of at least twenty, or nothing."""
    import sys
    from collections import Counter
    sys.path.insert(0, str(Path(__file__).parent))
    from graph_language import enum_values
    from miliastra.native.graph_file import load
    from miliastra.native.graph_ir import Link
    from miliastra.native.graph_words import Words
    wanted = {row['id']: row for row in nodes if row['id'] in OPTIONAL}
    seen = defaultdict(Counter)
    for path in levels:
        words = Words.read(Path(path).read_bytes())
        for record in words.contents['graphs'] + words.contents['composite_graphs']:
            try:
                graph, _ = load(record, words)
            except ValueError:
                continue
            for node in graph.values():
                row = wanted.get(getattr(node, 'row', {}).get('id'))
                for index, port in enumerate(row.get('in', ()) if row else ()):
                    name = PORT_NAMES.get(row['id'], {}).get(str(index)) or port[0]
                    if name in OPTIONAL[row['id']] and not isinstance(node.inputs.get(index), Link):
                        value = getattr(node.inputs.get(index), 'value', None)
                        seen[name, port[1]][json.dumps(list(value) if isinstance(value, tuple) else value)] += 1

    def held(row, name):
        token = next(port[1] for index, port in enumerate(row['in'])
                     if (PORT_NAMES.get(row['id'], {}).get(str(index)) or port[0]) == name)
        counts = seen[name, token]
        total = sum(counts.values())
        if total < 20 or counts.most_common(1)[0][1] * 2 < total:
            return None
        value = json.loads(counts.most_common(1)[0][0])
        if token.startswith('E<') and value is not None:
            return enum_values(token).get(str(value), value)
        return bool(value) if token == 'Bol' and value is not None else value
    return held


def client_order(ident, node, static, order):
    """The client keeps the list of choices on each generic pin itself."""
    result = {}
    for name, pin in node['pins'].items():
        kind, index = name.split(':')
        refs = re.findall(r'R<(\w)>', pin.get('type') or '')
        if kind not in ('in_param', 'out_param') or len(refs) != 1:
            continue
        known = static.get(ident, {}).get(('input' if kind == 'in_param' else 'output', int(index)))
        if not known or not known.get('variants'):
            continue
        choices = [f"E<{v['connectionType'] - 10000}>" if v['clientVarType'] == 13 else CLIENT_TYPES[v['clientVarType']]
                   for v in known['variants']]
        if pin['type'].startswith('L<'):
            choices = [t[2:-1] if t.startswith('L<') else t for t in choices]
        if result.setdefault(refs[0], choices) != choices:
            raise ValueError(f'Generic pins of client node {ident} list different choices')
    return {**order, **result}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('nodes', 'palette', 'static', 'samples'):
        parser.add_argument('--' + name)
    parser.add_argument('--guide')
    parser.add_argument('--levels', nargs='+')
    parser.add_argument('--code-only', action='store_true')
    options = parser.parse_args()
    if options.code_only:
        print(json.dumps(refresh_code(options.levels), ensure_ascii=False, indent=2))
    else:
        if not all((options.nodes, options.palette, options.static, options.samples)):
            parser.error('--nodes、--palette、--static 和 --samples 都要给')
        print(json.dumps(build(options), ensure_ascii=False, indent=2))

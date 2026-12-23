"""Rebuild scripts/native-nodes.json, the plugin's one node table (maintainers only).

Inputs are read as data:
  --nodes     miliastra-search data/nodes.json (pins, types, kernels, names, enums)
  --palette   genshin-ts resources/client_node_pools_extracted.json (which editor palette offers a node)
  --static    genshin-ts resources/client_node_static_metadata.json (order of typed variants, literal-only pins)
  --samples   genshin-ts resources/client_node_metadata.json (what a freshly placed client node stores)
  --guide     a folder with the official node documents as Markdown (what a node does)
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
    keep_code(nodes)
    usages(nodes, documents(args.guide))
    table = {
        'schema': 1, 'game': source['sources'][0]['gameVersion'],
        'enums': {str(e): {'zh': source['enums'][str(e)]['names'].get('CHS', ''),
                           'values': {v: item['names'].get('CHS', '') for v, item in source['enums'][str(e)]['values'].items()}}
                  for e in sorted(enums) if str(e) in source['enums']},
        'nodes': nodes,
    }
    head = {k: v for k, v in table.items() if k not in ('nodes', 'enums')}
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    lines = [dump(head)[:-1] + ',"enums":{']
    lines.append(',\n'.join(f'{dump(k)}:{dump(v)}' for k, v in table['enums'].items()))
    lines.append('},"nodes":[')
    lines.append(',\n'.join(map(dump, nodes)))
    lines.append(']}')
    OUTPUT.write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    return {'nodes': len(nodes), 'enums': len(table['enums']), 'source_sha256': sha(raw),
            'bytes': OUTPUT.stat().st_size, 'usage': sum('usage' in n for n in nodes)}


def keep_code(nodes):
    """What Graph Code adds to a node (former names, names of unnamed pins, values to fill in) is written by hand. A name the game
    just changed joins the former ones, so existing Graph Code keeps working."""
    before = {row['id']: row for row in json.loads(OUTPUT.read_text(encoding='utf-8'))['nodes']}
    for row in nodes:
        old = before.get(row['id'], {})
        code = dict(old.get('code', {}))
        if old and old['zh'] != row['zh']:
            code['former'] = [*code.get('former', ()), old['zh']]
        if code:
            row['code'] = code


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
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--guide')
    print(json.dumps(build(parser.parse_args()), ensure_ascii=False, indent=2))

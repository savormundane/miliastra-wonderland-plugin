"""Puts the signals, structures and composites of a project's code into a level, before the graphs that use them."""
from pathlib import Path
import ast
import re

from authoring_io import DiagnosticError
from graph_language import identifier, type_text
from graph_resources import resource_definition
from graph_validation import GraphBuildError, rows_of
from level_authoring import msg, set_section
from level_inventory import fields
from miliastra.native.core import get, model, put
from miliastra.native.declarations import SERVER, add_composite, add_signals, add_structures
from miliastra.native.graph_composite import read_composite
from miliastra.native.graph_edit import edit
from miliastra.native.graph_file import members, starting
from miliastra.native.graph_source import SourceError
from miliastra.native.graph_words import COMPOSITE, SEND, Names, Words

SAVED = '局内存档结构体'


def problem(code, message, path, line=None):
    return DiagnosticError(code, message, severity='error', source=str(path), **({'line': line} if line else {}))


def python_files(folder):
    return [path for path in sorted(Path(folder).rglob('*.py')) if '__pycache__' not in path.parts and '校验' not in path.stem]


def declare_structures(data, root, names):
    """Every structure a project defines, those used inside others first."""
    waiting, order = {}, []
    for path in python_files(root / '管理配置/结构体定义'):
        ident, payload = resource_definition(path, id_name='STRUCT_ID', payload_name='STRUCT_PAYLOAD')
        if ident is None:
            continue
        kind, _ = resource_definition(path, id_name='STRUCT_TYPE', payload_name='STRUCT_PAYLOAD')
        name = payload.get('struct_name') or payload.get('name')
        if not name:
            raise problem('graph.structure', '结构体要写 struct_name。', path)
        saved = SAVED in path.parts or kind in ('ingame_save', SAVED)
        if name in waiting:
            waiting[name][-1] |= saved
        else:
            waiting[name] = [ident, payload, path, saved]
    while waiting:
        ready = [name for name, (_, payload, _, _) in waiting.items()
                 if not any(other != name and mentions(payload, other) for other in waiting)]
        if not ready:
            raise problem('graph.structure', f"结构体互相包含：{'、'.join(waiting)}。", next(iter(waiting.values()))[2])
        for name in ready:
            order.append((name, *waiting.pop(name)))
    for name, ident, payload, path, saved in order:
        words = Words(model(data), names)
        shape = []
        for item in payload.get('fields') or payload.get('members') or ():
            try:
                kind = item['param_type']
                if kind in ('结构体', '结构体列表') and item.get('struct_name'):
                    kind = f"{kind}:{item['struct_name']}"
                token = words.type_token(kind)
                default = item.get('default_value')
                default = default.get('value') if isinstance(default, dict) and 'value' in default else default
                shape.append((item['field_name'], token, None if '字典' in kind or '结构体' in kind else starting(token, default)))
            except (KeyError, ValueError) as exc:
                raise problem('graph.structure', f'结构体「{name}」的字段写错了：{exc}', path) from exc
        if not shape:
            raise problem('graph.structure', f'结构体「{name}」没有字段。', path)
        known = words.struct_ids.get(name)
        if known is None:
            number = int(ident) if ident.isdigit() else None
            data, known = add_structures(data, [(name, number, shape, saved)])
            known = known[0]
        elif members(words, known) != [(label, token) for label, token, _ in shape]:
            shown = '、'.join(f'{label}({words.type_text(token)})' for label, token in members(words, known))
            raise problem('graph.structure', f'关卡里已有结构体「{name}」，但字段不同，关卡里是：{shown}。', path)
        names.structures[ident] = known
    return data


def mentions(payload, name):
    return any(str(item.get('param_type', '')).partition(':')[2] == name or item.get('struct_name') == name
               for item in payload.get('fields') or payload.get('members') or ())


def signal_shape(words, name):
    for ident, row in words.rows.items():
        if words.declaration_kind(ident) == SEND and words.category(ident) == SERVER and words.subject(ident) == name:
            return [(pin[0], pin[1]) for pin in row['in']]
    return None


def declare_signals(data, root, names):
    words, fresh = Words(model(data), names), []
    for path in python_files(root / '管理配置/信号'):
        ident, payload = resource_definition(path, id_name='SIGNAL_ID', payload_name='SIGNAL_PAYLOAD')
        if ident is None:
            continue
        name = (payload.get('signal_name') or '').strip()
        try:
            shape = [(item['name'], words.type_token(item['parameter_type'])) for item in payload.get('parameters') or ()]
        except (KeyError, ValueError) as exc:
            raise problem('graph.signal', f'信号「{name}」的参数写错了：{exc}', path) from exc
        if not name:
            raise problem('graph.signal', '信号要写 signal_name。', path)
        known = signal_shape(words, name) or next((parameters for other, parameters in fresh if other == name), None)
        if known is None:
            fresh.append((name, shape))
        elif known != shape:
            shown = '、'.join(f'{label}({type_text(token)})' for label, token in known) or '没有参数'
            raise problem('graph.signal', f'关卡里已有信号「{name}」，但参数不同，关卡里是：{shown}。', path)
        names.signals[ident] = name
    return add_signals(data, fresh)


def declare_composites(data, paths, names, change=lambda code, path: code):
    """The composites in these files: first their nodes, so that they can use each other, then what is inside."""
    found = []
    for path in paths:
        code = change(path.read_text(encoding='utf-8-sig'), path)
        head = heading(code, path)
        if 'composite_id' not in head:
            continue
        if not head.get('node_name') or head.get('scope', 'server') != 'server':
            raise problem('graph.composite', '复合节点开头要写 composite_id 和 node_name，scope 写 server。' if not head.get('node_name') else
                          '复合节点目前只能用在服务端节点图里。', path)
        try:
            found.append((path, code, read_composite(code, head)))
        except SourceError as exc:
            raise problem('graph.composite', str(exc), path, exc.line) from exc
    placed = []
    for path, code, one in found:
        words = Words(model(data), names)
        try:
            pins = {side: [(name, words.type_token(kind) if kind else None) for name, kind in rows] for side, rows in one.pins.items()}
        except ValueError as exc:
            raise problem('graph.composite', str(exc), path) from exc
        same = [ident for ident, row in words.rows.items() if words.declaration_kind(ident) == COMPOSITE and row['zh'] == one.name]
        if same and any([pin[0] for pin in words.rows[same[0]].get(side, ())] != [name for name, _ in rows] for side, rows in pins.items()):
            raise problem('graph.composite', f'关卡里已有复合节点「{one.name}」，但端口不同。请换个名称。', path)
        if same:
            ident = same[0]
            graph = get(get(get(words.definitions[ident], 4), 4), 5, 0)
        else:
            data, ident, graph = add_composite(data, one.name, pins)
        names.composites.update({one.call: ident, identifier(one.name): ident})
        ways = [name for name, _ in one.pins['flow_in']]
        names.entries.update({(call, method): ways.index(way) if way else 0
                              for method, way in one.entries.items() for call in (one.call, identifier(one.name))})
        placed.append((path, code, one, graph))
    for path, code, one, graph in placed:
        contents = model(data)
        record = next(item for item in contents['composite_graphs'] if item['id'] == graph)
        empty = {**record, 'raw': msg(1, get(record['raw'], 1)), 'nodes': {}}
        try:
            raw, _ = edit(empty, code, Words(contents, names), new=one.tree)
        except SourceError as exc:
            raise GraphBuildError(f'{path.name} {exc}', rows_of(exc, path)) from exc
        section = get(data[20:-4], 10, default=b'')
        data = set_section(data, 10, b''.join(
            msg(4, put(value, 1, raw)) if number == 4 and wire == 2 and get(value, 1) == record['raw'] else part
            for number, wire, value, part in fields(section)))
    return data, {heading(code, path)['composite_id']: path for path, code, _, _ in placed}


def heading(code, path):
    try:
        text = ast.get_docstring(ast.parse(code)) or ''
    except SyntaxError as exc:
        raise problem('graph_syntax', exc.msg, path, exc.lineno) from exc
    return {key: value.strip() for key, value in re.findall(r'^[ \t]*(\w+):[ \t]*(\S[^\n]*)$', text, re.M)}


def used_composites(paths, codes):
    """The composites these graphs use, and those that these use in turn. The others stay out of the level."""
    words_of = lambda code: set(re.findall(r'[^\W\d]\w*', code))
    library = {}
    for path in paths:
        code = path.read_text(encoding='utf-8-sig')
        names = set(re.findall(r'^class[ \t]+(\w+)', code, re.M))
        names |= {identifier(name.strip()) for name in re.findall(r'^[ \t]*node_name:[ \t]*(\S[^\n]*)$', code, re.M)}
        library[path] = names, words_of(code)
    used, waiting = set(), [words_of(code) for code in codes]
    while waiting:
        words = waiting.pop()
        for path, (names, inside) in library.items():
            if path not in used and names & words:
                used.add(path)
                waiting.append(inside)
    return [path for path in paths if path in used]


def declare(data, root, codes, change=lambda code, path: code):
    """(level, what the project's code calls things, composite ID -> its file). codes: the graphs to compile."""
    names = Names()
    if root is None:
        return data, names, {}
    root = Path(root)
    data = declare_signals(declare_structures(data, root, names), root, names)
    data, composites = declare_composites(data, used_composites(python_files(root / '复合节点库'), codes), names, change)
    return data, names, composites


__all__ = ['declare', 'declare_composites']

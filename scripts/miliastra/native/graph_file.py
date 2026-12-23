"""A whole node graph as one Graph Code file: its heading, its variables and the class with its logic."""
import ast
from dataclasses import dataclass, field
import json
import re

from authoring_io import sha
from graph_language import identifier
from level_authoring import integer, msg
from level_inventory import fields, vals
from miliastra.native.core import get
from miliastra.native.graph_frame import add_frame, owner
from miliastra.native.graph_ir import (CLASSES, LIST, MAP, SERVER_NAMES, SERVER_TYPES, STRUCT, Constant, base, decode,
                                       is_set, read_value, server_item, server_value, struct_of, with_struct)
from miliastra.native.graph_source import Reader, SourceError
from miliastra.native.graph_text import Writer
from miliastra.native.graph_words import KINDS, Words
from node_table import plain, split_types

PAIR = 10007
ENTITIES = ('Ety', 'L<Ety>')
VARIABLES = 'GRAPH_VARIABLES'
FILTERS = {20001: 'Bol', 20006: 'Int'}     # what each kind of filter graph gives back
VERSION = 'graph_version'     # which state of the graph a file was read from


@dataclass(frozen=True)
class Variable:
    name: str
    type: str
    value: object = None      # None leaves the blank the editor starts with
    exposed: bool = False


@dataclass
class File:
    graph: dict
    variables: list = field(default_factory=list)
    heading: dict = field(default_factory=dict)
    reader: object = None


# ---- variables ----

def members(words, ident):
    """Name and type of each member of a structure."""
    for raw in words.contents['structs']:
        body = get(raw, 1, default=b'')
        if get(body, 1, 0) == ident:
            return [(get(item, 501, default=get(item, 5, default=b'')).decode('utf-8'), SERVER_NAMES.get(get(item, 502, 0)))
                    for item in vals(fields(body), 3)]
    raise ValueError(f'关卡里没有编号为 {ident} 的结构体。')


def named(token, value, words):
    """A stored content as the plain literal the text shows."""
    if 'Struct' in token and not struct_of(token):
        return None  # Nobody has chosen the structure yet.
    if token.startswith('L<'):
        return [named(token[2:-1], item, words) for item in value or ()]
    if token.startswith('D<'):
        key, content = split_types(token[2:-1])
        return {named(key, one, words): named(content, two, words) for one, two in value or ()}
    if struct_of(token) and not token.startswith('L<'):
        return {name: named(kind, item, words) for (name, kind), item in zip(members(words, struct_of(token)), value or ())}
    return bool(value) if token == 'Bol' else value


def variable_value(token, value, words):
    """A variable's initial value as the editor stores it."""
    if token.startswith('L<') and struct_of(token):
        items = b''.join(msg(1, variable_value(token[2:-1], item, words)) for item in value or ())
        return integer(1, LIST) + (integer(2, 1) if value is not None else b'') + server_item(token) + msg(5, integer(1, 1) + msg(100, integer(1, 1))) + msg(109, items)
    if token.startswith('D<'):
        if value is not None and not isinstance(value, dict):
            raise ValueError('字典写成 {键: 值}。')
        key, content = split_types(token[2:-1])
        mark = server_item(token)
        inner = get(get(mark, 4), 100)
        pair_mark = msg(4, integer(1, 1) + msg(100, integer(1, SERVER_TYPES['Struct']) + integer(2, 2) + msg(101, get(inner, 101))))
        pairs = b''.join(msg(1, integer(1, PAIR) + integer(2, 1) + pair_mark + msg(111, msg(1, variable_value(key, one, words))
                                                                                  + msg(2, variable_value(content, two, words))))
                         for one, two in (value or {}).items())
        return integer(1, MAP) + (integer(2, 1) if value is not None else b'') + mark + msg(112, pairs)
    if struct_of(token):
        shape = members(words, struct_of(token))
        if value is not None and (not isinstance(value, dict) or set(value) - {name for name, _ in shape}):
            raise ValueError('结构体写成 {"字段": 值}，字段有：' + '、'.join(name for name, _ in shape) + '。')
        content = b''.join(msg(1, variable_value(kind, (value or {}).get(name), words)) for name, kind in shape)
        return integer(1, STRUCT) + (integer(2, 1) if value is not None else b'') + server_item(token) + msg(5, integer(1, 1) + msg(100, integer(1, 2))) + msg(108, content)
    if token in ENTITIES:
        if value is not None:
            raise ValueError('实体变量没有初始值，请在图里赋值。')
        return (integer(1, 1) + server_item(token) + msg(101) if token == 'Ety'
                else integer(1, LIST) + server_item(token) + msg(109))
    return server_value(token, None if value is None else Constant(checked(token, value)))


def checked(token, value):
    if token.startswith('L<'):
        if not isinstance(value, list):
            raise ValueError('列表写成 [ … ]。')
        return tuple(checked(token[2:-1], item) for item in value)
    kind = CLASSES.get(plain(base(token)))
    fits = {1: int, 2: int, 4: (int, float), 5: str, 6: (bool, int), 7: tuple}.get(kind)
    if fits is None or not isinstance(value, fits) or isinstance(value, bool) and kind != 6 or kind == 7 and len(value) != 3:
        raise ValueError(f'{value!r} 不是这个类型的值。')
    return float(value) if kind == 4 else tuple(map(float, value)) if kind == 7 else value


def read_variable(raw, words):
    token = SERVER_NAMES[get(raw, 3, 0)]
    if token == 'D':
        pair = get(get(get(get(raw, 4, default=b''), 4, default=b''), 100, default=b''), 101, default=b'')
        token = f'D<{SERVER_NAMES[get(raw, 7, 0)]},{with_struct(SERVER_NAMES[get(raw, 8, 0)], get(pair, 3, 0))}>'
    elif token in ('Struct', 'L<Struct>'):
        ident = get(get(get(get(get(raw, 4, default=b''), 4, default=b''), 100, default=b''), 100, default=b''), 1, 0) or get(raw, 6, 0)
        token = with_struct(token, ident)
    value = get(raw, 4, default=b'')
    # An entity cannot have an initial value, though a file may mark the blank as one.
    content = named(token, read_value(value), words) if is_set(value) and token not in ENTITIES else None
    return Variable(get(raw, 2, default=b'').decode('utf-8'), token, content, bool(get(raw, 5, 0)))


def variable_bytes(variable, words):
    token = variable.type
    number = SERVER_TYPES[plain(base(token))]
    key = value = SERVER_TYPES['Str']
    if token.startswith('D<'):
        key, value = (SERVER_TYPES[plain(base(part))] for part in split_types(token[2:-1]))
    return (msg(2, variable.name.encode('utf-8')) + integer(3, number) + msg(4, variable_value(token, variable.value, words))
            + (integer(5, 1) if variable.exposed else b'') + (integer(6, struct_of(token)) if struct_of(token) else b'')
            + integer(7, key) + integer(8, value))


def starting(token, value):
    """A starting value as code may write it: whole numbers for decimals, digits as text for IDs, empty text for none."""
    if token.startswith('L<') and isinstance(value, (list, tuple)):
        return [starting(token[2:-1], item) for item in value]
    if token in ('Gid', 'Cfg', 'Pfb', 'Fct') and isinstance(value, str):
        return int(value) if value.isdigit() else None if not value else value
    if token == 'Vec' and isinstance(value, list):
        return tuple(value)
    return None if value == '' and token != 'Str' else value


def variable_line(variable, words):
    parts = [f'name={json.dumps(variable.name, ensure_ascii=False)}', f'variable_type="{words.type_text(variable.type)}"']
    if variable.value is not None:
        parts.append(f'default_value={literal(variable.value)}')
    if variable.exposed:
        parts.append('is_exposed=True')
    return f"    GraphVariableConfig({', '.join(parts)}),"


def literal(value):
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, dict):
        return '{' + ', '.join(f'{literal(key)}: {literal(item)}' for key, item in value.items()) + '}'
    if isinstance(value, (list, tuple)):
        inside = ', '.join(map(literal, value))
        return f'[{inside}]' if isinstance(value, list) else f'({inside})'
    return repr(value)


# ---- the file ----

def kind_of(record):
    number = get(get(record['raw'], 1, default=b''), 2, 0)
    if number not in KINDS:
        raise ValueError(f"节点图「{record['name']}」属于还不认识的种类 {number}。")
    return KINDS[number]


def load(record, words):
    """The stored graph as nodes, with the composite it is the inside of, if any."""
    graph = decode(record['raw'], words.definitions, words.rows)
    composite = owner(words, record['id']) if record['kind'] != 'ordinary' else None
    if composite is not None:
        add_frame(graph, record['raw'], words, composite)
    return graph, composite


def heading(record, words, composite):
    kind = kind_of(record)
    name = words.rows[composite]['zh'] if composite is not None else record['name']
    result = {'graph_id': str(record['id']), 'graph_name': name.replace('\n', ' '), 'graph_type': 'server' if kind == 'server' else 'client'}
    if kind != 'server':
        result['graph_category'] = kind
    if composite is not None:
        result['composite_id'] = str(composite)
    result[VERSION] = version(record)
    return result


def version(record):
    return sha(record['raw'])[:16]


def without_version(code):
    return re.sub(rf'^{VERSION}: .*\n', '', code, count=1, flags=re.M)


def with_version(code, record):
    """The same file, marked as belonging to the graph as it is now."""
    return re.sub(rf'^{VERSION}: .*$', f'{VERSION}: {version(record)}', code, count=1, flags=re.M)


def file_name(name, ident, taken):
    """A readable file name no other graph has."""
    base = re.sub(r'[\\/:*?"<>|\s.]+', '_', name).strip('_')[:48] or str(ident)
    found = base if base.casefold() not in taken else f'{base}_{ident}'
    while found.casefold() in taken:
        found += '_'
    taken.add(found.casefold())
    return found + '.py'


def write_all(contents, folder):
    """One file per graph of a level. Returns name, file and kind of each; a graph that cannot be read has a reason instead."""
    words, taken, rows = Words(contents), set(), []
    for record in contents['graphs'] + contents['composite_graphs']:
        row = {'name': record['name'] or '', 'nodes': len(record['nodes'])}
        try:
            if record['kind'] != 'ordinary':
                row.update(name=words.rows[owner(words, record['id'])]['zh'], composite=True)
            code = write(record, words)[0]
        except (ValueError, KeyError) as exc:
            rows.append({**row, 'unread': str(exc)})
            continue
        file = file_name(row['name'], record['id'], taken)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / file).write_text(code, encoding='utf-8', newline='\n')
        rows.append({**row, 'file': file})
    return rows


def write(record, words):
    """(code, the writer that made it)"""
    graph, composite = load(record, words)
    writer = Writer(graph, words, kind_of(record))
    methods = writer.write()
    head = heading(record, words, composite)
    lines = ['"""', *(f'{key}: {value}' for key, value in head.items())]
    notes = [get(raw, 1, default=b'').decode('utf-8').strip() for raw in vals(fields(record['raw']), 5)]
    for note in filter(None, notes):
        first, *rest = note.replace('\\', '/').replace('"""', '”').splitlines()
        lines += [f'画布注释: {first}', *(f'  {line}' for line in rest)]
    lines += ['"""', '']
    variables = [read_variable(raw, words) for raw in vals(fields(record['raw']), 6) if raw]
    if variables:
        lines += [f'{VARIABLES} = [', *(variable_line(variable, words) for variable in variables), ']', '']
    title = identifier(head['graph_name'])
    lines += ['', f"class {title if title.isidentifier() else '节点图_' + str(record['id'])}:"]
    for position, method in enumerate(methods):
        lines += ([''] if position else []) + method
    if not methods:
        lines.append('    pass')
    return '\n'.join(lines) + '\n', writer


def heading_of(code):
    """The lines at the top that say which graph a file is."""
    try:
        text = ast.get_docstring(ast.parse(code)) or ''
    except SyntaxError as exc:
        raise SourceError(exc.msg, line=exc.lineno) from exc
    return dict(re.findall(r'^(\w+): *(.*?) *$', text, re.M))


def read(code, record, words, *, new=False):
    """The nodes and variables an edited file stands for. A new graph has no earlier state to name."""
    composite = owner(words, record['id']) if record['kind'] != 'ordinary' else None
    head, tree = heading_of(code), ast.parse(code)
    listed = read_variables(tree, words)
    reader = Reader(code, words, kind_of(record), composite, listed, new if isinstance(new, ast.Module) else tree, bool(new),
                    FILTERS.get(get(get(record['raw'], 1, default=b''), 2, 0)))
    if new:
        return File(reader.read(), listed, head, reader)
    expected = heading(record, words, composite)
    if head.get(VERSION) != expected[VERSION]:
        raise SourceError('这张图在读出代码之后又改过，照旧代码写回会盖掉那些改动。请重新读出再改。' if VERSION in head
                          else f'文件开头缺少 {VERSION}，请从关卡读出代码再改，并保持文件开头不变。', line=1)
    for key in ('graph_id', 'graph_name', 'graph_type', 'graph_category'):
        if head.get(key, expected.get(key)) != expected.get(key):
            raise SourceError(f'这份代码的 {key} 是 {head[key]}，要改的节点图是 {expected.get(key)}。改图时请保持文件开头不变。', line=1)
    return File(reader.read(), listed, head, reader)


def read_variables(tree, words):
    found = []
    for item in tree.body:
        target = item.targets[0] if isinstance(item, ast.Assign) else item.target if isinstance(item, ast.AnnAssign) else None
        if getattr(target, 'id', None) != VARIABLES:
            continue
        for call in item.value.elts if isinstance(item.value, ast.List) else ():
            try:
                given = {keyword.arg: ast.literal_eval(keyword.value) for keyword in call.keywords}
                unknown = set(given) - {'name', 'variable_type', 'default_value', 'is_exposed', 'description', 'struct_name'}
                if unknown or not {'name', 'variable_type'} <= set(given):
                    raise ValueError('写 name、variable_type，可加 default_value、is_exposed、description'
                                     + (f"，没有 {'、'.join(sorted(map(str, unknown)))}。" if unknown else '。'))
                kind = given['variable_type']
                if kind in ('结构体', '结构体列表') and given.get('struct_name'):
                    kind = f"{kind}:{given['struct_name']}"
                token = words.type_token(kind)
                variable = Variable(given['name'], token, starting(token, given.get('default_value')), bool(given.get('is_exposed')))
                if len(variable.name) > 20:
                    raise ValueError(f'变量名「{variable.name}」超过 20 个字。')
                if variable.name in {other.name for other in found}:
                    raise ValueError(f'变量「{variable.name}」写了两次。')
                variable_bytes(variable, words)
            except (ValueError, KeyError, AttributeError, TypeError) as exc:
                raise SourceError(f'节点图变量写错了：{exc}', call) from exc
            found.append(variable)
    return found

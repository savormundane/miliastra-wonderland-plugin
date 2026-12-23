"""The names Graph Code uses for the nodes, ports and types of one file, in both directions."""
from dataclasses import dataclass, field
import re

from graph_language import TYPES, identifier, port_identifier, port_names
from level_inventory import fields
from miliastra.native.core import get, model
from miliastra.native.graph_ir import declaration_row, struct_of
from node_table import enum_values, nodes, options, split_types

# What each kind of stored graph is called, and which marks of the node table it takes nodes from.
KINDS = {**dict.fromkeys((20000, 20003, 20004, 20005), 'server'), **dict.fromkeys((20001, 20006), 'filter'), 20002: 'skill',
         20007: 'creation_decision', 20008: 'creation_skill', 20009: 'creation_status'}
PALETTES = {'skill': {'skill', 'control_skill'}}
COMPOSITE, SEND, LISTEN, PACK, UNPACK, MODIFY, SEND_SCRIPT = range(1000, 1007)
SIGNALS = {SEND, LISTEN, SEND_SCRIPT}
STRUCTURES = {PACK, UNPACK, MODIFY}
SIGNAL_PORTS = ('事件源实体', '事件源GUID', '信号来源实体')
FLOW_NAMES = {'flow_in': '流程入', 'flow_out': '流程出'}
SELECTORS = {**dict.fromkeys(SIGNALS, '信号名'), **dict.fromkeys(STRUCTURES, '结构体名')}
TYPE_NAMES = {text: name for name, text in TYPES.items()}


def text(raw):
    return (raw or b'').decode('utf-8', 'replace')


def unique(names):
    """Give repeated names a number, keeping the first as it is."""
    seen, result = {}, []
    for name in names:
        seen[name] = seen.get(name, 0) + 1
        result.append(name if seen[name] == 1 else f'{name}_{seen[name]}')
    return result


@dataclass
class Names:
    """What the code of a project calls things besides their names in the level."""
    signals: dict = field(default_factory=dict)      # signal ID -> signal name
    structures: dict = field(default_factory=dict)   # structure ID -> number in the level
    composites: dict = field(default_factory=dict)   # class name -> number of its node
    entries: dict = field(default_factory=dict)      # (class name, method) -> way in


class Words:
    """What the nodes, ports, signals, structures and composites of one GIL or GIA are called."""

    def __init__(self, contents, names=None):
        self.names = names or Names()
        self.contents = contents
        self.definitions = contents['definitions']
        self.rows = {ident: declaration_row(raw) for ident, raw in self.definitions.items()}
        self.structs = {}
        for raw in contents['structs']:
            body = get(raw, 1, default=b'')
            self.structs[get(body, 1, 0)] = text(get(body, 501))
        names = list(self.structs.values())
        self.struct_ids = {name: ident for ident, name in self.structs.items() if name and names.count(name) == 1}
        self._ports, self._vocabularies = {}, {}
        self.frame_ports = self._ports   # the edges of composites name their ports themselves

    @classmethod
    def read(cls, data):
        return cls(model(data))

    # types

    def struct_text(self, ident):
        name = self.structs.get(ident, '')
        return name if self.struct_ids.get(name) == ident and not re.search(r'[:"\\\n]', name) else str(ident)

    def type_text(self, token):
        if token.startswith('L<'):
            inner = self.type_text(token[2:-1])
            return inner + '列表' if not struct_of(token) else '结构体列表:' + self.struct_text(struct_of(token))
        if token.startswith('D<'):
            key, value = split_types(token[2:-1])
            return f'{self.type_text(key)}-{self.type_text(value)}字典'
        if token.startswith('E<'):
            return '枚举' + token[2:-1]
        if struct_of(token):
            return '结构体:' + self.struct_text(struct_of(token))
        return TYPES[token]

    def type_token(self, text):
        text = text.strip()
        if text.startswith(('结构体:', '结构体列表:')):
            kind, name = text.split(':', 1)
            ident = self.struct(name)
            if ident is None:
                raise ValueError(f'关卡里没有结构体「{name}」。')
            return f'Struct#{ident}' if kind == '结构体' else f'L<Struct#{ident}>'
        if text in TYPE_NAMES:
            return TYPE_NAMES[text]
        if text.endswith('字典') and '-' in text:
            key, value = text[:-2].split('-', 1)
            return f'D<{self.type_token(key)},{self.type_token(value)}>'
        if text.endswith('列表'):
            return f'L<{self.type_token(text[:-2])}>'
        if re.fullmatch(r'枚举\d+', text):
            return f'E<{text[2:]}>'
        raise ValueError(f'没有类型「{text}」。')

    # declarations

    def declaration_kind(self, ident):
        return get(get(self.definitions[ident], 107, default=b''), 1, 0)

    def category(self, ident):
        return get(get(get(self.definitions[ident], 4, default=b''), 1, default=b''), 2, 0)

    def subject(self, ident):
        """The signal name or structure number a declaration belongs to."""
        detail = get(self.definitions[ident], 107, default=b'')
        kind = get(detail, 1, 0)
        content = next((value for number, wire, value, _ in fields(detail) if number > 100 and wire == 2), b'')
        return text(get(content, 1)) if kind in SIGNALS else get(content, 1, 0) if kind in STRUCTURES else None

    def signal(self, name):
        """The name of a signal given by name or by its ID in the project, or None."""
        name = self.names.signals.get(name, name)
        return name if any(self.declaration_kind(ident) in SIGNALS and self.subject(ident) == name for ident in self.definitions) else None

    def struct(self, name):
        """The number of a structure given by name, number or its ID in the project, or None."""
        if name in self.names.structures or name in self.struct_ids:
            return self.names.structures.get(name) or self.struct_ids[name]
        return int(name) if name.isdigit() and int(name) in self.structs else None

    def composite_call(self, name):
        """The node a composite's class or call name stands for, or None."""
        found = self.names.composites.get(name)
        return found or next((ident for ident, row in self.rows.items()
                              if self.declaration_kind(ident) == COMPOSITE and identifier(row['zh']) == name), None)

    def entry(self, name, method):
        return self.names.entries.get((name, method), 0)

    def vocabulary(self, graph_kind):
        """Callable name -> node number, for one kind of graph."""
        if graph_kind not in self._vocabularies:
            names, palette = {}, PALETTES.get(graph_kind, {graph_kind})
            for ident, row in nodes().items():
                if palette & set(row['graphs']) or not row['graphs'] and row['side'] == ('server' if graph_kind == 'server' else 'client'):
                    names.setdefault(identifier(row['zh']), []).append(ident)
            side = 20000 if graph_kind == 'server' else None
            for ident, row in self.rows.items():
                if self.declaration_kind(ident) != COMPOSITE:
                    continue
                if (self.category(ident) == 20000) == (side == 20000):
                    names.setdefault(identifier(row['zh']) or '复合节点', []).append(ident)
            calls = {}
            for name, idents in names.items():
                idents.sort(key=lambda ident: (ident not in nodes() or not nodes()[ident]['graphs'], ident))
                for position, ident in enumerate(idents):
                    calls[name if position == 0 else f'{name}_{ident}'] = ident
            self._vocabularies[graph_kind] = calls, {ident: name for name, ident in calls.items()}
        return self._vocabularies[graph_kind]

    def call_name(self, node, graph_kind):
        ident = node.row['id']
        if node.declared and self.declaration_kind(ident) != COMPOSITE:
            kind = self.declaration_kind(ident)
            if kind == SEND:
                return '发送信号' if node.category == 20000 else '向服务器节点图发送信号'
            return {LISTEN: '监听信号', PACK: '拼装结构体', UNPACK: '拆分结构体', MODIFY: '修改结构体', SEND_SCRIPT: '发送客户端脚本信号'}[kind]
        return self.vocabulary(graph_kind)[1].get(ident) or identifier(node.row['zh'])

    # ports

    def ports(self, ident):
        """{'in': {index: name}, 'out': …, 'flow_in': …, 'flow_out': …}; hidden inputs carry a leading underscore."""
        if ident not in self._ports:
            declared = self.rows.get(ident)
            row = declared or nodes()[ident]
            kind = self.declaration_kind(ident) if declared else None
            result = {}
            for side in ('in', 'out', 'flow_in', 'flow_out'):
                named = port_names(row, side) if side in ('in', 'out') and not declared else {}
                names = []
                for index, pin in enumerate(row.get(side, ())):
                    name = named.get(index) or port_identifier(pin[0]) or f'端口{index}'
                    if side in FLOW_NAMES and len(row[side]) == 1 and not pin[0]:
                        name = FLOW_NAMES[side]
                    if kind == LISTEN and side == 'out' and index < len(SIGNAL_PORTS):
                        name = SIGNAL_PORTS[index]
                    if kind in (UNPACK, MODIFY) and side == 'in' and not index or kind == PACK and side == 'out':
                        name = '结构体'     # The editor labels this port with the name of the structure.
                    if kind == MODIFY and side == 'in' and index:
                        name = names[-1] + '_写入' if not index % 2 else name
                    if options(pin).get('hidden'):
                        name = '_' + name
                    names.append(name)
                result[side] = dict(enumerate(unique(names)))
            self._ports[ident] = result
        return self._ports[ident]


def enum_text(token, number):
    """An option by name, or None when the table does not know it."""
    return enum_values(token).get(str(number))

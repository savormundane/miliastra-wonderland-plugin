"""The edge of a composite's inner graph, as nodes of that graph.

A composite's pins lead to pins of its inner nodes. Read as nodes of their own (entries that start a flow, exits that
end one, one source of all inputs and a holder for each output) they need no special case when the graph becomes code.
"""
from level_authoring import integer, msg
from level_inventory import fields, vals
from miliastra.native.core import get
from miliastra.native.graph_ir import Link, Node, kernel_of, shell_index, signature
from miliastra.native.graph_words import COMPOSITE

INPUTS, ENTRY, EXIT, OUTPUT = '输入', '入口', '流程出', '数据出'
FLOW_IN, FLOW_OUT, DATA_IN, DATA_OUT = 1, 2, 3, 4


def role(row):
    """Which part of the edge a row stands for, or None for a real node."""
    return row['id'][0] if isinstance(row['id'], tuple) else None


def frame_row(words, ident, part, index=0):
    """The row of one part, whose ports carry the composite's own names."""
    row, ports = words.rows[ident], words.ports(ident)
    key = (part, ident, index)
    result = {'id': key, 'zh': part, 'graphs': ()}
    names = {'in': {}, 'out': {}, 'flow_in': {}, 'flow_out': {}}
    if part == INPUTS:
        result['out'], names['out'] = row['in'], ports['in']
    elif part == ENTRY:
        result['flow_out'], names['flow_out'] = [row['flow_in'][index]], {0: ports['flow_in'][index]}
    elif part == EXIT:
        result['flow_in'], names['flow_in'] = [row['flow_out'][index]], {0: ports['flow_out'][index]}
    else:
        result['in'], names['in'] = [row['out'][index]], {0: ports['out'][index]}
    words.frame_ports[key] = names
    return result


def owner(words, graph_id):
    """The composite a stored inner graph belongs to."""
    for ident, raw in words.definitions.items():
        if words.declaration_kind(ident) == COMPOSITE and get(get(get(raw, 4, default=b''), 4, default=b''), 5, 0) == graph_id:
            return ident
    raise ValueError(f'没有找到节点图 {graph_id} 所属的复合节点。')


def frame_pins(raw, graph):
    """The interface of a stored inner graph: (kind, outer index, node, inner index)."""
    for pin in vals(fields(raw), 4):
        outer, inner = get(pin, 1, default=b''), get(pin, 3, default=b'')
        kind, target, slot = get(outer, 1, 0), get(pin, 2, 0), get(inner, 2, 0, 0)
        if kind == DATA_IN and shell_index(graph[target], slot) != slot:
            slot = get(get(pin, 4, default=b''), 2, 0, 0)
        yield kind, get(outer, 2, 0, 0), target, slot


def add_frame(graph, raw, words, ident):
    """Put the edge into a decoded inner graph, under negative node numbers."""
    parts = {}

    def part(name, index=0):
        if (name, index) not in parts:
            node = Node(-len(parts) - 1, frame_row(words, ident, name, index), 0)
            parts[name, index] = graph[node.id] = node
        return parts[name, index]

    for kind, index, target, slot in frame_pins(raw, graph):
        if kind == FLOW_IN:
            part(ENTRY, index).flows.setdefault(0, []).append((target, slot))
        elif kind == FLOW_OUT:
            graph[target].flows.setdefault(slot, []).append((part(EXIT, index).id, 0))
        elif kind == DATA_IN:
            graph[target].inputs[slot] = Link(part(INPUTS).id, index)
        elif kind == DATA_OUT:
            part(OUTPUT, index).inputs[0] = Link(target, slot)
        else:
            raise ValueError(f'复合节点有未知的端口种类 {kind}')
    return graph


def take_frame(graph):
    """Remove the edge again. Returns the interface pins it stands for: (kind, outer index, node, inner index)."""
    edge = {ident: node for ident, node in graph.items() if role(node.row)}
    pins = []
    for ident, node in edge.items():
        index = node.row['id'][2]
        if role(node.row) == ENTRY:
            pins += [(FLOW_IN, index, target, into) for target, into in node.flows.get(0, ())]
        elif role(node.row) == OUTPUT and 0 in node.inputs:
            pins.append((DATA_OUT, index, node.inputs[0].node, node.inputs[0].output))
        del graph[ident]
    for node in graph.values():
        for output, targets in list(node.flows.items()):
            pins += [(FLOW_OUT, edge[target].row['id'][2], node.id, output) for target, _ in targets if target in edge]
            node.flows[output] = [found for found in targets if found[0] not in edge]
            if not node.flows[output]:
                del node.flows[output]
        for index, given in list(node.inputs.items()):
            if isinstance(given, Link) and given.node in edge:
                pins.append((DATA_IN, given.output, node.id, index))
                del node.inputs[index]
    return pins


def frame_pin(pin, graph):
    """One interface pin as the inner graph stores it."""
    kind, outer, ident, index = pin
    side = {FLOW_IN: 'flow_in', FLOW_OUT: 'flow_out', DATA_IN: 'in', DATA_OUT: 'out'}[kind]
    shell = shell_index(graph[ident], index) if kind == DATA_IN else index
    return msg(4, msg(1, signature(kind, outer)) + integer(2, ident) + msg(3, signature(kind, shell))
               + msg(4, signature(kind, kernel_of(graph, ident, side, index))))


__all__ = ['ENTRY', 'EXIT', 'INPUTS', 'OUTPUT', 'add_frame', 'frame_pin', 'frame_pins', 'frame_row', 'owner', 'role', 'take_frame']

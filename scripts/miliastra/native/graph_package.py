"""One graph of a level as an importable GIA, with the signals, structures and composites it needs."""
import os
import re

from level_authoring import integer, msg, pack, text
from level_inventory import fields, vals
from miliastra.native.core import definition_id, descriptor_structure_ids, get, ref
from miliastra.native.graph_file import load, read_variable
from miliastra.native.graph_ir import COMPOSITE, SEND, declaration_subject, struct_of

VERSION = '7.3.0'
# Stored kind of graph -> what a GIA calls it. Those of the client count as resources of their own.
UNITS = {20000: 9, 20001: 10, 20002: 11, 20003: 22, 20004: 23, 20005: 46, 20006: 47, 20007: 51, 20008: 52, 20009: 53}
SERVER_SIDE = {20000, 20003, 20004, 20005}
DECLARATION, STRUCTURE = 23, 15


def graph_place(raw):
    head = get(raw, 1, default=b'')
    kind, ident = get(head, 2, 0), get(head, 5, 0)
    return integer(2, 5) + integer(4, ident) if kind in SERVER_SIDE else integer(2, 1) + integer(3, 3) + integer(4, ident)


def structures_in(raw):
    """Every structure a message names in a type, a value or a member."""
    found = set()
    for number, wire, value, _ in fields(raw):
        if wire == 2 and number in (102, 103):
            found |= set(descriptor_structure_ids(get(value, 4, default=b'')))
    return found


def member_structures(raw):
    found = set()
    for member in vals(fields(get(raw, 1, default=b'')), 3):
        kind = get(member, 1, default=b'')
        detail = get(kind, 2, default=b'')
        found.add(get(detail, 2, 0) if get(kind, 1, 0) in (25, 26) else get(detail, 504, 0))
    return found - {None}


def package(contents, words, graph_id):
    """The GIA of one ordinary graph of a level, and the composites it brings along: (file, [composite graph])."""
    definitions = contents['definitions']
    inner = {graph['id']: graph for graph in contents['composite_graphs']}
    stored = {get(get(raw, 1, default=b''), 1, 0): raw for raw in contents['structs']}
    peers = {}
    for ident, raw in definitions.items():
        kind, subject = declaration_subject(raw)
        if kind != COMPOSITE:
            peers.setdefault((kind > 1002 and kind != 1006, subject), []).append(ident)
    main = next(graph for graph in contents['graphs'] if graph['id'] == graph_id)
    needed, wanted, graphs, waiting = [], set(), [], [main]
    structures = []

    def want_structure(ident):
        if ident is None or ident in structures:
            return
        if ident not in stored:
            raise ValueError(f'关卡里没有编号为 {ident} 的结构体。')
        structures.append(ident)
        for other in member_structures(stored[ident]):
            want_structure(other)
        for node in peers.get((True, ident), ()):
            want(node)

    def want(ident):
        if ident in wanted:
            return
        wanted.add(ident)
        needed.append(ident)
        raw = definitions[ident]
        kind, subject = declaration_subject(raw)
        for other in structures_in(raw):
            want_structure(other)
        if kind == COMPOSITE:
            waiting.append(inner[ref(get(get(raw, 4), 4))])
        elif (key := (kind > 1002 and kind != 1006, subject)) in peers and not key[0]:
            for node in peers[key]:
                want(node)

    links = {}
    while waiting:
        graph = waiting.pop(0)
        graphs.append(graph)
        used = [ident for ident in dict.fromkeys(definition_id(node, definitions) for node in graph['nodes'].values()) if ident in definitions]
        decoded = load(graph, words)[0]
        types = [found for node in decoded.values() for found in node.types.values()]
        types += [read_variable(raw, words).type for raw in vals(fields(graph['raw']), 6) if raw]
        own = dict.fromkeys(struct_of(found) for found in types if struct_of(found))
        for ident in used:
            want(ident)
        for ident in own:
            want_structure(ident)
        links[graph['id'], graph is main] = [declaration_place(ident) for ident in used] + [structure_place(ident) for ident in own]

    units = []
    for graph in graphs:
        head = get(get(graph['raw'], 1), 2, 0)
        unit = msg(1, graph_place(graph['raw'])) + b''.join(msg(2, place) for place in links[graph['id'], graph is main])
        unit += (text(3, graph['name']) if graph['name'] else b'') + integer(5, UNITS[head]) + msg(13, msg(1, msg(1, graph['raw'])))
        units.append(msg(1 if graph is main else 2, unit))
    for ident in needed:
        raw = definitions[ident]
        kind, subject = declaration_subject(raw)
        if kind == COMPOSITE:
            others = [graph_place(inner[ref(get(get(raw, 4), 4))]['raw'])]
        elif kind > 1002 and kind != 1006:
            others = []
        else:
            others = [declaration_place(node) for node in peers[False, subject] if node != ident]
        others += [structure_place(found) for found in sorted(structures_in(raw))]
        units.append(msg(2, msg(1, declaration_place(ident)) + b''.join(msg(2, place) for place in others)
                         + msg(3, get(raw, 200, default=b'')) + integer(5, 14 if kind == SEND else 12) + msg(14, msg(1, msg(1, raw)))))
    for ident in structures:
        others = [structure_place(found) for found in sorted(member_structures(stored[ident]))]
        name = get(get(stored[ident], 1), 501, default=b'')
        units.append(msg(2, msg(1, structure_place(ident)) + b''.join(msg(2, place) for place in others)
                         + msg(3, name) + integer(5, 29) + msg(22, msg(1, stored[ident]))))
    label = re.sub(r'[\\/:*?"<>|\s]+', '_', main['name'])
    epoch = int(os.environ.get('MILIASTRA_WONDERLAND_GRAPH_EXPORT_EPOCH', '0'))
    if not 0 <= epoch <= 253402300799:
        raise ValueError('Invalid graph export timestamp')
    tail = text(3, f'0-{epoch}-{graph_id}-\\{label}.gia') + text(5, VERSION)
    return pack(b''.join(units) + tail, (1, 806, 3)), graphs[1:]


def declaration_place(ident):
    return integer(2, DECLARATION) + integer(4, ident)


def structure_place(ident):
    return integer(2, 1) + integer(3, STRUCTURE) + integer(4, ident)


__all__ = ['package']

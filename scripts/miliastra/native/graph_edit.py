"""Changes a stored node graph from edited Graph Code, leaving every node the edit does not touch as it was."""
from dataclasses import replace
from difflib import SequenceMatcher
import struct

from level_authoring import integer, msg
from level_inventory import fields, vals
from miliastra.native.core import get, put, set_section
from miliastra.native.graph_file import heading_of, read, variable_bytes, write
from miliastra.native.graph_frame import frame_pin, frame_pins, role, take_frame
from miliastra.native.graph_ir import SERVER, Constant, Link, Node, decode, node_body, place
from miliastra.native.graph_registration import key, registration
from miliastra.native.graph_source import SourceError
from miliastra.native.graph_text import automatic, flow_node
from miliastra.native.graph_types import generic_names
from miliastra.native.graph_words import Words
from miliastra.native.graph_words import MODIFY


class Mismatch(ValueError):
    """The text does not stand for the graph it was written from."""


def content(node, words):
    """What a node holds, without the hidden inputs that follow from the rest."""
    # A structure that lost a member can leave its pin behind.
    shown = {index: value for index, value in node.inputs.items() if index < len(node.row.get('in', ()))}
    if node.declared:
        if words.declaration_kind(node.row['id']) == MODIFY:
            for index in range(2, len(node.row['in']), 2):
                given = shown.pop(index, None)
                on = isinstance(given, Constant) and bool(given.value)
                if on != (index - 1 in shown):
                    shown[index] = Constant(on)
    else:
        for index, expected in automatic(node).items():
            given = shown.get(index)
            if given is not None and (expected is None or isinstance(given, Constant) and given.value == expected):
                del shown[index]
    return {index: value.value if isinstance(value, Constant) else value for index, value in shown.items()}


def pair(writer, reader):
    """Stored node -> node of the text, for a text that stands for exactly the stored graph."""
    stored, read, words = writer.graph, reader.graph, writer.words
    found, queue = {}, []

    def meet(one, two, where):
        if found.setdefault(one, two) != two:
            raise Mismatch(f'节点 {one} 在代码里对应了两个节点（{where}）')
        queue.append((one, two))

    for name, body in writer.bodies.items():
        method = reader.methods[name]
        if body['event']:
            meet(body['node'].id, method.event, name)
            continue
        results = [statement.result for statement in body['block'].statements if statement.result is not None]
        if body.get('shared') or name.startswith('on_'):
            value = reader.settle(method.returned)
            meet(results[0], value.node, name)
        elif results:
            if len(results) != len(method.loose):
                raise Mismatch(f'{name} 的取值节点数量不同')
            for one, two in zip(results, method.loose):
                meet(one, two, name)
        else:
            meet(body['node'].id, method.entries[0][0], name)
    done = set()
    while queue:
        one, two = queue.pop()
        if one in done:
            continue
        done.add(one)
        a, b = stored[one], read[two]
        where = f"节点 {one}「{a.row['zh']}」"
        if a.row['id'] != b.row['id']:
            raise Mismatch(f"{where}变成了「{b.row['zh']}」")
        if a.types != b.types and not a.declared:
            raise Mismatch(f'{where}的类型不同：{a.types} {b.types}')
        left, right = content(a, words), content(b, words)
        if set(left) != set(right):
            raise Mismatch(f'{where}的输入不同：{left} {right}')
        for index, value in left.items():
            other = right[index]
            if isinstance(value, Link) != isinstance(other, Link):
                raise Mismatch(f'{where}的输入 {index} 不同：{value} {other}')
            if isinstance(value, Link):
                if value.output != other.output:
                    raise Mismatch(f'{where}的输入 {index} 接到了别的输出')
                meet(value.node, other.node, where)
            elif value != other:
                raise Mismatch(f'{where}的输入 {index} 不同：{value!r} {other!r}')
        flows, others = ({output: targets for output, targets in node.flows.items() if targets} for node in (a, b))
        if {output: len(targets) for output, targets in flows.items()} != {output: len(targets) for output, targets in others.items()}:
            raise Mismatch(f'{where}的流程连线不同：{flows} {others}')
        for output, targets in flows.items():
            for (target, into), (peer, entry) in zip(targets, others[output]):
                if into != entry:
                    raise Mismatch(f'{where}的流程接到了别的入口')
                meet(target, peer, where)
    if set(found) != set(stored) or len(found) != len(read):
        raise Mismatch(f'代码少了节点 {sorted(set(stored) - set(found))}，多了 {len(read) - len(found)} 个')
    return found


# ---- which node of the edited text is which stored node ----

def outline(reader, code):
    """Each line's text, and the nodes written on it from left to right."""
    lines = code.splitlines()
    found, method, methods = {}, '', {}
    for ident, (line, column, row) in reader.spots.items():
        found.setdefault(line, []).append((column, ident, row))
    for number, line in enumerate(lines, 1):
        if line.startswith('    def '):
            method = line.split('(')[0]
        methods[number] = method
    return [line.strip() for line in lines], {line: [(ident, row) for _, ident, row in sorted(spots, key=lambda spot: spot[:2])]
                                              for line, spots in found.items()}, methods


def match(old, old_code, new, new_code):
    """Node of the edited text -> node of the text before the edit."""
    before, old_nodes, old_methods = outline(old, old_code)
    after, new_nodes, new_methods = outline(new, new_code)
    found = {}
    edge = {node.row['id']: ident for ident, node in old.graph.items() if role(node.row)}
    for ident, node in new.graph.items():
        if role(node.row) and node.row['id'] in edge:
            found[ident] = edge[node.row['id']]
    taken = set(found.values())

    def left(nodes, line, used):
        return [(ident, row) for ident, row in nodes.get(line, ()) if ident not in used]

    def align(first, second):
        """Pair two rows of nodes by the longest run of equal kinds."""
        blocks = SequenceMatcher(None, [str(row) for _, row in first], [str(row) for _, row in second], False).get_matching_blocks()
        for one, two, size in blocks:
            for step in range(size):
                found[second[two + step][0]] = first[one + step][0]
                taken.add(first[one + step][0])

    pairs, old_left, new_left, spans = [], [], [], []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, before, after, False).get_opcodes():
        if tag == 'equal':
            pairs += [(i1 + step + 1, j1 + step + 1) for step in range(i2 - i1)]
        else:
            spans.append((range(i1 + 1, i2 + 1), range(j1 + 1, j2 + 1)))
            old_left += spans[-1][0]
            new_left += spans[-1][1]
    for one, two in pairs:
        align(left(old_nodes, one, taken), left(new_nodes, two, found))
    moved = {}
    for line in old_left:
        moved.setdefault(before[line - 1], []).append(line)
    for line in new_left:
        if new_nodes.get(line) and moved.get(after[line - 1]):
            align(left(old_nodes, moved[after[line - 1]].pop(0), taken), left(new_nodes, line, found))
    for olds, news in spans:
        for line in news:
            rest = left(new_nodes, line, found)
            options = [(SequenceMatcher(None, before[one - 1], after[line - 1], False).ratio(), -one)
                       for one in olds if left(old_nodes, one, taken)] if rest else []
            if options and max(options)[0] > 0.5:
                align(left(old_nodes, -max(options)[1], taken), rest)
    # A value moved to a line of its own stays the same node, as long as it stays in its method.
    spare = {}
    for line in sorted(old_nodes):
        for ident, row in left(old_nodes, line, taken):
            spare.setdefault((old_methods.get(line), row), []).append(ident)
    for line in sorted(new_nodes):
        for ident, row in left(new_nodes, line, found):
            if spare.get((new_methods.get(line), row)):
                found[ident] = spare[new_methods.get(line), row].pop(0)
    return found


# ---- putting the edit into the stored graph ----

def translated(graph, names):
    """The same nodes under the numbers the file uses."""
    result = {}
    for ident, node in graph.items():
        inputs = {index: Link(names[given.node], given.output) if isinstance(given, Link) else given
                  for index, given in node.inputs.items()}
        flows = {output: [(names[target], into) for target, into in targets] for output, targets in node.flows.items() if targets}
        result[names[ident]] = Node(names[ident], node.row, node.category, dict(node.types), inputs, flows, node.note)
    return result


def changed_pins(old, new):
    """The pins of one node an edit touches, or None when it became another node altogether."""
    if old.row['id'] != new.row['id'] or not old.declared and old.types != new.types:
        return None
    result = {(3, index) for index in set(old.inputs) | set(new.inputs) if old.inputs.get(index) != new.inputs.get(index)}
    return result | {(2, output) for output in set(old.flows) | set(new.flows) if old.flows.get(output) != new.flows.get(output)}


def rebuilt(raw, node, touched, graph):
    """A stored node with the touched pins replaced and everything else as it was."""
    fresh = node_body(node, graph)
    if touched is None:
        kept = b''.join(part for number, _, _, part in fields(raw) if number == 1)
        rest = b''.join(part for number, _, _, part in fields(raw) if number > 4 and number not in (9, 10))
        return kept + fresh + rest + marks(node)
    pins = {place(p, node.row): p for p in vals(fields(raw), 4)}
    new = {place(p, node.row): p for p in vals(fields(fresh), 4)}
    for key in touched:
        pins.pop(key, None)
        if key in new:
            pins[key] = new[key]
    head = b''.join(part for number, _, _, part in fields(raw) if number < 4)
    tail = b''.join(part for number, _, _, part in fields(raw) if number > 4)
    return head + b''.join(msg(4, pins[key]) for key in sorted(pins)) + tail


def marks(node):
    """What a node repeats from the declaration or the list of structures it belongs to."""
    if node.declared:
        version = get(get(node.row['definition'], 4, default=b''), 5, 0)
        return integer(9, version) if version else b''
    found = key(node.row, node.types) if node.category == SERVER else None
    return msg(10, found) if found else b''


def noted(raw, note):
    """A stored node with another note."""
    parts = [(number, part) for number, _, _, part in fields(raw) if number != 7]
    if note:
        parts.append((7, msg(7, msg(1, note.encode('utf-8')))))
    return b''.join(part for _, part in sorted(parts, key=lambda item: item[0]))


def arrange(graph, new, stored):
    """Places for new nodes: a step after what leads to them, a value before what uses it."""
    spots = {ident: node.position for ident, node in stored.items() if ident in graph}
    before, users = {}, {}
    for ident, node in graph.items():
        for targets in node.flows.values():
            for target, _ in targets:
                before.setdefault(target, ident)
        for given in node.inputs.values():
            if isinstance(given, Link):
                users.setdefault(given.node, ident)

    def free(x, y):
        while any(abs(x - a) < 300 and abs(y - b) < 160 for a, b in spots.values()):
            y += 170
        return x, y

    bottom = max((y for _, y in spots.values()), default=0.0) + 500
    left = min((x for x, _ in spots.values()), default=0.0)
    waiting = sorted(new, key=lambda ident: (not flow_node(graph[ident].row), ident))
    while waiting:
        ident = next((ident for ident in waiting if before.get(ident) in spots or users.get(ident) in spots), waiting[0])
        waiting.remove(ident)
        if before.get(ident) in spots:
            x, y = spots[before[ident]]
            spots[ident] = free(x + 400, y)
        elif users.get(ident) in spots:
            x, y = spots[users[ident]]
            spots[ident] = free(x - 400, y + 170)
        else:
            spots[ident] = free(left, bottom)
    return spots


def created(node, graph, spot):
    x, y = spot
    where = b''.join(bytes([axis << 3 | 5]) + struct.pack('<f', number) for axis, number in ((5, x), (6, y)))
    note = msg(7, msg(1, node.note.encode('utf-8'))) if node.note else b''
    return integer(1, node.id) + node_body(node, graph) + where + note + marks(node)


def check(raw, wanted, pins, words):
    """Read the result again and compare it with what the text says."""
    result = decode(raw, words.definitions, words.rows)
    if set(result) != set(wanted):
        raise Mismatch('写出的节点和代码不一致。')
    wanted = {ident: replace(node, inputs=dict(node.inputs)) for ident, node in wanted.items()}
    for kind, outer, ident, index in pins:  # What a composite's own input feeds counts as linked.
        if kind == 3:
            result[ident].inputs[index] = wanted[ident].inputs[index] = Link(0, outer)
    for ident, node in wanted.items():
        found = result[ident]
        same = found.row['id'] == node.row['id'] and (node.declared or found.types == node.types)
        flows = {output: targets for output, targets in found.flows.items() if targets}
        if not same or content(found, words) != content(node, words) or flows != node.flows:
            raise Mismatch(f"节点 {ident}「{node.row['zh']}」写出后和代码不一致。")
    stored = list(frame_pins(raw, result))
    if sorted(stored) != sorted(pins):
        raise Mismatch('复合节点的端口接线写出后和代码不一致。')


def edit(record, code, words, *, new=False):
    """The stored graph with the edited text put into it, and what changed: (raw graph, report)."""
    raw = record['raw']
    old_code, writer = write(record, words)
    old, new = read(old_code, record, words), read(code, record, words, new=new)
    names = {two: one for one, two in pair(writer, old.reader).items()}      # node of the old text -> stored number
    pairs = match(old.reader, old_code, new.reader, code)
    stored = decode(raw, words.definitions, words.rows)
    fresh, edge = max(stored, default=0), min(writer.graph, default=0)
    chosen = {}
    for ident, node in new.graph.items():
        if ident in pairs:
            chosen[ident] = names[pairs[ident]]
        elif role(node.row):
            edge = min(edge, 0) - 1
            chosen[ident] = edge
        else:
            fresh += 1
            chosen[ident] = fresh
    source = {names[ident]: old.graph[ident] for ident in old.graph}
    for (ident, index), (reason, line) in new.reader.mismatches.items():
        given = new.graph[ident].inputs[index]
        kept = source.get(chosen[ident])
        if kept is None or index not in kept.inputs or not isinstance(kept.inputs[index], Link) \
                or (names[kept.inputs[index].node], kept.inputs[index].output) != (chosen[given.node], given.output):
            raise SourceError(reason, line=line)
    before, after = translated(old.graph, names), translated(new.graph, chosen)
    old_pins, new_pins = take_frame(before), take_frame(after)
    added = [ident for ident in after if ident not in stored]
    spots, gone = arrange(after, added, stored), set(old_pins) - set(new_pins)
    nodes, report = [], {'added': len(added), 'changed': 0, 'removed': sum(ident not in after for ident in stored)}
    for ident, node in stored.items():
        if ident not in after:
            continue
        wanted, touched = after[ident], changed_pins(before[ident], after[ident])
        if touched is not None:
            touched |= {(3, index) for kind, _, target, index in gone if kind == 3 and target == ident}
        result = node.raw if touched == set() else rebuilt(node.raw, wanted, touched, after)
        if wanted.note != before[ident].note:
            result = noted(result, wanted.note)
        report['changed'] += result != node.raw
        nodes.append(result)
    for ident, node in new.graph.items():
        if chosen[ident] in added and not node.declared and any(name not in node.types for name in generic_names(node.row)):
            raise SourceError(f"「{node.row['zh']}」还没有选定类型，新写的节点要写明 类型=\"整数\" 这样的类型。", line=new.reader.spots[ident][0])
    try:
        nodes += [created(after[ident], after, spots[ident]) for ident in added]
        listed = registrations(raw, after)
    except ValueError as exc:
        raise SourceError(str(exc)) from exc
    parts = {number: [] for number in (3, 4, 6, 7)}
    parts[3] = [msg(3, node) for node in nodes]
    parts[4] = interface(raw, stored, new_pins, after)
    parts[6], report['variables'] = variables(raw, old.variables, new.variables, words)
    parts[7] = listed
    if not any(report.values()) and sorted(old_pins) == sorted(new_pins):
        return raw, report
    others = [(number, part) for number, _, _, part in fields(raw) if number not in parts]
    result = b''.join(part for _, part in sorted(others + [(number, part) for number, found in parts.items() for part in found],
                                                 key=lambda item: item[0]))
    check(result, after, new_pins, words)
    return result, report


def target(code, words):
    """The stored graph an edited file names in its first lines."""
    head = heading_of(code)
    pool = 'composite_graphs' if 'composite_id' in head else 'graphs'
    found = [record for record in words.contents[pool] if str(record['id']) == head.get('graph_id')]
    if len(found) != 1:
        raise SourceError(f"关卡里没有编号为 {head.get('graph_id', '（没写）')} 的节点图。请用从这个关卡读出的代码来改。", line=1)
    return found[0]


def apply_edit(data, contents, code):
    """Put an edited file into its level: (new level, what changed)."""
    words = Words(contents)
    record = target(code, words)
    raw, report = edit(record, code, words)
    detail = {'graph_kind': record['kind'], 'graph_id': record['id'], 'graph_name': record['name'], **report}
    if raw == record['raw']:
        return data, detail
    number = 1 if record['kind'] == 'ordinary' else 4
    section = b''.join(msg(number, put(value, 1, raw)) if field == number and wire == 2 and get(value, 1) == record['raw'] else part
                       for field, wire, value, part in fields(get(data[20:-4], 10, default=b'')))
    return set_section(data, 10, section), detail


def interface(raw, stored, new, graph):
    kept = {}
    for found, pin in zip(frame_pins(raw, stored), vals(fields(raw), 4)):
        kept[found] = msg(4, pin)
    added = [frame_pin(pin, graph) for pin in new if pin not in kept]
    return [part for pin, part in kept.items() if pin in new] + added


def registrations(raw, graph):
    """The list of structure variants, with those the edit brings in."""
    stored = vals(fields(raw), 7)
    result, known = [msg(7, item) for item in stored], {get(item, 1, default=b'') for item in stored}
    for node in graph.values():
        found = key(node.row, node.types) if not node.declared and node.category == SERVER else None
        if found and found not in known:
            known.add(found)
            result.append(msg(7, registration(node.row, node.types)))
    return result


def variables(raw, old, new, words):
    stored = [part for number, _, _, part in fields(raw) if number == 6]
    if old == new:
        return stored, 0
    kept = {variable: part for variable, part in zip(((item.name, repr(item)) for item in old),
                                                     (part for number, _, value, part in fields(raw) if number == 6 and value))}
    result = [kept.get((item.name, repr(item))) or msg(6, variable_bytes(item, words)) for item in new]
    return result, len({repr(item) for item in old} ^ {repr(item) for item in new})


__all__ = ['Mismatch', 'apply_edit', 'edit', 'match', 'pair']

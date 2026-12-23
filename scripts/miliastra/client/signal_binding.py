"""Signals a server graph sends to client scripts, each to the player its request came from or the player a field names."""
from dataclasses import replace

from level_authoring import msg, set_section
from level_inventory import fields, vals
from miliastra.native.core import get, model, put, ref, rewrite
from miliastra.native.declarations import add_script_senders
from miliastra.native.graph_edit import created
from miliastra.native.graph_ir import Link, decode
from miliastra.native.graph_words import Words

SOURCE = 2      # 信号来源实体 among the outputs of the node that listens


def request_of(graph, ident, listeners):
    """The one event that leads to a node."""
    found = set()
    for event in listeners:
        waiting, seen = [event], set()
        while waiting:
            current = waiting.pop()
            if current not in seen:
                seen.add(current)
                waiting += [target for targets in graph[current].flows.values() for target, _ in targets]
        if ident in seen:
            found.add(event)
    if len(found) != 1:
        raise ValueError('回复给客户端的信号要由唯一一个监听信号的事件触发，才知道发给谁。')
    return found.pop()


def bind_replies(data, names, targets=None):
    """targets: signal -> 'signal_source' or 'field:<parameter that holds the player>'."""
    targets = targets or {}
    data = add_script_senders(data, names)
    contents = model(data)
    words = Words(contents)
    senders, listeners, reports = {}, set(), []
    for record in contents['signals']:
        name = get(record, 3, default=b'').decode('utf-8')
        listeners.add(ref(get(record, 2)))
        if name in names:
            senders[ref(get(record, 1))] = name, ref(get(record, 9))
            reports.append({'name': name, 'definition_id': ref(get(record, 9)), 'target': targets.get(name, 'signal_source'),
                            'parameter_count': len(vals(fields(record), 4))})
    missing = set(names) - {name for name, _ in senders.values()}
    if missing:
        raise ValueError('关卡里没有这些回复信号：' + '、'.join(sorted(missing)))

    def patch(wrapper):
        raw = get(wrapper, 1)
        graph = decode(raw, words.definitions, words.rows) if raw else {}
        replies = {ident: senders[node.row['id']] for ident, node in graph.items() if node.row['id'] in senders}
        if not replies:
            return wrapper
        events = [ident for ident, node in graph.items() if node.row['id'] in listeners]
        for ident, (name, sender) in replies.items():
            node, policy = graph[ident], targets.get(name, 'signal_source')
            if policy.startswith('field:'):
                player = node.inputs[[pin[0] for pin in node.row['in']].index(policy[6:])]
            else:
                player = Link(request_of(graph, ident, events), SOURCE)
            graph[ident] = replace(node, row=words.rows[sender], inputs={0: player, **{at + 1: value for at, value in node.inputs.items()}})
        return put(wrapper, 1, rewrite(raw, 3, lambda stored: created(graph[get(stored, 1, 0)], graph, graph[get(stored, 1, 0)].position)
                                       if get(stored, 1, 0) in replies else stored))

    section = rewrite(get(data[20:-4], 10, default=b''), 1, patch)
    return set_section(data, 10, section), reports

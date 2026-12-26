"""Append snapshot fields without renumbering the signal or any existing port.

Only declarations we can reproduce byte for byte and writers included in this
very update qualify. Do not infer ownership from a signal or script name alone.
"""
from authoring_io import read_json
from game_merge import UpdateRefused
from level_authoring import inspect_bindings, set_section
from level_inventory import container, fields, unique, vals
from miliastra.native.core import definition_id, get, model, put, ref, replace_message, slot
from miliastra.native.declarations import Numbers, signal_records
from protocol_codegen import wire
from protocol_types import TYPES, validate_protocol


def extensions(before, after):
    """Describe the only changes that leave every existing argument in place."""
    old = {s['name']: s for s in before.get('signals', [])}
    new = {s['name']: s for s in after.get('signals', [])}
    if old.keys() != new.keys():
        raise UpdateRefused('不能增删或改名已有信号，可在原字段末尾追加玩家或关卡数值')
    changed = {}
    for name, signal in new.items():
        previous = old[name]
        if signal == previous:
            continue
        size = len(previous['fields'])
        if (len(signal['fields']) <= size or {**signal, 'fields': signal['fields'][:size]} != previous
                or any(f['type'] != 'integer' for f in signal['fields'][size:])):
            raise UpdateRefused('不能改动已有信号的参数或接收者。只能在末尾追加整数 ' + name)
        changed[name] = [field['name'] for field in signal['fields'][size:]]
    if changed and not (before.get('ui', {}).get('labels') and after.get('ui', {}).get('labels') and after.get('routes')):
        raise UpdateRefused('改了信号 ' + '、'.join(changed) + '。扩展信号需要原有的自动生成文字和能核对新提示的路线')
    return changed


def _declaration(contents, name):
    records = [s for s in contents['signals'] if get(s, 3) == name.encode()]
    if len(records) != 1:
        raise UpdateRefused('无法唯一确认原信号 ' + name)
    record = records[0]
    ids = [ref(get(record, i, default=b'')) for i in (1, 2, 7, 9)]
    if len(set(ids)) != 4 or any(i not in contents['definitions'] for i in ids):
        raise UpdateRefused('原信号声明不完整 ' + name)
    return record, {i: contents['definitions'][i] for i in ids}


def _senders(contents, ids, name):
    *_, client = ids
    for graph in [*contents['graphs'], *contents['composite_graphs']]:
        for node in graph['nodes'].values():
            ident = definition_id(node, contents['definitions'])
            if ident in ids:
                if ident != client or graph['kind'] != 'ordinary':
                    raise UpdateRefused('其他逻辑也在使用信号 ' + name)
                yield graph, node


def _extend(section, name, record, definitions, old, new, numbers):
    # signal_records allocates the fixed pins and then four pins per argument.
    # Recover the original order, including earlier, non-contiguous appends.
    ports = sorted(get(v, 8, 0, 0) for d in definitions.values() for k, w, v, _ in fields(d)
                   if k in (100, 101, 102, 103, 106) and w == 2)
    ids = list(definitions)
    before = iter(ports)
    version = get(record, 6, 0)
    if (not version or not ports or not ports[0] or len(set(ports)) != len(ports)
            or signal_records(name, old, ids, lambda: next(before, 0), version) != (definitions, record)):
        raise UpdateRefused('原信号含未识别的编辑，保留原样 ' + name)

    def allocate():
        return ports.pop(0) if ports else numbers.next('port')

    updated, signal = signal_records(name, new, ids, allocate, version)
    section = put(section, 5, replace_message(get(section, 5), 3, record, signal))
    for ident, original in definitions.items():
        wrappers = [item for item in vals(fields(section), 2) if get(item, 1) == original]
        if len(wrappers) != 1:
            raise UpdateRefused('无法唯一识别信号定义 ' + name)
        wrapper = wrappers[0]
        section = replace_message(section, 2, wrapper, put(wrapper, 1, updated[ident]))
    return section


def prepare(raw, parent, baseline, source, changed, replaced, screen, resources):
    from game_read import signal_resources
    from miliastra.native.graph_words import Words

    mappings = inspect_bindings(raw)['scripts']
    if not screen or len(mappings) != 1 or mappings[0]['name'] != screen['mapping']:
        raise UpdateRefused('不能确认每个接收信号的界面都会一起更新')
    old, live = model(parent), model(raw)
    numbers = Numbers.after(live)
    words = Words(live)
    section = unique(container(raw)[1], 10)

    def signatures(folder):
        contract = validate_protocol(read_json(folder / 'job.json')['protocol'])
        return {s['name']: [(f['name'], words.type_token(TYPES[f['type']][0])) for f in wire(s)]
                for s in contract['signals']}

    prior, current = signatures(baseline), signatures(source)
    for name in changed:
        record, definitions = _declaration(live, name)
        if _declaration(old, name) != (record, definitions):
            raise UpdateRefused('原信号已在编辑器中更改 ' + name)
        writers = {(g['id'], g['name']) for g, _ in _senders(live, definitions, name)}
        if (not writers or writers != {(g['id'], g['name']) for g, _ in _senders(old, definitions, name)}
                or any(g not in replaced for _, g in writers)):
            raise UpdateRefused('信号仍有未覆盖的发送逻辑，不能只改一部分 ' + name)
        section = _extend(section, name, record, definitions, prior[name], current[name], numbers)
    result = set_section(raw, 10, section)
    if signal_resources(result, resources) != len(live['signals']):
        raise UpdateRefused('不能完整保留关卡的信号定义')
    return result


def verify(raw, job, changed, trial):
    from miliastra.client.references import check_protocol
    if check_protocol(raw, [], job['protocol'])['native_layout'] != 'passed':
        raise UpdateRefused('写入后信号声明与本版不符')
    contents = model(raw)
    events = [e for row in trial.get('routes', ()) for e in row.get('events', ()) if e['kind'] == 'receive']
    proof = {}
    for name, added in changed.items():
        record, definitions = _declaration(contents, name)
        types = [1, *(get(param, 2, 0) for param in vals(fields(record), 4))]
        nodes = 0
        for graph, node in _senders(contents, definitions, name):
            pins = sorted((slot(pin)[1], get(pin, 4, 0)) for pin in vals(fields(node), 4) if slot(pin)[0] == 3
                          and (get(pin, 3) is not None or vals(fields(pin), 5)))
            if pins != list(enumerate(types)):
                raise UpdateRefused(f"{graph['name']} 没有送出完整的 {name} 消息")
            nodes += 1
        received = [e for e in events if e['name'] == name]
        if not nodes or not received or any(len(e['params']) + 1 != len(types) for e in received):
            raise UpdateRefused('需要一条实际收到完整信号的路线 ' + name)
        proof[name] = {'fields_added': added, 'writers': nodes, 'received': len(received)}
    return proof

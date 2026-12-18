"""The plugin's evidence-bound value port contracts."""
from copy import deepcopy
from functools import lru_cache
from unicodedata import normalize
import re
import json

from authoring_io import PLUGIN, sha
from ayaya_bridge import compiler_nodes


REGISTRY = PLUGIN / 'scripts/node-contracts.json'
# Official names that changed after the bundled node specifications were written.
# 7.2 renamed 模运算 to 余运算 and 7.3 to 取余运算; 7.3 also renamed 激活基础运动器.
OFFICIAL_NAMES = {
    ('server', '模运算'): ('余运算', '取余运算'),
    ('server', '激活基础运动器'): ('激活实体组件上的基础运动器',),
}


@lru_cache(maxsize=1)
def node_contracts():
    raw = REGISTRY.read_bytes()
    data = json.loads(raw.decode('utf-8-sig'))
    if data['schema'] != 1:
        raise ValueError('Unknown supported node contract schema')
    source = {'path': REGISTRY.relative_to(PLUGIN).as_posix(), 'sha256': sha(raw)}
    contracts = {(row['scope'], row['call']): {**row, 'contract': source} for row in data['nodes']}
    if len(contracts) != len(data['nodes']):
        raise ValueError('Node contract scope and call must be unique')
    return contracts


def port_evidence(scope, call):
    from platform_profiles import documents

    contract = node_contracts()[(scope, call)]
    document = documents(contract['platform_version'])[contract['document_id']]
    if document['source_sha256'] != contract['source_sha256'] or document['inherited']:
        raise ValueError(f'{document["source_version"]} {call} port evidence differs from its contract')
    return {
        **{key: document[key] for key in ('id', 'path', 'sha256', 'source_kind', 'official_url',
                                         'source_version', 'source_sha256')},
        'source_section': contract['section'],
        'source_line': contract['source_line'],
        'scope': 'documented_value_ports',
        'usage': contract['usage'],
        'contract': dict(contract['contract']),
        'documented_inputs': [{'name': name, 'type': kind} for name, kind in contract['inputs']],
        'documented_outputs': [{'name': name, 'type': kind} for name, kind in contract['outputs']],
    }


def calibrated_ports(scope, call, directions):
    contract = node_contracts().get((scope, call))
    if contract is None:
        return directions
    return {
        **directions,
        'description': contract['usage'],
        **{
            side: [
                *[pin for pin in directions.get(side, ()) if pin[1] == '流程'],
                *[tuple(pin) for pin in contract[side]],
            ]
            for side in ('inputs', 'outputs')
        },
    }


@lru_cache(maxsize=2)
def _node_index(scope):
    """Parse only bundled node specifications, once per scope and process."""
    records = []
    fields = ('name', 'category', 'semantic_id', 'inputs', 'outputs', 'description', 'aliases', 'dynamic_port_type')
    for folder, call, signature, metadata, path, line, digest in compiler_nodes(scope, include_digest=True):
        meta = calibrated_ports(folder, call, metadata)
        renamed = OFFICIAL_NAMES.get((folder, call), ())
        if renamed:
            existing = meta.get('aliases') or []
            meta = {**meta, 'aliases': [*([existing] if isinstance(existing, str) else existing), *renamed]}
        text = normalize('NFKC', json.dumps(meta, ensure_ascii=False) + ' ' + call).casefold()
        names = tuple(normalize('NFKC', name).casefold() for name in (str(meta.get('name', '')), call))
        aliases = meta.get('aliases') or []
        if isinstance(aliases, str):
            aliases = [aliases]
        labels = (*names, *(normalize('NFKC', alias).casefold() for alias in aliases if isinstance(alias, str)))
        embedded = [label for label in labels if len(label) >= 2 and re.search(r'[\u3400-\u9fff]', label)]
        entry = {
            'scope': folder, 'call': call, 'signature': signature,
            **{key: meta[key] for key in fields if key in meta},
            'implementation': path.relative_to(PLUGIN).as_posix(), 'implementation_line': line,
        }
        records.append((entry, digest, text, names, labels, embedded))
    return records


def _matches(query, scope):
    normalized = normalize('NFKC', query).casefold().strip()
    terms = normalized.split()
    direct, embedded = [], []
    for folder in ('client', 'server') if scope == 'all' else (scope,):
        for entry, digest, text, names, labels, chinese_labels in _node_index(folder):
            if all(term in text for term in terms):
                if normalized in names:
                    rank = 0
                elif normalized and any(label.startswith(normalized) for label in labels):
                    rank = 1
                else:
                    rank = 2
                direct.append((rank, entry, digest))
            else:
                matched = max((name for name in chinese_labels if name in normalized), key=len, default=None)
                if matched:
                    embedded.append((-len(matched), {**entry, 'matched_name': matched}, digest))
    return sorted(direct or embedded, key=lambda row: row[0])


def node_definitions(query='', scope='all'):
    return [deepcopy(entry) for _, entry, _ in _matches(query, scope)]


def catalog(query='', scope='all', limit=20):
    if not isinstance(query, str) or scope not in ('all', 'client', 'server') or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Node query requires a string, all/client/server scope and a limit from 1 to 100')
    matches = _matches(query, scope)
    nodes = []
    for _, entry, digest in matches[:limit]:
        node = deepcopy(entry)
        node.update(source={'source_kind': 'bundled_graph_code_node_spec', 'path': node['implementation'],
                            'line': node['implementation_line'], 'sha256': digest},
                    platform_version=None, platform_applicability='not_checked', editor='not_checked', host='not_checked')
        key = node['scope'], node['call']
        if key in node_contracts():
            node['port_evidence'] = port_evidence(*key)
        nodes.append(node)
    result = {'matches': len(matches), 'nodes': nodes}
    if not nodes:
        result['hint'] = '可换用节点名称中的短词或别名，也可用 scope=all 同时查客户端和服务端。'
    return result

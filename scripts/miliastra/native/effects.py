"""Find placed sources of an effect by walking real GIL flow wires, never by executing graph text."""

from collections import Counter, defaultdict, deque
import math
import re

from authoring_io import sha
from level_inventory import container, fields, vals
from miliastra.native.core import get, model_from_container
from miliastra.native.graph_ir import Constant, Link, SERVER, decode
from miliastra.native.scene import spatial_objects, vector


def _normal(value):
    return re.sub(r'[\W_]', '', str(value).casefold())


def _names(row):
    return [row.get('zh', ''), row.get('en', ''), *row.get('code', {}).get('former', [])]


def _pin(node, side, index):
    pins = node.row.get(side, ())
    return (pins[index][0] if 0 <= index < len(pins) else '') or str(index)


def _inputs(node, nodes):
    """Show just the data dependencies of the condition or the effect, including event ownership."""
    todo = deque([node])
    seen, data, targets = set(), [], set()
    while todo and len(seen) < 32:
        source = todo.popleft()
        if source.id in seen:
            continue
        seen.add(source.id)
        args = {}
        for pin, value in source.inputs.items():
            name = _pin(source, 'in', pin)
            if name in args:
                name += '#' + str(pin)
            if isinstance(value, Constant):
                raw = value.value
                if source.row['id'] == 75 and pin == 0 and type(raw) is int:
                    targets.add(raw)
                if isinstance(raw, (tuple, list)) and len(raw) <= 16 and all(
                        type(x) in (int, float) and math.isfinite(x) for x in raw):
                    args[name] = list(raw)
                elif type(raw) in (int, bool, str) or type(raw) is float and math.isfinite(raw):
                    args[name] = raw if not isinstance(raw, str) or len(raw) <= 256 else {'prefix': raw[:256]}
                else:
                    args[name] = {'omitted': 'complex constant'}
            elif isinstance(value, Link):
                upstream = nodes[value.node]
                args[name] = {'node': upstream.id, 'output': _pin(upstream, 'out', value.output)}
                if upstream.id not in seen:
                    todo.append(upstream)
        data.append({'node': source.id, 'operation': source.row['zh'], 'inputs': args})
    result = {'inputs': data[0]['inputs'], 'dependencies': data[1:]}
    if todo:
        result['truncated_dependencies'] = True
    return result, sorted(targets)


def _paths(nodes, needle, issues, graph_id):
    """One witness per event and matching flow node. A wire path does not prove a branch is taken."""
    def hit(n):
        return needle == str(n.row['id']) or any(needle in _normal(name) for name in _names(n.row))

    if not any(hit(n) for n in nodes.values()):
        return
    for start in nodes.values():
        if start.category != SERVER or not (start.row.get('class') == 'Trigger' or
                                            start.declared and start.flows and not start.row.get('flow_in')):
            continue
        previous = {start.id: None}
        queue = deque([start])
        joins = set()
        matches = []
        while queue:
            n = queue.popleft()
            if hit(n):
                matches.append(n)
            for port, links in n.flows.items():
                for ident, _ in links:
                    if ident in previous:
                        joins.add(ident)
                    else:
                        previous[ident] = (n.id, port)
                        queue.append(nodes[ident])
        for n in matches:
            trail, guards, ident = [n.id], [], n.id
            while previous[ident] is not None:
                ident, port = previous[ident]
                trail.append(ident)
                owner = nodes[ident]
                if len(owner.row.get('flow_out', ())) > 1 or len(owner.flows) > 1:
                    detail, _ = _inputs(owner, nodes)
                    guards.append({'node': ident, 'operation': owner.row['zh'], 'branch': _pin(owner, 'flow_out', port),
                                   'port': port, **detail})
            details, targets = _inputs(n, nodes)
            if any(i in joins for i in trail):
                issues.add((graph_id, 'multiple_flow_paths'))
            if details.get('truncated_dependencies') or any(g.get('truncated_dependencies') for g in guards):
                issues.add((graph_id, 'truncated_dependencies'))
            yield {'event': start.row['zh'], 'event_node': start.id, 'node': n.id, 'node_type': n.row['id'],
                   'operation': n.row['zh'], 'path': trail[::-1], 'conditions': guards[::-1], **details}, targets


def _position(objects, ident):
    obj = objects.get(('entity', ident), {})
    transform = obj.get('transform', {})
    item = {'entity_id': ident, 'key': f'level/entity/{ident}', 'name': obj.get('name')}
    if transform.get('space') == 'world':
        item['position_m'] = transform['position_m']
        item['static'] = obj['static']
        item['part_count'] = len(obj.get('decorations', ()))
        if obj['template']['scope'] == 'project':
            item['template_id'] = obj['template']['id']
    return item


def search_effects(data, query, *, near_m=None, radius_m=None, limit=20):
    """Only direct, placed server mounts can identify an owner. Surface unresolved evidence separately."""
    if not isinstance(query, str) or not (needle := _normal(query)):
        raise ValueError('按效果检索需要操作名、事件名或节点类型')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('每次返回 1 至 100 个结果')
    if near_m is not None:
        near_m = vector(near_m, 'near_m')
    if radius_m is not None and (near_m is None or type(radius_m) not in (int, float)
                                 or not 0 <= radius_m <= 1e38):
        raise ValueError('半径需要提供参考位置和非负有限距离')
    header, root = container(data)
    model = model_from_container(header, root)
    if model['format'] != 'gil':
        raise ValueError('按效果查找现场物件需要关卡文件 .gil')
    spatial = spatial_objects(header, root)
    counts = Counter((e['section'], e['entity_id']) for e in model['entities'])
    graph_counts = Counter(g['id'] for g in model['graphs'])
    placed, templates = defaultdict(set), defaultdict(set)
    issues = set()
    for mount in model['mounts']:
        section, ident, gid = mount['section'], mount['entity_id'], mount['graph_id']
        owners = (placed if section == 5 else templates)[gid]
        if graph_counts[gid] != 1 or counts[section, ident] != 1 or ident in owners:
            issues.add((gid, 'missing_or_ambiguous_mount'))
        owners.add(ident)

    # A scene can also contain player, character and level mounts without a world transform.
    # Do not infer a placed graph just because a related element carries a graph.
    matches, sources = [], set()
    for graph in model['graphs']:
        gid = graph['id']
        if gid not in placed and gid not in templates:
            continue
        try:
            nodes = decode(graph['raw'], model['definitions'])
            if len(nodes) != len(vals(fields(graph['raw']), 3)):
                raise ValueError('duplicate graph nodes')
            if any(n.declared and get(get(n.row['definition'], 4, default=b''), 4) for n in nodes.values()):
                issues.add((gid, 'composite_body_not_traversed'))
            paths = list(_paths(nodes, needle, issues, gid))
        except (ValueError, KeyError, IndexError, TypeError, OverflowError):
            issues.add((gid, 'unread_graph'))
            continue
        if not paths:
            continue
        if templates[gid] and not placed[gid]:
            issues.add((gid, 'template_only'))
        for (kind, ident), obj in spatial.items():
            if (kind == 'entity' and obj['template']['scope'] == 'project'
                    and obj['template']['id'] in templates[gid] and ident not in placed[gid]):
                issues.add((gid, 'unconfirmed_inheritance'))
        for ident in sorted(placed[gid]):
            item = _position(spatial, ident)
            if 'position_m' not in item:
                issues.add((gid, 'no_world_position'))
                if near_m is not None:
                    continue
            elif near_m is not None:
                distance = math.dist(item['position_m'], near_m)
                if radius_m is not None and distance > radius_m:
                    continue
                item['distance_m'] = distance
            sources.add(ident)
            for path, targets in paths:
                matches.append({**item, 'graph_id': gid, 'graph': graph['name'], **path,
                                'referenced_entities': [_position(spatial, ref) for ref in targets]})
    matches.sort(key=lambda r: (r.get('distance_m', 0), r['entity_id'], r['graph_id'], r['node']))
    resolution = ('incomplete' if issues else 'multiple' if len(sources) > 1
                  else 'unique' if sources else 'no_match')
    return {'schema': 2, 'scope': 'effects', 'status': 'passed', 'base_sha256': sha(data),
            'evidence': 'mounted_server_flow_only', 'runtime_checked': False,
            'complete_reference_index': False, 'resolution': resolution,
            'unresolved': [{'graph_id': gid, 'reason': reason} for gid, reason in sorted(issues, key=str)],
            'total_sources': len(sources), 'total_matches': len(matches),
            'truncated': len(matches) > limit, 'matches': matches[:limit]}

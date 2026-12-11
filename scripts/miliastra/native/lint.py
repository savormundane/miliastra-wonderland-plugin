"""Advisory cross-reference checks and editor-limit headroom for native files.

The finding types and the editor limits follow miliastra-search (klee-windtrace,
0BSD, https://github.com/klee-windtrace/miliastra-search). They are re-implemented
on this plugin's native model. Advisories never change the audit status: a
file can be valid and still send a signal that nothing in it listens to.
"""

from typing import Any

from miliastra.native.core import definition_id, get, ref, slot
from level_inventory import fields, vals

# Editor caps as of game 7.1.0, from miliastra-search's LIMITS table.
LIMITS = {'game_version': '7.1.0', 'signals': 99, 'composites': 1000, 'graph_nodes': 3000}
SEND, LISTEN = 'send', 'listen'
# Registry fields of a GIL signal: 1 server send, 2 listen, 7 client send to server.
REGISTRY_ROLES = {1: SEND, 2: LISTEN, 7: SEND}
GENERIC_ROLES = {300000: SEND, 300001: LISTEN}
LARGEST_GRAPHS = 5


def composite_target(n, definitions, composite_ids):
    """The composite graph a node calls, or None."""
    definition = definitions.get(definition_id(n, definitions))
    if definition is None:
        return None
    target = get(get(definition, 4, default=b''), 4)
    gid = ref(target) if target else None
    return gid if gid in composite_ids else None


def signal_roles(m):
    """Map declaration IDs to (signal name, send/listen) from the GIL registry."""
    roles = {}
    for row in m['signals']:
        name = get(row, 3, default=b'').decode('utf-8')
        for key, role in REGISTRY_ROLES.items():
            locator = get(row, key)
            if locator:
                roles[ref(locator)] = (name, role)
    return roles


def selector_name(n):
    """The constant name on an unresolved generic signal node, if it has one."""
    from miliastra.native.model import constant

    meta = next((p for p in vals(fields(n), 4) if slot(p) == (5, 0)), None)
    value = get(meta, 3) if meta is not None else None
    if value is None or vals(fields(meta), 5):
        return None
    try:
        name = constant(value)
    except ValueError:
        return None
    return name if isinstance(name, str) else None


def collect(m) -> dict[str, Any]:
    """Read the facts the advisory rules need from a (resolved) native model."""
    from miliastra.native.graph_variables import read, accesses

    definitions = m['definitions']
    composite_ids = {g['id'] for g in m['composite_graphs']}
    roles = signal_roles(m) if m['format'] == 'gil' else {}
    graphs = []
    signal_uses = []
    for g in m['graphs'] + m['composite_graphs']:
        calls = []
        for ident, n in g['nodes'].items():
            target = composite_target(n, definitions, composite_ids)
            if target is not None:
                calls.append(target)
            if not roles:
                continue
            use = roles.get(definition_id(n, definitions))
            if use is None:
                role = GENERIC_ROLES.get(ref(get(n, 2, default=b'')))
                name = selector_name(n) if role else None
                use = (name, role) if name else None
            if use is not None:
                signal_uses.append(
                    {'signal': use[0], 'role': use[1], 'graph_kind': g['kind'],
                     'graph': g['id'], 'node': ident}
                )
        graphs.append(
            {'kind': g['kind'], 'id': g['id'], 'name': g['name'],
             'nodes': len(g['nodes']), 'calls': calls}
        )
    declarations = [
        {k: r[k] for k in ('graph_kind', 'graph', 'name')} for r in read(m)
    ]
    variable_accesses = [
        {k: a[k] for k in ('graph_kind', 'graph', 'node', 'operation', 'name', 'name_kind', 'resolution')}
        for a in accesses(m, type_at=lambda *args: None)
    ]
    signals = [get(row, 3, default=b'').decode('utf-8') for row in m['signals']]
    return {
        'format': m['format'],
        'graphs': graphs,
        'signals': signals if m['format'] == 'gil' else None,
        'signal_uses': signal_uses,
        'graph_variables': declarations,
        'graph_variable_accesses': variable_accesses,
    }


def call_graph(graphs):
    """Callee lists, the composites on call cycles and every graph's effective size."""
    by_key = {(g['kind'], g['id']): g for g in graphs}
    composites = {g['id']: g for g in graphs if g['kind'] == 'composite'}
    on_cycle = set()
    sizes = {}

    def visit(g, stack):
        key = (g['kind'], g['id'])
        if key in stack:
            on_cycle.update(k[1] for k in stack[stack.index(key):] if k[0] == 'composite')
            return 0
        if key in sizes:
            return sizes[key]
        stack.append(key)
        total = g['nodes'] + sum(visit(composites[c], stack) for c in g['calls'])
        stack.pop()
        sizes[key] = total
        return total

    for g in graphs:
        visit(g, [])
    reached = {}

    def reach(g, seen):
        # Composites reachable through calls, each once; used to share accesses.
        for c in g['calls']:
            if c not in seen:
                seen.add(c)
                reach(composites[c], seen)
        return seen

    for key, g in by_key.items():
        reached[key] = reach(g, set())
    return sizes, on_cycle, reached


def where(item):
    return {k: item[k] for k in ('graph_kind', 'graph', 'node')}


def findings(facts) -> dict[str, Any]:
    """Advisories and limit headroom from collected facts. Pure, for tests."""
    advisories = []
    graphs = facts['graphs']
    sizes, on_cycle, reached = call_graph(graphs)
    full_level = facts['format'] == 'gil'

    # Graph variables: ordinary graphs only. A composite body's accesses count
    # as uses for every graph that calls it, so they never raise findings alone.
    access_by_graph = {}
    for a in facts['graph_variable_accesses']:
        access_by_graph.setdefault((a['graph_kind'], a['graph']), []).append(a)
    declared = {}
    for d in facts['graph_variables']:
        declared.setdefault((d['graph_kind'], d['graph']), set()).add(d['name'])
    for g in graphs:
        if g['kind'] != 'ordinary':
            continue
        key = (g['kind'], g['id'])
        own = access_by_graph.get(key, [])
        shared = [a for c in sorted(reached[key]) for a in access_by_graph.get(('composite', c), [])]
        used = {a['name'] for a in own + shared if a['name_kind'] == 'literal'}
        dynamic = any(a['name_kind'] == 'dynamic' for a in own + shared)
        for name in sorted(declared.get(key, set()) - used):
            item = {'level': 'info', 'type': 'declared-but-unused', 'graph_kind': g['kind'],
                    'graph': g['id'], 'graph_variable': name}
            if dynamic:
                item['note'] = 'graph has dynamic-name accesses; the variable may still be used'
            advisories.append(item)
        undeclared = {}
        for a in own:
            if a['name_kind'] == 'literal' and a['resolution'] in ('undeclared_write', 'default_if_absent'):
                undeclared.setdefault(a['name'], []).append(where(a))
        for name, nodes in sorted(undeclared.items()):
            advisories.append({'level': 'warn', 'type': 'used-but-undeclared', 'graph_kind': g['kind'],
                               'graph': g['id'], 'graph_variable': name, 'nodes': nodes})

    # Signals and composite callers need the whole level; a GIA is one package.
    if full_level:
        uses = {}
        for u in facts['signal_uses']:
            uses.setdefault(u['signal'], {SEND: [], LISTEN: []})[u['role']].append(where(u))
        for name in sorted(set(facts['signals']) | set(uses)):
            sent, heard = (uses.get(name, {}).get(r, []) for r in (SEND, LISTEN))
            if sent and not heard:
                advisories.append({'level': 'warn', 'type': 'signal-sent-never-listened',
                                   'signal': name, 'senders': sent})
            elif heard and not sent:
                advisories.append({'level': 'info', 'type': 'signal-listened-never-sent',
                                   'signal': name, 'listeners': heard})
            elif not sent and not heard:
                advisories.append({'level': 'info', 'type': 'signal-never-used', 'signal': name})
        called = {c for g in graphs for c in g['calls']}
        for g in graphs:
            if g['kind'] == 'composite' and g['id'] not in called:
                advisories.append({'level': 'info', 'type': 'composite-never-called',
                                   'graph_kind': g['kind'], 'graph': g['id'], 'name': g['name']})
    if on_cycle:
        advisories.append({'level': 'warn', 'type': 'composite-circular-call',
                           'composites': sorted(on_cycle),
                           'note': 'effective node counts of graphs on the cycle may be incomplete'})

    ordinary = [g for g in graphs if g['kind'] == 'ordinary']
    for g in ordinary:
        size = sizes[(g['kind'], g['id'])]
        if size > LIMITS['graph_nodes']:
            advisories.append({'level': 'warn', 'type': 'graph-node-count-exceeded',
                               'graph_kind': g['kind'], 'graph': g['id'], 'name': g['name'],
                               'effective_nodes': size, 'max': LIMITS['graph_nodes']})
    largest = sorted(ordinary, key=lambda g: (-sizes[(g['kind'], g['id'])], g['id']))[:LARGEST_GRAPHS]
    limits = {
        'game_version': LIMITS['game_version'],
        'graph_nodes': {
            'max': LIMITS['graph_nodes'],
            'largest': [{'graph': g['id'], 'name': g['name'], 'own_nodes': g['nodes'],
                         'effective_nodes': sizes[(g['kind'], g['id'])]} for g in largest],
        },
    }
    if full_level:
        used = {'signals': len(set(facts['signals'])),
                'composites': sum(1 for g in graphs if g['kind'] == 'composite')}
        for kind, count in used.items():
            limits[kind] = {'used': count, 'max': LIMITS[kind]}
            if count > LIMITS[kind]:
                advisories.append({'level': 'warn', 'type': kind[:-1] + '-count-exceeded',
                                   'used': count, 'max': LIMITS[kind]})
    order = {'warn': 0, 'info': 1}
    advisories.sort(key=lambda a: order[a['level']])
    return {'advisories': advisories, 'limits': limits}


def advise(m) -> dict[str, Any]:
    """Advisories for a model that audit_model has already resolved."""
    return findings(collect(m))

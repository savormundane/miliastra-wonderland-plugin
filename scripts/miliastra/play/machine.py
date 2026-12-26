"""Runs node graphs as they are stored in a level.

A graph is read once into a Plan of Sites, the nodes with what feeds them and what follows them. Flows run depth first in
the order of their links. Values are worked out again for every node that acts. What a node gave out stays until it runs
again, so a value taken from another flow is the one of the last time. A node that fails is noted and skipped.
"""
from collections import Counter

from miliastra.native.graph_file import load, read_variable
from miliastra.native.graph_frame import ENTRY, EXIT, INPUTS, OUTPUT, role
from miliastra.native.graph_ir import Constant
from miliastra.native.graph_words import COMPOSITE, LISTEN, MODIFY, PACK, SEND, SEND_SCRIPT, UNPACK
from level_inventory import fields, vals
from miliastra.play.values import Fault, typed, zero

LOOP_LOAD = 20               # one round of a loop costs the server about as much as twenty nodes
BRAIN = 200126               # 按顺序唯一执行, where the graph of a creature begins
MOST_AT_ONCE = 60000         # nodes one event may run here before it is called endless
VALUE, ACT, FLOW, EVENT = 'value', 'act', 'flow', 'event'
NODES = {}                   # node number -> (what it is, function)


class Break(Exception):
    pass


class Endless(Exception):
    pass


class Site:
    """One node of one graph."""
    __slots__ = ('graph', 'id', 'number', 'name', 'does', 'fn', 'args', 'flows', 'outs', 'single', 'runs', 'node', 'taken', 'seen')

    def __init__(self, graph, node):
        self.graph, self.id, self.node, self.number, self.name = graph, node.id, node, node.row['id'], node.row['zh']
        self.does = self.fn = None
        self.args, self.flows, self.outs = [], {}, [node.pin_type('out', k) for k in range(len(node.row.get('out', ())))]
        self.single, self.runs = len(self.outs) == 1, 0
        self.taken, self.seen = set(), None      # the ways a branch went, and the numbers a comparison was given


class Plan:
    """One graph."""

    def __init__(self, record, words):
        self.id, self.used = record['id'], False        # whether anything in a play ever had this graph
        nodes, self.composite = load(record, words)
        self.name = words.rows[self.composite]['zh'] if self.composite is not None else record['name'] or str(record['id'])
        self.variables = {v.name: (v.type, v.value) for v in (read_variable(raw, words) for raw in vals(fields(record['raw']), 6) if raw)}
        self.sites = {ident: Site(self, node) for ident, node in nodes.items()}
        self.server = not any(site.node.row.get('side') == 'client' for site in self.sites.values())
        self.events, self.signals, self.entries, self.outputs, self.unknown = {}, {}, {}, {}, set()
        for site in self.sites.values():
            self._wire(site, words)

    def _wire(self, site, words):
        node = site.node
        count = len(node.row.get('in', ()))
        for k in range(count):
            given, token = node.inputs.get(k), node.pin_type('in', k)
            if given is None:
                site.args.append((None, zero(token, words)))
            elif isinstance(given, Constant):
                site.args.append((None, typed(token, given.value, words)))
            else:
                site.args.append((self.sites[given.node], given.output))
        if site.name in ('拼装列表', '拼装字典'):     # the first pin counts the pins that follow; a new node has one row
            if 0 not in node.inputs:
                site.args[0] = None, 1 if site.name == '拼装列表' else 2
            if site.args[0][0] is None:
                del site.args[1 + (site.args[0][1] or 0):]
        site.flows = {k: [(self.sites[target], entry) for target, entry in targets] for k, targets in node.flows.items()}
        part = role(node.row)
        if part == ENTRY:
            self.entries[node.row['id'][2]] = site
        elif part == OUTPUT:
            self.outputs[node.row['id'][2]] = site
        elif part in (EXIT, INPUTS):
            site.does = part
        elif node.declared:
            kind = words.declaration_kind(site.number)
            site.does, site.fn = kind, words.subject(site.number)
            if kind == LISTEN:
                self.signals.setdefault(site.fn, []).append(site)
        elif site.number == 300001:
            self.signals.setdefault(site.args[0][1] if site.args else '', []).append(site)
            site.does = EVENT
        elif site.number in NODES:
            site.does, site.fn = NODES[site.number]
        elif node.row['class'].startswith('T'):
            site.does = EVENT
        else:
            self.unknown.add(site.name)
        if site.does == EVENT:
            self.events.setdefault(site.number, []).append(site)

    def flow_sites(self):
        """The nodes a flow can reach from an event: those that matter for whether the graph was tried."""
        found, open_ = {}, [s for s in self.sites.values() if s.does in (EVENT, LISTEN) or s.number == BRAIN] + list(self.entries.values())
        while open_:
            site = open_.pop()
            for targets in site.flows.values():
                for target, _ in targets:
                    if target.id not in found:
                        found[target.id] = target
                        open_.append(target)
        return [s for s in found.values() if role(s.node.row) is None]


class Frame:
    """What one running copy of a graph remembers. A composite has a frame of its own inside its caller's."""
    __slots__ = ('plan', 'inst', 'out', 'kids', 'parent', 'call', 'locals', 'loops')

    def __init__(self, plan, inst, parent=None, call=None):
        self.plan, self.inst, self.parent, self.call = plan, inst, parent, call
        self.out, self.kids, self.locals, self.loops = {}, {}, {}, set()


class Instance:
    """A graph on an entity."""
    __slots__ = ('plan', 'unit', 'variables', 'frame', 'source', 'alive', 'context')

    def __init__(self, plan, unit, words, context=None):
        self.plan, self.unit, self.source, self.alive, self.context = plan, unit, None, True, context
        plan.used = True
        self.variables = {name: typed(token, value, words) for name, (token, value) in plan.variables.items()}
        self.frame = Frame(plan, self)


def read_plans(contents, words):
    """Every graph of a level by its number, the composites by theirs, and those that cannot be read with the reason."""
    plans, composites, unread = {}, {}, {}
    for record in contents['graphs'] + contents['composite_graphs']:
        try:
            plan = Plan(record, words)
        except (ValueError, KeyError) as exc:
            unread[record['name'] or record['id']] = str(exc)
            continue
        (plans if plan.composite is None else composites)[record['id'] if plan.composite is None else plan.composite] = plan
    return plans, composites, unread


class Machine:
    def __init__(self, book, world, ran=None):
        self.words, self.world, self.plans, self.composites, self.unread = book.words, world, book.plans, book.composites, book.unread
        self.ran, self.news = ran if ran is not None else set(), []      # nodes that ever ran, and those that did for the first time
        self.serial = self.turn = self.count = 0
        self.fresh, self.load, self.failures, self.longest = {}, Counter(), {}, {}

    # ---- values ----

    def value(self, f, site, index):
        does = site.does
        if does == VALUE:
            key = f, site
            held = self.fresh.get(key)
            if held is None or held[0] != self.turn:
                turn = self.turn
                self.count += 1
                site.runs += 1
                try:
                    found = site.fn(self.world, f, site, *[self.value(f, s, v) if s is not None else (v if v.__class__ not in (list, dict) else v.copy()) for s, v in site.args])
                    if site.single:
                        found = (found,)
                except Fault as exc:
                    self.fail(site, str(exc))
                    found = [zero(token, self.words) for token in site.outs]
                except RecursionError:
                    raise
                except Exception as exc:
                    self.fail(site, f'{type(exc).__name__}: {exc}', exc)
                    found = [zero(token, self.words) for token in site.outs]
                held = self.fresh[key] = (turn, found)
            return held[1][index]
        if does == INPUTS:
            source, given = f.call.args[index]
            return self.value(f.parent, source, given) if source is not None else (given.copy() if given.__class__ in (list, dict) else given)
        if does == COMPOSITE:
            plan = self.composites.get(site.number)
            end = plan.outputs.get(index) if plan else None
            if end is None:
                return zero(site.outs[index], self.words)
            source, given = end.args[0]
            return self.value(self.kid(f, site, plan), source, given) if source is not None else given
        if does == PACK:
            return {name: self.pull(f, site, k) for k, (name, *_) in enumerate(site.node.row['in'])}
        if does == UNPACK:
            held = self.pull(f, site, 0)
            name = site.node.row['out'][index][0]
            return held[name] if isinstance(held, dict) and name in held else zero(site.outs[index], self.words)
        held = f.out.get(site.id)
        return held[index] if held is not None and index < len(held) else zero(site.outs[index], self.words)

    def pull(self, f, site, k):
        source, given = site.args[k]
        return self.value(f, source, given) if source is not None else (given.copy() if given.__class__ in (list, dict) else given)

    def kid(self, f, site, plan):
        kid = f.kids.get(site.id)
        if kid is None:
            kid = f.kids[site.id] = Frame(plan, f.inst, f, site)
        return kid

    # ---- flows ----

    def start(self, inst, site, outs, source=None):
        """Run what follows an event of a graph."""
        inst.source, inst.frame.out[site.id] = source, outs
        self.serial += 1
        site.runs += 1
        self._bounded(inst, lambda: self.run([(inst.frame, target, entry) for target, entry in reversed(site.flows.get(0, ()))]))

    def _bounded(self, inst, work):
        self.count, self.fresh = 1, {}
        try:
            work()
        except Endless:
            self.world.problem('endless_loop', inst.plan, f'一次触发运行了 {MOST_AT_ONCE} 多个节点还没停')
        except Break:
            pass
        except RecursionError:
            self.world.problem('endless_loop', inst.plan, '节点互相取值，停不下来')
        if inst.plan.server:
            self.world.loads(inst.plan, self.count)

    def run(self, stack):
        while stack:
            f, site, entry = stack.pop()
            self.turn += 1
            self.count += 1
            if self.count > MOST_AT_ONCE:
                raise Endless
            if not site.runs:
                self._first(site)
            site.runs += 1
            does, branch = site.does, 0
            if does == ACT:
                try:
                    found = site.fn(self.world, f, site, *[self.value(f, s, v) if s is not None else (v if v.__class__ not in (list, dict) else v.copy()) for s, v in site.args])
                    if found is not None:
                        f.out[site.id] = found
                except Fault as exc:
                    self.fail(site, str(exc))
                    f.out[site.id] = [zero(token, self.words) for token in site.outs]
                except (Break, Endless, RecursionError):
                    raise
                except Exception as exc:
                    self.fail(site, f'{type(exc).__name__}: {exc}', exc)
                    f.out[site.id] = [zero(token, self.words) for token in site.outs]
            elif does == FLOW:
                try:
                    branch = site.fn(self, f, site, entry)
                except Fault as exc:
                    self.fail(site, str(exc))
                    branch = None
            elif does == EXIT:
                f, site, branch = f.parent, f.call, site.number[2]
            elif does == COMPOSITE:
                plan = self.composites.get(site.number)
                start = plan.entries.get(entry) if plan else None
                if start is not None:
                    f, site = self.kid(f, site, plan), start
                else:
                    branch = None
            elif does == SEND:
                self.world.signal(site.fn, f.inst.unit, [self.pull(f, site, k) for k in range(len(site.args))])
            elif does == SEND_SCRIPT:
                self.world.to_script(site.fn, self.pull(f, site, 0), [self.pull(f, site, k) for k in range(1, len(site.args))])
            elif does == MODIFY:
                held = self.pull(f, site, 0)
                for k in range(1, len(site.args) - 1, 2):
                    if isinstance(held, dict) and self.pull(f, site, k + 1):
                        held[site.node.row['in'][k][0]] = self.pull(f, site, k)
            if branch is not None:
                if len(site.flows) > 1 or does == FLOW:
                    if branch not in site.taken:
                        site.taken.add(branch)
                        self._first(site, branch)
                targets = site.flows.get(branch)
                if targets:
                    for target, entry in reversed(targets):
                        stack.append((f, target, entry))

    def _first(self, site, branch=None):
        key = site.graph.id, site.id, branch
        if key not in self.ran:
            self.ran.add(key)
            self.news.append(key)

    def body(self, f, site, branch=0):
        """One round of a loop. False when the loop is to stop."""
        self.count += LOOP_LOAD
        try:
            self.run([(f, target, entry) for target, entry in reversed(site.flows.get(branch, ()))])
        except Break as stop:
            if stop.args != (f, site):
                raise
            return False
        return True

    def fail(self, site, why, exc=None):
        row = self.failures.setdefault((site, why), [0, round(self.world.now, 2)])
        row[0] += 1
        if exc is not None and self.world.strict:
            raise exc


# ---- the table of nodes ----

def rows(side):
    from node_table import nodes

    return [row for row in nodes().values() if row['side'] == side]


def _table(does):
    def named(*names, side=('server', 'client'), ids=()):
        def keep(fn):
            wanted, found = set(names), set()
            for one in (side,) if isinstance(side, str) else side:
                for row in rows(one):
                    if row['zh'] in wanted or row['id'] in ids:
                        NODES[row['id']] = does, fn
                        found.add(row['zh'])
            missing = wanted - found
            if missing:
                raise ValueError('节点表里没有 ' + '、'.join(sorted(missing)))
            return fn
        return keep
    return named


value, act, flow = _table(VALUE), _table(ACT), _table(FLOW)

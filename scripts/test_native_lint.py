"""Advisory cross-reference checks and editor-limit headroom of native_audit."""

from pathlib import Path
import unittest
from unittest.mock import patch

from level_authoring import integer, msg, pack, text
from level_inventory import fields
from miliastra.native import core
from miliastra.native.lint import LIMITS, collect, findings

ROOT = Path(__file__).resolve().parents[1]
from editor_levels import editor_level

SAMPLE = ROOT / 'samples/creator-demos/gil/entrance.gil'
SEND_DEF, LISTEN_DEF, COMPOSITE_DEF = 0x40000001, 0x40000002, 0x40000003
COMPOSITE = 0x60000001


def string(value):
    return integer(1, 5) + msg(105, text(1, value))


def pin(kind, index, value=None, connected=False):
    body = msg(1, integer(1, kind) + (integer(2, index) if index else b''))
    if value is not None:
        body += msg(3, value)
    if connected:
        body += msg(5, integer(1, 99))
    return msg(4, body)


def node(generic, *pins):
    return msg(2, integer(5, generic)) + b''.join(pins)


def variable_node(operation, name=None, connected=False):
    generic = 323 if operation == 'write' else 337
    value = string(name) if name is not None else None
    return node(generic, pin(3, 0, value, connected))


def graph(kind, ident, name, nodes, variables=()):
    raw = b''.join(msg(6, text(2, v) + integer(3, 6)) for v in variables)
    return {'raw': raw, 'kind': kind, 'id': ident, 'name': name, 'nodes': dict(enumerate(nodes, 1))}


def level(graphs, composites=(), signals=(), fmt='gil'):
    return {
        'format': fmt, 'graphs': list(graphs), 'composite_graphs': list(composites),
        'definitions': {
            SEND_DEF: b'', LISTEN_DEF: b'',
            COMPOSITE_DEF: msg(4, msg(4, integer(5, COMPOSITE))),
        },
        'signals': [text(3, s) + msg(1, integer(5, SEND_DEF)) + msg(2, integer(5, LISTEN_DEF))
                    if s == 'Start' else text(3, s) for s in signals],
    }


def types(report):
    return sorted(a['type'] for a in report['advisories'])


def graph_record(ident, nodes, *, composite=False):
    locator = integer(3, 21002 if composite else 21001) + integer(5, ident)
    body = msg(1, locator) + text(2, f'G{ident}')
    body += b''.join(msg(3, integer(1, i) + n) for i, n in enumerate(nodes, 1))
    return msg(4 if composite else 1, msg(1, body))


def composite_level(ordinary, composites):
    """Encode ordinary graphs, composite bodies and declarations in GIL section 10."""
    def calls(ids):
        return [node(COMPOSITE_DEF + i) for i in ids]

    section = [graph_record(i, calls(ids)) for i, ids in ordinary.items()]
    for i, ids in composites.items():
        shell = integer(5, COMPOSITE_DEF + i)
        target = integer(3, 21002) + integer(5, COMPOSITE + i)
        signature = msg(1, shell) + msg(2, shell) + msg(4, target)
        definition = msg(4, signature) + msg(107, integer(1, 1000))
        section.append(msg(2, msg(1, definition)))
        section.append(graph_record(COMPOSITE + i, calls(ids), composite=True))
    return pack(msg(10, b''.join(section)))


def signal_level(*, legacy, send, row=None):
    model = core.model(editor_level('signals').read_bytes())
    if row is None:
        # The first signal of the saved level whose parameters need no structure, which this level leaves out.
        for row in model['signals']:
            if not core.audit(signal_level(legacy=False, send=True, row=row)[0])['issues']:
                break
    used = set()
    for key, wire, value, _ in fields(row):          # every definition the registry row points at
        try:
            used.add(core.ref(value))
        except (ValueError, TypeError, KeyError, IndexError):
            pass
    declarations = b''.join(msg(2, msg(1, d)) for ident, d in model['definitions'].items() if ident in used)
    uses = b''
    for role in ((7, 2) if send else (2,)):
        ident = core.ref(core.get(row, role))
        version = core.get(core.get(model['definitions'][ident], 4), 5, 0, 0)
        uses += graph_record(role, [node(ident) + integer(9, version)])
    registered = b''.join(raw for key, _, _, raw in fields(row) if key != 7 or not legacy)
    registry = msg(3, registered)
    return pack(msg(10, declarations + msg(5, registry) + uses)), core.get(row, 3).decode('utf-8')


class FactTests(unittest.TestCase):
    def test_signals_are_matched_by_name_across_graphs(self):
        m = level(
            [graph('ordinary', 1, 'Main', [node(SEND_DEF), node(300000, pin(5, 0, string('Orphan')))]),
             graph('ordinary', 2, 'Other', [node(300001, pin(5, 0, string('Heard')))])],
            signals=['Start', 'Orphan', 'Heard', 'Idle'],
        )
        report = findings(collect(m))
        by_signal = {a['signal']: a for a in report['advisories'] if 'signal' in a}
        self.assertEqual(by_signal['Start']['type'], 'signal-sent-never-listened')
        self.assertEqual(by_signal['Start']['senders'], [{'graph_kind': 'ordinary', 'graph': 1, 'node': 1}])
        self.assertEqual(by_signal['Orphan']['type'], 'signal-sent-never-listened')
        self.assertEqual(by_signal['Heard']['type'], 'signal-listened-never-sent')
        self.assertEqual(by_signal['Idle']['type'], 'signal-never-used')
        self.assertEqual(report['limits']['signals'], {'used': 4, 'max': 99})
        self.assertEqual(report['advisories'][0]['level'], 'warn')  # warnings come first

    def test_matched_signal_raises_nothing(self):
        m = level([graph('ordinary', 1, 'Main', [node(SEND_DEF), node(LISTEN_DEF)])], signals=['Start'])
        self.assertEqual(findings(collect(m))['advisories'], [])

    def test_graph_variables_count_uses_inside_called_composites(self):
        body = graph('composite', COMPOSITE, 'Helper', [variable_node('read', 'Shared')])
        main = graph('ordinary', 1, 'Main',
                     [node(COMPOSITE_DEF), variable_node('write', 'Score'), variable_node('read', 'Missing')],
                     variables=['Score', 'Shared', 'Unused'])
        report = findings(collect(level([main], [body])))
        self.assertEqual(types(report), ['declared-but-unused', 'used-but-undeclared'])
        unused, undeclared = (next(a for a in report['advisories'] if a['type'] == t)
                              for t in ('declared-but-unused', 'used-but-undeclared'))
        self.assertEqual(unused['graph_variable'], 'Unused')
        self.assertNotIn('note', unused)
        self.assertEqual(undeclared['graph_variable'], 'Missing')
        self.assertEqual(undeclared['nodes'], [{'graph_kind': 'ordinary', 'graph': 1, 'node': 3}])

    def test_dynamic_access_marks_unused_variables_as_uncertain(self):
        main = graph('ordinary', 1, 'Main', [variable_node('read', connected=True)], variables=['Maybe'])
        (item,) = findings(collect(level([main])))['advisories']
        self.assertEqual(item['type'], 'declared-but-unused')
        self.assertIn('dynamic', item['note'])

    def test_composite_calls_feed_effective_node_count(self):
        body = graph('composite', COMPOSITE, 'Helper', [variable_node('read', 'X')] * 4)
        main = graph('ordinary', 1, 'Main', [node(COMPOSITE_DEF)] * 3, variables=['X'])
        report = findings(collect(level([main], [body])))
        self.assertEqual(report['limits']['graph_nodes']['largest'],
                         [{'graph': 1, 'name': 'Main', 'own_nodes': 3, 'effective_nodes': 15}])
        self.assertEqual(report['limits']['composites'], {'used': 1, 'max': 1000})
        self.assertEqual(report['advisories'], [])

    def test_uncalled_composite_is_reported_only_for_a_level(self):
        body = graph('composite', COMPOSITE, 'Helper', [])
        self.assertEqual(types(findings(collect(level([], [body])))), ['composite-never-called'])
        self.assertEqual(types(findings(collect(level([], [body], fmt='gia')))), [])


class RuleTests(unittest.TestCase):
    def facts(self, graphs, fmt='gil', signals=()):
        return {'format': fmt, 'graphs': graphs, 'signals': list(signals), 'signal_uses': [],
                'graph_variables': [], 'graph_variable_accesses': []}

    def test_circular_composite_calls_are_reported_without_recursing_forever(self):
        graphs = [
            {'kind': 'ordinary', 'id': 1, 'name': 'Main', 'nodes': 2, 'calls': [10]},
            {'kind': 'composite', 'id': 10, 'name': 'A', 'nodes': 1, 'calls': [11]},
            {'kind': 'composite', 'id': 11, 'name': 'B', 'nodes': 1, 'calls': [10]},
        ]
        for fmt in ('gil', 'gia'):
            report = findings(self.facts(graphs, fmt))
            (cycle,) = [a for a in report['advisories'] if a['type'] == 'composite-circular-call']
            self.assertEqual(cycle['composites'], [10, 11])
            self.assertEqual(report['limits']['graph_nodes']['largest'], [])
            (unknown,) = report['limits']['graph_nodes']['undetermined']
            self.assertEqual(unknown['graph'], 1)
            self.assertIsNone(unknown['effective_nodes'])
            self.assertEqual(unknown['reason'], 'composite-circular-call')

    def test_callers_of_a_cycle_do_not_get_order_dependent_limit_warnings(self):
        callers = [
            {'kind': 'ordinary', 'id': 1, 'name': 'Main', 'nodes': 1, 'calls': [10]},
            {'kind': 'ordinary', 'id': 2, 'name': 'Other', 'nodes': 1, 'calls': [11]},
        ]
        bodies = [
            {'kind': 'composite', 'id': 10, 'name': 'A', 'nodes': 2500, 'calls': [11]},
            {'kind': 'composite', 'id': 11, 'name': 'B', 'nodes': 600, 'calls': [10]},
        ]
        report = findings(self.facts(callers + bodies))
        self.assertEqual(report, findings(self.facts(callers[::-1] + bodies)))
        self.assertEqual(types(report), ['composite-circular-call'])
        self.assertEqual([g['graph'] for g in report['limits']['graph_nodes']['undetermined']], [1, 2])

    def test_limits_are_reported_and_exceeded(self):
        big = LIMITS['graph_nodes'] + 1
        graphs = [{'kind': 'ordinary', 'id': i, 'name': f'G{i}', 'nodes': big if i == 3 else i, 'calls': []}
                  for i in range(1, 8)]
        report = findings(self.facts(graphs, signals=[f's{i}' for i in range(LIMITS['signals'] + 1)]))
        largest = report['limits']['graph_nodes']['largest']
        self.assertEqual([g['graph'] for g in largest], [3, 7, 6, 5, 4])
        exceeded = [a for a in report['advisories'] if a['level'] == 'warn']
        self.assertEqual({a['type'] for a in exceeded}, {'graph-node-count-exceeded', 'signal-count-exceeded'})
        self.assertEqual(next(a for a in exceeded if a['type'] == 'graph-node-count-exceeded')['graph'], 3)

    def test_package_has_no_level_wide_limits(self):
        report = findings(self.facts([], fmt='gia'))
        self.assertEqual(set(report['limits']), {'game_version', 'graph_nodes'})


class AuditTests(unittest.TestCase):
    def test_deep_chain_audit_counts_calls_without_recursing(self):
        length = 601
        chain = {i: [i + 1] for i in range(length - 1)}
        chain[length - 1] = []
        report = core.audit(composite_level({1: [0, 0]}, chain))
        self.assertEqual(report['status'], 'passed', report['issues'][:2])
        self.assertEqual(report['advisories'], [])
        self.assertEqual(report['limits']['graph_nodes']['largest'][0]['effective_nodes'], length * 2)

    def test_overlapping_cycles_preserve_independent_counts(self):
        for first in ([11, 12], [12, 11]):
            data = composite_level({1: [9], 2: [30], 3: [20]}, {
                9: [10], 10: first, 11: [10], 12: [11], 20: [20], 30: [],
            })
            report = core.audit(data)
            self.assertEqual(report['status'], 'passed', report['issues'][:2])
            (cycle,) = report['advisories']
            self.assertEqual(cycle['composites'], [COMPOSITE + i for i in (10, 11, 12, 20)])
            limits = report['limits']['graph_nodes']
            self.assertEqual([g['graph'] for g in limits['undetermined']], [1, 3])
            self.assertEqual(limits['largest'], [
                {'graph': 2, 'name': 'G2', 'own_nodes': 1, 'effective_nodes': 1},
            ])

    def test_client_sender_is_counted_with_or_without_a_registry_locator(self):
        for legacy in (False, True):
            for send in (False, True):
                with self.subTest(legacy=legacy, send=send):
                    data, name = signal_level(legacy=legacy, send=send)
                    report = core.audit(data)
                    self.assertEqual(report['status'], 'passed', report['issues'][:2])
                    actual = [a['type'] for a in report['advisories'] if a.get('signal') == name]
                    self.assertEqual(actual, [] if send else ['signal-listened-never-sent'])

    def test_advisory_recursion_error_preserves_primary_audit(self):
        data = SAMPLE.read_bytes()
        with patch('miliastra.native.lint.advise', side_effect=RecursionError('advisory')):
            report = core.audit(data)
        self.assertIn('RecursionError', report.pop('advisory_error'))
        self.assertEqual(report.pop('advisories'), [])
        self.assertEqual(report, core.audit_model(core.model(data), report['sha256']))

    def test_advisories_sit_beside_an_unchanged_audit(self):
        data = SAMPLE.read_bytes()
        report = core.audit(data)
        baseline = core.audit_model(core.model(data), report['sha256'])
        self.assertEqual({k: report[k] for k in baseline}, baseline)
        self.assertEqual(report['advisories'], [])
        self.assertEqual(report['limits']['game_version'], LIMITS['game_version'])


if __name__ == '__main__':
    unittest.main()


class RawLayoutTests(unittest.TestCase):
    def test_raw_layout_reads_what_the_main_parser_rejects(self):
        from level_inventory import container, raw_layout

        data = editor_level('signals').read_bytes()
        good = raw_layout(data)
        self.assertEqual(good['status'], 'passed')
        self.assertEqual(len(good['fields']), len(container(data)[1]))
        broken = data[:-4] + b'\0\0\0\0'
        with self.assertRaisesRegex(ValueError, 'Unsupported framing'):
            container(broken)
        report = raw_layout(broken)
        self.assertEqual((report['status'], report['trailer_marker_ok']), ('failed', False))
        self.assertEqual(report['fields'], good['fields'])
        self.assertEqual(raw_layout(data[:10])['reason'], 'Container too short')

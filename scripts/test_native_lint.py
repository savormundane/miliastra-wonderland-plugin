"""Advisory cross-reference checks and editor-limit headroom of native_audit."""

from pathlib import Path
import unittest

from level_authoring import integer, msg, text
from miliastra.native import core
from miliastra.native.lint import LIMITS, collect, findings

SAMPLE = Path(__file__).resolve().parents[1] / 'samples/creator-demos/gil/entrance.gil'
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
            self.assertEqual(report['limits']['graph_nodes']['largest'][0]['effective_nodes'], 4)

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
    def test_advisories_sit_beside_an_unchanged_audit(self):
        data = SAMPLE.read_bytes()
        report = core.audit(data)
        baseline = core.audit_model(core.model(data), report['sha256'])
        self.assertEqual({k: report[k] for k in baseline}, baseline)
        self.assertEqual(report['advisories'], [])
        self.assertEqual(report['limits']['game_version'], LIMITS['game_version'])


if __name__ == '__main__':
    unittest.main()

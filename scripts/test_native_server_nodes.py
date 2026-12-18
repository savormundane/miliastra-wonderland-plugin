"""Server nodes added on top of the bundled catalogue (scripts/native-server-nodes.json)."""

import json
import unittest

from authoring_io import PLUGIN
from ayaya_bridge import native_node_catalogue
from level_authoring import integer, msg, text
from miliastra.native import core, ports


def locator(ident):
    return integer(1, 10001) + integer(2, 20000) + integer(3, 22000) + integer(5, ident)


def edge(source, kind):
    return msg(5, integer(1, source) + msg(2, integer(1, kind)) + msg(3, integer(1, kind)))


def pin(kind, index, vtype=None, value=None, link=b''):
    slot = integer(1, kind) + (integer(2, index) if index else b'')
    body = msg(1, slot) + msg(2, slot)
    if value is not None:
        body += msg(3, value)
    if vtype is not None:
        body += integer(4, vtype)
    return msg(4, body + link)


def node(ident, generic, *pins):
    return integer(1, ident) + msg(2, locator(generic)) + msg(3, locator(generic)) + b''.join(pins)


def level(nodes):
    return {
        'format': 'gil', 'composite_graphs': [], 'definitions': {}, 'structs': [], 'signals': [],
        'graphs': [{'raw': b'', 'kind': 'ordinary', 'id': 1073741825, 'name': 'G', 'nodes': nodes}],
        'mounts': [], 'entities': [], 'graph_library': [], 'storage_templates': [], 'resources': [],
        'custom_variables': {'records': [], 'issues': [], 'unresolved': []},
    }


class ServerNodeSupplementTests(unittest.TestCase):
    def test_camera_follow_nodes_are_catalogued(self):
        nodes, _ = native_node_catalogue()
        self.assertEqual(nodes[818]['Translations']['zh'], '设置玩家镜头跟随实体')
        self.assertEqual(nodes[818]['Inputs'], ['Ety', 'Ety', 'Str'])
        self.assertEqual(nodes[819]['Translations']['zh'], '重置玩家镜头跟随实体')
        self.assertEqual(nodes[819]['Inputs'], ['Ety'])

    def test_camera_follow_graph_passes_audit(self):
        # Same shape as a community 7.2 level: self entity follows an entity found by GUID
        # through a named camera template, then the camera is reset.
        camera = (integer(1, 5) + integer(2, 1) + msg(4, integer(1, 1) + msg(100, integer(1, 6)))
                  + msg(105, text(1, '物件镜头_1')))
        nodes = {
            1: node(1, 73),
            2: node(2, 75),
            3: node(3, 818, pin(2, 0, link=edge(4, 1)), pin(3, 0, 1, link=edge(1, 4)),
                    pin(3, 1, 1, link=edge(2, 4)), pin(3, 2, 6, camera)),
            4: node(4, 819, pin(3, 0, 1, link=edge(1, 4))),
        }
        report = core.audit_model(level(nodes), 'test')
        self.assertEqual((report['status'], report['issues'], report['unresolved']), ('passed', [], []))

    def test_supplement_rows_are_complete(self):
        rows = json.loads((PLUGIN / 'scripts/native-server-nodes.json').read_text(encoding='utf-8'))['nodes']
        bundled = json.loads((PLUGIN / 'vendor/ayaya/private_extensions/ugc_file_tools/node_data/index.json')
                             .read_text(encoding='utf-8-sig'))['NodesList']
        _, types = native_node_catalogue()
        ids = [row['ID'] for row in rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(set(ids) & {row['ID'] for row in bundled})
        # Left out: the pin table and the node definitions disagree, or there is no definition.
        self.assertFalse(set(ids) & {789, 790, 805, 854, 300005})
        for row in rows:
            with self.subTest(row['ID']):
                self.assertEqual((row['Type'], row['Range']), ('Simple', 'Server'))
                self.assertIn(row['Class'], ('Execution', 'Query', 'Trigger'))
                self.assertTrue(row['Translations']['zh'])
                if row['Class'] == 'Trigger':
                    self.assertEqual((row['Inputs'], row['Outputs'][:2]), ([], ['Ety', 'Gid']))
                for token in row['Inputs'] + row['Outputs']:
                    self.assertIsNotNone(ports.catalogue_type(token, types, False), token)

    def test_initiate_attack_takes_the_ability_unit_owner(self):
        # Same shape as the official 7.3 template 据点防卫•奇术阵线: the attack's initiator and
        # the ability unit's owner both come from one entity. A tenth input is still unknown.
        def attack(*extra):
            return node(2, 303, pin(3, 0, 1, link=edge(1, 4)), pin(3, 7, 1, link=edge(1, 4)), *extra)
        report = core.audit_model(level({1: node(1, 73), 2: attack(pin(3, 8, 1, link=edge(1, 4)))}), 'test')
        self.assertEqual((report['status'], report['issues'], report['unresolved']), ('passed', [], []))
        report = core.audit_model(level({1: node(1, 73), 2: attack(pin(3, 9, 1, link=edge(1, 4)))}), 'test')
        self.assertEqual([i['port'] for i in report['issues']], [[3, 9]])

    def test_supplement_flows_follow_the_node_class(self):
        self.assertEqual(ports.SERVER_EXTRA_FLOWS[615], {1: 1, 2: 1})
        self.assertEqual(ports.SERVER_EXTRA_FLOWS[838], {1: 1, 2: 1})
        self.assertEqual(ports.SERVER_EXTRA_FLOWS[843], {1: 0, 2: 1})
        self.assertNotIn(841, ports.SERVER_EXTRA_FLOWS)

    def test_motion_device_event_graph_passes_audit(self):
        # When a player follows a control motion device: query the device the player follows,
        # make the player follow it again, then leave it.
        nodes = {
            1: node(1, 843, pin(2, 0, link=edge(2, 1))),
            2: node(2, 837, pin(2, 0, link=edge(4, 1)), pin(3, 0, 1, link=edge(1, 4)),
                    pin(3, 1, 1, link=edge(3, 4))),
            3: node(3, 841, pin(3, 0, 1, link=edge(1, 4))),
            4: node(4, 838, pin(3, 0, 1, link=edge(1, 4))),
        }
        report = core.audit_model(level(nodes), 'test')
        self.assertEqual((report['status'], report['issues'], report['unresolved']), ('passed', [], []))

    def test_supplement_port_types_are_checked(self):
        nodes = {
            1: node(1, 843, pin(2, 0, link=edge(2, 1))),
            2: node(2, 838, pin(3, 0, 6, text(1, 'x'))),
        }
        report = core.audit_model(level(nodes), 'test')
        self.assertEqual(report['status'], 'failed')

    def test_bundled_catalogue_keeps_its_own_rows(self):
        nodes, _ = native_node_catalogue()
        self.assertEqual(nodes[261]['Name'], 'Switch_Main_Camera_Template')


if __name__ == '__main__':
    unittest.main()

"""End-to-end regressions from creator requests. All inputs live in private test folders."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from authoring_io import PLUGIN, read_json, sha, write_json
from delivery_verify import verify
from game_read import read
from game_update import main as game_cli, update
from miliastra.native.core import apply
from production_core import produce


class CreatorJourneys(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.description = self.root / 'game.json'
        self.script = self.root / 'score.lua'
        self.first = self.root / '初版'
        self.next = self.root / '改版'

    def scoreboard(self, components=False):
        """给雾桥做一个计分牌，过关给五十分。"""
        ui = {'script': self.script.name, 'templates': [{'name': 'Score', 'kind': 'text', 'size': [300, 40]}]}
        if components:
            ui['components'] = {'instances': {'taps': {'type': 'counter@1', 'overrides': {'step': 2}}}}
        write_json(self.description, {
            'schema': 'miliastra-game/v1', 'name': '雾桥计分牌', 'ui': ui,
            'players': {'variables': [{'name': '通关积分', 'type': 'integer', 'default': 50}]},
        })
        action = 'COMPONENTS.taps.trigger()' if components else '"New scoreboard"'
        self.script.write_text(f'function OnStart() print({action}) end\n', encoding='utf-8')
        produce(self.description, self.first)

    def test_read_never_owns_an_adjacent_directory(self):
        marker = self.root / '改版.reading' / '作者手稿.txt'
        marker.parent.mkdir()
        marker.write_text('请保留', encoding='utf-8')
        fixture = PLUGIN / 'scripts/test-levels/signals.gil'
        with patch('miliastra.native.graph_file.write_all', side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                read(fixture, self.next)
        self.assertFalse(self.next.exists())
        self.assertTrue(marker.is_file())
        read(fixture, self.next)
        self.assertEqual(marker.read_text(encoding='utf-8'), '请保留')
        self.assertEqual((self.next / 'level/level.gil').read_bytes(), fixture.read_bytes())

    def test_losing_a_race_never_cleans_the_other_export(self):
        from game_build import keep_baseline

        fixture = PLUGIN / 'scripts/test-levels/signals.gil'
        marker = self.next / '其他会话.txt'

        def race(source, level):
            keep_baseline(source, level)
            self.next.mkdir()
            marker.write_text('另一版', encoding='utf-8')

        with patch('game_build.keep_baseline', race), self.assertRaisesRegex(ValueError, '已存在'):
            read(fixture, self.next)
        self.assertEqual(list(self.next.iterdir()), [marker])
        self.assertEqual(marker.read_text(encoding='utf-8'), '另一版')

    def test_replay_edits_apply_only_to_the_delivered_copy(self):
        self.scoreboard(components=True)
        old = self.description.read_bytes()
        play = read_json(self.first / 'level/play.json')
        review = self.root / 'edits.json'
        write_json(review, {'base_script_sha256': play['component_map']['script_sha256'],
                            'edits': {'taps': {'set': {'step': 3}}}})
        command = ['update', str(self.description), '--from', str(self.first), '--review', str(review),
                   '--out', str(self.next)]
        self.next.mkdir()
        with self.assertRaises(ValueError):
            game_cli(command)
        self.assertEqual(self.description.read_bytes(), old)
        self.next.rmdir()
        with patch('game_build.keep_baseline', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            game_cli(command)
        self.assertEqual(self.description.read_bytes(), old)
        self.assertFalse(self.next.exists())
        report = game_cli(command)
        self.assertEqual(report['review_applied'], ['组件参数 taps'])
        self.assertEqual(self.description.read_bytes(), old)
        revised = read_json(self.next / 'source/game.json')
        self.assertEqual(revised['ui']['components']['instances']['taps']['overrides']['step'], 3)
        revised['ui']['components']['instances']['taps']['overrides']['step'] = 7
        write_json(self.description, revised)
        with self.assertRaisesRegex(ValueError, '冲突'):
            game_cli([*command[:-1], str(self.root / '冲突版')])
        self.assertEqual(read_json(self.description), revised)

    def test_broken_revisions_are_never_playable_deliveries(self):
        self.scoreboard()
        for label, source, error in [('syntax', 'function OnStart() print("Countdown")', 'Lua'),
                                    ('startup', 'function OnStart() local score = nil; print(score + 1) end', '启动')]:
            self.script.write_text(source, encoding='utf-8')
            for mode in ('build', 'update'):
                with self.subTest(source=source, mode=mode):
                    target = self.root / (label + mode)
                    with self.assertRaisesRegex(ValueError, error):
                        if mode == 'build':
                            produce(self.description, target)
                        else:
                            update(self.description, self.first, target)
                    self.assertFalse(target.exists())
        self.script.write_text('function OnStart() print("Updated") end', encoding='utf-8')
        self.assertEqual(update(self.description, self.first, self.next)['status'], 'passed')
        self.assertIn(b'Updated', (self.next / 'level/level.gil').read_bytes())

    def test_manifest_moves_with_the_delivered_source(self):
        self.scoreboard()
        self.script.write_text('function OnStart() print("Updated") end', encoding='utf-8')
        update(self.description, self.first, self.next)
        for version in (self.first, self.next):
            with self.subTest(version=version.name):
                moved = version.with_name(version.name + '副本')
                shutil.move(version, moved)
                self.assertTrue(verify(moved / 'level')['passed'])
                (moved / 'source/game.json').write_text('{}', encoding='utf-8')
                self.assertEqual(verify(moved / 'level')['source_check'], 'failed')
                self.assertTrue(verify(moved / 'level', artifacts_only=True)['passed'])

    def test_template_permission_does_not_confer_instance_permission(self):
        """八个位置跟着改为八十分，单独调过的八十八分保留。"""
        from project_index import build

        def edit(raw, allowed, *operations):
            return apply(raw, {'schema': 2, 'base_sha256': sha(raw), 'allowed_top_level_fields': allowed,
                               'operations': list(operations)}, self.root)

        template = 1086324737
        name = '通关积分'
        create = {'op': 'add_native_variables', 'template_id': template,
                  'variables': [{'name': name, 'type': 'integer', 'default': 50}]}
        change = {'op': 'set_custom_variable_default', 'name': name, 'section': 4, 'entity_id': template, 'value': 80}
        raw = (PLUGIN / 'scripts/test-levels/signals.gil').read_bytes()
        before, _ = edit(raw, [4, 5], create, dict(change, section=5, entity_id=template + 1, value=88))
        with self.assertRaises(ValueError) as caught:
            edit(before, [4], change)
        self.assertEqual(caught.exception.diagnostics[0]['code'], 'native.protected_bytes_changed')
        self.assertEqual(caught.exception.diagnostics[0]['unexpected_top_level_fields'], [5])
        after, report = edit(before, [4, 5], change)
        self.assertTrue(report['protected_fields_unchanged'])
        self.assertEqual(sum(row['changed'] for row in report['instance_changes']), 8)
        values = {v['entity_id']: v['default_value'] for v in build(after, include_defaults=True)['objects']
                  if v.get('name') == name and v['scope'][0] == 'entity'}
        self.assertEqual(values.pop(template + 1), 88)
        self.assertEqual(list(values.values()), [80] * 8)

    def test_portable_inventory_is_a_positive_list(self):
        from portable_trust import toolchain_inventory

        root = self.root / 'plugin'
        for name in ('scripts/qianxing.py', 'work/draft-demo.txt', 'notes/side-demo.txt', 'scripts/draft.py'):
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('synthetic', encoding='utf-8')
        approved = ['distribution.json', 'public-files.txt', 'scripts/qianxing.py']
        (root / 'public-files.txt').write_text('\n'.join(approved), encoding='utf-8')
        write_json(root / 'distribution.json', {'schema': 1, 'exclude_prefixes': []})
        self.assertEqual(sorted(toolchain_inventory(root)), approved)

"""What a level already has: read as settings, changed one at a time, taken out, and used by new rules."""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from authoring_io import read_json, sha, write_json
from game_read import read
from game_update import UpdateRefused, update
from test_game_systems import GAME


class ExistingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from production_core import produce

        cls.tmp = Path(tempfile.mkdtemp())
        write_json(cls.tmp / 'game.json', GAME)
        produce(cls.tmp / 'game.json', cls.tmp / 'made')
        cls.level = cls.tmp / 'made' / 'level' / 'level.gil'
        cls.report = read(cls.level, cls.tmp / 'read', name='别人的关卡')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def edited(self, name):
        """A copy of what was read, to change."""
        folder = self.tmp / name
        shutil.copytree(self.tmp / 'read' / 'source', folder)
        return folder

    def rows(self, folder, file):
        return read_json(folder / 'records' / f'{file}.json')

    def put(self, folder, file, rows):
        write_json(folder / 'records' / f'{file}.json', rows)

    def test_settings_read_as_the_description_said_them(self):
        source = self.tmp / 'read' / 'source'
        self.assertEqual({'seconds': 3, 'effects': [{'speed_percent': -30}]}, {k: self.rows(source, 'statuses')['减速'][k] for k in ('seconds', 'effects')})
        self.assertEqual(1, self.rows(source, 'skills')['挥剑']['cooldown_seconds'])
        self.assertEqual([('药水', '金币', 5)], [(row['item'], row['currency'], row['price']) for row in self.rows(source, 'shops')['杂货']['sell']])
        self.assertEqual({'health': 80, 'attack': 10}, {k: self.rows(source, 'elements')['小兵']['combat'][k] for k in ('health', 'attack')})
        self.assertEqual(500, next(iter(self.rows(source, 'classes').values()))['health'])
        guide = (self.tmp / 'read' / 'settings.md').read_text(encoding='utf-8')
        for file in read_json(source / 'game.json')['existing']['records']:
            self.assertTrue(file == 'units' or f'## {file}.json' in guide, file)

    def test_a_level_nobody_changed_goes_back_as_it_came(self):
        from game_existing import files, opened

        ids = {name: row['id'] for name, row in read_json(self.tmp / 'read' / 'level' / 'bindings.json')['bindings'].items()}
        level = opened(self.level.read_bytes(), ids)
        for (kind, key) in [*level.records, ('settings', '')]:
            level.write(kind, key, level.read(kind, key), level.read(kind, key))
        self.assertEqual(self.level.read_bytes(), level.result())
        self.assertGreater(len(files(level, set())), 10)

    def test_changed_settings_go_into_the_level_and_nothing_else_moves(self):
        from level_inventory import container, fields

        folder = self.edited('several')
        wanted = {}
        for file, key, setting, value in (('statuses', '减速', 'seconds', 5), ('skills', '射箭', 'cooldown_seconds', 7.5), ('items', '药水', 'description', '回很多血'),
                                          ('elements', '小兵', 'combat', {'health': 120}), ('controls', '下一波', 'hidden', True)):
            rows = self.rows(folder, file)
            old = rows[key].get(setting)
            rows[key][setting] = {**old, **value} if isinstance(value, dict) else value
            self.put(folder, file, rows)
            wanted[file, key] = rows[key]
        shops = self.rows(folder, 'shops')
        shops['杂货']['sell'][0]['price'] = 9
        self.put(folder, 'shops', shops)
        report = update(folder / 'game.json', self.tmp / 'read', self.tmp / 'several-out')
        self.assertIn('改了状态 减速', report['changes'])
        read(self.tmp / 'several-out' / 'level' / 'level.gil', self.tmp / 'several-back')
        back = self.tmp / 'several-back' / 'source'
        for (file, key), row in wanted.items():
            self.assertEqual(row, self.rows(back, file)[key])
        self.assertEqual(9, self.rows(back, 'shops')['杂货']['sell'][0]['price'])
        sections = [{n: raw for n, _, _, raw in fields(b''.join(row[3] for row in container(path.read_bytes())[1]))} for path in (self.level, self.tmp / 'several-out' / 'level' / 'level.gil')]
        self.assertEqual({4, 5, 9, 15, 16}, {n for n in sections[0] if sections[0][n] != sections[1].get(n)} | {5, 16})

    def test_a_sky_is_read_and_changed_setting_by_setting(self):
        from level_inventory import container, unique, vals
        from miliastra.native import sky
        from miliastra.native.core import get
        from miliastra.native.gameplay import config_payload, config_records
        from miliastra.native.record_views import Sky

        def stored(path):
            section = unique(container(path.read_bytes())[1], 15, default=b'')
            return next(get(config_payload(row, 70, 75)[2], 1) for row in config_records(section) if get(row, 2, 0) == 26)

        levels, view = Path(__file__).resolve().parents[1], Sky()
        old, new = stored(levels / 'scripts/test-levels/structures.gil'), stored(levels / 'samples/creator-demos/gil/entrance.gil')
        self.assertEqual({'follow_clock': True}, view.read(new, None))              # nobody changed anything
        points = lambda held: [vals(fields, 3) for n in sky.CURVES for fields in [[(3, 2, row, row) for row in vals(sky.fields(get(held, n)), 3)]]]
        self.assertEqual(points(new), points(sky.curved_sky(old)))
        dusk = {'horizon': 3, 'backdrop': {'sunward_low': '#ff6e00ff'}, 'sun': {'color': '#ff4020ff', 'size': 0.5}, 'stars': {'density': 80, 'strength': 2}}
        for start in (old, new):
            fixed = view.write(start, view.read(start, None), {'hour': 18, **dusk}, '天空', None)
            self.assertEqual({'hour': 18, **dusk}, view.read(fixed, None))
            later = view.write(fixed, view.read(fixed, None), {'hour': 20, **dusk}, '天空', None)
            self.assertEqual({'hour': 20, **dusk}, view.read(later, None))
            plain = view.write(later, view.read(later, None), {'hour': 20}, '天空', None)
            self.assertEqual({'hour': 20}, view.read(plain, None))
            day = {'follow_clock': True, 'horizon': [['6:00', 0.5], ['18:00', 3], ['20:00', 0]]}
            self.assertEqual(day, view.read(view.write(start, view.read(start, None), day, '天空', None), None))
        for wrong, why in (({'sun': {'colour': '#fff'}}, 'colour'), ({'horizon': [['25:00', 1]]}, '第 1 项'), ({'light_color': 'red'}, '#rrggbb')):
            with self.assertRaisesRegex(ValueError, why):
                view.write(new, view.read(new, None), {'follow_clock': True, **wrong}, '天空', None)

    def test_a_new_name_keeps_the_record_and_a_wrong_value_is_named(self):
        folder = self.edited('renamed')
        rows = self.rows(folder, 'statuses')
        rows['减速']['name'] = '迟缓'
        self.put(folder, 'statuses', rows)
        update(folder / 'game.json', self.tmp / 'read', self.tmp / 'renamed-out')
        read(self.tmp / 'renamed-out' / 'level' / 'level.gil', self.tmp / 'renamed-back')
        self.assertIn('迟缓', self.rows(self.tmp / 'renamed-back' / 'source', 'statuses'))
        # The description keeps the key it had, so it goes on working against the result.
        rows['减速']['seconds'] = 9
        self.put(folder, 'statuses', rows)
        self.assertEqual(['改了状态 减速'], update(folder / 'game.json', self.tmp / 'renamed-out', self.tmp / 'renamed-more')['changes'])
        for value, message in ((-1, 'seconds'), ('三秒', 'seconds')):
            rows['减速']['seconds'] = value
            self.put(folder, 'statuses', rows)
            with self.assertRaisesRegex(UpdateRefused, message):
                update(folder / 'game.json', self.tmp / 'read', self.tmp / 'wrong')
        del rows['减速']['seconds']
        rows['新状态'] = {}
        self.put(folder, 'statuses', rows)
        with self.assertRaisesRegex(UpdateRefused, '新状态'):
            update(folder / 'game.json', self.tmp / 'read', self.tmp / 'wrong')

    def test_a_rename_checks_the_current_name_before_writing(self):
        folder = self.edited('names')
        rows = self.rows(folder, 'statuses')
        rows['减速']['name'] = '编辑器改名'
        self.put(folder, 'statuses', rows)
        update(folder / 'game.json', self.tmp / 'read', self.tmp / 'names-base')
        base = self.tmp / 'names-base/level/level.gil'
        rows['减速']['name'] = '描述改名'
        self.put(folder, 'statuses', rows)
        with self.assertRaisesRegex(UpdateRefused, '减速 的 name'):
            update(folder / 'game.json', self.tmp / 'read', self.tmp / 'names-out', base=base)
        self.assertFalse((self.tmp / 'names-out').exists())

    def test_a_setting_changed_in_the_editor_since_is_not_overwritten(self):
        folder = self.edited('one')
        rows = self.rows(folder, 'statuses')
        rows['减速']['seconds'] = 5
        self.put(folder, 'statuses', rows)
        update(folder / 'game.json', self.tmp / 'read', self.tmp / 'one-out')
        since = self.tmp / 'one-out' / 'level' / 'level.gil'
        rows['减速']['seconds'] = 6
        self.put(folder, 'statuses', rows)
        with self.assertRaisesRegex(UpdateRefused, '减速 的 seconds'):
            update(folder / 'game.json', self.tmp / 'read', self.tmp / 'two', base=since)
        rows['减速'].update(seconds=3, stack_limit=4)       # another setting of the same status goes in beside it
        self.put(folder, 'statuses', rows)
        update(folder / 'game.json', self.tmp / 'read', self.tmp / 'both', base=since)
        read(self.tmp / 'both' / 'level' / 'level.gil', self.tmp / 'both-back')
        self.assertEqual((5, 4), tuple(self.rows(self.tmp / 'both-back' / 'source', 'statuses')['减速'][k] for k in ('seconds', 'stack_limit')))

    def test_what_a_level_had_wrong_before_does_not_stop_a_change(self):
        from unittest import mock

        from miliastra.native import core

        folder = self.edited('faulty')
        rows = self.rows(folder, 'statuses')
        rows['减速']['seconds'] = 4
        self.put(folder, 'statuses', rows)
        real, before = core.audit, sha(self.level.read_bytes())
        old, new = {'node': 1, 'error': 'connected type mismatch'}, {'node': 2, 'error': 'connected type mismatch'}
        for later, refused in (([old], False), ([old, new], True)):
            faulty = lambda raw: {**real(raw), 'status': 'failed', 'issues': [old] if sha(raw) == before else later}
            with mock.patch.object(core, 'audit', faulty):
                if refused:
                    with self.assertRaisesRegex(ValueError, '审计'):
                        update(folder / 'game.json', self.tmp / 'read', self.tmp / 'faulty-more')
                else:
                    report = update(folder / 'game.json', self.tmp / 'read', self.tmp / 'faulty-out')
                    self.assertEqual('failed', report['checks']['native_audit'])

    def test_audit_summary_matches_the_real_level_with_existing_issues(self):
        source = self.tmp / 'structures'
        read(Path(__file__).parent / 'test-levels/structures.gil', source)
        rows = self.rows(source / 'source', 'classes')
        next(iter(rows.values()))['name'] = '新职业名'
        self.put(source / 'source', 'classes', rows)
        out = self.tmp / 'structures-out'
        update(source / 'source/game.json', source, out)
        detail = read_json(out / 'level/native-audit.json')
        self.assertEqual('failed', detail['status'])
        self.assertEqual(detail['status'], read_json(out / 'level/update-report.json')['checks']['native_audit'])

    def test_new_unresolved_nodes_block_an_update(self):
        from unittest.mock import patch
        from miliastra.native import core

        folder = self.edited('unresolved')
        rows = self.rows(folder, 'statuses')
        rows['减速']['seconds'] = 4
        self.put(folder, 'statuses', rows)
        real, before = core.audit, self.level.read_bytes()

        def audit(raw):
            result = real(raw)
            if raw != before:
                result['status'] = 'failed'
                result['unresolved'].append({'node': 123, 'error': 'unknown node definition'})
            return result

        with patch.object(core, 'audit', audit), self.assertRaisesRegex(ValueError, '审计'):
            update(folder / 'game.json', self.tmp / 'read', self.tmp / 'unresolved-out')
        self.assertFalse((self.tmp / 'unresolved-out').exists())

    def test_things_nobody_uses_can_go_and_others_say_who_uses_them(self):
        folder = self.edited('less')
        statuses, currencies = self.rows(folder, 'statuses'), self.rows(folder, 'currencies')
        del statuses['减速'], currencies['金币']
        self.put(folder, 'statuses', statuses)
        self.put(folder, 'currencies', currencies)
        with self.assertRaisesRegex(UpdateRefused, '货币 金币（.*商店 杂货'):
            update(folder / 'game.json', self.tmp / 'read', self.tmp / 'less-out')
        shutil.copy(self.tmp / 'read' / 'source' / 'records' / 'currencies.json', folder / 'records' / 'currencies.json')
        value = read_json(folder / 'game.json')
        value['existing']['elements'] = [row for row in value['existing']['elements'] if row['key'] != 'camp']
        write_json(folder / 'game.json', value)
        with self.assertRaisesRegex(ValueError, 'camp'):          # it still stands in the scene
            update(folder / 'game.json', self.tmp / 'read', self.tmp / 'less-out')
        value['existing']['objects'] = [row for row in value['existing']['objects'] if row.get('element') != 'camp']
        write_json(folder / 'game.json', value)
        report = update(folder / 'game.json', self.tmp / 'read', self.tmp / 'less-out')
        self.assertEqual(['删掉状态 减速', '删掉元件 camp', '删掉物件 营地'], report['changes'])
        read(self.tmp / 'less-out' / 'level' / 'level.gil', self.tmp / 'less-back')
        back = self.tmp / 'less-back' / 'source'
        self.assertNotIn('statuses', read_json(back / 'game.json')['existing']['records'])        # it was the only one
        self.assertNotIn('camp', [row['key'] for row in read_json(back / 'game.json')['existing']['elements']])
        # What is left reads as before.
        for file in ('skills', 'items', 'shops', 'controls'):
            self.assertEqual(self.rows(self.tmp / 'read' / 'source', file), self.rows(back, file))

    def test_new_rules_use_what_the_level_has(self):
        folder = self.edited('uses')
        value = read_json(folder / 'game.json')
        value['rules'] = [{'when': {'skill': '射箭'}, 'do': [{'status': '减速'}]}]
        write_json(folder / 'game.json', value)
        update(folder / 'game.json', self.tmp / 'read', self.tmp / 'uses-out')
        value['statuses'] = [{'key': '减速', 'seconds': 1, 'effects': {'speed_percent': -5}}]
        write_json(folder / 'game.json', value)
        with self.assertRaisesRegex(ValueError, '减速 重复'):
            update(folder / 'game.json', self.tmp / 'read', self.tmp / 'twice')

    def test_a_thing_dropped_from_the_description_leaves_the_level(self):
        value = copy.deepcopy(GAME)
        del value['ui']['hud'], value['rules'][0], value['creatures']
        value['behaviors'] = [row for row in value['behaviors'] if row['element'] not in ('小兵', 'camp')]
        value['scene']['models']['elements'] = [row for row in value['scene']['models']['elements'] if row['key'] != 'camp']
        value['scene']['objects'] = [row for row in value['scene']['objects'] if row['key'] != 'camp0']
        write_json(self.tmp / 'peace.json', value)
        report = update(self.tmp / 'peace.json', self.tmp / 'made', self.tmp / 'peace')
        self.assertIn('删掉元件 camp、小兵', report['changes'])
        ids = json.dumps(read_json(self.tmp / 'peace' / 'level' / 'bindings.json'), ensure_ascii=False)
        for name in ('小兵', 'camp0', 'template:camp'):
            self.assertNotIn(name, ids)
        read(self.tmp / 'peace' / 'level' / 'level.gil', self.tmp / 'peace-back')
        self.assertFalse([row['name'] for row in read_json(self.tmp / 'peace-back' / 'source' / 'game.json')['existing']['graphs'] if '小兵' in row['name'] or 'camp' in row['name']])
        self.assertNotIn('下一波', ids)


if __name__ == '__main__':
    unittest.main()

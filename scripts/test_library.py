"""An offline asset library and explicit upgrades of independent component projects."""
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from authoring_io import DiagnosticError, PLUGIN, read_json, sha_file, write_json
from miliastra.client.library import compare_kits, discover, upgrade_project, write_catalog
from miliastra.client.starter_kits import kit_definition
from production_core import inspect_client_project, produce, start_project
from test_starter_kits import KitEnvironment


class LibraryTests(KitEnvironment, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.library = self.root/'library'
        self.library.mkdir()
        self.old = self.library/'initial.kit.json'
        self.new = self.library/'second.kit.json'
        old = kit_definition('progress@1')
        old['type'] = 'workflow@1'
        old['title'] = 'Starter </script><script>invalid()</script>'
        new = deepcopy(old)
        new['type'] = 'workflow@2'
        new['defaults']['track@1']['goal'] = 7
        new['editor_checks'] = ['Verify input paths']
        new['regressions']['more'] = deepcopy(old['regressions']['pause'])
        write_json(self.old, old)
        write_json(self.new, new)

    def project(self):
        first = start_project('kit', self.root/'first', game={'kit': read_json(self.old), 'id': 'Custom'})
        old = inspect_client_project(self.root/'first/job.json')
        return start_project(**first['revision_arguments'], out=self.root/'current',
                             game={'lua': old['game']['lua']+'\n-- local notes\n',
                                   'edits': {'Track': {'set': {'amount': 2}, 'bind': {'advance': 'LocalInput'}}}})

    def test_catalog_filter_conflicts_and_private_view(self):
        recipe = read_json(self.old)['recipes'][0]
        write_json(self.library/'recipe.json', recipe)
        (self.library/'broken.kit.json').write_bytes(b'{}')
        (self.library/'unrelated.json').write_bytes(b'not a kit')
        result = discover(self.library)
        self.assertEqual(result['total'], 3)
        self.assertEqual(result['conflicts'], [])
        self.assertEqual([p['path'] for p in result['problems']], ['broken.kit.json'])
        self.assertEqual(discover(self.library, 'workflow@')['matched'], 2)
        self.assertEqual(discover(self.library, 'track@1')['matched'], 3)
        self.assertEqual(discover(self.library, '暂停或继续')['matched'], 3)
        self.assertEqual(discover(self.library, 'bounded@1')['matched'], 3)
        self.assertEqual(discover(self.library, '每次增加')['matched'], 3)
        self.assertEqual(result['assets'][0]['parameters']['track@1']['amount']['max'], 8)
        page = Path(write_catalog(result, self.root/'catalog'))
        html = page.read_text(encoding='utf-8')
        self.assertNotIn('Starter </script>', html)
        self.assertNotIn(str(self.root), html)
        self.assertNotIn('function OnStart', html)
        rows = read_json(page.parent/'index.json')['assets']
        self.assertTrue(next(row['changes'] for row in rows if row.get('type') == 'workflow@2'))
        self.assertNotIn('previous', result['assets'][0])
        with self.assertRaises(DiagnosticError):
            write_catalog(result, page.parent)
        conflict = read_json(self.new)
        conflict['title'] = 'Different title'
        write_json(self.library/'different.kit.json', conflict)
        self.assertEqual(discover(self.library)['conflicts'], ['workflow@2'])
        changed = deepcopy(recipe)
        changed['definitions']['bounded@1']['lua'] += '\n-- new code'
        write_json(self.library/'new.recipe.json', changed)
        self.assertIn('track@1', discover(self.library)['conflicts'])

    def test_kit_and_composition_use_independent_version_names(self):
        kit = read_json(self.old)
        kit['type'] = 'track@1'
        write_json(self.library/'track.kit.json', kit)
        self.assertFalse(discover(self.library)['conflicts'])

    def test_catalog_rejects_incomplete_entries_before_offering_start(self):
        for field, value in [('id', ''), ('templates', []), ('lua', ' '), ('canvas', 'other'), ('case', {})]:
            with self.subTest(field=field):
                write_json(self.library/'incomplete.kit.json', {**read_json(self.new), field: value})
                report = discover(self.library)
                self.assertEqual(report['total'], 2)
                self.assertEqual([p['path'] for p in report['problems']], ['incomplete.kit.json'])

    def test_upgrade_preserves_local_source_and_needs_no_catalog(self):
        project = self.project()
        path = self.root/'current/job.json'
        before = inspect_client_project(path)
        diff = compare_kits(self.old, self.new)
        self.assertIn(['components', 'defaults', 'track@1', 'goal'], [c['path'] for c in diff['changes']])
        plan = upgrade_project(path, self.old, self.new)
        self.assertTrue(plan['ready'])
        self.assertEqual(plan['start_arguments']['expected_files'], project['editable_files'])
        self.assertIn(['lua'], [r['path'] for r in plan['local_changes']])
        with patch('miliastra.client.starter_catalog.KITS', {}):
            result = upgrade_project(path, self.old, self.new, out=self.root/'next')
            self.assertEqual(result['kit']['type'], 'workflow@2')
            self.assertEqual(result['kit']['editor_checks'], ['Verify input paths'])
            self.assertEqual(result['kit']['editor'], 'not_checked')
            self.assertEqual(inspect_client_project(path), before)
            self.library.rename(self.root/'unmounted')
            view = inspect_client_project(self.root/'next/job.json')
            self.assertEqual(view['id'], 'Custom')
            self.assertEqual(view['game']['lua'], before['game']['lua'])
            self.assertEqual(view['instances']['Track']['parameters']['amount']['value'], 2)
            self.assertEqual(view['instances']['Track']['parameters']['goal']['value'], 7)
            self.assertEqual(view['instances']['Track']['controls']['advance'], 'LocalInput')
            self.assertIn('more', view['regression_cases'])
            with patch('os.environ', self.environment()):
                report = produce(self.root/'next/job.json', self.root/'build')
            self.assertEqual(report['evidence']['regressions']['status'], 'passed')

    def test_metadata_upgrade_preserves_local_level_and_mount(self):
        src, local, target = (self.root/name for name in ('src', 'local', 'next'))
        kit = read_json(self.old)
        write_json(self.new, {**kit, 'type': 'workflow@2', 'title': 'Updated title'})
        start_project('kit', src, game={'kit': kit})
        level = read_json(src/'level.json')
        level['map_size'] = [9, 10]
        level['scripts'][0]['templates_as'] = 'LOCAL_TEMPLATES'
        level['root_script'] = level['scripts'][0]['name'] = 'Local.lua'
        write_json(src/'level.json', level)
        play = read_json(src/'play.json')
        play['scripts'][0].update(mapping='Local.lua', path='LocalMount')
        write_json(src/'play.json', play)
        host = src/'game.lua'
        host.write_bytes(host.read_bytes().replace(b'TEMPLATES', b'LOCAL_TEMPLATES'))
        start_project('components', local, from_source=src/'job.json')
        plan = upgrade_project(local/'job.json', self.old, self.new)
        self.assertTrue(plan['ready'])
        self.assertEqual(plan['proposed_changes'], [])
        upgrade_project(local/'job.json', self.old, self.new, out=target)
        for name in ('game.lua', 'level.json', 'play.json', 'compiled.lua'):
            self.assertEqual((local/name).read_bytes(), (target/name).read_bytes(), name)
        with patch('os.environ', self.environment()):
            report = produce(target/'job.json', self.root/'build')
        self.assertEqual(report['evidence']['regressions']['status'], 'passed')

    def test_upgrade_does_not_restore_removed_wiring(self):
        kit = read_json(self.old)
        kit['wiring'] = {}
        write_json(self.old, kit)
        start_project('kit', self.root/'src', game={'kit': kit})
        kit.pop('wiring')
        write_json(self.new, {**kit, 'type': 'workflow@2'})
        upgrade_project(self.root/'src/job.json', self.old, self.new, out=self.root/'next')
        self.assertNotIn('wiring', read_json(self.root/'next/job.json')['components'])

    def test_upgrade_conflict_wrong_ancestor_and_stale_input(self):
        self.project()
        job = self.root/'current/job.json'
        new = read_json(self.new)
        new['lua'] += '\n-- upstream edits\n'
        conflict = self.library/'conflict.kit.json'
        write_json(conflict, new)
        preview = upgrade_project(job, self.old, conflict)
        self.assertEqual(preview['conflicts'], [['lua']])
        self.assertNotIn('start_arguments', preview)
        with self.assertRaises(DiagnosticError):
            upgrade_project(job, self.old, conflict, out=self.root/'bad')
        with self.assertRaisesRegex(ValueError, '更高版本'):
            upgrade_project(job, self.new, self.old, out=self.root/'bad')
        fake = self.library/'fake.kit.json'
        write_json(fake, {**read_json(self.old), 'title': 'different'})
        with self.assertRaisesRegex(ValueError, '来源不符'):
            upgrade_project(job, fake, self.new, out=self.root/'bad')
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            upgrade_project(job, self.old, self.new, out=self.root/'bad', other_sha256='0'*64)
        self.assertFalse((self.root/'bad').exists())

    def test_upgrade_checks_cross_field_collisions_before_offering_apply(self):
        self.project()
        job = self.root/'current/job.json'
        incoming = read_json(self.new)
        # The new default conflicts only with a different role overridden in the local project.
        incoming['instances']['Track'].setdefault('controls', {})['pause'] = 'LocalInput'
        write_json(self.new, incoming)
        plan = upgrade_project(job, self.old, self.new)
        self.assertFalse(plan['ready'])
        self.assertEqual(plan['conflicts'], [])
        self.assertIn('LocalInput', plan['validation_error'])
        self.assertNotIn('start_arguments', plan)
        with self.assertRaisesRegex(DiagnosticError, 'LocalInput'):
            upgrade_project(job, self.old, self.new, out=self.root/'invalid')
        self.assertFalse((self.root/'invalid').exists())

    def test_cli_discovery_and_upgrade(self):
        self.project()
        def call(*args):
            cmd = [sys.executable, '-X', 'utf8', '-B', str(PLUGIN/'scripts/qianxing.py'), 'project', *map(str,args)]
            return json.loads(subprocess.check_output(cmd, encoding='utf-8', timeout=40))
        catalog = call('library', self.library, '--out', self.root/'index')
        self.assertTrue(Path(catalog['catalog']).is_file())
        self.assertTrue(call('compare', self.old, self.new)['upgradeable'])
        args = ['upgrade', self.root/'current/job.json', '--before', self.old, '--other', self.new]
        plan = self.root/'plan.json'
        self.assertTrue(call(*args, '--save-plan', plan)['ready'])
        self.assertEqual(call(*args, '--out', self.root/'upgrade')['kit']['type'], 'workflow@2')
        pinned = ['upgrade', self.root/'current/job.json', '--from-plan', plan]
        self.assertEqual(call(*pinned, '--out', self.root/'pinned')['kit']['type'], 'workflow@2')
        self.new.write_bytes(self.new.read_bytes()+b'\n')
        with self.assertRaises(subprocess.CalledProcessError):
            call(*pinned, '--out', self.root/'stale')
        self.assertFalse((self.root/'stale').exists())

    def test_mcp_library_preview_and_bound_upgrade(self):
        from mcp import Client, StdioServerParameters
        self.project()
        temp = tempfile.TemporaryDirectory(prefix='library-output-')
        self.addCleanup(temp.cleanup)
        output = Path(temp.name)
        server = StdioServerParameters(command=sys.executable, env=dict(os.environ), args=[
            '-B','-X','utf8',str(PLUGIN/'scripts/qianxing.py'),'mcp','serve',
            '--project',str(self.root),'--output-root',str(output)])
        async def exercise():
            async with Client(server) as client:
                async def inspect(**args):
                    response = await client.call_tool('project_inspect', args)
                    self.assertFalse(response.is_error, response)
                    return response.structured_content['result']
                catalog = await inspect(input='library', scope='library', query='workflow')
                self.assertEqual(catalog['matched'], 2)
                outside = await client.call_tool('project_inspect', {'input': '..', 'scope':'library'})
                self.assertTrue(outside.is_error)
                versions = await inspect(input=str(self.old), scope='kit', other=str(self.new))
                self.assertTrue(versions['upgradeable'])
                preview = await inspect(input='current/job.json', scope='upgrade',
                                        before=str(self.old), other=str(self.new))
                args = preview['start_arguments']
                self.assertEqual(args['before_sha256'], sha_file(self.old))
                created = await client.call_tool('project_start', {**args, 'output': 'upgrade'})
                self.assertFalse(created.is_error, created)
                self.assertEqual(created.structured_content['result']['kit']['type'], 'workflow@2')
                self.new.write_bytes(self.new.read_bytes()+b'\n')
                stale = await client.call_tool('project_start', {**args, 'output': 'stale'})
                self.assertTrue(stale.is_error)
                self.assertFalse((output/'stale').exists())
        asyncio.run(exercise())

"""A maker adds a second season without discarding wins or moving anyone's progress."""
import asyncio
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from authoring_io import DiagnosticError, read_json, sha, write_json
from delivery_verify import verify
from miliastra.mcp.bridge import Bridge
from miliastra.storage import build, main
from miliastra.storage_history import Release, compare, read_release, require_safe
from production_core import ProductionError, produce


def profile():
    return {
        'schema': 3, 'name': 'Sprint', 'graph_id': 1074100100,
        'struct_id': 1074100101, 'template_id': 1074100102, 'slots': 2,
        'capacity_bytes': 128, 'dictionary': ['best', 'wins'],
        'fields': [
            {'name': 'best', 'type': 'integer', 'default': 0, 'confirm': 'min'},
            {'name': 'wins', 'type': 'integer', 'default': 0, 'confirm': 'max'},
            {'name': 'opened', 'type': 'boolean', 'default': False, 'confirm': 'equal'},
            {'name': 'seeds', 'type': 'integer_list', 'default': [], 'confirm': 'equal', 'max_items': 3},
        ],
    }


def job(folder, spec, previous=None):
    folder.mkdir()
    write_json(folder / 'profile.json', spec)
    write_json(folder / 'level.json', {'schema': 'miliastra-level-spec/v1', 'id': 'Sprint',
                                       'templates': [], 'scripts': []})
    storage = {'spec': 'profile.json'}
    if previous:
        storage['previous'] = str(previous)
    path = folder / 'job.json'
    write_json(path, {'schema': 2, 'level': {'spec': 'level.json'}, 'storage': storage})
    return path


class StorageHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.first = cls.root / '初版' / '制作'
        cls.second = cls.root / '下个赛季' / '制作'
        produce(job(cls.first.parent, profile()), cls.first)
        cls.old = cls.first / 'manifest.json'
        cls.updated = dict(profile(), record_version=2, compatible_record_version=1)
        produce(job(cls.second.parent, cls.updated, cls.old), cls.second)

    def test_generated_graph_preserves_progress_across_real_builds(self):
        info = read_json(self.second / 'manifest.json')
        self.assertEqual(info['evidence']['storage_comparison']['status'], 'passed')
        self.assertEqual(info['evidence']['real_storage_reentry']['status'], 'not_checked')
        self.assertTrue(verify(self.second)['passed'])
        trial = read_json(self.second / 'storage-rehearsal.json')
        self.assertTrue(trial['synthetic'])
        self.assertFalse(trial['host_tested'])
        self.assertEqual(trial['level_sha256'], info['files']['level.gil'])
        self.assertEqual(trial['previous_sha256'], read_json(self.old)['files']['level.gil'])
        self.assertEqual([x['action'] for x in trial['previous_events']], ['read', 'open', 'write'])
        self.assertEqual(set(trial['checks']), {
            'previous_progress', 'lost_ack_single_write', 'player_isolation', 'last_slot_isolation',
            'new_session_readback', 'stale_session_rejected', 'timeout_recovery', 'invalid_progress_preserved'})
        # A follow-up edit using the same prior compatibility declaration is valid.
        second = read_release(self.second)
        self.assertEqual(require_safe(second, second)['status'], 'passed')

    def test_loss_reorder_and_incomplete_history_stop_creation(self):
        original = (self.first / 'level.gil').read_bytes()
        fields = profile()['fields']
        for n, (spec, old, code) in enumerate([
            (self.updated, None, 'previous_required'),
            (self.updated, self.first / 'level.gil', 'baseline_incomplete'),
            (self.updated, self.first / 'storage/storage.json', 'baseline_incomplete'),
            (dict(self.updated, fields=fields[:-1]), self.old, 'layout_changed'),
            (dict(self.updated, fields=[fields[1], fields[0], *fields[2:]]), self.old, 'layout_changed'),
        ]):
            with self.subTest(case=n):
                folder = self.root / str(n)
                with self.assertRaises(ProductionError) as exc:
                    produce(job(folder, spec, old), folder / 'candidate')
                self.assertEqual(exc.exception.diagnostics[0]['code'], 'storage.' + code)
                self.assertFalse((folder / 'candidate').exists())
        self.assertEqual((self.first / 'level.gil').read_bytes(), original)

    def test_compatibility_claim_is_checked_even_for_standalone_generation(self):
        with self.assertRaises(DiagnosticError):
            build(self.second.parent / 'profile.json', self.root / 'unchecked')
        self.assertFalse((self.root / 'unchecked').exists())
        old = read_release(self.old)
        for changes, key in [
            ({'slots': 1}, 'slots'), ({'capacity_bytes': 256}, 'capacity_bytes'),
            ({'dictionary': ['wins', 'best']}, 'dictionary'),
            ({'record_version': 2}, 'record_version'),
            ({'record_version': 3, 'compatible_record_version': 2}, 'compatible_record_version'),
        ]:
            with self.subTest(key=key):
                diff = compare(old, Release(None, dict(profile(), **changes)))
                self.assertIn(key, {item['field'] for item in diff['changes']})
        for i, key, value in [(0, 'default', 3), (3, 'max_items', 9), (0, 'confirm', 'equal')]:
            spec = profile()
            spec['fields'][i][key] = value
            self.assertEqual(compare(old, Release(None, spec))['status'], 'failed')
        self.assertEqual(compare(old, Release(old.data, old.spec, 'server'))['status'], 'failed')

    def test_moved_copy_preserves_prior_evidence_without_private_history(self):
        folder = self.root / 'private-workspace-466'
        old = folder / 'previous'
        path = job(folder, self.updated, old / 'manifest.json')
        (old / 'storage').mkdir(parents=True)
        for key in ('level.gil', 'storage/storage.json'):
            shutil.copyfile(self.first / key, old / key)
        original = dict(read_json(self.old), notes='do-not-share-qx71')
        original['inputs']['X:/private-backlog-486.txt'] = '0' * 64
        write_json(old / 'manifest.json', original)
        write_json(path, dict(read_json(path), portable={}))
        output = folder / 'export'
        produce(path, output)
        moved = output.rename(self.root / 'relocated')
        check = verify(moved)
        self.assertTrue(check['passed'], check)
        self.assertEqual(check['source_check'], 'packaged_inputs')
        self.assertTrue(verify(moved, portable=True)['passed'])
        baseline = moved / 'portable/workspace/project/previous'
        self.assertEqual(read_release(baseline).fingerprint(), read_release(old).fingerprint())
        self.assertEqual(read_json(old / 'manifest.json'), original)
        for manifest in moved.rglob('*.json'):
            if 'toolchain' in manifest.parts:
                continue
            data = manifest.read_bytes()
            for marker in (b'private-backlog-486', b'do-not-share-qx71', b'private-workspace-466',
                           b'qianxing-stage-', b'qianxing-portable-output-'):
                self.assertNotIn(marker, data, str(manifest.relative_to(moved)))
        for key, digest in read_json(moved / 'dependency-graph.json')['final_artifacts'].items():
            self.assertEqual(sha((moved / key).read_bytes()), digest, key)

    def test_wrong_descriptor_with_rehashed_manifest_is_not_proof(self):
        folder = self.root / '残缺'
        (folder / 'storage').mkdir(parents=True)
        info = read_json(self.old)
        (folder / 'level.gil').write_bytes((self.first / 'level.gil').read_bytes())
        for change in ('default', 'slots', 'graph_id'):
            spec = profile()
            if change == 'default':
                spec['fields'][0]['default'] = 100
            else:
                spec[change] += 1
            path = folder / 'storage/storage.json'
            write_json(path, spec)
            write_json(folder / 'manifest.json', read_json(self.old))
            with self.assertRaisesRegex(ValueError, '清单不符'):
                read_release(folder)
            info['files']['storage/storage.json'] = sha(path.read_bytes())
            write_json(folder / 'manifest.json', info)
            with self.assertRaisesRegex(ValueError, '存档|挂载'):
                read_release(folder)

    def test_mcp_and_cli_compare_artifacts_and_limit_partial_evidence(self):
        bridge = Bridge(self.root, self.root / '新制')
        args = {'input': str(self.old), 'other': str(self.second / 'manifest.json'), 'scope': 'storage'}
        response = asyncio.run(bridge.call('native_diff', args))
        self.assertEqual(response['status'], 'passed')
        with self.assertRaises(ValueError):
            asyncio.run(bridge.call('native_diff', dict(args, allowed_top_level_fields=[5])))
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(['compare', str(self.first), str(self.second)]), 0)
        self.assertEqual(response['result'], json.loads(output.getvalue()))
        raw = read_release(self.first / 'level.gil')
        self.assertEqual(compare(raw, raw)['status'], 'not_checked')
        self.assertEqual(compare(raw, read_release(self.second / 'level.gil'))['status'], 'failed')
        descriptor = read_release(self.first / 'storage/storage.json')
        self.assertEqual(compare(descriptor, descriptor)['status'], 'not_checked')

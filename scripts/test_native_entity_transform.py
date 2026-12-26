"""Public fixture and targeted GIL/GIA transform regressions."""

import asyncio
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from authoring_io import DiagnosticError, PLUGIN, read_json, sha, sha_file, write_json
from level_authoring import flt, initial_level, integer, msg, pack, set_section, text, vi
from level_inventory import container, fields, unique, vals
from miliastra.native.changes import apply_plan, difference, fingerprint, plan, save_reviewed_copy
from miliastra.native.core import get
from project_index import build, consumers

STATIC = 0x40400002
DYNAMIC = 0x40400001  # The template is also DYNAMIC, in a separate namespace.
DECORATION = 0x40000006
STONE = 20001038
SPHERE = 10009002


def label(name, static=False):
    return integer(1, 1) + msg(11, text(1, name) + (integer(2, 1) if static else b''))


def pose(position, rotation, scale):
    vectors = b''.join(
        msg(i, b''.join(flt(axis, value) for axis, value in enumerate(vector, 1) if value)
            + (integer(900, 99) if i == 1 else b''))
        for i, vector in enumerate((position, rotation, scale), 1)
    )
    return integer(1, 1) + msg(11, vectors + integer(501, 0xffffffff)) + text(907, 'unknown component field')


def fixture():
    static_pose = pose((2, 4, -6), (0, 15, 0), (1, 1.5, 2))
    dynamic_pose = pose((-5, 2, 3), (0, 0, 0), (1, 1, 1))
    static = (integer(1, STATIC) + msg(2, integer(1, STONE) + integer(2, 1)) +
              msg(5, label('East terrace', static=True)) + msg(6, static_pose) +
              msg(6, integer(1, 5) + msg(15, integer(1, 1))) + integer(8, STONE) + integer(906, 73))
    links = integer(1, 40) + msg(50, msg(501, vi(DECORATION)))
    dynamic = (integer(1, DYNAMIC) + msg(2, integer(1, DYNAMIC)) + msg(5, label('Gate')) +
               msg(5, links) + msg(6, dynamic_pose) + integer(8, SPHERE))
    template = (integer(1, DYNAMIC) + integer(2, SPHERE) + msg(6, label('Gate template')) +
                msg(7, pose((1, 2, 3), (10, 0, 0), (2, 2, 2))))
    local = (integer(1, DECORATION) + integer(2, 10009009) +
             msg(4, label('Gate cap')) + msg(4, integer(1, 40) + msg(50, integer(502, DYNAMIC))) +
             msg(5, pose((1, 0, -0.5), (20, 0, 0), (1, 1, 1))))
    data = set_section(initial_level('terrace', (2, 2)), 4, msg(1, template))
    data = set_section(data, 5, msg(1, static) + msg(1, dynamic) + integer(908, 74))
    data = set_section(data, 27, msg(2, local))
    gia = pack(msg(1, msg(1, integer(2, 1) + integer(3, 2) + integer(4, STATIC)) +
                   text(3, 'East terrace') + integer(5, 3) + msg(12, msg(1, static) + integer(4, STONE))), (1, 806, 3))
    return data, gia


def selected(data, kind, ident):
    return consumers(build(data), {'kind': kind, 'id': ident})


def patch(data, entity_id, **vectors):
    return {'schema': 2, 'base_sha256': sha(data), 'allowed_top_level_fields': [5],
            'operations': [{'op': 'set_entity_transform', 'section': 5, 'entity_id': entity_id, **vectors}]}


class EntityTransformTests(unittest.TestCase):
    def test_new_level_preserves_calibrated_wire_layout(self):
        # Golden file hashes of the calibrated baseline include field order, omitted
        # zeroes, player slots and all 200 levels of each built-in resource.
        for size, digest in [
            ((1, 1), '225f13ac8c1a7da87a30e9b14ca836a2c2e4e80236d6613b1c20c0ba6571daf1'),
            ((20, 20), '267c98df48168dd549a4184a50463e2ebe40021cfb3c31e2260a556885b76139'),
        ]:
            with self.subTest(size=size):
                data = initial_level('fixture', size)
                self.assertEqual(sha(data), digest)
                _, root = container(initial_level('second', list(size)))
                self.assertEqual(unique(root, 2, 2), b'second')

    def test_project_manifest_preserves_text_error_locations(self):
        import json
        from project_index import inspect

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'manifest.json'
            for newline in (b'\n', b'\r\n', b'\r'):
                path.write_bytes(b'\xef\xbb\xbf' + newline.join([b'{', b'"a":2,', b'}']))
                with self.subTest(newline=newline), self.assertRaises(json.JSONDecodeError) as error:
                    inspect(path)
                self.assertEqual((error.exception.lineno, error.exception.colno, error.exception.pos), (3, 1, 9))

    def test_reviewed_copy_reads_disk_and_preserves_existing_files(self):
        sample = PLUGIN / 'samples/creator-demos/gil'
        data = (sample / 'entrance.gil').read_bytes()
        review = read_json(sample / 'review/plan.json')
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'copy.gil'
            report = save_reviewed_copy(data, review, sample / 'review', destination)
            self.assertEqual(report['readback']['sha256'], sha_file(sample / 'edited/level.gil'))
            with self.assertRaises(FileExistsError):
                save_reviewed_copy(data, review, sample / 'review', destination)
            self.assertEqual(destination.read_bytes(), (sample / 'edited/level.gil').read_bytes())
            failed_copy = destination.with_name('failed.gil')
            with mock.patch('miliastra.native.changes.sha_file', return_value='0' * 64):
                with self.assertRaises(DiagnosticError) as error:
                    save_reviewed_copy(data, review, sample / 'review', failed_copy)
            self.assertEqual(error.exception.diagnostics[0]['code'], 'native.saved_copy_mismatch')
            self.assertFalse(failed_copy.exists())

    def test_spaces_and_references(self):
        data, gia = fixture()
        placed = selected(data, 'entity', STATIC)
        spatial = placed['target']['spatial']
        self.assertTrue(spatial['static'])
        self.assertEqual(spatial['model']['id'], STONE)
        self.assertEqual(spatial['transform']['position_m'], [2, 4, -6])
        self.assertIn('platform_template', {obj['kind'] for obj in placed['dependencies']})
        custom = selected(data, 'entity', DYNAMIC)
        self.assertEqual(custom['target']['spatial']['template'], {'scope': 'project', 'id': DYNAMIC})
        self.assertEqual(custom['target']['spatial']['model']['id'], SPHERE)
        self.assertFalse(custom['target']['spatial']['static'])
        self.assertEqual(custom['target']['spatial']['transform']['space'], 'world')
        template, = custom['dependencies']
        self.assertEqual(template['kind'], 'template')
        self.assertEqual(template['spatial']['transform']['space'], 'template_default')
        self.assertEqual(template['spatial']['transform']['scale'], [2, 2, 2])
        decoration, = custom['target']['spatial']['decorations']
        self.assertEqual(decoration['transform']['space'], 'owner_local')
        self.assertEqual(decoration['transform']['position_m'], [1, 0, -0.5])
        asset = selected(gia, 'gia_resource', STATIC)['target']['spatial']
        self.assertEqual(asset['transform']['space'], 'asset_world')
        self.assertFalse(asset['transform_editable'])

    def test_partial_edits_keep_unrelated_raw_fields(self):
        data, _ = fixture()
        vectors = {'position_m': [4, 4, -6], 'rotation_deg': [0, 105, 0], 'scale': [2, 1, 0.5]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for requested in ({key: value} for key, value in vectors.items()):
                with self.subTest(requested=requested):
                    proposal = plan(data, patch(data, STATIC, **requested), root, root)
                    result, report = apply_plan(data, proposal, root)
                    _, old = container(data)
                    _, new = container(result)
                    self.assertEqual([raw for n, _, _, raw in old if n != 5], [raw for n, _, _, raw in new if n != 5])
                    old_section = unique(old, 5)
                    new_section = unique(new, 5)
                    a, other_a = vals(fields(old_section), 1)
                    b, other_b = vals(fields(new_section), 1)
                    self.assertEqual(other_a, other_b)
                    self.assertEqual(get(a, 906, 0), get(b, 906, 0))
                    before = get(vals(fields(a), 6)[0], 11)
                    after = get(vals(fields(b), 6)[0], 11)
                    changed_name, = requested
                    for n, key in enumerate(vectors, 1):
                        if key != changed_name:
                            self.assertEqual(get(before, n), get(after, n))
                    self.assertEqual(get(get(after, 1), 900, 0), 99)
                    self.assertEqual(report['operations'][0]['after']['transform'][changed_name], requested[changed_name])
                    self.assertEqual(difference(data, result, [5])['references'], {'added': [], 'removed': []})
                    self.assertTrue(proposal['difference']['protected']['unchanged'])

            with self.assertRaisesRegex(ValueError, 'Base hash mismatch'):
                apply_plan(result, proposal, root)
            for bad in (
                patch(data, STATIC, scale=[1, 0, 1]),
                patch(data, STATIC, scale=[1, 1e-50, 1]),
                patch(data, STATIC, rotation_deg=[0, float('inf'), 0]),
                patch(data, STATIC, position_m=[0, True, 0]),
                patch(data, STATIC),
                {**patch(data, STATIC, **vectors), 'allowed_top_level_fields': []},
            ):
                with self.assertRaises(ValueError):
                    plan(data, bad, root, root)
            original, = [r for r in vals(fields(unique(container(data)[1], 5)), 1) if get(r, 1, 0) == STATIC]
            duplicated = set_section(data, 5, msg(1, original) + msg(1, original))
            with self.assertRaises(DiagnosticError) as error:
                plan(duplicated, patch(duplicated, STATIC, **vectors), root, root)
            self.assertEqual(error.exception.diagnostics[0]['code'], 'native.reference_ambiguous')

    def test_change_plan_tolerates_issues_the_base_already_had(self):
        # Official templates keep UI instances whose template prototype was deleted.
        # Such an issue already in the input must not block an unrelated change,
        # while an issue the change introduces still does.
        from miliastra.native import changes

        data, _ = fixture()
        stale = {'error': 'dangling reference', 'source': 'level/control/2', 'target': 'level/control/1',
                 'relation': 'ui_template', 'location': {}, 'resolution': 'missing'}
        original = changes.snapshot

        def with_issue(on):
            def snapshot(raw):
                index, objects, records, references = original(raw)
                if on(raw):
                    index = {**index, 'status': 'failed', 'issues': index['issues'] + [stale]}
                return index, objects, records, references
            return snapshot

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(changes, 'snapshot', with_issue(lambda raw: True)):
                proposal = plan(data, patch(data, STATIC, scale=[1, 2, 1]), root, root)
            self.assertEqual(proposal['difference']['status'], 'passed')
            self.assertEqual(proposal['difference']['validation']['after']['issues'], [stale])
            self.assertTrue(proposal['difference']['validation']['after']['issues_already_in_input'])
            with mock.patch.object(changes, 'snapshot', with_issue(lambda raw: raw != data)):
                with self.assertRaises(DiagnosticError):
                    plan(data, patch(data, STATIC, scale=[1, 2, 1]), root, root)

    def test_legacy_difference_contract(self):
        data, _ = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            edit = plan(data, patch(data, STATIC, position_m=[4, 4, -6]), root, root)
            variant, _ = apply_plan(data, edit, root)
            (root / 'variant.gil').write_bytes(variant)
            spec = {'schema': 2, 'base_sha256': sha(data), 'allowed_top_level_fields': [5],
                    'operations': [{'op': 'section_from', 'field': 5, 'source': 'variant.gil'}]}
            legacy = plan(data, spec, root, root)
            del legacy['difference']['spatial_objects']
            legacy['plan_sha256'] = fingerprint(legacy)
            self.assertEqual(apply_plan(data, legacy, root)[0], variant)

    def test_write_gate_rejects_uncalibrated_base_and_section_source(self):
        data, gia = fixture()
        unknown = pack(data[20:-4], (2, 806, 2))
        self.assertEqual(container(unknown)[1], container(data)[1])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'calibrated GIL baseline'):
                plan(unknown, patch(unknown, STATIC, position_m=[4, 4, -6]), root, root)
            source = root / 'section.gil'
            spec = {'schema': 2, 'base_sha256': sha(data), 'allowed_top_level_fields': [5],
                    'operations': [{'op': 'section_from', 'field': 5, 'source': source.name}]}
            for other in (unknown, gia):
                source.write_bytes(other)
                with self.assertRaisesRegex(ValueError, 'calibrated GIL baseline'):
                    plan(data, spec, root, root)

    def test_scene_preview_reports_positions_and_partial_coverage(self):
        from scene_preview import preview

        data, _ = fixture()
        section = unique(container(data)[1], 5)
        missing = integer(1, 0x40400003) + msg(2, integer(1, DYNAMIC)) + msg(5, label('Unpositioned'))
        current = set_section(data, 5, section + msg(1, missing))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'before.gil').write_bytes(data)
            (root / 'current.gil').write_bytes(current)
            result = preview(root / 'current.gil', root / 'output', before=root / 'before.gil')
            layout = read_json(root / 'output/layout.json')
            coverage = result['coverage']
            self.assertEqual(layout['coverage'], coverage)
            self.assertEqual(coverage['before']['without_world_position'], 0)
            after = coverage['current']
            self.assertEqual(after['positioned_entities'], 2)
            self.assertEqual(after['without_world_position'], 1)
            self.assertEqual(after['position_markers_only'], 1)
            self.assertEqual(after['whitebox_outlines'], 1)
            self.assertEqual(after['spatial_coverage'], 'not_checked')
            self.assertFalse(after['complete_reference_index'])
            self.assertEqual(result['editor'], 'not_checked')
            self.assertEqual(result['host'], 'not_checked')

    def test_scene_draft_and_static_gia_share_normalized_layout(self):
        from miliastra.native.scene import read_gia
        from scene_authoring import build as build_scene, capture_catalogue_bundle
        from scene_preview import preview

        data, _ = fixture()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project, outputs = root / 'project', root / 'outputs'
            project.mkdir()
            outputs.mkdir()
            sample = project / 'scene.gil'
            sample.write_bytes(data)
            catalogue = outputs / 'models'
            staging = root / 'scratch' / 'delivery'
            captured = capture_catalogue_bundle(sample, staging, '7.2', 'beyond', reference_directory=catalogue)
            staging.rename(catalogue)
            self.assertEqual(captured['inputs'], {str(sample): sha(data)})
            self.assertEqual(captured['templates'], [STONE])
            source = read_json(catalogue / 'models.json')['resources'][0]['source']
            self.assertEqual((catalogue / source['path']).resolve(), sample)

            layout = project / 'layout.json'
            configuration = {'schema': 1, 'version': '7.2', 'mode': 'beyond',
                             'catalogues': ['../outputs/models/models.json'], 'offset_m': [-2, 0, 5],
                             'objects': [{'key': 'terrace', 'name': 'East terrace', 'template_id': STONE,
                                          'position_m': [2, 4, -6], 'rotation_deg': [0, 15, 0],
                                          'scale': [1, 1.5, 2]}]}
            write_json(layout, configuration)
            preview_output, build_output = outputs / 'draft', outputs / 'scene'
            draft = preview(layout, preview_output)
            delivered = build_scene(layout, build_output)
            self.assertEqual(draft['inputs'], delivered['inputs'])
            self.assertEqual(draft['pending_native_evidence'], [])
            self.assertEqual(draft['editor'], 'not_checked')
            entry, = read_json(preview_output / 'layout.json')['objects']
            actual, = read_gia((build_output / 'scene.gia').read_bytes(), static_only=True)
            self.assertEqual(actual['position_m'], [0, 4, -1])
            self.assertEqual(entry['transform'], {field: actual[field] for field in
                                                  ('position_m', 'rotation_deg', 'scale')})
            self.assertEqual(sha_file(build_output / 'scene.gia'), delivered['files']['scene.gia'])
            self.assertEqual(sample.read_bytes(), data)

            # A model from the bundled object catalogue builds, and stays marked as listed, not natively sampled.
            configuration['objects'][0]['template_id'] = 20002217
            write_json(layout, configuration)
            self.assertEqual(preview(layout, outputs / 'candidate')['pending_native_evidence'], ['terrace'])
            listed = build_scene(layout, outputs / 'listed')
            self.assertEqual(listed['catalogue_listed_templates'], [20002217])
            configuration['objects'][0]['template_id'] = 29999999
            write_json(layout, configuration)
            with self.assertRaisesRegex(ValueError, '不认识的官方模型编号'):
                build_scene(layout, outputs / 'rejected')
            self.assertFalse((outputs / 'rejected').exists())

    def test_whitebox_draft_preserves_world_positions_after_pivot_change(self):
        from scene_authoring import build as build_scene
        from scene_preview import preview

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            draft = root / 'door.json'
            parts = [
                {'name': 'door panel', 'shape_id': 10009001, 'position_m': [5, 1, 0], 'scale': [2, 2, .25]},
                {'name': 'handle', 'shape_id': 10009002, 'position_m': [5.75, 1, .25], 'scale': [.25, .25, .25]},
            ]
            door = {'key': 'door', 'pivot_relative': [0, .5, .25], 'parts': parts}
            write_json(draft, {'schema': 1, 'kind': 'whitebox-pivot', 'version': '7.2',
                               'mode': 'beyond', 'groups': [door]})
            report = preview(draft, root / 'preview')
            group, = report['pivot_groups']
            self.assertEqual(group['pivot_position_m'], [4, 1, 0])
            for actual, expected in zip(group['parts'], parts, strict=True):
                self.assertEqual(actual['world_position_m'], expected['position_m'])
                self.assertEqual([component + axis for component, axis in
                                  zip(actual['position_m'], group['pivot_position_m'])], expected['position_m'])
            self.assertEqual(set(report['files']), {'top.png', 'side.png', 'layout.json'})
            with self.assertRaisesRegex(ValueError, '原生枢轴导出需要同版本、同模式的对照样本'):
                build_scene(draft, root / 'unverified')
            self.assertFalse((root / 'unverified').exists())

    def test_production_model_evidence_requires_the_final_gil(self):
        from authoring_io import write_json
        from delivery_verify import verify
        from level_authoring import register_script
        from mcp import Client, StdioServerParameters

        data, _ = fixture()
        code = b'value = 7\n'
        data, _ = register_script(data, 'main.lua', code)
        graph_id = 1073741900
        server_locator = integer(1, 10001) + integer(2, 20000) + integer(3, 22000)
        created = integer(1, 1) + msg(2, server_locator + integer(5, 71))
        graph = msg(1, server_locator + integer(5, graph_id)) + text(2, 'Creation check') + msg(3, created)
        data = set_section(data, 10, msg(1, msg(1, graph)))
        unmounted = data
        _, root = container(data)
        gate = next(row for row in vals(fields(unique(root, 5)), 1) if unique(fields(row), 1, 0) == DYNAMIC)
        mount = msg(6, integer(1, 3) + integer(2, 1) + msg(13, msg(1, msg(1, integer(1, 1) + integer(2, graph_id)) + integer(2, 1))))
        data = set_section(data, 5, msg(1, gate + mount))
        shelf = msg(1, integer(1, 4) + msg(2, msg(5, integer(1, 800) + integer(2, graph_id))))
        data = set_section(data, 6, unique(root, 6, default=b'') + shelf)

        async def run(root):
            project, outputs = root / 'project', root / 'outputs'
            project.mkdir()
            outputs.mkdir()
            outside = project / 'outside.lua'
            outside.write_bytes(code)
            job = project / 'job.json'
            scene = project / 'scene.json'
            write_json(job, {'schema': 2, 'native': {'base': 'base.gil', 'spec': 'patch.json'},
                             'simulation': {'spec': scene.name}})
            cli = [sys.executable, '-X', 'utf8', '-B', str(PLUGIN / 'scripts/qianxing.py')]
            server = StdioServerParameters(
                command=cli[0], args=[*cli[1:], 'mcp', 'serve', '--project', str(project),
                                      '--output-root', str(outputs)],
            )
            args = {'spec': job.name, 'sha256': sha_file(job)}

            def produce_cli(destination):
                return subprocess.run(
                    [*cli, 'produce', str(job), '--out', str(outputs / destination)],
                    capture_output=True, encoding='utf-8', timeout=60,
                )

            async with Client(server) as client:
                for case, sources in (('bound', ['@level']), ('logic', ['@level']), ('external', [outside.name]),
                                      ('mixed', ['@level', outside.name])):
                    base = unmounted if case == 'logic' else data
                    (project / 'base.gil').write_bytes(base)
                    write_json(project / 'patch.json', {
                        'schema': 2, 'base_sha256': sha(base), 'allowed_top_level_fields': [], 'operations': [],
                    })
                    scenario = {
                        'schema': 2,
                        'clients': [{'id': i, 'source': source} for i, source in enumerate(sources, 1)],
                        'steps': [],
                        'assertions': [
                            {'client': i, 'path': 'value', 'equals': 7}
                            for i in range(1, len(sources) + 1)
                        ],
                    }
                    bound = case in ('bound', 'logic')
                    if case == 'bound':
                        scenario['server'] = {'source': '@level'}
                    elif case == 'logic':
                        scenario['server'] = {
                            'source': '@level', 'graph_ids': [graph_id],
                            'instances': [{'graph_id': graph_id, 'owner_entity': STATIC}],
                        }
                        scenario['steps'] = [{'op': 'entity_created', 'entity': STATIC}]
                    write_json(scene, scenario)
                    terminal = await asyncio.to_thread(produce_cli, case + '-cli')
                    self.assertEqual(terminal.returncode, 0, terminal.stderr)
                    response = await client.call_tool('produce', {**args, 'output': case + '-mcp'})
                    self.assertFalse(response.is_error, response)
                    self.assertEqual(response.structured_content['status'], 'passed', response)
                    reports = []
                    for channel in ('cli', 'mcp'):
                        with self.subTest(case=case, channel=channel):
                            destination = outputs / f'{case}-{channel}'
                            moved = destination.rename(root / f'moved-{case}-{channel}')
                            report = read_json(moved / 'production-report.json')
                            manifest = read_json(moved / 'manifest.json')
                            simulation = read_json(moved / 'simulation.json')
                            self.assertEqual(report['evidence'], manifest['evidence'])
                            evidence = report['evidence']
                            models = evidence['lua_model'], evidence['native_graph_model']
                            self.assertEqual(evidence['simulation']['status'], 'passed')
                            self.assertEqual(models[0]['model_status'], 'passed')
                            scope = 'final_gil' if bound else 'external_or_mixed'
                            self.assertEqual(evidence['simulation']['artifact_scope'], scope)
                            self.assertEqual(models[0]['artifact_scope'], scope)
                            self.assertEqual(models[0]['status'], 'passed' if bound else 'not_checked')
                            expected_sources = [
                                'level.gil' if source == '@level' else str(outside.resolve())
                                for source in sources
                            ]
                            self.assertEqual([row['source'] for row in models[0]['bindings']], expected_sources)
                            if bound:
                                self.assertEqual(models[0]['artifact_sha256'], sha_file(moved / 'level.gil'))
                                self.assertEqual(models[1]['bindings'][0]['source'], 'level.gil')
                                self.assertEqual(evidence['simulation']['server_mounts'], 'unconfirmed')
                                self.assertEqual(models[1]['status'], 'not_checked')
                                if case == 'logic':
                                    self.assertEqual(simulation['executed_graphs'], [graph_id])
                                    self.assertEqual(simulation['scope'], 'logic_only')
                                    self.assertEqual(simulation['provenance']['executed'][0]['origins'], [])
                                else:
                                    self.assertEqual(simulation['scope'], 'level_model')
                                    self.assertEqual([row['id'] for row in simulation['level']['ran_graphs']], [graph_id])
                            self.assertEqual(set(simulation['inputs']), set(expected_sources))
                            for model in models:
                                for binding in model['bindings']:
                                    source = binding['source']
                                    self.assertEqual(binding['sha256'], sha_file(moved / source))
                                    self.assertEqual(simulation['inputs'][source], binding['sha256'])
                            if '@level' in sources:
                                self.assertEqual(models[0]['bindings'][0]['mapping'], 'main.lua')
                                self.assertNotIn('level.gil', manifest['inputs'])
                            self.assertEqual(manifest['files']['simulation.json'], sha_file(moved / 'simulation.json'))
                            self.assertTrue(verify(moved)['passed'])
                            reports.append((simulation['inputs'], models))
                    self.assertEqual(*reports)

                scenario['assertions'][0]['equals'] = 8
                write_json(scene, scenario)
                rejected = await asyncio.to_thread(produce_cli, 'failed-cli')
                self.assertNotEqual(rejected.returncode, 0)
                response = await client.call_tool('produce', {**args, 'output': 'failed-mcp'})
                self.assertEqual(response.structured_content['status'], 'failed')
                self.assertFalse((outputs / 'failed-cli').exists())
                self.assertFalse((outputs / 'failed-mcp').exists())

        with tempfile.TemporaryDirectory(prefix='miliastra delivery ') as tmp:
            asyncio.run(run(Path(tmp)))

    def test_stdio_uses_existing_review_flow(self):
        from mcp import Client, StdioServerParameters

        async def run(root):
            project, outputs = root / 'project', root / 'output'
            project.mkdir()
            outputs.mkdir()
            data, _ = fixture()
            source = project / 'entrance.gil'
            source.write_bytes(data)
            server = StdioServerParameters(command=sys.executable,
                args=['-X', 'utf8', '-B', str(PLUGIN / 'scripts/qianxing.py'), 'mcp', 'serve',
                      '--project', str(project), '--output-root', str(outputs)])
            async with Client(server) as client:
                async def call(name, **args):
                    response = await client.call_tool(name, args)
                    self.assertFalse(response.is_error, response)
                    result = response.structured_content
                    self.assertEqual(result['status'], 'passed', result)
                    return result

                inspection = await call('project_inspect', input=source.name, selector={'key': f'level/entity/{DYNAMIC}'})
                bound = {'input': source.name, 'sha256': inspection['inputs_sha256']['input']}
                self.assertEqual(inspection['result']['target']['spatial']['model']['id'], SPHERE)
                proposal = await call('native_plan', **bound, patch=patch(
                    data, DYNAMIC, position_m=[-3, 2, 3], rotation_deg=[0, 90, 0], scale=[2, 1, 1.5]), output='review')
                self.assertEqual(proposal['result']['difference']['spatial_objects'][0]['after']['transform']['rotation_deg'], [0, 90, 0])
                result = await call('native_apply', **bound, plan=str(Path(proposal['output']) / 'plan.json'),
                                    plan_sha256=proposal['outputs_sha256']['plan.json'], output='edited')
                written = Path(result['output']) / 'level.gil'
                compared = await call('native_diff', **bound, other=str(written), allowed_top_level_fields=[5])
                self.assertTrue(compared['result']['protected']['unchanged'])
                self.assertEqual(compared['result']['spatial_objects'][0]['before']['transform']['position_m'], [-5, 2, 3])
                self.assertEqual(compared['result']['spatial_objects'][0]['after']['transform']['position_m'], [-3, 2, 3])
                self.assertEqual(source.read_bytes(), data)

        with tempfile.TemporaryDirectory(prefix='qianxing-entity-test-') as temporary:
            asyncio.run(run(Path(temporary)))


if __name__ == '__main__':
    unittest.main()

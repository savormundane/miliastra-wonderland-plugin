"""Small neutral fitting and portable checks shared by candidate preparation and CI."""

from contextlib import redirect_stdout
import io
import json
import math
import os
from importlib.util import find_spec
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from miliastra.assets.fit import build, fit, parameters
from miliastra.assets.fit_residual import residual_index
from authoring_io import PLUGIN, inventory, read_json, sha, write_json
from delivery_verify import verify


class ReleaseBehaviorTests(unittest.TestCase):
    def test_reviewed_client_prototype_reuses_recipe_and_binds_the_target_replay(self):
        from authoring_io import sha_file
        from level_authoring import compile_spec, inspect_bindings, set_section, vi
        from level_inventory import container, unique
        from miliastra.native.changes import plan, plan_summary, save_reviewed_copy

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            work, built, review, copied = [root / name for name in ('sources', 'built', 'review', 'copy')]
            for path in (work, built, review, copied):
                path.mkdir()
            lua = work / 'counter.lua'
            lua.write_text('function OnStart() print("counter") end\n', encoding='utf-8')
            layout = {'schema': 'miliastra-level-spec/v1', 'id': 'counter', 'root_script': lua.name,
                      'scripts': [{'name': lua.name, 'source': lua.name, 'templates_as': 'Labels'}],
                      'templates': [{'kind': 'text', 'name': 'Value'}]}
            original, bindings = compile_spec(layout, work)
            mount = next(b['control_guid'] for b in bindings['script_bindings'])
            write_json(work / 'layout.json', layout)
            write_json(work / 'play.json', {'schema': 2, 'gil': {'source': '@level', 'sha256': '@level',
                       'root_guid': mount, 'canvas': 'pc-16-9', 'template_names': ['Value']},
                       'scripts': [{'mapping': lua.name, 'path': 'counter', 'source': '@level',
                                    'sha256': '@level', 'control_guid': mount}],
                       'case': {'name': 'counter', 'duration': 0.25}, 'render': True})
            job = {'schema': 2, 'level': {'spec': 'layout.json'}, 'beyond': {'spec': 'play.json'}}
            write_json(work / 'job.json', job)
            (built / 'level.gil').write_bytes(original)
            image = built / 'beyond/preview.png'
            image.parent.mkdir()
            Image.new('RGB', (2, 2)).save(image)
            screenshot = sha_file(image)
            receipt = built / 'production-report.json'
            # A minimal recorded production receipt for testing input binding; preview rendering is separate.
            target_mount = 0x40001764
            def write_receipt(replay_status='passed', render_status='not_checked'):
                bound = {'artifact_scope': 'final_gil', 'artifact_sha256': sha(original)}
                write_json(receipt, {'schema': 2, 'kind': 'production', 'specification': str(work / 'job.json'),
                           'inputs': {str(p): sha_file(p) for p in work.iterdir()},
                           'files': {'level.gil': sha(original), 'beyond/preview.png': screenshot},
                           'evidence': {
                               'external_simulation': {**bound, 'status': 'passed', 'final_gil_status': replay_status},
                               'external_software_preview': {**bound, 'status': render_status, 'final_gil_status': render_status}}})
                return {'schema': 2, 'prototype': {'report': str(receipt), 'sha256': sha_file(receipt),
                        'mount_guid': target_mount}}
            spec = write_receipt()
            (root / 'old.lua').write_text('function OnStart() print("hall") end', encoding='utf-8')
            target, _ = compile_spec({**layout, 'id': 'hall', 'root_script': 'old.lua',
                      'scripts': [{'name': 'old.lua', 'source': 'old.lua', 'templates_as': 'OldUI'}],
                      'templates': [{'name': 'Heading', 'kind': 'text'}]}, root)
            # Give the synthetic target's real layout root its own ID, including its UI references.
            section = unique(container(target)[1], 9)
            self.assertNotIn(vi(target_mount), section)
            target = set_section(target, 9, section.replace(vi(mount), vi(target_mount)))
            self.assertIn(target_mount, [s['control_guid'] for s in inspect_bindings(target)['script_bindings']])
            with self.assertRaisesRegex(ValueError, '已绑定'):
                plan(target, spec, work, review, source_roots=[work, review])
            for status in [{'render_status': 'failed'}, {'replay_status': 'failed'}]:
                with self.subTest(status=status), self.assertRaisesRegex(ValueError, '回放通过'):
                    plan(target, write_receipt(**status), work, review)
            self.assertEqual(plan(target, write_receipt(render_status='passed'), work, review)
                             ['prototype']['source_preview']['render_assertions'], 'passed')
            spec = write_receipt()
            raster = image.read_bytes()
            image.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, '截图'):
                plan(target, spec, work, review)
            image.unlink()
            with self.assertRaisesRegex(ValueError, '截图'):
                plan(target, spec, work, review)
            image.write_bytes(raster)
            record = plan(target, spec, work, review, source_roots=[root])
            self.assertEqual(record['prototype']['source_preview'],
                             {'replay': 'passed', 'render_assertions': 'not_checked', 'sha256': screenshot})
            self.assertEqual(plan_summary(record)['prototype']['mapping'], 'counter.lua')
            self.assertEqual(record['prototype']['replay']['gil']['template_names'], ['Value', 'Heading'])
            report = save_reviewed_copy(target, record, review, copied / 'level.gil', source_roots=[root])
            replay = read_json(copied / 'play.json')
            self.assertEqual(replay['gil']['root_guid'], target_mount)
            self.assertEqual({s['control_guid'] for s in replay['scripts']}, {target_mount})
            self.assertEqual(report['preview']['sha256'], sha_file(copied / 'play.json'))
            self.assertEqual(replay['case'], read_json(work / 'play.json')['case'])
            self.assertEqual({s['mapping'] for s in replay['scripts']}, {'old.lua', 'counter.lua'})
            for item in [replay['gil'], *replay['scripts']]:
                self.assertEqual((item['source'], item['sha256']), ('level.gil', record['result_sha256']))
            self.assertTrue(report['readback']['protected_bytes_unchanged'])
            backup = (copied / 'play.json').read_bytes()
            (copied / 'level.gil').unlink()
            with self.assertRaises(FileExistsError):
                save_reviewed_copy(target, record, review, copied / 'level.gil')
            self.assertEqual((copied / 'play.json').read_bytes(), backup)
            self.assertFalse((copied / 'level.gil').exists())
            write_json(work / 'job.json', {**job, 'graphs': {'spec': 'graphs.json'}})
            with self.assertRaisesRegex(ValueError, '已改变'):
                save_reviewed_copy(target, record, review, copied / 'level.gil')
            with self.assertRaisesRegex(ValueError, '节点图'):
                plan(target, write_receipt(), work, review)

    def test_client_ui_levels_match_editor_saves_in_version_and_root_registry(self):
        from level_authoring import (HIERARCHY_ROOTS, check_editor_version, check_root_registry, compile_spec,
                                     inspect_bindings, msg, set_section, stream, vi)
        from level_inventory import container, fields, unique, vals

        # 编辑器存下的关卡：根控件清单正好是所有没有父级的控件。
        editor_levels = sorted((Path(__file__).resolve().parents[1] / 'vendor/ayaya').rglob('*.gil'))
        checked = 0
        for path in editor_levels:
            section = unique(container(path.read_bytes())[1], 9, default=None)
            if section and vals(fields(section), 501) and vals(container(path.read_bytes())[1], 41, 0):
                check_root_registry(section)
                checked += 1
        self.assertGreater(checked, 5)

        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            (base / 'ui.lua').write_text('function OnStart() end\n', encoding='utf-8')
            scripted, _ = compile_spec({'schema': 'miliastra-level-spec/v1', 'id': 'ui', 'root_script': 'ui.lua',
                                        'scripts': [{'name': 'ui.lua', 'source': 'ui.lua'}]}, base)
            plain, _ = compile_spec({'schema': 'miliastra-level-spec/v1', 'id': 'plain'}, base)
            fullscreen, _ = compile_spec({'schema': 'miliastra-level-spec/v1', 'id': 'full', 'hide_hud': True,
                                          'templates': [{'name': 'Dot', 'kind': 'image', 'image': 100002}]}, base)
            with self.assertRaisesRegex(ValueError, '只用于图片模板'):
                compile_spec({'schema': 'miliastra-level-spec/v1', 'id': 'bad',
                              'templates': [{'name': 'Dot', 'kind': 'text', 'image': 100002}]}, base)
        # 图片模板写入官方素材编号，写法同编辑器存下的圆形图片模板。
        assets = []
        for row in vals(fields(unique(container(fullscreen)[1], 9)), 502):
            for n, w, v, raw in fields(row):
                cf = fields(v) if n == 505 else []
                if (unique(cf, 501, 0), unique(cf, 502, 0)) == (73, 96):
                    assets.append(unique(fields(unique(fields(unique(cf, 503)), 84)), 503, 0))
        self.assertEqual(assets, [100002, 100002])
        # 全屏界面：五个系统控件按编辑器写法标成隐藏（显示状态 502=1），其余照旧。
        def shown(level):
            out = {}
            for row in vals(fields(unique(container(level)[1], 9)), 502):
                for n, w, v, raw in fields(row):
                    cf = fields(v) if n == 505 else []
                    if unique(cf, 501, 0) == 4 and unique(cf, 502, 0) in (17, 18, 19, 20, 29):
                        state = unique(fields(unique(cf, 503)), 14)
                        out[unique(fields(row), 501, 0)] = unique(fields(state), 502, 0)
            return out
        hidden = {g for g, flag in shown(fullscreen).items() if flag == 1}
        self.assertEqual(hidden, set(range(1073741826, 1073741831)))
        self.assertEqual({g for g, flag in shown(plain).items() if flag == 1}, set())
        # 版本号文本和编辑器版本一致，带客户端 Lua 的编辑器存档都是 7.1 以上。
        for level in (scripted, plain):
            check_editor_version(level)
            self.assertEqual(vals(container(level)[1], 43), [b'7.2.0'])
        with self.assertRaisesRegex(ValueError, '版本号不一致'):
            check_editor_version(set_section(plain, 43, b''))
        report = inspect_bindings(scripted)
        layout = [row['name'] for row in report['controls'] if row['parent'] == 0x40000001]
        self.assertIn('退出按钮', layout)
        self.assertEqual(layout[-1], '客户端控件容器')
        names = {row['name'] for row in report['controls'] if row['parent'] is None}
        self.assertTrue({name for name, _ in HIERARCHY_ROOTS.values()} <= names)
        section = unique(container(scripted)[1], 9)
        check_root_registry(section)
        registry = stream(unique(fields(section), 501))
        mounts = {row['control_guid'] for row in report['script_bindings']}
        self.assertEqual(len(mounts), 3)
        self.assertTrue(mounts <= set(registry))
        # 漏登记挂脚本的容器节点正是进游戏不显示界面的写法，写后检查必须拦下。
        missing = msg(501, b''.join(vi(g) for g in registry if g not in mounts))
        broken = missing + b''.join(raw for n, w, v, raw in fields(section) if n != 501)
        with self.assertRaisesRegex(ValueError, '漏登记'):
            check_root_registry(broken)
        check_root_registry(unique(container(set_section(scripted, 9, section))[1], 9))

    def test_moon_chess_preview_resolves_templates_from_the_selected_level(self):
        from beyond_gil import convert
        from level_authoring import bind_script, compile_spec, inspect_bindings

        from game_build import expand, write_play

        with tempfile.TemporaryDirectory() as temporary:
            source, level = Path(temporary) / 'source', Path(temporary) / 'level'
            expand(PLUGIN / 'samples/creator-demos/moon/game.json', source)
            data, _ = compile_spec(read_json(source / 'level.json'), source)
            level.mkdir()
            (level / 'level.gil').write_bytes(data)
            write_play(source, level)
            config = read_json(level / 'play.json')['gil']
        converted = convert(data, config)
        bindings = inspect_bindings(data)
        expected = {row['name']: row['instantiation_index'] for row in bindings['templates']
                    if row['name'] in config['template_names']}
        self.assertEqual(converted['template_indices'], expected)
        self.assertTrue(converted['templates_envelope'])
        for names in (['Missing'], ['MoonHit', 'MoonHit'], 'MoonLabel'):
            with self.subTest(names=names), self.assertRaises(ValueError):
                convert(data, {**config, 'template_names': names})
        scripted = bind_script(data, expected['MoonHit'], bindings['scripts'][0]['id'])
        with self.assertRaisesRegex(ValueError, '动态模板挂有脚本'):
            convert(scripted, {**config, 'sha256': sha(scripted)})

    def test_declared_timer_costs_identify_the_official_table_and_timing_guide(self):
        from platform_profiles import check
        from production_core import ProductionError, produce

        objects = [{'kind': 'timer', 'id': str(i), 'entity': 'boss', 'sequence': [0.1]} for i in range(101)]
        objects[0]['sequence'] = [0.1, 0.11]
        spec = {'schema': 2, 'version': '7.2', 'mode': 'beyond', 'objects': objects}
        report = check(spec)
        failures = {r['rule']: r for r in report['checks'] if r['status'] == 'failed'}
        for rule, title in [('timer.interval', '定时器'), ('timer.entity_limit', '编辑项范围限制')]:
            ident, = failures[rule]['source_ids']
            self.assertEqual(report['sources'][ident]['title'], title)
            self.assertTrue(report['sources'][ident]['official_url'].endswith(ident))
            self.assertTrue(failures[rule]['message'])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_json(root / 'platform.json', spec)
            write_json(root / 'job.json', {'schema': 2, 'platform': {'spec': 'platform.json'}})
            with self.assertRaises(ProductionError) as failure:
                produce(root / 'job.json', root / 'out')
            diagnostic, = failure.exception.diagnostics
            self.assertEqual({c['rule'] for c in diagnostic['checks']}, set(failures))
            self.assertFalse((root / 'out').exists())

    TIMER_GRAPH = '''"""
graph_id: official_timer_test
graph_name: TimerFixture
graph_type: server
"""
from app.runtime.engine.graph_prelude_server import *
class TimerFixture:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity
    def on_实体创建时(self, 事件源实体, 事件源GUID):
        启动定时器(self.game, 目标实体=事件源实体, 定时器名称="clock", 是否循环=True, 定时器序列=SEQUENCE)
    def register_handlers(self):
        return
'''

    @unittest.skipUnless(os.environ.get('MILIASTRA_TEST_GRAPH_REBUILD') == '1', 'weekly portable GIA rebuild')
    def test_portable_graph_reuses_export_time_and_checks_exact_bytes(self):
        from production_core import produce

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'timer.py'
            source.write_text(self.TIMER_GRAPH.replace('SEQUENCE', '[0.0, 0.03, 0.10]'), encoding='utf-8')
            write_json(root / 'graphs.json', {'schema': 1, 'graphs': [{'source': source.name}], 'formats': ['gia']})
            write_json(root / 'job.json', {'schema': 2, 'graphs': {'spec': 'graphs.json'}, 'portable': {}})
            out = root / 'out'
            # Fix the initial clock far from the real rebuild time without sleeping.
            with patch('portable_delivery.time', return_value=1700000000):
                produce(root / 'job.json', out)
            artifact, = (out / 'build/graphs/gia').glob('*.gia')
            self.assertIn(b'-1700000000-', artifact.read_bytes())
            moved = out.rename(root / 'moved')
            token = verify(moved, portable=True)['trusted_inputs_sha256']
            report = verify(moved, rebuild=True, portable=True, trusted_inputs_sha256=token)
            self.assertTrue(report['passed'], report['rebuild_differences'])

    def test_graph_timer_boundaries_and_readback(self):
        import ast
        from graph_validation import check, check_timer_calls
        from node_build import build as compile_graph
        from production_core import ProductionError, produce

        template = self.TIMER_GRAPH
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'timer.py'
            def checked(literal):
                return check_timer_calls(ast.parse(template.replace('SEQUENCE', literal)), source, None)

            for literal in ('[]', '[-1]', '[True]', '[1e999]', '[' + '9' * 400 + ']'):
                with self.subTest(literal=literal):
                    d, = checked(literal)['diagnostics']
                    self.assertEqual((d['code'], d['sources']), ('graph.timer.input', []))
            self.assertEqual(checked('变量')['status'], 'not_checked')
            self.assertEqual(checked('[0.01]')['status'], 'passed')
            self.assertEqual(checked('[0]')['status'], 'not_checked')
            shadow = ast.parse(template.replace('SEQUENCE', '[0.1, 0.11]') + '\n启动定时器 = other\n')
            self.assertEqual(check_timer_calls(shadow, source, None)['status'], 'not_checked')
            long_list = checked(str(list(range(101))))
            self.assertEqual(long_list['diagnostics'][0]['code'], 'graph.timer.sequence_limit')
            source.write_text(template.replace('SEQUENCE', '[0.1, 0.11]'), encoding='utf-8')
            report = check(source)
            self.assertEqual(report['status'], 'failed')
            d, = report['diagnostics']
            self.assertEqual((d['code'], d['port'], d['line']), ('graph.timer.interval', '定时器序列', 12))
            self.assertEqual({s['source_version'] for s in d['sources']}, {'7.1', '7.2'})
            self.assertTrue(all(s['official_url'].endswith('mhufb90zbnts') for s in d['sources']))
            write_json(root / 'graphs.json', {'schema': 1, 'graphs': [{'source': source.name}], 'formats': ['gia']})
            write_json(root / 'job.json', {'schema': 2, 'graphs': {'spec': 'graphs.json'}})
            with self.assertRaises(ProductionError) as failure:
                produce(root / 'job.json', root / 'out')
            self.assertEqual(failure.exception.diagnostics[0]['code'], 'graph.timer.interval')
            self.assertFalse((root / 'out').exists())
            source.write_text(template.replace('SEQUENCE', '[0.0, 0.03, 0.10]'), encoding='utf-8')
            result = compile_graph(source, root / 'accepted', gia_only=True)
            self.assertEqual(result['graphs'], 1)
            report = read_json(root / 'accepted/build-report.json')
            self.assertEqual(report['timer_sequences']['official_timer_test']['status'], 'passed')
            self.assertTrue(read_json(root / 'accepted/models/model_0.json'))
            self.assertTrue(list((root / 'accepted/gia').glob('*.gia')))

    def test_shape_drawing_as_fit_input_and_animated_layer(self):
        from miliastra.assets.pipeline import procedural
        from portable_delivery import collect

        drawing = {'schema': 1, 'size': [8, 8], 'shapes': [
            {'kind': 'rect', 'box': [1, 1, 6, 6], 'color': [40, 150, 170, 255]},
            {'kind': 'ellipse', 'box': [2, 2, 5, 5], 'color': [255, 204, 80, 128]},
            {'kind': 'line', 'points': [1, 5, 6, 2], 'width': 1, 'color': [250, 247, 231, 255]},
        ]}
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / 'project'
            project.mkdir()
            source, spec, manifest, job = (project / name for name in
                                           ('drawing.json', 'fit.json', 'layers.json', 'job.json'))
            source.write_text(json.dumps(drawing, indent=2), encoding='utf-8')
            write_json(spec, {'schema': 2, 'budget': 64, 'max_total_controls': 64})
            reference = procedural(drawing)
            direct = build(source, spec, project / 'direct')
            self.assertEqual(direct['layers'][0]['source_format'], 'miliastra-shapes-v1')
            with Image.open(project / 'direct/image/preview.png') as rendered:
                self.assertEqual(rendered.tobytes(), reference.tobytes())

            reference.save(project / 'base.png')
            write_json(manifest, {'schema': 1, 'layers': [{'name': 'base', 'source': 'base.png'},
                                                        {'name': 'glint', 'source': source.name}]})
            write_json(spec, {'schema': 2, 'budget': 64, 'max_total_controls': 64,
                              'mount': {'template_index': 1, 'width': 8, 'height': 8},
                              'motion': {'container_template_index': 2, 'tracks': {'glint': [[0, 0, 0], [1, 2, 0]]}}})
            layers = build(manifest, spec, project / 'layered')
            base, glint = layers['layers']
            self.assertEqual(glint['source_shapes'], 3)
            self.assertEqual(base['controls'], glint['controls'])
            self.assertEqual(layers['mount']['controls'], base['controls'] + glint['controls'] + 1)
            self.assertLessEqual(layers['mount']['controls'], 64)

            write_json(job, {'schema': 2, 'assets': [{'kind': 'fit', 'name': p.stem, 'source': p.name,
                                                       'spec': spec.name} for p in (source, manifest)]})
            _, _, files, configs, _, _ = collect(job, {}, snapshot_root=temp)
            self.assertIn(source, files)
            self.assertNotIn(source, configs)  # no references to rewrite inside the drawing
            self.assertIn(manifest, configs)
            write_json(source, {**drawing, 'size': [513, 512]})
            with self.assertRaisesRegex(ValueError, '262144'):
                build(source, spec, project / 'too-large')
            self.assertFalse((project / 'too-large').exists())

    def test_native_ellipse_inspection_and_comparison(self):
        from miliastra.assets.core import ASSET_GENERATOR
        from miliastra.assets.fit_geimg import rasterize
        from miliastra.assets.inspection import difference, inspect

        size = [8, 8]
        colors = [[255, 0, 0, 255], [0, 0, 255, 128]]
        # The first unrotated bounding box extends past x=0. After rotation, its ink fits.
        rows = [[-1, 3, 6, 2, 1, -90], [1, 3, 4, 2, 2, 30]]
        payload = {'schema': 2, 'generator': ASSET_GENERATOR, 'target': 'native-ellipses',
                   'grid_size': size, 'controls': 2, 'control_budget': {'limit': 2},
                   'data': {'w': 8, 'h': 8, 'palette': colors, 'ellipses': rows}}
        with tempfile.TemporaryDirectory() as td:
            path, modified, png = (Path(td) / name for name in ('asset.json', 'changed.json', 'reference.png'))
            write_json(path, payload)
            rasterize({'format': 'geimg-shapes', 'format_version': 1, 'space': 'source_image_pixels',
                       'shapes': [{'t': 'ellipse', 'x': 2, 'y': 4, 'rx': 3, 'ry': 1, 'a': math.pi / 2,
                                   'rgba': colors[0]},
                                  {'t': 'ellipse', 'x': 3, 'y': 4, 'rx': 2, 'ry': 1, 'a': -math.pi / 6,
                                   'rgba': colors[1]}]}, size, 64).save(png)
            report = inspect(path)
            self.assertEqual(report['checks']['control_budget'], {'status': 'passed', 'limit': 2, 'actual': 2})
            self.assertEqual((report['raster'], report['host']), ('software_ellipse_reference', 'not_checked'))
            self.assertNotIn('rgba_sha256', difference(path, png)['changes'])
            write_json(modified, {**payload, 'data': {**payload['data'], 'ellipses': rows[::-1]}})
            self.assertIn('rgba_sha256', difference(path, modified)['changes'])
            write_json(modified, {**payload, 'control_budget': {'limit': 1}})
            self.assertEqual(difference(path, modified)['status'], 'failed')
            write_json(modified, {k: v for k, v in payload.items() if k != 'control_budget'})
            self.assertEqual(inspect(modified)['checks']['control_budget']['status'], 'not_checked')
            for overrides in ({'ellipses': [[-1, 3, 6, 2, 1, 0]]}, {'ellipses': [[1, 2, 2, 2, 0, 0]]},
                              {'palette': [[256, 0, 0, 255]]}, {'w': 9}, {'ellipses': rows[:1]}):
                with self.subTest(overrides=overrides):
                    write_json(modified, {**payload, 'data': {**payload['data'], **overrides}})
                    with self.assertRaises(ValueError):
                        inspect(modified)

    def test_asset_budget_uses_the_tighter_scope_and_simultaneous_copies(self):
        from miliastra.assets.pipeline import available_controls, generate, preview
        from miliastra.assets.inspection import inspect

        context = {'screen_used': 9800, 'group_used': 900, 'reserve': 16, 'instances': 2}
        self.assertEqual(available_controls(None, context)['limit'], 42)
        self.assertEqual(available_controls(20, context)['limit'], 20)
        example = {'screen_budget': 160, 'screen_used': 48, 'reserve': 16}
        self.assertEqual(available_controls(None, example)['limit'], 96)
        self.assertEqual(available_controls(None, {**example, 'instances': 2})['limit'], 48)
        self.assertEqual(available_controls(None, {'screen_used': 2000, 'instances': 2})['limit'], 4000)
        self.assertEqual(available_controls(None, {**context, 'reserve': 180})['limit'], 0)
        for invalid in ({'group_used': 3}, {'screen_used': True}, {**context, 'instances': 0},
                        {**context, 'group_used': 1001}, {'screen_used': 10001}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                available_controls(None, invalid)
        with self.assertRaises(ValueError):
            available_controls(10001, None)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = PLUGIN / 'samples/creator-demos/png/checkpoint-marker.png'
            reviewed = preview(source, root / 'reviewed', control_context=context)
            chosen = reviewed['recommendations'][0]
            result = generate(source, root / 'mounted', from_preview=root / 'reviewed/report.json',
                              candidate=chosen, template_index=123)
            self.assertLessEqual(result['mount']['controls'], 42)
            self.assertEqual(result['control_budget']['added_at_peak'], result['controls'] * 2)
            self.assertEqual(inspect(root / 'mounted/asset.json')['checks']['control_budget']['limit'], 42)
            full = preview(source, root / 'full', control_context={'screen_used': 10000})
            self.assertEqual(full['recommendations'], [])
            self.assertEqual(full['checks']['search']['status'], 'failed')

    def test_reviewed_asset_cli_rejects_a_manual_target_before_reading_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            command = [sys.executable, '-B', '-X', 'utf8', str(PLUGIN / 'scripts/qianxing.py'),
                       'assets', 'generate']
            result = subprocess.run(
                [*command, '--target', 'rectangles', '--from-preview', 'review.json',
                 '--candidate', 'adaptive-rects', '--out', 'delivery'],
                cwd=root, capture_output=True, encoding='utf-8', timeout=30,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn('--target {auto,rectangles,text} | --from-preview REPORT',
                          ' '.join(result.stderr.split()))
            self.assertIn('--from-preview: not allowed with argument --target', result.stderr)
            self.assertFalse((root / 'delivery').exists())

    def test_text_review_distinguishes_export_only_data_from_mountable_rows(self):
        from miliastra.assets.pipeline import generate, preview

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'badge.png'
            Image.new('RGBA', (32, 32), (30, 40, 120, 255)).save(source)
            report = preview(source, root / 'tight', target='text', max_controls=1)
            self.assertEqual(report['recommendations'], [])
            self.assertEqual(report['checks']['search']['status'], 'failed')
            legacy = root / 'square'
            generate(source, legacy, from_preview=root / 'tight/report.json', candidate='minimum-grid')
            self.assertIn('■', (legacy / 'data.lua').read_text(encoding='utf-8'))

            # Replay the pre-cutoff format, where soft alpha was implicit.
            Image.new('RGBA', (8, 8), (30, 40, 120, 48)).save(source)
            report = preview(source, root / 'soft', target='text', max_controls=8, alpha_min=1)
            row = next(r for r in report['candidates'] if r['name'] == 'rgba-rows')
            self.assertEqual(row['error'], 0)
            row['parameters'].pop('alpha_min')
            write_json(root / 'older.json', report)
            replay = generate(source, root / 'mounted', from_preview=root / 'older.json',
                              candidate='rgba-rows', template_index=123)
            self.assertEqual(replay['mount']['controls'], 8)

    def test_text_preview_keeps_mountable_rows_when_colors_is_set(self):
        from miliastra.assets.pipeline import generate, preview

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'badge.png'
            image = Image.new('RGBA', (24, 24), (0, 0, 0, 0))
            for x in range(24):
                for y in range(6, 18):
                    image.putpixel((x, y), (10 * x, 200 - 5 * y, 90, 255))
            image.save(source)
            report = preview(source, root / 'review', target='text', colors=32, max_controls=64)
            self.assertIn('rgba-rows', report['recommendations'])
            codes = {item['code'] for item in report['diagnostics']}
            self.assertIn('asset_text_colors_ignored', codes)
            self.assertNotIn('asset_search_no_candidate', codes)
            mounted = generate(source, root / 'mounted', from_preview=root / 'review/report.json',
                               candidate='rgba-rows', template_index=123)
            self.assertLessEqual(mounted['mount']['controls'], 64)

            comparison = preview(source, root / 'compare', target='compare', colors=32, max_controls=64)
            self.assertEqual(set(comparison['by_template']), {'image', 'textbox'})
            self.assertEqual(comparison['by_template']['textbox'], 'rgba-rows')
            self.assertIn('asset_text_colors_ignored', {d['code'] for d in comparison['diagnostics']})
            selected = generate(source, root / 'selected', from_preview=root / 'compare/report.json',
                                candidate=comparison['by_template']['textbox'], template_index=123)
            self.assertEqual(selected['mount']['controls'], mounted['mount']['controls'])

    def test_trial_budget_cannot_authorize_a_mount(self):
        from miliastra.assets.inspection import inspect
        from miliastra.assets.pipeline import generate, preview

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = PLUGIN / 'samples/creator-demos/png/kingfisher.png'
            trial = preview(source, root / 'trial', display=(48, 48))
            budget = trial['checks']['budget']
            self.assertIsNone(budget['limit'])
            chosen = trial['recommendations'][0]
            self.assertTrue(all(row['controls'] <= budget['trial_limit'] for row in trial['candidates']
                                if row['name'] in trial['recommendations']))
            report = root / 'trial/report.json'
            with self.assertRaisesRegex(ValueError, '可新增'):
                generate(source, root / 'blocked', from_preview=report, candidate=chosen, template_index=123)
            self.assertFalse((root / 'blocked').exists())
            generate(source, root / 'offline', from_preview=report, candidate=chosen)
            self.assertEqual(inspect(root / 'offline/asset.json')['checks']['control_budget']['status'], 'not_checked')

    def test_shared_budget_can_reproduce_an_icon_above_default_search_budget(self):
        from miliastra.assets import batch, pipeline

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / 'badge.png'
            image = Image.new('RGBA', (20, 20))
            image.putdata([(x * 10, y * 10, 140, 180) for y in range(20) for x in range(20)])
            image.save(path)
            with patch.object(pipeline, 'MAX_GRID_PIXELS', 128):
                self.assertEqual(pipeline.prepare_source(path, step=None)[1], (10, 10))
                with self.assertRaisesRegex(ValueError, 'Grid'):
                    pipeline.prepare_source(path, step=1)
            spec = root / 'batch.json'
            write_json(spec, {'schema': 1, 'max_controls': 400, 'assets': [{'key': 'badge', 'source': path.name}]})
            review = batch.preview(spec, root / 'review')
            self.assertEqual(review['assets'][0]['selected']['name'], 'lossless-rgba')
            self.assertEqual(review['assets'][0]['selected']['controls'], 400)
            batch.generate(root / 'review/report.json', root / 'built')
            with Image.open(root / 'built/badge/preview.png') as result:
                self.assertEqual(result.tobytes(), image.tobytes())
            # The same preview/generate entries take a multi-asset list.
            with redirect_stdout(io.StringIO()):
                self.assertEqual(pipeline.main(['preview', str(spec), '--out', str(root / 'cli-review')]), 0)
                self.assertEqual(pipeline.main(['generate', '--from-preview', str(root / 'cli-review/report.json'),
                                                '--out', str(root / 'cli-built')]), 0)
            self.assertTrue((root / 'cli-built/data.json').exists())

    def test_adaptive_rectangles_score_the_pixels_delivered_in_lua(self):
        from PIL import ImageChops, ImageStat
        from lua_host import lua_execute
        from miliastra.assets.pipeline import generate, preview

        source = PLUGIN / 'samples/creator-demos/png/checkpoint-marker.png'
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            report = preview(source, root / 'trial', max_controls=20, display=(144, 144))
            rows = {row['name']: row for row in report['candidates']}
            row = rows['adaptive-rects']
            self.assertEqual(report['recommendations'][0], row['name'])
            self.assertLess(row['error'], rows['grid-25']['error'] / 2)
            self.assertLessEqual(row['controls'], 20)
            generate(source, root / 'chosen', from_preview=root / 'trial/report.json', candidate=row['name'])
            lua = lua_execute((root / 'chosen/data.lua').read_text(encoding='utf-8'))
            rebuilt = Image.new('RGBA', (lua.w, lua.h))
            for index in range(1, lua.maxRects + 1):
                x, y, w, h, color = [lua.rects[index][i] for i in range(1, 6)]
                rebuilt.paste(tuple(lua.palette[color][i] for i in range(1, 5)), (x, y, x + w, y + h))
            with Image.open(root / 'chosen/preview.png') as saved:
                self.assertEqual(saved.tobytes(), rebuilt.tobytes())
            with Image.open(root / 'trial/source.png') as reference:
                displayed = rebuilt.convert('RGBa').resize(reference.size, Image.Resampling.BOX)
                delta = ImageChops.difference(reference.convert('RGBa'), displayed)
                mse = sum(ImageStat.Stat(delta).sum2) / (4 * 255**2 * 144**2)
            self.assertAlmostEqual(mse, row['error'])

    def test_adaptive_rectangles_keep_translucency_and_honor_palette_limit(self):
        from miliastra.assets.core import adaptive_rectangles
        from miliastra.assets.pipeline import preview

        image = Image.new('RGBA', (24, 5))
        image.paste((250, 20, 0, 192), (0, 1, 4, 4))
        image.paste((0, 30, 245, 160), (7, 0, 23, 5))
        actual, data, count = adaptive_rectangles(image, 2, 2)
        self.assertEqual(count, 2)
        self.assertEqual(actual.convert('RGBa').tobytes(), image.convert('RGBa').tobytes())
        self.assertEqual(sorted(rgba[3] for rgba in data['palette']), [160, 192])
        _, reduced, count = adaptive_rectangles(image, 2, 1)
        self.assertEqual(len(reduced['palette']), 1)
        self.assertEqual(count, 2)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'glow.png'
            Image.new('RGBA', (8, 8), (0, 255, 0, 48)).save(source)
            trial = preview(source, root / 'rgba')
            self.assertIn('adaptive-rects', trial['recommendations'])
            best = next(row for row in trial['candidates'] if row['name'] == 'adaptive-rects')
            self.assertEqual((best['controls'], best['error']), (1, 0))
            self.assertEqual(preview(source, root / 'cutoff', alpha_min=128)['recommendations'], [])

    def test_contour_budget_replays_disjoint_lua_rectangles_at_the_scored_size(self):
        from PIL import ImageChops, ImageStat
        from lua_host import lua_execute
        from miliastra.assets.pipeline import generate, preview

        source = PLUGIN / 'samples/creator-demos/png/kingfisher.png'
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            trial = preview(source, root / 'review', max_controls=240, display=(96, 96))
            rows = {row['name']: row for row in trial['candidates']}
            fitted = rows['contour-rects']
            self.assertEqual(fitted['grid_size'], [96, 96])
            self.assertLessEqual(fitted['controls'], 240)
            self.assertLess(fitted['error'], rows['adaptive-rects']['error'] * .8)
            self.assertGreater(fitted['error'], 0)
            review_path = root / 'review/report.json'
            for candidate in ('adaptive-rects', 'contour-rects'):
                generate(source, root / candidate, from_preview=review_path, candidate=candidate)
            lua = lua_execute((root / 'contour-rects/data.lua').read_text(encoding='utf-8'))
            self.assertEqual(lua.maxRects, fitted['controls'])
            rendered = Image.new('RGBA', (lua.w, lua.h))
            for i in range(1, lua.maxRects + 1):
                x, y, width, height, swatch = (lua.rects[i][j] for j in range(1, 6))
                box = (x, y, x + width, y + height)
                self.assertIsNone(rendered.crop(box).getbbox())
                rendered.paste(tuple(lua.palette[swatch][j] for j in range(1, 5)), box)
            with Image.open(root / 'contour-rects/preview.png') as exported, Image.open(source) as original:
                self.assertEqual(exported.tobytes(), rendered.tobytes())
                target = original.convert('RGBa').resize(rendered.size, Image.Resampling.BOX)
                delta = ImageChops.difference(rendered.convert('RGBa'), target)
                self.assertAlmostEqual(sum(ImageStat.Stat(delta).sum2) / (4 * 255**2 * lua.w * lua.h), fitted['error'])
            exact = preview(source, root / 'exact', width=96, height=96, display=(96, 96), max_controls=3350)
            match = next(r for r in exact['candidates'] if r['name'] == 'lossless-rgba')
            self.assertEqual((match['controls'], match['error']), (3350, 0))
            self.assertNotIn('contour-rects', [r['name'] for r in exact['candidates']])

    def test_exact_rgba_replays_the_display_grid_with_original_color_and_soft_alpha(self):
        from miliastra.assets.pipeline import generate, preview

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / 'painting.png'
            image = Image.new('RGBA', (52, 41))
            image.putdata([((5*x + y) % 256, (9*y + x) % 256, (13*x + y) % 256, (17*y + x) % 256)
                           for y in range(image.height) for x in range(image.width)])
            image.save(source)
            size = (26, 21)
            report = preview(source, root / 'trial', max_controls=600, display=size)
            row = next(row for row in report['candidates'] if row['name'] == 'lossless-rgba')
            self.assertEqual(report['recommendations'][0], row['name'])
            self.assertEqual(row['error'], 0)
            self.assertEqual(row['grid_size'], list(size))
            generated = generate(source, root / 'output', from_preview=root / 'trial/report.json', candidate=row['name'])
            self.assertEqual(generated['controls'], row['controls'])
            colors = read_json(root / 'output/asset.json')['data']['palette']
            self.assertGreater(len(colors), 256)
            with Image.open(root / 'output/preview.png') as actual:
                reference = image.convert('RGBa').resize(size, Image.Resampling.BOX)
                self.assertEqual(reference.tobytes(), actual.convert('RGBa').tobytes())
                with Image.open(root / 'trial/source.png') as source_preview:
                    self.assertEqual(actual.tobytes(), source_preview.tobytes())
            for i, options in enumerate(({'colors': 8}, {'alpha_min': 180}, {'step': 2}, {'max_controls': 4})):
                limited = preview(source, root / f'limited-{i}', display=size, **options)
                self.assertNotIn('lossless-rgba', [r['name'] for r in limited['candidates']])
                if 'max_controls' not in options:
                    self.assertNotIn('contour-rects', [r['name'] for r in limited['candidates']])

    def test_asset_generation_verifies_reviewed_controls_and_preview_pixels(self):
        from authoring_io import DiagnosticError, sha_file
        from miliastra.assets.pipeline import generate, preview

        with tempfile.TemporaryDirectory(prefix='miliastra asset preview ') as temporary:
            root = Path(temporary)
            source = root / 'image.png'
            Image.new('RGBA', (12, 12), (180, 30, 60, 255)).save(source)
            preview_dir = root / 'preview'
            report = preview(source, preview_dir)
            report_path = preview_dir / 'report.json'
            row = report['candidates'][0]
            self.assertEqual((row['name'], row['controls']), ('original', 1))
            generate(source, root / 'accepted', from_preview=report_path, candidate='original')
            self.assertEqual(sha_file(root / 'accepted/preview.png'), row['preview_sha256'])

            row['parameters']['width'] = 3
            write_json(report_path, report)
            with self.assertRaisesRegex(DiagnosticError, '与试算候选不一致'):
                generate(source, root / 'changed', from_preview=report_path, candidate='original')
            self.assertFalse((root / 'changed').exists())

            row.pop('preview_sha256')
            write_json(report_path, report)
            generate(source, root / 'legacy', from_preview=report_path, candidate='original')
            row['controls'] = 2
            write_json(report_path, report)
            with self.assertRaisesRegex(DiagnosticError, '与试算候选不一致'):
                generate(source, root / 'changed', from_preview=report_path, candidate='original')
            self.assertFalse((root / 'changed').exists())

    def test_compiler_settings_load_without_loading_graph_validators(self):
        probe = """
import sys
import engine
from engine.configs.settings import settings

assert "engine.validate.api" not in sys.modules
assert engine.settings is settings
assert set(engine.__all__).issubset(dir(engine))
from engine import *
from engine.validate.api import validate_files as implementation
assert validate_files is implementation
"""
        result = subprocess.run(
            [sys.executable, '-B', '-X', 'utf8', '-c', probe],
            cwd=PLUGIN / 'vendor/ayaya', capture_output=True, text=True, encoding='utf-8',
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_static_project_resources_compile_and_write_back(self):
        from miliastra.native.core import get, model
        from miliastra.native.signals import audit_gia_signals, declared_ports
        from node_build import build as compile_graphs

        runtime = PLUGIN / 'vendor/ayaya'
        extension_root = runtime / 'private_extensions'
        seed = extension_root / 'ugc_file_tools/builtin_resources/seeds/ingame_save_structs_bootstrap.gil'
        original_seed = seed.read_bytes()
        source = '''"""
graph_id: static_definition_graph
graph_name: StaticDefinitionGraph
graph_type: server
"""
from app.runtime.engine.graph_prelude_server import *

class StaticDefinitionGraph:
    def __init__(self, game, owner_entity):
        self.game = game
        self.owner_entity = owner_entity
    def on_实体创建时(self, 事件源实体, 事件源GUID):
        发送信号(self.game, 信号名="NeutralDefinitionSignal", number=3, label="hello")
    def register_handlers(self):
        return
'''
        with tempfile.TemporaryDirectory(prefix='miliastra static resources ') as temporary:
            root = Path(temporary)
            resources = root / 'resources/管理配置'
            signal = resources / '信号/signal.py'
            basic = resources / '结构体定义/基础结构体/basic.py'
            ingame = resources / '结构体定义/局内存档结构体/save.py'
            for path in (signal, basic, ingame):
                path.parent.mkdir(parents=True, exist_ok=True)
            signal.write_text(
                'NAME = "NeutralDefinitionSignal"\nSIGNAL_ID: str = NAME\n'
                'PARAMS = [{"name": "number", "parameter_type": "整数"}, '
                '{"name": "label", "parameter_type": "字符串"}]\n'
                'SIGNAL_PAYLOAD = {"signal_name": NAME, "parameters": PARAMS}\n',
                encoding='utf-8',
            )
            for path, identity, name in (
                (basic, '200001', 'StaticBasicFixture'), (ingame, '200002', 'StaticSaveFixture'),
            ):
                payload = {
                    'type': 'Struct', 'struct_name': name, 'struct_ype': 'basic',
                    'fields': [{'field_name': 'value', 'param_type': '整数', 'default_value': {'value': 0}}],
                }
                path.write_text(
                    f'IDENTITY = {identity!r}\nSTRUCT_ID: str = IDENTITY\n'
                    f'STRUCT_TYPE = "basic"\nBODY = {payload!r}\nSTRUCT_PAYLOAD = BODY\n',
                    encoding='utf-8',
                )
            original_sources = {path: path.read_bytes() for path in (signal, basic, ingame)}
            (root / 'graph.py').write_text(source, encoding='utf-8')
            spec = root / 'build.json'
            write_json(spec, {
                'schema': 1, 'graphs': [{'source': 'graph.py'}],
                'formats': ['gia'], 'project_resources': 'resources',
            })
            output = root / 'compiled'
            runtime_before = inventory(runtime)
            with patch('shutil.copytree', wraps=shutil.copytree) as copy:
                self.assertEqual(compile_graphs(spec, output)['graphs'], 1)
                self.assertFalse(any(Path(call.args[0]).resolve() == runtime
                                     for call in copy.call_args_list))
            self.assertEqual(inventory(runtime), runtime_before)
            artifact, = (output / 'gia').glob('*.gia')
            graph = model(artifact.read_bytes())
            issues, unknown, declarations = audit_gia_signals(graph)
            self.assertFalse(issues or unknown)
            self.assertEqual({row['role'] for row in declarations.values()}, {1, 2, 7})
            definition, = [key for key, row in declarations.items() if row['role'] == 1]
            self.assertEqual(declarations[definition]['name'], 'NeutralDefinitionSignal')
            ports = declared_ports(graph['definitions'][definition])
            self.assertEqual([get(ports[3, index], 1) for index in (0, 1)], [b'number', b'label'])

            with patch.object(sys, 'path', [str(runtime), str(extension_root), *sys.path]), \
                    patch('runpy.run_path', side_effect=AssertionError('Resource definition executed as Python')):
                from ugc_file_tools.project_archive_importer import ingame_save_structs_importer as save_import
                from ugc_file_tools.project_archive_importer.struct_definitions_importer_parts import importer as basic_import
                from ugc_file_tools.signal_writeback import gia_export

                project = root / 'resources'
                basic_output, final = root / 'basic.gil', root / 'final.gil'

                def write_basic(destination):
                    with patch.object(basic_import, 'resolve_output_file_path_in_out_dir', return_value=destination):
                        return basic_import.import_struct_definitions_from_project_archive_to_gil(
                            project_archive_path=project, input_gil_file_path=seed,
                            output_gil_file_path=destination,
                            options=basic_import.StructImportOptions(mode='merge', include_struct_ids=['200001']),
                        )

                def write_ingame(destination):
                    with patch.object(save_import, 'resolve_output_file_path_in_out_dir', return_value=destination):
                        return save_import.import_ingame_save_structs_from_project_archive_to_gil(
                            project_archive_path=project, input_gil_file_path=basic_output,
                            output_gil_file_path=destination,
                            options=save_import.IngameSaveStructImportOptions(mode='merge', include_struct_ids=['200002']),
                        )

                self.assertEqual(len(write_basic(basic_output)['added_struct_ids']), 1)
                self.assertEqual(write_ingame(final)['added_struct_names'], ['StaticSaveFixture'])
                bodies = [get(row, 1) for row in model(final.read_bytes())['structs']]
                definitions = {get(body, 501): get(body, 2, 0) for body in bodies}
                self.assertIn(b'StaticBasicFixture', definitions)
                self.assertNotEqual(definitions[b'StaticBasicFixture'], 2)
                self.assertEqual(definitions[b'StaticSaveFixture'], 2)
                self.assertEqual(seed.read_bytes(), original_seed)
                self.assertEqual({path: path.read_bytes() for path in original_sources}, original_sources)

                rejected = root / 'rejected.gil'
                for path, field, action in (
                    (signal, 'SIGNAL_PAYLOAD', lambda: gia_export.collect_basic_signal_py_records(
                        project_archive_path=project
                    )),
                    (basic, 'STRUCT_PAYLOAD', lambda: write_basic(rejected)),
                    (ingame, 'STRUCT_TYPE', lambda: write_ingame(rejected)),
                ):
                    with self.subTest(definition=path.name):
                        lines = path.read_text(encoding='utf-8').splitlines()
                        lines = [f'{field} = UNDEFINED_CONSTANT' if line.startswith(field + ' = ') else line
                                 for line in lines]
                        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
                        with self.assertRaisesRegex(ValueError, rf'{path.name}.*{field}'):
                            action()
                        self.assertFalse(rejected.exists())
                        path.write_bytes(original_sources[path])

    def test_gil_bound_fit_creates_reviewed_mount(self):
        from joint_simulator import script_from_gil
        from level_authoring import compile_spec
        from miliastra.native.changes import apply_plan, plan
        from portable_delivery import collect
        from production_core import produce

        sample = PLUGIN / 'samples/creator-demos/png'
        png = sample / 'checkpoint-marker.png'
        with tempfile.TemporaryDirectory(prefix='miliastra mounted fit ') as temporary:
            root = Path(temporary)
            existing = 'function OnStart() end\n'
            (root / 'existing.lua').write_bytes(existing.encode('utf-8'))
            raw, initial = compile_spec({
                'schema': 'miliastra-level-spec/v1', 'id': 'existing', 'map_size': [2, 2],
                'root_script': 'existing.lua',
                'scripts': [{'name': 'existing.lua', 'source': 'existing.lua'}],
                'templates': [{'name': 'MarkerRect', 'kind': 'image', 'size': [24, 24]},
                              {'name': 'WrongKind', 'kind': 'container', 'size': [24, 24]}],
            }, root)
            gil = root / 'original.gil'
            gil.write_bytes(raw)
            control = min(row['control_guid'] for row in initial['script_bindings'])
            source_sha = sha(raw)
            config = read_json(sample / 'fit.json')
            config['mount'] = {'gil': gil.name, 'sha256': source_sha,
                               'control': control, 'template': 'MarkerRect', 'width': 144, 'height': 144}
            fit_file, fit_output = root / 'fit.json', root / 'fitted'
            for patch, message in (
                ({'sha256': '0' * 64}, '关卡摘要已变化'),
                ({'control': 'Root'}, '挂载控件须唯一匹配'),
                ({'template': 'WrongKind'}, '图片模板须有唯一'),
            ):
                write_json(fit_file, {**config, 'mount': {**config['mount'], **patch}})
                with self.assertRaisesRegex(ValueError, message):
                    build(png, fit_file, fit_output)
                self.assertFalse(fit_output.exists())
            write_json(fit_file, config)
            result = build(png, fit_file, fit_output)
            mount = result['mount']
            self.assertEqual(mount['gil_binding']['control_guid'], control)
            self.assertEqual(mount['gil_binding']['template_index'], initial['template_indices']['MarkerRect'])
            self.assertEqual(result['inputs'][str(gil)], source_sha)
            self.assertEqual(mount['preview_binding'], 'explicit_software_template')
            self.assertEqual(read_json(fit_output / 'beyond.json')['scripts'][0]['sha256'], mount['sha256'])
            self.assertGreater(sum(layer['controls'] for layer in result['layers']), 0)
            self.assertLessEqual(sum(layer['controls'] for layer in result['layers']), 20)

            mapping = 'marker.lua'
            attach = {'op': 'bind_client_lua', 'control_guid': control, 'mapping': mapping,
                      'source': 'fitted/mounted.lua', 'fit_catalog': 'fitted/catalog.json'}
            patch = {'schema': 2, 'base_sha256': source_sha, 'allowed_top_level_fields': [9, 50],
                     'operations': [attach]}
            sealed = plan(raw, patch, root, root)
            self.assertEqual(set(sealed['inputs']), {'@input:0', '@input:0:fit_catalog'})
            edited, report = apply_plan(raw, sealed, root)
            self.assertTrue(report['protected_fields_unchanged'])
            self.assertEqual({int(row['key']) for row in sealed['difference']['top_level_fields']}, {9, 50})
            self.assertEqual(gil.read_bytes(), raw)
            embedded, after = script_from_gil(edited, mapping)
            self.assertEqual(sha(embedded.encode('utf-8')), mount['sha256'])
            self.assertEqual(script_from_gil(edited, 'existing.lua')[0], existing)
            script = next(row for row in after['scripts'] if row['name'] == mapping)
            self.assertIn({'control_guid': control, 'control_name': mount['gil_binding']['control_name'],
                           'script_guid': script['id'], 'mapping_found': True}, after['script_bindings'])
            with self.assertRaisesRegex(ValueError, '脚本映射已存在'):
                plan(raw, {**patch, 'operations': [{**attach, 'mapping': 'existing.lua'}]}, root, root)

            input_image = root / png.name
            shutil.copyfile(png, input_image)
            patch_file, job_file, delivered = root / 'patch.json', root / 'job.json', root / 'delivered'
            write_json(patch_file, {**patch, 'operations': [
                {'op': 'bind_client_lua', 'mapping': mapping, 'source': '@asset:marker'},
            ]})
            write_json(job_file, {
                'schema': 2, 'assets': [{'name': 'marker', 'kind': 'fit', 'source': input_image.name,
                                          'spec': fit_file.name}],
                'native': {'base': gil.name, 'spec': patch_file.name},
            })
            _, _, _, configs, bindings, _ = collect(job_file, {})
            self.assertEqual(configs[fit_file][0], 'fit_spec')
            self.assertTrue(any(path == fit_file and key == 'gil' and value == gil
                                for path, _, key, value in bindings))
            produce(job_file, delivered)
            final = (delivered / 'level.gil').read_bytes()
            self.assertEqual(final, edited)
            self.assertEqual(gil.read_bytes(), raw)
            operation, = read_json(delivered / 'native-report.json')['operations']
            self.assertEqual(operation['control_guid'], control)
            self.assertEqual(operation['lua_sha256'], mount['sha256'])

            (fit_output / 'mounted.lua').write_text('function OnStart() end\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'plan input digest changed'):
                apply_plan(raw, sealed, root)

    def test_checkpoint_marker_sample_mounts_and_reuses_rectangles(self):
        from lua_host import LuaHost, LuaHostError
        from joint_simulator import script_from_gil
        from miliastra.assets.pipeline import generate
        from miliastra.client.assembly import assemble

        sample = PLUGIN / 'samples/creator-demos/png'
        mapping = 'checkpoint-marker.lua'
        source = (sample / mapping).read_bytes()
        unconfigured = 'local RECT_TEMPLATE_INDEX = 0'
        self.assertEqual(source.decode('utf-8').count(unconfigured), 1)
        stock_data = (sample / 'generated/data.lua').read_text(encoding='utf-8-sig').rstrip()
        with tempfile.TemporaryDirectory(prefix='miliastra checkpoint ') as temporary:
            root = Path(temporary)
            (root / 'marker-data.lua').write_text(
                '-- BEGIN MARKER DATA\nlocal MARKER = (function()\n' + stock_data +
                '\nend)()\n-- END MARKER DATA\n',
                encoding='utf-8', newline='\n',
            )
            renderer = sample / 'checkpoint-marker-render.lua'
            shutil.copyfile(renderer, root / renderer.name)
            assembled, _ = assemble({
                'schema': 2, 'modules': [{'name': 'ui', 'as': 'UI'}],
                'sources': [{'id': 'marker-data', 'source': 'marker-data.lua'},
                            {'id': 'marker-draw', 'source': renderer.name,
                             'requires': ['UI', 'marker-data']}],
            }, root)
            self.assertEqual(source, assembled.encode('utf-8'))
            spec_path = root / 'level.json'
            spec = {
                'schema': 'miliastra-level-spec/v1', 'id': 'checkpoint-marker',
                'map_size': [2, 2],
                'templates': [{'name': 'MarkerRect', 'kind': 'image', 'size': [24, 24]},
                              {'name': 'WrongKind', 'kind': 'container', 'size': [24, 24]}],
            }
            cli = [sys.executable, '-X', 'utf8', '-B', str(PLUGIN / 'scripts/qianxing.py')]

            def command(*args):
                result = subprocess.run(
                    [*cli, *map(str, args)], capture_output=True, encoding='utf-8', timeout=45,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return json.loads(result.stdout)

            def new_level(out):
                write_json(root / (out + '.json'), {'schema': 2, 'level': {'spec': spec_path.name}})
                command('produce', root / (out + '.json'), '--out', root / out)
                return root / out / 'level.gil', read_json(root / out / 'client-bindings.json')

            write_json(spec_path, spec)
            _, seed = new_level('templates')
            indices = {row['name']: row['template_guid'] for row in seed['templates']}
            index = indices['MarkerRect']
            configured = f'local RECT_TEMPLATE_INDEX = {index}'
            code = assembled.replace(unconfigured, configured, 1)
            (root / mapping).write_text(code, encoding='utf-8', newline='\n')
            write_json(spec_path, {**spec, 'root_script': mapping,
                                   'scripts': [{'name': mapping, 'source': mapping}]})
            level, _ = new_level('checkpoint-marker')
            embedded, bindings = script_from_gil(level.read_bytes(), mapping)
            self.assertEqual(embedded, code)
            self.assertEqual(bindings['diagnostics'], [])
            self.assertTrue(any(row['name'] == 'MarkerRect' and row['kind'] == 'image'
                                and row['template_guid'] == index and row['reciprocal_reference_verified']
                                for row in bindings['templates']))
            script_id, = [row['id'] for row in bindings['scripts'] if row['name'] == mapping]
            self.assertTrue(any(row['script_guid'] == script_id and row['mapping_found']
                                for row in bindings['script_bindings']))
            self.assertEqual(command('client', 'check', level, '--mapping', mapping)['checks']['syntax'], 'passed')
            startup = command('simulate', 'check', level, '--mapping', mapping)
            self.assertEqual(startup['live_controls'], 12)
            self.assertIn('检查点已创建 11 个矩形。', startup['logs'])

            templates = {row['template_guid']: {'name': row['name'], 'kind': row['kind']}
                         for row in bindings['templates']}

            def loaded_model(script):
                return LuaHost(script, mapping=mapping, templates=templates)

            tiles_query = ("local out={} for _,c in ipairs(script.object:GetChildren()) do "
                           "local x,y=c:GetAnchoredPosition() local w,h=c:GetSizeDelta() "
                           "out[#out+1]={id=c.id,alive=c.alive,active=c.active,visible=c.visible,prefab=c.prefabIndex,"
                           "x=x,y=y,w=w,h=h,color=c.imageColor} end return out")
            with loaded_model(embedded) as model:
                # Children list front to back, so the newest tile comes first; read them in creation order.
                tiles = sorted(model.evaluate(tiles_query), key=lambda tile: tile['id'])
                self.assertEqual(len(tiles), 11)
                asset = json.loads((sample / 'generated/asset.json').read_text(encoding='utf-8'))['data']
                raster = Image.new('RGBA', (144, 144))
                for tile, (x, y, w, h, color_index) in zip(tiles, asset['rects'], strict=True):
                    self.assertTrue(tile['active'] and tile['visible'])
                    self.assertEqual(tile['prefab'], index)
                    box = (72 + tile['x'] - tile['w'] / 2, 72 - tile['y'] - tile['h'] / 2,
                           72 + tile['x'] + tile['w'] / 2, 72 - tile['y'] + tile['h'] / 2)
                    self.assertEqual(box, (24 * x, 24 * y, 24 * (x + w), 24 * (y + h)))
                    packed = tile['color']  # the host packs colours as AARRGGBB
                    color = ((packed >> 16) & 255, (packed >> 8) & 255, packed & 255, (packed >> 24) & 255)
                    self.assertEqual(color, tuple(asset['palette'][color_index - 1]))
                    raster.paste(color, tuple(map(int, box)))
                with Image.open(sample / 'preview-grid-25.png') as preview:
                    self.assertEqual(raster.tobytes(), preview.convert('RGBA').tobytes())

                ids = [tile['id'] for tile in model.evaluate(tiles_query)]
                for _ in range(2):
                    model.lifecycle('OnDisable')
                    self.assertTrue(all(not tile['visible'] and tile['active'] for tile in model.evaluate(tiles_query)))
                    model.lifecycle('OnEnable')
                    visible = model.evaluate(tiles_query)
                    self.assertEqual([tile['id'] for tile in visible], ids)
                    self.assertTrue(all(tile['visible'] for tile in visible))
                model.lifecycle('OnDestroy')
                self.assertEqual(model.state()['live_controls'], 1)  # only the script's own root is left

            oversize = root / 'oversize'
            generate(sample / 'checkpoint-marker.png', oversize)
            oversized_data = (oversize / 'data.lua').read_text(encoding='utf-8').rstrip()
            for script, error in (
                (assembled, '填入 RECT_TEMPLATE_INDEX'),
                (assembled.replace(unconfigured, 'local RECT_TEMPLATE_INDEX = 1', 1), '无法实例化 MarkerRect'),
                (assembled.replace(unconfigured,
                                   f"local RECT_TEMPLATE_INDEX = {indices['WrongKind']}", 1),
                 'imageColor'),
                (embedded.replace(stock_data, oversized_data, 1), '超过示例预算'),
            ):
                with self.assertRaisesRegex(LuaHostError, error):
                    loaded_model(script)

    def test_fit_dimensions_before_decode(self):
        with tempfile.TemporaryDirectory(prefix='ugc fit ') as temporary:
            root = Path(temporary)
            allowed = root / 'limit.png'
            oversized = root / 'over-limit.png'
            Image.new('RGBA', (512, 512)).save(allowed)
            Image.new('RGBA', (513, 512)).save(oversized)
            spec = root / 'fit.json'
            write_json(spec, {'schema': 2, 'work': 1, 'max_controls': 2})
            build(allowed, spec, root / 'valid')
            self.assertTrue((root / 'valid/image/preview.png').is_file())

            original_load = PngImagePlugin.PngImageFile.load

            def deny_oversized_decode(image, *args, **kwargs):
                if image.size == (513, 512):
                    raise AssertionError('oversized image reached pixel decoding')
                return original_load(image, *args, **kwargs)

            layers = root / 'layers.json'
            write_json(layers, {'schema': 1, 'layers': [
                {'name': 'good', 'source': allowed.name},
                {'name': 'bad', 'source': oversized.name},
            ]})
            with patch.object(PngImagePlugin.PngImageFile, 'load', deny_oversized_decode):
                for source in (oversized, layers):
                    with self.subTest(source=source.name):
                        output = root / 'rejected'
                        with self.assertRaisesRegex(ValueError, r'over-limit\.png: 513x512 exceeds 262144'):
                            build(source, spec, output)
                        self.assertFalse(output.exists())
            with self.assertRaisesRegex(ValueError, '拟合配置须是 schema 2'):
                parameters({'schema': 3})
            with self.assertRaisesRegex(ValueError, 'schema 1 配置已停用.*--initial'):
                parameters({'schema': 1})

    def test_production_rejects_oversized_layer_without_output(self):
        from production_core import produce

        with tempfile.TemporaryDirectory(prefix='ugc production fit ') as temporary:
            root = Path(temporary)
            Image.new('RGBA', (513, 512)).save(root / 'over-limit.png')
            write_json(root / 'layers.json', {'schema': 1, 'layers': [{'name': 'oversized', 'source': 'over-limit.png'}]})
            write_json(root / 'fit.json', {'schema': 2, 'work': 1})
            job = root / 'job.json'
            write_json(job, {'schema': 2, 'assets': [
                {'kind': 'fit', 'name': 'neutral', 'source': 'layers.json', 'spec': 'fit.json'},
            ]})
            with self.assertRaisesRegex(ValueError, r'over-limit\.png: 513x512 exceeds 262144'):
                produce(job, root / 'production')
            self.assertFalse((root / 'production').exists())

    def test_residual_sampler_rounding_boundary(self):
        self.assertEqual(residual_index([0, 4, 4, 12, 12, 12], 1.0), 3)
        self.assertEqual(residual_index([0, 4, 4, 8], 0.5), 3)
        self.assertEqual(residual_index([0, 4, 4, 8], 0.0), 1)

    def test_lossless_fit_and_layer_order_with_one_work_step(self):
        base = Image.new('RGBA', (9, 7))
        base.paste((24, 63, 142, 170), (1, 1, 8, 6))
        detail = Image.new('RGBA', base.size)
        detail.paste((221, 201, 38, 210), (4, 0, 5, 7))
        detail.paste((252, 113, 84, 255), (1, 3, 8, 4))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, layer in [('base', base), ('detail', detail)]:
                layer.save(root / (name + '.png'))
            write_json(root / 'layers.json', {'schema': 1, 'layers': [
                {'name': 'base', 'source': 'base.png'}, {'name': 'detail', 'source': 'detail.png'},
            ]})
            write_json(root / 'fit.json', {'schema': 2, 'work': 1, 'budget': 3,
                                          'max_controls': 3, 'max_total_controls': 6,
                                          'mount': {'template_index': 1, 'width': 90, 'height': 70}})
            output = root / 'fit'
            result = build(root / 'layers.json', root / 'fit.json', output)
            self.assertTrue(result['quality']['target_reached'])
            self.assertEqual([row['controls'] for row in result['layers']], [1, 3])
            self.assertEqual((result['mount']['controls'], result['mount']['control_budget']), (4, 6))
            with Image.open(output / result['composite_preview']) as preview:
                self.assertEqual(preview.tobytes(), Image.alpha_composite(base, detail).tobytes())

            # The one remaining allowance belongs to the mounted asset as a whole.
            spec = read_json(root / 'fit.json')
            del spec['max_total_controls']
            spec.update(max_controls=2, work=64)
            write_json(root / 'fit.json', spec)
            shared = build(root / 'layers.json', root / 'fit.json', root / 'shared')
            self.assertEqual([row['control_budget'] for row in shared['layers']], [1, 1])
            self.assertEqual((shared['mount']['controls'], shared['mount']['control_budget']), (2, 2))

            del spec['max_controls']
            write_json(root / 'fit.json', spec)
            with self.assertRaisesRegex(ValueError, '可新增的控件数'):
                build(root / 'layers.json', root / 'fit.json', root / 'unknown')
            self.assertFalse((root / 'unknown').exists())
            spec['max_total_controls'] = 10001
            with self.assertRaisesRegex(ValueError, '单屏'):
                parameters(spec)
            spec['max_total_controls'] = 1500
            self.assertEqual(parameters(spec)['max_total_controls'], 1500)

            spec['max_total_controls'] = 0
            write_json(root / 'fit.json', spec)
            with self.assertRaisesRegex(ValueError, '可见图层至少需要一个'):
                build(root / 'layers.json', root / 'fit.json', root / 'empty-budget')
            Image.new('RGBA', base.size).save(root / 'blank.png')
            blank = build(root / 'blank.png', root / 'fit.json', root / 'blank')
            self.assertEqual((blank['mount']['controls'], blank['mount']['control_budget']), (0, 0))

    def test_fit_budget_and_resume(self):
        image = Image.new('RGBA', (12, 8), (55, 90, 130, 180))
        config = parameters({'schema': 2, 'shapes': ['line'], 'work': 80, 'budget': 8, 'seed': 19, 'max_controls': 6})
        one, one_image = fit(image, config, 'neutral')
        part, _ = fit(image, config, 'neutral', steps=17)
        self.assertEqual(part['work_done'], 17)
        resumed, resumed_image = fit(image, config, 'neutral', state=json.loads(json.dumps(part)))
        self.assertEqual(one, resumed)
        self.assertEqual(one_image.tobytes(), resumed_image.tobytes())
        self.assertGreater(one['history'][-1][1], 0)
        self.assertTrue(all(cost <= 6 for _, cost in one['history']))

    def test_geimg_motion_uses_existing_controls_and_source_coordinates(self):
        from lua_host import LuaHost
        from miliastra.assets.fit_geimg import rasterize
        from miliastra.assets.fit_mount import layer_motion

        sample = PLUGIN / 'samples/creator-demos/png/beacon-motion'
        glint = read_json(sample / 'glint.json')
        with self.assertRaisesRegex(ValueError, 'canvas'):
            rasterize(glint, None, 1024)
        segment = {'t': 'line', 'x': 8, 'y': 8, 'rx': 6, 'ry': 1.5,
                   'a': 0.7853981634, 'rgba': [30, 60, 128, 180]}
        circle = {'t': 'circle', 'x': 8, 'y': 8, 'r': 3, 'rgba': [255, 90, 50, 127]}
        shape_file = {**glint, 'count': 2, 'shapes': [segment, circle]}
        image = rasterize(shape_file, [16,16], 1024)
        self.assertGreater(image.getpixel((11,11))[3], 0)
        self.assertEqual(image.getpixel((11,4))[3], 0)
        self.assertGreater(image.getpixel((8,8))[0], 128)
        for keys in ([[0,0,0],[0,1,2]], [[0,0,0],[1,4,1]]):
            with self.assertRaises(ValueError):
                layer_motion({'loop':True,'tracks':{'glint':keys}}, ['glint'])

        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'fitted'
            result = build(sample / 'layers.json', sample / 'fit.json', output)
            self.assertEqual([row['source_shapes'] for row in result['layers']], [5,3])
            self.assertIn(str((sample / 'glint.json').resolve()), result['inputs'])
            self.assertEqual(result['mount']['controls'], 9)
            self.assertEqual([row['controls'] for row in result['layers']], [5,3])
            self.assertFalse((output / 'state.json').exists())
            spec = read_json(sample / 'fit.json')
            small = Path(temp) / 'small.json'
            write_json(small, {**spec, 'mount': {**spec['mount'], 'circle_image_id': 200001}})
            unknown = Path(temp) / 'unmapped'
            report = build(sample / 'layers.json', small, unknown)
            self.assertIsNone(report['mount']['preview_spec'])
            self.assertFalse((unknown / 'beyond.json').exists())
            self.assertTrue((unknown / 'mounted.lua').is_file())
            from miliastra.production import produce
            job = Path(temp) / 'job.json'
            write_json(job, {'schema': 2, 'assets': [{'kind':'fit', 'name':'beacon',
                       'source': str(sample / 'layers.json'), 'spec': str(small)}]})
            production = produce(job, Path(temp) / 'production')
            self.assertEqual(production['evidence']['asset_fit_quality']['status'], 'not_checked')
            self.assertEqual(production['evidence']['asset_fit_quality']['assets']['beacon']
                             ['unmeasured_layers'], ['base', 'glint'])
            write_json(small, {**spec, 'max_total_controls':8})
            with self.assertRaisesRegex(ValueError, '预算'):
                build(sample / 'layers.json', small, Path(temp) / 'small')
            templates = {1073744001: {'name': 'Tile', 'kind': 'image'}, 1073744002: {'name': 'Layer', 'kind': 'container'}}
            layout = ("local out={} local function add(c,top) local x,y=c:GetAnchoredPosition() "
                      "out[#out+1]={id=c.id,group=c.prefabIndex==1073744002,top=top,x=x,y=y,children=#c:GetChildren()} end "
                      "for _,c in ipairs(script.object:GetChildren()) do add(c,true) "
                      "for _,k in ipairs(c:GetChildren()) do add(k,false) end end return out")

            def positions(rows):
                return sorted((row['id'], row['x'], row['y']) for row in rows if not row['group'])

            with LuaHost((output / 'mounted.lua').read_text(encoding='utf-8'), templates=templates) as model:
                rows = model.evaluate(layout)
                self.assertEqual(sum(row['top'] for row in rows), 6)
                group, = [row for row in rows if row['group']]
                self.assertEqual(group['children'], 3)
                origin = positions(rows)
                model.tick(0.25)
                model.lifecycle('OnDisable')
                model.tick(3)
                model.lifecycle('OnEnable')
                model.tick(0.25)
                rows = model.evaluate(layout)
                self.assertEqual([(row['x'], row['y']) for row in rows if row['group']], [(-12, -8)])
                self.assertEqual(positions(rows), origin)
                model.tick(0.5)
                rows = model.evaluate(layout)
                self.assertEqual([(row['x'], row['y']) for row in rows if row['group']], [(0, 0)])
                self.assertEqual(positions(rows), origin)
            del spec['motion']['container_template_index']
            del spec['mount']['circle_image_id']
            alternate = Path(temp) / 'rectangles'
            write_json(small, spec)
            result = build(sample / 'layers.json', small, alternate)
            static, moving = (row['controls'] for row in result['layers'])
            self.assertEqual(result['mount']['controls'], static + moving)
            with LuaHost((alternate / 'mounted.lua').read_text(encoding='utf-8'), templates=templates) as model:
                # Children list front to back, so read them in creation order.
                rows = sorted(model.evaluate(layout), key=lambda row: row['id'])
                self.assertEqual(len(rows), static + moving)
                tile = rows[static]
                model.tick(0.5)
                moved, = [row for row in model.evaluate(layout) if row['id'] == tile['id']]
                self.assertEqual((moved['x'], moved['y']), (tile['x'] - 12, tile['y'] - 8))

    def test_capabilities_checks_evidence_against_the_requested_test_directory(self):
        with tempfile.TemporaryDirectory(prefix='miliastra evidence ') as temporary:
            root = Path(temporary)
            tests_root = root / '维护 用例'
            tests_root.mkdir()
            test_name = 'test_alternate_root.py'
            test_source = b'# Custom evidence fixture\n'
            (tests_root / test_name).write_bytes(test_source)
            case = {'id': 'AlternateRoot.test_checked', 'status': 'passed'}
            required = [test_name + '::' + case['id']]
            write_json(tests_root / 'validation-contract.json', {
                'schema': 1, 'coverage': {'mcp': required},
            })
            evidence = root / 'evidence.json'
            write_json(evidence, {
                'schema': 3, 'scope': 'public', 'selected': [test_name],
                'results': [{
                    'test': test_name, 'test_sha256': sha(test_source),
                    'passed': True, 'exit_code': 0, 'cases': [case],
                }],
            })

            result = subprocess.run([
                sys.executable, '-B', '-X', 'utf8', str(PLUGIN / 'scripts/qianxing.py'),
                'capabilities', '--evidence', evidence.name, '--tests-root', tests_root.name,
            ], cwd=root, encoding='utf-8', capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['capabilities']['mcp']['coverage']['required'], required)
            self.assertNotIn('test missing or changed: ' + test_name, report['evidence_problems'])
            self.assertFalse(report['evidence_current'])

    def test_portable_static_and_refusals(self):
        from portable_trust import closure

        with tempfile.TemporaryDirectory(prefix='ugc portable ') as temporary:
            root = Path(temporary)
            bundle = root / 'portable'
            tools = bundle / 'workspace/toolchain/scripts'
            project = bundle / 'workspace/project'
            tools.mkdir(parents=True)
            project.mkdir(parents=True)
            write_json(project / 'job.json', {'schema': 2})
            stub = tools / 'qianxing.py'
            stub.write_text('raise RuntimeError("static verification must not execute this file")\n', encoding='utf-8')
            header = bundle / 'portable.json'
            record = {'schema': 1, 'job': 'project/job.json', 'files': inventory(bundle)}
            write_json(header, record)
            legacy_token = closure(bundle)[1]
            for epoch in (True, -1, 1.5, '1700000000'):
                header.write_text(json.dumps(dict(record, graph_export_epoch=epoch)), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'graph export timestamp'):
                    closure(bundle)
            header.write_text(json.dumps(dict(record, graph_export_epoch=1700000000)), encoding='utf-8')
            token = closure(bundle)[1]
            self.assertNotEqual(token, legacy_token)
            header.write_text(json.dumps(dict(record, graph_export_epoch=1700000001)), encoding='utf-8')
            self.assertNotEqual(closure(bundle)[1], token)
            write_json(root / 'manifest.json', {
                'schema': 2, 'kind': 'production', 'inputs': {}, 'files': inventory(root),
                'portable': {'schema': 1, 'root': 'portable'},
            })
            with patch('subprocess.run', side_effect=AssertionError('verification launched a subprocess')):
                report = verify(root, portable=True)
                self.assertTrue(report['passed'])
                self.assertEqual(report['rebuild'], 'not_checked')
                with self.assertRaisesRegex(ValueError, 'current trusted') as mismatch:
                    verify(root, True, True, report['trusted_inputs_sha256'])
                reason, = mismatch.exception.diagnostics
                self.assertEqual(reason['code'], 'portable.toolchain_mismatch')
                self.assertNotEqual(reason['expected'], reason['actual'])
                extra = project / 'unregistered.txt'
                extra.write_text('neutral', encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'Unregistered'):
                    verify(root, portable=True)
                extra.unlink()
                stub.write_text('# changed', encoding='utf-8')
                with self.assertRaises(ValueError):
                    verify(root, portable=True)

    def test_workflow_checks_production_reports_and_refuses_schema_1_jobs(self):
        from production_core import produce
        from qianxing_workflow import check

        with tempfile.TemporaryDirectory(prefix='miliastra workflow ') as temporary:
            root = Path(temporary)
            job = root / 'job.json'
            plan = root / 'plan.json'
            write_json(plan, {
                'schema': 1, 'domain': 'genshin-qianxing-ugc', 'kind': 'delivery',
                'goal': 'Deliver a Lua script',
                'requirements': [{'id': 'lua', 'acceptance': 'Lua delivered'}],
                'steps': [{
                    'id': 'prepare', 'phase': 'inspect', 'owner': 'miliastra-editor',
                    'requirements': ['lua'],
                }],
            })
            (root / 'source.lua').write_text('return 1\n', encoding='utf-8')
            write_json(job, {'schema': 1, 'client': {'source': 'source.lua'}})
            with self.assertRaisesRegex(ValueError, '顶层 schema 1 制作配置已停用'):
                produce(job, root / 'output-1')
            for schema, artifact in ((2, 'build/client.lua'),):
                with self.subTest(schema=schema):
                    write_json(job, {'schema': schema, 'client': {'source': 'source.lua'}})
                    output = root / f'output-{schema}'
                    production = produce(job, output)
                    report_paths = [output / 'production-report.json']
                    if schema == 2:
                        report_paths.append(output / 'manifest.json')
                    for report in report_paths:
                        result = check(plan, report)
                        self.assertEqual(result['production_evidence'], production['evidence'])
                        self.assertFalse(result['gameplay_semantics_verified'])
                        self.assertFalse(result['evidence_claims_independently_observed'])

                    if schema == 2:
                        candidate = output / 'candidate.json'
                        write_json(candidate, {**production, 'kind': 'asset'})
                        with self.assertRaisesRegex(ValueError, 'Expected actual production report'):
                            check(plan, candidate)
                        write_json(candidate, {
                            **production, 'evidence': {**production['evidence'], 'client_syntax': {'status': 'failed'}},
                        })
                        with self.assertRaisesRegex(ValueError, 'failed stage: client_syntax'):
                            check(plan, candidate)

                    (output / artifact).write_text('return 2\n', encoding='utf-8')
                    for report in report_paths:
                        with self.assertRaisesRegex(ValueError, 'missing/stale: ' + artifact):
                            check(plan, report)


if __name__ == '__main__':
    unittest.main()

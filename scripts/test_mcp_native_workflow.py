"""Public fixture for a reviewed template edit over the real MCP stdio transport."""

import asyncio
from base64 import b64decode
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lupa.lua53 import LuaRuntime
from mcp import Client, StdioServerParameters, types
from PIL import Image

from authoring_io import PLUGIN, read_json, sha, sha_file, write_json
from level_authoring import initial_level, integer, msg, set_section, text

TEMPLATE = 0x40C00001
INSTANCE = 0x40400001
VARIABLE = "ActivationDelay"


def entrance_fixture():
    """A small level with one placed object inheriting a template parameter."""
    descriptor = integer(1, 3) + msg(2)
    value = integer(1, 3) + msg(2, descriptor) + msg(13, integer(1, 7))
    variable = text(2, VARIABLE) + integer(3, 3) + msg(4, value) + integer(5, 1) + msg(6, descriptor)
    group = integer(1, 1) + integer(2, 1) + msg(11, msg(1, variable))
    template = integer(1, TEMPLATE) + msg(8, group)
    instance = integer(1, INSTANCE) + msg(2, integer(1, TEMPLATE) + integer(2, 0))
    level = set_section(initial_level("entrance", (2, 2)), 4, msg(1, template))
    return set_section(level, 5, msg(1, instance))


class NativeWorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="qianxing public workflow ")
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.root = root
        self.project = root / "project"
        self.outputs = root / "outputs"
        self.project.mkdir()
        self.outputs.mkdir()
        self.raw = entrance_fixture()
        (self.project / "entrance.gil").write_bytes(self.raw)
        self.server = StdioServerParameters(
            command=sys.executable,
            args=["-X", "utf8", "-B", str(PLUGIN / "scripts/qianxing.py"), "mcp", "serve",
                  "--project", str(self.project), "--output-root", str(self.outputs)],
        )

    def test_task_plans_assemble_and_check_the_delivered_lua(self):
        def cli(folder, *args):
            raw = subprocess.check_output(
                [sys.executable, '-X', 'utf8', '-B', str(PLUGIN / 'scripts/qianxing.py'), *args],
                cwd=folder, timeout=45,
            )
            return json.loads(raw)

        for kind in ('lua', 'animation'):
            with self.subTest(kind=kind):
                work = self.project / kind
                work.mkdir()
                shutil.copyfile(PLUGIN / 'samples/creator-demos/board/board.lua', work / 'input.lua')
                write_json(work / 'SPEC.json', {'schema': 2, 'sources': [{'id': 'main', 'source': 'input.lua'}]})
                commands = cli(work, 'plan', '--kind', kind)['entrypoints']['cli']
                assemble = next(i for i, cmd in enumerate(commands) if cmd.startswith('client assemble '))
                cli(work, *commands[assemble].split())
                delivered = work / 'DIR' / 'client.lua'
                self.assertTrue(delivered.is_file(), commands)
                checked = cli(work, *commands[assemble + 1].split())
                self.assertEqual(checked['checks']['syntax'], 'passed')
                self.assertEqual(checked['checks']['source_map'], 'passed')
                self.assertEqual(checked['checks']['api'], 'not_checked')
                self.assertEqual(checked['scripts'][0]['text_sha256'], sha_file(delivered))
                self.assertEqual(read_json(delivered.with_name('source-map.json'))['assembled_source_sha256'],
                                 sha_file(delivered))

    def test_client_script_repair_over_stdio(self):
        from miliastra.client.assembly import assemble

        source = self.project / 'button.lua'
        source_map = self.project / 'source-map.json'
        assembled = self.project / 'client.lua'
        source.write_text('local function on_click()\n    print("clicked")\n', encoding='utf-8')
        code, mapping = assemble({'schema': 2, 'sources': [{'id': 'button', 'source': source.name}]}, self.project)
        assembled.write_bytes(code.encode('utf-8'))
        write_json(source_map, mapping)

        async def run():
            async with Client(self.server) as client:
                params = {'input': assembled.name, 'check_api': True, 'source_map': source_map.name,
                          'source_map_sha256': sha_file(source_map)}
                report = (await self.call(client, 'client_check', params, 'failed'))['result']
                problem = report['scripts'][0]['diagnostics'][0]
                self.assertEqual(problem['opening_origin'], {'file': source.name, 'line': 1})
                self.assertIn('end', problem['hint'])
                self.assertIsNone(problem['origin'])  # The EOF itself is outside the source segment.
                self.assertEqual(report['checks']['api'], 'not_checked')
                self.assertNotIn('startup_arguments', report)

                source.write_text('script:EnableUpdate("false")', encoding='utf-8')
                report = (await self.call(client, 'client_check', {'input': source.name}))['result']
                self.assertEqual(report['checks']['api'], 'not_checked')
                params = {'input': source.name, 'check_api': True}
                report = (await self.call(client, 'client_check', params, 'failed'))['result']
                self.assertEqual(report['checks']['syntax'], 'passed')
                problem = report['scripts'][0]['api']['errors'][0]
                self.assertEqual((problem['reason'], problem['actual'], problem['expected']),
                                 ('value_type', 'string', 'boolean'))
                signature = (await self.call(client, 'api_lookup', {'symbol': problem['symbol']}))['result']
                self.assertEqual(signature['matches'][0]['line'], problem['source_line'])
                source.write_text('script:EnableUpdate(false)', encoding='utf-8')
                report = (await self.call(client, 'client_check', params))['result']
                self.assertEqual(report['checks']['api'], 'passed')
                self.assertEqual(report['checks']['references'], 'not_checked')
                self.assertEqual(report['host'], 'not_checked')
                startup = await self.call(client, 'simulate', {**report['startup_arguments'], 'output': 'startup'})
                self.assertEqual(startup['result']['layer'], 'lua_model')
                self.assertEqual(startup['result']['checks']['startup']['status'], 'passed')
                self.assertEqual(startup['outputs_sha256']['simulation.json'],
                                 sha_file(self.outputs / 'startup' / 'simulation.json'))
                source.write_text('print("changed")', encoding='utf-8')
                stale = await client.call_tool('simulate', {**report['startup_arguments'], 'output': 'stale'})
                self.assertTrue(stale.is_error)
                self.assertIn('mcp.input_sha256_mismatch', stale.content[0].text)
                self.assertFalse((self.outputs / 'stale').exists())

        asyncio.run(run())

    def test_gil_startup_uses_the_checked_mapping_over_stdio(self):
        from level_authoring import compile_spec

        scripts = {'main.lua': 'function OnStart() print("ready") end',
                   'other.lua': 'function OnStart()\n error("fixture stop")\nend'}
        for name, source in scripts.items():
            (self.project / name).write_text(source, encoding='utf-8')
        raw, _ = compile_spec({
            'schema': 'miliastra-level-spec/v1', 'id': 'startup', 'root_script': 'main.lua',
            'scripts': [{'name': name, 'source': name} for name in scripts],
            'templates': [{'name': 'Root', 'kind': 'container'}],
        }, self.project)
        gil = self.project / 'button.gil'
        gil.write_bytes(raw)

        async def run():
            async with Client(self.server) as client:
                params = {'spec': gil.name, 'sha256': sha_file(gil)}
                unselected = await self.call(client, 'simulate', {**params, 'output': 'choose'}, 'failed')
                diag = unselected['result']['diagnostics'][0]
                self.assertEqual(diag['code'], 'lua_mapping_required')
                self.assertEqual(set(diag['available_mappings']), set(scripts))
                entrance = self.project / 'entrance.gil'
                empty = await self.call(client, 'simulate', {
                    'spec': entrance.name, 'sha256': sha_file(entrance), 'output': 'empty',
                }, 'not_applicable')
                self.assertEqual(empty['result']['diagnostics'][0]['code'], 'lua_no_scripts')
                self.assertIsNone(empty['output'])
                for name, status in (('main.lua', 'passed'), ('other.lua', 'failed')):
                    report = (await self.call(client, 'client_check', {'input': gil.name, 'mapping': name}))['result']
                    startup_args = report['startup_arguments']
                    self.assertEqual(startup_args['mapping'], name)
                    self.assertEqual(startup_args['sha256'], sha_file(gil))
                    simulation = await self.call(client, 'simulate', {**startup_args, 'output': name + '-startup'}, status)
                    result = simulation['result']
                    self.assertEqual(result['source_sha256'], report['scripts'][0]['text_sha256'])
                    self.assertEqual(result['host'], 'not_checked')
                    if status == 'passed':
                        self.assertIn('ready', result['logs'])
                    else:
                        self.assertEqual(result['diagnostics'][0]['line'], 2)
                        self.assertEqual(result['diagnostics'][0]['mapping'], name)
                        self.assertIsNone(simulation['output'])

        asyncio.run(run())

    def workspace_environment(self):
        env = {key: value for key, value in os.environ.items()
               if key not in ('MILIASTRA_WONDERLAND_PROJECT_ROOT', 'MILIASTRA_WONDERLAND_OUTPUT_ROOT', 'MILIASTRA_WONDERLAND_RUNTIME_CONFIG', 'MILIASTRA_WONDERLAND_PYTHON')}
        env['MILIASTRA_WONDERLAND_PLUGIN_DATA'] = str(self.root / 'plugin-data')
        return env

    def configure_canvas(self):
        archive = os.environ.get('MILIASTRA_TEST_BEYOND_ARCHIVE')
        if not archive and not os.environ.get('MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT'):
            return False
        self.server.env = self.workspace_environment()
        if archive:
            from beyond_native import extract_native_archive, read_native_lock

            lock = read_native_lock(PLUGIN / 'vendor/beyond')
            cache = Path(self.server.env['MILIASTRA_WONDERLAND_PLUGIN_DATA']) / 'beyond-native'
            cache.mkdir(parents=True)
            extract_native_archive(lock, Path(archive), cache / lock['sha256'])
        return True

    def test_board_live_pointer_uses_the_delivered_lua_and_keeps_idle_frame(self):
        from beyond_backend import run
        from level_authoring import compile_spec

        if not self.configure_canvas():
            self.skipTest('需要锁定的 Canvas 运行库')
        sample = PLUGIN / 'samples/creator-demos/board'
        data, _ = compile_spec(read_json(sample / 'level.json'), sample)
        level = self.project / 'level.gil'
        level.write_bytes(data)

        def drive(command, env):
            def click(x, y):
                return [['down', x, y], ['up', x, y]]

            # Empty board, idle frame, upper-left move, ignored duplicate, restart.
            events = [[], [], click(650, 588), click(650, 588), click(800, 148)]
            requests = ''.join(json.dumps({'events': frame}) + '\n' for frame in events)
            played = subprocess.run(command, input=requests, env=env, text=True, encoding='utf-8',
                                    capture_output=True, timeout=45, check=True)
            start, idle, move, duplicate, restart = map(json.loads, played.stdout.splitlines())
            self.assertEqual((idle, duplicate), ({}, {}))
            self.assertEqual((start['width'], start['height']), (1600, 900))
            with Image.open(BytesIO(b64decode(start['png']))) as before, Image.open(BytesIO(b64decode(move['png']))) as after:
                self.assertNotEqual(before.crop((600, 260, 700, 360)).tobytes(), after.crop((600, 260, 700, 360)).tobytes())
            self.assertEqual(start['png'], restart['png'])

        with patch('os.environ', {**os.environ, **self.server.env}), patch('preview_player.play_window', side_effect=drive):
            result = run(sample / 'play.json', None, None, preview=True, interactive=True, final_gil=level)
        self.assertEqual(result['status'], 'closed')
        self.assertEqual(result['gil_binding']['source'], 'level.gil')

    def assert_mounted_preview(self, outcome):
        self.assertFalse(outcome.is_error, outcome)
        response = outcome.structured_content
        self.assertEqual(response['status'], 'passed')
        preview = response['result']['asset_preview']
        output = Path(response['output'])
        self.assertEqual(preview['script_sha256'], sha_file(output / 'mounted.lua'))
        self.assertEqual(preview['status'], 'passed')
        image, = [block for block in outcome.content if isinstance(block, types.ImageContent)]
        self.assertIn('素材', outcome.content[0].text)
        cropped = output / preview['screenshot']
        self.assertEqual(b64decode(image.data, validate=True), cropped.read_bytes())
        self.assertEqual(response['outputs_sha256'][preview['screenshot']], sha_file(cropped))
        with Image.open(output / preview['full_canvas']) as full, Image.open(cropped) as actual:
            self.assertEqual(full.crop(preview['crop_box']).tobytes(), actual.tobytes())
        self.assertEqual(read_json(output / preview['report'])['checks']['lua']['status'], 'passed')

    async def call(self, client, tool, params, status="passed"):
        outcome = await client.call_tool(tool, params)
        self.assertFalse(outcome.is_error, outcome)
        self.assertEqual(outcome.structured_content["status"], status, outcome)
        return outcome.structured_content

    def test_start_board_from_empty_workspace_and_continue_over_stdio(self):
        (self.project / 'entrance.gil').unlink()
        sample = PLUGIN / 'samples/creator-demos/board'
        files = {name: sha_file(sample / name) for name in ('board.lua', 'job.json', 'level.json', 'play.json')}
        canvas = self.configure_canvas()

        async def run():
            async with Client(self.server) as client:
                create = {'starter': 'board', 'output': 'board-project'}
                outside = await client.call_tool('project_start', {**create, 'output': str(self.project / 'outside')})
                self.assertTrue(outside.is_error)
                self.assertFalse((self.project / 'outside').exists())
                unknown = await client.call_tool('project_start', {**create, 'starter': '../elsewhere'})
                self.assertTrue(unknown.is_error)
                started = await self.call(client, 'project_start', create)
                editable = self.outputs / 'board-project'
                self.assertEqual(Path(started['output']), editable)
                self.assertEqual(started['result']['editable_files'], files)
                self.assertEqual({p.name: sha_file(p) for p in editable.iterdir()}, files)
                args = started['result']['produce_arguments']
                self.assertEqual(args, {'spec': str(editable / 'job.json'), 'sha256': files['job.json'],
                                        'output': str(editable / 'first')})
                duplicate = await client.call_tool('project_start', create)
                self.assertTrue(duplicate.is_error)
                self.assertEqual(list(self.project.iterdir()), [])
                if not canvas:
                    return
                first = await self.call(client, 'produce', {**args, 'summary': True})
                continuation = first['result']['continuation']
                self.assertEqual(continuation['project_inputs']['board.lua'], files['board.lua'])
                self.assertEqual(Path(continuation['project_root']), editable)
                original = Path(continuation['level']['path'])
                checksum = sha_file(original)
                lua = editable / 'board.lua'
                lua.write_bytes(lua.read_bytes().replace(b'FIRST_PLAYER = "X"', b'FIRST_PLAYER = "O"'))
                second = await self.call(client, 'produce', {**args, 'output': str(editable / 'revised'), 'summary': True})
                updated = second['result']['continuation']
                self.assertEqual(updated['project_inputs']['board.lua'], sha_file(lua))
                self.assertNotEqual(updated['level']['sha256'], checksum)
                self.assertEqual(sha_file(original), checksum)

        asyncio.run(run())

    def test_author_and_revise_custom_game_through_stdio(self):
        (self.project / 'entrance.gil').unlink()
        canvas = self.configure_canvas()
        lua = 'function OnStart() print("round", 2) end\n'
        blueprint = {
            'id': 'echo-round', 'lua': lua,
            'templates': [{'name': 'EchoLabel', 'kind': 'text'}],
            'case': {'format': 'qxqy-autotest', 'version': 1, 'events': [],
                     'asserts': [{'kind': 'log', 'contains': 'round'}]},
        }

        async def run():
            async with Client(self.server) as client:
                created = (await self.call(client, 'project_start', {'output': 'source', 'game': blueprint}))['result']
                sources = self.outputs / 'source'
                self.assertEqual(set(created['editable_files']), {'game.lua', 'level.json', 'play.json', 'job.json'})
                self.assertEqual((sources / 'game.lua').read_text(encoding='utf-8'), lua)
                layout = read_json(sources / 'level.json')
                scene = read_json(sources / 'play.json')
                self.assertEqual(layout['root_script'], 'echo-round.lua')
                self.assertEqual(scene['gil']['template_names'], ['EchoLabel'])
                self.assertEqual(scene['scripts'][0]['control_guid'], scene['gil']['root_guid'])
                revision = created['revision_arguments']
                inspected = (await self.call(client, 'project_inspect', {
                    'input': revision['spec'], 'scope': 'source', 'sha256': revision['sha256'],
                    'expected_files': revision['expected_files'],
                }))['result']
                self.assertEqual(inspected['game']['lua'], lua)
                self.assertEqual(inspected['game']['case'], blueprint['case'])
                self.assertEqual(inspected['revision_arguments'], revision)
                if canvas:
                    built = (await self.call(client, 'produce', created['produce_arguments']))['result']
                    delivery = built['continuation']
                    self.assertEqual(delivery['revision_arguments'], revision)
                    self.assertEqual(delivery['preview']['artifact_sha256'], delivery['level']['sha256'])
                    play = built['play_arguments']
                    sealed = read_json(play['spec'])
                    for mount in [sealed['gil'], *sealed['scripts']]:
                        self.assertEqual((mount['source'], mount['sha256']), ('level.gil', delivery['level']['sha256']))
                    await self.call(client, 'simulate', {**play, 'output': 'fresh-replay'})
                    receipt = delivery['integration_report']
                    self.assertEqual(sha_file(receipt['path']), receipt['sha256'])
                    # A real replay passed with only a log assertion; pixel checks are optional.
                    from level_authoring import compile_spec
                    host, bindings = compile_spec({
                        'schema': 'miliastra-level-spec/v1', 'id': 'target',
                        'templates': [{'name': 'TargetTitle', 'kind': 'text'}],
                    }, self.outputs)
                    target = self.outputs / 'target.gil'
                    target.write_bytes(host)
                    planned = await self.call(client, 'native_plan', {
                        'input': str(target), 'sha256': sha(host), 'output': 'proposal',
                        'patch': {'schema': 2, 'prototype': {
                            'report': receipt['path'], 'sha256': receipt['sha256'], 'mount_guid': bindings['root_guid'],
                        }},
                    })
                    apply = planned['result']['apply_arguments']
                    self.assertEqual(sha_file(apply['plan']), apply['plan_sha256'])
                    installed = await self.call(client, 'native_apply', {**apply, 'output': 'integrated'})
                    self.assertTrue(installed['result']['readback']['protected_bytes_unchanged'])
                    copy = Path(installed['output']) / 'level.gil'
                    audited = await self.call(client, 'native_audit', {
                        'input': str(copy), 'sha256': installed['outputs_sha256']['level.gil'],
                    })
                    self.assertIn('limits', audited['result'])
                    play = installed['result']['play_arguments']
                    self.assertEqual(read_json(play['spec'])['gil']['sha256'], sha_file(copy))
                    await self.call(client, 'simulate', {**play, 'output': 'integrated-replay'})
                    self.assertEqual(target.read_bytes(), host)
                edited = {'lua': lua.replace('2', '5')}
                params = {**revision, 'game': edited}
                changed = (await self.call(client, 'project_start', {**params, 'output': 'revision'}))['result']
                changed_files = {name for name, digest in created['editable_files'].items()
                                 if digest != changed['editable_files'][name]}
                self.assertEqual(changed_files, {'game.lua'})
                self.assertEqual((sources / 'game.lua').read_text(encoding='utf-8'), lua)
                later = self.outputs / 'revision'
                self.assertEqual((later / 'game.lua').read_text(encoding='utf-8'), edited['lua'])
                (sources / 'game.lua').write_text('-- edit after review\n', encoding='utf-8')
                stale = await client.call_tool('project_start', {**params, 'output': 'stale'})
                self.assertTrue(stale.is_error or stale.structured_content['status'] == 'failed')
                self.assertFalse((self.outputs / 'stale').exists())
                self.assertEqual(list(self.project.iterdir()), [])

        asyncio.run(run())

    def test_tool_metadata_and_compact_capabilities(self):
        async def run():
            async with Client(self.server) as client:
                listed = await client.list_tools()
                self.assertEqual(client.server_info.version, read_json(PLUGIN / "plugin.json")["version"])
                tools = {tool.name: tool for tool in listed.tools}
                for operation, expected in (([], {'tools': sorted(tools)}),
                                            (['asset_preview'], tools['asset_preview'].model_dump(
                                                mode='json', by_alias=True, exclude_none=True))):
                    command = [sys.executable, '-B', '-X', 'utf8', str(PLUGIN / 'scripts/qianxing.py'),
                               'mcp', 'schema', *operation]
                    exported = await asyncio.to_thread(subprocess.check_output, command, encoding='utf-8')
                    self.assertEqual(json.loads(exported), expected)
                for tool in tools.values():
                    with self.subTest(tool=tool.name):
                        self.assertTrue(tool.description)
                        self.assertIsNotNone(tool.annotations)
                        for name, schema in tool.input_schema["properties"].items():
                            self.assertTrue(schema.get("description"), name)

                annotations = {name: tool.annotations.model_dump(by_alias=True) for name, tool in tools.items()}
                self.assertTrue(annotations["docs_search"]["readOnlyHint"])
                self.assertFalse(annotations["asset_preview"]["readOnlyHint"])
                self.assertFalse(annotations["asset_preview"]["destructiveHint"])
                self.assertFalse(annotations["experiment_run"]["readOnlyHint"])
                self.assertTrue(annotations["experiment_compare"]["readOnlyHint"])
                self.assertIn("observations.json", tools["experiment_run"].description)
                self.assertIn("配对比较", tools["experiment_compare"].description)

                outcome = await client.call_tool("capabilities", {})
                self.assertFalse(outcome.is_error, outcome)
                self.assertLess(sum(len(part.text) for part in outcome.content), 8192)
                result = outcome.structured_content["result"]
                self.assertEqual(result["version"], read_json(PLUGIN / "plugin.json")["version"])
                self.assertEqual(result["tasks"]["nodes"], ["nodes_lookup", "graph_check", "graph_build"])
                routed = {tool for group in result["tasks"].values() for tool in group}
                self.assertEqual(set(result["other_tools"]), {"doctor", "capabilities"})
                self.assertEqual(routed, set(tools) - set(result["other_tools"]))
                from capability_index import route
                self.assertEqual(result["task_labels"].keys(), result["tasks"].keys())
                for kind, names in result["tasks"].items():
                    plan = route(kind)
                    self.assertTrue(result["task_labels"][kind])
                    self.assertEqual(plan["entrypoints"]["mcp"], names)
                    self.assertTrue(plan["steps"])
                    self.assertTrue((PLUGIN / "skills" / plan["primary"] / "SKILL.md").is_file())
                    if kind != "game":
                        self.assertEqual(plan["workflow"]["kind"], "direct")
                self.assertNotIn("miliastra-gil", route("nodes", output="gia")["support"])
                self.assertEqual(route("lua", task_mode="fix")["workflow"]["kind"], "fix")
                self.assertEqual(result["validation"]["editor"], "not_checked")
                self.assertEqual(result["validation"]["host"], "not_checked")
                self.assertIn("--evidence", result["detail_command"])

        asyncio.run(run())

    @unittest.skipUnless(shutil.which("node"), "Node.js required for runtime fingerprint coverage")
    def test_portable_production_and_rebuild_over_stdio(self):
        from qianxing_workflow import check

        source = self.project / "client.lua"
        source.write_text("function OnInit() end\n", encoding="utf-8")
        write_json(self.project / "level.json", {
            "schema": "miliastra-level-spec/v1", "id": "portable-mcp",
            "scripts": [{"name": "main.lua", "source": source.name}],
            "root_script": "main.lua", "templates": [{"name": "Root", "kind": "container"}],
        })
        job = self.project / "portable.json"
        write_json(job, {"schema": 2, "level": {"spec": "level.json"}, "portable": {}})
        plan = self.root / "plan.json"
        write_json(plan, {
            "schema": 1, "domain": "genshin-qianxing-ugc", "kind": "delivery",
            "goal": "Deliver a portable level",
            "requirements": [{"id": "level", "acceptance": "Level delivered"}],
            "steps": [{
                "id": "prepare", "phase": "inspect", "owner": "miliastra-gil",
                "requirements": ["level"],
            }],
        })
        node = Path(shutil.which("node")).resolve()

        async def run():
            async with Client(self.server) as client:
                delivery = await self.call(client, "produce", {
                    "spec": job.name, "sha256": sha_file(job), "output": "portable", "summary": True,
                })
                output = Path(delivery["output"])
                self.assertEqual(output, self.outputs / "portable")
                snapshot = read_json(output / "portable/portable.json")
                self.assertTrue(snapshot["backends"]["node"]["available"])
                self.assertEqual(snapshot["backends"]["node"]["executable"], sha_file(node))
                manifest = output / "manifest.json"
                digest = delivery["outputs_sha256"]["manifest.json"]
                self.assertEqual(digest, sha_file(manifest))
                self.assertEqual(
                    delivery["outputs_sha256"]["production-report.json"],
                    sha_file(output / "production-report.json"),
                )
                inputs = {"input": str(manifest), "sha256": digest, "portable": True}
                source.rename(source.with_name("original-client.lua"))
                for report in (manifest, output / "production-report.json"):
                    result = check(plan, report)
                    self.assertEqual(result["production_evidence"]["portable_inputs"]["status"], "passed")
                inspected = (await self.call(client, "verify", inputs))["result"]
                self.assertEqual(inspected["source_check"], "packaged_inputs")
                rebuilt = (await self.call(client, "verify", {
                    **inputs, "rebuild": True,
                    "trusted_inputs_sha256": inspected["trusted_inputs_sha256"],
                }))["result"]
                self.assertEqual(rebuilt["rebuild"], "passed")
                self.assertEqual(rebuilt["portable_execution"]["status"], "passed")
                self.assertEqual(rebuilt["rebuild_differences"], [])
                self.assertGreater(rebuilt["rebuild_artifacts"], 0)
                self.assertEqual(sha_file(manifest), digest)

        asyncio.run(run())

    def test_continue_production_from_editable_inputs_and_known_preview(self):
        from level_authoring import compile_spec

        source = self.project / 'game.lua'
        source.write_text('function OnStart() print("Round A") end\n', encoding='utf-8')
        layout = self.project / 'layout.json'
        write_json(layout, {
            'schema': 'miliastra-level-spec/v1', 'id': 'continue-game',
            'scripts': [{'name': 'game.lua', 'source': source.name}], 'root_script': 'game.lua',
            'templates': [{'name': 'Tag', 'kind': 'text'}],
        })
        _, bindings = compile_spec(read_json(layout), self.project)
        control = bindings['script_bindings'][0]['control_guid']
        canvas = self.configure_canvas()
        preview = self.project / 'preview.json'
        scene = {
            'schema': 2, 'gil': {'source': '@level', 'sha256': '@level', 'root_guid': control, 'canvas': 'pc-16-9'},
            'scripts': [{'source': '@level', 'sha256': '@level', 'mapping': 'game.lua', 'control_guid': control, 'path': 'main'}],
            'case': {'format': 'qxqy-autotest', 'version': 1, 'events': [], 'asserts': [{'kind': 'log', 'contains': 'Round'}]},
            'render': True,
        }
        if canvas:
            write_json(preview, scene)
        job = self.project / 'game.json'
        write_json(job, {'schema': 2, 'level': {'spec': layout.name}, **({'beyond': {'spec': preview.name}} if canvas else {})})

        async def run():
            async with Client(self.server) as client:
                params = {'spec': job.name, 'sha256': sha_file(job)}
                produced = []
                for name in ('first', 'edited'):
                    response = await client.call_tool('produce', {**params, 'output': name, 'summary': name == 'first'})
                    self.assertFalse(response.is_error, response)
                    delivery = response.structured_content
                    self.assertEqual(delivery['status'], 'passed', delivery.get('error'))
                    result = delivery['result']['continuation']
                    self.assertEqual((result['spec'], result['sha256']), (str(job), sha_file(job)))
                    self.assertEqual(result['project_inputs'][layout.name], sha_file(layout))
                    self.assertEqual(result['project_inputs'][source.name], sha_file(source))
                    self.assertEqual(set(result['project_inputs']), {layout.name, source.name} | ({preview.name} if canvas else set()))
                    gil = Path(result['level']['path'])
                    self.assertEqual(gil, self.outputs / name / 'level.gil')
                    produced.append((gil, result['level']['sha256']))
                    if canvas:
                        image, = [x for x in response.content if isinstance(x, types.ImageContent)]
                        self.assertEqual(Path(result['preview']['path']).read_bytes(), b64decode(image.data))
                        self.assertEqual(result['preview']['artifact_scope'], 'final_gil')
                        self.assertEqual(result['preview']['artifact_sha256'], sha_file(gil))
                        self.assertEqual(result['preview']['config'], {'path': str(preview), 'sha256': sha_file(preview)})
                    else:
                        self.assertNotIn('preview', result)
                    if name == 'first':
                        params = {k: result[k] for k in ('spec', 'sha256')}
                        editable = Path(result['project_root']) / source.name
                        editable.write_text('function OnStart() print("Round B") end\n', encoding='utf-8')
                self.assertNotEqual(produced[0][1], produced[1][1])
                self.assertTrue(all(sha_file(gil) == digest for gil, digest in produced))
                if canvas:
                    button = PLUGIN / 'samples/beyond-button'
                    for path in ('project.json', 'button.lua'):
                        shutil.copyfile(button / path, self.project / path)
                    write_json(preview, {**read_json(button / 'preview.json'), 'render': True})
                    response = await client.call_tool('produce', {**params, 'output': 'independent', 'summary': True})
                    self.assertFalse(response.is_error, response)
                    self.assertEqual(response.structured_content['status'], 'passed', response.structured_content.get('error'))
                    independent = response.structured_content['result']['continuation']['preview']
                    self.assertEqual(independent['artifact_scope'], 'external_or_mixed')
                    self.assertIsNone(independent['artifact_sha256'])
                    self.assertNotIn('integration_report', response.structured_content['result']['continuation'])
                    self.assertNotIn('play_arguments', response.structured_content['result'])
                    self.assertEqual(len([x for x in response.content if isinstance(x, types.ImageContent)]), 1)

        asyncio.run(run())

    def test_experiment_observations_can_be_compared_with_reported_checksums(self):
        baseline = self.project / "baseline.lua"
        baseline.write_text("function Observe(seed, policy) Score = seed + policy end\n", encoding="utf-8")
        candidate = self.project / "candidate.lua"
        candidate.write_text(
            "function Observe(seed, policy)\n"
            "    if seed == 3 then error('observation unavailable') end\n"
            "    Score = seed + policy + 1\n"
            "end\n",
            encoding="utf-8",
        )
        sample = {
            "schema": 2, "entry": "Observe", "development_seeds": [2, 3],
            "holdout_seeds": [8], "split": "development", "policies": [1], "metrics": ["Score"],
        }

        async def run():
            async with Client(self.server) as client:
                observations = []
                for source, status in ((baseline, "passed"), (candidate, "failed")):
                    spec = source.with_suffix(".json")
                    write_json(spec, {**sample, "source": source.name})
                    result = await self.call(client, "experiment_run", {
                        "spec": spec.name, "sha256": sha_file(spec), "output": source.stem,
                    }, status)
                    output = Path(result["output"])
                    self.assertEqual(output, self.outputs / source.stem)
                    report = output / "observations.json"
                    digest = result["outputs_sha256"]["observations.json"]
                    self.assertEqual(digest, sha_file(report))
                    self.assertEqual(result["outputs_sha256"]["manifest.json"], sha_file(output / "manifest.json"))
                    observations.append((str(report), digest))

                (before, before_sha256), (after, after_sha256) = observations
                compared = (await self.call(client, "experiment_compare", {
                    "input": before, "sha256": before_sha256, "other": after, "other_sha256": after_sha256,
                }))["result"]
                success, failure = compared["rows"]
                self.assertEqual(success["numeric_deltas"], {"Score": 1})
                self.assertTrue(failure["before"]["passed"])
                self.assertFalse(failure["after"]["passed"])
                self.assertIn("observation unavailable", failure["after"]["error"])
                selected = await self.call(client, "experiment_compare", {"input": before, "other": after})
                self.assertEqual(selected["result"], compared)
                self.assertEqual(selected["inputs_sha256"], {"input": before_sha256, "other": after_sha256})

        asyncio.run(run())

    def test_read_only_diagnosis_and_scene_sources_bind_selected_files(self):
        from miliastra.native.scene import OBJECT_ID_START, static_gia

        diagnosis = self.project / "inspect.json"
        write_json(diagnosis, {"schema": 1, "checks": [{"kind": "native", "source": "entrance.gil"}]})
        logs = self.project / "logs.json"
        (self.project / "session.jsonl").write_text("unstructured note\n", encoding="utf-8")
        write_json(logs, {"schema": 2, "logs": ["session.jsonl"], "bindings": []})
        sample = self.project / "scene.gia"
        sample.write_bytes(static_gia([{
            "record_id": OBJECT_ID_START, "template_id": 20001038, "name": "Marker",
            "position_m": [0, 0, 0], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1],
        }]))

        async def run():
            async with Client(self.server) as client:
                for tool, field, source, params in (
                    ("diagnose", "spec", diagnosis, {}),
                    ("logs_diagnose", "spec", logs, {}),
                    ("scene_catalogue", "input", sample, {"version": "7.2", "mode": "beyond", "output": "models"}),
                ):
                    with self.subTest(tool=tool):
                        arguments = {field: source.name, **params}
                        rejected = await client.call_tool(tool, {**arguments, "sha256": "0" * 64})
                        self.assertIn("mcp.input_sha256_mismatch", str(rejected))
                        response = await client.call_tool(tool, arguments)
                        self.assertFalse(response.is_error, response)
                        payload = response.structured_content
                        self.assertIn(payload["status"], {"passed", "not_checked"}, payload)
                        self.assertEqual(payload["inputs_sha256"], {field: sha_file(source)})
                        if tool == "logs_diagnose":
                            self.assertEqual(payload["result"]["unparsed"][0]["text"], "unstructured note")
                        if tool == "scene_catalogue":
                            self.assertEqual(payload["result"]["templates"], [20001038])
                            self.assertTrue((Path(payload["output"]) / "models.json").is_file())
                write_json(logs, {"schema": 1, "logs": ["session.jsonl"], "bindings": []})
                invalid = await self.call(client, "logs_diagnose", {"spec": logs.name}, "failed")
                self.assertEqual(invalid["diagnostics"][0]["code"], "mcp.invalid_input")
                self.assertIn("Expected schema 2", invalid["error"])
                self.assertNotIn("Traceback", invalid["error"])

        asyncio.run(run())

    def test_diagnose_platform_configuration_over_stdio_and_cli(self):
        from platform_profiles import check

        source = self.project / 'platform.json'
        timer = {'id': 'round-clock', 'kind': 'timer', 'entity': 'arena', 'sequence': [0.1, 0.3]}
        binding = {'graph': 5, 'node': 1, 'entity': 10, 'name': 'round-clock'}
        valid = {'schema': 2, 'version': '7.2', 'mode': 'classic', 'objects': [timer]}
        cases = [
            (valid, 'passed'),
            ({**valid, 'objects': [{**timer, 'sequence': [0.1, 0.11]}]}, 'failed'),
            ({**valid, 'objects': []}, 'not_checked'),
            ({**valid, 'native_bindings': {timer['id']: binding}}, 'passed'),
        ]
        cli = [sys.executable, '-B', '-X', 'utf8', str(PLUGIN / 'scripts/qianxing.py'), 'diagnose', str(source)]

        async def run():
            async with Client(self.server) as client:
                for spec, status in cases:
                    with self.subTest(status=status, native='native_bindings' in spec):
                        write_json(source, spec)
                        response = await self.call(client, 'diagnose', {'spec': source.name}, status)
                        self.assertEqual(response['inputs_sha256'], {'spec': sha_file(source)})
                        direct = subprocess.run(cli, capture_output=True, encoding='utf-8', timeout=30)
                        self.assertEqual(direct.returncode, 0 if status == 'passed' else 2, direct.stderr)
                        report = json.loads(direct.stdout)
                        self.assertEqual(report, response['result'])
                        expected = check(spec)
                        if 'native_bindings' in spec:
                            native = report.pop('native')
                            self.assertEqual(native['status'], 'not_checked')
                            self.assertIn('--gil', native['message'])
                        self.assertEqual(report, expected)
                        self.assertFalse(report['artifact_verified'])
                rendered = subprocess.run([*cli, '--format', 'text'], capture_output=True, encoding='utf-8', timeout=30)
                self.assertEqual(rendered.returncode, 0, rendered.stderr)
                self.assertIn('timer.interval', rendered.stdout)
                self.assertIn('--gil', rendered.stdout)
                self.assertIn('https://act.mihoyo.com/', rendered.stdout)
                for other in ({'schema': 2, 'logs': []}, {**valid, 'gil': 'entrance.gil'}):
                    write_json(source, other)
                    wrong = await self.call(client, 'diagnose', {'spec': source.name}, 'failed')
                    self.assertIn('mcp.invalid_input', wrong['diagnostics'][0]['code'])
                outside = self.root / 'platform.json'
                write_json(outside, valid)
                unbound = await client.call_tool('diagnose', {'spec': str(outside)})
                self.assertIn('io.outside_allowed_roots', str(unbound))

        asyncio.run(run())

    def test_joint_simulation_returns_checksums_for_verification(self):
        source = self.project / "score.lua"
        source.write_text("function UpdateScore(value) Score = value end\n", encoding="utf-8")
        spec = self.project / "scenario.json"
        write_json(spec, {
            "schema": 2,
            "clients": [{"id": 1, "source": source.name}],
            "steps": [{"op": "invoke", "client": 1, "name": "UpdateScore", "args": [5]}],
            "assertions": [{"client": 1, "path": "Score", "equals": 5}],
        })

        async def run():
            async with Client(self.server) as client:
                result = await self.call(client, "simulate", {
                    "spec": spec.name, "sha256": sha_file(spec), "output": "simulation",
                })
                output = Path(result["output"])
                self.assertEqual(result["outputs_sha256"]["simulation.json"], sha_file(output / "simulation.json"))
                checked = await self.call(client, "verify", {
                    "input": str(output / "manifest.json"), "sha256": result["outputs_sha256"]["manifest.json"],
                })
                self.assertEqual(checked["result"]["source_check"], "passed")
                self.assertEqual(checked["result"]["artifact_check"], "passed")

        asyncio.run(run())

    def test_kingfisher_motion_shares_static_text_and_counts_the_moving_group(self):
        sample = PLUGIN / 'samples/creator-demos/png'
        manifest = Path('kingfisher-layers.json')
        config = Path('kingfisher-motion/fit.json')
        (self.project / config.parent).mkdir()
        for path in (manifest, config, Path('kingfisher.png'), config.parent / 'glint.json'):
            shutil.copyfile(sample / path, self.project / path)
        canvas = self.configure_canvas()

        async def run():
            async with Client(self.server) as client:
                args = {'input': manifest.as_posix(), 'spec': config.as_posix(), 'output': 'kingfisher'}
                outcome = await client.call_tool('asset_fit', {**args, 'preview': canvas})
                self.assertFalse(outcome.is_error, outcome)
                response = outcome.structured_content
                if canvas:
                    self.assert_mounted_preview(outcome)
                result = response['result']
                output = Path(response['output'])
                mount = result['mount']
                self.assertEqual((mount['textbox_controls'], mount['image_controls'], mount['container_controls']),
                                 (115, 5, 1))
                self.assertEqual(mount['controls'] + 1, 122)  # The existing mount root also occupies the screen.
                self.assertEqual(mount['text_utf8_bytes'], 96576)
                self.assertIsNone(result['quality']['target_reached'])
                self.assertEqual(sha_file(output / 'mounted.lua'), sha_file(sample / config.parent / 'mounted.lua'))
                self.assertEqual(read_json(output / 'beyond.json')['scripts'][0]['sha256'], mount['sha256'])
                self.assertEqual(read_json(output / 'catalog.json')['total_controls'], mount['controls'])
                self.assertEqual([row['target'] for row in result['layers']], ['text', 'native-ellipses'])

                settings = read_json(self.project / config)
                unknown = self.project / 'unknown-circle.json'
                write_json(unknown, {**settings, 'mount': {**settings['mount'], 'circle_image_id': 200001}})
                failed = await client.call_tool('asset_fit', {**args, 'spec': unknown.name,
                                                              'preview': True, 'output': 'unknown'})
                self.assertTrue(failed.is_error)
                failure = failed.structured_content
                self.assertIsNone(failure['output'])
                self.assertFalse((self.outputs / 'unknown').exists())
                diag = Path(failure['diagnostics_output'])
                self.assertTrue((diag / 'mounted.lua').is_file())
                self.assertIsNone(failure['result']['asset_preview']['screenshot'])
                self.assertFalse(any(isinstance(block, types.ImageContent) for block in failed.content))

                write_json(self.project / config, {**settings, 'max_total_controls': mount['controls'] - 1})
                refused = await client.call_tool('asset_fit', {**args, 'output': 'one-short'})
                self.assertTrue(refused.is_error, refused)
                self.assertFalse((self.outputs / 'one-short').exists())

        asyncio.run(run())

    def test_fit_mount_uses_the_same_lua_for_beyond(self):
        sample = PLUGIN / 'samples/creator-demos/png'
        source = self.project / 'checkpoint-marker.png'
        spec = self.project / 'fit.json'
        for target in (source, spec):
            shutil.copyfile(sample / target.name, target)
        source_digest = sha_file(source)
        canvas = self.configure_canvas()

        async def run():
            async with Client(self.server) as client:
                response = await self.call(client, 'asset_fit', {
                    'input': source.name, 'spec': spec.name, 'output': 'fit',
                })
                output = Path(response['output'])
                layer, = response['result']['layers']
                count = layer['controls']
                self.assertGreater(count, 0)
                self.assertLessEqual(count, 20)
                self.assertEqual(layer['refinement']['spill_pixels'], 0)
                self.assertTrue(layer['refinement']['worst_regions'])
                self.assertEqual(response['inputs_sha256']['input'], source_digest)
                mounted = output / 'mounted.lua'
                mounted_sha256 = sha_file(mounted)
                preview_spec = output / 'beyond.json'
                self.assertEqual(read_json(preview_spec)['scripts'][0]['sha256'], mounted_sha256)
                self.assertEqual(response['outputs_sha256']['mounted.lua'], mounted_sha256)
                self.assertEqual(response['outputs_sha256']['beyond.json'], sha_file(preview_spec))
                code = mounted.read_text(encoding='utf-8')
                self.assertIn('function OnStart()', code)
                self.assertIn((output / 'image/data.lua').read_text(encoding='utf-8').strip(), code)
                LuaRuntime().compile(code)
                if canvas:
                    outcome = await client.call_tool('simulate', {
                        'spec': str(preview_spec), 'sha256': sha_file(preview_spec),
                        'output': 'preview', 'preview': True,
                    })
                    self.assertFalse(outcome.is_error, outcome)
                    preview = outcome.structured_content
                    self.assertEqual(preview['status'], 'passed', preview)
                    rendered = Path(preview['output'])
                    report = preview['result']
                    self.assertEqual(report['inputs'][str(mounted)], mounted_sha256)
                    self.assertEqual(report['render_layer'], 'software_preview')
                    self.assertEqual([item.type for item in outcome.content], ['text', 'image', 'text', 'text'])
                    self.assertIn('Lua 执行通过', outcome.content[2].text)
                    thumbnail, = [item for item in outcome.content if isinstance(item, types.ImageContent)]
                    self.assertEqual(thumbnail.mime_type, 'image/png')
                    digest = sha_file(rendered / 'preview.png')
                    self.assertEqual(preview['outputs_sha256']['preview.png'], digest)
                    self.assertEqual(sha(b64decode(thumbnail.data, validate=True)), digest)
                    self.assertFalse(thumbnail.data in json.dumps(preview))
                    render = read_json(rendered / 'render.json')
                    self.assertEqual(len(render['paint']), count)
                    self.assertTrue(all(row['primitive'] == 'rect' for row in render['paint']))
                    with Image.open(rendered / 'preview.png') as image, Image.open(output / 'image/preview.png') as fit:
                        x, y = image.width // 2, image.height // 2
                        actual = image.crop((x - 72, y - 72, x + 72, y + 72))
                        expected = fit.resize((144, 144), Image.Resampling.NEAREST)
                        self.assertEqual(actual.convert('RGBa').tobytes(), expected.convert('RGBa').tobytes())
                self.assertEqual(sha_file(source), source_digest)

        asyncio.run(run())

    def test_scene_preview_returns_top_and_side_images_in_order(self):
        draft = self.project / 'layout.json'
        write_json(draft, {
            'schema': 1, 'kind': 'whitebox-pivot', 'version': '7.2', 'mode': 'beyond',
            'groups': [{
                'key': 'door', 'pivot_relative': [0, .5, .25],
                'parts': [{'name': 'door panel', 'shape_id': 10009001,
                           'position_m': [5, 1, 0], 'scale': [2, 2, .25]}],
            }],
        })
        digest = sha_file(draft)

        async def run():
            async with Client(self.server) as client:
                outcome = await client.call_tool('scene_preview', {
                    'input': draft.name, 'sha256': digest, 'output': 'scene',
                })
            self.assertFalse(outcome.is_error, outcome)
            response = outcome.structured_content
            self.assertEqual(response['status'], 'passed')
            output = self.outputs / 'scene'
            self.assertEqual(Path(response['output']), output)
            self.assertEqual(response['inputs_sha256']['input'], digest)
            report = response['result']
            self.assertEqual(report, read_json(output / 'manifest.json'))
            self.assertEqual(report['views']['top']['axes'], ['X', 'Z'])
            self.assertEqual(report['views']['side']['axes'], ['X', 'Y'])
            self.assertEqual(response['outputs_sha256']['manifest.json'], sha_file(output / 'manifest.json'))
            self.assertEqual([item.type for item in outcome.content], ['text', 'image', 'text', 'image', 'text', 'text'])
            self.assertIn('俯视', outcome.content[0].text)
            self.assertIn('侧视', outcome.content[2].text)
            images = [item for item in outcome.content if isinstance(item, types.ImageContent)]
            for name, image in zip(('top.png', 'side.png'), images, strict=True):
                self.assertEqual(image.mime_type, 'image/png')
                self.assertEqual(sha(b64decode(image.data, validate=True)), report['files'][name])
                self.assertEqual(sha_file(output / name), report['files'][name])
                self.assertEqual(response['outputs_sha256'][name], report['files'][name])
                self.assertFalse(image.data in json.dumps(response))

        asyncio.run(run())

    def test_asset_preview_returns_images_and_counts(self):
        source = self.project / "练习 图标.png"
        shutil.copyfile(PLUGIN / "samples/creator-demos/png/checkpoint-marker.png", source)
        digest = sha_file(source)
        args = {"input": source.name, "output": "素材对比", "max_controls": 20}

        async def run():
            async with Client(self.server) as client:
                outcome = await client.call_tool("asset_preview", args)
                response = outcome.structured_content
                self.assertFalse(outcome.is_error, outcome)
                self.assertEqual(response["status"], "passed")
                self.assertEqual(response["inputs_sha256"]["input"], digest)
                output = self.outputs / args["output"]
                self.assertEqual(Path(response["output"]), output)
                persisted = read_json(output / "report.json")
                candidates = response["result"]["candidates"]
                self.assertEqual(candidates, persisted["candidates"])
                counts = [candidate["controls"] for candidate in candidates]
                self.assertGreater(counts[0], 20)
                self.assertTrue(any(0 < count <= 20 for count in counts[1:]))
                for candidate in candidates:
                    with Image.open(output / candidate["display_preview"]) as image:
                        image.verify()
                best_name = response["result"]["recommendations"][0]
                best = next(row for row in candidates if row["name"] == best_name)
                self.assertEqual([item.type for item in outcome.content], ["text", "image", "text"])
                label, thumbnail, details = outcome.content
                self.assertIn(f"首选推荐 · {best_name} · {best['controls']} 个控件", label.text)
                self.assertIn("放大 4 倍", label.text)
                affordable = [row for row in candidates if 0 < row["controls"] <= best["controls"] * .75]
                compact = min(affordable, key=lambda row: (row["error"], row["controls"], row["name"]))
                self.assertIn(f"更省控件 · {compact['name']} · {compact['controls']} 个控件", label.text)
                self.assertEqual(thumbnail.mime_type, "image/png")
                self.assertEqual(json.loads(details.text), response)
                # Both panels must show the saved source/candidate at the same coordinates.
                with Image.open(BytesIO(b64decode(thumbnail.data))) as sheet:
                    for index, name in enumerate((persisted["display_source"], best["display_preview"],
                                                  compact["display_preview"])):
                        with Image.open(output / name) as rendered:
                            reference = rendered.convert("RGBA").resize((96, 96), Image.Resampling.NEAREST)
                        panel_width = (sheet.width - 2) // 3
                        x = (panel_width - 96) // 2 + index * (panel_width + 1)
                        actual = sheet.crop((x, 37, x + 96, 133))
                        for xy in ((48, 48), (41, 53), (51, 56)):
                            r, g, b, alpha = reference.getpixel(xy)
                            if alpha == 255:
                                self.assertEqual(actual.getpixel(xy), (r, g, b))
                        self.assertNotEqual(actual.getpixel((0, 0)), actual.getpixel((14, 0)))
                self.assertEqual(sha_file(source), digest)

                retry = await client.call_tool("asset_preview", args)
                self.assertTrue(retry.is_error)
                self.assertIn("Output exists", retry.content[0].text)
                self.assertIn("io.output_exists", retry.content[0].text)
                self.assertIn("换用尚不存在的输出目录", retry.content[0].text)
                self.assertEqual(read_json(output / "report.json"), persisted)
                invalid = await client.call_tool("asset_preview", {
                    "input": "entrance.gil", "output": "invalid-preview",
                })
                self.assertTrue(invalid.is_error)
                self.assertIn("asset.preview_invalid", invalid.structured_content["diagnostics"][0]["code"])
                self.assertFalse((self.outputs / "invalid-preview").exists())

        asyncio.run(run())

    def test_asset_generate_uses_reviewed_candidate_and_protects_inputs(self):
        source = self.project / "透明 检查点.png"
        shutil.copyfile(PLUGIN / "samples/creator-demos/png/checkpoint-marker.png", source)
        original = source.read_bytes()

        async def run():
            async with Client(self.server) as client:
                preview = await self.call(client, "asset_preview", {
                    "input": source.name, "output": "素材试算", "max_controls": 20, "display": [144, 96],
                })
                report = Path(preview["output"]) / "report.json"
                report_digest = preview["outputs_sha256"]["report.json"]
                self.assertEqual(sha_file(report), report_digest)
                self.assertEqual(sha_file(report.with_name("manifest.json")),
                                 preview["outputs_sha256"]["manifest.json"])
                chosen = preview["result"]["recommendations"][0]
                candidate = next(row for row in preview["result"]["candidates"] if row["name"] == chosen)
                args = {
                    "input": source.name, "sha256": preview["inputs_sha256"]["input"],
                    "report": str(report), "report_sha256": report_digest,
                    "candidate": chosen, "output": "图元交付",
                }
                delivered = await client.call_tool("asset_generate", args)
                self.assertFalse(delivered.is_error, delivered)
                response = delivered.structured_content
                self.assertEqual(response["status"], "passed")
                self.assertEqual(response["result"]["controls"], candidate["controls"])
                self.assertTrue(0 < candidate["controls"] <= 20)
                output = Path(response["output"])
                self.assertEqual(output, self.outputs / args["output"])
                self.assertEqual(read_json(output / "report.json")["preview_selection"],
                                 {"candidate": chosen, "preview_sha256": report_digest})
                self.assertEqual(sha_file(output / "preview.png"), sha_file(report.parent / candidate["preview"]))
                files = {"asset.json", "data.lua", "preview.png", "report.json", "manifest.json"}
                digests = response["outputs_sha256"]
                self.assertEqual(digests, {name: sha_file(output / name) for name in files})
                asset = read_json(output / "asset.json")
                self.assertEqual(len(asset["data"]["rects"]), candidate["controls"])
                lua = LuaRuntime().execute((output / "data.lua").read_text(encoding="utf-8"))
                self.assertEqual((lua.maxRects, len(lua.rects)), (candidate["controls"], candidate["controls"]))
                image, = [item for item in delivered.content if item.type == "image"]
                with Image.open(BytesIO(b64decode(image.data))) as thumbnail:
                    self.assertEqual(thumbnail.size, (144, 96))
                    thumbnail.verify()

                mounted = await client.call_tool("asset_generate", {
                    **args, "output": "可挂载交付", "template_index": 1234,
                })
                self.assertFalse(mounted.is_error, mounted)
                mounted_response = mounted.structured_content
                mount = mounted_response["result"]["mount"]
                self.assertEqual((mount["width"], mount["height"], mount["template_index"]), (144, 96, 1234))
                self.assertEqual(mounted_response["outputs_sha256"]["mounted.lua"], mount["sha256"])
                mounted_dir = Path(mounted_response["output"])
                self.assertEqual(sha_file(mounted_dir / "data.lua"), sha_file(output / "data.lua"))
                self.assertEqual(read_json(mounted_dir / "beyond.json")["scripts"][0]["sha256"], mount["sha256"])
                image, = [item for item in mounted.content if item.type == "image"]
                with Image.open(BytesIO(b64decode(image.data))) as thumbnail:
                    self.assertEqual(thumbnail.size, (144, 96))

                verified_args = {
                    "input": str(output / "manifest.json"), "sha256": digests["manifest.json"], "artifacts_only": True,
                }
                verification = (await self.call(client, "verify", verified_args))["result"]
                self.assertEqual(verification["artifact_check"], "passed")
                self.assertEqual(verification["source_check"], "not_checked")
                source_verification = (await self.call(client, "verify", {
                    **verified_args, "artifacts_only": False,
                }, "failed"))["result"]
                self.assertEqual(source_verification["diagnostics"][0]["code"], "verify.artifacts_only_required")
                data_file = output / "data.lua"
                original_data = data_file.read_bytes()
                data_file.write_bytes(original_data + b"\n")
                changed = (await self.call(client, "verify", verified_args, "failed"))["result"]
                self.assertEqual(changed["artifact_changes"], ["data.lua"])
                data_file.write_bytes(original_data)

                repeat = await client.call_tool("asset_generate", args)
                self.assertTrue(repeat.is_error)
                self.assertIn("io.output_exists", repeat.content[0].text)
                self.assertEqual(digests, {name: sha_file(output / name) for name in files})
                self.assertEqual(sha_file(report), report_digest)
                self.assertEqual(source.read_bytes(), original)

                other = "grid-25"
                alternative = await self.call(client, "asset_generate", {
                    **args, "candidate": other, "output": "其他候选",
                })
                self.assertEqual(alternative["result"]["controls"], 11)
                self.assertEqual(alternative["result"]["preview_selection"]["candidate"], other)

                for name, detail in (("original", "exceeds a declared constraint"),
                                     ("unknown-candidate", "Expected an exact preview candidate name")):
                    refused = await client.call_tool("asset_generate", {**args, "candidate": name, "output": name})
                    self.assertTrue(refused.is_error)
                    diagnostic, = refused.structured_content["diagnostics"]
                    self.assertEqual(diagnostic["code"], "asset.generate_invalid")
                    self.assertIn(detail, diagnostic["detail"])
                    self.assertFalse((self.outputs / name).exists())

                foreign = self.root / "report.json"
                shutil.copyfile(report, foreign)
                outside = await client.call_tool("asset_generate", {**args, "report": str(foreign), "output": "outside"})
                self.assertTrue(outside.is_error)
                self.assertIn("Path outside allowed", outside.content[0].text)
                self.assertFalse((self.outputs / "outside").exists())

                source.write_bytes(original + b"\n")
                stale_input = await client.call_tool("asset_generate", {**args, "output": "stale-input"})
                self.assertTrue(stale_input.is_error)
                self.assertIn("Input digest mismatch: input", stale_input.content[0].text)
                changed = await client.call_tool("asset_generate", {
                    **args, "sha256": sha_file(source), "output": "stale-input",
                })
                self.assertTrue(changed.is_error)
                self.assertIn("Preview source digest differs", changed.structured_content["diagnostics"][0]["detail"])
                self.assertFalse((self.outputs / "stale-input").exists())
                source.write_bytes(original)

                report.write_bytes(report.read_bytes() + b"\n")
                stale_report = await client.call_tool("asset_generate", {**args, "output": "stale-report"})
                self.assertTrue(stale_report.is_error)
                self.assertIn("Input digest mismatch: report", stale_report.content[0].text)
                self.assertFalse((self.outputs / "stale-report").exists())

        asyncio.run(run())

    def test_asset_preview_labels_original_only_once_when_it_is_recommended(self):
        source = self.project / "灰阶.png"
        with Image.new("RGBA", (8, 8)) as image:
            for index in range(64):
                shade = 4 * index
                image.putpixel((index % 8, index // 8), (shade, shade, shade, 255))
            image.save(source)

        async def run():
            async with Client(self.server) as client:
                outcome = await client.call_tool("asset_preview", {
                    "input": source.name, "output": "灰阶试算",
                })
                self.assertFalse(outcome.is_error, outcome)
                self.assertEqual(outcome.structured_content["result"]["recommendations"][0], "original")
                self.assertEqual([item.type for item in outcome.content], ["text", "image", "text"])
                self.assertEqual(outcome.content[0].text.count("original · 64 个控件"), 1)
                self.assertIn("离线参考", outcome.content[0].text)
                self.assertIn("挂载前", outcome.content[0].text)
                budget = outcome.structured_content["result"]["checks"]["budget"]
                self.assertIsNone(budget["limit"])
                self.assertEqual(budget["trial_limit"], 96)
                self.assertIn("更省控件", outcome.content[0].text)

        asyncio.run(run())

    def test_shape_source_can_go_from_review_to_generated_asset(self):
        source = self.project / 'highlight.json'
        write_json(source, {'schema': 1, 'size': [12, 8], 'shapes': [
            {'kind': 'rect', 'box': [2, 3, 9, 4], 'color': [250, 232, 104, 255]},
        ]})

        async def run():
            async with Client(self.server) as client:
                review = await self.call(client, 'asset_preview', {'input': source.name, 'max_controls': 8,
                                                                   'output': 'trial'})
                delivered = await self.call(client, 'asset_generate', {
                    'input': source.name, 'sha256': sha_file(source),
                    'report': str(Path(review['output']) / 'report.json'),
                    'report_sha256': review['outputs_sha256']['report.json'],
                    'candidate': review['result']['recommendations'][0], 'output': 'highlight',
                })
                self.assertEqual(delivered['result']['source_kind'], 'shapes')
                self.assertEqual((Path(delivered['output']) / 'source.json').read_bytes(), source.read_bytes())

        asyncio.run(run())

    def test_compare_templates_generates_replayable_text_rows(self):
        from lupa import LuaRuntime
        canvas = self.configure_canvas()
        source = self.project / "软边徽章.png"
        with Image.new("RGBA", (24, 8)) as im:
            im.putdata([(x * 8, y * 30, 88, 40 + x * 8 if x != 3 else 0)
                        for y in range(8) for x in range(24)])
            im.save(source)

        async def run():
            async with Client(self.server) as client:
                outcome = await client.call_tool("asset_preview", {
                    "input": source.name, "output": "模板比较", "target": "compare",
                    "max_controls": 12, "display": [24, 8],
                })
                self.assertFalse(outcome.is_error, outcome)
                reply = outcome.structured_content
                review = reply["result"]
                self.assertEqual(set(review["by_template"]), {"image", "textbox"})
                chosen = review["by_template"]["textbox"]
                self.assertEqual(chosen, "rgba-rows")
                row = next(r for r in review["candidates"] if r["name"] == chosen)
                self.assertEqual((row["controls"], row["error"]), (8, 0))
                self.assertIn("文本编码参考", outcome.content[0].text)
                generated = await client.call_tool("asset_generate", {
                    "input": source.name, "sha256": reply["inputs_sha256"]["input"],
                    "report": str(Path(reply["output"]) / "report.json"),
                    "report_sha256": reply["outputs_sha256"]["report.json"], "candidate": chosen,
                    "template_index": 1234, "output": "文本挂载", "preview": canvas,
                })
                self.assertFalse(generated.is_error, generated)
                if canvas:
                    self.assert_mounted_preview(generated)
                result = generated.structured_content
                out = Path(result["output"])
                self.assertEqual(result["result"]["mount"]["template_kind"], "textbox")
                self.assertEqual(result["result"]["text_utf8_bytes"], row["text_utf8_bytes"])
                tiles = LuaRuntime().execute((out / "data.lua").read_text(encoding="utf-8")).tiles
                expected = read_json(out / "asset.json")["data"]["tiles"]
                self.assertEqual([tiles[i].text for i in range(1, len(tiles) + 1)], [t["text"] for t in expected])
                self.assertIn("<color=#00000000>", tiles[1].text)
                self.assertEqual(read_json(out / "beyond.json")["scripts"][0]["sha256"], sha_file(out / "mounted.lua"))

        asyncio.run(run())

    def test_text_cutoff_survives_review_mount_and_lua_replay(self):
        canvas = self.configure_canvas()
        source = self.project / '彩色条.png'
        stripe = [(255, 0, 0, 255), (255, 255, 255, 127), (0, 255, 0, 128), (0, 0, 255, 255)]
        with Image.new('RGBA', (4, 2)) as image:
            image.putdata(stripe + [(255, 0, 0, 50)] * 4)
            image.save(source)

        async def run():
            async with Client(self.server) as client:
                for target in ('text', 'compare'):
                    trial = await self.call(client, 'asset_preview', {
                        'input': source.name, 'output': target, 'target': target,
                        'max_controls': 4, 'alpha_min': 128,
                    })
                    review = trial['result']
                    if target == 'compare':
                        self.assertEqual(set(review['by_template']), {'image', 'textbox'})
                        choice = review['by_template']['textbox']
                    else:
                        self.assertTrue(all(name.startswith('rgba-rows') for name in review['recommendations']))
                        choice = review['recommendations'][0]
                    row = next(r for r in review['candidates'] if r['name'] == choice)
                    self.assertEqual((row['parameters']['alpha_min'], row['controls']), (128, 1))
                    result = await client.call_tool('asset_generate', {
                        'input': source.name, 'sha256': trial['inputs_sha256']['input'],
                        'report': str(Path(trial['output']) / 'report.json'),
                        'report_sha256': trial['outputs_sha256']['report.json'], 'candidate': choice,
                        'output': target + '-mounted', 'template_index': 1234, 'preview': canvas,
                    })
                    self.assertFalse(result.is_error, result)
                    if canvas:
                        self.assert_mounted_preview(result)
                    output = Path(result.structured_content['output'])
                    self.assertEqual(sha_file(output / 'preview.png'), row['preview_sha256'])
                    tiles = LuaRuntime().execute((output / 'data.lua').read_text(encoding='utf-8')).tiles
                    self.assertEqual(len(tiles), 1)
                    self.assertEqual(tiles[1].text, '<color=#ff0000>█</color><color=#00000000>█</color>'
                                                   '<color=#00ff0080>█</color><color=#0000ff>█</color>')

        asyncio.run(run())

    def test_asset_budget_context_across_stdio(self):
        source = self.project / "方块.png"
        Image.new("RGBA", (4, 4), (34, 60, 96, 255)).save(source)

        async def run():
            async with Client(self.server) as client:
                args = {"input": source.name, "output": "三份试算", "max_controls": 3,
                        "control_context": {"screen_used": 9993, "reserve": 1, "instances": 3}}
                out = await client.call_tool("asset_preview", args)
                self.assertFalse(out.is_error, out)
                result = out.structured_content
                self.assertEqual(result["result"]["checks"]["budget"]["limit"], 2)
                self.assertIn("每份 1 个控件 · 同屏 3 份共新增 3 个控件", out.content[0].text)
                generated = await client.call_tool("asset_generate", {
                    "input": source.name, "sha256": result["inputs_sha256"]["input"],
                    "candidate": result["result"]["recommendations"][0], "output": "三份交付",
                    "report": str(Path(result["output"]) / "report.json"),
                    "report_sha256": result["outputs_sha256"]["report.json"],
                })
                self.assertFalse(generated.is_error, generated)
                self.assertIn("同屏 3 份共新增 3 个控件", generated.content[1].text)
                exhausted = await client.call_tool("asset_preview", {
                    **args, "output": "零预算试算", "max_controls": 0,
                })
                self.assertFalse(exhausted.is_error, exhausted)
                self.assertEqual(exhausted.structured_content["result"]["recommendations"], [])
                self.assertIn("可新增 0 个控件", exhausted.content[0].text)
                for context in ({"group_used": 0}, {"screen_used": 1, "typo": 0}, {"screen_used": True}):
                    invalid = await client.call_tool("asset_preview", {
                        **args, "output": "无效上下文", "control_context": context,
                    })
                    self.assertTrue(invalid.is_error)
                self.assertFalse((self.outputs / "无效上下文").exists())

        asyncio.run(run())

    def test_asset_generate_rejects_lost_foreground_and_preserves_transparent_input(self):
        sparse = self.project / "单像素.png"
        transparent = self.project / "全透明.png"
        with Image.new("RGBA", (32, 32)) as image:
            image.save(transparent)
            image.putpixel((16, 16), (255, 0, 0, 255))
            image.save(sparse)

        async def run():
            async with Client(self.server) as client:
                source_digest = sha_file(sparse)
                sparse_preview = await self.call(client, "asset_preview", {
                    "input": sparse.name, "output": "单像素试算", "max_controls": 20,
                })
                self.assertTrue(sparse_preview["result"]["has_foreground"])
                candidate = "smaller-grid"
                row = next(row for row in sparse_preview["result"]["candidates"] if row["name"] == candidate)
                self.assertEqual(row["controls"], 0)
                self.assertTrue(row["within_budget"])
                self.assertNotIn(candidate, sparse_preview["result"]["recommendations"])
                sparse_report = Path(sparse_preview["output"]) / "report.json"
                report_digest = sparse_preview["outputs_sha256"]["report.json"]
                rejected = await client.call_tool("asset_generate", {
                    "input": sparse.name, "sha256": source_digest, "report": str(sparse_report),
                    "report_sha256": report_digest, "candidate": candidate, "output": "无效交付",
                })
                self.assertTrue(rejected.is_error)
                diagnostic, = rejected.structured_content["diagnostics"]
                self.assertEqual(diagnostic["code"], "asset.foreground_lost")
                self.assertIn("丢失全部可见内容", diagnostic["message"])
                self.assertFalse((self.outputs / "无效交付").exists())

                cli_output = self.outputs / "无效终端交付"
                cli = await asyncio.to_thread(subprocess.run, [
                    sys.executable, "-X", "utf8", "-B", str(PLUGIN / "scripts/qianxing.py"), "assets", "generate",
                    "--from-preview", str(sparse_report), "--candidate", candidate, "--out", str(cli_output),
                ], capture_output=True, encoding="utf-8", timeout=30)
                self.assertEqual(cli.returncode, 2, cli.stderr)
                self.assertEqual(json.loads(cli.stderr)["diagnostics"], [diagnostic])
                self.assertFalse(cli_output.exists())
                self.assertEqual(sha_file(sparse), source_digest)
                self.assertEqual(sha_file(sparse_report), report_digest)

                no_candidate = await client.call_tool("asset_preview", {
                    "input": sparse.name, "output": "单像素粗网格试算", "max_controls": 20, "step": 2,
                })
                self.assertFalse(no_candidate.is_error, no_candidate)
                self.assertEqual(no_candidate.structured_content["result"]["recommendations"], [])
                self.assertIn("asset_search_no_candidate", no_candidate.content[-1].text)
                self.assertEqual([item.type for item in no_candidate.content], ["text", "image", "text"])
                self.assertIn("网格参考 · original · 0 个控件 · 预算内 · 未保留前景", no_candidate.content[0].text)

                blank_preview = await client.call_tool("asset_preview", {
                    "input": transparent.name, "output": "全透明试算", "max_controls": 20,
                })
                self.assertFalse(blank_preview.is_error, blank_preview)
                preview = blank_preview.structured_content
                self.assertFalse(preview["result"]["has_foreground"])
                self.assertIn("全透明", blank_preview.content[0].text)
                blank = await client.call_tool("asset_generate", {
                    "input": transparent.name, "sha256": preview["inputs_sha256"]["input"],
                    "report": str(Path(preview["output"]) / "report.json"),
                    "report_sha256": preview["outputs_sha256"]["report.json"],
                    "candidate": preview["result"]["recommendations"][0], "output": "全透明交付",
                })
                self.assertFalse(blank.is_error, blank)
                self.assertIn("0 个控件 · 预算内 · 全透明", blank.content[1].text)
                self.assertEqual(blank.structured_content["result"]["controls"], 0)
                self.assertFalse(blank.structured_content["result"]["has_foreground"])
                data = self.outputs / "全透明交付" / "data.lua"
                lua = LuaRuntime().execute(data.read_text(encoding="utf-8"))
                self.assertEqual((lua.maxRects, len(lua.palette), len(lua.rects)), (0, 0, 0))

        asyncio.run(run())

    def test_common_failures_include_recovery_and_original_details(self):
        async def run():
            unbound = StdioServerParameters(command=sys.executable, args=self.server.args[:-4],
                                           env=self.workspace_environment())
            async with Client(unbound) as client:
                denied = await client.call_tool("project_inspect", {"input": "entrance.gil"})
                self.assertTrue(denied.is_error)
                self.assertIn("mcp.workspace_required", denied.content[0].text)
                self.assertIn("尚未绑定工程目录", denied.content[0].text)
                self.assertIn("MILIASTRA_WONDERLAND_PROJECT_ROOT", denied.content[0].text)
                self.assertIn("Open a workspace", denied.content[0].text)

                version = await self.call(client, "docs_search", {"version": "1.0.0", "query": "节点"}, "failed")
                diagnostic, = version["result"]["diagnostics"]
                self.assertEqual(diagnostic["code"], "platform.version_unknown")
                self.assertIn("核对游戏内版本", diagnostic["message"])
                self.assertIn("7.2", diagnostic["supported_versions"])
                self.assertEqual(diagnostic["detail"], "Unknown platform version: 1.0.0")

            async with Client(self.server) as client:
                absent = await client.call_tool("project_inspect", {"input": "缺失 关卡.gil"})
                self.assertTrue(absent.is_error)
                self.assertIn("io.input_missing", absent.content[0].text)
                self.assertIn("缺失 关卡.gil", absent.content[0].text)
                self.assertIn("请核对文件名、扩展名", absent.content[0].text)
                self.assertIn("Input file missing", absent.content[0].text)
                outside = await client.call_tool("project_inspect", {"input": "../other.gil"})
                self.assertTrue(outside.is_error)
                self.assertIn("io.outside_allowed_roots", outside.content[0].text)
                self.assertIn("从已授权目录选择", outside.content[0].text)
                self.assertIn("Path outside allowed project/output roots", outside.content[0].text)
                changed = await client.call_tool("project_inspect", {
                    "input": "entrance.gil", "sha256": "0" * 64,
                })
                self.assertTrue(changed.is_error)
                self.assertIn("mcp.input_sha256_mismatch", changed.content[0].text)
                self.assertIn("SHA-256 校验值不一致", changed.content[0].text)
                self.assertIn("Input digest mismatch: input", changed.content[0].text)

                job = self.project / "invalid-job.json"
                write_json(job, [])
                rejected = await self.call(client, "produce", {
                    "spec": job.name, "sha256": sha_file(job), "output": "invalid-job",
                }, "failed")
                self.assertEqual(rejected["error"], "制作任务配置必须是 JSON 对象。")
                self.assertEqual(rejected["result"]["evidence"]["specification"]["status"], "failed")
                self.assertFalse((self.outputs / "invalid-job").exists())

        asyncio.run(run())

    @unittest.skipUnless(sys.platform == "win32" and shutil.which("node"), "Windows Node.js required")
    def test_junction_diagnostic_keeps_the_link_component(self):
        from portable_delivery import collect

        child = self.project / "actual"
        child.mkdir()
        (child / "entrance.gil").write_bytes(self.raw)
        project_link = self.root / "Documents"
        output_link = self.root / "Output link"
        child_link = self.project / "子目录联接"
        for link, target in (
            (project_link, self.project), (output_link, self.outputs), (child_link, child),
        ):
            subprocess.run([
                "node", "-e", "require('node:fs').symlinkSync(process.argv[1], process.argv[2], 'junction')",
                str(target), str(link),
            ], check=True, capture_output=True, timeout=10)
            self.addCleanup(link.rmdir)

        job = self.project / "portable.json"
        write_json(job, {"schema": 2})
        with self.assertRaisesRegex(ValueError, "Linked portable input: .*子目录联接"):
            collect(job, {"dependencies": [f"{child_link.name}/entrance.gil"]})

        async def check_link(client, tool, args, link):
            outcome = await client.call_tool(tool, args)
            self.assertTrue(outcome.is_error, outcome)
            message = outcome.content[0].text
            problem, = json.loads(message[message.index("{"):])["diagnostics"]
            self.assertEqual(problem["code"], "io.linked_path")
            self.assertEqual(Path(problem["source"]), link)
            self.assertIn("目录联接", problem["message"])
            self.assertIn("文件夹的实际位置", problem["message"])
            self.assertIn("Linked", problem["detail"])

        async def run():
            for project, output, tool, args, link in (
                (project_link / "actual", self.outputs, "project_inspect", {"input": "entrance.gil"}, project_link),
                (self.project, output_link, "asset_preview", {"input": "entrance.gil", "output": "review"}, output_link),
                (self.project, self.outputs, "project_inspect", {"input": "子目录联接/entrance.gil"}, child_link),
            ):
                server = StdioServerParameters(
                    command=sys.executable,
                    args=[*self.server.args[:-4], "--project", str(project), "--output-root", str(output)],
                    env=self.workspace_environment(),
                )
                async with Client(server) as client:
                    await check_link(client, tool, args, link)

            roots = [project_link / "actual"]

            async def list_roots(_):
                return types.ListRootsResult(roots=[types.Root(uri=path.as_uri()) for path in roots])

            server = StdioServerParameters(command=sys.executable, args=self.server.args[:-4],
                                           env=self.workspace_environment())
            async with Client(server, list_roots_callback=list_roots, mode="legacy") as client:
                await check_link(client, "project_inspect", {"input": "entrance.gil"}, project_link)
                roots.append(self.project)
                result = await self.call(client, "project_inspect", {"input": "entrance.gil"})
                self.assertEqual(result["inputs_sha256"]["input"], sha(self.raw))

        asyncio.run(run())

    def test_timeout_points_to_the_matching_setting(self):
        from miliastra.mcp.bridge import Bridge

        async def run():
            bridge = Bridge()
            with patch.object(bridge, "_call", side_effect=TimeoutError):
                for tool, variable in (
                    ("docs_search", "MILIASTRA_WONDERLAND_MCP_TIMEOUT_SECONDS"),
                    ("graph_build", "MILIASTRA_WONDERLAND_MCP_BUILD_TIMEOUT_SECONDS"),
                ):
                    result = await bridge.call(tool, {})
                    self.assertEqual(result["status"], "failed")
                    problem, = result["diagnostics"]
                    self.assertEqual(problem["code"], "mcp.timeout")
                    self.assertIn("任务超过插件设定", problem["message"])
                    self.assertIn(variable, problem["message"])
                    self.assertEqual(problem["detail"], "MCP operation exceeded its total timeout")

        asyncio.run(run())

    def test_graph_compiles_with_default_output_and_continues_into_reviewed_gil_edit(self):
        from ayaya_bridge import RUNTIME
        from level_inventory import inspect_file
        from miliastra.mcp.workspace import workspace_outputs

        data = self.root / "plugin data" / ("a" * 40)
        compiler_temp = self.root / "t"
        compiler_temp.mkdir()
        output_root = workspace_outputs(data, self.project.resolve())
        server = StdioServerParameters(
            command=self.server.command, args=self.server.args[:-2],
            env={
                **self.workspace_environment(),
                "MILIASTRA_WONDERLAND_PLUGIN_DATA": str(data),
                "TEMP": str(compiler_temp), "TMP": str(compiler_temp), "TMPDIR": str(compiler_temp),
            },
        )
        template = (RUNTIME / "assets/gil-templates/server"
                    / "autowire_templates_test2_server_direct_export_v2.gil")
        template_digest = sha_file(template)
        source = self.project / 'graph.py'
        source.write_text(
            '"""\ngraph_id: server_mcp_delivery_test\ngraph_name: EntryLog\ngraph_type: server\n"""\n'
            'from app.runtime.engine.graph_prelude_server import *\n'
            'class EntryLog:\n'
            '    def __init__(self, game, owner_entity):\n'
            '        self.game = game\n'
            '        self.owner_entity = owner_entity\n'
            '    def on_实体创建时(self, 事件源实体, 事件源GUID):\n'
            '        打印字符串(self.game, 字符串="ready")\n'
            '    def register_handlers(self):\n'
            '        return\n',
            encoding='utf-8',
        )
        job = {"schema": 1, "graphs": [{"source": source.name}], "formats": ["gia"]}
        write_json(self.project / "build.json", job)
        write_json(self.project / "gil-build.json", {**job, "formats": ["gia", "gil"]})
        invalid = self.project / "invalid.py"
        invalid.write_text(source.read_text(encoding="utf-8").replace("打印字符串", "不存在的节点"), encoding="utf-8")
        write_json(self.project / "invalid-build.json", {**job, "graphs": [{"source": invalid.name}]})

        async def run():
            async with Client(server) as client:
                query = await self.call(client, "nodes_lookup", {"scope": "server", "query": "实体创建时有哪些事件端口？", "limit": 1})
                node, = query["result"]["nodes"]
                self.assertEqual((node["name"], node["matched_name"]), ("实体创建时", "实体创建时"))
                rejected = await self.call(client, "graph_build", {
                    "spec": "gil-build.json", "output": "blocked",
                }, "failed")
                self.assertIsNone(rejected["output"])
                failed = await self.call(client, "graph_build", {
                    "spec": "invalid-build.json", "output": "invalid",
                }, "failed")
                self.assertIn("validate-0 failed", failed["error"])
                self.assertIsNone(failed["output"])
                self.assertEqual(list(output_root.iterdir()), [])
                self.assertEqual(list(compiler_temp.iterdir()), [])
                checked = await self.call(client, "graph_check", {"input": source.name, "job": "build.json"})
                self.assertEqual(checked["result"]["checks"]["project_resources"]["status"], "passed")
                compiled = await self.call(client, "graph_build", {"spec": source.name, "output": "compiled"})
                refs = compiled["result"]["official_node_references"]
                self.assertIn("实体创建时", {row["call"] for rows in refs.values() for row in rows})
                gia, = compiled["result"]["gia"]
                self.assertEqual(Path(compiled["output"]), output_root / "compiled")
                compiled_file = output_root / "compiled" / gia
                self.assertEqual(sha_file(compiled_file), compiled["outputs_sha256"][gia])
                self.assertEqual(compiled["inputs_sha256"]["spec"], sha_file(source))
                artifact, = compiled["result"]["graph_artifacts"]
                self.assertEqual((artifact["path"], artifact["sha256"]), (gia, sha_file(compiled_file)))
                graph, = artifact["graphs"]
                actual, = inspect_file(compiled_file)["graphs"]
                self.assertEqual(graph, {key: actual[key] for key in ("name", "id", "stored_nodes")})

                export_log = (compiled_file.parent.parent / "logs/gia-export.txt").read_text(encoding="utf-8")
                log_prefix = "- output_dir: "
                compiler_output, = (Path(line.removeprefix(log_prefix)) for line in export_log.splitlines()
                                    if line.startswith(log_prefix))
                self.assertTrue(compiler_output.is_relative_to(compiler_temp.resolve()))
                self.assertEqual(list(compiler_temp.iterdir()), [])
                self.assertEqual(list(output_root.iterdir()), [output_root / "compiled"])

                base = {"input": "entrance.gil", "sha256": sha_file(self.project / "entrance.gil")}
                plan = await self.call(client, "native_plan", {
                    **base, "output": "review",
                    "patch": {
                        "schema": 2, "allowed_top_level_fields": [10],
                        "operations": [{"op": "append_graph", "source": str(compiled_file)}],
                    },
                })
                applied = await self.call(client, "native_apply", {
                    **plan["result"]["apply_arguments"], "output": "updated",
                })
                inserted, = applied["result"]["operations"]
                self.assertEqual((inserted["graph_id"], inserted["graph_name"], inserted["graph_kind"]),
                                 (graph["id"], graph["name"], "ordinary"))
                exported = Path(applied["output"]) / "level.gil"
                inventory = inspect_file(exported)
                self.assertIn("EntryLog", {graph["name"] for graph in inventory["graphs"]})
                self.assertEqual(sha_file(exported), applied["outputs_sha256"]["level.gil"])
                self.assertEqual((self.project / "entrance.gil").read_bytes(), self.raw)
                self.assertEqual(sha_file(template), template_digest)

        asyncio.run(run())

    def test_composite_definition_checks_as_a_resource_and_builds_with_its_caller(self):
        # Use the public authoring example so the documented standalone source stays usable.
        syntax = (PLUGIN / "references/graph-code/graph-code-syntax.md").read_text(encoding="utf-8")
        composite = syntax.split("### 复合节点文件结构", 1)[1].split("```python\n", 1)[1].split("\n```", 1)[0]
        library = self.project / "resources" / "复合节点库"
        library.mkdir(parents=True)
        source = library / "加法模块.py"
        source.write_text(composite, encoding="utf-8")
        timer = ('        启动定时器(self.game, 目标实体=self.owner_entity, 定时器名称="clock", '
                 '是否循环=False, 定时器序列=[0.1, 0.11])\n')
        invalid_timer = composite.replace('        结果: ', timer + '        结果: ')
        (library / 'unused.py').write_text(
            invalid_timer.replace('composite_add_integers', 'composite_unused').replace('整数求和', '未调用复合'),
            encoding='utf-8',
        )
        module = source.relative_to(self.project).as_posix()
        caller = self.project / "计数.py"
        graph = syntax.split("### 节点图文件结构", 1)[1].split("```python\n", 1)[1].split("\n```", 1)[0]
        caller.write_text(graph.replace("self.owner_entity = owner_entity",
                                        "self.owner_entity = owner_entity\n        self.求和 = 整数求和(game, owner_entity)")
                               .replace("加法运算(self.game, 左值=1, 右值=1)", "self.求和.计算(参数1=1, 参数2=1)"), encoding="utf-8")
        write_json(self.project / "graphs.json", {"schema": 1, "graphs": [{"source": caller.name}],
                                                  "project_resources": "resources"})

        async def run():
            async with Client(self.server) as client:
                result = await self.call(client, "graph_check", {"input": module})
                self.assertEqual(result["result"]["diagnostics"], [])
                rejected = await self.call(client, "graph_build", {"spec": module, "output": "orphan"}, "failed")
                self.assertIn("调用图", rejected["error"])
                self.assertFalse((self.outputs / "orphan").exists())
                checked = await self.call(client, "graph_check", {"input": caller.name, "job": "graphs.json"})
                self.assertEqual(checked["result"]["status"], "passed")
                compiled = await self.call(client, "graph_build", {"spec": "graphs.json", "output": "with-module"})
                report = read_json(Path(compiled["output"]) / compiled["result"]["report"])
                self.assertEqual([g["name"] for g in report["graphs"]], ["计数示例"])
                self.assertEqual([g["name"] for g in report["composite_graphs"]], ["整数求和"])
                self.assertEqual(set(report['composite_source_checks']), {'composite_add_integers'})
                self.assertEqual(report['composite_source_checks']['composite_add_integers']['resource'],
                                 '复合节点库/加法模块.py')
                artifact, = compiled["result"]["graph_artifacts"]
                self.assertEqual(artifact["composite_graphs"][0]["id"], report["composite_graphs"][0]["id"])
                source.write_text(invalid_timer, encoding='utf-8')
                failed = await self.call(client, 'graph_build', {'spec': 'graphs.json', 'output': 'bad-module'}, 'failed')
                diagnostic, = failed['diagnostics']
                self.assertEqual(diagnostic['code'], 'graph.timer.interval')
                self.assertEqual(Path(diagnostic['source']).as_posix(), '复合节点库/加法模块.py')
                self.assertFalse((self.outputs / 'bad-module').exists())
                source.write_text(composite.replace('pin_type="整数"', 'pin_type="泛型"'), encoding="utf-8")
                failed = await self.call(client, "graph_check", {"input": module}, "failed")
                self.assertTrue(failed["result"]["diagnostics"])
                self.assertEqual(Path(failed["result"]["diagnostics"][0]["source"]), source)

        asyncio.run(run())

    def test_rebinds_named_ui_templates_when_moving_a_prototype(self):
        from joint_simulator import script_from_gil
        from level_authoring import compile_spec, inspect_bindings, ui_records, with_template_alias
        from level_inventory import fields, unique, vals

        mapping = 'round.lua'
        source = self.project / mapping
        source.write_text('function OnStart() print(Widgets.Label, Widgets.Hit) end\n', encoding='utf-8')
        templates = [{'name': 'Label', 'kind': 'text'}, {'name': 'Hit', 'kind': 'area', 'size': [160, 80]}]
        original, prototype = compile_spec({
            'schema': 'miliastra-level-spec/v1', 'id': 'prototype',
            'scripts': [{'name': mapping, 'source': mapping, 'templates_as': 'Widgets'}],
            'root_script': mapping, 'templates': templates,
        }, self.project)
        (self.project / 'lobby.lua').write_text('function OnStart() print("lobby") end\n', encoding='utf-8')
        destination, existing = compile_spec({
            'schema': 'miliastra-level-spec/v1', 'id': 'lobby',
            'root_script': 'lobby.lua', 'scripts': [{'name': 'lobby.lua', 'source': 'lobby.lua'}],
            'templates': [{'name': 'LobbyTitle', 'kind': 'text'}, {'name': 'LobbyScore', 'kind': 'text'}],
        }, self.project)
        target = self.project / 'lobby.gil'
        target.write_bytes(destination)

        async def run():
            async with Client(self.server) as client:
                request = {'input': target.name, 'sha256': sha_file(target)}
                indexed = (await self.call(client, 'project_inspect', request))['result']
                objects = {obj['key']: obj for obj in indexed['objects']}
                layout, = (key for key, obj in objects.items() if obj['name'] == 'Layout')
                group, = (row['target'] for row in indexed['references']
                          if row['source'] == layout and row['relation'] == 'ui_child')
                root, = (row['target'] for row in indexed['references']
                         if row['source'] == group and row['relation'] == 'ui_root_control')
                mount = objects[root]['id']
                operation = {'op': 'append_client_ui', 'source': mapping, 'mapping': mapping,
                             'mount_guid': mount, 'templates': templates, 'templates_as': 'Widgets'}
                patch = {'schema': 2, 'allowed_top_level_fields': [9, 50], 'operations': [operation]}
                for changes in ({'mapping': 'lobby.lua'}, {'templates': [{'name': 'LobbyTitle', 'kind': 'text'}]}):
                    rejected = await self.call(client, 'native_plan', {
                        **request, 'output': 'conflict', 'patch': {**patch, 'operations': [{**operation, **changes}]},
                    }, 'failed')
                    self.assertIn('lobby.lua' if 'mapping' in changes else 'LobbyTitle', rejected['error'])
                    self.assertFalse((self.outputs / 'conflict').exists())
                reviewed = await self.call(client, 'native_plan', {**request, 'output': 'review', 'patch': patch})
                applied = await self.call(client, 'native_apply', {**reviewed['result']['apply_arguments'], 'output': 'installed'})
                data = (Path(applied['output']) / 'level.gil').read_bytes()
                self.assertEqual(target.read_bytes(), destination)
                report = applied['result']
                self.assertEqual(report['readback']['changed_top_level_fields'], [9, 50])
                self.assertTrue(report['readback']['protected_bytes_unchanged'])
                detail, = report['operations']
                ids = {t['name']: detail['templates'][t['name']]['template_guid'] for t in templates}
                self.assertEqual(set(ids), {'Label', 'Hit'})
                self.assertTrue(all(ids[name] != prototype['template_indices'][name] for name in ids))
                mounted = script_from_gil(data, mapping)[0].encode('utf-8')
                self.assertEqual(mounted, with_template_alias(source.read_bytes(), 'Widgets', ids))
                old_mounted = script_from_gil(original, mapping)[0].encode('utf-8')
                self.assertNotEqual(mounted, old_mounted)
                with self.assertRaisesRegex(ValueError, '原始Lua'):
                    with_template_alias(b'\xef\xbb\xbf' + old_mounted, 'Widgets', ids)
                self.assertEqual(detail['source_sha256'], sha_file(source))
                self.assertEqual(detail['mounted_lua_sha256'], sha(mounted))
                after = inspect_bindings(data)
                slots = {}
                for record in ui_records(data):
                    for meta in map(fields, vals(record, 502)):
                        if (unique(meta, 501, 0), unique(meta, 502, 0)) == (2, 6):
                            slots[unique(record, 501, 0)] = unique(fields(unique(meta, 12)), 501, 0)
                standalone = [row for row in after['templates'] if row['name'] in ('LobbyTitle', 'LobbyScore', 'Label', 'Hit')]
                self.assertEqual(len({slots[row['template_guid']] for row in standalone}), 4)
                self.assertTrue(all(slots[row['template_guid']] == slots[row['entry_guid']] for row in standalone))
                for category in ('templates', 'scripts', 'script_bindings'):
                    for item in existing[category]:
                        self.assertIn(item, after[category])
                self.assertIn({'control_guid': mount, 'control_name': objects[root]['name'],
                               'script_guid': detail['script_guid'], 'mapping_found': True}, after['script_bindings'])

        asyncio.run(run())

    def test_trace_preview_write_and_verify(self):
        sample = PLUGIN / "samples/creator-demos/gil"
        self.assertEqual(self.raw, (sample / "entrance.gil").read_bytes())

        async def run():
            async with Client(self.server) as client:
                inp = {"input": "entrance.gil"}
                full = await self.call(client, "project_inspect", inp)
                selected = await self.call(client, "project_inspect", {
                    **inp, "selector": {"kind": "entity", "id": INSTANCE},
                })
                self.assertIn("objects", full["result"])
                self.assertEqual(selected["result"]["target"]["id"], INSTANCE)
                self.assertIn(TEMPLATE, [item["id"] for item in selected["result"]["dependencies"]])
                missing = await self.call(client, "project_inspect", {
                    **inp, "selector": {"kind": "custom_variable", "name": "missing"},
                }, "failed")
                diagnostic, = missing["result"]["diagnostics"]
                self.assertEqual(diagnostic["code"], "project.selector_missing")
                self.assertEqual(diagnostic["candidates"], [])
                traced = await self.call(client, "project_inspect", {
                    **inp, "selector": {"kind": "custom_variable", "name": VARIABLE}, "transitive": True,
                })
                self.assertIn("inherits_custom_variable", {edge["relation"] for edge in traced["result"]["references"]})
                self.assertEqual(traced["result"]["target"]["default_value"], 7)

                bound = {**inp, "sha256": selected["inputs_sha256"]["input"]}
                patch = {
                    "schema": 2, "base_sha256": bound["sha256"], "allowed_top_level_fields": [4],
                    "operations": [
                        {"op": "set_custom_variable_default", "section": 4, "entity_id": TEMPLATE,
                         "name": VARIABLE, "value": 12},
                    ],
                }
                malformed = await self.call(client, "native_plan", {
                    **bound, "patch": {**patch, "operations": {}}, "output": "invalid-review",
                }, "failed")
                self.assertIn("operations as a list of objects", malformed["error"])
                self.assertFalse((self.outputs / "invalid-review").exists())
                wrong_base = await client.call_tool("native_plan", {
                    **bound, "patch": {**patch, "base_sha256": "0" * 64}, "output": "wrong-base",
                })
                self.assertTrue(wrong_base.is_error, wrong_base)
                self.assertIn("native.base_sha256_mismatch", wrong_base.content[0].text)
                self.assertFalse((self.outputs / "wrong-base").exists())
                inline = {k: v for k, v in patch.items() if k != "base_sha256"}
                planned = await self.call(client, "native_plan", {**bound, "patch": inline, "output": "review"})
                self.assertEqual(planned["result"]["patch"]["base_sha256"], bound["sha256"])
                self.assertTrue(planned["result"]["difference"]["protected"]["unchanged"])
                self.assertFalse((self.outputs / "review/level.gil").exists())
                plan = Path(planned["output"]) / "plan.json"
                self.assertEqual(sha_file(plan), planned["outputs_sha256"]["plan.json"])

                apply = {**planned["result"]["apply_arguments"], "output": "edited"}
                self.assertEqual(apply["plan"], str(plan))
                self.assertEqual(apply["plan_sha256"], sha_file(plan))
                wrong_hash = await client.call_tool("native_apply", {**apply, "plan_sha256": "0" * 64})
                self.assertTrue(wrong_hash.is_error, wrong_hash)
                self.assertIn("Input digest mismatch: plan", wrong_hash.content[0].text)
                self.assertFalse((self.outputs / "edited").exists())
                edited = await self.call(client, "native_apply", apply)
                detail, = edited["result"]["operations"]
                self.assertEqual((detail["before"], detail["after"]), (7, 12))
                output = Path(edited["output"]) / "level.gil"
                self.assertEqual(sha_file(output), edited["outputs_sha256"]["level.gil"])
                self.assertEqual(sha_file(output), planned["result"]["result_sha256"])
                self.assertEqual(output.read_bytes(), (sample / "edited/level.gil").read_bytes())
                self.assertEqual(edited["result"]["readback"], {
                    "file": "level.gil", "sha256": sha_file(output), "changed_top_level_fields": [4],
                    "protected_bytes_unchanged": True, "known_references": "passed",
                })
                reopened = await self.call(client, "project_inspect", {
                    "input": str(output), "selector": {"key": traced["result"]["target"]["key"]},
                })
                self.assertEqual(reopened["result"]["target"]["default_value"], 12)
                self.assertIn("inherits_custom_variable", {edge["relation"] for edge in reopened["result"]["references"]})

                diff_args = {**bound, "other": str(output), "other_sha256": edited["outputs_sha256"]["level.gil"]}
                diff = await self.call(client, "native_diff", {**diff_args, "allowed_top_level_fields": [4]})
                self.assertTrue(diff["result"]["protected"]["unchanged"])
                denied = await self.call(client, "native_diff", {**diff_args, "allowed_top_level_fields": []}, "failed")
                self.assertFalse(denied["result"]["protected"]["unchanged"])
                manifest = Path(edited["output"]) / "manifest.json"
                verified = await self.call(client, "verify", {
                    "input": str(manifest), "sha256": edited["outputs_sha256"]["manifest.json"],
                    "rebuild": False, "portable": False,
                })
                self.assertEqual(verified["result"]["editor"], "not_checked")
                self.assertEqual((self.project / "entrance.gil").read_bytes(), self.raw)

                # The original file-based plan can still bind external section data.
                reference = self.project / "reference.gil"
                reference.write_bytes(output.read_bytes())
                spec = self.project / "patch.json"
                write_json(spec, {**patch, "operations": [{"op": "section_from", "field": 4, "source": reference.name}]})
                file_plan_args = {**bound, "spec": spec.name, "spec_sha256": sha_file(spec), "output": "file-review"}
                invalid = await client.call_tool("native_plan", {**file_plan_args, "patch": patch})
                self.assertTrue(invalid.is_error, invalid)
                self.assertIn("Provide patch, or provide spec with spec_sha256", invalid.content[0].text)
                file_plan = await self.call(client, "native_plan", file_plan_args)
                file_apply = await self.call(client, "native_apply", {
                    **bound, "plan": str(Path(file_plan["output"]) / "plan.json"),
                    "plan_sha256": file_plan["outputs_sha256"]["plan.json"], "output": "file-edit",
                })
                self.assertEqual(file_apply["outputs_sha256"]["level.gil"], edited["outputs_sha256"]["level.gil"])
                reference.write_bytes(self.raw)
                for delivery in (file_plan, file_apply):
                    stale = await self.call(client, "verify", {
                        "input": str(Path(delivery["output"]) / "manifest.json"),
                        "sha256": delivery["outputs_sha256"]["manifest.json"],
                        "rebuild": False, "portable": False,
                    }, "failed")
                    self.assertEqual(stale["result"]["source_changes"], [str(reference)])

        asyncio.run(run())

    def test_session_roots_switch_and_scope_default_output(self):
        another = self.root / "另一关卡"
        another.mkdir()
        (another / "entrance.gil").write_bytes(initial_level("Second", (2, 2)))
        roots = [self.project]

        async def list_roots(_):
            return types.ListRootsResult(roots=[types.Root(uri=directory.as_uri()) for directory in roots])

        async def run():
            params = StdioServerParameters(command=sys.executable,
                                           args=self.server.args[:-4], env=self.workspace_environment())
            async with Client(params, list_roots_callback=list_roots, mode="legacy") as client:
                original = await self.call(client, "project_inspect", {"input": "entrance.gil", "scope": "scene"})
                self.assertFalse((self.root / "plugin-data").exists())
                context = (await self.call(client, "doctor", {}))["result"]["project_context"]
                self.assertEqual((context["source"], context["output_source"]), ("mcp_roots", "plugin_data"))
                plan = await self.call(client, "native_plan", {
                    "input": "entrance.gil", "sha256": original["inputs_sha256"]["input"], "output": "review",
                    "patch": {"schema": 2, "allowed_top_level_fields": [4],
                              "operations": [{"op": "set_custom_variable_default", "section": 4,
                                              "entity_id": TEMPLATE, "name": VARIABLE, "value": 12}]},
                })
                self.assertEqual(Path(plan["output"]).parent, Path(context["output_root"]))
                self.assertTrue((Path(plan["output"]) / "plan.json").is_file())
                roots[:] = [another]
                switched = await self.call(client, "project_inspect", {"input": "entrance.gil", "scope": "scene"})
                self.assertEqual(switched["inputs_sha256"]["input"], sha_file(another / "entrance.gil"))
                for escaped in (str(self.project / "entrance.gil"), str(Path(plan["output"]) / "plan.json"),
                                "../project/entrance.gil"):
                    denied = await client.call_tool("project_inspect", {"input": escaped})
                    self.assertTrue(denied.is_error, denied)
                    self.assertIn("outside allowed", denied.content[0].text)

                roots[:] = [self.project, another]
                denied = await client.call_tool("project_inspect", {"input": "entrance.gil"})
                self.assertTrue(denied.is_error, denied)
                self.assertIn("mcp.workspace_ambiguous", denied.content[0].text)
                selected = await self.call(client, "project_inspect", {
                    "input": str(self.project / "entrance.gil"), "scope": "scene",
                })
                self.assertEqual(selected["inputs_sha256"], original["inputs_sha256"])
                forbidden = await client.call_tool("native_diff", {
                    "input": str(self.project / "entrance.gil"), "other": str(another / "entrance.gil"),
                })
                self.assertTrue(forbidden.is_error, forbidden)

        asyncio.run(run())

    def test_new_project_uses_one_authorized_output_then_revises_and_replays(self):
        another = self.root / '第二个工程'
        another.mkdir()
        canvas = self.configure_canvas()
        params = StdioServerParameters(command=sys.executable, args=self.server.args[:-4],
                                       env=self.server.env or self.workspace_environment())
        roots = [self.project, another]

        async def list_roots(_):
            return types.ListRootsResult(roots=[types.Root(uri=path.as_uri()) for path in roots])

        async def run():
            async with Client(params, list_roots_callback=list_roots, mode='legacy') as client:
                ctx = (await self.call(client, 'doctor', {}))['result']['project_context']
                self.assertEqual(ctx['status'], 'ambiguous')
                self.assertEqual(set(ctx['output_roots']), {str(path.resolve()) for path in roots})
                first, second = (Path(ctx['output_roots'][str(path.resolve())]) for path in roots)
                self.assertFalse(second.exists())
                for invalid in ('relative', str(self.outputs / 'other'), str(another / 'inside')):
                    bad = await client.call_tool('project_start', {'starter': 'board', 'output': invalid})
                    self.assertTrue(bad.is_error)
                    self.assertIn('mcp.workspace_ambiguous', bad.content[0].text)
                created = (await self.call(client, 'project_start', {
                    'starter': 'board', 'output': str(second / '新玩法'),
                }))['result']
                self.assertEqual(Path(created['produce_arguments']['spec']), second / '新玩法' / 'job.json')
                roots.reverse()
                revision = created['revision_arguments']
                viewed = (await self.call(client, 'project_inspect', {
                    'scope': 'source', 'input': revision['spec'], 'expected_files': revision['expected_files'],
                }))['result']
                change = {**viewed['revision_arguments'], 'game': {'lua': viewed['game']['lua'] + '\n-- revision\n'}}
                denied = await client.call_tool('project_start', {**change, 'output': str(first / 'wrong')})
                self.assertTrue(denied.is_error)
                self.assertIn('io.outside_allowed_roots', denied.content[0].text)
                updated = (await self.call(client, 'project_start', {**change, 'output': '修订'}))['result']
                self.assertEqual(Path(updated['produce_arguments']['spec']), second / '修订' / 'job.json')
                if canvas:
                    built = (await self.call(client, 'produce', updated['produce_arguments']))['result']
                    replay = await self.call(client, 'simulate', {**built['play_arguments'], 'output': '回放'})
                    self.assertEqual(Path(replay['output']), second / '回放')
                    self.assertTrue((second / '回放' / 'preview.png').is_file())
                self.assertFalse(first.exists())
                self.assertEqual(list(another.iterdir()), [])
                roots.remove(another)
                denied = await client.call_tool('project_start', {'starter': 'board', 'output': str(second / 'lost')})
                self.assertTrue(denied.is_error)
                self.assertFalse((second / 'lost').exists())

        asyncio.run(run())

    def test_shared_output_cannot_select_an_authorized_project(self):
        from miliastra.mcp.workspace import workspace

        another = self.root / '另一个工程'
        another.mkdir()
        roots = [self.project.as_uri(), another.as_uri()]
        args = {'output': str(self.outputs / 'prototype')}
        binding = {'schema': 1, 'output_root': str(self.outputs)}
        with patch('miliastra.mcp.workspace.runtime_workspace', return_value=binding):
            for shared in (str(self.outputs), None):
                context = workspace(None, shared, roots, args)
                self.assertEqual(context['status'], 'ambiguous')
                self.assertEqual(context['output_roots'], {})
                self.assertIn('只打开目标工程', context['message'])
        self.assertFalse(Path(args['output']).exists())

    def test_runtime_output_binding_follows_canonical_project_and_delivery(self):
        child = self.project / "child"
        child.mkdir()
        another = self.root / "another"
        another.mkdir()
        config = self.root / "runtime.json"
        write_json(config, {"schema": 1, "project_root": str(child / ".."),
                            "output_root": str(self.outputs)})
        env = {**self.workspace_environment(), "MILIASTRA_WONDERLAND_RUNTIME_CONFIG": str(config)}
        params = StdioServerParameters(command=sys.executable, args=self.server.args[:-4], env=env)
        roots = []

        async def list_roots(_):
            return types.ListRootsResult(roots=[types.Root(uri=path.as_uri()) for path in roots])

        async def run():
            async with Client(params, list_roots_callback=list_roots, mode="legacy") as client:
                context = (await self.call(client, "doctor", {}))["result"]["project_context"]
                self.assertEqual(context["output_root"], str(self.outputs))
                self.assertEqual(context["output_source"], "runtime_config")

                roots[:] = [self.project, another]
                source = self.project / "entrance.gil"
                context = (await self.call(client, "doctor", {}))["result"]["project_context"]
                self.assertEqual(context["output_roots"][str(self.project.resolve())], str(self.outputs.resolve()))
                started = await self.call(client, "project_start", {
                    "starter": "board", "output": str(self.outputs / "prototype"),
                })
                self.assertEqual(Path(started["output"]), self.outputs / "prototype")
                planned = await self.call(client, "native_plan", {
                    "input": str(source), "sha256": sha_file(source), "output": "review",
                    "patch": {"schema": 2, "allowed_top_level_fields": [4],
                              "operations": [{"op": "set_custom_variable_default", "section": 4,
                                              "entity_id": TEMPLATE, "name": VARIABLE, "value": 12}]},
                })
                self.assertEqual(Path(planned["output"]), self.outputs / "review")
                manifest = Path(planned["output"]) / "manifest.json"
                verified = await self.call(client, "verify", {
                    "input": str(manifest), "sha256": planned["outputs_sha256"]["manifest.json"],
                })
                self.assertEqual(verified["result"]["source_check"], "passed")

                roots[:] = [another]
                context = (await self.call(client, "doctor", {}))["result"]["project_context"]
                self.assertEqual(context["output_source"], "plugin_data")
                self.assertNotEqual(context["output_root"], str(self.outputs))
                denied = await client.call_tool("verify", {
                    "input": str(manifest), "sha256": planned["outputs_sha256"]["manifest.json"],
                })
                self.assertTrue(denied.is_error)
                self.assertIn("io.outside_allowed_roots", denied.content[0].text)

        asyncio.run(run())

    @unittest.skipUnless(sys.platform == "win32", "Windows short paths required")
    def test_windows_short_paths_use_the_authorized_canonical_root(self):
        from ctypes import create_unicode_buffer, windll

        from log_diagnostics import diagnose
        from portable_delivery import collect

        buffer = create_unicode_buffer(32767)
        actual_root = self.root.resolve()
        length = windll.kernel32.GetShortPathNameW(str(actual_root), buffer, len(buffer))
        if not length or length >= len(buffer) or Path(buffer.value) == actual_root:
            self.skipTest("The Windows volume does not provide a short name")
        short_root = Path(buffer.value)
        short_project = short_root / self.project.name
        raw_level = short_project / "entrance.gil"
        self.assertEqual(raw_level.resolve(), self.project.resolve() / raw_level.name)

        another = actual_root / "another"
        another.mkdir()

        async def list_roots(_):
            return types.ListRootsResult(roots=[
                types.Root(uri=directory.as_uri()) for directory in (self.project.resolve(), another)
            ])

        async def run():
            params = StdioServerParameters(command=sys.executable, args=self.server.args[:-4],
                                           env=self.workspace_environment())
            async with Client(params, list_roots_callback=list_roots, mode="legacy") as client:
                result = await self.call(client, "project_inspect", {"input": str(raw_level)})
                self.assertEqual(result["inputs_sha256"]["input"], sha_file(raw_level))

        asyncio.run(run())

        log = self.project / "trace.jsonl"
        log.write_text("", encoding="utf-8")
        diagnosis = self.project / "logs.json"
        write_json(diagnosis, {"schema": 2, "logs": [str(short_project / log.name)], "bindings": []})
        self.assertEqual(diagnose(diagnosis, read_roots=[short_project])["inputs"][str(log.resolve())],
                         sha_file(log))

        job = self.project / "job.json"
        source = self.project / "client.lua"
        source.write_text("function OnInit() end\n", encoding="utf-8")
        dependency = self.project / "Extra input.data"
        dependency.write_bytes(b"portable fixture\n")
        short_source = short_project / source.name
        options = {"dependencies": [str(short_project / dependency.name)]}
        write_json(job, {"schema": 2, "client": {"source": str(short_source)}, "portable": options})
        resolved_job, roots, files, _, bindings, _ = collect(job, options, snapshot_root=short_root)
        self.assertEqual(roots["project"], self.project.resolve())
        self.assertEqual(files, {
            resolved_job: "project/job.json",
            source.resolve(): "project/client.lua",
            dependency.resolve(): "project/Extra input.data",
        })
        (config, client, key, bound), = bindings
        self.assertEqual((config, client[key], bound), (resolved_job, str(short_source), source.resolve()))

        outside = actual_root / "Extra outside.data"
        outside.write_bytes(b"outside fixture\n")
        with self.assertRaisesRegex(ValueError, "Input outside declared portable roots"):
            collect(job, {"dependencies": [str(short_root / outside.name)]}, snapshot_root=short_root)

    def test_unsupported_session_roots_preserve_runtime_config_results(self):
        async def unsupported_roots(_):
            return types.ErrorData(code=types.METHOD_NOT_FOUND, message="Roots unavailable")

        config = self.root / "runtime.json"
        write_json(config, {"schema": 1, "python": sys.executable,
                            "project_root": str(self.project), "output_root": str(self.outputs)})
        env = {**self.workspace_environment(), "MILIASTRA_WONDERLAND_RUNTIME_CONFIG": str(config)}

        async def run():
            params = StdioServerParameters(command=sys.executable, args=self.server.args[:-4], env=env)
            async with Client(params, list_roots_callback=unsupported_roots, mode="legacy") as client:
                context = (await self.call(client, "doctor", {}))["result"]["project_context"]
                self.assertEqual(context["source"], "runtime_config")
                self.assertIn("Roots unavailable", context["roots_error"])
                original = await self.call(client, "project_inspect", {"input": "entrance.gil", "scope": "scene"})
                plan = await self.call(client, "native_plan", {
                    "input": "entrance.gil", "sha256": original["inputs_sha256"]["input"], "output": "review",
                    "patch": {"schema": 2, "allowed_top_level_fields": [4],
                              "operations": [{"op": "set_custom_variable_default", "section": 4,
                                              "entity_id": TEMPLATE, "name": VARIABLE, "value": 12}]},
                })
                self.assertEqual(Path(plan["output"]), self.outputs / "review")
                self.assertEqual(sha_file(self.outputs / "review/plan.json"), plan["outputs_sha256"]["plan.json"])

        asyncio.run(run())

    @unittest.skipUnless(sys.platform == "win32" and shutil.which("node"), "Windows Node.js required")
    def test_launcher_reads_updated_runtime_workspace_without_restart(self):
        second = self.root / "second"
        second.mkdir()
        (second / "entrance.gil").write_bytes(initial_level("Changed", (2, 2)))
        config = self.root / "runtime.json"
        env = {**self.workspace_environment(), "MILIASTRA_WONDERLAND_RUNTIME_CONFIG": str(config)}
        binding = {"schema": 1, "python": sys.executable}
        write_json(config, {**binding, "project_root": str(self.project)})

        async def run():
            params = StdioServerParameters(command="node", args=[str(PLUGIN / "scripts/mcp_launcher.cjs")], env=env)
            async with Client(params) as client:
                context = (await self.call(client, "doctor", {}))["result"]["project_context"]
                self.assertEqual((context["source"], context["project_root"]), ("runtime_config", str(self.project)))
                write_json(config, {**binding, "project_root": str(second), "output_root": str(second / "invalid")})
                result = await self.call(client, "project_inspect", {"input": "entrance.gil", "scope": "scene"})
                self.assertEqual(result["inputs_sha256"]["input"], sha_file(second / "entrance.gil"))
                context = (await self.call(client, "doctor", {}))["result"]["project_context"]
                self.assertEqual(context["missing"], ["output_root"])
                self.assertEqual(context["project_root"], str(second))

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()

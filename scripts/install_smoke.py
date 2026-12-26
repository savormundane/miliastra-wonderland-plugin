"""Read-only runtime probes; a local MCP/PNG pass is not Agent or game-host acceptance."""
from pathlib import Path
import argparse
import asyncio
import json
import os
import subprocess
import sys
import tempfile
from mcp import Client, StdioServerParameters
from miliastra.mcp.bridge import OPERATIONS


async def check(config, node, adapter=None, *, require_render=False):
    bundle = Path(__file__).resolve().parents[1]
    command = node
    args = [str(bundle / 'scripts/mcp_launcher.cjs')]
    env = {**os.environ, 'MILIASTRA_WONDERLAND_RUNTIME_CONFIG': str(config)}
    cwd = None
    if adapter:
        location, root_name, data_name = {
            'agent-plugins': ('mcp.json', 'PLUGIN_ROOT', 'PLUGIN_DATA'),
            'claude-code': ('.mcp.json', 'CLAUDE_PLUGIN_ROOT', 'CLAUDE_PLUGIN_DATA'),
            'codex': ('mcp.json', 'PLUGIN_ROOT', 'PLUGIN_DATA'),
        }[adapter]
        config_file = json.loads((bundle / location).read_text(encoding='utf-8'))
        server, = config_file['mcpServers'].values()
        command = node if server['command'] == 'node' else server['command']
        args = [arg.replace('${' + root_name + '}', str(bundle)) for arg in server['args']]
        if adapter == 'codex':
            # Codex passes only its own fixed set of variables to MCP servers.
            env = {key: value for key, value in env.items() if not key.startswith('MILIASTRA_WONDERLAND_')}
        plugin_data = config.parent / 'plugin-data' / adapter
        env.update({key: value.replace('${' + data_name + '}', str(plugin_data))
                    for key, value in server['env'].items()})
        cwd = str(bundle)
    params = StdioServerParameters(command=command, args=args, env=env, cwd=cwd)
    async with Client(params) as client:
        listed = await client.list_tools()
        tools = {tool.name for tool in listed.tools}
        if tools != set(OPERATIONS):
            raise ValueError('MCP 提供的工具与随包操作清单不一致。')
        nodes = await client.call_tool('nodes_lookup', {'query': '启动定时器', 'scope': 'server'})
        if nodes.is_error or not nodes.structured_content['result']['nodes']:
            raise ValueError('MCP 节点查询未成功。')
        doctor = await client.call_tool('doctor', {})
        if doctor.is_error or doctor.structured_content['status'] != 'passed':
            raise ValueError(f'MCP 自检未通过。\n详细原因 {doctor.structured_content!r}')
        for symbol in ('game.GetUICanvasSize', 'OnUpdate'):
            result = await client.call_tool('api_lookup', {'symbol': symbol})
            if result.is_error or result.structured_content['status'] != 'passed':
                raise ValueError('MCP 查询未成功。查询项 ' + symbol)
    # One screen through the plugin's own runtime and drawing: a label shown and drawn into a PNG.
    sys_path = str(bundle / 'scripts')
    with tempfile.TemporaryDirectory(prefix='ugc-smoke-') as td:
        spec = Path(td) / 'screen.json'
        (Path(td) / 'project.json').write_text(json.dumps({'root': {'name': 'Root', 'kind': 'container', 'children': [
            {'name': 'Label', 'kind': 'textbox', 'text': '你好', 'sizeDeltaX': 200, 'sizeDeltaY': 60}]}}), encoding='utf-8')
        (Path(td) / 'main.lua').write_text('print("ready")', encoding='utf-8')
        import hashlib
        digest = hashlib.sha256((Path(td) / 'main.lua').read_bytes()).hexdigest()
        spec.write_text(json.dumps({'schema': 2, 'project': 'project.json', 'scripts': [{'source': 'main.lua', 'sha256': digest, 'path': 'main'}],
                                    'case': {'format': 'qxqy-autotest', 'version': 1, 'asserts': [{'kind': 'log', 'contains': 'ready'}]}}), encoding='utf-8')
        code = ('import sys,json;sys.path.insert(0,' + json.dumps(sys_path) + ');from client_preview import run;'
                'r=run(' + json.dumps(str(spec)) + ',' + json.dumps(str(Path(td) / 'out')) + ',preview=True);'
                'assert r["status"]=="passed" and r["preview_generated"],r')
        subprocess.run([sys.executable, '-c', code], check=True)
        software_png = 'passed' if (Path(td) / 'out/preview.png').stat().st_size > 100 else 'failed'
    if require_render and software_png != 'passed':
        raise ValueError('界面预览没有生成 PNG。')
    print(json.dumps({'stdio': 'passed', 'tools': len(tools), 'software_png': software_png,
                      'agent_host': 'not_checked', 'editor': 'not_checked', 'game_host': 'not_checked'}))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--node', required=True)
    p.add_argument('--adapter', choices=('agent-plugins', 'claude-code', 'codex'))
    p.add_argument('--require-render', action='store_true')
    args = p.parse_args()
    asyncio.run(asyncio.wait_for(
        check(args.config.resolve(), args.node, args.adapter, require_render=args.require_render),
        timeout=90,
    ))

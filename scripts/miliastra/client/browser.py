"""An offline local UI playtest, using the same pinned Studio, Lua VM and project as the final GIL check."""
from base64 import b64encode
import html
import json
from pathlib import Path
import posixpath
import re

from authoring_io import read_json, sha, sha_file
from beyond_backend import BUNDLED, read_bundle_revision
from joint_simulator import script_from_gil
from miliastra.client.regressions import pointer_events


TEMPLATES = Path(__file__).parent
SESSION = 'studio/play/session.js'
RUNNER = 'studio/autotest/runner.js'
RENDERER = 'studio/host-png.js'
WASM = 'client/lua-runtime/wasm/'
IMPORT = re.compile(r"""(\bfrom\s+|\bimport\s*)['"]([^'"\n]+)['"](?: with \{ type: 'json' \})?""")


def _base64(data):
    return b64encode(data).decode('ascii')


def _json(value):
    # No project string is ever interpolated into the code of a module or a script tag.
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).replace('<', '\\u003c')


def offline_worker(code):
    return (TEMPLATES / 'offline_loader.mjs').read_text(encoding='utf-8') + '\n' + code


def _runtime(pin, manifest, *, entries=(SESSION, RUNNER, RENDERER)):
    """Assemble a closed module graph. Adapters are applied in memory, never patched into the vendor tree."""
    def load(name):
        if name not in manifest['files']:
            raise ValueError('浏览器预览依赖未登记 ' + name)
        raw = (BUNDLED / name).read_bytes()
        if sha(raw) != manifest['files'][name]:
            raise ValueError('浏览器预览依赖与锁定版本不一致 ' + name)
        return raw

    host = {
        'node:fs': 'export const readFileSync = () => self.luaBinary;',
        'node:crypto': 'export const randomUUID = () => crypto.randomUUID();',
        'node:module': 'export const createRequire = () => () => self.canvasAdapter;',
        '@napi-rs/canvas': 'export const createCanvas = self.canvasAdapter.createCanvas;',
        'studio/host/local-font.js': 'export const localFontStack = () => \'"Microsoft YaHei", "PingFang SC", sans-serif\';',
    }
    modules, active = {}, set()

    def visit(name):
        if name in active:
            raise ValueError('Unexpected browser preview module cycle')
        if name in modules:
            return
        active.add(name)
        if name in host:
            code = host[name]
        elif name.endswith('.json'):
            code = 'export default ' + _json(json.loads(load(name))) + ';'
        else:
            code = load(name).decode('utf-8')
            if name == WASM + 'index.js':
                code = _adapt(code, "readFileSync(new URL('./lua53.wasm', import.meta.url))", 'readFileSync()')
            elif name == RENDERER:
                code = _adapt(code, 'data: toPng(canvas),', 'data: canvas.transferToImageBitmap(),', first=True)

        def link(match):
            prefix, spec = match.groups()
            dep = posixpath.normpath(posixpath.join(posixpath.dirname(name), spec)) if spec.startswith('.') else spec
            visit(dep)
            return prefix + "'mw-preview:" + dep + "'"

        modules[name] = IMPORT.sub(link, code)
        active.remove(name)

    for entry in entries:
        visit(entry)
    notices = [load('LICENSE').decode(), load(WASM + 'NOTICE.txt').decode()]
    # Keep corresponding simulator and VM build information accessible offline, including the adapter source.
    sources = {WASM + name: load(WASM + name).decode('utf-8')
               for name in ('BUILD.md', 'adapter.c', 'os.c', 'setjmp.h', 'build.py')}
    return {'modules': list(modules.items()), 'wasm': _base64(load(WASM + 'lua53.wasm')),
            'license': '\n\n'.join(notices), 'sources': sources, 'commit': pin['upstream_commit']}


def _adapt(source, old, new, *, first=False):
    if old not in source or not first and source.count(old) != 1:
        raise ValueError('浏览器适配器与随包模拟器不匹配')
    return source.replace(old, new, 1)


def _game(level, play, digest, project):
    assets = project['assets'] if 'assets' in project else {'server': project}
    ids = {}
    todo = [assets['server']['root']]
    while todo:
        node = todo.pop()
        if node.get('guid'):
            if node['guid'] in ids:
                raise ValueError('界面控件重复')
            ids[node['guid']] = node['id']
        todo.extend(node.get('children', ()))
    raw = (level / 'level.gil').read_bytes()
    if sha(raw) != digest:
        raise ValueError('制作试玩页期间成品已变化')
    scripts = []
    for row in play['scripts']:
        if row['sha256'] != digest or row['source'] != 'level.gil' or row['control_guid'] not in ids:
            raise ValueError('挂载脚本与试玩关卡不符')
        source, binding = script_from_gil(raw, row['mapping'])
        targets = [s['id'] for s in binding['scripts'] if s['name'] == row['mapping']]
        if len(targets) != 1 or not any(x['control_guid'] == row['control_guid'] and x['script_guid'] == targets[0]
                                        for x in binding['script_bindings']):
            raise ValueError('无法从本次成品确认界面挂载')
        scripts.append({'path': row['path'], 'controlId': ids[row['control_guid']], 'source': source})
    return {'server': assets['server'], 'client': assets.get('client'), 'scripts': scripts,
            'case': pointer_events(play['case'])}


def build_page(level, version):
    """Only a single-player screen with a checked local interaction can be a browser game."""
    level = Path(level)
    play_path, results = level / 'play.json', level / 'beyond'
    if not play_path.is_file() or not (results / 'manifest.json').is_file():
        return None
    from game_systems import SECTIONS
    play = read_json(play_path)
    game = read_json(level.parent / 'source/game.json')
    case = play.get('case', {})
    events = case.get('events', [])
    # Do not offer a disconnected HUD or a recording of injected server messages as an interactive game.
    if (not events or not case.get('asserts') or case.get('playerCount', 1) != 1
            or any(e.get('kind') not in ('tap', 'pointer', 'click') for e in events)
            or any(game.get(key) for key in ('existing', 'signals', 'rules', 'behaviors', 'logic', 'spawn', *SECTIONS))
            or game.get('players') or any(game.get('scene', {}).values()) or 'script' not in game.get('ui', {})):
        return None
    manifest = read_json(results / 'manifest.json')
    if manifest.get('status') != 'passed':
        return None
    for name in ('external-simulation.json', 'converted-project.json'):
        if manifest.get('files', {}).get(name) != sha_file(results / name):
            raise ValueError('试玩证据与成品不符 ' + name)
    report = read_json(results / 'external-simulation.json')
    digest = version['level_sha256']
    pin, vendor = read_bundle_revision(BUNDLED)
    if report.get('backend_bundle_sha256') != pin['bundle_sha256']:
        return None
    if (report.get('status') != 'passed' or report.get('gil_binding', {}).get('sha256') != digest
            or report['checks']['assertions']['status'] != 'passed' or play['gil']['sha256'] != digest):
        raise ValueError('缺少本次成品的交互证据')
    bundle = _game(level, play, digest, read_json(results / 'converted-project.json'))
    assets = _runtime(pin, vendor)
    preview = results / 'preview.png'
    if preview.exists() and manifest['files'].get(preview.name) == sha_file(preview):
        bundle['fallback'] = _base64(preview.read_bytes())
    bundle['id'] = {k: version[k] for k in ('work_id', 'revision', 'level_sha256')}
    bundle['title'] = game['name']
    assets['worker'] = offline_worker((TEMPLATES / 'browser_worker.mjs').read_text(encoding='utf-8'))
    template = (TEMPLATES / 'browser.html').read_text(encoding='utf-8')
    title = html.escape(game['name'], quote=True)
    encoded = _json({'runtime': assets, 'game': bundle})
    code = template.split('<script>', 1)[1].split('</script>', 1)[0]
    page = _adapt(template, '@@HASH@@', _base64(bytes.fromhex(sha(code.encode('utf-8')))))
    page = _adapt(page, '@@REVISION@@', html.escape(version['revision'][:8]))
    page = _adapt(page, '@@DATA@@', encoded)
    # Keep all substitutions independent of project-controlled data.
    page = page.replace('@@TITLE@@', title, 1)
    (level / 'play.html').write_text(page, encoding='utf-8', newline='\n')
    return {'file': 'play.html', 'scope': 'local_ui', 'level_sha256': digest,
            'runtime': 'beyond_wasm', 'requires_browser_self_test': True, 'feedback_default': 'off'}

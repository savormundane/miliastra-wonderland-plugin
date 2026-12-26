"""An offline local UI playtest page: the plugin's own client runtime and the checked case of a build, in one file."""
from base64 import b64encode
import html
import json
from pathlib import Path
import posixpath
import re

from authoring_io import PLUGIN, read_json, sha, sha_file
from miliastra.client.regressions import pointer_events


TEMPLATES = Path(__file__).parent
RUNTIME = TEMPLATES / 'runtime'
ENTRIES = ('session.mjs', 'layout.mjs', 'canvas.mjs')
IMPORT = re.compile(r"""(\bfrom\s+|\bimport\s*)['"]([^'"\n]+)['"](?: with \{ type: 'json' \})?""")


def _base64(data):
    return b64encode(data).decode('ascii')


def _json(value):
    # No project string is ever interpolated into the code of a module or a script tag.
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).replace('<', '\\u003c')


def offline_worker(code):
    return (TEMPLATES / 'offline_loader.mjs').read_text(encoding='utf-8') + '\n' + code


def _runtime():
    """The runtime's modules as one closed graph, with the Lua build and the licences that come with it."""
    from client_preview import runtime_digest
    modules, active = {}, set()

    def visit(name):
        if name in active:
            raise ValueError('界面运行时的模块循环引用')
        if name in modules:
            return
        active.add(name)
        raw = (RUNTIME / name).read_text(encoding='utf-8')
        code = 'export default ' + _json(json.loads(raw)) + ';' if name.endswith('.json') else raw

        def link(match):
            prefix, spec = match.groups()
            if not spec.startswith('.'):
                raise ValueError('试玩页只能带上运行时自己的模块：' + spec)
            dep = posixpath.normpath(posixpath.join(posixpath.dirname(name), spec))
            visit(dep)
            return prefix + "'mw-preview:" + dep + "'"

        modules[name] = IMPORT.sub(link, code)
        active.remove(name)

    for entry in ENTRIES:
        visit(entry)
    notices = [(PLUGIN / 'LICENSE').read_text(encoding='utf-8'), (RUNTIME / 'lua/LICENSE').read_text(encoding='utf-8')]
    sources = {'lua/host.c': (RUNTIME / 'lua/host.c').read_text(encoding='utf-8'),
               'lua/build.py': (RUNTIME / 'lua/build.py').read_text(encoding='utf-8')}
    return {'modules': list(modules.items()), 'wasm': _base64((RUNTIME / 'lua/lua.wasm').read_bytes()),
            'license': '\n\n'.join(notices), 'sources': sources, 'commit': runtime_digest()[:12]}


def _adapt(source, old, new, *, first=False):
    if old not in source or not first and source.count(old) != 1:
        raise ValueError('试玩页模板与插件版本不符')
    return source.replace(old, new, 1)


def _game(level, play, digest, project):
    raw = (level / 'level.gil').read_bytes()
    if sha(raw) != digest:
        raise ValueError('制作试玩页期间成品已变化')
    from miliastra.client.ui_tree import project as screen
    shown, mounts, _ = screen(raw, play['gil']['root_guid'], play['gil']['canvas'])
    if json.loads(json.dumps(shown)) != project:
        raise ValueError('试玩页的界面与本次检查的界面不同')
    scripts = []
    for row in play['scripts']:
        if row['sha256'] != digest or row['source'] != 'level.gil':
            raise ValueError('挂载脚本与试玩关卡不符')
        match = [m for m in mounts if m['mapping'] == row['mapping'] and m['control'] == row['control_guid']]
        if len(match) != 1:
            raise ValueError('无法从本次成品确认界面挂载')
        scripts.append({'path': row['path'], 'control': row['control_guid'], 'source': match[0]['source']})
    return {'project': shown, 'scripts': scripts, 'case': pointer_events(play['case'])}


def build_page(level, version):
    """Only a single-player screen with a checked local interaction can be a browser game."""
    level = Path(level)
    play_path, results = level / 'play.json', level / 'screen'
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
    for name in ('screen.json', 'project.json'):
        if manifest.get('files', {}).get(name) != sha_file(results / name):
            raise ValueError('试玩证据与成品不符 ' + name)
    report = read_json(results / 'screen.json')
    digest = version['level_sha256']
    from client_preview import runtime_digest
    if report.get('runtime_sha256') != runtime_digest():
        return None
    if (report.get('status') != 'passed' or report.get('gil_binding', {}).get('sha256') != digest
            or report['checks']['assertions']['status'] != 'passed' or play['gil']['sha256'] != digest):
        raise ValueError('缺少本次成品的交互证据')
    bundle = _game(level, play, digest, read_json(results / 'project.json'))
    assets = _runtime()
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
            'runtime': 'client_runtime', 'requires_browser_self_test': True, 'feedback_default': 'off'}

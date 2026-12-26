"""Seal a playable single-file export only after a differential run on the final level."""
import html
import json
from pathlib import Path
import subprocess

from authoring_io import read_json, sha
from beyond_backend import BUNDLED, read_bundle_revision
from lua_host import node_command
from miliastra.client.browser import _adapt, _base64, _json, _runtime, offline_worker
from miliastra.native.mounted import CoverageGap
from miliastra.play.scene import package

HERE = Path(__file__).parent
LUA = 'client/lua-runtime/src/index.js'


def verify(scene):
    encoded = _json(scene)
    if len(encoded.encode('utf8')) > 2 * 1024 * 1024:
        raise CoverageGap('本地试玩包超出限制')
    try:
        check = subprocess.run([node_command(), str(HERE / 'check.mjs')], input=encoded, capture_output=True,
                               text=True, encoding='utf8', errors='replace', timeout=25)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CoverageGap('无法完成浏览器关卡模型的对照') from exc
    if check.returncode:
        reason = next((line[7:] for line in check.stderr.splitlines() if line.startswith('Error: ')), '')
        raise CoverageGap('浏览器关卡模型尚未通过逐步对照。' + reason[:300])
    try:
        result = json.loads(check.stdout)
    except ValueError as exc:
        raise CoverageGap('浏览器关卡模型没有返回可确认的结果') from exc
    if result != {'checked': len(scene['tests']), 'level': scene['id']['level_sha256']}:
        raise CoverageGap('浏览器模型检查未覆盖本次成品')
    return result['checked']


def document(scene):
    pin, vendor = read_bundle_revision(BUNDLED)
    runtime = _runtime(pin, vendor, entries=(LUA,)) if scene['client'] else None
    code = {key: (HERE / (key + '.mjs')).read_text(encoding='utf-8')
            for key in ('native', 'geometry', 'journey', 'steer', 'engine', 'view', 'render', 'controls')}
    code['engine'] = offline_worker(code['engine'])
    body = _json({'scene': scene, 'code': code, 'runtime': runtime})
    template = (HERE / 'index.html').read_text(encoding='utf-8')
    bootstrap = template.split('<script>', 1)[1].split('</script>', 1)[0]
    page = _adapt(template, '@@HASH@@', _base64(bytes.fromhex(sha(bootstrap.encode('utf-8')))))
    page = _adapt(page, '@@DATA@@', body)
    return page.replace('@@TITLE@@', html.escape(scene['name'], quote=True), 1)


def build(level, version, title):
    raw = (level / 'level.gil').read_bytes()
    trials = read_json(level / 'trials.json')
    scene = package(raw, trials, title, version)
    count = verify(scene)
    page = document(scene)
    (level / 'play.html').write_text(page, encoding='utf-8', newline='\n')
    return {'file': 'play.html', 'scope': 'local_walk', 'runtime': 'mounted_graph_subset',
            'level_sha256': sha(raw), 'verified_cases': count, 'players': scene['seats'],
            'requires_browser_self_test': True, 'feedback_default': 'off'}

"""Copy the vendored genshin-ugc-webui Lua library into a new directory for external_lua_file.

The library files keep their flat upstream names (require('webui_util') finds
webui_util.lua beside it), so installing is a byte-for-byte copy, as the
upstream tools/install.py does. Nothing is renamed or rewritten here.
"""
import hashlib
import re

from authoring_io import PLUGIN, finish, output_directory, read_json, sha

WEBUI = PLUGIN / 'vendor' / 'genshin-ugc-webui'
SAMPLE = 'my_page.lua'
GUIDE = 'README-webui.md'


def _verified():
    source = read_json(WEBUI / 'SOURCE.json')
    files = {}
    for name, record in source['files'].items():
        data = (WEBUI / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != record['sha256']:
            raise ValueError('随包 genshin-ugc-webui 文件与 SOURCE.json 不一致：' + name)
        files[name] = data
    return source, files


def install(out, *, sample=True, name='main.lua'):
    """Write the library, an optional starter page and the quick-start guide to a new directory."""
    if not re.fullmatch(r'[A-Za-z0-9_\-]{1,60}\.lua', name) or name.startswith('webui'):
        raise ValueError('--name 需为不以 webui 开头的 .lua 文件名，只含字母、数字、下划线和连字符')
    source, files = _verified()
    library = sorted(n for n in files if n.startswith('lib/') and n.endswith('.lua'))
    inputs = {str(WEBUI / n): sha(files[n]) for n in files}
    with output_directory(out) as stage:
        for path in library:
            (stage / path.removeprefix('lib/')).write_bytes(files[path])
        if sample:
            (stage / name).write_bytes(files[SAMPLE])
        (stage / GUIDE).write_bytes(files['lib/QUICKSTART.md'])
        return finish(stage, inputs, kind='webui-library', upstream=source['source'], version=source['version'],
                      library=[p.removeprefix('lib/') for p in library], sample=name if sample else None,
                      next_step='把目录里的 .lua 文件和说明复制到关卡的 external_lua_file 目录（manifest.json 不用复制），同名文件先备份')

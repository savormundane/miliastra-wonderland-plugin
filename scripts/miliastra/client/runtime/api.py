"""Write api.json, what the client runtime offers to Lua, from the bundled annotations of the official API (maintainers).

    python scripts/miliastra/client/runtime/api.py [--check]

Classes keep their fields (type, whether Lua may write or tween them) and methods (parameters, results); the
game library, Color, Enum and the global functions come out the same way. The runtime reads only api.json.
"""
from pathlib import Path
import argparse
import json
import re

HERE = Path(__file__).resolve().parent
LIBRARY = HERE.parents[3] / 'vendor/miliastra-lua-api/library'
OUTPUT = HERE / 'api.json'
LIBRARIES = ('game', 'Color')


def parameter(text):
    name, _, kind = text.partition(' ')
    kind = kind.split(' # ')[0].strip()
    optional = name.endswith('?') or kind.endswith('?')
    return {'name': name.rstrip('?'), 'type': kind.rstrip('?'), **({'optional': True} if optional else {})}


def read():
    classes, functions, enums = {}, {}, {}
    for path in sorted(LIBRARY.rglob('*.lua')):
        current, access, params, returns = None, None, [], []
        for line in path.read_text(encoding='utf-8').splitlines():
            if m := re.match(r'---@class ([\w.]+)(?:\s*:\s*([\w.]+))?', line):
                current, access = m[1], None
                if current.startswith('Enum.'):
                    enums[current[5:]] = []
                elif not current.startswith('EnumItem') and current not in ('Enum', 'TweenTarget'):
                    classes.setdefault(current, {'base': m[2], 'fields': {}, 'methods': {}})
            elif m := re.match(r'---\((Read(?:/Write)?(?:/Tweenable)?)\)', line):
                access = m[1]
            elif m := re.match(r'---@field (\w+) ([^#\s]+)', line):
                if current and current.startswith('Enum.'):
                    enums[current[5:]].append(m[1])
                elif current in classes:
                    classes[current]['fields'][m[1]] = {'type': m[2].rstrip('?'), 'write': 'Write' in (access or 'Read'),
                                                        'tween': 'Tweenable' in (access or '')}
                    access = None
            elif line.startswith('---@param '):
                params.append(parameter(line[10:]))
            elif line.startswith('---@return '):
                returns.append(line[11:].split(' # ')[0].split()[0])
            elif m := re.match(r'function ([\w.]+)([:.])(\w+)\(', line):
                owner, dot, name = m.groups()
                record = {'params': params, 'returns': returns}
                if owner in LIBRARIES:
                    functions.setdefault(owner, {})[name] = record
                elif owner in classes and dot == ':':
                    classes[owner]['methods'][name] = record
                params, returns = [], []
            elif m := re.match(r'function (\w+)\(', line):
                functions.setdefault('_G', {})[m[1]] = {'params': params, 'returns': returns}
                params, returns = [], []
            elif not line.startswith('---'):
                params, returns = [], []
    return {'classes': classes, 'functions': functions, 'enums': enums}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true')
    text = json.dumps(read(), ensure_ascii=False, indent=1, sort_keys=True) + '\n'
    if parser.parse_args().check:
        if OUTPUT.read_text(encoding='utf-8') != text:
            raise SystemExit('api.json differs from the annotations; run api.py')
    else:
        OUTPUT.write_text(text, encoding='utf-8', newline='\n')

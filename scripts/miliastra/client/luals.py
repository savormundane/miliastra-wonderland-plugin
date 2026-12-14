"""Optional type check of client Lua with a locally installed lua-language-server (LuaLS).

LuaLS is not bundled. It is looked up from MILIASTRA_WONDERLAND_LUALS, PATH and the
Lua extension (sumneko.lua) of VS Code-compatible editors. Annotations for the client
API come from vendor/miliastra-lua-api (MIT, see its SOURCE.json).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[3]
ANNOTATIONS = ROOT / 'vendor' / 'miliastra-lua-api'
ENV = 'MILIASTRA_WONDERLAND_LUALS'
EDITOR_DIRS = ('.vscode', '.vscode-insiders', '.vscode-oss', '.cursor', '.windsurf', '.trae', '.trae-cn')
TIMEOUT = 180
# Runtime rules: io.* and coroutine.* are unavailable in the client Lua runtime.
DISABLED_LIBRARIES = {'io': 'disable', 'coroutine': 'disable'}
# need-check-nil flags every lookup result used without a nil check; too noisy for UI scripts.
DISABLED_DIAGNOSTICS = ['need-check-nil']
SEVERITY = {1: 'error', 2: 'warning', 3: 'information', 4: 'hint'}
# LuaLS stores columns below 10000 per line; later tokens on a longer line lose their place.
LINE_LIMIT = 9000
SPLIT_AT = 4000
LONG_BRACKET = re.compile(r'\[(=*)\[')


def wrap_long_lines(code: str) -> tuple[str, list[tuple[int, int]], bool]:
    """Break over-long lines after commas or semicolons outside strings and comments.

    Returns the new text, (original line, column offset) for each new line, and whether
    some line is still over the limit (for example one very long string).
    """
    lines = code.split('\n')
    if all(len(line) <= LINE_LIMIT for line in lines):
        return code, [(number, 0) for number in range(1, len(lines) + 1)], False
    out = []
    positions = [(1, 0)]
    line, column, run = 1, 0, 0
    state, close = 'code', ''
    index, size = 0, len(code)
    line_lengths = [len(text) for text in lines]
    while index < size:
        char = code[index]
        if state == 'code':
            if char in '\'"':
                state, close = 'short', char
            elif code.startswith('--', index):
                match = LONG_BRACKET.match(code, index + 2)
                if match:
                    state, close = 'long', ']' + match[1] + ']'
                    out.append(code[index:match.end()])
                    width = match.end() - index
                    column, run, index = column + width, run + width, match.end()
                    continue
                state = 'comment'
            elif char == '[':
                match = LONG_BRACKET.match(code, index)
                if match:
                    state, close = 'long', ']' + match[1] + ']'
                    out.append(match[0])
                    width = match.end() - index
                    column, run, index = column + width, run + width, match.end()
                    continue
        elif state == 'short':
            if char == '\\' and index + 1 < size:
                out.append(code[index:index + 2])
                if code[index + 1] == '\n':
                    line, column, run = line + 1, 0, 0
                    positions.append((line, 0))
                else:
                    column, run = column + 2, run + 2
                index += 2
                continue
            if char == close:
                state = 'code'
        elif state == 'long':
            if code.startswith(close, index):
                out.append(close)
                column, run, index = column + len(close), run + len(close), index + len(close)
                state = 'code'
                continue
        elif state == 'comment' and char == '\n':
            state = 'code'
        out.append(char)
        index += 1
        if char == '\n':
            line, column, run = line + 1, 0, 0
            positions.append((line, 0))
            continue
        column, run = column + 1, run + 1
        if (state == 'code' and char in ',;' and run >= SPLIT_AT
                and line_lengths[line - 1] > LINE_LIMIT):
            out.append('\n')
            positions.append((line, column))
            run = 0
    text = ''.join(out)
    long_line = any(len(piece) >= 10000 for piece in text.split('\n'))
    return text, positions, long_line


def _executable_name() -> str:
    return 'lua-language-server.exe' if os.name == 'nt' else 'lua-language-server'


def _version_key(path: Path) -> tuple:
    match = re.search(r'sumneko\.lua-(\d+)\.(\d+)\.(\d+)', path.as_posix())
    return tuple(int(part) for part in match.groups()) if match else (0, 0, 0)


def find() -> tuple[Path | None, str]:
    """Return (executable, source); source says where it was found or why not."""
    configured = os.environ.get(ENV, '').strip()
    if configured:
        path = Path(configured)
        if not path.is_absolute():
            return None, 'env_invalid'
        if path.is_dir():
            for candidate in (path / _executable_name(), path / 'bin' / _executable_name()):
                if candidate.is_file():
                    return candidate, 'env'
            return None, 'env_invalid'
        return (path, 'env') if path.is_file() else (None, 'env_invalid')
    on_path = shutil.which('lua-language-server')
    if on_path:
        return Path(on_path).absolute(), 'path'
    home = Path.home()
    candidates = []
    for name in EDITOR_DIRS:
        extensions = home / name / 'extensions'
        if extensions.is_dir():
            for folder in extensions.glob('sumneko.lua-*'):
                executable = folder / 'server' / 'bin' / _executable_name()
                if executable.is_file():
                    candidates.append(executable)
    if candidates:
        return max(candidates, key=_version_key), 'editor_extension'
    return None, 'not_found'


def _version(executable: Path) -> str | None:
    try:
        result = subprocess.run(
            [str(executable), '--version'], capture_output=True, encoding='utf-8',
            errors='replace', timeout=30, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r'\d+\.\d+\.\d+', result.stdout + result.stderr)
    return match[0] if match else None


def _annotation_source() -> dict:
    source = json.loads((ANNOTATIONS / 'SOURCE.json').read_text('utf-8'))
    return {'name': source['name'], 'version': source['version'], 'license': source['license']}


def _script_index(uri: str) -> int | None:
    name = Path(unquote(urlparse(uri).path)).name
    match = re.fullmatch(r'script_(\d+)\.lua', name)
    return int(match[1]) if match else None


def _nil_noise(diagnostic: dict) -> bool:
    # A local first assigned nil and filled later is still inferred as nil by LuaLS.
    return diagnostic.get('code') == 'inject-field' and 'reference of `nil`' in diagnostic.get('message', '')


def _diagnostics(output: Path, count: int) -> list[list[dict]]:
    found = json.loads(output.read_text('utf-8'))
    # LuaLS serializes an empty table as [] on clean runs.
    if found == []:
        found = {}
    if not isinstance(found, dict):
        raise ValueError('Unexpected LuaLS report')
    by_script = [[] for _ in range(count)]
    for uri, diagnostics in found.items():
        index = _script_index(uri)
        if index is None or index >= count or not isinstance(diagnostics, list):
            raise ValueError('Unexpected LuaLS source')
        for diagnostic in diagnostics:
            start = diagnostic['range']['start']
            if (not isinstance(diagnostic['message'], str)
                    or not isinstance(diagnostic.get('code', ''), str)
                    or type(diagnostic.get('severity', 2)) is not int
                    or any(type(start[key]) is not int or start[key] < 0 for key in ('line', 'character'))):
                raise ValueError('Unexpected LuaLS diagnostic')
            by_script[index].append(diagnostic)
    return by_script


def typecheck(codes: list[str], *, luals=None) -> dict:
    """Type-check Lua bodies. Returns {'status', 'tool', 'annotations', 'results'|'reason'}."""
    executable, source = find() if luals is None else luals
    report = {'annotations': _annotation_source()}
    if executable is None:
        report.update(status='not_checked', reason=source)
        return report
    version = _version(executable)
    report['tool'] = {'name': 'lua-language-server', 'version': version, 'found_by': source}
    if version is None:
        report.update(status='not_checked', reason='not_runnable')
        return report
    with tempfile.TemporaryDirectory(prefix='qianxing-luals-') as temp:
        temp = Path(temp)
        workspace = temp / 'workspace'
        workspace.mkdir()
        wrapped = [wrap_long_lines(code) for code in codes]
        for index, (text, _, _) in enumerate(wrapped):
            (workspace / f'script_{index}.lua').write_text(text, encoding='utf-8', newline='')
        config = {
            'runtime.version': 'Lua 5.3',
            'runtime.builtin': DISABLED_LIBRARIES,
            'workspace.library': [str(ANNOTATIONS / 'library')],
            'workspace.checkThirdParty': False,
            'diagnostics.disable': DISABLED_DIAGNOSTICS,
            'type.weakNilCheck': True,
        }
        (workspace / '.luarc.json').write_text(json.dumps(config), encoding='utf-8')
        logs = temp / 'logs'
        command = [
            str(executable),
            f'--check={workspace}',
            '--checklevel=Warning',
            '--check_format=json',
            '--locale=en-us',
            f'--logpath={logs}',
            f'--metapath={temp / "meta"}',
        ]
        try:
            completed = subprocess.run(command, capture_output=True, timeout=TIMEOUT, cwd=str(temp))
        except subprocess.TimeoutExpired:
            report.update(status='not_checked', reason='timeout')
            return report
        except (OSError, subprocess.SubprocessError):
            report.update(status='not_checked', reason='not_runnable')
            return report
        if completed.returncode not in (0, 1):
            report.update(status='not_checked', reason='check_failed')
            return report
        try:
            found = _diagnostics(logs / 'check.json', len(codes))
        except (OSError, ValueError, KeyError, TypeError):
            report.update(status='not_checked', reason='unreadable_output')
            return report
        # Exit 1 is also used for valid findings. Require evidence before filtering noise.
        if completed.returncode == 1 and not any(found):
            report.update(status='not_checked', reason='check_failed')
            return report
    results = [[] for _ in codes]
    for index, diagnostics in enumerate(found):
        for diagnostic in diagnostics:
            if _nil_noise(diagnostic):
                continue
            start = diagnostic['range']['start']
            positions = wrapped[index][1]
            row = min(start['line'], len(positions) - 1)
            line, offset = positions[row]
            results[index].append(
                {
                    'code': diagnostic.get('code'),
                    'severity': SEVERITY.get(diagnostic.get('severity'), 'warning'),
                    'message': diagnostic['message'],
                    'line': line,
                    'column': offset + start['character'] + 1,
                }
            )
    for diagnostics in results:
        diagnostics.sort(key=lambda d: (d['line'], d['column'], d['code'] or ''))
    report['results'] = results
    report['long_lines'] = [entry[2] for entry in wrapped]
    report['status'] = 'warnings' if any(results) else 'passed'
    return report

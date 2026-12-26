"""Version evidence for resuming a single moved game directory, without an external registry."""
import difflib
from io import BytesIO
import json
from pathlib import Path
import zipfile

from authoring_io import canonical, inventory, read_json, sha, sha_file, write_json
from portable_trust import listed_path


BASELINE = 'built-source.zip'
ESSENTIAL = ('level.gil', 'bindings.json', BASELINE)
OPTIONAL = ('records.json',)  # Stable names for records read from an existing level.
SCHEMA = 'miliastra-version/v1'


def validate_intent(intent):
    """Notes supplied by the authoring AI, never executable instructions or test results."""
    if not isinstance(intent, dict) or set(intent) - {'request', 'keep', 'defaults', 'replaces'}:
        raise ValueError('intent 只记录委托、保留项、暂定细节和替换项')
    for key, value in intent.items():
        lines = [value] if key == 'request' else value
        if not isinstance(lines, list) or len(lines) > 100 or any(
                not isinstance(line, str) or not line.strip() or len(line) > 4000 for line in lines):
            raise ValueError(f'intent.{key} 应为简短的创作说明')


def _evidence(game):
    """Preserve physical inputs and observations even when a case keeps its old name.

    Count evidence within each case. New wording, timing, coordinates and extra steps are allowed.
    The current build must still execute the checks; this is not a semantic comparison of two games.
    """
    from collections import Counter
    from miliastra.client.regressions import pointer_events

    proof = Counter()
    ui = game.get('ui', {})
    for key, case in [(None, ui.get('case', {})), *ui.get('regressions', {}).items()]:
        name = '主界面' if key is None else f'回归「{key}」'
        for row in pointer_events(case).get('events', []):
            if row.get('kind') == 'pointer' and row.get('payload', {}).get('type') in ('down', 'up'):
                proof[name, '画面按下' if row['payload']['type'] == 'down' else '画面松开'] += 1
        for row in case.get('asserts', []):
            if row.get('kind') == 'hit':
                proof[name, '命中 ' + str(row.get('equals'))] += 1
            elif row.get('kind') == 'control':
                proof[name, f"核对 {row.get('name', row.get('binding'))} 的 {row.get('field')}"] += 1
        for row in (ui if key is None else case).get('render_checks', []):
            if 'visible_text' in row:
                proof[name, '文字完整可见 ' + str(row.get('name'))] += 1
    for key, case in game.get('trials', {}).items():
        name = f'路线「{key}」'
        for step in case['steps']:
            actor = str(step.get('player', 1)) + ' 号'
            if 'walk' in step:
                proof[name, actor + '实际步行'] += 1
            if 'reconnect' in step:
                proof[name, actor + '重新进入'] += 1
            if 'result' in step.get('expect', {}):
                proof[name, actor + '核对结算状态'] += 1
    return proof


def missing_evidence(old, new):
    try:
        missing = _evidence(old) - _evidence(new)
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError('无法核对两版的试玩步骤和观察结果，请保留原版并检查用例') from exc
    return [f'{name} 缺少「{what}」{count} 次' for (name, what), count in missing.items()]


def archive_sources(data, dest=None):
    """No extractall, implicit relative links, duplicate case variants or unbounded decompression."""
    result = {}
    seen = set()
    with zipfile.ZipFile(BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > 20000 or sum(i.file_size for i in members) > 512 * 1024 * 1024:
            raise ValueError('制作底稿过大，无法安全读取')
        for info in members:
            name = info.filename
            target = listed_path(dest or Path('source'), name)
            if info.is_dir() or name.casefold() in seen or (info.external_attr >> 28) == 10:
                raise ValueError('制作底稿中有不明确的路径')
            seen.add(name.casefold())
            body = archive.read(info)
            if dest is None:
                result[name] = body
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as stream:
                    stream.write(body)
    if 'game.json' not in seen:
        raise ValueError('制作底稿缺少游戏描述')
    return result


def read_snapshot(folder):
    """Check only immutable evidence needed by an update. Drafts in source/ can legitimately change."""
    folder = Path(folder)
    root = folder / 'level'
    manifest_path = listed_path(root, 'manifest.json')
    manifest = read_json(manifest_path) if manifest_path.is_file() else {}
    files = manifest.get('files', {})
    modern = manifest.get('source_layout') == 'miliastra-game-directory/v1'
    names = list(ESSENTIAL)
    names.extend(name for name in OPTIONAL if name in files or (root / name).exists())
    if 'version.json' in files:
        names.append('version.json')
    elif (root / 'version.json').exists() or 'version' in manifest:
        raise ValueError('版本记录不完整，请先核对原版')
    contents = {}
    for name in names:
        payload = listed_path(root, name).read_bytes()
        if (modern or name in files) and sha(payload) != files.get(name):
            raise ValueError(f'上次制作的 {name} 和交付记录不一致。保留当前文件，另用上次原版与最新导出比对')
        contents[name] = payload
    # A legacy delivery may have no version evidence. Do not invent a successful test or ancestry.
    version = json.loads(contents['version.json']) if 'version.json' in contents else {}
    if 'version.json' in contents and (not isinstance(version, dict) or version.get('schema') != SCHEMA
            or version.get('level_sha256') != sha(contents['level.gil'])
            or any(version.get(k) != manifest.get('version', {}).get(k) for k in ('work_id', 'revision', 'parent'))):
        raise ValueError('版本记录与成品不符')
    return contents, version


def record(folder, *, snapshot=None, base=None, changes=(), preserved=None, decisions=()):
    """Just the direct parent, never a recursive copy of the previous workspace or user files."""
    folder = Path(folder)
    source, level = folder / 'source', folder / 'level'
    game = read_json(source / 'game.json')
    built = inventory(source)
    actual = sha_file(level / 'level.gil')
    content = sha(canonical({'files': built, 'level': actual}).encode())
    notes = game.get('intent', {})
    archive, prior = snapshot or ({}, {})
    parent = prior.get('revision') or (sha(archive['level.gil']) if archive else None)
    revision = sha(canonical([parent, content]).encode())
    work = prior.get('work_id') or parent or revision
    version = {'schema': SCHEMA, 'work_id': work, 'revision': revision, 'parent': parent,
               'level_sha256': actual, 'source_sha256': sha(canonical(built).encode()),
               'name': game['name'], 'origin': prior.get('origin', 'existing' if 'existing' in game else 'generated'),
               'intent': notes, 'changes': list(changes), 'preserved': preserved or {}, 'decisions': list(decisions),
               'editor': 'not_checked', 'host': 'not_checked'}
    if archive:
        # These files stay outside the playable/export folder. No project history in a standalone level.
        recovery = folder / 'history'
        recovery.mkdir()
        saved = {key: archive[key] for key in ESSENTIAL}
        saved.update({key: archive[key] for key in OPTIONAL if key in archive})
        if base is not None:
            version['base_sha256'] = sha(base)
            if base != saved['level.gil']:
                saved['working.gil'] = base
        for name, data in saved.items():
            (recovery / name).write_bytes(data)
        version['history'] = {name: sha(value) for name, value in saved.items()}
        version['previous_intent'] = prior.get('intent', {})
        version['parent_evidence'] = 'recorded' if prior else 'legacy_file_only'
    write_json(level / 'version.json', version)
    return {key: version[key] for key in ('work_id', 'revision', 'parent', 'level_sha256')}


def read_history(folder, version):
    result = {}
    for name, digest in version.get('history', {}).items():
        if name not in (*ESSENTIAL, *OPTIONAL, 'working.gil'):
            raise ValueError('不支持的恢复文件')
        data = listed_path(folder / 'history', name).read_bytes()
        if sha(data) != digest:
            raise ValueError('恢复文件与上次的记录不一致。请保留原件')
        result[name] = data
    return result


def _source_diff(old, new):
    """A bounded, advisory patch for the AI. Never apply one of these automatically."""
    changed = []
    for name in sorted(old.keys() | new.keys()):
        before, after = old.get(name, b''), new.get(name, b'')
        if before == after:
            continue
        row = {'name': name, 'was': sha(before) if name in old else None,
               'now': sha(after) if name in new else None}
        if name.endswith(('.lua', '.py')) and len(before) + len(after) <= 128 * 1024:
            left, right = (body.decode('utf-8', errors='replace').splitlines() for body in (before, after))
            if len(left) + len(right) <= 3000:
                lines = list(difflib.unified_diff(left, right, n=1, lineterm=''))
                row['diff'] = '\n'.join(lines)[:5000]
                row['truncated'] = len(row['diff']) < len('\n'.join(lines))
        changed.append(row)
    return changed


def playtest_entry(folder, level_sha256):
    """Never offer a missing, altered, unrelated or relocated arbitrary executable as the preview."""
    level = Path(folder) / 'level'
    manifest = listed_path(level, 'manifest.json')
    if not manifest.is_file():
        return None
    report = read_json(manifest)
    meta = report.get('playtest') or {}
    if meta.get('file') != 'play.html' or meta.get('level_sha256') != level_sha256:
        return None
    path = listed_path(level, 'play.html')
    digest = report.get('files', {}).get('play.html')
    if path.is_file() and sha_file(path) == digest and sha_file(listed_path(level, 'level.gil')) == level_sha256:
        scope = meta.get('scope', 'local_ui')
        if scope not in ('local_ui', 'local_walk'):
            return None
        return {'path': 'level/play.html', 'sha256': digest, 'scope': scope,
                **({'players': meta.get('players', [])} if scope == 'local_walk' else {}),
                'level_sha256': level_sha256, 'requires_browser_self_test': True}


def resume(folder, *, include_sources=False):
    """Read the shipped source, its differences and any unbuilt draft. Never run code on open."""
    folder = Path(folder)
    snapshot, version = read_snapshot(folder)
    files = archive_sources(snapshot[BASELINE])
    game = json.loads(files['game.json'])
    history = read_history(folder, version)
    old = archive_sources(history[BASELINE]) if history else {}
    visible = {k: sha(v) for k, v in files.items()}
    draft = inventory(folder / 'source') if (folder / 'source').is_dir() else {}
    edits = sorted(k for k in visible.keys() | draft.keys() if visible.get(k) != draft.get(k))
    result = {'status': 'passed', 'scope': 'version', 'name': game['name'], 'level_sha256': sha(snapshot['level.gil']),
              'evidence': 'recorded' if version else 'legacy_file_only', 'version': version or None,
              'unbuilt_changes': edits, 'previous_available': bool(old),
              'source_changes': _source_diff(old, files) if old else [],
              'editable': 'source/game.json', 'level': 'level/level.gil',
              'cases': list(game.get('ui', {}).get('regressions', {})),
              'trial_names': list(game.get('trials', {}))}
    if entry := playtest_entry(folder, result['level_sha256']):
        result['playtest'] = entry
    if include_sources:
        for label, items in [('current', files), ('previous', old)]:
            if not items:
                continue
            description = json.loads(items['game.json'])
            # Expansion stores inline models separately. A fileless host must
            # be able to resubmit this exact work using only the trusted archive.
            scene = description.get('scene')
            if isinstance(scene, dict) and isinstance(scene.get('models'), str):
                models = scene['models']
                if models.endswith('.json') and models in items:
                    scene['models'] = json.loads(items[models])
            item = {'game': description}
            script = description.get('ui', {}).get('script')
            if script in items and Path(script).name == 'screen.lua':
                item['screen_lua'] = items[script].decode('utf-8')
                item['game']['ui']['script'] = 'screen.lua'
            if len(canonical(item).encode()) > 512 * 1024:
                raise ValueError('工程较大，请直接使用工程目录里的源文件')
            result[label] = item
    return result

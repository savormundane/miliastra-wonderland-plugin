"""Replay bounded pointer or walking inputs against the recorded, immutable game revision."""
import json
import math
from pathlib import Path
import shutil
import tempfile

from authoring_io import finish, output_directory, read_json, sha, sha_file, write_json
from game_history import read_snapshot
from portable_trust import listed_path


def _case(trace):
    tick = trace.get('tick') if isinstance(trace, dict) else None
    if type(tick) is not int or not 0 <= tick <= 3600 or set(trace) != {'tick', 'events', 'labels'}:
        raise ValueError('无效的记录时长')
    events, labels = trace['events'], trace['labels']
    if not isinstance(events, list) or len(events) > 600 or not isinstance(labels, list) or len(labels) > 64 or any(
            not isinstance(value, str) or len(value) > 160 for value in labels):
        raise ValueError('记录内容超出限制')
    inputs = []
    previous, pressed = 0, False
    for row in events:
        if not isinstance(row, dict) or set(row) != {'tick', 'action', 'x', 'y'}:
            raise ValueError('只接受画面内的操作')
        at = row['tick']
        action = row['action']
        if (type(at) is not int or not previous <= at <= tick or action not in ('down', 'up', 'move', 'cancel')
                or (action == 'down') == pressed or any(type(v) not in (int, float) or not 0 <= v <= 8192
                                                        or not math.isfinite(v) for v in (row['x'], row['y']))):
            raise ValueError('无效的按压、移动或松开')
        previous, pressed = at, action in ('down', 'move')
        inputs.append({'kind': 'pointer', 'source': 'desktop', 't': at / 30,
                       'payload': {'type': action, 'x': row['x'], 'y': row['y']}})
    return {'format': 'qxqy-autotest', 'version': 1, 'name': '本局反馈', 'duration': tick / 30,
            'events': inputs, 'asserts': []}


def _replay(raw, spec, trace, stage):
    from beyond_backend import run
    # Never execute a supplied scenario, script, path, assertion or selector from a feedback file.
    case = _case(trace)
    if language := spec['case'].get('language'):
        case['language'] = language
    for row in [spec['gil'], *spec['scripts']]:
        if row.get('source') != 'level.gil' or row.get('sha256') != sha(raw):
            raise ValueError('试玩记录与当前关卡挂载不符')
    job = {'schema': spec['schema'], 'gil': spec['gil'], 'scripts': spec['scripts'], 'case': case}
    with tempfile.TemporaryDirectory(prefix='mw-feedback-') as directory:
        root = Path(directory)
        (root / 'level.gil').write_bytes(raw)
        write_json(root / 'case.json', job)
        result = run(root / 'case.json', None, root / 'result', preview=True)
        if result['status'] != 'passed' or result['checks']['lua']['status'] != 'passed':
            raise ValueError('反馈版本匹配，但原版回放没有通过。请保留反馈并核对关卡脚本')
        view = read_json(root / 'result/render.json')
        if any(e['x'] > view['width'] or e['y'] > view['height'] for e in trace['events']):
            raise ValueError('操作超出本版画布')
        texts = [str(p['text'])[:160] for p in view['paint'] if p.get('text')][:64]
        shutil.copyfile(root / 'result/preview.png', stage / 'preview.png')
    # Provide input only. The AI must specify what ought to happen on the new version.
    inputs = {key: case[key] for key in ('name', 'duration', 'events')}
    write_json(stage / 'replay-inputs.json', inputs)
    same = texts == trace['labels']
    return {'replay': 'matched_text' if same and texts else 'no_text' if same else 'different_text',
            'at': case['duration'], 'event_count': len(case['events']),
            'reported_text': trace['labels'], 'observed_text': texts,
            'replay_file': 'replay-inputs.json', **({'replay_inputs': inputs} if len(case['events']) <= 48 else {}),
            'preview': 'preview.png', 'backend_bundle_sha256': result['backend_bundle_sha256']}


def review(folder, feedback, out, *, expected_manifest=None):
    folder, feedback = Path(folder).resolve(), Path(feedback).resolve()
    level = folder / 'level'
    if feedback.stat().st_size > 256 * 1024:
        raise ValueError('反馈文件超出限制')
    data = feedback.read_bytes()
    value = json.loads(data)
    panel = isinstance(value, dict) and value.get('schema') == 'miliastra-panel-feedback/v1'
    actual_manifest = (folder if panel else level) / 'manifest.json'
    if expected_manifest is not None and actual_manifest != Path(expected_manifest).resolve():
        raise ValueError('反馈类型与指定的试玩目录不一致')
    if panel:
        from miliastra.play.panel_feedback import review_panel
        return review_panel(folder, feedback, data, value, out)
    manifest = listed_path(level, 'manifest.json')
    if (not isinstance(value, dict) or value.get('schema') != 'miliastra-feedback/v1'
            or set(value) - {'schema', 'work_id', 'revision', 'level_sha256', 'note', 'trace'}
            or not isinstance(value.get('note'), str) or len(value['note']) > 1200):
        raise ValueError('请使用试玩页保存的原始反馈')
    inputs = {str(feedback): sha(data), str(manifest): sha_file(manifest)}
    snapshot, version = read_snapshot(folder)
    keys = ('work_id', 'revision', 'level_sha256')
    if not version or any(value.get(k) != version[k] for k in keys):
        raise ValueError('这条反馈来自另一版。请找到对应作品后重放，当前版本未修改')
    inputs.update({str(level / name): sha(raw) for name, raw in snapshot.items()})
    meta = read_json(manifest).get('playtest') or {}
    walk = meta.get('scope') == 'local_walk' and meta.get('level_sha256') == version['level_sha256']
    report = {'status': 'passed', 'kind': 'game-feedback', 'revision': version['revision'],
              'level_sha256': version['level_sha256'], 'note': value['note'], 'replay': 'not_recorded',
              'scope': 'local_walk' if walk else 'local_ui', 'editor_tested': False}
    with output_directory(out) as stage:
        if 'trace' in value and walk:
            from miliastra.play.feedback import replay
            report.update(replay(snapshot['level.gil'], value['trace'], meta['players'], stage))
        elif 'trace' in value:
            path = listed_path(level, 'play.json')
            raw = path.read_bytes()
            if sha(raw) != read_json(manifest)['files'].get('play.json'):
                raise ValueError('原版试玩配置已更改，请先找回对应版本')
            inputs[str(path)] = sha(raw)
            report.update(_replay(snapshot['level.gil'], json.loads(raw), value['trace'], stage))
        write_json(stage / 'report.json', report)
        finish(stage, inputs, kind=report['kind'], status='passed')
    return report

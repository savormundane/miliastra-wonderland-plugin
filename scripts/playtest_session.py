"""Bind a local playthrough to its own inputs. Only replay data crosses to another build."""
import json
from html import escape
import math
import re
import shutil
import subprocess
from pathlib import Path

from authoring_io import (DiagnosticError, canonical, finish, output_directory, read_json, require_fields,
                          require_new_output, sha, sha_file, write_json)
from miliastra.mcp.workspace import linked
from miliastra.client.observations import action_summary, collect_actions, decisions, validate_actions

VIEWER = Path(__file__).with_name('playtest_review.html')
FORMAT = 'miliastra-playtest'


def _digest(value):
    return sha(canonical(value).encode('utf-8'))


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def _valid_sha(value):
    return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)


def _validate_observation(point):
    if (not _valid_sha(point['paint']) or not _valid_sha(point['text_sha256'])
            or point['image'] is not None and not _valid_sha(point['image'])):
        raise ValueError('关键帧摘要无效。')
    if (not _number(point['at']) or point['at'] < 0 or type(point['frame']) is not int
            or point['frame'] < 0 or type(point['event']) is not int):
        raise ValueError('关键帧时间或位置无效。')
    changes, logs = point['changes'], point['recent_logs']
    if (not isinstance(changes, list) or type(point['change_count']) is not int
            or len(changes) != min(12, point['change_count']) or not isinstance(logs, list) or len(logs) > 3):
        raise ValueError('关键帧文字或日志数量无效。')
    for change in changes:
        if (not isinstance(change['name'], str) or type(change['no_visible_lines']) is not bool or
                any(v is not None and not isinstance(v, str) for v in (change['before'], change['after']))):
            raise ValueError('关键帧文字无效。')
    for log in logs:
        if not _number(log['at']) or not all(isinstance(log[k], str) for k in ('level', 'text')):
            raise ValueError('关键帧日志无效。')
    pointer = point['pointer']
    if pointer is None:
        if point['kind'] == 'release':
            raise ValueError('松开事件缺少坐标。')
        return
    down = pointer['down']
    for position in (pointer, down):
        if position is not None and not all(_number(position[k]) for k in ('x', 'y')):
            raise ValueError('关键帧坐标无效。')
    if down is not None and (control := down['control']) is not None:
        if (not all(isinstance(control[k], str) for k in ('name', 'kind'))
                or not all(_number(control['box'][k]) for k in ('left', 'bottom', 'width', 'height'))):
            raise ValueError('按下目标信息无效。')


def _validate_timeline(timeline):
    """Accept pointer batches only. The configured play.json remains the sole script source."""
    canvas, batches, case, points = (timeline[k] for k in ('canvas', 'batches', 'case', 'points'))
    if not isinstance(canvas['id'], str) or any(
        type(canvas[k]) is not int or canvas[k] <= 0 for k in ('width', 'height')
    ):
        raise ValueError('试玩画布无效。')
    require_fields(case, ('format', 'version', 'name', 'playerCount', 'dt', 'events', 'asserts', 'duration'))
    events = case['events']
    if (case['format'] != 'qxqy-autotest' or case['version'] != 1 or case['asserts'] != []
            or case['playerCount'] != 1 or not _number(case['duration']) or not isinstance(events, list)
            or not isinstance(batches, list) or not batches or not isinstance(points, list) or len(points) < 2):
        raise ValueError('需要单人指针记录。复盘不接受外部断言。')
    expected = [('start', 0, None)]
    start = 0
    last_time = 0
    for batch in batches:
        if not isinstance(batch, list) or len(batch) != 3:
            raise ValueError('试玩时间步无效。')
        elapsed, end, note = batch
        if (not _number(elapsed) or elapsed < 0 or type(end) is not int or not start <= end <= len(events)
                or note is not None and (not isinstance(note, str) or len(note) > 240)):
            raise ValueError('试玩时间、事件顺序或标记无效。')
        for i in range(start, end):
            event = events[i]
            require_fields(event, ('kind', 't', 'source', 'payload'))
            payload = event['payload']
            require_fields(payload, ('type', 'x', 'y'))
            if (event['kind'] != 'pointer' or event['source'] != 'desktop' or payload['type'] not in ('down', 'move', 'up')
                    or not all(_number(n) for n in (event['t'], payload['x'], payload['y']))
                    or not last_time <= event['t'] <= case['duration']):
                raise ValueError('试玩记录只能包含有限坐标的按下、移动和松开。')
            last_time = event['t']
            if payload['type'] == 'up':
                expected.append(('release', i + 1, None))
        if note is not None:
            expected.append(('mark', end, note))
        start = end
    expected.append(('end', start, None))
    if start != len(events) or expected != [(p['kind'], p['event'], p['note']) for p in points]:
        raise ValueError('试玩记录缺少输入或关键帧。')
    for point in points:
        _validate_observation(point)
        if point['kind'] == 'release':
            event = events[point['event'] - 1]
            if point['at'] != event['t'] or any(point['pointer'][k] != event['payload'][k] for k in ('x', 'y')):
                raise ValueError('松开事件和关键帧不一致。')
    if (points[0]['at'] != 0 or points[-1]['at'] != case['duration']
            or any(a['at'] > b['at'] or a['frame'] > b['frame'] for a, b in zip(points, points[1:]))):
        raise ValueError('关键帧与模拟时间不一致。')


def read_recording(path, binding, compare):
    raw = path.read_bytes()
    try:
        record = json.loads(raw)
        if (record['format'] != FORMAT or record['schema'] != 1
                or record['checksum'] != _digest({k: v for k, v in record.items() if k != 'checksum'})):
            raise ValueError('试玩记录格式或校验值不匹配。')
        _validate_timeline(record['timeline'])
        validate_actions(record['binding'], record['timeline']['points'])
        if 'component_map' in record['binding']:
            from miliastra.client.component_review import validate_observations
            validate_observations(record['binding'], record['timeline']['points'])
        if not all(_valid_sha(record['binding'][key]) for key in ('spec_sha256', 'artifact_sha256')):
            raise ValueError('缺少原版配置或产物摘要。')
        if record['binding'].get('runtime_sha256') != binding['runtime_sha256']:
            raise ValueError('回放的运行时版本不同，请先用录制时的插件版本复盘。')
        if record['binding'] != binding and not compare:
            raise ValueError('配置、挂载或产物已变化。请选原版回放，或明确使用 --compare 对照新版本。')
        if record['binding']['kind'] != binding['kind']:
            raise ValueError('请在同一类工程之间对照。')
    except (KeyError, TypeError, IndexError, OverflowError) as exc:
        raise ValueError('试玩记录缺少必需数据或字段类型错误。') from exc
    return record, sha(raw)


def _differences(before, after):
    def pressed(point):
        down = (point.get('pointer') or {}).get('down') or {}
        control = down.get('control') or {}
        return (control.get('name'), control.get('kind'), control.get('box'))

    fields = []
    if after['kind'] == 'release' and pressed(before) != pressed(after):
        fields.append('pressed_control')
    if before['text_sha256'] != after['text_sha256']:
        fields.append('control_text')
    if before['image'] and after['image']:
        if before['image'] != after['image']:
            fields.append('picture')
    elif before['paint'] != after['paint']:
        fields.append('paint')
    if 'actions' in before and 'actions' in after and decisions(before) != decisions(after):
        fields.append('rule')
    return fields


def _draw_frames(scratch, points):
    """The paint lists the worker kept, as pictures named by the SHA-256 of their PNG."""
    from miliastra.client.draw import render
    drawn = {}
    for point in points:
        key = point.get('image')
        if not key:
            continue
        if key not in drawn:
            source = scratch / (key + '.paint.json')
            if not source.is_file():
                drawn[key] = key if (scratch / (key + '.png')).is_file() else None
                continue
            frame = read_json(source)
            png, _ = render(frame['paint'], frame['width'], frame['height'])
            drawn[key] = sha(png)
            (scratch / (drawn[key] + '.png')).write_bytes(png)
        point['image'] = drawn[key]


def _review_checks(command, env):
    # Run only after the desktop or replay worker has closed. A check timeout must not lose a take.
    report = Path(command[-1]).with_name('regressions.json')
    try:
        subprocess.run([*command[:-1], str(report), '--regressions'], env=env, capture_output=True,
                       timeout=45, check=True)
        from client_preview import finish_regressions
        return finish_regressions(read_json(report))
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'status': 'not_checked', 'cases': [], 'message': '独立回归执行中断，请用本版试玩配置重新检查。'}


def _save(directory, scratch, inputs, binding, timeline, baseline, recording, compare, regressions=None):
    points = timeline['points']
    previous = baseline['timeline']['points'] if baseline else []
    scope = None
    instance_diffs = set()
    if baseline and ('component_map' in binding or 'component_map' in baseline['binding']):
        from miliastra.client.component_review import compare_instances
        scope = compare_instances(baseline['binding'], binding, previous, points)
        instance_diffs = {r['first_difference']['index'] for r in scope.get('instances', []) if r['first_difference']}
    differences = []
    for index, (before, after) in enumerate(zip(previous, points)):
        fields = _differences(before, after)
        if index in instance_diffs:
            fields.append('component')
        if fields:
            differences.append({'index': index, 'at': after['at'], 'fields': fields})
    marked = [i for i, p in enumerate(points) if p['kind'] == 'mark']
    focus = differences[0]['index'] if differences else marked[0] if marked else max(1, len(points) - 2)
    record = {'schema': 1, 'format': FORMAT, 'binding': binding, 'timeline': timeline}
    record['checksum'] = _digest(record)
    summary = {
        'mode': 'compare' if compare else 'replay' if baseline else 'record',
        'layer': 'interactive_software_preview', 'editor': 'not_checked', 'host': 'not_checked',
        'gameplay': 'not_checked', 'binding': binding, 'canvas': timeline['canvas'],
        'duration': points[-1]['at'], 'event_count': len(timeline['case']['events']),
        'release_count': len(points) - len(marked) - 2, 'mark_count': len(marked),
        'missing_screenshots': sum(not p['image'] for p in points),
        'recording': 'recording.json', 'review': 'review.html',
        'focus': focus, 'observation': points[focus],
        'rules': action_summary(binding, points),
    }
    if scope:
        summary['component_scope'] = scope
    if regressions:
        summary['regressions'] = {**regressions, 'layer': 'client_runtime',
                                  'artifact_sha256': binding['artifact_sha256']}
    if baseline:
        first_target = next((d for d in differences if 'pressed_control' in d['fields']), None)
        summary.update(original_binding=baseline['binding'], original_recording_sha256=inputs[str(recording)],
                       original_rules=action_summary(baseline['binding'], previous),
                       rule_difference_count=sum('rule' in d['fields'] for d in differences),
                       visual_difference_count=sum(bool({'picture', 'paint', 'control_text'} & set(d['fields']))
                                                   for d in differences),
                       difference_count=len(differences), first_target_difference=first_target,
                       first_difference=differences[0] if differences else None, original=previous[focus])
    with output_directory(directory) as stage:
        frames = stage / 'frames'
        frames.mkdir()
        for digest in {p['image'] for p in points if p['image']}:
            src = scratch / (digest + '.png')
            if sha_file(src) != digest:
                raise ValueError('关键帧与记录不一致。')
            shutil.copyfile(src, frames / src.name)
        # Only display original frames whose bytes still match. A lone JSON can be replayed too.
        if previous:
            original = recording.parent / 'frames'
            for digest in {p['image'] for p in previous if p['image']}:
                src = original / (digest + '.png')
                if (not (frames / src.name).exists() and not linked(original) and not linked(src)
                        and src.is_file() and sha_file(src) == digest):
                    shutil.copyfile(src, frames / src.name)
                    inputs[str(src)] = digest
        write_json(stage / 'recording.json', record)
        write_json(stage / 'case.json', timeline['case'])
        summary['recording_sha256'] = sha_file(stage / 'recording.json')
        report = {'schema': 1, 'format': 'miliastra-playtest-review', **summary,
                  'points': points, 'previous': previous, 'differences': differences,
                  'inputs': timeline['case']['events']}
        write_json(stage / 'review.json', report)
        data = canonical(report).replace('<', r'\u003c')
        page = VIEWER.read_text(encoding='utf-8').replace('__PLAYTEST_REPORT__', data)
        (stage / 'review.html').write_text(page, encoding='utf-8')
        finish(stage, inputs, kind='playtest', status='passed')
    return summary


def _save_incident(out, journal, binding, error):
    """An interrupted recording is a diagnostic, never a partial recording or passed receipt."""
    notes, events, last = [], [], None
    with journal.open('rb') as stream:
        for line in stream:
            if not line.endswith(b'\n'):  # A killed worker may leave an incomplete final write.
                break
            row = json.loads(line)
            if row['kind'] == 'note':
                notes.append(row)
            elif row['kind'] == 'input':
                events.append(row)
            elif row['kind'] == 'point':
                last = row
    attempted = events[-1] if events and (last is None or events[-1]['event'] > last['event']) else None
    message = getattr(error, 'stderr', None) or str(error)
    if isinstance(message, bytes):
        message = message.decode('utf-8', errors='replace')
    data = {'schema': 1, 'format': 'miliastra-playtest-incident', 'status': 'interrupted',
            'editor': 'not_checked', 'host': 'not_checked', 'gameplay': 'not_checked',
            'layer': 'interactive_software_preview', 'artifact_sha256': binding['artifact_sha256'],
            'spec_sha256': binding['spec_sha256'],
            'error': message[-3000:], 'last_valid': last, 'pending_input': attempted,
            'inputs': events, 'marks': notes}
    with output_directory(out) as stage:
        frame = '<p>没有可用的前一帧。</p>'
        if last and _valid_sha(last['image']):
            _draw_frames(journal.parent, [last])
            image = journal.parent / (last['image'] + '.png')
            if image.is_file() and not linked(image) and sha_file(image) == last['image']:
                shutil.copyfile(image, stage/'last.png')
                frame = '<img src="last.png" alt="最后有效关键帧">'
        write_json(stage/'incident.json', data)
        marks = ''.join(f'<li>输入 {note["event"]} · {escape(note["note"] or "问题标记")}</li>' for note in notes)
        rows = ''.join(f'<li>#{e["event"]}　{escape(e["type"])}　{e["x"]:.1f}, {e["y"]:.1f}　'
                       f'{escape(e["target"] or "")}</li>' for e in events[-12:])
        page = f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src 'self' file:; style-src 'unsafe-inline'">
<title>试玩中断 · 现场记录</title><style>
body{{margin:32px auto;padding:0 18px;max-width:920px;background:#11161c;color:#e1e9ee;font:16px/1.6 system-ui;overflow-wrap:anywhere}}
h1{{color:#ffcb76}}h2{{font-size:19px;color:#79e2c3}}pre{{white-space:pre-wrap;padding:16px;background:#19212b}}
img{{max-width:100%}}small{{color:#afbdca}}</style>
<h1>试玩中断</h1><p>最后一步的结果未知。此记录只能用于排查，修复后请重新录制和验证。</p>
<small>软件试玩 · 产物 {data["artifact_sha256"]}</small>
<h2>最后有效关键帧</h2>{frame}<h2>问题标记</h2><ul>{marks or '<li>未标记</li>'}</ul>
<h2>最近输入</h2><ul>{rows or '<li>尚无操作</li>'}</ul>
<h2>错误信息</h2><pre>{escape(data["error"])}</pre>
<small>全部已暂存的输入见同目录 incident.json。千星导入与实机表现待验。</small></html>'''
        (stage/'incident.html').write_text(page, encoding='utf-8')


def _interrupted(destination, result_path, binding, error):
    journal = result_path.with_name('session.jsonl')
    if destination is None or not journal.is_file():
        raise error
    destination = Path(destination).resolve()
    _save_incident(destination, journal, binding, error)
    path = str(destination/'incident.html')
    raise DiagnosticError('playtest.interrupted', f'试玩中断。现场已保存在 {path}。{error}',
                          status='interrupted', incident=path, artifact_sha256=binding['artifact_sha256']) from error


def run_session(command, env, job, inputs, binding, out, *, record=None, recording=None, compare=False):
    job_path, result_path = map(Path, command[-2:])
    open_review = False
    baseline = None
    if recording is None:
        from preview_player import play_window
        if record is not None:
            record = Path(record).resolve()
            require_new_output(record)
        write_json(job_path, job)
        options = {} if record is None else {'record': record}
        try:
            saved = play_window([*command, '--play'], env, **options)
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
            _interrupted(getattr(exc, 'record', record), result_path, binding, exc)
        if not saved:
            return None
        out, open_review = saved
    else:
        recording = Path(recording).resolve()
        baseline, inputs[str(recording)] = read_recording(recording, binding, compare)
        replay = baseline['timeline']
        job['recording'] = {k: replay[k] for k in ('batches', 'case', 'canvas')}
        write_json(job_path, job)
        proc = subprocess.run(command, capture_output=True, encoding='utf-8', timeout=90, env=env)
        if proc.returncode:
            raise ValueError('软件复盘失败。' + proc.stderr[-2000:])
    try:
        timeline = read_json(result_path)
        _draw_frames(result_path.parent, timeline['points'])
        _validate_timeline(timeline)
        collect_actions(binding, timeline['points'])
        validate_actions(binding, timeline['points'])
        if 'component_map' in binding:
            from miliastra.client.component_review import validate_observations
            validate_observations(binding, timeline['points'])
    except (ValueError, OSError, KeyError, TypeError) as exc:
        if baseline:
            raise
        _interrupted(out, result_path, binding, exc)
    if baseline and (timeline['case']['events'] != replay['case']['events']
                     or timeline['batches'] != replay['batches']):
        raise ValueError('重放输入或模拟时间与记录不一致。')
    regressions = _review_checks(command, env) if 'regressions' in job else None
    summary = _save(out, result_path.parent, inputs, binding, timeline, baseline, recording, compare, regressions)
    if open_review:
        import webbrowser
        try:
            opened = webbrowser.open((out / 'review.html').as_uri())
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            summary['notice'] = '记录已保存，请在输出目录打开 review.html。'
    return {**summary, 'status': 'passed' if baseline else 'closed', 'output': str(Path(out).resolve())}

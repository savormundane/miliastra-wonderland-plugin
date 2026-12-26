"""Re-drive observed same-screen inputs on the sealed GIL, never a supplied scene."""
from base64 import b64decode
import json
import tempfile
from pathlib import Path

from authoring_io import finish, output_directory, sha, sha_file, write_json
from joint_simulator import run
from portable_trust import listed_path


def scenario(trace, config):
    if not isinstance(trace, dict) or set(trace) != {'ticks', 'actions', 'observed'}:
        raise ValueError('只接受试玩页记录的点击、重进和画面文字')
    players = config['players']
    last, actions, labels = trace['ticks'], trace['actions'], trace['observed']
    if (type(last) is not int or not 1 <= last <= 2400 or not isinstance(actions, list)
            or len(actions) > 200 or not isinstance(labels, list) or len(labels) != len(players)
            or any(not isinstance(words, list) or len(words) > 24 or any(
                not isinstance(v, str) or len(v) > 128 for v in words) for words in labels)):
        raise ValueError('记录时长、玩家数或文字超出试玩范围')
    steps = [{'op': 'entity_created', 'entity': entity} for entity in config['init']]
    tick = 0
    for row in actions:
        if (not isinstance(row, list) or len(row) not in (3, 5)
                or type(row[0]) is not int or not max(tick, 1) <= row[0] <= last
                or type(row[2]) is not int or not 1 <= row[2] <= len(players)):
            raise ValueError('操作顺序、时间或玩家不符')
        at, kind, seat = row[:3]
        client = players[seat - 1]
        steps.extend({'op': 'tick', 'dt': .05} for _ in range(at - tick))
        tick = at
        if (kind == 'tap' and len(row) == 5 and
                all(type(p) is int and 0 <= p < limit for p, limit in zip(row[3:], config['canvas']))):
            steps.append({'op': 'tap', 'client': client, 'x': row[3], 'y': row[4]})
        elif kind == 'return' and len(row) == 3 and seat in config['rejoin']:
            steps.extend([{'op': 'settle'}, {'op': 'reenter'}, {'op': 'restart_client', 'client': client}])
        else:
            raise ValueError('本版未开放该操作，或点击在画面外')
    steps.extend({'op': 'tick', 'dt': .05} for _ in range(last - tick))
    steps.extend({'op': 'screen', 'client': p} for p in players)
    spec = {'schema': 2, 'steps': steps, 'clients': [
        {'id': p, 'source': 'level.gil', 'canvas': config['canvas'], 'mapping': config['mapping']}
        for p in players]}
    if config['graphs']:
        spec['server'] = {'source': 'level.gil', 'graph_ids': config['graphs']}
    return spec


def review_panel(folder, feedback, raw, value, out):
    if (set(value) - {'schema', 'level_sha256', 'session_sha256', 'note', 'trace'} or
            not isinstance(value.get('note'), str) or len(value['note']) > 1800):
        raise ValueError('请使用原版同屏试玩反馈')
    manifest = listed_path(folder, 'manifest.json')
    manifest_data = manifest.read_bytes()
    sealed = json.loads(manifest_data)
    files = sealed.get('files', {})
    inputs = {str(manifest): sha(manifest_data), str(feedback): sha(raw)}
    entry = sealed.get('evidence', {}).get('playtest', {})
    if (sealed.get('kind') != 'production' or entry.get('scope') != 'local_mounted_ui'
            or entry.get('status') != 'passed' or not entry.get('interactive')
            or value.get('level_sha256') != entry.get('level_sha256')
            or value.get('session_sha256') != entry.get('session_sha256')):
        raise ValueError('反馈与本次试玩版本不符，请按反馈版本寻找对应原件')
    snapshots = {}
    for name in ('level.gil', 'panel-session.json', 'play.html'):
        path = listed_path(folder, name)
        data = path.read_bytes()
        if sha(data) != files.get(name):
            raise ValueError('原版试玩文件已变化，无法复现 ' + name)
        inputs[str(path)] = sha(data)
        snapshots[name] = data
    config = json.loads(snapshots['panel-session.json'])
    level = sha(snapshots['level.gil'])
    if (level != value.get('level_sha256') or config.get('level_sha256') != level
            or sha(snapshots['panel-session.json']) != value.get('session_sha256')
            or config.get('schema') != 1 or not isinstance(config.get('players'), list)
            or not 1 <= len(config['players']) <= 2 or config.get('canvas') not in ([1600, 900], [1280, 720])
            or not isinstance(config.get('init'), list) or len(config['init']) > 200):
        raise ValueError('原版场次、关卡或玩家信息不一致')
    report = {'status': 'passed', 'kind': 'game-feedback', 'level_sha256': level,
              'note': value['note'], 'replay': 'not_recorded', 'scope': 'local_mounted_ui',
              'editor_tested': False, 'host_tested': False}
    with output_directory(out) as stage:
        if 'trace' in value:
            trace = value['trace']
            spec = scenario(trace, config)
            # Execute exactly the bytes whose hashes we checked. Never read project-supplied paths.
            with tempfile.TemporaryDirectory(prefix='mw-panel-') as temp:
                source = Path(temp).resolve() / 'level.gil'
                source.write_bytes(snapshots['level.gil'])
                result = run(spec, source.parent, timeout=45, expected_inputs={str(source): level},
                             capture='screens')
            screens = result['screens']
            images = result.pop('_observed_images')
            observed = [s['text'] for s in screens]
            matches = observed == trace['observed']
            report.update(replay=('different_text' if not matches else
                                  'matched_text' if any(observed) else 'no_text'),
                          ticks=trace['ticks'], actions=len(trace['actions']), screens=screens,
                          matched=[a == b for a, b in zip(observed, trace['observed'])],
                          interactions=result['interactions'])
            for screen in screens:
                screen['file'] = 'player-{}.png'.format(screen['player'])
                (stage / screen['file']).write_bytes(b64decode(images[screen['image']], validate=True))
            write_json(stage / 'steps.json', spec['steps'])
        if any(sha_file(path) != digest for path, digest in inputs.items()):
            raise ValueError('试玩或反馈文件执行期间有变化')
        write_json(stage / 'report.json', report)
        finish(stage, inputs, kind=report['kind'], status='passed')
    return report

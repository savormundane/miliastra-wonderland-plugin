"""A version can change directory between the producer, the host and the next session."""
from pathlib import Path

from authoring_io import PLUGIN, inventory, read_json, sha_file, write_json
from delivery_artifacts import roles


LAYOUT = 'miliastra-game-directory/v1'


def source_path(level, name, checked):
    """Only the fixed source and tool roots are relative. Keep legacy absolute input checks."""
    from portable_trust import listed_path

    root, _, leaf = name.partition('/')
    if root == 'source':
        return listed_path(level.parent / 'source', leaf, checked)
    if root == 'toolchain':
        return listed_path(PLUGIN, leaf, checked)
    if Path(name).is_absolute():
        return Path(name)
    raise ValueError('Unknown game input location: ' + name)


def seal(folder, report=None, *, kind='production', parent=None, revision=None, signal_fields=None):
    """Bind the final level, replay, recoverable baseline and editable sources after all writes."""
    source = folder / 'source'
    level = folder / 'level'

    def relative(value):
        path = Path(value)
        for root, prefix in ((source, 'source/'), (PLUGIN, 'toolchain/')):
            if path.is_relative_to(root):
                return prefix + path.relative_to(root).as_posix()
        return value

    result = dict(report or {'schema': 2, 'kind': kind, 'editor_tested': False, 'host_tested': False})
    from game_history import record
    result.setdefault('status', 'passed')
    result['version'] = record(folder, **(revision or {}))
    game = read_json(source / 'game.json')
    if 'trials' in game:
        from game_trials import verify
        result['trials'] = verify(level, game['trials'])
    if signal_fields:
        from miliastra.native.signal_update import verify as verify_messages
        result['signal_receipts'] = verify_messages((level / 'level.gil').read_bytes(), read_json(source / 'job.json'),
                                                    signal_fields, read_json(level / 'trials.json'))
    from miliastra.client.browser import build_page
    playtest = build_page(level, result['version'])
    if not playtest and 'trials' in game:
        from miliastra.native.mounted import CoverageGap
        from miliastra.play import build
        try:
            playtest = build(level, result['version'], game['name'])
        except CoverageGap as exc:
            result['playtest_unavailable'] = str(exc)
    if playtest:
        result['playtest'] = playtest
        if 'game' in result:
            result['game']['playtest'] = 'level/play.html'
    for filename in ('read-report.json', 'update-report.json'):
        if (level / filename).is_file():
            details = read_json(level / filename)
            if 'trial' in details:
                result['trial'] = details['trial']
            write_json(level / filename, {**details,
                                          **{k: result[k] for k in ('version', 'playtest', 'playtest_unavailable', 'trials', 'signal_receipts') if k in result}})
    inputs = {relative(name): digest for name, digest in result.get('inputs', {}).items()}
    for name, digest in inventory(source).items():
        if inputs.setdefault('source/' + name, digest) != digest:
            raise ValueError('制作期间源文件已更改：' + name)
    result.update(source_layout=LAYOUT, inputs=inputs,
                  specification=relative(result.get('specification', str(source / 'game.json'))))
    if parent:
        result['base_sha256'] = parent
    dependency = level / 'dependency-graph.json'
    if dependency.is_file():
        graph = read_json(dependency)
        graph.update(source_layout=LAYOUT, external_and_tool_inputs=inputs)
        for step in graph['executions']:
            if 'inputs_added' in step:
                step['inputs_added'] = [relative(name) for name in step['inputs_added']]
        write_json(dependency, graph)
    files = inventory(level)
    files.pop('manifest.json', None)
    if report is not None:
        files.pop('production-report.json', None)
        write_json(level / 'production-report.json', {**result, 'files': files, 'artifacts': roles(files)})
        files['production-report.json'] = sha_file(level / 'production-report.json')
    result.update(files=files, artifacts=roles(files))
    write_json(level / 'manifest.json', result)
    return result

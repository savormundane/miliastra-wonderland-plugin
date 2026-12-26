"""Package only reproducible inputs and relocate machine-specific build receipts."""
from pathlib import Path
import re

from authoring_io import PLUGIN, read_json, sha_file, write_json

LAYOUT = 'miliastra-portable-directory/v1'


def storage_receipt(value):
    """A previous manifest can include unrelated filenames, notes and host paths."""
    from miliastra.storage_history import LEVEL, SPEC

    files = value.get('files', {}) if isinstance(value, dict) else {}
    if not isinstance(files, dict) or any(not isinstance(files.get(k), str) or
                                          not re.fullmatch('[0-9a-f]{64}', files[k]) for k in (LEVEL, SPEC)):
        raise ValueError('旧版清单缺少关卡或存档配置的校验值')
    transport = value.get('evidence', {}).get('mounts', {}).get('transport')
    if transport not in ('client', 'server'):
        raise ValueError('缺少存档传输方式，不能将此清单用作旧版依据')
    return {'schema': 2, 'kind': 'storage_baseline', 'files': {k: files[k] for k in (LEVEL, SPEC)},
            'evidence': {'mounts': {'transport': transport}}}


def rebase(stage, report):
    """Keep authored bytes intact. Rewrite only the producer's diagnostic JSON.

    Children refer to generated scratch directories that no longer exist. Use
    explicit host/build labels for those, not fictitious source locations.
    Regenerate inner artifact checksums before their parents.
    """
    def local(value):
        if not isinstance(value, str) or not Path(value).is_absolute():
            return value
        p = Path(value)
        if p.is_relative_to(PLUGIN):
            return 'portable/workspace/toolchain/' + p.relative_to(PLUGIN).as_posix()
        if p.is_relative_to(stage):
            return p.relative_to(stage).as_posix()
        for parent in p.parents:
            if parent.name == 'result' and parent.parent.name.startswith('qianxing-stage-'):
                return '@build/' + p.relative_to(parent).as_posix()
        return '@host/' + p.name

    def walk(value):
        if isinstance(value, dict):
            result = {local(k): walk(v) for k, v in value.items()}
            if len(result) != len(value):
                raise ValueError('便携报告中有不能区分的本机路径，已停止生成')
            return result
        if isinstance(value, list):
            return [walk(item) for item in value]
        return local(value)

    def order(name):
        return (name == 'dependency-graph.json', -name.count('/'),
                Path(name).name in ('manifest.json', 'production-report.json'), name)

    changed = {}
    for name in sorted(report['artifacts'], key=order):
        if name in ('manifest.json', 'production-report.json'):
            continue
        if report['artifacts'][name]['role'] not in ('evidence', 'intermediate') or not name.endswith('.json'):
            continue
        # Unstructured application logs and third-party models are not producer receipts.
        if {'logs', 'models'}.intersection(Path(name).parts):
            continue
        path = stage / name
        original = read_json(path)
        result = walk(original)
        if isinstance(result, dict):
            for key in ('files', 'files_sha256', 'final_artifacts'):
                table = result.get(key)
                if not isinstance(table, dict):
                    continue
                for item in table:
                    child = (Path(name).parent / item).as_posix()
                    if child in changed and table[item] == report['files'][child]:
                        table[item] = changed[child]
        if result != original:
            write_json(path, result)
            changed[name] = sha_file(path)
    return walk(report['evidence'])


def derived_inputs(job, files, configs, bindings, options):
    """Never copy a raw historical manifest or an absolute host reference."""
    derived = {source for source, (kind, _) in configs.items() if kind == 'storage_baseline'}
    derived.update(config for config, container, key, _ in bindings if Path(container[key]).is_absolute())
    if any(Path(path).is_absolute() for path in [*options.get('roots', {}).values(),
                                                *options.get('dependencies', [])]):
        derived.add(job)
    return {files[source] for source in derived}

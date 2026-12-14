"""Local kit discovery and explicit, source-preserving upgrades. Never execute a catalog's Lua."""
from collections import defaultdict
from copy import deepcopy
import json
import os
from pathlib import Path

from authoring_io import DiagnosticError, canonical, output_directory, require_fields, sha, sha_file, write_json
from miliastra.client.components import _definitions, compile_components, revise
from miliastra.client.regressions import resolve_regressions
from miliastra.client.starter_kits import expand
from miliastra.mcp.workspace import directory, linked


def _read(path, expected=None):
    path = Path(path)
    if linked(path) or not path.is_file():
        raise ValueError('请使用本地非链接的模板或组合文件。')
    raw = path.read_bytes()
    digest = sha(raw)
    if expected is not None and digest != expected:
        raise ValueError('模板文件与上次查看时的 SHA-256 不符，请重新比较。')
    value = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError('模板或组合文件需要 JSON 对象。')
    return value, digest


def _source(kit):
    game, receipt = expand({'kit': kit})
    game.setdefault('canvas', 'pc-16-9')
    game.setdefault('render_checks', [])
    _validate_source(game)
    return game, receipt


def _validate_source(game):
    from production_core import client_entry

    client_entry(game)
    spec = revise(None, game)
    _, resolved = compile_components(spec, game['lua'].encode('utf-8'))
    resolve_regressions(game['regressions'], resolved)


def _summary(path, value, digest):
    if 'recipes' in value:
        game, receipt = _source(value)
        spec = game['components']
        return {**receipt, 'kind': 'kit', 'description': value.get('description', ''),
                **_contracts(spec), 'defaults': spec['defaults'], 'links': game.get('wiring', {}).get('links', []),
                'instances': {name: inst['type'] for name, inst in spec['instances'].items()},
                'regressions': list(game['regressions']),
                'start_arguments': {'starter': 'kit', 'spec': str(path), 'sha256': digest}}
    require_fields(value, ('compositions', 'definitions'), ('compositions',))
    if not value['compositions']:
        raise ValueError('缺少可复用组合。')
    return {'kind': 'recipe', **_contracts(value), 'sha256': sha(canonical(value).encode())}


def _contracts(spec):
    library = _definitions(spec.get('definitions', {}), spec['compositions'])
    keys = sorted(spec['compositions'])
    return {'compositions': keys,
            'actions': {k: [p.get('label', name) for name, p in
                            library[k].get('interface', {}).get('actions', {}).items()] for k in keys},
            'members': {k: {n: m['type'] for n, m in library[k]['members'].items()} for k in keys},
            'parameters': {k: library[k]['parameters'] for k in keys}}


def discover(root, query=''):
    """Inspect only conventionally named JSON assets in an explicitly selected folder."""
    root = directory(root)
    if not isinstance(query, str):
        raise ValueError('请用文本检索组件库。')
    rows, problems = [], []
    versions = defaultdict(set)
    for here, children, files in os.walk(root, followlinks=False):
        children[:] = sorted(c for c in children if not c.startswith('.') and not linked(Path(here)/c))
        for name in sorted(files):
            if name not in ('kit.json', 'recipe.json') and not name.endswith(('.kit.json', '.recipe.json')):
                continue
            path = Path(here)/name
            if linked(path):
                continue
            relative = path.relative_to(root).as_posix()
            try:
                value, digest = _read(path)
                row = _summary(path, value, digest)
                row.update(path=relative, file_sha256=digest)
                if row['kind'] == 'kit':
                    versions['kit', row['type']].add(row['sha256'])
                groups = value['compositions'] if row['kind'] == 'recipe' else _selected_groups(value)
                definitions = {k: v for recipe in value.get('recipes', [value])
                               for k, v in recipe.get('definitions', {}).items()}
                for key, group in groups.items():
                    used = {m['type'] for m in group['members'].values()}
                    content = [group, {k: definitions[k] for k in used if k in definitions}]
                    versions['composition', key].add(sha(canonical(content).encode()))
                rows.append(row)
            except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError) as error:
                message = error.strerror if isinstance(error, OSError) else str(error)
                problems.append({'path': relative, 'message': (message or '无法读取')[:320]})
    conflicts = {key for key, hashes in versions.items() if len(hashes) > 1}
    for row in rows:
        keys = {('kit', row.get('type'))} | {('composition', k) for k in row['compositions']}
        row['conflicts'] = sorted({k for _, k in keys & conflicts})
    q = query.strip().casefold()
    matches = [row for row in rows if q in ' '.join(str(row.get(k, '')) for k in
               ('path', 'type', 'title', 'description', 'compositions', 'instances',
                'actions', 'members', 'parameters', 'regressions')).casefold()]
    return {'status': 'passed', 'scope': 'library', 'verification': 'metadata_only', 'assets': matches,
            'conflicts': sorted({k for _, k in conflicts}), 'problems': problems, 'total': len(rows), 'matched': len(matches)}


def _selected_groups(kit):
    selected = {inst['type'] for inst in kit['instances'].values()}
    return {key: group for recipe in kit['recipes'] for key, group in recipe['compositions'].items()
            if key in selected}


def write_catalog(report, out):
    """The offline view embeds portable metadata, not scripts or absolute workspace paths."""
    data = deepcopy(report)
    families = defaultdict(list)
    for row in data['assets']:
        if row['kind'] == 'kit' and row['type'] not in row['conflicts']:
            families[row['type'].split('@')[0]].append(row)
    for group in families.values():
        ordered = sorted(group, key=lambda row: int(row['type'].split('@')[1]))
        previous = None
        for row in ordered:
            if previous and previous['type'] != row['type']:
                diff = compare_kits(previous['start_arguments']['spec'], row['start_arguments']['spec'],
                                    before_sha256=previous['file_sha256'], other_sha256=row['file_sha256'])
                row['previous'] = previous['type']
                row['changes'] = diff['changes'] + diff['metadata_changes']
            previous = row
    for row in data['assets']:
        row.pop('start_arguments', None)
    page = Path(__file__).with_name('library.html').read_text(encoding='utf-8')
    with output_directory(out) as stage:
        write_json(stage/'index.json', data)
        (stage/'library.html').write_text(page.replace('__CATALOG__', canonical(data).replace('<', r'\u003c')),
                                         encoding='utf-8')
    return str(Path(out).resolve()/'library.html')


_ABSENT = object()


def _same(a, b):
    return a is b or a is not _ABSENT and b is not _ABSENT and canonical(a) == canonical(b)


def _changes(left, right, path=()):
    if _same(left, right):
        return
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(left.keys() | right.keys()):
            yield from _changes(left.get(key, _ABSENT), right.get(key, _ABSENT), (*path, key))
        return
    kind = 'added' if left is _ABSENT else 'removed' if right is _ABSENT else 'modified'
    row = {'path': list(path), 'change': kind}
    for label, item in (('before', left), ('after', right)):
        if item is _ABSENT:
            continue
        if 'lua' in path or isinstance(item, (dict, list)):
            row[label] = {'sha256': sha(canonical(item).encode())}
        else:
            row[label] = item
    yield row


def _merge(base, local, incoming, conflicts, path=()):
    # Sequences and scripts are atomic. Never splice code or reorder an author's input sequence.
    if _same(base, incoming) or _same(local, incoming):
        return local
    if _same(base, local):
        return incoming
    if isinstance(local, dict) and isinstance(incoming, dict) and (isinstance(base, dict) or base is _ABSENT):
        if base is _ABSENT:
            base = {}
        result = {}
        for k in sorted(base.keys() | local.keys() | incoming.keys()):
            value = _merge(base.get(k, _ABSENT), local.get(k, _ABSENT), incoming.get(k, _ABSENT), conflicts, (*path, k))
            if value is not _ABSENT:
                result[k] = value
        return result
    conflicts.append(list(path))
    return local


def _compare(before, other, before_sha256=None, other_sha256=None):
    old, old_file = _read(before, before_sha256)
    new, new_file = _read(other, other_sha256)
    if 'recipes' not in old or 'recipes' not in new:
        raise ValueError('版本对照需要两份完整的 Starter Kit。')
    base, origin = _source(old)
    incoming, target = _source(new)
    left, right = origin['type'].split('@'), target['type'].split('@')
    report = {'status': 'passed', 'scope': 'kit', 'before': origin, 'after': target,
              'before_sha256': old_file, 'other_sha256': new_file, 'verification': 'metadata_only',
              'upgradeable': left[0] == right[0] and int(left[1]) < int(right[1]),
              'changes': list(_changes(base, incoming)),
              'metadata_changes': list(_changes({k: old.get(k) for k in ('title', 'description', 'editor_checks')},
                                                {k: new.get(k) for k in ('title', 'description', 'editor_checks')}))}
    return report, base, incoming


def compare_kits(before, other, **checks):
    return _compare(before, other, **checks)[0]


def upgrade_project(job, before, other, *, out=None, destination=None, checksum=None,
                    expected_files=None, before_sha256=None, other_sha256=None):
    """Merge only from a known ancestor. A preview and application use the same file checks."""
    from production_core import inspect_client_project, start_project

    view = inspect_client_project(job, expected_files, checksum=checksum)
    report, base, incoming = _compare(before, other, before_sha256, other_sha256)
    if not report['upgradeable']:
        raise ValueError('请选择同一模板类型的更高版本。')
    if view.get('kit', {}).get('sha256') != report['before']['sha256']:
        raise ValueError('旧模板内容与工程的创建来源不符，不能推断哪些修改属于本工程。')
    local = view['game']
    base['id'] = incoming['id'] = local['id']
    conflicts = []
    merged = _merge(base, local, incoming, conflicts)
    if not conflicts:
        try:
            _validate_source(merged)
        except ValueError as exc:
            report['validation_error'] = str(exc)
    report.update(scope='upgrade', conflicts=conflicts, local_changes=list(_changes(base, local)),
                  proposed_changes=list(_changes(local, merged)), ready=not conflicts and 'validation_error' not in report)
    if report['ready']:
        report['start_arguments'] = {**view['revision_arguments'],
                                     'before': str(Path(before).resolve()), 'before_sha256': report['before_sha256'],
                                     'other': str(Path(other).resolve()), 'other_sha256': report['other_sha256']}
    if out is None:
        return report
    if conflicts:
        raise DiagnosticError('kit.upgrade_conflict', '同一位置同时有本地和模板修改。请先核对 ' +
                              '、'.join('/'.join(p) for p in conflicts), conflicts=conflicts)
    if not report['ready']:
        raise DiagnosticError('kit.upgrade_invalid', '保留本地修改后无法装配。' + report['validation_error'])
    if sha_file(before) != report['before_sha256'] or sha_file(other) != report['other_sha256']:
        raise ValueError('模板在比较期间发生变化。')
    # Revise the verified project so level and mount settings outside the kit survive.
    # Leave unchanged source bytes and local template names alone.
    revision = {key: deepcopy(value) for key, value in merged.items()
                if key not in ('lua', 'templates') or not _same(value, local[key])}
    result = start_project(**view['revision_arguments'], out=out, destination=destination,
                           game=revision, kit_origin=report['after'])
    result['upgrade'] = report
    return result

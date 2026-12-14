"""Select portable behavior, entry code and tests from a checked component project."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile

from authoring_io import (DiagnosticError, canonical, inventory, output_directory, read_json,
                          require_fields, sha, sha_file, write_json)
from miliastra.client.components import _names, composition_recipe
from miliastra.client.regressions import add_regressions, expectation_refs

_ENTRY = ('lua', 'templates', 'case', 'render_checks', 'canvas', 'wiring')
_CREATOR = Path(__file__).with_name('kit_creator.html')


def _cases(game, resolved):
    """Link unambiguous direct targets to their roles. Leave free-form expectations untouched."""
    owners = {target: [name, slot] for name, row in resolved.items() for slot, target in row['controls'].items()}
    cases = deepcopy(game.get('regressions', {}))
    for case in cases.values():
        for field, kind in (('events', 'click'), ('asserts', 'control')):
            for item in case[field]:
                if item.get('kind') != kind or item.keys() & {'binding', 'id'}:
                    continue
                key = 'name'
                if 'payload' in item:
                    payload = item['payload']
                    if kind != 'click' or 'name' in item or not isinstance(payload, dict) or set(payload) != {'name'}:
                        continue
                    key = 'payload'
                name = item.get('name') if key == 'name' else payload['name']
                if isinstance(name, str) and name in owners:
                    del item[key]
                    item['binding'] = owners[name]
    return cases


def _dependencies(spec, selected):
    kinds = {item['type'] for item in selected.values()}
    behaviors = {member['type'] for kind in kinds for member in spec['compositions'][kind]['members'].values()}
    return kinds, behaviors


def _draft(view, cases):
    game, rows = view['game'], view['instances']
    spec = game['components']
    groups = {name: item for name, item in spec['instances'].items() if 'members' in rows[name]}
    if not groups:
        raise ValueError('工程中没有可提取的组合实例。请先把需要复用的行为声明为组合。')
    kinds, behaviors = _dependencies(spec, groups)
    defaults = {k: v for k, v in spec.get('defaults', {}).items() if k in kinds | behaviors}
    selection = {
        'schema': 1, 'type': 'my-kit@1', 'title': '我的模板', 'id': 'NewProject',
        'expected_files': view['revision_arguments']['expected_files'],
        'instances': groups, 'defaults': defaults, 'entry': 'source',
        'regressions': [], 'editor_checks': view.get('kit', {}).get('editor_checks', []),
    }
    refs = {}
    for key, case in cases.items():
        links = {tuple(item['binding']) for item in case['events'] + case['asserts'] if 'binding' in item}
        parameters = {tuple(ref) for item in case['asserts'] if 'expected_from' in item
                      for ref in expectation_refs(item['expected_from'])}
        actions = {tuple(item['action']) for item in case['asserts'] if item.get('kind') == 'decision'}
        refs[key] = {'name': case.get('name') or key, 'asserts': len(case['asserts']), 'bindings': sorted(links),
                     'parameters': sorted(parameters), 'actions': sorted(actions)}
        if all(name.split('/')[0] in groups for name, slot in links | parameters | actions):
            selection['regressions'].append(key)
    return {'selection': selection, 'instances': {k: rows[k] for k in groups}, 'cases': refs,
            'origin': view.get('kit'), 'wiring': view['wiring'],
            'excluded': sorted(rows.keys() - groups.keys()), 'entry': {k: game[k] for k in _ENTRY if k in game}}


def _extract(view, cases, plan):
    game, rows = view['game'], view['instances']
    spec = game['components']
    selected = plan['instances']
    _names(selected, 'instances')
    if not selected:
        raise ValueError('请至少选择一个组合实例。')
    for name, item in selected.items():
        require_fields(item, ('type', 'controls', 'overrides', 'member_overrides'), ('type',))
        if name not in rows or 'members' not in rows[name] or item['type'] != rows[name]['type']:
            raise ValueError(f'当前工程没有匹配名称和版本的组合实例 {name}。')
    kinds, behaviors = _dependencies(spec, selected)
    defaults = plan.get('defaults', {})
    _names(defaults, 'defaults', versioned=True)
    if defaults.keys() - (kinds | behaviors | spec.get('defaults', {}).keys()):
        raise ValueError('模板默认值引用了所选组合及其成员以外的类型。')
    chosen = plan['regressions']
    if (not isinstance(chosen, list) or not all(isinstance(k, str) and k in cases for k in chosen)
            or len(set(chosen)) != len(chosen)):
        raise ValueError('regressions 请选择工程中已有的用例标识，每条只选一次。')
    extra = plan.get('additional_regressions', {})
    if 'additional_regressions' in plan:
        add_regressions(cases, extra)
    suite = {**{key: cases[key] for key in chosen}, **extra}
    # Never infer which parts of arbitrary Lua belong to an instance.
    entry = plan['entry']
    if entry == 'source':
        entry = {k: game[k] for k in _ENTRY if k in game}
        excluded = rows.keys() - selected.keys()
        unaccounted = sorted(excluded - set(view['wiring']['optional']))
        if unaccounted:
            raise DiagnosticError('kit.validation_failed',
                                  '原入口可能仍依赖已排除的实例 ' + '、'.join(unaccounted) +
                                  '。请换用已核对的入口，或在工程中将可安全移除的实例声明为可选。',
                                  excluded=unaccounted)
    else:
        require_fields(entry, _ENTRY, ('lua', 'templates', 'case'))
    kit = {
        'schema': 1, **{k: plan[k] for k in ('type', 'title', 'id', 'description', 'editor_checks') if k in plan},
        'recipes': [composition_recipe(spec, kind) for kind in sorted(kinds)],
        'instances': selected, 'defaults': {k: v for k, v in defaults.items() if k in kinds | behaviors},
        'regressions': suite, **entry,
    }
    return kit


def _validate(stage, kit, excluded):
    """Exercise the serialized file using the same empty-project and final-GIL paths as its consumer."""
    from production_core import ProductionError, produce, start_project

    with tempfile.TemporaryDirectory(prefix='kit-') as tmp:
        project, build = Path(tmp)/'source', Path(tmp)/'build'
        created = start_project('kit', project, game={'kit': read_json(stage/'kit.json')})
        try:
            report = produce(project/'job.json', build)
        except ProductionError as exc:
            hint = '请核对入口对已排除实例 ' + '、'.join(excluded) + ' 的引用。' if excluded else ''
            raise DiagnosticError('kit.validation_failed',
                                  '模板试制失败。' + hint + '请检查控件绑定和用例预期。' + str(exc)[:480],
                                  excluded=excluded, details=getattr(exc, 'diagnostics', [])) from exc
        checks = report['evidence']['regressions']
        if checks['artifact_scope'] != 'final_gil' or checks['artifact_sha256'] != sha_file(build/'level.gil'):
            raise ValueError('回归结果未绑定本次试制的最终关卡。')
        shutil.copyfile(build/'beyond/preview.png', stage/'preview.png')
        return {'status': 'passed', 'kit': created['kit'], 'kit_file_sha256': sha_file(stage/'kit.json'),
                'instances': sorted(kit['instances']), 'composition_types': sorted({i['type'] for i in kit['instances'].values()}),
                'wiring': report['evidence']['wiring'],
                'regressions': {k: v for k, v in checks.items() if k != 'report'},
                'editor': 'not_checked', 'host': 'not_checked'}


def project_kit(path, out, *, selection=None, checksum=None, destination=None):
    """Write a local chooser or materialize the selected version without copying the project directory."""
    from production_core import inspect_client_project

    path = Path(path)
    expected = None
    if selection is not None:
        required = ('schema', 'type', 'title', 'id', 'entry', 'instances', 'regressions', 'expected_files')
        require_fields(selection, (*required, 'description', 'defaults', 'additional_regressions', 'editor_checks'), required)
        if type(selection['schema']) is not int or selection['schema'] != 1 or not isinstance(selection['expected_files'], dict):
            raise ValueError('提取清单需要 schema 1 和原工程的完整文件校验值。')
        expected = selection['expected_files']
    view = inspect_client_project(path, expected, checksum=checksum)
    if not view.get('composition_types'):
        raise ValueError('请从含有可复用组合的客户端组件工程 job.json 提取模板。')
    cases = _cases(view['game'], view['instances'])
    directory = Path(destination or out).resolve()
    with output_directory(out) as stage:
        if selection is None:
            draft = _draft(view, cases)
            page = _CREATOR.read_text(encoding='utf-8').replace('__KIT_DRAFT__', canonical(draft).replace('<', r'\u003c'))
            (stage/'creator.html').write_text(page, encoding='utf-8')
            write_json(stage/'selection.json', draft['selection'])
            result = {'status': 'passed', 'creator': str(directory/'creator.html'),
                       'selection': draft['selection'], 'cases': draft['cases'], 'excluded': draft['excluded'],
                       'origin': draft['origin'], 'wiring': draft['wiring']}
        else:
            kit = _extract(view, cases, selection)
            (stage/'kit.json').write_text(json.dumps(kit, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
            result = _validate(stage, kit, sorted(view['instances'].keys() - kit['instances'].keys()))
            write_json(stage/'validation.json', result)
            result['start_arguments'] = {'starter': 'kit', 'spec': str(directory/'kit.json'),
                                         'sha256': result['kit_file_sha256']}
        for name, digest in view['revision_arguments']['expected_files'].items():
            if sha_file(path.parent/name) != digest:
                raise ValueError('提取期间工程有修改，请从当前版本重新选择。')
        result['files'] = inventory(stage)
    return result

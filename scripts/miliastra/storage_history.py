"""Read only release metadata and native declarations. Never read a player's save."""
from dataclasses import dataclass
import json
from pathlib import Path

from authoring_io import DiagnosticError, sha
from level_inventory import fields, vals
from miliastra.native.core import get, model
from miliastra.native.declarations import structure_record
from miliastra.storage import inspect_storage, native_sections, validate, wire_fields
from portable_trust import listed_path

LEVEL = 'level.gil'
SPEC = 'storage/storage.json'


@dataclass
class Release:
    data: bytes | None
    spec: dict | None
    transport: str | None = None

    def fingerprint(self):
        return sha(self.data) if self.data else None

    def check(self):
        """The descriptor cannot substitute for checking what ended up in the GIL."""
        if not self.data or not self.spec:
            return
        s = self.spec
        native = model(self.data)
        types = {'integer': 'Int', 'boolean': 'Bol', 'integer_list': 'L<Int>'}
        members = [(f['name'], types[f['type']], f['default']) for f in wire_fields(s)]
        actual = [item for item in native['structs'] if get(get(item, 1), 1, 0) == s['struct_id']]
        if actual != [structure_record(s['name'], s['struct_id'], members, saved=True)]:
            raise ValueError('存档声明与成品中的结构、字段或默认值不一致')
        template = [t for t in native['storage_templates'] if get(t, 1, 0) == s['template_id']]
        if template != vals(fields(native_sections(s)[0]), 1):
            raise ValueError('存档模板与成品中的槽位或启用状态不一致')
        graphs = [g for g in native['graphs'] if g['id'] == s['graph_id']]
        mounts = [m for m in native['mounts'] if m['graph_id'] == s['graph_id']]
        if (len(graphs) != 1 or graphs[0]['name'] != s['name'] or len(mounts) != 1
                or s.get('host_entity_id', mounts[0]['entity_id']) != mounts[0]['entity_id']):
            raise ValueError('无法唯一确认存档实际挂载的图或宿主')

    def layout(self):
        if not self.data:
            return None
        report = inspect_storage(self.data, layout_only=True)
        if report['status'] != 'passed':
            raise ValueError('成品没有完整的存档模板和结构')
        return {'templates': report['storage_templates'],
                'structures': [s for s in report['structures'] if s['kind'] == 2]}


def read_release(path, inputs=None):
    """A manifest may identify exactly two sibling paths, never arbitrary dependencies."""
    path = Path(path)
    if path.is_dir():
        path = path / 'manifest.json'

    def read(p):
        data = p.read_bytes()
        if inputs is not None:
            name, digest = str(p.resolve()), sha(data)
            if inputs.setdefault(name, digest) != digest:
                raise ValueError('读取旧版时文件发生了变化')
        return data

    data = read(path)
    if path.suffix.lower() == '.gil':
        return Release(data, None)
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError('需要旧版制作清单、关卡或存档描述')
    if 'fields' in value:
        return Release(None, validate(value))
    files = value.get('files', {})
    if not isinstance(files, dict) or not all(k in files for k in (SPEC, LEVEL)):
        raise ValueError('需要包含关卡和存档描述的原版制作清单')
    level, spec = (read(listed_path(path.parent, key)) for key in (LEVEL, SPEC))
    if sha(level) != files[LEVEL] or sha(spec) != files[SPEC]:
        raise ValueError('关卡或存档配置已变化，与所选版本清单不符')
    mode = value.get('evidence', {}).get('mounts', {}).get('transport')
    result = Release(level, validate(json.loads(spec)), mode)
    result.check()
    return result


def changed_fields(old, new):
    if not old or not new:
        return []
    changes = []

    def difference(key, a, b):
        if type(a) is not type(b) or a != b:
            changes.append({'field': key, 'previous': a, 'candidate': b})

    for key in ('schema', 'name', 'template_id', 'struct_id', 'graph_id', 'host_entity_id', 'slots', 'capacity_bytes'):
        difference(key, old.get(key), new.get(key))
    difference('dictionary', old.get('dictionary', []), new.get('dictionary', []))
    previous = old.get('record_version', 1)
    if previous != new.get('record_version', 1) and new.get('compatible_record_version') != previous:
        difference('record_version', previous, new.get('record_version', 1))
    left, right = old['fields'], new['fields']
    for i in range(max(len(left), len(right))):
        key = f'fields[{i + 1}]'
        a = left[i] if i < len(left) else None
        b = right[i] if i < len(right) else None
        if not a or not b or a['name'] != b['name']:
            difference(key, a and a['name'], b and b['name'])
        else:
            for field in ('type', 'default', 'max_items', 'confirm'):
                difference(f"{a['name']}.{field}", a.get(field), b.get(field))
    return changes


def compare(before, after):
    """A structural verdict is never a claim about host quota, publication or actual reentry."""
    before.check()
    after.check()
    prior, new = before.spec, after.spec
    changes = changed_fields(prior, new)
    if before.transport and after.transport and before.transport != after.transport:
        changes.append({'field': 'transport', 'previous': before.transport, 'candidate': after.transport})
    left, right = before.layout(), after.layout()
    if left and right and prior and new:
        # The record-version default alone can advance during an explicit upgrade.
        # Release.check already compared both versions with their real structures.
        for layout, profile in ((left, prior), (right, new)):
            for structure in layout['structures']:
                if structure['id'] == profile['struct_id']:
                    structure['fields'][0].pop('default_sha256', None)
    if left and right and left != right:
        for group in ('templates', 'structures'):
            if left[group] != right[group]:
                changes.append({'field': 'native.' + group, 'previous': left[group], 'candidate': right[group]})
    old_version = prior.get('record_version', 1) if prior else None
    if (prior and new and new.get('compatible_record_version', old_version) != old_version
            and not (new.get('record_version', 1) == old_version
                     and new['compatible_record_version'] == prior.get('compatible_record_version'))):
        changes.append({'field': 'compatible_record_version', 'previous': old_version,
                        'candidate': new['compatible_record_version']})
    new_version = new.get('record_version', 1) if new else None
    complete = bool(prior and new and before.data and after.data and before.transport and after.transport)
    return {
        'schema': 'miliastra-storage-comparison/v1',
        'status': 'failed' if changes else 'passed' if complete else 'not_checked',
        'scope': 'storage_layout', 'previous_sha256': before.fingerprint(), 'candidate_sha256': after.fingerprint(),
        'previous_version': old_version, 'candidate_version': new_version, 'changes': changes,
        'evidence': {'profiles': bool(prior and new), 'levels': bool(left and right),
                     'transport': bool(before.transport and after.transport)},
        'real_storage_reentry': 'not_checked', 'host_tested': False, 'editor_tested': False,
    }


def require_safe(previous, candidate):
    """Reject a false compatibility assertion before generating a writer."""
    claimed = (candidate.spec or {}).get('compatible_record_version')
    if previous is None:
        if claimed is not None:
            raise DiagnosticError('storage.previous_required', '没有提供旧版制作清单，不能自动升级旧存档。'
                                  '请先找回原版关卡和随版存档配置，再对照候选版本')
        return None
    report = compare(previous, candidate)
    if report['changes']:
        changed = report['changes'][0]
        if changed['candidate'] is None:
            reason = f"新版缺少 {changed['previous']!s}。"
        elif changed['field'].startswith('fields['):
            reason = f"原本保存 {changed['previous']!s} 的位置改为 {changed['candidate']!s}。"
        else:
            reason = f"{changed['field']} 有变化。"
        raise DiagnosticError('storage.layout_changed', '这次修改可能重置玩家进度，已保留原版。'
                              + reason + '请保留原来的存档布局，另行评估迁移。',
                              details=report, phase='storage')
    if not previous.spec or not previous.data or previous.transport not in ('client', 'server'):
        raise DiagnosticError('storage.baseline_incomplete', '旧版依据不足或版本不匹配。'
                              '需要同时包含关卡和原存档配置的对应版本制作清单', details=report)
    return report

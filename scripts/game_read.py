"""Read any existing level back into a game description, so it can be changed the same way as a generated one.

The editor (or another tool) made the level; this module lists what a game description can name in it:
the elements, the placed objects with their transforms, and the player variables. Node graphs are
written as Graph Code beside it. Everything else (signals, interface, other variables) is summarised for
reading and stays untouched when the changes are written back with `game update`. The output directory has the same
layout as a `produce` run of a game description, so `game update --from` accepts it.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

from authoring_io import output_directory, read_json, sha, sha_file, write_json

PLAYER_MODEL, CHARACTER_MODEL = 1000000, 1000001
LEVEL_ENTITY = 1094713345
VARIABLE_TYPES = {3: 'integer', 4: 'boolean', 5: 'float', 6: 'string'}


def _round(values: list[float]) -> list[float]:
    return [round(v, 4) + 0.0 for v in values]


def _keys() -> Any:
    taken: Counter[str] = Counter()

    def make(name: str, fallback: str) -> str:
        base = re.sub(r'[\s:]+', '_', name.strip())[:56] or fallback
        taken[base] += 1
        return base if taken[base] == 1 else f'{base}-{taken[base]}'
    return make


def contents(raw: bytes) -> dict[str, Any]:
    """What a description can name in the level, and a summary of the rest."""
    from level_inventory import container, fields, unique, vals
    from miliastra.native.core import get
    from miliastra.native.scene import spatial_objects, typed_record
    from miliastra.native.scene_edits import read_object_look
    from miliastra.native.variables import read as read_variables, scalar_default, scalar_payload

    header, root = container(raw)
    if header[1:4] != (1, 806, 2):
        raise ValueError('只能读回关卡文件（.gil）')
    builtin: dict[str, int] = {}
    traits: dict[int, dict[str, bool]] = {}
    for record in vals(fields(unique(root, 4, default=b'')), 1):
        model = get(record, 2, 0)
        # What a behaviour needs on an element: a graph component (dynamic object) and at most one trigger.
        traits[get(record, 1, 0)] = {'static': bool(get(record, 9, 0, 0)) or typed_record(record, 7, 3) is None,
                                     'trigger': typed_record(record, 8, 5) is not None}
        if model == PLAYER_MODEL:
            builtin.setdefault('template:player', get(record, 1, 0))
        elif model == CHARACTER_MODEL:
            builtin.setdefault('template:character', get(record, 1, 0))
    if 'template:player' not in builtin:
        raise ValueError('关卡里没有找到玩家模板，无法读回')
    entity_ids = {get(r, 1, 0) for r in vals(fields(unique(root, 5, default=b'')), 1)}
    if LEVEL_ENTITY in entity_ids:
        builtin['entity:level'] = LEVEL_ENTITY

    unresolved: list[dict[str, Any]] = []
    spatial = spatial_objects(header, root, unresolved)
    skip = set(builtin.values())
    key = _keys()  # elements and objects are named separately (template: and entity: keys)
    elements, element_key = [], {}
    for (kind, ident), row in sorted(spatial.items(), key=lambda item: item[0][1]):
        if kind != 'template' or ident in skip:
            continue
        element_key[ident] = key(row['name'] or f'元件{ident}', f'元件{ident}')
        element = {'key': element_key[ident], 'name': row['name'] or element_key[ident], 'id': ident}
        trait = traits.get(ident, {'static': True, 'trigger': False})
        if trait['static']:
            element['static'] = True
        elif trait['trigger']:
            element['trigger'] = True
        elements.append(element)
    objects = []
    placed_records = {get(row, 1, 0): row for row in vals(fields(unique(root, 5, default=b'')), 1)}
    key = _keys()
    for (kind, ident), row in sorted(spatial.items(), key=lambda item: item[0][1]):
        if kind != 'entity' or ident in skip:
            continue
        transform = row['transform']
        obj = {'key': key(row['name'] or f'物件{ident}', f'物件{ident}'), 'name': row['name'] or f'物件{ident}', 'id': ident}
        if row['template']['scope'] == 'project':
            if row['template']['id'] not in element_key:
                continue
            obj['element'] = element_key[row['template']['id']]
        else:
            obj['official'] = row['template']['id']
        obj.update(position_m=_round(transform['position_m']), rotation_deg=_round(transform['rotation_deg']),
                   scale=_round(transform['scale']))
        if not row.get('transform_editable'):
            obj['locked'] = True
        obj.update(read_object_look(placed_records[ident], 6))
        objects.append(obj)

    variables, other_variables = [], []
    player = builtin['template:player']
    for record in read_variables(root)['records']:
        if (record['section'], record['entity_id']) != (4, player):
            continue
        kind = VARIABLE_TYPES.get(record['type_id'])
        try:
            default = scalar_default(scalar_payload(record), record['type_id']) if kind else None
        except ValueError:
            kind = None
        if kind is None:
            other_variables.append(record['name'])
        else:
            variables.append({'name': record['name'], 'type': kind, 'default': default})

    from level_inventory import inspect_file
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'level.gil'
        path.write_bytes(raw)
        inventory = inspect_file(path)
    names = {**dict(element_key), **{o['id']: o['key'] for o in objects},
             player: '玩家模板', builtin.get('template:character', -1): '角色模板', LEVEL_ENTITY: '关卡实体'}
    graph_names = {g['id']: g['name'] for g in inventory['graphs']}
    mounted: dict[str, set[str]] = {}
    from level_inventory import entity_graph_ids

    template_mounts = [{'entity_id': get(r, 1, 0), 'graph_id': g} for r in vals(fields(unique(root, 4, default=b'')), 1)
                       for g in entity_graph_ids(r, 4) if g is not None]
    for m in template_mounts + inventory['mounts']:
        mounted.setdefault(graph_names.get(m['graph_id'], str(m['graph_id'])), set()).add(
            names.get(m['entity_id'], '内置对象'))
    return {
        'builtin': builtin, 'elements': elements, 'objects': objects, 'variables': variables,
        'summary': {
            'graphs': [{'name': g['name'], 'mounted_on': sorted(mounted.get(g['name'], []))} for g in inventory['graphs']],
            'signals': list(inventory.get('signals', [])),
            'scripts': inventory.get('script_entries', 0),
            'other_player_variables': other_variables,
            'unread_objects': len([u for u in unresolved if u.get('section') == 5]),
        },
    }


def signal_resources(raw: bytes, dest: Path) -> int:
    """Write the level's signal definitions as graph resources, so later graph builds keep their nodes as they are."""
    import hashlib

    from level_inventory import container, fields, unique, vals
    from protocol_types import TYPES

    names = {code: chinese for chinese, code, _ in TYPES.values()}
    _, root = container(raw)
    rows = []
    for section in vals(root, 10):
        for meta in vals(fields(section), 5):
            for signal in vals(fields(meta), 3):
                sf = fields(signal)
                name = unique(sf, 3, default=b'').decode('utf-8')
                params = []
                for param in vals(sf, 4):
                    pf = fields(param)
                    kind = names.get(unique(pf, 2, 0))
                    if not name or kind is None:
                        return 0  # a type this reader does not know: leave graph builds to their defaults
                    params.append({'name': unique(pf, 1, default=b'').decode('utf-8'), 'parameter_type': kind})
                rows.append({'signal_name': name, 'parameters': params})
    if not rows:
        return 0
    folder = dest / '管理配置' / '信号'
    folder.mkdir(parents=True)
    for payload in rows:
        sid = 'ugc_' + hashlib.sha256(payload['signal_name'].encode()).hexdigest()[:24]
        (folder / f'{sid}.py').write_text(f'SIGNAL_ID = {sid!r}\nSIGNAL_PAYLOAD = {payload!r}\n', encoding='utf-8')
    return len(rows)


def _readme(name: str, found: dict[str, Any], graphs: list[dict[str, Any]]) -> str:
    s = found['summary']
    lines = [f'# 读回的关卡：{name}', '',
             '`source/game.json` 是这个关卡的游戏描述。`existing` 里列着关卡里已有的元件、物件和节点图名，'
             '`players.variables` 是玩家模板上已有的变量。改完后用 `game update` 写回关卡：', '',
             '```text', 'python scripts/qianxing.py game update source/game.json --from 本目录 --out 新目录', '```', '',
             '可以直接改的：已有物件的位置、朝向和缩放（标了 locked 的除外），玩家变量的默认值。'
             '可以新加的：scene 里的新物件、已有元件的新摆放、新的玩家变量、挂在已有元件上的触发区和规则（behaviors 写 element）、'
             '关卡逻辑。已有的节点图在 `source/graphs/` 里，每张一个 .py，直接改代码就行，没改到的节点原样保留；文件开头几行不要动。'
             '标了 static 的元件不能挂行为；标了 trigger 的元件已有触发区，规则直接用它，behaviors 里不写 trigger。'
             '删除已有内容请在编辑器里做。', '',
             '关卡里还有这些内容，写回时除了改过的节点图都原样保留：', '']
    if s['graphs']:
        lines.append(f"- 节点图 {len(s['graphs'])} 张：" + '；'.join(
            g['name'] + (f"（挂在 {'、'.join(g['mounted_on'])}）" if g['mounted_on'] else '') for g in s['graphs']))
    composites = [g['name'] for g in graphs if g.get('composite')]
    if composites:
        lines.append(f"- 复合节点 {len(composites)} 个：" + '、'.join(composites))
    if unread := [g['name'] for g in graphs if 'unread' in g]:
        lines.append('- 还读不成代码的节点图：' + '、'.join(unread))
    if s['signals']:
        lines.append(f"- 信号 {len(s['signals'])} 个：" + '、'.join(s['signals']))
    if s['scripts']:
        lines.append(f"- 客户端脚本 {s['scripts']} 个")
    if s['other_player_variables']:
        lines.append('- 列表、字典等类型的玩家变量：' + '、'.join(s['other_player_variables']))
    if s['unread_objects']:
        lines.append(f"- 读不出位置的物件 {s['unread_objects']} 个（多为玩家槽位等内置对象）")
    if lines[-1].endswith('：'):
        lines.append('- 没有')
    return '\n'.join(lines) + '\n'


def read(level: str | Path, out: str | Path, *, name: str | None = None) -> dict[str, Any]:
    """Write OUT/source/game.json, the node graphs as code, and OUT/level (the level and its key bindings)."""
    from game_build import SCHEMA, expand, keep_baseline
    from miliastra.native.bindings import Bindings, bindings_for_gil
    from miliastra.native.core import model
    from miliastra.native.graph_file import write_all

    level = Path(level).resolve()
    out = Path(out).absolute()
    if out.exists():
        raise ValueError('输出目录已存在，请指定新目录：' + str(out))
    raw = level.read_bytes()
    found = contents(raw)
    title = name or level.stem
    game: dict[str, Any] = {
        'schema': SCHEMA, 'name': title, 'scene': {'objects': []},
        'existing': {
            'elements': [{k: v for k, v in e.items() if k != 'id'} for e in found['elements']],
            'objects': [{k: v for k, v in o.items() if k != 'id'} for o in found['objects']],
            'graphs': [],
        },
    }
    if found['variables']:
        game['players'] = {'variables': found['variables']}
    bindings = Bindings(found['builtin'])
    for e in found['elements']:
        bindings.add('template', e['key'], e['id'])
    for o in found['objects']:
        bindings.add('entity', o['key'], o['id'])

    with output_directory(out) as staging:
        graphs = write_all(model(raw), staging / 'graphs')
        game['existing']['graphs'] = [{'name': g['name'], **({'composite': True} if g.get('composite') else {}),
                                       **({'source': 'graphs/' + g['file']} if 'file' in g else {})} for g in graphs]
        (staging / 'game.json').write_text(json.dumps(game, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        expand(staging / 'game.json', staging / 'source')
        (staging / 'game.json').unlink()
        shutil.rmtree(staging / 'graphs', ignore_errors=True)
        level_dir = staging / 'level'
        level_dir.mkdir()
        (level_dir / 'level.gil').write_bytes(raw)
        keep_baseline(staging / 'source', level_dir)
        write_json(level_dir / 'bindings.json', bindings_for_gil(raw, bindings))
        signal_resources(raw, level_dir / 'protocol-graph-resources')
        (staging / 'README.md').write_text(_readme(title, found, graphs), encoding='utf-8', newline='\n')
        unread = [{'name': g['name'], 'reason': g['unread']} for g in graphs if 'unread' in g]
        report = {'schema': 1, 'kind': 'miliastra-game-read', 'status': 'passed', 'level': str(level),
                  'level_sha256': sha(raw), 'elements': len(found['elements']), 'objects': len(found['objects']),
                  'locked_objects': sum(1 for o in found['objects'] if o.get('locked')),
                  'player_variables': len(found['variables']), 'graphs_as_code': len(graphs) - len(unread), 'graphs_unread': unread,
                  'kept_unchanged': found['summary'],
                  'description': 'source/game.json', 'output_directory': str(out)}
        write_json(level_dir / 'read-report.json', report)
        from game_delivery import seal
        report['version'] = seal(staging, kind=report['kind'])['version']
        if sha_file(level) != report['level_sha256']:
            raise ValueError('读回期间原关卡已更改，请重新读回当前版本')
    return report


READ_SCHEMA = 'miliastra-game-read/v1'


def is_read(value: Any) -> bool:
    return isinstance(value, dict) and value.get('schema') == READ_SCHEMA


def from_job(path: str | Path, out: str | Path) -> dict[str, Any]:
    """A small job file names the level to read back, and optionally the name to give it."""
    from authoring_io import resolve

    path = Path(path).resolve()
    job = read_json(path)
    unknown, missing = set(job) - {'schema', 'level', 'name'}, {'level'} - set(job)
    if unknown or missing:
        raise ValueError('读回任务写 level（关卡 GIL），可选 name（关卡名）')
    return read(resolve(path.parent, job['level']), out, name=job.get('name'))

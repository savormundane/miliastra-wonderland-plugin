#!/usr/bin/env python3
"""Read a saved Miliastra scene inside Blender without importing its add-on.

Run Blender with --factory-startup --background --disable-autoexec and use
--python-exit-code 1.  The saved scene text is only a snapshot: transforms,
identity, and parent links are checked against the live Blender objects.
Color and other typed add-on properties come from the saved snapshot. Display
mesh edits and Outliner renames are Blender-only. Opt in to use the snapshot.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


GIL_AXIS_SWAP = Matrix(((1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def entity_local_matrix(entity):
    p, r, s = entity['position'], entity['rotation'], entity['scale']
    matrix = (Matrix.Translation(Vector((p['x'], p['y'], p['z'])))
              @ Matrix.Rotation(math.radians(r['y']), 4, 'Y')
              @ Matrix.Rotation(math.radians(r['x']), 4, 'X')
              @ Matrix.Rotation(math.radians(r['z']), 4, 'Z')
              @ Matrix.Diagonal(Vector((s['x'], s['y'], s['z'], 1))))
    return GIL_AXIS_SWAP @ matrix @ GIL_AXIS_SWAP


def matrix_error(a, b):
    return max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))


SPECIAL_ROOT_FIELDS = {
    'environment_root': 'environments',
    'light_root': 'lights',
    'terrain_root': 'terrains',
}


def objects_missing_export_roles(scene, ignored):
    unmarked = []
    untracked = []
    root_roles = ('entity_root', *SPECIAL_ROOT_FIELDS)
    roots = {obj for obj in scene.objects if obj.get('gil_roundtrip_role') in root_roles}
    for obj in scene.objects:
        if obj in roots:
            continue
        mesh_child = obj.get('gil_roundtrip_role') == 'mesh_child'
        if mesh_child or obj.get('miliastra_display_helper'):
            ancestor = obj.parent
            while ancestor is not None and ancestor.get('gil_roundtrip_role') not in root_roles:
                ancestor = ancestor.parent
            if ancestor in roots:
                if not mesh_child or str(obj.get('gil_entity_id')) == str(ancestor.get('gil_entity_id')):
                    continue
        if obj.get('gil_entity_id') is not None:
            unmarked.append(obj.name)
        elif obj.type not in ('CAMERA', 'LIGHT') and obj.name not in ignored:
            untracked.append(obj.name)
    return unmarked, untracked


def mismatched_special_roots(scene, document):
    differences = []
    for role, field in SPECIAL_ROOT_FIELDS.items():
        expected = [str(entity['entity_id']) for entity in document.get(field, [])]
        actual = [str(obj.get('gil_entity_id')) for obj in scene.objects if obj.get('gil_roundtrip_role') == role]
        if len(expected) != len(set(expected)) or sorted(expected) != sorted(actual):
            differences.append(field)
    return differences


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--allow-unverified-appearance', action='store_true')
    parser.add_argument('--sync-transforms', action='store_true',
                        help='Read changed Blender object transforms into the exported snapshot')
    parser.add_argument('--ignore-object', action='append', default=[],
                        help='Explicitly omit a named Blender-only reference object; repeat as needed')
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from output_paths import validate_outputs
    validate_outputs([bpy.data.filepath], [(args.out, ('.request', '.json'))])
    if any(name == 'miliastra_ugc' or name.startswith('miliastra_ugc.') for name in sys.modules):
        raise RuntimeError('miliastra_ugc was loaded; restart with --factory-startup --disable-autoexec')
    scene = bpy.context.scene
    text_name = scene.get('miliastra_ugc_scene_text_name')
    if not isinstance(text_name, str) or text_name not in bpy.data.texts:
        raise ValueError('Current scene has no resolvable embedded Miliastra scene text')
    document = json.loads(bpy.data.texts[text_name].as_string())
    if not isinstance(document, dict) or not isinstance(document.get('entities'), list):
        raise ValueError('Embedded scene text lacks an entities list')
    entities = document['entities']
    by_id = {str(e['entity_id']): e for e in entities}
    if len(by_id) != len(entities):
        raise ValueError('Duplicate entity IDs in embedded scene text')

    objects = [o for o in scene.objects if o.get('gil_roundtrip_role') == 'entity_root']
    obj_by_id = {}
    for obj in objects:
        ident = obj.get('gil_entity_id')
        if ident is None or str(ident) in obj_by_id:
            raise ValueError(f'Missing or duplicate Blender entity ID on {obj.name!r}')
        obj_by_id[str(ident)] = obj
    if set(by_id) != set(obj_by_id):
        missing = sorted(set(by_id) - set(obj_by_id))[:8]
        added = sorted(set(obj_by_id) - set(by_id))[:8]
        raise ValueError(f'Embedded and Blender entity IDs differ: missing={missing}, added={added}')
    mismatched_roots = mismatched_special_roots(scene, document)
    if mismatched_roots:
        raise ValueError(f"{', '.join(mismatched_roots)} root IDs differ between Blender and the embedded scene")
    ignored = set(args.ignore_object)
    unmarked, untracked = objects_missing_export_roles(scene, ignored)
    if unmarked:
        raise ValueError(f'Unsynchronized objects have entity IDs but lack root role: {unmarked[:8]}')
    if untracked:
        raise ValueError(f'Untracked scene objects would be omitted: {untracked[:8]}')
    if ignored - {o.name for o in scene.objects}:
        raise ValueError(f'Ignored objects not found in scene: {sorted(ignored - {o.name for o in scene.objects})}')

    maximum_error = 0.0
    synchronized = 0
    for ident, obj in obj_by_id.items():
        entity = by_id[ident]
        parent_id = entity.get('gia_parent_id')
        expected_parent = obj_by_id.get(str(parent_id)) if parent_id is not None else None
        if (parent_id is not None and expected_parent is None) or obj.parent != expected_parent:
            raise ValueError(f'Actual parent differs for {obj.name!r}: {obj.parent} (expected entity ID {parent_id!r})')
        metadata = (
            ('prefab', str(obj.get('gil_prefab_id')), str(entity.get('prefab_id'))),
            ('name', obj.get('gil_entity_name'), entity.get('name')),
            ('parent property', str(obj.get('gia_parent_id')), str(parent_id)),
        )
        for label, actual, expected in metadata:
            if actual != expected:
                raise ValueError(f'{label} differs for {obj.name!r}: {actual!r} != {expected!r}')
        expected = entity_local_matrix(entity)
        error = matrix_error(expected, obj.matrix_local)
        maximum_error = max(error, maximum_error)
        if error > 0.0001:
            if not args.sync_transforms:
                raise ValueError(f'Unsynchronized Blender transform for {obj.name!r}: {error:.8g}')
            game_matrix = GIL_AXIS_SWAP @ obj.matrix_local @ GIL_AXIS_SWAP
            location, quaternion, scale = game_matrix.decompose()
            if min(scale) <= 0:
                raise ValueError(f'Non-positive scale cannot be represented: {obj.name!r}')
            angles = quaternion.to_euler('ZXY')
            rebuilt = (Matrix.Translation(location) @ angles.to_matrix().to_4x4()
                       @ Matrix.Diagonal(Vector((scale.x, scale.y, scale.z, 1))))
            residual = matrix_error(game_matrix, rebuilt)
            if residual > 0.0001:
                raise ValueError(f'Transform includes unsupported shear: {obj.name!r}, error={residual:.8g}')
            entity['position'] = dict(zip('xyz', location))
            entity['rotation'] = dict(zip('xyz', (math.degrees(v) for v in angles)))
            entity['scale'] = dict(zip('xyz', scale))
            synchronized += 1

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from preview_identity import check_preview
    preview = check_preview(objects)
    if preview["issue_count"]:
        raise ValueError(f"Unsynchronized Blender display data: {preview['issues'][:8]}")
    if not args.allow_unverified_appearance:
        raise RuntimeError('Cannot establish whether typed appearance fields were synchronized; '
                           'rerun with --allow-unverified-appearance to use the embedded snapshot')
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.exists():
        raise FileExistsError(f'Output already exists: {args.out}')
    args.out.write_text(json.dumps(document, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    summary = {'entities': len(entities), 'maximum_matrix_error': maximum_error, 'preview': preview,
               'plugin_loaded': False, 'output': str(args.out), 'ignored_objects': sorted(ignored),
               'synchronized_transforms': synchronized,
               'warning': 'Native appearance and environment use the embedded snapshot. '
                          'Blender display-mesh edits and object renames in the Outliner do not export.'}
    print('OFFLINE_EXTRACT ' + json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()

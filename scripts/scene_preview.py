"""Draw a scene draft or compare calibrated GIL world placements."""

import math
from pathlib import Path

from authoring_io import finish, output_directory, schema, write_json
from miliastra.native.scene import TRS, vector
from miliastra.native.scene_edits import WHITEBOX
from project_index import build_scene


def scene_rows(path):
    from miliastra.native.world import read_world

    data = path.read_bytes()
    report = build_scene(data)
    if report['artifacts']['level']['format'] != 'gil':
        raise ValueError('Scene layout preview requires a GIL')
    places = {('entity', obj['id']): obj['spatial'] for obj in report['objects']
              if obj['kind'] == 'entity' and obj.get('spatial')}
    world = read_world(data, places)
    rows = {}
    for obj in report['objects']:
        if obj['kind'] != 'entity':
            continue
        key = obj['key']
        if key in rows:
            raise ValueError('Ambiguous scene entity: ' + key)
        row = rows[key] = {name: obj[name] for name in ('id', 'key', 'name')}
        spatial = obj.get('spatial')
        if not spatial or spatial['transform']['space'] != 'world':
            row['transform'] = None
            continue
        transform = row['transform'] = spatial['transform']
        row['model'] = spatial['model']
        row['template'] = spatial['template']
        if obj['id'] in world:
            row['appearance'] = world[obj['id']]
        rx, ry, rz = transform['rotation_deg']
        if spatial['model']['id'] in WHITEBOX and min(transform['scale']) > 0 and rx % 360 == rz % 360 == 0:
            x, y, z = transform['scale']
            theta = math.radians(ry % 360)
            s, c = abs(math.sin(theta)), abs(math.cos(theta))
            row['outline_m'] = [c * x + s * z, y, s * x + c * z]
            row['outline_source'] = 'unit_whitebox_proxy'
    return rows, report


def coverage(rows, report):
    positioned = sum(bool(row['transform']) for row in rows.values())
    outlines = sum('outline_m' in row for row in rows.values())
    return {'scene_index': report['checks']['scene_index']['status'],
            'spatial_coverage': (report['checks']['spatial_coverage']['status']
                                 if positioned == len(rows) else 'not_checked'),
            'indexed_entities': len(rows), 'positioned_entities': positioned,
            'without_world_position': len(rows) - positioned,
            'whitebox_outlines': outlines, 'position_markers_only': positioned - outlines,
            'unresolved_records': len(report['unresolved']), 'issues': len(report['issues']),
            'complete_reference_index': report['complete_reference_index']}


def render(path, axes, current, previous, changes, *, draft=False):
    from PIL import Image, ImageDraw

    points = [r for r in (*current.values(), *previous.values()) if r['transform']]
    size = (1100, 760)
    image = Image.new('RGB', size, '#151B25')
    draw = ImageDraw.Draw(image)
    margin = 76
    low = [min(r['transform']['position_m'][axis] - r.get('outline_m', (0, 0, 0))[axis] / 2
               for r in points) for axis in axes]
    high = [max(r['transform']['position_m'][axis] + r.get('outline_m', (0, 0, 0))[axis] / 2
                for r in points) for axis in axes]
    scale = min((size[i] - 2 * margin) / max(1, high[i] - low[i]) for i in (0, 1))
    middle = [(lo + hi) / 2 for lo, hi in zip(low, high)]

    def point(row):
        xyz = row['transform']['position_m']
        return (size[0] / 2 + (xyz[axes[0]] - middle[0]) * scale,
                size[1] / 2 - (xyz[axes[1]] - middle[1]) * scale)

    focused = {key: kinds for key, kinds in changes.items() if 'unresolved' not in kinds}
    for key in sorted(focused.keys() & current.keys() & previous.keys()):
        if 'moved' in focused[key]:
            draw.line((point(previous[key]), point(current[key])), fill='#D0A862', width=2)
    for old, rows in ((True, previous), (False, current)):
        for key, row in sorted(rows.items()):
            if not row['transform'] or old and key not in focused:
                continue
            x, y = point(row)
            kinds = focused.get(key, ())
            colour = ('#E58291' if 'removed' in kinds else '#728096') if old else (
                '#71DABB' if 'added' in kinds else '#FFC971' if kinds else '#93C3EF')
            if 'outline_m' in row:
                w, h = (max(2, row['outline_m'][axis] * scale / 2) for axis in axes)
                draw.rectangle((x-w, y-h, x+w, y+h), outline=colour, width=2)
            if row.get('pivot'):
                colour = '#FFC971'
                draw.line((x-6, y, x+6, y), fill=colour, width=2)
                draw.line((x, y-6, x, y+6), fill=colour, width=2)
            draw.ellipse((x-2, y-2, x+2, y+2), fill=colour)
            if (not old and (kinds or len(current) <= 24 or row.get('pivot')) or 'removed' in kinds):
                draw.text((x+5, y-5), row['key'] if draft else str(row['id']), fill=colour)
    view = 'Top | X right, Z up' if axes[1] == 2 else 'Side | X right, Y up'
    draw.text((24, 20), f'{view} | {scale:.4g} px per metre', fill='white')
    legend = ('Outline: whitebox bounds proxy   Dot: draft origin   Cross: pivot' if draft
              else 'Outline: scaled unit whitebox proxy   Dot: indexed native origin')
    draw.text((24, 42), legend, fill='#B9CADF')
    if previous:
        draw.text((24, size[1]-29), 'Green: added   Amber: changed   Rose: removed   Grey: previous', fill='#B9CADF')
    image.save(path)
    return {'min_m': low, 'max_m': high, 'pixels_per_metre': scale, 'axes': ['XYZ'[i] for i in axes],
            'image_size_px': list(size)}


def whitebox_draft(groups):
    if not isinstance(groups, list) or not groups:
        raise ValueError('Whitebox draft requires a nonempty groups list')
    rows, results = {}, {}
    for group in groups:
        schema(group, ('key', 'pivot_relative', 'parts'), ('key', 'pivot_relative', 'parts'))
        key = group['key']
        if not isinstance(key, str) or not key.strip() or key in results:
            raise ValueError('Whitebox group keys must be unique nonempty strings')
        relative = vector(group['pivot_relative'], 'Bounds-relative pivot')
        if any(value < 0 or value > 1 for value in relative):
            raise ValueError('Bounds-relative pivot must be within [0, 1] on each axis')
        if not isinstance(group['parts'], list) or not group['parts']:
            raise ValueError('Whitebox group requires at least one part: ' + key)
        parts = {}
        for part in group['parts']:
            schema(part, ('name', 'shape_id', 'position_m', 'scale'),
                   ('name', 'shape_id', 'position_m', 'scale'))
            name, shape = part['name'], part['shape_id']
            if not isinstance(name, str) or not name.strip() or name in parts:
                raise ValueError('Whitebox part names must be unique nonempty strings in ' + key)
            if type(shape) is not int or shape not in WHITEBOX:
                raise ValueError('Unsupported whitebox shape: ' + repr(shape))
            position = vector(part['position_m'], 'Whitebox world position')
            scale = vector(part['scale'], 'Whitebox size', positive=True)
            parts[name] = {**part, 'position_m': position, 'scale': scale}
            rows[(key, name)] = {'key': key + '/' + name, 'name': name, 'shape_id': shape,
                                 'transform': {'position_m': position}, 'outline_m': scale}
        lo = [min(part['position_m'][i] - part['scale'][i] / 2 for part in parts.values()) for i in range(3)]
        hi = [max(part['position_m'][i] + part['scale'][i] / 2 for part in parts.values()) for i in range(3)]
        if any(a >= b for a, b in zip(lo, hi)):
            raise ValueError('Cannot represent whitebox bounds for ' + key)
        pivot = [a + (b - a) * fraction for a, b, fraction in zip(lo, hi, relative)]
        projected = []
        for part in parts.values():
            world = part['position_m']
            local = [component - axis for component, axis in zip(world, pivot)]
            projected.append({**part, 'position_m': local, 'world_position_m': world})
        rows[(key, '')] = {'key': key, 'name': key, 'pivot': True, 'transform': {'position_m': pivot}}
        results[key] = {'key': key, 'pivot_relative': relative, 'pivot_position_m': pivot,
                        'bounds_m': {'min': lo, 'max': hi}, 'parts': projected}
    return rows, list(results.values())


def preview_draft(path, out):
    from scene_authoring import scene_elements, scene_spec, static_layout

    spec, inputs = scene_spec(path, allow_whitebox=True)
    rows = {}
    whitebox = spec.get('kind') == 'whitebox-pivot'
    if whitebox:
        rows, groups = whitebox_draft(spec['groups'])
        details = {'scope': 'axis_aligned_whitebox_pivot_geometry', 'pivot_groups': groups}
    else:
        elements, instances = scene_elements(path, spec, inputs, draft=True), {}
        layout, models = static_layout(path, spec, inputs, draft=True, elements=elements, instances=instances)
        spec.pop('_coplanar_fixed', None)
        pending = []
        for key, obj in layout:
            selection = models[obj['template_id']]['selection']
            rows[key] = {'key': key, 'name': obj['name'], 'template_id': obj['template_id'],
                         'selection': selection, 'transform': {field: obj[field] for field in TRS}}
            if selection != 'native_verified':
                pending.append(key)
        details = {'scope': 'proposed_static_world_positions', 'pending_native_evidence': pending}
        if instances:
            details.update(scope='proposed_initial_world_positions', motion_playback='not_checked')
            for key, item in instances.items():
                rows[key] = {'key': key, 'name': item['name'], 'model': item['model'],
                             'parts': len(elements[item['model']]['parts']),
                             'transform': {k: item[k] for k in ('position_m', 'rotation_deg')},
                             'motion': item.get('motion')}
    with output_directory(out) as stage:
        views = {name: render(stage / f'{name}.png', axes, rows, {}, {}, draft=True)
                 for name, axes in (('top', (0, 2)), ('side', (0, 1)))}
        details.update(version=spec['version'], mode=spec['mode'], views=views,
                       editor='not_checked', host='not_checked')
        write_json(stage / 'layout.json', {'schema': 1, 'objects': list(rows.values()), **details})
        return finish(stage, inputs, kind='scene-draft-preview', objects=len(rows), **details)


def appearance_view(stage, rows, name):
    from miliastra.native.world import world_parts
    from model_preview import SCENE_VIEWS, MESHES, render as render_model, triangles

    parts = world_parts({row['id']: row['appearance'] for row in rows.values() if 'appearance' in row})
    if not parts:
        return {'status': 'not_checked', 'reason': 'no_supported_geometry'}
    # Bound software rasterization independently of the much cheaper position-only plots.
    count = sum(len(MESHES[p['template_id']]) for p in parts)
    if count > 60000:
        return {'status': 'not_checked', 'reason': 'geometry_budget', 'triangles': count}
    render_model(triangles(parts), stage / name, views=SCENE_VIEWS)
    return {'status': 'rendered', 'file': name, 'parts': len(parts), 'triangles': count,
            'basis': 'placed_whiteboxes_before_events', 'materials_and_lighting': 'approximate'}


def preview(path, out, *, before=None):
    path = Path(path).resolve()
    if path.suffix.lower() == '.json':
        if before is not None:
            raise ValueError('Before comparison requires a GIL')
        return preview_draft(path, out)
    current, report = scene_rows(path)
    inputs = {str(path): report['artifacts']['level']['sha256']}
    previous = {}
    old_report = None
    changes = {}
    if before is not None:
        before = Path(before).resolve()
        previous, old_report = scene_rows(before)
        inputs[str(before)] = old_report['artifacts']['level']['sha256']
        for key in sorted(current.keys() | previous.keys()):
            old, new = previous.get(key), current.get(key)
            if old is not None and not old['transform'] or new is not None and not new['transform']:
                kinds = ['unresolved']
            elif old is None:
                kinds = ['added']
            elif new is None:
                kinds = ['removed']
            else:
                kinds = [kind for field, kind in (('position_m', 'moved'), ('rotation_deg', 'rotated'),
                                                  ('scale', 'resized'))
                         if old['transform'][field] != new['transform'][field]]
                if old['model'] != new['model'] or old['template'] != new['template']:
                    kinds.append('model_changed')
                if old['name'] != new['name']:
                    kinds.append('renamed')
                for field, kind in (('look', 'appearance_changed'), ('parts', 'parts_changed')):
                    if old.get('appearance', {}).get(field) != new.get('appearance', {}).get(field):
                        kinds.append(kind)
            if kinds:
                changes[key] = kinds
    if not any(r['transform'] for r in (*current.values(), *previous.values())):
        raise ValueError('Scene has no calibrated world placements to draw')

    scope = 'indexed_world_positions_and_whitebox_bound_proxies'
    coverage_report = {'current': coverage(current, report),
                       'before': coverage(previous, old_report) if old_report else None}
    with output_directory(out) as stage:
        views = {name: render(stage / f'{name}.png', axes, current, previous, changes)
                 for name, axes in (('top', (0, 2)), ('side', (0, 1)))}
        coverage_report['current']['appearance'] = appearance_view(stage, current, 'appearance.png')
        if previous:
            coverage_report['before']['appearance'] = appearance_view(stage, previous, 'before-appearance.png')
        write_json(stage / 'layout.json', {
            'schema': 1, 'basis': 'native_entity_key', 'views': views, 'objects': list(current.values()),
            'unresolved': report['unresolved'], 'issues': report['issues'],
            'before_unresolved': old_report['unresolved'] if old_report else [],
            'before_issues': old_report['issues'] if old_report else [],
            'changes': [{'key': key, 'kinds': kinds, 'before': previous.get(key), 'after': current.get(key)}
                        for key, kinds in changes.items()],
            'scope': scope, 'coverage': coverage_report, 'editor': 'not_checked', 'host': 'not_checked',
        })
        return finish(stage, inputs, kind='scene-preview', views=views,
                      objects=coverage_report['current']['positioned_entities'],
                      changes=len(changes), scope=scope, coverage=coverage_report,
                      editor='not_checked', host='not_checked')

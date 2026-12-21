"""Select native models and build a standalone static Qianxing scene."""
import argparse
import json
import os
from pathlib import Path

from authoring_io import finish, output_directory, resolve, schema, sha, write_json
from miliastra.native.scene import OBJECT_ID_END, OBJECT_ID_START, read_gia, static_gia, static_objects, vector

VERSION = '7.2'
MODE = 'beyond'


def scene_spec(path, *, allow_whitebox=False):
    path = Path(path).resolve()
    raw = path.read_bytes()
    spec = json.loads(raw.decode('utf-8-sig'))
    if isinstance(spec, dict) and spec.get('kind') == 'whitebox-pivot':
        if not allow_whitebox:
            raise ValueError('白盒枢轴草案请用 scene_preview。原生枢轴导出需要同版本、同模式的对照样本。')
        schema(spec, ('schema', 'kind', 'version', 'mode', 'groups'),
               ('kind', 'version', 'mode', 'groups'), version=1)
    else:
        schema(spec, ('schema', 'name', 'version', 'mode', 'catalogues', 'offset_m', 'objects', 'models', 'builder',
                      'environment'),
               ('version', 'mode') + (() if 'builder' in spec else ('objects',)), version=1)
    if 'environment' in spec:
        from miliastra.native.atmosphere import normalize as environment
        environment(spec['environment'])
    catalogues = spec.get('catalogues', [])
    if not isinstance(catalogues, list) or any(not isinstance(p, str) or not p for p in catalogues):
        raise ValueError('Scene catalogues must be paths relative to the scene specification')
    if (spec['version'], spec['mode']) != (VERSION, MODE):
        raise ValueError('Static scene build supports platform 7.2 in beyond mode')
    inputs = {str(path): sha(raw)}
    if 'builder' in spec:
        builder = resolve(path.parent, spec['builder'])
        inputs[str(builder)] = sha(builder.read_bytes())
        spec = {**spec, 'objects': builder_objects(builder) + list(spec.get('objects', []))}
    return spec, inputs


def static_layout(path, spec, inputs, *, draft=False, elements=None, instances=None):
    from resource_catalogue import catalogue

    discovered = catalogue(spec['version'], [resolve(path.parent, p) for p in spec.get('catalogues', [])],
                           include_model_candidates=True)
    inputs.update(discovered['inputs'])
    models = {row['id']: row for row in discovered['resources'] if row['type'] == 'model'}
    offset = vector(spec.get('offset_m', [0, 0, 0]), 'Scene offset')
    objects = spec['objects']
    if not isinstance(objects, list) or not 1 <= len(objects) <= OBJECT_ID_END - OBJECT_ID_START + 1:
        raise ValueError('Provide a nonempty scene that fits the ordinary object ID range')

    layout = {}
    instances = {} if instances is None else instances
    element_keys = set(elements or ())
    for obj in objects:
        if 'model' in obj:
            schema(obj, ('key', 'name', 'model', 'position_m', 'rotation_deg', 'motion'),
                   ('key', 'name', 'model', 'position_m'))
            key = obj['key']
            if not isinstance(key, str) or not key.strip() or key in layout or key in instances:
                raise ValueError('Scene layout keys must be unique nonempty strings')
            if obj['model'] not in element_keys:
                raise ValueError('Scene object refers to an element missing from models: ' + repr(obj['model']))
            position = vector([p + d for p, d in zip(vector(obj['position_m'], 'Position for ' + key), offset)],
                              'World position for ' + key)
            instances[key] = {'key': key, 'name': obj['name'], 'model': obj['model'], 'position_m': position,
                              'rotation_deg': vector(obj.get('rotation_deg', [0, 0, 0]), 'Rotation for ' + key)}
            if 'motion' in obj:
                from miliastra.native.motion import mover
                mover(obj['motion'], obj['name'], key + '.motion')
                instances[key]['motion'] = obj['motion']
            continue
        schema(obj, ('key', 'name', 'template_id', 'shape', 'position_m', 'rotation_deg', 'scale', 'size_m',
                     'color', 'opacity', 'blend', 'solid'),
               ('key', 'name', 'position_m'))
        if 'shape' in obj:
            from miliastra.native.model_gia import model_id
            obj = {**obj, 'template_id': model_id({'shape': obj['shape']}, str(obj['key']))}
        if 'template_id' not in obj:
            raise ValueError('Scene object needs template_id or shape: ' + str(obj['key']))
        key, name, template = obj['key'], obj['name'], obj['template_id']
        if not isinstance(key, str) or not key.strip() or key in layout or key in instances:
            raise ValueError('Scene layout keys must be unique nonempty strings')
        if not isinstance(name, str) or not name.strip() or '\0' in name:
            raise ValueError('Scene object name must be nonempty')
        model = models.get(template) if type(template) is int else None
        if model is None:
            raise ValueError('Unknown native model template: ' + repr(template))
        listed = model.get('selection') == 'catalogue_listed'
        if not draft and model.get('selection') != 'native_verified' and not listed:
            raise ValueError('Native static record evidence required for model ' + str(template))
        if model['mode'] not in (MODE, 'both') and not ((draft or listed) and model['mode'] is None):
            raise ValueError('Model mode does not match the scene target: ' + str(template))
        position = vector(obj['position_m'], 'Position for ' + key)
        position = vector([p + d for p, d in zip(position, offset)], 'World position for ' + key)
        rotation = vector(obj.get('rotation_deg', [0, 0, 0]), 'Rotation for ' + key)
        if 'size_m' in obj:
            dims = model['dimensions']
            measured = model.get('dimensions_verified') or model.get('dimensions_evidence') == 'third_party_catalogue'
            if 'scale' in obj or dims is None or not measured or min(dims) <= 0:
                raise ValueError('size_m requires positive model dimensions bound to the native sample and no scale: ' + key)
            size = vector(obj['size_m'], 'Size for ' + key, positive=True)
            scale = vector([value / basis for value, basis in zip(size, dims)], 'Scale for ' + key, positive=True)
        else:
            scale = vector(obj.get('scale', [1, 1, 1]), 'Scale for ' + key, positive=True)
        layout[key] = {
            'name': name, 'template_id': template, 'static': True,
            'position_m': position, 'rotation_deg': rotation, 'scale': scale,
        }
        from miliastra.native.model_gia import colour_record
        colour = colour_record(obj, 'Scene object ' + key)
        if colour is not None:
            layout[key]['colour'] = colour
        if 'solid' in obj:
            if type(obj['solid']) is not bool:
                raise ValueError('solid must be true or false: ' + key)
            layout[key]['solid'] = obj['solid']
    # A motion is written onto the element itself, so every placement of one element moves the same way.
    motions = {}
    for item in instances.values():
        motions.setdefault(item['model'], set()).add(json.dumps(item.get('motion'), sort_keys=True))
    mixed = sorted(model for model, kinds in motions.items() if len(kinds) > 1)
    if mixed:
        raise ValueError('同一个元件的摆放要么都不动，要么动法相同；要让它们动得不一样，把元件复制一份换个 key：'
                         + '、'.join(mixed))
    # Faces flush with each other flicker in the game; move the later one out a few millimetres.
    from miliastra.native.coplanar import separate
    # The editor's default ground is a plane at height 0, so floors laid exactly at 0 flicker against it too.
    ground = {'template_id': 10009001, 'position_m': [0.0, -0.5, 0.0], 'rotation_deg': [0.0, 0.0, 0.0],
              'scale': [100000.0, 1.0, 100000.0]}
    keys = list(layout)
    separated, moved = separate([ground] + [layout[key] for key in keys])
    layout = dict(zip(keys, separated[1:]))
    spec['_coplanar_fixed'] = len(moved)
    ordered = [
        (key, dict(layout[key], record_id=OBJECT_ID_START + index))
        for index, key in enumerate(sorted(layout))
    ]
    selected = {record['template_id']: models[record['template_id']] for _, record in ordered}
    return ordered, selected


def build(path, out):
    path = Path(path).resolve()
    spec, inputs = scene_spec(path)
    elements, instances = None, {}
    if 'models' in spec:
        from miliastra.native.model_gia import normalize
        model_path = resolve(path.parent, spec['models'])
        model_raw = model_path.read_bytes()
        inputs[str(model_path)] = sha(model_raw)
        model_spec = (builder_spec(model_path) if model_path.suffix == '.py'
                      else json.loads(model_raw.decode('utf-8-sig')))
        elements = {e['key']: e for e in normalize(model_spec)}
    ordered, models = static_layout(path, spec, inputs, elements=elements, instances=instances)
    coplanar_fixed = spec.pop('_coplanar_fixed', 0) + sum(e.get('coplanar_fixed', 0) for e in (elements or {}).values())
    if not ordered and not instances:
        raise ValueError('Provide a nonempty scene')
    with output_directory(out) as stage:
        expected = [record for _, record in ordered]
        actual = []
        if expected:
            gia = stage / 'scene.gia'
            gia.write_bytes(static_gia(expected))
            actual = read_gia(gia.read_bytes(), static_only=True)
            if actual != expected:
                raise ValueError('Static GIA readback differs from the scene layout')
        if elements:
            from miliastra.native.model_gia import comparable, decode, encode
            model_gia = stage / 'model.gia'
            model_gia.write_bytes(encode(list(elements.values())))
            if comparable(decode(model_gia.read_bytes())) != comparable(list(elements.values())):
                raise ValueError('元件 GIA 回读与模型配置不一致')
            write_json(stage / 'model-instances.json', {'schema': 1, 'instances': list(instances.values())})
        write_json(stage / 'scene.json', spec)
        from model_preview import SCENE_VIEWS, _rotate, compose, render, triangles
        sizes = {ident: model['dimensions'] for ident, model in models.items() if model.get('dimensions')}
        sizes.update({ident: shape for ident, shape in _listed_sizes().items() if isinstance(shape, dict)})
        drawn = list(expected)
        moving = [{'parts': elements[item['model']]['parts'], 'position_m': item['position_m'],
                   'rotation_deg': item['rotation_deg'], 'motion': item['motion']}
                  for item in instances.values() if 'motion' in item]
        for item in instances.values():
            for part in elements[item['model']]['parts']:
                turned = _rotate(part['position_m'], item['rotation_deg'])
                drawn.append({**part, 'position_m': [a + b for a, b in zip(turned, item['position_m'])],
                              'rotation_deg': compose(item['rotation_deg'], part['rotation_deg'])})
        ground = []
        if 'environment' in spec:
            from miliastra.native.atmosphere import normalize as environment, preview_parts
            ground = preview_parts(environment(spec['environment']))
        render(triangles(drawn + ground, sizes), stage / 'preview.png', views=SCENE_VIEWS)
        from model_web import write_html
        still = list(expected)
        for item in instances.values():
            if 'motion' not in item:
                for part in elements[item['model']]['parts']:
                    turned = _rotate(part['position_m'], item['rotation_deg'])
                    still.append({**part, 'position_m': [a + b for a, b in zip(turned, item['position_m'])],
                                  'rotation_deg': compose(item['rotation_deg'], part['rotation_deg'])})
        write_html(still, stage / 'preview.html', title=spec.get('name') or '场景', sizes=sizes, moving=moving,
                   ground=ground,
                   meta=[f'{len(expected)} 个物件' + (f'，{len(instances)} 个元件实例' if instances else '')
                         + (f'，{len(moving)} 个在动' if moving else '')])
        write_json(stage / 'scene-resources.json', {
            'schema': 1, 'version': spec['version'], 'mode': spec['mode'],
            'identity_scope': 'output_gia',
            'objects': [dict(record, key=key) for (key, _), record in zip(ordered, actual)],
            'models': [
                {**{k: v for k, v in models[ident].items() if k not in ('source', 'dimensions_source')},
                 'source_sha256': models[ident]['source']['sha256']}
                for ident in sorted(models)
            ],
        })
        (stage / 'IMPORT.md').write_text(
            '# 导入 3D 静态场景\n\n'
            '在 7.2 超限模式的千星奇域编辑器中，通过「资产导入导出管理」加载 scene.gia，'
            '转存所选资产。检查模型、摆放、旋转和尺寸，按需要保存。'
            '导入后以实际存档中的对象身份为准。\n\n'
            '可编辑的布局见 scene.json。将它放回原场景配置所在目录，'
            '或按新的目录调整 catalogues 相对路径，再生成到新目录。'
            'scene-resources.json 中的记录编号只用于本 GIA。原生导入与游戏表现待核对。\n',
            encoding='utf-8', newline='\n',
        )
        return finish(
            stage, inputs, kind='native-static-scene', specification=str(path),
            version=spec['version'], mode=spec['mode'], object_count=len(actual),
            native_templates=sorted(models), coordinates='native_world_xyz_y_up',
            model_instances=len(instances), elements=sorted(elements or ()),
            coplanar_faces_separated=coplanar_fixed,
            catalogue_listed_templates=sorted(i for i, m in models.items() if m.get('selection') == 'catalogue_listed'),
            checks={'readback': 'passed', 'editor': 'not_checked', 'host': 'not_checked'},
        )


def sampled_catalogue(source, reference_directory, version, mode):
    """Read witnessed template IDs and bind the corresponding native sample."""
    from platform_profiles import profile

    profile(version, mode)
    source = Path(source).resolve()
    blob = source.read_bytes()
    records = {}
    for obj in static_objects(blob):
        records.setdefault(obj['template_id'], obj)
    if not records:
        raise ValueError('The export contains no ordinary static object with a platform template ID')
    reference_directory = Path(reference_directory).resolve()
    path = (Path(os.path.relpath(source, reference_directory)).as_posix()
            if source.drive == reference_directory.drive else source.as_posix())
    provenance = {'path': path, 'sha256': sha(blob)}
    result = {
        'schema': 2, 'version': version, 'resources': [
            {'type': 'model', 'id': ident, 'name': obj['name'], 'mode': mode,
             'category': '静态物件', 'dimensions': None, 'dependencies': None,
             'source': provenance, 'selection': 'native_verified'}
            for ident, obj in sorted(records.items())
        ],
    }
    return result, str(source), provenance['sha256']


def capture_catalogue(source, out, version, mode):
    """Register witnessed platform template IDs from ordinary static objects."""
    out = Path(out).resolve()
    result, _, digest = sampled_catalogue(source, out.parent, version, mode)
    with out.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    return {'status': 'passed', 'templates': [row['id'] for row in result['resources']],
            'count': len(result['resources']), 'output': str(out),
            'input_sha256': digest, 'target_metadata': 'caller_declared'}


def capture_catalogue_bundle(source, out, version, mode, *, reference_directory):
    result, source, digest = sampled_catalogue(source, reference_directory, version, mode)
    with output_directory(out) as stage:
        write_json(stage / 'models.json', result)
        return finish(stage, {source: digest}, kind='native-scene-catalogue',
                      templates=[row['id'] for row in result['resources']], count=len(result['resources']),
                      catalogue='models.json', version=version, mode=mode, target_metadata='caller_declared')



def inspect(path, terrain_id=None):
    from level_inventory import container, fields, unique, vals
    from miliastra.native.core import get
    from miliastra.native.scene import ordinary_object, typed_record
    from miliastra.native.scene_edits import describe_decoration
    from miliastra.native.scene_settings import inspect_settings
    from project_index import build_scene

    data = Path(path).read_bytes()
    header, root = container(data)
    result = {'schema': 1, 'input_sha256': sha(data), 'editor': 'not_checked', 'host': 'not_checked'}
    if header[3] == 3:
        if terrain_id is not None:
            raise ValueError('Terrain inspection requires a GIL')
        scene = build_scene(data)
        return {**result, 'format': 'gia', 'objects': read_gia(data),
                'spatial_objects': [row for row in scene['objects'] if row['kind'] == 'gia_resource'],
                'spatial_unresolved': scene['unresolved']}
    if header[1:4] != (1, 806, 2):
        raise ValueError('Scene inspection requires a calibrated GIL or GIA')
    records = vals(fields(unique(root, 5, default=b'')), 1)
    objects = [obj for raw in records if (obj := ordinary_object(raw))]
    interactive = []
    for record in records:
        trigger = typed_record(record, 7, 5)
        if trigger is None:
            continue
        trigger_ids = [get(raw, 1, 0) for raw in vals(fields(get(trigger, 15, default=b'')), 1)]
        if trigger_ids:
            name = typed_record(record, 5, 1)
            title = get(get(name or b'', 11, default=b''), 1, default=b'').decode('utf-8')
            interactive.append({'entity_id': get(record, 1, 0), 'name': title, 'trigger_ids': trigger_ids,
                                'has_graph_component': typed_record(record, 6, 3) is not None})
    decorations = []
    for number, wire, raw, _ in fields(unique(root, 27, default=b'')):
        if number not in (1, 2) or wire != 2 or get(raw, 3, 0) != 1:
            continue
        owner = typed_record(raw, 4, 40)
        if owner is not None and get(get(owner, 50, default=b''), 502, 0) is not None:
            decorations.append(dict(describe_decoration(raw), section=4 if number == 1 else 5))
    settings = inspect_settings(root)
    if terrain_id is not None:
        settings['terrains'] = [item for item in settings['terrains'] if item['terrain_id'] == terrain_id]
        if len(settings['terrains']) != 1:
            raise ValueError('Terrain selector must match exactly once')
    else:
        for item in settings['terrains']:
            item['cell_count'] = len(item.pop('cells'))
    scene = build_scene(data)
    return {**result, 'format': 'gil', 'objects': objects, 'collision_triggers': interactive,
            'decorations': decorations, 'spatial_objects': [row for row in scene['objects']
            if row['kind'] in ('entity', 'template', 'decoration')], 'spatial_unresolved': scene['unresolved'], **settings}


def preview(path, template_id, out):
    """Draw scale and local position as orthographic whitebox proxies."""
    from PIL import Image, ImageDraw
    from miliastra.native.scene_edits import WHITEBOX

    report = inspect(path)
    if report['format'] != 'gil':
        raise ValueError('Whitebox preview requires a GIL template')
    parts = [part for part in report['decorations']
             if part['section'] == 4 and part['owner_id'] == template_id
             and part['model_id'] in WHITEBOX and min(part['scale']) > 0]
    if not parts:
        raise ValueError('Template has no supported whitebox decorations')
    with output_directory(out) as stage:
        for name, axes in (('top', (0, 2)), ('side', (0, 1))):
            image = Image.new('RGB', (640, 480), '#20252E')
            draw = ImageDraw.Draw(image)
            low = [min(p['position_m'][axis]-p['scale'][axis]/2 for p in parts) for axis in axes]
            high = [max(p['position_m'][axis]+p['scale'][axis]/2 for p in parts) for axis in axes]
            # Separate positions from widths in pixel space so small but valid
            # proxies do not collapse to zero extent near a large coordinate.
            zoom = min(580 / max(high[0]-low[0], max(p['scale'][axes[0]] for p in parts)),
                       400 / max(high[1]-low[1], max(p['scale'][axes[1]] for p in parts)))
            for part in parts:
                x, y = (part['position_m'][axis] for axis in axes)
                w, h = (part['scale'][axis] * zoom for axis in axes)
                cx, cy = 30 + (x-low[0])*zoom, 440 - (y-low[1])*zoom
                box = (cx-w/2, cy-h/2, cx+w/2, cy+h/2)
                shape = draw.ellipse if part['model_id'] == 10009002 else draw.rectangle
                shape(box, fill=part['color_rgb'] or '#9AABC3', outline='white')
                draw.text((cx+2, cy+2), str(part['decoration_id']), fill='white', stroke_width=1, stroke_fill='black')
            draw.text((18, 16), f'{name} projection | native metres | local positions and scales', fill='white')
            image.save(stage / (name + '.png'))
        return finish(stage, {str(Path(path).resolve()): report['input_sha256']}, kind='whitebox-preview',
                      template_id=template_id, parts=len(parts), scope='axis_aligned_part_proxies',
                      editor='not_checked', host='not_checked')


def export_whitebox(path, template_id, out):
    """Export the shape dependencies of an empty-model GIL template."""
    from level_inventory import container, fields, unique, vals
    from miliastra.native.assets import primitive_group_gia
    from miliastra.native.core import get
    from miliastra.native.scene import GIL_HEADER, read_templates, typed_record
    from miliastra.native.scene_edits import WHITEBOX, decoration_links, describe_decoration, select_record

    source=Path(path).resolve()
    raw=source.read_bytes()
    header,root=container(raw)
    if header[1:4]!=GIL_HEADER:raise ValueError('Whitebox export requires a calibrated GIL')
    template=select_record(unique(root,4,default=b''),1,template_id,'Whitebox template')
    template_info=read_templates(root).get(template_id)
    if template_info is None or get(template,2,0)!=10005018:
        raise ValueError('Select a whitebox composition with the empty-model base')
    transform=template_info['transform']
    if transform['scale']!=[1,1,1] or any(transform['position_m']+transform['rotation_deg']):
        raise ValueError('Whitebox export requires an identity transform on the empty-model base')
    _,ids=decoration_links(template,4)
    section=unique(root,27,default=b'')
    parts,dependencies=[],[]
    for ident in ids:
        part=select_record(section,1,ident,'Whitebox decoration')
        detail=describe_decoration(part)
        if detail['model_id'] not in WHITEBOX or detail['owner_id']!=template_id:
            raise ValueError('Whitebox export requires all parts to be calibrated native shapes attached to this template')
        geometry=get(typed_record(part,5,1),11)
        colour=get(typed_record(part,5,22) or b'',32)
        if colour is None or get(colour,3,0) is None or min(detail['scale'])<=0:
            raise ValueError('Whitebox part requires a native ARGB colour and positive scale')
        parts.append((detail['model_id'],geometry,colour))
        dependencies.append({'resource_id':9+len(parts),**detail})
    if not parts:raise ValueError('Select a template with at least one whitebox part')
    name=template_info['name']
    artifact=primitive_group_gia(name,parts)
    _,units=container(artifact)
    group=unique(units,1);related=vals(units,2)
    loc=lambda record:get(record,4,0)
    links=[loc(link) for link in vals(fields(group),2)]
    actual={loc(get(unit,1)):get(get(unit,21),1) for unit in related}
    if links!=list(actual) or len(links)!=len(parts) or get(group,3)!=name.encode('utf-8'):
        raise ValueError('Generated whitebox GIA dependency closure differs')
    for link,(model,pose,colour) in zip(links,parts):
        body=actual[link]
        if (get(body,2,0),get(typed_record(body,5,1),11),get(typed_record(body,5,22),32))!=(model,pose,colour):
            raise ValueError('Generated whitebox part readback differs')
    with output_directory(out) as stage:
        (stage/'whitebox.gia').write_bytes(artifact)
        write_json(stage/'whitebox-resources.json',{'template_id':template_id,'parts':dependencies})
        return finish(stage,{str(source):sha(raw)},kind='whitebox-geometry-gia',template_id=template_id,
                      part_count=len(parts),editor='not_checked',host='not_checked')


def _listed_sizes():
    """Native model sizes for sketches: CrazyWorld measured bounds first, then the bundled catalogue."""
    from authoring_io import PLUGIN
    sizes = {}
    catalogue = json.loads((PLUGIN / 'vendor/genshin-miliastra-mcp-models/asset-catalog.json').read_text(encoding='utf-8'))
    for item in catalogue['assets']:
        if item.get('size') and all(v > 0 for v in item['size']):
            sizes[item['id']] = item['size']
    names = {item['id']: item['name'] for item in catalogue['assets']}
    seed = PLUGIN / 'vendor/miliastra-crazyworld/data/measured_bounds_seed.json'
    if seed.exists():
        for ident, box in json.loads(seed.read_text(encoding='utf-8')).items():
            # Blender Z-up bounds: x, y (depth), z (height) -> native x, y (height), z
            lo, hi = box['lo'], box['hi']
            sizes[int(ident)] = {'lo': [lo[0], lo[2], lo[1]], 'hi': [hi[0], hi[2], hi[1]],
                                 'kind': _stand_in_kind(names.get(int(ident), ''))}
    return sizes


def _stand_in_kind(name):
    for kind, words in (('tree', ('乔木',)), ('flower', ('花丛',)), ('lotus', ('荷',)),
                        ('grass', ('草丛', '水草')), ('shrub', ('灌木', '藤', '攀缘', '荆棘')),
                        ('rock', ('岩石', '山石', '石堆', '碎石')), ('lamp', ('灯',))):
        if any(w in name for w in words):
            return kind
    return 'box'


def builder_spec(path):
    """Run a CrazyWorld builder script (no Blender) and turn its parts into a model spec.

    The script defines build() returning a MiliastraSceneBuilder from the bundled
    miliastra-crazyworld-3d-modeling scripts. Its entities already use native
    coordinates (Y up). More than 999 parts are split into several elements that
    share one origin.
    """
    from miliastra.native.model_gia import MAX_PARTS

    builder = _run_builder(path)
    parts = _builder_parts(builder)
    name = str(getattr(builder, 'scene_name', '') or '白盒模型')[:50]
    key = Path(path).stem
    if len(parts) <= MAX_PARTS:
        return {'schema': 1, 'elements': [{'key': key, 'name': name, 'parts': parts}]}
    chunks = [parts[i:i + MAX_PARTS] for i in range(0, len(parts), MAX_PARTS)]
    return {'schema': 1, 'elements': [
        {'key': f'{key}-{n}', 'name': f'{name} {n}/{len(chunks)}', 'parts': chunk}
        for n, chunk in enumerate(chunks, 1)]}


def builder_objects(path):
    """Run a CrazyWorld builder script and return its parts as independent scene objects."""
    objects = []
    for index, part in enumerate(_builder_parts(_run_builder(path)), 1):
        obj = {'key': f'b{index}', **part}
        objects.append(obj)
    return objects


def _run_builder(path):
    import runpy
    import sys
    from authoring_io import PLUGIN

    scripts = str(PLUGIN / 'vendor' / 'miliastra-crazyworld' / 'scripts')
    added = scripts not in sys.path
    if added:
        sys.path.insert(0, scripts)
    try:
        namespace = runpy.run_path(str(path), run_name='qianxing_model')
        if not callable(namespace.get('build')):
            raise ValueError('建模脚本需要定义 build()，返回 MiliastraSceneBuilder')
        builder = namespace['build']()
    finally:
        if added:
            sys.path.remove(scripts)
    return builder


def _builder_parts(builder):
    entities = getattr(builder, 'entities', None)
    if not entities:
        raise ValueError('建模脚本没有生成零件')
    parts = []
    for ent in entities:
        part = {'name': str(ent['name'])[:60] or '零件', 'template_id': int(ent['prefab_id']),
                'position_m': [ent['position'][a] for a in 'xyz'],
                'rotation_deg': [ent['rotation'][a] for a in 'xyz'],
                'scale': [ent['scale'][a] for a in 'xyz'],
                'solid': bool(ent.get('collision', {}).get('is_active', True))}
        look = ent.get('appearance') or {}
        if look.get('custom_color_enabled'):
            part['color'] = '#%06X' % look['color_rgb']
            part['opacity'] = float(look.get('opacity', 100.0))
            part['blend'] = 'multiply' if look.get('blend_mode') == 6701 else 'cover'
        parts.append(part)
    return parts


def _part_spec(part):
    """A decoration read from a file, written the way `scene model` takes it."""
    from miliastra.native.model_gia import SHAPES
    names = {v: k for k, v in SHAPES.items() if k.isascii() and k != 'box'}
    spec = {'name': part['name'] or '零件'}
    if part['template_id'] in names:
        spec['shape'] = names[part['template_id']]
    else:
        spec['template_id'] = part['template_id']
    spec.update(position_m=[round(v, 4) for v in part['position_m']],
                rotation_deg=[round(v, 3) for v in part['rotation_deg']], scale=[round(v, 4) for v in part['scale']])
    colour = part.get('colour')
    if colour:
        spec['color'] = '#%06X' % colour['rgb']
        if colour['opacity'] != 100:
            spec['opacity'] = colour['opacity']
        if colour['blend'] != 'cover':
            spec['blend'] = colour['blend']
    if part.get('solid') is False:
        spec['solid'] = False
    return spec


def _gil_elements(raw, template_id=None):
    """Empty-model elements of a level with their decorations, as normalized element dicts."""
    from level_inventory import container, fields, unique, vals
    from miliastra.native.core import get
    from miliastra.native.model_gia import HOST, read_colour
    from miliastra.native.scene import read_templates, typed_record
    from miliastra.native.scene_edits import decoration_links, describe_decoration, select_record

    _, root = container(raw)
    templates = read_templates(root)
    section = unique(root, 27, default=b'')
    found = []
    for record in vals(fields(unique(root, 4, default=b'')), 1):
        ident = get(record, 1, 0)
        if template_id is not None and ident != template_id:
            continue
        if get(record, 2, 0) != HOST:
            continue
        _, links = decoration_links(record, 4)
        if not links:
            continue
        parts = []
        for link in links:
            part = select_record(section, 1, link, 'Element decoration')
            detail = describe_decoration(part)
            comp = typed_record(part, 5, 22)
            hit = typed_record(part, 5, 5)
            hit_fields = fields(get(hit, 15, default=b'')) if hit is not None else []
            parts.append({'name': detail['name'], 'template_id': detail['model_id'],
                          'position_m': detail['position_m'], 'rotation_deg': detail['rotation_deg'],
                          'scale': detail['scale'],
                          'colour': read_colour(fields(get(comp, 32, default=b''))) if comp is not None else None,
                          'solid': unique(hit_fields, 1, 0) == 1 and unique(hit_fields, 2, 0) == 1 if hit else True})
        found.append({'record_id': ident, 'name': (templates.get(ident) or {}).get('name') or f'元件{ident}',
                      'parts': parts})
    if template_id is not None and not found:
        raise ValueError(f'关卡里没有编号 {template_id} 的白盒元件（空模型主体加装饰物）')
    if not found:
        raise ValueError('关卡里没有白盒元件（空模型主体加装饰物）')
    return found


def unpack(path, out, template_id=None):
    """Read elements from an element GIA or a level back into an editable model.json, with sketches."""
    from miliastra.native.model_gia import decode

    path = Path(path).resolve()
    raw = path.read_bytes()
    if path.suffix.lower() == '.gil':
        elements = _gil_elements(raw, template_id)
    else:
        if template_id is not None:
            raise ValueError('--template-id 只用于 .gil')
        elements = decode(raw)
    keys, spec = set(), {'schema': 1, 'elements': []}
    for index, element in enumerate(elements, 1):
        key = f'element-{index}'
        keys.add(key)
        spec['elements'].append({'key': key, 'name': element['name'][:60] or key,
                                 'parts': [_part_spec(p) for p in element['parts']]})
    with output_directory(out) as stage:
        write_json(stage / 'model.json', spec)
        result = model(stage / 'model.json', stage / 'rebuilt')
        (stage / 'IMPORT.md').write_text(
            '# 读回的元件\n\n'
            'model.json 是从文件里读回的零件清单，可以直接改零件的形状、位置、颜色，或增删零件，'
            '再用 scene model model.json 生成新的元件 GIA。rebuilt/ 是按原样重新生成的结果和草图，'
            '用来核对读回是否完整。\n', encoding='utf-8', newline='\n')
        return finish(stage, {str(path): sha(raw)}, kind='element-unpack', source=str(path),
                      elements=[{'key': e['key'], 'name': e['name'], 'parts': len(e['parts'])} for e in spec['elements']],
                      rebuilt_parts=result['part_count'],
                      checks={'readback': 'passed', 'editor': 'not_checked'})


def model(path, out):
    """Write whitebox models as element GIA, with a software sketch of every element."""
    from miliastra.native.model_gia import comparable, decode, encode, normalize
    from model_preview import render, triangles

    path = Path(path).resolve()
    raw = path.read_bytes()
    spec = builder_spec(path) if path.suffix == '.py' else json.loads(raw.decode('utf-8-sig'))
    elements = normalize(spec)
    with output_directory(out) as stage:
        gia = stage / 'model.gia'
        gia.write_bytes(encode(elements))
        if comparable(decode(gia.read_bytes())) != comparable(elements):
            raise ValueError('元件 GIA 回读与模型配置不一致，未写出结果')
        if path.suffix == '.py':
            write_json(stage / 'model.json', spec)
        parts = [p for e in elements for p in e['parts']]
        render(triangles(parts, _listed_sizes()), stage / 'preview.png', hero=stage / 'hero.png')
        from model_web import write_html
        write_html(parts, stage / 'preview.html', title='、'.join(e['name'] for e in elements),
                   sizes=_listed_sizes(), meta=[f'{len(parts)} 个零件，{len(elements)} 个元件'])
        (stage / 'IMPORT.md').write_text(
            '# 导入白盒元件\n\n'
            '在千星奇域编辑器的「资产导入导出管理」中加载 model.gia，导入后元件出现在元件库，'
            '可以反复摆放。每个元件以空模型为主体，零件是挂在上面的装饰物。'
            'preview.png 是四个方向的软件草图，hero.png 是大图主视角，preview.html 用浏览器打开可以转动和缩放；'
            '颜色、尺寸和碰撞以编辑器里看到的为准。\n',
            encoding='utf-8', newline='\n')
        return finish(stage, {str(path): sha(raw)}, kind='whitebox-element-gia', specification=str(path),
                      elements=[{'name': e['name'], 'parts': len(e['parts'])} for e in elements],
                      part_count=sum(len(e['parts']) for e in elements),
                      coplanar_faces_separated=sum(e.get('coplanar_fixed', 0) for e in elements),
                      checks={'readback': 'passed', 'editor': 'not_checked', 'host': 'not_checked'})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='operation', required=True)
    build_command = commands.add_parser('build')
    build_command.add_argument('spec')
    build_command.add_argument('--out', required=True)
    catalogue_command = commands.add_parser('catalogue')
    catalogue_command.add_argument('sample')
    catalogue_command.add_argument('--version', required=True)
    catalogue_command.add_argument('--mode', choices=['classic', 'beyond'], required=True)
    catalogue_command.add_argument('--out', required=True)
    inspect_command = commands.add_parser('inspect')
    inspect_command.add_argument('input')
    inspect_command.add_argument('--terrain-id', type=int)
    preview_command = commands.add_parser('preview')
    preview_command.add_argument('input')
    preview_selection = preview_command.add_mutually_exclusive_group()
    preview_selection.add_argument('--template-id', type=int)
    preview_selection.add_argument('--before')
    preview_command.add_argument('--out', required=True)
    pixel_command = commands.add_parser('pixel-art')
    pixel_command.add_argument('image')
    pixel_command.add_argument('--out', required=True)
    pixel_command.add_argument('--width', type=int)
    pixel_command.add_argument('--height', type=int)
    pixel_command.add_argument('--scale', type=float, default=0.1)
    pixel_command.add_argument('--plane', choices=['wall', 'floor'], default='wall')
    pixel_command.add_argument('--alpha-threshold', type=int, default=128)
    pixel_command.add_argument('--origin', type=float, nargs=3, default=[0.0, 0.0, 0.0])
    pixel_command.add_argument('--blocks', choices=['palette', 'whitebox'], default='palette')
    pixel_command.add_argument('--colors', type=int)
    unpack_command = commands.add_parser('unpack')
    unpack_command.add_argument('input')
    unpack_command.add_argument('--out', required=True)
    unpack_command.add_argument('--template-id', type=int)
    model_command = commands.add_parser('model')
    model_command.add_argument('spec')
    model_command.add_argument('--out', required=True)
    prefab_command = commands.add_parser('export-whitebox')
    prefab_command.add_argument('input')
    prefab_command.add_argument('--template-id', required=True,type=int)
    prefab_command.add_argument('--out',required=True)
    args = parser.parse_args(argv)
    if args.operation == 'build':
        result = build(args.spec, args.out)
    elif args.operation == 'pixel-art':
        from scene_pixel_art import build as pixel_art
        result = pixel_art(args.image, args.out, width=args.width, height=args.height, scale=args.scale,
                           plane=args.plane, alpha_threshold=args.alpha_threshold, origin=args.origin,
                           blocks_kind=args.blocks, colors=args.colors)
    elif args.operation == 'model':
        result = model(args.spec, args.out)
    elif args.operation == 'unpack':
        result = unpack(args.input, args.out, args.template_id)
    elif args.operation == 'catalogue':
        result = capture_catalogue(args.sample, args.out, args.version, args.mode)
    elif args.operation == 'inspect':
        result = inspect(args.input, args.terrain_id)
    elif args.operation == 'preview' and args.template_id is not None:
        result = preview(args.input, args.template_id, args.out)
    elif args.operation == 'preview':
        from scene_preview import preview as preview_scene
        result = preview_scene(args.input, args.out, before=args.before)
    else:
        result = export_whitebox(args.input,args.template_id,args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

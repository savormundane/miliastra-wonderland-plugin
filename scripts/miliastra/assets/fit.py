"""Fit and mount budgeted image layers, with an optional software preview."""

from pathlib import Path
import argparse
import json
import math
import random
import re
from typing import Any
from PIL import Image, ImageDraw, ImageChops, ImageStat
from authoring_io import DiagnosticError, read_json, write_json, sha, sha_file, canonical, output_directory, finish
from miliastra.assets.core import ASSET_GENERATOR, open_single_image, rectangle_data
from miliastra.assets.pipeline import lua

MAX_FIT_PIXELS = 262_144


def parameters(spec: object) -> dict[str, Any]:
    """Read fit settings. Schema 1 starts and resumes are deprecated, with removal planned for V2.0.0."""
    allowed = {
        'schema',
        'shapes',
        'budget',
        'work',
        'seed',
        'alpha_min',
        'target_error',
        'regions',
        'anchor',
        'gia',
        'max_controls',
    }
    version = spec.get('schema') if isinstance(spec, dict) else None
    if version == 2:
        allowed.update(('max_total_controls', 'mount', 'motion', 'gia_mode'))
    if (
        not isinstance(spec, dict)
        or set(spec) - allowed
        or type(version) != int
        or version != 2
    ):
        if version == 1:
            raise ValueError('assets fit 的 schema 1 配置已停用，请改用 schema 2；旧检查点里的图元可以用 --initial 导入')
        from authoring_io import field_problems
        problem = field_problems(spec, sorted(allowed)) if isinstance(spec, dict) else '须是 JSON 对象'
        raise ValueError('拟合配置须是 schema 2' + (f'；{problem}' if problem else ''))
    cfg = dict(
        shapes=['rect', 'ellipse', 'circle', 'line'],
        budget=100,
        work=2000,
        seed=0,
        alpha_min=1,
        target_error=0,
        regions=[],
        anchor=[0, 0],
        gia=False,
        max_controls=10000,
    )
    cfg.update({k: v for k, v in spec.items() if k != 'schema'})
    if (
        not isinstance(cfg['shapes'], list)
        or not cfg['shapes']
        or len(set(cfg['shapes'])) != len(cfg['shapes'])
        or set(cfg['shapes']) - {'rect', 'ellipse', 'circle', 'line'}
    ):
        raise ValueError('Select unique rect, ellipse, circle, line shapes')
    if type(cfg['gia']) != bool:
        raise ValueError('gia must be boolean')
    if 'gia_mode' in cfg and (cfg['gia_mode'] not in ('beyond', 'classic') or not cfg['gia']):
        raise ValueError('gia_mode 只能是 beyond 或 classic，且需同时设 gia=true')
    for key, low, high in [
        ('budget', 1, 10000),
        ('work', 1, 1000000),
        ('seed', 0, 2**32 - 1),
        ('alpha_min', 1, 255),
        ('max_controls', 0 if version == 2 else 1, 262144),
    ]:
        if type(cfg[key]) != int or not low <= cfg[key] <= high:
            raise ValueError('Invalid bounded integer: ' + key)
    if (
        type(cfg['target_error']) not in (int, float)
        or not math.isfinite(cfg['target_error'])
        or not 0 <= cfg['target_error'] <= 1
    ):
        raise ValueError('target_error must be normalized RGBA MSE in [0,1]')
    if not isinstance(cfg['regions'], list) or any(
        not isinstance(b, list) or len(b) != 4 or any(type(x) != int for x in b)
        for b in cfg['regions']
    ):
        raise ValueError(
            'regions must contain integer [left,top,right,bottom] boxes, exclusive end'
        )
    if (
        not isinstance(cfg['anchor'], list)
        or len(cfg['anchor']) != 2
        or any(type(x) not in (int, float) or not math.isfinite(x) for x in cfg['anchor'])
    ):
        raise ValueError('anchor must contain two finite pixel coordinates')
    if version == 2:
        cfg['schema'] = 2
        if 'motion' in cfg and ('mount' not in cfg or not isinstance(cfg['motion'], dict)):
            raise ValueError('分层动画需要 motion 对象和 mount 挂载配置。')
        total = cfg.get('max_total_controls')
        if 'max_total_controls' in cfg and (type(total) != int or total < 0):
            raise ValueError('max_total_controls 须为非负整数')
        if 'mount' in cfg:
            from miliastra.assets.fit_mount import check_mount_budget

            check_mount_budget(spec.get('max_total_controls', spec.get('max_controls')))
            mount = cfg['mount']
            if (
                not isinstance(mount, dict)
                or set(mount) - {'circle_image_id', 'textbox_template_index', 'max_bytes'} not in (
                    {'template_index', 'width', 'height'},
                    {'gil', 'sha256', 'template', 'control', 'width', 'height'},
                )
                or any(type(mount[key]) is not int or mount[key] <= 0 for key in ('width', 'height'))
            ):
                raise ValueError('mount 须指定模板索引或一份关卡的摘要和模板、控件，并给出正整数宽高')
            if 'circle_image_id' in mount and (type(mount['circle_image_id']) is not int
                                              or not 0 < mount['circle_image_id'] <= 0x7fffffff):
                raise ValueError('mount.circle_image_id 须为关卡已确认的圆形图片资源正整数 ID。')
            if 'template_index' in mount and (
                type(mount['template_index']) is not int or not 0 < mount['template_index'] <= 0x7fffffff
            ):
                raise ValueError('mount requires a positive template index within int32 range')
            if 'textbox_template_index' in mount and (
                type(mount['textbox_template_index']) is not int or not 0 < mount['textbox_template_index'] <= 0x7fffffff
            ):
                raise ValueError('mount.textbox_template_index 须为当前关卡的文本框模板正整数索引。')
            if 'max_bytes' in mount and (type(mount['max_bytes']) is not int or mount['max_bytes'] <= 0):
                raise ValueError('mount.max_bytes 须为单个文本框可用的正整数 UTF-8 字节数。')
            if 'gil' in mount and (
                not isinstance(mount['gil'], str) or not mount['gil'].strip()
                or not isinstance(mount['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', mount['sha256'])
            ):
                raise ValueError('mount.gil 需要关卡文件路径及其 SHA-256')
            if 'gil' in mount and mount['template'] is None:
                raise ValueError('mount.template 须指定已有图片模板')
    return cfg


def paint(size, shape, *, cropped=False):
    if (
        not isinstance(shape, dict)
        or set(shape) != {'kind', 'box', 'color'}
        or shape['kind'] not in ('rect', 'ellipse', 'circle', 'line')
    ):
        raise ValueError('Unknown primitive contract')
    b, c = shape['box'], shape['color']
    if (
        not isinstance(b, list)
        or len(b) != 4
        or any(type(x) != int for x in b)
        or not (0 <= b[0] < b[2] <= size[0] and 0 <= b[1] < b[3] <= size[1])
    ):
        raise ValueError('Primitive outside image bounds')
    if (
        not isinstance(c, list)
        or len(c) != 4
        or any(type(x) != int or not 0 <= x <= 255 for x in c)
    ):
        raise ValueError('RGBA channels must be bytes')
    if shape['kind'] == 'circle' and b[2] - b[0] != b[3] - b[1]:
        raise ValueError('Circle needs a square box')
    if shape['kind'] == 'line' and min(b[2] - b[0], b[3] - b[1]) != 1:
        raise ValueError('Only axis-aligned one-pixel lines are calibrated here')
    width, height = b[2] - b[0], b[3] - b[1]
    layer = Image.new('RGBA', (width, height) if cropped else size)
    draw = ImageDraw.Draw(layer)
    bounds = (0, 0, width - 1, height - 1) if cropped else (b[0], b[1], b[2] - 1, b[3] - 1)
    if shape['kind'] in ('rect', 'line'):
        draw.rectangle(bounds, fill=tuple(c))
    else:
        draw.ellipse(bounds, fill=tuple(c))
    return layer


def render(size, shapes):
    image = Image.new('RGBA', size)
    for shape in shapes:
        image.alpha_composite(paint(size, shape, cropped=True), dest=tuple(shape['box'][:2]))
    return image


def error(image, target):
    return sum(
        ImageStat.Stat(ImageChops.difference(image.convert('RGBa'), target.convert('RGBa'))).sum2
    ) / (image.width * image.height * 4 * 255**2)


def fit(image, cfg, binding, state=None, steps=None, initial=None):
    """Each work unit is one evaluated proposal. Resume preserves the exact RNG stream."""
    if cfg.get('schema') == 2:
        from miliastra.assets.fit_residual import fit as fit_v2

        return fit_v2(image, cfg, binding, state, steps, initial)
    size = image.size
    if size[0] * size[1] > MAX_FIT_PIXELS:
        raise ValueError(f'Fit input exceeds {MAX_FIT_PIXELS} pixels; preprocess explicitly')
    regions = cfg['regions'] or [[0, 0, *size]]
    if any(not (0 <= l < r <= size[0] and 0 <= t < b <= size[1]) for l, t, r, b in regions):
        raise ValueError('Region outside image')
    region_mask = Image.new('L', size)
    draw = ImageDraw.Draw(region_mask)
    for l, t, r, b in regions:
        draw.rectangle((l, t, r - 1, b - 1), fill=255)
    silhouette = image.getchannel('A').point(lambda a: 255 if a >= cfg['alpha_min'] else 0)
    allowed = ImageChops.multiply(silhouette, region_mask)
    points = [(i % size[0], i // size[0]) for i, a in enumerate(allowed.getdata()) if a]
    rng = random.Random(cfg['seed'])
    shapes = list(initial or [])
    done = 0
    image_so_far = render(size, shapes)
    current = error(image_so_far, image)
    history = [current]
    if len(shapes) > cfg['budget']:
        raise ValueError('Initial primitives exceed budget')
    if state is not None:
        if state.get('schema') != 1 or state.get('binding') != binding:
            raise ValueError('Resume input/configuration digest mismatch')
        checksum = state.get('sha256')
        body = {k: v for k, v in state.items() if k != 'sha256'}
        if checksum != sha(canonical(body).encode()):
            raise ValueError('Resume state checksum mismatch')
        shapes = state['shapes']
        image_so_far = render(size, shapes)
        done = state['work_done']
        if type(done) != int or not 0 <= done <= cfg['work'] or len(shapes) > cfg['budget']:
            raise ValueError('Invalid resume work/budget')
        current = error(image_so_far, image)
        history = state['errors']
        if (
            not history
            or current != history[-1]
            or any(b >= a for a, b in zip(history, history[1:]))
        ):
            raise ValueError('Invalid resume error history')
        rng.setstate((state['rng'][0], tuple(state['rng'][1]), state['rng'][2]))
    limit = cfg['work'] if steps is None else min(cfg['work'], done + steps)
    if steps is not None and (type(steps) != int or steps <= 0):
        raise ValueError('steps must be positive')
    while done < limit and current > cfg['target_error'] and points:
        # Global proposals alternate with local refinements of the last accepted primitive.
        local = bool(shapes) and (done % 3 == 2 or len(shapes) >= cfg['budget'])
        x, y = rng.choice(points)
        kind = rng.choice(cfg['shapes'])
        scale = max(1, round(max(size) * (1 - done / cfg['work']) / 2))
        w = rng.randint(1, min(scale, size[0]))
        h = rng.randint(1, min(scale, size[1]))
        if kind == 'circle':
            w = h = min(w, h)
        if kind == 'line':
            if rng.randrange(2):
                w = 1
            else:
                h = 1
        left = max(0, min(size[0] - w, x - w // 2))
        top = max(0, min(size[1] - h, y - h // 2))
        box = [left, top, min(size[0], left + w), min(size[1], top + h)]
        color = list(image.getpixel((x, y)))
        prefix = shapes
        if local:
            old = shapes[-1]
            kind = old['kind']
            box = old['box'][:]
            color = old['color'][:]
            prefix = shapes[:-1]
            move = rng.choice((-1, 1))
            axis = rng.randrange(2)
            if 0 <= box[axis] + move and box[axis + 2] + move <= size[axis]:
                box[axis] += move
                box[axis + 2] += move
            color = list(image.getpixel(((box[0] + box[2] - 1) // 2, (box[1] + box[3] - 1) // 2)))
        proposal = {'kind': kind, 'box': box, 'color': color}
        done += 1
        if local:
            old_coverage = paint(size, shapes[-1]).getchannel('A').point(lambda a: 255 if a else 0)
            if ImageChops.subtract(old_coverage, region_mask).getbbox():
                continue
        layer = paint(size, proposal)
        coverage = layer.getchannel('A').point(lambda a: 255 if a else 0)
        if ImageChops.subtract(coverage, allowed).getbbox():
            continue
        base = render(size, prefix) if local else image_so_far
        candidate = Image.alpha_composite(base, layer)
        score = error(candidate, image)
        if score < current:
            shapes = prefix + [proposal]
            image_so_far = candidate
            current = score
            history.append(score)
    result = {
        'schema': 1,
        'binding': binding,
        'shapes': shapes,
        'work_done': done,
        'errors': history,
        'rng': rng.getstate(),
    }
    result['sha256'] = sha(canonical(result).encode())
    return result, image_so_far


def refinement(image, preview):
    """Report alpha losses and the worst regions in source-image coordinates."""
    foreground = image.getchannel('A').point(lambda value: 255 if value else 0)
    fitted = preview.getchannel('A').point(lambda value: 255 if value else 0)
    difference = ImageChops.difference(image.convert('RGBa'), preview.convert('RGBa'))
    edge = math.ceil(max(image.size) / 8)
    regions = []
    for top in range(0, image.height, edge):
        for left in range(0, image.width, edge):
            right, bottom = min(left + edge, image.width), min(top + edge, image.height)
            box = (left, top, right, bottom)
            squared_error = sum(ImageStat.Stat(difference.crop(box)).sum2)
            if squared_error:
                error = squared_error / ((right - left) * (bottom - top) * 4 * 255**2)
                regions.append({'box': list(box), 'error': error})
    regions.sort(key=lambda row: -row['error'])
    return {
        'lost_foreground_pixels': ImageChops.subtract(foreground, fitted).histogram()[255],
        'spill_pixels': ImageChops.subtract(fitted, foreground).histogram()[255],
        'worst_regions': regions[:5],
    }


def build(
    source: str | Path,
    spec_path: str | Path,
    out: str | Path,
    resume: str | Path | None = None,
    steps: int | None = None,
    initial: str | Path | None = None,
    *,
    preview: bool = False,
) -> dict[str, Any]:
    if resume and initial:
        raise ValueError('Choose resume or initial, not both')
    source = Path(source).resolve()
    sp = Path(spec_path).resolve()
    configuration = sp.read_bytes()
    cfg = parameters(json.loads(configuration.decode('utf-8-sig')))
    mount = cfg.pop('mount', None)
    if preview and not mount:
        raise DiagnosticError('asset.preview_mount_required', '需要在制作配置中填写 mount 和控件预算，才能运行挂载 Lua 并显示素材。')
    motion = cfg.pop('motion', None)
    inputs = {str(sp): sha(configuration)}
    gil_binding = None
    if mount and 'gil' in mount:
        from miliastra.assets.fit_mount import bind_gil

        mount, gil_binding = bind_gil(mount, sp.parent, inputs, (motion or {}).get('container_template_index'))
    layers = [{'name': 'image', 'source': source.name}]
    source_json = None
    if source.suffix.lower() == '.json':
        inputs[str(source)] = sha_file(source)
        source_json = read_json(source)
        if isinstance(source_json, dict) and 'layers' in source_json:
            if (set(source_json) != {'schema', 'layers'} or type(source_json['schema']) is not int
                    or source_json['schema'] != 1 or not isinstance(source_json['layers'], list)
                    or not source_json['layers']):
                raise ValueError('Expected schema 1 layers manifest')
            layers = source_json['layers']
    names = set()
    items = []
    imported = {}
    native = {}
    rows = {}
    for layer in layers:
        if (
            not isinstance(layer, dict) or set(layer) not in (
                {'name', 'source'}, {'name', 'source', 'canvas'}, {'name', 'source', 'render'})
            or not isinstance(layer['source'], str)
            or not isinstance(layer['name'], str)
            or not layer['name'].isascii()
            or not layer['name'].replace('-', '').replace('_', '').isalnum()
            or layer['name'] in names
        ):
            raise ValueError('Unique simple layer names required')
        names.add(layer['name'])
        path = (source.parent / layer['source']).resolve()
        if not path.is_relative_to(source.parent):
            raise ValueError('Layer dependency outside source directory')
        if str(path) not in inputs:
            inputs[str(path)] = sha_file(path)
        if 'render' in layer and (layer['render'] != 'rgba-rows' or not mount
                or 'textbox_template_index' not in mount or path.suffix.lower() not in ('.png', '.json')
                or cfg['gia'] or resume or initial or steps is not None or cfg['regions']):
            raise ValueError('render="rgba-rows" 需要 PNG 或图形源及 mount.textbox_template_index。文本层直接编码，请移除拟合续算、局部区域及 GIA 输出设置。')
        if path.suffix.lower() == '.json':
            shapes = source_json if path == source else read_json(path)
            if isinstance(shapes, dict) and shapes.get('format') == 'geimg-shapes':
                from miliastra.assets.fit_geimg import native_ellipses, rasterize

                if 'render' in layer:
                    raise ValueError('GEIMG 图层请使用图片模板。')
                image = rasterize(shapes, layer.get('canvas'), MAX_FIT_PIXELS)
                source_format = 'geimg-shapes-v1'
                if (mount and 'circle_image_id' in mount and not cfg['gia']
                        and not (resume or initial or steps is not None or cfg['regions'])):
                    geometry = native_ellipses(shapes, image.size)
                    if geometry is not None:
                        native[layer['name']] = geometry
            else:
                from miliastra.assets.pipeline import procedural

                if 'canvas' in layer:
                    raise ValueError('图形源在 size 字段指定画布，无需在图层重复填写 canvas。')
                image = procedural(shapes, max_pixels=MAX_FIT_PIXELS)
                source_format = 'miliastra-shapes-v1'
            imported[layer['name']] = {'source_format': source_format, 'source_shapes': len(shapes['shapes']),
                                       'raster_canvas': list(image.size)}
        else:
            if 'canvas' in layer:
                raise ValueError('PNG 图层直接使用图片尺寸，canvas 只用于 GEIMG 图元。')
            with open_single_image(path, MAX_FIT_PIXELS) as im:
                image = im.convert('RGBA')
        if 'render' in layer:
            from miliastra.assets.pipeline import EXACT_MAX_PIXELS, compile_grid

            scale = min(mount['width'] / image.width, mount['height'] / image.height)
            grid = tuple(max(1, round(side * scale)) for side in image.size)
            if math.prod(grid) > EXACT_MAX_PIXELS:
                raise ValueError('彩色文本行的显示网格最多 65,536 个像素，请减小挂载宽高。')
            settings = {'text_mode': 'rgba-rows-v1', 'columns': 64, 'max_bytes': mount.get('max_bytes', 4096)}
            raster, data, _ = compile_grid(image, grid, 'text', settings)
            if image.getchannel('A').getbbox() and not data['tiles']:
                raise ValueError(f'图层 {layer["name"]} 在显示尺寸中丢失全部可见像素，请提高挂载宽高。')
            rows[layer['name']] = (raster, data, settings)
        items.append((layer['name'], image, inputs[str(path)]))
    if mount and len({image.size for _, image, _ in items}) != 1:
        raise ValueError('Mounted layers must use the same source canvas')
    if motion is not None:
        from miliastra.assets.fit_mount import layer_motion

        mount['motion'] = layer_motion(motion, [name for name, _, _ in items])
    if mount:
        indices = [mount['template_index']]
        if 'textbox_template_index' in mount:
            indices.append(mount['textbox_template_index'])
        if motion and 'container_template_index' in motion:
            indices.append(motion['container_template_index'])
        if len(indices) != len(set(indices)):
            raise ValueError('图片、文本框和动画空容器须使用各自的模板索引。')
    previous = read_json(resume) if resume else {}
    seed_data = read_json(initial) if initial else {}
    for extra in (resume, initial):
        if extra:
            inputs[str(Path(extra).resolve())] = sha_file(extra)
    initial_data = previous.get('initial_data', {}) if resume else seed_data
    version = cfg.get('schema', 1)
    count = len(items)
    total = cfg.get('max_total_controls', cfg['max_controls'])
    quotas = [cfg['max_controls']] * count
    groups = [0] * count
    if version == 2:
        fixed = {i: len(native[name]['ellipses']) for i, (name, _, _) in enumerate(items) if name in native}
        fixed.update({i: len(rows[name][1]['tiles']) for i, (name, _, _) in enumerate(items) if name in rows})
        visible = [i for i, (_, image, _) in enumerate(items)
                   if (fixed[i] if i in fixed else image.getchannel('A').getbbox())]
        if motion and 'container_template_index' in motion:
            for i in visible:
                groups[i] = int(items[i][0] in motion['tracks'])
        available = total - sum(groups) - sum(fixed.values())
        fitted = [i for i in visible if i not in fixed]
        if available < len(fitted) or any(fixed.get(i, 1) + groups[i] > cfg['max_controls'] for i in visible):
            if fixed or any(groups):
                required = sum(fixed.values()) + sum(groups) + len(fitted)
                raise ValueError(f'素材至少需要 {required} 个控件，包含图元、文本框及运动层容器，请核对总预算和各层预算。')
            raise ValueError('每个可见图层至少需要一个新增控件。请合并图层或重新分配当前界面的剩余预算。')
        quotas = [0] * count
        for i, controls in fixed.items():
            quotas[i] = controls
        for order, index in enumerate(fitted):
            share = available // len(fitted) + (order < available % len(fitted))
            quotas[index] = min(cfg['max_controls'] - groups[index], share)
    binding = sha(
        canonical(
            {
                'source': inputs[str(source)],
                'layers': [(n, d) for n, _, d in items],
                'config': cfg,
                'initial': initial_data,
                **({'image_quotas': quotas} if any(groups) or native or rows else {}),
            }
        ).encode()
    )
    if resume and (
        previous.get('schema') != version
        or previous.get('binding') != binding
        or set(previous.get('layers', {})) != names
    ):
        raise ValueError('Resume input/configuration digest mismatch or missing layer state')
    if initial and (
        seed_data.get('schema') not in (1, 2) or set(seed_data.get('layers', {})) != names
    ):
        raise ValueError('Initial state needs matching layer names')
    with output_directory(out) as stage:
        states = {}
        catalog = []
        composite = None
        if len(items) > 1 and len({image.size for _, image, _ in items}) == 1:
            composite = Image.new('RGBA', items[0][1].size)
        for i, (name, image, digest) in enumerate(items):
            dest = stage / name
            dest.mkdir()
            if name in rows:
                from miliastra.assets.rich_rows import data_lua

                raster, data, settings = rows[name]
                controls = len(data['tiles'])
                text_bytes = sum(len(tile['text'].encode('utf-8')) for tile in data['tiles'])
                payload = data_lua(data['tiles'], source_size=image.size, grid_size=raster.size)
                (dest / 'data.lua').write_text(payload, encoding='utf-8', newline='\n')
                raster.save(dest / 'preview.png')
                if composite is not None:
                    composite.alpha_composite(raster.resize(image.size, Image.Resampling.NEAREST))
                write_json(dest / 'asset.json', {
                    'schema': 1, 'generator': ASSET_GENERATOR, 'target': 'text', 'data': data,
                    'source_sha256': digest, 'source_size': list(image.size), 'grid_size': list(raster.size),
                    'parameters': settings, 'control_budget': {'limit': quotas[i]},
                    'controls': controls, 'text_utf8_bytes': text_bytes,
                })
                catalog.append({'name': name, 'path': name + '/asset.json', 'target': 'text', **imported.get(name, {}),
                                'primitives': controls, 'controls': controls, 'container_controls': groups[i],
                                'control_budget': quotas[i], 'text_utf8_bytes': text_bytes,
                                'lua_utf8_bytes': len(payload.encode('utf-8')), 'target_reached': None,
                                'stop_reason': 'display_pixels_encoded', 'error': None,
                                'preview': 'encoded RGBA reference; font rendering requires runtime preview'})
                continue
            if name in native:
                geometry = native[name]
                controls = len(geometry['ellipses'])
                data = {'w': image.width, 'h': image.height, **geometry}
                (dest / 'data.lua').write_text('return ' + lua(data) + '\n', encoding='utf-8')
                image.save(dest / 'preview.png')
                if composite is not None:
                    composite.alpha_composite(image)
                record = {'schema': 2, 'generator': ASSET_GENERATOR, 'target': 'native-ellipses',
                          'grid_size': list(image.size), 'controls': controls, 'data': data,
                          'control_budget': {'limit': quotas[i]}}
                write_json(dest / 'asset.json', record)
                catalog.append({'name': name, 'path': name + '/asset.json', 'target': record['target'],
                                'controls': controls, 'primitives': controls, **imported[name],
                                'container_controls': groups[i], 'control_budget': quotas[i],
                                'lua_utf8_bytes': (dest / 'data.lua').stat().st_size,
                                'stop_reason': 'source_geometry_preserved', 'target_reached': None,
                                'error': None, 'preview': 'rasterized source geometry'})
                continue
            layer_cfg = {**cfg, 'max_controls': quotas[i]} if version == 2 else cfg
            previous_layer = previous.get('layers', {}).get(name)
            state, raster = fit(
                image,
                layer_cfg,
                binding,
                previous_layer,
                steps,
                seed_data.get('layers', {}).get(name, {}).get('shapes'),
            )
            states[name] = state
            data = rectangle_data(raster)
            if mount and not data['rects'] and image.getchannel('A').getbbox():
                raise ValueError(f'拟合未保留 {name} 的前景。请调整预算或透明度阈值后重试。')
            if len(data['rects']) > quotas[i]:
                raise ValueError(
                    'Lowered rectangle controls exceed max_controls; no output committed'
                )
            record = {
                'schema': 1,
                'size': list(image.size),
                'coordinate_space': 'top_left_pixels',
                'anchor': cfg['anchor'],
                'source_sha256': digest,
                **imported.get(name, {}),
                'config': cfg,
                'binding': binding,
                'primitives': state['shapes'],
                'primitive_count': len(state['shapes']),
                'rectangle_controls': len(data['rects']),
                'error': state['errors'][-1],
                'error_history': state['errors'],
                'work_done': state['work_done'],
                'preview': 'software reconstruction',
                'editor': 'not_checked',
                'host': 'not_checked',
            }
            reached = record['error'] <= cfg['target_error']
            if version == 2:
                stop_reason = state['stop_reason']
            elif reached:
                stop_reason = 'target_reached'
            elif state['work_done'] == cfg['work']:
                stop_reason = 'work_exhausted'
            elif (
                steps is not None
                and state['work_done'] == (previous_layer or {}).get('work_done', 0) + steps
            ):
                stop_reason = 'step_limit'
            else:
                stop_reason = 'no_allowed_pixels'
            quality = {
                'target_error': cfg['target_error'],
                'target_reached': reached,
                'stop_reason': stop_reason,
            }
            record.update(quality)
            raster.save(dest / 'preview.png')
            if composite is not None:
                composite.alpha_composite(raster)
            write_json(
                dest / 'asset.json',
                {
                    'schema': 1,
                    'generator': ASSET_GENERATOR,
                    'target': 'rectangles',
                    'grid_size': list(image.size),
                    'controls': len(data['rects']),
                    'parameters': {'max_controls': quotas[i]},
                    'data': data,
                },
            )
            if cfg['gia']:
                from miliastra.native.assets import export_rectangles

                from miliastra.native.ui_gia import convert_mode

                gia = export_rectangles(data, cfg['anchor'], name)
                (dest / 'asset.gia').write_bytes(convert_mode(gia, cfg.get('gia_mode', 'beyond')))
            (dest / 'data.lua').write_text(
                'return '
                + lua({'w': image.width, 'h': image.height, 'maxRects': len(data['rects']), **data})
                + '\n',
                encoding='utf-8',
            )
            catalog.append(
                {
                    'name': name,
                    'path': name + '/asset.json',
                    'primitives': record['primitive_count'],
                    'controls': record['rectangle_controls'],
                    'error': record['error'],
                    **imported.get(name, {}),
                    **({'container_controls': 1} if groups[i] else {}),
                    **quality,
                }
            )
            if version == 2:
                metrics = dict(
                    control_budget=quotas[i],
                    palette_size=len(data['palette']),
                    lua_utf8_bytes=(dest / 'data.lua').stat().st_size,
                    stats=state['stats'],
                    refinement=refinement(image, raster),
                )
                record.update(schema=2, cost_history=state['history'], **metrics)
                catalog[-1].update(metrics)
            write_json(dest / 'primitives.json', record)
        used = sum(r['controls'] for r in catalog) + sum(groups)
        if version == 2 and used > total:
            raise ValueError('Total control budget exceeded')
        checkpoint = {'schema': version, 'binding': binding, 'layers': states}
        if initial_data:
            checkpoint['initial_data'] = initial_data
        if not native and not rows:
            write_json(stage / 'state.json', checkpoint)
        unmet_layers = [r['name'] for r in catalog if r['target_reached'] is False]
        quality = {
            'status': 'failed' if unmet_layers else 'passed',
            'target_error': cfg['target_error'],
            'target_reached': not unmet_layers,
            'unmet_layers': unmet_layers,
        }
        if native or rows:
            quality['unmeasured_layers'] = [name for name, _, _ in items if name in native or name in rows]
            if not unmet_layers:
                quality.update(status='source_geometry_preserved' if len(native) == count else 'not_checked',
                               target_reached=None)
        summary = {'schema': version, 'layers': catalog, 'binding': binding, 'quality': quality}
        if composite is not None:
            composite.save(stage / 'preview.png')
            summary['composite_preview'] = 'preview.png'
        if version == 2:
            summary.update(
                max_total_controls=total,
                total_controls=used,
                total_lua_utf8_bytes=sum(r['lua_utf8_bytes'] for r in catalog),
                budget_kind='tool delivery budget; not platform limit',
            )
        if mount:
            from miliastra.assets.fit_mount import deliver

            summary['mount'] = deliver(stage, catalog, mount, inputs, control_budget=total,
                                       gil_binding=gil_binding)
        rendered = {}
        if preview:
            from miliastra.assets.fit_mount import render_mounted_asset

            actual = render_mounted_asset(stage, summary['mount'])
            rendered = {'status': actual['status'], 'asset_preview': actual}
            summary.update(rendered)
        write_json(stage / 'catalog.json', summary)
        return finish(
            stage,
            inputs,
            kind='asset-fit',
            binding=binding,
            layers=catalog,
            quality=quality,
            **rendered,
            **({'composite_preview': summary['composite_preview']} if composite is not None else {}),
            **({'mount': summary['mount']} if mount else {}),
            editor='not_checked',
            host='not_checked',
        )


def main(argv=None):
    p = argparse.ArgumentParser(description='把图片拟合成界面图元')
    p.add_argument('source')
    p.add_argument('--spec', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--resume')
    p.add_argument('--initial')
    p.add_argument('--steps', type=int)
    p.add_argument('--preview', action='store_true', help='随素材交付运行挂载 Lua 的预览图')
    a = p.parse_args(argv)
    result = build(a.source, a.spec, a.out, a.resume, a.steps, a.initial, preview=a.preview)
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result.get('status') == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())

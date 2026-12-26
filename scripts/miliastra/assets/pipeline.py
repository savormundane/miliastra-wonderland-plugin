"""Unified native static asset generation; no external fitter process is launched."""
from pathlib import Path
import argparse, hashlib, json, math, sys, tempfile
from authoring_io import commit_output, DiagnosticError, inventory, sha_file, output_directory, write_json, finish, missing_input, require_new_output
from miliastra.assets.core import ASSET_GENERATOR, EDITOR_GROUP_CONTROLS, PLAYER_SCREEN_CONTROLS

MAX_SOURCE_PIXELS = 16_777_216
MAX_GRID_PIXELS = 1_048_576
ADAPTIVE_MAX_SIDE = 256
ADAPTIVE_MAX_CONTROLS = 2048
EXACT_MAX_PIXELS = 65536
EXACT_MAX_CONTROLS = 16384
CONTOUR_MAX_SIDE = 128
CONTOUR_MAX_CONTROLS = 512
TRIAL_CONTROLS = 96
_DEFAULT_ALPHA = object()


def available_controls(max_controls, context):
    """Compute the headroom per visible copy. An editor group applies only if supplied."""
    if max_controls is not None and (type(max_controls) is not int or not 0 <= max_controls <= PLAYER_SCREEN_CONTROLS):
        raise ValueError(f'max_controls 应是 0 到 {PLAYER_SCREEN_CONTROLS} 之间可分给每份素材的控件数。')
    if context is None:
        return {'limit': max_controls}
    if not isinstance(context, dict) or 'screen_used' not in context or context.keys() - {'screen_used', 'screen_budget', 'group_used', 'reserve', 'instances'}:
        raise ValueError('control_context 需要 screen_used，可选 screen_budget、group_used、reserve、instances。')
    occupancy = {'reserve': 0, 'instances': 1, **context}
    if any(type(v) is not int or v < 0 for v in occupancy.values()) or occupancy['instances'] < 1:
        raise ValueError('占用及预留数量应为非负整数，同屏份数至少为 1。')
    screen_budget = occupancy.get('screen_budget', PLAYER_SCREEN_CONTROLS)
    if screen_budget > PLAYER_SCREEN_CONTROLS:
        raise ValueError(f'界面的自定总预算不能超过单屏上限 {PLAYER_SCREEN_CONTROLS}。')
    if occupancy['screen_used'] > PLAYER_SCREEN_CONTROLS or occupancy.get('group_used', 0) > EDITOR_GROUP_CONTROLS:
        raise ValueError('已有占用超过对应的官方上限。请核对屏幕或控件组的占用数。')
    free = screen_budget - occupancy['screen_used']
    if 'group_used' in occupancy:
        free = min(free, EDITOR_GROUP_CONTROLS - occupancy['group_used'])
    per_copy = max(0, free - occupancy['reserve']) // occupancy['instances']
    return {'limit': per_copy if max_controls is None else min(per_copy, max_controls), 'context': occupancy}

def positive(value,name,maximum=None):
    if type(value)!=int or value<1 or (maximum is not None and value>maximum):
        raise ValueError(name+' must be a positive integer'+(' <= '+str(maximum) if maximum else ''))

def display_dimensions(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError('Display requires width and height')
    for dimension in value:
        positive(dimension, 'display dimension')
    if math.prod(value) > MAX_SOURCE_PIXELS:
        raise ValueError(f'Display exceeds {MAX_SOURCE_PIXELS} pixels')
    return tuple(value)

def procedural(spec, *, max_pixels=1_048_576):
    from PIL import Image, ImageDraw
    if not isinstance(spec,dict) or set(spec)!={'schema','size','shapes'} or type(spec['schema'])!=int or spec['schema']!=1:
        raise ValueError('Shape source requires schema=1, size and shapes only')
    size=spec['size']
    if not isinstance(size,list) or len(size)!=2:raise ValueError('size must be [width,height]')
    for v in size:positive(v,'canvas size',4096)
    if size[0]*size[1] > max_pixels:raise ValueError(f'Canvas exceeds {max_pixels} pixels')
    if not isinstance(spec['shapes'],list) or len(spec['shapes'])>10000:raise ValueError('shapes must contain at most 10000 items')
    canvas=Image.new('RGBA',tuple(size))
    for shape in spec['shapes']:
        if not isinstance(shape,dict):raise ValueError('Each shape must be an object')
        kind=shape.get('kind');required={'kind','box','color'} if kind in ('rect','ellipse') else {'kind','points','color','width'} if kind=='line' else None
        if required is None or set(shape)!=required:raise ValueError('Unknown shape kind or fields')
        color=shape['color']
        if not isinstance(color,list) or len(color)!=4 or any(type(c)!=int or not 0<=c<=255 for c in color):raise ValueError('color must be four integer RGBA channels')
        coordinates=shape['points'] if kind=='line' else shape['box']
        if not isinstance(coordinates,list) or len(coordinates)!=4 or any(type(v)!=int for v in coordinates):raise ValueError('Geometry requires four integer coordinates')
        x0,y0,x1,y1=coordinates
        if not (0<=x0<size[0] and 0<=x1<size[0] and 0<=y0<size[1] and 0<=y1<size[1]):raise ValueError('Geometry outside canvas')
        if kind!='line' and (x1<x0 or y1<y0):raise ValueError('Invalid shape box')
        layer=Image.new('RGBA',tuple(size));draw=ImageDraw.Draw(layer)
        if kind=='rect':draw.rectangle(coordinates,fill=tuple(color))
        elif kind=='ellipse':draw.ellipse(coordinates,fill=tuple(color))
        else:
            positive(shape['width'],'line width',4096)
            draw.line(coordinates,fill=tuple(color),width=shape['width'])
        canvas=Image.alpha_composite(canvas,layer)
    return canvas

def lua(value):
    if isinstance(value,bool):return 'true' if value else 'false'
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        if not math.isfinite(value):raise ValueError('Nonfinite Lua value')
        return str(value)
    if isinstance(value,str):return '"'+value.replace('\\','\\\\').replace('"','\\"').replace('\n','\\n').replace('\r','\\r')+'"'
    if isinstance(value,list):return '{'+','.join(lua(v) for v in value)+'}'
    if isinstance(value,dict):return '{'+','.join('['+lua(k)+']='+lua(v) for k,v in value.items())+'}'
    raise ValueError('Unsupported Lua value')

def lua_payload(asset):
    data = asset['data']
    if asset['target'] == 'rectangles':
        width, height = asset['grid_size']
        return {'w': width, 'h': height, 'maxRects': asset['controls'], **data}
    return {'tiles': [
        {'x': tile['x'], 'y': tile['y'], 'width': tile['width'], 'height': tile['height'],
         'fontSize': tile['font_size'], 'text': tile['text']}
        for tile in data['tiles']
    ]}

def prepare_source(source, *, target='auto', width=None, height=None, step=1, colors=96, alpha_min=_DEFAULT_ALPHA, max_controls=None, columns=64, max_bytes=4096, cell=16, fit='auto', image_format=None, rectangle_mode='grid', text_mode=None):
    from miliastra.assets.core import open_single_image
    if target not in ('auto','rectangles','text'):raise ValueError('Unknown target')
    target='rectangles' if target=='auto' else target
    if alpha_min is _DEFAULT_ALPHA:
        # Older RGBA row reports omitted this parameter and preserved soft alpha.
        alpha_min = 1 if text_mode else 128
    if step is not None:
        positive(step, 'step')
    for name,value,cap in [('colors',colors,256),('alpha_min',alpha_min,255),('columns',columns,None),('max_bytes',max_bytes,None),('cell',cell,None)]:positive(value,name,cap)
    if max_controls is not None and (type(max_controls) is not int or max_controls < 0):
        raise ValueError('max_controls 应为非负整数。')
    if fit not in ('auto','fixed'):raise ValueError('Unknown fit')
    if (width is None)!=(height is None):raise ValueError('width and height must be supplied together')
    if width is not None:
        if step not in (None, 1):raise ValueError('Explicit dimensions cannot be combined with step')
        positive(width,'width');positive(height,'height')
    def grid_size(w,h):
        nonlocal step
        if step is None:
            step = 1
            while ((w + step - 1) // step) * ((h + step - 1) // step) > MAX_GRID_PIXELS:
                step += 1
        size=(width,height) if width is not None else ((w+step-1)//step,(h+step-1)//step)
        if size[0]*size[1]>MAX_GRID_PIXELS:
            raise ValueError(f'Grid {size[0]}x{size[1]} exceeds {MAX_GRID_PIXELS} pixels; increase --step or reduce --width and --height')
        return size
    if width is not None:grid_size(width,height)
    raw = None
    if image_format is None and source.suffix.lower()=='.json':
        raw=source.read_bytes()
        original=hashlib.sha256(raw).hexdigest()
        image=procedural(json.loads(raw))
        size=grid_size(*image.size)
    else:
        original=sha_file(source)
        with open_single_image(source, MAX_SOURCE_PIXELS, formats=[image_format] if image_format else None) as im:
            size=grid_size(*im.size)
            image=im.convert('RGBA')
    parameters = {'step':step,'colors':colors,'alpha_min':alpha_min,'columns':columns,
                  'max_bytes':max_bytes,'cell':cell,'fit':fit,'max_controls':max_controls}
    if text_mode is not None:
        if text_mode != 'rgba-rows-v1' or target != 'text' or math.prod(size) > EXACT_MAX_PIXELS:
            raise ValueError('彩色文本行需要文本控件，网格最多 65,536 像素。')
        parameters['text_mode'] = text_mode
        del parameters['colors']
    if rectangle_mode != 'grid':
        if target != 'rectangles':
            raise ValueError('Rectangle mode requires a rectangle target')
        if ((rectangle_mode == 'exact-rgba-v1' and math.prod(size) <= EXACT_MAX_PIXELS)
                or (rectangle_mode == 'contour-v1' and max(size) <= CONTOUR_MAX_SIDE)):
            del parameters['colors'], parameters['alpha_min']
        elif rectangle_mode != 'adaptive-v1' or max(size) > ADAPTIVE_MAX_SIDE:
            raise ValueError('Invalid rectangle mode or grid size')
        parameters['rectangle_mode'] = rectangle_mode
    return image, size, original, raw, target, parameters


def compile_grid(image, size, target, parameters):
    from PIL import Image
    from miliastra.assets.core import harden, compile_prepared
    if parameters.get('text_mode') == 'rgba-rows-v1' or parameters.get('rectangle_mode') == 'adaptive-v1':
        # Discard low-alpha source pixels before resampling, preserving soft edges above the cutoff.
        threshold = parameters.get('alpha_min', 1)
        if threshold > 1:
            image = image.copy()
            image.putalpha(image.getchannel('A').point([0] * threshold + list(range(threshold, 256))))
    if parameters.get('text_mode') == 'rgba-rows-v1':
        from miliastra.assets.core import display_raster
        from miliastra.assets.rich_rows import encode_rows
        raster = display_raster(image, size)
        data = encode_rows(raster, parameters['columns'], parameters['max_bytes'])
        return raster, data, len(data['tiles'])
    if parameters.get('rectangle_mode') == 'contour-v1':
        from miliastra.assets.core import contour_rectangles, display_raster
        return contour_rectangles(display_raster(image, size), min(parameters['max_controls'] or 256, CONTOUR_MAX_CONTROLS))
    if parameters.get('rectangle_mode') == 'exact-rgba-v1':
        from miliastra.assets.core import display_raster, rectangle_data
        raster = display_raster(image, size)
        data = rectangle_data(raster, limit=min(parameters['max_controls'] or 256, EXACT_MAX_CONTROLS))
        if data is None:
            return None
        # The exported palette has no entries for fully transparent background pixels.
        if raster.getchannel('A').getextrema()[0] == 0:
            raster = raster.copy()
            raster.paste((0, 0, 0, 0), mask=raster.getchannel('A').point([255] + [0] * 255))
        return raster, data, len(data['rects'])
    if parameters.get('rectangle_mode') == 'adaptive-v1':
        from miliastra.assets.core import adaptive_rectangles
        resized = image.convert('RGBa').resize(size, Image.Resampling.BOX).convert('RGBA')
        return adaptive_rectangles(resized, min(parameters['max_controls'] or 256, ADAPTIVE_MAX_CONTROLS),
                                   parameters['colors'])
    resized = image.convert('RGBa').resize(size, Image.Resampling.BOX).convert('RGBA')
    return compile_prepared(harden(resized, parameters['alpha_min']), target, parameters['colors'],
                            parameters['columns'], parameters['max_bytes'], parameters['cell'], parameters['fit'])


def _loses_all_foreground(has_foreground: bool, controls: int) -> bool:
    return has_foreground and controls == 0


def candidate_is_usable(candidate, has_foreground: bool) -> bool:
    return (candidate['within_budget'] is not False
            and candidate['within_quality'] is not False
            and not _loses_all_foreground(has_foreground, candidate['controls']))


def generate(source, output, *, from_preview=None, candidate=None, template_index=None, preview=False, **options):
    from miliastra.assets.core import harden
    output=Path(output).resolve()
    require_new_output(output)
    if preview and template_index is None:
        raise DiagnosticError('asset.preview_mount_required', '请填写选中候选对应的图片或文本框模板索引 template_index，再请求挂载预览。')
    selection=None
    if (from_preview is None)!=(candidate is None):
        raise ValueError('--from-preview and --candidate must be used together')
    if from_preview is not None:
        if options:raise ValueError('Candidate parameters cannot be combined with generation overrides')
        from_preview=Path(from_preview).resolve()
        report_raw=from_preview.read_bytes()
        preview_report=json.loads(report_raw.decode('utf-8-sig'))
        if not isinstance(preview_report,dict) or preview_report.get('schema')!=1 or preview_report.get('kind')!='asset-preview':
            raise ValueError('Expected an assets preview report')
        matches=[row for row in preview_report['candidates'] if row['name']==candidate]
        if len(matches)!=1:raise ValueError(f'Expected an exact preview candidate name: {candidate}')
        row=matches[0]
        if row['within_budget'] is False or row.get('within_quality') is False:
            raise ValueError(f'Preview candidate {candidate} exceeds a declared constraint')
        options=row['parameters']
        source=source or preview_report.get('source')
        selection={'candidate':candidate,'preview_sha256':hashlib.sha256(report_raw).hexdigest()}
    if source is None:raise ValueError('Provide SOURCE or use a preview report that records its source')
    source=Path(source).resolve()
    image, size, original, raw, target, parameters = prepare_source(source, **options)
    display_size = display_dimensions(preview_report.get('display_size', size)) if selection else size
    # Older reviews also store the user limit here. RGBA candidate parameters
    # may instead record the algorithm's search limit, even for an unbound trial.
    budget = (preview_report['checks']['budget'] if selection else {'limit': parameters['max_controls']})
    limit = budget['limit']
    if template_index is not None:
        from miliastra.assets.fit_mount import check_mount_budget
        check_mount_budget(limit)
        positive(template_index, 'template_index', 0x7fffffff)
        if target == 'text' and 'text_mode' not in parameters:
            raise ValueError('直接挂载文本模板请选择试算中的彩色文本行（rgba-rows）候选。')
    if selection is not None and original!=preview_report['source_sha256']:
        raise ValueError('Preview source digest differs; preview this input before generating')
    source_size = list(image.size)
    source_kind = 'shapes' if raw is not None else 'image'
    has_foreground = image.getchannel(3).getbbox() is not None
    if 'rectangle_mode' not in parameters and 'text_mode' not in parameters:
        image = harden(image, parameters['alpha_min'])
    compiled = compile_grid(image, size, target, parameters)
    if compiled is None:
        raise ValueError('逐像素还原所需矩形数超出候选预算。请重新试算。')
    raster, data, count = compiled
    if _loses_all_foreground(has_foreground, count):
        raise DiagnosticError(
            'asset.foreground_lost',
            '所选参数会丢失全部可见内容。请选择保留前景的候选，或检查采样网格和透明度阈值后重新试算。',
            phase='asset_generate', source=str(source), candidate=candidate, grid_size=list(size),
        )
    if limit is not None and count > limit:
        raise ValueError(f'每份素材需要 {count} 个控件，剩余预算为 {limit}。请减少控件后重新试算。')
    coordinate='top_left_grid_pixels' if target=='rectangles' or 'text_mode' in parameters else 'top_left_design_units'
    report={'schema':1,'generator':ASSET_GENERATOR,'source_kind':source_kind,'source_sha256':original,'source_size':source_size,'grid_size':list(size),'target':target,'controls':count,'coordinate_space':coordinate,
            'parameters':parameters, 'control_budget':{'limit':limit},
            'preview_kind':'quantized reference raster; not host rendering','external_process_started':False,'gil_written':False,'host_tested':False}
    if 'context' in budget:
        report['control_budget'].update(context=budget['context'], added_at_peak=count * budget['context']['instances'])
    if not has_foreground:
        report['has_foreground'] = False
    if selection is not None:
        report['preview_selection']=selection
        report['display_size'] = list(display_size)
    asset={**report,'data':data}
    if 'text_mode' in parameters:
        report['text_utf8_bytes'] = asset['text_utf8_bytes'] = sum(len(t['text'].encode('utf-8')) for t in data['tiles'])
        report['preview_kind'] = asset['preview_kind'] = 'encoded RGBA reference; glyph rendering depends on the text template and font'
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ugc-assets-',dir=output.parent) as td:
        stage=Path(td)/'result';stage.mkdir()
        if 'text_mode' in parameters:
            from miliastra.assets.rich_rows import data_lua
            payload = data_lua(data['tiles'])
        else:
            payload = 'return '+lua(lua_payload(asset))+'\n'
        (stage/'data.lua').write_text(payload, encoding='utf-8', newline='\n' if 'text_mode' in parameters else None)
        if template_index is not None:
            from miliastra.assets.fit_mount import deliver
            # The preview maps the grid to both declared display dimensions.
            mount = dict(template_index=template_index, width=display_size[0], height=display_size[1], stretch=True)
            if target == 'text':
                from miliastra.assets.rich_rows import deliver_rows
                report['mount'] = deliver_rows(stage, mount, asset, limit)
            else:
                report['mount'] = deliver(stage, [{'name': '.', 'controls': count}], mount, {}, control_budget=limit)
        preview_path = stage / 'preview.png'
        raster.save(preview_path)
        if selection is not None:
            expected_preview = row.get('preview_sha256')
            if count != row['controls'] or (expected_preview is not None and sha_file(preview_path) != expected_preview):
                raise DiagnosticError(
                    'asset.preview_changed', '生成结果与试算候选不一致。请重新试算并选择候选。',
                    phase='asset_generate', candidate=candidate, expected_controls=row['controls'], actual_controls=count,
                )
        if source_kind=='shapes':
            (stage/'source.json').write_bytes(raw)
        if preview:
            from miliastra.assets.fit_mount import render_mounted_asset
            actual = render_mounted_asset(stage, report['mount'])
            report.update(status=actual['status'], asset_preview=actual)
            report['external_process_started'] = asset['external_process_started'] = actual['renderer_started']
        for filename,value in [('asset.json',asset),('report.json',report)]:
            (stage/filename).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        files=inventory(stage)
        (stage/'manifest.json').write_text(json.dumps({'schema':1,'files_sha256':files,'source_sha256':original,'target':target},indent=2)+'\n',encoding='utf-8')
        if sha_file(source)!=original:raise ValueError('Source changed during generation')
        commit_output(stage, output)
    return report


def preview(source, output, *, display=None, min_grid=None, max_error=None, explore=False, exploration_budget=None,
            control_context=None, **options):
    from fractions import Fraction
    from PIL import Image, ImageChops, ImageStat
    from miliastra.assets.core import harden

    source = Path(source).resolve()
    require_new_output(Path(output))
    if display is not None:
        display = display_dimensions(display)
    budget = available_controls(options.get('max_controls'), control_context)
    options['max_controls'] = budget['limit']
    compare_templates = options.get('target') == 'compare'
    if compare_templates:
        options['target'] = 'rectangles'
    image, size, digest, _, target, parameters = prepare_source(source, **options)
    if min_grid is None:min_grid=(1,1)
    if not isinstance(min_grid,(list,tuple)) or len(min_grid)!=2:
        raise ValueError('Minimum grid requires width and height')
    for requested,available in zip(min_grid,size):
        positive(requested,'minimum grid dimension',available)
    if max_error is not None and (type(max_error) not in (int,float) or not 0<=max_error<=1):
        raise ValueError('Maximum error must be normalized RGBA MSE in [0,1]')
    min_scale=max(Fraction(requested,available) for requested,available in zip(min_grid,size))
    alpha_histogram = image.getchannel('A').histogram()
    has_foreground = any(alpha_histogram[1:])
    preserve_soft_alpha = 'alpha_min' not in options and any(alpha_histogram[1:255])
    display_size = tuple(display) if display is not None else size
    display_pixels = math.prod(display_size)
    source_display = image.convert('RGBa').resize(display_size, Image.Resampling.BOX)
    source_alpha = source_display.getchannel(3)
    source_mask = source_alpha.point([0]+[255]*255)
    source_size = list(image.size)
    hardened_image = harden(image, parameters['alpha_min'])
    limit = parameters['max_controls']
    # A batch can explore the shared budget while retaining its per-asset feasibility reports.
    candidate_budget = limit if limit is not None else TRIAL_CONTROLS
    if exploration_budget is not None:
        candidate_budget = min(exploration_budget, limit if limit is not None else PLAYER_SCREEN_CONTROLS)
    colors = parameters['colors']
    candidates = [('original',size,colors)]
    alternatives = [('fewer-colors',size,max(1,colors//2))]
    for name,scale in (('grid-75',Fraction(3,4)),('smaller-grid',Fraction(1,2)),
                       ('grid-25',Fraction(1,4)),('grid-12.5',Fraction(1,8)),
                       ('grid-6.25',Fraction(1,16)),('minimum-grid',min_scale)):
        if scale<min_scale:
            continue
        grid=tuple(math.ceil(dimension*scale) for dimension in size)
        alternatives.extend([(name,grid,colors),(name+'-fewer-colors',grid,max(1,colors//2))])
    if explore:
        candidates.extend(alternatives)
    # Text templates only take full-colour rgba-rows, so a colour limit cannot remove them.
    if target == 'text' or compare_templates:
        # Compare cells on the requested display grid, using a smaller grid only if requested.
        grid = size if {'width', 'height'}.intersection(options) or options.get('step') not in (None, 1) else display_size
        for scale in (1, 2, 4, 8, 16):
            text_grid = tuple(math.ceil(n / scale) for n in grid)
            if math.prod(text_grid) <= EXACT_MAX_PIXELS and all(n >= floor for n, floor in zip(text_grid, min_grid)):
                name = 'rgba-rows' if scale == 1 else f'rgba-rows-1-{scale}'
                candidates.append((name, text_grid, colors))
    rows = []
    seen = set()
    with output_directory(output) as stage:
        if display_pixels <= EXACT_MAX_PIXELS:
            from miliastra.assets.core import display_raster
            display_raster(image, display_size).save(stage/'source.png')
        else:
            source_display.convert('RGBA').save(stage/'source.png')
        for name, grid, palette_limit in candidates:
            mode = {'adaptive-rects': 'adaptive-v1', 'lossless-rgba': 'exact-rgba-v1',
                    'contour-rects': 'contour-v1'}.get(name, 'grid')
            if mode == 'contour-v1' and any(row['parameters']['target'] == 'rectangles' and
                                             row['controls'] <= candidate_budget and row['error'] == 0 for row in rows):
                continue
            if name.startswith('rgba-rows'):
                mode = 'rgba-rows-v1'
            if (grid, palette_limit, mode) in seen:
                continue
            seen.add((grid, palette_limit, mode))
            settings = {**parameters,'target':target,'width':grid[0],'height':grid[1],
                        'step':1,'colors':palette_limit}
            if mode == 'rgba-rows-v1':
                settings['target'] = 'text'
                settings['text_mode'] = mode
                del settings['colors']
            elif mode != 'grid':
                settings['rectangle_mode'] = mode
                settings['max_controls'] = candidate_budget
            if mode in ('adaptive-v1', 'rgba-rows-v1'):
                # Grid reports retain the historical default cutoff. The RGBA candidate
                # keeps soft shadows and antialiased edges unless a cutoff was requested.
                settings['alpha_min'] = options.get('alpha_min', 1)
            elif mode in ('exact-rgba-v1', 'contour-v1'):
                del settings['colors'], settings['alpha_min']
            compiled = compile_grid(hardened_image if mode == 'grid' else image, grid, settings['target'], settings)
            if compiled is None:
                continue
            raster, data, controls = compiled
            within_budget = None if limit is None else controls<=limit
            if name=='original' and controls > candidate_budget and not explore:
                candidates.extend(alternatives)
            dest = stage/name
            dest.mkdir()
            raster.save(dest/'preview.png')
            displayed = raster.convert('RGBa').resize(display_size, Image.Resampling.BOX)
            if grid!=display_size:
                displayed.convert('RGBA').save(dest/'display.png')
            delta = ImageChops.difference(source_display, displayed)
            red, green, blue, alpha = delta.split()
            intensity = ImageChops.lighter(ImageChops.lighter(red,green),ImageChops.lighter(blue,alpha))
            intensity.save(dest/'difference.png')
            mask = displayed.getchannel(3).point([0]+[255]*255)
            gained = ImageChops.subtract(mask,source_mask).histogram()[255]
            lost = ImageChops.subtract(source_mask,mask).histogram()[255]
            error=sum(ImageStat.Stat(delta).sum2)/(display_pixels*4*255**2)
            adaptive_budget = candidate_budget
            if (name == 'original' and target == 'rectangles' and has_foreground
                    and adaptive_budget > 0
                    and (error > 0 or controls > adaptive_budget or grid != display_size)
                    and not {'colors', 'alpha_min'}.intersection(options)
                    and ('width' not in options or size == display_size)
                    and options.get('step') in (None, 1) and display_pixels <= EXACT_MAX_PIXELS
                    and all(n >= minimum for n, minimum in zip(display_size, min_grid))):
                candidates.append(('lossless-rgba', display_size, colors))
                if max(display_size) <= CONTOUR_MAX_SIDE:
                    candidates.append(('contour-rects', display_size, colors))
            if (name == 'original' and target == 'rectangles' and (controls or preserve_soft_alpha)
                    and adaptive_budget > 0
                    and (explore or controls > adaptive_budget or limit is not None or preserve_soft_alpha)
                    and (controls > adaptive_budget or error > 0)):
                longest = max(size)
                adaptive_grid = tuple(max(1, round(n * min(longest, ADAPTIVE_MAX_SIDE) / longest)) for n in size)
                if all(n >= minimum for n, minimum in zip(adaptive_grid, min_grid)):
                    candidates.append(('adaptive-rects', adaptive_grid, colors))
            rows.append({
                'name':name, 'parameters':settings, 'grid_size':list(grid), 'controls':controls,
                **({'text_utf8_bytes':sum(len(tile['text'].encode('utf-8')) for tile in data['tiles'])} if settings['target'] == 'text' else {}),
                'within_budget':within_budget,'within_quality':None if max_error is None else error<=max_error,
                'error':error,
                'alpha':{'changed_pixels':display_pixels-alpha.histogram()[0],
                         'became_visible':gained,'became_transparent':lost},
                'preview':name+'/preview.png', 'preview_sha256':sha_file(dest/'preview.png'),
                'display_preview':name+('/display.png' if grid!=display_size else '/preview.png'),
                'difference':name+'/difference.png',
            })
        feasible = [row['name'] for row in rows if row['within_budget'] is True]
        budget_status = 'not_checked' if limit is None else 'passed' if feasible else 'failed'
        diagnostics = []
        if budget_status=='failed':
            diagnostics.append({'code':'asset_budget_unmet',
                                'message':'None of the tested settings meets the control budget. Try a different grid, palette, or text chunk size.',
                                'expected':limit,'actual':min(row['controls'] for row in rows)})
        quality_status='not_checked' if max_error is None else 'passed' if any(row['within_quality'] for row in rows) else 'failed'
        if quality_status=='failed':
            diagnostics.append({'code':'asset_quality_unmet','message':'None of the tested settings meets the error limit.',
                                'expected':max_error,'actual':min(row['error'] for row in rows)})
        viable = [row for row in rows if candidate_is_usable(row, has_foreground) and row['controls'] <= candidate_budget]
        viable.sort(key=lambda row:(row['error'],row['alpha']['became_transparent']+row['alpha']['became_visible'],row['controls'],row['name']))
        if target == 'text':
            # Legacy square-glyph data remains exportable, but cannot drive a mounted text template.
            viable = [row for row in viable if 'text_mode' in row['parameters']]
        by_template = {}
        if compare_templates:
            for row in viable:
                key = 'textbox' if 'text_mode' in row['parameters'] else 'image'
                by_template.setdefault(key, row['name'])
        if limit is None and exploration_budget is None:
            budget['trial_limit'] = TRIAL_CONTROLS
            diagnostics.append({'code': 'asset_budget_unknown',
                                'message': f'未提供界面余量。以下为每份 {TRIAL_CONTROLS} 个控件以内的离线参考。生成挂载脚本前请按实际可新增控件数重新试算。'})
        if (target == 'text' or compare_templates) and 'colors' in options:
            diagnostics.append({'code': 'asset_text_colors_ignored',
                                'message': 'colors 限制图片图元或旧版方块字的调色板。可挂载的彩色文本行按 RGBA 编码，保留原色。'})
        if not viable:
            diagnostics.append({'code':'asset_search_no_candidate',
                                'message':'没有找到可用方案。请检查原图透明度、采样网格和预算后重新试算。'})
        report = {
            'schema':1, 'kind':'asset-preview', 'status':'passed',
            'source':str(source), 'source_sha256':digest, 'source_size':source_size, 'display_size':list(display_size),
            'display_source':'source.png','target':'compare' if compare_templates else target,'has_foreground':has_foreground,
            **({'by_template':by_template} if compare_templates else {}),
            'preview_kind':('rectangle reconstruction and encoded text reference before font rendering' if compare_templates
                            else 'encoded text reference before font rendering' if target=='text' else 'software rectangle reference'),
            'error_metric':'normalized premultiplied RGBA MSE on the display grid',
            'checks':{'budget':{'status':budget_status,**budget,'feasible_candidates':feasible},
                      'quality':{'status':quality_status,'max_error':max_error,
                                 'feasible_candidates':[row['name'] for row in rows if row['within_quality'] is True]},
                      'search':{'status':'passed' if viable else 'failed','min_grid':list(min_grid),'tested':len(rows)}},
            'diagnostics':diagnostics,'candidates':rows,
            'recommendations':list(by_template.values()) if compare_templates else [row['name'] for row in viable[:3]],'host':'not_checked',
        }
        write_json(stage/'report.json', report)
        finish(stage, {str(source):digest}, kind='asset-preview')
    return report


def _batch_job(operation, source, opts):
    """Several assets sharing one control budget go through the same preview and generate entries."""
    if operation == 'preview':
        if source is None or Path(source).suffix.lower() != '.json':
            return None
        try:
            spec = json.loads(Path(source).read_bytes().decode('utf-8-sig'))
        except (OSError, ValueError):
            return None
        if not (isinstance(spec, dict) and 'assets' in spec and 'shapes' not in spec):
            return None
        if any(value is not None for value in opts.values()):
            raise SystemExit('多素材清单的参数写在清单里，assets preview 不再接受命令行参数。')
        return source
    report = opts.get('from_preview')
    if report is None:
        return None
    try:
        kind = json.loads(Path(report).read_bytes().decode('utf-8-sig')).get('kind')
    except (OSError, ValueError, AttributeError):
        return None
    if kind != 'asset-batch-preview':
        return None
    if source is not None or any(value not in (None, False) for key, value in opts.items() if key != 'from_preview'):
        raise SystemExit('多素材试算报告直接生成，不需要 SOURCE、--candidate 或其他参数。')
    return report


def main(argv=None):
    # Keep established info/text/layouts commands available through the same public entry.
    args=list(sys.argv[1:] if argv is None else argv)
    if args and args[0]=='fit':
        from miliastra.assets.fit import main as fit_main
        return fit_main(args[1:])
    if args and args[0] in ('check','diff'):
        from miliastra.assets.inspection import main as inspect_main
        return inspect_main(args)
    if args and args[0]=='import-gia':
        from miliastra.native.assets import main as native_main
        return native_main(args[1:])
    if args and args[0] in ('ui-gia','gia-mode'):
        from miliastra.native.ui_gia import main as ui_gia_main
        return ui_gia_main(args)
    if args and args[0] in ('info','text','layouts'):
        from assets_text import main as legacy
        return legacy(args)
    p=argparse.ArgumentParser(prog='qianxing.py assets',description='素材：预览、生成、拟合、检查和导入')
    s=p.add_subparsers(dest='op',required=True)
    for name, description in (('generate','Write selected asset data'),('preview','Compare settings before generation')):
        c=s.add_parser(name,help=description)
        c.add_argument('source',nargs='?' if name=='generate' else None)
        c.add_argument('--out',required=True)
        targets = ['auto','rectangles','text'] + (['compare'] if name == 'preview' else [])
        c.description = ('试算一张图，或一份多素材清单（schema、max_controls、assets）按共用预算分配' if name == 'preview'
                         else '按试算报告生成素材；多素材报告不需要 --candidate')
        target_mode = c.add_mutually_exclusive_group() if name == 'generate' else c
        target_mode.add_argument('--target', choices=targets, default=argparse.SUPPRESS)
        if name == 'generate':
            target_mode.add_argument('--from-preview', metavar='REPORT', help='沿用试算报告中所选候选的参数')
        for key in ('width','height','step','colors','alpha-min','max-controls','columns','max-bytes','cell'):
            c.add_argument('--'+key,type=int,default=argparse.SUPPRESS)
        c.add_argument('--fit',choices=['auto','fixed'],default=argparse.SUPPRESS)
        if name=='preview':
            c.add_argument('--display',nargs=2,type=int,metavar=('WIDTH','HEIGHT'))
            c.add_argument('--screen-used', type=int, default=argparse.SUPPRESS, help='当前单个玩家屏幕已占用的控件数（含挂载容器）')
            c.add_argument('--screen-budget', type=int, default=argparse.SUPPRESS, help='给整个界面自定的总额度，可低于官方单屏上限')
            c.add_argument('--group-used', type=int, default=argparse.SUPPRESS, help='同一编辑器控件组已占用的控件数，仅在此组限制适用时填写')
            c.add_argument('--reserve', type=int, default=argparse.SUPPRESS, help='给界面后续交互预留的控件数')
            c.add_argument('--instances', type=int, default=argparse.SUPPRESS, help='此素材在同一玩家屏幕同时出现的份数')
            c.add_argument('--min-grid',nargs=2,type=int,metavar=('WIDTH','HEIGHT'))
            c.add_argument('--max-error',type=float)
        else:
            c.add_argument('--candidate',metavar='NAME')
            c.add_argument('--template-index', type=int, help='用当前关卡的图片或文本框模板生成挂载 Lua')
            c.add_argument('--preview', action='store_true', help='运行生成的挂载 Lua 并交付素材预览图')
    for name, description in (('fit','Fit primitives to an image or layer manifest'),
                              ('check','Inspect asset statistics'),('diff','Compare asset statistics'),
                              ('import-gia','Read calibrated native rectangle assets'),
                              ('ui-gia','Write an interface image-group GIA from shapes'),
                              ('gia-mode','Convert a GIA between classic and beyond mode'),
                              ('info','Inspect GIL UI import targets'),('text','Generate legacy text data'),
                              ('layouts','List supported rich-text layouts')):
        s.add_parser(name, help=description)
    a=p.parse_args(args)
    opts=vars(a).copy()
    operation=opts.pop('op')
    source=opts.pop('source')
    out=opts.pop('out')
    batch = _batch_job(operation, source, opts)
    if batch is not None:
        from miliastra.assets import batch as batch_assets
        try:
            result = batch_assets.preview(source, out) if operation == 'preview' else batch_assets.generate(batch, out)
        except (ValueError, OSError, KeyError) as e:
            print(str(e), file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['status'] == 'passed' else 2
    if operation == 'preview':
        context = {key: opts.pop(key) for key in ('screen_used', 'screen_budget', 'group_used', 'reserve', 'instances') if key in opts}
        if context:
            opts['control_context'] = context
    try:
        result = preview(source,out,**opts) if operation=='preview' else generate(source,out,**opts)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 2 if result.get('status') == 'failed' else 0
    except (ValueError,OSError,ImportError,TypeError,KeyError) as e:
        if isinstance(e, FileNotFoundError) and e.filename:
            e = missing_input(e.filename, str(e))
        if operation=='preview':
            diagnostic = {'code':'asset_preview_failed','message':str(e),'source':str(source)}
            if isinstance(e, DiagnosticError):
                cause, = e.diagnostics
                diagnostic.update(cause_code=cause['code'], detail=cause.get('detail'), path=cause.get('source'))
            print(json.dumps({'status':'failed','checks':{},'diagnostics':[diagnostic]},ensure_ascii=False))
        elif isinstance(e, DiagnosticError):
            print(json.dumps({'error':str(e),'diagnostics':e.diagnostics},ensure_ascii=False),file=sys.stderr)
        else:
            print(str(e),file=sys.stderr)
        return 2
if __name__=='__main__':raise SystemExit(main())

"""Isolated fixed-operation worker. stdout is never the MCP transport."""
from base64 import b64encode
from pathlib import Path
import contextlib,json,os,shutil,sys
from authoring_io import input_failure,DiagnosticError,PLUGIN,sha,sha_file,read_json,write_json,resolve


def _inline_png(data, caption):
    return {'caption': caption, 'data': b64encode(data).decode('ascii')}


def _write_observations(stage, result, pictures):
    from base64 import b64decode
    for row in result.get('screens', ()):
        row['file'] = 'step-{}-player-{}.png'.format(row['step'], row['player'])
        (stage / row['file']).write_bytes(b64decode(pictures[row['image']], validate=True))


def _observations(result, pictures):
    return [{'caption': '第 {} 步，玩家 {} 的本地画面'.format(r['step'], r['player']),
             'data': pictures[r['image']]} for r in result.get('screens', ())[-2:]]


def _comparison_font_path():
    if os.name == 'nt':
        fonts = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'Fonts'
        names = [fonts / 'msyh.ttc', fonts / 'simhei.ttf']
    else:
        names = [Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'),
                 Path('/System/Library/Fonts/PingFang.ttc')]
    return next((path for path in names if path.is_file()), None)


def _chat_image_size(width, height):
    longest = max(width, height)
    if longest < 48:
        scale = 96 // longest
        note = f'放大 {scale} 倍'
    elif longest > 224:
        scale = 224 / longest
        note = '长边缩略至 224 像素'
    else:
        scale = 1
        note = '按显示尺寸 1:1 绘制'
    return (max(1, round(width * scale)), max(1, round(height * scale))), note


def asset_comparison(output, report):
    """Compare the rasterized source and candidates on the same display canvas."""
    from io import BytesIO
    from PIL import Image, ImageDraw, ImageFont
    from miliastra.assets.pipeline import candidate_is_usable

    candidates = report['candidates']
    foreground = report['has_foreground']
    picks = report['recommendations']
    budget_check = report['checks']['budget']
    budget = budget_check['limit']
    instances = (budget_check.get('context') or {}).get('instances', 1)
    best = next(row for row in candidates if row['name'] == picks[0]) if picks else candidates[0]
    best_label = ('Best match', '首选推荐') if picks else ('Reference', '网格参考')
    if budget is None:
        best_label = ('Offline preview', '离线参考')
    panels = [('Source', '输入原图', output / report['display_source'], None),
              (*best_label, output / best['display_preview'], best)]
    if report['target'] == 'compare' and picks:
        panels = panels[:1]
        for kind, en, zh in [('image','Image template','图片模板'), ('textbox','Text data','文本编码参考')]:
            name = report['by_template'].get(kind)
            if name:
                row = next(row for row in candidates if row['name'] == name)
                panels.append((en, zh, output / row['display_preview'], row))
    elif picks:
        cheaper = min(
            (row for row in candidates if row['controls'] < best['controls'] and candidate_is_usable(row, foreground)
             and ('text_mode' not in best['parameters'] or 'text_mode' in row['parameters'])),
            key=lambda row: (row['controls'] * 4 > best['controls'] * 3, row['error'], row['controls'], row['name']),
            default=None,
        )
        if cheaper:
            role = '离线参考（更省控件）' if budget is None else '更省控件'
            panels.append(('Compact', role, output / cheaper['display_preview'], cheaper))

    padding, gap = 14, 1
    width, height = report['display_size']
    size, scale_note = _chat_image_size(width, height)
    panel_width = max(144, size[0] + padding * 2)
    board = Image.new('RGB', ((panel_width + gap) * len(panels) - gap, size[1] + 74), '#26323b')
    draw = ImageDraw.Draw(board)
    font_path = _comparison_font_path()
    try:
        title = ImageFont.FreeTypeFont(str(font_path), size=17) if font_path else ImageFont.load_default(size=17)
        small = title.font_variant(size=14) if font_path else ImageFont.load_default(size=14)
    except OSError:
        font_path = None
        title, small = ImageFont.load_default(size=17), ImageFont.load_default(size=14)
    captions = []
    for i, (label, role, path, row) in enumerate(panels):
        left = i * (panel_width + gap)
        draw.rectangle((left, 0, left + panel_width - 1, board.height - 1), fill='#152129')
        draw.text((left + padding, 9), role if font_path else label, font=title, fill='#f5f8f8')
        canvas = Image.new('RGB', size, '#c5cdce')
        squares = ImageDraw.Draw(canvas)
        tile = 14
        for y in range(0, size[1], tile):
            for x in range((y // tile % 2) * tile, size[0], tile * 2):
                squares.rectangle((x, y, x + tile - 1, y + tile - 1), fill='#b9c2c3')
        with Image.open(path) as image:
            method = Image.Resampling.BOX if max(image.size) > max(size) else Image.Resampling.NEAREST
            layer = image.convert('RGBA').resize(size, method)
            canvas.paste(layer, (0, 0), layer)
        board.paste(canvas, (left + (panel_width - size[0]) // 2, 37))
        if row is None:
            w, h = report['source_size']
            detail = f'显示 {width} × {height}' if font_path else f'{width} x {height} px'
            caption = f'{role}（{w} × {h}）'
            if not foreground:
                caption += ' · 全透明'
        else:
            count = row['controls']
            unit = '个控件' if font_path else 'controls'
            detail = f'{count} {unit}' if budget is None else f'{count} / {budget} {unit}'
            caption = f'{role} · {row["name"]} · {count} 个控件'
            if instances > 1:
                detail = f'每份 {count} · 共 {instances * count}' if font_path else f'{instances} x {count} = {instances * count}'
                caption = f'{role} · {row["name"]} · 每份 {count} 个控件 · 同屏 {instances} 份共新增 {instances * count} 个控件'
            if budget is not None:
                caption += ' · 预算内' if row['within_budget'] else ' · 超预算'
            if 'text_utf8_bytes' in row:
                caption += f' · 富文本 {row["text_utf8_bytes"]:,} 字节'
            if not foreground:
                caption += ' · 全透明'
            elif not count:
                caption += ' · 未保留前景'
        draw.text((left + padding, size[1] + 47), detail, font=small, fill='#c9d7d8')
        captions.append(caption)
    with BytesIO() as data:
        board.save(data, format='PNG')
        caption = f'目标 {width} × {height}，{scale_note}。从左到右依次为' + '、'.join(captions) + '。方格表示透明区域。'
        if any(row['name'] in picks and 'text_mode' in row['parameters'] for row in candidates):
            caption += '文本候选展示编码像素。带文本框模板生成时设 preview=true，可直接查看实际字形绘制的成品。'
        if budget is None:
            caption += f'本次按每份 {budget_check["trial_limit"]} 个控件离线试算。挂载前请填写剩余预算或当前界面用量，重新试算。'
        elif not picks:
            caption += ('当前每份可新增 0 个控件，无法绘制可见素材。请先腾出额度或减少同屏份数。'
                        if budget == 0 and foreground else '当前约束下没有可交付的候选。请调整尺寸、网格或可用额度后重新试算。')
        return data.getvalue(), caption


def _asset_thumbnail(path, name, controls, *, role, within_budget, has_foreground, display=None, instances=1):
    from io import BytesIO
    from PIL import Image

    budget = {True: '预算内', False: '超预算', None: '未设预算'}[within_budget]
    caption = f'{role} · {name} · {controls} 个控件 · {budget}'
    if instances > 1:
        caption = f'{role} · {name} · 每份 {controls} 个控件 · 同屏 {instances} 份共新增 {instances * controls} 个控件 · {budget}'
    if not has_foreground:
        caption += ' · 全透明'
    elif controls == 0:
        caption += ' · 未保留前景'
    with Image.open(path) as image, BytesIO() as thumbnail:
        display = tuple(display or image.size)
        raster = image.convert('RGBa').resize(display, Image.Resampling.BOX).convert('RGBA') if display != image.size else image
        size, scale_note = _chat_image_size(*display)
        method = Image.Resampling.BOX if max(display) > max(size) else Image.Resampling.NEAREST
        raster.resize(size, method).save(thumbnail, format='PNG')
        caption += f' · {scale_note}'
        if within_budget is None:
            caption += '。挂载前请填写剩余预算或当前界面用量，重新试算。'
        return _inline_png(thumbnail.getvalue(), caption)


def _rendered_asset_images(output, result):
    preview = result['asset_preview']
    screenshot = preview['screenshot']
    if not screenshot:
        return []
    mount = result['mount']
    label = '素材成品预览' if preview['status'] == 'passed' else '素材预览失败时的画面'
    return [_inline_png((output / screenshot).read_bytes(), f"{label} · 挂载 Lua 实绘 · 新增 {mount['controls']} 个控件")]


def production_continuation(report, request):
    output = Path(request['destination'])
    spec = Path(request['arguments'].get('spec', output / 'source/game.json'))
    project = Path(request['project'])
    if not spec.is_relative_to(project) and spec.is_relative_to(request['output_root']):
        # Editable starters may live in a separately bound output directory.
        project = spec.parent
    if report.get('kind') in ('miliastra-game-update', 'miliastra-game-read') or 'game' in report:
        # A game description's level sits under level/; the expanded, editable description under source/.
        level = output / 'level' / 'level.gil'
        continuation = {'spec': str(spec), 'project_root': str(project),
                'level': {'path': str(level), 'sha256': report.get('level_sha256') or
                          report.get('files', report.get('files_sha256', {})).get('level.gil')},
                'description': str(output / 'source' / 'game.json'),
                'note': '续改时在隔离副本中编辑 description，用最新导出的关卡合并，保留原件。'}
        manifest = Path(request['arguments']['output']) / 'level/manifest.json'
        if manifest.is_file():
            from game_history import playtest_entry
            if entry := playtest_entry(manifest.parent.parent, continuation['level']['sha256']):
                continuation['playtest'] = {**entry, 'path': str(output / entry['path'])}
            continuation['resume_arguments'] = {'input': str(output / 'level/manifest.json'),
                                                'sha256': sha_file(manifest), 'scope': 'version'}
        preview = Path(request['arguments']['output']) / 'level/beyond'
        if (preview / 'preview.png').is_file() and (preview / 'external-simulation.json').is_file():
            check = read_json(preview / 'external-simulation.json')
            if continuation['level']['sha256'] and (check.get('gil_binding') or {}).get('sha256') == continuation['level']['sha256']:
                continuation['preview'] = {'artifact_scope': 'final_gil',
                                           'artifact_sha256': continuation['level']['sha256'],
                                           'sha256': sha_file(preview / 'preview.png'),
                                           'path': str(output / 'level/beyond/preview.png')}
        return continuation
    inputs = report.get('inputs', report.get('source_sha256', {}))
    files = report.get('files', report.get('files_sha256', {}))
    from portable_records import LAYOUT as PORTABLE_LAYOUT
    packaged = report.get('source_layout') == PORTABLE_LAYOUT
    staged_spec = spec
    if packaged:
        project = output / 'portable/workspace'
        spec = output / report['specification']
        staged_spec = Path(request['arguments']['output']) / report['specification']
        inputs = {str(output / name): digest for name, digest in files.items()
                  if name.startswith('portable/workspace/') and not name.startswith('portable/workspace/toolchain/')}
    bundled_example = spec.parent != PLUGIN and spec.parent.is_relative_to(PLUGIN)
    sources = {}
    for name, digest in inputs.items():
        path = Path(name)
        if path == spec or not path.is_relative_to(project) or path.is_relative_to(request['scratch']):
            continue
        # Opening a workspace containing the plugin also makes its runtime visible.
        # A creator may legitimately open a sample inside the plugin as their project.
        if path.is_relative_to(PLUGIN) and not (bundled_example and path.is_relative_to(spec.parent)):
            continue
        sources[path.relative_to(project).as_posix()] = digest
    names = sorted(sources, key=lambda name: (Path(name).suffix.lower() not in ('.lua', '.py'), name))
    continuation = {
        'spec': str(spec), 'sha256': inputs[str(spec)], 'project_root': str(project),
        'project_inputs': {name: sources[name] for name in names[:24]}, 'project_input_count': len(names),
    }
    if packaged:
        continuation['note'] = '需要续改时先复制便携工作区的工程输入，在副本制作。原包保持可验证。'
    if 'level.gil' in files:
        continuation['level'] = {'path': str(output / 'level.gil'), 'sha256': files['level.gil']}
    if 'play.html' in files and 'playtest' in report['evidence']:
        entry = report['evidence']['playtest']
        if (entry.get('level_sha256') != files.get('level.gil') or entry.get('status') != 'passed'
                or not entry.get('interactive') or entry.get('path') != 'play.html'):
            raise ValueError('试玩页与本次交付的关卡不一致')
        continuation['playtest'] = {**entry, 'path': str(output / 'play.html'), 'sha256': files['play.html']}
    if 'replay.html' in files:
        replay = report['evidence']['replay']
        if replay['level_sha256'] != files.get('level.gil'):
            raise ValueError('回放对应的关卡已变化')
        continuation['replay'] = {**replay, 'path': str(output / 'replay.html'), 'sha256':files['replay.html']}
    if 'beyond/preview.png' in files:
        preview = report['evidence']['external_software_preview']
        continuation['preview'] = {
            'path': str(output / 'beyond/preview.png'), 'sha256': files['beyond/preview.png'],
            'artifact_scope': preview['artifact_scope'], 'artifact_sha256': preview['artifact_sha256'],
        }
        job_bytes = staged_spec.read_bytes()
        if sha(job_bytes) == continuation['sha256']:
            job = json.loads(job_bytes)
            if 'play.json' in files and set(job) - {'components'} == {'schema', 'level', 'beyond'}:
                continuation['integration_report'] = {'path': str(output / 'production-report.json'),
                                                      'sha256': files['production-report.json']}
            scene_path = (spec.parent / job['beyond']['spec']).resolve()
            if str(scene_path) in inputs and scene_path.is_relative_to(project):
                continuation['preview']['config'] = {'path': str(scene_path), 'sha256': inputs[str(scene_path)]}
    return continuation


def main():
    request=read_json(sys.argv[1]);result_path=Path(sys.argv[2]);args=request['arguments'];op=request['operation']
    scratch=Path(request['scratch']).resolve()
    build_scratch = Path(request['build_scratch']).resolve() if op == 'graph_build' else None
    writable = (scratch, build_scratch) if build_scratch is not None else (scratch,)
    project=Path(request['project']) if request['project'] else None
    mounted=[Path(request[k]).resolve() for k in ('project','output_root') if request[k]]
    roots=[*writable,PLUGIN.resolve(),Path(sys.base_prefix).resolve(),*mounted]
    roots.extend(Path(p).resolve() for p in sys.path if p and Path(p).is_dir()
                 and (project is None or not Path(p).resolve().is_relative_to(project)))
    native_cache = None
    read_only_files = set()
    if op == 'asset_preview' and (font := _comparison_font_path()):
        read_only_files.add(font.resolve())
    production = op in ('produce', 'create_game', 'test_creation')
    if production or (op == 'verify' and args.get('rebuild')):
        # Portable production and rebuild fingerprint the executables selected by this worker.
        read_only_files.add(Path(sys.executable).resolve())
        if node := shutil.which('node'):
            read_only_files.add(Path(node).resolve())
    if request.get('canvas') or production or (op in ('simulate', 'asset_generate', 'asset_fit') and args.get('preview')):
        from beyond_native import NATIVE_FILES, native_cache_root
        if override := os.environ.get('MILIASTRA_WONDERLAND_BEYOND_NATIVE_ROOT'):
            root = Path(override)
            if root.is_absolute():
                root = root.resolve()
                read_only_files.update(root / name for name in NATIVE_FILES)
        cache=native_cache_root()
        if cache and cache.resolve()==cache and not any(
                cache.is_relative_to(owner) or owner.is_relative_to(cache) for owner in roots):
            native_cache=cache
    # A dependency boundary for trusted project builds, not an OS security sandbox.
    def boundary(event,values):
        if event not in('open','os.listdir','os.scandir'):return
        value=values[0]
        if value is None or isinstance(value,int):return
        path=Path(os.fsdecode(value)).resolve()
        if str(path).casefold()==os.devnull.casefold() or native_cache and path.is_relative_to(native_cache):return
        write=event=='open'and values[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
        if write and not any(path.is_relative_to(root) for root in writable):raise ValueError('MCP write outside request output')
        if event == 'open' and not write and path in read_only_files:
            return
        if not any(path.is_relative_to(root) for root in roots):
            raise ValueError('MCP dependency outside allowed roots')
    import tempfile
    tempfile.tempdir=str(build_scratch or scratch)
    sys.addaudithook(boundary)
    for path,digest in request['inputs'].items():
        actual=sha_file(path)
        if actual != digest:
            raise DiagnosticError(
                'mcp.input_sha256_mismatch',
                '输入文件的 SHA-256 校验值不一致。请确认使用的是当前文件，重新读取校验值后重试。',
                phase=op, source=path, expected=digest, actual=actual, detail='Worker input digest mismatch',
            )
    with contextlib.redirect_stdout(sys.stderr):
        if op == 'doctor':
            from capabilities import doctor
            result = doctor()
        elif op == 'capabilities':
            from capabilities import capabilities_summary
            result = capabilities_summary()
        elif op=='api_lookup':
            from knowledge import api
            result=api(**args)
        elif op=='diagnose':
            from project_diagnosis import diagnose
            result=diagnose(args['spec'])
        elif op=='docs_search':
            from platform_profiles import search
            result={'status':'passed','matches':search(args['version'],args['query'])}
        elif op=='resources_lookup':
            from resource_catalogue import search
            result=search(args['version'],args.get('query',''),args.get('resource_type','model'),args.get('mode','beyond'),
                          [args['catalogue']] if 'catalogue' in args else (),args.get('limit',20))
        elif op=='graph_check':
            from graph_validation import check
            result=check(args['input'],args.get('bindings'),args.get('job'))
        elif op == 'graph_build':
            from authoring_io import finish
            from node_build import build

            output = Path(args['output'])
            build_result = build(args['spec'], output, gia_only=True)
            report = read_json(output / 'build-report.json')
            result = finish(output, report['inputs_sha256'], kind='graph-build',
                            graphs=build_result['graphs'], stored_nodes=build_result['stored_nodes'],
                            gia=sorted(item['path'] for item in report['graph_artifacts']),
                            graph_artifacts=report['graph_artifacts'], report='build-report.json',
                            **{key: report[key] for key in ('official_node_references', 'timer_sequences', 'composite_source_checks') if key in report})
        elif op in('level_inspect','native_audit','project_inspect'):
            path=Path(args['input'])
            if op=='project_inspect':
                from project_index import build,consumers,inspect,inspect_summary,search
                if args.get('scope') == 'version':
                    from game_history import resume
                    if path.name != 'manifest.json' or path.parent.name != 'level':
                        raise ValueError('接续委托需要上次的 level/manifest.json')
                    result = resume(path.parent.parent, include_sources=args.get('query') == 'sources')
                elif args.get('scope') == 'effects':
                    from project_index import effect_search
                    result = effect_search(path, args['query'], near_m=args.get('near_m'),
                                           radius_m=args.get('radius_m'), limit=args.get('limit', 20))
                elif path.suffix.lower()=='.json' or 'scope'in args:
                    result=inspect(path,scope=args.get('scope'),include_defaults=True)
                else:
                    result=build(path.read_bytes(),include_defaults=True)
                    result['inputs']={str(path):result['artifacts']['level']['sha256']}
                if args.get('scope') not in ('version', 'effects'):
                    if 'query' in args:
                        result=search(result,args['query'],args.get('kind'),args.get('limit',20))
                    elif 'selector' in args:
                        result=consumers(result,args['selector'],args.get('transitive',False))
                    if args.get('summary'):result=inspect_summary(result)
            else:
                if op=='level_inspect':
                    from level_report import report
                    result=report(path, args.get('terrain_id'))
                else:
                    from miliastra.native import core as native_core
                    result=native_core.audit(path.read_bytes())
        elif op=='client_check':
            from miliastra.client.check import inspect
            result = inspect(
                args['input'], mapping=args.get('mapping'), check_api=args.get('check_api', False),
                check_types=args.get('check_types', False), luals=request.get('luals'),
                contract=read_json(args['contract']) if 'contract' in args else None,
                source_map=read_json(args['source_map']) if 'source_map' in args else None,
            )
        elif op == 'native_diff' and args.get('scope') == 'storage':
            from miliastra.storage_history import compare, read_release
            result = compare(read_release(args['input']), read_release(args['other']))
        elif op=='native_diff':
            from miliastra.native.changes import difference
            result=difference(Path(args['input']).read_bytes(),Path(args['other']).read_bytes(),args.get('allowed_top_level_fields'))
        elif op == 'scene_preview':
            from scene_preview import preview
            output = Path(args['output'])
            result = preview(args['input'], output, before=args.get('before'))
            result['_inline_previews'] = [
                _inline_png((output / name).read_bytes(), caption)
                for name, caption in (('top.png', '场景俯视图'), ('side.png', '场景侧视图'),
                                      ('before-appearance.png', '改动前的关卡积木外观，软件近似'),
                                      ('appearance.png', '关卡积木外观，按启动前的摆放绘制，软件近似'))
                if (output / name).is_file()
            ]
        elif op == 'scene_build':
            from scene_authoring import build
            result = build(args['spec'], args['output'])
        elif op == 'scene_catalogue':
            from scene_authoring import capture_catalogue_bundle
            result = capture_catalogue_bundle(args['input'], args['output'], args['version'],
                                              args['mode'], reference_directory=request['destination'])
        elif op == 'asset_preview':
            from miliastra.assets.pipeline import preview
            output = Path(args['output'])
            settings = {key: args[key] for key in ('max_controls', 'display', 'alpha_min', 'control_context', 'target', 'max_bytes') if key in args}
            try:
                image_format = None if Path(args['input']).suffix.lower() == '.json' else 'PNG'
                result = preview(args['input'], output, image_format=image_format, explore=True,
                                 step=args.get('step'), **settings)
            except (OSError, ValueError) as exc:
                raise DiagnosticError('asset.preview_invalid', str(exc), phase=op, source=args['input']) from exc
            data, caption = asset_comparison(output, result)
            result['_inline_previews'] = [_inline_png(data, caption)]
        elif op == 'asset_generate':
            from miliastra.assets.pipeline import generate
            output = Path(args['output'])
            try:
                result = generate(args['input'], output, from_preview=args['report'], candidate=args['candidate'],
                                  template_index=args.get('template_index'), preview=args.get('preview', False))
            except DiagnosticError:
                raise
            except (OSError, ValueError, TypeError, KeyError) as exc:
                raise DiagnosticError(
                    'asset.generate_invalid', '素材生成失败。请核对源图对应的试算报告、候选名称和预算后重试。',
                    phase=op, source=args['input'], report=args['report'], candidate=args['candidate'], detail=str(exc),
                ) from exc
            result['_inline_previews'] = _rendered_asset_images(output, result) if args.get('preview') else [
                _asset_thumbnail(
                    output / 'preview.png', args['candidate'], result['controls'],
                    role=('文本编码参考' if result['target'] == 'text' else '生成数据重绘')
                    if result['control_budget']['limit'] is not None else '离线参考',
                    within_budget=True if result['control_budget']['limit'] is not None else None,
                    has_foreground=result.get('has_foreground', True),
                    display=result['display_size'],
                    instances=(result['control_budget'].get('context') or {}).get('instances', 1),
                )
            ]
        elif op == 'asset_fit':
            from miliastra.assets.fit import build
            output = Path(args['output'])
            result = build(args['input'], args['spec'], output, preview=args.get('preview', False))
            if args.get('preview'):
                result['_inline_previews'] = _rendered_asset_images(output, result)
            elif result.get('composite_preview'):
                result['_inline_previews'] = [_asset_thumbnail(
                    output / result['composite_preview'], f"{len(result['layers'])} 层",
                    sum(row['controls'] + row.get('container_controls', 0) for row in result['layers']), role='图层叠放参考',
                    within_budget=True, has_foreground=any(row['controls'] for row in result['layers']),
                )]
            else:
                result['_inline_previews'] = [
                    _asset_thumbnail(output / row['name'] / 'preview.png', row['name'],
                                     row['controls'] + row.get('container_controls', 0),
                                     role='文本编码参考' if row['target'] == 'text' else '拼图结果',
                                     within_budget=True, has_foreground=row['controls'] > 0)
                    for row in result['layers'][:3]
                ]
        elif op=='native_plan':
            from miliastra.native.changes import plan,plan_summary
            from authoring_io import output_directory,finish
            if 'patch' in args:
                patch=args['patch']
                base=Path(request['project'])
            else:
                source=Path(args['spec'])
                patch=read_json(source)
                base=source.parent
            with output_directory(args['output'])as stage:
                result=plan(Path(args['input']).read_bytes(),patch,base,stage,source_roots=mounted)
                # Absolute project paths survive the private-stage directory commit.
                inputs=dict(request['inputs'])
                for item in result['inputs'].values():
                    item['source']=str(resolve(stage,item['source']))
                    inputs[item['source']]=item['sha256']
                write_json(stage/'plan.json',result)
                finish(stage,inputs,kind='native-plan')
            if args.get('summary'):result=plan_summary(result)
        elif op == 'simulate' and 'trials' in args:
            from authoring_io import finish, output_directory
            from game_trials import run, summary
            report = run(Path(args['spec']).read_bytes(), args['trials'])
            result = summary(report)
            if report['status'] == 'passed':
                with output_directory(args['output']) as stage:
                    write_json(stage / 'trials.json', report)
                    finish(stage, request['inputs'], kind='mounted-playtest', status='passed')
            else:
                result['diagnostics'] = [{'code': 'game.trial_' + c['status'], **c}
                                         for c in result['cases'] if c['status'] != 'passed']
        elif op == 'simulate' and Path(args['spec']).suffix.lower() in ('.lua', '.gil'):
            from authoring_io import finish, output_directory
            from client_simulator import check_startup

            if args.get('preview'):
                raise ValueError('直接检查脚本启动时无需 preview。要看画面，请提供界面预览配置。')
            if Path(args['spec']).suffix.lower() == '.gil' and not args.get('mapping'):
                from game_play import play

                result = play(args['spec'])
            else:
                result = check_startup(args['spec'], args.get('mapping'))
            if result['status'] == 'passed' or result.get('kind') == 'game_play':
                with output_directory(args['output']) as stage:
                    write_json(stage / 'simulation.json', result)
                    finish(stage, request['inputs'], kind='simulation')
        elif op == 'simulate' and 'mapping' in args:
            raise ValueError('mapping 仅用于选择 GIL 内要运行的脚本，场景配置由配置文件指定挂载。')
        elif op == 'simulate' and 'recording' in args and Path(args['spec']).name == 'manifest.json':
            from miliastra.client.feedback import review
            manifest = Path(args['spec'])
            panel = read_json(manifest).get('evidence', {}).get('playtest', {}).get('scope') == 'local_mounted_ui'
            if not panel and manifest.parent.name != 'level':
                raise ValueError('网页反馈需要对应作品 level 目录内的 manifest.json')
            result = review(manifest.parent if panel else manifest.parent.parent, args['recording'],
                            args['output'], expected_manifest=manifest, compare=args.get('compare', False))
            if result.get('screens'):
                result['_inline_previews'] = [_inline_png(
                    (Path(args['output']) / s['file']).read_bytes(), '反馈时刻，玩家 {} 的本地重放'.format(s['player'])
                ) for s in result['screens']]
            if result.get('preview'):
                png = Path(args['output']) / 'preview.png'
                if result.get('original', {}).get('preview'):
                    original = png.parent / result['original']['preview']
                    result['_inline_previews'] = [_inline_png(original.read_bytes(), '上一版反馈时刻'),
                                                  _inline_png(png.read_bytes(), '相同操作在新版的结果')]
                else:
                    result['_inline_previews'] = [_inline_png(png.read_bytes(), '反馈时刻的本地重放')]
        elif op == 'simulate' and 'recording' in args:
            from beyond_backend import run
            result = run(args['spec'], None, args['output'], preview=True,
                         recording=args['recording'], compare=args.get('compare', False))
            directory = Path(result.pop('output'))
            previews = []
            for key, caption in [('original', '原记录'), ('observation', '本次重放')]:
                image = result[key]['image']
                if key == 'original' and image == result['observation']['image']:
                    continue
                if image and (directory / 'frames' / (image + '.png')).is_file():
                    previews.append(_inline_png((directory / 'frames' / (image + '.png')).read_bytes(), caption))
            result['_inline_previews'] = previews
        elif op=='simulate' and args.get('preview'):
            from beyond_backend import run
            result = run(args['spec'], None, args['output'], preview=True)
            output = result.pop('output', None)
            diagnostics = result.pop('diagnostics_output', None)
            directory = output or diagnostics
            if directory and result['preview_generated']:
                caption = '界面软件预览' if output else '界面预览失败时的画面'
                result['_inline_previews'] = [_inline_png((Path(directory) / 'preview.png').read_bytes(), caption)]
        elif op=='simulate':
            from joint_simulator import evaluate,load_scenario
            from authoring_io import output_directory,finish
            spec,base,inputs=load_scenario(args['spec'])
            result=evaluate(spec,base,expected_inputs=inputs,capture='screens')
            pictures = result.pop('_observed_images', {})
            if result['status']=='passed':
                with output_directory(args['output'])as stage:
                    _write_observations(stage, result, pictures)
                    write_json(stage/'simulation.json',result)
                    finish(stage,{**request['inputs'],**result['inputs']},kind='simulation')
            if pictures:
                result['_inline_previews'] = _observations(result, pictures)
        elif op=='experiment_run':
            from experiments import build
            result=build(args['spec'],args['output'])
        elif op=='experiment_compare':
            from experiments import compare
            result=compare(read_json(args['input']),read_json(args['other']))
        elif op=='logs_diagnose':
            from log_diagnostics import diagnose
            result=diagnose(args['spec'], read_roots=mounted)
        elif op=='verify':
            from delivery_verify import verify
            if Path(args['input']).name!='manifest.json':raise ValueError('Verification input must be manifest.json')
            result=verify(Path(args['input']).parent,args.get('rebuild',False),args.get('portable',False),
                          args.get('trusted_inputs_sha256'),artifacts_only=args.get('artifacts_only',False))
        elif op == 'test_creation':
            from game_draft import trial
            result = trial(scratch)
        elif op in ('produce', 'create_game'):
            from production_core import produce,produce_summary,ProductionError
            try:
                if op == 'create_game':
                    from game_draft import create
                    result = create(**args)
                else:
                    result=produce(args['spec'],args['output'])
                continuation = production_continuation(result, request)
                if op == 'create_game' or args.get('summary'):
                    result=produce_summary(result)
                result['continuation'] = continuation
                if preview := continuation.get('preview'):
                    caption = '本次关卡的软件预览' if preview['artifact_scope'] == 'final_gil' else '独立场景的软件预览'
                    png = Path(args['output']) / Path(preview['path']).relative_to(request['destination'])
                    result['_inline_previews'] = [_inline_png(png.read_bytes(), caption)]
            except ProductionError as exc:
                result={'status':'failed','error':str(exc),'evidence':exc.production_evidence,
                        'diagnostics':getattr(exc,'diagnostics',[])}
        elif op=='native_apply':
            from miliastra.native.changes import save_reviewed_copy
            from authoring_io import output_directory,finish
            with output_directory(args['output'])as stage:
                result = save_reviewed_copy(Path(args['input']).read_bytes(), read_json(args['plan']),
                                            Path(args['plan']).parent, stage / 'level.gil', source_roots=mounted)
                write_json(stage/'native-report.json',result)
                if 'layout_bindings' in result:write_json(stage/'layout-bindings.json',result['layout_bindings'])
                finish(stage,{**request['inputs'],**result['inputs']},kind='native-apply')
        else:raise ValueError('Unknown worker operation')
    write_json(result_path,result)

if __name__=='__main__':
    try:
        main()
    except ValueError as exc:
        write_json(sys.argv[2], input_failure(exc))

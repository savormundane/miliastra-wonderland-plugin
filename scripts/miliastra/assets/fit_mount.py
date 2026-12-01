"""Assemble fitted rectangle data and an identically bound software preview."""

import math
from authoring_io import PLUGIN, resolve, sha, sha_file, write_json
from miliastra.assets.core import PLAYER_SCREEN_CONTROLS
from miliastra.assets.pipeline import lua

RENDERER = PLUGIN / 'scripts/runtime_rectangle_mount.lua'
PLATFORMS = ('KEYBOARD', 'TOUCHSCREEN', 'CONTROLLER_CONSOLE', 'CONTROLLER_MOBILE')


def bind_gil(mount, base, inputs, container_index=None):
    from miliastra.native.client_lua import resolve_mount

    source = resolve(base, mount['gil'])
    data = source.read_bytes()
    if sha(data) != mount['sha256']:
        raise ValueError('挂载关卡摘要已变化。请重新核对模板和目标控件后试算。')
    inputs[str(source)] = mount['sha256']
    binding = resolve_mount(data, mount['control'], mount['template'])
    text_index = mount.get('textbox_template_index')
    if container_index is not None or text_index is not None:
        from level_authoring import inspect_bindings

        ui = inspect_bindings(data)
        if text_index is not None and any(row['parent'] == binding['template_index'] for row in ui['controls']):
            raise ValueError('图片模板带有子控件，实际实例数会超过图层报告。请改用单个图片根控件的模板。')
        for index, kind, label in ((container_index, 'container', '动画空容器'), (text_index, 'text', '文本框')):
            if index is None:
                continue
            matches = [r for r in ui['templates'] if r['instantiation_index'] == index]
            if (len(matches) != 1 or matches[0]['kind'] != kind
                    or not matches[0]['reciprocal_reference_verified']
                    or any(r['parent'] == index for r in ui['controls'])):
                raise ValueError(f'关卡中的{label}模板须有可回读的模板关联与无子控件的根，请核对索引。')
    resolved = {k: mount[k] for k in ('width', 'height', 'circle_image_id', 'textbox_template_index', 'max_bytes')
                if k in mount}
    return {**resolved, 'template_index': binding['template_index']}, binding


def check_mount_budget(control_budget):
    if type(control_budget) is not int or control_budget < 0:
        raise ValueError('生成挂载 Lua 前，请先填写当前界面可新增的控件数。试算使用 --max-controls，拟合配置使用 max_controls 或 max_total_controls。')
    if control_budget > PLAYER_SCREEN_CONTROLS:
        raise ValueError(f'可新增的控件数不能超过单屏同时显示上限 {PLAYER_SCREEN_CONTROLS}。请扣除现有界面占用后再填写预算。')


def render_mounted_asset(stage, mount):
    """Run the delivered script once; publish a framed image and the original canvas."""
    import shutil
    import subprocess
    import tempfile
    from pathlib import Path
    from PIL import Image
    from beyond_backend import run

    # A dot is not allowed in layer names, so this directory cannot replace a fitted layer.
    dest = stage / 'asset.preview'
    dest.mkdir()
    receipt = {'status': 'failed', 'layer': 'software_preview', 'script_sha256': mount['sha256'],
               'renderer_started': False,
               'screenshot': None, 'full_canvas': None, 'report': 'asset.preview/report.json',
               'diagnostics': []}
    if not mount['preview_spec']:
        receipt['diagnostics'] = [{'code': 'asset.preview_unavailable', 'message': mount['preview_message']}]
    else:
        with tempfile.TemporaryDirectory(prefix='miliastra-preview-') as work:
            try:
                result = run(stage / mount['preview_spec'], None, Path(work) / 'frame', preview=True)
            except (ValueError, OSError, subprocess.SubprocessError) as exc:
                receipt['renderer_started'] = None
                receipt['diagnostics'] = [{'code': 'asset.preview_failed',
                                           'message': '素材已生成，挂载预览未完成。请核对本地运行环境后重试。',
                                           'detail': str(exc)}]
            else:
                rendered = Path(result['output'] or result['diagnostics_output'])
                receipt.update(status=result['status'], diagnostics=result['diagnostics'], renderer_started=True)
                shutil.copyfile(rendered / 'external-simulation.json', dest / 'report.json')
                if (rendered / 'render.json').is_file():
                    shutil.copyfile(rendered / 'render.json', dest / 'render.json')
                if result['preview_generated']:
                    shutil.copyfile(rendered / 'preview.png', dest / 'preview.png')
                    with Image.open(dest / 'preview.png') as frame:
                        # Our mounted project centers the declared frame. Keep its transparent
                        # margins and any visible art that moves beyond them, within this canvas.
                        x = (frame.width - mount['width']) / 2
                        y = (frame.height - mount['height']) / 2
                        window = (max(0, math.floor(x)), max(0, math.floor(y)),
                                  min(frame.width, math.ceil(x + mount['width'])),
                                  min(frame.height, math.ceil(y + mount['height'])))
                        ink = frame.getchannel('A').getbbox() or window
                        crop = [min(window[0], ink[0]), min(window[1], ink[1]),
                                max(window[2], ink[2]), max(window[3], ink[3])]
                        frame.crop(crop).save(dest / 'asset.png')
                    receipt.update(screenshot='asset.preview/asset.png', full_canvas='asset.preview/preview.png',
                                   crop_box=crop, mount_size=[mount['width'], mount['height']],
                                   screenshot_sha256=sha_file(dest / 'asset.png'))
                elif receipt['status'] == 'passed':
                    receipt.update(status='failed', diagnostics=[{'code': 'asset.preview_image_missing',
                                                                  'message': '挂载检查完成，但未生成可显示的素材画面。'}])
    if not (dest / 'report.json').exists():
        write_json(dest / 'report.json', receipt)
    return receipt


def layer_motion(spec, names):
    """Bind translation tracks to the same layer order used for rendering."""
    tracks = spec.get('tracks')
    loop = spec.get('loop', False)
    if (set(spec) - {'tracks', 'loop', 'container_template_index'} or type(loop) is not bool
            or not isinstance(tracks, dict) or not tracks or set(tracks) - set(names)):
        raise ValueError('motion.tracks 须按输入图层名称填写，loop 可设为 true 或 false。')
    duration = 0
    for name, keys in tracks.items():
        if not isinstance(keys, list) or len(keys) < 2:
            raise ValueError(f'动画图层 {name} 至少需要两个关键帧。')
        last = -1
        for key in keys:
            if (not isinstance(key, list) or len(key) != 3 or
                    any(type(v) not in (int, float) or not math.isfinite(v) for v in key)
                    or key[0] <= last):
                raise ValueError(f'图层 {name} 的关键帧须为 [秒, dx, dy]，时间严格递增。')
            last = key[0]
        if keys[0] != [0, 0, 0] or (loop and keys[-1][1:] != [0, 0]):
            raise ValueError(f'图层 {name} 须从 [0, 0, 0] 开始，循环轨道的末帧须回到原位。')
        duration = max(duration, last)
    result = {'tracks': [tracks.get(name, []) for name in names], 'loop': loop, 'duration': duration}
    if 'container_template_index' in spec:
        index = spec['container_template_index']
        if type(index) is not int or not 0 < index <= 0x7fffffff:
            raise ValueError('motion.container_template_index 须为已有空容器模板的正整数索引。')
        result['container_template_index'] = index
    return result


def deliver(stage, layers, mount, inputs, *, control_budget, gil_binding=None):
    check_mount_budget(control_budget)
    labels = sum(row['controls'] for row in layers if row.get('target') == 'text')
    images = sum(row['controls'] for row in layers if row.get('target') != 'text')
    groups = sum(row.get('container_controls', 0) for row in layers)
    count = images + labels + groups
    if count > control_budget:
        raise ValueError(f'挂载这张素材要新增 {count} 个控件，超过可新增的 {control_budget} 个。')
    data = [
        (stage / row['name'] / 'data.lua').read_text(encoding='utf-8').strip()
        for row in layers
    ]
    inputs[str(RENDERER)] = sha_file(RENDERER)
    layout = ''
    text_layers = [row for row in layers if row.get('target') == 'text']
    if text_layers:
        layout_file = PLUGIN / 'scripts/runtime_text_row_layout.lua'
        inputs[str(layout_file)] = sha_file(layout_file)
        layout = layout_file.read_text(encoding='utf-8') + '\n'
    source = stage / 'mounted.lua'
    note = (
        '-- The template index is resolved from the bound GIL.\n'
        if gil_binding else
        '-- Set template_index to the rectangular image template in the target level.\n'
    )
    source.write_text(
        note
        + 'local MOUNT = ' + lua(mount) + '\n'
        + 'local LAYERS = {\n'
        + ''.join('(function()\n' + code + '\nend)(),\n' for code in data)
        + '}\n'
        + layout
        + RENDERER.read_text(encoding='utf-8'),
        encoding='utf-8',
        newline='\n',
    )
    report = {'script': source.name, 'sha256': sha_file(source), **mount,
              'controls': count, 'control_budget': control_budget,
              'mount_point': 'client container', 'template_kind': 'rectangular image'}
    if groups or text_layers:
        report.update(image_controls=images, container_controls=groups)
    if text_layers:
        report.update(textbox_controls=labels, text_utf8_bytes=sum(row['text_utf8_bytes'] for row in text_layers),
                      lua_utf8_bytes=source.stat().st_size, template_kind='layered',
                      font_calibration='beyond-windows-32')
    if gil_binding:
        report['gil_binding'] = gil_binding
    duration = None
    if 'motion' in mount:
        times = (key[0] for keys in mount['motion']['tracks'] for key in keys if key[1] or key[2])
        duration = min(1.0, min(times, default=0))
    native = any(row.get('target') == 'native-ellipses' for row in layers)
    # The bundled software renderer maps StaticReference 100002 to a solid circle.
    if native and mount['circle_image_id'] != 100002:
        return {**report, 'preview_spec': None, 'preview_binding': 'unmapped_circle_image',
                'preview_message': '已保留关卡圆形图片资源 ID。软件预览没有对应圆形贴图，请在关卡中检查 mounted.lua。'}
    noun = '图片图元' if native else '拟合矩形'
    ready = (f'已创建 {labels} 个图元文本框、{images} 个图片控件。' if text_layers
             else f'已创建 {images} 个{noun}。')
    write_mount_preview(stage, mount, report['sha256'], 'image', ready, duration)
    return {**report, 'preview_spec': 'beyond.json', 'preview_binding': 'explicit_software_template'}


def write_mount_preview(stage, mount, script_sha256, template_kind, ready_message, duration=None):
    """Give the exported mounted.lua a local template and a matching startup check."""
    canvas = 'pc-16-9'
    box = {'scale': {'x': 1, 'y': 1, 'z': 1}, 'rotation': {'x': 0, 'y': 0, 'z': 0},
           'anchorMin': {'x': 0.5, 'y': 0.5}, 'anchorMax': {'x': 0.5, 'y': 0.5},
           'offset': {'x': 0, 'y': 0}, 'pivot': {'x': 0.5, 'y': 0.5},
           'size': {'x': mount['width'], 'y': mount['height']}}
    fullscreen = {**box, 'anchorMin': {'x': 0, 'y': 0}, 'anchorMax': {'x': 1, 'y': 1},
                  'size': {'x': 0, 'y': 0}}
    root = {'id': 'canvas', 'kind': 'server-container', 'name': 'Canvas',
            'transformByPlatform': dict.fromkeys(PLATFORMS, fullscreen)}
    container = {'id': 'fit-root', 'kind': 'container', 'name': 'Fitted image',
                 'transformByPlatform': dict.fromkeys(PLATFORMS, box), 'children': []}
    tile = {'id': 'fit-tile', 'kind': template_kind, 'name': 'Fitted ' + template_kind,
            'guid': mount['template_index'],
            'transformByPlatform': dict.fromkeys(PLATFORMS, box), 'children': []}
    if template_kind == 'image':
        tile.update(name='Fitted rectangle', imageSource='StaticReference', imageId=100001, imageType='Stretch')
    templates = [tile]
    if 'textbox_template_index' in mount:
        templates.append({'id': 'fit-label', 'kind': 'textbox', 'name': 'Pixel row',
                          'guid': mount['textbox_template_index'],
                          'transformByPlatform': dict.fromkeys(PLATFORMS, box), 'children': []})
    group_index = mount.get('motion', {}).get('container_template_index')
    if group_index:
        templates.append({**container, 'id': 'fit-motion-group', 'name': 'Motion layer', 'guid': group_index})
    server = 'server-control-template'
    client = 'client-control-template'
    write_json(stage / 'beyond-project.json', {
        'format': 'qxqy-simulator-save', 'version': 4,
        'activeAssetType': server,
        'assets': {
            'server': {'layoutSchemaVersion': 2, 'canvasId': canvas, 'meta': {'assetType': server},
                       'root': {**root, 'children': [container]}, 'selectedId': container['id']},
            'client': {'layoutSchemaVersion': 2, 'canvasId': canvas, 'meta': {'assetType': client},
                       'root': {**root, 'children': templates}, 'selectedId': tile['id']},
        },
    })
    write_json(stage / 'beyond.json', {
        'schema': 2, 'project': 'beyond-project.json',
        'scripts': [{'source': 'mounted.lua', 'sha256': script_sha256,
                     'controlId': container['id'], 'controlAsset': server, 'path': 'mounted'}],
        'case': {'format': 'qxqy-autotest', 'version': 1, 'name': 'Mounted asset',
                 **({'duration': duration} if duration is not None else {}),
                 'events': [], 'asserts': [{'kind': 'log', 'contains': ready_message}]},
    })

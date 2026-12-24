"""Pictures in layers, taken apart into interface controls, with a script that puts them on the screen and moves them."""
import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

from PIL import Image

from authoring_io import DiagnosticError, finish, output_directory, read_json, sha, sha_file, write_json
from miliastra.assets.core import ASSET_GENERATOR, open_single_image
from miliastra.assets.pipeline import EXACT_MAX_PIXELS, MAX_SOURCE_PIXELS, lua, wrong

FIELDS = ('schema', 'max_controls', 'max_total_controls', 'gia', 'gia_mode', 'mount', 'motion')
MOUNT = ('template_index', 'width', 'height'), ('gil', 'sha256', 'template', 'control', 'width', 'height')
GONE = {'budget', 'work', 'seed', 'alpha_min', 'target_error', 'regions', 'anchor', 'shapes'}


def parameters(spec: Any) -> dict[str, Any]:
    """The settings: how many controls, whether to write a GIA, where the script goes and how layers move."""
    if not isinstance(spec, dict) or type(spec.get('schema')) is not int or spec['schema'] != 2:
        raise ValueError('拟合配置须是 schema 2')
    if GONE & set(spec):
        raise ValueError(f"拟合配置不再需要 {'、'.join(sorted(GONE & set(spec)))}，删掉即可；用 max_controls 写最多用多少个控件")
    if set(spec) - set(FIELDS):
        raise ValueError(f"拟合配置不认识 {'、'.join(sorted(set(spec) - set(FIELDS)))}，可以写 {'、'.join(FIELDS)}")
    cfg = {'max_controls': 120, 'gia': False, **spec}
    for key in ('max_controls', 'max_total_controls'):
        if key in cfg and (type(cfg[key]) is not int or not 0 <= cfg[key] <= 10000):
            raise ValueError(f'{key} 须是 0–10000 的整数')
    if type(cfg['gia']) is not bool:
        raise ValueError('gia 写 true 或 false')
    if 'gia_mode' in cfg and (cfg['gia_mode'] not in ('beyond', 'classic') or not cfg['gia']):
        raise ValueError('gia_mode 只能是 beyond 或 classic，且需同时设 gia=true')
    if 'motion' in cfg and ('mount' not in cfg or not isinstance(cfg['motion'], dict)):
        raise ValueError('分层动画需要 motion 对象和 mount 挂载配置。')
    if 'mount' in cfg:
        from miliastra.assets.fit_mount import check_mount_budget

        check_mount_budget(spec.get('max_total_controls', spec.get('max_controls')))
        mount = cfg['mount']
        index = lambda key: type(mount.get(key)) is int and 0 < mount[key] <= 0x7fffffff
        if not isinstance(mount, dict) or set(mount) - {'textbox_template_index', 'max_bytes'} not in map(set, MOUNT) or not index('width') or not index('height'):
            raise ValueError('mount 写 template_index（图片模板索引），或 gil、sha256、template 和 control，再写正整数 width 和 height')
        for key in ('template_index', 'textbox_template_index', 'max_bytes'):
            if key in mount and not index(key):
                raise ValueError(f'mount.{key} 须是正整数')
        if 'gil' in mount and (not isinstance(mount['gil'], str) or not mount['gil'].strip() or not isinstance(mount['sha256'], str)
                               or not re.fullmatch('[0-9a-f]{64}', mount['sha256']) or mount['template'] is None):
            raise ValueError('mount.gil 需要关卡文件路径、它的 SHA-256 和已有的图片模板')
    return cfg


def geimg(spec: Any, canvas: Any) -> dict[str, Any]:
    """The turned ellipses of a GEIMG v1 file as interface elements."""
    if not isinstance(canvas, list) or len(canvas) != 2 or any(type(v) is not int or v < 1 for v in canvas):
        raise ValueError('GEIMG 图层的 canvas 需为 [宽, 高]')
    rows = spec.get('shapes')
    if spec.get('format_version') != 1 or spec.get('space') != 'source_image_pixels' or not isinstance(rows, list) or 'count' in spec and spec['count'] != len(rows):
        raise ValueError('需提供 geimg-shapes v1、source_image_pixels 坐标的图元文件，count 应与数量一致')
    made = []
    for n, row in enumerate(rows, 1):
        kind = row.get('t') if isinstance(row, dict) else None
        if kind not in ('circle', 'ellipse', 'line'):
            raise ValueError(f'GEIMG 第 {n} 项需要 circle、ellipse 或 line。')
        x, y, rx, ry, turn = (row.get(k) for k in (('x', 'y', 'r', 'r', None) if kind == 'circle' else ('x', 'y', 'rx', 'ry', 'a')))
        turn, color = turn or 0, row.get('rgba')
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (x, y, rx, ry, turn)) or min(rx, ry) <= 0 or \
                not isinstance(color, list) or len(color) != 4 or any(type(v) is not int or not 0 <= v <= 255 for v in color):
            raise ValueError(f'GEIMG 第 {n} 项缺少有效的坐标、半轴、弧度或 RGBA。')
        if color[3]:
            made.append({'image': 100002, 'position_px': [x - canvas[0] / 2, canvas[1] / 2 - y], 'size_px': [2 * rx, 2 * ry], 'rotation_deg': -math.degrees(turn),
                         'color': '#%02X%02X%02X' % tuple(color[:3]), 'opacity': color[3] / 255})
    return {'elements': made, 'size': canvas}


def _layers(source: Path, inputs: dict[str, str]) -> list[dict[str, Any]]:
    """What each layer is made from: an image, or elements that are drawn as they are."""
    from miliastra.native.pictures import read

    listed: list[Any] = [{'name': 'image', 'source': source.name}]
    if source.suffix.lower() == '.json':
        inputs[str(source)] = sha_file(source)
        spec = read_json(source)
        if isinstance(spec, dict) and 'layers' in spec:
            if set(spec) != {'schema', 'layers'} or spec['schema'] != 1 or not isinstance(spec['layers'], list) or not spec['layers']:
                raise ValueError('分层清单写 {"schema": 1, "layers": [{"name": …, "source": …}]}')
            listed = spec['layers']
    names, made = set(), []
    for layer in listed:
        name = layer.get('name') if isinstance(layer, dict) else None
        if not isinstance(name, str) or not re.fullmatch('[A-Za-z0-9_-]+', name) or name in names or not isinstance(layer.get('source'), str) or \
                set(layer) not in ({'name', 'source'}, {'name', 'source', 'canvas'}, {'name', 'source', 'render'}):
            raise ValueError('每个图层写不重复的 name（字母、数字、_ 或 -）和 source，可加 canvas 或 render')
        names.add(name)
        path = (source.parent / layer['source']).resolve()
        if not path.is_relative_to(source.parent):
            raise ValueError('图层文件须在清单所在的目录里')
        inputs[str(path)] = sha_file(path)
        row: dict[str, Any] = {'name': name, 'digest': inputs[str(path)], 'text': 'render' in layer}
        if row['text'] and layer['render'] != 'rgba-rows':
            raise ValueError('render 只能写 "rgba-rows"')
        if path.suffix.lower() == '.json':
            spec = read_json(path)
            if isinstance(spec, dict) and spec.get('format') == 'geimg-shapes':
                if row['text']:
                    raise ValueError('GEIMG 图层请使用图片模板。')
                row['drawing'] = geimg(spec, layer.get('canvas'))
            elif row['text']:
                from miliastra.assets.pipeline import procedural

                row['image'] = procedural(spec, max_pixels=EXACT_MAX_PIXELS)
            else:
                row['drawing'] = read(spec)
                if any('text' in e for e in row['drawing']['elements']) or 'mask' in row['drawing']:
                    raise ValueError(f'图层 {name}：挂载的图形不支持文字和 mask')
        else:
            if 'canvas' in layer:
                raise ValueError('图片图层直接使用图片尺寸，canvas 只用于 GEIMG 图元。')
            with open_single_image(path, MAX_SOURCE_PIXELS) as image:
                row['image'] = image.convert('RGBA')
        row['size'] = row['drawing']['size'] if 'drawing' in row else list(row['image'].size)
        made.append(row)
    return made


def build(source: str | Path, spec_path: str | Path, out: str | Path, *, preview: bool = False) -> dict[str, Any]:
    from miliastra.assets.shapes import drawing as drawn, pack
    from miliastra.assets.fit_mount import bind_gil, deliver, layer_motion, render_mounted_asset
    from miliastra.native.ui_gia import image_group_gia
    from miliastra.native.ui_preview import render

    source, spec_path = Path(source).resolve(), Path(spec_path).resolve()
    raw = spec_path.read_bytes()
    cfg = parameters(json.loads(raw.decode('utf-8-sig')))
    mount, motion = cfg.get('mount'), cfg.get('motion')
    if preview and not mount:
        raise DiagnosticError('asset.preview_mount_required', '需要在制作配置中填写 mount 和控件预算，才能运行挂载 Lua 并显示素材。')
    inputs, bound = {str(spec_path): sha(raw)}, None
    if mount and 'gil' in mount:
        mount, bound = bind_gil(mount, spec_path.parent, inputs, (motion or {}).get('container_template_index'))
    layers = _layers(source, inputs)
    if mount and len({tuple(row['size']) for row in layers}) != 1:
        raise ValueError('挂载的图层须使用同样大小的画布')
    if motion:
        mount['motion'] = layer_motion(motion, [row['name'] for row in layers])
    if mount:
        used = [mount[k] for k in ('template_index', 'textbox_template_index') if k in mount] + [v for k, v in (motion or {}).items() if k == 'container_template_index']
        if len(used) != len(set(used)):
            raise ValueError('图片、文本框和动画空容器须使用各自的模板索引。')

    # What is drawn as it stands is counted first; the images share what is left.
    total = cfg.get('max_total_controls', cfg['max_controls'])
    for row in layers:
        moving = bool(motion) and 'container_template_index' in motion and row['name'] in motion['tracks']
        if row['text']:
            if not mount or 'textbox_template_index' not in mount or cfg['gia']:
                raise ValueError('render="rgba-rows" 需要 mount.textbox_template_index，且不能同时输出 GIA。')
            row['tiles'], row['raster'] = _text_rows(row, mount)
            row['controls'] = len(row['tiles'])
        elif 'drawing' in row:
            row['controls'] = len(row['drawing']['elements'])
        else:
            row['controls'] = None if row['image'].getchannel('A').getbbox() else 0
        row['group'] = int(moving and row['controls'] != 0)
    open_rows = [row for row in layers if row['controls'] is None]
    left = total - sum(row['group'] + (row['controls'] or 0) for row in layers)
    if left < len(open_rows) or any((row['controls'] or 1) + row['group'] > cfg['max_controls'] for row in layers):
        needed = total - left + len(open_rows)
        raise ValueError(f'素材至少需要 {needed} 个控件（图元、文本框和运动层的容器），超过了预算（max_controls 或 max_total_controls）')
    for n, row in enumerate(open_rows):
        share = min(cfg['max_controls'] - row['group'], left // len(open_rows) + (n < left % len(open_rows)))
        row['drawing'] = drawn(row['image'], share)
        row['controls'] = len(row['drawing']['elements'])

    with output_directory(out) as stage:
        catalog, pictures = [], []
        for row in layers:
            dest = stage / row['name']
            dest.mkdir()
            size = [math.ceil(v) for v in row['size']]
            entry = {'name': row['name'], 'path': row['name'] + '/asset.json', 'target': 'text' if row['text'] else 'shapes', 'controls': row['controls'], 'container_controls': row['group']}
            if row['text']:
                from miliastra.assets.rich_rows import data_lua as text_lua

                payload, picture = text_lua(row['tiles'], source_size=row['size'], grid_size=row['raster'].size), row['raster'].resize(size, Image.Resampling.NEAREST)
                entry['text_utf8_bytes'] = sum(len(tile['text'].encode('utf-8')) for tile in row['tiles'])
                data: dict[str, Any] = {'tiles': row['tiles']}
            else:
                drawing = row.get('drawing', {'elements': [], 'size': row['size']})
                data = pack(drawing)
                payload, picture = 'return ' + lua({'w': row['size'][0], 'h': row['size'][1], **data}) + '\n', render(drawing, size)
                if cfg['gia'] and drawing['elements']:
                    (dest / 'asset.gia').write_bytes(image_group_gia(drawing, row['name'], cfg.get('gia_mode', 'beyond'))[0])
            if 'image' in row and not row['text']:
                entry['error'] = wrong(picture, row['image'])
            (dest / 'data.lua').write_text(payload, encoding='utf-8', newline='\n')
            entry['lua_utf8_bytes'] = len(payload.encode('utf-8'))
            picture.save(dest / 'preview.png')
            write_json(dest / 'asset.json', {'schema': 1, 'generator': ASSET_GENERATOR, 'target': entry['target'], 'source_sha256': row['digest'], 'source_size': row['size'],
                                             'grid_size': list(row['raster'].size) if row['text'] else size, 'controls': row['controls'], 'data': data})
            catalog.append(entry)
            pictures.append(picture)
        summary: dict[str, Any] = {'schema': 2, 'layers': catalog, 'max_total_controls': total, 'total_controls': sum(row['controls'] + row['group'] for row in layers),
                                   'total_lua_utf8_bytes': sum(row['lua_utf8_bytes'] for row in catalog)}
        if len(pictures) > 1 and len({p.size for p in pictures}) == 1:
            whole = Image.new('RGBA', pictures[0].size)
            for picture in pictures:
                whole.alpha_composite(picture)
            whole.save(stage / 'preview.png')
            summary['composite_preview'] = 'preview.png'
        if mount:
            summary['mount'] = deliver(stage, catalog, mount, inputs, control_budget=total, gil_binding=bound)
        if preview:
            actual = render_mounted_asset(stage, summary['mount'])
            summary.update(status=actual['status'], asset_preview=actual)
        write_json(stage / 'catalog.json', summary)
        return finish(stage, inputs, kind='asset-fit', editor='not_checked', host='not_checked',
                      **{k: summary[k] for k in ('layers', 'composite_preview', 'mount', 'status', 'asset_preview', 'total_controls') if k in summary})


def _text_rows(row: dict[str, Any], mount: dict[str, Any]) -> tuple[list[dict[str, Any]], Image.Image]:
    """A layer drawn with coloured text, a line of pixels to a text box."""
    from miliastra.assets.pipeline import compile_grid

    image = row['image']
    scale = min(mount['width'] / image.width, mount['height'] / image.height)
    grid = tuple(max(1, round(side * scale)) for side in image.size)
    if math.prod(grid) > EXACT_MAX_PIXELS:
        raise ValueError('彩色文本行的显示网格最多 65,536 个像素，请减小挂载宽高。')
    raster, data, _ = compile_grid(image, grid, 'text', {'text_mode': 'rgba-rows-v1', 'columns': 64, 'max_bytes': mount.get('max_bytes', 4096)})
    if image.getchannel('A').getbbox() and not data['tiles']:
        raise ValueError(f"图层 {row['name']} 在显示尺寸中丢失全部可见像素，请提高挂载宽高。")
    return data['tiles'], raster


def main(argv=None):
    parser = argparse.ArgumentParser(prog='qianxing.py assets fit', description='把一张或多层图片拆成界面控件，附可以直接挂载的脚本')
    parser.add_argument('source', help='图片、图形 JSON 或分层清单')
    parser.add_argument('--spec', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--preview', action='store_true', help='运行挂载 Lua 并附上画面')
    args = parser.parse_args(argv)
    result = build(args.source, args.spec, args.out, preview=args.preview)
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result.get('status') == 'failed' else 0


if __name__ == '__main__':
    raise SystemExit(main())

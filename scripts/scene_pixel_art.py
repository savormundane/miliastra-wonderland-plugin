"""Turn a picture into a wall or floor of coloured blocks as a static scene GIA.

Colour matching, block templates and per-template scale come unchanged from the
vendored UGC-File-Generate-Utils (config/block_config.py and
helper/block_helper.py). The records are written with this plugin's static
scene GIA writer and read back before the output directory is kept.
"""
import contextlib
import hashlib
import importlib.util
import sys
import types
from pathlib import Path

from authoring_io import PLUGIN, finish, output_directory, read_json, sha, write_json
from miliastra.native.scene import OBJECT_ID_END, OBJECT_ID_START, read_gia, static_gia, vector

UPSTREAM = PLUGIN / 'vendor' / 'ugc-file-generate-utils'
# Upstream axis choices: 1 = vertical wall (default), 2 = floor.
PLANES = {'wall': ('x', 'y', 'z'), 'floor': ('x', 'z', 'y')}
MAX_SIDE = 512


@contextlib.contextmanager
def _upstream_modules():
    """Load block_helper with its own `config.block_config` import, then remove the temporary names."""
    source = read_json(UPSTREAM / 'SOURCE.json')
    for name, record in source['files'].items():
        if hashlib.sha256((UPSTREAM / name).read_bytes()).hexdigest() != record['sha256']:
            raise ValueError('随包 UGC-File-Generate-Utils 文件与 SOURCE.json 不一致：' + name)
    saved = {k: sys.modules.get(k) for k in ('config', 'config.block_config')}
    try:
        spec = importlib.util.spec_from_file_location('config.block_config', UPSTREAM / 'block_config.py')
        config = importlib.util.module_from_spec(spec)
        package = types.ModuleType('config')
        package.block_config = config
        sys.modules['config'], sys.modules['config.block_config'] = package, config
        spec.loader.exec_module(config)
        spec = importlib.util.spec_from_file_location('ugc_block_helper', UPSTREAM / 'block_helper.py')
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        yield source, config.BlockConfig, helper.BlockHelper
    finally:
        for key, module in saved.items():
            if module is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = module


def _pixels(image, width, height):
    from PIL import Image
    with Image.open(image) as img:
        img = img.convert('RGBA')
        if width is None and height is None:
            width = min(img.width, 64)
        if height is None:
            height = max(1, round(img.height * width / img.width))
        elif width is None:
            width = max(1, round(img.width * height / img.height))
        if not (1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE):
            raise ValueError(f'输出宽高需在 1–{MAX_SIDE} 格之间')
        img = img.resize((width, height), Image.LANCZOS)
        # Row 0 is the bottom row, as upstream get_pixel_colors flips the picture.
        return [[img.getpixel((x, y)) for x in range(width)] for y in range(height - 1, -1, -1)], (width, height)


def blocks(image, *, width=None, height=None, scale=0.1, plane='wall', alpha_threshold=128, origin=(0, 0, 0)):
    if plane not in PLANES:
        raise ValueError('plane 只能是 wall（竖墙）或 floor（地面）')
    if type(scale) not in (int, float) or not 0.001 <= scale <= 100:
        raise ValueError('scale 需为 0.001–100 的数值（每格边长，米）')
    if type(alpha_threshold) is not int or not 0 <= alpha_threshold <= 255:
        raise ValueError('alpha-threshold 需为 0–255 的整数')
    origin = vector(list(origin), 'origin')
    pixels, size = _pixels(image, width, height)
    axes = PLANES[plane]
    with _upstream_modules() as (source, config, helper):
        records = []
        for y, row in enumerate(pixels):
            for x, rgba in enumerate(row):
                if rgba[3] < alpha_threshold:
                    continue
                template = helper.find_closest_template_rgb(rgba[:3], config.AVAILABLE_BLOCKS)
                local = {'x': x * scale, 'y': y * scale, 'z': 0.0}
                position = [origin[i] + local[axis] for i, axis in enumerate(axes)]
                records.append({'template_id': template.template_id, 'name': f'Pixel_{x}_{y}',
                                'position_m': vector(position, f'Pixel_{x}_{y}'),
                                'rotation_deg': [0.0, 0.0, 0.0],
                                'scale': vector(list(helper.calculate_scale(template, scale)), 'scale', positive=True)})
    if not records:
        raise ValueError('图片在透明度阈值下没有可用像素')
    if len(records) > OBJECT_ID_END - OBJECT_ID_START + 1:
        raise ValueError('方块数超过静态物件编号范围，请缩小尺寸')
    for index, record in enumerate(records):
        record.update(record_id=OBJECT_ID_START + index, static=True)
    return records, size, source


def whitebox_blocks(image, *, width=None, height=None, scale=0.1, plane='wall', alpha_threshold=128,
                    origin=(0, 0, 0), colors=None):
    """Any-colour pixel art: whitebox cubes with a custom colour, same-colour runs merged into one cube."""
    if plane not in PLANES:
        raise ValueError('plane 只能是 wall（竖墙）或 floor（地面）')
    if type(scale) not in (int, float) or not 0.001 <= scale <= 100:
        raise ValueError('scale 需为 0.001–100 的数值（每格边长，米）')
    if type(alpha_threshold) is not int or not 0 <= alpha_threshold <= 255:
        raise ValueError('alpha-threshold 需为 0–255 的整数')
    if colors is not None and (type(colors) is not int or not 2 <= colors <= 256):
        raise ValueError('colors 需为 2–256 的整数')
    origin = vector(list(origin), 'origin')
    pixels, size = _pixels(image, width, height)
    if colors is not None:
        from PIL import Image
        flat = Image.new('RGB', size)
        flat.putdata([tuple(px[:3]) for row in reversed(pixels) for px in row])
        reduced = flat.quantize(colors=colors, dither=Image.Dither.NONE).convert('RGB')
        rows = [[reduced.getpixel((x, y)) for x in range(size[0])] for y in range(size[1] - 1, -1, -1)]
        pixels = [[(*rows[y][x], pixels[y][x][3]) for x in range(size[0])] for y in range(size[1])]
    axes = PLANES[plane]
    thickness = scale
    records = []
    width_cells, height_cells = size
    key = [[(row[x][:3] if row[x][3] >= alpha_threshold else None) for x in range(width_cells)] for row in pixels]
    used = [[False] * width_cells for _ in range(height_cells)]
    # Greedy rectangles: widen along the row, then grow over rows while the whole span matches.
    for y in range(height_cells):
        for x in range(width_cells):
            rgb = key[y][x]
            if rgb is None or used[y][x]:
                continue
            end = x + 1
            while end < width_cells and key[y][end] == rgb and not used[y][end]:
                end += 1
            top = y + 1
            while top < height_cells and all(key[top][i] == rgb and not used[top][i] for i in range(x, end)):
                top += 1
            for yy in range(y, top):
                for i in range(x, end):
                    used[yy][i] = True
            run, rows = end - x, top - y
            local = {'x': (x + run / 2) * scale, 'y': (y + rows / 2) * scale, 'z': thickness / 2}
            extent = {'x': run * scale, 'y': rows * scale, 'z': thickness}
            name = f'Pixel_{x}_{y}'
            records.append({
                'template_id': 10009001, 'name': name,
                'position_m': vector([origin[i] + local[axis] for i, axis in enumerate(axes)], name),
                'rotation_deg': [0.0, 0.0, 0.0],
                'scale': vector([extent[axis] for axis in axes], name, positive=True),
                'colour': {'rgb': (rgb[0] << 16) | (rgb[1] << 8) | rgb[2], 'opacity': 100.0, 'blend': 'cover'},
            })
    if not records:
        raise ValueError('图片在透明度阈值下没有可用像素')
    if len(records) > OBJECT_ID_END - OBJECT_ID_START + 1:
        raise ValueError('方块数超过静态物件编号范围，请缩小尺寸或减少颜色')
    for index, record in enumerate(records):
        record.update(record_id=OBJECT_ID_START + index, static=True)
    return records, size


def build(image, out, *, blocks_kind='palette', colors=None, **options):
    image = Path(image).resolve()
    raw = image.read_bytes()
    if blocks_kind == 'whitebox':
        return _build_whitebox(image, raw, out, colors=colors, **options)
    if colors is not None:
        raise ValueError('--colors 只用于 --blocks whitebox')
    records, size, source = blocks(image, **options)
    upstream_inputs = {str(UPSTREAM / name): record['sha256'] for name, record in source['files'].items()}
    with output_directory(out) as stage:
        gia = stage / 'pixel-art.gia'
        expected = [{k: r[k] for k in ('name', 'template_id', 'static', 'position_m', 'rotation_deg', 'scale', 'record_id')}
                    for r in records]
        gia.write_bytes(static_gia(expected))
        if read_gia(gia.read_bytes(), static_only=True) != expected:
            raise ValueError('静态 GIA 回读与方块布局不一致，未写出结果')
        counts = {}
        for r in records:
            counts[r['template_id']] = counts.get(r['template_id'], 0) + 1
        write_json(stage / 'blocks.json', {'schema': 1, 'size': list(size), 'blocks': expected})
        (stage / 'IMPORT.md').write_text(
            '# 导入像素方块画\n\n'
            '在超限模式的千星奇域编辑器中，通过「资产导入导出管理」加载 pixel-art.gia，转存所选资产。'
            '方块模板和配色取自 UGC-File-Generate-Utils 的方块表，导入后核对位置、颜色和数量。'
            '方块很多时导入和运行会变慢，可缩小宽高或调大每格边长。\n',
            encoding='utf-8', newline='\n')
        return finish(stage, {str(image): sha(raw), **upstream_inputs}, kind='native-static-pixel-art',
                      upstream=source['source'], size=list(size), block_count=len(records),
                      templates=dict(sorted(counts.items())), coordinates='native_world_xyz_y_up',
                      checks={'readback': 'passed', 'editor': 'not_checked', 'host': 'not_checked'})


def _build_whitebox(image, raw, out, *, colors=None, **options):
    records, size = whitebox_blocks(image, colors=colors, **options)
    keys = ('name', 'template_id', 'static', 'position_m', 'rotation_deg', 'scale', 'colour', 'record_id')
    expected = [{k: r[k] for k in keys} for r in records]
    with output_directory(out) as stage:
        gia = stage / 'pixel-art.gia'
        gia.write_bytes(static_gia(expected))
        if read_gia(gia.read_bytes(), static_only=True) != expected:
            raise ValueError('静态 GIA 回读与方块布局不一致，未写出结果')
        write_json(stage / 'blocks.json', {'schema': 1, 'size': list(size), 'blocks': expected})
        from model_preview import WALL_VIEWS, render, triangles
        render(triangles(expected), stage / 'preview.png',
               views=WALL_VIEWS if options.get('plane', 'wall') == 'wall' else None)
        (stage / 'IMPORT.md').write_text(
            '# 导入全彩像素画\n\n'
            '在超限模式的千星奇域编辑器中，通过「资产导入导出管理」加载 pixel-art.gia，转存所选资产。'
            '每个方块是一个白盒长方体，颜色写在「颜色与材质」的自定义颜色里；同一行相邻的同色像素合并成一个长方体。'
            '导入后核对颜色、位置和数量。方块很多时可减少颜色（--colors）或缩小宽高。\n',
            encoding='utf-8', newline='\n')
        return finish(stage, {str(image): sha(raw)}, kind='native-static-pixel-art', blocks='whitebox',
                      size=list(size), block_count=len(records),
                      colours=len({r['colour']['rgb'] for r in records}), coordinates='native_world_xyz_y_up',
                      checks={'readback': 'passed', 'editor': 'not_checked', 'host': 'not_checked'})

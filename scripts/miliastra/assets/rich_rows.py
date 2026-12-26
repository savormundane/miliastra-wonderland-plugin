"""Encode display pixels as bounded runs in native rich-text controls."""
from itertools import groupby
import re


def encode_rows(image, columns, max_bytes):
    pixels = image.load()
    tiles = []
    glyph = '█'
    for y in range(image.height):
        # Drop outside margins. Internal transparent cells keep the following runs aligned.
        visible = [x for x in range(image.width) if pixels[x, y][3]]
        if not visible:
            continue
        x, end = visible[0], visible[-1] + 1
        while x < end:
            if not pixels[x, y][3]:
                x += 1
                continue
            start = x
            remaining = max_bytes
            runs = []
            for rgba, values in groupby((pixels[i, y] if pixels[i, y][3] else (0, 0, 0, 0)
                                         for i in range(x, min(x + columns, end)))):
                shade = bytes(rgba if rgba[3] < 255 else rgba[:3]).hex()
                tag = f'<color=#{shade}>'
                overhead = len(tag) + len('</color>')
                length = sum(1 for _ in values)
                take = min(length, (remaining - overhead) // 3)  # █ is three UTF-8 bytes
                if take <= 0:
                    if not runs:
                        raise ValueError('每个文本框的字节预算不足以保存一个带颜色的像素。')
                    break
                runs.append(tag + glyph * take + '</color>')
                x += take
                remaining -= overhead + 3 * take
                if take < length:
                    break
            tiles.append({'x': start, 'y': y, 'width': x - start, 'height': 1,
                          'font_size': 32, 'text': ''.join(runs)})
    return {'tiles': tiles}


def data_lua(tiles, *, source_size=None, grid_size=None):
    """Keep markup out of the Lua source, expanding each native text run once at load."""
    from miliastra.assets.pipeline import lua

    rows = []
    for tile in tiles:
        runs = re.findall(r'<color=#([0-9a-f]+)>(█+)</color>', tile['text'])
        packed = ''.join(f'{color}:{len(glyphs)};' for color, glyphs in runs)
        rows.append([tile['x'], tile['y'], tile['width'], packed])
    dimensions = ''
    if source_size is not None:
        dimensions = (f'w={source_size[0]},h={source_size[1]},'
                      f'grid_width={grid_size[0]},grid_height={grid_size[1]},')
    return ('local rows = ' + lua(rows) + '\n' + '''local tiles = {}
for i, row in ipairs(rows) do
    local runs = {}
    for color, count in row[4]:gmatch("(%x+):(%d+);") do
        runs[#runs + 1] = "<color=#" .. color .. ">" .. string.rep("█", tonumber(count)) .. "</color>"
    end
    tiles[i] = {x=row[1], y=row[2], width=row[3], height=1, fontSize=32, text=table.concat(runs)}
end
''' + 'return {' + dimensions + 'tiles=tiles}\n')


def deliver_rows(stage, mount, asset, budget):
    from authoring_io import PLUGIN, sha_file
    from miliastra.assets.fit_mount import write_mount_preview
    from miliastra.assets.pipeline import lua

    mount = {**mount, 'grid_width': asset['grid_size'][0], 'grid_height': asset['grid_size'][1]}
    runtime = ((PLUGIN / 'scripts/runtime_text_row_layout.lua').read_text(encoding='utf-8') + '\n'
               + (PLUGIN / 'scripts/runtime_text_rows.lua').read_text(encoding='utf-8'))
    data = (stage / 'data.lua').read_text(encoding='utf-8')
    script = stage / 'mounted.lua'
    script.write_text('local MOUNT = ' + lua(mount) + '\nlocal DATA = (function()\n' + data +
                      'end)()\n' + runtime, encoding='utf-8', newline='\n')
    digest = sha_file(script)
    count = asset['controls']
    write_mount_preview(stage, mount, digest, 'textbox', f'已创建 {count} 个图元文本框。')
    return {'script': script.name, 'sha256': digest, **mount, 'controls': count,
            'control_budget': budget, 'template_kind': 'textbox', 'preview_spec': 'preview.json',
            'lua_utf8_bytes': script.stat().st_size, 'preview_binding': 'explicit_software_template',
            'font_calibration': 'beyond-windows-32'}

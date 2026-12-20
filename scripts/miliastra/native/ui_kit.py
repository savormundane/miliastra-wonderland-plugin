"""Themed interface kits: buttons, panels, bars, slots and whole screens built from interface shapes.

Every component is a list of interface elements (the input of ``assets ui-gia``): rectangles, ellipses,
triangles, text boxes and the rounded-rectangle and capsule composites. One theme drives colours,
corner radius and outline width, so every piece of a kit matches. Each component and screen becomes
its own interface image-group GIA, with a software preview drawn from the same elements.
"""
import json
import math
from pathlib import Path

from authoring_io import finish, output_directory, read_json, sha

THEME = {
    'surface': '#1B2433', 'surface_hi': '#26344A', 'line': '#3B4E6B',
    'accent': '#D8B46A', 'accent_dark': '#8C6A2E', 'accent_light': '#F0D9A0',
    'text': '#F3E9D2', 'text_dim': '#A9B7CC', 'text_on_accent': '#2A1E0C',
    'health': '#D9584A', 'energy': '#4FB3E8', 'success': '#5FBF6E',
    'radius': 10, 'stroke': 3,
}
KIT_KEYS = {'schema', 'name', 'theme', 'components', 'screens'}
TYPES = ('veil', 'button', 'panel', 'bar', 'slot', 'icon_frame', 'tag', 'title', 'dialog', 'minimap', 'text')


def _hex(value):
    value = value.lstrip('#')
    return [int(value[i:i + 2], 16) for i in (0, 2, 4)]


def _mix(a, b, t):
    """Blend two #RRGGBB colours; t=0 gives a."""
    ca, cb = _hex(a), _hex(b)
    return '#%02X%02X%02X' % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))


class Canvas:
    """Collects interface elements with an offset, so components can be placed inside screens."""

    def __init__(self, theme, ox=0.0, oy=0.0, name=''):
        self.t, self.ox, self.oy, self.name, self.items = theme, ox, oy, name, []

    def at(self, x, y):
        child = Canvas(self.t, self.ox + x, self.oy + y, self.name)
        child.items = self.items
        return child

    def _c(self, x, y):
        return {'x': round(self.ox + x, 2), 'y': round(self.oy + y, 2)}

    def rect(self, x, y, w, h, color, alpha=None, rotation=0):
        item = {'type': 'rectangle', 'center': self._c(x, y), 'size': {'width': w, 'height': h}, 'color': color}
        if alpha is not None:
            item['alpha'] = alpha
        if rotation:
            item['rotation'] = rotation
        self.items.append(item)

    def ellipse(self, x, y, w, h, color, alpha=None):
        item = {'type': 'ellipse', 'center': self._c(x, y), 'size': {'rx': w / 2, 'ry': h / 2}, 'color': color}
        if alpha is not None:
            item['alpha'] = alpha
        self.items.append(item)

    def triangle(self, x, y, w, h, color, rotation=0):
        self.items.append({'type': 'triangle', 'center': self._c(x, y), 'size': {'width': w, 'height': h},
                           'rotation': rotation, 'color': color})

    def rounded(self, x, y, w, h, r, color):
        r = max(0.0, min(r, w / 2, h / 2))
        if r < 1:
            self.rect(x, y, w, h, color)
        elif abs(r - min(w, h) / 2) < 0.01:
            self.items.append({'type': 'capsule', 'center': self._c(x, y), 'size': {'width': w, 'height': h},
                               'color': color})
        else:
            self.items.append({'type': 'rounded_rect', 'center': self._c(x, y), 'size': {'width': w, 'height': h},
                               'radius': r, 'color': color})

    def framed(self, x, y, w, h, r, fill, stroke_color, stroke):
        self.rounded(x, y, w, h, r, stroke_color)
        self.rounded(x, y, w - 2 * stroke, h - 2 * stroke, max(0, r - stroke), fill)

    def diamond(self, x, y, s, color):
        self.rect(x, y, s, s, color, rotation=45)

    def text(self, x, y, w, h, text, size, color):
        self.items.append({'type': 'textbox', 'center': self._c(x, y), 'size': {'width': w, 'height': h},
                           'textbox': {'text': text, 'font_size': int(size), 'color': color}})


def button(c, w=320, h=80, label='开始游戏', variant='primary', **_):
    t, s, r = c.t, c.t['stroke'], c.t['radius']
    if variant == 'primary':
        c.framed(0, 0, w, h, r, t['accent'], t['accent_dark'], s)
        c.rounded(0, h * 0.18, w - 6 * s, h * 0.3, min(r, h * 0.15), _mix(t['accent'], t['accent_light'], 0.55))
        c.rect(0, -h / 2 + s + 2, w - 2 * r, 3, t['accent_dark'])
        ink = t['text_on_accent']
    elif variant == 'secondary':
        c.framed(0, 0, w, h, r, t['surface_hi'], t['accent'], s)
        c.rect(0, h / 2 - s - 3, w - 2 * r, 2, _mix(t['surface_hi'], t['text'], 0.2))
        ink = t['accent']
    else:  # quiet
        c.framed(0, 0, w, h, r, t['surface'], t['line'], s)
        ink = t['text_dim']
    for side in (1, -1):
        c.diamond(side * (w / 2 - h * 0.32), 0, h * 0.14, ink)
    c.text(0, 0, w - h, h, label, h * 0.36, ink)


def panel(c, w=640, h=420, title='面板', **_):
    t, s, r = c.t, c.t['stroke'], c.t['radius']
    c.framed(0, 0, w, h, r, t['surface'], t['line'], s)
    head = 64 if title else 0
    if title:
        c.rect(0, h / 2 - s - head / 2, w - 2 * s - 2 * r, head, t['surface_hi'])
        c.rounded(0, h / 2 - s - head / 2 + head / 4, w - 2 * s, head / 2, max(0, r - s), t['surface_hi'])
        c.rect(0, h / 2 - s - head, w - 2 * s, 2, t['accent_dark'])
        c.diamond(0, h / 2 - s - head, 12, t['accent'])
        c.text(0, h / 2 - s - head / 2, w - 120, head, title, 28, t['accent'])
    corner = 22
    for sx in (1, -1):
        for sy in (1, -1):
            x, y = sx * (w / 2 - 12), sy * (h / 2 - 12)
            c.rect(x - sx * corner / 2, y, corner, 3, t['accent'])
            c.rect(x, y - sy * corner / 2, 3, corner, t['accent'])


def bar(c, w=420, h=28, value=0.72, color='health', label='', ticks=0, **_):
    t, s = c.t, c.t['stroke']
    fill = t.get(color, color)
    c.rounded(0, 0, w, h, h / 2, t['accent_dark'])
    c.rounded(0, 0, w - 2 * s, h - 2 * s, (h - 2 * s) / 2, _mix(t['surface'], '#000000', 0.25))
    inner_w, inner_h = w - 2 * s - 4, h - 2 * s - 4
    filled = max(inner_h, inner_w * max(0.0, min(1.0, value)))
    left = -inner_w / 2
    c.rounded(left + filled / 2, 0, filled, inner_h, inner_h / 2, fill)
    if filled > inner_h * 1.6:
        c.rounded(left + filled / 2, inner_h * 0.22, filled - inner_h * 0.8, inner_h * 0.28, inner_h * 0.14,
                  _mix(fill, '#FFFFFF', 0.35))
    for i in range(1, ticks):
        c.rect(left + inner_w * i / ticks, 0, 2, inner_h, _mix(t['surface'], '#000000', 0.2), alpha=0.6)
    if label:
        c.text(0, 0, w, h, label, max(12, h * 0.6), t['text'])


def slot(c, size=96, hotkey='Q', icon='star', cooldown=0.0, **_):
    t, s, r = c.t, c.t['stroke'], c.t['radius']
    c.framed(0, 0, size, size, r, t['surface_hi'], t['accent_dark'], s)
    c.rounded(0, 0, size - 6 * s, size - 6 * s, max(0, r - 2 * s), t['surface'])
    if icon == 'star':
        c.items.append({'type': 'four_point_star', 'center': c._c(0, 2), 'size': {'width': size * 0.5, 'height': size * 0.5},
                        'color': t['accent']})
    else:
        c.diamond(0, 2, size * 0.32, t['accent'])
    if cooldown > 0:   # cool-down shade rising from the bottom
        inner = size - 6 * s
        shade = inner * min(1.0, cooldown)
        c.rect(0, -inner / 2 + shade / 2, inner, shade, '#000000', alpha=0.5)
    if hotkey:
        c.rounded(size / 2 - 14, -size / 2 + 14, 26, 26, 6, t['accent'])
        c.text(size / 2 - 14, -size / 2 + 14, 26, 26, hotkey, 16, t['text_on_accent'])


def icon_frame(c, size=120, label='', **_):
    t, s = c.t, c.t['stroke']
    c.ellipse(0, 0, size, size, t['accent_dark'])
    c.ellipse(0, 0, size - 2 * s, size - 2 * s, t['accent'])
    c.ellipse(0, 0, size - 5 * s, size - 5 * s, t['surface_hi'])
    c.items.append({'type': 'five_point_star', 'center': c._c(0, 0), 'size': {'width': size * 0.42, 'height': size * 0.42},
                    'color': _mix(t['surface_hi'], t['accent'], 0.45)})
    for a in (90, 210, 330):
        x, y = math.cos(math.radians(a)) * size / 2, math.sin(math.radians(a)) * size / 2
        c.diamond(x, y, size * 0.1, t['accent'])
    if label:
        c.rounded(0, -size / 2 + 2, size * 0.5, 26, 13, t['accent'])
        c.text(0, -size / 2 + 2, size * 0.5, 26, label, 16, t['text_on_accent'])


def tag(c, label='新', w=96, h=32, color='accent', **_):
    t = c.t
    c.rounded(0, 0, w, h, h / 2, t.get(color, color))
    c.text(0, 0, w, h, label, h * 0.55, t['text_on_accent'] if color == 'accent' else t['text'])


def title(c, text='标题', w=900, size=96, subtitle='', **_):
    t = c.t
    c.text(0, 0, w, size * 1.3, text, size, t['accent_light'])
    line_y = -size * 0.75
    for side in (1, -1):
        c.rect(side * w * 0.27, line_y, w * 0.4, 3, t['accent'])
        c.diamond(side * w * 0.48, line_y, 12, t['accent'])
    c.diamond(0, line_y, 18, t['accent'])
    c.diamond(0, line_y, 8, t['surface'])
    if subtitle:
        c.text(0, line_y - size * 0.4, w, size * 0.5, subtitle, size * 0.3, t['text_dim'])


def dialog(c, w=640, h=360, title='提示', body='确定要离开当前关卡吗？', confirm='确定', cancel='取消', **_):
    panel(c, w, h, title)
    c.text(0, 10, w - 80, h - 200, body, 26, c.t['text'])
    button(c.at(-w / 4 + 10, -h / 2 + 60), w / 2 - 60, 64, cancel, 'secondary')
    button(c.at(w / 4 - 10, -h / 2 + 60), w / 2 - 60, 64, confirm, 'primary')


def minimap(c, size=260, **_):
    t, s = c.t, c.t['stroke']
    c.ellipse(0, 0, size + 10, size + 10, t['accent_dark'])
    c.ellipse(0, 0, size, size, t['accent'])
    c.ellipse(0, 0, size - 4 * s, size - 4 * s, _mix(t['surface'], t['energy'], 0.12))
    for a in range(0, 360, 30):
        x, y = math.cos(math.radians(a)) * (size / 2 - 4), math.sin(math.radians(a)) * (size / 2 - 4)
        c.rect(x, y, 3, 10 if a % 90 else 18, t['accent_dark'], rotation=a - 90)
    c.triangle(0, size / 2 + 14, 24, 20, t['accent'])
    c.text(0, size / 2 - 22, 40, 30, '北', 20, t['accent'])
    c.triangle(0, 0, 22, 28, t['text'])


def veil(c, w=1100, h=1080, side='left', strength=0.92, **_):
    """A dark wash that fades out toward the middle of the screen, so text reads over a bright scene.

    Stacked translucent bands: the edge is covered by all of them (opacity = strength), the far end by one.
    """
    bands = 24
    alpha = 1 - (1 - min(0.98, strength)) ** (1 / bands)
    for i in range(bands):
        bw = w * (bands - i) / bands
        x = (-w / 2 + bw / 2) if side == 'left' else (w / 2 - bw / 2)
        c.rect(x, 0, bw, h, c.t['surface'], alpha=round(alpha, 3))


def text(c, text='文字', w=300, h=40, size=24, color='text', plate=False, **_):
    if plate:   # a solid name plate, so light text stays readable over a bright scene
        c.rounded(0, 0, w, size * 1.6, size * 0.8, c.t['accent_dark'])
        c.rounded(0, 0, w - 4, size * 1.6 - 4, size * 0.8 - 2, c.t['surface'])
    c.text(0, 0, w, h, text, size, c.t.get(color, color))


BUILDERS = {'veil': veil, 'button': button, 'panel': panel, 'bar': bar, 'slot': slot, 'icon_frame': icon_frame, 'tag': tag,
            'title': title, 'dialog': dialog, 'minimap': minimap, 'text': text}


def _theme(raw):
    theme = dict(THEME)
    if raw is None:
        return theme
    if not isinstance(raw, dict) or set(raw) - set(THEME):
        raise ValueError('theme 只接受这些键：' + '、'.join(THEME))
    for key, value in raw.items():
        if key in ('radius', 'stroke'):
            if type(value) not in (int, float) or not 0 <= value <= 60:
                raise ValueError(f'theme.{key} 需为 0–60 的数值')
        elif not (isinstance(value, str) and len(value) == 7 and value[0] == '#'):
            raise ValueError(f'theme.{key} 需为 #RRGGBB')
        else:
            _hex(value)
        theme[key] = value
    return theme


def _component(canvas, item, label):
    if not isinstance(item, dict) or item.get('type') not in BUILDERS:
        raise ValueError(label + ' 的 type 只能是 ' + '、'.join(TYPES))
    options = {k: v for k, v in item.items() if k not in ('type', 'key', 'name', 'at')}
    try:
        BUILDERS[item['type']](canvas, **options)
    except TypeError as exc:
        raise ValueError(f'{label}：{exc}') from None


def build_kit(spec):
    """Return {key: {'name', 'kind', 'canvas', 'elements'}} for every component and screen of a kit."""
    if not isinstance(spec, dict) or set(spec) - KIT_KEYS or spec.get('schema') != 1:
        raise ValueError('界面套件需要 "schema": 1，可写 name、theme、components、screens')
    theme = _theme(spec.get('theme'))
    out = {}
    for i, item in enumerate(spec.get('components', [])):
        label = f'components[{i}]'
        key = item.get('key') if isinstance(item, dict) else None
        if not isinstance(key, str) or not key or key in out:
            raise ValueError(label + ' 需要唯一的 key')
        canvas = Canvas(theme)
        _component(canvas, item, label)
        out[key] = {'name': item.get('name', key), 'kind': 'component', 'elements': canvas.items}
    for i, screen in enumerate(spec.get('screens', [])):
        label = f'screens[{i}]'
        if not isinstance(screen, dict) or not isinstance(screen.get('key'), str) or screen['key'] in out:
            raise ValueError(label + ' 需要唯一的 key')
        width, height = screen.get('canvas', [1920, 1080])
        canvas = Canvas(theme)
        for j, item in enumerate(screen.get('items', [])):
            x, y = item.get('at', [0, 0])
            # Screen positions use the top-left origin of the canvas, Y down, like most layout tools.
            _component(canvas.at(x - width / 2, height / 2 - y), item, f'{label}.items[{j}]')
        out[screen['key']] = {'name': screen.get('name', screen['key']), 'kind': 'screen',
                              'canvas': {'width': width, 'height': height}, 'elements': canvas.items}
    if not out:
        raise ValueError('界面套件至少需要一个组件或界面')
    return out


# --- software preview -------------------------------------------------------------------------

def _font(size):
    from PIL import ImageFont
    for path in ('C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf',
                 '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                 '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
                 '/System/Library/Fonts/PingFang.ttc'):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def _star(points, w, h):
    out = []
    for i in range(points * 2):
        a = math.pi / 2 + i * math.pi / points
        k = 1.0 if i % 2 == 0 else (0.38 if points == 5 else 0.3)
        out.append((math.cos(a) * w / 2 * k, math.sin(a) * h / 2 * k))
    return out


def render(document, size=None, scale=1.0, background=(16, 20, 28)):
    """Draw normalized interface elements (Y up, origin at the centre) onto an RGBA image."""
    from PIL import Image, ImageDraw
    elements = document['elements']
    if size is None:
        xs, ys = [], []
        for e in elements:
            w, h = (e['size']['rx'] * 2, e['size']['ry'] * 2) if e['type'] == 'ellipse' else (e['size']['width'], e['size']['height'])
            r = math.hypot(w, h) / 2
            xs += [e['center']['x'] - r, e['center']['x'] + r]
            ys += [e['center']['y'] - r, e['center']['y'] + r]
        half_w = max(abs(v) for v in xs) + 16
        half_h = max(abs(v) for v in ys) + 16
        size = (2 * half_w, 2 * half_h)
    width, height = int(size[0] * scale), int(size[1] * scale)
    image = Image.new('RGBA', (width, height), (0, 0, 0, 0) if background is None else background + (255,))
    for e in elements:
        layer = Image.new('RGBA', image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        cx, cy = e['center']['x'], e['center']['y']
        if e['type'] == 'ellipse':
            w, h = e['size']['rx'] * 2, e['size']['ry'] * 2
        else:
            w, h = e['size']['width'], e['size']['height']
        rot = math.radians(e['rotation']['z'])
        packed = e['packed_color']
        rgba = ((packed >> 16) & 255, (packed >> 8) & 255, packed & 255, packed >> 24)
        kind = e['type']
        if kind == 'rectangle':
            local = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
        elif kind == 'ellipse':
            local = [(math.cos(i * math.pi / 48) * w / 2, math.sin(i * math.pi / 48) * h / 2) for i in range(96)]
        elif kind == 'triangle':
            local = [(0, h / 2), (-w / 2, -h / 2), (w / 2, -h / 2)]
        elif kind == 'four_point_star':
            local = _star(4, w, h)
        elif kind == 'five_point_star':
            local = _star(5, w, h)
        elif kind == 'ring':
            local = None
        else:
            local = None
        if local is not None:
            pts = []
            for x, y in local:
                rx = x * math.cos(rot) - y * math.sin(rot) + cx
                ry = x * math.sin(rot) + y * math.cos(rot) + cy
                pts.append((width / 2 + rx * scale, height / 2 - ry * scale))
            draw.polygon(pts, fill=rgba)
        elif kind == 'ring':
            box = [width / 2 + (cx - w / 2) * scale, height / 2 - (cy + h / 2) * scale,
                   width / 2 + (cx + w / 2) * scale, height / 2 - (cy - h / 2) * scale]
            draw.ellipse(box, outline=rgba, width=max(1, int(min(w, h) * 0.12 * scale)))
        if kind == 'textbox':
            box = e['textbox']
            tp = box['packed_color']
            font = _font(max(1, int(box['font_size'] * scale)))
            lines = box['text'].split('\n')
            heights = [draw.textbbox((0, 0), line or ' ', font=font) for line in lines]
            total = sum(b[3] - b[1] for b in heights) + 4 * (len(lines) - 1)
            y = height / 2 - cy * scale - total / 2
            for line, b in zip(lines, heights):
                lw = b[2] - b[0]
                draw.text((width / 2 + cx * scale - lw / 2 - b[0], y - b[1]), line, font=font,
                          fill=((tp >> 16) & 255, (tp >> 8) & 255, tp & 255, 255))
                y += b[3] - b[1] + 4
        image = Image.alpha_composite(image, layer)
    return image


def _backdrop(path, size):
    from PIL import Image
    with Image.open(path) as img:
        img = img.convert('RGBA')
        target = size[0] / size[1]
        if img.width / img.height > target:
            w = round(img.height * target)
            img = img.crop(((img.width - w) // 2, 0, (img.width - w) // 2 + w, img.height))
        else:
            h = round(img.width / target)
            img = img.crop((0, (img.height - h) // 2, img.width, (img.height - h) // 2 + h))
        return img.resize(size)


def run_kit(source, out, mode='beyond', backdrop=None):
    from miliastra.native.ui_gia import MAX_GROUP_CONTROLS, image_group_gia, normalize
    from PIL import Image, ImageDraw

    path = Path(source).resolve()
    raw = path.read_bytes()
    kit = build_kit(json.loads(raw.decode('utf-8-sig')))
    with output_directory(out) as stage:
        rows, previews = [], []
        for key, item in kit.items():
            source_doc = {'elements': item['elements']}
            if 'canvas' in item:
                source_doc['canvas'] = item['canvas']
            data, count = image_group_gia(source_doc, item['name'], mode)
            (stage / f'{key}.gia').write_bytes(data)
            (stage / f'{key}.json').write_text(json.dumps(source_doc, ensure_ascii=False, indent=1), encoding='utf-8')
            document = normalize(source_doc)
            size = (item['canvas']['width'], item['canvas']['height']) if 'canvas' in item else None
            if size is not None and backdrop is not None:
                # Screens over a picture of the scene they will sit on.
                picture = Image.alpha_composite(_backdrop(backdrop, (int(size[0]), int(size[1]))),
                                                render(document, size, background=None))
            else:
                picture = render(document, size)
            picture.convert('RGB').save(stage / f'{key}.png')
            if size is None:
                from PIL import ImageChops
                box = ImageChops.difference(picture.convert('RGB'), Image.new('RGB', picture.size, (16, 20, 28))).getbbox()
                if box:
                    picture = picture.crop((max(0, box[0] - 12), max(0, box[1] - 12),
                                            min(picture.width, box[2] + 12), min(picture.height, box[3] + 12)))
            previews.append((item['name'], picture))
            rows.append({'key': key, 'name': item['name'], 'kind': item['kind'], 'controls': count,
                         'gia': f'{key}.gia', 'preview': f'{key}.png'})
        # Contact sheet of the components (screens have their own previews).
        parts = [(n, p) for (n, p), row in zip(previews, rows) if row['kind'] == 'component']
        if parts:
            cell_w = int(max(p.width for _, p in parts)) + 40
            cell_h = int(max(p.height for _, p in parts)) + 60
            columns = min(4, len(parts))
            sheet = Image.new('RGB', (cell_w * columns, cell_h * math.ceil(len(parts) / columns)), (16, 20, 28))
            draw = ImageDraw.Draw(sheet)
            font = _font(20)
            for i, (name, picture) in enumerate(parts):
                x, y = (i % columns) * cell_w, (i // columns) * cell_h
                sheet.paste(picture.convert('RGB'), (x + (cell_w - picture.width) // 2, y + 10))
                draw.text((x + 12, y + cell_h - 40), name, font=font, fill=(169, 183, 204))
            sheet.save(stage / 'sheet.png')
        (stage / 'IMPORT.md').write_text(
            '# 导入界面套件\n\n每个 .gia 是一个界面控件组，在千星奇域编辑器的「资产导入导出管理」中加载，'
            '导入后出现在界面控件组库，可摆到界面布局上。同名 .png 是软件预览，字体和细节以编辑器为准。'
            'sheet.png 汇总全部组件。\n', encoding='utf-8', newline='\n')
        inputs = {str(path): sha(raw)}
        if backdrop is not None:
            inputs[str(Path(backdrop).resolve())] = sha(Path(backdrop).read_bytes())
        return finish(stage, inputs, kind='ui-kit', mode=mode, items=rows,
                      max_group_controls=MAX_GROUP_CONTROLS)

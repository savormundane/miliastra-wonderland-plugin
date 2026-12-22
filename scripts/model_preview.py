"""Draw whitebox models without the game: flat-shaded orthographic views of shapes.

Every whitebox shape is plain geometry of known size, so a model's parts can be
looked at from several sides before anything is imported. It is a sketch: flat
colours with simple light, no textures; native models other than whitebox shapes
are drawn inside their listed size as rings of the widths and colours measured from
their editor thumbnails (model_looks); without a thumbnail, as a grey box of their
size, or of one metre when no size is known. Rotation follows Unity: degrees about z, then x, then y. Shape sizes and
orientation follow genshin-miliastra-mcp (MIT, src/scene/shapes.mjs and
src/scene/shape-render.mjs), whose sizes come from the CC BY 4.0 mesh bounds of
qianxing-format-docs; the prisms and pyramids are turned to match its editor photographs
(see _prism).
"""
import math

WHITE = (217, 217, 214)
BACKGROUND = (236, 238, 242)
LIGHT = (0.35, 0.85, 0.4)


def _unit_box():
    c = [(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)]
    quads = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    return [tri for a, b, d, e in quads for tri in ((c[a], c[b], c[d]), (c[a], c[d], c[e]))]


def _prism(sides, top=1.0, radius=0.5):
    # The three- and five-sided shapes have an edge at -Z and turn about the centre of the ring, not
    # of their bounding box: editor thumbnails of 10009004 and 10009005 show the edge at -Z, and the
    # measured mesh bounds of miliastra-crazyworld put 10009004 at z -0.5 to 0.25.
    ring = lambda y, k: [(math.sin(i * 2 * math.pi / sides) * radius * k, y,
                          -math.cos(i * 2 * math.pi / sides) * radius * k) for i in range(sides)]
    lo, hi = ring(-0.5, 1), ring(0.5, top)
    tris = []
    for i in range(sides):
        j = (i + 1) % sides
        tris.append((lo[i], lo[j], hi[j]))
        if top > 0:
            tris.append((lo[i], hi[j], hi[i]))
            tris.append(((0, 0.5, 0), hi[i], hi[j]))
        tris.append(((0, -0.5, 0), lo[j], lo[i]))
    return tris


def _sphere(n=10, m=18):
    pt = lambda i, j: (math.sin(math.pi * i / n) * math.cos(2 * math.pi * j / m) * 0.5,
                       math.cos(math.pi * i / n) * 0.5,
                       math.sin(math.pi * i / n) * math.sin(2 * math.pi * j / m) * 0.5)
    tris = []
    for i in range(n):
        for j in range(m):
            a, b, c, d = pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)
            tris += [(a, b, c), (a, c, d)]
    return tris


MESHES = {
    10009001: _unit_box(), 10009002: _sphere(),
    10009003: [((-0.5, 0, -0.5), (0.5, 0, -0.5), (0.5, 0, 0.5)), ((-0.5, 0, -0.5), (0.5, 0, 0.5), (-0.5, 0, 0.5))],
    10009004: _prism(3), 10009005: _prism(5), 10009006: _prism(3, 0), 10009007: _prism(5, 0),
    10009008: _prism(20), 10009009: _prism(20, 0),
}


def _rotate(p, rotation):
    x, y, z = p
    rx, ry, rz = (math.radians(v) for v in rotation)
    if rz:
        x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    if rx:
        y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    if ry:
        x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    return x, y, z


UNKNOWN = (150, 150, 150)


def _fit(mesh, lo, hi):
    """Stretch a unit mesh (centred, side 1) into the box lo..hi."""
    return [tuple(tuple(lo[i] + (q[i] + 0.5) * (hi[i] - lo[i]) for i in range(3)) for q in tri) for tri in mesh]


def _lathe(bands, lo, hi, sides=12):
    """Rings stacked from the foot up: each band's width (share of the box) and colour, inside lo..hi."""
    cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
    hx, hz, height = (hi[0] - lo[0]) / 2, (hi[2] - lo[2]) / 2, hi[1] - lo[1]
    n = len(bands)
    widths = [w for w, _ in bands]
    edge = [widths[0]] + [(widths[i - 1] + widths[i]) / 2 for i in range(1, n)] + [widths[-1] * 0.5]
    ring = lambda y, r: [(cx + math.sin(k * 2 * math.pi / sides) * hx * r, y,
                          cz + math.cos(k * 2 * math.pi / sides) * hz * r) for k in range(sides)]
    pieces = []
    for i, (_, colour) in enumerate(bands):
        y0, y1 = lo[1] + height * i / n, lo[1] + height * (i + 1) / n
        a, b = ring(y0, edge[i]), ring(y1, edge[i + 1])
        tris = []
        for k in range(sides):
            j = (k + 1) % sides
            tris += [(a[k], a[j], b[j]), (a[k], b[j], b[k])]
            if i == 0:
                tris.append(((cx, y0, cz), a[j], a[k]))
            if i == n - 1:
                tris.append(((cx, y1, cz), b[k], b[j]))
        rgb = tuple(min(255, int(colour[c:c + 2], 16) // 6 * 6) for c in (0, 2, 4))
        pieces.append((tris, rgb))
    return pieces


def _stand_in(info):
    """(mesh, colour) pieces for a native model of known size (native lo/hi): its measured look, or a grey box."""
    if info.get('look'):
        return _lathe(info['look'], info['lo'], info['hi'])
    # No photograph to measure: show only what is known, the size.
    return [(_fit(MESHES[10009001], info['lo'], info['hi']), UNKNOWN)]


def _matrix(rotation):
    cols = [_rotate(axis, rotation) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    return [[cols[j][i] for j in range(3)] for i in range(3)]


def compose(outer, inner):
    """Euler angles (degrees, Unity order) of rotating by inner and then by outer."""
    a, b = _matrix(outer), _matrix(inner)
    r = [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    x = math.degrees(math.asin(max(-1.0, min(1.0, -r[1][2]))))
    y = math.degrees(math.atan2(r[0][2], r[2][2]))
    z = math.degrees(math.atan2(r[1][0], r[1][1]))
    return [x, y, z]


def triangles(parts, sizes=None):
    """parts: dicts with template_id, position_m, rotation_deg, scale and an optional colour record."""
    out = []
    for part in parts:
        mesh = MESHES.get(part['template_id'])
        unit = (1.0, 1.0, 1.0)
        pieces = None
        if mesh is None:
            info = (sizes or {}).get(part['template_id'])
            if isinstance(info, dict):
                # Known size: draw a stand-in (its measured look, or its kind) inside its real box.
                pieces = _stand_in(info)
            else:
                # Native models stand on their pivot; draw them as a box resting on it.
                unit = tuple(info or (1.0, 1.0, 1.0))
                mesh = [tuple((q[0], q[1] + 0.5, q[2]) for q in tri) for tri in MESHES[10009001]]
        colour = part.get('colour')
        if colour is not None:
            k = colour['opacity'] / 100
            base = ((colour['rgb'] >> 16) & 255, (colour['rgb'] >> 8) & 255, colour['rgb'] & 255)
            tint = tuple(round(w * (1 - k) + c * k) for w, c in zip(WHITE, base))
            pieces = [(m, tint) for m, _ in pieces] if pieces else [(mesh, tint)]
        elif pieces is None:
            pieces = [(mesh, WHITE if part['template_id'] in MESHES else UNKNOWN)]
        for mesh, rgb in pieces:
            for tri in mesh:
                world = []
                for q in tri:
                    s = tuple(q[i] * unit[i] * part['scale'][i] for i in range(3))
                    r = _rotate(s, part['rotation_deg'])
                    world.append(tuple(r[i] + part['position_m'][i] for i in range(3)))
                out.append((world, rgb))
    return out


VIEWS = {
    'angle': ((0.62, 0.42, 0.66), 'angle'),
    'front': ((0, 0, 1), 'front (+Z)'),
    'side': ((1, 0, 0), 'side (+X)'),
    'back': ((-0.55, 0.3, -0.75), 'back'),
}
HERO = ((0.6, 0.32, 0.74), 'hero')
# Layouts are read from above more than from behind.
SCENE_VIEWS = dict(VIEWS, back=((0, 1, 0), 'top'))
# A picture wall faces -Z (it reads left to right from that side), so look at it from there.
WALL_VIEWS = {
    'face': ((0, 0, -1), 'face (-Z)'),
    'angle': ((-0.45, 0.3, -0.84), 'angle'),
    'side': ((1, 0, 0), 'side (+X)'),
    'top': ((0, 1, 0), 'top'),
}


def _basis(eye):
    f = [-v for v in eye]
    length = math.sqrt(sum(v * v for v in f))
    f = [v / length for v in f]
    up = (0, 0, -1) if abs(f[1]) > 0.99 else (0, 1, 0)
    r = (f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0])
    rl = math.sqrt(sum(v * v for v in r))
    # The game's frame is left-handed (Unity): flip the screen's x so views are not mirrored.
    r = [-v / rl for v in r]
    u = (-r[1] * f[2] + r[2] * f[1], -r[2] * f[0] + r[0] * f[2], -r[0] * f[1] + r[1] * f[0])
    return r, u, f


def _shade(world, rgb, light):
    a, b, c = world
    n = ((b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
         (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
         (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
    nl = math.sqrt(sum(v * v for v in n)) or 1
    k = abs(sum(n[i] / nl * light[i] for i in range(3)))
    up = abs(n[1] / nl)
    value = 0.42 + 0.45 * k + 0.13 * up
    return tuple(min(255, round(ch * value)) for ch in rgb)


def _raster(tris, eye, width, height, light, background):
    """Depth-buffered orthographic drawing with dark outlines where depth jumps."""
    r, u, f = _basis(eye)
    projected = []
    for world, rgb in tris:
        pts = [(sum(p[i] * r[i] for i in range(3)), sum(p[i] * u[i] for i in range(3)),
                sum(p[i] * f[i] for i in range(3))) for p in world]
        projected.append((pts, _shade(world, rgb, light)))
    xs = [p[0] for pts, _ in projected for p in pts]
    ys = [p[1] for pts, _ in projected for p in pts]
    span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
    scale = min(width, height) * 0.86 / span
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    inf = float('inf')
    depth = [inf] * (width * height)
    colour = bytearray(bytes(background) * (width * height))
    for pts, rgb in projected:
        sp = [((x - cx) * scale + width / 2, height / 2 - (y - cy) * scale, z) for x, y, z in pts]
        (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = sp
        area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area) < 1e-9:
            continue
        minx, maxx = max(int(min(x0, x1, x2)), 0), min(int(max(x0, x1, x2)) + 1, width - 1)
        miny, maxy = max(int(min(y0, y1, y2)), 0), min(int(max(y0, y1, y2)) + 1, height - 1)
        inv = 1.0 / area
        packed = bytes(rgb)
        for py in range(miny, maxy + 1):
            fy = py + 0.5
            row = py * width
            for px in range(minx, maxx + 1):
                fx = px + 0.5
                w0 = ((x1 - fx) * (y2 - fy) - (x2 - fx) * (y1 - fy)) * inv
                w1 = ((x2 - fx) * (y0 - fy) - (x0 - fx) * (y2 - fy)) * inv
                w2 = 1.0 - w0 - w1
                if w0 < -1e-6 or w1 < -1e-6 or w2 < -1e-6:
                    continue
                z = w0 * z0 + w1 * z1 + w2 * z2
                i = row + px
                if z < depth[i]:
                    depth[i] = z
                    colour[i * 3:i * 3 + 3] = packed
    # Outlines: darken a pixel whose depth differs sharply from a neighbour's.
    edge = span * 0.012
    out = bytearray(colour)
    for py in range(1, height - 1):
        row = py * width
        for px in range(1, width - 1):
            i = row + px
            d = depth[i]
            for j in (i - 1, i + 1, i - width, i + width):
                e = depth[j]
                if (d == inf) != (e == inf) or (d != inf and e != inf and abs(d - e) > edge):
                    if d <= e:
                        out[i * 3:i * 3 + 3] = bytes(max(0, c - 70) for c in out[i * 3:i * 3 + 3]) if d != inf else out[i * 3:i * 3 + 3]
                    break
    return out


def render(tris, path, size=360, hero=None, views=None):
    """Write a 2 x 2 sheet of views to path, and optionally one large hero view."""
    from PIL import Image, ImageDraw
    light = [v / math.sqrt(sum(x * x for x in LIGHT)) for v in LIGHT]
    sheet = Image.new('RGB', (size * 2, size * 2), BACKGROUND)
    if tris:
        for index, (eye, label) in enumerate((views or VIEWS).values()):
            tile = Image.frombytes('RGB', (size, size), bytes(_raster(tris, eye, size, size, light, BACKGROUND)))
            sheet.paste(tile, ((index % 2) * size, (index // 2) * size))
            ImageDraw.Draw(sheet).text((index % 2 * size + 8, index // 2 * size + 6), label, fill=(60, 60, 70))
        if hero is not None:
            big = 900
            Image.frombytes('RGB', (big, big), bytes(_raster(tris, HERO[0], big, big, light, BACKGROUND))).save(hero)
    sheet.save(path)
    return len(tris)

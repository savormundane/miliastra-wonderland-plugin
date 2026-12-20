"""Draw whitebox models without the game: flat-shaded orthographic views of shapes.

Every whitebox shape is plain geometry of known size, so a model's parts can be
looked at from several sides before anything is imported. It is a sketch: flat
colours with simple light, no textures; native models other than whitebox shapes
are drawn as grey boxes of their listed size, or of one metre when no size is
known. Rotation follows Unity: degrees about z, then x, then y. Shape sizes and
orientation follow genshin-miliastra-mcp (MIT, src/scene/shapes.mjs and
src/scene/shape-render.mjs), whose sizes come from the CC BY 4.0 mesh bounds of
qianxing-format-docs.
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
    ring = lambda y, k: [(math.sin(i * 2 * math.pi / sides) * radius * k, y,
                          math.cos(i * 2 * math.pi / sides) * radius * k) for i in range(sides)]
    lo, hi = ring(-0.5, 1), ring(0.5, top)
    tris = []
    for i in range(sides):
        j = (i + 1) % sides
        tris.append((lo[i], lo[j], hi[j]))
        if top > 0:
            tris.append((lo[i], hi[j], hi[i]))
            tris.append(((0, 0.5, 0), hi[i], hi[j]))
        tris.append(((0, -0.5, 0), lo[j], lo[i]))
    zs = [p[2] for t in tris for p in t]
    mid = (max(zs) + min(zs)) / 2
    return [tuple((p[0], p[1], p[2] - mid) for p in t) for t in tris]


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


def triangles(parts, sizes=None):
    """parts: dicts with template_id, position_m, rotation_deg, scale and an optional colour record."""
    out = []
    for part in parts:
        mesh = MESHES.get(part['template_id'])
        unit = (1.0, 1.0, 1.0)
        if mesh is None:
            # Native models stand on their pivot; draw them as a box resting on it.
            unit = tuple((sizes or {}).get(part['template_id']) or (1.0, 1.0, 1.0))
            mesh = [tuple((q[0], q[1] + 0.5, q[2]) for q in tri) for tri in MESHES[10009001]]
        colour = part.get('colour')
        if colour is None:
            rgb = WHITE if part['template_id'] in MESHES else (150, 150, 150)
        else:
            k = colour['opacity'] / 100
            base = ((colour['rgb'] >> 16) & 255, (colour['rgb'] >> 8) & 255, colour['rgb'] & 255)
            rgb = tuple(round(w * (1 - k) + c * k) for w, c in zip(WHITE, base))
        for tri in mesh:
            world = []
            for q in tri:
                s = tuple(q[i] * unit[i] * part['scale'][i] for i in range(3))
                r = _rotate(s, part['rotation_deg'])
                world.append(tuple(r[i] + part['position_m'][i] for i in range(3)))
            out.append((world, rgb))
    return out


VIEWS = {
    'angle': ((0.6, 0.45, 0.65), 'angle'),
    'front': ((0, 0, 1), 'front (+Z)'),
    'side': ((1, 0, 0), 'side (+X)'),
    'top': ((0, 1, 0.0001), 'top'),
}


def _basis(eye):
    f = [-v for v in eye]
    length = math.sqrt(sum(v * v for v in f))
    f = [v / length for v in f]
    up = (0, 0, -1) if abs(f[1]) > 0.99 else (0, 1, 0)
    r = (f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0])
    rl = math.sqrt(sum(v * v for v in r))
    r = [v / rl for v in r]
    u = (r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    return r, u, f


def _split(tris, limit, cap=60000):
    """Cut large triangles into small ones so that drawing back to front stays close to a depth test."""
    out, todo = [], list(tris)
    while todo:
        world, rgb = todo.pop()
        a, b, c = world
        edges = [(math.dist(a, b), 0), (math.dist(b, c), 1), (math.dist(c, a), 2)]
        longest, which = max(edges)
        if longest <= limit or len(out) + len(todo) >= cap:
            out.append((world, rgb))
            continue
        p, q, r = (a, b, c) if which == 0 else (b, c, a) if which == 1 else (c, a, b)
        m = tuple((p[i] + q[i]) / 2 for i in range(3))
        todo += [((p, m, r), rgb), ((m, q, r), rgb)]
    return out


def render(tris, path, size=360):
    """Write a 2 x 2 sheet of views to path; returns the drawn triangle count."""
    from PIL import Image, ImageDraw
    if tris:
        points = [p for world, _ in tris for p in world]
        extent = max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))
        tris = _split(tris, max(extent / 24, 1e-3))
    sheet = Image.new('RGB', (size * 2, size * 2), BACKGROUND)
    light = [v / math.sqrt(sum(x * x for x in LIGHT)) for v in LIGHT]
    for index, (eye, label) in enumerate(VIEWS.values()):
        r, u, f = _basis(eye)
        projected = []
        for world, rgb in tris:
            pts = [(sum(p[i] * r[i] for i in range(3)), sum(p[i] * u[i] for i in range(3)),
                    sum(p[i] * f[i] for i in range(3))) for p in world]
            a, b, c = world
            n = ((b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
                 (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
                 (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
            nl = math.sqrt(sum(v * v for v in n)) or 1
            shade = 0.55 + 0.45 * abs(sum(n[i] / nl * light[i] for i in range(3)))
            colour = tuple(min(255, round(ch * shade)) for ch in rgb)
            projected.append((sum(p[2] for p in pts) / 3, [(p[0], p[1]) for p in pts], colour))
        if not projected:
            continue
        xs = [x for _, pts, _ in projected for x, _ in pts]
        ys = [y for _, pts, _ in projected for _, y in pts]
        span = max(max(xs) - min(xs), max(ys) - min(ys), 1e-6)
        scale = (size - 40) / span
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        ox, oy = (index % 2) * size + size / 2, (index // 2) * size + size / 2 + 8
        tile = ImageDraw.Draw(sheet)
        for _, pts, colour in sorted(projected, key=lambda item: -item[0]):
            tile.polygon([(ox + (x - cx) * scale, oy - (y - cy) * scale) for x, y in pts], fill=colour)
        tile.text((index % 2 * size + 8, index // 2 * size + 6), label, fill=(60, 60, 70))
    sheet.save(path)
    return len(tris)

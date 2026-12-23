"""守望者：一台原创守卫机甲，全部用编辑器自带的白盒拼成，一个元件装得下（不超过 999 个零件）。

`scene model mech.py` 和布局的 `models` 都能直接用这份脚本。脚本分三段：

- 数学和切板：编辑器没有任意多边形，`cut` 把一块凸多边形拆成长方体和等腰三角柱，斜面装甲都靠它。
- `Kit`：一组零件，可以整体摆放、旋转、镜像。`shell` 用上下两圈轮廓围出一段装甲。
- 机甲本体：每个函数做一个部件，`assemble` 按关节位置摆出姿势，改站姿只改这里。
"""
import math

BOX, BALL, PRISM, CYL, CONE = 10009001, 10009002, 10009004, 10009008, 10009009
LAP = 0.004     # metres neighbouring pieces of one plate run into each other, so no hairline shows between them


# ---------- small vector and matrix helpers (native axes: X right, Y up, Z forward) ----------
def add(a, b): return tuple(x + y for x, y in zip(a, b))
def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def mul(a, k): return tuple(x * k for x in a)
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def length(a): return math.sqrt(dot(a, a))
def unit(a): return mul(a, 1 / length(a))
def columns(x, y, z): return tuple(zip(x, y, z))
def apply(m, v): return tuple(dot(row, v) for row in m)
def matmul(a, b): return tuple(tuple(dot(row, col) for col in zip(*b)) for row in a)


def turn(x=0, y=0, z=0):
    """Rotation matrix in the editor's order: about Z, then X, then Y."""
    c, s = [math.cos(math.radians(v)) for v in (x, y, z)], [math.sin(math.radians(v)) for v in (x, y, z)]
    rx = ((1, 0, 0), (0, c[0], -s[0]), (0, s[0], c[0]))
    ry = ((c[1], 0, s[1]), (0, 1, 0), (-s[1], 0, c[1]))
    rz = ((c[2], -s[2], 0), (s[2], c[2], 0), (0, 0, 1))
    return matmul(ry, matmul(rx, rz))


def angles(m):
    x = math.asin(max(-1.0, min(1.0, -m[1][2])))
    if abs(m[1][2]) > 0.999999:
        return math.degrees(x), math.degrees(math.atan2(-m[2][0], m[0][0])), 0.0
    return math.degrees(x), math.degrees(math.atan2(m[0][2], m[2][2])), math.degrees(math.atan2(m[1][0], m[1][1]))


def bone(a, b, forward):
    """Frame of a limb from joint a to joint b: Y points back to a, Z as close to `forward` as it gets."""
    y = unit(sub(a, b))
    z = unit(sub(forward, mul(y, dot(forward, y))))
    return columns(cross(y, z), y, z)


def bend(a, c, first, second, pole):
    """Middle joint of a two-part limb from a to c, bent towards `pole`."""
    d = sub(c, a)
    n = min(length(d), (first + second) * 0.999)
    along = (first * first - second * second + n * n) / (2 * n)
    out = math.sqrt(max(first * first - along * along, 0))
    axis = unit(d)
    side = unit(sub(pole, mul(axis, dot(pole, axis))))
    return add(a, add(mul(axis, along), mul(side, out)))


# ---------- cutting a flat convex outline into cubes and triangular prisms ----------
_cuts = {}


def _inside(poly, p, tol):
    for i in range(len(poly)):
        (ax, ay), (bx, by) = poly[i - 1], poly[i]
        if (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) < -tol * math.hypot(bx - ax, by - ay):
            return False
    return True


def _chord(poly, t, u, v):
    """Extent along u of the outline at height t along v."""
    hits = []
    for i in range(len(poly)):
        a, b = poly[i - 1], poly[i]
        ta, tb = a[0] * v[0] + a[1] * v[1], b[0] * v[0] + b[1] * v[1]
        if min(ta, tb) - 1e-9 <= t <= max(ta, tb) + 1e-9:
            sa, sb = a[0] * u[0] + a[1] * u[1], b[0] * u[0] + b[1] * u[1]
            if abs(ta - tb) < 1e-9:
                hits += [sa, sb]
            else:
                hits.append(sa + (sb - sa) * (t - ta) / (tb - ta))
    return (min(hits), max(hits)) if hits else (0, 0)


def cut(poly):
    """Cover a convex outline with as few rectangles and isosceles triangles as a greedy search finds.

    Any convex outline can be covered: a triangle splits into right triangles, and a right triangle
    into two isosceles ones. Pieces stay inside the outline and may overlap, since they share a colour.
    """
    area = sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly)))
    if area < 0:
        poly = poly[::-1]
    key = tuple((round(x, 4), round(y, 4)) for x, y in poly)
    if key in _cuts:
        return _cuts[key]
    n = len(poly)
    size = max(math.dist(p, q) for p in poly for q in poly)
    pieces = []
    for i in range(n):                                          # rectangles along every side
        a, b = poly[i - 1], poly[i]
        e = math.dist(a, b)
        u = ((b[0] - a[0]) / e, (b[1] - a[1]) / e)
        v = (-u[1], u[0])
        ts = sorted({round(p[0] * v[0] + p[1] * v[1], 9) for p in poly})
        ts += [ts[0] + (ts[-1] - ts[0]) * k / 4 for k in (1, 2, 3)]
        for t0 in ts:
            for t1 in ts:
                if t1 - t0 > size * 0.02:
                    l0, h0 = _chord(poly, t0, u, v)
                    l1, h1 = _chord(poly, t1, u, v)
                    lo, hi = max(l0, l1), min(h0, h1)
                    if hi - lo > size * 0.02:
                        pieces.append([(u[0] * s + v[0] * t, u[1] * s + v[1] * t)
                                       for s, t in ((lo, t0), (hi, t0), (hi, t1), (lo, t1))])
    for i in range(n):
        p, a, b = poly[i], poly[i - 1], poly[(i + 1) % n]
        la, lb = math.dist(p, a), math.dist(p, b)
        leg = min(la, lb)                                       # two equal legs from a corner
        pieces.append([p, tuple(p[k] + (b[k] - p[k]) * leg / lb for k in (0, 1)),
                       tuple(p[k] + (a[k] - p[k]) * leg / la for k in (0, 1))])
        mid = ((a[0] + p[0]) / 2, (a[1] + p[1]) / 2)            # a whole side as the base
        v = (-(p[1] - a[1]) / la, (p[0] - a[0]) / la)
        lo, hi = 0.0, size
        for _ in range(30):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if _inside(poly, (mid[0] + v[0] * m, mid[1] + v[1] * m), 1e-7) else (lo, m)
        if lo > size * 0.02:
            pieces.append([(mid[0] + v[0] * lo, mid[1] + v[1] * lo), a, p])
    for i in range(1, n - 1):                                   # exact split, always enough on its own
        tri = [poly[0], poly[i], poly[i + 1]]
        k = max(range(3), key=lambda k: math.dist(tri[(k + 1) % 3], tri[(k + 2) % 3]))
        p, a, b = tri[k], tri[(k + 1) % 3], tri[(k + 2) % 3]
        e = math.dist(a, b)
        s = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / (e * e)
        foot = (a[0] + (b[0] - a[0]) * s, a[1] + (b[1] - a[1]) * s)
        for q in (a, b):
            if math.dist(q, foot) > size * 1e-4:
                m = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                pieces += [[m, q, foot], [m, foot, p]]
        # an acute triangle also splits into three around its circumcentre
        (ax, ay), (bx, by), (cx, cy) = tri
        d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
        uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
        if _inside(tri, (ux, uy), -size * 0.02):
            pieces += [[(ux, uy), tri[j], tri[(j + 1) % 3]] for j in range(3)]
    ccw = []
    for q in pieces:
        s = sum(q[i - 1][0] * q[i][1] - q[i][0] * q[i - 1][1] for i in range(len(q)))
        if len(q) == 3 and s < 0:
            q = [q[0], q[2], q[1]]
        if abs(s) > size * size * 1e-5 and all(_inside(poly, p, size * 1e-4) for p in q):
            ccw.append(q)
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    grid = [(min(xs) + (max(xs) - min(xs)) * (i + 0.5) / 15, min(ys) + (max(ys) - min(ys)) * (j + 0.5) / 15)
            for i in range(15) for j in range(15)]
    points = [p for p in grid if _inside(poly, p, 0)]
    c = (sum(xs) / n, sum(ys) / n)
    for i in range(n):                                          # the rim matters most
        for k in range(24):
            f = (k + 0.25) / 23.5
            q = tuple(poly[i - 1][j] + (poly[i][j] - poly[i - 1][j]) * f for j in (0, 1))
            points.append(tuple(q[j] + (c[j] - q[j]) * 0.012 for j in (0, 1)))
    covers = [{k for k, p in enumerate(points) if _inside(q, p, size * 1e-3)} for q in ccw]
    # One rectangle at most: two overlapping cubes in one plane would be taken for a flicker and pushed apart.
    everything, best = set(range(len(points))), None
    spans = [math.dist(q[0], q[1]) * math.dist(q[0], q[3]) if len(q) == 4 else 0 for q in ccw]
    first = sorted((k for k in range(len(ccw)) if spans[k]), key=lambda k: -spans[k])[:16]
    triangles = [k for k in range(len(ccw)) if not spans[k]]
    for start in [None, *first]:
        left = everything - (covers[start] if start is not None else set())
        chosen = [] if start is None else [start]
        while left and (best is None or len(chosen) + 1 < len(best)):
            k = max(triangles, key=lambda k: len(covers[k] & left))
            if not covers[k] & left:
                break
            chosen.append(k)
            left -= covers[k]
        if not left:
            chosen = [k for k in chosen if not covers[k] <= set().union(*(covers[j] for j in chosen if j != k))]
            if best is None or len(chosen) < len(best):
                best = chosen
    if best is None:
        raise ValueError(f'could not cover {poly}')
    _cuts[key] = [ccw[k] for k in best]
    return _cuts[key]


class Kit:
    """A group of whitebox parts in local metres that can be placed, turned and mirrored as a whole."""

    def __init__(self):
        self.parts = []

    def put(self, shape, name, matrix, centre, size, colour):
        self.parts.append((shape, name, matrix, centre, size, colour))

    def box(self, name, x, y, z, colour, rot=None):
        """A cube between two bounds on each axis, optionally turned about its own centre."""
        self.put(BOX, name, turn(*(rot or ())), tuple((a + b) / 2 for a, b in (x, y, z)),
                 tuple(abs(b - a) for a, b in (x, y, z)), colour)

    def rod(self, name, a, b, dia, colour, shape=CYL):
        """A cylinder from a to b, or a cone whose tip is b."""
        y = unit(sub(b, a))
        x = unit(cross(y, (0, 0, 1) if abs(y[2]) < 0.9 else (1, 0, 0)))
        self.put(shape, name, columns(x, y, cross(x, y)), mul(add(a, b), 0.5), (dia, length(sub(b, a)), dia), colour)

    def ball(self, name, centre, size, colour):
        self.put(BALL, name, turn(), centre, size if isinstance(size, tuple) else (size,) * 3, colour)

    def slab(self, name, origin, u, v, outline, thick, colour):
        """A flat convex outline drawn in the axes u, v from origin; it is `thick` deep along u x v."""
        w = cross(u, v)
        at = lambda p: add(origin, add(mul(u, p[0]), mul(v, p[1])))
        outline = [p for i, p in enumerate(outline) if math.dist(p, outline[i - 1]) > 1e-6]
        bends = [(q[0] - p[0]) * (r[1] - q[1]) - (q[1] - p[1]) * (r[0] - q[0])
                 for p, q, r in zip(outline[-2:] + outline, outline[-1:] + outline, outline)]
        if min(bends) < -1e-6 and max(bends) > 1e-6:
            raise ValueError(f'{name}: the outline is not convex')
        for q in cut(outline):
            deep = mul(w, thick / 2)
            if len(q) == 4:
                x, y = unit(sub(at(q[1]), at(q[0]))), unit(sub(at(q[3]), at(q[0])))
                self.put(BOX, name, columns(x, y, w), add(mul(add(at(q[0]), at(q[2])), 0.5), deep),
                         (math.dist(q[0], q[1]) + LAP, math.dist(q[0], q[3]) + LAP, thick), colour)
                continue
            sides = [(abs(math.dist(q[k], q[k - 1]) - math.dist(q[k], q[(k + 1) % 3])), k) for k in range(3)]
            k = min(sides)[1]
            tip, b0, b1 = at(q[k]), at(q[k - 1]), at(q[(k + 1) % 3])
            back = sub(mul(add(b0, b1), 0.5), tip)
            z = unit(back)
            # The prism's edge is at local -Z, half a unit from its pivot; its flat side is a quarter behind.
            self.put(PRISM, name, columns(cross(w, z), w, z), add(add(tip, mul(back, 2 / 3)), deep),
                     ((length(sub(b1, b0)) + LAP) / math.sqrt(0.75), thick, (length(back) + LAP) / 0.75), colour)

    def side(self, name, outline, x, colour):
        """An outline of (z, y) points drawn from the side and pulled across x."""
        self.slab(name, (max(x), 0, 0), (0, 0, 1), (0, 1, 0), outline, abs(x[1] - x[0]), colour)

    def face(self, name, outline, z, colour):
        """An outline of (x, y) points drawn from the front and pulled across z."""
        self.slab(name, (0, 0, min(z)), (1, 0, 0), (0, 1, 0), outline, abs(z[1] - z[0]), colour)

    def plate(self, name, points, inside, thick, colour):
        """A plate through 3 or 4 corners, its thickness towards the point `inside`."""
        a, b, c = points[:3]
        w = unit(cross(sub(b, a), sub(c, a)))
        if len(points) == 4 and abs(dot(sub(points[3], a), w)) > 0.004:
            d = points[3]
            self.plate(name, [a, b, c], inside, thick, colour)
            self.plate(name, [a, c, d], inside, thick, colour)
            return
        if dot(sub(inside, a), w) < 0:
            w = mul(w, -1)
        u = unit(sub(b, a))
        v = cross(w, u)
        self.slab(name, a, u, v, [(dot(sub(p, a), u), dot(sub(p, a), v)) for p in points], thick, colour)

    def shell(self, name, low, high, colour, thick=0.06, skip=(), caps='', cap_colour=None):
        """Armour between two outlines: low = (y, [(x, z), ...]) and high with as many corners.

        Every side is one plate with its thickness inwards; caps 'b' and 't' close the bottom and top."""
        (y0, ring0), (y1, ring1) = low, high
        n = len(ring0)
        c = tuple(sum(p[k] for p in (*ring0, *ring1)) / (2 * n) for k in (0, 1))
        inside = (c[0], (y0 + y1) / 2, c[1])
        for i in range(n):
            if i in skip:
                continue
            j = (i + 1) % n
            quad = [(ring0[i][0], y0, ring0[i][1]), (ring0[j][0], y0, ring0[j][1]),
                    (ring1[j][0], y1, ring1[j][1]), (ring1[i][0], y1, ring1[i][1])]
            points = [p for k, p in enumerate(quad) if math.dist(p, quad[k - 1]) > 0.005]
            if len(points) == 4 and self.nearly_square(points):
                self.bar(name, points, inside, thick, colour)
            elif len(points) > 2:
                self.plate(name, points, inside, thick, colour)
        for flag, y, ring, step in (('b', y0, ring0, thick), ('t', y1, ring1, -thick)):
            if flag in caps:
                x0, x1 = min(p[0] for p in ring), max(p[0] for p in ring)
                z0, z1 = min(p[1] for p in ring), max(p[1] for p in ring)
                f, g = ring[2][0] - ring[1][0], ring[3][0] - ring[4][0]     # corners cut at the front and back
                # A cap sits just inside the rim, so its square corners stay behind the cut ones.
                d, y = (0.03, y) if cap_colour else (-0.015, y + step / 2)
                self.box(name + ' cap', (x0 + max(f, g) / 2 + d, x1 - max(f, g) / 2 - d), sorted((y, y + step)),
                         (z0 + g / 2 + d, z1 - f / 2 - d), cap_colour or colour)

    @staticmethod
    def nearly_square(p, tolerance=0.012):
        """Four corners close enough to a rectangle for one cube."""
        width = length(sub(p[1], p[0]))
        lean = abs(dot(unit(sub(p[1], p[0])), unit(sub(p[3], p[0]))))
        return length(sub(sub(p[1], p[0]), sub(p[2], p[3]))) < tolerance and width * lean < tolerance

    def bar(self, name, p, inside, thick, colour):
        """One cube along the middle of a narrow four-cornered face, such as a cut corner."""
        a, b = mul(add(p[0], p[1]), 0.5), mul(add(p[3], p[2]), 0.5)
        y = unit(sub(b, a))
        edge = add(unit(sub(p[1], p[0])), unit(sub(p[2], p[3])))
        x = unit(sub(edge, mul(y, dot(edge, y))))
        z = cross(x, y)
        if dot(sub(inside, a), z) > 0:
            x, z = mul(x, -1), mul(z, -1)
        width = max(abs(dot(sub(p[1], p[0]), x)), abs(dot(sub(p[2], p[3]), x)))
        self.put(BOX, name, columns(x, y, z), add(mul(add(a, b), 0.5), mul(z, -thick / 2)),
                 (width + LAP, length(sub(b, a)) + LAP, thick), colour)

    def add(self, kit, matrix=None, at=(0, 0, 0), mirror=False, tag=''):
        """Place another kit; mirror flips it left to right in its own axes first."""
        matrix = matrix or turn()
        for shape, name, m, p, s, colour in kit.parts:
            if mirror:
                p = (-p[0], p[1], p[2])
                m = tuple(tuple(v * (-1 if (i == 0) != (j == 0) else 1) for j, v in enumerate(row))
                          for i, row in enumerate(m))
            self.put(shape, tag + name, matmul(matrix, m), add(at, apply(matrix, p)), s, colour)


def ring(x0, x1, z0, z1, front=0.0, back=0.0):
    """A plan outline with its corners cut: `front` metres off at +Z, `back` at -Z."""
    return [(x0 + front, z1), (x1 - front, z1), (x1, z1 - front), (x1, z0 + back),
            (x1 - back, z0), (x0 + back, z0), (x0, z0 + back), (x0, z1 - front)]


# ---------- colours ----------
IVORY = (0.90, 0.88, 0.82)
SHADE = (0.70, 0.70, 0.67)
STEEL = (0.29, 0.33, 0.37)
DARK = (0.10, 0.115, 0.135)
TEAL = (0.045, 0.31, 0.36)
SEA = (0.10, 0.50, 0.53)
ORANGE = (0.93, 0.42, 0.09)
BRASS = (0.76, 0.57, 0.27)
LAMP = (1.0, 0.90, 0.55)


def foot():
    """Origin at the ankle, sole 0.62 below."""
    k = Kit()
    k.side('sole', [(-0.40, -0.62), (0.52, -0.62), (0.52, -0.52), (-0.40, -0.52)], (-0.34, 0.34), DARK)
    k.side('instep', [(-0.34, -0.52), (0.72, -0.52), (0.70, -0.34), (0.22, 0.04), (-0.34, 0.04)], (-0.22, 0.22), IVORY)
    k.side('foot side', [(-0.32, -0.52), (0.62, -0.52), (0.54, -0.30), (0.20, -0.13), (-0.32, -0.13)], (-0.34, 0.34), SHADE)
    for s in (1, -1):
        k.side('toe', [(0.62, -0.62), (1.18, -0.62), (1.18, -0.50), (0.92, -0.24), (0.62, -0.24)],
               (0.035 * s, 0.37 * s), IVORY)
        k.box('toe cap', (0.07 * s, 0.33 * s), (-0.60, -0.48), (1.16, 1.24), TEAL)
        k.box('toe cap', (0.07 * s, 0.33 * s), (-0.41, -0.35), (0.97, 1.17), TEAL, (45, 0, 0))
        k.rod('ankle bolt', (0.30 * s, 0, 0), (0.41 * s, 0, 0), 0.30, STEEL)
    k.side('heel', [(-0.80, -0.62), (-0.40, -0.62), (-0.32, -0.06), (-0.56, -0.06)], (-0.20, 0.20), STEEL)
    k.box('heel plate', (-0.24, 0.24), (-0.52, -0.18), (-0.77, -0.68), IVORY, (23, 0, 0))
    k.rod('ankle pin', (0.41, 0, 0), (0.44, 0, 0), 0.15, BRASS)
    k.box('instep line', (-0.05, 0.05), (-0.235, -0.215), (0.24, 0.62), ORANGE, (44, 0, 0))
    k.ball('ankle', (0, 0, 0), 0.50, DARK)
    return k


def thigh():
    """Origin at the hip, knee 1.85 below, X outwards."""
    k = Kit()
    k.rod('thigh frame', (0, 0, 0), (0, -1.85, 0), 0.40, DARK)
    top, mid, low = ring(-0.33, 0.38, -0.36, 0.40, 0.13), ring(-0.33, 0.38, -0.36, 0.40, 0.13), ring(-0.27, 0.32, -0.30, 0.34, 0.13)
    k.shell('thigh', (-0.92, mid), (-0.20, top), IVORY, caps='t', cap_colour=STEEL)
    k.shell('thigh lower', (-1.42, low), (-0.96, mid), IVORY, caps='b', cap_colour=STEEL)
    k.box('thigh gap', (-0.25, 0.30), (-0.97, -0.91), (-0.32, 0.32), DARK)
    k.face('thigh plate', [(-0.15, -0.30), (0.20, -0.30), (0.20, -0.74), (0.02, -0.88), (-0.15, -0.74)], (0.40, 0.45), SHADE)
    k.side('thigh guard', [(-0.25, -0.30), (0.25, -0.30), (0.25, -0.86), (0.0, -1.20), (-0.25, -0.86)], (0.36, 0.43), STEEL)
    k.box('thigh mark', (0.43, 0.445), (-0.86, -0.40), (0.10, 0.15), ORANGE)
    k.rod('thigh bolt', (0.42, -0.95, 0.03), (0.455, -0.95, 0.03), 0.13, BRASS)
    k.box('knee cuff', (-0.24, 0.27), (-1.54, -1.42), (-0.26, 0.29), STEEL)
    for s in (1, -1):
        k.rod('knee piston', (0.15 * s, -1.38, -0.24), (0.15 * s, -1.98, -0.30), 0.09, BRASS)
    return k


def shin():
    """Origin at the knee, ankle 2.05 below."""
    k = Kit()
    k.rod('knee axle', (-0.36, 0, 0), (0.36, 0, 0), 0.46, DARK)
    k.rod('knee disc', (0.32, 0, 0), (0.42, 0, 0), 0.54, STEEL)
    k.rod('knee ring', (0.42, 0, 0), (0.45, 0, 0), 0.38, IVORY)
    k.rod('knee pin', (0.45, 0, 0), (0.48, 0, 0), 0.18, ORANGE)
    k.rod('knee disc', (-0.40, 0, 0), (-0.32, 0, 0), 0.48, STEEL)
    k.rod('shin frame', (0, 0, 0), (0, -2.05, 0), 0.36, DARK)
    a, b = ring(-0.27, 0.30, -0.26, 0.30, 0.12), ring(-0.37, 0.40, -0.46, 0.40, 0.12)
    c, d, e = ring(-0.31, 0.34, -0.40, 0.34, 0.12), ring(-0.34, 0.37, -0.37, 0.44, 0.12), ring(-0.47, 0.50, -0.50, 0.57, 0.12)
    k.shell('shin upper', (-0.86, b), (-0.30, a), IVORY, skip=(4,), caps='t', cap_colour=STEEL)
    k.shell('shin', (-1.60, c), (-0.86, b), IVORY, skip=(4,))
    k.box('shin back', (-0.26, 0.31), (-1.60, -0.40), (-0.40, -0.30), STEEL)
    k.box('shin gap', (-0.25, 0.28), (-1.66, -1.58), (-0.32, 0.33), DARK)
    k.shell('shin skirt', (-2.04, e), (-1.65, d), IVORY, caps='t', cap_colour=STEEL)
    k.box('skirt trim', (-0.33, 0.40), (-2.03, -1.97), (0.55, 0.59), ORANGE)
    # keel: two raised faces meeting on a line down the shin
    for s in (1, -1):
        for y0, z0, w0, y1, z1, w1 in ((-0.42, 0.50, 0.17, -1.00, 0.60, 0.21), (-1.02, 0.60, 0.21, -1.56, 0.55, 0.14)):
            k.bar('shin keel', [(0.03, y0, z0), (0.03 + w0 * s, y0, z0 - 0.13), (0.03 + w1 * s, y1, z1 - 0.15), (0.03, y1, z1)],
                  (0.03, -0.8, 0), 0.06, SHADE)
    # calf pack with vents and two small thrusters
    k.side('calf pack', [(-0.40, -0.52), (-0.58, -0.52), (-0.74, -0.80), (-0.70, -1.30), (-0.40, -1.46)], (-0.22, 0.28), STEEL)
    for i in range(3):
        k.box('calf vent', (-0.16, 0.22), (-0.80 - i * 0.13, -0.74 - i * 0.13), (-0.76 + i * 0.012, -0.68), DARK, (12, 0, 0))
    for x in (-0.08, 0.14):
        k.rod('calf thruster', (x, -1.24, -0.58), (x, -1.52, -0.66), 0.17, DARK)
    k.side('shin guard', [(-0.32, -0.56), (0.20, -0.56), (0.26, -0.92), (0.04, -1.50), (-0.24, -1.50)], (0.42, 0.49), TEAL)
    k.box('shin guard mark', (0.49, 0.51), (-0.94, -0.70), (-0.18, 0.12), IVORY)
    k.box('shin guard line', (0.49, 0.51), (-1.36, -1.02), (-0.06, -0.01), BRASS)
    # knee guard
    k.face('knee guard', [(-0.23, 0.28), (0.26, 0.28), (0.26, -0.16), (0.015, -0.42), (-0.23, -0.16)], (0.30, 0.43), IVORY)
    k.face('knee inset', [(-0.13, 0.16), (0.16, 0.16), (0.16, -0.10), (0.015, -0.255), (-0.13, -0.10)], (0.43, 0.48), TEAL)
    k.rod('knee stud', (0.015, 0.0, 0.47), (0.015, 0.0, 0.51), 0.13, BRASS)
    return k


def skirts():
    """Armour hanging from the belt on the right side; origin at the pelvis centre."""
    k = Kit()
    front = Kit()
    front.face('front skirt', [(-0.26, 0.05), (0.34, 0.05), (0.34, -0.74), (0.04, -1.00), (-0.26, -0.74)], (0, 0.09), IVORY)
    front.face('front skirt layer', [(-0.17, -0.08), (0.25, -0.08), (0.25, -0.46), (-0.17, -0.46)], (0.09, 0.125), SHADE)
    front.face('front skirt trim', [(-0.17, -0.56), (0.25, -0.56), (0.25, -0.70), (0.04, -0.87), (-0.17, -0.70)], (0.09, 0.125), TEAL)
    k.add(front, turn(-15, 10, 0), (0.50, 0.42, 0.50))
    side = Kit()
    side.side('side skirt', [(-0.44, 0.08), (0.40, 0.08), (0.52, -0.80), (0.08, -1.42), (-0.50, -1.12)], (0, 0.10), IVORY)
    side.side('side skirt field', [(-0.32, -0.12), (0.29, -0.12), (0.37, -0.76), (0.06, -1.20), (-0.37, -0.98)], (0.10, 0.14), TEAL)
    side.box('side skirt band', (0.14, 0.155), (-0.29, -0.22), (-0.34, 0.31), BRASS)
    side.side('side skirt mark', [(-0.02, -0.46), (0.12, -0.66), (-0.02, -0.86), (-0.16, -0.66)], (0.14, 0.17), IVORY)
    side.rod('side skirt hinge', (-0.08, 0.06, -0.26), (-0.08, 0.06, 0.22), 0.16, STEEL)
    k.add(side, turn(0, 0, 13), (0.90, 0.44, 0.0))
    rear = Kit()
    rear.face('rear skirt', [(-0.35, 0.05), (0.37, 0.05), (0.37, -0.70), (0.01, -0.98), (-0.35, -0.70)], (-0.09, 0), IVORY)
    rear.face('rear skirt trim', [(-0.27, -0.42), (0.29, -0.42), (0.29, -0.64), (0.01, -0.85), (-0.27, -0.64)], (-0.125, -0.09), TEAL)
    k.add(rear, turn(17, 0, 0), (0.44, 0.42, -0.42))
    return k


def pelvis():
    k = Kit()
    k.box('pelvis', (-0.46, 0.46), (-0.18, 0.44), (-0.36, 0.36), STEEL)
    k.rod('hip axle', (-0.72, 0, 0), (0.72, 0, 0), 0.40, DARK)
    k.side('groin', [(0.30, 0.44), (0.60, 0.34), (0.54, -0.26), (0.24, -0.56), (-0.16, -0.40), (-0.16, 0.40)], (-0.17, 0.17), IVORY)
    k.side('groin line', [(0.34, 0.24), (0.61, 0.26), (0.555, -0.24), (0.34, -0.34)], (-0.055, 0.055), TEAL)
    k.shell('belt', (0.44, ring(-0.60, 0.60, -0.44, 0.50, 0.16, 0.12)), (0.66, ring(-0.60, 0.60, -0.44, 0.50, 0.16, 0.12)), IVORY, caps='tb', cap_colour=STEEL)
    k.rod('belt lamp ring', (0, 0.54, 0.44), (0, 0.54, 0.55), 0.24, BRASS)
    k.rod('belt lamp', (0, 0.54, 0.54), (0, 0.54, 0.575), 0.15, LAMP)
    for s in (1, -1):
        k.box('belt stud', (0.20 * s, 0.36 * s), (0.49, 0.60), (0.44, 0.515), STEEL)
        k.add(skirts(), mirror=s < 0)
    return k


def torso():
    """Origin at the bottom of the waist, shoulders at y 1.62."""
    k = Kit()
    k.rod('spine', (0, -0.30, -0.04), (0, 0.45, -0.04), 0.66, DARK)
    for y in (-0.16, 0.0):
        k.rod('waist ring', (0, y - 0.045, -0.04), (0, y + 0.045, -0.04), 0.80, STEEL)
    for s in (1, -1):
        k.rod('waist hose', (0.36 * s, -0.28, 0.18), (0.42 * s, 0.25, 0.22), 0.09, STEEL)
    k.shell('belly', (0.10, ring(-0.38, 0.38, -0.34, 0.42, 0.14)), (0.40, ring(-0.48, 0.48, -0.44, 0.52, 0.14)), SHADE, caps='b', cap_colour=DARK)
    k.box('belly gap', (-0.40, 0.40), (0.37, 0.48), (-0.36, 0.42), DARK)
    a, b, c, d = (ring(-0.52, 0.52, -0.42, 0.52, 0.18), ring(-1.00, 1.00, -0.56, 0.82, 0.24),
                  ring(-0.96, 0.96, -0.52, 0.44, 0.20), ring(-0.72, 0.72, -0.42, 0.20, 0.20))
    k.shell('chest low', (0.45, a), (0.98, b), IVORY, caps='b', cap_colour=STEEL)
    k.shell('chest', (0.98, b), (1.56, c), IVORY)
    k.shell('chest top', (1.56, c), (1.74, d), SHADE, caps='t', cap_colour=STEEL)
    # cockpit keel
    k.side('hatch', [(0.44, 0.52), (0.98, 0.98), (0.92, 1.12), (0.52, 1.52), (0.30, 1.40)], (-0.17, 0.17), TEAL)
    k.side('hatch frame', [(0.42, 0.50), (0.93, 0.95), (0.89, 1.07), (0.50, 1.50), (0.28, 1.38)], (-0.235, 0.235), DARK)
    slope = math.degrees(math.atan2(0.38, 0.58))
    front = Kit()
    front.box('hatch line', (-0.035, 0.035), (-0.19, 0.17), (0.10, 0.17), LAMP)
    for s in (1, -1):
        g = Kit()
        g.face('intake', [(0.33, -0.23), (0.78, -0.23), (0.84, -0.05), (0.72, 0.24), (0.33, 0.24)], (-0.02, 0.05), STEEL)
        g.box('intake well', (0.38, 0.74), (-0.17, 0.18), (0.05, 0.06), DARK)
        for i in range(4):
            g.box('intake blade', (0.39, 0.74 - i * 0.015), (-0.155 + i * 0.085, -0.10 + i * 0.085), (0.045, 0.095), IVORY if i < 3 else BRASS, (24, 0, 0))
        front.add(g, mirror=s < 0)
    k.add(front, turn(-slope, 0, 0), (0, 1.27, 0.63))
    for s in (1, -1):
        k.box('flank', (0.96 * s, 1.08 * s), (0.86, 1.44), (-0.40, 0.34), STEEL)
        k.rod('shoulder axle', (0.90 * s, 1.20, -0.04), (1.30 * s, 1.20, -0.04), 0.50, DARK)
        k.rod('shoulder collar', (1.05 * s, 1.20, -0.04), (1.14 * s, 1.20, -0.04), 0.66, BRASS)
    # high collar around the head, open at the front
    for s in (1, -1):
        g = Kit()
        g.side('collar', [(-0.56, 0), (0.30, 0), (0.02, 0.46), (-0.30, 0.62), (-0.56, 0.62)], (0, 0.09), IVORY)
        g.side('collar lining', [(-0.50, 0.04), (0.22, 0.04), (-0.02, 0.42), (-0.50, 0.55)], (-0.03, 0), TEAL)
        k.add(placed(g, turn(0, -8, -9), (0.50, 1.62, 0)), mirror=s < 0)
    k.face('collar back', [(-0.52, 1.60), (0.52, 1.60), (0.52, 2.08), (0.34, 2.26), (-0.34, 2.26), (-0.52, 2.08)], (-0.62, -0.53), IVORY)
    k.face('collar back lining', [(-0.46, 1.64), (0.46, 1.64), (0.40, 2.18), (-0.40, 2.18)], (-0.53, -0.50), TEAL)
    k.face('belly plate', [(-0.16, 0.33), (0.16, 0.33), (0.16, 0.22), (0, 0.11), (-0.16, 0.22)], (0.42, 0.55), TEAL)
    k.rod('neck', (0, 1.66, -0.06), (0, 2.02, -0.04), 0.34, DARK)
    k.rod('neck ring', (0, 1.74, -0.06), (0, 1.82, -0.06), 0.46, STEEL)
    return k


def placed(kit, matrix, at):
    k = Kit()
    k.add(kit, matrix, at)
    return k


def head():
    """Origin at the top of the neck. A lighthouse lantern under a hood: lit bars behind louvres."""
    k = Kit()
    k.box('jaw', (-0.17, 0.17), (-0.04, 0.28), (-0.30, 0.24), STEEL)
    k.side('mask', [(0.20, 0.00), (0.38, 0.04), (0.47, 0.22), (0.42, 0.28), (0.20, 0.28)], (-0.11, 0.11), IVORY)
    for s in (1, -1):
        k.side('cheek', [(-0.24, 0.03), (0.24, 0.03), (0.39, 0.18), (0.39, 0.28), (-0.24, 0.28)], (0.13 * s, 0.31 * s), IVORY)
        k.box('mask slot', (0.03 * s, 0.075 * s), (0.08, 0.20), (0.40, 0.445), DARK, (-14, 0, 0))
        k.rod('ear', (0.28 * s, 0.38, -0.08), (0.40 * s, 0.38, -0.08), 0.34, STEEL)
        k.rod('ear ring', (0.40 * s, 0.38, -0.08), (0.43 * s, 0.38, -0.08), 0.24, BRASS)
        k.rod('ear lamp', (0.43 * s, 0.38, -0.08), (0.45 * s, 0.38, -0.08), 0.12, LAMP)
    k.box('lantern', (-0.29, 0.29), (0.27, 0.52), (-0.34, 0.33), DARK)
    for i in range(3):
        k.box('lantern bar', (-0.30, 0.30), (0.300 + i * 0.075, 0.343 + i * 0.075), (0.09, 0.37), LAMP)
    k.box('lantern post', (-0.02, 0.02), (0.27, 0.52), (0.33, 0.39), DARK)
    k.shell('hood', (0.52, ring(-0.37, 0.37, -0.45, 0.48, 0.12, 0.10)), (0.67, ring(-0.32, 0.32, -0.40, 0.43, 0.12, 0.10)), IVORY, caps='b', cap_colour=STEEL)
    k.shell('hood top', (0.67, ring(-0.32, 0.32, -0.40, 0.43, 0.12, 0.10)), (0.87, ring(-0.14, 0.14, -0.22, 0.25, 0.12, 0.10)), IVORY, caps='t')
    k.side('hood peak', [(0.40, 0.53), (0.62, 0.53), (0.42, 0.68)], (-0.21, 0.21), IVORY)
    k.side('crest', [(0.47, 0.67), (0.18, 0.96), (-0.66, 1.05), (-0.36, 0.72)], (-0.045, 0.045), TEAL)
    k.side('crest edge', [(0.20, 0.955), (-0.66, 1.045), (-0.70, 1.095), (0.14, 1.005)], (-0.03, 0.03), BRASS)
    k.side('nape', [(-0.34, 0.05), (-0.34, 0.50), (-0.50, 0.46), (-0.46, 0.14)], (-0.20, 0.20), IVORY)
    k.rod('antenna', (-0.42, 0.42, -0.14), (-0.50, 1.36, -0.62), 0.04, STEEL)
    k.rod('antenna tip', (-0.50, 1.36, -0.62), (-0.515, 1.54, -0.71), 0.055, ORANGE)
    return k


def pauldron():
    """Origin at the shoulder joint, X outwards."""
    k = Kit()
    a, b, c = ring(-0.30, 0.66, -0.66, 0.66, 0.15, 0.15), ring(-0.20, 0.56, -0.56, 0.56, 0.15, 0.15), ring(0.02, 0.34, -0.34, 0.34, 0.15, 0.15)
    k.shell('pauldron', (0.12, a), (0.48, b), IVORY, skip=(6,), caps='b', cap_colour=DARK)
    k.shell('pauldron top', (0.48, b), (0.68, c), IVORY, caps='t')
    k.shell('lame', (-0.16, ring(-0.10, 0.76, -0.72, 0.72, 0.17, 0.17)), (0.08, ring(-0.10, 0.68, -0.64, 0.64, 0.17, 0.17)), TEAL, skip=(5, 6, 7), caps='b', cap_colour=DARK)
    k.shell('lame low', (-0.44, ring(0.06, 0.74, -0.64, 0.64, 0.18, 0.18)), (-0.20, ring(0.06, 0.68, -0.58, 0.58, 0.18, 0.18)), IVORY, skip=(5, 6, 7), caps='b', cap_colour=DARK)
    k.side('lame edge', [(-0.46, -0.19), (0.46, -0.19), (0.46, -0.15), (-0.46, -0.15)], (0.70, 0.785), BRASS)
    tilt = math.degrees(math.atan2(0.10, 0.36))
    g = Kit()
    g.side('crest mark', [(0, -0.12), (0.12, 0.0), (0, 0.12), (-0.12, 0.0)], (0, 0.035), ORANGE)
    k.add(g, turn(0, 0, tilt), (0.605, 0.31, 0))
    for z in (-0.13, 0.13):
        k.rod('pauldron vernier', (0.10, 0.60, z), (0.10, 0.74, z), 0.13, STEEL)
    for s in (1, -1):
        k.box('pauldron vent', (0.06, 0.36), (0.20, 0.27), (0.60 * s, 0.665 * s), DARK, (8 * s * -1, 0, 0))
        k.box('pauldron vent', (0.06, 0.36), (0.32, 0.39), (0.565 * s, 0.63 * s), DARK, (8 * s * -1, 0, 0))
    return k


def upper_arm():
    k = Kit()
    k.rod('arm frame', (0, 0, 0), (0, -1.35, 0), 0.34, DARK)
    a = b = ring(-0.23, 0.25, -0.25, 0.25, 0.08)
    k.shell('upper arm', (-1.06, b), (-0.46, a), IVORY, caps='b', cap_colour=STEEL)
    k.side('upper arm guard', [(-0.16, -0.56), (0.16, -0.56), (0.16, -0.88), (0, -1.02), (-0.16, -0.88)], (0.23, 0.30), STEEL)
    return k


def forearm():
    """Origin at the elbow, wrist 1.25 below; Z is the thumb side."""
    k = Kit()
    k.rod('elbow', (-0.27, 0, 0), (0.27, 0, 0), 0.42, DARK)
    for s in (1, -1):
        k.rod('elbow cap', (0.25 * s, 0, 0), (0.31 * s, 0, 0), 0.32, STEEL)
    k.rod('elbow pin', (0.31, 0, 0), (0.335, 0, 0), 0.15, BRASS)
    k.rod('forearm frame', (0, 0, 0), (0, -1.30, 0), 0.30, DARK)
    a, b, c = ring(-0.21, 0.22, -0.23, 0.23, 0.08), ring(-0.31, 0.32, -0.33, 0.33, 0.08), ring(-0.24, 0.25, -0.26, 0.26, 0.08)
    k.shell('forearm', (-0.50, b), (-0.20, a), IVORY, skip=(2,), caps='t', cap_colour=STEEL)
    k.shell('forearm', (-1.04, c), (-0.50, b), IVORY, skip=(2,))
    k.shell('cuff', (-1.20, ring(-0.28, 0.31, -0.30, 0.30, 0.10)), (-1.06, ring(-0.28, 0.31, -0.30, 0.30, 0.10)), TEAL, caps='tb', cap_colour=DARK)
    k.side('gauntlet', [(-0.24, -0.08), (0.24, -0.08), (0.24, -0.98), (0, -1.36), (-0.24, -0.98)], (0.31, 0.39), SHADE)
    k.side('gauntlet field', [(-0.16, -0.40), (0.16, -0.40), (0.16, -0.94), (0, -1.18), (-0.16, -0.94)], (0.39, 0.42), TEAL)
    k.box('gauntlet line', (0.42, 0.435), (-0.98, -0.56), (-0.025, 0.025), BRASS)
    return k


def fist():
    """Origin at the wrist, the grip runs along Z through (-0.06, -0.42)."""
    k = Kit()
    k.box('palm', (0.02, 0.15), (-0.40, -0.02), (-0.20, 0.20), STEEL)
    k.box('hand guard', (0.13, 0.20), (-0.36, -0.06), (-0.17, 0.17), IVORY)
    for i in range(4):
        z = -0.165 + i * 0.11
        w = 0.092
        a, b, c, d = (0.10, -0.36), (0.055, -0.57), (-0.145, -0.575), (-0.185, -0.40)
        for (x0, y0), (x1, y1) in ((a, b), (b, c), (c, d)):
            n = math.hypot(x1 - x0, y1 - y0)
            m = columns(((y1 - y0) / n, -(x1 - x0) / n, 0), ((x1 - x0) / n, (y1 - y0) / n, 0), (0, 0, 1))
            k.put(BOX, 'finger', m, ((x0 + x1) / 2, (y0 + y1) / 2, z), (0.085, n + 0.04, w), DARK if (x0, y0) != a else STEEL)
    k.rod('thumb', (0.0, -0.14, 0.18), (-0.15, -0.34, 0.24), 0.10, STEEL)
    k.rod('thumb tip', (-0.15, -0.34, 0.24), (-0.12, -0.50, 0.24), 0.09, DARK)
    return k


def halberd():
    """The keeper's lantern on a pole: origin on the ground, Y up."""
    k = Kit()
    k.rod('butt', (0, 0.34, 0), (0, 0.0, 0), 0.20, BRASS, CONE)
    k.rod('pole', (0, 0.28, 0), (0, 7.55, 0), 0.12, STEEL)
    for y in (0.34, 1.5, 3.1, 4.55, 6.1, 7.05):
        k.rod('pole band', (0, y, 0), (0, y + 0.10, 0), 0.18, BRASS)
    k.rod('grip', (0, 4.75, 0), (0, 5.95, 0), 0.145, DARK)
    k.rod('lantern neck', (0, 7.62, 0), (0, 7.28, 0), 0.40, STEEL, CONE)
    k.rod('lantern floor', (0, 7.55, 0), (0, 7.65, 0), 0.74, BRASS)
    k.rod('lantern light', (0, 7.62, 0), (0, 8.42, 0), 0.40, LAMP)
    for i in range(4):
        k.rod('lens ring', (0, 7.74 + i * 0.17, 0), (0, 7.785 + i * 0.17, 0), 0.50, IVORY)
    for i in range(6):
        t = math.radians(i * 60 + 30)
        x, z = math.cos(t) * 0.31, math.sin(t) * 0.31
        k.rod('lantern bar', (x, 7.63, z), (x, 8.42, z), 0.055, STEEL)
    k.rod('lantern roof', (0, 8.40, 0), (0, 8.49, 0), 0.76, BRASS)
    k.rod('lantern cap', (0, 8.48, 0), (0, 8.86, 0), 0.66, TEAL, CONE)
    # spear head and one hooked blade
    k.face('blade', [(-0.09, 8.68), (0.09, 8.68), (0.24, 9.12), (0, 10.55), (-0.24, 9.12)], (-0.045, 0.045), IVORY)
    k.face('blade core', [(-0.05, 8.72), (0.05, 8.72), (0.10, 9.14), (0, 10.05), (-0.10, 9.14)], (-0.065, 0.065), TEAL)
    k.rod('blade collar', (0, 8.70, 0), (0, 8.84, 0), 0.24, BRASS)
    for tri in ([(0.33, 7.70), (0.80, 7.46), (0.98, 7.92), (0.33, 8.02)], [(0.33, 8.02), (0.98, 7.92), (0.86, 8.52), (0.33, 8.30)]):
        k.face('axe', tri, (-0.05, 0.05), SHADE)
    k.face('axe edge', [(0.80, 7.46), (0.94, 7.36), (1.14, 7.93), (0.98, 7.92)], (-0.03, 0.03), IVORY)
    k.face('axe edge', [(0.98, 7.92), (1.14, 7.93), (0.98, 8.64), (0.86, 8.52)], (-0.03, 0.03), IVORY)
    k.face('hook', [(-0.34, 7.84), (-0.34, 8.20), (-0.72, 7.74)], (-0.04, 0.04), IVORY)
    return k


def shield():
    """X outwards, Y up; the ridge runs down the middle."""
    k = Kit()
    def layer(name, ridge, edge, thick, colour):
        for s in (1, -1):
            flip = lambda p: (p[0], p[1], p[2] * s)
            r, e = [flip(p) for p in ridge], [flip(p) for p in edge]
            for i in range(len(r) - 1):
                k.plate(name, [r[i], r[i + 1], e[i + 1], e[i]], (-3, 0, 0), thick, colour)
    layer('shield rim', [(0.20, 1.62, 0), (0.30, 0.30, 0), (0.06, -2.35, 0)], [(0.02, 1.42, 0.72), (0.0, 0.42, 0.98), (0.0, -1.10, 0.66)], 0.06, STEEL)
    layer('shield', [(0.27, 1.50, 0), (0.37, 0.30, 0), (0.15, -2.12, 0)], [(0.11, 1.32, 0.62), (0.09, 0.40, 0.86), (0.09, -1.02, 0.56)], 0.08, IVORY)
    layer('shield field', [(0.31, 1.20, 0), (0.40, 0.28, 0), (0.24, -1.50, 0)], [(0.215, 1.06, 0.40), (0.205, 0.36, 0.58), (0.195, -0.80, 0.36)], 0.06, TEAL)
    k.rod('shield boss', (0.33, 0.28, 0), (0.45, 0.28, 0), 0.62, BRASS)
    k.rod('shield boss well', (0.45, 0.28, 0), (0.47, 0.28, 0), 0.48, DARK)
    k.rod('shield lamp', (0.45, 0.28, 0), (0.50, 0.28, 0), 0.30, LAMP)
    for i in range(3):
        k.box('shield louvre', (0.46, 0.515), (0.165 + i * 0.09, 0.195 + i * 0.09), (-0.22, 0.22), BRASS)
    k.rod('shield grip', (-0.30, 0.10, -0.32), (-0.30, 0.10, 0.32), 0.12, DARK)
    k.box('shield mount', (-0.32, 0.10), (-0.10, 0.62), (-0.14, 0.14), STEEL)
    return k


def backpack():
    """In torso axes."""
    k = Kit()
    k.side('pack', [(-0.50, 0.66), (-0.94, 0.80), (-1.04, 1.10), (-0.94, 1.52), (-0.50, 1.62)], (-0.54, 0.54), STEEL)
    k.side('pack spine', [(-0.90, 0.84), (-1.08, 1.02), (-1.10, 1.30), (-0.92, 1.56)], (-0.10, 0.10), IVORY)
    k.box('pack lamp', (-0.05, 0.05), (1.10, 1.28), (-1.12, -1.08), LAMP)
    for s in (1, -1):
        g = Kit()
        g.rod('thruster', (0.32, 1.10, -1.00), (0.34, 0.52, -1.20), 0.50, IVORY)
        g.rod('thruster band', (0.337, 0.60, -1.172), (0.340, 0.52, -1.20), 0.54, TEAL)
        g.rod('nozzle', (0.352, 0.16, -1.324), (0.338, 0.60, -1.172), 0.62, DARK, CONE)
        g.rod('nozzle flame', (0.352, 0.165, -1.322), (0.353, 0.145, -1.329), 0.46, ORANGE)
        g.rod('thruster cap', (0.32, 1.10, -1.00), (0.312, 1.32, -0.924), 0.50, STEEL, CONE)
        # two long binders hanging like a short cloak
        w = Kit()
        w.side('binder', [(-0.30, 0.16), (0.28, 0.16), (0.34, -0.60), (0.04, -2.30), (-0.22, -2.30), (-0.44, -0.60)], (0, 0.11), IVORY)
        w.side('binder field', [(-0.31, -0.40), (0.23, -0.40), (0.03, -1.72), (-0.17, -1.72)], (0.11, 0.145), TEAL)
        w.side('binder edge', [(0.10, -2.02), (0.045, -2.34), (-0.225, -2.34), (-0.265, -2.02)], (-0.015, 0.125), ORANGE)
        w.box('binder band', (0.11, 0.135), (-0.22, 0.02), (-0.28, 0.24), SHADE)
        w.box('binder rail', (0.145, 0.165), (-1.30, -0.40), (-0.09, -0.04), BRASS)
        w.rod('binder hinge', (-0.06, 0.04, -0.04), (0.17, 0.04, -0.04), 0.24, STEEL)
        g.add(w, turn(16, 24, 13), (0.66, 1.42, -0.86))
        g.box('binder arm', (0.40, 0.72), (1.36, 1.50), (-0.95, -0.78), DARK)
        k.add(g, mirror=s < 0)
    # signal cannon folded over the left shoulder
    x, y = -0.64, 2.16
    k.box('cannon post', (x - 0.10, x + 0.12), (1.46, 2.10), (-0.92, -0.70), STEEL)
    k.rod('cannon pivot', (x - 0.24, y - 0.10, -0.80), (x + 0.24, y - 0.10, -0.80), 0.34, BRASS)
    c = Kit()
    c.side('cannon', [(-0.95, -0.16), (0.55, -0.16), (0.75, -0.04), (0.60, 0.14), (-0.60, 0.20), (-0.95, 0.10)], (-0.15, 0.15), IVORY)
    c.side('cannon side', [(-0.80, -0.10), (0.30, -0.10), (0.42, 0.0), (0.30, 0.08), (-0.80, 0.08)], (-0.19, 0.19), TEAL)
    c.box('cannon cell', (-0.19, 0.19), (-0.20, 0.16), (-1.20, -0.93), STEEL)
    c.box('cannon cell mark', (-0.195, 0.195), (-0.08, 0.04), (-1.12, -1.04), ORANGE)
    c.rod('cannon barrel', (0, -0.02, 0.60), (0, -0.02, 1.75), 0.17, DARK)
    for i in range(3):
        c.rod('cannon ring', (0, -0.02, 0.80 + i * 0.16), (0, -0.02, 0.87 + i * 0.16), 0.27, BRASS)
    c.rod('cannon muzzle', (0, -0.02, 1.62), (0, -0.02, 1.88), 0.25, STEEL)
    c.rod('cannon bore', (0, -0.02, 1.87), (0, -0.02, 1.89), 0.14, LAMP)
    c.rod('cannon sight', (0.0, 0.215, -0.30), (0.0, 0.205, 0.22), 0.13, STEEL)
    k.add(c, turn(-9, -3, 0), (x, y, -0.62))
    return k


def assemble():
    """Pose: weight on both legs, lantern planted on the right, shield forward on the left."""
    whole = Kit()
    base, facing = (0, 4.30, 0), turn(0, -5, 0)
    whole.add(pelvis(), facing, base)
    chest_turn = matmul(facing, turn(3, 9, 0))
    chest = add(base, apply(facing, (0, 0.92, 0)))
    whole.add(torso(), chest_turn, chest)
    whole.add(backpack(), chest_turn, chest)
    whole.add(head(), matmul(chest_turn, turn(2, 9, 0)), add(chest, apply(chest_turn, (0, 1.90, -0.03))))
    for s, ankle, toe, knee in ((1, (0.98, 0.62, 0.62), 14, (0.25, 0, 1)), (-1, (-1.12, 0.62, -0.42), -27, (-0.45, 0, 1))):
        hip = add(base, apply(facing, (0.62 * s, 0, 0)))
        joint = bend(hip, ankle, 1.85, 2.05, knee)
        whole.add(thigh(), bone(hip, joint, knee), hip, s < 0)
        whole.add(shin(), bone(joint, ankle, knee), joint, s < 0)
        whole.add(foot(), turn(0, toe, 0), ankle, s < 0)
    shoulders = {s: add(chest, apply(chest_turn, (1.38 * s, 1.20, -0.04))) for s in (1, -1)}
    for s in (1, -1):
        whole.add(pauldron(), matmul(chest_turn, turn(0, 0, -7 * s)), shoulders[s], s < 0)
    # right arm holds the pole upright
    wrist, up = (2.25, 5.42, 0.92), (0, 1, 0)
    elbow = bend(shoulders[1], wrist, 1.35, 1.25, (0.55, -1, -0.55))
    whole.add(upper_arm(), bone(shoulders[1], elbow, (0, 0, 1)), shoulders[1])
    fore = bone(elbow, wrist, up)
    whole.add(forearm(), fore, elbow)
    whole.add(fist(), fore, wrist)
    grip = add(wrist, apply(fore, (-0.06, -0.42, 0)))
    pole = columns(*(apply(turn(0, 28, 0), v) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1))))
    whole.add(halberd(), pole, (grip[0], 0, grip[2]))
    # left arm carries the shield
    wrist = (-2.02, 4.86, 0.98)
    elbow = bend(shoulders[-1], wrist, 1.35, 1.25, (-0.8, -0.8, -0.6))
    whole.add(upper_arm(), bone(shoulders[-1], elbow, (0, 0, 1)), shoulders[-1], True)
    fore = bone(elbow, wrist, up)
    whole.add(forearm(), fore, elbow, True)
    whole.add(fist(), fore, wrist, True)
    guard = matmul(turn(0, 232, 0), turn(0, 0, 5))
    whole.add(shield(), guard, add(add(wrist, apply(fore, (0.06, -0.42, 0))), apply(guard, (0.32, -0.10, 0))))
    return whole


def build():
    from scene_builder import MiliastraSceneBuilder
    b = MiliastraSceneBuilder('守望者机甲')
    for shape, name, m, p, s, colour in assemble().parts:
        rx, ry, rz = angles(m)
        # The builder takes Blender axes: X right, Y forward, Z up.
        b.add_entity('mech', shape, name, p[0], p[2], p[1], s[0], s[2], s[1], rx=rx, ry=ry, rz=rz, color=(*colour, 1))
    return b

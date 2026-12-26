"""Rounded rectangles, capsules and polygons out of the shapes interface controls have: rectangles, ellipses, isosceles triangles.

Everything here is y up, angles in degrees counter-clockwise. A piece is (kind, x, y, width, height, degrees).
"""
import math

NEAR = 1e-7


def _turned(x, y, dx, dy, degrees):
    a = math.radians(degrees)
    return x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a)


def rounded_rect(x, y, w, h, radius, degrees=0):
    r = min(radius, w / 2, h / 2)
    if r <= NEAR:
        return [('rect', x, y, w, h, degrees)]
    if abs(min(w, h) / 2 - r) < NEAR:
        return capsule(x, y, w, h, degrees)
    dx, dy = w / 2 - r, h / 2 - r
    return [('rect', x, y, w, h - 2 * r, degrees), ('rect', x, y, w - 2 * r, h, degrees),
            *(('ellipse', *_turned(x, y, sx * dx, sy * dy, degrees), 2 * r, 2 * r, degrees) for sx, sy in ((-1, 1), (1, 1), (1, -1), (-1, -1)))]


def capsule(x, y, w, h, degrees=0):
    if abs(w - h) < NEAR:
        return [('ellipse', x, y, w, h, degrees)]
    r, far = min(w, h) / 2, abs(w - h) / 2
    ends = [(far, 0), (-far, 0)] if w > h else [(0, far), (0, -far)]
    body = (w - h, h) if w > h else (w, h - w)
    return [('rect', x, y, *body, degrees), *(('ellipse', *_turned(x, y, *end, degrees), 2 * r, 2 * r, degrees) for end in ends)]


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _isosceles(a, b, c):
    """The triangle as one control when two of its sides are equal, else None."""
    for top, left, right in ((a, b, c), (b, c, a), (c, a, b)):
        p, q = math.dist(top, left), math.dist(top, right)
        if abs(p - q) <= 1e-4 * max(p, q):
            foot = ((left[0] + right[0]) / 2, (left[1] + right[1]) / 2)
            height = math.dist(top, foot)
            up = math.degrees(math.atan2(top[1] - foot[1], top[0] - foot[0])) - 90
            return ('triangle', (top[0] + foot[0]) / 2, (top[1] + foot[1]) / 2, math.dist(left, right), height, up)
    return None


def _triangle(a, b, c):
    """A triangle cut into the fewest isosceles ones this way: 1, 2 (right or a lucky cut), 3 (acute) or 4."""
    one = _isosceles(a, b, c)
    if one:
        return [one]
    best = None
    for top, left, right in ((a, b, c), (b, c, a), (c, a, b)):
        # One cut from a corner to a point of the other side as far from the corner as from an end, or as long as a side.
        base = math.dist(left, right)
        ux, uy = (right[0] - left[0]) / base, (right[1] - left[1]) / base
        along = (top[0] - left[0]) * ux + (top[1] - left[1]) * uy
        p, q = math.dist(top, left), math.dist(top, right)
        for t in (p, base - q, p * p / (2 * along) if along > NEAR else -1, base - q * q / (2 * (base - along)) if base - along > NEAR else -1, 2 * along, 2 * along - base):
            if NEAR * base < t < base * (1 - NEAR):
                cut = (left[0] + ux * t, left[1] + uy * t)
                halves = _isosceles(top, left, cut), _isosceles(top, cut, right)
                if all(halves):
                    return list(halves)
                if best is None and any(halves):
                    rest = (top, cut, right) if halves[0] else (top, left, cut)
                    best = (halves[0] or halves[1], rest)
    sides = sorted((math.dist(b, c), math.dist(c, a), math.dist(a, b)))
    if sides[0] ** 2 + sides[1] ** 2 > sides[2] ** 2:      # acute: the centre of the circle through the corners is inside
        d = 2 * _cross(a, b, c)
        sq = [p[0] ** 2 + p[1] ** 2 for p in (a, b, c)]
        centre = ((sq[0] * (b[1] - c[1]) + sq[1] * (c[1] - a[1]) + sq[2] * (a[1] - b[1])) / d,
                  (sq[0] * (c[0] - b[0]) + sq[1] * (a[0] - c[0]) + sq[2] * (b[0] - a[0])) / d)
        return [_isosceles(p, q, centre) for p, q in ((a, b), (b, c), (c, a))]
    # Obtuse: the height from the wide corner makes two right triangles.
    top, left, right = max(((a, b, c), (b, c, a), (c, a, b)), key=lambda t: math.dist(t[1], t[2]))
    base = math.dist(left, right)
    ux, uy = (right[0] - left[0]) / base, (right[1] - left[1]) / base
    along = (top[0] - left[0]) * ux + (top[1] - left[1]) * uy
    foot = (left[0] + ux * along, left[1] + uy * along)
    pieces = []
    for p, q in ((top, left), (top, right)):
        middle = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        pieces += [_isosceles(foot, p, middle), _isosceles(foot, middle, q)]
    return pieces


def _meet(p, q, r, s):
    """Whether two cuts cross."""
    return _cross(p, q, r) * _cross(p, q, s) < 0 and _cross(r, s, p) * _cross(r, s, q) < 0


def _rectangle(points):
    if len(points) != 4:
        return None
    a, b, c, d = points
    sides = math.dist(a, b), math.dist(b, c)
    if abs(a[0] + c[0] - b[0] - d[0]) + abs(a[1] + c[1] - b[1] - d[1]) > 1e-4 * sum(sides) or \
            abs(math.dist(a, c) - math.dist(b, d)) > 1e-4 * sum(sides):
        return None
    return ('rect', (a[0] + c[0]) / 2, (a[1] + c[1]) / 2, *sides, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))


def polygon(points):
    """A simple polygon, convex or not, out of rectangles and isosceles triangles that do not overlap."""
    points = [tuple(map(float, p)) for p in points]
    points = _corners(points)
    count = len(points)
    if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(points, points[1:] + points[:1])) < 0:
        points.reverse()
    edges = [(points[n], points[(n + 1) % count]) for n in range(count)]
    if any(_meet(*edges[i], *edges[j]) for i in range(count) for j in range(i + 2, count) if (j + 1) % count != i):
        raise ValueError('多边形的边不能互相穿过')
    left = [40]
    return _cut(points, left, 0)


def _cut(points, left, deep):
    """The fewest pieces found: cut into triangles as it is, or first along the line of one of its edges where it bends inwards."""
    pieces = _pieces(points)
    count = len(points)
    if len(pieces) < 2 or deep > 5:
        return pieces
    for n in range(count):
        before, corner, after = points[n - 1], points[n], points[(n + 1) % count]
        if _cross(before, corner, after) >= 0:
            continue
        for start in (before, after):
            if left[0] <= 0:
                return pieces
            hit = None
            dx, dy = corner[0] - start[0], corner[1] - start[1]
            for k in range(count):
                a, b = points[k], points[(k + 1) % count]
                if corner in (a, b):
                    continue
                ex, ey = b[0] - a[0], b[1] - a[1]
                d = dx * ey - dy * ex
                if abs(d) < 1e-12:
                    continue
                t = ((a[0] - corner[0]) * ey - (a[1] - corner[1]) * ex) / d
                u = ((a[0] - corner[0]) * dy - (a[1] - corner[1]) * dx) / d
                if t > 1e-9 and -1e-9 <= u <= 1 + 1e-9 and (hit is None or t < hit[0] - 1e-9):
                    hit = (t, k, u, (a[0] + ex * u, a[1] + ey * u))
            if hit is None:
                continue
            _, k, u, spot = hit
            left[0] -= 1
            # Two loops: from the corner on to the place it hits, and from there back to the corner.
            one, two, at = [corner], [spot], (n + 1) % count
            while at != (k + 1) % count:
                one.append(points[at])
                at = (at + 1) % count
            one.append(spot)
            while at != n:
                two.append(points[at])
                at = (at + 1) % count
            two.append(corner)
            try:
                parts = [q for half in (one, two) for q in _cut(_corners(half), left, deep + 1)]
            except ValueError:
                continue
            if len(parts) < len(pieces):
                pieces = parts
    return pieces


def _corners(points):
    """The corners alone: no point twice, none on a straight line."""
    points = [p for n, p in enumerate(points) if math.dist(p, points[n - 1]) > NEAR]
    size = max(abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(points, points[1:] + points[:1]))) / 2, NEAR)
    n = 0
    while n < len(points) and len(points) > 3:
        if abs(_cross(points[n - 1], points[n], points[(n + 1) % len(points)])) < 1e-9 * size:
            points.pop(n)
            n = 0
        else:
            n += 1
    if len(points) < 3 or size <= NEAR:
        raise ValueError('多边形的点连成了一条线，没有面积')
    return points


def _pieces(points):
    """A polygon with counter-clockwise corners cut from corner to corner into triangles, as few controls as that takes."""
    count = len(points)
    size = max(abs(sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(points, points[1:] + points[:1]))) / 2, NEAR)
    edges = [(points[n], points[(n + 1) % count]) for n in range(count)]
    whole = _rectangle(points)
    if whole:
        return [whole]

    def inside(i, j):
        """Whether a cut from corner i to corner j stays inside."""
        if j - i == 1 or (i, j) == (0, count - 1):
            return True
        p, q = points[i], points[j]
        before, after = points[i - 1], points[(i + 1) % count]
        if _cross(before, p, after) >= 0:
            if not (_cross(p, q, before) > 0 and _cross(p, q, after) < 0):
                return False
        elif _cross(p, q, after) >= 0 and _cross(p, q, before) <= 0:
            return False
        for r, s in edges:
            if _meet(p, q, r, s):
                return False
        return not any(k not in (i, j) and abs(_cross(p, q, points[k])) < 1e-9 * size and
                       min(p[0], q[0]) - NEAR <= points[k][0] <= max(p[0], q[0]) + NEAR and
                       min(p[1], q[1]) - NEAR <= points[k][1] <= max(p[1], q[1]) + NEAR for k in range(count))

    # The cheapest way to cut it into triangles, counting the controls each triangle takes.
    allowed = {(i, j) for i in range(count) for j in range(i + 1, count) if inside(i, j)}
    best: dict[tuple[int, int], tuple[float, int | None]] = {(i, i + 1): (0, None) for i in range(count - 1)}
    made: dict[tuple[int, int, int], list] = {}
    for span in range(2, count):
        for i in range(count - span):
            j = i + span
            if (i, j) not in allowed:
                continue
            choice = (math.inf, None)
            for k in range(i + 1, j):
                if (i, k) in best and (k, j) in best and _cross(points[i], points[k], points[j]) > 1e-12 * size:
                    rest = best[i, k][0] + best[k, j][0]
                    if rest + 1 >= choice[0]:
                        continue
                    pieces = made.setdefault((i, k, j), _triangle(points[i], points[k], points[j]))
                    # Of two ways with as many controls the one without slivers.
                    thin = min(min(p[3], p[4]) for p in pieces)
                    cost = rest + len(pieces) + 1e-3 / (1 + thin)
                    if cost < choice[0]:
                        choice = (cost, k)
            if choice[1] is not None:
                best[i, j] = choice
    if (0, count - 1) not in best:
        raise ValueError('多边形拆不开：请检查点的顺序，边不能互相接触')
    pieces, todo = [], [(0, count - 1)]
    corners = []
    while todo:
        i, j = todo.pop()
        k = best[i, j][1]
        if k is not None:
            corners.append((i, k, j))
            todo += [(i, k), (k, j)]
    # Two triangles that make a rectangle together are one control.
    while corners:
        one = corners.pop()
        for two in corners:
            shared = set(one) & set(two)
            quad = [points[n] for n in sorted(set(one) | set(two))]
            if len(shared) == 2 and len(quad) == 4 and _rectangle(quad):
                corners.remove(two)
                pieces.append(_rectangle(quad))
                break
        else:
            pieces += made[one]
    return pieces

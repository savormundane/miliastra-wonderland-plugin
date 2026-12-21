"""Find and separate coplanar whitebox faces, the cause of flickering (z-fighting) in the game.

Two parts flicker when faces pointing the same way lie in the same plane and overlap: a trim flush with
the panel it sits on, a cap flush with its base, two flat water discs at one height. The fix moves the
later part's face out by a few millimetres, so it wins the depth test everywhere and nothing visible
changes. Only whitebox boxes and the caps of cylinders and cones are checked; other models have meshes
the plugin does not know.
"""
import math
import struct

BOX, CYLINDER, CONE = 10009001, 10009008, 10009009
PLANE_TOLERANCE = 0.004      # metres between planes still treated as one plane
MIN_OVERLAP = 0.0004         # square metres of shared face before it can flicker visibly
PUSH = 0.006                 # metres a face is moved out


def _rotate(p, rotation):
    x, y, z = p
    rx, ry, rz = (math.radians(v) for v in rotation)
    x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    return x, y, z


def _f32(value):
    return struct.unpack('<f', struct.pack('<f', float(value)))[0]


def _faces(part):
    """(axis, sign, normal, polygon) for each checked face of a part, in world coordinates."""
    template, scale, rot, pos = part['template_id'], part['scale'], part['rotation_deg'], part['position_m']

    def world(local):
        p = _rotate(tuple(local[i] * scale[i] for i in range(3)), rot)
        return tuple(p[i] + pos[i] for i in range(3))

    faces = []
    if template == BOX:
        for axis in range(3):
            u, v = [a for a in range(3) if a != axis]
            for sign in (1, -1):
                corners = []
                for cu, cv in ((-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)):
                    local = [0.0, 0.0, 0.0]
                    local[axis], local[u], local[v] = 0.5 * sign, cu, cv
                    corners.append(world(local))
                normal = [0.0, 0.0, 0.0]
                normal[axis] = sign
                faces.append((axis, sign, _rotate(normal, rot), corners))
    elif template in (CYLINDER, CONE):
        for sign in ((1, -1) if template == CYLINDER else (-1,)):
            ring = [world((math.sin(i * math.pi / 12) * 0.5, 0.5 * sign, math.cos(i * math.pi / 12) * 0.5))
                    for i in range(24)]
            faces.append((1, sign, _rotate((0, sign, 0), rot), ring))
    return faces


def _basis(normal):
    a = (1.0, 0.0, 0.0) if abs(normal[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = (normal[1] * a[2] - normal[2] * a[1], normal[2] * a[0] - normal[0] * a[2], normal[0] * a[1] - normal[1] * a[0])
    n = math.sqrt(sum(c * c for c in u))
    u = tuple(c / n for c in u)
    v = (normal[1] * u[2] - normal[2] * u[1], normal[2] * u[0] - normal[0] * u[2], normal[0] * u[1] - normal[1] * u[0])
    return u, v


def _area(poly):
    return abs(sum(poly[i][0] * poly[i - 1][1] - poly[i - 1][0] * poly[i][1] for i in range(len(poly)))) / 2


def _ccw(poly):
    signed = sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly)))
    return poly if signed > 0 else poly[::-1]


def _clip(subject, clipper):
    """Intersection of two convex polygons (Sutherland-Hodgman)."""
    out = subject
    clipper = _ccw(clipper)
    for i in range(len(clipper)):
        a, b = clipper[i - 1], clipper[i]
        inside = lambda p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= -1e-12
        points, out = out, []
        for j in range(len(points)):
            p, q = points[j - 1], points[j]
            if inside(q):
                if not inside(p):
                    out.append(_cross(p, q, a, b))
                out.append(q)
            elif inside(p):
                out.append(_cross(p, q, a, b))
        if not out:
            return []
    return out


def _cross(p, q, a, b):
    d1 = (q[0] - p[0], q[1] - p[1])
    d2 = (b[0] - a[0], b[1] - a[1])
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-15:
        return q
    t = ((a[0] - p[0]) * d2[1] - (a[1] - p[1]) * d2[0]) / den
    return (p[0] + t * d1[0], p[1] + t * d1[1])


def _bounds(faces):
    pts = [p for _, _, _, poly in faces for p in poly]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def find(parts):
    """Pairs (earlier index, later index, later face axis, later face sign, overlap m2) that would flicker."""
    faces = [_faces(p) for p in parts]
    boxes = [_bounds(f) if f else None for f in faces]
    found = []
    # Sweep along x so only parts whose x ranges meet are compared.
    order = sorted((k for k in range(len(parts)) if faces[k]), key=lambda k: boxes[k][0][0])
    candidates = []
    active = []
    for k in order:
        lo_k = boxes[k][0][0]
        active = [a for a in active if boxes[a][1][0] + PLANE_TOLERANCE >= lo_k]
        candidates += [(min(a, k), max(a, k)) for a in active]
        active.append(k)
    for i, j in sorted(candidates, key=lambda pair: (pair[1], pair[0])):
        if True:
            (lo_i, hi_i), (lo_j, hi_j) = boxes[i], boxes[j]
            if any(lo_i[k] > hi_j[k] + PLANE_TOLERANCE or lo_j[k] > hi_i[k] + PLANE_TOLERANCE for k in range(3)):
                continue
            for axis, sign, normal, poly_j in faces[j]:
                for _, _, normal_i, poly_i in faces[i]:
                    if sum(normal[k] * normal_i[k] for k in range(3)) < 0.9999:
                        continue
                    offset = sum((poly_i[0][k] - poly_j[0][k]) * normal[k] for k in range(3))
                    if abs(offset) > PLANE_TOLERANCE:
                        continue
                    u, v = _basis(normal)
                    flat = lambda poly: _ccw([(sum(p[k] * u[k] for k in range(3)), sum(p[k] * v[k] for k in range(3)))
                                               for p in poly])
                    shared = _clip(flat(poly_j), flat(poly_i))
                    overlap = _area(shared) if len(shared) >= 3 else 0.0
                    if overlap >= MIN_OVERLAP:
                        found.append((i, j, axis, sign, round(overlap, 4)))
    return found


def separate(parts, passes=3):
    """Return (new parts, findings) with each flickering face of the later part moved out by PUSH."""
    parts = [dict(p, scale=list(p['scale']), position_m=list(p['position_m'])) for p in parts]
    fixed = []
    for _ in range(passes):
        pairs = find(parts)
        if not pairs:
            break
        done = set()
        for i, j, axis, sign, overlap in pairs:
            if (j, axis, sign) in done:
                continue
            done.add((j, axis, sign))
            part = parts[j]
            part['scale'][axis] += PUSH
            local = [0.0, 0.0, 0.0]
            local[axis] = sign * PUSH / 2
            shift = _rotate(local, part['rotation_deg'])
            part['position_m'] = [_f32(part['position_m'][k] + shift[k]) for k in range(3)]
            part['scale'] = [_f32(v) for v in part['scale']]
            fixed.append({'part': j, 'under': i, 'overlap_m2': overlap})
    return parts, fixed

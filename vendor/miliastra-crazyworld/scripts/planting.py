"""Planting checks for the evaluated grounding pass. Units are Blender metres."""
import math
import re
from collections import Counter

# Local radius, centre Z, allowed Z relief. Conservative interior patches only,
# measured on native previews. Outside a patch requires a look, not rejection.
BEDS = {
    20001041: (3.30, 2.506, .03), 20001038: (2.70, 3.000, .03),
    20001039: (1.10, 3.000, .03), 20001040: (3.00, 3.169, .03),
    20001204: (2.50, 1.912, .45), 20001209: (2.00, 2.112, .45),
    20002385: (1.80, 1.611, .45), 20002618: (2.30, 6.605, .45),
    20002822: (1.25, .348, .02), 20002821: (.55, 2.197, .02),
    20002002: (.34, .824, .10), 20003382: (.52, 2.056, .02),
}
_ROOTED = re.compile(r"乔木|竹子|灌木|花丛|草丛|菌丛|花卉|花朵|荆棘|_Tree_|_Grass_", re.I)
# The library's 植被 category also includes empty containers and frames.
_FOLIAGE = re.compile(r"藤蔓(?!架)|攀缘植物|荷[花叶]|莲[花叶]|睡莲|水草|盆栽(?!架)|盆景|树枝|树木枝杈|_Lvy_", re.I)
_ROAD = re.compile(r"道路|路面|铺路|铺面|石质平台|石阶|台阶|楼梯|步道|桥面|栈道|街面|地砖|路缘|road|walkway|paving|stair", re.I)


PLANTERS = {20002822, 20002821, 20002002, 20003382}
_ROOT_PREFIXES = ("Rooted·", "地栽·")
_FOLIAGE_PREFIXES = ("Foliage·", "植被·")


def is_rooted(name, catalog_name):
    # Only one part of a voxel plant carries its ground contact.
    if name.startswith(_FOLIAGE_PREFIXES):
        return False
    return name.startswith(_ROOT_PREFIXES) or bool(_ROOTED.search(catalog_name or name))


def is_vegetation(name, catalog_name):
    return (name.startswith(_FOLIAGE_PREFIXES) or is_rooted(name, catalog_name)
            or bool(_FOLIAGE.search(catalog_name or name)))


def surface_issue(pid, description, local_point):
    if pid not in BEDS:
        if _ROAD.search(description):
            return "paving"
        return "rock" if re.search(r"山石|岩石|石堆|裸石|boulder|rock", description, re.I) else "unverified_surface"
    if local_point is None:
        return "missing_transform"
    x, y, z = local_point
    radius, centre_z, relief = BEDS[pid]
    if math.hypot(x, y) > radius or abs(z - centre_z) > relief:
        return "outside_patch"
    return None


def check_planting(vertices, triangles, boxes, names, meta, catalog, mesh, inverse, limit):
    """Exclude ground plants and marked subparts so low foliage cannot mask the ground."""
    from mathutils.bvhtree import BVHTree
    from mathutils import Vector

    def info(key):
        pid, label = meta.get(key, (None, ""))
        return int(pid or 0), label or names.get(key, str(key))

    plants = {}
    foliage = set()
    for key in boxes.keys() | meta.keys():
        pid, name = info(key)
        if is_rooted(name, catalog.get(pid)):
            plants[key] = (pid, name)
            foliage.add(key)
        elif name.startswith(_FOLIAGE_PREFIXES):
            foliage.add(key)

    bvh = None
    down = Vector((0, 0, -1))
    if plants:
        points, faces, owners = mesh
        surfaces, keys = [], []
        for face, owner in zip(faces, owners):
            if owner not in foliage:
                surfaces.append(face)
                keys.append(owner)
        if surfaces:
            bvh = BVHTree.FromPolygons(points, surfaces, all_triangles=True)

    def support(point):
        # Begin above buried roots so paving over a lawn wins.
        if bvh is not None:
            hit, normal, index, _ = bvh.ray_cast(point - down * .85, down, 2.0)
            if hit is not None:
                return keys[index], hit, normal
        return None, None, None

    # Downward samples miss the inner wall of a raised rim. Test actual
    # triangles near the root against every nearby planter, even the next one.
    planters = [k for k in boxes if info(k)[0] in PLANTERS and k in inverse]
    rims = {}

    def rim_contacts(key, z):
        ax, bx, ay, by = boxes[key][:4]
        root_tree = None
        for owner in planters:
            x0, x1, y0, y1, z0, z1 = boxes[owner]
            if bx < x0 or ax > x1 or by < y0 or ay > y1 or z > z1 or z + .35 < z0:
                continue
            if owner not in rims:
                local = [inverse[owner] @ p for p in vertices[owner]]
                _, soil, _ = BEDS[info(owner)[0]]
                # Keep raised faces and sides crossing the soil plane. Do not
                # treat ordinary burial in the flat planting surface as a hit.
                rim = [f for f in triangles[owner] if max(local[i].z for i in f) > soil + .012]
                rims[owner] = BVHTree.FromPolygons(vertices[owner], rim, all_triangles=True) if rim else None
            if rims[owner] is None:
                continue
            if root_tree is None:
                low = [f for f in triangles[key] if min(vertices[key][i].z for i in f) <= z + .35]
                if not low:
                    return
                root_tree = BVHTree.FromPolygons(vertices[key], low, all_triangles=True)
            hits = root_tree.overlap(rims[owner])
            if hits:
                yield owner, len(hits)

    rows, pairs = [], Counter()
    for key in sorted(plants, key=str):
        pid, label = plants[key]
        base = {"key": key, "name": label, "prefab_id": pid}
        if key not in boxes:
            rows.append(dict(base, issue="missing_mesh"))
            continue
        z = boxes[key][4]
        feet = [p for p in vertices[key] if p.z <= z + .05]
        centre = sum(feet[1:], feet[0].copy()) / len(feet)
        centre.z = z
        # Include extremes of the real low vertices, not the canopy bounds.
        samples = [centre] + [max(feet, key=lambda p: sign*p[i])
                              for i in (0, 1) for sign in (-1, 1)]
        seen = set()
        for point in samples:
            owner, hit, normal = support(point)
            bed_id, name = info(owner) if owner is not None else (None, "")
            if owner is None:
                issue = "no_surface"
            else:
                local = inverse[owner] @ hit if owner in inverse else None
                issue = surface_issue(bed_id, catalog.get(bed_id, "") + " " + name, local)
                if not issue and (normal.z < .70 or not -.30 <= point.z - hit.z <= .08):
                    issue = "check_slope_or_gap"
            if (owner, issue) in seen:
                continue
            seen.add((owner, issue))
            if issue:
                rows.append(dict(base, issue=issue, support_key=owner, support_name=name,
                                 support_prefab_id=bed_id, sample_xyz=[round(v, 3) for v in point],
                                 gap_m=round(point.z-hit.z, 3) if hit is not None else None))
        for owner, count in rim_contacts(key, z):
            bed_id, name = info(owner)
            rows.append(dict(base, issue="rim_intersection", support_key=owner,
                             support_name=name, support_prefab_id=bed_id, triangle_pairs=count))
            seen.add((owner, "rim_intersection"))
        if all(not issue for _, issue in seen):
            for owner, _ in seen:
                pairs[f"{pid}/{info(owner)[0]}"] += 1
    return {
        "planting_count": len(plants),
        "planting_review_count": len({r["key"] for r in rows}),
        "planting_pairs": dict(pairs),
        "planting_candidate_count": len(rows),
        "planting_candidates": rows[:limit],
    }

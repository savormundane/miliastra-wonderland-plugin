"""Measure the dressed corridor and joins from a saved Blender scene."""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector, geometry
from mathutils.bvhtree import BVHTree

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import BEND_END, END, REQUIRED_WIDTH, ROAD_TOP, STRAIGHT, route
from audit_scene import extract_evaluated_meshes


def projected_hull(vertices):
    points = [v.xy for v in vertices]
    return [points[i] for i in geometry.convex_hull_2d(points)]


def cross_section(hull, center, normal):
    """Intersect an obstacle envelope with the station's transverse line."""
    tangent = Vector((-normal.y, normal.x))
    points = [((v - center).dot(tangent), (v - center).dot(normal)) for v in hull]
    hits = []
    for (a, u), (b, v) in zip(points, points[1:] + points[:1]):
        if a == 0:
            hits.append(u)
        if a * b < 0:
            hits.append(u + (v - u) * a / (a - b))
    return (min(hits), max(hits)) if hits else None


def measure(scene):
    if any(obj.get("miliastra_geometry_kind") == "bbox_proxy" for obj in scene.objects):
        raise SystemExit("Road check requires the evaluated official meshes.")
    vertices, faces, names = extract_evaluated_meshes(scene)
    slabs = [BVHTree.FromPolygons(vertices[k], faces[k], all_triangles=True)
             for k, name in names.items() if name.startswith("road_course_")]
    obstacles = [projected_hull(vertices[k]) for k, name in names.items()
                 if name.startswith(("rail_", "bush_", "rock_", "tree_", "lantern_"))]

    def road_z(point):
        start = (point.x, point.y, ROAD_TOP + 0.10)
        hits = [slab.ray_cast(start, (0, 0, -1), 0.16)[0] for slab in slabs]
        return max((hit.z for hit in hits if hit is not None), default=None)

    def supported_half_width(center, normal, limit):
        # Test from the center out so another slab across a gap cannot count.
        count = math.ceil(limit / 0.025)
        for i in range(1, count + 1):
            if road_z(center + normal * (limit * i / count)) is None:
                return limit * (i - 1) / count
        return limit

    stations = sorted({STRAIGHT, BEND_END, *(i / 10 for i in range(1, math.ceil(END * 10)))})
    sections, heights = {}, []
    for s in stations:
        center = Vector(route(s))
        normal = Vector(route(s, 1.0)) - center
        # A projected hull conservatively treats everything inside it as occupied.
        lo, hi = -3.30, 3.30
        for hull in obstacles:
            interval = cross_section(hull, center, normal)
            if interval is None:
                continue
            a, b = interval
            if a <= 0 <= b:
                lo = hi = 0.0
                break
            if b < 0:
                lo = max(lo, b)
            else:
                hi = min(hi, a)
        height = road_z(center)
        if height is None:
            raise SystemExit(f"Missing road under the centerline at station {s:.2f} m.")
        heights.append(height)
        left = supported_half_width(center, -normal, -lo)
        right = supported_half_width(center, normal, hi)
        sections[s] = left + right, 2 * min(left, right)

    pinch = min(stations, key=lambda s: sections[s][0])
    return {
        "stations": len(stations),
        "minimum_clear_width_m": round(sections[pinch][0], 3),
        "minimum_clear_width_station_m": round(pinch, 3),
        "minimum_centered_width_m": round(min(width[1] for width in sections.values()), 3),
        "straight_to_bend_width_m": round(sections[STRAIGHT][0], 3),
        "bend_to_exit_width_m": round(sections[BEND_END][0], 3),
        "centerline_top_z_m": [round(min(heights), 4), round(max(heights), 4)],
        "largest_sampled_center_step_m": round(max(abs(a - b) for a, b in zip(heights, heights[1:])), 4),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("first", "revised"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    result = measure(bpy.context.scene)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))
    if (result["minimum_centered_width_m"] >= REQUIRED_WIDTH) != (args.stage == "revised"):
        raise SystemExit(f"Unexpected result for the {REQUIRED_WIDTH:.2f} m centered corridor in {args.stage} fit.")

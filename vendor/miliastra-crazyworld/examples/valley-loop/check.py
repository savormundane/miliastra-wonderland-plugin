"""Check the saved valley-loop driving surfaces in headless Blender."""

import argparse
import json
import math
import sys
from bisect import bisect_left
from pathlib import Path
from typing import NamedTuple

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from audit_scene import extract_evaluated_meshes


STATION_SPACING = 0.10
WIDTH_SPACING = 0.20
GRADE_RUN = 0.50
MAX_GRADE = 0.25
MAX_CROSS_SLOPE = 0.12
MAX_STEP = 0.04
MAX_HEIGHT_ERROR = 0.18
MIN_BLOCKER_HEIGHT = 0.05
HEADROOM = 2.0


class Station(NamedTuple):
    distance: float
    center: Vector
    normal: Vector
    half_width: float


class RouteMeasurement(NamedTuple):
    report: dict
    stations: list
    heights: list
    length: float


def route_stations(route):
    points = [Vector(point[:3]) for point in route["points"]]
    widths = [point[3] for point in route["points"]]
    closed = route["closed"]
    end = len(points) if closed else len(points) - 1
    edges = [points[(i + 1) % len(points)].xy - points[i].xy for i in range(end)]
    if len(edges) < (3 if closed else 1) or min(widths) <= 0 or any(edge.length == 0 for edge in edges):
        raise ValueError("Route stations must have positive widths and distinct consecutive XY coordinates.")
    tangents = [edge.normalized() for edge in edges]
    if closed:
        point_tangents = [(tangents[i - 1] + t).normalized() for i, t in enumerate(tangents)]
    else:
        point_tangents = [tangents[0], *((a + b).normalized() for a, b in zip(tangents, tangents[1:])), tangents[-1]]

    stations = []
    distance = 0.0
    for i, edge in enumerate(edges):
        next_i = (i + 1) % len(points)
        length = edge.length
        count = math.ceil(length / STATION_SPACING)
        for sample in range(count):
            fraction = sample / count
            tangent = point_tangents[i].lerp(point_tangents[next_i], fraction).normalized()
            normal = Vector((-tangent.y, tangent.x))
            width = widths[i] + (widths[next_i] - widths[i]) * fraction
            stations.append(Station(distance + length * fraction, points[i].lerp(points[next_i], fraction), normal, width))
        distance += length
    if not closed:
        tangent = tangents[-1]
        stations.append(Station(distance, points[-1], Vector((-tangent.y, tangent.x)), widths[-1]))
    return stations, distance


def mesh_tree(names, world_meshes):
    vertices, faces = [], []
    for name in names:
        mesh_vertices, mesh_faces = world_meshes[name]
        if not mesh_faces:
            raise ValueError(f"{name} has no evaluated triangles.")
        start = len(vertices)
        vertices.extend(mesh_vertices)
        faces.extend((start + a, start + b, start + c) for a, b, c in mesh_faces)
    return BVHTree.FromPolygons(vertices, faces, all_triangles=True)


def surface_height(surfaces, xy, expected_z):
    origin = (xy.x, xy.y, expected_z + 0.5)
    hit, normal, _, _ = surfaces.ray_cast(origin, (0, 0, -1), 1.0)
    return hit.z if hit is not None and normal.z > 0.5 else None


def blocked_section(blockers, points, heights):
    if any(blockers.ray_cast((point.x, point.y, z + HEADROOM), (0, 0, -1), HEADROOM - MIN_BLOCKER_HEIGHT)[0]
           is not None for point, z in zip(points, heights)):
        return True
    # Across-width rays also catch thin rails between two downward probes.
    mid = len(points) // 2
    for lift in (0.10, 0.65, 1.20, 1.80):
        for a, b in ((0, mid), (mid, -1)):
            origin = Vector((*points[a], heights[a] + lift))
            end = Vector((*points[b], heights[b] + lift))
            offset = end - origin
            if blockers.ray_cast(origin, offset.normalized(), offset.length)[0] is not None:
                return True
    return False


def sample_step(before, after):
    return max((abs(a - b) for a, b in zip(before, after) if a is not None and b is not None), default=0.0)


def measure_route(route, surfaces, blockers, bridgeheads=None):
    stations, length = route_stations(route)
    span = math.ceil(max(station.half_width for station in stations) / WIDTH_SPACING)
    sections, widths, cross_slopes = [], [], []
    findings = {}
    max_height_error = 0.0
    for station in stations:
        center, normal, half_width = station.center, station.normal, station.half_width
        step = half_width / span
        points = [center.xy + normal * (offset * step) for offset in range(-span, span + 1)]
        heights = [surface_height(surfaces, point, center.z) for point in points]
        sections.append(heights)

        if any(z is None for z in heights):
            findings.setdefault("missing_surface_station_m", round(station.distance, 3))
        available = 0
        if heights[span] is not None:
            for i in range(1, span + 1):
                if heights[span - i] is None or heights[span + i] is None:
                    break
                available = i
            max_height_error = max(max_height_error, abs(heights[span] - center.z))
        widths.append(2 * available * step)

        if available == span and blocked_section(blockers, points, heights):
            findings.setdefault("blocked_station_m", round(station.distance, 3))
        cross_slopes.append(max((abs(a - b) / step for a, b in zip(heights, heights[1:])
                                 if a is not None and b is not None), default=0.0))

    slope_index = max(range(len(cross_slopes)), key=cross_slopes.__getitem__)
    width_index = min(range(len(widths)), key=widths.__getitem__)
    max_cross_slope = cross_slopes[slope_index]
    if max_height_error > MAX_HEIGHT_ERROR:
        findings["center_height_error_m"] = round(max_height_error, 3)
    if max_cross_slope > MAX_CROSS_SLOPE:
        findings["cross_slope_pct"] = round(100 * max_cross_slope, 2)

    centers = [row[span] for row in sections]
    good_centers = [height for height in centers if height is not None]
    distances = [station.distance for station in stations]
    rows = sections
    if route["closed"]:
        distances += [distance + length for distance in distances]
        rows = sections + sections
    max_grade = max_step = 0.0
    grade_distance = step_distance = 0.0
    closing_step = None
    for i, distance in enumerate(distances[:len(stations)]):
        if i + 1 < len(rows):
            step = sample_step(rows[i], rows[i + 1])
            if step > max_step:
                max_step, step_distance = step, distance
            if route["closed"] and i == len(stations) - 1:
                closing_step = round(step, 3)
        j = bisect_left(distances, distance + GRADE_RUN, lo=i + 1)
        if j < len(rows) and centers[i] is not None and rows[j][span] is not None:
            grade = abs(rows[j][span] - centers[i]) / (distances[j] - distance)
            if grade > max_grade:
                max_grade, grade_distance = grade, distance
    if max_step > MAX_STEP:
        findings["longitudinal_sample_step_m"] = round(max_step, 3)
    if max_grade > MAX_GRADE:
        findings["center_grade_pct"] = round(100 * max_grade, 2)

    report = {
        "length_m": round(length, 2),
        "stations": len(stations),
        "minimum_design_width_m": round(2 * min(station.half_width for station in stations), 3),
        "minimum_supported_design_width_m": round(widths[width_index], 3),
        "center_elevation_range_m": [round(min(good_centers), 3), round(max(good_centers), 3)] if good_centers else None,
        "max_center_grade_pct": round(100 * max_grade, 2),
        "max_cross_slope_pct": round(100 * max_cross_slope, 2),
        "max_sample_step_m": round(max_step, 3),
        "loop_closing_step_m": closing_step,
        "extreme_stations_m": {
            "minimum_supported_width": round(stations[width_index].distance, 3),
            "maximum_center_grade": round(grade_distance, 3),
            "maximum_cross_slope": round(stations[slope_index].distance, 3),
            "maximum_sample_step": round(step_distance, 3),
        },
        "findings": findings,
    }
    if bridgeheads:
        report["bridgeheads"] = {}
        for name, point in bridgeheads.items():
            i = closest_station(stations, Vector(point))
            step_before = sample_step(sections[i - 1], sections[i])
            step_after = sample_step(sections[i], sections[(i + 1) % len(sections)])
            report["bridgeheads"][name] = {
                "station_m": round(stations[i].distance, 3),
                "supported_design_width_m": round(widths[i], 3),
                "center_elevation_m": round(centers[i], 3) if centers[i] is not None else None,
                "cross_slope_pct": round(100 * cross_slopes[i], 2),
                "adjacent_sample_step_m": round(max(step_before, step_after), 3),
            }
    return RouteMeasurement(report, stations, centers, length)


def closest_station(stations, point):
    return min(range(len(stations)), key=lambda i: (stations[i].center.xy - point).length_squared)


def measure_joins(loop, ascent):
    _, loop_stations, loop_heights, loop_length = loop
    _, branch_stations, branch_heights, _ = ascent
    joins = []
    join_distances = []
    for i in (0, -1):
        center = branch_stations[i].center.xy
        j = closest_station(loop_stations, center)
        gap = (loop_stations[j].center.xy - center).length
        step = abs(branch_heights[i] - loop_heights[j]) if None not in (loop_heights[j], branch_heights[i]) else None
        join_distances.append(loop_stations[j].distance)
        joins.append({
            "loop_station_m": round(loop_stations[j].distance, 3),
            "nearest_loop_sample_distance_m": round(gap, 3),
            "height_difference_m": round(step, 3) if step is not None else None,
            "passes": gap <= STATION_SPACING * 0.75 and step is not None and step <= MAX_STEP,
        })
    separation = abs(join_distances[0] - join_distances[1])
    return joins, min(separation, loop_length - separation)


def measure(scene):
    if any(obj.get("miliastra_geometry_kind") == "bbox_proxy" for obj in scene.objects):
        raise ValueError("Valley loop requires the evaluated official meshes.")
    spec = json.loads(scene["valley_qa"])
    vertices, faces, names = extract_evaluated_meshes(scene)
    world_meshes = {name: (vertices[k], faces[k]) for k, name in names.items()}
    missing = (set(spec["surfaces"]) | set(spec["blockers"])) - world_meshes.keys()
    if missing:
        raise ValueError(f"Missing evaluated geometry for {', '.join(sorted(missing))}.")
    surfaces = mesh_tree(spec["surfaces"], world_meshes)
    # A different course can cross above this one and occupy the same headroom.
    blockers = mesh_tree(spec["blockers"] + spec["surfaces"], world_meshes)
    routes = spec["routes"]
    if not routes["loop"]["closed"] or routes["ascent"]["closed"]:
        raise ValueError("Expected a closed loop and an open ascent.")

    loop = measure_route(routes["loop"], surfaces, blockers, spec.get("bridgeheads"))
    ascent = measure_route(routes["ascent"], surfaces, blockers)
    joins, separation = measure_joins(loop, ascent)
    return {
        "passes": not (loop.report["findings"] or ascent.report["findings"])
        and separation >= STATION_SPACING and all(join["passes"] for join in joins),
        "sample_spacing_m": {"longitudinal_max": STATION_SPACING, "transverse_max": WIDTH_SPACING},
        "minimum_grade_run_m": GRADE_RUN,
        "limits": {"center_grade_pct": 100 * MAX_GRADE, "cross_slope_pct": 100 * MAX_CROSS_SLOPE,
                   "sample_step_m": MAX_STEP, "center_height_error_m": MAX_HEIGHT_ERROR},
        "tested_blocker_height_m": [MIN_BLOCKER_HEIGHT, HEADROOM],
        "tested_blocker_meshes": len(spec["blockers"]),
        "tested_surface_meshes": len(spec["surfaces"]),
        "loop": loop.report,
        "ascent": ascent.report,
        "ascent_joins": joins,
        "join_separation_along_loop_m": round(separation, 3),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    report = measure(bpy.context.scene)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    if not report["passes"]:
        raise ValueError(f"Valley loop geometry failed checks. See {args.out}.")

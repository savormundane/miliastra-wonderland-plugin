"""Build an original relay room with measured Miliastra display meshes."""

import argparse
import json
import sys
from math import cos, radians, sin
from pathlib import Path

import bpy
from mathutils.bvhtree import BVHTree

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from audit_scene import extract_evaluated_meshes
from scene_builder import MiliastraSceneBuilder, build_and_save


SLAB = 20001307
GUARD = 20001313
POST = 20001317
END_WALL = 20001337
LOW_WALL = 20001338
WALL = 20001340
STAIR = 20002151
DOOR = 20003086
RELAY = 10005024
LAMP = 20001172

DECK_Z = 1.30
PORCH_EDGE, SILL_JOIN, ARRIVAL_END = -1.85, 0.20, 2.22
INK = (0.11, 0.21, 0.23)
GOLD = (0.68, 0.43, 0.20)
DEEP_TEAL = (0.08, 0.30, 0.31)


def fit_rect(b, group, name, pid, x0, x1, y0, y1, z0, z1, *, yaw=0, **appearance):
    """Center the measured footprint in XY and anchor its bottom in Z."""
    lo, hi = (b.bounds.info(pid)[side] for side in ("lo", "hi"))
    w, d = (y1 - y0, x1 - x0) if yaw % 180 == 90 else (x1 - x0, y1 - y0)
    dx = (lo[0] + hi[0]) / 2 * w / (hi[0] - lo[0])
    dy = (lo[1] + hi[1]) / 2 * d / (hi[1] - lo[1])
    c, s = cos(radians(yaw)), sin(radians(yaw))
    x = (x0 + x1) / 2 - c * dx - s * dy
    y = (y0 + y1) / 2 + s * dx - c * dy
    return b.fit(group, name, pid, x, y, z0, w=w, d=d, h=z1 - z0, yaw=yaw,
                 climbable=False, **appearance)


def build_floors(b):
    for i, (y0, y1) in enumerate([(-5.85, -1.23), (-1.23, 3.39), (3.39, 8.01)]):
        for side, (x0, x1) in enumerate([(-5.02, 0), (0, 5.02)]):
            fit_rect(b, "floor", f"floor_base_{i}_{side}", SLAB, x0, x1, y0, y1, -0.4, 0)
    fit_rect(b, "stairs", "stair_approach", STAIR, -1.72, 1.72, PORCH_EDGE - 2.65, PORCH_EDGE,
             0, DECK_Z, yaw=180)
    fit_rect(b, "floor", "floor_porch", SLAB, -2.43, 2.43, PORCH_EDGE, SILL_JOIN, 0.90, DECK_Z)
    for side, (x0, x1) in enumerate([(-4.66, 0), (0, 4.66)]):
        fit_rect(b, "floor", f"floor_arrival_{side}", SLAB, x0, x1, SILL_JOIN, ARRIVAL_END,
                 0.90, DECK_Z)
    fit_rect(b, "floor", "floor_gallery", SLAB, -4.66, 1.55, ARRIVAL_END, 7.69, 0.90, DECK_Z)
    fit_rect(b, "stairs", "stair_lower_bay", STAIR, 1.55, 4.66, ARRIVAL_END, ARRIVAL_END + 2.65,
             0, DECK_Z)
    for n, x, y in [("west", -2.08, -1.48), ("east", 2.08, -1.48),
                    ("landing_west", -3.0, 1.1), ("landing_east", 3.0, 1.1),
                    ("gallery", -1.55, 4.92)]:
        b.fit("supports", f"pier_{n}", POST, x, y, 0, w=0.44, d=0.44, h=0.90, climbable=False)
    fit_rect(b, "supports", "wall_sill_bearing", LOW_WALL, -2.43, 2.43, -0.22, 0.22, 0, 0.90)
    for n, x0 in [("west", -4.66), ("east", 1.13)]:
        fit_rect(b, "supports", f"wall_gallery_bearing_{n}", LOW_WALL, x0, x0 + 0.42,
                 ARRIVAL_END, 7.69, 0, 0.90, yaw=90)
    for i, (y0, y1) in enumerate([(ARRIVAL_END, 4.80), (4.80, 7.69)]):
        fit_rect(b, "guards", f"railing_gallery_{i}", GUARD, 1.03, 1.53, y0, y1,
                 DECK_Z, DECK_Z + 1, yaw=90)
    # The stair drops between the gallery guard and the east wall.
    for x0 in [-2.37, 2.28]:
        b.box("trim", f"threshold_inlay_{x0}", x0, x0 + 0.09, PORCH_EDGE + 0.12, -0.36,
              DECK_Z, DECK_Z + 0.012, GOLD, collision=False, climbable=False)


def build_shell(b):
    fit_rect(b, "door", "door_stone_arch", DOOR, -2.40, 2.40, -0.325, 0.325,
             DECK_Z, 5.90)
    for name, (x0, x1) in [("west", (-5.02, -2.33)), ("east", (2.33, 5.02))]:
        fit_rect(b, "walls", f"wall_front_{name}", END_WALL, x0, x1, -0.29, 0.36, 0, 6.34)
    b.box("beam", "lintel_bearing_cap", -2.58, 2.58, -0.36, 0.37, 5.86, 6.34,
          INK, climbable=False)
    for name, (x0, x1) in [("west", (-5.02, -4.61)), ("east_cutaway", (4.61, 5.02))]:
        for i, (y0, y1) in enumerate([(0.30, 4.00), (4.00, 7.77)]):
            fit_rect(b, "walls", f"wall_{name}_{i}", WALL, x0, x1, y0, y1,
                     0, 6.34, yaw=90)
    for i, (x0, x1) in enumerate([(-5.02, 0), (0, 5.02)]):
        fit_rect(b, "walls", f"wall_back_{i}", WALL, x0, x1, 7.72, 8.01, 0, 6.34)
    # The roof slabs sit over the perimeter walls and the cross of bearing beams.
    b.box("beam", "ceiling_beam_long", -0.23, 0.23, -0.17, 7.92, 6.03, 6.34,
          INK, climbable=False)
    for i, (x0, x1) in enumerate([(-4.80, -0.23), (0.23, 4.80)]):
        b.box("beam", f"ceiling_beam_cross_{i}", x0, x1, 3.63, 4.09, 6.03, 6.34,
              INK, climbable=False)
    for i, (x0, x1) in enumerate([(-5.01, 0), (0, 5.01)]):
        for j, (y0, y1) in enumerate([(-0.28, 3.86), (3.86, 8.00)]):
            fit_rect(b, "roof", f"ceiling_{i}_{j}", SLAB, x0, x1, y0, y1, 6.34, 6.74)


def furnish(b):
    b.cyl("focal", "relay_plinth_base", -1.46, 5.85, DECK_Z, 1.47, 2.62, INK, climbable=False)
    b.cyl("focal", "relay_plinth_rim", -1.46, 5.85, 1.47, 1.54, 2.39, GOLD, climbable=False)
    b.cyl("focal", "relay_plinth_top", -1.46, 5.85, 1.54, 1.64, 2.25, DEEP_TEAL, climbable=False)
    b.fit("focal", "hydro_relay", RELAY, -1.46, 5.85, 1.64, climbable=False)
    for i, x in enumerate((-3.5, 0.60)):
        fit_rect(b, "frame", f"pillar_rear_{i}", POST, x - 0.21, x + 0.21, 7.02, 7.52,
                 DECK_Z, 5.35)
        b.box("trim", f"instrument_panel_{i}", x - 0.12, x + 0.12, 6.97, 7.15, DECK_Z, 5.08,
              DEEP_TEAL, climbable=False)
    b.box("beam", "beam_rear", -3.66, 0.76, 7.02, 7.52, 5.35, 5.60, INK, climbable=False)
    for i, x in enumerate((-3.36, 0.46)):
        b.fit("lighting", f"lantern_relay_{i}", LAMP, x, 7.13, 5.35, anchor="top",
              sink=0.04, float_ok=True, collision=False, climbable=False)
    for i in range(4):
        y = 4.83 + i * 0.67
        b.box("trim", f"lower_bay_marker_{i}", 4.35, 4.48, y, y + 0.36, 0, 0.012,
              GOLD, collision=False, climbable=False)


def measure_connections():
    """Probe the evaluated triangles at the throat, deck joins, and bearings."""
    vertices, faces, names = extract_evaluated_meshes(bpy.context.scene)
    trees = {name: BVHTree.FromPolygons(vertices[k], faces[k], all_triangles=True)
             for k, name in names.items()}
    blockers = [tree for name, tree in trees.items() if name.startswith(("door_", "wall_", "lintel_"))]
    step = 0.01
    rows = []
    for j in range(1, 461):
        z = DECK_Z + j * step
        free = [not any(tree.ray_cast((i * step, -0.42, z), (0, 1, 0), 0.84)[0] is not None
                        for tree in blockers)
                for i in range(-140, 141)]
        lo, hi = 140, 140
        if free[140]:
            while lo > 0 and free[lo - 1]:
                lo -= 1
            while hi < 280 and free[hi + 1]:
                hi += 1
        rows.append((140 - lo, hi - 140))
    width = 2 * min(min(row) for row in rows[:220]) * step
    headroom = next((i for i, row in enumerate(rows) if min(row) < 80), len(rows)) * step
    if width < 1.6 or headroom < 2.2:
        raise ValueError(f"Door opening too small: {width:.2f} m wide at 2.20 m, {headroom:.2f} m high at 1.60 m")

    grades = {}
    joins = [
        ("stair_approach", "floor_porch", 0.0, PORCH_EDGE),
        ("floor_porch", "floor_arrival_1", 0.55, SILL_JOIN),
        ("floor_arrival_0", "floor_gallery", -0.55, ARRIVAL_END),
        ("floor_arrival_1", "stair_lower_bay", 3.10, ARRIVAL_END),
    ]
    for left, right, x, y in joins:
        heights = []
        for name, offset in [(left, -0.02), (right, 0.02)]:
            hits = [trees[name].ray_cast((x + dx, y + offset, 1.65), (0, 0, -1), 0.65)[0]
                    for dx in (-0.40, 0, 0.40)]
            if any(hit is None for hit in hits):
                raise ValueError(f"Missing walkable mesh near {name} at Y={y}")
            heights.extend(round(hit.z, 4) for hit in hits)
        if max(abs(z - DECK_Z) for z in heights) > 0.02:
            raise ValueError(f"Unexpected floor height near {left} / {right}: {heights}")
        grades[f"{left} / {right}"] = heights

    bearings = [
        ("wall_front_west", "lintel_bearing_cap", -2.46, 0.0, 5.86),
        ("wall_front_east", "lintel_bearing_cap", 2.46, 0.0, 5.86),
        ("wall_sill_bearing", "floor_porch", 0.60, 0.05, 0.90),
        ("pier_landing_west", "floor_arrival_0", -3.0, 1.1, 0.90),
        ("pier_landing_east", "floor_arrival_1", 3.0, 1.1, 0.90),
        ("wall_gallery_bearing_west", "floor_gallery", -4.45, 4.85, 0.90),
        ("wall_gallery_bearing_east", "floor_gallery", 1.34, 4.85, 0.90),
        ("pier_gallery", "floor_gallery", -1.55, 4.92, 0.90),
        ("floor_gallery", "instrument_panel_0", -3.50, 7.10, DECK_Z),
        ("floor_gallery", "instrument_panel_1", 0.60, 7.10, DECK_Z),
        ("pillar_rear_0", "beam_rear", -3.50, 7.27, 5.35),
        ("pillar_rear_1", "beam_rear", 0.60, 7.27, 5.35),
        ("wall_west_0", "ceiling_beam_cross_0", -4.73, 3.80, 6.03),
        ("wall_east_cutaway_0", "ceiling_beam_cross_1", 4.73, 3.80, 6.03),
        ("lintel_bearing_cap", "ceiling_beam_long", 0.10, 0.0, 6.03),
        ("wall_back_1", "ceiling_beam_long", 0.10, 7.85, 6.03),
        ("ceiling_beam_cross_0", "ceiling_0_0", -2.50, 3.78, 6.34),
        ("ceiling_beam_cross_1", "ceiling_1_0", 2.50, 3.78, 6.34),
        ("ceiling_beam_cross_0", "ceiling_0_1", -2.50, 3.94, 6.34),
        ("ceiling_beam_cross_1", "ceiling_1_1", 2.50, 3.94, 6.34),
    ]
    gaps = {}
    for lower, upper, x, y, z in bearings:
        top = trees[lower].ray_cast((x, y, z + 0.6), (0, 0, -1), 0.9)[0]
        bottom = trees[upper].ray_cast((x, y, z - 0.2), (0, 0, 1), 0.8)[0]
        if top is None or bottom is None or bottom.z - top.z > 0.02:
            raise ValueError(f"Missing bearing contact at {lower} / {upper}")
        gaps[f"{lower} / {upper}"] = round(bottom.z - top.z, 4)
    return {"grid_m": step, "centered_clear_width_at_2_20m": round(width, 2),
            "headroom_across_centered_1_60m": round(headroom, 2), "join_top_elevations_m": grades,
            "bearing_gaps_m": gaps}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bounds", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    b = MiliastraSceneBuilder("Stone relay room", bounds_path=args.bounds)
    for pid in (SLAB, GUARD, POST, END_WALL, LOW_WALL, WALL, STAIR, DOOR, RELAY, LAMP):
        if b.bounds.info(pid)["source"] != "measured":
            parser.error(f"Measure prefab {pid} into --bounds first")
    build_floors(b)
    build_shell(b)
    furnish(b)
    b.add_vista("route_01_approach", (0, -5.42, 1.55), (0, 1.25, 2.53), lens=31)
    b.add_vista("route_02_threshold", (0, -1.52, 2.85), (-0.25, 4.7, 2.7), lens=31)
    b.add_vista("route_03_relay", (0.46, 1.06, 2.85), (-0.93, 6.15, 2.75), lens=24)
    out = args.out.resolve()
    bpy.context.preferences.filepaths.save_version = 0
    report = build_and_save(b, blend_path=out / "room.blend", request_path=out / "room.request",
                            gia_path=out / "room.gia", budget=64)
    if report["bbox_proxy_entities"]:
        raise ValueError("Door and floor checks require native display meshes")
    evidence = measure_connections()
    (out / "clearance.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence))


if __name__ == "__main__":
    main()

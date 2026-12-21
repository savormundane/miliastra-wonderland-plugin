"""Build a mixed-material creek circuit (requires explicit permission) with a timber crossing and a hillside switchback."""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from scene_builder import P_BOX, P_CYL, MiliastraSceneBuilder, build_and_save, heading_to_yaw


DECK, RAIL, POST, SLAB = 20001344, 20002128, 20001355, 20001307
WATER, LAMP, SIGN, BENCH = 10005106, 20001014, 20001010, 20002645
ROCKS = (20001035, 20001036, 20001038, 20001039, 20001040, 20001042)
PINETREES, LEAFTREES = (20001198, 20001002), (20001199, 20001473)
SHRUBS, FLOWERS, COBBLE = (20001187, 20001190), 20001184, 20002634

SAGE, FERN, MOSS, SEDGES = (0.35, 0.43, 0.26), (0.29, 0.37, 0.24), (0.39, 0.45, 0.28), (0.43, 0.46, 0.29)
TRAIL, SHOULDER = (0.65, 0.54, 0.40), (0.47, 0.46, 0.31)
RIDGE, STONE = (0.38, 0.43, 0.31), (0.82, 0.78, 0.69)
BED_Z, WATER_Z = -0.86, -0.36

# Center points carry finished elevation and the XY distance trimmed off each turn.
CLIMB_IN, CLIMB_OUT = (18.0, 0.0, 0.57, 0), (9.0, 16.0, 0.54, 0)
CROSSINGS = {((-6, -8), (7, -8)), ((7, 16), (-6, 16))}
LOOP = (
    (-15, -8, 0.54, 1.5), (-9, -8, 0.55, 0), (-6, -8, 0.84, 0),
    (7, -8, 0.84, 0), (10, -8, 0.56, 0), (14.2, -8, 0.52, 2.3),
    (18, -4, 0.54, 2.4), CLIMB_IN, (18, 5, 0.55, 3),
    (15, 11, 0.56, 3), CLIMB_OUT, (7, 16, 0.55, 0),
    (-6, 16, 0.55, 0), (-10, 16, 0.52, 0), (-15, 16, 0.48, 2.65),
    (-19, 12, 0.55, 2.45), (-21, 5, 0.52, 3.55), (-21, -2, 0.48, 2.75),
    (-18, -7, 0.51, 1.35),
)
ASCENT = (
    CLIMB_IN, (21, 0, 0.60, 0), (32.5, 0, 2.85, 0),
    (38, 0, 2.85, 3.6), (38, 8, 2.85, 3.6), (33, 8, 2.85, 0),
    (24.5, 8, 4.45, 0), (21, 8, 4.45, 3.0), (21, 14, 4.45, 2.8),
    (18.1, 17.4, 4.45, 0), (16.9, 19.3, 4.45, 0), (11, 28.6, 2.14, 0),
    (9.6, 30.8, 2.14, 1.8), (5.953125, 29.5, 2.14, 2.0),
    (6.6, 27.2, 2.14, 0), (8.85, 19.2, 0.55, 0), CLIMB_OUT,
)

# Low overlapping landforms define the bank line; their top elevations stay below the trail.
BANKS = (
    (-21, -12, 35, 32, 0.14, FERN), (-21, 9, 36, 38, 0.17, SAGE),
    (-22, 24, 36, 29, 0.12, MOSS), (-12, -19, 15.5, 29, 0.23, SAGE),
    (-13.8, -5, 20, 24, 0.25, MOSS), (-11.6, 8, 18, 23, 0.20, SEDGES),
    (-12.8, 23, 18.5, 24, 0.24, SAGE), (21, -14, 33.0, 30, 0.20, MOSS),
    (25, 9, 39.0, 46, 0.24, SAGE), (23, 25, 38, 32, 0.16, FERN),
    (13.9, -11, 20.0, 25, 0.29, SAGE), (14.7, 1, 18.3, 25, 0.28, MOSS),
    (12.0, 15, 18.3, 23, 0.30, SEDGES), (11.4, 26, 16, 22, 0.26, SAGE),
)
HILL = (
    (33.6, 5.5, 19.0, 16.0, 1.21, RIDGE), (34.8, 4.1, 11.4, 12.0, 2.13, FERN),
    (26.6, 11.7, 17.1, 12.9, 2.12, SAGE), (24.0, 12.0, 12.5, 11.5, 3.19, RIDGE),
    (21.7, 12.3, 9.2, 9.8, 4.04, MOSS), (17.7, 19.6, 14.0, 8.0, 2.16, FERN),
    (14.9, 24.6, 10.8, 12.0, 1.63, SAGE), (9.0, 30.0, 9.1, 6.5, 1.73, MOSS),
)
SHOALS = (
    (-3.8, -22, 4.5, 11), (3.8, -16, 5.0, 9), (-4.1, -3.3, 4.7, 7.1),
    (4.9, 1.5, 4.0, 6.7), (-3.35, 8.5, 5.8, 9.6), (4.5, 11.5, 4.5, 9.5),
    (-3.1, 21.3, 5.6, 8.3), (3.7, 24.2, 4.2, 9.7), (-3.5, 31, 4.8, 5.5),
)
SEDGE_BEDS = tuple((x, y, w, d, -0.26 + 0.011 * i, SEDGES) for i, (x, y, w, d) in enumerate(SHOALS))


def lerp(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def xy_distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def route_points(controls, closed):
    """Lay out straight courses and cut each rounded corner to short chords."""
    for a, b in zip(controls, controls[1:] + (controls[:1] if closed else ())):
        if a[3] + b[3] >= xy_distance(a, b):
            raise ValueError(f"Corner trims overlap between {a[:2]} and {b[:2]}")

    corners = []
    for i, (x, y, z, trim) in enumerate(controls):
        center = (x, y, z)
        if not trim:
            corners.append([center])
            continue
        prev, following = controls[i - 1][:3], controls[(i + 1) % len(controls)][:3]
        entry = lerp(center, prev, trim / xy_distance(center, prev))
        exit = lerp(center, following, trim / xy_distance(center, following))
        subdivisions = max(3, math.ceil(trim * 1.7))
        corners.append([
            lerp(lerp(entry, center, t), lerp(center, exit, t), t)
            for t in (j / subdivisions for j in range(subdivisions + 1))
        ])
    points = list(corners[0])
    following_corners = corners[1:] + ([corners[0][:1]] if closed else [])
    for arc in following_corners:
        start, finish = points[-1], arc[0]
        span = xy_distance(start, finish)
        crossing = (start[:2], finish[:2]) in CROSSINGS
        courses = 1 if crossing else math.ceil(span / 2.65)
        points.extend(lerp(start, finish, j / courses) for j in range(1, courses + 1))
        points.extend(arc[1:])
    return points[:-1] if closed else points


def geometry_points(points, closed):
    return zip(points, points[1:] + (points[:1] if closed else []))


def earth_height(x, y):
    return max((z for px, py, w, d, z, _ in BANKS + HILL + SEDGE_BEDS
                if ((x - px) / (w / 2)) ** 2 + ((y - py) / (d / 2)) ** 2 <= 0.98), default=BED_Z)


def build_terrain(builder):
    builder.add_entity("terrain", P_CYL, "terrain_valley_base", 4, 4, BED_Z - 0.62,
                       87, 71, 1.24, color=(0.37, 0.40, 0.32), climbable=False)
    for feature, forms in (("bank", BANKS), ("hillside", HILL)):
        for i, (x, y, w, d, top, color) in enumerate(forms):
            h = top - BED_Z + 0.10
            builder.add_entity("terrain", P_CYL, f"terrain_{feature}_{i:02}", x, y, top - h / 2,
                               w, d, h, color=color, climbable=False)

    builder.fit("creek", "water_copperbrook", WATER, 0.7, 4, WATER_Z, anchor="top",
                w=12.2, d=61.4, h=0.41, color=(0.22, 0.47, 0.46),
                collision=False, climbable=False)

    # Narrow ledges break up the shoreline just above the waterline.
    for i, (x, y, w, d, top, color) in enumerate(SEDGE_BEDS):
        h = top - BED_Z + 0.06
        builder.add_entity("terrain", P_CYL, f"terrain_shoal_{i:02}", x, y, top - h / 2,
                           w, d, h, color=color, climbable=False)

    rock_faces = (
        (28.0, -2.0, 8.7, 5.1, 1.1, 29), (32.3, -2.3, 7.2, 4.9, 1.9, -22),
        (38.0, -1.3, 6.4, 5.1, 2.51, -53), (40.2, 4.5, 6.0, 7.0, 2.54, 12),
        (36.1, 7.1, 7.5, 6.2, 2.48, 8), (30.2, 7.8, 7.3, 6.2, 2.70, 32),
        (25.8, 6.4, 7.2, 6.1, 3.4, -24), (23.2, 7.7, 5.6, 5.4, 3.81, 19),
        (20.3, 10.4, 5.2, 5.6, 3.90, -12), (19.9, 14.5, 5.1, 6.1, 3.96, 53),
        (19.6, 18.8, 6.4, 5.1, 3.78, 86), (17.0, 20.3, 6.7, 4.7, 3.54, -76),
        (13.8, 22.8, 5.7, 5.5, 2.73, -23), (12.7, 27.4, 5.9, 5.3, 2.17, 26),
        (5.1, 29.5, 6.1, 5.9, 1.71, 5), (-26.4, 13.4, 8.6, 7.5, 2.8, 27),
        (-26.4, 23.8, 8.4, 6.9, 3.3, -25), (-17.4, 28.6, 8.5, 6.1, 3.2, -48),
        (-9.7, 29.7, 5.9, 6.7, 1.7, 18), (28, 25, 10, 8, 3.1, 19),
        (32, 21, 9.1, 8.7, 3.6, -48), (34.7, 15.2, 7.9, 7.7, 2.6, 22),
        (43.7, 8.3, 7.3, 8.1, 4.8, 31), (42.2, -5.4, 6.9, 7.5, 3.2, -17),
    )
    for i, (x, y, w, d, top, yaw) in enumerate(rock_faces):
        builder.fit("terrain", f"terrain_rock_{i:02}", ROCKS[i % len(ROCKS)], x, y, top,
                    anchor="top", w=w, d=d, h=top - BED_Z + 0.015,
                    yaw=yaw, climbable=False)


def course(builder, cat, name, a, b, width, depth, top_offset, color, extensions):
    """Put the top face on the grade line, including the shifted pivot of a pitched box."""
    run = xy_distance(a, b)
    dx, dy, rise = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    heading = math.atan2(dy, dx)
    pitch = math.atan2(rise, run)
    before, after = extensions
    x, y, z = lerp(a, b, 0.5 + (after - before) / (2 * run))
    shift = 0.5 * depth * math.sin(pitch)
    builder.add_entity(cat, P_BOX, name,
                       x + shift * math.cos(heading), y + shift * math.sin(heading),
                       z + top_offset - 0.5 * depth * math.cos(pitch),
                       (run + before + after) / math.cos(pitch), width, depth,
                       ry=heading_to_yaw(math.degrees(heading)), rz=math.degrees(pitch),
                       color=color, climbable=False)


def build_trail(builder, name, points, closed, width):
    heading = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in geometry_points(points, closed)]
    overlap, lift_step = (0.13, 0.0016) if closed else (0.08, 0.0015)
    phases = (0, 1, 3, 5, 7, 9, 10, 8, 6, 4, 2)
    extensions = [overlap + 0.5 * (width + 0.42) * abs(math.tan((angle - heading[i - 1]) / 2))
                  for i, angle in enumerate(heading)]
    if not closed:
        extensions[0] = 0.08
        extensions.append(0.08)
    for i, (a, b) in enumerate(geometry_points(points, closed)):
        if (a[:2], b[:2]) in CROSSINGS:
            continue
        join = extensions[i], extensions[(i + 1) % len(extensions)]
        # Adjacent overlapping courses have staggered tops below the 4 cm seam limit.
        lift = lift_step * phases[i % len(phases)]
        if closed and i == 1:
            lift += 0.005  # The west curve's two rising top faces otherwise converge at their inside edge.
        if not closed and i and b[2] < a[2] == points[i - 1][2]:
            # Seat the uphill rim of the first downhill slab under the flat landing.
            lift = min(lift, lift_step * phases[(i - 1) % len(phases)] - 0.004)
        tone = (1.0, 0.995, 1.0, 1.015)[i % 4]
        footing = max(a[2], b[2]) - min(earth_height(*a[:2]), earth_height(*b[:2]), 0.08) + 0.29
        course(builder, "shoulder", f"terrain_{name}_shoulder_{i:02}", a, b, width + 0.42,
               footing, -0.12 + lift, SHOULDER, join)
        course(builder, "trail", f"walk_{name}_{i:02}", a, b, width,
               0.31, lift, tuple(c * tone for c in TRAIL), join)


def build_crossings(builder):
    span = 13 / 3
    for i in range(3):
        x = -6 + (i + 0.5) * span
        builder.fit("bridge", f"walk_bridge_deck_{i:02}", DECK, x, -8, 0.840 + 0.002 * i,
                    anchor="top", w=span + 0.045, d=4.75, h=0.32, climbable=False)
        for side, y in enumerate((-10.14, -5.86)):
            builder.fit("bridge", f"bridge_rail_{side}_{i:02}", RAIL, x, y, 0.840,
                        w=span + 0.01, d=0.32, h=0.93, sink=0.025, climbable=False)
    for i, x in enumerate((-5.55, -1.67, 2.67, 6.55)):
        for side, y in enumerate((-9.78, -6.22)):
            builder.fit("bridge", f"bridge_post_{side}_{i:02}", POST, x, y, BED_Z,
                        w=0.51, d=0.52, h=1.40, sink=0.04, climbable=False)
    for i in range(4):
        x = 7 - (i + 0.5) * 3.25
        builder.fit("ford", f"walk_ford_slab_{i:02}", SLAB, x, 16, 0.55 + (i % 2) * 0.005,
                    anchor="top", w=3.30, d=4.65, h=0.78,
                    color=STONE, blend_mode=6701, climbable=False)


def build_overlook(builder):
    builder.fit("overlook", "walk_overlook_terrace", SLAB, 19.1, 11.1, 4.439,
                anchor="top", w=5.3, d=6.5, h=0.36, climbable=False)
    builder.fit("overlook", "overlook_rail_front", RAIL, 16.63, 11.1, 4.439,
                yaw=90, w=6.32, d=0.27, h=0.89, sink=0.035, climbable=False)
    for i, y in enumerate((8.06, 14.14)):
        builder.fit("overlook", f"overlook_rail_return_{i}", RAIL, 17.37, y, 4.429,
                    w=1.60, d=0.27, h=0.89, sink=0.035, climbable=False)
    builder.fit("overlook", "overlook_bench", BENCH, 18.20, 11.1, 4.429,
                uniform_w=2.72, yaw=90, climbable=False)
    builder.fit("overlook", "switchback_rail", RAIL, 39.83, 4.0, 2.85,
                yaw=90, w=1.83, d=0.22, h=0.78, sink=0.025, climbable=False)


def build_landscape(builder):
    # Reserve flat grass tops away from roads and rock faces. Root and edge
    # samples are checked against the native meshes after building.
    groves = (
        (-25.2, -9, 9.4), (-27, 1, 8.2), (-26.5, 7, 7.4),
        (-26, 18, 9.8), (-12, 21, 4.5), (-8.8, 24.7, 5.4),
        (-13, -1.3, 5.7), (-13.8, 6, 8.0), (-12.3, -13, 6.1),
        (-20.7, 22.9, 5.5), (-17, -14, 6.2), (-26, -15.4, 7.5),
        (13.8, -14.9, 6.3), (22, -9, 6.4), (17.4, -14.4, 7.7),
        (10.6, -0.8, 5.5), (7.7, 4.7, 5.7), (26, 28, 7.5),
    )
    for i, (x, y, width) in enumerate(groves):
        z = earth_height(x, y) + 0.11 + (i % 3) * 0.023
        builder.fit("terrain", f"grove_grass_{i:02}", 20001038, x, y, z,
                    anchor="top", w=4.5, d=4.5, h=0.52, yaw=i*23, climbable=False)
        builder.fit("canopy", f"forest_tree_{i:02}", (PINETREES + LEAFTREES)[i % 4],
                    x, y, z, uniform_w=width, yaw=i*47, collision=False, climbable=False)
        for j, pid in enumerate((SHRUBS[i % 2], FLOWERS)):
            angle = i*2.4 + j*1.5
            builder.fit("understory", f"bank_cover_{i:02}_{j}", pid,
                        x + .62 * math.cos(angle), y + .62 * math.sin(angle), z,
                        uniform_w=.74 if j == 0 else .47, yaw=i*17, collision=False, climbable=False)

    for i, (x, y, w, z, yaw) in enumerate((
        (-5.6, -15.8, 3.8, 0.36, 20), (-4.7, -5.0, 1.9, 0.12, 56),
        (-2.85, 1.0, 1.6, -0.15, 7), (-5.0, 4.4, 2.8, 0.19, -40),
        (3.00, -15.2, 2.3, -0.01, 50), (3.75, -3.4, 1.7, -0.08, 6),
        (3.60, 7.8, 2.4, 0.04, 51), (-3.5, 12.8, 2.8, 0.13, -24),
        (-4.2, 19.9, 2.1, 0.00, 19), (1.9, 22.1, 1.8, -0.02, 37),
        (2.1, 30.3, 3.5, 0.19, -27), (5.0, 29, 3.4, 0.37, 64),
    )):
        builder.fit("creek", f"water_boulder_{i:02}", COBBLE, x, y, z,
                    anchor="top", uniform_w=w, yaw=yaw, climbable=False)

    for i, (x, y, z, yaw) in enumerate((
        (-7.7, -10.85, 0.25, -25), (-7.7, -5.15, 0.24, 25), (8.8, -10.8, 0.29, -45),
        (8.8, -5.2, 0.29, 45), (-8.0, 18.7, 0.24, -20), (8.8, 13.1, 0.30, -35),
        (21.75, 15.92, 3.80, 20),
    )):
        builder.fit("wayfinding", f"trail_lantern_{i:02}", LAMP, x, y, z,
                    uniform_w=0.84, yaw=yaw, sink=0.05, climbable=False)
    builder.fit("wayfinding", "ascent_sign", SIGN, 21.14, 3.2, 0.28,
                uniform_w=1.13, yaw=-14, sink=0.06, climbable=False)


def add_vistas(builder):
    builder.add_vista("bridge_approach", (-12.5, -8.0, 2.10), (5.6, -7.1, 1.42), lens=27)
    builder.add_vista("bridge", (-1.15, -8.0, 2.40), (11.9, -6.7, 1.22), lens=26)
    builder.add_vista("forest_bend", (-20.55, 7.0, 2.07), (-12.0, 16.5, 1.25), lens=27)
    builder.add_vista("shore", (10.5, 14.7, 2.10), (-4.3, 10.2, 0.80), lens=26)
    builder.add_vista("switchback", (28.3, 8.0, 5.29), (36.2, 3.65, 2.95), lens=27)
    builder.add_vista("overlook", (19.45, 11.15, 5.99), (-2.8, -3.0, 1.2), lens=28)
    builder.add_vista("overview", (-31, -49, 49), (6.0, 4.0, 0.2), lens=28)


def route_metadata(builder, loop, ascent):
    def samples(points, closed, half_width):
        rows = []
        for a, b in geometry_points(points, closed):
            n = math.ceil(xy_distance(a, b) / 0.9)
            rows.extend([*lerp(a, b, j / n), half_width] for j in range(n))
        if not closed:
            rows.append([*points[-1], half_width])
        return {"closed": closed, "points": [[round(value, 5) for value in row] for row in rows]}

    return {
        "routes": {"loop": samples(loop, True, 1.8), "ascent": samples(ascent, False, 1.6)},
        "bridgeheads": {"bridge_west": [-6, -8], "bridge_east": [7, -8]},
        "surfaces": [row["name"] for row in builder.entities if row["name"].startswith("walk_")],
        "blockers": [row["name"] for row in builder.entities
                     if (row["collision"]["is_active"] or row["name"].startswith(("forest_tree_", "bank_cover_")))
                     and not row["name"].startswith("walk_")],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bounds", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if not args.bounds.is_file():
        parser.error(f"measured bounds file does not exist: {args.bounds}")

    builder = MiliastraSceneBuilder("Copperbrook Loop", bounds_path=args.bounds)
    loop = route_points(LOOP, closed=True)
    ascent = route_points(ASCENT, closed=False)
    build_terrain(builder)
    build_trail(builder, "loop", loop, True, 4.64)
    build_trail(builder, "ascent", ascent, False, 4.18)
    build_crossings(builder)
    build_overlook(builder)
    build_landscape(builder)
    add_vistas(builder)

    metadata = route_metadata(builder, loop, ascent)
    bpy.context.scene["valley_qa"] = json.dumps(metadata, separators=(",", ":"))
    bpy.context.preferences.filepaths.save_version = 0
    args.out.mkdir(parents=True, exist_ok=True)
    result = build_and_save(builder, blend_path=args.out / "valley_loop.blend",
                            request_path=args.out / "valley_loop.request", gia_path=args.out / "valley_loop.gia")
    if result["bbox_proxy_entities"]:
        raise SystemExit("Install the official display meshes before checking this example.")
    (args.out / "route.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

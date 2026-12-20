"""Build two versions of an original stone path with overlapping slabs (mixed-road exception only)."""

import argparse
import math
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from scene_builder import MiliastraSceneBuilder, build_and_save, heading_to_yaw


SLAB, RAIL, SHRUB, ROCK, BEACON = 20001307, 20001313, 20001190, 20002634, 20001170
TALL_SHRUB, TREE = 20001189, 20001198
STRAIGHT, RADIUS, TURN, EXIT = 11.0, 9.5, math.radians(65), 8.0
BEND_END = STRAIGHT + RADIUS * TURN
END = BEND_END + EXIT
GROUND_TOP, SHOULDER_TOP, ROAD_TOP = 0.12, 0.30, 0.36
ROAD_WIDTH, REQUIRED_WIDTH = 5.50, 4.00
COURSE_STEP = 0.014


def route(s, offset=0.0):
    """Station and signed right offset in Blender world XY."""
    angle = min(max((s - STRAIGHT) / RADIUS, 0.0), TURN)
    tangent_run = min(s - STRAIGHT, 0.0) + max(s - BEND_END, 0.0)
    return (
        RADIUS * (1 - math.cos(angle)) + tangent_run * math.sin(angle) + offset * math.cos(angle),
        RADIUS * math.sin(angle) + tangent_run * math.cos(angle) - offset * math.sin(angle),
    )


def chord(s0, s1, offset=0.0):
    ax, ay = route(s0, offset)
    bx, by = route(s1, offset)
    dx, dy = bx - ax, by - ay
    return (ax + bx) / 2, (ay + by) / 2, math.hypot(dx, dy), heading_to_yaw(math.degrees(math.atan2(dy, dx)))


def make_scene(bounds, revised):
    builder = MiliastraSceneBuilder("Mossbank Bend", bounds_path=bounds)
    builder.fit("terrain", "ground_meadow", 20001041, 5, 0, GROUND_TOP,
                anchor="top", w=58, d=57, h=1.0, climbable=False)
    rail_offset = 2.72 if revised else 2.08

    # Start a new chord at each tangent join. Keep the shared end station on both sides.
    stations = []
    for start, stop in zip((0.0, STRAIGHT, BEND_END), (STRAIGHT, BEND_END, END)):
        count = math.ceil((stop - start) / 2.3)
        stations.extend(start + (stop - start) * i / count for i in range(count))
    stations.append(END)

    for i, (start, stop) in enumerate(zip(stations, stations[1:])):
        x, y, length, yaw = chord(start, stop)
        # Road tops overlap their immediate neighbors. The wider shoulders also overlap two courses away.
        road_lift = (i % 2) * COURSE_STEP
        builder.fit("road", f"road_course_{i:02}", SLAB, x, y, ROAD_TOP + road_lift, anchor="top",
                    w=length + 0.85, d=ROAD_WIDTH, yaw=yaw, color=(0.46, 0.50, 0.51), climbable=False)
        if revised:
            shoulder_lift = (0, 1, 3, 2)[i % 4] * COURSE_STEP
            builder.fit("shoulder", f"shoulder_course_{i:02}", SLAB, x, y, SHOULDER_TOP + shoulder_lift, anchor="top",
                        w=length + 1.0, d=7.40, yaw=yaw, color=(0.43, 0.42, 0.33), climbable=False)
        for side in (-1, 1):
            x, y, length, yaw = chord(start, stop, side * rail_offset)
            builder.fit("rail", f"rail_{side:+}_{i:02}", RAIL, x, y, ROAD_TOP, sink=0.075 if revised else 0.015,
                        w=length + 0.14, h=0.78, yaw=yaw, color=(0.73, 0.69, 0.55), climbable=False)

    for i, (s, side, distance, width) in enumerate([
        (7.5, -1, 5.15 if revised else 2.55, 1.60),
        (10.5, 1, 4.85 if revised else 2.27, 1.72),
        (12.4, 1, 5.15 if revised else 2.35, 1.35),
        (15.5, -1, 5.25, 1.68),
        (21.8, -1, 5.25, 1.50),
        (23.8, 1, 5.1, 1.78),
        (27.3, 1, 5.3, 1.44),
    ]):
        builder.fit("dressing", f"bush_{i:02}", SHRUB if i < 3 else TALL_SHRUB,
                    *route(s, side * distance), GROUND_TOP, uniform_w=width, yaw=i * 31,
                    collision=False, climbable=False)

    for i, (s, offset, width) in enumerate([(10.2, 6.7, 2.20), (12.0, 6.8, 1.55), (14.8, -7.4, 2.65), (21.5, 6.6, 2.70)]):
        builder.fit("dressing", f"rock_{i:02}", ROCK, *route(s, offset), GROUND_TOP,
                    uniform_w=width, yaw=31 * i, sink=0.24, color=(0.39, 0.39, 0.33), climbable=False)

    for i, (s, offset, width) in enumerate([(18.5, 8.1, 3.9), (23.7, -7.8, 4.2), (28.0, -8.1, 4.6)]):
        builder.fit("dressing", f"tree_{i:02}", TREE, *route(s, offset), GROUND_TOP,
                    uniform_w=width, yaw=i * 46, collision=False, climbable=False)

    if revised:
        marker = route(19.5, -4.47)
        builder.fit("dressing", "lantern_base", SLAB, *marker, 0.27, anchor="top",
                    w=1.80, d=1.80, h=0.17, yaw=-28, color=(0.43, 0.42, 0.33), climbable=False)
        builder.fit("dressing", "lantern_exit_marker", BEACON, *marker, 0.27,
                    yaw=-28, sink=0.04, color=(0.92, 0.68, 0.32), climbable=False)

    # Both stations sit on the same unraised courses in both versions.
    eye_z = ROAD_TOP + 1.55
    builder.add_vista("route_01_approach", (*route(5.2), eye_z), (0, 5, 0.98), lens=24)
    builder.add_vista("route_02_curve", (*route(14.2), eye_z), (*route(21), 1.25), lens=28)
    builder.add_vista("bend_plan", (4.5, 4.0, 31.0), (4.5, 4.0, 0.0), lens=29)
    return builder


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("first", "revised"), required=True)
    parser.add_argument("--bounds", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    builder = make_scene(args.bounds, args.stage == "revised")
    args.out.mkdir(parents=True, exist_ok=True)
    result = build_and_save(builder, blend_path=args.out / "bend.blend", request_path=args.out / "bend.request",
                            gia_path=args.out / "bend.gia" if args.stage == "revised" else None)
    if result["bbox_proxy_entities"]:
        raise SystemExit("Install the official display meshes before checking this example.")

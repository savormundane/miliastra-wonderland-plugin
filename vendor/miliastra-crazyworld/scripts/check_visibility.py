#!/usr/bin/env python3
"""Estimate opaque subject visibility at render_preview signature vistas in Blender."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bl_eval import visible_mesh_instances
from output_paths import scene_inputs, validate_outputs
from render_preview import _owner_name, build_scene_bvh, compute_scene_bbox, configure_camera_depth, load_custom_vistas


def main():
    args, vistas = inputs()
    bpy.ops.wm.open_mainfile(filepath=str(args.blend.resolve()))
    scene = bpy.context.scene
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    camera = bpy.data.cameras.new("Visibility")
    subject, names = subject_geometry(tuple(args.subject_prefix))
    world, faces, _ = build_scene_bvh()
    _, full_bounds = compute_scene_bbox()
    grid = (args.samples, max(1, round(args.samples * args.height / args.width)))
    render_only = [obj.name for obj in scene.objects if obj.type in {"MESH", "EMPTY"}
                   and not obj.hide_render and (obj.hide_viewport or obj.hide_get())]
    if render_only:
        print(f"WARNING: {len(render_only)} viewport-hidden objects may still appear in renders", file=sys.stderr)
    report = {
        "geometry_source": "evaluated_viewport_meshes",
        "render_only_candidates": {"count": len(render_only), "sample": render_only[:10]},
        "subject_names": sorted(names),
        "resolution": [args.width, args.height],
        "grid": grid,
        "views": [measure(scene, camera, v, grid, subject, names, world, faces, full_bounds) for v in vistas],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Visibility report: {args.out}")


def inputs():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blend", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--request", help="Use the companion <request>.vistas.json")
    source.add_argument("--cameras", help="Explicit render_preview camera JSON")
    parser.add_argument("--vista", action="append", help="Exact name, repeatable. Default: all vistas")
    parser.add_argument("--subject-prefix", action="append", required=True, help="Repeat for a union of objects")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=800)
    parser.add_argument("--samples", type=int, default=160, help="Horizontal ray count")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if not args.blend.is_file() or not all(args.subject_prefix) or min(args.width, args.height, args.samples) < 1:
        parser.error("Expected an existing blend, nonempty prefixes and positive dimensions and samples")
    try:
        validate_outputs(scene_inputs(args.blend, args.request, args.cameras), [(args.out, (".json",))])
    except ValueError as exc:
        parser.error(str(exc))
    vistas = load_custom_vistas(args)
    if args.vista:
        vistas = [v for v in vistas if v.get("name") in args.vista]
        missing = set(args.vista) - {v["name"] for v in vistas}
        if missing:
            parser.error(f"Unknown vistas: {sorted(missing)}")
    if not vistas or any(not v.get("name") for v in vistas):
        parser.error("Expected named vistas with location and target")
    return args, vistas


def subject_geometry(prefixes):
    vertices, triangles, names = [], [], set()
    for inst, owner in visible_mesh_instances():
        name = _owner_name(inst, owner)
        mesh = inst.object.data
        if not name.startswith(prefixes) or not mesh.polygons:
            continue
        names.add(name)
        base = len(vertices)
        transform = inst.matrix_world
        vertices.extend(transform @ v.co for v in mesh.vertices)
        triangles.extend(tuple(base + i for i in tri.vertices) for tri in mesh.loop_triangles)
    if not triangles:
        raise ValueError(f"No visible mesh matches {prefixes}")
    return BVHTree.FromPolygons(vertices, triangles, all_triangles=True), names


def camera_rays(scene, camera, vista, grid, full_bounds):
    """Yield clipped rays in raster order for subject and group visibility probes."""
    origin = Vector(vista["location"][:3])
    configure_camera_depth(camera, origin, *full_bounds)
    forward = Vector(vista["target"][:3]) - origin
    if not forward.length:
        raise ValueError(f"Coincident camera and target: {vista['name']}")
    rotation = forward.to_track_quat("-Z", "Y")
    camera.lens = float(vista.get("lens", 35.0))
    # Blender returns the four frame corners in camera space at a common depth.
    frame = [p / -p.z for p in camera.view_frame(scene=scene)]
    cols, rows = grid
    dx = max(p.x for p in frame) * 2 / cols
    dy = max(p.y for p in frame) * 2 / rows
    for y in range(rows):
        for x in range(cols):
            ray = rotation @ Vector(((x + .5 - cols / 2) * dx, (y + .5 - rows / 2) * dy, -1))
            start = origin + ray * camera.clip_start
            distance = ray.length * (camera.clip_end - camera.clip_start)
            ray.normalize()
            yield x, y, start, ray, distance


def measure(scene, camera, vista, grid, subject, names, world, faces, full_bounds):
    cols, rows = grid
    isolated = visible = 0
    edge = False
    blockers = Counter()
    for x, y, start, ray, distance in camera_rays(scene, camera, vista, grid, full_bounds):
        subject_distance = subject.ray_cast(start, ray, distance)[3]
        if subject_distance is None:
            continue
        isolated += 1
        edge |= x in (0, cols - 1) or y in (0, rows - 1)
        # A boundary hit can fall just beyond the second cast's distance limit.
        face = world.ray_cast(start, ray, subject_distance)[2]
        if face is None or faces[face] in names:
            visible += 1
        else:
            blockers[faces[face]] += 1

    warnings = []
    if not isolated:
        warnings.append("no_subject_samples")
    elif isolated < 25:
        warnings.append("few_subject_samples")
    if edge:
        warnings.append("touches_frame_edge")
    return {
        "name": vista["name"], "clip_end": camera.clip_end,
        "isolated_hits": isolated, "visible_hits": visible,
        "visible_fraction": visible / isolated if isolated else None,
        "frame_fraction": visible / (cols * rows),
        "occluders": dict(blockers.most_common()), "warnings": warnings,
    }


if __name__ == "__main__":
    main()

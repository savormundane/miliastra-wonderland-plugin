#!/usr/bin/env python3
"""Render a visual contact sheet & measure evaluated bounds/orientation for candidate official prefabs.

Run inside headless Blender (single-line, PowerShell & Bash compatible):
  blender --background --python scripts/contact_sheet.py -- --ids 20001172,20002144,20002143,20001832 --out work/contact_sheet.png

Prints exact evaluated world-space X/Y/Z bounds and LOW/HIGH vertex extents (for roofs/stairs/hanging lamps)
so you never guess pivot offsets or facing directions from catalog metadata alone.
"""
import argparse
import json
import math
import sys
import uuid
from pathlib import Path

import bpy
from mathutils import Vector

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Inspect and render a grid contact sheet of official Miliastra prefabs.")
    ap.add_argument("--ids", required=True, help="Comma-separated official prefab_id list (max 25)")
    ap.add_argument("--out", required=True, help="Output PNG path")
    ap.add_argument("--spacing", type=float, default=7.0, help="Grid cell spacing in meters (default 7.0)")
    ap.add_argument("--lift-hanging", type=float, default=2.0, help="Z lift for prefabs whose origin is at top (default 2.0)")
    ap.add_argument("--host-dir", help="Optional resources/host dir")
    ap.add_argument("--library", help="Optional asset library dir")
    return ap.parse_args(argv)


def main():
    args = parse_args()
    from output_paths import validate_outputs
    validate_outputs([], [(args.out, (".png",))])
    ids = [x.strip() for x in args.ids.split(",") if x.strip()]
    if not ids or len(ids) > 25:
        print("ERROR: Provide between 1 and 25 comma-separated prefab IDs.", file=sys.stderr)
        sys.exit(2)

    from scene_builder import ensure_miliastra_loaded
    ensure_miliastra_loaded(args.host_dir, args.library)
    from miliastra_ugc import automation

    def call(method, params=None, **binding):
        resp = automation.call({
            "schema": "miliastra.automation.v1",
            "request_id": uuid.uuid4().hex,
            "method": method, "params": params or {}, **binding,
        })
        if resp["status"] == "failed":
            raise RuntimeError(f"{method} failed: {resp['error']}")
        return resp

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)

    scene_id = next(s["scene_id"] for s in call("scene.list")["data"]["scenes"] if s["active"])
    cur = call("scene.read", scene_id=scene_id)

    cols = math.ceil(math.sqrt(len(ids)))
    rows = math.ceil(len(ids) / cols)
    sp = args.spacing

    ops = []
    cell_xy = {}
    for idx, pid in enumerate(ids):
        r, c = divmod(idx, cols)
        name = f"{idx:02d}_{pid}"
        cell_xy[name] = (c * sp, r * sp)
        ops.append({
            "op": "add",
            "prefab_id": pid,
            "ref": f"p_{idx}",
            "name": name,
            "position": {"x": float(c * sp), "y": 0.0, "z": float(r * sp)},
        })

    res = call("scene.edit", {"operations": ops}, scene_id=scene_id, expected_revision=cur["revision"])
    bpy.context.view_layer.update()

    # Measure evaluated bounds relative to each entity's local origin
    deps = bpy.context.evaluated_depsgraph_get()
    ent_pts = {}
    for inst in deps.object_instances:
        obj = inst.object
        if obj.type != "MESH" or obj.hide_viewport:
            continue
        cur_o = inst.parent if inst.is_instance and inst.parent else obj
        while cur_o.parent is not None and "gil_entity_id" not in cur_o:
            cur_o = cur_o.parent
        mesh = obj.to_mesh()
        if mesh and mesh.vertices:
            pts = ent_pts.setdefault(cur_o.name, [])
            mw = inst.matrix_world
            for v in mesh.vertices:
                pts.append(mw @ v.co)
        if mesh:
            obj.to_mesh_clear()

    report = []
    # Lift hanging prefabs (z_max <= 0.15 and z_min < -0.2) above ground so they are visible in render
    for name in sorted(ent_pts.keys()):
        pts = ent_pts[name]
        ox, oy = cell_xy.get(name, (0.0, 0.0))
        lxs = [p.x - ox for p in pts]
        lys = [p.y - oy for p in pts]
        lzs = [p.z for p in pts]
        zmin, zmax = min(lzs), max(lzs)
        low = [(p.x - ox, p.y - oy) for p in pts if p.z <= zmin + 0.12]
        high = [(p.x - ox, p.y - oy) for p in pts if p.z >= zmax - 0.12]
        entry = {
            "name": name,
            "size_xyz": [round(max(lxs) - min(lxs), 2), round(max(lys) - min(lys), 2), round(zmax - zmin, 2)],
            "local_min": [round(min(lxs), 2), round(min(lys), 2), round(zmin, 2)],
            "local_max": [round(max(lxs), 2), round(max(lys), 2), round(zmax, 2)],
            "high_y_range": [round(min(y for _, y in high), 2), round(max(y for _, y in high), 2)] if high else None,
            "low_y_range": [round(min(y for _, y in low), 2), round(max(y for _, y in low), 2)] if low else None,
        }
        report.append(entry)
        if zmax <= 0.20 and zmin < -0.20:
            root_obj = bpy.data.objects.get(name)
            if root_obj:
                root_obj.location.z += args.lift_hanging

    print("=== CONTACT SHEET EVALUATED BOUNDS (Local to Origin, Blender X/Y/Z_up) ===")
    for r in report:
        print(f"  {r['name']} | size={r['size_xyz']} | min={r['local_min']} max={r['local_max']} | high_Y={r['high_y_range']} low_Y={r['low_y_range']}")

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1280
    scene.render.resolution_y = 960
    out_p = Path(args.out).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out_p)

    if not scene.world:
        scene.world = bpy.data.worlds.new("CSWorld")
    bg = scene.world.node_tree.nodes.get("Background") if scene.world.node_tree else None
    if bg:
        bg.inputs[0].default_value = (0.78, 0.85, 0.94, 1.0)
        bg.inputs[1].default_value = 0.85

    sun_data = bpy.data.lights.new("CSSun", type="SUN")
    sun_data.energy = 3.2
    sun_obj = bpy.data.objects.new("CSSun", sun_data)
    scene.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = (math.radians(45), math.radians(15), math.radians(-35))

    cx = (cols - 1) * sp * 0.5
    cy = (rows - 1) * sp * 0.5
    grid_span = max(cols, rows) * sp

    bpy.ops.mesh.primitive_plane_add(size=grid_span * 2.5, location=(cx, cy, -0.02))
    gnd = bpy.context.active_object
    mat = bpy.data.materials.new("CSGround")
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.34, 0.37, 0.33, 1.0)
    gnd.data.materials.append(mat)

    cam_data = bpy.data.cameras.new("CSCam")
    cam_data.lens = 35
    cam_obj = bpy.data.objects.new("CSCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj
    cam_obj.location = Vector((cx, cy - grid_span * 1.15, grid_span * 0.80))
    cam_obj.rotation_euler = (Vector((cx, cy, 1.2)) - cam_obj.location).to_track_quat("-Z", "Y").to_euler()

    bpy.ops.render.render(write_still=True)
    print("CONTACT_SHEET_SUMMARY=" + json.dumps({"out": str(out_p), "count": len(ids), "items": report}, ensure_ascii=False))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""One-command 5-angle visual QA renderer for Miliastra 3D Blender scenes.

Run inside headless Blender (single-line, PowerShell & Bash compatible):
  blender --background --python scripts/render_preview.py -- --blend scene.blend --request scene.request --out-dir work/renders

Auto-fits 5 standard QA cameras to the scene bounding box (with 3D height awareness & sightline occlusion avoidance):
  01_overview_34.png        (elevated front-right 3/4 bird's-eye overview)
  02_front_eye_level.png    (grounded human eye-level Z=1.55m looking toward front facade)
  03_rear_side_34.png       (elevated back-left 3/4 view)
  04_closeup_entry.png      (tight front-right 3/4 close-up on entrance / eaves / hero details)
  05_top_down.png           (top-down layout & roof/terrain hole check)

Restores serialized `.request` appearance colors (`color_rgb` + `opacity`) in-memory without modifying `.blend`.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from output_paths import scene_inputs, validate_outputs

try:
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
except ImportError:  # Allow importing pure-Python helpers outside Blender for unit tests
    bpy = None
    Vector = None
    BVHTree = None

FOLIAGE_ROOF_KEYWORDS = ("竹", "树", "松", "屋顶", "瓦顶", "tree", "bamboo", "roof")
LANTERN_KEYWORDS = ("灯笼", "石灯", "路灯", "壁灯", "灯", "lantern", "lamp")
BACKDROP_PREFIXES = ("背景山", "远山", "背景·", "backdrop")


def _is_backdrop_name(name: str, prefixes=BACKDROP_PREFIXES) -> bool:
    return name.casefold().startswith(prefixes)


def configure_camera_depth(camera, loc, lo, hi):
    """Keep the entire scene in depth range, including distant backdrop geometry."""
    farthest = (loc - (lo + hi) * .5).length + (hi - lo).length * .5
    camera.clip_end = max(1000., farthest * 1.05)


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Render 5 standard visual QA views of a Miliastra .blend scene.")
    ap.add_argument("--blend", required=True, help="Path to input .blend file")
    ap.add_argument("--request", help="Optional companion .request JSON (restores serialized appearance colors)")
    ap.add_argument("--out-dir", required=True, help="Output directory for PNG renders")
    ap.add_argument("--width", type=int, default=1280, help="Render width (default 1280)")
    ap.add_argument("--height", type=int, default=800, help="Render height (default 800)")
    ap.add_argument("--eye-height", type=float, default=1.55, help="Reference human eye height in meters (default 1.55)")
    ap.add_argument("--focus", choices=("auto", "bbox"), default="auto",
                    help="auto: aim at the density-weighted ground band (robust to deep wells / tall spires); bbox: legacy full-bbox aiming")
    ap.add_argument("--ground-z", type=float, help="Override the walkable ground Z used for eye-level views")
    ap.add_argument("--focus-z", type=float, help="Override the Z of the aim point for overview/rear views")
    ap.add_argument("--no-alpha", action="store_true", help="Ignore appearance.opacity (legacy opaque rendering)")
    ap.add_argument("--lighting", choices=("day", "dusk", "night", "overcast", "interior"), default="day",
                    help="Lighting mood preset (night/dusk/interior spawn warm lantern point lights; interior/cutaway add indoor bounce fill; overcast softens shadows)")
    ap.add_argument("--no-sightline-adjust", action="store_true",
                    help="Disable automatic camera sightline occlusion avoidance")
    ap.add_argument("--cameras", help="Optional JSON file of signature vistas ([{name, location, target, lens}] or {vistas: [...]}); `<request>.vistas.json` is auto-loaded if present")
    ap.add_argument("--require-vista", action="append", default=[], metavar="NAME",
                    help="Require exactly one custom vista with this original name before rendering (repeatable)")
    ap.add_argument("--hide-cutaway", default="", help="Comma-separated name substrings (e.g. ceiling,roof,天花板,屋顶) hidden during overview/top-down views for interior cutaway QA")
    ap.add_argument("--preset", choices=("standard", "prop"), default="standard",
                    help="Camera preset: standard (5 architectural/scene angles) or prop (3/4, front, side, back, bottom + pivot check)")
    ap.add_argument("--scale-mannequin", action="store_true",
                    help="Place a temporary non-exported translucent 1.65 m human-scale silhouette in eye-level renders")
    ap.add_argument("--qa-overlay", help="Path to audit_report.json to render color-coded diagnostic overlay passes (red=float, magenta=clipping, cyan=coplanar, orange=planting, yellow=bbox_proxy)")
    ap.add_argument("--backdrop-prefix", default=",".join(BACKDROP_PREFIXES),
                    help="Comma-separated backdrop name prefixes for auto-framing and hiding; empty disables matching")
    ap.add_argument("--hide-backdrop", action="store_true",
                    help="Hide outer backdrop mountain/cliff entities during standard camera renders so eye-level views are never blocked")
    ap.add_argument("--engine", choices=("eevee", "cycles"), default="eevee",
                    help="Render engine: eevee (default, fast) or cycles (use with --device cpu to avoid laptop GPU TDR)")
    ap.add_argument("--device", choices=("gpu", "cpu"), default="gpu",
                    help="Compute device for Cycles (default gpu; pass --engine cycles --device cpu for CPU fallback)")
    return ap.parse_args(argv)


def srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def apply_request_colors(req_path: Path, use_alpha: bool = True) -> tuple[int, int, int]:
    """Apply request preview materials, returning primitive, translucent, and native counts."""
    req_data = json.loads(req_path.read_bytes())
    from native_appearance import _fill_material, apply_native_appearance, clone_collection_with_materials
    appearance_by_eid = {int(e["entity_id"]): e.get("appearance") or {} for e in req_data.get("entities", [])}
    native_cache = {}
    mat_cache = {}
    col_cache = {}
    native_applied = 0
    applied = 0
    semi = 0
    for obj in bpy.context.scene.objects:
        eid = obj.get("gil_entity_id")
        app = appearance_by_eid.get(int(eid)) if eid is not None else None
        if not app:
            continue
        if obj.get("miliastra_geometry_kind") == "native_asset":
            unsupported = apply_native_appearance(obj, app, native_cache, use_alpha=use_alpha)
            if unsupported:
                print(f"Native preview {obj.name}: unsupported {', '.join(unsupported)}")
            elif app.get("custom_color_enabled") or app.get("custom_material_enabled"):
                native_applied += 1
                if use_alpha and app.get("custom_color_enabled") and float(app.get("opacity", 100.0)) < 100.0:
                    semi += 1
            continue

        fill = int(app.get("fill_material", 0)) if app.get("custom_material_enabled") else 0
        colored = app.get("custom_color_enabled") and isinstance(app.get("color_rgb"), int)
        if not colored and fill not in (6710, 6711):
            continue
        alpha = max(0.0, min(1.0, float(app.get("opacity", 100.0)) / 100.0)) if use_alpha and colored else 1.0
        is_semi = alpha < 0.999
        if fill in (6710, 6711):
            argb = int(app.get("color_argb", 0xFFFFFFFF)) if colored else 0xFFFFFFFF
            tint = tuple(((argb >> shift) & 0xFF) / 255.0 for shift in (16, 8, 0))
            mat_key = ("fill", fill, tint, alpha)
            if mat_key not in mat_cache:
                mat_cache[mat_key] = _fill_material(fill, tint, alpha)
        else:
            rgb = int(app["color_rgb"])
            rgba = tuple(round(((rgb >> shift) & 0xFF) / 255.0, 4) for shift in (16, 8, 0)) + (round(alpha, 4),)
            mat_key = rgba
            if mat_key not in mat_cache:
                mat = bpy.data.materials.new(f"QAPreview_{len(mat_cache):02d}")
                mat.use_nodes = True
                bsdf = mat.node_tree.nodes.get("Principled BSDF")
                if bsdf:
                    bsdf.inputs["Base Color"].default_value = (
                        srgb_to_linear(rgba[0]), srgb_to_linear(rgba[1]), srgb_to_linear(rgba[2]), 1.0,
                    )
                    bsdf.inputs["Roughness"].default_value = 0.68
                    if rgba[0] > 0.75 and rgba[1] > 0.55 and rgba[2] < 0.30:
                        bsdf.inputs["Metallic"].default_value = 0.65
                        bsdf.inputs["Roughness"].default_value = 0.30
                    bsdf.inputs["Alpha"].default_value = rgba[3]
                if is_semi:
                    if hasattr(mat, "surface_render_method"):
                        mat.surface_render_method = "BLENDED"
                    else:
                        mat.blend_method = "BLEND"
                    if hasattr(mat, "show_transparent_back"):
                        mat.show_transparent_back = False
                mat_cache[mat_key] = mat
        mat = mat_cache[mat_key]

        if obj.type == "MESH" and obj.data is not None:
            obj.data = obj.data.copy()
            obj.data.materials.clear()
            obj.data.materials.append(mat)
            applied += 1
            semi += is_semi
        elif obj.instance_collection is not None:
            ic = obj.instance_collection
            key = (ic.name, mat_key)
            col = col_cache.get(key)
            if col is None:
                col = clone_collection_with_materials(ic, lambda _: mat, fallback_material=mat)
                col_cache[key] = col
            obj.instance_collection = col
            applied += 1
            semi += is_semi
    return applied, semi, native_applied


def _owner_name(inst, owner) -> str:
    obj = inst.object
    cur = owner
    while cur is not None:
        if "gil_entity_id" in cur:
            return cur.name
        cur = cur.parent
    return obj.name


def build_scene_bvh(*, hidden_names=()):
    """Build a lightweight evaluated world-space BVH + per-face owner names and lantern centers."""
    from bl_eval import visible_mesh_instances

    g_verts, g_faces, face_names = [], [], []
    lantern_centers = []
    seen_lanterns = set()

    for inst, owner in visible_mesh_instances():
        obj = inst.object
        oname = _owner_name(inst, owner)
        if oname in hidden_names:
            continue
        mw = inst.matrix_world
        try:
            mesh = obj.to_mesh()
        except Exception:
            continue
        if not mesh or not mesh.polygons:
            if mesh:
                obj.to_mesh_clear()
            continue
        mesh.calc_loop_triangles()
        base = len(g_verts)
        world_vs = [mw @ v.co for v in mesh.vertices]
        g_verts.extend(world_vs)
        mirrored = mw.to_3x3().determinant() < 0.0
        for tri in mesh.loop_triangles:
            a, b, c = tri.vertices
            g_faces.append((base + a, base + c, base + b) if mirrored else (base + a, base + b, base + c))
            face_names.append(oname)
        if world_vs and oname not in seen_lanterns:
            low_name = oname.lower()
            if any(k in low_name for k in LANTERN_KEYWORDS):
                seen_lanterns.add(oname)
                xs = [v.x for v in world_vs]
                ys = [v.y for v in world_vs]
                zs = [v.z for v in world_vs]
                lantern_centers.append(Vector(((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, (min(zs) + max(zs)) * 0.5)))
        obj.to_mesh_clear()

    bvh = BVHTree.FromPolygons(g_verts, g_faces) if g_faces else None
    return bvh, face_names, lantern_centers


def adjust_camera_sightline(bvh, face_names, loc: Vector, tgt: Vector, fit_span: float, view_name: str):
    """Nudge camera away from foreground occluders when a ray toward target hits within 38% of distance."""
    if bvh is None:
        return loc, None
    vec = tgt - loc
    total_dist = vec.length
    if total_dist < 0.5:
        return loc, None
    dir_v = vec.normalized()
    hit_loc, _norm, fidx, hit_dist = bvh.ray_cast(loc, dir_v, total_dist)
    if hit_loc is None or hit_dist >= 0.38 * total_dist:
        return loc, None

    occluder = face_names[fidx] if fidx is not None and fidx < len(face_names) else "unknown"
    back_vec = -dir_v
    up_vec = Vector((0.0, 0.0, 1.0))
    right_vec = dir_v.cross(up_vec)
    if right_vec.length < 1e-4:
        right_vec = Vector((1.0, 0.0, 0.0))
    else:
        right_vec.normalize()

    lift_1 = 0.8 if view_name in ("02_front_eye_level.png", "04_closeup_entry.png") else 1.8
    candidates = [
        loc + back_vec * (0.25 * fit_span) + Vector((0.0, 0.0, lift_1)),
        loc + right_vec * (0.22 * fit_span) + Vector((0.0, 0.0, 0.6)),
        loc - right_vec * (0.22 * fit_span) + Vector((0.0, 0.0, 0.6)),
    ]
    if view_name == "02_front_eye_level.png":
        candidates.append(loc + dir_v * min(1.8, total_dist * 0.35) + Vector((0.0, 0.0, 0.3)))
    candidates.append(loc + back_vec * (0.45 * fit_span) + Vector((0.0, 0.0, 2.0)))

    best_loc = loc
    best_frac = hit_dist / total_dist
    for cand in candidates:
        cvec = tgt - cand
        cdist = cvec.length
        if cdist < 0.5:
            continue
        c_hit, _, _, c_hdist = bvh.ray_cast(cand, cvec.normalized(), cdist)
        frac = 1.0 if c_hit is None else (c_hdist / cdist)
        if c_hit is None or c_hdist >= 0.45 * cdist:
            return cand, {"view": view_name, "occluder": occluder, "adjusted": True}
        if frac > best_frac:
            best_frac = frac
            best_loc = cand

    if best_loc != loc:
        return best_loc, {"view": view_name, "occluder": occluder, "adjusted": True}
    return loc, None


def setup_lighting(scene, mode: str, lantern_centers: list[Vector], interior_center: Vector | None = None, interior_span: float = 10.0):
    if not scene.world:
        scene.world = bpy.data.worlds.new("QAWorld")
    bg = scene.world.node_tree.nodes.get("Background") if scene.world.node_tree else None

    if mode == "overcast":
        bg_col, bg_str = (0.80, 0.84, 0.88, 1.0), 1.15
        sun_col, sun_en, sun_rot = (0.96, 0.97, 1.0), 1.4, (62, 10, -25)
        fill_en = 1.1
    elif mode == "dusk":
        bg_col, bg_str = (0.26, 0.30, 0.46, 1.0), 0.55
        sun_col, sun_en, sun_rot = (1.0, 0.68, 0.38), 2.2, (74, 12, -50)
        fill_en = 0.35
    elif mode == "night":
        bg_col, bg_str = (0.05, 0.08, 0.16, 1.0), 0.30
        sun_col, sun_en, sun_rot = (0.62, 0.74, 1.0), 0.65, (50, -15, 120)
        fill_en = 0.20
    elif mode == "interior":
        bg_col, bg_str = (0.35, 0.32, 0.30, 1.0), 0.60
        sun_col, sun_en, sun_rot = (1.0, 0.92, 0.80), 1.2, (55, 10, -30)
        fill_en = 0.55
    else:  # day
        bg_col, bg_str = (0.74, 0.84, 0.96, 1.0), 0.85
        sun_col, sun_en, sun_rot = (1.0, 0.93, 0.82), 3.6, (46, 15, -36)
        fill_en = 0.75

    if bg:
        bg.inputs[0].default_value = bg_col
        bg.inputs[1].default_value = bg_str

    sun_data = bpy.data.lights.new("QASun", type="SUN")
    sun_data.energy = sun_en
    sun_data.color = sun_col
    sun_obj = bpy.data.objects.new("QASun", sun_data)
    scene.collection.objects.link(sun_obj)
    sun_obj.rotation_euler = tuple(math.radians(a) for a in sun_rot)

    fill_data = bpy.data.lights.new("QAFill", type="SUN")
    fill_data.energy = fill_en
    fill_data.color = (0.84, 0.90, 1.0)
    fill_obj = bpy.data.objects.new("QAFill", fill_data)
    scene.collection.objects.link(fill_obj)
    fill_obj.rotation_euler = (math.radians(55), math.radians(-10), math.radians(140))

    if mode in ("night", "dusk", "interior"):
        for idx, lpos in enumerate(lantern_centers[:16]):
            pt_data = bpy.data.lights.new(f"QALanternGlow_{idx}", type="POINT")
            pt_data.energy = 160.0 if mode in ("night", "interior") else 45.0
            pt_data.color = (1.0, 0.68, 0.34)
            pt_data.shadow_soft_size = 0.35
            pt_obj = bpy.data.objects.new(f"QALanternGlow_{idx}", pt_data)
            scene.collection.objects.link(pt_obj)
            pt_obj.location = lpos
    if interior_center is not None and mode in ("interior", "night"):
        bounce_energy = max(250.0, interior_span * interior_span * (2.5 if mode == "interior" else 1.4))
        b_data = bpy.data.lights.new("QAInteriorFill", type="POINT")
        b_data.energy = bounce_energy
        b_data.color = (1.0, 0.84, 0.66)
        b_data.shadow_soft_size = max(1.0, interior_span * 0.15)
        b_obj = bpy.data.objects.new("QAInteriorFill", b_data)
        scene.collection.objects.link(b_obj)
        b_obj.location = interior_center


def compute_focus(mode: str, lo: Vector, hi: Vector, ground_override=None, focus_override=None, *, backdrop_names=()) -> dict:
    """Pick the ground Z and aim Z. `bbox` = legacy; `auto` ignores deep voids and lone spires."""
    from bl_eval import visible_mesh_instances

    size = hi - lo
    ground = max(0.0, lo.z) if ground_override is None else ground_override
    core_h = size.z
    if mode != "bbox":
        all_tops, core_tops = [], []
        for inst, owner in visible_mesh_instances():
            top = max((inst.matrix_world @ Vector(c)).z for c in inst.object.bound_box)
            all_tops.append(top)
            if _owner_name(inst, owner) not in backdrop_names:
                core_tops.append(top)
        tops = core_tops or all_tops
        if tops:
            tops.sort()
            core_h = max(0.0, tops[min(len(tops) - 1, int(len(tops) * 0.95))] - ground)
    if focus_override is not None:
        z_mid = focus_override
    elif core_h > max(size.x, size.y) * 0.70:
        z_mid = ground + max(core_h * 0.45, 1.5)
    else:
        z_mid = ground + max(core_h * 0.35, 1.5)
    return {"mode": mode, "ground_z": round(ground, 3), "core_h": round(core_h, 3), "focus_z": round(z_mid, 3)}


def compute_scene_bbox(backdrop_names=()):
    from bl_eval import visible_mesh_instances

    xs, ys, zs = [], [], []
    core_xs, core_ys, core_zs = [], [], []
    for inst, owner in visible_mesh_instances():
        obj = inst.object
        mw = inst.matrix_world
        is_bd = _owner_name(inst, owner) in backdrop_names
        for corner in obj.bound_box:
            p = mw @ Vector(corner)
            xs.append(p.x)
            ys.append(p.y)
            zs.append(p.z)
            if not is_bd:
                core_xs.append(p.x)
                core_ys.append(p.y)
                core_zs.append(p.z)
    if not xs:
        empty = Vector((-5, -5, 0)), Vector((5, 5, 5))
        return empty, empty
    full = Vector((min(xs), min(ys), min(zs))), Vector((max(xs), max(ys), max(zs)))
    if not backdrop_names or not core_xs:
        return full, full
    core = Vector((min(core_xs), min(core_ys), min(core_zs))), Vector((max(core_xs), max(core_ys), max(core_zs)))
    return core, full


def extract_qa_overlay_targets(report_data: dict) -> dict[str, set[str]]:
    """Extract entity ID/name keys per diagnostic category from an audit_report.json payload."""
    checks = report_data.get("checks", {}) if isinstance(report_data, dict) else {}
    buckets = {category: set() for category in ("unexpected_float", "planting", "clipping", "coplanar")}

    def add(category, *keys):
        # A numeric entity ID is definitive. A repeated label cannot identify a second entity.
        for key in keys:
            if key is not None and str(key).strip():
                buckets[category].add(str(key))
                break

    grounding = checks.get("grounding") or {}
    for row in grounding.get("full_float_candidates") or []:
        if isinstance(row, dict) and not row.get("expected", False):
            add("unexpected_float", row.get("entity_id"), row.get("key"), row.get("name"))
    for row in grounding.get("planting_candidates") or []:
        if isinstance(row, dict):
            add("planting", row.get("key"), row.get("entity_id"), row.get("name"))
    for category in ("clipping", "coplanar"):
        for row in (checks.get(category) or {}).get(category + "_candidates") or []:
            if isinstance(row, dict):
                for side in ("a", "b"):
                    value = row.get(side)
                    if isinstance(value, (list, tuple)):
                        add(category, *value)
                    else:
                        add(category, value)
    return buckets


def compute_prop_pivot_check(lo_xyz: tuple[float, float, float], hi_xyz: tuple[float, float, float]) -> dict:
    """Evaluate whether a single prop's bounding box is grounded near Z=0 and centered near XY=(0,0)."""
    cx = (lo_xyz[0] + hi_xyz[0]) * 0.5
    cy = (lo_xyz[1] + hi_xyz[1]) * 0.5
    sx = hi_xyz[0] - lo_xyz[0]
    sy = hi_xyz[1] - lo_xyz[1]
    xy_off = math.hypot(cx, cy)
    tol_xy = max(0.08, max(sx, sy) * 0.12)
    return {
        "bottom_z_m": round(lo_xyz[2], 3),
        "origin_offset_xy_m": round(xy_off, 3),
        "pivot_grounded": abs(lo_xyz[2]) <= 0.05,
        "pivot_centered_xy": xy_off <= tol_xy,
    }


def _make_diagnostic_material(name: str, rgb: tuple[float, float, float], emit: float = 0.0, alpha: float = 1.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        lin = (srgb_to_linear(rgb[0]), srgb_to_linear(rgb[1]), srgb_to_linear(rgb[2]), 1.0)
        bsdf.inputs["Base Color"].default_value = lin
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.75
        if emit > 0.0 and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = lin
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emit
        if alpha < 0.999 and "Alpha" in bsdf.inputs:
            bsdf.inputs["Alpha"].default_value = alpha
            if hasattr(mat, "surface_render_method"):
                mat.surface_render_method = "DITHERED"
    return mat


def _spawn_scale_mannequin(scene, base_x: float, base_y: float, base_z: float):
    """Create a temporary non-exported translucent 1.65m human-scale silhouette."""
    mat = _make_diagnostic_material("QAScaleMannequinMat", (0.20, 0.75, 0.95), emit=0.35, alpha=0.55)
    objs = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.20, depth=1.38, location=(base_x, base_y, base_z + 0.69))
    body = bpy.context.active_object
    body.name = "__QAScaleMannequin_Body"
    body.data.materials.append(mat)
    objs.append(body)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=12, radius=0.135, location=(base_x, base_y, base_z + 1.515))
    head = bpy.context.active_object
    head.name = "__QAScaleMannequin_Head"
    head.data.materials.append(mat)
    objs.append(head)
    return objs


def _apply_qa_overlay_materials(scene, buckets: dict[str, set[str]]) -> dict[str, int]:
    """In-memory material override for QA diagnostic overlay pass (never saved to .blend)."""
    from native_appearance import clone_collection_with_materials

    mat_grey = _make_diagnostic_material("QAOverlay_Grey", (0.38, 0.38, 0.40), emit=0.0)
    palette = {
        "unexpected_float": _make_diagnostic_material("QAOverlay_Float", (0.95, 0.12, 0.12), emit=1.6),
        "clipping": _make_diagnostic_material("QAOverlay_Clip", (0.95, 0.10, 0.85), emit=1.5),
        "coplanar": _make_diagnostic_material("QAOverlay_Coplanar", (0.08, 0.90, 0.95), emit=1.4),
        "planting": _make_diagnostic_material("QAOverlay_Planting", (1.0, 0.36, 0.025), emit=1.5),
        "bbox_proxy": _make_diagnostic_material("QAOverlay_Proxy", (0.98, 0.85, 0.10), emit=1.2),
    }
    counts = {k: 0 for k in palette}

    # Legacy reports can contain only names. Discard non-unique aliases and never
    # interpret a missing numeric ID as a name.
    def labels(obj):
        return {obj.name, str(obj.get("gil_entity_name") or obj.name)}

    aliases = Counter(label for obj in scene.objects for label in labels(obj))

    def classify_obj(obj) -> str | None:
        keys = set()
        cur = obj
        is_proxy = False
        while cur is not None:
            if cur.get("miliastra_geometry_kind") == "bbox_proxy":
                is_proxy = True
            if "gil_entity_id" in cur:
                keys.add(str(cur["gil_entity_id"]))
            keys.update(label for label in labels(cur) if not label.isdecimal() and aliases[label] == 1)
            cur = cur.parent
        for cat in ("unexpected_float", "planting", "clipping", "coplanar"):
            if keys & buckets.get(cat, set()):
                return cat
        if is_proxy:
            return "bbox_proxy"
        return None

    col_cache = {}
    for obj in list(scene.objects):
        if obj.name.startswith("__QAScaleMannequin"):
            continue
        cat = classify_obj(obj)
        mat = palette[cat] if cat else mat_grey
        if cat:
            counts[cat] += 1
        if obj.type == "MESH" and obj.data is not None:
            obj.data = obj.data.copy()
            obj.data.materials.clear()
            obj.data.materials.append(mat)
        elif obj.type == "EMPTY" and obj.instance_type == "COLLECTION" and obj.instance_collection is not None:
            ic = obj.instance_collection
            ckey = (ic.name, mat.name)
            col = col_cache.get(ckey)
            if col is None:
                col = clone_collection_with_materials(ic, lambda _: mat, fallback_material=mat)
                col_cache[ckey] = col
            obj.instance_collection = col
    return counts


def load_custom_vistas(args) -> list[dict]:
    """Load custom vista cameras from --cameras or companion `<request>.vistas.json`."""
    cam_path = Path(args.cameras).resolve() if args.cameras else None
    if cam_path is None and args.request:
        cam_path = Path(str(args.request) + ".vistas.json").resolve()
    vistas = []
    if cam_path and (args.cameras or cam_path.exists()):
        try:
            data = json.loads(cam_path.read_bytes())
        except ValueError as exc:
            raise ValueError(f"{cam_path}: {exc}") from exc
        rows = data.get("vistas") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValueError(f"{cam_path}: expected a list or an object containing a 'vistas' list")
        for i, row in enumerate(rows):
            try:
                vistas.append(_parse_vista(row, i))
            except ValueError as exc:
                raise ValueError(f"{cam_path}: vistas[{i}]: {exc}") from exc
    required = set(getattr(args, "require_vista", ()))
    counts = Counter(v["name"] for v in vistas)
    missing = required - counts.keys()
    if missing:
        raise ValueError(f"Missing required vista(s): {sorted(missing)}. Check {cam_path or '--cameras / --request'}.")
    duplicates = sorted(name for name in required if counts[name] > 1)
    if duplicates:
        raise ValueError(f"{cam_path}: duplicate required vista(s): {duplicates}")
    return vistas


def _parse_vista(row, index):
    if not isinstance(row, dict):
        raise ValueError("expected a camera object")
    name = row.get("name", f"vista_{index}")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be a non-empty string")
    vista = {"name": name}
    for key in ("location", "target"):
        xyz = row.get(key)
        if not isinstance(xyz, list) or len(xyz) != 3 or not all(type(x) in (int, float) and math.isfinite(x) for x in xyz):
            raise ValueError(f"{name}: {key} must contain three finite coordinates")
        vista[key] = xyz
    if vista["location"] == vista["target"]:
        raise ValueError(f"{name}: location and target must differ")
    lens = row.get("lens", 35.0)
    if type(lens) not in (int, float) or not math.isfinite(lens) or lens <= 0:
        raise ValueError(f"{name}: lens must be finite and positive")
    vista["lens"] = lens
    return vista


def qa_overlay_coverage(report: dict) -> dict:
    checks = report["checks"]
    coverage = report.get("coverage") or {
        "complete": None, "missing": sorted({"grounding", "clipping", "coplanar"} - checks.keys()),
        "truncated": None,
    }
    return {
        **coverage,
        "total_candidate_counts": {
            key: checks[key].get("total_candidate_count")
            for key in ("grounding", "clipping", "coplanar") if key in checks
        },
    }


def _render_settings(scene, args):
    render = scene.render
    image = render.image_settings
    color = scene if image.color_management == "FOLLOW_SCENE" else image
    view = color.view_settings
    bg = scene.world.node_tree.nodes.get("Background") if scene.world.node_tree else None
    lights = []
    for obj in scene.objects:
        if obj.type != "LIGHT" or obj.hide_render:
            continue
        light = obj.data
        record = {"type": light.type, "color": list(light.color), "energy": light.energy,
                  "matrix": [list(row) for row in obj.matrix_world]}
        for key in ("use_shadow", "angle", "shadow_soft_size", "shape", "size", "size_y",
                    "spread", "spot_size", "spot_blend"):
            if hasattr(light, key):
                record[key] = getattr(light, key)
        lights.append(record)
    return {
        "resolution": [render.resolution_x, render.resolution_y],
        "pixel_aspect": [render.pixel_aspect_x, render.pixel_aspect_y],
        "engine": args.engine, "device": args.device if args.engine == "cycles" else "gpu",
        "samples": scene.cycles.samples if args.engine == "cycles" else scene.eevee.taa_render_samples,
        "lighting": args.lighting, "lights": lights,
        "background": [list(bg.inputs[0].default_value), bg.inputs[1].default_value] if bg else list(scene.world.color),
        "exposure": view.exposure,
        "color_management": {"view_transform": view.view_transform, "look": view.look, "gamma": view.gamma,
                             "display_device": color.display_settings.display_device},
        "color_mode": image.color_mode, "color_depth": image.color_depth,
        "film_transparent": render.film_transparent, "use_alpha": not args.no_alpha,
        "frame": scene.frame_current, "blender": bpy.app.version_string,
    }


def main():
    args = parse_args()
    out_dir = Path(args.out_dir).resolve()
    manifest_path = out_dir / "render_manifest.json"
    sources = scene_inputs(args.blend, args.request, args.cameras, args.qa_overlay)
    validate_outputs(sources, [(manifest_path, (".json",))])
    # A failed rerun must not leave the previous run's manifest next to partial new output.
    manifest_path.unlink(missing_ok=True)
    blend_p = Path(args.blend).resolve()
    if not blend_p.is_file():
        print(f"ERROR: .blend not found: {blend_p}", file=sys.stderr)
        sys.exit(2)

    try:
        vistas = load_custom_vistas(args)
        if args.qa_overlay:
            report = json.loads(Path(args.qa_overlay).read_bytes())
            if not isinstance(report, dict) or not isinstance(report.get("checks"), dict):
                raise ValueError(f"{args.qa_overlay}: expected an audit report with checks")
            coverage = qa_overlay_coverage(report)
            if not coverage["complete"] or coverage["truncated"]:
                print(f"WARNING: incomplete, unknown or truncated QA coverage: {coverage}", file=sys.stderr)
            buckets = extract_qa_overlay_targets(report)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    out_dir.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.open_mainfile(filepath=str(blend_p))
    scene = bpy.context.scene

    colored, semi_applied, native_colored = 0, 0, 0
    if args.request:
        req_p = Path(args.request).resolve()
        if not req_p.is_file():
            print(f"ERROR: .request not found: {req_p}", file=sys.stderr)
            sys.exit(2)
        colored, semi_applied, native_colored = apply_request_colors(req_p, use_alpha=not args.no_alpha)

    bpy.context.view_layer.update()
    prefixes = tuple(p.strip().casefold() for p in args.backdrop_prefix.split(",") if p.strip())
    backdrop_names = {obj.name for obj in scene.objects
                      if _is_backdrop_name(str(obj.get("gil_entity_name") or obj.name), prefixes)}
    frame_excluded = backdrop_names if args.preset != "prop" else set()
    (lo, hi), full_bounds = compute_scene_bbox(frame_excluded)
    center = (lo + hi) * 0.5
    size = hi - lo
    span = max(size.x, size.y, 4.0)
    focus = compute_focus(args.focus, lo, hi, args.ground_z, args.focus_z, backdrop_names=frame_excluded)
    z_floor = focus["ground_z"]
    z_mid = focus["focus_z"]
    core_h = focus["core_h"]

    v_span = max(core_h, size.z * 0.90)
    fit_span = max(span, v_span * 2.05)

    bvh, face_names, lantern_centers = build_scene_bvh(hidden_names=backdrop_names if args.hide_backdrop else ())

    # Probe walkable elevated deck Z (e.g., cliff boardwalks over water) without lifting normal courtyard cottages
    eye_base_z = z_floor
    if args.ground_z is None and bvh is not None:
        down = Vector((0.0, 0.0, -1.0))
        front_pt = Vector((center.x, lo.y + size.y * 0.16, hi.z + 1.0))
        f_hit, _, f_idx, _ = bvh.ray_cast(front_pt, down, (hi.z + 1.0) - z_floor + 2.0)
        f_owner = (face_names[f_idx] if f_idx is not None and f_idx < len(face_names) else "").lower()
        front_is_water_or_void = (f_hit is None) or (f_hit.z <= z_floor + 0.25 and any(k in f_owner for k in ("水", "海", "湖", "潭", "water", "sea", "lake")))
        if front_is_water_or_void:
            deck_hits = []
            deck_kws = ("栈道", "观景", "桥", "平台", "台基", "阶", "deck", "boardwalk", "bridge", "terrace", "platform", "pier")
            for dx in (-0.15, 0.0, 0.15):
                for dy in (0.25, 0.38, 0.48):
                    cur_origin = Vector((center.x + dx * size.x, lo.y + dy * size.y, hi.z + 1.0))
                    for _ in range(12):
                        hit_loc, norm, fidx, _ = bvh.ray_cast(cur_origin, down, (hi.z + 1.0) - z_floor)
                        if hit_loc is None:
                            break
                        owner = (face_names[fidx] if fidx is not None and fidx < len(face_names) else "").lower()
                        if (
                            norm.z > 0.75
                            and (z_floor + 1.2 <= hit_loc.z <= z_floor + core_h * 0.65)
                            and not any(k in owner for k in FOLIAGE_ROOF_KEYWORDS)
                            and any(k in owner for k in deck_kws)
                        ):
                            deck_hits.append(hit_loc.z)
                            break
                        cur_origin = hit_loc + Vector((0.0, 0.0, -0.02))
            if deck_hits:
                deck_hits.sort()
                eye_base_z = deck_hits[len(deck_hits) // 2]

    eye_back = max(2.5, v_span * 2.15 - size.y * 0.5, size.x * 1.15 - size.y * 0.5)
    if eye_base_z > z_floor + 1.0:
        eye_tgt_z = eye_base_z + args.eye_height - 0.15
    else:
        eye_tgt_z = eye_base_z + min(max(v_span * 0.45, 1.8), max(v_span * 0.52, 2.8))
    top_h = hi.z + max(size.x * 1.15, size.y * 1.65, 6.0)

    if args.engine == "cycles":
        scene.render.engine = "CYCLES"
        if hasattr(scene, "cycles"):
            scene.cycles.device = "CPU" if args.device == "cpu" else "GPU"
            scene.cycles.samples = 32
            if hasattr(scene.cycles, "use_denoising"):
                scene.cycles.use_denoising = True
    else:
        scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.use_border = False
    scene.render.use_multiview = False
    scene.render.use_file_extension = True
    scene.render.image_settings.file_format = "PNG"
    interior_center = Vector((center.x, center.y, z_mid)) if (args.lighting == "interior" or bool(args.hide_cutaway)) else None
    setup_lighting(scene, args.lighting, lantern_centers, interior_center=interior_center, interior_span=span)

    cam_data = bpy.data.cameras.new("QACam")
    cam_obj = bpy.data.objects.new("QACam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    pivot_check = None
    if args.preset == "prop":
        max_dim = max(size.x, size.y, size.z, 0.4)
        dist = max_dim * 2.15
        views = [
            ("01_prop_34_hero.png", Vector((center.x + dist * 0.68, center.y - dist * 0.72, center.z + dist * 0.48)), center, 45.0),
            ("02_prop_front.png", Vector((center.x, center.y - dist, center.z)), center, 45.0),
            ("03_prop_side.png", Vector((center.x + dist, center.y, center.z)), center, 45.0),
            ("04_prop_back.png", Vector((center.x, center.y + dist, center.z)), center, 45.0),
            ("05_prop_bottom.png", Vector((center.x + dist * 0.35, center.y - dist * 0.45, lo.z - dist * 0.85)), center, 45.0),
        ]
        pivot_check = compute_prop_pivot_check((lo.x, lo.y, lo.z), (hi.x, hi.y, hi.z))
    else:
        views = [
            ("01_overview_34.png", Vector((center.x + fit_span * 0.80, center.y - fit_span * 0.90, z_floor + fit_span * 0.62)), Vector((center.x, center.y, z_mid)), 32.0),
            ("02_front_eye_level.png", Vector((center.x, lo.y - eye_back, eye_base_z + args.eye_height)), Vector((center.x, center.y, eye_tgt_z)), 38.0),
            ("03_rear_side_34.png", Vector((center.x - fit_span * 0.78, center.y + fit_span * 0.80, z_floor + fit_span * 0.52)), Vector((center.x, center.y, z_mid)), 34.0),
            ("04_closeup_entry.png", Vector((center.x + fit_span * 0.32, lo.y - max(1.8, fit_span * 0.28), eye_base_z + args.eye_height + 0.75)), Vector((center.x, center.y - size.y * 0.05, eye_base_z + min(max(v_span * 0.42, 2.0), 3.6))), 38.0),
            ("05_top_down.png", Vector((center.x, center.y - 0.05, top_h)), Vector((center.x, center.y, z_floor)), 35.0),
        ]

    mannequin_objs = []
    if args.scale_mannequin:
        mx = center.x - min(max(size.x * 0.16, 0.9), 2.2)
        my = lo.y - min(max(eye_back * 0.30, 0.8), 2.5)
        mannequin_objs = _spawn_scale_mannequin(scene, mx, my, eye_base_z)

    cutaway_kws = [k.strip().lower() for k in (args.hide_cutaway or "").split(",") if k.strip()]
    cutaway_objs = []
    if cutaway_kws:
        for obj in bpy.context.scene.objects:
            lname = (str(obj.get("gil_entity_name") or "") + " " + obj.name).lower()
            if any(k in lname for k in cutaway_kws):
                cutaway_objs.append((obj, obj.hide_render))

    backdrop_objs = []
    if args.hide_backdrop:
        for obj in bpy.context.scene.objects:
            if obj.name in backdrop_names:
                backdrop_objs.append((obj, obj.hide_render))

    rendered = []
    records = []

    def render_view(kind, fname, loc, tgt, lens, *, name=None, cutaway=False, mannequin=False):
        configure_camera_depth(cam_data, loc, *full_bounds)
        cam_data.lens = lens
        cam_obj.location = loc
        cam_obj.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        path = out_dir / fname
        validate_outputs(sources, [(path, (".png",))])
        scene.render.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError(f"Render cancelled: {path}")
        records.append({
            "kind": kind, "name": name or path.stem, "file": fname,
            "location": list(cam_obj.location), "target": list(tgt), "lens": cam_data.lens,
            "clip_end": cam_data.clip_end,
            "cutaway": cutaway_kws if cutaway else [],
            "hide_backdrop": args.hide_backdrop and kind in ("standard", "prop"),
            "scale_mannequin": mannequin and args.scale_mannequin,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        })
        rendered.append(str(path))

    sightline_adjustments = []
    for fname, loc, tgt, lens in views:
        hide_now = bool(cutaway_objs) and fname in ("01_overview_34.png", "05_top_down.png")
        for obj, orig_hide in cutaway_objs:
            obj.hide_render = True if hide_now else orig_hide
        for obj, orig_hide in backdrop_objs:
            obj.hide_render = True
        show_mannequin = fname in ("02_front_eye_level.png", "04_closeup_entry.png", "02_prop_front.png")
        for mobj in mannequin_objs:
            mobj.hide_render = not show_mannequin
        final_loc = loc
        if not args.no_sightline_adjust and args.preset != "prop" and fname != "05_top_down.png":
            final_loc, adj = adjust_camera_sightline(bvh, face_names, loc, tgt, fit_span, fname)
            if adj:
                sightline_adjustments.append(adj)
        render_view(args.preset, fname, final_loc, tgt, lens, cutaway=hide_now, mannequin=show_mannequin)
    for obj, orig_hide in cutaway_objs:
        obj.hide_render = orig_hide
    for obj, orig_hide in backdrop_objs:
        obj.hide_render = orig_hide
    for mobj in mannequin_objs:
        mobj.hide_render = True

    used_vista_names = set()
    for idx, vista in enumerate(vistas):
        raw_name = vista["name"]
        safe = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", raw_name).strip("_") or f"vista_{idx}"
        stem = f"vista_{safe}"
        fname = f"{stem}.png"
        suffix = 2
        while fname.casefold() in used_vista_names:
            fname = f"{stem}_{suffix}.png"
            suffix += 1
        used_vista_names.add(fname.casefold())
        render_view("vista", fname, Vector(vista["location"]), Vector(vista["target"]), vista["lens"], name=raw_name)

    if args.qa_overlay:
        qa_overlay_counts = _apply_qa_overlay_materials(scene, buckets)
        ov_views = [
            ("qa_overlay_overview.png", Vector((center.x + fit_span * 0.80, center.y - fit_span * 0.90, z_floor + fit_span * 0.62)), Vector((center.x, center.y, z_mid)), 32.0),
            ("qa_overlay_top.png", Vector((center.x, center.y - 0.05, top_h)), Vector((center.x, center.y, z_floor)), 35.0),
        ]
        for obj, orig_hide in cutaway_objs:
            obj.hide_render = True
        for fname, loc, tgt, lens in ov_views:
            render_view("overlay", fname, loc, tgt, lens, cutaway=bool(cutaway_objs))
        for obj, orig_hide in cutaway_objs:
            obj.hide_render = orig_hide

    manifest = {"version": 1, "settings": _render_settings(scene, args), "views": records}
    summary = {
        "manifest": str(manifest_path),
        "out_dir": str(out_dir),
        "preset": args.preset,
        "engine": args.engine,
        "device": args.device,
        "colored_applied": colored,
        "native_color_applied": native_colored,
        "semi_transparent_applied": semi_applied,
        "focus": focus,
        "backdrop_prefixes": prefixes,
        "backdrop_objects": len(backdrop_names),
        "lighting": args.lighting,
        "scale_mannequin": bool(args.scale_mannequin),
        "sightline_adjustments": sightline_adjustments,
        "custom_vistas_rendered": len(vistas),
        "bbox_size_m": [round(size.x, 2), round(size.y, 2), round(size.z, 2)],
        "files": rendered,
    }
    if pivot_check is not None:
        summary["pivot_check"] = pivot_check
    if args.qa_overlay:
        manifest["qa_overlay_coverage"] = summary["qa_overlay_coverage"] = coverage
        manifest["qa_overlay_counts"] = summary["qa_overlay_counts"] = qa_overlay_counts
        summary["qa_overlay_files"] = [str(out_dir / v["file"]) for v in records if v["kind"] == "overlay"]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RENDER_PREVIEW_SUMMARY=" + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

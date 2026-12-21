#!/usr/bin/env python3
"""Isolated cold-start single-object smoke test for Miliastra 3D modeling.

Modes:
  - primitive-json : local JSON self-check plus static, prefab and grouped .gia export
  - blender-basic  : headless Blender SE(3) parent-child matrix, color, and .blend save/reopen check
  - blender-ugc    : blender-basic PLUS miliastra_ugc API checks and a populated prefab catalog
  - auto           : chooses plugin-free blender-basic with supported Blender, else primitive-json
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from doctor import CATALOG_NAME, catalog_help, find_blender, find_miliastra_assets, probe_blender_version, read_prefabs
from export_gia import export_request_to_gia


def run_primitive_smoke(tmp_dir: Path) -> dict:
    sample = {
        "schema": "miliastra-smoke-primitive/v1",
        "coordinate_system": "Y-up",
        "components": [
            {
                "id": "smoke_asymmetric_block_01",
                "shape": "cube",
                "position": [1.25, 2.50, -3.75],
                "rotation_deg": [15.0, 32.5, -10.0],
                "scale": [1.80, 0.65, 2.40],
                "color": "#4A90D9",
            }
        ],
    }
    out_file = tmp_dir / "components.json"
    out_file.write_text(json.dumps(sample, indent=2), encoding="utf-8")
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    comp = loaded["components"][0]
    pos_err = max(abs(a - b) for a, b in zip(comp["position"], sample["components"][0]["position"]))
    rot_err = max(abs(a - b) for a, b in zip(comp["rotation_deg"], sample["components"][0]["rotation_deg"]))
    scl_err = max(abs(a - b) for a, b in zip(comp["scale"], sample["components"][0]["scale"]))
    ok = (
        isinstance(loaded.get("components"), list)
        and len(loaded["components"]) == 1
        and all(len(comp[k]) == 3 for k in ("position", "rotation_deg", "scale"))
        and all(v > 0 for v in comp["scale"])
        and comp["color"].startswith("#")
        and len(comp["color"]) == 7
        and max(pos_err, rot_err, scl_err) < 1e-9
    )
    gia_file = tmp_dir / "smoke_primitive.gia"
    gia_res = export_request_to_gia(loaded, gia_file)
    ver = gia_res["verification"]
    gia_ok = bool(
        gia_res.get("backend") == "static"
        and ver["passed"] and ver["entity_count"] == 1
        and ver["primary_count"] == 1 and ver["decoration_count"] == 0
        and gia_file.is_file()
        and gia_file.stat().st_size > 24
    )
    grouped_res = export_request_to_gia(loaded, tmp_dir / "smoke_grouped.gia", backend="grouped")
    grouped_ver = grouped_res["verification"]
    grouped_ok = bool(grouped_res.get("backend") == "grouped" and grouped_ver["passed"]
                      and grouped_ver["primary_count"] == 1 and grouped_ver["decoration_count"] == 1)
    prefab_res = export_request_to_gia({**loaded, "asset_kind": "prop"}, tmp_dir / "smoke_prefab.gia")
    prefab_ver = prefab_res["verification"]
    prefab_ok = (prefab_res["backend"] == "prefab" and prefab_ver["passed"]
                 and prefab_ver["prefab_count"] == 1 and prefab_ver["decoration_count"] == 1)
    all_ok = ok and gia_ok and grouped_ok and prefab_ok
    tiers = []
    if ok:
        tiers.append("T1_local_json_serialization_selfcheck")
    if gia_ok:
        tiers.extend(["T2_static_gia_binary_export", "T3_static_gia_wire_readback"])
    if grouped_ok:
        tiers.extend(["T2_grouped_gia_compatibility_export", "T3_grouped_gia_wire_readback"])
    if prefab_ok:
        tiers.extend(["T2_prefab_gia_binary_export", "T3_prefab_gia_wire_readback"])
    return {
        "mode": "primitive-json",
        "passed": all_ok,
        "verified_tiers": tiers,
        "unverified_tiers": [],
        "checks": {
            "max_numeric_err": max(pos_err, rot_err, scl_err),
            "color": comp["color"],
            "gia_backend": gia_res.get("backend"),
            "gia_bytes": gia_res["verification"]["container"]["file_size"],
            "gia_wire_ok": gia_ok,
            "grouped_compatibility_ok": grouped_ok,
            "prefab_auto_export_ok": prefab_ok,
        },
        "warnings": [],
    }


def run_blender_smoke(tmp_dir: Path, mode: str, blender_bin: str, library: str | None, host_dir: str | None) -> dict:
    require_ugc = mode == "blender-ugc"
    catalog_count = None
    lib_root = host_root = None
    if require_ugc:
        lib_root, host_root = find_miliastra_assets(library, host_dir)
        try:
            if not lib_root:
                raise ValueError(catalog_help(library))
            if not (Path(lib_root) / CATALOG_NAME).is_file():
                raise ValueError("XingGou uses --mode blender-basic. Use doctor.py for GLB previews.")
            prefabs = read_prefabs(Path(lib_root) / CATALOG_NAME)
            catalog_count = len(prefabs)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {"mode": mode, "passed": False, "errors": [f"Prefab catalog check failed: {exc}"]}
    script = tmp_dir / "blender_smoke_probe.py"
    blend_out = tmp_dir / "smoke_test.blend"
    script.write_text(
        f"""
import json, math, os, sys
import bpy
from mathutils import Euler, Matrix

sys.dont_write_bytecode = True
host = {host_root!r}
lib = {lib_root!r}
require_ugc = {require_ugc!r}
if lib:
    os.environ["MILIASTRA_ASSET_LIBRARY_ROOT"] = lib
if host and host not in sys.path:
    sys.path.insert(0, host)

res = {{"tiers": [], "checks": {{}}, "warnings": [], "errors": []}}

# 1. Parent-child asymmetric SE(3) matrix (rotated + translated parent) + material color
bpy.ops.wm.read_factory_settings(use_empty=True)
parent = bpy.data.objects.new("SmokeHost", None)
bpy.context.scene.collection.objects.link(parent)
parent.matrix_world = (
    Matrix.Translation((23.4, -13.6, 4.2))
    @ Euler((math.radians(12.0), math.radians(-8.0), math.radians(25.0)), "XYZ").to_matrix().to_4x4()
)

mesh = bpy.data.meshes.new("SmokeBoxMesh")
mesh.from_pydata(
    [(-0.5,-0.5,-0.5),(0.5,-0.5,-0.5),(0.5,0.5,-0.5),(-0.5,0.5,-0.5),
     (-0.5,-0.5,0.5),(0.5,-0.5,0.5),(0.5,0.5,0.5),(-0.5,0.5,0.5)],
    [],
    [(0,1,2,3),(4,5,6,7),(0,1,5,4),(2,3,7,6),(1,2,6,5),(0,3,7,4)]
)
child = bpy.data.objects.new("SmokeAsymmetricBlock", mesh)
bpy.context.scene.collection.objects.link(child)
child.parent = parent

target_rgba = (0.290, 0.565, 0.851, 1.0)
mat = bpy.data.materials.new("SmokeColorMat")
mat.use_nodes = True
bsdf = mat.node_tree.nodes.get("Principled BSDF")
if bsdf:
    bsdf.inputs["Base Color"].default_value = target_rgba
child.data.materials.append(mat)
child["smoke_color_hex"] = "#4A90D9"

target_world = (
    Matrix.Translation((24.65, -17.35, 6.70))
    @ Euler((math.radians(15.0), math.radians(-10.0), math.radians(32.5)), "XYZ").to_matrix().to_4x4()
    @ Matrix.Diagonal((1.80, 2.40, 0.65, 1.0))
)
child.matrix_basis = parent.matrix_world.inverted() @ target_world
bpy.context.view_layer.update()

# Save and reopen .blend, then verify full world pos/quat/scale + color persistence
bpy.ops.wm.save_as_mainfile(filepath={str(blend_out)!r})
bpy.ops.wm.open_mainfile(filepath={str(blend_out)!r})
re_child = bpy.data.objects["SmokeAsymmetricBlock"]
re_mw = re_child.matrix_world
re_pos_err = (re_mw.translation - target_world.translation).length
re_rot_dot = abs(re_mw.to_quaternion().dot(target_world.to_quaternion()))
re_scl_err = (re_mw.to_scale() - target_world.to_scale()).length
re_mat = re_child.data.materials[0]
re_bsdf = re_mat.node_tree.nodes.get("Principled BSDF") if re_mat and re_mat.use_nodes else None
re_rgba = tuple(re_bsdf.inputs["Base Color"].default_value) if re_bsdf else (0, 0, 0, 0)
re_col_err = max(abs(a - b) for a, b in zip(re_rgba, target_rgba))
re_hex_ok = re_child.get("smoke_color_hex") == "#4A90D9"

res["checks"].update({{
    "reopen_world_pos_err": round(re_pos_err, 8),
    "reopen_world_rot_dot": round(re_rot_dot, 8),
    "reopen_world_scl_err": round(re_scl_err, 8),
    "reopen_color_rgba_err": round(re_col_err, 8),
    "reopen_color_hex_ok": re_hex_ok,
}})

t1_ok = re_pos_err < 1e-5 and re_rot_dot > 0.999999 and re_scl_err < 1e-5 and re_col_err < 1e-4 and re_hex_ok
if t1_ok:
    res["tiers"].append("T1_blender_se3_parent_color_save_reopen")
else:
    res["errors"].append("Blender SE(3) parent transform or color persistence exceeded tolerance.")

# 2. Explicit add-on compatibility check
ugc_ok = False
if require_ugc:
    try:
        import miliastra_ugc
        if not hasattr(bpy.types.Scene, "miliastra_ugc") and hasattr(miliastra_ugc, "register"):
            miliastra_ugc.register()
        res["checks"]["miliastra_ugc_loaded"] = True
        runtime = getattr(miliastra_ugc, "runtime", None)
        res["checks"]["payload_api_present"] = bool(runtime and hasattr(runtime, "build_gia_export_payload"))
        try:
            from miliastra_ugc.rotation import blender_rotation_to_gil
            gil_rot = blender_rotation_to_gil(tuple(re_child.rotation_euler))
            res["checks"]["rotation_converter_ok"] = (
                isinstance(gil_rot, dict)
                and all(k in gil_rot and isinstance(gil_rot[k], (int, float)) for k in ("x", "y", "z"))
            )
        except Exception as exc:
            res["checks"]["rotation_converter_ok"] = False
            res["warnings"].append(f"rotation_converter_check: {{exc}}")
        ugc_ok = bool(res["checks"]["payload_api_present"] and res["checks"]["rotation_converter_ok"])
        if ugc_ok:
            res["tiers"].append("T2_miliastra_ugc_plugin_loadable")
        else:
            res["errors"].append("Check the miliastra_ugc payload and rotation API results.")
    except Exception as exc:
        res["checks"]["miliastra_ugc_loaded"] = False
        res["errors"].append(f"miliastra_ugc_unavailable: {{exc}}")

res["passed"] = bool(t1_ok and (ugc_ok if require_ugc else True))
print("SMOKE_RESULT=" + json.dumps(res, ensure_ascii=False))
""",
        encoding="utf-8",
    )
    env = os.environ.copy()
    if lib_root:
        env["MILIASTRA_ASSET_LIBRARY_ROOT"] = lib_root
    proc = subprocess.run(
        [blender_bin, "--factory-startup", "--background", "--disable-autoexec", "--python-exit-code", "1",
         "--python", str(script)], capture_output=True, text=True, timeout=60, env=env,
    )
    for line in proc.stdout.splitlines():
        if proc.returncode == 0 and line.startswith("SMOKE_RESULT="):
            data = json.loads(line.split("=", 1)[1])
            if require_ugc:
                data["checks"]["catalog_prefabs"] = catalog_count
            gia_file = tmp_dir / "smoke_blender.gia"
            sample_req = {
                "entities": [
                    {
                        "entity_id": 1078400001,
                        "prefab_id": 10009001,
                        "name": "SmokeAsymmetricBlock",
                        "position": {"x": 24.65, "y": 6.70, "z": -17.35},
                        "rotation": {"x": 15.0, "y": 32.5, "z": -10.0},
                        "scale": {"x": 1.80, "y": 0.65, "z": 2.40},
                        "appearance": {
                            "custom_color_enabled": True,
                            "color_rgb": 0x4A90D9,
                            "color_argb": 0xFF4A90D9,
                            "opacity": 100.0,
                            "blend_mode": 6700,
                        },
                    }
                ]
            }
            # Verify plugin-free scene_builder.build_and_save -> extract -> static and grouped .gia.
            snap_blend = tmp_dir / "smoke_snapshot.blend"
            snap_req = tmp_dir / "smoke_snapshot.request"
            snap_prep = tmp_dir / "prep_snapshot.py"
            snap_prep.write_text(
                f"""
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, {str(Path(__file__).resolve().parent)!r})
from scene_builder import MiliastraSceneBuilder, build_and_save
b = MiliastraSceneBuilder("SmokePluginFree")
b.add_entity(
    "prop", 10009001, "SmokeAsymmetricBlock",
    24.65, -17.35, 6.70, sx=1.80, sy=2.40, sz=0.65,
    rx=15.0, ry=32.5, rz=-10.0,
    color=[0.290, 0.565, 0.851, 1.0], opacity=82.0,
)
summary = build_and_save(b, blend_path={str(snap_blend)!r}, request_path={str(snap_req)!r})
assert summary["plugin_loaded"] is False, f"Plugin unexpectedly loaded: {{summary}}"
""",
                encoding="utf-8",
            )
            subprocess.run([blender_bin, "--factory-startup", "--background", "--disable-autoexec", "--python-exit-code", "1", "--python", str(snap_prep)], capture_output=True, text=True, timeout=60, check=True)
            from export_gia import _extract_request_from_blend
            extracted_doc = _extract_request_from_blend(
                snap_blend,
                blender_bin=blender_bin,
                use_plugin=False,
                allow_unverified_appearance=True,
            )
            gia_res = export_request_to_gia(extracted_doc, gia_file)
            ver = gia_res["verification"]
            gia_ok = bool(
                gia_res.get("backend") == "static"
                and ver["passed"] and ver["entity_count"] == 1
                and ver["primary_count"] == 1 and ver["decoration_count"] == 0
                and gia_file.is_file()
            )
            grouped_res = export_request_to_gia(extracted_doc, tmp_dir / "smoke_blender_grouped.gia", backend="grouped")
            grouped_ver = grouped_res["verification"]
            grouped_ok = bool(grouped_res.get("backend") == "grouped" and grouped_ver["passed"]
                              and grouped_ver["primary_count"] == 1 and grouped_ver["decoration_count"] == 1)
            tiers = list(data["tiers"])
            if gia_ok:
                tiers.extend(["T2_plugin_free_blend_extract", "T2_static_gia_binary_export", "T3_static_gia_wire_readback"])
            else:
                data["errors"].append("Static .gia export wire round-trip failed.")
            if grouped_ok:
                tiers.extend(["T2_grouped_gia_compatibility_export", "T3_grouped_gia_wire_readback"])
            else:
                data["errors"].append("Grouped compatibility export wire round-trip failed.")
            data["checks"]["gia_backend"] = gia_res.get("backend")
            data["checks"]["plugin_free_blend_extract_ok"] = len(extracted_doc.get("entities", [])) == 1
            data["checks"]["local_gia_bytes"] = gia_res["verification"]["container"]["file_size"]
            data["checks"]["local_gia_wire_ok"] = gia_ok
            data["checks"]["grouped_compatibility_ok"] = grouped_ok
            return {
                "mode": mode,
                "passed": bool(data.get("passed") and gia_ok and grouped_ok),
                "verified_tiers": tiers,
                "unverified_tiers": [],
                "checks": data["checks"],
                "warnings": data["warnings"],
                "errors": data["errors"],
            }
    return {
        "mode": mode,
        "passed": False,
        "errors": [(proc.stderr or proc.stdout)[-500:].strip()],
    }


def main():
    ap = argparse.ArgumentParser(description="Single-object cold-start smoke test.")
    ap.add_argument("--mode", choices=("auto", "primitive-json", "blender-basic", "blender-ugc"), default="auto")
    ap.add_argument("--blender", help="Path to Blender executable")
    ap.add_argument("--library", help="Catalog file, containing library directory or YuanxingTools installation for blender-ugc")
    ap.add_argument("--host-dir", help="Path to resources/host containing miliastra_ugc")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    mode = args.mode
    blender_bin = None if mode == "primitive-json" else find_blender(args.blender)
    if blender_bin:
        status, version = probe_blender_version(blender_bin)
        if status != "verified":
            if mode != "auto" or args.blender or os.environ.get("BLENDER_BIN"):
                ap.error(f"Unsupported Blender executable: {version}")
            blender_bin = None
    if mode == "auto":
        mode = "blender-basic" if blender_bin else "primitive-json"

    with tempfile.TemporaryDirectory(prefix="miliastra_smoke_") as td:
        tmp = Path(td)
        if mode == "primitive-json":
            res = run_primitive_smoke(tmp)
        else:
            if not blender_bin:
                print(f"ERROR: --mode {mode} requested but Blender was not found.", file=sys.stderr)
                sys.exit(2)
            res = run_blender_smoke(tmp, mode, blender_bin, args.library, args.host_dir)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"=== Smoke Test ({res['mode']}) : {'PASS' if res.get('passed') else 'FAIL'} ===")
        print("Verified  :", ", ".join(res.get("verified_tiers", [])) or "none")
        if res.get("unverified_tiers"):
            print("Unverified:", ", ".join(res["unverified_tiers"]))
        if res.get("checks"):
            for k, v in res["checks"].items():
                print(f"  {k}: {v}")
        if res.get("warnings"):
            print("Warnings  :", "; ".join(res["warnings"]))
        if res.get("errors"):
            print("Errors    :", "; ".join(res["errors"]))

    sys.exit(0 if res.get("passed") else 1)


if __name__ == "__main__":
    main()

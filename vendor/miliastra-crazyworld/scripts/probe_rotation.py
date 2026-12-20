#!/usr/bin/env python3
"""Empirically verify GIL rotation -> Blender orientation and the yaw formulas. Run inside Blender.

  blender --background --python scripts/probe_rotation.py                    # self-test of the yaw formulas
  blender --background --python scripts/probe_rotation.py -- --prefab 20001254 --scale 1,1,1

Self-test: for yaw in a sweep it places a long box (local X axis) and an rx=90 thin cylinder (disc normal),
measures their principal axis headings from the evaluated mesh (PCA, mod 180 deg) and compares with
`heading_to_yaw` predictions. Exit code 1 on mismatch (> --tol deg). With --prefab it also prints the
heading/elevation of the prefab's three principal axes at rx=0 and rx=90 so unknown prefabs can be oriented.
Prints  ROTPROBE=<json>.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import numpy as np  # noqa: E402

from bl_eval import entity_vertices  # noqa: E402
from scene_builder import (  # noqa: E402
    LOCAL_X, P_BOX, P_CYL, RX90_DISC, MiliastraSceneBuilder, build_and_save, heading_to_yaw,
)

YAWS = (0.0, 30.0, 90.0, -45.0, 150.0)


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prefab", type=int, help="Extra prefab to characterise")
    ap.add_argument("--scale", default="1,1,1", help="sx,sy,sz (Blender X, Y, Z-up) for --prefab")
    ap.add_argument("--tol", type=float, default=2.0, help="Allowed heading error in degrees")
    return ap.parse_args(argv)


def axes_of(verts):
    """Principal axes (largest->smallest extent) as (heading_deg mod 180, elevation_deg, extent)."""
    pts = np.array([[v.x, v.y, v.z] for v in verts])
    pts -= pts.mean(axis=0)
    vals, vecs = np.linalg.eigh(np.cov(pts.T))
    out = []
    for k in np.argsort(vals)[::-1]:
        d = vecs[:, k]
        out.append({
            "heading": round(math.degrees(math.atan2(d[1], d[0])) % 180.0, 2),
            "elevation": round(abs(math.degrees(math.asin(max(-1.0, min(1.0, abs(d[2])))))), 2),
            "extent": round(float(np.ptp(pts @ d)), 3),
        })
    return out


def ang_err(a, b):
    d = abs((a - b) % 180.0)
    return min(d, 180.0 - d)


def main():
    args = parse_args()
    sx, sy, sz = (float(v) for v in args.scale.split(","))
    b = MiliastraSceneBuilder("rotprobe")
    cases = []  # (name, kind, rx, yaw, predicted_heading)
    x = 0.0
    for yaw in YAWS:
        # long box: local X -> heading = LOCAL_X - yaw (mod 180)
        b.add_entity("probe", P_BOX, f"box_y{yaw:g}", x, 0.0, 3.0, 6.0, 0.4, 0.4, ry=yaw, color=[0.8, 0.3, 0.3, 1])
        cases.append((f"box_y{yaw:g}", "box_long_axis", 0.0, yaw, (LOCAL_X - yaw) % 180.0, 0))
        x += 12.0
        # rx=90 thin disc: normal heading = RX90_DISC - yaw (mod 180); thin axis is the SMALLEST extent (index 2)
        b.add_entity("probe", P_CYL, f"disc_y{yaw:g}", x, 0.0, 3.0, 4.0, 4.0, 0.3, rx=90.0, ry=yaw, color=[0.3, 0.3, 0.8, 1])
        cases.append((f"disc_y{yaw:g}", "disc_normal_rx90", 90.0, yaw, (RX90_DISC - yaw) % 180.0, 2))
        x += 12.0
    if args.prefab:
        for rx in (0.0, 90.0):
            b.add_entity("probe", args.prefab, f"user_rx{rx:g}", x, 0.0, 6.0, sx, sy, sz, rx=rx)
            cases.append((f"user_rx{rx:g}", "user", rx, 0.0, None, None))
            x += 16.0

    with tempfile.TemporaryDirectory() as td:
        summary = build_and_save(b, blend_path=Path(td) / "p.blend", request_path=Path(td) / "p.request", budget=200)
    import bpy
    bpy.context.view_layer.update()
    verts = entity_vertices()
    name_to_key = {o.name: str(o["gil_entity_id"]) for o in bpy.data.objects if "gil_entity_id" in o}

    rows, failed = [], 0
    for name, kind, rx, yaw, pred, axis_idx in cases:
        v = verts.get(name_to_key.get(name, ""))
        if not v:
            rows.append({"name": name, "error": "no mesh"})
            failed += 1
            continue
        ax = axes_of(v)
        row = {"name": name, "kind": kind, "rx": rx, "yaw": yaw, "axes": ax}
        if pred is not None:
            meas = ax[axis_idx]["heading"]
            row.update(predicted_heading=round(pred, 2), measured_heading=meas, err=round(ang_err(pred, meas), 2))
            row["ok"] = row["err"] <= args.tol
            failed += 0 if row["ok"] else 1
        rows.append(row)
    print("ROTPROBE=" + json.dumps({"entities": summary["total_entities"], "failed": failed, "rows": rows}, ensure_ascii=False))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()

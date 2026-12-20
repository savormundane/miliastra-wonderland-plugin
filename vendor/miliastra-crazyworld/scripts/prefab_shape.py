#!/usr/bin/env python3
"""Measure prefab SILHOUETTES (not just AABBs) from the installed native display meshes.

Why this exists
---------------
`prefab_bounds.py` only records an axis-aligned bounding box. That is enough to place a box,
but NOT enough to place anything whose silhouette matters:

  * `20001332 石质三角墙3` is named "triangular gable wall" and its AABB (0.4 x 5.0 x 2.5) looks
    like an isoceles gable. It is actually a RIGHT triangle (vertical edge at local +Y, hypotenuse
    descending to -Y). Placing one centred under a roof makes the tall corner pierce the tiles;
    two mirrored copies placed naively make a V-shaped valley instead of a peak.
  * `20002144 瓦片屋顶3` is a stepped tile roof whose surface sits ABOVE the ridge-to-eave chord
    by up to ~0.21 of its rise. Anything tucked under the eave (gable wall, bargeboard, soffit)
    must clear the real envelope, not the chord.

What it emits, per prefab
-------------------------
  lo / hi / size / pivot      same as prefab_bounds.py (drop-in compatible)
  vertex_count                evaluated-mesh vertex count
  profiles                    all 6 ordered (along, across) silhouettes, normalised to [0,1]
  extrusion_axis              axis along which the cross-section is constant (or null)
  cross_section               the 2 silhouettes in the plane perpendicular to extrusion_axis
  shape_class                 box | extruded_right_triangle | extruded_isoceles
                              | extruded_curve | freeform
  roof_envelope               (extruded_curve only) t -> [h_low, h_high], t=0 ridge, t=1 eave

Usage
-----
  blender --factory-startup --background --disable-autoexec --python-exit-code 1 \
      --python scripts/prefab_shape.py -- --ids "20001332,20002144" --out work/shape.json

  blender ... --python scripts/prefab_shape.py -- --ids-file work/ids.txt --out work/shape.json --refresh

`--out` is merged atomically, so it is safe to run in batches.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

try:
    import bpy  # noqa: E402  (Blender only)
except ImportError:
    bpy = None

AXES = ("x", "y", "z")
BINS = 20
FLAT_EPS = 0.02


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ids", default="", help="Comma-separated prefab ids")
    ap.add_argument("--ids-file", help="Text/JSON file with prefab ids")
    ap.add_argument("--out", required=True, help="Per-scene shape JSON (merged atomically)")
    ap.add_argument("--refresh", action="store_true", help="Re-measure ids already present in --out")
    ap.add_argument("--library", help="Official asset library root")
    ap.add_argument("--bins", type=int, default=BINS)
    return ap.parse_args(argv)


def collect_ids(args) -> list[int]:
    ids: list[int] = [int(x) for x in args.ids.replace(" ", "").split(",") if x]
    if args.ids_file:
        text = Path(args.ids_file).read_text(encoding="utf-8")
        try:
            ids += [int(x) for x in json.loads(text)]
        except ValueError:
            ids += [int(x) for x in text.replace(",", " ").split()]
    return list(dict.fromkeys(ids))


def profile(verts, along: int, across: int, lo, hi, bins: int):
    """Bin `verts` along `along`; per bin record the min/max of `across`, both normalised to [0,1]."""
    a0, a1 = lo[along], hi[along]
    c0, c1 = lo[across], hi[across]
    if a1 - a0 < 1e-9 or c1 - c0 < 1e-9:
        return []
    lo_bins: list[float | None] = [None] * (bins + 1)
    hi_bins: list[float | None] = [None] * (bins + 1)
    for v in verts:
        i = min(bins, max(0, int(round((v[along] - a0) / (a1 - a0) * bins))))
        c = (v[across] - c0) / (c1 - c0)
        lo_bins[i] = c if lo_bins[i] is None else min(lo_bins[i], c)
        hi_bins[i] = c if hi_bins[i] is None else max(hi_bins[i], c)
    return [[round(i / bins, 4), round(lo_bins[i], 4), round(hi_bins[i], 4)]
            for i in range(bins + 1) if hi_bins[i] is not None]


def span_of(prof) -> float:
    tops = [p[2] for p in prof]
    return (max(tops) - min(tops)) if tops else 0.0


def analyse(verts, lo, hi, bins: int = BINS):
    profiles: dict[str, list] = {}
    for a in range(3):
        for c in range(3):
            if a == c:
                continue
            profiles[f"{AXES[a]}/{AXES[c]}"] = profile(verts, a, c, lo, hi, bins)

    # Extrusion axis: the cross-section is constant along it.
    extrusion = None
    for e in range(3):
        p, q = [k for k in range(3) if k != e]
        if span_of(profiles[f"{AXES[e]}/{AXES[p]}"]) < FLAT_EPS and \
           span_of(profiles[f"{AXES[e]}/{AXES[q]}"]) < FLAT_EPS:
            extrusion = e
            break

    if extrusion is None:
        return "freeform", profiles, None, None, None

    p, q = [k for k in range(3) if k != extrusion]
    # Treat world Z as "height" when it is in the cross-section; otherwise the smaller extent.
    if q == 2:
        along, across = p, q
    elif p == 2:
        along, across = q, p
    else:
        along, across = (p, q) if (hi[p] - lo[p]) >= (hi[q] - lo[q]) else (q, p)

    prof = profiles[f"{AXES[along]}/{AXES[across]}"]
    tops = [r[2] for r in prof]
    cross = {f"{AXES[along]}/{AXES[across]}": prof,
             f"{AXES[across]}/{AXES[along]}": profiles[f"{AXES[across]}/{AXES[along]}"]}

    if span_of(prof) < FLAT_EPS:
        return "box", profiles, AXES[extrusion], cross, None

    rising = all(tops[i + 1] >= tops[i] - FLAT_EPS for i in range(len(tops) - 1))
    falling = all(tops[i + 1] <= tops[i] + FLAT_EPS for i in range(len(tops) - 1))
    if rising or falling:
        return "extruded_right_triangle", profiles, AXES[extrusion], cross, None

    peak = tops.index(max(tops))
    if 0.2 * len(tops) <= peak <= 0.8 * len(tops):
        left, right = tops[:peak], tops[peak + 1:][::-1]
        n = min(len(left), len(right))
        if n >= 2 and max(abs(left[-1 - i] - right[i]) for i in range(n)) < 0.08:
            return "extruded_isoceles", profiles, AXES[extrusion], cross, None

    # Curved profile: emit a roof envelope with t=0 at the HIGH end.
    env = prof if tops[0] >= tops[-1] else [[round(1 - r[0], 4), r[1], r[2]] for r in reversed(prof)]
    return "extruded_curve", profiles, AXES[extrusion], cross, env


def main():
    if bpy is None:
        raise SystemExit("ERROR: prefab_shape.py must be run inside Blender.")
    from bl_eval import bounds_of, entity_vertices
    from prefab_bounds import load_native_entities
    from scene_builder import BoundsDB, pivot_kind

    args = parse_args()
    out_path = Path(args.out).resolve()
    ids = collect_ids(args)
    known = json.loads(out_path.read_text(encoding="utf-8")) if out_path.is_file() else {}
    if not args.refresh:
        ids = [i for i in ids if str(i) not in known]
    if not ids:
        print("PREFAB_SHAPE=" + json.dumps({"measured": 0, "note": "nothing to measure"}))
        return

    owners, errors = load_native_entities(ids, args.library)
    bpy.context.view_layer.update()
    verts = entity_vertices()
    catalog = BoundsDB(library_dir=args.library).entries

    measured: dict[str, dict] = {}
    for pid, owner in owners.items():
        v = verts.get(owner)
        if not v:
            errors[str(pid)] = "No evaluated mesh vertices"
            continue
        pts = [(float(p[0]), float(p[1]), float(p[2])) for p in v]
        lo, hi = bounds_of(v)
        lo, hi = [round(x, 4) for x in lo], [round(x, 4) for x in hi]
        cls, profiles, extrusion, cross, env = analyse(pts, lo, hi, args.bins)
        rec = {
            "name": catalog.get(pid, {}).get("name", ""),
            "lo": lo,
            "hi": hi,
            "size": [round(hi[k] - lo[k], 4) for k in range(3)],
            "pivot": pivot_kind(lo[2], hi[2]),
            "measurement_backend": "native",
            "vertex_count": len(pts),
            "shape_class": cls,
            "extrusion_axis": extrusion,
            "profiles": profiles,
        }
        if cross:
            rec["cross_section"] = cross
        if env:
            rec["roof_envelope"] = [[r[0], r[1], r[2]] for r in env]
            rec["roof_envelope_note"] = (
                "t=0 ridge (high end), t=1 eave (low end); h normalised to [0,1] of the AABB height. "
                "Keep anything tucked under the roof below h_low(t)."
            )
        measured[str(pid)] = rec

    merged = known
    merged.update(measured)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(dict(sorted(merged.items(), key=lambda kv: int(kv[0]))),
                              ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, out_path)
    print("PREFAB_SHAPE=" + json.dumps({
        "measured": len(measured),
        "errors": errors,
        "out": str(out_path),
        "shape_class": {k: v["shape_class"] for k, v in measured.items()},
        "extrusion_axis": {k: v["extrusion_axis"] for k, v in measured.items()},
    }, ensure_ascii=False))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

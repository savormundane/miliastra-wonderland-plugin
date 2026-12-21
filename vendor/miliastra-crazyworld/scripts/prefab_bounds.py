#!/usr/bin/env python3
"""Measure evaluated world bounds and pivots from the installed native display meshes in Blender.

  blender --background --python scripts/prefab_bounds.py -- --ids 20002144,20001313 --out work/bounds_measured.json
  blender --background --python scripts/prefab_bounds.py -- --query 台阶 --limit 25 --out work/bounds_measured.json
  blender --background --python scripts/prefab_bounds.py -- --ids-file work/ids.txt --out work/bounds_measured.json --refresh

Output {prefab_id: {name, lo, hi, size, pivot, measurement_backend}} is merged into --out. Keep ONE file per scene
(parallel Blender builds must not share a cache); scene_builder reads it via bounds_path= / MILIASTRA_BOUNDS.
Already-measured ids are skipped unless --refresh. XingGou does not use the Yuanxing seed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE))

import bpy  # noqa: E402

from bl_eval import bounds_of, entity_vertices  # noqa: E402
from scene_builder import _SEED_PATH, BoundsDB, ensure_miliastra_loaded, pivot_kind  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ids", default="", help="Comma-separated prefab ids")
    ap.add_argument("--ids-file", help="Text/JSON file with prefab ids (whitespace/comma separated or JSON list)")
    ap.add_argument("--query", help="Catalog keyword (name/category/id); measures the first --limit matches")
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--out", required=True, help="Per-scene bounds JSON (merged atomically)")
    ap.add_argument("--refresh", action="store_true", help="Re-measure ids that already have measured bounds")
    ap.add_argument("--backend", choices=("native", "plugin"), default="native", help="Use native preview meshes (default) or calibrate via the installed add-on")
    ap.add_argument("--library", help="Yuanxing or XingGou asset library root")
    ap.add_argument("--host-dir", help="Optional resources/host directory for --backend plugin")
    ap.add_argument("--max", type=int, default=400, help="Safety cap on ids per run")
    return ap.parse_args(argv)


def collect_ids(args, catalog) -> list[int]:
    ids: list[int] = [int(x) for x in args.ids.replace(" ", "").split(",") if x]
    if args.ids_file:
        text = Path(args.ids_file).read_text(encoding="utf-8")
        try:
            ids += [int(x) for x in json.loads(text)]
        except ValueError:
            ids += [int(x) for x in text.replace(",", " ").split()]
    if args.query:
        q = args.query.lower()
        n = 0
        for pid, name in catalog.names.items():
            if q in str(pid) or q in name.lower():
                ids.append(pid)
                n += 1
                if n >= args.limit:
                    break
    return list(dict.fromkeys(ids))


def main():
    args = parse_args()
    out_path = Path(args.out).resolve()
    catalog = BoundsDB(library_dir=args.library)
    ids = collect_ids(args, catalog)
    known: dict = {}
    for p in ([out_path] if catalog.xinggou else [_SEED_PATH, out_path]):
        if p.is_file():
            known.update(json.loads(p.read_text(encoding="utf-8")))
    if not args.refresh:
        ids = [i for i in ids if str(i) not in known]
    if not ids:
        print("PREFAB_BOUNDS=" + json.dumps({"measured": 0, "note": "nothing to measure"}))
        return
    if len(ids) > args.max:
        raise SystemExit(f"{len(ids)} ids exceeds --max {args.max}")

    if args.backend == "plugin":
        owners = load_plugin_entities(ids, args.host_dir, args.library)
        errors = {}
    else:
        owners, errors = load_native_entities(ids, args.library)
    bpy.context.view_layer.update()

    verts = entity_vertices()
    measured: dict[str, dict] = {}
    for pid, owner in owners.items():
        v = verts.get(owner)
        if not v:
            errors[str(pid)] = "No evaluated mesh vertices"
            continue
        lo, hi = bounds_of(v)
        lo, hi = [round(x, 4) for x in lo], [round(x, 4) for x in hi]
        measured[str(pid)] = {"name": catalog.names.get(pid, ""), "lo": lo, "hi": hi,
                              "size": [round(hi[k] - lo[k], 4) for k in range(3)], "pivot": pivot_kind(lo[2], hi[2]),
                              "measurement_backend": "xinggou_glb" if catalog.xinggou else args.backend}

    merged = json.loads(out_path.read_text(encoding="utf-8")) if out_path.is_file() else {}
    merged.update(measured)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(dict(sorted(merged.items(), key=lambda kv: int(kv[0]))), ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, out_path)
    print("PREFAB_BOUNDS=" + json.dumps({"measured": len(measured), "backend": args.backend,
                                        "no_mesh": [int(pid) for pid in errors], "errors": errors, "out": str(out_path),
                                        "pivots": {k: v["pivot"] for k, v in measured.items()}}, ensure_ascii=False))
    if errors:
        raise SystemExit(1)


def load_native_entities(ids, library_dir):
    from doctor import catalog_help, find_miliastra_assets
    from offline_asset_preview import NativeAssetPreview

    root, _ = find_miliastra_assets(library_dir)
    if not root:
        raise SystemExit(catalog_help(library_dir))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    preview = NativeAssetPreview(root)
    errors = preview.prepare(ids, strict=False)
    owners = {}
    for pid in ids:
        key = str(pid)
        if key in errors:
            continue
        obj = bpy.data.objects.new(f"cal_{pid}", None)
        obj["gil_entity_id"] = key
        preview.attach(obj, pid)
        bpy.context.scene.collection.objects.link(obj)
        owners[pid] = key
    return owners, errors


def load_plugin_entities(ids, host_dir, library_dir):
    ensure_miliastra_loaded(host_dir, library_dir)
    from miliastra_ugc import automation

    def call(method, params=None, **binding):
        resp = automation.call({"schema": "miliastra.automation.v1", "request_id": uuid.uuid4().hex,
                                "method": method, "params": params or {}, **binding})
        if resp["status"] == "failed":
            raise RuntimeError(f"{method} failed: {resp['error']}")
        return resp

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene_id = next(s["scene_id"] for s in call("scene.list")["data"]["scenes"] if s["active"])
    cur = call("scene.read", scene_id=scene_id)
    zero, one = {"x": 0.0, "y": 0.0, "z": 0.0}, {"x": 1.0, "y": 1.0, "z": 1.0}
    ops = [{"op": "add", "prefab_id": str(p), "ref": f"p{i}", "name": f"cal_{p}", "position": zero,
            "rotation": zero, "scale": one} for i, p in enumerate(ids)]
    refs = call("scene.edit", {"operations": ops}, scene_id=scene_id, expected_revision=cur["revision"])["data"]["refs"]
    return {pid: str(refs[f"p{i}"]) for i, pid in enumerate(ids)}


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build a 3D Miliastra voxel sculpture/structure via 3D greedy cuboid merging.

Run inside Blender with --factory-startup --background --disable-autoexec.
Greedily merges adjacent same-color voxels into `10009001` cuboids and exports
a single static prefab through 999 parts, then independent static entities.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scene_builder import MiliastraSceneBuilder, build_and_save
from output_paths import validate_art_outputs


def parse_voxels(doc: dict) -> dict[tuple[int, int, int], tuple[int, int, int]]:
    """Parse arrays or objects in `voxels` with RGB or opaque RGBA colors."""
    raw = doc.get("voxels")
    if not isinstance(raw, list) or not raw:
        raise ValueError("Input JSON must contain a nonempty 'voxels' array")
    grid: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    for idx, item in enumerate(raw):
        if isinstance(item, list) and len(item) == 4:
            x, y, z, col = item
        elif isinstance(item, dict):
            x, y, z, col = item.get("x"), item.get("y"), item.get("z"), item.get("color")
        else:
            raise ValueError(f"Voxel {idx}: expected [x, y, z, [r,g,b]] or {{x,y,z,color}}")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y, z)):
            raise ValueError(f"Voxel {idx}: coordinates must be integers")
        if not isinstance(col, list) or len(col) not in (3, 4) or not all(isinstance(c, int) and 0 <= c <= 255 for c in col):
            raise ValueError(f"Voxel {idx}: color must be RGB/RGBA ints in 0..255")
        if len(col) == 4 and col[3] != 255:
            raise ValueError(f"Voxel {idx}: omit empty cells and use only opaque voxel colors (alpha 255)")
        grid[(x, y, z)] = (col[0], col[1], col[2])
    return grid


def merge_voxels_3d(grid: dict[tuple[int, int, int], tuple[int, int, int]]) -> list[dict]:
    """Greedy 3D cuboid merging: collapses contiguous same-color voxels into axis-aligned boxes."""
    remaining = dict(grid)
    boxes: list[dict] = []
    for key in sorted(grid.keys(), key=lambda p: (p[2], p[1], p[0])):
        if key not in remaining:
            continue
        color = remaining[key]
        x0, y0, z0 = key
        x1 = x0 + 1
        while (x1, y0, z0) in remaining and remaining[(x1, y0, z0)] == color:
            x1 += 1
        y1 = y0 + 1
        while all((x, y1, z0) in remaining and remaining[(x, y1, z0)] == color for x in range(x0, x1)):
            y1 += 1
        z1 = z0 + 1
        while all(
            (x, y, z1) in remaining and remaining[(x, y, z1)] == color
            for y in range(y0, y1)
            for x in range(x0, x1)
        ):
            z1 += 1
        for z in range(z0, z1):
            for y in range(y0, y1):
                for x in range(x0, x1):
                    del remaining[(x, y, z)]
        boxes.append({"bounds": (x0, y0, z0, x1, y1, z1), "color": color})
    return boxes


def arguments() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", required=True, help="Voxel JSON file")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--name", default="voxel_art")
    ap.add_argument("--voxel-size", type=float, default=0.25, help="Edge length of one voxel in meters")
    ap.add_argument("--budget", type=int, default=0, help="Maximum merged entities; 0 means no cap")
    ap.add_argument("--no-collision", action="store_true", help="Disable collision on exported cuboids")
    ap.add_argument("--no-climb", action="store_true", help="Disable climbing on exported cuboids")
    ap.add_argument("--asset-kind", choices=("single", "scene"), default="single")
    ap.add_argument("--export-mode", choices=("classic", "unlimited"), default="unlimited")
    args = ap.parse_args(argv)
    if not math.isfinite(args.voxel_size) or args.voxel_size <= 0:
        ap.error("--voxel-size must be a positive finite number")
    if args.budget < 0:
        ap.error("--budget must be nonnegative")
    if not args.name or Path(args.name).name != args.name:
        ap.error("--name must be a filename prefix, not a path")
    return args


def main() -> None:
    args = arguments()
    doc = json.loads(Path(args.input).read_text(encoding="utf-8"))
    grid = parse_voxels(doc)
    boxes = merge_voxels_3d(grid)
    if args.budget and len(boxes) > args.budget:
        raise ValueError(f"{len(boxes)} merged cuboids exceed budget {args.budget}")

    xs = [p[0] for p in grid]
    ys = [p[1] for p in grid]
    zs = [p[2] for p in grid]
    cx = (min(xs) + max(xs) + 1) * 0.5
    cy = (min(ys) + max(ys) + 1) * 0.5
    z_min = min(zs)
    vs = args.voxel_size

    builder = MiliastraSceneBuilder(args.name)
    for idx, item in enumerate(boxes):
        x0, y0, z0, x1, y1, z1 = item["bounds"]
        if round(min(x1 - x0, y1 - y0, z1 - z0) * vs, 4) == 0:
            raise ValueError(f"Cuboid {idx} rounds to zero size; increase --voxel-size")
        rgba = [c / 255.0 for c in item["color"]] + [1.0]
        builder.box(
            "voxel", f"vox_{idx:04d}",
            (x0 - cx) * vs, (x1 - cx) * vs,
            (y0 - cy) * vs, (y1 - cy) * vs,
            (z0 - z_min) * vs, (z1 - z_min) * vs,
            rgba,
            collision=not args.no_collision,
            climbable=not args.no_climb,
        )

    out = Path(args.out_dir)
    validate_art_outputs([args.input], out, args.name, "voxel")
    out.mkdir(parents=True, exist_ok=True)
    result = build_and_save(
        builder,
        blend_path=out / f"{args.name}.blend",
        request_path=out / f"{args.name}.request",
        gia_path=out / f"{args.name}.gia",
        asset_kind=args.asset_kind,
        export_mode=args.export_mode,
    )
    summary = {
        "input": str(Path(args.input).resolve()),
        "raw_voxels": len(grid),
        "merged_cuboids": len(boxes),
        "compression_ratio": round(len(grid) / max(len(boxes), 1), 2),
        "voxel_size_m": vs,
        "gia_backend": result["gia_backend"],
        "build": result,
    }
    (out / f"{args.name}.voxel.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("VOXEL_ART_SUMMARY=" + json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Search the official Miliastra prefab catalog by name, ID, category, or bounds.

Clearly labels bounds_source as catalog metadata (not evaluated mesh geometry).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from doctor import catalog_path, catalog_help, find_miliastra_assets, read_prefabs


def positive_int(value: str) -> int:
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError("--limit must be a positive integer (>= 1).")
    return n


def parse_bounds(entry: dict):
    disp = entry.get("display") or {}
    if disp.get("size_xyz"):
        return {"size": [round(v, 3) for v in disp["size_xyz"]]}, "xinggou_dimensions"
    b = disp.get("bounds")
    if not isinstance(b, dict) or "min" not in b or "max" not in b:
        return None, "unknown"
    lo, hi = b["min"], b["max"]
    if len(lo) != 3 or len(hi) != 3:
        return None, "unknown"
    size = [round(float(hi[i]) - float(lo[i]), 3) for i in range(3)]
    return {"min": [round(float(x), 3) for x in lo], "max": [round(float(x), 3) for x in hi], "size": size}, "catalog_display_bounds"


ROLE_KEYWORDS = {
    "wall": ("墙", "壁", "围栏", "护栏", "wall", "fence"),
    "floor": ("地", "台", "板", "砖", "路", "floor", "slab", "platform"),
    "roof": ("屋顶", "瓦", "棚", "檐", "roof", "awning"),
    "pillar": ("柱", "梁", "立柱", "pillar", "column", "beam"),
    "stair": ("梯", "阶", "坡", "stair", "step", "ramp"),
    "door": ("门", "拱", "牌坊", "door", "gate", "arch"),
    "window": ("窗", "格栅", "window"),
    "tree": ("树", "松", "竹", "柳", "灌木", "花", "草", "tree", "bush"),
    "rock": ("石", "岩", "山", "崖", "rock", "cliff", "stone"),
    "water": ("水", "泉", "瀑", "池", "water", "fountain"),
    "light": ("灯", "烛", "火", "炬", "lantern", "lamp", "torch"),
    "furniture": ("桌", "椅", "凳", "床", "柜", "架", "屏风", "箱", "桶", "摊", "table", "chair", "shelf"),
}

# Curated uses in scenic-prefab-recipes.md and room-entry-example.md.
# A tag suggests a composition role. It says nothing about collision or fit.
ART_ROLES = {
    "ridge": (20003310, 20003303),
    "landmark": (20002190, 20002114, 20002115),
    "frame": (20001137, 20002184, 20001198, 20001191, 20003086),
    "shore": (20002659, 20002634, 20001197, 20002721),
    "crossing": (20001522, 20002452, 20001850),
    "overlook": (20001307, 20002128, 20001510),
    "canopy": (20002182, 20002179, 20001187, 20002337, 20002388, 20002948),
    "accent": (20001014, 20001172, 20002561),
    "water": (10005106, 20002118),
    "threshold": (20002151, 20003086, 20001307),
}


def main():
    ap = argparse.ArgumentParser(description="Search official Miliastra prefab catalog.")
    ap.add_argument("--catalog", help="Direct path to official_prefab_blender_library.json or XingGou inventory.json")
    ap.add_argument("--library", help="Catalog file, library directory or YuanxingTools / XingGou root")
    ap.add_argument("--query", "-q", action="append", default=[], help="Match name, category, tags or ID, repeat for any keyword")
    ap.add_argument("--role", choices=sorted(ROLE_KEYWORDS), help="Functional role preset (wall|floor|roof|pillar|stair|door|window|tree|rock|water|light|furniture)")
    ap.add_argument("--id", type=int, help="Exact prefab_id lookup")
    ap.add_argument("--art-role", choices=sorted(ART_ROLES), help="Shortlist from the worked scenic and interior examples")
    ap.add_argument("--bounds", type=Path, help="Add measured size and pivot from prefab_bounds.py; filters still use catalog sizes")
    ap.add_argument("--category", default="", help="Optional substring filter on category")
    ap.add_argument("--min-width", type=float, help="Filter catalog horizontal span max(X,Y) >= value")
    ap.add_argument("--max-width", type=float, help="Filter catalog horizontal span max(X,Y) <= value")
    ap.add_argument("--min-height", type=float, help="Filter catalog bounds Z-height >= value")
    ap.add_argument("--max-height", type=float, help="Filter catalog bounds Z-height <= value")
    ap.add_argument("--limit", type=positive_int, default=20, help="Maximum matches to print (positive integer, default: 20)")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    cat_path = Path(args.catalog).expanduser() if args.catalog else None
    if not cat_path:
        lib_root, _ = find_miliastra_assets(args.library, None)
        if lib_root:
            cat_path = catalog_path(lib_root)

    if not cat_path or not cat_path.is_file():
        print("ERROR:", catalog_help(args.catalog or args.library), file=sys.stderr)
        sys.exit(2)

    try:
        prefabs = read_prefabs(cat_path)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(f"ERROR: Failed to parse prefab catalog '{cat_path}': {exc}", file=sys.stderr)
        sys.exit(2)

    measured = {}
    if args.bounds:
        try:
            measured = json.loads(args.bounds.read_bytes())
            if not isinstance(measured, dict) or any(not isinstance(row, dict) for row in measured.values()):
                raise ValueError("expected a prefab ID to measurement mapping")
        except (OSError, ValueError) as exc:
            ap.error(f"cannot read --bounds: {exc}")

    queries = {q.strip().lower() for q in args.query if q.strip()}
    cat_q = args.category.strip().lower()

    results = []
    seen = set()
    for p in prefabs:
        pid = int(p["prefab_id"])
        name = str(p.get("name") or p.get("display_name") or "")
        category = str(p.get("category") or p.get("group") or "")
        tags = " ".join(str(t) for t in (p.get("tags") or []))
        if args.id is not None and pid != args.id:
            continue
        if args.art_role and pid not in ART_ROLES[args.art_role]:
            continue
        haystack = f"{pid} {name} {category} {tags}".lower()
        if queries and not any(q in haystack for q in queries):
            continue
        if args.role and not any(kw in haystack for kw in ROLE_KEYWORDS[args.role]):
            continue
        if cat_q and cat_q not in category.lower():
            continue
        bounds, bsrc = parse_bounds(p)
        width = max(bounds["size"][0], bounds["size"][1]) if bounds else None
        height = bounds["size"][2] if bounds else None
        if args.min_width is not None and (width is None or width < args.min_width):
            continue
        if args.max_width is not None and (width is None or width > args.max_width):
            continue
        if args.min_height is not None and (height is None or height < args.min_height):
            continue
        if args.max_height is not None and (height is None or height > args.max_height):
            continue
        if len(queries) > 1 and pid in seen:
            continue
        seen.add(pid)
        display = p.get("display") or {}
        blend_rel = display.get("file") or display.get("blend_file") or p.get("blend_file")
        has_mesh_file = bool(blend_rel and (cat_path.parent / blend_rel).is_file()) if blend_rel else None
        results.append({
            "prefab_id": pid,
            "name": name,
            "category": category,
            "size_xyz": bounds["size"] if bounds else None,
            "bounds_source": bsrc,
            "mesh_file_present": has_mesh_file,
            "catalog_path": str(cat_path),
        })
        if args.art_role or args.bounds:
            results[-1]["suggested_roles"] = [key for key, ids in ART_ROLES.items() if pid in ids]
            results[-1]["measurement"] = measured.get(str(pid))

    shown = results[: args.limit]
    if args.json:
        print(json.dumps({"total_matches": len(results), "shown": len(shown), "results": shown}, ensure_ascii=False, indent=2))
        return

    print(f"Catalog: {cat_path} | Matches: {len(results)} (showing {len(shown)})")
    print("Note: size_xyz comes from catalog display metadata; inspect evaluated mesh in Blender before tight fits or stairs.")
    for r in shown:
        sz = f"{r['size_xyz'][0]}x{r['size_xyz'][1]}x{r['size_xyz'][2]}m" if r["size_xyz"] else "size=unknown"
        cat_txt = f" [{r['category']}]" if r["category"] else ""
        print(f"  {r['prefab_id']} | {r['name']}{cat_txt} | {sz} ({r['bounds_source']})")
        if args.art_role or args.bounds:
            m = r["measurement"]
            evidence = (f"measured_xyz={m.get('size')} pivot={m.get('pivot')} backend={m.get('measurement_backend')}"
                        if m else "unmeasured")
            print(f"    suggested_roles={','.join(r['suggested_roles']) or '-'} | {evidence}")


if __name__ == "__main__":
    main()

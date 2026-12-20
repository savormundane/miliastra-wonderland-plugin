#!/usr/bin/env python3
"""Modular evaluated-mesh Blender diagnostic CLI for Miliastra 3D scenes.

Run inside headless Blender (single-line, PowerShell & Bash compatible):
  blender --background --python scripts/audit_scene.py -- --blend scene.blend --request city.request --out report.json

Diagnostic output surfaces geometric candidates for human/visual review;
passing probes never replaces visual inspection of multi-angle renders.
"""
import argparse
import collections
import json
import math
import os
import re
import sys
from pathlib import Path
from statistics import median

try:
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
except ImportError:  # Allow importing pure-Python helpers outside Blender for unit tests
    bpy = None
    Vector = None
    BVHTree = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assembly_repetition import assembly_repetition
from output_paths import scene_inputs, validate_outputs
from planting import BEDS, check_planting, is_vegetation

try:
    from offline_gia.offline_blend_extract import entity_local_matrix, matrix_error, mismatched_special_roots, objects_missing_export_roles
except Exception:
    entity_local_matrix = None
    matrix_error = None
    objects_missing_export_roles = None

DEFAULT_CHECKS = "integrity,grounding,coplanar,clipping,composition"
VALID_CHECKS = set(DEFAULT_CHECKS.split(","))
WATER_IDS = {10005103, 10005104, 10005105, 10005106, 10005107, 10005108, 20002117, 20002118}
WATER_TOKEN_RE = re.compile(
    r"(?:水体|水面|海面|湖面|河面|溪面|静水|浅水|深水|瀑布|^水$|^海$|^湖$|^河$|"
    r"(?<![a-z])(?:water|sea|ocean|lake|river|stream|waterfall|cascade|falls?|canal)(?![a-z]))", re.I)
AQUATIC_RE = re.compile(r"船|舟|荷花|荷叶|睡莲|水草|浮标|浮冰|(?<![a-z])(?:boat|ship|lotus|buoy)(?![a-z])", re.I)
SOLID_RE = re.compile(r"桥|墩|石|堤|码头|街道|路面|路基|地板|平台|bridge|pier|quay|dock|floor|road|rock|platform", re.I)
STRUCTURAL_GROUND_KW = (
    "码头", "街面", "路面", "地面", "平台", "台基", "基座", "基梁", "沿边", "岸线",
    "岩石", "山石", "崖", "树", "松", "竹", "灌木", "屋脊", "屋檐", "墙",
    "pier", "dock", "wharf", "quay", "road", "street", "ground", "platform", "slab",
    "rock", "cliff", "tree", "pine", "bamboo", "shrub", "bush", "roof", "ridge", "eave", "wall",
)


def is_water_name(name: str) -> bool:
    return bool(WATER_TOKEN_RE.search(name) and not SOLID_RE.search(name))


def parse_args(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Modular Blender evaluated-mesh diagnostic for Miliastra 3D scenes.")
    ap.add_argument("--blend", required=True, help="Path to .blend file")
    ap.add_argument("--request", help="Optional path to companion scene request JSON (fails if path does not exist)")
    ap.add_argument("--host-dir", help="Optional resources/host dir containing miliastra_ugc")
    ap.add_argument("--library", help="Optional MILIASTRA_ASSET_LIBRARY_ROOT dir")
    ap.add_argument("--checks", default=DEFAULT_CHECKS, help=f"Comma-separated subset (default: {DEFAULT_CHECKS})")
    ap.add_argument("--scene-scale", choices=("auto", "prop", "cottage", "town", "interior", "gameplay"), default="auto",
                    help="Composition audit scale preset (auto infers prop/cottage/town; use interior or gameplay explicitly)")
    ap.add_argument("--expected-plants", type=int,
                    help="Number of rooted plants on the independent planting plan")
    ap.add_argument("--require-complete", action="store_true",
                    help="Exit 4 on incomplete checks, truncation, inventory or roundtrip blockers")
    ap.add_argument("--expected-assemblies", type=int,
                    help="Number of multi-part buildings expected in composition (named building·body, building·roof, etc.)")
    ap.add_argument("--composition-goal", action="append", default=[],
                    choices=("landmark", "terraces", "ridge"),
                    help="Check an intended dominant skyline, stepped ground, or continuous ridge (repeatable)")
    ap.add_argument("--budget", type=int, default=0, help="Optional item cap (0 = report counts only)")
    ap.add_argument("--budget-scope", choices=("request", "entities"), default="request",
                    help="Count the whole request (default), or only source entities as in build_and_save")
    ap.add_argument("--ignore-object", action="append", default=[],
                    help="Omit a named Blender-only reference from plugin-free roundtrip checks (repeatable)")
    ap.add_argument("--export-mode", default="", help="Optional export mode override for round-trip check")
    ap.add_argument("--gap-threshold", type=float, default=None,
                    help="Positive bottom-gap threshold in meters (default: 0.02 for prop scale, 0.25 otherwise, "
                         "capped at 0.05 for the implicit ground plane)")
    ap.add_argument("--max-findings", type=int, default=30, help="Max rows per candidate list (default 30)")
    ap.add_argument("--out", help="Optional JSON report output path (if omitted, prints top findings to stdout)")
    ap.add_argument("--expected-float", default="",
                    help="Designed floating/hanging parts: comma list of name prefixes, `id:<prefab_id>` tokens, or `@file.json` "
                         "({name_prefixes, prefab_ids, entity_ids}). `<request>.expected_float.json` (written by scene_builder float_ok=True) is auto-loaded.")
    ap.add_argument("--fail-on-unexpected", action="store_true", help="Exit 3 when unexpected full-float candidates remain")
    ap.add_argument("--ground-z", type=float, help="Grounding plane (default 0 m) and skyline baseline (default inferred)")
    ap.add_argument("--detail-ids", type=lambda s: {int(v) for v in s.split(",")},
                    help="Complete comma-separated set of GIL entity IDs for living_detail_ratio, replacing keyword matches")
    ap.add_argument("--no-world-ground", action="store_true", help="Report unsupported bottoms even at/under the ground plane")
    ap.add_argument("--no-plugin", action="store_true", help="Do not import miliastra_ugc; verify scene objects and transforms against the request and snapshot")
    ap.add_argument("--allow-primitives", action="store_true", help="Suppress excessive_primitives warnings for intentional primitive builds")
    ap.add_argument("--backdrop-prefix", default="", help="Optional comma-separated name prefixes explicitly marking backdrop cliffs/mountains")
    args = ap.parse_args(argv)
    if args.gap_threshold is not None and (not math.isfinite(args.gap_threshold) or args.gap_threshold <= 0):
        ap.error("--gap-threshold must be finite and positive")
    if args.ground_z is not None and not math.isfinite(args.ground_z):
        ap.error("--ground-z must be finite")
    checks = {c.strip().lower() for c in args.checks.split(",")}
    if args.budget < 0 or (args.budget and (not args.request or "integrity" not in checks)):
        ap.error("A positive --budget requires --request and integrity. Use 0 for counts only.")
    if args.expected_plants is not None:
        if args.expected_plants < 0 or "grounding" not in checks:
            ap.error("--expected-plants must be non-negative and requires grounding")
    if args.expected_assemblies is not None:
        if args.expected_assemblies < 0 or "composition" not in checks:
            ap.error("--expected-assemblies must be non-negative and requires composition")
    if args.max_findings < 0:
        ap.error("--max-findings must be non-negative")
    exemptions = [t[1:] for t in map(str.strip, args.expected_float.split(",")) if t.startswith("@")]
    try:
        validate_outputs(scene_inputs(args.blend, args.request, *exemptions), [(args.out, (".json",))])
    except ValueError as exc:
        ap.error(str(exc))
    return args


def audit_coverage(checks):
    missing = sorted(VALID_CHECKS - checks.keys())
    return {
        "completed": sorted(checks),
        "missing": missing,
        "complete": not missing,
        "truncated": sorted(k for k, data in checks.items() if data.get("candidates_truncated")),
    }


def audit_decision(checks):
    """Machine checks do not certify reference matching, images or the offline viewer."""
    coverage = audit_coverage(checks)
    blockers, review = [], {}
    if coverage["missing"]:
        blockers.append("missing_checks")
    if coverage["truncated"]:
        blockers.append("truncated_lists")
    integrity = checks.get("integrity", {})
    if integrity.get("roundtrip", {}).get("status") != "verified":
        blockers.append("roundtrip_not_verified")
    if integrity.get("within_budget") is False:
        blockers.append("budget_exceeded")
    for kind, result in checks.items():
        for warning in result.get("warnings", []):
            code = warning["code"]
            if code in {"assembly_count_mismatch", "planting_count_mismatch"}:
                blockers.append(code)
            elif code != "budget_exceeded":
                review[f"{kind}.{code}"] = warning.get("count", 1)
        for field in ("total_candidate_count", "assembly_repetition_count", "unclassified_count",
                      "skipped_large_count", "skipped_macro_entities", "unpacked_images"):
            if result.get(field):
                review[f"{kind}.{field}"] = result[field]
    if checks.get("grounding", {}).get("evaluated_entity_count") == 0:
        blockers.append("no_evaluated_subjects")
    return {
        "status": "blocked" if blockers else "review_required" if review else "ready_for_visual_review",
        "blockers": blockers, "review": review, "delivery": "not_assessed",
    }


def infer_scene_scale(span_m, count):
    if span_m < 12.0 and count <= 45:
        return "prop"
    return "cottage" if span_m < 28.0 else "town"


def try_load_miliastra(host_dir: str | None, lib_dir: str | None):
    from doctor import XINGGOU_CATALOG, catalog_path, find_miliastra_assets
    library, _ = find_miliastra_assets(lib_dir, host_dir)
    if library and catalog_path(library).name == XINGGOU_CATALOG:
        return None, "XingGou uses the plugin-free preview"
    if library:
        os.environ["MILIASTRA_ASSET_LIBRARY_ROOT"] = library
    if host_dir and host_dir not in sys.path:
        sys.path.insert(0, host_dir)
    try:
        import miliastra_ugc
        if not hasattr(bpy.types.Scene, "miliastra_ugc") and hasattr(miliastra_ugc, "register"):
            miliastra_ugc.register()
        return miliastra_ugc, None
    except Exception as exc:
        return None, str(exc)


def root_entity_key(obj):
    """Group mesh parts by numeric GIL ID, or by Blender object name without one."""
    cur = obj
    while cur is not None:
        entity_id = cur.get("gil_entity_id")
        if isinstance(entity_id, (int, str)):
            try:
                return int(entity_id), cur.name
            except ValueError:
                pass
        cur = cur.parent
    return obj.name, obj.name


def extract_evaluated_meshes(scene):
    """Build per-entity world-space triangles via Blender's evaluated depsgraph."""
    from bl_eval import visible_mesh_instances

    ent_verts = collections.defaultdict(list)
    ent_faces = collections.defaultdict(list)
    ent_names = {}

    for inst, owner in visible_mesh_instances():
        obj = inst.object
        key, name = root_entity_key(owner)
        ent_names[key] = name
        try:
            mesh = obj.to_mesh()
        except Exception:
            continue
        if not mesh or not mesh.polygons:
            obj.to_mesh_clear()
            continue
        mesh.calc_loop_triangles()
        mw = inst.matrix_world
        verts = ent_verts[key]
        faces = ent_faces[key]
        base = len(verts)
        verts.extend([mw @ v.co for v in mesh.vertices])
        mirrored = mw.to_3x3().determinant() < 0.0
        for tri in mesh.loop_triangles:
            a, b, c = tri.vertices
            faces.append((base + a, base + c, base + b) if mirrored else (base + a, base + b, base + c))
        obj.to_mesh_clear()

    return ent_verts, ent_faces, ent_names


def resolve_export_modes(args, saved, scene):
    """Candidate export modes in priority order: --export-mode > request field > scene property > probe both."""
    if args.export_mode:
        return [(args.export_mode, "cli")]
    cands = []
    for mode, src in ((saved.get("export_mode"), "request"),
                      (getattr(getattr(scene, "miliastra_ugc", None), "export_mode", None), "scene"),
                      ("unlimited", "probe"), ("classic", "probe")):
        if mode in ("classic", "unlimited") and mode not in [m for m, _ in cands]:
            cands.append((mode, src))
    return cands


def load_expected_float(args):
    """Return rule dict {name_prefixes, prefab_ids, entity_ids} from CLI + request sidecar."""
    rules = {"name_prefixes": [], "prefab_ids": set(), "entity_ids": set()}

    def merge(d):
        rules["name_prefixes"] += list(d.get("name_prefixes", []))
        rules["prefab_ids"] |= {int(x) for x in d.get("prefab_ids", [])}
        rules["entity_ids"] |= {int(x) for x in d.get("entity_ids", [])}

    for tok in [t.strip() for t in args.expected_float.split(",") if t.strip()]:
        if tok.startswith("@"):
            merge(json.loads(Path(tok[1:]).read_text(encoding="utf-8")))
        elif tok.startswith("id:"):
            rules["prefab_ids"].add(int(tok[3:]))
        else:
            rules["name_prefixes"].append(tok)
    if args.request:
        side = Path(args.request).with_name(Path(args.request).name + ".expected_float.json")
        if side.is_file():
            merge(json.loads(side.read_text(encoding="utf-8")))
    return rules


def request_meta(args):
    if not args.request:
        return {}
    saved = json.loads(Path(args.request).read_bytes())
    return {int(e["entity_id"]): (e.get("prefab_id"), e.get("name", "")) for e in saved.get("entities", [])}


def request_yaws(args):
    if not args.request:
        return {}
    saved = json.loads(Path(args.request).read_bytes())
    return {int(e["entity_id"]): float((e.get("rotation") or {}).get("y", 0.0) or 0.0) for e in saved.get("entities", [])}


def cluster_name(name: str) -> str:
    return re.sub(r"[\s_\-]*\d+$", "", name) or name


def expected_float_rule(key, name, prefab_id, rules):
    if key in rules["entity_ids"]:
        return "entity_id"
    if prefab_id is not None and int(prefab_id) in rules["prefab_ids"]:
        return f"prefab_id:{prefab_id}"
    for prefix in rules["name_prefixes"]:
        if name.startswith(prefix):
            return f"name_prefix:{prefix}"
    return None


def annotate_and_cluster(rows, meta, rules):
    """Tag rows expected/unexpected and return (rows, clusters sorted by count). Works on the FULL list."""
    clusters: dict[str, dict] = {}
    for r in rows:
        key = r["key"]
        pid, _nm = meta.get(key, (None, r["name"]))
        rule = expected_float_rule(key, r["name"], pid, rules)
        r["key"] = str(key)
        r["prefab_id"] = pid
        r["expected"] = rule is not None
        r["rule"] = rule
        c = clusters.setdefault(cluster_name(r["name"]), {
            "cluster": cluster_name(r["name"]), "count": 0, "expected": 0, "prefab_ids": set(),
            "bottom_z_min": r["bottom_z"], "bottom_z_max": r["bottom_z"], "support_kinds": set(), "sample_keys": [],
        })
        c["count"] += 1
        c["expected"] += 1 if rule else 0
        if pid is not None:
            c["prefab_ids"].add(int(pid))
        c["bottom_z_min"] = min(c["bottom_z_min"], r["bottom_z"])
        c["bottom_z_max"] = max(c["bottom_z_max"], r["bottom_z"])
        c["support_kinds"].update(r.get("support_kinds", []))
        if len(c["sample_keys"]) < 3:
            c["sample_keys"].append(r["key"])
    out = []
    for c in clusters.values():
        c["prefab_ids"] = sorted(c["prefab_ids"])
        c["support_kinds"] = sorted(c["support_kinds"])
        c["unexpected"] = c["count"] - c["expected"]
        out.append(c)
    out.sort(key=lambda c: (-c["unexpected"], -c["count"]))
    return rows, out


def check_snapshot_roundtrip(scene, saved, snapshot, ignored=()):
    from offline_gia.preview_identity import check_preview
    entities = {e["entity_id"]: e for e in saved["entities"]}
    roots = [obj for obj in scene.objects if obj.get("gil_roundtrip_role") == "entity_root"]
    root_ids = {obj.get("gil_entity_id") for obj in roots}
    ids_match = len(root_ids) == len(roots) == len(entities) == len(saved["entities"]) and root_ids == entities.keys()
    max_pos = max_matrix = 0.0
    changed = []
    for obj in roots:
        entity = entities.get(obj.get("gil_entity_id"))
        if entity is None:
            continue
        expected = entity_local_matrix(entity)
        actual = obj.matrix_local
        error = matrix_error(expected, actual)
        max_matrix = max(max_matrix, error)
        max_pos = max(max_pos, (expected.translation - actual.translation).length)
        parent_id = entity.get("gia_parent_id")
        parent_matches = (obj.parent is None if parent_id is None else
                          obj.parent is not None and obj.parent.get("gil_entity_id") == parent_id)
        if (error > 0.0001 or not parent_matches or obj.get("gia_parent_id") != parent_id
                or obj.get("gil_prefab_id") != entity.get("prefab_id")
                or obj.get("gil_entity_name") != entity.get("name")):
            changed.append(entity["entity_id"])
    snapshot_equal = saved == snapshot
    unmarked, untracked = objects_missing_export_roles(scene, set(ignored))
    absent_ignored = sorted(set(ignored) - {obj.name for obj in scene.objects})
    unmatched_special_roots = mismatched_special_roots(scene, saved)
    matches = snapshot_equal and ids_match and not (changed or unmarked or untracked or absent_ignored or unmatched_special_roots)
    preview = check_preview(roots)
    return {
        "status": preview["status"] if matches else "mismatch",
        "preview": preview,
        "source": "embedded_snapshot_plugin_free",
        "ids_match": ids_match,
        "snapshot_equal": snapshot_equal,
        "environments_match": saved.get("environments") == snapshot.get("environments"),
        "max_pos_err": round(max_pos, 6),
        "max_matrix_err": round(max_matrix, 6),
        "changed_entity_count": len(changed),
        "changed_entity_sample": changed[:10],
        "unmarked_entity_count": len(unmarked),
        "unmarked_entity_sample": unmarked[:10],
        "untracked_object_count": len(untracked),
        "untracked_object_sample": untracked[:10],
        "ignored_names_not_found": absent_ignored,
        "mismatched_special_roots": unmatched_special_roots,
        "exact_equal": matches and preview["status"] == "verified",
    }


# Keep grouped labels like 路面·03 while excluding the support and railing parts.
NON_WALKABLE_PART = re.compile(r"剪刀撑|斜撑|护栏|栏杆|桥墩|栈柱|路灯|brace|railing|bridge_pier", re.I)


WALKABLE_COLLISION_KW = (
    "路面", "道路", "街道", "石阶", "台阶", "楼梯", "步道", "桥面", "地板", "平台", "台基",
    "铺面", "石板路", "栈道", "路基", "road", "street", "stair", "step", "bridge", "floor", "platform", "pad", "walkway", "deck",
)


def load_catalog_semantics(lib_dir: str | None = None) -> dict[int, str]:
    """Optional mapping of prefab_id -> 'name category tags' from the selected library."""
    try:
        from doctor import catalog_path, find_miliastra_assets, read_prefabs
        lib_root, _ = find_miliastra_assets(lib_dir, None)
        if not lib_root:
            return {}
        out: dict[int, str] = {}
        for p in read_prefabs(catalog_path(lib_root)):
            pid = int(p["prefab_id"])
            parts = [
                str(p.get("name") or p.get("display_name") or ""),
                str(p.get("category") or p.get("group") or ""),
                " ".join(str(t) for t in (p.get("tags") or [])),
            ]
            out[pid] = " ".join(s for s in parts if s).strip()
        return out
    except Exception:
        return {}


def analyze_request_entities(ents: list[dict], scene_scale: str = "auto", catalog_text: dict[int, str] | None = None) -> tuple[dict, list[dict]]:
    """Pure-Python request-level integrity checks: non-uniform/negative scale, opacity caveat, walkable and plant collision."""
    catalog_text = catalog_text or {}
    neg_scale = []
    nonuniform_scale = []
    semi_transparent = []
    walkable_no_col = []
    plant_collision = []

    for e in ents:
        if not isinstance(e, dict):
            continue
        pid = int(e.get("prefab_id", 0) or 0)
        name = str(e.get("name") or e.get("local_id") or e.get("entity_id") or "")
        is_prim = 10009001 <= pid <= 10009009
        sc = e.get("scale")
        if not is_prim and isinstance(sc, dict):
            vals = [float(sc.get("x", 1.0)), float(sc.get("y", 1.0)), float(sc.get("z", 1.0))]
            if min(vals) < 0.0:
                neg_scale.append({"name": name, "prefab_id": pid, "scale": [round(v, 3) for v in vals]})
            else:
                abs_v = [abs(v) for v in vals]
                if min(abs_v) > 1e-6:
                    ratio = max(abs_v) / min(abs_v)
                    if ratio > 2.5:
                        nonuniform_scale.append({
                            "name": name, "prefab_id": pid,
                            "ratio": round(ratio, 2), "scale": [round(v, 3) for v in vals],
                        })

        app = e.get("appearance")
        if isinstance(app, dict) and "opacity" in app:
            try:
                op = float(app["opacity"])
                if op < 99.9:
                    semi_transparent.append({"name": name, "opacity": round(op, 1)})
            except (TypeError, ValueError):
                pass

        col = e.get("collision") or {}
        catalog = catalog_text.get(pid, "")
        identity = {"key": e.get("entity_id", e.get("local_id")), "name": name, "prefab_id": pid}
        if is_vegetation(name, catalog):
            if col.get("is_active", True):
                plant_collision.append(identity)
        elif col.get("is_active") is False:
            hay = f"{name} {catalog}".lower()
            if not NON_WALKABLE_PART.search(name) and any(k in hay for k in WALKABLE_COLLISION_KW):
                walkable_no_col.append(identity)

    metrics = {
        "negative_scale_count": len(neg_scale),
        "extreme_nonuniform_scale_count": len(nonuniform_scale),
        "semi_transparent_count": len(semi_transparent),
        "walkable_collision_disabled_count": len(walkable_no_col),
        "plant_collision_enabled_count": len(plant_collision),
        "collision_review": {"walkable_disabled": walkable_no_col, "plant_enabled": plant_collision},
    }
    warnings = []
    if neg_scale:
        warnings.append({
            "code": "negative_scale",
            "count": len(neg_scale),
            "sample": neg_scale[:10],
            "message": (
                f"{len(neg_scale)} non-primitive prefab(s) use negative scale (mirroring), which can invert normals or "
                "misalign hitboxes in Miliastra. Use positive scales and rotation instead."
            ),
        })
    if nonuniform_scale:
        nonuniform_scale.sort(key=lambda r: -r["ratio"])
        warnings.append({
            "code": "extreme_nonuniform_scale",
            "count": len(nonuniform_scale),
            "sample": nonuniform_scale[:10],
            "message": (
                f"{len(nonuniform_scale)} non-primitive prefab(s) exceed 2.5x non-uniform scale distortion "
                f"(max {nonuniform_scale[0]['ratio']}x on {nonuniform_scale[0]['name']}), causing UV stretching in-game."
            ),
        })
    if semi_transparent:
        warnings.append({
            "code": "opacity_preview_caveat",
            "severity": "info",
            "count": len(semi_transparent),
            "sample": semi_transparent[:10],
            "message": (
                f"{len(semi_transparent)} entity(s) set opacity < 100%. Note: Blender renders this as semi-transparent, "
                "whereas Yuanxing static-decoration color_argb uses the 4th byte as color-blend strength, not alpha."
            ),
        })
    if plant_collision:
        warnings.append({
            "code": "plant_collision_enabled", "count": len(plant_collision),
            "sample": plant_collision[:10],
            "message": "Vegetation has active collision. Review the full collision_review inventory.",
        })
    if walkable_no_col:
        warnings.append({
            "code": "walkable_collision_disabled",
            "count": len(walkable_no_col),
            "sample": walkable_no_col[:10],
            "message": (
                f"{len(walkable_no_col)} walkable road/stair/bridge/floor entity(s) have collision=False. Verify the actual walkable surface."
            ),
        })
    return metrics, warnings


def check_integrity(scene, args, ugc_mod, ugc_err, catalog_text=None):
    unpacked = [img.name for img in bpy.data.images if img.packed_file is None and img.filepath]
    out = {
        "unpacked_images": len(unpacked),
        "unpacked_sample": unpacked[:10],
        "roundtrip": {"status": "skipped", "reason": "no --request provided"},
    }
    if args.request:
        req_p = Path(args.request)
        saved = json.loads(req_p.read_bytes())
        counts = {k: len(saved.get(k, [])) for k in ("entities", "environments", "lights", "terrains") if isinstance(saved.get(k), list)}
        total = sum(counts.values())
        out["request_counts"] = counts
        out["request_total_sum"] = total
        out["count_note"] = "Sum of entities+environments+lights+terrains; confirm exact billable formula with your target exporter."
        ents = saved.get("entities", [])
        integrity_warnings = []
        if ents:
            prim_cnt = sum(1 for e in ents if 10009001 <= int(e.get("prefab_id", 0)) <= 10009009)
            prim_ratio = round(prim_cnt / len(ents), 3)
            unique_prefabs = len({int(e.get("prefab_id", 0)) for e in ents})
            out["primitive_count"] = prim_cnt
            out["primitive_ratio"] = prim_ratio
            out["unique_prefab_count"] = unique_prefabs
            if prim_ratio > 0.60 and len(ents) >= 30:
                msg = f"{prim_ratio:.0%} of entities are basic primitives (10009001-10009009)."
                out["primitive_note"] = msg
                if not getattr(args, "allow_primitives", False):
                    integrity_warnings.append({
                        "code": "excessive_primitives",
                        "message": msg + " Check whether catalog prefabs fit the intended style and geometry.",
                    })
            ent_metrics, ent_warnings = analyze_request_entities(
                ents, scene_scale=getattr(args, "scene_scale", "auto"), catalog_text=catalog_text
            )
            out.update(ent_metrics)
            integrity_warnings.extend(ent_warnings)
        if args.budget > 0:
            scope = args.budget_scope
            used = len(ents) if scope == "entities" else total
            out.update(budget_scope=scope, budget_count=used, within_budget=used <= args.budget,
                       budget_utilization=round(used / args.budget, 3))
            if used > args.budget:
                integrity_warnings.append({"code": "budget_exceeded", "message": f"{used} items ({scope}) exceed the cap of {args.budget}."})
        if integrity_warnings:
            out["warnings"] = integrity_warnings
        text_name = scene.get("miliastra_ugc_scene_text_name")
        if ugc_mod is None and isinstance(text_name, str) and text_name in bpy.data.texts:
            snap = json.loads(bpy.data.texts[text_name].as_string())
            out["roundtrip"] = check_snapshot_roundtrip(scene, saved, snap, args.ignore_object)
        elif ugc_mod is None:
            out["roundtrip"] = {"status": "skipped", "reason": f"miliastra_ugc_unavailable: {ugc_err}"}
        else:
            try:
                from miliastra_ugc.scene import load_base_scene, transform_rows
                from scene_builder import plugin_request

                modes = resolve_export_modes(args, saved, scene)
                s_map = {int(e["entity_id"]): e for e in saved.get("entities", [])}
                base_scene, rows = load_base_scene(scene), transform_rows(scene)
                tried, rebuilt, mode, mode_src = [], None, None, None
                for mode_try, src in modes:
                    rebuilt_try = plugin_request(scene, base_scene, rows, mode_try)
                    equal = saved == rebuilt_try
                    tried.append({"mode": mode_try, "source": src, "exact_equal": equal})
                    if rebuilt is None or equal:
                        rebuilt, mode, mode_src = rebuilt_try, mode_try, src
                    if equal:
                        break
                r_map = {int(e["entity_id"]): e for e in rebuilt.get("entities", [])}
                max_pos = 0.0
                for eid in set(s_map) & set(r_map):
                    sp, rp = s_map[eid].get("position", {}), r_map[eid].get("position", {})
                    d = sum((float(sp.get(k, 0)) - float(rp.get(k, 0))) ** 2 for k in ("x", "y", "z")) ** 0.5
                    if d > max_pos:
                        max_pos = d
                out["roundtrip"] = {
                    "status": "verified" if (saved == rebuilt and set(s_map) == set(r_map)) else "mismatch",
                    "export_mode": mode,
                    "export_mode_source": mode_src,
                    "modes_tried": tried,
                    "ids_match": set(s_map) == set(r_map),
                    "environments_match": saved.get("environments") == rebuilt.get("environments"),
                    "max_pos_err": round(max_pos, 6),
                    "exact_equal": saved == rebuilt,
                }
            except Exception as exc:
                out["roundtrip"] = {"status": "error", "error": str(exc)}
    return out


def cluster_bottom_vertices(verts, z_min: float, max_pts: int = 9):
    """Select real lowest mesh vertices (within 0.05m of z_min) deduplicated on a 0.2m XY grid."""
    cells = {}
    for v in verts:
        if v.z <= z_min + 0.05:
            cell = (round(v.x / 0.20), round(v.y / 0.20))
            prev = cells.get(cell)
            if prev is None or v.z < prev.z:
                cells[cell] = v
    pts = list(cells.values())
    if len(pts) <= max_pts:
        return pts
    # Keep spread across extreme corners + centroid-nearest points
    pts.sort(key=lambda p: (p.x, p.y))
    step = max(1, len(pts) // max_pts)
    selected = pts[::step][:max_pts]
    return selected


def check_grounding(ent_verts, ent_faces, ent_names, gap_threshold: float, max_findings: int, meta=None, rules=None, ground_z=0.0, scene_scale="auto",
                    catalog_text=None, bed_inverse=None):
    """True bottom-vertex downward BVH probe starting below overhead spans."""
    meta = meta or {}
    catalog_text = catalog_text or {}
    water, aquatic = set(), set()
    for key in ent_verts:
        pid, label = meta.get(key, (None, ""))
        pid = int(pid or 0)
        name = label or ent_names.get(key, str(key))
        role = catalog_text.get(pid, "").split(" ", 1)[0] if pid else ""
        if pid in WATER_IDS or is_water_name(role) or is_water_name(name):
            water.add(key)
        if AQUATIC_RE.search(role) or (AQUATIC_RE.search(name) and not SOLID_RE.search(name)):
            aquatic.add(key)
    # The implicit world plane can coincide with sea level. If a root starts
    # beneath the water, the regular downward probe cannot see its surface.
    water_trees = {}
    through_water = set()
    g_verts, g_faces, face_owner = [], [], []
    bboxes = {}
    for key, verts in ent_verts.items():
        faces = ent_faces[key]
        if not verts or not faces:
            continue
        base = len(g_verts)
        g_verts.extend(verts)
        for f in faces:
            # Support surfaces must face up. Down-facing faces (the entity's own bottom, overhead girders) are
            # excluded, which also removes the coplanar tie that made objects resting flush on a slab read as floating.
            v0, v1, v2 = verts[f[0]], verts[f[1]], verts[f[2]]
            n = (v1 - v0).cross(v2 - v0)
            if n.length > 1e-12 and n.z / n.length > 0.1:
                g_faces.append((base + f[0], base + f[1], base + f[2]))
                face_owner.append(key)
        xs = [v.x for v in verts]
        ys = [v.y for v in verts]
        zs = [v.z for v in verts]
        bboxes[key] = (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))

    bvh = BVHTree.FromPolygons(g_verts, g_faces) if g_faces else None
    down = Vector((0.0, 0.0, -1.0))
    full_floats = []
    overhangs = []
    skipped_keys = []
    world_ground = 0
    ground_tolerance = None
    ground_limit = None
    if ground_z is not None:
        ground_tolerance = min(gap_threshold, 0.05)
        ground_limit = ground_z + ground_tolerance
        # Blender stores world coordinates as float32. Allow rounding at the
        # inclusive boundary and a micrometre for transforms near the origin.
        ground_limit += max(1e-6, abs(ground_limit) * 2**-24)

    for key, (x0, x1, y0, y1, z0, z1) in bboxes.items():
        w, d, h = x1 - x0, y1 - y0, z1 - z0
        if max(w, d) > 80.0 or h < 0.05:
            skipped_keys.append(key)
            continue
        raw_pts = cluster_bottom_vertices(ent_verts[key], z0, max_pts=8)
        cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        inset = min(0.015, 0.1 * min(w, d)) if (w > 0.05 and d > 0.05) else 0.0
        sample_pts = []
        for pt in raw_pts:
            if inset > 0.0:
                dx, dy = cx - pt.x, cy - pt.y
                dist = (dx * dx + dy * dy) ** 0.5
                if dist > inset:
                    pt = Vector((pt.x + dx / dist * inset, pt.y + dy / dist * inset, pt.z))
            sample_pts.append(pt)
        sample_pts.append(Vector((cx, cy, z0)))
        gaps = []
        support_kinds = set()
        hits_names = set()
        for sp in sample_pts:
            if bvh is None:
                gaps.append(None)
                continue
            origin = Vector((sp.x, sp.y, sp.z + 0.05))
            gap = None
            for _ in range(16):
                loc, _norm, fidx, _dist = bvh.ray_cast(origin, down, 50.0)
                if loc is None:
                    break
                owner = face_owner[fidx]
                submerged = owner in water and key not in aquatic and key not in water
                if submerged:
                    through_water.add(key)
                if owner == key or submerged:
                    origin = loc + Vector((0.0, 0.0, -1e-4))
                    continue
                gap = sp.z - loc.z
                sname = ent_names.get(owner, str(owner))
                hits_names.add(sname)
                support_kinds.add("water" if owner in water else "solid")
                break
            gaps.append(gap)

        valid = [g for g in gaps if g is not None]
        miss_cnt = sum(1 for g in gaps if g is None)
        if not valid and ground_limit is not None and z0 <= ground_limit:
            if key not in aquatic and key not in water and key not in through_water:
                for wet in water:
                    if wet not in bboxes:
                        continue
                    xa, xb, ya, yb, za, zb = bboxes[wet]
                    if z0 < za or z0 > zb + .05 or x0 > xb or x1 < xa or y0 > yb or y1 < ya:
                        continue
                    if wet not in water_trees:
                        water_trees[wet] = BVHTree.FromPolygons(ent_verts[wet], ent_faces[wet], all_triangles=True)
                    if any(water_trees[wet].ray_cast((p.x, p.y, zb+.1), down, zb+.16-z0)[0] is not None
                           for p in sample_pts):
                        through_water.add(key)
                        break
            if key not in through_water:
                world_ground += 1
                continue
        if not valid:
            full_floats.append({
                "key": key, "name": ent_names.get(key, str(key)),
                "bottom_z": round(z0, 3), "samples": len(sample_pts), "missing_support_pts": miss_cnt,
                "min_gap": None, "max_gap": None, "support_kinds": ["none"],
                "water_bypassed": key in through_water,
            })
        elif min(valid) > gap_threshold:
            full_floats.append({
                "key": key, "name": ent_names.get(key, str(key)),
                "bottom_z": round(z0, 3), "samples": len(sample_pts), "missing_support_pts": miss_cnt,
                "min_gap": round(min(valid), 3), "max_gap": round(max(valid), 3),
                "support_kinds": sorted(support_kinds), "support_below": sorted(hits_names)[:3],
            })
        elif max(valid) > gap_threshold or miss_cnt > 0:
            overhangs.append({
                "key": key, "name": ent_names.get(key, str(key)),
                "bottom_z": round(z0, 3), "samples": len(sample_pts), "missing_support_pts": miss_cnt,
                "min_gap": round(min(valid), 3), "max_gap": round(max(valid), 3),
                "support_kinds": sorted(support_kinds), "support_below": sorted(hits_names)[:3],
            })

    full_floats.sort(key=lambda r: (r["min_gap"] is not None, -(r["min_gap"] or 999.0)))
    overhangs.sort(key=lambda r: (-r["missing_support_pts"], -(r["max_gap"] or 0.0)))
    rules = rules or {"name_prefixes": [], "prefab_ids": set(), "entity_ids": set()}
    full_floats, full_clusters = annotate_and_cluster(full_floats, meta, rules)
    overhangs, over_clusters = annotate_and_cluster(overhangs, meta, rules)
    # unexpected first, so --max-findings never hides a real defect behind designed floats
    full_floats.sort(key=lambda r: r["expected"])
    overhangs.sort(key=lambda r: r["expected"])
    unexpected_full = sum(1 for r in full_floats if not r["expected"])
    unexpected_over = sum(1 for r in overhangs if not r["expected"])
    expected_full = len(full_floats) - unexpected_full
    expected_over = len(overhangs) - unexpected_over
    checked_cnt = max(len(bboxes) - len(skipped_keys), 1)
    expected_matched_total = expected_full + expected_over
    expected_declared_ids = len(rules["entity_ids"])
    expected_float_ratio = round(max(expected_matched_total, expected_declared_ids) / checked_cnt, 3)
    suspicious_expected = [
        r for r in (full_floats + overhangs)
        if r["expected"] and any(k in r["name"].lower() for k in STRUCTURAL_GROUND_KW)
    ]
    grounding_warnings = []
    expected_float_limit = 0.35 if scene_scale in ("town", "interior") else 0.15
    if expected_float_ratio > expected_float_limit and max(expected_matched_total, expected_declared_ids) >= 5:
        grounding_warnings.append({
            "code": "excessive_expected_float",
            "message": (
                f"{max(expected_matched_total, expected_declared_ids)}/{checked_cnt} ({expected_float_ratio:.0%}) "
                f"entities are exempted via expected_float/float_ok (> {expected_float_limit:.0%} for {scene_scale} scale). "
                "Architectural towns naturally allow up to 35% for eaves, hanging lanterns, gables, and wall trims; "
                "verify exemptions visually so real floating props are not masked."
            ),
        })
    if len(suspicious_expected) >= 3:
        grounding_warnings.append({
            "code": "structural_expected_float",
            "message": (
                f"{len(suspicious_expected)} exempted float/overhang entities have grounded structural or terrain names "
                f"(e.g. {', '.join(r['name'] for r in suspicious_expected[:4])}). Fix real support instead of mass-exempting."
            ),
        })
    del bvh  # Release the full tree before indexing non-foliage surfaces.
    planting = check_planting(ent_verts, ent_faces, bboxes, ent_names, meta, catalog_text or {},
                              (g_verts, g_faces, face_owner), bed_inverse or {}, max_findings)
    if planting["planting_review_count"]:
        grounding_warnings.append({
            "code": "planting_surface_review",
            "count": planting["planting_review_count"],
            "message": f"{planting['planting_review_count']} plants need root and planting surface review.",
        })
    return {
        **planting,
        "note": (
            f"Real bottom-vertex BVH probe (up to 9 clustered foot/bottom vertices per entity, gap_threshold={gap_threshold}m). "
            "Starts below overhead spans. Each list shows up to --max-findings candidates, unexpected entries first, "
            "and up to 60 clusters computed across all candidates."
        ),
        "scene_scale": scene_scale,
        "gap_threshold_m": gap_threshold,
        "ground_z_m": ground_z,
        "world_ground_tolerance_m": ground_tolerance,
        "total_candidate_count": len(full_floats) + len(overhangs) + planting["planting_candidate_count"],
        "candidates_truncated": max(len(full_floats), len(overhangs), planting["planting_candidate_count"]) > max_findings,
        "evaluated_entity_count": len(bboxes),
        "checked_entities": len(bboxes) - len(skipped_keys),
        "skipped_macro_entities": len(skipped_keys),
        "coverage_exclusions": {"over_80m_or_thinner_than_5cm": skipped_keys},
        "world_ground_entities": world_ground,
        "water_surface_count": len(water),
        "water_bypassed_count": len(through_water),
        "full_float_count": len(full_floats),
        "partial_overhang_count": len(overhangs),
        "expected_full_float_count": expected_full,
        "expected_partial_overhang_count": expected_over,
        "unexpected_full_float_count": unexpected_full,
        "unexpected_partial_overhang_count": unexpected_over,
        "expected_float_ratio": expected_float_ratio,
        "suspicious_expected_float_count": len(suspicious_expected),
        "warnings": grounding_warnings,
        "expected_rules": {"name_prefixes": rules["name_prefixes"], "prefab_ids": sorted(rules["prefab_ids"]),
                           "entity_ids": expected_declared_ids},
        "full_float_clusters": full_clusters[:60],
        "partial_overhang_clusters": over_clusters[:60],
        "full_float_candidates": full_floats[:max_findings],
        "partial_overhang_candidates": overhangs[:max_findings],
    }


def check_coplanar(ent_verts, ent_faces, ent_names, max_findings: int):
    """Fast horizontal-slab AABB pre-filter for near-coplanar upward surfaces visible from +1.55m eye height."""
    up_boxes = []
    g_verts, g_faces, face_owner = [], [], []
    for key, verts in ent_verts.items():
        faces = ent_faces[key]
        if not verts or not faces:
            continue
        base = len(g_verts)
        g_verts.extend(verts)
        up_pts = []
        for f in faces:
            v0, v1, v2 = verts[f[0]], verts[f[1]], verts[f[2]]
            g_faces.append((base + f[0], base + f[1], base + f[2]))
            face_owner.append(key)
            n = (v1 - v0).cross(v2 - v0)
            if n.length > 1e-8 and (n.z / n.length) > 0.85:
                up_pts.extend((v0, v1, v2))
        if up_pts:
            xs = [p.x for p in up_pts]
            ys = [p.y for p in up_pts]
            zs = [p.z for p in up_pts]
            area = (max(xs) - min(xs)) * (max(ys) - min(ys))
            if area >= 1.0 and (max(zs) - min(zs)) <= 0.15:
                up_boxes.append((key, min(xs), max(xs), min(ys), max(ys), max(zs)))

    bvh = BVHTree.FromPolygons(g_verts, g_faces) if g_faces else None
    down = Vector((0.0, 0.0, -1.0))
    pairs = []
    for i in range(len(up_boxes)):
        ka, ax0, ax1, ay0, ay1, az = up_boxes[i]
        for j in range(i + 1, len(up_boxes)):
            kb, bx0, bx1, by0, by1, bz = up_boxes[j]
            dz = abs(az - bz)
            if dz > 0.012:
                continue
            ox = min(ax1, bx1) - max(ax0, bx0)
            oy = min(ay1, by1) - max(ay0, by0)
            if ox > 0.35 and oy > 0.35 and (ox * oy) >= 0.5:
                cx = (max(ax0, bx0) + min(ax1, bx1)) * 0.5
                cy = (max(ay0, by0) + min(ay1, by1)) * 0.5
                visible = True
                if bvh is not None:
                    loc, _, fidx, _ = bvh.ray_cast(Vector((cx, cy, max(az, bz) + 1.55)), down, 2.0)
                    if loc is not None and face_owner[fidx] not in (ka, kb) and loc.z > max(az, bz) + 0.03:
                        visible = False
                if visible:
                    pairs.append({
                        "a": [str(ka), ent_names.get(ka, str(ka))],
                        "b": [str(kb), ent_names.get(kb, str(kb))],
                        "dz": round(dz, 5),
                        "aabb_overlap_xy_m2": round(ox * oy, 3),
                        "sample_xyz": [round(cx, 2), round(cy, 2), round(max(az, bz), 2)],
                    })

    pairs.sort(key=lambda r: (-r["aabb_overlap_xy_m2"], r["dz"]))
    severe = [p for p in pairs if p["dz"] <= 0.005 and p["aabb_overlap_xy_m2"] >= 1.0]
    coplanar_warnings = []
    if severe:
        top = severe[0]
        coplanar_warnings.append({
            "code": "severe_coplanar_zfight",
            "count": len(severe),
            "message": (
                f"{len(severe)} coplanar pair(s) have dz <= 5mm and overlap >= 1.0 m^2 "
                f"(worst: '{top['a'][1]}' vs '{top['b'][1]}', dz={top['dz']}m, overlap={top['aabb_overlap_xy_m2']} m^2). "
                "Offset one surface by 10-20mm or trim the overlap to eliminate z-fighting."
            ),
        })
    return {
        "note": (
            "Horizontal-slab AABB pre-filter (upward normal.z > 0.85, z_span <= 0.15m, dz <= 0.012m) "
            "visible from +1.55m eye height. Not exact 2D triangle clipping; may miss tilted ramps or over-flag concave shapes."
        ),
        "candidate_count": len(pairs),
        "total_candidate_count": len(pairs),
        "candidates_truncated": len(pairs) > max_findings,
        "severe_count": len(severe),
        "warnings": coplanar_warnings,
        "coplanar_candidates": pairs[:max_findings],
    }


CLIPPING_SEMANTICS = {
    "railing": ("栏", "护栏", "围栏", "rail", "balustrade", "fence"),
    "lantern": ("灯笼", "石灯", "路灯", "壁灯", "lantern", "lamp"),
    "rock": ("山石", "岩石", "景石", "巨石", "石块", "rock", "boulder"),
    "foliage": ("竹", "树", "松", "柏", "灌木", "tree", "pine", "bamboo", "bush", "foliage"),
    "furniture": ("绘马", "架", "桌", "椅", "凳", "摊", "柜", "花盆", "盆景", "rack", "ema", "table", "chair", "bench", "stall", "planter"),
    "window_door": ("窗", "门", "window", "door"),
    "sign_awning": ("招牌", "雨棚", "遮阳", "门帘", "匾", "sign", "awning", "curtain", "plaque"),
    "roof": ("屋顶", "瓦顶", "亭顶", "坡顶", "roof", "eave"),
    "wall": ("墙", "山墙", "wall", "gable"),
    "road_stair": ("青石铺面", "石质平台", "桥面", "栈道", "路面", "道路", "街道", "石阶", "台阶", "楼梯", "步道", "阶梯", "road", "street", "stair", "step", "walkway", "sidewalk", "path"),
    "pier": ("桥墩", "墩", "栈柱", "pier", "pylon", "stilt"),
    "building": ("民居", "商铺", "楼", "房", "阁", "殿", "亭", "塔", "house", "shop", "building", "hall", "pavilion", "inn", "tavern"),
}


def _semantic_cats(name: str, catalog_desc: str = "") -> set[str]:
    low = f"{name} {catalog_desc}".lower()
    return {cat for cat, kws in CLIPPING_SEMANTICS.items() if any(k in low for k in kws)}


def _clip_rule(cats_a: set[str], cats_b: set[str]) -> str | None:
    if ("railing" in cats_a and cats_b & {"lantern", "rock", "foliage", "furniture"}) or (
        "railing" in cats_b and cats_a & {"lantern", "rock", "foliage", "furniture"}
    ):
        return "prop_or_rock_into_railing"
    if ("lantern" in cats_a and cats_b & {"furniture", "sign_awning"}) or (
        "lantern" in cats_b and cats_a & {"furniture", "sign_awning"}
    ):
        return "lantern_into_prop_or_sign"
    if ("window_door" in cats_a and cats_b & {"sign_awning", "foliage"}) or (
        "window_door" in cats_b and cats_a & {"sign_awning", "foliage"}
    ):
        return "sign_awning_or_foliage_blocking_opening"
    if ("roof" in cats_a and "foliage" in cats_b) or ("roof" in cats_b and "foliage" in cats_a):
        return "foliage_into_roof"
    if ("roof" in cats_a and "wall" in cats_b) or ("roof" in cats_b and "wall" in cats_a):
        return "wall_protruding_through_roof"
    if ("road_stair" in cats_a and cats_b & {"rock", "foliage"}) or (
        "road_stair" in cats_b and cats_a & {"rock", "foliage"}
    ):
        return "rock_or_foliage_blocking_path"
    if ("pier" in cats_a and cats_b & {"wall", "building"}) or (
        "pier" in cats_b and cats_a & {"wall", "building"}
    ):
        return "pier_into_wall_or_building"
    return None


def check_clipping(ent_verts, ent_faces, ent_names, max_findings: int, meta=None, catalog_text=None):
    """Semantic BVH mesh-overlap detector for prop/rock/foliage/wall/road/pier clipping."""
    meta = meta or {}
    catalog_text = catalog_text or {}
    bboxes = {}
    cats = {}
    total_non_macro = 0
    skipped_large, unclassified = [], []
    for key, verts in ent_verts.items():
        faces = ent_faces[key]
        if not verts or not faces:
            continue
        xs = [v.x for v in verts]
        ys = [v.y for v in verts]
        zs = [v.z for v in verts]
        x0, x1, y0, y1, z0, z1 = min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)
        if max(x1 - x0, y1 - y0) > 80.0:
            skipped_large.append(key)
            continue
        total_non_macro += 1
        pid, _ = meta.get(key, (None, ""))
        cat_desc = catalog_text.get(int(pid), "") if pid is not None else ""
        label = meta.get(key, (None, ""))[1] or ent_names.get(key, str(key))
        c = _semantic_cats(label, cat_desc)
        if NON_WALKABLE_PART.search(label):
            c.discard("road_stair")
        if is_vegetation(label, cat_desc):
            c.add("foliage")
        if not c:
            unclassified.append(key)
            continue
        bboxes[key] = (x0, x1, y0, y1, z0, z1)
        cats[key] = c

    keys = sorted(bboxes, key=lambda k: bboxes[k][0])
    bvhs = {}

    def get_bvh(k):
        b = bvhs.get(k)
        if b is None:
            b = BVHTree.FromPolygons(ent_verts[k], ent_faces[k])
            bvhs[k] = b
        return b

    findings = []
    for i in range(len(keys)):
        left = keys[i]
        ax0, ax1, ay0, ay1, az0, az1 = bboxes[left]
        for j in range(i + 1, len(keys)):
            right = keys[j]
            bx0, bx1, by0, by1, bz0, bz1 = bboxes[right]
            if bx0 >= ax1:
                break
            ox = min(ax1, bx1) - max(ax0, bx0)
            oy = min(ay1, by1) - max(ay0, by0)
            oz = min(az1, bz1) - max(az0, bz0)
            if ox < 0.08 or oy < 0.08 or oz < 0.08 or (ox * oy * oz) < 0.015:
                continue

            # Keep historical pair orientation after the spatial sweep.
            ka, kb = sorted((left, right), key=str)
            ca = cats[ka]
            rule = _clip_rule(ca, cats[kb])
            if not rule:
                continue

            if rule == "wall_protruding_through_roof":
                roof_k = ka if "roof" in ca else kb
                wall_k = kb if roof_k == ka else ka
                roof_z0 = bboxes[roof_k][4]
                wall_z1 = bboxes[wall_k][5]
                if wall_z1 <= roof_z0 + 0.20:
                    continue

            hits = get_bvh(ka).overlap(get_bvh(kb))
            if rule == "wall_protruding_through_roof" and hits:
                roof_k = ka if "roof" in ca else kb
                roof_z0 = bboxes[roof_k][4]
                r_verts = ent_verts[roof_k]
                r_faces = ent_faces[roof_k]
                upper_hits = []
                for pair in hits:
                    r_fidx = pair[0] if roof_k == ka else pair[1]
                    f = r_faces[r_fidx]
                    cz = (r_verts[f[0]].z + r_verts[f[1]].z + r_verts[f[2]].z) / 3.0
                    if cz > roof_z0 + 0.15:
                        upper_hits.append(pair)
                hits = upper_hits

            if len(hits) >= 2:
                eff_rule = rule
                severity = "warning"
                if rule == "wall_protruding_through_roof":
                    roof_k = ka if "roof" in ca else kb
                    wall_k = kb if roof_k == ka else ka
                    roof_z1 = bboxes[roof_k][5]
                    wall_z1 = bboxes[wall_k][5]
                    if wall_z1 > roof_z1 + 0.35:
                        eff_rule = "roof_embedded_in_wall"
                        severity = "info"
                findings.append({
                    "rule": eff_rule,
                    "severity": severity,
                    "a": [str(ka), ent_names.get(ka, str(ka))],
                    "b": [str(kb), ent_names.get(kb, str(kb))],
                    "overlap_xyz": [round(ox, 2), round(oy, 2), round(oz, 2)],
                    "overlap_m3": round(ox * oy * oz, 3),
                    "tri_hits": len(hits),
                })

    findings.sort(key=lambda r: (r.get("severity") == "info", -r["overlap_m3"], -r["tri_hits"], r["a"][0], r["b"][0]))
    unclassified_ratio = round(1.0 - (len(bboxes) / total_non_macro), 3) if total_non_macro else 0.0
    actionable_count = sum(1 for r in findings if r.get("severity") != "info")
    info_count = len(findings) - actionable_count
    return {
        "note": (
            "Semantic BVH mesh-overlap detector across railings, props, rocks, foliage, openings, walls, roofs, roads, and piers "
            "(overlap >= 0.015 m^3, >= 2 intersecting triangle pairs). Side-wing/waist eaves embedded into taller walls are labeled "
            "roof_embedded_in_wall (severity=info)."
        ),
        "classified_entity_count": len(bboxes),
        "total_checked_entities": total_non_macro,
        "unclassified_ratio": unclassified_ratio,
        "unclassified_count": len(unclassified),
        "skipped_large_count": len(skipped_large),
        "coverage_exclusions": {"unclassified": unclassified, "over_80m": skipped_large},
        "candidate_count": actionable_count,
        "info_candidate_count": info_count,
        "total_candidate_count": len(findings),
        "candidates_truncated": len(findings) > max_findings,
        "clipping_candidates": findings[:max_findings],
    }


def check_composition(ent_verts, ent_names, meta=None, yaws=None, rules=None, scene_scale="auto",
                      max_findings=30, allow_primitives=False, composition_goals=(), catalog_text=None,
                      backdrop_prefixes=(), ground_z=None, detail_ids=None, expected_assemblies=None):
    """Macro composition diagnostics: clone-army grids, repeated/adjacent building prefabs, flat skylines, single flat tiers, living-detail sparsity, broken cliffs, primitive stacking."""
    meta = meta or {}
    yaws = yaws or {}
    catalog_text = catalog_text or {}
    rules = rules or {"name_prefixes": [], "prefab_ids": set(), "entity_ids": set()}

    ground_flat_kw = ("地面", "地基", "地板", "广场", "路面", "街道", "道路", "台基", "foundation", "ground", "floor", "plaza", "road", "street", "terrain", "platform", "slab", "apron", "courtyard")
    structural_skip_kw = (
        "栏", "柱", "梁", "椽", "瓦", "门框", "窗", "阶", "梯", "堤", "坝", "码头", "栈桥", "航道", "水渠", "拱",
        "rail", "pillar", "column", "beam", "rafter", "tile", "frame", "stair", "step", "plank", "fence", "post",
        "bridge", "pier", "dock", "wharf", "quay", "seawall", "aqueduct", "viaduct", "dam", "sluice", "arch",
    )
    foliage_kw = ("树", "花", "草", "竹", "松", "藤", "灌木", "tree", "pine", "bamboo", "flower", "grass", "vine", "shrub", "bush")
    detail_kw = foliage_kw + (
        "灯", "伞", "棚", "摊", "船", "舟", "旗", "幡", "牌坊",
        "匾", "桥", "栈", "桶", "箱", "桌", "椅", "狮", "盆", "罐", "井", "车", "货", "钟", "鼓",
        "lantern", "lamp",
        "stall", "awning", "canopy", "boat", "ship", "flag", "banner", "arch", "gate", "bridge",
        "pier", "barrel", "crate", "cart", "table", "chair", "sign", "pot", "well", "bell", "statue",
    )
    rock_kw = ("山石", "景石", "巨石", "石块", "近石", "岩石", "假山", "rock", "boulder", "crag")
    bd_prefixes = tuple(p.strip().lower() for p in backdrop_prefixes if p and p.strip())
    if not bd_prefixes:
        bd_prefixes = ("背景山", "远山", "背景·", "backdrop")

    detail_sources = collections.Counter()
    boxes = []
    for key, verts in ent_verts.items():
        if not verts:
            continue
        xs = [v[0] for v in verts]
        ys = [v[1] for v in verts]
        zs = [v[2] for v in verts]
        lo = (min(xs), min(ys), min(zs))
        hi = (max(xs), max(ys), max(zs))
        sx, sy, sz = hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]
        name = ent_names.get(key, str(key))
        pid, _ = meta.get(key, (None, name))
        cat_desc = catalog_text.get(int(pid), "") if pid is not None else ""
        lname = f"{name} {cat_desc}".lower()
        name_low = name.lower()
        is_water = pid in WATER_IDS or is_water_name(name)
        is_ground = any(k in lname for k in ground_flat_kw)
        is_backdrop = not is_water and name_low.startswith(bd_prefixes)
        is_foliage = any(k in lname for k in foliage_kw)
        is_rock = (not is_water) and any(k in lname for k in rock_kw)
        is_detail = (not is_water) and any(k in lname for k in detail_kw)
        if detail_ids is not None:
            if key in detail_ids:
                detail_sources["entity_id"] += 1
        elif is_detail:
            source = "catalog" if any(k in cat_desc.lower() for k in detail_kw) else "name"
            detail_sources[source] += 1
        is_expected_float = expected_float_rule(key, name, pid, rules) is not None
        boxes.append({
            "key": key, "name": name, "lname": lname, "pid": pid,
            "yaw": float(yaws.get(key, 0.0)),
            "lo": lo, "hi": hi,
            "cx": (lo[0] + hi[0]) * 0.5, "cy": (lo[1] + hi[1]) * 0.5,
            "sx": sx, "sy": sy, "sz": sz, "footprint": sx * sy,
            "is_water": is_water, "is_ground": is_ground, "is_backdrop": is_backdrop, "is_rock": is_rock,
            "is_foliage": is_foliage, "is_detail": is_detail, "is_expected_float": is_expected_float,
        })

    s_lo_x = min((b["lo"][0] for b in boxes), default=0.0)
    s_hi_x = max((b["hi"][0] for b in boxes), default=0.0)
    s_lo_y = min((b["lo"][1] for b in boxes), default=0.0)
    s_hi_y = max((b["hi"][1] for b in boxes), default=0.0)
    scene_span = max(s_hi_x - s_lo_x, s_hi_y - s_lo_y)

    eff_scale = infer_scene_scale(scene_span, len(boxes)) if scene_scale == "auto" else scene_scale

    # 1. Clone-army check: repeated volumetric architectural/building blocks aligned orthogonally
    clone_groups = collections.defaultdict(list)
    for b in boxes:
        if b["is_water"] or b["is_ground"] or b["is_backdrop"] or b["is_rock"] or b["is_foliage"]:
            continue
        if any(k in b["lname"] for k in structural_skip_kw):
            continue
        if min(b["sx"], b["sy"]) >= 1.2 and b["footprint"] >= 4.0 and b["sz"] >= 1.8:
            dims = tuple(sorted((round(b["sx"], 1), round(b["sy"], 1))))
            sig = (int(b["pid"]) if b["pid"] is not None else 0, dims[0], dims[1], round(b["sz"], 1))
            clone_groups[sig].append(b)

    clone_clusters = []
    for sig, grp in clone_groups.items():
        if len(grp) < 4:
            continue
        cells = {(round(b["cx"] / 2.5), round(b["cy"] / 2.5)) for b in grp}
        if len(cells) < 4:
            continue
        ortho = sum(1 for b in grp if min(abs(b["yaw"] % 90.0), 90.0 - abs(b["yaw"] % 90.0)) < 5.0)
        ortho_pct = round(100.0 * ortho / len(grp), 1)
        clone_clusters.append({
            "prefab_id": sig[0],
            "size_m": [sig[1], sig[2], sig[3]],
            "count": len(grp),
            "aligned_orthogonal_pct": ortho_pct,
            "sample_names": [b["name"] for b in grp[:5]],
        })
    clone_clusters.sort(key=lambda c: -c["count"])

    # 1b. Building prefab reuse: the same official building prefab repeated regardless of yaw, scale or alignment.
    modular_part_kw = ("墙", "屋顶", "檐", "wall", "roof", "eave")
    building_reuse = collections.defaultdict(list)
    for b in boxes:
        if b["pid"] is None or 10009001 <= int(b["pid"]) <= 10009009:
            continue
        if b["is_water"] or b["is_ground"] or b["is_backdrop"] or b["is_rock"] or b["is_foliage"] or b["is_detail"]:
            continue
        if any(k in b["lname"] for k in structural_skip_kw + modular_part_kw):
            continue
        if min(b["sx"], b["sy"]) >= 1.2 and b["footprint"] >= 4.0 and b["sz"] >= 1.8:
            building_reuse[int(b["pid"])].append(b)
    building_instances = sum(len(g) for g in building_reuse.values())
    building_variety = round(len(building_reuse) / building_instances, 3) if building_instances else None
    reused_buildings = sorted(
        ({"prefab_id": pid, "count": len(g), "sample_names": [b["name"] for b in g[:5]]}
         for pid, g in building_reuse.items() if len(g) >= 3),
        key=lambda c: -c["count"],
    )
    adjacent_duplicates = []
    for pid, g in building_reuse.items():
        if len(g) < 2:
            continue
        for i in range(len(g)):
            b1 = g[i]
            for j in range(i + 1, len(g)):
                b2 = g[j]
                gx = max(0.0, max(b1["lo"][0], b2["lo"][0]) - min(b1["hi"][0], b2["hi"][0]))
                gy = max(0.0, max(b1["lo"][1], b2["lo"][1]) - min(b1["hi"][1], b2["hi"][1]))
                edge_gap = math.hypot(gx, gy)
                cdist = math.hypot(b1["cx"] - b2["cx"], b1["cy"] - b2["cy"])
                span_ref = max(b1["sx"], b1["sy"], b2["sx"], b2["sy"])
                if edge_gap < 6.0 or cdist < span_ref * 1.5:
                    adjacent_duplicates.append({
                        "prefab_id": pid,
                        "a": b1["name"],
                        "b": b2["name"],
                        "edge_gap_m": round(edge_gap, 2),
                        "center_dist_m": round(cdist, 2),
                    })
    adjacent_duplicates.sort(key=lambda r: (r["edge_gap_m"], r["center_dist_m"]))

    # 2. Skyline ratio check: max architectural roofline vs median roofline
    solid_non_water = [b for b in boxes if not b["is_water"]]
    ground_tops = [b["hi"][2] for b in solid_non_water if b["is_ground"] and not b["is_expected_float"]]
    architecture = [b for b in solid_non_water if not b["is_backdrop"] and not b["is_foliage"]
                    and not b["is_ground"] and b["sz"] >= 1.2]
    if ground_z is not None:
        base_z, base_source = ground_z, "explicit"
    elif ground_tops:
        base_z, base_source = median(ground_tops), "ground_top_median"
    elif architecture:
        base_z, base_source = median(b["lo"][2] for b in architecture), "architecture_base_median"
    else:
        base_z, base_source = 0.0, "world_origin"
    skyline = architecture or [b for b in solid_non_water if not b["is_ground"] and b["sz"] >= 1.0]
    heights = [b["hi"][2] - base_z for b in skyline if b["hi"][2] > base_z]
    arch_max_h = round(max(heights), 2) if heights else 0.0
    arch_med_h = round(median(heights), 2) if heights else 0.0
    skyline_ratio = round(arch_max_h / arch_med_h, 2) if arch_med_h > 0.5 else None

    # 3. Terrace elevation tiers: significant distinct ground/walkable base Z bands (>= 1.5m apart)
    tier_zs = sorted(
        b["lo"][2]
        for b in solid_non_water
        if not b["is_backdrop"] and not b["is_foliage"] and not b["is_expected_float"] and b["footprint"] >= 3.0
    )
    tiers = []
    for z in tier_zs:
        if not tiers or z - tiers[-1][0] >= 1.5:
            tiers.append([z, 1])
        else:
            tiers[-1][1] += 1
    significant_tiers = [round(t[0], 2) for t in tiers if t[1] >= 2]
    if not significant_tiers and tiers:
        significant_tiers = [round(tiers[0][0], 2)]

    # 4. Living detail & foliage ratio
    detail_count = sum(detail_sources.values())
    foliage_count = sum(1 for b in boxes if b["is_foliage"])
    living_detail_ratio = round(detail_count / max(len(boxes), 1), 3)

    # 5. Backdrop continuity (cliffs / mountains forming enclosing silhouette)
    cliffs = [b for b in boxes if b["is_backdrop"] and (b["sz"] >= 3.0 or b["footprint"] >= 8.0)]
    backdrop_status = "none"
    backdrop_max_gap = 0.0
    backdrop_worst_pairs = []
    if len(cliffs) == 1:
        backdrop_status = "single_peak"
    elif len(cliffs) >= 2:
        nearest_pairs = []
        for i, c1 in enumerate(cliffs):
            best = 1e9
            best_other = None
            for j, c2 in enumerate(cliffs):
                if i == j:
                    continue
                gx = max(0.0, max(c1["lo"][0], c2["lo"][0]) - min(c1["hi"][0], c2["hi"][0]))
                gy = max(0.0, max(c1["lo"][1], c2["lo"][1]) - min(c1["hi"][1], c2["hi"][1]))
                gap = (gx * gx + gy * gy) ** 0.5
                if gap < best:
                    best = gap
                    best_other = c2
            nearest_pairs.append({
                "a": c1["name"],
                "b": best_other["name"] if best_other else "",
                "gap_m": round(best, 2),
                "a_xy": [round(c1["cx"], 1), round(c1["cy"], 1)],
            })
        nearest_pairs.sort(key=lambda r: -r["gap_m"])
        backdrop_max_gap = nearest_pairs[0]["gap_m"]
        backdrop_worst_pairs = nearest_pairs[:5]
        backdrop_status = "fragmented" if backdrop_max_gap > 5.0 else "continuous"

    # Assemble macro composition warnings
    warnings = []
    if detail_ids is not None:
        unknown = sorted(detail_ids.difference(b["key"] for b in boxes))
        if unknown:
            warnings.append({
                "code": "unknown_detail_ids", "count": len(unknown), "sample": unknown[:10],
                "message": "Some --detail-ids did not match evaluated GIL entity IDs. Check visibility and IDs.",
            })
    if eff_scale == "town":
        ortho_clones = [c for c in clone_clusters if c["aligned_orthogonal_pct"] >= 85.0]
        if ortho_clones:
            warnings.append({
                "code": "clone_army_grid",
                "message": (
                    f"{len(ortho_clones)} building/mass group(s) repeat >=4 times with >=85% orthogonal alignment "
                    f"(largest: {ortho_clones[0]['count']}x {ortho_clones[0]['size_m']}m). Inspect shared views. Keep intentional rows or vary massing at decision points."
                ),
            })
        if "landmark" in composition_goals and architecture and len(heights) >= 4 and skyline_ratio is not None and skyline_ratio < 1.8:
            warnings.append({
                "code": "flat_skyline",
                "message": (
                    f"Architectural skyline_ratio is {skyline_ratio} (< 1.8): max height {arch_max_h}m vs median {arch_med_h}m. "
                    "Check the ground baseline and landmark silhouette from the intended approach before changing height."
                ),
            })
        if "terraces" in composition_goals and len(significant_tiers) < 2:
            warnings.append({
                "code": "single_flat_tier",
                "message": (
                    f"Only {len(significant_tiers)} ground elevation tier detected ({significant_tiers}). "
                    "Stepped towns/harbors need >= 2 distinct elevation terraces (>= 1.5m apart) linked by stone stairs or ramps."
                ),
            })
    if eff_scale in ("cottage", "town") and reused_buildings:
        top = reused_buildings[0]
        warnings.append({
            "code": "repeated_building_prefab",
            "message": (
                f"{len(reused_buildings)} building prefab(s) appear >= 3 times (largest: prefab {top['prefab_id']} x{top['count']}; "
                f"building variety {building_variety}). Check for unintended copies in player views. "
                "Vary the roof, entrance or massing where the design calls for different buildings."
            ),
        })
    if eff_scale in ("cottage", "town") and adjacent_duplicates:
        top_adj = adjacent_duplicates[0]
        warnings.append({
            "code": "adjacent_duplicate_building",
            "message": (
                f"{len(adjacent_duplicates)} pair(s) of identical building prefab are placed as direct neighbors "
                f"(closest: prefab {top_adj['prefab_id']} '{top_adj['a']}' & '{top_adj['b']}', edge gap {top_adj['edge_gap_m']}m). "
                "Keep planned repetition. For unwanted duplicates, compare a new facade or a different site."
            ),
        })
    if eff_scale in ("cottage", "town", "interior") and len(boxes) >= 15 and living_detail_ratio < 0.15:
        warnings.append({
            "code": "sparse_living_detail",
            "message": (
                f"living_detail_ratio is {living_detail_ratio} ({detail_count}/{len(boxes)} props/foliage, < 0.15). "
                "Check the classification and inspect key views against the intended activity before adding props."
            ),
        })
    if "ridge" in composition_goals and backdrop_status == "fragmented":
        warnings.append({
            "code": "disjointed_backdrop",
            "message": (
                f"{len(cliffs)} backdrop cliffs/rocks have isolated gaps up to {backdrop_max_gap}m (> 5.0m). "
                "Check gaps in the target views and preserve intentional openings."
            ),
        })
    prim_cnt = sum(1 for b in boxes if b["pid"] is not None and 10009001 <= int(b["pid"]) <= 10009009)
    prim_ratio = round(prim_cnt / max(len(boxes), 1), 3) if any(b["pid"] is not None for b in boxes) else None
    if (not allow_primitives) and eff_scale in ("cottage", "town", "interior") and len(boxes) >= 30 and prim_ratio is not None and prim_ratio > 0.60:
        warnings.append({
            "code": "excessive_primitives",
            "message": (
                f"primitive_ratio is {prim_ratio:.0%} ({prim_cnt}/{len(boxes)}, > 60%) on a {eff_scale}-scale scene. "
                "For intentional primitive builds use --allow-primitives. Otherwise check where a prefab improves the silhouette or fit."
            ),
        })

    assemblies, assembly_warnings = assembly_repetition(boxes, ent_verts, meta, max_findings, expected_assemblies)
    warnings.extend(assembly_warnings)
    return {
        **assemblies,
        "scene_scale": eff_scale,
        "scene_scale_mode": scene_scale,
        "scene_span_m": round(scene_span, 2),
        "total_entities": len(boxes),
        "primitive_ratio": prim_ratio,
        "skyline_ratio": skyline_ratio,
        "skyline_base_z_m": round(base_z, 3),
        "skyline_base_source": base_source,
        "skyline_sample_count": len(heights),
        "arch_max_height_m": arch_max_h,
        "arch_median_height_m": arch_med_h,
        "terrace_tiers": len(significant_tiers),
        "terrace_tier_zs": significant_tiers,
        "living_detail_count": detail_count,
        "foliage_count": foliage_count,
        "living_detail_ratio": living_detail_ratio,
        "living_detail_method": "entity_ids" if detail_ids is not None else "keyword_heuristic",
        "living_detail_sources": dict(detail_sources),
        "living_detail_note": (
            "Only listed GIL entity IDs count. The ratio measures inventory, not visible detail."
            if detail_ids is not None else
            "Catalog or name keywords can miss props or misclassify structures. Renaming can change this estimate."
        ),
        "backdrop_cliffs": len(cliffs),
        "backdrop_continuity": backdrop_status,
        "backdrop_max_gap_m": backdrop_max_gap,
        "backdrop_worst_pairs": backdrop_worst_pairs,
        "clone_army_count": len(clone_clusters),
        "candidates_truncated": max(len(reused_buildings), len(adjacent_duplicates), len(clone_clusters),
                                    assemblies["assembly_repetition_count"]) > max_findings,
        "building_prefab_instances": building_instances,
        "building_prefab_distinct": len(building_reuse),
        "building_prefab_variety": building_variety,
        "repeated_building_prefabs": reused_buildings[:max_findings],
        "adjacent_duplicate_buildings": adjacent_duplicates[:max_findings],
        "warning_count": len(warnings),
        "warnings": warnings,
        "clone_army_clusters": clone_clusters[:max_findings],
    }


def main():
    args = parse_args()
    blend_p = Path(args.blend)
    if not blend_p.is_file():
        print(f"ERROR: --blend file not found: {blend_p}", file=sys.stderr)
        sys.exit(2)
    if args.request and not Path(args.request).is_file():
        print(f"ERROR: --request file not found: {args.request}", file=sys.stderr)
        sys.exit(2)

    requested = {c.strip().lower() for c in args.checks.split(",") if c.strip()}
    unknown = requested - VALID_CHECKS
    if not requested or unknown:
        print(f"ERROR: invalid --checks {sorted(unknown)}; valid choices: {sorted(VALID_CHECKS)}", file=sys.stderr)
        sys.exit(2)
    if args.detail_ids is not None and "composition" not in requested:
        print("ERROR: --detail-ids requires composition in --checks", file=sys.stderr)
        sys.exit(2)

    bpy.ops.wm.open_mainfile(filepath=str(blend_p.resolve()))
    scene = bpy.context.scene
    scene.frame_set(1)
    text_name = scene.get("miliastra_ugc_scene_text_name")
    is_plugin_free = (
        isinstance(text_name, str)
        and text_name in bpy.data.texts
        and any(obj.get("gil_roundtrip_role") == "entity_root" and "miliastra_geometry_kind" in obj
                for obj in scene.objects)
    )
    if args.no_plugin or is_plugin_free:
        ugc_mod, ugc_err = (None, "disabled via --no-plugin" if args.no_plugin else "plugin-free scene")
    else:
        ugc_mod, ugc_err = try_load_miliastra(args.host_dir, args.library)

    catalog_text = load_catalog_semantics(args.library)
    report = {"blend": str(blend_p.resolve()), "checks": {}}

    if "integrity" in requested:
        report["checks"]["integrity"] = check_integrity(scene, args, ugc_mod, ugc_err, catalog_text=catalog_text)

    if requested & {"grounding", "coplanar", "clipping", "composition"}:
        ent_verts, ent_faces, ent_names = extract_evaluated_meshes(scene)
        meta = request_meta(args) if (requested & {"grounding", "clipping", "composition"}) else {}
        rules = load_expected_float(args) if (requested & {"grounding", "composition"}) else None
        eff_scale = args.scene_scale
        if "grounding" in requested and eff_scale == "auto":
            all_xs = [v.x for vs in ent_verts.values() for v in vs]
            all_ys = [v.y for vs in ent_verts.values() for v in vs]
            span_m = max((max(all_xs) - min(all_xs)) if all_xs else 0.0, (max(all_ys) - min(all_ys)) if all_ys else 0.0)
            eff_scale = infer_scene_scale(span_m, len(ent_verts))
            del all_xs, all_ys
        eff_gap_threshold = args.gap_threshold if args.gap_threshold is not None else (0.02 if eff_scale == "prop" else 0.25)
        bd_prefixes = [p.strip() for p in (args.backdrop_prefix or "").split(",") if p.strip()]
        if "grounding" in requested:
            bed_inverse = {}
            for obj in scene.objects:
                if "gil_entity_id" not in obj:
                    continue
                key, _ = root_entity_key(obj)
                if int(meta.get(key, (0,))[0] or 0) in BEDS and obj.matrix_world.determinant():
                    bed_inverse[key] = obj.matrix_world.inverted()
            report["checks"]["grounding"] = check_grounding(
                ent_verts, ent_faces, ent_names, eff_gap_threshold, args.max_findings,
                meta=meta, rules=rules,
                ground_z=None if args.no_world_ground else (args.ground_z or 0.0),
                scene_scale=eff_scale, catalog_text=catalog_text, bed_inverse=bed_inverse,
            )
            grounding = report["checks"]["grounding"]
            grounding["scene_scale_mode"] = args.scene_scale
            grounding["expected_plants"] = args.expected_plants
            if args.expected_plants is not None and args.expected_plants != grounding["planting_count"]:
                grounding["warnings"].append({
                    "code": "planting_count_mismatch",
                    "message": f"Identified {grounding['planting_count']} plants, expected {args.expected_plants}.",
                })
        if "coplanar" in requested:
            report["checks"]["coplanar"] = check_coplanar(ent_verts, ent_faces, ent_names, args.max_findings)
        if "clipping" in requested:
            report["checks"]["clipping"] = check_clipping(
                ent_verts, ent_faces, ent_names, args.max_findings, meta=meta, catalog_text=catalog_text
            )
        if "composition" in requested:
            report["checks"]["composition"] = check_composition(
                ent_verts, ent_names, meta=meta, yaws=request_yaws(args),
                rules=rules, scene_scale=args.scene_scale, max_findings=args.max_findings,
                allow_primitives=args.allow_primitives, composition_goals=args.composition_goal,
                catalog_text=catalog_text, backdrop_prefixes=bd_prefixes,
                ground_z=args.ground_z, detail_ids=args.detail_ids, expected_assemblies=args.expected_assemblies,
            )

    report["coverage"] = audit_coverage(report["checks"])
    report["acceptance"] = audit_decision(report["checks"])
    print("AUDIT_ACCEPTANCE=" + json.dumps(report["acceptance"]))
    print("AUDIT_COVERAGE=" + json.dumps(report["coverage"]))
    if args.out:
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"AUDIT_REPORT_WRITTEN={args.out}")

    summary = {
        k: {sk: sv for sk, sv in v.items() if not sk.endswith(("_candidates", "_clusters")) and sk not in {"assembly_names", "collision_review", "coverage_exclusions"}}
        for k, v in report["checks"].items()
    }
    trip = summary.get("integrity", {}).get("roundtrip", {})
    if "preview" in trip:
        summary["integrity"]["roundtrip"] = {
            **trip, "preview": {k: v for k, v in trip["preview"].items() if k != "issues"}
        }
    print("AUDIT_SUMMARY=" + json.dumps(summary, ensure_ascii=False))
    if not args.out:
        for check_name, data in report["checks"].items():
            for key, val in data.items():
                if key.endswith("_candidates") and val:
                    print(f"TOP_{check_name.upper()}_{key.upper()} (showing {min(5, len(val))}/{len(val)}):")
                    for row in val[:5]:
                        print(" ", json.dumps(row, ensure_ascii=False))
    if args.require_complete and report["acceptance"]["blockers"]:
        sys.exit(4)
    g = report["checks"].get("grounding")
    if args.fail_on_unexpected and g and g.get("unexpected_full_float_count", 0) > 0:
        sys.exit(3)


if __name__ == "__main__":
    main()

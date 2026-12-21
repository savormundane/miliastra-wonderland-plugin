#!/usr/bin/env python3
"""Screen explicitly grouped props for repeated arrangements in saved Blender vistas."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assembly_repetition import _local_bounds
from output_paths import scene_inputs, validate_outputs


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def bind_groups(groups, blend, request=None):
    """Call immediately after saving the build that produced these group references."""
    plan = dict(groups=groups, blend_sha256=file_sha256(blend))
    if request is not None:
        plan["request_sha256"] = file_sha256(request)
    return plan


def load_plan(args):
    plan = json.loads(args.groups.read_bytes())
    for key, source in (("blend_sha256", args.blend), ("request_sha256", args.request)):
        if source is not None and (not isinstance(plan, dict) or plan.get(key) != file_sha256(source)):
            raise ValueError(f"Missing or mismatched {key}. Regenerate groups with bind_groups for this build.")
    return plan


def check_request(groups, request):
    """Reused entity IDs cannot identify a prop without its original name and prefab."""
    entities = json.loads(Path(request).read_bytes())["entities"]
    by_id = {e["entity_id"]: e for e in entities}
    if len(by_id) != len(entities):
        raise ValueError("Duplicate entity IDs in request")
    for gid, group in groups.items():
        for role, obj in group["refs"].items():
            entity = by_id.get(int(obj["gil_entity_id"]))
            if (entity is None or entity["name"] != obj.get("gil_entity_name", obj.name)
                    or entity["prefab_id"] != obj.get("gil_prefab_id")):
                raise ValueError(f"{gid}/{role}: entity name or prefab differs from request")


def resolve_groups(plan, objects):
    """Map final entity IDs or unique logical names to unambiguous scene roots."""
    by_id, by_name = defaultdict(list), defaultdict(list)
    for obj in objects:
        if "gil_entity_id" in obj:
            by_id[int(obj["gil_entity_id"])].append(obj)
            by_name[obj.get("gil_entity_name", obj.name)].append(obj)
    rows = plan.get("groups") if isinstance(plan, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty groups list")
    used, groups = set(), {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("members"), dict) or not row["members"]:
            raise ValueError("Each group needs a nonempty members object")
        for field in ("id", "kind", "zone", "intent"):
            if field in ("zone", "intent") and field not in row:
                continue
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise ValueError(f"Expected a nonempty {field}")
        gid = row["id"]
        if gid in groups or "anchor" in row["members"]:
            raise ValueError(f"{gid}: duplicate group or anchor")
        refs = {}
        for role, ref in {"anchor": row.get("anchor"), **row["members"]}.items():
            matches = (by_id.get(ref, []) if type(ref) is int else
                       by_name.get(ref, []) if isinstance(ref, str) and ref.strip() else [])
            if not role.strip() or len(matches) != 1:
                raise ValueError(f"{gid}/{role}: missing or ambiguous entity {ref!r}, use a unique name or final ID")
            obj = matches[0]
            if obj.name in used:
                raise ValueError(f"{gid}/{role}: {obj.name} assigned twice")
            refs[role] = obj
            used.add(obj.name)
        groups[gid] = dict(kind=row["kind"], zone=row.get("zone"), intent=row.get("intent"), refs=refs)
    return groups


def describe(groups, vertices):
    """Measure bottom centers in the horizontal frame of each group's anchor."""
    for gid, group in groups.items():
        refs = group.pop("refs")
        axis = refs["anchor"].matrix_world.col[0]
        length = math.hypot(axis.x, axis.y)
        if length < 1e-8:
            raise ValueError(f"{gid}: choose an anchor with a horizontal local X axis")
        c, s = axis.x / length, -axis.y / length
        points = {}
        for role, obj in refs.items():
            if not vertices.get(obj.name):
                raise ValueError(f"{gid}/{role}: no evaluated mesh for {obj.name}")
            x, y, z = _local_bounds(vertices[obj.name], c, s)
            points[role] = (sum(x) / 2, sum(y) / 2, z[0])
        group["objects"] = {k: v.name for k, v in refs.items()}
        group["prefabs"] = {k: v.get("gil_prefab_id") for k, v in refs.items()}
        group["offsets_m"] = {
            k: [round(a - b, 5) for a, b in zip(v, points["anchor"])]
            for k, v in points.items() if k != "anchor"
        }


def compare(a, b, tolerance):
    if a.keys() != b.keys():
        return None
    for sign, label in ((1, "same"), (-1, "mirror_x")):
        if all(math.dist((x * sign, y, z), b[key]) <= tolerance for key, (x, y, z) in a.items()):
            return label
    return None


def _visible_matches(groups, ids, tolerance):
    """Cover every matching pair with rows of mutually similar visible groups."""
    rows = []
    for i, gid in enumerate(ids):
        offsets = groups[gid]["offsets_m"]
        matches = {g for g in ids[:i] if compare(groups[g]["offsets_m"], offsets, tolerance)}
        if not matches:
            rows.append([gid])
            continue
        # Tolerance is not transitive. A group may belong to several rows.
        remaining = matches.copy()
        partial = []
        for row in rows:
            if not remaining:
                break
            if remaining.isdisjoint(row):
                continue
            if matches.issuperset(row):
                remaining.difference_update(row)
                row.append(gid)
            else:
                partial.append(row)
        for row in partial:
            subset = [g for g in row if g in remaining]
            if subset:
                rows.append([*subset, gid])
                remaining.difference_update(subset)
    for first, *others in rows:
        if others:
            members = {first: "example"}
            members.update({g: compare(groups[first]["offsets_m"], groups[g]["offsets_m"], tolerance)
                            for g in others})
            yield members


def summarize(groups, views, tolerance):
    """Count all fixed exemplars, then screen visible pairs independently."""
    by_kind = defaultdict(list)
    for gid, group in sorted(groups.items()):
        by_kind[group["kind"]].append(gid)
    seen = {g for view in views for g, hits in view["hits"].items() if hits}

    summary, candidates = {}, []
    for kind, ids in by_kind.items():
        exemplars = []
        for gid in ids:
            offsets = groups[gid]["offsets_m"]
            if not any(compare(example, offsets, tolerance) for example in exemplars):
                exemplars.append(offsets)
        styles = {tuple(sorted(groups[g]["prefabs"].items())) for g in ids}
        summary[kind] = dict(groups=len(ids), layouts=len(exemplars), prefab_combinations=len(styles))
        for members in _visible_matches(groups, [g for g in ids if g in seen], tolerance):
            first_seen, together = {}, []
            for view in views:
                visible = {g: view["hits"][g] for g in members if view["hits"].get(g)}
                for g in visible:
                    first_seen.setdefault(g, view["name"])
                if len(visible) > 1:
                    together.append(dict(vista=view["name"], hits=visible,
                                         second_hits=sorted(visible.values(), reverse=True)[1]))
            together.sort(key=lambda v: -v["second_hits"])
            candidates.append(dict(kind=kind, members=members, first_seen=first_seen, together=together))
    candidates.sort(key=lambda r: (-(r["together"][0]["second_hits"] if r["together"] else 0),
                                   -len(r["first_seen"])))
    return dict(summary=summary, candidates=candidates, groups=groups, views=views)


def inputs(argv):
    from render_preview import load_custom_vistas

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blend", type=Path, required=True)
    parser.add_argument("--groups", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--cameras")
    source.add_argument("--request")
    parser.add_argument("--vista", action="append", help="Repeat in route order, default is camera file order")
    parser.add_argument("--tolerance", type=float, default=.25, help="Offset tolerance per member in metres")
    parser.add_argument("--samples", type=int, default=160)
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=800)
    args = parser.parse_args(argv)
    sources = [args.blend, args.groups]
    sources += [Path(args.cameras)] if args.cameras else [Path(args.request), Path(args.request + ".vistas.json")]
    if not all(p.is_file() for p in sources):
        parser.error("Missing input: " + ", ".join(str(p) for p in sources if not p.is_file()))
    try:
        validate_outputs(scene_inputs(args.blend, args.request, args.cameras, args.groups),
                         [(args.out, (".json",))])
    except ValueError as exc:
        parser.error(str(exc))
    if min(args.width, args.height, args.samples) < 1 or not math.isfinite(args.tolerance) or args.tolerance < 0:
        parser.error("Expected positive dimensions and samples, nonnegative finite tolerance")
    cameras = load_custom_vistas(args)
    by_name = {v["name"]: v for v in cameras}
    order = args.vista or list(by_name)
    if not order or len(by_name) != len(cameras) or len(set(order)) != len(order) or set(order) - by_name.keys():
        parser.error("Expected unique known vista names")
    return args, [by_name[k] for k in order]


def main():
    import bpy
    from bl_eval import visible_mesh_instances
    from check_visibility import camera_rays
    from render_preview import _owner_name, build_scene_bvh, compute_scene_bbox

    args, vistas = inputs(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    plan = load_plan(args)
    bpy.ops.wm.open_mainfile(filepath=str(args.blend.resolve()))
    scene = bpy.context.scene
    groups = resolve_groups(plan, scene.objects)
    if args.request:
        check_request(groups, args.request)
    owners = {obj.name: gid for gid, g in groups.items() for obj in g["refs"].values()}
    vertices = defaultdict(list)
    for inst, owner in visible_mesh_instances():
        name = _owner_name(inst, owner)
        if name in owners and inst.object.data.polygons:
            matrix = inst.matrix_world
            vertices[name].extend(matrix @ v.co for v in inst.object.data.vertices)
    describe(groups, vertices)
    del vertices

    scene.render.resolution_x, scene.render.resolution_y = args.width, args.height
    camera = bpy.data.cameras.new("Dressing")
    grid = (args.samples, max(1, round(args.samples * args.height / args.width)))
    world, faces, _ = build_scene_bvh()
    _, bounds = compute_scene_bbox()
    views = []
    for vista in vistas:
        hits, parts = Counter(), Counter()
        for _, _, start, ray, distance in camera_rays(scene, camera, vista, grid, bounds):
            face = world.ray_cast(start, ray, distance)[2]
            if face is not None and faces[face] in owners:
                name = faces[face]
                hits[owners[name]] += 1
                parts[name] += 1
        views.append(dict(name=vista["name"], hits=hits, object_hits=parts))
    report = summarize(groups, views, args.tolerance)
    report["blend_sha256"] = plan["blend_sha256"]
    if args.request:
        report["request_sha256"] = plan["request_sha256"]
    report.update(grid=grid, resolution=[args.width, args.height], tolerance_m=args.tolerance,
                  geometry_source="opaque_evaluated_viewport_meshes", scope="declared_groups_only",
                  render_only_candidates=[o.name for o in scene.objects if o.type in {"MESH", "EMPTY"}
                                          and not o.hide_render and (o.hide_viewport or o.hide_get())])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Dressing review: {len(groups)} groups, {len(report['candidates'])} candidates -> {args.out}")


if __name__ == "__main__":
    main()

"""Opt-in offline editing of a Miliastra level. Never replace a source or existing output."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from pathlib import Path
import struct
import tempfile

import export_gia as gia
from output_paths import validate_outputs
from offline_gia.static_export import _typed_slot, _change_slot, w


def one(items, label):
    if len(items) != 1:
        raise ValueError(f"Expected exactly one {label}, got {len(items)}")
    return items[0]


def messages(fields, key):
    for i, f in enumerate(fields):
        if f.number == key:
            if f.wire_type != 2:
                raise ValueError(f"Expected a message at field {key}")
            yield i, w.parse_fields(f.value)


def message(fields, key):
    return one(list(messages(fields, key)), f"message {key}")[1]


def put(fields, key, data):
    w.set_bytes(fields, key, w.rebuild_message(data))


def record(key, data):
    return w.len_field(key, w.rebuild_message(data))


def ident(fields):
    value = w.first_varint(fields, 1)
    if value is None or not 0 < value <= 0xffffffff:
        raise ValueError("Missing or invalid record ID")
    return value


def slot(fields, group, kind, payload):
    return _typed_slot(fields, group, kind, payload)[2]


def categories(tabs):
    for i, cat in messages(tabs, 1):
        for j, tab in messages(cat, 3):
            yield i, cat, j, tab


def register(tabs, kind, additions):
    # Only append to the default tab, preserving custom tabs and the original order.
    i, cat, j, tab = one([(i, c, j, t) for i, c, j, t in categories(tabs)
                          if w.first_varint(c, 1) == kind and w.first_varint(t, 3) == 2],
                         f"default category {kind} tab")
    for asset_type, uid in additions:
        tab.append(record(5, [w.varint_field(1, asset_type), w.varint_field(2, uid)]))
    cat[j] = cat[j].with_value(w.rebuild_message(tab))
    tabs[i] = tabs[i].with_value(w.rebuild_message(cat))


def read_level(blob):
    if len(blob) < 24:
        raise ValueError("Truncated level")
    header = struct.unpack(">5I", blob[:20])
    if header != (len(blob) - 4, 1, gia.HEAD_MAGIC, 2, len(blob) - 24) or blob[-4:] != gia.TAIL_MAGIC:
        raise ValueError("Expected a GIL level with valid framing and lengths")
    top = w.parse_fields(blob[20:-4])
    for k in (4, 5, 6, 27):
        one([f for f in top if f.number == k and f.wire_type == 2], f"GIL section {k}")
    version = w.first_bytes(top, 43)
    if not version:
        raise ValueError("Missing GIL editor version")
    return top, version.decode("utf-8")


GUID = re.compile(rb'(?=([\x80-\xff]{4}\x04))')


def inventory(top):
    used, counts = set(), {}
    for k, group, label in [(4, 1, "templates"), (5, 1, "scene"), (8, 1, "preview"),
                            (27, 1, "template_decorations"), (27, 2, "scene_decorations")]:
        counts[label] = 0
        for _, section in messages(top, k):
            for _, obj in messages(section, group):
                used.add(ident(obj))
                counts[label] += 1
    for _, _, _, tab in categories(message(top, 6)):
        for _, ref in messages(tab, 5):
            used.add(w.first_varint(ref, 2))
    # UI and other sections also allocate numbers in the decoration ID range.
    # Avoid introducing ambiguous references when a placement is later removed.
    for field in top:
        if field.number not in (4, 5, 6, 8, 27):
            used.update(w.decode_varint(m[1])[0] for m in GUID.finditer(field.raw))
    return used, counts


def allocate(used, base, count):
    # The two ID spaces are shared with existing records; do not reuse GIA-local IDs.
    result = []
    for uid in range(base + 1, base + 0x100000):
        if len(result) == count:
            break
        if uid not in used:
            result.append(uid)
    if len(result) != count:
        raise ValueError("Not enough available GIL IDs")
    return result


def load_geometry(args):
    if args.request:
        doc = json.loads(args.request.read_bytes())
        return doc, None
    raw = args.gia.read_bytes()
    data = gia.decode_gia_bytes(raw)
    if data["other_assets"]:
        raise ValueError("Mixed assets cannot be inserted")
    if args.mode == "gil-scene":
        if not gia._is_independent_static(data):
            raise ValueError("gil-scene requires independent static geometry")
        doc = {"entities": data["entities"]}
    else:
        hosts = [e for e in data["entities"] if e["gia_parent_id"] is None]
        host = one(hosts, "static prefab")
        if data["prefab_count"] != 1 or host["prefab_id"] != gia.HOST_PREFAB_ID:
            raise ValueError("Expected one empty-model static prefab")
        doc = {"name": host["name"], "entities": [
            {**e, "gia_parent_id": None} for e in data["entities"] if e is not host]}
    return doc, raw


def geometry(doc, backend, directory, original=None):
    path = Path(directory) / (backend + ".gia")
    gia.export_request_to_gia(doc, path, backend=backend)
    fields = w.parse_fields(path.read_bytes()[20:-4])
    # Restrict GIA input to reproducible skill assets. Unknown fields must not disappear.
    if original is not None:
        source = w.parse_fields(original[20:-4])
        if [f.raw for f in source if f.number != 3] != [f.raw for f in fields if f.number != 3]:
            raise ValueError("GIA does not round-trip with this encoder. Supply its original request.")
    roots = []
    for _, asset in messages(fields, 1):
        wrapper = message(asset, 11 if backend == "prefab" else 12)
        # GIL scene records contain just the core, not the GIA shell and variant.
        if backend == "static" and (w.first_varint(wrapper, 2) != gia.DEFAULT_SHELL_ID
                                    or w.first_varint(wrapper, 3) not in (None, 0)):
            raise ValueError("GIL scene export requires default shell_id and variant")
        roots.append(message(wrapper, 1))
    parts = [message(message(a, 21), 1) for _, a in messages(fields, 2)]
    return roots, parts


def read_pose(obj):
    tf = slot(obj, 6, 1, 11)
    xyz = gia._decode_vec3(w.first_bytes(tf, 1))
    yaw = gia._decode_vec3(w.first_bytes(tf, 2))["y"]
    return (*xyz.values(), yaw)


def position(obj, at):
    x, y, z, yaw = at

    def edit(tf):
        # Coordinates in a GIL are Y-up. Keep scale and the two remaining rotation axes.
        for key, changes in ((1, {1: x, 2: y, 3: z}), (2, {2: yaw})):
            vector = w.parse_fields(w.first_bytes(tf, key) or b"")
            for axis, value in changes.items():
                w.set_fixed32(vector, axis, value)
            put(tf, key, vector)

    _change_slot(obj, 6, 1, 11, edit)


def attach(obj, parts, uid, ids, source_ids=None):
    group = 6 if source_ids is None else 5
    w.set_varint(obj, 1, uid)
    _change_slot(obj, group, 40, 50, lambda p: w.set_bytes(p, 501, w.encode_packed_varints(ids)))
    for index, item in enumerate(parts):
        w.set_varint(item, 1, ids[index])
        _change_slot(item, 4, 40, 50, lambda p: w.set_varint(p, 502, uid))
        if source_ids is not None:
            put(item, 12, [w.varint_field(1, source_ids[index])])


def move(top, uid, at):
    scene = message(top, 5)
    i, obj = one([(i, t) for i, t in messages(scene, 1) if ident(t) == uid], f"scene entity {uid}")
    if w.first_varint(slot(obj, 5, 1, 11), 2) != 1 or not w.first_varint(obj, 8):
        raise ValueError("Only ordinary static scene objects can be moved")
    position(obj, at)
    scene[i] = scene[i].with_value(w.rebuild_message(obj))
    put(top, 5, scene)


def append_geometry(top, used, args):
    doc, raw = load_geometry(args)
    standalone = args.mode == "gil-scene"
    with tempfile.TemporaryDirectory() as tmp:
        roots, parts = geometry(doc, "static" if standalone else "prefab", tmp, raw)
        if args.at:
            placed, local = geometry(doc, "grouped", tmp)
            if len(placed) != 1 or len(local) != len(parts):
                raise ValueError("Inconsistent prefab and instance geometry")

    tabs = message(top, 6)
    scene = message(top, 5)
    obj_ids = allocate(used, 0x40400000, len(roots) + len(args.at))
    additions = []
    result = {"prefab_id": None, "scene_ids": [], "parts": len(roots) if standalone else len(parts)}
    if standalone:
        for uid, obj in zip(obj_ids, roots):
            w.set_varint(obj, 1, uid)
            scene.append(record(1, obj))
            additions.append((200, uid))
        result["scene_ids"] = obj_ids
    else:
        root = one(roots, "static prefab")
        pid = obj_ids[0]
        result.update(prefab_id=pid, scene_ids=obj_ids[1:])
        dec_ids = allocate(used, 0x40000000, len(parts) * len(obj_ids))
        ids = dec_ids[:len(parts)]
        attach(root, parts, pid, ids)
        put(top, 4, message(top, 4) + [record(1, root)])
        additions.append((100, pid))
        register(tabs, 7, additions)
        decorations = message(top, 27)
        decorations.extend(record(1, p) for p in parts)
        for i, (uid, at) in enumerate(zip(obj_ids[1:], args.at), 1):
            obj = list(placed[0])
            copies = [list(p) for p in local]
            # A custom prefab reference omits the built-in model flag. Each instance
            # owns distinct child IDs and links each child back to its template part.
            put(obj, 2, [w.varint_field(1, pid)])
            name = w.first_bytes(slot(root, 6, 1, 11), 1)
            _change_slot(obj, 5, 1, 11, lambda p: w.set_bytes(p, 1, name))
            position(obj, at)
            attach(obj, copies, uid, dec_ids[i*len(parts):(i+1)*len(parts)], ids)
            scene.append(record(1, obj))
            decorations.extend(record(2, part) for part in copies)
            additions.append((200, uid))
        put(top, 27, decorations)
    register(tabs, 3, additions)
    put(top, 6, tabs)
    if result["scene_ids"]:
        put(top, 5, scene)
    return result


def decoration_ids(obj, group):
    links = [part for _, part in messages(obj, group) if w.first_varint(part, 1) == 40]
    if not links:
        return []
    data = message(one(links, "decoration component"), 50)
    packed = [f for f in data if f.number == 501]
    if not packed:
        return []
    field = one(packed, "decoration list")
    if field.wire_type != 2:
        raise ValueError("Unsupported decoration list")
    return w.decode_packed_varints(field.value)


def reuse_prefab(top, used, args):
    pid = args.prefab_id
    host = one([o for _, o in messages(message(top, 4), 1) if ident(o) == pid], "existing prefab")
    ids = decoration_ids(host, 6)
    if (w.first_varint(host, 2) != gia.HOST_PREFAB_ID or w.first_varint(slot(host, 6, 1, 11), 2) != 1
            or not 1 <= len(ids) <= 999 or len(set(ids)) != len(ids)
            or any(f.number not in (1, 2, 6, 7, 10) for f in host)):
        raise ValueError("Expected a static empty-model prefab with 1–999 decorations")
    # Invert grouped_export._prefab_asset and _prefab_decoration. The grouped
    # encoder supplies only instance-specific defaults omitted from templates.
    doc = {"name": "host", "components": [{"id": "part", "shape": "cube",
           "position": [0, 0, 0], "scale": [1, 1, 1]}]}
    with tempfile.TemporaryDirectory() as tmp:
        roots, parts = geometry(doc, "grouped", tmp)
    base = one(roots, "instance defaults")
    properties = [w.len_field(5, f.value) for f in host if f.number == 6]
    components = [w.len_field(6, f.value) for f in host if f.number == 7]
    obj = [w.varint_field(1, pid), record(2, [w.varint_field(1, pid)]), *properties]
    obj.extend(f for f in base if f.number == 5 and ident(w.parse_fields(f.value)) in (19, 20, 52))
    obj.extend(components)
    obj.extend(f for f in base if f.number in (7, 8))
    visibility = one([f for f in parts[0] if f.number == 5 and ident(w.parse_fields(f.value)) == 8],
                     "instance decoration visibility")
    section = message(top, 27)
    sources = {}
    for _, part in messages(section, 1):
        if ident(part) not in ids:
            continue
        if (ident(part) in sources or w.first_varint(slot(part, 4, 40, 50), 502) != pid
                or w.first_varint(part, 3) != 1 or w.first_bytes(part, 11) != b""
                or any(f.number not in (1, 2, 3, 4, 5, 11) for f in part)):
            raise ValueError("Unsupported template decoration")
        sources[ident(part)] = [f for f in part if f.number not in (3, 11)]
    if len(sources) != len(ids):
        raise ValueError("Missing template decoration")
    scene, tabs = message(top, 5), message(top, 6)
    placements = allocate(used, 0x40400000, len(args.at))
    children = allocate(used, 0x40000000, len(ids) * len(placements))
    for i, (uid, pose) in enumerate(zip(placements, args.at)):
        instance = list(obj)
        local = [list(sources[key]) for key in ids]
        position(instance, pose)
        attach(instance, local, uid, children[i*len(ids):(i+1)*len(ids)], ids)
        scene.append(record(1, instance))
        section.extend(record(2, p + [visibility]) for p in local)
    register(tabs, 3, [(200, uid) for uid in placements])
    put(top, 5, scene)
    put(top, 6, tabs)
    put(top, 27, section)
    return dict(prefab_id=pid, scene_ids=placements, parts=len(ids))


def select_removals(scene, args):
    requested = args.entity_id
    ids = set(requested if isinstance(requested, list) else [requested] if requested is not None else [])
    name, prefix, pid, bounds = args.name, args.name_prefix, args.prefab_id, args.bounds
    if not ids and all(v is None for v in (name, prefix, pid, bounds)):
        raise ValueError("Deletion requires at least one filter")
    if name is not None and (not name.strip() or prefix is not None):
        raise ValueError("Supply a nonempty exact name or a prefix, not both")
    if prefix is not None and len(prefix.strip()) < 2:
        raise ValueError("Name prefix requires at least two characters")
    if bounds is not None:
        if (len(bounds) != 6 or not all(map(math.isfinite, bounds))
                or any(lo > hi for lo, hi in zip(bounds[:3], bounds[3:]))):
            raise ValueError("Invalid bounds: expected minimum XYZ then maximum XYZ")
    selected = {}
    seen = set()
    for _, obj in messages(scene, 1):
        uid = ident(obj)
        if uid in seen:
            raise ValueError(f"Duplicate scene entity {uid}")
        seen.add(uid)
        if ids and uid not in ids:
            continue
        props = [p for _, p in messages(obj, 5) if w.first_varint(p, 1) == 1]
        if not props:
            continue
        meta = message(one(props, "entity properties"), 11)
        label = (w.first_bytes(meta, 1) or b"").decode("utf-8")
        if (name is not None and label != name) or (prefix is not None and not label.startswith(prefix)):
            continue
        if not any(f.number == 2 for f in obj):
            continue
        model = message(obj, 2)
        template = ident(model)
        if pid is not None and pid != template:
            continue
        if not any(w.first_varint(c, 1) == 1 for _, c in messages(obj, 6)):
            continue
        pose = read_pose(obj)
        if not all(map(math.isfinite, pose)):
            raise ValueError(f"Invalid pose for {uid}")
        if bounds and not all(bounds[i] <= pose[i] <= bounds[i+3] for i in range(3)):
            continue
        if not 0x40400000 < uid < 0x40c00001 or w.first_varint(meta, 2) != 1:
            raise ValueError(f"Cannot delete built-in or non-static entity {uid}")
        native = w.first_varint(model, 2)
        base = w.first_varint(obj, 8)
        if not base or native not in (None, 1) or (native and base != template):
            raise ValueError(f"Unrecognized model reference for {uid}")
        selected[uid] = dict(id=uid, name=label, prefab_id=template, at=pose,
                             decoration_ids=decoration_ids(obj, 5), custom=native is None)
    if not selected or ids - selected.keys():
        raise ValueError("No matching scene entities or explicit IDs missing from selection")
    return selected


def unregister(tabs, targets):
    # Other categories can reuse the same numeric IDs for unrelated assets.
    found = set()
    for i, cat, j, tab in categories(tabs):
        if w.first_varint(cat, 1) != 3:
            continue
        drop = set()
        for index, ref in messages(tab, 5):
            uid = w.first_varint(ref, 2)
            if w.first_varint(ref, 1) == 200 and uid in targets:
                if uid in found:
                    raise ValueError(f"Duplicate scene registration {uid}")
                found.add(uid)
                drop.add(index)
        if drop:
            cat[j] = record(3, [f for n, f in enumerate(tab) if n not in drop])
            tabs[i] = record(1, cat)
    if found != targets:
        raise ValueError("Missing scene registration")


def delete_scene(top, args):
    scene, tabs, parts = (message(top, k) for k in (5, 6, 27))
    selected = select_removals(scene, args)
    targets = set(selected)
    unregister(tabs, targets)
    templates = {item["prefab_id"] for item in selected.values() if item["custom"]}
    owners = {}
    for _, host in messages(message(top, 4), 1):
        pid = ident(host)
        if pid in templates:
            if pid in owners:
                raise ValueError("Ambiguous prefab template")
            owners[pid] = decoration_ids(host, 6)
    expected = {}
    for uid, item in selected.items():
        children = item["decoration_ids"]
        original = owners.get(item["prefab_id"]) if item["custom"] else [None] * len(children)
        if original is None or len(original) != len(children):
            raise ValueError(f"Missing template or inconsistent decorations for {uid}")
        for child, source in zip(children, original):
            if not 0x40000000 < child < 0x40400000:
                raise ValueError("Unrecognized decoration ID")
            if child in expected:
                raise ValueError("Duplicate decoration reference")
            expected[child] = (uid, source)

    drop = set()
    for index, part in messages(parts, 2):
        child = ident(part)
        owner = w.first_varint(slot(part, 4, 40, 50), 502)
        if owner not in targets and child not in expected:
            continue
        if child not in expected or owner != expected[child][0]:
            raise ValueError("Decoration owner mismatch")
        _, source = expected.pop(child)
        if source is not None and ident(message(part, 12)) != source:
            raise ValueError("Wrong decoration template")
        drop.add(index)
    if expected:
        raise ValueError("Missing or duplicate instance decoration")
    put(top, 5, [f for f in scene if f.number != 1 or ident(w.parse_fields(f.value)) not in targets])
    put(top, 6, tabs)
    if drop:
        put(top, 27, [f for i, f in enumerate(parts) if i not in drop])
    return dict(prefab_id=None, scene_ids=list(selected), parts=len(drop), removed=list(selected.values()))


def verify_deletion(before, after, plan):
    targets = set(plan["scene_ids"])
    children = {i for item in plan["removed"] for i in item["decoration_ids"]}
    for section, kind, ids in ((5, 1, targets), (27, 2, children)):
        original = message(before, section)
        kept = [f.raw for f in original if f.number != kind or ident(w.parse_fields(f.value)) not in ids]
        if len(original) - len(kept) != len(ids) or kept != [f.raw for f in message(after, section)]:
            raise ValueError(f"Unexpected deletion in section {section}")
    tabs = message(before, 6)
    unregister(tabs, targets)
    if w.rebuild_message(tabs) != w.first_bytes(after, 6):
        raise ValueError("Unexpected tab edits")
    # Conservative check for surviving encoded GUIDs, including packed references.
    # Tab IDs are scoped by asset type and have already been checked separately.
    removed = {w.encode_varint(i) for i in targets | children}
    for f in after:
        if f.number == 6:
            continue
        for match in GUID.finditer(f.raw):
            if match[1] in removed:
                raise ValueError(f"Possible remaining reference to a deleted ID in section {f.number}")


def verify_delta(before, after, plan, args):
    changed = {x.number for x, y in zip(before, after) if x.raw != y.raw}
    allowed = {"gil-prefab": {4, 6, 27}, "gil-place": {4, 5, 6, 27},
               "gil-scene": {5, 6}, "gil-move": {5}, "gil-reuse": {5, 6, 27}, "gil-delete": {5, 6, 27}}[args.mode]
    if not changed <= allowed or [f.number for f in before] != [f.number for f in after]:
        raise ValueError("Unrelated GIL sections changed")
    if args.mode == "gil-delete":
        verify_deletion(before, after, plan)
        return sorted(changed)
    for section in changed - {6}:
        if args.mode != "gil-move" and not w.first_bytes(after, section).startswith(w.first_bytes(before, section)):
            raise ValueError(f"Existing records changed in section {section}")

    pid = plan["prefab_id"]
    entities = plan["scene_ids"]
    wanted = set(entities)
    placed = {ident(t): t for _, t in messages(message(after, 5), 1) if ident(t) in wanted}
    if set(placed) != wanted:
        raise ValueError("Missing scene entities")
    for uid, at in zip(entities, args.at):
        if read_pose(placed[uid]) != tuple(gia._f32(v) for v in at):
            raise ValueError("Placement mismatch")
    if args.mode == "gil-move":
        old = message(before, 5)
        new = message(after, 5)
        if len(old) != len(new) or any(x.raw != y.raw and (x.number != 1 or ident(w.parse_fields(x.value)) != args.entity_id)
                                      for x, y in zip(old, new)):
            raise ValueError("Other entities changed")
        return sorted(changed)

    required = {(3, 200, uid) for uid in entities}
    if pid:
        required.update({(3, 100, pid), (7, 100, pid)})
    listed = {(w.first_varint(c, 1), w.first_varint(r, 1), w.first_varint(r, 2))
              for _, c, _, tab in categories(message(after, 6)) for _, r in messages(tab, 5)}
    if not required <= listed:
        raise ValueError("Missing tab registration")
    if pid:
        host = one([p for _, p in messages(message(after, 4), 1) if ident(p) == pid], "new prefab")
        if w.first_varint(host, 2) != gia.HOST_PREFAB_ID or w.first_varint(slot(host, 6, 1, 11), 2) != 1:
            raise ValueError("Expected a static empty-model prefab")
        tail = w.first_bytes(after, 27)[len(w.first_bytes(before, 27)):]
        children = {}
        for f in w.parse_fields(tail):
            part = w.parse_fields(f.value)
            child_id = ident(part)
            if child_id in children:
                raise ValueError("Duplicate new decoration ID")
            children[child_id] = (f.number, part)
        reuse = args.mode == "gil-reuse"
        template_ids = decoration_ids(host, 6) if reuse else []
        for owner, obj in (placed.items() if reuse else [(pid, host), *placed.items()]):
            prefab = owner == pid
            if not prefab and ident(message(obj, 2)) != pid:
                raise ValueError("Wrong prefab reference")
            refs = slot(obj, 6 if prefab else 5, 40, 50)
            ids = w.decode_packed_varints(w.first_bytes(refs, 501))
            if len(ids) != plan["parts"]:
                raise ValueError("Decoration count mismatch")
            for index, part_id in enumerate(ids):
                kind, part = children.pop(part_id, (None, None))
                if kind != (1 if prefab else 2) or w.first_varint(slot(part, 4, 40, 50), 502) != owner:
                    raise ValueError("Decoration owner mismatch")
                if prefab:
                    template_ids.append(part_id)
                elif ident(message(part, 12)) != template_ids[index]:
                    raise ValueError("Decoration template link mismatch")
        if children:
            raise ValueError("Unreferenced new decorations")
    return sorted(changed)


def run(args):
    if args.source.suffix.lower() != ".gil":
        raise ValueError("Source must be a .gil file")
    raw = args.source.read_bytes()
    original, version = read_level(raw)
    used, counts = inventory(original)
    report = {"editor_version": version, "source_sha256": hashlib.sha256(raw).hexdigest(), "before": counts}
    if args.inspect:
        if args.find is not None:
            matches = []
            for _, obj in messages(message(original, 5), 1):
                props = [p for _, p in messages(obj, 5) if w.first_varint(p, 1) == 1]
                if len(props) != 1:
                    continue
                data = message(props[0], 11)
                name = (w.first_bytes(data, 1) or b"").decode("utf-8", "replace")
                if args.find.casefold() in name.casefold():
                    entry = {"id": ident(obj), "name": name, "static": w.first_varint(data, 2) == 1}
                    model = w.first_bytes(obj, 2)
                    if model:
                        entry["prefab_id"] = w.first_varint(w.parse_fields(model), 1)
                    if any(w.first_varint(c, 1) == 1 for _, c in messages(obj, 6)):
                        entry["at"] = read_pose(obj)
                    matches.append(entry)
            report.update(matches=matches[:100], match_count=len(matches))
        return report

    validate_outputs([args.source, args.request, args.gia], [(args.out or args.verify, (".gil",))])
    if args.out and args.out.exists():
        raise FileExistsError(f"Output already exists: {args.out}")
    top = list(original)
    if args.mode == "gil-delete":
        plan = delete_scene(top, args)
    elif args.mode == "gil-reuse":
        plan = reuse_prefab(top, used, args)
    elif args.mode == "gil-move":
        move(top, args.entity_id, args.at[0])
        plan = {"prefab_id": None, "scene_ids": [args.entity_id], "parts": 0}
    else:
        plan = append_geometry(top, used, args)
    payload = w.rebuild_message(top)
    expected = struct.pack(">I", len(payload)+20) + raw[4:16] + struct.pack(">I", len(payload)) + payload + raw[-4:]
    candidate = args.verify.read_bytes() if args.verify else expected
    if candidate != expected:
        raise ValueError("Output differs from the specified source and edits")
    after, _ = read_level(candidate)
    changed = verify_delta(original, after, plan, args)
    if args.source.read_bytes() != raw:
        raise ValueError("Source changed during processing")
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("xb") as out:
            out.write(candidate)
        if args.out.read_bytes() != candidate:
            raise ValueError("Output readback failed")
    report.update(plan, mode=args.mode, changed_sections=changed, after=inventory(after)[1],
                  output_sha256=hashlib.sha256(candidate).hexdigest(), dry_run=args.dry_run,
                  verified=True, in_game="not_tested")
    return report


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--mode", choices=("gil-prefab", "gil-place", "gil-scene", "gil-move", "gil-delete", "gil-reuse"))
    parser.add_argument("--find", help="Filter scene objects by name during --inspect")
    data = parser.add_mutually_exclusive_group()
    data.add_argument("--request", "--components", type=Path, help="Flat native .request or components JSON")
    data.add_argument("--gia", type=Path, help="Reproducible static or prefab GIA from this skill")
    parser.add_argument("--at", type=float, nargs=4, metavar=("X", "Y", "Z", "YAW"), action="append", default=[])
    parser.add_argument("--entity-id", type=int, action="append", help="Repeat for gil-delete")
    names = parser.add_mutually_exclusive_group()
    names.add_argument("--name", help="Delete all exact matches")
    names.add_argument("--name-prefix", help="Case-sensitive prefix, at least two characters")
    parser.add_argument("--prefab-id", type=int, help="Match the referenced model or custom prefab")
    parser.add_argument("--bounds", type=float, nargs=6, metavar=("XMIN", "YMIN", "ZMIN", "XMAX", "YMAX", "ZMAX"))
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--inspect", action="store_true")
    command.add_argument("--dry-run", action="store_true")
    command.add_argument("--out", type=Path)
    command.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    if args.mode not in ("gil-reuse", "gil-delete") and args.prefab_id is not None:
        parser.error("--prefab-id requires gil-reuse or gil-delete")
    if args.mode != "gil-delete" and any(v is not None for v in (args.name, args.name_prefix, args.bounds)):
        parser.error("Deletion filters require --mode gil-delete")
    if args.inspect:
        if args.mode or args.at or args.request or args.gia or args.entity_id is not None:
            parser.error("--inspect only accepts --source and optional --find")
    else:
        if not args.mode or args.find is not None:
            parser.error("Select a --mode. --find is only for --inspect")
        if args.mode == "gil-move":
            if len(args.entity_id or []) != 1 or len(args.at) != 1 or args.request or args.gia:
                parser.error("gil-move requires --entity-id and one --at, without geometry input")
            args.entity_id = args.entity_id[0]
        elif args.mode == "gil-reuse":
            if not args.prefab_id or args.entity_id or args.request or args.gia:
                parser.error("gil-reuse requires only --prefab-id and --at")
        elif args.mode == "gil-delete":
            if args.request or args.gia:
                parser.error("gil-delete does not accept geometry input")
        elif args.entity_id is not None or not (args.request or args.gia):
            parser.error("Supply --request or --gia without --entity-id")
        if bool(args.at) != (args.mode in ("gil-move", "gil-place", "gil-reuse")):
            parser.error("--at X Y Z YAW is required only for gil-move, gil-place and gil-reuse")
        if not all(math.isfinite(v) for row in args.at for v in row):
            parser.error("Non-finite placement")
    return args


def main():
    args = parse_args()
    try:
        print(json.dumps(run(args), ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError, OverflowError, struct.error) as exc:
        raise SystemExit(f"edit_gil.py: error: {exc}") from exc


if __name__ == "__main__":
    main()

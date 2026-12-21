"""Compare live display data to the build, independently of the export snapshot."""
from array import array
from hashlib import sha256
from functools import lru_cache


def _digest(value):
    return sha256(repr(value).encode("utf-8")).hexdigest()


def _socket_value(socket):
    value = getattr(socket, "default_value", None)
    if value is None or isinstance(value, (int, float, str)):
        return value
    return getattr(value, "name", None) if hasattr(value, "name") else tuple(value)


def _fingerprinter():
    # One cache per pass. Appearance variants share geometry, but may have
    # different object-level overrides. Do not reuse data across scene edits.
    @lru_cache(None)
    def material(mat):
        if mat is None:
            return None
        tree = mat.node_tree
        nodes, links = [], []
        if tree is not None:
            for node in tree.nodes:
                image = getattr(node, "image", None)
                nodes.append((node.name, node.type, node.mute, getattr(node, "blend_type", None),
                              getattr(node, "operation", None), image.name if image else None,
                              [_socket_value(s) for s in node.inputs if not s.is_linked],
                              [_socket_value(s) for s in node.outputs] if node.type in ("RGB", "VALUE") else []))
            links = [(l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
                     for l in tree.links]
        return _digest((mat.name, tuple(mat.diffuse_color), sorted(nodes), sorted(links)))

    @lru_cache(None)
    def mesh(data):
        digest = sha256()
        for items, attr, size, dtype in ((data.vertices, "co", 3, "f"),
                                        (data.loops, "vertex_index", 1, "i"),
                                        (data.polygons, "material_index", 1, "i")):
            values = array(dtype, [0]) * (len(items) * size)
            items.foreach_get(attr, values)
            digest.update(values)
        return digest.hexdigest()

    @lru_cache(None)
    def collection(group):
        children = [collection(child) for child in group.children]
        parts = [(o.hide_viewport, o.hide_render, tuple(round(x, 5) for row in o.matrix_local for x in row),
                  signature(o)) for o in group.objects]
        return _digest((group.name, group.hide_viewport, group.hide_render, tuple(group.instance_offset),
                        sorted(children), sorted(parts)))

    def signature(obj):
        group = obj.instance_collection
        return _digest((obj.type, obj.instance_type, collection(group) if group else None,
                        mesh(obj.data) if obj.type == "MESH" else None,
                        [material(slot.material) for slot in obj.material_slots],
                        [(m.type, m.show_render, m.show_viewport) for m in obj.modifiers]))

    return signature


def stamp_preview(scene):
    signature = _fingerprinter()
    for obj in scene.objects:
        if obj.get("gil_roundtrip_role") == "entity_root":
            obj["miliastra_preview_digest_v1"] = signature(obj)


def check_preview(roots):
    import bpy

    signature = _fingerprinter()
    issues = []
    proxies = legacy = 0
    base_names = {obj.get("miliastra_preview_base_collection") for obj in roots}
    renderable = set()

    def visit(layer):
        if layer.exclude or layer.collection.hide_render:
            return
        renderable.update(layer.collection.objects)
        for child in layer.children:
            visit(child)

    visit(bpy.context.view_layer.layer_collection)
    for obj in roots:
        kind = obj.get("miliastra_geometry_kind")
        if kind == "empty_host":
            continue
        expected = obj.get("miliastra_preview_digest_v1")
        problem = None
        if obj.hide_render or obj not in renderable or not obj.visible_get():
            problem = "hidden"
        elif kind == "native_asset" and (obj.instance_type != "COLLECTION" or not obj.instance_collection):
            problem = "missing_collection"
        elif expected and signature(obj) != expected:
            problem = "display_changed"
        elif not expected:
            legacy += 1
            # Pre-digest previews may use an appearance-specific copy of
            # the base collection. A different base is never that copy.
            if kind == "native_asset":
                base = obj.get("miliastra_preview_base_collection")
                if base and (base not in bpy.data.collections or
                             (obj.instance_collection.name != base and
                              obj.instance_collection.name in base_names)):
                    problem = "collection_changed"
        if kind == "bbox_proxy":
            proxies += 1
        if problem:
            issues.append({"key": obj.get("gil_entity_id"), "name": obj.name, "issue": problem})
    return {
        "status": "mismatch" if issues else "unverified" if proxies or legacy else "verified",
        "issue_count": len(issues), "issues": issues, "proxy_count": proxies, "legacy_count": legacy,
    }

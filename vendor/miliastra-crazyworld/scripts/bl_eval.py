#!/usr/bin/env python3
"""Shared helper (import inside Blender): evaluated world-space vertices per Miliastra entity."""
from __future__ import annotations

from contextlib import contextmanager

import bpy
from mathutils import Vector


def _owner_key(obj):
    cur = obj
    while cur is not None:
        if "gil_entity_id" in cur:
            return str(cur["gil_entity_id"])
        cur = cur.parent
    return None


@contextmanager
def render_visible_viewport():
    """Let Blender resolve hidden ancestors, alternative links and collection instances."""
    changed = []
    try:
        for collection in bpy.data.collections:
            if collection.hide_render and not collection.hide_viewport:
                collection.hide_viewport = True
                changed.append(collection)
        for obj in bpy.data.objects:
            # glTF traverses the instance source separately from the viewport graph.
            source = obj.instance_collection if obj.instance_type == "COLLECTION" else None
            if not obj.hide_viewport and (obj.hide_render or (source and source.hide_viewport)):
                obj.hide_viewport = True
                changed.append(obj)
        if changed:
            bpy.context.view_layer.update()
        yield
    finally:
        for item in changed:
            item.hide_viewport = False
        if changed:
            bpy.context.view_layer.update()


def visible_mesh_instances():
    """Yield evaluated meshes and their instancers for render and geometry QA."""
    with render_visible_viewport():
        deps = bpy.context.evaluated_depsgraph_get()
        for inst in deps.object_instances:
            obj = inst.object
            if obj.type != "MESH" or obj.hide_viewport or obj.hide_render:
                continue
            owner = inst.parent if (inst.is_instance and inst.parent) else obj
            if not (owner.hide_viewport or owner.hide_render):
                yield inst, owner


def entity_vertices() -> dict[str, list[Vector]]:
    """Return {gil_entity_id: [world-space Vector, ...]} from the evaluated depsgraph (instances included)."""
    out: dict[str, list[Vector]] = {}
    for inst, owner in visible_mesh_instances():
        obj = inst.object
        key = _owner_key(owner)
        if key is None:
            continue
        try:
            mesh = obj.to_mesh()
        except Exception:
            continue
        if mesh is not None:
            mw = inst.matrix_world
            out.setdefault(key, []).extend(mw @ v.co for v in mesh.vertices)
        obj.to_mesh_clear()
    return out


def bounds_of(verts) -> tuple[list[float], list[float]]:
    return (
        [min(v[i] for v in verts) for i in range(3)],
        [max(v[i] for v in verts) for i in range(3)],
    )

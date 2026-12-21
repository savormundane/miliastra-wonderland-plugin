"""Measure projected wing and inner-ring clearance from both blade sweep circles.

Run inside Blender with --factory-startup --disable-autoexec -b model.blend
--python-exit-code 1 --python examples/skyfin/check_clearance.py.
"""

import json

import bpy


def edge_radius(start, end):
    delta = end - start
    if delta.length_squared == 0:
        return start.length
    fraction = min(1.0, max(0.0, -start.dot(delta) / delta.length_squared))
    return (start + fraction * delta).length


def measure(side):
    objects = [
        obj
        for obj in bpy.context.scene.objects
        if obj.type == "MESH" and obj.name.startswith(side + ".")
    ]
    center = next(obj for obj in objects if ".rotor.boss" in obj.name).matrix_world.translation.xy
    blades, wing, ring = [], [], []
    for obj in objects:
        points = [(obj.matrix_world @ vertex.co).xy - center for vertex in obj.data.vertices]
        if ".rotor.impeller" in obj.name:
            blades.extend(point.length for point in points)
        elif ".wing." in obj.name or ".duct.inner-rim" in obj.name:
            radii = wing if ".wing." in obj.name else ring
            for edge in obj.data.edges:
                a, b = edge.vertices
                radii.append(edge_radius(points[a], points[b]))
    radius = max(blades)
    return {
        "blade_sweep_radius_m": radius,
        "wing_minimum_radius_m": min(wing),
        "ring_minimum_radius_m": min(ring),
        "wing_clearance_m": min(wing) - radius,
        "ring_clearance_m": min(ring) - radius,
    }


if __name__ == "__main__":
    results = {side: measure(side) for side in ("L", "R")}
    print(json.dumps(results, indent=2))
    for side, metrics in results.items():
        if min(metrics["wing_clearance_m"], metrics["ring_clearance_m"]) <= 0:
            raise ValueError(f"{side} blade sweep overlaps fixed geometry")

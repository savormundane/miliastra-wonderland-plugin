"""Build Skyfin, an original twin-duct survey craft, with official primitive IDs.

blender -b --factory-startup --python-exit-code 1 --python examples/skyfin/build.py -- --out skyfin --renders skyfin-renders
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from scene_builder import (
    Assembly,
    MiliastraSceneBuilder,
    build_and_save,
    P_BOX,
    P_CYL,
    P_SPHERE,
    P_PRISM,
)

PALETTE = {
    "ceramic": "e7e5d4",
    "shadow": "536169",
    "carbon": "202e39",
    "navy": "233d50",
    "orange": "eb6936",
    "gold": "f7b65c",
    "glass": "226b81",
    "mint": "93ddda",
    "metal": "95a8ad",
}
HERO = (12, -19, 19)
TARGET = (0, 0, 0)


# Individual milestone and assembly membership are also used by the exploded plate.
def part(group, stage, section, name, pid, xyz, size, paint, **rot):
    color = bytes.fromhex(PALETTE[paint])
    group.add(
        pid,
        f"{stage}.{section}.{name}",
        *xyz,
        *size,
        color=[c / 255 for c in color],
        climbable=False,
        **rot,
    )


def strut(group, stage, section, name, a, b, width, depth, paint):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    dz = b[2] - a[2]
    part(
        group,
        stage,
        section,
        name,
        P_BOX,
        [(x + y) / 2 for x, y in zip(a, b)],
        (width, math.hypot(length, dz), depth),
        paint,
        yaw=math.degrees(math.atan2(dx, dy)),
        rx=-math.degrees(math.atan2(dz, length)),
    )


def make_fuselage():
    hull = Assembly("Fuselage")

    def add(stage, section, name, pid, xyz, dims, color, **rot):
        part(hull, stage, section, name, pid, xyz, dims, color, **rot)

    add(1, "hull", "keel", P_SPHERE, (0, -0.45, 0), (2.82, 11.8, 1.48), "carbon")
    add(1, "hull", "shell", P_SPHERE, (0, -0.92, 0.23), (2.94, 11.15, 1.32), "ceramic")
    add(2, "cabin", "seal", P_SPHERE, (0, -2.46, 0.69), (2.03, 4.93, 0.98), "carbon")
    add(2, "cabin", "visor", P_SPHERE, (0, -2.47, 0.8), (1.89, 4.53, 1.02), "glass")
    add(3, "cabin", "roof", P_SPHERE, (0, -1.03, 0.99), (1.79, 1.85, 0.8), "ceramic")
    add(3, "cabin", "sensor", P_SPHERE, (0, -0.67, 1.35), (0.49, 0.92, 0.20), "orange")
    add(3, "hull", "nose-patch", P_SPHERE, (0, -5.50, 0.51), (0.77, 1.57, 0.39), "orange")
    add(2, "drive", "spine", P_SPHERE, (0, 2.65, 0.53), (1.95, 5.39, 1.46), "navy")
    add(3, "drive", "cowling", P_SPHERE, (0, 3.69, 0.85), (1.58, 2.53, 0.94), "orange")
    for i in range(6):
        add(
            3,
            "drive",
            f"vent-{i}",
            P_BOX,
            (0, 0.72 + i * 0.31, 1.02 + i * 0.035),
            (1.08 + 0.08 * i, 0.14, 0.14),
            "metal",
        )
    for i, (y, d, r, c) in enumerate(
        [
            (4.49, 1.32, 1.43, "carbon"),
            (5.03, 0.42, 1.50, "metal"),
            (5.24, 0.29, 1.32, "carbon"),
            (5.39, 0.10, 0.98, "glass"),
            (5.45, 0.055, 0.63, "mint"),
        ]
    ):
        add(2, "drive", f"nozzle-{i}", P_CYL, (0, y, 0.18), (r, r, d), c, rx=90)
    for sign in (-1, 1):
        add(
            2,
            "hull",
            f"cheek-{sign}",
            P_SPHERE,
            (sign * 0.99, -1.08, 0.14),
            (0.75, 5.68, 0.90),
            "ceramic",
        )
        strut(
            hull,
            3,
            "hull",
            f"cheek-inlay-{sign}",
            (sign * 1.12, -3.08, 0.37),
            (sign * 1.40, -0.50, 0.42),
            0.095,
            0.12,
            "orange",
        )
        strut(
            hull,
            2,
            "hull",
            f"runner-{sign}",
            (sign * 0.94, -3.10, -0.61),
            (sign * 1.04, 2.97, -0.63),
            0.29,
            0.27,
            "metal",
        )
    return hull


def make_half():
    wing = Assembly("Outrigger and lift duct")

    def add(stage, section, name, pid, xyz, dims, color, **rot):
        part(wing, stage, section, name, pid, xyz, dims, color, **rot)

    # The blade of the native triangular prism points along local -Y.
    add(
        1,
        "wing",
        "swept-shoulder",
        P_PRISM,
        (1.65, 0.38, 0.13),
        (5.15, 3.50, 0.44),
        "ceramic",
        yaw=-99,
    )
    add(
        2,
        "wing",
        "shoulder-inset",
        P_PRISM,
        (1.60, 0.75, 0.366),
        (3.93, 3.10, 0.045),
        "navy",
        yaw=-99,
    )
    add(
        3,
        "wing",
        "survey-chevron",
        P_PRISM,
        (2.02, 0.79, 0.395),
        (1.44, 1.95, 0.035),
        "orange",
        yaw=-99,
    )
    strut(wing, 2, "wing", "aft-spar", (0.87, 3.58, 0.04), (4.19, 2.48, 0.12), 0.60, 0.30, "shadow")
    strut(
        wing, 3, "wing", "spar-cap", (1.09, 3.49, 0.21), (3.99, 2.49, 0.28), 0.29, 0.10, "ceramic"
    )
    # A raised tail plane and painted extremity read clearly from the rear.
    strut(wing, 2, "tail", "raked-fin", (1.05, 2.63, 0.28), (1.71, 4.65, 1.88), 0.27, 0.67, "navy")
    strut(wing, 3, "tail", "tip", (1.54, 4.15, 1.51), (1.75, 4.79, 2.01), 0.29, 0.68, "orange")
    cx, cy, r, n = 4.98, 0.81, 1.81, 20
    # Three tiers form an open annular shroud. Alternating paint sectors are safety markings.
    for i in range(n):
        a = math.tau * i / n
        for stage, section, label, radius, z, width, height, paint in [
            (1, "duct", "case", r, 0.12, 0.38, 0.64, "navy"),
            (
                2,
                "duct",
                "lip",
                r,
                0.46,
                0.45,
                0.16,
                "orange" if 2 <= i <= 6 or 12 <= i <= 14 else "ceramic",
            ),
            (3, "duct", "inner-rim", 1.61, 0.37, 0.10, 0.12, "metal"),
        ]:
            add(
                stage,
                section,
                f"{label}-{i:02}",
                P_BOX,
                (cx + radius * math.cos(a), cy + radius * math.sin(a), z),
                (width, 2 * radius * math.tan(math.pi / n) + 0.025, height),
                paint,
                yaw=-math.degrees(a),
            )
    for i in range(9):
        a = math.tau * i / 9

        def radial(r, angle, z):
            return cx + r * math.cos(angle), cy + r * math.sin(angle), z

        strut(
            wing,
            2,
            "rotor",
            f"impeller-{i:02}",
            radial(0.30, a, 0),
            radial(1.47, a + 0.27, 0.12),
            0.32,
            0.14,
            "metal",
        )
    add(2, "rotor", "boss", P_CYL, (cx, cy, 0.14), (0.81, 0.81, 0.43), "carbon")
    add(3, "rotor", "cap", P_SPHERE, (cx, cy, 0.33), (0.73, 0.73, 0.39), "orange")
    add(3, "rotor", "pin", P_CYL, (cx, cy, 0.526), (0.22, 0.22, 0.055), "ceramic")
    for i in range(3):
        a = math.tau * i / 3
        strut(
            wing,
            2,
            "duct",
            f"bearing-support-{i}",
            (cx, cy, -0.19),
            (cx + r * math.cos(a), cy + r * math.sin(a), -0.17),
            0.14,
            0.1,
            "shadow",
        )
    add(3, "duct", "nav-lamp", P_SPHERE, (cx + r, cy, 0.54), (0.24, 0.50, 0.18), "mint")
    return wing


def camera(scene, name, loc, target, span):
    data = bpy.data.cameras.new(name)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
    data.type = "ORTHO"
    data.ortho_scale = span
    return obj


def setup_studio(scene):
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 12
    scene.cycles.use_denoising = True
    scene.world.use_nodes = True
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value = (0.70, 0.80, 0.91, 1)
    scene.world.node_tree.nodes.get("Background").inputs[1].default_value = 0.55
    for name, loc, power, size in [
        ("Softbox", (-6, -8, 14), 2600, 9),
        ("Fill", (10, -2, 8), 1200, 8),
        ("Rim", (0, 9, 10), 2250, 7),
    ]:
        light = bpy.data.lights.new(name, "AREA")
        light.energy = power
        light.shape = "DISK"
        light.size = size
        obj = bpy.data.objects.new(name, light)
        scene.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = (-obj.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = 1100, 860
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = "AgX"
    scene.render.image_settings.color_mode = "RGBA"


def make_renders(scene, objects, views, dst):
    def render(name, view):
        scene.camera = views[view]
        scene.render.filepath = str(dst / (name + ".png"))
        bpy.ops.render.render(write_still=True)

    # Before the final proportion pass the ducts sit closer to the keel and mask the inlay.
    for obj, side, stage, section in objects:
        if section in ("duct", "rotor"):
            obj.location.x -= side * 0.85
    for name, level in [("blockout", 1), ("structure", 2), ("before", 3)]:
        for obj, _, stage, _ in objects:
            obj.hide_render = stage > level
        render(name, "hero")
    for obj, side, _, section in objects:
        if section in ("duct", "rotor"):
            obj.location.x += side * 0.85
    for name in ("after", "top", "rear", "side", "detail"):
        render(name, "hero" if name == "after" else name)
    offsets = {
        "hull": (0, 0, 0),
        "cabin": (0, -1.25, 2.6),
        "drive": (0, 2.25, 1.35),
        "wing": (0.95, 0, 0),
        "tail": (1, 1.4, 2.7),
        "duct": (3.50, 0, 0),
        "rotor": (3.50, 0, 2.6),
    }
    anchors = {}
    for obj, side, _, section in objects:
        x, y, z = offsets[section]
        obj.location += Vector((side * x, y, z))
        anchors.setdefault(f"{side}:{section}", []).append(obj.location.copy())
    render("exploded", "exploded")
    bpy.context.view_layer.update()
    pixels = {}
    for key, points in anchors.items():
        center = sum(points, Vector()) / len(points)
        uv = world_to_camera_view(scene, scene.camera, center)
        pixels[key] = [
            round(uv.x * scene.render.resolution_x),
            round((1 - uv.y) * scene.render.resolution_y),
        ]
    (dst / "exploded-anchors.json").write_text(json.dumps(pixels, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--renders", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    builder = MiliastraSceneBuilder("Skyfin / Twin-duct survey craft")
    builder.place_assembly("fuselage", "C.", make_fuselage(), 0, 0)
    half = make_half()
    for prefix, mirror in [("R.", False), ("L.", True)]:
        builder.place_assembly("lift assemblies", prefix, half, 0, 0, mirror_x=mirror)
    report = build_and_save(
        builder,
        blend_path=out / "model.blend",
        request_path=out / "model.request",
        gia_path=out / "model.gia",
        asset_kind="prop",
        budget=256,
    )
    assert report["bbox_proxy_entities"] == 0
    scene = bpy.context.scene
    objects = []
    for obj in list(scene.objects):
        if obj.get("gil_entity_id"):
            side, stage, section, _ = obj.name.split(".", 3)
            objects.append((obj, {"C": 0, "R": 1, "L": -1}[side], int(stage), section))
    setup_studio(scene)
    views = {
        name: camera(scene, name, loc, target, span)
        for name, loc, target, span in [
            ("hero", HERO, TARGET, 16.8),
            ("top", (0, 0, 26), (0, 0, 0), 16.8),
            ("rear", (-10, 18, 8), TARGET, 16.7),
            ("side", (22, -0.05, 4), TARGET, 14),
            ("detail", (11, -5, 9), (4.4, 0.6, 0.15), 7.3),
            ("exploded", (9, -18, 23), (0, 0.35, 0.8), 24.2),
        ]
    }
    scene.camera = views["hero"]
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "model.blend"))
    if args.renders:
        args.renders.mkdir(parents=True, exist_ok=True)
        make_renders(scene, objects, views, args.renders.resolve())
    # The viewer exporter reopens the saved, assembled model.
    import export_webgl_preview

    # The exporter reads Blender-style arguments after the double dash.
    original_argv = sys.argv
    sys.argv = [
        "blender",
        "--",
        "--blend",
        str(out / "model.blend"),
        "--request",
        str(out / "model.request"),
        "--out",
        str(out / "preview.html"),
        "--title",
        "Skyfin",
    ]
    try:
        export_webgl_preview.main()
    finally:
        sys.argv = original_argv


if __name__ == "__main__":
    main()

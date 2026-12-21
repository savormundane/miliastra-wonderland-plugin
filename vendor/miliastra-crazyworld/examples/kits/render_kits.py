"""Render each assembly from installed native display meshes. Run inside Blender."""
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "scripts")]
from assemblies import add_kit
from bl_eval import bounds_of, entity_vertices
from doctor import find_miliastra_assets
from offline_asset_preview import NativeAssetPreview
from offline_gia.offline_blend_extract import entity_local_matrix
from scene_builder import MiliastraSceneBuilder


def render(kit, output, library):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    builder = MiliastraSceneBuilder(kit)
    recipe = add_kit(builder, kit)
    mesh = NativeAssetPreview(library)
    mesh.prepare(ent["prefab_id"] for ent in builder.entities)
    scene = bpy.context.scene
    for ent in builder.entities:
        obj = bpy.data.objects.new(ent["name"], None)
        scene.collection.objects.link(obj)
        obj["gil_entity_id"] = str(ent["local_id"])
        mesh.attach(obj, ent["prefab_id"])
        obj.matrix_local = entity_local_matrix(ent)
    bpy.context.view_layer.update()
    vertices = entity_vertices()
    assert set(vertices) == {str(i) for i in recipe["ids"]}
    lo, hi = bounds_of([v for group in vertices.values() for v in group])
    print(f"{kit}: {len(vertices)} native, {len(mesh.collections)} unique; bounds {lo}, {hi}")
    target = (Vector(lo) + Vector(hi)) / 2
    view = {"terrace": (5, 6, 5), "wall_corner": (6, -8, 6), "stair_gallery": (9, 6, 6)}[kit]
    bpy.ops.object.camera_add(location=target + Vector(view))
    cam = bpy.context.object
    cam.rotation_euler = (-Vector(view)).to_track_quat("-Z", "Y").to_euler()
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = {"terrace": 8.1, "wall_corner": 6, "stair_gallery": 10.4}[kit]
    scene.camera = cam
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, lo[2] - 0.003))
    ground = bpy.data.materials.new("Studio ground")
    ground.diffuse_color = (0.31, 0.34, 0.37, 1)
    bpy.context.object.data.materials.append(ground)
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.8, 0.8, 0.8, 1)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.75
    bpy.ops.object.light_add(type="AREA", location=target + Vector((2, 3, 7)))
    light = bpy.context.object
    light.rotation_euler = (target - light.location).to_track_quat("-Z", "Y").to_euler()
    light.data.energy = 1250
    light.data.shape = "DISK"
    light.data.size = 5
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 12
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 640, 480
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(output / f"{kit}.png")
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    output = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    output.mkdir(exist_ok=True, parents=True)
    library, _ = find_miliastra_assets()
    for kit in ("terrace", "wall_corner", "stair_gallery"):
        render(kit, output, library)

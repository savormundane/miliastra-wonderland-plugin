"""Build and probe a 90-degree stone corner with three unmodified native meshes."""
from pathlib import Path
import sys

import bpy
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from audit_scene import extract_evaluated_meshes
from scene_builder import MiliastraSceneBuilder, build_and_save


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    b = MiliastraSceneBuilder("石板转角")
    # Local X is the thin axis of this triangular wall. Turning it onto the
    # ground leaves the two 5 m legs against the west and north road edges.
    for name, pid, x, y, rz in (("西段", 20001307, -5, 0, 0),
                                ("收角", 20001331, 0, 0, -90),
                                ("北段", 20001307, 0, 5, 0)):
        b.prefab("road", pid, "路面·" + name, x, y, .2, rz=rz, collision=True, climbable=False)
    summary = build_and_save(b, blend_path=out / "corner.blend", request_path=out / "corner.request",
                             gia_path=out / "corner.gia")
    if summary["native_asset_entities"] != 3 or summary["bbox_proxy_entities"]:
        raise RuntimeError("Three native mesh instances are required")
    bpy.context.view_layer.update()
    verts, faces, _ = extract_evaluated_meshes(bpy.context.scene)
    meshes = [BVHTree.FromPolygons(v, faces[k], all_triangles=True) for k, v in verts.items()]

    def heights(x, y):
        hits = [m.ray_cast((x, y, 1), (0, 0, -1))[0] for m in meshes]
        return [p.z for p in hits if p is not None]

    for i in range(49):
        u = -2.4 + i * .1
        for d in (-.01, .01):
            for x, y in ((-2.5+d, u), (u, 2.5+d)):
                z = heights(x, y)
                if len(z) != 1 or abs(z[0] - .4) > .001:
                    raise ValueError(f"Gap, overlap or step at {(x, y)}: {z}")
    if heights(2, -2) or not heights(-2, 2):
        raise ValueError("Corner faces the wrong direction")
    print("NATIVE_CORNER_OK 196 seam probes and two orientation probes")


if __name__ == "__main__":
    main(Path(sys.argv[sys.argv.index("--")+1]).resolve())

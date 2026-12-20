#!/usr/bin/env python3
"""Build a folded, oblique-view painting from a portable manifest and bounded Geometrize ellipses.

Use Blender --background --factory-startup --python-exit-code 1 --python THIS_FILE
-- --manifest painting.json --out-dir out [--name painting].
Coordinates are canvas-edge units: pixel (i,j) has its center at (i+.5,j+.5).
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_gia import decode_gia_bytes
from geometric_art import parse_shapes
from offline_gia.offline_blend_extract import GIL_AXIS_SWAP
from scene_builder import MiliastraSceneBuilder, P_CYL, build_and_save
from output_paths import validate_art_outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-kind", choices=("single", "scene"), default="single")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--name", default="painting")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    if not args.name or Path(args.name).name != args.name:
        parser.error("--name must be a single filename stem")
    spec = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    w = positive_int(spec["image_width"], "image_width")
    h = positive_int(spec["image_height"], "image_height")
    count = positive_int(spec["expected_count"], "expected_count")
    fold = number(spec["fold_y"], "fold_y", 0, h)
    width_m = number(spec.get("canvas_width", 4), "canvas_width", 0, inclusive=False)
    scale = width_m / w
    angle = math.radians(number(spec.get("elevation_deg", 30), "elevation_deg", 0, 90, inclusive=False))
    thickness = number(spec.get("thickness", .002), "thickness", .0001)
    spacing = number(spec.get("layer_spacing", .0022), "layer_spacing", .0001)
    sine, cosine = math.sin(angle), math.cos(angle)
    models = load_layers(spec["layers"], args.manifest.parent, w, h, fold)
    actual = sum(len(shapes) for _, _, _, shapes in models)
    if actual != count:
        raise ValueError(f"expected_count={count}, fitted shapes={actual}")
    builder = MiliastraSceneBuilder(args.name)
    expected = {}
    grids = {}
    support = {}
    # Conservative screen-space tiles preserve paint order across overlapping shapes
    # on the same physical sheet, including separately fitted crops.
    tile = max(1, math.ceil(max(w, h) / 768))
    padding = (.5 * thickness + .0002) / scale
    for tag, plane, baseline, shapes in models:
        ground = plane == "ground"
        key = ("ground",) if ground else ("upright", baseline)
        if key not in grids:
            grids[key] = np.zeros((math.ceil(h/tile), math.ceil(w/tile)), dtype=np.int32)
        grid = grids[key]
        crossings = 0
        max_crossing = 0.0
        bottom = -math.inf
        for index, (x, y, ax, ay, bx, by, rgba) in enumerate(shapes, 1):
            dx = math.hypot(ax, bx) + padding
            half_height = math.hypot(ay, by)
            dy = half_height + padding
            crossing = baseline - (y-half_height) if ground else y+half_height-baseline
            if crossing > .001:
                crossings += 1
                max_crossing = max(max_crossing, crossing)
            bottom = max(bottom, y+half_height)
            cells = grid[max(0, math.floor((y-dy)/tile)):math.floor((y+dy)/tile)+1,
                         max(0, math.floor((x-dx)/tile)):math.floor((x+dx)/tile)+1]
            level = int(cells.max())
            cells[:] = level + 1
            depth = level * spacing
            # Move toward the viewer along its ray so screen coordinates stay fixed.
            if ground:
                center = ((x-w/2)*scale, (fold-y)*scale/sine-depth*cosine/sine, depth)
                u, v = (ax*scale, -ay*scale/sine, 0), (bx*scale, -by*scale/sine, 0)
            else:
                center = ((x-w/2)*scale, (fold-baseline)*scale/sine-depth,
                          (baseline-y)*scale/cosine+depth*sine/cosine)
                u, v = (ax*scale, 0, -ay*scale/cosine), (bx*scale, 0, -by*scale/cosine)
            name = f"{tag}_{index:05d}"
            axes, spans, rotation = ellipse_frame(u, v, thickness)
            builder.add_entity(tag, P_CYL, name, *center, *spans, *rotation,
                               color=[c/255 for c in rgba], collision=False, climbable=False)
            expected[name] = (Vector(center), axes, spans, rgba)
        support[tag] = {"plane": plane, "baseline_y": baseline, "crossing_count": crossings,
                        "max_crossing_px": max_crossing}
        if plane == "upright":
            support[tag]["bottom_minus_baseline_px"] = bottom-baseline
    out = args.out_dir.resolve()
    sources = [args.manifest, *(args.manifest.parent / layer["shapes"] for layer in spec["layers"])]
    validate_art_outputs(sources, out, args.name, "geometry")
    blend = out / (args.name + ".blend")
    gia = out / (args.name + ".gia")
    bpy.context.preferences.filepaths.save_version = 0
    result = build_and_save(builder, blend_path=blend, request_path=out/(args.name+".request"),
                            gia_path=gia, budget=count, asset_kind=args.asset_kind)
    if not result["gia_verified"]:
        raise ValueError("GIA binary readback failed")
    error = finish_blend(gia, expected, fold, h, scale, sine, cosine, width_m)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend), compress=True)
    result.update(image_size=[w,h], fold_y=fold, elevation_deg=math.degrees(angle),
                  canvas_width_m=width_m, layer_support=support,
                  layer_counts={tag: len(shapes) for tag, _, _, shapes in models},
                  max_depth_levels=max(int(grid.max()) for grid in grids.values()),
                  max_center_or_axis_error_m=error, verified_rgb_count=count)
    (out/(args.name+".geometry.json")).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"FOLDED_PAINTING_VERIFIED entities={count} max_center_or_axis_error_m={error:.7g}")


def number(value, label, low=-math.inf, high=math.inf, inclusive=True):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    if not (low <= value <= high if inclusive else low < value < high):
        raise ValueError(f"{label} out of range: {value}")
    return value


def positive_int(value, label):
    if type(value) is not int or value <= 0:
        raise ValueError(f"{label} must be a positive integer")
    return value


def load_layers(layers, folder, width, height, fold):
    if not isinstance(layers, list) or not layers:
        raise ValueError("layers must be a nonempty list")
    models = []
    names = set()
    for layer in layers:
        name = layer["name"]
        if not isinstance(name, str) or not name or name in names:
            raise ValueError(f"Layer name must be a unique nonempty string: {name!r}")
        names.add(name)
        plane = layer["plane"]
        if plane not in ("ground", "backdrop", "upright"):
            raise ValueError(f"{name}: unknown plane {plane!r}")
        baseline = number(layer["baseline_y"], "baseline_y", fold, height) if plane == "upright" else fold
        path = folder / layer["shapes"]
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        embedded = None
        if "width" in document or "height" in document:
            embedded = [positive_int(document[k], f"{name}.{k}") for k in ("width", "height")]
        if embedded and "fit_size" in layer and layer["fit_size"] != embedded:
            raise ValueError(f"{name}: fit_size={layer['fit_size']} disagrees with fitted canvas {embedded}")
        fw, fh = [positive_int(n, "fit_size") for n in layer.get("fit_size", embedded or [width, height])]
        default_source = [fw, fh] if "offset_px" in layer else [width, height]
        sw, sh = [number(n, "source_size", 0, inclusive=False) for n in layer.get("source_size", default_source)]
        ox, oy = [number(n, "offset_px", 0) for n in layer.get("offset_px", [0,0])]
        if ox+sw > width or oy+sh > height:
            raise ValueError(f"{name}: source crop extends beyond image")
        entries = parse_shapes(document, fw, fh)
        if "count" in layer and len(entries) != positive_int(layer["count"], f"{name}.count"):
            raise ValueError(f"{name}: expected {layer['count']} ellipses, found {len(entries)}")
        rows = []
        for shape in entries:
            if shape["type"] != 16:
                raise ValueError(f"{name}: expected opaque rotated ellipses (type 16)")
            x, y, rx, ry, angle = shape["data"]
            c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            sx, sy = sw/fw, sh/fh
            rows.append((ox+x*sx, oy+y*sy, rx*c*sx, rx*s*sy, -ry*s*sx, ry*c*sy, shape["color"]))
        models.append((name, plane, baseline, rows))
    return models


def ellipse_frame(u, v, thickness):
    # Left singular vectors of the affine image of a unit disk are its principal axes.
    axes, radii, _ = np.linalg.svd(np.column_stack([u,v]), full_matrices=False)
    first, second = (Vector(a) for a in axes.T)
    normal = first.cross(second).normalized()
    basis = Matrix((first, second, normal)).transposed()
    swap = GIL_AXIS_SWAP.to_3x3()
    angles = (swap @ basis @ swap).to_euler("ZXY")
    spans = (2*radii[0], 2*radii[1], thickness)
    if round(float(min(spans)), 4) <= 0:
        raise ValueError("Ellipse diameter rounds to zero at native transform precision")
    return (first, second, normal), spans, [math.degrees(k) for k in angles]


def finish_blend(gia, expected, fold, height, scale, sine, cosine, width_m):
    from offline_gia.offline_blend_extract import entity_local_matrix

    data = decode_gia_bytes(gia.read_bytes())
    # The identity host is generated on export and has no fitted Blender mesh.
    decoded = [e for e in data["entities"] if not data["prefab_count"] or e["gia_parent_id"] is not None]
    objects = {obj["gil_entity_name"]: obj for obj in bpy.context.scene.objects}
    if objects.keys() != expected.keys() or {e["name"] for e in decoded} != expected.keys() or len(decoded) != len(expected):
        raise ValueError("GIA, Blender and fitted entity names differ")
    scene = bpy.context.scene
    scene["miliastra_rotation_convention"] = "unity-zxy-v1"
    maximum = 0
    for entity in decoded:
        name = entity["name"]
        center, axes, spans, rgba = expected[name]
        rgb = int.from_bytes(bytes(rgba[:3]), "big")
        if (entity["prefab_id"] != P_CYL or entity["appearance"]["color_argb"] != 0xff000000 | rgb
                or entity["appearance"]["color_rgb"] != rgb):
            raise ValueError(f"{name}: GIA prefab or color differs from fit")
        obj = objects[name]
        obj["miliastra_rotation_convention"] = scene["miliastra_rotation_convention"]
        for mat in (obj.matrix_world, entity_local_matrix(entity)):
            error = max((mat.translation-center).length,
                        *((mat.col[i].xyz-axes[i]*spans[i]).length/2 for i in range(3)))
            if error > .0003 + max(spans)*.000003 + center.length*.0000002:
                raise ValueError(f"{name}: center or principal axis differs by {error} m")
            maximum = max(maximum, error)
        obj.color = tuple(srgb_to_linear(c/255) for c in rgba[:3]) + (1,)
    scene.view_settings.view_transform = "Standard"
    direction = Vector((0,-cosine,sine))
    # Center the orthographic view on the projection of the source image midpoint.
    target = Vector((0,sine,cosine)) * ((fold-height/2)*scale)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                space.region_3d.view_perspective = "ORTHO"
                space.region_3d.view_rotation = direction.to_track_quat("Z", "Y")
                space.region_3d.view_location = target
                space.region_3d.view_distance = max(width_m,height*scale)*1.5
                space.overlay.show_overlays = False
                space.shading.color_type = "OBJECT"
                space.shading.light = "FLAT"
    return maximum


def srgb_to_linear(c):
    return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4


if __name__ == "__main__":
    main()

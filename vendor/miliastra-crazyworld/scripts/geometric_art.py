#!/usr/bin/env python3
"""Build a vertical Miliastra painting from opaque Geometrize shape JSON.

Run inside Blender with --factory-startup --background --disable-autoexec.
The supported Geometrize types are rectangle (1), ellipse (8), rotated ellipse
(16), and circle (32). Shapes must already be bounded to the image canvas.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scene_builder import MiliastraSceneBuilder, build_and_save
from output_paths import validate_art_outputs


def arguments() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Geometrize JSON file")
    parser.add_argument("--image-width", type=int, required=True)
    parser.add_argument("--image-height", type=int, required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--name", default="painting", help="Output filename prefix")
    parser.add_argument("--canvas-width", type=float, default=4.0, help="World width in meters")
    parser.add_argument("--thickness", type=float, default=0.02, help="Each component's thickness in meters")
    parser.add_argument("--layer-spacing", type=float, default=0.0002, help="Depth difference per overlapping layer in meters")
    parser.add_argument("--budget", type=int, default=0, help="Maximum total entities; zero means no cap")
    parser.add_argument("--asset-kind", choices=("single", "scene"), default="single")
    parser.add_argument("--export-mode", choices=("classic", "unlimited"), default="unlimited")
    parser.add_argument("--drop-subprecision", action="store_true", help="Discard shapes whose dimensions round to zero; report the count")
    return parser.parse_args(argv)


def main() -> None:
    args = arguments()
    if args.image_width <= 0 or args.image_height <= 0:
        raise ValueError("Image dimensions must be positive")
    if not all(math.isfinite(v) and v > 0 for v in (args.canvas_width, args.thickness, args.layer_spacing)):
        raise ValueError("Canvas width, thickness, and layer spacing must be positive finite numbers")
    if args.layer_spacing < 0.0001:
        raise ValueError("Layer spacing must be at least 0.0001 m because builder positions are rounded to four decimal places")
    if args.budget < 0:
        raise ValueError("Budget must be nonnegative")
    if not args.name or Path(args.name).name != args.name:
        raise ValueError("Name must be a filename, not a path")

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    shapes = parse_shapes(data, args.image_width, args.image_height)
    scale = args.canvas_width / args.image_width
    kept_shapes = [shape for shape in shapes if representable(shape, scale)]
    dropped = len(shapes) - len(kept_shapes)
    if dropped and not args.drop_subprecision:
        raise ValueError(f"{dropped} shapes become zero-sized after scale rounding; refit, increase the artwork size, or use --drop-subprecision")
    if not kept_shapes:
        raise ValueError("No representable shapes remain")
    shapes = kept_shapes
    if args.budget and len(shapes) > args.budget:
        raise ValueError(f"{len(shapes)} shapes exceed budget {args.budget}")

    # The builder rounds positions/scales to 0.1 mm; pad conservative bounds so
    # shapes that could meet after rounding cannot share a depth layer.
    layers = assign_layers(shapes, padding=0.0002 / scale)
    builder = MiliastraSceneBuilder(args.name)
    for index, (shape, layer) in enumerate(zip(shapes, layers)):
        place_shape(builder, shape, layer, index, scale, args)

    out = Path(args.out_dir)
    validate_art_outputs([args.input], out, args.name, "geometry")
    out.mkdir(parents=True, exist_ok=True)
    result = build_and_save(
        builder,
        blend_path=out / f"{args.name}.blend",
        request_path=out / f"{args.name}.request",
        gia_path=out / f"{args.name}.gia",
        asset_kind=args.asset_kind,
        export_mode=args.export_mode,
    )
    summary = {
        "input": str(Path(args.input).resolve()),
        "canvas_image_px": [args.image_width, args.image_height],
        "canvas_m": [args.canvas_width, args.canvas_width * args.image_height / args.image_width],
        "shape_count": len(shapes),
        "subprecision_shapes_dropped": dropped,
        "gia_backend": result["gia_backend"],
        "host_count": result["gia_prefab_count"],
        "total_entities": len(shapes) + result["gia_prefab_count"],
        "component_thickness_m": args.thickness,
        "layer_spacing_m": args.layer_spacing,
        "depth_layers": max(layers) + 1,
        "expected_overall_depth_m": args.thickness + max(layers) * args.layer_spacing,
        "build": result,
    }
    (out / f"{args.name}.geometry.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("GEOMETRIC_ART_SUMMARY=" + json.dumps(summary, ensure_ascii=False))


def parse_shapes(document: dict, width: int, height: int) -> list[dict]:
    raw_shapes = document.get("shapes")
    if not isinstance(raw_shapes, list) or not raw_shapes:
        raise ValueError("Input must contain a nonempty shapes array")
    shapes = []
    lengths = {1: 4, 8: 4, 16: 5, 32: 3}
    for index, raw in enumerate(raw_shapes):
        shape_type = raw.get("type")
        values = raw.get("data")
        color = raw.get("color")
        if shape_type not in lengths or not isinstance(values, list) or len(values) != lengths[shape_type]:
            raise ValueError(f"Shape {index}: supported types are rectangle 1, ellipse 8, rotated ellipse 16, circle 32")
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
            raise ValueError(f"Shape {index}: invalid geometric values")
        if not isinstance(color, list) or len(color) != 4 or not all(isinstance(v, int) and 0 <= v <= 255 for v in color):
            raise ValueError(f"Shape {index}: color must be four integer RGBA values in 0..255")
        if color[3] != 255:
            raise ValueError(f"Shape {index}: semi-transparent shapes need a separately verified game compositing workflow")

        if shape_type == 1:
            x0, y0, x1, y1 = values
            if x0 >= x1 or y0 >= y1:
                raise ValueError(f"Shape {index}: rectangle must have positive width and height")
            bounds = (x0, y0, x1, y1)
        else:
            if shape_type == 32:
                x, y, rx = values
                ry, angle = rx, 0.0
            else:
                x, y, rx, ry = values[:4]
                angle = values[4] if shape_type == 16 else 0.0
            if rx <= 0 or ry <= 0:
                raise ValueError(f"Shape {index}: ellipse radii must be positive")
            c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            dx, dy = math.hypot(rx * c, ry * s), math.hypot(rx * s, ry * c)
            bounds = (x - dx, y - dy, x + dx, y + dy)
        x0, y0, x1, y1 = bounds
        if x0 < -0.001 or y0 < -0.001 or x1 > width + 0.001 or y1 > height + 0.001:
            raise ValueError(f"Shape {index} extends outside the canvas; fit bounded shapes or explicitly handle clipping")
        shapes.append({"type": shape_type, "data": values, "color": color, "bounds": bounds})
    return shapes


def assign_layers(shapes: list[dict], padding: float = 0.0) -> list[int]:
    layers: list[int] = []
    for i, shape in enumerate(shapes):
        x0, y0, x1, y1 = shape["bounds"]
        layer = 0
        for previous, previous_layer in zip(shapes[:i], layers):
            px0, py0, px1, py1 = previous["bounds"]
            if x0 <= px1 + padding and x1 + padding >= px0 and y0 <= py1 + padding and y1 + padding >= py0:
                layer = max(layer, previous_layer + 1)
        layers.append(layer)
    return layers


def representable(shape: dict, scale: float) -> bool:
    values = shape["data"]
    if shape["type"] == 1:
        widths = (values[2] - values[0], values[3] - values[1])
    elif shape["type"] == 32:
        widths = (2 * values[2], 2 * values[2])
    else:
        widths = (2 * values[2], 2 * values[3])
    return all(round(width * scale, 4) > 0 for width in widths)


def place_shape(builder: MiliastraSceneBuilder, shape: dict, layer: int, index: int, scale: float, args: argparse.Namespace) -> None:
    values = shape["data"]
    rgba = [c / 255 for c in shape["color"]]
    depth = -layer * args.layer_spacing
    if shape["type"] == 1:
        x0, y0, x1, y1 = values
        builder.box("painting", f"rectangle_{index:04}", (x0 - args.image_width / 2) * scale,
                    (x1 - args.image_width / 2) * scale, depth - args.thickness / 2,
                    depth + args.thickness / 2, (args.image_height - y1) * scale,
                    (args.image_height - y0) * scale, rgba)
        builder.expected_float.add(builder.entities[-1]["local_id"])
        return

    if shape["type"] == 32:
        x, y, rx = values
        ry, angle = rx, 0.0
    else:
        x, y, rx, ry = values[:4]
        angle = values[4] if shape["type"] == 16 else 0.0
    # Matrix-conjugated game Y-X-Z Euler rotation for Rx_blender(-90) @ Rz_image(angle).
    rx_deg = ((90.0 - angle + 180.0) % 360.0) - 180.0
    builder.add_entity("painting", 10009008, f"ellipse_{index:04}",
                       (x - args.image_width / 2) * scale, depth, (args.image_height - y) * scale,
                       2 * rx * scale, 2 * ry * scale, args.thickness,
                       rx=rx_deg, ry=-90, rz=-90, color=rgba, float_ok=True)


if __name__ == "__main__":
    main()

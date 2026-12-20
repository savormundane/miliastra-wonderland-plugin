"""Fit opaque, bounded Geometrize type-16 ellipses to a raster or foreground mask."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import numpy as np
from PIL import Image, ImageOps
from output_paths import validate_outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--budget", required=True, type=int, help="maximum ellipse count")
    parser.add_argument("--mask", type=Path, help="white foreground, same dimensions as oriented input")
    parser.add_argument("--max-side", type=int, default=384, help="working resolution, downsample only")
    parser.add_argument("--candidates", type=int, default=96, help="random proposals per ellipse")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--refine-passes", type=int, default=0,
                        help="occlusion-aware geometry refinement passes (typically 1–4)")
    parser.add_argument("--preview", type=Path, help="RGBA PNG with transparent holes")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if min(args.budget, args.candidates, args.max_side) < 1 or not 0 <= args.seed < 2**32:
        parser.error("budget, candidates and max-side must be positive; seed must fit uint32")
    if args.refine_passes < 0:
        parser.error("refine-passes must be nonnegative")
    try:
        validate_outputs([args.image, args.mask], [(args.output, (".json",)), (args.preview, (".png",)),
                                                   (args.report, (".json",))])
    except ValueError as exc:
        parser.error(f"use distinct output paths separate from the input files. {exc}")
    started = time.perf_counter()
    with Image.open(args.image) as src:
        reference = ImageOps.exif_transpose(src).convert("RGB")
    original = reference.size
    resized = reference.copy()
    resized.thumbnail((args.max_side, args.max_side), Image.Resampling.LANCZOS)
    target = np.array(resized)
    h, w, _ = target.shape
    mask = np.ones((h, w), dtype=bool)
    if args.mask:
        with Image.open(args.mask) as matte:
            matte = ImageOps.exif_transpose(matte)
            if matte.size != original:
                parser.error(f"mask dimensions {matte.size} must match input {original}")
            foreground = matte.convert("L").point(lambda value: 255 if value >= 128 else 0, mode="1")
        mask = np.asarray(foreground.resize((w, h), Image.Resampling.NEAREST))
    if not mask.any():
        parser.error("the mask contains no foreground at working resolution")
    if args.mask and resized.size != original:
        target[mask] = resize_foreground_rgb(reference, foreground, (w, h), mask)

    with tempfile.TemporaryDirectory() as working:
        packet = Path(working) / "pixels.bin"
        rows = Path(working) / "ellipses.txt"
        with packet.open("wb") as file:
            np.array([w, h], dtype=np.int32).tofile(file)
            target.tofile(file)
            mask.astype(np.uint8).tofile(file)
            orientation(target).astype(np.float32).tofile(file)
        subprocess.run([core(), packet, rows, str(args.budget), str(args.candidates),
                        str(args.seed), str(args.refine_passes)], check=True)
        geometries = [list(map(float, line.split()[:5])) for line in rows.read_text().splitlines()]

    # Replay the serialized geometry, then refit each color on its surviving pixels.
    owner = np.full((h, w), -1, dtype=np.int32)
    for index, geometry in enumerate(geometries):
        region, inside = footprint(geometry, w, h)
        owner[region][inside] = index
    covered = owner >= 0
    counts = np.bincount(owner[covered], minlength=len(geometries))
    hidden = int(np.count_nonzero(counts == 0))
    if hidden:
        # Reuse occluded slots for gaps, then the largest remaining color errors.
        initial = np.zeros((len(geometries), 3), dtype=np.float64)
        for k in range(3):
            sums = np.bincount(owner[covered], weights=target[:, :, k][covered], minlength=len(geometries))
            initial[:, k] = sums / np.maximum(counts, 1)
        residual = np.full((h, w), 3*255**2+1., dtype=np.float64)
        residual[covered] = np.sum((target[covered] - initial[owner[covered]])**2, axis=1)
        residual[~mask] = -1
        for pixel in np.argsort(residual.ravel())[::-1]:
            if len(geometries) >= args.budget + hidden or residual.flat[pixel] <= 0:
                break
            previous = owner.flat[pixel]
            if previous >= 0:
                if counts[previous] == 1:
                    continue
                counts[previous] -= 1
            y, x = divmod(int(pixel), w)
            owner.flat[pixel] = len(geometries)
            geometries.append([x+.5, y+.5, .45, .45, 0])
        covered = owner >= 0
    ids = owner[covered]
    counts = np.bincount(ids, minlength=len(geometries))
    colors = np.zeros((len(geometries), 3), dtype=np.uint8)
    visible = counts > 0
    for k in range(3):
        sums = np.bincount(ids, weights=target[:, :, k][covered], minlength=len(geometries))
        colors[visible, k] = np.rint(sums[visible] / counts[visible]).astype(np.uint8)
    shapes = [{"type": 16, "data": [*g[:4], int(g[4]) % 180], "color": [*c.tolist(), 255]}
              for g, c, seen in zip(geometries, colors, visible) if seen]
    write_json(args.output, {"width": w, "height": h, "shapes": shapes})
    preview = np.zeros((h, w, 4), dtype=np.uint8)
    preview[covered, :3] = colors[ids]
    preview[covered, 3] = 255
    if args.preview:
        args.preview.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(preview).save(args.preview, format="PNG")
    matched = covered & mask
    delta = preview[matched, :3].astype(np.float64) - target[matched]
    report = {
        "source_size": list(original), "canvas_size": [w, h], "budget": args.budget,
        "candidates": args.candidates, "seed": args.seed, "refine_passes": args.refine_passes,
        "shape_count": len(shapes),
        "hidden_ellipses_removed": int((~visible).sum()), "mask_pixels": int(mask.sum()),
        "covered_mask_pixels": int(matched.sum()), "mask_coverage": float(matched.sum() / mask.sum()),
        "outside_mask_pixels": int((covered & ~mask).sum()), "min_visible_pixels": int(counts[visible].min()),
        "covered_rgb_rmse": float(np.sqrt(np.mean(delta**2))),
    }
    if args.mask:
        report["mask_topology_8"] = component_stats(mask)
        report["covered_mask_topology_8"] = component_stats(matched)
    report["seconds"] = round(time.perf_counter() - started, 3)
    if args.report:
        write_json(args.report, report)
    print(json.dumps(report))


def resize_foreground_rgb(reference, foreground, size, mask):
    # Normalize the filtered colors by foreground support so background cannot bleed in.
    support = np.asarray(foreground, dtype=np.float32)
    resampling = Image.Resampling.BILINEAR
    weights = np.asarray(Image.fromarray(support).resize(size, resampling))[mask]
    colors = []
    for channel in reference.split():
        values = np.asarray(channel) * support
        filtered = np.asarray(Image.fromarray(values).resize(size, resampling))[mask]
        colors.append(filtered / weights)
    return np.rint(np.column_stack(colors)).astype(np.uint8)


def component_stats(mask):
    padded = np.pad(mask, 1, mode="constant")
    stride = padded.shape[1]
    remaining = bytearray(padded.tobytes())
    offsets = (-stride-1, -stride, -stride+1, -1, 1, stride-1, stride, stride+1)
    components = largest = 0
    start = remaining.find(b"\x01")
    while start >= 0:
        components += 1
        size = 0
        remaining[start] = 0
        stack = [start]
        while stack:
            pixel = stack.pop()
            size += 1
            for offset in offsets:
                neighbor = pixel + offset
                if remaining[neighbor]:
                    remaining[neighbor] = 0
                    stack.append(neighbor)
        largest = max(largest, size)
        start = remaining.find(b"\x01", start + 1)
    return {"components": components, "largest_fraction": largest / int(mask.sum()) if largest else 0.0}


def core():
    source = Path(__file__).with_suffix(".cpp")
    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        raise SystemExit("Install a C++17 g++ or clang++ compiler and place it on PATH.")
    key = hashlib.sha256(source.read_bytes() + os.fsencode(compiler)).hexdigest()[:20]
    cache = Path(tempfile.gettempdir()) / "miliastra-ellipse-fit" / key
    cache.mkdir(parents=True, exist_ok=True)
    executable = cache / ("fit.exe" if os.name == "nt" else "fit")
    if not executable.exists():
        with tempfile.TemporaryDirectory(dir=cache) as build:
            compiled = Path(build) / executable.name
            subprocess.run([compiler, "-std=c++17", "-O3", source, "-o", compiled], check=True)
            try:
                compiled.rename(executable)
            except FileExistsError:
                # On Windows another layer can publish the same build first.
                pass
    return executable


def orientation(target):
    # Principal eigenvector of the local structure tensor is the edge normal.
    gray = target @ np.array([.299, .587, .114], dtype=np.float32)
    pad = np.pad(gray, 1, mode="edge")
    gx = pad[1:-1, 2:] - pad[1:-1, :-2]
    gy = pad[2:, 1:-1] - pad[:-2, 1:-1]
    radius = max(1, round(max(gray.shape) / 128))
    size = 2 * radius + 1
    def local_sum(values):
        padded = np.pad(values, radius, mode="edge")
        integral = np.pad(padded.cumsum(0, dtype=np.float64).cumsum(1), ((1, 0), (1, 0)))
        return integral[size:, size:] - integral[:-size, size:] - integral[size:, :-size] + integral[:-size, :-size]
    return .5 * np.degrees(np.arctan2(local_sum(2 * gx * gy), local_sum(gx * gx - gy * gy))) + 90


def footprint(geometry, width, height):
    x, y, a, b, angle = geometry
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    dx, dy = math.hypot(a*c, b*s), math.hypot(a*s, b*c)
    left, right = max(0, math.floor(x-dx)), min(width, math.ceil(x+dx))
    top, bottom = max(0, math.floor(y-dy)), min(height, math.ceil(y+dy))
    yy, xx = np.ogrid[top:bottom, left:right]
    xx, yy = xx+.5-x, yy+.5-y
    inside = ((xx*c+yy*s)/a)**2 + ((yy*c-xx*s)/b)**2 <= 1
    return np.s_[top:bottom, left:right], inside


def write_json(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    main()

"""Prepare full-frame cutout mattes and inferred landscape backgrounds.

Coordinates are integer pixel centres after applying the reference's EXIF
orientation, with (0, 0) at top left. Polygon JSON: {"size":[w,h],"polygons":[{"outer":[[x,y],...],
"holes":[[[x,y],...]]}]}. Supply separate polygons for separate pieces.
White foreground / black background PNG masks use luminance >= 128.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy import ndimage as nd
from output_paths import validate_outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("image", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--mask", type=Path)
    source.add_argument("--polygons", type=Path)
    parser.add_argument("--out-mask", type=Path, required=True)
    parser.add_argument("--refine", choices=["cypress"], help="warm, dark edge pixels favour the silhouette")
    parser.add_argument("--band", type=int, default=4, help="maximum refinement band in input pixels")
    parser.add_argument("--fill", choices=["rows", "patches"])
    parser.add_argument("--out-background", type=Path)
    parser.add_argument("--margin", type=int, default=0, help="extra fill pixels beyond the exported mask")
    parser.add_argument("--patch-radius", type=int, default=10, help="half-width of a square donor patch in input pixels")
    parser.add_argument("--seams", choices=["feather", "poisson"], default="feather",
                        help="patch overlap feathering or screened Poisson blending (uses more memory)")
    args = parser.parse_args()
    if args.seams == "poisson" and args.fill != "patches":
        parser.error("--seams poisson requires --fill patches")
    if bool(args.fill) != bool(args.out_background):
        parser.error("--fill and --out-background must be used together")
    if args.margin < 0 or args.band < 1 or args.patch_radius < 1:
        parser.error("use a non-negative margin and positive band and patch radius")
    outputs = [args.out_mask] + ([args.out_background] if args.fill else [])
    try:
        validate_outputs([args.image, args.mask, args.polygons], [(p, (".png",)) for p in outputs])
    except ValueError as exc:
        parser.error(f"use distinct output PNG paths separate from the input files. {exc}")
    try:
        with Image.open(args.image) as image:
            ref = ImageOps.exif_transpose(image)
            rgb = np.array(ref.convert("RGB"))
            mask = load_mask(ref.size, args.mask, args.polygons)
        if args.refine and mask.any() and not mask.all():
            mask = refine_cypress(rgb, mask, args.band)
        if not mask.any():
            raise ValueError("empty foreground")
        if args.fill:
            area = nd.binary_dilation(mask, iterations=args.margin) if args.margin else mask
            if area.all():
                raise ValueError("no background pixels to sample")
            background = fill_rows(rgb, area) if args.fill == "rows" else fill_patches(rgb, area, args.patch_radius, args.seams)
        for p in outputs:
            p.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(mask.astype("uint8") * 255).save(args.out_mask)
        if args.fill:
            Image.fromarray(background).save(args.out_background)
            print(f"{args.fill}: inferred {area.sum()} pixels. Inspect stroke direction, repeated texture and the cutout boundary.")
        print(f"{mask.shape[1]}x{mask.shape[0]}, foreground {mask.sum()} pixels, {nd.label(mask, np.ones((3, 3)))[1]} connected pieces.")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


def load_mask(size, mask_path, polygon_path):
    if mask_path:
        with Image.open(mask_path) as image:
            mask = ImageOps.exif_transpose(image)
            if mask.size != size:
                raise ValueError("mask size must match image size after applying EXIF orientation")
            return np.array(mask.convert("L")) >= 128
    data = json.loads(polygon_path.read_text(encoding="utf-8-sig"))
    if data["size"] != list(size):
        raise ValueError("polygon size must match image size")
    result = np.zeros(size[::-1], dtype=bool)
    for polygon in data["polygons"]:
        layer = Image.new("1", size)
        draw = ImageDraw.Draw(layer)
        for i, ring in enumerate([polygon["outer"], *polygon.get("holes", [])]):
            if len(ring) < 3 or any(len(p) != 2 or any(type(v) is not int or v < 0 or v >= limit for v, limit in zip(p, size)) for p in ring):
                raise ValueError("each ring needs at least three in-frame integer pixel coordinates")
            draw.polygon([tuple(p) for p in ring], fill=int(i == 0))
        result |= np.asarray(layer)
    return result


def refine_cypress(rgb, mask, band):
    distance = nd.distance_transform_edt(mask) - nd.distance_transform_edt(~mask)
    r, g, b = rgb.astype(np.float32).transpose(2, 0, 1)
    # Reproduce the warm/dark cypress cue, measured in pixels of edge displacement.
    shift = np.clip((r - b + 1) / 9, -2.4, 2.4) + np.clip((65 - (r + g + b) / 3) / 20, -1.4, 1.4)
    score = nd.gaussian_filter(distance + np.clip(shift, -band, band), 0.52)
    ys, xs = np.where((np.abs(distance) <= band) & ((score > 0) != mask))
    padded = np.pad(mask, 1)
    for i in np.argsort(-np.abs(score[ys, xs]), kind="stable"):
        y, x = ys[i], xs[i]
        window = padded[y:y + 3, x:x + 3]
        # Simple-point test: preserve connected foreground and background locally.
        fg = window.copy()
        fg[1, 1] = False
        bg = ~window
        bg[1, 1] = False
        labels, _ = nd.label(bg)
        adjacent = labels[[0, 1, 1, 2], [1, 0, 2, 1]]
        if nd.label(fg, np.ones((3, 3)))[1] == 1 and len(np.unique(adjacent[adjacent > 0])) == 1:
            window[1, 1] = score[y, x] > 0
    return padded[1:-1, 1:-1]


def fill_rows(rgb, area):
    clean = rgb.copy()
    for y in np.flatnonzero(area.any(axis=1)):
        row = area[y]
        edges = np.flatnonzero(np.diff(np.r_[False, row, False])).reshape(-1, 2)
        for i, (left, right) in enumerate(edges):
            columns = np.arange(left, right)
            left_n = min(16, left - (edges[i - 1, 1] if i else 0))
            right_n = min(16, (edges[i + 1, 0] if i + 1 < len(edges) else len(row)) - right)
            if not (left_n or right_n):
                raise ValueError(f"row {y} has no known water pixels; try --fill patches")
            if left_n:
                lrgb = rgb[y, left - 1 - (columns - left) % left_n]
            if right_n:
                rrgb = rgb[y, right + (right - 1 - columns) % right_n]
            if left_n and right_n:
                weight = ((columns - left + 1) / (right - left + 1))[:, None]
                clean[y, columns] = np.rint((1 - weight) * lrgb + weight * rrgb)
            else:
                clean[y, columns] = lrgb if left_n else rrgb
    return clean


def fill_patches(rgb, area, radius, seams):
    h, w = area.shape
    side = radius * 2 + 1
    # Donors contain exclusively observed pixels, including edge-clamped samples.
    valid = ~nd.maximum_filter(area, size=side, mode="nearest")
    all_y, all_x = np.where(valid)
    if not len(all_y):
        raise ValueError("no intact donor patch fits; reduce --patch-radius")
    source = np.pad(rgb, ((radius, radius), (radius, radius), (0, 0)), mode="edge")
    clean = rgb.copy()
    known = ~area.copy()
    if seams == "poisson":
        donor_y, donor_x = np.indices((h, w), dtype=np.int32)
    rng = np.random.default_rng(1889)
    while not known.all():
        coverage = nd.uniform_filter(known.astype(np.float32), size=side, mode="nearest")
        y, x = np.unravel_index(np.argmax(np.where(known, -1, coverage)), known.shape)
        nearby = (abs(all_y - y) <= 5 * radius) & (abs(all_x - x) <= 20 * radius)
        candidates = np.flatnonzero(nearby)
        if not len(candidates):
            candidates = np.arange(len(all_y))
        sample = rng.choice(candidates, min(len(candidates), 230), replace=False)
        ry, rx = all_y[sample], all_x[sample]
        top, left = max(0, y - radius), max(0, x - radius)
        sl = np.s_[top:min(h, y + radius + 1), left:min(w, x + radius + 1)]
        ky, kx = np.where(known[sl][::2, ::2])
        ky, kx = top + 2 * ky, left + 2 * kx
        cost = 0.008 * (ry - y)**2 + 0.0008 * (rx - x)**2
        if len(ky):
            colors = source[radius + ry[:, None] + ky - y, radius + rx[:, None] + kx - x]
            cost += ((colors.astype(np.float32) - clean[ky, kx])**2).mean(axis=(1, 2))
        best = np.argmin(cost)
        dy, dx = np.indices(known[sl].shape)
        patch = source[radius + ry[best] + top + dy - y, radius + rx[best] + left + dx - x]
        # Feather previously synthesized overlap toward the new patch at the advancing front.
        distance = nd.distance_transform_edt(known[sl])
        weight = np.clip(1 - distance / max(1, radius / 2), 0, 1) * area[sl]
        clean[sl] = np.rint(clean[sl] * (1 - weight[..., None]) + patch * weight[..., None])
        if seams == "poisson":
            new = ~known[sl]
            donor_y[sl][new] = np.clip(ry[best] + top + dy[new] - y, 0, h - 1)
            donor_x[sl][new] = np.clip(rx[best] + left + dx[new] - x, 0, w - 1)
        known[sl] = True
    if seams == "poisson":
        blend_gradients(rgb, area, clean, donor_y, donor_x)
    return clean


def blend_gradients(rgb, area, clean, donor_y, donor_x):
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import splu

    h, w = area.shape
    y, x = np.where(area)
    idx = np.arange(len(x))
    ids = np.full((h, w), -1, dtype=np.int32)
    ids[y, x] = idx
    # The screen term anchors mean patch colour even for broad occlusions.
    screen = 0.014
    rhs = clean[y, x].astype(float) * screen
    rows, cols, values = [idx], [idx], [np.full(len(x), 4 + screen)]
    sy, sx = donor_y[y, x], donor_x[y, x]
    src = rgb.astype(np.float32)
    for dy, dx in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
        ny, nx = np.clip(y + dy, 0, h - 1), np.clip(x + dx, 0, w - 1)
        ty, tx = donor_y[ny, nx], donor_x[ny, nx]
        fy, fx = np.clip(sy + dy, 0, h - 1), np.clip(sx + dx, 0, w - 1)
        by, bx = np.clip(ty - dy, 0, h - 1), np.clip(tx - dx, 0, w - 1)
        # A donor gradient can reach beyond its patch into the removed foreground.
        forward_known, backward_known = ~area[fy, fx], ~area[by, bx]
        gradient = (src[sy, sx] - src[fy, fx]) * forward_known[:, None]
        gradient += (src[by, bx] - src[ty, tx]) * backward_known[:, None]
        samples = forward_known.astype(np.int8) + backward_known
        rhs += gradient * (((y != ny) | (x != nx)) / np.maximum(samples, 1))[:, None]
        inside = area[ny, nx]
        rhs[~inside] += src[ny[~inside], nx[~inside]]
        rows.append(idx[inside])
        cols.append(ids[ny[inside], nx[inside]])
        values.append(-np.ones(inside.sum()))
    matrix = coo_matrix((np.concatenate(values), (np.concatenate(rows), np.concatenate(cols))),
                        shape=(len(x), len(x))).tocsc()
    result = splu(matrix).solve(rhs)
    clean[y, x] = np.rint(np.clip(result, 0, 255))


if __name__ == "__main__":
    main()

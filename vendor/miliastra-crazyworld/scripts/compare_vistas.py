"""Check two named Blender views and make a before/after diagnostic sheet (Pillow)."""

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from output_paths import validate_outputs


def read_view(directory, name, output=None):
    manifest = json.loads((directory / "render_manifest.json").read_text(encoding="utf-8"))
    if manifest["version"] != 1:
        raise ValueError(f"{directory}: unsupported render manifest version")
    if output is not None:
        sources = [directory / "render_manifest.json", *(directory / v["file"] for v in manifest["views"])]
        try:
            validate_outputs(sources, [(output, (".jpg", ".jpeg", ".png", ".webp"))])
        except ValueError as exc:
            raise ValueError(f"Invalid comparison output for source renders. {exc}") from exc
    matches = [v for v in manifest["views"] if v["kind"] == "vista" and v["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"{directory}: expected one named vista {name!r}, found {len(matches)}")
    view = matches[0]
    path = directory / view["file"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != view["sha256"]:
        raise ValueError(f"{path}: image no longer matches this render")
    settings = manifest["settings"]
    with Image.open(path) as image:
        if list(image.size) != settings["resolution"]:
            raise ValueError(f"{path}: image dimensions disagree with manifest")
        return settings, view, image.convert("RGB")


def compare(before, after, name, out, crop=None, lighting_study=False):
    left, first, a = read_view(before, name, out)
    right, last, b = read_view(after, name, out)
    changed = [k for k in ("location", "target", "lens", "cutaway", "hide_backdrop", "scale_mannequin")
               if first[k] != last[k]]
    light_keys = {"lighting", "lights", "background"} if lighting_study else set()
    changed.extend(k for k in sorted((left.keys() | right.keys()) - light_keys) if left.get(k) != right.get(k))
    if changed:
        raise ValueError("Unmatched render conditions: " + ", ".join(changed))

    width, height = a.size
    if crop:
        x, y, w, h = crop
        if not (0 <= x < x+w <= width and 0 <= y < y+h <= height):
            raise ValueError("--crop X Y WIDTH HEIGHT must fit inside the rendered image")
    tile = min(540, width)
    thumb = max(1, round(tile * height / width))
    gap, top = 12, 38
    detail = min(240, max(1, round(tile * h / w))) if crop else 0
    page = Image.new("RGB", (2 * tile + 3 * gap, top + 2 * (thumb + gap) + (detail + gap if crop else 0)), "#f4f3ee")
    draw = ImageDraw.Draw(page)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    for i, (image, label) in enumerate(((a, "A   /   Before"), (b, "B   /   After"))):
        u = gap + i * (tile + gap)
        draw.text((u, 10), label, fill="#20362f", font=font)
        color = image.resize((tile, thumb), Image.Resampling.LANCZOS)
        page.paste(color, (u, top))
        page.paste(color.convert("L"), (u, top + thumb + gap))
        if crop:
            patch = image.crop((x, y, x+w, y+h))
            patch.thumbnail((tile, detail), Image.Resampling.LANCZOS)
            page.paste(patch, (u + (tile - patch.width)//2, top + 2*(thumb + gap)))
    out.parent.mkdir(parents=True, exist_ok=True)
    page.save(out, quality=92)
    return {"vista": name, "sheet": str(out), "lighting_study": lighting_study,
            "identical_files": first["sha256"] == last["sha256"], "visual_review": "pending"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Baseline render directory")
    parser.add_argument("after", type=Path, help="Final render directory")
    parser.add_argument("--vista", required=True, help="Original vista name, without vista_ or .png")
    parser.add_argument("--out", type=Path, required=True, help="Comparison sheet (.png, .jpg or .webp)")
    parser.add_argument("--crop", type=int, nargs=4, metavar=("X", "Y", "WIDTH", "HEIGHT"),
                        help="Optional detail from both images in pixels from the upper left")
    parser.add_argument("--lighting-study", action="store_true", help="Allow lights and background to differ")
    args = parser.parse_args()
    try:
        result = compare(args.before, args.after, args.vista, args.out, args.crop, args.lighting_study)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))

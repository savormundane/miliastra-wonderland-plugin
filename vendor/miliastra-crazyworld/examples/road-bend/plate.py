"""Compose the before/after teaching plate from the preview renders (requires Pillow)."""

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def font(size):
    for name in ("segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def make_plate(scenes, output):
    page = Image.new("RGB", (1196, 820), "#f1eee5")
    draw = ImageDraw.Draw(page)
    ink = "#26352e"
    draw.text((24, 15), "Mossbank Bend", font=font(35), fill=ink)
    draw.text((1172, 36), "STRAIGHT-TO-CURVE JOIN   /   4.00 m CENTERED TARGET", font=font(16), fill=ink, anchor="rm")
    for i, (stage, label, caption) in enumerate([
        ("first", "First fit", "Inboard rail and planting pinch the join."),
        ("revised", "Revised fit", "Shoulders support the rail. A lantern marks the bend."),
    ]):
        scene = scenes / stage
        measured = json.loads((scene / "measure.json").read_text(encoding="utf-8"))
        width = measured["minimum_centered_width_m"]
        x = 24 + i * 584
        draw.text((x, 64), label, font=font(23), fill=ink)
        draw.text((x + 564, 81), f"{width:.2f} m centered clear width", font=font(19), fill=ink, anchor="rm")
        for view, tag, y in [("route_01_approach", "APPROACH", 100), ("bend_plan", "PLAN", 436)]:
            with Image.open(scene / "renders" / f"vista_{view}.png") as image:
                page.paste(image.convert("RGB").resize((564, 317), Image.Resampling.LANCZOS), (x, y))
            draw.rectangle((x + 12, y + 12, x + (112 if tag == "APPROACH" else 70), y + 39), fill=ink)
            draw.text((x + 21, y + 17), tag, font=font(13), fill="#f1eee5")
        draw.text((x, 767), caption, font=font(18), fill=ink)
    draw.text((24, 796), "Widths sampled from the dressed Blender display meshes.", font=font(14), fill=ink)
    output.parent.mkdir(parents=True, exist_ok=True)
    page.save(output, quality=90, optimize=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenes", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    make_plate(args.scenes, args.output)

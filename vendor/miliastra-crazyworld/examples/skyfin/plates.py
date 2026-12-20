"""Lay out the teaching plates from build.py's renders (Python and Pillow)."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


PAPER = "#f2f4ee"
STUDIO = "#21363f"
INK = "#18343d"
ACCENT = "#ffcb8b"


def typeface(size):
    for path in ("segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def composite(render, width):
    with Image.open(render) as source:
        image = source.convert("RGBA")
    image.thumbnail((width, round(width * image.height / image.width)), Image.Resampling.LANCZOS)
    panel = Image.new("RGB", image.size, STUDIO)
    panel.paste(image, mask=image.getchannel("A"))
    return panel


def stages(renders, output):
    panels = [("blockout", "Masses"), ("before", "First fit"), ("after", "Revised fit")]
    page = Image.new("RGB", (1184, 384), PAPER)
    draw = ImageDraw.Draw(page)
    for index, (name, caption) in enumerate(panels):
        left = 16 + index * 390
        page.paste(composite(renders / f"{name}.png", 372), (left, 16))
        draw.text((left + 4, 319), caption, font=typeface(24), fill=INK)
    page.save(output / "stages.jpg", quality=91, optimize=True)


def exploded(renders, output):
    with Image.open(renders / "exploded.png") as source:
        native_width = source.width
    panel = composite(renders / "exploded.png", 850)
    page = Image.new("RGB", (1080, panel.height), STUDIO)
    page.paste(panel)
    draw = ImageDraw.Draw(page)
    labels = [
        ("-1:rotor", "Impeller"), ("-1:duct", "Duct casing"), ("-1:wing", "Short wing"),
        ("0:cabin", "Canopy"), ("0:hull", "Keel and shell"), ("0:drive", "Drive unit"),
        ("1:tail", "Tail fin"),
    ]
    points = json.loads((renders / "exploded-anchors.json").read_text())
    scale = panel.width / native_width
    for index, (key, caption) in enumerate(labels, start=1):
        x, y = (round(n * scale) for n in points[key])
        # Offset the canopy badge so the neighboring keel badge stays legible.
        dx, dy = (-24, -16) if key == "0:cabin" else (14, -18)
        draw.line((x, y, x + dx, y + dy), fill=ACCENT, width=2)
        for cx, cy in ((x + dx, y + dy), (835, 124 + 56 * index)):
            draw.ellipse((cx-12, cy-12, cx+12, cy+12), fill=ACCENT)
            draw.text((cx, cy), str(index), anchor="mm", font=typeface(16), fill=INK)
        draw.text((860, 124 + 56 * index), caption, anchor="lm", font=typeface(18), fill=PAPER)
    page.save(output / "exploded.jpg", quality=92, optimize=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renders", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    stages(args.renders, args.output)
    exploded(args.renders, args.output)

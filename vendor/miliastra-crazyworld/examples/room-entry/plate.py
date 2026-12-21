"""Compose the cutaway and two uncut route views from render_preview.py output."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("renders", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    paper = Image.new("RGB", (1050, 546), "#eae7df")
    draw = ImageDraw.Draw(paper)
    try:
        font = ImageFont.truetype("segoeui.ttf", 19)
    except OSError:
        font = ImageFont.load_default(size=19)
    for filename, caption, position, size in [
        ("01_overview_34", "Cutaway · upper deck and lower bay", (14, 14), (617, 476)),
        ("vista_route_01_approach", "Approach · opening and landing", (645, 14), (391, 221)),
        ("vista_route_03_relay", "Inside · relay and gallery edge", (645, 281), (391, 221)),
    ]:
        with Image.open(args.renders / (filename + ".png")) as source:
            frame = ImageOps.fit(source.convert("RGB"), size, Image.Resampling.LANCZOS,
                                 centering=(0.5, 0.49))
        paper.paste(ImageEnhance.Brightness(frame).enhance(1.14), position)
        draw.text((position[0], position[1] + size[1] + 6), caption, fill="#24343a", font=font)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    paper.save(args.output, quality=90, optimize=True)


if __name__ == "__main__":
    main()

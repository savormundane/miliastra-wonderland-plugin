"""How official models look in previews: an outline turned about the upright axis, with colours.

The plugin has no meshes of the official models, so previews used to draw every tree as a
green ball and every rock as a grey one. genshin-miliastra-mcp (8itlab, MIT) photographed
2,398 of them in the editor, one thumbnail each. From each thumbnail this module measures,
in eight bands from the ground up, how wide the object is and its average colour. A preview
stacks eight rings of those widths and colours inside the model's real size, so a cherry
tree reads as a pink crown on a brown trunk and a rock as a brown lump. It is a rough shape,
not the model. Only the measured numbers ship with the plugin (scene-model-looks.json);
the thumbnails stay upstream, and miHoYo keeps the rights to the game's art.

Rebuild after a catalogue update, from a checkout of the upstream repository:
    python model_looks.py PATH/TO/genshin-miliastra-mcp/src/scene/thumbs
"""
import json
import sys
from functools import lru_cache
from pathlib import Path

LOOKS = Path(__file__).with_name('scene-model-looks.json')
BANDS = 8
SOURCE = ('https://github.com/8itlab/genshin-miliastra-mcp/tree/'
          '70470757d6fcb319c5afec13b178c87f2d8d54b3/src/scene/thumbs')
# Models whose origin is their middle rather than their foot (from the same upstream's
# thumbs_shoot.py); every other model stands on its origin.
CENTRED = {20001224, 20001034, 20001237, 20001238, 20001239, 20001869, 20001870, 20001872, 20001874,
           20001875, 20001876, 20001877, 20001878, 20001879, 20001082, 20001096, 20001097, 20001100,
           20002146, 20002121, 10005014}


def _foreground(a, np):
    border = np.concatenate([a[:6].reshape(-1, 3), a[-6:].reshape(-1, 3),
                             a[:, :6].reshape(-1, 3), a[:, -6:].reshape(-1, 3)])
    grass = np.median(border, axis=0)
    ratio = a / np.maximum(grass, 1)
    # Shadows on grass keep their hue: red falls fastest, then green, then blue.
    k = (1 - ratio[..., 1]) / 0.38
    shadow = ((k > -0.1) & (k < 1.3) & (np.abs(ratio[..., 0] - (1 - 0.55 * k)) < 0.12)
              & (np.abs(ratio[..., 2] - (1 - 0.22 * k)) < 0.12))
    return (np.abs(a - grass).max(axis=2) > 38) & ~shadow


def measure(path):
    """Eight [width, 'rrggbb'] bands from the foot up, or None when the object can't be told from the grass.

    The thumbnails look down at 45 degrees. A ring of radius r at height y then shows as an ellipse
    centred sqrt(2) times lower than y and r/sqrt(2) tall, so on rows scaled by sqrt(2) the picture's
    half width is the widest of sqrt(r^2 - (row - y)^2) over all rings. The widest rings that fit
    under it are r(y) = min over rows of sqrt(half^2 + (row - y)^2): a crown seen from above no longer
    hides the trunk under it.
    """
    import numpy as np
    from PIL import Image

    a = np.asarray(Image.open(path).convert('RGB')).astype(np.float32)
    fg = _foreground(a, np)
    if fg.mean() < 0.015:
        return None
    counts = fg.sum(axis=1)
    rows = np.nonzero(counts >= 2)[0]
    cols = np.nonzero(fg.sum(axis=0) >= 2)[0]
    top, bottom = rows[0], rows[-1]
    half_box = max((cols[-1] - cols[0] + 1) / 2, 1)
    centre = (cols[-1] + cols[0]) / 2
    up = np.arange(bottom, top - 1, -1)                    # picture rows from the foot up
    level = np.sqrt(2) * np.arange(len(up))              # each row's height on the object
    spans = np.array([np.ptp(np.nonzero(fg[r])[0]) + 1 if counts[r] else 0 for r in up], dtype=np.float32)
    # Half width of each row: between its full span and its filled share, so a leafy crown keeps
    # most of its size while a few thin stalks stay thin.
    half = np.sqrt(spans * counts[up]) / 2
    radius = np.sqrt(half[None, :] ** 2 + (level[None, :] - level[:, None]) ** 2).min(axis=1)
    alive = np.nonzero(radius > 0.05 * radius.max())[0]
    height = level[alive[-1]] if len(alive) else level[-1]
    xs = np.arange(a.shape[1])
    out, last = [], None
    for i in range(BANDS):
        lo, hi = height * i / BANDS, height * (i + 1) / BANDS
        pick = (level >= lo) & (level <= max(hi, lo + 1e-6))
        w = float(radius[pick].mean()) / half_box if pick.any() else 0.0
        # The band's colour: the brighter half of its own rows near the axis, since the preview
        # shades the shape itself.
        pixels = []
        for k in np.nonzero(pick)[0]:
            row = up[k]
            near = fg[row] & (np.abs(xs - centre) <= max(radius[k], 2))
            pixels.append(a[row][near])
        pixels = np.concatenate(pixels) if pixels else np.zeros((0, 3))
        if len(pixels):
            light = pixels.sum(axis=1)
            rgb = pixels[light >= np.median(light)].mean(axis=0)
            last = rgb
        else:
            rgb = last
        out.append([round(min(max(w, 0.04), 1.0), 2), rgb])
    first = next((rgb for _, rgb in out if rgb is not None), np.array([128, 128, 128]))
    return [[w, '%02x%02x%02x' % tuple(int(min(255, round(c))) for c in (rgb if rgb is not None else first))]
            for w, rgb in out]


def build(thumbs):
    thumbs = Path(thumbs)
    looks = {}
    for path in sorted(thumbs.glob('*.jpg')):
        if path.stem.isdigit():
            look = measure(path)
            if look:
                looks[path.stem] = look
    return {'schema': 1, 'source': SOURCE, 'bands': BANDS, 'looks': looks}


@lru_cache(maxsize=1)
def looks():
    """Template id -> bands, for the models that have a measured look."""
    if not LOOKS.exists():
        return {}
    return {int(k): v for k, v in json.loads(LOOKS.read_text(encoding='utf-8'))['looks'].items()}


if __name__ == '__main__':
    data = build(sys.argv[1])
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    LOOKS.write_text(text.replace('],"', '],\n"'), encoding='utf-8')
    print(f"{len(data['looks'])} looks -> {LOOKS}")

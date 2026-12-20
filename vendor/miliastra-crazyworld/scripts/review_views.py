"""Prepare one local thumbnail sheet. Only an explicit note acknowledges visual inspection."""

import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps
from output_paths import validate_outputs


def digest(data):
    return hashlib.sha256(data).hexdigest()


def inputs(paths):
    for path in paths:
        if path.is_dir():
            manifest = json.loads((path / "render_manifest.json").read_bytes())
            for view in manifest["views"]:
                yield path / view["file"], view["sha256"]
        else:
            yield path, None


def make_sheet(files, output):
    columns = min(2, len(files))
    rows = (len(files) + columns - 1) // columns
    page = Image.new("RGB", (384 * columns, 240 * rows), "#eaeae6")
    draw = ImageDraw.Draw(page)
    for index, path in enumerate(files):
        x, y = index % columns * 384, index // columns * 240
        with Image.open(path) as source:
            tile = ImageOps.exif_transpose(source)
            tile.thumbnail((376, 212), Image.Resampling.LANCZOS)
            tile = tile.convert("RGBA")
        page.paste(tile, (x + (384 - tile.width) // 2, y + 22 + (212 - tile.height) // 2), tile)
        draw.text((x + 8, y + 4), f"{index + 1:02}", fill="#172e2e")
    page.save(output, quality=82, optimize=True)


def review(paths, out, record=None, note=None):
    ledger = out / "review_notes.json"
    notes = json.loads(ledger.read_bytes()) if ledger.exists() else []
    seen = {key for item in notes for key in item["hashes"]}
    files = {}
    sources = [path / "render_manifest.json" for path in paths if path.is_dir()]
    total = 0
    for path, expected in inputs(paths):
        sources.append(path)
        key = digest(path.read_bytes())
        if expected is not None and key != expected:
            raise ValueError(f"{path} no longer matches render_manifest.json")
        files.setdefault(key, path)
        total += 1
    if not files:
        raise ValueError("No images in the selected inputs")
    pending = [key for key in files if key not in seen]
    batch = pending[:8]
    result = {"images": total, "unique": len(files), "pending": len(pending), "notes": str(ledger)}
    if not batch and not record:
        return result

    token = digest("".join(batch).encode())[:16]
    sheet = out / f"review-{token}.jpg"
    validate_outputs(sources, [(ledger, (".json",)), (sheet, (".jpg",))])
    if record:
        if record != token or not batch or not sheet.is_file():
            raise ValueError("No matching pending sheet. Recheck the inputs and the sheet ID.")
        notes.append({"id": token, "files": [str(files[k]) for k in batch], "hashes": batch, "note": note})
        ledger.write_text(json.dumps(notes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result.update(recorded=token, pending=len(pending) - len(batch))
        return result

    out.mkdir(parents=True, exist_ok=True)
    if not sheet.exists():
        make_sheet([files[k] for k in batch], sheet)
    result.update(id=token, sheet=str(sheet), files_in_order=[files[k].name for k in batch],
                  local_sheet_bytes=sheet.stat().st_size)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path, help="Render directories with manifests, or individual local images")
    parser.add_argument("--out", type=Path, required=True, help="Project-specific review directory")
    parser.add_argument("--record", help="ID of the sheet just inspected, with the same sources")
    parser.add_argument("--note", help="Visible observations and unresolved details in sheet order")
    args = parser.parse_args()
    if (args.record is None) != (args.note is None) or (args.note is not None and not args.note.strip()):
        parser.error("--record and a nonempty --note must be given together")
    try:
        result = review(args.sources, args.out, args.record, args.note)
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))

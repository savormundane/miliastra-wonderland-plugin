"""Validate declared landmark evidence, camera continuity and measured 2D residuals."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from PIL import Image, ImageOps

from compare_vistas import read_view


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def text(value):
    return isinstance(value, str) and value.strip()


def unit(v):
    return type(v) in (int, float) and 0 <= v <= 1


def point(row, stage):
    xy = row[stage]
    require(isinstance(xy, list) and len(xy) == 2 and all(map(unit, xy)),
            f"Expected normalized [x,y] for {stage}")
    return tuple(xy)


def check(path, stage):
    spec = json.loads(path.read_bytes())
    root = path.parent
    stages = ("blockout", "final") if stage == "final" else ("blockout",)
    require(text(spec["target"]), "Name the target and version")
    require(spec["scope"] in ("site", "building"), "Expected scope site or building")
    pending = spec["pending"]
    require(isinstance(pending, list) and all(map(text, pending)), "pending must list unresolved issues")
    views = spec["views"]
    require(isinstance(views, dict) and "ref_match" in views, "Missing ref_match")
    results, errors, originals, renders = {}, list(pending), {}, set()
    for name, view in views.items():
        require(text(name) and text(view["source"]), f"{name}: identify the original source")
        original = root / view["image"]
        digest = hashlib.sha256(original.read_bytes()).hexdigest()
        require(digest == view["sha256"], f"{name}: changed reference image")
        with Image.open(original) as image:
            w, h = ImageOps.exif_transpose(image).size
        role = view["role"]
        require(role in ("plan", "height", "detail"), f"{name}: unknown role")
        originals.setdefault(role, set()).add(digest)
        tol = view["tolerance"]
        require(unit(tol) and tol > 0, f"{name}: invalid tolerance")
        points = view["points"]
        require(isinstance(points, dict) and len(points) >= 3 and all(map(text, points)),
                f"{name}: need three named, distributed controls")
        ref = [point(row, "reference") for row in points.values()]
        require(len(set(ref)) == len(ref), f"{name}: duplicate reference points")
        (x, y), (a, b) = ref[:2]
        require(any(abs((a-x)*(v-y) - (b-y)*(u-x)) > 1e-6 for u, v in ref[2:]),
                f"{name}: collinear reference points")
        results[name] = {}
        camera = None
        for current in stages:
            record = view[current]
            require(text(record["review"]), f"{name}/{current}: missing review")
            settings, shot, image = read_view(root / spec[current], name)
            image.close()
            require(shot["sha256"] == record["sha256"], f"{name}/{current}: review hash mismatch")
            renders.add(shot["sha256"])
            width, height = settings["resolution"]
            require(abs(w * height - h * width) <= max(w, width), f"{name}: crop aspect mismatch")
            signature = [shot[k] for k in ("location", "target", "lens", "cutaway",
                                          "hide_backdrop", "scale_mannequin")]
            require(camera is None or signature == camera, f"{name}: changed camera or visibility")
            camera = signature
            delta = {label: math.dist(point(row, current), point(row, "reference"))
                     for label, row in points.items()}
            results[name][current] = {k: round(v, 6) for k, v in delta.items()}
            for label, distance in delta.items():
                if distance > tol + 1e-9:
                    errors.append(f"{name}/{current}/{label}: {distance:.5f} > {tol}")
        if stage == "final":
            require(view["blockout"]["sha256"] != view["final"]["sha256"],
                    f"{name}: reused blockout as final")
    require(renders.isdisjoint(set.union(*originals.values())), "Render reused as original")
    if spec["scope"] == "site":
        require("plan" in originals and "height" in originals and
                len(originals["plan"] | originals["height"]) >= 2,
                "A site needs independent layout and height views")
    return {"stage": stage, "evidence_complete": not errors, "errors": errors, "residuals": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--stage", choices=("blockout", "final"), default="final")
    args = parser.parse_args()
    try:
        report = check(args.evidence, args.stage)
    except (OSError, TypeError, KeyError, ValueError, AttributeError, SyntaxError) as exc:
        print(json.dumps({"evidence_complete": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["evidence_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

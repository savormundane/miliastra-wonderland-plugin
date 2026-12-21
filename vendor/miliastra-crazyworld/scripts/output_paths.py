"""Validate scene tool destinations before writing or clearing any files."""
from pathlib import Path


def scene_inputs(blend, request=None, *extra):
    """Protect the request's companion files even when a check does not read them."""
    paths = [blend, *extra]
    if request:
        paths.extend([request, f"{request}.vistas.json", f"{request}.expected_float.json"])
    return paths


def validate_art_outputs(inputs, out, name, report):
    """Art builders also write a report next to the generated scene and its companions."""
    destinations = scene_inputs(out / f"{name}.blend", out / f"{name}.request",
                                out / f"{name}.gia", out / f"{name}.{report}.json")
    validate_outputs(inputs, [(p, (Path(p).suffix,)) for p in destinations])


def validate_outputs(inputs, outputs):
    """Check (path, allowed extensions) pairs against sources and earlier outputs."""
    reserved = [Path(p).resolve() for p in inputs if p is not None]
    for value, extensions in outputs:
        if value is None:
            continue
        path = Path(value)
        target = path.resolve()
        if path.suffix.lower() not in extensions or target.suffix.lower() not in extensions:
            raise ValueError(f"Expected output ending in {', '.join(extensions)}: {path}")
        if target.exists() and not target.is_file():
            raise ValueError(f"Expected a file output: {path}")
        for other in reserved:
            if target == other or (target.exists() and other.exists() and target.samefile(other)):
                raise ValueError(f"Output conflicts with an input or another output: {path} and {other}")
        reserved.append(target)

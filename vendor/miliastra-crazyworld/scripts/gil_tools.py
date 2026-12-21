"""Compose offline GIL changes in a private directory, then verify a new copy."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import edit_gil
from output_paths import validate_outputs


def digest(data):
    return hashlib.sha256(data).hexdigest()


def mcp(request, cwd=None):
    if not os.environ.get("MILIASTRA_MCP"):
        raise ValueError("Set MILIASTRA_MCP to the local genshin-miliastra-mcp checkout")
    result = subprocess.run(
        ["node", Path(__file__).resolve().with_name("gil_mcp.mjs")],
        input=json.dumps(request).encode(), cwd=cwd, capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError(result.stderr.decode("utf-8", "replace").strip())
    return json.loads(result.stdout)


def native(step, source, output, base):
    mode = step.get("mode")
    if mode not in ("gil-delete", "gil-move", "gil-scene", "gil-place", "gil-prefab", "gil-reuse"):
        raise ValueError("Unknown native mode")
    argv = ["--mode", mode, "--source", str(source), "--out", str(output)]
    for key, value in step.items():
        if key in ("tool", "mode"):
            continue
        flag = "--" + key.replace("_", "-")
        if key in ("name", "name_prefix", "request", "gia") and isinstance(value, str) and value:
            argv.append(flag + "=" + (str(base / value) if key in ("request", "gia") else value))
        elif key == "prefab_id" and type(value) is int:
            argv.extend([flag, str(value)])
        elif key == "entity_id" and isinstance(value, list) and value and all(type(i) is int for i in value):
            for uid in value:
                argv.extend([flag, str(uid)])
        elif key in ("at", "bounds") and isinstance(value, list) and value:
            for row in (value if key == "at" else [value]):
                if not isinstance(row, list) or not all(type(i) in (int, float) for i in row):
                    raise ValueError(f"Invalid {key}")
                argv.extend([flag, *map(str, row)])
        else:
            raise ValueError(f"Unsupported native argument or invalid value: {key}")
    try:
        args = edit_gil.parse_args(argv)
    except SystemExit as exc:
        raise ValueError(f"Invalid arguments for {mode}") from exc
    return edit_gil.run(args)


def execute(step, source, output, base):
    if not isinstance(step, dict) or not isinstance(step.get("tool"), str):
        raise ValueError("Each step needs a tool name")
    tool = step["tool"]
    if tool == "native":
        return native(step, source, output, base)
    if tool == "opengil":
        from gil_opengil import execute as opengil
        return opengil(step, source, output)
    if not tool.startswith("scene_") or step.keys() - {"tool", "args"} or not isinstance(step.get("args", {}), dict):
        raise ValueError("Expected an offline scene tool and an args object")
    return mcp(dict(tool=tool, args=step.get("args", {}), source=str(source), output=str(output)), output.parent)


def run(args):
    source, plan = Path(args.source), Path(args.plan)
    target = Path(args.out or args.verify) if args.out or args.verify else None
    if source.suffix.lower() != ".gil" or sum(map(bool, (args.dry_run, args.out, args.verify))) != 1:
        raise ValueError("Specify a .gil source and exactly one of dry-run, out or verify")
    validate_outputs([source, plan], [(target, (".gil",))])
    if args.out and target.exists():
        raise FileExistsError(f"Output already exists: {target}")
    raw, spec = source.read_bytes(), plan.read_bytes()
    doc = json.loads(spec)
    if not isinstance(doc, dict) or set(doc) != {"steps"} or not isinstance(doc["steps"], list) or not doc["steps"]:
        raise ValueError("Expected a nonempty steps array")
    before, version = edit_gil.read_level(raw)
    def sections(fields):
        groups = {}
        for field in fields:
            groups.setdefault(field.number, []).append(field.raw)
        return groups

    results, operations = [], []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        current = root / "source.gil"
        current.write_bytes(raw)
        for index, step in enumerate(doc["steps"], 1):
            output = root / str(index) / "result.gil"
            output.parent.mkdir()
            try:
                result = execute(step, current, output, plan.resolve().parent)
                candidate = output.read_bytes()
                after, new_version = edit_gil.read_level(candidate)
                if version != new_version:
                    raise ValueError("Editor version changed")
            except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
                raise ValueError(f"Step {index}: {exc}") from exc
            operations.append(step.get("mode") or step.get("command") or step["tool"])
            results.append(result)
            current = output
    if source.read_bytes() != raw or plan.read_bytes() != spec:
        raise ValueError("Source or plan changed during processing")
    old, new = sections(before), sections(after)
    changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    report = dict(mode="gil-batch", editor_version=version, source_sha256=digest(raw),
                  changed_sections=changed,
                  plan_sha256=digest(spec), output_sha256=digest(candidate), operations=operations,
                  results=results, before=edit_gil.inventory(before)[1], after=edit_gil.inventory(after)[1],
                  dry_run=args.dry_run, in_game="not_tested", verified=True)
    if args.out:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(candidate)
    if target and target.read_bytes() != candidate:
        raise ValueError("File differs from the replayed plan")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--plan", type=Path)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--dry-run", action="store_true")
    operation.add_argument("--out", type=Path)
    operation.add_argument("--verify", type=Path)
    operation.add_argument("--describe", nargs="?", const="")
    args = parser.parse_args()
    try:
        if args.describe is not None:
            report = mcp({"tool": args.describe})
        elif args.source and args.plan:
            report = run(args)
        else:
            parser.error("Supply --source and --plan")
        print(json.dumps(report, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

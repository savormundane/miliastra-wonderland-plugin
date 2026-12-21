"""Explicit, offline openGil mutations for gil_tools' private working copies."""

import json
import math
import os
from pathlib import Path
import re
import subprocess


XYZ = "pos-x pos-y pos-z rot-x rot-y rot-z scale-x scale-y scale-z"
UI = "controller-entry-id primitive-index "
# Required and optional value-taking switches. File arguments belong to the runner.
COMMANDS = {
    "rename-prefab": ("prefab-id name", ""),
    "delete-prefab": ("prefab-id", ""),
    "clone-prefab": ("source-prefab-id new-name", "tab tab-id"),
    "copy-prefab-to-tab": ("source-prefab-id", "tab tab-id name"),
    "prefab-tab create": ("name", "tab-id"),
    "prefab-tab move-prefab": ("prefab-id", "name tab-id"),
    "set-model": ("prefab-id asset-id", ""),
    "set-empty-model": ("prefab-id", ""),
    "create-prefab": ("asset-id", "prefab-id name " + XYZ),
    "create-scene-object": ("asset-id", "object-id " + XYZ),
    "create-scene-prefab-instance": ("prefab-id asset-id", "object-id " + XYZ),
    "create-prefab-preview": ("prefab-id", "object-id"),
    "set-scene-transform": ("object-id", XYZ),
    "set-preview-transform": ("object-id", XYZ),
    "set-scene-object-color": ("object-id color", ""),
    "decoration add": ("prefab-id asset-id name", "color " + XYZ),
    "decoration set-asset": ("decoration-id asset-id", ""),
    "decoration set-color": ("decoration-id color", ""),
    "attachment add": ("prefab-id name display-name", "object-id pos-x pos-y rot-x rot-y"),
    "attachment from-decoration": ("prefab-id", "object-id"),
    "custom-vars add": ("prefab-id name type", ""),
    "custom-vars remove": ("prefab-id name", ""),
    "custom-vars copy-all": ("from-prefab-id to-prefab-id", ""),
    "custom-vars sync-tab": ("source-prefab-id", "tab tab-id"),
    "ui set-type": (UI + "type-id", ""),
    "ui set-color": (UI + "color", ""),
    "ui set-name": (UI + "name", ""),
    "ui set-layer": (UI + "layer", ""),
    "ui set-transform": (UI, "pos-x pos-y width height scale-x scale-y scale-z rot-z"),
    "ui delete": ("controller-entry-id primitive-indexes", ""),
    "attach-nodegraph": ("prefab-id nodegraph-id", ""),
}


def arguments(step):
    cmd, args = step.get("command"), step.get("args")
    if (set(step) != {"tool", "command", "args"} or step["tool"] != "opengil"
            or not isinstance(cmd, str) or cmd not in COMMANDS):
        raise ValueError("Unsupported openGil step or command")
    if not isinstance(args, list) or len(args) % 2 or not all(isinstance(a, str) for a in args):
        raise ValueError("Expected openGil arguments as string pairs")
    required, optional = COMMANDS[cmd]
    allowed = (required + " " + optional).split()
    opts = {}
    for flag, val in zip(args[::2], args[1::2]):
        key = flag.removeprefix("--")
        if not flag.startswith("--") or key not in allowed or key in opts:
            raise ValueError(f"Unsupported or duplicate openGil option {flag}")
        if not val.strip() or val.startswith("--") or "\0" in val:
            raise ValueError(f"Invalid value for {flag}")
        if key.endswith("-id") or key in ("layer", "primitive-index", "primitive-indexes"):
            parts = val.split(",") if key == "primitive-indexes" else [val]
            if any(not re.fullmatch("[0-9]{1,10}", p) or int(p) > 0xffffffff for p in parts):
                raise ValueError(f"Invalid unsigned integer for {flag}")
        elif key in XYZ.split() or key in ("width", "height"):
            if not math.isfinite(float(val)) or abs(float(val)) > 3.4028234e38:
                raise ValueError(f"Invalid float for {flag}")
            val = str(float(val))
        elif key == "color" and (not re.fullmatch("-?[0-9]+", val)
                                or not -(2**31) <= int(val) < 2**32):
            raise ValueError("Expected a signed or unsigned 32-bit color")
        opts[key] = val
    missing = set(required.split()) - opts.keys()
    if missing:
        raise ValueError(f"Missing openGil options: {sorted(missing)}")
    if "tab-id" in allowed and cmd != "prefab-tab create":
        if ("tab-id" in opts) == (("tab" if "tab" in allowed else "name") in opts):
            raise ValueError("Specify a single destination tab by ID or name")
    if cmd.endswith("-transform") and not set(opts).intersection(optional.split()):
        raise ValueError("Specify at least one transform component")
    return cmd, opts


def execute(step, source, output):
    cmd, opts = arguments(step)
    exe = Path(os.environ.get("MILIASTRA_OPENGIL", ""))
    if not exe.is_file() or exe.suffix.lower() in (".bat", ".cmd"):
        raise ValueError("Set MILIASTRA_OPENGIL to the local openGil executable")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)

    def run(command, path, *extra):
        proc = subprocess.run([exe.resolve(), *command.split(), "--input", path, *extra],
                              capture_output=True, timeout=120)
        if proc.returncode:
            raise ValueError((proc.stderr or proc.stdout).decode("utf-8", "replace")[:1500])
        data = json.loads(proc.stdout.decode("utf-8"))
        if data["ok"] is not True:
            raise ValueError(str(data["errors"]))
        return data

    def items(space):
        return run("list-" + space, source)["result"]["items"]

    if cmd in ("delete-prefab", "create-scene-prefab-instance", "create-prefab-preview"):
        uid = int(opts["prefab-id"])
        matches = [p for p in items("prefabs") if p["prefabId"] == uid]
        if len(matches) != 1:
            raise ValueError(f"Expected one prefab with ID {uid}")
        prefab = matches[0]
        if cmd == "create-scene-prefab-instance":
            # The upstream copy can share the first placement's decoration IDs.
            import edit_gil as gil
            top, _ = gil.read_level(source.read_bytes())
            host = gil.one([o for _, o in gil.messages(gil.message(top, 4), 1)
                            if gil.ident(o) == uid], "template")
            if gil.decoration_ids(host, 6):
                raise ValueError("Decorated templates require native gil-reuse for independent child IDs")
        if cmd == "delete-prefab":
            if uid in (1086324737, 1090519041):
                raise ValueError("Cannot delete a built-in default template")
            for space in ("scene-objects", "preview-objects"):
                if any(obj["refId"] == uid for obj in items(space)):
                    raise ValueError(f"Prefab {uid} is in use by {space}")
        elif "asset-id" in opts and prefab["modelAssetId"] != int(opts["asset-id"]):
            raise ValueError("Instance asset must match the prefab model")

    if cmd in ("set-scene-transform", "set-preview-transform"):
        # openGil replaces the entire transform even when one axis is supplied.
        space = "scene-objects" if cmd == "set-scene-transform" else "preview-objects"
        uid = int(opts["object-id"])
        matches = [o for o in items(space) if o["objectId"] == uid]
        if len(matches) != 1:
            raise ValueError(f"Expected one object with ID {uid} in {space}")
        obj = matches[0]
        for group, prefix in (("position", "pos"), ("rotation", "rot"), ("scale", "scale")):
            for axis in "xyz":
                value = obj["transform"][group][axis]
                if value is None:
                    value = 1 if group == "scale" else 0
                opts.setdefault(f"{prefix}-{axis}", str(value))

    argv = [arg for key, val in opts.items() for arg in ("--" + key, val)]
    change = run(cmd, source, "--output", output, *argv)
    check = run("validate", output)
    if check["result"]["valid"] is not True or check["input"]["sha256"] != change["output"]["sha256"]:
        raise ValueError("openGil output failed validation or changed on readback")
    return {"command": cmd, "result": change["result"], "warnings": change["warnings"],
            "validation": check["result"]}

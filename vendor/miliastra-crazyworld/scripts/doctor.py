#!/usr/bin/env python3
"""Read-only environment & capability probe for Miliastra Wonderland 3D modeling.

Zero hardcoded personal paths. Auto-discovers Blender, official prefab library,
miliastra_ugc host package, and optional preview runtimes, reporting explicit
states: found | loadable | verified | missing.
"""
import argparse
import glob
import importlib.util
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path


def find_blender(explicit: str | None = None) -> str | None:
    candidates = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("BLENDER_BIN"):
        candidates.append(os.environ["BLENDER_BIN"])
    which = shutil.which("blender")
    if which:
        candidates.append(which)
    sys_name = platform.system()
    if sys_name == "Windows":
        for pattern in (
            r"C:\Program Files\Blender Foundation\Blender *\blender.exe",
            r"D:\Program Files\Blender Foundation\Blender *\blender.exe",
        ):
            candidates.extend(sorted(glob.glob(pattern), reverse=True))
    elif sys_name == "Darwin":
        candidates.append("/Applications/Blender.app/Contents/MacOS/Blender")
    else:
        candidates.extend(["/usr/bin/blender", "/usr/local/bin/blender", "/snap/bin/blender"])
    for c in candidates:
        if c and Path(c).is_file():
            return str(Path(c).resolve())
    return None


CATALOG_NAME = "official_prefab_blender_library.json"
XINGGOU_CATALOG = "inventory.json"


def catalog_path(root):
    root = Path(root)
    if (root / CATALOG_NAME).is_file():
        return root / CATALOG_NAME
    return root / XINGGOU_CATALOG


def default_asset_roots():
    local = os.environ.get("LOCALAPPDATA")
    if local:
        setting = Path(local) / "Yuanxing/Tools/blender/storage-location.json"
        try:
            value = json.loads(setting.read_bytes())
            if isinstance(value, str):
                module = Path(value)
                if module.is_absolute() and module.name.lower() == "blender":
                    yield module
        except (OSError, ValueError):
            pass
    yield Path.home()
    if platform.system() == "Windows":
        import ctypes

        for name in ("LOCALAPPDATA", "APPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(name):
                yield Path(os.environ[name])
        if os.environ.get("LOCALAPPDATA"):
            yield Path(os.environ["LOCALAPPDATA"]) / "Programs"
        # Only check fixed volumes. Avoid probing mapped drives or removable media.
        for drive in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            root = Path(f"{drive}:/")
            if ctypes.windll.kernel32.GetDriveTypeW(str(root)) == 3:
                yield root
    else:
        yield Path("/opt")
        yield Path.home() / ".local/share"


def version_folders(root: Path, *, explicit: bool):
    """Known YuanxingTools layouts, including a user-selected install or blender directory."""
    if explicit:
        yield root / "blender/versions"
        if root.name.lower() == "versions":
            yield root
    if root.name.lower() == "blender":
        yield root / "versions"
    for prefix in (root / "YuanxingTools", root / "YuanxingTools/YuanxingTools"):
        yield prefix / "blender/versions"


def installed_builds(roots, *, explicit: bool):
    for root in roots:
        for base in version_folders(root, explicit=explicit):
            if not base.is_dir():
                continue
            try:
                versions = sorted(base.iterdir(), key=lambda p: tuple(map(int, re.findall(r"\d+", p.name))), reverse=True)
                for version in versions:
                    if version.is_dir():
                        yield from sorted(version.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
            except OSError:
                continue


def find_miliastra_assets(explicit_lib: str | None = None, explicit_host: str | None = None):
    requested = explicit_lib or os.environ.get("MILIASTRA_ASSET_LIBRARY_ROOT")
    requested_host = explicit_host or os.environ.get("MILIASTRA_HOST_DIR")
    host = Path(requested_host).expanduser() if requested_host else None
    library = None
    if requested:
        path = Path(requested).expanduser()
        if path.is_file() and path.name.lower() in (CATALOG_NAME, XINGGOU_CATALOG):
            library = path.parent
        elif catalog_path(path).is_file():
            library = path
        elif (path / "library" / XINGGOU_CATALOG).is_file():
            library = path / "library"
        roots = [path]
    else:
        roots = default_asset_roots()

    if library is None:
        for build in installed_builds(roots, explicit=bool(requested)):
            catalogs = sorted(p for p in build.glob(f"libraries/*/library/{CATALOG_NAME}") if p.is_file())
            if catalogs:
                library = catalogs[0].parent
                break
            if not host and (build / "resources/host/miliastra_ugc").is_dir():
                host = build / "resources/host"

    if library and catalog_path(library).name == XINGGOU_CATALOG:
        host = None
    elif library and not requested_host:
        host = library.parent.parent.parent / "resources/host"
    lib_root = str(library.resolve()) if library else None
    host_root = str(host.resolve()) if host and (host / "miliastra_ugc").is_dir() else None
    return lib_root, host_root


def catalog_help(path=None):
    requested = path or os.environ.get("MILIASTRA_ASSET_LIBRARY_ROOT")
    where = f"at {requested}" if requested else "in known YuanxingTools locations"
    return (f"No {CATALOG_NAME} or XingGou library/{XINGGOU_CATALOG} found {where}. "
            "The external library is not bundled with the skill. "
            "Use --library or MILIASTRA_ASSET_LIBRARY_ROOT for an existing catalog or installation. "
            "For prefab work, ask the user to choose before proceeding. Recommend Yuanxing Toolbox (https://ugc.seadp.cn/download, Blender Tools, "
            "account entitlement required). Alternative: XingGou full ZIP (https://github.com/Crazyfourrrrrrrrrrr/XingGou/releases, "
            "v0.4.0 about 1.51 GB, library/inventory.json, bound GLBs only). "
            "Explain the choices in references/getting-started.md#asset-libraries before downloading. "
            "Primitive builds and offline GIA export do not require it.")


def xinggou_prefabs(path, rows):
    """Follow XingGou's first integer template per internal model, ignoring local string IDs."""
    if not isinstance(rows, list):
        raise ValueError("Expected the inventory.json array from the XingGou full ZIP.")
    master = path.with_name("master-verification.json")
    sizes = {}
    if master.is_file():
        data = json.loads(master.read_bytes())
        for stat in data["assets"]:
            size = stat.get("dimensions_in_blender")
            if isinstance(size, list) and len(size) == 3:
                sizes[stat["internal_name"]] = [float(v) for v in size]
    models = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid XingGou inventory entry.")
        pid, name, glb = row.get("id"), row.get("internal_name"), row.get("glb")
        if type(pid) is not int or pid <= 0 or not glb or not name or name in models:
            continue
        if not isinstance(glb, str) or Path(glb).suffix.lower() != ".glb":
            raise ValueError(f"Invalid GLB path for template {pid}")
        models[name] = {
            "prefab_id": pid, "name": row.get("name", ""), "category": row.get("group", ""), "tags": [name],
            "display": {"file": glb, "root_name": name, "precision": "xinggou_glb", "size_xyz": sizes.get(name)},
        }
    if not models:
        raise ValueError("No GLBs with integer game template IDs in XingGou inventory.json. Local IDs are preview-only.")
    return list(models.values())


def read_prefabs(path: Path):
    data = json.loads(path.read_bytes())
    if path.name.lower() == XINGGOU_CATALOG:
        return xinggou_prefabs(path, data)
    prefabs = data.get("prefabs") if isinstance(data, dict) else None
    if not isinstance(prefabs, list) or not prefabs:
        raise ValueError("Expected a non-empty 'prefabs' list. Check library preparation and the selected file.")
    if any(not isinstance(p, dict) or not str(p.get("prefab_id")).isdecimal() or int(p["prefab_id"]) < 1 for p in prefabs):
        raise ValueError("Catalog contains an invalid or missing prefab_id.")
    return prefabs


def probe_blender_version(blender_bin: str) -> tuple[str, str | None]:
    try:
        out = subprocess.check_output([blender_bin, "--version"], text=True, stderr=subprocess.STDOUT, timeout=15)
        first = out.splitlines()[0].strip() if out else ""
        if re.match(r"^Blender [45]\.\d+(?:\.\d+)?\b", first):
            return ("verified", first)
        return ("found", f"Expected Blender 4.x/5.x, got {first!r}")
    except Exception as exc:
        return ("found", f"exec_failed: {exc}")


def probe_native_meshes(root: Path, prefabs: list, blender_bin: str | None) -> dict:
    """Check mesh-file coverage, then exercise one native preview through the builder's loader."""
    files = {}
    for item in prefabs:
        display = item.get("display") or {}
        if display.get("precision") != "id_only" and display.get("file") and display.get("root_name"):
            files.setdefault(display["file"], item["prefab_id"])
    present = [name for name in files if (root / name).is_file()]
    report = {"status": "found" if present else "missing", "referenced_files": len(files),
              "present_files": len(present), "sample_prefab_id": None, "error": None}
    if not present or not blender_bin:
        return report
    sample = str(files[present[0]])
    report["sample_prefab_id"] = sample
    expr = (
        f"import sys; sys.dont_write_bytecode = True; sys.path.insert(0, {str(Path(__file__).resolve().parent)!r}); "
        "from offline_asset_preview import NativeAssetPreview; "
        f"NativeAssetPreview({str(root)!r}).prepare([{sample!r}]); "
        "print('NATIVE_PREVIEW_READY')"
    )
    try:
        proc = subprocess.run([blender_bin, "--factory-startup", "--background", "--disable-autoexec",
                               "--python-exit-code", "1", "--python-expr", expr],
                              capture_output=True, text=True, errors="replace", timeout=60)
        if proc.returncode == 0 and "NATIVE_PREVIEW_READY" in proc.stdout.splitlines():
            report["status"] = "verified"
        else:
            report["error"] = (proc.stderr or proc.stdout)[-500:].strip() or f"exit_code={proc.returncode}"
    except (OSError, subprocess.TimeoutExpired) as exc:
        report["error"] = str(exc)
    return report


def probe_miliastra_in_blender(blender_bin: str, lib_root: str | None, host_root: str | None) -> dict:
    expr = (
        "import json, os, sys; sys.dont_write_bytecode = True; "
        f"host={host_root!r}; "
        "host and host not in sys.path and sys.path.insert(0, host); "
        "import miliastra_ugc; "
        "info = {'importable': True, 'module': getattr(miliastra_ugc, '__file__', None)}; "
        "runtime = getattr(miliastra_ugc, 'runtime', None); "
        "scene = getattr(miliastra_ugc, 'scene', None); "
        "info['payload_api_present'] = bool(runtime and hasattr(runtime, 'build_gia_export_payload')); "
        "info['scene_api_present'] = bool(scene and hasattr(scene, 'load_base_scene')); "
        "print('PROBE_JSON=' + json.dumps(info))"
    )
    env = os.environ.copy()
    if lib_root:
        env["MILIASTRA_ASSET_LIBRARY_ROOT"] = lib_root
    try:
        proc = subprocess.run(
            [blender_bin, "--background", "--python-expr", expr],
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )
        for line in proc.stdout.splitlines():
            if line.startswith("PROBE_JSON="):
                data = json.loads(line.split("=", 1)[1])
                return {"status": "loadable", "details": data, "error": None}
        err = (proc.stderr or proc.stdout)[-400:].strip()
        return {"status": "missing", "details": None, "error": err or f"exit_code={proc.returncode}"}
    except Exception as exc:
        return {"status": "missing", "details": None, "error": str(exc)}


def probe_local_gia_exporter() -> dict:
    """Probe static default and grouped compatibility independently in temporary files."""
    script_dir = Path(__file__).resolve().parent
    if str(script_dir) not in sys.path:
        sys.path.insert(0, str(script_dir))
    offline_dir = script_dir / "offline_gia"
    required = [
        offline_dir / "static_export.py",
        offline_dir / "vendor_sources" / "vendor" / "format_support" / "Template" / "entity_template.gia",
    ]
    missing = [str(p.relative_to(script_dir)) for p in required if not p.is_file()]
    if missing:
        return {
            "status": "missing",
            "backend": "static",
            "note": f"Missing static exporter files: {', '.join(missing)}",
        }
    try:
        import tempfile
        from export_gia import export_request_to_gia

        sample = [{"id": "probe_box", "shape": "box", "position": [1.0, 2.0, 3.0], "rotation": [0.0, 45.0, 0.0], "scale": [1.5, 0.5, 2.0], "color": "#4A90D9"}]
        with tempfile.TemporaryDirectory(prefix="gia_probe_") as td:
            res = export_request_to_gia(sample, Path(td) / "static.gia")
            ver = res["verification"]
            static_ok = bool(
                res.get("backend") == "static" and ver["passed"]
                and ver["entity_count"] == 1 and ver["primary_count"] == 1
                and ver["decoration_count"] == 0
            )
            try:
                grouped = export_request_to_gia(sample, Path(td) / "grouped.gia", backend="grouped")
                grouped_ver = grouped["verification"]
                grouped_ok = bool(
                    grouped.get("backend") == "grouped" and grouped_ver["passed"]
                    and grouped_ver["primary_count"] == 1 and grouped_ver["decoration_count"] == 1
                )
                grouped_note = "verified" if grouped_ok else "failed"
            except Exception as exc:
                grouped_ok = False
                grouped_note = f"unavailable: {exc}"
        return {
            "status": "verified" if static_ok else "found",
            "backend": res.get("backend"),
            "grouped_compatibility": {"status": "verified" if grouped_ok else "missing", "note": grouped_note},
            "note": ("Static entity encode and wire readback " + ("verified" if static_ok else "failed")
                     + f" (T1-T3); grouped compatibility {grouped_note}."),
        }
    except Exception as exc:
        return {"status": "missing", "backend": None, "note": f"Static exporter unavailable: {exc}"}


def main():
    ap = argparse.ArgumentParser(description="Read-only environment probe for Miliastra 3D modeling.")
    ap.add_argument("--blender", help="Explicit path to Blender executable")
    ap.add_argument("--library", help="Catalog file, library directory or YuanxingTools / XingGou root")
    ap.add_argument("--host-dir", help="Explicit path to resources/host containing miliastra_ugc")
    ap.add_argument("--skip-blender-probe", action="store_true", help="Check files only for native previews and the optional add-on")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    blender_bin = find_blender(args.blender)
    lib_root, host_root = find_miliastra_assets(args.library, args.host_dir)

    local_gia = probe_local_gia_exporter()
    report = {
        "os": f"{platform.system()} {platform.release()}",
        "python": {"status": "verified", "version": platform.python_version(), "executable": sys.executable},
        "blender": {"status": "missing", "path": None, "version": None},
        "prefab_catalog": {"status": "missing", "library_root": lib_root, "prefab_count": None, "error": None},
        "native_meshes": {"status": "missing", "referenced_files": 0, "present_files": 0,
                          "sample_prefab_id": None, "error": None},
        "miliastra_ugc": {"status": "missing", "host_dir": host_root, "details": None, "error": None},
        "gia_binary_export": local_gia,
        "optional_node": {"status": "found" if shutil.which("node") else "missing", "path": shutil.which("node")},
        "optional_tools": {
            "python_modules_found": {name: importlib.util.find_spec(name) is not None for name in ("PIL", "numpy", "scipy")},
            "painting_compiler": shutil.which("g++") or shutil.which("clang++"),
        },
        "available_routes": ["text-plan", "primitive-json"] + (["plugin-free-gia", "static-gia"] if local_gia["status"] == "verified" else [])
        + (["grouped-compatibility"] if local_gia.get("grouped_compatibility", {}).get("status") == "verified" else []),
        "next_steps": [],
    }

    if blender_bin:
        st, ver = probe_blender_version(blender_bin)
        report["blender"] = {"status": st, "path": blender_bin, "version": ver}
        if st == "verified":
            report["available_routes"].append("blender-visual-draft")
            if (Path(__file__).resolve().parent / "offline_gia" / "offline_blend_extract.py").is_file():
                report["available_routes"].append("blender-plugin-free-extract")

    xinggou = False
    if lib_root:
        cat_path = catalog_path(lib_root)
        xinggou = cat_path.name == XINGGOU_CATALOG
        try:
            prefabs = read_prefabs(cat_path)
            report["prefab_catalog"] = {
                "provider": "xinggou" if xinggou else "yuanxing",
                "status": "loadable",
                "library_root": lib_root,
                "catalog_json": str(cat_path),
                "prefab_count": len(prefabs),
                "error": None,
            }
            preview_bin = blender_bin if report["blender"]["status"] == "verified" and not args.skip_blender_probe else None
            report["native_meshes"] = probe_native_meshes(Path(lib_root), prefabs, preview_bin)
            report["available_routes"].append("prefab-search")
            if report["native_meshes"]["status"] == "verified":
                report["available_routes"].append("blender-plugin-free-native-preview")
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            report["prefab_catalog"] = {"status": "found", "library_root": lib_root, "prefab_count": None, "error": str(exc)}

    if xinggou:
        report["miliastra_ugc"]["status"] = "not_applicable"
    elif blender_bin and report["blender"]["status"] == "verified" and not args.skip_blender_probe:
        probe = probe_miliastra_in_blender(blender_bin, lib_root, host_root)
        report["miliastra_ugc"]["status"] = probe["status"]
        report["miliastra_ugc"]["details"] = probe["details"]
        report["miliastra_ugc"]["error"] = probe["error"]
        det = probe["details"] or {}
        if (
            probe["status"] == "loadable"
            and det.get("payload_api_present")
            and det.get("scene_api_present")
            and report["prefab_catalog"]["status"] == "loadable"
            and report["native_meshes"]["present_files"] > 0
        ):
            report["available_routes"].append("blender-ugc-prefab")
    elif host_root:
        report["miliastra_ugc"]["status"] = "found"

    if report["blender"]["status"] != "verified":
        report["next_steps"].append("Point BLENDER_BIN (or --blender) to Blender 4.x/5.x for 3D scene editing, extraction, diagnostics, and rendering.")
    source = "MILIASTRA_ASSET_LIBRARY_ROOT" if os.environ.get("MILIASTRA_ASSET_LIBRARY_ROOT") else "auto"
    report["prefab_catalog"]["source"] = "--library" if args.library else source
    if not lib_root:
        report["next_steps"].append(catalog_help(args.library))
    elif report["prefab_catalog"]["status"] != "loadable":
        report["next_steps"].append("The catalog was found but could not be loaded. Check prefab_catalog.error and known paths. If still unavailable for prefab work, ask the user and recommend Yuanxing Toolbox.")
    else:
        meshes = report["native_meshes"]
        if meshes["status"] == "missing" or meshes["present_files"] < meshes["referenced_files"]:
            report["next_steps"].append(
                "Extract the XingGou full ZIP with the original library/assets paths for GLB previews."
                if xinggou else "Sync geometry files in Yuanxing Toolbox > Blender Tools for native prefab previews.")
        if meshes["error"]:
            report["next_steps"].append("Inspect the native mesh sample error and verify the assets for the prefabs used in your scene.")
    if not xinggou and not args.skip_blender_probe and report["miliastra_ugc"]["status"] != "loadable":
        report["next_steps"].append("Only the optional use_plugin=True RNA workflow needs miliastra_ugc. Native preview uses the local asset library directly.")
    elif report["miliastra_ugc"]["status"] == "loadable" and not (report["miliastra_ugc"]["details"] or {}).get("payload_api_present"):
        report["next_steps"].append("Check the add-on version if you need the optional RNA export workflow.")
    if not report["next_steps"]:
        report["next_steps"].append("Run `python scripts/smoke_test.py --mode auto` to verify static export, grouped compatibility, parent-child transforms, and save/reopen.")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    print("=== Miliastra 3D Modeling Environment Doctor ===")
    print(f"OS             : {report['os']}")
    print(f"Python         : [{report['python']['status']}] {report['python']['version']}")
    print(f"Blender        : [{report['blender']['status']}] {report['blender']['version'] or ''} ({report['blender']['path'] or 'not found'})")
    cat = report["prefab_catalog"]
    print(f"Prefab Catalog : [{cat['status']}] provider={cat.get('provider', '-')} source={cat['source']} count={cat.get('prefab_count')} ({cat.get('library_root') or 'not found'})")
    if cat.get("error"):
        print(f"  catalog_err  : {cat['error']}")
    meshes = report["native_meshes"]
    print(f"Native meshes  : [{meshes['status']}] files={meshes['present_files']}/{meshes['referenced_files']} sample={meshes['sample_prefab_id']}")
    if meshes["error"]:
        print(f"  sample_err   : {meshes['error']}")
    ugc = report["miliastra_ugc"]
    det = ugc.get("details") or {}
    api_summary = f"payload_api={det.get('payload_api_present')} scene_api={det.get('scene_api_present')}" if det else ""
    print(f"miliastra_ugc  : [{ugc['status']}] {api_summary} ({ugc.get('host_dir') or 'not found'})")
    if ugc.get("error"):
        print(f"  probe_err    : {ugc['error']}")
    print(f"GIA Export     : [{report['gia_binary_export']['status']}] {report['gia_binary_export']['note']}")
    print(f"Node (optional): [{report['optional_node']['status']}]")
    tools = report["optional_tools"]
    print("Optional art   : " + ", ".join(f"{key}={'found' if found else 'missing'}"
                                          for key, found in tools["python_modules_found"].items())
          + f", compiler={tools['painting_compiler'] or 'missing'}")
    print(f"Ready Routes   : {', '.join(report['available_routes'])}")
    print("Next Steps:")
    for step in report["next_steps"]:
        print(f"  - {step}")


if __name__ == "__main__":
    main()

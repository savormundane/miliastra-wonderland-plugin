"""Exercise the exact Windows candidate, or verify a receipt from its successful CI run."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

import release


ROOT = Path(__file__).resolve().parents[1]
HOST = "@deepseek-ai/dsh@latest"
REGISTRY = "--registry=https://registry.npmjs.org/"
PNPM = "pnpm@11.25.0"


def identity(folder, version, commit, run, host):
    archive = folder / f"{release.PACKAGE}-{version}.tgz"
    return {
        "commit": commit, "run": run, "plugin": version, "dsh": host, "pnpm": PNPM,
        "python": platform.python_version(), "node": subprocess.check_output(
            ["node", "--version"], text=True).strip(),
        "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
    }


def exercise(npm, archive, host):
    with tempfile.TemporaryDirectory(prefix="dsh-") as tmp:
        flags = [REGISTRY, "--ignore-scripts", "--no-audit", "--no-fund", "--no-package-lock",
                 "--prefer-online", "--prefix", tmp]
        subprocess.run([npm, "install", *flags, PNPM, HOST], check=True)
        modules = Path(tmp) / "node_modules"
        dsh = modules / "@deepseek-ai/dsh"
        if json.loads((dsh / "package.json").read_bytes())["version"] != host:
            raise ValueError("DSH latest changed during installation; rerun acceptance")
        env = dict(os.environ, PATH=str(modules / ".bin") + os.pathsep + os.environ["PATH"])
        subprocess.run([sys.executable, "-B", str(ROOT / "scripts/test_dsh_host.py"),
                        "--archive", str(archive), "--dsh", str(dsh / "lib/bin.js")],
                       env=env, check=True)


def accept(folder, version, commit, run, *, record):
    release.verify(folder, version, commit)
    npm = shutil.which("npm.cmd")
    if not npm or sys.platform != "win32":
        raise RuntimeError("Windows with npm is required")
    host = json.loads(subprocess.check_output(
        [npm, "view", HOST, "version", "--json", "--prefer-online", REGISTRY], text=True))
    if not isinstance(host, str) or not host:
        raise ValueError("Cannot resolve DSH latest")
    current = identity(folder, version, commit, run, host)
    receipt = folder / "dsh-acceptance.json"
    reused = not record and receipt.is_file() and json.loads(receipt.read_bytes()) == current
    if not reused:
        exercise(npm, folder / f"{release.PACKAGE}-{version}.tgz", host)
        release.verify(folder, version, commit)
        if record:
            receipt.write_text(json.dumps(current, indent=2), encoding="utf-8")
    message = f"DSH latest = {host} · plugin {version} · {commit} · CI {run} · " + (
        "matching acceptance verified" if reused else "host smoke passed")
    print(message)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(message, file=summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    accept(args.folder.resolve(), json.loads((ROOT / "plugin.json").read_bytes())["version"],
           os.environ["SOURCE_COMMIT"], os.environ["CANDIDATE_RUN"], record=args.record)

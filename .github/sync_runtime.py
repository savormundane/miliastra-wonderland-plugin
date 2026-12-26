"""Keep the shared Windows and Linux pip export in sync with the plugin's uv lock."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def sync(root, *, check):
    target = root / "scripts/runtime-requirements.lock"
    subprocess.run(["uv", "lock", *(["--check", "--offline"] if check else [])],
                   cwd=root, check=True)
    # Stage next to the target. On Windows, moving a file out of a private
    # temporary directory also moves its owner-only permissions into the repo.
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".txt", delete=False) as pending:
        exported = Path(pending.name)
    try:
        subprocess.run(["uv", "export", "--locked", "--no-dev", "--no-emit-project",
                        "--no-header", "--format", "requirements-txt", "--output-file", str(exported)],
                       cwd=root, check=True, stdout=subprocess.DEVNULL)
        current = target.read_bytes() if target.exists() else b""
        data = exported.read_bytes().replace(b"\r\n", b"\n")
        if not data.strip():
            raise SystemExit("uv exported no dependencies, refusing to replace the runtime lock.")
        if current.replace(b"\r\n", b"\n") == data:
            return
        if check:
            raise SystemExit("Lock mismatch. Use the uv version pinned in ci.yml, "
                             "run python -B .github/sync_runtime.py and commit both lock files.")
        # The repository tracks exact bytes. A platform change must not rewrite
        # every line of an otherwise small dependency update.
        exported.write_bytes(data.replace(b"\n", b"\r\n") if b"\r\n" in current else data)
        exported.replace(target)
    finally:
        exported.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail on drift without changing either lock")
    sync(ROOT, check=parser.parse_args().check)

"""Keep the Windows pip export in sync with the exact uv lock used by the plugin."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def sync(root, *, check):
    target = root / "scripts/runtime-requirements.lock"
    subprocess.run(["uv", "lock", *(["--check", "--offline"] if check else [])],
                   cwd=root, check=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        exported = Path(tmp) / "requirements.txt"
        subprocess.run(["uv", "export", "--locked", "--no-dev", "--no-emit-project",
                        "--no-header", "--format", "requirements-txt", "--output-file", str(exported)],
                       cwd=root, check=True, stdout=subprocess.DEVNULL)
        if target.exists() and target.read_text(encoding="utf-8") == exported.read_text(encoding="utf-8"):
            return
        if check:
            raise SystemExit("Lock mismatch. Run python -B .github/sync_runtime.py and commit both lock files.")
        exported.replace(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail on drift without changing either lock")
    sync(ROOT, check=parser.parse_args().check)

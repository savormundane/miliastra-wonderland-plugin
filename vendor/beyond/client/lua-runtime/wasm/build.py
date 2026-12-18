#!/usr/bin/env python3
"""Rebuild the vendored Lua 5.3.6 WebAssembly runtime.

The checked-in lua53.wasm is the distribution artifact. End users and CI do
not need this script, Zig, or a Lua source tree. Maintainers use it to rebuild
the same module from the official Lua tarball plus the adapter sources in this
directory.

Fixed inputs:
  Zig             0.14.1 (the PyPI ziglang package is used when no --zig is given)
  Lua             5.3.6 from https://www.lua.org/ftp/lua-5.3.6.tar.gz
  Lua SHA-256     fc5fd69bb8736323f026672b1b7235da613d7177e72558893a0bdcd320466d60

Examples:
  python wasm/build.py
  python wasm/build.py --check
  python wasm/build.py --zig C:\\tools\\zig-0.14.1\\zig.exe --scratch D:\\tmp\\lua53

--check builds to a temporary file and compares it byte for byte with the
checked-in lua53.wasm. It exits 2 on a mismatch and leaves the artifact alone.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ZIG_VERSION = "0.14.1"
LUA_VERSION = "5.3.6"
LUA_URL = f"https://www.lua.org/ftp/lua-{LUA_VERSION}.tar.gz"
LUA_SHA256 = "fc5fd69bb8736323f026672b1b7235da613d7177e72558893a0bdcd320466d60"

# Lua sources compiled into the module. linit, loadlib, liolib, lcorolib,
# lbitlib and loslib are replaced or intentionally omitted; os.c includes
# loslib.c so only os.date/os.time/os.clock/os.difftime are registered.
EXCLUDED_SOURCES = {
    "lua", "luac", "linit", "loadlib", "liolib", "lcorolib", "lbitlib", "loslib",
}

# qx.guard restores the shadow stack via __stack_pointer after a Lua error.
EXPORTS = [
    "__stack_pointer", "malloc", "free",
    "qx_registry", "qx_invoke", "qx_pcall", "qx_call", "qx_error", "qx_load",
    "qx_collect", "qx_pushfn", "qx_userdata", "qx_hostid", "qx_openlibs",
    "luaL_newstate", "luaL_ref", "luaL_unref", "luaL_newmetatable",
    "luaL_setmetatable", "luaL_checknumber", "lua_absindex", "lua_close",
    "lua_createtable", "lua_getfield", "lua_getglobal", "lua_gettop",
    "lua_isinteger", "lua_isstring", "lua_next", "lua_pushboolean",
    "lua_pushinteger", "lua_pushlightuserdata", "lua_pushnil", "lua_pushnumber",
    "lua_pushlstring", "lua_pushvalue", "lua_rawget", "lua_rawgeti",
    "lua_rawset", "lua_rawseti", "lua_setfield", "lua_setglobal",
    "lua_setmetatable", "lua_settable", "lua_settop", "lua_setupvalue",
    "lua_toboolean", "lua_tointegerx", "lua_tonumberx", "lua_topointer",
    "lua_tolstring", "lua_tothread", "lua_type", "lua_typename", "lua_rotate",
    "lua_copy", "lua_checkstack",
    "lua_gc", "luaL_traceback", "lua_getmetatable",
]

HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_SCRATCH = pathlib.Path(tempfile.gettempdir()) / "qxqy-lua53-wasm"


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(command: list[str], cwd: pathlib.Path | None = None) -> None:
    print("+", " ".join(str(part) for part in command))
    subprocess.run(command, cwd=cwd, check=True)


def zig_version(zig: pathlib.Path) -> str:
    result = subprocess.run(
        [str(zig), "version"], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def find_zig(root: pathlib.Path) -> pathlib.Path | None:
    if not root.exists():
        return None
    for name in ("zig.exe", "zig"):
        for candidate in root.rglob(name):
            if candidate.is_file():
                return candidate
    return None


def resolve_zig(scratch: pathlib.Path, supplied: str | None) -> pathlib.Path:
    if supplied:
        zig = pathlib.Path(supplied).expanduser().resolve()
        if not zig.is_file():
            raise SystemExit(f"zig executable not found: {zig}")
        version = zig_version(zig)
        if version != ZIG_VERSION:
            raise SystemExit(f"zig {zig} is {version}; expected {ZIG_VERSION}")
        return zig

    zig = find_zig(scratch / "ziglang")
    if zig:
        version = zig_version(zig)
        if version == ZIG_VERSION:
            return zig
        raise SystemExit(
            f"cached zig {zig} is {version}; expected {ZIG_VERSION}. "
            f"Remove {scratch / 'ziglang'} or pass --zig."
        )

    zig = shutil.which("zig")
    if zig:
        candidate = pathlib.Path(zig)
        version = zig_version(candidate)
        if version == ZIG_VERSION:
            return candidate

    target = scratch / "ziglang"
    print(f"installing ziglang=={ZIG_VERSION} into {target}")
    run([
        sys.executable, "-m", "pip", "install", "--no-deps",
        "--disable-pip-version-check",
        "--target", str(target), f"ziglang=={ZIG_VERSION}",
    ])
    zig = find_zig(target)
    if not zig:
        raise SystemExit(f"pip installed ziglang but no zig executable was found under {target}")
    version = zig_version(zig)
    if version != ZIG_VERSION:
        raise SystemExit(f"installed zig is {version}; expected {ZIG_VERSION}")
    return zig


def ensure_lua(scratch: pathlib.Path, extract_to: pathlib.Path) -> pathlib.Path:
    archive = scratch / f"lua-{LUA_VERSION}.tar.gz"
    source_root = extract_to / f"lua-{LUA_VERSION}"
    source = source_root / "src"

    if not archive.exists():
        print(f"downloading {LUA_URL}")
        with urllib.request.urlopen(LUA_URL, timeout=60) as response:
            archive.write_bytes(response.read())

    actual = sha256(archive)
    if actual != LUA_SHA256:
        raise SystemExit(
            f"Lua archive SHA-256 mismatch: {actual}; expected {LUA_SHA256}. "
            f"Remove {archive} and retry."
        )

    # Only the verified archive is cached. Never reuse a modified source tree.
    with tarfile.open(archive, "r:gz") as tar:
        tar.extractall(extract_to, filter="data")

    header = (source / "lua.h").read_text(encoding="utf-8", errors="replace")
    major, minor, release = LUA_VERSION.split(".")
    expected = (
        f'#define LUA_VERSION_MAJOR\t"{major}"',
        f'#define LUA_VERSION_MINOR\t"{minor}"',
        f'#define LUA_VERSION_RELEASE\t"{release}"',
    )
    if any(item not in header for item in expected):
        raise SystemExit(f"{source / 'lua.h'} is not Lua {LUA_VERSION}")
    return source


def lua_sources(source: pathlib.Path) -> list[pathlib.Path]:
    sources = [
        path for path in sorted(source.glob("*.c"))
        if path.stem not in EXCLUDED_SOURCES
    ]
    missing = {
        "lapi.c", "lauxlib.c", "lbaselib.c", "lcode.c", "lctype.c", "ldebug.c",
        "ldo.c", "ldump.c", "lfunc.c", "lgc.c", "llex.c", "lmem.c", "lobject.c",
        "lopcodes.c", "lparser.c", "lstate.c", "lstring.c", "ltable.c", "ltm.c",
        "lundump.c", "lvm.c", "lzio.c",
    } - {path.name for path in sources}
    if missing:
        raise SystemExit(f"Lua source set is incomplete: {sorted(missing)}")
    return sources


def build(zig: pathlib.Path, source: pathlib.Path, output: pathlib.Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(zig), "cc",
        "-target", "wasm32-wasi",
        "-mexec-model=reactor",
        "-O2", "-g0",
        "-Wl,-z,stack-size=262144",
        "-Wl,--max-memory=268435456",
        "-Wl,--strip-all",
        "-D_WASI_EMULATED_SIGNAL",
        "-lwasi-emulated-signal",
        f"-I{HERE}",
        f"-I{source}",
        "-Wno-deprecated-declarations",
        "-Wno-string-plus-int",
        *[f"-Wl,--export={name}" for name in EXPORTS],
        *[str(path) for path in lua_sources(source)],
        str(HERE / "adapter.c"),
        str(HERE / "os.c"),
        "-o", str(output),
    ]
    run(command)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--scratch", type=pathlib.Path, default=DEFAULT_SCRATCH,
        help=f"cache/download directory (default: {DEFAULT_SCRATCH})",
    )
    parser.add_argument(
        "--zig", help="path to a Zig 0.14.1 executable; otherwise use a cached or pip-installed one",
    )
    parser.add_argument(
        "--output", type=pathlib.Path, default=HERE / "lua53.wasm",
        help="artifact path (default: wasm/lua53.wasm)",
    )
    parser.add_argument(
        "--check", action="store_true",
        help="build to a temporary file and compare with --output; do not replace it",
    )
    args = parser.parse_args()

    scratch = args.scratch.expanduser().resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    output = args.output.expanduser().resolve()

    zig = resolve_zig(scratch, args.zig)
    candidate = scratch / ("check" if args.check else "build") / "lua53.wasm"
    with tempfile.TemporaryDirectory(dir=scratch) as directory:
        source = ensure_lua(scratch, pathlib.Path(directory))
        print(f"zig {zig_version(zig)}; Lua {LUA_VERSION}; source {source}")
        build(zig, source, candidate)

    if args.check:
        expected = sha256(output)
        actual = sha256(candidate)
        print(f"checked-in {expected}  {output.stat().st_size} bytes")
        print(f"rebuilt    {actual}  {candidate.stat().st_size} bytes")
        if expected != actual:
            print("MISMATCH: the checked-in lua53.wasm is not reproducible from these inputs.")
            return 2
        print("OK: byte-for-byte match")
        return 0

    output.parent.mkdir(parents=True, exist_ok=True)
    staged = output.with_name(output.name + ".tmp")
    shutil.copyfile(candidate, staged)
    os.replace(staged, output)
    print(f"wrote {output}")
    print(f"sha256 {sha256(output)}  {output.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

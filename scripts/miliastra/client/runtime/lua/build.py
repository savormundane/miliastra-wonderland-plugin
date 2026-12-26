"""Build lua.wasm, the plugin's client Lua, from official Lua 5.3.6 (maintainers only).

    python scripts/miliastra/client/runtime/lua/build.py [--check] [--zig PATH]

Needs Zig 0.14.1 (pip package ziglang, installed into a temporary folder when no --zig is given) and git. The Lua
sources come from the Lua team's repository at tag v5.3.6. --check builds again and compares with the shipped file.
"""
from pathlib import Path
import argparse
import hashlib
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / 'lua.wasm'
LUA = ('https://github.com/lua/lua', 'v5.3.6', '75ea9ccbea7c4886f30da147fb67b693b2624c26')
ZIG = '0.14.1'
LEFT_OUT = {'lua.c', 'luac.c', 'ltests.c', 'linit.c', 'loadlib.c', 'liolib.c', 'lcorolib.c'}
EXPORTS = '''lua_absindex lua_checkstack lua_close lua_compare lua_copy lua_createtable lua_gc lua_getfield lua_getglobal
lua_getmetatable lua_gettable lua_gettop lua_getupvalue lua_isinteger lua_isstring lua_newuserdata lua_next lua_pushboolean
lua_pushinteger lua_pushlightuserdata lua_pushlstring lua_pushnil lua_pushnumber lua_pushvalue lua_rawequal lua_rawget
lua_rawgeti lua_rawlen lua_rawset lua_rawseti lua_rotate lua_setfield lua_setglobal lua_setmetatable lua_settable lua_settop
lua_setupvalue lua_toboolean lua_tointegerx lua_tolstring lua_tonumberx lua_topointer lua_touserdata lua_type luaL_len
luaL_newstate luaL_ref luaL_unref malloc free mw_function mw_kind mw_object mw_id mw_load mw_pcall mw_registry
mw_libraries mw_traceback'''.split()


def zig(given):
    if given:
        return Path(given)
    folder = Path(tempfile.mkdtemp())
    subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', '--target', str(folder), f'ziglang=={ZIG}'], check=True)
    return next(folder.glob('ziglang/zig*'))


def build(compiler, out):
    with tempfile.TemporaryDirectory() as temporary:
        source = Path(temporary) / 'lua'
        subprocess.run(['git', 'clone', '-q', '--depth', '1', '-b', LUA[1], LUA[0], str(source)], check=True)
        head = subprocess.run(['git', '-C', str(source), 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
        if head != LUA[2]:
            raise SystemExit(f'Lua {LUA[1]} is {head}, expected {LUA[2]}')
        files = sorted(str(f) for f in source.glob('*.c') if f.name not in LEFT_OUT)
        subprocess.run([str(compiler), 'cc', '-target', 'wasm32-wasi', '-O2', '-s', '-mexec-model=reactor',
                        '-mllvm', '-wasm-enable-sjlj', '-mexception-handling', '-DLUA_COMPAT_5_2', '-Dl_signalT=int', '-DL_tmpnam=32',
                        f'-I{source}', *files, str(HERE / 'host.c'), '-o', str(out),
                        '-Wl,-z,stack-size=262144', '-Wl,--max-memory=268435456',
                        *(f'-Wl,--export={name}' for name in EXPORTS)], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--zig')
    options = parser.parse_args()
    target = Path(tempfile.mkdtemp()) / 'lua.wasm' if options.check else OUTPUT
    build(zig(options.zig), target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if options.check and target.read_bytes() != OUTPUT.read_bytes():
        raise SystemExit(f'lua.wasm differs from a fresh build ({digest})')
    print(digest, target.stat().st_size)

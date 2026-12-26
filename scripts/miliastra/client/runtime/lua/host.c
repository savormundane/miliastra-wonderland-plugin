/*
** The C side of the plugin's client Lua: official Lua 5.3.6, built for WebAssembly.
**
** Lua errors unwind with WebAssembly exception handling (setjmp and longjmp below), so a script's error never
** leaves the module. Functions the host offers to Lua are numbers: Lua calls host_call with the number, and the
** host answers how many results it pushed, or -1 with the message on the stack. Host objects are full userdata
** that hold a number; when Lua collects one, host_drop lets the host forget it.
*/
#include <stdint.h>
#include <time.h>
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"

_Static_assert(sizeof(lua_Integer) == 8 && sizeof(lua_Number) == 8, "Lua must use 64-bit integers and doubles");

__attribute__((import_module("host"), import_name("call"))) extern int host_call(lua_State *L, int id);
__attribute__((import_module("host"), import_name("drop"))) extern void host_drop(int id);
__attribute__((import_module("host"), import_name("clock"))) extern double host_clock(void);

/* The os library asks for these; scripts never reach them, since only time, date, clock and difftime are kept. */
int system(const char *command) { (void)command; return -1; }
char *tmpnam(char *name) { (void)name; return 0; }

/* os.clock reads the host's clock, in seconds. */
clock_t clock(void) { return (clock_t)(host_clock() * CLOCKS_PER_SEC); }

/* setjmp and longjmp for clang's WebAssembly lowering (-mllvm -wasm-enable-sjlj). */
struct jump { uint32_t call; uint32_t label; };
struct thrown { void *env; int value; };
static struct thrown thrown;
void __wasm_setjmp(void *env, uint32_t label, void *call) {
    ((struct jump *)env)->call = (uint32_t)(uintptr_t)call;
    ((struct jump *)env)->label = label;
}
uint32_t __wasm_setjmp_test(void *env, void *call) {
    struct jump *at = env;
    return at->call == (uint32_t)(uintptr_t)call ? at->label : 0;
}
void __wasm_longjmp(void *env, int value) {
    thrown.env = env;
    thrown.value = value ? value : 1;
    __builtin_wasm_throw(1, &thrown);
}

static int dispatch(lua_State *L) {
    int n = host_call(L, (int)lua_tointeger(L, lua_upvalueindex(1)));
    return n < 0 ? lua_error(L) : n;
}

/* A host function: Lua calls it through dispatch with its number. */
void mw_function(lua_State *L, int id) {
    lua_pushinteger(L, id);
    lua_pushcclosure(L, dispatch, 1);
}

#define HANDLE 0x4D57484Fu
struct handle { uint32_t mark; int id; };

static int collect(lua_State *L) {
    struct handle *h = lua_touserdata(L, 1);
    if (h && lua_rawlen(L, 1) == sizeof *h && h->mark == HANDLE && h->id > 0) {
        host_drop(h->id);
        h->mark = 0;
    }
    return 0;
}

/* The metatable of a kind of host object, made on first use. Returns 1 when it is new. */
int mw_kind(lua_State *L, const char *name) {
    int fresh = luaL_newmetatable(L, name);
    if (fresh) {
        lua_pushcfunction(L, collect);
        lua_setfield(L, -2, "__gc");
        lua_pushboolean(L, 0);
        lua_setfield(L, -2, "__metatable");
    }
    return fresh;
}

/* A host object of a kind: a userdata that holds its number. */
void mw_object(lua_State *L, int id, const char *kind) {
    struct handle *h = lua_newuserdata(L, sizeof *h);
    h->mark = HANDLE;
    h->id = id;
    mw_kind(L, kind);
    lua_setmetatable(L, -2);
}

/* The number of the host object at an index, or 0. */
int mw_id(lua_State *L, int index) {
    if (lua_type(L, index) != LUA_TUSERDATA) return 0;
    struct handle *h = lua_touserdata(L, index);
    return lua_rawlen(L, index) == sizeof *h && h->mark == HANDLE ? h->id : 0;
}

int mw_load(lua_State *L, const char *text, size_t size, const char *name) {
    return luaL_loadbufferx(L, text, size, name, "t");
}

int mw_pcall(lua_State *L, int args, int results) { return lua_pcall(L, args, results, 0); }

int mw_registry(void) { return LUA_REGISTRYINDEX; }

void mw_libraries(lua_State *L) {
    static const luaL_Reg libraries[] = {
        {"_G", luaopen_base}, {"table", luaopen_table}, {"string", luaopen_string}, {"math", luaopen_math},
        {"utf8", luaopen_utf8}, {"os", luaopen_os}, {"debug", luaopen_debug}, {NULL, NULL}};
    for (const luaL_Reg *one = libraries; one->func; one++) {
        luaL_requiref(L, one->name, one->func, 1);
        lua_pop(L, 1);
    }
}

void mw_traceback(lua_State *L, const char *message, int level) { luaL_traceback(L, L, message, level); }

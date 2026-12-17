/*
** Synchronous Lua 5.3.6 C-API adapter for the qx WASM runtime.
**
** The host owns one WebAssembly instance per runtime. Lua states are created
** inside that instance, and JavaScript callbacks are reached through the
** qx.callback import. The qx.guard/qx.raise pair replaces longjmp, because
** WASI cannot portably unwind a wasm shadow stack.
*/
#include "lua.h"
#include "lauxlib.h"
#include "lualib.h"
#include <limits.h>
#include <stdint.h>
#include <time.h>

/*
** Lua's os.clock() expects a process CPU clock. The simulator instead wants a
** monotonic wall clock, and WASI exposes that through clock_time_get. Returning
** zero on failure keeps os.clock() non-negative when the host has not supplied
** a usable clock; the host is expected to implement clock_time_get.
*/
clock_t clock(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return 0;
    if (ts.tv_sec < 0) return 0;
    return (clock_t)(ts.tv_sec * (clock_t)CLOCKS_PER_SEC +
                     ts.tv_nsec / (1000000000L / CLOCKS_PER_SEC));
}

_Static_assert(sizeof(lua_Integer) == 8 && sizeof(lua_Number) == 8,
               "Lua must use i64/f64");

__attribute__((import_module("qx"), import_name("callback")))
extern int qx_callback(lua_State *, int);
__attribute__((import_module("qx"), import_name("drop")))
extern void qx_drop(lua_State *, int);

void qx_invoke(lua_State *L, void (*fn)(lua_State *, void *), void *ud) {
    fn(L, ud);
}
int qx_registry(void) { return LUA_REGISTRYINDEX; }
int qx_collect(lua_State *L) { return lua_gc(L, LUA_GCCOLLECT, 0); }
int qx_pcall(lua_State *L, int n, int r, int err) {
    return lua_pcall(L, n, r, err);
}
void qx_call(lua_State *L, int n, int r) { lua_call(L, n, r); }
int qx_load(lua_State *L, const char *src, size_t size, const char *name) {
    return luaL_loadbufferx(L, src, size, name, "t");
}
int qx_error(lua_State *L, const char *msg) {
    return luaL_error(L, "%s", msg);
}
static int dispatch(lua_State *L) {
    int n = qx_callback(L, (int)lua_tointeger(L, lua_upvalueindex(1)));
    return n < 0 ? lua_error(L) : n;
}
void qx_pushfn(lua_State *L, int id, int n) {
    lua_pushinteger(L, id);
    if (n) lua_insert(L, -1 - n);
    lua_pushcclosure(L, dispatch, n + 1);
}

/*
** A host handle is an exact-size private record. The public userdata carries
** the id, while a second userdata stored as its uservalue owns the __gc
** finalizer. That keeps release working even if a script replaces the public
** metatable. qx_hostid only accepts a record whose size, magic, id and private
** owner all match, so arbitrary userdata or a truncated allocation is never
** read as a host handle.
*/
#define QX_HANDLE_MAGIC 0x51584844u

typedef struct qx_handle {
    uint32_t magic;
    int id;
} qx_handle;

static qx_handle *qx_new_handle(lua_State *L, int id) {
    qx_handle *h = (qx_handle *)lua_newuserdata(L, sizeof(qx_handle));
    h->magic = QX_HANDLE_MAGIC;
    h->id = id;
    return h;
}

static int release(lua_State *L) {
    if (lua_type(L, 1) != LUA_TUSERDATA ||
        lua_rawlen(L, 1) != sizeof(qx_handle))
        return 0;
    qx_handle *h = (qx_handle *)lua_touserdata(L, 1);
    if (h && h->magic == QX_HANDLE_MAGIC && h->id > 0) {
        qx_drop(L, h->id);
        h->magic = 0;
        h->id = 0;
    }
    return 0;
}

void qx_userdata(lua_State *L, int id) {
    if (id <= 0) {
        luaL_error(L, "qx handle id is out of range");
        return;
    }
    if (!lua_checkstack(L, 3)) {
        luaL_error(L, "stack overflow in qx_userdata");
        return;
    }

    qx_new_handle(L, id);          /* public userdata */
    qx_new_handle(L, id);          /* private uservalue */
    if (luaL_newmetatable(L, "qx.handle")) {
        lua_pushcfunction(L, release);
        lua_setfield(L, -2, "__gc");
    }
    lua_setmetatable(L, -2);       /* private uservalue */
    lua_setuservalue(L, -2);       /* public userdata owns it; leave one value */
}

static int qx_handle_id(lua_State *L, int index) {
    if (lua_type(L, index) != LUA_TUSERDATA) return 0;
    if (lua_rawlen(L, index) != sizeof(qx_handle)) return 0;

    qx_handle *h = (qx_handle *)lua_touserdata(L, index);
    if (!h || h->magic != QX_HANDLE_MAGIC || h->id <= 0) return 0;
    if (!lua_checkstack(L, 3)) return 0;

    int id = 0;
    lua_getuservalue(L, index);
    if (lua_type(L, -1) == LUA_TUSERDATA &&
        lua_rawlen(L, -1) == sizeof(qx_handle)) {
        qx_handle *private_handle = (qx_handle *)lua_touserdata(L, -1);
        if (private_handle && private_handle->magic == QX_HANDLE_MAGIC &&
            private_handle->id == h->id && lua_getmetatable(L, -1)) {
            luaL_getmetatable(L, "qx.handle");
            if (lua_rawequal(L, -1, -2)) id = h->id;
            lua_pop(L, 2);
        }
    }
    lua_pop(L, 1);
    return id;
}

int qx_hostid(lua_State *L, int index) {
    if (lua_islightuserdata(L, index)) {
        uintptr_t value = (uintptr_t)lua_touserdata(L, index);
        return value > 0 && value <= (uintptr_t)INT_MAX ? (int)value : 0;
    }
    index = lua_absindex(L, index);
    return qx_handle_id(L, index);
}

void qx_openlibs(lua_State *L) {
    static const luaL_Reg libs[] = {
        {"_G", luaopen_base}, {"table", luaopen_table},
        {"string", luaopen_string}, {"math", luaopen_math},
        {"utf8", luaopen_utf8}, {"debug", luaopen_debug},
        {"os", luaopen_os}, {NULL, NULL}
    };
    for (const luaL_Reg *lib = libs; lib->func; lib++) {
        luaL_requiref(L, lib->name, lib->func, 1);
        lua_pop(L, 1);
    }
}

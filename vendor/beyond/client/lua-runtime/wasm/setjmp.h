/*
** Used by Lua 5.3.6 ldo.c. WASI does not provide a portable longjmp, so the
** JavaScript host guards a synchronous WASM call and restores the shadow stack
** only when the matching Lua error frame unwinds. No Lua source is patched.
*/
struct lua_State;
typedef void (*qx_pfunc)(struct lua_State *, void *);

__attribute__((import_module("qx"), import_name("guard")))
void qx_guard(struct lua_State *, void *, qx_pfunc, void *);
__attribute__((import_module("qx"), import_name("raise"), noreturn))
void qx_raise(void *);

#define LUAI_THROW(L, c) qx_raise(c)
#define LUAI_TRY(L, c, a) qx_guard(L, c, f, ud)
#define luai_jmpbuf int

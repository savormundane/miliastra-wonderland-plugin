import { readFileSync } from 'node:fs'

// Compile once per JS thread. A runtime owns its instance, memory and Lua state.
// Script scopes share the stack and registry. Never retain runtimes in a
// module-level pointer map: a discarded preview must be collectible as a whole.
let module
const REGISTRY = -1001000 // LUA_REGISTRYINDEX, verified against the compiled ABI
export const to_luastring = text => Buffer.from(text, 'utf8')
export const to_jsstring = bytes => Buffer.from(bytes).toString('utf8')

class LuaJump {
  constructor(frame) { this.frame = frame }
}

function createVM() {
  module ??= new WebAssembly.Module(readFileSync(new URL('./lua53.wasm', import.meta.url)))
  const states = new Map()
  const qx = {
    // WASI has no portable setjmp. Catch only the matching lua_longjmp and
    // restore clang's shadow stack as well as unwinding the JS/WASM frames.
    guard(ptr, frame, fn, data) {
      const sp = w.__stack_pointer.value
      try {
        w.qx_invoke(ptr, fn, data)
      } catch (err) {
        if (!(err instanceof LuaJump && err.frame === frame)) throw err
        w.__stack_pointer.value = sp
      }
    },
    raise(frame) { throw new LuaJump(frame) },
    callback(ptr, id) {
      const L = states.get(ptr)
      try {
        return L.refs.get(id)(L)
      } catch (err) {
        if (err instanceof LuaJump || err instanceof WebAssembly.RuntimeError) throw err
        lua.lua_pushstring(L, to_luastring(String(err?.message ?? err)))
        return -1 // dispatch raises the error inside Lua's protected call
      }
    },
    drop(ptr, id) { states.get(ptr)?.refs.delete(id) },
  }
  // No filesystem, environment or process access. libc checks for preopened
  // directories during initialization and expects EBADF for the first absent fd.
  const wasi = {
    fd_prestat_get: () => 8,
    clock_time_get(id, precision, out) {
      const ns = id === 0 ? BigInt(Date.now()) * 1000000n : process.hrtime.bigint()
      new DataView(w.memory.buffer).setBigUint64(out, ns, true)
      return 0
    },
    proc_exit(status) { throw new WebAssembly.RuntimeError(`Lua WASM exited with status ${status}`) },
  }
  for (const { module: namespace, name } of WebAssembly.Module.imports(module)) {
    if (namespace === 'wasi_snapshot_preview1' && !Object.hasOwn(wasi, name)) wasi[name] = () => 52 // ENOSYS
  }
  const w = new WebAssembly.Instance(module, { qx, wasi_snapshot_preview1: wasi }).exports
  w._initialize()
  if (w.qx_registry() !== REGISTRY) throw new Error('Incompatible Lua WASM registry index')
  return { w, states, scratch: w.malloc(8), failed: false }
}

function newState(owner) {
  if (owner) {
    if (owner.vm.failed) throw new Error('Lua VM failed, restart play')
    return { vm: owner.vm, w: owner.w, ptr: owner.ptr, root: owner, depth: 0, closing: false,
      refs: owner.refs, ids: owner.ids, methods: owner.methods, scopeId: ++owner.nextScope }
  }
  const vm = createVM()
  const { w, states } = vm
  if (vm.failed) throw new Error('Lua VM failed, restart play')
  const ptr = w.luaL_newstate()
  if (!ptr) throw new Error('Cannot allocate a Lua state')
  const L = {
    vm, w, ptr, depth: 0, closing: false, scopeId: 0, nextScope: 0,
    refs: new Map(), ids: new WeakMap(), methods: new WeakMap(), nextId: 1,
  }
  states.set(ptr, L)
  return L
}

function closeState(L) {
  L.closing = true
  if (L.depth || !L.ptr) return
  if (L.root) {
    L.release?.()
    L.release = null
    L.ptr = 0
    L.owner = L.refs = L.ids = L.methods = L.root = L.w = L.vm = null
    return
  }
  try {
    if (!L.vm.failed) L.w.lua_close(L.ptr)
  } finally {
    L.vm.states.delete(L.ptr)
    L.refs.clear()
    L.ptr = 0
    L.w = L.vm = null
  }
}

// A key event, Tween or Invoke may destroy its own script. Keep its stack alive
// until the outermost caller has read the return values and restored the top.
export function withLuaScope(L, fn) {
  if (!L?.ptr || L.closing) throw new Error('attempt to call a destroyed Lua script')
  if (L.vm.failed) throw new Error('Lua VM failed, restart play')
  const previous = L.vm.states.get(L.ptr)
  L.vm.states.set(L.ptr, L)
  L.depth++
  try {
    return fn()
  } catch (error) {
    // A trap leaves the shadow stack in an unknown state. A subsequent play
    // session will get fresh memory even if its host reuses this Worker.
    if (error instanceof WebAssembly.RuntimeError) L.vm.failed = true
    throw error
  } finally {
    L.vm.states.set(L.ptr, previous)
    L.depth--
    if (L.closing && !L.depth) closeState(L)
  }
}

export function withLuaStack(L, fn, extra = 0) {
  return withLuaScope(L, () => {
    const top = L.w.lua_gettop(L.ptr)
    try {
      checkStack(L, extra + 8)
      return fn(top)
    } catch (err) {
      if (err instanceof WebAssembly.RuntimeError) L.vm.failed = true
      throw err
    } finally {
      if (!L.vm.failed) L.w.lua_settop(L.ptr, top)
    }
  })
}

export function checkStack(L, n) {
  if (!L.w.lua_checkstack(L.ptr, n)) throw new RangeError('Lua stack overflow')
}

// Copy strings by byte length, including embedded NULs. malloc and callbacks
// may grow memory, so only use a view of the current buffer.
function withString(L, bytes, fn) {
  const { w } = L
  const ptr = w.malloc(bytes.length + 1)
  if (!ptr) throw new RangeError('Lua WASM allocation failed')
  try {
    const view = new Uint8Array(w.memory.buffer, ptr, bytes.length + 1)
    view.set(bytes)
    view[bytes.length] = 0
    return fn(ptr)
  } finally {
    w.free(ptr)
  }
}

// Environment keys and static methods live as long as the Lua state. Temporary
// objects carry a private userdata finalizer that drops the JS handle on GC.
function stableId(L, value) {
  let id = L.ids.get(value)
  if (id === undefined) {
    id = (L.root || L).nextId++
    L.ids.set(value, id)
    L.refs.set(id, value)
  }
  return id
}

function ownedId(L, value) {
  const id = (L.root || L).nextId++
  L.refs.set(id, value)
  L.w.qx_userdata(L.ptr, id)
  return id
}

function integer(value) {
  const n = Number(value)
  return Number.isSafeInteger(n) ? n : value
}

export const lua = {
  LUA_TNONE: -1, LUA_TNIL: 0, LUA_TBOOLEAN: 1, LUA_TNUMBER: 3, LUA_TSTRING: 4,
  LUA_TTABLE: 5, LUA_TFUNCTION: 6, LUA_TUSERDATA: 7, LUA_REGISTRYINDEX: REGISTRY,
  LUA_RIDX_MAINTHREAD: 1, LUA_OK: 0, LUA_MULTRET: -1,
  lua_close: closeState,
  lua_pushcclosure(L, fn, n) {
    const id = ownedId(L, fn) // hidden last upvalue owns the callback
    L.w.qx_pushfn(L.ptr, id, n + 1)
  },
  // Re-reading a method must return the same Lua function. A fresh dispatch
  // closure for every __index would also allocate on every control operation.
  lua_pushcfunction(L, fn) {
    const ref = L.methods.get(fn)
    if (ref !== undefined) return L.w.lua_rawgeti(L.ptr, REGISTRY, ref)
    L.w.qx_pushfn(L.ptr, stableId(L, fn), 0)
    L.w.lua_pushvalue(L.ptr, -1)
    L.methods.set(fn, BigInt(L.w.luaL_ref(L.ptr, REGISTRY)))
  },
  lua_pushinteger: (L, n) => L.w.lua_pushinteger(L.ptr, BigInt(n)),
  lua_pushboolean: (L, value) => L.w.lua_pushboolean(L.ptr, value ? 1 : 0),
  lua_pushstring: (L, bytes) => withString(L, bytes, p => L.w.lua_pushlstring(L.ptr, p, bytes.length)),
  lua_tostring(L, i) {
    const p = L.w.lua_tolstring(L.ptr, i, L.vm.scratch)
    if (!p) return null
    // Decode in place before another Lua call can invalidate the pointer.
    // Memory growth detaches the previous ArrayBuffer and all of its views.
    const buffer = L.w.memory.buffer
    if (L.vm.bytes?.buffer !== buffer) L.vm.bytes = Buffer.from(buffer)
    const n = L.vm.bytes.readUInt32LE(L.vm.scratch)
    return L.vm.bytes.toString('utf8', p, p + n)
  },
  lua_toboolean: (L, i) => !!L.w.lua_toboolean(L.ptr, i),
  lua_tointeger: (L, i) => integer(L.w.lua_tointegerx(L.ptr, i, 0)),
  lua_tointegerx(L, i) {
    const n = L.w.lua_tointegerx(L.ptr, i, L.vm.scratch)
    return new DataView(L.w.memory.buffer).getInt32(L.vm.scratch, true) ? integer(n) : false
  },
  lua_tonumber: (L, i) => L.w.lua_tonumberx(L.ptr, i, 0),
  lua_topointer: (L, i) => L.w.lua_topointer(L.ptr, i) || null,
  lua_tothread: (L, i) => L.vm.states.get(L.w.lua_tothread(L.ptr, i)),
  lua_rawgeti: (L, i, n) => L.w.lua_rawgeti(L.ptr, i, BigInt(n)),
  lua_rawseti: (L, i, n) => L.w.lua_rawseti(L.ptr, i, BigInt(n)),
  lua_isnoneornil: (L, i) => L.w.lua_type(L.ptr, i) <= 0,
  lua_isnil: (L, i) => L.w.lua_type(L.ptr, i) === 0,
  lua_isboolean: (L, i) => L.w.lua_type(L.ptr, i) === 1,
  lua_isfunction: (L, i) => L.w.lua_type(L.ptr, i) === 6,
  lua_isstring: (L, i) => !!L.w.lua_isstring(L.ptr, i),
  lua_isinteger: (L, i) => !!L.w.lua_isinteger(L.ptr, i),
  lua_pushglobaltable: L => L.w.lua_rawgeti(L.ptr, REGISTRY, 2n),
  lua_newtable: L => L.w.lua_createtable(L.ptr, 0, 0),
  lua_pushlightuserdata: (L, value) => L.w.lua_pushlightuserdata(L.ptr, stableId(L, value)),
  lua_newuserdata(L) {
    const obj = {}
    ownedId(L, obj)
    return obj
  },
  lua_touserdata: (L, i) => L.refs.get(L.w.qx_hostid(L.ptr, i)) ?? null,
  lua_pop: (L, n) => L.w.lua_settop(L.ptr, -1 - n),
  lua_remove(L, i) { L.w.lua_rotate(L.ptr, i, -1); L.w.lua_settop(L.ptr, -2) },
  lua_replace(L, i) { L.w.lua_copy(L.ptr, -1, i); L.w.lua_settop(L.ptr, -2) },
  lua_pcall: (L, n, r, err) => L.w.qx_pcall(L.ptr, n, r, err),
  lua_error: () => -1, // return to the C dispatcher with the error on the stack
}

for (const name of ['absindex', 'createtable', 'gettop', 'settop', 'next', 'pushnil', 'pushnumber',
  'pushvalue', 'rawget', 'rawset', 'setmetatable', 'settable', 'setupvalue', 'type']) {
  const key = `lua_${name}`
  lua[key] = (L, ...args) => L.w[key](L.ptr, ...args)
}
for (const key of ['lua_setfield', 'lua_getfield']) {
  lua[key] = (L, i, bytes) => withString(L, bytes, p => L.w[key](L.ptr, i, p))
}
for (const key of ['lua_setglobal', 'lua_getglobal']) {
  lua[key] = (L, bytes) => withString(L, bytes, p => L.w[key](L.ptr, p))
}

export const lauxlib = {
  luaL_newstate: newState,
  luaL_checknumber: (L, i) => L.w.luaL_checknumber(L.ptr, i),
  luaL_typename(L, i) {
    const p = L.w.lua_typename(L.ptr, L.w.lua_type(L.ptr, i))
    const bytes = new Uint8Array(L.w.memory.buffer)
    return bytes.slice(p, bytes.indexOf(0, p))
  },
  luaL_ref: (L, i) => L.w.luaL_ref(L.ptr, i),
  luaL_unref: (L, i, ref) => L.w.luaL_unref(L.ptr, i, ref),
  luaL_newmetatable: (L, s) => withString(L, s, p => L.w.luaL_newmetatable(L.ptr, p)),
  luaL_getmetatable: (L, s) => lua.lua_getfield(L, REGISTRY, s),
  luaL_setmetatable: (L, s) => withString(L, s, p => L.w.luaL_setmetatable(L.ptr, p)),
  luaL_loadbuffer: (L, src, n, name) => withString(L, src, p => withString(L, name, q => L.w.qx_load(L.ptr, p, n, q))),
  luaL_loadstring: (L, src) => lauxlib.luaL_loadbuffer(L, src, src.length, to_luastring('=(sandbox)')),
  luaL_error(L, msg, ...args) {
    const bytes = args.length ? to_luastring(to_jsstring(msg).replace(/%s/g, () => to_jsstring(args.shift()))) : msg
    return withString(L, bytes, p => L.w.qx_error(L.ptr, p))
  },
}
export const lualib = { luaL_openlibs: L => L.w.qx_openlibs(L.ptr) }

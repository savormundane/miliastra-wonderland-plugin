import { lua, lauxlib, lualib, to_luastring, checkStack, withLuaStack } from '../wasm/index.js'
import { installStandardLibrary } from './stdlib.js'
export { withLuaScope } from '../wasm/index.js'

const LUA_TNIL = lua.LUA_TNIL
const LUA_TBOOLEAN = lua.LUA_TBOOLEAN
const LUA_TNUMBER = lua.LUA_TNUMBER
const LUA_TSTRING = lua.LUA_TSTRING
const LUA_TTABLE = lua.LUA_TTABLE
const LUA_TFUNCTION = lua.LUA_TFUNCTION
const LUA_TUSERDATA = lua.LUA_TUSERDATA
const LUA_OK = lua.LUA_OK

const HOST = new WeakMap()
export const LUA_TABLE_ENTRIES = Symbol('luaTableEntries')
export const SCRIPT_HOST_KEY = { __scriptHostKey: true }

function sl(s) {
  return to_luastring(String(s))
}

export function attachHost(ud, obj) {
  HOST.set(ud, obj)
}

export function hostOf(ud) {
  return HOST.get(ud)
}

// Carries Lua's float subtype even when the numeric value is integral.
export class LuaFloat {
  constructor(value) {
    this.value = value
  }
}

// Default credentials have fresh identity on each device read (CRED73B).
class PlayerCredential {
  get typeofName() { return 'PlayerCredential' }
}

// Project JSON uses string object keys and has no integer/float distinction.
// Restore those types only for data with an explicit server declaration.
export function customVariableValue(value, spec, type = spec?.type) {
  if (value == null || !type) return value
  if (type === 'PlayerCredential') return new PlayerCredential()
  if (type === 'Float') return new LuaFloat(value)
  if (type.endsWith('List')) return value.map(item => customVariableValue(item, spec, type.slice(0, -4)))
  if (type === 'Dict') {
    const entries = Object.entries(value).map(([key, item]) => [
      spec.keyType === 'PlayerCredential' ? new PlayerCredential() : spec.keyType === 'String' ? key : Number(key),
      customVariableValue(item, spec, spec.valueType),
    ])
    return { [LUA_TABLE_ENTRIES]: entries }
  }
  if (type === 'Struct') {
    return { [LUA_TABLE_ENTRIES]: spec.fields.map(field => [field.name, customVariableValue(value[field.name], field)]) }
  }
  if (type === 'Vector3') return { x: new LuaFloat(value.x), y: new LuaFloat(value.y), z: new LuaFloat(value.z) }
  return value
}

export function pushValue(L, runtime, value, depth = 0) {
  if (depth > 128) throw new RangeError('Lua host value is cyclic or nested too deeply')
  if (depth && depth % 4 === 0) checkStack(L, 16)
  if (value instanceof PlayerCredential) {
    attachHost(lua.lua_newuserdata(L, 0), value)
    lauxlib.luaL_setmetatable(L, sl('PlayerCredential'))
    return
  }
  if (value instanceof LuaFloat) {
    lua.lua_pushnumber(L, value.value)
    return
  }
  if (value === undefined || value === null) {
    lua.lua_pushnil(L)
    return
  }
  const t = typeof value
  if (t === 'boolean') {
    lua.lua_pushboolean(L, value)
    return
  }
  if (t === 'bigint') {
    if (BigInt.asIntN(64, value) !== value) throw new RangeError('integer is outside the signed 64-bit range')
    lua.lua_pushinteger(L, value)
    return
  }
  if (Number.isSafeInteger(value)) {
    lua.lua_pushinteger(L, value)
    return
  }
  if (t === 'number') {
    lua.lua_pushnumber(L, value)
    return
  }
  if (t === 'string') {
    lua.lua_pushstring(L, sl(value))
    return
  }
  if (t === 'function') {
    pushJsFunction(L, runtime, value)
    return
  }
  if (value && value[LUA_TABLE_ENTRIES]) {
    const entries = value[LUA_TABLE_ENTRIES]
    lua.lua_createtable(L, Array.isArray(value) ? value.length : 0, entries.length)
    for (const [key, entryValue] of entries) {
      pushValue(L, runtime, key, depth + 1)
      pushValue(L, runtime, entryValue, depth + 1)
      lua.lua_settable(L, -3)
    }
    return
  }
  if (Array.isArray(value)) {
    lua.lua_createtable(L, value.length, 0)
    for (let i = 0; i < value.length; i++) {
      pushValue(L, runtime, value[i], depth + 1)
      lua.lua_rawseti(L, -2, i + 1)
    }
    return
  }
  if (value && value.__kind === 'EnumItem') {
    runtime.pushEnumItem(L, value)
    return
  }
  if (value && value.__kind === 'CursorEventData') {
    runtime.pushCursor(L, value)
    return
  }
  if (value && value.__kind === 'Script') {
    runtime.pushScript(L, value)
    return
  }
  if (value && value.typeofName) {
    runtime.pushControl(L, value)
    return
  }
  if (value && value.__kind === 'ServerSignal') {
    runtime.pushSignal(L, value)
    return
  }
  if (value && (value.SetEase || value.Append)) {
    runtime.pushTween(L, value)
    return
  }
  if (t === 'object') {
    lua.lua_createtable(L, 0, Object.keys(value).length)
    for (const [k, v] of Object.entries(value)) {
      pushValue(L, runtime, v, depth + 1)
      lua.lua_setfield(L, -2, sl(k))
    }
    return
  }
  lua.lua_pushnil(L)
}

export function luaString(L, idx) {
  const s = lua.lua_tostring(L, idx)
  if (s !== null) return s
  const type = lua.lua_type(L, idx)
  return type <= LUA_TNIL ? '' : `lua_type=${type}`
}

export function hostFromLua(L, idx) {
  idx = lua.lua_absindex(L, idx)
  const tp = lua.lua_type(L, idx)
  if (tp === LUA_TUSERDATA) return hostOf(lua.lua_touserdata(L, idx))
  if (tp === LUA_TTABLE) {
    lua.lua_pushlightuserdata(L, SCRIPT_HOST_KEY)
    lua.lua_rawget(L, idx)
    const ud = lua.lua_type(L, -1) === LUA_TUSERDATA ? lua.lua_touserdata(L, -1) : null
    lua.lua_pop(L, 1)
    return ud ? hostOf(ud) : null
  }
  return null
}

export function toJs(L, runtime, idx, preserveFloats = false, parents) {
  idx = lua.lua_absindex(L, idx)
  const tp = lua.lua_type(L, idx)
  if (tp === LUA_TNIL) return null
  if (tp === LUA_TBOOLEAN) return !!lua.lua_toboolean(L, idx)
  if (tp === LUA_TNUMBER) {
    if (lua.lua_isinteger(L, idx)) return lua.lua_tointeger(L, idx)
    const value = lua.lua_tonumber(L, idx)
    return preserveFloats ? new LuaFloat(value) : value
  }
  if (tp === LUA_TSTRING) return luaString(L, idx)
  if (tp === LUA_TUSERDATA) {
    const ud = lua.lua_touserdata(L, idx)
    return hostOf(ud) ?? ud
  }
  if (tp === LUA_TFUNCTION) {
    return internLuaFunction(L, runtime, idx)
  }
  if (tp === LUA_TTABLE) {
    checkStack(L, 4)
    const host = hostFromLua(L, idx)
    if (host) return host
    // Native require and same-state Invoke keep cycles in Lua. The host value
    // format has no backreferences, so reject them before overflowing the C stack.
    parents ??= new Set()
    const ptr = lua.lua_topointer(L, idx)
    if (parents.has(ptr) || parents.size >= 128) throw new RangeError('Lua host value is cyclic or nested too deeply')
    parents.add(ptr)
    const entries = []
    lua.lua_pushnil(L)
    while (lua.lua_next(L, idx) !== 0) {
      const k = toJs(L, runtime, -2, false, parents)
      const v = toJs(L, runtime, -1, preserveFloats, parents)
      entries.push([k, v])
      lua.lua_pop(L, 1)
    }
    parents.delete(ptr)
    const numeric = new Map(entries.filter(([key]) => Number.isInteger(key) && key >= 1))
    let sequenceLength = 0
    while (numeric.has(sequenceLength + 1)) sequenceLength += 1
    // Cross-script tables are rebuilt from entries. A sparse integer key must
    // not force Lua to preallocate a large array when the value is pushed back.
    const value = sequenceLength > 0 && (!preserveFloats || sequenceLength === entries.length) ? [] : {}
    for (const [key, entryValue] of entries) {
      if (Array.isArray(value) && Number.isInteger(key) && key >= 1) value[key - 1] = entryValue
      else if (typeof key === 'string' || typeof key === 'number') value[key] = entryValue
    }
    Object.defineProperty(value, LUA_TABLE_ENTRIES, { value: entries })
    return value
  }
  return null
}

function internLuaFunction(L, runtime, idx) {
  if (!runtime.luaFunctions) runtime.luaFunctions = new Map()
  // The same native function can be retained by independently destroyed scripts.
  const key = `${L.scopeId}:${lua.lua_topointer(L, idx)}`
  if (runtime.luaFunctions.has(key)) return runtime.luaFunctions.get(key)
  lua.lua_pushvalue(L, idx)
  const ref = lauxlib.luaL_ref(L, lua.LUA_REGISTRYINDEX)
  const fn = wrapLuaFunction(L, runtime, ref)
  runtime.luaFunctions.set(key, fn)
  return fn
}

function wrapLuaFunction(L, runtime, ref) {
  const fn = (...args) => {
    if (L.closing) return // A different control may still hold this listener.
    if (fn.__luaRef == null) throw new Error('attempt to call a released Lua callback')
    return withLuaStack(L, top => {
      lua.lua_rawgeti(L, lua.LUA_REGISTRYINDEX, fn.__luaRef)
      for (const a of args) pushValue(L, runtime, a)
      const status = lua.lua_pcall(L, args.length, lua.LUA_MULTRET, 0)
      if (status !== LUA_OK) throw new Error(luaString(L, -1))
      const results = []
      for (let i = top + 1; i <= lua.lua_gettop(L); i++) results.push(toJs(L, runtime, i))
      if (results.length === 0) return undefined
      if (results.length === 1) return results[0]
      return results
    }, args.length)
  }
  fn.__luaRef = ref
  fn.__luaState = L
  return fn
}

// Interned wrappers are shared by every holder of the same Lua function, so
// the registry ref is released only when the last retained holder lets go.
export function retainLuaFunction(fn) {
  if (fn?.__luaRef != null) fn.__luaHolds = (fn.__luaHolds || 0) + 1
}

export function unrefLuaFunction(runtime, fn) {
  if (!fn || fn.__luaRef == null || !fn.__luaState) return
  if (fn.__luaHolds > 1) {
    fn.__luaHolds -= 1
    return
  }
  const L = fn.__luaState
  if (L.ptr && !L.vm.failed && (!runtime?.luaStates || runtime.luaStates.has(L))) {
    lauxlib.luaL_unref(L, lua.LUA_REGISTRYINDEX, fn.__luaRef)
  }
  fn.__luaRef = null
  fn.__luaState = null
  if (runtime?.luaFunctions) {
    for (const [ptr, cached] of runtime.luaFunctions) {
      if (cached === fn) runtime.luaFunctions.delete(ptr)
    }
  }
}

function pushJsFunction(L, runtime, fn) {
  lua.lua_pushcclosure(L, function cfun(LL) {
    const n = lua.lua_gettop(LL)
    const args = []
    for (let i = 1; i <= n; i++) args.push(toJs(LL, runtime, i))
    const ret = fn(...args)
    if (Array.isArray(ret) && ret.__multi) {
      checkStack(LL, ret.length + 8)
      for (const x of ret) pushValue(LL, runtime, x)
      return ret.length
    }
    if (ret === undefined) return 0
    pushValue(LL, runtime, ret)
    return 1
  }, 0)
}

export {
  lua, lauxlib, lualib, to_luastring, sl,
  LUA_OK, checkStack, withLuaStack,
}

export function closeLuaState(L) {
  lua.lua_close(L)
}

// Rebinding a host-owned name must not run script __newindex outside pcall.
export function setHostGlobal(L, name) {
  if (L.environment != null) lua.lua_rawgeti(L, lua.LUA_REGISTRYINDEX, L.environment)
  else lua.lua_pushglobaltable(L)
  lua.lua_pushstring(L, sl(name))
  lua.lua_pushvalue(L, -3)
  lua.lua_rawset(L, -3)
  lua.lua_pop(L, 2)
}

// Keep user-defined global lookup (including __index) in the protected call.
export function pushGlobalCall(L, name) {
  lua.lua_rawgeti(L, lua.LUA_REGISTRYINDEX, L.globalCall)
  lua.lua_pushstring(L, sl(name))
}

// Copy only the sandbox's library tables, never script arguments or results.
// A private _ENV keeps lifecycle functions, library writes and script local to
// the mount. Capture type before user code can replace it.
export function createScriptEnvironment(L, base) {
  const status = lauxlib.luaL_loadstring(L, sl(`
    local base = ...
    local kind, next, setmeta, getmeta = base.type, base.next, base.setmetatable, base.getmetatable
    local copies = {}
    local function copy(t)
      if kind(t) ~= 'table' then return t end
      if copies[t] then return copies[t] end
      local out = {}
      copies[t] = out
      for k, v in next, t do out[k] = copy(v) end
      return setmeta(out, copy(getmeta(t)))
    end
    local env = copy(base)
    return env, function(name, ...)
      local fn = env[name]
      if kind(fn) == 'function' then return fn(...) end
    end
  `))
  if (status !== LUA_OK) throw new Error(luaString(L, -1))
  lua.lua_rawgeti(L, lua.LUA_REGISTRYINDEX, base)
  if (lua.lua_pcall(L, 1, 2, 0) !== LUA_OK) throw new Error(luaString(L, -1))
  L.globalCall = lauxlib.luaL_ref(L, lua.LUA_REGISTRYINDEX)
  L.environment = lauxlib.luaL_ref(L, lua.LUA_REGISTRYINDEX)
}

export function installSandbox(L) {
  installStandardLibrary(L)
  // The VM gives strings a Lua-style metatable with `__index = string`.
  // The official client keeps string method syntax working, but hides that
  // metatable from the global getmetatable probe. Wrap only that observation;
  // removing the metatable would break real scripts using p:gsub(...).
  const status = lauxlib.luaL_loadstring(L, sl([
    'local nativeGetMetatable = getmetatable',
    'getmetatable = function(value)',
    '  if type(value) == "string" then return nil end',
    '  return nativeGetMetatable(value)',
    'end',
    'local globals, kind = _G, type',
    'return function(name, ...)',
    '  local fn = globals[name]',
    '  if kind(fn) == "function" then return fn(...) end',
    'end',
  ].join('\n')))
  if (status !== LUA_OK || lua.lua_pcall(L, 0, 1, 0) !== LUA_OK) throw new Error(luaString(L, -1))
  L.globalCall = lauxlib.luaL_ref(L, lua.LUA_REGISTRYINDEX)
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('_VERSION'))
  lua.lua_getglobal(L, sl('string'))
  if (!lua.lua_isnil(L, -1)) {
    // The official client keeps the Lua string library, but removes all
    // source/bytecode loading helpers. The VM exposes these by default;
    // leaving them visible makes a probe report capabilities the client does
    // not provide.
    for (const name of ['dump', 'pack', 'unpack']) {
      lua.lua_pushnil(L)
      lua.lua_setfield(L, -2, sl(name))
    }
  }
  lua.lua_pop(L, 1)
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('io'))
  lua.lua_getglobal(L, sl('os'))
  if (!lua.lua_isnil(L, -1)) {
    for (const name of Object.keys({
      execute: 1, getenv: 1, remove: 1, rename: 1, tmpname: 1,
      setlocale: 1, exit: 1,
    })) {
      lua.lua_pushnil(L)
      lua.lua_setfield(L, -2, sl(name))
    }
  }
  lua.lua_pop(L, 1)
  lua.lua_getglobal(L, sl('debug'))
  if (!lua.lua_isnil(L, -1)) {
    lua.lua_getfield(L, -1, sl('traceback'))
    lua.lua_newtable(L)
    lua.lua_pushvalue(L, -2)
    lua.lua_setfield(L, -2, sl('traceback'))
    lua.lua_setglobal(L, sl('debug'))
    lua.lua_pop(L, 2)
  } else {
    lua.lua_pop(L, 1)
  }
  lua.lua_getglobal(L, sl('math'))
  if (!lua.lua_isnil(L, -1)) {
    lua.lua_pushcfunction(L, (LL) => {
      const n = lua.lua_tonumber(LL, 1)
      lua.lua_pushboolean(LL, Number.isNaN(n))
      return 1
    })
    lua.lua_setfield(L, -2, sl('isnan'))
    lua.lua_pushcfunction(L, (LL) => {
      const n = lua.lua_tonumber(LL, 1)
      lua.lua_pushboolean(LL, n === Infinity || n === -Infinity)
      return 1
    })
    lua.lua_setfield(L, -2, sl('isinf'))
  }
  lua.lua_pop(L, 1)
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('package'))
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('load'))
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('loadfile'))
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('dofile'))
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('collectgarbage'))
  lua.lua_pushnil(L)
  lua.lua_setglobal(L, sl('coroutine'))
}

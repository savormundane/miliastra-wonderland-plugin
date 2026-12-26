// Official Lua 5.3.6 in WebAssembly (lua/lua.wasm, built by lua/build.py from lua/host.c) and the few calls the
// runtime needs. Works the same in Node and in a browser: the caller hands over the bytes of lua.wasm.
const T = { NIL: 0, BOOLEAN: 1, LIGHT: 2, NUMBER: 3, STRING: 4, TABLE: 5, FUNCTION: 6, USERDATA: 7, THREAD: 8 };
export const TYPES = T;
const encoder = new TextEncoder(), decoder = new TextDecoder('utf-8');

// A Lua float whose value is a whole number, kept apart from an integer of the same value.
export class Float {
  constructor(value) { this.value = value; }
  valueOf() { return this.value; }
  toJSON() { return this.value; }
}

// A Lua function or table held by the host. `call` runs it protected.
export class Ref {
  constructor(vm, ref, type) { this.vm = vm; this.ref = ref; this.type = type; }
  push() { this.vm.api.lua_rawgeti(this.vm.L, this.vm.registry, BigInt(this.ref)); }
  call(...args) { return this.vm.call(this, args); }
  release() { if (this.ref) this.vm.api.luaL_unref(this.vm.L, this.vm.registry, this.ref); this.ref = 0; }
}

export class LuaError extends Error {}

function wasi(vm) {
  const ok = () => 0;
  return {
    environ_get: ok, environ_sizes_get: (count, size) => { vm.view().setUint32(count, 0, true); vm.view().setUint32(size, 0, true); return 0; },
    clock_time_get: (id, precision, out) => {
      vm.view().setBigUint64(out, BigInt(Math.round((id === 0 ? vm.now() : vm.clock() * 1000) * 1e6)), true);
      return 0;
    },
    fd_close: ok, fd_fdstat_get: () => 8, fd_fdstat_set_flags: ok, fd_prestat_get: () => 8, fd_prestat_dir_name: () => 8,
    fd_read: () => 8, fd_renumber: () => 8, fd_seek: () => 8, path_open: () => 8, path_remove_directory: () => 8,
    path_rename: () => 8, path_unlink_file: () => 8, proc_exit: code => { throw new Error('Lua exited with ' + code); },
    fd_write: (fd, iovs, count, written) => {
      let total = 0;
      for (let i = 0; i < count; i++) total += vm.view().getUint32(iovs + i * 8 + 4, true);
      vm.view().setUint32(written, total, true);
      return 0;
    },
  };
}

export class Lua {
  static async open(bytes, { now = () => Date.now(), clock = () => performance.now() / 1000 } = {}) {
    const vm = new Lua();
    vm.now = now;
    vm.clock = clock;
    const { instance } = await WebAssembly.instantiate(bytes, {
      wasi_snapshot_preview1: wasi(vm),
      host: { call: (L, id) => vm.dispatch(L, id), drop: id => vm.dropped(id), clock: () => vm.clock() },
    });
    vm.api = instance.exports;
    vm.api._initialize();
    vm.L = vm.api.luaL_newstate();
    vm.registry = vm.api.mw_registry();
    vm.api.mw_libraries(vm.L);
    vm.scratch = vm.api.malloc(256);
    return vm;
  }

  constructor() {
    this.functions = [null];
    this.objects = new Map();
    this.ids = new WeakMap();
    this.nextObject = 1;
    this.kinds = new Map();
  }

  view() { return new DataView(this.api.memory.buffer); }
  bytes() { return new Uint8Array(this.api.memory.buffer); }

  // ---- strings ----
  string(index, L = this.L) {
    const size = this.scratch;
    const at = this.api.lua_tolstring(L, index, size);
    if (!at) return null;
    return decoder.decode(this.bytes().subarray(at, at + this.view().getUint32(size, true)));
  }
  withText(text, use) {
    const raw = typeof text === 'string' ? encoder.encode(text) : text;
    const at = this.api.malloc(raw.length + 1);
    try {
      this.bytes().set(raw, at);
      this.bytes()[at + raw.length] = 0;
      return use(at, raw.length);
    } finally { this.api.free(at); }
  }
  pushString(text, L = this.L) { this.withText(String(text), (at, size) => this.api.lua_pushlstring(L, at, size)); }
  setField(index, name, L = this.L) { this.withText(name, at => this.api.lua_setfield(L, index, at)); }
  getField(index, name, L = this.L) { return this.withText(name, at => this.api.lua_getfield(L, index, at)); }
  setGlobal(name, L = this.L) { this.withText(name, at => this.api.lua_setglobal(L, at)); }
  getGlobal(name, L = this.L) { return this.withText(name, at => this.api.lua_getglobal(L, at)); }

  // ---- the stack ----
  top(L = this.L) { return this.api.lua_gettop(L); }
  settop(n, L = this.L) { this.api.lua_settop(L, n); }
  pop(n = 1, L = this.L) { this.api.lua_settop(L, -n - 1); }
  type(index, L = this.L) { return this.api.lua_type(L, index); }
  isInteger(index, L = this.L) { return !!this.api.lua_isinteger(L, index); }
  number(index, L = this.L) { return this.api.lua_tonumberx(L, index, 0); }
  integer(index, L = this.L) {
    const value = this.api.lua_tointegerx(L, index, 0);
    return value >= BigInt(Number.MIN_SAFE_INTEGER) && value <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(value) : value;
  }
  pushInteger(value, L = this.L) { this.api.lua_pushinteger(L, BigInt(typeof value === 'bigint' ? value : Math.trunc(value))); }
  pushNumber(value, L = this.L) { this.api.lua_pushnumber(L, Number(value)); }
  pushBoolean(value, L = this.L) { this.api.lua_pushboolean(L, value ? 1 : 0); }
  pushNil(L = this.L) { this.api.lua_pushnil(L); }

  // Run use() and put the stack back as it was, whatever happens.
  keep(use, L = this.L) {
    const top = this.top(L);
    try { return use(); } finally { this.settop(top, L); }
  }

  // ---- host functions and objects ----
  // A Lua function that calls fn(vm, L) -> the number of results it pushed. Throwing raises a Lua error.
  pushFunction(fn, L = this.L) {
    let id = this.ids.get(fn);
    if (!id) {
      id = this.functions.push(fn) - 1;
      this.ids.set(fn, id);
    }
    this.api.mw_function(L, id);
  }

  dispatch(L, id) {
    try {
      return this.functions[id](this, L);
    } catch (error) {
      if (error instanceof WebAssembly.Exception) throw error;
      this.pushString(error instanceof LuaError || !(error instanceof Error) ? (error.message ?? String(error)) : error.message, L);
      return -1;
    }
  }

  // A kind of host object: describe(name, table) fills its metatable once.
  kind(name, describe) {
    this.kinds.set(name, describe);
  }

  pushObject(object, kind, L = this.L) {
    let id = object.__lua;
    if (!id) {
      id = object.__lua = this.nextObject++;
      this.objects.set(id, object);
    }
    // One userdata for each object while Lua holds it, so that the same control compares equal.
    if (!this.cache) {
      this.api.lua_createtable(L, 0, 0);
      this.api.lua_createtable(L, 0, 1);
      this.pushString('v', L);
      this.setField(-2, '__mode', L);
      this.api.lua_setmetatable(L, -2);
      this.cache = this.api.luaL_ref(L, this.registry);
    }
    this.api.lua_rawgeti(L, this.registry, BigInt(this.cache));
    this.api.lua_rawgeti(L, -1, BigInt(id));
    if (this.type(-1, L) === T.USERDATA) {
      this.api.lua_rotate(L, -2, 1);
      this.pop(1, L);
      return;
    }
    this.pop(1, L);
    this.withText(kind, at => {
      if (this.api.mw_kind(L, at)) {
        const describe = this.kinds.get(kind);
        if (describe) describe(this, L);
      }
      this.pop(1, L);
      this.api.mw_object(L, id, at);
    });
    this.api.lua_pushvalue(L, -1);
    this.api.lua_rawseti(L, -3, BigInt(id));
    this.api.lua_rotate(L, -2, 1);
    this.pop(1, L);
  }

  object(index, L = this.L) {
    const id = this.api.mw_id(L, index);
    return id ? this.objects.get(id) ?? null : null;
  }

  dropped(id) {
    const object = this.objects.get(id);
    if (object?.transient) {
      this.objects.delete(id);
      delete object.__lua;
    }
  }

  // ---- values ----
  ref(index = -1, L = this.L) {
    const type = this.type(index, L);
    this.api.lua_pushvalue(L, index);
    return new Ref(this, this.api.luaL_ref(L, this.registry), type);
  }

  // A Lua value as a JS value. Tables become plain objects or arrays, functions Refs, host objects themselves.
  value(index = -1, L = this.L, seen = new Map()) {
    index = this.api.lua_absindex(L, index);
    switch (this.type(index, L)) {
      case T.NIL: case -1: return null;
      case T.BOOLEAN: return !!this.api.lua_toboolean(L, index);
      case T.NUMBER:
        if (this.isInteger(index, L)) return this.integer(index, L);
        { const n = this.number(index, L); return Number.isInteger(n) ? new Float(n) : n; }
      case T.STRING: return this.string(index, L);
      case T.USERDATA: return this.object(index, L);
      case T.FUNCTION: return this.ref(index, L);
      case T.TABLE: {
        const key = this.api.lua_topointer(L, index);
        if (seen.has(key)) return seen.get(key);
        const entries = [];
        const table = {};
        seen.set(key, table);
        this.api.lua_pushnil(L);
        while (this.api.lua_next(L, index)) {
          const k = this.type(-2, L) === T.STRING ? this.string(-2, L) : this.value(-2, L, seen);
          entries.push([k, this.value(-1, L, seen)]);
          this.pop(1, L);
        }
        const n = entries.length;
        if (n && entries.every(([k]) => typeof k === 'number') && entries.map(([k]) => k).sort((a, b) => a - b).every((k, i) => k === i + 1)) {
          const list = [];
          for (const [k, v] of entries) list[k - 1] = v;
          seen.set(key, list);
          return list;
        }
        for (const [k, v] of entries) table[k instanceof Float ? k.value : k] = v;
        return table;
      }
      default: return null;
    }
  }

  // A JS value onto the stack. Whole numbers go as integers unless wrapped in Float.
  push(value, L = this.L) {
    if (value === null || value === undefined) this.pushNil(L);
    else if (typeof value === 'boolean') this.pushBoolean(value, L);
    else if (typeof value === 'bigint') this.pushInteger(value, L);
    else if (typeof value === 'number') Number.isInteger(value) && Number.isSafeInteger(value) ? this.pushInteger(value, L) : this.pushNumber(value, L);
    else if (value instanceof Float) this.pushNumber(value.value, L);
    else if (typeof value === 'string') this.pushString(value, L);
    else if (value instanceof Ref) value.push();
    else if (typeof value === 'function') this.pushFunction((vm, LL) => {
      const args = [];
      for (let i = 1; i <= vm.top(LL); i++) args.push(vm.value(i, LL));
      const results = [].concat(value(...args) ?? []);
      for (const r of results) vm.push(r, LL);
      return results.length;
    }, L);
    else if (value.__kind) this.pushObject(value, value.__kind, L);
    else if (Array.isArray(value)) {
      this.api.lua_createtable(L, value.length, 0);
      value.forEach((item, i) => { this.push(item, L); this.api.lua_rawseti(L, -2, BigInt(i + 1)); });
    } else {
      this.api.lua_createtable(L, 0, 0);
      for (const [k, v] of Object.entries(value)) {
        /^-?\d+$/.test(k) ? this.pushInteger(Number(k), L) : this.pushString(k, L);
        this.push(v, L);
        this.api.lua_rawset(L, -3);
      }
    }
  }

  // ---- running ----
  load(source, name, L = this.L) {
    return this.withText(String(source).replace(/^\uFEFF/, ''), (at, size) => this.withText(name, chunk => {
      const status = this.api.mw_load(L, at, size, chunk);
      if (status) {
        const message = this.string(-1, L);
        this.pop(1, L);
        throw new LuaError(message);
      }
    }));
  }

  // Call the function below n arguments on the stack. Leaves `results` values, or throws LuaError.
  pcall(n, results = 0, L = this.L) {
    if (this.api.mw_pcall(L, n, results)) {
      const message = this.type(-1, L) === T.STRING || this.type(-1, L) === T.NUMBER ? this.string(-1, L) : describeError(this, L);
      this.pop(1, L);
      throw new LuaError(message);
    }
  }

  call(ref, args, L = this.L) {
    return this.keep(() => {
      const base = this.top(L);
      ref.push();
      for (const arg of args) this.push(arg, L);
      this.pcall(args.length, -1, L);
      const out = [];
      for (let i = base + 1; i <= this.top(L); i++) out.push(this.value(i, L));
      return out;
    }, L);
  }
}

function describeError(vm, L) {
  if (vm.type(-1, L) === T.NIL) return 'nil';
  vm.getGlobal('tostring', L);
  vm.api.lua_pushvalue(L, -2);
  if (vm.api.mw_pcall(L, 1, 1)) { const m = vm.string(-1, L); vm.pop(1, L); return m; }
  const message = vm.string(-1, L);
  vm.pop(1, L);
  return message;
}

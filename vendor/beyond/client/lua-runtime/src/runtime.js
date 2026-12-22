import {
  lua, lauxlib, lualib, to_luastring, sl, checkStack, withLuaStack,
  LUA_OK, LUA_TABLE_ENTRIES, LuaFloat, customVariableValue, pushValue, toJs, attachHost, hostOf, hostFromLua,
  installSandbox, luaString, SCRIPT_HOST_KEY, retainLuaFunction, unrefLuaFunction, closeLuaState,
  setHostGlobal, pushGlobalCall, withLuaScope, createScriptEnvironment,
} from './lua-bridge.js'
import { Control, DEEP_DIRTY_FIELDS, FLOAT32_FIELDS, luaFieldAccess, luaHasMethod, printTree, walk } from './scene.js'
import { Tween, TweenSequence } from './tween.js'
import { packRgba, unpackRgba } from './color.js'
import { buildEnumTree, makeEnumItem, canonicalEnumItem } from './enums.js'

// Control fields the API documents as `integer`; other numeric fields are floats.
const INTEGER_FIELDS = new Set(['id', 'Id', 'prefabIndex', 'imageId', 'fontSize', 'minimumFontSize', 'clickAudioId',
  'itemCount', 'itemPrefabIndex', 'animationId', 'referencedPrefabIndex'])
const COLOR_FIELDS = new Set(['imageColor', 'fontColor', 'bgColor', 'outlineColor'])
const BOOLEAN_FIELDS = new Set(['showCursor', 'canControllerFocus', 'interactable', 'raycastTarget', 'showScrollBar',
  'isolateNavigation', 'disableCursorEventPassthrough', 'disableKeyEventPassthrough', 'enableOutline', 'adaptiveFontSize',
  'enableMask', 'enableSoftEdge', 'reverseMaskArea', 'playSoundEffect'])
const TWEEN_FIELDS = new Set([
  'anchoredPositionX', 'anchoredPositionY', 'sizeDeltaX', 'sizeDeltaY', 'anchorMinX', 'anchorMinY', 'anchorMaxX', 'anchorMaxY',
  'pivotX', 'pivotY', 'localScaleX', 'localScaleY', 'localScaleZ', 'localRotationX', 'localRotationY', 'localRotationZ',
  'softEdgeWidthX', 'softEdgeWidthY', 'horizontalSoftRange', 'verticalSoftRange', 'fillAmount', 'scrollProgress',
  'fontSize', 'minimumFontSize', ...COLOR_FIELDS,
])
const ENUM_FIELDS = {
  keyboardKeyCode: 'KeyboardKeyCode',
  controllerKeyCode: 'ControllerKeyCode',
  horizontalAlignment: 'TextHorizontalAlignment',
  verticalAlignment: 'TextVerticalAlignment',
  imageSource: 'ImageSource',
  imageType: 'ImageType',
  fillType: 'ImageFillType',
  fillHorizontalType: 'ImageFillHorizontalType',
  fillVerticalType: 'ImageFillVerticalType',
  fillRadial90Type: 'ImageFillRadial90Type',
  fillRadialType: 'ImageFillRadialType',
  softEdgeMode: 'ImageMaskSoftEdgeMode',
  layer: 'UIAnimationLayer',
  scrollDirection: 'ScrollDirection',
  layoutConstraint: 'ScrollLayoutConstraint',
}

const LUA_REGISTRYINDEX = lua.LUA_REGISTRYINDEX
const LUA_MULTRET = lua.LUA_MULTRET

// `game` is a table of dot-call functions. A colon call adds an implicit
// first argument, which the official runtime rejects even for getters.
const GAME_ARG_COUNTS = Object.freeze({
  InstantiateClientUIControl: 2, DestroyClientUIControl: 1,
  GetClientUIControl: 1, FindClientUIRoot: 1, GetClientUIRoots: 0,
  GetUICanvasSize: 0, GetCursorUIPos: 0, GetDevice: 0,
  SetControllerFocus: 1, GetControllerFocus: 0,
  GetControllerLeftStickAxis: 0, GetControllerRightStickAxis: 0,
  Tween: 3, TweenSequence: 0, ServerSignal: 1,
  GetGlobalCustomVariableValue: 2,
  PauseLevelTime: 1, IsLevelTimePaused: 0,
  PlayAudio2D: 1, StopAudio: 1, IsAudioAlive: 1,
  GetLanguageType: 0, GetStageMode: 0, IsTestPlay: 0, GetText: 1,
  PrintClientUITree: 0,
})

function enumName(v) {
  if (v == null) return ''
  if (typeof v === 'string') return v
  return v.Name || v.FullName || String(v)
}

// Check Lua arguments at the Add* call, before an invalid parameter can enter
// a signal (including legacy projects without a server signal declaration).
function signalValue(type, value, label) {
  if (type === 'PlayerCredential' || type === 'PlayerCredentialList') throw new Error('Player credentials are not supported.')
  if (type.endsWith('List')) {
    const entries = value?.[LUA_TABLE_ENTRIES]
    if (entries && entries.some(([key]) => !Number.isInteger(key) || key < 1 || key > entries.length)) throw new Error(`${label}: expected ${type}`)
    if (value && Object.getPrototypeOf(value) === Object.prototype && !Object.keys(value).length) return []
    if (!Array.isArray(value) || Object.keys(value).length !== value.length) throw new Error(`${label}: expected ${type}`)
    return value.map((item, i) => signalValue(type.slice(0, -4), item, `${label}[${i + 1}]`))
  }
  if (type === 'Int' && value !== null && typeof value === 'object') throw new Error(`${label} (number expected, got table)`)
  // SIGNAL73 loopback: fractional Int/IntList entries arrive as zero, not
  // truncated. Keep valid integers (including wide Lua integers) untouched.
  if (type === 'Int' && Number.isFinite(value) && !Number.isInteger(value)) value = 0
  if (type === 'Vector3' && value?.[LUA_TABLE_ENTRIES] && !Array.isArray(value)) {
    value = { x: 0, y: 0, z: 0, ...value }
  }
  const valid = type === 'Bool' ? typeof value === 'boolean'
    : type === 'String' ? typeof value === 'string'
      : type === 'Vector3' ? ['x', 'y', 'z'].every(key => Number.isFinite(value?.[key]))
        : type === 'Float' ? Number.isFinite(value) : Number.isSafeInteger(value) || typeof value === 'bigint'
  if (!valid) throw new Error(`${label}: expected ${type}`)
  return type === 'Vector3' ? { x: value.x, y: value.y, z: value.z } : value
}

export class LuaRuntime {
  constructor(options = {}) {
    this.canvasWidth = options.canvasWidth ?? 1600
    this.canvasHeight = options.canvasHeight ?? 900
    this.device = options.device ?? 'KeyboardAndMouse'
    this.language = options.language ?? 'LanguageChs'
    this.stageMode = options.stageMode ?? 'Beyond'
    this.testPlay = options.testPlay !== false
    const canSelectImageType = options.canSelectImageType
    this.imageTypeAccess = options.imageTypeAccess || ((id, source) => canSelectImageType?.call(this, id, source) ? 'rw' : null)
    this.clock = { time: 0, levelTime: 0, paused: false, frame: 0 }
    this.logs = []
    this.mountErrors = []
    this.tweens = new Set()
    this.sequences = new Set()
    // Tweens and sequences update together in Play order (device TWSEM v1).
    this.animations = new Set()
    this.audios = new Map()
    this.nextAudioId = 1
    this.audioDuration = options.audioDuration || (() => null)
    this.audioHistory = []
    this.audioWarnings = new Set()
    this.audioRevision = 0
    this._nextControlId = 1
    this._playRemoved = []
    this._nextScriptMappingId = 1
    this.lifecyclePhase = 'idle'
    this.controlsById = new Map()
    this.roots = []
    this.templates = new Map()
    this.scriptFiles = new Map()
    this.requireAliases = new Map()
    // Each mount owns a module cache in the player's shared VM.
    this.requireCache = new Map()
    this.moduleBaseEnvironment = null
    this.luaFunctions = new Map()
    this.mountedScripts = []
    this.serverVars = {
      Level: Object.create(null),
      PlayerSelf: Object.create(null),
      AvatarSelf: Object.create(null),
    }
    this.serverBridge = null
    this.varHandlers = []
    this.signalHandlers = []
    this.cursor = { x: 0, y: 0 }
    this.focus = null
    this.stick = { left: [0, 0], right: [0, 0] }
    this.enumTree = buildEnumTree()
    this.enumRefs = new Map()
    this.luaStates = new Set()
    this.L = null
  }

  nextControlId() {
    const id = this._nextControlId
    this._nextControlId += 1
    return id
  }

  resolveScriptMappingId(value) {
    const id = Number(value)
    if (Number.isSafeInteger(id) && id > 0) {
      this._nextScriptMappingId = Math.max(this._nextScriptMappingId, id + 1)
      return id
    }
    const generated = this._nextScriptMappingId
    this._nextScriptMappingId += 1
    return generated
  }

  retainLuaCallback(fn) {
    retainLuaFunction(fn)
  }

  unrefLuaCallback(fn) {
    unrefLuaFunction(this, fn)
  }

  log(level, ...args) {
    const text = args.map((a) => {
      if (a === null || a === undefined) return 'nil'
      if (typeof a === 'object' && a !== null && a.__kind === 'EnumItem') return a.Name
      return String(a)
    }).join('\t')
    this.logs.push({ level, text, time: this.clock.time })
    if (this.logs.length > 1000) this.logs.shift()
  }

  safeCall(fn, ...args) {
    try {
      return fn(...args)
    } catch (err) {
      if (err instanceof WebAssembly.RuntimeError) throw err
      this.log('lua-error', err && err.message ? err.message : String(err))
    }
  }

  scriptCanRun(script) {
    if (!script?.alive || !script.enabled) return false
    const object = script.object
    return !object || (object.alive && object.activeInHierarchy)
  }

  listenerCanRun(fn) {
    const owner = fn.__luaState?.owner
    return !owner || this.scriptCanRun(owner)
  }

  cursorEventsEnabled(control) {
    for (let current = control; current; current = current.parent) {
      if (current.kind === 'container' && current.showCursor === true) return true
    }
    return false
  }

  registerTemplate(prefabIndex, spec) {
    this.templates.set(Number(prefabIndex), spec)
  }

  registerScriptFile(path, source) {
    const key = this.normalizeRequirePath(path)
    this.scriptFiles.set(key, source)
    // DSH 导入文件统一放在虚拟 default_import_file 根下，避免与运行时内建模块混名。
    // 保留裸路径是旧存档兼容层；新脚本应显式 require("default_import_file/<映射路径>")。
    if (!key.startsWith('default_import_file/')) {
      this.requireAliases.set(`default_import_file/${key}`, key)
    }
  }

  normalizeRequirePath(path) {
    let p = String(path).replace(/\\/g, '/')
    if (p.endsWith('.lua')) p = p.slice(0, -4)
    // After stripping .lua, convert any remaining dots to slashes so a Lua
    // require like 'scripts.lib.PrimitiveShapes' resolves the same key as
    // the registered path 'scripts/lib/PrimitiveShapes'.
    p = p.replace(/\./g, '/')
    return p
  }

  addRoot(spec) {
    const root = spec instanceof Control ? spec : new Control(this, spec)
    this.roots.push(root)
    walk(root, (c) => this.controlsById.set(c.Id, c))
    // JOINT73L: the new root is not enumerated during its initial OnStart.
    root._mounting = true
    try { this.mountSpecScripts(spec, root) }
    finally { root._mounting = false }
    return root
  }

  mountSpecScripts(spec, control) {
    if (spec instanceof Control) return
    const hasScripts = (node) => (node.scripts?.length || 0) > 0 || (node.children || []).some(hasScripts)
    if (!spec || !hasScripts(spec)) return
    const savedPhase = this.lifecyclePhase
    try {
      // Bind by original object, not by the index remaining after a parent's
      // OnStart has inserted, removed or reordered siblings.
      const mounts = []
      const collect = (node, target) => {
        if (node.scripts?.length) mounts.push([node, target])
        for (const [i, child] of (node.children || []).entries()) collect(child, target.children[i])
      }
      collect(spec, control)
      for (const [node, target] of mounts) {
        for (const script of node.scripts || []) {
          if (!target.alive) break
          try {
            this.mountScript({
              path: script.path,
              source: script.source,
              control: target,
              params: script.params,
              scriptMappingId: script.scriptMappingId,
            })
          } catch (err) {
            if (err instanceof WebAssembly.RuntimeError) throw err
            const message = err && err.message ? err.message : String(err)
            this.mountErrors.push(message)
            this.log('lua-error', message)
          }
        }
      }
    } finally {
      this.lifecyclePhase = savedPhase
    }
  }

  makeCursorEventData({
    x = 0,
    y = 0,
    pressX = x,
    pressY = y,
    deltaX = x - pressX,
    deltaY = y - pressY,
    dragging = false,
    touchId = -1,
  } = {}) {
    const self = this
    return {
      __kind: 'CursorEventData',
      typeofName: 'CursorEventData',
      dragging,
      touchId,
      x,
      y,
      pressX,
      pressY,
      GetUIPos() {
        return [x, y]
      },
      GetPressUIPos() {
        return [pressX, pressY]
      },
      GetUIPosDelta() {
        return [deltaX, deltaY]
      },
    }
  }

  boot() {
    const L = this.newLuaThread()
    this.L = L
  }

  installGlobals(L) {
    const rt = this
    lua.lua_pushcfunction(L, (LL) => {
      const n = lua.lua_gettop(LL)
      const args = []
      for (let i = 1; i <= n; i++) args.push(toJs(LL, rt, i))
      rt.log('info', ...args)
      return 0
    })
    lua.lua_setglobal(L, sl('print'))

    lua.lua_pushcfunction(L, (LL) => {
      const n = lua.lua_gettop(LL)
      const args = []
      for (let i = 1; i <= n; i++) args.push(toJs(LL, rt, i))
      rt.log('error', ...args)
      return 0
    })
    lua.lua_setglobal(L, sl('printerr'))

    lua.lua_pushcfunction(L, (LL) => {
      // `toJs` intentionally turns ordinary Lua tables into plain JS values
      // for the host bridge.  Preserve the Lua-facing typeof contract before
      // that conversion: only userdata-backed host objects should report
      // their host type name, while a native Lua table reports "table".
      if (lua.lua_type(LL, 1) === lua.LUA_TTABLE && !hostFromLua(LL, 1)) {
        lua.lua_pushstring(LL, sl('table'))
        return 1
      }
      const v = toJs(LL, rt, 1)
      lua.lua_pushstring(LL, sl(rt.typeofOf(v)))
      return 1
    })
    lua.lua_setglobal(L, sl('typeof'))

    this.pushColorLib(L)
    this.pushEnumLib(L)
    this.pushGameLib(L)

    lua.lua_pushcfunction(L, (LL) => rt.luaRequire(LL))
    lua.lua_setglobal(L, sl('require'))
  }

  typeofOf(v) {
    if (v == null) return 'nil'
    if (v.__kind === 'Script') return 'Script'
    if (v.__kind === 'EnumItem') return 'EnumItem'
    if (v.__kind === 'CursorEventData') return 'CursorEventData'
    if (v.__kind === 'ServerSignal') return 'ServerSignal'
    if (v instanceof TweenSequence) return 'TweenSequence'
    if (v instanceof Tween) return 'Tween'
    if (v.typeofName) return v.typeofName
    if (typeof v === 'number' || typeof v === 'bigint') return 'number'
    if (typeof v === 'string') return 'string'
    if (typeof v === 'boolean') return 'boolean'
    return typeof v
  }

  pushColorLib(L) {
    lua.lua_newtable(L)
    lua.lua_pushcfunction(L, (LL) => {
      lua.lua_pushinteger(LL, packRgba(lua.lua_tonumber(LL, 1), lua.lua_tonumber(LL, 2), lua.lua_tonumber(LL, 3), 255))
      return 1
    })
    lua.lua_setfield(L, -2, sl('FromRGB'))
    lua.lua_pushcfunction(L, (LL) => {
      const a = lua.lua_isnoneornil(LL, 4) ? 255 : lua.lua_tonumber(LL, 4)
      lua.lua_pushinteger(LL, packRgba(lua.lua_tonumber(LL, 1), lua.lua_tonumber(LL, 2), lua.lua_tonumber(LL, 3), a))
      return 1
    })
    lua.lua_setfield(L, -2, sl('FromRGBA'))
    lua.lua_pushcfunction(L, (LL) => {
      const packed = lua.lua_isinteger(LL, 1) ? lua.lua_tointeger(LL, 1) : lua.lua_tonumber(LL, 1)
      // Device (TWSEM v1): channels come back as integers.
      for (const channel of unpackRgba(packed)) lua.lua_pushinteger(LL, channel)
      return 4
    })
    lua.lua_setfield(L, -2, sl('ToRGBA'))
    lua.lua_newtable(L)
    lua.lua_pushcfunction(L, (LL) => {
      const r = lua.lua_tonumber(LL, 2)
      const g = lua.lua_tonumber(LL, 3)
      const b = lua.lua_tonumber(LL, 4)
      const a = lua.lua_isnoneornil(LL, 5) ? 255 : lua.lua_tonumber(LL, 5)
      lua.lua_pushinteger(LL, packRgba(r, g, b, a))
      return 1
    })
    lua.lua_setfield(L, -2, sl('__call'))
    lua.lua_setmetatable(L, -2)
    lua.lua_setglobal(L, sl('Color'))
  }

  pushEnumLib(L) {
    lua.lua_newtable(L)
    for (const [type, group] of Object.entries(this.enumTree)) {
      lua.lua_newtable(L)
      for (const [name, item] of Object.entries(group)) {
        this.pushEnumItem(L, item)
        lua.lua_setfield(L, -2, sl(name))
      }
      lua.lua_setfield(L, -2, sl(type))
    }
    lua.lua_setglobal(L, sl('Enum'))
  }

  pushEnumItem(L, item) {
    const cached = this.enumRefs.get(item)
    if (cached != null) {
      lua.lua_rawgeti(L, LUA_REGISTRYINDEX, cached)
      return
    }
    const ud = lua.lua_newuserdata(L, 0)
    attachHost(ud, item)
    lauxlib.luaL_setmetatable(L, sl('EnumItem'))
    lua.lua_pushvalue(L, -1)
    this.enumRefs.set(item, lauxlib.luaL_ref(L, LUA_REGISTRYINDEX))
  }

  pushControl(L, control) {
    // Lua table lookup uses raw identity even when __eq compares host IDs.
    if (control._luaControlRef != null) {
      lua.lua_rawgeti(L, LUA_REGISTRYINDEX, control._luaControlRef)
      return
    }
    const ud = lua.lua_newuserdata(L, 0)
    attachHost(ud, control)
    lauxlib.luaL_setmetatable(L, sl('Control'))
    if (control.alive) {
      lua.lua_pushvalue(L, -1)
      control._luaControlRef = lauxlib.luaL_ref(L, LUA_REGISTRYINDEX)
    }
  }

  pushScript(L, script) {
    // JOINT73D/E: the global and control lookups expose the same Lua table.
    // Registry references belong to the mount, not the caller or mapping ID.
    const owner = script.env?.owner === script ? script.env : null
    if (owner?.scriptRef != null) {
      lua.lua_rawgeti(L, LUA_REGISTRYINDEX, owner.scriptRef)
      return
    }
    lua.lua_newtable(L)
    lua.lua_pushlightuserdata(L, SCRIPT_HOST_KEY)
    const ud = lua.lua_newuserdata(L, 0)
    attachHost(ud, script)
    lua.lua_rawset(L, -3)
    lauxlib.luaL_getmetatable(L, sl('Script'))
    lua.lua_setmetatable(L, -2)
    if (owner) {
      lua.lua_pushvalue(L, -1)
      owner.scriptRef = lauxlib.luaL_ref(L, LUA_REGISTRYINDEX)
    }
  }

  pushTween(L, tw) {
    const ud = lua.lua_newuserdata(L, 0)
    attachHost(ud, tw)
    const mt = tw instanceof TweenSequence ? 'TweenSequence' : 'Tween'
    lauxlib.luaL_setmetatable(L, sl(mt))
  }

  pushSignal(L, sig) {
    const ud = lua.lua_newuserdata(L, 0)
    attachHost(ud, sig)
    lauxlib.luaL_setmetatable(L, sl('ServerSignal'))
  }

  pushCursor(L, data) {
    const ud = lua.lua_newuserdata(L, 0)
    attachHost(ud, data)
    lauxlib.luaL_setmetatable(L, sl('CursorEventData'))
  }

  pushGameLib(L) {
    const rt = this
    lua.lua_newtable(L)
    const methods = {
      InstantiateClientUIControl: (LL) => {
        const prefabIndex = lua.lua_tointeger(LL, 1)
        const parent = hostOf(lua.lua_touserdata(LL, 2))
        const created = rt.instantiate(prefabIndex, parent, rt.lifecyclePhase)
        if (!created) {
          lua.lua_pushnil(LL)
          return 1
        }
        rt.pushControl(LL, created)
        return 1
      },
      DestroyClientUIControl: (LL) => {
        const c = hostOf(lua.lua_touserdata(LL, 1))
        if (!(c instanceof Control) || !c.alive) return lauxlib.luaL_error(LL, sl('DestroyClientUIControl requires a live control'))
        rt.destroyControl(c)
        return 0
      },
      GetClientUIControl: (LL) => {
        const controlId = lua.lua_tointeger(LL, 1)
        const c = rt.controlsById.get(controlId)
        if (!c) lua.lua_pushnil(LL)
        else rt.pushControl(LL, c)
        return 1
      },
      FindClientUIRoot: (LL) => {
        const name = luaString(LL, 1)
        const c = rt.roots.find((r) => !r._mounting && r.name === name)
        if (!c) lua.lua_pushnil(LL)
        else rt.pushControl(LL, c)
        return 1
      },
      GetClientUIRoots: (LL) => {
        const roots = rt.roots.filter(root => !root._mounting)
        lua.lua_createtable(LL, roots.length, 0)
        roots.forEach((r, i) => {
          rt.pushControl(LL, r)
          lua.lua_rawseti(LL, -2, i + 1)
        })
        return 1
      },
      GetUICanvasSize: (LL) => {
        lua.lua_pushnumber(LL, rt.canvasWidth)
        lua.lua_pushnumber(LL, rt.canvasHeight)
        return 2
      },
      GetCursorUIPos: (LL) => {
        lua.lua_pushnumber(LL, rt.cursor.x)
        lua.lua_pushnumber(LL, rt.cursor.y)
        return 2
      },
      GetDevice: (LL) => {
        rt.pushEnumItem(LL, makeEnumItem('Device', rt.device))
        return 1
      },
      SetControllerFocus: (LL) => {
        const target = hostOf(lua.lua_touserdata(LL, 1))
        if (!(target instanceof Control) || !target.alive) return lauxlib.luaL_error(LL, sl('expected a live control'))
        // JOINT73G: keyboard/mouse accepts the call but does not move focus.
        if (rt.device !== 'KeyboardAndMouse') rt.setControllerFocus(target)
        return 0
      },
      GetControllerFocus: (LL) => {
        if (!rt.focus) lua.lua_pushnil(LL)
        else rt.pushControl(LL, rt.focus)
        return 1
      },
      GetControllerLeftStickAxis: (LL) => {
        lua.lua_pushnumber(LL, rt.stick.left[0])
        lua.lua_pushnumber(LL, rt.stick.left[1])
        return 2
      },
      GetControllerRightStickAxis: (LL) => {
        lua.lua_pushnumber(LL, rt.stick.right[0])
        lua.lua_pushnumber(LL, rt.stick.right[1])
        return 2
      },
      Tween: (LL) => {
        const obj = hostOf(lua.lua_touserdata(LL, 1)) || toJs(LL, rt, 1)
        if (lua.lua_type(LL, 2) !== lua.LUA_TTABLE || lua.lua_type(LL, 3) !== lua.LUA_TNUMBER) return lauxlib.luaL_error(LL, sl('Tween requires a field table and duration'))
        const data = toJs(LL, rt, 2)
        if (obj instanceof Control) {
          if (!obj.alive) return lauxlib.luaL_error(LL, sl('Tween target is destroyed'))
          for (const [key, value] of Object.entries(data)) {
            if (!TWEEN_FIELDS.has(key) || luaFieldAccess(obj, key) !== 'rw') return lauxlib.luaL_error(LL, sl('not a tweenable field: %s'), sl(key))
            if (!Number.isFinite(value)) return lauxlib.luaL_error(LL, sl('Tween fields require finite numbers'))
          }
        }
        if (Object.values(data).some(value => typeof value === 'bigint')) {
          return lauxlib.luaL_error(LL, sl('Tween fields require numbers within the host safe integer range'))
        }
        const dur = lua.lua_tonumber(LL, 3)
        if (!Number.isFinite(dur)) return lauxlib.luaL_error(LL, sl('Tween requires a finite duration'))
        const tw = new Tween(rt, obj, data, dur)
        rt.pushTween(LL, tw)
        return 1
      },
      TweenSequence: (LL) => {
        rt.pushTween(LL, new TweenSequence(rt))
        return 1
      },
      ServerSignal: (LL) => {
        const name = luaString(LL, 1)
        rt.pushSignal(LL, rt.makeServerSignal(name))
        return 1
      },
      GetGlobalCustomVariableValue: (LL) => {
        const et = enumName(toJs(LL, rt, 1))
        const name = luaString(LL, 2)
        const value = rt.getVar(et, name)
        pushValue(LL, rt, customVariableValue(value, rt.serverBridge?.getVarSpec?.(et, name)))
        return 1
      },
      PauseLevelTime: (LL) => {
        if (!lua.lua_isboolean(LL, 1)) return lauxlib.luaL_error(LL, sl('PauseLevelTime requires a boolean'))
        if (!(rt.serverBridge?.playerCount > 1)) rt.clock.paused = !!lua.lua_toboolean(LL, 1)
        return 0
      },
      IsLevelTimePaused: (LL) => {
        lua.lua_pushboolean(LL, rt.clock.paused)
        return 1
      },
      PlayAudio2D: (LL) => {
        const id = rt.playAudio(rt.audioInteger(LL))
        lua.lua_pushinteger(LL, id)
        return 1
      },
      StopAudio: (LL) => {
        rt.stopAudio(rt.audioInteger(LL))
        return 0
      },
      IsAudioAlive: (LL) => {
        const a = rt.audios.get(rt.audioInteger(LL))
        lua.lua_pushboolean(LL, !!(a && a.alive))
        return 1
      },
      GetLanguageType: (LL) => {
        rt.pushEnumItem(LL, makeEnumItem('LanguageType', rt.language))
        return 1
      },
      GetStageMode: (LL) => {
        rt.pushEnumItem(LL, makeEnumItem('StageMode', rt.stageMode))
        return 1
      },
      IsTestPlay: (LL) => {
        lua.lua_pushboolean(LL, rt.testPlay)
        return 1
      },
      GetText: (LL) => {
        const id = luaString(LL, 1)
        lua.lua_pushstring(LL, sl(id))
        return 1
      },
      PrintClientUITree: (LL) => {
        for (const r of rt.roots) {
          rt.log('info', printTree(r).join('\n'))
        }
        return 0
      },
    }
    for (const [name, fn] of Object.entries(methods)) {
      const expected = GAME_ARG_COUNTS[name]
      if (expected === undefined) throw new Error(`missing game arity for ${name}`)
      lua.lua_pushcfunction(L, (LL) => {
        const actual = lua.lua_gettop(LL)
        if (actual !== expected) {
          return lauxlib.luaL_error(LL, sl(`bad argument count to '${name}' (${expected} expected, got ${actual})`))
        }
        return fn(LL)
      })
      lua.lua_setfield(L, -2, sl(name))
    }
    lua.lua_setglobal(L, sl('game'))
  }

  makeServerSignal(name) {
    const params = []
    const rt = this
    const add = (type, value, label) => {
      params.push({ type, value: signalValue(type, value, label) })
    }
    return {
      __kind: 'ServerSignal',
      name,
      AddParam(type, value) {
        if (type?.EnumType !== 'ParamType' || rt.enumTree.ParamType[type.Name] !== type) throw new Error('AddParam requires Enum.ParamType')
        add(type.Name, value, "bad argument #3 to 'AddParam'")
      },
      ...Object.fromEntries(Object.keys(rt.enumTree.ParamType).filter(type => !type.startsWith('PlayerCredential'))
        .map(type => [`Add${type}`, value => add(type, value, `bad argument #2 to 'Add${type}'`)])),
      SendSignal() {
        const packed = params.slice()
        if (rt.serverBridge && typeof rt.serverBridge.receiveFromClient === 'function') {
          rt.serverBridge.receiveFromClient(name, packed)
        }
      },
    }
  }

  audioInteger(L) {
    const value = lua.lua_tonumber(L, 1)
    if (lua.lua_type(L, 1) !== lua.LUA_TNUMBER || !Number.isSafeInteger(value)) {
      return lauxlib.luaL_error(L, sl('audio argument must be an integer'))
    }
    return value
  }

  playAudio(audioId) {
    this.audioRevision++
    const instanceId = this.nextAudioId++
    const duration = this.audioDuration(audioId)
    const alive = Number.isFinite(duration) && duration > 0
    const row = { instanceId, audioId, startedAt: this.clock.time, duration: alive ? duration : 0, alive, stopped: false }
    this.audioHistory.push(row)
    if (this.audioHistory.length > 128) this.audioHistory.shift()
    if (alive) {
      // Preview policy: bound simultaneous voices and state, independently of
      // whether a browser is attached. No media/network clocks enter Lua.
      if (this.audios.size >= 128) this.stopAudio(this.audios.keys().next().value)
      this.audios.set(instanceId, row)
    } else if (!this.audioWarnings.has(audioId)) {
      if (this.audioWarnings.size >= 128) this.audioWarnings.delete(this.audioWarnings.values().next().value)
      this.audioWarnings.add(audioId)
      this.log('warn', `当前素材目录中未找到音效 ${audioId}`)
    }
    return instanceId
  }

  stopAudio(instanceId) {
    const row = this.audios.get(instanceId) || this.audioHistory.find(row => row.instanceId === instanceId)
    if (row && !row.stopped) { row.alive = false; row.stopped = true; this.audioRevision++ }
    this.audios.delete(instanceId)
  }

  // A directory lookup can complete after PlayAudio2D. Keep the original
  // instance and logical clock, and never revive explicitly stopped sounds.
  refreshAudioDurations() {
    for (const row of this.audioHistory) {
      if (row.duration || row.stopped) continue
      const duration = this.audioDuration(row.audioId)
      if (!Number.isFinite(duration) || duration <= 0) continue
      row.duration = duration
      this.audioRevision++
      if (this.clock.time + 1e-9 >= row.startedAt + duration || this.audios.size >= 128) continue
      row.alive = true
      this.audios.set(row.instanceId, row)
    }
  }

  audioSnapshot() {
    return { sequence: this.nextAudioId - 1, revision: this.audioRevision,
      active: [...this.audios.values()].map(row => ({ ...row })),
      recent: this.audioHistory.map(row => ({ ...row })) }
  }

  instantiate(prefabIndex, parent, phase) {
    if (phase === 'OnInit' || phase === 'OnDestroy') return null
    const spec = this.templates.get(Number(prefabIndex))
    if (!spec || !parent?.alive || parent._destroying) return null
    const control = new Control(this, {
      ...spec,
      Id: this.nextControlId(),
      authoringId: null,
      prefabIndex: Number(prefabIndex),
    }, true)
    parent.addChild(control)
    // Dynamic instances start above existing siblings. Keep editor/template
    // child lists front-to-back; only raise this new root, before its scripts
    // run so their explicit sibling changes remain authoritative.
    control.SetAsLastSibling()
    walk(control, (child) => this.controlsById.set(child.Id, child))
    this.mountSpecScripts(spec, control)
    return control
  }

  setControllerFocus(target) {
    if (target?.kind === 'grid') {
      if (target._gridFirst > 0 && target._gridItems?.[0]?.canControllerFocus) target.setGridOffset(0)
      const first = target._gridItems?.[0]
      if (first?.canControllerFocus && first.activeInHierarchy) target = first
    }
    if (target === this.focus) return
    const previous = this.focus
    this.focus = target
    this.emitNavigation(previous, 'LostFocus', target)
    this.emitNavigation(target, 'Focus', target)
  }

  emitNavigation(control, event, expectedFocus = control) {
    const listeners = control?.navListeners.get(event) || []
    for (const fn of listeners.slice()) {
      if (!control.alive || this.focus !== expectedFocus) break
      if (control.navListeners.get(event)?.includes(fn) && this.listenerCanRun(fn)) this.safeCall(fn)
    }
  }

  destroyControl(control) {
    if (!control || !control.alive) return
    if (control._destroying) {
      // MODULE74: a parent's OnDestroy may request destruction of a queued
      // child. It stays alive until traversal reaches it; never re-enter it.
      if (!control._tearingDown) return
      throw new Error(`客户端控件生命周期处于创建或销毁时，无法调用DestroyClientUIControl, ID:${control.name}`)
    }
    walk(control, (child) => { child._destroying = true })
    this._destroyControlTree(control)
  }

  _destroyControlTree(control) {
    control._tearingDown = true
    this.releaseControlListeners(control)
    for (const script of control.scripts.slice()) this.unmountScript(script)
    for (const child of control.children.slice()) this._destroyControlTree(child)
    control.alive = false
    if (control._luaControlRef != null) {
      if (this.L && !this.L.vm.failed) lauxlib.luaL_unref(this.L, LUA_REGISTRYINDEX, control._luaControlRef)
      control._luaControlRef = null
    }
    this.scrollControls?.delete(control)
    this.buttonControls?.delete(control)
    this.uiAnimations?.delete(control)
    this._playRemoved.push(control.Id)
    if (control.parent) {
      const parent = control.parent
      const i = parent.children.indexOf(control)
      if (i >= 0) parent.children.splice(i, 1)
      control._parent = null
      parent.markPlayDirty(true)
    } else {
      const rootIndex = this.roots.indexOf(control)
      if (rootIndex >= 0) this.roots.splice(rootIndex, 1)
    }
    this.controlsById.delete(control.Id)
    if (this.focus === control) this.focus = null
    for (const tween of [...this.tweens]) {
      if (tween.object === control) tween.Kill(false)
    }
  }

  releaseControlListeners(control) {
    this.unrefLuaCallback(control._gridCallback)
    control._gridCallback = null
    for (const list of control.cursorListeners.values()) {
      for (const fn of list) this.unrefLuaCallback(fn)
    }
    for (const list of control.keyListeners.values()) {
      for (const fn of list) this.unrefLuaCallback(fn)
    }
    for (const list of control.navListeners.values()) {
      for (const fn of list) this.unrefLuaCallback(fn)
    }
    control.cursorListeners.clear()
    control.keyListeners.clear()
    control.navListeners.clear()
    control.navConfig.clear()
  }

  onControlActiveChanging(control, nextActive) {
    const affected = []
    walk(control, (child) => affected.push({ control: child, was: child.activeInHierarchy }))
    control.active = !!nextActive
    control.markPlayDirty(true)
    for (const item of affected) {
      const now = item.control.activeInHierarchy
      if (item.was === now) continue
      for (const script of item.control.scripts.slice()) {
        this.syncScriptActivation(script)
      }
    }
  }

  bindScriptEnv(script) {
    const L = script.env
    if (!L) return null
    if (L.vm.failed) throw new Error('Lua VM failed, restart play')
    this.pushScript(L, script)
    setHostGlobal(L, 'script')
    return L
  }

  syncScriptActivation(script) {
    // A callback can toggle its own script or an ancestor. Reconcile after
    // it returns, without recursively re-entering the same lifecycle hook.
    const savedPhase = this.lifecyclePhase
    try {
      for (let i = 0; script.alive && !script.unmounting; i++) {
        if (!['running', 'disabled'].includes(script.lifecyclePhase)) return
        const active = this.scriptCanRun(script)
        if (active === (script.lifecyclePhase === 'running')) return
        if (i >= 32) return this.log('lua-error', `${script.path}: recursive OnEnable/OnDisable`)
        const phase = active ? 'OnEnable' : 'OnDisable'
        this.lifecyclePhase = script.lifecyclePhase = phase
        this.bindScriptEnv(script)
        this.callGlobal(script.env, phase)
        if (!script.alive) return
        script.lifecyclePhase = active ? 'running' : 'disabled'
        if (active && !script.started && this.scriptCanRun(script)) {
          script.started = true
          this.lifecyclePhase = script.lifecyclePhase = 'OnStart'
          this.callGlobal(script.env, 'OnStart')
          if (script.alive) script.lifecyclePhase = 'running'
        }
      }
    } finally { this.lifecyclePhase = savedPhase }
  }

  unmountScript(script) {
    if (!script || !script.alive || script.unmounting) return
    script.unmounting = true
    const L = script.env
    const savedPhase = this.lifecyclePhase
    if (L && !L.vm.failed) {
      if (script.lifecyclePhase === 'running') {
        this.lifecyclePhase = 'OnDisable'
        script.lifecyclePhase = 'OnDisable'
        this.bindScriptEnv(script)
        this.callGlobal(L, 'OnDisable')
      }
      this.lifecyclePhase = 'OnDestroy'
      script.lifecyclePhase = 'OnDestroy'
      this.bindScriptEnv(script)
      this.callGlobal(L, 'OnDestroy')
    }
    script.alive = false
    script.lifecyclePhase = 'destroyed'
    this.lifecyclePhase = savedPhase
    this.mountedScripts = this.mountedScripts.filter((item) => item !== script)
    if (script.object) script.object.scripts = script.object.scripts.filter((item) => item !== script)
    this.removeScriptHandlers(script)
    if (L) {
      if (L !== this.L) this.closeTrackedLuaState(L)
    }
    script.env = null
  }

  installMetatables(L) {
    lauxlib.luaL_newmetatable(L, sl('PlayerCredential'))
    lua.lua_pop(L, 1)
    this.mtEnum(L)
    this.mtControl(L)
    this.mtScript(L)
    this.mtTween(L)
    this.mtSeq(L)
    this.mtSignal(L)
    this.mtCursor(L)
  }

  mtIndexNewindex(L, name, getField, setField, methods, hasMethod) {
    lauxlib.luaL_newmetatable(L, sl(name))
    lua.lua_pushcfunction(L, (LL) => {
      const obj = hostFromLua(LL, 1) || hostOf(lua.lua_touserdata(LL, 1))
      const key = luaString(LL, 2)
      if (Object.hasOwn(methods, key) && (!hasMethod || hasMethod(obj, key))) {
        lua.lua_pushcfunction(LL, methods[key])
        return 1
      }
      let v
      try {
        v = getField(obj, key)
      } catch (err) {
        if (err instanceof WebAssembly.RuntimeError) throw err
        return lauxlib.luaL_error(LL, sl(String(err.message || err)))
      }
      if (v === undefined) {
        lua.lua_pushnil(LL)
        return 1
      }
      pushValue(LL, this, v)
      return 1
    })
    lua.lua_setfield(L, -2, sl('__index'))
    lua.lua_pushcfunction(L, (LL) => {
      try {
        const obj = hostFromLua(LL, 1) || hostOf(lua.lua_touserdata(LL, 1))
        const key = luaString(LL, 2)
        const val = toJs(LL, this, 3)
        setField(obj, key, val, LL)
        return 0
      } catch (err) {
        if (err instanceof WebAssembly.RuntimeError) throw err
        lua.lua_pushstring(LL, sl(String(err.message || err)))
        return lua.lua_error(LL)
      }
    })
    lua.lua_setfield(L, -2, sl('__newindex'))
    lua.lua_pushcfunction(L, (LL) => {
      const a = hostFromLua(LL, 1) || hostOf(lua.lua_touserdata(LL, 1))
      const b = hostFromLua(LL, 2) || hostOf(lua.lua_touserdata(LL, 2))
      lua.lua_pushboolean(LL, a === b)
      return 1
    })
    lua.lua_setfield(L, -2, sl('__eq'))
    lua.lua_pop(L, 1)
  }

  method(fn, { allowWideIntegers = false } = {}) {
    const rt = this
    return (LL) => {
      const obj = hostFromLua(LL, 1) || hostOf(lua.lua_touserdata(LL, 1))
      const n = lua.lua_gettop(LL)
      const args = []
      for (let i = 2; i <= n; i++) args.push(toJs(LL, rt, i))
      try {
        if (!allowWideIntegers && args.some(value => typeof value === 'bigint')) {
          throw new RangeError('argument exceeds the host safe integer range')
        }
        const ret = fn(obj, ...args)
        if (ret === obj) {
          lua.lua_pushvalue(LL, 1)
          return 1
        }
        if (ret === undefined) return 0
        if (Array.isArray(ret) && ret.__multi) {
          checkStack(LL, ret.length + 8)
          for (const x of ret) pushValue(LL, rt, x)
          return ret.length
        }
        if (Array.isArray(ret) && !(ret.length && typeof ret[0] === 'object' && ret[0]?.typeofName)) {
          if (ret.__controls) {
            lua.lua_createtable(LL, ret.length, 0)
            ret.forEach((c, i) => {
              rt.pushControl(LL, c)
              lua.lua_rawseti(LL, -2, i + 1)
            })
            return 1
          }
          if (ret.__scripts) {
            lua.lua_createtable(LL, ret.length, 0)
            ret.forEach((s, i) => {
              rt.pushScript(LL, s)
              lua.lua_rawseti(LL, -2, i + 1)
            })
            return 1
          }
          if (typeof ret[0] === 'number' && ret.length <= 4) {
            for (const x of ret) lua.lua_pushnumber(LL, x)
            return ret.length
          }
        }
        pushValue(LL, rt, ret)
        return 1
      } catch (err) {
        if (err instanceof WebAssembly.RuntimeError) throw err
        lua.lua_pushstring(LL, sl(String(err.message || err)))
        return lua.lua_error(LL)
      }
    }
  }

  mtEnum(L) {
    const fields = new Set(['Name', 'FullName', 'EnumType'])
    this.mtIndexNewindex(
      L,
      'EnumItem',
      (obj, key) => (fields.has(key) ? obj[key] : undefined),
      (_obj, key) => {
        throw new Error(`cannot set ${key}, no such field`)
      },
      {},
    )
  }

  mtCursor(L) {
    const fields = new Set(['dragging', 'touchId'])
    this.mtIndexNewindex(
      L,
      'CursorEventData',
      (obj, key) => (fields.has(key) ? obj[key] : undefined),
      (_obj, key) => {
        throw new Error(`cannot set ${key}, no such field`)
      },
      {
        GetUIPos: this.method((o) => o.GetUIPos()),
        GetPressUIPos: this.method((o) => o.GetPressUIPos()),
        GetUIPosDelta: this.method((o) => o.GetUIPosDelta()),
      },
    )
  }

  mtControl(L) {
    const booleanSetter = name => {
      const apply = this.method((o, v) => o[name](v))
      return LL => {
        if (!lua.lua_isboolean(LL, 2)) return lauxlib.luaL_error(LL,
          sl(`bad argument #2 to '${name}' (boolean expected, got %s)`), lauxlib.luaL_typename(LL, 2))
        return apply(LL)
      }
    }
    const vectorSetter = (name, count = 2) => this.method((o, ...args) => {
      if (args.length !== count || !args.every(Number.isFinite)) throw new Error(`${name} requires ${count} finite numbers`)
      o[name](...args)
    })
    const fillSetter = (name, enumType) => this.method((o, direction, amount) => {
      if (direction?.EnumType !== enumType || !Number.isFinite(amount)) throw new Error(`${name} requires Enum.${enumType} and a number`)
      o[name](direction, amount)
    })
    const setSiblingIndex = this.method((o, i) => o.SetSiblingIndex(Math.max(0, Math.min(i, (o.parent?.children.length ?? 1) - 1))))
    const methods = {
      GetChildren: this.method((o) => {
        // Lua enumerates increasing sibling indices, opposite the authoring tree.
        const a = o.GetChildren().reverse()
        a.__controls = true
        return a
      }),
      GetChild: this.method((o, name) => o.GetChild(name)),
      FindChild: this.method((o, path) => o.FindChild(path)),
      SetActive: booleanSetter('SetActive'),
      SetVisible: booleanSetter('SetVisible'),
      GetSiblingIndex: this.method((o) => o.GetSiblingIndex()),
      SetSiblingIndex: LL => lua.lua_isinteger(LL, 2) ? setSiblingIndex(LL) : lauxlib.luaL_error(LL, sl('SetSiblingIndex requires an integer')),
      SetAsFirstSibling: this.method((o) => o.SetAsFirstSibling()),
      SetAsLastSibling: this.method((o) => o.SetAsLastSibling()),
      GetAnchoredPosition: this.method((o) => o.GetAnchoredPosition()),
      SetAnchoredPosition: vectorSetter('SetAnchoredPosition'),
      GetSizeDelta: this.method((o) => o.GetSizeDelta()),
      SetSizeDelta: vectorSetter('SetSizeDelta'),
      GetAnchorMin: this.method((o) => o.GetAnchorMin()),
      SetAnchorMin: vectorSetter('SetAnchorMin'),
      GetAnchorMax: this.method((o) => o.GetAnchorMax()),
      SetAnchorMax: vectorSetter('SetAnchorMax'),
      GetPivot: this.method((o) => o.GetPivot()),
      SetPivot: vectorSetter('SetPivot'),
      GetLocalScale: this.method((o) => o.GetLocalScale()),
      SetLocalScale: vectorSetter('SetLocalScale', 3),
      GetLocalRotation: this.method((o) => o.GetLocalRotation()),
      SetLocalRotation: vectorSetter('SetLocalRotation', 3),
      GetScriptByPath: this.method((o, p) => o.GetScriptByPath(p)),
      GetScript: this.method((o, id) => o.GetScript(id)),
      GetScripts: this.method((o) => {
        const a = o.GetScripts()
        a.__scripts = true
        return a
      }),
      AddCursorEventListener: this.method((o, t, fn) => o.AddCursorEventListener(enumName(t), fn)),
      RemoveCursorEventListener: this.method((o, t, fn) => o.RemoveCursorEventListener(enumName(t), fn)),
      RemoveCursorEventListeners: this.method((o, t) => o.RemoveCursorEventListeners(enumName(t))),
      RemoveAllCursorEventListeners: this.method((o) => o.RemoveAllCursorEventListeners()),
      SimulateCursorClick: this.method((o) => o.SimulateCursorClick()),
      AddKeyEventListener: this.method((o, t, fn) => o.AddKeyEventListener(enumName(t), fn)),
      RemoveKeyEventListener: this.method((o, t, fn) => o.RemoveKeyEventListener(enumName(t), fn)),
      RemoveKeyEventListeners: this.method((o, t) => o.RemoveKeyEventListeners(enumName(t))),
      RemoveAllKeyEventListeners: this.method((o) => o.RemoveAllKeyEventListeners()),
      AddNavigationEventListener: this.method((o, t, fn) => o.AddNavigationEventListener(enumName(t), fn)),
      RemoveNavigationEventListener: this.method((o, t, fn) => o.RemoveNavigationEventListener(enumName(t), fn)),
      RemoveNavigationEventListeners: this.method((o, t) => o.RemoveNavigationEventListeners(enumName(t))),
      RemoveAllNavigationEventListeners: this.method((o) => o.RemoveAllNavigationEventListeners()),
      SetControllerNavigation: this.method((o, d, m, t) => o.SetControllerNavigation(enumName(d), m, t)),
      GetControllerNavigation: this.method((o, d) => o.GetControllerNavigation(enumName(d))),
      SetImage: this.method((o, s, id) => {
        if (s?.EnumType !== 'ImageSource' || !Number.isSafeInteger(id)) throw new Error('SetImage requires Enum.ImageSource and an integer')
        o.SetImage(s, id)
      }),
      SetSoftEdgeWidth: vectorSetter('SetSoftEdgeWidth'),
      SetFillUnused: this.method((o) => o.SetFillUnused()),
      SetFillHorizontal: fillSetter('SetFillHorizontal', 'ImageFillHorizontalType'),
      SetFillVertical: fillSetter('SetFillVertical', 'ImageFillVerticalType'),
      SetFillRadial90: fillSetter('SetFillRadial90', 'ImageFillRadial90Type'),
      SetFillRadial180: fillSetter('SetFillRadial180', 'ImageFillRadialType'),
      SetFillRadial360: fillSetter('SetFillRadial360', 'ImageFillRadialType'),
      PlayAnimation: this.method((o) => o.PlayAnimation()),
      StopAnimation: this.method((o) => o.StopAnimation()),
      RefreshItems: this.method((o, count, callback) => {
        this.retainLuaCallback(callback)
        try { o.RefreshItems(count, callback) } finally { this.unrefLuaCallback(callback) }
      }),
      GetItemIndex: this.method((o, control) => o.GetItemIndex(control)),
      GetItemSize: this.method((o) => o.GetItemSize()),
      GetItemSpacing: this.method((o) => o.GetItemSpacing()),
      GetPadding: this.method((o) => o.GetPadding()),
      ScrollToItemAt: this.method((o, index, align) => o.ScrollToItemAt(index, align)),
      GetContentLength: this.method((o) => new LuaFloat(o.GetContentLength())),
    }
    this.mtIndexNewindex(
      L,
      'Control',
      (obj, key) => {
        if (!luaFieldAccess(obj, key)) return undefined
        // Device (TWALL v1 D1): after destruction only `alive` stays readable.
        if (!obj.alive && key !== 'alive') throw new Error(`attempt to read '${key}' of a destroyed control`)
        const value = obj.luaFieldValue(key)
        const enumType = ENUM_FIELDS[key]
        if (enumType) return canonicalEnumItem(enumType, value)
        // Device (TWSEM/TWALL): number-typed fields read back as floats (137.0),
        // integer-typed fields as integers; packed colors keep their encoding.
        if (typeof value === 'number' && !INTEGER_FIELDS.has(key) && !COLOR_FIELDS.has(key)) return new LuaFloat(value)
        return value
      },
      (obj, key, val, LL) => {
        const access = luaFieldAccess(obj, key)
        if (access === 'rw') {
          if (!obj.alive) throw new Error(`attempt to write '${key}' of a destroyed control`)
          if (typeof val === 'bigint') throw new RangeError(`${key} exceeds the host safe integer range`)
          // Both text control types declare these fields as integer. The device
          // rejects fractional fontSize values (e.g. a scaled badge's 23.56).
          if ((key === 'fontSize' || key === 'minimumFontSize') && !lua.lua_isinteger(LL, 3)) {
            const valueType = val === null ? 'nil' : typeof val
            throw new Error(`bad argument #2 to '${key}' (integer expected, got ${valueType})`)
          }
          const enumType = ENUM_FIELDS[key]
          if (enumType && !['imageType', 'layer'].includes(key) && val?.EnumType !== enumType) {
            throw new Error(`${key} requires Enum.${enumType}`)
          }
          if ((INTEGER_FIELDS.has(key) || COLOR_FIELDS.has(key)) && !Number.isSafeInteger(val)) throw new Error(`${key} requires an integer`)
          if (BOOLEAN_FIELDS.has(key) && typeof val !== 'boolean') throw new Error(`${key} requires a boolean`)
          if (TWEEN_FIELDS.has(key) && !Number.isFinite(val)) throw new Error(`${key} requires a finite number`)
          if (key === 'layer' && (val?.EnumType !== 'UIAnimationLayer' || !['AboveAllControls', 'BelowAllControls'].includes(val.Name))) throw new Error('layer requires Enum.UIAnimationLayer')
          if (key === 'imageType' && (val?.EnumType !== 'ImageType' || !['Basic', 'Stretch'].includes(val.Name))) {
            throw new Error('imageType requires Enum.ImageType.Basic or Stretch')
          }
          if (key === 'parent' && val == null) throw new Error('parent requires a control')
          if (key === 'fontSize' || key === 'minimumFontSize') {
            obj[key] = Math.min(512, Math.max(10, val >>> 0))
          } else if (FLOAT32_FIELDS.has(key)) {
            obj[key] = Math.fround(val)
          } else obj[key] = enumType ? canonicalEnumItem(enumType, val) : val
          if (typeof obj.markPlayDirty === 'function') {
            obj.markPlayDirty(DEEP_DIRTY_FIELDS.has(key))
          }
          return
        }
        throw new Error(`cannot set ${key}, no such field`)
      },
      methods,
      luaHasMethod,
    )
  }

  removeScriptHandlers(script, name, entityType) {
    const remove = handler => {
      if (handler.script !== script || (name !== undefined && handler.name !== name)) return true
      if (entityType !== undefined && handler.entityType !== entityType) return true
      this.unrefLuaCallback(handler.fn)
      return false
    }
    if (name === undefined || entityType === undefined) this.signalHandlers = this.signalHandlers.filter(remove)
    if (name === undefined || entityType !== undefined) this.varHandlers = this.varHandlers.filter(remove)
  }

  mtScript(L) {
    const rt = this
    const fields = new Set(['alive', 'scriptMappingId', 'object', 'path', 'enabled'])
    this.mtIndexNewindex(
      L,
      'Script',
      (obj, key) => (fields.has(key) ? obj[key] : undefined),
      (obj, key, val) => {
        if (key === 'enabled') {
          if (typeof val !== 'boolean') throw new Error('script.enabled requires a boolean')
          if (obj.enabled === val) return
          obj.enabled = val
          rt.syncScriptActivation(obj)
          return
        }
        throw new Error('attempt to modify a readonly table')
      },
      {
        GetParam: this.method((o, name) => (Object.prototype.hasOwnProperty.call(o.params, name) ? o.params[name] : null)),
        Invoke: (LL) => rt.luaInvoke(LL),
        EnableUpdate: this.method((o, v) => {
          if (typeof v !== 'boolean') throw new Error('EnableUpdate requires a boolean')
          o.updateEnabled = v
        }),
        RegisterServerSignalHandler: this.method((o, name, fn) => {
          if (typeof name !== 'string' || typeof fn !== 'function') throw new Error('expected signal name and callback')
          rt.retainLuaCallback(fn)
          rt.signalHandlers.push({ script: o, name, fn })
        }),
        UnregisterServerSignalHandler: this.method((o, name) => {
          if (typeof name !== 'string') throw new Error('expected signal name')
          rt.removeScriptHandlers(o, name)
        }),
        RegisterCustomVariableChangedHandler: this.method((o, et, name, fn) => {
          if (et?.EnumType !== 'CustomVariableEntityType' || typeof name !== 'string' || typeof fn !== 'function') throw new Error('expected entity type, variable name and callback')
          rt.retainLuaCallback(fn)
          rt.varHandlers.push({ script: o, entityType: enumName(et), name, fn })
        }),
        UnregisterCustomVariableChangedHandler: this.method((o, et, name) => {
          if (et?.EnumType !== 'CustomVariableEntityType' || typeof name !== 'string') throw new Error('expected entity type and variable name')
          rt.removeScriptHandlers(o, name, enumName(et))
        }),
      },
    )
  }

  mtTween(L) {
    this.mtIndexNewindex(L, 'Tween', () => undefined, () => {}, {
      SetEase: this.method((o, e) => o.SetEase(e)),
      SetRelative: this.method((o, v) => o.SetRelative(v)),
      Play: this.method((o) => o.Play()),
      Pause: this.method((o) => o.Pause()),
      Resume: this.method((o) => o.Resume()),
      Restart: this.method((o) => { o.Restart() }),
      Complete: this.method((o) => o.Complete()),
      Kill: this.method((o, c) => o.Kill(c)),
      SetOnComplete: this.method((o, fn) => o.SetOnComplete(fn)),
      SetOnStepComplete: this.method((o, fn) => o.SetOnStepComplete(fn)),
      SetLoops: this.method((o, n) => o.SetLoops(n)),
    })
  }

  mtSeq(L) {
    this.mtIndexNewindex(L, 'TweenSequence', () => undefined, () => {}, {
      Append: this.method((o, t) => o.Append(t)),
      AppendInterval: this.method((o, n) => o.AppendInterval(n)),
      AppendCallback: this.method((o, fn) => o.AppendCallback(fn)),
      Join: this.method((o, t) => o.Join(t)),
      Insert: this.method((o, t, tw) => o.Insert(t, tw)),
      InsertCallback: this.method((o, t, fn) => o.InsertCallback(t, fn)),
      Play: this.method((o) => o.Play()),
      Pause: this.method((o) => o.Pause()),
      Resume: this.method((o) => o.Resume()),
      Restart: this.method((o) => { o.Restart() }),
      Complete: this.method((o) => o.Complete()),
      Kill: this.method((o, c) => o.Kill(c)),
      SetOnComplete: this.method((o, fn) => o.SetOnComplete(fn)),
      SetOnStepComplete: this.method((o, fn) => o.SetOnStepComplete(fn)),
      SetLoops: this.method((o, n) => o.SetLoops(n)),
    })
  }

  mtSignal(L) {
    const method = (fn) => this.method(fn, { allowWideIntegers: true })
    this.mtIndexNewindex(L, 'ServerSignal', () => undefined, () => {}, {
      AddParam: method((o, t, v) => o.AddParam(t, v)),
      SendSignal: this.method((o) => o.SendSignal()),
      AddInt: method((o, v) => o.AddInt(v)),
      AddIntList: method((o, v) => o.AddIntList(v)),
      AddFloat: this.method((o, v) => o.AddFloat(v)),
      AddFloatList: this.method((o, v) => o.AddFloatList(v)),
      AddString: this.method((o, v) => o.AddString(v)),
      AddStringList: this.method((o, v) => o.AddStringList(v)),
      AddVector3: this.method((o, v) => o.AddVector3(v)),
      AddVector3List: this.method((o, v) => o.AddVector3List(v)),
      AddBool: this.method((o, v) => o.AddBool(v)),
      AddBoolList: this.method((o, v) => o.AddBoolList(v)),
      AddGuid: method((o, v) => o.AddGuid(v)),
      AddGuidList: method((o, v) => o.AddGuidList(v)),
      AddEntity: method((o, v) => o.AddEntity(v)),
      AddEntityList: method((o, v) => o.AddEntityList(v)),
      AddPrefabId: method((o, v) => o.AddPrefabId(v)),
      AddPrefabIdList: method((o, v) => o.AddPrefabIdList(v)),
      AddConfigId: method((o, v) => o.AddConfigId(v)),
      AddConfigIdList: method((o, v) => o.AddConfigIdList(v)),
    })
  }

  luaRequire(L) {
    const raw = luaString(L, 1)
    const requestedPath = this.normalizeRequirePath(raw)
    const path = this.requireAliases.get(requestedPath) || requestedPath
    const cache = this.requireCache
    const cached = cache.get(path)
    if (cached?.loading) {
      lua.lua_pushstring(L, sl(`failed to load script '${requestedPath}': cyclic require`))
      return lua.lua_error(L)
    }
    if (cached && cached.ref != null) {
      lua.lua_rawgeti(L, LUA_REGISTRYINDEX, cached.ref)
      return 1
    }
    const source = this.scriptFiles.get(path)
    if (source == null) {
      lua.lua_pushstring(L, sl(`failed to load script '${requestedPath}'`))
      return lua.lua_error(L)
    }
    const top = lua.lua_gettop(L)
    cache.set(path, { loading: true })
    try {
      this.loadModule(L, path, source)
      lua.lua_pushvalue(L, -1)
      const ref = lauxlib.luaL_ref(L, LUA_REGISTRYINDEX)
      cache.set(path, { ref })
      return 1
    } catch (err) {
      cache.delete(path)
      if (err instanceof WebAssembly.RuntimeError) throw err
      lua.lua_settop(L, top)
      lua.lua_pushstring(L, sl(`failed to load script '${requestedPath}': ${err.message || err}`))
      return lua.lua_error(L)
    }
  }

  newLuaThread() {
    const L = lauxlib.luaL_newstate(this.L)
    try {
      withLuaStack(L, () => {
        if (this.L) {
          createScriptEnvironment(L, this.moduleBaseEnvironment)
        } else {
          lualib.luaL_openlibs(L)
          installSandbox(L)
          this.installMetatables(L)
          this.installGlobals(L)
          lua.lua_pushglobaltable(L)
          this.copyLuaEnvironment(L, -1)
          this.moduleBaseEnvironment = lauxlib.luaL_ref(L, LUA_REGISTRYINDEX)
        }
      }, 64)
      this.luaStates.add(L)
      return L
    } catch (error) {
      if (error instanceof WebAssembly.RuntimeError) L.vm.failed = true
      closeLuaState(L)
      throw error
    }
  }

  copyLuaEnvironment(L, source) {
    const from = lua.lua_absindex(L, source)
    lua.lua_newtable(L)
    const target = lua.lua_absindex(L, -1)
    lua.lua_pushnil(L)
    while (lua.lua_next(L, from) !== 0) {
      lua.lua_pushvalue(L, -2)
      lua.lua_pushvalue(L, -2)
      lua.lua_rawset(L, target)
      lua.lua_pop(L, 1)
    }
    lua.lua_pushvalue(L, target)
    lua.lua_setfield(L, target, sl('_G'))
  }

  closeTrackedLuaState(L) {
    if (!L || !this.luaStates.has(L)) return
    // An Invoke target may destroy itself before returning its final values.
    // Drop only its registry refs, after its outermost call has unwound.
    if (L.root) L.release = () => this.releaseScriptCaches(L)
    else this.releaseScriptCaches(L)
    this.luaStates.delete(L)
    closeLuaState(L)
  }

  releaseScriptCaches(L) {
    const release = ref => {
      if (L.root && !L.vm.failed && ref != null) lauxlib.luaL_unref(L, LUA_REGISTRYINDEX, ref)
    }
    release(L.environment)
    release(L.scriptRef)
    release(L.globalCall)
    if (!L.root) {
      this.requireCache.clear()
      this.moduleBaseEnvironment = null
    }
    for (const [ptr, fn] of this.luaFunctions) {
      if (fn.__luaState !== L) continue
      release(fn.__luaRef)
      this.luaFunctions.delete(ptr)
    }
  }

  loadModule(L, path, source) {
    const dummy = {
      __kind: 'Script',
      alive: true,
      scriptMappingId: this.resolveScriptMappingId(),
      object: null,
      path,
      enabled: true,
      updateEnabled: false,
      params: {},
      env: L,
      invoke() {
        return undefined
      },
    }
    const src = String(source).replace(/^\uFEFF/, '')
    const buf = to_luastring(src)
    const status = lauxlib.luaL_loadbuffer(L, buf, buf.length, sl(`@${path}`))
    if (status !== LUA_OK) {
      throw new Error(luaString(L, -1))
    }
    const chunk = lua.lua_absindex(L, -1)
    lua.lua_rawgeti(L, LUA_REGISTRYINDEX, this.moduleBaseEnvironment)
    this.copyLuaEnvironment(L, -1)
    lua.lua_remove(L, -2)
    this.pushScript(L, dummy)
    lua.lua_setfield(L, -2, sl('script'))
    lua.lua_setupvalue(L, chunk, 1) // Lua 5.3 chunks' first upvalue is _ENV.
    const call = lua.lua_pcall(L, 0, 1, 0)
    if (call !== LUA_OK) {
      throw new Error(luaString(L, -1))
    }
    // Leave the actual Lua return value on the caller's stack. Its metatable,
    // cycles, closures, upvalues and thread values are part of the value.
  }

  mountScript({ path, source, control, params = {}, scriptMappingId = undefined }) {
    if (!this.L) this.boot()
    const L = this.newLuaThread()
    const rec = {
      __kind: 'Script',
      alive: true,
      scriptMappingId: this.resolveScriptMappingId(scriptMappingId),
      object: control,
      path: this.normalizeRequirePath(path),
      enabled: true,
      updateEnabled: false,
      params,
      env: L,
      lifecyclePhase: 'idle',
    }
    rec.invoke = (name, args, preserveFloats) => this.invokeOn(L, name, args, preserveFloats)
    L.owner = rec
    if (control) control.scripts.push(rec)
    this.mountedScripts.push(rec)
    const savedPhase = this.lifecyclePhase
    try {
      this.bindScriptEnv(rec)
      this.lifecyclePhase = 'OnInit'
      rec.lifecyclePhase = 'OnInit'
      this.runChunk(L, source, path)
      if (!rec.alive) return rec
      const initError = this.callGlobal(L, 'OnInit')
      if (initError) this.mountErrors.push(initError)
      if (!rec.alive) return rec
      // JOINT73K: disabling in Init skips Enable, not the one-time Start.
      const disabledInInit = !rec.enabled
      const initiallyActive = !control || control.activeInHierarchy
      if (!disabledInInit) {
        this.lifecyclePhase = 'OnEnable'
        rec.lifecyclePhase = 'OnEnable'
        const enableError = this.callGlobal(L, 'OnEnable')
        if (enableError) this.mountErrors.push(enableError)
        if (!rec.alive) return rec
        if (!rec.enabled || (initiallyActive && !this.scriptCanRun(rec))) {
          rec.lifecyclePhase = 'running'
          this.lifecyclePhase = savedPhase
          this.syncScriptActivation(rec)
          return rec
        }
      }
      rec.started = true
      this.lifecyclePhase = 'OnStart'
      rec.lifecyclePhase = 'OnStart'
      const startError = this.callGlobal(L, 'OnStart')
      if (startError) this.mountErrors.push(startError)
      if (!rec.alive) return rec
      this.lifecyclePhase = 'running'
      rec.lifecyclePhase = disabledInInit ? 'disabled' : 'running'
      if (disabledInInit || initiallyActive || !rec.enabled) this.syncScriptActivation(rec)
      return rec
    } catch (error) {
      rec.alive = false
      rec.lifecyclePhase = 'failed'
      this.mountedScripts = this.mountedScripts.filter((item) => item !== rec)
      if (control) control.scripts = control.scripts.filter((item) => item !== rec)
      this.removeScriptHandlers(rec)
      this.lifecyclePhase = savedPhase
      if (L && L !== this.L) this.closeTrackedLuaState(L)
      rec.env = null
      throw error
    } finally {
      if (!rec.alive) this.lifecyclePhase = savedPhase
    }
  }

  runChunk(L, source, name) {
    const src = String(source).replace(/^\uFEFF/, '')
    const buf = to_luastring(src)
    withLuaStack(L, () => {
      const status = lauxlib.luaL_loadbuffer(L, buf, buf.length, sl(`@${name}`))
      if (status !== LUA_OK) throw new Error(luaString(L, -1) || `luaL_loadbuffer status ${status}`)
      if (L.environment != null) {
        lua.lua_rawgeti(L, LUA_REGISTRYINDEX, L.environment)
        lua.lua_setupvalue(L, -2, 1)
      }
      const call = lua.lua_pcall(L, 0, 0, 0)
      if (call !== LUA_OK) throw new Error(luaString(L, -1) || `lua_pcall status ${call}`)
    })
  }

  callGlobal(L, name, dt) {
    return withLuaStack(L, () => {
      pushGlobalCall(L, name)
      if (dt !== undefined) lua.lua_pushnumber(L, dt)
      const st = lua.lua_pcall(L, dt === undefined ? 1 : 2, 0, 0)
      if (st !== LUA_OK) {
        const error = `${name}: ${luaString(L, -1)}`
        this.log('lua-error', error)
        return error
      }
      return null
    })
  }

  // TWINV / TWALL: both local and cross-script Invoke preserve Lua identity.
  luaInvoke(LL) {
    const target = hostFromLua(LL, 1)
    if (!target || target.__kind !== 'Script') return lauxlib.luaL_error(LL, sl("bad self to 'Invoke' (Script expected)"))
    if (lua.lua_gettop(LL) < 2 || !lua.lua_isstring(LL, 2)) return lauxlib.luaL_error(LL, sl('Invoke requires a function name'))
    const name = luaString(LL, 2)
    const L = target.env
    if (!L || !target.alive) return lauxlib.luaL_error(LL, sl('attempt to call a destroyed Lua script'))
    if (name == null || L.ptr !== LL.ptr || L.vm !== LL.vm) return 0
    return withLuaScope(L, () => {
      // Invoke is already inside Lua's protected dispatcher. Call the function
      // directly so native errors do not acquire a synthetic sandbox location.
      if (L.environment != null) lua.lua_rawgeti(L, LUA_REGISTRYINDEX, L.environment)
      else lua.lua_pushglobaltable(L)
      lua.lua_getfield(L, -1, sl(name))
      if (!lua.lua_isfunction(L, -1)) return 0
      lua.lua_replace(L, 2)
      lua.lua_pop(L, 1)
      lua.lua_remove(L, 1)
      const st = lua.lua_pcall(L, lua.lua_gettop(L) - 1, LUA_MULTRET, 0)
      if (st !== LUA_OK) return lua.lua_error(L)
      return lua.lua_gettop(L)
    })
  }

  invokeOn(L, name, args, preserveFloats = false) {
    return withLuaStack(L, top => {
      pushGlobalCall(L, name)
      for (const a of args) pushValue(L, this, a)
      const st = lua.lua_pcall(L, args.length + 1, LUA_MULTRET, 0)
      if (st !== LUA_OK) throw new Error(luaString(L, -1))
      const n = lua.lua_gettop(L) - top
      if (n === 0) return undefined
      if (n === 1) return toJs(L, this, -1, preserveFloats)
      const results = []
      for (let i = 1; i <= n; i++) results.push(toJs(L, this, top + i, preserveFloats))
      results.__multi = true
      return results
    }, args.length)
  }

  runScriptPhase(phaseName, dt, scheduled) {
    for (const s of scheduled) {
      if (!s.alive || (s.object && !s.object.activeInHierarchy)) continue
      if (phaseName === 'OnUpdate' && (!s.enabled || !s.updateEnabled)) continue
      const L = this.bindScriptEnv(s)
      if (L) this.callGlobal(L, phaseName, dt)
    }
  }

  step(dt = 1 / 30) {
    if (this.L?.vm.failed) throw new Error('Lua VM failed, restart play')
    if (typeof dt !== 'number' || !Number.isFinite(dt) || dt < 0) {
      throw new TypeError('dt must be a finite non-negative number')
    }
    this.clock.frame++
    this.clock.time += dt
    for (const [id, audio] of this.audios) {
      if (this.clock.time + 1e-9 >= audio.startedAt + audio.duration) { audio.alive = false; this.audios.delete(id); this.audioRevision++ }
    }
    const levelUpdateScheduled = !this.clock.paused
    for (const animation of [...this.animations]) animation.step(dt)
    // JOINT73B: disabling during OnUpdate leaves this frame's level tick queued.
    const scheduled = this.mountedScripts.filter(s => s.updateEnabled && this.scriptCanRun(s))
    this.runScriptPhase('OnUpdate', dt, scheduled)
    if (levelUpdateScheduled) {
      this.clock.levelTime += dt
      this.runScriptPhase('OnLevelUpdate', dt, scheduled)
    }
    for (const grid of [...(this.scrollControls || [])]) {
      if (grid._gridCallback) this.safeCall(() => grid.syncGrid())
    }
  }

  injectKey(typeName) {
    if (this.focus?.activeInHierarchy && this.focus.interactable !== false) {
      if (typeName === 'ControllerMenuConfirmKeyDown') this.emitNavigation(this.focus, 'Confirm')
      if (typeName === 'ControllerMenuBackKeyDown') this.emitNavigation(this.focus, 'Cancel')
    }
    // children[] is kept in editor order: the first sibling is on top.
    // Re-read it for each event so Lua sibling changes affect key priority.
    const blocked = Symbol('key passthrough disabled')
    const dispatch = (control) => {
      if (!control.alive || !control.activeInHierarchy) return false
      const barrier = control.kind === 'container' && control.disableKeyEventPassthrough
      for (const child of [...control.children]) {
        const result = dispatch(child)
        if (result) return barrier ? blocked : result
      }
      // JOINT73G: descendants precede their parent, even when hidden.
      if (control.alive && control.activeInHierarchy && control.keyListeners.has(typeName) && control.emitKey(typeName)) return barrier ? blocked : true
      return barrier ? blocked : false
    }
    for (const root of [...this.roots].reverse()) {
      if (dispatch(root) === blocked) break
    }
  }

  injectCursor(control, typeName, data) {
    const event = data || this.makeCursorEventData({})
    if (Number.isFinite(event.x) && Number.isFinite(event.y)) {
      this.cursor.x = event.x
      this.cursor.y = event.y
    }
    control.emitCursor(typeName, event)
  }

  getVar(entityType, name) {
    if (this.serverBridge && typeof this.serverBridge.getVar === 'function') {
      return this.serverBridge.getVar(entityType, name)
    }
    const bag = this.serverVars[entityType]
    return bag ? bag[name] : undefined
  }

  notifyVarHandlers(entityType, name) {
    for (const h of this.varHandlers.slice()) {
      if (this.scriptCanRun(h.script) && h.entityType === entityType && h.name === name && this.varHandlers.includes(h)) {
        this.safeCall(h.fn, this.enumTree.CustomVariableEntityType[entityType], name)
      }
    }
  }

  setVar(entityType, name, value) {
    if (this.serverBridge && typeof this.serverBridge.setVar === 'function') {
      this.serverBridge.setVar(entityType, name, value)
      return
    }
    const bag = this.serverVars[entityType] || (this.serverVars[entityType] = Object.create(null))
    bag[name] = value
    this.notifyVarHandlers(entityType, name)
  }

  sendClientSignal(name, params, descriptors) {
    // Keep server fixture IDs out of Lua. The signal log still holds the JSON values.
    const values = descriptors ? params.map((value, i) => {
      const spec = descriptors[i]
      return ['PlayerCredential', 'PlayerCredentialList', 'Float', 'FloatList', 'Vector3', 'Vector3List'].includes(spec?.type)
        ? customVariableValue(value, spec) : value
    }) : params
    for (const h of this.signalHandlers.slice()) {
      if (this.scriptCanRun(h.script) && h.name === name && this.signalHandlers.includes(h)) this.safeCall(h.fn, name, values)
    }
  }

  evalQueryScript(source, query) {
    if (!this.L) this.boot()
    const L = this.L
    lua.lua_createtable(L, 0, 5)
    const setFn = (name, fn) => {
      lua.lua_pushcclosure(L, fn, 0)
      lua.lua_setfield(L, -2, sl(name))
    }
    setFn('var', (LL) => {
      pushValue(LL, this, query.var(luaString(LL, 1), luaString(LL, 2)))
      return 1
    })
    setFn('logContains', (LL) => {
      lua.lua_pushboolean(LL, query.logContains(luaString(LL, 1)))
      return 1
    })
    setFn('control', (LL) => {
      pushValue(LL, this, query.control(luaString(LL, 1)))
      return 1
    })
    setFn('logs', (LL) => {
      pushValue(LL, this, query.logs())
      return 1
    })
    setFn('signals', (LL) => {
      pushValue(LL, this, query.signals(luaString(LL, 1)))
      return 1
    })
    setFn('serverLogs', (LL) => {
      pushValue(LL, this, query.serverLogs ? query.serverLogs() : [])
      return 1
    })
    setFn('serverLogContains', (LL) => {
      const fn = query.serverLogContains
      lua.lua_pushboolean(LL, fn ? !!fn(luaString(LL, 1)) : false)
      return 1
    })
    setHostGlobal(L, 'query')
    this.runChunk(L, source, 'autotest-assert')
    return true
  }

  destroy() {
    for (const root of this.roots.slice()) this.destroyControl(root)
    for (const script of this.mountedScripts.slice()) this.unmountScript(script)
    this.lifecyclePhase = 'idle'
    this.mountedScripts = []
    this.luaFunctions.clear()
    for (const L of [...this.luaStates].reverse()) this.closeTrackedLuaState(L)
    this.enumRefs.clear()
    this.L = null
    this.animations.clear()
    this.tweens.clear()
    this.sequences.clear()
    this.audios.clear()
    this.audioHistory.length = 0
    this.audioWarnings.clear()
  }
}

export function createRuntime(options) {
  const rt = new LuaRuntime(options)
  rt.boot()
  return rt
}

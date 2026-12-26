// The client side of a level as its Lua scripts see it: controls, scripts and their lifecycle, the game library,
// tweens, signals to and from the server, custom variables, the pointer and keys. What Lua may read, write and call
// comes from api.json, which api.py writes from the official API annotations.
import api from './api.json' with { type: 'json' };
import { Lua, LuaError, Float, Ref, TYPES } from './vm.mjs';
import { Tween, TweenSequence } from './tween.mjs';
import { layers, contains, apply } from './layout.mjs';

export const CLASSES = {
  container: 'ClientUIContainerControl', textbox: 'ClientUITextBoxControl', textwindow: 'ClientUITextWindowControl',
  image: 'ClientUIImageControl', button: 'ClientUIPresetButtonControl', cursor: 'ClientUICursorEventAreaControl',
  grid: 'ClientUIGridScrollerControl', keyhint: 'ClientUIKeyHintControl', animation: 'ClientUIAnimationControl',
  fullscreen: 'ClientUIFullscreenAnimationControl', reference: 'ClientUIReferenceControl',
};
// The words our level readers use for kinds.
const SAID = { text: 'textbox', area: 'cursor', layer: 'container', 'client-root': 'container', group: 'container' };
export const kindOf = word => CLASSES[word] ? word : SAID[word] || 'container';

const FLOAT32 = new Set(['anchoredPositionX', 'anchoredPositionY', 'sizeDeltaX', 'sizeDeltaY', 'anchorMinX', 'anchorMinY',
  'anchorMaxX', 'anchorMaxY', 'pivotX', 'pivotY', 'localScaleX', 'localScaleY', 'localScaleZ', 'localRotationX',
  'localRotationY', 'localRotationZ', 'fillAmount', 'softEdgeWidthX', 'softEdgeWidthY', 'horizontalSoftRange', 'verticalSoftRange']);
const FONT = new Set(['fontSize', 'minimumFontSize']);
const BASE = {
  name: '', active: true, visible: true, anchoredPositionX: 0, anchoredPositionY: 0, sizeDeltaX: 100, sizeDeltaY: 100,
  anchorMinX: .5, anchorMinY: .5, anchorMaxX: .5, anchorMaxY: .5, pivotX: .5, pivotY: .5, localScaleX: 1, localScaleY: 1,
  localScaleZ: 1, localRotationX: 0, localRotationY: 0, localRotationZ: 0, canControllerFocus: false,
};
const TEXT = { text: '', fontSize: 20, fontColor: 0xffffffff, bgColor: 0, enableOutline: false, outlineColor: 0xff000000,
  horizontalAlignment: 'Left', verticalAlignment: 'Top', adaptiveFontSize: false, minimumFontSize: 10 };
const DEFAULTS = {
  container: { isolateNavigation: false, disableKeyEventPassthrough: false, disableCursorEventPassthrough: false, showCursor: false },
  textbox: TEXT, textwindow: { ...TEXT, interactable: true, showScrollBar: true },
  image: { imageSource: 'StaticReference', imageId: 0, imageColor: 0xffffffff, imageType: 'Basic', enableMask: false,
    hideImageWhenMasked: false, enableSoftEdge: false, softEdgeMode: 'Percentage', softEdgeWidthX: 8, softEdgeWidthY: 8,
    horizontalSoftRange: 85, verticalSoftRange: 85, reverseMaskArea: false, fillType: 'Unused', fillHorizontalType: 'Left',
    fillVerticalType: 'Bottom', fillRadial90Type: 'BottomLeft', fillRadialType: 'Bottom', fillAmount: 1 },
  button: { interactable: true, clickAudioId: 0, raycastTarget: true },
  cursor: { raycastTarget: true },
  grid: { itemCount: 0, itemPrefabIndex: 0, raycastTarget: true, interactable: true, showScrollBar: true, scrollDirection: 'Vertical',
    layoutConstraint: 'AutoWrap', layoutConstraintFixedCount: 0, scrollProgress: 0 },
  keyhint: { keyboardKeyCode: 'None', controllerKeyCode: 'None' },
  animation: { animationId: 0, playSoundEffect: false, layer: 'AboveAllControls' },
  fullscreen: { animationId: 0, playSoundEffect: false },
  reference: { referencedPrefabIndex: 0 },
};
// What the level gives beyond the API fields: the look of things the scripts cannot change.
const EXTRA = ['cellSizeX', 'cellSizeY', 'spacingX', 'spacingY', 'paddingLeft', 'paddingTop', 'paddingRight', 'paddingBottom',
  'defaultChild', 'hoverChild', 'pressedChild', 'disabledChild', 'images'];

function members(className, part) {
  const out = {};
  for (let c = className; c; c = api.classes[c]?.base) for (const [k, v] of Object.entries(api.classes[c]?.[part] || {})) out[k] ??= v;
  return out;
}
const FIELDS = Object.fromEntries(Object.entries(CLASSES).map(([k, c]) => [k, members(c, 'fields')]));
const METHODS = Object.fromEntries(Object.values(CLASSES).concat(['Script', 'Tween', 'TweenSequence', 'ServerSignal', 'CursorEventData'])
  .map(c => [c, members(c, 'methods')]));
const ENUMS = api.enums;

const typeName = (vm, L, i) => {
  const t = vm.type(i, L);
  if (t === TYPES.USERDATA) return vm.object(i, L)?.__kind || 'userdata';
  return ['nil', 'boolean', 'userdata', 'number', 'string', 'table', 'function', 'userdata', 'thread'][t] ?? 'no value';
};

// ---- controls ----
export class Control {
  constructor(rt, spec, prefabIndex = 0) {
    this.rt = rt;
    this.kind = kindOf(spec.kind);
    this.__kind = CLASSES[this.kind];
    this.id = rt.nextId++;
    this.prefabIndex = spec.prefabIndex ?? prefabIndex;
    this.authoringId = spec.authoringId ?? spec.guid ?? null;
    this.alive = true;
    this.parent = null;
    this.children = [];
    this.scripts = [];
    this.cursor = new Map(); this.keys = new Map(); this.navigation = new Map(); this.navigate = new Map();
    this.v = { ...BASE, ...DEFAULTS[this.kind] };
    for (const [k, value] of Object.entries(spec)) {
      if (k in this.v || EXTRA.includes(k)) this.v[k] = FLOAT32.has(k) ? Math.fround(value) : value;
    }
    if (spec.imageSource === undefined && this.kind === 'image' && spec.imageId) this.v.imageSource = 'StaticReference';
    this.v.active = spec.active !== false;
    this.v.visible = spec.visible !== false;
    rt.byId.set(this.id, this);
    // A level lists children from the bottom of the screen up, the order Lua counts siblings in.
    for (const child of spec.children || []) this.adopt(new Control(rt, child, prefabIndex));
  }

  adopt(child, at = this.children.length) {
    child.parent = this;
    this.children.splice(at, 0, child);
  }

  get activeInHierarchy() { return this.alive && this.v.active && (!this.parent || this.parent.activeInHierarchy); }
  shown() { return this.activeInHierarchy && this.v.visible && (!this.parent || this.parent.shown()); }
  masks() { return this.kind === 'image' && this.v.enableMask; }
  get name() { return this.v.name; }
  get text() { return this.v.text; }

  // Grids put their children in cells.
  arrangeCells(box) {
    const v = this.v, w = v.cellSizeX ?? 100, h = v.cellSizeY ?? 100, gx = v.spacingX ?? 0, gy = v.spacingY ?? 0;
    const left = box.left + (v.paddingLeft ?? 0), top = box.bottom + box.height - (v.paddingTop ?? 0);
    const vertical = v.scrollDirection !== 'Horizontal';
    const across = v.layoutConstraint === 'Fixed' && v.layoutConstraintFixedCount > 0 ? v.layoutConstraintFixedCount
      : Math.max(1, Math.floor(((vertical ? box.width - (v.paddingLeft ?? 0) - (v.paddingRight ?? 0) : box.height - (v.paddingTop ?? 0) - (v.paddingBottom ?? 0)) + (vertical ? gx : gy)) / ((vertical ? w : h) + (vertical ? gx : gy))));
    this.children.forEach((child, i) => {
      const a = i % across, b = Math.floor(i / across);
      const col = vertical ? a : b, row = vertical ? b : a;
      child.cell = { left: left + col * (w + gx), bottom: top - (row + 1) * h - row * gy, width: w, height: h };
    });
  }

  walk(visit) {
    visit(this);
    for (const child of [...this.children]) child.walk(visit);
  }

  // A field as tweens and the paint read it, as a plain number.
  tweenValue(field) { return Number(this.v[field]); }
  tweenWrite(field, value) {
    if (FONT.has(field)) value = Math.min(512, Math.max(10, Math.trunc(value)));
    else if (FLOAT32.has(field)) value = Math.fround(value);
    else if (field.endsWith('Color')) value = value >>> 0;
    this.v[field] = value;
  }
}

// Euler angles as the game reads them back: through a quaternion, in [0, 360).
function readback(x, y, z) {
  const h = a => [Math.sin(a * Math.PI / 360), Math.cos(a * Math.PI / 360)];
  const [sx, cx] = h(x), [sy, cy] = h(y), [sz, cz] = h(z);
  // Unity order: Z first, then X, then Y (q = qy * qx * qz).
  const qx = cy * sx * cz + sy * cx * sz, qy = sy * cx * cz - cy * sx * sz, qz = cy * cx * sz - sy * sx * cz, qw = cy * cx * cz + sy * sx * sz;
  const sinX = Math.max(-1, Math.min(1, 2 * (qw * qx - qy * qz)));
  let ex, ey, ez;
  if (Math.abs(sinX) > 0.999999) { ex = Math.sign(sinX) * 90; ey = 2 * Math.atan2(qy, qw) * 180 / Math.PI; ez = 0; }
  else {
    ex = Math.asin(sinX) * 180 / Math.PI;
    ey = Math.atan2(2 * (qw * qy + qx * qz), 1 - 2 * (qx * qx + qy * qy)) * 180 / Math.PI;
    ez = Math.atan2(2 * (qw * qz + qx * qy), 1 - 2 * (qx * qx + qz * qz)) * 180 / Math.PI;
  }
  const wrap = a => { const w = Math.fround(Math.round((((a % 360) + 360) % 360) * 1e6) / 1e6); return w >= 360 ? 0 : w; };
  return [wrap(ex), wrap(ey), wrap(ez)];
}

// ---- scripts ----
class Script {
  constructor(rt, path, control, params, prefabIndex) {
    this.__kind = 'Script';
    this.rt = rt; this.path = path; this.control = control; this.params = params || {};
    this.id = rt.nextScript++; this.prefabIndex = prefabIndex ?? null;
    this.alive = true; this.enabled = true; this.updates = false;
    this.inited = false; this.started = false; this.running = false;
    this.signals = new Map(); this.variables = new Map();
  }
}

const F = n => new Float(n);
// A method that pushed its own results says how many.
class Pushed { constructor(count) { this.count = count; } }
const pushes = value => typeof value === 'number' ? F(value) : value;

export async function createRuntime({ wasm, width = 1600, height = 900, device = 'KeyboardAndMouse', language = 'LanguageChs',
  stageMode = 'Beyond', testPlay = true, now = () => Date.now(), clock } = {}) {
  const rt = new Runtime(width, height, { device, language, stageMode, testPlay });
  rt.vm = await Lua.open(wasm, { now, clock: clock || (() => rt.time) });
  rt.boot();
  return rt;
}

class Runtime {
  constructor(width, height, options) {
    Object.assign(this, { width, height, ...options });
    this.roots = []; this.byId = new Map(); this.templates = new Map(); this.files = new Map(); this.modules = new Map();
    this.scripts = []; this.logs = []; this.mountErrors = []; this.tweens = new Set();
    this.nextId = 1; this.nextScript = 1; this.time = 0; this.frame = 0; this.paused = false;
    this.serverVars = { Level: {}, PlayerSelf: {}, AvatarSelf: {} };
    this.outbound = []; this.inbound = [];
    this.serverBridge = null; this.focus = null; this.pointer = { x: 0, y: 0 };
    this.audio = new Map(); this.nextAudio = 1; this.enumItems = new Map();
  }

  // ---- logs and errors ----
  log(level, text) { this.logs.push({ level, text: String(text), time: this.time, frame: this.frame }); }
  fault(error) { this.log('lua-error', error?.message ?? String(error)); }
  callback(fn, ...args) {
    if (!fn) return [];
    try { return this.vm.call(fn, args); } catch (error) { if (error instanceof WebAssembly.Exception) throw error; this.fault(error); return []; }
  }

  enumItem(type, name) {
    const key = type + '.' + name;
    if (!this.enumItems.has(key)) this.enumItems.set(key, { __kind: 'EnumItem', type, name });
    return this.enumItems.get(key);
  }

  // ---- Lua side ----
  boot() {
    const vm = this.vm, rt = this;
    vm.kind('Enums', (vm, L) => { vm.pushFunction(enumsIndex, L); vm.setField(-2, '__index', L); readonly(vm, L, 'Enum'); });
    vm.kind('Enum', (vm, L) => { vm.pushFunction(enumIndex, L); vm.setField(-2, '__index', L); readonly(vm, L, 'Enum'); stringify(vm, L); });
    vm.kind('EnumItem', (vm, L) => { vm.pushFunction(itemIndex, L); vm.setField(-2, '__index', L); readonly(vm, L, 'EnumItem'); stringify(vm, L); });
    for (const c of [...Object.values(CLASSES), 'Script', 'Tween', 'TweenSequence', 'ServerSignal', 'CursorEventData']) {
      vm.kind(c, (vm, L) => {
        vm.pushFunction(objectIndex, L); vm.setField(-2, '__index', L);
        vm.pushFunction(objectWrite, L); vm.setField(-2, '__newindex', L);
        stringify(vm, L);
      });
    }
    function stringify(vm, L) {
      vm.pushFunction((vm, L) => {
        const o = vm.object(1, L);
        vm.pushString(o.__kind === 'EnumItem' ? `Enum.${o.type}.${o.name}` : o.__kind === 'Enum' ? `Enum.${o.type}`
          : o.v ? `${o.__kind}: ${o.v.name}` : o.__kind, L);
        return 1;
      }, L);
      vm.setField(-2, '__tostring', L);
    }
    function readonly(vm, L, what) {
      vm.pushFunction(() => { throw new LuaError(what + ' is read-only'); }, L);
      vm.setField(-2, '__newindex', L);
    }
    function enumsIndex(vm, L) {
      const name = vm.string(2, L);
      if (!ENUMS[name]) { vm.pushNil(L); return 1; }
      vm.pushObject(rt.enumType(name), 'Enum', L);
      return 1;
    }
    function enumIndex(vm, L) {
      const e = vm.object(1, L), name = vm.string(2, L);
      if (!ENUMS[e.type].includes(name)) { vm.pushNil(L); return 1; }
      vm.pushObject(rt.enumItem(e.type, name), 'EnumItem', L);
      return 1;
    }
    function itemIndex(vm, L) {
      const e = vm.object(1, L), key = vm.string(2, L);
      vm.push(key === 'Name' ? e.name : key === 'FullName' ? `Enum.${e.type}.${e.name}` : key === 'EnumType' ? e.type : null, L);
      return 1;
    }
    function objectIndex(vm, L) {
      const o = vm.object(1, L), key = vm.string(2, L);
      return rt.read(o, key, L);
    }
    function objectWrite(vm, L) {
      const o = vm.object(1, L), key = vm.string(2, L);
      rt.write(o, key, L);
      return 0;
    }

    // The sandbox: what the game leaves out of the standard libraries.
    vm.load(`
      local G = _G
      io, load, loadfile, dofile, package, coroutine, collectgarbage, _VERSION = nil
      string.dump, string.pack, string.unpack, string.packsize = nil
      local isnan = function(x) return x ~= x end
      math.isnan = isnan
      math.isinf = function(x) return x == math.huge or x == -math.huge end
      local getmeta = getmetatable
      getmetatable = function(v) if type(v) == 'string' then return nil end return getmeta(v) end
      os = { time = os.time, date = os.date, clock = os.clock, difftime = os.difftime }
      return function(s) return setmetatable({ script = s }, { __index = G }) end,
             function() return setmetatable({}, { __index = G }) end
    `, '=sandbox');
    vm.pcall(0, 2);
    this.moduleEnv = vm.ref(-1);
    this.scriptEnv = vm.ref(-2);
    vm.pop(2);

    const global = (name, fn) => { vm.pushFunction(fn); vm.setGlobal(name); };
    const words = (vm, L) => {
      const parts = [];
      vm.getGlobal('tostring', L);
      for (let i = 1; i < vm.top(L); i++) {
        vm.api.lua_pushvalue(L, -1); vm.api.lua_pushvalue(L, i);
        vm.pcall(1, 1, L);
        parts.push(vm.string(-1, L)); vm.pop(1, L);
      }
      return parts.join('\t');
    };
    global('print', (vm, L) => { rt.log('info', words(vm, L)); return 0; });
    global('printerr', (vm, L) => { rt.log('error', words(vm, L)); return 0; });
    global('typeof', (vm, L) => { vm.pushString(typeName(vm, L, 1), L); return 1; });
    global('require', (vm, L) => rt.require(vm.string(1, L), L));
    // Color: a number AARRGGBB.
    const channel = (vm, L, i, name, fallback) => {
      if (vm.type(i, L) <= TYPES.NIL && fallback !== undefined) return fallback;
      if (vm.type(i, L) !== TYPES.NUMBER) throw new LuaError(`bad argument #${i} to '${name}' (number expected, got ${typeName(vm, L, i)})`);
      return Math.max(0, Math.min(255, Math.trunc(vm.number(i, L))));
    };
    const color = name => (vm, L) => {
      const [r, g, b, a] = [channel(vm, L, 1, name), channel(vm, L, 2, name), channel(vm, L, 3, name), name === 'FromRGB' ? 255 : channel(vm, L, 4, name, 255)];
      vm.pushInteger(((a * 2 ** 24) + (r << 16) + (g << 8) + b), L);
      return 1;
    };
    vm.api.lua_createtable(vm.L, 0, 3);
    vm.pushFunction(color('FromRGB')); vm.setField(-2, 'FromRGB');
    vm.pushFunction(color('FromRGBA')); vm.setField(-2, 'FromRGBA');
    vm.pushFunction((vm, L) => {
      const c = Number(vm.integer(1, L)) >>> 0;
      for (const shift of [16, 8, 0, 24]) vm.pushInteger((c >>> shift) & 255, L);
      return 4;
    });
    vm.setField(-2, 'ToRGBA');
    vm.api.lua_createtable(vm.L, 0, 1);
    vm.pushFunction((vm, L) => { vm.api.lua_rotate(L, 1, -1); vm.pop(1, L); return color('Color')(vm, L); });
    vm.setField(-2, '__call');
    vm.api.lua_setmetatable(vm.L, -2);
    vm.setGlobal('Color');
    vm.pushObject({ __kind: 'Enums' }, 'Enums');
    vm.setGlobal('Enum');
    vm.api.lua_createtable(vm.L, 0, 30);
    for (const [name, def] of Object.entries(api.functions.game)) {
      vm.pushFunction(this.gameFunction(name, def));
      vm.setField(-2, name);
    }
    vm.setGlobal('game');
  }

  enumType(type) {
    const key = 'Enum.' + type;
    if (!this.enumItems.has(key)) this.enumItems.set(key, { __kind: 'Enum', type });
    return this.enumItems.get(key);
  }

  // ---- arguments ----
  args(name, params, L, from, self = 0) {
    const vm = this.vm, out = [];
    params.forEach((p, k) => {
      const i = from + k, t = vm.type(i, L), type = p.type.split('|')[0];
      const bad = expected => new LuaError(`bad argument #${i + self} to '${name}' (${expected} expected, got ${typeName(vm, L, i)})`);
      if ((t === TYPES.NIL || t === -1) && p.optional) { out.push(null); return; }
      if (type === '...' || p.name === '...') { for (let j = i; j <= vm.top(L); j++) out.push(vm.value(j, L)); return; }
      if (type === 'boolean') { if (t !== TYPES.BOOLEAN) throw bad('boolean'); out.push(!!vm.api.lua_toboolean(L, i)); }
      else if (type === 'integer') { if (!vm.isInteger(i, L)) throw bad('integer'); out.push(Number(vm.integer(i, L))); }
      else if (['number', 'NormalizedPercentage', 'DecimalPercentage', 'ColorValue'].includes(type)) { if (t !== TYPES.NUMBER) throw bad('number'); out.push(vm.number(i, L)); }
      else if (type === 'string') { if (t !== TYPES.STRING && t !== TYPES.NUMBER) throw bad('string'); out.push(vm.string(i, L)); }
      else if (type.startsWith('fun')) { if (t !== TYPES.FUNCTION) throw bad('function'); out.push(vm.ref(i, L)); }
      else if (type.startsWith('EnumItem.')) {
        const e = vm.object(i, L);
        if (!e || e.__kind !== 'EnumItem' || e.type !== type.slice(9)) throw bad(type);
        out.push(e.name);
      } else if (type === 'ClientControlType' || type.startsWith('ClientUI')) {
        const c = vm.object(i, L);
        if (!(c instanceof Control)) throw bad('ClientControl');
        out.push(c);
      } else out.push(vm.value(i, L));
    });
    return out;
  }

  gameFunction(name, def) {
    const rt = this;
    return (vm, L) => {
      const vararg = def.params.some(p => p.name === '...');
      if (!vararg && vm.top(L) > def.params.length) throw new LuaError(`wrong number of arguments to '${name}' (${def.params.length} expected, got ${vm.top(L)})`);
      const results = GAME[name](rt, rt.args(name, def.params, L, 1), L);
      if (results === undefined) return 0;
      if (results instanceof Pushed) return results.count;
      for (const r of [].concat(results)) vm.push(r, L);
      return [].concat(results).length;
    };
  }

  // ---- fields and methods of host objects ----
  read(o, key, L) {
    const vm = this.vm;
    const methods = METHODS[o.__kind] || {};
    if (methods[key]) { vm.pushFunction(this.method(o.__kind, key), L); return 1; }
    if (o instanceof Control) {
      if (!o.alive && key !== 'alive') throw new LuaError(`attempt to read '${key}' of a destroyed control`);
      const field = FIELDS[o.kind][key];
      if (!field) { vm.pushNil(L); return 1; }
      vm.push(this.fieldValue(o, key, field), L);
      return 1;
    }
    if (o.__kind === 'Script') {
      const values = { alive: o.alive, id: o.id, prefabIndex: o.prefabIndex, object: o.control?.alive ? o.control : null, path: o.path, enabled: o.enabled };
      vm.push(values[key] ?? null, L);
      return 1;
    }
    if (o.__kind === 'CursorEventData') { vm.push(key === 'dragging' ? o.dragging : key === 'touchId' ? o.touchId : null, L); return 1; }
    vm.pushNil(L);
    return 1;
  }

  fieldValue(o, key, field) {
    const v = o.v;
    switch (key) {
      case 'alive': return o.alive;
      case 'id': return o.id;
      case 'prefabIndex': return o.prefabIndex;
      case 'activeInHierarchy': return o.activeInHierarchy;
      case 'parent': return o.parent;
      case 'localRotationX': case 'localRotationY': case 'localRotationZ': {
        const r = readback(v.localRotationX, v.localRotationY, v.localRotationZ);
        return F(r['XYZ'.indexOf(key.at(-1))]);
      }
      case 'itemCount': return o.kind === 'grid' ? o.children.length : v.itemCount;
    }
    const value = v[key];
    if (field.type.startsWith('EnumItem.')) return value == null ? null : this.enumItem(field.type.slice(9), value);
    if (field.type === 'integer' || field.type === 'ColorValue') return Math.trunc(Number(value ?? 0));
    if (['number', 'NormalizedPercentage', 'DecimalPercentage'].includes(field.type)) return F(Number(value ?? 0));
    return value ?? null;
  }

  write(o, key, L) {
    const vm = this.vm;
    if (o.__kind === 'Script') {
      if (key !== 'enabled') throw new LuaError(`cannot set ${key}, no such field`);
      if (vm.type(3, L) !== TYPES.BOOLEAN) throw new LuaError(`enabled (boolean expected, got ${typeName(vm, L, 3)})`);
      o.enabled = !!vm.api.lua_toboolean(L, 3);
      this.settle(o);
      return;
    }
    if (!(o instanceof Control)) throw new LuaError(`cannot set ${key}, no such field`);
    if (!o.alive) throw new LuaError(`attempt to write '${key}' of a destroyed control`);
    const field = FIELDS[o.kind][key];
    if (!field) throw new LuaError(`cannot set ${key}, no such field`);
    if (!field.write) throw new LuaError(`cannot set ${key}, the field is read-only`);
    const t = vm.type(3, L), type = field.type;
    const bad = expected => new LuaError(`${key} (${expected} expected, got ${typeName(vm, L, 3)})`);
    if (key === 'parent') {
      const p = vm.object(3, L);
      if (t !== TYPES.NIL && !(p instanceof Control)) throw bad('ClientControl');
      return this.reparent(o, p);
    }
    let value;
    if (type === 'boolean') { if (t !== TYPES.BOOLEAN) throw bad('boolean'); value = !!vm.api.lua_toboolean(L, 3); }
    else if (type === 'integer') {
      if (!vm.isInteger(3, L)) throw bad('integer');
      value = Number(vm.integer(3, L));
      if (FONT.has(key)) value = value < 0 ? 512 : Math.min(512, Math.max(10, value));
    } else if (type === 'ColorValue') { if (t !== TYPES.NUMBER) throw bad('number'); value = Math.trunc(vm.number(3, L)) >>> 0; }
    else if (type === 'string') { if (t !== TYPES.STRING && t !== TYPES.NUMBER) throw bad('string'); value = vm.string(3, L); }
    else if (type.startsWith('EnumItem.')) {
      const e = vm.object(3, L);
      if (!e || e.__kind !== 'EnumItem' || e.type !== type.slice(9)) throw bad(type);
      value = e.name;
    } else {
      if (t !== TYPES.NUMBER) throw bad('number');
      value = vm.number(3, L);
      if (!Number.isFinite(value)) throw bad('finite number');
      if (FLOAT32.has(key)) value = Math.fround(value);
    }
    o.v[key] = value;
  }

  method(owner, name) {
    const rt = this;
    this.methodCache ??= new Map();
    const key = owner + ':' + name;
    if (!this.methodCache.has(key)) {
      const def = METHODS[owner][name];
      this.methodCache.set(key, (vm, L) => {
        const self = vm.object(1, L);
        if (!self || self.__kind !== owner) throw new LuaError(`bad argument #1 to '${name}' (${owner} expected, got ${typeName(vm, L, 1)}); call it with ':'`);
        if (self instanceof Control && !self.alive) throw new LuaError(`attempt to call '${name}' on a destroyed control`);
        const impl = (self instanceof Control ? CONTROL_METHODS : OTHER_METHODS[owner])?.[name];
        if (!impl) throw new LuaError(`${owner}:${name} is not available in the simulation`);
        const results = impl(rt, self, def.params.some(p => p.name === '...') ? [] : rt.args(name, def.params, L, 2, 0), L);
        if (results === undefined) return 0;
        if (results instanceof Pushed) return results.count;
        for (const r of [].concat(results)) vm.push(r, L);
        return [].concat(results).length;
      });
    }
    return this.methodCache.get(key);
  }

  // ---- the tree ----
  addRoot(spec, { prefabIndex = 0 } = {}) {
    const root = new Control(this, spec, prefabIndex);
    this.roots.push(root);
    return root;
  }
  registerTemplate(index, spec) { this.templates.set(Number(index), spec); }
  registerScriptFile(path, source) { this.files.set(normalPath(path), source); }

  instantiate(index, parent) {
    const spec = this.templates.get(Number(index));
    if (!spec) throw new LuaError(`no client control template ${index}`);
    const control = new Control(this, spec, Number(index));
    parent.adopt(control);
    control.walk(one => one.starting = true);
    const scripts = [];
    control.walk(one => {
      const at = specAt(spec, control, one);
      for (const s of at?.scripts || []) scripts.push([one, s]);
    });
    for (const [one, s] of scripts) this.mountScript({ ...s, control: one, prefabIndex: Number(index) });
    control.walk(one => one.starting = false);
    return control;
  }

  reparent(control, parent) {
    if (!parent) {
      if (control.parent) throw new LuaError('a control that has a parent cannot be made a root');
      return;
    }
    for (let p = parent; p; p = p.parent) if (p === control) throw new LuaError('a control cannot be put inside itself');
    const before = new Map(this.scriptsUnder(control).map(s => [s, s.running]));
    const list = control.parent ? control.parent.children : this.roots;
    list.splice(list.indexOf(control), 1);
    parent.adopt(control);
    for (const s of before.keys()) this.settle(s);
  }

  destroy(control) {
    if (!control.alive) throw new LuaError('the control has already been destroyed');
    const scripts = this.scriptsUnder(control);
    control.walk(one => { one.alive = false; });
    for (const s of scripts) {
      if (s.running) { s.running = false; this.lifecycle(s, 'OnDisable'); }
      if (s.inited) this.lifecycle(s, 'OnDestroy');
      s.alive = false;
    }
    this.scripts = this.scripts.filter(s => s.alive);
    const list = control.parent ? control.parent.children : this.roots;
    if (list.includes(control)) list.splice(list.indexOf(control), 1);
    control.walk(one => { this.byId.delete(one.id); for (const tween of this.tweens) if (tween.control === one) this.tweens.delete(tween); });
    if (this.focus && !this.focus.alive) this.focus = null;
  }

  scriptsUnder(control) {
    const found = [];
    control.walk(one => found.push(...one.scripts));
    return found;
  }

  setActive(control, active) {
    if (control.v.active === active) return;
    const scripts = this.scriptsUnder(control);
    control.v.active = active;
    for (const s of scripts) this.settle(s);
  }

  // ---- scripts ----
  mountScript({ path, source, control, params, prefabIndex }) {
    const vm = this.vm, s = new Script(this, normalPath(path), control, params, prefabIndex);
    control.scripts.push(s);
    this.scripts.push(s);
    try {
      vm.keep(() => {
        vm.load(source, '@' + s.path);
        this.scriptEnv.push();
        vm.push(s);
        vm.pcall(1, 1);
        s.env = vm.ref(-1);
        if (!vm.api.lua_setupvalue(vm.L, -2, 1)) vm.pop(1);
        vm.pcall(0, 0);
      });
    } catch (error) {
      if (error instanceof WebAssembly.Exception) throw error;
      this.mountErrors.push(error.message);
      this.fault(error);
      s.broken = true;
      return s;
    }
    this.settle(s, true);
    return s;
  }

  lifecycle(s, name, ...args) {
    if (!s.env || s.broken) return;
    const vm = this.vm, outer = this.phase;
    this.phase = name;
    try {
      vm.keep(() => {
        s.env.push();
        vm.getField(-1, name);
        if (vm.type(-1) !== TYPES.FUNCTION) return;
        for (const a of args) vm.push(a);
        try { vm.pcall(args.length, 0); } catch (error) { if (error instanceof WebAssembly.Exception) throw error; this.fault(error); }
      });
    } finally { this.phase = outer; }
  }

  // Bring a script's lifecycle in line with whether it should run.
  settle(s, first = false) {
    if (!s.alive || s.broken) return;
    const should = () => s.alive && s.enabled && s.control.alive && s.control.activeInHierarchy;
    if (!s.inited) {
      if (!s.control.activeInHierarchy) return;
      s.inited = true;
      this.lifecycle(s, 'OnInit');
      if (should()) { s.running = true; this.lifecycle(s, 'OnEnable'); }
      if (!s.started && s.control.alive && s.control.activeInHierarchy) { s.started = true; this.lifecycle(s, 'OnStart'); }
      if (first) return this.settle(s);
    }
    for (let turns = 0; turns < 32 && s.running !== should(); turns++) {
      s.running = should();
      this.lifecycle(s, s.running ? 'OnEnable' : 'OnDisable');
      if (s.running && !s.started) { s.started = true; this.lifecycle(s, 'OnStart'); }
    }
    if (s.running !== should()) this.fault(new Error(`${s.path}: OnEnable and OnDisable keep switching each other`));
  }

  unmountScript(s) {
    if (s.running) { s.running = false; this.lifecycle(s, 'OnDisable'); }
    this.lifecycle(s, 'OnDestroy');
    s.alive = false;
    s.control.scripts = s.control.scripts.filter(x => x !== s);
    this.scripts = this.scripts.filter(x => x !== s);
  }

  syncScriptActivation(s) { this.settle(s); }

  require(path, L) {
    const vm = this.vm, key = normalPath(path || '');
    if (this.modules.has(key)) { this.modules.get(key).push(); return 1; }
    const source = this.files.get(key);
    if (source === undefined) throw new LuaError(`failed to load script '${path}'`);
    vm.load(source, '@' + key, L);
    this.moduleEnv.push(); vm.pcall(0, 1, L);
    if (!vm.api.lua_setupvalue(L, -2, 1)) vm.pop(1, L);
    vm.pcall(0, 1, L);
    if (vm.type(-1, L) === TYPES.NIL) { vm.pop(1, L); vm.pushBoolean(true, L); }
    this.modules.set(key, vm.ref(-1, L));
    return 1;
  }

  // Run a chunk in a script's globals and give its results.
  evaluate(s, code) {
    const vm = this.vm;
    return vm.keep(() => {
      vm.load(code, '=query');
      s.env.push();
      if (!vm.api.lua_setupvalue(vm.L, -2, 1)) vm.pop(1);
      const base = vm.top() - 1;
      vm.pcall(0, -1);
      const out = [];
      for (let i = base + 1; i <= vm.top(); i++) out.push(vm.value(i));
      return out;
    });
  }

  // ---- time ----
  step(dt) {
    this.time += dt;
    this.frame += 1;
    for (const [id, until] of this.audio) if (until <= this.time) this.audio.delete(id);
    for (const tween of [...this.tweens]) if (!tween.advance(dt)) this.tweens.delete(tween);
    const due = this.scripts.filter(s => s.running && s.updates);
    for (const s of due) {
      if (!s.running || !s.updates) continue;
      this.lifecycle(s, 'OnUpdate', F(dt));
      if (!this.paused && s.running && s.updates) this.lifecycle(s, 'OnLevelUpdate', F(dt));
    }
  }

  // ---- the server ----
  sendClientSignal(name, params, types = []) {
    this.inbound.push({ name, values: params });
    for (const s of [...this.scripts]) {
      const handler = s.signals.get(name);
      if (handler && s.alive) this.callback(handler, name, params.map((p, i) => /Float/.test(types[i] || '') && Number.isInteger(p) ? F(p) : p));
    }
  }
  notifyVarHandlers(scope, name) {
    for (const s of [...this.scripts]) {
      const handler = s.variables.get(scope + '\u0000' + name);
      if (handler && s.alive) this.callback(handler, this.enumItem('CustomVariableEntityType', scope), name);
    }
  }

  // ---- input ----
  cursorData({ x = 0, y = 0, pressX = x, pressY = y, dragging = false, touchId = 0 } = {}) {
    return { __kind: 'CursorEventData', transient: true, x, y, pressX, pressY, dragging, touchId };
  }
  makeCursorEventData(d) { return this.cursorData(d); }

  injectCursor(control, type, data = this.cursorData()) {
    if (!control.alive) return false;
    const list = control.cursor.get(type) || [];
    for (const fn of [...list]) this.callback(fn, data);
    return list.length > 0;
  }

  // On a keyboard and mouse, pointer events need a shown cursor.
  cursorEventsEnabled() {
    if (this.device !== 'KeyboardAndMouse') return true;
    let shown = false;
    for (const root of this.roots) root.walk(one => { if (one.kind === 'container' && one.v.showCursor && one.activeInHierarchy) shown = true; });
    return shown;
  }

  // From the top of the screen down: the controls a key reaches, children before their parents.
  injectKey(type) {
    const rows = layers(this).reverse();
    for (const { control } of rows) {
      const list = control.keys.get(type);
      if (!list?.length || !control.activeInHierarchy) continue;
      for (const fn of [...list]) {
        const [done] = this.callback(fn);
        if (done === true) return true;
      }
      if (control.kind === 'container' && control.v.disableKeyEventPassthrough) return true;
    }
    return false;
  }

  // The control a pointer at (x, y) meets first, and what it went past.
  hit(x, y) {
    const rows = layers(this).reverse(), stack = [];
    for (const row of rows) {
      const c = row.control;
      if (!row.visible || !c.activeInHierarchy) continue;
      if (!row.clips.every(clip => contains(clip.matrix, clip.box, x, y))) continue;
      if (!contains(row.matrix, row.box, x, y)) continue;
      const takes = (c.kind === 'button' || c.kind === 'cursor') && c.v.raycastTarget !== false;
      stack.push({ name: c.v.name, id: c.id, reason: takes ? 'target' : 'passed' });
      if (takes) return { control: c, row, stack };
      if (c.kind === 'container' && c.v.disableCursorEventPassthrough) return { control: null, row, stack };
    }
    return { control: null, stack };
  }

  walk(visit) { for (const root of [...this.roots]) root.walk(visit); }
}

function specAt(spec, top, one) {
  // The template spec of a control inside an instance, found by its path of sibling places.
  const path = [];
  for (let c = one; c && c !== top; c = c.parent) path.unshift(c);
  let at = spec;
  for (const c of path) {
    at = (at.children || [])[c.parent.children.indexOf(c)];
    if (!at) return null;
  }
  return at;
}

export function normalPath(path) {
  return String(path).replace(/\\/g, '/').replace(/\.lua$/, '');
}

// ---- the game library ----
const GAME = {
  DestroyClientUIControl(rt, [c]) { rt.destroy(c); },
  FindClientUIRoot(rt, [name]) { return rt.roots.find(r => r.alive && !r.starting && r.v.name === name) || null; },
  GetClientUIControl(rt, [id]) { const c = rt.byId.get(Number(id)); return c?.alive ? c : null; },
  GetClientUIRoots(rt) { return [rt.roots.filter(r => r.alive && !r.starting)]; },
  GetControllerFocus(rt) { return rt.focus; },
  GetControllerLeftStickAxis() { return [F(0), F(0)]; },
  GetControllerRightStickAxis() { return [F(0), F(0)]; },
  GetCursorUIPos(rt) { return [F(rt.pointer.x), F(rt.pointer.y)]; },
  GetDevice(rt) { return rt.enumItem('Device', rt.device); },
  GetGlobalCustomVariableValue(rt, [entity, name]) {
    const value = rt.serverVars[entity]?.[name];
    return value === undefined ? null : value;
  },
  GetLanguageType(rt) { return rt.enumItem('LanguageType', rt.language); },
  GetStageMode(rt) { return rt.enumItem('StageMode', rt.stageMode); },
  GetText(rt, [id]) { return String(id); },
  GetUICanvasSize(rt) { return [F(rt.width), F(rt.height)]; },
  // In the game nothing can be created while a script initialises or is being destroyed: the call gives nil.
  InstantiateClientUIControl(rt, [index, parent]) { return rt.phase === 'OnInit' || rt.phase === 'OnDestroy' ? null : rt.instantiate(index, parent); },
  IsAudioAlive(rt, [id]) { return rt.audio.has(Number(id)); },
  IsLevelTimePaused(rt) { return rt.paused; },
  IsTestPlay(rt) { return rt.testPlay; },
  PauseLevelTime(rt, [pause]) { rt.paused = pause; },
  PlayAudio2D(rt) { const id = rt.nextAudio++; rt.audio.set(id, rt.time + 2); return id; },
  PrintClientUITree(rt) {
    const lines = [];
    const visit = (c, depth) => { lines.push('  '.repeat(depth) + `${c.v.name} (${c.__kind}, id=${c.id})`); c.children.forEach(k => visit(k, depth + 1)); };
    rt.roots.forEach(r => visit(r, 0));
    rt.log('info', lines.join('\n'));
  },
  ServerSignal(rt, [name]) { return { __kind: 'ServerSignal', name, params: [] }; },
  SetControllerFocus(rt, [c]) { if (rt.device !== 'KeyboardAndMouse') rt.focus = c; },
  StopAudio(rt, [id]) { rt.audio.delete(Number(id)); },
  Tween(rt, [control, targets, duration]) {
    const fields = {};
    for (const [field, value] of Object.entries(targets || {})) {
      const def = FIELDS[control.kind][field];
      if (!def?.tween) { rt.log('error', `${field} cannot be tweened on ${control.__kind}`); continue; }
      fields[field] = Number(value);
    }
    return new Tween(rt, control, fields, duration);
  },
  TweenSequence(rt) { return new TweenSequence(rt); },
};

// ---- methods ----
function list(map, key) { if (!map.has(key)) map.set(key, []); return map.get(key); }
function removeFn(rt, fns, fn, L) {
  const vm = rt.vm;
  for (let i = fns.length - 1; i >= 0; i--) {
    const same = vm.keep(() => { fns[i].push(); fn.push(); return vm.api.lua_rawequal(L, -1, -2); }, L);
    if (same) { fns.splice(i, 1); return; }
  }
}
const pair = (c, a, b) => [F(c.v[a]), F(c.v[b])];
function setPair(c, a, b, x, y) { c.v[a] = Math.fround(x); c.v[b] = Math.fround(y); }
function nav(dir) { return dir; }

const CONTROL_METHODS = {
  GetChildren(rt, c) { return [c.children.filter(k => k.alive)]; },
  GetChild(rt, c, [name]) { return c.children.find(k => k.alive && k.v.name === name) || null; },
  FindChild(rt, c, [path]) {
    let at = c;
    for (const part of String(path).split('/')) {
      at = at.children.find(k => k.alive && k.v.name === part);
      if (!at) return null;
    }
    return at;
  },
  SetActive(rt, c, [on]) { rt.setActive(c, on); },
  SetVisible(rt, c, [on]) { c.v.visible = on; },
  GetSiblingIndex(rt, c) { return (c.parent ? c.parent.children : rt.roots).indexOf(c); },
  SetSiblingIndex(rt, c, [i]) {
    const list = c.parent ? c.parent.children : rt.roots;
    list.splice(list.indexOf(c), 1);
    list.splice(Math.max(0, Math.min(list.length, i)), 0, c);
  },
  SetAsFirstSibling(rt, c) { CONTROL_METHODS.SetSiblingIndex(rt, c, [0]); },
  SetAsLastSibling(rt, c) { CONTROL_METHODS.SetSiblingIndex(rt, c, [1e9]); },
  GetAnchoredPosition(rt, c) { return pair(c, 'anchoredPositionX', 'anchoredPositionY'); },
  SetAnchoredPosition(rt, c, [x, y]) { setPair(c, 'anchoredPositionX', 'anchoredPositionY', x, y); },
  GetSizeDelta(rt, c) { return pair(c, 'sizeDeltaX', 'sizeDeltaY'); },
  SetSizeDelta(rt, c, [x, y]) { setPair(c, 'sizeDeltaX', 'sizeDeltaY', x, y); },
  GetAnchorMin(rt, c) { return pair(c, 'anchorMinX', 'anchorMinY'); },
  SetAnchorMin(rt, c, [x, y]) { setPair(c, 'anchorMinX', 'anchorMinY', x, y); },
  GetAnchorMax(rt, c) { return pair(c, 'anchorMaxX', 'anchorMaxY'); },
  SetAnchorMax(rt, c, [x, y]) { setPair(c, 'anchorMaxX', 'anchorMaxY', x, y); },
  GetPivot(rt, c) { return pair(c, 'pivotX', 'pivotY'); },
  SetPivot(rt, c, [x, y]) { setPair(c, 'pivotX', 'pivotY', x, y); },
  GetLocalScale(rt, c) { return [F(c.v.localScaleX), F(c.v.localScaleY), F(c.v.localScaleZ)]; },
  SetLocalScale(rt, c, [x, y, z]) { setPair(c, 'localScaleX', 'localScaleY', x, y); c.v.localScaleZ = Math.fround(z ?? c.v.localScaleZ); },
  GetLocalRotation(rt, c) { return readback(c.v.localRotationX, c.v.localRotationY, c.v.localRotationZ).map(F); },
  SetLocalRotation(rt, c, [x, y, z]) { setPair(c, 'localRotationX', 'localRotationY', x, y); c.v.localRotationZ = Math.fround(z); },
  GetScripts(rt, c) { return [c.scripts.filter(s => s.alive)]; },
  GetScript(rt, c) { return c.scripts.find(s => s.alive) || null; },
  GetScriptByPath(rt, c, [path]) { return c.scripts.find(s => s.alive && s.path === normalPath(path)) || null; },
  AddKeyEventListener(rt, c, [type, fn]) { list(c.keys, type).push(fn); },
  RemoveKeyEventListener(rt, c, [type, fn], L) { removeFn(rt, list(c.keys, type), fn, L); },
  RemoveKeyEventListeners(rt, c, [type]) { c.keys.delete(type); },
  RemoveAllKeyEventListeners(rt, c) { c.keys.clear(); },
  AddNavigationEventListener(rt, c, [type, fn]) { list(c.navigation, type).push(fn); },
  RemoveNavigationEventListener(rt, c, [type, fn], L) { removeFn(rt, list(c.navigation, type), fn, L); },
  RemoveNavigationEventListeners(rt, c, [type]) { c.navigation.delete(type); },
  RemoveAllNavigationEventListeners(rt, c) { c.navigation.clear(); },
  SetControllerNavigation(rt, c, [dir, mode, target]) { c.navigate.set(nav(dir), { mode, target }); },
  GetControllerNavigation(rt, c, [dir]) {
    const n = c.navigate.get(nav(dir)) || { mode: 'NearestControl', target: null };
    return [rt.enumItem('ControllerNavigationMode', n.mode), n.mode === 'Specified' ? n.target : null];
  },
  AddCursorEventListener(rt, c, [type, fn]) { list(c.cursor, type).push(fn); },
  RemoveCursorEventListener(rt, c, [type, fn], L) { removeFn(rt, list(c.cursor, type), fn, L); },
  RemoveCursorEventListeners(rt, c, [type]) { c.cursor.delete(type); },
  RemoveAllCursorEventListeners(rt, c) { c.cursor.clear(); },
  SimulateCursorClick(rt, c) { rt.injectCursor(c, 'CursorClick', rt.cursorData()); },
  SetImage(rt, c, [source, id]) { c.v.imageSource = source; c.v.imageId = id; },
  SetSoftEdgeWidth(rt, c, [x, y]) { setPair(c, 'softEdgeWidthX', 'softEdgeWidthY', x, y); },
  SetFillUnused(rt, c) { c.v.fillType = 'Unused'; },
  SetFillHorizontal(rt, c, [type, amount]) { Object.assign(c.v, { fillType: 'Horizontal', fillHorizontalType: type, fillAmount: Math.fround(amount) }); },
  SetFillVertical(rt, c, [type, amount]) { Object.assign(c.v, { fillType: 'Vertical', fillVerticalType: type, fillAmount: Math.fround(amount) }); },
  SetFillRadial90(rt, c, [type, amount]) { Object.assign(c.v, { fillType: 'Radial90', fillRadial90Type: type, fillAmount: Math.fround(amount) }); },
  SetFillRadial180(rt, c, [type, amount]) { Object.assign(c.v, { fillType: 'Radial180', fillRadialType: type, fillAmount: Math.fround(amount) }); },
  SetFillRadial360(rt, c, [type, amount]) { Object.assign(c.v, { fillType: 'Radial360', fillRadialType: type, fillAmount: Math.fround(amount) }); },
  PlayAnimation(rt, c) { c.playing = true; },
  StopAnimation(rt, c) { c.playing = false; },
  RefreshItems(rt, c, [count]) {
    for (const child of [...c.children]) rt.destroy(child);
    const n = Math.max(0, Math.trunc(count ?? c.v.itemCount));
    c.v.itemCount = n;
    for (let i = 0; i < n; i++) rt.instantiate(c.v.itemPrefabIndex, c);
  },
  GetItemIndex(rt, c, [item]) { return c.children.indexOf(item); },
  GetItemSize(rt, c) { return [F(c.v.cellSizeX ?? 100), F(c.v.cellSizeY ?? 100)]; },
  GetItemSpacing(rt, c) { return [F(c.v.spacingX ?? 0), F(c.v.spacingY ?? 0)]; },
  GetPadding(rt, c) { return [F(c.v.paddingLeft ?? 0), F(c.v.paddingTop ?? 0), F(c.v.paddingRight ?? 0), F(c.v.paddingBottom ?? 0)]; },
  ScrollToItemAt(rt, c, [index]) { c.v.scrollProgress = c.children.length > 1 ? Math.max(0, Math.min(1, index / (c.children.length - 1))) : 0; },
  GetContentLength(rt, c) {
    const v = c.v, n = c.children.length, vertical = v.scrollDirection !== 'Horizontal';
    const size = vertical ? (v.cellSizeY ?? 100) : (v.cellSizeX ?? 100), gap = vertical ? (v.spacingY ?? 0) : (v.spacingX ?? 0);
    return F(n ? n * size + (n - 1) * gap : 0);
  },
};

const SIGNAL_TYPES = {
  Bool: 'boolean', Int: 'integer', Float: 'number', String: 'string', Entity: 'integer', Guid: 'integer', ConfigId: 'integer',
  PrefabId: 'integer', Vector3: 'vector', PlayerCredential: 'any',
};
function signalValue(kind, value) {
  if (kind === 'integer') return Number.isInteger(Number(value)) ? Number(value) : 0;
  if (kind === 'number') return Number(value) || 0;
  if (kind === 'boolean') return !!value;
  if (kind === 'string') return String(value ?? '');
  if (kind === 'vector') { const v = value || {}; return [Number(v.x ?? v.X ?? v[0] ?? 0), Number(v.y ?? v.Y ?? v[1] ?? 0), Number(v.z ?? v.Z ?? v[2] ?? 0)]; }
  return value;
}
// A Lua table read back as an array; an empty table reads as an empty object.
function listOf(values) {
  if (values == null) return [];
  if (Array.isArray(values)) return values;
  if (typeof values === 'object') return Object.keys(values).sort((a, b) => a - b).map(k => values[k]);
  throw new Error('需要列表');
}
const signalMethods = {};
for (const [type, kind] of Object.entries(SIGNAL_TYPES)) {
  signalMethods['Add' + type] = (rt, s, [value]) => { s.params.push({ type, value: signalValue(kind, value instanceof Float ? value.value : value) }); return s; };
  signalMethods['Add' + type + 'List'] = (rt, s, [values]) => { s.params.push({ type: type + 'List', value: listOf(values).map(v => signalValue(kind, v instanceof Float ? v.value : v)) }); return s; };
}
signalMethods.AddParam = (rt, s, [type, value]) => (signalMethods['Add' + type] || (() => { throw new LuaError('unknown parameter type ' + type); }))(rt, s, [value]);
signalMethods.SendSignal = (rt, s) => {
  rt.outbound.push({ name: s.name, values: s.params.map(p => p.value) });
  rt.serverBridge?.receiveFromClient?.(s.name, s.params);
};

const OTHER_METHODS = {
  Script: {
    EnableUpdate(rt, s, [on]) { s.updates = on; },
    GetParam(rt, s, [name]) {
      const p = s.params[name];
      if (p === undefined) return null;
      const value = p && typeof p === 'object' && 'value' in p ? p.value : p;
      return p?.type === 'Float' || p?.type === 'float' ? F(Number(value)) : value;
    },
    Invoke(rt, s, args, L) {
      // obj:Invoke(name, ...): run the function in the other script's globals with the same Lua values.
      const vm = rt.vm, name = vm.string(2, L);
      if (!s.env) throw new LuaError(`script '${s.path}' is not loaded`);
      const n = vm.top(L) - 2;
      s.env.push();
      vm.getField(-1, name, L);
      if (vm.type(-1, L) !== TYPES.FUNCTION) throw new LuaError(`attempt to invoke a missing function '${name}'`);
      vm.api.lua_rotate(L, -2, -1); vm.pop(1, L);
      const base = vm.top(L) - 1;
      for (let i = 3; i < 3 + n; i++) vm.api.lua_pushvalue(L, i);
      vm.pcall(n, -1, L);
      return new Pushed(vm.top(L) - base);
    },
    RegisterServerSignalHandler(rt, s, [name, fn]) { s.signals.set(name, fn); },
    UnregisterServerSignalHandler(rt, s, [name]) { s.signals.delete(name); },
    RegisterCustomVariableChangedHandler(rt, s, [entity, name, fn]) { s.variables.set(entity + '\u0000' + name, fn); },
    UnregisterCustomVariableChangedHandler(rt, s, [entity, name]) { s.variables.delete(entity + '\u0000' + name); },
  },
  Tween: Object.fromEntries(['Complete', 'Kill', 'Pause', 'Play', 'Restart', 'Resume', 'SetEase', 'SetLoops', 'SetOnComplete', 'SetOnStepComplete', 'SetRelative']
    .map(name => [name, (rt, t, args) => t[name](...args)])),
  TweenSequence: Object.fromEntries(['Append', 'AppendCallback', 'AppendInterval', 'Complete', 'Insert', 'InsertCallback', 'Join', 'Kill', 'Pause', 'Play', 'Restart', 'Resume', 'SetLoops', 'SetOnComplete', 'SetOnStepComplete']
    .map(name => [name, (rt, t, args) => t[name](...args)])),
  ServerSignal: signalMethods,
  CursorEventData: {
    GetUIPos(rt, d) { return [F(d.x), F(d.y)]; },
    GetPressUIPos(rt, d) { return [F(d.pressX), F(d.pressY)]; },
    GetUIPosDelta(rt, d) { return [F(d.x - d.pressX), F(d.y - d.pressY)]; },
  },
};

export { Float, Ref, LuaError, apply };

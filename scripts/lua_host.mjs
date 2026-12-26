// One client Lua script in the bundled qxqy-lua-runtime (official Lua 5.3.6 WASM and the client host API),
// driven by JSON lines on stdin. Needs no renderer, so it runs wherever Node 22 runs.
import { createInterface } from 'node:readline';
import { pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const runtimeEntry = process.env.MILIASTRA_LUA_RUNTIME || join(here, '..', 'vendor', 'beyond', 'client', 'lua-runtime', 'src', 'index.js');
const { createRuntime, walkControls } = await import(pathToFileURL(runtimeEntry).href);
const { lua, lauxlib, to_luastring, withLuaStack } = await import(pathToFileURL(join(dirname(runtimeEntry), '..', 'wasm', 'index.js')).href);
const { toJs, luaString } = await import(pathToFileURL(join(dirname(runtimeEntry), 'lua-bridge.js')).href);

// Our binding kinds to the runtime's control kinds.
const KINDS = { container: 'container', text: 'textbox', image: 'image', area: 'cursor', button: 'button', 'client-root': 'container' };
const ACCESSOR = 'function __miliastra_value(p) local v=_G for k in string.gmatch(p,"[^.]+") do if v==nil then return nil end v=v[k] end return v end ';

let rt = null, script = null, root = null, logged = 0;
const sent = [];
let pointerSession = null, injectPointer = null, paint, render, checkDrawing, lastImage;

function plain(value, depth = 0) {
  if (value === null || value === undefined) return null;
  if (depth > 64) return null;
  if (typeof value === 'function') return { __function: true };
  if (typeof value !== 'object') return value;
  if (value.__kind === 'Script') return { __script: true };
  if (typeof value.typeofName === 'string' && 'Id' in value) return { __control: value.name, alive: value.alive };
  if (typeof value.valueOf === 'function' && value.constructor && value.constructor.name === 'LuaFloat') return value.valueOf();
  if (Array.isArray(value)) return value.map(item => plain(item, depth + 1));
  const out = {};
  for (const [key, item] of Object.entries(value)) out[key] = plain(item, depth + 1);
  return out;
}

function failures() {
  const fresh = rt.logs.slice(logged);
  logged = rt.logs.length;
  const errors = fresh.filter(row => row.level === 'lua-error').map(row => row.text);
  if (rt.mountErrors.length) errors.unshift(...rt.mountErrors.splice(0));
  return errors;
}

function liveControls() {
  let count = 0;
  for (const top of rt.roots) walkControls(top, control => { if (control.alive) count += 1; });
  return count;
}

function control(path) {
  const target = script.invoke('__miliastra_value', [path]);
  if (!target || typeof target.typeofName !== 'string') throw new Error('不是界面控件：' + path);
  if (!target.alive) throw new Error('控件已销毁：' + path);
  return target;
}

// Load a chunk with the same Lua build; returns the error message, or null when it compiles.
function loadChunk(L, source, name) {
  const buf = to_luastring(String(source).replace(/^\uFEFF/, ''));
  const status = lauxlib.luaL_loadbuffer(L, buf, buf.length, to_luastring(name));
  return status === 0 ? null : (luaString(L, -1) || `load status ${status}`);
}

let compiler = null;
function compileErrors(sources) {
  compiler ??= lauxlib.luaL_newstate();
  return sources.map(source => withLuaStack(compiler, () => loadChunk(compiler, source, '@qianxing-client')));
}

// Run Lua in the script's own state and globals and return its first result.
function evaluate(code) {
  const L = script.env;
  return withLuaStack(L, () => {
    const error = loadChunk(L, code, '=query');
    if (error) throw new Error(error);
    // Each mounted script has globals of its own, which a chunk reads through its first upvalue.
    lua.lua_rawgeti(L, lua.LUA_REGISTRYINDEX, L.environment);
    lua.lua_setupvalue(L, -2, 1);
    if (lua.lua_pcall(L, 0, 1, 0) !== 0) throw new Error(luaString(L, -1));
    return plain(toJs(L, rt, -1));
  });
}

const commands = {
  compile({ sources }) { return { errors: compileErrors(sources) }; },
  async setup({ width, height, templates, params, variables, mapping, source, pointer }) {
    let layout, prototypes, device;
    if (pointer) {
      const { studioProject } = await import('./studio_gil.mjs');
      const { compileProject } = await import('../vendor/beyond/studio/play/compile.js');
      const { project } = await studioProject(pointer);
      layout = compileProject(project.assets?.server ?? project);
      if (width !== layout.canvasWidth || height !== layout.canvasHeight) throw Error('成品画布与点击尺寸不符');
      device = layout.device;
      prototypes = project.assets?.client ? compileProject(project.assets.client).templates : [];
    }
    rt = createRuntime({ canvasWidth: width, canvasHeight: height, ...(device ? {device} : {}) });
    if (pointer) {
      const { injectPlayPointer, paintList } = await import('../vendor/beyond/studio/play/session.js');
      paint = paintList;
      ({ renderPaintPng: render } = await import('../vendor/beyond/studio/host-png.js'));
      ({ checkDrawing } = await import('./studio_gil.mjs'));
      pointerSession = { runtime: rt };
      injectPointer = injectPlayPointer;
    }
    rt.serverBridge = {
      receiveFromClient(name, packed) {
        sent.push({ name, params: packed.map(p => plain(p.value)), types: packed.map(p => p.type) });
      },
    };
    for (const [key, value] of Object.entries(variables || {})) {
      const [scope, ...rest] = key.split(':');
      rt.serverVars[scope][rest.join(':')] = value;
    }
    if (layout) {
      for (const t of prototypes) rt.registerTemplate(t.prefabIndex, t);
      const tree = rt.addRoot(layout.root);
      walkControls(tree, c => { if (c.prefabIndex === pointer.root_guid) root = c; });
      if (!root) throw new Error('找不到成品界面的挂载位置');
    } else {
      for (const [guid, spec] of Object.entries(templates || {})) {
        rt.registerTemplate(Number(guid), { name: spec.name, kind: KINDS[spec.kind] || 'container', active: true });
      }
      root = rt.addRoot({ name: mapping, kind: 'container', active: true });
    }
    // The accessor shares the first line, so reported line numbers stay those of the source.
    script = rt.mountScript({ path: mapping.replace(/\.lua$/, ''), source: ACCESSOR + source, control: root, params: params || {} });
    return {};
  },
  tick({ dt }) { rt.step(dt); return {}; },
  lifecycle({ name }) {
    if (name === 'OnEnable' || name === 'OnDisable') {
      script.enabled = name === 'OnEnable';
      rt.syncScriptActivation(script);
    } else if (name === 'OnDestroy') rt.unmountScript(script);
    else throw new Error('OnInit/OnStart 由启动调用；重开请 invoke 实际重置函数');
    return {};
  },
  invoke({ name, args }) {
    if (script.invoke('__miliastra_value', [name]) === null) throw new Error('脚本方法不存在：' + name);
    return { value: plain(script.invoke(name, args || [])) };
  },
  screen({ capture }) {
    if (!pointerSession) throw new Error('坐标界面尚未启动');
    const rows = paint(pointerSession);
    const fields = rows.filter(p => p.text).slice(0, 24).map(p => Array.from(String(p.text)).slice(0, 128).join(''));
    const image = capture && render(rows, rt.canvasWidth, rt.canvasHeight, { background: 'transparent' });
    return { text: fields, image: image ? image.data.toString('base64') : null };
  },
  inspectText({ name, expected, capture }) {
    if (!pointerSession) throw new Error('坐标界面尚未启动');
    const snap = { paint: paint(pointerSession), canvasWidth: rt.canvasWidth, canvasHeight: rt.canvasHeight };
    const key = JSON.stringify(snap.paint);
    if (lastImage?.key !== key) {
      const image = render(snap.paint, rt.canvasWidth, rt.canvasHeight, { background: 'transparent' });
      lastImage = { key, image };
    }
    const { image } = lastImage;
    const issue = checkDrawing(snap, [{name, visible_text:expected}], render, image);
    if (issue) return { issue };
    return { width: rt.canvasWidth, height: rt.canvasHeight, image: capture ? image.data.toString('base64') : null };
  },
  tap({ x, y }) {
    if (!pointerSession) throw new Error('未启用坐标点击');
    if (!(Number.isFinite(x) && Number.isFinite(y) && x >= 0 && y >= 0 &&
          x < rt.canvasWidth && y < rt.canvasHeight)) throw new Error('点击位置在界面外');
    const hit = injectPointer(pointerSession, 'click', x, y, { silent: true });
    return { target: hit?.name ?? null };
  },
  fire({ path, family, event, data }) {
    const target = control(path);
    if (family === 'Key') return { handled: target.activeInHierarchy ? target.emitKey(event) : false };
    const d = data || {};
    const x = d.ui_x ?? 0, y = d.ui_y ?? 0, px = d.press_x ?? x, py = d.press_y ?? y;
    rt.injectCursor(target, event, rt.makeCursorEventData({
      x, y, pressX: px, pressY: py, deltaX: d.delta_x ?? x - px, deltaY: d.delta_y ?? y - py,
      dragging: d.dragging ?? false, touchId: d.touch_id ?? 0,
    }));
    return {};
  },
  receive({ name, params }) { rt.sendClientSignal(name, params); return {}; },
  variables({ rows, notify }) {
    for (const row of rows) rt.serverVars[row.scope][row.name] = row.value;
    if (notify) for (const row of rows) rt.notifyVarHandlers(row.scope, row.name);
    return {};
  },
  evaluate({ code }) { return { value: evaluate(code) }; },
  value({ path }) { return { value: plain(script.invoke('__miliastra_value', [path])) }; },
  packets() { return { packets: sent.splice(0) }; },
  labels() {
    const labels = [];
    for (const top of rt.roots) walkControls(top, c => {
      if (!c.alive || !c.activeInHierarchy || !['textbox', 'textwindow'].includes(c.kind)) return;
      for (let p = c; p; p = p.parent) if (!p.visible) return;
      labels.push({name: c.name, text: String(c.text ?? '')});
    });
    return {labels};
  },
  state() {
    return { logs: rt.logs.filter(row => row.level !== 'lua-error').map(row => row.text), live_controls: liveControls() };
  },
};

const lines = createInterface({ input: process.stdin });
for await (const line of lines) {
  if (!line.trim()) continue;
  const request = JSON.parse(line);
  let reply;
  try {
    const result = await commands[request.op](request);
    const errors = rt ? failures() : [];
    reply = errors.length ? { ok: false, error: errors[0] } : { ok: true, ...result };
  } catch (error) {
    if (rt) failures();
    reply = { ok: false, error: error && error.message ? error.message : String(error) };
  }
  process.stdout.write(JSON.stringify(reply) + '\n');
}

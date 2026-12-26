// Client Lua of a level in the plugin's own runtime (official Lua 5.3.6 in WebAssembly and the client API),
// driven by JSON lines on stdin. Needs nothing but Node 22, so it runs wherever Node runs.
import { createInterface } from 'node:readline';
import { readFileSync } from 'node:fs';
import { createRuntime, Control, Float, Ref } from './miliastra/client/runtime/runtime.mjs';
import { Lua, LuaError } from './miliastra/client/runtime/vm.mjs';
import { layers, apply } from './miliastra/client/runtime/layout.mjs';
import { paint } from './miliastra/client/runtime/paint.mjs';

const WASM = readFileSync(new URL('./miliastra/client/runtime/lua/lua.wasm', import.meta.url));
let rt = null, script = null, root = null, logged = 0, compiler = null;
const sent = [], layered = new Map();
let clock = null;      // the time a played level tells its scripts, so that a play goes the same way every time

function plain(value, depth = 0) {
  if (value === null || value === undefined || depth > 64) return null;
  if (value instanceof Float) return value.value;
  if (typeof value === 'bigint') return Number.isSafeInteger(Number(value)) ? Number(value) : String(value);
  if (value instanceof Ref) return { __function: true };
  if (value instanceof Control) return { __control: value.v.name, alive: value.alive };
  if (typeof value !== 'object') return value;
  if (value.__kind === 'Script') return { __script: true };
  if (value.__kind === 'EnumItem') return `Enum.${value.type}.${value.name}`;
  if (value.__kind) return { ['__' + value.__kind]: true };
  if (Array.isArray(value)) return value.map(item => plain(item, depth + 1));
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, plain(v, depth + 1)]));
}

function failures() {
  const fresh = rt.logs.slice(logged);
  logged = rt.logs.length;
  const errors = fresh.filter(row => row.level === 'lua-error').map(row => row.text);
  if (rt.mountErrors.length) errors.unshift(...rt.mountErrors.splice(0));
  return errors.filter((e, i) => errors.indexOf(e) === i);
}

const evaluate = code => rt.evaluate(script, code);
const read = path => evaluate('return ' + path)[0] ?? null;

function control(path) {
  const target = read(path);
  if (!(target instanceof Control)) throw new Error('不是界面控件：' + path);
  if (!target.alive) throw new Error('控件已销毁：' + path);
  return target;
}

function call(name, args) {
  return rt.vm.keep(() => {
    script.env.push();
    rt.vm.getField(-1, name);
    if (rt.vm.type(-1) !== 6) throw new Error('脚本方法不存在：' + name);
    const fn = rt.vm.ref(-1);
    try { return rt.vm.call(fn, args)[0] ?? null; } finally { fn.release(); }
  });
}

const spot = (row, sx, sy) => apply(row.matrix, row.box.left + row.box.width * sx, row.box.bottom + row.box.height * sy);
const PRESSES = ['CursorDown', 'CursorUp', 'CursorClick'];
const listens = target => PRESSES.some(name => target.cursor.get(name)?.length);

function words(top) {
  const found = [];
  top.walk(one => { if (one.alive && one.activeInHierarchy && one.v.visible !== false && one.v.text) found.push(String(one.v.text)); });
  return found.join(' ');
}

async function runtime(width, height, options = {}) {
  const made = await createRuntime({ wasm: WASM, width, height, ...options });
  made.serverBridge = { receiveFromClient(name, packed) { sent.push({ name, params: packed.map(p => plain(p.value)), types: packed.map(p => p.type) }); } };
  return made;
}

const commands = {
  async compile({ sources }) {
    compiler ??= await Lua.open(WASM);
    return { errors: sources.map(source => compiler.keep(() => { try { compiler.load(source, '@qianxing-client'); return null; } catch (error) { return error.message; } })) };
  },
  async setup({ width, height, templates, params, variables, mapping, source, project, root_guid }) {
    rt = await runtime(width, height);
    for (const [key, value] of Object.entries(variables || {})) {
      const [scope, ...rest] = key.split(':');
      (rt.serverVars[scope] ??= {})[rest.join(':')] = value;
    }
    if (project) {
      if (width !== project.canvas.width || height !== project.canvas.height) throw Error('成品画布与点击尺寸不符');
      for (const [index, spec] of Object.entries(project.templates || {})) rt.registerTemplate(Number(index), spec);
      const top = rt.addRoot(project.root);
      top.walk(c => { if (c.authoringId === root_guid) root = c; });
      if (!root) throw new Error('找不到成品界面的挂载位置');
    } else {
      for (const [guid, spec] of Object.entries(templates || {})) rt.registerTemplate(Number(guid), spec);
      root = rt.addRoot({ name: mapping, kind: 'container', anchorMinX: 0, anchorMinY: 0, anchorMaxX: 1, anchorMaxY: 1, sizeDeltaX: 0, sizeDeltaY: 0 });
    }
    script = rt.mountScript({ path: mapping, source, control: root, params: params || {} });
    return {};
  },
  // TAKE: hand over what was sent and what the screen says in the same answer.
  tick({ dt, take }) { if (clock !== null) clock += dt * 1000; rt.step(dt); return take ? { ...commands.packets(), ...commands.words() } : {}; },
  lifecycle({ name }) {
    if (name === 'OnEnable' || name === 'OnDisable') { script.enabled = name === 'OnEnable'; rt.settle(script); }
    else if (name === 'OnDestroy') rt.unmountScript(script);
    else throw new Error('OnInit/OnStart 由启动调用；重开请 invoke 实际重置函数');
    return {};
  },
  invoke({ name, args }) { return { value: plain(call(name, args || [])) }; },
  // What the screen shows, as the drawing list the plugin draws from.
  screen() {
    const rows = paint(rt);
    return { text: rows.filter(p => p.text).slice(0, 24).map(p => Array.from(String(p.text)).slice(0, 128).join('')), paint: rows, width: rt.width, height: rt.height };
  },
  tap({ x, y }) {
    if (!(Number.isFinite(x) && Number.isFinite(y) && x >= 0 && y >= 0 && x < rt.width && y < rt.height)) throw new Error('点击位置在界面外');
    rt.pointer = { x, y };
    const { control: hit } = rt.hit(x, y);
    if (hit && hit.v.interactable !== false && rt.cursorEventsEnabled()) {
      const data = rt.cursorData({ x, y });
      for (const type of PRESSES) rt.injectCursor(hit, type, data);
    }
    return { target: hit?.v.name ?? null };
  },
  fire({ path, family, event, data }) {
    const target = control(path);
    if (family === 'Key') {
      const list = target.keys.get(event) || [];
      let handled = false;
      if (target.activeInHierarchy) for (const fn of [...list]) if (rt.callback(fn)[0] === true) { handled = true; break; }
      return { handled };
    }
    const d = data || {};
    const x = d.ui_x ?? 0, y = d.ui_y ?? 0, px = d.press_x ?? x, py = d.press_y ?? y;
    rt.injectCursor(target, event, rt.cursorData({ x, y, pressX: px, pressY: py, dragging: d.dragging ?? false, touchId: d.touch_id ?? 0 }));
    return {};
  },
  // A whole screen: every script of the level can be required, each layer is put up with the scripts on its controls.
  async open({ width, height, templates, files, variables, now }) {
    clock = now;
    rt = await runtime(width, height, { now: () => Math.round(clock), clock: () => (clock - now) / 1000 });
    for (const row of variables) (rt.serverVars[row.scope] ??= {})[row.name] = row.value;
    for (const [guid, spec] of Object.entries(templates)) rt.registerTemplate(Number(guid), spec);
    for (const [path, source] of Object.entries(files)) rt.registerScriptFile(path, source);
    return {};
  },
  layer({ guid, spec, scripts }) {
    const top = rt.addRoot(spec);
    layered.set(guid, top);
    top.starting = true;
    for (const { path, source, on, params } of scripts) {
      let target = top;
      top.walk(one => { if (one.authoringId === on) target = one; });
      script = rt.mountScript({ path, source, control: target, params: params || {} });
    }
    top.starting = false;
    return {};
  },
  show({ guid, active }) { const top = layered.get(guid); if (top) rt.setActive(top, active); return {}; },
  // What a player can press now, with what covers a control taken into account.
  offers() {
    const controls = [], deaf = [], keys = new Set(), rows = layers(rt).filter(r => r.visible);
    for (const row of rows) {
      const { control: one, box } = row;
      for (const [name, list] of one.keys) if (list.length) keys.add(name);
      if (!listens(one) || one.v.interactable === false) continue;
      if (!rt.cursorEventsEnabled()) { deaf.push(one.v.name); continue; }
      const at = spot(row, .5, .5), top = rt.hit(at.x, at.y).control;
      controls.push({ id: one.id, name: one.v.name, text: words(one).slice(0, 60), covered: !!top && top !== one, width: box.width, height: box.height, x: at.x, y: at.y });
    }
    return { controls, deaf, keys: [...keys] };
  },
  // The control a click at X, Y (canvas units, y up) would reach, if it listens for clicks.
  hit({ x, y }) {
    const { control: one } = rt.hit(x, y);
    if (!one || !listens(one) || one.v.interactable === false || !rt.cursorEventsEnabled()) return {};
    return { id: one.id, name: one.v.name, text: words(one).slice(0, 60) };
  },
  press({ id, share }) {
    const row = layers(rt).find(({ control: one }) => one.id === id);
    if (!row) return { pressed: false };
    const { x, y } = spot(row, share[0], share[1]);
    rt.pointer = { x, y };
    for (const type of PRESSES) if (row.control.alive) rt.injectCursor(row.control, type, rt.cursorData({ x, y }));
    return { pressed: true };
  },
  words() { return { words: rt.roots.filter(r => r.alive).map(words).join(' ') }; },
  key({ name }) { rt.injectKey(name); return {}; },
  receive({ name, params, types }) { rt.sendClientSignal(name, params, types); return {}; },
  variables({ rows, notify }) {
    for (const row of rows) (rt.serverVars[row.scope] ??= {})[row.name] = row.value;
    if (notify) for (const row of rows) rt.notifyVarHandlers(row.scope, row.name);
    return {};
  },
  evaluate({ code }) { return { value: plain(evaluate(code)[0] ?? null) }; },
  value({ path }) { return { value: plain(read(path)) }; },
  packets() { return { packets: sent.splice(0) }; },
  labels() {
    const labels = [];
    rt.walk(c => {
      if (!c.alive || !c.activeInHierarchy || !['textbox', 'textwindow'].includes(c.kind)) return;
      for (let p = c; p; p = p.parent) if (!p.v.visible) return;
      labels.push({ name: c.v.name, text: String(c.v.text ?? '') });
    });
    return { labels };
  },
  state() {
    let live = 0;
    rt.walk(c => { if (c.alive) live += 1; });
    return { logs: rt.logs.filter(row => row.level !== 'lua-error').map(row => row.text), live_controls: live };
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
    reply = errors.length && !request.soft ? { ok: false, error: errors[0] } : { ok: true, ...result, ...(request.soft ? { errors } : {}) };
  } catch (error) {
    if (rt) failures();
    reply = { ok: false, error: error instanceof LuaError || error instanceof Error ? error.message : String(error) };
  }
  process.stdout.write(JSON.stringify(reply) + '\n');
}

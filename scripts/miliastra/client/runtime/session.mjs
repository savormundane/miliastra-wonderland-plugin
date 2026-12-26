// A played screen: the runtime with a project's controls and scripts, a clock, the pointer and keys, what the
// screen shows, and autotest cases (qxqy-autotest: timed events and assertions) run against it.
import { createRuntime, normalPath, Control } from './runtime.mjs';
import { paint, tree } from './paint.mjs';
import { contains } from './layout.mjs';

export const DEFAULT_DT = 1 / 30;
const EVENTS = new Set(['pointer', 'key', 'click', 'pause', 'resume', 'serverSet', 'serverSend']);
const ASSERTS = new Set(['log', 'control', 'var', 'signal', 'tree', 'lua', 'hit']);
const DRAG = 5;

const finite = (value, label) => {
  const n = Number(value);
  if (!Number.isFinite(n)) throw new Error(`${label} 需要有限数字`);
  return n;
};

export function normalizeCase(raw) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw new Error('用例需要是对象');
  if (raw.duration !== undefined && !(Number.isFinite(raw.duration) && raw.duration >= 0)) throw new Error('duration 需要非负有限数字');
  if ((raw.playerCount ?? 1) !== 1) throw new Error('界面试玩只有一名玩家；多人请用 game play');
  const events = (raw.events || []).map((row, i) => {
    const kind = String(row.kind || '');
    if (!EVENTS.has(kind)) throw new Error(`events[${i}] 的类型 ${kind || '(空)'} 不支持`);
    const p = { ...(row.payload || {}) };
    for (const key of ['type', 'x', 'y', 'deltaX', 'deltaY', 'typeName', 'key', 'name', 'entityType', 'value', 'params', 'target']) if (p[key] === undefined && row[key] !== undefined) p[key] = row[key];
    if (kind === 'pointer') { p.x = finite(p.x, 'pointer.x'); p.y = finite(p.y, 'pointer.y'); p.type = String(p.type || 'click'); }
    if (kind === 'key') { p.typeName = String(p.typeName || p.key || ''); if (!p.typeName) throw new Error('key 事件需要 typeName'); }
    if (kind === 'click' && !p.name) throw new Error('click 事件需要控件名');
    if (kind === 'serverSet' && (!p.entityType || !p.name)) throw new Error('serverSet 需要 entityType 和 name');
    if (kind === 'serverSend' && !p.name) throw new Error('serverSend 需要信号名');
    return { t: finite(row.t ?? 0, 'event.t'), source: String(row.source || 'user'), kind, payload: p };
  }).sort((a, b) => a.t - b.t);
  const asserts = (raw.asserts || []).map((row, i) => {
    const kind = String(row.kind || '');
    if (!ASSERTS.has(kind)) throw new Error(`asserts[${i}] 的类型 ${kind || '(空)'} 不支持`);
    const out = { ...row, kind };
    if (row.at !== undefined) out.at = finite(row.at, 'assert.at');
    if (kind === 'log' && !row.contains) throw new Error('log 断言需要 contains');
    if (kind === 'control' && (!row.field || !(row.id || row.name) || !('equals' in row))) throw new Error('control 断言需要 id 或 name、field 和 equals');
    if (kind === 'var' && (!row.entityType || !row.name || !('equals' in row))) throw new Error('var 断言需要 entityType、name 和 equals');
    if (kind === 'signal' && !row.name) throw new Error('signal 断言需要 name');
    if (kind === 'tree' && !row.name) throw new Error('tree 断言需要 name');
    if (kind === 'lua' && !String(row.source || '').trim()) throw new Error('lua 断言需要 source');
    if (kind === 'hit') { out.x = finite(row.x, 'assert.x'); out.y = finite(row.y, 'assert.y'); }
    return out;
  });
  return { format: 'qxqy-autotest', version: 1, name: String(raw.name || ''), dt: Number(raw.dt) > 0 ? Number(raw.dt) : DEFAULT_DT,
    ...(raw.duration !== undefined ? { duration: raw.duration } : {}), ...(raw.language ? { language: String(raw.language) } : {}), events, asserts };
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
function find(nodes, { id, name }) {
  for (const node of nodes || []) {
    if ((id && String(node.id) === String(id)) || (!id && name && node.name === name)) return node;
    const deeper = find(node.children, { id, name });
    if (deeper) return deeper;
  }
  return null;
}

export class Session {
  constructor({ wasm, project, scripts, now = () => Date.now() }) {
    this.wasm = wasm; this.project = project; this.mounts = scripts || []; this.now = now;
    this.rt = null; this.history = [];
  }

  get canvas() { return this.project.canvas || { id: 'pc-16-9', width: 1600, height: 900 }; }

  async start() {
    const { width, height } = this.canvas;
    this.rt = await createRuntime({ wasm: this.wasm, width, height, now: this.now, device: this.project.device || 'KeyboardAndMouse',
      stageMode: this.project.stageMode || 'Beyond' });
    this.rt.serverBridge = { receiveFromClient: () => {} };
    for (const [index, spec] of Object.entries(this.project.templates || {})) this.rt.registerTemplate(Number(index), spec);
    for (const [path, source] of Object.entries(this.project.files || {})) this.rt.registerScriptFile(path, source);
    for (const [scope, values] of Object.entries(this.project.variables || {})) Object.assign(this.rt.serverVars[scope] ??= {}, values);
    const root = this.rt.addRoot(this.project.root);
    root.starting = true;
    for (const mount of this.mounts) {
      let target = null;
      root.walk(c => { if (mount.control === undefined ? c === root : (String(c.authoringId) === String(mount.control) || c.v.name === mount.control)) target ??= c; });
      if (!target) { this.rt.mountErrors.push(`找不到挂载脚本 ${mount.path} 的控件 ${mount.control}`); continue; }
      this.rt.mountScript({ path: mount.path, source: mount.source, control: target, params: mount.params });
    }
    root.starting = false;
    this.history = [];
    this.pressed = null; this.hover = null;
    return this.snapshot({ paint: true, inspect: true });
  }

  step(dt) { this.rt.step(dt); }

  // The pointer, in canvas units with y up.
  pointer(type, x, y, { record = true } = {}) {
    const rt = this.rt;
    if (record) this.history.push({ t: rt.time, source: 'user', kind: 'pointer', payload: { type, x, y } });
    if (type === 'click') { this.pointer('down', x, y, { record: false }); this.pointer('up', x, y, { record: false }); return; }
    rt.pointer = { x, y };
    if (!rt.cursorEventsEnabled()) return;
    const data = extra => rt.cursorData({ x, y, pressX: this.pressed?.x ?? x, pressY: this.pressed?.y ?? y, ...extra });
    const target = rt.hit(x, y).control;
    const usable = c => c && c.alive && c.activeInHierarchy && c.v.interactable !== false;
    if (type === 'move') {
      if (target !== this.hover) {
        if (this.hover && usable(this.hover)) { this.hover.hover = false; rt.injectCursor(this.hover, 'CursorExit', data()); }
        this.hover = target;
        if (usable(target)) { target.hover = true; rt.injectCursor(target, 'CursorEnter', data()); }
      }
      const p = this.pressed;
      if (p && usable(p.control)) {
        if (!p.dragging && Math.hypot(x - p.x, y - p.y) >= DRAG) { p.dragging = true; rt.injectCursor(p.control, 'CursorBeginDrag', data({ dragging: true })); }
        if (p.dragging) rt.injectCursor(p.control, 'CursorDrag', data({ dragging: true }));
      }
    } else if (type === 'down') {
      this.pressed = { x, y, control: target, dragging: false };
      if (usable(target)) { target.pressed = true; rt.injectCursor(target, 'CursorDown', data()); }
    } else if (type === 'up') {
      const p = this.pressed;
      this.pressed = null;
      if (p && usable(p.control)) {
        p.control.pressed = false;
        rt.injectCursor(p.control, 'CursorUp', data({ dragging: p.dragging }));
        if (p.dragging) rt.injectCursor(p.control, 'CursorEndDrag', data({ dragging: true }));
        else if (target === p.control) rt.injectCursor(p.control, 'CursorClick', data());
      } else if (p?.control) p.control.pressed = false;
    }
  }

  click(name) {
    const rt = this.rt;
    let target = null;
    rt.walk(c => { if (!target && c.alive && c.activeInHierarchy && c.v.name === name) target = c; });
    if (!target) throw new Error('找不到要点击的控件 ' + name);
    for (const type of ['CursorDown', 'CursorUp', 'CursorClick']) rt.injectCursor(target, type, rt.cursorData());
  }

  key(name) { this.history.push({ t: this.rt.time, source: 'user', kind: 'key', payload: { typeName: name } }); return this.rt.injectKey(name); }

  apply(event) {
    const p = event.payload, rt = this.rt;
    if (event.kind === 'pointer') this.pointer(p.type, p.x, p.y, { record: false });
    else if (event.kind === 'key') rt.injectKey(p.typeName);
    else if (event.kind === 'click') this.click(p.name);
    else if (event.kind === 'pause') rt.paused = true;
    else if (event.kind === 'resume') rt.paused = false;
    else if (event.kind === 'serverSet') { (rt.serverVars[p.entityType] ??= {})[p.name] = p.value; rt.notifyVarHandlers(p.entityType, p.name); }
    else if (event.kind === 'serverSend') rt.sendClientSignal(p.name, p.params || [], p.types || []);
  }

  probe(x, y) {
    const { control, stack } = this.rt.hit(x, y);
    return { target: control ? { targetName: control.v.name, targetId: control.id } : null, stack };
  }

  snapshot({ paint: withPaint = false, inspect = false } = {}) {
    const rt = this.rt;
    const vars = Object.fromEntries(Object.entries(rt.serverVars).map(([scope, bag]) => [scope, Object.fromEntries(Object.entries(bag).map(([k, v]) => [k, { value: v }]))]));
    return {
      running: true, time: rt.time, frame: rt.frame, canvasId: this.canvas.id, canvasWidth: rt.width, canvasHeight: rt.height,
      logs: rt.logs, mountError: rt.mountErrors[0] ?? null,
      server: { vars, inbound: rt.inbound, outbound: rt.outbound, logs: [] },
      ...(withPaint ? { paint: paint(rt) } : {}), ...(inspect ? { tree: tree(rt) } : {}),
    };
  }

  judge(row, snap) {
    const k = row.kind;
    if (k === 'hit') {
      const { target, stack } = this.probe(row.x, row.y), actual = target?.targetName ?? null;
      const ok = actual === row.equals && (row.id === undefined || String(target?.targetId) === String(row.id));
      return { ok, actual, expected: row.equals, message: ok ? '' : `(${row.x}, ${row.y}) ` + stack.map(s => `${s.name}#${s.id} [${s.reason}]`).join(' → ') };
    }
    if (k === 'log') {
      const hit = snap.logs.some(l => (!row.level || l.level === row.level) && l.text.includes(row.contains));
      return hit ? { ok: true, actual: row.contains } : { ok: false, actual: snap.logs.slice(-8).map(l => l.text), expected: row.contains };
    }
    if (k === 'control') {
      const node = find(snap.tree, row);
      if (!node) return { ok: false, actual: null, expected: row.equals, message: `找不到控件 ${row.id || row.name}` };
      const actual = row.field in node ? node[row.field] : node.box?.[row.field];
      return same(actual, row.equals) ? { ok: true, actual } : { ok: false, actual, expected: row.equals };
    }
    if (k === 'var') {
      const bag = snap.server.vars[row.entityType];
      const actual = bag && row.name in bag ? bag[row.name].value : null;
      return same(actual, row.equals) ? { ok: true, actual } : { ok: false, actual, expected: row.equals };
    }
    if (k === 'signal') {
      const list = row.direction === 'outbound' ? snap.server.outbound : snap.server.inbound;
      const hit = list.find(s => s.name === row.name && (row.values === undefined || same(s.values, row.values)));
      return hit ? { ok: true, actual: hit.values } : { ok: false, actual: list.map(s => ({ name: s.name, values: s.values })), expected: { name: row.name, values: row.values ?? null } };
    }
    if (k === 'tree') {
      const exists = !!find(snap.tree, { name: row.name });
      return exists === (row.exists !== false) ? { ok: true, actual: exists } : { ok: false, actual: exists, expected: row.exists !== false };
    }
    if (k === 'lua') return this.luaAssert(row.source, snap);
    return { ok: false, message: '不支持的断言 ' + k };
  }

  // A Lua check reads the screen through `query`.
  luaAssert(source, snap) {
    const rt = this.rt, vm = rt.vm;
    const control = name => {
      const node = find(snap.tree, { name: String(name) });
      return node ? { id: node.id, name: node.name, kind: node.kind, active: node.active, visible: node.visible, pressed: node.pressed, text: node.text ?? null, interactable: node.interactable ?? null } : null;
    };
    const query = {
      var: (scope, name) => snap.server.vars[scope]?.[name]?.value ?? null,
      logs: () => snap.logs.map(l => l.text),
      logContains: text => snap.logs.some(l => l.text.includes(String(text))),
      serverLogs: () => [], serverLogContains: () => false,
      control, signals: direction => (direction === 'outbound' ? snap.server.outbound : snap.server.inbound),
    };
    try {
      vm.keep(() => {
        vm.load(source, '=assert');
        rt.moduleEnv.push(); vm.pcall(0, 1);
        vm.push(query); vm.setField(-2, 'query');
        if (!vm.api.lua_setupvalue(vm.L, -2, 1)) vm.pop(1);
        vm.pcall(0, 0);
      });
      return { ok: true, actual: true };
    } catch (error) {
      if (error instanceof WebAssembly.Exception) throw error;
      return { ok: false, message: error.message };
    }
  }

  // Run a case from a fresh start: events at their times, assertions at theirs; stop at the first failure.
  async runCase(raw) {
    const spec = normalizeCase(raw);
    await this.start();
    if (spec.language) this.rt.language = spec.language;
    const dt = spec.dt, events = spec.events, asserts = spec.asserts.map(a => ({ ...a }));
    const end = Math.max(spec.duration ?? 0, ...events.map(e => e.t), ...asserts.map(a => a.at ?? 0), 0);
    const tree = asserts.some(a => ['control', 'tree', 'lua'].includes(a.kind));
    let time = 0, tick = 0, next = 0, snap = this.snapshot({ inspect: tree });
    const results = [];
    const due = () => {
      while (next < events.length && events[next].t <= time + 1e-9) { this.apply(events[next++]); snap = this.snapshot({ inspect: tree }); }
      for (const a of asserts) {
        if (a.done || (a.at ?? 0) > time + 1e-9) continue;
        a.done = true;
        const judged = this.judge(a, snap);
        results.push({ kind: a.kind, at: a.at ?? 0, ok: !!judged.ok, actual: judged.actual ?? null, expected: judged.expected ?? null, message: judged.message || '' });
        if (!judged.ok) return true;
      }
      return false;
    };
    let failed = due();
    while (!failed && time + 1e-9 < end) {
      this.step(dt);
      time = ++tick * dt;
      snap = this.snapshot({ inspect: tree });
      failed = due();
    }
    return { format: spec.format, name: spec.name, passed: !failed && results.every(r => r.ok), failedAt: failed ? time : null,
      frame: snap.frame, results, snapshot: { time: snap.time, frame: snap.frame, logs: snap.logs, server: snap.server } };
  }

  // What was done in this session as a case that replays it.
  saveCase(name) {
    return { format: 'qxqy-autotest', version: 1, name, playerCount: 1, dt: DEFAULT_DT, events: this.history.map(e => ({ ...e })), asserts: [] };
  }
}

export { normalPath, Control, contains };

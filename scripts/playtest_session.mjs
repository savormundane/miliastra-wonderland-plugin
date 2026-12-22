// Replay the desktop's submitted batches, including idle steps and press/release in one tick.
// Only the Studio driver interprets input. A recording never supplies scripts or assertions.
import {createHash} from 'node:crypto';
import {appendFileSync, writeFileSync} from 'node:fs';
import {dirname, join} from 'node:path';

const digest = value => createHash('sha256').update(value).digest('hex');

export function advance(studio, elapsed) {
  let remaining = Math.min(elapsed, 0.25);
  while (remaining > 0) {
    const dt = Math.min(1 / 30, remaining);
    studio.playStep(dt, {observe: false});
    remaining -= dt;
  }
}

export function checkFrame(snap) {
  const error = snap.mountError || snap.logs.find(log => log.level === 'lua-error');
  if (error) throw new Error(error.text || String(error));
}

function pressedControl(tree) {
  const pressed = [];
  function visit(node) {
    if (node.pressed) pressed.push(node);
    for (const child of node.children || []) visit(child);
  }
  tree.forEach(visit);
  if (pressed.length !== 1) return null;
  const {id, authoringId, name, kind, box} = pressed[0];
  return {id, authoring_id: authoringId ?? null, name, kind, box};
}

function textChanges(before, after) {
  const changes = [];
  for (const id of new Set([...before.keys(), ...after.keys()])) {
    const a = before.get(id), b = after.get(id);
    if (a?.text !== b?.text || a?.name !== b?.name) {
      changes.push({id, name: b?.name ?? a.name, before: a?.text ?? null, after: b?.text ?? null,
        no_visible_lines: !!b?.noLines});
    }
  }
  return changes;
}

function observations(snap, names, pressed) {
  const byName = new Map(names.map(name => [name, []]));
  const paint = new Map(snap.paint.map(item => [item.id, item]));
  function visit(node) {
    byName.get(node.name)?.push(node);
    for (const child of node.children || []) visit(child);
  }
  snap.tree.forEach(visit);
  return Object.fromEntries([...byName].map(([name, matches]) => {
    if (matches.length !== 1) return [name, {status: matches.length ? 'ambiguous' : 'missing'}];
    const node = matches[0];
    const {id, kind, box, active, visible, activeInHierarchy, interactable, raycastTarget, text} = node;
    // Runtime IDs may change across builds. Restrict the comparison to the bound control.
    const drawing = paint.get(id);
    const state = digest(JSON.stringify({kind, box, active, visible, activeInHierarchy, interactable,
      raycastTarget, text, drawing: drawing && {...drawing, id: undefined}}));
    return [name, {status: 'observed', state, pressed: pressed?.id === id,
      text: typeof text === 'string' ? text.slice(0, 256).toWellFormed() : null}];
  }));
}

export function recordingSession(studio, render, destination, expectedCanvas, observedControls = [], traceActions = false) {
  // Only an explicitly started desktop recording gets a scratch journal. Discard and replay never publish it.
  const journal = expectedCanvas ? () => {} : row =>
    appendFileSync(join(dirname(destination), 'session.jsonl'), JSON.stringify(row)+'\n');
  journal({kind:'begin'});
  const inspect = observedControls.length > 0;
  const initial = studio.playStart({paint: true, inspect});
  checkFrame(initial);
  const canvas = {id: initial.canvasId, width: initial.canvasWidth, height: initial.canvasHeight};
  if (expectedCanvas && Object.keys(canvas).some(k => expectedCanvas[k] !== canvas[k])) {
    throw new Error('画布预设或尺寸不同，无法按原坐标复盘。');
  }

  const batches = [], points = [], images = new Set();
  let inputCount = 0, imageBytes = 0, pressed = null, last = null, labels = new Map();
  let lastPaint = null, lastImage = null;
  let logCount = 0;
  function checkpoint(kind, note = null, snap = studio.playGet({paint: true, compact: true, inspect})) {
    checkFrame(snap);
    const paint = digest(JSON.stringify(snap.paint));
    if (paint !== lastPaint) {
      const {data} = render(snap.paint, canvas.width, canvas.height, {background: 'transparent'});
      lastImage = digest(data);
      if (!images.has(lastImage)) {
        if (imageBytes + data.length <= 128 * 1024 * 1024) {
          writeFileSync(join(dirname(destination), lastImage + '.png'), data, {flag: 'wx'});
          images.add(lastImage);
          imageBytes += data.length;
        } else {
          lastImage = null; // Keep inputs and observations even after the screenshot budget.
        }
      }
      lastPaint = paint;
    }
    // Text can change without leaving a single pixel (e.g. a box too short for one line).
    const texts = snap.paint.filter(p => typeof p.text === 'string');
    const text_sha256 = digest(JSON.stringify(texts.map(p => [p.name, p.text]).sort()));
    const current = new Map(texts.map(p => [p.id, {name: p.name, text: p.text,
      noLines: p.text.length > 0 && p.textLayout?.visibleLineCount === 0}]));
    const changes = textChanges(labels, current);
    labels = current;
    const excerpt = changes.slice(0, 12).map(change => ({...change,
      before: change.before?.slice(0, 256).toWellFormed() ?? null,
      after: change.after?.slice(0, 256).toWellFormed() ?? null}));
    const extra = inspect ? {controls: observations(snap, observedControls,
      kind === 'release' ? last?.down?.control : null)} : {};
    let logs = snap.logs;
    if (traceActions) {
      // Compact snapshots contain only the last 100 lines. Never lose an earlier decision in a burst.
      if (logs.length >= 100) logs = studio.playGet().logs;
      const action = log => log.level === 'info' && log.text.startsWith('MW.ACTION.1\t');
      extra.action_logs = logs.slice(logCount).filter(action).map(log => [log.time, log.text]);
      logCount = logs.length;
      logs = logs.filter(log => !action(log));
    }
    const recent_logs = logs.slice(-3).map(({level, time, text}) =>
      ({level, at: time, text: text.slice(0, 256).toWellFormed()}));
    points.push({kind, at: snap.time, frame: snap.frame, event: inputCount, note, ...extra,
      pointer: last, paint, image: lastImage, text_sha256, changes: excerpt, change_count: changes.length, recent_logs});
    journal({kind:'point', at:snap.time, frame:snap.frame, event:inputCount, image:lastImage,
      changes:excerpt, recent_logs, pointer:last});
  }
  checkpoint('start', null, initial);

  function submit(elapsed, events, note) {
    if (note !== null) journal({kind:'note', note, event:inputCount+events.length});
    advance(studio, elapsed);
    for (const [type, x, y] of events) {
      journal({kind:'input', event:inputCount+1, type, x, y, elapsed, target:pressed?.control?.name ?? null});
      studio.playPointer(type, x, y, {observe: false});
      inputCount++;
      if (type === 'down') {
        pressed = {x, y, control: pressedControl(studio.playGet({inspect: true, compact: true}).tree)};
      } else if (type === 'up') {
        last = {x, y, down: pressed};
        pressed = null;
        checkpoint('release');
      }
    }
    if (note !== null) checkpoint('mark', note);
    batches.push([elapsed, inputCount, note]);
  }

  function finish() {
    checkpoint('end');
    checkFrame(studio.playGet());
    // The recording keeps its own canvas; the desktop never changes the viewer or the language.
    const {canvasId, initialViewPlayerIndex, language, ...saved} = studio.playSaveCase({name: '桌面试玩'});
    if (saved.events.length !== inputCount) throw new Error('试玩输入记录不完整。');
    // A pointer event alone does not establish who operated the desktop.
    for (const event of saved.events) event.source = 'desktop';
    saved.duration = points.at(-1).at;
    writeFileSync(destination, JSON.stringify({canvas, batches, case: saved, points}), {flag: 'wx'});
  }
  return {submit, finish};
}

export function replaySession(studio, render, destination, recording, observedControls, traceActions) {
  const session = recordingSession(studio, render, destination, recording.canvas, observedControls, traceActions);
  let index = 0;
  for (const [elapsed, end, note] of recording.batches) {
    const events = recording.case.events.slice(index, end).map(({payload}) => [payload.type, payload.x, payload.y]);
    session.submit(elapsed, events, note);
    index = end;
  }
  session.finish();
}

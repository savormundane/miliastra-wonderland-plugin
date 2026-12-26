// Tween and TweenSequence of the client API, and the easing curves of Enum.EaseType.
const { PI, sin, cos, sqrt, pow } = Math;
const back = 1.70158, backInOut = back * 1.525, elastic = (2 * PI) / 3, elasticInOut = (2 * PI) / 4.5;
function bounceOut(t) {
  if (t < 1 / 2.75) return 7.5625 * t * t;
  if (t < 2 / 2.75) return 7.5625 * (t -= 1.5 / 2.75) * t + 0.75;
  if (t < 2.5 / 2.75) return 7.5625 * (t -= 2.25 / 2.75) * t + 0.9375;
  return 7.5625 * (t -= 2.625 / 2.75) * t + 0.984375;
}
const curves = {
  Linear: t => t,
  Sine: [t => 1 - cos(t * PI / 2), t => sin(t * PI / 2), t => -(cos(PI * t) - 1) / 2],
  Quad: [t => t * t, t => 1 - (1 - t) * (1 - t), t => t < .5 ? 2 * t * t : 1 - pow(-2 * t + 2, 2) / 2],
  Cubic: [t => t ** 3, t => 1 - (1 - t) ** 3, t => t < .5 ? 4 * t ** 3 : 1 - pow(-2 * t + 2, 3) / 2],
  Quart: [t => t ** 4, t => 1 - (1 - t) ** 4, t => t < .5 ? 8 * t ** 4 : 1 - pow(-2 * t + 2, 4) / 2],
  Quint: [t => t ** 5, t => 1 - (1 - t) ** 5, t => t < .5 ? 16 * t ** 5 : 1 - pow(-2 * t + 2, 5) / 2],
  Expo: [t => t === 0 ? 0 : pow(2, 10 * t - 10), t => t === 1 ? 1 : 1 - pow(2, -10 * t),
    t => t === 0 ? 0 : t === 1 ? 1 : t < .5 ? pow(2, 20 * t - 10) / 2 : (2 - pow(2, -20 * t + 10)) / 2],
  Circ: [t => 1 - sqrt(1 - t * t), t => sqrt(1 - (t - 1) ** 2),
    t => t < .5 ? (1 - sqrt(1 - (2 * t) ** 2)) / 2 : (sqrt(1 - (-2 * t + 2) ** 2) + 1) / 2],
  Back: [t => (back + 1) * t ** 3 - back * t * t, t => 1 + (back + 1) * (t - 1) ** 3 + back * (t - 1) ** 2,
    t => t < .5 ? ((2 * t) ** 2 * ((backInOut + 1) * 2 * t - backInOut)) / 2 : ((2 * t - 2) ** 2 * ((backInOut + 1) * (t * 2 - 2) + backInOut) + 2) / 2],
  Elastic: [t => t === 0 || t === 1 ? t : -pow(2, 10 * t - 10) * sin((t * 10 - 10.75) * elastic),
    t => t === 0 || t === 1 ? t : pow(2, -10 * t) * sin((t * 10 - .75) * elastic) + 1,
    t => t === 0 || t === 1 ? t : t < .5 ? -(pow(2, 20 * t - 10) * sin((20 * t - 11.125) * elasticInOut)) / 2
      : (pow(2, -20 * t + 10) * sin((20 * t - 11.125) * elasticInOut)) / 2 + 1],
  Bounce: [t => 1 - bounceOut(1 - t), bounceOut, t => t < .5 ? (1 - bounceOut(1 - 2 * t)) / 2 : (1 + bounceOut(2 * t - 1)) / 2],
};
export function ease(name, t) {
  if (name === 'Linear' || !name) return t;
  const m = /^(InOut|In|Out)(\w+)$/.exec(name);
  const family = m && curves[m[2]];
  return family ? family[{ In: 0, Out: 1, InOut: 2 }[m[1]]](t) : t;
}

const COLOR = new Set(['imageColor', 'fontColor', 'bgColor', 'outlineColor']);
const WHOLE = new Set(['fontSize', 'minimumFontSize']);

function blend(field, from, to, k) {
  if (COLOR.has(field)) {
    let out = 0;
    for (let shift = 24; shift >= 0; shift -= 8) {
      const a = (from >>> shift) & 255, b = (to >>> shift) & 255;
      out = out * 256 + Math.trunc(a + (b - a) * k);
    }
    return out;
  }
  const value = from + (to - from) * k;
  return WHOLE.has(field) ? Math.trunc(value) : value;
}

// One Tween: fields of one control from where they are when it starts to the targets, over a duration.
export class Tween {
  constructor(rt, control, targets, duration) {
    this.__kind = 'Tween';
    this.rt = rt; this.control = control; this.targets = targets; this.duration = Math.max(0, duration);
    this.easeName = 'Linear'; this.loops = 1; this.relative = false;
    this.state = 'idle'; this.elapsed = 0; this.round = 0; this.onComplete = null; this.onStep = null;
    this.start = null; this.inSequence = false;
  }
  capture() {
    this.start = {};
    for (const field of Object.keys(this.targets)) this.start[field] = this.control.tweenValue(field);
  }
  apply(k) {
    if (!this.control.alive) return;
    for (const [field, target] of Object.entries(this.targets)) {
      const from = this.start[field];
      const to = this.relative && !COLOR.has(field) ? from + target : target;
      this.control.tweenWrite(field, k >= 1 ? (WHOLE.has(field) ? Math.trunc(to) : to) : blend(field, from, to, ease(this.easeName, k)));
    }
  }
  Play() {
    if (this.state === 'killed' || this.state === 'complete' || this.state === 'playing' || this.state === 'paused') return this;
    this.capture();
    this.state = 'playing';
    this.elapsed = 0;
    this.round = 0;
    this.fresh = true;
    if (!this.inSequence) this.rt.tweens.add(this);
    return this;
  }
  // Advance by dt; true while it still runs.
  advance(dt) {
    if (this.state !== 'playing') return false;
    if (this.fresh && this.duration === 0) { this.fresh = false; return true; }
    this.fresh = false;
    this.elapsed += dt;
    if (this.duration > 0 && this.elapsed < this.duration) { this.apply(this.elapsed / this.duration); return true; }
    this.apply(1);
    this.round += 1;
    this.rt.callback(this.onStep);
    if (this.state !== 'playing') return false;
    if (this.loops < 0 || this.round < this.loops) { this.elapsed = 0; return true; }
    this.finish();
    return false;
  }
  finish() {
    this.state = 'complete';
    this.rt.tweens.delete(this);
    this.rt.callback(this.onComplete);
  }
  Complete() {
    if (this.state !== 'playing' && this.state !== 'paused' && this.state !== 'idle') return;
    if (!this.start) this.capture();
    this.apply(1);
    this.rt.callback(this.onStep);
    this.finish();
  }
  Kill(complete) {
    if (this.state === 'killed' || this.state === 'complete') return;
    if (complete) return this.Complete();
    this.state = 'killed';
    this.rt.tweens.delete(this);
  }
  Pause() { if (this.state === 'playing') this.state = 'paused'; }
  Resume() { if (this.state === 'paused') this.state = 'playing'; }
  Restart() {
    if (this.state === 'killed') return;
    if (this.start) this.apply(0);
    this.state = 'idle';
    this.Play();
  }
  SetEase(name) { this.easeName = name; return this; }
  SetLoops(n) { this.loops = n; return this; }
  SetRelative(on) { this.relative = !!on; return this; }
  SetOnComplete(fn) { this.onComplete = fn; return this; }
  SetOnStepComplete(fn) { this.onStep = fn; return this; }
}

// A timeline of tweens, waits and callbacks.
export class TweenSequence {
  constructor(rt) {
    this.__kind = 'TweenSequence';
    this.rt = rt; this.items = []; this.cursor = 0; this.group = null; this.joined = false;
    this.loops = 1; this.state = 'idle'; this.elapsed = 0; this.round = 0; this.onComplete = null; this.onStep = null;
  }
  get length() { return Math.max(this.cursor, ...this.items.map(i => i.at + i.span)); }
  add(item) { this.items.push(item); return this; }
  slot(tween) {
    tween.inSequence = true;
    return tween.duration * (tween.loops < 0 ? 1 : tween.loops);
  }
  Append(tween) {
    const span = this.slot(tween);
    this.group = this.cursor; this.joined = false;
    this.add({ at: this.cursor, span, tween });
    this.cursor += span;
    return this;
  }
  Join(tween) {
    const span = this.slot(tween);
    if (this.joined) return this;          // only the first Join of a group runs
    const at = this.group ?? this.cursor;
    this.joined = true;
    this.add({ at, span, tween });
    this.cursor = Math.max(this.cursor, at + span);
    return this;
  }
  AppendInterval(seconds) { this.group = this.cursor; this.joined = false; this.cursor += Math.max(0, seconds); return this; }
  AppendCallback(fn) { this.group = this.cursor; this.joined = false; return this.add({ at: this.cursor, span: 0, fn }); }
  Insert(at, tween) { return this.add({ at: Math.max(0, at), span: this.slot(tween), tween }); }
  InsertCallback(at, fn) { return this.add({ at: Math.max(0, at), span: 0, fn }); }
  SetLoops(n) { this.loops = n; return this; }
  SetOnComplete(fn) { this.onComplete = fn; return this; }
  SetOnStepComplete(fn) { this.onStep = fn; return this; }
  Play() {
    if (this.state !== 'idle') return this;
    this.state = 'playing'; this.elapsed = 0; this.round = 0;
    for (const item of this.items) item.done = item.started = false;
    this.rt.tweens.add(this);
    this.fresh = true;
    return this;
  }
  run(until) {
    // In time order: tweens that end, callbacks, tweens that start, then those under way.
    const due = this.items.filter(i => !i.done && i.at <= until + 1e-9).sort((a, b) => a.at - b.at);
    for (const item of due) {
      if (this.state !== 'playing' && this.state !== 'finishing') return;
      if (item.fn) { item.done = true; this.rt.callback(item.fn); continue; }
      const t = item.tween;
      if (!item.started) { item.started = true; t.capture(); t.state = 'playing'; t.elapsed = 0; t.round = 0; }
      const local = until - item.at;
      if (local >= item.span - 1e-9) {
        t.apply(1); item.done = true;
        this.rt.callback(t.onStep);
        if (t.state === 'playing') { t.state = 'complete'; this.rt.callback(t.onComplete); }
      } else if (t.duration > 0) {
        const within = local % t.duration;
        t.apply(within / t.duration);
      }
    }
  }
  advance(dt) {
    if (this.state !== 'playing') return false;
    if (this.fresh) { this.fresh = false; if (dt === 0) return true; }
    this.elapsed += dt;
    const length = this.length;
    this.run(Math.min(this.elapsed, length));
    if (this.state !== 'playing') return false;
    if (this.elapsed < length) return true;
    this.round += 1;
    this.rt.callback(this.onStep);
    if (this.state !== 'playing') return false;
    if (this.loops < 0 || this.round < this.loops) {
      for (const item of this.items) { item.done = item.started = false; if (item.tween?.start) item.tween.apply(0); }
      this.elapsed = 0;
      return true;
    }
    this.state = 'complete';
    this.rt.tweens.delete(this);
    this.rt.callback(this.onComplete);
    return false;
  }
  Complete() {
    if (this.state === 'complete' || this.state === 'killed') return;
    this.state = 'finishing';
    this.run(this.length);
    this.state = 'complete';
    this.rt.tweens.delete(this);
    this.rt.callback(this.onStep);
    this.rt.callback(this.onComplete);
  }
  Kill(complete) {
    if (this.state === 'complete' || this.state === 'killed') return;
    if (complete) return this.Complete();
    this.state = 'killed';
    this.rt.tweens.delete(this);
  }
  Pause() { if (this.state === 'playing') this.state = 'paused'; }
  Resume() { if (this.state === 'paused') this.state = 'playing'; }
  Restart() {
    if (this.state === 'killed') return;
    for (const item of this.items) if (item.tween?.start) item.tween.apply(0);
    this.state = 'idle';
    this.Play();
  }
}

// Draws a picture with a limited number of turned rectangles, ellipses and triangles, the shapes interface image controls have.
// stdin: one line of JSON {width, height, count, effort, least, kinds, seed, opacity}, then width*height*4 bytes of RGBA.
// stdout: JSON {shapes: [[kind, cx, cy, w, h, degrees, r, g, b, a], ...] bottom to top, error, history}.
import {readFileSync} from 'node:fs';

const input = readFileSync(0);
const cut = input.indexOf(10);
const cfg = JSON.parse(input.subarray(0, cut).toString('utf8'));
const W = cfg.width, H = cfg.height, N = W * H, bytes = input.subarray(cut + 1);
let seed = (cfg.seed ?? 1) >>> 0;
const rnd = () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
const gauss = () => Math.sqrt(-2 * Math.log(1 - rnd())) * Math.cos(6.283185307 * rnd());

const goal = new Float32Array(N * 4);
for (let i = 0; i < N; i++) {
  const a = bytes[i * 4 + 3] / 255;
  for (let c = 0; c < 3; c++) goal[i * 4 + c] = bytes[i * 4 + c] / 255 * a;
  goal[i * 4 + 3] = a;
}

// A shape covers one run of pixels in every row: from L to R, with partly covered pixels at both ends.
const L = new Float64Array(H), R = new Float64Array(H);
let top = 0, bottom = 0, out = false, work = 0;     // work: pixels looked at, the clock of the search, so that every computer draws the same
function rows(s) {
  const rad = s.t * Math.PI / 180, co = Math.cos(rad), si = Math.sin(rad), a = s.w / 2, b = s.h / 2;
  if (s.k === 'ellipse') {
    const ey = Math.hypot(a * si, b * co);
    out = s.y - ey < 0 || s.y + ey > H;
    top = Math.max(0, Math.ceil(s.y - ey - .5)); bottom = Math.min(H - 1, Math.floor(s.y + ey - .5));
    for (let y = top; y <= bottom; y++) {
      const v = (y + .5 - s.y) / ey, mid = s.x + v * (a * a - b * b) * co * si / ey, half = a * b / ey * Math.sqrt(Math.max(0, 1 - v * v));
      L[y] = mid - half; R[y] = mid + half;
    }
    return;
  }
  const local = s.k === 'triangle' ? [[0, -b], [a, b], [-a, b]] : [[-a, -b], [a, -b], [a, b], [-a, b]];
  const p = local.map(([x, y]) => [s.x + x * co - y * si, s.y + x * si + y * co]);
  let lo = Infinity, hi = -Infinity;
  for (const q of p) { if (q[1] < lo) lo = q[1]; if (q[1] > hi) hi = q[1]; }
  out = lo < 0 || hi > H;
  top = Math.max(0, Math.ceil(lo - .5)); bottom = Math.min(H - 1, Math.floor(hi - .5));
  for (let y = top; y <= bottom; y++) { L[y] = Infinity; R[y] = -Infinity; }
  for (let i = 0; i < p.length; i++) {
    let [x0, y0] = p[i], [x1, y1] = p[(i + 1) % p.length];
    if (y0 > y1) [x0, y0, x1, y1] = [x1, y1, x0, y0];
    if (y1 - y0 < 1e-9) continue;
    const from = Math.max(top, Math.ceil(y0 - .5)), to = Math.min(bottom, Math.floor(y1 - .5)), k = (x1 - x0) / (y1 - y0);
    for (let y = from; y <= to; y++) { const x = x0 + (y + .5 - y0) * k; if (x < L[y]) L[y] = x; if (x > R[y]) R[y] = x; }
  }
}
const cover = (x, l, r) => Math.min(x + 1, r) - Math.max(x, l);

const LEAST = cfg.least ?? .05;     // a shape that makes less than this many pixels right is not worth a control
const SOLID = 4;     // something where the picture is empty is worse than a colour that is off: it shows against any background

// What is under a shape (B), and what the shapes over it let through (T) and add (C), inside one box.
const B = new Float32Array(N * 4), C = new Float32Array(N * 4), T = new Float32Array(N), rest = new Float32Array(N * 4);
const box = {x0: 0, y0: 0, x1: W - 1, y1: H - 1};
const E = new Float64Array(3);
let coverage = 0;

/** How much less wrong the picture is with this shape in the colour that suits it best; the colour is left in E. */
function gain(s) {
  rows(s);
  if (out) return -1;     // a control is drawn whole, also where it sticks out of the picture
  let w2 = 0, wa = 0, a0 = 0, s0 = 0, r1 = 0, g1 = 0, b1 = 0, area = 0;
  const from = Math.max(top, box.y0), to = Math.min(bottom, box.y1);
  work += 40;
  if (top < box.y0 && box.y0 > 0 || bottom > box.y1 && box.y1 < H - 1) return -1;
  for (let y = from; y <= to; y++) {
    const l = L[y], r = R[y];
    if (r <= l) continue;
    if (l < 0 || r > W) return -1;
    if (l < box.x0 || r > box.x1 + 1) return -1;
    const first = Math.floor(l), last = Math.min(W - 1, Math.ceil(r) - 1);
    work += last - first + 4;
    for (let x = first; x <= last; x++) {
      const i = y * W + x, j = i * 4, m = (x === first || x === last ? cover(x, l, r) : 1), w = T[i] * s.a * m;
      area += m;
      if (w <= 0) continue;
      const qr = rest[j] + w * B[j], qg = rest[j + 1] + w * B[j + 1], qb = rest[j + 2] + w * B[j + 2], qa = rest[j + 3] + w * B[j + 3];
      s0 += qr * qr - rest[j] * rest[j] + qg * qg - rest[j + 1] * rest[j + 1] + qb * qb - rest[j + 2] * rest[j + 2] + SOLID * (qa * qa - rest[j + 3] * rest[j + 3]);
      w2 += w * w; r1 += w * qr; g1 += w * qg; b1 += w * qb; wa += w * qa;
    }
  }
  coverage = area;
  if (w2 < 1e-6 || area < 1.5) return -1;
  let better = -s0 + SOLID * (2 * wa - w2);
  const sums = [r1, g1, b1];
  for (let c = 0; c < 3; c++) { const v = Math.min(1, Math.max(0, sums[c] / w2)); E[c] = v; better += 2 * v * sums[c] - v * v * w2; }
  return better;
}
const paint = (s) => { const v = gain(s); s.c = [E[0], E[1], E[2]]; return v; };

/** Look at the picture without shape `at` (or with a new one on top), inside a box. */
function look(shapes, at, x0, y0, x1, y1) {
  box.x0 = Math.max(0, Math.floor(x0)); box.y0 = Math.max(0, Math.floor(y0)); box.x1 = Math.min(W - 1, Math.ceil(x1)); box.y1 = Math.min(H - 1, Math.ceil(y1));
  for (let y = box.y0; y <= box.y1; y++) {
    B.fill(0, (y * W + box.x0) * 4, (y * W + box.x1 + 1) * 4); C.fill(0, (y * W + box.x0) * 4, (y * W + box.x1 + 1) * 4); T.fill(1, y * W + box.x0, y * W + box.x1 + 1);
  }
  for (let n = 0; n < shapes.length; n++) {
    if (n === at) continue;
    const s = shapes[n], reach = Math.hypot(s.w, s.h) / 2 + 1, over = n > at && at >= 0, D = over ? C : B;
    if (s.x + reach < box.x0 || s.x - reach > box.x1 || s.y + reach < box.y0 || s.y - reach > box.y1) continue;
    rows(s);
    for (let y = Math.max(top, box.y0), end = Math.min(bottom, box.y1); y <= end; y++) {
      const l = Math.max(0, L[y]), r = Math.min(W, R[y]);
      if (r <= l) continue;
      const a = Math.floor(l), z = Math.min(W - 1, Math.ceil(r) - 1), first = Math.max(a, box.x0), last = Math.min(z, box.x1);
      work += Math.max(0, last - first);
      for (let x = first; x <= last; x++) {
        const i = y * W + x, j = i * 4, m = s.a * (x === a || x === z ? cover(x, l, r) : 1), k = 1 - m;
        D[j] = D[j] * k + s.c[0] * m; D[j + 1] = D[j + 1] * k + s.c[1] * m; D[j + 2] = D[j + 2] * k + s.c[2] * m; D[j + 3] = D[j + 3] * k + m;
        if (over) T[i] *= k;
      }
    }
  }
  for (let y = box.y0; y <= box.y1; y++) for (let x = box.x0; x <= box.x1; x++) {
    const i = y * W + x, j = i * 4;
    for (let c = 0; c < 4; c++) rest[j + c] = goal[j + c] - C[j + c] - T[i] * B[j + c];
  }
}
function wrong() { let sum = 0; for (let j = 0; j < N * 4; j++) sum += rest[j] * rest[j]; return sum / (N * 4); }

const kinds = cfg.kinds ?? ['rect', 'ellipse', 'triangle'], least = cfg.opacity ?? .3, big = Math.max(W, H);
const clean = (s) => { s.w = Math.min(2.2 * big, Math.max(.8, s.w)); s.h = Math.min(2.2 * big, Math.max(.8, s.h)); s.t = ((s.t % 360) + 360) % 360; s.a = Math.min(1, Math.max(least, s.a)); return s; };
function nudge(s, step) {
  const q = {...s, c: s.c}, size = Math.max(2, Math.sqrt(s.w * s.h)), pick = rnd() * 6 | 0;
  if (pick === 0) { q.x += gauss() * size * .25 * step; q.y += gauss() * size * .25 * step; }
  else if (pick === 1) { q.w *= Math.exp(gauss() * .35 * step); q.h *= Math.exp(gauss() * .35 * step); }
  else if (pick === 2) q.t += gauss() * 35 * step;
  else if (pick === 3) q.a = q.a > .97 && rnd() < .5 ? .85 : q.a + gauss() * .25 * step > .95 ? 1 : q.a + gauss() * .25 * step;
  else if (pick === 4) {     // one side moves, the opposite one stays
    const along = rnd() < .5, more = gauss() * .4 * step * (along ? q.w : q.h), rad = q.t * Math.PI / 180, way = rnd() < .5 ? 1 : -1;
    if (along) { q.w += more; q.x += way * more / 2 * Math.cos(rad); q.y += way * more / 2 * Math.sin(rad); } else { q.h += more; q.x -= way * more / 2 * Math.sin(rad); q.y += way * more / 2 * Math.cos(rad); }
  } else { q.x += gauss() * size * .1 * step; q.y += gauss() * size * .1 * step; q.t += gauss() * 12 * step; q.w *= Math.exp(gauss() * .12 * step); q.h *= Math.exp(gauss() * .12 * step); }
  if (rnd() < .04) q.k = kinds[rnd() * kinds.length | 0];
  return clean(q);
}
function climb(s, value, tries, step = 1) {
  let fails = 0;
  for (let n = 0; n < tries && fails < 60; n++) {
    const q = nudge(s, step * (1 - .85 * n / tries)), v = gain(q);
    if (v > value) { q.c = [E[0], E[1], E[2]]; s = q; value = v; fails = 0; } else fails++;
  }
  return [s, value];
}
const heap = new Float64Array(N);
/** A new shape on top where the picture, as it was last looked at, is most wrong. `care`: how much of the full search to spend on it. */
function propose(share, care = 1) {
  let sum = 0;
  for (let i = 0; i < N; i++) { const j = i * 4; sum += rest[j] ** 2 + rest[j + 1] ** 2 + rest[j + 2] ** 2 + SOLID * rest[j + 3] ** 2; heap[i] = sum; }
  const spot = () => { const v = rnd() * sum; let a = 0, z = N - 1; while (a < z) { const m = (a + z) >> 1; if (heap[m] < v) a = m + 1; else z = m; } return a; };
  const best = [], keep = Math.ceil(6 * care);
  for (let n = 0; n < 24 + 236 * care; n++) {
    const i = spot(), size = big * share * Math.exp(-4 * rnd()) + 1, s = clean({k: kinds[n % kinds.length], x: i % W + .5, y: (i / W | 0) + .5, w: size * Math.exp(gauss() * .5), h: size * Math.exp(gauss() * .5), t: rnd() * 360, a: rnd() < .7 ? 1 : .4 + rnd() * .6});
    const v = paint(s);
    if (best.length < keep || v > best[keep - 1][1]) { best.push([s, v]); best.sort((p, q) => q[1] - p[1]); best.length = Math.min(best.length, keep); }
  }
  let won = null;
  for (const [s, v] of best) { const got = climb(s, v, 40 + 120 * care); if (!won || got[1] > won[1]) won = got; }
  return won;
}

/** The picture as last looked at, with one more shape on top of it. */
function lay(s) {
  rows(s);
  for (let y = top; y <= bottom; y++) {
    const l = Math.max(0, L[y]), r = Math.min(W, R[y]);
    if (r <= l) continue;
    const a = Math.floor(l), z = Math.min(W - 1, Math.ceil(r) - 1);
    for (let x = a; x <= z; x++) {
      const j = (y * W + x) * 4, m = s.a * (x === a || x === z ? cover(x, l, r) : 1), k = 1 - m;
      B[j] = B[j] * k + s.c[0] * m; B[j + 1] = B[j + 1] * k + s.c[1] * m; B[j + 2] = B[j + 2] * k + s.c[2] * m; B[j + 3] = B[j + 3] * k + m;
      for (let c = 0; c < 4; c++) rest[j + c] = goal[j + c] - B[j + c];
    }
  }
}

const started = performance.now(), limit = cfg.effort * 1e6, history = [];
const late = (part) => work > limit * part;
let shapes = [];
/** Every shape again, knowing what lies over and under it. */
function settle(tries, step, until = limit) {
  const worth = new Array(shapes.length).fill(Infinity);
  for (let n = 0; n < shapes.length && work < until; n++) {
    const s = shapes[n], reach = Math.hypot(s.w, s.h) / 2 * 1.25 + 3;
    look(shapes, n, s.x - reach, s.y - reach, s.x + reach, s.y + reach);
    [shapes[n], worth[n]] = climb(s, paint(s), tries, step);
  }
  return worth;
}
/** The least useful shapes move to where they are needed more. */
function move(worth, share) {
  const spare = [...worth.keys()].sort((a, b) => worth[a] - worth[b]).slice(0, Math.max(1, Math.round(shapes.length * share)));
  for (const [s, was] of spare.map((n) => [shapes[n], worth[n]])) {
    if (late(.95)) break;
    const without = shapes.filter((q) => q !== s), got = (look(without, -1, 0, 0, W - 1, H - 1), propose(.6));
    if (got && got[1] > was * 1.02) shapes = [...without, got[0]];
  }
}
// Few shapes first, settled before more join them: a shape that sticks out of the picture cannot be covered up later.
// Many shapes get less search each, so that all of them are there when half of the work is done.
const grown = limit * .55;
let care = 1;
while (shapes.length < cfg.count) {
  const more = Math.min(cfg.count, Math.max(shapes.length + 4, Math.ceil(shapes.length * 1.35))), before = shapes.length;
  look(shapes, -1, 0, 0, W - 1, H - 1);
  for (let misses = 0; shapes.length < more && misses < 8;) {
    const was = work, got = propose(1.2 * Math.pow(.3, shapes.length / Math.max(8, cfg.count)), care);
    if (!got || got[1] < LEAST) { misses++; continue; }
    misses = 0;
    shapes.push(got[0]); lay(got[0]);
    care = Math.min(1, Math.max(.02, care * Math.min(2, Math.max(.5, .7 * (grown - work) / (cfg.count - shapes.length + 1) / (work - was)))));
  }
  settle(60, .5, work + .5 * (grown - work) * (shapes.length - before) / (cfg.count - before));
  if (shapes.length < more) break;
}
look(shapes, -1, 0, 0, W - 1, H - 1); history.push(wrong());
for (let round = 0; !late(1) && shapes.length; round++) {
  const worth = settle(90, .5 * Math.pow(.85, round) + .06);
  if (!late(.92)) move(worth, .12 * Math.pow(.9, round));
  look(shapes, -1, 0, 0, W - 1, H - 1); history.push(wrong());
}
// What no longer helps goes.
for (let n = shapes.length - 1; n >= 0; n--) {
  const s = shapes[n], reach = Math.hypot(s.w, s.h) / 2 + 2;
  look(shapes, n, s.x - reach, s.y - reach, s.x + reach, s.y + reach);
  if (gain(s) < LEAST) shapes.splice(n, 1);
}
look(shapes, -1, 0, 0, W - 1, H - 1);
const tidy = (v, d = 3) => +v.toFixed(d);
process.stdout.write(JSON.stringify({
  shapes: shapes.map((s) => [s.k, tidy(s.x), tidy(s.y), tidy(s.w), tidy(s.h), tidy(s.t, 2), ...s.c.map((v) => Math.round(v * 255)), Math.round(s.a * 255)]),
  error: wrong(), work: work / 1e6, seconds: (performance.now() - started) / 1000, history}));

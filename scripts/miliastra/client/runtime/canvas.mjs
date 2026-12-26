// Draw a paint list on a 2D canvas, the way the plugin's PNG drawer (draw.py) does: for the offline browser page.
const LINE = 1.2;
const TAG = /<(\/?)(color|b|i|size)(?:=([^>]*))?>/gi;
const FONT = '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif';

const rgba = (argb, fallback = [255, 255, 255, 255]) => {
  if (argb == null) return fallback;
  const c = Number(argb) >>> 0;
  return [(c >>> 16) & 255, (c >>> 8) & 255, c & 255, c >>> 24];
};
const css = ([r, g, b, a]) => `rgba(${r},${g},${b},${(a / 255).toFixed(3)})`;

function hex(value, fallback) {
  const v = String(value || '').replace(/["#\s]/g, '');
  if (/^[0-9a-f]{6}$/i.test(v)) return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16), fallback[3]];
  if (/^[0-9a-f]{8}$/i.test(v)) return [0, 2, 4, 6].map(i => parseInt(v.slice(i, i + 2), 16));
  return fallback;
}

function runs(text, color) {
  const out = [], colors = [color], sizes = [null];
  let at = 0;
  for (const m of text.matchAll(TAG)) {
    if (m.index > at) out.push([text.slice(at, m.index), colors.at(-1), sizes.at(-1)]);
    at = m.index + m[0].length;
    const [, closing, tag, value] = m;
    if (tag.toLowerCase() === 'color') closing ? colors.length > 1 && colors.pop() : colors.push(hex(value, colors.at(-1)));
    else if (tag.toLowerCase() === 'size') closing ? sizes.length > 1 && sizes.pop() : sizes.push(Number(value) || sizes.at(-1));
  }
  if (at < text.length) out.push([text.slice(at), colors.at(-1), sizes.at(-1)]);
  return out;
}

function layout(ctx, item, size) {
  const { width, height } = item.box;
  const text = String(item.text || '').replace(/\r\n/g, '\n').replace(/\\n/g, '\n');
  const lines = [];
  let line = [], used = 0;
  for (const [chunk, color, own] of runs(text, rgba(item.fontColor))) {
    const each = own || size;
    ctx.font = `${each}px ${FONT}`;
    for (const piece of chunk.split(/(\n)/)) {
      if (piece === '\n') { lines.push(line); line = []; used = 0; continue; }
      for (const word of piece.match(/[A-Za-z0-9_.,!?'"%:;-]+\s*|\s+|./gu) || []) {
        const w = ctx.measureText(word).width;
        if (used + w > width + .5 && line.length && word.trim()) { lines.push(line); line = []; used = 0; }
        line.push([word, color, each, w]);
        used += w;
      }
    }
  }
  lines.push(line);
  const heights = lines.map(row => Math.max(size, ...row.map(r => r[2])) * LINE);
  let visible = 0, total = 0;
  for (const h of heights) { if (total + h > height + .5) break; total += h; visible++; }
  if (visible < lines.length && item.adaptive && size > (item.minimumFontSize || 10)) return layout(ctx, item, Math.max(item.minimumFontSize || 10, size - 1));
  return { lines, heights, visible, total };
}

function text(ctx, item) {
  const { width, height } = item.box;
  const bg = rgba(item.bgColor, [0, 0, 0, 0]);
  if (bg[3]) { ctx.fillStyle = css(bg); ctx.fillRect(0, 0, width, height); }
  const shape = layout(ctx, item, item.fontSize || 20);
  let y = item.valign === 'Middle' ? (height - shape.total) / 2 : item.valign === 'Bottom' ? height - shape.total : 0;
  ctx.textBaseline = 'middle';
  for (let k = 0; k < shape.visible; k++) {
    const row = shape.lines[k], w = row.reduce((s, r) => s + r[3], 0);
    let x = item.align === 'Middle' ? (width - w) / 2 : item.align === 'Right' ? width - w : 0;
    for (const [word, color, size, ww] of row) {
      ctx.font = `${size}px ${FONT}`;
      if (item.outline != null) { ctx.lineWidth = 2; ctx.strokeStyle = css(rgba(item.outline)); ctx.strokeText(word, x, y + shape.heights[k] / 2); }
      ctx.fillStyle = css(color);
      ctx.fillText(word, x, y + shape.heights[k] / 2);
      x += ww;
    }
    y += shape.heights[k];
  }
}

function picture(ctx, item) {
  const { width: w, height: h } = item.box;
  const [r, g, b, a] = rgba(item.color);
  // Shapes our own picture code draws with, in their colour; other official pictures as panels in their tint.
  const shape = { 100002: 'ellipse', 100003: 'triangle', 100001: 'rect' }[item.imageId];
  const fill = shape ? [r, g, b, a] : [r * .45 + 50, g * .45 + 56, b * .45 + 66, a * .9].map(Math.round);
  ctx.fillStyle = css(fill);
  ctx.beginPath();
  const f = item.fill, amount = Math.max(0, Math.min(1, f ? f.amount : 1));
  if (f && f.type === 'Horizontal') ctx.rect(f.horizontal === 'Right' ? w * (1 - amount) : 0, 0, w * amount, h);
  else if (f && f.type === 'Vertical') ctx.rect(0, f.vertical === 'Top' ? 0 : h * (1 - amount), w, h * amount);
  else if (f && f.type !== 'Unused') { ctx.moveTo(w / 2, h / 2); ctx.arc(w / 2, h / 2, Math.max(w, h), Math.PI / 2, Math.PI / 2 + 2 * Math.PI * amount); ctx.closePath(); }
  else if (shape === 'ellipse') ctx.ellipse(w / 2, h / 2, w / 2, h / 2, 0, 0, 2 * Math.PI);
  else if (shape === 'triangle') { ctx.moveTo(w / 2, 0); ctx.lineTo(w, h); ctx.lineTo(0, h); ctx.closePath(); }
  else ctx.rect(0, 0, w, h);
  ctx.fill();
  if (!shape && !f && Math.min(w, h) > 6) { ctx.strokeStyle = css([fill[0] + 60, fill[1] + 60, fill[2] + 60, a].map(v => Math.min(255, v))); ctx.lineWidth = 1; ctx.strokeRect(.5, .5, w - 1, h - 1); }
}

// The matrix of an item's box drawn from its top left corner, y down.
const top = (m, box) => [m[0], m[1], -m[2], -m[3], m[0] * box.left + m[2] * (box.bottom + box.height) + m[4], m[1] * box.left + m[3] * (box.bottom + box.height) + m[5]];

export function drawPaint(ctx, items, width, height) {
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, width, height);
  for (const item of items) {
    if (!['textbox', 'textwindow', 'image', 'keyhint'].includes(item.kind)) continue;
    ctx.save();
    for (const clip of item.clips || []) {
      ctx.setTransform(...top(clip.matrix, clip.box));
      ctx.beginPath(); ctx.rect(0, 0, clip.box.width, clip.box.height); ctx.clip();
    }
    ctx.setTransform(...top(item.matrix, item.box));
    if (item.kind === 'image') picture(ctx, item);
    else if (item.kind === 'keyhint') {
      ctx.fillStyle = 'rgba(30,30,30,.8)'; ctx.fillRect(0, 0, item.box.width, item.box.height);
      ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.font = `${Math.min(item.box.height * .5, 24)}px ${FONT}`;
      ctx.fillText(String(item.keyName || '').replace('Keyboard', '').slice(0, 8), item.box.width / 2, item.box.height / 2);
    } else text(ctx, item);
    ctx.restore();
  }
}

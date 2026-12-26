// What is on the screen: the drawing list (bottom first, in screen pixels with y down) and the control tree with boxes.
import { layers, multiply, corners } from './layout.mjs';

const round = n => Math.round(n * 1000) / 1000;
const flip = height => [1, 0, 0, -1, 0, height];

// A button shows one of its state children: pressed, hover, disabled or default.
function hiddenStates(rt) {
  const hidden = new Set();
  rt.walk(c => {
    if (c.kind !== 'button') return;
    const states = ['defaultChild', 'hoverChild', 'pressedChild', 'disabledChild'].map(k => c.v[k]).filter(Boolean);
    if (!states.length) return;
    const showing = c.v.interactable === false ? c.v.disabledChild : c.pressed ? c.v.pressedChild : c.hover ? c.v.hoverChild : c.v.defaultChild;
    const want = showing || c.v.defaultChild;
    for (const child of c.children) if (states.includes(child.authoringId) && child.authoringId !== want) hidden.add(child);
  });
  return hidden;
}

export function paint(rt) {
  const items = [], toScreen = flip(rt.height), hidden = hiddenStates(rt);
  const under = new Set();
  for (const row of layers(rt)) {
    const c = row.control;
    if (hidden.has(c) || (c.parent && under.has(c.parent))) { under.add(c); continue; }
    if (!row.visible) continue;
    const v = c.v;
    const points = corners(row.matrix, row.box), xs = points.map(p => p.x), ys = points.map(p => p.y);
    const base = {
      id: c.id, name: v.name, kind: c.kind, box: mapBox(row.box), matrix: multiply(toScreen, row.matrix).map(round),
      left: round(Math.min(...xs)), bottom: round(Math.min(...ys)), width: round(Math.max(...xs) - Math.min(...xs)), height: round(Math.max(...ys) - Math.min(...ys)),
      ...(row.clips.length ? { clips: row.clips.map(clip => ({ box: mapBox(clip.box), matrix: multiply(toScreen, clip.matrix).map(round) })) } : {}),
    };
    if (c.kind === 'textbox' || c.kind === 'textwindow') {
      items.push({ ...base, text: String(v.text ?? ''), fontSize: v.fontSize, fontColor: v.fontColor >>> 0, bgColor: v.bgColor >>> 0,
        outline: v.enableOutline ? v.outlineColor >>> 0 : null, align: v.horizontalAlignment, valign: v.verticalAlignment,
        adaptive: !!v.adaptiveFontSize, minimumFontSize: v.minimumFontSize });
    } else if (c.kind === 'image') {
      if (c.masks() && v.hideImageWhenMasked) continue;
      items.push({ ...base, imageId: v.imageId, imageSource: v.imageSource, color: v.imageColor >>> 0,
        ...(v.fillType !== 'Unused' ? { fill: { type: v.fillType, amount: v.fillAmount, horizontal: v.fillHorizontalType,
          vertical: v.fillVerticalType, radial90: v.fillRadial90Type, radial: v.fillRadialType } } : {}) });
    } else if (c.kind === 'keyhint') {
      items.push({ ...base, keyName: rt.device === 'KeyboardAndMouse' ? v.keyboardKeyCode : v.controllerKeyCode });
    }
  }
  return items;
}

function mapBox(box) {
  return { left: round(box.left), bottom: round(box.bottom), width: round(box.width), height: round(box.height) };
}

// The control tree as checks see it: canvas boxes (y up) and the state of each control.
export function tree(rt) {
  const boxes = new Map();
  for (const row of layers(rt, { all: true })) {
    const points = corners(row.matrix, row.box);
    const xs = points.map(p => p.x), ys = points.map(p => p.y);
    const left = Math.min(...xs), bottom = Math.min(...ys);
    boxes.set(row.control, { left: round(left), bottom: round(bottom), width: round(Math.max(...xs) - left), height: round(Math.max(...ys) - bottom) });
  }
  const node = c => {
    const v = c.v;
    return {
      id: c.id, authoringId: c.authoringId, name: v.name, kind: c.kind, active: v.active, visible: v.visible,
      activeInHierarchy: c.activeInHierarchy, box: boxes.get(c) || null, pressed: !!c.pressed,
      ...(v.text !== undefined ? { text: String(v.text) } : {}),
      ...('interactable' in v ? { interactable: v.interactable } : {}),
      ...('raycastTarget' in v ? { raycastTarget: v.raycastTarget } : {}),
      ...(c.kind === 'image' ? { imageId: v.imageId, imageColor: v.imageColor >>> 0 } : {}),
      ...(v.fontSize !== undefined ? { fontSize: v.fontSize, fontColor: v.fontColor >>> 0 } : {}),
      children: c.children.filter(k => k.alive).map(node),
    };
  };
  return rt.roots.filter(r => r.alive).map(node);
}

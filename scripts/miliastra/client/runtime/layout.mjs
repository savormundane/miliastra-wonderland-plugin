// Where controls are: each control's box in its own space (origin at its pivot, y up) and the matrix from that
// space to the canvas (origin at the bottom left, y up), the way RectTransform anchors, pivots and offsets work.
const DEG = Math.PI / 180;

// [a, b, c, d, e, f]: x' = a x + c y + e, y' = b x + d y + f
export const IDENTITY = [1, 0, 0, 1, 0, 0];
export function multiply(m, n) {
  return [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
    m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]];
}
export function apply(m, x, y) { return { x: m[0] * x + m[2] * y + m[4], y: m[1] * x + m[3] * y + m[5] }; }
export function invert(m) {
  const det = m[0] * m[3] - m[1] * m[2];
  if (Math.abs(det) < 1e-12) return null;
  return [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det];
}

// The box of a control inside a parent box, both in local space.
export function place(v, outer) {
  const width = outer.width * (v.anchorMaxX - v.anchorMinX) + v.sizeDeltaX;
  const height = outer.height * (v.anchorMaxY - v.anchorMinY) + v.sizeDeltaY;
  const x = outer.left + outer.width * (v.anchorMinX + (v.anchorMaxX - v.anchorMinX) * v.pivotX) + v.anchoredPositionX;
  const y = outer.bottom + outer.height * (v.anchorMinY + (v.anchorMaxY - v.anchorMinY) * v.pivotY) + v.anchoredPositionY;
  const box = { left: -v.pivotX * width, bottom: -v.pivotY * height, width, height };
  // Turning about X or Y shows the box narrower; only Z turns it on the screen.
  const sx = v.localScaleX * Math.cos(v.localRotationY * DEG), sy = v.localScaleY * Math.cos(v.localRotationX * DEG);
  const c = Math.cos(v.localRotationZ * DEG), s = Math.sin(v.localRotationZ * DEG);
  return { box, matrix: [c * sx, s * sx, -s * sy, c * sy, x, y] };
}

export function corners(m, box) {
  return [[box.left, box.bottom], [box.left + box.width, box.bottom], [box.left + box.width, box.bottom + box.height], [box.left, box.bottom + box.height]]
    .map(([x, y]) => apply(m, x, y));
}

export function contains(m, box, x, y) {
  const inverse = invert(m);
  if (!inverse) return false;
  const p = apply(inverse, x, y);
  return p.x >= box.left - 1e-6 && p.x <= box.left + box.width + 1e-6 && p.y >= box.bottom - 1e-6 && p.y <= box.bottom + box.height + 1e-6;
}

// Every shown control from the bottom of the screen to the top, with its box, matrix and the boxes that cut it.
export function layers(rt, { all = false } = {}) {
  const rows = [];
  const canvas = { left: 0, bottom: 0, width: rt.width, height: rt.height };
  function visit(control, outer, parent, clips, shown) {
    if (!control.alive || (!all && !control.v.active)) return;
    const { box, matrix: local } = place(control.v, control.cell || outer);
    const matrix = multiply(parent, local);
    const visible = shown && control.v.visible !== false && control.v.active;
    const row = { control, box, matrix, clips, visible };
    rows.push(row);
    const inner = control.masks() ? [...clips, { box, matrix }] : clips;
    if (control.kind === 'grid') control.arrangeCells(box);
    for (const child of control.children) visit(child, box, matrix, inner, visible);
  }
  for (const root of rt.roots) visit(root, canvas, IDENTITY, [], true);
  return rows;
}

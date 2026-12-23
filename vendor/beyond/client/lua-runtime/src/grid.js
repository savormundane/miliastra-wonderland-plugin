// GRID73/77: vertical starts at 1, horizontal at 0. Static children
// are not list items. Keep this module independent of Studio and renderers.
const number = (v, fallback = 0) => Number.isFinite(Number(v)) ? Number(v) : fallback
const name = (v) => v?.Name || v
export const clampProgress = (v) => Math.max(0, Math.min(1, number(v)))

export function controlSize(control) {
  const cell = control._gridCell
  const parent = cell ? [cell.width, cell.height] : control.parent ? controlSize(control.parent) : [control.runtime.canvasWidth, control.runtime.canvasHeight]
  return [
    Math.max(0, (control.anchorMaxX - control.anchorMinX) * parent[0] + number(control.sizeDeltaX)),
    Math.max(0, (control.anchorMaxY - control.anchorMinY) * parent[1] + number(control.sizeDeltaY)),
  ]
}

export function gridMetrics(control) {
  const [width, height] = controlSize(control)
  const horizontal = name(control.scrollDirection) === 'Horizontal'
  const cellW = Math.max(1, number(control.cellSizeX, 50)), cellH = Math.max(1, number(control.cellSizeY, 50))
  const gapX = Math.max(0, number(control.spacingX)), gapY = Math.max(0, number(control.spacingY))
  // Authoring vectors have no proven side mapping. This is explicitly a policy.
  const left = Math.max(0, number(control.padding1X)), top = Math.max(0, number(control.padding1Y))
  const right = Math.max(0, number(control.padding2X)), bottom = Math.max(0, number(control.padding2Y))
  const cross = horizontal ? height - top - bottom : width - left - right
  const cell = horizontal ? cellH : cellW, gap = horizontal ? gapY : gapX
  const lanes = name(control.layoutConstraint) === 'Fixed'
    ? Math.max(1, Math.floor(number(control.layoutConstraintFixedCount, 1)))
    : Math.max(1, Math.floor((cross + gap) / (cell + gap)))
  const bands = Math.ceil(control.itemCount / lanes)
  const length = Math.max(0, horizontal ? left + right + bands * cellW + (bands - 1) * gapX : top + bottom + bands * cellH + (bands - 1) * gapY)
  const viewport = horizontal ? width : height
  const max = Math.max(0, length - viewport)
  // GRID86: a non-scrollable viewport reports zero even after writing 0.5 or 1.
  const progress = max ? clampProgress(control._scrollProgress) : 0
  return { width, height, horizontal, cellW, cellH, gapX, gapY, left, top, right, bottom, lanes, length, viewport, max, progress, offset: (horizontal ? progress : 1 - progress) * max }
}

// GRID73-77: two additional bands; keep the pool full at the end.
export function visibleRange(m, count) {
  if (!m.width || !m.height || !count) return [0, 0]
  const stride = m.horizontal ? m.cellW + m.gapX : m.cellH + m.gapY
  const capacity = Math.ceil(m.viewport / stride) + 2
  const band = Math.floor(m.offset / stride + 1e-9)
  const first = Math.max(0, Math.min(band, Math.ceil(count / m.lanes) - capacity)) * m.lanes
  return [first, Math.min(count, first + capacity * m.lanes)]
}

export function layoutGrid(control, m = gridMetrics(control)) {
  for (let slot = 0; slot < (control._gridItems?.length || 0); slot += 1) {
    const index = control._gridFirst + slot
    const item = control._gridItems[slot]
    if (!item.alive || item.parent !== control) continue
    const band = Math.floor(index / m.lanes), lane = index % m.lanes
    const col = m.horizontal ? band : lane, row = m.horizontal ? lane : band
    const x = m.left + col * (m.cellW + m.gapX) + m.cellW / 2 - (m.horizontal ? m.offset : 0)
    const y = -m.top - row * (m.cellH + m.gapY) - m.cellH / 2 + (m.horizontal ? 0 : m.offset)
    // GRID83: the cell moves, while Lua sees the template's local transform.
    const cell = item._gridCell
    if (!cell || cell.x !== x || cell.y !== y || cell.width !== m.cellW || cell.height !== m.cellH) {
      item._gridCell = { x, y, width: m.cellW, height: m.cellH }
      item.markPlayDirty(true)
    }
  }
  return m
}

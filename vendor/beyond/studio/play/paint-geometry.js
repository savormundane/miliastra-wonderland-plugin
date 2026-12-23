import { transformedRectMetrics } from '../ui/layout.js'

// The full plane transform preserves reflection and shear in both editor and play.
export function paintGeometry(box, matrix) {
  const { centerX, centerY, ...bounds } = transformedRectMetrics(box, matrix)
  return { ...bounds, sourceWidth: box.width, sourceHeight: box.height,
    matrix: { ...matrix, tx: centerX, ty: centerY } }
}

export function scrollInfo(control, metrics) {
  return { offset: metrics.offset, max: metrics.max, horizontal: metrics.horizontal,
    showBar: control.showScrollBar !== false, textWidth: metrics.textWidth ?? 0,
    lines: metrics.lines || [], lineHeight: metrics.lineHeight || 0, contentLength: metrics.length,
    ...(control.kind === 'textwindow' ? { fontSize: metrics.fontSize } : {}) }
}

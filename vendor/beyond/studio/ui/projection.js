import { applyMatrix, canvasBox, composeRectSpace, computeRect, depthClip, identityMatrix, invertMatrix, inspectorFromRect,
  platformOfPreset, projectRectSpace, transformedRectMetrics } from './layout.js'
import { getPlatformTransform } from './transforms.js'
import { buttonStateVisibility } from './visual-rules.js'
import { centerMaskMatrix, imageMaskSpec } from '../play/image-mask.js'

// The browser can reproject a pinned composition without native font measurement.
export function projectTree(root, canvasId, platform = platformOfPreset(canvasId), describe) {
  const canvas = canvasBox(canvasId)
  const boxes = {}
  function rec(node, parentBox, parentSpace, parentVisible = true, masks = [], stateVisible) {
    const transform = getPlatformTransform(node.transformByPlatform, platform)
    const box = computeRect(parentBox, transform)
    // The server container is an authoring bridge, not a visual parent.
    const bridge = node.kind === 'server-container'
    const space = bridge ? parentSpace : composeRectSpace(parentSpace, box, transform)
    const matrix = space ? projectRectSpace(space) : identityMatrix()
    const render = transformedRectMetrics(box, matrix)
    const visible = stateVisible ?? (node.visible !== false)
    const active = stateVisible !== undefined || node.active !== false
    const visibleInHierarchy = parentVisible && (bridge || (visible && active))
    const clip = depthClip(space, box)
    const mask = node.kind === 'image' && node.enableMask === true
      ? imageMaskSpec({ ...node, width: box.width, height: box.height, depthClip: clip }, centerMaskMatrix(matrix, box.centerX, box.centerY)) : null
    const nextMasks = mask ? [...masks, mask] : masks
    boxes[node.id] = {
      ...describe(node, box), ...box, ...inspectorFromRect(box), id: node.id, kind: node.kind, name: node.name,
      visible, visibleInHierarchy, active,
      rotationX: transform.rotation.x, rotationY: transform.rotation.y, rotationZ: transform.rotation.z,
      renderLeft: render.left, renderBottom: render.bottom, renderWidth: render.width, renderHeight: render.height,
      renderRotationZ: render.rotationZ, renderMatrix: matrix, ...(nextMasks.length ? { masks: nextMasks } : {}),
      ...(clip ? { depthClip: clip } : {}),
    }
    const states = node.kind === 'button' ? buttonStateVisibility(node) : null
    for (const child of node.children || []) rec(child, bridge ? parentBox : box, space, visibleInHierarchy, nextMasks, states?.get(child))
  }
  rec(root, canvas, null)
  return { canvas, boxes }
}

export function hitTest(boxes, x, y) {
  const list = Array.isArray(boxes) ? boxes : Object.values(boxes)
  for (let index = list.length - 1; index >= 0; index -= 1) {
    const b = list[index]
    if (b.kind === 'server-container' || !b.visible || b.visibleInHierarchy === false || !b.active) continue
    const inverse = b.renderMatrix && invertMatrix(b.renderMatrix)
    const local = inverse && applyMatrix(inverse, x, y)
    if (local && local.x >= b.left && local.x <= b.right && local.y >= b.bottom && local.y <= b.top) return b.id
  }
  return null
}

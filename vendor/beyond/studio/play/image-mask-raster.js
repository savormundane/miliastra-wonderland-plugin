import { rasterizeSlices, resolveImageType } from '../assets/image-stretch.js'
import { drawPrimitiveShape } from '../assets/primitives.js'

// Fades act on the control rectangle and multiply texture alpha. Sloped
// contours and holes do not start another ramp.

export function featherAxisCoverage(distance, span, mode = 'Pixel') {
  if (distance <= 0) return 0
  if (!(span > 0)) return 1
  // FEATHER-01 display calibration applies to Pixel only.
  const width = mode === 'Percentage' ? span : span * .83
  const t = Math.min(1, distance / width)
  return t * t * (3 - 2 * t)
}

export function featherMaskAlpha(alpha, width, height, featherX, featherY, mode = 'Pixel', padding = 0) {
  if (!(featherX > 0 || featherY > 0)) return alpha.slice()
  const result = new Uint8ClampedArray(alpha.length)
  const horizontal = Float64Array.from({ length: width }, (_, x) =>
    featherAxisCoverage(Math.min(x + .5 - padding, width - padding - x - .5), featherX, mode))
  for (let y = 0; y < height; y++) {
    const vertical = featherAxisCoverage(Math.min(y + .5 - padding, height - padding - y - .5), featherY, mode)
    for (let x = 0; x < width; x++) {
      const i = y * width + x
      result[i] = Math.round(alpha[i] * horizontal[x] * vertical)
    }
  }
  return result
}

export function maskRasterSize(mask) {
  const scale = Math.min(2, 1536 / Math.max(1, mask.width, mask.height))
  return { width: Math.max(1, Math.ceil(mask.width * scale)), height: Math.max(1, Math.ceil(mask.height * scale)) }
}

export function rasterizeMask(mask, createCanvas, asset) {
  const { width, height } = maskRasterSize(mask)
  // Transparent padding supports bilinear sampling at the control boundary.
  const canvas = createCanvas(width + 2, height + 2), ctx = canvas.getContext('2d')
  ctx.translate(1, 1)
  ctx.fillStyle = '#fff'
  if (mask.width > 0 && mask.height > 0) {
    if (mask.primitive === 'sprite' && asset?.image) {
      const image = resolveImageType(asset.meta, mask.imageType) === 'Stretch'
        ? rasterizeSlices(asset.image, asset.meta, mask.width, mask.height, createCanvas, 1536, 2) : asset.image
      ctx.drawImage(image, 0, 0, width, height)
    } else {
      ctx.translate(width / 2, height / 2)
      drawPrimitiveShape(ctx, mask.primitive, width, height)
    }
  }
  const rgba = ctx.getImageData(0, 0, canvas.width, canvas.height).data
  const alpha = new Uint8ClampedArray(canvas.width * canvas.height)
  for (let i = 0; i < alpha.length; i++) alpha[i] = rgba[i * 4 + 3]
  return { width, height, alpha: featherMaskAlpha(alpha, canvas.width, canvas.height,
    mask.width > 0 ? mask.featherX * width / mask.width : 0, mask.height > 0 ? mask.featherY * height / mask.height : 0,
    mask.softEdgeMode ?? 'Pixel', 1) }
}

export function sampleMaskRaster(x, y, mask, raster) {
  if (!raster || !(mask.width > 0 && mask.height > 0)) return 0
  const u = (x / mask.width + .5) * raster.width + .5
  const v = (.5 - y / mask.height) * raster.height + .5
  const ix = Math.floor(u), iy = Math.floor(v), fx = u - ix, fy = v - iy
  const at = (px, py) => px < 0 || py < 0 || px >= raster.width + 2 || py >= raster.height + 2
    ? 0 : raster.alpha[py * (raster.width + 2) + px] / 255
  return at(ix, iy) * (1 - fx) * (1 - fy) + at(ix + 1, iy) * fx * (1 - fy)
    + at(ix, iy + 1) * (1 - fx) * fy + at(ix + 1, iy + 1) * fx * fy
}

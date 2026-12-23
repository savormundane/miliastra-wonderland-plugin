import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createCanvas, loadImage } from '@napi-rs/canvas'
import { renderPaintPng } from '../host-png.js'

async function renderPrimitive(primitive, rotationZ = 0) {
  const paint = [{ id: 1, kind: 'image', primitive, imageColor: 0xffff0000,
    left: 60, bottom: 90, width: 200, height: 60, rotationZ }]
  const png = renderPaintPng(paint, 320, 240)
  const canvas = createCanvas(320, 240)
  const context = canvas.getContext('2d')
  context.drawImage(await loadImage(png.data), 0, 0)
  return (x, y) => {
    const [r, g, b] = context.getImageData(x, y, 1, 1).data
    return r > 220 && g < 40 && b < 40
  }
}

test('PNG stretches circle and ring across both axes while retaining their distinct interiors', async () => {
  const circle = await renderPrimitive('circle')
  const ring = await renderPrimitive('ring')
  assert.ok(circle(240, 120), 'wide ellipse reaches toward the right side')
  assert.ok(circle(160, 145), 'ellipse reaches toward the bottom')
  assert.ok(!circle(240, 145), 'ellipse corner remains empty')
  assert.ok(ring(255, 120), 'wide ring reaches the right edge')
  assert.ok(!ring(160, 120), 'ring center remains hollow')
  assert.ok(ring(160, 148), 'ring reaches the bottom edge')
})

test('rotation applies to the stretched ellipse and rectangle', async () => {
  for (const primitive of ['circle', 'rect']) {
    const colored = await renderPrimitive(primitive, 30)
    assert.ok(colored(225, 82), `${primitive} follows the rotated long axis`)
    assert.ok(!colored(225, 120), `${primitive} leaves the unrotated long axis`)
  }
})

test('rectangle, triangle and stars retain independent width and height geometry', async () => {
  const rect = await renderPrimitive('rect')
  const triangle = await renderPrimitive('triangle')
  const four = await renderPrimitive('fourstar')
  const five = await renderPrimitive('fivestar')
  assert.ok(rect(80, 100), 'rectangle reaches both axes')
  assert.ok(triangle(160, 100), 'triangle top follows height')
  assert.ok(triangle(160, 140), 'triangle base follows height')
  assert.ok(!triangle(80, 100), 'triangle excludes its top corner')
  assert.ok(four(240, 120), 'four-point star reaches toward its wide tip')
  assert.ok(!four(80, 100), 'four-point star excludes its corner')
  assert.ok(five(160, 94), 'five-point star reaches toward its top tip')
  assert.ok(five(240, 111), 'five-point star reaches toward its wide tip')
})

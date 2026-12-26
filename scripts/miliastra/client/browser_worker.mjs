// Local-only worker: the plugin's client runtime, packed into the page by browser.py.
// Project data goes to the Lua VM, never to JavaScript's module loader.
let Session, normalizeCase, layers, apply, drawPaint, game, play, timer, lastPaint, tick, demo, recording, wasm, surface
let paused = false

async function load(runtime) {
  wasm = Uint8Array.from(atob(runtime.wasm), c => c.charCodeAt(0))
  return loadPacked(runtime, async urls => {
    ({Session, normalizeCase} = await import(urls.get('session.mjs')));
    ({layers, apply} = await import(urls.get('layout.mjs')));
    ({drawPaint} = await import(urls.get('canvas.mjs')))
  })
}

async function fresh() {
  play = new Session({wasm, project: game.project, scripts: game.scripts})
  await play.start()
  if (game.case.language) play.rt.language = game.case.language
  // A click by name must land on a real point of that control, through what covers it.
  play.clickAt = name => {
    const rt = play.rt
    for (const row of layers(rt)) {
      if (row.control.v.name !== name || !row.visible) continue
      for (const [u, v] of [[.5, .5], [.2, .5], [.8, .5], [.5, .2], [.5, .8]]) {
        const {x, y} = apply(row.matrix, row.box.left + row.box.width * u, row.box.bottom + row.box.height * v)
        if (x < 0 || x > rt.width || y < 0 || y > rt.height || rt.hit(x, y).control !== row.control) continue
        if (demo) postMessage({type: 'point', x, y})
        return play.pointer('click', x, y, {record: false})
      }
    }
    throw new Error('Click target could not be reached')
  }
  tick = 0
  lastPaint = null
  paused = false
}

function check(snap) {
  if (snap.mountError || snap.logs.some(l => l.level === 'lua-error' || l.level === 'error')) {
    throw new Error('The local script failed during playback')
  }
}

function draw() {
  const snap = play.snapshot({paint: true})
  check(snap)
  const paint = JSON.stringify(snap.paint)
  if (paint === lastPaint) return
  if (lastPaint == null && !snap.paint.length) throw new Error('Empty first frame')
  lastPaint = paint
  if (!surface || surface.width !== snap.canvasWidth || surface.height !== snap.canvasHeight) surface = new OffscreenCanvas(snap.canvasWidth, snap.canvasHeight)
  drawPaint(surface.getContext('2d'), snap.paint, snap.canvasWidth, snap.canvasHeight)
  const bitmap = surface.transferToImageBitmap()
  const labels = snap.paint.filter(p => p.text).map(p => String(p.text).slice(0, 160)).slice(0, 64)
  postMessage({type: 'frame', bitmap, labels}, [bitmap])
}

function playDue() {
  while (demo.events.length && demo.events[0].t <= tick * demo.dt + 1e-9) {
    const event = demo.events.shift(), {kind, payload: p} = event
    if (kind === 'click') play.clickAt(p.name)
    else if (kind === 'pointer') play.pointer(p.type, p.x, p.y, {record: false})
    else play.apply(event)
    if (kind === 'pointer' && ['down', 'click'].includes(p.type)) postMessage({type: 'point', x: p.x, y: p.y})
  }
}

async function start(mode) {
  clearInterval(timer)
  await fresh()
  recording = mode === 'record' ? [] : null
  demo = null
  if (mode === 'demo') {
    const spec = normalizeCase(game.case)
    const end = Math.max(spec.duration || 0, ...spec.events.map(e => e.t), ...spec.asserts.map(a => a.at || 0))
    demo = {events: spec.events, end, dt: spec.dt}
    playDue()
  }
  draw()
  postMessage({type: 'started', mode})
  timer = setInterval(() => {
    if (paused) return
    try {
      play.step(demo ? demo.dt : 1 / 30)
      tick++
      if (demo) playDue()
      draw()
      if (demo && tick * demo.dt + 1e-9 >= demo.end) {
        clearInterval(timer)
        postMessage({type: 'finished'})
      }
      if (tick > 3600 && recording) discard()
    } catch (error) { fail(error) }
  }, demo ? demo.dt * 1000 : 1000 / 30)
}

function discard() {
  recording = null
  postMessage({type: 'discarded'})
}

function fail(error) {
  clearInterval(timer)
  postMessage({type: 'failed', detail: String(error?.stack || error).slice(0, 800)})
  self.close()
}

self.onmessage = async ({data}) => {
  try {
    if (data.type === 'init') {
      game = data.game
      await load(data.runtime)
      await fresh()
      const result = await play.runCase(game.case)
      check(play.snapshot())
      if (!result.passed || !result.results.length) throw new Error('Self-test failed')
      await start('play')
      setInterval(() => postMessage({type: 'alive'}), 2000)
    } else if (data.type === 'start') {
      await start(data.mode)
    } else if (data.type === 'input' && !demo && !paused) {
      const {action, x, y} = data
      play.pointer(action, x, y, {record: false})
      if (recording) {
        if (recording.length < 600) recording.push({tick, action, x, y})
        else discard()
      }
      draw()
    } else if (data.type === 'mark') {
      paused = true
      postMessage({type: 'marker', trace: recording && {tick, events: recording}})
    } else if (data.type === 'resume') {
      paused = false
    }
  } catch (error) { fail(error) }
}

// Local-only worker. Import only the pinned simulator modules packaged by browser.py.
// Project data is passed to the Studio Lua VM, never to JavaScript's module loader.
let studio, runCase, render, game, session, play, timer, lastPaint, tick, demo, recording
let paused = false

async function load(runtime) {
  self.luaBinary = Uint8Array.from(atob(runtime.wasm), c => c.charCodeAt(0))
  self.canvasAdapter = {createCanvas: (w, h) => new OffscreenCanvas(w, h)}
  self.process = {hrtime: {bigint: () => BigInt(Math.floor(performance.now() * 1e6))}}
  self.Buffer = class extends Uint8Array {
    static from(v) { return new this(typeof v === 'string' ? new TextEncoder().encode(v) : v) }
    toString(_, from = 0, to = this.length) { return new TextDecoder().decode(this.subarray(from, to)) }
    readUInt32LE(i) { return new DataView(this.buffer, this.byteOffset, this.byteLength).getUint32(i, true) }
  }
  const urls = new Map()
  try {
    for (const [name, code] of runtime.modules) {
      const source = code.replace(/'mw-preview:([^']+)'/g, (_, dep) => {
        if (!urls.has(dep)) throw new Error('Missing module ' + dep)
        return JSON.stringify(urls.get(dep))
      })
      urls.set(name, URL.createObjectURL(new Blob([source], {type: 'text/javascript'})))
    }
    studio = await import(urls.get('studio/play/session.js'))
    runCase = (await import(urls.get('studio/autotest/runner.js'))).replayCase
    game.case = (await import(urls.get('studio/autotest/format.js'))).normalizeCase(game.case)
    render = (await import(urls.get('studio/host-png.js'))).renderPaintPng
  } finally {
    for (const url of urls.values()) URL.revokeObjectURL(url)
  }
}

function fresh() {
  if (session) studio.stopPlay(session)
  session = studio.startPlay(game.server, {
    templatesProject: game.client, scripts: game.scripts, templateScripts: [],
    canvasId: game.server.canvasId, language: game.case.language || '',
  })
  session.recording = false
  play = studio.playAdapter(session)
  // A named synthetic click bypasses occlusion. Require a real point on that control
  // during the self-test and the demonstration, using the live transformed layout.
  play.click = name => {
    const target = studio.findPlayControl(session, name)
    if (!target) throw new Error('No such click target')
    const boxes = studio.runtimeLayout(session)
    const box = boxes.get(target.Id)
    const m = studio.runtimeTransforms(session, boxes).get(target.Id)
    for (const [u, v] of [[.5, .5], [.2, .5], [.8, .5], [.5, .2], [.5, .8]]) {
      const a = box.left + (box.right - box.left) * u
      const b = box.bottom + (box.top - box.bottom) * v
      const x = m.a * a + m.c * b + m.tx, y = m.b * a + m.d * b + m.ty
      if (x < 0 || x > session.runtime.canvasWidth || y < 0 || y > session.runtime.canvasHeight) continue
      if (studio.hitPlayControl(session, x, y) !== target) continue
      if (demo) postMessage({type: 'point', x, y})
      return play.pointer('click', x, y, {silent: true})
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
  const snap = play.snapshot({paint: true, compact: true})
  check(snap)
  const paint = JSON.stringify(snap.paint)
  if (paint === lastPaint) return
  if (lastPaint == null && !snap.paint.length) throw new Error('Empty first frame')
  lastPaint = paint
  const bitmap = render(snap.paint, snap.canvasWidth, snap.canvasHeight, {background: 'transparent'}).data
  const labels = snap.paint.filter(p => p.text).map(p => String(p.text).slice(0, 160)).slice(0, 64)
  postMessage({type: 'frame', bitmap, labels}, [bitmap])
}

function playDue() {
  while (demo.events.length && demo.events[0].t <= tick * demo.dt + 1e-9) {
    const {kind, payload: p} = demo.events.shift()
    if (kind === 'click') play.click(p.name)
    else if (kind === 'pointer') play.pointer(p.type, p.x, p.y, p)
    else throw new Error('Unsupported demo input')
    if (kind === 'pointer' && ['down', 'click'].includes(p.type)) postMessage({type: 'point', x: p.x, y: p.y})
  }
}

function start(mode) {
  clearInterval(timer)
  fresh()
  recording = mode === 'record' ? [] : null
  demo = null
  if (mode === 'demo') {
    const events = game.case.events.slice().sort((a, b) => a.t - b.t)
    const end = Math.max(game.case.duration || 0, ...events.map(e => e.t), ...game.case.asserts.map(a => a.at || 0))
    demo = {events, end, dt: game.case.dt || 1 / 30}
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
      fresh()
      const result = runCase(play, game.case)
      check(result.snapshot)
      if (!result.passed || !result.results.length) throw new Error('Self-test failed')
      start('play')
      setInterval(() => postMessage({type: 'alive'}), 2000)
    } else if (data.type === 'start') {
      start(data.mode)
    } else if (data.type === 'input' && !demo && !paused) {
      const {action, x, y} = data
      play.pointer(action, x, y, {silent: true})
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

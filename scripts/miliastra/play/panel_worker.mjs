// Runs only inside a dedicated worker. No desktop input or cross-session storage.
let scene, engine, table, interval, previous = [], tick, recording, running
const dt = .05
const visibleWords = paint => paint.filter(p => p.text).slice(0,24)
  .map(p => Array.from(String(p.text)).slice(0,128).join(''))

function draw() {
  for (const [seat, id] of scene.players.entries()) {
    const runtime = table.screens[id].rt
    const paint = engine.paintList({runtime})
    const encoded = JSON.stringify(paint)
    if (encoded === previous[seat]) continue
    previous[seat] = encoded
    need(paint.length, '看不到界面')
    const bitmap = engine.renderPaintPng(paint, ...scene.canvas, {background:'transparent'}).data
    const labels = visibleWords(paint)
    postMessage({type:'screen', seat, bitmap, labels}, [bitmap])
  }
}

function run(record) {
  table?.close()
  table = new Table(scene, engine)
  // Deliver initial reads and their first OnUpdate before accepting pointer input.
  table.apply({op:'tick', dt})
  tick = 1
  previous = []
  recording = record ? [] : null
  running = true
  draw()
  postMessage({type:'started', record})
}

function record(action) {
  if (!recording) return
  recording.push([tick, ...action])
}

function error(e) {
  clearInterval(interval)
  running = false
  postMessage({type:'failed', why:String(e?.message || e).slice(0,200)})
}

self.onmessage = async ({data:m}) => {
  try {
    if (m.type === 'open') {
      scene = m.scene
      engine = await loadPinned(m.runtime, async urls => ({
        ...await import(urls.get('client/lua-runtime/src/index.js')),
        ...await import(urls.get('studio/play/session.js')),
        ...await import(urls.get('studio/host-png.js')),
      }))
      checkPanel(scene, engine)
      run(false)
      interval = setInterval(() => {
        try {
          if (!running) return
          if (recording && tick >= 2400) {
            running = false
            postMessage({type:'limit'})
            return
          }
          table.apply({op:'tick', dt})
          tick++
          draw()
        } catch(e) { error(e) }
      }, 50)
      setInterval(() => postMessage({type:'beat'}), 1000)
      return
    }
    if (!table) return
    if (m.type === 'again') run(m.record)
    if (m.type === 'erase') recording = null
    if (m.type === 'pause') {
      if (m.stopRecording) recording = null
      running = !m.paused
    }
    if (m.type === 'feedback') {
      running = false
      postMessage({type:'feedback', tick, recording, labels:recording
        ? scene.players.map(p => visibleWords(engine.paintList({runtime:table.screens[p].rt}))) : []})
    }
    if (!running || !['tap','return'].includes(m.type)) return
    if (recording && recording.length >= 200) {
      running = false
      postMessage({type:'limit'})
      return
    }
    const client = scene.players[m.seat]
    if (m.type === 'tap') {
      table.apply({op:'tap', client, x:m.x, y:m.y})
      record(['tap', m.seat + 1, m.x, m.y])
    } else {
      need(scene.rejoin.includes(m.seat+1), '未试过此玩家重进')
      table.apply({op:'settle'})
      table.apply({op:'reenter'})
      table.apply({op:'restart_client', client})
      record(['return', m.seat + 1])
    }
    draw()
  } catch(e) { error(e) }
}

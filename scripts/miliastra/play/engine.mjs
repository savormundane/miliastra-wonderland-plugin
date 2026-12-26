import {Journey, checkCase} from './journey.mjs'

import {steer} from './steer.mjs'

// Only the locked Lua runtime modules bundled by the producer may be imported.
async function loadLua(assets) {
  if (!assets) return null
  return loadPinned(assets, urls => import(urls.get('client/lua-runtime/src/index.js')))
}

let data, lua, game, trace, tick, running, observed, round = 0
const dt = .05

function fresh(players, record) {
  game = new Journey(data,players,lua)
  tick = 0
  trace = record ? {mode:'walk',players,actions:[],ticks:0} : null
  running = true
  frame([])
}

function advance(directions) {
  if (game.done) return
  game.wait(dt)
  const motion = []
  for (let i=0; !game.done && i<game.players.length; i++) {
    const who = game.players[i]
    const [dx,dz] = directions[i]
    if (!dx && !dz) continue
    const [x,,z] = game.positions[who], distance = dt*data.walk.speed/1000
    const report = game.walk(who,[x+distance*dx, z+distance*dz],false)
    motion[i] = report.reason
  }
  tick++
  if (trace) {
    if (tick <= 2400) {
      const row = directions.flat(), tail = trace.actions.at(-1)
      if (tail && row.every((v,i) => tail[i+1] === v)) tail[0]++
      else trace.actions.push([1,...row])
      trace.ticks = tick
    } else trace = null
  }
  return motion
}

function frame(movement) {
  const poses = {}
  for (const ident of game.paths.keys()) poses[ident] = game.pose(ident)
  observed = game.players.map(p => {
    const {text, position_m, result} = game.state(p)
    return {text,position_m,result}
  })
  const clocks = Array.from(game.timers.values()).filter(t => t.event===315).map(t => Math.max(0, t.due-game.time))
  const feet = observed.map(({position_m:[x,h,z]}) => {
    const step = game.ground.land(x,z,h,true)
    return [x,step.error ? h : step.y+.02,z]
  })
  postMessage({type:'frame',tick,round,seats:observed,feet,poses,visible:Object.fromEntries(game.visible),movement,
    countdown:clocks.length ? Math.ceil(Math.min(...clocks)-1e-8) : null, done:game.done,recording:!!trace})
}

self.onmessage = async ({data:msg}) => {
  try {
    if (msg.type === 'start') {
      data = msg.scene
      lua = await loadLua(msg.runtime)
      for (const test of data.tests) checkCase(data,test,lua)
      postMessage({type:'ready',tests:data.tests.length})
      fresh(data.seats.at(-1),false)
    } else if (msg.type === 'fresh' && data.seats.includes(msg.players)) {
      round = msg.round
      fresh(msg.players,msg.record)
    } else if (msg.type === 'step' && running && !game.done) {
      let movement = []
      for (let i=0; i<msg.steps && !game.done; i++) movement = advance(msg.directions)
      frame(movement)
    } else if (msg.type === 'plan' && running && !game.done) {
      const path = steer(game,game.players[msg.seat],msg.goal)
      postMessage({type:'path',path,id:msg.id,seat:msg.seat})
    } else if (msg.type === 'forget' && running) {
      trace = null
      frame([])
    } else if (msg.type === 'save' && running) {
      const value = {schema:'miliastra-feedback/v1',...data.id, note:msg.note}
      if (trace) value.trace = {...trace,observed}
      postMessage({type:'feedback',value})
    }
  } catch (err) {
    running = false
    postMessage({type:'failure',message:String(err.message).slice(0,220)})
  }
}

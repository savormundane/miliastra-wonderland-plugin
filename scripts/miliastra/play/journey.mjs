import {Native, f32, lerp3, unique, requireValue} from './native.mjs'
import {Ground, add3} from './geometry.mjs'

// Touch only real trigger boxes and let their mounted graphs decide what happens.
function inside(box, point) {
  return point.every((v,i) => Math.abs(v-box.center[i]) < box.size[i]/2)
}

function crossings(box, from, to) {
  let near = 0, far = 1
  for (let i=0; i<3; i++) {
    const span = to[i]-from[i], dist = box.center[i]-from[i], radius = box.size[i]/2
    if (!span) {
      if (Math.abs(dist) >= radius) return []
      continue
    }
    const t1 = (dist-radius)/span, t2 = (dist+radius)/span
    near = Math.max(near,Math.min(t1,t2))
    far = Math.min(far,Math.max(t1,t2))
    if (near >= far) return []
  }
  const hits = []
  if (!inside(box,from)) hits.push([near,true,box])
  if (!inside(box,to)) hits.push([far,false,box])
  return hits
}

export class Journey extends Native {
  constructor(data, seats, lua, faults, compare = false) {
    super(data, seats, lua, faults)
    this.evidence = compare ? [] : null
    this.positions = {}
    this.inside = {}
    for (const p of this.players) {
      this.positions[p] = [...data.spawn]
      this.inside[p] = new Set()
    }
    this.ground = new Ground(this)
    const order = new Set([data.level, ...this.players, ...this.mounts.map(pair => pair[1])])
    for (const id of order) this.dispatch(id,71)
    this.flush()
    for (const p of this.players) {
      this.place(p,this.positions[p])
      this.flush()
      const [x,h,z] = this.positions[p]
      requireValue(!this.done && !this.ground.land(x,z,h,true).error, '没有可用的步行起点')
    }
  }

  pose(id) {
    const base = this.data.owners[id], path = this.paths.get(id)
    if (!path) return {position_m:base.position_m, rotation_deg:base.rotation_deg}
    let prev = {position_m:[0,0,0],rotation_deg:[0,0,0]}, t = this.time-path.start
    for (const w of path.motion.waypoints) {
      if (t < w.seconds) {
        const f = Math.max(0,t/w.seconds)
        return {position_m:add3(base.position_m,lerp3(prev.position_m,w.position_m,f)),
                rotation_deg:lerp3(prev.rotation_deg,w.rotation_deg,f)}
      }
      t -= w.seconds
      prev = w
    }
    return {position_m:add3(base.position_m,prev.position_m),rotation_deg:prev.rotation_deg}
  }

  touch(p, box, entering) {
    requireValue(this.inside[p].has(box.owner) !== entering, '区域穿越顺序不一致')
    if (entering) {
      this.inside[p].add(box.owner)
      this.lastEnter = [p, box.name]
    } else this.inside[p].delete(box.owner)
    this.evidence?.push([entering ? 'enter' : 'exit',this.time,p,box.name])
    this.dispatch(box.owner, entering ? 92 : 91, [-this.players.indexOf(p) - 1, box.number])
  }

  place(p, target) {
    this.positions[p] = target
    for (const enter of [false,true]) for (const b of this.data.boxes) {
      if (inside(b,target) === enter && this.inside[p].has(b.owner) !== enter) {
        this.touch(p,b,enter)
        if (this.done || this.teleports.length) return
      }
    }
  }

  flush() {
    for (let i=0; this.teleports.length && !this.done; i++) {
      requireValue(i < 64, '检测到循环传送')
      this.place(...this.teleports.shift())
    }
  }

  resolve(target) {
    if (typeof target !== 'string') return target
    return target === '@spawn' ? this.data.spawn :
      unique(this.data.boxes.filter(b => b.name === target),target).center
  }

  move(p, target) {
    const from = this.positions[p], end = this.resolve(target).map(f32)
    const path = this.data.boxes.flatMap(b => crossings(b,from,end))
    path.sort((a,b) => a[0]-b[0] || a[1]-b[1] || a[2].owner-b[2].owner)
    for (const [t, entering, box] of path) {
      this.positions[p] = lerp3(from,end,t)
      this.touch(p,box,entering)
      if (this.done || this.teleports.length) {
        this.flush()
        return this.done ? 'settled' : 'teleported'
      }
    }
    this.positions[p] = end
  }

  walk(p, target, advance = true) {
    const [x,h,z] = this.positions[p], [tx,,tz] = typeof target === 'string' ?
      this.resolve(target) : [target[0],0,target[1]]
    const distance = Math.hypot(tx-x,tz-z)
    requireValue(distance <= 100, '步行距离过远')
    const count = Math.max(1,Math.ceil(distance/this.data.walk.stride))
    const dt = advance ? distance / (count * this.data.walk.speed) : 0
    const first = this.ground.land(x,z,h,true)
    requireValue(!first.error, '脚下没有可确认的支撑')
    let {y,supports} = first, reached = false, reason = 'clear', blocked
    for (let i=1; i<=count; i++) {
      if (dt) {
        const old = this.positions[p]
        this.wait(dt)
        if (this.done || this.positions[p] !== old) {
          reason = this.done ? 'settled' : 'teleported'
          break
        }
      }
      const ax = x + (tx-x)*i/count, az = z+(tz-z)*i/count
      const next = this.ground.land(ax,az,y)
      if (next.error) {
        reason = next.error
        const hits = (next.blockers || []).sort(([a,p],[b,q]) => a-b || (p.id || 0)-(q.id || 0))
        blocked = {blocked_at_m:[ax,az],blocked_by:hits.map(([entity_id,p]) => ({
          entity_id,name:this.data.owners[entity_id].name,...(p.decoration ? {part_id:p.id,part:p.name} : {})
        }))}
        break
      }
      for (const id of next.supports) supports.add(id)
      y = next.y
      this.lastEnter = null
      const interrupted = this.move(p,[ax,y+.02,az])
      if (interrupted) {
        reached = this.lastEnter?.[0] === p && this.lastEnter[1] === target
        reason = interrupted
        break
      }
      reached = i === count
    }
    if (reached && reason === 'clear' && typeof target === 'string' && target !== '@spawn'
        && !this.regions(p).includes(target)) {
      reason = 'missed'
      reached = false
    }
    return {reached,reason,...blocked,surfaces:[...new Set([...supports].map(i=>this.data.owners[i].name))].sort()}
  }

  regions(p) {
    return this.data.boxes.filter(b => this.inside[p].has(b.owner)).map(b => b.name).sort()
  }

  state(p, input) {
    const row = {
      variables:this.db[p] || {}, level:this.db[this.data.level] || {}, text:this.screens[p].labels(),
      position_m:this.positions[p], inside:this.regions(p),
      result:this.done ? this.results[p] || 'unspecified' : 'playing'
    }
    if (input?.expect?.objects) {
      row.objects = Object.create(null)
      for (const name of Object.keys(input.expect.objects)) {
        const id = +unique(Object.keys(this.data.owners).filter(key => this.data.owners[key].name === name),name)
        row.objects[name] = {...this.pose(id),visible:this.visible.get(id) ?? true,
          collision:this.collision.get(id) ?? this.data.owners[id].solid,moving:!!this.paths.get(id)?.moving}
      }
    }
    return row
  }

  step(input) {
    const p = this.players[(input.player || 1)-1]
    let movement
    if (input.to) this.move(p,input.to)
    if (input.walk) movement = this.walk(p,input.walk)
    if ('wait' in input) this.wait(input.wait)
    if (input.reconnect) this.reconnect(p)
    const result = this.state(p,input)
    if (movement) result.movement = movement
    return result
  }
}

function equivalent(actual, expected, name) {
  if (actual === expected) return
  if (typeof actual === 'number' && typeof expected === 'number' && Math.abs(actual-expected)<1e-5) return
  if (actual && expected && typeof actual === 'object' && typeof expected === 'object' &&
      Array.isArray(actual) === Array.isArray(expected) && Object.keys(expected).length === Object.keys(actual).length) {
    for (const key of Object.keys(expected)) equivalent(actual[key],expected[key],name+'.'+key)
    return
  }
  throw Error(name + ' 与成品记录不一致 ' + String(actual).slice(0,60) + ' / ' + String(expected).slice(0,60))
}

export function checkCase(data, test, lua) {
  const scene = new Journey(data, test.players, lua, test.faults, true)
  for (const [index, row] of test.steps.entries()) {
    const label = test.name + ' 第 ' + (index+1) + ' 步'
    const state = scene.step(row.input)
    equivalent(scene.time, row.at, label+' 时间')
    equivalent(state,row.state,label)
  }
  equivalent(scene.evidence, test.evidence, test.name+' 消息和进出顺序')
}

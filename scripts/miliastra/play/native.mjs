// Interprets a closed subset of the final level's mounted native graphs.
// This module is also run by Node against the independent Python GIL traces.
// No source text is evaluated as JavaScript, even when a file contains Lua.
export function requireValue(ok, why) {
  if (!ok) throw Error(why)
}
export const f32 = Math.fround
const xyz = ['x','y','z']
export const lerp3 = (a, b, t) => a.map((x, i) => x + (b[i] - x) * t)
export const unique = (rows, name) => {
  requireValue(rows.length === 1, '无法唯一识别 ' + name)
  return rows[0]
}

export class Screen {
  constructor(lua, client) {
    if (!client) return
    const rt = this.rt = lua.createRuntime({canvasWidth:1600, canvasHeight:900})
    this.walk = lua.walkControls
    rt.serverBridge = {receiveFromClient() { throw Error('本地试玩尚未覆盖界面主动请求') }}
    const kinds = {container:'container', text:'textbox', image:'image', area:'cursor', button:'button'}
    const templates = new Map(client.templates.map(t => [t.id, t]))
    for (const [id, t] of templates)
      rt.registerTemplate(id, {name:t.name, kind:kinds[t.kind] || 'container', active:true})
    const root = rt.addRoot({name:client.name, kind:'container', active:true})
    rt.mountScript({path:client.name.replace(/\.lua$/, ''), source:client.source, control:root, params:{}})
    this.checked = 0
    this.check()
  }

  check() {
    if (!this.rt) return
    while (this.checked < this.rt.logs.length) {
      const entry = this.rt.logs[this.checked++]
      requireValue(entry.level !== 'lua-error' && entry.level !== 'error', '界面脚本没有正常运行')
    }
  }

  labels() {
    this.check()
    const text = Object.create(null)
    for (const root of this.rt?.roots || []) this.walk(root, c => {
      if (!c.alive || !c.activeInHierarchy || !['textbox','textwindow'].includes(c.kind)) return
      for (let p = c; p; p = p.parent) if (!p.visible) return
      requireValue(!Object.hasOwn(text, c.name), '界面名称重复')
      text[c.name] = String(c.text ?? '')
    })
    return text
  }
}

export class Native {
  constructor(data, seats, lua, faults = []) {
    this.data = data
    this.lua = lua
    const group = data.groups[seats]
    this.players = group.players
    this.mounts = group.mounts
    this.clocks = group.clocks
    this.db = structuredClone(data.db)
    this.results = {}
    this.done = false
    this.time = 0
    this.timers = new Map()
    this.paths = new Map()
    this.visible = new Map()
    this.collision = new Map()
    this.teleports = []
    this.faults = faults
    this.seen = new Map()
    this.inbox = []
    this.screens = {}
    this.work = 0
    for (const p of this.players) this.reconnect(p)
  }

  reconnect(p) { this.screens[p] = new Screen(this.lua, this.data.client) }

  emit(player, name, params) {
    const seat = this.players.indexOf(player) + 1
    requireValue(seat && this.screens[player].rt, '无法向该席位发放消息')
    const key = seat + '/' + name
    const occurrence = (this.seen.get(key) || 0) + 1
    this.seen.set(key, occurrence)
    const fault = this.faults.find(f => f.player === seat && f.signal === name && f.occurrence === occurrence)
    this.evidence?.push(['send',this.time,player,name,params])
    if (fault?.action === 'drop') return
    const at = this.time + (fault?.seconds || 0)
    this.inbox.push({at, player, name, params})
    if (fault?.action === 'duplicate') this.inbox.push({at, player, name, params})
  }

  receive() {
    this.inbox.sort((a,b) => a.at - b.at)
    while (this.inbox[0]?.at <= this.time + 1e-9) {
      const {player, name, params} = this.inbox.shift()
      this.evidence?.push(['receive',this.time,player,name,params])
      this.screens[player].rt.sendClientSignal(name, params)
      this.screens[player].check()
    }
  }

  dispatch(owner, event, args = []) {
    const pending = [], outgoing = []
    const enqueue = (entity, code, values, type) => {
      for (const [id, target] of this.mounts) {
        if (entity !== null && target !== entity) continue
        const graph = this.data.programs[id]
        for (const [index, node] of Object.entries(graph)) {
          if (node.op === code && (type === undefined || type === node.type))
            pending.push({graph, owner:target, first:+index, args:values})
        }
      }
    }
    enqueue(owner, event, args)
    if (owner === null) {
      requireValue(pending.length && pending.every(r => r.graph[r.first].size === args.length - 1),
                   '本次请求没有对应的监听或参数数量不一致')
    }
    this.work = 0
    // The level model drains native variable events before the transport
    // publishes messages. Capture payloads immediately and publish as one batch.
    for (const current of pending) this.execute(current, enqueue, outgoing)
    for (const packet of outgoing) this.emit(...packet)
    this.afterDispatch()
  }

  afterDispatch() { this.receive() }

  write(target, name, value) {
    const previous = this.variable(target, name)
    requireValue(typeof previous === typeof value, '变量类型不一致')
    this.db[target][name] = value
    return previous
  }

  variable(id, name) {
    requireValue(Object.hasOwn(this.db[id] || {}, name), '变量不存在 ' + name)
    return this.db[id][name]
  }

  execute({graph, owner, first, args}, enqueue, outgoing) {
    const locals = new Map(), loops = new Map()
    const count = () => requireValue(++this.work <= 100000, '关卡单次执行过长')
    const input = (node, index) => {
      if (node.links[index]) return output(...node.links[index])
      requireValue(Object.hasOwn(node.pins, index), '节点缺少输入 ' + node.op)
      return node.pins[index]
    }
    const output = (id, port) => {
      count()
      const n = graph[id], a = i => input(n, i)
      if (first === id) {
        if (n.op === 91 || n.op === 92) {
          if (port === 0) return args[0]
          if (port === 2 || port === 3) return owner
          if (port === 4) return args[1]
          throw Error('无法推断角色编号')
        }
        if (port < 2) return owner
        requireValue(port - 2 < args.length, '事件输出未覆盖')
        return args[port - 2]
      }
      switch (n.op) {
        case 14: return a(0) === a(1)
        case 18:
          if (!port) return id
          if (!locals.has(id)) locals.set(id, a(0))
          return locals.get(id)
        case 50: return this.variable(a(0), a(1), n.default)
        case 73: return owner
        case 75: return a(0)
        case 128: {
          const list = a(0), i = a(1)
          requireValue(Array.isArray(list) && Number.isInteger(i) && i >= 0 && i < list.length, '列表越界')
          return list[i]
        }
        case 142: return a(0).length
        case 'pack': return Object.fromEntries(Object.entries(n.ports).map(([k,v]) => [v, a(+k)]))
        case 'unpack': {
          const name = n.ports[port], record = a(0)
          requireValue(name && Object.hasOwn(record, name), '记录缺少所需字段')
          return record[name]
        }
        case 169: {
          const length = a(0)
          requireValue(Number.isInteger(length) && length >= 0 && length <= 100, '列表项过多')
          return Array.from({length}, (_,i) => a(i+1))
        }
        case 200: return a(0) + a(1)
        case 226: return a(0) && a(1)
        case 229: return !a(0)
        case 230: return a(0) < a(1)
        case 231: return a(0) <= a(1)
        case 232: return a(0) > a(1)
        case 233: return a(0) >= a(1)
        case 248: return this.players
        case 259: {
          const p = this.players[-a(0) - 1]
          requireValue(p, '找不到角色的归属')
          return p
        }
        case 509:
          requireValue(loops.has(id) && port === 0, '列表迭代已经结束')
          return loops.get(id)
        default: throw Error('没有覆盖查询 ' + n.op)
      }
    }
    const follow = (n, branch) => {
      for (const id of n.next[branch] || []) execute(id)
    }
    const execute = id => {
      count()
      const n = graph[id], a = i => input(n, i)
      if (id !== first) switch (n.op) {
        case 2: return follow(n, a(0) ? 0 : 1)
        case 19: locals.set(a(0), a(1)); break
        case 22: {
          const target = a(0), name = a(1), value = a(2)
          const previous = this.write(target, name, value)
          this.evidence?.push(['write',this.time,target,name,previous,value])
          if (!(4 in n.pins || 4 in n.links) || a(4))
            enqueue(target, 36, [name, previous, value], n.type)
          break
        }
        case 77:
          requireValue(!this.done && Object.keys(this.results).length, '未设置本局结果')
          this.done = true
          break
        case 79: this.timer(a(0), a(1), a(3), a(2), 83); break
        case 240: this.collision.set(a(0), a(1)); break
        case 267: {
          const owner = a(0), motion = this.data.paths[owner]
          requireValue(motion?.name === a(1) && !this.paths.has(owner), '无法确认一段新的运动')
          const length = motion.waypoints.reduce((s, w) => s + w.seconds, 0)
          this.paths.set(owner, {start:this.time, due:this.time + length, motion, moving:true})
          break
        }
        case 288: {
          const v = a(1)
          this.teleports.push([a(0), xyz.map(key => v[key])])
          break
        }
        case 308: this.visible.set(a(0), a(1)); break
        case 311: {
          const entity = a(0), name = a(1)
          const row = this.clocks.find(([id, key]) => id === entity && key === name)
          requireValue(row?.[2] > 0, '找不到倒计时')
          this.timer(entity, name, [row[2]], false, 315)
          break
        }
        case 509:
          for (const item of a(0)) {
            loops.set(id, item)
            follow(n, 0)
          }
          loops.delete(id)
          return follow(n, 1)
        case 652:
          requireValue(this.players.includes(a(0)) && [4101,4102].includes(a(1)), '无法确认结算结果')
          this.results[a(0)] = a(1) === 4101 ? 'win' : 'lose'
          break
        case 'send': outgoing.push([a(0), n.signal, Array.from({length:n.size}, (_,i) => a(i+1))]); break
        default: throw Error('没有覆盖动作 ' + n.op)
      }
      follow(n, 0)
    }
    execute(first)
  }

  timer(entity, name, sequence, repeat, event) {
    requireValue(sequence.length && sequence.every(s => s > 0), '计时器缺少时长')
    this.timers.set([entity,event,name].join('/'),
      {entity, name, sequence, repeat, event, start:this.time, index:0, cycle:0, due:this.time+sequence[0]})
  }

  wait(seconds) {
    const requested = this.time + seconds
    let end = requested
    for (const p of this.paths.values()) {
      if (p.moving && requested < p.due && requested + 1e-10 >= p.start + p.motion.boundary)
        end = Math.max(end, p.due)
    }
    for (let guard = 0; guard < 10000; guard++) {
      if (this.done) return
      let next = end
      for (const p of this.paths.values()) if (p.moving) next = Math.min(next, p.due)
      for (const t of this.timers.values()) next = Math.min(next, t.due)
      for (const msg of this.inbox) next = Math.min(next, msg.at)
      const dt = Math.max(0, next - this.time)
      if (dt) for (const p of this.players) this.screens[p].rt?.step(dt)
      this.time += dt
      const fire = event => {
        for (const [key, t] of [...this.timers]) {
          if (t.event !== event || t.due > this.time || this.timers.get(key) !== t) continue
          if (this.done && event === 315) break
          const args = [t.name, t.index+1, t.cycle]
          if (++t.index >= t.sequence.length) {
            if (t.repeat) {
              t.index = 0
              t.start = t.due
              t.cycle++
            } else this.timers.delete(key)
          }
          if (this.timers.has(key)) t.due = t.start + t.sequence[t.index]
          this.dispatch(t.entity, event, args)
        }
      }
      fire(83)
      this.receive()
      for (const [id, p] of this.paths) {
        if (p.moving && p.due <= this.time && !this.done) {
          p.moving = false
          this.dispatch(id, 89, [p.motion.name])
        }
      }
      fire(315)
      this.flush()
      if (this.time >= end) return
    }
    throw Error('计时器触发过密')
  }
}

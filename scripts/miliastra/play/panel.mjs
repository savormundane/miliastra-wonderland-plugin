// One mounted graph session and one fresh WASM runtime per participating player.
import {Native, Screen, requireValue as need} from './native.mjs'

class Panel extends Screen {
  constructor(data, engine) {
    super()
    const {device, canvasWidth, canvasHeight, templates, root} = structuredClone(data.layout)
    need(canvasWidth === data.canvas[0] && canvasHeight === data.canvas[1], '成品界面尺寸发生变化')
    this.walk = engine.walkControls
    this.sent = []
    const rt = this.rt = engine.createRuntime({device, canvasWidth, canvasHeight})
    rt.serverBridge = {receiveFromClient: (name, packed) => {
      this.sent.push({name, params: packed.map(p => p.value)})
      need(this.sent.length <= 1000, '连续消息过多')
    }}
    for (const item of templates) rt.registerTemplate(item.prefabIndex, item)
    const tree = rt.addRoot(root)
    let control
    this.walk(tree, c => { if (c.prefabIndex === data.root) control = c })
    need(control, '找不到实际的界面挂载点')
    rt.mountScript({path:data.mapping.replace(/\.lua$/, ''), source:data.source, control, params:{}})
    this.checked = 0
    this.check()
  }

  check() {
    need(!this.rt.mountErrors.length, '界面没有成功启动')
    super.check()
  }
}

export class Table extends Native {
  constructor(data, engine, faults = [], test = false) {
    super(data, data.players.length, engine, faults)
    this.test = test
    this.journal = []
    this.alarm = []
    this.persisted = structuredClone(this.db)
    this.receive()
    if (!test) for (const entity of data.init) this.apply({op:'entity_created', entity})
  }

  reconnect(p) {
    this.screens[p]?.rt.destroy()
    this.screens[p] = new Panel(this.data, this.lua)
  }

  close() {
    for (const p of this.players) this.screens[p].rt.destroy()
  }

  variable(id, name, fallback) {
    const vars = this.db[id]
    if (!vars || !Object.hasOwn(vars, name)) {
      need(fallback !== undefined, '找不到关卡变量 ' + name)
      return structuredClone(fallback)
    }
    return vars[name]
  }

  write(id, name, value) {
    need(Number.isSafeInteger(id) && typeof name === 'string', '无法确定变量的归属')
    const vars = this.db[id] ??= Object.create(null)
    const previous = Object.hasOwn(vars, name) ? vars[name] : undefined
    Object.defineProperty(vars, name, {value, writable:true, enumerable:true, configurable:true})
    return previous
  }

  send(source, target, name, params) {
    const key = source + '/' + target + '/' + name
    const count = (this.seen.get(key) || 0) + 1
    this.seen.set(key, count)
    let delay = 0, copies = 1
    for (const f of this.faults) {
      if (f.name !== name || f.source !== undefined && f.source !== source ||
          f.target !== undefined && f.target !== target || f.occurrence !== undefined && f.occurrence !== count) continue
      if (f.action === 'drop') return
      if (f.action === 'duplicate') copies = 2
      else delay = f.delay
    }
    need(this.inbox.length < 10000, '消息队列已满')
    while (copies--) this.inbox.push({at:this.time + delay, source, target, name, params:structuredClone(params)})
    this.inbox.sort((a,b) => a.at - b.at)
  }

  collect() {
    for (const p of this.players) {
      const panel = this.screens[p]
      panel.check()
      for (const msg of panel.sent.splice(0)) this.send(p, 'server', msg.name, msg.params)
    }
  }

  emit(p, name, params) { this.send('server', p, name, params) }
  // All outputs of an event are sent before any response to that event is delivered.
  afterDispatch() {}
  flush() {}

  dispatch(owner, event, args) {
    if (event === 83 && this.test)
      this.alarm.push({time:this.time, entity:owner, timer:args[0], index:args[1], cycle:args[2]})
    super.dispatch(owner, event, args)
  }

  receive() {
    this.collect()
    let budget = 10000
    while (this.inbox[0]?.at <= this.time) {
      need(--budget > 0, '消息一直在互相触发')
      const {at, source, target, name, params} = this.inbox.shift()
      if (this.test) this.journal.push(structuredClone({time:at, source, target, name, params}))
      if (target === 'server') this.dispatch(null, 'request:' + name, [source, ...params])
      else {
        need(this.players.includes(target), '回信找不到目标玩家')
        this.screens[target].rt.sendClientSignal(name, params)
      }
      this.collect()
    }
  }

  apply(s) {
    let result
    const panel = this.screens[s.client]
    switch(s.op) {
      case 'entity_created': this.dispatch(s.entity, 71); break
      case 'tap': {
        need(panel && Number.isFinite(s.x) && Number.isFinite(s.y) && s.x >= 0 && s.x < this.data.canvas[0]
          && s.y >= 0 && s.y < this.data.canvas[1], '点击不在试玩区')
        const hit = this.lua.injectPlayPointer({runtime:panel.rt}, 'click', s.x, s.y, {silent:true})
        result = hit?.name ?? null
        need(s.hit === undefined || s.hit === result, '未点中 ' + s.hit)
        break
      }
      case 'tick': this.wait(s.dt); return
      case 'settle': this.persisted = structuredClone(this.db); break
      case 'reenter': this.db = structuredClone(this.persisted); break
      case 'restart_client':
        need(!this.inbox.some(p => p.source === s.client || p.target === s.client), '还有消息未到达')
        this.reconnect(s.client)
        break
      default: throw Error('不能回放该动作')
    }
    this.receive()
    return result
  }
}

function same(a, b) {
  if (a === b) return true
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) < 1e-8
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object' || Array.isArray(a) !== Array.isArray(b)) return false
  return Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every(k => Object.hasOwn(b, k) && same(a[k], b[k]))
}

export function checkPanel(data, engine) {
  const t = data.test
  const table = new Table(data, engine, t.faults, true)
  let checks = 0, step = 0
  function expect(s) {
    const value = s.control ? table.screens[s.client].labels()[s.control] ?? null : table.variable(s.entity, s.variable)
    need(same(value, s.equals), '与关卡不一致，检查 ' + (s.control || s.variable))
    checks++
  }
  try {
    for (const s of t.steps) {
      step++
      if (s.op === 'expect') expect(s)
      else table.apply(s)
    }
    for (const s of t.assertions) expect(s)
    need(checks === t.checks && !table.inbox.length, '联测没有完整完成')
    need(same(table.alarm, t.timers), '闹钟时间与关卡不符')
    need(same(table.journal, t.journal), '消息投递与关卡不符')
    need(same(table.db, t.db), '关卡数据与检查结果不符')
  } catch(e) {
    throw Error('第 ' + step + ' 步。' + e.message)
  } finally {
    table.close()
  }
  return checks
}

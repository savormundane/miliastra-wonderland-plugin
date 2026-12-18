import test from 'node:test'
import assert from 'node:assert/strict'
import { createRuntime } from '../src/index.js'

function mount(rt, name, source) {
  const control = rt.addRoot({ name, kind: 'container', active: true })
  const script = rt.mountScript({ control, path: name, source })
  assert.deepEqual(rt.mountErrors, [])
  return script
}

test('a key callback can destroy its script without invalidating another Lua state', t => {
  const rt = createRuntime()
  t.after(() => rt.destroy())
  const victim = mount(rt, 'victim', `
    function OnStart()
      script.object:AddKeyEventListener(Enum.KeyEventType.KeyboardCraftspersonKey1Down, function()
        game.DestroyClientUIControl(script.object)
        return true
      end)
    end
    function OnDestroy() print('released') end
  `)
  const other = mount(rt, 'other', `
    local first=game.FindClientUIRoot('victim'):GetScriptByPath('victim')
    function Check()
      assert(not first.alive)
      local ok,err=pcall(function() first:Invoke('OnStart') end)
      assert(not ok and tostring(err):match('destroyed'))
      return math.maxinteger
    end
  `)
  rt.injectKey('KeyboardCraftspersonKey1Down')
  assert.equal(victim.alive, false)
  assert.throws(() => victim.invoke('OnStart', []), /destroyed/)
  assert.equal(other.invoke('Check', []), 9223372036854775807n)
  assert.deepEqual(rt.logs.map(row => row.text), ['released'])
  assert.equal(rt.luaStates.size, 2)
  assert.equal(rt.luaFunctions.size, 0)
})

test('nested Invoke preserves return values when the target destroys itself', t => {
  const rt = createRuntime()
  t.after(() => rt.destroy())
  mount(rt, 'callee', `
    function Remove()
      game.DestroyClientUIControl(script.object)
      return 9007199254740993, '已销毁'
    end
  `)
  mount(rt, 'caller', `
    function OnStart()
      local s = game.FindClientUIRoot('callee'):GetScriptByPath('callee')
      local id, text = s:Invoke('Remove')
      assert(id == 9007199254740993 and text == '已销毁' and not s.alive)
    end
  `)
  assert.equal(rt.luaStates.size, 2)
})

test('two scripts returning the same native function retain independent callbacks', t => {
  const rt = createRuntime()
  t.after(() => rt.destroy())
  const get = 'function Get() return type end'
  const first = mount(rt, 'first', get)
  const second = mount(rt, 'second', get)
  const a = first.invoke('Get', [])
  const b = second.invoke('Get', [])
  assert.equal(a('value'), 'string')
  rt.destroyControl(first.object)
  assert.equal(b(42), 'number')
  assert.equal(rt.luaFunctions.size, 1)
})

test('destroying a script during initialization cancels subsequent phases', t => {
  const rt = createRuntime()
  t.after(() => rt.destroy())
  const s = mount(rt, 'early', `
    function OnInit() game.DestroyClientUIControl(script.object) end
    function OnEnable() error('late enable') end
    function OnStart() error('late start') end
  `)
  assert.equal(s.alive, false)
  assert.equal(rt.luaStates.size, 1)
  assert.deepEqual(rt.logs, [])
})

test('global metamethods run inside pcall and cannot intercept host rebinding', t => {
  const rt = createRuntime()
  t.after(() => rt.destroy())
  const s = mount(rt, 'meta', `
    function OnStart()
      script = nil
      setmetatable(_G, {
        __index = function(_, k)
          if k == 'OnLevelUpdate' then error('level lookup') end
          if k == 'ReadName' then return function() return script.object.name end end
        end,
        __newindex = function() error('unexpected write') end,
      })
    end
  `)
  rt.step()
  assert.match(rt.logs[0].text, /OnLevelUpdate: .*level lookup/)
  assert.equal(s.invoke('ReadName', []), 'meta')
  assert.throws(() => s.invoke('OnLevelUpdate', []), /level lookup/)
  rt.destroy()
  assert.equal(rt.luaStates.size, 0)
})

test('a WASM trap retires only the affected runtime and permits a fresh boot', t => {
  const rt = createRuntime(), other = createRuntime()
  t.after(() => { rt.destroy(); other.destroy() })
  const source = 'function Run(f) return f(42) end'
  const first = mount(rt, 'first', source)
  const second = mount(other, 'second', source)
  const fail = () => { throw new WebAssembly.RuntimeError('trap') }
  assert.throws(() => first.invoke('Run', [fail]), /trap/)
  assert.throws(() => rt.step(), /restart play/)
  rt.destroy()
  assert.equal(rt.luaStates.size, 0)
  assert.equal(second.invoke('Run', [x => x]), 42)
  assert.equal(mount(rt, 'restarted', source).invoke('Run', [x => x]), 42)
})

test('host calls recover after repeated Lua and native errors, cycles and memory growth', t => {
  const rt = createRuntime()
  t.after(() => rt.destroy())
  const s = mount(rt, 'stress', `
    function Check(fn, data)
      for i=1,500 do
        assert(not pcall(function() script.object:SetVisible(nil) end))
        assert(not pcall(function() error('expected') end))
      end
      local cycle={}; cycle.self=cycle
      assert(not pcall(print, cycle))
      local str=string.rep('中', 500000)
      assert(#str == 1500000)
      return fn(data) .. str:sub(-3)
    end
    function Echo(...) return ... end
  `)
  assert.equal(s.invoke('Check', [x => x, '甲\0乙']), '甲\0乙中')
  const args = Array.from({ length: 250 }, (_, i) => i)
  assert.deepEqual([...s.invoke('Echo', args)], args)
  const cyclic = {}; cyclic.self = cyclic
  assert.throws(() => s.invoke('Echo', [cyclic]), /cyclic/)
  assert.equal(s.invoke('Echo', [42]), 42)
})

test('temporary control handles and JS function arguments are released before state close', t => {
  const rt = createRuntime()
  t.after(() => rt.destroy())
  const s = mount(rt, 'gc', `
    function Check(fn)
      local c=game.FindClientUIRoot('gc')
      assert(c.SetVisible == script.object.SetVisible)
      return c == script.object and fn(c.name)
    end
  `)
  const L = s.env
  const collect = () => { L.w.qx_collect(L.ptr); L.w.qx_collect(L.ptr); return L.refs.size }
  assert.equal(s.invoke('Check', [x => x]), 'gc')
  const before = collect()
  for (let i = 0; i < 1000; i++) assert.equal(s.invoke('Check', [x => x]), 'gc')
  assert.equal(collect(), before)
  rt.destroyControl(s.object)
  assert.equal(L.refs.size, 0)
})

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createStudio } from '../index.js'
import { normalizeCase } from '../autotest/format.js'
import { evaluateAssert } from '../autotest/assert.js'

function addRootScript(studio, path, source) {
  studio.patch({ op: 'addScript', controlId: 'n1', controlAsset: 'server-control-template', path, source })
}

test('replay restores the starting seat, language and canvas and fires second-boundary inputs on frame 30', t => {
  const studio = createStudio()
  t.after(() => studio.playStop())
  addRootScript(studio, 'clock', `
    local n = 0
    function OnStart()
      script:EnableUpdate(true)
      game.PauseLevelTime(true)
      script:RegisterServerSignalHandler('Check', function() print(n, game.GetLanguageType().Name, game.IsLevelTimePaused()) end)
    end
    function OnLevelUpdate() n = n + 1 end`)
  studio.playStart({ playerCount: 2, viewPlayerIndex: 2, language: 'LanguageEng', canvasId: 'pc-16-9' })
  studio.playServerSet('PlayerSelf', 'First', 123)
  studio.playSetView(1)
  const spec = studio.playHistory().case
  assert.equal(spec.canvasId, 'pc-16-9')
  spec.events.push({ t: 1, kind: 'serverSend', name: 'Check' })
  spec.asserts.push({ kind: 'log', at: 1, contains: '30\tLanguageEng\tfalse' })
  const report = studio.playRunCase(spec)
  assert.equal(report.passed, true, JSON.stringify(report.results))
  assert.equal(report.frame, 30)
  assert.equal(studio.playGet().server.vars.Player2.First.value, 123)
})

test('hit replay probes the actual button without injecting a click and explains a mismatch', () => {
  const studio = createStudio()
  studio.playStart()
  const hit = { kind: 'hit', x: 800, y: 450, equals: '预设按钮' }
  const spec = studio.playSaveCase({ asserts: [hit] })
  assert.equal(spec.events.length, 0)
  assert.equal(studio.playRunCase(spec).passed, true)
  const report = studio.playRunCase({ ...spec, asserts: [{ ...hit, equals: null }] })
  assert.equal(report.passed, false)
  assert.match(report.results[0].message, /预设按钮.*target/)
  studio.playStop()
})

test('server setVar reaches Lua handlers and SendSignal is recorded inbound', () => {
  const studio = createStudio()
  addRootScript(studio, 'main', `
function OnStart()
  script:RegisterCustomVariableChangedHandler(Enum.CustomVariableEntityType.PlayerSelf, "Gold", function(entityType, varName)
    print("gold", game.GetGlobalCustomVariableValue(entityType, varName))
  end)
  script:RegisterServerSignalHandler("Battle_OnReward", function(signalName, params)
    print("reward", params[1])
  end)
  local sig = game.ServerSignal("Battle_ReportKill")
  sig:AddInt(3)
  sig:SendSignal()
end
`)
  const started = studio.playStart()
  assert.ok(started.server.inbound.some((row) => row.name === 'Battle_ReportKill' && row.values[0] === 3))
  studio.playServerSet('PlayerSelf', 'Gold', 42)
  const afterSet = studio.playGet()
  assert.equal(afterSet.server.vars.PlayerSelf.Gold.value, 42)
  assert.ok(afterSet.serverVars.some((row) => row.entityType === 'PlayerSelf' && row.name === 'Gold' && row.value === 42))
  assert.deepEqual(studio.playServerGet().vars.map((row) => row.name).sort(), ['Gold'])
  assert.match(afterSet.logs.map((row) => row.text).join('\n'), /gold\t42/)
  assert.equal(afterSet.logs.every((row) => row.source === 'client'), true)
  studio.playServerGet('Level', 'Missing')
  const afterMissing = studio.playGet()
  assert.match(afterMissing.serverLogs.map((row) => row.text).join('\n'), /returning nil \(simulator policy\)/)
  assert.doesNotMatch(afterMissing.logs.map((row) => row.text).join('\n'), /returning nil/)
  studio.playServerSend('Battle_OnReward', [7])
  const afterSend = studio.playGet()
  assert.match(afterSend.logs.map((row) => row.text).join('\n'), /reward\t7/)
  studio.playStop()
})

test('client signals emitted during OnUpdate use the current runtime frame time', () => {
  const studio = createStudio()
  addRootScript(studio, 'signal-clock', `
function OnStart() script:EnableUpdate(true) end
function OnUpdate()
  game.ServerSignal("FrameSignal"):SendSignal()
  script:EnableUpdate(false)
end
`)
  studio.playStart()
  const after = studio.playStep(0.25)
  const signal = after.server.inbound.find((entry) => entry.name === 'FrameSignal')
  assert.equal(signal.time, 0.25)
  studio.playStop()
})

test('duration advances Lua frames with no events or assertions', () => {
  const studio = createStudio()
  studio.patch({
    op: 'addScript',
    controlId: 'n1',
    controlAsset: 'server-control-template',
    path: 'duration',
    source: `
function OnStart() script:EnableUpdate(true) end
function OnUpdate() print("duration frame") end
`,
  })
  try {
    const report = studio.playRunCase({ duration: 0.25, dt: 0.125, events: [], asserts: [] })
    assert.equal(report.passed, true)
    assert.equal(report.snapshot.time, 0.25)
    assert.equal(report.snapshot.logs.filter((row) => row.text === 'duration frame').length, 2)
  } finally {
    studio.playStop()
  }
})

test('a fixed-step run stops at the first frame reaching the requested time', () => {
  const studio = createStudio()
  try {
    for (const [duration, frames] of [[0.5, 15], [1, 30], [0.51, 16]]) {
      const report = studio.playRunCase({ duration })
      assert.equal(report.snapshot.frame, frames)
      assert.ok(Math.abs(report.snapshot.time - frames / 30) < 1e-8)
    }
  } finally {
    studio.playStop()
  }
})

test('duration normalization accepts optional nonnegative seconds for object cases', () => {
  for (const form of [{}, { queue: [] }, { steps: [] }]) {
    assert.equal(normalizeCase(form).duration, undefined)
    for (const duration of [0, 0.25]) assert.equal(normalizeCase({ ...form, duration }).duration, duration)
    for (const duration of [-1, Infinity, NaN, '1', null, true]) {
      assert.throws(() => normalizeCase({ ...form, duration }), /duration.*nonnegative finite number/)
    }
  }
})

test('saved server logic reacts to a client signal with PlayerSelf/Level writes and a PlayerSelf response', () => {
  const studio = createStudio()
  const configured = studio.patch({
    op: 'setServerLogic',
    logic: {
      rules: [{
        id: 'earn-gold',
        entityType: 'PlayerSelf',
        signalName: 'EarnGold',
        actions: [
          { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: { fromSignalParam: 0 } },
          { kind: 'setCustomVariable', entityType: 'Level', name: 'LastReward', value: 'gold' },
          {
            kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'GoldChanged',
            params: [{ fromSignalParam: 0 }, 'ok'],
          },
        ],
      }],
    },
  })
  assert.equal(configured.serverLogic.rules[0].actions[2].target, 'PlayerSelf')
  addRootScript(studio, 'server-logic.lua', `
function OnStart()
  script:RegisterCustomVariableChangedHandler(Enum.CustomVariableEntityType.PlayerSelf, "Gold", function(entityType, name)
    print("gold", game.GetGlobalCustomVariableValue(entityType, name))
  end)
  script:RegisterServerSignalHandler("GoldChanged", function(name, params)
    print("ack", name, params[1], params[2])
  end)
  local signal = game.ServerSignal("EarnGold")
  signal:AddInt(7)
  signal:SendSignal()
end
`)

  const snap = studio.playStart()
  assert.equal(snap.server.vars.PlayerSelf.Gold.value, 7)
  assert.equal(snap.server.vars.Level.LastReward.value, 'gold')
  assert.equal(snap.server.outbound[0].target, 'PlayerSelf')
  assert.match(snap.logs.map((row) => row.text).join('\n'), /gold\t7/)
  assert.match(snap.logs.map((row) => row.text).join('\n'), /ack\tGoldChanged\t7\tok/)

  const archive = JSON.parse(Buffer.from(studio.exportData('save').data, 'base64').toString('utf8'))
  assert.equal(archive.version, 4)
  const restored = createStudio(archive)
  assert.deepEqual(restored.get().serverLogic, configured.serverLogic)
  studio.playStop()
})

test('saved entity creation rules initialize all players before client OnStart and rerun only on a fresh play', () => {
  const studio = createStudio()
  const logic = { rules: [
    { id: 'level', event: 'entityCreated', entityType: 'Level', actions: [
      { kind: 'setCustomVariable', entityType: 'Level', name: 'Phase', value: 'ready' },
    ] },
    { id: 'players', event: 'entityCreated', entityType: 'PlayerSelf', actions: [
      { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 10 },
    ] },
    { id: 'player2', event: 'entityCreated', entityType: 'Player2', actions: [
      { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 20 },
    ] },
  ] }
  studio.patch({ op: 'setServerLogic', logic })
  addRootScript(studio, 'initialized.lua', `
function OnStart()
  print("initial", game.GetGlobalCustomVariableValue(Enum.CustomVariableEntityType.Level, "Phase"),
    game.GetGlobalCustomVariableValue(Enum.CustomVariableEntityType.PlayerSelf, "Gold"))
end
`)
  const archive = JSON.parse(Buffer.from(studio.exportData('save').data, 'base64').toString('utf8'))
  const restored = createStudio(archive)
  assert.deepEqual(restored.get().serverLogic, studio.get().serverLogic)
  try {
    const started = restored.playStart({ playerCount: 2, viewPlayerIndex: 2 })
    assert.equal(started.server.vars.Level.Phase.value, 'ready')
    assert.equal(started.server.vars.Player1.Gold.value, 10)
    assert.equal(started.server.vars.Player2.Gold.value, 20)
    assert.match(started.logs.map(row => row.text).join('\n'), /initial\tready\t20/)
    assert.deepEqual(started.server.inbound, [])
    assert.doesNotMatch(started.serverLogs.map(row => row.text).join('\n'), /missing/)
    const asOne = restored.playSetView(1)
    assert.match(asOne.logs.map(row => row.text).join('\n'), /initial\tready\t10/)
    restored.playServerSet('PlayerSelf', 'Gold', 99)
    restored.playStep(0.1)
    restored.playPause()
    restored.playResume()
    restored.playSetView(2)
    restored.playSetView(1)
    assert.equal(restored.playGet().server.vars.Player1.Gold.value, 99)
    const switched = restored.playSetCanvas('mobile-16-9')
    assert.equal(switched.server.vars.Player1.Gold.value, 10)
    assert.equal(switched.server.vars.Player2.Gold.value, 20)
    assert.match(switched.logs.map(row => row.text).join('\n'), /initial\tready\t10/)
    restored.playStop()
    const restarted = restored.playStart({ playerCount: 1 })
    assert.equal(restarted.server.vars.Player1.Gold.value, 10)
    assert.equal(restarted.server.vars.Player2, undefined)
    assert.match(restarted.logs.map(row => row.text).join('\n'), /initial\tready\t10/)
  } finally { restored.playStop() }
})

test('logic enable settings survive archive round trips and are applied on the next play, not to an existing session', () => {
  const studio = createStudio()
  const rules = [
    { id: 'init', enabled: false, event: 'entityCreated', entityType: 'PlayerSelf', actions: [
      { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 10 },
    ] },
    { id: 'earn', entityType: 'PlayerSelf', signalName: 'Earn', actions: [
      { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 99 },
    ] },
  ]
  studio.patch({ op: 'setServerLogic', logic: { enabled: false, rules } })
  addRootScript(studio, 'earn.lua', `
function OnStart()
  game.ServerSignal("Earn"):SendSignal()
end
`)
  const restored = createStudio(studio.archiveData())
  assert.deepEqual(restored.get().serverLogic, { version: 1, enabled: false, rules })
  try {
    const disabled = restored.playStart()
    assert.deepEqual(disabled.server.vars.Player1, {})
    assert.equal(disabled.server.inbound[0].name, 'Earn')
    restored.patch({ op: 'setServerLogic', logic: { enabled: true, rules } })
    assert.equal(restored.playGet().server.logic.enabled, false)
    const enabled = restored.playStart()
    assert.equal(enabled.server.vars.Player1.Gold.value, 99)
    assert.equal(enabled.serverLogs.some(row => row.text.includes('logic init:')), false)
    const allDisabled = rules.map(rule => ({ ...rule, enabled: false }))
    restored.patch({ op: 'setServerLogic', logic: { rules: allDisabled } })
    assert.deepEqual(restored.playStart().server.vars.Player1, {})
    restored.patch({ op: 'setServerLogic', logic: { rules: [{ ...rules[0], enabled: true }, { ...rules[1], enabled: false }] } })
    assert.equal(restored.playStart().server.vars.Player1.Gold.value, 10)
  } finally { restored.playStop() }
})

test('VAR73: SendSignal returns before the player write, including repeated values', t => {
  const studio = createStudio()
  t.after(() => studio.playStop())
  const entityType = 'PlayerSelf'
  studio.patch({ op: 'setServerLogic', logic: {
    variables: { defs: [{ entityType, name: 'Same', type: 'Int' }] },
    rules: [{ entityType, signalName: 'Set', actions: [
      { kind: 'setCustomVariable', entityType, name: 'Same', value: { fromSignalParam: 0 } },
    ] }],
  } })
  addRootScript(studio, 'var73.lua', `
    local et = Enum.CustomVariableEntityType.PlayerSelf
    local values, i = {73,73,74}, 0
    local function read() return game.GetGlobalCustomVariableValue(et,'Same') end
    function OnStart()
      script:RegisterCustomVariableChangedHandler(et,'Same',function() print('callback',read()) end)
      script:EnableUpdate(true)
    end
    function OnUpdate()
      i=i+1
      local sig=game.ServerSignal('Set')
      sig:AddInt(values[i]);sig:SendSignal();print('returned',read())
    end`)
  studio.playStart()
  for (let i = 0; i < 3; i++) studio.playStep(1/30)
  assert.deepEqual(studio.playGet().logs.map(row => row.text), [
    'returned\t0','callback\t73','returned\t73','callback\t73','returned\t73','callback\t74',
  ])
})

test('SIGNAL73: Lua Int, Vector3 and IntList survive typed server loopback with device conversions', t => {
  const studio = createStudio()
  t.after(() => studio.playStop())
  const params = ['Int','Vector3','IntList'].map((type,i) => ({name:`p${i}`,type}))
  studio.patch({ op:'setServerLogic', logic:{
    signalSchemas:[{ name:'S73', params }],
    rules:[{ entityType:'PlayerSelf', signalName:'S73', actions:[{
      kind:'sendClientScriptSignal', target:'PlayerSelf', signalName:'S73',
      params:params.map((_,fromSignalParam) => ({fromSignalParam})),
    }] }],
  } })
  addRootScript(studio, 'loop.lua', `
    function OnStart()
      local inside = true
      script:RegisterServerSignalHandler('S73',function(name,p)
        assert(not inside and math.type(p[1])=='integer' and math.type(p[3][1])=='integer')
        print(name,p[1],tostring(p[2].x),tostring(p[2].y),tostring(p[2].z),table.concat(p[3],','))
      end)
      local function send(i,v,l)
        local s=game.ServerSignal('S73')
        s:AddInt(i);s:AddVector3(v);s:AddIntList(l);s:SendSignal()
      end
      send(1.5,{},{1.5,-1.5})
      send(73,{x=2,y=3,z=4},{73,-73})
      send(2.0,{x=5,y=6},{2.0,-2.0})
      send(-1.5,{x=1.25,y=-2.5,z=3.75},{1.5,73,-1.5})
      inside=false
    end`)
  studio.playStart()
  studio.playStep(0.1)
  assert.deepEqual(studio.playGet().logs.map(row=>row.text), [
    'S73\t0\t0.0\t0.0\t0.0\t0,0', 'S73\t73\t2.0\t3.0\t4.0\t73,-73',
    'S73\t2\t5.0\t6.0\t0.0\t2,-2', 'S73\t0\t1.25\t-2.5\t3.75\t0,73,0',
  ])
})

test('CRED73D: entity creation writes the player credential before the marker, repeated reads use fresh keys', t => {
  const studio = createStudio()
  t.after(() => studio.playStop())
  const entityType = 'PlayerSelf'
  studio.patch({ op: 'setServerLogic', logic: {
    variables: { defs: ['Cred', 'Empty', 'Marker'].map(name => ({ entityType, name, type: name === 'Marker' ? 'Int' : 'PlayerCredential' })) },
    rules: [{ event: 'entityCreated', entityType, actions: [
      { kind: 'setCustomVariable', entityType, name: 'Cred', value: { fromPlayer: { entityType, field: 'credential' } } },
      { kind: 'setCustomVariable', entityType, name: 'Marker', value: 73 },
    ] }],
  } })
  addRootScript(studio, 'cred.lua', `
    function OnStart()
      local function read(k) return game.GetGlobalCustomVariableValue(Enum.CustomVariableEntityType.PlayerSelf,k) end
      local a,b,empty = read('Cred'),read('Cred'),read('Empty')
      print(read('Marker'),type(a),a==b,rawequal(a,b),({[a]=1})[b],a==empty,rawequal(a,empty))
    end`)
  studio.playStart()
  const play = studio.playGet()
  assert.ok(play.server.vars.PlayerSelf.Cred.value)
  assert.ok(play.logs.some(row => row.text === '73\tuserdata\tfalse\tfalse\tnil\tfalse\tfalse'))
})

test('server player queries and callback credential lists cross into Lua as opaque values', t => {
  const studio = createStudio()
  t.after(() => studio.playStop())
  studio.patch({ op: 'setServerLogic', logic: {
    mirrorCenter: { players: [{ credential: 'A', seat: 1 }], mirrors: [{ credential: 'A', key: 1, rows: {} }] },
    rules: [
      { signalName: 'Ask', entityType: 'PlayerSelf', actions: [
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Owner', value: { fromPlayer: { entityType: 'PlayerSelf', field: 'credential' } } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Copy', value: { fromVariable: { entityType: 'PlayerSelf', name: 'Owner' } } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Ratio', value: { fromSignalParam: 0 } },
        { kind: 'requestMirrors', mode: 'players', credentials: ['A'], eventName: 'me' }] },
      { event: 'mirrorReceived', eventName: 'me', entityType: 'PlayerSelf', actions: [{ kind: 'sendClientScriptSignal', signalName: 'Reply', target: 'PlayerSelf',
        params: [{ fromPlayer: { entityType: 'PlayerSelf', field: 'credential' } }, { fromResult: 'credentials' },
          { fromVariable: { entityType: 'PlayerSelf', name: 'Ratio' } }] }] },
    ],
  } })
  addRootScript(studio, 'credential.lua', `
function OnStart()
  script:RegisterServerSignalHandler('Reply', function(_, p)
    local copy = game.GetGlobalCustomVariableValue(Enum.CustomVariableEntityType.PlayerSelf, 'Copy')
    print('reply', type(p[1]), typeof(p[1]), typeof(p[2][1]), typeof(copy), math.type(p[3]))
  end)
  local ask = game.ServerSignal('Ask')
  ask:AddFloat(1.0)
  ask:SendSignal()
end`)
  studio.playStart()
  assert.match(studio.playGet().logs.map(row => row.text).join('\n'), /reply\tuserdata\tPlayerCredential\tPlayerCredential\tPlayerCredential\tfloat/)
})

test('16 clients isolate PlayerSelf, receive targeted and broadcast signals, and replay the selected seat', t => {
  const studio = createStudio()
  t.after(() => studio.playStop())
  studio.patch({
    op: 'setServerLogic',
    logic: {
      rules: [{
        id: 'earn',
        entityType: 'PlayerSelf',
        signalName: 'Earn',
        actions: [
          { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: { fromSignalParam: 0 } },
          { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'Ack', params: [{ fromSignalParam: 0 }] },
        ],
      }],
    },
  })
  addRootScript(studio, 'seat.lua', `
function OnStart()
  script:RegisterCustomVariableChangedHandler(Enum.CustomVariableEntityType.PlayerSelf, "Gold", function(entityType, name)
    print("gold", game.GetGlobalCustomVariableValue(entityType, name))
  end)
  script:RegisterServerSignalHandler("Ack", function(name, params)
    print("ack", params[1])
  end)
end
`)

  const started = studio.playStart({ playerCount: 16 })
  assert.equal(started.playerCount, 16)
  assert.equal(started.viewPlayerIndex, 1)
  assert.equal(started.players.length, 16)

  studio.playServerSet('PlayerSelf', 'Gold', 1)
  studio.playSetView(2)
  studio.playServerSet('PlayerSelf', 'Gold', 2)
  const asTwo = studio.playGet()
  assert.equal(asTwo.viewPlayerIndex, 2)
  assert.equal(asTwo.server.vars.PlayerSelf.Gold.value, 2)
  assert.equal(asTwo.server.vars.Player1.Gold.value, 1)
  assert.equal(asTwo.server.vars.Player2.Gold.value, 2)
  assert.match(asTwo.logs.map((row) => row.text).join('\n'), /gold\t2/)
  assert.doesNotMatch(asTwo.logs.map((row) => row.text).join('\n'), /gold\t1/)

  studio.playSetView(1)
  const asOne = studio.playGet()
  assert.equal(asOne.viewPlayerIndex, 1)
  assert.equal(asOne.server.vars.PlayerSelf.Gold.value, 1)
  assert.match(asOne.logs.map((row) => row.text).join('\n'), /gold\t1/)

  studio.playServerSend('Ack', ['private'], 'Player16')
  studio.playServerSend('Ack', ['all'], 'AllPlayers')
  for (let i = 1; i <= 16; i++) {
    const logs = studio.playSetView(i).logs.map(row => row.text)
    assert.equal(logs.includes('ack\tprivate'), i === 16)
    assert.equal(logs.filter(text => text === 'ack\tall').length, 1)
  }
  studio.playServerSet('PlayerSelf', 'Gold', 160)
  studio.playServerSet('AvatarSelf', 'Hp', 42)
  const recording = studio.playSaveCase({ asserts: [
    { kind: 'var', entityType: 'Player16', name: 'Gold', equals: 160 },
    { kind: 'var', entityType: 'Avatar16', name: 'Hp', equals: 42 },
    { kind: 'var', entityType: 'Player1', name: 'Gold', equals: 1 },
    { kind: 'log', contains: 'gold\t160' },
  ] })
  studio.playStop()
  const replay = createStudio(studio.archiveData())
  t.after(() => replay.playStop())
  const report = replay.playRunCase(recording)
  assert.equal(report.passed, true, JSON.stringify(report.results))
  assert.throws(() => replay.playRunCase({ playerCount: 16, events: [{ kind: 'view', playerIndex: 17 }] }), /playerIndex/)
  const queued = replay.playRunCase({ playerCount: 16, steps: [
    { do: 'view', playerIndex: 16 },
    { do: 'serverSet', entityType: 'PlayerSelf', name: 'Gold', value: 16 },
    { assert: { kind: 'var', entityType: 'Player16', name: 'Gold', equals: 16 } },
  ] })
  assert.equal(queued.passed, true, JSON.stringify(queued.results))
})

test('pointer history saves a reusable case, replays JSON/Lua assertions and keeps failure snapshots', () => {
  const studio = createStudio()
  addRootScript(studio, 'main', `
function OnStart()
  script.object.showCursor = true
  local button = script.object:FindChild("预设按钮")
  button:AddCursorEventListener(Enum.CursorEventType.CursorClick, function()
    print("replay-hit")
  end)
end
`)
  studio.playStart()
  studio.playPointer('click', 800, 450)
  const history = studio.playHistory()
  assert.ok(history.events.some(row => row.kind === 'pointer' && row.payload.type === 'click'))
  const spec = studio.playSaveCase({
    name: 'replay-click',
    asserts: [
      { kind: 'log', contains: 'replay-hit' },
      { kind: 'tree', name: '预设按钮', exists: true },
      {
        kind: 'lua',
        source: `
if not query.logContains("replay-hit") then error("missing replay-hit") end
local button = query.control("预设按钮")
if button == nil then error("missing button") end
`,
      },
    ],
  })
  assert.equal(spec.format, 'qxqy-autotest')
  assert.equal(spec.version, 1)
  assert.ok(spec.events.length >= 1)
  const report = studio.playRunCase(spec)
  assert.equal(report.passed, true)
  assert.equal(report.results.length, 3)
  assert.ok(report.results.every((row) => row.ok))

  const failed = studio.playRunCase({
    ...spec,
    asserts: [{ kind: 'log', contains: 'this-log-does-not-exist' }],
  })
  assert.equal(failed.passed, false)
  assert.equal(failed.failedAt, 0)
  assert.ok(Array.isArray(failed.snapshot.logs))
  studio.playStop()
})

test('queue shorthand and unknown assert kinds are rejected instead of silently passing', () => {
  const spec = normalizeCase([
    { do: 'start' },
    { do: 'pointer', type: 'click', x: 800, y: 450 },
    { do: 'step', dt: 0.1 },
    { kind: 'log', contains: 'ok' },
  ])
  assert.equal(spec.events[0].kind, 'pointer')
  assert.ok(spec.asserts[0].at > 0)
  assert.throws(() => normalizeCase({ events: [], asserts: [{ kind: 'unknown' }] }), /unsupported assert kind/)
  const judged = evaluateAssert({ kind: 'log', contains: 'hit' }, { logs: [{ level: 'info', text: 'hit', time: 0 }] })
  assert.equal(judged.ok, true)
})

test('64-bit signal values survive rule forwarding, JSON snapshots and recorded replay', (t) => {
  const studio = createStudio()
  t.after(() => studio.playStop())
  const max = { $int64: '9223372036854775807' }
  const min = { $int64: '-9223372036854775808' }
  studio.patch({ op: 'setServerLogic', logic: { rules: [{
    signalName: 'WideInput',
    actions: [
      { kind: 'setCustomVariable', entityType: 'Level', name: 'Score', value: { fromSignalParam: 0 } },
      { kind: 'sendClientScriptSignal', target: 'AllPlayers', signalName: 'WideReply', params: [{ fromSignalParam: 0 }, { fromSignalParam: 1 }] },
    ],
  }] } })
  addRootScript(studio, 'wide', `
function OnStart()
  script:RegisterServerSignalHandler('WideStart', function(_, params)
    assert(params[1] == math.maxinteger and params[2] == '9223372036854775807')
    local signal = game.ServerSignal('WideInput')
    signal:AddInt(params[1])
    signal:AddIntList({math.mininteger, params[1], 7})
    signal:SendSignal()
  end)
  script:RegisterServerSignalHandler('WideReply', function(_, params)
    local score = game.GetGlobalCustomVariableValue(Enum.CustomVariableEntityType.Level, 'Score')
    assert(score == 7)
    assert(params[1] == math.maxinteger)
    assert(params[2][1] == math.mininteger and params[2][2] == math.maxinteger and params[2][3] == 7)
    print('wide round trip', params[1])
  end)
end
`)
  studio.playStart()
  studio.playServerSet('Level', 'Score', 7)
  assert.throws(() => studio.playServerSend('InvalidWide', [{ $int64: '9223372036854775808' }]), /outside the signed 64-bit range/)
  const started = studio.playServerSend('WideStart', [max, '9223372036854775807'])
  assert.deepEqual(started.server.inbound[0].params, [
    { type: 'Int', value: max }, { type: 'IntList', value: [min, max, 7] },
  ])
  assert.equal(studio.playServerGet('Level', 'Score').value, 7)
  assert.ok(started.serverLogs.some(row => row.text.includes('out of range 9223372036854775807')))

  const saved = studio.playSaveCase({ asserts: [
    { kind: 'log', contains: 'wide round trip\t9223372036854775807' },
    { kind: 'signal', direction: 'outbound', name: 'WideReply', values: [max, [min, max, 7]] },
    { kind: 'lua', source: 'assert(query.signals("inbound")[1].values[1] == math.maxinteger)' },
  ] })
  assert.deepEqual(saved.events.map(event => event.kind), ['serverSet', 'serverSend'])
  const result = studio.playRunCase(JSON.parse(JSON.stringify(saved)))
  assert.equal(result.passed, true, JSON.stringify(result.results))
})

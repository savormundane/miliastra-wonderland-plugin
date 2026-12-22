import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createServer, normalizeServerLogic, ENTITY_TYPES, PLAYER_SLOTS } from '../index.js'

test('Lua entity aliases remain relative with up to 16 simulator seats', () => {
  const server = createServer()
  assert.deepEqual(ENTITY_TYPES, ['Level', 'PlayerSelf', 'AvatarSelf'])
  assert.equal(PLAYER_SLOTS.length, 16)
  assert.throws(() => createServer({ playerCount: 17 }), /playerCount/)
  assert.throws(() => server.setViewPlayerIndex(16), /playerIndex/)
  assert.throws(() => server.getVar('Player17', 'Hp'), /unknown CustomVariableEntityType/)
  assert.throws(() => server.sendToClient('BadTarget', [], { target: 'Player01' }), /unsupported client signal target/)
  assert.throws(() => server.sendToClient('BadTarget', [], { target: 'AvatarSelf' }), /PlayerSelf, AllPlayers, or Player1-16/)
  assert.throws(() => createServer({
    logic: { rules: [{ signalName: 'Bad', actions: [{ kind: 'setCustomVariable', entityType: 'AvatarSelf', name: 'Hp', value: 1 }] }] },
  }), /must be Level, PlayerSelf, or Player1-16/)
  assert.throws(() => server.getVar('Enemy', 'Hp'), /unknown CustomVariableEntityType/)
  server.setVar('PlayerSelf', 'Gold', 3)
  assert.equal(server.getVar('Player1', 'Gold'), 3)
  assert.equal(server.getVar('PlayerSelf', 'Gold'), 3)
})

test('missing variables return undefined and log only on the server', () => {
  const server = createServer()
  const runtimeLogs = []
  server.attachRuntime({
    log(level, text) { runtimeLogs.push(`${level}:${text}`) },
  })
  assert.equal(server.getVar('Level', 'Missing'), undefined)
  const snap = server.snapshot()
  assert.match(snap.logs.map((row) => row.text).join('\n'), /returning nil \(simulator policy\)/)
  assert.equal(snap.logs.every((row) => row.source === 'server'), true)
  assert.deepEqual(runtimeLogs, [])
})

test('dynamic variables and delayed broadcasts snapshot values independently for each player', () => {
  const s = createServer({ playerCount: 2, onlineLatencyMs: 100 })
  const input = [1, 2]
  const received = []
  for (const playerIndex of [1, 2]) s.attachRuntime({ sendClientSignal(_, values) {
    received.push(values[0].slice())
    values[0][0] = 99
  } }, { playerIndex })
  s.setVar('Level', 'Items', input)
  s.sendToClient('List', [{ type: 'IntList', value: input }], { target: 'AllPlayers' })
  input[0] = 4
  s.getVar('Level', 'Items')[1] = 7
  assert.deepEqual(s.getVar('Level', 'Items'), [1, 2])
  assert.deepEqual(received, [])
  s.flush(0.05)
  assert.deepEqual(received, [])
  s.flush(0.1)
  assert.deepEqual(received, [[1, 2], [1, 2]])
  assert.deepEqual(s.outbound()[0].values, [[1, 2]])
})

test('runtime sends from a reply wait for another flush and reset discards queued requests', () => {
  const server = createServer({ logic: { rules: [{ entityType: 'PlayerSelf', signalName: 'Request', actions: [
    { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'Reply', params: [{ fromSignalParam: 0 }] },
  ] }] } })
  const received = []
  const rt = { sendClientSignal(_, [value]) {
    received.push(value)
    if (value < 3) rt.serverBridge.receiveFromClient('Request', [value + 1])
  } }
  server.attachRuntime(rt)
  rt.serverBridge.receiveFromClient('Request', [1])
  assert.deepEqual(received, [])
  server.flush()
  assert.deepEqual(received, [1])
  server.flush()
  assert.deepEqual(received, [1, 2])
  server.reset()
  server.flush()
  assert.deepEqual(received, [1, 2])
})

test('100 ms replies arrive three 30 Hz frames later without drops or double batches', () => {
  const server = createServer({ onlineLatencyMs: 100 })
  const received = []
  server.attachRuntime({ sendClientSignal(_, [frame]) { received.push(frame) } })
  let time = 0
  for (let frame = 1; frame <= 30; frame++) {
    time += 1 / 30
    server.setClock(time)
    server.sendToClient('Frame', [{ type: 'Int', value: frame }])
    server.flush(time - 1e-7)
    assert.deepEqual(received, [])
    server.flush(time)
    assert.deepEqual(received.splice(0), frame > 3 ? [frame - 3] : [])
  }
})

test('same-value set still notifies handlers', () => {
  const server = createServer()
  const seen = []
  server.attachRuntime({
    notifyVarHandlers(entityType, name) { seen.push(`${entityType}.${name}`) },
  })
  server.setVar('Level', 'Score', 3)
  server.setVar('Level', 'Score', 3)
  assert.deepEqual(seen, ['Level.Score', 'Level.Score'])
  server.setVar('Level', 'Score', 4, { notify: false })
  assert.deepEqual(seen, ['Level.Score', 'Level.Score'])
})

test('integer range keeps the previous legal value', () => {
  const server = createServer()
  server.setVar('Level', 'Count', 7)
  assert.equal(server.setVar('Level', 'Count', -2147483648), -2147483648)
  assert.equal(server.getVar('Level', 'Count'), -2147483648)
  assert.equal(server.setVar('Level', 'Count', -2147483649), -2147483648)
  assert.equal(server.setVar('Level', 'Count', 2147483647), 2147483647)
})

test('duplicate define on the same entity fails', () => {
  const server = createServer()
  server.defineVar('AvatarSelf', 'Hp', { type: 'Int', defaultValue: 100 })
  assert.throws(() => server.defineVar('AvatarSelf', 'Hp', { type: 'Int' }), /already exists/)
})

test('server preserves typed input order, notifies in action order and immediately delivers the solo reply', () => {
  const received = []
  const changed = []
  const server = createServer({
    logic: {
      rules: [{
        id: 'earn-gold',
        entityType: 'PlayerSelf',
        signalName: 'EarnGold',
        actions: [
          { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: { fromSignalParam: 0 } },
          { kind: 'setCustomVariable', entityType: 'Level', name: 'LastReward', value: 'gold' },
          {
            kind: 'sendClientScriptSignal',
            target: 'PlayerSelf',
            signalName: 'GoldChanged',
            params: [{ fromSignalParam: 0 }, 'ok'],
          },
        ],
      }],
    },
  })
  server.attachRuntime({
    notifyVarHandlers(entityType, name) { changed.push(`${entityType}.${name}`) },
    sendClientSignal(name, params) { received.push({ name, params }) },
  })

  const entry = server.receiveFromClient('EarnGold', [
    { type: 'Int', value: 9 }, { type: 'String', value: 'slime' }, { type: 'Bool', value: true },
  ])
  assert.equal(entry.name, 'EarnGold')
  assert.deepEqual(entry.values, [9, 'slime', true])
  assert.deepEqual(entry.params.map(p => p.type), ['Int', 'String', 'Bool'])
  assert.equal(server.inbound().length, 1)
  assert.deepEqual(changed, ['PlayerSelf.Gold', 'Level.LastReward'])
  assert.deepEqual(received, [{ name: 'GoldChanged', params: [9, 'ok'] }])
  assert.equal(server.outbound()[0].delivered, true)
  assert.deepEqual(server.outbound()[0].params, [{ type: 'Int', value: 9 }, { type: 'String', value: 'ok' }])
  assert.equal(server.snapshot().logic.rules[0].actions[2].target, 'PlayerSelf')
})

test('explicit action types validate literals at edit time and signal values before dispatching a change', () => {
  const action = { kind: 'setCustomVariable', entityType: 'Level', name: 'Score', variableType: 'Int', value: '5' }
  const logic = { rules: [{ signalName: 'Set', actions: [action] }] }
  assert.throws(() => normalizeServerLogic(logic), /Score.*32-bit/)
  action.value = { fromSignalParam: 0 }
  const server = createServer({ logic })
  const changes = []
  server.attachRuntime({ notifyVarHandlers: (_, name) => changes.push(name) })
  server.receiveFromClient('Set', [3])
  server.receiveFromClient('Set', ['invalid'])
  assert.deepEqual(changes, ['Score'])
  assert.equal(server.getVar('Level', 'Score'), 3)
  assert.ok(server.snapshot().logs.some(row => row.level === 'error' && row.text.includes('Level.Score')))
})

test('Level listeners require explicit player data, including when the owner or send target is omitted', () => {
  const self = { entityType: 'PlayerSelf', name: 'Number' }
  const send = { kind: 'sendClientScriptSignal', signalName: 'Ack', params: [] }
  for (const entityType of ['Level', undefined]) {
    for (const action of [
      { kind: 'setCustomVariable', ...self, value: 2 },
      { kind: 'modifyStruct', ...self, field: 'Index', value: 2 },
      { kind: 'setCustomVariable', entityType: 'Level', name: 'Last', value: { fromVariable: self } },
      { ...send, target: 'AllPlayers', params: [{ fromVariable: self }] },
      { ...send, target: 'PlayerSelf' }, send,
    ]) {
      assert.throws(() => normalizeServerLogic({ rules: [{ entityType, signalName: 'Ask', actions: [action] }] }), /Level signal has no PlayerSelf/)
    }
  }
  const server = createServer({ playerCount: 3, logic: {
    signalSchemas: [{ name: 'Ask', params: [{ name: 'Amount', type: 'Int' }, { name: 'Player', type: 'Int' }] }],
    rules: [{ entityType: 'Level', signalName: 'Ask', actions: [
      { ...send, target: 'AllPlayers', params: [{ fromSignalParam: 'Player' }, { fromSignalParam: 'Amount' }] },
    ] }],
  } })
  // View 1, client 2 and the explicit player value 3 must remain independent.
  assert.throws(() => server.getVar('PlayerSelf', 'Number', { playerIndex: 0 }), /Level has no PlayerSelf/)
  assert.throws(() => server.sendToClient('Ack', [], { playerIndex: 0 }), /Level has no PlayerSelf/)
  server.receiveFromClient('Ask', [5], { playerIndex: 2 })
  assert.equal(server.outbound().length, 0)
  server.receiveFromClient('Ask', [5, 3], { playerIndex: 2 })
  assert.equal(server.snapshot().inbound[0].playerIndex, 2)
  assert.equal(server.snapshot().inbound[0].from, 'Player2')
  assert.deepEqual(server.outbound().map(row => row.values), [[3, 5]])
})

test('multiplayer PlayerSelf belongs to the listener even when a different player sends the signal', () => {
  const received = { 1: [], 2: [] }
  const changed = { 1: [], 2: [] }
  const server = createServer({
    playerCount: 2,
    logic: {
      rules: [1, 2].map(i => ({
        entityType: `Player${i}`,
        signalName: `Earn${i}`,
        actions: [
          { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: { fromSignalParam: 0 } },
          { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'Ack', params: [{ fromSignalParam: 0 }] },
        ],
      })),
    },
  })
  for (const playerIndex of [1, 2]) {
    server.attachRuntime({
      notifyVarHandlers(entityType, name) { changed[playerIndex].push(`${entityType}.${name}`) },
      sendClientSignal(name, params) { received[playerIndex].push({ name, params }) },
    }, { playerIndex })
  }

  server.receiveFromClient('Earn1', [{ type: 'Int', value: 5 }], { playerIndex: 2 })
  server.receiveFromClient('Earn2', [{ type: 'Int', value: 9 }], { playerIndex: 1 })

  assert.equal(server.getVar('Player1', 'Gold'), 5)
  assert.equal(server.getVar('Player2', 'Gold'), 9)
  assert.equal(server.getVar('PlayerSelf', 'Gold', { playerIndex: 2 }), 9)
  assert.deepEqual(changed[1], ['PlayerSelf.Gold'])
  assert.deepEqual(changed[2], ['PlayerSelf.Gold'])
  assert.deepEqual(received[1], [{ name: 'Ack', params: [5] }])
  assert.deepEqual(received[2], [{ name: 'Ack', params: [9] }])

  received[1] = []
  received[2] = []
  server.sendToClient('Ping', ['all'], { target: 'AllPlayers' })
  assert.deepEqual(received[1], [{ name: 'Ping', params: ['all'] }])
  assert.deepEqual(received[2], [{ name: 'Ping', params: ['all'] }])
  received[1] = []
  received[2] = []
  server.sendToClient('Ping', ['p2'], { target: 'Player2' })
  assert.deepEqual(received[1], [])
  assert.deepEqual(received[2], [{ name: 'Ping', params: ['p2'] }])
})

test('unsupported node graph fails instead of pretending to run', () => {
  const server = createServer()
  assert.throws(
    () => server.loadConfig({ nodes: [{ kind: 'create-creature', name: '刷怪' }] }),
    /unsupported server node/,
  )
  server.loadConfig({
    nodes: [{ kind: 'set-custom-variable' }, { kind: 'send-client-script-signal' }],
    vars: [{ entityType: 'Level', name: 'Wave', type: 'Int', defaultValue: 1 }],
  })
  assert.equal(server.getVar('Level', 'Wave'), 1)
})

test('entity creation initializes Level once and participating seats in order, independently of the view', () => {
  const server = createServer({ playerCount: 2, viewPlayerIndex: 2, config: {
    vars: [{ entityType: 'Level', name: 'Phase', value: 'config' }],
    logic: { rules: [
      { id: 'level', event: 'entityCreated', entityType: 'Level', actions: [
        { kind: 'setCustomVariable', entityType: 'Level', name: 'Phase', value: 'ready' },
      ] },
      { id: 'players', event: 'entityCreated', entityType: 'PlayerSelf', actions: [
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 10 },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Items', value: [1, 2] },
      ] },
      { id: 'player2', event: 'entityCreated', entityType: 'Player2', actions: [
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 20 },
      ] },
      { id: 'absent', event: 'entityCreated', entityType: 'Player3', actions: [
        { kind: 'setCustomVariable', entityType: 'Level', name: 'AbsentRan', value: true },
      ] },
      { id: 'signal', entityType: 'Player1', signalName: 'Earn', actions: [
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: { fromSignalParam: 0 } },
      ] },
    ] },
  } })
  assert.equal(server.getVar('Level', 'Phase'), 'config')
  server.initializeEntities()
  assert.equal(server.getVar('Level', 'Phase'), 'ready')
  assert.equal(server.getVar('Player1', 'Gold'), 10)
  assert.equal(server.getVar('Player2', 'Gold'), 20)
  assert.equal(server.getVar('Player3', 'Gold'), undefined)
  assert.equal(server.getVar('Level', 'AbsentRan'), undefined)
  assert.deepEqual(server.snapshot().logs.filter(row => row.text.includes(': set ')).map(row => row.text), [
    'logic level: set Level.Phase',
    'logic players: set PlayerSelf.Gold',
    'logic players: set PlayerSelf.Items',
    'logic players: set PlayerSelf.Gold',
    'logic players: set PlayerSelf.Items',
    'logic player2: set PlayerSelf.Gold',
  ])
  server.getVar('Player1', 'Items').push(3)
  assert.deepEqual(server.getVar('Player2', 'Items'), [1, 2])
  assert.deepEqual(server.inbound(), [])
  assert.deepEqual(server.outbound(), [])

  server.receiveFromClient('Earn', [99], { playerIndex: 1 })
  server.setViewPlayerIndex(1)
  server.initializeEntities()
  assert.equal(server.getVar('Player1', 'Gold'), 99)
  assert.equal(server.getVar('Player2', 'Gold'), 20)
  server.reset()
  server.initializeEntities()
  assert.equal(server.getVar('Player1', 'Gold'), 10)
  assert.deepEqual(server.getVar('Player1', 'Items'), [1, 2])
})

test('creation rule validation rejects signal-only inputs and ambiguous Level PlayerSelf writes', () => {
  const action = { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 0 }
  const rule = { event: 'entityCreated', entityType: 'PlayerSelf', actions: [action] }
  const normalize = fields => normalizeServerLogic({ rules: [{ ...rule, ...fields }] })
  assert.equal(normalize({}).rules[0].event, 'entityCreated')
  assert.throws(() => normalize({ event: 'unknown' }), /event must be signal or entityCreated/)
  assert.throws(() => normalize({ entityType: 'AvatarSelf' }), /entityType must be Level, PlayerSelf, or Player1-16/)
  assert.throws(() => normalize({ entityType: 'Level' }), /Level entityCreated has no PlayerSelf/)
  assert.throws(() => normalize({ actions: [{ ...action, value: { fromSignalParam: 0 } }] }), /only available on signal rules/)
  assert.throws(() => normalize({ actions: [{ kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'Ready', params: [] }] }), /only supports setCustomVariable or modifyStruct/)
  const oldRule = { id: 'old', signalName: 'Earn', actions: [{ ...action, entityType: 'Level' }] }
  assert.deepEqual(normalizeServerLogic({ rules: [oldRule] }).rules, [oldRule])
  assert.deepEqual(normalizeServerLogic({ rules: [{ ...oldRule, event: 'signal' }] }).rules, [oldRule])
  assert.throws(() => normalizeServerLogic({ enabled: 'false', rules: [] }), /serverLogic.enabled must be a boolean/)
  assert.throws(() => normalize({ enabled: 0 }), /rules\[0\].enabled must be a boolean/)
  assert.throws(() => normalize({ enabled: false, actions: [] }), /actions must be a non-empty array/)
  assert.throws(() => normalizeServerLogic({ enabled: false, rules: [{ signalName: '', actions: [action] }] }), /signal name is required/)
})

test('logic and rule enable switches gate initialization and signals without deleting configuration or blocking manual operations', () => {
  const rules = [
    { id: 'init', event: 'entityCreated', entityType: 'PlayerSelf', actions: [
      { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: 10 },
    ] },
    { id: 'disabled-init', enabled: false, event: 'entityCreated', entityType: 'Level', actions: [
      { kind: 'setCustomVariable', entityType: 'Level', name: 'DisabledInit', value: true },
    ] },
    { id: 'earn', entityType: 'PlayerSelf', signalName: 'Earn', actions: [
      { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: { fromSignalParam: 0 } },
      { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'Ack', params: [] },
    ] },
    { id: 'disabled-signal', entityType: 'PlayerSelf', enabled: false, signalName: 'Earn', actions: [
      { kind: 'setCustomVariable', entityType: 'Level', name: 'DisabledSignal', value: true },
      { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'DisabledAck', params: [] },
    ] },
  ]
  for (const enabled of [false, true]) {
    const server = createServer({ logic: { enabled, rules } })
    const received = []
    server.attachRuntime({ sendClientSignal(name) { received.push(name) } })
    server.initializeEntities()
    assert.deepEqual(server.snapshot().vars.Player1, enabled ? { Gold: { type: 'Int', value: 10 } } : {})
    server.receiveFromClient('Earn', [99])
    assert.deepEqual(server.snapshot().vars.Player1, enabled ? { Gold: { type: 'Int', value: 99 } } : {})
    assert.deepEqual(server.snapshot().vars.Level, {})
    assert.deepEqual(received, enabled ? ['Ack'] : [])
    assert.equal(server.inbound().length, 1, 'disabled logic still records incoming signals')
    assert.equal(server.outbound().length, enabled ? 1 : 0)
    const trace = server.snapshot().logs.map(row => row.text)
    assert.ok(trace.includes('Player1 → Server Earn(99)'))
    assert.equal(trace.filter(text => /^logic .*: /.test(text)).length, enabled ? 3 : 0)
    assert.equal(trace.includes('Player1.Gold 10 → 99'), enabled)
    assert.deepEqual(server.getLogic(), { version: 1, enabled, rules })
    server.setVar('PlayerSelf', 'Manual', 7)
    server.sendToClient('ManualAck')
    assert.equal(server.getVar('PlayerSelf', 'Manual'), 7)
    assert.equal(received.at(-1), 'ManualAck')
    server.destroy()
  }
})

test('snapshot is lossless JSON without host references', () => {
  const server = createServer()
  server.setVar('PlayerSelf', 'Gold', 5)
  server.receiveFromClient('Ping', ['ok'])
  const snap = server.snapshot()
  assert.doesNotThrow(() => JSON.parse(JSON.stringify(snap)))
  assert.equal(snap.vars.PlayerSelf.Gold.value, 5)
  assert.equal(snap.inbound[0].name, 'Ping')
})
test('schema references are checked at authoring; matching argument names survive wire reordering', () => {
  const action = { kind: 'setCustomVariable', entityType: 'Level', name: 'Gold', variableType: 'Int', value: { fromSignalParam: 'amount' } }
  const schema = { name: 'Pay', params: [{ name: 'id', type: 'String' }, { name: 'amount', type: 'Int' }] }
  const logic = { signalSchemas: [schema], rules: [{ signalName: 'Pay', actions: [action] }] }
  const server = createServer({ logic })
  server.receiveFromClient('Pay', ['x', 3])
  assert.equal(server.getVar('Level', 'Gold'), 3)
  schema.params.reverse()
  server.setLogic(logic)
  server.receiveFromClient('Pay', [5, 'x'])
  server.receiveFromClient('Pay', [6, { type: 'Bool', value: true }])
  assert.equal(server.getVar('Level', 'Gold'), 5)
  assert.match(server.snapshot().logs.at(-1).text, /Pay.id.*String.*Bool/)
  assert.throws(() => server.sendToClient('Pay', [7]), /expected 2/)
  assert.equal(server.outbound().length, 0)
  const check = input => () => server.setLogic({ ...logic, ...input })
  assert.throws(check({ signalSchemas: [] }), /unknown signal parameter/)
  assert.throws(check({ signalSchemas: [schema, schema] }), /duplicate name/)
  schema.params[0].type = 'Bool'
  assert.throws(check({}), /type mismatch/)
  schema.params[0].type = 'Dict'
  assert.throws(check({}), /unsupported signal type/)
})

test('declared credentials retain their parameter types across signal forwarding', () => {
  const params = [{ name: 'owner', type: 'PlayerCredential' }, { name: 'others', type: 'PlayerCredentialList' }]
  const server = createServer({ logic: { signalSchemas: ['Ask', 'Reply'].map(name => ({ name, params })),
    rules: [{ signalName: 'Ask', actions: [{ kind: 'sendClientScriptSignal', signalName: 'Reply', target: 'AllPlayers',
      params: params.map(p => ({ fromSignalParam: p.name })) }] }] } })
  server.receiveFromClient('Ask', [{ type: 'PlayerCredential', value: 'P001' }, { type: 'PlayerCredentialList', value: ['P002'] }])
  assert.deepEqual(server.outbound()[0].values, ['P001', ['P002']])
  assert.throws(() => server.sendToClient('Reply', [{ type: 'String', value: 'P001' }, []]), /expected PlayerCredential/)
})

test('declared signal lists preserve empty Lua lists and integer precision', () => {
  const params = [{ name: 'ids', type: 'IntList' }, { name: 'states', type: 'IntList' }]
  const logic = { signalSchemas: [{ name: 'Get', params }, { name: 'Return', params }],
    rules: [{ signalName: 'Get', actions: [{ kind: 'sendClientScriptSignal', signalName: 'Return', target: 'AllPlayers',
      params: [{ fromSignalParam: 'ids' }, { fromSignalParam: 1 }] }] }] }
  const server = createServer({ logic })
  server.receiveFromClient('Get', [[9223372036854775807n], { type: 'IntList', value: {} }])
  assert.deepEqual(server.outbound()[0].values, [[9223372036854775807n], []])
  assert.deepEqual(server.sendToClient('Return', [[], [1, 2]]).values, [[], [1, 2]])
  assert.throws(() => server.sendToClient('Return', [Array(1001).fill(0), []]), /1000/)
})

test('one client signal reaches the level, every active player and the matching seat listeners', () => {
  const rules = ['Level', 'PlayerSelf', 'Player2', 'Player4'].map(entityType => ({ entityType, signalName: 'Ping', actions: [
    { kind: 'sendClientScriptSignal', signalName: entityType, target: entityType === 'Level' ? 'AllPlayers' : 'PlayerSelf', params: [{ fromSignalParam: 'Seq' }] },
  ] }))
  const server = createServer({ logic: { playerCount: 3, signalSchemas: ['Ping', 'Other'].map(name => ({ name, params: [{ name: 'Seq', type: 'Int' }] })),
    rules: [...rules, { ...rules[0], enabled: false }, { ...rules[1], signalName: 'Other' }] } })
  const entry = server.receiveFromClient('Ping', [57], { playerIndex: 3 })
  assert.equal(entry.playerIndex, 3)
  assert.equal(server.snapshot().inbound.length, 1)
  assert.deepEqual(server.outbound().map(row => [row.name, ...row.players, ...row.values]), [
    ['Level', 1, 2, 3, 57], ['PlayerSelf', 1, 57], ['PlayerSelf', 2, 57], ['PlayerSelf', 3, 57], ['Player2', 2, 57],
  ])
  for (const playerCount of [0, 17, 1.5, '2']) assert.throws(() => server.setLogic({ playerCount }), /playerCount/)
  assert.throws(() => server.setLogic({ rules: [{ ...rules[0], entityType: 'Player17' }] }), /Player17/)
})

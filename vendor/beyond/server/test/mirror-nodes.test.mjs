import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createServer, mirrorEntryName, mirrorVariableSpec, normalizeServerLogic } from '../index.js'

function variables() {
  return {
    version: 1,
    structs: [{ name: 'Message', fields: [{ name: 'Text', type: 'String', default: '' }] }],
    saveStructs: [{ name: 'Wallet', fields: [{ name: 'Gold', type: 'Int', default: 0 }] }],
    defs: [
      { entityType: 'PlayerSelf', name: 'MirrorCount', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'MirrorKey', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'MirrorGold', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'MirrorSuccess', type: 'Bool', default: false },
      { entityType: 'PlayerSelf', name: 'Credentials', type: 'PlayerCredentialList', default: [] },
      { entityType: 'PlayerSelf', name: 'SelfHit', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'Seat3Hit', type: 'Int', default: 0 },
      { entityType: 'Level', name: 'LevelHit', type: 'Int', default: 0 },
      { entityType: 'Level', name: 'LevelCount', type: 'Int', default: 0 },
      { entityType: 'Level', name: 'SentConfig', type: 'Int', default: 0 },
      { entityType: 'Level', name: 'SentSuccess', type: 'Bool', default: false },
      { entityType: 'Level', name: 'NotifCount', type: 'Int', default: 0 },
      { entityType: 'Level', name: 'NotifText', type: 'String', default: '' },
      { entityType: 'Level', name: 'NotifSenders', type: 'PlayerCredentialList', default: [] },
      { entityType: 'Level', name: 'NotifConfig', type: 'Int', default: 0 },
    ],
    saveTemplates: [{
      index: 1,
      name: 'Save',
      entries: [{ index: 1, struct: 'Wallet', maxRows: 3 }],
    }],
    activeTemplateIndex: 1,
    saveSlot: 1,
  }
}

function center() {
  return {
    players: [
      { credential: 'A', nickname: '甲', seat: 1 },
      { credential: 'B', nickname: '乙', seat: 2 },
      { credential: 'C', nickname: '丙', seat: 3 },
    ],
    entries: [{ index: 2, struct: 'Wallet', maxRows: 3 }],
    mirrors: [{ credential: 'A', key: 7, rows: { 2: [{ Gold: 5 }] } }],
    notificationTemplates: [
      { id: 1, name: 'Mail', struct: 'Message' },
      { id: 2, name: 'Mail2', struct: 'Message' },
    ],
    notifications: [{ from: 'B', to: 'A', configId: 1, content: { Text: 'hi' } }],
  }
}

function logic(extraRules = [], centerConfig = center()) {
  return {
    playerCount: 1,
    variables: variables(),
    ...(centerConfig === undefined ? {} : { mirrorCenter: centerConfig }),
    rules: extraRules,
  }
}

function requestRule(extra = {}) {
  return {
    id: 'ask',
    event: 'entityCreated',
    entityType: 'PlayerSelf',
    actions: [{
      kind: 'requestMirrors',
      eventName: 'mirrorsReady',
      mode: 'players',
      credentials: ['A'],
      count: 1,
      ...extra,
    }],
  }
}

function mirrorHandler(actions, extra = {}) {
  return {
    id: 'got',
    event: 'mirrorReceived',
    eventName: 'mirrorsReady',
    entityType: 'PlayerSelf',
    actions,
    ...extra,
  }
}

test('random self lookup reads the trial fixture, independent of the per-game mirror variable', () => {
  const server = createServer({ logic: logic([requestRule({ mode: 'random' })]) })
  server.initializeEntities()
  assert.equal(server.getVar('Player1', '2_mirror_1'), undefined)
  assert.deepEqual(server.snapshot().centerResults[0].credentials, ['A'])
  server.setVar('Player1', '2_mirror_1', { 主键: 9, 数据内容: [{ Gold: 42 }] })
  server.setVar('Player1', '2_mirror_1', { 主键: 10 })
  assert.deepEqual(server.getVar('Player1', '2_mirror_1'), { 主键: 10, 数据内容: [] })
  server.reset()
  server.initializeEntities()
  assert.equal(server.getVar('Player1', '2_mirror_1'), undefined)
  assert.equal(server.snapshot().centerResults[0].mirrors.A.key, 7)
})

test('mirror callbacks cap matching records at 20 across all three modes and include eligible self', () => {
  const pool = center()
  for (let i = 1; i <= 24; i++) {
    const credential = `other${i}`
    pool.players.push({ credential })
    pool.mirrors.push({ credential, key: 7, rows: {} })
  }
  for (const query of [{ mode: 'random', count: 25 }, { mode: 'range', min: 7, max: 7, count: 25 },
    { mode: 'players', credentials: ['B', ...pool.mirrors.map(m => m.credential)] }]) {
    const server = createServer({ logic: logic([requestRule(query)], pool) })
    server.initializeEntities()
    const [result] = server.snapshot().centerResults
    assert.equal(result.count, 20)
    assert.deepEqual(Object.keys(result.mirrors), result.credentials)
    assert.equal(new Set(result.credentials).size, 20)
    if (query.mode === 'players') assert.equal(result.mirrors.A.key, 7)
  }
})

test('a mirror center is normalized only when configured and never adds snapshot fields to old saves', () => {
  const plain = normalizeServerLogic({ variables: variables() })
  assert.equal(plain.mirrorCenter, undefined)

  const withCenter = normalizeServerLogic(logic([requestRule()]))
  assert.ok(withCenter.mirrorCenter)
  assert.equal(withCenter.mirrorCenter.players[0].credential, 'A')

  const plainServer = createServer({ logic: { variables: variables() } })
  plainServer.initializeEntities()
  assert.equal(Object.prototype.hasOwnProperty.call(plainServer.snapshot(), 'mirrorCenter'), false)
  assert.equal(Object.prototype.hasOwnProperty.call(plainServer.snapshot(), 'centerResults'), false)

  const server = createServer({ logic: logic([requestRule()]) })
  assert.ok(server.getLogic().mirrorCenter)
  assert.deepEqual(server.snapshot().centerResults, [])
})

test('mirror member pins preserve integral-valued floats and reject wrong entry, field or destination', () => {
  const value = { fromResult: 'mirrors', index: 0, entry: 2, row: 0, field: 'Ratio' }
  const write = { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'RatioCopy', value }
  const config = logic([requestRule(), mirrorHandler([write])])
  config.variables.saveStructs[0].fields.push({ name: 'Ratio', type: 'Float', default: 0 })
  config.mirrorCenter.mirrors[0].rows[2][0].Ratio = 2
  const server = createServer({ logic: config })
  server.initializeEntities()
  const copy = server.listVars('Player1').find(v => v.name === 'RatioCopy')
  assert.equal(copy.type, 'Float')
  assert.equal(copy.value, 2)
  write.name = 'MirrorGold'
  assert.throws(() => normalizeServerLogic(config), /type mismatch/)
  value.field = 'Missing'
  assert.throws(() => normalizeServerLogic(config), /no field/)
  value.entry = 9
  assert.throws(() => normalizeServerLogic(config), /entry 9/)
})

test('entityCreated requests mirrors, delivers mirrorReceived after initialization, and reads every result shape', () => {
  const server = createServer({
    logic: logic([
      requestRule(),
      mirrorHandler([
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorCount', value: { fromResult: 'count' } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorKey', value: { fromResult: 'mirrors', index: 0, field: 'key' } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorGold', value: { fromResult: 'mirrors', index: 0, entry: 2, row: 0, field: 'Gold' } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Credentials', value: { fromResult: 'credentials' } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorSuccess', value: { fromResult: 'success' } },
      ]),
    ]),
  })
  server.initializeEntities()

  assert.equal(server.getVar('PlayerSelf', 'MirrorCount'), 1)
  assert.equal(server.getVar('PlayerSelf', 'MirrorKey'), 7)
  assert.equal(server.getVar('PlayerSelf', 'MirrorGold'), 5)
  assert.deepEqual(server.getVar('PlayerSelf', 'Credentials'), ['A'])
  assert.equal(server.getVar('PlayerSelf', 'MirrorSuccess'), true)

  const results = server.snapshot().centerResults
  assert.equal(results.length, 1)
  assert.equal(results[0].event, 'mirrorReceived')
  assert.equal(results[0].eventName, 'mirrorsReady')
  assert.equal(results[0].entityType, 'Player1')
  assert.equal(results[0].success, true)
  assert.equal(results[0].count, 1)
  assert.deepEqual(results[0].credentials, ['A'])
  assert.equal(results[0].mirrors.A.key, 7)
  assert.equal(results[0].mirrors.A.rows['2'][0].Gold, 5)
})

test('a whole query record populates the generated variable by entry number, including custom names', () => {
  const pool = center()
  pool.entries.unshift({ index: 5, name: '额外奖励', struct: 'Wallet', maxRows: 1 })
  pool.mirrors[0].rows[5] = [{ Gold: 100 }]
  const server = createServer({ logic: logic([requestRule(), mirrorHandler([
    { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: '2_mirror_1', value: { fromResult: 'mirrors', index: 0 } },
  ])], pool) })
  server.initializeEntities()
  const value = server.getVar('Player1', '2_mirror_1')
  assert.equal(value.主键, 7)
  assert.equal(value.数据内容[0].Gold, 5)
  assert.equal(value.额外奖励[0].Gold, 100)
  assert.equal(server.snapshot().centerResults[0].mirrors.A.rows[5][0].Gold, 100)
})

test('normalized logic is stable across repeated normalization and keeps implicit signal events', () => {
  const raw = logic([
    {
      signalName: 'Ask',
      actions: [{ kind: 'requestMirrors', eventName: 'asked', mode: 'players', credentials: ['A'], count: 1 }],
    },
    {
      event: 'mirrorReceived',
      eventName: 'asked',
      entityType: 'Level',
      actions: [
        { kind: 'setCustomVariable', entityType: 'Level', name: 'LevelCount', value: { fromResult: 'count' } },
        { kind: 'setCustomVariable', entityType: 'Level', name: 'LevelHit', value: { fromResult: 'mirrors', index: 0, field: 'key' } },
      ],
    },
  ])
  const once = normalizeServerLogic(raw)
  assert.equal(once.rules[0].event, undefined, 'an omitted event keeps the legacy implicit signal shape')
  assert.deepEqual(once.rules[1].actions[0].value, { fromResult: 'count' })
  assert.deepEqual(once.rules[1].actions[1].value, { fromResult: 'mirrors', index: 0, field: 'key' })

  const twice = normalizeServerLogic(once)
  assert.deepEqual(twice, once, 'normalized output can be normalized again unchanged')

  const server = createServer({ logic: twice })
  server.initializeEntities()
  server.receiveFromClient('Ask', [])
  assert.equal(server.getVar('Level', 'LevelCount'), 1)
  assert.equal(server.getVar('Level', 'LevelHit'), 7)
})

test('notification actions deliver notificationSent and notificationsReceived with config and content results', () => {
  const server = createServer({
    logic: logic([
      {
        id: 'notify',
        signalName: 'Notify',
        entityType: 'Level',
        actions: [{
          kind: 'sendNotification',
          eventName: 'sent',
          from: 'A',
          to: 'A',
          configId: 2,
          content: { Text: 'hello' },
        }],
      },
      {
        id: 'sent',
        event: 'notificationSent',
        eventName: 'sent',
        entityType: 'Level',
        actions: [
          { kind: 'setCustomVariable', entityType: 'Level', name: 'SentConfig', value: { fromResult: 'configId' } },
          { kind: 'setCustomVariable', entityType: 'Level', name: 'SentSuccess', value: { fromResult: 'success' } },
        ],
      },
      {
        id: 'inbox',
        signalName: 'Check',
        entityType: 'Level',
        actions: [{
          kind: 'requestNotifications',
          eventName: 'inboxReady',
          to: 'A',
          configId: 2,
        }],
      },
      {
        id: 'inbox-result',
        event: 'notificationsReceived',
        eventName: 'inboxReady',
        entityType: 'Level',
        actions: [
          { kind: 'setCustomVariable', entityType: 'Level', name: 'NotifCount', value: { fromResult: 'count' } },
          { kind: 'setCustomVariable', entityType: 'Level', name: 'NotifText', value: { fromResult: 'contents', index: 0, field: 'Text' } },
          { kind: 'setCustomVariable', entityType: 'Level', name: 'NotifSenders', value: { fromResult: 'senders' } },
          { kind: 'setCustomVariable', entityType: 'Level', name: 'NotifConfig', value: { fromResult: 'configId' } },
        ],
      },
    ]),
  })
  server.initializeEntities()

  server.receiveFromClient('Notify', [])
  assert.equal(server.getVar('Level', 'SentConfig'), 2)
  assert.equal(server.getVar('Level', 'SentSuccess'), true)
  assert.equal(server.snapshot().centerResults[0].event, 'notificationSent')
  assert.equal(server.snapshot().centerResults[0].eventName, 'sent')

  server.receiveFromClient('Check', [])
  assert.equal(server.getVar('Level', 'NotifCount'), 1)
  assert.equal(server.getVar('Level', 'NotifText'), 'hello')
  assert.deepEqual(server.getVar('Level', 'NotifSenders'), ['A'])
  assert.equal(server.getVar('Level', 'NotifConfig'), 2)
  assert.equal(server.snapshot().centerResults[1].event, 'notificationsReceived')
  assert.equal(server.snapshot().centerResults[1].eventName, 'inboxReady')
})

test('unbound trial seats can query themselves without adding players to the project or using offline identities', () => {
  const actions = ['credential', 'nickname'].map(field => ({ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: field,
    value: { fromPlayer: { entityType: 'PlayerSelf', field } } }))
  const config = { playerCount: 2, rules: [{ event: 'entityCreated', entityType: 'PlayerSelf', actions }] }
  const trial = createServer({ logic: config })
  trial.initializeEntities()
  const first = trial.getVar('Player1', 'credential')
  assert.ok(first)
  assert.notEqual(first, trial.getVar('Player2', 'credential'))
  assert.equal(trial.getVar('Player2', 'nickname'), 'Player2')
  assert.equal(trial.snapshot().mirrorCenter, undefined)
  const players = [{ credential: first, nickname: 'offline' }]
  const bound = createServer({ logic: { ...config, mirrorCenter: { players } } })
  bound.initializeEntities()
  assert.notEqual(bound.getVar('Player1', 'credential'), first)
  assert.deepEqual(bound.snapshot().logic.mirrorCenter.players, players)
  assert.equal(players.length, 1)
})

test('player queries use the initiating seat, nickname and mirror requests accept credential pins, trial friends are empty', () => {
  const write = (name, value) => ({ kind: 'setCustomVariable', entityType: 'PlayerSelf', name, value })
  const player = field => ({ fromPlayer: { entityType: 'PlayerSelf', field } })
  const config = logic([
    { event: 'entityCreated', entityType: 'PlayerSelf', actions: [
      write('Owner', player('credential')),
      { kind: 'requestPlayerNicknames', eventName: 'names', credentials: { fromVariable: { entityType: 'PlayerSelf', name: 'Credentials' } } },
      { kind: 'requestFriendCredentials', eventName: 'friends', to: 'PlayerSelf' },
    ] },
    { event: 'playerNicknamesReceived', entityType: 'PlayerSelf', eventName: 'names', actions: [
      write('Names', { fromResult: 'nicknames' }),
      { ...write('Names', '本人'), key: player('credential') },
      write('Label', { fromVariable: { entityType: 'PlayerSelf', name: 'Names', key: { fromVariable: { entityType: 'PlayerSelf', name: 'Owner' } } } }),
    ] },
    { event: 'friendCredentialsReceived', entityType: 'PlayerSelf', eventName: 'friends', actions: [
      { kind: 'requestMirrors', eventName: 'empty', mode: 'players', credentials: { fromResult: 'credentials' } },
    ] },
  ])
  config.playerCount = 2
  config.variables.defs.find(d => d.name === 'Credentials').default = ['A', 'Z', 'A']
  config.variables.defs.push(...[{ name: 'Owner', type: 'PlayerCredential' }, { name: 'Label', type: 'String' },
    { name: 'Names', type: 'Dict', keyType: 'PlayerCredential', valueType: 'String' }].map(d => ({ ...d, entityType: 'PlayerSelf' })))
  const server = createServer({ logic: normalizeServerLogic(config) })
  server.initializeEntities()
  assert.equal(server.getVar('Player1', 'Owner'), 'A')
  assert.equal(server.getVar('Player2', 'Owner'), 'B')
  assert.deepEqual(server.getVar('Player2', 'Names'), { A: '甲', Z: '', B: '本人' })
  assert.equal(server.getVar('Player2', 'Label'), '本人')
  const friends = server.snapshot().centerResults.filter(r => r.eventName === 'friends')
  assert.deepEqual(friends.map(r => [r.success, r.credentials]), [[true, []], [true, []]])
  assert.deepEqual(server.snapshot().centerResults.filter(r => r.eventName === 'empty').map(r => r.count), [0, 0])
  config.rules[0].actions[0].name = 'Label'
  assert.throws(() => normalizeServerLogic(config), /type mismatch/)
})

test('inbox consumption needs a live recipient and the first matching listener; send and claim use separate identities', () => {
  const claim = (eventName, to) => ({ kind: 'requestNotifications', eventName, to, configId: 1 })
  const listen = (name, field = 'count') => ({ event: 'notificationsReceived', entityType: 'Level', struct: 'Message', eventName: 'mail',
    actions: [{ kind: 'setCustomVariable', entityType: 'Level', name, value: { fromResult: field } }] })
  const first = listen('NotifCount')
  delete first.eventName
  first.actions.push(...listen('Recipient', 'recipient').actions)
  first.actions.push(...listen('RequestName', 'eventName').actions)
  const config = logic([
    { signalName: 'Send', entityType: 'PlayerSelf', actions: [{ kind: 'sendNotification', from: 'PlayerSelf',
      to: { fromPlayer: { entityType: 'PlayerSelf', field: 'credential' } }, eventName: 'sent', configId: 1, contentSource: { makeStruct: { Text: { fromSignalParam: 0 } } } }] },
    { signalName: 'Skip', entityType: 'Player1', actions: [claim('unhandled', 'A')] },
    { signalName: 'Skip', entityType: 'Level', actions: [claim('mail', 'B')] },
    { signalName: 'Read', entityType: 'Level', actions: [claim('mail', 'A')] }, first, listen('LevelCount'),
  ])
  config.variables.defs.push({ name: 'Recipient', type: 'Entity', entityType: 'Level' })
  config.mirrorCenter.notifications.push({ from: 'A', to: 'B', configId: 1, content: { Text: 'offline' } })
  const server = createServer({ logic: config })
  server.initializeEntities()
  server.receiveFromClient('Send', ['new'])
  assert.equal(server.snapshot().mirrorCenter.notifications.at(-1).content.Text, 'new')
  server.receiveFromClient('Skip')
  assert.equal(server.snapshot().mirrorCenter.notifications.length, 3)
  assert.equal(server.getVar('Level', 'Recipient'), 0)
  server.receiveFromClient('Read')
  assert.equal(server.getVar('Level', 'Recipient'), 1)
  assert.equal(server.getVar('Level', 'RequestName'), 'mail')
  assert.equal(server.getVar('Level', 'NotifCount'), 2)
  assert.equal(server.getVar('Level', 'LevelCount'), 0)
  assert.deepEqual(server.snapshot().mirrorCenter.notifications.map(n => n.to), ['B'])
  first.actions.push({ kind: 'setCustomVariable', entityType: 'Level', name: 'NotifCount', value: { fromResult: 'contents', index: 0, field: 'Text' } })
  assert.throws(() => normalizeServerLogic(config), /type mismatch/)
})

test('callbacks only reach the initiating entity and match PlayerSelf, Level and PlayerN handlers', () => {
  function listen(eventName, entityType, name) {
    const target = entityType === 'Level' ? 'Level' : 'PlayerSelf'
    return mirrorHandler([{ kind: 'setCustomVariable', entityType: target, name, value: 1 }],
      { id: `${eventName}-${entityType}`, eventName, entityType })
  }
  const rules = [
    { signalName: 'Ask', entityType: 'Player3', actions: [
      { kind: 'requestMirrors', eventName: 'seatThree', mode: 'players', credentials: ['C'], count: 1 },
    ] },
    { ...requestRule({ eventName: 'levelMirrors' }), entityType: 'Level' },
    listen('levelMirrors', 'Level', 'LevelHit'),
    listen('levelMirrors', 'PlayerSelf', 'SelfHit'),
    listen('seatThree', 'Level', 'LevelCount'),
    listen('seatThree', 'Player1', 'SelfHit'),
    listen('seatThree', 'PlayerSelf', 'SelfHit'),
    listen('seatThree', 'Player3', 'Seat3Hit'),
  ]
  const server = createServer({ logic: { ...logic(rules), playerCount: 3 } })
  server.initializeEntities()
  assert.equal(server.getVar('Level', 'LevelHit'), 1, 'Level request is answered on Level')
  for (const seat of ['Player1', 'Player2', 'Player3']) {
    assert.equal(server.getVar(seat, 'SelfHit'), 0, `${seat} must not receive a Level callback`)
  }

  server.receiveFromClient('Ask', [], { playerIndex: 3 })
  assert.equal(server.getVar('Player3', 'SelfHit'), 1, 'PlayerSelf handler runs relative to the initiating seat')
  assert.equal(server.getVar('Player1', 'SelfHit'), 0, 'other seats do not receive the callback')
  assert.equal(server.getVar('Player2', 'SelfHit'), 0)
  assert.equal(server.getVar('Level', 'LevelCount'), 0, 'Player3 callback does not run Level handlers')
  assert.equal(server.getVar('Player3', 'Seat3Hit'), 1, 'Player3 handler runs only for the initiating seat')
  assert.equal(server.getVar('Player1', 'Seat3Hit'), 0)
})

test('center actions validate eventName, result references and require a configured center', () => {
  const callbackAction = name => ({ kind: 'setCustomVariable', entityType: 'PlayerSelf', name, value: { fromResult: 'count' } })

  // Request rules name each callback on the action; they do not keep a rule-level eventName.
  const normalized = normalizeServerLogic(logic([{
    signalName: 'Ask',
    actions: [{ kind: 'requestMirrors', eventName: 'asked', mode: 'players', credentials: ['A'], count: 1 }],
  }]))
  assert.equal(normalized.rules[0].eventName, undefined)
  assert.equal(normalized.rules[0].actions[0].eventName, 'asked')

  assert.throws(() => normalizeServerLogic(logic([{
    signalName: 'Ask',
    actions: [{ kind: 'requestMirrors', mode: 'players', credentials: ['A'], count: 1 }],
  }])), /eventName/)

  assert.throws(() => normalizeServerLogic(logic([{
    signalName: 'Ask',
    entityType: 'Player1',
    eventName: 'asked',
    actions: [callbackAction('MirrorCount')],
  }])), /callback rules/)

  assert.throws(() => normalizeServerLogic(logic([{
    event: 'mirrorReceived',
    entityType: 'PlayerSelf',
    actions: [callbackAction('MirrorCount')],
  }])), /eventName/)

  for (const [value, error] of [
    [{ fromResult: 'mirrors', field: 'key' }, /field requires/],
    [{ fromResult: 'bogus' }, /must be one of/],
    [{ fromResult: 'count', index: 0 }, /index is only supported/],
  ]) {
    const rule = mirrorHandler([{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorKey', value }])
    assert.throws(() => normalizeServerLogic(logic([rule])), error, JSON.stringify(value))
  }

  assert.throws(() => normalizeServerLogic({
    variables: variables(),
    rules: [{ signalName: 'Ask', actions: [{ kind: 'requestMirrors', eventName: 'asked', mode: 'players', credentials: ['A'] }] }],
  }), /镜像存档中心/)

  // Level listeners have no sending player: notifications must use an explicit credential seat.
  assert.throws(() => normalizeServerLogic(logic([{
    signalName: 'Notify',
    entityType: 'Level',
    actions: [{
      kind: 'sendNotification',
      eventName: 'sent',
      from: 'PlayerSelf',
      to: 'A',
      configId: 2,
      content: { Text: 'hello' },
    }],
  }])), /Level signal has no PlayerSelf/)
  assert.throws(() => normalizeServerLogic(logic([{
    signalName: 'Check',
    entityType: 'Level',
    actions: [{ kind: 'requestNotifications', eventName: 'inboxReady', to: 'PlayerSelf', configId: 2 }],
  }])), /Level signal has no PlayerSelf/)

  assert.doesNotThrow(() => normalizeServerLogic(logic([{
    event: 'entityCreated',
    entityType: 'Level',
    actions: [{
      kind: 'requestMirrors',
      eventName: 'boot',
      mode: 'range',
      count: 1,
      min: 2,
      max: 2,
    }],
  }])))
})

test('one entityCreated rule can address several callbacks through action.eventName', () => {
  const rules = [
    {
      event: 'entityCreated',
      entityType: 'PlayerSelf',
      actions: [
        { kind: 'requestMirrors', eventName: 'first', mode: 'players', credentials: ['A'], count: 1 },
        { kind: 'requestMirrors', eventName: 'second', mode: 'players', credentials: ['A'], count: 1 },
      ],
    },
    {
      event: 'mirrorReceived',
      eventName: 'first',
      entityType: 'PlayerSelf',
      actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorCount', value: 1 }],
    },
    {
      event: 'mirrorReceived',
      eventName: 'second',
      entityType: 'PlayerSelf',
      actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorKey', value: 7 }],
    },
  ]
  const normalized = normalizeServerLogic(logic(rules))
  assert.equal(normalized.rules[0].eventName, undefined)
  assert.equal(normalized.rules[0].actions[0].eventName, 'first')
  assert.equal(normalized.rules[0].actions[1].eventName, 'second')

  const server = createServer({ logic: logic(rules) })
  server.initializeEntities()
  assert.equal(server.getVar('PlayerSelf', 'MirrorCount'), 1)
  assert.equal(server.getVar('PlayerSelf', 'MirrorKey'), 7)
  assert.deepEqual(server.snapshot().centerResults.map(row => row.eventName), ['first', 'second'])
})

test('random mirror requests replay the same per-game sequence', () => {
  const randomCenter = center()
  randomCenter.mirrors = [
    { credential: 'A', key: 7, rows: { 2: [{ Gold: 5 }] } },
    { credential: 'B', key: 8, rows: { 2: [{ Gold: 6 }] } },
    { credential: 'C', key: 9, rows: { 2: [{ Gold: 7 }] } },
  ]
  const randomLogic = logic([{
    event: 'entityCreated',
    entityType: 'PlayerSelf',
    actions: [{ kind: 'requestMirrors', eventName: 'randomMirrors', mode: 'random', count: 2 }],
  }], randomCenter)

  const run = () => {
    const server = createServer({ logic: structuredClone(randomLogic) })
    server.initializeEntities()
    return server.snapshot().centerResults
  }
  const first = run()
  assert.equal(first.length, 1)
  assert.equal(first[0].eventName, 'randomMirrors')
  assert.deepEqual(run(), first, 'a fresh server repeats the same random sequence')

  const server = createServer({ logic: structuredClone(randomLogic) })
  server.initializeEntities()
  const beforeReset = server.snapshot().centerResults
  server.reset()
  server.initializeEntities()
  assert.deepEqual(server.snapshot().centerResults, beforeReset, 'restarting a game restarts the random sequence')
})

test('runtime result misses are logged without throwing, and reset clears callbacks but keeps the pool', () => {
  const server = createServer({
    logic: logic([
      requestRule(),
      mirrorHandler([
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorKey', value: { fromResult: 'mirrors', index: 3, field: 'key' } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'MirrorCount', value: { fromResult: 'count' } },
      ]),
    ]),
  })
  server.initializeEntities()
  assert.equal(server.getVar('PlayerSelf', 'MirrorKey'), 0)
  assert.equal(server.getVar('PlayerSelf', 'MirrorCount'), 1)
  assert.ok(server.snapshot().logs.some(row => row.level === 'error' && /out of range|越界/.test(row.text)))
  assert.equal(server.snapshot().centerResults.length, 1)

  server.reset()
  assert.deepEqual(server.snapshot().centerResults, [])
  assert.ok(server.snapshot().mirrorCenter)
})

test('an enabled mirror template describes the generated 2_mirror_1 player struct', () => {
  const vars = variables()
  assert.equal(mirrorVariableSpec(undefined, vars), undefined, 'no center means no generated variable')
  assert.equal(mirrorVariableSpec(null, vars), undefined)

  const spec = mirrorVariableSpec(center(), vars)
  assert.equal(spec.entityType, 'PlayerSelf')
  assert.equal(spec.name, '2_mirror_1')
  assert.equal(spec.type, 'Struct')
  assert.equal(spec.struct, '镜像存档_1')
  assert.deepEqual(spec.fields, [
    { name: '主键', type: 'Int', default: 0 },
    { name: '数据内容', type: 'StructList', struct: 'Wallet', fields: vars.saveStructs[0].fields, default: [] },
  ])

  const named = center()
  named.entries = [
    { index: 2, struct: 'Wallet', maxRows: 3 },
    { index: 3, struct: 'Wallet', maxRows: 3, name: ' 背包 ' },
    { index: 4, struct: 'Wallet', maxRows: 3 },
  ]
  named.mirrors = [{ credential: 'A', key: 7, rows: {} }]
  assert.deepEqual(mirrorVariableSpec(named, vars).fields.map(field => field.name), ['主键', '数据内容', '背包', '数据内容_2'])

  assert.equal(mirrorEntryName({ index: 2 }), '数据内容')
  assert.equal(mirrorEntryName({ index: 3 }), '数据内容_1')
  assert.equal(mirrorEntryName({ index: 4, name: '自定义' }), '自定义')
  assert.equal(mirrorEntryName({ index: 4, name: '   ' }), '数据内容_2')

  const templated = {
    players: [],
    templates: [
      { id: 3, name: '交易', entries: [{ index: 2, struct: 'Wallet', maxRows: 3 }], mirrors: [] },
      { id: 4, name: '邮件', entries: [{ index: 2, struct: 'Wallet', maxRows: 3 }], mirrors: [] },
    ],
    activeTemplateId: 4,
    notificationTemplates: [],
    notifications: [],
  }
  for (const id of [3, 4]) {
    templated.activeTemplateId = id
    const current = mirrorVariableSpec(templated, vars)
    assert.equal(current.name, '2_mirror_1')
    assert.equal(current.struct, `镜像存档_${id}`)
  }
  templated.activeTemplateId = 0
  assert.equal(mirrorVariableSpec(templated, vars), undefined, 'disabling the template removes the generated variable')
})

test('only the generated player variable can use a mirror save name', () => {
  const config = logic()
  const server = createServer({ logic: config })
  server.initializeEntities()
  const name = '2_mirror_2'
  const entityType = 'Player1'
  const extra = { kind: 'setCustomVariable', entityType, name, value: { 主键: 4 } }
  assert.throws(() => normalizeServerLogic(logic([mirrorHandler([extra])])), /2_mirror_2/)
  assert.throws(() => normalizeServerLogic(logic([mirrorHandler([{
    ...extra, name: 'MirrorKey', value: { fromVariable: { entityType, name, field: '主键' } },
  }])])), /2_mirror_2/)
  assert.throws(() => server.defineVar(entityType, name, { type: 'Int' }), /2_mirror_2/)
  assert.throws(() => server.setVar(entityType, name, extra.value), /2_mirror_2/)
  server.setVar(entityType, '2_mirror_1', { 主键: 7, 数据内容: [{ Gold: 10 }, { Gold: 20 }] })
  assert.deepEqual(Object.keys(server.snapshot().vars.Player1).filter(key => key.startsWith('2_mirror_')), ['2_mirror_1'])
  assert.equal(server.getVar(entityType, '2_mirror_1').数据内容[1].Gold, 20)
  config.variables.defs.push({ entityType: 'PlayerSelf', name, type: 'Int' })
  assert.throws(() => normalizeServerLogic(config), /2_mirror_2/)
})

test('duplicate mirror member names are caught by normalization without breaking the draft spec', () => {
  const duplicate = center()
  duplicate.entries = [
    { index: 2, struct: 'Wallet', maxRows: 3, name: '重复' },
    { index: 3, struct: 'Wallet', maxRows: 3, name: ' 重复 ' },
  ]
  duplicate.mirrors = [{ credential: 'A', key: 7, rows: {} }]

  const draft = mirrorVariableSpec(duplicate, variables())
  assert.deepEqual(draft.fields.map(field => field.name), ['主键', '重复', '重复'], 'draft UI can still render the conflict')
  assert.throws(() => normalizeServerLogic(logic([], duplicate)), /条目名 "重复" 重复/)

  duplicate.entries[1].name = '主键'
  assert.throws(() => normalizeServerLogic(logic([], duplicate)), /条目名 "主键" 重复/)
})

test('a legal 100-entry mirror template is not limited by the ordinary 50-field struct cap', () => {
  const wide = center()
  wide.players = []
  wide.entries = Array.from({ length: 60 }, (_, index) => ({ index: index + 2, struct: 'Wallet', maxRows: 1 }))
  wide.mirrors = []
  wide.notifications = []
  assert.equal(mirrorVariableSpec(wide, variables()).fields.length, 61)

  const server = createServer({
    logic: logic([{
      event: 'entityCreated',
      entityType: 'PlayerSelf',
      actions: [{
        kind: 'setCustomVariable',
        entityType: 'PlayerSelf',
        name: '2_mirror_1',
        value: { 主键: 3 },
      }],
    }], wide),
  })
  server.initializeEntities()
  const value = server.getVar('PlayerSelf', '2_mirror_1')
  assert.equal(value['主键'], 3)
  assert.deepEqual(value['数据内容_59'], [], 'every generated entry member is filled from its default')
  assert.equal(Object.keys(value).length, 61)
})

test('the generated mirror variable is per player, write-before-read, reset on restart, and never exported', () => {
  const seed = center()
  const rules = [
    {
      event: 'entityCreated',
      entityType: 'PlayerSelf',
      actions: [{
        kind: 'setCustomVariable',
        entityType: 'PlayerSelf',
        name: 'MirrorKey',
        value: { fromVariable: { entityType: 'PlayerSelf', name: '2_mirror_1', field: '主键' } },
      }],
    },
    {
      id: 'write-mirror',
      signalName: 'WriteMirror',
      entityType: 'Player1',
      actions: [
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: '2_mirror_1', value: { 主键: 5 } },
        { kind: 'modifyStruct', entityType: 'PlayerSelf', name: '2_mirror_1', field: '主键', value: 9 },
        {
          kind: 'setCustomVariable',
          entityType: 'PlayerSelf',
          name: 'MirrorGold',
          value: { fromVariable: { entityType: 'PlayerSelf', name: '2_mirror_1', field: '主键' } },
        },
      ],
    },
  ]
  const server = createServer({ logic: { ...logic(rules, seed), playerCount: 2 } })

  server.initializeEntities()
  assert.equal(server.getVar('Player1', '2_mirror_1'), undefined, 'reading before the first write returns nil')
  assert.equal(server.getVar('Player1', 'MirrorKey'), 0, 'the failed read keeps the previous value')
  assert.ok(server.snapshot().logs.some(row => row.level === 'error' && /2_mirror_1 不存在/.test(row.text)))

  server.receiveFromClient('WriteMirror', [], { playerIndex: 1 })
  assert.equal(server.getVar('Player1', 'MirrorGold'), 9, 'set and modify both validate against the generated struct')
  assert.equal(server.getVar('Player1', '2_mirror_1')['主键'], 9)
  assert.equal(server.getVar('Player2', '2_mirror_1'), undefined, 'each player has an independent value')
  server.setVar('PlayerSelf', '2_mirror_1', { 主键: 11 }, { playerIndex: 2 })
  assert.equal(server.getVar('Player2', '2_mirror_1')['主键'], 11)
  assert.equal(server.getVar('Player1', '2_mirror_1')['主键'], 9)

  const exported = server.exportSaves()
  assert.deepEqual(Object.keys(exported.Player1.entries), ['1_chip_1'], 'mirror data stays out of the in-level save export')
  assert.equal(JSON.stringify(exported).includes('2_mirror_1'), false)

  server.reset()
  server.initializeEntities()
  assert.equal(server.getVar('Player1', '2_mirror_1'), undefined, 'a restarted level starts with an empty mirror variable')
  assert.deepEqual(seed, center(), 'playing never mutates the preset mirror pool')
})

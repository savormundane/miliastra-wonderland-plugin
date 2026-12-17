import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createStudio } from '../index.js'

function sample() {
  return {
    variables: {
      defs: [
        { entityType: 'Level', name: 'Score', type: 'Int', default: 21 },
        { entityType: 'PlayerSelf', name: 'Score', type: 'Int', default: 3 },
        { entityType: 'Level', name: 'Rates', type: 'Dict', keyType: 'Int', valueType: 'Float', default: { 7: 1 } },
      ],
      saveTemplates: [{ index: 1, name: '进度', entries: [
        { index: 1, struct: 'Wallet', maxRows: 2, fields: [
          { name: 'Gold', type: 'Int', default: 5 },
          { name: 'Items', type: 'IntList', default: [1], maxLength: 2 },
        ] },
      ] }],
      activeTemplateIndex: 1,
    },
    rules: [{ entityType: 'PlayerSelf', signalName: 'Deposit', actions: [{
      kind: 'setCustomVariable', entityType: 'PlayerSelf', name: '1_chip_1', row: 1, field: 'Gold', value: { fromSignalParam: 0 },
    }] }],
  }
}

test('variable declarations survive archive import, initialize before Lua, and write the mounted seat', t => {
  const author = createStudio()
  const spec = sample()
  // A listener cannot learn who sent the signal, so the seat is mounted on the rule.
  spec.rules[0].entityType = 'Player2'
  const logic = author.patch({ op: 'setServerLogic', logic: spec }).serverLogic
  assert.ok(logic.variables.projectId)
  author.patch({ op: 'addScript', controlId: 'n1', controlAsset: 'server-control-template', path: 'wallet', source: `
function OnStart()
  local level = Enum.CustomVariableEntityType.Level
  local me = Enum.CustomVariableEntityType.PlayerSelf
  local rates = game.GetGlobalCustomVariableValue(level, 'Rates')
  assert(math.type(rates[7]) == 'float' and rates[7] == 1 and rates['7'] == nil)
  local rows = game.GetGlobalCustomVariableValue(me, '1_chip_1')
  print('start', game.GetGlobalCustomVariableValue(level, 'Score'), game.GetGlobalCustomVariableValue(me, 'Score'), #rows, rows[1].Gold)
  script:RegisterCustomVariableChangedHandler(me, '1_chip_1', function(entityType, name)
    local current = game.GetGlobalCustomVariableValue(entityType, name)
    print('changed', current[1].Gold, current[2].Gold)
  end)
  script:RegisterServerSignalHandler('Pay', function(_, args)
    local signal = game.ServerSignal('Deposit')
    if type(args[1]) == 'string' then signal:AddString(args[1]) else signal:AddInt(args[1]) end
    signal:SendSignal()
  end)
end` })
  const studio = createStudio()
  t.after(() => studio.playStop())
  studio.importData('archive', author.exportData('save').data)
  assert.deepEqual(studio.get().serverLogic, logic)
  const beforePlay = studio.archiveData()
  const started = studio.playStart({ playerCount: 2, viewPlayerIndex: 2 })
  assert.match(started.logs.map(row => row.text).join('\n'), /start\t21\t3\t2\t5/)
  const payment = studio.playServerSend('Pay', [42])
  assert.ok(payment.logs.some(log => log.text.includes('changed\t42\t5')))
  assert.deepEqual(payment.server.vars.Player2['1_chip_1'].value, [{ Gold: 42, Items: [1] }, { Gold: 5, Items: [1] }])
  assert.equal(payment.server.vars.Player1['1_chip_1'].value[0].Gold, 5)
  const invalid = studio.playServerSend('Pay', ['oops'])
  assert.ok(invalid.serverLogs.some(log => log.level === 'error' && log.text.includes('Gold')))
  assert.equal(invalid.logs.filter(log => log.text.includes('changed')).length, 1)
  assert.throws(() => studio.playServerSet('PlayerSelf', 'Score', '5'), /Score/)
  assert.equal(studio.playServerGet('PlayerSelf', 'Score').value, 3)
  studio.playServerSet('PlayerSelf', 'Score', 10)
  studio.playServerSet('Level', 'Score', 0)
  assert.equal(studio.playSetView(1).server.vars.Level.Score.value, 0)
  assert.equal(studio.playServerGet('PlayerSelf', 'Score').value, 3)
  studio.playStop()
  const restarted = studio.playStart({ playerCount: 2, viewPlayerIndex: 2 })
  assert.match(restarted.logs.map(row => row.text).join('\n'), /start\t21\t3\t2\t42/)
  assert.deepEqual(studio.archiveData(), beforePlay)
})

test('named signal ports survive archive import, migrate old constants and reject malformed calls before any action', t => {
  const logic = sample()
  logic.enums = [{ name: 'Kind', members: [{ name: 'Gold', value: 2 }, { name: 'Gem', value: 7 }] }]
  logic.signalSchemas = [
    { name: 'Deposit', params: [{ name: 'Amount', type: 'Int' }, { name: 'Currency', type: 'Int', enum: 'Kind' }] },
    { name: 'Paid', params: [{ name: 'KindId', type: 'Int', enum: 'Kind' }, { name: 'Total', type: 'Int' }] },
  ]
  const actions = logic.rules[0].actions
  actions[0].value = { fromSignalParam: 'Amount' }
  actions.push({ kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'Paid',
    params: [{ fromEnum: { name: 'Kind', member: 'Gold' } }, { fromSignalParam: 'Amount' }] })
  const author = createStudio({ serverLogic: logic })
  assert.equal(author.get().serverLogic.enums, undefined)
  assert.deepEqual(author.get().serverLogic.signalSchemas[0].params[1], { name: 'Currency', type: 'Int' })
  assert.equal(author.get().serverLogic.rules[0].actions[1].params[0], 2)
  author.patch({ op: 'addScript', controlId: 'n1', controlAsset: 'server-control-template', path: 'payment', source: `
function OnStart()
  script:RegisterServerSignalHandler('Paid', function(_, args) print('paid', args[1], args[2]) end)
  local function deposit(amount, currency)
    local signal = game.ServerSignal('Deposit')
    signal:AddInt(amount)
    if currency then signal:AddString(currency) else signal:AddInt(4) end
    signal:SendSignal()
  end
  deposit(40)
  deposit(90, 'wrong')
  local missing = game.ServerSignal('Deposit')
  missing:AddInt(99)
  missing:SendSignal()
end` })
  const studio = createStudio()
  t.after(() => studio.playStop())
  studio.importData('archive', author.exportData('save').data)
  assert.deepEqual(studio.get().serverLogic, author.get().serverLogic)
  const snap = studio.playStart()
  assert.equal(snap.server.vars.Player1['1_chip_1'].value[0].Gold, 40)
  assert.deepEqual(snap.server.outbound.map(entry => entry.values), [[2, 40]])
  assert.match(snap.logs.map(row => row.text).join('\n'), /paid\t2\t40/)
  assert.ok(snap.serverLogs.some(row => row.text.includes('Deposit.Currency') && row.text.includes('String')))
  assert.ok(snap.serverLogs.some(row => row.text.includes('expected 2 parameters')))
})

test('saved rows and member lists truncate independently; case inputs are isolated from live slots', t => {
  const studio = createStudio({ serverLogic: sample() })
  t.after(() => studio.playStop())
  studio.playStart({ playerCount: 2 })
  const rows = [{ Gold: 0, Items: [2, 3, 4] }, { Gold: 8, Items: [] }, { Gold: 9 }]
  studio.playServerSet('Player1', '1_chip_1', rows)
  studio.playServerSet('Player2', '1_chip_1', [])
  const saved = studio.playExportSaves()
  assert.deepEqual(saved.Player1.entries['1_chip_1'], [{ Gold: 0, Items: [2, 3] }, { Gold: 8, Items: [] }])
  assert.deepEqual(Object.keys(saved.Player1.entries), ['1_chip_1'])
  assert.equal(studio.playServerGet('Player1', '1_chip_1').value[0].Items.length, 3)
  assert.equal(studio.playServerGet('Player1', '1_chip_1').value.length, 3)
  studio.playSetCanvas('mobile-16-9')
  assert.deepEqual(studio.playServerGet('Player2', '1_chip_1').value, [])
  assert.equal(studio.playGet().server.vars.Player1['1_chip_2'], undefined)
  const replay = studio.playSaveCase()
  studio.playServerSet('Player1', '1_chip_1', [{ Gold: 100 }])
  studio.playRunCase(replay)
  assert.equal(studio.playServerGet('Player1', '1_chip_1').value[0].Gold, 0)
  assert.equal(studio.playExportSaves(), null)
  studio.playRunCase({ events: [] })
  assert.equal(studio.playServerGet('Player1', '1_chip_1').value[0].Gold, 5)
  studio.playStart()
  assert.equal(studio.playServerGet('Player1', '1_chip_1').value[0].Gold, 100)
})

test('editing the next template never retargets live progress; additive fields migrate, incompatible rows reset', t => {
  const studio = createStudio({ serverLogic: sample() })
  t.after(() => studio.playStop())
  const id = studio.get().serverLogic.variables.projectId
  studio.playStart()
  studio.playServerSet('Player1', '1_chip_1', [{ Gold: 42 }])
  const next = sample()
  next.variables.saveSlot = 2
  const configure = () => studio.patch({ op: 'setServerLogic', logic: next })
  assert.equal(configure().serverLogic.variables.projectId, id)
  studio.playStart()
  assert.equal(studio.playServerGet('Player1', '1_chip_1').value[0].Gold, 5)
  next.variables.saveSlot = 1
  const entry = next.variables.saveTemplates[0].entries[0]
  entry.fields.push({ name: 'Level', type: 'Int', default: 1 })
  configure()
  studio.playStart()
  assert.deepEqual(studio.playServerGet('Player1', '1_chip_1').value, [{ Gold: 42, Items: [1], Level: 1 }])
  entry.struct = 'NewWallet'
  configure()
  const restarted = studio.playStart()
  assert.ok(restarted.serverLogs.some(log => log.text.includes('不兼容')))
  assert.equal(restarted.server.vars.Player1['1_chip_1'].value[0].Gold, 5)
  next.rules[0].actions[0].value = 'invalid'
  assert.throws(configure, /Gold/)
  assert.deepEqual(studio.get().serverLogic.rules[0].actions[0].value, { fromSignalParam: 0 })
})

test('changing templates moves progress to the new template variable and resets incompatible rows', t => {
  const studio = createStudio({ serverLogic: sample() })
  t.after(() => studio.playStop())
  const logic = studio.get().serverLogic
  const original = logic.variables.saveTemplates[0]
  const next = { index: 2, name: '升级', entries: [{ ...original.entries[0] }] }
  logic.variables.saveTemplates.push(next)
  studio.playStart()
  studio.playServerSet('Player1', '1_chip_1', [{ Gold: 70 }])
  logic.variables.activeTemplateIndex = 2
  studio.patch({ op: 'setServerLogic', logic })
  const migrated = studio.playStart()
  assert.deepEqual(migrated.server.vars.Player1['2_chip_1'].value, [{ Gold: 70, Items: [1] }])
  assert.equal(migrated.server.vars.Player1['1_chip_1'], undefined)
  next.entries[0].maxRows = 1
  studio.patch({ op: 'setServerLogic', logic })
  const reset = studio.playStart()
  assert.equal(reset.server.vars.Player1['2_chip_1'].value[0].Gold, 5)
  assert.equal(reset.server.vars.Player1['2_chip_1'].value.length, 1)
  assert.ok(reset.serverLogs.some(log => log.text.includes('不兼容')))
})

test('disabling the template keeps its rules, hides the variable, and leaves the slot intact', t => {
  const logic = sample()
  const studio = createStudio({ serverLogic: logic })
  t.after(() => studio.playStop())
  studio.playStart()
  studio.playServerSet('Player1', '1_chip_1', [{ Gold: 9 }])
  logic.variables.activeTemplateIndex = 0
  studio.patch({ op: 'setServerLogic', logic })
  assert.equal(studio.playStart().server.vars.Player1['1_chip_1'], undefined)
  assert.equal(studio.playExportSaves(), null)
  assert.throws(() => studio.playServerSet('Player1', '1_chip_1', []), /1_chip_1/)
  logic.variables.activeTemplateIndex = 1
  studio.patch({ op: 'setServerLogic', logic })
  assert.equal(studio.playStart().server.vars.Player1['1_chip_1'].value[0].Gold, 9)
})

test('budget rejection is atomic for the single save list and does not become a replay input', t => {
  const logic = {
    variables: {
      defs: [],
      saveTemplates: [{ index: 1, name: '便签', entries: [{
        index: 1, struct: 'Note', maxRows: 10,
        fields: [{ name: 'Text', type: 'String', default: '' }],
      }] }],
      activeTemplateIndex: 1,
    },
    rules: [],
  }
  const studio = createStudio({ serverLogic: logic })
  t.after(() => studio.playStop())
  studio.playStart()
  const value = Array.from({ length: 10 }, () => ({ Text: '文'.repeat(333) }))
  assert.throws(() => studio.playServerSet('Player1', '1_chip_1', value), /10000/)
  assert.equal(studio.playHistory().events.length, 0)
  assert.equal(studio.playExportSaves().Player1.entries['1_chip_1'][0].Text, '')
  studio.playServerSet('Player1', '1_chip_1', value.slice(0, 9))
  assert.equal(studio.playExportSaves().Player1.entries['1_chip_1'].length, 9)
})

test('multiple or non-first save entries are rejected and keep the active declaration', t => {
  const studio = createStudio({ serverLogic: sample() })
  t.after(() => studio.playStop())
  const { serverLogic: before, version: revision } = studio.get()
  const [template] = before.variables.saveTemplates
  studio.playStart()
  studio.playServerSet('Player1', '1_chip_1', [{ Gold: 33 }])

  const other = { index: 2, struct: 'Settings', maxRows: 1 }
  const settings = { name: 'Settings', fields: [{ name: 'Sound', type: 'Bool', default: true }] }
  for (const entries of [[...template.entries, other], [other]]) {
    const variables = { saveTemplates: [{ ...template, entries }], saveStructs: [...before.variables.saveStructs, settings] }
    assert.throws(() => studio.patch({ op: 'patchServerLogic', expectedRevision: revision, changes: { rules: [], variables } }), /entries/)
    assert.deepEqual(studio.get().serverLogic, before)
    assert.equal(studio.get().version, revision)
  }

  const restarted = studio.playStart()
  assert.equal(restarted.server.vars.Player1['1_chip_1'].value[0].Gold, 33)
  assert.equal(restarted.server.vars.Player1['1_chip_2'], undefined)
  assert.deepEqual(Object.keys(studio.playExportSaves().Player1.entries), ['1_chip_1'])
})

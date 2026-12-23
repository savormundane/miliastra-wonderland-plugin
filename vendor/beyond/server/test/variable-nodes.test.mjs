import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createServer, normalizeServerLogic } from '../index.js'

function variableDefs(extra = []) {
  return {
    defs: [
      { entityType: 'Level', name: 'Phase', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'Gold', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'Mirror', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'Audit', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'CopyInt', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'CopyList', type: 'IntList', default: [] },
      { entityType: 'PlayerSelf', name: 'CopyGold', type: 'Int', default: 0 },
      { entityType: 'PlayerSelf', name: 'CopyConfig', type: 'Struct', struct: 'Config', fields: [{ name: 'Threshold', type: 'Int', default: 0 }], default: { Threshold: 0 } },
      { entityType: 'Level', name: 'Scores', type: 'IntList', default: [10, 20] },
      { entityType: 'Level', name: 'Config', type: 'Struct', struct: 'Config', fields: [{ name: 'Threshold', type: 'Int', default: 0 }], default: { Threshold: 11 } },
      { entityType: 'Level', name: 'Bag', type: 'StructList', struct: 'BagRow', fields: [{ name: 'Gold', type: 'Int', default: 0 }, { name: 'Note', type: 'String', default: '' }], default: [{ Gold: 1, Note: 'a' }, { Gold: 2, Note: 'b' }] },
      { entityType: 'Level', name: 'Text', type: 'String', default: '' },
      { entityType: 'Level', name: 'Total', type: 'Int', default: 0 },
      { entityType: 'Level', name: 'CopyTotal', type: 'Int', default: 0 },
      { entityType: 'Level', name: 'ChangedCount', type: 'Int', default: 0 },
      ...extra,
    ],
    saveTemplates: [],
    activeTemplateIndex: 0,
    saveSlot: 1,
  }
}

test('a missing credential key returns the typed default and leaves the dictionary untouched', () => {
  const variables = variableDefs([
    { entityType: 'Level', name: 'Names', type: 'Dict', keyType: 'PlayerCredential', valueType: 'String', default: { A: '甲' } },
    { entityType: 'Level', name: 'Lookup', type: 'String', default: 'old' },
  ])
  const server = createServer({ logic: { variables, rules: [{ event: 'entityCreated', entityType: 'Level', actions: [
    { kind: 'setCustomVariable', entityType: 'Level', name: 'Lookup', value: { fromVariable: { entityType: 'Level', name: 'Names', key: 'B' } } },
  ] }] } })
  server.initializeEntities()
  assert.equal(server.getVar('Level', 'Lookup'), '')
  assert.deepEqual(server.getVar('Level', 'Names'), { A: '甲' })
})

test('keyed dictionary actions preserve sibling keys, validate the key and retain list element types', () => {
  const variables = variableDefs([{ entityType: 'Level', name: 'Rewards', type: 'Dict', keyType: 'Int', valueType: 'IntList', default: { 1: [4] } }])
  const write = { kind: 'setCustomVariable', entityType: 'Level', name: 'Rewards', key: 2, value: { fromSignalParam: 0 } }
  const read = { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Gold', value: { fromVariable: { entityType: 'Level', name: 'Rewards', key: '2', index: 1 } } }
  const logic = { variables, rules: [{ signalName: 'Set', entityType: 'PlayerSelf', actions: [write, read] }] }
  const server = createServer({ logic })
  server.initializeEntities()
  server.receiveFromClient('Set', [[6, 8]])
  assert.deepEqual(server.getVar('Level', 'Rewards'), { 1: [4], 2: [6, 8] })
  assert.equal(server.getVar('PlayerSelf', 'Gold'), 8)
  server.receiveFromClient('Set', [['bad']])
  assert.deepEqual(server.getVar('Level', 'Rewards'), { 1: [4], 2: [6, 8] })
  write.key = '02'
  assert.throws(() => normalizeServerLogic(logic), /dictionary key/)
  write.key = 2
  read.value.fromVariable.key = '__proto__'
  assert.throws(() => normalizeServerLogic(logic), /__proto__/)
})

test('customVariableChanged fires on explicit and same-value writes, honours notify:false, and keeps PlayerSelf relative to the event entity', () => {
  const received = { 1: [], 2: [] }
  const server = createServer({
    playerCount: 2,
    viewPlayerIndex: 1,
    logic: {
      variables: variableDefs(),
      rules: [
        {
          id: 'mirror',
          event: 'customVariableChanged',
          entityType: 'PlayerSelf',
          name: 'Gold',
          actions: [
            { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Mirror', value: { fromEvent: 'after' } },
            { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'GoldChanged', params: [
              { fromEvent: 'before' },
              { fromEvent: 'after' },
              { fromVariable: { entityType: 'PlayerSelf', name: 'Gold' } },
            ] },
          ],
        },
        {
          id: 'fixed-seat',
          event: 'customVariableChanged',
          entityType: 'Player2',
          name: 'Gold',
          actions: [
            { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Audit', value: { fromEvent: 'after' } },
          ],
        },
      ],
    },
  })
  for (const index of [1, 2]) {
    server.attachRuntime({
      notifyVarHandlers() {},
      sendClientSignal(name, params) { received[index].push({ name, params }) },
    }, { playerIndex: index })
  }
  server.initializeEntities()

  server.setVar('Player2', 'Gold', 5)
  assert.equal(server.getVar('Player2', 'Mirror'), 5)
  assert.equal(server.getVar('Player2', 'Audit'), 5)
  assert.equal(server.getVar('Player1', 'Mirror'), 0)
  assert.equal(server.getVar('Player1', 'Audit'), 0)
  assert.deepEqual(received[2], [{ name: 'GoldChanged', params: [0, 5, 5] }])
  assert.deepEqual(received[1], [])

  server.setVar('Player2', 'Gold', 5)
  assert.deepEqual(received[2].at(-1), { name: 'GoldChanged', params: [5, 5, 5] })

  server.setVar('Player2', 'Gold', 6, { notify: false })
  assert.equal(server.getVar('Player2', 'Mirror'), 5)
  assert.equal(received[2].length, 2)

  server.setVar('Player1', 'Gold', 9)
  assert.equal(server.getVar('Player1', 'Mirror'), 9)
  assert.equal(server.getVar('Player1', 'Audit'), 0)
  assert.equal(server.getVar('Player2', 'Mirror'), 5)
  assert.deepEqual(received[1], [{ name: 'GoldChanged', params: [0, 9, 9] }])
})

test('fromVariable reads whole variables, list elements at index 0, and struct fields with edit-time type checks', () => {
  const logic = {
    variables: variableDefs(),
    rules: [{
      id: 'copy',
      signalName: 'Copy',
      entityType: 'PlayerSelf',
      actions: [
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'CopyInt', value: { fromVariable: { entityType: 'Level', name: 'Scores', index: 1 } } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'CopyList', value: { fromVariable: { entityType: 'Level', name: 'Scores' } } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'CopyGold', value: { fromVariable: { entityType: 'Level', name: 'Bag', index: 0, field: 'Gold' } } },
        { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'CopyConfig', value: { fromVariable: { entityType: 'Level', name: 'Config' } } },
        { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'Copied', params: [
          { fromVariable: { entityType: 'PlayerSelf', name: 'CopyInt' } },
          { fromVariable: { entityType: 'Level', name: 'Bag', index: 0, field: 'Gold' } },
        ] },
      ],
    }],
  }
  const mutating = normalizeServerLogic(logic)
  assert.deepEqual(mutating.rules[0].actions[0].value, { fromVariable: { entityType: 'Level', name: 'Scores', index: 1 } })

  const received = []
  const server = createServer({ logic })
  server.attachRuntime({ sendClientSignal(name, params) { received.push({ name, params }) } })
  server.initializeEntities()
  server.receiveFromClient('Copy', [])

  assert.equal(server.getVar('PlayerSelf', 'CopyInt'), 20)
  assert.deepEqual(server.getVar('PlayerSelf', 'CopyList'), [10, 20])
  assert.equal(server.getVar('PlayerSelf', 'CopyGold'), 1)
  assert.deepEqual(server.getVar('PlayerSelf', 'CopyConfig'), { Threshold: 11 })
  assert.deepEqual(received, [{ name: 'Copied', params: [20, 1] }])

  const mismatch = (targetName, source) => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'Bad', entityType: 'PlayerSelf', actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: targetName, value: { fromVariable: source } }] }],
  })
  assert.throws(() => mismatch('CopyInt', { entityType: 'Level', name: 'Scores' }), /fromVariable type mismatch/)
  assert.throws(() => mismatch('CopyConfig', { entityType: 'Level', name: 'Bag', index: 0 }), /fromVariable type mismatch/)
  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'Bad', entityType: 'PlayerSelf', actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'CopyInt', value: { fromVariable: { entityType: 'Level', name: 'Config', index: 0 } } }] }],
  }), /不是列表/)
  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'Bad', entityType: 'PlayerSelf', actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'CopyInt', value: { fromVariable: { entityType: 'Level', name: 'Bag', field: 'Gold' } } }] }],
  }), /需要先指定结构体列表下标/)
  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'Bad', entityType: 'PlayerSelf', actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'CopyInt', value: { fromEvent: 'after' } }] }],
  }), /only available on customVariableChanged/)
  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ event: 'customVariableChanged', entityType: 'Level', name: 'Total', actions: [{ kind: 'setCustomVariable', entityType: 'Level', name: 'CopyTotal', value: { fromSignalParam: 0 } }] }],
  }), /only available on signal/)
})

test('makeStruct connects typed inputs, fills defaults and replaces only the selected row atomically', () => {
  const action = { kind: 'setCustomVariable', entityType: 'Level', name: 'Bag', index: 0,
    value: { makeStruct: { Gold: { fromVariable: { entityType: 'Level', name: 'Scores', index: 1 } }, Note: { fromSignalParam: 0 } } } }
  const logic = { variables: variableDefs(), rules: [
    { signalName: 'Pack', actions: [action] },
    { signalName: 'Reset', actions: [{ ...action, value: { makeStruct: { Gold: 3 } } }] },
  ] }
  const server = createServer({ logic: normalizeServerLogic(logic) })
  const changes = []
  server.attachRuntime({ notifyVarHandlers: (_, name) => changes.push(name) })
  server.initializeEntities()
  server.receiveFromClient('Pack', ['test'])
  assert.deepEqual(server.getVar('Level', 'Bag'), [{ Gold: 20, Note: 'test' }, { Gold: 2, Note: 'b' }])
  server.receiveFromClient('Pack', [17])
  assert.deepEqual(server.getVar('Level', 'Bag')[0], { Gold: 20, Note: 'test' })
  server.receiveFromClient('Reset', [])
  assert.deepEqual(server.getVar('Level', 'Bag')[0], { Gold: 3, Note: '' })
  assert.deepEqual(changes, ['Bag', 'Bag'])
  action.value.makeStruct.Note = action.value.makeStruct.Gold
  assert.throws(() => normalizeServerLogic(logic), /type mismatch/)
  action.value.makeStruct = { Gold: { fromVariable: { entityType: 'PlayerSelf', name: 'Gold' } } }
  assert.throws(() => normalizeServerLogic(logic), /makeStruct.Gold: Level signal has no PlayerSelf/)
  action.value.makeStruct = { Missing: 1 }
  assert.throws(() => normalizeServerLogic(logic), /找不到字段 Missing/)
})

test('modifyStruct rejects over-budget save writes before committing the member', () => {
  const server = createServer({ logic: {
    variables: {
      saveStructs: [{ name: 'Notes', fields: [{ name: 'Lines', type: 'StringList', maxLength: 10 }] }],
      saveTemplates: [{ index: 1, entries: [{ index: 1, struct: 'Notes', maxRows: 1 }] }],
    },
    rules: [{ signalName: 'Fill', entityType: 'PlayerSelf', actions: [{ kind: 'modifyStruct', entityType: 'PlayerSelf', name: '1_chip_1', index: 0,
      field: 'Lines', value: Array(10).fill('x'.repeat(1000)) }] }],
  } })
  server.initializeEntities()
  server.receiveFromClient('Fill', [])
  assert.ok(server.snapshot().logs.some(row => row.level === 'error' && row.text.includes('10000')))
  assert.deepEqual(server.exportSaves().Player1.entries['1_chip_1'], [{ Lines: [] }])
})

test('modifyStruct uses a 0-based list index, supports direct Struct rows, validates atomically, and never notifies callbacks', () => {
  const server = createServer({
    logic: {
      variables: variableDefs(),
      rules: [
        {
          id: 'modify',
          signalName: 'Modify',
          entityType: 'Level',
          actions: [
            { kind: 'modifyStruct', entityType: 'Level', name: 'Bag', index: 0, field: 'Gold', value: 9 },
            { kind: 'modifyStruct', entityType: 'Level', name: 'Config', field: 'Threshold', value: { fromVariable: { entityType: 'Level', name: 'Total' } } },
            { kind: 'sendClientScriptSignal', target: 'Player1', signalName: 'Modified', params: [{ fromVariable: { entityType: 'Level', name: 'Bag', index: 0, field: 'Gold' } }] },
          ],
        },
        {
          id: 'bad-value',
          signalName: 'BadValue',
          actions: [{ kind: 'modifyStruct', entityType: 'Level', name: 'Bag', index: 0, field: 'Gold', value: { fromSignalParam: 0 } }],
        },
        {
          id: 'bad-index',
          signalName: 'BadIndex',
          actions: [{ kind: 'modifyStruct', entityType: 'Level', name: 'Bag', index: 5, field: 'Gold', value: 1 }],
        },
      ],
    },
  })
  const notified = []
  const received = []
  server.attachRuntime({
    notifyVarHandlers(entityType, name) { notified.push(`${entityType}.${name}`) },
    sendClientSignal(name, params) { received.push({ name, params }) },
  })
  server.initializeEntities()
  server.setVar('Level', 'Total', 4)
  notified.length = 0

  server.receiveFromClient('Modify', [])
  assert.deepEqual(server.getVar('Level', 'Bag'), [{ Gold: 9, Note: 'a' }, { Gold: 2, Note: 'b' }])
  assert.deepEqual(server.getVar('Level', 'Config'), { Threshold: 4 })
  assert.deepEqual(received, [{ name: 'Modified', params: [9] }])
  assert.deepEqual(notified, [], 'struct changes must not dispatch change callbacks')

  server.receiveFromClient('BadValue', ['not-an-int'])
  assert.deepEqual(server.getVar('Level', 'Bag'), [{ Gold: 9, Note: 'a' }, { Gold: 2, Note: 'b' }])
  assert.ok(server.snapshot().logs.some(row => row.level === 'error' && row.text.includes('Bag')))
  server.receiveFromClient('BadIndex', [])
  assert.deepEqual(server.getVar('Level', 'Bag'), [{ Gold: 9, Note: 'a' }, { Gold: 2, Note: 'b' }])
  assert.ok(server.snapshot().logs.some(row => row.level === 'error' && row.text.includes('索引 5 越界')))

  const modify = extra => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'M', actions: [{ kind: 'modifyStruct', entityType: 'Level', name: 'Bag', field: 'Gold', value: 1, ...extra }] }],
  })
  assert.throws(() => modify({}), /需要 index/)
  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'M', actions: [{ kind: 'modifyStruct', entityType: 'Level', name: 'Config', index: 0, field: 'Threshold', value: 1 }] }],
  }), /不需要 index/)
  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'M', actions: [{ kind: 'modifyStruct', entityType: 'Level', name: 'Total', field: 'Threshold', value: 1 }] }],
  }), /不是结构体变量/)
  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ signalName: 'M', actions: [{ kind: 'modifyStruct', entityType: 'Level', name: 'Bag', index: 0, field: 'Missing', value: 1 }] }],
  }), /找不到字段 Missing/)
})

test('entityCreated may read variables and modify structs, while fromEvent stays scalar-only', () => {
  const variables = variableDefs()
  variables.defs.find(def => def.name === 'Total').default = 8
  const logic = {
    variables,
    rules: [{
      id: 'init',
      event: 'entityCreated',
      entityType: 'Level',
      actions: [
        { kind: 'setCustomVariable', entityType: 'Level', name: 'CopyTotal', value: { fromVariable: { entityType: 'Level', name: 'Total' } } },
        { kind: 'modifyStruct', entityType: 'Level', name: 'Config', field: 'Threshold', value: { fromVariable: { entityType: 'Level', name: 'Total' } } },
      ],
    }],
  }
  const server = createServer({ logic })
  server.setVar('Level', 'Total', 8)
  server.initializeEntities()
  assert.equal(server.getVar('Level', 'CopyTotal'), 8)
  assert.deepEqual(server.getVar('Level', 'Config'), { Threshold: 8 })

  assert.throws(() => normalizeServerLogic({
    variables: variableDefs(),
    rules: [{ event: 'customVariableChanged', entityType: 'Level', name: 'Config', actions: [{ kind: 'setCustomVariable', entityType: 'Level', name: 'Total', value: { fromEvent: 'after' } }] }],
  }), /only supports scalar/)
})

test('a self-triggering customVariableChanged rule stops at the cascade limit and logs one error', () => {
  const server = createServer({
    logic: {
      variables: variableDefs(),
      rules: [{
        id: 'loop',
        event: 'customVariableChanged',
        entityType: 'Level',
        name: 'Total',
        actions: [{ kind: 'setCustomVariable', entityType: 'Level', name: 'Total', value: { fromEvent: 'after' } }],
      }],
    },
  })
  server.initializeEntities()
  server.setVar('Level', 'Total', 1)
  assert.equal(server.getVar('Level', 'Total'), 1)
  const errors = server.snapshot().logs.filter(row => row.level === 'error')
  assert.equal(errors.length, 1)
  assert.match(errors[0].text, /cascade limit|级联|recursion/i)
})

test('save-entry variables fire change rules and can be modified by index 0 with notify:false respected', () => {
  const variables = {
    version: 1,
    defs: [
      { entityType: 'PlayerSelf', name: 'Mirror', type: 'Int', default: 0 },
    ],
    saveTemplates: [{
      index: 1,
      name: 'Save',
      entries: [{
        index: 1,
        struct: 'Wallet',
        maxRows: 2,
        fields: [
          { name: 'Gold', type: 'Int', default: 0 },
          { name: 'Items', type: 'IntList', default: [], maxLength: 4 },
        ],
      }],
    }],
    activeTemplateIndex: 1,
    saveSlot: 1,
  }
  const logic = {
    variables,
    rules: [
      {
        id: 'write',
        signalName: 'Write',
        entityType: 'PlayerSelf',
        actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: '1_chip_1', row: 1, field: 'Gold', value: { fromSignalParam: 0 } }],
      },
      {
        id: 'write-silent',
        signalName: 'WriteSilent',
        entityType: 'PlayerSelf',
        actions: [{ kind: 'setCustomVariable', entityType: 'PlayerSelf', name: '1_chip_1', row: 2, field: 'Gold', value: { fromSignalParam: 0 }, notify: false }],
      },
      {
        id: 'watch',
        event: 'customVariableChanged',
        entityType: 'PlayerSelf',
        name: '1_chip_1',
        actions: [
          { kind: 'setCustomVariable', entityType: 'PlayerSelf', name: 'Mirror', value: { fromVariable: { entityType: 'PlayerSelf', name: '1_chip_1', index: 0, field: 'Gold' } } },
          { kind: 'sendClientScriptSignal', target: 'PlayerSelf', signalName: 'SaveGold', params: [{ fromVariable: { entityType: 'PlayerSelf', name: '1_chip_1', index: 0, field: 'Gold' } }] },
        ],
      },
      {
        id: 'modify-save',
        signalName: 'ModifySave',
        entityType: 'PlayerSelf',
        actions: [{ kind: 'modifyStruct', entityType: 'PlayerSelf', name: '1_chip_1', index: 0, field: 'Gold', value: 50 }],
      },
    ],
  }
  const received = []
  const server = createServer({ logic })
  server.attachRuntime({ sendClientSignal(name, params) { received.push({ name, params }) } })
  server.initializeEntities()

  const extra = { kind: 'setCustomVariable', entityType: 'Player1', name: '1_chip_2', value: [] }
  const compile = action => normalizeServerLogic({ variables, rules: [{ signalName: 'Bad', entityType: 'PlayerSelf', actions: [action] }] })
  assert.throws(() => compile(extra), /1_chip_2/)
  assert.throws(() => compile({ ...extra, name: 'Mirror', value: { fromVariable: { entityType: 'PlayerSelf', name: '1_chip_2' } } }), /1_chip_2/)
  assert.throws(() => server.setVar('Player1', '1_chip_2', []), /1_chip_2/)
  assert.throws(() => server.defineVar('Player1', '1_chip_2', { type: 'Int' }), /1_chip_2/)
  assert.deepEqual(Object.keys(server.exportSaves().Player1.entries), ['1_chip_1'])
  server.receiveFromClient('Write', [42])
  assert.equal(server.getVar('PlayerSelf', '1_chip_1')[0].Gold, 42)
  assert.equal(server.getVar('PlayerSelf', 'Mirror'), 42)
  assert.deepEqual(received, [{ name: 'SaveGold', params: [42] }])
  assert.equal(server.exportSaves().Player1.entries['1_chip_1'][0].Gold, 42)

  server.receiveFromClient('WriteSilent', [7])
  assert.throws(() => server.setVar('Player1', '1_chip_1', [{ Gold: 9 }, { Sound: true }]), /Sound/)
  assert.deepEqual(server.getVar('Player1', '1_chip_1'), [{ Gold: 42, Items: [] }, { Gold: 7, Items: [] }])
  assert.equal(server.getVar('PlayerSelf', '1_chip_1')[1].Gold, 7)
  assert.equal(server.getVar('PlayerSelf', 'Mirror'), 42)
  assert.equal(received.length, 1)

  server.receiveFromClient('ModifySave', [])
  assert.equal(server.getVar('PlayerSelf', '1_chip_1')[0].Gold, 50)
  assert.equal(server.getVar('PlayerSelf', 'Mirror'), 42)
  assert.equal(received.length, 1)
})

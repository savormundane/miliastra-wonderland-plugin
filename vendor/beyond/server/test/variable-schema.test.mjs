import test from 'node:test'
import assert from 'node:assert/strict'

import {
  DICT_KEY_TYPES,
  MAX_LIST_LENGTH,
  SAVE_BYTE_BUDGET,
  checkSaveBytes,
  defaultForType,
  estimateEntryBytes,
  estimateTemplateBytes,
  newSaveRows,
  normalizeVariables,
  resolveVariables,
  saveVariableName,
  validateValue,
} from '../variables.js'
import { readPlayerSave, saveEntries } from '../player-saves.js'

function validTemplate(overrides = {}) {
  return {
    index: 1,
    name: 'PlayerSave',
    entries: [
      {
        index: 1,
        struct: 'Row',
        maxRows: 3,
        fields: [
          { name: 'Gold', type: 'Int' },
          { name: 'Items', type: 'IntList', maxLength: 5 },
        ],
      },
    ],
    ...overrides,
  }
}

test('player credentials are valid in ordinary structs but excluded from saves', () => {
  const fields = [{ name: 'Sender', type: 'PlayerCredential' }, { name: 'Friends', type: 'PlayerCredentialList' }]
  const data = { Sender: 'P001', Friends: ['P002'] }
  assert.deepEqual(validateValue({ type: 'Struct', struct: 'Party', fields }, data), data)
  assert.throws(() => validateValue('PlayerCredentialList', [1]))
  for (const field of fields) assert.throws(() => normalizeVariables({ saveStructs: [{ name: 'Row', fields: [field] }] }), /save field type/)
})

test('credential dictionary keys accept mirror player identifiers and reject unsafe keys', () => {
  assert.ok(DICT_KEY_TYPES.includes('PlayerCredential'))
  const schema = { type: 'Dict', keyType: 'PlayerCredential', valueType: 'String' }
  assert.deepEqual(validateValue(schema, { P001: 'Ada' }), { P001: 'Ada' })
  assert.throws(() => validateValue(schema, { constructor: 'unsafe' }), /unsafe key/)
})

test('defaultForType returns fresh generic defaults', () => {
  assert.equal(defaultForType('String'), '')
  assert.equal(defaultForType('Int'), 0)
  assert.equal(defaultForType('Float'), 0)
  assert.equal(defaultForType('Bool'), false)
  assert.deepEqual(defaultForType('Vector3'), { x: 0, y: 0, z: 0 })
  assert.deepEqual(defaultForType('Struct'), {})
  assert.deepEqual(defaultForType('Dict'), {})
  assert.deepEqual(defaultForType('StructList'), [])
  assert.deepEqual(defaultForType('FactionList'), [])
  defaultForType('Vector3').x = 9
  assert.deepEqual(defaultForType('Vector3'), { x: 0, y: 0, z: 0 })
  const first = defaultForType('StringList')
  first.push('x')
  assert.deepEqual(defaultForType('StringList'), [])
})

test('normalizeVariables accepts an empty section with disabled saving', () => {
  assert.deepEqual(normalizeVariables({}), {
    version: 1,
    defs: [],
    saveTemplates: [],
    activeTemplateIndex: 0,
    saveSlot: 1,
  })
})

test('normalizeVariables fills type defaults and keeps Level/PlayerSelf names separate', () => {
  const result = normalizeVariables({
    defs: [
      { entityType: 'Level', name: 'Phase', type: 'String', default: 'ready' },
      { entityType: 'Level', name: 'Counter', type: 'Int' },
      { entityType: 'PlayerSelf', name: 'Counter', type: 'Int', default: 7 },
      { entityType: 'Level', name: 'Spot', type: 'Vector3' },
    ],
  })
  assert.deepEqual(result.defs[0], {
    entityType: 'Level', name: 'Phase', type: 'String', default: 'ready',
  })
  assert.deepEqual(result.defs[1], {
    entityType: 'Level', name: 'Counter', type: 'Int', default: 0,
  })
  assert.deepEqual(result.defs[2], {
    entityType: 'PlayerSelf', name: 'Counter', type: 'Int', default: 7,
  })
  assert.deepEqual(result.defs[3].default, { x: 0, y: 0, z: 0 })
})

test('normalizeVariables rejects duplicate variables inside one entity only', () => {
  assert.throws(
    () => normalizeVariables({
      defs: [
        { entityType: 'Level', name: 'Dupe', type: 'Int' },
        { entityType: 'Level', name: 'Dupe', type: 'String' },
      ],
    }),
    /variables\.defs\[1\]\.name: duplicate variable "Dupe" on Level/,
  )
})

test('normalizeVariables rejects unsafe names and unknown entity types', () => {
  assert.throws(
    () => normalizeVariables({ defs: [{ entityType: 'Level', name: '__proto__', type: 'Int' }] }),
    /unsafe key/,
  )
  assert.throws(
    () => normalizeVariables({ defs: [{ entityType: 'AvatarSelf', name: 'X', type: 'Int' }] }),
    /entityType must be Level or PlayerSelf/,
  )
})

test('normalizeVariables enforces 500 variables per entity', () => {
  const defs = Array.from({ length: 501 }, (_, index) => ({
    entityType: 'Level', name: `v${index}`, type: 'Int',
  }))
  assert.throws(() => normalizeVariables({ defs }), /at most 500 variables per Level/)
})

test('Struct declarations inline fields, fill defaults, and reject duplicates', () => {
  const input = {
    defs: [{
      entityType: 'Level',
      name: 'State',
      type: 'Struct',
      struct: 'StateV1',
      fields: [
        { name: 'Gold', type: 'Int' },
        { name: 'Items', type: 'IntList' },
        { name: 'Nested', type: 'Struct', struct: 'Inner', fields: [{ name: 'Flag', type: 'Bool' }] },
      ],
    }],
  }
  const canonical = normalizeVariables(input)
  assert.equal(canonical.defs[0].struct, 'StateV1')
  assert.equal(canonical.defs[0].fields, undefined)
  assert.deepEqual(canonical.defs[0].default, {})
  assert.deepEqual(canonical.structs.map(item => item.name), ['StateV1', 'Inner'])
  assert.deepEqual(canonical.structs[0].fields[2], { name: 'Nested', type: 'Struct', struct: 'Inner', default: {} })

  const result = resolveVariables(input)
  assert.equal(result.defs[0].struct, 'StateV1')
  assert.deepEqual(result.defs[0].default, { Gold: 0, Items: [], Nested: { Flag: false } })
  assert.equal(result.defs[0].fields[2].struct, 'Inner')

  assert.throws(
    () => normalizeVariables({
      defs: [{
        entityType: 'Level', name: 'Bad', type: 'Struct', struct: 'S',
        fields: [{ name: 'X', type: 'Int' }, { name: 'X', type: 'Int' }],
      }],
    }),
    /duplicate field "X"/,
  )
})

test('StructList and nested list-of-struct values are supported', () => {
  const result = resolveVariables({
    defs: [{
      entityType: 'PlayerSelf',
      name: 'Rows',
      type: 'StructList',
      struct: 'Row',
      default: [{ N: 1 }, {}],
      fields: [{ name: 'N', type: 'Int' }],
    }],
  })
  assert.deepEqual(result.defs[0].default, [{ N: 1 }, { N: 0 }])
})

test('validateValue rejects unknown struct fields and fills missing ones', () => {
  const spec = {
    type: 'Struct',
    struct: 'S',
    fields: [{ name: 'A', type: 'Int' }, { name: 'B', type: 'StringList' }],
  }
  assert.deepEqual(validateValue(spec, {}), { A: 0, B: [] })
  const value = validateValue(spec, { A: 3 })
  assert.deepEqual(value, { A: 3, B: [] })
  value.B.push('x')
  assert.deepEqual(validateValue(spec, { A: 3 }).B, [])
  assert.throws(() => validateValue(spec, { A: 3, C: 1 }, 'vars.S'), /vars\.S\.C: unknown field/)
})

test('validateValue enforces Int32, finite single-precision Float, and String bytes', () => {
  assert.equal(validateValue({ type: 'Int' }, 2147483647), 2147483647)
  assert.throws(() => validateValue({ type: 'Int' }, 2147483648), /32-bit integer/)
  assert.throws(() => validateValue({ type: 'Int' }, '1'), /32-bit integer/)
  assert.throws(() => validateValue({ type: 'Float' }, Infinity), /finite number/)
  assert.throws(() => validateValue({ type: 'Float' }, 3.5e38), /single-precision/)
  assert.equal(validateValue({ type: 'Float' }, 0.8), 0.8)
  assert.equal(validateValue({ type: 'String' }, `${'中'.repeat(333)}A`), `${'中'.repeat(333)}A`)
  assert.throws(
    () => validateValue({ type: 'String' }, `${'中'.repeat(333)}AB`),
    /exceeds 1000 UTF-8 bytes/,
  )
})

test('validateValue normalizes Vector3 components and rejects extra axes', () => {
  assert.deepEqual(validateValue({ type: 'Vector3' }, { x: 1 }), { x: 1, y: 0, z: 0 })
  assert.throws(() => validateValue({ type: 'Vector3' }, { x: 1, w: 2 }), /unknown Vector3 component/)
})

test('Dict validates keyType and valueType, and never nests dictionaries', () => {
  const intString = { type: 'Dict', keyType: 'Int', valueType: 'String' }
  assert.deepEqual(validateValue(intString, { 7: 'x', '-2': 'y' }), { 7: 'x', '-2': 'y' })
  assert.throws(() => validateValue(intString, { seven: 'x' }), /canonical Int string/)
  assert.throws(() => validateValue(intString, { '01': 'x' }), /canonical Int string/)

  const structValues = {
    type: 'Dict', keyType: 'String', valueType: 'Struct', struct: 'V',
    fields: [{ name: 'N', type: 'Int' }],
  }
  assert.deepEqual(validateValue(structValues, { alice: {} }), { alice: { N: 0 } })

  assert.throws(
    () => normalizeVariables({
      defs: [{
        entityType: 'Level', name: 'D', type: 'Dict', keyType: 'String', valueType: 'Dict',
      }],
    }),
    /non-dictionary/,
  )
  assert.throws(
    () => normalizeVariables({
      defs: [{
        entityType: 'Level', name: 'D', type: 'Dict', keyType: 'String', valueType: 'Struct', struct: 'V',
        fields: [{ name: 'Inner', type: 'Dict', keyType: 'String', valueType: 'Int' }],
      }],
    }),
    /dictionary cannot contain another dictionary/,
  )
})

test('dictionary members are valid in base structs but rejected in named and inline save structs', () => {
  const fields = [{ name: 'Rates', type: 'Dict', keyType: 'String', valueType: 'Float', default: { Tax: -0.5 } }]
  const row = { name: 'RoundInfo', fields }
  const base = normalizeVariables({ structs: [row], defs: [{ entityType: 'Level', name: 'Round', type: 'Struct', struct: row.name }] })
  assert.deepEqual(base.structs[0].fields, fields)
  assert.throws(() => normalizeVariables({ saveStructs: [row] }), /not an in-level save field type/)
  const entry = { index: 1, struct: row.name, maxRows: 1, fields }
  assert.throws(() => normalizeVariables({ saveTemplates: [{ index: 1, name: 'Slot', entries: [entry] }] }), /not an in-level save field type/)
})

test('dictionary keys reject prototype-polluting names', () => {
  const spec = { type: 'Dict', keyType: 'String', valueType: 'Int' }
  assert.throws(() => validateValue(spec, JSON.parse('{"__proto__": 1}')), /unsafe key/)
})

test('normalizeVariables builds save templates and derives variable names', () => {
  const result = normalizeVariables({
    defs: [{ entityType: 'PlayerSelf', name: 'Coins', type: 'Int' }],
    saveTemplates: [validTemplate()],
    activeTemplateIndex: 1,
    saveSlot: 7,
    projectId: 'prj_demo-1',
  })
  assert.equal(result.activeTemplateIndex, 1)
  assert.equal(result.saveSlot, 7)
  assert.equal(result.projectId, 'prj_demo-1')
  assert.equal(result.saveTemplates[0].name, 'PlayerSave')
  assert.deepEqual(result.saveTemplates[0].entries[0], {
    index: 1,
    struct: 'Row',
    maxRows: 3,
  })
  assert.deepEqual(result.saveStructs, [{
    name: 'Row',
    fields: [
      { name: 'Gold', type: 'Int', default: 0 },
      { name: 'Items', type: 'IntList', maxLength: 5, default: [] },
    ],
  }])
  assert.equal(saveVariableName(1, 1), '1_chip_1')
  assert.equal(saveVariableName(10), '10_chip_1')
  assert.throws(() => saveVariableName(1, 2))
})

test('resolveVariables expands save structures for the runtime', () => {
  const result = resolveVariables({
    saveTemplates: [validTemplate()],
    activeTemplateIndex: 1,
  })
  assert.deepEqual(result.saveTemplates[0].entries[0], {
    index: 1,
    struct: 'Row',
    maxRows: 3,
    fields: [
      { name: 'Gold', type: 'Int', default: 0 },
      { name: 'Items', type: 'IntList', maxLength: 5, default: [] },
    ],
  })
  assert.deepEqual(result.saveStructs[0].fields, result.saveTemplates[0].entries[0].fields)
})

test('save templates enforce index, row, and field limits', () => {
  function checkEntry(overrides) {
    const template = validTemplate()
    Object.assign(template.entries[0], overrides)
    return normalizeVariables({ saveTemplates: [template] })
  }
  assert.throws(() => normalizeVariables({ saveTemplates: [validTemplate({ index: 11 })] }), /index must be an integer 1-10/)
  assert.throws(() => checkEntry({ index: 2 }), /entries\[0\]\.index/)
  const repeated = validTemplate()
  repeated.entries.push({ ...repeated.entries[0], index: 2 })
  assert.throws(() => normalizeVariables({ saveTemplates: [repeated] }), /maxRows/)
  assert.throws(() => estimateTemplateBytes(repeated), /maxRows/)
  for (const maxRows of [0, 1001]) {
    assert.throws(() => checkEntry({ maxRows }), /maxRows must be an integer 1-1000/, `maxRows=${maxRows}`)
  }
  const tooManyFields = Array.from({ length: 51 }, (_, index) => ({ name: `F${index}`, type: 'Int' }))
  assert.throws(() => checkEntry({ fields: tooManyFields }), /contain 1-50 fields/)
})

test('nested lists and save field maxLength share the 1000-element cap', () => {
  const overflow = MAX_LIST_LENGTH + 1
  const full = Array.from({ length: overflow }, () => ({}))

  assert.throws(
    () => normalizeVariables({
      structs: [{
        name: 'Bag',
        fields: [{ name: 'Items', type: 'StructList', struct: 'Item', fields: [{ name: 'N', type: 'Int' }] }],
      }],
      defs: [{
        entityType: 'Level', name: 'BagA', type: 'Struct', struct: 'Bag', default: { Items: full },
      }],
    }),
    /exceeds 1000 list elements/,
  )

  assert.throws(
    () => normalizeVariables({
      defs: [{
        entityType: 'Level',
        name: 'Slots',
        type: 'Dict',
        keyType: 'String',
        valueType: 'StructList',
        struct: 'Item',
        fields: [{ name: 'N', type: 'Int' }],
        default: { bag: full },
      }],
    }),
    /exceeds 1000 list elements/,
  )

  function listTemplate(maxLength) {
    const fields = [{ name: 'Items', type: 'IntList', maxLength }]
    const entry = { index: 1, struct: 'Row', maxRows: 1, fields }
    return normalizeVariables({ saveTemplates: [{ index: 1, entries: [entry] }] })
  }
  assert.throws(() => listTemplate(overflow), /maxLength must be an integer 1-1000/)
  const allowed = listTemplate(MAX_LIST_LENGTH)
  assert.equal(allowed.saveStructs[0].fields[0].maxLength, MAX_LIST_LENGTH)
})

test('1000 save rows initialize at full capacity, reject overflow on read and truncate on write', () => {
  assert.equal(MAX_LIST_LENGTH, 1000)
  const schema = [{ index: 1, struct: 'Counter', maxRows: MAX_LIST_LENGTH, fields: [{ name: 'N', type: 'Int' }] }]
  const [template] = resolveVariables({ saveTemplates: [{ index: 1, entries: structuredClone(schema) }] }).saveTemplates
  assert.equal(newSaveRows(template.entries[0]).length, MAX_LIST_LENGTH)
  assert.equal(estimateEntryBytes(template.entries[0]), 42000)
  assert.equal(estimateTemplateBytes(template), 42000)
  const rows = Array.from({ length: MAX_LIST_LENGTH }, (_, N) => ({ N }))
  const saved = { templateIndex: 1, schema, entries: { '1_chip_1': rows } }

  assert.equal(readPlayerSave(template, '存档', saved, () => {})['1_chip_1'].length, MAX_LIST_LENGTH)
  assert.throws(
    () => readPlayerSave(
      template,
      '存档',
      { ...saved, entries: { '1_chip_1': [...rows, { N: MAX_LIST_LENGTH }] } },
      () => {},
    ),
    /exceeds 1000 list elements/,
  )

  const truncated = []
  const serialized = saveEntries(
    template,
    { '1_chip_1': [...rows, { N: MAX_LIST_LENGTH }] },
    (path, before, after) => truncated.push([path, before, after]),
  )
  assert.equal(serialized['1_chip_1'].length, MAX_LIST_LENGTH)
  assert.deepEqual(truncated, [['1_chip_1', MAX_LIST_LENGTH + 1, MAX_LIST_LENGTH]])
})

test('save fields accept factions, require list bounds and reject entity and struct references', () => {
  const entry = { index: 1, struct: 'Row', maxRows: 1 }
  const fields = [{ name: 'Team', type: 'Faction' }, { name: 'Teams', type: 'FactionList', maxLength: 2 }]
  const saved = normalizeVariables({ saveStructs: [{ name: 'Row', fields }] })
  assert.deepEqual(saved.saveStructs[0].fields.map(f => f.type), ['Faction', 'FactionList'])
  for (const [field, error] of [
    [{ name: 'Items', type: 'IntList' }, /maxLength is required for list field IntList/],
    [{ name: 'Who', type: 'Entity' }, /not an in-level save field type/],
    [{ name: 'Party', type: 'EntityList', maxLength: 2 }, /not an in-level save field type/],
    [{ name: 'Child', type: 'Struct', struct: 'ChildRow' }, /not an in-level save field type/],
    [{ name: 'Children', type: 'StructList', struct: 'ChildRow', maxLength: 2 }, /not an in-level save field type/],
  ]) {
    assert.throws(() => normalizeVariables({
      saveTemplates: [{ index: 1, entries: [{ ...entry, fields: [field] }] }],
    }), error, `inline ${field.type}`)
    assert.throws(() => normalizeVariables({
      saveStructs: [{ name: 'Row', fields: [field] }],
      saveTemplates: [{ index: 1, entries: [entry] }],
    }), error, `named ${field.type}`)
  }
})

test('derived save variables must not collide with PlayerSelf variables', () => {
  assert.throws(
    () => normalizeVariables({
      defs: [{ entityType: 'PlayerSelf', name: '1_chip_1', type: 'Int' }],
      saveTemplates: [validTemplate()],
    }),
    /1_chip_1/,
  )
  const allowed = normalizeVariables({
    defs: [{ entityType: 'Level', name: '1_chip_1', type: 'Int' }],
    saveTemplates: [validTemplate()],
  })
  assert.equal(allowed.saveTemplates.length, 1)
})

test('activeTemplateIndex defaults to 1 when available and accepts 0 to disable', () => {
  assert.equal(normalizeVariables({ saveTemplates: [validTemplate()] }).activeTemplateIndex, 1)
  assert.equal(
    normalizeVariables({ saveTemplates: [validTemplate()], activeTemplateIndex: 0 }).activeTemplateIndex,
    0,
  )
  assert.throws(
    () => normalizeVariables({ saveTemplates: [validTemplate()], activeTemplateIndex: 2 }),
    /no save template with index 2/,
  )
})

test('saveSlot and projectId are bounded', () => {
  assert.throws(() => normalizeVariables({ saveSlot: 0 }), /saveSlot must be an integer 1-50/)
  assert.throws(() => normalizeVariables({ saveSlot: 51 }), /saveSlot must be an integer 1-50/)
  assert.throws(() => normalizeVariables({ projectId: '../escape' }), /safe identifier/)
  assert.throws(() => normalizeVariables({ projectId: '' }), /non-empty string/)
})

test('enabled entries consume player slots and their defaults must fit before play', () => {
  const defs = Array.from({ length: 500 }, (_, i) => ({ entityType: 'PlayerSelf', name: `V${i}`, type: 'Int' }))
  const config = { defs, saveTemplates: [validTemplate()] }
  assert.throws(() => normalizeVariables(config), /500/)
  assert.equal(normalizeVariables({ ...config, activeTemplateIndex: 0 }).defs.length, 500)
  for (const maxRows of [200, MAX_LIST_LENGTH]) {
    const fields = [{ name: 'Title', type: 'String', default: '中'.repeat(20) }]
    const large = validTemplate({ entries: [{ index: 1, struct: 'Row', maxRows, fields }] })
    assert.throws(() => normalizeVariables({ saveTemplates: [large] }), /10000/, `maxRows=${maxRows}`)
  }
})

test('validateValue allows runtime lists up to 1000 even past maxLength', () => {
  const spec = { type: 'IntList', maxLength: 2 }
  assert.deepEqual(validateValue(spec, [1, 2, 3]), [1, 2, 3])
  const full = Array.from({ length: 1000 }, (_, index) => index)
  assert.equal(validateValue({ type: 'IntList' }, full).length, 1000)
  assert.throws(() => validateValue({ type: 'IntList' }, [...full, 1000]), /exceeds 1000 list elements/)
})

test('newSaveRows creates maxRows independent rows and deep-copied defaults', () => {
  const resolved = resolveVariables({ saveTemplates: [validTemplate()] })
  const entry = resolved.saveTemplates[0].entries[0]
  const rows = newSaveRows(entry)
  assert.equal(rows.length, 3)
  assert.deepEqual(rows[0], { Gold: 0, Items: [] })
  rows[0].Gold = 9
  rows[0].Items.push(1)
  assert.deepEqual(rows[1], { Gold: 0, Items: [] })
  assert.deepEqual(rows[2], { Gold: 0, Items: [] })
})

test('7.3 editor capacity matches device samples independently of runtime serialization', () => {
  function cost(fields, maxRows = 1) {
    return estimateEntryBytes({ index: 1, struct: 'Row', maxRows, fields: fields.map((f, i) => ({ name: `N${i}`, ...f })) })
  }
  const int = { type: 'Int' }
  assert.equal(cost([int, int]), 60)
  for (const [type, scalar, one, two] of [
    ['Int', 42, 46, 58], ['Float', 37, 39, 44], ['Bool', 34, 36, 38], ['Vector3', 50, 51, 68],
    ['Guid', 38, 40, 46], ['ConfigId', 39, 40, 46], ['PrefabId', 39, 40, 46], ['Faction', 39, 40, 46],
  ]) {
    assert.equal(cost([{ type }]), scalar)
    assert.equal(cost([{ type: type + 'List', maxLength: 1 }]), one)
    assert.equal(cost([{ type: type + 'List', maxLength: 2 }]), two)
  }
  assert.equal(cost([{ type: 'String' }], 10), 10370)
  assert.equal(cost([{ type: 'StringList', maxLength: 1 }, int]), 1056)
  assert.equal(cost([{ type: 'StringList', maxLength: 2 }, int]), 2059)
  const mixed = [{ type: 'IntList', maxLength: 10 }, int]
  assert.equal(cost(mixed, 58) + 18, 9994)
  assert.equal(cost(mixed, 59) + 18, 10166)
})

test('editor capacity and actual runtime rows use separate budgets', () => {
  const template = validTemplate()
  assert.equal(estimateEntryBytes(template.entries[0]), 336)
  assert.equal(estimateTemplateBytes(template), 336)
  // 4 + 4 + (4 + 2 * 4) = 20 actual bytes.
  assert.equal(checkSaveBytes(template, { '1_chip_1': [{ Gold: 4, Items: [1, 2] }] }), 20)
  assert.equal(checkSaveBytes(template, {}), 0)
})

test('checkSaveBytes rejects unknown save variables and over-budget data', () => {
  const template = validTemplate()
  assert.throws(
    () => checkSaveBytes(template, { '2_chip_1': [] }),
    /not a save variable of template 1/,
  )

  const big = {
    index: 2,
    entries: [{
      index: 1,
      struct: 'TextRow',
      maxRows: 200,
      fields: [{ name: 'Text', type: 'String' }],
    }],
  }
  const rows = Array.from({ length: 200 }, () => ({ Text: '中'.repeat(60) }))
  const used = 200 * (4 + 4 + 180)
  assert.ok(used > SAVE_BYTE_BUDGET)
  assert.throws(
    () => checkSaveBytes(big, { '2_chip_1': rows }),
    new RegExp(`uses ${used} bytes, exceeds the ${SAVE_BYTE_BUDGET}-byte budget`),
  )
})

test('cyclic and over-deep declarations fail instead of recursing forever', () => {
  const cyclic = { name: 'Loop', type: 'Struct', struct: 'Loop' }
  cyclic.fields = [cyclic]
  assert.throws(
    () => normalizeVariables({
      defs: [{ entityType: 'Level', name: 'X', type: 'Struct', struct: 'Root', fields: [cyclic] }],
    }),
    /circular type declaration/,
  )

  let spec = { type: 'Int' }
  for (let depth = 0; depth < 20; depth += 1) {
    spec = { type: 'Struct', struct: `S${depth}`, fields: [{ name: 'Inner', ...spec }] }
  }
  assert.throws(() => validateValue(spec, {}), /nesting exceeds 16 levels/)
})

test('named structs are reusable, serializable, and keep only explicit member defaults', () => {
  const input = {
    structs: [
      {
        name: 'Item',
        fields: [
          { name: 'Count', type: 'Int', default: 1 },
          { name: 'Label', type: 'String' },
        ],
      },
      {
        name: 'Bag',
        fields: [
          { name: 'Owner', type: 'String' },
          {
            name: 'Items', type: 'StructList', struct: 'Item',
            default: [{ Count: 2 }],
          },
        ],
      },
    ],
    defs: [
      {
        entityType: 'PlayerSelf',
        name: 'BagA',
        type: 'Struct',
        struct: 'Bag',
        default: { Owner: 'A', Items: [{ Count: 4 }] },
      },
      { entityType: 'PlayerSelf', name: 'BagB', type: 'Struct', struct: 'Bag' },
    ],
  }

  const canonical = normalizeVariables(input)
  assert.deepEqual(canonical.structs.map(item => item.name), ['Item', 'Bag'])
  assert.equal(canonical.defs[0].fields, undefined)
  assert.equal(canonical.structs[1].fields[1].fields, undefined)
  assert.deepEqual(canonical.defs[0].default, { Owner: 'A', Items: [{ Count: 4 }] })
  assert.deepEqual(canonical.defs[1].default, {})

  const serialized = normalizeVariables(JSON.parse(JSON.stringify(canonical)))
  assert.deepEqual(serialized, canonical)

  const resolved = resolveVariables(canonical)
  assert.deepEqual(resolved.defs[0].default, {
    Owner: 'A',
    Items: [{ Count: 4, Label: '' }],
  })
  assert.deepEqual(resolved.defs[1].default, {
    Owner: '',
    Items: [{ Count: 2, Label: '' }],
  })
  assert.deepEqual(resolved.defs[0].fields, resolved.defs[1].fields)
  assert.equal(resolved.defs[0].fields[1].fields[0].name, 'Count')
})

test('inline definitions are extracted once and identical definitions dedupe', () => {
  const itemFields = [
    { name: 'Count', type: 'Int' },
    { name: 'Label', type: 'String' },
  ]
  const canonical = normalizeVariables({
    defs: [
      {
        entityType: 'PlayerSelf', name: 'A', type: 'StructList', struct: 'Item',
        fields: itemFields,
      },
      {
        entityType: 'PlayerSelf', name: 'B', type: 'StructList', struct: 'Item',
        fields: structuredClone(itemFields),
      },
    ],
    saveTemplates: [1, 2].map(index => ({
      index, entries: [{ index: 1, struct: 'Row', maxRows: index, fields: [{ name: 'Gold', type: 'Int' }] }],
    })),
  })
  assert.equal(canonical.structs.length, 1)
  assert.equal(canonical.saveStructs.length, 1)
  assert.deepEqual(canonical.saveTemplates.map(template => Object.keys(template.entries[0])), [
    ['index', 'struct', 'maxRows'],
    ['index', 'struct', 'maxRows'],
  ])
})

test('duplicate names with different fields fail instead of being overwritten', () => {
  assert.throws(
    () => normalizeVariables({
      structs: [{ name: 'Item', fields: [{ name: 'Count', type: 'Int' }] }],
      defs: [{
        entityType: 'Level', name: 'Bag', type: 'Struct', struct: 'Item',
        fields: [{ name: 'Count', type: 'String' }],
      }],
    }),
    /struct "Item" has a conflicting definition/,
  )
  assert.throws(
    () => normalizeVariables({
      defs: [
        {
          entityType: 'Level', name: 'A', type: 'Struct', struct: 'Item',
          fields: [{ name: 'Count', type: 'Int' }],
        },
        {
          entityType: 'Level', name: 'B', type: 'Struct', struct: 'Item',
          fields: [{ name: 'Count', type: 'String' }],
        },
      ],
    }),
    /conflicting definition/,
  )
})

test('missing and cross-library struct references fail', () => {
  assert.throws(
    () => normalizeVariables({
      structs: [{ name: 'Shared', fields: [{ name: 'A', type: 'Int' }] }],
      saveStructs: [{ name: 'Shared', fields: [{ name: 'A', type: 'Int' }] }],
    }),
    /duplicate struct name "Shared" is used by both structs and saveStructs/,
  )
  assert.throws(
    () => normalizeVariables({
      defs: [{ entityType: 'Level', name: 'X', type: 'Struct', struct: 'Missing' }],
    }),
    /unknown base struct "Missing"/,
  )
  assert.throws(
    () => normalizeVariables({
      saveStructs: [{ name: 'Row', fields: [{ name: 'Gold', type: 'Int' }] }],
      defs: [{ entityType: 'Level', name: 'X', type: 'Struct', struct: 'Row' }],
    }),
    /"Row" is a save struct; base variables can only reference variables\.structs/,
  )
  assert.throws(
    () => normalizeVariables({
      structs: [{ name: 'Item', fields: [{ name: 'Count', type: 'Int' }] }],
      saveTemplates: [{ index: 1, entries: [{ index: 1, struct: 'Item', maxRows: 1 }] }],
    }),
    /"Item" is a base struct; save entries can only reference variables\.saveStructs/,
  )
})

test('named struct cycles and excessive nesting fail', () => {
  assert.throws(
    () => normalizeVariables({
      structs: [
        { name: 'A', fields: [{ name: 'b', type: 'Struct', struct: 'B' }] },
        { name: 'B', fields: [{ name: 'a', type: 'Struct', struct: 'A' }] },
      ],
      defs: [{ entityType: 'Level', name: 'X', type: 'Struct', struct: 'A' }],
    }),
    /circular type declaration \(A -> B -> A\)/,
  )

  const structs = []
  for (let index = 0; index < 18; index += 1) {
    structs.push({
      name: `S${index}`,
      fields: [{ name: 'Next', type: 'Struct', struct: `S${index + 1}` }],
    })
  }
  structs.push({ name: 'S18', fields: [{ name: 'Value', type: 'Int' }] })
  assert.throws(() => normalizeVariables({ structs: structs.toReversed() }), /nesting exceeds 16 levels/)
  assert.throws(
    () => normalizeVariables({
      structs,
      defs: [{ entityType: 'Level', name: 'X', type: 'Struct', struct: 'S0' }],
    }),
    /nesting exceeds 16 levels/,
  )
})

test('struct counts and member counts are bounded', () => {
  const tooMany = Array.from({ length: 1000 }, (_, index) => ({
    name: `S${index}`,
    fields: [{ name: 'Value', type: 'Int' }],
  }))
  assert.throws(
    () => normalizeVariables({ structs: tooMany }),
    /at most 999 structs/,
  )

  const fiftyOne = Array.from({ length: 51 }, (_, index) => ({ name: `F${index}`, type: 'Int' }))
  for (const fields of [[], fiftyOne]) {
    assert.throws(() => normalizeVariables({ structs: [{ name: 'Row', fields }] }),
      /contain 1-50 fields/, `${fields.length} fields`)
  }
})

test('unreferenced struct definitions are still validated', () => {
  const canonical = normalizeVariables({
    structs: [{ name: 'Unused', fields: [{ name: 'Value', type: 'Int' }] }],
  })
  assert.deepEqual(canonical.structs.map(item => item.name), ['Unused'])

  assert.throws(
    () => normalizeVariables({
      structs: [{
        name: 'Unused',
        fields: [{ name: 'Value', type: 'Int' }, { name: 'Value', type: 'String' }],
      }],
    }),
    /duplicate field "Value"/,
  )
})

test('struct edits update resolved defaults while preserved explicit values win', () => {
  const first = normalizeVariables({
    structs: [{
      name: 'S',
      fields: [
        { name: 'A', type: 'Int', default: 1 },
        { name: 'B', type: 'Int', default: 2 },
      ],
    }],
    defs: [{
      entityType: 'Level', name: 'V', type: 'Struct', struct: 'S',
      default: { A: 9, B: 4 },
    }],
  })
  assert.deepEqual(first.defs[0].default, { A: 9, B: 4 })

  const changedDefaults = structuredClone(first)
  changedDefaults.structs[0].fields[0].default = 5
  changedDefaults.structs[0].fields[1].default = 6
  assert.deepEqual(
    resolveVariables(changedDefaults).defs[0].default,
    { A: 9, B: 4 },
  )

  const removed = structuredClone(first)
  removed.structs[0].fields = [
    { name: 'B', type: 'Int', default: 2 },
    { name: 'C', type: 'Int', default: 3 },
  ]
  const canonical = normalizeVariables(removed)
  assert.deepEqual(canonical.defs[0].default, { B: 4 })
  assert.deepEqual(
    resolveVariables(canonical).defs[0].default,
    { B: 4, C: 3 },
  )

  const added = structuredClone(canonical)
  added.structs[0].fields.push({ name: 'D', type: 'Int', default: 7 })
  assert.deepEqual(
    resolveVariables(added).defs[0].default,
    { B: 4, C: 3, D: 7 },
  )
})

test('dict values can reference named base structs and resolve their defaults', () => {
  const input = {
    defs: [{
      entityType: 'Level',
      name: 'Rates',
      type: 'Dict',
      keyType: 'String',
      valueType: 'Struct',
      struct: 'Rate',
      fields: [{ name: 'Value', type: 'Float' }],
      default: { gold: {} },
    }],
  }
  const canonical = normalizeVariables(input)
  assert.equal(canonical.defs[0].fields, undefined)
  assert.deepEqual(canonical.structs, [{
    name: 'Rate',
    fields: [{ name: 'Value', type: 'Float', default: 0 }],
  }])
  assert.deepEqual(canonical.defs[0].default, { gold: {} })
  assert.deepEqual(resolveVariables(canonical).defs[0].default, { gold: { Value: 0 } })
})

test('expanded templates remain usable by estimate and byte-check exports', () => {
  const resolved = resolveVariables({ saveTemplates: [validTemplate()] })
  const template = resolved.saveTemplates[0]
  assert.equal(estimateTemplateBytes(template), 336)
  assert.equal(checkSaveBytes(template, { '1_chip_1': [{ Gold: 4, Items: [1, 2] }] }), 20)
})

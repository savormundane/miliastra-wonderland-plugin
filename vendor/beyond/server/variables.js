/**
 * Authoritative custom-variable and in-level save schema for the simulator.
 *
 * Pure ESM with no Node-only imports, so the browser editor can import it
 * directly. It validates declarations and values; it does not execute games.
 *
 * Type families
 * - 23 declarable types: 10 scalars, 10 lists, Struct, StructList, Dict.
 * - 18 in-level save field types: 9 scalars + 9 lists (no Entity, Struct, Dict).
 * - 7 dictionary key types.
 *
 * Struct definitions are named. `structs` holds reusable base structs used by
 * variables and nested fields; `saveStructs` holds the 18-field structs used by
 * save template entries. `normalizeVariables` produces the persisted authoring
 * form (references only); `resolveVariables` expands `fields` and defaults for
 * the runtime.
 *
 * Save-size estimates intentionally use a simulator policy instead of a
 * platform formula. Widths are listed here so a reviewer can audit them:
 * Int/Float/Faction 4 bytes, Bool 1, Vector3 12, Guid/PrefabId/ConfigId 8,
 * String 4-byte length prefix + UTF-8 bytes (1000-byte max), every list a
 * 4-byte count plus elements (at most 1000 elements, including save rows),
 * every struct row 4 bytes of overhead.
 */

export const VAR_TYPES = Object.freeze([
  'Int', 'Float', 'String', 'Bool', 'Vector3', 'Entity', 'Guid', 'PrefabId', 'ConfigId',
  'IntList', 'FloatList', 'StringList', 'BoolList', 'Vector3List',
  'EntityList', 'GuidList', 'PrefabIdList', 'ConfigIdList',
  'Dict', 'Struct',
  'Faction', 'FactionList', 'StructList',
  'PlayerCredential', 'PlayerCredentialList',
])

export const SAVE_FIELD_TYPES = Object.freeze([
  'String', 'Int', 'Float', 'Bool', 'Vector3', 'Guid', 'PrefabId', 'ConfigId', 'Faction',
  'StringList', 'IntList', 'FloatList', 'BoolList', 'Vector3List',
  'GuidList', 'PrefabIdList', 'ConfigIdList', 'FactionList',
])

export const DICT_KEY_TYPES = Object.freeze([
  'Entity', 'Guid', 'Int', 'String', 'Faction', 'PrefabId', 'ConfigId', 'PlayerCredential',
])

export const SAVE_BYTE_BUDGET = 10000
export const MIRROR_VARIABLE_NAME = '2_mirror_1'

/**
 * Shared item cap for every list: ordinary list variables, nested StructList
 * values, save-field lists, and in-level save entries (`maxRows`).
 */
export const MAX_LIST_LENGTH = 1000

const INT_MIN = -2147483648
const INT_MAX = 2147483647
const FLOAT32_MAX = 3.4028234663852886e38
const MAX_STRING_BYTES = 1000
const MAX_VARIABLES_PER_ENTITY = 500
const MAX_TEMPLATES = 10
const MAX_FIELDS_PER_STRUCT = 50
const MAX_STRUCTS = 999
const MAX_TYPE_DEPTH = 16

const STRING_LENGTH_BYTES = 4
const LIST_LENGTH_BYTES = 4
const STRUCT_ROW_OVERHEAD = 4

const LIST_BASE_TYPES = new Map(VAR_TYPES.filter(type => type.endsWith('List')).map(type => [type, type.slice(0, -4)]))

const VAR_TYPE_SET = new Set(VAR_TYPES)
const SAVE_FIELD_TYPE_SET = new Set(SAVE_FIELD_TYPES)
const DICT_KEY_TYPE_SET = new Set(DICT_KEY_TYPES)
const FIXED_WIDTHS = Object.freeze({
  Int: 4,
  Float: 4,
  Faction: 4,
  Bool: 1,
  Vector3: 12,
  Guid: 8,
  PrefabId: 8,
  ConfigId: 8,
})

const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key)

function isPlainObject(value) {
  if (value === null || typeof value !== 'object' || Array.isArray(value)) return false
  const proto = Object.getPrototypeOf(value)
  return proto === Object.prototype || proto === null
}

function assertSafeKey(key, path) {
  if (key === '__proto__' || key === 'constructor' || key === 'prototype') {
    throw new Error(`${path}: unsafe key "${key}" is not allowed`)
  }
}

function cloneJson(value) {
  if (Array.isArray(value)) return value.map(cloneJson)
  if (isPlainObject(value)) {
    const out = {}
    for (const key of Object.keys(value)) {
      assertSafeKey(key, 'value')
      out[key] = cloneJson(value[key])
    }
    return out
  }
  return value
}

const encoder = new TextEncoder()
const utf8ByteLength = text => encoder.encode(text).byteLength

function requirePlainObject(value, path) {
  if (!isPlainObject(value)) throw new Error(`${path} must be an object`)
  return value
}

function requireNonEmptyString(value, path, maxLength = Infinity) {
  if (typeof value !== 'string' || value.trim() === '') {
    throw new Error(`${path} must be a non-empty string`)
  }
  if (value.length > maxLength) throw new Error(`${path} must be at most ${maxLength} characters`)
  return value
}

function requireIntegerInRange(value, path, min, max) {
  if (typeof value !== 'number' || !Number.isInteger(value) || value < min || value > max) {
    throw new Error(`${path} must be an integer ${min}-${max}`)
  }
  return value
}

function requireInt32(value, path) {
  if (typeof value === 'bigint') {
    if (value < BigInt(INT_MIN) || value > BigInt(INT_MAX)) {
      throw new Error(`${path} must fit a signed 32-bit integer`)
    }
    return Number(value)
  }
  if (typeof value !== 'number' || !Number.isInteger(value) || value < INT_MIN || value > INT_MAX) {
    throw new Error(`${path} must be a signed 32-bit integer`)
  }
  return value
}

function requireFloat(value, path) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error(`${path} must be a finite number`)
  }
  if (Math.abs(value) > FLOAT32_MAX) throw new Error(`${path} must fit a single-precision float`)
  return value
}

function requireNumericId(value, path) {
  let number
  if (typeof value === 'bigint') {
    if (value < 0n || value > BigInt(Number.MAX_SAFE_INTEGER)) {
      throw new Error(`${path} must be a legal non-negative numeric id`)
    }
    number = Number(value)
  } else if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0) {
    number = value
  } else {
    throw new Error(`${path} must be a legal non-negative numeric id`)
  }
  return number
}

function requireStringValue(value, path) {
  if (typeof value !== 'string') throw new Error(`${path} must be a string`)
  const bytes = utf8ByteLength(value)
  if (bytes > MAX_STRING_BYTES) {
    throw new Error(`${path} exceeds ${MAX_STRING_BYTES} UTF-8 bytes (got ${bytes})`)
  }
  return value
}

export function defaultForType(type) {
  switch (type) {
    case 'PlayerCredential':
    case 'String': return ''
    case 'Int': return 0
    case 'Float': return 0
    case 'Bool': return false
    case 'Vector3': return { x: 0, y: 0, z: 0 }
    case 'Entity':
    case 'Guid':
    case 'PrefabId':
    case 'ConfigId':
    case 'Faction':
      return 0
    case 'Struct':
    case 'Dict':
      return {}
    default:
      if (LIST_BASE_TYPES.has(type)) return []
      throw new Error(`unsupported variable type: ${type}`)
  }
}

function coarseTypeLabel(value) {
  if (value === null) return 'null'
  if (Array.isArray(value)) return 'array'
  if (typeof value === 'string') return 'string'
  if (typeof value === 'boolean') return 'boolean'
  if (typeof value === 'number') return 'number'
  if (typeof value === 'bigint') return 'bigint'
  if (typeof value === 'object') return 'object'
  return typeof value
}

function normalizeFieldList(rawFields, path, context) {
  if (!Array.isArray(rawFields)) throw new Error(`${path} must be an array`)
  if (rawFields.length < 1 || rawFields.length > MAX_FIELDS_PER_STRUCT) {
    throw new Error(`${path} must contain 1-${MAX_FIELDS_PER_STRUCT} fields`)
  }
  const seen = new Set()
  const fields = []
  for (let index = 0; index < rawFields.length; index += 1) {
    const fieldPath = `${path}[${index}]`
    const raw = requirePlainObject(rawFields[index], fieldPath)
    const name = requireNonEmptyString(raw.name, `${fieldPath}.name`, 256)
    assertSafeKey(name, `${fieldPath}.name`)
    if (seen.has(name)) throw new Error(`${fieldPath}.name: duplicate field "${name}"`)
    seen.add(name)
    const declaration = normalizeDeclaration(raw, fieldPath, {
      ...context,
      depth: context.depth + 1,
    })
    fields.push({ name, ...declaration })
  }
  return fields
}

function finishDeclaration(declaration, raw, path) {
  const rawDefault = hasOwn(raw, 'default') ? raw.default : defaultForType(declaration.type)
  declaration.default = coerceValue(declaration, rawDefault, `${path}.default`)
  return declaration
}

function normalizeDeclaration(rawInput, path, context) {
  const raw = typeof rawInput === 'string' ? { type: rawInput } : rawInput
  requirePlainObject(raw, path)
  if (context.depth > MAX_TYPE_DEPTH) {
    throw new Error(`${path}: type nesting exceeds ${MAX_TYPE_DEPTH} levels`)
  }
  if (context.stack.has(raw)) throw new Error(`${path}: circular type declaration is not allowed`)
  context.stack.add(raw)
  try {
    const type = raw.type
    if (typeof type !== 'string') throw new Error(`${path}.type must be a string`)

    if (context.saveField) {
      if (!SAVE_FIELD_TYPE_SET.has(type)) {
        throw new Error(`${path}.type: "${type}" is not an in-level save field type`)
      }
      const declaration = { type }
      if (LIST_BASE_TYPES.has(type)) {
        if (!hasOwn(raw, 'maxLength')) {
          throw new Error(`${path}.maxLength is required for list field ${type}`)
        }
        declaration.maxLength = requireIntegerInRange(
          raw.maxLength,
          `${path}.maxLength`,
          1,
          MAX_LIST_LENGTH,
        )
      }
      const field = finishDeclaration(declaration, raw, path)
      if (field.maxLength && field.default.length > field.maxLength) {
        throw new Error(`${path}.default: 初始列表超过 maxLength ${field.maxLength}`)
      }
      return field
    }

    if (!VAR_TYPE_SET.has(type)) throw new Error(`${path}.type: unsupported custom variable type "${type}"`)
    if (type === 'Dict' && context.inDictValue) {
      throw new Error(`${path}: a dictionary cannot contain another dictionary`)
    }

    const declaration = { type }
    if (type === 'Struct' || type === 'StructList') {
      declaration.struct = requireNonEmptyString(raw.struct, `${path}.struct`, 128)
      declaration.fields = normalizeFieldList(raw.fields, `${path}.fields`, context)
    } else if (type === 'Dict') {
      if (!DICT_KEY_TYPE_SET.has(raw.keyType)) {
        throw new Error(`${path}.keyType must be one of ${DICT_KEY_TYPES.join(', ')}`)
      }
      if (!VAR_TYPE_SET.has(raw.valueType) || raw.valueType === 'Dict') {
        throw new Error(`${path}.valueType must be a non-dictionary custom variable type`)
      }
      declaration.keyType = raw.keyType
      declaration.valueType = raw.valueType
      if (raw.valueType === 'Struct' || raw.valueType === 'StructList') {
        declaration.struct = requireNonEmptyString(raw.struct, `${path}.struct`, 128)
        declaration.fields = normalizeFieldList(raw.fields, `${path}.fields`, {
          ...context,
          inDictValue: true,
        })
      } else if (hasOwn(raw, 'struct') || hasOwn(raw, 'fields')) {
        throw new Error(`${path}.struct/fields are only allowed when valueType is Struct or StructList`)
      }
    }
    return finishDeclaration(declaration, raw, path)
  } finally {
    context.stack.delete(raw)
  }
}

function elementSchema(schema) {
  if (schema.type === 'StructList') {
    return { type: 'Struct', struct: schema.struct, fields: schema.fields }
  }
  const base = LIST_BASE_TYPES.get(schema.type)
  if (!base) throw new Error(`not a list type: ${schema.type}`)
  return { type: base }
}

export function dictValueSchema(schema) {
  const type = schema.valueType
  if (type === 'Struct' || type === 'StructList') {
    return { type, struct: schema.struct, fields: schema.fields }
  }
  return { type }
}

function coerceStruct(schema, value, path) {
  if (!isPlainObject(value)) throw new Error(`${path} must be an object (${schema.struct || 'struct'})`)
  const fields = schema.fields || []
  const known = new Set(fields.map((field) => field.name))
  for (const key of Object.keys(value)) {
    assertSafeKey(key, path)
    if (!known.has(key)) throw new Error(`${path}.${key}: unknown field for ${schema.struct || 'struct'}`)
  }
  const out = {}
  for (const field of fields) {
    out[field.name] = hasOwn(value, field.name)
      ? coerceValue(field, value[field.name], `${path}.${field.name}`)
      : cloneJson(field.default)
  }
  return out
}

function validateDictKey(keyType, key, path) {
  if (keyType === 'String' || keyType === 'PlayerCredential') {
    const bytes = utf8ByteLength(key)
    if (bytes > MAX_STRING_BYTES) {
      throw new Error(`${path}: dictionary key exceeds ${MAX_STRING_BYTES} UTF-8 bytes (got ${bytes})`)
    }
    return
  }
  if (keyType === 'Int') {
    if (!/^(?:0|-?[1-9]\d*)$/.test(key)) {
      throw new Error(`${path}: dictionary key "${key}" is not a canonical Int string`)
    }
    const number = Number(key)
    if (!Number.isInteger(number) || number < INT_MIN || number > INT_MAX) {
      throw new Error(`${path}: dictionary key "${key}" is outside Int32 range`)
    }
    return
  }
  if (!/^(?:0|[1-9]\d*)$/.test(key)) {
    throw new Error(`${path}: dictionary key "${key}" must be a non-negative integer string`)
  }
  const number = Number(key)
  if (!Number.isSafeInteger(number)) {
    throw new Error(`${path}: dictionary key "${key}" is not a safe integer`)
  }
}

export function dictionaryKey(schema, key, path) {
  if (schema?.type !== 'Dict') throw new Error(`${path}: expected a declared dictionary`)
  if (typeof key !== 'string' && !(!['String', 'PlayerCredential'].includes(schema.keyType) && Number.isSafeInteger(key))) {
    throw new Error(`${path}: invalid ${schema.keyType} dictionary key`)
  }
  const text = String(key)
  assertSafeKey(text, path)
  validateDictKey(schema.keyType, text, path)
  return text
}

function coerceDict(schema, value, path) {
  if (!isPlainObject(value)) throw new Error(`${path} must be an object (dictionary)`)
  const out = {}
  const valueSchema = dictValueSchema(schema)
  for (const key of Object.keys(value)) {
    const entryPath = `${path}[${JSON.stringify(key)}]`
    dictionaryKey(schema, key, entryPath)
    out[key] = coerceValue(valueSchema, value[key], entryPath)
  }
  return out
}

function coerceValue(schema, value, path) {
  const type = schema.type
  if (type === 'String' || type === 'PlayerCredential') return requireStringValue(value, path)
  if (type === 'Int') return requireInt32(value, path)
  if (type === 'Float') return requireFloat(value, path)
  if (type === 'Bool') {
    if (typeof value !== 'boolean') throw new Error(`${path} must be a boolean`)
    return value
  }
  if (type === 'Entity' || type === 'Guid' || type === 'PrefabId' || type === 'ConfigId' || type === 'Faction') {
    return requireNumericId(value, path)
  }
  if (type === 'Vector3') {
    if (!isPlainObject(value)) throw new Error(`${path} must be a Vector3 object`)
    for (const key of Object.keys(value)) {
      assertSafeKey(key, path)
      if (key !== 'x' && key !== 'y' && key !== 'z') {
        throw new Error(`${path}.${key}: unknown Vector3 component`)
      }
    }
    const out = { x: 0, y: 0, z: 0 }
    for (const axis of ['x', 'y', 'z']) {
      if (hasOwn(value, axis)) out[axis] = requireFloat(value[axis], `${path}.${axis}`)
    }
    return out
  }
  if (type === 'Struct') return coerceStruct(schema, value, path)
  if (type === 'Dict') return coerceDict(schema, value, path)
  if (LIST_BASE_TYPES.has(type)) {
    if (!Array.isArray(value)) throw new Error(`${path} must be an array (${type})`)
    if (value.length > MAX_LIST_LENGTH) {
      throw new Error(`${path} exceeds ${MAX_LIST_LENGTH} list elements (got ${value.length})`)
    }
    const inner = elementSchema(schema)
    const out = []
    for (let index = 0; index < value.length; index += 1) {
      out.push(coerceValue(inner, value[index], `${path}[${index}]`))
    }
    return out
  }
  throw new Error(`${path}: unsupported type "${type}" (${coarseTypeLabel(value)})`)
}

function normalizeSaveEntry(raw, path) {
  requirePlainObject(raw, path)
  const struct = requireNonEmptyString(raw.struct, `${path}.struct`, 128)
  const maxRows = requireIntegerInRange(raw.maxRows, `${path}.maxRows`, 1, MAX_LIST_LENGTH)
  const fields = normalizeFieldList(raw.fields, `${path}.fields`, {
    saveField: true,
    inDictValue: false,
    depth: 0,
    stack: new WeakSet(),
  })
  return { struct, maxRows, fields }
}

function requireSaveIndex(index, path) {
  if (index !== 1) throw new Error(`${path}: 局内存档列表的序号固定为 1，行数由 maxRows 指定`)
}

// Keep the archive's entries array, but the one binding describes every row.
function normalizeSaveTemplate(raw, path, normalizeEntry) {
  requirePlainObject(raw, path)
  const index = requireIntegerInRange(raw.index, `${path}.index`, 1, MAX_TEMPLATES)
  const name = raw.name === undefined
    ? `Template ${index}`
    : requireNonEmptyString(raw.name, `${path}.name`, 128)
  if (!Array.isArray(raw.entries)) throw new Error(`${path}.entries must be an array`)
  if (raw.entries.length > 1) throw new Error(`${path}.entries: 局内存档模板只能绑定一个局内存档结构体，多行请设置 maxRows`)
  if (!raw.entries.length) return { index, name, entries: [] }
  const entryPath = `${path}.entries[0]`
  const entry = requirePlainObject(raw.entries[0], entryPath)
  requireSaveIndex(entry.index, `${entryPath}.index`)
  return { index, name, entries: [{ index: 1, ...normalizeEntry(entry, entryPath) }] }
}

function normalizeTemplateInput(template, path = 'template') {
  return normalizeSaveTemplate(template, path, normalizeSaveEntry)
}

function deepEqualJson(left, right) {
  if (left === right) return true
  if (Array.isArray(left) || Array.isArray(right)) {
    if (!Array.isArray(left) || !Array.isArray(right) || left.length !== right.length) return false
    return left.every((item, index) => deepEqualJson(item, right[index]))
  }
  if (isPlainObject(left) || isPlainObject(right)) {
    if (!isPlainObject(left) || !isPlainObject(right)) return false
    const leftKeys = Object.keys(left)
    const rightKeys = Object.keys(right)
    if (leftKeys.length !== rightKeys.length) return false
    return leftKeys.every(key => hasOwn(right, key) && deepEqualJson(left[key], right[key]))
  }
  return false
}

function declarationStructName(raw, kind) {
  if (!isPlainObject(raw)) return undefined
  let value
  if (kind === 'save') {
    value = raw.struct
  } else if (raw.type === 'Struct' || raw.type === 'StructList') {
    value = raw.struct
  } else if (raw.type === 'Dict' && (raw.valueType === 'Struct' || raw.valueType === 'StructList')) {
    value = raw.struct
  }
  return typeof value === 'string' && value.trim() !== '' ? value : undefined
}

/**
 * Collect named struct definitions from the explicit registries and from old
 * inline `fields`. Occurrences are kept so conflicting definitions fail later
 * instead of silently overwriting each other.
 */
function collectStructRegistry(raw) {
  const base = new Map()
  const save = new Map()
  const seenBase = new WeakSet()
  const seenSave = new WeakSet()

  function add(map, name, fields, fieldsPath) {
    let entry = map.get(name)
    if (!entry) {
      entry = { name, occurrences: [] }
      map.set(name, entry)
    }
    if (!entry.occurrences.some(occurrence => occurrence.fields === fields)) {
      entry.occurrences.push({ fields, fieldsPath })
    }
  }

  function walkBase(declaration, path, depth) {
    if (!isPlainObject(declaration) || seenBase.has(declaration)) return
    seenBase.add(declaration)
    if (depth > MAX_TYPE_DEPTH + 1) return
    const name = declarationStructName(declaration, 'base')
    if (name === undefined || !hasOwn(declaration, 'fields')) return
    if (name.length > 128) throw new Error(`${path}.struct must be at most 128 characters`)
    assertSafeKey(name, `${path}.struct`)
    add(base, name, declaration.fields, `${path}.fields`)
    if (Array.isArray(declaration.fields)) {
      declaration.fields.forEach((field, index) => {
        walkBase(field, `${path}.fields[${index}]`, depth + 1)
      })
    }
  }

  function walkSave(declaration, path, depth) {
    if (!isPlainObject(declaration) || seenSave.has(declaration)) return
    seenSave.add(declaration)
    if (depth > MAX_TYPE_DEPTH + 1) return
    const name = declarationStructName(declaration, 'save')
    if (name === undefined || !hasOwn(declaration, 'fields')) return
    if (name.length > 128) throw new Error(`${path}.struct must be at most 128 characters`)
    assertSafeKey(name, `${path}.struct`)
    add(save, name, declaration.fields, `${path}.fields`)
  }

  function addRegistryDefinition(map, kind, definition, path) {
    const object = requirePlainObject(definition, path)
    const name = requireNonEmptyString(object.name, `${path}.name`, 128)
    assertSafeKey(name, `${path}.name`)
    add(map, name, object.fields, `${path}.fields`)
    if (!Array.isArray(object.fields)) return
    object.fields.forEach((field, index) => {
      if (kind === 'base') walkBase(field, `${path}.fields[${index}]`, 1)
      else walkSave(field, `${path}.fields[${index}]`, 1)
    })
  }

  const rawStructs = raw.structs === undefined ? [] : raw.structs
  if (!Array.isArray(rawStructs)) throw new Error('variables.structs must be an array')
  for (let index = 0; index < rawStructs.length; index += 1) {
    addRegistryDefinition(base, 'base', rawStructs[index], `variables.structs[${index}]`)
  }

  const rawSaveStructs = raw.saveStructs === undefined ? [] : raw.saveStructs
  if (!Array.isArray(rawSaveStructs)) throw new Error('variables.saveStructs must be an array')
  for (let index = 0; index < rawSaveStructs.length; index += 1) {
    addRegistryDefinition(save, 'save', rawSaveStructs[index], `variables.saveStructs[${index}]`)
  }

  const rawDefs = raw.defs === undefined ? [] : raw.defs
  if (!Array.isArray(rawDefs)) throw new Error('variables.defs must be an array')
  for (let index = 0; index < rawDefs.length; index += 1) {
    walkBase(rawDefs[index], `variables.defs[${index}]`, 0)
  }

  const rawTemplates = raw.saveTemplates === undefined ? [] : raw.saveTemplates
  if (!Array.isArray(rawTemplates)) throw new Error('variables.saveTemplates must be an array')
  for (let index = 0; index < rawTemplates.length; index += 1) {
    const template = rawTemplates[index]
    if (!isPlainObject(template) || !Array.isArray(template.entries)) continue
    template.entries.forEach((entry, entryIndex) => {
      walkSave(entry, `variables.saveTemplates[${index}].entries[${entryIndex}]`, 0)
    })
  }

  for (const name of base.keys()) {
    if (save.has(name)) {
      throw new Error(`variables: duplicate struct name "${name}" is used by both structs and saveStructs`)
    }
  }
  if (base.size + save.size > MAX_STRUCTS) {
    throw new Error(`variables: at most ${MAX_STRUCTS} structs across structs and saveStructs`)
  }
  return { base, save }
}

function createCanonicalNormalizer(registry) {
  const baseCache = new Map()
  const baseStack = []
  const saveCache = new Map()

  function ensureBaseReference(name, path) {
    if (registry.base.has(name)) return
    if (registry.save.has(name)) {
      throw new Error(`${path}.struct: "${name}" is a save struct; base variables can only reference variables.structs`)
    }
    throw new Error(`${path}.struct: unknown base struct "${name}"`)
  }

  function ensureSaveReference(name, path) {
    if (registry.save.has(name)) return
    if (registry.base.has(name)) {
      throw new Error(`${path}.struct: "${name}" is a base struct; save entries can only reference variables.saveStructs`)
    }
    throw new Error(`${path}.struct: unknown save struct "${name}"`)
  }

  function normalizeStructOccurrences(map, name, kind, depth, inDict) {
    const entry = map.get(name)
    if (!entry) throw new Error(`unknown ${kind} struct "${name}"`)
    const normalized = entry.occurrences.map(occurrence => (
      normalizeNamedFieldList(occurrence.fields, occurrence.fieldsPath, kind, depth + 1, inDict)
    ))
    const first = normalized[0]
    for (let index = 1; index < normalized.length; index += 1) {
      if (!deepEqualJson(first, normalized[index])) {
        throw new Error(
          `${entry.occurrences[index].fieldsPath}: struct "${name}" has a conflicting definition (duplicate name with different fields)`,
        )
      }
    }
    return first
  }

  function baseFieldsFor(name, path, depth, inDict) {
    const key = `${name}\u0000${inDict ? 1 : 0}`
    // A shallow validation cannot prove that the same type fits deeper in a tree.
    const cacheKey = `${key}\u0000${depth}`
    if (baseCache.has(cacheKey)) return baseCache.get(cacheKey)
    if (depth > MAX_TYPE_DEPTH) {
      throw new Error(`${path}: type nesting exceeds ${MAX_TYPE_DEPTH} levels`)
    }
    const cycleStart = baseStack.indexOf(key)
    if (cycleStart !== -1) {
      const cycle = baseStack.slice(cycleStart).concat(key)
        .map(item => item.split('\u0000')[0])
      throw new Error(`${path}: circular type declaration (${cycle.join(' -> ')})`)
    }
    baseStack.push(key)
    try {
      const fields = normalizeStructOccurrences(registry.base, name, 'base', depth, inDict)
      baseCache.set(cacheKey, fields)
      return fields
    } finally {
      baseStack.pop()
    }
  }

  function saveFieldsFor(name, path = `saveStructs.${name}`) {
    if (saveCache.has(name)) return saveCache.get(name)
    const fields = normalizeStructOccurrences(registry.save, name, 'save', 0, false)
    saveCache.set(name, fields)
    return fields
  }

  function normalizeNamedFieldList(rawFields, path, kind, depth, inDict) {
    if (!Array.isArray(rawFields)) throw new Error(`${path} must be an array`)
    if (rawFields.length < 1 || rawFields.length > MAX_FIELDS_PER_STRUCT) {
      throw new Error(`${path} must contain 1-${MAX_FIELDS_PER_STRUCT} fields`)
    }
    const seen = new Set()
    const fields = []
    for (let index = 0; index < rawFields.length; index += 1) {
      const fieldPath = `${path}[${index}]`
      const raw = requirePlainObject(rawFields[index], fieldPath)
      const name = requireNonEmptyString(raw.name, `${fieldPath}.name`, 256)
      assertSafeKey(name, `${fieldPath}.name`)
      if (seen.has(name)) throw new Error(`${fieldPath}.name: duplicate field "${name}"`)
      seen.add(name)
      const declaration = normalizeNamedDeclaration(raw, fieldPath, kind, depth, inDict)
      fields.push({ name, ...declaration })
    }
    return fields
  }

  function normalizeNamedDeclaration(rawInput, path, kind, depth, inDict) {
    const raw = typeof rawInput === 'string' ? { type: rawInput } : rawInput
    requirePlainObject(raw, path)
    if (depth > MAX_TYPE_DEPTH) {
      throw new Error(`${path}: type nesting exceeds ${MAX_TYPE_DEPTH} levels`)
    }
    const type = raw.type
    if (typeof type !== 'string') throw new Error(`${path}.type must be a string`)

    if (kind === 'save') {
      if (!SAVE_FIELD_TYPE_SET.has(type)) {
        throw new Error(`${path}.type: "${type}" is not an in-level save field type`)
      }
      const declaration = { type }
      if (LIST_BASE_TYPES.has(type)) {
        if (!hasOwn(raw, 'maxLength')) {
          throw new Error(`${path}.maxLength is required for list field ${type}`)
        }
        declaration.maxLength = requireIntegerInRange(
          raw.maxLength,
          `${path}.maxLength`,
          1,
          MAX_LIST_LENGTH,
        )
      }
      const rawDefault = hasOwn(raw, 'default') ? raw.default : defaultForType(type)
      declaration.default = coerceValue(declaration, rawDefault, `${path}.default`)
      if (declaration.maxLength && declaration.default.length > declaration.maxLength) {
        throw new Error(`${path}.default: 初始列表超过 maxLength ${declaration.maxLength}`)
      }
      return declaration
    }

    if (!VAR_TYPE_SET.has(type)) throw new Error(`${path}.type: unsupported custom variable type "${type}"`)
    if (type === 'Dict' && inDict) {
      throw new Error(`${path}: a dictionary cannot contain another dictionary`)
    }

    const declaration = { type }
    const rawDefault = hasOwn(raw, 'default') ? raw.default : defaultForType(type)
    if (type === 'Struct' || type === 'StructList') {
      const struct = requireNonEmptyString(raw.struct, `${path}.struct`, 128)
      assertSafeKey(struct, `${path}.struct`)
      ensureBaseReference(struct, path)
      const fields = baseFieldsFor(struct, path, depth, inDict)
      declaration.struct = struct
      declaration.default = compactDefault(
        { type, struct, fields },
        rawDefault,
        `${path}.default`,
        depth,
        inDict,
      )
    } else if (type === 'Dict') {
      if (!DICT_KEY_TYPE_SET.has(raw.keyType)) {
        throw new Error(`${path}.keyType must be one of ${DICT_KEY_TYPES.join(', ')}`)
      }
      if (!VAR_TYPE_SET.has(raw.valueType) || raw.valueType === 'Dict') {
        throw new Error(`${path}.valueType must be a non-dictionary custom variable type`)
      }
      declaration.keyType = raw.keyType
      declaration.valueType = raw.valueType
      if (raw.valueType === 'Struct' || raw.valueType === 'StructList') {
        const struct = requireNonEmptyString(raw.struct, `${path}.struct`, 128)
        assertSafeKey(struct, `${path}.struct`)
        ensureBaseReference(struct, path)
        const fields = baseFieldsFor(struct, path, depth, true)
        declaration.struct = struct
        declaration.default = compactDefault(
          { type: 'Dict', keyType: raw.keyType, valueType: raw.valueType, struct, fields },
          rawDefault,
          `${path}.default`,
          depth,
          true,
        )
      } else {
        if (hasOwn(raw, 'struct') || hasOwn(raw, 'fields')) {
          throw new Error(`${path}.struct/fields are only allowed when valueType is Struct or StructList`)
        }
        declaration.default = coerceValue(
          { type: 'Dict', keyType: raw.keyType, valueType: raw.valueType },
          rawDefault,
          `${path}.default`,
        )
      }
    } else {
      declaration.default = coerceValue({ type }, rawDefault, `${path}.default`)
    }
    return declaration
  }

  function compactDefault(schema, value, path, depth, inDict) {
    if (depth > MAX_TYPE_DEPTH) {
      throw new Error(`${path}: type nesting exceeds ${MAX_TYPE_DEPTH} levels`)
    }
    if (schema.type === 'Struct') {
      const fields = schema.fields || baseFieldsFor(schema.struct, path, depth, inDict)
      return compactStruct(fields, value, path, depth, inDict, schema.struct)
    }
    if (schema.type === 'StructList') {
      const fields = schema.fields || baseFieldsFor(schema.struct, path, depth, inDict)
      if (!Array.isArray(value)) throw new Error(`${path} must be an array (${schema.type})`)
      if (value.length > MAX_LIST_LENGTH) {
        throw new Error(`${path} exceeds ${MAX_LIST_LENGTH} list elements (got ${value.length})`)
      }
      return value.map((item, index) => (
        compactStruct(fields, item, `${path}[${index}]`, depth, inDict, schema.struct)
      ))
    }
    if (schema.type === 'Dict') {
      if (!isPlainObject(value)) throw new Error(`${path} must be an object (dictionary)`)
      const valueIsStruct = schema.valueType === 'Struct' || schema.valueType === 'StructList'
      const fields = valueIsStruct
        ? (schema.fields || baseFieldsFor(schema.struct, path, depth, true))
        : undefined
      const valueSchema = valueIsStruct
        ? { type: schema.valueType, struct: schema.struct, fields }
        : { type: schema.valueType }
      const out = {}
      for (const key of Object.keys(value)) {
        assertSafeKey(key, path)
        const entryPath = `${path}[${JSON.stringify(key)}]`
        validateDictKey(schema.keyType, key, entryPath)
        out[key] = compactDefault(
          valueSchema,
          value[key],
          entryPath,
          depth + 1,
          valueIsStruct ? true : inDict,
        )
      }
      return out
    }
    return coerceValue(schema, value, path)
  }

  function compactStruct(fields, value, path, depth, inDict, structName) {
    if (!isPlainObject(value)) throw new Error(`${path} must be an object (${structName || 'struct'})`)
    const known = new Map(fields.map(field => [field.name, field]))
    const out = {}
    for (const key of Object.keys(value)) {
      assertSafeKey(key, path)
      if (!known.has(key)) continue
      out[key] = compactDefault(known.get(key), value[key], `${path}.${key}`, depth + 1, inDict)
    }
    return out
  }

  function canonicalBaseStructs() {
    const structs = []
    for (const name of registry.base.keys()) {
      structs.push({
        name,
        fields: baseFieldsFor(name, `variables.structs[${structs.length}]`, 0, false),
      })
    }
    return structs
  }

  function canonicalSaveStructs() {
    const saveStructs = []
    for (const name of registry.save.keys()) {
      saveStructs.push({
        name,
        fields: saveFieldsFor(name, `variables.saveStructs[${saveStructs.length}].fields`),
      })
    }
    return saveStructs
  }

  function canonicalSaveTemplate(rawTemplate, path) {
    return normalizeSaveTemplate(rawTemplate, path, (rawEntry, entryPath) => {
      const struct = requireNonEmptyString(rawEntry.struct, `${entryPath}.struct`, 128)
      assertSafeKey(struct, `${entryPath}.struct`)
      const maxRows = requireIntegerInRange(rawEntry.maxRows, `${entryPath}.maxRows`, 1, MAX_LIST_LENGTH)
      ensureSaveReference(struct, entryPath)
      saveFieldsFor(struct, `${entryPath}.fields`)
      return { struct, maxRows }
    })
  }

  return {
    baseFieldsFor,
    saveFieldsFor,
    canonicalBaseStructs,
    canonicalSaveStructs,
    canonicalSaveTemplate,
    normalizeDefinition: (definition, path) => normalizeNamedDeclaration(definition, path, 'base', 0, false),
  }
}

function buildCanonicalVariables(raw) {
  const registry = collectStructRegistry(raw)
  const normalizer = createCanonicalNormalizer(registry)

  const rawDefs = raw.defs === undefined ? [] : raw.defs
  if (!Array.isArray(rawDefs)) throw new Error('variables.defs must be an array')
  const defs = []
  const namesByEntity = { Level: new Set(), PlayerSelf: new Set() }
  for (let index = 0; index < rawDefs.length; index += 1) {
    const path = `variables.defs[${index}]`
    const definition = requirePlainObject(rawDefs[index], path)
    const entityType = definition.entityType
    if (entityType !== 'Level' && entityType !== 'PlayerSelf') {
      throw new Error(`${path}.entityType must be Level or PlayerSelf`)
    }
    const name = requireNonEmptyString(definition.name, `${path}.name`, 256)
    assertSafeKey(name, `${path}.name`)
    if (entityType === 'PlayerSelf') assertCustomPlayerName(name, path)
    if (namesByEntity[entityType].has(name)) {
      throw new Error(`${path}.name: duplicate variable "${name}" on ${entityType}`)
    }
    const normalizedDeclaration = normalizer.normalizeDefinition(definition, path)
    namesByEntity[entityType].add(name)
    if (namesByEntity[entityType].size > MAX_VARIABLES_PER_ENTITY) {
      throw new Error(`${path}: at most ${MAX_VARIABLES_PER_ENTITY} variables per ${entityType}`)
    }
    const { type, default: defaultValue, ...rest } = normalizedDeclaration
    defs.push({ entityType, name, type, default: defaultValue, ...rest })
  }

  const rawTemplates = raw.saveTemplates === undefined ? [] : raw.saveTemplates
  if (!Array.isArray(rawTemplates)) throw new Error('variables.saveTemplates must be an array')
  if (rawTemplates.length > MAX_TEMPLATES) {
    throw new Error(`variables.saveTemplates may contain at most ${MAX_TEMPLATES} templates`)
  }
  const seenTemplates = new Set()
  const saveTemplates = []
  for (let index = 0; index < rawTemplates.length; index += 1) {
    const template = normalizer.canonicalSaveTemplate(rawTemplates[index], `variables.saveTemplates[${index}]`)
    if (seenTemplates.has(template.index)) {
      throw new Error(`variables.saveTemplates[${index}].index: duplicate template index ${template.index}`)
    }
    seenTemplates.add(template.index)
    saveTemplates.push(template)
  }

  const playerNames = namesByEntity.PlayerSelf
  for (const template of saveTemplates) {
    const [entry] = template.entries
    if (!entry) continue
    const fields = normalizer.saveFieldsFor(entry.struct)
    const bytes = fields.reduce((sum, field) => sum + actualFieldBytes(field, field.default), STRUCT_ROW_OVERHEAD)
    const initialBytes = entry.maxRows * bytes
    if (initialBytes > SAVE_BYTE_BUDGET) {
      throw new Error(`模板 ${template.index} 的初始数据占 ${initialBytes} 字节，超过 ${SAVE_BYTE_BUDGET} 字节`)
    }
  }

  let activeTemplateIndex
  if (raw.activeTemplateIndex === undefined || raw.activeTemplateIndex === null) {
    activeTemplateIndex = saveTemplates.length === 0
      ? 0
      : (saveTemplates.some((template) => template.index === 1) ? 1 : saveTemplates[0].index)
  } else {
    activeTemplateIndex = requireIntegerInRange(raw.activeTemplateIndex, 'variables.activeTemplateIndex', 0, MAX_TEMPLATES)
    if (activeTemplateIndex !== 0 && !seenTemplates.has(activeTemplateIndex)) {
      throw new Error(`variables.activeTemplateIndex: no save template with index ${activeTemplateIndex}`)
    }
  }

  const active = saveTemplates.find(template => template.index === activeTemplateIndex)
  if (active?.entries.length && playerNames.size >= MAX_VARIABLES_PER_ENTITY) {
    throw new Error(`玩家变量和启用的局内存档列表合计不能超过 ${MAX_VARIABLES_PER_ENTITY} 个`)
  }
  const saveSlot = raw.saveSlot === undefined
    ? 1
    : requireIntegerInRange(raw.saveSlot, 'variables.saveSlot', 1, 50)

  const structs = normalizer.canonicalBaseStructs()
  const saveStructs = normalizer.canonicalSaveStructs()
  const result = { version: 1 }
  if (structs.length > 0) result.structs = structs
  if (saveStructs.length > 0) result.saveStructs = saveStructs
  result.defs = defs
  result.saveTemplates = saveTemplates
  result.activeTemplateIndex = activeTemplateIndex
  result.saveSlot = saveSlot
  if (raw.projectId !== undefined && raw.projectId !== null) {
    const projectId = requireNonEmptyString(raw.projectId, 'variables.projectId', 64)
    if (!/^[A-Za-z0-9][A-Za-z0-9._-]*$/.test(projectId)) {
      throw new Error('variables.projectId must be a safe identifier (letters, digits, ".", "_", "-")')
    }
    result.projectId = projectId
  }
  return result
}

function expandCanonicalVariables(normalized) {
  const baseDefinitions = new Map((normalized.structs || []).map(item => [item.name, item.fields]))
  const saveDefinitions = new Map((normalized.saveStructs || []).map(item => [item.name, item.fields]))
  const baseCache = new Map()
  const saveCache = new Map()
  const baseStack = []

  function baseFieldsFor(name, path, depth, inDict) {
    const key = `${name}\u0000${inDict ? 1 : 0}`
    if (baseCache.has(key)) return baseCache.get(key)
    if (depth > MAX_TYPE_DEPTH) {
      throw new Error(`${path}: type nesting exceeds ${MAX_TYPE_DEPTH} levels`)
    }
    const cycleStart = baseStack.indexOf(key)
    if (cycleStart !== -1) {
      const cycle = baseStack.slice(cycleStart).concat(key).map(item => item.split('\u0000')[0])
      throw new Error(`${path}: circular type declaration (${cycle.join(' -> ')})`)
    }
    const rawFields = baseDefinitions.get(name)
    if (!rawFields) throw new Error(`${path}.struct: unknown base struct "${name}"`)
    baseStack.push(key)
    try {
      const fields = rawFields.map((field, index) => (
        expandBaseField(field, `${path}[${index}]`, depth, inDict)
      ))
      baseCache.set(key, fields)
      return fields
    } finally {
      baseStack.pop()
    }
  }

  function expandBaseField(field, path, depth, inDict) {
    const rest = {}
    let schema
    if (field.type === 'Struct' || field.type === 'StructList') {
      const fields = baseFieldsFor(field.struct, `${path}.fields`, depth + 1, inDict)
      schema = { type: field.type, struct: field.struct, fields }
      rest.struct = field.struct
      rest.fields = cloneJson(fields)
    } else if (field.type === 'Dict' && (field.valueType === 'Struct' || field.valueType === 'StructList')) {
      const fields = baseFieldsFor(field.struct, `${path}.fields`, depth + 1, true)
      schema = {
        type: 'Dict', keyType: field.keyType, valueType: field.valueType, struct: field.struct, fields,
      }
      rest.keyType = field.keyType
      rest.valueType = field.valueType
      rest.struct = field.struct
      rest.fields = cloneJson(fields)
    } else if (field.type === 'Dict') {
      schema = { type: 'Dict', keyType: field.keyType, valueType: field.valueType }
      rest.keyType = field.keyType
      rest.valueType = field.valueType
    } else {
      schema = { type: field.type }
    }
    const source = field.default === undefined ? defaultForType(field.type) : field.default
    return {
      name: field.name,
      type: field.type,
      ...rest,
      default: coerceValue(schema, source, `${path}.default`),
    }
  }

  function saveFieldsFor(name, path) {
    if (saveCache.has(name)) return saveCache.get(name)
    const rawFields = saveDefinitions.get(name)
    if (!rawFields) throw new Error(`${path}.struct: unknown save struct "${name}"`)
    const fields = rawFields.map((field, index) => {
      const schema = field.maxLength === undefined
        ? { type: field.type }
        : { type: field.type, maxLength: field.maxLength }
      const source = field.default === undefined ? defaultForType(field.type) : field.default
      return {
        name: field.name,
        type: field.type,
        ...(field.maxLength === undefined ? {} : { maxLength: field.maxLength }),
        default: coerceValue(schema, source, `${path}[${index}].default`),
      }
    })
    saveCache.set(name, fields)
    return fields
  }

  const defs = normalized.defs.map((definition, index) => {
    const path = `variables.defs[${index}]`
    const rest = {}
    let schema
    if (definition.type === 'Struct' || definition.type === 'StructList') {
      const fields = baseFieldsFor(definition.struct, `${path}.fields`, 0, false)
      schema = { type: definition.type, struct: definition.struct, fields }
      rest.struct = definition.struct
      rest.fields = cloneJson(fields)
    } else if (definition.type === 'Dict'
      && (definition.valueType === 'Struct' || definition.valueType === 'StructList')) {
      const fields = baseFieldsFor(definition.struct, `${path}.fields`, 0, true)
      schema = {
        type: 'Dict',
        keyType: definition.keyType,
        valueType: definition.valueType,
        struct: definition.struct,
        fields,
      }
      rest.keyType = definition.keyType
      rest.valueType = definition.valueType
      rest.struct = definition.struct
      rest.fields = cloneJson(fields)
    } else if (definition.type === 'Dict') {
      schema = { type: 'Dict', keyType: definition.keyType, valueType: definition.valueType }
      rest.keyType = definition.keyType
      rest.valueType = definition.valueType
    } else {
      schema = { type: definition.type }
    }
    const source = definition.default === undefined
      ? defaultForType(definition.type)
      : definition.default
    return {
      entityType: definition.entityType,
      name: definition.name,
      type: definition.type,
      default: coerceValue(schema, source, `${path}.default`),
      ...rest,
    }
  })

  const saveTemplates = normalized.saveTemplates.map((template, templateIndex) => ({
    index: template.index,
    name: template.name,
    entries: template.entries.map((entry, entryIndex) => ({
      index: entry.index,
      struct: entry.struct,
      maxRows: entry.maxRows,
      fields: cloneJson(saveFieldsFor(
        entry.struct,
        `variables.saveTemplates[${templateIndex}].entries[${entryIndex}].fields`,
      )),
    })),
  }))

  const result = { version: 1 }
  if (normalized.structs && normalized.structs.length > 0) {
    result.structs = normalized.structs.map((struct, index) => ({
      name: struct.name,
      fields: cloneJson(baseFieldsFor(struct.name, `variables.structs[${index}].fields`, 0, false)),
    }))
  }
  if (normalized.saveStructs && normalized.saveStructs.length > 0) {
    result.saveStructs = normalized.saveStructs.map((struct, index) => ({
      name: struct.name,
      fields: cloneJson(saveFieldsFor(struct.name, `variables.saveStructs[${index}].fields`)),
    }))
  }
  result.defs = defs
  result.saveTemplates = saveTemplates
  result.activeTemplateIndex = normalized.activeTemplateIndex
  result.saveSlot = normalized.saveSlot
  if (normalized.projectId !== undefined) result.projectId = normalized.projectId
  return result
}

/**
 * Validate and normalize a project's variable section into authoring form.
 *
 * Named struct definitions live in `structs` and `saveStructs`. Variables and
 * save entries only keep `struct` references; old inline `fields` are extracted
 * into the named registries. Struct-valued defaults keep only explicitly
 * supplied member values, so editing a struct does not leave stale defaults.
 */
export function normalizeVariables(input) {
  const raw = input === undefined || input === null ? {} : requirePlainObject(input, 'variables')
  if (hasOwn(raw, 'version') && raw.version !== 1) {
    throw new Error('variables.version must be 1')
  }
  return buildCanonicalVariables(raw)
}

/**
 * Validate a project and expand every struct reference into `fields` plus
 * complete defaults. `server/index.js` consumes this runtime shape; persist the
 * result of `normalizeVariables` instead so inline defaults are not copied.
 */
export function resolveVariables(input) {
  return expandCanonicalVariables(normalizeVariables(input))
}

/**
 * Validate a runtime value against a variable/field declaration.
 * Returns a deep copy, fills missing struct fields with their defaults, and
 * rejects unknown fields. Runtime lists may exceed a save field's maxLength
 * (up to 1000); truncation belongs to the save path.
 */
export function validateValue(spec, value, path = 'value') {
  const label = path || 'value'
  const schema = normalizeDeclaration(spec, label, {
    saveField: false,
    inDictValue: false,
    depth: 0,
    stack: new WeakSet(),
  })
  const source = value === undefined ? cloneJson(schema.default) : value
  return coerceValue(schema, source, label)
}

export function saveVariableName(templateIndex, entryIndex = 1) {
  const template = requireIntegerInRange(templateIndex, 'templateIndex', 1, MAX_TEMPLATES)
  requireSaveIndex(entryIndex, 'entryIndex')
  return `${template}_chip_1`
}

// Dynamic variables must not bypass the schema of a generated save variable.
export function assertCustomPlayerName(name, path) {
  if (/^2_mirror_\d+$/.test(name)) {
    throw new Error(`${path}: ${name} 不能用作普通玩家变量，启用镜像模板后请使用唯一的镜像存档变量 ${MIRROR_VARIABLE_NAME}`)
  }
  const match = /^([1-9]\d*)_chip_\d+$/.exec(name)
  if (!match || Number(match[1]) > MAX_TEMPLATES) return
  const list = saveVariableName(Number(match[1]))
  throw new Error(`${path}: ${name} 不能用作普通玩家变量，请在局内存档管理中绑定 ${list}，按列表序号访问各行`)
}

function buildRows(entry) {
  const rows = []
  for (let rowIndex = 0; rowIndex < entry.maxRows; rowIndex += 1) {
    const row = {}
    for (const field of entry.fields) row[field.name] = cloneJson(field.default)
    rows.push(row)
  }
  return rows
}

/** Create maxRows independent default rows for one save entry. */
export function newSaveRows(entry) {
  const normalized = normalizeSaveEntry(entry, 'entry')
  return buildRows(normalized)
}

// 7.3 editor data units inferred from single fields, list deltas and mixed rows.
// These are not the runtime serialization widths used by checkSaveBytes.
const SAVE_SCALAR_COST = { String: 1013, Int: 18, Float: 13, Bool: 10, Vector3: 26, Guid: 14, ConfigId: 15, PrefabId: 15, Faction: 15 }
const SAVE_LIST_COST = { String: 1003, Int: 12, Float: 5, Bool: 2, Vector3: 17, Guid: 6, ConfigId: 6, PrefabId: 6, Faction: 6 }

function estimateFieldBytes(field) {
  const base = LIST_BASE_TYPES.get(field.type)
  if (base) return (base === 'String' ? 11 : 10) + field.maxLength * SAVE_LIST_COST[base]
  return SAVE_SCALAR_COST[field.type]
}

function estimateRowBytes(fields) {
  let rowBytes = 24
  for (const field of fields) rowBytes += estimateFieldBytes(field)
  return rowBytes
}

function estimateNormalizedEntryBytes(entry) {
  return estimateRowBytes(entry.fields) * entry.maxRows
}

/**
 * Simulator-policy upper estimate for one save entry, i.e. `maxRows` times the
 * per-row maximum. Accepts the resolved entry shape used by the editor
 * (`index`, `struct`, `maxRows`, `fields`), for example
 * `estimateEntryBytes(entrySpec(variables, entry))`.
 */
export function estimateEntryBytes(entry) {
  const normalized = normalizeSaveEntry(entry, 'entry')
  return estimateNormalizedEntryBytes(normalized)
}

/**
 * Simulator-policy upper estimate for one template using maxRows and each
 * list field's maxLength. Not an official platform formula.
 */
export function estimateTemplateBytes(template) {
  const [entry] = normalizeTemplateInput(template).entries
  return entry ? estimateNormalizedEntryBytes(entry) : 0
}

function actualScalarBytes(type, value) {
  if (type === 'String') return STRING_LENGTH_BYTES + utf8ByteLength(value)
  const width = FIXED_WIDTHS[type]
  if (width === undefined) throw new Error(`cannot measure save bytes for type ${type}`)
  return width
}

function actualFieldBytes(field, value) {
  const base = LIST_BASE_TYPES.get(field.type)
  if (!base) return actualScalarBytes(field.type, value)
  let bytes = LIST_LENGTH_BYTES
  for (const item of value) bytes += actualScalarBytes(base, item)
  return bytes
}

/**
 * Measure already-truncated save rows (`{ '1_chip_1': [{ Gold: 4 }] }`).
 * Throws when the template's actual data exceeds the 10000-byte budget.
 * Returns the measured byte count otherwise.
 */
export function checkSaveBytes(template, entries = {}) {
  const normalized = normalizeTemplateInput(template)
  requirePlainObject(entries, 'entries')
  const [entry] = normalized.entries
  const variableName = entry && saveVariableName(normalized.index)
  for (const key of Object.keys(entries)) {
    assertSafeKey(key, 'entries')
    if (key !== variableName) throw new Error(`entries.${key}: not a save variable of template ${normalized.index}`)
  }
  if (!entry || !hasOwn(entries, variableName)) return 0
  const rawRows = entries[variableName]
  if (!Array.isArray(rawRows)) throw new Error(`entries.${variableName} must be an array of rows`)
  const rows = coerceValue(
    { type: 'StructList', struct: entry.struct, fields: entry.fields },
    rawRows,
    `entries.${variableName}`,
  )
  let total = 0
  for (const row of rows) {
    total += STRUCT_ROW_OVERHEAD
    for (const field of entry.fields) total += actualFieldBytes(field, row[field.name])
  }

  if (total > SAVE_BYTE_BUDGET) {
    throw new Error(
      `save data for template ${normalized.index} uses ${total} bytes, exceeds the ${SAVE_BYTE_BUDGET}-byte budget`,
    )
  }
  return total
}

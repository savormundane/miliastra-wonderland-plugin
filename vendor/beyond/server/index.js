/** Thin single-process server: custom variables + signals + a small executable rule set. No full node graph. */
import { luaValueFromJson, luaValueToJson } from './lua-value.js'
import { VAR_TYPES, MAX_LIST_LENGTH, MIRROR_VARIABLE_NAME, assertCustomPlayerName, defaultForType, dictionaryKey, dictValueSchema, normalizeVariables, resolveVariables, validateValue } from './variables.js'
import { checkSignalCount, normalizeSignalCatalog, signalArgument } from './signals.js'
import { activeTemplate, exportPlayerSave, readPlayerSave, saveEntries, saveSpec } from './player-saves.js'
import { activeMirrorTemplate, executeCenterAction, normalizeCenterAction, normalizeMirrorCenter } from './mirror-center.js'

export { luaValueFromJson, luaValueToJson, VAR_TYPES, MIRROR_VARIABLE_NAME, normalizeVariables, resolveVariables }
export { executeCenterAction, normalizeCenterAction, normalizeMirrorCenter }

export const MAX_PLAYERS = 16
/** Upper bound for one explicit variable write's cascading change rules. */
export const MAX_LOGIC_CASCADE = 100
export const PLAYER_SLOTS = Object.freeze(Array.from({ length: MAX_PLAYERS }, (_, i) => `Player${i + 1}`))
export const AVATAR_SLOTS = Object.freeze(Array.from({ length: MAX_PLAYERS }, (_, i) => `Avatar${i + 1}`))

/** Lua `Enum.CustomVariableEntityType` — relative to the calling client. */
export const ENTITY_TYPES = Object.freeze(['Level', 'PlayerSelf', 'AvatarSelf'])
export const PLAYER_ENTITY_TYPES = PLAYER_SLOTS
export const AVATAR_ENTITY_TYPES = AVATAR_SLOTS
export const ALL_ENTITY_TYPES = Object.freeze([...ENTITY_TYPES, ...PLAYER_SLOTS, ...AVATAR_SLOTS])
export const CLIENT_SIGNAL_TARGETS = Object.freeze(['PlayerSelf', 'AllPlayers', ...PLAYER_SLOTS])
export const LOGIC_ENTITY_TYPES = Object.freeze(['Level', 'PlayerSelf', ...PLAYER_SLOTS])

/** Callback events a mirror-center request can deliver back to the initiating entity. */
const CENTER_CALLBACK = Object.freeze({
  requestMirrors: 'mirrorReceived',
  sendNotification: 'notificationSent',
  requestNotifications: 'notificationsReceived',
  requestPlayerNicknames: 'playerNicknamesReceived',
  requestFriendCredentials: 'friendCredentialsReceived',
})
export const CENTER_CALLBACK_EVENTS = Object.freeze(Object.values(CENTER_CALLBACK))
const CENTER_ACTION_KINDS = new Set(Object.keys(CENTER_CALLBACK))
const CENTER_OUTPUTS = {
  mirrorReceived: ['count', 'mirrors', 'credentials'],
  notificationSent: ['configId'],
  notificationsReceived: ['count', 'contents', 'senders', 'configId', 'recipient'],
  playerNicknamesReceived: ['nicknames'],
  friendCredentialsReceived: ['credentials'],
}
const COMMON_RESULTS = ['success', 'eventName', 'status']
const CENTER_RESULT_FIELDS = new Set([...COMMON_RESULTS, ...Object.values(CENTER_OUTPUTS).flat()])
/** Upper bound for callbacks drained from one request frame, so a self-feeding rule cannot loop forever. */
export const MAX_CENTER_CALLBACKS = 1000
/** Fixed per-game seed so replaying the same request order picks the same random mirrors. */
const CENTER_RANDOM_SEED = 0x1f2e3d4c

const MIRROR_STRUCT_PREFIX = '镜像存档_'
const MIRROR_PRIMARY_FIELD = '主键'
/** Outer structs generated from a mirror template may carry more fields than a normal struct. */
const mirrorSpecs = new WeakSet()

/**
 * Name of one generated member inside the mirror save struct. A custom name
 * wins; otherwise entry 2 is the plain data member and later entries add a
 * suffix. The index-1 primary key is generated separately.
 */
export function mirrorEntryName(entry) {
  const custom = typeof entry?.name === 'string' ? entry.name.trim() : ''
  if (custom) return custom
  const index = Number(entry?.index)
  return Number.isInteger(index) && index > 2 ? `数据内容_${index - 2}` : '数据内容'
}

/**
 * Authoring view of the platform-generated `2_mirror_1` player variable.
 *
 * Accepts the editor's unexpanded `variables` section so a draft can render the
 * same struct the runtime uses. It stays tolerant: duplicate field names are
 * rejected by `normalizeServerLogic`, not here, so an unfinished draft keeps
 * rendering. The outer struct is intentionally not pushed through the normal
 * 50-field struct limit; a mirror template may legally hold 100 entries.
 */
export function mirrorVariableSpec(center, variables) {
  const template = activeMirrorTemplate(center)
  if (!template) return undefined
  const saveStructs = new Map()
  for (const struct of variables?.saveStructs || []) {
    if (struct && typeof struct.name === 'string') saveStructs.set(struct.name, struct)
  }
  const fields = [{ name: MIRROR_PRIMARY_FIELD, type: 'Int', default: 0 }]
  for (const entry of template.entries || []) {
    const struct = saveStructs.get(entry?.struct)
    fields.push({
      name: mirrorEntryName(entry),
      type: 'StructList',
      struct: entry?.struct ?? '',
      fields: Array.isArray(struct?.fields) ? cloneJson(struct.fields) : [],
      default: [],
    })
  }
  const spec = {
    entityType: 'PlayerSelf',
    name: MIRROR_VARIABLE_NAME,
    type: 'Struct',
    struct: `${MIRROR_STRUCT_PREFIX}${template.id}`,
    fields,
  }
  mirrorSpecs.add(spec)
  return spec
}

function isMirrorSpec(spec) {
  return !!spec && mirrorSpecs.has(spec)
}

/**
 * Validate a literal against a declaration. Mirror structs are validated member
 * by member so their template-derived field count is not capped at 50.
 */
function validateSpecValue(spec, value, path) {
  if (!isMirrorSpec(spec)) return validateValue(spec, value, path)
  const source = value === undefined ? {} : value
  if (!isPlainObject(source)) throw new Error(`${path} must be an object (${spec.struct})`)
  const fields = new Map(spec.fields.map(field => [field.name, field]))
  for (const key of Object.keys(source)) {
    if (!fields.has(key)) throw new Error(`${path}.${key}: unknown field for ${spec.struct}`)
  }
  const out = {}
  for (const field of spec.fields) {
    out[field.name] = validateValue(
      field,
      Object.prototype.hasOwnProperty.call(source, field.name) ? source[field.name] : undefined,
      `${path}.${field.name}`,
    )
  }
  return out
}

function assertMirrorFieldNames(spec) {
  const seen = new Set()
  for (const field of spec.fields) {
    if (typeof field.name !== 'string' || !field.name.trim()) {
      throw new Error(`${spec.name}: 镜像模板条目名不能为空`)
    }
    if (field.name === '__proto__' || field.name === 'constructor' || field.name === 'prototype') {
      throw new Error(`${spec.name}: 镜像模板条目名 "${field.name}" 不可用`)
    }
    if (seen.has(field.name)) {
      throw new Error(`${spec.name}: 镜像模板条目名 "${field.name}" 重复，请修改条目名称`)
    }
    seen.add(field.name)
  }
}

const INT_MIN = -2147483648
const INT_MAX = 2147483647

const SIGNAL_OR_VAR_NODES = new Set([
  'set-custom-variable',
  'get-custom-variable',
  'custom-variable-changed',
  'modify-struct',
  '设置自定义变量',
  '获取自定义变量',
  '自定义变量变化时',
  '修改结构体',
  'send-signal',
  'listen-signal',
  'send-client-script-signal',
  '发送信号',
  '监听信号',
  '发送客户端脚本信号',
  'setVar',
  'getVar',
  'modifyStruct',
  'signal',
  'var',
])

export function playerEntity(index) {
  return `Player${Number(index)}`
}

export function avatarEntity(index) {
  return `Avatar${Number(index)}`
}

export function playerIndexOf(name) {
  return PLAYER_SLOTS.indexOf(name) + 1 || AVATAR_SLOTS.indexOf(name) + 1
}

export function normalizePlayerCount(raw) {
  if (raw === undefined || raw === null || raw === '') return 1
  const value = Number(raw)
  if (!Number.isInteger(value) || value < 1 || value > MAX_PLAYERS) {
    throw new Error(`playerCount must be an integer 1-${MAX_PLAYERS}`)
  }
  return value
}

export function normalizePlayerIndex(raw, playerCount = MAX_PLAYERS) {
  const count = normalizePlayerCount(playerCount)
  if (raw === undefined || raw === null || raw === '') return 1
  const value = Number(raw)
  if (!Number.isInteger(value) || value < 1 || value > count) {
    throw new Error(`playerIndex must be an integer 1-${count}`)
  }
  return value
}

function emptyBags() {
  const bags = {
    Level: Object.create(null),
    PlayerSelf: Object.create(null),
    AvatarSelf: Object.create(null),
  }
  for (const name of PLAYER_SLOTS) bags[name] = Object.create(null)
  for (const name of AVATAR_SLOTS) bags[name] = Object.create(null)
  return bags
}

function requireEntity(entityType) {
  const name = String(entityType || '')
  if (!ALL_ENTITY_TYPES.includes(name)) {
    throw new Error(`unknown CustomVariableEntityType: ${entityType}`)
  }
  return name
}

function requireLogicEntity(entityType, label) {
  const name = requireEntity(entityType)
  if (!LOGIC_ENTITY_TYPES.includes(name)) {
    throw new Error(`${label}.entityType must be Level, PlayerSelf, or Player1-${MAX_PLAYERS}`)
  }
  return name
}

function requireName(name) {
  const value = String(name ?? '')
  if (!value) throw new Error('custom variable name is required')
  return value
}

function requireSignalName(name) {
  const value = String(name ?? '')
  if (!value) throw new Error('signal name is required')
  return value
}

function requireClientSignalTarget(target) {
  const value = String(target || 'PlayerSelf')
  if (!CLIENT_SIGNAL_TARGETS.includes(value)) {
    throw new Error(`unsupported client signal target: ${target}. use PlayerSelf, AllPlayers, or Player1-${MAX_PLAYERS}`)
  }
  return value
}

function inferType(value) {
  if (value === null || value === undefined) return ''
  if (typeof value === 'boolean') return 'Bool'
  if (typeof value === 'string') return 'String'
  if (typeof value === 'bigint') return 'Int'
  if (typeof value === 'number') return Number.isInteger(value) ? 'Int' : 'Float'
  if (Array.isArray(value)) {
    if (value.length === 0) return 'IntList'
    const inner = inferType(value[0])
    if (inner && !inner.endsWith('List') && inner !== 'Dict' && inner !== 'Struct') return `${inner}List`
    return 'IntList'
  }
  if (value && typeof value === 'object') {
    if ('x' in value || 'y' in value || 'z' in value) return 'Vector3'
    return 'Dict'
  }
  return ''
}

function cloneJson(value) {
  if (value === undefined) return null
  return JSON.parse(JSON.stringify(value))
}

function typedParams(params, logic, name) {
  const schema = logic.signalSchemas?.find(item => item.name === name)
  if (schema) {
    checkSignalCount(schema, params)
    return schema.params.map((spec, i) => signalArgument(spec, params[i], `signal ${name}.${spec.name}`))
  }
  if (!Array.isArray(params)) return []
  return params.map((item) => {
    if (item && typeof item === 'object' && Object.prototype.hasOwnProperty.call(item, 'value') && ('type' in item)) {
      const type = String(item.type || '')
      // An empty Lua table has no sequence keys; the signal carries its list type.
      const emptyList = type.endsWith('List') && isPlainObject(item.value) && !Object.keys(item.value).length
      return { type, value: emptyList ? [] : structuredClone(item.value) }
    }
    return { type: inferType(item), value: structuredClone(item) }
  })
}

function nodeKind(node) {
  return String(node?.kind || node?.type || node?.name || node?.id || '')
}

function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

const valueSources = ['fromSignalParam', 'fromVariable', 'fromEvent', 'makeStruct', 'fromResult', 'fromPlayer']
function valueReferenceKind(value) {
  if (!isPlainObject(value)) return ''
  for (const key of valueSources) {
    if (Object.prototype.hasOwnProperty.call(value, key)) return key
  }
  return ''
}

function resultReference(value, label) {
  const allowed = ['fromResult', 'index', 'entry', 'row', 'field']
  for (const key of Object.keys(value)) {
    if (!allowed.includes(key)) throw new Error(`${label}.${key} is not supported with fromResult`)
  }
  const field = value.fromResult
  if (!CENTER_RESULT_FIELDS.has(field)) {
    throw new Error(`${label}.fromResult must be one of ${[...CENTER_RESULT_FIELDS].join(', ')}`)
  }
  const ref = { fromResult: field }
  for (const key of ['index', 'entry', 'row']) {
    if (value[key] === undefined) continue
    if (!Number.isSafeInteger(value[key]) || value[key] < 0) {
      throw new Error(`${label}.${key} must be a non-negative integer (0-based)`)
    }
    ref[key] = value[key]
  }
  if (value.field !== undefined) {
    if (typeof value.field !== 'string' || value.field.trim() === '') {
      throw new Error(`${label}.field must be a non-empty string`)
    }
    ref.field = value.field
  }
  if (ref.index !== undefined && !['mirrors', 'contents', 'credentials', 'senders'].includes(field)) {
    throw new Error(`${label}.index is only supported with fromResult "mirrors", "contents", "credentials", or "senders"`)
  }
  if (ref.entry !== undefined && (field !== 'mirrors' || ref.index === undefined)) {
    throw new Error(`${label}.entry requires fromResult "mirrors" and index`)
  }
  if (ref.row !== undefined && (ref.entry === undefined || field !== 'mirrors')) {
    throw new Error(`${label}.row requires fromResult "mirrors", index and entry`)
  }
  if (ref.field !== undefined) {
    if (field === 'mirrors') {
      if (ref.index === undefined) throw new Error(`${label}.field requires fromResult "mirrors" and index`)
      if ((ref.field !== 'key' || ref.entry !== undefined) && (ref.entry === undefined || ref.row === undefined)) {
        throw new Error(`${label}.field on a mirror row requires entry and row`)
      }
    } else if (field === 'contents') {
      if (ref.index === undefined) throw new Error(`${label}.field requires fromResult "contents" and index`)
    } else {
      throw new Error(`${label}.field is only supported with fromResult "mirrors" or "contents"`)
    }
  }
  return ref
}

function signalParamReference(value, label) {
  if (!isPlainObject(value) || !Object.prototype.hasOwnProperty.call(value, 'fromSignalParam')) return null
  if (Object.keys(value).some((key) => key !== 'fromSignalParam')) {
    throw new Error(`${label}.fromSignalParam cannot be combined with literal fields`)
  }
  const raw = value.fromSignalParam
  if (typeof raw === 'string' && raw.trim() && !/^\d+$/.test(raw.trim())) return { fromSignalParam: raw.trim() }
  const index = typeof raw === 'string' && raw.trim() ? Number(raw) : raw
  if (!Number.isSafeInteger(index) || index < 0) {
    throw new Error(`${label}.fromSignalParam must be a non-negative integer`)
  }
  return { fromSignalParam: index }
}

function parseValueReference(value, label) {
  if (isPlainObject(value) && Object.prototype.hasOwnProperty.call(value, 'fromResult')) {
    return resultReference(value, label)
  }
  const kind = valueReferenceKind(value)
  if (!kind) return null
  if (Object.keys(value).some(key => !valueSources.includes(key))) {
    throw new Error(`${label}.${kind} cannot be combined with literal fields`)
  }
  if (Object.keys(value).length > 1) {
    throw new Error(`${label} cannot combine ${kind} with another value reference`)
  }
  if (kind === 'fromSignalParam') return signalParamReference(value, label)
  if (kind === 'fromPlayer') {
    const entityType = requireLogicEntity(value.fromPlayer?.entityType, label)
    const field = value.fromPlayer?.field
    if (entityType === 'Level' || !['credential', 'nickname'].includes(field)) throw new Error(`${label}.fromPlayer: 需要玩家实体和凭证或昵称字段`)
    return { fromPlayer: { entityType, field } }
  }
  if (kind === 'makeStruct') {
    if (!isPlainObject(value.makeStruct)) throw new Error(`${label}.makeStruct must be an object`)
    return { makeStruct: value.makeStruct }
  }
  if (kind === 'fromEvent') {
    if (value.fromEvent !== 'before' && value.fromEvent !== 'after') {
      throw new Error(`${label}.fromEvent must be "before" or "after"`)
    }
    return { fromEvent: value.fromEvent }
  }
  if (!isPlainObject(value.fromVariable)) throw new Error(`${label}.fromVariable must be an object`)
  const raw = value.fromVariable
  for (const key of Object.keys(raw)) {
    if (!['entityType', 'name', 'index', 'field', 'key'].includes(key)) {
      throw new Error(`${label}.fromVariable.${key} is not supported`)
    }
  }
  const ref = {
    entityType: requireLogicEntity(raw.entityType, `${label}.fromVariable`),
    name: requireName(raw.name),
    ...(raw.key !== undefined ? { key: raw.key } : {}),
  }
  if (raw.index !== undefined) {
    if (!Number.isSafeInteger(raw.index) || raw.index < 0) {
      throw new Error(`${label}.fromVariable.index must be a non-negative integer (0-based)`)
    }
    ref.index = raw.index
  }
  if (raw.field !== undefined) {
    if (typeof raw.field !== 'string' || raw.field.trim() === '') {
      throw new Error(`${label}.fromVariable.field must be a non-empty string`)
    }
    ref.field = raw.field
  }
  return { fromVariable: ref }
}

function typeSignature(spec) {
  if (!spec?.type) return ''
  if (spec.type === 'Struct' || spec.type === 'StructList') return `${spec.type}:${spec.struct ?? ''}`
  if (spec.type === 'Dict') return `Dict:${spec.keyType}:${spec.valueType}:${spec.struct ?? ''}`
  return spec.type
}

function typesMatch(target, source) {
  return typeSignature(target) !== '' && typeSignature(target) === typeSignature(source)
}

function typeIsScalar(type) {
  if (!type) return false
  return type !== 'Struct' && type !== 'StructList' && type !== 'Dict' && !type.endsWith('List')
}

function variableDeclaration(declarations, entityType, name, label) {
  const entity = luaEntityForSlot(entityType)
  const spec = declarations.get(`${entity}.${name}`)
  if (!spec && entity === 'PlayerSelf') assertCustomPlayerName(name, label)
  return spec
}

function normalizeKey(spec, key, path, context) {
  if (spec?.keyType === 'PlayerCredential' && valueReferenceKind(key)) {
    return normalizeValueSpec(key, path, { ...context, targetSpec: { type: 'PlayerCredential' } })
  }
  return dictionaryKey(spec, key, path)
}

function variableSourceSpec(ref, context, label) {
  const spec = variableDeclaration(context.declarations, ref.entityType, ref.name, `${label}.fromVariable`)
  if (ref.key !== undefined) ref.key = normalizeKey(spec, ref.key, `${label}.fromVariable.key`, context)
  if (!spec) return undefined
  let source = ref.key !== undefined ? dictValueSchema(spec) : spec
  if (ref.index !== undefined) {
    if (source.type === 'StructList') {
      source = { type: 'Struct', struct: source.struct, fields: source.fields }
    } else if (source.type.endsWith('List')) {
      source = { type: source.type.slice(0, -4) }
    } else {
      throw new Error(`${label}.fromVariable.index: ${ref.entityType}.${ref.name} 不是列表`)
    }
  }
  if (ref.field !== undefined) {
    if (source.type !== 'Struct') {
      throw new Error(`${label}.fromVariable.field: ${ref.entityType}.${ref.name} 需要先指定结构体列表下标`)
    }
    const field = (source.fields || []).find(item => item.name === ref.field)
    if (!field) throw new Error(`${label}.fromVariable.field: ${ref.entityType}.${ref.name} 找不到字段 ${ref.field}`)
    source = field
  }
  return source
}

function checkPlayerScope(owner, event, label, entity) {
  if (owner !== 'Level' || entity !== 'PlayerSelf') return
  const hint = event === 'signal'
    ? '关卡监听无法获取发信玩家。请在信号定义末尾追加玩家序号，由客户端传入并用 fromSignalParam 读取。'
    : `use Level or Player1-${MAX_PLAYERS}`
  throw new Error(`${label}: Level ${event} has no PlayerSelf. ${hint}`)
}

function validateValueReference(ref, label, context) {
  const { event, eventSpec, targetSpec, owner, schema, callback } = context
  if (ref.fromPlayer) {
    checkPlayerScope(owner, event, label, ref.fromPlayer.entityType)
    const type = playerOutputType(ref)
    if (targetSpec && targetSpec.type !== type) throw new Error(`${label}.fromPlayer type mismatch: ${targetSpec.type} vs ${type}`)
    return
  }
  if (ref.fromResult !== undefined) {
    if (!callback) throw new Error(`${label}.fromResult is only available on mirror-center callback rules`)
    if (!COMMON_RESULTS.includes(ref.fromResult) && !CENTER_OUTPUTS[callback].includes(ref.fromResult)) {
      throw new Error(`${label}.fromResult: ${callback} has no ${ref.fromResult}`)
    }
    if (targetSpec && ['credentials', 'senders'].includes(ref.fromResult)) {
      const suffix = ref.index === undefined ? 'List' : ''
      // Existing projects used StringList before the 7.3 credential type was available.
      if (![`PlayerCredential${suffix}`, `String${suffix}`].includes(targetSpec.type)) throw new Error(`${label}.fromResult: credential type mismatch`)
    }
    if (ref.fromResult === 'nicknames' && targetSpec && typeSignature(targetSpec) !== 'Dict:PlayerCredential:String:') {
      throw new Error(`${label}.fromResult: 玩家昵称需要玩家凭证到字符串的字典`)
    }
    if (ref.fromResult === 'contents' && context.notificationStruct) {
      const source = notificationPin(context.notificationStruct, ref)
      if (!source) throw new Error(`${label}.fromResult: ${context.notificationStruct.name} 找不到字段 ${ref.field}`)
      if (targetSpec && !typesMatch(targetSpec, source)) throw new Error(`${label}.fromResult type mismatch: ${typeSignature(targetSpec)} vs ${typeSignature(source)}`)
    }
    if (ref.fromResult === 'mirrors') {
      const pin = mirrorPin(context.mirrorCenter, context.variables, ref)
      if (pin && targetSpec && !typesMatch(targetSpec, pin)) throw new Error(`${label}.fromResult type mismatch: ${typeSignature(targetSpec)} vs ${typeSignature(pin)}`)
    }
    if (targetSpec && ['recipient', 'status', 'eventName', 'success', 'count'].includes(ref.fromResult)) {
      const type = { recipient: 'Entity', status: 'String', eventName: 'String', success: 'Bool', count: 'Int' }[ref.fromResult]
      if (targetSpec.type !== type) throw new Error(`${label}.fromResult type mismatch: ${targetSpec.type} vs ${type}`)
    }
    return
  }
  if (ref.fromSignalParam !== undefined) {
    if (event !== 'signal') throw new Error(`${label}.fromSignalParam is only available on signal rules`)
    const key = ref.fromSignalParam
    if (!schema && typeof key === 'number') return
    const source = typeof key === 'number' ? schema.params[key] : schema?.params.find(param => param.name === key)
    if (!source) throw new Error(`${label}.fromSignalParam: unknown signal parameter ${key}`)
    if (targetSpec && !typesMatch(targetSpec, source)) {
      throw new Error(`${label}.fromSignalParam: ${source.name} type mismatch: ${targetSpec.type} vs ${source.type}`)
    }
    return
  }
  if (ref.fromEvent !== undefined) {
    if (event !== 'customVariableChanged') {
      throw new Error(`${label}.fromEvent is only available on customVariableChanged rules`)
    }
    if (eventSpec && !typeIsScalar(eventSpec.type)) {
      throw new Error(`${label}.fromEvent only supports scalar custom variables`)
    }
    if (targetSpec && eventSpec && !typesMatch(targetSpec, eventSpec)) {
      throw new Error(`${label}.fromEvent type mismatch: ${typeSignature(targetSpec)} vs ${typeSignature(eventSpec)}`)
    }
    return
  }
  checkPlayerScope(owner, event, label, ref.fromVariable.entityType)
  const source = variableSourceSpec(ref.fromVariable, context, label)
  if (targetSpec && source && !typesMatch(targetSpec, source)) {
    throw new Error(`${label}.fromVariable type mismatch: ${typeSignature(targetSpec)} vs ${typeSignature(source)}`)
  }
}

function normalizeValueSpec(value, label, context = {}) {
  // Import the previous editor preview's named constants as plain integers.
  if (context.legacyEnums && value?.fromEnum && Object.keys(value).length === 1) {
    const { name, member } = value.fromEnum
    const source = context.legacyEnums.find(row => row.name === name)?.members.find(row => row.name === member)
    if (!source) throw new Error(`${label}: unknown legacy member ${name}.${member}`)
    return validateValue({ type: 'Int' }, source.value, label)
  }
  const ref = parseValueReference(value, label)
  if (ref?.makeStruct) {
    const target = context.targetSpec
    if (target?.type !== 'Struct') throw new Error(`${label}.makeStruct: 需要已声明的结构体目标`)
    const members = Object.entries(ref.makeStruct).map(([name, input]) => {
      const field = target.fields.find(item => item.name === name)
      if (!field) throw new Error(`${label}.makeStruct: ${target.struct} 找不到字段 ${name}`)
      const path = `${label}.makeStruct.${name}`
      const member = normalizeValueSpec(input, path, { ...context, targetSpec: field })
      if (!valueReferenceKind(member)) validateSpecValue(field, luaValueFromJson(member), path)
      return [name, member]
    })
    return { makeStruct: Object.fromEntries(members) }
  }
  if (ref) {
    validateValueReference(ref, label, context)
    return ref
  }
  return luaValueToJson(luaValueFromJson(value))
}

// Legacy actions may specify only a type name. Container types need a full
// declaration to validate their fields or dictionary keys.
function simpleSpec(type) {
  if (!type || type === 'Dict' || type === 'Struct' || type === 'StructList') return undefined
  return { type }
}

function normalizeNotify(raw, label) {
  if (raw === undefined) return undefined
  if (typeof raw !== 'boolean') throw new Error(`${label}.notify must be a boolean`)
  return raw
}

function mirrorPin(center, variables, ref) {
  if (ref.entry === undefined) return ref.field === 'key' ? { type: 'Int' } : undefined
  const template = activeMirrorTemplate(center)
  if (!template) return undefined
  const entry = template.entries.find(item => item.index === ref.entry)
  if (!entry) throw new Error(`mirror entry ${ref.entry} not found`)
  const schema = variables.saveStructs.find(item => item.name === entry.struct)
  const pin = notificationPin(schema, { index: ref.row, field: ref.field })
  if (!pin) throw new Error(`mirror entry ${ref.entry} has no field ${ref.field}`)
  return pin
}

function notificationPin(schema, ref) {
  if (ref.field !== undefined) return schema.fields.find(field => field.name === ref.field)
  return { type: ref.index === undefined ? 'StructList' : 'Struct', struct: schema.name, fields: schema.fields }
}

function playerOutputType(input) {
  if (input?.fromPlayer) return input.fromPlayer.field === 'nickname' ? 'String' : 'PlayerCredential'
  if (['senders', 'credentials'].includes(input?.fromResult)) return input.index === undefined ? 'PlayerCredentialList' : 'PlayerCredential'
  if (input?.fromResult === 'recipient') return 'Entity'
  if (input?.fromResult === 'configId') return 'ConfigId'
}

function normalizeLogicAction(raw, ruleIndex, actionIndex, context) {
  if (!isPlainObject(raw)) throw new Error(`serverLogic.rules[${ruleIndex}].actions[${actionIndex}] must be an object`)
  const { declarations, event, owner } = context
  const kind = String(raw.kind || raw.type || '')
  const label = `serverLogic.rules[${ruleIndex}].actions[${actionIndex}]`
  if (kind === 'setCustomVariable') {
    const entityType = requireLogicEntity(raw.entityType, label)
    checkPlayerScope(owner, event, label, entityType)
    const name = requireName(raw.name)
    const hasValue = Object.prototype.hasOwnProperty.call(raw, 'value')
    if (!hasValue) throw new Error(`${label}.value is required`)
    const spec = variableDeclaration(declarations, entityType, name, label)
    if (raw.variableType && !VAR_TYPES.includes(raw.variableType)) throw new Error(`${label}.variableType: ${raw.variableType}`)
    if (spec && raw.variableType && raw.variableType !== spec.type) throw new Error(`${label}: ${name} 已声明为 ${spec.type}`)
    let target = spec ?? simpleSpec(raw.variableType)
    let key
    if (raw.key !== undefined) {
      if (raw.index !== undefined || raw.row !== undefined || raw.field !== undefined) throw new Error(`${label}: key cannot be combined with index, row or field`)
      key = normalizeKey(spec, raw.key, `${label}.key`, context)
      target = dictValueSchema(spec)
    } else if (raw.index !== undefined) {
      if (raw.row !== undefined || raw.field !== undefined) throw new Error(`${label}: index 不能与 row 或 field 同时使用`)
      if (spec?.type !== 'StructList') throw new Error(`${label}: ${entityType}.${name} 需要已声明的结构体列表`)
      if (!Number.isInteger(raw.index) || raw.index < 0 || raw.index >= (spec.maxRows ?? MAX_LIST_LENGTH)) throw new Error(`${label}.index: 列表序号越界`)
      target = { type: 'Struct', struct: spec.struct, fields: spec.fields }
    } else if (raw.row !== undefined || raw.field !== undefined) {
      if (spec?.type !== 'StructList') throw new Error(`${label}: ${entityType}.${name} 需要已声明的结构体列表`)
      const limit = spec.maxRows ?? MAX_LIST_LENGTH
      if (!Number.isInteger(raw.row) || raw.row < 1 || raw.row > limit) throw new Error(`${label}: ${name} 行号应为 1–${limit}`)
      target = spec.fields.find(field => field.name === raw.field)
      if (!target) throw new Error(`${label}: ${name} 找不到字段 ${raw.field ?? ''}`)
    }
    const value = normalizeValueSpec(raw.value, `${label}.value`, { ...context, targetSpec: target })
    if (target && !valueReferenceKind(value)) {
      validateSpecValue(target, luaValueFromJson(value), `${label}: ${entityType}.${name}${raw.row ? `[${raw.row}].${raw.field}` : ''}`)
    }
    const notify = normalizeNotify(raw.notify, label)
    const variableType = raw.variableType || (!spec && playerOutputType(value))
    return {
      kind,
      entityType,
      name, value,
      ...(key !== undefined ? { key } : {}),
      ...(raw.index !== undefined ? { index: raw.index } : {}),
      ...(raw.row ? { row: raw.row, field: raw.field } : {}),
      ...(variableType ? { variableType: String(variableType) } : {}),
      ...(notify !== undefined ? { notify } : {}),
    }
  }
  if (kind === 'modifyStruct') {
    const entityType = requireLogicEntity(raw.entityType, label)
    checkPlayerScope(owner, event, label, entityType)
    const name = requireName(raw.name)
    const hasValue = Object.prototype.hasOwnProperty.call(raw, 'value')
    if (!hasValue) throw new Error(`${label}.value is required`)
    if (typeof raw.field !== 'string' || raw.field.trim() === '') throw new Error(`${label}.field is required`)
    const spec = variableDeclaration(declarations, entityType, name, label)
    if (spec && spec.type !== 'Struct' && spec.type !== 'StructList') {
      throw new Error(`${label}: ${entityType}.${name} 不是结构体变量`)
    }
    if (raw.index !== undefined && (!Number.isSafeInteger(raw.index) || raw.index < 0)) {
      throw new Error(`${label}.index must be a non-negative integer (0-based)`)
    }
    if (spec?.type === 'Struct' && raw.index !== undefined) {
      throw new Error(`${label}: ${entityType}.${name} 是结构体，不需要 index`)
    }
    if (spec?.type === 'StructList' && raw.index === undefined) {
      throw new Error(`${label}: ${entityType}.${name} 是结构体列表，需要 index`)
    }
    const fieldSpec = spec?.fields?.find(field => field.name === raw.field)
    if (spec && !fieldSpec) throw new Error(`${label}: ${name} 找不到字段 ${raw.field}`)
    const value = normalizeValueSpec(raw.value, `${label}.value`, { ...context, targetSpec: fieldSpec })
    if (fieldSpec && !valueReferenceKind(value)) {
      validateSpecValue(fieldSpec, luaValueFromJson(value), `${label}: ${entityType}.${name}.${raw.field}`)
    }
    return {
      kind,
      entityType,
      name,
      ...(raw.index !== undefined ? { index: raw.index } : {}),
      field: raw.field,
      value,
    }
  }
  if (kind === 'sendClientScriptSignal') {
    if (!Array.isArray(raw.params)) throw new Error(`${label}.params must be an array`)
    const target = requireClientSignalTarget(raw.target)
    checkPlayerScope(owner, event, `${label}.target`, target)
    const signalName = requireSignalName(raw.signalName)
    const output = context.catalog.signalSchemas?.find(item => item.name === signalName)
    checkSignalCount(output, raw.params)
    return {
      kind,
      target,
      signalName,
      params: raw.params.map((value, index) => {
        const targetSpec = output?.params[index]
        const path = `${label}.params[${index}]`
        const next = normalizeValueSpec(value, path, { ...context, targetSpec })
        if (targetSpec && !valueReferenceKind(next)) signalArgument(targetSpec, next, `${path}.${targetSpec.name}`)
        return next
      }),
    }
  }
  if (CENTER_ACTION_KINDS.has(kind)) {
    if (!context.mirrorCenter) throw new Error(`${label}: 未配置镜像存档中心（serverLogic.mirrorCenter）`)
    const action = normalizeCenterAction(raw, context.mirrorCenter, context.variables, (value, key, target) => {
      const targetSpec = typeof target === 'string' ? { type: target } : target
      if (!valueReferenceKind(value)) throw new Error(`${label}.${key}: 需要${targetSpec.type}输入`)
      return normalizeValueSpec(value, `${label}.${key}`, { ...context, targetSpec })
    })
    checkPlayerScope(owner, event, `${label}.from`, action.from)
    checkPlayerScope(owner, event, `${label}.to`, action.to)
    return action
  }
  throw new Error(`${label}.kind must be setCustomVariable, modifyStruct, sendClientScriptSignal, or ${[...CENTER_ACTION_KINDS].join(', ')}`)
}

function logicEnabledField(raw, label) {
  if (raw.enabled === undefined) return {}
  if (typeof raw.enabled !== 'boolean') throw new Error(`${label}.enabled must be a boolean`)
  return { enabled: raw.enabled }
}

/**
 * Lightweight executable server-logic format. It intentionally models only
 * the operations exposed in the Studio: entity creation, signal listener, variable write, and
 * a client-script signal to PlayerSelf / a named player / AllPlayers.
 * It is not an official node-graph file format.
 */
export function normalizeServerLogic(raw) {
  if (raw === undefined || raw === null) return { version: 1, rules: [] }
  if (!isPlainObject(raw)) throw new Error('serverLogic must be an object')
  if (raw.playerCount !== undefined && (!Number.isInteger(raw.playerCount) || raw.playerCount < 1 || raw.playerCount > MAX_PLAYERS)) {
    throw new Error(`serverLogic.playerCount must be an integer 1-${MAX_PLAYERS}`)
  }
  const inputRules = raw.rules === undefined ? [] : raw.rules
  if (!Array.isArray(inputRules)) throw new Error('serverLogic.rules must be an array')
  const variables = raw.variables === undefined ? undefined : normalizeVariables(raw.variables)
  const mirrorCenter = raw.mirrorCenter === undefined || raw.mirrorCenter === null
    ? undefined
    : normalizeMirrorCenter(raw.mirrorCenter, variables)
  const catalog = normalizeSignalCatalog(raw)
  const runtimeVariables = variables === undefined ? undefined : resolveVariables(variables)
  const declarations = new Map()
  const shared = { catalog, declarations, legacyEnums: raw.enums, variables, mirrorCenter }
  for (const spec of runtimeVariables?.defs || []) declarations.set(`${spec.entityType}.${spec.name}`, spec)
  // Validate rules against configured templates, including temporarily disabled ones.
  for (const template of runtimeVariables?.saveTemplates || []) {
    const spec = saveSpec(template)
    if (spec) declarations.set(`PlayerSelf.${spec.name}`, spec)
  }
  const mirrorSpec = mirrorVariableSpec(mirrorCenter, variables)
  if (mirrorSpec) {
    assertMirrorFieldNames(mirrorSpec)
    declarations.set(`PlayerSelf.${mirrorSpec.name}`, mirrorSpec)
  }
  return {
    version: 1,
    ...logicEnabledField(raw, 'serverLogic'),
    ...(raw.playerCount !== undefined ? { playerCount: raw.playerCount } : {}),
    ...catalog,
    ...(variables ? { variables } : {}),
    ...(mirrorCenter !== undefined ? { mirrorCenter } : {}),
    rules: inputRules.map((rawRule, ruleIndex) => {
      if (!isPlainObject(rawRule)) throw new Error(`serverLogic.rules[${ruleIndex}] must be an object`)
      const label = `serverLogic.rules[${ruleIndex}]`
      const enabled = logicEnabledField(rawRule, label)
      if (!Array.isArray(rawRule.actions) || rawRule.actions.length === 0) {
        throw new Error(`${label}.actions must be a non-empty array`)
      }
      const event = rawRule.event === undefined ? 'signal' : String(rawRule.event)
      const callback = CENTER_CALLBACK_EVENTS.includes(event)
      if (!callback && event !== 'signal' && event !== 'entityCreated' && event !== 'customVariableChanged') {
        throw new Error(`${label}.event must be signal or entityCreated or customVariableChanged or one of ${CENTER_CALLBACK_EVENTS.join(', ')}`)
      }
      if (callback) {
        const entityType = requireLogicEntity(rawRule.entityType, label)
        const struct = event === 'notificationsReceived' && rawRule.struct
        const eventName = typeof rawRule.eventName === 'string' ? rawRule.eventName.trim() : ''
        if (!eventName && !struct) throw new Error(`${label}.eventName is required for mirror-center callback rules`)
        if (struct && !mirrorCenter?.notificationTemplates.some(t => t.struct === struct)) throw new Error(`${label}.struct: 未找到引用该结构体的通知模板`)
        const notificationStruct = struct && variables.structs.find(item => item.name === struct)
        const actions = rawRule.actions.map((action, actionIndex) => normalizeLogicAction(action, ruleIndex, actionIndex, { ...shared, event: 'centerCallback', callback: event, owner: entityType, notificationStruct }))
        return {
          id: String(rawRule.id || `callback-${ruleIndex + 1}`),
          ...enabled,
          event,
          ...(eventName ? { eventName } : {}),
          ...(struct ? { struct } : {}),
          entityType,
          actions,
        }
      }
      if (event === 'customVariableChanged') {
        const entityType = requireLogicEntity(rawRule.entityType, label)
        const name = requireName(rawRule.name)
        const eventSpec = variableDeclaration(declarations, entityType, name, label)
        const actions = rawRule.actions.map((action, actionIndex) => normalizeLogicAction(action, ruleIndex, actionIndex, { ...shared, event, eventSpec, owner: entityType }))
        return {
          id: String(rawRule.id || `changed-${ruleIndex + 1}`),
          ...enabled,
          event,
          entityType,
          name,
          actions,
        }
      }
      if (event === 'entityCreated') {
        const entityType = requireLogicEntity(rawRule.entityType, label)
        const actions = rawRule.actions.map((action, actionIndex) => normalizeLogicAction(action, ruleIndex, actionIndex, { ...shared, event, owner: entityType }))
        for (const action of actions) {
          if (action.kind !== 'setCustomVariable' && action.kind !== 'modifyStruct' && !CENTER_ACTION_KINDS.has(action.kind)) {
            throw new Error(`${label}: entityCreated only supports setCustomVariable or modifyStruct or mirror-center actions`)
          }
        }
        return { id: String(rawRule.id || `created-${ruleIndex + 1}`), ...enabled, event, entityType, actions }
      }
      const signalName = requireSignalName(rawRule.signalName)
      const entityType = rawRule.entityType === undefined ? undefined : requireLogicEntity(rawRule.entityType, label)
      const schema = catalog.signalSchemas?.find(item => item.name === signalName)
      const actions = rawRule.actions.map((action, actionIndex) => normalizeLogicAction(action, ruleIndex, actionIndex, { ...shared, event, schema, owner: entityType ?? 'Level' }))
      return {
        id: String(rawRule.id || `signal-${ruleIndex + 1}`),
        ...enabled,
        ...(entityType ? { entityType } : {}),
        signalName,
        actions,
      }
    }),
  }
}

function resolveResultValue(ref, entry) {
  if (!entry.result || typeof entry.result !== 'object') {
    throw new Error(`callback ${entry.eventName || ''} has no result`)
  }
  const result = entry.result
  const kind = ref.fromResult
  if (kind === 'eventName') return entry.eventName
  if (!Object.prototype.hasOwnProperty.call(result, kind)) {
    throw new Error(`callback ${entry.eventName || ''} result has no ${kind}`)
  }
  let value = result[kind]
  if (ref.index === undefined) return structuredClone(value)
  if (kind === 'mirrors') {
    const credentials = Array.isArray(result.credentials) ? result.credentials : []
    if (ref.index >= credentials.length) {
      throw new Error(`mirrors index ${ref.index} out of range (${credentials.length} credentials)`)
    }
    const credential = credentials[ref.index]
    const mirror = result.mirrors?.[credential]
    if (!mirror) throw new Error(`mirrors has no result for credential ${credential}`)
    if (ref.field === 'key' && ref.entry === undefined) return mirror.key
    if (ref.entry === undefined) return structuredClone(mirror)
    const rows = mirror.rows?.[String(ref.entry)]
    if (Array.isArray(rows) && ref.row === undefined) return structuredClone(rows)
    if (!Array.isArray(rows) || ref.row >= rows.length) {
      throw new Error(`mirror ${credential} entry ${ref.entry} row ${ref.row} out of range`)
    }
    const row = rows[ref.row]
    if (ref.field === undefined) return structuredClone(row)
    if (!Object.prototype.hasOwnProperty.call(row, ref.field)) {
      throw new Error(`mirror ${credential} entry ${ref.entry} row ${ref.row} has no field ${ref.field}`)
    }
    return structuredClone(row[ref.field])
  }
  if (kind === 'contents') {
    if (!Array.isArray(value) || ref.index >= value.length) {
      throw new Error(`contents index ${ref.index} out of range`)
    }
    value = structuredClone(value[ref.index])
    if (ref.field === undefined) return value
    if (!Object.prototype.hasOwnProperty.call(value, ref.field)) {
      throw new Error(`notification content has no field ${ref.field}`)
    }
    return structuredClone(value[ref.field])
  }
  if (kind === 'credentials' || kind === 'senders') {
    if (!Array.isArray(value) || ref.index >= value.length) {
      throw new Error(`${kind} index ${ref.index} out of range`)
    }
    return structuredClone(value[ref.index])
  }
  throw new Error(`fromResult ${kind} does not support index`)
}

function resolveLogicValue(spec, entry, { typed = false, readVariable, readPlayer }) {
  if (spec?.fromPlayer) return readPlayer(spec.fromPlayer, entry, typed)
  if (spec?.makeStruct) {
    // The declared target fills unconnected members and validates the entire value before it is stored.
    return Object.fromEntries(Object.entries(spec.makeStruct).map(([name, input]) => [name, resolveLogicValue(input, entry, { readVariable, readPlayer })]))
  }
  if (spec?.fromResult !== undefined) {
    const value = resolveResultValue(spec, entry)
    if (typed && spec.fromResult === 'mirrors' && entry.mirrorContext) {
      const pin = mirrorPin(entry.mirrorContext.mirrorCenter, entry.mirrorContext.variables, spec)
      if (pin) return { type: pin.type, value, spec: pin }
    }
    if (typed && spec.fromResult === 'contents' && entry.notificationStruct) {
      const pin = notificationPin(entry.notificationStruct, spec)
      return { type: pin.type, value, spec: pin }
    }
    const type = playerOutputType(spec)
    if (typed && type) return { type, value }
    return value
  }
  if (spec?.fromSignalParam !== undefined) {
    const values = typed ? entry.params : entry.values
    const key = spec.fromSignalParam
    const index = typeof key === 'number' ? key : entry.params.findIndex(item => item.name === key)
    if (index < 0 || index >= values.length) throw new Error(`signal ${entry.name} has no parameter at index ${key}`)
    const input = values[index]
    return structuredClone(typed ? { type: input.type, value: input.value } : input ?? null)
  }
  if (spec?.fromEvent !== undefined) {
    const value = entry[spec.fromEvent]
    if (value !== null && typeof value === 'object' && entry[`${spec.fromEvent}Type`] !== 'Vector3') {
      throw new Error(`custom variable ${entry.name} is not a scalar; fromEvent only supports scalars`)
    }
    if (typed && entry[`${spec.fromEvent}Type`]) return { type: entry[`${spec.fromEvent}Type`], value: structuredClone(value) }
    return structuredClone(value)
  }
  if (spec?.fromVariable !== undefined) {
    if (typeof readVariable !== 'function') throw new Error('custom variable references are not available here')
    return readVariable(spec.fromVariable, entry, typed)
  }
  return luaValueFromJson(spec)
}

function luaEntityForSlot(slot) {
  if (slot === 'Level') return 'Level'
  if (PLAYER_SLOTS.includes(slot)) return 'PlayerSelf'
  if (AVATAR_SLOTS.includes(slot)) return 'AvatarSelf'
  return slot
}

export function createServer(options = {}) {
  const bags = emptyBags()
  const meta = emptyBags()
  const inbound = []
  const outbound = []
  const pendingClient = []
  const pendingLogic = []
  const logs = []
  const runtimes = Array.from({ length: MAX_PLAYERS + 1 }, () => null)
  let seq = 1
  let clock = 0
  let onlineLatencyMs = Number(options.onlineLatencyMs || 0)
  if (!Number.isFinite(onlineLatencyMs) || onlineLatencyMs < 0) onlineLatencyMs = 0
  let logic = normalizeServerLogic(options.logic)
  let playerCount = normalizePlayerCount(options.playerCount ?? logic.playerCount)
  let viewPlayerIndex = normalizePlayerIndex(options.viewPlayerIndex, playerCount)
  let entitiesInitialized = false
  let playerSaves = options.playerSaves
  let template
  let initialPlayerSaves
  const inactiveSaveNames = new Set()
  let cascadeActive = 0
  let cascadeTotal = 0
  let cascadeLogged = false
  let center = cloneCenter(logic.mirrorCenter)
  const centerResults = []
  const pendingCenterCallbacks = []
  let drainingCenterCallbacks = false
  let centerRandomState = CENTER_RANDOM_SEED

  function cloneCenter(value) {
    return value === undefined ? undefined : structuredClone(value)
  }

  function centerRandom() {
    // mulberry32: deterministic within this server instance and re-seeded on reset.
    centerRandomState = (centerRandomState + 0x6d2b79f5) | 0
    let t = Math.imul(centerRandomState ^ (centerRandomState >>> 15), 1 | centerRandomState)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }

  function resetCenter() {
    center = cloneCenter(logic.mirrorCenter)
    centerResults.length = 0
    pendingCenterCallbacks.length = 0
    centerRandomState = CENTER_RANDOM_SEED
  }

  function remember(rows, row) {
    rows.push(row)
    if (rows.length > 1000) rows.shift()
  }

  function describeValue(value) {
    if (Array.isArray(value)) return `[${value.length}]`
    if (value && typeof value === 'object') return `{${Object.keys(value).slice(0, 5).join(', ')}}`
    return String(value).slice(0, 120)
  }

  function log(level, text) {
    remember(logs, {
      source: 'server',
      level: String(level || 'engine'),
      text: String(text),
      time: clock,
    })
  }

  function syncRuntimeClock(playerIndex) {
    const rt = runtimes[playerIndex || viewPlayerIndex]
    const time = Number(rt?.clock?.time)
    if (Number.isFinite(time)) clock = time
  }

  function record(entityType, name, value, type, spec) {
    if (!Object.hasOwn(bags[entityType], name) && Object.keys(bags[entityType]).length >= 500) {
      throw new Error(`${entityType}.${name}: 每个实体最多 500 个自定义变量`)
    }
    bags[entityType][name] = !spec && typeof value === 'object' ? structuredClone(value) : value
    meta[entityType][name] = { type: type || inferType(value) || meta[entityType][name]?.type || '', spec }
  }

  function initializeVariables() {
    const vars = logic.variables ? resolveVariables(logic.variables) : undefined
    // The generated mirror variable has no default: the platform creates it as
    // soon as the template is enabled, but a read before the first write still
    // has no value. Register only its schema so nodes can validate writes.
    const mirrorSpec = mirrorVariableSpec(logic.mirrorCenter, logic.variables)
    if (mirrorSpec) {
      for (const slot of PLAYER_SLOTS.slice(0, playerCount)) {
        meta[slot][mirrorSpec.name] = { type: mirrorSpec.type, spec: mirrorSpec }
      }
    }
    if (!vars) return
    template = activeTemplate(vars)
    for (const other of vars.saveTemplates) {
      if (other === template) continue
      const spec = saveSpec(other)
      if (spec) inactiveSaveNames.add(spec.name)
    }
    for (const spec of vars.defs) {
      const slots = spec.entityType === 'Level' ? ['Level'] : PLAYER_SLOTS.slice(0, playerCount)
      for (const slot of slots) record(slot, spec.name, structuredClone(spec.default), spec.type, spec)
    }
    const spec = saveSpec(template)
    if (!spec) return
    for (const slot of PLAYER_SLOTS.slice(0, playerCount)) {
      const entries = readPlayerSave(template, slot, playerSaves?.[slot], log)
      record(slot, spec.name, entries[spec.name], spec.type, spec)
    }
  }

  function applyIntRange(entityType, name, value) {
    if (typeof value !== 'bigint' && !Number.isInteger(value)) return { ok: true, value }
    if (value >= INT_MIN && value <= INT_MAX) return { ok: true, value: Number(value) }
    log('engine', `Int custom variable ${entityType}.${name} out of range ${value}; keeping previous legal value`)
    return { ok: false, value: bags[entityType][name] }
  }

  // Only manual operations omit the relative seat. Zero is the Level scope.
  function relativeSeat(index) {
    if (index === 0) throw new Error('Level has no PlayerSelf')
    return index ?? viewPlayerIndex
  }

  function resolveSlot(entityType, relativePlayerIndex) {
    const et = requireEntity(entityType)
    if (et === 'PlayerSelf') return playerEntity(relativeSeat(relativePlayerIndex))
    if (et === 'AvatarSelf') return avatarEntity(relativeSeat(relativePlayerIndex))
    return et
  }

  function notifySlot(slot, name, before, after) {
    const luaEntity = luaEntityForSlot(slot)
    const snapshotBefore = structuredClone(before)
    const snapshotAfter = structuredClone(after)
    if (slot === 'Level') {
      for (let i = 1; i <= playerCount; i += 1) {
        const rt = runtimes[i]
        if (rt && typeof rt.notifyVarHandlers === 'function') rt.notifyVarHandlers('Level', name, snapshotBefore, snapshotAfter)
      }
    } else {
      const index = playerIndexOf(slot)
      if (index) {
        const rt = runtimes[index]
        if (rt && typeof rt.notifyVarHandlers === 'function') rt.notifyVarHandlers(luaEntity, name, snapshotBefore, snapshotAfter)
      }
    }
    const eventSpec = meta[slot][name]?.spec
    runLogic({
      event: 'customVariableChanged',
      entityType: slot,
      name,
      before: snapshotBefore,
      after: snapshotAfter,
      beforeType: eventSpec?.type,
      afterType: eventSpec?.type,
      playerIndex: playerIndexOf(slot),
    })
  }

  function readPlayer(ref, entry, typed) {
    const slot = resolveSlot(ref.entityType, entry.playerIndex)
    const seat = playerIndexOf(slot)
    if (!seat || seat > playerCount) throw new Error(`${slot}: 玩家未入场`)
    let player = center?.players.find(item => item.seat === seat)
    // Unbound seats get a session-only identity. Never alias an offline fixture.
    if (!player) {
      let credential = `@trial:${seat}`
      while (center?.players.some(item => item.credential === credential)) credential += '_'
      player = { seat, credential, nickname: slot }
      center?.players.push(player)
    }
    const value = player[ref.field]
    return typed ? { type: playerOutputType({ fromPlayer: ref }), value } : value
  }

  function resolveKey(spec, key, entry) {
    return valueReferenceKind(key) ? dictionaryKey(spec, resolveLogicValue(key, entry, { readVariable, readPlayer }), 'key') : key
  }

  function readVariable(ref, entry, typed) {
    const slot = resolveSlot(ref.entityType, entry.playerIndex)
    if (!Object.prototype.hasOwnProperty.call(bags[slot], ref.name)) {
      throw new Error(`custom variable ${slot}.${ref.name} 不存在`)
    }
    let value = bags[slot][ref.name]
    let spec = meta[slot][ref.name]?.spec
    if (ref.key !== undefined) {
      const key = resolveKey(spec, ref.key, entry)
      spec = dictValueSchema(spec)
      // 以键查询字典值 returns the declared type's default without inserting the key.
      value = Object.hasOwn(value, key) ? value[key] : validateValue(spec, undefined, `${slot}.${ref.name}`)
    }
    if (ref.index !== undefined) {
      if (!Array.isArray(value)) throw new Error(`${slot}.${ref.name} 不是列表，不能使用 index`)
      if (!Number.isSafeInteger(ref.index) || ref.index < 0 || ref.index >= value.length) {
        throw new Error(`${slot}.${ref.name} 索引 ${ref.index} 越界`)
      }
      value = value[ref.index]
      if (spec?.type === 'StructList') spec = { type: 'Struct', struct: spec.struct, fields: spec.fields }
      else if (spec?.type?.endsWith('List')) spec = { type: spec.type.slice(0, -4) }
    }
    if (ref.field !== undefined) {
      if (!value || typeof value !== 'object' || Array.isArray(value)) {
        throw new Error(`${slot}.${ref.name} 不是结构体，不能读取字段 ${ref.field}`)
      }
      if (!Object.prototype.hasOwnProperty.call(value, ref.field)) {
        throw new Error(`${slot}.${ref.name} 找不到字段 ${ref.field}`)
      }
      value = value[ref.field]
      if (spec && spec.type === 'Struct') {
        spec = (spec.fields || []).find(field => field.name === ref.field) || spec
      }
    }
    const copied = structuredClone(value)
    if (typed) return { type: spec?.type || inferType(copied), value: copied, spec }
    return copied
  }

  function modifyStructValue(slot, name, index, field, value) {
    const key = requireName(name)
    if (!Object.prototype.hasOwnProperty.call(bags[slot], key)) throw new Error(`${slot}.${key} 不存在`)
    const spec = meta[slot][key]?.spec
    const current = bags[slot][key]
    let next
    if (spec) {
      if (spec.type === 'StructList') {
        if (!Array.isArray(current)) throw new Error(`${slot}.${key} 不是结构体列表`)
        if (!Number.isSafeInteger(index) || index < 0 || index >= current.length) {
          throw new Error(`${slot}.${key} 索引 ${index} 越界`)
        }
        next = current.slice()
        next[index] = { ...current[index], [field]: value }
      } else {
        if (index !== undefined) throw new Error(`${slot}.${key} 是结构体，不需要 index`)
        if (!current || typeof current !== 'object' || Array.isArray(current)) throw new Error(`${slot}.${key} 不是结构体`)
        next = { ...current, [field]: value }
      }
      return api.setVar(slot, key, next, { notify: false })
    }
    if (Array.isArray(current)) {
      if (!Number.isSafeInteger(index) || index < 0 || index >= current.length) {
        throw new Error(`${slot}.${key} 索引 ${index} 越界`)
      }
      next = current.slice()
      next[index] = { ...current[index], [field]: value }
    } else if (isPlainObject(current)) {
      if (index !== undefined) throw new Error(`${slot}.${key} 不是列表，不能使用 index`)
      next = { ...current, [field]: value }
    } else {
      throw new Error(`${slot}.${key} 不是结构体`)
    }
    record(slot, key, next, meta[slot][key]?.type || inferType(next), meta[slot][key]?.spec)
    return structuredClone(next)
  }

  function deliveryPlayers(target, relativePlayerIndex) {
    const resolved = requireClientSignalTarget(target)
    if (resolved === 'AllPlayers') return Array.from({ length: playerCount }, (_, i) => i + 1)
    if (resolved === 'PlayerSelf') return [relativeSeat(relativePlayerIndex)]
    return [playerIndexOf(resolved)]
  }

  function ruleMatchesEvent(rule, entry) {
    if (rule.event !== entry.event) return false
    if (entry.event === 'entityCreated') {
      const entity = rule.entityType === 'PlayerSelf' ? playerEntity(entry.playerIndex) : rule.entityType
      return entity === entry.entityType
    }
    if (entry.event === 'customVariableChanged') {
      if (rule.name !== entry.name) return false
      if (rule.entityType === 'Level') return entry.entityType === 'Level'
      if (rule.entityType === 'PlayerSelf') return PLAYER_SLOTS.includes(entry.entityType)
      return rule.entityType === entry.entityType
    }
    if (CENTER_CALLBACK_EVENTS.includes(entry.event)) {
      // With a concrete notification struct, the request name is an output
      // pin, not a second subscription key. Legacy rules still filter by name.
      if (rule.struct ? rule.struct !== entry.struct : rule.eventName !== entry.eventName) return false
      if (rule.entityType === 'Level') return entry.entityType === 'Level'
      if (rule.entityType === 'PlayerSelf') return PLAYER_SLOTS.includes(entry.entityType)
      return rule.entityType === entry.entityType
    }
    return rule.signalName === entry.name
  }

  function* listeners(entry) {
    for (const rule of logic.rules) {
      if (rule.enabled === false || !ruleMatchesEvent(rule, entry)) continue
      if (CENTER_CALLBACK_EVENTS.includes(entry.event)) {
        yield [rule, entry]
        if (entry.event === 'notificationsReceived') return
        continue
      }
      // Keep one inbound record. Only the relative player of the listener changes.
      if (entry.direction !== 'inbound' || !rule.entityType || rule.entityType === 'Level') {
        yield [rule, entry]
      } else if (rule.entityType === 'PlayerSelf') {
        for (let i = 1; i <= playerCount; i++) yield [rule, { ...entry, playerIndex: i }]
      } else {
        const index = playerIndexOf(rule.entityType)
        if (index <= playerCount) yield [rule, { ...entry, playerIndex: index }]
      }
    }
  }

  function ruleInitiator(rule, entry) {
    if (CENTER_CALLBACK_EVENTS.includes(entry.event)) return entry.entityType
    if (rule.entityType === 'Level') return 'Level'
    if (PLAYER_SLOTS.includes(rule.entityType)) return rule.entityType
    if (rule.entityType === 'PlayerSelf') return playerEntity(relativeSeat(entry.playerIndex))
    return 'Level'
  }

  function prepareCenterRequest(action, entry) {
    const request = { ...action }
    const resolve = input => resolveLogicValue(input, entry, { readVariable, readPlayer })
    if (valueReferenceKind(request.credentials)) {
      request.credentials = [...new Set(validateValue('PlayerCredentialList', resolve(request.credentials), 'credentials'))]
    }
    const actor = action.kind === 'sendNotification' ? 'from' : 'to'
    if (request[actor] === 'PlayerSelf') request[actor] = readPlayer({ entityType: 'PlayerSelf', field: 'credential' }, entry)
    if (action.kind === 'sendNotification' || action.kind === 'requestFriendCredentials') {
      if (!center.players.some(p => p.credential === request[actor] && p.seat && p.seat <= playerCount)) throw new Error('需要局内玩家实体')
    }
    if (valueReferenceKind(request.to)) request.to = validateValue('PlayerCredential', resolve(request.to), 'to')
    if (request.contentSource) {
      const { struct } = center.notificationTemplates.find(row => row.id === request.configId)
      const { fields } = logic.variables.structs.find(row => row.name === struct)
      request.content = validateValue({ type: 'Struct', struct, fields }, resolve(request.contentSource), 'content')
    }
    return request
  }

  function drainCenterCallbacks() {
    if (drainingCenterCallbacks) return
    drainingCenterCallbacks = true
    let processed = 0
    try {
      while (pendingCenterCallbacks.length > 0) {
        if (processed >= MAX_CENTER_CALLBACKS) {
          log('error', `center callback limit exceeded (${MAX_CENTER_CALLBACKS}): possible infinite loop; 镜像回调上限`)
          pendingCenterCallbacks.length = 0
          break
        }
        processed += 1
        const record = pendingCenterCallbacks.shift()
        if (record.event === 'mirrorReceived') record.mirrorContext = logic
        if (record.inbox) {
          // Consume only when the event reaches a live recipient and a matching node.
          const { to, configId } = record.inbox
          record.struct = center.notificationTemplates.find(t => t.id === configId).struct
          record.notificationStruct = logic.variables.structs.find(item => item.name === record.struct)
          const seat = center.players.find(p => p.credential === to)?.seat
          const live = seat && seat <= playerCount
          const handled = live && logic.rules.some(rule => rule.enabled !== false && ruleMatchesEvent(rule, record))
          record.result = handled ? executeCenterAction(center, record.inbox, record.playerIndex)
            : { success: !!live, configId, contents: [], senders: [], count: 0 }
          record.result.recipient = live ? seat : 0
        }
        const { result, event, eventName, entityType } = record
        result.status = result.success ? 'success' : result.reason || 'failed'
        remember(centerResults, { event, eventName, entityType, ...result })
        runLogic(record)
      }
    } finally {
      drainingCenterCallbacks = false
    }
  }

  function runLogic(trigger) {
    if (logic.enabled === false) return
    if (cascadeActive === 0) {
      cascadeTotal = 0
      cascadeLogged = false
    }
    if (trigger.event === 'customVariableChanged') {
      if (cascadeTotal >= MAX_LOGIC_CASCADE) {
        if (!cascadeLogged) {
          cascadeLogged = true
          log('error', `logic cascade limit exceeded (${MAX_LOGIC_CASCADE}): possible infinite recursion; 级联上限`)
        }
        return
      }
      cascadeTotal += 1
    }
    cascadeActive += 1
    try {
      for (const [rule, entry] of listeners(trigger)) {
        log('info', `logic ${rule.id} [${ruleInitiator(rule, entry)}] ${entry.event || entry.direction} ${entry.eventName || entry.name || ''}`)
        for (const action of rule.actions) {
          if (action.kind === 'setCustomVariable') {
            const slot = resolveSlot(action.entityType, entry.playerIndex)
            if (slot !== 'Level' && inactiveSaveNames.has(action.name)) continue
            try {
              const ref = action.value
              // A dynamic variable has no target declaration to recover the type
              // from. Carry the pin's schema, including dictionary key types.
              const dynamic = !action.variableType && !meta[slot][action.name]?.spec
              const typed = dynamic && (ref?.fromResult === 'contents' || (ref?.fromResult === 'mirrors' && ref.entry !== undefined) || ['fromVariable', 'fromSignalParam', 'fromEvent'].includes(valueReferenceKind(ref)))
              let value = resolveLogicValue(ref, entry, { readVariable, readPlayer, typed })
              let sourceSpec
              if (typed && value?.type && Object.hasOwn(value, 'value')) {
                // Untyped integer writes use applyIntRange, including the
                // existing keep-previous-value policy for 64-bit input.
                if (value.type !== 'Int') sourceSpec = value.spec || simpleSpec(value.type)
                value = value.value
              } else if (dynamic && ref?.fromResult === 'nicknames') {
                sourceSpec = { type: 'Dict', keyType: 'PlayerCredential', valueType: 'String' }
              }
              // Query records use entry numbers, while the generated Struct uses member names.
              if (isMirrorSpec(meta[slot][action.name]?.spec) && ref?.fromResult === 'mirrors' &&
                  ref.index !== undefined && ref.entry === undefined && ref.field === undefined) {
                const template = activeMirrorTemplate(center)
                const fields = template.entries.map(item => [mirrorEntryName(item), value.rows[item.index]])
                value = { [MIRROR_PRIMARY_FIELD]: value.key, ...Object.fromEntries(fields) }
              }
              if (action.key !== undefined) {
                const key = resolveKey(meta[slot][action.name]?.spec, action.key, entry)
                value = { ...bags[slot][action.name], [key]: value }
              }
              if (action.row || action.index !== undefined) {
                const rows = bags[slot][action.name]
                const index = action.index ?? (action.row - 1)
                if (!rows?.[index]) throw new Error(`${slot}.${action.name} 第 ${index + 1} 行不存在`)
                value = rows.with(index, action.row ? { ...rows[index], [action.field]: value } : value)
              }
              api.setVar(slot, action.name, value, {
                type: action.variableType,
                sourceSpec,
                notify: action.notify !== false,
                playerIndex: entry.playerIndex,
              })
              log('info', `logic ${rule.id}: set ${action.entityType}.${action.name}`)
            } catch (error) {
              log('error', `logic ${rule.id}: ${error.message}`)
            }
            continue
          }
          if (action.kind === 'modifyStruct') {
            const slot = resolveSlot(action.entityType, entry.playerIndex)
            if (slot !== 'Level' && inactiveSaveNames.has(action.name)) continue
            try {
              const value = resolveLogicValue(action.value, entry, { readVariable, readPlayer })
              modifyStructValue(slot, action.name, action.index, action.field, value)
              log('info', `logic ${rule.id}: modify ${action.entityType}.${action.name}.${action.field}`)
            } catch (error) {
              log('error', `logic ${rule.id}: ${error.message}`)
            }
            continue
          }
          if (CENTER_ACTION_KINDS.has(action.kind)) {
            try {
              const request = prepareCenterRequest(action, entry)
              const inbox = action.kind === 'requestNotifications' ? request : undefined
              const result = inbox ? undefined : executeCenterAction(center, request, entry.playerIndex ?? 0, centerRandom)
              const callbackEvent = CENTER_CALLBACK[action.kind]
              const entityType = ruleInitiator(rule, entry)
              const eventName = action.eventName
              const record = {
                event: callbackEvent,
                eventName,
                entityType,
                playerIndex: playerIndexOf(entityType),
                inbox,
                result,
              }
              pendingCenterCallbacks.push(record)
              log(result?.success === false ? 'warn' : 'info', `logic ${rule.id}: ${action.kind} -> ${callbackEvent} ${eventName} (${entityType}) ${result?.reason || ''}`)
            } catch (error) {
              log('error', `logic ${rule.id}: ${error.message}`)
            }
            continue
          }
          if (action.kind === 'sendClientScriptSignal') {
            try {
              const params = action.params.map((value) => resolveLogicValue(value, entry, { typed: true, readVariable, readPlayer }))
              api.sendToClient(action.signalName, params, { target: action.target, playerIndex: entry.playerIndex })
              log('info', `logic ${rule.id}: sent ${action.signalName} to ${action.target}`)
            } catch (error) {
              log('error', `logic ${rule.id}: ${error.message}`)
            }
          }
        }
      }
    } finally {
      cascadeActive -= 1
    }
    if (cascadeActive === 0) drainCenterCallbacks()
  }

  function bindRuntime(runtime, playerIndex) {
    if (!runtime) return
    runtime.serverBridge = {
      get playerCount() { return playerCount },
      getVar: (entityType, name) => api.getVar(entityType, name, { playerIndex }),
      getVarSpec: (entityType, name) => meta[resolveSlot(entityType, playerIndex)][name]?.spec,
      setVar: (entityType, name, value) => api.setVar(entityType, name, value, { playerIndex }),
      receiveFromClient: (signalName, params) => api.receiveFromClient(signalName, params, { playerIndex, deferLogic: true }),
    }
  }

  function unbindRuntime(runtime) {
    if (runtime) runtime.serverBridge = null
  }

  const api = {
    ENTITY_TYPES,
    ALL_ENTITY_TYPES,
    CLIENT_SIGNAL_TARGETS,
    get clock() { return clock },
    get playerCount() { return playerCount },
    get viewPlayerIndex() { return viewPlayerIndex },
    get initialPlayerSaves() { return initialPlayerSaves },
    setClock(time) {
      clock = Number(time) || 0
    },
    setPlayerCount(next) {
      playerCount = normalizePlayerCount(next)
      if (viewPlayerIndex > playerCount) viewPlayerIndex = playerCount
      return playerCount
    },
    setViewPlayerIndex(next) {
      viewPlayerIndex = normalizePlayerIndex(next, playerCount)
      return viewPlayerIndex
    },

    initializeEntities() {
      if (entitiesInitialized) return
      initializeVariables()
      entitiesInitialized = true
      initialPlayerSaves = api.exportSaves()
      // Simulator lifecycle policy: Level, then the participating player seats,
      // before any client script starts. Viewing another seat is not creation.
      runLogic({ event: 'entityCreated', entityType: 'Level', playerIndex: 0 })
      for (let index = 1; index <= playerCount; index += 1) {
        runLogic({ event: 'entityCreated', entityType: playerEntity(index), playerIndex: index })
      }
    },

    exportSaves() {
      if (!template || !entitiesInitialized) return null
      return Object.fromEntries(PLAYER_SLOTS.slice(0, playerCount).map(slot => [slot, exportPlayerSave(template, bags[slot])]))
    },

    log(level, text) {
      log(level, text)
    },

    defineVar(entityType, name, spec = {}, { playerIndex } = {}) {
      const slot = resolveSlot(entityType, playerIndex)
      const key = requireName(name)
      if (PLAYER_SLOTS.includes(slot)) assertCustomPlayerName(key, slot)
      if (Object.prototype.hasOwnProperty.call(bags[slot], key)) {
        throw new Error(`custom variable already exists: ${slot}.${key}`)
      }
      const type = spec.type ? String(spec.type) : inferType(spec.value ?? spec.defaultValue)
      if (type && !VAR_TYPES.includes(type)) throw new Error(`unsupported custom variable type: ${type}`)
      // Old config.vars may contain untyped dictionaries/structs without a schema.
      const declared = spec.type && (type === 'Dict' ? spec.keyType : type.startsWith('Struct') ? spec.fields : true)
      const fallback = declared ? defaultForType(type) : null
      const initial = spec.value !== undefined ? spec.value : (spec.defaultValue !== undefined ? spec.defaultValue : spec.default ?? fallback)
      const value = declared ? validateSpecValue(spec, initial, `${slot}.${key}`) : initial
      record(slot, key, value, type, declared ? structuredClone(spec) : undefined)
      return api.getVar(slot, key)
    },

    getVar(entityType, name, { playerIndex } = {}) {
      const slot = resolveSlot(entityType, playerIndex)
      const key = requireName(name)
      if (!Object.prototype.hasOwnProperty.call(bags[slot], key)) {
        log('engine', `GetGlobalCustomVariableValue missing ${slot}.${key}; returning nil (simulator policy)`)
        return undefined
      }
      const value = bags[slot][key]
      return typeof value === 'object' ? structuredClone(value) : value
    },

    setVar(entityType, name, value, { notify = true, type, playerIndex, sourceSpec } = {}) {
      const slot = resolveSlot(entityType, playerIndex)
      const key = requireName(name)
      const spec = meta[slot][key]?.spec ?? simpleSpec(type) ?? sourceSpec
      const before = bags[slot][key]
      if (Array.isArray(value) && value.length > MAX_LIST_LENGTH) throw new Error(`${slot}.${key} exceeds ${MAX_LIST_LENGTH} list elements (got ${value.length})`)
      if (PLAYER_SLOTS.includes(slot) && inactiveSaveNames.has(key)) throw new Error(`${key} 所属的存档模板未启用`)
      if (PLAYER_SLOTS.includes(slot) && !meta[slot][key]?.spec) assertCustomPlayerName(key, slot)
      if (spec) {
        if (type && type !== spec.type) throw new Error(`${slot}.${key} 已声明为 ${spec.type}`)
        const next = validateSpecValue(spec, value, `${slot}.${key}`)
        if (spec.maxRows) {
          saveEntries(template, { ...bags[slot], [key]: next }, (path, beforeValue, afterValue) => {
            if (path === key || path.startsWith(`${key}[`)) log('warn', `${slot}.${path} 保存时将截断：${beforeValue} → ${afterValue}`)
          })
        }
        record(slot, key, next, spec.type, spec)
        log('info', `${slot}.${key} ${describeValue(before)} → ${describeValue(next)}`)
        if (notify) notifySlot(slot, key, before, next)
        return structuredClone(next)
      }
      const declared = type || meta[slot][key]?.type || inferType(value)
      if (declared && !VAR_TYPES.includes(declared) && declared !== '') {
        throw new Error(`unsupported custom variable type: ${declared}`)
      }
      let next = value
      if (declared === 'Int' || (declared === '' && typeof value === 'number' && Number.isInteger(value))) {
        const ranged = applyIntRange(slot, key, value)
        next = ranged.value
        if (!ranged.ok) return next
      }
      record(slot, key, next, declared)
      log('info', `${slot}.${key} ${describeValue(before)} → ${describeValue(next)}`)
      if (notify) notifySlot(slot, key, before, next)
      return next
    },

    listVars(entityType) {
      const types = entityType ? [resolveSlot(entityType)] : ['Level', ...Array.from({ length: playerCount }, (_, i) => playerEntity(i + 1)), ...Array.from({ length: playerCount }, (_, i) => avatarEntity(i + 1))]
      const out = []
      for (const et of types) {
        for (const name of Object.keys(bags[et])) {
          out.push({
            entityType: et,
            name,
            type: meta[et][name]?.type || '',
            value: luaValueToJson(bags[et][name]),
          })
        }
      }
      return out
    },

    receiveFromClient(name, params = [], { playerIndex, deferLogic = false } = {}) {
      const sender = normalizePlayerIndex(playerIndex || viewPlayerIndex, playerCount)
      syncRuntimeClock(sender)
      const signalName = requireSignalName(name)
      let parameters
      try { parameters = typedParams(params, logic, signalName) } catch (error) {
        log('error', `Player${sender} → ${signalName}: ${error.message}`)
        return null
      }
      const entry = {
        id: seq++,
        direction: 'inbound',
        name: signalName,
        params: parameters,
        values: parameters.map(row => row.value),
        time: clock,
        playerIndex: sender,
        from: playerEntity(sender),
      }
      remember(inbound, entry)
      log('info', `${entry.from} → Server ${signalName}(${entry.values.map(describeValue).join(', ')})`)
      // The sending runtime belongs to the trace only. Player listeners bind their own seat.
      // VAR73/SIGNAL73B: both writes and replies happen after SendSignal.
      // Capture typed inputs now; defer only signals from the runtime bridge.
      const trigger = { direction: 'inbound', name: signalName, params: parameters, values: entry.values, playerIndex: 0 }
      if (deferLogic) pendingLogic.push(trigger)
      else runLogic(trigger)
      return entry
    },

    sendToClient(name, params = [], { target = 'PlayerSelf', playerIndex } = {}) {
      const signalName = requireSignalName(name)
      const clientTarget = requireClientSignalTarget(target)
      const players = deliveryPlayers(clientTarget, playerIndex)
      const parameters = typedParams(params, logic, signalName)
      const entry = {
        id: seq++,
        direction: 'outbound',
        name: signalName,
        params: parameters,
        values: parameters.map(row => row.value),
        time: clock,
        target: clientTarget,
        players,
        deliverAt: clock + (onlineLatencyMs / 1000),
        delivered: false,
      }
      remember(outbound, entry)
      log('info', `Server → ${players.map(n => `Player${n}`).join(', ')} ${signalName}(${entry.values.map(describeValue).join(', ')})`)
      if (onlineLatencyMs === 0) api.deliver(entry)
      else pendingClient.push(entry)
      return entry
    },

    getLogic() {
      return cloneJson(logic)
    },

    setLogic(next) {
      logic = normalizeServerLogic(next)
      resetCenter()
      return api.getLogic()
    },

    deliver(entry) {
      if (!entry || entry.delivered) return
      entry.delivered = true
      const players = Array.isArray(entry.players) && entry.players.length
        ? entry.players
        : deliveryPlayers(entry.target)
      for (const index of players) {
        const rt = runtimes[index]
        if (rt && typeof rt.sendClientSignal === 'function') {
          const params = structuredClone(entry.params)
          rt.sendClientSignal(entry.name, params.map(row => row.value), params)
        }
      }
    },

    flush(time) {
      if (time !== undefined) clock = Number(time) || 0
      // A handler can send again. Leave that new batch for the next boundary.
      for (const trigger of pendingLogic.splice(0)) runLogic(trigger)
      const ready = []
      // Repeated frame additions and a single latency addition can round to
      // opposite sides of the same deadline (e.g. 3 frames at 30 Hz).
      const cutoff = clock + 8 * Number.EPSILON * Math.max(1, Math.abs(clock))
      for (let i = pendingClient.length - 1; i >= 0; i -= 1) {
        if (pendingClient[i].deliverAt <= cutoff) {
          ready.push(pendingClient.splice(i, 1)[0])
        }
      }
      ready.sort((a, b) => a.id - b.id)
      for (const entry of ready) api.deliver(entry)
      return ready
    },

    inbound() {
      return inbound.slice()
    },

    outbound() {
      return outbound.slice()
    },

    loadConfig(config) {
      if (config == null) return
      if (typeof config !== 'object') throw new Error('server config must be an object')
      if (config.graph && !Array.isArray(config.nodes)) {
        throw new Error('unsupported server node graph: v1 only accepts custom variables and signals')
      }
      for (const node of config.nodes || []) {
        const kind = nodeKind(node)
        if (!SIGNAL_OR_VAR_NODES.has(kind)) {
          throw new Error(`unsupported server node: ${kind || JSON.stringify(node)}. v1 only supports custom variables and signals`)
        }
      }
      if (config.onlineLatencyMs !== undefined) {
        const ms = Number(config.onlineLatencyMs)
        if (!Number.isFinite(ms) || ms < 0) throw new Error('onlineLatencyMs must be a non-negative finite number')
        onlineLatencyMs = ms
      }
      if (config.playerCount !== undefined) api.setPlayerCount(config.playerCount)
      if (config.viewPlayerIndex !== undefined) api.setViewPlayerIndex(config.viewPlayerIndex)
      if (config.playerSaves !== undefined) playerSaves = config.playerSaves
      if (config.logic !== undefined || config.serverLogic !== undefined) {
        api.setLogic(config.logic ?? config.serverLogic)
      }
      for (const row of config.vars || []) {
        const slot = resolveSlot(row.entityType)
        const key = requireName(row.name)
        if (Object.prototype.hasOwnProperty.call(bags[slot], key)) {
          api.setVar(slot, key, luaValueFromJson(row.value ?? row.defaultValue), { notify: false, type: row.type })
        } else {
          api.defineVar(slot, key, { ...row, value: luaValueFromJson(row.value), defaultValue: luaValueFromJson(row.defaultValue) })
        }
      }
    },

    attachRuntime(next, { playerIndex = 1 } = {}) {
      const index = normalizePlayerIndex(playerIndex, MAX_PLAYERS)
      if (runtimes[index] && runtimes[index] !== next) unbindRuntime(runtimes[index])
      runtimes[index] = next || null
      bindRuntime(runtimes[index], index)
      return api
    },

    attachRuntimes(list) {
      api.detachRuntime()
      const rows = Array.isArray(list) ? list : []
      for (let i = 0; i < rows.length && i < MAX_PLAYERS; i += 1) {
        runtimes[i + 1] = rows[i] || null
        bindRuntime(runtimes[i + 1], i + 1)
      }
      return api
    },

    detachRuntime() {
      for (let i = 1; i <= MAX_PLAYERS; i += 1) {
        unbindRuntime(runtimes[i])
        runtimes[i] = null
      }
    },

    snapshot({ historyLimit = Infinity, logLimit = historyLimit } = {}) {
      if (historyLimit !== Infinity && (!Number.isSafeInteger(historyLimit) || historyLimit < 0)) throw new Error('historyLimit must be a non-negative integer')
      const recent = rows => historyLimit === Infinity ? rows : rows.slice(Math.max(0, rows.length - historyLimit))
      const viewPlayer = playerEntity(viewPlayerIndex)
      const viewAvatar = avatarEntity(viewPlayerIndex)
      const vars = {
        Level: {},
        PlayerSelf: {},
        AvatarSelf: {},
      }
      for (const name of Object.keys(bags.Level)) {
        vars.Level[name] = { type: meta.Level[name]?.type || '', value: luaValueToJson(bags.Level[name]) }
      }
      for (const name of Object.keys(bags[viewPlayer])) {
        vars.PlayerSelf[name] = { type: meta[viewPlayer][name]?.type || '', value: luaValueToJson(bags[viewPlayer][name]) }
      }
      for (const name of Object.keys(bags[viewAvatar])) {
        vars.AvatarSelf[name] = { type: meta[viewAvatar][name]?.type || '', value: luaValueToJson(bags[viewAvatar][name]) }
      }
      for (let i = 1; i <= playerCount; i += 1) {
        const player = playerEntity(i)
        const avatar = avatarEntity(i)
        vars[player] = {}
        vars[avatar] = {}
        for (const name of Object.keys(bags[player])) {
          vars[player][name] = { type: meta[player][name]?.type || '', value: luaValueToJson(bags[player][name]) }
        }
        for (const name of Object.keys(bags[avatar])) {
          vars[avatar][name] = { type: meta[avatar][name]?.type || '', value: luaValueToJson(bags[avatar][name]) }
        }
      }
      const snapshot = {
        clock,
        onlineLatencyMs,
        playerCount,
        viewPlayerIndex,
        logic: api.getLogic(),
        vars,
        inbound: recent(inbound).map((row) => ({
          id: row.id,
          name: row.name,
          params: luaValueToJson(row.params),
          values: luaValueToJson(row.values),
          time: row.time,
          playerIndex: row.playerIndex,
          from: row.from,
        })),
        outbound: recent(outbound).map((row) => ({
          id: row.id,
          name: row.name,
          params: luaValueToJson(row.params),
          values: luaValueToJson(row.values),
          time: row.time,
          target: row.target,
          players: Array.isArray(row.players) ? row.players.slice() : [],
          deliverAt: row.deliverAt,
          delivered: !!row.delivered,
        })),
        logs: logs.slice(Math.max(0, logs.length - logLimit)).map((row) => ({
          source: 'server',
          level: row.level,
          text: row.text,
          time: row.time,
        })),
      }
      if (center !== undefined) {
        snapshot.mirrorCenter = structuredClone(center)
        snapshot.centerResults = cloneJson(recent(centerResults))
      }
      return snapshot
    },

    reset() {
      for (const et of ALL_ENTITY_TYPES) {
        for (const key of Object.keys(bags[et])) delete bags[et][key]
        for (const key of Object.keys(meta[et])) delete meta[et][key]
      }
      inbound.length = 0
      outbound.length = 0
      pendingClient.length = 0
      pendingLogic.length = 0
      logs.length = 0
      seq = 1
      clock = 0
      entitiesInitialized = false
      template = undefined
      playerSaves = undefined
      initialPlayerSaves = undefined
      inactiveSaveNames.clear()
      resetCenter()
    },

    destroy() {
      api.detachRuntime()
      api.reset()
    },
  }

  if (options.config) api.loadConfig(options.config)
  for (const row of options.vars || []) api.defineVar(row.entityType, row.name, row)
  return api
}

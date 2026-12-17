import { MAX_LIST_LENGTH, SAVE_FIELD_TYPES, dictionaryKey, validateValue } from './variables.js'

// Project fixtures are copied before play. Both the editor's simulator and the
// graph use the same operations on their own copy, never on the source data.
export function emptyMirrorCenter() {
  return { players: [], entries: [], mirrors: [], notificationTemplates: [], notifications: [] }
}

export function acceptsNotification(schema) {
  return schema.fields.every(field => SAVE_FIELD_TYPES.includes(field.type))
}

function object(value, path) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(`${path}: expected an object`)
  return value
}

function text(value, path) {
  if (typeof value !== 'string' || !value.trim()) throw new Error(`${path}: required`)
  return validateValue('String', value.trim(), path)
}

function number(value, min, max, path) {
  if (!Number.isInteger(value) || value < min || value > max) throw new Error(`${path}: expected an integer ${min}–${max}`)
  return value
}

function unique(set, value, path) {
  if (set.has(value)) throw new Error(`${path}: duplicate ${value}`)
  set.add(value)
  return value
}

function lookup(rows, key, value, path) {
  const item = rows?.find(row => row[key] === value)
  if (!item) throw new Error(`${path}: unknown ${key} ${value}`)
  return item
}

function player(center, value, path, self = false) {
  if (self && value === 'PlayerSelf') return value
  return lookup(center.players, 'credential', value, path).credential
}

function notification(raw, center, variables, path, self = false) {
  const { id: configId, struct } = lookup(center.notificationTemplates, 'id', raw.configId, `${path}.configId`)
  const { fields } = lookup(variables?.structs, 'name', struct, path)
  return {
    from: player(center, raw.from, `${path}.from`, self), to: player(center, raw.to, `${path}.to`), configId,
    content: validateValue({ type: 'Struct', struct, fields }, raw.content, `${path}.content`),
  }
}

// Entries are owned by one template. The returned field map lets that template
// validate its own mirror rows without looking at another template's entries.
function parseEntries(raw, variables, path) {
  const rows = [], fields = new Map()
  for (const [i, item] of raw.entries()) {
    const entryPath = `${path}[${i}]`
    const { index, struct, maxRows, name } = object(item, entryPath)
    const entryIndex = number(index, 2, 101, `${entryPath}.index`)
    if (fields.has(String(entryIndex))) throw new Error(`${entryPath}.index: duplicate ${entryIndex}`)
    fields.set(String(entryIndex), lookup(variables?.saveStructs, 'name', struct, entryPath).fields)
    const entry = { index: entryIndex, struct, maxRows: number(maxRows, 1, MAX_LIST_LENGTH, `${entryPath}.maxRows`) }
    if (name !== undefined && name !== '') entry.name = text(name, `${entryPath}.name`)
    rows.push(entry)
  }
  return { rows, fields }
}

function parseMirrors(raw, center, entries, fields, path) {
  const rows = [], owners = new Set()
  for (const [i, item] of raw.entries()) {
    const mirrorPath = `${path}[${i}]`
    const credential = unique(owners, player(center, object(item, mirrorPath).credential, mirrorPath), mirrorPath)
    const key = validateValue('Int', item.key, `${mirrorPath}.key`)
    const input = item.rows === undefined ? {} : object(item.rows, `${mirrorPath}.rows`)
    for (const id of Object.keys(input)) if (!fields.has(id)) throw new Error(`${mirrorPath}.rows: unknown entry ${id}`)
    const mirrorRows = {}
    for (const { index, struct, maxRows } of entries) {
      const members = fields.get(String(index))
      const label = `${mirrorPath}.rows[${index}]`
      const values = validateValue({ type: 'StructList', struct, fields: members }, input[index], label)
      if (values.length > maxRows) throw new Error(`${label}: exceeds maxRows ${maxRows}`)
      for (const field of members) {
        if (field.maxLength && values.some(value => value[field.name].length > field.maxLength)) {
          throw new Error(`${label}.${field.name}: exceeds maxLength ${field.maxLength}`)
        }
      }
      mirrorRows[index] = values
    }
    rows.push({ credential, key, rows: mirrorRows })
  }
  return rows
}

export function normalizeMirrorCenter(raw, variables) {
  const input = object(raw, 'mirrorCenter')
  const templated = Object.hasOwn(input, 'templates')
  const center = templated
    ? { players: [], templates: [], activeTemplateId: 0, notificationTemplates: [], notifications: [] }
    : emptyMirrorCenter()
  const allowed = templated
    ? ['players', 'templates', 'activeTemplateId', 'notificationTemplates', 'notifications']
    : ['players', 'entries', 'mirrors', 'notificationTemplates', 'notifications']
  for (const key of Object.keys(input)) {
    if (!allowed.includes(key)) throw new Error(`mirrorCenter.${key}: expected a known array section`)
    if (key !== 'activeTemplateId' && !Array.isArray(input[key])) throw new Error(`mirrorCenter.${key}: expected an array`)
  }
  const reserved = new Set(['PlayerSelf']), seats = new Set(), ids = new Set()
  for (const [i, item] of (input.players || []).entries()) {
    const path = `mirrorCenter.players[${i}]`
    const credential = unique(reserved, text(object(item, path).credential, `${path}.credential`), path)
    dictionaryKey({ type: 'Dict', keyType: 'String' }, credential, path)
    const nickname = item.nickname === undefined || item.nickname === '' ? credential : text(item.nickname, `${path}.nickname`)
    const row = { credential, nickname }
    if (item.seat !== undefined) row.seat = unique(seats, number(item.seat, 1, 16, `${path}.seat`), `${path}.seat`)
    center.players.push(row)
  }
  if (templated) {
    const templateIds = new Set()
    for (const [i, item] of input.templates.entries()) {
      const path = `mirrorCenter.templates[${i}]`
      const template = object(item, path)
      const entries = template.entries === undefined ? [] : template.entries
      const mirrors = template.mirrors === undefined ? [] : template.mirrors
      if (!Array.isArray(entries)) throw new Error(`${path}.entries: expected an array`)
      if (!Array.isArray(mirrors)) throw new Error(`${path}.mirrors: expected an array`)
      const id = unique(templateIds, number(template.id, 1, 2147483647, `${path}.id`), `${path}.id`)
      const parsed = parseEntries(entries, variables, `${path}.entries`)
      center.templates.push({
        id,
        name: template.name === undefined || template.name === '' ? `镜像模板 ${id}` : text(template.name, `${path}.name`),
        entries: parsed.rows,
        mirrors: parseMirrors(mirrors, center, parsed.rows, parsed.fields, `${path}.mirrors`),
      })
    }
    if (input.activeTemplateId === undefined || input.activeTemplateId === null) {
      center.activeTemplateId = templateIds.size === 0 ? 0 : (templateIds.has(1) ? 1 : center.templates[0].id)
    } else {
      center.activeTemplateId = number(input.activeTemplateId, 0, 2147483647, 'mirrorCenter.activeTemplateId')
      if (center.activeTemplateId !== 0 && !templateIds.has(center.activeTemplateId)) {
        throw new Error(`mirrorCenter.activeTemplateId: no mirror template with id ${center.activeTemplateId}`)
      }
    }
  } else {
    const parsed = parseEntries(input.entries || [], variables, 'mirrorCenter.entries')
    center.entries = parsed.rows
    center.mirrors = parseMirrors(input.mirrors || [], center, parsed.rows, parsed.fields, 'mirrorCenter.mirrors')
  }
  for (const [i, item] of (input.notificationTemplates || []).entries()) {
    const path = `mirrorCenter.notificationTemplates[${i}]`
    const { id, name, struct } = object(item, path)
    unique(ids, number(id, 1, 2147483647, `${path}.id`), `${path}.id`)
    if (!acceptsNotification(lookup(variables?.structs, 'name', struct, path))) throw new Error(`${path}: ${struct} 不能包含实体、字典或嵌套结构体`)
    center.notificationTemplates.push({ id, name: text(name, `${path}.name`), struct })
  }
  center.notifications = (input.notifications || []).map((item, i) => {
    const path = `mirrorCenter.notifications[${i}]`
    return notification(object(item, path), center, variables, path)
  })
  return center
}

// Old projects keep their flat entries/mirrors. Projects saved with templates
// are returned as-is; an empty old center has no template to fabricate.
export function mirrorTemplates(center) {
  if (Array.isArray(center?.templates)) return center.templates
  if (!center || (!center.entries?.length && !center.mirrors?.length)) return []
  return [{ id: 1, name: '镜像存档', entries: center.entries || [], mirrors: center.mirrors || [] }]
}

export function activeMirrorTemplate(center) {
  const templates = mirrorTemplates(center)
  const activeId = Array.isArray(center?.templates) ? center.activeTemplateId : 1
  return templates.find(template => template.id === activeId)
}

export function normalizeCenterAction(raw, center, variables) {
  if (!center) throw new Error('mirrorCenter: 请先配置镜像存档中心')
  const { kind, mode } = raw
  const base = { kind, eventName: text(raw.eventName, `${kind}.eventName`) }
  if (kind === 'requestMirrors') {
    if (mode === 'players') {
      if (!Array.isArray(raw.credentials) || !raw.credentials.length) throw new Error('requestMirrors.credentials: 请选择玩家凭证')
      const credentials = [...new Set(raw.credentials.map(value => player(center, value, 'requestMirrors.credentials')))]
      return { ...base, mode, credentials }
    }
    const count = number(raw.count, 1, MAX_LIST_LENGTH, 'requestMirrors.count')
    if (mode === 'random') return { ...base, mode, count }
    if (mode !== 'range') throw new Error('requestMirrors.mode: expected random, range or players')
    const min = number(raw.min, -2147483648, 2147483647, 'requestMirrors.min')
    const max = number(raw.max, min, 2147483647, 'requestMirrors.max')
    return { ...base, mode, count, min, max }
  }
  if (kind === 'sendNotification') return { ...base, ...notification(raw, center, variables, kind, true) }
  if (kind === 'requestNotifications') {
    const configId = lookup(center.notificationTemplates, 'id', raw.configId, `${kind}.configId`).id
    return { ...base, to: player(center, raw.to, `${kind}.to`, true), configId }
  }
  throw new Error(`Unknown mirror center action: ${kind}`)
}

function sample(center, action, random) {
  const mirrors = activeMirrorTemplate(center)?.mirrors || []
  if (action.mode === 'players') {
    const byId = new Map(mirrors.map(item => [item.credential, item]))
    return action.credentials.map(id => byId.get(id)).filter(Boolean)
  }
  const rows = mirrors.filter(({ key }) => action.mode === 'random' || (key >= action.min && key <= action.max))
  const count = Math.min(action.count, rows.length)
  for (let i = 0; i < count; i++) {
    const j = i + Math.floor(random() * (rows.length - i))
    ;[rows[i], rows[j]] = [rows[j], rows[i]]
  }
  return rows.slice(0, count)
}

export function executeCenterAction(center, action, playerIndex, random = Math.random) {
  if (action.kind === 'requestMirrors') {
    const hits = sample(center, action, random)
    const credentials = hits.map(row => row.credential)
    const mirrors = Object.fromEntries(hits.map(({ credential, key, rows }) => [credential, { key, rows: structuredClone(rows) }]))
    return { success: true, count: hits.length, credentials, mirrors }
  }
  const { configId } = action
  function resolve(value) {
    if (value !== 'PlayerSelf') return value
    const bound = center.players.find(row => row.seat && row.seat === playerIndex)
    if (!bound) throw new Error(`Player${playerIndex}: 尚未绑定玩家凭证`)
    return bound.credential
  }
  const to = resolve(action.to)
  if (action.kind === 'sendNotification') {
    center.notifications.push({ from: resolve(action.from), to, configId, content: structuredClone(action.content) })
    return { success: true, configId }
  }
  if (action.kind !== 'requestNotifications') throw new Error(`Unknown mirror center action: ${action.kind}`)
  const senders = [], contents = []
  center.notifications = center.notifications.filter(row => {
    if (row.to !== to || row.configId !== configId) return true
    senders.push(row.from)
    contents.push(row.content)
    return false
  })
  return { success: true, configId, count: contents.length, contents, senders }
}

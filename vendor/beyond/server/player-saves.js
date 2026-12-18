import { checkSaveBytes, newSaveRows, saveVariableName, validateValue } from './variables.js'

export function activeTemplate(variables) {
  return variables?.saveTemplates.find(template => template.index === variables.activeTemplateIndex && template.entries.length)
}

export function saveSpec(template) {
  const entry = template?.entries[0]
  if (!entry) return undefined
  return {
    entityType: 'PlayerSelf', name: saveVariableName(template.index),
    type: 'StructList', struct: entry.struct, fields: entry.fields, maxRows: entry.maxRows,
  }
}

// Defaults are authoring data: editing a default must not invalidate a player's progress.
function saveSchema(template) {
  return template.entries.map(({ index, struct, maxRows, fields }) => ({
    index, struct, maxRows,
    fields: fields.map(({ name, type, maxLength }) => ({ name, type, ...(maxLength ? { maxLength } : {}) })),
  }))
}

// The local save has one list; mirror saves can compare several named lists.
export function incompatibleEntries(previous, current) {
  return previous.filter(old => {
    const entry = current.find(item => item.index === old.index)
    if (!entry || entry.struct !== old.struct || entry.maxRows < old.maxRows) return true
    return old.fields.some(field => {
      const next = entry.fields.find(item => item.name === field.name)
      return !next || next.type !== field.type || (field.maxLength && !(next.maxLength >= field.maxLength))
    })
  }).map(entry => entry.index)
}

export function readPlayerSave(template, slot, saved, log) {
  if (saved !== undefined) {
    if (!Array.isArray(saved?.schema) || !saved.entries || Array.isArray(saved.entries) || typeof saved.entries !== 'object') {
      throw new Error(`${slot} 局内存档格式无效`)
    }
    const conflicts = incompatibleEntries(saved.schema, template.entries)
    if (conflicts.length) {
      log('warn', `${slot} 局内存档与模板 ${template.index} 不兼容（条目 ${conflicts.join('、')}），本局使用默认值`)
      saved = undefined
    }
  }
  const spec = saveSpec(template)
  if (!spec) return {}
  const rows = saved?.entries[saveVariableName(saved.templateIndex)]
  // An explicitly saved [] is different from a new player.
  const entries = { [spec.name]: rows === undefined ? newSaveRows(template.entries[0]) : validateValue(spec, rows, `${slot}.${spec.name}`) }
  checkSaveBytes(template, entries)
  return entries
}

// Never shorten live lists. Only the serialized copy is subject to both limits.
export function saveEntries(template, values, onTruncate) {
  const spec = saveSpec(template)
  if (!spec) return {}
  const { name, maxRows, fields } = spec
  const rows = values[name]
  if (rows.length > maxRows) onTruncate?.(name, rows.length, maxRows)
  const lists = fields.filter(field => field.maxLength)
  const saved = rows.slice(0, maxRows).map((row, i) => {
    const copy = { ...row }
    for (const field of lists) {
      const list = row[field.name]
      if (list.length <= field.maxLength) continue
      copy[field.name] = list.slice(0, field.maxLength)
      onTruncate?.(`${name}[${i + 1}].${field.name}`, list.length, field.maxLength)
    }
    return copy
  })
  const entries = { [name]: saved }
  checkSaveBytes(template, entries)
  return entries
}

export function exportPlayerSave(template, values) {
  return { templateIndex: template.index, schema: saveSchema(template), entries: structuredClone(saveEntries(template, values)) }
}

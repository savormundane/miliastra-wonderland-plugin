import { luaValueFromJson } from './lua-value.js'
import { MAX_LIST_LENGTH, validateValue } from './variables.js'

// Only the types exposed by the client's Enum.ParamType are sent over the wire.
export const SIGNAL_TYPES = Object.freeze(['Int', 'Float', 'Bool', 'String', 'Vector3', 'Entity', 'Guid', 'ConfigId', 'PrefabId', 'PlayerCredential']
  .flatMap(type => [type, `${type}List`]))

function namedRows(rows, path, normalize) {
  if (!Array.isArray(rows)) throw new Error(`${path} must be an array`)
  const names = new Set()
  return rows.map((row, i) => {
    const name = typeof row?.name === 'string' ? row.name.trim() : ''
    if (!name) throw new Error(`${path}[${i}].name is required`)
    if (names.has(name)) throw new Error(`${path}: duplicate name ${name}`)
    names.add(name)
    return { name, ...normalize(row, `${path}.${name}`) }
  })
}

export function normalizeSignalCatalog({ signalSchemas = [] }) {
  const schemas = namedRows(signalSchemas, 'serverLogic.signalSchemas', (row, path) => ({
    params: namedRows(row.params, `${path}.params`, (param, label) => {
      if (/^\d+$/.test(param.name.trim())) throw new Error(`${label}: parameter names cannot be numeric indices`)
      const { type } = param
      if (!SIGNAL_TYPES.includes(type)) throw new Error(`${label}: unsupported signal type ${type}`)
      return { type }
    }),
  }))
  return schemas.length ? { signalSchemas: schemas } : {}
}

export function checkSignalCount(schema, params) {
  if (schema && (!Array.isArray(params) || schema.params.length !== params.length)) {
    throw new Error(`signal ${schema.name}: expected ${schema.params.length} parameters, got ${params?.length ?? 0}`)
  }
}

export function signalArgument(spec, raw, label) {
  const typed = raw && typeof raw === 'object' && 'type' in raw && Object.hasOwn(raw, 'value')
  if (typed && raw.type !== spec.type) throw new Error(`${label}: expected ${spec.type}, got ${raw.type}`)
  let value = luaValueFromJson(typed ? raw.value : raw)
  if (value == null) throw new Error(`${label}: missing value`)
  // Lua's empty table carries no sequence keys. Only a typed list disambiguates it.
  if (typed && spec.type.endsWith('List') && typeof value === 'object' && !Object.keys(value).length) value = []
  if (spec.type === 'Int' || spec.type === 'IntList') {
    // Signal forwarding preserves signed Lua integers; variable writes have their own Int32 bounds.
    const integer = n => {
      if (!Number.isSafeInteger(n) && typeof n !== 'bigint') throw new Error(`${label}: expected an integer`)
      return n
    }
    if (spec.type === 'IntList') {
      if (!Array.isArray(value) || value.length > MAX_LIST_LENGTH) throw new Error(`${label}: expected IntList with at most ${MAX_LIST_LENGTH} elements`)
      value = value.map(integer)
    } else value = integer(value)
  } else value = validateValue({ type: spec.type }, value, label)
  return { name: spec.name, type: spec.type, value }
}

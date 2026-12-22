import protobuf from 'protobufjs'
import { isDeepStrictEqual } from 'node:util'
import { activeMirrorTemplate } from '../../server/mirror-center.js'
import { mirrorEntryName } from '../../server/index.js'
import { decodeRootObject } from './codec.js'
import { graphType, param, source } from './server-graph.js'
import { assembleList, getStruct, mirrorEvent, mirrorQuery, notificationPin, setStruct, structItem } from './server-specializations.js'

// Only inspect the identity and schema. Retain the native definitions and pin metadata verbatim.
const schema = protobuf.parse(`syntax = "proto3";
message Definition { message Body { Fields fields = 1; } Body body = 1; }
message Fields { int32 id = 1; repeated Field members = 3; string name = 501; }
message Field { message Type { message Sub { int32 id = 2; } Sub sub = 2; } Type type = 1; string name = 5; int32 wire = 502; int32 index = 503; }
message Struct { int32 id = 1; }
message Composite { message Inner { message Def {
  message Input { string name = 1; int32 index = 8; }
  message Id { message Node { int32 type=2; int32 id=5; } Node generic=1; }
  message Kind { int32 kind=1; Struct assemble=104; Struct split=105; Struct modify=106; }
  Id id=4; repeated Input inputs = 102; repeated Input outputs=103; Kind type=107;
} Def def = 1; } Inner inner = 1; }
message Mirror { message Body { message Settings { message Entry { int32 index = 1; int32 limit = 3; } repeated Entry entries = 502; } Settings settings = 2; } Body body = 1; }
`).root.nested
const key = id => `${id.class}/${id.type ?? 0}/${id.id}`
const structure = id => ({ class: 1, type: 15, id })
const definition = unit => unit?.structureDef && schema.Definition.decode(unit.structureDef).body?.fields

function validateFields(fields, expected) {
  if (!expected || fields.members.length !== expected.length || expected.some((field, i) =>
    field.name !== fields.members[i].name || graphType(field.type).wire !== fields.members[i].wire)) {
    throw new Error(`参考结构体 ${fields.name} 的成员名称、顺序或类型不匹配`)
  }
}

function validateMirror(logic, ref, unit, fields) {
  const template = activeMirrorTemplate(logic.mirrorCenter)
  const asset = ref.get(key(unit.relatedIds.find(id => id.type === 34) ?? {}))
  const entries = asset?.mirrorTemplate && schema.Mirror.decode(asset.mirrorTemplate).body?.settings?.entries
  if (!template || !entries || entries.length !== template.entries.length || fields.members.length !== entries.length + 1 ||
      fields.members[0].wire !== 3 || fields.members[0].index !== 1) throw new Error('参考图与启用的镜像模板不匹配')
  for (const entry of template.entries) {
    const member = fields.members.find(m => m.index === entry.index)
    const row = definition(ref.get(key(structure(member?.type?.sub?.id))))
    if (member?.wire !== 26 || member.name !== mirrorEntryName(entry) || row?.name !== entry.struct ||
        entries.find(e => e.index === entry.index)?.limit !== entry.maxRows) throw new Error(`镜像条目 ${entry.index} 的名称、结构体或行数不匹配`)
    validateFields(row, logic.variables.saveStructs.find(s => s.name === entry.struct)?.fields)
  }
}

function composite(graph, ref, asset, operation) {
  const fields = definition(asset)
  const matches = []
  for (const identity of asset.relatedIds.filter(i => i.class === 23)) {
    const helper = ref.get(key(identity))
    if (helper?.which !== 12 || !helper.compositeDef) continue
    const def = schema.Composite.decode(helper.compositeDef).inner?.def
    if (def?.id?.generic?.type !== 20000 || def.id.generic.id !== identity.id || def.type?.[operation]?.id !== fields.id) continue
    matches.push({ identity, def })
  }
  const label = { split: '拆分', assemble: '拼装', modify: '修改' }[operation]
  if (matches.length !== 1) throw new Error(`参考图需要唯一的服务端${label}结构体节点：${fields.name}`)
  const { identity, def } = matches[0]
  const pins = operation === 'split' ? def.outputs : def.inputs
  const names = operation === 'modify'
    ? [fields.name, '修改对象', ...fields.members.flatMap(m => [m.name, `是否设置_${m.name}`])]
    : fields.members.map(m => m.name)
  if (pins.length !== names.length || names.some((name, i) => pins[i].name !== name || !pins[i].index)) {
    throw new Error(`结构体节点引脚与 ${fields.name} 不匹配`)
  }
  graph.direct.set(key(identity), identity)
  return { id: identity.id, inputs: def.inputs }
}

function assembleStruct(graph, query, ref, asset, def, values, argument) {
  const { id, inputs } = composite(graph, ref, asset, 'assemble')
  const make = query(id)
  make.generic.kind = make.concrete.kind = 22001
  def.fields.forEach((field, i) => {
    const raw = Object.hasOwn(values, field.name) ? values[field.name] : field.default
    if (raw === undefined) throw new Error(`${def.name} 缺少成员 ${field.name}`)
    param(make, 3, i, field.type, argument(raw, field.type)).compositePinIndex = inputs[i].index
  })
  return source(make)
}

function splitStruct(graph, query, ref, asset, node) {
  const { id, inputs } = composite(graph, ref, asset, 'split')
  if (!inputs[0]?.index) throw new Error('拆分结构体缺少输入引脚编号')
  const unpack = query(id)
  unpack.generic.kind = unpack.concrete.kind = 22001
  const slot = { kind: 3, index: 0 }
  unpack.pins.push({ a: slot, b: slot, type: 25, compositePinIndex: inputs[0].index, links: [source(node)] })
  return unpack
}

function readListField(graph, query, ref, { node, output, rowAsset, defs, label }, position, field) {
  const row = definition(rowAsset)
  const index = row?.members.findIndex(m => m.name === field) ?? -1
  if (!row || (field !== undefined && index < 0)) throw new Error(`${label} 缺少字段 ${field}`)
  graph.direct.set(key(rowAsset.id), rowAsset.id)
  const at = structItem(graph, query, row.id, source(node, output), position)
  if (field === undefined) return { type: 'Struct', struct: row.id, link: source(at) }
  const result = splitStruct(graph, query, ref, rowAsset, at)
  const type = defs.find(s => s.name === row.name).fields[index].type
  return { type, link: source(result, index) }
}

function mirrorReader(graph, { asset, fields, ref }, entry, query, logic) {
  function dictionary(id, keyLink, raw) {
    const node = mirrorQuery(graph, query, entry, fields.id, id, keyLink)
    if (id !== 1158) return source(node)
    if (raw.field === undefined && raw.entry === undefined) return { type: 'Struct', struct: fields.id, link: source(node) }
    const unpack = splitStruct(graph, query, ref, asset, node)
    if (raw.entry !== undefined) {
      const output = fields.members.findIndex(m => m.index === raw.entry && m.wire === 26)
      const rowAsset = ref.get(key(structure(fields.members[output]?.type?.sub?.id)))
      if (!rowAsset) throw new Error(`镜像条目 ${raw.entry} 缺少存档结构体`)
      if (raw.row === undefined) return { type: 'StructList', struct: rowAsset.id.id, link: source(unpack, output) }
      return readListField(graph, query, ref, { node: unpack, output,
        rowAsset, defs: logic.variables.saveStructs, label: `镜像条目 ${raw.entry}` }, raw.row, raw.field)
    }
    return { type: 'Int', link: source(unpack, 0) }
  }
  return dictionary
}

export function structureBindings(logic, graph, references = []) {
  const candidates = []
  for (const data of references) {
    const root = decodeRootObject(Buffer.from(data, 'base64'))
    if (!root.graph.some(u => u.which === 9 && u.serverGraph && !u.id?.type)) continue
    const ref = new Map()
    for (const asset of root.accessories) {
      if (!asset.id) continue
      const k = key(asset.id)
      if (ref.has(k) && !isDeepStrictEqual(ref.get(k), asset)) throw new Error(`参考图附件编号冲突：${k}`)
      ref.set(k, asset)
    }
    for (const asset of ref.values()) {
      if (asset.which !== 29 || asset.id.class !== 1 || asset.id.type !== 15) continue
      const fields = definition(asset)
      if (!fields?.id || fields.id !== asset.id.id) continue
      candidates.push({ fields, asset, ref, mirror: asset.relatedIds.some(i => i.type === 34) })
    }
  }
  function resolve(id, name) {
    const matches = candidates.filter(c => c.mirror === (id === 4560) && c.fields.name === name)
    if (!matches.length) {
      if (id === 4560 && !candidates.some(c => c.mirror)) return false
      throw new Error(`参考实体图缺少 ${name} 的结构体定义（节点 ${id}）`)
    }
    const selected = matches[0]
    const { fields, asset, ref } = selected
    if (matches.some(c => !isDeepStrictEqual(c.asset, asset))) throw new Error(`参考结构体冲突：${name}`)
    if (id === 4560) validateMirror(logic, ref, asset, fields)
    else {
      validateFields(fields, logic.variables.structs.find(s => s.name === name)?.fields)
    }
    function include(identity) {
      const k = key(identity), a = ref.get(k)
      if (!a || ![12, 29, 37, 71].includes(a.which) || a.serverGraph || a.script || a.ui) throw new Error(`缺少原生结构体附件 ${k}`)
      if (matches.some(c => !isDeepStrictEqual(c.ref.get(k), a))) throw new Error(`结构体附件冲突：${k}`)
      if (graph.assets.has(k)) {
        if (!isDeepStrictEqual(graph.assets.get(k), a)) throw new Error(`结构体附件冲突：${k}`)
        return
      }
      graph.assets.set(k, a)
      a.relatedIds.forEach(include)
    }
    include(asset.id)
    graph.direct.set(key(asset.id), asset.id)
    return selected
  }
  function bind(node, name, query) {
    const id = node.generic.id
    const selected = resolve(id, name)
    if (!selected) return false
    const { fields, asset, ref } = selected
    if (id === 4560) {
      mirrorEvent(graph, node, fields.id)
      return mirrorReader(graph, selected, node, query, logic)
    }
    const bound = notificationPin(graph, node, fields.id)
    if (id === 4556) return raw => {
      return readListField(graph, query, ref, { node, output: 4, rowAsset: asset,
        defs: logic.variables.structs, label: `通知内容 ${name}` }, raw.index, raw.field)
    }
    return { pin: bound, struct: fields.id, assemble: (def, values, argument) => assembleStruct(graph, query, ref, asset, def, values, argument) }
  }
  const mirror = () => resolve(4560, activeMirrorTemplate(logic.mirrorCenter)?.name)
  function localMirror(target, { query, entity }) {
    const selected = mirror()
    if (!selected) throw new Error('读取 2_mirror_1 需要携带当前镜像模板的参考 GIA')
    const read = () => getStruct(graph, query(50, null), selected.fields.id, entity(target.entityType), target.name)
    return { ...selected, read }
  }
  function readPrimary(target, context) {
    const { fields, asset, ref, read } = localMirror(target, context)
    if (target.field !== fields.members[0].name || target.index !== undefined || target.key !== undefined) throw new Error('本地镜像成员读取仅支持主键')
    return source(splitStruct(graph, context.query, ref, asset, read()))
  }
  function modifyPrimary(action, context) {
    const { fields, asset, ref, read } = localMirror(action, context)
    if (action.field !== fields.members[0].name || action.index !== undefined) throw new Error('本地镜像修改仅支持主键')
    const { id, inputs } = composite(graph, ref, asset, 'modify')
    const change = context.step(id), node = read()
    change.generic.kind = change.concrete.kind = 22001
    const slot = { kind: 3, index: 0 }
    change.pins.push({ a: slot, b: slot, type: 25, links: [source(node)], compositePinIndex: inputs[0].index })
    // The member selector occupies definition slot 1 but has no runtime pin.
    const from = action.value?.fromVariable
    const value = from?.entityType === action.entityType && from.name === action.name && from.field === action.field
      ? { link: source(splitStruct(graph, context.query, ref, asset, node)) } : context.argument(action.value, 'Int')
    for (const pin of [param(change, 3, 2, 'Int', value), param(change, 3, 3, 'Bool', { literal: true })]) {
      if (pin.links) delete pin.value
      pin.b.index = pin.a.index - 1
      pin.compositePinIndex = inputs[pin.a.index].index
    }
    return change
  }
  function writeMirror(write, action, { query, entity, argument, readMirror }) {
    const selected = mirror()
    if (!selected) throw new Error('写入 2_mirror_1 需要携带当前镜像模板的参考 GIA')
    const { fields, asset, ref } = selected
    let link
    if (action.value?.fromResult === 'mirrors') {
      const result = readMirror(action.value)
      if (result.type !== 'Struct' || result.struct !== fields.id) throw new Error('镜像回调与目标模板结构体不一致')
      link = result.link
    } else {
      const values = action.value?.makeStruct ?? action.value
      if (!values || typeof values !== 'object' || Object.keys(values).some(name => !fields.members.some(f => f.name === name))) {
        throw new Error('2_mirror_1 需要镜像结构体、makeStruct 或一份完整的镜像回调结果')
      }
      const { id, inputs } = composite(graph, ref, asset, 'assemble')
      const make = query(id)
      make.generic.kind = make.concrete.kind = 22001
      param(make, 3, 0, 'Int', argument(values[fields.members[0].name] ?? 0, 'Int')).compositePinIndex = inputs[0].index
      for (const [i, member] of fields.members.entries()) {
        if (!i) continue
        const rows = values[member.name] ?? []
        const config = activeMirrorTemplate(logic.mirrorCenter).entries.find(e => e.index === member.index)
        const rowAsset = ref.get(key(structure(member.type.sub.id)))
        let list
        if (rows?.fromResult === 'mirrors') {
          const result = readMirror(rows)
          const origin = activeMirrorTemplate(logic.mirrorCenter).entries.find(e => e.index === rows.entry)
          if (result.type !== 'StructList' || result.struct !== rowAsset.id.id || !origin || origin.maxRows > config.maxRows) {
            throw new Error(`镜像条目 ${member.name} 与来源条目的结构体或行数上限不兼容`)
          }
          list = result.link
        } else {
          if (!Array.isArray(rows) || rows.length > config.maxRows || rows.length > 100) throw new Error(`镜像条目 ${member.name} 需要有效的存档行数组，最多 ${Math.min(100, config.maxRows)} 行`)
          if (!rows.length) continue
          graph.direct.set(key(rowAsset.id), rowAsset.id)
          const def = logic.variables.saveStructs.find(s => s.name === config.struct)
          const items = rows.map(row => assembleStruct(graph, query, ref, rowAsset, def, row, argument))
          list = assembleList(graph, query, rowAsset.id.id, items)
        }
        const slot = { kind: 3, index: i }
        make.pins.push({ a: slot, b: slot, type: 26, compositePinIndex: inputs[i].index,
          links: [list] })
      }
      link = source(make)
    }
    setStruct(graph, write, fields.id, entity(action.entityType), action.name, link, action.notify)
  }
  return { bind, mirror, writeMirror, readPrimary, modifyPrimary }
}

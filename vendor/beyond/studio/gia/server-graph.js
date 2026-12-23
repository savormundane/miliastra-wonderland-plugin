import protobuf from 'protobufjs'
import { randomInt } from 'node:crypto'
import { decodeRootObject, encodeGiaEnvelope } from './codec.js'

// GraphUnit.13. The outer asset and file framing are shared with UI and script exports.
const Wrapper = protobuf.parse(`syntax = "proto3";
message Wrapper { message Inner { Graph graph = 1; } Inner inner = 1; }
message Graph { Id id = 1; string name = 2; repeated Node nodes = 3; repeated bytes affiliations = 7; }
message Id { int32 class = 1; int32 type = 2; int32 kind = 3; int32 id = 5; }
message Node { int32 index = 1; Id generic = 2; Id concrete = 3; repeated Pin pins = 4;
  float x = 5; float y = 6; int32 signalVersion = 9; repeated bytes usingStruct = 10; }
message Slot { int32 kind = 1; int32 index = 2; }
message Link { int32 id = 1; Slot a = 2; Slot b = 3; }
message Pin { Slot a = 1; Slot b = 2; Value value = 3; int32 type = 4; repeated Link links = 5; Slot binding = 6; optional int32 compositePinIndex = 7; }
message Item { message Server { int32 type = 1; int32 kind = 2; bytes struct = 100; bytes pair = 101; } int32 base = 1; Server server = 100; }
message NumberValue { int32 val = 1; }
message FloatValue { float val = 1; }
message TextValue { string val = 1; }
message VectorValue { message Vec { float x = 1; float y = 2; float z = 3; } Vec val = 1; }
message ArrayValue { repeated Value entries = 1; }
message Specialization { int32 index = 1; Value value = 2; bytes structs = 5; }
message Value { int32 class = 1; bool set = 2; Item item = 4;
  NumberValue id = 101; NumberValue int = 102; FloatValue float = 104; TextValue text = 105;
  NumberValue bool = 106; VectorValue vector = 107; optional bytes struct = 108; ArrayValue list = 109; Specialization concrete = 110; optional bytes map = 112; }
`).root.lookupType('Wrapper')

// Table order is the concrete pin index, not the server wire type.
const types = new Map([
  ['Int', 3], ['String', 6], ['Entity', 1], ['Guid', 2], ['Float', 5], ['Vector3', 12], ['Bool', 4],
  ['IntList', 8], ['StringList', 11], ['EntityList', 13], ['GuidList', 7], ['FloatList', 10], ['Vector3List', 15], ['BoolList', 9],
  ['ConfigId', 20, 572, 546, 576], ['PrefabId', 21, 573, 547, 577], ['ConfigIdList', 22, 574, 548, 578],
  ['PrefabIdList', 23, 575, 549, 579], ['Faction', 17, 622, 623, 624], ['FactionList', 24, 692, 2716, 693],
].map(([name, wire, set, change, get], index) => [name, { wire, index, set: set ?? 22 + index,
  change: change ?? 36 + index, get: get ?? 50 + index }]))
// 7.3 native graph: dictionary and structure variants occupy 20–22.
types.set('PlayerCredential', { wire: 30, index: 23, set: 3806, change: 3844, get: 3882 })
types.set('PlayerCredentialList', { wire: 31, index: 24, set: 3807, change: 3845, get: 3883 })

export function graphType(name) {
  const type = types.get(name)
  if (!type) throw new Error(`需要可导出的变量或信号参数类型：${name || '未声明'}`)
  return type
}

function value(type, val) {
  const item = { base: 1, server: { type: graphType(type).wire } }
  const base = val === undefined ? { item } : { item, set: true }
  if (type.endsWith('List')) {
    if (val !== undefined && !Array.isArray(val)) throw new Error(`需要 ${type} 列表`)
    return { ...base, class: 10002, set: true, list: { entries: (val ?? []).map(v => value(type.slice(0, -4), v)) } }
  }
  const [kind, key] = { Int: [2, 'int'], Bool: [6, 'bool'], Float: [4, 'float'], String: [5, 'text'], Vector3: [7, 'vector'] }[type] ?? [1, 'id']
  if (val !== undefined) {
    if (type === 'Entity') throw new Error('模拟实体编号不能作为真机实体，请使用实体引用')
    if (key === 'id' || key === 'int') {
      if (!Number.isInteger(val) || val < -2147483648 || val > 2147483647) throw new Error(`${type} 超出 GIA int32 范围`)
    } else if (type === 'Bool') {
      if (typeof val !== 'boolean') throw new Error('需要布尔值')
      val = Number(val)
    } else if (type === 'String') {
      if (typeof val !== 'string') throw new Error('需要字符串')
    } else {
      const parts = type === 'Vector3' ? [val?.x, val?.y, val?.z] : [val]
      if (!parts.every(n => Number.isFinite(n) && Number.isFinite(Math.fround(n)))) throw new Error(`无效的 ${type}`)
    }
  }
  return { ...base, class: kind, [key]: val === undefined ? {} : { val } }
}

const slots = (kind, index) => ({ a: { kind, index }, b: { kind, index } })
export const source = (node, index = 0) => ({ id: node.index, ...slots(4, index) })
export function flow(from, to, index = 0) {
  from.pins.push({ ...slots(2, index), links: [{ id: to.index, ...slots(1, 0) }] })
}

export function param(node, kind, index, type, { literal, link, variant } = {}) {
  // Fixed credential pins are opaque connections. A simulator credential string is never a native value.
  if (type === 'PlayerCredential' || type === 'PlayerCredentialList') {
    const unusedSlot = node.generic.id === 169 && kind === 3 && index > 0 && variant === 11
    if ((!link && kind !== 4 && !unusedSlot) || literal !== undefined) throw new Error('玩家凭证需要原生节点连线')
    const wire = graphType(type).wire
    const pin = { ...slots(kind, index), type: wire }
    if (link) pin.links = [link]
    if (variant !== undefined) {
      const inner = { item: { base: 1, server: { type: wire } } }
      if (wire === 31) Object.assign(inner, { class: 10002, list: {} })
      pin.value = { class: 10000, set: true, concrete: { index: variant, value: inner } }
    }
    node.pins.push(pin)
    return pin
  }
  const data = value(type, literal)
  const pin = { ...slots(kind, index), type: graphType(type).wire,
    value: variant === undefined ? data : { class: 10000, set: true, concrete: { index: variant, value: data } } }
  if (link) pin.links = [link]
  node.pins.push(pin)
  return pin
}

const system = id => ({ class: 10001, type: 20000, kind: 22000, id })
export function graphBuilder() {
  const nodes = []
  const affiliations = new Map(), assets = new Map(), direct = new Map()
  function node(generic, concrete, x, y) {
    const next = { index: nodes.length + 1, generic: system(generic), concrete: concrete === null ? undefined : system(concrete ?? generic), x, y, pins: [] }
    nodes.push(next)
    return next
  }
  function encode(name, id = randomInt(1073741825, 1082130433)) {
    if (!Number.isInteger(id) || id < 1073741825 || id >= 1082130433) throw new Error('服务端节点图索引应为 1073741825–1082130432')
    const graph = { id: { class: 10000, type: 20000, kind: 21001, id }, name, nodes, affiliations: [...affiliations.values()] }
    const wrapper = { inner: { graph } }
    const error = Wrapper.verify(wrapper)
    if (error) throw new Error(error)
    const serverGraph = Wrapper.encode(wrapper).finish()
    return encodeGiaEnvelope({ graph: [{ id: { class: 5, id }, name, which: 9, serverGraph, relatedIds: [...direct.values()] }], accessories: [...assets.values()],
      filePath: `114514-${Math.floor(Date.now() / 1000)}-${id}-\\server.gia`, gameVersion: '7.3.0' })
  }
  return { node, encode, nodes, affiliations, assets, direct }
}

export const decodeServerGraph = bytes => Wrapper.decode(bytes).inner?.graph

// Signal IDs belong to a particular project. Never substitute compiler placeholder IDs.
export function signalBindings(references = []) {
  const bindings = new Map()
  for (const data of references) {
    const root = decodeRootObject(Buffer.from(data, 'base64'))
    const units = root.graph.filter(unit => unit.which === 9 && unit.serverGraph && !unit.id?.type)
    if (!units.length) throw new Error('信号参考文件必须是服务端实体节点图 GIA')
    for (const unit of units) {
      const graph = Wrapper.decode(unit.serverGraph).inner?.graph
      for (const node of graph?.nodes ?? []) {
        const topic = node.pins.find(p => p.a?.kind === 5)
        const name = topic?.value?.text?.val
        const id = node.concrete
        if (!name || id?.kind !== 22001 || id.class !== 10001 || id.type !== 20000 || id.id <= 0 || [300000, 300001, 300005].includes(id.id)) continue
        const lua = topic.binding?.kind === 6 && node.signalVersion === 1
        if (!lua && (topic.binding?.kind !== 5 || !node.pins.some(p => p.a?.kind === 4))) continue
        const key = `${lua ? '下发' : '监听'}:${name}`
        if (bindings.has(key) && bindings.get(key).id !== id.id) throw new Error(`参考节点编号冲突：${key}`)
        bindings.set(key, { id: id.id, pins: node.pins })
      }
    }
  }
  return bindings
}

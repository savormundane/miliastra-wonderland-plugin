import protobuf from 'protobufjs'
import { param, source } from './server-graph.js'

// Native 7.3 entity graph: a specialized system node stores a short type
// reference on the node and its complete parameter signature on the graph.
const types = protobuf.parse(`syntax="proto3";
message Ref { int32 id=1; }
message Pair { int32 key=1; int32 value=2; int32 id=3; int32 keyClient=4; int32 valueClient=5; }
message System { int32 class=1; int32 type=2; int32 kind=3; int32 id=5; }
message Info { System source=1; int32 variant=2; int32 kind=3; Ref struct=100; Pair pair=101; }
message Slot { int32 kind=1; int32 index=2; }
message Type {
  message Id { int32 id=2; } message Map { int32 key=3; int32 value=4; int32 id=5; }
  message List { Type item=1; }
  int32 class=1; bytes initial=2; int32 type=3; int32 wire=4; bool flag=6; repeated Ref filters=7; Ref enumType=101; List list=102; Id struct=104; Map pair=105;
}
message Pin { bool visible=2; Slot slot=3; Type type=4; }
message Signature { repeated Pin enter=100; repeated Pin exit=101; repeated Pin inputs=102; repeated Pin outputs=103; }
message Affiliation { bytes info=1; Ref type=2; Signature signature=3; }
message Complex { message Inner { message Wrapper { int32 class=1; int32 item=2; Ref struct=100; Ref list=101; Pair pair=102; } Wrapper wrapper=1; }
  int32 class=4; Inner inner=100; }
`).root.nested
const encode = (type, value) => types[type].encode(value).finish()
const int = { class: 2, type: 3, wire: 3 }
const credential = { type: 30, wire: 30 }
const list = (wire, item) => ({ class: 10002, type: wire, wire, list: { item } })
const struct = id => ({ class: 10001, type: 25, wire: 25, struct: { id } })

function specialize(graph, node, variant, identity, typeId, inputs, outputs, flow = {}) {
  const info = encode('Info', { source: node.generic, variant, ...identity })
  const pins = kind => (type, index) => ({ visible: true, slot: { kind, ...(index && { index }) }, type })
  const affiliation = encode('Affiliation', { info, type: { id: typeId }, signature: {
    ...flow, inputs: inputs.map(pins(3)), outputs: outputs.map(pins(4)),
  } })
  node.usingStruct = [info]
  graph.affiliations.set(affiliation.toString('hex'), affiliation)
}

export function structPin(node, kind, index, id, isList, link, variant = 10) {
  const type = isList ? 26 : 25, slot = { kind, index }
  const wrapper = isList ? { class: 10002, item: 10001, list: { id } } : { class: 10001, struct: { id } }
  const value = { class: wrapper.class, item: { base: 1, server: { type, kind: 1, struct: encode('Ref', { id }) } },
    ...(isList ? { list: {} } : { struct: Buffer.alloc(0) }) }
  const structs = encode('Complex', { class: 1, inner: { wrapper } })
  node.pins.push({ a: slot, b: slot, type, links: link ? [link] : [], value: { class: 10000, set: true,
    concrete: { ...(variant && { index: variant }), value, structs } } })
  return node.pins.at(-1)
}

// The same basic struct can be used in either direction. The result enum and
// config filters are the 7.3 notification node signature, not project IDs.
export function notificationPin(graph, node, id) {
  const sending = node.generic.id === 4553
  const string = { class: 5, type: 6, wire: 6 }, entity = { type: 1, wire: 1 }
  const config = { class: 1, type: 20, wire: 20, filters: [{ id: 6 }, { id: 15 }] }
  const result = { class: 6, type: 210059, wire: 14, enumType: { id: 200059 } }
  const flow = { exit: [{ visible: true, slot: { kind: 2 } }] }
  if (sending) flow.enter = [{ visible: true, slot: { kind: 1 } }]
  specialize(graph, node, undefined, { kind: 1, struct: { id } }, sending ? 73014 : 73017,
    sending ? [credential, entity, struct(id), string, config] : [],
    sending ? [] : [string, result, config, entity, list(26, { class: 10001, struct: { id } }), list(31, credential)], flow)
  return structPin(node, sending ? 3 : 4, sending ? 2 : 4, id, !sending, undefined, 0)
}

export function structItem(graph, query, id, link, position) {
  const at = query(128, null)
  specialize(graph, at, 10, { kind: 1, struct: { id } }, 73, [list(26, { class: 10001, struct: { id } }), int], [struct(id)])
  structPin(at, 3, 0, id, true, link)
  param(at, 3, 1, 'Int', { literal: position })
  structPin(at, 4, 0, id, false)
  return at
}

// Native 169 has 100 typed element slots and defaults to one element.
export function assembleList(graph, query, id, links) {
  if (!links.length || links.length > 100) throw new Error('拼装结构体列表需要 1–100 行')
  const node = query(169, null)
  const count = { ...int, initial: Buffer.from('0802100122070801a206020803b206020801', 'hex') }
  specialize(graph, node, 10, { kind: 1, struct: { id } }, 47, [count, ...Array(100).fill(struct(id))],
    [list(26, { class: 10001, struct: { id } })])
  if (links.length !== 1) param(node, 3, 0, 'Int', { literal: links.length })
  for (let i = 0; i < 100; i++) structPin(node, 3, i + 1, id, false, links[i])
  structPin(node, 4, 0, id, true)
  return source(node)
}

export function getStruct(graph, node, id, entity, name) {
  specialize(graph, node, 174, { kind: 1, struct: { id } }, 23,
    [{ type: 1, wire: 1 }, { class: 5, type: 6, wire: 6 }, { class: 6, type: 4, wire: 4, enumType: { id: 1 } }], [struct(id)])
  const slot = { kind: 3, index: 0 }
  node.pins.push({ a: slot, b: slot, type: 1, links: [entity] })
  param(node, 3, 1, 'String', { literal: name })
  structPin(node, 4, 0, id, false, undefined, 21)
  return node
}

export function setStruct(graph, node, id, entity, name, link, notify) {
  const bool = { class: 6, type: 4, wire: 4, enumType: { id: 1 } }
  const enabled = { ...bool, flag: true, initial: Buffer.from('0806100122070801a206020804d206020801', 'hex') }
  specialize(graph, node, 174, { kind: 1, struct: { id } }, 27,
    [{ type: 1, wire: 1 }, { class: 5, type: 6, wire: 6 }, struct(id), bool, enabled], [],
    { enter: [{ visible: true, slot: { kind: 1 } }], exit: [{ visible: true, slot: { kind: 2 } }] })
  const slot = { kind: 3, index: 0 }
  node.pins.push({ a: slot, b: slot, type: 1, links: [entity] })
  param(node, 3, 1, 'String', { literal: name })
  structPin(node, 3, 2, id, false, link, 21)
  if (notify === false) param(node, 3, 4, 'Bool', { literal: false })
}

export function assembleCredentials(query, links) {
  if (!links.length || links.length > 100) throw new Error('拼装玩家凭证列表需要 1–100 个参局玩家')
  const node = query(169, 3929)
  if (links.length !== 1) param(node, 3, 0, 'Int', { literal: links.length })
  for (let i = 0; i < 100; i++) param(node, 3, i + 1, 'PlayerCredential', { variant: 11, link: links[i] })
  param(node, 4, 0, 'PlayerCredentialList', { variant: 11 })
  return source(node)
}

function dictionaryPin(node, kind, index, pair, variant, link) {
  const slot = { kind, index }
  const full = { ...pair, keyClient: 1, valueClient: 1 }
  const server = { type: 27, kind: 2, pair: encode('Pair', full) }
  const value = { class: 10003, item: { base: 1, server }, map: Buffer.alloc(0) }
  const structs = encode('Complex', { class: 1, inner: { wrapper: { class: 10003, pair: full } } })
  node.pins.push({ a: slot, b: slot, type: 27, links: link ? [link] : [],
    value: { class: 10000, set: true, concrete: { ...(variant && { index: variant }), value, structs } } })
}

export function nicknamePin(node, kind, index, link) {
  const variable = node.generic.id === 22 || node.generic.id === 50
  dictionaryPin(node, kind, index, { key: 30, value: 6 }, variable ? 20 : 0, link)
}

export function mirrorEvent(graph, node, id) {
  const pair = { key: 30, value: 25, id }
  const result = { class: 6, type: 210060, wire: 14, enumType: { id: 200060 } }
  specialize(graph, node, undefined, { kind: 2, pair }, 73010, [], [
    { class: 5, type: 6, wire: 6 }, result, { class: 10003, type: 27, wire: 27, pair },
  ], { exit: [{ visible: true, slot: { kind: 2 } }] })
  dictionaryPin(node, 4, 2, pair)
}

export function mirrorQuery(graph, query, entry, id, op, keyLink) {
  const pair = { key: 30, value: 25, id }
  const map = { class: 10003, type: 27, wire: 27, pair }
  const [typeId, inputs, output] = {
    1648: [325, [map], int], 1508: [326, [map], list(31, credential)], 1158: [320, [map, credential], struct(id)],
  }[op]
  const node = query(op, null)
  specialize(graph, node, 178, { kind: 2, pair }, typeId, inputs, [output])
  const slot = { kind: 3, index: 0 }
  node.pins.push({ a: slot, b: slot, type: 27, value: entry.pins.find(p => p.type === 27).value, links: [source(entry, 2)] })
  if (op === 1508) param(node, 4, 0, 'PlayerCredentialList', { variant: 7 })
  if (op === 1158) {
    param(node, 3, 1, 'PlayerCredential', { variant: 7, link: keyLink })
    structPin(node, 4, 0, id, false)
  }
  return node
}

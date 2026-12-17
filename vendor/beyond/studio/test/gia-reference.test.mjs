import test from 'node:test'
import assert from 'node:assert/strict'
import { createStudio } from '../index.js'
import { createDefaultClientTemplateProject, createDefaultProject, walk } from '../ui/authoring.js'
import { importGia, exportGia, inspectGia, validateGiaCompatibility, validateScriptGiaCompatibility, validateServerGiaCompatibility } from '../gia/codec.js'

test('new saves instantiate all six starter templates by reference after calibration, save and combined GIA import', () => {
  const kinds = { Group: 'container', Pic: 'image', Text: 'textbox', Hit: 'cursor', KeyHint: 'keyhint', PawnFx: 'animation' }
  const studio = createStudio()
  const source = `function OnStart()
    for _, name in ipairs({'Group', 'Pic', 'Text', 'Hit', 'KeyHint', 'PawnFx'}) do
      local ref = script.object:GetChild(name .. 'Ref')
      local index = ref.referencedPrefabIndex
      assert(type(index) == 'number' and index > 0)
      local instance = game.InstantiateClientUIControl(index, script.object)
      assert(instance.name == name and instance.prefabIndex == index)
    end
    print('references-ready')
  end`
  studio.patch({ op: 'addScript', controlAsset: 'server-control-template', controlId: 'n1', path: 'main.lua', source })
  function verify(current) {
    const { assets: { server, client, scripts } } = current.archiveData()
    const guids = [scripts[0].guid]
    for (const project of [server, client]) walk(project.root, node => {
      if (node !== client.root) guids.push(node.guid)
    })
    assert.equal(new Set(guids).size, guids.length)
    assert.equal(scripts[0].source, source)
    const refs = server.root.children[0].children.filter(n => n.kind === 'reference')
    assert.equal(refs.length, 6)
    for (const [name, kind] of Object.entries(kinds)) {
      const template = client.root.children.find(n => n.name === name)
      assert.equal(template.kind, kind)
      const ref = refs.find(n => n.name === `${name}Ref`)
      assert.equal(ref.active, true)
      assert.equal(ref.visible, false)
      assert.equal(Number(ref.referencedPrefabId), template.guid)
      assert.equal(ref.giaRaw.templateRefSlot, String(template.guid))
    }
    const play = current.playStart({ inspect: true })
    try {
      assert.match(play.logs.map(row => row.text).join('\n'), /references-ready/)
      assert.deepEqual(Object.fromEntries(play.tree[0].children.filter(n => n.instantiated).map(n => [n.name, n.kind])), kinds)
    } finally { current.playStop() }
  }
  verify(studio)
  const client = studio.patch({ op: 'selectAsset', assetType: 'client-control-template' })
  const pic = client.root.children.find(n => n.name === 'Pic')
  studio.patch({ op: 'setControlGuid', id: pic.id, guid: 1073745600, autoFillClientGuids: true })
  const restored = createStudio(JSON.parse(Buffer.from(studio.exportData('save').data, 'base64')))
  assert.equal(restored.archiveData().assets.client.root.children.find(n => n.name === 'Pic').guid, 1073745600)
  verify(restored)
  const bundle = restored.exportData('combined')
  const report = validateServerGiaCompatibility(Buffer.from(bundle.data, 'base64'))
  assert.ok(report.valid, report.errors.join('\n'))
  const imported = createStudio()
  imported.importData('gia', bundle.data, bundle.filename)
  verify(imported)
})

test('opening an older complete save keeps the unbound showcase and its original templates', () => {
  const legacy = createStudio().archiveData()
  legacy.assets.server = createDefaultProject()
  legacy.assets.client = createDefaultClientTemplateProject()
  const studio = createStudio()
  studio.importData('archive', Buffer.from(JSON.stringify(legacy)).toString('base64'))
  const { server, client } = studio.archiveData().assets
  assert.deepEqual(client.root.children.map(n => n.name), ['Lua实例化面板', 'imageWithFill', 'imageWithoutFill'])
  const refs = server.root.children[0].children.filter(n => n.kind === 'reference')
  assert.equal(refs.length, 1)
  assert.ok(!refs[0].referencedPrefabId)
  assert.equal(studio.exportData('save-gia').files.length, 1)
})

// Synthetic envelopes with the two exact Details.77 payloads observed in a
// 7.2.0 device export. The corresponding Info.index values were 617 and 618.
const PIC = Buffer.from('a81f8e93808004', 'hex'), TEXT = Buffer.from('a81f8f93808004', 'hex')
const cat = (...parts) => Buffer.concat(parts)
const vi = value => {
  const out = []
  do { out.push((value % 128) | (value >= 128 ? 128 : 0)); value = Math.floor(value / 128) } while (value)
  return Buffer.from(out)
}
const msg = (field, bytes) => cat(vi(field * 8 + 2), vi(bytes.length), bytes)
const num = (field, value) => cat(vi(field * 8), vi(value))
const str = (field, value) => msg(field, Buffer.from(value))
const slot = (field, bytes) => msg(505, msg(503, msg(field, bytes)))
const REF_GUID = 1073744900, SCRIPT_GUID = 1500000000
function envelope(payload) {
  const head = Buffer.alloc(20), tail = Buffer.alloc(4)
  ;[payload.length + 20, 1, 0x326, 3, payload.length].forEach((value, i) => head.writeUInt32BE(value, i * 4))
  tail.writeUInt32BE(0x679)
  return cat(head, payload, tail)
}
function reference({ inner = Buffer.alloc(0), outer = Buffer.alloc(0), mount = false, transform = true } = {}) {
  const rect = slot(13, msg(12, msg(501, msg(502, msg(508, Buffer.alloc(0))))))
  const content = cat(num(501, REF_GUID), transform ? rect : Buffer.alloc(0),
    msg(505, cat(msg(76, outer), num(501, 66), num(502, 89), msg(503, msg(77, inner)))),
    mount ? slot(74, msg(502, msg(1, num(1, SCRIPT_GUID)))) : Buffer.alloc(0))
  return cat(msg(1, cat(num(2, 1), num(3, 8), num(4, REF_GUID))), str(3, 'Reference'), num(5, 70), msg(19, msg(1, content)))
}
function fields(buffer) {
  let offset = 0
  const read = () => {
    let value = 0, scale = 1, byte
    do { byte = buffer[offset++]; value += (byte & 127) * scale; scale *= 128 } while (byte & 128)
    return value
  }
  const out = []
  while (offset < buffer.length) {
    const tag = read(), wire = tag & 7
    let value
    if (wire === 0) value = read()
    else { const length = wire === 2 ? read() : wire === 5 ? 4 : 8; value = buffer.subarray(offset, offset + length); offset += length }
    out.push([Math.floor(tag / 8), value])
  }
  return out
}
const all = (bytes, field) => fields(bytes).filter(([key]) => key === field).map(([, value]) => value)
const first = (bytes, field) => all(bytes, field)[0] ?? Buffer.alloc(0)
function referenceSlot(bytes) {
  const unit = first(bytes.subarray(20, -4), 1)
  const data = all(first(first(unit, 19), 1), 505).find(row => first(row, 501) === 66)
  return { outer: first(data, 76), inner: first(first(data, 503), 77) }
}
function scriptUnit(guid = SCRIPT_GUID) {
  return cat(msg(1, cat(num(2, 30), num(4, guid))), str(3, 'dependency'), num(5, 69),
    msg(35, msg(1, cat(num(1, guid), str(2, 'dependency'), str(3, 'dependency.lua'), str(5, 'return {}')))))
}

test('opaque reference bytes survive import, JSON reload, ordinary edits and GIA export', () => {
  const inner = Buffer.from('a81f9482808004', 'hex')
  const outer = Buffer.from('ff0080', 'hex')
  const input = envelope(msg(1, reference({ inner, outer })))
  assert.equal(inspectGia(input).templateCount, 1)
  const imported = importGia(input)
  const node = imported.project.root.children[0]
  assert.equal(node.kind, 'reference')
  assert.equal(node.referencedPrefabId, '', 'do not invent a target from opaque bytes')
  assert.equal(node.giaRaw.templateRefSlotBase64, inner.toString('base64'))
  assert.ok(imported.warnings.some(line => line.includes('二进制')))
  let studio = createStudio(imported.project)
  studio.patch({ op: 'set', id: node.id, key: 'name', value: 'Renamed' })
  studio.patch({ op: 'set', id: node.id, key: 'width', value: 160 })
  studio = createStudio(JSON.parse(Buffer.from(studio.exportData('save').data, 'base64')))
  const before = studio.archiveData()
  assert.throws(() => studio.patch({ op: 'set', id: node.id, key: 'referencedPrefabId', value: '1073742100' }), /原始配置/)
  assert.throws(() => studio.patch({ op: 'set', id: node.id, key: 'giaRaw.templateRefSlot', value: '1073742100' }), /原始配置/)
  assert.deepEqual(studio.archiveData(), before, 'unsupported binding edits must be atomic')
  const output = Buffer.from(studio.exportData('gia').data, 'base64')
  assert.deepEqual(referenceSlot(output), { inner, outer })
  const restored = importGia(output).project.root.children[0]
  assert.equal(restored.name, 'Renamed')
  assert.equal(restored.transformByPlatform.KEYBOARD.size.x, 160)
})

test('empty and non-numeric legacy slots round-trip unchanged', () => {
  for (const text of ['', 'template-index-2008']) {
    const inner = Buffer.from(text)
    const imported = importGia(envelope(msg(1, reference({ inner }))))
    assert.equal(imported.project.root.children[0].referencedPrefabId, text)
    assert.deepEqual(referenceSlot(exportGia(imported.project).buffer).inner, inner)
  }
})

test('native targets survive load, JSON, retargeting and clearing without converting the GUID to an asset number', () => {
  const input = envelope(msg(1, reference({ inner: PIC })))
  const imported = importGia(input)
  const ref = imported.project.root.children[0]
  assert.equal(ref.referencedPrefabId, '1073744270')
  assert.equal(ref.giaRaw.templateRefSlotBase64, undefined)
  const studio = createStudio(imported.project)
  const saved = studio.archiveData()
  // Simulate a JSON save created before the native wrapper was understood.
  const old = saved.assets.client.root.children[0]
  old.referencedPrefabId = old.giaRaw.templateRefSlot = ''
  old.giaRaw.templateRefSlotBase64 = PIC.toString('base64')
  const restored = createStudio(saved)
  const read = () => referenceSlot(Buffer.from(restored.exportData('gia', 'client-control-template').data, 'base64'))
  assert.equal(restored.archiveData().assets.client.root.children[0].referencedPrefabId, '1073744270')
  assert.deepEqual(read(), { inner: PIC, outer: Buffer.alloc(0) })
  restored.patch({ op: 'selectAsset', assetType: 'client-control-template' })
  restored.patch({ op: 'set', id: ref.id, key: 'referencedPrefabId', value: '1073744271' })
  assert.deepEqual(read().inner, TEXT)
  restored.patch({ op: 'set', id: ref.id, key: 'referencedPrefabId', value: '' })
  assert.deepEqual(read().inner, Buffer.alloc(0))
})

test('unknown, truncated and extended native configurations remain byte-exact', () => {
  for (const inner of [PIC.subarray(0, 6), cat(PIC, num(502, 1)), cat(PIC, TEXT), num(501, 617), num(502, 1073744270)]) {
    const imported = importGia(envelope(msg(1, reference({ inner }))))
    assert.equal(imported.project.root.children[0].referencedPrefabId, '')
    assert.deepEqual(referenceSlot(exportGia(imported.project).buffer).inner, inner)
  }
})

test('legacy decimal targets export as native GUIDs in templates and combined packages', () => {
  const text = '1073744270'
  const imported = importGia(envelope(msg(1, reference({ inner: Buffer.from(text) }))))
  const legacy = imported.project.root.children[0]
  assert.equal(legacy.referencedPrefabId, text)
  const result = exportGia(imported.project)
  assert.deepEqual(referenceSlot(result.buffer), { inner: PIC, outer: Buffer.alloc(0) })
  assert.equal(legacy.giaRaw.templateRefSlot, text)

  const studio = createStudio()
  studio.patch({ op: 'set', id: 'n4', key: 'name', value: 'LegacyPicRef' })
  studio.patch({ op: 'set', id: 'n4', key: 'referencedPrefabId', value: text })
  for (const format of ['gia', 'combined']) {
    const out = studio.exportData(format, 'server-control-template')
    const units = all(Buffer.from(out.data, 'base64').subarray(20, -4), 2)
    const unit = units.find(u => first(u, 3).toString() === 'LegacyPicRef')
    const row = all(first(first(unit, 19), 1), 505).find(entry => first(entry, 501) === 66)
    assert.deepEqual(all(row, 76), [Buffer.alloc(0)])
    assert.deepEqual(all(first(row, 503), 77), [PIC])
    assert.ok(!out.warnings.some(line => line.includes('重新绑定')))
  }
  const saved = JSON.parse(Buffer.from(studio.exportData('save').data, 'base64'))
  const ref = saved.assets.server.root.children[0].children.find(n => n.name === 'LegacyPicRef')
  assert.equal(ref.referencedPrefabId, text)
  assert.equal(ref.giaRaw.templateRefSlot, text)
})

test('the server group retains the native asset number when a target GUID changes', () => {
  const seed = createStudio().archiveData()
  seed.assets.server.root.giaInfoIndex = 620
  const pic = seed.assets.client.root.children[0]
  pic.guid = 1073744270
  const studio = createStudio(seed)
  studio.patch({ op: 'set', id: 'n4', key: 'referencedPrefabId', value: String(pic.guid) })
  studio.patch({ op: 'selectAsset', assetType: 'client-control-template' })
  studio.patch({ op: 'setControlGuid', id: pic.id, guid: 1073744271 })
  const bytes = Buffer.from(studio.exportData('combined').data, 'base64')
  assert.ok(validateServerGiaCompatibility(bytes).valid)
  const root = importGia(bytes).project.root
  assert.equal(root.giaInfoIndex, 620)
  assert.equal(root.children[0].children.find(n => n.kind === 'reference').referencedPrefabId, '1073744271')
})

test('compatibility checks identify legacy ASCII targets while import still allows recovery', () => {
  const marker = 'old-target', index = '1077136002'
  const studio = createStudio()
  studio.patch({ op: 'set', id: 'n4', key: 'name', value: 'PicRef' })
  studio.patch({ op: 'set', id: 'n4', key: 'referencedPrefabId', value: marker })
  const server = Buffer.from(studio.exportData('combined').data, 'base64')
  // Replace only the ten bytes of the reference, keeping the envelope and length prefixes intact.
  const before = msg(77, Buffer.from(marker))
  const offset = server.indexOf(before)
  assert.ok(offset > 0)
  msg(77, Buffer.from(index)).copy(server, offset)
  const report = validateServerGiaCompatibility(server)
  assert.equal(report.valid, false)
  assert.equal(report.errors.length, 1)
  assert.match(report.errors[0], /PicRef.*Details\.77.*1077136002/u)
  const client = envelope(msg(1, reference({ inner: Buffer.from(index) })))
  assert.ok(validateGiaCompatibility(client).errors.some(line => /Reference.*Details\.77.*1077136002/u.test(line)))
  studio.importData('gia', server.toString('base64'), 'legacy.gia')
  assert.equal(validateServerGiaCompatibility(Buffer.from(studio.exportData('combined').data, 'base64')).valid, true)
})

test('non-UI dependencies do not become controls, and attached scripts retain client mounts', () => {
  assert.equal(validateScriptGiaCompatibility(envelope(msg(1, scriptUnit(1073744901)))).valid, true)
  assert.equal(validateScriptGiaCompatibility(envelope(msg(1, scriptUnit()))).valid, false, 'legacy IDs remain readable but are not valid exports')
  const dependency = cat(msg(1, num(4, 1500000001)), str(3, 'unsupported resource'), num(5, 123))
  for (const scriptLocation of [1, 2]) {
    const input = envelope(cat(msg(1, reference({ mount: true })), msg(scriptLocation, scriptUnit()), msg(2, dependency)))
    const imported = importGia(input)
    assert.equal(imported.project.root.children.length, 1)
    assert.equal(imported.scripts.length, 1)
    assert.ok(imported.warnings.some(line => line.includes('跳过 1 个非 UI')))
    const target = createStudio()
    const result = target.importData('gia', input.toString('base64'), 'reference.gia')
    const script = result.snapshot.scripts.find(row => row.path === 'dependency.lua')
    assert.equal(script.controlAsset, 'client-control-template')
    assert.equal(script.controlName, 'Reference')
    assert.equal(script.mounted, true)
    assert.equal(script.guid, SCRIPT_GUID, 'keep original script identity and mount for explicit repair')
  }
})

test('invalid UI transforms still reject import without changing the existing save', () => {
  const target = createStudio()
  const before = target.archiveData()
  const input = envelope(cat(msg(1, reference({ transform: false, mount: true })), msg(2, scriptUnit())))
  assert.throws(() => target.importData('gia', input.toString('base64'), 'invalid.gia'), /缺少多平台变换/)
  assert.deepEqual(target.archiveData(), before)
})

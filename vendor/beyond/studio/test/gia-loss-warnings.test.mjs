import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createStudio } from '../index.js'
import { createNode } from '../ui/authoring.js'
import { PLATFORMS } from '../constants.js'

test('server and combined GIA round-trip rotation, visibility and activation', () => {
  const studio = createStudio()
  const archive = studio.archiveData()
  const root = archive.assets.server.root.children[0]
  root.children = Array.from({ length: 3 }, (_, i) => createNode('image', {
    id: `ellipse-${i}`, name: `ellipse-${i}`, imageId: 100002,
  }))
  for (const n of root.children) {
    for (const p of PLATFORMS) n.transformByPlatform[p].rotation.z = 30
  }
  root.visible = false
  root.children[0].active = false
  const before = structuredClone(archive)
  const s = createStudio(archive)
  for (const format of ['gia', 'combined']) {
    const result = s.exportData(format)
    const target = createStudio()
    target.importData('gia', result.data, result.filename)
    const restored = target.archiveData().assets.server.root.children[0]
    assert.equal(restored.visible, false)
    assert.equal(restored.children.length, 3)
    assert.equal(restored.children[0].active, false)
    for (const n of restored.children) {
      for (const p of PLATFORMS) assert.equal(n.transformByPlatform[p].rotation.z, 30)
    }
  }
  assert.deepEqual(archive, before, 'export must not remove the original JSON state')
})

test('individual server GIA explicitly reports excluded Lua source; combined retains it', () => {
  const studio = createStudio()
  const archive = studio.archiveData()
  archive.assets.scripts = [{
    id: '1073742110', guid: 1073742110,
    path: 'diary.lua', source: 'function OnStart() print("cover-ready") end',
    controlId: archive.assets.server.root.children[0].id,
    controlAsset: 'server-control-template',
  }]
  const s = createStudio(archive)
  const ui = s.exportData('gia')
  assert.ok(ui.warnings.some(w => /不包含 1 个 Lua 脚本的源码/.test(w)))
  const combined = s.exportData('combined')
  assert.ok(!combined.warnings.some(w => /不包含.*Lua 脚本/.test(w)))
  const loaded = createStudio()
  loaded.importData('gia', combined.data, combined.filename)
  assert.equal(loaded.archiveData().assets.scripts[0].source, archive.assets.scripts[0].source)
})

test('new scroll editor fields round-trip JSON and GIA reports unmapped settings', () => {
  const studio = createStudio()
  const set = (id, key, value) => studio.patch({ op: 'set', id, key, value })
  set('n7', 'showScrollBar', false)
  set('n5', 'itemPrefabId', 123)
  set('n5', 'layoutConstraint', 'Fixed')
  set('n5', 'layoutConstraintFixedCount', 3)
  set('n5', 'scrollDirection', 'Horizontal')
  const archive = studio.archiveData()
  const restored = createStudio(archive).archiveData().assets.server.root.children[0].children
  for (const id of ['n5', 'n7']) assert.deepEqual(restored.find(n => n.id === id), archive.assets.server.root.children[0].children.find(n => n.id === id))
  const result = studio.exportData('gia')
  assert.ok(result.warnings.some(w => /文本视窗交互\/滚动条开关/.test(w)))
  assert.ok(result.warnings.some(w => /网格列表项模板/.test(w)))
})

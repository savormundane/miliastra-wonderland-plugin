import test from 'node:test'
import assert from 'node:assert/strict'
import { createStudio } from '../index.js'
import { activeMirrorTemplate, executeCenterAction, mirrorTemplates, normalizeCenterAction, normalizeMirrorCenter } from '../../server/mirror-center.js'

const variables = {
  structs: [{ name: 'Mail', fields: [{ name: 'Text', type: 'String', default: 'Hi' }] }],
  saveStructs: [
    { name: 'Score', fields: [{ name: 'Gold', type: 'Int', default: 10 }, { name: 'Items', type: 'IntList', maxLength: 2 }] },
    { name: 'Banner', fields: [{ name: 'Text', type: 'String', default: 'Hello' }] },
  ],
}
const mirrorCenter = {
  players: [{ credential: 'A', seat: 1 }, { credential: 'B' }, { credential: 'C' }],
  entries: [{ index: 2, struct: 'Score', maxRows: 1 }],
  mirrors: [{ credential: 'A', key: 7, rows: { 2: [{}] } }, { credential: 'B', key: 7, rows: { 2: [{ Gold: 42 }] } }],
  notificationTemplates: [{ id: 10, name: 'Gift', struct: 'Mail' }, { id: 11, name: 'Reply', struct: 'Mail' }],
  notifications: [{ from: 'B', to: 'A', configId: 10, content: {} }, { from: 'C', to: 'A', configId: 11, content: {} }],
}

test('50 templates can share a base struct and a disabled cap survives reload', () => {
  const notificationTemplates = Array.from({ length: 50 }, (_, i) => ({ id: 10 + i, name: `Mail${i}`, struct: 'Mail', maxLength: 1 }))
  notificationTemplates[0].limitEnabled = false
  const pool = normalizeMirrorCenter({ ...mirrorCenter, notificationTemplates }, variables)
  const send = { kind: 'sendNotification', from: 'B', to: 'A', configId: 10, content: { Text: 'next' } }
  assert.equal(executeCenterAction(pool, send, 1).success, true)
  assert.equal(executeCenterAction(pool, { ...send, configId: 11 }, 1).success, false)
  assert.equal(normalizeMirrorCenter(pool, variables).notifications.length, 3)
  notificationTemplates.push({ id: 60, name: 'Extra', struct: 'Mail' })
  assert.throws(() => normalizeMirrorCenter({ notificationTemplates }, variables), /最多 50/)
})

test('legacy inboxes retain all pending messages through migration and reload', () => {
  const notifications = Array.from({ length: 101 }, (_, i) => ({ ...mirrorCenter.notifications[0], content: { Text: String(i) } }))
  const migrated = normalizeMirrorCenter({ ...mirrorCenter, notifications }, variables)
  assert.equal(migrated.notificationTemplates[0].maxLength, 50)
  assert.deepEqual(normalizeMirrorCenter(migrated, variables).notifications, notifications)
})

test('recipient shares 50 slots across templates even when a per-template cap is off', () => {
  const fixture = structuredClone(mirrorCenter)
  fixture.notificationTemplates[0].limitEnabled = false
  fixture.notificationTemplates[0].maxLength = 1
  const pool = normalizeMirrorCenter(fixture, variables)
  const send = { kind: 'sendNotification', from: 'C', to: 'A', configId: 10, content: { Text: 'new' } }
  for (let i = 2; i < 50; i++) assert.equal(executeCenterAction(pool, send, 1).success, true)
  assert.equal(executeCenterAction(pool, send, 1).reason, 'queueFull')
  assert.equal(executeCenterAction(pool, { ...send, to: 'B' }, 1).success, true)
  assert.equal(executeCenterAction(pool, { kind: 'requestNotifications', to: 'A', configId: 11 }, 1).count, 1)
  assert.equal(executeCenterAction(pool, send, 1).success, true)
  const structs = [{ name: 'Mail', fields: [{ name: 'Sender', type: 'PlayerCredential' }] }]
  assert.throws(() => normalizeMirrorCenter({ notificationTemplates: fixture.notificationTemplates }, { structs }), /玩家凭证/)
})

test('notification capacity isolates recipients and templates and keeps the oldest unread message', () => {
  const fixture = structuredClone(mirrorCenter)
  fixture.notificationTemplates[0].maxLength = 1
  const pool = normalizeMirrorCenter(fixture, variables)
  const send = { kind: 'sendNotification', from: 'C', to: 'A', configId: 10, content: { Text: 'new' } }
  const run = action => executeCenterAction(pool, action, 1)
  assert.equal(run(send).success, false)
  assert.equal(run({ ...send, to: 'B' }).success, true)
  assert.equal(run({ ...send, configId: 11 }).success, true)
  assert.deepEqual(run({ kind: 'requestNotifications', to: 'A', configId: 10 }).contents, [{ Text: 'Hi' }])
  assert.equal(run(send).success, true)
  fixture.notifications.push(send)
  assert.throws(() => normalizeMirrorCenter(fixture, variables), /通知队列/)
})

test('mirror fixtures round-trip through agent updates, failed edits keep the complete project intact', () => {
  const studio = createStudio()
  const patch = changes => studio.patch({ op: 'patchServerLogic', expectedRevision: studio.get().version, changes })
  const first = patch({ variables, mirrorCenter }).serverLogic.mirrorCenter
  assert.deepEqual(first.mirrors[0].rows[2], [{ Gold: 10, Items: [] }])
  assert.deepEqual(first.notifications[0].content, { Text: 'Hi' })
  const next = patch({ mirrorCenter: { players: [...first.players, { credential: 'D' }] } }).serverLogic.mirrorCenter
  assert.deepEqual(next.mirrors, first.mirrors)
  assert.equal(next.notifications.length, 2)
  const version = studio.get().version
  for (const invalid of [
    { players: first.players.slice(1) }, { players: [...first.players, { credential: 'A' }] },
    { players: [...first.players, { credential: 'D', seat: 1 }] }, { entries: [{ index: 2, struct: 'Mail', maxRows: 1 }] },
    { mirrors: [{ credential: 'A', key: 0, rows: { 2: [{}, {}] } }] },
    { mirrors: [{ credential: 'A', key: 0, rows: { 2: [{ Items: [1, 2, 3] }] } }] },
    { notifications: [{ from: 'B', to: 'A', configId: 10, content: { Text: 23 } }] },
    { notificationTemplates: [{ id: 10, name: 'Gift', struct: 'Score' }] },
  ]) assert.throws(() => patch({ mirrorCenter: invalid }), /mirrorCenter/)
  assert.equal(studio.get().version, version)
  const restored = createStudio(JSON.parse(Buffer.from(studio.exportData('save').data, 'base64').toString('utf8')))
  assert.deepEqual(restored.get().serverLogic.mirrorCenter, next)
})

test('range requests walk consecutive keys from one random start within inclusive bounds', () => {
  const mirrors = [4, 1, 7, 2, 6, 3].map(key => ({ key, credential: String(key), rows: {} }))
  const request = { kind: 'requestMirrors', mode: 'range', min: 2, max: 6, count: 3 }
  const sample = n => executeCenterAction({ mirrors }, request, 1, () => n).credentials
  assert.deepEqual(sample(0), ['2', '3', '4'])
  assert.deepEqual(sample(0.6), ['6', '2', '3'])
  assert.deepEqual(mirrors.map(m => m.key), [4, 1, 7, 2, 6, 3])
})

test('pool previews share keys, sample without replacement, and consume only the selected inbox in the copy', () => {
  const studio = createStudio({ serverLogic: { variables, mirrorCenter } })
  const { mirrorCenter: pool, variables: vars } = studio.get().serverLogic
  const run = action => executeCenterAction(pool, normalizeCenterAction({ eventName: 'Preview', ...action }, pool, vars), 1, () => 0.999)
  const hit = run({ kind: 'requestMirrors', mode: 'range', min: 7, max: 7, count: 4 })
  assert.deepEqual(hit.credentials, ['A', 'B'])
  hit.mirrors.B.rows[2][0].Gold = -1
  const again = run({ kind: 'requestMirrors', mode: 'players', credentials: ['C', 'B', 'B'] })
  assert.deepEqual(again.credentials, ['B'])
  assert.equal(again.mirrors.B.rows[2][0].Gold, 42)
  assert.equal(run({ kind: 'requestMirrors', mode: 'random', count: 1 }).count, 1)
  const claim = { kind: 'requestNotifications', to: 'PlayerSelf', configId: 10 }
  assert.deepEqual(run(claim).senders, ['B'])
  assert.equal(run(claim).count, 0)
  assert.equal(pool.notifications.length, 1)
  assert.equal(studio.get().serverLogic.mirrorCenter.notifications.length, 2)
})

test('old flat mirror centers keep their shape and expose one implicit template', () => {
  const normalized = normalizeMirrorCenter(mirrorCenter, variables)
  assert.deepEqual(Object.keys(normalized).sort(), ['entries', 'mirrors', 'notificationTemplates', 'notifications', 'players'])
  assert.equal(normalized.activeTemplateId, undefined)
  assert.deepEqual(mirrorTemplates(normalized), [{
    id: 1, name: '镜像存档', entries: normalized.entries, mirrors: normalized.mirrors,
  }])
  assert.equal(activeMirrorTemplate(normalized).id, 1)
  assert.deepEqual(mirrorTemplates({ players: [] }), [])
  assert.deepEqual(mirrorTemplates(undefined), [])
  assert.equal(activeMirrorTemplate(undefined), undefined)
})

test('templated mirror centers switch, disable and still accept flat active-template patches', () => {
  const seeded = {
    players: [{ credential: 'A', seat: 1 }, { credential: 'B' }, { credential: 'C' }],
    templates: [
      { id: 1, name: '主模板', entries: [{ index: 2, struct: 'Score', maxRows: 2, name: '分数' }],
        mirrors: [{ credential: 'A', key: 1, rows: { 2: [{ Gold: 11 }] } }, { credential: 'B', key: 2, rows: { 2: [{ Gold: 22 }] } }] },
      { id: 2, name: '活动模板', entries: [{ index: 3, struct: 'Banner', maxRows: 1 }],
        mirrors: [{ credential: 'C', key: 9, rows: { 3: [{ Text: '活动' }] } }] },
    ],
    activeTemplateId: 2,
  }
  const studio = createStudio({ serverLogic: { variables, mirrorCenter: seeded } })
  const patch = changes => studio.patch({ op: 'patchServerLogic', expectedRevision: studio.get().version, changes })
  const read = (center, action) => executeCenterAction(center, normalizeCenterAction({ eventName: 'Preview', ...action }, center, variables), 1, () => 0)
  const first = studio.get().serverLogic.mirrorCenter
  assert.equal(first.entries, undefined)
  assert.equal(first.mirrors, undefined)
  assert.equal(first.activeTemplateId, 2)
  assert.deepEqual(first.templates.map(({ id }) => id), [1, 2])
  assert.equal(first.templates[0].entries[0].name, '分数')
  assert.equal(first.templates[1].entries[0].name, undefined)
  assert.deepEqual(normalizeMirrorCenter(first, variables), first)
  assert.deepEqual(read(first, { kind: 'requestMirrors', mode: 'players', credentials: ['A', 'B', 'C'] }).credentials, ['C'])

  const switched = patch({ mirrorCenter: { activeTemplateId: 1 } }).serverLogic.mirrorCenter
  assert.deepEqual(read(switched, { kind: 'requestMirrors', mode: 'players', credentials: ['A', 'B', 'C'] }).credentials, ['A', 'B'])
  const disabled = patch({ mirrorCenter: { activeTemplateId: 0 } }).serverLogic.mirrorCenter
  assert.deepEqual(read(disabled, { kind: 'requestMirrors', mode: 'random', count: 5 }),
    { success: true, count: 0, credentials: [], mirrors: {} })
  const version = studio.get().version
  assert.throws(() => patch({ mirrorCenter: { mirrors: [] } }), /没有启用的镜像模板/)
  assert.equal(studio.get().version, version)

  const updated = patch({ mirrorCenter: {
    activeTemplateId: 1,
    entries: [{ index: 2, struct: 'Score', maxRows: 3, name: '积分' }],
    mirrors: [{ credential: 'C', key: 5, rows: { 2: [{ Gold: 99 }] } }],
  } }).serverLogic.mirrorCenter
  assert.equal(updated.activeTemplateId, 1)
  assert.equal(updated.entries, undefined)
  assert.equal(updated.mirrors, undefined)
  assert.deepEqual(updated.templates[0].entries, [{ index: 2, struct: 'Score', maxRows: 3, name: '积分' }])
  assert.deepEqual(updated.templates[0].mirrors, [{ credential: 'C', key: 5, rows: { 2: [{ Gold: 99, Items: [] }] } }])
  assert.deepEqual(updated.templates[1], first.templates[1])
  assert.equal(read(updated, { kind: 'requestMirrors', mode: 'players', credentials: ['C'] }).mirrors.C.key, 5)

  const restored = createStudio(JSON.parse(Buffer.from(studio.exportData('save').data, 'base64').toString('utf8')))
  assert.deepEqual(restored.get().serverLogic.mirrorCenter, studio.get().serverLogic.mirrorCenter)
})

test('old flat centers convert to templates without leaving duplicate sections', () => {
  const studio = createStudio({ serverLogic: { variables, mirrorCenter } })
  const patch = changes => studio.patch({ op: 'patchServerLogic', expectedRevision: studio.get().version, changes })
  const old = studio.get().serverLogic.mirrorCenter
  const migrated = patch({ mirrorCenter: { templates: [
    { id: 1, name: '镜像存档', entries: old.entries, mirrors: old.mirrors },
    { id: 2, name: '活动模板', entries: [{ index: 3, struct: 'Banner', maxRows: 2 }], mirrors: [] },
  ] } }).serverLogic.mirrorCenter
  assert.equal(migrated.activeTemplateId, 1)
  assert.equal(migrated.entries, undefined)
  assert.equal(migrated.mirrors, undefined)
  assert.deepEqual(migrated.templates.map(({ id, name }) => ({ id, name })), [
    { id: 1, name: '镜像存档' }, { id: 2, name: '活动模板' },
  ])
  assert.deepEqual(migrated.templates[0].entries, old.entries)
  assert.deepEqual(migrated.templates[0].mirrors, old.mirrors)
})

test('templated mirror centers reject mixed, duplicate and dangling definitions', () => {
  const base = { players: [{ credential: 'A' }], notificationTemplates: [], notifications: [] }
  for (const invalid of [
    { templates: [{ id: 1, name: 'A' }, { id: 1, name: 'B' }] },
    { templates: [{ id: 0, name: 'A' }] },
    { templates: [{ id: 2, name: 'A' }], activeTemplateId: 3 },
    { templates: [{ id: 1, name: 'A' }], entries: [] },
    { templates: [{ id: 1, name: 'A', entries: [{ index: 2, struct: 'Score', maxRows: 1 }],
      mirrors: [{ credential: 'A', key: 1, rows: { 3: [{}] } }] }] },
    { templates: [
      { id: 1, name: 'A', entries: [{ index: 2, struct: 'Score', maxRows: 1 }] },
      { id: 2, name: 'B', entries: [{ index: 3, struct: 'Banner', maxRows: 1 }],
        mirrors: [{ credential: 'A', key: 1, rows: { 2: [{}] } }] },
    ] },
  ]) assert.throws(() => normalizeMirrorCenter({ ...base, ...invalid }, variables), /mirrorCenter/)
})

test('callback values distinguish the mirror key and a member named key', t => {
  const action = (name, value) => ({ kind: 'setCustomVariable', entityType: 'Level', name, value })
  const studio = createStudio({ serverLogic: {
    variables: { saveStructs: [{ name: 'Row', fields: [{ name: 'key', type: 'Int' }] }] },
    mirrorCenter: { players: [{ credential: 'A' }], entries: [{ index: 2, struct: 'Row', maxRows: 1 }],
      mirrors: [{ credential: 'A', key: 7, rows: { 2: [{ key: 42 }] } }] },
    rules: [
      { event: 'entityCreated', entityType: 'Level', actions: [{ kind: 'requestMirrors', eventName: 'read', mode: 'random', count: 1 }] },
      { event: 'mirrorReceived', eventName: 'read', entityType: 'Level', actions: [
        action('Group', { fromResult: 'mirrors', index: 0, field: 'key' }),
        action('Member', { fromResult: 'mirrors', index: 0, entry: 2, row: 0, field: 'key' }),
      ] },
    ],
  } })
  t.after(() => studio.playStop())
  const level = studio.playStart().server.vars.Level
  assert.equal(level.Group.value, 7)
  assert.equal(level.Member.value, 42)
  assert.throws(() => studio.patch({ op: 'setServerLogic', logic: { rules: [{
    event: 'notificationSent', entityType: 'Level', eventName: 'sent', actions: [action('Count', { fromResult: 'count' })],
  }] } }), /notificationSent has no count/)
})

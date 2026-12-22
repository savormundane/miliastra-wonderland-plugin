import { activeMirrorTemplate } from '../../server/mirror-center.js'
import { MIRROR_VARIABLE_NAME } from '../../server/index.js'

function usesMirrorVariable(input) {
  if (!input || typeof input !== 'object') return false
  if (input.fromVariable?.name === MIRROR_VARIABLE_NAME) return true
  return Object.values(input).some(usesMirrorVariable)
}

function readsMirrorData(input) {
  if (!input || typeof input !== 'object') return false
  if (['mirrors', 'credentials', 'count'].includes(input.fromResult)) return true
  return Object.values(input).some(readsMirrorData)
}

export function requiresStructureReference(rules) {
  return rules.some(r => r.event === 'notificationsReceived' || r.name === MIRROR_VARIABLE_NAME ||
    (r.event === 'mirrorReceived' && readsMirrorData(r.actions)) ||
    r.actions.some(a => a.kind === 'sendNotification' || a.name === MIRROR_VARIABLE_NAME || usesMirrorVariable(a)))
}

// Keep trial credentials, inboxes and saved rows out of the exported configuration.
export function serverRequirements(logic, rules) {
  const center = logic.mirrorCenter
  const actions = rules.flatMap(rule => rule.actions)
  const mirror = rules.some(rule => rule.event === 'mirrorReceived' || rule.name === MIRROR_VARIABLE_NAME) ||
    actions.some(a => a.kind === 'requestMirrors' || a.name === MIRROR_VARIABLE_NAME || usesMirrorVariable(a))
  const template = mirror && activeMirrorTemplate(center)
  const configs = new Set(actions.filter(a => a.kind === 'requestNotifications' || a.kind === 'sendNotification').map(a => a.configId))
  const receivers = rules.filter(r => r.event === 'notificationsReceived')
  const notifications = (center?.notificationTemplates ?? []).filter(t => configs.has(t.id) || receivers.some(r => !r.struct || r.struct === t.struct))
  const rows = []
  if (mirror) rows.push(template ? `2_mirror_1 · ${template.name} · 1:Int${template.entries.map(e => ` · ${e.index}:${e.struct}[${e.maxRows}]`).join('')}` : '2_mirror_1')
  for (const t of notifications) rows.push(`${t.name} · ID ${t.id} · ${t.struct}`)
  return rows
}

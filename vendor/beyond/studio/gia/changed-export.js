import { createHash } from 'node:crypto'
import { walk } from '../ui/authoring.js'
import { snapshotProject } from '../ui/project.js'
import { exportCombinedGia, exportGia, exportScriptGia } from './codec.js'
import { templateDependencyWarnings } from './partial-export.js'

const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('base64url')
const key = (group, id) => `${group}:${id}`

// Keep only fingerprints and display metadata in the session. A child edit
// must not mark each of its parents (or a whole template) as modified.
export function exportBaseline({ assets: { server, client, scripts }, serverLogic, scriptSync, meta }) {
  const rows = []
  for (const [group, project] of Object.entries({ server, client })) {
    walk(project.root, ({ children, ...node }, parent) => {
      if (!parent && group === 'client') return // synthetic template list
      rows.push({ id: key(group, node.id), group, name: node.name, guid: node.guid,
        parentId: parent && (group === 'server' || parent !== project.root) ? key(group, parent.id) : '',
        digest: hash(node) })
    })
  }
  const controls = new Set(rows.map(row => row.id))
  for (const script of scripts) {
    const legacyClient = !script.controlAsset && !controls.has(key('server', script.controlId)) && controls.has(key('client', script.controlId))
    const group = legacyClient || script.controlAsset === 'client-control-template' ? 'client' : 'server'
    rows.push({ id: key('scripts', script.id), group: 'scripts', name: script.path || `${script.id}.lua`,
      guid: script.guid, parentId: '', mount: script.controlId ? key(group, script.controlId) : '',
      empty: !script.path && !script.source, digest: hash(script) })
  }
  for (const [id, name, value] of [['name', '存档名称', meta.name], ['logic', '服务端逻辑', serverLogic], ['sync', '实机脚本同步', scriptSync]]) {
    rows.push({ id: key('archive', id), group: 'archive', parentId: '', name, digest: hash(value) })
  }
  return rows
}

// Compare sibling order only among surviving nodes, so inserting/removing a
// single control doesn't label the rest of the list as reordered.
function siblingPositions(rows, other) {
  const counts = new Map(), positions = new Map()
  for (const row of rows) {
    if (row.group === 'scripts' || row.group === 'archive' || other.get(row.id)?.parentId !== row.parentId) continue
    const parent = row.parentId || row.group
    const position = counts.get(parent) || 0
    positions.set(row.id, position)
    counts.set(parent, position + 1)
  }
  return positions
}

export function changedChoices(archive, baseline) {
  const current = exportBaseline(archive)
  const before = new Map(baseline.map(row => [row.id, row]))
  const after = new Map(current.map(row => [row.id, row]))
  const original = siblingPositions(baseline, after), positions = siblingPositions(current, before)
  const rows = []
  for (const { digest, ...row } of current) {
    const old = before.get(row.id)
    if (old?.digest === digest && row.parentId === old.parentId && original.get(row.id) === positions.get(row.id)) continue
    const ancestors = []
    for (let id = row.parentId; id; id = after.get(id)?.parentId) ancestors.push(id)
    rows.push({ ...row, ancestorIds: ancestors, change: old ? 'modified' : 'added', disabled: !!row.empty || row.group === 'archive' })
  }
  for (const { digest, ...row } of baseline) {
    if (!after.has(row.id)) rows.push({ ...row, ancestorIds: [], change: 'deleted', disabled: true })
  }
  return { revision: hash([baseline, current]), rows }
}

// Projects below are archive copies. Preserve the actual parent chain and its
// four-platform transforms, never unselected siblings or stale GenericSlots.
function selectedTree(project, group, selected) {
  function keep(node) {
    node.children = node.children.filter(keep)
    node.scriptMappingIds = []
    return node.children.length || selected.has(key(group, node.id))
  }
  if (!keep(project.root)) return null
  if (!project.root.children.length) throw new Error('服务端容器需要至少一个根控件')
  project.selectedId = project.root.children[0].id
  return project
}

export function prepareChanges(archive, baseline, { changeIds, expectedRevision }, preview = false) {
  const { assets } = archive
  const { rows, revision } = changedChoices(archive, baseline)
  if (revision !== expectedRevision) throw new Error('revision conflict: reload export choices')
  if (!Array.isArray(changeIds) || !changeIds.length) throw new Error('请选择至少一项改动')
  const available = new Map(rows.filter(row => !row.disabled).map(row => [row.id, row]))
  const selected = new Set()
  for (const id of changeIds) {
    const row = available.get(id)
    if (!row) throw new Error('改动项已失效，请重新打开导出窗口')
    selected.add(id)
    for (const parent of row.ancestorIds) selected.add(parent)
  }
  const scripts = assets.scripts.filter(script => selected.has(key('scripts', script.id)))
  if (preview && scripts.length) {
    const { source, path } = scripts[0]
    return { script: { path, source: source.slice(0, 8192), truncated: source.length > 8192 }, warnings: [] }
  }
  const root = assets.server.root
  if (selected.has(key('server', root.id)) && !root.children.some(node => selected.has(key('server', node.id)))) {
    // A UIControlGroup cannot be written without its client root container.
    if (root.children[0]) selected.add(key('server', root.children[0].id))
  }
  const server = selectedTree(assets.server, 'server', selected)
  const client = selectedTree(assets.client, 'client', selected)
  const warnings = templateDependencyWarnings(server, client)
  if (preview) {
    const project = server || client
    const group = server ? 'server' : 'client'
    walk(project.root, node => { if (key(group, node.id) === changeIds[0]) project.selectedId = node.id })
    return { snapshot: snapshotProject(project), warnings }
  }
  for (const script of scripts) {
    const mount = available.get(key('scripts', script.id)).mount
    if (mount && !selected.has(mount)) {
      script.controlId = ''; script.controlAsset = ''
      warnings.push('部分脚本的挂载控件未选中，导入后需重新挂载。')
    } else if (mount && !script.controlAsset) script.controlAsset = mount.startsWith('client:') ? 'client-control-template' : 'server-control-template'
  }
  const result = server && client ? exportCombinedGia(server, client, { scripts })
    : server || client ? exportGia(server || client, { scripts, includeScriptMappings: true })
      : exportScriptGia(scripts)
  return { ...result, warnings: [...new Set([...warnings, ...result.warnings])] }
}

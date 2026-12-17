import data from './ui-vfx-data.json' with { type: 'json' }

export const UI_VFX_SOURCE = 'https://oss.070077.xyz/uivfx/'
export const UI_VFX_VERSION = data.version
export const UI_VFX_PREFIX = '/qxqy-vfx/'

// Built-in rows and media are immutable. Dynamic rows are appended after them
// and never replace a pinned entry; that keeps offline playback deterministic.
export const UI_VFX_CATALOG = data.assets.map(Object.freeze)
const byId = new Map(UI_VFX_CATALOG.map(item => [item.id, item]))
const extraFiles = new Set()
const dynamicMedia = Object.freeze({ dynamic: true, duration: null, bytes: null, sha256: null })
const measuredDurations = new Map()

export function validateVfxRow({ id, scope, width, height, loop, video, icon, audio }) {
  if (!Number.isSafeInteger(id) || id <= 0) throw new Error('Invalid UI effect ID')
  if (scope !== 'ui' && scope !== 'screen') throw new Error('Invalid UI effect scope')
  if (![width, height].every(n => Number.isInteger(n) && n > 0 && n <= 8192)) throw new Error('Invalid UI effect dimensions')
  if (typeof loop !== 'boolean') throw new Error('Invalid UI effect loop flag')
  if (video !== `video/${id}.webm`) throw new Error('Invalid UI effect video path')
  if (icon !== `icon/${id}.png`) throw new Error('Invalid UI effect icon path')
  if (new Set(audio).size !== audio.length) throw new Error('Duplicate UI effect audio path')
  for (const path of audio) {
    const match = typeof path === 'string' && /^audio\/(\d+)(?:_\d+)?\.mp3$/.exec(path)
    if (!match || match[1] !== String(id)) throw new Error('Invalid UI effect audio path')
  }
}

// Hosts install rows parsed from the live OSS catalog into every process. The
// worker and browser never read provider JSON; they receive these plain rows.
export function installVfxRows(rows) {
  rows.forEach(validateVfxRow)
  let added = 0
  for (const row of rows) {
    if (byId.has(row.id)) continue
    const frozen = Object.freeze({ ...row, audio: Object.freeze([...row.audio]), dynamic: true })
    byId.set(frozen.id, frozen)
    UI_VFX_CATALOG.push(frozen)
    for (const path of [frozen.video, frozen.icon, ...frozen.audio]) extraFiles.add(path)
    added++
  }
  return added
}

export function uiVfxAsset(id, kind = 'animation') {
  const asset = byId.get(Number(id))
  return asset?.scope === (kind === 'fullscreen' ? 'screen' : 'ui') ? asset : null
}
export function uiVfxMedia(path) {
  if (Object.hasOwn(data.files, path)) return data.files[path]
  return extraFiles.has(path) ? dynamicMedia : null
}
export function uiVfxUrl(path) { return uiVfxMedia(path) ? `${UI_VFX_PREFIX}${UI_VFX_VERSION}/${path}` : null }

// The live catalog omits duration. A browser video reports it in loadeddata;
// recording it here makes culling and loop projection deterministic afterwards.
export function recordVfxDuration(id, seconds) {
  const asset = byId.get(Number(id))
  const value = Number(seconds)
  if (!asset || asset.duration != null) return null
  if (!Number.isFinite(value) || value <= 0 || value > 600) return null
  measuredDurations.set(asset.id, value)
  return value
}

export function uiVfxDuration(asset) {
  if (!asset) return null
  if (asset.duration != null) return asset.duration
  return measuredDurations.get(asset.id) ?? null
}

// Resource playback convention from ugc-tool, not a device timing contract.
// A row without a pinned or measured duration keeps playing; a one-shot row is
// released only after media metadata supplies its real length.
export function uiVfxTime(asset, elapsed, duration = uiVfxDuration(asset)) {
  const time = Math.max(0, elapsed || 0)
  if (!Number.isFinite(duration) || duration <= 0) return time
  if (time < duration) return time
  return asset.loop ? duration / 2 + (time - duration) % (duration / 2) : null
}

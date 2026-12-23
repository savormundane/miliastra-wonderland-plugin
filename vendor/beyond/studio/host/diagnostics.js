import { getSystemErrorMap } from 'node:util'

const systemErrors = getSystemErrorMap()

// Filesystem errors include absolute paths, and V8 can quote the input in a
// SyntaxError. Only send the operation/code or parser location to a client.
export function errorReason(error, timeout) {
  if (error?.name === 'AbortError' && timeout) return `Timeout (${timeout} ms)`
  if (error instanceof SyntaxError) {
    const message = error.message
    if (message.includes('is not valid JSON')) return `Invalid JSON: ${message.match(/^Unexpected token '.'/s)?.[0] || 'unexpected token'}`
    return `Invalid JSON: ${message.slice(0, 180)}`
  }
  const code = error?.cause?.code || error?.code
  if (code) return [error.syscall, code, systemErrors.get(error.errno)?.[1]].filter(Boolean).join(': ')
  return String(error?.message || error || 'Unknown error').slice(0, 240)
}

// Keep discovery results bounded even if an entire subtree is inaccessible.
export function recordScanError(scan, path, error) {
  scan.unreadableEntries++
  if (scan.readErrors.length < 3) scan.readErrors.push(`${path.replaceAll('\\', '/') || '.'}: ${errorReason(error)}`)
}

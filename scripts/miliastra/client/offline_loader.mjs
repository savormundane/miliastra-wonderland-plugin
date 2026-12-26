// Prepend this helper to a single worker. It imports only manifest-checked modules.
async function loadPinned(runtime, use) {
  self.luaBinary = Uint8Array.from(atob(runtime.wasm), c => c.charCodeAt(0))
  self.canvasAdapter = {createCanvas: (w, h) => new OffscreenCanvas(w, h)}
  self.process = {hrtime: {bigint: () => BigInt(Math.floor(performance.now() * 1e6))}}
  self.Buffer = class extends Uint8Array {
    static from(v) { return new this(typeof v === 'string' ? new TextEncoder().encode(v) : v) }
    toString(_, from = 0, to = this.length) { return new TextDecoder().decode(this.subarray(from, to)) }
    readUInt32LE(i) { return new DataView(this.buffer, this.byteOffset, this.byteLength).getUint32(i, true) }
  }
  const urls = new Map()
  try {
    for (const [name, code] of runtime.modules) {
      const source = code.replace(/'mw-preview:([^']+)'/g, (_, dep) => {
        if (!urls.has(dep)) throw new Error('Missing module ' + dep)
        return JSON.stringify(urls.get(dep))
      })
      urls.set(name, URL.createObjectURL(new Blob([source], {type: 'text/javascript'})))
    }
    return await use(urls)
  } finally {
    for (const url of urls.values()) URL.revokeObjectURL(url)
  }
}

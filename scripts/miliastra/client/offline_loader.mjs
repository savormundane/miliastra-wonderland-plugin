// Prepend this helper to a single worker. It imports only the modules browser.py packed into the page.
async function loadPacked(runtime, use) {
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

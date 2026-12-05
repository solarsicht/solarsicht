// Die Demo-Daten sind bewusst nicht statisch importiert. Vite legt das
// komprimierte JSON in einen eigenen Chunk und lädt es erst, wenn der
// Mock-Modus aktiv ist (URL-Parameter ?mock=1 oder API nicht erreichbar).
// gzip hält den Demo-Chunk klein; entpackt wird mit der Browser-API
// DecompressionStream (Chrome/Edge 80+, Firefox 113+, Safari 16.4+).
let cachedSnapshot = null

async function loadCompressedMock() {
  const { default: url } = await import('./data.json.gz?url')
  const response = await fetch(url)
  if (!response.ok) {
    throw new Error(`Demo-Daten konnten nicht geladen werden (HTTP ${response.status}).`)
  }
  // Some servers (vite preview, static hosts) deliver *.gz with
  // "Content-Encoding: gzip", so the browser has already unpacked it.
  // Only decompress when the gzip magic bytes are really there.
  const bytes = new Uint8Array(await response.arrayBuffer())
  if (bytes[0] !== 0x1f || bytes[1] !== 0x8b) {
    return JSON.parse(new TextDecoder().decode(bytes))
  }
  if (typeof DecompressionStream === 'undefined') {
    throw new Error('Dieser Browser kann die komprimierten Demo-Daten nicht entpacken.')
  }
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))
  const text = await new Response(stream).text()
  return JSON.parse(text)
}

export async function loadMockData() {
  if (!cachedSnapshot) {
    cachedSnapshot = await loadCompressedMock()
  }
  return cachedSnapshot
}

export async function mockSnapshot() {
  const data = await loadMockData()
  // JSON-Klon: funktioniert auch in älteren WebViews ohne structuredClone.
  return JSON.parse(JSON.stringify({
    site: data.mockSite,
    forecast: data.mockForecast,
    history: data.mockHistory,
    compare: data.mockCompare,
  }))
}

const JSON_HEADERS = { 'Content-Type': 'application/json' }

// These auth endpoints may legitimately answer 401 (wrong password) or are
// part of the login flow.  They must not trigger the global redirect.
const PUBLIC_AUTH_PATHS = new Set([
  'auth/status',
  'auth/login',
  'auth/logout',
  'auth/setup',
])

function baseUrl() {
  return new URL('api/', document.baseURI)
}

function normalizedPath(path) {
  return String(path || '')
    .replace(/^\.?\//, '')
    .replace(/^api\//, '')
    .split('?')[0]
}

function notifyUnauthorized(path) {
  if (PUBLIC_AUTH_PATHS.has(normalizedPath(path))) return
  try {
    window.dispatchEvent(new CustomEvent('solarsicht:unauthorized'))
  } catch {
    // optional: in very old webviews CustomEvent may be unavailable
  }
}

export function apiUrl(path) {
  const clean = String(path || '')
    .replace(/^\.?\//, '')
    .replace(/^api\//, '')
  return new URL(clean, baseUrl()).toString()
}

export function forceMock() {
  try {
    const outer = new URLSearchParams(window.location.search)
    if (outer.get('mock') === '1') return true
    const hash = window.location.hash || ''
    const qs = hash.includes('?') ? hash.slice(hash.indexOf('?') + 1) : ''
    return new URLSearchParams(qs).get('mock') === '1'
  } catch {
    return false
  }
}

export class ApiError extends Error {
  constructor(message, status = 0, payload = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.payload = payload
  }
}

export async function apiRequest(path, options = {}) {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), options.timeout ?? 6000)
  const { timeout: _timeout, ...fetchOptions } = options
  const url = apiUrl(path)
  try {
    const response = await fetch(url, {
      ...fetchOptions,
      signal: controller.signal,
      headers: {
        Accept: 'application/json',
        ...(fetchOptions.body ? JSON_HEADERS : {}),
        ...(fetchOptions.headers || {}),
      },
    })
    const raw = await response.text().catch(() => '')
    let payload = null
    if (raw.trim()) {
      try {
        payload = JSON.parse(raw)
      } catch {
        if (response.ok) {
          throw new ApiError('Die API lieferte keine gültige JSON-Antwort.', response.status, raw)
        }
      }
    }
    if (!response.ok) {
      if (response.status === 401) notifyUnauthorized(path)
      const message = payload?.detail || payload?.message || `API-Fehler ${response.status}`
      throw new ApiError(String(message), response.status, payload)
    }
    return payload
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error.name === 'AbortError') throw new ApiError('Zeitüberschreitung bei der API-Anfrage')
    throw new ApiError(error.message || 'API nicht erreichbar')
  } finally {
    clearTimeout(timeout)
  }
}

export const api = {
  get: (path, options = {}) => apiRequest(path, { ...options, method: 'GET' }),
  post: (path, body, options = {}) => apiRequest(path, {
    ...options,
    method: 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
  }),
  put: (path, body, options = {}) => apiRequest(path, {
    ...options,
    method: 'PUT',
    body: JSON.stringify(body),
  }),
  delete: (path, options = {}) => apiRequest(path, { ...options, method: 'DELETE' }),
}

export async function fetchExport(date) {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 15000)
  try {
    const response = await fetch(apiUrl(`export.xlsx?date=${encodeURIComponent(date)}`), {
      headers: { Accept: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' },
      signal: controller.signal,
    })
    if (!response.ok) {
      if (response.status === 401) notifyUnauthorized('export.xlsx')
      throw new ApiError(`Export fehlgeschlagen (${response.status})`, response.status)
    }
    const blob = await response.blob()
    const disposition = response.headers.get('content-disposition') || ''
    const match = disposition.match(/filename\*?=(?:UTF-8'')?["']?([^;"']+)/i)
    return {
      blob,
      filename: match ? decodeURIComponent(match[1]) : `SolarSicht_${date}.xlsx`,
    }
  } finally {
    clearTimeout(timeout)
  }
}

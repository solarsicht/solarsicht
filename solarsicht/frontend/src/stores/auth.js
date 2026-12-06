import { reactive } from 'vue'
import { api, forceMock } from '@/lib/api'

const state = reactive({
  checked: false,
  loading: false,
  enabled: false,
  authenticated: false,
  setupRequired: false,
  addon: false,
  authDisabled: false,
  desktop: false,
  warning: null,
  error: null,
  tokens: [],
  tokensLoading: false,
})

let statusPromise = null

function applyStatus(payload = {}) {
  if (!payload || typeof payload !== 'object') return
  if ('enabled' in payload) state.enabled = Boolean(payload.enabled)
  if ('authenticated' in payload) state.authenticated = Boolean(payload.authenticated)
  if ('setup_required' in payload) state.setupRequired = Boolean(payload.setup_required)
  if ('addon' in payload) state.addon = Boolean(payload.addon)
  if ('auth_disabled' in payload) state.authDisabled = Boolean(payload.auth_disabled)
  if ('desktop' in payload) state.desktop = Boolean(payload.desktop)
  if ('warning' in payload) state.warning = payload.warning || null
}

async function loadStatus({ force = false } = {}) {
  if (forceMock()) {
    state.checked = true
    state.loading = false
    state.enabled = false
    state.authenticated = true
    state.setupRequired = false
    state.addon = false
    state.authDisabled = false
    state.error = null
    return state
  }
  if (state.checked && !force) return state
  if (statusPromise) return statusPromise

  statusPromise = (async () => {
    state.loading = true
    state.error = null
    try {
      applyStatus(await api.get('auth/status'))
    } catch (error) {
      // Ohne erreichbare API bleibt die App wie bisher im Demo-Modus nutzbar.
      // Der Site-Store entscheidet selbst über den Fallback.
      console.warn('SolarSicht: Login-Status nicht erreichbar.', error)
      state.enabled = false
      state.authenticated = true
      state.setupRequired = false
      state.addon = false
      state.authDisabled = false
      state.error = error?.message || null
    } finally {
      state.checked = true
      state.loading = false
      statusPromise = null
    }
    return state
  })()
  return statusPromise
}

async function login(password, remember = false) {
  state.loading = true
  state.error = null
  try {
    const payload = await api.post('auth/login', { password, remember: Boolean(remember) })
    applyStatus(payload)
    state.checked = true
    state.authenticated = true
    state.setupRequired = false
    return payload
  } catch (error) {
    state.error = error?.message || 'Anmeldung fehlgeschlagen.'
    throw error
  } finally {
    state.loading = false
  }
}

async function setup(password) {
  state.loading = true
  state.error = null
  try {
    const payload = await api.post('auth/setup', { password })
    applyStatus(payload)
    state.checked = true
    state.authenticated = true
    state.setupRequired = false
    return payload
  } catch (error) {
    state.error = error?.message || 'Passwort konnte nicht gespeichert werden.'
    throw error
  } finally {
    state.loading = false
  }
}

async function logout() {
  try {
    await api.post('auth/logout')
  } catch {
    // Ein lokales Logout soll auch bei einem Netzwerkfehler funktionieren.
  }
  state.authenticated = false
  state.tokens = []
  state.error = null
}

async function changePassword(oldPassword, newPassword) {
  const payload = await api.post('auth/change', { old: oldPassword, new: newPassword })
  applyStatus(payload)
  state.authenticated = true
  return payload
}

async function loadTokens() {
  if (!state.enabled) return state.tokens
  state.tokensLoading = true
  try {
    const payload = await api.get('auth/tokens')
    state.tokens = Array.isArray(payload?.tokens) ? payload.tokens : []
  } catch (error) {
    if (error?.status !== 401) state.error = error?.message || null
  } finally {
    state.tokensLoading = false
  }
  return state.tokens
}

async function createToken(name) {
  const payload = await api.post('auth/tokens', { name })
  if (payload?.id) {
    state.tokens = [{
      id: payload.id,
      name: payload.name,
      created_at: payload.created_at,
    }, ...state.tokens]
  }
  return payload
}

async function deleteToken(id) {
  await api.delete(`auth/tokens/${encodeURIComponent(id)}`)
  state.tokens = state.tokens.filter((token) => token.id !== id)
}

function markUnauthorized() {
  state.authenticated = false
  state.tokens = []
}

export function useAuthStore() {
  return {
    state,
    loadStatus,
    login,
    setup,
    logout,
    changePassword,
    loadTokens,
    createToken,
    deleteToken,
    markUnauthorized,
  }
}

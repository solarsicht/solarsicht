import { computed, reactive } from 'vue'
import { api, fetchExport, forceMock } from '@/lib/api'
import {
  addDays,
  dateFromTimestamp,
  deepClone,
  downloadBlob,
  formatDateNumeric,
  nf,
  timeFromTimestamp,
  todayKey,
} from '@/lib/utils'
import {
  dateTodayInForecast,
  flattenMppts,
  normalizeSite,
  selectedDayForecast,
} from '@/lib/site'
import { mockSnapshot } from '@/mock'
import { toast } from '@/lib/toast'
import { normalizeCompare } from '@/lib/compare'
import { normalizeShortterm } from '@/lib/shortterm'

export { normalizeShortterm } from '@/lib/shortterm'

const state = reactive({
  site: null,
  forecast: null,
  history: null,
  compare: null,
  loading: true,
  usingMock: false,
  forcedMock: false,
  historyFallback: false,
  compareFallback: false,
  loadError: null,
  selectedDate: null,
  forecastLoading: false,
  siteSaving: false,
  historyLoading: false,
  compareLoading: false,
  historyRange: { start: null, end: null, days: 30 },
})

let loadPromise = null

function delay(ms = 280) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function unwrap(raw) {
  if (raw && typeof raw === 'object' && raw.forecast && !raw.values) return raw.forecast
  return raw
}

function normalizeDailyFromValues(values) {
  const grouped = new Map()
  for (const value of values) {
    const date = dateFromTimestamp(value.timestamp)
    if (!date) continue
    if (!grouped.has(date)) grouped.set(date, [])
    grouped.get(date).push(value)
  }
  return [...grouped.entries()].map(([date, items]) => {
    const energy = items.reduce((sum, v) => sum + (Number(v.pv_power) || 0) * 0.25, 0) / 1000
    const clear = items.reduce((sum, v) => sum + (Number(v.pv_power_clearsky) || 0) * 0.25, 0) / 1000
    const actualValues = items.filter((v) => v.actual_power !== null && v.actual_power !== undefined)
    const actual = actualValues.length
      ? actualValues.reduce((sum, v) => sum + (Number(v.actual_power) || 0) * 0.25, 0) / 1000
      : null
    return {
      date,
      pv_energy_kwh: Math.round(energy * 10) / 10,
      pv_energy_kwh_clearsky: Math.round(clear * 10) / 10,
      pv_energy_kwh_min: null,
      pv_energy_kwh_max: null,
      temp_min: Math.min(...items.map((v) => Number(v.temp) || 0)),
      temp_max: Math.max(...items.map((v) => Number(v.temp) || 0)),
      weather_code: items[Math.floor(items.length / 2)]?.weather_code ?? 3,
      actual_kwh: actual === null ? null : Math.round(actual * 10) / 10,
    }
  })
}


export function normalizeForecast(raw) {
  const source = unwrap(raw) || {}
  const values = Array.isArray(source.values)
    ? [...source.values].sort((a, b) => String(a.timestamp).localeCompare(String(b.timestamp)))
    : []
  let daily = Array.isArray(source.daily) ? [...source.daily] : []
  if (!daily.length && values.length) daily = normalizeDailyFromValues(values)
  daily = daily
    .map((day) => ({
      ...day,
      date: day.date || dateFromTimestamp(day.timestamp),
      pv_energy_kwh: Number(day.pv_energy_kwh ?? 0),
      pv_energy_kwh_clearsky: Number(day.pv_energy_kwh_clearsky ?? 0),
      actual_kwh: day.actual_kwh === undefined || day.actual_kwh === null
        ? null
        : Number(day.actual_kwh),
      fog_likely: Boolean(day.fog_likely),
      fog_hours: Number(day.fog_hours || 0),
      fog_limited_hours: Number(day.fog_limited_hours || 0),
      fog_share_pct: Number(day.fog_share_pct || 0),
    }))
    .filter((day) => Boolean(day.date))
    .sort((a, b) => String(a.date).localeCompare(String(b.date)))
  const hints = Array.isArray(source.hints)
    ? source.hints.filter(Boolean).map((hint) => ({
        type: hint.type || 'info',
        mppt_id: hint.mppt_id || null,
        date: hint.date || null,
        since: hint.since || null,
        message: hint.message || 'Hinweis zur Anlage',
        detail: hint.detail || null,
        fog_share_pct: hint.fog_share_pct ?? null,
      }))
    : []
  const manualSnowHints = Array.isArray(source.manual_snow_hints)
    ? source.manual_snow_hints.filter(Boolean).map((hint) => ({
        type: 'snow_manual_reset',
        mppt_id: hint.mppt_id || null,
        inverter_id: hint.inverter_id || null,
        name: hint.name || hint.mppt_id || 'MPPT',
        since: hint.since || null,
        message: hint.message || 'Schnee scheint weg – Schnee-Einstellung zurücksetzen?',
      }))
    : []
  return {
    site_id: source.site_id || null,
    computed_at: source.computed_at || new Date().toISOString(),
    timezone: source.timezone || 'Europe/Vienna',
    daily,
    values,
    inverters: Array.isArray(source.inverters) ? source.inverters : [],
    strings: Array.isArray(source.strings) ? source.strings : [],
    inverter_daily: Array.isArray(source.inverter_daily) ? source.inverter_daily : [],
    mppt_daily: Array.isArray(source.mppt_daily) ? source.mppt_daily : [],
    hints,
    manual_snow_hints: manualSnowHints,
    snow_status: Array.isArray(source.snow_status) ? source.snow_status : [],
    fog_detection: source.fog_detection && typeof source.fog_detection === 'object'
      ? source.fog_detection
      : null,
    nowcast: source.nowcast && typeof source.nowcast === 'object'
      ? source.nowcast
      : null,
    shortterm: normalizeShortterm(source.shortterm),
    weather_model: source.weather_model && typeof source.weather_model === 'object'
      ? source.weather_model
      : null,
  }
}

function normalizeHistory(raw) {
  const source = raw?.history || raw || {}
  const dailyRaw = source.daily || source.days || source.items || []
  const daily = (Array.isArray(dailyRaw) ? dailyRaw : []).map((day) => {
    const inverters = day.inverters || day.by_inverter || day.per_inverter || []
    return {
      date: day.date || dateFromTimestamp(day.timestamp),
      forecast_kwh: Number(
        day.forecast_kwh ??
        day.pv_energy_kwh_forecast ??
        day.pv_energy_kwh ??
        day.prognose_kwh ??
        0,
      ),
      actual_kwh: day.actual_kwh === null || day.actual_kwh === undefined
        ? null
        : Number(day.actual_kwh ?? day.pv_energy_kwh_actual),
      inverters: Array.isArray(inverters) ? inverters.map((inv) => ({
        inverter_id: inv.inverter_id || inv.id,
        name: inv.name || inv.inverter_name || inv.inverter_id || inv.id,
        forecast_kwh: Number(inv.forecast_kwh ?? inv.pv_energy_kwh_forecast ?? inv.pv_energy_kwh ?? 0),
        actual_kwh: inv.actual_kwh === null || inv.actual_kwh === undefined ? null : Number(inv.actual_kwh),
      })) : [],
    }
  }).filter((d) => Boolean(d.date)).sort((a, b) => String(a.date).localeCompare(String(b.date)))

  const rawInverters = source.inverters || source.by_inverter || []
  let inverters = []
  if (Array.isArray(rawInverters) && rawInverters.length) {
    inverters = rawInverters.map((inv) => ({
      inverter_id: inv.inverter_id || inv.id,
      name: inv.name || inv.inverter_name || inv.inverter_id,
      daily: (inv.daily || inv.values || []).map((d) => ({
        date: d.date || dateFromTimestamp(d.timestamp),
        forecast_kwh: Number(d.forecast_kwh ?? d.pv_energy_kwh_forecast ?? d.pv_energy_kwh ?? 0),
        actual_kwh: d.actual_kwh === null || d.actual_kwh === undefined ? null : Number(d.actual_kwh),
      })).filter((d) => Boolean(d.date)),
    }))
  } else if (daily.some((d) => d.inverters.length)) {
    const byInv = new Map()
    for (const day of daily) {
      for (const inv of day.inverters) {
        if (!byInv.has(inv.inverter_id)) {
          byInv.set(inv.inverter_id, {
            inverter_id: inv.inverter_id,
            name: inv.name || inv.inverter_id,
            daily: [],
          })
        }
        byInv.get(inv.inverter_id).daily.push({
          date: day.date,
          forecast_kwh: inv.forecast_kwh,
          actual_kwh: inv.actual_kwh,
        })
      }
    }
    inverters = [...byInv.values()]
  }
  return {
    site_id: source.site_id || null,
    timezone: source.timezone || 'Europe/Vienna',
    start: source.start || daily[0]?.date || null,
    end: source.end || daily[daily.length - 1]?.date || null,
    daily,
    inverters,
  }
}

function setSelectedDateForForecast(forecast) {
  if (!forecast?.daily?.length) {
    state.selectedDate = todayKey()
    return
  }
  const target = dateTodayInForecast(forecast)
  state.selectedDate = forecast.daily.some((d) => d.date === target)
    ? target
    : forecast.daily[0]?.date || todayKey()
}

async function initMock(reason = '') {
  const snapshot = await mockSnapshot()
  state.site = normalizeSite(snapshot.site)
  state.forecast = normalizeForecast(snapshot.forecast)
  state.usingMock = true
  state.forcedMock = forceMock()
  state.loadError = reason || null
  setSelectedDateForForecast(state.forecast)
}

async function load() {
  if (state.site) return
  if (loadPromise) return loadPromise
  loadPromise = (async () => {
    state.loading = true
    state.loadError = null
    if (forceMock()) {
      await initMock('Demo-Modus per URL erzwungen.')
      state.loading = false
      return
    }
    try {
      // Beim allerersten Start rechnet das Backend die Prognose erst
      // (Wetterabruf + Simulation, 15–60 s). Nicht nach 6 s auf Demo-Daten
      // ausweichen, sondern bis zu 2 Minuten warten.
      const [siteRaw, forecastRaw] = await Promise.all([
        api.get('site', { timeout: 30000 }),
        api.get('forecast', { timeout: 120000 }),
      ])
      state.site = normalizeSite(siteRaw)
      state.forecast = normalizeForecast(forecastRaw)
      state.usingMock = false
      setSelectedDateForForecast(state.forecast)
    } catch (error) {
      if (error?.status === 401) {
        // Standalone-Login: nicht auf Demo-Daten zurückfallen, der globale
        // 401-Handler leitet zur Anmeldung weiter.
        state.loadError = error.message || 'Nicht angemeldet.'
        return
      }
      console.warn('SolarSicht: API nicht erreichbar, Demo-Daten werden verwendet.', error)
      await initMock(error?.message || 'API nicht erreichbar.')
      toast.info('Demo-Daten aktiv – die API ist momentan nicht erreichbar.')
    } finally {
      state.loading = false
      loadPromise = null
    }
  })()
  return loadPromise
}

function selectDate(date) {
  state.selectedDate = date
}

function resetSelectionIfNeeded() {
  if (!state.forecast?.daily?.some((d) => d.date === state.selectedDate)) {
    setSelectedDateForForecast(state.forecast)
  }
}

async function refreshForecast() {
  if (state.forecastLoading) return false
  state.forecastLoading = true
  try {
    if (state.usingMock) {
      await delay(650)
      state.forecast = {
        ...state.forecast,
        computed_at: new Date().toISOString(),
      }
      toast.success('Prognose wurde aktualisiert (Demo-Daten).')
    } else {
      await api.post('forecast/refresh')
      const forecastRaw = await api.get('forecast')
      state.forecast = normalizeForecast(forecastRaw)
      resetSelectionIfNeeded()
      toast.success('Prognose wurde neu berechnet.')
    }
    return true
  } catch (error) {
    toast.error(error.message || 'Prognose konnte nicht aktualisiert werden.')
    return false
  } finally {
    state.forecastLoading = false
  }
}

async function loadShortterm() {
  if (state.usingMock || !state.forecast) return null
  try {
    const raw = await api.get('shortterm')
    const shortterm = normalizeShortterm(raw)
    state.forecast = { ...state.forecast, shortterm }
    return shortterm
  } catch (error) {
    // Die kurzfristige Kachel ist eine Zusatzinformation; ein Fehler darf die
    // große Prognose nicht stören.
    console.warn('SolarSicht: Kurzfrist-Prognose nicht erreichbar.', error)
    return null
  }
}

async function saveSite(nextSite, { quiet = false } = {}) {
  const normalized = normalizeSite(deepClone(nextSite))
  state.siteSaving = true
  try {
    if (state.usingMock) {
      await delay(320)
      normalized.updated_at = new Date().toISOString()
      state.site = normalized
    } else {
      const response = await putSiteChecked(normalized)
      const saved = response && (response.id || response.inverters) ? response : normalized
      // Keep the server's updated_at: it is the version stamp for the next save.
      state.site = normalizeSite({ ...saved, updated_at: saved.updated_at || new Date().toISOString() })
    }
    if (!quiet) toast.success('Konfiguration gespeichert.')
    return state.site
  } finally {
    state.siteSaving = false
  }
}

// PUT site with conflict handling (fix 19.12.2026): the server answers 409
// when the site was changed elsewhere since it was loaded.  Instead of
// silently overwriting the newer version, reload it and tell the user.
async function putSiteChecked(normalized) {
  try {
    const version = state.site?.updated_at
    return await api.put('site', normalized, version
      ? { headers: { 'X-SolarSicht-Site-Version': version } }
      : {})
  } catch (error) {
    if (error?.status === 409) {
      try {
        const fresh = await api.get('site', { timeout: 30000 })
        if (fresh && (fresh.id || fresh.inverters)) state.site = normalizeSite(fresh)
      } catch (reloadError) {
        console.warn('SolarSicht: Anlage konnte nach Konflikt nicht neu geladen werden.', reloadError)
      }
      toast.error(error.message || 'Die Anlage wurde inzwischen geändert und neu geladen.')
    }
    throw error
  }
}

async function saveSnowSettings(nextSite, changes = []) {
  const normalized = normalizeSite(deepClone(nextSite))
  state.siteSaving = true
  try {
    if (state.usingMock) {
      await delay(300)
      normalized.updated_at = new Date().toISOString()
      state.site = normalized
      const activeByMppt = new Map()
      for (const inverter of normalized.inverters) {
        for (const mppt of inverter.mppts) activeByMppt.set(mppt.id, mppt.snow)
      }
      if (state.forecast?.strings?.length) {
        const now = Date.now()
        state.forecast = {
          ...state.forecast,
          strings: state.forecast.strings.map((entry) => {
            if (new Date(entry.timestamp).getTime() < now - 86_400_000) return entry
            const snow = activeByMppt.get(entry.mppt_id)
            if (!snow?.manual?.active) return entry
            return { ...entry, snow_coverage: snow.manual.coverage_pct }
          }),
        }
      }
    } else {
      for (const change of changes) {
        await api.post(`mppt/${encodeURIComponent(change.id)}/snow`, change.manual)
      }
      if (changes.length) {
        // The snow endpoint saves the site itself; take over its new version
        // stamp so the following PUT is not mistaken for a conflict.
        const fresh = await api.get('site', { timeout: 30000 })
        if (fresh?.updated_at) normalized.updated_at = fresh.updated_at
      }
      const response = await putSiteChecked(normalized)
      const saved = response && (response.id || response.inverters) ? response : normalized
      state.site = normalizeSite({ ...saved, updated_at: saved.updated_at || new Date().toISOString() })
    }
    toast.success('Schnee-Einstellungen gespeichert.')
    return state.site
  } finally {
    state.siteSaving = false
  }
}

async function filterMockHistory(start, end) {
  const snapshot = await mockSnapshot()
  const history = snapshot.history
  const inRange = (date) => (!start || date >= start) && (!end || date <= end)
  history.daily = history.daily.filter((d) => inRange(d.date))
  history.inverters = history.inverters.map((inv) => ({
    ...inv,
    daily: inv.daily.filter((d) => inRange(d.date)),
  }))
  const dates = history.daily.map((d) => d.date)
  history.start = dates[0] || start
  history.end = dates[dates.length - 1] || end
  return normalizeHistory(history)
}

async function loadHistory({ days = 30, start = null, end = null } = {}) {
  const endDate = end || todayKey()
  const startDate = start || addDays(endDate, -(days - 1))
  state.historyLoading = true
  state.historyRange = { start: startDate, end: endDate, days }
  try {
    if (state.usingMock) {
      await delay(380)
      state.history = await filterMockHistory(startDate, endDate)
      state.historyFallback = false
    } else {
      try {
        const raw = await api.get(`history?start=${startDate}&end=${endDate}`)
        state.history = normalizeHistory(raw)
        state.historyFallback = false
      } catch (error) {
        if (error?.status === 401) {
          state.historyFallback = false
          return state.history
        }
        console.warn('SolarSicht: Historie nicht erreichbar, Demo-Daten werden verwendet.', error)
        state.history = await filterMockHistory(startDate, endDate)
        state.historyFallback = true
        toast.info('Historie: Demo-Daten werden angezeigt.')
      }
    }
    return state.history
  } finally {
    state.historyLoading = false
  }
}

async function loadCompare(days = 30) {
  state.compareLoading = true
  try {
    if (state.usingMock) {
      await delay(360)
      const snapshot = await mockSnapshot()
      const cutoff = addDays(todayKey(), -(days - 1))
      state.compare = normalizeCompare({
        ...snapshot.compare,
        daily: snapshot.compare.daily.filter((d) => d.date >= cutoff),
      })
      state.compareFallback = false
    } else {
      try {
        const raw = await api.get(`compare?days=${days}`)
        state.compare = normalizeCompare(raw)
        state.compareFallback = false
      } catch (error) {
        if (error?.status === 401) {
          state.compareFallback = false
          return state.compare
        }
        console.warn('SolarSicht: Vergleich nicht erreichbar, Demo-Daten werden verwendet.', error)
        const snapshot = await mockSnapshot()
        const cutoff = addDays(todayKey(), -(days - 1))
        state.compare = normalizeCompare({
          ...snapshot.compare,
          daily: snapshot.compare.daily.filter((d) => d.date >= cutoff),
        })
        state.compareFallback = true
        toast.info('Vergleich: Demo-Daten werden angezeigt.')
      }
    }
    return state.compare
  } finally {
    state.compareLoading = false
  }
}

function demoCsv(date) {
  const { values } = selectedDayForecast(state.forecast, date)
  const rows = [
    ['Datum', 'Zeit', 'PV-Leistung (kW)', 'Klarhimmel (kW)', 'Temperatur (°C)', 'Luftfeuchte (%)', 'Niederschlag (mm)', 'Wind (m/s)', 'Schneewasseräquivalent (mm)'],
  ]
  for (const value of values) {
    rows.push([
      formatDateNumeric(date),
      timeFromTimestamp(value.timestamp),
      nf((Number(value.pv_power) || 0) / 1000, 3),
      nf((Number(value.pv_power_clearsky) || 0) / 1000, 3),
      nf(value.temp, 1),
      nf(value.relative_humidity, 0),
      nf(value.precipitation_mm, 2),
      nf(value.wind_speed, 1),
      nf(value.snow_water_equivalent, 1),
    ])
  }
  return `\uFEFF${rows.map((row) => row.join(';')).join('\r\n')}`
}

async function downloadDay(date) {
  if (state.usingMock) {
    await delay(300)
    const blob = new Blob([demoCsv(date)], { type: 'text/csv;charset=utf-8' })
    downloadBlob(blob, `SolarSicht_${date}.csv`)
    toast.info('Demo-Export als CSV gespeichert.')
    return { filename: `SolarSicht_${date}.csv`, mock: true }
  }
  const result = await fetchExport(date)
  downloadBlob(result.blob, result.filename || `SolarSicht_${date}.xlsx`)
  toast.success('Excel-Export gestartet.')
  return result
}

const selectedDay = computed(() => selectedDayForecast(state.forecast, state.selectedDate))
const mppts = computed(() => flattenMppts(state.site))
const inverters = computed(() => state.site?.inverters || [])
const totalKwp = computed(() => mppts.value.reduce((sum, m) => sum + Number(m.power_kwp || 0), 0))
const displayDate = computed(() => selectedDay.value.daily?.date || state.selectedDate)
const usingFallbackData = computed(() => state.usingMock || state.historyFallback || state.compareFallback)
const siteUpdatedLabel = computed(() => {
  if (!state.site?.updated_at) return ''
  try {
    return new Intl.DateTimeFormat('de-DE', {
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(new Date(state.site.updated_at))
  } catch {
    return ''
  }
})

function reset() {
  loadPromise = null
  state.site = null
  state.forecast = null
  state.history = null
  state.compare = null
  state.loading = true
  state.usingMock = false
  state.forcedMock = false
  state.historyFallback = false
  state.compareFallback = false
  state.loadError = null
  state.selectedDate = null
  state.forecastLoading = false
  state.siteSaving = false
  state.historyLoading = false
  state.compareLoading = false
  state.historyRange = { start: null, end: null, days: 30 }
}

export function useSiteStore() {
  return {
    state,
    load,
    reset,
    selectDate,
    refreshForecast,
    loadShortterm,
    saveSite,
    saveSnowSettings,
    loadHistory,
    loadCompare,
    downloadDay,
    selectedDay,
    mppts,
    inverters,
    totalKwp,
    displayDate,
    usingFallbackData,
    siteUpdatedLabel,
  }
}

export const MODULE_TECHS = [
  { value: 'mono_si', label: 'Mono-Si', coeff: -0.4 },
  { value: 'multi_si', label: 'Multi-Si', coeff: -0.42 },
  { value: 'perc', label: 'PERC', coeff: -0.35 },
  { value: 'topcon', label: 'TOPCon', coeff: -0.3 },
  { value: 'cdte', label: 'CdTe', coeff: -0.25 },
]

export const MOUNTING_OPTIONS = [
  { value: 'open', label: 'Offen (Hinterlüftung)' },
  { value: 'mix', label: 'Mix' },
  { value: 'insulated', label: 'Isoliert (dicht)' },
]

export const TRACKING_OPTIONS = [
  { value: 'fixed', label: 'Fix' },
  { value: 'single_axis', label: 'Einachsig' },
  { value: 'dual_axis', label: 'Zweiachsig' },
]

export const DIFFUSE_MODELS = [
  { value: 'perez', label: 'Perez' },
  { value: 'hay_davies', label: 'Hay-Davies' },
]

// Only identifiers accepted by Open-Meteo (verified 2026-11-28).  The old
// "ecmwf" value was invalid and is migrated to ecmwf_ifs025.
export const WEATHER_MODELS = [
  {
    value: 'best_match',
    label: 'Best Match (automatisch)',
    resolution: 'je nach Region 1–11 km',
    horizon: '16 Tage',
    description: 'Open-Meteo wählt automatisch das passende Modell – die robusteste Wahl für den Alltag.',
  },
  {
    value: 'icon_d2',
    label: 'DWD ICON-D2',
    resolution: '2,2 km, Deutschland/Alpenraum',
    horizon: '2 Tage',
    description: 'Sehr fein für die nächsten zwei Tage. Danach füllt SolarSicht nahtlos mit ICON-Seamless auf.',
  },
  {
    value: 'icon_eu',
    label: 'DWD ICON-EU',
    resolution: '7 km, Europa',
    horizon: '5 Tage',
    description: 'Guter Kompromiss für Mitteleuropa mit fünf Tagen Vorschau.',
  },
  {
    value: 'icon_seamless',
    label: 'DWD ICON-Seamless',
    resolution: '2–11 km, nahtlos kombiniert',
    horizon: '7 Tage',
    description: 'Kombiniert ICON-D2, ICON-EU und ICON-Global ohne Sprung an den Modellgrenzen.',
  },
  {
    value: 'ecmwf_ifs025',
    label: 'ECMWF IFS 0,25°',
    resolution: '25 km, global',
    horizon: '15 Tage',
    description: 'Europäisches Globalmodell: längere Vorschau, gröbere Auflösung als ICON-Regionalmodelle.',
  },
  {
    value: 'geosphere_claef_austria',
    label: 'GeoSphere C-LAEF Österreich',
    resolution: '1 km, Österreich/Alpenraum',
    horizon: 'ca. 2,5 Tage',
    description: 'Das feinste Modell für Österreich. Danach wird mit ICON-Seamless aufgefüllt.',
  },
]

export const WEATHER_MODEL_VALUES = WEATHER_MODELS.map((model) => model.value)

export function normalizeWeatherModel(value) {
  const text = String(value || '').trim()
  if (text === 'ecmwf' || text === 'ecmwf_ifs') return 'ecmwf_ifs025'
  if (text === 'geosphere_arome_austria' || text === 'geosphere_seamless') {
    return 'geosphere_claef_austria'
  }
  return WEATHER_MODEL_VALUES.includes(text) ? text : 'best_match'
}

export const MONTHS_SHORT = ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']
export const MONTHS_LONG = [
  'Januar', 'Februar', 'März', 'April', 'Mai', 'Juni',
  'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember',
]
export const WEEKDAYS_SHORT = ['So', 'Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa']
export const WEEKDAYS_LONG = ['Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag']
export const COMPASS = [
  { label: 'N', value: 0 },
  { label: 'O', value: 90 },
  { label: 'S', value: 180 },
  { label: 'W', value: 270 },
]

export const SNOW_UNTIL_OPTIONS = [
  { value: 'manual', label: 'bis ich abschalte' },
  { value: 'tomorrow', label: 'bis morgen' },
  { value: 'thaw', label: 'bis das Modell Tauwetter meldet' },
]

export const GRID_BRUSHES = [0, 25, 50, 75, 100]

export const numberFmt = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 })
export const number2Fmt = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 2 })
export const integerFmt = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 0 })

export function clamp(value, min, max) {
  return Math.min(max, Math.max(min, Number(value) || 0))
}

export function nf(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '–'
  return new Intl.NumberFormat('de-DE', {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  }).format(Number(value))
}

export function pct(value, digits = 0) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '–'
  return `${nf(value, digits)} %`
}

export function pad2(n) {
  return String(n).padStart(2, '0')
}

export function todayKey() {
  const now = new Date()
  return `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`
}

export function dateKey(date) {
  const d = new Date(date)
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
}

export function addDays(dateLike, days) {
  const base = typeof dateLike === 'string'
    ? new Date(`${dateLike}T12:00:00`)
    : new Date(dateLike)
  base.setDate(base.getDate() + days)
  return dateKey(base)
}

export function parseDate(dateStr) {
  if (!dateStr) return null
  const [y, m, d] = String(dateStr).slice(0, 10).split('-').map(Number)
  if (!y || !m || !d) return null
  return new Date(y, m - 1, d)
}

export function dateFromTimestamp(ts) {
  return ts ? String(ts).slice(0, 10) : ''
}

export function timeFromTimestamp(ts, fallback = '') {
  if (!ts) return fallback
  const raw = String(ts)
  const t = raw.includes('T') ? raw.split('T')[1] : raw
  return t.slice(0, 5)
}

export function hourFromTimestamp(ts) {
  return Number(timeFromTimestamp(ts).slice(0, 2))
}

export function formatWeekday(dateStr, long = false) {
  const d = parseDate(dateStr)
  if (!d) return ''
  return (long ? WEEKDAYS_LONG : WEEKDAYS_SHORT)[d.getDay()]
}

export function formatDateShort(dateStr, withYear = false) {
  const d = parseDate(dateStr)
  if (!d) return ''
  return `${d.getDate()}. ${MONTHS_SHORT[d.getMonth()]}${withYear ? ` ${d.getFullYear()}` : ''}`
}

export function formatDateNumeric(dateStr) {
  const d = parseDate(dateStr)
  if (!d) return ''
  return `${pad2(d.getDate())}.${pad2(d.getMonth() + 1)}.${d.getFullYear()}`
}

export function formatDateLong(dateStr) {
  const d = parseDate(dateStr)
  if (!d) return ''
  return `${WEEKDAYS_LONG[d.getDay()]}, ${d.getDate()}. ${MONTHS_LONG[d.getMonth()]} ${d.getFullYear()}`
}

export function relativeDayLabel(dateStr) {
  const today = todayKey()
  if (dateStr === today) return 'Heute'
  if (dateStr === addDays(today, 1)) return 'Morgen'
  if (dateStr === addDays(today, -1)) return 'Gestern'
  return formatWeekday(dateStr, true)
}

export function daysBetween(a, b) {
  const da = parseDate(a)
  const db = parseDate(b)
  if (!da || !db) return 0
  return Math.round((db - da) / 86_400_000)
}

export function deviation(actual, forecast) {
  if (!forecast || actual === null || actual === undefined) return null
  return ((actual - forecast) / forecast) * 100
}

export function sum(values) {
  return values.reduce((acc, v) => acc + (Number(v) || 0), 0)
}

export function deepClone(value) {
  // JSON clone on purpose: structuredClone throws a DataCloneError on Vue
  // reactive proxies (nested site/mppt objects), all app data is JSON-safe.
  if (value === undefined) return undefined
  return JSON.parse(JSON.stringify(value))
}

export function uid(prefix = 'id') {
  return `${prefix}_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
}

export function moduleTech(value) {
  return MODULE_TECHS.find((m) => m.value === value) || MODULE_TECHS[0]
}

export function optionLabel(options, value) {
  return options.find((o) => o.value === value)?.label || value || '–'
}

export function azCompass(azimuth) {
  const az = ((Number(azimuth) || 0) % 360 + 360) % 360
  if (az >= 315 || az < 45) return 'N'
  if (az < 135) return 'O'
  if (az < 225) return 'S'
  return 'W'
}

export function emptyMonthly() {
  return Array(12).fill(0)
}

export function emptyGrid() {
  return Array.from({ length: 12 }, () => Array(24).fill(0))
}

export function normalizeMonthly(values) {
  return Array.from({ length: 12 }, (_, i) => clamp(values?.[i] ?? 0, 0, 100))
}

export function normalizeGrid(grid) {
  return Array.from({ length: 12 }, (_, month) =>
    Array.from({ length: 24 }, (_, hour) => clamp(grid?.[month]?.[hour] ?? 0, 0, 100)),
  )
}

export function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}

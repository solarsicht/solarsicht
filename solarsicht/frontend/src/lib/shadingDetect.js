/**
 * Framework-freie Helfer für die Oberfläche „Aus Messdaten erkannt“.
 *
 * Die Himmelskarte ist eine einfache SVG-Projektion:
 *   x = Azimut 60°…300° (0° = Nord, 90° = Ost, 180° = Süd)
 *   y = Höhe 0°…70°
 * Alle Funktionen hier sind rein und werden von den Node-Tests und der
 * Vue-Komponente gemeinsam verwendet.
 */

import {
  clampNumber,
  roundTo,
  sectorSegments,
  wrapAzimuth,
} from './obstacleGeometry.js'

export const SHADING_CHART = Object.freeze({
  width: 640,
  height: 320,
  left: 46,
  right: 16,
  top: 14,
  bottom: 34,
  azMin: 60,
  azMax: 300,
  elMin: 0,
  elMax: 70,
})

export const SHADING_THRESHOLDS = Object.freeze({
  free: 0.75,
  partial: 0.25,
})

export const SUMMER_DECLINATION = 23.44
export const WINTER_DECLINATION = -23.44

const DEG = Math.PI / 180
const RAD = 180 / Math.PI
const MONTHS_SHORT = ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']
const numberFmt = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 })

function plotSize(chart = SHADING_CHART) {
  return {
    width: Math.max(1, chart.width - chart.left - chart.right),
    height: Math.max(1, chart.height - chart.top - chart.bottom),
  }
}

/** Azimut (Grad) → SVG-x innerhalb des Kartenbereichs. */
export function azimuthToSvgX(azimuth, chart = SHADING_CHART) {
  const az = clampNumber(azimuth, chart.azMin, chart.azMax)
  const span = Math.max(1, chart.azMax - chart.azMin)
  return chart.left + ((az - chart.azMin) / span) * plotSize(chart).width
}

/** Höhe (Grad) → SVG-y; 0° liegt unten, 70° oben. */
export function elevationToSvgY(elevation, chart = SHADING_CHART) {
  const el = clampNumber(elevation, chart.elMin, chart.elMax)
  const span = Math.max(1, chart.elMax - chart.elMin)
  return chart.top + (1 - (el - chart.elMin) / span) * plotSize(chart).height
}

/** Azimut/Höhe → SVG-Punkt. */
export function solarToSvgPoint(azimuth, elevation, chart = SHADING_CHART) {
  return {
    x: azimuthToSvgX(azimuth, chart),
    y: elevationToSvgY(elevation, chart),
  }
}

/** Rechteck einer Messzelle (Zellgröße 2,5° × 1°, az/el sind die Zellmitte). */
export function cellRect(cell, chart = SHADING_CHART) {
  const az = Number(cell?.az) || 0
  const el = Number(cell?.el) || 0
  const x1 = azimuthToSvgX(az - 1.25, chart)
  const x2 = azimuthToSvgX(az + 1.25, chart)
  const y1 = elevationToSvgY(el + 0.5, chart)
  const y2 = elevationToSvgY(el - 0.5, chart)
  return {
    x: x1,
    y: y1,
    width: Math.max(0, x2 - x1),
    height: Math.max(0, y2 - y1),
  }
}

/**
 * Farbe und Deckkraft einer Messzelle.
 * frei = grün/transparent, Teilschatten = gelb, verdeckt = dunkelgrau.
 * Zellen mit weniger als 2 Tagen werden blasser dargestellt.
 */
export function cellColor(t, n = 2) {
  const value = clampNumber(t, 0, 1)
  let category = 'verdeckt'
  let fill = '#475569'
  let opacity = 0.55 + (SHADING_THRESHOLDS.partial - value) * 0.7
  if (value >= SHADING_THRESHOLDS.free) {
    category = 'frei'
    fill = '#22c55e'
    opacity = 0.18 + (1 - value) * 0.35
  } else if (value >= SHADING_THRESHOLDS.partial) {
    category = 'teilschatten'
    fill = '#f59e0b'
    opacity = 0.35 + (SHADING_THRESHOLDS.free - value) * 0.5
  }
  const days = Number(n)
  if (!Number.isFinite(days) || days < 2) opacity *= 0.45
  return {
    category,
    fill,
    opacity: Math.round(clampNumber(opacity, 0, 1) * 1000) / 1000,
  }
}

/**
 * Sonnenbahn für einen Breitengrad und eine Deklination.
 * Einfache Formel über den Stundenwinkel; liefert nur Punkte über dem Horizont.
 * Rückgabe: [{ azimuth, elevation }, ...] von Sonnenaufgang bis -untergang.
 */
export function sunPathForLatitude(latitude, declinationDeg, { stepDeg = 2 } = {}) {
  const latDeg = clampNumber(latitude, -89.9, 89.9)
  const lat = latDeg * DEG
  const decl = Number(declinationDeg) * DEG
  const step = Math.max(0.5, Number(stepDeg) || 2)
  const points = []
  for (let hourAngle = -180; hourAngle <= 180.001; hourAngle += step) {
    const h = hourAngle * DEG
    const sinEl = Math.sin(lat) * Math.sin(decl)
      + Math.cos(lat) * Math.cos(decl) * Math.cos(h)
    const elevation = Math.asin(clampNumber(sinEl, -1, 1)) * RAD
    if (elevation <= 0) continue
    const azRaw = Math.atan2(
      Math.sin(h),
      Math.cos(h) * Math.sin(lat) - Math.tan(decl) * Math.cos(lat),
    ) * RAD + 180
    points.push({
      azimuth: roundTo(wrapAzimuth(azRaw), 2),
      elevation: roundTo(elevation, 2),
    })
  }
  return points
}

/** Sonnenbahn am 21. Juni (Sommersonnenwende). */
export function summerSunPathForLatitude(latitude, options = {}) {
  return sunPathForLatitude(latitude, SUMMER_DECLINATION, options)
}

/** Sonnenbahn am 21. Dezember (Wintersonnenwende). */
export function winterSunPathForLatitude(latitude, options = {}) {
  return sunPathForLatitude(latitude, WINTER_DECLINATION, options)
}

/** Sonnenbahn als SVG-Polyline; außerhalb des Kartenbereichs wird geclippt. */
export function sunPathSvgPolyline(points, chart = SHADING_CHART) {
  if (!Array.isArray(points)) return ''
  const size = plotSize(chart)
  const azSpan = Math.max(1, chart.azMax - chart.azMin)
  const elSpan = Math.max(1, chart.elMax - chart.elMin)
  return points
    .filter((point) => Number.isFinite(Number(point?.azimuth)) && Number.isFinite(Number(point?.elevation)))
    .map((point) => {
      const az = Number(point.azimuth)
      const el = clampNumber(point.elevation, chart.elMin, chart.elMax)
      const x = chart.left + ((az - chart.azMin) / azSpan) * size.width
      const y = chart.top + (1 - (el - chart.elMin) / elSpan) * size.height
      return `${roundTo(x, 2)},${roundTo(y, 2)}`
    })
    .join(' ')
}

/**
 * Sichtbare Abschnitte von Hindernissen als horizontale Linien in der Karte.
 * Über den Nordüberlauf laufende Sektoren werden korrekt zerlegt und auf
 * 60°…300° beschnitten.
 */
export function obstacleLineSegments(obstacles, chart = SHADING_CHART) {
  const segments = []
  for (const obstacle of Array.isArray(obstacles) ? obstacles : []) {
    if (!obstacle) continue
    const height = clampNumber(obstacle.height, 0, chart.elMax)
    for (const [from, to] of sectorSegments(obstacle.az_from, obstacle.az_to)) {
      const azFrom = Math.max(from, chart.azMin)
      const azTo = Math.min(to, chart.azMax)
      if (azTo - azFrom <= 0.001) continue
      const x1 = azimuthToSvgX(azFrom, chart)
      const x2 = azimuthToSvgX(azTo, chart)
      const y = elevationToSvgY(height, chart)
      segments.push({
        az_from: azFrom,
        az_to: azTo,
        height,
        x1,
        x2,
        y,
        source: obstacle.source || null,
      })
    }
  }
  return segments
}

/** „Richtung 208°–300°, bis 12,5° hoch“ */
export function formatObstacleLabel(obstacle) {
  const from = numberFmt.format(Number(obstacle?.az_from) || 0)
  const to = numberFmt.format(Number(obstacle?.az_to) || 0)
  const height = numberFmt.format(Number(obstacle?.height) || 0)
  return `Richtung ${from}°–${to}°, bis ${height}° hoch`
}

/** „An X klaren Tagen ausgewertet“ */
export function clearDaysSummary(clearDays) {
  const count = Array.isArray(clearDays)
    ? clearDays.length
    : Number.isFinite(Number(clearDays)) ? Math.max(0, Math.round(Number(clearDays))) : 0
  return `An ${count} ${count === 1 ? 'klaren Tag' : 'klaren Tagen'} ausgewertet`
}

/**
 * Raster für die kompakte Tabelle: nur Monate/Stunden mit Werten.
 * API-Format: { "12": { "11": 20, "12": 50 }, "1": { "12": 40 } }
 */
export function detectGridTable(grid) {
  const source = grid && typeof grid === 'object' ? grid : {}
  const rows = []
  const hoursSet = new Set()
  for (let month = 1; month <= 12; month += 1) {
    const row = source[String(month)] ?? source[month]
    if (!row || typeof row !== 'object') continue
    const values = {}
    for (const [hourKey, rawValue] of Object.entries(row)) {
      const hour = Number(hourKey)
      const value = Number(rawValue)
      if (!Number.isInteger(hour) || hour < 0 || hour > 23) continue
      if (!Number.isFinite(value) || value <= 0) continue
      values[hour] = value
      hoursSet.add(hour)
    }
    if (Object.keys(values).length) {
      rows.push({
        month,
        label: MONTHS_SHORT[month - 1],
        values,
      })
    }
  }
  return {
    hours: [...hoursSet].sort((a, b) => a - b),
    rows,
  }
}

/** Anzeige-Informationen zu den drei API-Statuswerten. */
export function detectStatusInfo(status) {
  if (status === 'ok') {
    return {
      key: 'ok',
      tone: 'ok',
      title: 'Ausgewertet',
      message: '',
      hint: '',
    }
  }
  if (status === 'zu_wenig_daten') {
    return {
      key: 'zu_wenig_daten',
      tone: 'info',
      title: 'Sammelt noch',
      message: 'Noch zu wenige klare Tage – SolarSicht sammelt weiter.',
      hint: 'Sobald genügend klare Tage vorliegen, erscheint hier ein Vorschlag.',
    }
  }
  if (status === 'keine_quelle') {
    return {
      key: 'keine_quelle',
      tone: 'warn',
      title: 'Keine Messquelle',
      message: 'Für diesen MPPT ist keine Leistungsmessung hinterlegt',
      hint: 'Hinterlege den HA-Leistungssensor des MPPT unter „Wechselrichter & MPPT“ im Feld „HA-Entität Leistung (MPPT)“.',
    }
  }
  return {
    key: 'unbekannt',
    tone: 'info',
    title: 'Noch keine Auswertung',
    message: 'Für diesen MPPT liegt noch kein Vorschlag vor.',
    hint: 'Starte die Auswertung mit „Jetzt auswerten“.',
  }
}

export function normalizeDetectEntry(raw) {
  const source = raw && typeof raw === 'object' ? raw : {}
  return {
    mppt_id: source.mppt_id || '',
    name: source.name || '',
    entity: source.entity || null,
    clear_days: Array.isArray(source.clear_days) ? source.clear_days : [],
    status: ['ok', 'zu_wenig_daten', 'keine_quelle'].includes(source.status)
      ? source.status
      : 'zu_wenig_daten',
    cells: Array.isArray(source.cells)
      ? source.cells.filter(Boolean).map((cell) => ({
          az: Number(cell.az) || 0,
          el: Number(cell.el) || 0,
          t: clampNumber(cell.t, 0, 1),
          n: Math.max(0, Number(cell.n) || 0),
        }))
      : [],
    obstacles: Array.isArray(source.obstacles)
      ? source.obstacles.filter(Boolean).map((obstacle) => ({
          az_from: Number(obstacle.az_from) || 0,
          az_to: Number(obstacle.az_to) || 0,
          height: Number(obstacle.height) || 0,
          source: obstacle.source || 'messung',
        }))
      : [],
    grid: source.grid && typeof source.grid === 'object' ? source.grid : {},
    loss_hint: source.loss_hint?.text
      ? {
          factor: source.loss_hint.factor ?? null,
          text: String(source.loss_hint.text),
        }
      : null,
    is_new: Boolean(source.is_new),
    dismissed: Boolean(source.dismissed),
  }
}

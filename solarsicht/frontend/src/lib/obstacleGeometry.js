/**
 * Reine Geometrie-Helfer für den Hindernis-Assistenten.
 *
 * Alles in dieser Datei ist framework-frei und wird sowohl von der Vue-
 * Komponente als auch vom Node-Testskript (`tests/obstacleGeometry.test.js`)
 * verwendet. Azimute laufen im Uhrzeigersinn: 0° = Norden, 90° = Osten,
 * 180° = Süden, 270° = Westen.
 */

const DEG = Math.PI / 180
const RAD = 180 / Math.PI

function asNumber(value, fallback = 0) {
  const number = Number(value)
  return Number.isFinite(number) ? number : fallback
}

export function clampNumber(value, min, max) {
  return Math.min(max, Math.max(min, asNumber(value, min)))
}

export function roundTo(value, digits = 1) {
  const factor = 10 ** digits
  return Math.round(asNumber(value) * factor) / factor
}

/** Normalisiert einen Azimut auf [0, 360). */
export function wrapAzimuth(value) {
  const number = asNumber(value)
  return ((number % 360) + 360) % 360
}

/**
 * Breite eines Azimutsektors in Grad, inklusive Überlauf über Norden.
 * 0°/360° ist der einzige Sonderfall für einen Vollkreis (wie im Backend).
 */
export function sectorSpan(azFrom, azTo) {
  const from = asNumber(azFrom)
  const to = asNumber(azTo)
  if (from === 0 && to === 360) return 360
  return wrapAzimuth(to - from)
}

/** Liegt ein Azimut im Sektor? Berücksichtigt den Überlauf über Norden. */
export function sectorContains(azimuth, azFrom, azTo) {
  const az = wrapAzimuth(azimuth)
  const from = asNumber(azFrom)
  const to = asNumber(azTo)
  if (from === 0 && to === 360) return true
  const start = wrapAzimuth(from)
  const end = wrapAzimuth(to)
  if (start <= end) return az >= start && az <= end
  return az >= start || az <= end
}

/** Mittel-Azimut eines Sektors (auch bei Überlauf über Norden). */
export function centerAzimuth(azFrom, azTo) {
  return wrapAzimuth(asNumber(azFrom) + sectorSpan(azFrom, azTo) / 2)
}

/**
 * Baut aus Mittel-Azimut, Abstand und Breite den Azimutsektor.
 * Der halbe Öffnungswinkel ist atan((Breite / 2) / Abstand).
 */
export function wedgeFromPosition(center, distance, width) {
  const centerAz = wrapAzimuth(center)
  const radius = Math.max(asNumber(distance), 0.01)
  const objectWidth = Math.max(asNumber(width), 0)
  const halfAngle = RAD * Math.atan((objectWidth / 2) / radius)
  return {
    centerAzimuth: centerAz,
    distance: radius,
    width: objectWidth,
    halfAngle,
    az_from: wrapAzimuth(centerAz - halfAngle),
    az_to: wrapAzimuth(centerAz + halfAngle),
  }
}

/** Umkehrung: Breite eines Objekts aus einem Azimutsektor und Abstand. */
export function widthFromSector(azFrom, azTo, distance) {
  const span = sectorSpan(azFrom, azTo)
  const radius = Math.max(asNumber(distance), 0.01)
  if (span >= 359.5) return Math.max(radius * 4, 1)
  // Sehr breite Sektoren (> 179°) sind mit einem flachen Objekt nicht
  // darstellbar; für die Vorbelegung genügt ein sinnvoller Deckel.
  const half = Math.min(span, 179) / 2
  return Math.max(0, 2 * radius * Math.tan(half * DEG))
}

/**
 * Höhenwinkel von der PV-Fläche zur Hindernisspitze.
 * atan((Objekthöhe − Modulhöhe) / Abstand), begrenzt auf 0..90°.
 */
export function elevationAngle(objectHeightM, moduleHeightM, distanceM) {
  const rise = asNumber(objectHeightM) - asNumber(moduleHeightM)
  const distance = Math.max(asNumber(distanceM), 0)
  if (distance <= 0.001) return rise > 0 ? 90 : 0
  return clampNumber(RAD * Math.atan2(rise, distance), 0, 90)
}

/** Umkehrung: Objekthöhe aus einem gemessenen Höhenwinkel. */
export function obstacleHeightFromAngle(angleDeg, moduleHeightM, distanceM) {
  const angle = clampNumber(angleDeg, 0, 90)
  const distance = Math.max(asNumber(distanceM), 0)
  if (angle >= 90) return asNumber(moduleHeightM) + distance * 1000
  return asNumber(moduleHeightM) + Math.tan(angle * DEG) * distance
}

/**
 * Zerlegt einen Sektor für Diagramme in nicht-überlappende Teile.
 * Beispiel 350°..10° -> [[350, 360], [0, 10]].
 */
export function sectorSegments(azFrom, azTo) {
  const span = sectorSpan(azFrom, azTo)
  if (span <= 0) return []
  if (span >= 360) return [[0, 360]]
  const start = wrapAzimuth(azFrom)
  const end = start + span
  if (end <= 360) return [[start, end]]
  return [[start, 360], [0, end - 360]]
}

/** Punkt auf einem Kreis; 0° zeigt nach oben (Norden), 90° nach rechts. */
export function polarPoint(cx, cy, radius, azimuth) {
  const az = wrapAzimuth(azimuth) * DEG
  return {
    x: cx + Math.sin(az) * radius,
    y: cy - Math.cos(az) * radius,
  }
}

/**
 * SVG-Pfad für ein Tortenstück (Schattenkeil) von der Mitte aus.
 * Funktioniert inklusive Überlauf über Norden und für den Vollkreis.
 */
export function sectorPath(cx, cy, radius, azFrom, azTo) {
  const span = sectorSpan(azFrom, azTo)
  if (span <= 0) return ''
  if (span >= 359.999) {
    return `M ${cx - radius} ${cy} A ${radius} ${radius} 0 1 1 ${cx + radius} ${cy} A ${radius} ${radius} 0 1 1 ${cx - radius} ${cy} Z`
  }
  const start = polarPoint(cx, cy, radius, azFrom)
  const end = polarPoint(cx, cy, radius, azTo)
  const largeArc = span > 180 ? 1 : 0
  return [
    `M ${cx} ${cy}`,
    `L ${start.x} ${start.y}`,
    `A ${radius} ${radius} 0 ${largeArc} 1 ${end.x} ${end.y}`,
    'Z',
  ].join(' ')
}

/**
 * Zeiträume, in denen ein Hindernis die Sonne verdeckt.
 *
 * @param {Array<{minutes:number, azimuth:number, elevation:number}>} path
 *   Sonnenbahn in zeitlicher Reihenfolge (Minuten seit Mitternacht).
 * @param {{az_from:number, az_to:number, height:number}} obstacle
 * @returns {Array<{start:number, end:number}>} Minuten-Intervalle.
 */
export function shadeTimes(path, obstacle) {
  if (!Array.isArray(path) || !obstacle) return []
  const azFrom = asNumber(obstacle.az_from)
  const azTo = asNumber(obstacle.az_to)
  const height = Math.max(asNumber(obstacle.height), 0)
  const intervals = []
  let start = null
  let previous = null

  for (const point of path) {
    if (!point) continue
    const minutes = asNumber(point.minutes, NaN)
    const elevation = asNumber(point.elevation, NaN)
    const azimuth = asNumber(point.azimuth, NaN)
    if (!Number.isFinite(minutes) || !Number.isFinite(elevation) || !Number.isFinite(azimuth)) {
      continue
    }
    const shaded = elevation > 0 && elevation < height && sectorContains(azimuth, azFrom, azTo)
    if (shaded && start === null) start = minutes
    if (!shaded && start !== null) {
      intervals.push({ start, end: previous })
      start = null
    }
    previous = minutes
  }
  if (start !== null) intervals.push({ start, end: previous })
  return intervals.filter((interval) => (
    Number.isFinite(interval.start)
    && Number.isFinite(interval.end)
    && interval.end > interval.start
  ))
}

/** Minuten seit Mitternacht als "9:10" formatieren. */
export function formatClock(minutes) {
  const total = Math.round(asNumber(minutes))
  const normalized = ((total % 1440) + 1440) % 1440
  const hours = Math.floor(normalized / 60)
  const rest = normalized % 60
  return `${hours}:${String(rest).padStart(2, '0')}`
}

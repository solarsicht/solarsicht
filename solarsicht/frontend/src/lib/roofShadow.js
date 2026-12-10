/**
 * Schattengeometrie für Hindernisse auf einer Dachfläche.
 *
 * Das Hindernis ist ein senkrechter Quader. Seine Grundfläche liegt in
 * Flächen-Koordinaten (u entlang der Traufe, v in Richtung First), die Höhe
 * ``height_above_roof_m`` wird *lotrecht* über dem Dachpunkt gemessen. Die
 * oberen Ecken werden entlang des Sonnenvektors auf die geneigte Dachebene
 * projiziert; die konvexe Hülle aus Grund- und Schattenecken ist das
 * Schattenpolygon in Flächen-Koordinaten.
 *
 * Die Datei ist bewusst framework-frei und wird mit ``node --test`` geprüft.
 * Alle Winkel in Grad, alle Längen in Metern. Azimut 0° = Nord, 90° = Ost.
 */

import { sunPosition } from './solar.js'
import {
  moduleGrid,
  surfaceFrame,
} from './plannerGeometry.js'

const DEG = Math.PI / 180
const EPS = 1e-9

// ---------------------------------------------------------------------------
// Ampel-Grenzwerte (bewusst oben, damit sie leicht nachvollziehbar sind)
// ---------------------------------------------------------------------------
/** Rot ab diesem Jahres-Direktverlust in Prozent. */
export const RED_ANNUAL_PCT = 10
/** Rot ab mehr als dieser Teilverschattung am 21.12. (Stunden). */
export const RED_WINTER_HOURS = 2
/** Gelb ab diesem Jahres-Direktverlust in Prozent. */
export const YELLOW_ANNUAL_PCT = 3
/** Gelb ab mehr als dieser Teilverschattung am 21.12. (Stunden). */
export const YELLOW_WINTER_HOURS = 0.5
/**
 * Ab diesem verschatteten Flächenanteil eines Moduls zählt ein Zeitpunkt als
 * „Teilverschattung“ für die Winterstunden. 1 % ist bewusst klein: schon ein
 * Schattenrand auf dem Modul bremst den String.
 */
export const SHADE_EPSILON = 0.01
/** Standard-Zeitschritt der Jahresauswertung in Minuten. */
export const DEFAULT_STEP_MINUTES = 10
/**
 * Unter diesem Kosinus des Einfallswinkels wird nicht projiziert. Bei fast
 * streifendem Licht würde der Schatten numerisch gegen unendlich laufen; der
 * Direktanteil ist dort ohnehin verschwindend klein.
 */
export const MIN_COS_INCIDENCE = 0.02
// Steht die Sonne weniger als 15° über der Modulebene (Einfallswinkel > 75°),
// trifft sie die Fläche nur streifend – z. B. ein Westdach am Sommermorgen.
// Ein Schatten kostet dann praktisch keinen Ertrag. Solche Zeitpunkte zählen
// nicht als „Schattenstunden“ für die Ampel; der Jahresanteil ist ohnehin
// nach Direktstrahlung auf der Fläche gewichtet. (08.12.26)
export const WEAK_COS_INCIDENCE = Math.cos(75 * Math.PI / 180)

const MONTHS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]

// ---------------------------------------------------------------------------
// kleine Vektor-/Polygon-Helfer
// ---------------------------------------------------------------------------
function dot3(a, b) {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

function cross3(a, b) {
  return [
    a[1] * b[2] - a[2] * b[1],
    a[2] * b[0] - a[0] * b[2],
    a[0] * b[1] - a[1] * b[0],
  ]
}

function normalize3(v) {
  const length = Math.hypot(v[0], v[1], v[2])
  return length > EPS ? [v[0] / length, v[1] / length, v[2] / length] : [1, 0, 0]
}

function normalize2(v) {
  const length = Math.hypot(v[0], v[1])
  return length > EPS ? [v[0] / length, v[1] / length] : [1, 0]
}

function clampNumber(value, min, max) {
  const number = Number(value)
  if (!Number.isFinite(number)) return min
  return Math.min(max, Math.max(min, number))
}

/** Einheitsvektor zur Sonne im lokalen Ost/Nord/Hoch-System. */
export function sunVector(elevationDeg, azimuthDeg) {
  const elevation = Number(elevationDeg) * DEG
  const azimuth = Number(azimuthDeg) * DEG
  const horizontal = Math.cos(elevation)
  return [
    horizontal * Math.sin(azimuth),
    horizontal * Math.cos(azimuth),
    Math.sin(elevation),
  ]
}

/**
 * Orthonormales Flächen-Basis-System (u, v, n) aus Flächen-Frame, Neigung und
 * Azimut.
 *
 * ``u`` zeigt entlang der ersten Polygonseite (Traufe), ``v`` in Richtung der
 * Flächen-``ey``-Achse (also dorthin, wohin die Flächen-Koordinate v läuft) und
 * ``n`` ist die nach außen zeigende Flächennormale. Für korrekt aufgebaute
 * Dachflächen ist ``v`` die Richtung „den Hang hinauf“; bei den automatisch
 * erzeugten Flächen kann ``ey`` je nach Polygon-Reihenfolge auch hangabwärts
 * zeigen – dann dreht sich ``v`` entsprechend mit. Genau das brauchen wir, um
 * ``x_m``/``y_m`` aus dem Planer unverändert zu übernehmen.
 */
export function surfaceBasis(surface, frame = surfaceFrame(surface)) {
  const tilt = clampNumber(surface?.tilt, 0, 90) * DEG
  const azimuth = ((Number(surface?.azimuth) || 0) % 360 + 360) % 360
  const sinT = Math.sin(tilt)
  const cosT = Math.cos(tilt)
  const azimuthRad = azimuth * DEG
  const n = [
    sinT * Math.sin(azimuthRad),
    sinT * Math.cos(azimuthRad),
    cosT,
  ]

  const ex = normalize2(frame?.ex || [1, 0])
  // u ist die Projektion der Flächen-x-Achse in die Dachebene. Bei sauber
  // aufgebauten Flächen ist ex bereits horizontal und senkrecht zu n.
  const ex3 = [ex[0], ex[1], 0]
  const exDotN = dot3(ex3, n)
  let u = [
    ex3[0] - exDotN * n[0],
    ex3[1] - exDotN * n[1],
    ex3[2] - exDotN * n[2],
  ]
  if (Math.hypot(u[0], u[1], u[2]) < 1e-7) {
    // Entartet (ex parallel zur Normalen): horizontal senkrecht zu n wählen.
    u = [-n[1], n[0], 0]
  }
  u = normalize3(u)

  let v = cross3(n, u)
  const ey = normalize2(frame?.ey || [0, 1])
  const horizontalDot = v[0] * ey[0] + v[1] * ey[1]
  if (Math.abs(horizontalDot) > 1e-9) {
    if (horizontalDot < 0) v = [-v[0], -v[1], -v[2]]
  } else if (v[2] < 0) {
    // Senkrechte Fläche: v ist die lotrechte Richtung, „oben“ ist positiv.
    v = [-v[0], -v[1], -v[2]]
  }
  v = normalize3(v)

  return {
    u,
    v,
    n,
    tiltDeg: tilt / DEG,
    azimuth,
    cosT,
    sinT,
  }
}

/** Höhe eines Hindernisses über dem Dach; None/0 = flach, kein Schatten. */
export function obstacleHeight(obstacle) {
  const value = Number(obstacle?.height_above_roof_m)
  return Number.isFinite(value) ? Math.max(0, value) : 0
}

// ---------------------------------------------------------------------------
// Schattenpolygon
// ---------------------------------------------------------------------------
function rectangleFaceCorners(obstacle) {
  const x = Number(obstacle?.x_m) || 0
  const y = Number(obstacle?.y_m) || 0
  const width = Math.max(0, Number(obstacle?.width_m) || 0)
  const height = Math.max(0, Number(obstacle?.height_m) || 0)
  return [
    [x, y],
    [x + width, y],
    [x + width, y + height],
    [x, y + height],
  ]
}

/**
 * Schattenpolygon eines Quaders mit bereits gebautem Basis-System.
 * Rückgabe: konvexe Hülle in Flächen-Koordinaten oder ``null``, wenn die Sonne
 * hinter der Fläche steht bzw. das Hindernis flach ist.
 */
export function projectObstacleShadowWithBasis(obstacle, basis, sun) {
  const height = obstacleHeight(obstacle)
  if (!(height > 0) || !basis || !sun) return null
  const ndot = dot3(basis.n, sun)
  if (!(ndot > MIN_COS_INCIDENCE)) return null

  const upN = basis.n[2]
  const sunU = dot3(basis.u, sun)
  const sunV = dot3(basis.v, sun)
  const upU = basis.u[2]
  const upV = basis.v[2]
  const factor = upN / ndot
  // Schattenverschiebung eines Punktes in der Höhe h auf die Dachebene.
  const deltaU = height * (upU - factor * sunU)
  const deltaV = height * (upV - factor * sunV)
  const base = rectangleFaceCorners(obstacle)
  const points = [
    ...base,
    ...base.map(([u, v]) => [u + deltaU, v + deltaV]),
  ]
  return convexHull(points)
}

/**
 * Schattenpolygon eines Hindernisses auf einer Fläche zu einem Sonnenstand.
 * ``sun`` ist ein Einheitsvektor (siehe :func:`sunVector`). Für die Anzeige
 * reicht :func:`shadowAt`.
 */
export function projectObstacleShadow(obstacle, surface, sun, frame = null) {
  const basis = surfaceBasis(surface, frame || surfaceFrame(surface))
  return projectObstacleShadowWithBasis(obstacle, basis, sun)
}

// ---------------------------------------------------------------------------
// Polygon-Clipping (Sutherland–Hodgman)
// ---------------------------------------------------------------------------
function signedArea(polygon) {
  let sum = 0
  for (let index = 0; index < polygon.length; index += 1) {
    const a = polygon[index]
    const b = polygon[(index + 1) % polygon.length]
    sum += a[0] * b[1] - b[0] * a[1]
  }
  return sum / 2
}

/** Absolute Fläche eines Polygons in m². */
export function polygonArea(polygon) {
  return Math.abs(signedArea(polygon || []))
}

function cleanPolygon(polygon) {
  const points = []
  for (const point of polygon || []) {
    if (!Array.isArray(point) || point.length < 2) continue
    const x = Number(point[0])
    const y = Number(point[1])
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue
    const previous = points[points.length - 1]
    if (previous && Math.abs(previous[0] - x) < 1e-9 && Math.abs(previous[1] - y) < 1e-9) {
      continue
    }
    points.push([x, y])
  }
  if (points.length > 1) {
    const first = points[0]
    const last = points[points.length - 1]
    if (Math.abs(first[0] - last[0]) < 1e-9 && Math.abs(first[1] - last[1]) < 1e-9) {
      points.pop()
    }
  }
  return points
}

function ensureCounterClockwise(polygon) {
  return signedArea(polygon) < 0 ? [...polygon].reverse() : polygon
}

/**
 * Konvexe Hülle (Monotone Chain). Liefert die Punkte gegen den Uhrzeigersinn.
 * Bei weniger als drei verschiedenen Punkten wird die (entartete) Punktliste
 * zurückgegeben.
 */
export function convexHull(input) {
  const points = cleanPolygon(input)
    .map(([x, y]) => [x, y])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1])
  if (points.length <= 2) return points
  const cross = (o, a, b) => (
    (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
  )
  const lower = []
  for (const point of points) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], point) <= 1e-12) {
      lower.pop()
    }
    lower.push(point)
  }
  const upper = []
  for (let index = points.length - 1; index >= 0; index -= 1) {
    const point = points[index]
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], point) <= 1e-12) {
      upper.pop()
    }
    upper.push(point)
  }
  lower.pop()
  upper.pop()
  const hull = [...lower, ...upper]
  return hull.length >= 3 ? hull : points
}

function lineIntersection(p, q, a, b) {
  const rx = q[0] - p[0]
  const ry = q[1] - p[1]
  const sx = b[0] - a[0]
  const sy = b[1] - a[1]
  const denominator = rx * sy - ry * sx
  if (Math.abs(denominator) < 1e-12) return q
  const t = ((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / denominator
  return [p[0] + t * rx, p[1] + t * ry]
}

/**
 * Schnitt zweier Polygone mit Sutherland–Hodgman. ``clip`` muss konvex sein
 * (Modul-Rechteck oder Schatten-Hülle); die Funktion sorgt selbst für die
 * richtige Orientierung.
 */
export function clipPolygon(subject, clip) {
  const clipPolygonPoints = ensureCounterClockwise(cleanPolygon(clip))
  if (clipPolygonPoints.length < 3) return []
  let output = cleanPolygon(subject)
  if (output.length < 3) return []
  for (let edgeIndex = 0; edgeIndex < clipPolygonPoints.length; edgeIndex += 1) {
    const a = clipPolygonPoints[edgeIndex]
    const b = clipPolygonPoints[(edgeIndex + 1) % clipPolygonPoints.length]
    const inside = (point) => (
      (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0])
    ) >= -1e-10
    const input = output
    output = []
    if (!input.length) break
    let previous = input[input.length - 1]
    let previousInside = inside(previous)
    for (const current of input) {
      const currentInside = inside(current)
      if (currentInside) {
        if (!previousInside) output.push(lineIntersection(previous, current, a, b))
        output.push(current)
      } else if (previousInside) {
        output.push(lineIntersection(previous, current, a, b))
      }
      previous = current
      previousInside = currentInside
    }
    output = cleanPolygon(output)
  }
  return output.length >= 3 ? output : []
}

/** Fläche des Schnitts zweier Polygone in m². */
export function polygonIntersectionArea(a, b) {
  return polygonArea(clipPolygon(a, b))
}

/** Verschatteter Anteil eines Modul-Rechtecks (0…1). */
export function shadedFraction(moduleCorners, shadowPolygon) {
  const corners = cleanPolygon(moduleCorners)
  if (corners.length < 3 || !shadowPolygon || shadowPolygon.length < 3) return 0
  const moduleArea = polygonArea(corners)
  if (!(moduleArea > 0)) return 0
  const fraction = polygonIntersectionArea(corners, shadowPolygon) / moduleArea
  return Math.max(0, Math.min(1, fraction))
}

// ---------------------------------------------------------------------------
// Sonnenstand / Direktstrahlung
// ---------------------------------------------------------------------------
/**
 * Einfaches Klarhimmel-Modell: DNI = 1000 · 0,7^(AM^0,678), Gewicht auf der
 * Modulebene = DNI · cos(Einfallswinkel). Liefert 0, wenn die Sonne unter dem
 * Horizont oder hinter der Fläche steht.
 */
export function directWeight(surface, elevationDeg, sunAzimuthDeg, basis = null) {
  const elevation = Number(elevationDeg)
  if (!(elevation > 0)) return 0
  const sun = sunVector(elevation, sunAzimuthDeg)
  const axes = basis || surfaceBasis(surface)
  const cosine = dot3(axes.n, sun)
  if (!(cosine > MIN_COS_INCIDENCE)) return 0
  const sinElevation = Math.max(Math.sin(elevation * DEG), 1e-3)
  const airMass = 1 / (
    sinElevation + 0.50572 * Math.pow(elevation + 6.07995, -1.6364)
  )
  const dni = 1000 * Math.pow(0.7, Math.pow(airMass, 0.678))
  return dni * cosine
}

/** Ampelklasse aus Jahres-Prozent und Winterstunden. */
export function shadeLevel(annualPct, winterHours) {
  const annual = Number(annualPct) || 0
  const hours = Number(winterHours) || 0
  if (annual >= RED_ANNUAL_PCT || hours > RED_WINTER_HOURS) return 'red'
  if (annual >= YELLOW_ANNUAL_PCT || hours > YELLOW_WINTER_HOURS) return 'yellow'
  return 'none'
}

/** „3 h 10 min“ bzw. „45 min“ – für Tooltip und Zusammenfassung. */
export function formatShadowDuration(hours) {
  const totalMinutes = Math.max(0, Math.round((Number(hours) || 0) * 60))
  if (totalMinutes < 1) return 'unter 1 min'
  const fullHours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  if (!fullHours) return `${minutes} min`
  if (!minutes) return `${fullHours} h`
  return `${fullHours} h ${minutes} min`
}

/** Prozentwert für Tooltip/Zusammenfassung (deutsche Schreibweise). */
export function formatShadowPercent(value) {
  const percent = Math.max(0, Number(value) || 0)
  if (percent >= 10) return String(Math.round(percent))
  return percent.toFixed(1).replace('.', ',')
}

// ---------------------------------------------------------------------------
// Jahresauswertung
// ---------------------------------------------------------------------------
const TIME_GRID_CACHE = new Map()
const MAX_CACHE_ENTRIES = 12

/**
 * Zeitraster: 21. jedes Monats, ``stepMinutes``-Schritte. Es werden nur
 * Zeitpunkte mit Sonne über dem Horizont zurückgegeben. Das Ergebnis wird je
 * Standort/Jahr zwischengespeichert, weil es sich nur mit dem Standort ändert.
 */
export function buildShadowTimeGrid({
  latitude,
  longitude,
  timezone = 'Europe/Vienna',
  year = new Date().getFullYear(),
  stepMinutes = DEFAULT_STEP_MINUTES,
}) {
  const step = Math.max(1, Math.round(Number(stepMinutes) || DEFAULT_STEP_MINUTES))
  const key = [
    Number(latitude).toFixed(5),
    Number(longitude).toFixed(5),
    String(timezone || ''),
    String(year),
    String(step),
  ].join('|')
  const cached = TIME_GRID_CACHE.get(key)
  if (cached) return cached

  const points = []
  const totalMinutes = 24 * 60
  for (const month of MONTHS) {
    for (let minutes = 0; minutes < totalMinutes; minutes += step) {
      const date = new Date(year, month - 1, 21, 0, minutes, 0, 0)
      const { elevation, azimuth } = sunPosition(
        date,
        Number(latitude),
        Number(longitude),
        timezone,
      )
      if (!(elevation > 0)) continue
      points.push({
        month,
        minutes: minutes % (24 * 60),
        date,
        elevation,
        azimuth,
      })
    }
  }
  if (TIME_GRID_CACHE.size >= MAX_CACHE_ENTRIES) {
    TIME_GRID_CACHE.delete(TIME_GRID_CACHE.keys().next().value)
  }
  TIME_GRID_CACHE.set(key, points)
  return points
}

function moduleEntries(grid) {
  const result = []
  const usableCells = (grid?.cells || []).filter((cell) => cell.usable)
  for (const cell of usableCells) {
    const corners = [
      [cell.x, cell.y],
      [cell.x + cell.width, cell.y],
      [cell.x + cell.width, cell.y + cell.height],
      [cell.x, cell.y + cell.height],
    ]
    result.push({
      key: `cell:${cell.row}:${cell.col}`,
      kind: 'cell',
      row: cell.row,
      col: cell.col,
      x: cell.x,
      y: cell.y,
      width: cell.width,
      height: cell.height,
      corners,
      area: cell.width * cell.height,
    })
  }
  for (const free of grid?.freeModules || []) {
    if (!free.valid) continue
    const width = Number(free.width_m) || 0
    const height = Number(free.height_m) || 0
    if (!(width > 0) || !(height > 0)) continue
    const x = Number(free.x_m) || 0
    const y = Number(free.y_m) || 0
    result.push({
      key: `free:${free.id}`,
      kind: 'free',
      id: String(free.id || ''),
      x,
      y,
      width,
      height,
      corners: [
        [x, y],
        [x + width, y],
        [x + width, y + height],
        [x, y + height],
      ],
      area: width * height,
    })
  }
  return result
}

function shadowBounds(polygon) {
  let minU = Infinity
  let maxU = -Infinity
  let minV = Infinity
  let maxV = -Infinity
  for (const [u, v] of polygon) {
    if (u < minU) minU = u
    if (u > maxU) maxU = u
    if (v < minV) minV = v
    if (v > maxV) maxV = v
  }
  return { minU, maxU, minV, maxV }
}

function boundsOverlap(module, bounds) {
  return (
    module.x + module.width >= bounds.minU - 1e-9
    && module.x <= bounds.maxU + 1e-9
    && module.y + module.height >= bounds.minV - 1e-9
    && module.y <= bounds.maxV + 1e-9
  )
}

function obstacleLabel(obstacle) {
  const kind = String(obstacle?.kind || 'other')
  const fallback = {
    chimney: 'Kamin',
    skylight: 'Dachfenster',
    vent: 'Lüfter',
    other: 'Hindernis',
  }[kind] || 'Hindernis'
  return String(obstacle?.label || fallback)
}

/**
 * Jahresauswertung einer Fläche.
 *
 * ``grid`` kann das bereits berechnete ``moduleGrid`` der Fläche sein (spart
 * Arbeit in der Oberfläche). Nur belegte Module werden bewertet: gültige
 * Rasterzellen und gültige freie Module. Weggelassene, geclippte und von
 * Hindernissen blockierte Zellen tauchen im Ergebnis nicht auf.
 *
 * Rückgabe:
 * ``{ modules, byKey, counts, totalWeight, decemberWeight, stepMinutes,
 *     year, obstacles }``.
 */
export function computeSurfaceShadowReport({
  surface,
  moduleType,
  grid = null,
  site,
  year = new Date().getFullYear(),
  stepMinutes = DEFAULT_STEP_MINUTES,
}) {
  const latitude = Number(site?.latitude)
  const longitude = Number(site?.longitude)
  const timezone = site?.timezone || 'Europe/Vienna'
  const modules = moduleEntries(
    grid || moduleGrid(surface, moduleType),
  )
  const obstacles = (Array.isArray(surface?.roof_obstacles) ? surface.roof_obstacles : [])
    .filter((obstacle) => obstacleHeight(obstacle) > 0)
  const frame = surfaceFrame(surface)
  const basis = surfaceBasis(surface, frame)
  const step = Math.max(1, Math.round(Number(stepMinutes) || DEFAULT_STEP_MINUTES))
  const hoursPerStep = step / 60

  const timeGrid = buildShadowTimeGrid({
    latitude,
    longitude,
    timezone,
    year,
    stepMinutes: step,
  })

  const moduleCount = modules.length
  const obstacleCount = obstacles.length
  const annualNumerator = new Float64Array(moduleCount)
  const decemberNumerator = new Float64Array(moduleCount)
  const decemberHours = new Float64Array(moduleCount)
  // Zusätzliche Zeitfenster für die Teilschatten-Hinweise je String:
  // - presence = Zeitpunkte, an denen das Modul überhaupt Schatten abbekommt
  //   (Bypass-Diode schaltet dann das ganze Modul weg),
  // - monthlyNumerator = gewichteter Schattenanteil je Monat,
  // - monthlyPresence/hourlyPresence = Verteilung der Schattenzeit.
  const presenceNumerator = new Float64Array(moduleCount)
  const monthlyNumerator = new Float64Array(moduleCount * 12)
  const monthlyPresence = new Float64Array(moduleCount * 12)
  const hourlyPresence = new Float64Array(moduleCount * 24)
  // Beitrag je Modul und Hindernis, um später das dominante Hindernis zu
  // benennen (z. B. „Kaminschatten“ im Tooltip).
  const contributions = obstacleCount
    ? new Float64Array(moduleCount * obstacleCount)
    : null

  let totalWeight = 0
  let decemberWeight = 0
  const monthWeights = new Float64Array(12)

  for (const point of timeGrid) {
    const sun = sunVector(point.elevation, point.azimuth)
    const ndot = dot3(basis.n, sun)
    if (!(ndot > MIN_COS_INCIDENCE)) continue
    const weight = directWeight(
      surface,
      point.elevation,
      point.azimuth,
      basis,
    )
    if (!(weight > 0)) continue
    totalWeight += weight
    monthWeights[point.month - 1] += weight
    if (point.month === 12) decemberWeight += weight

    const shadows = []
    for (let obstacleIndex = 0; obstacleIndex < obstacleCount; obstacleIndex += 1) {
      const obstacle = obstacles[obstacleIndex]
      const polygon = projectObstacleShadowWithBasis(obstacle, basis, sun)
      if (!polygon || polygon.length < 3) continue
      shadows.push({
        obstacleIndex,
        polygon,
        bounds: shadowBounds(polygon),
      })
    }

    for (let moduleIndex = 0; moduleIndex < moduleCount; moduleIndex += 1) {
      const module = modules[moduleIndex]
      let fraction = 0
      for (const shadow of shadows) {
        if (!boundsOverlap(module, shadow.bounds)) continue
        const value = shadedFraction(module.corners, shadow.polygon)
        if (value <= 0) continue
        fraction += value
        if (contributions) {
          contributions[moduleIndex * obstacleCount + shadow.obstacleIndex] += weight * value
        }
      }
      if (fraction > 1) fraction = 1
      if (fraction > 0) {
        annualNumerator[moduleIndex] += weight * fraction
        monthlyNumerator[moduleIndex * 12 + point.month - 1] += weight * fraction
        if (point.month === 12) {
          decemberNumerator[moduleIndex] += weight * fraction
          if (fraction > SHADE_EPSILON && ndot >= WEAK_COS_INCIDENCE) decemberHours[moduleIndex] += hoursPerStep
        }
        if (fraction > SHADE_EPSILON) {
          const hour = Math.floor(point.minutes / 60) % 24
          presenceNumerator[moduleIndex] += weight
          monthlyPresence[moduleIndex * 12 + point.month - 1] += weight
          hourlyPresence[moduleIndex * 24 + hour] += weight
        }
      }
    }
  }

  const byKey = {}
  const evaluated = modules.map((module, index) => {
    const annualPct = totalWeight > 0
      ? (annualNumerator[index] / totalWeight) * 100
      : 0
    const decemberPct = decemberWeight > 0
      ? (decemberNumerator[index] / decemberWeight) * 100
      : 0
    const hours = decemberHours[index]
    let dominantIndex = -1
    let dominantValue = 0
    if (contributions) {
      for (let obstacleIndex = 0; obstacleIndex < obstacleCount; obstacleIndex += 1) {
        const value = contributions[index * obstacleCount + obstacleIndex]
        if (value > dominantValue) {
          dominantValue = value
          dominantIndex = obstacleIndex
        }
      }
    }
    const dominantObstacle = dominantIndex >= 0 ? obstacles[dominantIndex] : null
    const level = shadeLevel(annualPct, hours)
    const presenceTotal = presenceNumerator[index]
    const annualShadePct = totalWeight > 0
      ? (presenceTotal / totalWeight) * 100
      : 0
    const monthlyPct = Array.from({ length: 12 }, (_, month) => (
      monthWeights[month] > 0
        ? (monthlyNumerator[index * 12 + month] / monthWeights[month]) * 100
        : 0
    ))
    const monthShadeShare = Array.from({ length: 12 }, (_, month) => (
      presenceTotal > 0
        ? (monthlyPresence[index * 12 + month] / presenceTotal) * 100
        : 0
    ))
    const hourShadeShare = Array.from({ length: 24 }, (_, hour) => (
      presenceTotal > 0
        ? (hourlyPresence[index * 24 + hour] / presenceTotal) * 100
        : 0
    ))
    const entry = {
      key: module.key,
      kind: module.kind,
      row: module.row,
      col: module.col,
      id: module.id,
      x: module.x,
      y: module.y,
      width: module.width,
      height: module.height,
      annualPct,
      // Anteil der Direktenergie, in dem das Modul überhaupt Schatten hat.
      // Daraus schätzt stringShadow.js den Bypass-/Mismatch-Verlust.
      annualShadePct,
      decemberPct,
      decemberHours: hours,
      monthlyPct,
      monthShadeShare,
      hourShadeShare,
      level,
      dominantObstacleIndex: dominantIndex,
      dominantLabel: dominantObstacle ? obstacleLabel(dominantObstacle) : null,
      dominantKind: dominantObstacle?.kind || null,
      shadowLabel: dominantObstacle ? shadowNoun(dominantObstacle) : 'Schatten',
    }
    byKey[module.key] = entry
    return entry
  })

  const counts = { red: 0, yellow: 0, none: 0 }
  for (const entry of evaluated) {
    counts[entry.level] += 1
  }

  return {
    modules: evaluated,
    byKey,
    counts,
    moduleCount: evaluated.length,
    obstacleCount,
    obstacles: obstacles.map((obstacle) => ({
      id: obstacle.id,
      label: obstacleLabel(obstacle),
      kind: obstacle.kind || 'other',
      height: obstacleHeight(obstacle),
    })),
    totalWeight,
    decemberWeight,
    monthWeights: Array.from(monthWeights),
    year,
    stepMinutes: step,
    surfaceId: surface?.id || null,
  }
}

/** Deutsche Bezeichnung für den Tooltip, z. B. „Kaminschatten“. */
export function shadowNoun(obstacle) {
  const kind = String(obstacle?.kind || 'other')
  if (kind === 'chimney') return 'Kaminschatten'
  if (kind === 'skylight') return 'Dachfenster-Schatten'
  if (kind === 'vent') return 'Lüfter-Schatten'
  const label = String(obstacle?.label || '').trim()
  return label ? `${label}-Schatten` : 'Hindernis-Schatten'
}

/** Tooltip-Text für ein rot/gelb markiertes Modul. */
export function shadowTooltip(entry) {
  if (!entry || entry.level === 'none') return ''
  const percent = formatShadowPercent(entry.annualPct)
  const duration = formatShadowDuration(entry.decemberHours)
  return `${entry.shadowLabel || 'Schatten'}: ${percent} % Direktlicht im Jahr, `
    + `am 21.12. ${duration} verschattet – Modul weglassen oder versetzen?`
}

/** Monatskurzform für die Anzeige. */
export function shadowDateLabel(month, day) {
  return `${String(day).padStart(2, '0')}.${String(month).padStart(2, '0')}.`
}

/**
 * Aktueller Schattenwurf für die Anzeige. Liefert Sonnenstand und je Hindernis
 * ein Polygon in Flächen-Koordinaten.
 *
 * ``date`` ist ein JavaScript-Datum in der lokalen Zeit des Standorts (so wie
 * es die Oberfläche aus Datum + Uhrzeit baut).
 */
export function shadowAt({
  surface,
  obstacles = null,
  latitude,
  longitude,
  timezone = 'Europe/Vienna',
  date,
}) {
  const sunPositionValue = sunPosition(
    date,
    Number(latitude),
    Number(longitude),
    timezone,
  )
  const frame = surfaceFrame(surface)
  const basis = surfaceBasis(surface, frame)
  const sun = sunVector(sunPositionValue.elevation, sunPositionValue.azimuth)
  const ndot = dot3(basis.n, sun)
  const aboveHorizon = sunPositionValue.elevation > 0
  const inFront = aboveHorizon && ndot > MIN_COS_INCIDENCE
  const polygons = []
  if (inFront) {
    const list = Array.isArray(obstacles)
      ? obstacles
      : (Array.isArray(surface?.roof_obstacles) ? surface.roof_obstacles : [])
    for (const obstacle of list) {
      const polygon = projectObstacleShadowWithBasis(obstacle, basis, sun)
      if (!polygon || polygon.length < 3) continue
      polygons.push({
        obstacleId: obstacle.id,
        label: obstacleLabel(obstacle),
        kind: obstacle.kind || 'other',
        height: obstacleHeight(obstacle),
        polygon,
      })
    }
  }
  const directOnPlane = inFront
    ? directWeight(surface, sunPositionValue.elevation, sunPositionValue.azimuth, basis)
    : 0
  return {
    elevation: sunPositionValue.elevation,
    azimuth: sunPositionValue.azimuth,
    aboveHorizon,
    inFront,
    incidenceDeg: Math.acos(Math.max(-1, Math.min(1, ndot))) * 180 / Math.PI,
    directOnPlane,
    weak: inFront && ndot < WEAK_COS_INCIDENCE,
    polygons,
  }
}

export default {
  RED_ANNUAL_PCT,
  RED_WINTER_HOURS,
  YELLOW_ANNUAL_PCT,
  YELLOW_WINTER_HOURS,
  SHADE_EPSILON,
  DEFAULT_STEP_MINUTES,
  buildShadowTimeGrid,
  clipPolygon,
  computeSurfaceShadowReport,
  convexHull,
  directWeight,
  formatShadowDuration,
  formatShadowPercent,
  obstacleHeight,
  polygonArea,
  polygonIntersectionArea,
  projectObstacleShadow,
  projectObstacleShadowWithBasis,
  shadeLevel,
  shadedFraction,
  shadowAt,
  shadowNoun,
  shadowTooltip,
  sunVector,
  surfaceBasis,
}

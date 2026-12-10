/**
 * Geometrie für den Anlagen-Planer – framework-frei und mit Node testbar.
 *
 * Koordinaten:
 *  - Geo-Polygone: [[lat, lon], ...]
 *  - Flächen-Polygone (polygon_local): [[x, y], ...] in Metern, x = Osten,
 *    y = Norden, relativ zum Hausmittelpunkt.
 *  - Flächen-Koordinaten (surfaceFrame): u entlang der Traufe ab der linken
 *    Kante, v von der Traufe Richtung First. Rasterzellen, Hindernisse
 *    (roof_obstacles) und freie Module (free_modules) verwenden dieses
 *    System; faceToLocal/localToFace rechnen in polygon_local um.
 * Azimute wie überall in SolarSicht: 0° = Norden, 90° = Osten, im
 * Uhrzeigersinn. Eine Firstlinie ist eine Linie, deshalb wird ihre Richtung
 * auf 0…180° normalisiert.
 */

import {
  clampNumber,
  elevationAngle,
  roundTo,
  wrapAzimuth,
} from './obstacleGeometry.js'
import { deepClone } from './utils.js'

const DEG = Math.PI / 180
const RAD = 180 / Math.PI
const EARTH_RADIUS_M = 6_371_000

export const COMPASS_NAMES = [
  'Norden', 'Nordost', 'Osten', 'Südost',
  'Süden', 'Südwest', 'Westen', 'Nordwest',
]
export const COMPASS_SHORT = ['N', 'NO', 'O', 'SO', 'S', 'SW', 'W', 'NW']

export function latLonToXY(lat, lon, lat0, lon0) {
  return {
    x: (Number(lon) - Number(lon0)) * DEG * Math.cos(Number(lat0) * DEG) * EARTH_RADIUS_M,
    y: (Number(lat) - Number(lat0)) * DEG * EARTH_RADIUS_M,
  }
}

export function xyToLatLon(x, y, lat0, lon0) {
  const lat = Number(lat0) + (Number(y) / EARTH_RADIUS_M) * RAD
  const lon = Number(lon0)
    + (Number(x) / (EARTH_RADIUS_M * Math.max(Math.cos(Number(lat0) * DEG), 1e-9))) * RAD
  return [lat, lon]
}

export function polygonCentroid(polygon) {
  const points = (polygon || []).filter((point) => Array.isArray(point) && point.length >= 2)
  if (!points.length) return { lat: 0, lon: 0, x: 0, y: 0 }
  const lat = points.reduce((sum, point) => sum + Number(point[0]), 0) / points.length
  const lon = points.reduce((sum, point) => sum + Number(point[1]), 0) / points.length
  return { lat, lon, x: lon, y: lat }
}

/** Name der Himmelsrichtung (8 Sektoren) zu einem Azimut. */
export function compassName(azimuth) {
  const az = wrapAzimuth(azimuth)
  const index = Math.round(az / 45) % 8
  return COMPASS_NAMES[index]
}

export function compassShort(azimuth) {
  const az = wrapAzimuth(azimuth)
  return COMPASS_SHORT[Math.round(az / 45) % 8]
}

/** Peilung von Punkt a nach b ([[lat, lon]]), 0 = Norden. */
export function bearingBetween(a, b) {
  const { x, y } = latLonToXY(b[0], b[1], a[0], a[1])
  return (Math.atan2(x, y) * RAD + 360) % 360
}

/**
 * Vorschlag für die Firstrichtung aus der längsten Polygonseite.
 * Ergebnis ist auf 0…180° normalisiert, weil eine Linie keine Richtung hat.
 */
export function longestEdgeAzimuth(polygon) {
  const points = (polygon || []).filter((point) => Array.isArray(point) && point.length >= 2)
  if (points.length < 2) return 90
  const center = polygonCentroid(points)
  const local = points.map((point) => latLonToXY(point[0], point[1], center.lat, center.lon))
  let best = 0
  let bestLength = 0
  for (let index = 0; index < local.length; index += 1) {
    const a = local[index]
    const b = local[(index + 1) % local.length]
    const length = Math.hypot(b.x - a.x, b.y - a.y)
    if (length > bestLength) {
      bestLength = length
      best = (Math.atan2(b.x - a.x, b.y - a.y) * RAD + 360) % 360
    }
  }
  if (bestLength < 0.01) return 90
  return roundTo(best % 180, 1)
}

export const ROOF_ENDS = ['hip', 'gable', 'joined']

function defaultRoofEnds(type) {
  if (type === 'hip') return { start: 'hip', end: 'hip' }
  return { start: 'gable', end: 'gable' }
}

/**
 * Wirksame Enden eines Dachs: ``start`` zeigt in Richtung
 * ``ridge_azimuth + 180°`` (in der Draufsicht das linke Firstende), ``end`` in
 * Richtung ``ridge_azimuth``. Nicht gesetzte Felder folgen dem Dachtyp
 * (Walmdach → hip/hip, sonst gable/gable).
 */
export function roofEnds(roof = {}) {
  const type = ['gable', 'hip', 'shed', 'flat'].includes(roof.type) ? roof.type : 'gable'
  const defaults = defaultRoofEnds(type)
  return {
    start: ROOF_ENDS.includes(roof.end_start) ? roof.end_start : defaults.start,
    end: ROOF_ENDS.includes(roof.end_end) ? roof.end_end : defaults.end,
  }
}

/**
 * Geometrie-Kennwerte eines Dachs in der Draufsicht (lokale Meter).
 *
 * ``u`` läuft entlang des Firsts, ``v`` quer dazu. ``vTop``/``vBot`` sind die
 * Abstände First → Traufe auf beiden Seiten (bei ``ridge_offset_m``
 * unterschiedlich). Die automatische Walmtiefe ist die halbe Haustiefe quer
 * zum First, begrenzt durch die kürzere Seite und die halbe Firstlänge
 * (daraus ergibt sich bei quadratischem Grundriss automatisch ein Zeltdach).
 */
export function roofGeometry(localPoints, roof = {}) {
  const local = normalizeLocalPolygon(localPoints)
  const type = ['gable', 'hip', 'shed', 'flat'].includes(roof.type) ? roof.type : 'gable'
  const ridge = wrapAzimuth(roof.ridge_azimuth ?? 90)
  const pitch = clampNumber(roof.pitch_deg ?? 35, 0, 90)
  const ux = Math.sin(ridge * DEG)
  const uy = Math.cos(ridge * DEG)
  const vx = Math.cos(ridge * DEG)
  const vy = -Math.sin(ridge * DEG)
  const us = local.map((point) => point[0] * ux + point[1] * uy)
  const vs = local.map((point) => point[0] * vx + point[1] * vy)
  const uMin = us.length ? Math.min(...us) : 0
  const uMax = us.length ? Math.max(...us) : 0
  const vMin = vs.length ? Math.min(...vs) : 0
  const vMax = vs.length ? Math.max(...vs) : 0
  const uWidth = Math.max(uMax - uMin, 0)
  const vDepth = Math.max(vMax - vMin, 0)
  const vR = vs.length ? ridgeOffsetV(vs, roof) : 0
  const vTop = Math.max(vMax - vR, 0)
  const vBot = Math.max(vR - vMin, 0)
  const ends = roofEnds(roof)
  const autoHipDepth = Math.max(0, Math.min(uWidth / 2, vTop, vBot))
  const readDepth = (value) => {
    if (value === null || value === undefined || value === '') return null
    const number = Number(value)
    return Number.isFinite(number) ? clampNumber(number, 0, autoHipDepth) : null
  }
  let hipDepthStart = ends.start === 'hip' ? (readDepth(roof.hip_depth_start_m) ?? autoHipDepth) : 0
  let hipDepthEnd = ends.end === 'hip' ? (readDepth(roof.hip_depth_end_m) ?? autoHipDepth) : 0
  if (hipDepthStart + hipDepthEnd > uWidth && hipDepthStart + hipDepthEnd > 1e-9) {
    const factor = uWidth / (hipDepthStart + hipDepthEnd)
    hipDepthStart *= factor
    hipDepthEnd *= factor
  }
  const ridgeStartU = uMin + hipDepthStart
  const ridgeEndU = uMax - hipDepthEnd
  const tanPitch = Math.tan(Math.min(pitch, 89.5) * DEG)
  const ridgeHeight = tanPitch * Math.min(vTop, vBot)
  const joinDepth = Math.max(0, Math.min(vTop, vBot, uWidth))
  const hipTilt = (depth) => (
    depth > 1e-9 ? Math.atan2(ridgeHeight, depth) * RAD : pitch
  )
  return {
    local,
    type,
    ridge,
    pitch,
    eave: clampNumber(roof.eave_height_m ?? 3, 0, 50),
    ux, uy, vx, vy,
    uMin, uMax, vMin, vMax,
    uWidth, vDepth, vR, vTop, vBot,
    ends,
    autoHipDepth,
    hipDepthStart,
    hipDepthEnd,
    ridgeStartU,
    ridgeEndU,
    ridgeLength: Math.max(0, ridgeEndU - ridgeStartU),
    ridgeHeight,
    hipTiltStart: hipTilt(hipDepthStart),
    hipTiltEnd: hipTilt(hipDepthEnd),
    joinDepth,
  }
}

/** Flächen-Definitionen, die sich aus Dachform + Enden ergeben. */
export function roofSurfaces(roof = {}) {
  const type = ['gable', 'hip', 'shed', 'flat'].includes(roof.type) ? roof.type : 'gable'
  const ridge = wrapAzimuth(roof.ridge_azimuth ?? 90)
  const pitch = clampNumber(roof.pitch_deg ?? 35, 0, 90)
  if (type === 'flat') {
    if (roof.flat_mount === 'eastwest') {
      const east = wrapAzimuth(Number(roof.flat_azimuth ?? 90))
      const tilt = clampNumber(roof.flat_tilt_deg ?? FLAT_EW_DEFAULT_TILT_DEG, 0, 45)
      return [
        { slot: 'flat_1', name: 'Aufständerung Ost', azimuth: east, tilt, adjustable: true, role: 'flat', mount: 'eastwest' },
        { slot: 'flat_2', name: 'Aufständerung West', azimuth: wrapAzimuth(east + 180), tilt, adjustable: false, role: 'flat', mount: 'eastwest' },
      ]
    }
    return [{
      slot: 'flat_1',
      name: 'Aufständerung',
      azimuth: wrapAzimuth(Number(roof.flat_azimuth ?? 180)),
      tilt: clampNumber(roof.flat_tilt_deg ?? FLAT_SOUTH_DEFAULT_TILT_DEG, 0, 60),
      adjustable: true,
      role: 'flat',
      mount: 'south',
    }]
  }
  if (type === 'shed') {
    return [{
      slot: 'shed_1',
      name: 'Pultfläche',
      azimuth: wrapAzimuth(ridge + 90),
      tilt: pitch,
      adjustable: false,
      role: 'shed',
    }]
  }
  const ends = roofEnds(roof)
  const mainPrefix = type === 'hip' ? 'hip' : 'gable'
  const surfaces = [
    {
      slot: `${mainPrefix}_1`,
      name: 'Dachfläche 1',
      azimuth: wrapAzimuth(ridge + 90),
      tilt: pitch,
      role: 'main-plus',
    },
    {
      slot: `${mainPrefix}_2`,
      name: 'Dachfläche 2',
      azimuth: wrapAzimuth(ridge - 90),
      tilt: pitch,
      role: 'main-minus',
    },
  ]
  if (ends.end === 'hip') {
    surfaces.push({
      slot: 'hip_3',
      name: 'Walmfläche 1',
      azimuth: wrapAzimuth(ridge),
      tilt: pitch,
      role: 'hip-end',
    })
  }
  if (ends.start === 'hip') {
    surfaces.push({
      slot: 'hip_4',
      name: 'Walmfläche 2',
      azimuth: wrapAzimuth(ridge + 180),
      tilt: pitch,
      role: 'hip-start',
    })
  }
  return surfaces
}

/** Definitionen ohne Walmflächen, deren Walmtiefe auf 0 steht (= Giebel). */
function surfaceDefinitionsForGeometry(roof, geometry) {
  return roofSurfaces({
    ...roof,
    ridge_azimuth: geometry.ridge,
    pitch_deg: geometry.pitch,
  }).filter((definition) => {
    if (definition.role === 'hip-end') return geometry.hipDepthEnd > 0.02
    if (definition.role === 'hip-start') return geometry.hipDepthStart > 0.02
    return true
  })
}

/** Rechteck um den Ursprung (im Flächen-Koordinatensystem). */
export function centeredRectangle(width, height) {
  const w = Math.max(0.1, Number(width) || 0.1)
  const h = Math.max(0.1, Number(height) || 0.1)
  return [
    [-w / 2, -h / 2],
    [w / 2, -h / 2],
    [w / 2, h / 2],
    [-w / 2, h / 2],
  ]
}

export function polygonDimensions(polygon) {
  const points = (polygon || []).filter((point) => Array.isArray(point) && point.length >= 2)
  if (!points.length) return { width: 0, height: 0, minX: 0, maxX: 0, minY: 0, maxY: 0, cx: 0, cy: 0 }
  const xs = points.map((point) => Number(point[0]))
  const ys = points.map((point) => Number(point[1]))
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  return {
    width: maxX - minX,
    height: maxY - minY,
    minX, maxX, minY, maxY,
    cx: (minX + maxX) / 2,
    cy: (minY + maxY) / 2,
  }
}

export function polygonArea(polygon) {
  const points = polygon || []
  if (points.length < 3) return 0
  let sum = 0
  for (let index = 0; index < points.length; index += 1) {
    const a = points[index]
    const b = points[(index + 1) % points.length]
    sum += Number(a[0]) * Number(b[1]) - Number(b[0]) * Number(a[1])
  }
  return Math.abs(sum) / 2
}

/**
 * Einheitliche Draufsicht-Abbildung für lokale Meter-Koordinaten.
 *
 * Im lokalen System zeigt y nach Norden, im SVG nach unten. ``sy`` spiegelt
 * die y-Achse deshalb: Ein Punkt mit größerem y (weiter nördlich) landet im
 * SVG weiter oben. ``sx``/``sy`` skalieren und zentrieren das Polygon in
 * ``width`` × ``height``; ``project`` liefert direkt SVG-Punkte.
 */
export function planViewLayout(points, width = 540, height = 380, padding = 36) {
  const list = (points || [])
    .filter((point) => Array.isArray(point) && point.length >= 2)
    .map((point) => [Number(point[0]), Number(point[1])])
    .filter(([x, y]) => Number.isFinite(x) && Number.isFinite(y))
  if (!list.length) return null
  const xs = list.map((point) => point[0])
  const ys = list.map((point) => point[1])
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  const spanX = Math.max(maxX - minX, 1)
  const spanY = Math.max(maxY - minY, 1)
  const scale = Math.min(
    (width - padding * 2) / spanX,
    (height - padding * 2) / spanY,
  )
  const offsetX = (width - spanX * scale) / 2
  const offsetY = (height - spanY * scale) / 2
  const sx = (x) => offsetX + (Number(x) - minX) * scale
  const sy = (y) => offsetY + (maxY - Number(y)) * scale
  return {
    width,
    height,
    padding,
    scale,
    minX,
    maxX,
    minY,
    maxY,
    offsetX,
    offsetY,
    sx,
    sy,
    project: ([x, y]) => [sx(x), sy(y)],
  }
}

/** Rechteck in lokalen Metern; ``bearing`` ist die Richtung der Breite. */
export function rectangleLocalPolygon(centerX, centerY, width, height, bearingDeg = 90) {
  const w = Math.max(0.5, Number(width) || 0.5)
  const h = Math.max(0.5, Number(height) || 0.5)
  const bearing = Number(bearingDeg) || 0
  const dir = [Math.sin(bearing * DEG), Math.cos(bearing * DEG)]
  const side = [Math.cos(bearing * DEG), -Math.sin(bearing * DEG)]
  return [
    [-w / 2, -h / 2],
    [w / 2, -h / 2],
    [w / 2, h / 2],
    [-w / 2, h / 2],
  ].map(([along, across]) => [
    roundTo(Number(centerX) + along * dir[0] + across * side[0], 2),
    roundTo(Number(centerY) + along * dir[1] + across * side[1], 2),
  ])
}

function edgeAngleDeviation(dx, dy) {
  if (Math.abs(dx) < 1e-9 && Math.abs(dy) < 1e-9) return 0
  let angle = Math.abs(Math.atan2(dy, dx) * RAD) % 90
  if (angle > 45) angle = 90 - angle
  return angle
}

function uniqueSorted(values) {
  const sorted = [...values].sort((a, b) => a - b)
  const result = []
  for (const value of sorted) {
    if (!result.length || Math.abs(value - result[result.length - 1]) > 1e-6) {
      result.push(value)
    }
  }
  return result
}

function mergeAxisLines(values, tolerance = 1) {
  const sorted = uniqueSorted(values)
  if (sorted.length <= 2) return sorted
  const result = [sorted[0]]
  for (let index = 1; index < sorted.length; index += 1) {
    const value = sorted[index]
    const previous = result[result.length - 1]
    if (index < sorted.length - 1 && value - previous < tolerance) continue
    result.push(value)
  }
  return result
}

/**
 * Zerlegt einen annähernd rechtwinkligen Haus-Grundriss in möglichst wenige,
 * möglichst große Rechtecke – die Grundlage für zusammengesetzte Dächer
 * (L-, T- und U-Form). Kleine Vorsprünge unter 1 m werden ignoriert.
 *
 * Rückgabe: ``{ parts, isRectangle, isOrthogonal, angle_deg }``. Bei einem
 * Rechteck bleiben ``parts`` leer (bisheriges Verhalten).
 */
export function decomposeRoofPolygon(polygon, roof = {}) {
  const points = (polygon || []).filter(
    (point) => Array.isArray(point) && point.length >= 2,
  )
  if (points.length < 3) {
    return { parts: [], isRectangle: false, isOrthogonal: false, angle_deg: 0 }
  }
  // Geo-Polygone (Breite/Länge, winzige Spannweite) werden um den Schwerpunkt
  // in Meter umgerechnet. Lokale Meter-Polygone werden unverändert verwendet.
  const lats = points.map((point) => Number(point[0]))
  const lons = points.map((point) => Number(point[1]))
  const looksGeodetic = Math.max(...lats) - Math.min(...lats) < 0.01
    && Math.max(...lons) - Math.min(...lons) < 0.01
    && lats.every((value) => Math.abs(value) <= 90)
    && lons.every((value) => Math.abs(value) <= 180)
  let local
  if (looksGeodetic) {
    const center = polygonCentroid(points)
    local = points.map((point) => {
      const xy = latLonToXY(point[0], point[1], center.lat, center.lon)
      return [xy.x, xy.y]
    })
  } else {
    local = points.map((point) => [Number(point[0]), Number(point[1])])
  }
  let angleRad = 0
  let longest = 0
  for (let index = 0; index < local.length; index += 1) {
    const a = local[index]
    const b = local[(index + 1) % local.length]
    const length = Math.hypot(b[0] - a[0], b[1] - a[1])
    if (length > longest) {
      longest = length
      angleRad = Math.atan2(b[1] - a[1], b[0] - a[0])
    }
  }
  if (longest < 0.1) {
    return { parts: [], isRectangle: false, isOrthogonal: false, angle_deg: 0 }
  }
  const cos = Math.cos(angleRad)
  const sin = Math.sin(angleRad)
  const rotated = local.map((point) => [
    point[0] * cos + point[1] * sin,
    -point[0] * sin + point[1] * cos,
  ])
  const orthogonal = rotated.every((point, index) => {
    const next = rotated[(index + 1) % rotated.length]
    return edgeAngleDeviation(next[0] - point[0], next[1] - point[1]) <= 12
  })
  if (!orthogonal) {
    return {
      parts: [],
      isRectangle: false,
      isOrthogonal: false,
      angle_deg: roundTo(angleRad * RAD, 2),
    }
  }

  const xs = rotated.map((point) => point[0])
  const ys = rotated.map((point) => point[1])
  const boxArea = (Math.max(...xs) - Math.min(...xs)) * (Math.max(...ys) - Math.min(...ys))
  const area = polygonArea(rotated)
  if (boxArea - area <= 1.0) {
    return {
      parts: [],
      isRectangle: true,
      isOrthogonal: true,
      angle_deg: roundTo(angleRad * RAD, 2),
    }
  }

  const xLines = mergeAxisLines(xs, 1)
  const yLines = mergeAxisLines(ys, 1)
  if (xLines.length < 2 || yLines.length < 2) {
    return {
      parts: [],
      isRectangle: false,
      isOrthogonal: true,
      angle_deg: roundTo(angleRad * RAD, 2),
    }
  }
  const nx = xLines.length - 1
  const ny = yLines.length - 1
  const free = Array.from({ length: nx }, () => Array(ny).fill(false))
  for (let i = 0; i < nx; i += 1) {
    for (let j = 0; j < ny; j += 1) {
      const cx = (xLines[i] + xLines[i + 1]) / 2
      const cy = (yLines[j] + yLines[j + 1]) / 2
      free[i][j] = pointInPolygon(cx, cy, rotated)
    }
  }
  const rects = []
  for (let i = 0; i < nx; i += 1) {
    let j = 0
    while (j < ny) {
      if (!free[i][j]) {
        j += 1
        continue
      }
      let k = j
      while (k + 1 < ny && free[i][k + 1]) k += 1
      rects.push({ i0: i, i1: i + 1, j0: j, j1: k + 1 })
      j = k + 1
    }
  }
  // Benachbarte Streifen mit gleicher Höhe zu größeren Rechtecken verbinden.
  let changed = true
  while (changed) {
    changed = false
    outer: for (let a = 0; a < rects.length; a += 1) {
      for (let b = a + 1; b < rects.length; b += 1) {
        const first = rects[a]
        const second = rects[b]
        if (first.i1 === second.i0
          && first.j0 === second.j0
          && first.j1 === second.j1) {
          first.i1 = second.i1
          rects.splice(b, 1)
          changed = true
          break outer
        }
      }
    }
  }
  rects.sort((a, b) => a.j0 - b.j0 || a.i0 - b.i0)

  const toLocal = (xr, yr) => [xr * cos - yr * sin, xr * sin + yr * cos]
  const angleDeg = angleRad * RAD
  const azimuthAlong = ((90 - angleDeg) % 360 + 360) % 360
  const type = ['gable', 'hip', 'shed', 'flat'].includes(roof.type) ? roof.type : 'gable'
  const parts = rects.map((rect, index) => {
    const width = xLines[rect.i1] - xLines[rect.i0]
    const height = yLines[rect.j1] - yLines[rect.j0]
    const ridge = width >= height
      ? azimuthAlong % 180
      : (azimuthAlong + 90) % 180
    const polygonLocal = [
      toLocal(xLines[rect.i0], yLines[rect.j0]),
      toLocal(xLines[rect.i1], yLines[rect.j0]),
      toLocal(xLines[rect.i1], yLines[rect.j1]),
      toLocal(xLines[rect.i0], yLines[rect.j1]),
    ].map(([x, y]) => [roundTo(x, 2), roundTo(y, 2)])
    return {
      id: `roof_part_${index + 1}`,
      name: `Dachteil ${index + 1}`,
      polygon_local: polygonLocal,
      type,
      ridge_azimuth: roundTo(ridge, 1),
      pitch_deg: roundTo(clampNumber(roof.pitch_deg ?? 35, 0, 90), 1),
      eave_height_m: roundTo(clampNumber(roof.eave_height_m ?? 3, 0, 50), 1),
      ridge_offset_m: 0,
      hip_depth_start_m: null,
      hip_depth_end_m: null,
      end_start: null,
      end_end: null,
    }
  })
  // Firstenden, die in ein anderes Teil hineinlaufen, bilden eine Kehle.
  for (const part of parts) {
    const geometry = roofGeometry(part.polygon_local, part)
    if (!(geometry.uWidth > 0.2) || !(geometry.vDepth > 0.2)) continue
    for (const end of ['start', 'end']) {
      const probeU = end === 'end' ? geometry.uMax + 0.25 : geometry.uMin - 0.25
      const probe = [
        probeU * geometry.ux + geometry.vR * geometry.vx,
        probeU * geometry.uy + geometry.vR * geometry.vy,
      ]
      if (parts.some((other) => other !== part
        && pointInPolygon(probe[0], probe[1], other.polygon_local))) {
        if (end === 'start') part.end_start = 'joined'
        else part.end_end = 'joined'
      }
    }
  }
  return {
    parts,
    isRectangle: false,
    isOrthogonal: true,
    angle_deg: roundTo(angleDeg, 2),
  }
}

/**
 * Baut aus einem Haus-Grundriss (Geo-Polygon) und Dachform Planer-Flächen.
 * Die Flächen liegen im Haus-Koordinatensystem (Mittelpunkt = 0/0).
 */
function sortedEdgeLengths(polygon) {
  const points = (polygon || []).filter((point) => Number.isFinite(Number(point?.[0])))
  return points
    .map((point, index) => {
      const next = points[(index + 1) % points.length]
      return Math.hypot(Number(next[0]) - Number(point[0]), Number(next[1]) - Number(point[1]))
    })
    .sort((a, b) => a - b)
}

/** Hat sich eine Dachfläche mit derselben ID grundlegend verändert? */
export function roofSurfaceChanged(previous, azimuth, polygon) {
  const before = Number(previous?.azimuth)
  if (azimuth !== null && azimuth !== undefined && Number.isFinite(before) && Number.isFinite(Number(azimuth))) {
    const diff = Math.abs(((Number(azimuth) - before) % 360 + 540) % 360 - 180)
    if (diff > 30) return true
  }
  const a = sortedEdgeLengths(previous?.polygon_local)
  const b = sortedEdgeLengths(polygon)
  if (a.length < 3 || b.length < 3 || a.length !== b.length) return false
  return a.some((length, index) => Math.abs(length - b[index]) > Math.max(1.5, 0.25 * b[index]))
}

export function buildRoofSurfaces(polygon, roof = {}, moduleType = null, existing = [], planView = false) {
  let points = (polygon || []).filter((point) => Array.isArray(point) && point.length >= 2)
  if (points.length < 3) {
    points = [
      [48.3, 14.3 - 0.00005],
      [48.3, 14.3 + 0.00005],
      [48.30005, 14.3 + 0.00005],
      [48.30005, 14.3 - 0.00005],
    ]
  }
  const center = polygonCentroid(points)
  const local = points.map((point) => {
    const xy = latLonToXY(point[0], point[1], center.lat, center.lon)
    return [xy.x, xy.y]
  })
  return buildRoofSurfacesLocal(local, roof, moduleType, existing, planView, 'roof_')
}

/**
 * Wie ``buildRoofSurfaces``, aber mit einem bereits lokalen Polygon. Wird für
 * die einzelnen Dachteile (roof_parts) verwendet.
 */
export function buildRoofPartSurfaces(part, moduleType = null, existing = [], planView = false, idPrefix = '', options = {}) {
  const polygon = normalizeLocalPolygon(part?.polygon_local)
  if (polygon.length < 3) return []
  return buildRoofSurfacesLocal(polygon, part || {}, moduleType, existing, planView, idPrefix, options)
}

export function buildRoofSurfacesLocal(localPoints, roof = {}, moduleType = null, existing = [], planView = false, idPrefix = 'roof_', options = {}) {
  const local = normalizeLocalPolygon(localPoints)
  const geometry = roofGeometry(local, roof)
  const ridge = geometry.ridge
  const pitch = geometry.pitch
  // planView: footprint (projected) sizes for the top view instead of slope sizes
  const cosPitch = planView ? 1 : Math.max(Math.cos(pitch * DEG), 0.08)
  const ux = geometry.ux
  const uy = geometry.uy
  const vx = geometry.vx
  const vy = geometry.vy

  const existingById = new Map((existing || []).map((surface) => [surface.id, surface]))
  const definitions = surfaceDefinitionsForGeometry(roof, geometry)

  function planePoint(u, v) {
    return [roundTo(u * ux + v * vx, 2), roundTo(u * uy + v * vy, 2)]
  }

  function planeRectangle(centerU, centerV, width, planeHeight) {
    // a = along the ridge (u axis), b = across it (v axis). The rectangle has
    // to be rotated into the house frame, otherwise it is drawn axis-aligned.
    return centeredRectangle(width, planeHeight).map(([a, b]) => planePoint(centerU + a, centerV + b))
  }

  // u/s coordinates of one main face: u along the ridge, s up the slope from
  // the eave.  The projected v coordinate is stretched by 1/cos(pitch), so a
  // module rectangle in (u, s) is its true size on the sloped face.
  function mainFacePoint(side, u, s) {
    const projectedV = side === 'plus'
      ? geometry.vR + geometry.vTop / cosPitch - s
      : geometry.vR - geometry.vBot / cosPitch + s
    return planePoint(u, projectedV)
  }

  function joinedLength(endKind, optionKey) {
    if (endKind !== 'joined' || options[optionKey] !== true) return 0
    return geometry.joinDepth
  }

  const joinStart = joinedLength(geometry.ends.start, 'joinStart')
  const joinEnd = joinedLength(geometry.ends.end, 'joinEnd')

  return definitions.map((sourceDefinition) => {
    let definition = sourceDefinition
    let surfacePolygon
    let width
    let planeHeight
    let tilt = definition.tilt
    const role = definition.role || ''
    if (role === 'main-plus' || role === 'main-minus') {
      const side = role === 'main-plus' ? 'plus' : 'minus'
      const depth = side === 'plus' ? geometry.vTop : geometry.vBot
      planeHeight = Math.max(depth / cosPitch, 0.01)
      // A true gable roof keeps the historical centred rectangle (old plans
      // must not change).  Hip/gable/joined mixes use the exact eave→ridge
      // outline so the clipping cuts at hips and valleys.
      const legacyGable = geometry.type !== 'hip'
        && geometry.ends.start === 'gable'
        && geometry.ends.end === 'gable'
      if (legacyGable) {
        surfacePolygon = planeRectangle(
          (geometry.uMin + geometry.uMax) / 2,
          side === 'plus' ? geometry.vR + geometry.vTop / 2 : geometry.vR - geometry.vBot / 2,
          geometry.uWidth,
          planeHeight,
        )
        width = geometry.uWidth
      } else {
        const hipStart = geometry.ends.start === 'hip' ? geometry.hipDepthStart : 0
        const hipEnd = geometry.ends.end === 'hip' ? geometry.hipDepthEnd : 0
        const points = [
          [geometry.uMin, 0],
          [geometry.uMax, 0],
        ]
        if (joinEnd > 0) {
          // Valley triangle at the joined ridge end (45° in the top view).
          points.push([geometry.uMax + joinEnd, planeHeight])
          points.push([geometry.uMax, planeHeight])
        } else {
          points.push([geometry.uMax - hipEnd, planeHeight])
        }
        if (joinStart > 0) {
          points.push([geometry.uMin, planeHeight])
          points.push([geometry.uMin - joinStart, planeHeight])
        } else {
          points.push([geometry.uMin + hipStart, planeHeight])
        }
        surfacePolygon = []
        for (const [u, s] of points) {
          const point = mainFacePoint(side, u, s)
          const previous = surfacePolygon[surfacePolygon.length - 1]
          if (!previous || Math.hypot(point[0] - previous[0], point[1] - previous[1]) > 1e-6) {
            surfacePolygon.push(point)
          }
        }
        if (surfacePolygon.length > 1) {
          const first = surfacePolygon[0]
          const last = surfacePolygon[surfacePolygon.length - 1]
          if (Math.hypot(first[0] - last[0], first[1] - last[1]) <= 1e-6) surfacePolygon.pop()
        }
        width = geometry.uWidth + joinStart + joinEnd
      }
    } else if (role === 'hip-end' || role === 'hip-start') {
      const end = role === 'hip-end' ? 'end' : 'start'
      const hipDepth = end === 'end' ? geometry.hipDepthEnd : geometry.hipDepthStart
      const slopeLength = planView ? hipDepth : Math.hypot(hipDepth, geometry.ridgeHeight)
      const hipTilt = geometry.ridgeHeight > 1e-9 && hipDepth > 1e-9
        ? Math.atan2(geometry.ridgeHeight, hipDepth) * RAD
        : pitch
      tilt = roundTo(hipTilt, 1)
      width = geometry.vDepth
      planeHeight = Math.max(slopeLength, 0.01)
      if (end === 'end') {
        surfacePolygon = [
          planePoint(geometry.uMax, geometry.vMin),
          planePoint(geometry.uMax, geometry.vMax),
          planePoint(geometry.uMax - slopeLength, geometry.vR),
        ]
      } else {
        surfacePolygon = [
          planePoint(geometry.uMin, geometry.vMax),
          planePoint(geometry.uMin, geometry.vMin),
          planePoint(geometry.uMin + slopeLength, geometry.vR),
        ]
      }
    } else if (role === 'shed') {
      width = geometry.uWidth
      planeHeight = Math.max(geometry.vDepth / cosPitch, 0.01)
      surfacePolygon = planeRectangle(
        (geometry.uMin + geometry.uMax) / 2,
        (geometry.vMin + geometry.vMax) / 2,
        width,
        planeHeight,
      )
    } else {
      // Flachdach / Aufständerung: gesamte Grundfläche.
      width = geometry.uWidth
      planeHeight = Math.max(geometry.vDepth, 0.01)
      surfacePolygon = planeRectangle(
        (geometry.uMin + geometry.uMax) / 2,
        (geometry.vMin + geometry.vMax) / 2,
        width,
        planeHeight,
      )
    }

    const id = `${idPrefix}${definition.slot}`
    let previous = existingById.get(id) || {}
    // Gleiche ID, aber ganz andere Fläche (anderes Haus, andere Ausrichtung):
    // Raster, Aussparungen, Hindernisse und freie Module passen nicht mehr
    // und dürfen nicht übernommen werden (07.12.26).
    if (previous.id && roofSurfaceChanged(previous, role === 'flat' ? null : definition.azimuth, surfacePolygon)) {
      previous = { module_type_id: previous.module_type_id, mppt_id: previous.mppt_id }
    }
    if (role === 'flat') {
      // Aufständerung: vom Nutzer gewählte Ausrichtung/Neigung bleiben beim
      // Neuaufbau erhalten. Bei Ost-West folgt die West-Fläche der Ost-Fläche.
      const lead = definition.slot === 'flat_2' ? existingById.get(`${idPrefix}flat_1`) : previous
      const leadSameMount = lead && (lead.mount || 'south') === (definition.mount || 'south')
      if (leadSameMount && Number.isFinite(Number(lead.tilt))) tilt = clampNumber(Number(lead.tilt), 0, 60)
      if (leadSameMount && Number.isFinite(Number(lead.azimuth))) {
        definition = { ...definition, azimuth: definition.slot === 'flat_2' ? wrapAzimuth(Number(lead.azimuth) + 180) : Number(lead.azimuth) }
      }
    }
    const previousOrientation = previous.orientation || 'portrait'
    const previousMargin = previous.edge_margin_m ?? DEFAULT_EDGE_MARGIN_M
    // Neu erzeugte Flächen bleiben leer: Module kommen erst in Schritt 4 über
    // "Passend füllen" oder die Reihen/Spalten-Regler dazu. Bei einem
    // Neuaufbau mit derselben Flächen-ID bleiben die Einstellungen des Nutzers
    // (Raster, Aussparungen, freie Module, Hindernisse) unverändert.
    const previousRows = previous.rows === undefined || previous.rows === null
      ? 0
      : Math.max(0, Math.min(200, Math.round(Number(previous.rows) || 0)))
    const previousCols = previous.cols === undefined || previous.cols === null
      ? 0
      : Math.max(0, Math.min(200, Math.round(Number(previous.cols) || 0)))
    return {
      id,
      name: definition.name,
      kind: 'roof',
      azimuth: roundTo(definition.azimuth, 1),
      tilt: roundTo(tilt, 1),
      polygon_local: surfacePolygon,
      module_type_id: previous.module_type_id ?? moduleType?.id ?? null,
      rows: previousRows,
      cols: previousCols,
      orientation: previousOrientation,
      mppt_id: previous.mppt_id ?? null,
      grid_offset_x_m: previous.grid_offset_x_m ?? 0,
      grid_offset_y_m: previous.grid_offset_y_m ?? 0,
      edge_margin_m: previousMargin,
      excluded_cells: deepClone(previous.excluded_cells || []),
      roof_obstacles: deepClone(previous.roof_obstacles || []),
      free_modules: deepClone(previous.free_modules || []),
      adjustable: Boolean(definition.adjustable),
      width_m: roundTo(width, 2),
      height_m: roundTo(planeHeight, 2),
      ...(role === 'flat' ? {
        mount: definition.mount || 'south',
        rack_limit_angle_deg: previous.rack_limit_angle_deg ?? null,
        rack_aisle_m: previous.rack_aisle_m ?? null,
      } : {}),
    }
  })
}

// ---------------------------------------------------------------------------
// Flachdach-Aufständerung (Süd oder Ost-West)
// ---------------------------------------------------------------------------

export const FLAT_SOUTH_DEFAULT_TILT_DEG = 15
export const FLAT_EW_DEFAULT_TILT_DEG = 10
/** Gang zwischen zwei Ost-West-Doppelreihen (Wartung, Wasserablauf). */
export const FLAT_EW_DEFAULT_AISLE_M = 0.15
/** Grenzwinkel ohne Standort: ungefähr Sonnenhöhe mittags am 21. Dezember in AT/DE. */
export const FLAT_DEFAULT_LIMIT_ANGLE_DEG = 17
/** Grober Richtwert für Ballast-Aufständerungen (Planungshinweis, keine Statik). */
export const FLAT_BALLAST_KG_PER_M2 = [40, 80]

/** Ist die Fläche eine Flachdach-Aufständerung? */
export function isFlatRackSurface(surface) {
  return String(surface?.kind || 'roof') === 'roof' && /(^|_)flat_[12]$/.test(String(surface?.id || ''))
}

/**
 * Grenzwinkel der Reihenverschattung aus der Breite: Sonnenhöhe am 21.
 * Dezember mittags (mind. 8°). Bis zu dieser Sonnenhöhe bleibt die nächste
 * Reihe schattenfrei.
 */
export function winterNoonElevation(latitude) {
  const lat = Number(latitude)
  if (!Number.isFinite(lat)) return FLAT_DEFAULT_LIMIT_ANGLE_DEG
  return Math.max(8, roundTo(90 - Math.abs(lat) - 23.44, 1))
}

/** Achsen einer Aufständerung: v zeigt von der Modul-Unterkante zur Oberkante. */
function flatRackAxes(surface) {
  const azimuth = Number(surface?.azimuth)
  const az = Number.isFinite(azimuth) ? azimuth : 180
  const ey = [-Math.sin(az * DEG), -Math.cos(az * DEG)]
  return { ex: [ey[1], -ey[0]], ey }
}

/**
 * Maße einer Aufständerung in der Draufsicht.
 *
 * ``depth`` ist die Modultiefe (Länge × cos Neigung), ``rise`` die Höhe der
 * Oberkante. Süd: Reihenabstand so, dass die Oberkante der vorderen Reihe bis
 * zum Grenzwinkel keinen Schatten auf die nächste wirft. Ost-West: Doppelreihen
 * (Ost- und Westmodul am First zusammen) plus Gang.
 */
export function flatRackLayout(surface, moduleType) {
  if (!isFlatRackSurface(surface) || !moduleType) return null
  const orientation = surface?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const length = moduleCellSize(moduleType, orientation).height
  if (!(length > 0)) return null
  const tiltDeg = clampNumber(Number(surface?.tilt) || 0, 0, 60)
  const tilt = tiltDeg * DEG
  const depth = length * Math.cos(tilt)
  const rise = length * Math.sin(tilt)
  const eastwest = surface?.mount === 'eastwest'
  const limitAngle = clampNumber(Number(surface?.rack_limit_angle_deg) || FLAT_DEFAULT_LIMIT_ANGLE_DEG, 5, 60)
  const aisleRaw = Number(surface?.rack_aisle_m)
  const aisle = clampNumber(Number.isFinite(aisleRaw) && surface?.rack_aisle_m !== null ? aisleRaw : (eastwest ? FLAT_EW_DEFAULT_AISLE_M : 0), 0, 5)
  const pitch = eastwest
    ? 2 * depth + aisle
    : Math.max(depth + 0.05, depth + rise / Math.tan(limitAngle * DEG))
  // Abstand Oberkante vordere Reihe -> Unterkante dieser Reihe (für die Schattenrechnung)
  const gapToObstacle = eastwest ? depth + aisle : pitch - depth
  return {
    eastwest,
    mirrored: eastwest && /flat_2$/.test(String(surface?.id || '')),
    orientation,
    moduleLength: length,
    tiltDeg,
    depth,
    rise,
    pitch,
    limitAngle,
    aisle,
    gapToObstacle,
  }
}

/** Vereinfachter Sonnenstand (Deklination + Stundenwinkel, ohne Zeitgleichung). */
function simpleSun(latitude, dayOfYear, solarHour) {
  const phi = latitude * DEG
  const dec = 23.44 * DEG * Math.sin((dayOfYear - 81) / 365 * 2 * Math.PI)
  const H = (solarHour - 12) * 15 * DEG
  const sinEl = Math.sin(phi) * Math.sin(dec) + Math.cos(phi) * Math.cos(dec) * Math.cos(H)
  const el = Math.asin(clampNumber(sinEl, -1, 1))
  // Azimut ab Norden im Uhrzeigersinn
  const az = Math.atan2(Math.sin(H), Math.cos(H) * Math.sin(phi) - Math.tan(dec) * Math.cos(phi)) + Math.PI
  return { el, az }
}

/**
 * Geschätzter Jahresertrag einer Fläche relativ zu 1 kWp (kWh/kWp), mit
 * einfachem Klarhimmel-Direktanteil + isotropem Diffusanteil und optional dem
 * Verlust durch Reihenverschattung. Nur für Vergleiche gedacht.
 */
export function roughPlaneYield({ latitude = 47.5, azimuth = 180, tilt = 30, rack = null, beamShare = 0.55, specificYieldRef = 1050 } = {}) {
  const lat = Number.isFinite(Number(latitude)) ? Number(latitude) : 47.5
  const sample = (az, tiltDeg, shadeGeometry) => {
    const t = tiltDeg * DEG
    const n = [Math.sin(t) * Math.sin(az * DEG), Math.sin(t) * Math.cos(az * DEG), Math.cos(t)]
    let beam = 0
    let beamShaded = 0
    let ghiBeam = 0
    for (let day = 5; day < 365; day += 10) {
      for (let hour = 4; hour <= 20; hour += 0.25) {
        const sun = simpleSun(lat, day, hour)
        if (sun.el <= 0.02) continue
        const airMass = 1 / Math.max(Math.sin(sun.el), 0.05)
        const dni = 1000 * Math.pow(0.7, Math.pow(airMass, 0.678))
        const s = [Math.cos(sun.el) * Math.sin(sun.az), Math.cos(sun.el) * Math.cos(sun.az), Math.sin(sun.el)]
        ghiBeam += dni * s[2]
        const cosInc = n[0] * s[0] + n[1] * s[1] + n[2] * s[2]
        if (cosInc <= 0) continue
        beam += dni * cosInc
        if (shadeGeometry) beamShaded += dni * cosInc * rowShadeElectricalLoss(shadeGeometry, sun.el, sun.az, az)
      }
    }
    const skyView = (1 + Math.cos(t)) / 2
    const diffuseRef = ghiBeam * (1 - beamShare) / beamShare
    return { poa: beam + diffuseRef * skyView, beam, beamShaded }
  }
  const ref = sample(180, 35, null)
  const faces = rack?.eastwest ? [azimuth, wrapAzimuth(azimuth + 180)] : [azimuth]
  let poa = 0
  let shaded = 0
  for (const az of faces) {
    const result = sample(az, tilt, rack)
    poa += result.poa / faces.length
    shaded += result.beamShaded / faces.length
  }
  const rowLossPct = poa > 0 ? shaded / poa * 100 : 0
  return {
    kwhPerKwp: Math.round(specificYieldRef * (poa - shaded) / ref.poa),
    rowLossPct: roundTo(rowLossPct, 1),
  }
}

/**
 * Elektrischer Verlustanteil (0…1) des Direktlichts eines Moduls durch die
 * vordere Reihe. Hochkant-Module verlieren schon bei einem schmalen Schattenstreifen
 * an der Unterkante fast alles (alle Bypass-Strings betroffen), quer liegende
 * Module verlieren stufenweise je Drittel.
 */
export function rowShadeElectricalLoss(rack, sunElevation, sunAzimuthRad, faceAzimuthDeg) {
  if (!rack || !(sunElevation > 0)) return 0
  const relative = sunAzimuthRad - faceAzimuthDeg * DEG
  const cosRel = Math.cos(relative)
  if (cosRel <= 0.02) return 0
  const tanBeta = Math.tan(sunElevation) / cosRel
  const t = rack.tiltDeg * DEG
  const shadedLength = (rack.rise - rack.gapToObstacle * tanBeta) / (Math.sin(t) + Math.cos(t) * tanBeta)
  const fraction = clampNumber(shadedLength / rack.moduleLength, 0, 1)
  if (!(fraction > 0)) return 0
  return rack.orientation === 'landscape'
    ? Math.min(1, Math.ceil(fraction * 3 - 1e-9) / 3)
    : Math.min(1, fraction * 6)
}

/**
 * Vergleich Süd-Aufständerung gegen Ost-West auf derselben Grundfläche.
 * ``surface`` ist die aktuelle Flachdach-Fläche (polygon_local, Ausrichtung).
 */
export function compareFlatMounts(surface, moduleType, { latitude = 47.5, southTilt = FLAT_SOUTH_DEFAULT_TILT_DEG, ewTilt = FLAT_EW_DEFAULT_TILT_DEG } = {}) {
  if (!surface || !moduleType) return []
  const limit = Number(surface.rack_limit_angle_deg) || winterNoonElevation(latitude)
  const baseAz = Number(surface.azimuth)
  const southAz = surface.mount === 'eastwest' ? 180 : (Number.isFinite(baseAz) ? baseAz : 180)
  const eastAz = surface.mount === 'eastwest' && Number.isFinite(baseAz) ? baseAz : wrapAzimuth(southAz - 90)
  const base = { ...surface, rows: 0, cols: 0, excluded_cells: [], free_modules: [], rack_limit_angle_deg: limit }
  const variant = (key, label, extra, faces) => {
    let count = 0
    let rack = null
    for (const face of faces) {
      const s = { ...base, ...extra, ...face }
      const best = bestGridForSurface(s, moduleType)
      count += best.count
      rack = rack || flatRackLayout({ ...s, rows: best.rows, cols: best.cols }, moduleType)
    }
    const kwp = count * (Number(moduleType.wp) || 0) / 1000
    const y = roughPlaneYield({ latitude, azimuth: faces[0].azimuth, tilt: extra.tilt, rack })
    return { key, label, modules: count, kwp: roundTo(kwp, 2), tilt: extra.tilt, kwhPerKwp: y.kwhPerKwp, rowLossPct: y.rowLossPct, annualKwh: Math.round(kwp * y.kwhPerKwp), pitch: rack ? roundTo(rack.pitch, 2) : null }
  }
  const idBase = String(surface.id || 'roof_flat_1').replace(/flat_[12]$/, '')
  return [
    variant('south', 'Süd aufgeständert', { tilt: southTilt, mount: 'south' }, [{ id: `${idBase}flat_1`, azimuth: southAz }]),
    variant('eastwest', 'Ost-West', { tilt: ewTilt, mount: 'eastwest' }, [{ id: `${idBase}flat_1`, azimuth: eastAz }, { id: `${idBase}flat_2`, azimuth: wrapAzimuth(eastAz + 180) }]),
  ]
}

export const DEFAULT_EDGE_MARGIN_M = 0.3
export const DEFAULT_OBSTACLE_MARGIN_M = 0.2
export const CLIP_TOLERANCE_M = 0.02
export const MAX_GRID_CELLS = 1200
export const FREE_MODULE_MAX_COORD_M = 200
export const MAX_FREE_MODULES = 400
export const OVERLAP_TOLERANCE_M = 1e-6
export const SNAP_DISTANCE_M = 0.08
export const POSITION_STEP_M = 0.01

export function moduleCellSize(moduleType, orientation = 'portrait') {
  if (!moduleType) return { width: 0, height: 0 }
  const width = Math.max(0, Number(moduleType.width_m) || 0)
  const height = Math.max(0, Number(moduleType.height_m) || 0)
  return orientation === 'landscape'
    ? { width: height, height: width }
    : { width, height }
}

function validPoint(point) {
  return Array.isArray(point) && point.length >= 2
    && Number.isFinite(Number(point[0])) && Number.isFinite(Number(point[1]))
}

function normalizeLocalPolygon(polygon) {
  return (Array.isArray(polygon) ? polygon : [])
    .filter(validPoint)
    .map((point) => [Number(point[0]), Number(point[1])])
}

function signedPolygonArea(polygon) {
  let sum = 0
  for (let index = 0; index < polygon.length; index += 1) {
    const a = polygon[index]
    const b = polygon[(index + 1) % polygon.length]
    sum += a[0] * b[1] - b[0] * a[1]
  }
  return sum / 2
}

function unitVector(x, y) {
  const length = Math.hypot(x, y)
  return length > 1e-9 ? [x / length, y / length] : [1, 0]
}

/**
 * Wählt für eine echte Dachfläche die Traufrichtung (``ex``) und die Richtung
 * zum First (``ey``) anhand der Ausrichtung.
 *
 * Die erste Polygonseite ist nach einem Kehl-Schnitt nicht mehr zwingend die
 * Traufe: `carveValley` kann das Polygon an einer Grat-/Kehlkante beginnen
 * lassen. Dann wäre das Modulraster schräg zur Traufe und die Fläche würde als
 * Raute statt als Trapez angezeigt. Deshalb suchen wir die längste Kante, die
 * waagerecht zur Ausrichtung (senkrecht zur Falllinie) liegt, und drehen ``ey``
 * so, dass ``v`` von der Traufe zum First zeigt. Bei Altflächen ohne
 * Ausrichtung bleibt die bisherige erste Kante erhalten.
 */
function preferredFaceFrameAxes(polygon, surface) {
  if (polygon.length < 3) return null
  if (String(surface?.kind || 'roof') !== 'roof') return null
  // Nur Walmflächen sind betroffen: Bei Giebeln/Pulten ist die erste Kante
  // konstruktiv die Traufe und alte Raster sollen unverändert bleiben.
  if (!/_hip_[1-4]$/.test(String(surface?.id || ''))) return null
  const azimuth = Number(surface?.azimuth)
  const tilt = Number(surface?.tilt)
  if (!Number.isFinite(azimuth) || !(tilt > 0.01)) return null
  const up = [-Math.sin(azimuth * DEG), -Math.cos(azimuth * DEG)]
  const area = signedPolygonArea(polygon)
  if (Math.abs(area) < 1e-9) return null
  const candidates = []
  for (let index = 0; index < polygon.length; index += 1) {
    const a = polygon[index]
    const b = polygon[(index + 1) % polygon.length]
    const dx = b[0] - a[0]
    const dy = b[1] - a[1]
    const length = Math.hypot(dx, dy)
    if (length < 0.05) continue
    const edge = [dx / length, dy / length]
    // Traufe/First liegen waagerecht zur Falllinie.
    if (Math.abs(edge[0] * up[0] + edge[1] * up[1]) > 0.12) continue
    const normal = area < 0
      ? [edge[1], -edge[0]]
      : [-edge[1], edge[0]]
    // Die Fläche liegt in Richtung First; sonst zeigt v bergab.
    if (normal[0] * up[0] + normal[1] * up[1] < 0.85) continue
    candidates.push({ ex: edge, ey: normal, length, index })
  }
  if (!candidates.length) return null
  const longest = candidates.reduce((best, item) => (
    item.length > best.length ? item : best
  ), candidates[0])
  // Die erste Traufkante bestimmt die u-Richtung (altes Raster bleibt so
  // erhalten); nur wenn sie deutlich kürzer ist, gewinnt die längste Kante.
  return candidates.find((item) => item.length >= longest.length * 0.6) || longest
}

/**
 * Orthonormales Koordinatensystem einer Fläche.
 *
 * ``origin`` ist die linke untere Ecke in Hauskoordinaten, ``ex`` zeigt entlang
 * der Traufe (Breite), ``ey`` senkrecht dazu von der Traufe zum First. ``u``/``v``
 * laufen von 0 bis ``width``/``height``. Damit lassen sich beliebige (auch
 * trapezförmige) ``polygon_local``-Flächen prüfen und die Rechtecke der Module
 * eindeutig abbilden – auch nach einem Kehl-Schnitt.
 */
export function surfaceFrame(surface) {
  const polygon = normalizeLocalPolygon(surface?.polygon_local)
  const preferred = isFlatRackSurface(surface)
    ? flatRackAxes(surface)
    : preferredFaceFrameAxes(polygon, surface)
  let ex = preferred?.ex || null
  let ey = preferred?.ey || null
  if (!ex && polygon.length >= 2) {
    const a = polygon[0]
    const b = polygon[1]
    ex = unitVector(b[0] - a[0], b[1] - a[1])
  }
  if (!ex) ex = [1, 0]
  if (!ey) {
    const area = polygon.length >= 3 ? signedPolygonArea(polygon) : 0
    // Interior of a counter-clockwise polygon lies to the left of an edge.
    ey = area < 0 ? [ex[1], -ex[0]] : [-ex[1], ex[0]]
  }

  if (polygon.length >= 3) {
    const us = polygon.map((point) => point[0] * ex[0] + point[1] * ex[1])
    const vs = polygon.map((point) => point[0] * ey[0] + point[1] * ey[1])
    const uMin = Math.min(...us)
    const uMax = Math.max(...us)
    const vMin = Math.min(...vs)
    const vMax = Math.max(...vs)
    return {
      origin: [ex[0] * uMin + ey[0] * vMin, ex[1] * uMin + ey[1] * vMin],
      ex,
      ey,
      uMin,
      vMin,
      width: Math.max(0, uMax - uMin),
      height: Math.max(0, vMax - vMin),
      polygon,
      facePoints: polygon.map((point) => [
        point[0] * ex[0] + point[1] * ex[1] - uMin,
        point[0] * ey[0] + point[1] * ey[1] - vMin,
      ]),
    }
  }

  const width = Math.max(0, Number(surface?.width_m) || 0)
  const height = Math.max(0, Number(surface?.height_m) || 0)
  return {
    origin: [0, 0],
    ex,
    ey,
    uMin: 0,
    vMin: 0,
    width,
    height,
    polygon,
    facePoints: polygon.map((point) => [point[0], point[1]]),
  }
}

export function localToFace(frame, point) {
  const dx = Number(point[0]) - frame.origin[0]
  const dy = Number(point[1]) - frame.origin[1]
  return [
    dx * frame.ex[0] + dy * frame.ex[1],
    dx * frame.ey[0] + dy * frame.ey[1],
  ]
}

export function faceToLocal(frame, u, v) {
  const absoluteU = Number(u) + frame.uMin
  const absoluteV = Number(v) + frame.vMin
  return [
    frame.ex[0] * absoluteU + frame.ey[0] * absoluteV,
    frame.ex[1] * absoluteU + frame.ey[1] * absoluteV,
  ]
}

/** Size of a surface in its own plane (width along the ridge/eave, height up the slope). */
export function faceSize(surface) {
  const frame = surfaceFrame(surface)
  return { width: frame.width, height: frame.height }
}

/**
 * Projection of one face from its plane coordinates (u, v) into the ground
 * plan.  ``planPolygon`` is the projected footprint of exactly this face
 * (e.g. from :func:`roofPlanGeometryForParts`).  The eave is the edge closest
 * to the valley side; the slope distance shrinks by cos(tilt).  This also
 * works for hip triangles and faces cut by a valley, where the old code
 * guessed the eave from the part's ridge direction and drew modules at the
 * wrong place.
 */
export function surfacePlanProjection(surface, planPolygon) {
  const polygon = (Array.isArray(planPolygon) && planPolygon.length >= 3
    ? planPolygon
    : surface?.polygon_local) || []
  if (polygon.length < 3) return null
  const frame = surfaceFrame(surface)
  const tilt = clampNumber(Number(surface?.tilt) || 0, 0, 90)
  const factor = Math.cos(tilt * DEG)
  const azimuth = Number(surface?.azimuth)
  const up = Number.isFinite(azimuth)
    ? [-Math.sin(azimuth * DEG), -Math.cos(azimuth * DEG)]
    : null
  const eyUpslope = up ? frame.ey[0] * up[0] + frame.ey[1] * up[1] : 1
  const faceVs = polygon.map((point) => (
    Number(point[0]) * frame.ey[0] + Number(point[1]) * frame.ey[1]
  ))
  let originV
  if (eyUpslope < -0.5) {
    // Legacy-Giebelfläche: v = 0 liegt am First, v = height an der Traufe.
    originV = Math.max(...faceVs) - frame.height * factor
  } else {
    // Walm/Pult/neue Giebelflächen: v = 0 ist die Traufe.
    originV = Math.min(...faceVs)
  }
  const project = (u, v) => {
    const along = frame.uMin + Number(u)
    const across = originV + Math.max(0, Number(v)) * factor
    return [
      along * frame.ex[0] + across * frame.ey[0],
      along * frame.ex[1] + across * frame.ey[1],
    ]
  }
  return {
    frame,
    eaveV: originV,
    factor,
    project,
  }
}

export function rectangleCorners(x, y, width, height) {
  return [
    [x, y],
    [x + width, y],
    [x + width, y + height],
    [x, y + height],
  ]
}

/**
 * Projiziert ein Rechteck aus Flächen-Koordinaten (u, v) in die Draufsicht.
 * Bewusst eine Hilfsfunktion, damit der Aufrufer nicht versehentlich die
 * Fläche als erstes Argument an ``projection.project`` übergibt.
 */
export function projectedRectangle(projection, x, y, width, height) {
  if (!projection || typeof projection.project !== 'function') return []
  return rectangleCorners(x, y, width, height)
    .map(([u, v]) => projection.project(u, v))
}

function resolveSurfaceFrame(frameOrSurface) {
  if (frameOrSurface
    && Array.isArray(frameOrSurface.ex)
    && Array.isArray(frameOrSurface.ey)
    && Array.isArray(frameOrSurface.origin)) {
    return frameOrSurface
  }
  return surfaceFrame(frameOrSurface || {})
}

/**
 * Rechteck in Flächen-Koordinaten als vier Ecken im Haus-System
 * (``polygon_local``).
 *
 * ``x``/``y`` sind der Abstand von der linken Flächenkante entlang der Traufe
 * und von der Traufe in Richtung First; das Rechteck ist damit immer parallel
 * zum Modulraster – auch auf gedrehten Dachflächen.  ``frameOrSurface`` ist
 * entweder ein Frame aus :func:`surfaceFrame` oder die Fläche selbst.
 */
export function faceRectangleCorners(frameOrSurface, x, y, width, height) {
  const frame = resolveSurfaceFrame(frameOrSurface)
  return rectangleCorners(
    Number(x) || 0,
    Number(y) || 0,
    Math.max(0, Number(width) || 0),
    Math.max(0, Number(height) || 0),
  ).map(([u, v]) => faceToLocal(frame, u, v))
}

function pointNearPolygon(px, py, polygon, tolerance) {
  if (polygon.length >= 3 && pointInPolygon(px, py, polygon)) return true
  if (!(tolerance > 0) || polygon.length < 2) return false
  const distance = Math.min(...polygon.map((point, index) => {
    const next = polygon[(index + 1) % polygon.length]
    return pointSegmentDistance(px, py, point[0], point[1], next[0], next[1])
  }))
  return distance <= tolerance
}

function orientation(a, b, c) {
  const value = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
  if (Math.abs(value) < 1e-12) return 0
  return value > 0 ? 1 : -1
}

function segmentsCross(a, b, c, d) {
  const o1 = orientation(a, b, c)
  const o2 = orientation(a, b, d)
  const o3 = orientation(c, d, a)
  const o4 = orientation(c, d, b)
  return o1 !== 0 && o2 !== 0 && o3 !== 0 && o4 !== 0
    && o1 !== o2 && o3 !== o4
}

function polygonIsConvex(polygon) {
  if (polygon.length < 4) return true
  let sign = 0
  for (let index = 0; index < polygon.length; index += 1) {
    const a = polygon[index]
    const b = polygon[(index + 1) % polygon.length]
    const c = polygon[(index + 2) % polygon.length]
    const value = orientation(a, b, c)
    if (value === 0) continue
    if (sign === 0) sign = value
    else if (value !== sign) return false
  }
  return true
}

/**
 * Liegt ein Rechteck vollständig in einem Polygon? 2 cm Toleranz erlauben
 * Zellen, die an der Schräge minimal überstehen (Rasterung).
 */
export function rectangleInsidePolygon(corners, polygon, tolerance = CLIP_TOLERANCE_M) {
  const points = normalizeLocalPolygon(polygon)
  if (points.length < 3) return true
  const rect = (corners || []).filter(validPoint).map((point) => [Number(point[0]), Number(point[1])])
  if (rect.length < 3) return false
  if (!rect.every(([x, y]) => pointNearPolygon(x, y, points, tolerance))) return false
  if (!polygonIsConvex(points)) {
    const diagonals = [
      [rect[0], rect[2]],
      [rect[1], rect[3]],
    ]
    for (const [a, b] of diagonals) {
      for (let index = 0; index < points.length; index += 1) {
        const c = points[index]
        const d = points[(index + 1) % points.length]
        if (segmentsCross(a, b, c, d)) return false
      }
    }
  }
  return true
}

/**
 * Liegt ein Rechteck vollständig im Polygon und hält dabei ``margin`` Abstand
 * zum Rand? ``margin`` entspricht dem Randabstand der Fläche; die Clipping-
 * Toleranz darf leicht unterschritten werden, damit es an schrägen Kanten
 * nicht flackert.
 */
export function rectangleInsidePolygonWithMargin(
  corners,
  polygon,
  margin,
  tolerance = CLIP_TOLERANCE_M,
) {
  const points = normalizeLocalPolygon(polygon)
  if (points.length < 3) return true
  const rect = (corners || []).filter(validPoint).map((point) => [Number(point[0]), Number(point[1])])
  if (rect.length < 3) return false
  const gap = Math.max(0, Number(margin) || 0)
  if (gap <= tolerance) return rectangleInsidePolygon(rect, points, tolerance)
  if (!rect.every(([x, y]) => pointNearPolygon(x, y, points, tolerance))) return false
  const minimum = gap - tolerance
  for (let index = 0; index < rect.length; index += 1) {
    const point = rect[index]
    const next = rect[(index + 1) % rect.length]
    for (let edgeIndex = 0; edgeIndex < points.length; edgeIndex += 1) {
      const edge = points[edgeIndex]
      const edgeNext = points[(edgeIndex + 1) % points.length]
      if (segmentSegmentDistance(
        point[0], point[1], next[0], next[1],
        edge[0], edge[1], edgeNext[0], edgeNext[1],
      ) < minimum) return false
    }
  }
  return true
}

function segmentSegmentDistance(ax, ay, bx, by, cx, cy, dx, dy) {
  if (segmentsCross([ax, ay], [bx, by], [cx, cy], [dx, dy])) return 0
  return Math.min(
    pointSegmentDistance(ax, ay, cx, cy, dx, dy),
    pointSegmentDistance(bx, by, cx, cy, dx, dy),
    pointSegmentDistance(cx, cy, ax, ay, bx, by),
    pointSegmentDistance(dx, dy, ax, ay, bx, by),
  )
}

function projectPolygon(polygon, axis) {
  let min = Infinity
  let max = -Infinity
  for (const point of polygon) {
    const value = point[0] * axis[0] + point[1] * axis[1]
    if (value < min) min = value
    if (value > max) max = value
  }
  return [min, max]
}

/** Überschneiden sich zwei konvexe Polygone? (Separating-Axis-Test) */
export function convexPolygonsOverlap(a, b) {
  const polygons = [a, b]
  for (const polygon of polygons) {
    for (let index = 0; index < polygon.length; index += 1) {
      const p = polygon[index]
      const q = polygon[(index + 1) % polygon.length]
      const axis = [-(q[1] - p[1]), q[0] - p[0]]
      const [minA, maxA] = projectPolygon(a, axis)
      const [minB, maxB] = projectPolygon(b, axis)
      if (maxA < minB - 1e-9 || maxB < minA - 1e-9) return false
    }
  }
  return true
}

/**
 * Echte Überlappung zweier Rechtecke. Kanten, die nur aneinanderstoßen, sind
 * erlaubt – freie Module dürfen bündig an Rasterzellen oder Nachbarn liegen.
 */
export function rectanglesOverlap(a, b, tolerance = OVERLAP_TOLERANCE_M) {
  if (!a?.length || !b?.length) return false
  const polygons = [a, b]
  for (const polygon of polygons) {
    for (let index = 0; index < polygon.length; index += 1) {
      const p = polygon[index]
      const q = polygon[(index + 1) % polygon.length]
      const axis = [-(q[1] - p[1]), q[0] - p[0]]
      const [minA, maxA] = projectPolygon(a, axis)
      const [minB, maxB] = projectPolygon(b, axis)
      if (maxA <= minB + tolerance || maxB <= minA + tolerance) return false
    }
  }
  return true
}

/**
 * Hindernis-Rechteck (inklusive Sicherheitsabstand) in ``polygon_local``.
 * ``x_m``/``y_m``/``width_m``/``height_m`` sind Flächen-Koordinaten; das
 * Rechteck liegt deshalb parallel zum Modulraster.
 */
export function obstaclePolygon(obstacle, frameOrSurface) {
  const x = Number(obstacle?.x_m) || 0
  const y = Number(obstacle?.y_m) || 0
  const width = Math.max(0, Number(obstacle?.width_m) || 0)
  const height = Math.max(0, Number(obstacle?.height_m) || 0)
  const margin = Math.max(0, Number(obstacle?.margin_m ?? DEFAULT_OBSTACLE_MARGIN_M) || 0)
  return faceRectangleCorners(
    frameOrSurface,
    x - margin,
    y - margin,
    width + margin * 2,
    height + margin * 2,
  )
}

function normalizedExcluded(surface) {
  const entries = Array.isArray(surface?.excluded_cells) ? surface.excluded_cells : []
  const result = new Set()
  for (const entry of entries) {
    if (!Array.isArray(entry) || entry.length < 2) continue
    const row = Math.trunc(Number(entry[0]))
    const col = Math.trunc(Number(entry[1]))
    if (Number.isFinite(row) && Number.isFinite(col) && row >= 0 && col >= 0) {
      result.add(`${row}:${col}`)
    }
  }
  return result
}

/**
 * Modulraster einer Fläche inklusive Clipping, Aussparungen und Hindernissen.
 *
 * ``count``/``kwp`` zählen nur tatsächlich belegte Module. ``cells`` enthält
 * jede Rasterzelle mit ihrem Zustand, damit Vorschau, Klick-Auswahl und Druck
 * dieselbe Geometrie verwenden.
 */
function rasterModuleGrid(surface, moduleType, options = {}) {
  const frame = surfaceFrame(surface)
  const availableWidth = frame.width
  const availableHeight = frame.height
  const orientation = surface?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const slopeCell = moduleCellSize(moduleType, orientation)
  const rows = Math.max(0, Math.round(Number(surface?.rows) || 0))
  const cols = Math.max(0, Math.round(Number(surface?.cols) || 0))
  // Aufständerung: Module liegen in der Draufsicht verkürzt (Länge × cos Neigung)
  // und die Reihen brauchen Abstand, damit sie sich nicht gegenseitig verschatten.
  const rack = flatRackLayout(surface, moduleType)
  const cell = rack ? { width: slopeCell.width, height: rack.depth } : slopeCell
  const stepY = rack ? rack.pitch : cell.height
  const gridWidth = cols * cell.width
  const gridHeight = rows > 0
    ? (rows - 1) * stepY + (rack?.eastwest ? 2 * rack.depth : cell.height)
    : 0
  const fits = Boolean(moduleType)
    && gridWidth <= availableWidth + 1e-6
    && gridHeight <= availableHeight + 1e-6
  const edgeMargin = Math.max(0, Number(
    surface?.edge_margin_m ?? DEFAULT_EDGE_MARGIN_M,
  ) || 0)
  const offsetX = Number(surface?.grid_offset_x_m) || 0
  const offsetY = Number(surface?.grid_offset_y_m) || 0
  // Zentriert im Randabstand-Rahmen; bei symmetrischem Rand ist das genau die
  // bisherige mittige Lage. Der Versatz verschiebt das Raster davon ausgehend.
  const originX = (availableWidth - gridWidth) / 2 + offsetX
  // Ost-West: die West-Fläche hat ein gespiegeltes Koordinatensystem; mit
  // gespiegeltem Versatz liegen ihre Module genau neben denen der Ost-Fläche.
  const originY = (availableHeight - gridHeight) / 2 + (rack?.mirrored ? -offsetY : offsetY)
  const tolerance = Math.max(0, Number(options?.tolerance ?? CLIP_TOLERANCE_M) || 0)
  const excludePolygons = (options?.excludePolygons || [])
    .map(normalizeLocalPolygon)
    .filter((polygon) => polygon.length >= 3)
  const excluded = normalizedExcluded(surface)
  const obstacles = (Array.isArray(surface?.roof_obstacles) ? surface.roof_obstacles : [])
    .map((obstacle) => obstaclePolygon(obstacle, frame))
    .filter((polygon) => polygon.length >= 3)
  const polygon = frame.polygon.length >= 3 ? frame.polygon : null
  const includeCells = options?.includeCells !== false

  const cells = []
  let usableCount = 0
  let clippedCount = 0
  let excludedCount = 0
  let obstacleCount = 0
  let otherPartCount = 0
  if (moduleType && cell.width > 0 && cell.height > 0) {
    for (let row = 0; row < rows; row += 1) {
      for (let col = 0; col < cols; col += 1) {
        const x = originX + col * cell.width
        const y = originY + row * stepY
        const faceCorners = rectangleCorners(x, y, cell.width, cell.height)
        const localCorners = faceCorners.map(([u, v]) => faceToLocal(frame, u, v))
        const center = faceToLocal(frame, x + cell.width / 2, y + cell.height / 2)
        const clipped = Boolean(polygon) && !rectangleInsidePolygon(localCorners, polygon, tolerance)
        const isExcluded = excluded.has(`${row}:${col}`)
        // A cell only counts as blocked when the obstacle (including its
        // margin) shares area with it; touching edges are still usable.
        const obstacle = obstacles.some((rect) => rectanglesOverlap(localCorners, rect))
        const inOtherPart = excludePolygons.some((other) => pointInPolygon(center[0], center[1], other))
        const usable = !clipped && !isExcluded && !obstacle && !inOtherPart
        if (usable) usableCount += 1
        if (clipped) clippedCount += 1
        if (isExcluded) excludedCount += 1
        if (obstacle) obstacleCount += 1
        if (inOtherPart) otherPartCount += 1
        if (includeCells) {
          cells.push({
            row,
            col,
            index: row * cols + col,
            x,
            y,
            width: cell.width,
            height: cell.height,
            centerX: x + cell.width / 2,
            centerY: y + cell.height / 2,
            local: localCorners,
            clipped,
            excluded: isExcluded,
            obstacle,
            inOtherPart,
            usable,
          })
        }
      }
    }
  }
  const count = moduleType ? usableCount : 0
  return {
    rows,
    cols,
    count,
    kwp: moduleType ? (count * Number(moduleType.wp || 0)) / 1000 : 0,
    orientation,
    cellWidth: cell.width,
    cellHeight: cell.height,
    rowPitch: stepY,
    rack,
    gridWidth,
    gridHeight,
    availableWidth,
    availableHeight,
    fits,
    overflowWidth: Math.max(0, gridWidth - availableWidth),
    overflowHeight: Math.max(0, gridHeight - availableHeight),
    originX,
    originY,
    offsetX,
    offsetY,
    edgeMargin,
    frame,
    cells,
    otherPolygons: excludePolygons,
    totalCells: rows * cols,
    blockedCount: moduleType ? rows * cols - usableCount : 0,
    clippedCount,
    excludedCount,
    obstacleCount,
    otherPartCount,
  }
}

/**
 * Rechteck eines freien Moduls in lokalen Hauskoordinaten.
 * ``x_m``/``y_m`` sind Flächen-Koordinaten (parallel zum Modulraster).
 */
export function freeModuleCorners(module, moduleType, frameOrSurface) {
  const orientation = module?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const cell = moduleCellSize(moduleType, orientation)
  return faceRectangleCorners(
    frameOrSurface,
    Number(module?.x_m) || 0,
    Number(module?.y_m) || 0,
    cell.width,
    cell.height,
  )
}

function freeModuleInfo(surface, module, moduleType, raster, options = {}) {
  const orientation = module?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const cell = moduleCellSize(moduleType, orientation)
  const x = Number(module?.x_m) || 0
  const y = Number(module?.y_m) || 0
  const frame = raster.frame
  const corners = faceRectangleCorners(frame, x, y, cell.width, cell.height)
  const reasons = []

  if (!moduleType || cell.width <= 0 || cell.height <= 0) reasons.push('no_module')
  const polygon = raster.frame?.polygon || []
  if (polygon.length >= 3 && !rectangleInsidePolygonWithMargin(
    corners, polygon, raster.edgeMargin, CLIP_TOLERANCE_M,
  )) reasons.push('outside')
  const center = [x + cell.width / 2, y + cell.height / 2]
  const localCenter = faceToLocal(frame, center[0], center[1])
  if ((raster.otherPolygons || [])
    .some((other) => pointInPolygon(localCenter[0], localCenter[1], other))) {
    reasons.push('other_part')
  }
  const ignoreCellKey = options.ignoreCellKey || null
  for (const rasterCell of raster.cells || []) {
    if (!rasterCell.usable) continue
    if (ignoreCellKey && `${rasterCell.row}:${rasterCell.col}` === ignoreCellKey) continue
    if (rectanglesOverlap(corners, rasterCell.local)) {
      reasons.push('raster')
      break
    }
  }
  const obstacles = (Array.isArray(surface?.roof_obstacles) ? surface.roof_obstacles : [])
    .map((obstacle) => obstaclePolygon(obstacle, frame))
  if (obstacles.some((rect) => rectanglesOverlap(corners, rect))) reasons.push('obstacle')

  const moduleId = String(module?.id || '')
  for (const other of Array.isArray(surface?.free_modules) ? surface.free_modules : []) {
    if (options.skipModule && other === options.skipModule) continue
    const otherId = String(other?.id || '')
    if (options.ignoreFreeId != null && otherId === String(options.ignoreFreeId)) continue
    if (!options.skipModule && options.ignoreFreeId == null && moduleId && otherId === moduleId) continue
    if (rectanglesOverlap(corners, freeModuleCorners(other, moduleType, frame))) {
      reasons.push('free_module')
      break
    }
  }

  return {
    id: String(module?.id || ''),
    x_m: x,
    y_m: y,
    orientation,
    width_m: cell.width,
    height_m: cell.height,
    corners,
    center,
    local: corners,
    valid: reasons.length === 0,
    reasons,
  }
}

/**
 * Prüft ein freies Modul (gültig = ganz in der Fläche, kein Überlappen mit
 * Rasterzellen, Hindernissen oder anderen freien Modulen). Wird nicht gezählt.
 */
export function validateFreeModule(surface, module, moduleType, options = {}) {
  const raster = rasterModuleGrid(surface, moduleType, options)
  return freeModuleInfo(surface, module, moduleType, raster, options)
}

/**
 * Alle Module einer Fläche: gültige Rasterzellen + gültige freie Module.
 * ``count``/``kwp`` enthalten beide Gruppen; ``cells`` bleibt das Raster.
 */
export function moduleGrid(surface, moduleType, options = {}) {
  const raster = rasterModuleGrid(surface, moduleType, options)
  const freeModules = moduleType
    ? (Array.isArray(surface?.free_modules) ? surface.free_modules : [])
      .map((item) => freeModuleInfo(surface, item, moduleType, raster, { skipModule: item }))
    : []
  const freeCount = freeModules.filter((item) => item.valid).length
  const total = raster.count + freeCount
  return {
    ...raster,
    count: total,
    kwp: moduleType ? (total * Number(moduleType.wp || 0)) / 1000 : 0,
    rasterCount: raster.count,
    freeCount,
    invalidFreeCount: freeModules.length - freeCount,
    freeModules,
  }
}

/** Prüft, ob ein freies Modul an der vorgeschlagenen Stelle gültig wäre. */
export function freeModuleIsValid(surface, module, moduleType, options = {}) {
  return validateFreeModule(surface, module, moduleType, options).valid
}

/**
 * Rastet eine freie Modulposition an Kanten von Rasterzellen und anderen
 * freien Modulen sowie am Randabstand ein. Mit ``altKey`` wird nicht
 * eingerastet; die Position wird immer auf 1 cm gerundet.
 */
export function snapFreeModulePosition(surface, moduleType, module, proposedX, proposedY, options = {}) {
  const step = Math.max(0.001, Number(options.step ?? POSITION_STEP_M) || POSITION_STEP_M)
  const x = Number(proposedX) || 0
  const y = Number(proposedY) || 0
  if (options.altKey) {
    return { x: roundTo(x / step, 0) * step, y: roundTo(y / step, 0) * step }
  }
  const orientation = module?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const cell = moduleCellSize(moduleType, orientation)
  if (!cell.width || !cell.height) {
    return { x: roundTo(x / step, 0) * step, y: roundTo(y / step, 0) * step }
  }
  const raster = rasterModuleGrid(surface, moduleType, options)
  const frame = raster.frame
  const candidatesX = []
  const candidatesY = []
  const addRectangle = (bounds) => {
    candidatesX.push(bounds.minX, bounds.maxX - cell.width, bounds.maxX, bounds.minX - cell.width)
    candidatesY.push(bounds.minY, bounds.maxY - cell.height, bounds.maxY, bounds.minY - cell.height)
  }
  // All snap candidates live in face coordinates; the grid cells already do,
  // free modules store their face position in x_m/y_m.
  for (const rasterCell of raster.cells || []) {
    if (!rasterCell.usable) continue
    if (options.ignoreCellKey && `${rasterCell.row}:${rasterCell.col}` === options.ignoreCellKey) continue
    addRectangle({
      minX: rasterCell.x,
      maxX: rasterCell.x + rasterCell.width,
      minY: rasterCell.y,
      maxY: rasterCell.y + rasterCell.height,
    })
  }
  for (const other of Array.isArray(surface?.free_modules) ? surface.free_modules : []) {
    if (module?.id && String(other?.id) === String(module.id)) continue
    const orientation = other?.orientation === 'landscape' ? 'landscape' : 'portrait'
    const size = moduleCellSize(moduleType, orientation)
    addRectangle({
      minX: Number(other?.x_m) || 0,
      maxX: (Number(other?.x_m) || 0) + size.width,
      minY: Number(other?.y_m) || 0,
      maxY: (Number(other?.y_m) || 0) + size.height,
    })
  }
  if ((frame.polygon || []).length >= 3) {
    const margin = Math.max(0, Number(raster.edgeMargin) || 0)
    addRectangle({
      minX: margin,
      maxX: frame.width - margin,
      minY: margin,
      maxY: frame.height - margin,
    })
  }
  const snapDistance = Math.max(0, Number(options.snapDistance ?? SNAP_DISTANCE_M) || 0)
  const nearest = (values, target) => {
    let best = target
    let bestDistance = snapDistance + 1e-9
    for (const value of values) {
      if (!Number.isFinite(value)) continue
      const distance = Math.abs(value - target)
      if (distance < bestDistance) {
        bestDistance = distance
        best = value
      }
    }
    return best
  }
  return {
    x: roundTo(nearest(candidatesX, x) / step, 0) * step,
    y: roundTo(nearest(candidatesY, y) / step, 0) * step,
  }
}

/**
 * Ziehen einer Rasterzelle: Zelle wird weggelassen, an der Zielposition
 * entsteht ein freies Modul. Reine Funktion ohne Mutation.
 */
export function cellToFreeModule(surface, cell, position = {}) {
  if (!cell) return null
  const row = Math.trunc(Number(cell.row))
  const col = Math.trunc(Number(cell.col))
  if (!Number.isFinite(row) || !Number.isFinite(col)) return null
  const excluded = []
  const seen = new Set()
  for (const entry of Array.isArray(surface?.excluded_cells) ? surface.excluded_cells : []) {
    if (!Array.isArray(entry) || entry.length < 2) continue
    const entryRow = Math.trunc(Number(entry[0]))
    const entryCol = Math.trunc(Number(entry[1]))
    if (!Number.isFinite(entryRow) || !Number.isFinite(entryCol)) continue
    const key = `${entryRow}:${entryCol}`
    if (seen.has(key)) continue
    seen.add(key)
    excluded.push([entryRow, entryCol])
  }
  const key = `${row}:${col}`
  if (!seen.has(key)) excluded.push([row, col])
  const fallbackOrientation = surface?.orientation === 'landscape' ? 'landscape' : 'portrait'
  return {
    excluded_cells: excluded,
    free_module: {
      id: String(position.id || `free_${row}_${col}`),
      x_m: roundTo(Number(position.x_m) || 0, 2),
      y_m: roundTo(Number(position.y_m) || 0, 2),
      orientation: ['portrait', 'landscape'].includes(position.orientation)
        ? position.orientation
        : fallbackOrientation,
    },
  }
}

/**
 * Sucht die erste freie gültige Stelle: zeilenweise in 5-cm-Schritten, erst
 * in der Ausrichtung der Fläche, dann gedreht. Gibt null zurück, wenn nichts
 * mehr passt.
 */
export function findFreeModuleSpot(surface, moduleType, options = {}) {
  const frame = surfaceFrame(surface)
  const polygon = frame.polygon || []
  if (!moduleType || polygon.length < 3) return null
  const margin = Math.max(0, Number(surface?.edge_margin_m ?? DEFAULT_EDGE_MARGIN_M) || 0)
  const raster = rasterModuleGrid(surface, moduleType, options)
  const baseOrientation = surface?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const orientations = [baseOrientation, baseOrientation === 'landscape' ? 'portrait' : 'landscape']
  const step = Math.max(0.01, Number(options.stepM ?? 0.05) || 0.05)
  const maxChecks = Math.max(1, Number(options.maxChecks ?? 400000) || 400000)
  let checks = 0
  for (const orientation of orientations) {
    const cell = moduleCellSize(moduleType, orientation)
    if (!cell.width || !cell.height) continue
    // The search runs in face coordinates, exactly like the grid.
    const maxX = frame.width - margin - cell.width
    const maxY = frame.height - margin - cell.height
    const startX = margin
    const startY = margin
    if (maxX < startX - 1e-9 || maxY < startY - 1e-9) continue
    const countY = Math.floor((maxY - startY) / step + 1e-9)
    const countX = Math.floor((maxX - startX) / step + 1e-9)
    for (let row = 0; row <= countY; row += 1) {
      const y = roundTo(startY + row * step, 4)
      for (let col = 0; col <= countX; col += 1) {
        checks += 1
        if (checks > maxChecks) return null
        const x = roundTo(startX + col * step, 4)
        const candidate = { id: options.id || '__new__', x_m: x, y_m: y, orientation }
        if (freeModuleInfo(surface, candidate, moduleType, raster).valid) {
          return { x_m: roundTo(x, 2), y_m: roundTo(y, 2), orientation }
        }
      }
    }
  }
  return null
}

export function modulesFit(surface, moduleType) {
  return moduleGrid(surface, moduleType).fits
}

/** Nächste Rasterzelle zu einem Punkt in Flächenkoordinaten. */
export function cellAtFacePoint(grid, u, v) {
  if (!grid || !grid.cells?.length) return null
  return grid.cells.find((cell) => (
    u >= cell.x - 1e-9 && u <= cell.x + cell.width + 1e-9
    && v >= cell.y - 1e-9 && v <= cell.y + cell.height + 1e-9
  )) || null
}

/**
 * Klick auf eine leere Stelle der Fläche: liefert ein freies Modul, das an das
 * bestehende Raster eingerastet ist (gleiche Ausrichtung und Abstände), oder
 * ``null``, wenn der Punkt außerhalb der Fläche, auf einem Hindernis oder
 * überlappend liegt. Ein Punkt innerhalb einer Rasterzelle wird nicht
 * verändert – dort schaltet der normale Rasterklick die Zelle.
 */
export function freeModuleAtFacePoint(surface, moduleType, point, options = {}) {
  const frame = surfaceFrame(surface)
  const polygon = frame.polygon || []
  if (!moduleType || polygon.length < 3) return null
  const x = Number(point?.x ?? point?.[0])
  const y = Number(point?.y ?? point?.[1])
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null
  const localPoint = faceToLocal(frame, x, y)
  if (!pointInPolygon(localPoint[0], localPoint[1], polygon)) return null
  const raster = rasterModuleGrid(surface, moduleType, options)
  const cell = cellAtFacePoint(raster, x, y)
  if (cell) return { cell, free: null, reason: null }
  const orientation = surface?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const size = moduleCellSize(moduleType, orientation)
  if (!(size.width > 0) || !(size.height > 0)) return null
  let proposedX
  let proposedY
  if (raster.cellWidth > 0 && raster.cellHeight > 0) {
    // Untere linke Ecke der Rasterzelle, in der der Klick liegt. So bleibt das
    // Modul exakt in Rasterflucht, auch wenn es außerhalb des Rasters liegt.
    proposedX = raster.originX
      + Math.floor((x - raster.originX) / raster.cellWidth + 1e-9) * raster.cellWidth
    proposedY = raster.originY
      + Math.floor((y - raster.originY) / raster.cellHeight + 1e-9) * raster.cellHeight
  } else {
    proposedX = x - size.width / 2
    proposedY = y - size.height / 2
  }
  const candidate = {
    id: String(options.id || '__new__'),
    x_m: roundTo(proposedX, 2),
    y_m: roundTo(proposedY, 2),
    orientation,
  }
  const info = freeModuleInfo(surface, candidate, moduleType, raster, options)
  if (!info.valid) return { cell: null, free: null, reason: info.reasons[0] || 'invalid' }
  return { cell: null, free: candidate, reason: null }
}

/**
 * „Passend füllen“: sucht Reihen × Spalten mit der größten Zahl tatsächlich
 * belegbarer Module (Clipping, Aussparungen, Hindernisse und Randabstand
 * inklusive). Bei Gleichstand gewinnt das kleinere Raster.
 */
export function bestGridForSurface(surface, moduleType, options = {}) {
  const frame = surfaceFrame(surface)
  const orientation = surface?.orientation === 'landscape' ? 'landscape' : 'portrait'
  const cell = moduleCellSize(moduleType, orientation)
  if (!cell.width || !cell.height) return { rows: 0, cols: 0, count: 0 }
  const margin = Math.max(0, Number(
    surface?.edge_margin_m ?? options?.edge_margin_m ?? DEFAULT_EDGE_MARGIN_M,
  ) || 0)
  const maxCols = Math.max(0, Math.min(60, Math.floor(Math.max(0, frame.width - margin * 2) / cell.width)))
  const rack = flatRackLayout(surface, moduleType)
  const maxRows = rack
    ? Math.max(0, Math.min(60, Math.floor((frame.height - margin * 2 - (rack.eastwest ? 2 * rack.depth : rack.depth)) / rack.pitch) + 1))
    : Math.max(0, Math.min(60, Math.floor(Math.max(0, frame.height - margin * 2) / cell.height)))
  let best = { rows: 0, cols: 0, count: 0 }
  for (let rows = 1; rows <= maxRows; rows += 1) {
    if (rows * maxCols < best.count) continue
    for (let cols = 1; cols <= maxCols; cols += 1) {
      if (rows * cols <= best.count) continue
      const grid = moduleGrid(
        { ...surface, rows, cols },
        moduleType,
        { ...options, includeCells: false },
      )
      const rasterCount = grid.count - (grid.freeCount || 0)
      if (rasterCount > best.count) {
        best = { rows, cols, count: rasterCount }
      }
    }
  }
  return best
}

/** Sinnvolle Vorbelegung für Reihen × Spalten (Randabstand optional). */
export function autoGrid(width, height, moduleType, orientation = 'portrait', options = {}) {
  if (orientation && typeof orientation === 'object') {
    options = orientation
    orientation = 'portrait'
  }
  // Überladung: Wird statt Maßen eine Fläche übergeben, direkt das beste
  // Raster inklusive Clipping/Aussparungen/Hindernissen suchen.
  if (width && typeof width === 'object') {
    const surface = width
    return bestGridForSurface(surface, height || moduleType, options)
  }
  const surfaceOption = options && typeof options === 'object'
    ? (options.polygon_local ? options : options.surface)
    : null
  if (surfaceOption) {
    return bestGridForSurface(
      { ...surfaceOption, orientation: surfaceOption.orientation || orientation },
      moduleType,
      options,
    )
  }
  const cell = moduleCellSize(moduleType, orientation)
  if (!cell.width || !cell.height) return { rows: 0, cols: 0, count: 0 }
  const margin = Math.max(0, Number(options?.edge_margin_m) || 0)
  const cols = Math.max(0, Math.min(200, Math.floor(Math.max(0, (Number(width) || 0) - margin * 2) / cell.width)))
  const rows = Math.max(0, Math.min(200, Math.floor(Math.max(0, (Number(height) || 0) - margin * 2) / cell.height)))
  return { rows, cols, count: rows * cols }
}

/** Minimaler Azimutbereich über alle Werte, korrekt über Norden. */
export function minAzimuthRange(azimuths) {
  const values = [...new Set((azimuths || [])
    .filter((value) => Number.isFinite(Number(value)))
    .map((value) => roundTo(wrapAzimuth(value), 9)))]
    .sort((a, b) => a - b)
  if (!values.length) return { azFrom: 0, azTo: 0, span: 0 }
  if (values.length === 1) return { azFrom: values[0], azTo: values[0], span: 0 }
  let largestGap = -1
  let largestIndex = 0
  for (let index = 0; index < values.length; index += 1) {
    const gap = (values[(index + 1) % values.length] - values[index] + 360) % 360
    if (gap > largestGap) {
      largestGap = gap
      largestIndex = index
    }
  }
  const azFrom = values[(largestIndex + 1) % values.length]
  const azTo = values[largestIndex]
  let span = (azTo - azFrom + 360) % 360
  if (span < 1e-9) span = 360
  return { azFrom, azTo, span }
}

/** Azimutbereich eines Geo-Polygons von einem Bezugspunkt aus. */
export function polygonAzimuthRange(polygon, originLat, originLon) {
  const azimuths = (polygon || []).map((point) => {
    const { x, y } = latLonToXY(point[0], point[1], originLat, originLon)
    return (Math.atan2(x, y) * RAD + 360) % 360
  })
  return minAzimuthRange(azimuths)
}

export function pointSegmentDistance(px, py, ax, ay, bx, by) {
  const dx = bx - ax
  const dy = by - ay
  if (dx === 0 && dy === 0) return Math.hypot(px - ax, py - ay)
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy))
}

export function pointInPolygon(px, py, points) {
  let inside = false
  for (let index = 0; index < points.length; index += 1) {
    const [ax, ay] = points[index]
    const [bx, by] = points[(index + 1) % points.length]
    if ((ay > py) !== (by > py)) {
      const crossX = ((bx - ax) * (py - ay)) / (by - ay) + ax
      if (px < crossX) inside = !inside
    }
  }
  return inside
}

/** Abstand eines Geo-Punkts zum nächsten Punkt eines Geo-Polygons. */
export function pointPolygonDistance(lat, lon, polygon, lat0 = lat, lon0 = lon) {
  const points = (polygon || []).map((point) => latLonToXY(point[0], point[1], lat0, lon0))
  if (!points.length) return Infinity
  const origin = latLonToXY(lat, lon, lat0, lon0)
  if (points.length >= 3 && pointInPolygon(origin.x, origin.y, points.map((p) => [p.x, p.y]))) {
    return 0
  }
  return Math.min(...points.map((point, index) => {
    const next = points[(index + 1) % points.length]
    return pointSegmentDistance(origin.x, origin.y, point.x, point.y, next.x, next.y)
  }))
}

/** Rechteck in Geo-Koordinaten; ``bearing`` ist die Richtung der Längsseite. */
export function rectanglePolygon(centerLat, centerLon, lengthM, widthM, bearingDeg = 90) {
  const length = Math.max(0.5, Number(lengthM) || 1)
  const width = Math.max(0.5, Number(widthM) || 1)
  const bearing = Number(bearingDeg) || 0
  const dirX = Math.sin(bearing * DEG)
  const dirY = Math.cos(bearing * DEG)
  const sideX = Math.cos(bearing * DEG)
  const sideY = -Math.sin(bearing * DEG)
  const corners = [
    [-length / 2, -width / 2],
    [length / 2, -width / 2],
    [length / 2, width / 2],
    [-length / 2, width / 2],
  ]
  return corners.map(([along, across]) => {
    const x = along * dirX + across * sideX
    const y = along * dirY + across * sideY
    return xyToLatLon(x, y, Number(centerLat), Number(centerLon)).map((value) => roundTo(value, 7))
  })
}

export function obstacleHeightAngle(objectHeightM, moduleHeightM, distanceM) {
  return elevationAngle(objectHeightM, moduleHeightM, distanceM)
}

export { clampNumber, elevationAngle, roundTo, wrapAzimuth }

/**
 * Top-view polygons of the roof faces (projected onto the ground), keyed by
 * surface id – for drawing the house plan. The house outline itself is cut
 * along the ridge (half-plane clipping), so the faces follow the real
 * footprint, also for L-shaped houses. Module fitting keeps using the
 * slope-sized ``polygon_local`` from buildRoofSurfaces.
 */
function clipHalfPlane(points, keep) {
  // Sutherland-Hodgman against one half-plane; keep(p) returns signed value >= 0 inside.
  const out = []
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i]
    const b = points[(i + 1) % points.length]
    const da = keep(a)
    const db = keep(b)
    if (da >= 0) out.push(a)
    if ((da >= 0) !== (db >= 0)) {
      const t = da / (da - db)
      out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
    }
  }
  return out
}

/** Position of the ridge across the house (v coordinate), see buildRoofSurfaces. */
export function ridgeOffsetV(vs, roof = {}) {
  const vMin = Math.min(...vs)
  const vMax = Math.max(...vs)
  return clampNumber((vMin + vMax) / 2 + Number(roof.ridge_offset_m || 0), vMin + 0.2, vMax - 0.2)
}

// ---------------------------------------------------------------------------
// Draufsicht: Flächen, First-, Grat- und Kehllinien
// ---------------------------------------------------------------------------

function pointNear(a, b, tolerance = 0.03) {
  return Math.hypot(Number(a[0]) - Number(b[0]), Number(a[1]) - Number(b[1])) <= tolerance
}

function cleanPlanPolygon(points, tolerance = 1e-6) {
  const result = []
  for (const point of points || []) {
    if (!Array.isArray(point) || point.length < 2) continue
    const x = Number(point[0])
    const y = Number(point[1])
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue
    const previous = result[result.length - 1]
    if (previous && Math.hypot(x - previous[0], y - previous[1]) <= tolerance) continue
    result.push([x, y])
  }
  while (result.length > 1 && pointNear(result[0], result[result.length - 1], tolerance)) {
    result.pop()
  }
  return result
}

function pointIndexNear(points, point, tolerance = 0.04) {
  for (let index = 0; index < points.length; index += 1) {
    if (pointNear(points[index], point, tolerance)) return index
  }
  return -1
}

/** Fügt einen Punkt in eine Polygonseite ein (oder erkennt einen Eckpunkt). */
function insertBoundaryPoint(points, point, tolerance = 0.03) {
  const existing = pointIndexNear(points, point, tolerance)
  if (existing >= 0) return { points, index: existing }
  for (let index = 0; index < points.length; index += 1) {
    const a = points[index]
    const b = points[(index + 1) % points.length]
    const dx = b[0] - a[0]
    const dy = b[1] - a[1]
    const lengthSquared = dx * dx + dy * dy
    if (lengthSquared < 1e-12) continue
    const t = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / lengthSquared
    if (t <= 1e-6 || t >= 1 - 1e-6) continue
    const distance = pointSegmentDistance(point[0], point[1], a[0], a[1], b[0], b[1])
    if (distance <= tolerance) {
      const result = [...points]
      result.splice(index + 1, 0, [Number(point[0]), Number(point[1])])
      return { points: result, index: index + 1 }
    }
  }
  return { points, index: -1 }
}

function uvLocal(geometry, u, v) {
  return [
    Number(u) * geometry.ux + Number(v) * geometry.vx,
    Number(u) * geometry.uy + Number(v) * geometry.vy,
  ]
}

function clipPlanPolygon(points, keep) {
  return cleanPlanPolygon(clipHalfPlane(points, keep))
}

/** Grundflächen der Flächen in der Draufsicht (ohne Kehl-Verlängerung). */
function basePlanFaces(localPoints, roof = {}) {
  const local = normalizeLocalPolygon(localPoints)
  if (local.length < 3) return { geometry: null, faces: [] }
  const geometry = roofGeometry(local, roof)
  if (geometry.type === 'flat') {
    return {
      geometry,
      faces: roofSurfaces(roof).map((definition) => ({
        id: definition.slot,
        slot: definition.slot,
        role: 'flat',
        name: definition.name,
        polygon: local.map((point) => [...point]),
      })),
    }
  }
  if (geometry.type === 'shed') {
    return {
      geometry,
      faces: [{
        id: 'shed_1',
        slot: 'shed_1',
        role: 'shed',
        name: 'Pultfläche',
        polygon: local.map((point) => [...point]),
      }],
    }
  }
  const U = (point) => point[0] * geometry.ux + point[1] * geometry.uy
  const V = (point) => point[0] * geometry.vx + point[1] * geometry.vy
  const faces = []
  for (const definition of surfaceDefinitionsForGeometry(roof, geometry)) {
    let polygon = local
    const role = definition.role
    if (role === 'main-plus' || role === 'main-minus') {
      const plus = role === 'main-plus'
      polygon = clipPlanPolygon(polygon, (point) => (
        plus ? V(point) - geometry.vR : geometry.vR - V(point)
      ))
      const hipStart = geometry.ends.start === 'hip' ? geometry.hipDepthStart : 0
      const hipEnd = geometry.ends.end === 'hip' ? geometry.hipDepthEnd : 0
      if (hipStart > 1e-6) {
        polygon = clipPlanPolygon(polygon, (point) => (
          plus
            ? U(point) - geometry.uMin
              - hipStart * (geometry.vMax - V(point)) / Math.max(geometry.vTop, 1e-6)
            : U(point) - geometry.uMin
              - hipStart * (V(point) - geometry.vMin) / Math.max(geometry.vBot, 1e-6)
        ))
      }
      if (hipEnd > 1e-6) {
        polygon = clipPlanPolygon(polygon, (point) => (
          plus
            ? geometry.uMax
              - hipEnd * (geometry.vMax - V(point)) / Math.max(geometry.vTop, 1e-6)
              - U(point)
            : geometry.uMax
              - hipEnd * (V(point) - geometry.vMin) / Math.max(geometry.vBot, 1e-6)
              - U(point)
        ))
      }
    } else if (role === 'hip-end' || role === 'hip-start') {
      const end = role === 'hip-end' ? 'end' : 'start'
      const depth = end === 'end' ? geometry.hipDepthEnd : geometry.hipDepthStart
      if (depth <= 1e-6) continue
      if (end === 'end') {
        polygon = clipPlanPolygon(polygon, (point) => geometry.uMax - U(point))
        polygon = clipPlanPolygon(polygon, (point) => (
          depth * (V(point) - geometry.vMin)
          + (geometry.vR - geometry.vMin) * (U(point) - geometry.uMax)
        ))
        polygon = clipPlanPolygon(polygon, (point) => (
          -depth * (V(point) - geometry.vMax)
          + (geometry.vMax - geometry.vR) * (U(point) - geometry.uMax)
        ))
      } else {
        polygon = clipPlanPolygon(polygon, (point) => U(point) - geometry.uMin)
        polygon = clipPlanPolygon(polygon, (point) => (
          depth * (V(point) - geometry.vMin)
          - (geometry.vR - geometry.vMin) * (U(point) - geometry.uMin)
        ))
        polygon = clipPlanPolygon(polygon, (point) => (
          -depth * (V(point) - geometry.vMax)
          - (geometry.vMax - geometry.vR) * (U(point) - geometry.uMin)
        ))
      }
    }
    if (polygon.length >= 3) {
      faces.push({
        id: definition.slot,
        slot: definition.slot,
        role,
        name: definition.name,
        polygon,
      })
    }
  }
  return { geometry, faces }
}

/** Setzt die Spitze der Kehl-Verlängerung zwischen Traufe und First ein. */
function attachApex(points, eavePoint, ridgePoint, apex) {
  let polygon = insertBoundaryPoint(cleanPlanPolygon(points), eavePoint).points
  polygon = insertBoundaryPoint(polygon, ridgePoint).points
  const count = polygon.length
  const eaveIndex = pointIndexNear(polygon, eavePoint)
  const ridgeIndex = pointIndexNear(polygon, ridgePoint)
  if (eaveIndex < 0 || ridgeIndex < 0 || eaveIndex === ridgeIndex) return null
  const result = [...polygon]
  if ((eaveIndex + 1) % count === ridgeIndex) {
    result.splice(eaveIndex + 1, 0, [Number(apex[0]), Number(apex[1])])
  } else if ((ridgeIndex + 1) % count === eaveIndex) {
    result.splice(ridgeIndex + 1, 0, [Number(apex[0]), Number(apex[1])])
  } else {
    return null
  }
  return cleanPlanPolygon(result)
}

/**
 * Schneidet das Kehl-Dreieck aus der Fläche des anderen Dachteils. Das Dreieck
 * liegt mit seiner Grundseite auf dem Rand der Fläche; übrig bleibt ein
 * zusammenhängendes Polygon (ggf. mit Kerbe). Bei unklarer Lage wird ``null``
 * zurückgegeben, damit keine Fläche zerstört wird.
 */
function carveValley(points, baseA, baseB, apex) {
  let polygon = cleanPlanPolygon(points)
  if (polygon.length < 4) return null
  polygon = insertBoundaryPoint(polygon, baseA).points
  polygon = insertBoundaryPoint(polygon, baseB).points
  const count = polygon.length
  const indexA = pointIndexNear(polygon, baseA)
  const indexB = pointIndexNear(polygon, baseB)
  if (indexA < 0 || indexB < 0 || indexA === indexB) return null
  const forward = (indexA + 1) % count === indexB
  const backward = (indexB + 1) % count === indexA
  if (!forward && !backward) return null
  const result = []
  const startIndex = forward ? indexB : indexA
  const endIndex = forward ? indexA : indexB
  const apexIndex = pointIndexNear(polygon, apex)
  let reachedApex = false
  result.push([...polygon[startIndex]])
  for (let step = 1; step < count; step += 1) {
    const index = (startIndex + step) % count
    result.push([...polygon[index]])
    if (index === endIndex) break
    // Liegt die Kehlspitze auf dem Rand (z. B. auf dem Grat des anderen
    // Teils), endet der verbleibende Rand dort; die Strecke zur Spitze wäre
    // sonst doppelt und würde ein sich selbst schneidendes Polygon ergeben.
    if (apexIndex >= 0 && index === apexIndex) {
      reachedApex = true
      break
    }
  }
  if (!reachedApex) result.push([Number(apex[0]), Number(apex[1])])
  const cleaned = cleanPlanPolygon(result)
  if (cleaned.length < 3) return null
  const triangleArea = Math.abs(
    (baseB[0] - baseA[0]) * (apex[1] - baseA[1])
    - (baseB[1] - baseA[1]) * (apex[0] - baseA[0]),
  ) / 2
  const expected = polygonArea(polygon) - triangleArea
  const actual = polygonArea(cleaned)
  if (!(actual > 0) || Math.abs(actual - expected) > Math.max(0.15, polygonArea(polygon) * 0.02)) {
    return null
  }
  return cleaned
}

function applyJoinedEnds(entries) {
  const joins = entries.map(() => ({ start: false, end: false }))
  const valleys = []
  const carves = []
  const notes = []
  for (const entry of entries) {
    const geometry = entry.geometry
    for (const end of ['start', 'end']) {
      if (geometry.ends[end] !== 'joined') continue
      const depth = geometry.joinDepth
      if (!(depth > 0.05)) {
        notes.push('Kehle vereinfacht: Das angeschlossene Ende ist zu kurz.')
        continue
      }
      const sign = end === 'end' ? 1 : -1
      const uEnd = end === 'end' ? geometry.uMax : geometry.uMin
      const baseA = uvLocal(geometry, uEnd, geometry.vMin)
      const baseB = uvLocal(geometry, uEnd, geometry.vMax)
      const apex = uvLocal(geometry, uEnd + sign * depth, geometry.vR)
      const triangle = [baseA, baseB, apex]
      let target = null
      for (const other of entries) {
        if (other === entry) continue
        if (Math.abs(other.geometry.pitch - geometry.pitch) > 0.25) continue
        if (Math.abs(other.geometry.eave - geometry.eave) > 0.06) continue
        for (const face of other.faces) {
          if (face.polygon.length < 3) continue
          if (triangle.every((point) => pointNearPolygon(point[0], point[1], face.polygon, 0.08))) {
            target = { other, face }
            break
          }
        }
        if (target) break
      }
      if (!target) {
        notes.push('Kehle vereinfacht: Das andere Dachteil ist niedriger/höher – die Fläche endet an der Teilgrenze.')
        continue
      }
      const ridgePoint = uvLocal(geometry, uEnd, geometry.vR)
      const plusEave = uvLocal(geometry, uEnd, geometry.vMax)
      const minusEave = uvLocal(geometry, uEnd, geometry.vMin)
      const plusFace = entry.faces.find((face) => face.role === 'main-plus')
      const minusFace = entry.faces.find((face) => face.role === 'main-minus')
      const plusPolygon = plusFace ? attachApex(plusFace.polygon, plusEave, ridgePoint, apex) : null
      const minusPolygon = minusFace ? attachApex(minusFace.polygon, minusEave, ridgePoint, apex) : null
      const carved = carveValley(target.face.polygon, baseA, baseB, apex)
      if (!plusPolygon || !minusPolygon || !carved) {
        notes.push('Kehle vereinfacht: Die Kehllinie passt nicht in die Nachbarfläche.')
        continue
      }
      plusFace.polygon = plusPolygon
      minusFace.polygon = minusPolygon
      target.face.polygon = carved
      joins[entry.index][end] = true
      valleys.push({ kind: 'valley', points: [baseA, apex] })
      valleys.push({ kind: 'valley', points: [baseB, apex] })
      if (target.face.role === 'main-plus' || target.face.role === 'main-minus') {
        // Auch die Schrägfläche des Nachbarteils wird an der Kehle
        // ausgespart, damit dort keine Module liegen.
        carves.push({
          surfaceId: `${target.other.idPrefix}${target.face.slot}`,
          partIndex: target.other.index,
          baseA,
          baseB,
          apex,
        })
      }
    }
  }
  return { joins, valleys, notes, carves }
}

function planGeometryFromEntries(rawEntries) {
  const entries = rawEntries.map((raw, index) => {
    const prepared = basePlanFaces(raw.local, raw.roof || {})
    return {
      index,
      roof: raw.roof || {},
      idPrefix: raw.idPrefix,
      geometry: prepared.geometry,
      faces: prepared.faces,
    }
  }).filter((entry) => entry.geometry)
  const joined = applyJoinedEnds(entries)
  const polygons = {}
  const ridges = []
  const lines = []
  for (const entry of entries) {
    const geometry = entry.geometry
    for (const face of entry.faces) {
      if (face.polygon.length < 3) continue
      polygons[`${entry.idPrefix}${face.slot}`] = face.polygon.map(
        ([x, y]) => [roundTo(x, 2), roundTo(y, 2)],
      )
    }
    if (geometry.type === 'flat') continue
    if (geometry.type === 'shed') {
      ridges.push({
        kind: 'ridge',
        points: [
          uvLocal(geometry, geometry.uMin, geometry.vR),
          uvLocal(geometry, geometry.uMax, geometry.vR),
        ],
      })
      continue
    }
    let ridgeStartU = geometry.ridgeStartU
    let ridgeEndU = geometry.ridgeEndU
    if (joined.joins[entry.index]?.start) ridgeStartU -= geometry.joinDepth
    if (joined.joins[entry.index]?.end) ridgeEndU += geometry.joinDepth
    if (ridgeEndU - ridgeStartU > 0.05) {
      ridges.push({
        kind: 'ridge',
        points: [
          uvLocal(geometry, ridgeStartU, geometry.vR),
          uvLocal(geometry, ridgeEndU, geometry.vR),
        ],
      })
    }
    for (const end of ['start', 'end']) {
      if (geometry.ends[end] !== 'hip') continue
      const depth = end === 'end' ? geometry.hipDepthEnd : geometry.hipDepthStart
      if (depth <= 1e-6) continue
      const ridgePoint = uvLocal(
        geometry,
        end === 'end' ? geometry.uMax - depth : geometry.uMin + depth,
        geometry.vR,
      )
      lines.push({
        kind: 'hip',
        points: [uvLocal(geometry, end === 'end' ? geometry.uMax : geometry.uMin, geometry.vMin), ridgePoint],
      })
      lines.push({
        kind: 'hip',
        points: [uvLocal(geometry, end === 'end' ? geometry.uMax : geometry.uMin, geometry.vMax), ridgePoint],
      })
    }
  }
  lines.push(...joined.valleys)
  return {
    polygons,
    ridges,
    lines,
    notes: joined.notes,
    joins: joined.joins,
    carves: joined.carves,
  }
}

/**
 * Spart eine Kehle (Plan-Dreieck) aus der Schrägfläche eines Nachbarteils aus.
 * Die Planpunkte werden dabei in das gestreckte ``polygon_local``-System der
 * Fläche umgerechnet (First bleibt liegen, die Höhe wird um 1/cos gestreckt).
 */
export function carveValleyFromPlan(part, surface, baseA, baseB, apex) {
  const local = normalizeLocalPolygon(part?.polygon_local)
  if (local.length < 3 || !surface?.polygon_local) return null
  const geometry = roofGeometry(local, part || {})
  const cosPitch = Math.max(Math.cos(geometry.pitch * DEG), 0.08)
  const mapPoint = (point) => {
    const u = point[0] * geometry.ux + point[1] * geometry.uy
    const v = point[0] * geometry.vx + point[1] * geometry.vy
    const stretchedV = geometry.vR + (v - geometry.vR) / cosPitch
    return [
      u * geometry.ux + stretchedV * geometry.vx,
      u * geometry.uy + stretchedV * geometry.vy,
    ]
  }
  return carveValley(
    surface.polygon_local,
    mapPoint(baseA),
    mapPoint(baseB),
    mapPoint(apex),
  )
}

/** Draufsicht, Linien und Hinweise für ein einzelnes Dach. */
export function roofPlanGeometry(polygon, roof = {}) {
  const points = (polygon || []).filter((point) => Array.isArray(point) && point.length >= 2)
  if (points.length < 3) {
    return { polygons: {}, ridges: [], lines: [], notes: [], joins: [] }
  }
  const center = polygonCentroid(points)
  const local = points.map((point) => {
    const xy = latLonToXY(point[0], point[1], center.lat, center.lon)
    return [xy.x, xy.y]
  })
  return planGeometryFromEntries([{ roof, local, idPrefix: 'roof_' }])
}

export function roofPlanPolygons(polygon, roof = {}) {
  return roofPlanGeometry(polygon, roof).polygons
}

export function roofPlanLines(polygon, roof = {}) {
  const details = roofPlanGeometry(polygon, roof)
  return { ridges: details.ridges, lines: details.lines, notes: details.notes }
}

/** Draufsicht, Linien und Hinweise für alle Dachteile. */
export function roofPlanGeometryForParts(parts = []) {
  return planGeometryFromEntries((parts || []).map((part, index) => ({
    roof: part || {},
    local: part?.polygon_local,
    idPrefix: `roof_part${index + 1}_`,
  })))
}

/** Draufsicht-Polygone aller Dachteile, Schlüssel = Flächen-ID. */
export function roofPlanPolygonsForParts(parts = []) {
  return roofPlanGeometryForParts(parts).polygons
}

export function roofPlanLinesForParts(parts = []) {
  const details = roofPlanGeometryForParts(parts)
  return { ridges: details.ridges, lines: details.lines, notes: details.notes }
}

// Luftbild unter der Planer-Draufsicht (06.12.26).
//
// Die Draufsicht rechnet in Metern um den Hausmittelpunkt (latLonToXY) und
// projiziert sie mit planViewLayout in SVG-Einheiten.  Hier werden die
// Web-Mercator-Kacheln (über den SolarSicht-Kachel-Proxy) berechnet, die
// diesen Ausschnitt abdecken, und in dieselben SVG-Einheiten gelegt.

import { latLonToXY, xyToLatLon } from './plannerGeometry.js'

export const AERIAL_LAYERS = {
  ortho_at: {
    label: 'basemap.at',
    proxy: 'api/tiles/ortho_at/{z}/{x}/{y}',
    direct: 'https://mapsneu.wien.gv.at/basemap/bmaporthofoto30cm/normal/google3857/{z}/{y}/{x}.jpeg',
    attribution: 'Luftbild: basemap.at',
  },
  ortho_world: {
    label: 'Esri',
    proxy: 'api/tiles/ortho_world/{z}/{x}/{y}',
    direct: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Luftbild: Esri, Maxar, Earthstar Geographics',
  },
}

/** basemap.at nur in Österreich (grobe Hülle), sonst Esri weltweit. */
export function aerialLayerFor(lat, lon) {
  const inAustria = lat >= 46.3 && lat <= 49.1 && lon >= 9.5 && lon <= 17.2
  return inAustria ? 'ortho_at' : 'ortho_world'
}

function lonToTileX(lon, z) {
  return ((lon + 180) / 360) * 2 ** z
}

function latToTileY(lat, z) {
  const rad = (lat * Math.PI) / 180
  return ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * 2 ** z
}

function tileXToLon(x, z) {
  return (x / 2 ** z) * 360 - 180
}

function tileYToLat(y, z) {
  const n = Math.PI - (2 * Math.PI * y) / 2 ** z
  return (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)))
}

/**
 * Kacheln für eine Draufsicht.
 *
 * @param {object} plan     housePlan ({ width, height, scale, sx, sy })
 * @param {object} center   { lat, lon } – Ursprung der Meter-Koordinaten
 * @param {object} options  { zoom = 19, layer, direct = false }
 * @returns {{ images: Array<{key, href, x, y, width, height}>, attribution: string, layer: string }}
 */
export function aerialTilesForPlan(plan, center, options = {}) {
  if (!plan || !center || !Number.isFinite(center.lat) || !Number.isFinite(center.lon)) {
    return { images: [], attribution: '', layer: '' }
  }
  const zoom = options.zoom ?? 19
  const layer = options.layer || aerialLayerFor(center.lat, center.lon)
  const def = AERIAL_LAYERS[layer] || AERIAL_LAYERS.ortho_world
  const template = options.direct ? def.direct : def.proxy

  // SVG-Ecken -> Meter -> Grad (Umkehr von sx/sy über zwei Stützpunkte).
  const x0 = plan.sx(0)
  const y0 = plan.sy(0)
  const toMeters = (px, py) => ({
    x: (px - x0) / plan.scale,
    y: -(py - y0) / plan.scale,
  })
  const corners = [
    toMeters(0, 0),
    toMeters(plan.width, plan.height),
  ].map(({ x, y }) => xyToLatLon(x, y, center.lat, center.lon))
  const lats = corners.map((c) => c.lat ?? c[0])
  const lons = corners.map((c) => c.lon ?? c[1])
  const north = Math.max(...lats)
  const south = Math.min(...lats)
  const west = Math.min(...lons)
  const east = Math.max(...lons)

  const tx0 = Math.floor(lonToTileX(west, zoom))
  const tx1 = Math.floor(lonToTileX(east, zoom))
  const ty0 = Math.floor(latToTileY(north, zoom))
  const ty1 = Math.floor(latToTileY(south, zoom))
  const images = []
  // Sicherheitsgrenze: eine Draufsicht braucht typischerweise 4–12 Kacheln.
  if ((tx1 - tx0 + 1) * (ty1 - ty0 + 1) > 64) return { images, attribution: def.attribution, layer }
  for (let tx = tx0; tx <= tx1; tx += 1) {
    for (let ty = ty0; ty <= ty1; ty += 1) {
      const nw = latLonToXY(tileYToLat(ty, zoom), tileXToLon(tx, zoom), center.lat, center.lon)
      const se = latLonToXY(tileYToLat(ty + 1, zoom), tileXToLon(tx + 1, zoom), center.lat, center.lon)
      const left = plan.sx(nw.x)
      const top = plan.sy(nw.y)
      images.push({
        key: `${layer}-${zoom}-${tx}-${ty}`,
        href: template.replace('{z}', zoom).replace('{x}', tx).replace('{y}', ty),
        x: left,
        y: top,
        // +0,5 gegen Haarlinien zwischen den Kacheln
        width: plan.sx(se.x) - left + 0.5,
        height: plan.sy(se.y) - top + 0.5,
      })
    }
  }
  return { images, attribution: def.attribution, layer }
}

/**
 * Umkehrung einer (affinen) Flächen-Projektion: SVG-Punkt -> Flächenkoordinate.
 * ``project(u, v)`` liefert [px, py]; aus drei Stützpunkten wird die affine
 * Abbildung bestimmt und invertiert.
 */
export function invertProjector(project) {
  const [ox, oy] = project(0, 0)
  const [ux, uy] = project(1, 0)
  const [vx, vy] = project(0, 1)
  const a = ux - ox
  const b = vx - ox
  const c = uy - oy
  const d = vy - oy
  const det = a * d - b * c
  if (!Number.isFinite(det) || Math.abs(det) < 1e-12) return null
  return (px, py) => {
    const dx = px - ox
    const dy = py - oy
    return [(d * dx - b * dy) / det, (-c * dx + a * dy) / det]
  }
}

/** Punkt-in-Polygon (Strahlverfahren) für [[x, y], …]. */
export function pointInPolygon(point, polygon) {
  const [x, y] = point
  let inside = false
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i, i += 1) {
    const [xi, yi] = polygon[i]
    const [xj, yj] = polygon[j]
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-12) + xi) {
      inside = !inside
    }
  }
  return inside
}

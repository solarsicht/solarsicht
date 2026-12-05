/**
 * Anlagen-Planer: Normalisierung, lokale Vorschau, Mock-Daten und
 * Hindernis-Zusammenführung. Reine Funktionen, damit der Dialog schlank
 * bleibt und der Mock-Modus ohne Backend funktioniert.
 */

import { deepClone, uid } from './utils.js'
import {
  normalizeModuleData,
  normalizeStringInput,
  suggestLayout,
  vocColdVoltage,
} from './stringCheck.js'
import {
  DEFAULT_EDGE_MARGIN_M,
  DEFAULT_OBSTACLE_MARGIN_M,
  MAX_FREE_MODULES,
  autoGrid,
  buildRoofPartSurfaces,
  buildRoofSurfaces,
  carveValleyFromPlan,
  centeredRectangle,
  clampNumber,
  elevationAngle,
  latLonToXY,
  minAzimuthRange,
  moduleGrid,
  pointSegmentDistance,
  polygonCentroid,
  polygonDimensions,
  rectanglePolygon,
  ridgeOffsetV,
  roofPlanGeometryForParts,
  roundTo,
  wrapAzimuth,
  xyToLatLon,
} from './plannerGeometry.js'

export const MODULE_TEMPLATES = [
  {
    id: 'module_austa_410',
    name: 'Austa AU410-27V-MH',
    wp: 410,
    width_m: 1.134,
    height_m: 1.722,
    voc_v: 37.45,
    vmp_v: 31.46,
    isc_a: 13.85,
    imp_a: 13.04,
    tc_voc_pct_per_k: -0.28,
    tc_isc_pct_per_k: 0.05,
    tc_pmax_pct_per_k: -0.35,
    max_system_voltage_v: 1500,
  },
  {
    id: 'module_410',
    name: '410 Wp · typisch, bitte Datenblatt prüfen',
    wp: 410,
    width_m: 1.13,
    height_m: 1.72,
    voc_v: 37.0,
    vmp_v: 31.0,
    isc_a: 14.0,
    imp_a: 13.3,
    tc_voc_pct_per_k: -0.28,
    tc_isc_pct_per_k: 0.05,
    tc_pmax_pct_per_k: -0.35,
    max_system_voltage_v: 1000,
  },
  {
    id: 'module_450',
    name: '450 Wp · typisch, bitte Datenblatt prüfen',
    wp: 450,
    width_m: 1.13,
    height_m: 1.9,
    voc_v: 41.0,
    vmp_v: 34.4,
    isc_a: 14.0,
    imp_a: 13.1,
    tc_voc_pct_per_k: -0.28,
    tc_isc_pct_per_k: 0.05,
    tc_pmax_pct_per_k: -0.35,
    max_system_voltage_v: 1000,
  },
]

export const ROOF_TYPES = [
  { value: 'gable', label: 'Satteldach', hint: 'Zwei schräge Flächen, First in der Mitte' },
  { value: 'hip', label: 'Walmdach', hint: 'Vier Flächen, an den Enden abgeschrägt' },
  { value: 'shed', label: 'Pultdach', hint: 'Eine durchgehende schräge Fläche' },
  { value: 'flat', label: 'Flachdach', hint: 'Aufständerung – Ausrichtung frei wählbar' },
]

export function defaultPlanner() {
  return {
    own_building: { osm_id: null, polygon: null },
    roof: { type: 'gable', ridge_azimuth: 90, pitch_deg: 35, eave_height_m: 3.5 },
    roof_parts: [],
    surfaces: [],
    module_types: deepClone(MODULE_TEMPLATES),
    neighbors: [],
    module_type_id: MODULE_TEMPLATES[0]?.id || null,
    design_max_voltage_v: null,
    inverter_id: null,
    inverter_template_id: null,
    sizing_target: null,
  }
}

export function normalizeSizingTarget(raw) {
  if (!raw || typeof raw !== 'object') return null
  const pvKwp = Number(raw.pv_kwp)
  const batteryKwh = Number(raw.battery_kwh)
  if (!Number.isFinite(pvKwp) && !Number.isFinite(batteryKwh)) return null
  return {
    pv_kwp: Number.isFinite(pvKwp) ? Math.max(0, pvKwp) : 0,
    battery_kwh: Number.isFinite(batteryKwh) ? Math.max(0, batteryKwh) : 0,
    variant: String(raw.variant || 'economics'),
    source: raw.source ? String(raw.source) : null,
    preferred_surface_ids: Array.isArray(raw.preferred_surface_ids)
      ? raw.preferred_surface_ids.map(String)
      : [],
    max_kwp: Number.isFinite(Number(raw.max_kwp)) ? Number(raw.max_kwp) : null,
    created_at: raw.created_at ? String(raw.created_at) : null,
  }
}

const SURFACE_COMPASS = [
  'Nord', 'Nordost', 'Ost', 'Südost', 'Süd', 'Südwest', 'West', 'Nordwest',
]
const AUTO_NAME_RE = /^(Dach|Wand|Freifläche) (Nord|Nordost|Ost|Südost|Süd|Südwest|West|Nordwest)( \(\d+°\))?( \d+)?$/
const LEGACY_AUTO_NAME_RE = /^(Dachfläche|Walmfläche|Pultfläche|Aufständerung|Fläche)( \d+)?$/

export function surfaceSectorName(azimuth) {
  return SURFACE_COMPASS[Math.round(wrapAzimuth(azimuth) / 45) % 8]
}

export function isAutoSurfaceName(name) {
  const text = String(name || '').trim()
  if (!text) return true
  return AUTO_NAME_RE.test(text) || LEGACY_AUTO_NAME_RE.test(text)
}

export function autoSurfaceName(azimuth, kind = 'roof', taken = new Set()) {
  const prefix = kind === 'wall' ? 'Wand' : kind === 'ground' ? 'Freifläche' : 'Dach'
  const base = `${prefix} ${surfaceSectorName(azimuth)} (${Math.round(wrapAzimuth(azimuth))}°)`
  let name = base
  let counter = 2
  while (taken.has(name)) {
    name = `${base} ${counter}`
    counter += 1
  }
  return name
}

/** Eindeutige Namen aus der Ausrichtung; von Hand vergebene bleiben stehen. */
export function assignAutoSurfaceNames(planner) {
  const surfaces = planner?.surfaces || []
  const taken = new Set(
    surfaces
      .map((surface) => surface.name)
      .filter((name) => name && !isAutoSurfaceName(name)),
  )
  for (const surface of surfaces) {
    if (isAutoSurfaceName(surface.name)) {
      surface.name = autoSurfaceName(surface.azimuth, surface.kind, taken)
    }
    taken.add(surface.name)
  }
  return planner
}

function asNumber(value, fallback = 0) {
  const number = Number(value)
  return Number.isFinite(number) ? number : fallback
}

function optionalNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function optionalHipDepth(value) {
  const number = optionalNumber(value)
  return number === null ? null : roundTo(clampNumber(number, 0, 50), 2)
}

function normalizeRoofEnd(value) {
  return ['hip', 'gable', 'joined'].includes(value) ? value : null
}

function normalizePolygon(raw, geodetic = false) {
  if (!Array.isArray(raw)) return null
  const points = raw
    .filter((point) => Array.isArray(point) && point.length >= 2)
    .map((point) => [asNumber(point[0]), asNumber(point[1])])
  if (points.length < 3) return null
  if (geodetic) {
    if (points.some(([lat, lon]) => Math.abs(lat) > 90 || Math.abs(lon) > 180)) return null
    return points
  }
  return points
}

export function normalizeModuleType(raw, index = 1) {
  const source = raw || {}
  return {
    id: String(source.id || uid('module')),
    name: String(source.name || `Modultyp ${index}`),
    wp: Math.max(1, asNumber(source.wp, 410)),
    width_m: Math.max(0.1, asNumber(source.width_m, 1.13)),
    height_m: Math.max(0.1, asNumber(source.height_m, 1.72)),
    voc_v: optionalNumber(source.voc_v),
    vmp_v: optionalNumber(source.vmp_v),
    isc_a: optionalNumber(source.isc_a),
    imp_a: optionalNumber(source.imp_a),
    tc_voc_pct_per_k: optionalNumber(source.tc_voc_pct_per_k) ?? -0.28,
    tc_isc_pct_per_k: optionalNumber(source.tc_isc_pct_per_k) ?? 0.05,
    tc_pmax_pct_per_k: optionalNumber(source.tc_pmax_pct_per_k) ?? -0.35,
    tc_vmp_pct_per_k: optionalNumber(source.tc_vmp_pct_per_k),
    max_system_voltage_v: Math.max(1, optionalNumber(source.max_system_voltage_v) ?? 1000),
  }
}

export function normalizeExcludedCells(raw, rows, cols) {
  if (!Array.isArray(raw)) return []
  const limitRows = Math.max(0, Math.round(Number(rows) || 0))
  const limitCols = Math.max(0, Math.round(Number(cols) || 0))
  if (limitRows <= 0 || limitCols <= 0) return []
  const seen = new Set()
  const result = []
  for (const entry of raw) {
    if (!Array.isArray(entry) || entry.length < 2) continue
    const row = Math.trunc(Number(entry[0]))
    const col = Math.trunc(Number(entry[1]))
    if (!Number.isFinite(row) || !Number.isFinite(col)) continue
    if (row < 0 || col < 0 || row >= limitRows || col >= limitCols) continue
    const key = `${row}:${col}`
    if (seen.has(key)) continue
    seen.add(key)
    result.push([row, col])
  }
  return result
}

export function normalizeRoofObstacle(raw, index = 1) {
  const source = raw || {}
  const kind = ['skylight', 'chimney', 'vent', 'other'].includes(source.kind)
    ? source.kind
    : 'other'
  return {
    id: String(source.id || uid('obstacle')),
    kind,
    label: source.label ? String(source.label) : null,
    x_m: roundTo(clampNumber(asNumber(source.x_m, 0), -1000, 1000), 2),
    y_m: roundTo(clampNumber(asNumber(source.y_m, 0), -1000, 1000), 2),
    width_m: roundTo(clampNumber(Math.abs(asNumber(source.width_m, 0.5)), 0.05, 50), 2),
    height_m: roundTo(clampNumber(Math.abs(asNumber(source.height_m, 0.5)), 0.05, 50), 2),
    margin_m: roundTo(clampNumber(asNumber(source.margin_m, DEFAULT_OBSTACLE_MARGIN_M), 0, 10), 2),
    // Lotrechte Höhe über Dach; null/0 = flach (kein Schatten). Alte Daten
    // ohne Feld bleiben null und laden unverändert.
    height_above_roof_m: source.height_above_roof_m === null
      || source.height_above_roof_m === undefined
      || source.height_above_roof_m === ''
      ? null
      : roundTo(clampNumber(asNumber(source.height_above_roof_m, 0), 0, 10), 2),
  }
}

export function normalizeFreeModule(raw, index = 1) {
  const source = raw || {}
  return {
    id: String(source.id || uid('free')),
    x_m: roundTo(clampNumber(asNumber(source.x_m, 0), -200, 200), 2),
    y_m: roundTo(clampNumber(asNumber(source.y_m, 0), -200, 200), 2),
    orientation: source.orientation === 'landscape' ? 'landscape' : 'portrait',
  }
}

function normalizeFreeModules(raw) {
  if (!Array.isArray(raw)) return []
  const seen = new Set()
  const result = []
  for (const entry of raw.slice(0, MAX_FREE_MODULES)) {
    const module = normalizeFreeModule(entry)
    if (seen.has(module.id)) {
      module.id = uid('free')
    }
    seen.add(module.id)
    result.push(module)
  }
  return result
}

export function normalizeRoofPart(raw, index = 1) {
  const source = raw || {}
  const polygon = normalizePolygon(source.polygon_local)
  if (!polygon || polygon.length < 3) return null
  return {
    id: String(source.id || `roof_part_${index}`),
    name: String(source.name || `Dachteil ${index}`),
    polygon_local: polygon,
    type: ['gable', 'hip', 'shed', 'flat'].includes(source.type) ? source.type : 'gable',
    ridge_azimuth: roundTo(wrapAzimuth(source.ridge_azimuth ?? 90), 1),
    pitch_deg: roundTo(clampNumber(source.pitch_deg ?? 35, 0, 90), 1),
    eave_height_m: roundTo(clampNumber(source.eave_height_m ?? 3.5, 0, 50), 1),
    ridge_offset_m: roundTo(clampNumber(source.ridge_offset_m ?? 0, -50, 50), 1),
    hip_depth_start_m: optionalHipDepth(source.hip_depth_start_m),
    hip_depth_end_m: optionalHipDepth(source.hip_depth_end_m),
    end_start: normalizeRoofEnd(source.end_start),
    end_end: normalizeRoofEnd(source.end_end),
    flat_mount: source?.flat_mount === 'eastwest' ? 'eastwest' : 'south',
    flat_azimuth: source?.flat_azimuth === null || source?.flat_azimuth === undefined ? null : roundTo(wrapAzimuth(source.flat_azimuth), 1),
    flat_tilt_deg: source?.flat_tilt_deg === null || source?.flat_tilt_deg === undefined ? null : roundTo(clampNumber(source.flat_tilt_deg, 0, 60), 1),
  }
}

/**
 * Normalisiert die optionale, gespeicherte Modul→String-Zuordnung.
 * Unterstützt das aktuelle Objektformat ``{modules, mppt_id, input_index}``
 * und das ältere reine Listenformat ``["cell:0:0", ...]``.
 * Doppelte Modul-Schlüssel werden nur dem ersten String zugeordnet.
 */
export function normalizeStringModules(raw) {
  if (!Array.isArray(raw)) return []
  const seen = new Set()
  const result = []
  for (const entry of raw.slice(0, 20)) {
    const source = Array.isArray(entry) ? { modules: entry } : (entry || {})
    const keys = Array.isArray(source.modules)
      ? source.modules
      : (Array.isArray(source.module_keys) ? source.module_keys : [])
    const modules = []
    for (const key of keys.slice(0, 400)) {
      const text = String(key ?? '').trim()
      if (!text || seen.has(text)) continue
      seen.add(text)
      modules.push(text)
    }
    if (!modules.length) continue
    const inputIndex = Number(source.input_index)
    result.push({
      modules,
      mppt_id: source.mppt_id ? String(source.mppt_id) : null,
      input_index: Number.isFinite(inputIndex) && inputIndex >= 1
        ? Math.min(8, Math.round(inputIndex))
        : null,
    })
  }
  return result
}

export function normalizeSurface(raw, index = 1, planner = null) {
  const source = raw || {}
  const kind = ['roof', 'wall', 'ground'].includes(source.kind) ? source.kind : 'roof'
  const rows = Math.max(0, Math.min(200, Math.round(asNumber(source.rows, 0))))
  const cols = Math.max(0, Math.min(200, Math.round(asNumber(source.cols, 0))))
  return {
    id: String(source.id || uid('surface')),
    name: String(source.name || `Fläche ${index}`),
    kind,
    azimuth: roundTo(wrapAzimuth(source.azimuth ?? 180), 1),
    tilt: roundTo(clampNumber(source.tilt ?? 35, 0, 90), 1),
    polygon_local: normalizePolygon(source.polygon_local),
    module_type_id: source.module_type_id ? String(source.module_type_id) : null,
    rows,
    cols,
    orientation: source.orientation === 'landscape' ? 'landscape' : 'portrait',
    mppt_id: source.mppt_id ? String(source.mppt_id) : null,
    string_count: Number.isFinite(Number(source.string_count)) && Number(source.string_count) >= 1
      ? Math.min(20, Math.round(Number(source.string_count)))
      : null,
    string_modules: normalizeStringModules(source.string_modules),
    grid_offset_x_m: roundTo(clampNumber(
      asNumber(source.grid_offset_x_m, 0), -50, 50,
    ), 2),
    grid_offset_y_m: roundTo(clampNumber(
      asNumber(source.grid_offset_y_m, 0), -50, 50,
    ), 2),
    edge_margin_m: roundTo(clampNumber(
      asNumber(source.edge_margin_m, DEFAULT_EDGE_MARGIN_M), 0, 10,
    ), 2),
    excluded_cells: normalizeExcludedCells(source.excluded_cells, rows, cols),
    roof_obstacles: (Array.isArray(source.roof_obstacles) ? source.roof_obstacles : [])
      .map((item, obstacleIndex) => normalizeRoofObstacle(item, obstacleIndex + 1)),
    free_modules: normalizeFreeModules(source.free_modules),
    ...(['south', 'eastwest'].includes(source.mount) ? {
      mount: source.mount,
      rack_limit_angle_deg: source.rack_limit_angle_deg === null || source.rack_limit_angle_deg === undefined
        ? null : roundTo(clampNumber(asNumber(source.rack_limit_angle_deg, 17), 5, 60), 1),
      rack_aisle_m: source.rack_aisle_m === null || source.rack_aisle_m === undefined
        ? null : roundTo(clampNumber(asNumber(source.rack_aisle_m, 0), 0, 5), 2),
    } : {}),
  }
}

export function normalizeNeighbor(raw, planner = null) {
  const source = raw || {}
  const kind = ['building', 'tree', 'wood'].includes(source.kind) ? source.kind : 'building'
  return {
    osm_id: source.osm_id ? String(source.osm_id) : null,
    height_m: source.height_m === null || source.height_m === undefined
      ? null
      : Math.max(0, Math.min(300, asNumber(source.height_m, 0))),
    roof_height_m: source.roof_height_m === null || source.roof_height_m === undefined
      ? null
      : Math.max(0, Math.min(100, asNumber(source.roof_height_m, 0))),
    obstacle_target: source.obstacle_target ? String(source.obstacle_target) : 'global',
    kind,
    polygon: normalizePolygon(source.polygon, true),
    lat: source.lat === null || source.lat === undefined ? null : asNumber(source.lat),
    lon: source.lon === null || source.lon === undefined ? null : asNumber(source.lon),
    name: source.name ? String(source.name) : null,
  }
}

export function normalizePlanner(raw) {
  const source = raw && typeof raw === 'object' ? raw : {}
  const mpptIds = new Set(
    (source.__mppt_ids || []).map(String),
  )
  const inverterIds = new Set(
    (source.__inverter_ids || []).map(String),
  )
  const planner = {
    own_building: {
      osm_id: source.own_building?.osm_id ? String(source.own_building.osm_id) : null,
      polygon: normalizePolygon(source.own_building?.polygon, true),
    },
    roof: {
      type: ['gable', 'hip', 'shed', 'flat'].includes(source.roof?.type) ? source.roof.type : 'gable',
      ridge_azimuth: roundTo(wrapAzimuth(source.roof?.ridge_azimuth ?? 90), 1),
      pitch_deg: roundTo(clampNumber(source.roof?.pitch_deg ?? 35, 0, 90), 1),
      eave_height_m: roundTo(clampNumber(source.roof?.eave_height_m ?? 3.5, 0, 50), 1),
      ridge_offset_m: roundTo(clampNumber(source.roof?.ridge_offset_m ?? 0, -50, 50), 1),
      hip_depth_start_m: optionalHipDepth(source.roof?.hip_depth_start_m),
      hip_depth_end_m: optionalHipDepth(source.roof?.hip_depth_end_m),
      end_start: normalizeRoofEnd(source.roof?.end_start),
      end_end: normalizeRoofEnd(source.roof?.end_end),
      flat_mount: source.roof?.flat_mount === 'eastwest' ? 'eastwest' : 'south',
      flat_azimuth: source.roof?.flat_azimuth === null || source.roof?.flat_azimuth === undefined ? null : roundTo(wrapAzimuth(source.roof.flat_azimuth), 1),
      flat_tilt_deg: source.roof?.flat_tilt_deg === null || source.roof?.flat_tilt_deg === undefined ? null : roundTo(clampNumber(source.roof.flat_tilt_deg, 0, 60), 1),
    },
    roof_parts: [],
    surfaces: [],
    module_types: [],
    neighbors: [],
    module_type_id: source.module_type_id ? String(source.module_type_id) : null,
    design_max_voltage_v: optionalNumber(source.design_max_voltage_v),
    inverter_id: source.inverter_id ? String(source.inverter_id) : null,
    inverter_template_id: source.inverter_template_id
      ? String(source.inverter_template_id)
      : null,
    sizing_target: normalizeSizingTarget(source.sizing_target),
  }
  const modules = Array.isArray(source.module_types) && source.module_types.length
    ? source.module_types
    : MODULE_TEMPLATES
  planner.module_types = modules.map((item, index) => normalizeModuleType(item, index + 1))
  if (planner.inverter_id && inverterIds.size && !inverterIds.has(planner.inverter_id)) {
    planner.inverter_id = null
  }
  const moduleIds = new Set(planner.module_types.map((item) => item.id))
  if (planner.module_type_id && !moduleIds.has(planner.module_type_id)) {
    planner.module_type_id = null
  }
  if (!planner.module_type_id) planner.module_type_id = planner.module_types[0]?.id || null
  const partIds = new Set()
  planner.roof_parts = (Array.isArray(source.roof_parts) ? source.roof_parts : [])
    .map((item, index) => normalizeRoofPart(item, index + 1))
    .filter((part) => {
      if (!part || partIds.has(part.id)) return false
      partIds.add(part.id)
      return true
    })
  planner.surfaces = (Array.isArray(source.surfaces) ? source.surfaces : [])
    .map((item, index) => normalizeSurface(item, index + 1, planner))
    .map((surface) => ({
      ...surface,
      module_type_id: moduleIds.has(surface.module_type_id) ? surface.module_type_id : null,
      mppt_id: mpptIds.size && !mpptIds.has(surface.mppt_id) ? null : surface.mppt_id,
    }))
  planner.neighbors = (Array.isArray(source.neighbors) ? source.neighbors : [])
    .map((item) => normalizeNeighbor(item, planner))
    .map((neighbor) => ({
      ...neighbor,
      obstacle_target: mpptIds.size && neighbor.obstacle_target !== 'global'
        && !mpptIds.has(neighbor.obstacle_target)
        ? 'global'
        : neighbor.obstacle_target,
    }))
  assignAutoSurfaceNames(planner)
  return planner
}

export function plannerFromSite(site) {
  const mpptIds = (site?.inverters || []).flatMap((inverter) =>
    (inverter.mppts || []).map((mppt) => mppt.id))
  const inverterIds = (site?.inverters || []).map((inverter) => inverter.id)
  const raw = {
    ...(site?.planner || {}),
    __mppt_ids: mpptIds,
    __inverter_ids: inverterIds,
  }
  return normalizePlanner(raw)
}

export function moduleTypeById(planner, id) {
  return (planner?.module_types || []).find((item) => item.id === id) || null
}

/** 0-basierter Dachteil-Index einer Fläche, -1 für Einzelflächen. */
export function surfacePartIndex(planner, surface) {
  const match = /^roof_part(\d+)_/.exec(String(surface?.id || ''))
  if (!match) return -1
  const index = Number(match[1]) - 1
  return index >= 0 && index < (planner?.roof_parts || []).length ? index : -1
}

export function roofPartForSurface(planner, surface) {
  const index = surfacePartIndex(planner, surface)
  return index >= 0 ? planner.roof_parts[index] : null
}

/** Grundrisse der *anderen* Dachteile (für die Kehl-Vereinfachung). */
export function otherRoofPartPolygons(planner, surface) {
  const index = surfacePartIndex(planner, surface)
  if (index < 0) return []
  return (planner?.roof_parts || [])
    .filter((_part, partIndex) => partIndex !== index)
    .map((part) => part?.polygon_local)
    .filter((polygon) => Array.isArray(polygon) && polygon.length >= 3)
}

export function surfaceModuleGrid(planner, surface) {
  const moduleType = moduleTypeById(planner, surface?.module_type_id)
  const excludePolygons = otherRoofPartPolygons(planner, surface)
  return moduleGrid(surface, moduleType, excludePolygons.length ? { excludePolygons } : {})
}

export function plannerTotals(planner) {
  let count = 0
  let kwp = 0
  for (const surface of planner?.surfaces || []) {
    const grid = surfaceModuleGrid(planner, surface)
    count += grid.count
    kwp += grid.kwp
  }
  return { count, kwp: roundTo(kwp, 2) }
}

function cleanGeneratedSurface(surface) {
  const { adjustable: _adjustable, width_m: _width, height_m: _height, ...clean } = surface
  return clean
}

/**
 * Erzeugt die Dachflächen aus Polygon + Dachform. Vorhandene Einstellungen
 * (Module, Reihen/Spalten, MPPT) bleiben über die stabile ID erhalten.
 * Sind ``roof_parts`` gesetzt, wird jedes Teil einzeln gebaut (mit
 * Teil-Präfix in der Flächen-ID).
 */
export function rebuildRoofSurfaces(planner, polygon, moduleType) {
  const parts = Array.isArray(planner.roof_parts) ? planner.roof_parts : []
  if (parts.length) {
    const existingRoof = planner.surfaces.filter(
      (surface) => surface.kind === 'roof' && /^roof_part\d+_/.test(String(surface.id)),
    )
    // Die Kehl-Verlängerung hängt vom Nachbarteil ab (gleiche Neigung und
    // Traufhöhe). Dieselbe Erkennung steuert Draufsicht und polygon_local.
    const plan = roofPlanGeometryForParts(parts)
    const generated = []
    parts.forEach((part, index) => {
      const prefix = `roof_part${index + 1}_`
      const existing = existingRoof.filter((surface) => String(surface.id).startsWith(prefix))
      const join = plan.joins?.[index] || {}
      generated.push(...buildRoofPartSurfaces(
        part,
        moduleType,
        existing,
        false,
        prefix,
        { joinStart: Boolean(join.start), joinEnd: Boolean(join.end) },
      ))
    })
    // Die Kehle wird auch aus der Schrägfläche des Nachbarteils entfernt,
    // damit dort keine Module liegen (die Draufsicht ist nur die Projektion).
    if (plan.carves?.length) {
      const byId = new Map(generated.map((surface) => [surface.id, surface]))
      for (const carve of plan.carves) {
        const surface = byId.get(carve.surfaceId)
        const part = parts[carve.partIndex]
        if (!surface || !part) continue
        const carved = carveValleyFromPlan(part, surface, carve.baseA, carve.baseB, carve.apex)
        if (carved) surface.polygon_local = carved
      }
    }
    const free = planner.surfaces.filter(
      (surface) => !/^roof_(part\d+_)?/.test(String(surface.id)),
    )
    planner.surfaces = [...generated.map(cleanGeneratedSurface), ...free]
  } else {
    const generated = buildRoofSurfaces(
      polygon,
      planner.roof,
      moduleType,
      planner.surfaces.filter(
        (surface) => surface.kind === 'roof'
          && String(surface.id).startsWith('roof_')
          && !/^roof_part\d+_/.test(String(surface.id)),
      ),
    )
    const free = planner.surfaces.filter(
      (surface) => !String(surface.id).startsWith('roof_'),
    )
    planner.surfaces = [...generated.map(cleanGeneratedSurface), ...free]
  }
  assignAutoSurfaceNames(planner)
  return planner
}

/**
 * Setzt die Dachform gezielt für einen Dachteil (oder fürs ganze Dach, wenn
 * ``partIndex`` negativ ist). So ändert ein Klick auf eine Dachtyp-Kachel nur
 * das ausgewählte Teil – nicht die anderen Teile und nicht das Hausdach.
 */
export function setRoofTypeForPart(planner, partIndex, type) {
  if (!planner || !['gable', 'hip', 'shed', 'flat'].includes(type)) return planner
  const parts = Array.isArray(planner.roof_parts) ? planner.roof_parts : []
  const index = Number(partIndex)
  if (Number.isInteger(index) && index >= 0 && index < parts.length) {
    parts[index].type = type
  } else if (planner.roof) {
    planner.roof.type = type
  }
  return planner
}

export function addFreeSurface(planner, { name, kind = 'ground', azimuth = 180, tilt = 90, width_m = 6, height_m = 2 } = {}) {
  const moduleType = moduleTypeById(planner, planner.module_type_id)
    || planner.module_types[0]
    || null
  const grid = autoGrid(width_m, height_m, moduleType)
  const surface = {
    id: uid('surface'),
    name: String(name || '').trim() || autoSurfaceName(azimuth, kind, new Set(
      (planner.surfaces || []).map((item) => item.name).filter(Boolean),
    )),
    kind: kind === 'wall' ? 'wall' : 'ground',
    azimuth: roundTo(wrapAzimuth(azimuth), 1),
    tilt: roundTo(clampNumber(tilt, 0, 90), 1),
    polygon_local: centeredRectangle(width_m, height_m),
    module_type_id: moduleType?.id || null,
    rows: grid.rows,
    cols: grid.cols,
    orientation: 'portrait',
    mppt_id: null,
    string_modules: [],
    grid_offset_x_m: 0,
    grid_offset_y_m: 0,
    edge_margin_m: DEFAULT_EDGE_MARGIN_M,
    excluded_cells: [],
    roof_obstacles: [],
    free_modules: [],
  }
  planner.surfaces.push(surface)
  assignAutoSurfaceNames(planner)
  return surface
}

export function surfaceOrientationKey(surface) {
  const azimuth = Math.round(wrapAzimuth(surface.azimuth) * 10) / 10
  const tilt = Math.round((Number(surface.tilt) || 0) * 10) / 10
  return `${azimuth}|${tilt}`
}

export function orientationLabel(azimuth) {
  const az = wrapAzimuth(azimuth)
  const names = ['Norden', 'Nordost', 'Osten', 'Südost', 'Süden', 'Südwest', 'Westen', 'Nordwest']
  return names[Math.round(az / 45) % 8]
}

/**
 * Vorschau für "Auf MPPT übertragen" – dieselbe Regel wie im Backend.
 */
export function plannerApplyPreview(planner, site, stringLayouts = null, inputsByMppt = null) {
  const warnings = []
  const rows = []
  const lookup = new Map()
  for (const inverter of site?.inverters || []) {
    for (const mppt of inverter.mppts || []) {
      lookup.set(mppt.id, { inverter, mppt })
    }
  }
  const grouped = new Map()
  const surfaceById = new Map()
  for (const surface of planner.surfaces || []) {
    surfaceById.set(surface.id, surface)
    if (!surface.mppt_id) continue
    const grid = surfaceModuleGrid(planner, surface)
    if (!surface.module_type_id) {
      warnings.push(`Fläche „${surface.name}“ hat keinen Modultyp – sie zählt mit 0 kWp.`)
    }
    if (!grouped.has(surface.mppt_id)) grouped.set(surface.mppt_id, [])
    grouped.get(surface.mppt_id).push({ surface, grid })
  }
  for (const [mpptId, planned] of Object.entries(inputsByMppt || {})) {
    if (grouped.get(mpptId)?.length) continue
    const linked = []
    for (const item of planned || []) {
      const surface = item?.surface_id ? surfaceById.get(item.surface_id) : null
      if (surface && !linked.some((entry) => entry.surface.id === surface.id)) {
        linked.push({ surface, grid: surfaceModuleGrid(planner, surface) })
      }
    }
    grouped.set(mpptId, linked)
  }
  for (const [mpptId, assigned] of grouped.entries()) {
    const entry = lookup.get(mpptId)
    if (!entry) {
      warnings.push(`Unbekannter MPPT in den Planer-Flächen: ${mpptId}`)
      continue
    }
    const { inverter, mppt } = entry
    const totalKwp = roundTo(assigned.reduce((sum, item) => sum + item.grid.kwp, 0), 3)
    const orientations = new Set(assigned.map((item) => surfaceOrientationKey(item.surface)))
    const uniform = orientations.size <= 1
    let afterAzimuth = null
    let afterTilt = null
    if (uniform && totalKwp > 0) {
      const weight = assigned.reduce((sum, item) => sum + item.grid.kwp, 0) || 1
      afterAzimuth = roundTo(
        assigned.reduce((sum, item) => sum + item.grid.kwp * Number(item.surface.azimuth), 0) / weight,
        2,
      )
      afterTilt = roundTo(
        assigned.reduce((sum, item) => sum + item.grid.kwp * Number(item.surface.tilt), 0) / weight,
        2,
      )
    } else if (!uniform) {
      warnings.push(
        `MPPT „${mppt.name}“ hat Flächen mit unterschiedlicher Ausrichtung – die Ausrichtung bleibt unverändert.`,
      )
    }
    if (totalKwp <= 0 && !inputsByMppt?.[mppt.id]) {
      warnings.push(
        `MPPT „${mppt.name}“ hat keine Module (Reihen × Spalten = 0) – die Leistung bleibt unverändert.`,
      )
    }

    // --- Verschaltungsvorschlag / manuelle Vorgabe -------------------
    const moduleCounts = new Map()
    for (const item of assigned) {
      const moduleType = moduleTypeById(planner, item.surface.module_type_id)
      if (!moduleType) continue
      const count = Math.max(0, Number(item.grid.count) || 0)
      moduleCounts.set(moduleType.id, (moduleCounts.get(moduleType.id) || 0) + count)
    }
    const totalModules = [...moduleCounts.values()].reduce((sum, count) => sum + count, 0)
    let moduleType = null
    if (moduleCounts.size) {
      const dominantId = [...moduleCounts.entries()]
        .sort((a, b) => b[1] - a[1])
        .map(([id]) => id)[0]
      moduleType = moduleTypeById(planner, dominantId)
      if (moduleCounts.size > 1) {
        warnings.push(
          `MPPT „${mppt.name}“ hat Flächen mit unterschiedlichen Modultypen – für die Verschaltung wird „${moduleType?.name || dominantId}“ verwendet.`,
        )
      }
    }
    let stringsInfo = null
    const rawInputs = inputsByMppt?.[mppt.id]
    if (Array.isArray(rawInputs)) {
      const plannedInputs = rawInputs.map((item, index) => normalizeStringInput(item, index + 1))
      const occupied = plannedInputs.filter((item) => item.modules > 0)
      const plannedModules = occupied.reduce((sum, item) => sum + item.modules, 0)
      const plannedKwp = roundTo(occupied.reduce((sum, item) => (
        sum + item.modules * Number(item.module_type.wp || 0) / 1000
      ), 0), 3)
      const distribution = occupied.map((item) => item.modules)
      const maxSeries = distribution.length ? Math.max(...distribution) : 0
      const firstModule = occupied[0]?.module_type
        || moduleType
        || normalizeModuleData(null)
      stringsInfo = {
        module_type: deepClone(firstModule),
        modules_per_string: maxSeries,
        strings_parallel: occupied.length,
        total_modules: plannedModules,
        kwp: plannedKwp,
        voc_cold_v: maxSeries
          ? vocColdVoltage(firstModule, maxSeries, site?.design_min_temp_c ?? -20)
          : null,
        source: 'manual',
        distribution,
        inputs: plannedInputs,
      }
      if (plannedModules !== totalModules && totalModules > 0) {
        warnings.push(
          `MPPT „${mppt.name}“: Die geplante Verschaltung hat ${plannedModules} Module, `
          + `auf den Flächen liegen ${totalModules}.`,
        )
      }
    } else if (moduleType && totalModules > 0) {
      const override = stringLayouts?.[mppt.id] || {}
      const overrideSeries = Math.max(0, Math.round(Number(override.modules_per_string) || 0))
      const overrideParallel = Math.max(0, Math.round(Number(override.strings_parallel) || 0))
      const suggestion = suggestLayout(
        totalModules,
        moduleType,
        {
          max_voltage_v: inverter.max_dc_voltage_v ?? planner.design_max_voltage_v,
          max_input_current_a: mppt.max_input_current_a ?? inverter.max_input_current_a,
          max_short_circuit_current_a: mppt.max_short_circuit_current_a
            ?? inverter.max_short_circuit_current_a,
          design_min_temp_c: site?.design_min_temp_c ?? -20,
          design_max_cell_temp_c: site?.design_max_cell_temp_c ?? 70,
        },
        mppt.input_count ?? inverter.inputs_per_mppt ?? 2,
      )
      let modulesPerString = 0
      let stringsParallel = 0
      let distribution = []
      let source = 'none'
      if (overrideSeries > 0 && overrideParallel > 0) {
        modulesPerString = overrideSeries
        stringsParallel = overrideParallel
        distribution = Array.from({ length: stringsParallel }, () => modulesPerString)
        source = 'manual'
      } else if (suggestion?.modules_per_string) {
        modulesPerString = suggestion.modules_per_string
        stringsParallel = suggestion.strings_parallel
        distribution = suggestion.distribution || []
        source = 'suggested'
        if (!suggestion.feasible && suggestion.hint) {
          warnings.push(`MPPT „${mppt.name}“: ${suggestion.hint}`)
        }
      }
      if (modulesPerString > 0 && stringsParallel > 0) {
        const layoutModules = distribution.length
          ? distribution.reduce((sum, value) => sum + value, 0)
          : modulesPerString * stringsParallel
        const inputs = distribution.map((count, index) => normalizeStringInput({
          id: `${mppt.id}_in_${index + 1}`,
          module_type: moduleType,
          modules: count,
          surface_id: null,
        }, index + 1))
        stringsInfo = {
          module_type: deepClone(moduleType),
          modules_per_string: modulesPerString,
          strings_parallel: stringsParallel,
          total_modules: layoutModules,
          kwp: roundTo(layoutModules * Number(moduleType.wp || 0) / 1000, 3),
          voc_cold_v: vocColdVoltage(moduleType, modulesPerString, site?.design_min_temp_c ?? -20),
          source,
          distribution,
          inputs,
          limited_by: suggestion?.limited_by || null,
          hint: suggestion?.hint || '',
        }
        if (layoutModules < totalModules) {
          warnings.push(
            `MPPT „${mppt.name}“: Die Verschaltung deckt nur ${layoutModules} von ${totalModules} Modulen ab.`,
          )
        } else if (layoutModules > totalModules) {
          warnings.push(
            `MPPT „${mppt.name}“: Die Verschaltung hat ${layoutModules} Plätze für ${totalModules} Module.`,
          )
        }
      }
    }

    const plannedPower = stringsInfo?.source === 'manual' && Array.isArray(rawInputs)
      ? stringsInfo.kwp
      : (totalKwp > 0 ? totalKwp : null)

    rows.push({
      mppt_id: mppt.id,
      name: mppt.name,
      inverter_id: inverter.id,
      inverter_name: inverter.name,
      surfaces: assigned.map((item) => ({
        id: item.surface.id,
        name: item.surface.name,
        kwp: roundTo(item.grid.kwp, 3),
        azimuth: item.surface.azimuth,
        tilt: item.surface.tilt,
      })),
      uniform_orientation: uniform,
      total_modules: totalModules,
      strings: stringsInfo,
      planned_inputs: Array.isArray(rawInputs)
        ? stringsInfo?.inputs || null
        : null,
      before: {
        power_kwp: Number(mppt.power_kwp),
        azimuth: Number(mppt.azimuth),
        tilt: Number(mppt.tilt),
      },
      after: {
        power_kwp: plannedPower,
        azimuth: afterAzimuth,
        tilt: afterTilt,
        strings: stringsInfo,
        inputs: Array.isArray(rawInputs) ? stringsInfo?.inputs || null : null,
      },
    })
  }
  rows.sort((a, b) => `${a.inverter_name}${a.name}`.localeCompare(`${b.inverter_name}${b.name}`))
  return { mppts: rows, warnings, surface_count: rows.reduce((sum, row) => sum + row.surfaces.length, 0) }
}

export function applyPlannerLocally(site, planner, stringLayouts = null, inputsByMppt = null) {
  const preview = plannerApplyPreview(planner, site, stringLayouts, inputsByMppt)
  const next = deepClone(site)
  next.planner = deepClone(planner)
  for (const row of preview.mppts) {
    for (const inverter of next.inverters) {
      const mppt = (inverter.mppts || []).find((item) => item.id === row.mppt_id)
      if (!mppt) continue
      if (row.after.power_kwp !== null) mppt.power_kwp = row.after.power_kwp
      if (row.after.azimuth !== null) mppt.azimuth = row.after.azimuth
      if (row.after.tilt !== null) mppt.tilt = row.after.tilt
      if (row.strings?.inputs) {
        mppt.inputs = deepClone(row.strings.inputs)
      }
    }
  }
  return { site: next, ...preview }
}

export function stripObstacleProposal(proposal) {
  return {
    az_from: roundTo(clampNumber(proposal.az_from, 0, 360), 1),
    az_to: roundTo(clampNumber(proposal.az_to, 0, 360), 1),
    height: roundTo(clampNumber(proposal.height, 0, 90), 1),
    source: 'osm',
    osm_id: proposal.osm_id ? String(proposal.osm_id) : null,
  }
}

/**
 * Übernimmt Hindernis-Vorschläge: alle bisherigen OSM-Hindernisse werden
 * ersetzt, manuelle bleiben unangetastet.
 */
export function mergeObstacleProposals(site, proposals) {
  const next = deepClone(site)
  const isOsm = (obstacle) => obstacle?.source === 'osm'
  next.obstacles = (next.obstacles || []).filter((obstacle) => !isOsm(obstacle))
  for (const inverter of next.inverters || []) {
    for (const mppt of inverter.mppts || []) {
      mppt.obstacles = (mppt.obstacles || []).filter((obstacle) => !isOsm(obstacle))
    }
  }
  for (const proposal of proposals || []) {
    const obstacle = stripObstacleProposal(proposal)
    if (proposal.target && proposal.target !== 'global') {
      let found = null
      for (const inverter of next.inverters || []) {
        found = (inverter.mppts || []).find((mppt) => mppt.id === proposal.target) || found
      }
      if (found) {
        found.obstacles = [...(found.obstacles || []), obstacle]
        continue
      }
    }
    next.obstacles.push(obstacle)
  }
  return next
}

// ----------------------------------------------------------------------
// Mock-Modus (kein Netz, keine Overpass-Anfrage)
// ----------------------------------------------------------------------
function mockPolygon(lat0, lon0, cx, cy, width, height, rotation = 0) {
  const cos = Math.cos(rotation * Math.PI / 180)
  const sin = Math.sin(rotation * Math.PI / 180)
  const corners = [
    [-width / 2, -height / 2],
    [width / 2, -height / 2],
    [width / 2, height / 2],
    [-width / 2, height / 2],
  ]
  return corners.map(([x, y]) => {
    const xr = x * cos - y * sin + cx
    const yr = x * sin + y * cos + cy
    return xyToLatLon(xr, yr, lat0, lon0).map((value) => roundTo(value, 7))
  })
}

export function mockOsmResponse(site) {
  const lat0 = Number(site?.latitude ?? 48.3)
  const lon0 = Number(site?.longitude ?? 14.3)
  return {
    buildings: [
      {
        id: 'mock/way/1',
        polygon: mockPolygon(lat0, lon0, 0, 0, 11, 8),
        height_m: 6.5,
        levels: 2,
        roof_shape: 'gable',
        roof_height_m: 2.5,
        name: 'Dein Haus (Demo)',
      },
      {
        id: 'mock/way/101',
        polygon: mockPolygon(lat0, lon0, 22, 10, 9, 8, 10),
        height_m: 8.5,
        levels: 2,
        roof_shape: 'gable',
        roof_height_m: 2.5,
        name: 'Nachbar Nordost (Demo)',
      },
      {
        id: 'mock/way/102',
        polygon: mockPolygon(lat0, lon0, -24, 18, 12, 8, -15),
        height_m: 6.5,
        levels: 2,
        roof_shape: 'hip',
        roof_height_m: 2.5,
        name: 'Nachbar Nordwest (Demo)',
      },
      {
        id: 'mock/way/103',
        polygon: mockPolygon(lat0, lon0, 6, -28, 10, 9, 0),
        height_m: 9.5,
        levels: 3,
        roof_shape: 'flat',
        roof_height_m: 0.5,
        name: 'Nachbar Süd (Demo)',
      },
    ],
    trees: [
      { id: 'mock/node/201', ...pointAround(lat0, lon0, 18, -14), height_m: 12, name: 'Baum (Demo)' },
      { id: 'mock/node/202', ...pointAround(lat0, lon0, -30, -4), height_m: 9, name: 'Baum 2 (Demo)' },
    ],
    woods: [
      { id: 'mock/way/301', polygon: mockPolygon(lat0, lon0, 36, -26, 18, 12) },
    ],
    attribution: '© OpenStreetMap-Mitwirkende (ODbL) – Demo-Daten',
    mock: true,
  }
}

function pointAround(lat0, lon0, x, y) {
  const [lat, lon] = xyToLatLon(x, y, lat0, lon0)
  return { lat: roundTo(lat, 7), lon: roundTo(lon, 7) }
}

function distanceToLocalPolygon(points) {
  if (!points.length) return Infinity
  return Math.min(...points.map((point, index) => {
    const next = points[(index + 1) % points.length]
    return pointSegmentDistance(0, 0, point.x, point.y, next.x, next.y)
  }))
}

function targetReference(planner, target, originLat, originLon) {
  let moduleHeight = Number(planner.roof.eave_height_m) + 0.5
  if (target === 'global') return { lat: originLat, lon: originLon, moduleHeight }
  const assigned = (planner.surfaces || []).filter((surface) => surface.mppt_id === target)
  const kinds = new Set(assigned.map((surface) => surface.kind))
  if (kinds.has('roof')) moduleHeight = Number(planner.roof.eave_height_m) + 0.5
  else if (kinds.has('wall')) moduleHeight = Math.max(0.5, Number(planner.roof.eave_height_m) * 0.5)
  else if (assigned.length) moduleHeight = 0.5

  const surfaces = assigned.filter(
    (surface) => surface.kind === 'roof' && surface.polygon_local,
  )
  if (!surfaces.length) return { lat: originLat, lon: originLon, moduleHeight }
  let x = 0
  let y = 0
  for (const surface of surfaces) {
    const dims = polygonDimensions(surface.polygon_local)
    x += dims.cx
    y += dims.cy
  }
  const [lat, lon] = xyToLatLon(x / surfaces.length, y / surfaces.length, originLat, originLon)
  return { lat, lon, moduleHeight }
}

/** Hindernis-Vorschläge im Browser (für den Mock-Modus). */
export function proposeObstaclesLocally(planner, site) {
  const ownPolygon = planner?.own_building?.polygon
  if (!ownPolygon || ownPolygon.length < 3) {
    throw new Error('Für die Hindernis-Berechnung fehlt dein Haus. Bitte wähle in Schritt 1 zuerst dein Gebäude aus.')
  }
  const origin = polygonCentroid(ownPolygon)
  const mpptNames = new Map()
  for (const inverter of site?.inverters || []) {
    for (const mppt of inverter.mppts || []) mpptNames.set(mppt.id, mppt.name)
  }
  const warnings = []
  const obstacles = []
  for (const neighbor of planner.neighbors || []) {
    const target = neighbor.obstacle_target !== 'global' && mpptNames.has(neighbor.obstacle_target)
      ? neighbor.obstacle_target
      : 'global'
    if (neighbor.obstacle_target !== 'global' && !mpptNames.has(neighbor.obstacle_target)) {
      warnings.push(`Unbekannter MPPT „${neighbor.obstacle_target}“ – das Hindernis gilt für alle Flächen.`)
    }
    const reference = targetReference(planner, target, origin.lat, origin.lon)
    let distance = 0
    let azFrom = 0
    let azTo = 0
    let topHeight = neighbor.height_m
    let name = neighbor.name || (neighbor.kind === 'tree' ? 'Baum' : 'Nachbargebäude')
    if (neighbor.kind === 'tree') {
      if (neighbor.lat === null || neighbor.lon === null) {
        warnings.push(`Baum ${neighbor.osm_id || name}: Standort fehlt – wird übersprungen.`)
        continue
      }
      const local = latLonToXY(neighbor.lat, neighbor.lon, reference.lat, reference.lon)
      const trunkDistance = Math.hypot(local.x, local.y)
      distance = Math.max(0, trunkDistance - 3)
      const center = (Math.atan2(local.x, local.y) * 180 / Math.PI + 360) % 360
      const half = Math.atan2(3, Math.max(trunkDistance, 0.5)) * 180 / Math.PI
      azFrom = (center - half + 360) % 360
      azTo = (center + half) % 360
      if (topHeight === null || topHeight === undefined) {
        topHeight = 10
        warnings.push(`Für „${name}“ war keine Höhe hinterlegt – es wurden 10 m angenommen.`)
      }
    } else if (neighbor.polygon && neighbor.polygon.length >= 3) {
      const local = neighbor.polygon.map((point) => latLonToXY(point[0], point[1], reference.lat, reference.lon))
      const range = minAzimuthRange(local.map((point) => (Math.atan2(point.x, point.y) * 180 / Math.PI + 360) % 360))
      azFrom = range.azFrom
      azTo = range.azTo
      distance = distanceToLocalPolygon(local)
      if (topHeight === null || topHeight === undefined) {
        topHeight = neighbor.kind === 'wood' ? 20 : 8
        warnings.push(`Für „${name}“ war keine Höhe hinterlegt – es wurden ${topHeight} m angenommen.`)
      }
    } else {
      warnings.push(`${name}: Grundriss fehlt – bitte das Gebäude erneut aus OpenStreetMap laden.`)
      continue
    }
    let distanceForHeight
    if (neighbor.polygon && neighbor.polygon.length) {
      const centroid = polygonCentroid(neighbor.polygon)
      const localCentroid = latLonToXY(centroid.lat, centroid.lon, reference.lat, reference.lon)
      distanceForHeight = Math.hypot(localCentroid.x, localCentroid.y)
    } else if (neighbor.lat !== null && neighbor.lon !== null) {
      const local = latLonToXY(neighbor.lat, neighbor.lon, reference.lat, reference.lon)
      distanceForHeight = Math.hypot(local.x, local.y)
    } else {
      distanceForHeight = 1
    }
    const height = elevationAngle(Number(topHeight), reference.moduleHeight, Math.max(distanceForHeight, 0.5))
    obstacles.push({
      target,
      target_name: mpptNames.get(target) || 'Alle Flächen',
      source_type: neighbor.kind,
      osm_id: neighbor.osm_id,
      name,
      az_from: roundTo(azFrom, 1),
      az_to: roundTo(azTo, 1),
      height: roundTo(height, 1),
      distance_m: roundTo(distance, 1),
      object_height_m: roundTo(Number(topHeight), 1),
      module_height_m: roundTo(reference.moduleHeight, 1),
    })
  }
  obstacles.sort((a, b) => (
    (a.target === 'global' ? 0 : 1) - (b.target === 'global' ? 0 : 1)
    || a.target.localeCompare(b.target)
    || a.az_from - b.az_from
  ))
  return { obstacles, warnings, attribution: '© OpenStreetMap-Mitwirkende (ODbL)' }
}

export function neighborFromBuilding(building, target = 'global') {
  return {
    osm_id: String(building.id),
    height_m: building.height_m ?? null,
    roof_height_m: building.roof_height_m ?? null,
    obstacle_target: target,
    kind: 'building',
    polygon: building.polygon,
    lat: null,
    lon: null,
    name: building.name || null,
  }
}

export function neighborFromTree(tree, target = 'global') {
  return {
    osm_id: String(tree.id),
    height_m: tree.height_m ?? null,
    roof_height_m: null,
    obstacle_target: target,
    kind: 'tree',
    polygon: null,
    lat: tree.lat,
    lon: tree.lon,
    name: tree.name || null,
  }
}

export function defaultFallbackPolygon(site) {
  return rectanglePolygon(
    Number(site?.latitude ?? 48.3),
    Number(site?.longitude ?? 14.3),
    11,
    8,
    90,
  )
}

export function rectanglePreview(centerLat, centerLon, length, width, bearing) {
  return rectanglePolygon(centerLat, centerLon, length, width, bearing)
}

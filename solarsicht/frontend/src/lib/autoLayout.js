/**
 * „Dach nach Vorschlag belegen“ – deterministischer Belegungsvorschlag.
 *
 * Reine Funktionen, damit der Vorschlag im Node-Test reproduzierbar geprüft
 * werden kann. Der Ablauf:
 *
 *  1. Ziel-kWp aus dem Planer-Ziel, begrenzt durch Wechselrichter (Datenblatt
 *     oder Annahme 130 %) und Dachfläche.
 *  2. Flächen nach spezifischem Jahresertrag sortieren; unsinnige Ausrichtungen
 *     (unter 25 % des besten Ertrags) bleiben leer.
 *  3. Je Fläche das „Passend füllen“-Raster (Hoch/Quer, Randabstand) nehmen,
 *     mittig belegen und starke Kaminschatten-Zellen bevorzugt auslassen.
 *  4. Modulzahlen auf gültige Strings runden: Länge zwischen Mindestspannung
 *     und maxSeries, parallele Strings gleich lang, gleiche Ausrichtung je
 *     MPPT, nie mehr Strings/Strom als die MPPT-Eingänge erlauben.
 *  5. Erst die Bestätigung im Dialog schreibt rows/cols/excluded_cells und die
 *     MPPT-Zuordnung. Diese Datei ändert selbst nichts.
 *
 * Alle Winkel in Grad, Leistungen in kW/kWp, Längen in Metern.
 */

import {
  bestGridForSurface,
  compassShort,
  moduleGrid,
  surfaceFrame,
} from './plannerGeometry.js'
import {
  maxModulesForMpptRange,
  maxModulesPerString,
  minModulesForMppt,
} from './stringCheck.js'
import {
  buildShadowTimeGrid,
  directWeight,
  shadedFraction,
  shadowAt,
  surfaceBasis,
} from './roofShadow.js'

/** Annahme, wenn das Datenblatt keine max. DC-/PV-Eingangsleistung nennt. */
export const ASSUMED_DC_AC_RATIO = 1.3
/** Flächen unter diesem Anteil am besten Ertrag bleiben leer (Annahme). */
export const MIN_YIELD_RATIO = 0.25
// Bis zu so vielen Flächen-Kombinationen wird vollständig geprüft (sonst DP).
const EXHAUSTIVE_COMBINATIONS = 20000
// Ab diesem Ertragsverhältnis gelten Flächen als „ähnlich gut“ (07.12.26).
export const SIMILAR_YIELD_RATIO = 0.85
/** Ab diesem Schattenanteil gilt eine Zelle als „starker Kaminschatten“. */
export const STRONG_SHADOW_FRACTION = 0.5
/** Grobe Jahresverlust-Annahme für eine stark verschattete Zelle. */
export const STRONG_SHADOW_YIELD_LOSS = 0.5

function asNumber(value, fallback = 0) {
  const number = Number(value)
  return Number.isFinite(number) ? number : fallback
}

function round(value, digits = 2) {
  const factor = 10 ** digits
  return Math.round((asNumber(value) + Number.EPSILON) * factor) / factor
}

function formatNumber(value, digits = 1) {
  const number = asNumber(value)
  return number.toLocaleString('de-DE', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

function formatKwp(value) {
  return `${formatNumber(value, 1)} kWp`
}

function surfaceOrientationKey(surface) {
  return `${round(asNumber(surface?.azimuth), 1)}|${round(asNumber(surface?.tilt), 1)}`
}

function cellKey(cell) {
  return `${cell.row}:${cell.col}`
}

function normalizeExcluded(entries, rows, cols) {
  const limitRows = Math.max(0, Math.round(asNumber(rows)))
  const limitCols = Math.max(0, Math.round(asNumber(cols)))
  if (!limitRows || !limitCols) return []
  const seen = new Set()
  const result = []
  for (const entry of entries || []) {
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

/**
 * Maximale PV-/DC-Eingangsleistung eines Wechselrichters.
 * Datenblattwert hat Vorrang; sonst 130 % der AC-Leistung als klar
 * gekennzeichnete Annahme.
 */
export function inverterPvPowerLimit(inverter, ratio = ASSUMED_DC_AC_RATIO) {
  if (!inverter) return null
  const datasheet = asNumber(inverter.max_pv_power_kw)
  if (datasheet > 0) {
    return { kwp: round(datasheet, 2), source: 'datasheet' }
  }
  const ac = asNumber(inverter.ac_power_kw)
  if (ac > 0) {
    return {
      kwp: round(ac * Math.max(1, asNumber(ratio, ASSUMED_DC_AC_RATIO)), 2),
      source: 'assumption',
    }
  }
  return null
}

function mpptInputCount(mppt, inverter) {
  const raw = mppt?.input_count ?? inverter?.inputs_per_mppt ?? 2
  return Math.max(1, Math.min(8, Math.round(asNumber(raw, 2))))
}

function mpptCurrentLimits(mppt, inverter) {
  return {
    current: asNumber(mppt?.max_input_current_a ?? inverter?.max_input_current_a)
      || null,
    short: asNumber(
      mppt?.max_short_circuit_current_a ?? inverter?.max_short_circuit_current_a,
    ) || null,
  }
}

function moduleCurrents(moduleType, cellTempC) {
  const isc = asNumber(moduleType?.isc_a)
  const imp = asNumber(moduleType?.imp_a)
  const factor = 1 + asNumber(moduleType?.tc_isc_pct_per_k, 0.05) / 100
    * (asNumber(cellTempC, 70) - 25)
  return {
    isc: isc > 0 ? isc * Math.max(0.5, factor) : 0,
    imp: imp > 0 ? imp : isc,
  }
}

function buildTimeGrid(site) {
  const latitude = asNumber(site?.latitude, NaN)
  const longitude = asNumber(site?.longitude, NaN)
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return null
  try {
    return buildShadowTimeGrid({
      latitude,
      longitude,
      timezone: site?.timezone || 'Europe/Vienna',
      stepMinutes: 60,
    })
  } catch {
    return null
  }
}

function directYieldScore(surface, timeGrid) {
  if (!timeGrid?.length) return null
  try {
    const basis = surfaceBasis(surface)
    let total = 0
    for (const point of timeGrid) {
      total += directWeight(surface, point.elevation, point.azimuth, basis)
    }
    return total
  } catch {
    return null
  }
}

/**
 * Sucht Zellen mit starkem Schatten (z. B. Kamin) am 21.12. zwischen 9 und 15
 * Uhr. Das ist bewusst eine schnelle Näherung für die Belegung; die genaue
 * Jahres-Ampel rechnet danach wie gewohnt der Schattenbericht.
 */
function strongShadowCells(surface, cells, site) {
  const keys = new Set()
  const obstacles = (Array.isArray(surface?.roof_obstacles) ? surface.roof_obstacles : [])
    .filter((obstacle) => asNumber(obstacle?.height_above_roof_m) > 0)
  if (!obstacles.length || !cells.length) return keys
  const latitude = asNumber(site?.latitude, NaN)
  const longitude = asNumber(site?.longitude, NaN)
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return keys
  const year = new Date().getFullYear()
  for (const hour of [9, 10, 11, 12, 13, 14, 15]) {
    const date = new Date(year, 11, 21, hour, 0, 0)
    let info = null
    try {
      info = shadowAt({
        surface,
        latitude,
        longitude,
        timezone: site?.timezone || 'Europe/Vienna',
        date,
      })
    } catch {
      continue
    }
    if (!info?.polygons?.length) continue
    for (const cell of cells) {
      const corners = [
        [cell.x, cell.y],
        [cell.x + cell.width, cell.y],
        [cell.x + cell.width, cell.y + cell.height],
        [cell.x, cell.y + cell.height],
      ]
      for (const polygon of info.polygons) {
        if (shadedFraction(corners, polygon.polygon) >= STRONG_SHADOW_FRACTION) {
          keys.add(cellKey(cell))
          break
        }
      }
    }
  }
  return keys
}

function analyzeSurface({ surface, moduleType, site, timeGrid }) {
  // Ausgeblendete Rasterfelder stammen meist aus einem früher übernommenen
  // Vorschlag. Würden sie hier zählen, könnte ein neuer Vorschlag nie größer
  // werden als der alte (07.12.26). Kamin, Dachfenster & Co. sperren ihre
  // Felder weiterhin über roof_obstacles.
  const prepared = {
    ...surface,
    excluded_cells: [],
    module_type_id: moduleType?.id || surface?.module_type_id || null,
  }
  const best = bestGridForSurface(prepared, moduleType, {
    edge_margin_m: surface?.edge_margin_m,
  })
  const rows = Math.max(0, Math.round(asNumber(best?.rows)))
  const cols = Math.max(0, Math.round(asNumber(best?.cols)))
  if (!rows || !cols || !moduleType) {
    return {
      surface,
      capacity: 0,
      rows: 0,
      cols: 0,
      cells: [],
      usableCells: [],
      strongKeys: new Set(),
      frame: null,
      orientationKey: surfaceOrientationKey(surface),
      directScore: null,
    }
  }
  const gridSurface = { ...prepared, rows, cols }
  const grid = moduleGrid(gridSurface, moduleType)
  const usableCells = (grid.cells || []).filter((cell) => cell.usable)
  const strongKeys = strongShadowCells(gridSurface, usableCells, site)
  return {
    surface,
    gridSurface,
    capacity: usableCells.length,
    rows,
    cols,
    cells: grid.cells || [],
    usableCells,
    strongKeys,
    frame: grid.frame || surfaceFrame(gridSurface),
    orientationKey: surfaceOrientationKey(surface),
    directScore: directYieldScore(surface, timeGrid),
  }
}

/**
 * Mögliche Modulzahlen einer Fläche als gleich lange Strings.
 * Je Modulzahl gewinnt die längste Stringlänge (möglichst wenige Strings).
 */
function stringOptions(capacity, minLength, maxLength, totalInputs) {
  const options = [{ modules: 0, stringLength: 0, strings: 0 }]
  if (!(capacity > 0) || !(minLength > 0) || !(maxLength >= minLength)) return options
  const byModules = new Map()
  const maxL = Math.min(Math.floor(capacity), Math.floor(maxLength))
  for (let length = Math.floor(minLength); length <= maxL; length += 1) {
    const maxStrings = Math.min(
      Math.floor(capacity / length),
      Math.max(0, Math.floor(totalInputs)),
    )
    for (let strings = 1; strings <= maxStrings; strings += 1) {
      const modules = strings * length
      const previous = byModules.get(modules)
      if (!previous || length > previous.stringLength) {
        byModules.set(modules, { modules, stringLength: length, strings })
      }
    }
  }
  options.push(...[...byModules.values()].sort((a, b) => a.modules - b.modules))
  return options
}

// Bewertung einer Flächenbelegung: linear (Ertrag) oder ausgleichend
// (Wurzel → zwei halbe Flächen schlagen eine volle).  06.12.26
function surfaceScore(modules, yieldScore, strategy) {
  if (strategy === 'balanced') return Math.sqrt(Math.max(0, modules)) * (yieldScore > 0 ? 1 : 0)
  return modules * yieldScore
}

function chooseSurfaceCounts({
  analyzed,
  optionsBySurface,
  targetModules,
  totalSlots,
  strategy = 'yield',
}) {
  const count = analyzed.length
  // Bei wenigen Flächen alle Kombinationen prüfen. Die DP unten merkt sich je
  // Stringanzahl nur eine Variante – passt die nicht an die MPPTs (z. B.
  // 2 Strings auf einen MPPT mit nur einem Eingang), waren die passenden
  // Varianten schon verworfen (07.12.26: 18+18 statt 48 Module).
  const combinations = optionsBySurface.reduce(
    (product, options) => product * Math.max(1, options.length),
    1,
  )
  if (combinations <= EXHAUSTIVE_COMBINATIONS) {
    const candidates = []
    const picks = new Array(count).fill(null)
    const walk = (index, modules, slots, score) => {
      if (index === count) {
        candidates.push({ picks: [...picks], modules, slots, yieldScore: score })
        return
      }
      for (const option of optionsBySurface[index]) {
        const nextModules = modules + option.modules
        const nextSlots = slots + option.strings
        if (nextModules > targetModules || nextSlots > totalSlots) continue
        picks[index] = option.modules ? option : null
        walk(
          index + 1,
          nextModules,
          nextSlots,
          score + (option.modules
            ? surfaceScore(option.modules, analyzed[index].yieldScore, strategy)
            : 0),
        )
      }
      picks[index] = null
    }
    walk(0, 0, 0, 0)
    let bestSlots = 0
    let bestCount = -1
    for (const candidate of candidates) {
      if (candidate.modules > bestCount) {
        bestCount = candidate.modules
        bestSlots = candidate.slots
      }
    }
    return { candidates, bestSlots }
  }
  const bestModules = Array.from(
    { length: count + 1 },
    () => new Array(totalSlots + 1).fill(-1),
  )
  const bestYield = Array.from(
    { length: count + 1 },
    () => new Array(totalSlots + 1).fill(-1),
  )
  const choice = Array.from(
    { length: count + 1 },
    () => new Array(totalSlots + 1).fill(null),
  )
  bestModules[0][0] = 0
  bestYield[0][0] = 0
  const update = (nextIndex, slots, modules, yieldScore, entry) => {
    if (slots < 0 || slots > totalSlots) return
    const previousModules = bestModules[nextIndex][slots]
    const previousYield = bestYield[nextIndex][slots]
    if (modules > previousModules
      || (modules === previousModules && yieldScore > previousYield + 1e-9)) {
      bestModules[nextIndex][slots] = modules
      bestYield[nextIndex][slots] = yieldScore
      choice[nextIndex][slots] = entry
    }
  }
  for (let index = 0; index < count; index += 1) {
    const surfaceYield = analyzed[index].yieldScore
    for (let slots = 0; slots <= totalSlots; slots += 1) {
      if (bestModules[index][slots] < 0) continue
      const modules = bestModules[index][slots]
      const yieldScore = bestYield[index][slots]
      update(index + 1, slots, modules, yieldScore, {
        from: slots,
        option: null,
      })
      for (const option of optionsBySurface[index]) {
        if (!option.modules) continue
        const nextModules = modules + option.modules
        if (nextModules > targetModules) continue
        const nextSlots = slots + option.strings
        if (nextSlots > totalSlots) continue
        update(
          index + 1,
          nextSlots,
          nextModules,
          yieldScore + surfaceScore(option.modules, surfaceYield, strategy),
          { from: slots, option },
        )
      }
    }
  }
  let bestSlots = 0
  for (let slots = 1; slots <= totalSlots; slots += 1) {
    if (bestModules[count][slots] > bestModules[count][bestSlots]) bestSlots = slots
  }
  const candidates = []
  for (let slots = 0; slots <= totalSlots; slots += 1) {
    if (bestModules[count][slots] < 0) continue
    const picks = new Array(count).fill(null)
    let cursor = slots
    for (let index = count; index >= 1; index -= 1) {
      const entry = choice[index][cursor]
      if (!entry) break
      picks[index - 1] = entry.option
      cursor = entry.from
    }
    candidates.push({
      picks,
      modules: bestModules[count][slots],
      slots,
      yieldScore: bestYield[count][slots],
    })
  }
  return { candidates, bestSlots }
}

function createMpptStates(inverter) {
  return (inverter?.mppts || []).map((mppt, index) => ({
    mppt,
    index,
    name: mppt?.name || `MPPT ${index + 1}`,
    inputCount: mpptInputCount(mppt, inverter),
    limits: mpptCurrentLimits(mppt, inverter),
    strings: [],
    current: 0,
    shortCircuit: 0,
    stringLength: null,
    orientationKey: null,
  }))
}

function mpptFits({
  state,
  stringLength,
  orientationKey,
  moduleType,
  inverter,
  tMin,
  tMax,
  currents,
}) {
  if (state.strings.length >= state.inputCount) return false
  if (state.stringLength !== null && state.stringLength !== stringLength) return false
  if (state.orientationKey !== null && state.orientationKey !== orientationKey) return false
  const minimum = minModulesForMppt(moduleType, inverter, state.mppt, tMin, tMax)
  if (stringLength < minimum) return false
  if (state.limits.current !== null
    && state.current + currents.imp > state.limits.current + 1e-9) return false
  if (state.limits.short !== null
    && state.shortCircuit + currents.isc > state.limits.short + 1e-9) return false
  return true
}

function assignStrings({
  analyzed,
  picks,
  moduleType,
  inverter,
  site,
}) {
  const states = createMpptStates(inverter)
  const tMin = asNumber(site?.design_min_temp_c, -20)
  const tMax = asNumber(site?.design_max_cell_temp_c, 70)
  const currents = moduleCurrents(moduleType, tMax)
  const sorted = analyzed
    .map((entry, index) => ({ ...entry, pick: picks[index], index }))
    .filter((entry) => entry.pick?.modules > 0)
    .sort((a, b) => (
      b.yieldScore - a.yieldScore
      || a.surface.name.localeCompare(b.surface.name, 'de')
      || a.index - b.index
    ))
  const result = new Map()
  for (const entry of sorted) {
    const { pick } = entry
    const units = []
    for (let stringIndex = 0; stringIndex < pick.strings; stringIndex += 1) {
      const fits = states.filter((state) => mpptFits({
        state,
        stringLength: pick.stringLength,
        orientationKey: entry.orientationKey,
        moduleType,
        inverter,
        tMin,
        tMax,
        currents,
      }))
      fits.sort((a, b) => {
        // Erst denselben Stringverband auf demselben MPPT weiterfüllen, dann
        // den stärkeren MPPT (mehr Eingänge/Strom) für die ertragreichere
        // Fläche nehmen. So landet die ertragreichere Fläche auf dem
        // leistungsfähigeren MPPT und nicht umgekehrt.
        const rank = (state) => (
          state.stringLength === pick.stringLength
          && state.orientationKey === entry.orientationKey
            ? 0
            : 1
        )
        return rank(a) - rank(b)
          || b.inputCount - a.inputCount
          || (b.limits.current || 0) - (a.limits.current || 0)
          || a.index - b.index
      })
      const state = fits[0]
      if (!state) break
      const inputIndex = state.strings.length + 1
      state.strings.push({
        surfaceId: entry.surface.id,
        surfaceName: entry.surface.name,
        modules: pick.stringLength,
        orientationKey: entry.orientationKey,
        inputIndex,
      })
      state.stringLength = pick.stringLength
      state.orientationKey = entry.orientationKey
      state.current += currents.imp
      state.shortCircuit += currents.isc
      units.push({
        mpptId: state.mppt?.id || `mppt_${state.index + 1}`,
        mpptName: state.name,
        inputIndex,
        modules: pick.stringLength,
      })
    }
    result.set(entry.surface.id, {
      ...pick,
      assignedStrings: units.length,
      modules: units.length * pick.stringLength,
      units,
      mptps: [...new Set(units.map((unit) => unit.mpptId))],
    })
  }
  return { states, bySurface: result, currents }
}

function pickCells({ analyzed, targetModules }) {
  const usable = analyzed.usableCells
  if (!targetModules) {
    return { rows: analyzed.rows, cols: analyzed.cols, excludedCells: [] }
  }
  const count = Math.min(targetModules, usable.length)
  const frame = analyzed.frame
  const centerX = asNumber(frame?.width) / 2
  const centerY = asNumber(frame?.height) / 2
  const ranked = [...usable].sort((a, b) => {
    const strongA = analyzed.strongKeys.has(cellKey(a)) ? 1 : 0
    const strongB = analyzed.strongKeys.has(cellKey(b)) ? 1 : 0
    if (strongA !== strongB) return strongA - strongB
    const distanceA = Math.hypot(a.x + a.width / 2 - centerX, a.y + a.height / 2 - centerY)
    const distanceB = Math.hypot(b.x + b.width / 2 - centerX, b.y + b.height / 2 - centerY)
    if (Math.abs(distanceA - distanceB) > 1e-9) return distanceA - distanceB
    if (a.row !== b.row) return a.row - b.row
    return a.col - b.col
  })
  const selected = new Set(ranked.slice(0, count).map(cellKey))
  const excluded = normalizeExcluded(
    analyzed.surface.excluded_cells,
    analyzed.rows,
    analyzed.cols,
  )
  const seen = new Set(excluded.map(([row, col]) => `${row}:${col}`))
  for (const cell of usable) {
    const key = cellKey(cell)
    if (selected.has(key) || seen.has(key)) continue
    seen.add(key)
    excluded.push([cell.row, cell.col])
  }
  return {
    rows: analyzed.rows,
    cols: analyzed.cols,
    excludedCells: excluded,
  }
}

function mainReason({ limit, targetKwp, roofCapacityKwp, plannedKwp, hasMppt }) {
  if (!hasMppt) return 'fehlendem MPPT'
  if (limit && targetKwp > limit.kwp + 0.05) {
    return limit.source === 'datasheet'
      ? 'der Wechselrichter-Grenze'
      : 'der Wechselrichter-Annahme'
  }
  if (targetKwp > roofCapacityKwp + 0.05) return 'der Dachfläche'
  if (plannedKwp < targetKwp - 0.05) return 'der String-/MPPT-Grenze'
  return 'der Ausrichtung'
}

/**
 * Baut den Belegungsvorschlag. Verändert weder Flächen noch Site.
 *
 * @param {object} input
 * @param {Array} input.surfaces Dachflächen (kind === 'roof')
 * @param {object} input.moduleType Modultyp
 * @param {object} input.inverter Wechselrichter (mit mppts)
 * @param {number} input.targetKwp Ziel aus sizing_target
 * @param {object} input.site Standort (latitude, longitude, timezone, Temperaturen)
 * @param {number} [input.voltageLimit] maximale DC-Spannung
 * @param {object} [input.surfaceYields] Map surfaceId → kWh/kWp (z. B. aus Schritt 7)
 * @param {number} [input.maxPvPowerKwp] optionaler WR-Grenzwert (Vorlage)
 * @param {string} [input.maxPvPowerSource] 'datasheet' | 'assumption'
 */
export function buildAutoLayout({
  surfaces,
  moduleType,
  inverter,
  targetKwp,
  site,
  voltageLimit = null,
  surfaceYields = null,
  maxPvPowerKwp = null,
  maxPvPowerSource = null,
  assumedDcAcRatio = ASSUMED_DC_AC_RATIO,
  minYieldRatio = MIN_YIELD_RATIO,
  targetMode = 'target',
  // 'yield' = beste Fläche zuerst, 'balanced' = aufteilen, 'auto' = aufteilen,
  // wenn die Flächen ähnlich viel bringen (z. B. Ost/West), sonst 'yield'.
  strategy: requestedStrategy = 'auto',
}) {
  const reasons = []
  const missing = []
  const maximize = targetMode === 'maximize'
  const target = Math.max(0, asNumber(targetKwp))
  const wp = Math.max(1, asNumber(moduleType?.wp, 410))
  const mppts = inverter?.mppts || []
  const totalSlots = mppts.reduce((sum, mppt) => sum + mpptInputCount(mppt, inverter), 0)
  const tMin = asNumber(site?.design_min_temp_c, -20)
  const tColdSunny = asNumber(site?.cold_sunny_cell_temp_c, 0)

  let limit = null
  if (asNumber(maxPvPowerKwp) > 0) {
    limit = {
      kwp: round(maxPvPowerKwp, 2),
      source: maxPvPowerSource === 'datasheet' ? 'datasheet' : 'assumption',
    }
  } else {
    limit = inverterPvPowerLimit(inverter, assumedDcAcRatio)
    if (limit && maxPvPowerSource === 'datasheet') limit.source = 'datasheet'
  }

  if (!moduleType) missing.push('Modultyp')
  if (!inverter) missing.push('Wechselrichter')
  if (!mppts.length) missing.push('Wechselrichter mit MPPT')
  if (!(target > 0)) missing.push('Ziel aus Schritt 1 oder 7')
  const maxLengthHard = moduleType
    ? maxModulesPerString(
      moduleType,
      voltageLimit ?? inverter?.max_dc_voltage_v,
      tMin,
    )
    : null
  const mpptRangeLengths = moduleType
    ? mppts
      .map((mppt) => maxModulesForMpptRange(
        moduleType,
        mppt?.mppt_max_v ?? inverter?.mppt_max_v,
        tColdSunny,
      ))
      .filter((value) => value !== null)
    : []
  const maxLengthPreferred = mpptRangeLengths.length
    ? Math.min(maxLengthHard ?? Infinity, ...mpptRangeLengths)
    : maxLengthHard
  if (moduleType && !maxLengthHard) missing.push('maximale DC-Spannung')
  if (!(totalSlots > 0)) missing.push('MPPT-Anschluss')

  const roofOnly = (surfaces || []).filter((surface) => surface?.kind === 'roof')
  const timeGrid = buildTimeGrid(site)
  const analyzed = roofOnly.map((surface) => analyzeSurface({
    surface,
    moduleType,
    site,
    timeGrid,
  }))

  const useProvidedYields = Boolean(
    surfaceYields
    && roofOnly.length
    && roofOnly.every((surface) => asNumber(surfaceYields[surface.id]) > 0),
  )
  const bestDirect = Math.max(
    0,
    ...analyzed.map((entry) => asNumber(entry.directScore)),
  )
  for (const entry of analyzed) {
    if (useProvidedYields) {
      entry.yieldKwhPerKwp = asNumber(surfaceYields[entry.surface.id])
      entry.yieldScore = entry.yieldKwhPerKwp
    } else {
      const direct = asNumber(entry.directScore)
      const relative = bestDirect > 0 && direct > 0 ? direct / bestDirect : 0
      const strongShare = entry.usableCells.length
        ? entry.strongKeys.size / entry.usableCells.length
        : 0
      entry.yieldKwhPerKwp = null
      entry.yieldScore = Math.max(
        0,
        (0.75 * relative + 0.25) * (1 - STRONG_SHADOW_YIELD_LOSS * strongShare),
      )
    }
  }
  const bestYield = Math.max(0, ...analyzed.map((entry) => entry.yieldScore))
  const minYield = bestYield * Math.max(0, Math.min(1, minYieldRatio))
  const considered = []
  for (const entry of analyzed) {
    if (!(entry.capacity > 0)) {
      entry.skipReason = 'keine nutzbare Fläche'
      continue
    }
    if (bestYield > 0 && entry.yieldScore < minYield - 1e-9) {
      entry.skipReason = 'Ausrichtung unter 25 % des besten Ertrags'
      reasons.push(
        `Fläche „${entry.surface.name}“ (${compassShort(entry.surface.azimuth)}) lassen wir aus – `
        + 'sie liegt unter 25 % des besten Ertrags.',
      )
      continue
    }
    considered.push(entry)
  }
  let strategy = requestedStrategy
  if (strategy === 'auto') {
    const yields = considered.map((entry) => entry.yieldScore).filter((value) => value > 0)
    const ratio = yields.length > 1 ? Math.min(...yields) / Math.max(...yields) : 0
    strategy = ratio >= SIMILAR_YIELD_RATIO ? 'balanced' : 'yield'
    if (strategy === 'balanced') {
      reasons.push(
        'Die Dachflächen bringen ähnlich viel Ertrag – deshalb teilen wir die Module '
        + 'auf sie auf (gleichmäßiger über den Tag, alle MPPT-Eingänge genutzt).',
      )
    }
  }

  const mpptMinimums = mppts.map((mppt) => (
    minModulesForMppt(moduleType, inverter, mppt, tMin, asNumber(site?.design_max_cell_temp_c, 70))
  ))
  const minLength = mpptMinimums.length ? Math.min(...mpptMinimums) : 0
  if (maxLengthPreferred && minLength && minLength > maxLengthPreferred) {
    reasons.push(
      `Die Mindestspannung verlangt mindestens ${minLength} Module in Reihe, `
      + `der MPPT-Arbeitsbereich erlaubt aber nur ${maxLengthPreferred} – so ist kein gültiger String möglich.`,
    )
  }
  const roofCapacityModules = considered.reduce((sum, entry) => sum + entry.capacity, 0)
  const roofCapacityKwp = roofCapacityModules * wp / 1000
  let effectiveTargetKwp
  let targetModules
  if (maximize) {
    // Maximal elektrisch mögliche Belegung: alle MPPT-Anschlüsse mit der
    // bevorzugten Stringlänge, begrenzt durch WR-Grenze und Dachfläche.
    const seriesForMax = maxLengthPreferred ?? maxLengthHard ?? 0
    const electricalMaxModules = Math.max(
      0,
      Math.floor(asNumber(seriesForMax)) * Math.max(0, totalSlots),
    )
    const limitModules = limit
      ? Math.floor((limit.kwp * 1000) / wp + 1e-9)
      : Number.POSITIVE_INFINITY
    targetModules = Math.max(
      0,
      Math.min(electricalMaxModules, limitModules, roofCapacityModules),
    )
    effectiveTargetKwp = targetModules * wp / 1000
    reasons.push(
      'Ziel „Wechselrichter ausreizen“: alle MPPT-Anschlüsse mit der bevorzugten '
      + `Stringlänge (max. ${seriesForMax} Module), begrenzt durch die `
      + `${limit ? formatKwp(limit.kwp) : 'Wechselrichter-Grenze'} und die Dachfläche.`,
    )
  } else {
    effectiveTargetKwp = Math.min(
      target,
      limit?.kwp ?? Number.POSITIVE_INFINITY,
      roofCapacityKwp,
    )
    targetModules = Math.max(0, Math.floor(effectiveTargetKwp * 1000 / wp + 1e-9))
  }

  const solveWith = (seriesLimit) => {
    const optionsBySurface = considered.map((entry) => stringOptions(
      entry.capacity,
      minLength,
      seriesLimit ?? entry.capacity,
      totalSlots,
    ))
    let chosen = {
      picks: new Array(considered.length).fill(null),
      modules: 0,
    }
    let assignment = { bySurface: new Map(), states: [], currents: { imp: 0, isc: 0 } }
    if (missing.length) return { chosen, assignment }
    const dp = chooseSurfaceCounts({
      analyzed: considered,
      optionsBySurface,
      targetModules,
      totalSlots,
      strategy,
    })
    // Die reine Modulzahl kennt die MPPT-Grenzen noch nicht. Deshalb jede
    // erreichbare Endbelegung einmal den Strings zuordnen und die Variante
    // mit den tatsächlich anschließbaren Modulen wählen.
    const yieldById = new Map(considered.map((entry) => [entry.surface.id, entry.yieldScore]))
    let best = null
    for (const candidate of dp.candidates) {
      const candidateAssignment = assignStrings({
        analyzed: considered,
        picks: candidate.picks,
        moduleType,
        inverter,
        site,
      })
      let assignedModules = 0
      let assignedYield = 0
      for (const [surfaceId, info] of candidateAssignment.bySurface.entries()) {
        assignedModules += info.modules
        assignedYield += surfaceScore(info.modules, yieldById.get(surfaceId) || 0, strategy)
      }
      const score = { assignedModules, assignedYield, strings: candidate.slots }
      if (!best
        || score.assignedModules > best.score.assignedModules
        || (score.assignedModules === best.score.assignedModules
          && score.assignedYield > best.score.assignedYield + 1e-9)
        || (score.assignedModules === best.score.assignedModules
          && Math.abs(score.assignedYield - best.score.assignedYield) <= 1e-9
          && score.strings < best.score.strings)) {
        best = { candidate, assignment: candidateAssignment, score }
      }
    }
    if (best) {
      chosen = {
        picks: best.candidate.picks,
        modules: best.score.assignedModules,
      }
      assignment = best.assignment
    }
    return { chosen, assignment }
  }

  let solution = solveWith(maxLengthPreferred)
  let mpptRangeLimited = false
  // Nur wenn das Ziel mit der bevorzugten Stringlänge deutlich verfehlt wird,
  // gehen wir bis zur harten Voc-Grenze – und kennzeichnen das gelb.
  if (maxLengthHard !== null && maxLengthPreferred !== null
    && maxLengthHard > maxLengthPreferred
    && solution.chosen.modules < targetModules * 0.9) {
    const hardSolution = solveWith(maxLengthHard)
    if (hardSolution.chosen.modules > solution.chosen.modules) {
      solution = hardSolution
      mpptRangeLimited = true
      reasons.push(
        `Mit der bevorzugten Stringlänge (max. ${maxLengthPreferred} Module) wäre das Ziel `
        + `deutlich verfehlt worden; deshalb bis zur harten Voc-Grenze (${maxLengthHard}) belegt. `
        + 'Die Arbeitsspannung liegt an kalten Tagen über dem MPPT-Bereich – gelb kennzeichnen.',
      )
    }
  }
  const { chosen, assignment } = solution

  let plannedModules = 0
  const planSurfaces = []
  for (const entry of analyzed) {
    const beforeGrid = moduleType
      ? moduleGrid(
        { ...entry.surface, module_type_id: moduleType.id },
        moduleType,
      )
      : null
    const beforeModules = beforeGrid?.rasterCount || 0
    const consideredIndex = considered.indexOf(entry)
    const assigned = consideredIndex >= 0
      ? assignment.bySurface.get(entry.surface.id)
      : null
    const afterModules = Math.max(0, asNumber(assigned?.modules))
    const stringLength = asNumber(assigned?.stringLength)
    const stringCount = asNumber(assigned?.assignedStrings)
    const mpptOvervoltage = Boolean(
      mpptRangeLimited
      && maxLengthPreferred
      && stringLength > maxLengthPreferred,
    )
    const cells = afterModules > 0
      ? pickCells({ analyzed: entry, targetModules: afterModules })
      : { rows: 0, cols: 0, excludedCells: [] }
    const mpptNames = [...new Set((assigned?.units || []).map((unit) => unit.mpptName))]
    plannedModules += afterModules
    planSurfaces.push({
      surfaceId: entry.surface.id,
      name: entry.surface.name,
      azimuth: asNumber(entry.surface.azimuth),
      tilt: asNumber(entry.surface.tilt),
      compass: compassShort(entry.surface.azimuth),
      yieldKwhPerKwp: entry.yieldKwhPerKwp,
      yieldScore: entry.yieldScore,
      beforeModules,
      afterModules,
      rows: cells.rows,
      cols: cells.cols,
      excludedCells: afterModules > 0
        ? normalizeExcluded(cells.excludedCells, cells.rows, cells.cols)
        : [],
      stringLength: afterModules > 0 ? stringLength : 0,
      strings: afterModules > 0 ? stringCount : 0,
      mpptOvervoltage,
      primaryMpptId: assigned?.mptps?.[0] || null,
      mpptNames,
      stringSlots: assigned?.units || [],
      strongShadowCells: entry.strongKeys.size,
      capacity: entry.capacity,
      skipReason: entry.skipReason || '',
    })
  }

  const plannedKwp = plannedModules * wp / 1000
  const usedMppts = assignment.states.filter((state) => state.strings.length > 0)
  const droppedStrings = considered.reduce((sum, entry, index) => {
    const pick = chosen.picks[index]
    const assigned = assignment.bySurface.get(entry.surface.id)
    return sum + Math.max(0, (pick?.strings || 0) - (assigned?.assignedStrings || 0))
  }, 0)

  if (missing.length) {
    reasons.unshift(`Es fehlt noch: ${missing.join(', ')}.`)
  } else if (plannedModules <= 0) {
    reasons.push('Auf den Dachflächen lässt sich mit diesen Vorgaben kein gültiger String bilden.')
  }
  if (limit && target > limit.kwp + 0.05) {
    reasons.push(
      limit.source === 'datasheet'
        ? `Der Wechselrichter verträgt laut Datenblatt höchstens ca. ${formatKwp(limit.kwp)} an Modulen.`
        : `Der Wechselrichter verträgt nach Annahme 130 % höchstens ca. ${formatKwp(limit.kwp)} an Modulen – bitte im Datenblatt prüfen.`,
    )
  }
  if (target > roofCapacityKwp + 0.05) {
    reasons.push(
      `Auf dem Dach ist mit diesem Raster Platz für ca. ${formatKwp(roofCapacityKwp)} – `
      + `für ${formatKwp(target)} fehlen Module.`,
    )
  }
  if (droppedStrings > 0) {
    reasons.push(
      `${droppedStrings} String${droppedStrings === 1 ? '' : 's'} passen nicht an die vorhandenen `
      + 'MPPT-Eingänge bzw. überschreiten Strom-/Spannungsgrenzen und bleiben weg.',
    )
  }
  if (plannedModules > 0 && plannedKwp < Math.min(target, effectiveTargetKwp) - 0.05) {
    reasons.push(
      `Mit gültigen Strings bleiben ca. ${formatKwp(Math.min(target, effectiveTargetKwp) - plannedKwp)} `
      + 'übrig – lieber etwas weniger als eine unzulässige Verschaltung.',
    )
  }
  const strongCells = planSurfaces.reduce((sum, row) => sum + row.strongShadowCells, 0)
  if (strongCells > 0) {
    reasons.push(
      `${strongCells} Zelle${strongCells === 1 ? '' : 'n'} mit starkem Kaminschatten sind bevorzugt `
      + 'weggelassen – die genaue Ampel zeigt Schritt 5.',
    )
  }

  const reasonText = mainReason({
    limit,
    targetKwp: target,
    roofCapacityKwp,
    plannedKwp,
    hasMppt: mppts.length > 0,
  })
  const named = planSurfaces
    .filter((row) => row.afterModules > 0)
    .map((row) => `${row.compass} ${row.strings} × ${row.stringLength} Module`)
  const empty = planSurfaces
    .filter((row) => row.afterModules === 0)
    .map((row) => `${row.compass} 0 Module`)
  const pieces = [...named, ...empty]
  let summary = plannedModules > 0 && pieces.length
    ? `So würde ich belegen: ${pieces.join(', ')} = ${formatKwp(plannedKwp)} an ${usedMppts.length} MPPT`
    : 'So würde ich belegen: keine Module – bitte Ziel, Modultyp und Wechselrichter prüfen.'
  if (maximize && plannedModules > 0) {
    summary = `Wechselrichter ausreizen: ${pieces.join(', ')} = ${formatKwp(plannedKwp)} an `
      + `${usedMppts.length} MPPT`
  }
  if (!maximize && plannedKwp < target - 0.05) {
    summary += ` (Ziel ${formatKwp(target)} – mehr passt wegen ${reasonText} nicht)`
  }

  return {
    targetMode,
    targetKwp: round(target, 2),
    targetModules,
    effectiveTargetKwp: round(effectiveTargetKwp, 2),
    plannedModules,
    plannedKwp: round(plannedKwp, 3),
    beforeModules: planSurfaces.reduce((sum, row) => sum + row.beforeModules, 0),
    beforeKwp: round(
      planSurfaces.reduce((sum, row) => sum + row.beforeModules, 0) * wp / 1000,
      3,
    ),
    roofCapacityModules,
    roofCapacityKwp: round(roofCapacityKwp, 3),
    maxSeries: maxLengthHard,
    maxSeriesMppt: maxLengthPreferred,
    mpptRangeLimited,
    minStringLength: minLength || null,
    inverterLimitKwp: limit ? limit.kwp : null,
    inverterLimitSource: limit ? limit.source : null,
    totalInputs: totalSlots,
    usedMppts: usedMppts.length,
    mppts: usedMppts.map((state) => ({
      id: state.mppt?.id || `mppt_${state.index + 1}`,
      name: state.name,
      strings: state.strings.length,
      modules: state.strings.reduce((sum, string) => sum + string.modules, 0),
      stringLength: state.stringLength,
      orientationKey: state.orientationKey,
      inputCount: state.inputCount,
    })),
    surfaces: planSurfaces,
    reasons: [...new Set(reasons)],
    missing,
    droppedStrings,
    summary,
    feasible: missing.length === 0 && plannedModules > 0,
  }
}

export default {
  ASSUMED_DC_AC_RATIO,
  MIN_YIELD_RATIO,
  STRONG_SHADOW_FRACTION,
  STRONG_SHADOW_YIELD_LOSS,
  buildAutoLayout,
  inverterPvPowerLimit,
}

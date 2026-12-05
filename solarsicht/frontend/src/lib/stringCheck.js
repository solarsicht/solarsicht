/**
 * Elektrische String-Prüfung je MPPT.
 *
 * Dieselben Regeln sind im Backend in ``backend/solarsicht/string_check.py``
 * umgesetzt. Der Dialog rechnet lokal, damit die Ampel sofort reagiert; die
 * API liefert dasselbe Ergebnis unter ``GET /api/site/strings/check``.
 *
 * Ein MPPT hat mehrere physische Anschlüsse (Steckerpaare), an jedem hängt
 * genau ein String. Geprüft wird deshalb pro Anschluss und am MPPT die Summe
 * der Ströme.
 */

export const STATUS_UNKNOWN = 'unknown'
export const STATUS_OK = 'ok'
export const STATUS_WARN = 'warn'
export const STATUS_ERROR = 'error'

const SEVERITY = { unknown: 0, ok: 1, warn: 2, error: 3 }
const SYMBOL = { ok: '✓', warn: '⚠', error: '✗', unknown: '' }

export const MODULE_ELECTRICAL_DEFAULTS = {
  tc_voc_pct_per_k: -0.28,
  tc_isc_pct_per_k: 0.05,
  tc_pmax_pct_per_k: -0.35,
  tc_vmp_pct_per_k: -0.35,
  max_system_voltage_v: 1000,
}

/**
 * Realistische Zelltemperatur an einem kalten, sonnigen Tag. Module erwärmen
 * sich in der Sonne um 15–30 K über die Lufttemperatur. Die tiefste
 * Auslegungstemperatur gilt dagegen nachts, wenn keine Leistung fließt.
 */
export const COLD_SUNNY_CELL_TEMP_C = 0

function asNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function asPositiveInt(value, fallback = 0) {
  const number = asNumber(value)
  if (number === null) return fallback
  return Math.max(0, Math.round(number))
}

function round(value, digits = 2) {
  const factor = 10 ** digits
  return Math.round(Number(value) * factor) / factor
}

function formatNumber(value, digits = 1) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '–'
  let text = Number(value).toFixed(digits)
  if (text.includes('.')) text = text.replace(/0+$/, '').replace(/\.$/, '')
  return text.replace('.', ',')
}

function formatTemperature(value) {
  return `${formatNumber(value, 1)} °C`.replace('-', '−')
}

function numberOr(value, fallback) {
  const number = asNumber(value)
  return number === null ? fallback : number
}

/** Normalisiert die elektrischen Moduldaten inklusive Defaults. */
export function normalizeModuleData(raw) {
  const source = raw && typeof raw === 'object' ? raw : {}
  return {
    id: source.id ? String(source.id) : null,
    name: source.name ? String(source.name) : '',
    wp: Math.max(0, asNumber(source.wp) ?? 0),
    width_m: asNumber(source.width_m),
    height_m: asNumber(source.height_m),
    voc_v: asNumber(source.voc_v),
    vmp_v: asNumber(source.vmp_v),
    isc_a: asNumber(source.isc_a),
    imp_a: asNumber(source.imp_a),
    tc_voc_pct_per_k: asNumber(source.tc_voc_pct_per_k) ?? MODULE_ELECTRICAL_DEFAULTS.tc_voc_pct_per_k,
    tc_isc_pct_per_k: asNumber(source.tc_isc_pct_per_k) ?? MODULE_ELECTRICAL_DEFAULTS.tc_isc_pct_per_k,
    tc_pmax_pct_per_k: asNumber(source.tc_pmax_pct_per_k) ?? MODULE_ELECTRICAL_DEFAULTS.tc_pmax_pct_per_k,
    // Eigener Vmp-Koeffizient, wenn das Datenblatt ihn nennt; sonst wird
    // ersatzweise der Pmax-Koeffizient (üblich ≈ −0,35 %/K) verwendet.
    tc_vmp_pct_per_k: asNumber(source.tc_vmp_pct_per_k),
    max_system_voltage_v: asNumber(source.max_system_voltage_v)
      ?? MODULE_ELECTRICAL_DEFAULTS.max_system_voltage_v,
  }
}

/** Ein Anschluss = ein String. ``modules = 0`` bedeutet frei. */
export function normalizeStringInput(raw, index = 1) {
  const source = raw && typeof raw === 'object' ? raw : {}
  return {
    id: source.id ? String(source.id) : `input_${index}`,
    module_type: normalizeModuleData(source.module_type),
    modules: Math.max(0, Math.min(200, Math.round(asNumber(source.modules) ?? 0))),
    surface_id: source.surface_id ? String(source.surface_id) : null,
    // Eine Reihenschaltung kann Module von mehreren Flächen enthalten. Für
    // alte Daten bleibt surface_ids leer; surface_id gilt weiter.
    surface_ids: Array.isArray(source.surface_ids)
      ? source.surface_ids.map(String).filter(Boolean)
      : (source.surface_id ? [String(source.surface_id)] : []),
  }
}

/**
 * Liefert die Anschlüsse eines MPPT. Alte Konfigurationen mit ``strings``
 * (Module pro String / Strings parallel) werden dabei automatisch in
 * gleich lange Anschlüsse umgewandelt.
 */
export function normalizeStringInputs(rawMppt) {
  const source = rawMppt && typeof rawMppt === 'object' ? rawMppt : {}
  if (Array.isArray(source.inputs) && source.inputs.length) {
    return source.inputs.map((item, index) => normalizeStringInput(item, index + 1))
  }
  const legacy = source.strings
  if (legacy && typeof legacy === 'object' && legacy.module_type) {
    const modules = Math.max(1, Math.round(Number(legacy.modules_per_string) || 0))
    const parallel = Math.max(1, Math.round(Number(legacy.strings_parallel) || 0))
    const mpptId = source.id ? String(source.id) : 'mppt'
    return Array.from({ length: Math.min(parallel, 100) }, (_, index) => ({
      id: `${mpptId}_in_${index + 1}`,
      module_type: normalizeModuleData(legacy.module_type),
      modules,
      surface_id: null,
      surface_ids: [],
    }))
  }
  return []
}

/** Nur für alte Aufrufer: symmetrische Verschaltung normalisieren. */
export function normalizeStringConfig(raw) {
  if (!raw || typeof raw !== 'object' || !raw.module_type) return null
  const modulesPerString = asPositiveInt(raw.modules_per_string)
  const stringsParallel = asPositiveInt(raw.strings_parallel)
  if (modulesPerString < 1 || stringsParallel < 1) return null
  return {
    module_type: normalizeModuleData(raw.module_type),
    modules_per_string: modulesPerString,
    strings_parallel: stringsParallel,
  }
}

export function totalStringModules(strings) {
  if (!strings) return 0
  return Math.max(0, Number(strings.modules_per_string) || 0)
    * Math.max(0, Number(strings.strings_parallel) || 0)
}

export function stringsKwp(strings) {
  if (!strings) return 0
  return totalStringModules(strings) * Number(strings.module_type?.wp || 0) / 1000
}

function coefficient(module, key, fallback) {
  const value = asNumber(module?.[key])
  return value === null ? fallback : value
}

/** Leerlaufspannung eines Strings bei der kalten Auslegungstemperatur (V). */
export function vocColdVoltage(module, modulesPerString, designMinTempC) {
  const voc = asNumber(module?.voc_v)
  if (voc === null) return null
  const factor = 1 + coefficient(module, 'tc_voc_pct_per_k', -0.28) / 100
    * (Number(designMinTempC) - 25)
  return Number(modulesPerString) * voc * factor
}

/** Temperaturkoeffizient der MPP-Spannung (%/K) aus den Moduldaten. */
export function vmpTemperatureCoefficient(module) {
  return asNumber(module?.tc_vmp_pct_per_k)
    ?? asNumber(module?.tc_pmax_pct_per_k)
    ?? MODULE_ELECTRICAL_DEFAULTS.tc_pmax_pct_per_k
}

/** MPP-Spannung eines Strings bei einer Zellentemperatur (V). */
export function vmpAtTemperature(module, modulesPerString, cellTempC) {
  const vmp = asNumber(module?.vmp_v)
  if (vmp === null) return null
  const factor = 1 + vmpTemperatureCoefficient(module) / 100
    * (Number(cellTempC) - 25)
  return Number(modulesPerString) * vmp * factor
}

/**
 * Größte Stringlänge, deren Vmp an einem kalten, sonnigen Tag noch im
 * MPPT-Arbeitsbereich bleibt. Das ist die *weiche* Grenze: oberhalb davon
 * entsteht kein Schaden, aber der Wechselrichter verliert Ertrag. Die tiefste
 * Auslegungstemperatur bleibt die harte Grenze für Voc.
 */
export function maxModulesForMpptRange(module, mpptMaxV, coldSunnyCellTempC) {
  const limit = asNumber(mpptMaxV)
  const vmpColdPerModule = vmpAtTemperature(module, 1, coldSunnyCellTempC)
  if (limit === null || !vmpColdPerModule || vmpColdPerModule <= 0) return null
  return Math.max(1, Math.floor(limit / vmpColdPerModule + 1e-9))
}

/**
 * Größtes n, dessen kalte Leerlaufspannung unter
 * ``min(maxVoltage, max_system_voltage_v)`` bleibt.
 */
export function maxModulesPerString(moduleType, maxVoltageV, designMinTempC) {
  const voc = asNumber(moduleType?.voc_v)
  if (!voc) return null
  const limits = []
  const inverterLimit = asNumber(maxVoltageV)
  if (inverterLimit) limits.push(inverterLimit)
  const moduleLimit = asNumber(moduleType?.max_system_voltage_v)
  if (moduleLimit) limits.push(moduleLimit)
  if (!limits.length) return null
  const factor = 1 + coefficient(moduleType, 'tc_voc_pct_per_k', -0.28) / 100
    * (Number(designMinTempC) - 25)
  const coldVoc = voc * factor
  if (coldVoc <= 0) return null
  return Math.max(1, Math.floor(Math.min(...limits) / coldVoc))
}

function limitValue(limits, key) {
  if (limits === null || limits === undefined) return null
  if (typeof limits === 'number' && key === 'max_voltage_v') return limits
  if (typeof limits !== 'object') return null
  const value = limits[key]
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) && number > 0 ? number : null
}

function temperatureValue(limits, key) {
  if (!limits || typeof limits !== 'object') return null
  const value = limits[key]
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function iscHot(module, cellTempC) {
  const isc = asNumber(module?.isc_a)
  if (isc === null) return null
  const factor = 1 + coefficient(module, 'tc_isc_pct_per_k', 0.05) / 100
    * (Number(cellTempC) - 25)
  return isc * factor
}

/**
 * Kleinste Stringzahl mit gleich langen Strings. ``limits`` ist ein Objekt
 * mit max_voltage_v, max_input_current_a, max_short_circuit_current_a,
 * design_min_temp_c und design_max_cell_temp_c; eine Zahl gilt als
 * Spannungsgrenze.
 */
export function suggestLayout(totalModules, moduleType, limits, inputsAvailable = null) {
  const modules = Math.max(0, Math.round(Number(totalModules) || 0))
  if (!modules) return null

  const maxVoltage = limitValue(limits, 'max_voltage_v')
  const maxCurrent = limitValue(limits, 'max_input_current_a')
  const maxShort = limitValue(limits, 'max_short_circuit_current_a')
  const mpptMax = limitValue(limits, 'mppt_max_v')
  const tMin = temperatureValue(limits, 'design_min_temp_c') ?? -20
  const tCellMax = temperatureValue(limits, 'design_max_cell_temp_c') ?? 70
  const tColdSunny = temperatureValue(limits, 'cold_sunny_cell_temp_c')
    ?? COLD_SUNNY_CELL_TEMP_C

  const maxPerStringHard = moduleType
    ? maxModulesPerString(moduleType, maxVoltage, tMin)
    : null
  const maxPerStringMppt = moduleType
    ? maxModulesForMpptRange(moduleType, mpptMax, tColdSunny)
    : null
  const maxPerStringPreferred = maxPerStringHard === null
    ? maxPerStringMppt
    : maxPerStringMppt === null
      ? maxPerStringHard
      : Math.min(maxPerStringHard, maxPerStringMppt)
  let maxPerStringEffective = maxPerStringPreferred === null ? modules : maxPerStringPreferred
  let mpptRangeLimited = false

  let limitedBy = null
  if (moduleType && maxPerStringHard !== null) {
    const used = []
    if (maxVoltage) used.push({ value: maxVoltage, source: 'wechselrichter' })
    const systemVoltage = asNumber(moduleType.max_system_voltage_v)
    if (systemVoltage) used.push({ value: systemVoltage, source: 'modul' })
    if (used.length) limitedBy = used.reduce((best, item) => (
      item.value < best.value ? item : best
    )).source
    if (maxPerStringMppt !== null && maxPerStringMppt < (maxPerStringHard ?? Infinity)) {
      limitedBy = 'mppt-bereich'
    }
  }

  let stringsByVoltage = Math.max(1, Math.ceil(modules / maxPerStringEffective))
  const currentLimits = []
  if (moduleType) {
    const isc = iscHot(moduleType, tCellMax)
    const imp = asNumber(moduleType.imp_a)
    if (maxShort !== null && isc) currentLimits.push(Math.floor(maxShort / isc))
    if (maxCurrent !== null && imp) currentLimits.push(Math.floor(maxCurrent / imp))
  }
  const stringsByCurrent = currentLimits.length ? Math.min(...currentLimits) : null

  let available = null
  if (inputsAvailable !== null && inputsAvailable !== undefined && inputsAvailable !== '') {
    const number = Math.floor(Number(inputsAvailable))
    available = Number.isFinite(number) ? Math.max(0, number) : null
  }

  let minStrings = Math.max(1, stringsByVoltage)
  if (stringsByCurrent !== null) minStrings = Math.max(minStrings, stringsByCurrent)
  let maxStrings = stringsByCurrent === null ? null : Math.max(0, stringsByCurrent)
  if (available !== null) maxStrings = maxStrings === null ? available : Math.min(maxStrings, available)

  // Bevorzugt bleibt die Stringlänge im MPPT-Arbeitsbereich. Nur wenn es sonst
  // gar nicht aufgeht (zu viele Strings für die Anschlüsse), gehen wir bis zur
  // harten Voc-Grenze und kennzeichnen das gelb.
  if (maxStrings !== null && minStrings > maxStrings
    && maxPerStringHard !== null && maxPerStringEffective < maxPerStringHard) {
    maxPerStringEffective = maxPerStringHard
    mpptRangeLimited = true
    stringsByVoltage = Math.max(1, Math.ceil(modules / maxPerStringEffective))
    minStrings = Math.max(1, stringsByVoltage)
    if (stringsByCurrent !== null) minStrings = Math.max(minStrings, stringsByCurrent)
  }

  const distributionFor = (count) => {
    const base = Math.floor(modules / count)
    const remainder = modules % count
    return Array.from({ length: count }, (_, index) => base + (index < remainder ? 1 : 0))
  }

  let feasible = true
  let selected = minStrings
  let hint = ''
  if (maxStrings !== null && selected > maxStrings) {
    feasible = false
    if (maxStrings <= 0) {
      hint = 'Kein Anschluss verfügbar – die Module können nicht verschaltet werden.'
    } else if (stringsByCurrent !== null && maxStrings === stringsByCurrent) {
      hint = `${modules} Module brauchen mindestens ${minStrings} Strings, `
        + `die Strom-/Anschlussgrenzen lassen aber nur ${maxStrings} zu.`
    } else {
      hint = `${modules} Module brauchen mindestens ${minStrings} Strings, `
        + `es sind aber nur ${maxStrings} Anschlüsse verfügbar.`
    }
  } else {
    if (modules % selected !== 0) {
      const upper = maxStrings === null ? modules : maxStrings
      for (let candidate = selected + 1; candidate <= upper; candidate += 1) {
        if (modules % candidate === 0) {
          selected = candidate
          break
        }
      }
    }
    const even = modules % selected === 0
    if (!even) {
      const base = Math.floor(modules / selected)
      hint = `${modules} Module lassen sich nicht gleichmäßig auf ${selected} Strings `
        + `verteilen – z. B. ${selected} × ${base} oder ${selected} × ${base + 1} Module.`
    }
    if (selected > 1 && (modules - 1) % (selected - 1) === 0) {
      const smaller = (modules - 1) / (selected - 1)
      if (smaller <= maxPerStringEffective) {
        hint = `${modules} Module → ${selected} Strings à ${Math.floor(modules / selected)}, `
          + `oder ${modules - 1} Module als ${selected - 1} × ${smaller}.`
      }
    }
  }

  const distribution = distributionFor(selected)
  const modulesPerString = distribution.length ? Math.max(...distribution) : 0
  const voc = moduleType
    ? vocColdVoltage(moduleType, modulesPerString, tMin)
    : null
  if (mpptRangeLimited) {
    hint = `Gelb: Die bevorzugte Stringlänge hätte die MPPT-Anschlüsse überschritten. `
      + `Mit ${modulesPerString} Modulen in Reihe liegt die Arbeitsspannung an kalten, `
      + 'sonnigen Tagen über dem MPPT-Bereich – 1 Modul weniger pro String wäre optimal. '
      + hint
  }
  return {
    modules_per_string: modulesPerString,
    strings_parallel: selected,
    max_modules_per_string: maxPerStringHard,
    max_modules_per_string_mppt: maxPerStringMppt,
    mppt_range_limited: mpptRangeLimited,
    distribution,
    total_modules: modules,
    voc_cold_v: voc === null ? null : round(voc, 2),
    limited_by: limitedBy,
    feasible,
    even: modules % selected === 0,
    hint,
  }
}

/** Alte Signatur (Voltage only) – intern bleibt sie kompatibel. */
export function suggestStringLayout(totalModules, module, maxVoltageV, designMinTempC) {
  return suggestLayout(
    totalModules,
    module,
    { max_voltage_v: maxVoltageV, design_min_temp_c: designMinTempC },
    1,
  )
}

/** Nur die Spannungsprüfung eines einzelnen Anschlusses (für die Ampel). */
export function checkStringInput(input, inverter, site) {
  const normalized = normalizeStringInput(input, 1)
  const plannerLimit = asNumber(site?.planner?.design_max_voltage_v)
  const inverterLimit = asNumber(inverter?.max_dc_voltage_v)
  const voltageLimit = inverterLimit ?? plannerLimit
  const voltageLabel = inverterLimit !== null
    ? 'Wechselrichter'
    : plannerLimit !== null
      ? 'Planer-Annahme'
      : 'Wechselrichter'
  const { checks, result } = inputChecks(
    normalized, 1, '', site, inverter, voltageLimit, voltageLabel,
  )
  return {
    ...result,
    summary: `${normalized.modules} Module · ${normalized.module_type.name || 'Modultyp'}`,
    overall: worstStatus(checks.map((check) => check.status)),
    checks,
  }
}

function worstStatus(statuses) {
  const concrete = statuses.filter((status) => status !== STATUS_UNKNOWN)
  if (!concrete.length) return STATUS_UNKNOWN
  return concrete.reduce((best, status) => (
    SEVERITY[status] > SEVERITY[best] ? status : best
  ), STATUS_OK)
}

function point(key, label, value, unit, limit, status, message, lossPct = null) {
  const result = {
    key,
    label,
    value: value === null || value === undefined ? null : round(value, 2),
    unit,
    limit: limit === null || limit === undefined ? null : round(limit, 2),
    status,
    message,
  }
  if (lossPct !== null && lossPct !== undefined) result.loss_pct = round(lossPct, 2)
  return result
}

function limitPoint(key, label, value, unit, limit, mode, detail = '') {
  if (value === null || value === undefined || limit === null || limit === undefined) {
    return point(
      key, label, value, unit, limit, STATUS_UNKNOWN,
      `${label}: nicht geprüft – Datenblattwert fehlt`,
    )
  }
  const number = Number(value)
  const bound = Number(limit)
  let status = STATUS_OK
  if (mode === 'max_error') status = number > bound ? STATUS_ERROR : STATUS_OK
  else if (mode === 'max_warn_95') {
    status = number > bound ? STATUS_ERROR : number > bound * 0.95 ? STATUS_WARN : STATUS_OK
  } else if (mode === 'max_warn') status = number > bound ? STATUS_WARN : STATUS_OK
  else if (mode === 'min_warn') status = number < bound ? STATUS_WARN : STATUS_OK
  else if (mode === 'min_error') status = number < bound ? STATUS_ERROR : STATUS_OK
  const near = mode === 'max_warn_95' && status === STATUS_WARN
    ? ' – knapp an der Grenze (über 95 %), bei noch tieferen Temperaturen riskant'
    : ''
  const message = `${label}: ${formatNumber(number)} ${unit} – Grenze `
    + `${formatNumber(bound)} ${unit} ${SYMBOL[status]}${detail}${near}`
  return point(key, label, number, unit, bound, status, message)
}

function inputChecks(item, position, suffix, site, inverter, voltageLimit, voltageLabel) {
  const module = normalizeModuleData(item.module_type)
  const modules = Math.max(0, Math.round(Number(item.modules) || 0))
  const tMin = numberOr(site?.design_min_temp_c, -20)
  const tCellMax = numberOr(site?.design_max_cell_temp_c, 70)
  const tColdSunny = numberOr(site?.cold_sunny_cell_temp_c, COLD_SUNNY_CELL_TEMP_C)
  const labelSuffix = suffix ? ` (Anschluss ${position})` : ''
  const coldLabel = `Leerlaufspannung bei ${formatTemperature(tMin)}${labelSuffix}`
  const mppColdLabel = `MPP-Spannung bei ${formatTemperature(tColdSunny)} `
    + `(kalter Sonnentag)${labelSuffix}`
  const mppWarmLabel = `MPP-Spannung bei ${formatTemperature(tCellMax)}${labelSuffix}`
  const vocCold = vocColdVoltage(module, modules, tMin)
  const vmpCold = vmpAtTemperature(module, modules, tColdSunny)
  const vmpWarm = vmpAtTemperature(module, modules, tCellMax)
  const mpptMax = asNumber(inverter?.mppt_max_v)
  const keyFor = (base) => (suffix ? `${base}:${suffix}` : base)
  const vmpMin = limitPoint(keyFor('vmp_warm_min'), `${mppWarmLabel} (MPP-Bereich)`,
    vmpWarm, 'V', asNumber(inverter?.mppt_min_v), 'min_error')
  if (vmpMin.status === STATUS_ERROR) {
    vmpMin.message = `${mppWarmLabel}: ${formatNumber(vmpWarm)} V liegt unter der `
      + `MPP-Untergrenze von ${formatNumber(asNumber(inverter?.mppt_min_v))} V – `
      + `zu wenig Module in Reihe. ✗`
  }
  const vocStart = limitPoint(keyFor('voc_cold_start'), `${coldLabel} (Startspannung)`,
    vocCold, 'V', asNumber(inverter?.start_voltage_v), 'min_error')
  if (vocStart.status === STATUS_ERROR) {
    vocStart.message = `${coldLabel}: ${formatNumber(vocCold)} V liegt unter der `
      + `Startspannung von ${formatNumber(asNumber(inverter?.start_voltage_v))} V – `
      + `zu wenig Module in Reihe. ✗`
  }
  const vmpStart = limitPoint(keyFor('vmp_warm_start'),
    `${mppWarmLabel} (Startspannung)`, vmpWarm, 'V',
    asNumber(inverter?.start_voltage_v), 'min_error')
  if (vmpStart.status === STATUS_ERROR) {
    vmpStart.message = `${mppWarmLabel}: ${formatNumber(vmpWarm)} V liegt unter der `
      + `Startspannung von ${formatNumber(asNumber(inverter?.start_voltage_v))} V – `
      + `zu wenig Module in Reihe. ✗`
  }
  const vmpColdMax = limitPoint(
    keyFor('vmp_cold_max'), `${mppColdLabel} (oberer MPP-Bereich)`, vmpCold, 'V',
    mpptMax, 'max_warn',
  )
  if (vmpColdMax.status === STATUS_WARN) {
    vmpColdMax.message = `Ertragsverlust an kalten, sonnigen Tagen: die Arbeitsspannung `
      + `liegt über dem MPPT-Bereich (${formatNumber(vmpCold)} V > ${formatNumber(mpptMax)} V) – `
      + '1 Modul weniger pro String wäre optimal.'
    vmpColdMax.explanation = 'Die tiefste Auslegungstemperatur gilt nachts – dann ist '
      + 'keine Einstrahlung da und es fließt kein Strom. An kalten, sonnigen Tagen erwärmt '
      + `die Sonne die Zellen um 15–30 K über die Luft; deshalb prüfen wir die MPP-Spannung `
      + `hier bei ${formatTemperature(tColdSunny)}. Zwischen dem oberen MPPT-Bereich und der `
      + 'maximalen DC-Spannung entsteht kein Schaden, aber der Wechselrichter kann den '
      + 'optimalen Arbeitspunkt nicht einstellen. Die Voc-Grenze bleibt bei der tiefsten '
      + 'Temperatur.'
  }
  const checks = [
    limitPoint(keyFor('voc_cold_wr'), `${coldLabel} (${voltageLabel})`, vocCold, 'V',
      asNumber(voltageLimit), 'max_warn_95'),
    limitPoint(keyFor('voc_cold_module'), `${coldLabel} (Modul-Grenze)`, vocCold, 'V',
      asNumber(module.max_system_voltage_v), 'max_warn_95'),
    vmpMin,
    vocStart,
    vmpStart,
    vmpColdMax,
  ]
  return {
    checks,
    result: {
      input_id: item.id,
      modules,
      module_name: module.name || '',
      surface_id: item.surface_id || null,
      voc_cold_v: vocCold === null ? null : round(vocCold, 2),
      vmp_warm_v: vmpWarm === null ? null : round(vmpWarm, 2),
      vmp_cold_v: vmpCold === null ? null : round(vmpCold, 2),
      cold_sunny_cell_temp_c: tColdSunny,
      overall: worstStatus(checks.map((check) => check.status)),
      checks,
    },
  }
}

function azimuthDifference(first, second) {
  const diff = Math.abs(Number(first) - Number(second)) % 360
  return Math.min(diff, 360 - diff)
}

function orientationCheck(occupied, site) {
  if (occupied.length < 2) return null
  const surfaces = new Map((site?.planner?.surfaces || []).map((surface) => [surface.id, surface]))
  const known = occupied
    .filter((item) => item.surface_id && surfaces.has(item.surface_id))
    .map((item) => [item, surfaces.get(item.surface_id)])
  const label = 'Ausrichtung der parallelen Strings'
  if (known.length < 2) {
    return point(
      'orientation_mix', label, null, '', null, STATUS_UNKNOWN,
      `${label}: nicht geprüft – Flächenzuordnung fehlt`,
    )
  }
  let worst = null
  for (let i = 0; i < known.length; i += 1) {
    for (let j = i + 1; j < known.length; j += 1) {
      const surfaceA = known[i][1]
      const surfaceB = known[j][1]
      const difference = Math.max(
        azimuthDifference(surfaceA.azimuth, surfaceB.azimuth),
        Math.abs(Number(surfaceA.tilt) - Number(surfaceB.tilt)),
      )
      if (!worst || difference > worst.difference) {
        worst = { surfaceA, surfaceB, difference }
      }
    }
  }
  if (!worst) return null
  if (worst.difference > 20) {
    return point(
      'orientation_mix', label, round(worst.difference, 1), '°', 20, STATUS_OK,
      'Verschiedene Ausrichtungen parallel sind erlaubt: '
      + `„${worst.surfaceA.name}“ (${formatNumber(worst.surfaceA.azimuth, 0)}°/`
      + `${formatNumber(worst.surfaceA.tilt, 0)}°) und „${worst.surfaceB.name}“ `
      + `(${formatNumber(worst.surfaceB.azimuth, 0)}°/`
      + `${formatNumber(worst.surfaceB.tilt, 0)}°). Rechne mit einem geringen `
      + 'Ertragsverlust, weil die Strings nicht gleichzeitig ihren besten Punkt treffen.',
    )
  }
  return point(
    'orientation_mix', label, round(worst.difference, 1), '°', 20, STATUS_OK,
    'Alle parallelen Strings sind ähnlich ausgerichtet '
    + `(größter Unterschied ${formatNumber(worst.difference, 0)}°).`,
  )
}

/** Eine Reihenschaltung über zwei Ausrichtungen (ein String, zwei Flächen). */
function seriesOrientationCheck(occupied, site) {
  const surfaces = new Map((site?.planner?.surfaces || []).map((surface) => [surface.id, surface]))
  let worst = null
  for (const item of occupied) {
    const ids = Array.isArray(item.surface_ids) && item.surface_ids.length
      ? item.surface_ids
      : (item.surface_id ? [item.surface_id] : [])
    const known = ids.map((id) => surfaces.get(String(id))).filter(Boolean)
    if (known.length < 2) continue
    for (let i = 0; i < known.length; i += 1) {
      for (let j = i + 1; j < known.length; j += 1) {
        const difference = Math.max(
          azimuthDifference(known[i].azimuth, known[j].azimuth),
          Math.abs(Number(known[i].tilt) - Number(known[j].tilt)),
        )
        if (!worst || difference > worst.difference) {
          worst = { surfaceA: known[i], surfaceB: known[j], difference }
        }
      }
    }
  }
  if (!worst || worst.difference <= 20) return null
  return point(
    'series_orientation', 'Ausrichtung in Reihe', round(worst.difference, 1), '°', 20,
    STATUS_WARN,
    'In Reihe über zwei Ausrichtungen: '
    + `„${worst.surfaceA.name}“ und „${worst.surfaceB.name}“ liegen `
    + `${formatNumber(worst.difference, 0)}° auseinander. Ein String hat nur einen `
    + 'Arbeitspunkt – das kostet Ertrag. Besser parallel auf zwei Anschlüsse verteilen '
    + 'oder je Ausrichtung einen eigenen MPPT nutzen.',
  )
}

function sumOrNull(values) {
  if (values.some((value) => value === null)) return null
  return values.reduce((sum, value) => sum + Number(value), 0)
}

/** Prüft einen MPPT (inklusive Ampel-Gesamtstatus). */
export function checkMpptStrings(mppt, inverter, site) {
  const entry = {
    mppt_id: mppt?.id || '',
    mppt_name: mppt?.name || '',
    inverter_id: inverter?.id || '',
    inverter_name: inverter?.name || '',
    overall: STATUS_UNKNOWN,
    summary: '',
    checks: [],
    inputs: [],
  }
  const allInputs = Array.isArray(mppt?.inputs) && mppt.inputs.length
    ? mppt.inputs
    : normalizeStringInputs(mppt)
  const occupied = allInputs.filter((item) => Math.max(0, Number(item.modules) || 0) > 0)
  if (!occupied.length) {
    entry.summary = `Keine Verschaltung hinterlegt · ${formatNumber(mppt?.power_kwp, 2)} kWp`
    return entry
  }

  const inputCount = Number.isFinite(Number(mppt?.input_count)) && Number(mppt.input_count) >= 1
    ? Math.round(Number(mppt.input_count))
    : Math.max(1, Math.round(Number(inverter?.inputs_per_mppt) || 2))
  const plannerLimit = asNumber(site?.planner?.design_max_voltage_v)
  const inverterLimit = asNumber(inverter?.max_dc_voltage_v)
  const voltageLimit = inverterLimit ?? plannerLimit
  const voltageLabel = inverterLimit !== null
    ? 'Wechselrichter'
    : plannerLimit !== null
      ? 'Planer-Annahme'
      : 'Wechselrichter'

  const checks = []
  const inputResults = []
  const multiple = occupied.length > 1
  occupied.forEach((item, index) => {
    const suffix = multiple ? String(item.id || `input_${index + 1}`) : ''
    const { checks: itemChecks, result } = inputChecks(
      item, index + 1, suffix, site, inverter, voltageLimit, voltageLabel,
    )
    checks.push(...itemChecks)
    inputResults.push(result)
  })

  const modules = occupied.map((item) => normalizeModuleData(item.module_type))
  const iscTotal = sumOrNull(modules.map((module) => iscHot(module, numberOr(site?.design_max_cell_temp_c, 70))))
  const impTotal = sumOrNull(modules.map((module) => asNumber(module.imp_a)))
  const limitShort = asNumber(mppt?.max_short_circuit_current_a)
    ?? asNumber(inverter?.max_short_circuit_current_a)
  const limitCurrent = asNumber(mppt?.max_input_current_a)
    ?? asNumber(inverter?.max_input_current_a)
  const iscLabel = `Kurzschlussstrom bei ${formatTemperature(numberOr(site?.design_max_cell_temp_c, 70))}`
  checks.push(limitPoint('isc_total', iscLabel, iscTotal, 'A', limitShort, 'max_error'))

  if (impTotal === null || limitCurrent === null || impTotal <= 0) {
    const status = impTotal === null || limitCurrent === null ? STATUS_UNKNOWN : STATUS_OK
    checks.push(point(
      'imp_total', 'Eingangsstrom bei voller Sonne', impTotal, 'A', limitCurrent,
      status,
      status === STATUS_UNKNOWN
        ? 'Eingangsstrom: nicht geprüft – Datenblattwert fehlt'
        : `Eingangsstrom: ${formatNumber(impTotal)} A – Grenze `
          + `${formatNumber(limitCurrent)} A ${SYMBOL[status]}`,
    ))
  } else {
    const lossPct = Math.max(0, (1 - limitCurrent / impTotal) * 100)
    const status = impTotal > limitCurrent ? STATUS_ERROR : STATUS_OK
    const detail = status === STATUS_ERROR
      ? ` · die Stromsumme liegt über der Grenze – Strings aufteilen oder einen `
        + 'Wechselrichter mit mehr Eingangsstrom wählen'
      : ''
    checks.push(point(
      'imp_total', 'Eingangsstrom bei voller Sonne', impTotal, 'A', limitCurrent,
      status,
      `Eingangsstrom: ${formatNumber(impTotal)} A – Grenze `
      + `${formatNumber(limitCurrent)} A ${SYMBOL[status]}${detail}`,
      status === STATUS_ERROR ? lossPct : null,
    ))
  }

  if (occupied.length > inputCount) {
    checks.push(point(
      'input_count', 'Belegte Anschlüsse', occupied.length, 'Anschlüsse', inputCount,
      STATUS_ERROR,
      `${occupied.length} Strings an ${inputCount} Anschlüssen: Das ist elektrisch nicht `
      + 'zulässig – pro MPPT sind nur so viele Strings erlaubt, wie das Datenblatt als '
      + 'Eingänge nennt. Strings zusammenfassen oder einen anderen MPPT/Wechselrichter '
      + 'verwenden.',
    ))
  } else {
    checks.push(point(
      'input_count', 'Belegte Anschlüsse', occupied.length, 'Anschlüsse', inputCount,
      STATUS_OK, `${occupied.length} von ${inputCount} Anschlüssen belegt.`,
    ))
  }

  if (occupied.length > 1) {
    const counts = [...new Set(occupied.map((item) => Math.round(Number(item.modules) || 0)))]
      .sort((a, b) => b - a)
    const modules = occupied.map((item) => normalizeModuleData(item.module_type))
    const sameModule = modules.every((module) => (
      (module.id || module.name) === (modules[0].id || modules[0].name)
    ))
    const vmpValues = occupied.map((item, index) => (
      vmpAtTemperature(modules[index], item.modules, 25)
    ))
    const known = vmpValues.filter((value) => value !== null && Number.isFinite(value))
    const joined = counts.length === 2
      ? `${counts[0]} und ${counts[1]}`
      : `${counts.slice(0, -1).join(', ')} und ${counts[counts.length - 1]}`
    if (known.length !== vmpValues.length) {
      checks.push(point(
        'parallel_length', 'Gleich lange Strings', counts[0], 'Module',
        counts[counts.length - 1], STATUS_UNKNOWN,
        `Strings ${joined} Module – Spannung nicht geprüft, weil Vmp im Datenblatt fehlt.`,
      ))
    } else {
      const maxVmp = Math.max(...known)
      const minVmp = Math.min(...known)
      const difference = maxVmp > 0 ? ((maxVmp - minVmp) / maxVmp) * 100 : 0
      let status = STATUS_OK
      let message
      if (difference > 10) {
        status = STATUS_ERROR
        message = `Nicht parallel schalten: Die String-Spannung unterscheidet sich um `
          + `${formatNumber(difference)} % (Grenze 10 %). ${joined} Module – `
          + 'gleiche Länge und gleicher Modultyp sind nötig, sonst je Ausrichtung ein eigener MPPT.'
      } else if (difference > 5) {
        status = STATUS_WARN
        message = `Ertragsverlust durch ungleiche Strings: Die String-Spannung unterscheidet `
          + `sich um ${formatNumber(difference)} % (grün bis 5 %, gelb bis 10 %). `
          + `${joined} Module – gleiche Länge und gleicher Modultyp wären besser.`
      } else if (counts.length === 1 && sameModule) {
        message = `Alle parallelen Strings sind gleich lang (${counts[0]} Module) und nutzen `
          + 'denselben Modultyp.'
      } else {
        message = `Strings mit ${joined} Modulen bzw. unterschiedlichem Modultyp: `
          + `Die Spannung passt trotzdem (Unterschied ${formatNumber(difference)} %).`
      }
      checks.push(point(
        'parallel_length', 'Gleich lange Strings', counts[0], 'Module',
        counts[counts.length - 1], status, message,
      ))
      checks.push(point(
        'parallel_voltage', 'Spannung der parallelen Strings',
        round(maxVmp, 1), 'V', round(minVmp, 1), status,
        `String-Spannung bei 25 °C: ${formatNumber(minVmp)}–${formatNumber(maxVmp)} V `
        + `(Unterschied ${formatNumber(difference)} %).`,
      ))
    }
  }
  const orientation = orientationCheck(occupied, site)
  if (orientation) checks.push(orientation)
  const seriesOrientation = seriesOrientationCheck(occupied, site)
  if (seriesOrientation) checks.push(seriesOrientation)

  const totalModules = occupied.reduce((sum, item) => sum + Math.round(Number(item.modules) || 0), 0)
  const kwp = round(occupied.reduce((sum, item) => (
    sum + Math.max(0, Number(item.modules) || 0) * Number(normalizeModuleData(item.module_type).wp || 0) / 1000
  ), 0), 3)
  const firstModule = modules[0]
  const sameModule = modules.every((module) => (
    (module.id || module.name) === (firstModule.id || firstModule.name)
  ))
  const sameLength = new Set(occupied.map((item) => Math.round(Number(item.modules) || 0))).size === 1
  const summary = sameLength && sameModule
    ? `${occupied.length} × ${Math.round(Number(occupied[0].modules) || 0)} Module = ${formatNumber(kwp, 2)} kWp`
    : `${occupied.map((item) => Math.round(Number(item.modules) || 0)).join(' + ')} Module = ${formatNumber(kwp, 2)} kWp`

  entry.summary = summary
  entry.module_name = sameModule ? firstModule.name || '' : ''
  entry.modules_per_string = Math.max(...occupied.map((item) => Math.round(Number(item.modules) || 0)))
  entry.strings_parallel = occupied.length
  entry.total_modules = totalModules
  entry.kwp = kwp
  entry.power_kwp = kwp
  entry.input_count = inputCount
  entry.occupied_inputs = occupied.length
  entry.inputs = inputResults
  entry.checks = checks
  entry.overall = worstStatus([
    ...checks.map((check) => check.status),
    ...inputResults.map((result) => result.overall),
  ])
  return entry
}

function normalizeAzimuth(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return 0
  return ((number % 360) + 360) % 360
}

/**
 * Gruppiert Flächen nach Ausrichtung (Azimut ±20°, Neigung ±10°).  Die
 * Reihenfolge bleibt stabil, damit Vorschläge reproduzierbar sind.
 */
export function groupSurfacesByOrientation(surfaces, options = {}) {
  const azimuthTolerance = Number(options.azimuthTolerance ?? 20)
  const tiltTolerance = Number(options.tiltTolerance ?? 10)
  const groups = []
  for (const surface of surfaces || []) {
    const modules = Math.max(0, Math.round(Number(surface?.modules ?? surface?.count) || 0))
    if (!modules) continue
    const azimuth = normalizeAzimuth(surface?.azimuth)
    const tilt = Number(surface?.tilt) || 0
    let group = groups.find((item) => (
      azimuthDifference(item.azimuth, azimuth) <= azimuthTolerance
      && Math.abs(item.tilt - tilt) <= tiltTolerance
    ))
    if (!group) {
      group = { key: `${Math.round(azimuth)}|${Math.round(tilt)}`, azimuth, tilt, surfaces: [] }
      groups.push(group)
    }
    group.surfaces.push({ ...surface, modules, azimuth, tilt })
  }
  return groups
}

export function minModulesForMppt(module, inverter, mppt, tMin, tMax) {
  const vmpHot = vmpAtTemperature(module, 1, tMax)
  const vocCold = vocColdVoltage(module, 1, tMin)
  const minVmp = asNumber(mppt?.mppt_min_v) ?? asNumber(inverter?.mppt_min_v)
  const start = asNumber(inverter?.start_voltage_v)
  let needed = 1
  if (minVmp && vmpHot) needed = Math.max(needed, Math.ceil(minVmp / vmpHot))
  if (start && vocCold) needed = Math.max(needed, Math.ceil(start / vocCold))
  return needed
}

function moduleCurrent(module, tMax) {
  const imp = asNumber(module?.imp_a)
  const hotIsc = iscHot(module, tMax)
  return { imp, isc: hotIsc }
}

/**
 * Vorschlag für die Verschaltung: Flächen nach Ausrichtung gruppieren,
 * gleich lange Strings bilden und die Gruppen auf die vorhandenen MPPTs
 * verteilen.  Restflächen werden entweder mit einer gleich ausgerichteten
 * Fläche in Reihe gelegt oder als „nicht anschließbar“ gemeldet.
 *
 * ``surfaces``: [{id, name, azimuth, tilt, modules, module_type}]
 * ``inverter``: {max_dc_voltage_v, mppt_min_v, start_voltage_v, mppts:[...]}
 */
export function suggestStringPlan(surfaces, inverter, options = {}) {
  const tMin = Number(options.design_min_temp_c ?? -20)
  const tMax = Number(options.design_max_cell_temp_c ?? 70)
  const tColdSunny = Number(
    options.cold_sunny_cell_temp_c ?? COLD_SUNNY_CELL_TEMP_C,
  )
  const maxVoltage = asNumber(options.max_voltage_v) ?? asNumber(inverter?.max_dc_voltage_v)
  // Optional: Flächen mit relevantem Teilschatten. Dann werden verschattete
  // und unverschattete Strings möglichst auf verschiedene MPPTs gelegt – aber
  // nur, wenn das ohne Nachteil (gleiche Länge/Ausrichtung, keine neue
  // Verletzung) möglich ist. Ohne die Option bleibt der Vorschlag unverändert.
  const shadedSurfaceIds = new Set(
    (options.shaded_surface_ids || []).map((id) => String(id)),
  )
  const isShadedSurface = (surfaceId) => shadedSurfaceIds.has(String(surfaceId))
  const mppts = (inverter?.mppts || []).map((mppt, index) => ({
    mppt,
    index,
    inputCount: Math.max(1, Math.round(Number(mppt?.input_count ?? inverter?.inputs_per_mppt) || 2)),
    limitCurrent: asNumber(mppt?.max_input_current_a) ?? asNumber(inverter?.max_input_current_a),
    limitShort: asNumber(mppt?.max_short_circuit_current_a)
      ?? asNumber(inverter?.max_short_circuit_current_a),
    units: [],
    groups: [],
    imp: 0,
    isc: 0,
    status: STATUS_OK,
    warnings: [],
  }))
  const unassigned = []
  if (!mppts.length) {
    return {
      mppts: [],
      unassigned: (surfaces || []).map((surface) => ({
        surface_id: surface.id,
        name: surface.name,
        modules: Number(surface.modules ?? surface.count) || 0,
        reason: 'Kein MPPT vorhanden – zuerst einen Wechselrichter wählen.',
      })),
      feasible: false,
      message: 'Mit diesem Wechselrichter so nicht möglich: Es ist kein MPPT vorhanden.',
    }
  }
  const groups = groupSurfacesByOrientation(surfaces)
  const minNeededByMppt = groups.map((group) => {
    const moduleType = normalizeModuleData(group.surfaces[0].module_type)
    return Math.min(...mppts.map((entry) => (
      minModulesForMppt(moduleType, inverter, entry.mppt, tMin, tMax)
    )))
  })

  groups.forEach((group, groupIndex) => {
    const moduleType = normalizeModuleData(group.surfaces[0].module_type)
    const hardMaxSeries = maxModulesPerString(moduleType, maxVoltage, tMin)
      ?? Math.max(...group.surfaces.map((surface) => surface.modules))
    const mpptMaxSeries = mppts
      .map((entry) => maxModulesForMpptRange(
        moduleType,
        entry.mppt?.mppt_max_v ?? inverter?.mppt_max_v,
        tColdSunny,
      ))
      .filter((value) => value !== null)
    const preferredMaxSeries = mpptMaxSeries.length
      ? Math.min(hardMaxSeries, Math.min(...mpptMaxSeries))
      : hardMaxSeries
    const maxSeries = hardMaxSeries
    const minNeeded = minNeededByMppt[groupIndex] || 1
    const eligible = group.surfaces.filter((surface) => surface.modules >= minNeeded)
    let commonLength = preferredMaxSeries
    if (eligible.length) {
      commonLength = Math.min(preferredMaxSeries, Math.min(...eligible.map((surface) => surface.modules)))
    }
    commonLength = Math.max(1, Math.round(commonLength))
    const units = []
    const leftovers = []
    for (const surface of group.surfaces) {
      let remaining = surface.modules
      if (remaining >= minNeeded && remaining >= commonLength) {
        while (remaining >= commonLength) {
          units.push({
            surface_ids: [String(surface.id)],
            surface_names: [surface.name || surface.id],
            modules: commonLength,
            mode: 'parallel',
            shaded: isShadedSurface(surface.id),
          })
          remaining -= commonLength
        }
      }
      if (remaining > 0) leftovers.push({ surface, modules: remaining })
    }
    const restModules = leftovers.reduce((sum, item) => sum + item.modules, 0)
    if (restModules > 0 && restModules >= minNeeded && restModules <= preferredMaxSeries) {
      units.push({
        surface_ids: leftovers.map((item) => String(item.surface.id)),
        surface_names: leftovers.map((item) => item.surface.name || item.surface.id),
        modules: restModules,
        mode: 'series',
        shaded: leftovers.some((item) => isShadedSurface(item.surface.id)),
      })
    } else if (restModules > preferredMaxSeries) {
      // Sehr große Restmenge: in Stringlängen aufteilen, der letzte Rest wird
      // gemeldet, wenn er die Mindestspannung nicht mehr erreicht.
      let remaining = restModules
      const ids = leftovers.map((item) => String(item.surface.id))
      const names = leftovers.map((item) => item.surface.name || item.surface.id)
      while (remaining >= minNeeded) {
        const take = Math.min(preferredMaxSeries, remaining)
        units.push({
          surface_ids: ids,
          surface_names: names,
          modules: take,
          mode: 'series',
          shaded: ids.some((id) => isShadedSurface(id)),
        })
        remaining -= take
      }
      if (remaining > 0) {
        unassigned.push({
          surface_id: ids[ids.length - 1],
          name: names[names.length - 1],
          modules: remaining,
          reason: `Rest von ${remaining} Modulen – zu wenig Module in Reihe (mind. ${minNeeded}).`,
        })
      }
    } else if (restModules > 0) {
      for (const item of leftovers) {
        // Kleine Restfläche mit einem vorhandenen gleich ausgerichteten
        // String in Reihe legen (z. B. 10 + 4 = 14 Module). Das geht nur,
        // wenn die Spannung passt und keine ungleich langen Parallelstrings
        // übrig bleiben.
        const index = units.findIndex((unit) => (
          unit.mode === 'parallel'
          && unit.modules + item.modules <= preferredMaxSeries
        ))
        if (index >= 0) {
          const base = units[index]
          const mergedModules = base.modules + item.modules
          const remaining = units
            .filter((_unit, unitIndex) => unitIndex !== index)
            .map((unit) => unit.modules)
          if (remaining.every((modules) => modules === mergedModules)) {
            units.splice(index, 1)
            units.push({
              surface_ids: [...new Set([...base.surface_ids, String(item.surface.id)])],
              surface_names: [
                ...new Set([...base.surface_names, item.surface.name || item.surface.id]),
              ],
              modules: mergedModules,
              mode: 'series',
              shaded: Boolean(base.shaded) || isShadedSurface(item.surface.id),
            })
            continue
          }
        }
        unassigned.push({
          surface_id: String(item.surface.id),
          name: item.surface.name || item.surface.id,
          modules: item.modules,
          reason: `${item.modules} Module – zu wenig Module in Reihe (mind. ${minNeeded}) `
            + 'und keine gleich ausgerichtete Fläche zum Ergänzen. Weglassen, '
            + 'zweiter Wechselrichter oder Mikro-Wechselrichter/Optimierer.',
        })
      }
    }
    if (!units.length) return
    const fits = (entry, unitList) => {
      const imp = unitList.reduce((sum, unit) => sum + (moduleCurrent(moduleType, tMax).imp || 0), 0)
      const isc = unitList.reduce((sum, unit) => sum + (moduleCurrent(moduleType, tMax).isc || 0), 0)
      return entry.units.length + unitList.length <= entry.inputCount
        && (entry.limitCurrent === null || entry.imp + imp <= entry.limitCurrent + 1e-9)
        && (entry.limitShort === null || entry.isc + isc <= entry.limitShort + 1e-9)
    }
    const emptyMppts = mppts.filter((entry) => entry.groups.length === 0)
    const isShadedUnit = (unit) => Boolean(unit.shaded)
    const sameShade = (entry, shade) => entry.groups.length === 0
      || entry.groups.every((item) => item.units.every((unit) => isShadedUnit(unit) === shade))
    const chooseTarget = (unitList, excluded = null) => {
      const allShaded = unitList.every(isShadedUnit)
      const allClear = unitList.every((unit) => !isShadedUnit(unit))
      const shade = allShaded ? true : allClear ? false : null
      const fitting = mppts.filter((entry) => (
        (!excluded || !excluded.has(entry)) && fits(entry, unitList)
      ))
      if (!fitting.length) return null
      const shadeMatches = shade === null
        ? []
        : fitting.filter((entry) => sameShade(entry, shade))
      return shadeMatches[0]
        || fitting.find((entry) => (
          entry.groups.some((item) => item.group.key === group.key)
        ))
        || fitting[0]
    }
    const assignUnits = (destination, unitList) => {
      const current = moduleCurrent(moduleType, tMax)
      destination.units.push(...unitList)
      destination.imp += unitList.length * (current.imp || 0)
      destination.isc += unitList.length * (current.isc || 0)
      destination.groups.push({
        group,
        moduleType,
        units: unitList,
        shaded: unitList.every(isShadedUnit),
      })
    }
    // Für das Trennen nach Teilschatten nur gleichwertige Ziele: ein freier
    // MPPT oder derselbe Ausrichtungs-Block. So wird nie eine schlechtere
    // Mischung gewählt, nur um Schatten zu trennen.
    const chooseSplitTarget = (unitList, excluded = null) => {
      const shade = unitList.every(isShadedUnit)
      const fitting = mppts.filter((entry) => (
        (!excluded || !excluded.has(entry)) && fits(entry, unitList)
      ))
      return fitting.find((entry) => (
        sameShade(entry, shade)
        && (
          entry.groups.length === 0
          || entry.groups.every((item) => item.group.key === group.key)
        )
      )) || null
    }

    // Verschattete und unverschattete Strings möglichst trennen, wenn beide
    // Gruppen für sich einen passenden MPPT finden. Sonst bleibt die
    // bisherige, elektrisch geprüfte Verschaltung bestehen.
    const shadedUnits = units.filter(isShadedUnit)
    const clearUnits = units.filter((unit) => !isShadedUnit(unit))
    if (shadedUnits.length && clearUnits.length && shadedSurfaceIds.size) {
      let shadedTarget = chooseSplitTarget(shadedUnits)
      let clearTarget = shadedTarget
        ? chooseSplitTarget(clearUnits, new Set([shadedTarget]))
        : chooseSplitTarget(clearUnits)
      if (!shadedTarget && clearTarget) {
        shadedTarget = chooseSplitTarget(shadedUnits, new Set([clearTarget]))
      }
      if (shadedTarget && clearTarget && shadedTarget !== clearTarget) {
        assignUnits(shadedTarget, shadedUnits)
        assignUnits(clearTarget, clearUnits)
        return
      }
    }

    let target = chooseTarget(units)
    // Lieber eine ganze Ausrichtung auf einen freien MPPT legen (die Prüfung
    // meldet dann den Strom) als die Gruppe über mehrere MPPTs zu zersplittern.
    if (!target && emptyMppts.length) target = emptyMppts[0]
    if (!target) {
      // Gruppe auf mehrere MPPTs aufteilen (gleiche Ausrichtung, Parallelstrings).
      for (const unit of units) {
        const destination = chooseTarget([unit])
        if (!destination) {
          unassigned.push({
            surface_id: unit.surface_ids[0],
            name: unit.surface_names[0],
            modules: unit.modules,
            reason: 'Kein MPPT hat mehr Stromreserve – zweiter Wechselrichter nötig.',
          })
          continue
        }
        assignUnits(destination, [unit])
      }
      return
    }
    assignUnits(target, units)
  })

  const resultMppts = mppts.map((entry) => {
    const unitEntries = entry.groups.flatMap((groupEntry) => (
      groupEntry.units.map((unit) => ({ unit, moduleType: groupEntry.moduleType }))
    ))
    const strings = unitEntries.length
    const shadedStrings = unitEntries.filter((item) => item.unit.shaded).length
    const shadowMixed = shadedStrings > 0 && shadedStrings < strings
    const shadowNote = shadowMixed
      ? `„${entry.mppt?.name || `MPPT ${entry.index + 1}`}“: Verschattete und `
        + 'unverschattete Strings parallel am selben MPPT – das kostet zusätzlich '
        + 'Ertrag. Wenn ein anderer MPPT frei ist, die Strings dort getrennt '
        + 'anschließen; sonst bleibt es bei dieser Verschaltung und nur der '
        + 'Hinweis erscheint.'
      : ''
    const modules = unitEntries.reduce((sum, item) => sum + item.unit.modules, 0)
    const kwp = round(unitEntries.reduce((sum, item) => (
      sum + item.unit.modules * Number(item.moduleType.wp || 0) / 1000
    ), 0), 3)
    const warnings = []
    let status = STATUS_OK
    if (strings > entry.inputCount) {
      status = STATUS_ERROR
      warnings.push(`${strings} Strings an ${entry.inputCount} Anschlüssen – das ist `
        + 'elektrisch nicht zulässig. Stringzahl reduzieren oder einen anderen MPPT '
        + 'bzw. Wechselrichter wählen.')
    }
    for (const groupEntry of entry.groups) {
      for (const unit of groupEntry.units) {
        const vmpHot = vmpAtTemperature(groupEntry.moduleType, unit.modules, tMax)
        const vocCold = vocColdVoltage(groupEntry.moduleType, unit.modules, tMin)
        const minV = asNumber(entry.mppt?.mppt_min_v) ?? asNumber(inverter?.mppt_min_v)
        const start = asNumber(inverter?.start_voltage_v)
        if (minV && vmpHot !== null && vmpHot < minV) {
          status = STATUS_ERROR
          warnings.push(`${unit.modules} Module in Reihe sind zu wenig: ${formatNumber(vmpHot)} V `
            + `bei ${formatTemperature(tMax)} < ${formatNumber(minV)} V MPP-Untergrenze.`)
        }
        if (start && vocCold !== null && vocCold < start) {
          status = STATUS_ERROR
          warnings.push(`${unit.modules} Module in Reihe erreichen die Startspannung nicht `
            + `(${formatNumber(vocCold)} V kalt < ${formatNumber(start)} V).`)
        }
      }
    }
    if (entry.limitCurrent !== null && entry.imp > entry.limitCurrent) {
      status = STATUS_ERROR
      warnings.push(`Summe der Ströme ${formatNumber(entry.imp)} A > ${formatNumber(entry.limitCurrent)} A.`)
    }
    if (entry.limitShort !== null && entry.isc > entry.limitShort) {
      status = STATUS_ERROR
      warnings.push(`Summe der Kurzschlussströme ${formatNumber(entry.isc)} A > `
        + `${formatNumber(entry.limitShort)} A.`)
    }
    const parallel = entry.groups.flatMap((groupEntry) => groupEntry.units
      .filter((unit) => unit.mode === 'parallel'))
    const series = entry.groups.flatMap((groupEntry) => groupEntry.units
      .filter((unit) => unit.mode === 'series'))
    let message
    if (!strings) {
      message = 'Keine Strings zugeordnet.'
    } else {
      const parts = []
      if (parallel.length) {
        parts.push(`${parallel.length} × ${parallel[0].modules} Module parallel `
          + `(${parallel.map((unit) => unit.surface_names.join(' + ')).join(', ')})`)
      }
      if (series.length) {
        parts.push(`${series.length} Reihe${series.length === 1 ? '' : 'n'} über mehrere Flächen `
          + `(${series.map((unit) => `${unit.surface_names.join(' + ')} = ${unit.modules}`).join(', ')})`)
      }
      message = parts.join(' · ')
    }
    return {
      mppt_id: entry.mppt?.id || '',
      name: entry.mppt?.name || `MPPT ${entry.index + 1}`,
      strings,
      modules,
      kwp,
      input_count: entry.inputCount,
      groups: entry.groups.map((groupEntry) => ({
        azimuth: round(groupEntry.group.azimuth, 1),
        tilt: round(groupEntry.group.tilt, 1),
        units: groupEntry.units.map((unit) => ({
          surface_ids: unit.surface_ids,
          surface_names: unit.surface_names,
          modules: unit.modules,
          mode: unit.mode,
          shaded: Boolean(unit.shaded),
          strings: 1,
        })),
      })),
      status,
      warnings,
      message,
      shadow_mixed: shadowMixed,
      shadow_note: shadowNote,
    }
  })

  const feasible = unassigned.length === 0
    && resultMppts.every((entry) => entry.status !== STATUS_ERROR)
  const errorMppts = resultMppts.filter((entry) => entry.status === STATUS_ERROR)
  const message = feasible
    ? (resultMppts.every((entry) => entry.status === STATUS_OK)
      ? 'Der Vorschlag passt zu diesem Wechselrichter.'
      : 'Der Vorschlag ist möglich, aber mit gelben Hinweisen – bitte prüfen.')
    : `Mit diesem Wechselrichter so nicht möglich: ${[
      ...errorMppts.flatMap((entry) => entry.warnings),
      ...unassigned.map((item) => `${item.name}: ${item.reason}`),
    ].slice(0, 3).join(' ')}`
  return {
    mppts: resultMppts,
    unassigned,
    feasible,
    message,
    shadow_notes: resultMppts
      .filter((entry) => entry.shadow_mixed)
      .map((entry) => ({
        mppt_id: entry.mppt_id,
        name: entry.name,
        text: entry.shadow_note,
      })),
    total_modules: (surfaces || []).reduce((sum, surface) => (
      sum + Math.max(0, Math.round(Number(surface.modules ?? surface.count) || 0))
    ), 0),
  }
}

/** Alternativen aus der Vorlagenliste: mehr MPPTs in passender kW-Klasse. */
export function inverterAlternativeSuggestions(templates, kwp, minMppts = 0, limit = 3) {
  const list = (templates || []).filter((template) => (
    (template.mppts?.length || 0) > minMppts
    && Number(template.ac_power_kw || 0) >= Number(kwp || 0) * 0.6
    && Number(template.ac_power_kw || 0) <= Math.max(Number(kwp || 0) * 2.5, 10)
  ))
  return list
    .sort((a, b) => (
      Math.abs(Number(a.ac_power_kw) - Number(kwp)) - Math.abs(Number(b.ac_power_kw) - Number(kwp))
      || Number(b.mppts?.length || 0) - Number(a.mppts?.length || 0)
    ))
    .slice(0, limit)
    .map((template) => ({
      id: template.id,
      label: `${template.manufacturer} ${template.model}`,
      ac_power_kw: Number(template.ac_power_kw || 0),
      mppts: template.mppts?.length || 0,
    }))
}

/** Prüft alle MPPTs einer Anlage. */
export function checkSiteStrings(site) {
  const mppts = []
  for (const inverter of site?.inverters || []) {
    for (const mppt of inverter.mppts || []) {
      mppts.push(checkMpptStrings(mppt, inverter, site))
    }
  }
  return {
    design_min_temp_c: Number(site?.design_min_temp_c ?? -20),
    cold_sunny_cell_temp_c: Number(
      site?.cold_sunny_cell_temp_c ?? COLD_SUNNY_CELL_TEMP_C,
    ),
    design_max_cell_temp_c: Number(site?.design_max_cell_temp_c ?? 70),
    planner_max_voltage_v: site?.planner?.design_max_voltage_v ?? null,
    overall: worstStatus(mppts.map((entry) => entry.overall)),
    mppts,
  }
}

export function statusLabel(status) {
  if (status === STATUS_ERROR) return 'Rot – bitte prüfen'
  if (status === STATUS_WARN) return 'Gelb – grenzwertig'
  if (status === STATUS_OK) return 'Grün – alles im Rahmen'
  return 'Grau – nicht geprüft'
}

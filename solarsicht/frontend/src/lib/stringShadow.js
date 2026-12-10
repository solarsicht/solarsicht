/**
 * Teilschatten je String – Planungshinweise für den Dialog und das PDF.
 *
 * Grundlage sind die Modulschatten aus ``roofShadow.js``. Das Modell ist
 * bewusst einfach und nur als Größenordnung gedacht:
 *
 * - Ein Modul gilt als teilverschattet, sobald es im Jahresverlauf überhaupt
 *   nennenswert Schatten bekommt (``annualPct`` > ``MIN_MODULE_SHADE_PCT``).
 * - Sobald ein Modul im String Schatten hat, liefert der String über die
 *   Bypass-Diode näherungsweise nur noch den Anteil der unverschatteten
 *   Module. Der dadurch entstehende Verlust wird mit dem Anteil der Zeit
 *   gewichtet, in dem das Modul Schatten hat (``annualShadePct``). Abzüglich
 *   des ohnehin vorhandenen Direktschattens bleibt der Mismatch-Mehrverlust.
 * - Liegt an demselben MPPT ein unverschatteter String parallel, verliert
 *   dieser zusätzlich einen kleinen Anteil. Dafür gilt die dokumentierte
 *   Annahme ``PARALLEL_MISMATCH_SHARE = 25 %`` des Mismatch-Verlusts des
 *   verschatteten Strings.
 *
 * Die Funktionen sind framework-frei und werden mit ``node --test`` geprüft.
 */

import { compassName } from './plannerGeometry.js'
import {
  minModulesForMppt,
  vocColdVoltage,
  vmpAtTemperature,
} from './stringCheck.js'

/** Ab diesem Mehrverlust in Prozent des String-Ertrags erscheint ein Info-Hinweis. */
export const INFO_THRESHOLD_PCT = 1.5
/** Ab diesem Mehrverlust in Prozent des String-Ertrags erscheint ein gelber Hinweis. */
export const WARN_THRESHOLD_PCT = 5

/**
 * Annahme: Ein paralleler, unverschatteter String am selben MPPT verliert
 * zusätzlich 25 % des Mismatch-Verlusts des verschatteten Strings.
 */
export const PARALLEL_MISMATCH_SHARE = 0.25

/**
 * Bündelungs-/Arbeitspunktzuschlag je betroffenem String.
 *
 * Physikalische Näherung: Bei weichem Schatten schaltet die Bypass-Diode nicht
 * vollständig durch; dann begrenzt das schwächste Modul den Strom des ganzen
 * Strings. Der Zuschlag wirkt deshalb proportional zur Stringlänge und zum
 * stärksten Schattenanteil im String. Der Faktor ist bewusst klein und als
 * Planungsannahme gekennzeichnet (kein Datenblattwert).
 */
export const STRING_MISMATCH_SURCHARGE = 0.05

/**
 * Gemeinsames Verlustmodell für einen String.
 *
 * ``base`` (Bypass-Verlust) enthält den Direktschatten bereits. Deshalb wird
 * der Direktschatten nicht zusätzlich addiert, sondern nur der Mehrverlust
 * ``max(0, base - direct)`` zuzüglich Bündelungszuschlag. ``lossKwh`` ist der
 * Gesamtverlust inklusive Direktschatten:
 * ``direct + mismatch + (Parallelverlust kommt beim Aufrufer dazu)``.
 */
export function computeStringShadeLoss(modules, moduleYieldKwh) {
  const list = Array.isArray(modules) ? modules : []
  const count = list.length
  const yieldPerModule = Math.max(0, Number(moduleYieldKwh) || 0)
  const stringYieldKwh = yieldPerModule * count
  if (!count) {
    return {
      count: 0,
      stringYieldKwh: 0,
      directPct: 0,
      basePct: 0,
      maxPresencePct: 0,
      directLossKwh: 0,
      baseLossKwh: 0,
      baseMismatchKwh: 0,
      surchargeKwh: 0,
      mismatchKwh: 0,
      lossKwh: 0,
    }
  }
  const directPct = list.reduce(
    (sum, module) => sum + Math.max(0, Number(module?.annualPct) || 0),
    0,
  ) / count
  const basePct = list.reduce(
    (sum, module) => sum + modulePresencePct(module),
    0,
  ) / count
  const maxPresencePct = list.reduce(
    (maximum, module) => Math.max(maximum, modulePresencePct(module)),
    0,
  )
  const directLossKwh = stringYieldKwh * directPct / 100
  const baseLossKwh = stringYieldKwh * basePct / 100
  const baseMismatchKwh = Math.max(0, baseLossKwh - directLossKwh)
  const surchargeKwh = stringYieldKwh
    * (maxPresencePct / 100)
    * STRING_MISMATCH_SURCHARGE
  const mismatchKwh = baseMismatchKwh + surchargeKwh
  return {
    count,
    stringYieldKwh,
    directPct,
    basePct,
    maxPresencePct,
    directLossKwh,
    baseLossKwh,
    baseMismatchKwh,
    surchargeKwh,
    mismatchKwh,
    lossKwh: directLossKwh + mismatchKwh,
  }
}

/** Annahme: Optimierer holen ca. 80 % des Mismatch-Mehrverlusts zurück. */
export const OPTIMIZER_RECOVERY_SHARE = 0.8
/** Grobe Preisannahme je Optimierer in Euro (Planungshilfe, keine Offerte). */
export const OPTIMIZER_PRICE_MIN_EUR = 40
export const OPTIMIZER_PRICE_MAX_EUR = 60

/**
 * Unter diesem Jahres-Direktschatten gilt ein Modul als „nicht teilverschattet“.
 * Zusätzlich zählt die Ampelstufe gelb/rot aus ``roofShadow.js``.
 */
export const MIN_MODULE_SHADE_PCT = 1

/**
 * Fallback, wenn für die Fläche noch keine Jahresertrag-Schätzung vorliegt.
 * Wird als Annahme in der Oberfläche gekennzeichnet.
 */
export const FALLBACK_YIELD_KWH_PER_KWP = 1000

const MONTH_SHORT = [
  'Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun',
  'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez',
]

function asNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function round(value, digits = 1) {
  const factor = 10 ** digits
  return Math.round(Number(value) * factor) / factor
}

/** Deutsche Zahl ohne unnötige Nullen, z. B. „1,8“ oder „12“. */
export function formatNumber(value, digits = 1) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return '–'
  let text = Number(value).toFixed(digits)
  if (text.includes('.')) text = text.replace(/0+$/, '').replace(/\.$/, '')
  return text.replace('.', ',')
}

function formatPercent(value, digits = 1) {
  return `${formatNumber(value, digits)} %`
}

function plural(count, singular, pluralForm = `${singular}e`) {
  return count === 1 ? singular : pluralForm
}

export function moduleOrder(a, b) {
  if (a.kind !== b.kind) return a.kind === 'cell' ? -1 : 1
  if (a.kind === 'cell') {
    return (Number(a.row) - Number(b.row)) || (Number(a.col) - Number(b.col))
  }
  return (Number(b.y) - Number(a.y)) || (Number(a.x) - Number(b.x))
}

/**
 * Blockweise Reihenfolge (08.12.26): erst Spalte, dann Reihe. Aufgeteilt
 * bekommt so jeder String einen zusammenhängenden Spaltenblock über alle
 * Reihen – Plus und Minus liegen am selben Ende des Blocks (oben hin, unten
 * zurück) statt an gegenüberliegenden Dachenden. Spart die lange Rückleitung.
 */
export function moduleBlockOrder(a, b) {
  if (a.kind !== b.kind) return a.kind === 'cell' ? -1 : 1
  if (a.kind === 'cell') {
    return (Number(a.col) - Number(b.col)) || (Number(a.row) - Number(b.row))
  }
  return (Number(a.x) - Number(b.x)) || (Number(b.y) - Number(a.y))
}

/**
 * Verkabelungsreihenfolge innerhalb eines Strings: Reihe für Reihe, jede
 * zweite Reihe rückwärts (Schlange). Bei zwei Reihen: oben hin, unten zurück.
 */
export function stringWiringOrder(modules) {
  const cells = (modules || []).filter((module) => module?.kind === 'cell')
  const free = (modules || []).filter((module) => module?.kind !== 'cell')
  const rows = [...new Set(cells.map((module) => Number(module.row)))].sort((a, b) => a - b)
  const ordered = []
  rows.forEach((row, index) => {
    const inRow = cells.filter((module) => Number(module.row) === row)
      .sort((a, b) => Number(a.col) - Number(b.col))
    ordered.push(...(index % 2 ? inRow.reverse() : inRow))
  })
  return [...ordered, ...free.sort(moduleOrder)]
}

/**
 * Teilt die Modulschatten einer Fläche auf die geplanten Strings auf.
 *
 * Ohne gespeicherte Zuordnung geschieht das proportional in blockweiser
 * Reihenfolge (Spaltenblöcke über alle Reihen, siehe ``moduleBlockOrder``).
 *
 * Enthält ein String eine ``moduleKeys``-Liste (z. B. aus der gespeicherten
 * Modul→String-Zuordnung), werden diese Module bevorzugt genau diesem String
 * zugeordnet. Fehlende Module werden anschließend reihenweise aufgefüllt,
 * damit auch eine veraltete Zuordnung keine Module verliert.
 */
export function splitModulesByStrings(modules, strings, stringModules = null) {
  const list = [...(modules || [])].sort(moduleOrder)
  let defs = [...(strings || [])]
  // Optional kann die gespeicherte Flächen-Zuordnung direkt übergeben werden
  // (Liste aus {modules: [...]} oder reine Modul-Key-Listen).
  if (Array.isArray(stringModules) && stringModules.length) {
    defs = defs.map((item, index) => {
      if (Array.isArray(item?.moduleKeys) && item.moduleKeys.length) return item
      const entry = stringModules[index]
      const keys = Array.isArray(entry)
        ? entry
        : (Array.isArray(entry?.modules) ? entry.modules : [])
      return keys.length ? { ...item, moduleKeys: keys } : item
    })
  }
  const total = list.length
  const totalStringModules = defs.reduce(
    (sum, item) => sum + Math.max(0, Number(item.modules) || 0),
    0,
  )
  if (!total || !defs.length) return defs.map(() => [])

  const hasManualKeys = defs.some(
    (item) => Array.isArray(item?.moduleKeys) && item.moduleKeys.length > 0,
  )
  if (hasManualKeys) {
    const byKey = new Map(list.map((module) => [String(module?.key || ''), module]))
    const used = new Set()
    const chunks = defs.map((item) => {
      const chunk = []
      for (const rawKey of item?.moduleKeys || []) {
        const key = String(rawKey || '')
        const module = byKey.get(key)
        if (!module || used.has(key)) continue
        used.add(key)
        chunk.push(module)
      }
      return chunk
    })
    const remaining = list.filter((module) => !used.has(String(module?.key || '')))
    let cursor = 0
    defs.forEach((item, index) => {
      const requested = Math.max(0, Math.round(Number(item?.modules) || 0))
      const capacity = requested > 0 ? requested : chunks[index].length
      while (chunks[index].length < capacity && cursor < remaining.length) {
        chunks[index].push(remaining[cursor])
        cursor += 1
      }
    })
    // Keine Module verlieren: der letzte String bekommt den Rest.
    if (cursor < remaining.length) chunks[chunks.length - 1].push(...remaining.slice(cursor))
    return chunks
  }

  const blockList = [...list].sort(moduleBlockOrder)
  let previous = 0
  return defs.map((item, index) => {
    const isLast = index === defs.length - 1
    let end
    if (isLast) {
      end = total
    } else {
      const cumulative = defs
        .slice(0, index + 1)
        .reduce((sum, entry) => sum + Math.max(0, Number(entry.modules) || 0), 0)
      end = totalStringModules > 0
        ? Math.round((cumulative / totalStringModules) * total)
        : Math.round(((index + 1) / defs.length) * total)
      end = Math.max(previous, Math.min(total, end))
    }
    const chunk = blockList.slice(previous, end)
    previous = end
    return chunk
  })
}

export function moduleIsShaded(module) {
  if (module?.level === 'yellow' || module?.level === 'red') return true
  return (Number(module?.annualPct) || 0) >= MIN_MODULE_SHADE_PCT
    || (Number(module?.annualShadePct) || 0) >= 2
}

export function modulePresencePct(module) {
  if (!moduleIsShaded(module)) return 0
  const presence = asNumber(module?.annualShadePct)
  if (presence !== null) return Math.max(0, presence)
  return Math.max(0, Number(module?.annualPct) || 0)
}

function dominantLabel(modules) {
  const counts = new Map()
  for (const module of modules) {
    const label = String(module?.dominantLabel || module?.shadowLabel || '').trim()
    if (!label) continue
    counts.set(label, (counts.get(label) || 0) + 1)
  }
  if (!counts.size) return ''
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0][0]
}

function dominantKind(modules) {
  const counts = new Map()
  for (const module of modules) {
    const kind = String(module?.dominantKind || '').trim()
    if (!kind) continue
    counts.set(kind, (counts.get(kind) || 0) + 1)
  }
  if (!counts.size) return ''
  return [...counts.entries()].sort((a, b) => b[1] - a[1])[0][0]
}

function shadePhrase(modules) {
  const labels = new Set()
  for (const module of modules) {
    const label = String(module?.dominantLabel || module?.shadowLabel || '').trim()
    if (label) labels.add(label)
  }
  if (labels.size > 1) return 'an mehreren Stellen'
  const kind = dominantKind(modules)
  if (kind === 'chimney' || [...labels].some((label) => /kamin/i.test(label))) {
    return 'neben dem Kamin'
  }
  if (kind === 'skylight' || [...labels].some((label) => /dachfenster/i.test(label))) {
    return 'im Dachfenster-Schatten'
  }
  if (kind === 'vent' || [...labels].some((label) => /lüfter/i.test(label))) {
    return 'im Lüfter-Schatten'
  }
  if (kind === 'tree' || [...labels].some((label) => /baum/i.test(label))) {
    return 'im Baumschatten'
  }
  return 'im Hindernis-Schatten'
}

/** Gewichteter Mittelwert der Monats-/Stundenverteilung über die Module. */
function aggregateShares(modules, field, length) {
  const values = Array.from({ length }, () => 0)
  let weight = 0
  for (const module of modules) {
    const list = Array.isArray(module?.[field]) ? module[field] : []
    if (!list.length) continue
    const moduleWeight = Math.max(0, modulePresencePct(module))
    if (!(moduleWeight > 0)) continue
    for (let index = 0; index < length; index += 1) {
      values[index] += (Number(list[index]) || 0) * moduleWeight
    }
    weight += moduleWeight
  }
  if (weight > 0) {
    for (let index = 0; index < length; index += 1) values[index] /= weight
  }
  return values
}

function circularRuns(indices) {
  const set = new Set(indices)
  if (!set.size) return []
  if (set.size === 12) return [{ start: 0, end: 11, length: 12 }]
  const starts = indices.filter((index) => !set.has((index + 11) % 12))
  return starts.map((start) => {
    let end = start
    let length = 1
    while (length < 12 && set.has((end + 1) % 12)) {
      end = (end + 1) % 12
      length += 1
    }
    return { start, end, length }
  })
}

/** „Nov–Feb“ aus einer Monatsverteilung (Prozent der Schattenzeit). */
export function formatMonthRanges(shares) {
  const values = (shares || []).map((value) => Math.max(0, Number(value) || 0))
  const total = values.reduce((sum, value) => sum + value, 0)
  if (!(total > 0)) return ''
  const maximum = Math.max(...values)
  const threshold = Math.max(3, maximum * 0.18)
  const indices = values
    .map((value, index) => (value >= threshold ? index : -1))
    .filter((index) => index >= 0)
  const runs = circularRuns(indices)
    .sort((a, b) => b.length - a.length || a.start - b.start)
    .slice(0, 2)
  return runs.map((run) => {
    if (run.length >= 12) return 'ganzjährig'
    if (run.length === 1) return MONTH_SHORT[run.start]
    return `${MONTH_SHORT[run.start]}–${MONTH_SHORT[run.end]}`
  }).join(', ')
}

/** „10–12 Uhr“ aus einer Stundenverteilung (Prozent der Schattenzeit). */
export function formatHourRanges(shares) {
  const values = (shares || []).map((value) => Math.max(0, Number(value) || 0))
  const total = values.reduce((sum, value) => sum + value, 0)
  if (!(total > 0)) return ''
  const maximum = Math.max(...values)
  const threshold = Math.max(2, maximum * 0.2)
  const runs = []
  let start = null
  for (let hour = 0; hour <= 24; hour += 1) {
    const active = hour < 24 && values[hour] >= threshold
    if (active && start === null) start = hour
    if (!active && start !== null) {
      runs.push({ start, end: hour - 1 })
      start = null
    }
  }
  return runs
    .sort((a, b) => (b.end - b.start) - (a.end - a.start) || a.start - b.start)
    .slice(0, 2)
    .map((run) => `${run.start}–${run.end + 1} Uhr`)
    .join(', ')
}

function timeWindowLabel(modules) {
  const monthShares = aggregateShares(modules, 'monthShadeShare', 12)
  const hourShares = aggregateShares(modules, 'hourShadeShare', 24)
  return [
    formatMonthRanges(monthShares),
    formatHourRanges(hourShares),
  ].filter(Boolean).join(' ')
}

function moduleYieldFor(surfaceYieldKwh, surfaceModules) {
  if (!(surfaceModules > 0)) return 0
  return Math.max(0, Number(surfaceYieldKwh) || 0) / surfaceModules
}

function targetMpptFor(stringItem, effectiveMppts) {
  const mpptId = stringItem?.mpptId ? String(stringItem.mpptId) : ''
  if (mpptId) {
    const found = (effectiveMppts || []).find((entry) => (
      String(entry?.mppt?.id || '') === mpptId
    ))
    if (found) return found
  }
  return (effectiveMppts || [])[0] || null
}

function sameInverter(first, second) {
  if (!first || !second) return false
  if (first === second) return true
  const firstId = first.id ? String(first.id) : ''
  const secondId = second.id ? String(second.id) : ''
  if (firstId && secondId) return firstId === secondId
  return Boolean(first.name && second.name && first.name === second.name)
}

function voltageCheck(moduleType, modules, target, tMin, tMax) {
  const mppt = target?.mppt || target || null
  const inverter = target?.inverter || null
  const minV = asNumber(mppt?.mppt_min_v) ?? asNumber(inverter?.mppt_min_v)
  const startV = asNumber(inverter?.start_voltage_v)
  const vmpWarm = vmpAtTemperature(moduleType, modules, tMax)
  const vocCold = vocColdVoltage(moduleType, modules, tMin)
  const checks = []
  if (minV !== null) {
    checks.push(vmpWarm !== null && Number(vmpWarm) >= minV)
  }
  if (startV !== null) {
    checks.push(vocCold !== null && Number(vocCold) >= startV)
  }
  return {
    ok: checks.length > 0 && checks.every(Boolean),
    verifiable: checks.length > 0,
    vmpWarm,
    vocCold,
    minV,
    startV,
  }
}

function buildLeaveOut({
  modules,
  shaded,
  stringYieldKwh,
  directLossKwh,
  mismatchKwh,
  parallelLossKwh,
  moduleType,
  target,
  tMin,
  tMax,
}) {
  const remaining = modules.length - shaded.length
  if (remaining < 1) {
    return {
      available: false,
      count: shaded.length,
      remainingModules: remaining,
      reason: 'Der String hätte nach dem Weglassen keine Module mehr.',
      modules: shaded,
    }
  }
  const check = voltageCheck(moduleType, remaining, target, tMin, tMax)
  const currentActualKwh = Math.max(
    0,
    stringYieldKwh - directLossKwh - mismatchKwh - parallelLossKwh,
  )
  const withoutKwh = stringYieldKwh * (remaining / modules.length)
  const deltaKwh = withoutKwh - currentActualKwh
  const minText = check.minV !== null
    ? `${formatNumber(check.minV, 0)} V`
    : 'die MPPT-Mindestspannung'
  const vmpText = check.vmpWarm !== null
    ? `${formatNumber(check.vmpWarm, 0)} V bei ${formatNumber(tMax, 0)} °C`
    : 'die MPP-Spannung'
  let text
  let reason = ''
  if (check.ok) {
    const deltaLabel = deltaKwh >= 0
      ? `+${formatNumber(deltaKwh, 0)} kWh/Jahr`
      : `−${formatNumber(Math.abs(deltaKwh), 0)} kWh/Jahr`
    text = `Ohne diese ${shaded.length} ${plural(shaded.length, 'Modul')}: `
      + `ca. ${formatNumber(withoutKwh, 0)} kWh/Jahr statt ca. `
      + `${formatNumber(currentActualKwh, 0)} kWh/Jahr (${deltaLabel}). `
      + `Der kürzere String (${remaining} Module) schafft ${vmpText} `
      + `und liegt über ${minText}.`
      + (deltaKwh >= 0
        ? ' Weglassen bringt hier mehr, als die Module im Schatten noch liefern.'
        : ' Das lohnt sich nicht: Die Module liefern trotz Schatten mehr, als sie den String kosten.')
  } else {
    if (!check.verifiable) {
      reason = 'Spannung nicht prüfbar – für den Weglassen-Vorschlag fehlen '
        + 'MPPT-Mindest-/Startspannung oder Modul-Datenblattwerte.'
    } else if (check.minV !== null && (check.vmpWarm === null || check.vmpWarm < check.minV)) {
      reason = `Der kürzere String (${remaining} Module) erreicht ${vmpText} `
        + `nicht die MPPT-Mindestspannung von ${minText}. Deshalb kein Weglassen-Vorschlag.`
    } else {
      reason = `Der kürzere String (${remaining} Module) erreicht die Startspannung nicht. `
        + 'Deshalb kein Weglassen-Vorschlag.'
    }
    text = reason
  }
  return {
    available: check.ok,
    count: shaded.length,
    remainingModules: remaining,
    modules: shaded,
    voltageOk: check.ok,
    vmpWarmV: check.vmpWarm === null ? null : round(check.vmpWarm, 1),
    vocColdV: check.vocCold === null ? null : round(check.vocCold, 1),
    minV: check.minV,
    startV: check.startV,
    currentActualKwh: round(currentActualKwh, 1),
    withoutKwh: round(withoutKwh, 1),
    deltaKwh: round(deltaKwh, 1),
    text,
    reason,
  }
}

function buildOwnMppt({
  modules,
  moduleType,
  freeMppts,
  tMin,
  tMax,
}) {
  for (const target of freeMppts || []) {
    const needed = minModulesForMppt(
      moduleType,
      target.inverter,
      target.mppt,
      tMin,
      tMax,
    )
    if (!(needed > 0) || needed > modules.length) continue
    const check = voltageCheck(moduleType, modules.length, target, tMin, tMax)
    if (!check.ok) continue
    const name = target.label
      || `${target.inverter?.name || 'Wechselrichter'} · ${target.mppt?.name || 'MPPT'}`
    return {
      available: true,
      mpptId: target.mppt?.id || '',
      mpptName: name,
      minModules: needed,
      modules: modules.length,
      text: `Eigener MPPT: „${name}“ ist frei. Die ${modules.length} Module dieses `
        + `Strings erreichen die Mindestspannung (mind. ${needed} Module nötig). `
        + 'Den ganzen String oder die betroffenen Module mit genügend gleich '
        + 'ausgerichteten Nachbarn dorthin legen – der Rest bleibt wie geplant. '
        + 'Prüfe das im Datenblatt des Wechselrichters.',
    }
  }
  return null
}

function compassLabel(azimuth) {
  return compassName(azimuth).replace(/en$/, '')
}

function stringLevel(lossPct, infoThresholdPct, warnThresholdPct) {
  if (lossPct > warnThresholdPct) return 'warn'
  if (lossPct >= infoThresholdPct) return 'info'
  return 'none'
}

/**
 * Bewertet alle Strings einer Planung.
 *
 * ``strings`` ist die Liste der geplanten Strings (aus ``resolvedStrings``),
 * ``reports`` die Schattenberichte je Fläche (aus
 * ``computeSurfaceShadowReport``). Die Funktion verändert nichts.
 */
export function assessStringShadows({
  reports = {},
  strings = [],
  surfaces = [],
  estimateBySurfaceId = {},
  effectiveMppts = [],
  freeMppts = [],
  designMinTempC = -20,
  designMaxCellTempC = 70,
  infoThresholdPct = INFO_THRESHOLD_PCT,
  warnThresholdPct = WARN_THRESHOLD_PCT,
  electricityPriceEurKwh = 0.3,
} = {}) {
  const surfaceById = new Map((surfaces || []).map((surface) => [String(surface.id), surface]))
  const bySurface = new Map()
  for (const item of strings || []) {
    if (!item?.surfaceId) continue
    const key = String(item.surfaceId)
    if (!bySurface.has(key)) bySurface.set(key, [])
    bySurface.get(key).push(item)
  }

  const notes = []
  for (const [surfaceId, surfaceStrings] of bySurface.entries()) {
    const report = reports?.[surfaceId]
    if (!report || !Array.isArray(report.modules) || !report.modules.length) continue
    const surface = surfaceById.get(surfaceId) || { id: surfaceId, name: surfaceId, azimuth: 180 }
    const surfaceModules = report.modules.length
    const moduleType = surfaceStrings[0]?.moduleType || null
    const wp = Number(moduleType?.wp) || 0
    const surfaceKwp = surfaceModules * wp / 1000
    const estimated = asNumber(estimateBySurfaceId?.[surfaceId])
    const surfaceYieldKwh = estimated !== null && estimated > 0
      ? estimated
      : surfaceKwp * FALLBACK_YIELD_KWH_PER_KWP
    const moduleYieldKwh = moduleYieldFor(surfaceYieldKwh, surfaceModules)
    const chunks = splitModulesByStrings(report.modules, surfaceStrings)

    surfaceStrings.forEach((stringItem, index) => {
      const modules = chunks[index] || []
      if (!modules.length) return
      const shaded = modules.filter(moduleIsShaded)
      const shadeLoss = computeStringShadeLoss(modules, moduleYieldKwh)
      const stringYieldKwh = round(shadeLoss.stringYieldKwh, 1)
      const directLossKwh = round(shadeLoss.directLossKwh, 1)
      const mismatchKwh = round(shadeLoss.mismatchKwh, 1)
      const surchargeKwh = round(shadeLoss.surchargeKwh, 1)
      const label = `String ${index + 1} (${compassLabel(surface.azimuth)})`
      const target = targetMpptFor(stringItem, effectiveMppts)
      const mpptId = stringItem.mpptId ? String(stringItem.mpptId) : ''
      const mpptName = target?.label || ''
      const windowLabel = timeWindowLabel(shaded)
      notes.push({
        key: `${surfaceId}:${stringItem.key || index}`,
        stringIndex: index + 1,
        label,
        surfaceId,
        surfaceName: surface.name,
        surfaceAzimuth: Number(surface.azimuth) || 0,
        surfaceModules,
        modules: modules.length,
        moduleEntries: modules,
        moduleType,
        shadedModules: shaded.length,
        shadedModuleEntries: shaded,
        shadePhrase: shadePhrase(shaded),
        shadeLabel: dominantLabel(shaded),
        windowLabel,
        mpptId,
        mpptName,
        stringYieldKwh,
        moduleYieldKwh: round(moduleYieldKwh, 1),
        directLossKwh,
        baseLossKwh: round(shadeLoss.baseLossKwh, 1),
        surchargeKwh,
        mismatchKwh,
        parallelLossKwh: 0,
        parallelUnshaded: false,
        optimizerLossKwh: mismatchKwh,
        lossKwh: round(directLossKwh + mismatchKwh, 1),
        lossPct: 0,
        level: 'none',
        text: '',
        leaveOut: null,
        optimizer: null,
        ownMppt: null,
      })
    })
  }

  // Paralleler, unverschatteter String am selben MPPT: kleiner Zusatzverlust.
  const byMppt = new Map()
  for (const note of notes) {
    if (!note.mpptId) continue
    if (!byMppt.has(note.mpptId)) byMppt.set(note.mpptId, [])
    byMppt.get(note.mpptId).push(note)
  }
  for (const group of byMppt.values()) {
    for (const note of group) {
      const unshadedParallel = group.some((other) => (
        other.key !== note.key
        && other.shadedModules === 0
        && other.mismatchKwh <= 0.01
      ))
      if (note.mismatchKwh > 0 && unshadedParallel) {
        note.parallelUnshaded = true
        note.parallelLossKwh = round(note.mismatchKwh * PARALLEL_MISMATCH_SHARE, 1)
      }
    }
  }

  for (const note of notes) {
    // Optimierer beheben den Mismatch (inkl. Bündelungszuschlag) und den
    // Parallelverlust, nicht den unvermeidbaren Direktschatten.
    note.optimizerLossKwh = round(note.mismatchKwh + note.parallelLossKwh, 1)
    note.lossKwh = round(
      note.directLossKwh + note.optimizerLossKwh,
      1,
    )
    note.lossPct = note.stringYieldKwh > 0
      ? (note.lossKwh / note.stringYieldKwh) * 100
      : 0
    note.level = stringLevel(note.lossPct, infoThresholdPct, warnThresholdPct)
    const target = targetMpptFor(
      { mpptId: note.mpptId },
      effectiveMppts,
    )
    note.leaveOut = buildLeaveOut({
      modules: note.moduleEntries || [],
      shaded: note.shadedModuleEntries,
      stringYieldKwh: note.stringYieldKwh,
      directLossKwh: note.directLossKwh,
      mismatchKwh: note.mismatchKwh,
      parallelLossKwh: note.parallelLossKwh,
      moduleType: note.moduleType,
      target,
      tMin: Number(designMinTempC) || -20,
      tMax: Number(designMaxCellTempC) || 70,
    })
    const optimizerRecoveredKwh = round(
      note.optimizerLossKwh * OPTIMIZER_RECOVERY_SHARE,
      1,
    )
    const costMinEur = note.shadedModules * OPTIMIZER_PRICE_MIN_EUR
    const costMaxEur = note.shadedModules * OPTIMIZER_PRICE_MAX_EUR
    const annualSavingsEur = optimizerRecoveredKwh
      * Math.max(0, Number(electricityPriceEurKwh) || 0)
    note.optimizer = note.shadedModules > 0
      ? {
        available: true,
        count: note.shadedModules,
        costMinEur,
        costMaxEur,
        recoveredKwh: optimizerRecoveredKwh,
        remainingKwh: round(
          note.optimizerLossKwh * (1 - OPTIMIZER_RECOVERY_SHARE),
          1,
        ),
        annualSavingsEur: round(annualSavingsEur, 1),
        paybackYears: annualSavingsEur > 0
          ? round((costMinEur + costMaxEur) / 2 / annualSavingsEur, 1)
          : null,
      }
      : null
    const freeForString = target?.inverter
      ? (freeMppts || []).filter((entry) => sameInverter(entry.inverter, target.inverter))
      : []
    note.ownMppt = note.shadedModules > 0 && note.mpptId
      ? buildOwnMppt({
        modules: note.moduleEntries || [],
        moduleType: note.moduleType,
        freeMppts: freeForString,
        tMin: Number(designMinTempC) || -20,
        tMax: Number(designMaxCellTempC) || 70,
      })
      : null

    if (note.level !== 'none') {
      const subject = `${note.shadedModules} ${plural(note.shadedModules, 'Modul')}`
      const window = note.windowLabel ? ` ${note.windowLabel}` : ''
      const parallel = note.parallelUnshaded
        ? ', auch der parallele String verliert dann etwas'
        : ''
      note.text = `${note.label}: ${subject} ${note.shadePhrase} sind${window} `
        + `teilverschattet – kostet ca. ${formatNumber(note.lossKwh, 0)} kWh/Jahr `
        + `(${formatPercent(note.lossPct, 1)})${parallel}.`
      if (note.optimizer) {
        note.optimizer.text = `Optimierer nur für diese ${note.optimizer.count} `
          + `${plural(note.optimizer.count, 'Modul')} (z. B. Tigo oder herstellereigene, `
          + `ca. ${OPTIMIZER_PRICE_MIN_EUR}–${OPTIMIZER_PRICE_MAX_EUR} € je Stück): `
          + `holt ca. 80 % des Mehrverlusts zurück (ca. `
          + `${formatNumber(note.optimizer.recoveredKwh, 0)} kWh/Jahr). `
          + 'Kompatibilität mit dem Wechselrichter prüfen.'
      }
      if (note.leaveOut?.available) {
        note.leaveOut.buttonLabel = 'Diese Module weglassen'
      }
    }
  }

  const hints = notes.filter((note) => note.level !== 'none')
  const counts = {
    none: notes.filter((note) => note.level === 'none').length,
    info: notes.filter((note) => note.level === 'info').length,
    warn: notes.filter((note) => note.level === 'warn').length,
  }
  const mpptGroups = [...byMppt.entries()].map(([mpptId, group]) => ({
    mpptId,
    mpptName: group[0]?.mpptName || '',
    notes: group,
    mixedShade: group.some((note) => note.shadedModules > 0)
      && group.some((note) => note.shadedModules === 0),
    parallelLoss: group.some((note) => note.parallelUnshaded),
  }))
  return {
    strings: notes,
    hints,
    counts,
    mpptGroups,
    hasHints: hints.length > 0,
  }
}

/** Kurzer Text für Ergebnis/PDF, ohne die Ampel zu ersetzen. */
export function stringShadowSummary(assessment) {
  if (!assessment?.hasHints) {
    return 'Kein relevanter Teilschatten je String – kein zusätzlicher Hinweis nötig.'
  }
  const warn = assessment.counts?.warn || 0
  const info = assessment.counts?.info || 0
  const parts = []
  if (warn) parts.push(`${warn} klarer Hinweis${warn === 1 ? '' : 'e'}`)
  if (info) parts.push(`${info} Info-Hinweis${info === 1 ? '' : 'e'}`)
  return `Teilschatten je String: ${parts.join(', ')}.`
}

/** Level-Beschriftung für die Oberfläche. */
export function stringShadowLevelLabel(level) {
  if (level === 'warn') return 'Hinweis'
  if (level === 'info') return 'Info'
  return ''
}

export default {
  INFO_THRESHOLD_PCT,
  WARN_THRESHOLD_PCT,
  PARALLEL_MISMATCH_SHARE,
  STRING_MISMATCH_SURCHARGE,
  OPTIMIZER_RECOVERY_SHARE,
  OPTIMIZER_PRICE_MIN_EUR,
  OPTIMIZER_PRICE_MAX_EUR,
  MIN_MODULE_SHADE_PCT,
  assessStringShadows,
  computeStringShadeLoss,
  formatHourRanges,
  formatMonthRanges,
  formatNumber,
  moduleIsShaded,
  moduleOrder,
  modulePresencePct,
  splitModulesByStrings,
  stringShadowLevelLabel,
  stringShadowSummary,
}

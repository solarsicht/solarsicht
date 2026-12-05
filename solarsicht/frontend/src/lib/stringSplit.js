/**
 * Schattengerechte String-Aufteilung („Strings anders verlegen“).
 *
 * Die Funktionen sind framework-frei und werden mit ``node --test`` geprüft.
 * Sie verändern nichts: Sie liefern nur Varianten mit Vorher/Nachher,
 * Spannungsprüfung und einer Jahresschätzung. Erst „Übernehmen“ im Dialog
 * speichert die Modul→String-Zuordnung.
 *
 * Verlustmodell (konsistent zu ``stringShadow.js``):
 * - Direktschatten je Modul (``annualPct``) ist unabhängig von der Aufteilung.
 * - Bypass-/Mismatch-Basis: Ein verschattetes Modul nimmt seinen Anteil
 *   (``annualShadePct``) aus dem String. Summiert über alle Module ist das
 *   unabhängig von der Aufteilung.
 * - Zusätzlich zählt ein Bündelungs-/Arbeitspunktverlust je **betroffenem
 *   String**: Der am stärksten verschattete Modulanteil wird auf die ganze
 *   Stringlänge bezogen. Werden alle Schattenmodule in einem String gebündelt,
 *   sind weniger Strings betroffen; ein längerer unverschatteter String
 *   (Variante d) verkleinert den betroffenen String zusätzlich.
 * - Parallele Strings am selben MPPT: Ein unverschatteter String verliert
 *   ``PARALLEL_MISMATCH_SHARE`` des Mismatchs des verschatteten Strings.
 *
 * Alle Zahlen sind Planungsgrößen („ca.“), keine Simulation der echten
 * Verkabelung.
 */

import {
  COLD_SUNNY_CELL_TEMP_C,
  maxModulesForMpptRange,
  maxModulesPerString,
  normalizeModuleData,
  vocColdVoltage,
  vmpAtTemperature,
} from './stringCheck.js'
import {
  OPTIMIZER_PRICE_MAX_EUR,
  OPTIMIZER_PRICE_MIN_EUR,
  OPTIMIZER_RECOVERY_SHARE,
  PARALLEL_MISMATCH_SHARE,
  STRING_MISMATCH_SURCHARGE,
  computeStringShadeLoss,
  formatNumber,
  moduleIsShaded,
  modulePresencePct,
  splitModulesByStrings,
} from './stringShadow.js'

export { STRING_MISMATCH_SURCHARGE }
/** Ab dieser Rückgewinnung (kWh/Jahr) lohnt sich ein Vorschlag. */
export const MIN_RECOVERY_KWH = 1
/** Ab diesem Anteil der Optimierer-Rückgewinnung reicht das Umlegen. */
export const SPLIT_SUFFICIENT_SHARE = 0.8
/** Ab dieser Optimierer-Amortisation ist das Umlegen die günstigere Lösung. */
export const MAX_OPTIMIZER_PAYBACK_YEARS = 10
/** Annahme, wenn kein Strompreis hinterlegt ist. */
export const FALLBACK_ELECTRICITY_PRICE_EUR_KWH = 0.3

const VARIANT_INFO = {
  a: {
    label: 'Reihenweise (heute)',
    short: 'Reihenweise',
  },
  b: {
    label: 'Blöcke',
    short: 'Blöcke',
  },
  c: {
    label: 'Verschattete zusammen',
    short: 'Verschattete zusammen',
  },
  d: {
    label: 'Ungleiche Längen',
    short: 'Ungleiche Längen',
  },
}

function asNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function round(value, digits = 1) {
  const factor = 10 ** digits
  return Math.round(Number(value) * factor) / factor
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value))
}

function formatKwh(value) {
  return formatNumber(Math.max(0, Number(value) || 0), 0)
}

function formatEuro(value) {
  return formatNumber(Math.max(0, Number(value) || 0), 0)
}

function publicLabel(entry) {
  const mppt = entry?.mppt || {}
  const inverter = entry?.inverter || {}
  return entry?.label
    || [inverter.name, mppt.name].filter(Boolean).join(' · ')
    || 'MPPT'
}

function moduleCenter(module) {
  const width = Math.max(0, Number(module?.width) || 0)
  const height = Math.max(0, Number(module?.height) || 0)
  return [
    (Number(module?.x) || 0) + width / 2,
    (Number(module?.y) || 0) + height / 2,
  ]
}

function distanceSquared(first, second) {
  const a = moduleCenter(first)
  const b = moduleCenter(second)
  return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2
}

function byColumn(a, b) {
  const aCol = a?.kind === 'cell' ? Number(a.col) : Number(a?.x)
  const bCol = b?.kind === 'cell' ? Number(b.col) : Number(b?.x)
  if (aCol !== bCol) return aCol - bCol
  const aRow = a?.kind === 'cell' ? Number(a.row) : Number(a?.y)
  const bRow = b?.kind === 'cell' ? Number(b.row) : Number(b?.y)
  return aRow - bRow
}

function byRow(a, b) {
  const aRow = a?.kind === 'cell' ? Number(a.row) : Number(a?.y)
  const bRow = b?.kind === 'cell' ? Number(b.row) : Number(b?.y)
  if (aRow !== bRow) return aRow - bRow
  const aCol = a?.kind === 'cell' ? Number(a.col) : Number(a?.x)
  const bCol = b?.kind === 'cell' ? Number(b.col) : Number(b?.x)
  return aCol - bCol
}

function balancedLengths(count, total) {
  const strings = clamp(Math.round(Number(count) || 1), 1, Math.max(1, total))
  const base = Math.floor(total / strings)
  const remainder = total % strings
  return Array.from({ length: strings }, (_, index) => base + (index < remainder ? 1 : 0))
}

function equalLengths(strings, total) {
  const requested = (strings || [])
    .map((item) => Math.max(0, Math.round(Number(item?.modules) || 0)))
    .filter((value) => value > 0)
  if (requested.length && requested.reduce((sum, value) => sum + value, 0) === total) {
    return requested
  }
  const count = Math.max(2, (strings || []).length || 2)
  return balancedLengths(count, total)
}

function chunksForOrder(modules, lengths, order) {
  const sorted = [...(modules || [])].sort(order)
  const chunks = []
  let cursor = 0
  for (const length of lengths) {
    chunks.push(sorted.slice(cursor, cursor + length))
    cursor += length
  }
  if (cursor < sorted.length && chunks.length) chunks[chunks.length - 1].push(...sorted.slice(cursor))
  return chunks
}

function shadedTogetherChunks(modules, lengths) {
  const list = [...(modules || [])]
  const shaded = list.filter(moduleIsShaded)
  const clear = list.filter((module) => !moduleIsShaded(module))
  const chunks = lengths.map(() => [])
  if (!shaded.length) return chunksForOrder(list, lengths, byColumn)

  // Der letzte String nimmt zuerst alle Schattenmodule auf; so bleibt der
  // erste String in der Anzeige typischerweise „ohne Schatten“.
  let target = lengths.length - 1
  if (lengths[target] < shaded.length) {
    const fitting = lengths.findIndex((length) => length >= shaded.length)
    if (fitting >= 0) target = fitting
  }
  const targetShaded = shaded.slice(0, lengths[target])
  chunks[target].push(...targetShaded)

  // Freie Plätze im Schatten-String mit den räumlich nächsten Modulen füllen.
  const centroidSource = targetShaded.length ? targetShaded : shaded
  const clearPool = [...clear].sort((a, b) => (
    distanceSquared(a, centroidSource[0]) - distanceSquared(b, centroidSource[0])
  ))
  while (chunks[target].length < lengths[target] && clearPool.length) {
    chunks[target].push(clearPool.shift())
  }

  // Restliche Schattenmodule (falls der String zu kurz war) zuerst unterbringen,
  // danach die unverschatteten Module räumlich zusammenhängend verteilen.
  const remainingShaded = shaded.slice(targetShaded.length)
  const remainingClear = clearPool.sort(byColumn)
  lengths.forEach((length, index) => {
    if (index === target) return
    while (remainingShaded.length && chunks[index].length < length) {
      chunks[index].push(remainingShaded.shift())
    }
  })
  lengths.forEach((length, index) => {
    if (index === target) return
    while (chunks[index].length < length && remainingClear.length) {
      chunks[index].push(remainingClear.shift())
    }
  })
  // Falls Reihenfolge/Overflow etwas übrig lässt: hinten auffüllen.
  const leftovers = [...remainingShaded, ...remainingClear]
  if (leftovers.length) chunks[chunks.length - 1].push(...leftovers)
  return chunks
}

function normalizedChunks(chunks, total) {
  const result = chunks.map((chunk) => [...chunk])
  let count = result.reduce((sum, chunk) => sum + chunk.length, 0)
  if (count > total) {
    let overflow = count - total
    for (let index = result.length - 1; index >= 0 && overflow > 0; index -= 1) {
      const take = Math.min(overflow, result[index].length)
      result[index].splice(result[index].length - take, take)
      overflow -= take
    }
  }
  return result
}

function stringShadeInfo(modules) {
  const shaded = (modules || []).filter(moduleIsShaded)
  const maxPresence = shaded.reduce(
    (maximum, module) => Math.max(maximum, modulePresencePct(module)),
    0,
  )
  return {
    shaded,
    shadedCount: shaded.length,
    maxPresence,
    presenceSum: shaded.reduce(
      (sum, module) => sum + modulePresencePct(module),
      0,
    ),
  }
}

function describeStrings(strings) {
  return strings.map((item, index) => {
    const label = `String ${index + 1}: ${item.count} Module`
    if (!item.shadedCount) return `${label} ohne Schatten`
    if (item.shadedCount >= item.count) return `${label}, alle verschattet`
    return `${label}, davon ${item.shadedCount} verschattet`
  }).join(', ')
}

function moduleKeysFor(modules) {
  return (modules || []).map((module) => String(module?.key || '')).filter(Boolean)
}

function iscHot(moduleType, cellTempC) {
  const isc = asNumber(moduleType?.isc_a)
  if (isc === null) return null
  const coefficient = asNumber(moduleType?.tc_isc_pct_per_k) ?? 0.05
  return isc * (1 + coefficient / 100 * (Number(cellTempC) - 25))
}

function makeStates(mppts) {
  return (mppts || []).map((entry, index) => {
    const inverter = entry?.inverter || {}
    const mppt = entry?.mppt || entry || {}
    const inputCount = Math.max(1, Math.round(Number(
      mppt?.input_count ?? entry?.inputCount ?? inverter?.inputs_per_mppt ?? 2,
    ) || 2))
    return {
      index,
      entry,
      inverter,
      mppt,
      label: publicLabel(entry),
      inputCount,
      slots: new Set(),
      stringCount: 0,
      imp: 0,
      isc: 0,
      maxInput: asNumber(mppt?.max_input_current_a)
        ?? asNumber(inverter?.max_input_current_a),
      maxShort: asNumber(mppt?.max_short_circuit_current_a)
        ?? asNumber(inverter?.max_short_circuit_current_a),
    }
  })
}

function firstFreeSlot(state) {
  for (let slot = 1; slot <= state.inputCount; slot += 1) {
    if (!state.slots.has(slot)) return slot
  }
  return null
}

function stateHasCapacity(state, moduleImp, moduleIsc) {
  if (state.stringCount + 1 > state.inputCount) return false
  if (state.maxInput !== null && moduleImp !== null
    && state.imp + moduleImp > state.maxInput + 1e-9) return false
  if (state.maxShort !== null && moduleIsc !== null
    && state.isc + moduleIsc > state.maxShort + 1e-9) return false
  return true
}

function bookState(state, slot, moduleImp, moduleIsc) {
  state.slots.add(slot)
  state.stringCount += 1
  state.imp += moduleImp || 0
  state.isc += moduleIsc || 0
}

function preserveAssignments(states, definitions, moduleImp, moduleIsc) {
  const result = []
  for (const definition of definitions) {
    const mpptId = definition?.mpptId ? String(definition.mpptId) : ''
    if (!mpptId) return null
    const state = states.find((item) => String(item.mppt?.id || '') === mpptId)
    if (!state) return null
    let slot = Number(definition?.inputIndex) > 0
      ? Math.round(Number(definition.inputIndex))
      : null
    if (slot !== null && (slot < 1 || slot > state.inputCount || state.slots.has(slot))) {
      slot = null
    }
    if (slot === null) slot = firstFreeSlot(state)
    if (slot === null) return null
    bookState(state, slot, moduleImp, moduleIsc)
    result.push({ stateIndex: state.index, slot })
  }
  return result
}

function assignEqualStrings(mppts, definitions, count, moduleImp, moduleIsc) {
  let states = makeStates(mppts)
  let assignment = preserveAssignments(
    states, (definitions || []).slice(0, count), moduleImp, moduleIsc,
  )
  if (!assignment) {
    // preserveAssignments kann schon Anschlüsse belegt haben, bevor es
    // abbricht – deshalb mit frischem Zustand neu verteilen.
    states = makeStates(mppts)
    assignment = autoAssignments(states, count, moduleImp, moduleIsc)
  }
  return { states, assignment }
}

function autoAssignments(states, count, moduleImp, moduleIsc) {
  const sorted = [...states].sort((a, b) => (
    (a.stringCount - b.stringCount)
    || (a.imp - b.imp)
    || a.index - b.index
  ))
  const result = []
  for (let index = 0; index < count; index += 1) {
    const state = sorted.find((item) => stateHasCapacity(item, moduleImp, moduleIsc))
    if (!state) return null
    const slot = firstFreeSlot(state)
    if (slot === null) return null
    bookState(state, slot, moduleImp, moduleIsc)
    result.push({ stateIndex: state.index, slot })
  }
  return result
}

function maxStringLength(moduleType, state, maxDcVoltageV, tMin, coldSunnyCellTempC) {
  const voltageLimit = asNumber(state?.inverter?.max_dc_voltage_v)
    ?? maxDcVoltageV
  const hard = maxModulesPerString(moduleType, voltageLimit, tMin)
  const mpptMax = asNumber(state?.mppt?.mppt_max_v)
    ?? asNumber(state?.inverter?.mppt_max_v)
  const soft = maxModulesForMpptRange(moduleType, mpptMax, coldSunnyCellTempC)
  if (hard === null && soft === null) return null
  if (hard === null) return soft
  if (soft === null) return hard
  return Math.min(hard, soft)
}

function checkStringVoltage({
  moduleType,
  count,
  shadedCount,
  state,
  maxDcVoltageV,
  tMin,
  tMax,
  coldSunnyCellTempC,
}) {
  const reasons = []
  const warnings = []
  const inverter = state?.inverter || {}
  const mppt = state?.mppt || {}
  const voltageLimit = asNumber(inverter.max_dc_voltage_v) ?? maxDcVoltageV
  const moduleLimit = asNumber(moduleType?.max_system_voltage_v)
  const minV = asNumber(mppt.mppt_min_v) ?? asNumber(inverter.mppt_min_v)
  const mpptMax = asNumber(mppt.mppt_max_v) ?? asNumber(inverter.mppt_max_v)
  const startV = asNumber(inverter.start_voltage_v)
  const vocCold = vocColdVoltage(moduleType, count, tMin)
  const vmpWarm = vmpAtTemperature(moduleType, count, tMax)
  const vmpCold = vmpAtTemperature(moduleType, count, coldSunnyCellTempC)

  if (count < 1) {
    reasons.push('Der String hat keine Module.')
    return { reasons, warnings, vocColdV: vocCold, vmpWarmV: vmpWarm, vmpColdV: vmpCold }
  }
  if (voltageLimit !== null && vocCold !== null && vocCold > voltageLimit + 1e-9) {
    reasons.push(
      `${count} Module in Reihe ergeben ${formatNumber(vocCold, 0)} V Leerlaufspannung `
      + `bei ${formatNumber(tMin, 0)} °C – mehr als die max. DC-Spannung von `
      + `${formatNumber(voltageLimit, 0)} V.`,
    )
  }
  if (moduleLimit !== null && vocCold !== null && vocCold > moduleLimit + 1e-9) {
    reasons.push(
      `${formatNumber(vocCold, 0)} V überschreiten die Modul-Grenze von `
      + `${formatNumber(moduleLimit, 0)} V.`,
    )
  }
  if (startV !== null && vocCold !== null && vocCold < startV - 1e-9) {
    reasons.push(
      `${count} Module erreichen die Startspannung nicht `
      + `(${formatNumber(vocCold, 0)} V kalt < ${formatNumber(startV, 0)} V).`,
    )
  }
  if (minV !== null && vmpWarm !== null && vmpWarm < minV - 1e-9) {
    reasons.push(
      `${count} Module liegen bei ${formatNumber(tMax, 0)} °C mit `
      + `${formatNumber(vmpWarm, 0)} V unter der MPPT-Mindestspannung von `
      + `${formatNumber(minV, 0)} V.`,
    )
  }
  if (mpptMax !== null && vmpCold !== null && vmpCold > mpptMax + 1e-9) {
    warnings.push(
      `An kalten, sonnigen Tagen liegt die Arbeitsspannung mit `
      + `${formatNumber(vmpCold, 0)} V über dem MPPT-Bereich (`
      + `${formatNumber(mpptMax, 0)} V) – 1 Modul weniger pro String wäre optimal.`,
    )
  }
  if (shadedCount > 0) {
    const remaining = count - shadedCount
    const bypassVmp = remaining > 0
      ? vmpAtTemperature(moduleType, remaining, tMax)
      : 0
    if (remaining < 1) {
      reasons.push('Bei Schatten wären alle Module dieses Strings überbrückt.')
    } else if (minV !== null && (bypassVmp === null || bypassVmp < minV - 1e-9)) {
      reasons.push(
        `Bei Schatten fällt der String unter den Regelbereich des MPPT: `
        + `nach Überbrückung der ${shadedCount} verschatteten Module bleiben `
        + `${remaining} Module und damit ${formatNumber(bypassVmp || 0, 0)} V bei `
        + `${formatNumber(tMax, 0)} °C – nötig sind mindestens `
        + `${formatNumber(minV, 0)} V.`,
      )
    }
  }
  return {
    reasons,
    warnings,
    vocColdV: vocCold,
    vmpWarmV: vmpWarm,
    vmpColdV: vmpCold,
    bypassVmpV: shadedCount > 0
      ? vmpAtTemperature(moduleType, Math.max(0, count - shadedCount), tMax)
      : null,
  }
}

function computeLoss({
  chunks,
  moduleType,
  moduleYieldKwh,
  states,
  assignment,
}) {
  const totalModules = chunks.reduce((sum, chunk) => sum + chunk.length, 0) || 1
  const stringLosses = chunks.map((chunk, index) => {
    const info = stringShadeInfo(chunk)
    // Exakt dasselbe Modell und dieselbe Rundung wie assessStringShadows.
    const raw = computeStringShadeLoss(chunk, moduleYieldKwh)
    const directLossKwh = round(raw.directLossKwh, 1)
    const mismatchKwh = round(raw.mismatchKwh, 1)
    const surchargeKwh = round(raw.surchargeKwh, 1)
    const mpptId = assignment?.[index]?.mpptId
      || String(states?.[assignment?.[index]?.stateIndex]?.mppt?.id || '')
    return {
      index,
      directLossKwh,
      baseLossKwh: round(raw.baseLossKwh, 1),
      surchargeKwh,
      mismatchKwh,
      parallelLossKwh: 0,
      parallelUnshaded: false,
      shadedCount: info.shadedCount,
      active: info.shadedCount > 0,
      mpptId,
      lossKwh: round(directLossKwh + mismatchKwh, 1),
    }
  })

  // Paralleler, unverschatteter String am selben MPPT: exakt dieselbe
  // 25-%-Regel wie in assessStringShadows.
  const groups = new Map()
  for (const item of stringLosses) {
    if (!item.mpptId) continue
    if (!groups.has(item.mpptId)) groups.set(item.mpptId, [])
    groups.get(item.mpptId).push(item)
  }
  for (const group of groups.values()) {
    for (const item of group) {
      const unshadedParallel = group.some((other) => (
        other.index !== item.index
        && other.shadedCount === 0
        && other.mismatchKwh <= 0.01
      ))
      if (item.mismatchKwh > 0 && unshadedParallel) {
        item.parallelUnshaded = true
        item.parallelLossKwh = round(
          item.mismatchKwh * PARALLEL_MISMATCH_SHARE,
          1,
        )
      }
      item.lossKwh = round(
        item.directLossKwh + item.mismatchKwh + item.parallelLossKwh,
        1,
      )
    }
  }

  const sum = (field) => round(
    stringLosses.reduce((total, item) => total + item[field], 0),
    1,
  )
  const mismatchKwh = sum('mismatchKwh')
  const parallelKwh = sum('parallelLossKwh')
  return {
    totalModules,
    directLossKwh: sum('directLossKwh'),
    baseLossKwh: sum('baseLossKwh'),
    surchargeKwh: sum('surchargeKwh'),
    mismatchKwh,
    parallelKwh,
    // Der Optimierer behebt Mismatch + Parallelverlust, nicht den Direktschatten.
    optimizerLossKwh: round(mismatchKwh + parallelKwh, 1),
    // Gesamtverlust inkl. Direktschatten, wie die Summe der assess-Notizen.
    lossKwh: round(
      stringLosses.reduce((total, item) => total + item.lossKwh, 0),
      1,
    ),
    stringLosses,
  }
}

function buildVariant({
  key,
  chunks,
  states,
  assignment,
  moduleType,
  moduleYieldKwh,
  maxDcVoltageV,
  tMin,
  tMax,
  coldSunnyCellTempC,
}) {
  const strings = chunks.map((chunk, index) => {
    const info = stringShadeInfo(chunk)
    const assigned = assignment?.[index] || null
    const state = assigned ? states[assigned.stateIndex] : null
    return {
      index,
      modules: chunk,
      moduleKeys: moduleKeysFor(chunk),
      count: chunk.length,
      shadedCount: info.shadedCount,
      shadedModules: info.shaded,
      maxPresence: info.maxPresence,
      presenceSum: info.presenceSum,
      mpptId: state?.mppt?.id ? String(state.mppt.id) : '',
      inputIndex: assigned?.slot || null,
      mpptName: state?.label || '',
    }
  })
  const reasons = []
  const warnings = []
  let assignmentMissing = false
  if (!assignment || assignment.length !== chunks.length) {
    assignmentMissing = true
    reasons.push('Für diese Aufteilung sind nicht genug freie MPPT-Anschlüsse vorhanden.')
  } else {
    // Spannungsprüfung je String.
    strings.forEach((string) => {
      const state = states[assignment[string.index].stateIndex]
      const check = checkStringVoltage({
        moduleType,
        count: string.count,
        shadedCount: string.shadedCount,
        state,
        maxDcVoltageV,
        tMin,
        tMax,
        coldSunnyCellTempC,
      })
      reasons.push(...check.reasons)
      warnings.push(...check.warnings)
      string.vocColdV = check.vocColdV
      string.vmpWarmV = check.vmpWarmV
      string.vmpColdV = check.vmpColdV
      string.bypassVmpV = check.bypassVmpV
    })
    // Anschlüsse, Ströme und gleiche Längen je MPPT.
    const groups = new Map()
    for (const item of strings) {
      const state = states[assignment[item.index].stateIndex]
      if (!groups.has(state.index)) groups.set(state.index, [])
      groups.get(state.index).push(item)
    }
    for (const [stateIndex, group] of groups.entries()) {
      const state = states[stateIndex]
      if (group.length > state.inputCount) {
        reasons.push(
          `${group.length} Strings am MPPT „${state.label}“, aber nur `
          + `${state.inputCount} Anschlüsse.`,
        )
      }
      const lengths = new Set(group.map((item) => item.count))
      if (lengths.size > 1) {
        reasons.push(
          `Parallele Strings am MPPT „${state.label}“ müssen gleich lang sein – `
          + `hier ${group.map((item) => item.count).join(' und ')} Module.`,
        )
      }
      const imp = asNumber(moduleType?.imp_a)
      const isc = iscHot(moduleType, tMax)
      if (state.maxInput !== null && imp !== null
        && group.length * imp > state.maxInput + 1e-9) {
        reasons.push(
          `Summe der Ströme ${formatNumber(group.length * imp, 1)} A am MPPT `
          + `„${state.label}“ > ${formatNumber(state.maxInput, 1)} A.`,
        )
      }
      if (state.maxShort !== null && isc !== null
        && group.length * isc > state.maxShort + 1e-9) {
        reasons.push(
          `Summe der Kurzschlussströme ${formatNumber(group.length * isc, 1)} A am `
          + `MPPT „${state.label}“ > ${formatNumber(state.maxShort, 1)} A.`,
        )
      }
    }
  }
  const loss = computeLoss({
    chunks,
    moduleType,
    moduleYieldKwh,
    maxDcVoltageV,
    tMin,
    tMax,
    coldSunnyCellTempC,
    states,
    assignment,
  })
  return {
    key,
    label: VARIANT_INFO[key]?.label || key,
    shortLabel: VARIANT_INFO[key]?.short || key,
    strings,
    assignment,
    assignmentMissing,
    valid: !assignmentMissing && reasons.length === 0,
    level: reasons.length ? 'invalid' : (warnings.length ? 'warn' : 'ok'),
    reasons,
    warnings,
    ...loss,
    lossPct: 0,
    recoveredKwh: 0,
    recoveredPct: 0,
    summary: describeStrings(strings),
    requiresSeparateMppts: key === 'd',
  }
}

function findUnequalCandidate({
  modules,
  shadedCount,
  states,
  moduleType,
  maxDcVoltageV,
  tMin,
  tMax,
  coldSunnyCellTempC,
}) {
  const total = modules.length
  if (!shadedCount || shadedCount >= total) {
    return {
      chunks: null,
      reason: shadedCount
        ? 'Es gibt keine unverschatteten Module für einen zweiten String.'
        : 'Ohne Schatten braucht es keine ungleiche Aufteilung.',
    }
  }
  const moduleImp = asNumber(moduleType?.imp_a)
  const moduleIsc = iscHot(moduleType, tMax)
  let best = null
  for (const cleanState of states) {
    for (const shadedState of states) {
      if (cleanState.index === shadedState.index) continue
      if (!stateHasCapacity(cleanState, moduleImp, moduleIsc)) continue
      if (!stateHasCapacity(shadedState, moduleImp, moduleIsc)) continue
      const maxClean = maxStringLength(
        moduleType, cleanState, maxDcVoltageV, tMin, coldSunnyCellTempC,
      ) ?? (total - shadedCount)
      const upper = Math.min(total - shadedCount, maxClean)
      for (let cleanCount = upper; cleanCount >= 1; cleanCount -= 1) {
        const shadedTotal = total - cleanCount
        if (shadedTotal < shadedCount) continue
        const cleanCheck = checkStringVoltage({
          moduleType,
          count: cleanCount,
          shadedCount: 0,
          state: cleanState,
          maxDcVoltageV,
          tMin,
          tMax,
          coldSunnyCellTempC,
        })
        if (cleanCheck.reasons.length) continue
        const shadedCheck = checkStringVoltage({
          moduleType,
          count: shadedTotal,
          shadedCount,
          state: shadedState,
          maxDcVoltageV,
          tMin,
          tMax,
          coldSunnyCellTempC,
        })
        if (shadedCheck.reasons.length) continue
        const candidate = {
          cleanState,
          shadedState,
          cleanCount,
          shadedTotal,
          level: (cleanCheck.warnings.length || shadedCheck.warnings.length) ? 'warn' : 'ok',
        }
        if (!best
          || candidate.cleanCount > best.cleanCount
          || (candidate.cleanCount === best.cleanCount
            && candidate.level === 'ok' && best.level !== 'ok')) {
          best = candidate
        }
        break
      }
    }
  }
  if (!best) {
    return {
      chunks: null,
      reason:
        'Ungleiche Längen sind hier nicht sicher: Der kürzere, verschattete String '
        + 'würde bei Schatten unter die MPPT-Mindestspannung fallen oder es fehlen '
        + 'zwei getrennte MPPT-Anschlüsse.',
    }
  }
  // Der lange String bleibt komplett unverschattet: Er wird aus den klaren
  // Modulen gebildet, der Rest (inkl. aller Schattenmodule) kommt in den
  // kürzeren String.
  const clearModules = modules.filter((module) => !moduleIsShaded(module))
  const cleanChunk = [...clearModules].sort(byColumn).slice(0, best.cleanCount)
  const cleanKeys = new Set(cleanChunk.map((module) => String(module?.key || '')))
  const shadedModules = modules.filter((module) => !cleanKeys.has(String(module?.key || '')))
  const shadedList = shadedModules.filter(moduleIsShaded)
  const shadedClear = shadedModules.filter((module) => !moduleIsShaded(module))
  const shadedChunk = [...shadedList]
  if (shadedChunk.length > best.shadedTotal) {
    return { chunks: null, reason: 'Die Aufteilung passt nicht zur Modulzahl.' }
  }
  const centroidSource = shadedList.length ? shadedList : shadedModules
  const nearest = [...shadedClear].sort((a, b) => (
    distanceSquared(a, centroidSource[0]) - distanceSquared(b, centroidSource[0])
  ))
  while (shadedChunk.length < best.shadedTotal && nearest.length) {
    shadedChunk.push(nearest.shift())
  }
  if (shadedChunk.length !== best.shadedTotal) {
    return { chunks: null, reason: 'Die Aufteilung passt nicht zur Modulzahl.' }
  }
  const cleanState = best.cleanState
  const shadedState = best.shadedState
  const cleanSlot = firstFreeSlot(cleanState)
  const shadedSlot = firstFreeSlot(shadedState)
  if (cleanSlot === null || shadedSlot === null) {
    return { chunks: null, reason: 'Kein freier Anschluss für die getrennten MPPTs.' }
  }
  bookState(cleanState, cleanSlot, moduleImp, moduleIsc)
  bookState(shadedState, shadedSlot, moduleImp, moduleIsc)
  return {
    chunks: [cleanChunk, shadedChunk],
    assignment: [
      { stateIndex: cleanState.index, slot: cleanSlot },
      { stateIndex: shadedState.index, slot: shadedSlot },
    ],
  }
}

/**
 * Berechnet die Aufteilungs-Varianten einer Fläche (oder eines MPPT-Verbunds).
 *
 * ``modules`` sind die Einträge aus ``computeSurfaceShadowReport`` (mit key,
 * row/col bzw. x/y, annualPct, annualShadePct, level). ``strings`` sind die
 * aktuell geplanten Strings mit ``modules``, optional ``moduleKeys``,
 * ``mpptId`` und ``inputIndex``. ``mppts`` ist die Liste aus dem Dialog
 * (``{mppt, inverter, inputCount, label}``).
 */
export function splitStringVariants({
  modules = [],
  strings = [],
  moduleType = null,
  mppts = [],
  surface = null,
  estimateYieldKwh = null,
  designMinTempC = -20,
  designMaxCellTempC = 70,
  coldSunnyCellTempC = COLD_SUNNY_CELL_TEMP_C,
  maxDcVoltageV = null,
  electricityPriceEurKwh = FALLBACK_ELECTRICITY_PRICE_EUR_KWH,
  optimizer = null,
} = {}) {
  const list = [...(modules || [])]
  const total = list.length
  const defs = [...(strings || [])].map((item, index) => {
    if (Array.isArray(item?.moduleKeys) && item.moduleKeys.length) return item
    const saved = Array.isArray(surface?.string_modules)
      ? surface.string_modules[index]
      : null
    const keys = Array.isArray(saved)
      ? saved
      : (Array.isArray(saved?.modules) ? saved.modules : [])
    return keys.length ? { ...item, moduleKeys: keys } : item
  })
  const shadedAll = list.filter(moduleIsShaded)
  const price = Math.max(0, Number(electricityPriceEurKwh) || FALLBACK_ELECTRICITY_PRICE_EUR_KWH)
  const normalizedType = normalizeModuleData(moduleType)
  const tMin = Number(designMinTempC) || -20
  const tMax = Number(designMaxCellTempC) || 70
  const tColdSunny = Number(coldSunnyCellTempC) || COLD_SUNNY_CELL_TEMP_C
  const surfaceKwp = total * (Number(normalizedType?.wp) || 0) / 1000
  const estimated = asNumber(estimateYieldKwh)
  const surfaceYieldKwh = estimated !== null && estimated > 0
    ? estimated
    : surfaceKwp * 1000
  // Dieselbe Rundung wie assessStringShadows (moduleYieldFor + round(...,1)).
  const moduleYieldKwh = total > 0 ? round(surfaceYieldKwh / total, 1) : 0
  const moduleImp = asNumber(normalizedType?.imp_a)
  const moduleIsc = iscHot(normalizedType, tMax)

  if (!total || defs.length < 2 || !moduleType) {
    return {
      surfaceId: surface?.id ? String(surface.id) : null,
      totalModules: total,
      shadedCount: shadedAll.length,
      hasShade: shadedAll.length > 0,
      hasRecommendation: false,
      variants: [],
      reference: null,
      best: null,
      recommendation: null,
      optimizer: null,
      comparison: null,
      electricityPriceEurKwh: price,
      surfaceYieldKwh,
      error: !moduleType
        ? 'Für die Aufteilung fehlen die Moduldaten.'
        : 'Für eine andere Aufteilung braucht es mindestens zwei Strings.',
    }
  }

  // --- Referenz a: heutige Aufteilung ---------------------------------
  const referenceChunks = normalizedChunks(
    splitModulesByStrings(list, defs.map((item) => ({
      modules: item.modules,
      moduleKeys: item.moduleKeys,
    }))),
    total,
  )
  const referenceAssigned = assignEqualStrings(
    mppts, defs, referenceChunks.length, moduleImp, moduleIsc,
  )
  const reference = buildVariant({
    key: 'a',
    chunks: referenceChunks,
    states: referenceAssigned.states,
    assignment: referenceAssigned.assignment,
    moduleType: normalizedType,
    moduleYieldKwh,
    maxDcVoltageV,
    tMin,
    tMax,
    coldSunnyCellTempC: tColdSunny,
  })

  const variants = [reference]
  const lengths = equalLengths(defs, total)

  // --- b: Blöcke, spalten- oder reihenweise ---------------------------
  const columnChunks = normalizedChunks(
    chunksForOrder(list, lengths, byColumn),
    total,
  )
  const rowChunks = normalizedChunks(chunksForOrder(list, lengths, byRow), total)
  const blockCandidates = [
    { order: 'columns', chunks: columnChunks },
    { order: 'rows', chunks: rowChunks },
  ]
  let block = null
  for (const candidate of blockCandidates) {
    const assigned = assignEqualStrings(
      mppts, defs, candidate.chunks.length, moduleImp, moduleIsc,
    )
    const built = buildVariant({
      key: 'b',
      chunks: candidate.chunks,
      states: assigned.states,
      assignment: assigned.assignment,
      moduleType: normalizedType,
      moduleYieldKwh,
      maxDcVoltageV,
      tMin,
      tMax,
      coldSunnyCellTempC: tColdSunny,
    })
    built.blockOrder = candidate.order
    if (!block
      || (built.valid && !block.valid)
      || (built.valid === block.valid && built.lossKwh < block.lossKwh)) {
      block = built
    }
  }
  if (block) {
    block.label = block.blockOrder === 'rows'
      ? 'Blöcke (oben/unten)'
      : 'Blöcke (links/rechts)'
    variants.push(block)
  }

  // --- c: verschattete Module in einem String bündeln -----------------
  const togetherChunks = normalizedChunks(
    shadedTogetherChunks(list, lengths),
    total,
  )
  const togetherAssigned = assignEqualStrings(
    mppts, defs, togetherChunks.length, moduleImp, moduleIsc,
  )
  const together = buildVariant({
    key: 'c',
    chunks: togetherChunks,
    states: togetherAssigned.states,
    assignment: togetherAssigned.assignment,
    moduleType: normalizedType,
    moduleYieldKwh,
    maxDcVoltageV,
    tMin,
    tMax,
    coldSunnyCellTempC: tColdSunny,
  })
  variants.push(together)

  // --- d: ungleiche Längen, nur auf getrennten MPPTs ------------------
  const unequalStates = makeStates(mppts)
  if (unequalStates.length >= 2) {
    const unequal = findUnequalCandidate({
      modules: list,
      shadedCount: shadedAll.length,
      states: unequalStates,
      moduleType: normalizedType,
      maxDcVoltageV,
      tMin,
      tMax,
      coldSunnyCellTempC: tColdSunny,
    })
    if (unequal.chunks) {
      const variant = buildVariant({
        key: 'd',
        chunks: unequal.chunks,
        states: unequalStates,
        assignment: unequal.assignment,
        moduleType: normalizedType,
        moduleYieldKwh,
        maxDcVoltageV,
        tMin,
        tMax,
        coldSunnyCellTempC: tColdSunny,
      })
      variants.push(variant)
    } else {
      variants.push({
        key: 'd',
        label: VARIANT_INFO.d.label,
        shortLabel: VARIANT_INFO.d.short,
        strings: [],
        assignment: null,
        valid: false,
        level: 'invalid',
        reasons: [unequal.reason],
        warnings: [],
        totalModules: total,
        directLossKwh: 0,
        bypassKwh: 0,
        surchargeKwh: 0,
        parallelKwh: 0,
        mismatchKwh: 0,
        lossKwh: 0,
        lossPct: 0,
        recoveredKwh: 0,
        recoveredPct: 0,
        summary: '',
        requiresSeparateMppts: true,
      })
    }
  } else {
    variants.push({
      key: 'd',
      label: VARIANT_INFO.d.label,
      shortLabel: VARIANT_INFO.d.short,
      strings: [],
      assignment: null,
      valid: false,
      level: 'invalid',
      reasons: [
        'Ungleiche Stringlängen sind nur auf getrennten MPPTs erlaubt. '
        + 'Beide Strings würden sonst parallel am selben MPPT liegen.',
      ],
      warnings: [],
      totalModules: total,
      directLossKwh: 0,
      bypassKwh: 0,
      surchargeKwh: 0,
      parallelKwh: 0,
      mismatchKwh: 0,
      lossKwh: 0,
      lossPct: 0,
      recoveredKwh: 0,
      recoveredPct: 0,
      summary: '',
      requiresSeparateMppts: true,
    })
  }

  // --- Bewertung relativ zur heutigen Aufteilung ----------------------
  for (const variant of variants) {
    variant.lossPct = surfaceYieldKwh > 0
      ? (variant.lossKwh / surfaceYieldKwh) * 100
      : 0
    variant.recoveredKwh = round(
      Math.max(0, reference.lossKwh - variant.lossKwh),
      1,
    )
    variant.recoveredPct = surfaceYieldKwh > 0
      ? round((variant.recoveredKwh / surfaceYieldKwh) * 100, 1)
      : 0
    variant.recoveredEur = round(variant.recoveredKwh * price, 1)
  }

  const candidates = variants
    .filter((variant) => (
      variant.key !== 'a'
      && variant.valid
      && variant.recoveredKwh > MIN_RECOVERY_KWH
    ))
    .sort((a, b) => (
      (b.recoveredKwh - a.recoveredKwh)
      || (a.level === 'ok' ? -1 : 1) - (b.level === 'ok' ? -1 : 1)
      || (a.key === 'd' ? -1 : 1)
    ))
  const best = candidates[0] || null

  // Der Dialog übergibt die bereits berechneten note.optimizer-Werte
  // (Summe je Fläche). Nur für reine Tests ohne Notizen wird ersatzweise
  // aus demselben Referenzverlust gerechnet.
  const suppliedOptimizer = optimizer && typeof optimizer === 'object'
    ? optimizer
    : (shadedAll.length > 0
      ? {
        count: shadedAll.length,
        costMinEur: shadedAll.length * OPTIMIZER_PRICE_MIN_EUR,
        costMaxEur: shadedAll.length * OPTIMIZER_PRICE_MAX_EUR,
        recoveredKwh: round(
          reference.optimizerLossKwh * OPTIMIZER_RECOVERY_SHARE,
          1,
        ),
      }
      : null)
  let effectiveOptimizer = null
  if (suppliedOptimizer) {
    const recoveredKwh = round(Number(suppliedOptimizer.recoveredKwh) || 0, 1)
    const recoveredEur = suppliedOptimizer.recoveredEur !== undefined
      ? round(Number(suppliedOptimizer.recoveredEur) || 0, 1)
      : round(recoveredKwh * price, 1)
    const costMinEur = round(Number(suppliedOptimizer.costMinEur) || 0, 0)
    const costMaxEur = round(Number(suppliedOptimizer.costMaxEur) || 0, 0)
    const payback = Number(suppliedOptimizer.paybackYears)
    effectiveOptimizer = {
      ...suppliedOptimizer,
      count: Math.max(0, Math.round(Number(suppliedOptimizer.count) || 0)),
      costMinEur,
      costMaxEur,
      recoveredKwh,
      recoveredEur,
      paybackYears: Number.isFinite(payback)
        ? round(payback, 1)
        : ((costMinEur + costMaxEur) / 2 > 0 && recoveredKwh > 0
          ? round((costMinEur + costMaxEur) / 2 / (recoveredKwh * price), 1)
          : null),
      priceMinEur: OPTIMIZER_PRICE_MIN_EUR,
      priceMaxEur: OPTIMIZER_PRICE_MAX_EUR,
    }
    effectiveOptimizer.text = `Optimierer nur für die ${effectiveOptimizer.count} `
      + `${effectiveOptimizer.count === 1 ? 'verschattete Modul' : 'verschatteten Module'}: `
      + `ca. ${OPTIMIZER_PRICE_MIN_EUR}–${OPTIMIZER_PRICE_MAX_EUR} € je Stück, `
      + `holt ca. ${formatKwh(effectiveOptimizer.recoveredKwh)} kWh/Jahr zurück `
      + `(${formatEuro(effectiveOptimizer.recoveredEur)} €/Jahr).`
    if (effectiveOptimizer.paybackYears !== null) {
      effectiveOptimizer.text += ` Amortisation ca. ${formatNumber(effectiveOptimizer.paybackYears, 1)} Jahre.`
    }
  }

  let comparison = null
  if (best && effectiveOptimizer) {
    const share = effectiveOptimizer.recoveredKwh > 0
      ? best.recoveredKwh / effectiveOptimizer.recoveredKwh
      : (best.recoveredKwh > 0 ? 1 : 0)
    const payback = effectiveOptimizer.paybackYears
    const splitSuffices = share >= SPLIT_SUFFICIENT_SHARE
      || (payback !== null && payback > MAX_OPTIMIZER_PAYBACK_YEARS)
    comparison = {
      splitRecoveredKwh: round(best.recoveredKwh, 1),
      splitRecoveredEur: round(best.recoveredKwh * price, 1),
      optimizerRecoveredKwh: effectiveOptimizer.recoveredKwh,
      optimizerRecoveredEur: effectiveOptimizer.recoveredEur,
      optimizerCostMinEur: effectiveOptimizer.costMinEur,
      optimizerCostMaxEur: effectiveOptimizer.costMaxEur,
      optimizerPaybackYears: effectiveOptimizer.paybackYears,
      share: round(share, 2),
      verdict: splitSuffices ? 'split' : 'optimizer',
      verdictLabel: splitSuffices
        ? 'Strings anders verlegen reicht'
        : 'Optimierer sind die bessere Lösung',
      verdictText: splitSuffices
        ? `Strings anders verlegen reicht: ca. ${formatKwh(best.recoveredKwh)} kWh/Jahr `
          + `(${formatEuro(best.recoveredKwh * price)} €/Jahr) bei 0 € Mehrkosten. `
          + `Der Optimierer würde ca. ${formatKwh(effectiveOptimizer.recoveredKwh)} kWh/Jahr holen.`
          + (payback !== null
            ? ` Die Optimierer-Amortisation liegt bei ca. ${formatNumber(payback, 1)} Jahren.`
            : '')
        : `Optimierer sind die bessere Lösung: ca. ${formatKwh(effectiveOptimizer.recoveredKwh)} kWh/Jahr `
          + `gegen ca. ${formatKwh(best.recoveredKwh)} kWh/Jahr beim Umlegen.`
          + (payback !== null
            ? ` Die Optimierer-Amortisation liegt bei ca. ${formatNumber(payback, 1)} Jahren.`
            : ''),
    }
  }

  const recommendation = best
    ? {
      variant: best,
      key: best.key,
      label: best.label,
      summary: best.summary,
      recoveredKwh: round(best.recoveredKwh, 1),
      recoveredEur: round(best.recoveredKwh * price, 1),
      recoveredPct: round(best.recoveredPct, 1),
      lossKwh: round(best.lossKwh, 1),
      lossPct: round(best.lossPct, 1),
      level: best.level,
      warnings: best.warnings,
      requiresSeparateMppts: best.key === 'd',
      costEur: 0,
      text: `0 € Mehrkosten, holt ca. ${formatKwh(best.recoveredKwh)} kWh/Jahr `
        + `zurück (${formatEuro(best.recoveredKwh * price)} €/Jahr).`,
      comparison,
    }
    : null

  return {
    surfaceId: surface?.id ? String(surface.id) : null,
    surfaceName: surface?.name ? String(surface.name) : '',
    totalModules: total,
    shadedCount: shadedAll.length,
    shadedModules: shadedAll,
    hasShade: shadedAll.length > 0,
    hasRecommendation: Boolean(recommendation),
    variants,
    reference,
    best,
    recommendation,
    optimizer: effectiveOptimizer,
    comparison,
    electricityPriceEurKwh: price,
    surfaceYieldKwh,
    moduleYieldKwh,
    stringsHint: best?.key === 'd'
      ? 'Die Strings gehören auf getrennte MPPTs – nur so sind ungleiche Längen erlaubt.'
      : '',
    error: '',
  }
}

/**
 * Übersetzt eine berechnete Variante in das persistente Planner-Format.
 * Reine Funktion – erst der Aufrufer entscheidet, ob er das Ergebnis speichert.
 */
export function stringModulesFromVariant(variant) {
  return (variant?.strings || [])
    .map((item) => ({
      modules: [...(item.moduleKeys || [])],
      mppt_id: item.mpptId || null,
      input_index: item.inputIndex || null,
    }))
    .filter((item) => item.modules.length)
}

/** Anschluss-Zuordnung (``surfaceId:index`` → ``mpptId::slot``) einer Variante. */
export function stringAssignmentsFromVariant(surfaceId, variant) {
  const result = {}
  ;(variant?.strings || []).forEach((item, index) => {
    if (item.mpptId && item.inputIndex) {
      result[`${surfaceId}:${index}`] = `${item.mpptId}::${item.inputIndex}`
    }
  })
  return result
}

/** Modul-Schlüssel aus einem Planner-Raster (für die gespeicherte Zuordnung). */
export function moduleKeysFromGrid(grid) {
  const entries = []
  for (const cell of grid?.cells || []) {
    if (!cell?.usable) continue
    entries.push({
      key: `cell:${cell.row}:${cell.col}`,
      kind: 'cell',
      row: cell.row,
      col: cell.col,
      x: cell.x,
      y: cell.y,
    })
  }
  for (const module of grid?.freeModules || []) {
    if (!module?.valid) continue
    entries.push({
      key: `free:${module.id}`,
      kind: 'free',
      id: module.id,
      x: module.x_m,
      y: module.y_m,
    })
  }
  entries.sort((a, b) => {
    if (a.kind !== b.kind) return a.kind === 'cell' ? -1 : 1
    if (a.kind === 'cell') return (a.row - b.row) || (a.col - b.col)
    return (b.y - a.y) || (a.x - b.x)
  })
  return entries
}

/** Prüft, ob eine gespeicherte Zuordnung noch alle aktuellen Module abdeckt. */
export function stringModulesAreCurrent(stringModules, modules) {
  const lists = Array.isArray(stringModules) ? stringModules : []
  if (!lists.length) return false
  const keys = (modules || []).map((module) => String(module?.key || '')).filter(Boolean)
  if (!keys.length) return false
  const assigned = lists.flatMap((entry) => (
    Array.isArray(entry?.modules) ? entry.modules.map(String) : []
  ))
  if (assigned.length !== keys.length) return false
  if (new Set(assigned).size !== keys.length) return false
  const set = new Set(assigned)
  return keys.every((key) => set.has(key))
}

export default {
  MAX_OPTIMIZER_PAYBACK_YEARS,
  MIN_RECOVERY_KWH,
  SPLIT_SUFFICIENT_SHARE,
  STRING_MISMATCH_SURCHARGE,
  moduleKeysFromGrid,
  splitStringVariants,
  stringAssignmentsFromVariant,
  stringModulesAreCurrent,
  stringModulesFromVariant,
}

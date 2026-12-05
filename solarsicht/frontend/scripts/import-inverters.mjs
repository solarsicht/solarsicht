#!/usr/bin/env node
/**
 * Importiert research/inverters/inverters.json in
 * src/data/inverterTemplates.js.
 *
 * Regeln:
 *  - Die drei generischen Vorlagen aus GENERIC_INVERTER_TEMPLATES bleiben
 *    immer vorne und unverändert.
 *  - Recherchierte Einträge werden validiert und nach Hersteller/Modell
 *    sortiert angehängt.
 *  - Werte dürfen null sein (unbekannt); Pflicht sind id, manufacturer,
 *    model, verification und mppts.
 *  - verification ist "datasheet" oder "secondary"; bei "secondary" wird
 *    gewarnt, damit die UI den gelben Prüfhinweis zeigt.
 *  - research/ wird nur gelesen, nie verändert.
 */

import { readFile, writeFile } from 'node:fs/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'
import path from 'node:path'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const DEFAULT_INPUT = path.resolve(HERE, '../../research/inverters/inverters.json')
const DEFAULT_OUTPUT = path.resolve(HERE, '../src/data/inverterTemplates.js')
const TEMPLATE_MODULE = pathToFileURL(
  path.resolve(HERE, '../src/data/inverterTemplates.js'),
).href

const NUMBER_FIELDS = [
  'ac_power_kw',
  'max_pv_power_kw',
  'max_dc_voltage_v',
  'mppt_min_v',
  'mppt_max_v',
  'start_voltage_v',
]
const STRING_FIELDS = [
  'id', 'manufacturer', 'model', 'source_note', 'source_url',
  'source_title', 'retrieved',
]
const MPPT_NUMBER_FIELDS = [
  'max_input_current_a',
  'max_short_circuit_current_a',
]
const BATTERY_VALUES = ['hybrid', 'battery_ready', 'charger', 'battery_inverter', 'none']
const BATTERY_VOLTAGE_VALUES = ['low', 'high']
const VERIFICATION_VALUES = ['datasheet', 'secondary']

function nullableNumber(value, label) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  if (!Number.isFinite(number) || number < 0) {
    throw new Error(`${label} muss eine Zahl ≥ 0 oder null sein.`)
  }
  return number
}

function requiredString(value, label) {
  const text = String(value ?? '').trim()
  if (!text) throw new Error(`${label} fehlt.`)
  return text
}

function nullableString(value) {
  if (value === null || value === undefined) return null
  const text = String(value).trim()
  return text || null
}

/** Validiert einen einzelnen Wechselrichter-Eintrag und normalisiert ihn. */
export function validateInverter(raw, index = 0) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    throw new Error(`Eintrag ${index + 1}: Objekt erwartet.`)
  }
  const id = requiredString(raw.id, `Eintrag ${index + 1}: id`)
  const manufacturer = requiredString(
    raw.manufacturer,
    `Eintrag ${index + 1} (${id}): manufacturer`,
  )
  const model = requiredString(raw.model, `Eintrag ${index + 1} (${id}): model`)
  const verification = requiredString(raw.verification, `${id}.verification`)
  if (!VERIFICATION_VALUES.includes(verification)) {
    throw new Error(
      `${id}.verification muss ${VERIFICATION_VALUES.join(' oder ')} sein.`,
    )
  }
  if (verification === 'secondary') {
    console.warn(
      `WARNUNG ${id}: nur Händler-/Drittquelle (verification=secondary) – `
      + 'Werte vor Kauf/Aufbau mit Datenblatt/Typenschild prüfen.',
    )
  }
  const battery = requiredString(raw.battery, `${id}.battery`)
  if (!BATTERY_VALUES.includes(battery)) {
    throw new Error(`${id}.battery muss ${BATTERY_VALUES.join(', ')} sein.`)
  }
  let batteryVoltage = raw.battery_voltage
  if (batteryVoltage === undefined || batteryVoltage === '') batteryVoltage = null
  if (batteryVoltage !== null && !BATTERY_VOLTAGE_VALUES.includes(batteryVoltage)) {
    throw new Error(`${id}.battery_voltage muss 'low', 'high' oder null sein.`)
  }
  if (raw.backup !== undefined && typeof raw.backup !== 'boolean') {
    throw new Error(`${id}.backup muss true oder false sein.`)
  }
  const backup = raw.backup === true
  if (battery === 'none' && batteryVoltage !== null) {
    throw new Error(`${id}.battery_voltage muss bei battery='none' null sein.`)
  }
  if (battery === 'charger' && batteryVoltage !== null) {
    throw new Error(`${id}.battery_voltage muss bei battery='charger' null sein.`)
  }
  if (battery === 'none' && backup) {
    throw new Error(`${id}.backup darf bei battery='none' nicht true sein.`)
  }
  if (battery === 'battery_inverter') {
    if (!['low', 'high'].includes(batteryVoltage)) {
      throw new Error(`${id}.battery_voltage muss bei battery='battery_inverter' low/high sein.`)
    }
    if (!backup) throw new Error(`${id}.backup muss bei battery='battery_inverter' true sein.`)
    if (!(Number(raw.ac_power_kw) > 0)) {
      throw new Error(`${id}.ac_power_kw muss bei battery='battery_inverter' > 0 sein.`)
    }
  }
  const result = { id, manufacturer, model, battery, battery_voltage: batteryVoltage, backup }
  for (const field of NUMBER_FIELDS.slice(1)) {
    result[field] = nullableNumber(raw[field], `${id}.${field}`)
  }
  result.ac_power_kw = nullableNumber(raw.ac_power_kw, `${id}.ac_power_kw`)

  const mppts = Array.isArray(raw.mppts) ? raw.mppts : []
  if (battery === 'battery_inverter' && mppts.length) {
    throw new Error(`${id}: battery_inverter darf keine MPPTs haben (kein PV-Eingang).`)
  }
  if (battery !== 'battery_inverter' && !mppts.length) {
    throw new Error(`${id}: mindestens ein MPPT-Eintrag ist erforderlich.`)
  }
  result.mppts = mppts.map((entry, mpptIndex) => {
    if (!entry || typeof entry !== 'object') {
      throw new Error(`${id}.mppts[${mpptIndex}]: Objekt erwartet.`)
    }
    const count = Number(entry.input_count)
    if (!Number.isInteger(count) || count < 1 || count > 8) {
      throw new Error(`${id}.mppts[${mpptIndex}].input_count muss 1..8 sein.`)
    }
    const normalized = { input_count: count }
    for (const field of MPPT_NUMBER_FIELDS) {
      normalized[field] = nullableNumber(
        entry[field],
        `${id}.mppts[${mpptIndex}].${field}`,
      )
    }
    return normalized
  })
  result.source_note = nullableString(raw.source_note)
  result.source_url = nullableString(raw.source_url)
  result.verification = verification
  result.source_title = nullableString(raw.source_title)
  result.retrieved = nullableString(raw.retrieved)
  return result
}

/** Liest Array oder {inverters:[...]} und validiert alle Einträge. */
export function parseInverterDocument(document) {
  const list = Array.isArray(document)
    ? document
    : Array.isArray(document?.inverters)
      ? document.inverters
      : null
  if (!list) {
    throw new Error('inverters.json muss eine Liste oder {"inverters": [...]} enthalten.')
  }
  const seen = new Set()
  return list.map((entry, index) => {
    const normalized = validateInverter(entry, index)
    if (seen.has(normalized.id)) {
      throw new Error(`Doppelte id: ${normalized.id}`)
    }
    seen.add(normalized.id)
    return normalized
  })
}

/** Generische Einträge vorne, danach sortiert nach Hersteller/Modell. */
export function mergeInverterTemplates(generic, imported) {
  const genericIds = new Set(generic.map((entry) => entry.id))
  const sorted = [...imported]
    .filter((entry) => !genericIds.has(entry.id))
    .sort((a, b) => (
      a.manufacturer.localeCompare(b.manufacturer, 'de')
      || a.model.localeCompare(b.model, 'de')
      || a.id.localeCompare(b.id)
    ))
  return [...generic, ...sorted]
}

function renderModule(generic, all) {
  return `/**
 * Wechselrichter-Vorlagen für den Planer und den Systemdialog.
 *
 * Die generischen Einträge stehen immer vorne. Recherchierte Einträge werden
 * aus research/inverters/inverters.json mit
 * \`node scripts/import-inverters.mjs\` importiert (nicht von Hand pflegen).
 * Alle Werte bleiben im Dialog änderbar.
 */

export const GENERIC_INVERTER_TEMPLATES = ${JSON.stringify(generic, null, 2)}

/** Alle Vorlagen, generische zuerst, danach nach Hersteller/Modell sortiert. */
export const INVERTER_TEMPLATES = ${JSON.stringify(all, null, 2)}
`
}

async function main() {
  const inputPath = process.argv[2] ? path.resolve(process.argv[2]) : DEFAULT_INPUT
  const outputPath = process.argv[3] ? path.resolve(process.argv[3]) : DEFAULT_OUTPUT
  const { GENERIC_INVERTER_TEMPLATES } = await import(TEMPLATE_MODULE)

  let imported = []
  try {
    const raw = await readFile(inputPath, 'utf8')
    imported = parseInverterDocument(JSON.parse(raw))
    console.log(`Gelesen: ${imported.length} Wechselrichter aus ${inputPath}`)
  } catch (error) {
    if (error?.code === 'ENOENT') {
      console.warn(`Keine Datei gefunden: ${inputPath} – nur generische Vorlagen bleiben.`)
    } else {
      throw error
    }
  }

  const all = mergeInverterTemplates(GENERIC_INVERTER_TEMPLATES, imported)
  await writeFile(outputPath, renderModule(GENERIC_INVERTER_TEMPLATES, all), 'utf8')
  console.log(`Geschrieben: ${all.length} Vorlagen nach ${outputPath}`)
}

const invokedDirectly = process.argv[1]
  && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)
if (invokedDirectly) {
  main().catch((error) => {
    console.error(`Import fehlgeschlagen: ${error.message}`)
    process.exitCode = 1
  })
}

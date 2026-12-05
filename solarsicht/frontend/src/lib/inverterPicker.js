/**
 * Darstellung, Suche und Sortierung der Wechselrichter-Vorlagen.
 *
 * Framework-frei, damit die Regeln im Node-Test geprüft werden können:
 *  - Label: „Hersteller · Modell · X kW · N MPPT“ (bei mehreren Eingängen je
 *    MPPT zusätzlich „/ M Eingänge“).
 *  - Sortierung: generische Vorlagen zuerst, dann Hersteller alphabetisch,
 *    innerhalb des Herstellers nach AC-Leistung.
 *  - Suche: Hersteller/Modell sowie „20 kW“ / „20k“ als Leistungsfilter.
 */

export const INVERTER_POWER_RANGES = [
  { value: 'all', label: 'Alle' },
  { value: 'up6', label: 'bis 6 kW', min: -Infinity, max: 6 },
  { value: '6-12', label: '6–12 kW', min: 6, max: 12 },
  { value: '12-20', label: '12–20 kW', min: 12, max: 20 },
  { value: 'over20', label: 'über 20 kW', min: 20, max: Infinity },
]

export const INVERTER_BATTERY_VALUES = [
  'hybrid', 'battery_ready', 'charger', 'battery_inverter', 'none',
]

export const INVERTER_BATTERY_GROUPS = [
  {
    value: 'with_battery',
    label: 'Mit Akku-Anschluss (Hybrid)',
    description: 'Standard für Neuplanungen mit Speicher oder Notstrom. Der Akku selbst ist ein eigenes Gerät (48 V oder Hochvolt) und wird am Batterieeingang angeschlossen.',
    values: ['hybrid', 'battery_ready'],
  },
  {
    value: 'without_battery',
    label: 'Ohne Akku-Anschluss (String-Wechselrichter)',
    description: 'Für Bestandsanlagen oder AC-gekoppelte Erweiterungen.',
    values: ['none'],
  },
  {
    value: 'victron',
    label: 'Victron (für Kenner)',
    description: 'SmartSolar-Laderegler, MultiPlus-II und Quattro – nur wenn du Victron bewusst einsetzt.',
    values: ['charger', 'battery_inverter'],
  },
]

/** Die zwei Hauptspalten im Planer – Victron ist eine eigene, kleinere Gruppe. */
export const INVERTER_MAIN_GROUPS = INVERTER_BATTERY_GROUPS.filter(
  (group) => group.value !== 'victron',
)

export const INVERTER_BATTERY_BADGES = {
  hybrid: 'Hybrid · Akku-Anschluss',
  battery_ready: 'Akku-Anschluss nachrüstbar',
  charger: 'Laderegler (DC)',
  battery_inverter: 'Batterie-WR (kein PV)',
  none: 'ohne Akku-Anschluss',
}

export function inverterBatteryType(template) {
  const value = String(template?.battery || '').toLowerCase()
  return INVERTER_BATTERY_VALUES.includes(value) ? value : 'none'
}

export function inverterIsVictron(template) {
  return ['charger', 'battery_inverter'].includes(inverterBatteryType(template))
}

/** Batteriefähig im weiteren Sinn (auch Laderegler/Batterie-WR). */
export function inverterHasBattery(template) {
  return inverterBatteryType(template) !== 'none'
}

export function inverterHasPvInput(template) {
  return (template?.mppts || []).length > 0
}

export function inverterBatteryGroup(template) {
  if (inverterIsVictron(template)) return 'victron'
  return inverterHasBattery(template) ? 'with_battery' : 'without_battery'
}

export function inverterBatteryBadge(template) {
  return INVERTER_BATTERY_BADGES[inverterBatteryType(template)] || INVERTER_BATTERY_BADGES.none
}

export function inverterBatteryVoltageLabel(template) {
  if (!inverterHasBattery(template)) return ''
  if (template?.battery_voltage === 'low') return 'Niedervolt 48 V'
  if (template?.battery_voltage === 'high') return 'Hochvolt'
  return ''
}

/** Hinweis für Geräte ohne PV-Eingang (MultiPlus-II/Quattro). */
export function inverterNoPvWarning(template) {
  if (inverterBatteryType(template) !== 'battery_inverter') return ''
  return 'Kein PV-Eingang – Module über SmartSolar-MPPT-Laderegler oder einen '
    + 'AC-gekoppelten Wechselrichter anschließen'
}

/** Label für Dropdown-Einträge inkl. Badge und Akku-Spannung. */
export function inverterTemplateOptionLabel(template) {
  if (!template) return ''
  const parts = [inverterTemplateLabel(template), inverterBatteryBadge(template)]
  const voltage = inverterBatteryVoltageLabel(template)
  if (voltage) parts.push(voltage)
  return parts.filter(Boolean).join(' · ')
}

/**
 * Teilt eine bereits gefilterte/sortierte Liste in die zwei Hauptspalten und
 * die eigene Victron-Gruppe.
 */
export function splitInverterTemplates(templates) {
  const withBattery = []
  const withoutBattery = []
  const victron = []
  for (const template of templates || []) {
    const group = inverterBatteryGroup(template)
    if (group === 'with_battery') withBattery.push(template)
    else if (group === 'without_battery') withoutBattery.push(template)
    else victron.push(template)
  }
  return { withBattery, withoutBattery, victron }
}

/**
 * Gelber Hinweis, wenn Speicher/Notstrom gewünscht ist, aber ein reiner
 * String-Wechselrichter gewählt wurde.
 */
export function inverterBatteryWarning(template, { batteryKwh = 0, backup = false } = {}) {
  if (!template || inverterIsVictron(template) || inverterHasBattery(template)) return ''
  if (!(Number(batteryKwh) > 0) && !backup) return ''
  return 'Dieser Wechselrichter kann keinen Akku – für Speicher/Notstrom brauchst du einen '
    + 'Hybrid-Wechselrichter (oder einen zusätzlichen AC-gekoppelten Batterie-Wechselrichter).'
}

/** Gelber Hinweis bei Notstrom, wenn das Datenblatt keinen Backup-Ausgang bestätigt. */
export function inverterBackupWarning(template, { backup = false } = {}) {
  if (!backup || !template || inverterIsVictron(template) || !inverterHasBattery(template)) return ''
  if (template.backup === true) return ''
  return 'Notstrom-Ausgang laut Datenblatt prüfen.'
}

export function isGenericInverterTemplate(template) {
  return String(template?.id || '').startsWith('generic')
    || (!template?.source_url && String(template?.manufacturer || '') === 'Generisch')
}

export const INVERTER_SECONDARY_HINT = 'Werte nicht aus dem Original-Datenblatt – vor Kauf/Aufbau mit Typenschild bzw. Datenblatt vergleichen.'
export const INVERTER_LIABILITY_HINT = 'Werte vor der Montage mit Typenschild/Datenblatt vergleichen.'

export function inverterVerification(template) {
  if (template?.verification === 'datasheet') return 'datasheet'
  if (template?.verification === 'secondary') return 'secondary'
  return 'unknown'
}

/** Domain ohne „www.“ – für die Quellenzeile unter der Vorlage. */
export function inverterSourceDomain(url) {
  try {
    return new URL(String(url || '')).hostname.replace(/^www\./i, '')
  } catch {
    return ''
  }
}

/**
 * Aufbereitete Quellenzeile: „Quelle: <Titel oder Domain>
 * (Hersteller-Datenblatt | Händlerangabe) · abgerufen <Datum>“.
 */
export function inverterSourceInfo(template) {
  if (!template) return null
  const verification = inverterVerification(template)
  const url = String(template.source_url || '').trim()
  const domain = inverterSourceDomain(url)
  const title = String(template.source_title || '').trim() || domain
  const retrieved = String(template.retrieved || '').trim()
  const kind = verification === 'datasheet'
    ? 'Hersteller-Datenblatt'
    : verification === 'secondary'
      ? 'Händlerangabe'
      : 'Quelle unbekannt'
  const text = title
    ? `Quelle: ${title} (${kind})${retrieved ? ` · abgerufen ${retrieved}` : ''}`
    : ''
  return {
    url,
    domain,
    title,
    retrieved,
    verification,
    kind,
    text,
    secondary: verification === 'secondary',
  }
}

/** Gelber Hinweis, wenn die Werte nur aus einer Händler-/Drittquelle stammen. */
export function inverterSecondaryHint(template) {
  return inverterVerification(template) === 'secondary' ? INVERTER_SECONDARY_HINT : ''
}

function totalInputs(template) {
  return (template?.mppts || []).reduce(
    (sum, mppt) => sum + Math.max(1, Number(mppt?.input_count) || 1),
    0,
  )
}

export function inverterTemplateLabel(template) {
  if (!template) return ''
  const manufacturer = String(template.manufacturer || '').trim()
  const model = String(template.model || '').trim()
  const ac = Number(template.ac_power_kw)
  const kw = Number.isFinite(ac)
    ? `${Number.isInteger(ac) ? ac : ac.toFixed(1).replace('.', ',')} kW`
    : 'kW unbekannt'
  const mppts = (template.mppts || []).length
  const inputs = totalInputs(template)
  const mpptLabel = mppts === 0
    ? 'kein PV-Eingang'
    : inputs > mppts
      ? `${mppts} MPPT / ${inputs} Eingänge`
      : `${mppts} MPPT`
  return [manufacturer, model, kw, mpptLabel].filter(Boolean).join(' · ')
}

function formatPower(value) {
  const number = Number(value)
  if (!Number.isFinite(number)) return ''
  return Number.isInteger(number)
    ? String(number)
    : number.toFixed(1).replace('.', ',')
}

export function inverterTemplateSearchText(template) {
  const ac = Number(template?.ac_power_kw)
  const mppts = (template?.mppts || []).length
  const inputs = totalInputs(template)
  return [
    template?.manufacturer,
    template?.model,
    Number.isFinite(ac) ? `${formatPower(ac)} kw` : '',
    Number.isFinite(ac) ? `${formatPower(ac)}kw` : '',
    Number.isFinite(ac) ? `${formatPower(ac)}k` : '',
    `${mppts} mppt`,
    `${inputs} eingänge`,
    inverterBatteryBadge(template),
    inverterBatteryVoltageLabel(template),
    inverterHasBattery(template) ? 'akku speicher hybrid' : 'ohne akku string',
    template?.source_note,
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase()
}

/** Erkennt „20 kW“, „20kW“, „20k“, „20,5 kW“ als Leistungsfilter. */
export function parsePowerQuery(query) {
  const text = String(query || '').trim().toLowerCase().replace(',', '.')
  const match = text.match(/(?:^|\s)(\d+(?:\.\d+)?)\s*k(?:w)?(?:\s|$)/)
  if (!match) return null
  const value = Number(match[1])
  return Number.isFinite(value) && value > 0 ? value : null
}

function inRange(template, rangeValue) {
  if (!rangeValue || rangeValue === 'all') return true
  const range = INVERTER_POWER_RANGES.find((item) => item.value === rangeValue)
  if (!range) return true
  const ac = Number(template?.ac_power_kw)
  if (!Number.isFinite(ac)) return false
  if (range.value === '6-12') return ac > 6 && ac <= 12
  if (range.value === '12-20') return ac > 12 && ac <= 20
  if (range.value === 'over20') return ac > 20
  return ac <= range.max
}

export function sortInverterTemplates(templates) {
  return [...(templates || [])].sort((a, b) => {
    const genericA = isGenericInverterTemplate(a) ? 0 : 1
    const genericB = isGenericInverterTemplate(b) ? 0 : 1
    if (genericA !== genericB) return genericA - genericB
    const manufacturer = String(a?.manufacturer || '').localeCompare(
      String(b?.manufacturer || ''), 'de',
    )
    if (manufacturer !== 0) return manufacturer
    const power = (Number(a?.ac_power_kw) || 0) - (Number(b?.ac_power_kw) || 0)
    if (power !== 0) return power
    return String(a?.model || '').localeCompare(String(b?.model || ''), 'de')
  })
}

/**
 * Filtert und sortiert Vorlagen.  ``query`` sucht in Hersteller/Modell und
 * erkennt Leistungsangaben wie „20 kW“ oder „20k“; ``range`` ist einer der
 * Chip-Werte aus ``INVERTER_POWER_RANGES``.
 */
export function filterInverterTemplates(templates, { query = '', range = 'all' } = {}) {
  const text = String(query || '').trim().toLowerCase()
  const powerFilter = parsePowerQuery(text)
  const list = (templates || []).filter((template) => {
    if (!inRange(template, range)) return false
    if (!text) return true
    if (powerFilter !== null) {
      const ac = Number(template?.ac_power_kw)
      if (Number.isFinite(ac) && Math.abs(ac - powerFilter) <= 0.55) return true
    }
    return inverterTemplateSearchText(template).includes(text)
  })
  return sortInverterTemplates(list)
}

export function inverterAlternatives(templates, kwp, minMppts = 1, limit = 3) {
  const list = (templates || []).filter((template) => (
    (template.mppts || []).length > minMppts
    && Number(template.ac_power_kw || 0) >= Number(kwp || 0) * 0.6
    && Number(template.ac_power_kw || 0) <= Math.max(Number(kwp || 0) * 2.5, 10)
  ))
  return list
    .sort((a, b) => (
      (isGenericInverterTemplate(a) ? 1 : 0) - (isGenericInverterTemplate(b) ? 1 : 0)
      || Math.abs(Number(a.ac_power_kw) - Number(kwp))
        - Math.abs(Number(b.ac_power_kw) - Number(kwp))
      || Number(b.mppts?.length || 0) - Number(a.mppts?.length || 0)
    ))
    .slice(0, limit)
    .map((template) => ({
      id: template.id,
      label: inverterTemplateLabel(template),
      ac_power_kw: Number(template.ac_power_kw || 0),
      mppts: (template.mppts || []).length,
    }))
}

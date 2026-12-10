/**
 * Schnellcheck: Formular-Zustand, Anfrage an /api/quickcheck und Texte.
 *
 * Die Rechnung selbst läuft im Backend (echtes Typjahr am Standort,
 * stündliche Simulation). Hier liegt nur, was die Oberfläche braucht – als
 * reine Funktionen, damit es ohne Browser testbar ist.
 */

export const QUICK_ORIENTATIONS = [
  // Reihenfolge = Darstellung im Kompass (Grad: 0 = Nord, im Uhrzeigersinn).
  { key: 'E', label: 'Ost', short: 'O', deg: 90 },
  { key: 'SE', label: 'Südost', short: 'SO', deg: 135 },
  { key: 'S', label: 'Süd', short: 'S', deg: 180 },
  { key: 'SW', label: 'Südwest', short: 'SW', deg: 225 },
  { key: 'W', label: 'West', short: 'W', deg: 270 },
  { key: 'EW', label: 'Ost-West', short: 'O/W', deg: null },
]

export const QUICK_TILTS = [
  { value: 10, label: 'flach', hint: 'bis 15°' },
  { value: 30, label: 'normal', hint: '25–35°' },
  { value: 45, label: 'steil', hint: 'ab 40°' },
]

export const QUICK_PRESENCE = [
  { key: 'away', label: 'meist außer Haus', hint: 'Arbeit, Schule – tagsüber kaum Verbrauch' },
  { key: 'mixed', label: 'teils, teils', hint: 'ein paar Tage pro Woche jemand da' },
  { key: 'home', label: 'meist zu Hause', hint: 'Homeoffice, Pension, Kinder' },
]

export const QUICK_EV_PRESETS = [0, 10000, 15000, 20000]
export const QUICK_BATTERY_SIZES = [0, 5, 10, 16, 32]

export const QUICK_HEAT_STANDARDS = [
  { key: 'new', label: 'Neubau', hint: '≈ 40 kWh/m² Heizwärme' },
  { key: 'renovated', label: 'saniert', hint: '≈ 80 kWh/m²' },
  { key: 'old', label: 'unsaniert', hint: '≈ 150 kWh/m²' },
]

export const MONTH_SHORT = ['J', 'F', 'M', 'A', 'M', 'J', 'J', 'A', 'S', 'O', 'N', 'D']

/** Startwerte des Formulars. ``null`` heißt: Backend-Vorschlag bzw. Landeswert. */
export function defaultQuickForm(country = 'AT') {
  return {
    country: country === 'DE' ? 'DE' : 'AT',
    persons: 3,
    knowsConsumption: false,
    annualKwh: 3500,
    presence: 'mixed',
    evKm: 0,
    heatPump: false,
    heatArea: 140,
    heatStandard: 'renovated',
    orientation: 'S',
    tilt: 30,
    kwp: null,
    batteryKwh: null,
    retailCt: null,
    feedInCt: null,
  }
}

function clamp(value, min, max) {
  const number = Number(value)
  if (!Number.isFinite(number)) return min
  return Math.min(max, Math.max(min, number))
}

/** Formular → JSON für ``POST /api/quickcheck``. */
export function quickRequest(form) {
  const request = {
    country: form.country === 'DE' ? 'DE' : 'AT',
    persons: Math.round(clamp(form.persons, 1, 8)),
    presence: ['home', 'mixed', 'away'].includes(form.presence) ? form.presence : 'mixed',
    ev_km: Math.round(clamp(form.evKm, 0, 60000)),
    heat_pump_area_m2: form.heatPump ? Math.round(clamp(form.heatArea, 20, 500)) : 0,
    heat_standard: ['new', 'renovated', 'old'].includes(form.heatStandard) ? form.heatStandard : 'renovated',
    orientation: QUICK_ORIENTATIONS.some((item) => item.key === form.orientation) ? form.orientation : 'S',
    tilt: clamp(form.tilt, 0, 60),
  }
  if (form.knowsConsumption) request.annual_kwh = Math.round(clamp(form.annualKwh, 500, 30000))
  if (form.kwp !== null && form.kwp !== undefined && form.kwp !== '') {
    request.kwp = Math.round(clamp(form.kwp, 1, 20) * 2) / 2
  }
  if (form.batteryKwh !== null && form.batteryKwh !== undefined && form.batteryKwh !== '') {
    request.battery_kwh = clamp(form.batteryKwh, 0, 32)
  }
  if (form.retailCt !== null && form.retailCt !== undefined && form.retailCt !== '') {
    request.retail_ct_kwh = clamp(form.retailCt, 5, 80)
  }
  if (form.feedInCt !== null && form.feedInCt !== undefined && form.feedInCt !== '') {
    request.feed_in_ct_kwh = clamp(form.feedInCt, 0, 40)
  }
  return request
}

/**
 * Kurzurteil in einem Satz plus Ton (good / ok / weak) für die Farbe.
 * Bewertet wird die reine PV-Sicht (ohne Sprit-/Heizkostenersparnis).
 */
export function quickVerdict(result) {
  const payback = Number(result?.payback_years)
  const gain = Number(result?.gain_20y_eur)
  if (!Number.isFinite(payback) || payback <= 0 || !(gain > 0)) {
    return {
      tone: 'weak',
      title: 'Rechnet sich so in 20 Jahren nicht',
      text: 'Mit diesen Werten holt die Anlage ihre Kosten in 20 Jahren nicht herein. '
        + 'Probier eine andere Größe, einen kleineren Akku oder deinen echten Strompreis.',
    }
  }
  const years = payback.toLocaleString('de-DE', { maximumFractionDigits: 1 })
  if (payback <= 11) {
    return {
      tone: 'good',
      title: `Lohnt sich: nach rund ${years} Jahren bezahlt`,
      text: 'Danach arbeitet die Anlage für dich – Module halten erfahrungsgemäß 25 Jahre und länger.',
    }
  }
  if (payback <= 16) {
    return {
      tone: 'ok',
      title: `Lohnt sich knapp: nach rund ${years} Jahren bezahlt`,
      text: 'Rechnet sich, aber nicht schnell. Oft hilft eine andere Akkugröße – siehe Vergleich unten.',
    }
  }
  return {
    tone: 'weak',
    title: `Erst nach rund ${years} Jahren bezahlt`,
    text: 'Das ist lang. Meist liegt es am Akku oder an wenig Eigenverbrauch – vergleiche die Varianten unten.',
  }
}

/** Was der Schnellcheck beim Wechsel in den Planer in „Bedarf & Ziel“ einträgt. */
export function quickEnergyPatch(form) {
  const patch = {
    country: form.country === 'DE' ? 'DE' : 'AT',
    household: {
      persons: Math.round(clamp(form.persons, 1, 8)),
      presence_daytime: form.presence,
      annual_kwh: form.knowsConsumption ? Math.round(clamp(form.annualKwh, 500, 30000)) : null,
      source: form.knowsConsumption ? 'bill' : 'estimate',
    },
  }
  if (Number(form.evKm) > 0) {
    patch.ev = { planned: true, km_per_year: Math.round(clamp(form.evKm, 0, 60000)) }
  }
  if (form.heatPump) {
    const hwb = { new: 40, renovated: 80, old: 150 }[form.heatStandard] || 80
    patch.heat_pump = {
      planned: true,
      heated_area_m2: Math.round(clamp(form.heatArea, 20, 500)),
      hwb_kwh_m2a: hwb,
    }
  }
  if (form.retailCt !== null && form.retailCt !== undefined && form.retailCt !== '') {
    patch.tariff = { ...(patch.tariff || {}), retail_ct_kwh: clamp(form.retailCt, 5, 80) }
  }
  if (form.feedInCt !== null && form.feedInCt !== undefined && form.feedInCt !== '') {
    patch.tariff = { ...(patch.tariff || {}), feed_in_ct_kwh: clamp(form.feedInCt, 0, 40) }
  }
  return patch
}

/**
 * Kumulierte Bilanz (Jahr 0 = −Investition) als SVG-Pfad.
 * Liefert Punkte, Nulllinie und das Jahr, in dem die Linie die Null kreuzt.
 */
export function cumulativePath(capexNet, cumulative, width = 300, height = 90, pad = 6) {
  const values = [-Math.abs(Number(capexNet) || 0), ...(cumulative || []).map(Number)]
  if (values.length < 2) return null
  const min = Math.min(0, ...values)
  const max = Math.max(0, ...values)
  const span = Math.max(1, max - min)
  const x = (index) => pad + (index / (values.length - 1)) * (width - pad * 2)
  const y = (value) => pad + (1 - (value - min) / span) * (height - pad * 2)
  const points = values.map((value, index) => `${x(index).toFixed(1)},${y(value).toFixed(1)}`)
  let breakEven = null
  for (let index = 1; index < values.length; index += 1) {
    if (values[index - 1] < 0 && values[index] >= 0) {
      const share = -values[index - 1] / (values[index] - values[index - 1])
      breakEven = { year: index - 1 + share, x: x(index - 1 + share), y: y(0) }
      break
    }
  }
  return { points: points.join(' '), zeroY: y(0), breakEven, width, height }
}

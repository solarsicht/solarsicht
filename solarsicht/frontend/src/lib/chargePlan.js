/**
 * Frontend-Helfer für den täglichen Ladeplan (dynamischer Tarif, Teil 2).
 *
 * Die Berechnung liegt vollständig im Backend. Hier stehen nur
 * Normalisierung, Anzeigetexte und kleine Formatierungen, damit Dialog und
 * neue Ansicht dieselben Begriffe verwenden.
 */

export const CHARGE_ACTION_LABELS = {
  netz_laden: 'Netz laden',
  halten: 'Halten (Entladesperre)',
  entladen: 'Entladen',
  normal: 'Normal',
}

export const CHARGE_ACTION_HINTS = {
  netz_laden: 'Der Akku soll jetzt günstigen Netzstrom aufnehmen.',
  halten: 'Der Akku soll seine Ladung für teurere Stunden behalten.',
  entladen: 'Der Akku soll jetzt den Verbrauch decken, weil der Strom teuer ist.',
  normal: 'Kein besonderer Eingriff nötig.',
}

export const EV_MODE_LABELS = {
  pv_first_cheap: 'PV zuerst, Rest günstig',
}

export function defaultChargePlan() {
  return {
    enabled: false,
    battery_soc_entity: null,
    household_power_entity: null,
    ev_enabled: false,
    ev_energy_kwh: 30,
    ev_arrival: '18:00',
    ev_departure: '07:00',
    ev_soc_entity: null,
    ev_battery_kwh: 60,
    ev_target_soc: 80,
    ev_mode: 'pv_first_cheap',
  }
}

function number(value, fallback) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function optionalNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function clock(value, fallback) {
  const text = String(value || '').trim()
  return /^([01]\d|2[0-3]):[0-5]\d$/.test(text) ? text : fallback
}

export function normalizeChargePlan(raw) {
  const base = defaultChargePlan()
  const source = raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {}
  return {
    ...base,
    ...source,
    enabled: Boolean(source.enabled),
    battery_soc_entity: String(source.battery_soc_entity || '').trim() || null,
    household_power_entity: String(source.household_power_entity || '').trim() || null,
    ev_enabled: Boolean(source.ev_enabled),
    ev_energy_kwh: Math.max(0, Math.min(200, number(source.ev_energy_kwh, 30))),
    ev_arrival: clock(source.ev_arrival, '18:00'),
    ev_departure: clock(source.ev_departure, '07:00'),
    ev_soc_entity: String(source.ev_soc_entity || '').trim() || null,
    ev_battery_kwh: Math.max(0, Math.min(200, number(source.ev_battery_kwh, 60))),
    ev_target_soc: Math.max(0, Math.min(100, number(source.ev_target_soc, 80))),
    ev_mode: source.ev_mode === 'pv_first_cheap' ? source.ev_mode : 'pv_first_cheap',
  }
}

export function chargeActionLabel(action) {
  return CHARGE_ACTION_LABELS[String(action || '')] || CHARGE_ACTION_LABELS.normal
}

export function chargeActionHint(action) {
  return CHARGE_ACTION_HINTS[String(action || '')] || CHARGE_ACTION_HINTS.normal
}

export function formatHour(iso, timezone = 'Europe/Vienna') {
  if (!iso) return '–'
  try {
    return new Intl.DateTimeFormat('de-DE', {
      hour: '2-digit',
      minute: '2-digit',
      timeZone: timezone,
    }).format(new Date(iso))
  } catch {
    return String(iso).slice(11, 16)
  }
}

export function formatDayHour(iso, timezone = 'Europe/Vienna') {
  if (!iso) return '–'
  try {
    return new Intl.DateTimeFormat('de-DE', {
      weekday: 'short',
      hour: '2-digit',
      minute: '2-digit',
      timeZone: timezone,
    }).format(new Date(iso))
  } catch {
    return String(iso).slice(5, 16).replace('T', ' ')
  }
}

export function formatEuro(value, digits = 2) {
  const parsed = optionalNumber(value)
  if (parsed === null) return '–'
  return new Intl.NumberFormat('de-DE', {
    style: 'currency',
    currency: 'EUR',
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(parsed)
}

export function formatCt(value) {
  const parsed = optionalNumber(value)
  if (parsed === null) return '–'
  return `${new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 }).format(parsed)} ct`
}

export function formatKwh(value, digits = 1) {
  const parsed = optionalNumber(value)
  if (parsed === null) return '–'
  return `${new Intl.NumberFormat('de-DE', {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  }).format(parsed)} kWh`
}

export function planHourRows(plan) {
  const rows = Array.isArray(plan?.hours) ? plan.hours : []
  return rows
}

export function actionTone(action) {
  if (action === 'netz_laden') {
    return {
      badge: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300',
      bar: '#16a34a',
    }
  }
  if (action === 'entladen') {
    return {
      badge: 'bg-red-50 text-red-700 dark:bg-red-900/30 dark:text-red-300',
      bar: '#dc2626',
    }
  }
  if (action === 'halten') {
    return {
      badge: 'bg-amber-50 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300',
      bar: '#f59e0b',
    }
  }
  return {
    badge: 'bg-raised text-muted',
    bar: '#94a3b8',
  }
}

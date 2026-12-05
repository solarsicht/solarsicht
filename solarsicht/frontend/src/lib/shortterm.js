function numericOrNull(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

const HORIZON_KEYS = ['30', '60']

// Normalisiert den Kurzfrist-Payload aus GET /api/shortterm bzw. aus
// forecast.shortterm.  Alte Backends ohne den Block liefern null; die
// Oberfläche zeigt dann einfach keine Kachel.
export function normalizeShortterm(raw) {
  if (!raw || typeof raw !== 'object' || Object.keys(raw).length === 0) return null
  const sourceHorizons = raw.horizons && typeof raw.horizons === 'object'
    ? raw.horizons
    : {}
  const horizons = {}
  for (const key of HORIZON_KEYS) {
    const item = sourceHorizons[key] && typeof sourceHorizons[key] === 'object'
      ? sourceHorizons[key]
      : {}
    horizons[key] = {
      minuten: Number(item.minuten || key),
      leistung_w: Number(item.leistung_w || 0),
      energie_kwh: Number(item.energie_kwh || 0),
      leistung_pessimistisch_w: Number(item.leistung_pessimistisch_w || 0),
      energie_pessimistisch_kwh: Number(item.energie_pessimistisch_kwh || 0),
      moegliche_leistung_w: numericOrNull(item.moegliche_leistung_w),
      moegliche_energie_kwh: numericOrNull(item.moegliche_energie_kwh),
    }
  }
  const inverters = Array.isArray(raw.inverters)
    ? raw.inverters.filter(Boolean).map((inverter) => ({
        inverter_id: inverter.inverter_id || null,
        name: inverter.name || inverter.inverter_id || 'Wechselrichter',
        grund: inverter.grund || '',
        k: numericOrNull(inverter.k),
        ist_leistung_w: numericOrNull(inverter.ist_leistung_w),
        prognose_leistung_jetzt_w: numericOrNull(inverter.prognose_leistung_jetzt_w),
        possibly_curtailed: Boolean(inverter.possibly_curtailed),
        horizons: Object.fromEntries(HORIZON_KEYS.map((key) => {
          const item = inverter.horizons?.[key] || {}
          return [key, {
            leistung_w: Number(item.leistung_w || 0),
            energie_kwh: Number(item.energie_kwh || 0),
            leistung_pessimistisch_w: Number(item.leistung_pessimistisch_w || 0),
            moegliche_leistung_w: numericOrNull(item.moegliche_leistung_w),
          }]
        })),
      }))
    : []
  return {
    status: raw.status || 'unbekannt',
    grund: raw.grund || '',
    hinweis: raw.hinweis || null,
    k: numericOrNull(raw.k),
    k_pv: numericOrNull(raw.k_pv),
    k_station: numericOrNull(raw.k_station),
    possibly_curtailed: Boolean(raw.possibly_curtailed),
    ist_leistung_w: numericOrNull(raw.ist_leistung_w),
    prognose_leistung_jetzt_w: numericOrNull(raw.prognose_leistung_jetzt_w),
    station: raw.station && typeof raw.station === 'object' ? raw.station : null,
    berechnet_um: raw.berechnet_um || null,
    horizons,
    inverters,
  }
}

import { dateFromTimestamp } from './utils.js'

function nullableNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

// Keeps null (not 0) for "not calculable" and carries the fair-comparison
// metadata from /api/compare through to the UI.
export function normalizeCompare(raw) {
  const source = raw?.compare || raw || {}
  const dailyRaw = source.daily || source.days || source.items || []
  const daily = (Array.isArray(dailyRaw) ? dailyRaw : []).map((day) => {
    const inverters = Array.isArray(day.inverters)
      ? day.inverters.map((inv) => ({
          inverter_id: inv.inverter_id || inv.id,
          name: inv.name || inv.inverter_name || inv.inverter_id || inv.id,
          forecast_kwh: nullableNumber(inv.forecast_kwh ?? inv.pv_energy_kwh) ?? 0,
          actual_kwh: nullableNumber(inv.actual_kwh),
          deviation_pct: nullableNumber(inv.deviation_pct),
        }))
      : []
    return {
      date: day.date || dateFromTimestamp(day.timestamp),
      forecast_kwh: Number(day.forecast_kwh ?? day.pv_energy_kwh_forecast ?? day.pv_energy_kwh ?? 0),
      forecast_total_kwh: nullableNumber(day.forecast_total_kwh),
      actual_kwh: nullableNumber(day.actual_kwh),
      comparison_kwh: nullableNumber(day.comparison_kwh ?? day.external_kwh),
      source: day.source || source.source || 'Referenzquelle',
      deviation_pct: nullableNumber(day.deviation_pct),
      comparison_deviation_pct: nullableNumber(day.comparison_deviation_pct),
      comparison_note: day.comparison_note || null,
      comparison_reference_missing: Boolean(day.comparison_reference_missing),
      inverters_compared: Array.isArray(day.inverters_compared) ? day.inverters_compared : [],
      inverters_missing: Array.isArray(day.inverters_missing) ? day.inverters_missing : [],
      inverters,
      snow_day: Boolean(day.snow_day ?? day.snow_days),
      snow_mppts: Array.isArray(day.snow_mppts) ? day.snow_mppts : [],
      snow_manual: Boolean(day.snow_manual),
      weather_ratio: nullableNumber(day.weather_ratio),
      weather_class: day.weather_class || null,
      weather_label: day.weather_label || null,
      weather_note: day.weather_note || null,
      plant_under_expected: Boolean(day.plant_under_expected),
      forecast_irradiance_kwh_m2: nullableNumber(day.forecast_irradiance_kwh_m2),
      measured_irradiance_kwh_m2: nullableNumber(day.measured_irradiance_kwh_m2),
    }
  }).filter((d) => Boolean(d.date)).sort((a, b) => String(a.date).localeCompare(String(b.date)))
  const snowDays = Array.isArray(source.snow_days)
    ? source.snow_days
    : daily.filter((day) => day.snow_day).map((day) => day.date)
  return {
    site_id: source.site_id || null,
    timezone: source.timezone || 'Europe/Vienna',
    source: source.source || 'Referenzquelle',
    daily,
    snow_days: snowDays,
    summary: source.summary && typeof source.summary === 'object'
      ? {
          ...source.summary,
          deviation_pct: nullableNumber(source.summary.deviation_pct),
          mean_deviation_pct: nullableNumber(source.summary.mean_deviation_pct),
          mean_abs_deviation_pct: nullableNumber(source.summary.mean_abs_deviation_pct),
          comparison_deviation_pct: nullableNumber(source.summary.comparison_deviation_pct),
        }
      : null,
  }
}

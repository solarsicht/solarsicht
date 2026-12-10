/**
 * Planungsdaten für den Assistenten (Bedarf & Ziel).
 *
 * Die verbindlichen Standardwerte und Quellen liegen im Backend in
 * ``backend/solarsicht/planning_defaults.py``. Die Werte hier sind nur ein
 * Offline-/Demo-Fallback, damit der Planer auch ohne API bedienbar bleibt.
 */

export const GOAL_LABELS = {
  economics: 'Wirtschaftlich',
  self_consumption: 'Eigenverbrauch',
  autarky: 'Unabhängig',
  backup: 'Notstrom / Ersatzstrom',
}

export const GOAL_ORDER = ['economics', 'self_consumption', 'autarky', 'backup']

export const BUILDING_AGE_CLASSES = [
  { id: 'before_1945', label: 'vor 1945', hwb_kwh_m2a: 275 },
  { id: '1945_1960', label: '1945–1960', hwb_kwh_m2a: 230 },
  { id: '1961_1980', label: '1961–1980', hwb_kwh_m2a: 195 },
  { id: '1981_1990', label: '1981–1990', hwb_kwh_m2a: 140 },
  { id: '1991_2000', label: '1991–2000', hwb_kwh_m2a: 100 },
  { id: '2001_2010', label: '2001–2010', hwb_kwh_m2a: 62 },
  { id: '2011_2020', label: '2011–2020', hwb_kwh_m2a: 37 },
  { id: 'passive', label: 'Passivhaus', hwb_kwh_m2a: 15 },
]

export const COUNTRY_DEFAULTS = {
  AT: {
    country: 'AT',
    label: 'Österreich',
    retail_ct_kwh: 28.0,
    feed_in_ct_kwh: 8.0,
    feed_in_type: 'market',
    price_escalation_pct: 2.0,
    feed_in_escalation_pct: 0.0,
    // Fertig installiert inkl. 20 % USt, Bezug 5 kWp (wie Backend)
    capex_pv_eur_kwp: 1300,
    capex_pv_size_exponent: 0.3,
    capex_battery_eur_kwh: 530,
    fixed_cost_eur: 0,
    diy_costs: { diy_modules_eur_kwp: 220, diy_inverter_eur_kwp: 150, diy_mounting_eur_kwp: 60, diy_battery_eur_kwh: 200, diy_cabling_eur: 200, diy_electrician_eur: 3000 },
    feed_in_limit_pct: 100,
    fuel_diesel_eur_l: 2.0,
    fuel_petrol_eur_l: 1.85,
    fuel_price_escalation_pct: 2.0,
    pellets_eur_t: 450,
    woodchips_eur_srm: 35,
    logwood_eur_rm: 110,
    oil_eur_l: 1.1,
    gas_eur_kwh: 0.11,
    district_eur_kwh: 0.13,
    hot_water_kwh_per_person_day: 2.0,
    hot_water_storage_liters: 300,
    hot_water_delta_t_k: 45,
    hot_water_loss_kwh_day: 1.5,
    boiler_efficiency_pellets: 0.55,
    boiler_efficiency_woodchips: 0.5,
    boiler_efficiency_logwood: 0.45,
    boiler_efficiency_oil: 0.65,
    boiler_efficiency_gas: 0.75,
    capex_heating_rod_eur: 400,
    capex_hw_heat_pump_eur: 2500,
    hw_heating_rod_kw: 3.0,
    hw_heat_pump_kw: 0.5,
    hw_heat_pump_cop: 3.0,
    dynamic_markup_ct_kwh: 1.5,
    dynamic_vat_pct: 20,
    dynamic_grid_fees_ct_kwh: 12,
    dynamic_base_fee_eur_month: 0,
    feed_in_deduction_ct_kwh: 1.0,
    battery_wear_ct_kwh: 3.0,
    dynamic_roundtrip_efficiency: 0.9,
    dynamic_horizon_hours: 36,
  },
  DE: {
    country: 'DE',
    label: 'Deutschland',
    retail_ct_kwh: 37.0,
    feed_in_ct_kwh: 7.7,
    feed_in_type: 'eeg',
    price_escalation_pct: 2.0,
    feed_in_escalation_pct: 0.0,
    capex_pv_eur_kwp: 1200,
    capex_pv_size_exponent: 0.15,
    capex_battery_eur_kwh: 500,
    fixed_cost_eur: 1500,
    // Eigenleistung ohne USt (0 % für PV inkl. Speicher, § 12 Abs. 3 UStG)
    diy_costs: { diy_modules_eur_kwp: 185, diy_inverter_eur_kwp: 125, diy_mounting_eur_kwp: 50, diy_battery_eur_kwh: 165, diy_cabling_eur: 170, diy_electrician_eur: 2500 },
    feed_in_limit_pct: 60,
    fuel_diesel_eur_l: 1.95,
    fuel_petrol_eur_l: 1.9,
    fuel_price_escalation_pct: 2.0,
    pellets_eur_t: 420,
    woodchips_eur_srm: 33,
    logwood_eur_rm: 105,
    oil_eur_l: 1.05,
    gas_eur_kwh: 0.115,
    district_eur_kwh: 0.14,
    hot_water_kwh_per_person_day: 2.0,
    hot_water_storage_liters: 300,
    hot_water_delta_t_k: 45,
    hot_water_loss_kwh_day: 1.5,
    boiler_efficiency_pellets: 0.55,
    boiler_efficiency_woodchips: 0.5,
    boiler_efficiency_logwood: 0.45,
    boiler_efficiency_oil: 0.65,
    boiler_efficiency_gas: 0.75,
    capex_heating_rod_eur: 400,
    capex_hw_heat_pump_eur: 2500,
    hw_heating_rod_kw: 3.0,
    hw_heat_pump_kw: 0.5,
    hw_heat_pump_cop: 3.0,
    dynamic_markup_ct_kwh: 1.5,
    dynamic_vat_pct: 19,
    dynamic_grid_fees_ct_kwh: 15,
    dynamic_base_fee_eur_month: 0,
    feed_in_deduction_ct_kwh: 1.0,
    battery_wear_ct_kwh: 3.0,
    dynamic_roundtrip_efficiency: 0.9,
    dynamic_horizon_hours: 36,
  },
}

export const FUEL_LABELS = {
  none: 'Kein Kraftstoff (schon elektrisch)',
  diesel: 'Diesel',
  petrol: 'Benzin',
}

export const HOT_WATER_SOURCE_LABELS = {
  none: 'Keine Angabe / nicht relevant',
  pellets: 'Pellets',
  woodchips: 'Hackschnitzel',
  logwood: 'Scheitholz',
  oil: 'Öl',
  gas: 'Gas',
  district: 'Fernwärme',
  electric: 'Strom (Boiler / Durchlauferhitzer)',
  heat_pump: 'Wärmepumpe (schon in der WP-Last enthalten)',
}

export const HOT_WATER_DEVICE_LABELS = {
  none: 'Nichts geplant',
  heating_rod: 'Heizstab',
  heat_pump: 'Warmwasser-Wärmepumpe',
}

// Voreinstellungen für weitere Verbraucher.  Die Jahreswerte sind Annahmen
// und im Formular als „Annahme – bitte anpassen“ gekennzeichnet.
export const OTHER_LOAD_PRESETS = [
  { kind: 'pool', label: 'Poolpumpe', annual_kwh: 800 },
  { kind: 'pool_heat_pump', label: 'Pool-Wärmepumpe', annual_kwh: 2000 },
  { kind: 'hot_water_heat_pump', label: 'Warmwasser-Wärmepumpe', annual_kwh: 800 },
  { kind: 'ac', label: 'Klimaanlage', annual_kwh: 500 },
  { kind: 'sauna', label: 'Sauna', annual_kwh: 600 },
  { kind: 'solarium', label: 'Solarium', annual_kwh: 400 },
  { kind: 'server', label: 'Server/NAS', annual_kwh: 300 },
  { kind: 'other', label: 'Sonstiges', annual_kwh: 500 },
]

export const OTHER_LOAD_LABELS = {
  ...Object.fromEntries(OTHER_LOAD_PRESETS.map((item) => [item.kind, item.label])),
  heizstab: 'Heizstab',
}

export const OTHER_LOAD_KINDS = Object.keys(OTHER_LOAD_LABELS)

// Standard-Kollektorfläche und Annahme für den Solarthermie-Ertrag im
// Sommer (nur für die Formular-Vorschau; die verbindliche Rechnung nutzt die
// stündliche Einstrahlung im Backend).
export const SOLAR_THERMAL_AREA_DEFAULT = 6
export const SOLAR_THERMAL_SUMMER_KWH_PER_M2 = 250

// Bestandsanlage: Annahmen für die Vorplanung (Backend:
// planning_defaults.py).  Die Werte sind im Formular änderbar.
export const EXISTING_PV_DEGRADATION_PCT_DEFAULT = 0.5
export const EXISTING_PV_MODULE_KWP_PER_M2 = 0.21
export const EXISTING_PV_OLD_KWP_PER_M2 = 0.12
export const EXISTING_PV_CONVERSION_COST_EUR = 300
export const EXISTING_PV_INVERTER_COST_EUR_KWP = 250

export const EXISTING_PV_OPERATION_LABELS = {
  surplus: 'Überschusseinspeisung (Eigenverbrauch)',
  full_feed: 'Volleinspeisung',
}

export const EXISTING_PV_REVENUE_UNITS = {
  ct_kwh: { label: 'ct/kWh', suffix: 'ct/kWh', step: 0.1, max: 100 },
  eur_year: { label: '€ pro Jahr', suffix: '€/Jahr', step: 10, max: 100000 },
}

// Preis je Einheit: Feldname, Beschriftung und Eingabegrenzen.  Die Einheit
// gehört direkt zur gewählten Quelle (t, srm, rm, l, kWh, ct/kWh).
export const HOT_WATER_PRICE_FIELDS = {
  pellets: { field: 'pellets_price_eur_t', label: 'Pelletspreis (€/t)', min: 50, max: 2000, step: 5 },
  woodchips: { field: 'woodchips_price_eur_srm', label: 'Hackschnitzelpreis (€/srm)', min: 5, max: 500, step: 1 },
  logwood: { field: 'logwood_price_eur_rm', label: 'Scheitholzpreis (€/rm)', min: 10, max: 1000, step: 5 },
  oil: { field: 'oil_price_eur_l', label: 'Heizölpreis (€/l)', min: 0.2, max: 5, step: 0.01 },
  gas: { field: 'gas_price_eur_kwh', label: 'Gaspreis (€/kWh)', min: 0.01, max: 1, step: 0.005 },
  district: { field: 'district_price_eur_kwh', label: 'Fernwärmepreis (€/kWh)', min: 0.01, max: 1, step: 0.005 },
  electric: {
    field: 'electricity_price_ct_kwh',
    label: 'Strompreis (ct/kWh, leer = Tarif)',
    min: 0,
    max: 100,
    step: 0.1,
  },
}

// Heizwert-Standardwerte und Einheiten je Quelle.  Der Nutzer kann sie über
// ``heating_value_override`` selbst überschreiben.
export const HOT_WATER_HEATING_VALUES = {
  pellets: { value: 4.8, unit: 'kWh/kg' },
  woodchips: { value: 750, unit: 'kWh/srm' },
  logwood: { value: 1800, unit: 'kWh/rm' },
  oil: { value: 10, unit: 'kWh/l' },
}

// Jahresnutzungsgrad des Kessels (Jahresmittel, nicht Sommer-Teillast).
// Annahme – im Formular unter „Fachwerte“ überschreibbar.
export const HOT_WATER_ANNUAL_EFFICIENCY = {
  pellets: 0.85,
  woodchips: 0.80,
  logwood: 0.70,
  oil: 0.85,
  gas: 0.90,
  district: 1.0,
  electric: 1.0,
}

// Einheit der eingetragenen Jahres-/Sommer-Brennstoffmenge.  ``factor``
// rechnet in die Einheit des Heizwerts um (Pellets: t → kg).
export const HOT_WATER_FUEL_UNITS = {
  pellets: { unit: 't', label: 't Pellets', factor: 1000, heatingUnit: 'kWh/kg' },
  woodchips: { unit: 'srm', label: 'srm Hackschnitzel', factor: 1, heatingUnit: 'kWh/srm' },
  logwood: { unit: 'rm', label: 'rm Scheitholz', factor: 1, heatingUnit: 'kWh/rm' },
  oil: { unit: 'l', label: 'l Heizöl', factor: 1, heatingUnit: 'kWh/l' },
  gas: { unit: 'kWh', label: 'kWh Gas', factor: 1, heatingUnit: 'kWh/kWh' },
  district: { unit: 'kWh', label: 'kWh Fernwärme', factor: 1, heatingUnit: 'kWh/kWh' },
  electric: { unit: 'kWh', label: 'kWh Strom', factor: 1, heatingUnit: 'kWh/kWh' },
}

// Mai–September: 153 Tage.  Mai und September zählen nur zur Hälfte als
// reiner Warmwasser-Zeitraum (in den Randmonaten heizt der Kessel noch mit).
export const SUMMER_PERIOD_DAYS = 153
export const SUMMER_HOT_WATER_DAYS = 122.5

// Heizperiode (06.12.26): halbe Monate 'MM-01' | 'MM-15' | 'MM-31' (= Monatsende).
const MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
export const HEATING_SEASON_FALLBACK = ['10-01', '04-30']
export const HEATING_SEASON_LIMIT_C = 14

function seasonDoy(value) {
  const [m, d] = String(value).split('-').map(Number)
  const month = Math.max(1, Math.min(12, m || 1))
  const last = MONTH_DAYS[month - 1]
  const day = d >= 28 ? last : Math.max(1, Math.min(last, d || 1))
  return MONTH_DAYS.slice(0, month - 1).reduce((a, b) => a + b, 0) + day
}

export function heatingSeasonMask(season) {
  const start = seasonDoy(season[0])
  const stop = seasonDoy(season[1])
  return Array.from({ length: 365 }, (_, i) => {
    const day = i + 1
    return start <= stop ? day >= start && day <= stop : day >= start || day <= stop
  })
}

function halfMonthLabel(doy, end) {
  let month = 1
  let rest = Math.max(1, Math.min(365, Math.round(doy)))
  while (rest > MONTH_DAYS[month - 1]) { rest -= MONTH_DAYS[month - 1]; month += 1 }
  const pad = (v) => String(v).padStart(2, '0')
  if (end) {
    if (rest < 8) return `${pad(month === 1 ? 12 : month - 1)}-31`
    return rest < 23 ? `${pad(month)}-15` : `${pad(month)}-31`
  }
  if (rest < 8) return `${pad(month)}-01`
  if (rest < 23) return `${pad(month)}-15`
  return `${pad(month === 12 ? 1 : month + 1)}-01`
}

/**
 * Vorschlag für die Heizperiode aus Breite und Seehöhe (Näherung für die
 * Vorschau; die Berechnung nutzt die echten Stundentemperaturen des Orts).
 * Jahresmittel ≈ 14,5 °C − 0,65 K/100 m − 0,6 K je Breitengrad über 45°,
 * Jahresgang ±10 K mit Minimum Mitte Jänner, Heizgrenze 14 °C.
 */
export function suggestHeatingSeason(latitude, elevation) {
  const lat = Number(latitude)
  const elev = Number(elevation) || 0
  if (!Number.isFinite(lat)) return [...HEATING_SEASON_FALLBACK]
  const mean = 14.5 - 0.0065 * elev - 0.6 * (lat - 45)
  const amplitude = 10
  const ratio = (mean - HEATING_SEASON_LIMIT_C) / amplitude
  if (ratio >= 1) return [...HEATING_SEASON_FALLBACK]
  if (ratio <= -1) return ['07-01', '06-31']
  const angle = Math.acos(Math.max(-1, Math.min(1, ratio)))
  const half = (angle / (2 * Math.PI)) * 365
  return [halfMonthLabel(15 + 365 - half, false), halfMonthLabel(15 + half, true)]
}

export function heatingSeasonText(season) {
  const names = ['Jänner', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']
  const part = (value, end) => {
    const [m, d] = String(value).split('-').map(Number)
    const prefix = d === 1 ? 'Anfang' : d === 15 ? 'Mitte' : 'Ende'
    return `${prefix} ${names[(m || 1) - 1]}`
  }
  return `${part(season[0])} bis ${part(season[1], true)}`
}

export const HEATING_VALUE_RANGES = {
  pellets: { min: 1.5, max: 8 },
  woodchips: { min: 300, max: 1500 },
  logwood: { min: 800, max: 3000 },
  oil: { min: 5, max: 15 },
}

const HOUSEHOLD_KWH = {
  AT: {
    apartment: { 1: 1500, 2: 2200, 3: 2800, 4: 3200, 5: 3600 },
    sfh: { 1: 1800, 2: 2800, 3: 3500, 4: 4000, 5: 4600 },
    mfh: { 1: 1200, 2: 1900, 3: 2400, 4: 2600, 5: 3000 },
  },
  DE: {
    apartment: { 1: 1200, 2: 1900, 3: 2400, 4: 2600, 5: 3000 },
    sfh: { 1: 1800, 2: 2800, 3: 3500, 4: 4000, 5: 4600 },
    mfh: { 1: 1200, 2: 1900, 3: 2400, 4: 2600, 5: 3000 },
  },
}
const DHW_ADD = { 1: 500, 2: 650, 3: 750, 4: 850, 5: 1000 }

export function countryDefaults(country = 'AT') {
  return { ...(COUNTRY_DEFAULTS[country] || COUNTRY_DEFAULTS.AT) }
}

export function estimateHouseholdKwh(persons = 4, buildingType = 'sfh', electricDhw = false, country = 'AT') {
  const table = HOUSEHOLD_KWH[country] || HOUSEHOLD_KWH.AT
  const building = table[buildingType] || table.sfh
  const count = Math.max(1, Math.min(12, Math.round(Number(persons) || 4)))
  const base = building[count] ?? (building[5] + (count - 5) * 500)
  return base + (electricDhw ? (DHW_ADD[count] || 850) : 0)
}

export function defaultEnergy(country = 'AT') {
  const defaults = countryDefaults(country)
  return {
    country,
    household: {
      persons: 4,
      building_type: 'sfh',
      electric_dhw: false,
      annual_kwh: null,
      source: 'estimate',
      profile: 'synthetic',
      presence_daytime: 'mixed',
    },
    ev: {
      present: false,
      planned: false,
      count: 1,
      km_per_year: 12000,
      consumption_kwh_per_100km: 18,
      charging_loss_pct: 10,
      home_share: 0.6,
      charger_kw: 11,
      strategy: 'mixed',
      home_days_per_week: 5,
      plugged_from: '17:00',
      plugged_to: '07:00',
      grid_fallback: true,
      cheapest_hours: false,
      fuel: 'diesel',
      fuel_consumption_l_per_100km: 6,
      fuel_price_eur_per_l: defaults.fuel_diesel_eur_l,
      maintenance_difference_eur_year: 0,
      extra_cost_eur: null,
    },
    heat_pump: {
      present: false,
      planned: false,
      source: 'air',
      heated_area_m2: 140,
      hwb_kwh_m2a: 80,
      building_age: '1991_2000',
      jaz: 3.4,
      dhw_included: true,
      dhw_share: 0.2,
      flow_temp_c: 45,
      heat_limit_temp_c: 15,
      heating_kw: null,
      heizstab_kw: 0,
      use_fuel_demand: false,
    },
    hot_water: {
      source: 'none',
      pellets_price_eur_t: defaults.pellets_eur_t,
      woodchips_price_eur_srm: defaults.woodchips_eur_srm,
      logwood_price_eur_rm: defaults.logwood_eur_rm,
      oil_price_eur_l: defaults.oil_eur_l,
      gas_price_eur_kwh: defaults.gas_eur_kwh,
      district_price_eur_kwh: defaults.district_eur_kwh,
      electricity_price_ct_kwh: null,
      heating_value_override: null,
      boiler_efficiency: null,
      annual_fuel_quantity: null,
      summer_fuel_quantity: null,
      summer_fuel_period: 'may_sep',
      heating_season_from: null,
      heating_season_to: null,
      heating_includes_hot_water: true,
      annual_efficiency: null,
      demand_kwh_per_person_day: defaults.hot_water_kwh_per_person_day,
      persons: null,
      storage_liters: defaults.hot_water_storage_liters,
      usable_delta_t_k: defaults.hot_water_delta_t_k,
      storage_loss_kwh_day: defaults.hot_water_loss_kwh_day,
      storage_kind: 'boiler',
      buffer_liters: 1000,
      buffer_min_temp_c: 55,
      buffer_max_temp_c: 85,
      buffer_return_temp_c: 35,
      buffer_loss_kwh_day: null,
      buffer_use_for_heating: true,
      device: 'none',
      heating_rod_kw: defaults.hw_heating_rod_kw,
      heat_pump_cop: defaults.hw_heat_pump_cop,
      heat_pump_kw: defaults.hw_heat_pump_kw,
      priority: 'battery_first',
      investment_eur: null,
      solar_thermal_enabled: false,
      solar_thermal_area_m2: SOLAR_THERMAL_AREA_DEFAULT,
      solar_thermal_tilt_deg: null,
      solar_thermal_azimuth_deg: null,
    },
    existing_pv: {
      present: false,
      kind: 'roof',
      kwp: 0,
      battery_kwh: 0,
      ac_limit_kw: null,
      install_year: null,
      azimuth: 180,
      tilt: 30,
      module_area_m2: null,
      operation: 'surplus',
      approved_feed_in_kw: null,
      feed_in_revenue_ct_kwh: null,
      feed_in_revenue_eur_year: null,
      feed_in_revenue_unit: 'ct_kwh',
      feed_in_until_year: null,
      inverter_year: null,
      degradation_pct: EXISTING_PV_DEGRADATION_PCT_DEFAULT,
    },
    other_loads: [],
    tariff: {
      country,
      type: 'fixed',
      retail_ct_kwh: defaults.retail_ct_kwh,
      feed_in_ct_kwh: defaults.feed_in_ct_kwh,
      feed_in_type: defaults.feed_in_type,
      price_escalation_pct: defaults.price_escalation_pct,
      feed_in_escalation_pct: defaults.feed_in_escalation_pct,
      fuel_price_escalation_pct: defaults.fuel_price_escalation_pct,
      vat_included: true,
      grid_fee_14a_eur_year: 0,
      dynamic_markup_ct_kwh: defaults.dynamic_markup_ct_kwh,
      dynamic_vat_pct: defaults.dynamic_vat_pct,
      dynamic_grid_fees_ct_kwh: defaults.dynamic_grid_fees_ct_kwh,
      dynamic_base_fee_eur_month: defaults.dynamic_base_fee_eur_month,
      feed_in_deduction_ct_kwh: defaults.feed_in_deduction_ct_kwh,
      feed_in_allow_negative: false,
    },
    price_strategy: {
      battery_wear_ct_kwh: defaults.battery_wear_ct_kwh,
      roundtrip_efficiency: defaults.dynamic_roundtrip_efficiency,
      horizon_hours: defaults.dynamic_horizon_hours,
      charge_power_kw: null,
    },
    feed_in_limit_kw: null,
    grid_connection: 'grid',
    goal: {
      primary: 'economics',
      budget_eur: null,
      max_battery_kwh: null,
      battery_system: 'auto',
      backup_whole_home: true,
      backup_hours: 12,
      backup_critical_kw: 0.5,
    },
    costs: defaultCosts(),
    assumptions: {},
  }
}

// Investitionskosten (06.12.26) – gleiche Logik wie backend apply_cost_settings.
export const DIY_COST_FIELDS = [
  'diy_modules_eur_kwp', 'diy_inverter_eur_kwp', 'diy_mounting_eur_kwp',
  'diy_battery_eur_kwh', 'diy_cabling_eur', 'diy_electrician_eur',
]
export function diyCostDefaults(country) {
  return { ...(countryDefaults(country || 'AT').diy_costs || COUNTRY_DEFAULTS.AT.diy_costs) }
}

export function defaultCosts() {
  return {
    mode: 'installer',
    installer_pv_eur_kwp: null,
    installer_battery_eur_kwh: null,
    installer_fixed_eur: null,
    ...Object.fromEntries(DIY_COST_FIELDS.map((field) => [field, null])),
  }
}

export function normalizeCosts(raw) {
  const source = pickObject(raw)
  const clamp = (value, _fallback, max) => {
    const n = optionalNumber(value)
    return n === null ? null : Math.max(0, Math.min(max, n))
  }
  const base = defaultCosts()
  return {
    mode: source.mode === 'diy' ? 'diy' : 'installer',
    installer_pv_eur_kwp: optionalNumber(source.installer_pv_eur_kwp),
    installer_battery_eur_kwh: optionalNumber(source.installer_battery_eur_kwh),
    installer_fixed_eur: optionalNumber(source.installer_fixed_eur),
    diy_modules_eur_kwp: clamp(source.diy_modules_eur_kwp, base.diy_modules_eur_kwp, 3000),
    diy_inverter_eur_kwp: clamp(source.diy_inverter_eur_kwp, base.diy_inverter_eur_kwp, 3000),
    diy_mounting_eur_kwp: clamp(source.diy_mounting_eur_kwp, base.diy_mounting_eur_kwp, 2000),
    diy_battery_eur_kwh: clamp(source.diy_battery_eur_kwh, base.diy_battery_eur_kwh, 3000),
    diy_cabling_eur: clamp(source.diy_cabling_eur, base.diy_cabling_eur, 20000),
    diy_electrician_eur: clamp(source.diy_electrician_eur, base.diy_electrician_eur, 50000),
  }
}

/** Investition für kWp/kWh wie im Backend (Installateur: Preis je kWp sinkt mit der Größe). */
export function estimateInvestment(costs, country, pvKwp, batteryKwh) {
  const c = normalizeCosts(costs)
  const d = countryDefaults(country || 'AT')
  const kwp = Math.max(0, Number(pvKwp) || 0)
  const kwh = Math.max(0, Number(batteryKwh) || 0)
  if (c.mode === 'diy') {
    const dd = diyCostDefaults(country)
    const v = (field) => (c[field] ?? dd[field])
    const pvRate = v('diy_modules_eur_kwp') + v('diy_inverter_eur_kwp') + v('diy_mounting_eur_kwp')
    const fixed = v('diy_cabling_eur') + v('diy_electrician_eur')
    const batteryRate = v('diy_battery_eur_kwh')
    return { pvRate, batteryRate, fixed, total: kwp * pvRate + kwh * batteryRate + fixed }
  }
  const exponent = Number(d.capex_pv_size_exponent ?? 0.15)
  const factor = c.installer_pv_eur_kwp === null && kwp > 5
    ? Math.max(0.6, (kwp / 5) ** -exponent)
    : 1
  const pvRate = (c.installer_pv_eur_kwp ?? d.capex_pv_eur_kwp) * factor
  const batteryRate = c.installer_battery_eur_kwh ?? d.capex_battery_eur_kwh
  const fixed = c.installer_fixed_eur ?? d.fixed_cost_eur
  return { pvRate, batteryRate, fixed, total: kwp * pvRate + kwh * batteryRate + fixed }
}

export function defaultBattery(country = 'AT') {
  return {
    enabled: false,
    capacity_kwh: 0,
    usable_kwh: null,
    max_charge_kw: 5,
    max_discharge_kw: 5,
    efficiency_charge: 0.95,
    efficiency_discharge: 0.95,
    soc_min: 0.05,
    soc_max: 0.95,
    backup_reserve: 0.2,
    backup_capable: false,
    standby_kw: 0.01,
    c_rate: 0.5,
  }
}

function number(value, fallback = 0) {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function optionalNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function pickObject(value) {
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {}
}

export function normalizeEnergy(raw, country = 'AT') {
  const base = defaultEnergy(country)
  const source = pickObject(raw)
  const sourceCountry = ['AT', 'DE'].includes(source.country) ? source.country : country
  const defaults = countryDefaults(sourceCountry)
  const household = { ...base.household, ...pickObject(source.household) }
  const rawEv = pickObject(source.ev)
  const ev = { ...base.ev, ...rawEv }
  const heatPump = { ...base.heat_pump, ...pickObject(source.heat_pump) }
  const rawHotWater = pickObject(source.hot_water)
  const hotWater = {
    ...base.hot_water,
    // Preise sind Landesdefaults; gespeicherte Nutzerwerte überschreiben sie.
    pellets_price_eur_t: defaults.pellets_eur_t,
    woodchips_price_eur_srm: defaults.woodchips_eur_srm,
    logwood_price_eur_rm: defaults.logwood_eur_rm,
    oil_price_eur_l: defaults.oil_eur_l,
    gas_price_eur_kwh: defaults.gas_eur_kwh,
    district_price_eur_kwh: defaults.district_eur_kwh,
    ...rawHotWater,
  }
  const hotWaterSource = [
    'none', 'pellets', 'woodchips', 'logwood', 'oil', 'gas', 'district', 'electric', 'heat_pump',
  ].includes(hotWater.source) ? hotWater.source : 'none'
  const heatingValueRange = HEATING_VALUE_RANGES[hotWaterSource] || null
  const rawHeatingValue = optionalNumber(hotWater.heating_value_override)
  const heatingValueOverride = rawHeatingValue === null || !heatingValueRange
    ? null
    : Math.max(heatingValueRange.min, Math.min(heatingValueRange.max, rawHeatingValue))
  const goal = { ...base.goal, ...pickObject(source.goal) }
  const bufferMinTemp = Math.max(36, Math.min(74, number(hotWater.buffer_min_temp_c, 55)))
  const bufferMaxTemp = Math.max(
    bufferMinTemp + 1,
    Math.min(95, number(hotWater.buffer_max_temp_c, 85)),
  )
  const bufferReturnTemp = Math.max(
    15,
    Math.min(bufferMinTemp - 1, number(hotWater.buffer_return_temp_c, 35)),
  )
  // Alte Konfigurationen kannten den Kraftstoffvergleich nicht. Ein bereits
  // vorhandenes E-Auto darf dadurch keine erfundene Diesel-Ersparnis bekommen.
  const legacyEvFuel = !Object.prototype.hasOwnProperty.call(rawEv, 'fuel')
    && Boolean(rawEv.present || rawEv.planned)
  const tariff = {
    ...base.tariff,
    retail_ct_kwh: defaults.retail_ct_kwh,
    feed_in_ct_kwh: defaults.feed_in_ct_kwh,
    feed_in_type: defaults.feed_in_type,
    price_escalation_pct: defaults.price_escalation_pct,
    feed_in_escalation_pct: defaults.feed_in_escalation_pct,
    dynamic_markup_ct_kwh: defaults.dynamic_markup_ct_kwh,
    dynamic_vat_pct: defaults.dynamic_vat_pct,
    dynamic_grid_fees_ct_kwh: defaults.dynamic_grid_fees_ct_kwh,
    dynamic_base_fee_eur_month: defaults.dynamic_base_fee_eur_month,
    feed_in_deduction_ct_kwh: defaults.feed_in_deduction_ct_kwh,
    ...pickObject(source.tariff),
    country: sourceCountry,
  }
  const rawStrategy = pickObject(source.price_strategy)
  const priceStrategy = {
    ...base.price_strategy,
    battery_wear_ct_kwh: defaults.battery_wear_ct_kwh,
    roundtrip_efficiency: defaults.dynamic_roundtrip_efficiency,
    horizon_hours: defaults.dynamic_horizon_hours,
    ...rawStrategy,
  }
  const rawExisting = pickObject(source.existing_pv)
  const presentExisting = Boolean(rawExisting.present)
  const defaultInstallYear = new Date().getFullYear() - 20
  const installYearRaw = optionalNumber(rawExisting.install_year)
  const installYear = installYearRaw === null
    ? (presentExisting ? defaultInstallYear : null)
    : Math.max(1980, Math.min(2100, Math.round(installYearRaw)))
  const inverterYearRaw = optionalNumber(rawExisting.inverter_year)
  const inverterYear = inverterYearRaw === null
    ? installYear
    : Math.max(
      installYear ?? 1980,
      Math.min(2100, Math.round(inverterYearRaw)),
    )
  const existingPv = {
    ...base.existing_pv,
    ...rawExisting,
    present: presentExisting,
    kind: rawExisting.kind === 'balcony' ? 'balcony' : 'roof',
    kwp: Math.max(0, Math.min(100, number(rawExisting.kwp, 0))),
    battery_kwh: Math.max(0, Math.min(30, number(rawExisting.battery_kwh, 0))),
    ac_limit_kw: (() => {
      const value = optionalNumber(rawExisting.ac_limit_kw)
      return value === null ? null : Math.max(0, Math.min(10, value))
    })(),
    install_year: installYear,
    azimuth: Math.max(0, Math.min(360, number(rawExisting.azimuth, 180))),
    tilt: Math.max(0, Math.min(90, number(rawExisting.tilt, 30))),
    module_area_m2: (() => {
      const value = optionalNumber(rawExisting.module_area_m2)
      return value === null ? null : Math.max(0, Math.min(1000, value))
    })(),
    operation: ['full_feed', 'surplus'].includes(rawExisting.operation)
      ? rawExisting.operation : 'surplus',
    approved_feed_in_kw: (() => {
      const value = optionalNumber(rawExisting.approved_feed_in_kw)
      return value === null ? null : Math.max(0, Math.min(100, value))
    })(),
    feed_in_revenue_ct_kwh: (() => {
      const value = optionalNumber(rawExisting.feed_in_revenue_ct_kwh)
      return value === null ? null : Math.max(0, Math.min(100, value))
    })(),
    feed_in_revenue_eur_year: (() => {
      const value = optionalNumber(rawExisting.feed_in_revenue_eur_year)
      return value === null ? null : Math.max(0, Math.min(100000, value))
    })(),
    feed_in_revenue_unit: ['ct_kwh', 'eur_year'].includes(rawExisting.feed_in_revenue_unit)
      ? rawExisting.feed_in_revenue_unit : 'ct_kwh',
    feed_in_until_year: (() => {
      const value = optionalNumber(rawExisting.feed_in_until_year)
      if (value === null) return null
      const clamped = Math.max(1980, Math.min(2100, Math.round(value)))
      return installYear === null ? clamped : Math.max(installYear, clamped)
    })(),
    inverter_year: inverterYear,
    degradation_pct: Math.max(
      0, Math.min(5, number(rawExisting.degradation_pct, EXISTING_PV_DEGRADATION_PCT_DEFAULT)),
    ),
  }
  const otherLoads = Array.isArray(source.other_loads)
    ? source.other_loads.slice(0, 12).map((item) => {
        const kind = OTHER_LOAD_KINDS.includes(item?.kind) ? item.kind : 'other'
        const rawShare = Array.isArray(item?.monthly_share) && item.monthly_share.length === 12
          ? item.monthly_share.map((value) => number(value, 0))
          : null
        const monthlyShare = rawShare
          && rawShare.every((value) => value >= 0 && value <= 1)
          && Math.abs(rawShare.reduce((sum, value) => sum + value, 0) - 1) <= 0.02
          ? rawShare
          : undefined
        return {
          kind,
          annual_kwh: Math.max(0, number(item?.annual_kwh, 0)),
          ...(monthlyShare ? { monthly_share: monthlyShare } : {}),
        }
      })
    : []
  return {
    ...base,
    ...source,
    country: sourceCountry,
    household: {
      ...household,
      persons: Math.max(1, Math.min(12, Math.round(number(household.persons, 4)))),
      building_type: ['apartment', 'sfh', 'mfh'].includes(household.building_type)
        ? household.building_type : 'sfh',
      annual_kwh: optionalNumber(household.annual_kwh),
      electric_dhw: Boolean(household.electric_dhw),
      presence_daytime: ['home', 'away', 'mixed'].includes(household.presence_daytime)
        ? household.presence_daytime : 'mixed',
      source: ['bill', 'estimate', 'measured'].includes(household.source) ? household.source : 'estimate',
      profile: 'synthetic',
    },
    ev: {
      ...ev,
      present: Boolean(ev.present),
      planned: Boolean(ev.planned),
      count: Math.max(0, Math.min(4, Math.round(number(ev.count, 1)))),
      km_per_year: Math.max(0, Math.min(80000, number(ev.km_per_year, 12000))),
      consumption_kwh_per_100km: Math.max(5, Math.min(50, number(ev.consumption_kwh_per_100km, 18))),
      charging_loss_pct: Math.max(0, Math.min(35, number(ev.charging_loss_pct, 10))),
      home_share: Math.max(0, Math.min(1, number(ev.home_share, 0.6))),
      charger_kw: Math.max(1.4, Math.min(22, number(ev.charger_kw, 11))),
      strategy: ['pv', 'night', 'mixed', 'immediate'].includes(ev.strategy) ? ev.strategy : 'mixed',
      home_days_per_week: Math.max(0, Math.min(7, Math.round(number(ev.home_days_per_week, 5)))),
      plugged_from: typeof ev.plugged_from === 'string' ? ev.plugged_from : '17:00',
      plugged_to: typeof ev.plugged_to === 'string' ? ev.plugged_to : '07:00',
      cheapest_hours: Boolean(ev.cheapest_hours),
      fuel: legacyEvFuel
        ? 'none'
        : (['none', 'diesel', 'petrol'].includes(ev.fuel) ? ev.fuel : 'diesel'),
      fuel_consumption_l_per_100km: Math.max(
        0, Math.min(30, number(ev.fuel_consumption_l_per_100km, ev.fuel === 'petrol' ? 7 : 6)),
      ),
      fuel_price_eur_per_l: Math.max(
        0.2,
        Math.min(5, number(
          ev.fuel_price_eur_per_l,
          ev.fuel === 'petrol' ? defaults.fuel_petrol_eur_l : defaults.fuel_diesel_eur_l,
        )),
      ),
      maintenance_difference_eur_year: Math.max(
        -5000, Math.min(5000, number(ev.maintenance_difference_eur_year, 0)),
      ),
      extra_cost_eur: optionalNumber(ev.extra_cost_eur),
    },
    heat_pump: {
      ...heatPump,
      present: Boolean(heatPump.present),
      planned: Boolean(heatPump.planned),
      source: ['air', 'ground', 'water'].includes(heatPump.source) ? heatPump.source : 'air',
      heated_area_m2: Math.max(10, Math.min(1000, number(heatPump.heated_area_m2, 140))),
      hwb_kwh_m2a: Math.max(5, Math.min(400, number(heatPump.hwb_kwh_m2a, 80))),
      jaz: Math.max(1.5, Math.min(6, number(heatPump.jaz, 3.4))),
      dhw_included: heatPump.dhw_included !== false,
      dhw_share: Math.max(0, Math.min(0.5, number(heatPump.dhw_share, 0.2))),
      flow_temp_c: Math.max(25, Math.min(70, number(heatPump.flow_temp_c, 45))),
      heat_limit_temp_c: Math.max(10, Math.min(18, number(heatPump.heat_limit_temp_c, 15))),
      heating_kw: optionalNumber(heatPump.heating_kw),
      heizstab_kw: Math.max(0, Math.min(20, number(heatPump.heizstab_kw, 0))),
      use_fuel_demand: Boolean(heatPump.use_fuel_demand),
    },
    hot_water: {
      ...hotWater,
      source: hotWaterSource,
      device: ['none', 'heating_rod', 'heat_pump'].includes(hotWater.device)
        ? hotWater.device : 'none',
      priority: ['battery_first', 'hot_water_first'].includes(hotWater.priority)
        ? hotWater.priority : 'battery_first',
      pellets_price_eur_t: Math.max(50, Math.min(2000, number(hotWater.pellets_price_eur_t, defaults.pellets_eur_t))),
      woodchips_price_eur_srm: Math.max(
        5, Math.min(500, number(hotWater.woodchips_price_eur_srm, defaults.woodchips_eur_srm)),
      ),
      logwood_price_eur_rm: Math.max(
        10, Math.min(1000, number(hotWater.logwood_price_eur_rm, defaults.logwood_eur_rm)),
      ),
      oil_price_eur_l: Math.max(0.2, Math.min(5, number(hotWater.oil_price_eur_l, defaults.oil_eur_l))),
      gas_price_eur_kwh: Math.max(0.01, Math.min(1, number(hotWater.gas_price_eur_kwh, defaults.gas_eur_kwh))),
      district_price_eur_kwh: Math.max(0.01, Math.min(1, number(hotWater.district_price_eur_kwh, defaults.district_eur_kwh))),
      electricity_price_ct_kwh: optionalNumber(hotWater.electricity_price_ct_kwh),
      heating_value_override: heatingValueOverride,
      boiler_efficiency: (() => {
        const value = optionalNumber(hotWater.boiler_efficiency)
        return value === null ? null : Math.max(0.2, Math.min(1, value))
      })(),
      annual_fuel_quantity: (() => {
        const value = optionalNumber(hotWater.annual_fuel_quantity)
        return value === null ? null : Math.max(0, Math.min(100000, value))
      })(),
      summer_fuel_quantity: (() => {
        const value = optionalNumber(hotWater.summer_fuel_quantity)
        if (value === null) return null
        const annualValue = optionalNumber(hotWater.annual_fuel_quantity)
        const capped = annualValue === null ? value : Math.min(value, Math.max(0, annualValue))
        return Math.max(0, Math.min(100000, capped))
      })(),
      summer_fuel_period: hotWater.summer_fuel_period === 'outside_heating' ? 'outside_heating' : 'may_sep',
      ...(() => {
        const valid = (v) => typeof v === 'string' && /^(0[1-9]|1[0-2])-(01|15|31)$/.test(v)
        return valid(hotWater.heating_season_from) && valid(hotWater.heating_season_to)
          ? { heating_season_from: hotWater.heating_season_from, heating_season_to: hotWater.heating_season_to }
          : { heating_season_from: null, heating_season_to: null }
      })(),
      heating_includes_hot_water: hotWater.heating_includes_hot_water !== false,
      annual_efficiency: (() => {
        const value = optionalNumber(hotWater.annual_efficiency)
        return value === null ? null : Math.max(0.3, Math.min(1, value))
      })(),
      demand_kwh_per_person_day: Math.max(
        0.2, Math.min(10, number(hotWater.demand_kwh_per_person_day, 2)),
      ),
      persons: optionalNumber(hotWater.persons),
      storage_liters: Math.max(0, Math.min(2000, number(hotWater.storage_liters, 300))),
      usable_delta_t_k: Math.max(10, Math.min(70, number(hotWater.usable_delta_t_k, 45))),
      storage_loss_kwh_day: Math.max(0, Math.min(10, number(hotWater.storage_loss_kwh_day, 1.5))),
      storage_kind: ['boiler', 'buffer', 'combi'].includes(hotWater.storage_kind)
        ? hotWater.storage_kind : 'boiler',
      buffer_liters: Math.max(50, Math.min(5000, number(hotWater.buffer_liters, 1000))),
      buffer_min_temp_c: bufferMinTemp,
      buffer_max_temp_c: bufferMaxTemp,
      buffer_return_temp_c: bufferReturnTemp,
      buffer_loss_kwh_day: (() => {
        const value = optionalNumber(hotWater.buffer_loss_kwh_day)
        return value === null ? null : Math.max(0, Math.min(50, value))
      })(),
      buffer_use_for_heating: hotWater.buffer_use_for_heating !== false,
      heating_rod_kw: Math.max(0, Math.min(15, number(hotWater.heating_rod_kw, 3))),
      heat_pump_cop: Math.max(1.2, Math.min(6, number(hotWater.heat_pump_cop, 3))),
      heat_pump_kw: Math.max(0.1, Math.min(5, number(hotWater.heat_pump_kw, 0.5))),
      investment_eur: optionalNumber(hotWater.investment_eur),
      solar_thermal_enabled: Boolean(hotWater.solar_thermal_enabled),
      solar_thermal_area_m2: Math.max(
        0, Math.min(100, number(hotWater.solar_thermal_area_m2, SOLAR_THERMAL_AREA_DEFAULT)),
      ),
      solar_thermal_tilt_deg: (() => {
        const value = optionalNumber(hotWater.solar_thermal_tilt_deg)
        return value === null ? null : Math.max(0, Math.min(90, value))
      })(),
      solar_thermal_azimuth_deg: (() => {
        const value = optionalNumber(hotWater.solar_thermal_azimuth_deg)
        return value === null ? null : Math.max(0, Math.min(360, value))
      })(),
    },
    existing_pv: existingPv,
    other_loads: otherLoads,
    grid_connection: source.grid_connection === 'off_grid' ? 'off_grid' : 'grid',
    feed_in_limit_kw: (() => {
      const value = optionalNumber(source.feed_in_limit_kw)
      return value === null ? null : Math.max(0, Math.min(100, value))
    })(),
    tariff: {
      ...tariff,
      type: ['fixed', 'dynamic'].includes(tariff.type) ? tariff.type : 'fixed',
      // Inselanlage: Preis des Ersatzstroms (Generator), 0 ist erlaubt.
      retail_ct_kwh: Math.max(source.grid_connection === 'off_grid' ? 0 : 5, Math.min(80, number(tariff.retail_ct_kwh, defaults.retail_ct_kwh))),
      feed_in_ct_kwh: Math.max(0, Math.min(40, number(tariff.feed_in_ct_kwh, defaults.feed_in_ct_kwh))),
      feed_in_type: ['fixed', 'market', 'eeg', 'none'].includes(tariff.feed_in_type)
        ? tariff.feed_in_type : defaults.feed_in_type,
      price_escalation_pct: Math.max(-2, Math.min(8, number(tariff.price_escalation_pct, 2))),
      feed_in_escalation_pct: Math.max(-2, Math.min(4, number(tariff.feed_in_escalation_pct, 0))),
      fuel_price_escalation_pct: Math.max(
        -2, Math.min(10, number(tariff.fuel_price_escalation_pct, 2)),
      ),
      dynamic_markup_ct_kwh: Math.max(
        0, Math.min(20, number(tariff.dynamic_markup_ct_kwh, defaults.dynamic_markup_ct_kwh)),
      ),
      dynamic_vat_pct: Math.max(
        0, Math.min(30, number(tariff.dynamic_vat_pct, defaults.dynamic_vat_pct)),
      ),
      dynamic_grid_fees_ct_kwh: Math.max(
        0, Math.min(50, number(tariff.dynamic_grid_fees_ct_kwh, defaults.dynamic_grid_fees_ct_kwh)),
      ),
      dynamic_base_fee_eur_month: Math.max(
        0, Math.min(100, number(tariff.dynamic_base_fee_eur_month, defaults.dynamic_base_fee_eur_month)),
      ),
      feed_in_deduction_ct_kwh: Math.max(
        0, Math.min(20, number(tariff.feed_in_deduction_ct_kwh, defaults.feed_in_deduction_ct_kwh)),
      ),
      feed_in_allow_negative: Boolean(tariff.feed_in_allow_negative),
    },
    price_strategy: {
      battery_wear_ct_kwh: Math.max(
        0, Math.min(20, number(priceStrategy.battery_wear_ct_kwh, defaults.battery_wear_ct_kwh)),
      ),
      roundtrip_efficiency: Math.max(
        0.5,
        Math.min(1, number(priceStrategy.roundtrip_efficiency, defaults.dynamic_roundtrip_efficiency)),
      ),
      horizon_hours: Math.max(12, Math.min(48, Math.round(number(
        priceStrategy.horizon_hours, defaults.dynamic_horizon_hours,
      )))),
      charge_power_kw: (() => {
        const value = optionalNumber(priceStrategy.charge_power_kw)
        return value === null ? null : Math.max(0, Math.min(30, value))
      })(),
    },
    goal: {
      ...goal,
      primary: GOAL_ORDER.includes(goal.primary) ? goal.primary : 'economics',
      budget_eur: optionalNumber(goal.budget_eur),
      max_battery_kwh: optionalNumber(goal.max_battery_kwh),
      battery_system: ['low_voltage', 'high_voltage'].includes(goal.battery_system) ? goal.battery_system : 'auto',
      backup_whole_home: goal.backup_whole_home !== false,
      backup_hours: [12, 24].includes(Number(goal.backup_hours)) ? Number(goal.backup_hours) : 12,
    },
    costs: normalizeCosts(source.costs),
    assumptions: pickObject(source.assumptions),
  }
}

export function normalizeBattery(raw) {
  const base = defaultBattery()
  const source = pickObject(raw)
  const capacity = Math.max(0, Math.min(100, number(source.capacity_kwh, 0)))
  return {
    ...base,
    ...source,
    enabled: source.enabled === undefined ? capacity > 0 : Boolean(source.enabled),
    capacity_kwh: capacity,
    usable_kwh: optionalNumber(source.usable_kwh),
    max_charge_kw: Math.max(0, Math.min(30, number(source.max_charge_kw, 5))),
    max_discharge_kw: Math.max(0, Math.min(30, number(source.max_discharge_kw, 5))),
    efficiency_charge: Math.max(0.8, Math.min(1, number(source.efficiency_charge, 0.95))),
    efficiency_discharge: Math.max(0.8, Math.min(1, number(source.efficiency_discharge, 0.95))),
    soc_min: Math.max(0, Math.min(0.2, number(source.soc_min, 0.05))),
    soc_max: Math.max(0.8, Math.min(1, number(source.soc_max, 0.95))),
    backup_reserve: Math.max(0, Math.min(0.5, number(source.backup_reserve, 0.2))),
    backup_capable: Boolean(source.backup_capable),
    standby_kw: Math.max(0, Math.min(0.2, number(source.standby_kw, 0.01))),
    c_rate: Math.max(0.1, Math.min(2, number(source.c_rate, 0.5))),
  }
}

/**
 * Heizung aus dem eingetragenen Brennstoffverbrauch.
 *
 * Liefert die jährliche Brennstoff-Energie, die Nutzwärme, den
 * Warmwasser-Anteil (aus dem Sommerverbrauch oder der Personenschätzung)
 * und die Heizwärme.  Reine Vorschau – die verbindliche Rechnung läuft im
 * Backend.
 */
export function hotWaterFuelInfo(energy, options = {}) {
  const hotWater = energy?.hot_water || {}
  const source = hotWater.source || 'none'
  const meta = HOT_WATER_FUEL_UNITS[source]
  const defaults = countryDefaults(energy?.country || 'AT')
  const empty = {
    active: false,
    source,
    annualQuantity: null,
    summerQuantity: null,
    unit: meta?.unit || 'kWh',
    unitLabel: meta?.label || 'kWh',
    heatingValuePerUnit: 0,
    annualEfficiency: HOT_WATER_ANNUAL_EFFICIENCY[source] || 1,
    fuelKwh: 0,
    usefulKwh: 0,
    dhwKwh: 0,
    heatingKwh: 0,
    dhwShare: 0,
    annualCost: 0,
    heatingCost: 0,
    pricePerUnit: 0,
    demandSource: 'persons',
    summerDhwUnits: null,
    summerDhwKwh: 0,
    solarSummerKwh: 0,
    plausibilityWarning: '',
    heatingIncludesHotWater: hotWater.heating_includes_hot_water !== false,
  }
  if (!meta || source === 'heat_pump') return empty

  const annual = optionalNumber(hotWater.annual_fuel_quantity)
  const summer = optionalNumber(hotWater.summer_fuel_quantity)
  const annualQuantity = annual === null ? null : Math.max(0, annual)
  const summerQuantity = summer === null ? null : Math.max(0, summer)
  const heatingValueBase = optionalNumber(hotWater.heating_value_override)
    ?? HOT_WATER_HEATING_VALUES[source]?.value
    ?? 1
  const heatingValuePerUnit = heatingValueBase * meta.factor
  const annualEfficiency = Math.max(
    0.3,
    Math.min(1, optionalNumber(hotWater.annual_efficiency)
      ?? HOT_WATER_ANNUAL_EFFICIENCY[source]
      ?? 1),
  )
  const summerDefaults = {
    pellets: defaults.boiler_efficiency_pellets,
    woodchips: defaults.boiler_efficiency_woodchips,
    logwood: defaults.boiler_efficiency_logwood,
    oil: defaults.boiler_efficiency_oil,
    gas: defaults.boiler_efficiency_gas,
  }
  const summerEfficiency = Math.max(
    0.2,
    Math.min(1, optionalNumber(hotWater.boiler_efficiency)
      ?? summerDefaults[source]
      ?? (['district', 'electric'].includes(source) ? 1 : 0.65)),
  )
  const fuelKwh = annualQuantity === null ? 0 : annualQuantity * heatingValuePerUnit
  const usefulKwh = fuelKwh * annualEfficiency
  const persons = Number(hotWater.persons) || Number(energy?.household?.persons) || 4
  const perPerson = Number(hotWater.demand_kwh_per_person_day || 2)
  const includes = hotWater.heating_includes_hot_water !== false

  // Warmwasser-Wärme immer aus Personen × kWh/Tag.  Der Verbrauch
  // außerhalb der Heizperiode misst, was der Kessel dort real verbrennt
  // (inkl. Bereitschaftsverlusten) – nicht die Warmwasser-Wärme.
  const dhwKwh = persons * perPerson * 365
  let demandSource = 'persons'
  let summerDhwUnits = null
  let summerDhwKwh = 0
  let solarSummerKwh = 0
  let impliedSummerEfficiency = null
  let summerWarning = ''
  const season = hotWater.heating_season_from && hotWater.heating_season_to
    ? [hotWater.heating_season_from, hotWater.heating_season_to]
    : (options.suggestedSeason || HEATING_SEASON_FALLBACK)
  const seasonMask = heatingSeasonMask(season)
  const nonHeatingDays = seasonMask.filter((v) => !v).length
  if (includes && summerQuantity !== null && summerQuantity > 0) {
    if (hotWater.solar_thermal_enabled) {
      solarSummerKwh = Math.max(0, Number(hotWater.solar_thermal_area_m2) || SOLAR_THERMAL_AREA_DEFAULT)
        * SOLAR_THERMAL_SUMMER_KWH_PER_M2
    }
    const outside = hotWater.summer_fuel_period === 'outside_heating'
    let periodDays = 0
    let quietDays = 0
    seasonMask.forEach((heating, i) => {
      const day = i + 1
      const inPeriod = outside ? !heating : day >= 121 && day <= 273
      if (inPeriod) {
        periodDays += 1
        if (!heating) quietDays += 1
      }
    })
    if (quietDays > 0 && periodDays > 0) {
      summerDhwUnits = summerQuantity * quietDays / periodDays
      summerDhwKwh = summerDhwUnits * heatingValuePerUnit
      const dailyFuel = summerDhwKwh / quietDays
      const boilerDaily = Math.max(0, persons * perPerson - solarSummerKwh / SUMMER_PERIOD_DAYS)
      if (dailyFuel > 0) impliedSummerEfficiency = boilerDaily / dailyFuel
      demandSource = 'persons_summer_fuel'
      if (impliedSummerEfficiency !== null && impliedSummerEfficiency < 0.3) {
        summerWarning = `Außerhalb der Heizperiode verbraucht der Kessel sehr viel für das Warmwasser `
          + `(nur ca. ${Math.round(impliedSummerEfficiency * 100)} % kommen als Warmwasser an). `
          + `Entweder wird in dieser Zeit noch geheizt (Heizperiode prüfen) oder der Kessel hat hohe `
          + `Bereitschaftsverluste – dann bringt Warmwasser aus PV im Sommer besonders viel. `
          + `Hast du eine Liefer- oder Nachfüllmenge eingetragen? Die sagt nichts über den Verbrauch `
          + `in diesem Zeitraum – dann das Feld besser leer lassen.`
      }
    }
  }
  void summerEfficiency

  const heatingKwh = Math.max(0, includes ? usefulKwh - dhwKwh : usefulKwh)
  const active = annualQuantity !== null && annualQuantity > 0
  const dhwShare = usefulKwh > 0 && includes ? dhwKwh / usefulKwh : 0
  let plausibilityWarning = ''
  if (active && usefulKwh > 0 && includes && (dhwShare < 0.10 || dhwShare > 0.25)) {
    plausibilityWarning = `Bitte Angaben prüfen: Der Warmwasser-Anteil liegt bei `
      + `${Math.round(dhwShare * 100)} % der Nutzwärme (typisch sind 10–25 %). `
      + `Stimmen Jahresverbrauch, Sommerverbrauch und Kesselwirkungsgrad?`
  }
  if (summerWarning) plausibilityWarning = plausibilityWarning ? `${plausibilityWarning} ${summerWarning}` : summerWarning

  const priceField = HOT_WATER_PRICE_FIELDS[source]
  const pricePerUnit = priceField ? Number(hotWater[priceField.field]) || 0 : 0
  const annualCost = annualQuantity === null ? 0 : annualQuantity * pricePerUnit
  const heatingCost = heatingValuePerUnit > 0
    ? (heatingKwh / Math.max(1e-9, annualEfficiency) / heatingValuePerUnit) * pricePerUnit
    : 0

  return {
    active,
    source,
    annualQuantity,
    summerQuantity,
    unit: meta.unit,
    unitLabel: meta.label,
    heatingValuePerUnit,
    annualEfficiency,
    fuelKwh,
    usefulKwh,
    dhwKwh,
    heatingKwh,
    dhwShare,
    annualCost,
    heatingCost,
    pricePerUnit,
    demandSource,
    summerDhwUnits,
    summerDhwKwh,
    solarSummerKwh,
    plausibilityWarning,
    heatingIncludesHotWater: includes,
    heatingSeason: season,
    heatingSeasonUser: Boolean(hotWater.heating_season_from && hotWater.heating_season_to),
    nonHeatingDays,
    impliedSummerEfficiency,
    summerPeriod: hotWater.summer_fuel_period === 'outside_heating' ? 'outside_heating' : 'may_sep',
  }
}

export function hotWaterDemandKwh(energy) {
  const hotWater = energy.hot_water || {}
  if (hotWater.source === 'heat_pump') return 0
  if ((hotWater.source || 'none') === 'none'
    && (hotWater.device || 'none') === 'none'
    && !hotWater.solar_thermal_enabled) return 0
  const info = hotWaterFuelInfo(energy)
  if (info.dhwKwh > 0) return info.dhwKwh
  const persons = Number(hotWater.persons) || Number(energy.household?.persons) || 4
  return persons * Number(hotWater.demand_kwh_per_person_day || 2) * 365
}

export function mobilitySummary(energy) {
  const ev = energy.ev || {}
  const defaults = countryDefaults(energy.country || 'AT')
  const fuel = ['diesel', 'petrol'].includes(ev.fuel) ? ev.fuel : 'none'
  const active = Boolean(ev.present || ev.planned)
  const km = active ? Math.max(0, Number(ev.count || 1) * Number(ev.km_per_year || 0)) : 0
  const consumption = Number(ev.fuel_consumption_l_per_100km)
    || (fuel === 'petrol' ? 7 : 6)
  const price = Number(ev.fuel_price_eur_per_l)
    || (fuel === 'petrol' ? defaults.fuel_petrol_eur_l : defaults.fuel_diesel_eur_l)
  const liters = fuel === 'none' ? 0 : km * consumption / 100
  const fuelCost = liters * price
  const maintenance = active ? Number(ev.maintenance_difference_eur_year || 0) : 0
  return {
    active,
    fuel,
    label: fuel === 'diesel' ? 'Diesel' : fuel === 'petrol' ? 'Benzin' : 'kein Kraftstoff',
    liters,
    fuelCost,
    maintenance,
    savings: fuelCost + maintenance,
    extraCost: Number(ev.extra_cost_eur || 0),
  }
}

// Doppelzählung vermeiden: Ist die Warmwasser-Wärmepumpe schon im
// Warmwasser-Abschnitt als Quelle oder Gerät angegeben, zählt der gleichnamige
// Verbraucher nicht zusätzlich.
export function effectiveOtherLoads(energy) {
  const hotWater = energy?.hot_water || {}
  const heatPumpSelected = hotWater.source === 'heat_pump' || hotWater.device === 'heat_pump'
  const loads = Array.isArray(energy?.other_loads) ? energy.other_loads : []
  return heatPumpSelected
    ? loads.filter((item) => item?.kind !== 'hot_water_heat_pump')
    : loads
}

export function energySummary(energy, loadKwp = 0) {
  const annual = energy.household.annual_kwh
    ?? estimateHouseholdKwh(
      energy.household.persons,
      energy.household.building_type,
      energy.household.electric_dhw,
      energy.country,
    )
  const ev = (energy.ev.present || energy.ev.planned)
    ? energy.ev.count * energy.ev.km_per_year * energy.ev.consumption_kwh_per_100km / 100
      / (1 - energy.ev.charging_loss_pct / 100) * energy.ev.home_share
    : 0
  const fuelInfo = hotWaterFuelInfo(energy)
  const heatPumpActive = Boolean(energy.heat_pump.present || energy.heat_pump.planned)
  const useFuel = Boolean(energy.heat_pump.use_fuel_demand && fuelInfo.active && heatPumpActive)
  const hpHeat = useFuel
    ? fuelInfo.heatingKwh + (energy.hot_water?.source === 'heat_pump' ? fuelInfo.dhwKwh : 0)
    : energy.heat_pump.heated_area_m2 * energy.heat_pump.hwb_kwh_m2a
      * (1 + (energy.heat_pump.dhw_included ? energy.heat_pump.dhw_share : 0))
  const hp = (energy.heat_pump.present || energy.heat_pump.planned)
    ? hpHeat / Math.max(1.5, energy.heat_pump.jaz)
    : 0
  const other = effectiveOtherLoads(energy).reduce((sum, item) => sum + number(item.annual_kwh, 0), 0)
  return {
    household: annual,
    ev,
    heatPump: hp,
    heatPumpHeat: useFuel ? hpHeat : 0,
    fuelInfo,
    other,
    hotWater: hotWaterDemandKwh(energy),
    mobility: mobilitySummary(energy),
    total: annual + ev + hp + other,
    plannedKwp: Number(loadKwp) || 0,
  }
}

export function validateEnergy(energy) {
  const errors = []
  const annual = energy.household.annual_kwh
  const hasAnnual = annual !== null && annual !== undefined && annual !== '' && Number(annual) > 0
  if (!['AT', 'DE'].includes(energy.country)) errors.push('Bitte wähle Österreich oder Deutschland.')
  if (annual !== null && annual !== undefined && annual !== '' && Number(annual) <= 0) {
    errors.push('Der Jahresverbrauch muss größer als 0 sein.')
  }
  if (!hasAnnual && !(energy.household.persons >= 1)) {
    errors.push('Bitte trage den Jahresverbrauch oder die Personenzahl ein.')
  }
  if (!GOAL_ORDER.includes(energy.goal.primary)) errors.push('Bitte wähle ein Ziel.')
  if (!['AT', 'DE'].includes(energy.tariff.country)) errors.push('Bitte wähle ein Land für den Tarif.')
  const hotWater = energy.hot_water || {}
  if (['buffer', 'combi'].includes(hotWater.storage_kind)) {
    if (!(Number(hotWater.buffer_min_temp_c) > Number(hotWater.buffer_return_temp_c))) {
      errors.push('Die WW-Mindesttemperatur muss höher als die Rücklauftemperatur sein.')
    }
    if (!(Number(hotWater.buffer_max_temp_c) > Number(hotWater.buffer_min_temp_c))) {
      errors.push('Die maximale Ladetemperatur muss höher als die WW-Mindesttemperatur sein.')
    }
  }
  const existing = energy.existing_pv
  if (existing?.present && existing.kind !== 'balcony') {
    if (!(Number(existing.kwp) > 0)) {
      errors.push('Bitte trage die Leistung der bestehenden PV-Anlage in kWp ein.')
    }
    if (!existing.install_year) {
      errors.push('Bitte trage das Baujahr der bestehenden PV-Anlage ein.')
    }
  }
  return errors
}

function monthNames() {
  return ['Jan', 'Feb', 'Mär', 'Apr', 'Mai', 'Jun', 'Jul', 'Aug', 'Sep', 'Okt', 'Nov', 'Dez']
}

export const MONTH_LABELS = monthNames()

/** Demo result when the backend is unavailable. Never presented as real. */
export function mockSizingResult(energy, plannedKwp = 0) {
  const summary = energySummary(energy)
  const maxPv = Math.max(4, Math.min(15, Math.round((plannedKwp || summary.total / 1000) * 2) / 2))
  const maxBat = Math.max(0, Math.min(15, Math.round(Math.min(1.5 * summary.total / 1000, 1.5 * maxPv) * 2) / 2))
  const basePv = Math.max(3, Math.min(maxPv, Math.round(summary.total / 950 * 2) / 2))
  const baseBat = Math.max(0, Math.min(maxBat, Math.round((summary.total / 1400) * 2) / 2))
  const variants = [
    {
      key: 'economics', label: 'Wirtschaftlich',
      description: 'Demo: bester Kapitalwert unter den Standardannahmen.',
      pv_kwp: basePv, battery_kwh: baseBat,
      autarky: Math.min(0.82, 0.35 + baseBat / 18), self_consumption: 0.36,
      import_kwh: summary.total * 0.32, export_kwh: basePv * 900 * 0.45,
      pv_kwh: basePv * 950, load_kwh: summary.total,
      capex_eur: Math.round(basePv * (energy.country === 'DE' ? 1200 : 1400) + baseBat * 500 + 1500),
      subsidy_eur: 0,
      npv_eur: Math.round(basePv * 800 + baseBat * 200 - 1500),
      payback_years: 11.2, annual_savings_eur: 1800,
      is_recommended: false, warnings: [],
      band: {
        pv_kwp: { low: Math.max(0, basePv - 0.5), base: basePv, high: Math.min(maxPv, basePv + 0.5) },
        battery_kwh: { low: Math.max(0, baseBat - 2.5), base: baseBat, high: Math.min(maxBat, baseBat + 2.5) },
        autarky: { low: 0.55, base: 0.62, high: 0.68 },
      },
    },
    {
      key: 'self_consumption', label: 'Eigenverbrauch',
      description: 'Demo: möglichst viel Solarstrom selbst nutzen.',
      pv_kwp: Math.max(2.5, Math.min(maxPv, basePv - 1)), battery_kwh: baseBat,
      autarky: 0.55, self_consumption: 0.52,
      import_kwh: summary.total * 0.42, export_kwh: basePv * 900 * 0.25,
      pv_kwh: basePv * 950, load_kwh: summary.total,
      capex_eur: Math.round(basePv * (energy.country === 'DE' ? 1200 : 1400) * 0.8 + baseBat * 500 + 1500),
      subsidy_eur: 0,
      npv_eur: 6400, payback_years: 12.4, annual_savings_eur: 1600,
      is_recommended: false, warnings: [],
      band: {
        pv_kwp: { low: basePv - 1, base: basePv - 1, high: basePv },
        battery_kwh: { low: 0, base: baseBat, high: maxBat },
        autarky: { low: 0.48, base: 0.55, high: 0.62 },
      },
    },
    {
      key: 'autarky', label: 'Unabhängig',
      description: 'Demo: volle Dachnutzung und Speicher bis zum Knick.',
      pv_kwp: maxPv, battery_kwh: Math.min(maxBat, baseBat + 2.5),
      autarky: Math.min(0.9, 0.58 + maxBat / 22), self_consumption: 0.4,
      import_kwh: summary.total * 0.22, export_kwh: maxPv * 900 * 0.4,
      pv_kwh: maxPv * 950, load_kwh: summary.total,
      capex_eur: Math.round(maxPv * (energy.country === 'DE' ? 1200 : 1400) + (baseBat + 2.5) * 500 + 1500),
      subsidy_eur: 0,
      npv_eur: 4200, payback_years: 14.8, annual_savings_eur: 1500,
      is_recommended: false, warnings: [],
      band: {
        pv_kwp: { low: Math.max(0, maxPv - 0.5), base: maxPv, high: maxPv },
        battery_kwh: { low: baseBat, base: baseBat + 2.5, high: maxBat },
        autarky: { low: 0.62, base: 0.68, high: 0.74 },
      },
    },
    {
      key: 'backup', label: 'Notstrom / Ersatzstrom',
      description: 'Demo: Ersatzstrom für die ganze Wohnung.',
      pv_kwp: maxPv, battery_kwh: Math.min(20, Math.max(baseBat + 2.5, 7.5)),
      autarky: 0.72, self_consumption: 0.43,
      import_kwh: summary.total * 0.28, export_kwh: maxPv * 900 * 0.35,
      pv_kwh: maxPv * 950, load_kwh: summary.total,
      capex_eur: Math.round(maxPv * (energy.country === 'DE' ? 1200 : 1400) + 12.5 * 500 + 1500),
      subsidy_eur: 0,
      npv_eur: 2800, payback_years: 16.1, annual_savings_eur: 1400,
      is_recommended: false, warnings: ['Demo: Netztrennung und Umschalteinrichtung durch Elektrofachkraft prüfen.'],
      band: {
        pv_kwp: { low: maxPv - 0.5, base: maxPv, high: maxPv },
        battery_kwh: { low: 7.5, base: 12.5, high: 15 },
        autarky: { low: 0.64, base: 0.72, high: 0.78 },
      },
    },
  ]
  const chosen = variants.find((item) => item.key === energy.goal.primary) || variants[0]
  chosen.is_recommended = true
  const mobility = mobilitySummary(energy)
  const hotWater = summary.hotWater
  const solarActive = Boolean(energy.hot_water?.solar_thermal_enabled)
  const solarArea = Math.max(
    0,
    Number(energy.hot_water?.solar_thermal_area_m2) || SOLAR_THERMAL_AREA_DEFAULT,
  )
  const fuelInfo = summary.fuelInfo
  const useFuel = Boolean(
    energy.heat_pump.use_fuel_demand
    && fuelInfo.active
    && (energy.heat_pump.present || energy.heat_pump.planned),
  )
  const heatPumpFuel = useFuel
    ? {
        active: true,
        source: fuelInfo.source,
        fuel_unit: fuelInfo.unit,
        fuel_unit_label: fuelInfo.unitLabel,
        heating_kwh: fuelInfo.heatingKwh,
        dhw_kwh: energy.hot_water?.source === 'heat_pump' ? fuelInfo.dhwKwh : 0,
        total_heat_kwh: summary.heatPumpHeat,
        wp_heat_kwh: summary.heatPumpHeat,
        wp_electric_kwh: summary.heatPump,
        avoided_fuel_kwh: fuelInfo.heatingKwh / Math.max(1e-9, fuelInfo.annualEfficiency),
        avoided_fuel_units: fuelInfo.heatingKwh / Math.max(
          1e-9,
          fuelInfo.annualEfficiency * fuelInfo.heatingValuePerUnit,
        ),
        avoided_fuel_eur: fuelInfo.heatingCost,
        fuel_savings_eur: fuelInfo.heatingCost,
        replaces_dhw: energy.hot_water?.source === 'heat_pump',
        note: 'Demo: aus dem eingetragenen Jahresverbrauch geschätzt.',
      }
    : null
  const heatPumpSaving = heatPumpFuel?.fuel_savings_eur || 0
  const storageKind = energy.hot_water?.storage_kind || 'boiler'
  const bufferActive = ['buffer', 'combi'].includes(storageKind)
    && energy.hot_water?.source !== 'heat_pump'
    && energy.hot_water?.device !== 'heat_pump'
  const bufferVolume = Math.max(0, Number(energy.hot_water?.buffer_liters) || 1000)
  const bufferMin = Number(energy.hot_water?.buffer_min_temp_c) || 55
  const bufferMax = Number(energy.hot_water?.buffer_max_temp_c) || 85
  const bufferReturn = Number(energy.hot_water?.buffer_return_temp_c) || 35
  const bufferWwKwh = bufferActive
    ? bufferVolume * 1.163 * Math.max(0, bufferMax - bufferMin) / 1000 * 0.7
    : 0
  const heatPumpActive = Boolean(energy.heat_pump?.present || energy.heat_pump?.planned)
  const bufferHeating = bufferActive
    && energy.hot_water?.buffer_use_for_heating !== false
    && fuelInfo.active
    && fuelInfo.heatingKwh > 0
    && !heatPumpActive
  const bufferHeatingKwh = bufferHeating
    ? bufferVolume * 1.163 * Math.max(0, bufferMin - bufferReturn) / 1000 * 0.7
    : 0
  const bufferLossDay = bufferActive
    ? (optionalNumber(energy.hot_water?.buffer_loss_kwh_day) ?? bufferVolume * 0.5 / 100)
    : 0
  const demoHeatPv = bufferHeating ? fuelInfo.heatingKwh * 0.12 : 0
  const monthly = MONTH_LABELS.map((_label, index) => {
    const season = 0.35 + 0.65 * Math.max(0, Math.sin((index - 1) / 12 * Math.PI * 2))
    const pv = basePv * 950 / 12 * (0.45 + season)
    const load = summary.total / 12 * (index <= 1 || index >= 10 ? 1.2 : 0.9)
    const direct = Math.min(pv, load) * 0.55
    const imp = Math.max(0, load - direct)
    const dhwDemand = hotWater / 12
    const dhwSolar = solarActive ? dhwDemand * (index >= 4 && index <= 8 ? 0.55 : 0.12) : 0
    const dhwPv = dhwDemand * (index >= 4 && index <= 8 ? 0.55 : 0.15) * (solarActive ? 0.45 : 1)
    const heatPv = bufferHeating
      ? demoHeatPv / 12 * (index >= 2 && index <= 4 ? 1.3 : index >= 9 ? 1.1 : 0.7)
      : 0
    return {
      month: index + 1, pv_kwh: Math.round(pv), load_kwh: Math.round(load),
      import_kwh: Math.round(imp), export_kwh: Math.round(Math.max(0, pv - direct)),
      autarky: load > 0 ? Math.max(0, Math.min(1, 1 - imp / load)) : 0, soc_end: 0.2,
      dhw_demand_kwh: Math.round(dhwDemand), dhw_pv_kwh: Math.round(dhwPv),
      dhw_solar_kwh: Math.round(dhwSolar),
      dhw_boiler_kwh: Math.round(Math.max(0, dhwDemand - dhwPv - dhwSolar)),
      dhw_pv_electric_kwh: Math.round(dhwPv),
      dhw_heating_demand_kwh: Math.round(bufferHeating ? fuelInfo.heatingKwh / 12 : 0),
      dhw_heat_pv_kwh: Math.round(heatPv),
    }
  })
  for (const variant of variants) {
    variant.pv_only = {
      capex_eur: variant.capex_eur,
      npv_eur: variant.npv_eur,
      annual_savings_eur: variant.annual_savings_eur,
      payback_years: variant.payback_years,
    }
    variant.total_package = {
      capex_eur: variant.capex_eur + mobility.extraCost,
      npv_eur: variant.npv_eur + Math.round(mobility.savings * 12 + heatPumpSaving * 12),
      annual_savings_eur: variant.annual_savings_eur + Math.round(mobility.savings + heatPumpSaving),
      payback_years: variant.payback_years,
      mobility_savings_eur: Math.round(mobility.savings),
      ev_extra_cost_eur: mobility.extraCost,
      heat_pump_savings_eur: Math.round(heatPumpSaving),
    }
    variant.mobility = mobility
    variant.ev_pv_share = 0.55
    variant.hot_water = {
      configured: hotWater > 0,
      device: energy.hot_water?.device || 'none',
      demand_kwh: hotWater,
      pv_heat_kwh: hotWater * (solarActive ? 0.2 : 0.35),
      pv_share: hotWater > 0 ? (solarActive ? 0.2 : 0.35) : 0,
      solar_configured: solarActive,
      solar_area_m2: solarArea,
      solar_heat_kwh: solarActive ? hotWater * 0.35 : 0,
      solar_share: solarActive && hotWater > 0 ? 0.35 : 0,
      solar_summer_share: solarActive ? 0.55 : 0,
      solar_winter_share: solarActive ? 0.12 : 0,
      solar_summer_high: false,
      solar_savings_eur: 0,
      boiler_heat_kwh: hotWater * (solarActive ? 0.45 : 0.65),
      summer_share: hotWater > 0 ? (solarActive ? 0.4 : 0.55) : 0,
      winter_share: hotWater > 0 ? 0.15 : 0,
      savings_eur: 0,
      boiler_useful_kwh: fuelInfo.usefulKwh,
      useful_heat_kwh: fuelInfo.usefulKwh,
      annual_fuel_quantity: fuelInfo.annualQuantity,
      annual_fuel_kwh: fuelInfo.fuelKwh,
      annual_efficiency: fuelInfo.annualEfficiency,
      dhw_share_of_useful: fuelInfo.dhwShare,
      heating_kwh: fuelInfo.heatingKwh,
      quantity_unit: fuelInfo.unit,
      quantity_unit_label: fuelInfo.unitLabel,
      summer_fuel_quantity: fuelInfo.summerQuantity,
      summer_fuel_dhw_units: fuelInfo.summerDhwUnits,
      summer_fuel_dhw_kwh: fuelInfo.summerDhwKwh,
      dhw_demand_source: fuelInfo.demandSource,
      plausibility_warning: fuelInfo.plausibilityWarning,
      heating_includes_hot_water: fuelInfo.heatingIncludesHotWater,
      fuel_saved_pct: hotWater > 0 ? 0.2 : 0,
      storage_kind: storageKind,
      buffer_mode: bufferActive,
      buffer_volume_l: bufferActive ? bufferVolume : 0,
      buffer_capacity_kwh: bufferWwKwh + bufferHeatingKwh,
      buffer_ww_capacity_kwh: bufferWwKwh,
      buffer_heating_capacity_kwh: bufferHeatingKwh,
      buffer_heating_enabled: bufferHeating,
      buffer_loss_kwh_day: bufferLossDay,
      buffer_loss_kwh: bufferLossDay * 365,
      pv_heat_dhw_kwh: hotWater * (solarActive ? 0.2 : 0.35),
      pv_heat_heating_kwh: demoHeatPv,
      pv_heat_total_kwh: hotWater * (solarActive ? 0.2 : 0.35) + demoHeatPv,
      heating_demand_kwh: bufferHeating ? fuelInfo.heatingKwh : 0,
      heating_boiler_heat_kwh: bufferHeating
        ? Math.max(0, fuelInfo.heatingKwh * 0.88)
        : 0,
      buffer_warning: '',
    }
  }
  // Bestandsanlage im Demo-Modus: gleiche Struktur wie das Backend, damit die
  // Ergebniskarte und die UI-Smoke-Tests auch ohne API funktionieren.
  const existingCfg = energy.existing_pv || {}
  const existingPresent = Boolean(existingCfg.present && existingCfg.kind !== 'balcony' && Number(existingCfg.kwp) > 0)
  let existingPvResult = { present: false, pathways: [] }
  if (existingPresent) {
    const existingKwp = Math.max(0, Number(existingCfg.kwp) || 0)
    const installYear = Number(existingCfg.install_year) || (new Date().getFullYear() - 20)
    const age = Math.max(0, new Date().getFullYear() - installYear)
    const degradation = Math.max(0, Math.min(5, Number(existingCfg.degradation_pct ?? 0.5)))
    const factor = (1 - degradation / 100) ** age
    const oldYield = existingKwp * 950 * factor
    const sameArea = existingKwp * 0.21 / 0.12
    const fullFeed = existingCfg.operation === 'full_feed'
    const approvedFeedIn = Number(existingCfg.approved_feed_in_kw) > 0
      ? Number(existingCfg.approved_feed_in_kw)
      : existingKwp
    const approvedAssumed = !(Number(existingCfg.approved_feed_in_kw) > 0)
    const feedInLimit = Number(energy.feed_in_limit_kw) > 0
      ? Number(energy.feed_in_limit_kw)
      : null
    const feedInRate = Math.max(0, Number(energy.tariff?.feed_in_ct_kwh) || 0) / 100
    const revenueCt = Number(existingCfg.feed_in_revenue_unit) === 'eur_year'
      ? (Number(existingCfg.feed_in_revenue_eur_year) || 0) / Math.max(oldYield, 1) * 100
      : Number(existingCfg.feed_in_revenue_ct_kwh) || 0
    const area = Number(existingCfg.module_area_m2) > 0
      ? Number(existingCfg.module_area_m2)
      : existingKwp / 0.12
    const makePath = (key, subvariant, label, description, values) => {
      const curtailKwh = feedInLimit === null
        ? 0
        : Math.max(0, Math.round((values.pvKwp - feedInLimit) * 300))
      return {
        key,
        subvariant,
        label,
        description,
        pv_kwp: values.pvKwp,
        new_kwp: values.newKwp,
        existing_kwp: values.existingKwp,
        battery_kwh: values.batteryKwh,
        annual_kwh: values.annualKwh,
        autarky: values.autarky,
        self_consumption: values.selfConsumption,
        annual_savings_eur: Math.round(values.savings),
        capex_eur: Math.round(values.capex),
        capex_net_eur: Math.round(values.capex),
        npv_eur: Math.round(values.npv),
        payback_years: values.payback,
        feed_in_limit_kw: feedInLimit,
        curtailed_by_feed_in_limit_kwh: curtailKwh,
        curtailment_loss_eur: Math.round(curtailKwh * feedInRate),
        grid_approval_required: key === 'extend' || key === 'repower',
        inverter_replacement: key === 'continue' || key === 'extend'
          ? {
              age_years: age,
              year: 1,
              cost_eur: Math.round(existingKwp * 250),
              immediate: true,
            }
          : null,
        feed_in: {
          full_feed: fullFeed,
          tariff_ct_kwh: revenueCt || null,
          annual_revenue_eur: Math.round(oldYield * revenueCt / 100),
          until_year: existingCfg.feed_in_until_year ?? null,
          standard_feed_in_ct_kwh: Number(energy.tariff?.feed_in_ct_kwh) || 8,
          unit: existingCfg.feed_in_revenue_unit || 'ct_kwh',
        },
        pv_only: {
          capex_eur: Math.round(values.capex),
          capex_net_eur: Math.round(values.capex),
          annual_savings_eur: Math.round(values.savings),
          npv_eur: Math.round(values.npv),
          payback_years: values.payback,
        },
        total_package: {
          capex_eur: Math.round(values.capex + mobility.extraCost),
          capex_net_eur: Math.round(values.capex + mobility.extraCost),
          annual_savings_eur: Math.round(values.savings + mobility.savings),
          npv_eur: Math.round(values.npv + mobility.savings * 12),
          payback_years: values.payback,
          mobility_savings_eur: Math.round(mobility.savings),
          ev_extra_cost_eur: mobility.extraCost,
        },
        notes: ['Demo: Die Bestandsanlage ist nur grob geschätzt.'],
        warnings: key === 'extend' || key === 'repower'
          ? ['Mehr Leistung nur mit Zustimmung des Netzbetreibers: Vor dem Bau neu beantragen. Ohne Genehmigung nicht mehr einspeisen als bisher genehmigt.']
          : [],
        is_recommended: false,
      }
    }
    const fullFeedPath = makePath(
      'continue', 'full_feed', 'Weiterbetreiben – Volleinspeisung',
      'Die Altanlage speist weiter voll ein; der Erlös läuft bis zum eingegebenen Jahr.',
      {
        pvKwp: existingKwp, newKwp: 0, existingKwp, batteryKwh: 0,
        annualKwh: oldYield, autarky: 0, selfConsumption: 0,
        savings: oldYield * revenueCt / 100, capex: 0,
        npv: oldYield * revenueCt / 100 * 12, payback: 0,
      },
    )
    const surplusPath = makePath(
      'continue', 'surplus', 'Weiterbetreiben – Eigenverbrauch',
      'Die Altanlage wird auf Eigenverbrauch umgebaut; der Rest wird eingespeist.',
      {
        pvKwp: existingKwp, newKwp: 0, existingKwp, batteryKwh: 2.5,
        annualKwh: oldYield, autarky: 0.52, selfConsumption: 0.48,
        savings: oldYield * 0.28, capex: 300 + 2.5 * 500,
        npv: oldYield * 0.28 * 11 - 1550, payback: 7.5,
      },
    )
    const extendPath = makePath(
      'extend', 'surplus', 'Erweitern',
      'Neue Module kommen zur Altanlage dazu; die Altanlage bleibt als Erzeugung.',
      {
        pvKwp: existingKwp + 1.5, newKwp: 1.5, existingKwp, batteryKwh: 5,
        annualKwh: oldYield + 1.5 * 950, autarky: 0.64, selfConsumption: 0.5,
        savings: oldYield * 0.28 + 1.5 * 950 * 0.28,
        capex: 1.5 * 1400 + 1500 + 300 + 5 * 500,
        npv: 9000, payback: 9.1,
      },
    )
    const repowerPath = makePath(
      'repower', 'new', 'Erneuern (Repowering)',
      'Die Altanlage wird auf derselben Fläche durch heutige Module ersetzt.',
      {
        pvKwp: sameArea, newKwp: sameArea, existingKwp: 0, batteryKwh: 5,
        annualKwh: sameArea * 950, autarky: 0.72, selfConsumption: 0.42,
        savings: sameArea * 950 * 0.3,
        capex: sameArea * 1400 + 1500 + 5 * 500,
        npv: 6000, payback: 11.2,
      },
    )
    const allPaths = [fullFeedPath, surplusPath, extendPath, repowerPath]
    const goal = energy.goal?.primary
    const continueMain = goal === 'economics'
      ? [fullFeedPath, surplusPath].reduce((best, item) => (item.npv_eur > best.npv_eur ? item : best), fullFeedPath)
      : [fullFeedPath, surplusPath].reduce((best, item) => (item.autarky > best.autarky ? item : best), fullFeedPath)
    const recommend = goal === 'economics'
      ? allPaths.reduce((best, item) => (item.npv_eur > best.npv_eur ? item : best), allPaths[0])
      : allPaths.reduce((best, item) => (item.autarky > best.autarky ? item : best), allPaths[0])
    const continueRecord = recommend.key === 'continue' ? recommend : continueMain
    const pathwayCards = [
      { ...continueRecord, subvariants: [fullFeedPath, surplusPath] },
      extendPath,
      repowerPath,
    ]
    for (const item of pathwayCards) item.is_recommended = item.key === recommend.key
    existingPvResult = {
      present: true,
      kwp: existingKwp,
      install_year: installYear,
      age_years: age,
      degradation_pct: degradation,
      degradation_factor: Math.round(factor * 10000) / 10000,
      annual_kwh: Math.round(oldYield * 10) / 10,
      operation: existingCfg.operation || 'surplus',
      operation_label: fullFeed ? 'Volleinspeisung' : 'Überschusseinspeisung (Eigenverbrauch)',
      tilt: Number(existingCfg.tilt) || 30,
      azimuth: Number(existingCfg.azimuth) || 180,
      module_area_m2: Math.round(area * 10) / 10,
      area_estimated: !(Number(existingCfg.module_area_m2) > 0),
      same_area_kwp: Math.round(sameArea * 100) / 100,
      inverter_year: existingCfg.inverter_year || installYear,
      inverter_age_years: age,
      inverter_replacement_eur: Math.round(existingKwp * 250),
      approved_feed_in_kw: approvedFeedIn,
      approved_feed_in_assumed: approvedAssumed,
      feed_in_limit_kw: feedInLimit,
      grid_approval: {
        required: Boolean(extendPath || repowerPath),
        approved_feed_in_kw: approvedFeedIn,
        approved_assumed: approvedAssumed,
        max_total_kwp: Math.max(extendPath.pv_kwp, repowerPath.pv_kwp),
        message: 'Mehr Leistung nur mit Zustimmung des Netzbetreibers: Eine Erweiterung oder neue, größere Anlage musst du vor dem Bau neu beantragen. Ohne Genehmigung darfst du nicht mehr einspeisen als bisher genehmigt.',
        country_note: 'Österreich: Netzzugangsantrag beim Netzbetreiber stellen.',
      },
      feed_in: {
        full_feed: fullFeed,
        tariff_ct_kwh: revenueCt || null,
        annual_revenue_eur: Math.round(oldYield * revenueCt / 100),
        until_year: existingCfg.feed_in_until_year ?? null,
        standard_feed_in_ct_kwh: Number(energy.tariff?.feed_in_ct_kwh) || 8,
        unit: existingCfg.feed_in_revenue_unit || 'ct_kwh',
      },
      pathways: [
        { ...recommend, subvariants: [fullFeedPath, surplusPath] },
        extendPath,
        repowerPath,
      ].filter((item, index, list) => list.findIndex((entry) => entry.key === item.key) === index),
      recommendation: {
        pathway: recommend.key,
        subvariant: recommend.subvariant,
        label: recommend.label,
        reason: 'Demo-Schätzung für deine Bestandsanlage. Im Demo-Modus wird nicht gerechnet.',
        new_kwp: recommend.new_kwp,
        battery_kwh: recommend.battery_kwh,
        npv_eur: recommend.npv_eur,
      },
      checklist: [
        'Netzzugang/Anschluss vor dem Bau neu beantragen – der Netzbetreiber legt die Einspeiseleistung fest.',
        `Bisher genehmigte Einspeiseleistung ca. ${approvedFeedIn.toLocaleString('de-DE', { maximumFractionDigits: 1 })} kW${approvedAssumed ? ' (Annahme aus der Anlagenleistung)' : ''}.`,
        'Anmeldung beim Netzbetreiber bei Umbau oder Erweiterung.',
        'Zähler und Messkonzept prüfen lassen.',
        'Zustand der Module prüfen (Sichtprüfung, Hotspots).',
        'Wechselrichter-Alter prüfen.',
        'Dach-Zustand vor dem Repowering prüfen.',
      ],
      warnings: ['Demo: Die Bestandsanlage ist nur grob geschätzt.'],
    }
  }

  return {
    site_id: 'demo',
    run_id: 'demo',
    computed_at: new Date().toISOString(),
    compute_ms: 0,
    country: energy.country,
    currency: 'EUR',
    inputs: {
      load: {
        annual_kwh: summary.total, household_kwh: summary.household, ev_kwh: summary.ev,
        heat_pump_kwh: summary.heatPump, other_kwh: summary.other,
        hot_water_thermal_kwh: hotWater,
        heat_pump_heat_kwh: summary.heatPumpHeat,
        heat_pump_fuel: heatPumpFuel,
        winter_daily_kwh: Math.round(summary.total / 365 * 1.3 * 10) / 10,
        peak_load_kw: Math.max(2, Math.round(summary.total / 2500 * 10) / 10),
        night_share: 0.35, daytime_share: 0.65,
      },
      max_kwp: maxPv,
      max_battery_kwh: maxBat,
      pv_surfaces: [{
        surface_id: 'demo', name: 'Demo-Dach', kwp: maxPv, azimuth: 180, tilt: 35,
        annual_kwh_per_kwp: 950, annual_kwh_full: maxPv * 950, shadow_loss_pct: 0, is_assumption: true,
      }],
    },
    recommendation: {
      variant: chosen.key,
      label: chosen.label,
      pv_kwp: chosen.band.pv_kwp,
      battery_kwh: chosen.band.battery_kwh,
      autarky: chosen.band.autarky,
      reason: `Demo-Schätzung: ${chosen.pv_kwp} kWp PV und ${chosen.battery_kwh} kWh Speicher passen zu deinem Bedarf. Im Demo-Modus wird nicht gerechnet.`,
      existing_pv: existingPvResult.present ? existingPvResult.recommendation : null,
      existing_pv_text: existingPvResult.present
        ? `Zusätzlich zu deinen ${existingPvResult.kwp.toLocaleString('de-DE', { minimumFractionDigits: 1, maximumFractionDigits: 1 })} kWp Bestand: ${existingPvResult.recommendation.label} – ${existingPvResult.recommendation.reason}${
          ['extend', 'repower'].includes(existingPvResult.recommendation.pathway)
            ? ' Mehr Leistung als bisher nur nach neuer Genehmigung durch den Netzbetreiber.'
            : ''
        }`
        : null,
    },
    existing_pv: existingPvResult,
    feed_in_limit_kw: Number(energy.feed_in_limit_kw) > 0 ? Number(energy.feed_in_limit_kw) : null,
    grid_registration: {
      country: energy.country,
      existing_pv: existingPvResult.present,
      message: existingPvResult.present
        ? 'Erweiterung, Repowering oder Leistungserhöhung vor dem Bau beim Netzbetreiber beantragen. Die Einspeiseleistung legt der Netzbetreiber fest – ggf. mit Begrenzung.'
        : 'Anlage vor dem Bau beim Netzbetreiber anmelden; die Einspeiseleistung wird vom Netzbetreiber festgelegt (ggf. Begrenzung).',
      country_note: energy.country === 'DE'
        ? 'Deutschland: Anmeldung beim Netzbetreiber und im Marktstammdatenregister.'
        : 'Österreich: Netzzugangsantrag beim Netzbetreiber stellen.',
    },
    checklist: existingPvResult.present
      ? existingPvResult.checklist
      : [
          'Anlage vor dem Bau beim Netzbetreiber anmelden; die Einspeiseleistung wird vom Netzbetreiber festgelegt (ggf. Begrenzung).',
          energy.country === 'DE'
            ? 'Deutschland: Anmeldung beim Netzbetreiber und im Marktstammdatenregister.'
            : 'Österreich: Netzzugangsantrag beim Netzbetreiber stellen.',
        ],
    curtailment: {
      feed_in_limit_kw: Number(energy.feed_in_limit_kw) > 0 ? Number(energy.feed_in_limit_kw) : null,
      curtailed_kwh: Number(energy.feed_in_limit_kw) > 0 ? Math.round(Math.max(0, maxPv - Number(energy.feed_in_limit_kw)) * 300) : 0,
      loss_eur: 0,
    },
    variants,
    curves: [0, baseBat, maxBat].filter((value, index, list) => list.indexOf(value) === index).map((battery) => ({
      battery_kwh: battery,
      points: Array.from({ length: 9 }, (_, index) => ({
        pv_kwp: Math.round(maxPv * index / 8 * 2) / 2,
        autarky: Math.min(0.95, 0.2 + battery / 20 + index / 9 * 0.45),
        self_consumption: Math.max(0.25, 0.75 - index / 9 * 0.35),
        npv_eur: 0,
      })),
    })),
    monthly,
    hot_water: chosen.hot_water,
    heat_pump_fuel: heatPumpFuel,
    mobility: { ...mobility, pv_share: 0.55 },
    ev_pv_share: 0.55,
    economics: {
      pv_only: chosen.pv_only,
      total_package: chosen.total_package,
      notes: [
        'Demo: Sicht (a) PV-Anlage allein, Sicht (b) Gesamtpaket mit E-Auto-Umstieg.',
        'Die Anschaffung des E-Autos ist in Sicht (b) nicht enthalten, außer du trägst einen Mehrpreis ein.',
      ],
    },
    backup: {
      scope: 'whole_home', hours_selected: energy.goal.backup_hours,
      hours_12: { hours: 12, winter_daily_kwh: Math.round(summary.total / 365 * 1.3 * 10) / 10, energy_need_kwh: 12, nominal_battery_kwh: 12.5, usable_ratio: 0.9 },
      hours_24: { hours: 24, winter_daily_kwh: Math.round(summary.total / 365 * 1.3 * 10) / 10, energy_need_kwh: 24, nominal_battery_kwh: 22.5, usable_ratio: 0.9 },
      selected: { hours: energy.goal.backup_hours, winter_daily_kwh: Math.round(summary.total / 365 * 1.3 * 10) / 10, energy_need_kwh: 12, nominal_battery_kwh: 12.5, usable_ratio: 0.9 },
      average_winter_day_kwh: Math.round(summary.total / 365 * 1.3 * 10) / 10,
      peak_load_kw: Math.max(2, Math.round(summary.total / 2500 * 10) / 10),
      recommended_inverter_backup_kw: Math.max(6, Math.round(summary.total / 2500 + 0.49)),
      phases: 3,
      notes: [
        'Demo: Ersatzstrom für die ganze Wohnung, nicht nur einzelne Notstromkreise.',
        'Dreiphasig planen; Schieflast und Anlaufströme von Wärmepumpe/Herd prüfen.',
        'Netztrennung und Umschalteinrichtung durch eine Elektrofachkraft.',
      ],
    },
    warnings: ['Demo-Modus: Die Werte sind nicht gerechnet und nur zur Orientierung.'],
    assumptions: [
      { key: 'demo', label: 'Demo', value: 'keine echte Simulation', unit: '', source: 'Demo-Modus', year: 2026 },
    ],
    sources: [],
    meta: {
      weather_source: 'Demo', weather_year: new Date().getFullYear(),
      weather_attribution: 'Demo-Modus', weather_fallback: true,
      assumption_south_35: true, grid_points: 0,
      disclaimer: 'Demo – keine echte Berechnung. Schätzung, ohne Gewähr.',
    },
  }
}

export function formatPercent(value, digits = 0) {
  return `${(Number(value) * 100).toLocaleString('de-DE', { maximumFractionDigits: digits })} %`
}

export function formatKwh(value, digits = 0) {
  return `${Number(value || 0).toLocaleString('de-DE', { maximumFractionDigits: digits })} kWh`
}

export function formatEur(value) {
  return `${Math.round(Number(value) || 0).toLocaleString('de-DE')} €`
}

import {
  MODULE_TECHS,
  clamp,
  deepClone,
  emptyGrid,
  emptyMonthly,
  normalizeGrid,
  normalizeMonthly,
  normalizeWeatherModel,
  todayKey,
  uid,
} from './utils.js'
import { MODULE_TEMPLATES, plannerFromSite } from './planner.js'
import { normalizeBattery, normalizeEnergy } from './planning.js'
import { normalizeChargePlan } from './chargePlan.js'
import { normalizeStringInputs } from './stringCheck.js'

function optionalNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? Math.max(0, number) : null
}

export function getModuleDefaults(site) {
  const defaults = site?.model?.module_defaults || {}
  const tech = MODULE_TECHS.some((m) => m.value === defaults.module_tech) ? defaults.module_tech : 'perc'
  const standard = MODULE_TECHS.find((m) => m.value === tech)
  return {
    module_tech: tech,
    temp_coeff_pct: Number(defaults.temp_coeff_pct ?? standard?.coeff ?? -0.35),
    install_year: defaults.install_year ?? null,
    mounting: defaults.mounting || 'open',
    tracking: defaults.tracking || 'fixed',
    dc_loss_pct: Number(defaults.dc_loss_pct ?? 1.5),
  }
}

export function defaultHorizon() {
  return Array.from({ length: 72 }, (_, i) => {
    const az = i * 5
    const east = 6.5 * Math.exp(-((az - 105) ** 2) / 2600)
    const west = 4.5 * Math.exp(-((az - 255) ** 2) / 2600)
    return Math.round(Math.max(0, 1.8 + east + west) * 10) / 10
  })
}

export function defaultShadingProfile() {
  return { mode: 'off', monthly: emptyMonthly(), grid: emptyGrid() }
}

export function defaultSnow() {
  return {
    model_enabled: true,
    manual: { active: false, coverage_pct: 100, until: 'manual', set_at: null },
  }
}

export function defaultMppt(site, index = 1, overrides = {}) {
  const moduleDefaults = getModuleDefaults(site)
  return {
    id: uid('mppt'),
    name: `MPPT ${index}`,
    tilt: 30,
    azimuth: 180,
    power_kwp: 5,
    module_tech: moduleDefaults.module_tech,
    temp_coeff_pct: moduleDefaults.temp_coeff_pct,
    install_year: moduleDefaults.install_year,
    mounting: moduleDefaults.mounting,
    mount_height_m: 0,
    tracking: moduleDefaults.tracking,
    dc_loss_pct: moduleDefaults.dc_loss_pct,
    gcr: 0,
    obstacles: [],
    shading_profile: defaultShadingProfile(),
    snow: defaultSnow(),
    ha_power_entity: null,
    victron_ref: null,
    local_pv_inputs: [],
    inputs: [],
    input_count: null,
    max_input_current_a: null,
    max_short_circuit_current_a: null,
    ...overrides,
  }
}

export function defaultInverter(index = 1, overrides = {}) {
  return {
    id: uid('inv'),
    name: `Wechselrichter ${index}`,
    ac_power_kw: 10,
    clip_max_pct: 120,
    standby_min_pct: 0.1,
    ac_loss_pct: 2.5,
    manual_factor: 1,
    max_dc_voltage_v: null,
    mppt_min_v: null,
    mppt_max_v: null,
    start_voltage_v: null,
    max_input_current_a: null,
    max_short_circuit_current_a: null,
    inputs_per_mppt: 2,
    template_id: null,
    ha_energy_today_entity: null,
    ha_power_entity: null,
    victron_ref: null,
    local_source: null,
    mppts: [],
    ...overrides,
  }
}

export function normalizeVictronRef(raw) {
  if (!raw || typeof raw !== 'object') return null
  const type = raw.type === 'pvinverter' ? 'pvinverter' : raw.type === 'solarcharger' ? 'solarcharger' : null
  if (!type) return null
  const instance = Number(raw.instance)
  if (!Number.isFinite(instance) || instance < 0) return null
  const tracker = raw.tracker === null || raw.tracker === undefined || raw.tracker === ''
    ? null
    : Math.max(0, Math.round(Number(raw.tracker)))
  return { type, instance: Math.round(instance), tracker: type === 'solarcharger' ? tracker : null }
}

export function normalizeStation(raw) {
  return {
    ghi_entity: String(raw?.ghi_entity || '').trim() || null,
    temperature_entity: String(raw?.temperature_entity || '').trim() || null,
  }
}

export function normalizeEos(raw) {
  const source = raw || {}
  const hours = Math.round(Number(source.horizon_hours) || 48)
  return {
    ha_sensor: source.ha_sensor !== false,
    push_enabled: Boolean(source.push_enabled),
    url: String(source.url || '').trim(),
    inverter_ids: Array.isArray(source.inverter_ids) ? source.inverter_ids.map(String) : [],
    horizon_hours: Math.max(6, Math.min(96, hours)),
  }
}

export function normalizeSources(raw) {
  const victron = raw?.victron || {}
  return {
    victron: {
      enabled: Boolean(victron.enabled),
      host: String(victron.host || ''),
      port: Math.max(1, Math.min(65535, Math.round(Number(victron.port) || 1883))),
      username: victron.username || null,
      password: victron.password || null,
      tls: Boolean(victron.tls),
    },
  }
}

/**
 * Leere Planungs-Anlage: ein Wechselrichter-Platzhalter, noch kein MPPT.
 * Damit kann jemand vor der Montage alles im Planer aufbauen.
 */
export function newPlanningSite({
  name = 'Neue Anlage',
  latitude = 48.3,
  longitude = 14.3,
  elevation = 300,
  timezone = 'Europe/Vienna',
} = {}) {
  return normalizeSite({
    id: 'site_planung',
    name,
    latitude,
    longitude,
    elevation,
    timezone,
    inverters: [
      {
        ...defaultInverter(1, { name: 'Wechselrichter (Platzhalter)', ac_power_kw: 10 }),
        mppts: [],
      },
    ],
    planner: {
      own_building: { osm_id: null, polygon: null },
      roof: { type: 'gable', ridge_azimuth: 90, pitch_deg: 35, eave_height_m: 3.5 },
      surfaces: [],
      module_types: deepClone(MODULE_TEMPLATES),
      neighbors: [],
    },
  })
}

function normalizeObstacles(raw) {
  if (!Array.isArray(raw)) return []
  return raw
    .filter(Boolean)
    .map((o) => {
      const obstacle = {
        az_from: clamp(o.az_from ?? 0, 0, 360),
        az_to: clamp(o.az_to ?? 0, 0, 360),
        height: clamp(o.height ?? 0, 0, 90),
      }
      // source/osm_id nur übernehmen, wenn sie wirklich vorhanden sind.
      // So bleiben alte, rein manuelle Hindernisse unverändert (und die
      // bestehenden UI-Tests sehen weiterhin genau drei Felder).
      if (o.source === 'osm' || o.source === 'manual' || o.source === 'messung') obstacle.source = o.source
      if (o.osm_id !== null && o.osm_id !== undefined && o.osm_id !== '') {
        obstacle.osm_id = String(o.osm_id)
      }
      return obstacle
    })
}

export function normalizeSnow(raw) {
  return {
    model_enabled: raw?.model_enabled !== false,
    manual: {
      active: Boolean(raw?.manual?.active),
      coverage_pct: clamp(raw?.manual?.coverage_pct ?? 100, 0, 100),
      until: ['manual', 'tomorrow', 'thaw'].includes(raw?.manual?.until) ? raw.manual.until : 'manual',
      set_at: raw?.manual?.set_at || null,
    },
  }
}

export function normalizeMppt(raw, fallbackSite) {
  const defaults = getModuleDefaults(fallbackSite)
  const source = raw || {}
  const tech = MODULE_TECHS.some((m) => m.value === source.module_tech) ? source.module_tech : defaults.module_tech
  const defaultCoeff = MODULE_TECHS.find((m) => m.value === tech)?.coeff ?? -0.35
  return {
    id: source.id || uid('mppt'),
    name: source.name || 'MPPT',
    tilt: clamp(source.tilt ?? 30, 0, 90),
    azimuth: ((Number(source.azimuth ?? 180) % 360) + 360) % 360,
    power_kwp: Math.max(0, Number(source.power_kwp ?? 0)),
    module_tech: tech,
    temp_coeff_pct: Number(source.temp_coeff_pct ?? defaultCoeff),
    install_year: source.install_year === null || source.install_year === undefined || source.install_year === ''
      ? null
      : Math.round(clamp(source.install_year, 1980, 2100)),
    mounting: ['open', 'mix', 'insulated'].includes(source.mounting) ? source.mounting : 'open',
    mount_height_m: Math.max(0, Number(source.mount_height_m ?? 0)),
    tracking: ['fixed', 'single_axis', 'dual_axis'].includes(source.tracking) ? source.tracking : 'fixed',
    dc_loss_pct: clamp(source.dc_loss_pct ?? 1.5, 0, 20),
    gcr: clamp(source.gcr ?? 0, 0, 1),
    obstacles: normalizeObstacles(source.obstacles),
    shading_profile: {
      mode: ['off', 'monthly', 'grid'].includes(source.shading_profile?.mode)
        ? source.shading_profile.mode
        : 'off',
      monthly: normalizeMonthly(source.shading_profile?.monthly),
      grid: normalizeGrid(source.shading_profile?.grid),
    },
    snow: normalizeSnow(source.snow),
    ha_power_entity: source.ha_power_entity || null,
    victron_ref: normalizeVictronRef(source.victron_ref),
    local_pv_inputs: normalizeLocalPvInputs(source.local_pv_inputs),
    // Alte Configs mit ``strings`` werden hier zu Anschlüssen migriert.
    inputs: normalizeStringInputs(source),
    input_count: source.input_count === null || source.input_count === undefined || source.input_count === ''
      ? null
      : Math.round(clamp(source.input_count, 1, 8)),
    max_input_current_a: optionalNumber(source.max_input_current_a),
    max_short_circuit_current_a: optionalNumber(source.max_short_circuit_current_a),
  }
}

export const LOCAL_SOURCE_KINDS = [
  { value: 'fronius', label: 'Fronius (Solar API, nur IP)' },
  { value: 'deye_solarman', label: 'Deye 3-phasig (Solarman-Stick)' },
  { value: 'sma_modbus', label: 'SMA (Modbus TCP)' },
  { value: 'huawei_modbus', label: 'Huawei SUN2000 (Modbus TCP)' },
]

/** PV-Eingänge, die eine Quelle einzeln liefert (für die Zuordnung je MPPT). */
export const LOCAL_SOURCE_PV_INPUTS = { deye_solarman: 4, sma_modbus: 2, huawei_modbus: 4 }
/** Standard-Unit-ID (Modbus-Slave) je Quelle. */
export const LOCAL_SOURCE_DEFAULT_UNIT = { deye_solarman: 1, sma_modbus: 3, huawei_modbus: 1 }

/** Direkt gelesener Wechselrichter (ohne Home Assistant) oder null. */
export function normalizeLocalSource(raw) {
  if (!raw || !LOCAL_SOURCE_KINDS.some((k) => k.value === raw.kind)) return null
  const host = String(raw.host || '').trim().replace(/^https?:\/\//i, '').replace(/\/+$/, '')
  const num = (v, lo, hi) => {
    const n = Number(v)
    return v === null || v === undefined || v === '' || !Number.isFinite(n) ? null : Math.round(Math.max(lo, Math.min(hi, n)))
  }
  return {
    kind: raw.kind,
    host,
    port: num(raw.port, 1, 65535),
    logger_serial: num(raw.logger_serial, 1, 4294967295),
    modbus_slave: num(raw.modbus_slave, 0, 247) ?? 1,
  }
}

export function normalizeLocalPvInputs(raw) {
  if (!Array.isArray(raw)) return []
  return [...new Set(raw.map((v) => Math.round(Number(v))).filter((v) => v >= 1 && v <= 4))].sort()
}

export function normalizeInverter(raw, fallbackSite, index = 1) {
  const source = raw || {}
  const inverter = {
    id: source.id || uid('inv'),
    name: source.name || `Wechselrichter ${index}`,
    ac_power_kw: Math.max(0, Number(source.ac_power_kw ?? 10)),
    clip_max_pct: Math.max(0, Number(source.clip_max_pct ?? 120)),
    standby_min_pct: clamp(source.standby_min_pct ?? 0.1, 0, 100),
    ac_loss_pct: clamp(source.ac_loss_pct ?? 2.5, 0, 30),
    manual_factor: clamp(source.manual_factor ?? 1, 0, 2),
    max_dc_voltage_v: optionalNumber(source.max_dc_voltage_v),
    mppt_min_v: optionalNumber(source.mppt_min_v),
    mppt_max_v: optionalNumber(source.mppt_max_v),
    start_voltage_v: optionalNumber(source.start_voltage_v),
    max_input_current_a: optionalNumber(source.max_input_current_a),
    max_short_circuit_current_a: optionalNumber(source.max_short_circuit_current_a),
    inputs_per_mppt: Math.round(clamp(source.inputs_per_mppt ?? 2, 1, 8)),
    template_id: source.template_id ? String(source.template_id) : null,
    ha_energy_today_entity: source.ha_energy_today_entity || null,
    ha_power_entity: source.ha_power_entity || null,
    victron_ref: normalizeVictronRef(source.victron_ref),
    local_source: normalizeLocalSource(source.local_source),
    mppts: [],
  }
  // An explicitly empty list is a valid planning state (placeholder inverter
  // before the first MPPT is created from a planner surface).
  const mppts = Array.isArray(source.mppts)
    ? source.mppts
    : [defaultMppt(fallbackSite, 1)]
  inverter.mppts = mppts.map((m) => normalizeMppt(m, fallbackSite))
  return inverter
}

export function normalizeSite(raw) {
  const source = raw?.site && !raw.id ? raw.site : raw || {}
  const site = {
    id: source.id || 'site_solarsicht',
    name: source.name || 'Meine Anlage',
    latitude: Number(source.latitude ?? 48.31),
    longitude: Number(source.longitude ?? 14.29),
    elevation: Number(source.elevation ?? 312),
    timezone: source.timezone || 'Europe/Vienna',
    design_min_temp_c: Number(source.design_min_temp_c ?? -20),
    cold_sunny_cell_temp_c: Number(source.cold_sunny_cell_temp_c ?? 0),
    design_max_cell_temp_c: Number(source.design_max_cell_temp_c ?? 70),
    horizon: Array.from({ length: 72 }, (_, i) => clamp(source.horizon?.[i] ?? 0, 0, 90)),
    obstacles: normalizeObstacles(source.obstacles),
    model: {
      diffuse_model: source.model?.diffuse_model === 'hay_davies' ? 'hay_davies' : 'perez',
      albedo: clamp(source.model?.albedo ?? 0.15, 0, 1),
      snow_albedo_enabled: source.model?.snow_albedo_enabled !== false,
      snow_albedo_min_tilt: clamp(source.model?.snow_albedo_min_tilt ?? 60, 0, 90),
      snow_slide: clamp(source.model?.snow_slide ?? 0.3, 0, 1),
      fog_detection: source.model?.fog_detection !== false,
      reflection_losses: source.model?.reflection_losses !== false,
      bias_learning: source.model?.bias_learning === true,
      weather_model: normalizeWeatherModel(source.model?.weather_model),
      module_defaults: getModuleDefaults(source),
      comparison_source_name: source.model?.comparison_source_name || 'Referenz-API',
      comparison_source_url: source.model?.comparison_source_url || '',
    },
    inverters: [],
    sources: normalizeSources(source.sources),
    station: normalizeStation(source.station),
    energy: source.energy ? normalizeEnergy(source.energy, source.energy.country || 'AT') : null,
    battery: source.battery ? normalizeBattery(source.battery) : null,
    charge_plan: normalizeChargePlan(source.charge_plan),
    eos: normalizeEos(source.eos),
    status: source.status || 'active',
    created_at: source.created_at || new Date().toISOString(),
    updated_at: source.updated_at || new Date().toISOString(),
  }
  const inverters = Array.isArray(source.inverters) && source.inverters.length
    ? source.inverters
    : [defaultInverter(1)]
  site.inverters = inverters.map((inv, idx) => normalizeInverter(inv, site, idx + 1))
  site.planner = plannerFromSite({ planner: source.planner, inverters: site.inverters })
  return site
}

export function findVictronRef(site, type, instance, tracker = null) {
  const wanted = normalizeVictronRef({ type, instance, tracker })
  if (!wanted) return null
  for (const inverter of site?.inverters || []) {
    for (const mppt of inverter.mppts || []) {
      const ref = normalizeVictronRef(mppt.victron_ref)
      if (!ref) continue
      if (ref.type === wanted.type && ref.instance === wanted.instance
        && (ref.tracker ?? null) === (wanted.tracker ?? null)) return ref
    }
  }
  return null
}

export function flattenMppts(site) {
  if (!site) return []
  return site.inverters.flatMap((inverter) =>
    inverter.mppts.map((mppt) => ({
      ...mppt,
      inverter_id: inverter.id,
      inverter_name: inverter.name,
    })),
  )
}

export function siteKwp(site) {
  return flattenMppts(site).reduce((sum, m) => sum + Number(m.power_kwp || 0), 0)
}

export function inverterKwp(inverter) {
  return (inverter?.mppts || []).reduce((sum, m) => sum + Number(m.power_kwp || 0), 0)
}

export function sectionReset(section, site) {
  if (section === 'location') {
    return {
      latitude: 48.31,
      longitude: 14.29,
      elevation: 312,
      timezone: 'Europe/Vienna',
    }
  }
  if (section === 'inverters') {
    const nextSite = deepClone(site)
    const inv = defaultInverter(1)
    const mppt = defaultMppt(nextSite, 1, { name: 'Dachfläche', power_kwp: 8 })
    inv.mppts = [normalizeMppt(mppt, nextSite)]
    return { inverters: [inv] }
  }
  if (section === 'shading') {
    return { profile: defaultShadingProfile(), obstacles: [] }
  }
  if (section === 'horizon') {
    return { horizon: defaultHorizon(), obstacles: [] }
  }
  if (section === 'snow') {
    return { snow_slide: 0.3 }
  }
  if (section === 'modules') {
    return {
      module_defaults: {
        module_tech: 'perc',
        temp_coeff_pct: -0.35,
        install_year: null,
        mounting: 'open',
        tracking: 'fixed',
        dc_loss_pct: 1.5,
      },
    }
  }
  if (section === 'losses') {
    return {
      diffuse_model: 'perez',
      albedo: 0.15,
      snow_albedo_enabled: true,
      snow_albedo_min_tilt: 60,
      weather_model: 'best_match',
      fog_detection: true,
      snow_slide: 0.3,
    }
  }
  return {}
}

export function ensureUniqueIds(site) {
  const siteNext = deepClone(site)
  const seen = new Set()
  for (const inverter of siteNext.inverters) {
    if (!inverter.id || seen.has(inverter.id)) inverter.id = uid('inv')
    seen.add(inverter.id)
    for (const mppt of inverter.mppts) {
      if (!mppt.id || seen.has(mppt.id)) mppt.id = uid('mppt')
      seen.add(mppt.id)
    }
  }
  return siteNext
}

export function selectedDayForecast(forecast, date) {
  if (!forecast) return { daily: null, values: [], strings: [], inverters: [] }
  const daily = forecast.daily?.find((d) => d.date === date) || null
  const values = forecast.values?.filter((v) => String(v.timestamp).slice(0, 10) === date) || []
  const strings = forecast.strings?.filter((s) => String(s.timestamp).slice(0, 10) === date) || []
  const inverters = forecast.inverters?.filter((s) => String(s.timestamp).slice(0, 10) === date) || []
  return { daily, values, strings, inverters }
}

export function dateTodayInForecast(forecast) {
  const today = todayKey()
  if (forecast?.daily?.some((d) => d.date === today)) return today
  if (!forecast?.daily?.length) return today
  const sorted = [...forecast.daily].sort((a, b) => String(a.date).localeCompare(String(b.date)))
  return sorted[Math.min(7, sorted.length - 1)]?.date || today
}

/**
 * Erzeugt einen realistischen Demo-Datensatz für SolarSicht.
 * Aufruf: npm run mock
 *
 * Es entstehen 15 Tage × 96 Viertelstunden mit 3 Wechselrichtern und 6 MPPTs.
 * Die Daten sind deterministisch, damit Screenshots und Tests stabil bleiben.
 */
import fs from 'node:fs'
import path from 'node:path'
import zlib from 'node:zlib'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const OUT_FILE = path.resolve(__dirname, '../src/mock/data.json')
const TZ = 'Europe/Vienna'
const LAT = 48.31
const LON = 14.29
const ELEVATION = 312

const pad = (n) => String(n).padStart(2, '0')
const clamp = (v, min, max) => Math.min(max, Math.max(min, v))
const round = (v, digits = 1) => Math.round(v * 10 ** digits) / 10 ** digits
const dateKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const addDays = (date, days) => {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate())
  d.setDate(d.getDate() + days)
  return d
}

function tzOffsetHours(dateStr, timeZone = TZ) {
  const [y, m, d] = dateStr.split('-').map(Number)
  const probe = new Date(Date.UTC(y, m - 1, d, 12))
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone,
    timeZoneName: 'longOffset',
  }).formatToParts(probe)
  const name = parts.find((p) => p.type === 'timeZoneName')?.value || 'GMT+01:00'
  const match = name.match(/GMT([+-])(\d{1,2})(?::(\d{2}))?/)
  if (!match) return 1
  const sign = match[1] === '-' ? -1 : 1
  return sign * (Number(match[2]) + Number(match[3] || 0) / 60)
}

function timestamp(dateStr, minute, timeZone = TZ) {
  const offset = tzOffsetHours(dateStr, timeZone)
  const offsetAbs = Math.abs(offset)
  const [y, m, d] = dateStr.split('-').map(Number)
  const utc = new Date(Date.UTC(y, m - 1, d, 0, minute) - offset * 3_600_000)
  const localMinutes = ((utc.getUTCHours() + offset + 24) % 24) * 60 + utc.getUTCMinutes()
  const dayShift = Math.floor((utc.getUTCHours() + offset) / 24)
  const localDate = dateKey(new Date(y, m - 1, d + dayShift))
  const hh = Math.floor(localMinutes / 60)
  const mm = localMinutes % 60
  return `${localDate}T${pad(hh)}:${pad(mm)}:00${offset >= 0 ? '+' : '-'}${pad(Math.floor(offsetAbs))}:${pad(Math.round((offsetAbs % 1) * 60))}`
    .replace(`:${pad(Math.round((offsetAbs % 1) * 60))}`, offsetAbs % 1 ? `:${pad(Math.round((offsetAbs % 1) * 60))}` : ':00')
}

function solarPosition(dateStr, minute, lat = LAT, lon = LON) {
  const [y, m, d] = dateStr.split('-').map(Number)
  const doy = Math.floor((Date.UTC(y, m - 1, d) - Date.UTC(y, 0, 0)) / 86_400_000)
  const decl = (23.44 * Math.PI) / 180 * Math.sin((2 * Math.PI * (284 + doy)) / 365)
  const B = (2 * Math.PI * (doy - 1)) / 365
  const eot = 229.18 * (0.000075 + 0.001868 * Math.cos(B) - 0.032077 * Math.sin(B) - 0.014615 * Math.cos(2 * B) - 0.040849 * Math.sin(2 * B))
  const offset = tzOffsetHours(dateStr)
  const utcHours = minute / 60 - offset
  const solarTime = utcHours + lon / 15 + eot / 60
  const hourAngle = ((solarTime - 12) * 15 * Math.PI) / 180
  const latRad = (lat * Math.PI) / 180
  const sinElev = Math.sin(latRad) * Math.sin(decl) + Math.cos(latRad) * Math.cos(decl) * Math.cos(hourAngle)
  const elevation = Math.asin(clamp(sinElev, -1, 1))
  let azimuth = Math.atan2(
    Math.sin(hourAngle),
    Math.cos(hourAngle) * Math.sin(latRad) - Math.tan(decl) * Math.cos(latRad),
  )
  azimuth = ((azimuth * 180) / Math.PI + 180 + 360) % 360
  return {
    elevationDeg: (elevation * 180) / Math.PI,
    azimuthDeg: azimuth,
    sinElevation: Math.max(0, Math.sin(elevation)),
  }
}

function incidencePlane(elevationDeg, azimuthDeg, tilt, orientation) {
  const elev = (elevationDeg * Math.PI) / 180
  const az = (azimuthDeg * Math.PI) / 180
  const sun = [Math.sin(az) * Math.cos(elev), Math.cos(az) * Math.cos(elev), Math.sin(elev)]
  const tiltRad = (tilt * Math.PI) / 180
  const panelAz = (orientation * Math.PI) / 180
  const normal = [Math.sin(panelAz) * Math.sin(tiltRad), Math.cos(panelAz) * Math.sin(tiltRad), Math.cos(tiltRad)]
  return Math.max(0, sun[0] * normal[0] + sun[1] * normal[1] + sun[2] * normal[2])
}

function seededNoise(seed) {
  let x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453
  x -= Math.floor(x)
  return x
}

const MODULE_TECH = {
  perc: { label: 'PERC', coeff: -0.35 },
  mono_si: { label: 'Mono-Si', coeff: -0.4 },
  multi_si: { label: 'Multi-Si', coeff: -0.42 },
  topcon: { label: 'TOPCon', coeff: -0.3 },
  cdte: { label: 'CdTe', coeff: -0.25 },
}

const MOCK_MODULE = {
  id: 'module_austa_410',
  name: 'Austa AU410-27V-MH',
  wp: 410,
  width_m: 1.134,
  height_m: 1.722,
  voc_v: 37.45,
  vmp_v: 31.46,
  isc_a: 13.85,
  imp_a: 13.04,
  tc_voc_pct_per_k: -0.28,
  tc_isc_pct_per_k: 0.05,
  tc_pmax_pct_per_k: -0.35,
  max_system_voltage_v: 1500,
}

function mockInputs(sizes, prefix = 'mock') {
  return sizes.map((modules, index) => ({
    id: `${prefix}_in_${index + 1}`,
    module_type: { ...MOCK_MODULE },
    modules,
    surface_id: null,
  }))
}

const invertersBase = [
  {
    id: 'inv_dach',
    name: 'Wechselrichter Dach',
    ac_power_kw: 20,
    clip_max_pct: 120,
    standby_min_pct: 0.1,
    ac_loss_pct: 2.5,
    manual_factor: 1,
    inputs_per_mppt: 2,
    template_id: null,
    ha_energy_today_entity: 'sensor.solarsicht_wr_dach_energie_heute',
    ha_power_entity: 'sensor.solarsicht_wr_dach_leistung',
  },
  {
    id: 'inv_fassade',
    name: 'Wechselrichter Fassade',
    ac_power_kw: 12,
    clip_max_pct: 120,
    standby_min_pct: 0.1,
    ac_loss_pct: 2.8,
    manual_factor: 1,
    inputs_per_mppt: 2,
    template_id: null,
    ha_energy_today_entity: 'sensor.solarsicht_wr_fassade_energie_heute',
    ha_power_entity: 'sensor.solarsicht_wr_fassade_leistung',
  },
  {
    id: 'inv_ost',
    name: 'Wechselrichter Ost',
    ac_power_kw: 12,
    clip_max_pct: 120,
    standby_min_pct: 0.1,
    ac_loss_pct: 3,
    manual_factor: 1,
    inputs_per_mppt: 2,
    template_id: null,
    ha_energy_today_entity: 'sensor.solarsicht_wr_ost_energie_heute',
    ha_power_entity: 'sensor.solarsicht_wr_ost_leistung',
  },
]

function winterGrid() {
  const grid = Array.from({ length: 12 }, () => Array(24).fill(0))
  for (const month of [10, 11, 0, 1]) {
    for (let h = 12; h <= 16; h += 1) grid[month][h] = h === 12 ? 25 : 50
  }
  return grid
}

const mpptsBase = [
  {
    id: 'mppt_ost_dach',
    inverter_id: 'inv_dach',
    name: 'Ost-Dach',
    tilt: 36,
    azimuth: 90,
    power_kwp: 11.48,
    module_tech: 'perc',
    temp_coeff_pct: -0.35,
    install_year: 2022,
    mounting: 'open',
    mount_height_m: 8,
    tracking: 'fixed',
    dc_loss_pct: 1.5,
    gcr: 0.35,
    obstacles: [],
    shading_profile: { mode: 'off', monthly: Array(12).fill(0), grid: Array.from({ length: 12 }, () => Array(24).fill(0)) },
    snow: { model_enabled: true, manual: { active: false, coverage_pct: 100, until: 'manual', set_at: null } },
    ha_power_entity: 'sensor.solarsicht_mppt_ost_dach_leistung',
  },
  {
    id: 'mppt_west_dach',
    inverter_id: 'inv_dach',
    name: 'West-Dach',
    tilt: 36,
    azimuth: 270,
    power_kwp: 11.48,
    module_tech: 'perc',
    temp_coeff_pct: -0.35,
    install_year: 2022,
    mounting: 'open',
    mount_height_m: 8,
    tracking: 'fixed',
    dc_loss_pct: 1.5,
    gcr: 0.35,
    obstacles: [],
    shading_profile: { mode: 'off', monthly: Array(12).fill(0), grid: Array.from({ length: 12 }, () => Array(24).fill(0)) },
    snow: { model_enabled: true, manual: { active: false, coverage_pct: 100, until: 'manual', set_at: null } },
    ha_power_entity: 'sensor.solarsicht_mppt_west_dach_leistung',
  },
  {
    id: 'mppt_sued_fassade',
    inverter_id: 'inv_fassade',
    name: 'Süd-Fassade',
    tilt: 90,
    azimuth: 180,
    power_kwp: 5.74,
    module_tech: 'topcon',
    temp_coeff_pct: -0.3,
    install_year: 2024,
    mounting: 'insulated',
    mount_height_m: 2,
    tracking: 'fixed',
    dc_loss_pct: 2,
    gcr: 0,
    obstacles: [],
    shading_profile: { mode: 'off', monthly: Array(12).fill(0), grid: Array.from({ length: 12 }, () => Array(24).fill(0)) },
    snow: { model_enabled: true, manual: { active: false, coverage_pct: 100, until: 'manual', set_at: null } },
    ha_power_entity: 'sensor.solarsicht_mppt_sued_fassade_leistung',
  },
  {
    id: 'mppt_west_fassade',
    inverter_id: 'inv_fassade',
    name: 'West-Fassade',
    tilt: 90,
    azimuth: 270,
    power_kwp: 3.28,
    module_tech: 'topcon',
    temp_coeff_pct: -0.3,
    install_year: 2024,
    mounting: 'insulated',
    mount_height_m: 2,
    tracking: 'fixed',
    dc_loss_pct: 2,
    gcr: 0,
    obstacles: [],
    shading_profile: { mode: 'grid', monthly: Array(12).fill(0), grid: winterGrid() },
    snow: { model_enabled: true, manual: { active: false, coverage_pct: 100, until: 'manual', set_at: null } },
    ha_power_entity: 'sensor.solarsicht_mppt_west_fassade_leistung',
  },
  {
    id: 'mppt_sued_fassade_2',
    inverter_id: 'inv_ost',
    name: 'Süd-Fassade 2',
    tilt: 90,
    azimuth: 180,
    power_kwp: 6.97,
    module_tech: 'mono_si',
    temp_coeff_pct: -0.4,
    install_year: 2020,
    mounting: 'insulated',
    mount_height_m: 2,
    tracking: 'fixed',
    dc_loss_pct: 2.2,
    gcr: 0,
    obstacles: [],
    shading_profile: { mode: 'off', monthly: Array(12).fill(0), grid: Array.from({ length: 12 }, () => Array(24).fill(0)) },
    snow: { model_enabled: true, manual: { active: false, coverage_pct: 100, until: 'manual', set_at: null } },
    ha_power_entity: 'sensor.solarsicht_mppt_sued_fassade_2_leistung',
  },
  {
    id: 'mppt_ost_fassade',
    inverter_id: 'inv_ost',
    name: 'Ost-Fassade',
    tilt: 90,
    azimuth: 90,
    power_kwp: 5.33,
    module_tech: 'mono_si',
    temp_coeff_pct: -0.4,
    install_year: 2020,
    mounting: 'insulated',
    mount_height_m: 2,
    tracking: 'fixed',
    dc_loss_pct: 2.2,
    gcr: 0,
    obstacles: [{ az_from: 62, az_to: 124, height: 38 }],
    shading_profile: {
      mode: 'monthly',
      monthly: [68, 62, 44, 22, 8, 0, 0, 0, 6, 24, 54, 72],
      grid: Array.from({ length: 12 }, () => Array(24).fill(0)),
    },
    snow: { model_enabled: true, manual: { active: false, coverage_pct: 100, until: 'manual', set_at: null } },
    ha_power_entity: 'sensor.solarsicht_mppt_ost_fassade_leistung',
  },
]

const MOCK_INPUT_SIZES = {
  mppt_ost_dach: [14, 14],
  mppt_west_dach: [14, 14],
  mppt_sued_fassade: [14],
  mppt_west_fassade: [8],
  mppt_sued_fassade_2: [17],
  mppt_ost_fassade: [13],
}
for (const mppt of mpptsBase) {
  const sizes = MOCK_INPUT_SIZES[mppt.id] || []
  mppt.inputs = mockInputs(sizes, mppt.id)
  mppt.input_count = Math.max(1, sizes.length)
}

function makeHorizon() {
  return Array.from({ length: 72 }, (_, i) => {
    const az = i * 5
    // Sanfte Hügel im Osten und Westen, flach im Süden – als Beispielgelände.
    let h = 2.2
    h += 5.5 * Math.exp(-((az - 70) ** 2) / 2500)
    h += 7.2 * Math.exp(-((az - 110) ** 2) / 3200)
    h += 4.4 * Math.exp(-((az - 255) ** 2) / 2900)
    h += 1.5 * Math.sin((az / 360) * Math.PI * 4)
    return round(Math.max(0, h), 1)
  })
}

const baseToday = new Date(2026, 10, 26) // 26.11.2026
const weatherDays = [
  { code: 3, cloud: 0.44, tMin: 2, tMax: 8, precip: 0, wind: 2.2, humidity: 78, snowCm: 0, actual: 0.94 },
  { code: 61, cloud: 0.74, tMin: 3, tMax: 7, precip: 6.4, wind: 3.6, humidity: 88, snowCm: 0, actual: 0.77 },
  { code: 2, cloud: 0.28, tMin: 1, tMax: 9, precip: 0, wind: 1.8, humidity: 71, snowCm: 0, actual: 1.03 },
  { code: 0, cloud: 0.06, tMin: -1, tMax: 7, precip: 0, wind: 1.4, humidity: 63, snowCm: 0, actual: 0.99 },
  { code: 71, cloud: 0.67, tMin: -2, tMax: 2, precip: 5.8, wind: 3.1, humidity: 90, snowCm: 7, actual: 0.54 },
  { code: 3, cloud: 0.55, tMin: 0, tMax: 5, precip: 0.4, wind: 2.7, humidity: 84, snowCm: 2, actual: 0.89 },
  { code: 51, cloud: 0.62, tMin: 2, tMax: 6, precip: 1.2, wind: 2.1, humidity: 91, snowCm: 0, actual: 0.86 },
  { code: 2, cloud: 0.34, tMin: 3, tMax: 9, precip: 0, wind: 2.5, humidity: 74, snowCm: 0, actual: 0.96 },
  { code: 71, cloud: 0.7, tMin: -1, tMax: 3, precip: 5.1, wind: 3.8, humidity: 92, snowCm: 6, actual: null },
  { code: 3, cloud: 0.58, tMin: 0, tMax: 4, precip: 0.8, wind: 3.2, humidity: 86, snowCm: 1, actual: null },
  { code: 2, cloud: 0.32, tMin: 2, tMax: 8, precip: 0, wind: 2.2, humidity: 75, snowCm: 0, actual: null },
  { code: 0, cloud: 0.08, tMin: -2, tMax: 6, precip: 0, wind: 1.7, humidity: 67, snowCm: 0, actual: null },
  { code: 61, cloud: 0.76, tMin: 4, tMax: 9, precip: 8.3, wind: 4.1, humidity: 89, snowCm: 0, actual: null },
  { code: 2, cloud: 0.26, tMin: 3, tMax: 10, precip: 0, wind: 2.0, humidity: 70, snowCm: 0, actual: null },
  { code: 0, cloud: 0.05, tMin: 0, tMax: 8, precip: 0, wind: 1.2, humidity: 64, snowCm: 0, actual: null },
]

const now = new Date()
const nowMinute = now.getHours() * 60 + now.getMinutes() + now.getSeconds() / 60
const dates = weatherDays.map((_, i) => dateKey(addDays(baseToday, i - 7)))

const site = {
  id: 'site_sonnenhang',
  name: 'Sonnenhang',
  latitude: LAT,
  longitude: LON,
  elevation: ELEVATION,
  timezone: TZ,
  horizon: makeHorizon(),
  obstacles: [
    { az_from: 96, az_to: 126, height: 18 },
    { az_from: 242, az_to: 274, height: 24 },
  ],
  model: {
    diffuse_model: 'perez',
    albedo: 0.15,
    snow_slide: 0.3,
    weather_model: 'best_match',
    module_defaults: {
      module_tech: 'perc',
      temp_coeff_pct: -0.35,
      install_year: 2022,
      mounting: 'open',
      tracking: 'fixed',
      dc_loss_pct: 1.5,
    },
    comparison_source_name: 'Referenz-API',
    comparison_source_url: '',
  },
  inverters: invertersBase.map((inv) => ({
    ...inv,
    mppts: mpptsBase.filter((m) => m.inverter_id === inv.id).map(({ inverter_id, ...m }) => m),
  })),
  status: 'active',
  created_at: '2025-03-14T09:12:00+01:00',
  updated_at: '2026-11-26T11:42:00+01:00',
}

const allMppts = site.inverters.flatMap((inv) => inv.mppts.map((m) => ({ ...m, inverter_id: inv.id })))
const totalKwp = allMppts.reduce((s, m) => s + m.power_kwp, 0)

function directShading(mppt, elevationDeg, azimuthDeg, monthIndex, hour) {
  let factor = 1
  for (const obstacle of mppt.obstacles || []) {
    const from = Number(obstacle.az_from)
    const to = Number(obstacle.az_to)
    const inRange = from <= to ? azimuthDeg >= from && azimuthDeg <= to : azimuthDeg >= from || azimuthDeg <= to
    if (inRange && elevationDeg < Number(obstacle.height)) factor = 0
  }
  const profile = mppt.shading_profile || {}
  if (profile.mode === 'monthly') {
    factor *= 1 - clamp(Number(profile.monthly?.[monthIndex] || 0), 0, 100) / 100
  } else if (profile.mode === 'grid') {
    factor *= 1 - clamp(Number(profile.grid?.[monthIndex]?.[hour] || 0), 0, 100) / 100
  }
  return clamp(factor, 0, 1)
}

function snowCoverage(mppt, weather, hour, dayIndex) {
  if (!mppt.snow?.model_enabled || weather.snowCm <= 0) return 0
  const tilt = Number(mppt.tilt)
  let base = tilt >= 80 ? 8 : tilt >= 55 ? 24 : tilt >= 35 ? 58 : 46
  if (hour < 8) base += 20
  if (dayIndex > 0 && weather.actual == null) base *= 0.5
  const slide = 0.3
  return clamp(Math.round(base * (1 - slide * 0.45)), 0, 100)
}

function weatherForMinute(weather, minute, dayIndex, mpptId = '') {
  const hour = minute / 60
  const dayPhase = Math.sin(((hour - 9) / 14) * Math.PI)
  const cloudWave = clamp(
    weather.cloud +
      0.16 * Math.sin(minute * 0.041 + dayIndex * 1.8) +
      0.07 * Math.sin(minute * 0.13 + dayIndex * 0.7),
    0.02,
    0.95,
  )
  const temp = weather.tMin + (weather.tMax - weather.tMin) * clamp(0.18 + 0.72 * Math.max(0, dayPhase), 0, 1)
  const humidity = clamp(weather.humidity + 7 * Math.sin(minute * 0.006 + dayIndex) - 3 * Math.max(0, dayPhase), 32, 99)
  const wind = Math.max(0.2, weather.wind + 0.9 * Math.sin(minute * 0.032 + dayIndex * 1.3) + 0.35 * Math.sin(minute * 0.19))
  let precip = 0
  if (weather.precip > 0) {
    const center = weather.code === 71 ? 10 : 14
    const spread = weather.code === 71 ? 3.2 : 2.3
    const weight = Math.exp(-((hour - center) ** 2) / (2 * spread * spread))
    precip = (weather.precip / 12) * weight
  }
  const snowfall = weather.snowCm > 0 && temp < 3.2 ? (weather.snowCm / 24) * Math.exp(-((hour - 9) ** 2) / 22) : 0
  const swe = weather.snowCm > 0 ? weather.snowCm * 0.8 * clamp(0.6 + 0.4 * Math.sin(minute * 0.004), 0.4, 1) : 0
  return { cloud: cloudWave, temp, humidity, wind, precip, snowfall, swe }
}

function irradiance(solar, cloud, tilt, azimuth) {
  if (solar.elevationDeg <= 0.2) return { ghi: 0, dhi: 0, bni: 0, gti: 0, directPoa: 0, diffusePoa: 0, groundPoa: 0 }
  const sinE = Math.max(0.02, solar.sinElevation)
  const airMass = 1 / (sinE + 0.15 * Math.pow(solar.elevationDeg + 3.5, -1.38))
  const dniClear = 1000 * 0.7 ** Math.pow(airMass, 0.678)
  const dhiClear = 78 * Math.pow(sinE, 0.68) + 18
  const dni = Math.max(0, dniClear * (1 - 0.86 * cloud))
  const dhi = dhiClear * (1 + 1.25 * cloud) + 26 * cloud
  const ghi = dni * sinE + dhi
  const cosInc = incidencePlane(solar.elevationDeg, solar.azimuthDeg, tilt, azimuth)
  const directPoa = dni * cosInc
  const diffusePoa = dhi * (1 + Math.cos((tilt * Math.PI) / 180)) / 2
  const groundPoa = ghi * 0.15 * (1 - Math.cos((tilt * Math.PI) / 180)) / 2
  return { ghi, dhi, bni: dni, gti: directPoa + diffusePoa + groundPoa, directPoa, diffusePoa, groundPoa }
}

function inverterPower(dc, inverter, dcCapacityKw) {
  const acLimit = Math.min(inverter.ac_power_kw * 1000, (inverter.clip_max_pct / 100) * dcCapacityKw * 1000)
  const afterLoss = dc * (1 - inverter.ac_loss_pct / 100)
  const standby = (inverter.standby_min_pct / 100) * dcCapacityKw * 1000
  if (afterLoss < standby) return { power: 0, clipped: 0 }
  const clipped = Math.max(0, afterLoss - acLimit)
  return {
    power: Math.min(afterLoss, acLimit) * inverter.manual_factor,
    clipped: clipped * inverter.manual_factor,
  }
}

const values = []
const strings = []
const inverterValues = []
const daily = []
const inverterDaily = []
const mpptDaily = []

for (let dayIndex = 0; dayIndex < weatherDays.length; dayIndex += 1) {
  const date = dates[dayIndex]
  const weather = weatherDays[dayIndex]
  const [year, month, day] = date.split('-').map(Number)
  const dayStart = new Date(year, month - 1, day)
  const dayOfWeek = dayStart.getDay()
  const monthIndex = month - 1
  const isPast = dayIndex < 7
  const isToday = dayIndex === 7
  const isFuture = dayIndex > 7
  let dayEnergy = 0
  let dayClear = 0
  let dayMin = 0
  let dayMax = 0
  let dayActual = 0
  let hasActual = false
  const dailyByInverter = new Map(
    site.inverters.map((inv) => [
      inv.id,
      { date, inverter_id: inv.id, pv_energy_kwh: 0, pv_energy_kwh_clearsky: 0, actual_kwh: 0, hasActual: false },
    ]),
  )
  const dailyByMppt = new Map(
    allMppts.map((m) => [m.id, { date, mppt_id: m.id, pv_energy_kwh: 0 }]),
  )
  const dayStartMs = Date.UTC(year, month - 1, day)
  const dailyFactorSeed = seededNoise(dayIndex + 3)
  const actualDayFactor = weather.actual ?? (0.9 + 0.1 * seededNoise(dayIndex + 14))

  for (let minute = 0; minute < 1440; minute += 15) {
    const interval = minute / 15
    const hour = Math.floor(minute / 60)
    const solar = solarPosition(date, minute)
    const w = weatherForMinute(weather, minute, dayIndex)
    // Weather code for the interval roughly mirrors the day.
    const valuesForDay = {
      timestamp: timestamp(date, minute),
      pv_power: 0,
      pv_power_clearsky: 0,
      pv_power_min: 0,
      pv_power_max: 0,
      ghi: 0,
      dhi: 0,
      bni: 0,
      temp: round(w.temp, 1),
      relative_humidity: round(w.humidity, 0),
      precipitation_mm: round(w.precip, 2),
      wind_speed: round(w.wind, 1),
      snow_water_equivalent: round(w.swe, 1),
      snowfall_cm: round(w.snowfall, 2),
      weather_code: weather.code,
      actual_power: null,
    }
    const actualAvailable = isPast || (isToday && minute <= nowMinute)
    if (actualAvailable) hasActual = true
    let siteActual = 0
    let siteMin = 0
    let siteMax = 0

    for (const inv of site.inverters) {
      const dcCapacity = inv.mppts.reduce((s, m) => s + Number(m.power_kwp), 0)
      let dc = 0
      let dcClear = 0
      let dcActual = 0
      let invMin = 0
      let invMax = 0
      for (const mppt of inv.mppts) {
        const irr = irradiance(solar, w.cloud, mppt.tilt, mppt.azimuth)
        const clearIrr = irradiance(solar, 0, mppt.tilt, mppt.azimuth)
        const shading = directShading(mppt, solar.elevationDeg, solar.azimuthDeg, monthIndex, hour)
        const snow = snowCoverage(mppt, weather, hour, dayIndex)
        const gtiShaded = irr.directPoa * shading + irr.diffusePoa + irr.groundPoa
        const snowFactor = 1 - snow / 100
        const cellTemp = w.temp + (gtiShaded / 800) * 24 + (mppt.mounting === 'insulated' ? 6 : mppt.mounting === 'mix' ? 2 : 0)
        const tempFactor = 1 + (mppt.temp_coeff_pct / 100) * (cellTemp - 25)
        const degradation = mppt.install_year ? clamp(1 - (2026 - mppt.install_year) * 0.004, 0.85, 1) : 1
        const variability = clamp(
          1 +
            w.cloud * 0.2 * Math.sin(interval * 0.72 + dayIndex * 1.9) +
            w.cloud * 0.09 * Math.sin(interval * 0.22 + dayIndex * 0.8),
          0.48,
          1.28,
        )
        const dcPower =
          mppt.power_kwp * 1000 * (gtiShaded / 1000) * tempFactor * (1 - mppt.dc_loss_pct / 100) * degradation * snowFactor * variability
        const clearPower =
          mppt.power_kwp * 1000 * (clearIrr.gti / 1000) *
          (1 + (mppt.temp_coeff_pct / 100) * (w.temp + (clearIrr.gti / 800) * 24 - 25)) *
          (1 - mppt.dc_loss_pct / 100) * degradation
        let actualPower = 0
        if (actualAvailable) {
          let mpptActualFactor = actualDayFactor * (0.94 + 0.12 * seededNoise(dayIndex * 13 + interval * 0.37 + mppt.power_kwp))
          if (isToday && mppt.id === 'mppt_ost_fassade' && hour >= 9 && hour <= 12) {
            mpptActualFactor *= 0.24
          }
          const ac = inverterPower(
            mppt.power_kwp * 1000 * (gtiShaded / 1000) * tempFactor * (1 - mppt.dc_loss_pct / 100) * degradation * snowFactor * variability * mpptActualFactor,
            inv,
            dcCapacity,
          )
          actualPower = ac.power
        }
        const snowRecord = { timestamp: valuesForDay.timestamp, mppt_id: mppt.id, inverter_id: inv.id, pv_power_dc: round(dcPower, 1), pv_power_clearsky: round(clearPower, 1), gti: round(irr.gti, 1), gti_shaded: round(gtiShaded, 1), snow_coverage: snow }
        strings.push(snowRecord)
        dc += dcPower
        dcClear += clearPower
        dcActual += actualPower
        const mpptEntry = dailyByMppt.get(mppt.id)
        if (mpptEntry) mpptEntry.pv_energy_kwh += (dcPower * 0.25) / 1000
        const minPower = dcPower * 0.74
        const maxPower = dcPower * 1.21
        invMin += minPower
        invMax += maxPower
        siteMin += minPower
        siteMax += maxPower
        if (actualAvailable) {
          const invActualEntry = dailyByInverter.get(inv.id)
          if (invActualEntry) {
            invActualEntry.actual_kwh += (actualPower * 0.25) / 1000
            invActualEntry.hasActual = true
          }
        }
      }
      const ac = inverterPower(dc, inv, dcCapacity)
      const acClear = inverterPower(dcClear, inv, dcCapacity)
      const acMin = inverterPower(invMin, inv, dcCapacity)
      const acMax = inverterPower(invMax, inv, dcCapacity)
      const actualAc = actualAvailable ? inverterPower(dcActual, inv, dcCapacity) : { power: null, clipped: 0 }
      inverterValues.push({
        timestamp: valuesForDay.timestamp,
        inverter_id: inv.id,
        pv_power: round(ac.power, 1),
        pv_power_clearsky: round(acClear.power, 1),
        pv_power_min: round(acMin.power, 1),
        pv_power_max: round(acMax.power, 1),
        clipped_w: round(ac.clipped, 1),
        actual_power: actualAvailable ? round(actualAc.power || 0, 1) : null,
      })
      const invDaily = dailyByInverter.get(inv.id)
      if (invDaily) {
        invDaily.pv_energy_kwh += (ac.power * 0.25) / 1000
        invDaily.pv_energy_kwh_clearsky += (acClear.power * 0.25) / 1000
      }
      valuesForDay.pv_power += ac.power
      valuesForDay.pv_power_clearsky += acClear.power
      valuesForDay.pv_power_min += acMin.power
      valuesForDay.pv_power_max += acMax.power
      if (actualAvailable) siteActual += actualAc.power || 0
    }
    valuesForDay.pv_power = round(valuesForDay.pv_power, 1)
    valuesForDay.pv_power_clearsky = round(valuesForDay.pv_power_clearsky, 1)
    valuesForDay.pv_power_min = round(valuesForDay.pv_power_min, 1)
    valuesForDay.pv_power_max = round(valuesForDay.pv_power_max, 1)
    if (hasActual) valuesForDay.actual_power = round(siteActual, 1)
    values.push(valuesForDay)
    dayEnergy += (valuesForDay.pv_power * 0.25) / 1000
    dayClear += (valuesForDay.pv_power_clearsky * 0.25) / 1000
    dayMin += (valuesForDay.pv_power_min * 0.25) / 1000
    dayMax += (valuesForDay.pv_power_max * 0.25) / 1000
    dayActual += (siteActual * 0.25) / 1000
    // keep for later use / avoids unused warnings
    void dayStartMs
    void dailyFactorSeed
  }

  daily.push({
    date,
    pv_energy_kwh: round(dayEnergy, 1),
    pv_energy_kwh_clearsky: round(dayClear, 1),
    pv_energy_kwh_min: round(dayMin, 1),
    pv_energy_kwh_max: round(dayMax, 1),
    temp_min: weather.tMin,
    temp_max: weather.tMax,
    weather_code: weather.code,
    actual_kwh: hasActual ? round(dayActual, 1) : null,
    day_of_week: dayOfWeek,
  })
  for (const entry of dailyByInverter.values()) {
    entry.pv_energy_kwh = round(entry.pv_energy_kwh, 1)
    entry.pv_energy_kwh_clearsky = round(entry.pv_energy_kwh_clearsky, 1)
    entry.actual_kwh = entry.hasActual ? round(entry.actual_kwh, 1) : null
    delete entry.hasActual
    entry.hasActual = undefined
    delete entry.hasActual
    inverterDaily.push(entry)
  }
  for (const entry of dailyByMppt.values()) {
    entry.pv_energy_kwh = round(entry.pv_energy_kwh, 1)
    mpptDaily.push(entry)
  }
  void isFuture
}

// Das versehentliche Feld "hasActual" aus dem Inverter-Objekt entfernen.
for (const entry of inverterDaily) delete entry.hasActual

const forecast = {
  site_id: site.id,
  computed_at: '2026-11-26T12:30:00+01:00',
  timezone: TZ,
  daily,
  values,
  inverters: inverterValues,
  strings,
  inverter_daily: inverterDaily,
  mppt_daily: mpptDaily,
  hints: [
    {
      type: 'snow_suspected',
      mppt_id: 'mppt_ost_fassade',
      since: '2026-11-26T09:45:00+01:00',
      message: 'Ost-Fassade liefert kaum – Schnee?',
    },
  ],
}

// ---------- Historie: 90 Tage (deterministisch, mit saisonaler Kurve) ----------
const historyDays = []
const historyInverters = site.inverters.map((inv) => ({
  inverter_id: inv.id,
  name: inv.name,
  daily: [],
}))

const forecastDailyByDate = new Map(daily.map((d) => [d.date, d]))
const inverterForecastFactor = {
  inv_dach: 0.52,
  inv_fassade: 0.21,
  inv_ost: 0.27,
}
for (let back = 90; back >= 1; back -= 1) {
  const d = addDays(baseToday, -back)
  const dk = dateKey(d)
  const forecastEntry = forecastDailyByDate.get(dk)
  const doy = Math.floor((Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) - Date.UTC(d.getFullYear(), 0, 0)) / 86_400_000)
  const season = Math.max(0.05, Math.sin((2 * Math.PI * (doy - 80)) / 365))
  const clear = totalKwp * (1.05 + 4.5 * season)
  const weatherFactor = 0.58 + 0.38 * seededNoise(back * 2.17 + 4)
  const estimatedForecast = clear * weatherFactor
  const forecastKwh = forecastEntry ? forecastEntry.pv_energy_kwh : round(estimatedForecast, 1)
  const actualKwh = round(forecastKwh * (0.78 + 0.3 * seededNoise(back * 7.31 + 2)), 1)
  const invEntries = []
  for (const inv of site.inverters) {
    const share = inverterForecastFactor[inv.id] || 0.2
    const invForecast = round(forecastKwh * share * (0.94 + 0.12 * seededNoise(back + inv.ac_power_kw)), 1)
    const invActual = round(invForecast * (0.78 + 0.3 * seededNoise(back * 3.1 + inv.ac_power_kw)), 1)
    invEntries.push({ inverter_id: inv.id, name: inv.name, forecast_kwh: invForecast, actual_kwh: invActual })
    const target = historyInverters.find((h) => h.inverter_id === inv.id)
    if (target) target.daily.push({ date: dk, forecast_kwh: invForecast, actual_kwh: invActual })
  }
  historyDays.push({ date: dk, forecast_kwh: forecastKwh, actual_kwh: actualKwh, inverters: invEntries })
}

const history = {
  site_id: site.id,
  timezone: TZ,
  start: historyDays[0]?.date,
  end: historyDays[historyDays.length - 1]?.date,
  daily: historyDays,
  inverters: historyInverters,
}

// ---------- Vergleich: letzte 30 Tage ----------
const compareDays = []
for (const entry of historyDays.slice(-30)) {
  const comparison = round(entry.forecast_kwh * (0.89 + 0.18 * seededNoise(entry.date.length + entry.date.charCodeAt(9))), 1)
  compareDays.push({
    date: entry.date,
    forecast_kwh: entry.forecast_kwh,
    actual_kwh: entry.actual_kwh,
    comparison_kwh: comparison,
    source: 'Referenz-API',
    deviation_pct: entry.forecast_kwh ? round(((entry.actual_kwh - entry.forecast_kwh) / entry.forecast_kwh) * 100, 1) : 0,
    comparison_deviation_pct: entry.actual_kwh ? round(((comparison - entry.actual_kwh) / entry.actual_kwh) * 100, 1) : 0,
  })
}
const compare = {
  site_id: site.id,
  timezone: TZ,
  source: 'Referenz-API',
  days: compareDays.length,
  daily: compareDays,
}

const payload = JSON.stringify({
  mockSite: site,
  mockForecast: forecast,
  mockHistory: history,
  mockCompare: compare,
})

fs.mkdirSync(path.dirname(OUT_FILE), { recursive: true })
fs.writeFileSync(OUT_FILE, payload, 'utf8')
// Die App lädt im Demo-Modus die gzip-Variante (kleinerer Chunk).
fs.writeFileSync(`${OUT_FILE}.gz`, zlib.gzipSync(Buffer.from(payload, 'utf8'), { level: 9 }))
console.log(`Mock geschrieben: ${path.relative(process.cwd(), OUT_FILE)}`)
console.log(`Mock gzip: ${path.relative(process.cwd(), `${OUT_FILE}.gz`)}`)
console.log(`Tage: ${daily.length}, Werte: ${values.length}, Strings: ${strings.length}, Inverter-Werte: ${inverterValues.length}`)
console.log(`Leistungsspitze: ${Math.max(...values.map((v) => v.pv_power)).toFixed(1)} W`)
console.log(`Dateigröße: ${(fs.statSync(OUT_FILE).size / 1024 / 1024).toFixed(2)} MB`)

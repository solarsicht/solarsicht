<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import PlannerMap from '@/components/config/PlannerMap.vue'
import PlannerResultStep from '@/components/config/PlannerResultStep.vue'
import StringCheckList from '@/components/config/StringCheckList.vue'
import { useSiteStore } from '@/stores/site'
import { defaultInverter, defaultMppt, normalizeMppt, normalizeSite } from '@/lib/site'
import { api, forceMock } from '@/lib/api'
import { deepClone, nf, uid } from '@/lib/utils'
import { toast } from '@/lib/toast'
import { sunPosition } from '@/lib/solar'
import {
  BUILDING_AGE_CLASSES,
  EXISTING_PV_CONVERSION_COST_EUR,
  EXISTING_PV_DEGRADATION_PCT_DEFAULT,
  EXISTING_PV_INVERTER_COST_EUR_KWP,
  EXISTING_PV_MODULE_KWP_PER_M2,
  EXISTING_PV_OLD_KWP_PER_M2,
  EXISTING_PV_REVENUE_UNITS,
  FUEL_LABELS,
  GOAL_LABELS,
  GOAL_ORDER,
  HOT_WATER_ANNUAL_EFFICIENCY,
  HOT_WATER_DEVICE_LABELS,
  HOT_WATER_FUEL_UNITS,
  HOT_WATER_HEATING_VALUES,
  HOT_WATER_PRICE_FIELDS,
  HOT_WATER_SOURCE_LABELS,
  HEATING_VALUE_RANGES,
  MONTH_LABELS,
  OTHER_LOAD_LABELS,
  OTHER_LOAD_PRESETS,
  SOLAR_THERMAL_AREA_DEFAULT,
  countryDefaults,
  defaultBattery,
  defaultEnergy,
  energySummary,
  estimateHouseholdKwh,
  formatEur,
  formatKwh,
  hotWaterDemandKwh,
  hotWaterFuelInfo,
  estimateInvestment,
  DIY_COST_FIELDS,
  diyCostDefaults,
  suggestHeatingSeason,
  heatingSeasonText,
  mobilitySummary,
  mockSizingResult,
  normalizeBattery,
  normalizeEnergy,
  validateEnergy,
} from '@/lib/planning.js'
import {
  computeSurfaceShadowReport,
  shadowAt,
  shadowTooltip,
} from '@/lib/roofShadow'
import { formatClock, sectorSegments, shadeTimes } from '@/lib/obstacleGeometry'
import { INVERTER_TEMPLATES } from '@/data/inverterTemplates'
import { aerialTilesForPlan, invertProjector, pointInPolygon } from '@/lib/aerialTiles'
import {
  MODULE_TEMPLATES,
  ROOF_TYPES,
  addFreeSurface,
  applyPlannerLocally,
  assignAutoSurfaceNames,
  defaultPlanner,
  mergeObstacleProposals,
  mockOsmResponse,
  moduleTypeById,
  neighborFromBuilding,
  neighborFromTree,
  normalizeExcludedCells,
  normalizeModuleType,
  normalizePlanner,
  otherRoofPartPolygons,
  plannerApplyPreview,
  plannerFromSite,
  plannerTotals,
  proposeObstaclesLocally,
  rebuildRoofSurfaces,
  roofPartForSurface,
  setRoofTypeForPart,
  surfaceModuleGrid,
  surfaceOrientationKey,
  surfacePartIndex,
} from '@/lib/planner'
import {
  checkMpptStrings,
  maxModulesPerString,
  normalizeModuleData,
  normalizeStringInput,
  suggestLayout,
  suggestStringPlan,
  vocColdVoltage,
  vmpAtTemperature,
} from '@/lib/stringCheck'
import {
  assessStringShadows,
  formatNumber as formatShadowNumber,
  stringShadowLevelLabel,
  stringShadowSummary,
  splitModulesByStrings,
  stringWiringOrder,
} from '@/lib/stringShadow'
import {
  moduleKeysFromGrid,
  splitStringVariants,
  stringAssignmentsFromVariant,
  stringModulesAreCurrent,
  stringModulesFromVariant,
} from '@/lib/stringSplit'
import {
  INVERTER_MAIN_GROUPS,
  INVERTER_POWER_RANGES,
  filterInverterTemplates,
  inverterAlternatives,
  inverterBatteryBadge,
  inverterBatteryGroup,
  inverterBatteryType,
  inverterBatteryVoltageLabel,
  inverterBatteryWarning,
  inverterBackupWarning,
  inverterHasBattery,
  inverterNoPvWarning,
  inverterSecondaryHint,
  inverterSourceInfo,
  inverterTemplateOptionLabel,
  splitInverterTemplates,
  INVERTER_LIABILITY_HINT,
} from '@/lib/inverterPicker'
import {
  buildAutoLayout,
  inverterPvPowerLimit,
} from '@/lib/autoLayout'
import {
  FLAT_BALLAST_KG_PER_M2,
  MAX_FREE_MODULES,
  bestGridForSurface,
  compareFlatMounts,
  flatRackLayout,
  isFlatRackSurface,
  roughPlaneYield,
  winterNoonElevation,
  cellToFreeModule,
  compassName,
  decomposeRoofPolygon,
  findFreeModuleSpot,
  freeModuleAtFacePoint,
  latLonToXY,
  localToFace,
  longestEdgeAzimuth,
  moduleCellSize,
  planViewLayout,
  polygonArea,
  polygonCentroid,
  polygonDimensions,
  projectedRectangle,
  rectangleCorners,
  rectangleLocalPolygon,
  rectanglePolygon,
  roofGeometry,
  roofPlanGeometry,
  roofPlanGeometryForParts,
  roundTo,
  snapFreeModulePosition,
  surfaceFrame,
  surfacePlanProjection,
  validateFreeModule,
  wrapAzimuth,
} from '@/lib/plannerGeometry'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close'])

const { state, saveSite } = useSiteStore()

const STEPS = [
  { n: 1, short: 'Bedarf & Ziel', label: 'Bedarf & Ziel' },
  { n: 2, short: 'Haus', label: 'Dein Haus' },
  { n: 3, short: 'Dach', label: 'Dachform' },
  { n: 4, short: 'Modul & WR', label: 'Modul & Wechselrichter' },
  { n: 5, short: 'Verschaltung', label: 'Module & Verschaltung' },
  { n: 6, short: 'Nachbarn', label: 'Nachbarn' },
  { n: 7, short: 'Ergebnis', label: 'Bedarf & Empfehlung' },
]

// Farben der Dachteile – identisch in Vorschau, Reiter-Leiste und Draufsicht.
const ROOF_PART_COLORS = ['#f59e0b', '#0ea5e9', '#22c55e', '#8b5cf6']
const ROOF_PART_COLOR_NAMES = ['orange', 'blau', 'grün', 'violett']

function roofPartColor(index) {
  return ROOF_PART_COLORS[Math.max(0, Number(index) || 0) % ROOF_PART_COLORS.length]
}

function roofPartColorName(index) {
  return ROOF_PART_COLOR_NAMES[Math.max(0, Number(index) || 0) % ROOF_PART_COLOR_NAMES.length]
}

const step = ref(1)
const planner = ref(defaultPlanner())
const selectedSurfaceId = ref('')
const selectedOwnId = ref('')
const radius = ref(120)
const osm = ref({ buildings: [], trees: [], woods: [], attribution: '' })
const osmLoaded = ref(false)
const osmLoading = ref(false)
const osmError = ref('')
const osmApplied = ref(0)
const mapFitToken = ref(0)
const fallbackEnabled = ref(false)
const fallback = ref({ lat: 48.3, lon: 14.3, length: 11, width: 8, bearing: 90 })
const freeForm = ref({ name: '', kind: 'wall', width: 6, height: 2, azimuth: 180, tilt: 90 })
const showModuleTypes = ref(true)
const applyPreview = ref(null)
const applyBusy = ref(false)
const obstaclesBusy = ref(false)
const proposals = ref(null)
const proposalsBusyText = ref('')
const initializing = ref(false)
const newInverter = ref({ name: '', ac_power_kw: 10 })
const mpptTargetInverter = ref('')
const createInverterBusy = ref(false)
const createMpptBusy = ref('')
const estimate = ref(null)
const estimateBusy = ref(false)
const estimateError = ref('')
const printMode = ref(false)
// Bedarf & Ziel (neuer Schritt 1)
const energyDraft = ref(defaultEnergy('AT'))
const batteryDraft = ref(defaultBattery('AT'))
const energyBusy = ref(false)
const showTariffHelp = ref(false)
// Ergebnis (neuer Schritt 7)
const sizingResult = ref(null)
const sizingLoading = ref(false)
const sizingError = ref('')
const sizingDirty = ref(true)
// Kurzempfehlung in Schritt 1: eigene Rechnung OHNE Begrenzung durch die
// geplanten Module (das Dach ist da meist noch gar nicht geplant).
const step1Result = ref(null)
const step1Loading = ref(false)
const step1Error = ref('')
const step1Snapshot = ref('')
const step1RecoStale = computed(() => (
  !step1Result.value || step1Snapshot.value !== JSON.stringify(energyDraft.value)
))
const applyingVariant = ref(false)
const stringOverrides = ref({})
const stringAssignments = ref({})
const plannerTemplateSearch = ref('')
const plannerTemplateRange = ref('all')
// Victron: MultiPlus-II/Quattro brauchen zusätzlich SmartSolar-Laderegler für PV.
const plannerVictronChargerIds = ref([])
const stringPlanPreview = ref(null)
const plannerInverterBusy = ref(false)
const autoLayoutPreview = ref(null)
const autoLayoutBusy = ref(false)
// Ziel-Auswahl für den Belegungsvorschlag: übernommenes Ziel oder WR ausreizen.
const autoLayoutTargetMode = ref('target')
const showStep3Help = ref(false)
const roofSuggestionDismissed = ref(false)
const roofPartForm = ref({
  name: '',
  width_m: 6,
  height_m: 5,
  center_x_m: 0,
  center_y_m: 0,
  rotation_deg: 90,
})
const dragObstacle = ref(null)
const selectedFreeModuleId = ref('')
const dragCell = ref(null)
const dragFree = ref(null)
const dragPreview = ref(null)
const undoStack = ref([])
const confirmDeleteFree = ref(false)
const surfaceViewRef = ref(null)
const surfaceSvgRef = ref(null)
let suppressCellClick = false

// Schatten der Hindernisse auf der eigenen Dachfläche (Entprellung siehe unten)
const showShadow = ref(true)
const shadowDate = ref('12-21')
const shadowMinutes = ref(12 * 60)
const shadowReport = ref(null)
const shadowReportBusy = ref(false)
const shadowReportError = ref('')
const printShadowReports = ref({})
const stringShadowReports = ref({})
const stringShadowBusy = ref(false)
const stringShadowError = ref('')
const leaveOutPreview = ref(null)
const stringSplitPreview = ref(null)
const stringSplitShowAfter = ref(true)
let shadowTimer = null
let shadowRunToken = 0
let stringShadowTimer = null
let stringShadowRunToken = 0

const SHADOW_DATES = [
  { key: '12-21', label: '21.12. (Winter)' },
  { key: '03-21', label: '21.03. (Frühling)' },
  { key: '06-21', label: '21.06. (Sommer)' },
]

const mockMode = computed(() => forceMock() || state.usingMock)
const mppts = computed(() => (props.site.inverters || []).flatMap((inverter) => (
  (inverter.mppts || []).map((mppt) => ({ ...mppt, inverter_name: inverter.name }))
)))
const inverterGroups = computed(() => (props.site.inverters || []).map((inverter) => ({
  id: inverter.id,
  name: inverter.name,
  mppts: (inverter.mppts || []).map((mppt) => ({ id: mppt.id, name: mppt.name })),
})))
const selectedSurface = computed(() => (
  planner.value.surfaces.find((surface) => surface.id === selectedSurfaceId.value) || null
))
const selectedModuleType = computed(() => (
  moduleTypeById(planner.value, selectedSurface.value?.module_type_id)
  || planner.value.module_types[0]
  || null
))
// Flachdach-Aufständerung der gewählten Fläche (Reihenabstand, Verschattung, Variantenvergleich)
const selectedRack = computed(() => (
  selectedSurface.value && isFlatRackSurface(selectedSurface.value)
    ? flatRackLayout(selectedSurface.value, planner.value.module_types.find((item) => item.id === selectedSurface.value.module_type_id) || null)
    : null
))
const selectedRackWinterAngle = computed(() => winterNoonElevation(props.site?.latitude))
const selectedRackYield = computed(() => (
  selectedRack.value
    ? roughPlaneYield({ latitude: Number(props.site?.latitude), azimuth: Number(selectedSurface.value.azimuth), tilt: selectedRack.value.tiltDeg, rack: selectedRack.value })
    : null
))
const flatMountComparison = computed(() => {
  if (!selectedRack.value) return []
  const moduleType = planner.value.module_types.find((item) => item.id === selectedSurface.value.module_type_id)
  return compareFlatMounts(selectedSurface.value, moduleType, { latitude: Number(props.site?.latitude) })
})
function roofForSurface(surface) {
  return roofPartForSurface(planner.value, surface) || planner.value.roof
}
function setFlatMount(mount) {
  const roof = roofForSurface(selectedSurface.value)
  if (!roof || roof.flat_mount === mount) return
  roof.flat_mount = mount
  roof.flat_azimuth = null
  roof.flat_tilt_deg = null
  // Die neuen Flächen beginnen leer; „Passend füllen“ belegt sie.
  toast.success(mount === 'eastwest' ? 'Ost-West-Aufständerung: zwei Flächen (Ost und West).' : 'Süd-Aufständerung: eine Fläche.')
}
// Ost-West: die West-Fläche folgt Ausrichtung, Neigung und Raster der Ost-Fläche.
watch(
  () => planner.value.surfaces
    .filter((surface) => surface.mount === 'eastwest' && /flat_1$/.test(surface.id))
    .map((surface) => [surface.id, surface.azimuth, surface.tilt, surface.rows, surface.cols, surface.orientation, surface.module_type_id, surface.rack_aisle_m, surface.edge_margin_m].join(':'))
    .join('|'),
  () => {
    for (const east of planner.value.surfaces) {
      if (east.mount !== 'eastwest' || !/flat_1$/.test(east.id)) continue
      const west = planner.value.surfaces.find((item) => item.id === east.id.replace(/flat_1$/, 'flat_2'))
      if (!west) continue
      const azimuth = wrapAzimuth(Number(east.azimuth) + 180)
      if (west.azimuth !== azimuth) west.azimuth = azimuth
      for (const key of ['tilt', 'rows', 'cols', 'orientation', 'module_type_id', 'rack_aisle_m', 'edge_margin_m']) {
        if (west[key] !== east[key]) west[key] = east[key]
      }
    }
  },
)
// Grenzwinkel der Reihenverschattung aus dem Standort vorbelegen
watch(
  () => planner.value.surfaces.map((surface) => `${surface.id}:${surface.rack_limit_angle_deg}`).join('|'),
  () => {
    for (const surface of planner.value.surfaces) {
      if (isFlatRackSurface(surface) && (surface.rack_limit_angle_deg === null || surface.rack_limit_angle_deg === undefined)) {
        surface.rack_limit_angle_deg = winterNoonElevation(props.site?.latitude)
      }
    }
  },
  { immediate: true },
)
const selectedGrid = computed(() => (
  selectedSurface.value ? surfaceModuleGrid(planner.value, selectedSurface.value) : null
))
const selectedFreeModule = computed(() => {
  const surface = selectedSurface.value
  if (!surface || !selectedFreeModuleId.value) return null
  return (surface.free_modules || []).find((item) => item.id === selectedFreeModuleId.value) || null
})
const totals = computed(() => plannerTotals(planner.value))
const targetKwp = computed(() => Number(planner.value.sizing_target?.pv_kwp || 0))
const targetBatteryKwh = computed(() => Number(planner.value.sizing_target?.battery_kwh || 0))
// Haken nur, wenn DIESE Empfehlung hier per Klick übernommen wurde – ein früher
// gespeichertes Ziel mit zufällig gleichen Werten zählt nicht (08.12.26).
const step1AppliedResult = ref(null)
const step1Applied = computed(() => {
  const reco = step1Result.value?.recommendation
  if (!reco || step1RecoStale.value || !(targetKwp.value > 0)) return false
  if (step1AppliedResult.value !== step1Result.value) return false
  const pv = Number(reco.pv_kwp?.base) || 0
  const bat = Number(reco.battery_kwh?.base) || 0
  return Math.abs(pv - targetKwp.value) < 0.05 && Math.abs(bat - targetBatteryKwh.value) < 0.05
})
const targetModules = computed(() => (
  targetKwp.value > 0
    ? Math.ceil(targetKwp.value * 1000 / Math.max(1, Number(plannerModuleType.value?.wp || 410)))
    : 0
))
const modulesToTarget = computed(() => Math.max(0, targetModules.value - totals.value.count))
const targetReached = computed(() => targetKwp.value > 0 && totals.value.kwp >= targetKwp.value - 0.05)
const energyEstimate = computed(() => estimateHouseholdKwh(
  energyDraft.value.household.persons,
  energyDraft.value.household.building_type,
  energyDraft.value.household.electric_dhw,
  energyDraft.value.country,
))
const demandSummary = computed(() => energySummary(energyDraft.value, totals.value.kwp))
const hotWaterDemand = computed(() => hotWaterDemandKwh(energyDraft.value))
const storageKindLabels = {
  boiler: 'Warmwasserspeicher / Boiler (bisher)',
  buffer: 'Pufferspeicher mit Frischwassermodul / Wärmetauscher',
  combi: 'Kombispeicher / Hygienespeicher',
}
const bufferStorage = computed(() => (
  ['buffer', 'combi'].includes(energyDraft.value.hot_water?.storage_kind)
))
const bufferHeatPumpWarning = computed(() => (
  bufferStorage.value && energyDraft.value.hot_water?.device === 'heat_pump'
))
const bufferHeatingAvailable = computed(() => (
  bufferStorage.value
  && energyDraft.value.hot_water?.device !== 'heat_pump'
  && energyDraft.value.hot_water?.source !== 'heat_pump'
  && !(energyDraft.value.heat_pump?.present || energyDraft.value.heat_pump?.planned)
  && hotWaterFuel.value.active
  && Number(hotWaterFuel.value.heatingKwh) > 0
))
const bufferLossDefault = computed(() => (
  0.5 * Math.max(0, Number(energyDraft.value.hot_water?.buffer_liters) || 0) / 100
))
const hotWaterPriceField = computed(() => (
  HOT_WATER_PRICE_FIELDS[energyDraft.value.hot_water?.source] || null
))
const hotWaterHeatingValue = computed(() => (
  HOT_WATER_HEATING_VALUES[energyDraft.value.hot_water?.source] || null
))
const hotWaterHeatingRange = computed(() => (
  HEATING_VALUE_RANGES[energyDraft.value.hot_water?.source] || null
))
const hotWaterEfficiencyDefault = computed(() => {
  const values = countryDefaults(energyDraft.value.country)
  const source = energyDraft.value.hot_water?.source
  const defaults = {
    pellets: values.boiler_efficiency_pellets,
    woodchips: values.boiler_efficiency_woodchips,
    logwood: values.boiler_efficiency_logwood,
    oil: values.boiler_efficiency_oil,
    gas: values.boiler_efficiency_gas,
    district: 1,
    electric: 1,
  }
  return defaults[source] ?? 1
})
const hotWaterFuelUnit = computed(() => (
  HOT_WATER_FUEL_UNITS[energyDraft.value.hot_water?.source] || null
))
const fuelQuantitySource = computed(() => (
  ['pellets', 'woodchips', 'logwood', 'oil', 'gas', 'district']
    .includes(energyDraft.value.hot_water?.source)
))
const fuelQuantityStep = computed(() => {
  const source = energyDraft.value.hot_water?.source
  if (source === 'pellets') return 0.1
  if (['woodchips', 'logwood'].includes(source)) return 0.5
  if (source === 'oil') return 10
  return 100
})
const fuelQuantityPlaceholder = computed(() => ({
  pellets: 'z. B. 5',
  woodchips: 'z. B. 40',
  logwood: 'z. B. 12',
  oil: 'z. B. 2000',
  gas: 'z. B. 18000',
  district: 'z. B. 15000',
}[energyDraft.value.hot_water?.source] || 'z. B. 5'))
// Kosten-Vorschau im Bedarfsschritt
// Gesamtbetrag nur für eine aktuell berechnete Empfehlung – sonst nur Preise je Einheit.
const costPreviewSize = computed(() => {
  const reco = step1Result.value?.recommendation
  const kwp = Number(reco?.pv_kwp?.base)
  if (!reco || step1RecoStale.value || !(kwp > 0)) return { kwp: 0, kwh: 0, valid: false }
  return { kwp, kwh: Number(reco?.battery_kwh?.base) || 0, valid: true }
})
const costPreview = computed(() => estimateInvestment(
  energyDraft.value.costs,
  energyDraft.value.country,
  costPreviewSize.value.kwp,
  costPreviewSize.value.kwh,
))
const diyDefaults = computed(() => diyCostDefaults(energyDraft.value.country))
function resetDiyCosts() {
  for (const field of DIY_COST_FIELDS) energyDraft.value.costs[field] = null
}
const suggestedSeason = computed(() => suggestHeatingSeason(props.site?.latitude, props.site?.elevation))
const hotWaterFuel = computed(() => hotWaterFuelInfo(energyDraft.value, { suggestedSeason: suggestedSeason.value }))
const SEASON_MONTHS = ['Jänner', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember']
const seasonOptions = SEASON_MONTHS.flatMap((name, i) => {
  const m = String(i + 1).padStart(2, '0')
  return [
    { value: `${m}-01`, label: `Anfang ${name}` },
    { value: `${m}-15`, label: `Mitte ${name}` },
    { value: `${m}-31`, label: `Ende ${name}` },
  ]
})
const seasonFrom = computed({
  get: () => energyDraft.value.hot_water.heating_season_from || suggestedSeason.value[0],
  set: (value) => {
    energyDraft.value.hot_water.heating_season_from = value
    if (!energyDraft.value.hot_water.heating_season_to) energyDraft.value.hot_water.heating_season_to = suggestedSeason.value[1]
  },
})
const seasonTo = computed({
  get: () => energyDraft.value.hot_water.heating_season_to || suggestedSeason.value[1],
  set: (value) => {
    energyDraft.value.hot_water.heating_season_to = value
    if (!energyDraft.value.hot_water.heating_season_from) energyDraft.value.hot_water.heating_season_from = suggestedSeason.value[0]
  },
})
function shiftHalf(value, step) {
  const all = seasonOptions.map((o) => o.value)
  const index = all.indexOf(value)
  if (index < 0) return value
  return all[(index + step + all.length) % all.length]
}
const summerPeriodLabel = computed(() => {
  if (energyDraft.value.hot_water.summer_fuel_period !== 'outside_heating') return 'Mai–September'
  const [from, to] = hotWaterFuel.value.heatingSeason
  return `außerhalb der Heizperiode (${heatingSeasonText([shiftHalf(to, 1), shiftHalf(from, -1)])})`
})
const existingPv = computed(() => energyDraft.value.existing_pv || {})
const existingPvAge = computed(() => {
  const installYear = Number(existingPv.value.install_year)
  if (!installYear) return 0
  return Math.max(0, new Date().getFullYear() - installYear)
})
const existingPvRevenueField = computed(() => (
  existingPv.value.feed_in_revenue_unit === 'eur_year'
    ? 'feed_in_revenue_eur_year'
    : 'feed_in_revenue_ct_kwh'
))
const existingPvRevenueMeta = computed(() => (
  EXISTING_PV_REVENUE_UNITS[existingPv.value.feed_in_revenue_unit]
  || EXISTING_PV_REVENUE_UNITS.ct_kwh
))
const existingPvArea = computed(() => {
  const area = Number(existingPv.value.module_area_m2)
  if (area > 0) return area
  return Math.max(0, Number(existingPv.value.kwp) || 0) / EXISTING_PV_OLD_KWP_PER_M2
})
const existingPvSameAreaKwp = computed(() => existingPvArea.value * EXISTING_PV_MODULE_KWP_PER_M2)
const existingPvApprovedFeedIn = computed(() => {
  const approved = Number(existingPv.value.approved_feed_in_kw)
  if (Number.isFinite(approved) && approved > 0) return approved
  return Math.max(0, Number(existingPv.value.kwp) || 0)
})
const existingPvApprovedAssumed = computed(() => !(Number(existingPv.value.approved_feed_in_kw) > 0))
const existingPvInverterAge = computed(() => {
  const year = Number(existingPv.value.inverter_year || existingPv.value.install_year)
  if (!year) return 0
  return Math.max(0, new Date().getFullYear() - year)
})
const annualEfficiencyDefault = computed(() => (
  HOT_WATER_ANNUAL_EFFICIENCY[energyDraft.value.hot_water?.source] ?? 1
))
const heatPumpUsesFuel = computed(() => (
  Boolean(energyDraft.value.heat_pump?.use_fuel_demand)
  && heatPumpMode() !== 'none'
  && hotWaterFuel.value.active
  && !['none', 'heat_pump'].includes(energyDraft.value.hot_water?.source)
))
const mobilityPreview = computed(() => mobilitySummary(energyDraft.value))
const demandErrors = computed(() => validateEnergy(energyDraft.value))
// Inselanlage (08.12.26): kein Netz, keine Einspeisung, Ersatzstrom statt Netzbezug.
const offGrid = computed(() => energyDraft.value.grid_connection === 'off_grid')
function setGridConnection(value) {
  energyDraft.value.grid_connection = value === 'off_grid' ? 'off_grid' : 'grid'
  if (value === 'off_grid') {
    // Börsentarif und Einspeisung ergeben ohne Netz keinen Sinn.
    energyDraft.value.tariff.type = 'fixed'
  } else if (Number(energyDraft.value.tariff.retail_ct_kwh) < 5) {
    energyDraft.value.tariff.retail_ct_kwh = 5
  }
}
const countryOptions = [
  { code: 'AT', label: 'Österreich' },
  { code: 'DE', label: 'Deutschland' },
]
const hotWaterHeatPumpSelected = computed(() => (
  energyDraft.value.hot_water?.source === 'heat_pump'
  || energyDraft.value.hot_water?.device === 'heat_pump'
))
const otherLoadDoubleCount = computed(() => (
  hotWaterHeatPumpSelected.value
  && energyDraft.value.other_loads.some((item) => item.kind === 'hot_water_heat_pump')
))

function addOtherLoad(preset) {
  if (energyDraft.value.other_loads.some((item) => item.kind === preset.kind)) return
  // Doppelzählung vermeiden: Die WW-Wärmepumpe steckt schon im
  // Warmwasser-Abschnitt, wenn dort Quelle oder Gerät = Wärmepumpe ist.
  if (preset.kind === 'hot_water_heat_pump' && hotWaterHeatPumpSelected.value) return
  energyDraft.value.other_loads.push({
    kind: preset.kind,
    annual_kwh: preset.annual_kwh,
  })
}

function removeOtherLoad(index) {
  energyDraft.value.other_loads.splice(index, 1)
}

function setExistingPvPresent(value) {
  const existing = energyDraft.value.existing_pv
  existing.present = Boolean(value)
  if (existing.present) {
    if (!existing.install_year) {
      existing.install_year = new Date().getFullYear() - 20
      existing.inverter_year = existing.install_year
    }
    if (!(Number(existing.kwp) > 0)) existing.kwp = 5
    if (!existing.operation) existing.operation = 'surplus'
  }
}

// Balkonkraftwerk (07.12.26): Standardgrößen als Schnellwahl.
const BALCONY_PRESETS = [
  { key: '800', label: '800 W ohne Speicher', kwp: 0.8, battery_kwh: 0 },
  { key: '2000-5', label: '2.000 Wp + 5 kWh Speicher', kwp: 2.0, battery_kwh: 5 },
  { key: '2000-10', label: '2.000 Wp + 10 kWh Speicher', kwp: 2.0, battery_kwh: 10 },
  { key: '2000-15', label: '2.000 Wp + 15 kWh Speicher', kwp: 2.0, battery_kwh: 15 },
]
function setExistingPvKind(kind) {
  const existing = energyDraft.value.existing_pv
  if (existing.kind === kind) return
  existing.kind = kind
  if (kind === 'balcony') {
    applyBalconyPreset(BALCONY_PRESETS[0])
    existing.tilt = 35
    existing.azimuth = 180
  } else {
    existing.kwp = 5
    existing.battery_kwh = 0
    existing.ac_limit_kw = null
  }
}
function applyBalconyPreset(preset) {
  const existing = energyDraft.value.existing_pv
  existing.kwp = preset.kwp
  existing.battery_kwh = preset.battery_kwh
  existing.ac_limit_kw = 0.8
  existing.operation = 'surplus'
}
function balconyPresetActive(preset) {
  const existing = energyDraft.value.existing_pv
  return Number(existing.kwp) === preset.kwp && Number(existing.battery_kwh || 0) === preset.battery_kwh
}

function setExistingPvOperation(value) {
  energyDraft.value.existing_pv.operation = value
}

function setExistingPvRevenueUnit(value) {
  energyDraft.value.existing_pv.feed_in_revenue_unit = value
}

function useApprovedFeedInLimit() {
  const value = Number(existingPvApprovedFeedIn.value)
  if (!(value > 0)) return
  energyDraft.value.feed_in_limit_kw = Math.round(value * 100) / 100
}
const roofPartsActive = computed(() => (planner.value.roof_parts || []).length > 0)
const selectedPartIndex = computed(() => {
  if (!roofPartsActive.value) return -1
  const bySurface = surfacePartIndex(planner.value, selectedSurface.value)
  if (bySurface >= 0) return bySurface
  // Auch ohne passende Flächenauswahl bleibt ein Teil ausgewählt, damit die
  // Kacheln und Regler nie versehentlich das ganze Haus bearbeiten.
  return 0
})
const selectedPart = computed(() => (
  selectedPartIndex.value >= 0 ? planner.value.roof_parts[selectedPartIndex.value] : null
))
const activeRoof = computed(() => selectedPart.value || planner.value.roof)
const selectedSurfaceRoofType = computed(() => (
  roofPartForSurface(planner.value, selectedSurface.value)?.type || planner.value.roof.type
))
const roofDecomposition = computed(() => {
  const polygon = planner.value.own_building?.polygon
  if (!polygon || polygon.length < 3 || roofPartsActive.value || roofSuggestionDismissed.value) return null
  try {
    return decomposeRoofPolygon(polygon, planner.value.roof)
  } catch {
    return null
  }
})
const roofSuggestionLabel = computed(() => {
  const count = roofDecomposition.value?.parts?.length || 0
  if (!count) return ''
  return count === 2 ? 'L-förmig' : 'T- oder U-förmig'
})
const roofSuggestionPreview = computed(() => {
  const parts = roofDecomposition.value?.parts || []
  if (!parts.length) return null
  const points = parts.flatMap((part) => part.polygon_local || [])
  if (!points.length) return null
  // Dieselbe Draufsicht-Abbildung wie im Hausplan: y wird gespiegelt, damit
  // Norden oben liegt und die L-Form nicht auf dem Kopf steht.
  const layout = planViewLayout(points, 320, 180, 26)
  if (!layout) return null
  const northX = layout.width - 18
  return {
    viewBox: `0 0 ${layout.width} ${layout.height}`,
    parts: parts.map((part, index) => ({
      id: part.id,
      color: roofPartColor(index),
      points: (part.polygon_local || [])
        .map(([x, y]) => layout.project([x, y]).join(','))
        .join(' '),
    })),
    north: {
      x: northX,
      arrow: `${northX - 3.5},${15} ${northX + 3.5},${15} ${northX},${7}`,
      line: { x1: northX, y1: 24, x2: northX, y2: 15 },
      text: { x: northX, y: 34 },
    },
  }
})
const busy = computed(() => (
  props.saving
  || applyBusy.value
  || obstaclesBusy.value
  || osmLoading.value
  || plannerInverterBusy.value
  || energyBusy.value
  || sizingLoading.value
  || applyingVariant.value
))
const busyLabel = computed(() => {
  if (proposalsBusyText.value) return proposalsBusyText.value
  if (sizingLoading.value) return 'Jahressimulation läuft…'
  if (applyingVariant.value) return 'Variante wird übernommen…'
  if (energyBusy.value) return 'Bedarf wird gespeichert…'
  if (osmLoading.value) return 'Gebäude werden geladen…'
  if (obstaclesBusy.value) return 'Hindernisse werden berechnet…'
  if (applyBusy.value) return 'Werte werden übertragen…'
  return 'Speichert…'
})

// ---------------------------------------------------------------------------
// Schritt 3: Modul & Wechselrichter
// ---------------------------------------------------------------------------
const plannerModuleType = computed(() => (
  moduleTypeById(planner.value, planner.value.module_type_id)
  || planner.value.module_types[0]
  || null
))
const plannerInverterMode = computed(() => {
  if (planner.value.inverter_template_id) return 'template'
  if (planner.value.inverter_id) return 'existing'
  return 'none'
})
const plannerSelectedTemplate = computed(() => (
  INVERTER_TEMPLATES.find((item) => item.id === planner.value.inverter_template_id) || null
))
const plannerExistingInverter = computed(() => (
  (props.site.inverters || []).find((item) => item.id === planner.value.inverter_id) || null
))
function formatAcKw(value) {
  return Number(value || 0).toLocaleString('de-DE', { maximumFractionDigits: 1 })
}
const resultInverterInfo = computed(() => {
  const template = plannerSelectedTemplate.value
  if (plannerInverterMode.value === 'template' && template) {
    const name = `${template.manufacturer || ''} ${template.model || ''}`.trim()
      || template.id
    const ac = Number(template.ac_power_kw) || 0
    const batteryLabel = template.battery === 'hybrid'
      ? 'Hybrid'
      : template.battery === 'battery_ready'
        ? 'Akku-Anschluss nachrüstbar'
        : ''
    const backupLabel = inverterHasBattery(template)
      ? (template.backup === true ? 'Notstrom-Ausgang' : 'Notstrom-Ausgang prüfen')
      : ''
    return {
      name,
      acPowerKw: ac,
      batteryLabel,
      backupLabel,
      label: [name, `${formatAcKw(ac)} kW`, batteryLabel, backupLabel].filter(Boolean).join(' · '),
    }
  }
  const existing = plannerExistingInverter.value
  if (plannerInverterMode.value === 'existing' && existing) {
    const ac = Number(existing.ac_power_kw) || 0
    return {
      name: existing.name,
      acPowerKw: ac,
      batteryLabel: 'Bestandsanlage',
      backupLabel: '',
      label: `${existing.name} · ${formatAcKw(ac)} kW · Bestandsanlage`,
    }
  }
  return null
})
const occupiedSurfaceCount = computed(() => planner.value.surfaces.filter((surface) => (
  surfaceModuleGrid(planner.value, surface).count > 0
)).length)
const filteredPlannerTemplates = computed(() => filterInverterTemplates(
  INVERTER_TEMPLATES,
  { query: plannerTemplateSearch.value, range: plannerTemplateRange.value },
))
const plannerTemplateColumns = computed(() => splitInverterTemplates(filteredPlannerTemplates.value))
const plannerSelectedTemplateGroup = computed(() => (
  plannerSelectedTemplate.value
    ? inverterBatteryGroup(plannerSelectedTemplate.value)
    : ''
))
const plannerSourceInfo = computed(() => inverterSourceInfo(plannerSelectedTemplate.value))
const plannerSecondaryHint = computed(() => inverterSecondaryHint(plannerSelectedTemplate.value))
const plannerTemplateGroups = computed(() => INVERTER_MAIN_GROUPS.map((group) => ({
  ...group,
  templates: group.value === 'with_battery'
    ? plannerTemplateColumns.value.withBattery
    : plannerTemplateColumns.value.withoutBattery,
})))
const plannerVictronChargerTemplates = computed(() => (
  INVERTER_TEMPLATES.filter((template) => inverterBatteryType(template) === 'charger')
))
const plannerSelectedVictronChargers = computed(() => {
  const wanted = new Set(plannerVictronChargerIds.value)
  return plannerVictronChargerTemplates.value.filter((template) => wanted.has(template.id))
})
const plannerSelectedIsBatteryInverter = computed(() => (
  inverterBatteryType(plannerSelectedTemplate.value) === 'battery_inverter'
))
const plannerNoPvHint = computed(() => inverterNoPvWarning(plannerSelectedTemplate.value))
const plannerVictronVoltageLimit = computed(() => {
  const limits = plannerSelectedVictronChargers.value
    .map((template) => Number(template.max_dc_voltage_v))
    .filter((value) => Number.isFinite(value) && value > 0)
  return limits.length ? Math.min(...limits) : null
})
const plannerWantedBatteryKwh = computed(() => Math.max(
  targetBatteryKwh.value,
  Number(batteryDraft.value?.capacity_kwh) || 0,
  Number(energyDraft.value.goal?.max_battery_kwh) || 0,
))
const plannerBackupGoal = computed(() => energyDraft.value.goal?.primary === 'backup')
const plannerBatteryHint = computed(() => inverterBatteryWarning(
  plannerSelectedTemplate.value,
  { batteryKwh: plannerWantedBatteryKwh.value, backup: plannerBackupGoal.value },
))
const plannerBackupHint = computed(() => inverterBackupWarning(
  plannerSelectedTemplate.value,
  { backup: plannerBackupGoal.value },
))
const existingPvPresent = computed(() => Boolean(energyDraft.value.existing_pv?.present))
const voltageLimit = computed(() => {
  const existing = plannerExistingInverter.value?.max_dc_voltage_v
  if (existing) return Number(existing)
  const template = plannerSelectedTemplate.value?.max_dc_voltage_v
  if (template) return Number(template)
  // MultiPlus-II/Quattro haben keinen PV-Eingang: Es gilt der Laderegler.
  if (plannerVictronVoltageLimit.value !== null) return plannerVictronVoltageLimit.value
  const plannerLimit = Number(planner.value.design_max_voltage_v)
  return Number.isFinite(plannerLimit) && plannerLimit > 0 ? plannerLimit : null
})
const voltageLimitKnown = computed(() => voltageLimit.value !== null)
const plannerMaxSeries = computed(() => (
  plannerModuleType.value
    ? maxModulesPerString(
      plannerModuleType.value,
      voltageLimit.value,
      Number(props.site.design_min_temp_c ?? -20),
    )
    : null
))
const step3Valid = computed(() => Boolean(
  plannerModuleType.value && voltageLimitKnown.value,
))
const designVoltageRequired = computed(() => !voltageLimitKnown.value)

// ---------------------------------------------------------------------------
// „Dach nach Vorschlag belegen“: Wechselrichter-Grenze und Ziel
// ---------------------------------------------------------------------------
const plannerTemplateInverter = computed(() => {
  const template = plannerSelectedTemplate.value
  if (!template) return null
  return (props.site.inverters || []).find((item) => item.template_id === template.id) || null
})
const autoLayoutInverter = computed(() => {
  if (plannerInverterMode.value === 'existing') return plannerExistingInverter.value
  if (plannerInverterMode.value !== 'template') return null
  const created = plannerTemplateInverter.value
  if (created) {
    // Vorschau mit den Werten der aktuellen Vorlage (gespeichert wird beim
    // Übernehmen über ensurePlannerInverter).
    const template = plannerSelectedTemplate.value
    if (!template) return created
    const copy = deepClone(created)
    syncInverterWithTemplate(props.site, copy, template)
    return copy
  }
  const template = plannerSelectedTemplate.value
  if (!template) return null
  // Vorschau vor dem Anlegen: MPPT-IDs nur vorläufig; in Schritt 5 ist der
  // Wechselrichter bereits angelegt und die echten IDs werden verwendet.
  return {
    ...template,
    mppts: (template.mppts || []).map((mppt, index) => ({
      ...mppt,
      id: `template_${template.id}_${index + 1}`,
      name: `MPPT ${index + 1}`,
    })),
  }
})
const inverterPvLimit = computed(() => {
  if (plannerInverterMode.value === 'template') {
    return inverterPvPowerLimit({
      ac_power_kw: plannerSelectedTemplate.value?.ac_power_kw,
      max_pv_power_kw: plannerSelectedTemplate.value?.max_pv_power_kw,
    })
  }
  if (plannerInverterMode.value === 'existing') {
    return inverterPvPowerLimit({
      ac_power_kw: plannerExistingInverter.value?.ac_power_kw,
      max_pv_power_kw: plannerExistingInverter.value?.max_pv_power_kw,
    })
  }
  return null
})
const inverterPvLimitText = computed(() => {
  const limit = inverterPvLimit.value
  if (!limit) return ''
  const source = limit.source === 'datasheet'
    ? 'Datenblatt'
    : 'Annahme 130 % – Datenblatt prüfen'
  return `Dieser Wechselrichter verträgt bis ca. ${nf(limit.kwp, 1)} kWp an Modulen (${source}).`
})
const autoLayoutMissing = computed(() => {
  const missing = []
  if (autoLayoutTargetMode.value !== 'maximize' && !(targetKwp.value > 0)) {
    missing.push('Ziel aus Schritt 1 oder 7 übernehmen')
  }
  if (!plannerModuleType.value) missing.push('Modultyp wählen')
  if (!autoLayoutInverter.value) missing.push('Wechselrichter wählen')
  else if (!(autoLayoutInverter.value.mppts || []).length) {
    missing.push('Wechselrichter mit MPPT wählen')
  }
  if (!voltageLimitKnown.value) missing.push('maximale DC-Spannung eintragen')
  return missing
})
const autoLayoutReady = computed(() => autoLayoutMissing.value.length === 0)
const step1InverterHint = computed(() => {
  const kwp = Number(step1Result.value?.recommendation?.pv_kwp?.base || 0)
  if (!(kwp > 0) || step1RecoStale.value) return null
  const low = Math.max(3, Math.round(kwp * 0.75))
  const high = Math.max(low + 1, Math.round(kwp))
  return {
    low,
    high,
    text: `Dafür passt ein Hybrid-Wechselrichter um ${low}–${high} kW.`,
  }
})

const effectiveMppts = computed(() => {
  const list = []
  for (const inverter of props.site.inverters || []) {
    for (const mppt of inverter.mppts || []) {
      list.push({
        mppt,
        inverter,
        inputCount: Math.max(1, Math.min(8, Math.round(Number(mppt.input_count ?? inverter.inputs_per_mppt) || 2))),
        label: `${inverter.name} · ${mppt.name}`,
      })
    }
  }
  return list
})
const availableInputs = computed(() => {
  const list = []
  for (const entry of effectiveMppts.value) {
    for (let slot = 1; slot <= entry.inputCount; slot += 1) {
      list.push({
        value: `${entry.mppt.id}::${slot}`,
        mpptId: entry.mppt.id,
        inputIndex: slot,
        label: `${entry.inverter.name} · ${entry.mppt.name} · Anschluss ${slot}`,
        mppt: entry.mppt,
        inverter: entry.inverter,
      })
    }
  }
  return list
})

function stringLimits(inverter, mppt) {
  return {
    max_voltage_v: inverter?.max_dc_voltage_v ?? planner.value.design_max_voltage_v,
    mppt_max_v: mppt?.mppt_max_v ?? inverter?.mppt_max_v,
    max_input_current_a: mppt?.max_input_current_a ?? inverter?.max_input_current_a,
    max_short_circuit_current_a: mppt?.max_short_circuit_current_a
      ?? inverter?.max_short_circuit_current_a,
    design_min_temp_c: Number(props.site.design_min_temp_c ?? -20),
    cold_sunny_cell_temp_c: Number(props.site.cold_sunny_cell_temp_c ?? 0),
    design_max_cell_temp_c: Number(props.site.design_max_cell_temp_c ?? 70),
  }
}

const surfaceInfos = computed(() => (planner.value.surfaces || []).map((surface) => {
  const grid = surfaceModuleGrid(planner.value, surface)
  const moduleType = moduleTypeById(planner.value, surface.module_type_id)
    || plannerModuleType.value
  const count = Math.max(0, Number(grid.count) || 0)
  const suggestion = count > 0 && moduleType
    ? suggestLayout(
      count,
      moduleType,
      {
        max_voltage_v: voltageLimit.value,
        mppt_max_v: autoLayoutInverter.value?.mppt_max_v
          ?? plannerSelectedTemplate.value?.mppt_max_v
          ?? (plannerExistingInverter.value?.mppts?.[0]?.mppt_max_v),
        design_min_temp_c: Number(props.site.design_min_temp_c ?? -20),
        cold_sunny_cell_temp_c: Number(props.site.cold_sunny_cell_temp_c ?? 0),
        design_max_cell_temp_c: Number(props.site.design_max_cell_temp_c ?? 70),
      },
      availableInputs.value.length || null,
    )
    : null
  const maxPerString = moduleType
    ? maxModulesPerString(
      moduleType,
      voltageLimit.value,
      Number(props.site.design_min_temp_c ?? -20),
    )
    : null
  const wanted = Math.round(Number(surface.string_count) || 0)
  if (suggestion && wanted >= 1 && count > 0) {
    // Der Nutzer gibt die Stringzahl selbst vor (z. B. 2 × 9 statt 1 × 18).
    const strings = Math.min(wanted, count)
    const base = Math.floor(count / strings)
    const remainder = count % strings
    const distribution = Array.from({ length: strings }, (_, index) => base + (index < remainder ? 1 : 0))
    const longest = Math.max(...distribution)
    let hint = ''
    if (remainder) {
      hint = `${count} Module lassen sich nicht gleichmäßig auf ${strings} Strings verteilen `
        + `(${distribution.join(' / ')}). Parallele Strings am selben MPPT müssen gleich lang sein – `
        + 'lass Module weg oder wähle eine andere Stringzahl. Oder ergänze/entferne Module per Ziehen '
        + "bzw. 'Modul hinzufügen', bis sie gleichmäßig aufgehen."
    } else if (maxPerString !== null && longest > maxPerString) {
      hint = `${longest} Module pro String sind zu viele (max. ${maxPerString}) – wähle mehr Strings.`
    } else if (suggestion.max_modules_per_string_mppt
      && longest > suggestion.max_modules_per_string_mppt) {
      hint = `${longest} Module in Reihe liegen an kalten, sonnigen Tagen über dem MPPT-Bereich `
        + `(max. ${suggestion.max_modules_per_string_mppt} für den Arbeitsbereich) – `
        + '1 Modul weniger pro String wäre optimal; die harte Voc-Grenze ist noch nicht erreicht.'
    }
    suggestion.distribution = distribution
    suggestion.strings_parallel = strings
    suggestion.modules_per_string = longest
    suggestion.hint = hint
  }
  return { surface, grid, moduleType, count, suggestion, maxPerString }
}))
const surfaceInfoById = computed(() => new Map(
  surfaceInfos.value.map((info) => [info.surface.id, info]),
))

const plannedStrings = computed(() => {
  const list = []
  const reports = stringShadowReports.value || {}
  for (const info of surfaceInfos.value) {
    if (!info.suggestion || !info.count) continue
    const distribution = info.suggestion.distribution?.length
      ? info.suggestion.distribution
      : [info.count]
    const gridModules = reports[info.surface.id]?.modules
      || moduleKeysFromGrid(info.grid)
    const mapping = Array.isArray(info.surface.string_modules)
      ? info.surface.string_modules
      : []
    // Eine gespeicherte Zuordnung gilt nur, solange sie noch alle aktuellen
    // Module genau einmal abdeckt. Sonst bleibt der reihenweise Vorschlag.
    const manual = mapping.length >= 2 && stringModulesAreCurrent(mapping, gridModules)
    const entries = manual
      ? mapping.map((entry) => ({
        modules: entry.modules.length,
        moduleKeys: entry.modules,
        storedMpptId: entry.mppt_id || null,
        storedInputIndex: entry.input_index || null,
      }))
      : distribution.map((modules) => ({
        modules: Math.max(0, Number(modules) || 0),
        moduleKeys: [],
        storedMpptId: null,
        storedInputIndex: null,
      }))
    entries.forEach((entry, index) => {
      const storedValue = entry.storedMpptId && entry.storedInputIndex
        ? `${entry.storedMpptId}::${entry.storedInputIndex}`
        : ''
      list.push({
        key: `${info.surface.id}:${index}`,
        surfaceId: info.surface.id,
        surfaceName: info.surface.name,
        modules: Math.max(0, Number(entry.modules) || 0),
        moduleKeys: entry.moduleKeys,
        storedAssignmentValue: storedValue,
        surfaceMpptId: info.surface.mppt_id || null,
        moduleType: info.moduleType,
        maxPerString: info.maxPerString,
        manualMapping: manual,
      })
    })
  }
  return list
})

const resolvedStrings = computed(() => {
  const overrides = stringAssignments.value
  const byValue = new Map(availableInputs.value.map((entry) => [entry.value, entry]))
  const stored = new Set(
    plannedStrings.value
      .map((item) => item.storedAssignmentValue)
      .filter((value) => value && byValue.has(value)),
  )
  const used = new Set([
    ...Object.values(overrides).filter(Boolean),
    ...stored,
  ])
  const fallback = availableInputs.value.filter((entry) => !used.has(entry.value))
  const taken = new Set()
  return plannedStrings.value.map((item) => {
    const storedValue = item.storedAssignmentValue && byValue.has(item.storedAssignmentValue)
      ? item.storedAssignmentValue
      : ''
    let chosenValue = overrides[item.key] || storedValue
    // Ohne eigene Zuordnung zuerst die Anschlüsse des MPPT nehmen, an dem die
    // Fläche hängt (z. B. nach „Auf Wechselrichter übertragen“), statt einfach
    // den ersten freien Anschluss irgendeines Wechselrichters.
    if (!chosenValue && item.surfaceMpptId) {
      chosenValue = fallback.find((entry) => !taken.has(entry.value) && entry.mpptId === item.surfaceMpptId)?.value || ''
    }
    if (!chosenValue) chosenValue = fallback.find((entry) => !taken.has(entry.value))?.value || null
    if (chosenValue) taken.add(chosenValue)
    const assignment = chosenValue ? byValue.get(chosenValue) || null : null
    return {
      ...item,
      assignment,
      assignmentValue: assignment?.value || '',
      mpptId: assignment?.mpptId || null,
      inputIndex: assignment?.inputIndex || null,
    }
  })
})

// ---- Strings je Fläche: Farben + Kennzahlen (06.12.26) ----
const STRING_COLORS = ['#1d4ed8', '#ea580c', '#059669', '#9333ea', '#dc2626', '#0891b2', '#ca8a04', '#db2777']
// Modul-Schlüssel 'flächenId|cell:r:c' bzw. 'flächenId|free:id' -> String-Index
const moduleStringIndex = computed(() => {
  const map = new Map()
  for (const surface of planner.value.surfaces || []) {
    const strings = resolvedStrings.value.filter((item) => item.surfaceId === surface.id)
    if (strings.length < 2) continue
    const modules = moduleKeysFromGrid(surfaceModuleGrid(planner.value, surface))
    const chunks = splitModulesByStrings(modules, strings.map((item) => ({
      modules: item.modules,
      moduleKeys: item.moduleKeys,
    })))
    chunks.forEach((chunk, index) => {
      for (const module of chunk) map.set(`${surface.id}|${module.key}`, index)
    })
  }
  return map
})
// Verkabelung je String (08.12.26): gestrichelte Linie in Verschaltungs-
// reihenfolge (Schlange), Plus am Anfang, Minus am Ende.
const showWiring = ref(true)
const surfaceWiring = computed(() => {
  const surface = selectedSurface.value
  const preview = surfacePreview.value
  if (!surface || !preview?.modules?.length || !showWiring.value) return []
  const groups = new Map()
  for (const module of preview.modules) {
    if (module.state !== 'usable') continue
    const key = `cell:${module.row}:${module.col}`
    const index = moduleStringIndex.value.get(`${surface.id}|${key}`) ?? 0
    if (!groups.has(index)) groups.set(index, [])
    groups.get(index).push({ ...module, kind: 'cell', key })
  }
  const all = [...groups.values()].flat()
  const middleX = all.reduce((sum, module) => sum + module.x + module.width / 2, 0) / Math.max(1, all.length)
  const centerOf = (module) => [module.x + module.width / 2, module.y + module.height / 2]
  return [...groups.entries()].sort((a, b) => a[0] - b[0]).map(([index, modules]) => {
    // Anschluss (Plus/Minus) an die Seite zur Dachmitte legen – dort laufen
    // die Kabel zum Wechselrichter zusammen.
    const normal = stringWiringOrder(modules)
    const flipped = stringWiringOrder(modules.map((module) => ({ ...module, col: -Number(module.col) })))
    const ordered = Math.abs(centerOf(flipped[0])[0] - middleX) < Math.abs(centerOf(normal[0])[0] - middleX)
      ? flipped
      : normal
    const centers = ordered.map(centerOf)
    const size = Math.min(...ordered.map((module) => Math.min(module.width, module.height)))
    return {
      index,
      points: centers.map(([x, y]) => `${x.toFixed(3)},${y.toFixed(3)}`).join(' '),
      plus: centers[0],
      minus: centers[centers.length - 1],
      radius: Math.max(0.06, Math.min(0.16, size * 0.16)),
    }
  }).filter((item) => item.points)
})

function moduleStringColor(surfaceId, key, fallback = '#1d4ed8') {
  const index = moduleStringIndex.value.get(`${surfaceId}|${key}`)
  return index === undefined ? fallback : STRING_COLORS[index % STRING_COLORS.length]
}
const selectedSurfaceStrings = computed(() => {
  const surface = selectedSurface.value
  if (!surface) return []
  const tMin = Number(props.site.design_min_temp_c ?? -20)
  const tHot = Number(props.site.design_max_cell_temp_c ?? 70)
  return resolvedStrings.value
    .filter((item) => item.surfaceId === surface.id && Number(item.modules) > 0)
    .map((item, index) => {
      const module = normalizeModuleData(item.moduleType)
      const n = Number(item.modules)
      return {
        key: item.key,
        index,
        color: STRING_COLORS[index % STRING_COLORS.length],
        modules: n,
        kwp: n * Number(module.wp || 0) / 1000,
        vmpStc: module.vmp_v ? n * module.vmp_v : null,
        vmpHot: vmpAtTemperature(module, n, tHot),
        vocCold: vocColdVoltage(module, n, tMin),
        tMin,
        tHot,
        mppt: item.assignment?.label || '',
      }
    })
})

const stringPlanKwp = computed(() => surfaceInfos.value.reduce((sum, info) => (
  sum + (info.count || 0) * Number(info.moduleType?.wp || 0) / 1000
), 0))
const stringOverall = computed(() => {
  const statuses = mpptPreviews.value.map((preview) => preview.result.overall)
  if (!statuses.length) return 'unknown'
  if (statuses.includes('error')) return 'error'
  if (statuses.includes('warn')) return 'warn'
  if (statuses.includes('ok')) return 'ok'
  return 'unknown'
})
const stringPlanAlternatives = computed(() => inverterAlternatives(
  INVERTER_TEMPLATES,
  stringPlanKwp.value,
  effectiveMppts.value.length,
  3,
))

const mpptPreviews = computed(() => {
  const groups = new Map()
  for (const item of resolvedStrings.value) {
    if (!item.mpptId) continue
    if (!groups.has(item.mpptId)) groups.set(item.mpptId, [])
    groups.get(item.mpptId).push(item)
  }
  const list = []
  for (const [mpptId, strings] of groups.entries()) {
    const entry = effectiveMppts.value.find((item) => item.mppt.id === mpptId)
    if (!entry) continue
    const inputs = strings.map((item, index) => normalizeStringInput({
      id: `${mpptId}_in_${item.inputIndex || index + 1}`,
      module_type: item.moduleType,
      modules: item.modules,
      surface_id: item.surfaceId,
    }, index + 1))
    const synthetic = { ...entry.mppt, inputs, input_count: entry.inputCount }
    list.push({
      mppt: entry.mppt,
      inverter: entry.inverter,
      strings,
      result: checkMpptStrings(synthetic, entry.inverter, { ...props.site, planner: planner.value }),
    })
  }
  return list
})

function surfaceStatus(surfaceId) {
  const info = surfaceInfoById.value.get(surfaceId)
  if (!info) return { tone: 'unknown', label: '–', message: 'Keine Fläche.' }
  const strings = resolvedStrings.value.filter((item) => item.surfaceId === surfaceId)
  if (!info.count) {
    return {
      tone: 'unknown',
      label: 'leer',
      message: 'Noch keine Module auf dieser Fläche.',
      suggestion: info.suggestion,
      maxPerString: info.maxPerString,
    }
  }
  if (!info.moduleType || !voltageLimitKnown.value) {
    return {
      tone: 'warn',
      label: 'offen',
      message: !info.moduleType
        ? 'Kein Modultyp gewählt.'
        : 'Spannungsgrenze fehlt – in Schritt 4 eintragen.',
      suggestion: info.suggestion,
      maxPerString: info.maxPerString,
    }
  }
  const overVoltage = strings.some((item) => (
    info.maxPerString !== null && item.modules > info.maxPerString
  ))
  const unassigned = strings.some((item) => !item.assignment)
  const assignedError = strings.some((item) => item.mpptId && mpptPreviews.value
    .find((preview) => preview.mppt.id === item.mpptId)?.result.overall === 'error')
  const infeasible = info.suggestion && info.suggestion.feasible === false
  const hint = info.suggestion?.hint || ''
  if (overVoltage || assignedError || infeasible || (unassigned && effectiveMppts.value.length)) {
    const reason = overVoltage
      ? `Mindestens ein String überschreitet die Spannungsgrenze (max. ${info.maxPerString} Module).`
      : assignedError
        ? 'Ein zugeordneter String verletzt die Prüfgrenzen am MPPT.'
        : unassigned && !hint
          ? (() => {
            const planned = resolvedStrings.value.length
            const slots = availableInputs.value.length
            return `Es sind ${planned} Strings geplant, der Wechselrichter hat aber nur ${slots} Anschlüsse. `
              + 'Weniger Strings planen (Auswahl „Strings auf dieser Fläche“) oder einen Wechselrichter mit mehr '
              + 'Anschlüssen wählen – z. B. gibt es manche Geräte als 3- und als 4-String-Version (Steckerpaare zählen).'
          })()
          : hint || 'Die Module passen nicht auf die verfügbaren Anschlüsse.'
    return {
      tone: 'error',
      label: 'rot',
      message: `${info.count} Module – ${reason}`,
      suggestion: info.suggestion,
      maxPerString: info.maxPerString,
    }
  }
  const tooManyForOne = info.maxPerString !== null && info.count > info.maxPerString
  const allAssigned = strings.length > 0 && strings.every((item) => item.assignment)
  if (tooManyForOne && !allAssigned) {
    // Noch nicht verschaltet: als einzelner String wäre das eine Überspannung,
    // die den Wechselrichter zerstören kann – deshalb rot, nicht nur ein Hinweis.
    const limit = Math.round(Number(voltageLimit.value) || 0)
    const tMin = Math.round(Number(props.site.design_min_temp_c ?? -20))
    return {
      tone: 'error',
      label: 'rot',
      message: `${info.count} Module dürfen nicht in einen String – bei ${tMin} °C über `
        + `${limit ? `${limit} V` : 'der Spannungsgrenze'}, das kann den Wechselrichter zerstören `
        + `(max. ${info.maxPerString} pro String). Aufteilen: `
        + `${info.suggestion?.strings_parallel || '?'} × ${info.suggestion?.modules_per_string || '?'}`
        + ' und jeden String einem eigenen Anschluss zuordnen.',
      suggestion: info.suggestion,
      maxPerString: info.maxPerString,
    }
  }
  // Knapp an der Grenze (über 95 %): technisch erlaubt, aber ohne Reserve für
  // Kälte unter der Auslegungstemperatur – deshalb gelb.
  const limitV = Number(voltageLimit.value) || 0
  const tMinNear = Number(props.site.design_min_temp_c ?? -20)
  const longestString = strings.reduce((max, item) => Math.max(max, Number(item.modules) || 0), 0)
  const vocLongest = info.moduleType && longestString
    ? vocColdVoltage(normalizeModuleData(info.moduleType), longestString, tMinNear)
    : null
  if (limitV && vocLongest !== null && vocLongest > limitV * 0.95) {
    return {
      tone: 'warn',
      label: 'gelb',
      message: `${info.count} Module – ${longestString} Module pro String ergeben bei `
        + `${Math.round(tMinNear)} °C ${Math.round(vocLongest)} V, knapp unter der Grenze von `
        + `${Math.round(limitV)} V (über 95 %). Bei noch tieferen Temperaturen riskant – `
        + 'besser ein Modul pro String weniger oder mehr Strings.',
      suggestion: info.suggestion,
      maxPerString: info.maxPerString,
    }
  }
  if (strings.length > 1) {
    const layout = strings.map((item) => item.modules)
    const same = layout.every((value) => value === layout[0])
    return {
      tone: 'ok',
      label: 'grün',
      message: `${info.count} Module als ${same ? `${layout.length} × ${layout[0]}` : layout.join(' + ')} `
        + `verschaltet – passt (max. ${info.maxPerString ?? '–'} pro String).`,
      suggestion: info.suggestion,
      maxPerString: info.maxPerString,
    }
  }
  return {
    tone: 'ok',
    label: 'grün',
    message: `${info.count} Module – passt in einen String (max. ${info.maxPerString ?? '–'}).`,
    suggestion: info.suggestion,
    maxPerString: info.maxPerString,
  }
}

function surfaceBadgeClass(tone) {
  if (tone === 'ok') return 'badge-green'
  if (tone === 'warn') return 'badge-amber'
  if (tone === 'error') return 'badge-red'
  return 'badge-neutral'
}

function surfaceMessageClass(tone) {
  if (tone === 'error') return 'text-red-700 dark:text-red-300'
  if (tone === 'warn') return 'text-amber-700 dark:text-amber-300'
  if (tone === 'ok') return 'text-emerald-700 dark:text-emerald-300'
  return 'text-faint'
}

function stringAssignmentOptions(currentValue) {
  const used = new Set(Object.values(stringAssignments.value).filter(Boolean))
  return availableInputs.value.filter((entry) => entry.value === currentValue || !used.has(entry.value))
}

function setStringAssignment(key, event) {
  const value = String(event.target.value || '')
  const next = { ...stringAssignments.value }
  if (value) next[key] = value
  else delete next[key]
  stringAssignments.value = next
}

function setSurfaceStringCount(surface, event) {
  const value = Math.round(Number(event.target.value) || 0)
  surface.string_count = value >= 1 ? value : null
  // Eine gespeicherte Modul→String-Zuordnung passt nicht mehr zur neuen
  // Stringzahl und wird deshalb verworfen (nur lokal, bis zum Speichern).
  surface.string_modules = []
  // Zuordnungen dieser Fläche neu vorschlagen lassen, weil sich die Strings ändern.
  const prefix = `${surface.id}:`
  const next = {}
  for (const [key, assignment] of Object.entries(stringAssignments.value)) {
    if (!key.startsWith(prefix)) next[key] = assignment
  }
  stringAssignments.value = next
}

function applySuggestedStrings() {
  for (const surface of planner.value.surfaces || []) surface.string_modules = []
  stringAssignments.value = {}
  stringPlanPreview.value = null
  toast.success('Vorschlag übernommen. Du kannst jeden String noch von Hand zuordnen.')
}

function currentStringPlanInverter() {
  if (plannerInverterMode.value === 'template' && plannerSelectedTemplate.value) {
    const template = plannerSelectedTemplate.value
    if (inverterBatteryType(template) === 'battery_inverter') {
      const chargers = plannerSelectedVictronChargers.value
      if (!chargers.length) return null
      const maxVoltage = Math.min(...chargers.map((charger) => (
        Number(charger.max_dc_voltage_v) || Number.POSITIVE_INFINITY
      )))
      const minVoltage = Math.max(...chargers.map((charger) => (
        Number(charger.mppt_min_v) || 0
      )))
      const startVoltage = Math.max(...chargers.map((charger) => (
        Number(charger.start_voltage_v) || 0
      )))
      // Nach dem Anlegen im Planer die echten MPPT-IDs der Laderegler nutzen.
      const actualMppts = (props.site.inverters || [])
        .filter((inverter) => (
          plannerVictronChargerIds.value.includes(String(inverter.template_id || ''))
          && (inverter.mppts || []).length
        ))
        .flatMap((inverter) => inverter.mppts)
      return {
        name: `${template.manufacturer} ${template.model} + Laderegler`,
        max_dc_voltage_v: Number.isFinite(maxVoltage) ? maxVoltage : null,
        mppt_min_v: minVoltage || null,
        mppt_max_v: null,
        start_voltage_v: startVoltage || null,
        mppts: actualMppts.length
          ? actualMppts
          : chargers.flatMap((charger) => (charger.mppts || []).map((mppt, index) => ({
            ...mppt,
            id: `${charger.id}-mppt-${index + 1}`,
            name: `${charger.model} · MPPT ${index + 1}`,
          }))),
      }
    }
    return {
      name: `${template.manufacturer} ${template.model}`,
      max_dc_voltage_v: template.max_dc_voltage_v,
      mppt_min_v: template.mppt_min_v,
      mppt_max_v: template.mppt_max_v,
      start_voltage_v: template.start_voltage_v,
      mppts: template.mppts || [],
    }
  }
  if (plannerInverterMode.value === 'existing' && plannerExistingInverter.value) {
    return plannerExistingInverter.value
  }
  return null
}

function buildStringPlan() {
  const inverter = currentStringPlanInverter()
  if (!inverter) {
    toast.info(plannerSelectedIsBatteryInverter.value
      ? 'Wähle in Schritt 4 zuerst mindestens einen SmartSolar-Laderegler.'
      : 'Wähle in Schritt 4 zuerst einen Wechselrichter.')
    return
  }
  const surfaces = surfaceInfos.value
    .filter((info) => info.count > 0 && info.moduleType)
    .map((info) => ({
      id: info.surface.id,
      name: info.surface.name,
      azimuth: info.surface.azimuth,
      tilt: info.surface.tilt,
      modules: info.count,
      module_type: info.moduleType,
    }))
  if (!surfaces.length) {
    toast.info('Lege zuerst Module auf die Flächen.')
    return
  }
  const before = surfaces.map((surface) => ({
    id: surface.id,
    name: surface.name,
    mppt_id: planner.value.surfaces.find((item) => item.id === surface.id)?.mppt_id || null,
    strings: Math.round(Number(
      planner.value.surfaces.find((item) => item.id === surface.id)?.string_count,
    )) || null,
  }))
  if (!Object.keys(stringShadowReports.value).length) runStringShadowReports()
  else if (stringShadowTimer) {
    clearTimeout(stringShadowTimer)
    stringShadowTimer = null
    runStringShadowReports()
  }
  const shadedSurfaceIds = surfaces
    .filter((surface) => surfaceHasRelevantShade(surface.id))
    .map((surface) => surface.id)
  const plan = suggestStringPlan(surfaces, inverter, {
    design_min_temp_c: Number(props.site.design_min_temp_c ?? -20),
    cold_sunny_cell_temp_c: Number(props.site.cold_sunny_cell_temp_c ?? 0),
    design_max_cell_temp_c: Number(props.site.design_max_cell_temp_c ?? 70),
    max_voltage_v: inverter.max_dc_voltage_v ?? planner.value.design_max_voltage_v,
    shaded_surface_ids: shadedSurfaceIds,
  })
  plan.inverter_name = inverter.name || ''
  plan.before = before
  plan.alternatives = inverterAlternatives(
    INVERTER_TEMPLATES,
    String(surfaces.reduce((sum, surface) => (
      sum + surface.modules * Number(surface.module_type?.wp || 0) / 1000
    ), 0)),
    plan.mppts.length,
    3,
  )
  stringPlanPreview.value = plan
}

function confirmStringPlan() {
  const plan = stringPlanPreview.value
  if (!plan) return
  const stringCounts = new Map()
  for (const mppt of plan.mppts) {
    for (const group of mppt.groups || []) {
      for (const unit of group.units || []) {
        for (const surfaceId of unit.surface_ids || []) {
          if (!stringCounts.has(surfaceId)) stringCounts.set(surfaceId, { mpptId: mppt.mppt_id, count: 0 })
          const entry = stringCounts.get(surfaceId)
          entry.count += 1
          if (!entry.mpptId) entry.mpptId = mppt.mppt_id
        }
      }
    }
  }
  for (const surface of planner.value.surfaces) {
    const entry = stringCounts.get(surface.id)
    if (!entry) continue
    surface.mppt_id = entry.mpptId
    surface.string_count = Math.max(1, Math.min(20, entry.count))
    surface.string_modules = []
  }
  stringAssignments.value = {}
  stringPlanPreview.value = null
  toast.success('Verschaltung übernommen. Prüfe die Ampel je MPPT und passe bei Bedarf an.')
}


function buildInputsByMppt() {
  const result = {}
  for (const entry of effectiveMppts.value) {
    const assigned = resolvedStrings.value.filter((item) => item.mpptId === entry.mppt.id)
    if (!assigned.length) continue
    const occupiedBySlot = new Map(assigned.map((item) => [item.inputIndex, item]))
    const defaultModule = plannerModuleType.value || MODEL_FALLBACK
    result[entry.mppt.id] = Array.from({ length: entry.inputCount }, (_, index) => {
      const item = occupiedBySlot.get(index + 1)
      return normalizeStringInput({
        id: `${entry.mppt.id}_in_${index + 1}`,
        module_type: item?.moduleType || defaultModule,
        modules: item?.modules || 0,
        surface_id: item?.surfaceId || null,
        surface_ids: item?.surfaceIds || (item?.surfaceId ? [item.surfaceId] : []),
      }, index + 1)
    })
  }
  return result
}

const MODEL_FALLBACK = normalizeModuleData(MODULE_TEMPLATES[0])

function setPlannerInverterMode(mode) {
  planner.value.inverter_template_id = null
  planner.value.inverter_id = null
  plannerVictronChargerIds.value = []
  if (mode === 'template') {
    // Standard für Neuplanungen: batteriefähige Vorlage (linke Spalte).
    const preferred = INVERTER_TEMPLATES.find((template) => inverterHasBattery(template))
    planner.value.inverter_template_id = preferred?.id || INVERTER_TEMPLATES[0]?.id || null
    if (preferred) {
      const volt = Number(preferred.max_dc_voltage_v)
      if (Number.isFinite(volt) && volt > 0) planner.value.design_max_voltage_v = volt
    }
  } else if (mode === 'existing') {
    planner.value.inverter_id = props.site.inverters?.[0]?.id || null
  }
  planner.value.design_max_voltage_v = planner.value.design_max_voltage_v || null
}

function setPlannerTemplate(event) {
  planner.value.inverter_template_id = String(event.target.value || '') || null
  planner.value.inverter_id = null
  // Max. DC-Spannung aus dem Datenblatt sichtbar ins Feld übernehmen
  const template = INVERTER_TEMPLATES.find((item) => item.id === planner.value.inverter_template_id)
  const volt = Number(template?.max_dc_voltage_v)
  if (Number.isFinite(volt) && volt > 0) planner.value.design_max_voltage_v = volt
  if (inverterBatteryType(template) !== 'battery_inverter') {
    plannerVictronChargerIds.value = []
  }
  if (inverterBatteryType(template) === 'battery_inverter') {
    const chargerVoltage = plannerVictronVoltageLimit.value
    planner.value.design_max_voltage_v = chargerVoltage
  }
}

function togglePlannerVictronCharger(templateId, checked) {
  const id = String(templateId || '')
  if (!id) return
  const next = new Set(plannerVictronChargerIds.value)
  if (checked) next.add(id)
  else next.delete(id)
  plannerVictronChargerIds.value = [...next]
  planner.value.design_max_voltage_v = plannerVictronVoltageLimit.value
}

function setPlannerExistingInverter(event) {
  planner.value.inverter_id = String(event.target.value || '') || null
  planner.value.inverter_template_id = null
  const existing = (props.site.inverters || []).find((item) => item.id === planner.value.inverter_id)
  const volt = Number(existing?.max_dc_voltage_v)
  if (Number.isFinite(volt) && volt > 0) planner.value.design_max_voltage_v = volt
}

function applyModuleToAllSurfaces() {
  if (!plannerModuleType.value) return
  for (const surface of planner.value.surfaces || []) {
    surface.module_type_id = plannerModuleType.value.id
  }
  toast.success('Modultyp für alle Flächen übernommen.')
}

function addPlannerModuleTemplate(template) {
  const moduleType = normalizeModuleType({ ...deepClone(template), id: uid('module') })
  planner.value.module_types.push(moduleType)
  planner.value.module_type_id = moduleType.id
}

function inverterFromTemplate(site, template, inverterIndex) {
  const index = inverterIndex + 1
  const inv = defaultInverter(index, {
    name: `${template.manufacturer} ${template.model}`,
    ac_power_kw: Number(template.ac_power_kw) || 10,
    max_dc_voltage_v: template.max_dc_voltage_v,
    mppt_min_v: template.mppt_min_v,
    mppt_max_v: template.mppt_max_v,
    start_voltage_v: template.start_voltage_v,
    inputs_per_mppt: Math.max(1, Math.min(8, Number(template.mppts?.[0]?.input_count) || 2)),
    template_id: template.id,
    max_input_current_a: template.mppts?.[0]?.max_input_current_a ?? null,
    max_short_circuit_current_a: template.mppts?.[0]?.max_short_circuit_current_a ?? null,
    mppts: [],
  })
  inv.mppts = (template.mppts || []).map((mpptTemplate, mpptIndex) => normalizeMppt(
    defaultMppt(site, mpptIndex + 1, {
      name: `WR ${index} · MPPT ${mpptIndex + 1}`,
      power_kwp: 5,
      input_count: mpptTemplate.input_count,
      max_input_current_a: mpptTemplate.max_input_current_a,
      max_short_circuit_current_a: mpptTemplate.max_short_circuit_current_a,
    }),
    site,
  ))
  return inv
}

// Vorlage wurde aktualisiert (z. B. Deye 20K: 2+1 → 2+2 Strings): die
// elektrischen Werte eines schon angelegten Wechselrichters nachziehen.
// IDs, Namen und Datenquellen bleiben erhalten. 07.12.26
function syncInverterWithTemplate(site, inverter, template) {
  const mpptTemplates = template?.mppts || []
  if (!inverter || !mpptTemplates.length) return false
  let changed = false
  const set = (target, key, value) => {
    if (value === undefined || value === null || value === '') return
    if (target[key] !== value) {
      target[key] = value
      changed = true
    }
  }
  for (const key of ['max_dc_voltage_v', 'mppt_min_v', 'mppt_max_v', 'start_voltage_v']) {
    set(inverter, key, template[key])
  }
  if (!Array.isArray(inverter.mppts)) inverter.mppts = []
  mpptTemplates.forEach((mpptTemplate, mpptIndex) => {
    let mppt = inverter.mppts[mpptIndex]
    if (!mppt) {
      mppt = normalizeMppt(defaultMppt(site, mpptIndex + 1, {
        name: `MPPT ${mpptIndex + 1}`,
        power_kwp: 5,
      }), site)
      inverter.mppts.push(mppt)
      changed = true
    }
    set(mppt, 'input_count', mpptTemplate.input_count)
    set(mppt, 'max_input_current_a', mpptTemplate.max_input_current_a)
    set(mppt, 'max_short_circuit_current_a', mpptTemplate.max_short_circuit_current_a)
  })
  return changed
}

async function ensurePlannerInverter() {
  if (planner.value.design_max_voltage_v === '' || planner.value.design_max_voltage_v === undefined) {
    planner.value.design_max_voltage_v = null
  }
  if (plannerInverterMode.value === 'existing') {
    if (!plannerExistingInverter.value) {
      toast.error('Bitte einen vorhandenen Wechselrichter wählen.')
      return false
    }
    if (!voltageLimitKnown.value) {
      toast.error('Bitte die maximale DC-Spannung eintragen.')
      return false
    }
    return true
  }
  if (plannerInverterMode.value === 'none') {
    if (!voltageLimitKnown.value) {
      toast.error('Bitte die maximale DC-Spannung eintragen – oder einen Wechselrichter wählen.')
      return false
    }
    return true
  }
  const template = plannerSelectedTemplate.value
  if (!template) {
    toast.error('Bitte eine Wechselrichter-Vorlage wählen.')
    return false
  }
  const isBatteryInverter = inverterBatteryType(template) === 'battery_inverter'
  if (isBatteryInverter && !plannerSelectedVictronChargers.value.length) {
    toast.error('Bitte mindestens einen SmartSolar-Laderegler für die PV-Module wählen.')
    return false
  }
  plannerInverterBusy.value = true
  try {
    const next = deepClone(props.site)
    const templates = [template]
    if (isBatteryInverter) templates.push(...plannerSelectedVictronChargers.value)

    const ensured = []
    for (const item of templates) {
      let inverter = next.inverters.find((inv) => inv.template_id === item.id)
      if (!inverter) {
        const placeholderIndex = next.inverters.findIndex((inv) => (
          !(inv.mppts || []).length
          && /platzhalter/i.test(String(inv.name || ''))
        ))
        if (placeholderIndex >= 0) {
          inverter = inverterFromTemplate(next, item, placeholderIndex)
          next.inverters[placeholderIndex] = inverter
        } else {
          inverter = inverterFromTemplate(next, item, next.inverters.length)
          next.inverters.push(inverter)
        }
      } else {
        syncInverterWithTemplate(next, inverter, item)
      }
      ensured.push(inverter)
    }

    const primary = ensured[0]
    const pvTarget = ensured.find((inv) => (inv.mppts || []).length) || primary
    planner.value.inverter_id = primary.id
    next.planner = normalizePlanner({
      ...deepClone(planner.value),
      __mppt_ids: next.inverters.flatMap((item) => (item.mppts || []).map((mppt) => mppt.id)),
    })
    const saved = await saveSite(next, { quiet: true })
    if (!saved) return false
    state.site = saved
    planner.value = plannerFromSite(saved)
    planner.value.inverter_id = primary.id
    planner.value.inverter_template_id = template.id
    mpptTargetInverter.value = pvTarget.id
    return true
  } catch (error) {
    toast.error(error.message || 'Wechselrichter konnte nicht angelegt werden.')
    return false
  } finally {
    plannerInverterBusy.value = false
  }
}

function applyCountryDefaults(code, resetConsumption = false) {
  const country = ['AT', 'DE'].includes(code) ? code : 'AT'
  const values = countryDefaults(country)
  energyDraft.value = normalizeEnergy({
    ...energyDraft.value,
    country,
    household: resetConsumption
      ? { ...energyDraft.value.household, annual_kwh: null, source: 'estimate' }
      : energyDraft.value.household,
    ev: {
      ...energyDraft.value.ev,
      fuel_price_eur_per_l: energyDraft.value.ev.fuel === 'petrol'
        ? values.fuel_petrol_eur_l : values.fuel_diesel_eur_l,
    },
    hot_water: {
      ...energyDraft.value.hot_water,
      pellets_price_eur_t: values.pellets_eur_t,
      woodchips_price_eur_srm: values.woodchips_eur_srm,
      logwood_price_eur_rm: values.logwood_eur_rm,
      oil_price_eur_l: values.oil_eur_l,
      gas_price_eur_kwh: values.gas_eur_kwh,
      district_price_eur_kwh: values.district_eur_kwh,
    },
    tariff: {
      ...energyDraft.value.tariff,
      country,
      retail_ct_kwh: values.retail_ct_kwh,
      feed_in_ct_kwh: values.feed_in_ct_kwh,
      feed_in_type: values.feed_in_type,
      price_escalation_pct: values.price_escalation_pct,
      feed_in_escalation_pct: values.feed_in_escalation_pct,
      fuel_price_escalation_pct: values.fuel_price_escalation_pct,
      dynamic_markup_ct_kwh: values.dynamic_markup_ct_kwh,
      dynamic_vat_pct: values.dynamic_vat_pct,
      dynamic_grid_fees_ct_kwh: values.dynamic_grid_fees_ct_kwh,
      dynamic_base_fee_eur_month: values.dynamic_base_fee_eur_month,
      feed_in_deduction_ct_kwh: values.feed_in_deduction_ct_kwh,
    },
    price_strategy: {
      ...energyDraft.value.price_strategy,
      battery_wear_ct_kwh: values.battery_wear_ct_kwh,
      roundtrip_efficiency: values.dynamic_roundtrip_efficiency,
      horizon_hours: values.dynamic_horizon_hours,
    },
  }, country)
}

function setEvMode(mode) {
  energyDraft.value.ev.present = mode === 'present'
  energyDraft.value.ev.planned = mode === 'planned'
  // Ein geplantes E-Auto wird sinnvollerweise mit dem heutigen Verbrenner
  // verglichen; ein schon vorhandenes E-Auto bleibt ohne Kraftstoff.
  if (mode === 'planned' && energyDraft.value.ev.fuel === 'none') {
    setEvFuel('diesel')
  }
}

function setEvFuel(fuel) {
  const values = countryDefaults(energyDraft.value.country)
  const next = ['none', 'diesel', 'petrol'].includes(fuel) ? fuel : 'diesel'
  energyDraft.value.ev.fuel = next
  if (next === 'diesel') {
    energyDraft.value.ev.fuel_consumption_l_per_100km = 6
    energyDraft.value.ev.fuel_price_eur_per_l = values.fuel_diesel_eur_l
  } else if (next === 'petrol') {
    energyDraft.value.ev.fuel_consumption_l_per_100km = 7
    energyDraft.value.ev.fuel_price_eur_per_l = values.fuel_petrol_eur_l
  }
}

function setStorageKind(kind) {
  const next = ['boiler', 'buffer', 'combi'].includes(kind) ? kind : 'boiler'
  energyDraft.value.hot_water.storage_kind = next
  if (next !== 'boiler' && !(Number(energyDraft.value.hot_water.buffer_liters) > 0)) {
    energyDraft.value.hot_water.buffer_liters = 1000
  }
}

function setHotWaterSource(source) {
  const values = countryDefaults(energyDraft.value.country)
  const next = Object.prototype.hasOwnProperty.call(HOT_WATER_SOURCE_LABELS, source) ? source : 'none'
  energyDraft.value.hot_water.source = next
  // Heizwert und Verbrauchsmenge gelten immer in der Einheit der gewählten
  // Quelle. Beim Wechsel darf kein Wert aus einer anderen Einheit stehen bleiben.
  energyDraft.value.hot_water.heating_value_override = null
  energyDraft.value.hot_water.annual_fuel_quantity = null
  energyDraft.value.hot_water.summer_fuel_quantity = null
  energyDraft.value.hot_water.annual_efficiency = null
  if (next === 'heat_pump') {
    energyDraft.value.heat_pump.use_fuel_demand = false
  }
  if (next === 'pellets') {
    energyDraft.value.hot_water.boiler_efficiency = values.boiler_efficiency_pellets
  } else if (next === 'woodchips') {
    energyDraft.value.hot_water.boiler_efficiency = values.boiler_efficiency_woodchips
  } else if (next === 'logwood') {
    energyDraft.value.hot_water.boiler_efficiency = values.boiler_efficiency_logwood
  } else if (next === 'oil') {
    energyDraft.value.hot_water.boiler_efficiency = values.boiler_efficiency_oil
  } else if (next === 'gas') {
    energyDraft.value.hot_water.boiler_efficiency = values.boiler_efficiency_gas
  } else if (next === 'district' || next === 'electric') {
    energyDraft.value.hot_water.boiler_efficiency = 1
  } else if (next === 'heat_pump') {
    energyDraft.value.hot_water.device = 'none'
    energyDraft.value.hot_water.boiler_efficiency = null
  }
}

function setHotWaterDevice(device) {
  const values = countryDefaults(energyDraft.value.country)
  const next = ['none', 'heating_rod', 'heat_pump'].includes(device) ? device : 'none'
  energyDraft.value.hot_water.device = next
  if (next === 'heating_rod') {
    energyDraft.value.hot_water.heating_rod_kw = values.hw_heating_rod_kw
    energyDraft.value.hot_water.investment_eur = values.capex_heating_rod_eur
  } else if (next === 'heat_pump') {
    energyDraft.value.hot_water.heat_pump_kw = values.hw_heat_pump_kw
    energyDraft.value.hot_water.heat_pump_cop = values.hw_heat_pump_cop
    energyDraft.value.hot_water.investment_eur = values.capex_hw_heat_pump_eur
  } else {
    energyDraft.value.hot_water.investment_eur = null
  }
}

function evMode() {
  if (energyDraft.value.ev.present) return 'present'
  if (energyDraft.value.ev.planned) return 'planned'
  return 'none'
}

function setHeatPumpMode(mode) {
  energyDraft.value.heat_pump.present = mode === 'present'
  energyDraft.value.heat_pump.planned = mode === 'planned'
}

function heatPumpMode() {
  if (energyDraft.value.heat_pump.present) return 'present'
  if (energyDraft.value.heat_pump.planned) return 'planned'
  return 'none'
}

function applyBuildingAge(ageId) {
  const entry = BUILDING_AGE_CLASSES.find((item) => item.id === ageId)
  if (!entry) return
  energyDraft.value.heat_pump.building_age = entry.id
  energyDraft.value.heat_pump.hwb_kwh_m2a = entry.hwb_kwh_m2a
}

function useHouseholdEstimate() {
  energyDraft.value.household.annual_kwh = null
  energyDraft.value.household.source = 'estimate'
}

function useBillConsumption() {
  energyDraft.value.household.source = 'bill'
  if (!energyDraft.value.household.annual_kwh) {
    energyDraft.value.household.annual_kwh = Math.round(energyEstimate.value)
  }
}

function resetEvDefaults() {
  const values = countryDefaults(energyDraft.value.country)
  energyDraft.value.ev.km_per_year = 12000
  energyDraft.value.ev.consumption_kwh_per_100km = 18
  energyDraft.value.ev.home_share = 0.6
  energyDraft.value.ev.home_days_per_week = 5
  energyDraft.value.ev.strategy = 'mixed'
  energyDraft.value.ev.maintenance_difference_eur_year = 0
  if (energyDraft.value.ev.fuel === 'diesel') {
    energyDraft.value.ev.fuel_consumption_l_per_100km = 6
    energyDraft.value.ev.fuel_price_eur_per_l = values.fuel_diesel_eur_l
  } else if (energyDraft.value.ev.fuel === 'petrol') {
    energyDraft.value.ev.fuel_consumption_l_per_100km = 7
    energyDraft.value.ev.fuel_price_eur_per_l = values.fuel_petrol_eur_l
  }
}

function resetHotWaterDefaults() {
  const values = countryDefaults(energyDraft.value.country)
  const hotWater = energyDraft.value.hot_water
  hotWater.demand_kwh_per_person_day = values.hot_water_kwh_per_person_day
  hotWater.storage_liters = values.hot_water_storage_liters
  hotWater.usable_delta_t_k = values.hot_water_delta_t_k
  hotWater.storage_loss_kwh_day = values.hot_water_loss_kwh_day
  hotWater.buffer_liters = 1000
  hotWater.buffer_min_temp_c = 55
  hotWater.buffer_max_temp_c = 85
  hotWater.buffer_return_temp_c = 35
  hotWater.buffer_loss_kwh_day = null
  hotWater.buffer_use_for_heating = true
  hotWater.pellets_price_eur_t = values.pellets_eur_t
  hotWater.woodchips_price_eur_srm = values.woodchips_eur_srm
  hotWater.logwood_price_eur_rm = values.logwood_eur_rm
  hotWater.oil_price_eur_l = values.oil_eur_l
  hotWater.gas_price_eur_kwh = values.gas_eur_kwh
  hotWater.district_price_eur_kwh = values.district_eur_kwh
  hotWater.heating_value_override = null
  hotWater.heating_rod_kw = values.hw_heating_rod_kw
  hotWater.heat_pump_kw = values.hw_heat_pump_kw
  hotWater.heat_pump_cop = values.hw_heat_pump_cop
  hotWater.solar_thermal_area_m2 = SOLAR_THERMAL_AREA_DEFAULT
  hotWater.solar_thermal_tilt_deg = null
  hotWater.solar_thermal_azimuth_deg = null
  setHotWaterSource(hotWater.source)
  setHotWaterDevice(hotWater.device)
}

function resetHeatPumpDefaults() {
  const entry = BUILDING_AGE_CLASSES.find((item) => item.id === '1991_2000') || BUILDING_AGE_CLASSES[4]
  energyDraft.value.heat_pump.jaz = energyDraft.value.heat_pump.source === 'ground' ? 4.1 : 3.4
  energyDraft.value.heat_pump.flow_temp_c = 45
  energyDraft.value.heat_pump.heat_limit_temp_c = 15
  energyDraft.value.heat_pump.heating_kw = null
  applyBuildingAge(entry.id)
}

async function loadPlanningData() {
  energyBusy.value = true
  try {
    if (mockMode.value) {
      const localCountry = props.site.energy?.country || 'AT'
      energyDraft.value = normalizeEnergy(props.site.energy || defaultEnergy(localCountry), localCountry)
      batteryDraft.value = normalizeBattery(props.site.battery || defaultBattery(localCountry))
      return
    }
    const energyPayload = await api.get('site/energy', { timeout: 8000 })
    const country = energyPayload?.country || energyPayload?.energy?.country || 'AT'
    energyDraft.value = normalizeEnergy(energyPayload?.energy || defaultEnergy(country), country)
    batteryDraft.value = normalizeBattery(energyPayload?.battery || defaultBattery(country))
  } catch (error) {
    const country = props.site.energy?.country || 'AT'
    energyDraft.value = normalizeEnergy(props.site.energy || defaultEnergy(country), country)
    batteryDraft.value = normalizeBattery(props.site.battery || defaultBattery(country))
    if (!props.site.energy) {
      console.warn('Planungs-Standardwerte konnten nicht geladen werden, lokale Werte aktiv.', error)
    }
  } finally {
    energyBusy.value = false
  }
}

async function persistEnergy() {
  const errors = validateEnergy(energyDraft.value)
  if (errors.length) {
    toast.error(errors[0])
    return false
  }
  energyBusy.value = true
  try {
    energyDraft.value = normalizeEnergy(energyDraft.value, energyDraft.value.country)
    batteryDraft.value = normalizeBattery(batteryDraft.value)
    if (mockMode.value) {
      const base = state.site || props.site
      const next = deepClone(base)
      next.energy = deepClone(energyDraft.value)
      next.battery = deepClone(batteryDraft.value)
      const saved = await saveSite(next, { quiet: true })
      if (saved) {
        state.site = saved
        energyDraft.value = normalizeEnergy(saved.energy || energyDraft.value, energyDraft.value.country)
      }
    } else {
      const payload = await api.put('site/energy', {
        energy: energyDraft.value,
        battery: batteryDraft.value,
      }, { timeout: 15000 })
      energyDraft.value = normalizeEnergy(payload.energy || energyDraft.value, payload.country || energyDraft.value.country)
      batteryDraft.value = normalizeBattery(payload.battery || batteryDraft.value)
      state.site = normalizeSite({
        ...(state.site || props.site),
        energy: payload.energy,
        battery: payload.battery,
        updated_at: new Date().toISOString(),
      })
    }
    return true
  } catch (error) {
    toast.error(error.message || 'Bedarf konnte nicht gespeichert werden.')
    return false
  } finally {
    energyBusy.value = false
  }
}

function sizingPlannerPayload() {
  // Nur der reine Planer-Stand; __mppt_ids und ähnliche Hilfsfelder sind in
  // normalizePlanner nicht enthalten und dürfen nicht mitgeschickt werden.
  return JSON.parse(JSON.stringify(planner.value))
}

function sizingInverterPayload() {
  const existing = plannerExistingInverter.value
  if (plannerInverterMode.value === 'existing' && existing) {
    return JSON.parse(JSON.stringify(existing))
  }
  const template = plannerSelectedTemplate.value
  if (!template) return null
  const mppts = Array.isArray(template.mppts) ? template.mppts : []
  const name = `${template.manufacturer || ''} ${template.model || ''}`.trim()
    || template.id
  return {
    id: String(template.id),
    name,
    ac_power_kw: Math.max(0.1, Number(template.ac_power_kw) || 10),
    max_dc_voltage_v: template.max_dc_voltage_v ?? null,
    mppt_min_v: template.mppt_min_v ?? null,
    mppt_max_v: template.mppt_max_v ?? null,
    start_voltage_v: template.start_voltage_v ?? null,
    inputs_per_mppt: Math.max(1, Math.min(8, Number(mppts[0]?.input_count) || 2)),
    max_input_current_a: mppts[0]?.max_input_current_a ?? null,
    max_short_circuit_current_a: mppts[0]?.max_short_circuit_current_a ?? null,
    template_id: template.id,
    mppts: mppts.map((mppt, index) => ({
      id: `${template.id}_mppt_${index + 1}`,
      name: `MPPT ${index + 1}`,
      tilt: 35,
      azimuth: 180,
      power_kwp: Math.max(0.1, Number(template.ac_power_kw) || 1),
      input_count: Math.max(1, Math.min(8, Number(mppt.input_count) || 2)),
      max_input_current_a: mppt.max_input_current_a ?? null,
      max_short_circuit_current_a: mppt.max_short_circuit_current_a ?? null,
    })),
  }
}

async function loadStep1Recommendation() {
  if (step1Loading.value) return
  step1Loading.value = true
  step1Error.value = ''
  try {
    if (mockMode.value) {
      await new Promise((resolve) => setTimeout(resolve, 220))
      step1Result.value = mockSizingResult(energyDraft.value, 0)
    } else {
      const saved = await persistEnergy()
      if (!saved) throw new Error('Bedarf konnte nicht gespeichert werden.')
      const request = {
        include_timeseries: false,
        roof_limit: false,
      }
      // Wenn schon Module belegt sind, soll die Kurzempfehlung den aktuellen
      // (auch ungespeicherten) Planer-Stand kennen – ohne ihn zu speichern.
      if (totals.value.count > 0) request.planner = sizingPlannerPayload()
      step1Result.value = await api.post('site/sizing/simulate', request, { timeout: 120000 })
      sizingDirty.value = true
    }
    step1Snapshot.value = JSON.stringify(energyDraft.value)
  } catch (error) {
    step1Error.value = error.message || 'Empfehlung konnte nicht berechnet werden.'
  } finally {
    step1Loading.value = false
  }
}

async function loadSizing({ force = false } = {}) {
  if (sizingLoading.value) return
  if (!force && sizingResult.value && !sizingDirty.value) return
  sizingLoading.value = true
  sizingError.value = ''
  try {
    if (mockMode.value) {
      await new Promise((resolve) => setTimeout(resolve, 220))
      sizingResult.value = mockSizingResult(energyDraft.value, totals.value.kwp)
    } else {
      const saved = await persistEnergy()
      if (!saved) throw new Error('Bedarf konnte nicht gespeichert werden.')
      // Schritt 7 rechnet immer mit dem aktuellen Planer-Stand – auch wenn
      // Dachbelegung, Modultypen oder Wechselrichter noch nicht gespeichert
      // sind. Der Backend-Endpunkt speichert diese Werte nicht.
      const request = {
        include_timeseries: false,
        planner: sizingPlannerPayload(),
      }
      const inverter = sizingInverterPayload()
      if (inverter) request.inverter = inverter
      sizingResult.value = await api.post('site/sizing/simulate', request, { timeout: 120000 })
    }
    sizingDirty.value = false
  } catch (error) {
    sizingError.value = error.message || 'Simulation konnte nicht berechnet werden.'
  } finally {
    sizingLoading.value = false
  }
}

function targetFromVariant(variant, source = 'step7') {
  return {
    pv_kwp: Math.max(0, Number(variant?.pv_kwp) || 0),
    battery_kwh: Math.max(0, Number(variant?.battery_kwh) || 0),
    variant: variant?.key || 'economics',
    source,
  }
}

async function applySizingVariant(variant, { source = 'step7' } = {}) {
  if (applyingVariant.value || !variant) return
  applyingVariant.value = true
  const target = targetFromVariant(variant, source)
  try {
    if (mockMode.value) {
      const base = state.site || props.site
      const next = deepClone(base)
      const targetModulesValue = Math.ceil(target.pv_kwp * 1000 / Math.max(1, Number(plannerModuleType.value?.wp || 410)))
      next.planner = normalizePlanner({
        ...deepClone(planner.value),
        sizing_target: {
          ...target,
          preferred_surface_ids: planner.value.surfaces.slice(0, 3).map((surface) => surface.id),
          max_kwp: target.pv_kwp,
          created_at: new Date().toISOString(),
        },
        __mppt_ids: (base.inverters || []).flatMap((inverter) => (inverter.mppts || []).map((mppt) => mppt.id)),
      })
      next.battery = {
        ...normalizeBattery(batteryDraft.value),
        enabled: target.battery_kwh > 0,
        capacity_kwh: target.battery_kwh,
        usable_kwh: Math.round(target.battery_kwh * 0.9 * 10) / 10,
        max_charge_kw: Math.min(30, Math.round(target.battery_kwh * 0.5 * 10) / 10),
        max_discharge_kw: Math.min(30, Math.round(target.battery_kwh * 0.5 * 10) / 10),
        backup_capable: target.variant === 'backup',
      }
      const saved = await saveSite(next, { quiet: true })
      if (!saved) throw new Error('Ziel konnte nicht gespeichert werden.')
      state.site = saved
      planner.value = plannerFromSite(saved)
      batteryDraft.value = normalizeBattery(saved.battery)
      if (sizingResult.value) {
        sizingResult.value = {
          ...sizingResult.value,
          variants: sizingResult.value.variants.map((item) => ({
            ...item,
            is_recommended: item.key === target.variant,
          })),
          recommendation: { ...sizingResult.value.recommendation, variant: target.variant },
        }
      }
      const prefix = source === 'step1' ? 'Vorschlag übernommen' : 'Ziel übernommen'
      toast.success(`${prefix}: ${target.pv_kwp.toLocaleString('de-DE')} kWp, noch ${targetModulesValue - totals.value.count > 0 ? targetModulesValue - totals.value.count : 0} Modul(e) verlegen.`)
    } else {
      const payload = await api.post('site/sizing/apply', target, { timeout: 30000 })
      if (payload?.site) {
        state.site = normalizeSite({ ...payload.site, updated_at: new Date().toISOString() })
        planner.value = plannerFromSite(state.site)
        batteryDraft.value = normalizeBattery(state.site.battery)
        if (sizingResult.value) {
          sizingResult.value = {
            ...sizingResult.value,
            variants: sizingResult.value.variants.map((item) => ({
              ...item,
              is_recommended: item.key === target.variant,
            })),
            recommendation: {
              ...sizingResult.value.recommendation,
              variant: target.variant,
            },
          }
        }
      }
      const hint = payload?.suggestion?.hint || (source === 'step1' ? 'Vorschlag übernommen.' : 'Ziel übernommen.')
      toast.success(hint)
      if (payload?.suggestion?.warnings?.length) {
        toast.info(payload.suggestion.warnings[0])
      }
    }
  } catch (error) {
    toast.error(error.message || 'Variante konnte nicht übernommen werden.')
  } finally {
    applyingVariant.value = false
  }
}

async function applyStep1Suggestion() {
  const recommendation = step1Result.value?.recommendation
  if (!recommendation || step1RecoStale.value) {
    toast.info('Bitte zuerst die Kurzempfehlung berechnen.')
    return
  }
  const pvKwp = Number(recommendation.pv_kwp?.base)
  if (!(pvKwp > 0)) {
    toast.error('Die Kurzempfehlung enthält kein PV-Ziel.')
    return
  }
  const result = step1Result.value
  await applySizingVariant({
    key: recommendation.variant || 'economics',
    pv_kwp: pvKwp,
    battery_kwh: Number(recommendation.battery_kwh?.base) || 0,
  }, { source: 'step1' })
  // Erfolg erkennt step1Applied daran, dass das Ziel jetzt den Werten entspricht.
  if (step1Result.value === result) step1AppliedResult.value = result
}

function openInverterStepFromHint() {
  const kwp = Number(step1Result.value?.recommendation?.pv_kwp?.base || 0)
  if (!(kwp > 0)) return
  plannerTemplateSearch.value = 'Hybrid'
  plannerTemplateRange.value = kwp > 20
    ? 'over20'
    : kwp > 12
      ? '12-20'
      : kwp > 6
        ? '6-12'
        : 'up6'
  autoLayoutPreview.value = null
  step.value = 4
}

function fillToTarget() {
  if (!targetKwp.value) {
    toast.info('Übernimm zuerst im Ergebnis eine Variante als Ziel.')
    return
  }
  const moduleType = plannerModuleType.value
  if (!moduleType) {
    toast.error('Bitte zuerst einen Modultyp wählen.')
    return
  }
  const wanted = Math.max(0, targetModules.value - totals.value.count)
  if (wanted <= 0) {
    toast.info('Deine Belegung erreicht das Ziel bereits.')
    return
  }
  const surfaces = [...planner.value.surfaces]
    .filter((surface) => surface.kind === 'roof')
    .sort((a, b) => {
      const score = (surface) => (
        Math.cos((Number(surface.azimuth) - 180) * Math.PI / 180)
        - Math.abs(Number(surface.tilt) - 35) / 120
      )
      return score(b) - score(a)
    })
  let remaining = wanted
  for (const surface of surfaces) {
    if (remaining <= 0) break
    const best = bestGridForSurface(surface, moduleType)
    if (!best.count) continue
    if (best.count <= remaining) {
      surface.rows = best.rows
      surface.cols = best.cols
      remaining -= best.count
      continue
    }
    // Start from the best grid and shrink columns/rows until it fits the
    // remaining target.  This avoids thousands of grid recalculations.
    const oldRows = surface.rows
    const oldCols = surface.cols
    surface.rows = best.rows
    surface.cols = best.cols
    let count = surfaceModuleGrid(planner.value, surface).count
    while (count > remaining && surface.cols > 1) {
      surface.cols -= 1
      count = surfaceModuleGrid(planner.value, surface).count
    }
    while (count > remaining && surface.rows > 1) {
      surface.rows -= 1
      count = surfaceModuleGrid(planner.value, surface).count
    }
    if (count > remaining) {
      surface.rows = 0
      surface.cols = 0
      count = 0
    }
    if (count <= 0) {
      surface.rows = oldRows
      surface.cols = oldCols
    }
    remaining -= Math.max(0, count)
  }
  if (remaining > 0) {
    toast.info(`Dach voll: ${wanted - remaining} von ${wanted} gewünschten Modulen passen noch.`)
  } else {
    toast.success('Belegung bis zum Ziel gefüllt. Bitte Modulraster prüfen.')
  }
}

// ---------------------------------------------------------------------------
// „Dach nach Vorschlag belegen“
// ---------------------------------------------------------------------------
function setAutoLayoutTargetMode(mode) {
  if (!['target', 'maximize'].includes(mode)) return
  autoLayoutTargetMode.value = mode
  autoLayoutPreview.value = null
  // 08.12.26: Der Knopf soll sichtbar etwas tun – sofort die Vorschau für
  // diese Betriebsart zeigen (übernommen wird erst mit „Übernehmen“).
  if (autoLayoutReady.value) previewAutoLayout()
}

function previewAutoLayout() {
  if (!autoLayoutReady.value || autoLayoutBusy.value) return
  autoLayoutBusy.value = true
  try {
    const roofSurfaces = planner.value.surfaces.filter((surface) => surface.kind === 'roof')
    const pvSurfaces = sizingResult.value?.inputs?.pv_surfaces || []
    const yieldMap = new Map(pvSurfaces.map((item) => [
      String(item.surface_id),
      Number(item.annual_kwh_per_kwp),
    ]))
    const hasAllYields = roofSurfaces.length > 0
      && roofSurfaces.every((surface) => Number(yieldMap.get(surface.id)) > 0)
    const surfaceYields = {}
    if (hasAllYields) {
      for (const surface of roofSurfaces) {
        surfaceYields[surface.id] = Number(yieldMap.get(surface.id))
      }
    }
    autoLayoutPreview.value = buildAutoLayout({
      surfaces: roofSurfaces,
      moduleType: plannerModuleType.value,
      inverter: autoLayoutInverter.value,
      targetKwp: targetKwp.value,
      targetMode: autoLayoutTargetMode.value,
      site: props.site,
      voltageLimit: voltageLimit.value,
      surfaceYields: hasAllYields ? surfaceYields : null,
      maxPvPowerKwp: inverterPvLimit.value?.kwp ?? null,
      maxPvPowerSource: inverterPvLimit.value?.source ?? null,
    })
  } catch (error) {
    autoLayoutPreview.value = null
    toast.error(error.message || 'Belegungsvorschlag konnte nicht berechnet werden.')
  } finally {
    autoLayoutBusy.value = false
  }
}

function cancelAutoLayout() {
  autoLayoutPreview.value = null
}

// ---- Variantenvergleich der Belegung (06.12.26) ----
const layoutCompare = ref(null)
const layoutCompareBusy = ref(false)
function autoLayoutInput(overrides = {}) {
  const roofSurfaces = planner.value.surfaces.filter((surface) => surface.kind === 'roof')
  return {
    surfaces: roofSurfaces,
    moduleType: plannerModuleType.value,
    inverter: autoLayoutInverter.value,
    targetKwp: targetKwp.value,
    targetMode: autoLayoutTargetMode.value,
    site: props.site,
    voltageLimit: voltageLimit.value,
    surfaceYields: null,
    maxPvPowerKwp: inverterPvLimit.value?.kwp ?? null,
    maxPvPowerSource: inverterPvLimit.value?.source ?? null,
    ...overrides,
  }
}
async function compareLayoutVariants() {
  if (!autoLayoutReady.value || layoutCompareBusy.value) return
  if (mockMode.value) {
    toast.info('Der Variantenvergleich braucht die Berechnung am Server – im Demo-Modus nicht verfügbar.')
    return
  }
  layoutCompareBusy.value = true
  try {
    const wp = Number(plannerModuleType.value?.wp || 410)
    const defs = [
      { key: 'best', label: 'Beste Fläche zuerst', plan: buildAutoLayout(autoLayoutInput({ strategy: 'yield' })) },
      { key: 'split', label: 'Auf die Flächen aufgeteilt', plan: buildAutoLayout(autoLayoutInput({ strategy: 'balanced' })) },
      { key: 'max', label: 'Wechselrichter ausreizen', plan: buildAutoLayout(autoLayoutInput({ targetMode: 'maximize', strategy: 'balanced' })) },
    ]
    const seen = new Set()
    const unique = defs.filter((item) => {
      const signature = item.plan.surfaces.map((row) => `${row.surfaceId}:${row.afterModules}`).join('|')
      if (!item.plan.surfaces.some((row) => row.afterModules > 0) || seen.has(signature)) return false
      seen.add(signature)
      return true
    })
    if (!unique.length) {
      toast.info('Keine gültige Belegung gefunden – siehe Hinweise beim Vorschlag.')
      return
    }
    const layouts = unique.map((item) => ({
      key: item.key,
      label: item.label,
      kwp_by_surface: Object.fromEntries(item.plan.surfaces
        .filter((row) => row.afterModules > 0)
        .map((row) => [row.surfaceId, row.afterModules * wp / 1000])),
    }))
    const saved = await persistEnergy()
    if (!saved) throw new Error('Bedarf konnte nicht gespeichert werden.')
    const result = await api.post('site/planner/compare-layouts', {
      layouts,
      planner: sizingPlannerPayload(),
      battery_kwh: targetBatteryKwh.value || null,
    }, { timeout: 120000 })
    const plans = Object.fromEntries(unique.map((item) => [item.key, item.plan]))
    const best = Math.max(...result.layouts.map((item) => item.savings_eur))
    layoutCompare.value = {
      ...result,
      layouts: result.layouts.map((item) => ({
        ...item,
        plan: plans[item.key],
        bestSavings: item.savings_eur >= best - 0.5,
        surfaceText: plans[item.key].surfaces
          .filter((row) => row.afterModules > 0)
          .map((row) => `${row.compass} ${row.afterModules}`)
          .join(' · '),
      })),
    }
  } catch (error) {
    layoutCompare.value = null
    toast.error(error.message || 'Variantenvergleich nicht möglich.')
  } finally {
    layoutCompareBusy.value = false
  }
}
function previewComparedLayout(item) {
  if (!item?.plan) return
  autoLayoutPreview.value = item.plan
  toast.info(`„${item.label}“ als Vorschlag geladen – mit „Übernehmen“ bestätigen.`)
}

function applyAutoLayout() {
  const plan = autoLayoutPreview.value
  if (!plan) return
  const moduleType = plannerModuleType.value
  if (!moduleType) return
  for (const row of plan.surfaces) {
    const surface = planner.value.surfaces.find((item) => item.id === row.surfaceId)
    if (!surface) continue
    if (row.afterModules > 0) {
      surface.module_type_id = moduleType.id
      surface.rows = Math.max(0, Math.round(Number(row.rows) || 0))
      surface.cols = Math.max(0, Math.round(Number(row.cols) || 0))
      surface.grid_offset_x_m = 0
      surface.grid_offset_y_m = 0
      surface.excluded_cells = normalizeExcludedCells(
        row.excludedCells,
        surface.rows,
        surface.cols,
      )
      surface.mppt_id = row.primaryMpptId || null
      surface.string_count = row.strings || null
    } else {
      surface.rows = 0
      surface.cols = 0
      surface.excluded_cells = []
      surface.mppt_id = null
      surface.string_count = null
    }
  }
  const assignments = {}
  for (const row of plan.surfaces) {
    for (let index = 0; index < row.stringSlots.length; index += 1) {
      const slot = row.stringSlots[index]
      if (!slot?.mpptId || !slot?.inputIndex) continue
      assignments[`${row.surfaceId}:${index}`] = `${slot.mpptId}::${slot.inputIndex}`
    }
  }
  stringAssignments.value = assignments
  autoLayoutPreview.value = null
  scheduleShadowReport(0)
  scheduleStringShadowReports(0)
  toast.success(
    `Belegung übernommen: ${nf(plan.plannedKwp, 1)} kWp. Bitte Ampel, Spannung und Teilschatten prüfen.`,
  )
}

async function goNext() {
  if (busy.value || plannerInverterBusy.value) return
  if (step.value === 1) {
    if (demandErrors.value.length) {
      toast.error(demandErrors.value[0])
      return
    }
    if (!(await persistEnergy())) return
    sizingDirty.value = true
    step.value = 2
    return
  }
  if (step.value === 4) {
    if (!step3Valid.value) {
      toast.error('Bitte Modultyp und Spannungsgrenze festlegen.')
      return
    }
    if (!(await ensurePlannerInverter())) return
    step.value = 5
    return
  }
  if (step.value < 7) step.value += 1
}

function goBack() {
  if (step.value > 1) step.value -= 1
}


const ownPolygon = computed(() => planner.value.own_building.polygon)

// Real footprint size of the selected house (from the OSM outline). Length is
// measured along the longest outline edge, width perpendicular to it.
const ownDims = computed(() => {
  const polygon = planner.value.own_building.polygon
  if (!polygon || polygon.length < 3) return null
  const c = polygonCentroid(polygon)
  const pts = polygon.map((p) => latLonToXY(p[0], p[1], c.lat, c.lon))
  let best = { len: 0, ux: 1, uy: 0 }
  for (let i = 0; i < pts.length; i += 1) {
    const a = pts[i]
    const b = pts[(i + 1) % pts.length]
    const len = Math.hypot(b.x - a.x, b.y - a.y)
    if (len > best.len) best = { len, ux: (b.x - a.x) / len, uy: (b.y - a.y) / len }
  }
  const along = pts.map((p) => p.x * best.ux + p.y * best.uy)
  const across = pts.map((p) => -p.x * best.uy + p.y * best.ux)
  let area = 0
  for (let i = 0; i < pts.length; i += 1) {
    const a = pts[i]
    const b = pts[(i + 1) % pts.length]
    area += a.x * b.y - b.x * a.y
  }
  return {
    length: Math.max(...along) - Math.min(...along),
    width: Math.max(...across) - Math.min(...across),
    area: Math.abs(area) / 2,
  }
})

// OSM trees are often outdated (felled trees stay mapped). They only matter
// for shading when selected as a neighbour in step 5; this just hides them.
const showOsmTrees = ref(true)
const selectedNeighborIds = computed(() => planner.value.neighbors
  .map((neighbor) => String(neighbor.osm_id || ''))
  .filter(Boolean))

const mapBuildings = computed(() => {
  const list = [...(osm.value.buildings || [])]
  const known = new Set(list.map((building) => String(building.id)))
  for (const neighbor of planner.value.neighbors) {
    if (neighbor.kind !== 'building' || !neighbor.polygon) continue
    const id = String(neighbor.osm_id || '')
    if (!id || known.has(id)) continue
    list.push({
      id,
      polygon: neighbor.polygon,
      height_m: neighbor.height_m,
      roof_height_m: neighbor.roof_height_m,
      name: neighbor.name,
    })
  }
  return list
})
const mapTrees = computed(() => {
  const list = [...(osm.value.trees || [])]
  const known = new Set(list.map((tree) => String(tree.id)))
  for (const neighbor of planner.value.neighbors) {
    if (neighbor.kind !== 'tree' || neighbor.lat === null || neighbor.lon === null) continue
    const id = String(neighbor.osm_id || '')
    if (!id || known.has(id)) continue
    list.push({ id, lat: neighbor.lat, lon: neighbor.lon, height_m: neighbor.height_m, name: neighbor.name })
  }
  return list
})
const mapWoods = computed(() => {
  const list = [...(osm.value.woods || [])]
  const known = new Set(list.map((wood) => String(wood.id)))
  for (const neighbor of planner.value.neighbors) {
    if (neighbor.kind !== 'wood' || !neighbor.polygon) continue
    const id = String(neighbor.osm_id || '')
    if (!id || known.has(id)) continue
    list.push({ id, polygon: neighbor.polygon })
  }
  return list
})

const fallbackPolygon = computed(() => (fallbackEnabled.value
  ? rectanglePolygon(fallback.value.lat, fallback.value.lon, fallback.value.length, fallback.value.width, fallback.value.bearing)
  : null))

// ---------------------------------------------------------------------------
// Öffnen / Startzustand
// ---------------------------------------------------------------------------
function hydrateOsmFromPlanner() {
  const buildings = []
  const trees = []
  const woods = []
  for (const neighbor of planner.value.neighbors) {
    if (neighbor.kind === 'building' && neighbor.polygon) {
      buildings.push({
        id: neighbor.osm_id,
        polygon: neighbor.polygon,
        height_m: neighbor.height_m,
        roof_height_m: neighbor.roof_height_m,
        name: neighbor.name,
      })
    } else if (neighbor.kind === 'tree' && neighbor.lat !== null && neighbor.lon !== null) {
      trees.push({
        id: neighbor.osm_id,
        lat: neighbor.lat,
        lon: neighbor.lon,
        height_m: neighbor.height_m,
        name: neighbor.name,
      })
    } else if (neighbor.kind === 'wood' && neighbor.polygon) {
      woods.push({ id: neighbor.osm_id, polygon: neighbor.polygon })
    }
  }
  if (buildings.length || trees.length || woods.length) {
    osm.value = { buildings, trees, woods, attribution: '© OpenStreetMap-Mitwirkende (ODbL)' }
    osmLoaded.value = false
  }
}

function fallbackFromPolygon(polygon) {
  if (!polygon || polygon.length < 3) return
  const center = polygonCentroid(polygon)
  const bearing = longestEdgeAzimuth(polygon)
  const local = polygon.map((point) => latLonToXY(point[0], point[1], center.lat, center.lon))
  const xs = local.map((point) => point.x)
  const ys = local.map((point) => point.y)
  const width = Math.max(...xs) - Math.min(...xs)
  const height = Math.max(...ys) - Math.min(...ys)
  fallback.value = {
    lat: roundTo(center.lat, 7),
    lon: roundTo(center.lon, 7),
    length: roundTo(Math.max(width, height, 4), 1),
    width: roundTo(Math.min(width, height, 4), 1),
    bearing: roundTo(bearing, 1),
  }
}

// „Neu beginnen“ (07.12.26): alles auf Anfang – Bedarf, Speicher, Haus, Dach,
// Flächen, Module, Nachbarn und Ziel. Eigene Modultypen bleiben. Gespeichert
// wird erst beim Weiterklicken bzw. mit „Planer speichern“.
const confirmResetPlanner = ref(false)
let planningLoad = Promise.resolve()
async function resetPlanner() {
  const fresh = defaultPlanner()
  const ownModules = (planner.value.module_types || []).filter(
    (item) => !fresh.module_types.some((template) => template.id === item.id),
  )
  fresh.module_types = [...fresh.module_types, ...deepClone(ownModules)]
  const country = energyDraft.value?.country || props.site.energy?.country || 'AT'
  loadDraft({ ...props.site, planner: fresh })
  confirmResetPlanner.value = false
  // loadDraft lädt Bedarf/Speicher vom Server nach – danach überschreiben.
  try {
    await planningLoad
  } catch {
    // Standardwerte unten setzen trotzdem.
  }
  energyDraft.value = normalizeEnergy(defaultEnergy(country), country)
  batteryDraft.value = normalizeBattery(defaultBattery(country))
  step1Result.value = null
  step1Error.value = ''
  toast.success('Planer geleert – Bedarf, Speicher, Haus und Dach stehen wieder auf Anfang.')
}

function loadDraft(sourceSite = props.site) {
  initializing.value = true
  confirmResetPlanner.value = false
  planner.value = plannerFromSite(sourceSite)
  if (!planner.value.module_type_id) {
    planner.value.module_type_id = planner.value.module_types[0]?.id || null
  }
  selectedSurfaceId.value = planner.value.surfaces[0]?.id || ''
  selectedOwnId.value = planner.value.own_building.osm_id || ''
  step.value = 1
  applyPreview.value = null
  proposals.value = null
  estimate.value = null
  estimateError.value = ''
  printMode.value = false
  sizingResult.value = null
  sizingError.value = ''
  sizingDirty.value = true
  applyingVariant.value = false
  showTariffHelp.value = false
  stringOverrides.value = {}
  stringAssignments.value = {}
  plannerTemplateSearch.value = ''
  showStep3Help.value = false
  roofSuggestionDismissed.value = false
  roofPartForm.value = {
    name: '',
    width_m: 6,
    height_m: 5,
    center_x_m: 0,
    center_y_m: 0,
    rotation_deg: 90,
  }
  dragObstacle.value = null
  selectedFreeModuleId.value = ''
  dragCell.value = null
  dragFree.value = null
  dragPreview.value = null
  undoStack.value = []
  confirmDeleteFree.value = false
  mpptTargetInverter.value = planner.value.inverter_id
    || props.site.inverters?.[0]?.id
    || ''
  osmApplied.value = 0
  osmError.value = ''
  osm.value = { buildings: [], trees: [], woods: [], attribution: '' }
  osmLoaded.value = false
  radius.value = 120
  fallback.value = {
    lat: Number(props.site.latitude),
    lon: Number(props.site.longitude),
    length: 11,
    width: 8,
    bearing: 90,
  }
  fallbackEnabled.value = Boolean(
    planner.value.own_building.polygon && !planner.value.own_building.osm_id,
  )
  if (planner.value.own_building.polygon) {
    fallbackFromPolygon(planner.value.own_building.polygon)
  }
  hydrateOsmFromPlanner()
  // Immer neu aufbauen: Alte Pläne (z. B. Walmdächer mit vier Rechtecken)
  // bekommen so die korrigierte Trapez-/Dreiecksgeometrie. Raster,
  // Aussparungen, Hindernisse und freie Module bleiben über die IDs erhalten.
  if (planner.value.own_building.polygon) {
    applyRoofToSurfaces()
  }
  selectedSurfaceId.value = planner.value.surfaces[0]?.id || ''
  planningLoad = loadPlanningData()
  nextTick(() => {
    initializing.value = false
    mapFitToken.value += 1
  })
}

watch(
  () => props.open,
  (open) => {
    if (open) loadDraft(props.site)
  },
  { immediate: true },
)

watch(
  () => [
    planner.value.roof.type,
    planner.value.roof.ridge_azimuth,
    planner.value.roof.pitch_deg,
    planner.value.roof.ridge_offset_m,
    planner.value.roof.hip_depth_start_m,
    planner.value.roof.hip_depth_end_m,
    planner.value.roof.end_start,
    planner.value.roof.end_end,
    planner.value.roof.flat_mount,
  ],
  () => {
    if (!props.open || initializing.value) return
    applyRoofToSurfaces()
  },
)

watch(
  () => JSON.stringify((planner.value.roof_parts || []).map((part) => [
    part.id,
    part.polygon_local,
    part.type,
    part.ridge_azimuth,
    part.pitch_deg,
    part.eave_height_m,
    part.ridge_offset_m,
    part.hip_depth_start_m,
    part.hip_depth_end_m,
    part.end_start,
    part.end_end,
    part.flat_mount,
  ])),
  () => {
    if (!props.open || initializing.value) return
    applyRoofToSurfaces()
  },
)

// Beim Ändern von Reihen/Spalten dürfen keine Aussparungen außerhalb bleiben.
watch(
  () => planner.value.surfaces.map((surface) => `${surface.id}:${surface.rows}:${surface.cols}`).join('|'),
  () => {
    if (!props.open || initializing.value) return
    for (const surface of planner.value.surfaces) {
      const next = normalizeExcludedCells(surface.excluded_cells, surface.rows, surface.cols)
      if (next.length !== (surface.excluded_cells || []).length) {
        surface.excluded_cells = next
      }
    }
  },
)

watch(
  fallback,
  () => {
    if (!props.open || initializing.value || !fallbackEnabled.value) return
    planner.value.own_building = {
      osm_id: null,
      polygon: rectanglePolygon(
        fallback.value.lat,
        fallback.value.lon,
        fallback.value.length,
        fallback.value.width,
        fallback.value.bearing,
      ),
    }
    selectedOwnId.value = ''
    roofSuggestionDismissed.value = false
    applyRoofToSurfaces()
  },
  { deep: true },
)

watch(
  () => freeForm.value.kind,
  (kind) => {
    freeForm.value.tilt = kind === 'wall' ? 90 : 15
  },
)

watch(
  () => planner.value.surfaces.map((surface) => surface.id).join('|'),
  () => {
    if (!planner.value.surfaces.some((surface) => surface.id === selectedSurfaceId.value)) {
      selectedSurfaceId.value = planner.value.surfaces[0]?.id || ''
    }
  },
)

watch(
  () => selectedSurfaceId.value,
  () => {
    if (!selectedSurface.value
      || !(selectedSurface.value.free_modules || []).some((item) => item.id === selectedFreeModuleId.value)) {
      selectedFreeModuleId.value = ''
    }
    confirmDeleteFree.value = false
    cancelSurfacePointer()
    shadowReport.value = null
  },
)

// ---------------------------------------------------------------------------
// Dachflächen
// ---------------------------------------------------------------------------
function applyRoofToSurfaces() {
  const polygon = planner.value.own_building.polygon
  if (!polygon) return
  const moduleType = plannerModuleType.value || planner.value.module_types[0] || null
  const partIndexBefore = selectedPartIndex.value
  rebuildRoofSurfaces(planner.value, polygon, moduleType)
  if (!planner.value.surfaces.some((surface) => surface.id === selectedSurfaceId.value)) {
    // Beim Dachtypwechsel ändern sich die Flächen-IDs. Die Auswahl soll beim
    // selben Dachteil bleiben, damit die Einstellungen nicht auf Teil 1 springen.
    const prefix = partIndexBefore >= 0 ? `roof_part${partIndexBefore + 1}_` : ''
    const samePart = prefix
      ? planner.value.surfaces.find((surface) => String(surface.id).startsWith(prefix))
      : null
    selectedSurfaceId.value = samePart?.id || planner.value.surfaces[0]?.id || ''
  }
}

// Anderes Haus gewählt (> 30 m entfernt)? Dann gehören Dachflächen mit
// Raster, Aussparungen, Kamin/Dachfenstern, freien Modulen, Dachteile und
// Nachbarn zum alten Haus und dürfen nicht mitwandern. 07.12.26
function polygonCenter(polygon) {
  const points = (polygon || []).filter((point) => Number.isFinite(Number(point?.[0])))
  if (!points.length) return null
  return [
    points.reduce((sum, point) => sum + Number(point[0]), 0) / points.length,
    points.reduce((sum, point) => sum + Number(point[1]), 0) / points.length,
  ]
}
function isOtherHouse(polygon) {
  const before = polygonCenter(planner.value.own_building?.polygon)
  const after = polygonCenter(polygon)
  if (!before || !after) return false
  const dLat = (after[0] - before[0]) * 111320
  const dLon = (after[1] - before[1]) * 111320 * Math.cos((before[0] * Math.PI) / 180)
  return Math.hypot(dLat, dLon) > 30
}
function clearHouseSpecificData() {
  planner.value.surfaces = []
  planner.value.roof_parts = []
  planner.value.neighbors = []
  selectedSurfaceId.value = ''
  autoLayoutPreview.value = null
  toast.info('Anderes Haus: Dachflächen, Kamin/Dachfenster und Nachbarn vom vorigen Haus wurden entfernt.')
}

function selectOwn(building) {
  if (!building?.polygon?.length) return
  if (isOtherHouse(building.polygon)) clearHouseSpecificData()
  planner.value.own_building = {
    osm_id: String(building.id),
    polygon: deepClone(building.polygon),
  }
  selectedOwnId.value = String(building.id)
  fallbackEnabled.value = false
  roofSuggestionDismissed.value = false
  planner.value.roof.ridge_azimuth = longestEdgeAzimuth(building.polygon)
  applyRoofToSurfaces()
  mapFitToken.value += 1
  toast.success('Dein Haus ist markiert. Weiter geht es mit dem Dach.')
}

function useFallback() {
  if (isOtherHouse(rectanglePolygon(
    fallback.value.lat, fallback.value.lon, fallback.value.length, fallback.value.width, fallback.value.bearing,
  ))) clearHouseSpecificData()
  fallbackEnabled.value = true
  selectedOwnId.value = ''
  roofSuggestionDismissed.value = false
  planner.value.own_building = {
    osm_id: null,
    polygon: rectanglePolygon(
      fallback.value.lat,
      fallback.value.lon,
      fallback.value.length,
      fallback.value.width,
      fallback.value.bearing,
    ),
  }
  planner.value.roof.ridge_azimuth = fallback.value.bearing
  applyRoofToSurfaces()
  mapFitToken.value += 1
}

function updateFallbackCenter(center) {
  fallback.value.lat = center.lat
  fallback.value.lon = center.lon
}

function applySuggestedRidge() {
  const points = activeLocalPoints()
  if (!points.length) {
    toast.info('Wähle zuerst dein Haus.')
    return
  }
  const bearing = localLongestEdgeBearing(points)
  activeRoof.value.ridge_azimuth = roundTo(bearing % 180, 1)
}

// ---------------------------------------------------------------------------
// Firstenden: Walm, Giebel oder angeschlossen (Kehle)
// ---------------------------------------------------------------------------
const END_COMPASS = ['Nord', 'Nordost', 'Ost', 'Südost', 'Süd', 'Südwest', 'West', 'Nordwest']

function roofEndLabel(end) {
  const roof = activeRoof.value
  const azimuth = wrapAzimuth(Number(roof.ridge_azimuth ?? 0) + (end === 'start' ? 180 : 0))
  return `${END_COMPASS[Math.round(azimuth / 45) % 8]}ende`
}

const activeRoofGeometry = computed(() => {
  const points = activeLocalPoints()
  if (!points.length) return null
  try {
    return roofGeometry(points, activeRoof.value)
  } catch {
    return null
  }
})

const activeRoofEnds = computed(() => {
  const geometry = activeRoofGeometry.value
  if (geometry) return geometry.ends
  const roof = activeRoof.value
  return roof.type === 'hip'
    ? { start: 'hip', end: 'hip' }
    : { start: 'gable', end: 'gable' }
})

function setRoofEnd(end, value) {
  if (!['hip', 'gable', 'joined'].includes(value)) return
  if (end === 'start') activeRoof.value.end_start = value
  else activeRoof.value.end_end = value
}

function hipDepthState(end) {
  const geometry = activeRoofGeometry.value
  const roof = activeRoof.value
  if (!geometry) return { value: 0, automatic: true, max: 1, tilt: Number(roof.pitch_deg) || 0 }
  const raw = end === 'start' ? roof.hip_depth_start_m : roof.hip_depth_end_m
  const automatic = raw === null || raw === undefined || raw === ''
  const value = automatic
    ? geometry.autoHipDepth
    : Math.max(0, Math.min(geometry.autoHipDepth, Number(raw) || 0))
  const ridgeHeight = geometry.ridgeHeight
  const tilt = value > 0.01
    ? Math.atan2(ridgeHeight, value) * 180 / Math.PI
    : Number(roof.pitch_deg) || 0
  return {
    value: roundTo(value, 2),
    automatic,
    max: Math.max(0.1, roundTo(geometry.autoHipDepth, 2)),
    tilt: roundTo(tilt, 1),
  }
}

function setHipDepth(end, event) {
  const value = Number(event?.target?.value)
  if (!Number.isFinite(value)) return
  if (end === 'start') activeRoof.value.hip_depth_start_m = roundTo(value, 2)
  else activeRoof.value.hip_depth_end_m = roundTo(value, 2)
}

function resetHipDepth(end) {
  if (end === 'start') activeRoof.value.hip_depth_start_m = null
  else activeRoof.value.hip_depth_end_m = null
}

const roofEndControls = computed(() => ['start', 'end'].map((end) => {
  const roof = activeRoof.value
  const azimuth = wrapAzimuth(Number(roof.ridge_azimuth ?? 0) + (end === 'start' ? 180 : 0))
  return {
    end,
    label: roofEndLabel(end),
    azimuth: Math.round(azimuth),
    kind: activeRoofEnds.value[end],
    hip: hipDepthState(end),
  }
}))

const roofRidgeLength = computed(() => {
  const geometry = activeRoofGeometry.value
  if (!geometry || activeRoof.value.type === 'flat') return null
  if (activeRoof.value.type === 'shed') return geometry.uWidth
  return Math.max(0, geometry.uWidth
    - (geometry.ends.start === 'hip' ? geometry.hipDepthStart : 0)
    - (geometry.ends.end === 'hip' ? geometry.hipDepthEnd : 0))
})

// ---------------------------------------------------------------------------
// OpenStreetMap laden
// ---------------------------------------------------------------------------
const ownMapRef = ref(null)
const neighborMapRef = ref(null)
const osmCenterNote = ref('')

// Load around the current map centre (where the user panned to), not
// stubbornly around the stored site location.
function osmCenterPayload() {
  const center = (step.value === 6 ? neighborMapRef.value : ownMapRef.value)?.getCenter?.()
  osmCenterNote.value = ''
  if (!center) return {}
  const dLat = (center.lat - Number(props.site.latitude)) * 111320
  const dLon = (center.lon - Number(props.site.longitude)) * 111320 * Math.cos((Number(props.site.latitude) * Math.PI) / 180)
  const distance = Math.hypot(dLat, dLon)
  if (distance > 500) {
    osmCenterNote.value = `Gebäude rund um die Kartenmitte geladen – das ist ${Math.round(distance / 100) / 10} km von deinem gespeicherten Standort entfernt. Passe bei Bedarf unter „Standort“ die Koordinaten an, sonst stimmt die Prognose nicht.`
  }
  return { latitude: center.lat, longitude: center.lon }
}

async function loadOsm() {
  if (osmLoading.value) return
  osmLoading.value = true
  osmError.value = ''
  const requestedRadius = Math.max(10, Math.min(300, Math.round(Number(radius.value) || 120)))
  try {
    const response = mockMode.value
      ? mockOsmResponse(props.site)
      : await api.post('site/osm/buildings', { radius_m: requestedRadius, ...osmCenterPayload() }, { timeout: 60000 })
    osm.value = {
      buildings: response.buildings || [],
      trees: response.trees || [],
      woods: response.woods || [],
      attribution: response.attribution || '© OpenStreetMap-Mitwirkende (ODbL)',
    }
    osmLoaded.value = true
    // Bereits gespeicherte Nachbarn mit frischer Geometrie abgleichen.
    for (const neighbor of planner.value.neighbors) {
      const id = String(neighbor.osm_id || '')
      const building = osm.value.buildings.find((item) => String(item.id) === id)
      const tree = osm.value.trees.find((item) => String(item.id) === id)
      if (building) {
        neighbor.polygon = deepClone(building.polygon)
        if (neighbor.height_m === null) neighbor.height_m = building.height_m
        if (!neighbor.name) neighbor.name = building.name
      } else if (tree) {
        neighbor.lat = tree.lat
        neighbor.lon = tree.lon
        if (neighbor.height_m === null) neighbor.height_m = tree.height_m
        if (!neighbor.name) neighbor.name = tree.name
      }
    }
    if (planner.value.own_building.osm_id) {
      const own = osm.value.buildings.find(
        (building) => String(building.id) === String(planner.value.own_building.osm_id),
      )
      if (own) {
        planner.value.own_building.polygon = deepClone(own.polygon)
        applyRoofToSurfaces()
      }
    }
    mapFitToken.value += 1
    toast.success(
      `${osm.value.buildings.length} Gebäude, ${osm.value.trees.length} Bäume und ${osm.value.woods.length} Waldflächen geladen.`,
    )
  } catch (error) {
    osmError.value = error.message || 'OpenStreetMap-Daten konnten nicht geladen werden.'
    toast.error(osmError.value)
  } finally {
    osmLoading.value = false
  }
}

// ---------------------------------------------------------------------------
// Nachbarn
// ---------------------------------------------------------------------------
function toggleNeighbor({ kind, feature }) {
  if (!feature) return
  const id = String(feature.id)
  if (planner.value.own_building.osm_id && id === String(planner.value.own_building.osm_id)) {
    toast.info('Das ist dein eigenes Haus – wähle ein Nachbargebäude.')
    return
  }
  const index = planner.value.neighbors.findIndex((neighbor) => String(neighbor.osm_id) === id)
  if (index >= 0) {
    planner.value.neighbors.splice(index, 1)
    return
  }
  const neighbor = kind === 'tree'
    ? neighborFromTree(feature)
    : neighborFromBuilding(feature)
  planner.value.neighbors.push(neighbor)
}

function removeNeighbor(index) {
  planner.value.neighbors.splice(index, 1)
}

function quickHeight(neighbor, floors) {
  const roof = Number(neighbor.roof_height_m) > 0 ? Number(neighbor.roof_height_m) : 2.5
  neighbor.height_m = roundTo(floors * 3 + roof, 1)
}

const neighborFloors = [1, 2, 3]

// ---------------------------------------------------------------------------
// Module / Flächen
// ---------------------------------------------------------------------------
function selectSurface(id) {
  selectedSurfaceId.value = id
}

function addModuleTemplate(template) {
  planner.value.module_types.push({
    ...deepClone(template),
    id: uid('module'),
  })
  toast.success('Modultyp hinzugefügt.')
}

function removeModuleType(id) {
  if (planner.value.module_types.length <= 1) {
    toast.error('Mindestens ein Modultyp muss bleiben.')
    return
  }
  planner.value.module_types = planner.value.module_types.filter((item) => item.id !== id)
  const fallback = planner.value.module_types[0]?.id || null
  for (const surface of planner.value.surfaces) {
    if (surface.module_type_id === id) surface.module_type_id = fallback
  }
}

function fillSurface() {
  const surface = selectedSurface.value
  if (!surface) return
  const grid = bestGridForSurface(surface, selectedModuleType.value)
  surface.rows = grid.rows
  surface.cols = grid.cols
  surface.excluded_cells = normalizeExcludedCells(
    surface.excluded_cells, surface.rows, surface.cols,
  )
}

function changeOrientation(surface, orientation) {
  surface.orientation = orientation
  surface.excluded_cells = normalizeExcludedCells(
    surface.excluded_cells, surface.rows, surface.cols,
  )
}

function shiftGrid(surface, axis, deltaM) {
  if (!surface) return
  const key = axis === 'x' ? 'grid_offset_x_m' : 'grid_offset_y_m'
  surface[key] = roundTo(
    Math.max(-50, Math.min(50, (Number(surface[key]) || 0) + deltaM)),
    2,
  )
}

function centerGrid(surface) {
  if (!surface) return
  surface.grid_offset_x_m = 0
  surface.grid_offset_y_m = 0
}

// ---- String-Pinsel (07.12.26): Module gezielt einem String zuordnen ----
// null = automatisch (wie bisher), sonst der Schlüssel des Strings.
const stringBrush = ref(null)
watch(selectedSurfaceId, () => { stringBrush.value = null })

/** Aktuelle Modul-Listen je String einer Fläche (nur bei ≥ 2 Strings). */
function surfaceStringLists(surface) {
  const strings = resolvedStrings.value.filter((item) => item.surfaceId === surface.id)
  if (strings.length < 2) return null
  const lists = strings.map(() => [])
  const prefix = `${surface.id}|`
  for (const [mapKey, index] of moduleStringIndex.value.entries()) {
    if (mapKey.startsWith(prefix) && lists[index]) lists[index].push(mapKey.slice(prefix.length))
  }
  return { strings, lists }
}

function saveStringLists(surface, data) {
  surface.string_modules = data.lists.map((modules, index) => ({
    modules,
    mppt_id: data.strings[index]?.mpptId || null,
    input_index: data.strings[index]?.inputIndex || null,
  }))
}

function toggleCell(surface, cell) {
  if (!surface || !cell || cell.clipped || cell.obstacle || cell.inOtherPart) return
  const key = `${cell.row}:${cell.col}`
  const moduleKey = `cell:${key}`
  const current = normalizeExcludedCells(
    surface.excluded_cells, surface.rows, surface.cols,
  )
  const exists = current.some(([row, col]) => `${row}:${col}` === key)
  // Zuordnung vor der Änderung festhalten, damit sie erhalten bleibt.
  const data = surfaceStringLists(surface)
  const manual = Array.isArray(surface.string_modules) && surface.string_modules.length >= 2
  const brushIndex = data && stringBrush.value
    ? data.strings.findIndex((item) => item.key === stringBrush.value)
    : -1
  pushUndo(surface)
  if (data && brushIndex >= 0) {
    const owner = data.lists.findIndex((list) => list.includes(moduleKey))
    if (!exists && owner !== brushIndex) {
      // Gesetztes Modul eines anderen Strings → in den gewählten String.
      if (owner >= 0) data.lists[owner] = data.lists[owner].filter((item) => item !== moduleKey)
      data.lists[brushIndex].push(moduleKey)
      saveStringLists(surface, data)
      return
    }
    if (exists) {
      surface.excluded_cells = current.filter(([row, col]) => `${row}:${col}` !== key)
      data.lists[brushIndex].push(moduleKey)
    } else {
      surface.excluded_cells = [...current, [cell.row, cell.col]]
      data.lists[brushIndex] = data.lists[brushIndex].filter((item) => item !== moduleKey)
    }
    saveStringLists(surface, data)
    return
  }
  surface.excluded_cells = exists
    ? current.filter(([row, col]) => `${row}:${col}` !== key)
    : [...current, [cell.row, cell.col]]
  // Eigene Zuordnung (Pinsel/„Strings verteilen“) nicht verlieren: Entfernen
  // nimmt das Modul heraus, Einsetzen gibt es dem kürzesten String.
  if (data && manual) {
    if (exists) {
      let shortest = 0
      data.lists.forEach((list, index) => {
        if (list.length < data.lists[shortest].length) shortest = index
      })
      data.lists[shortest].push(moduleKey)
    } else {
      data.lists = data.lists.map((list) => list.filter((item) => item !== moduleKey))
    }
    saveStringLists(surface, data)
  }
}

function resetExcludedCells(surface) {
  if (!surface || !(surface.excluded_cells || []).length) return
  pushUndo(surface)
  surface.excluded_cells = []
}

function togglePlanModule(entry) {
  if (!entry?.surfaceId) return
  const surface = planner.value.surfaces.find((item) => item.id === entry.surfaceId)
  if (!surface) return
  toggleCell(surface, { row: entry.row, col: entry.col })
}

function selectPlanFreeModule(entry) {
  if (!entry?.surfaceId || !entry.freeId) return
  selectedSurfaceId.value = entry.surfaceId
  selectedFreeModuleId.value = entry.freeId
  focusSurfaceView()
}

// ---------------------------------------------------------------------------
// Freie Module: Ziehen, Auswahl, Drehen, Löschen, Hinzufügen
// ---------------------------------------------------------------------------
function ensureFreeModules(surface) {
  if (!Array.isArray(surface.free_modules)) surface.free_modules = []
  return surface.free_modules
}

function surfaceSnapshot(surface) {
  return {
    surfaceId: surface.id,
    excluded_cells: deepClone(surface.excluded_cells || []),
    free_modules: deepClone(surface.free_modules || []),
    roof_obstacles: deepClone(surface.roof_obstacles || []),
    string_modules: deepClone(surface.string_modules || []),
  }
}

function pushUndo(surface = selectedSurface.value) {
  if (!surface) return
  undoStack.value.push(surfaceSnapshot(surface))
  if (undoStack.value.length > 30) undoStack.value.shift()
}

function undoLast() {
  const snapshot = undoStack.value.pop()
  if (!snapshot) return
  const surface = planner.value.surfaces.find((item) => item.id === snapshot.surfaceId)
  if (!surface) return
  surface.excluded_cells = deepClone(snapshot.excluded_cells)
  surface.free_modules = deepClone(snapshot.free_modules)
  surface.roof_obstacles = deepClone(snapshot.roof_obstacles)
  if (snapshot.string_modules) surface.string_modules = deepClone(snapshot.string_modules)
  selectedSurfaceId.value = snapshot.surfaceId
  if (selectedFreeModuleId.value
    && !(surface.free_modules || []).some((item) => item.id === selectedFreeModuleId.value)) {
    selectedFreeModuleId.value = ''
  }
  confirmDeleteFree.value = false
  dragPreview.value = null
}

function freeValidationOptions(extra = {}) {
  return {
    excludePolygons: selectedSurface.value
      ? otherRoofPartPolygons(planner.value, selectedSurface.value)
      : [],
    ...extra,
  }
}

function freeCandidateInfo(module, options = {}) {
  const surface = selectedSurface.value
  const moduleType = selectedModuleType.value
  if (!surface || !moduleType || !module) return null
  return validateFreeModule(surface, module, moduleType, freeValidationOptions(options))
}

function freeFacePoints(corners) {
  const frame = surfacePreview.value?.frame
  if (!frame) return []
  return (corners || []).map(([x, y]) => localToFace(frame, [x, y]))
}

function freePointsString(corners) {
  // Flächen-y zeigt zum First, im SVG nach unten – deshalb gespiegelt.
  const mirror = surfacePreview.value?.mirror ?? 1
  return freeFacePoints(corners).map(([u, v]) => `${mirror * u},${-v}`).join(' ')
}

function focusSurfaceView() {
  try {
    surfaceViewRef.value?.focus?.({ preventScroll: true })
  } catch {
    surfaceViewRef.value?.focus?.()
  }
}

function freeOrientationLabel(orientation) {
  return orientation === 'landscape' ? 'quer' : 'hoch'
}

function freeLeftCm(module) {
  if (!module) return 0
  return Math.round((Number(module.x_m) || 0) * 100)
}

function freeBottomCm(module) {
  if (!module) return 0
  return Math.round((Number(module.y_m) || 0) * 100)
}

function setFreeLeftCm(module, event) {
  const value = Number(event?.target?.value)
  if (!module || !Number.isFinite(value)) return
  pushUndo()
  module.x_m = roundTo(value / 100, 2)
}

function setFreeBottomCm(module, event) {
  const value = Number(event?.target?.value)
  if (!module || !Number.isFinite(value)) return
  pushUndo()
  module.y_m = roundTo(value / 100, 2)
}

function addFreeModule() {
  const surface = selectedSurface.value
  const moduleType = selectedModuleType.value
  if (!surface || !moduleType) {
    toast.error('Bitte zuerst einen Modultyp für diese Fläche wählen.')
    return
  }
  if ((surface.free_modules || []).length >= MAX_FREE_MODULES) {
    toast.error(`Mehr als ${MAX_FREE_MODULES} freie Module sind nicht möglich.`)
    return
  }
  const spot = findFreeModuleSpot(surface, moduleType, freeValidationOptions())
  if (!spot) {
    toast.info('Kein Platz mehr frei')
    return
  }
  pushUndo()
  const module = {
    id: uid('free'),
    x_m: roundTo(spot.x_m, 2),
    y_m: roundTo(spot.y_m, 2),
    orientation: spot.orientation,
  }
  ensureFreeModules(surface).push(module)
  selectedFreeModuleId.value = module.id
}

function deleteSelectedFreeModule() {
  const surface = selectedSurface.value
  const module = selectedFreeModule.value
  if (!surface || !module) return
  pushUndo()
  surface.free_modules = (surface.free_modules || []).filter((item) => item.id !== module.id)
  selectedFreeModuleId.value = ''
}

function rotateSelectedFreeModule() {
  const surface = selectedSurface.value
  const module = selectedFreeModule.value
  const moduleType = selectedModuleType.value
  if (!surface || !module || !moduleType) return
  pushUndo()
  const before = moduleCellSize(moduleType, module.orientation)
  const orientation = module.orientation === 'landscape' ? 'portrait' : 'landscape'
  const after = moduleCellSize(moduleType, orientation)
  const centerX = (Number(module.x_m) || 0) + before.width / 2
  const centerY = (Number(module.y_m) || 0) + before.height / 2
  const candidate = {
    ...module,
    orientation,
    x_m: centerX - after.width / 2,
    y_m: centerY - after.height / 2,
  }
  const snapped = snapFreeModulePosition(
    surface,
    moduleType,
    candidate,
    candidate.x_m,
    candidate.y_m,
  )
  module.orientation = orientation
  module.x_m = roundTo(snapped.x, 2)
  module.y_m = roundTo(snapped.y, 2)
}

function moveSelectedFreeModule(dx, dy) {
  const module = selectedFreeModule.value
  if (!module) return
  pushUndo()
  module.x_m = roundTo((Number(module.x_m) || 0) + dx, 2)
  module.y_m = roundTo((Number(module.y_m) || 0) + dy, 2)
}

function deleteAllFreeModules() {
  const surface = selectedSurface.value
  if (!surface || !(surface.free_modules || []).length) return
  pushUndo()
  surface.free_modules = []
  selectedFreeModuleId.value = ''
  confirmDeleteFree.value = false
}

function handleSurfaceKeydown(event) {
  const module = selectedFreeModule.value
  if (!module) return
  const target = event.target
  const tag = String(target?.tagName || '').toLowerCase()
  if (tag === 'input' || tag === 'select' || tag === 'textarea' || target?.isContentEditable) return
  const key = String(event.key || '')
  if (key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    selectedFreeModuleId.value = ''
    confirmDeleteFree.value = false
    return
  }
  if (event.ctrlKey || event.metaKey || event.altKey) return
  if (key === 'Delete' || key === 'Backspace') {
    event.preventDefault()
    deleteSelectedFreeModule()
    return
  }
  if (key.toLowerCase() === 'r') {
    event.preventDefault()
    rotateSelectedFreeModule()
    return
  }
  const step = event.shiftKey ? 0.1 : 0.01
  const moves = {
    ArrowLeft: [-(surfacePreview.value?.mirror ?? 1) * step, 0],
    ArrowRight: [(surfacePreview.value?.mirror ?? 1) * step, 0],
    ArrowUp: [0, -(surfacePreview.value?.sign ?? -1) * step],
    ArrowDown: [0, (surfacePreview.value?.sign ?? -1) * step],
  }
  if (moves[key]) {
    event.preventDefault()
    moveSelectedFreeModule(...moves[key])
  }
}

function handleUndoKeydown(event) {
  if (!props.open) return
  if (!(event.ctrlKey || event.metaKey) || event.shiftKey) return
  if (String(event.key).toLowerCase() !== 'z') return
  const target = event.target
  const tag = String(target?.tagName || '').toLowerCase()
  if (tag === 'input' || tag === 'textarea' || tag === 'select' || target?.isContentEditable) return
  event.preventDefault()
  undoLast()
}

function handleWindowPointerUp() {
  if (dragCell.value || dragFree.value || dragObstacle.value) endSurfacePointer()
}

onMounted(() => {
  window.addEventListener('keydown', handleUndoKeydown)
  window.addEventListener('pointerup', handleWindowPointerUp)
  window.addEventListener('pointercancel', cancelSurfacePointer)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleUndoKeydown)
  window.removeEventListener('pointerup', handleWindowPointerUp)
  window.removeEventListener('pointercancel', cancelSurfacePointer)
  if (shadowTimer) {
    clearTimeout(shadowTimer)
    shadowTimer = null
  }
  if (stringShadowTimer) {
    clearTimeout(stringShadowTimer)
    stringShadowTimer = null
  }
})

// ---------------------------------------------------------------------------
// Dachteile (L-, T-, U-Form)
// ---------------------------------------------------------------------------
function applyRoofPartsSuggestion() {
  const suggestion = roofDecomposition.value
  if (!suggestion?.parts?.length) return
  roofSuggestionDismissed.value = false
  planner.value.roof_parts = suggestion.parts
  applyRoofToSurfaces()
  toast.success(`Das Haus wurde in ${suggestion.parts.length} Dachteile zerlegt.`)
}

function treatAsSingleRoof() {
  roofSuggestionDismissed.value = true
  planner.value.roof_parts = []
  applyRoofToSurfaces()
  toast.info('Alle Dachteile entfernt – es gilt wieder ein Dach für das ganze Haus.')
}

function addRoofPart() {
  const form = roofPartForm.value
  const width = Math.max(0.5, Number(form.width_m) || 1)
  const height = Math.max(0.5, Number(form.height_m) || 1)
  const bearing = wrapAzimuth(form.rotation_deg)
  const index = (planner.value.roof_parts || []).length + 1
  planner.value.roof_parts.push({
    id: uid('roof_part'),
    name: String(form.name || '').trim() || `Dachteil ${index}`,
    polygon_local: rectangleLocalPolygon(
      Number(form.center_x_m) || 0,
      Number(form.center_y_m) || 0,
      width,
      height,
      bearing,
    ),
    type: planner.value.roof.type,
    ridge_azimuth: roundTo(width >= height ? bearing : wrapAzimuth(bearing + 90), 1),
    pitch_deg: planner.value.roof.pitch_deg,
    eave_height_m: planner.value.roof.eave_height_m,
    ridge_offset_m: 0,
    hip_depth_start_m: null,
    hip_depth_end_m: null,
    end_start: null,
    end_end: null,
  })
  roofPartForm.value = {
    name: '', width_m: 6, height_m: 5, center_x_m: 0, center_y_m: 0, rotation_deg: 90,
  }
  applyRoofToSurfaces()
}

function removeRoofPart(index) {
  planner.value.roof_parts.splice(index, 1)
  applyRoofToSurfaces()
}

function setRoofType(type) {
  if (!['gable', 'hip', 'shed', 'flat'].includes(type)) return
  setRoofTypeForPart(planner.value, selectedPartIndex.value, type)
}

function selectRoofPart(index) {
  const part = planner.value.roof_parts[index]
  if (!part) return
  const prefix = `roof_part${index + 1}_`
  const surface = planner.value.surfaces.find((item) => String(item.id).startsWith(prefix))
  if (surface) selectedSurfaceId.value = surface.id
}

function partCenter(part) {
  const points = part?.polygon_local || []
  if (!points.length) return { x: 0, y: 0 }
  return {
    x: points.reduce((sum, point) => sum + Number(point[0]), 0) / points.length,
    y: points.reduce((sum, point) => sum + Number(point[1]), 0) / points.length,
  }
}

function partRotation(part) {
  const frame = surfaceFrame(part)
  return roundTo((Math.atan2(frame.ex[0], frame.ex[1]) * 180 / Math.PI + 360) % 360, 1)
}

function translatePart(part, dx, dy) {
  part.polygon_local = (part.polygon_local || []).map((point) => [
    roundTo(Number(point[0]) + dx, 2),
    roundTo(Number(point[1]) + dy, 2),
  ])
}

function setPartCenter(part, axis, event) {
  const value = Number(event?.target?.value)
  if (!Number.isFinite(value)) return
  const center = partCenter(part)
  if (axis === 'x') translatePart(part, value - center.x, 0)
  else translatePart(part, 0, value - center.y)
}

function setPartRotation(part, event) {
  const value = Number(event?.target?.value)
  if (!Number.isFinite(value)) return
  const center = partCenter(part)
  const delta = (value - partRotation(part)) * Math.PI / 180
  const cos = Math.cos(delta)
  const sin = Math.sin(delta)
  part.polygon_local = (part.polygon_local || []).map((point) => {
    const dx = Number(point[0]) - center.x
    const dy = Number(point[1]) - center.y
    return [
      roundTo(center.x + dx * cos - dy * sin, 2),
      roundTo(center.y + dx * sin + dy * cos, 2),
    ]
  })
}

function partArea(part) {
  return polygonArea(part?.polygon_local || [])
}

// ---------------------------------------------------------------------------
// Hindernisse auf der Fläche (Dachfenster, Kamin, Lüfter …)
// ---------------------------------------------------------------------------
const OBSTACLE_PRESETS = [
  { key: 'skylight-78', label: 'Dachfenster 78 × 118 cm', kind: 'skylight', width_m: 0.78, height_m: 1.18, height_above_roof_m: 0.0 },
  { key: 'skylight-114', label: 'Dachfenster 114 × 118 cm', kind: 'skylight', width_m: 1.14, height_m: 1.18, height_above_roof_m: 0.0 },
  { key: 'chimney', label: 'Kamin 50 × 50 cm', kind: 'chimney', width_m: 0.5, height_m: 0.5, height_above_roof_m: 0.9 },
  { key: 'vent', label: 'Lüfter 20 × 20 cm', kind: 'vent', width_m: 0.2, height_m: 0.2, height_above_roof_m: 0.3 },
  { key: 'custom', label: 'Eigene Maße', kind: 'other', width_m: 0.5, height_m: 0.5, height_above_roof_m: 0.5 },
]

function addRoofObstacle(preset) {
  const surface = selectedSurface.value
  if (!surface) return
  pushUndo(surface)
  const frame = surfaceFrame(surface)
  const width = Math.max(0.05, Number(preset.width_m) || 0.5)
  const height = Math.max(0.05, Number(preset.height_m) || 0.5)
  // New obstacles start centred in the face system, i.e. parallel to the
  // module grid on rotated roofs as well.  The vertex average also stays
  // inside trapezoid/triangle faces where the bounding-box centre would not.
  const facePoints = frame.facePoints.length
    ? frame.facePoints
    : rectangleCorners(0, 0, frame.width, frame.height)
  const centerX = facePoints.reduce((sum, point) => sum + point[0], 0) / facePoints.length
  const centerY = facePoints.reduce((sum, point) => sum + point[1], 0) / facePoints.length
  surface.roof_obstacles = [
    ...(surface.roof_obstacles || []),
    {
      id: uid('obstacle'),
      kind: preset.kind,
      label: preset.kind === 'other' ? 'Hindernis' : preset.label.split(' ')[0],
      x_m: roundTo(centerX - width / 2, 2),
      y_m: roundTo(centerY - height / 2, 2),
      width_m: width,
      height_m: height,
      margin_m: 0.2,
      height_above_roof_m: roundTo(Math.max(0, Math.min(10, Number(preset.height_above_roof_m) || 0)), 2),
    },
  ]
}

function removeRoofObstacle(obstacle) {
  const surface = selectedSurface.value
  if (!surface || !obstacle) return
  pushUndo(surface)
  surface.roof_obstacles = (surface.roof_obstacles || [])
    .filter((item) => item.id !== obstacle.id)
}

function obstacleLeft(obstacle) {
  return roundTo(Number(obstacle?.x_m) || 0, 2)
}

function obstacleBottom(obstacle) {
  return roundTo(Number(obstacle?.y_m) || 0, 2)
}

function obstacleHeightAboveRoof(obstacle) {
  const value = Number(obstacle?.height_above_roof_m)
  return Number.isFinite(value) ? roundTo(Math.max(0, Math.min(10, value)), 2) : 0
}

function setObstacleHeightAboveRoof(obstacle, event) {
  const value = Number(event?.target?.value)
  if (!Number.isFinite(value)) return
  pushUndo()
  obstacle.height_above_roof_m = roundTo(Math.max(0, Math.min(10, value)), 2)
}

const OBSTACLE_KIND_LABELS = {
  skylight: 'Dachfenster',
  chimney: 'Kamin',
  vent: 'Lüfter',
  other: 'Hindernis',
}

function setObstacleKind(obstacle, event) {
  const kind = String(event.target.value || 'other')
  obstacle.kind = kind
  obstacle.label = OBSTACLE_KIND_LABELS[kind] || 'Hindernis'
}

function setObstacleLeft(obstacle, event) {
  const value = Number(event?.target?.value)
  if (!Number.isFinite(value)) return
  pushUndo()
  obstacle.x_m = roundTo(value, 2)
}

function setObstacleBottom(obstacle, event) {
  const value = Number(event?.target?.value)
  if (!Number.isFinite(value)) return
  pushUndo()
  obstacle.y_m = roundTo(value, 2)
}

function eventToFace(event) {
  const target = event?.currentTarget
  const svg = target?.ownerSVGElement || target
  const preview = surfacePreview.value
  if (!svg || !preview) return null
  // Exakte Umrechnung über die Bildschirm-Matrix des SVG. Die Bounding-Box
  // allein ist falsch, sobald das Bild wegen preserveAspectRatio schmaler als
  // der Rahmen gezeichnet wird – dann läuft die Maus dem Modul davon.
  const matrix = svg.getScreenCTM?.()
  if (matrix && typeof svg.createSVGPoint === 'function') {
    const pt = svg.createSVGPoint()
    pt.x = Number(event.clientX) || 0
    pt.y = Number(event.clientY) || 0
    const local = pt.matrixTransform(matrix.inverse())
    if (Number.isFinite(local.x) && Number.isFinite(local.y)) return [(preview.mirror ?? 1) * local.x, (preview.sign ?? -1) * local.y]
  }
  const rect = svg.getBoundingClientRect?.()
  if (!rect) return null
  const [vx, vy, vw, vh] = String(preview.viewBox).split(' ').map(Number)
  if (!(vw > 0) || !(vh > 0) || !(rect.width > 0) || !(rect.height > 0)) return null
  const x = vx + ((Number(event.clientX) || 0) - rect.left) / rect.width * vw
  const svgY = vy + ((Number(event.clientY) || 0) - rect.top) / rect.height * vh
  return [(preview.mirror ?? 1) * x, (preview.sign ?? -1) * svgY]
}

function startObstacleDrag(obstacle, event) {
  if (!obstacle) return
  const point = eventToFace(event)
  if (!point) return
  focusSurfaceView()
  pushUndo()
  dragObstacle.value = {
    id: obstacle.id,
    x: point[0],
    y: point[1],
    origX: Number(obstacle.x_m) || 0,
    origY: Number(obstacle.y_m) || 0,
  }
  try {
    event.currentTarget?.setPointerCapture?.(event.pointerId)
  } catch {
    // Pointer-Capture ist nur ein Komfort; Ziehen funktioniert auch ohne.
  }
}

function moveObstacle(event) {
  if (!dragObstacle.value || !selectedSurface.value) return
  const point = eventToFace(event)
  if (!point) return
  const obstacle = (selectedSurface.value.roof_obstacles || [])
    .find((item) => item.id === dragObstacle.value.id)
  if (!obstacle) return
  // Pointer delta and obstacle position are both face coordinates; no
  // conversion into the house frame is needed.
  const du = point[0] - dragObstacle.value.x
  const dv = point[1] - dragObstacle.value.y
  obstacle.x_m = roundTo(dragObstacle.value.origX + du, 2)
  obstacle.y_m = roundTo(dragObstacle.value.origY + dv, 2)
}

function endObstacleDrag() {
  dragObstacle.value = null
}

function startCellDrag(cell, event) {
  if (!cell || cell.clipped || cell.obstacle || cell.inOtherPart) return
  if (event?.button !== undefined && event.button !== 0) return
  const point = eventToFace(event)
  if (!point) return
  focusSurfaceView()
  selectedFreeModuleId.value = ''
  confirmDeleteFree.value = false
  suppressCellClick = false
  const surface = selectedSurface.value
  // Pointer and grid both live in face coordinates; only the offset between
  // the grabbed point and the cell centre is needed.
  const centerU = cell.x + cell.width / 2
  const centerV = cell.y + cell.height / 2
  dragCell.value = {
    cell,
    startX: Number(event.clientX) || 0,
    startY: Number(event.clientY) || 0,
    offsetX: point[0] - centerU,
    offsetY: point[1] - centerV,
    active: false,
  }
  try {
    event.currentTarget?.setPointerCapture?.(event.pointerId)
  } catch {
    // Pointer-Capture ist nur ein Komfort; Ziehen funktioniert auch ohne.
  }
}

function startFreeDrag(module, event) {
  if (!module || (event?.button !== undefined && event.button !== 0)) return
  const point = eventToFace(event)
  if (!point) return
  focusSurfaceView()
  selectedFreeModuleId.value = module.id
  confirmDeleteFree.value = false
  dragFree.value = {
    id: module.id,
    module,
    startX: Number(event.clientX) || 0,
    startY: Number(event.clientY) || 0,
    offsetX: point[0] - (Number(module.x_m) || 0),
    offsetY: point[1] - (Number(module.y_m) || 0),
    active: false,
  }
  try {
    event.currentTarget?.setPointerCapture?.(event.pointerId)
  } catch {
    // Pointer-Capture ist nur ein Komfort; Ziehen funktioniert auch ohne.
  }
}

function moveSurfacePointer(event) {
  if (dragObstacle.value) {
    moveObstacle(event)
    return
  }
  const point = eventToFace(event)
  if (!point) return
  const surface = selectedSurface.value
  const moduleType = selectedModuleType.value
  if (!surface || !moduleType) return
  if (dragCell.value) {
    const drag = dragCell.value
    if (!drag.active) {
      const distance = Math.hypot(
        (Number(event.clientX) || 0) - drag.startX,
        (Number(event.clientY) || 0) - drag.startY,
      )
      if (distance < 4) return
      drag.active = true
      pushUndo(surface)
    }
    const orientation = surface.orientation === 'landscape' ? 'landscape' : 'portrait'
    const size = moduleCellSize(moduleType, orientation)
    const candidate = {
      id: `__drag_${drag.cell.row}_${drag.cell.col}`,
      x_m: point[0] - drag.offsetX - size.width / 2,
      y_m: point[1] - drag.offsetY - size.height / 2,
      orientation,
    }
    const ignoreCellKey = `${drag.cell.row}:${drag.cell.col}`
    const snapped = snapFreeModulePosition(
      surface,
      moduleType,
      candidate,
      candidate.x_m,
      candidate.y_m,
      { altKey: event.altKey, ignoreCellKey },
    )
    candidate.x_m = snapped.x
    candidate.y_m = snapped.y
    const info = freeCandidateInfo(candidate, {
      ignoreFreeId: candidate.id,
      ignoreCellKey,
    })
    if (!info) return
    dragPreview.value = {
      source: 'cell',
      candidate,
      valid: info.valid,
      points: freePointsString(info.corners),
      reasons: info.reasons,
    }
    return
  }
  if (dragFree.value) {
    const drag = dragFree.value
    if (!drag.active) {
      const distance = Math.hypot(
        (Number(event.clientX) || 0) - drag.startX,
        (Number(event.clientY) || 0) - drag.startY,
      )
      if (distance < 4) return
      drag.active = true
      pushUndo(surface)
    }
    const candidate = {
      ...drag.module,
      x_m: point[0] - drag.offsetX,
      y_m: point[1] - drag.offsetY,
    }
    const snapped = snapFreeModulePosition(
      surface,
      moduleType,
      candidate,
      candidate.x_m,
      candidate.y_m,
      { altKey: event.altKey },
    )
    candidate.x_m = snapped.x
    candidate.y_m = snapped.y
    const info = freeCandidateInfo(candidate, { ignoreFreeId: drag.id })
    if (!info) return
    dragPreview.value = {
      source: 'free',
      candidate,
      valid: info.valid,
      points: freePointsString(info.corners),
      reasons: info.reasons,
    }
  }
}

function endSurfacePointer() {
  if (dragObstacle.value) {
    endObstacleDrag()
    return
  }
  const surface = selectedSurface.value
  const preview = dragPreview.value
  if (dragCell.value) {
    const drag = dragCell.value
    if (!drag.active && surface) {
      // Kurzer Klick: wie bisher Modul weglassen/einsetzen. Der zusätzliche
      // Klick-Handler wird dadurch unterdrückt, falls der Browser ihn auslöst.
      toggleCell(surface, drag.cell)
      suppressCellClick = true
      setTimeout(() => { suppressCellClick = false }, 0)
    }
    if (drag.active && surface && preview?.candidate && !preview.valid) {
      toast.info(`Dort passt das Modul nicht: ${freeReasonText(preview.reasons)}. Es bleibt an seinem Platz.`)
    }
    if (drag.active && surface && preview?.candidate && preview.valid) {
      const result = cellToFreeModule(surface, drag.cell, {
        id: uid('free'),
        x_m: preview.candidate.x_m,
        y_m: preview.candidate.y_m,
        orientation: preview.candidate.orientation,
      })
      if (result) {
        surface.excluded_cells = result.excluded_cells
        ensureFreeModules(surface).push(result.free_module)
        selectedFreeModuleId.value = result.free_module.id
        suppressCellClick = true
        setTimeout(() => { suppressCellClick = false }, 0)
      }
    }
    dragCell.value = null
    dragPreview.value = null
    return
  }
  if (dragFree.value) {
    const drag = dragFree.value
    if (drag.active && surface && preview?.candidate && !preview.valid) {
      toast.info(`Dort passt das Modul nicht: ${freeReasonText(preview.reasons)}. Es bleibt an seinem Platz.`)
    }
    if (drag.active && surface && preview?.candidate && preview.valid) {
      const module = (surface.free_modules || []).find((item) => item.id === drag.id)
      if (module) {
        module.x_m = roundTo(preview.candidate.x_m, 2)
        module.y_m = roundTo(preview.candidate.y_m, 2)
        module.orientation = preview.candidate.orientation
      }
    }
    selectedFreeModuleId.value = drag.id
    dragFree.value = null
    dragPreview.value = null
  }
}

const FREE_REASON_TEXT = {
  outside: 'es ragt über den Randabstand der Dachfläche',
  raster: 'es überlappt ein anderes Modul',
  obstacle: 'es überlappt ein Hindernis samt Sicherheitsabstand',
  free_module: 'es überlappt ein frei gesetztes Modul',
  other_part: 'es liegt auf einem anderen Dachteil',
  no_module: 'kein Modultyp gewählt',
}
function freeReasonText(reasons) {
  const list = (reasons || []).map((key) => FREE_REASON_TEXT[key] || key)
  return list.length ? list.join(', ') : 'ungültige Lage'
}

function cancelSurfacePointer() {
  dragCell.value = null
  dragFree.value = null
  dragPreview.value = null
  endObstacleDrag()
}

function handleCellClick(surface, cell) {
  if (suppressCellClick) {
    suppressCellClick = false
    return
  }
  toggleCell(surface, cell)
}

function surfaceEventFacePoint(event) {
  let svg = surfaceSvgRef.value
  if (!svg) {
    const target = event?.currentTarget || event?.target
    if (target?.tag === 'svg') svg = target
    else if (target?.ownerSVGElement) svg = target.ownerSVGElement
    else {
      let node = target
      while (node && node.tag !== 'svg') node = node.parent
      svg = node
    }
  }
  if (!svg) return null
  const clientX = Number(event?.clientX)
  const clientY = Number(event?.clientY)
  if (!Number.isFinite(clientX) || !Number.isFinite(clientY)) return null
  if (typeof svg.createSVGPoint === 'function' && typeof svg.getScreenCTM === 'function') {
    try {
      const ctm = svg.getScreenCTM()
      if (ctm) {
        const point = svg.createSVGPoint()
        point.x = clientX
        point.y = clientY
        const local = point.matrixTransform(ctm.inverse())
        return { x: (surfacePreview.value?.mirror ?? 1) * Number(local.x), y: -Number(local.y) }
      }
    } catch {
      // Fallback unten (z. B. In-Memory-Renderer ohne echte SVG-Matrix).
    }
  }
  const viewBox = String(svg.getAttribute?.('viewBox') || svg.props?.viewBox || '')
    .trim()
    .split(/\s+/)
    .map(Number)
  const rect = svg.getBoundingClientRect?.()
  if (viewBox.length !== 4 || !(rect?.width > 0) || !(rect?.height > 0)) return null
  const [vx, vy, vw, vh] = viewBox
  return {
    x: (surfacePreview.value?.mirror ?? 1) * (vx + ((clientX - rect.left) / rect.width) * vw),
    y: -(vy + ((clientY - rect.top) / rect.height) * vh),
  }
}

function handleSurfaceBackgroundClick(event) {
  if (suppressCellClick) {
    suppressCellClick = false
    return
  }
  const surface = selectedSurface.value
  const moduleType = selectedModuleType.value
  if (!surface || !moduleType) return
  const point = surfaceEventFacePoint(event)
  if (!point) return
  const result = freeModuleAtFacePoint(
    surface,
    moduleType,
    point,
    freeValidationOptions({ id: uid('free') }),
  )
  if (!result) {
    toast.info('Dort ist kein Platz für ein Modul – bitte innerhalb der Dachfläche klicken.')
    return
  }
  if (result.cell) {
    // Innerhalb einer Rasterzelle schaltet der normale Zellklick.
    return
  }
  if (!result.free) {
    toast.info('Dort ist kein Platz für ein Modul – außerhalb der Fläche, auf einem Hindernis oder überlappend.')
    return
  }
  if ((surface.free_modules || []).length >= MAX_FREE_MODULES) {
    toast.error(`Mehr als ${MAX_FREE_MODULES} freie Module sind nicht möglich.`)
    return
  }
  pushUndo(surface)
  ensureFreeModules(surface).push(result.free)
  selectedFreeModuleId.value = result.free.id
  confirmDeleteFree.value = false
  toast.success('Modul hinzugefügt – mit „Rückgängig“ oder Entf wieder entfernen.')
}

function surfaceKwp(surface) {
  return surfaceModuleGrid(planner.value, surface).kwp
}

function addFree() {
  const surface = addFreeSurface(planner.value, freeForm.value)
  selectedSurfaceId.value = surface.id
  step.value = 5
  toast.success('Freie Fläche angelegt.')
}

function removeSurface(surface) {
  planner.value.surfaces = planner.value.surfaces.filter((item) => item.id !== surface.id)
  if (selectedSurfaceId.value === surface.id) {
    selectedSurfaceId.value = planner.value.surfaces[0]?.id || ''
  }
}

// Vorzeichen für „oben First, unten Traufe“ (06.12.26): Bei älteren
// Satteldach-Flächen läuft die Flächenkoordinate v vom First zur Traufe
// (siehe surfacePlanProjection, „Legacy-Giebelfläche“). Dann darf die Ansicht
// NICHT gespiegelt werden, sonst liegen Dachfenster/Kamin seitenverkehrt.
// Rückgabe: SVG-y = sign × v  (−1 = v läuft hangaufwärts, +1 = hangabwärts).
function faceSvgSign(surface, frame = surfaceFrame(surface)) {
  const azimuth = Number(surface?.azimuth)
  if (surface?.kind !== 'roof' || !Number.isFinite(azimuth) || !frame?.ey) return -1
  const up = [-Math.sin(azimuth * Math.PI / 180), -Math.cos(azimuth * Math.PI / 180)]
  const eyUpslope = frame.ey[0] * up[0] + frame.ey[1] * up[1]
  return eyUpslope < -0.5 ? 1 : -1
}

// Waagrechte Laufrichtung: Die Ansicht zeigt die Fläche so, wie man sie von
// außen (vor der Traufe stehend) sieht. Läuft das Raster (u) dabei nach links,
// wird die Ansicht gespiegelt (z. B. Westseite eines Satteldachs).
function faceSvgMirror(surface, frame = surfaceFrame(surface)) {
  const azimuth = Number(surface?.azimuth)
  if (surface?.kind !== 'roof' || !Number.isFinite(azimuth) || !frame?.ex) return 1
  if (!(Number(surface?.tilt) > 0.5)) return 1
  const up = [-Math.sin(azimuth * Math.PI / 180), -Math.cos(azimuth * Math.PI / 180)]
  const right = [up[1], -up[0]]
  return frame.ex[0] * right[0] + frame.ex[1] * right[1] < -0.2 ? -1 : 1
}

const surfacePreview = computed(() => {
  const surface = selectedSurface.value
  if (!surface) return null
  const frame = surfaceFrame(surface)
  const sign = faceSvgSign(surface, frame)
  const mirror = faceSvgMirror(surface, frame)
  const grid = selectedGrid.value
  const faceHeight = Math.max(frame.height, 0.5)
  // Normalfall: Flächen-y läuft von der Traufe (0) zum First → gespiegelt.
  // Ältere Satteldach-Flächen (v vom First weg) bleiben ungespiegelt.
  const toSvg = (u, v) => [mirror * u, sign * v]
  const points = frame.facePoints.map(([u, v]) => toSvg(u, v).join(',')).join(' ')
  const gap = grid?.cellWidth
    ? Math.min(grid.cellWidth, grid.cellHeight) * 0.04
    : 0
  const modules = (grid?.cells || []).slice(0, 4000).map((cell) => {
    const x = (mirror < 0 ? -(cell.x + cell.width) : cell.x) + gap / 2
    // Rechteck-Oberkante im SVG (je nach Laufrichtung von v).
    const y = (sign < 0 ? -(cell.y + cell.height) : cell.y) + gap / 2
    const width = Math.max(0.02, cell.width - gap)
    const height = Math.max(0.02, cell.height - gap)
    return {
      ...cell,
      x,
      y,
      width,
      height,
      shadow: shadowInfoFor(`cell:${cell.row}:${cell.col}`),
      state: cell.clipped
        ? 'clipped'
        : cell.excluded
          ? 'excluded'
          : cell.obstacle
            ? 'obstacle'
            : cell.inOtherPart
              ? 'other'
              : 'usable',
    }
  })
  const obstacles = (surface.roof_obstacles || []).map((obstacle) => {
    const x = Number(obstacle.x_m) || 0
    const y = Number(obstacle.y_m) || 0
    const width = Math.max(0.01, Number(obstacle.width_m) || 0.01)
    const height = Math.max(0.01, Number(obstacle.height_m) || 0.01)
    // Obstacles are stored in face coordinates already, so their rectangle is
    // axis-aligned to the module grid in this view.
    const faceCorners = rectangleCorners(x, y, width, height)
    const [cx, cy] = toSvg(x + width / 2, y + height / 2)
    return {
      obstacle,
      id: obstacle.id,
      points: faceCorners.map(([u, v]) => toSvg(u, v).join(',')).join(' '),
      facePoints: faceCorners,
      cx,
      cy,
      label: `${(Number(obstacle.width_m) || 0).toLocaleString('de-DE')} × ${(Number(obstacle.height_m) || 0).toLocaleString('de-DE')} m`,
    }
  })
  const freeModules = (grid?.freeModules || []).map((info) => {
    const faceCorners = info.corners.map(([x, y]) => localToFace(frame, [x, y]))
    const svgCorners = faceCorners.map(([u, v]) => toSvg(u, v))
    const cx = svgCorners.reduce((sum, point) => sum + point[0], 0) / (svgCorners.length || 1)
    const cy = svgCorners.reduce((sum, point) => sum + point[1], 0) / (svgCorners.length || 1)
    return {
      ...info,
      module: (surface.free_modules || []).find((item) => item.id === info.id) || info,
      faceCorners,
      cx,
      cy,
      points: svgCorners.map((point) => point.join(',')).join(' '),
      orientationLabel: freeOrientationLabel(info.orientation),
      shadow: shadowInfoFor(`free:${info.id}`),
    }
  })
  const allU = [
    ...frame.facePoints.map((point) => point[0]),
    ...(grid?.cells || []).flatMap((cell) => [cell.x, cell.x + cell.width]),
    ...freeModules.flatMap((item) => item.faceCorners.map((point) => point[0])),
    ...obstacles.flatMap((item) => item.facePoints.map((point) => point[0])),
  ]
  const allV = [
    ...frame.facePoints.map((point) => point[1]),
    ...(grid?.cells || []).flatMap((cell) => [cell.y, cell.y + cell.height]),
    ...freeModules.flatMap((item) => item.faceCorners.map((point) => point[1])),
    ...obstacles.flatMap((item) => item.facePoints.map((point) => point[1])),
  ]
  const minU = Math.min(0, ...allU)
  const maxU = Math.max(frame.width, ...allU)
  const minV = Math.min(0, ...allV)
  const maxV = Math.max(faceHeight, ...allV)
  const pad = Math.max(0.2, Math.max(maxU - minU, maxV - minV) * 0.04)
  return {
    viewBox: `${(mirror < 0 ? -maxU : minU) - pad} ${(sign < 0 ? -maxV : minV) - pad} ${maxU - minU + pad * 2} ${maxV - minV + pad * 2}`,
    sign,
    mirror,
    points,
    modules,
    obstacles,
    freeModules,
    face: { width: frame.width, height: frame.height },
    faceHeight,
    frame,
    isRoof: surface.kind === 'roof',
    tooMany: (grid?.cells?.length || 0) > 4000,
    surface,
    grid,
  }
})

// ---------------------------------------------------------------------------
// Schatten der Hindernisse (nur eigene Dachfläche)
// ---------------------------------------------------------------------------
const shadowByKey = computed(() => shadowReport.value?.byKey || {})

const shadowDateParts = computed(() => {
  const [month, day] = String(shadowDate.value || '12-21').split('-').map(Number)
  return { month: month || 12, day: day || 21 }
})

const shadowClock = computed(() => {
  const minutes = Math.max(0, Math.min(24 * 60 - 1, Math.round(Number(shadowMinutes.value) || 0)))
  return `${String(Math.floor(minutes / 60)).padStart(2, '0')}:${String(minutes % 60).padStart(2, '0')}`
})

const shadowDateObject = computed(() => {
  const { month, day } = shadowDateParts.value
  const minutes = Math.max(0, Math.min(24 * 60 - 1, Math.round(Number(shadowMinutes.value) || 0)))
  return new Date(
    new Date().getFullYear(),
    month - 1,
    day,
    Math.floor(minutes / 60),
    minutes % 60,
    0,
    0,
  )
})

const shadowPreview = computed(() => {
  const surface = selectedSurface.value
  if (!surface) return null
  return shadowAt({
    surface,
    latitude: props.site.latitude,
    longitude: props.site.longitude,
    timezone: props.site.timezone,
    date: shadowDateObject.value,
  })
})

const shadowOverlay = computed(() => {
  if (!showShadow.value || !shadowPreview.value) return []
  return shadowPreview.value.polygons.map((item) => ({
    ...item,
    points: item.polygon.map(([u, v]) => `${(surfacePreview.value?.mirror ?? 1) * u},${(surfacePreview.value?.sign ?? -1) * v}`).join(' '),
  }))
})

const shadowSunHint = computed(() => {
  const preview = shadowPreview.value
  if (!preview) return ''
  if (!preview.aboveHorizon) return 'Sonne unter dem Horizont – kein Schatten.'
  if (!preview.inFront) {
    return 'Sonne steht hinter der Fläche – kein Schatten (das Modul liegt im Eigenschatten).'
  }
  const base = `Sonne: ${Math.round(preview.elevation)}° hoch, Azimut ${Math.round(preview.azimuth)}°`
  if (preview.weak) {
    return `${base} – trifft die Fläche nur streifend (${Math.round(preview.incidenceDeg)}° Einfallswinkel, `
      + `ca. ${Math.round(preview.directOnPlane)} W/m² direkt). Der Schatten kostet jetzt praktisch keinen Ertrag.`
  }
  return base
})

const surfaceHasShadowChimney = computed(() => (
  (selectedSurface.value?.roof_obstacles || []).some((obstacle) => (
    String(obstacle.kind) === 'chimney'
    && Number(obstacle.height_above_roof_m) > 0
  ))
))

const shadowSummary = computed(() => {
  const report = shadowReport.value
  if (!report) return ''
  if (!report.obstacleCount) {
    return 'Keine Hindernisse mit Höhe über Dach – kein Schatten.'
  }
  const total = report.counts.red + report.counts.yellow
  const shadedChimney = report.modules.some((entry) => (
    entry.level !== 'none' && entry.dominantKind === 'chimney'
  ))
  const noun = shadedChimney || (total === 0 && surfaceHasShadowChimney.value)
    ? 'Kaminschatten'
    : 'Hindernis-Schatten'
  if (!total) return `Kein Modul mit spürbarem ${noun}.`
  return `${total} Modul${total === 1 ? '' : 'e'} mit spürbarem ${noun} `
    + `(rot: ${report.counts.red}, gelb: ${report.counts.yellow})`
})

const shadowSignature = computed(() => {
  const surface = selectedSurface.value
  const moduleType = selectedModuleType.value
  if (!surface || !moduleType) return ''
  return JSON.stringify({
    site: [
      Number(props.site.latitude),
      Number(props.site.longitude),
      String(props.site.timezone || ''),
    ],
    surface: {
      id: surface.id,
      kind: surface.kind,
      polygon_local: surface.polygon_local,
      azimuth: Number(surface.azimuth),
      tilt: Number(surface.tilt),
      rows: Number(surface.rows),
      cols: Number(surface.cols),
      orientation: surface.orientation,
      module_type_id: surface.module_type_id,
      edge_margin_m: Number(surface.edge_margin_m),
      grid_offset_x_m: Number(surface.grid_offset_x_m),
      grid_offset_y_m: Number(surface.grid_offset_y_m),
      excluded_cells: surface.excluded_cells || [],
      roof_obstacles: (surface.roof_obstacles || []).map((obstacle) => [
        obstacle.id,
        obstacle.kind,
        obstacle.label,
        obstacle.x_m,
        obstacle.y_m,
        obstacle.width_m,
        obstacle.height_m,
        obstacle.margin_m,
        obstacle.height_above_roof_m,
      ]),
      free_modules: (surface.free_modules || []).map((module) => [
        module.id,
        module.x_m,
        module.y_m,
        module.orientation,
      ]),
    },
    module: [
      Number(moduleType.width_m) || 0,
      Number(moduleType.height_m) || 0,
    ],
  })
})

function scheduleShadowReport(delay = 300) {
  if (shadowTimer) clearTimeout(shadowTimer)
  shadowTimer = setTimeout(() => {
    shadowTimer = null
    runShadowReport()
  }, delay)
}

function runShadowReport() {
  const surface = selectedSurface.value
  const moduleType = selectedModuleType.value
  if (!props.open || !surface || !moduleType) {
    shadowReport.value = null
    return
  }
  const token = ++shadowRunToken
  shadowReportBusy.value = true
  shadowReportError.value = ''
  try {
    const report = computeSurfaceShadowReport({
      surface,
      moduleType,
      grid: surfaceModuleGrid(planner.value, surface),
      site: props.site,
    })
    if (token !== shadowRunToken) return
    shadowReport.value = report
  } catch (error) {
    if (token !== shadowRunToken) return
    shadowReport.value = null
    shadowReportError.value = error?.message || 'Schatten konnte nicht berechnet werden.'
  } finally {
    if (token === shadowRunToken) shadowReportBusy.value = false
  }
}

watch(shadowSignature, () => scheduleShadowReport(300), { immediate: true })

// ---------------------------------------------------------------------------
// Teilschatten je String (Schritt 5, Ergebnis und PDF)
// ---------------------------------------------------------------------------
function surfaceShadowSignal(surface) {
  const moduleType = moduleTypeById(planner.value, surface.module_type_id)
    || plannerModuleType.value
  return {
    id: surface.id,
    kind: surface.kind,
    polygon_local: surface.polygon_local,
    azimuth: Number(surface.azimuth),
    tilt: Number(surface.tilt),
    rows: Number(surface.rows),
    cols: Number(surface.cols),
    orientation: surface.orientation,
    module_type_id: surface.module_type_id,
    edge_margin_m: Number(surface.edge_margin_m),
    grid_offset_x_m: Number(surface.grid_offset_x_m),
    grid_offset_y_m: Number(surface.grid_offset_y_m),
    excluded_cells: surface.excluded_cells || [],
    roof_obstacles: (surface.roof_obstacles || []).map((obstacle) => [
      obstacle.id,
      obstacle.kind,
      obstacle.label,
      obstacle.x_m,
      obstacle.y_m,
      obstacle.width_m,
      obstacle.height_m,
      obstacle.margin_m,
      obstacle.height_above_roof_m,
    ]),
    free_modules: (surface.free_modules || []).map((module) => [
      module.id,
      module.x_m,
      module.y_m,
      module.orientation,
    ]),
    module: [
      Number(moduleType?.width_m) || 0,
      Number(moduleType?.height_m) || 0,
    ],
  }
}

const stringShadowSignature = computed(() => JSON.stringify({
  site: [
    Number(props.site.latitude),
    Number(props.site.longitude),
    String(props.site.timezone || ''),
  ],
  surfaces: (planner.value.surfaces || []).map(surfaceShadowSignal),
}))

function runStringShadowReports() {
  if (!props.open) {
    stringShadowReports.value = {}
    return
  }
  const token = ++stringShadowRunToken
  stringShadowBusy.value = true
  stringShadowError.value = ''
  try {
    const reports = {}
    for (const surface of planner.value.surfaces || []) {
      const moduleType = moduleTypeById(planner.value, surface.module_type_id)
        || plannerModuleType.value
      if (!moduleType) {
        reports[surface.id] = null
        continue
      }
      try {
        reports[surface.id] = computeSurfaceShadowReport({
          surface,
          moduleType,
          grid: surfaceModuleGrid(planner.value, surface),
          site: props.site,
        })
      } catch {
        reports[surface.id] = null
      }
    }
    if (token !== stringShadowRunToken) return
    stringShadowReports.value = reports
  } catch (error) {
    if (token !== stringShadowRunToken) return
    stringShadowReports.value = {}
    stringShadowError.value = error?.message || 'Teilschatten konnte nicht berechnet werden.'
  } finally {
    if (token === stringShadowRunToken) stringShadowBusy.value = false
  }
}

function scheduleStringShadowReports(delay = 350) {
  if (stringShadowTimer) clearTimeout(stringShadowTimer)
  stringShadowTimer = setTimeout(() => {
    stringShadowTimer = null
    runStringShadowReports()
  }, delay)
}

watch([stringShadowSignature, step, () => props.open], () => {
  if (!props.open) return
  if (step.value !== 5 && step.value !== 7) return
  scheduleStringShadowReports(250)
}, { immediate: true })

function surfaceHasRelevantShade(surfaceId) {
  const report = stringShadowReports.value?.[surfaceId]
  return Boolean((report?.modules || []).some((module) => (
    module.level === 'yellow'
    || module.level === 'red'
    || (Number(module.annualPct) || 0) >= 1
    || (Number(module.annualShadePct) || 0) >= 2
  )))
}

const electricityPriceEurKwh = computed(() => {
  const ct = Number(props.site.energy?.tariff?.retail_ct_kwh)
  return Number.isFinite(ct) && ct > 0 ? ct / 100 : 0.3
})

const stringShadowAssessment = computed(() => {
  const reports = stringShadowReports.value || {}
  if (!resolvedStrings.value.length) {
    return {
      strings: [], hints: [], counts: { none: 0, info: 0, warn: 0 }, mpptGroups: [], hasHints: false,
    }
  }
  const estimateBySurfaceId = {}
  for (const row of estimate.value?.surfaces || []) {
    if (row?.surface_id) estimateBySurfaceId[row.surface_id] = row.annual_kwh
  }
  const usedMpptIds = new Set(
    resolvedStrings.value.map((item) => item.mpptId).filter(Boolean),
  )
  const freeMppts = effectiveMppts.value.filter(
    (entry) => !usedMpptIds.has(entry.mppt.id),
  )
  return assessStringShadows({
    reports,
    strings: resolvedStrings.value.map((item) => ({
      key: item.key,
      surfaceId: item.surfaceId,
      modules: item.modules,
      moduleType: item.moduleType,
      mpptId: item.mpptId,
      moduleKeys: item.moduleKeys,
    })),
    surfaces: planner.value.surfaces,
    estimateBySurfaceId,
    effectiveMppts: effectiveMppts.value,
    freeMppts,
    designMinTempC: Number(props.site.design_min_temp_c ?? -20),
    designMaxCellTempC: Number(props.site.design_max_cell_temp_c ?? 70),
    electricityPriceEurKwh: electricityPriceEurKwh.value,
  })
})

const stringShadowNotes = computed(() => stringShadowAssessment.value.hints || [])
const stringShadowSummaryText = computed(
  () => stringShadowSummary(stringShadowAssessment.value),
)
const stringShadowEstimateMissing = computed(
  () => !(estimate.value?.surfaces || []).length,
)

function aggregateNoteOptimizer(notes) {
  const list = (notes || []).filter((note) => note?.optimizer)
  if (!list.length) return null
  const sum = (field) => list.reduce(
    (total, note) => total + (Number(note.optimizer?.[field]) || 0),
    0,
  )
  const round1 = (value) => Math.round(Number(value) * 10) / 10
  const count = Math.round(sum('count'))
  const costMinEur = Math.round(sum('costMinEur'))
  const costMaxEur = Math.round(sum('costMaxEur'))
  const recoveredKwh = round1(sum('recoveredKwh'))
  const recoveredEur = round1(recoveredKwh * electricityPriceEurKwh.value)
  const costMid = (costMinEur + costMaxEur) / 2
  return {
    count,
    costMinEur,
    costMaxEur,
    recoveredKwh,
    recoveredEur,
    paybackYears: recoveredEur > 0 ? round1(costMid / recoveredEur) : null,
    source: 'notes',
  }
}

/**
 * Für jeden Teilschatten-Hinweis die beste alternative Stringaufteilung.
 * Reine Rechnung; gespeichert wird erst nach „Übernehmen“. Die
 * Optimierer-Zahlen kommen ausschließlich aus den bestehenden Notizen.
 */
const stringSplitAdviceBySurface = computed(() => {
  const map = new Map()
  const reports = stringShadowReports.value || {}
  const estimates = {}
  for (const row of estimate.value?.surfaces || []) {
    if (row?.surface_id) estimates[row.surface_id] = row.annual_kwh
  }
  for (const surface of planner.value.surfaces || []) {
    const report = reports[surface.id]
    if (!report?.modules?.length) continue
    if (!surfaceHasRelevantShade(surface.id)) continue
    const surfaceStrings = resolvedStrings.value.filter(
      (item) => item.surfaceId === surface.id,
    )
    if (surfaceStrings.length < 2) continue
    const moduleType = surfaceStrings[0]?.moduleType
      || moduleTypeById(planner.value, surface.module_type_id)
      || plannerModuleType.value
    if (!moduleType) continue
    const surfaceNotes = stringShadowAssessment.value.strings.filter(
      (note) => String(note.surfaceId) === String(surface.id),
    )
    const optimizer = aggregateNoteOptimizer(surfaceNotes)
    // Nur die MPPTs, an denen die Strings dieser Fläche heute hängen: Umlegen
    // heißt Module anders auf diese Strings verteilen, nicht Strings auf
    // fremde Wechselrichter umhängen. Ungleiche Längen gibt es damit nur,
    // wenn die Strings schon auf getrennten MPPTs liegen.
    const usedMpptIds = new Set(surfaceStrings.map((item) => item.mpptId).filter(Boolean))
    const surfaceMppts = usedMpptIds.size && surfaceStrings.every((item) => item.mpptId)
      ? effectiveMppts.value.filter((entry) => usedMpptIds.has(entry.mppt?.id))
      : effectiveMppts.value
    try {
      const advice = splitStringVariants({
        modules: report.modules,
        strings: surfaceStrings.map((item) => ({
          key: item.key,
          modules: item.modules,
          moduleKeys: item.moduleKeys,
          mpptId: item.mpptId,
          inputIndex: item.inputIndex,
        })),
        moduleType,
        mppts: surfaceMppts,
        surface,
        estimateYieldKwh: estimates[surface.id],
        designMinTempC: Number(props.site.design_min_temp_c ?? -20),
        designMaxCellTempC: Number(props.site.design_max_cell_temp_c ?? 70),
        coldSunnyCellTempC: Number(props.site.cold_sunny_cell_temp_c ?? 0),
        maxDcVoltageV: Number(planner.value.design_max_voltage_v) || null,
        electricityPriceEurKwh: electricityPriceEurKwh.value,
        optimizer,
      })
      // Auch ohne Empfehlung speichern: dann zeigt der Hinweis den konkreten Grund.
      map.set(String(surface.id), advice)
    } catch {
      // Eine fehlende Aufteilung darf die übrige Planung nicht blockieren.
    }
  }
  return map
})

// Warum keine Umleg-Empfehlung? Erst die Gründe der Bündel-Varianten (b/c),
// danach ungleiche Längen (d).
function splitNoReason(advice) {
  if (!advice?.variants?.length) return ''
  for (const key of ['c', 'b', 'd']) {
    const variant = advice.variants.find((item) => item.key === key)
    if (variant && !variant.valid && variant.reasons?.length) return variant.reasons[0]
  }
  return ''
}

// Der Urteilstext wiederholt das fett gedruckte Label am Anfang – nur den Rest zeigen.
function verdictRest(comparison) {
  const label = String(comparison?.verdictLabel || '')
  const text = String(comparison?.verdictText || '')
  return label && text.startsWith(label) ? text.slice(label.length).replace(/^[\s:.–-]+/, '') : text
}

function surfaceStringCount(surfaceId) {
  return resolvedStrings.value.filter((item) => String(item.surfaceId) === String(surfaceId)).length
}

function splitAdviceForNote(note) {
  return stringSplitAdviceBySurface.value.get(String(note?.surfaceId || '')) || null
}

const stringShadowNotesWithSplit = computed(() => stringShadowNotes.value.map((note) => ({
  ...note,
  splitAdvice: splitAdviceForNote(note),
})))

const stringShadowByMppt = computed(() => {
  const map = new Map()
  for (const note of stringShadowNotes.value) {
    if (!note.mpptId) continue
    if (!map.has(note.mpptId)) map.set(note.mpptId, [])
    map.get(note.mpptId).push(note)
  }
  return map
})

function mpptShadowNotes(mpptId) {
  return stringShadowByMppt.value.get(mpptId) || []
}

function shadowNoteClass(level) {
  if (level === 'warn') {
    return 'border-amber-200 bg-amber-50/70 dark:border-amber-900/60 dark:bg-amber-950/25'
  }
  return 'border-sky-200 bg-sky-50/60 dark:border-sky-900/60 dark:bg-sky-950/25'
}

function previewLeaveOut(note) {
  if (!note?.leaveOut?.available) return
  const surface = planner.value.surfaces.find((item) => item.id === note.surfaceId)
  if (!surface) return
  leaveOutPreview.value = {
    note,
    surfaceId: surface.id,
    surfaceName: surface.name,
    beforeModules: note.surfaceModules,
    afterModules: note.surfaceModules - note.shadedModules,
    beforeStrings: resolvedStrings.value.filter((item) => item.surfaceId === surface.id).length,
    leaveOut: note.leaveOut,
  }
}

function confirmLeaveOut() {
  const preview = leaveOutPreview.value
  if (!preview) return
  const surface = planner.value.surfaces.find((item) => item.id === preview.surfaceId)
  if (!surface) return
  const removedCells = new Set()
  const removedFreeIds = new Set()
  for (const module of preview.note.shadedModuleEntries || []) {
    if (module.kind === 'free' && module.id) removedFreeIds.add(String(module.id))
    else if (module.kind === 'cell') removedCells.add(`${module.row}:${module.col}`)
  }
  if (!removedCells.size && !removedFreeIds.size) return
  pushUndo(surface)
  if (removedCells.size) {
    const current = normalizeExcludedCells(
      surface.excluded_cells, surface.rows, surface.cols,
    )
    const next = [...current]
    for (const key of removedCells) {
      const [row, col] = key.split(':').map(Number)
      if (!next.some(([existingRow, existingCol]) => (
        existingRow === row && existingCol === col
      ))) next.push([row, col])
    }
    surface.excluded_cells = normalizeExcludedCells(next, surface.rows, surface.cols)
  }
  if (removedFreeIds.size) {
    surface.free_modules = (surface.free_modules || []).filter(
      (module) => !removedFreeIds.has(String(module.id)),
    )
  }
  // Die alte Modul→String-Zuordnung passt nach dem Weglassen nicht mehr.
  surface.string_modules = []
  const prefix = `${surface.id}:`
  const nextAssignments = {}
  for (const [key, value] of Object.entries(stringAssignments.value)) {
    if (!key.startsWith(prefix)) nextAssignments[key] = value
  }
  stringAssignments.value = nextAssignments
  stringPlanPreview.value = null
  leaveOutPreview.value = null
  scheduleStringShadowReports(0)
  scheduleShadowReport(0)
  toast.success(
    `${removedCells.size + removedFreeIds.size} Modul(e) weggelassen. `
    + 'Ampel und Spannungsprüfung werden neu berechnet.',
  )
}

const STRING_SPLIT_COLORS = [
  '#2563eb', '#f59e0b', '#16a34a', '#dc2626',
  '#7c3aed', '#0891b2', '#db2777', '#65a30d',
]

function previewStringSplit(note) {
  const advice = note?.splitAdvice || splitAdviceForNote(note)
  if (!advice?.best) return
  selectedSurfaceId.value = String(advice.surfaceId)
  stringSplitShowAfter.value = true
  stringSplitPreview.value = {
    surfaceId: advice.surfaceId,
    surfaceName: advice.surfaceName,
    advice,
    noteKey: note.key,
  }
}

function cancelStringSplit() {
  stringSplitPreview.value = null
  stringSplitShowAfter.value = true
}

function splitPreviewColor(index) {
  return STRING_SPLIT_COLORS[index % STRING_SPLIT_COLORS.length]
}

const stringSplitPreviewView = computed(() => {
  const preview = stringSplitPreview.value
  if (!preview) return null
  const variant = stringSplitShowAfter.value ? preview.advice.best : preview.advice.reference
  if (!variant) return null
  const map = new Map()
  const strings = (variant.strings || []).map((item, index) => ({
    ...item,
    index,
    color: splitPreviewColor(index),
    legend: `String ${index + 1} · ${item.count} Module`
      + (item.shadedCount
        ? `, davon ${item.shadedCount} verschattet`
        : ', ohne Schatten'),
  }))
  for (const item of strings) {
    for (const key of item.moduleKeys || []) map.set(String(key), item)
  }
  return {
    variant,
    strings,
    map,
    after: stringSplitShowAfter.value,
  }
})

const stringSplitPreviewCells = computed(() => {
  const view = stringSplitPreviewView.value
  if (!view) return []
  return (surfacePreview.value?.modules || []).map((module) => ({
    ...module,
    split: view.map.get(`cell:${module.row}:${module.col}`) || null,
  }))
})

const stringSplitPreviewFreeModules = computed(() => {
  const view = stringSplitPreviewView.value
  if (!view) return []
  return (surfacePreview.value?.freeModules || [])
    .filter((module) => module.valid)
    .map((module) => ({
      ...module,
      split: view.map.get(`free:${module.id}`) || null,
    }))
})

async function confirmStringSplit() {
  const preview = stringSplitPreview.value
  const variant = preview?.advice?.best
  if (!preview || !variant?.valid) return
  const surface = planner.value.surfaces.find(
    (item) => String(item.id) === String(preview.surfaceId),
  )
  if (!surface) return
  surface.string_modules = stringModulesFromVariant(variant)
  surface.string_count = Math.max(1, Math.min(20, surface.string_modules.length))
  const mpptIds = new Set(surface.string_modules.map((item) => item.mppt_id).filter(Boolean))
  surface.mppt_id = mpptIds.size === 1 ? [...mpptIds][0] : null
  const prefix = `${surface.id}:`
  const nextAssignments = {}
  for (const [key, value] of Object.entries(stringAssignments.value)) {
    if (!key.startsWith(prefix)) nextAssignments[key] = value
  }
  Object.assign(nextAssignments, stringAssignmentsFromVariant(surface.id, variant))
  stringAssignments.value = nextAssignments
  stringSplitPreview.value = null
  stringSplitShowAfter.value = true
  scheduleStringShadowReports(0)
  scheduleShadowReport(0)
  try {
    // Erst die Modul→String-Zuordnung im Planer speichern, dann dieselben
    // Längen in die vorhandenen MPPT-Anschlüsse schreiben.
    await persist({ quiet: true })
    const inputs = buildInputsByMppt()
    if (!Object.keys(inputs).length) {
      toast.success(
        `Stringaufteilung gespeichert: ${variant.summary}. Die Anschlüsse waren noch frei.`,
      )
      return
    }
    if (mockMode.value) {
      const result = applyPlannerLocally(state.site || props.site, planner.value, null, inputs)
      await saveSite(result.site, { quiet: true })
    } else {
      const result = await api.post(
        'site/planner/apply',
        { confirm: true, inputs },
        { timeout: 15000 },
      )
      if (result.site) {
        state.site = normalizeSite({ ...result.site, updated_at: new Date().toISOString() })
        planner.value = plannerFromSite(state.site)
      }
    }
    toast.success(
      `Stringaufteilung übernommen: ${variant.summary}. `
      + 'Ampel und Spannungsprüfung sind neu berechnet.',
    )
  } catch (error) {
    toast.error(
      error?.message
      || 'Die Stringaufteilung wurde im Planer gespeichert, die MPPT-Anschlüsse aber nicht.',
    )
  }
  scheduleStringShadowReports(0)
  scheduleShadowReport(0)
}

function shadowInfoFor(key) {
  return shadowByKey.value[key] || null
}

function shadowStroke(entry) {
  if (entry?.level === 'red') return '#dc2626'
  if (entry?.level === 'yellow') return '#f59e0b'
  return null
}

function shadowTooltipFor(entry) {
  return shadowTooltip(entry)
}

// Druck-/Montagehilfe: Modulraster je Fläche mit allen Zuständen.
function printShadowEntry(surfaceId, key) {
  return printShadowReports.value[surfaceId]?.byKey?.[key] || null
}

const printSurfaces = computed(() => planner.value.surfaces.map((surface) => {
  if (!surface.polygon_local || surface.polygon_local.length < 3) return null
  const frame = surfaceFrame(surface)
  const faceHeight = Math.max(frame.height, 0.5)
  const grid = surfaceModuleGrid(planner.value, surface)
  // Druck = dieselbe Ansicht wie am Bildschirm: First oben, Traufe unten.
  const sign = faceSvgSign(surface, frame)
  const mirror = faceSvgMirror(surface, frame)
  const toSvg = (u, v) => [mirror * u, sign * v]
  const gap = grid.cellWidth ? Math.min(grid.cellWidth, grid.cellHeight) * 0.04 : 0
  const modules = grid.cells.slice(0, 4000).map((cell) => {
    const width = Math.max(0.02, cell.width - gap)
    const height = Math.max(0.02, cell.height - gap)
    return {
      ...cell,
      x: (mirror < 0 ? -(cell.x + cell.width) : cell.x) + gap / 2,
      y: (sign < 0 ? -(cell.y + cell.height) : cell.y) + gap / 2,
      width,
      height,
      shadow: printShadowEntry(surface.id, `cell:${cell.row}:${cell.col}`),
      state: cell.clipped
        ? 'clipped'
        : cell.excluded
          ? 'excluded'
          : cell.obstacle
            ? 'obstacle'
            : cell.inOtherPart
              ? 'other'
              : 'usable',
    }
  })
  const obstacles = (surface.roof_obstacles || []).map((obstacle) => {
    const x = Number(obstacle.x_m) || 0
    const y = Number(obstacle.y_m) || 0
    const width = Math.max(0.01, Number(obstacle.width_m) || 0.01)
    const height = Math.max(0.01, Number(obstacle.height_m) || 0.01)
    const faceCorners = rectangleCorners(x, y, width, height)
    const [cx, cy] = toSvg(x + width / 2, y + height / 2)
    return {
      obstacle,
      points: faceCorners.map(([u, v]) => toSvg(u, v).join(',')).join(' '),
      cx,
      cy,
      label: `${(Number(obstacle.width_m) * 100).toFixed(0)} × ${(Number(obstacle.height_m) * 100).toFixed(0)} cm`,
    }
  })
  const freeModules = (grid.freeModules || []).map((info, index) => {
    const faceCorners = info.corners.map(([x, y]) => localToFace(frame, [x, y]))
    return {
      ...info,
      number: index + 1,
      faceCorners,
      points: faceCorners.map(([u, v]) => toSvg(u, v).join(',')).join(' '),
      left_cm: Math.round((mirror < 0
        ? frame.width - Math.max(...faceCorners.map((point) => point[0]))
        : (Number(info.x_m) || 0)) * 100),
      bottom_cm: Math.round((Number(info.y_m) || 0) * 100),
      orientationLabel: freeOrientationLabel(info.orientation),
      shadow: printShadowEntry(surface.id, `free:${info.id}`),
    }
  })
  const freeU = freeModules.flatMap((item) => item.faceCorners.map((point) => point[0]))
  const freeV = freeModules.flatMap((item) => item.faceCorners.map((point) => point[1]))
  const minU = Math.min(0, ...freeU)
  const maxU = Math.max(frame.width, grid.gridWidth, ...freeU)
  const minV = Math.min(0, ...freeV)
  const maxV = Math.max(frame.height, grid.gridHeight, ...freeV)
  const width = Math.max(maxU - minU, 0.5)
  const height = Math.max(maxV - minV, 0.5)
  const pad = Math.max(0.4, Math.max(width, height) * 0.06)
  const estimateRow = (estimate.value?.surfaces || []).find((item) => item.surface_id === surface.id)
  return {
    surface,
    grid,
    frame,
    faceHeight,
    points: frame.facePoints.map(([u, v]) => toSvg(u, v).join(',')).join(' '),
    viewBox: `${(mirror < 0 ? -maxU : minU) - pad} ${(sign < 0 ? -maxV : minV) - pad} ${width + pad * 2} ${height + pad * 2}`,
    modules,
    obstacles,
    freeModules,
    margins: {
      left: Math.max(0, mirror < 0 ? frame.width - (grid.originX + grid.gridWidth) : grid.originX),
      right: Math.max(0, mirror < 0 ? grid.originX : frame.width - (grid.originX + grid.gridWidth)),
      top: Math.max(0, frame.height - (grid.originY + grid.gridHeight)),
      bottom: Math.max(0, grid.originY),
    },
    dimensions: { width: frame.width, height: frame.height },
    annual_kwh: estimateRow?.annual_kwh ?? null,
    count: grid.count,
    kwp: grid.kwp,
    shadowCounts: printShadowReports.value[surface.id]?.counts || { red: 0, yellow: 0 },
  }
}).filter(Boolean))

function estimateFor(surfaceId) {
  return (estimate.value?.surfaces || []).find((item) => item.surface_id === surfaceId) || null
}

// ---------------------------------------------------------------------------
// Zuordnung / Übertragen
// ---------------------------------------------------------------------------
const unassigned = computed(() => planner.value.surfaces.filter((surface) => !surface.mppt_id))

async function createPlannerInverter() {
  const name = String(newInverter.value.name || '').trim()
  const ac = Number(newInverter.value.ac_power_kw)
  if (!name) {
    toast.error('Bitte einen Namen für den Wechselrichter angeben.')
    return
  }
  if (!Number.isFinite(ac) || ac <= 0) {
    toast.error('Die AC-Leistung muss größer als 0 sein.')
    return
  }
  createInverterBusy.value = true
  try {
    if (mockMode.value) {
      const next = deepClone(props.site)
      next.inverters.push({
        ...defaultInverter(next.inverters.length + 1, { name, ac_power_kw: ac }),
        mppts: [],
      })
      const saved = await saveSite(next, { quiet: true })
      if (saved) {
        planner.value = plannerFromSite(saved)
        mpptTargetInverter.value = saved.inverters[saved.inverters.length - 1]?.id || ''
      }
    } else {
      const payload = await api.post('site/planner/inverter', {
        name,
        ac_power_kw: ac,
      }, { timeout: 15000 })
      if (payload?.site) {
        state.site = normalizeSite({ ...payload.site, updated_at: new Date().toISOString() })
        planner.value = plannerFromSite(state.site)
        mpptTargetInverter.value = payload.inverter?.id || state.site.inverters[0]?.id || ''
      }
    }
    newInverter.value = { name: '', ac_power_kw: 10 }
    toast.success(`Wechselrichter „${name}“ angelegt. Jetzt einen MPPT aus einer Fläche erzeugen.`)
  } catch (error) {
    toast.error(error.message || 'Wechselrichter konnte nicht angelegt werden.')
  } finally {
    createInverterBusy.value = false
  }
}

async function createPlannerMppt(surface) {
  if (!surface || createMpptBusy.value) return
  const grid = surfaceModuleGrid(planner.value, surface)
  if (!grid.count) {
    toast.error('Diese Fläche hat noch keine Module. Bitte zuerst Modultyp, Reihen und Spalten festlegen.')
    return
  }
  createMpptBusy.value = surface.id
  try {
    await persist({ quiet: true })
    const currentSurface = planner.value.surfaces.find((item) => item.id === surface.id) || surface
    if (mockMode.value) {
      const next = deepClone(props.site)
      const target = next.inverters.find((inverter) => inverter.id === mpptTargetInverter.value)
        || next.inverters[0]
      if (!target) throw new Error('Kein Wechselrichter vorhanden.')
      const targetIndex = next.inverters.indexOf(target) + 1
      const mppt = defaultMppt(props.site, target.mppts.length + 1, {
        name: `WR ${targetIndex} · MPPT ${target.mppts.length + 1}`,
        tilt: Number(currentSurface.tilt),
        azimuth: Number(currentSurface.azimuth),
        power_kwp: grid.kwp,
      })
      target.mppts.push(mppt)
      currentSurface.mppt_id = mppt.id
      next.planner = normalizePlanner({
        ...deepClone(planner.value),
        __mppt_ids: next.inverters.flatMap((inverter) => inverter.mppts.map((item) => item.id)),
      })
      const saved = await saveSite(next, { quiet: true })
      if (saved) planner.value = plannerFromSite(saved)
    } else {
      const payload = await api.post('site/planner/mppt', {
        surface_id: currentSurface.id,
        inverter_id: mpptTargetInverter.value || undefined,
      }, { timeout: 15000 })
      if (payload?.site) {
        state.site = normalizeSite({ ...payload.site, updated_at: new Date().toISOString() })
        planner.value = plannerFromSite(state.site)
        selectedSurfaceId.value = currentSurface.id
      }
    }
    toast.success(`MPPT für „${surface.name}“ angelegt.`)
  } catch (error) {
    toast.error(error.message || 'MPPT konnte nicht angelegt werden.')
  } finally {
    createMpptBusy.value = ''
  }
}

async function loadEstimate() {
  if (estimateBusy.value) return
  estimateBusy.value = true
  estimateError.value = ''
  try {
    if (mockMode.value) {
      estimate.value = {
        year: new Date().getFullYear(),
        factor: 0.55,
        label: 'Demowert (keine echte Berechnung)',
        total_kwh: roundTo(planner.value.surfaces.reduce((sum, surface) => (
          sum + surfaceKwp(surface) * 850
        ), 0), 0),
        surfaces: planner.value.surfaces.map((surface) => ({
          surface_id: surface.id,
          annual_kwh: roundTo(surfaceKwp(surface) * 850, 0),
        })),
      }
    } else {
      estimate.value = await api.get('site/planner/estimate', { timeout: 60000 })
    }
  } catch (error) {
    estimateError.value = error.message || 'Jahresertrag konnte nicht geschätzt werden.'
  } finally {
    estimateBusy.value = false
  }
}

watch(
  () => step.value,
  (value) => {
    if (value === 5 && !estimate.value && !estimateBusy.value) loadEstimate()
    if (value === 7 && (!sizingResult.value || sizingDirty.value)) loadSizing()
  },
)

function computePrintShadowReports() {
  const reports = {}
  for (const surface of planner.value.surfaces) {
    const moduleType = moduleTypeById(planner.value, surface.module_type_id)
    if (!moduleType) {
      reports[surface.id] = null
      continue
    }
    try {
      reports[surface.id] = computeSurfaceShadowReport({
        surface,
        moduleType,
        grid: surfaceModuleGrid(planner.value, surface),
        site: props.site,
      })
    } catch {
      reports[surface.id] = null
    }
  }
  printShadowReports.value = reports
}

async function printPlanner() {
  computePrintShadowReports()
  runStringShadowReports()
  if (!sizingResult.value) await loadSizing()
  const previousStep = step.value
  // The print block lives in the module/string step so it can use the same
  // computed roof layouts.  Switch there only for the print dialog.
  if (step.value !== 5) step.value = 5
  printMode.value = true
  await nextTick()
  try {
    window.print()
  } catch {
    toast.info('Druckdialog konnte nicht geöffnet werden. Nutze Strg+P.')
  } finally {
    if (previousStep !== 5) {
      step.value = previousStep
      printMode.value = false
    }
  }
}

// Standort folgt dem Haus (08.12.26): Liegt das im Planer gewählte Haus
// deutlich neben dem gespeicherten Standort (anderes Haus, Standort nur grob
// gesetzt), rechnen Sonnenstand, Wetter und Horizont sonst am falschen Ort.
const HOUSE_LOCATION_SYNC_M = 150
function houseLocationShift(site, building) {
  const polygon = Array.isArray(building?.polygon) ? building.polygon : []
  const points = polygon
    .map((point) => [Number(point?.[0]), Number(point?.[1])])
    .filter(([lat, lon]) => Number.isFinite(lat) && Number.isFinite(lon))
  if (points.length < 3) return null
  const lat = points.reduce((sum, point) => sum + point[0], 0) / points.length
  const lon = points.reduce((sum, point) => sum + point[1], 0) / points.length
  const siteLat = Number(site?.latitude)
  const siteLon = Number(site?.longitude)
  if (!Number.isFinite(siteLat) || !Number.isFinite(siteLon)) return null
  const dLat = (lat - siteLat) * 111320
  const dLon = (lon - siteLon) * 111320 * Math.cos((siteLat * Math.PI) / 180)
  const distance = Math.hypot(dLat, dLon)
  if (distance <= HOUSE_LOCATION_SYNC_M) return null
  return { latitude: Number(lat.toFixed(6)), longitude: Number(lon.toFixed(6)), distance }
}

async function persist({ quiet = false } = {}) {
  const baseSite = state.site || props.site
  const next = deepClone(baseSite)
  const shift = houseLocationShift(baseSite, planner.value.own_building)
  if (shift) {
    next.latitude = shift.latitude
    next.longitude = shift.longitude
  }
  next.energy = deepClone(normalizeEnergy(energyDraft.value, energyDraft.value.country))
  next.battery = deepClone(normalizeBattery(batteryDraft.value))
  const mpptIds = (baseSite.inverters || []).flatMap((inverter) => (
    (inverter.mppts || []).map((mppt) => mppt.id)
  ))
  // Leere Zahlenfelder und veraltete Referenzen vor dem Speichern bereinigen.
  next.planner = normalizePlanner({
    ...deepClone(planner.value),
    __mppt_ids: mpptIds,
  })
  const saved = await saveSite(next, { quiet })
  if (saved) planner.value = plannerFromSite(saved)
  if (saved && shift) {
    const km = shift.distance >= 1000
      ? `${(shift.distance / 1000).toLocaleString('de-DE', { maximumFractionDigits: 1 })} km`
      : `${Math.round(shift.distance)} m`
    toast.info(
      `Standort auf dein Haus gesetzt (${km} vom bisherigen Standort). `
      + 'Bitte unter „Standort“ die Höhe über Meer prüfen und danach die Prognose aktualisieren.',
    )
  }
  return saved
}

async function prepareApply() {
  if (plannerInverterMode.value === 'template') {
    const ok = await ensurePlannerInverter()
    if (!ok) return false
    await nextTick()
  }
  return true
}

async function previewApply() {
  if (applyBusy.value) return
  applyBusy.value = true
  try {
    if (!(await prepareApply())) return
    await persist({ quiet: true })
    const inputs = buildInputsByMppt()
    const baseSite = state.site || props.site
    const result = mockMode.value
      ? plannerApplyPreview(planner.value, baseSite, null, inputs)
      : await api.post('site/planner/apply', { confirm: false, inputs }, { timeout: 15000 })
    applyPreview.value = result
  } catch (error) {
    toast.error(error.message || 'Vorschau konnte nicht berechnet werden.')
  } finally {
    applyBusy.value = false
  }
}

async function confirmApply() {
  if (applyBusy.value) return
  applyBusy.value = true
  try {
    if (!(await prepareApply())) return
    await persist({ quiet: true })
    const inputs = buildInputsByMppt()
    const baseSite = state.site || props.site
    if (mockMode.value) {
      const result = applyPlannerLocally(baseSite, planner.value, null, inputs)
      const saved = await saveSite(result.site, { quiet: true })
      if (saved) planner.value = plannerFromSite(saved)
    } else {
      const result = await api.post('site/planner/apply', { confirm: true, inputs }, { timeout: 15000 })
      if (result.site) {
        state.site = normalizeSite({ ...result.site, updated_at: new Date().toISOString() })
        planner.value = plannerFromSite(state.site)
      }
    }
    applyPreview.value = null
    stringAssignments.value = {}
    toast.success('Verschaltung übernommen. Du kannst sie im Systemdialog weiter anpassen.')
  } catch (error) {
    toast.error(error.message || 'Übernehmen ist fehlgeschlagen.')
  } finally {
    applyBusy.value = false
  }
}

// ---------------------------------------------------------------------------
// Hindernisse
// ---------------------------------------------------------------------------
async function calculateObstacles() {
  if (!planner.value.own_building.polygon) {
    toast.error('Bitte wähle zuerst dein Haus aus.')
    return
  }
  if (!planner.value.neighbors.length) {
    toast.info('Tippe zuerst Nachbargebäude oder Bäume auf der Karte an.')
    return
  }
  obstaclesBusy.value = true
  proposals.value = null
  proposalsBusyText.value = 'Hindernisse werden berechnet…'
  try {
    await persist({ quiet: true })
    const result = mockMode.value
      ? proposeObstaclesLocally(planner.value, props.site)
      : await api.post('site/planner/obstacles', {
        features: osmLoaded.value ? {
          buildings: osm.value.buildings,
          trees: osm.value.trees,
          woods: osm.value.woods,
        } : null,
      }, { timeout: 15000 })
    proposals.value = result
    if (!result.obstacles?.length) {
      toast.info('Für die gewählten Nachbarn ergibt sich kein Hindernis.')
    }
  } catch (error) {
    toast.error(error.message || 'Hindernisse konnten nicht berechnet werden.')
  } finally {
    obstaclesBusy.value = false
    proposalsBusyText.value = ''
  }
}

async function applyProposals() {
  if (!proposals.value?.obstacles?.length) return
  obstaclesBusy.value = true
  try {
    const next = mergeObstacleProposals(props.site, proposals.value.obstacles)
    next.planner = deepClone(planner.value)
    const count = proposals.value.obstacles.length
    const saved = await saveSite(next, { quiet: true })
    if (saved) planner.value = plannerFromSite(saved)
    proposals.value = null
    osmApplied.value = count
    toast.success(`${count} OSM-Hindernisse übernommen. Manuelle Hindernisse bleiben erhalten.`)
  } catch (error) {
    toast.error(error.message || 'Hindernisse konnten nicht übernommen werden.')
  } finally {
    obstaclesBusy.value = false
  }
}

// ---------------------------------------------------------------------------
// Sonnenbahn-Vorschau
// ---------------------------------------------------------------------------
function buildSunPath(month, day) {
  const latitude = Number(props.site?.latitude ?? 48.3)
  const longitude = Number(props.site?.longitude ?? 14.3)
  const timezone = props.site?.timezone || 'Europe/Vienna'
  const year = new Date().getFullYear()
  const points = []
  for (let minutes = 0; minutes <= 1440; minutes += 5) {
    const date = new Date(year, month - 1, day, Math.floor(minutes / 60), minutes % 60, 0, 0)
    const position = sunPosition(date, latitude, longitude, timezone)
    if (position.elevation > 0) {
      points.push({ minutes, azimuth: position.azimuth, elevation: position.elevation })
    }
  }
  return points
}

const sunPaths = computed(() => ({
  summer: buildSunPath(6, 21),
  winter: buildSunPath(12, 21),
}))

const CHART = { width: 560, height: 270, left: 42, right: 16, top: 26, bottom: 38 }
const CHART_PLOT = {
  width: CHART.width - CHART.left - CHART.right,
  height: CHART.height - CHART.top - CHART.bottom,
}
const AZ_TICKS = [0, 90, 180, 270, 360]
const ELEVATION_TICKS = [0, 30, 60, 90]

function chartX(azimuth) {
  return CHART.left + (Math.max(0, Math.min(360, Number(azimuth) || 0)) / 360) * CHART_PLOT.width
}

function chartY(elevation) {
  return CHART.top + (1 - Math.max(0, Math.min(90, Number(elevation) || 0)) / 90) * CHART_PLOT.height
}

function polyline(path) {
  return path.map((point) => `${chartX(point.azimuth)},${chartY(point.elevation)}`).join(' ')
}

const summerPolyline = computed(() => polyline(sunPaths.value.summer))
const winterPolyline = computed(() => polyline(sunPaths.value.winter))

const proposalRects = computed(() => {
  if (!proposals.value?.obstacles) return []
  return proposals.value.obstacles.flatMap((obstacle) => sectorSegments(obstacle.az_from, obstacle.az_to)
    .map(([from, to]) => ({
      x: chartX(from),
      width: Math.max(0.3, chartX(to) - chartX(from)),
      y: chartY(obstacle.height),
      height: chartY(0) - chartY(obstacle.height),
      target: obstacle.target,
    })))
})

function intervalText(intervals) {
  if (!intervals.length) return 'gar nicht'
  return intervals
    .map((interval) => `von ${formatClock(interval.start)} bis ${formatClock(interval.end)} Uhr`)
    .join(' und ')
}

const proposalTexts = computed(() => {
  if (!proposals.value?.obstacles) return []
  return proposals.value.obstacles.map((obstacle) => {
    const winter = shadeTimes(sunPaths.value.winter, obstacle)
    const summer = shadeTimes(sunPaths.value.summer, obstacle)
    return {
      ...obstacle,
      winterText: intervalText(winter),
      summerText: intervalText(summer),
      targetLabel: obstacle.target === 'global' ? 'alle Flächen' : obstacle.target_name,
    }
  })
})

// ---------------------------------------------------------------------------
// Draufsicht / Seitenansicht
// ---------------------------------------------------------------------------
const PLAN_W = 540
const PLAN_H = 380

// ---- Luftbild unter der Draufsicht (06.12.26) ----
function readStoredFlag(key, fallback) {
  try {
    const value = window.localStorage.getItem(key)
    return value === null ? fallback : value === '1'
  } catch {
    return fallback
  }
}
const showAerial = ref(readStoredFlag('solarsicht.planAerial', true))
const aerialModuleOpacity = ref(0.55)
watch(showAerial, (value) => {
  try { window.localStorage.setItem('solarsicht.planAerial', value ? '1' : '0') } catch { /* optional */ }
})
const aerialTiles = computed(() => {
  const plan = housePlan.value
  const polygon = planner.value.own_building?.polygon
  if (!plan || !polygon || polygon.length < 3) return { images: [], attribution: '' }
  return aerialTilesForPlan(plan, polygonCentroid(polygon), { direct: forceMock() })
})
const aerialActive = computed(() => showAerial.value && aerialTiles.value.images.length > 0)
// Kleines Luftbild neben der Modulansicht (ohne Module darüber).
const THUMB_W = 260
const THUMB_H = 220
const thumbOutline = ref(true)
const thumbPlan = computed(() => {
  const polygon = planner.value.own_building?.polygon
  if (!polygon || polygon.length < 3) return null
  const center = polygonCentroid(polygon)
  const local = polygon.map((point) => latLonToXY(point[0], point[1], center.lat, center.lon))
  const layout = planViewLayout(local.map((point) => [point.x, point.y]), THUMB_W, THUMB_H, 14)
  if (!layout) return null
  return {
    width: THUMB_W,
    height: THUMB_H,
    scale: layout.scale,
    sx: layout.sx,
    sy: layout.sy,
    points: local.map((point) => layout.project([point.x, point.y])),
  }
})
const thumbAerial = computed(() => {
  const plan = thumbPlan.value
  const polygon = planner.value.own_building?.polygon
  if (!plan || !polygon || polygon.length < 3) return { images: [], attribution: '' }
  return aerialTilesForPlan(plan, polygonCentroid(polygon), { direct: forceMock() })
})

// Hindernis per Klick aufs Luftbild setzen (Schritt „Dach“).
const obstaclePresetKey = ref('skylight-78')
const obstaclePlanSvgRef = ref(null)
function svgPointFromEvent(svg, event) {
  if (!svg) return null
  const point = svg.createSVGPoint()
  point.x = event.clientX
  point.y = event.clientY
  const matrix = svg.getScreenCTM()
  if (!matrix) return null
  const local = point.matrixTransform(matrix.inverse())
  return [local.x, local.y]
}
function placeObstacleFromPlan(event) {
  const plan = housePlan.value
  const svgPoint = svgPointFromEvent(obstaclePlanSvgRef.value, event)
  if (!plan || !svgPoint) return
  const preset = OBSTACLE_PRESETS.find((item) => item.key === obstaclePresetKey.value) || OBSTACLE_PRESETS[0]
  for (const surface of planner.value.surfaces) {
    if (surface.kind !== 'roof' || !(surface.polygon_local?.length >= 3)) continue
    const planPoly = roofPlans.value[surface.id] || surface.polygon_local
    const pxPoly = planPoly.map((point) => [plan.sx(point[0]), plan.sy(point[1])])
    if (!pointInPolygon(svgPoint, pxPoly)) continue
    const projector = planFaceProjector(plan, surface, roofPlans.value[surface.id])
    const inverse = projector ? invertProjector(projector.project) : null
    if (!inverse) continue
    const [u, v] = inverse(svgPoint[0], svgPoint[1])
    const width = Math.max(0.05, Number(preset.width_m) || 0.5)
    const height = Math.max(0.05, Number(preset.height_m) || 0.5)
    pushUndo(surface)
    surface.roof_obstacles = [
      ...(surface.roof_obstacles || []),
      {
        id: uid('obstacle'),
        kind: preset.kind,
        label: preset.kind === 'other' ? 'Hindernis' : preset.label.split(' ')[0],
        x_m: roundTo(u - width / 2, 2),
        y_m: roundTo(v - height / 2, 2),
        width_m: width,
        height_m: height,
        margin_m: 0.2,
        height_above_roof_m: roundTo(Math.max(0, Math.min(10, Number(preset.height_above_roof_m) || 0)), 2),
      },
    ]
    selectedSurfaceId.value = surface.id
    toast.success(`${preset.label.split(' ')[0]} auf „${surface.name}“ gesetzt – Feinheiten in Schritt 5.`)
    return
  }
  toast.info('Bitte auf eine Dachfläche klicken.')
}
function removeObstacleById(surfaceId, obstacleId) {
  const surface = planner.value.surfaces.find((item) => item.id === surfaceId)
  if (!surface) return
  pushUndo(surface)
  surface.roof_obstacles = (surface.roof_obstacles || []).filter((item) => item.id !== obstacleId)
}
const allRoofObstacles = computed(() => planner.value.surfaces.flatMap((surface) => (
  (surface.roof_obstacles || []).map((obstacle) => ({ surface, obstacle }))
)))

const housePlan = computed(() => {
  const polygon = planner.value.own_building.polygon
  if (!polygon || polygon.length < 3) return null
  const center = polygonCentroid(polygon)
  const local = polygon.map((point) => latLonToXY(point[0], point[1], center.lat, center.lon))
  const layout = planViewLayout(
    local.map((point) => [point.x, point.y]),
    PLAN_W,
    PLAN_H,
    36,
  )
  if (!layout) return null
  return {
    width: PLAN_W,
    height: PLAN_H,
    scale: layout.scale,
    local,
    points: local.map((point) => layout.project([point.x, point.y])),
    sx: layout.sx,
    sy: layout.sy,
  }
})

const roofPlanDetails = computed(() => {
  if (roofPartsActive.value) {
    return roofPlanGeometryForParts(planner.value.roof_parts)
  }
  const polygon = planner.value.own_building.polygon
  if (!polygon || polygon.length < 3) {
    return { polygons: {}, ridges: [], lines: [], notes: [], joins: [] }
  }
  return roofPlanGeometry(polygon, planner.value.roof)
})

const roofPlans = computed(() => roofPlanDetails.value.polygons)

const activeJoinNotes = computed(() => {
  const notes = roofPlanDetails.value.notes || []
  if (!notes.length) return ''
  return [...new Set(notes)].join(' ')
})

const planGroups = computed(() => {
  const plan = housePlan.value
  if (!plan) return []
  if (roofPartsActive.value) {
    return planner.value.roof_parts.map((part, index) => {
      const prefix = `roof_part${index + 1}_`
      return {
        roof: part,
        local: (part.polygon_local || []).map((point) => [Number(point[0]), Number(point[1])]),
        prefix,
        surfaces: planner.value.surfaces.filter((surface) => String(surface.id).startsWith(prefix)),
      }
    })
  }
  return [{
    roof: planner.value.roof,
    local: plan.local.map((point) => [point.x, point.y]),
    prefix: 'roof_',
    surfaces: planner.value.surfaces.filter(
      (surface) => String(surface.id).startsWith('roof_')
        && !/^roof_part\d+_/.test(String(surface.id)),
    ),
  }]
})

// Maps face coordinates (u along the eave, v up the slope) of one roof face to
// the top view of the house.  The plan polygon supplies the projected eave
// line.  Seen from above, the slope distance shrinks by cos(tilt); u stays
// unchanged.  This works for trapezoids, hip triangles and faces cut by a
// valley, because the eave line is taken from the projected footprint instead
// of being guessed from the part's ridge direction.
function planFaceProjector(plan, surface, planPoly) {
  if (!plan) return null
  const projection = surfacePlanProjection(surface, planPoly)
  if (!projection) return null
  return {
    ...projection,
    project: (u, v) => {
      const [x, y] = projection.project(u, v)
      return [plan.sx(x), plan.sy(y)]
    },
  }
}

// Modules of every roof face drawn into the top view of the house.
const planModules = computed(() => {
  const plan = housePlan.value
  if (!plan) return []
  const out = []
  for (const group of planGroups.value) {
    const roof = group.roof || {}
    if (roof.type === 'flat') continue
    for (const surface of group.surfaces) {
      if (surface.kind !== 'roof' || !surface.polygon_local) continue
      const project = planFaceProjector(plan, surface, roofPlans.value[surface.id])
      if (!project) continue
      const grid = surfaceModuleGrid(planner.value, surface)
      if ((!grid.count && !(grid.freeModules || []).length) || grid.cells.length > 600) continue
      const gap = Math.min(grid.cellWidth, grid.cellHeight) * 0.06
      for (const cell of grid.cells) {
        if (!cell.usable) continue
        const corners = projectedRectangle(
          project,
          cell.x + gap / 2,
          cell.y + gap / 2,
          Math.max(0.02, cell.width - gap),
          Math.max(0.02, cell.height - gap),
        ).map(([x, y]) => `${x},${y}`)
        out.push({
          key: `${surface.id}-${cell.row}-${cell.col}`,
          surfaceId: surface.id,
          row: cell.row,
          col: cell.col,
          points: corners.join(' '),
        })
      }
      for (const free of grid.freeModules || []) {
        const points = projectedRectangle(
          project,
          free.x_m,
          free.y_m,
          free.width_m,
          free.height_m,
        ).map(([x, y]) => `${x},${y}`)
        out.push({
          key: `${surface.id}-free-${free.id}`,
          surfaceId: surface.id,
          freeId: free.id,
          valid: free.valid,
          points: points.join(' '),
        })
      }
    }
  }
  return out
})

const planSurfaceAreas = computed(() => {
  const plan = housePlan.value
  if (!plan) return []
  const colors = ['#0ea5e9', '#22c55e', '#f59e0b', '#8b5cf6', '#ef4444']
  return planner.value.surfaces
    .filter((surface) => surface.kind === 'roof' && surface.polygon_local?.length >= 3)
    .map((surface, index) => {
      // Draw the projected footprint of the face (rotated with the house),
      // not the slope-sized rectangle used for module fitting.
      const planPoly = roofPlans.value[surface.id] || surface.polygon_local
      const points = planPoly.map((point) => [plan.sx(point[0]), plan.sy(point[1])])
      const center = polygonDimensions(planPoly)
      const cx = plan.sx(center.cx)
      const cy = plan.sy(center.cy)
      const azimuth = Number(surface.azimuth) || 0
      const length = 20
      const partIndex = surfacePartIndex(planner.value, surface)
      const highlight = roofPartsActive.value
        && partIndex >= 0
        && partIndex === selectedPartIndex.value
      return {
        id: surface.id,
        points: points.map((point) => point.join(',')).join(' '),
        color: partIndex >= 0 ? roofPartColor(partIndex) : colors[index % colors.length],
        fillOpacity: highlight ? 0.5 : 0.34,
        strokeWidth: highlight ? 3 : 1.5,
        highlight,
        cx,
        cy,
        arrow: {
          x1: cx,
          y1: cy,
          x2: cx + Math.sin(azimuth * Math.PI / 180) * length,
          y2: cy - Math.cos(azimuth * Math.PI / 180) * length,
        },
        label: `${compassName(azimuth)} ${Math.round(azimuth)}° · ${Math.round(Number(surface.tilt) || 0)}°`,
        name: surface.name,
      }
    })
})

function activeLocalPoints() {
  if (selectedPart.value) {
    return (selectedPart.value.polygon_local || []).map(
      (point) => [Number(point[0]), Number(point[1])],
    )
  }
  const plan = housePlan.value
  return plan ? plan.local.map((point) => [point.x, point.y]) : []
}

function localLongestEdgeBearing(points) {
  let best = 90
  let bestLength = 0
  for (let index = 0; index < points.length; index += 1) {
    const a = points[index]
    const b = points[(index + 1) % points.length]
    const length = Math.hypot(b[0] - a[0], b[1] - a[1])
    if (length > bestLength) {
      bestLength = length
      best = (Math.atan2(b[0] - a[0], b[1] - a[1]) * 180 / Math.PI + 360) % 360
    }
  }
  return best
}

const planObstacles = computed(() => {
  const plan = housePlan.value
  if (!plan) return []
  const out = []
  for (const group of planGroups.value) {
    for (const surface of group.surfaces) {
      if (!(surface.polygon_local?.length >= 3)) continue
      const project = planFaceProjector(plan, surface, roofPlans.value[surface.id])
      if (!project) continue
      for (const obstacle of surface.roof_obstacles || []) {
        const x = Number(obstacle.x_m) || 0
        const y = Number(obstacle.y_m) || 0
        const width = Math.max(0.01, Number(obstacle.width_m) || 0.01)
        const height = Math.max(0.01, Number(obstacle.height_m) || 0.01)
        const points = projectedRectangle(project, x, y, width, height)
          .map(([px, py]) => `${px},${py}`)
          .join(' ')
        const [cx, cy] = project.project(x + width / 2, y + height / 2)
        out.push({
          id: `${surface.id}-${obstacle.id}`,
          points,
          cx,
          cy,
          label: `${(width * 100).toFixed(0)} × ${(height * 100).toFixed(0)} cm`,
          title: `${obstacle.label || 'Hindernis'} · ${(width * 100).toFixed(0)} × ${(height * 100).toFixed(0)} cm`,
        })
      }
    }
  }
  return out
})

// Half the house depth across the ridge – limit for the ridge shift slider.
const ridgeOffsetMax = computed(() => {
  const points = activeLocalPoints()
  if (!points.length) return 5
  const roof = activeRoof.value
  const ridge = wrapAzimuth(roof.ridge_azimuth)
  const vx = Math.cos(ridge * Math.PI / 180)
  const vy = -Math.sin(ridge * Math.PI / 180)
  const vs = points.map(([x, y]) => x * vx + y * vy)
  return Math.max(0.5, Math.round(((Math.max(...vs) - Math.min(...vs)) / 2 - 0.3) * 10) / 10)
})

// Warn when the ridge is not parallel/perpendicular to the house outline:
// then the roof faces are not rectangles and modules may stick out.
const ridgeMisaligned = computed(() => {
  const roof = activeRoof.value
  const points = activeLocalPoints()
  if (!points.length || roof.type === 'flat') return false
  const longest = localLongestEdgeBearing(points)
  const diff = Math.abs(((wrapAzimuth(roof.ridge_azimuth) - longest) % 90 + 90) % 90)
  return Math.min(diff, 90 - diff) > 8
})

function planSegment(segment) {
  const plan = housePlan.value
  if (!plan || !segment?.points?.length) return null
  const [start, end] = segment.points
  return {
    kind: segment.kind || 'line',
    x1: plan.sx(start[0]),
    y1: plan.sy(start[1]),
    x2: plan.sx(end[0]),
    y2: plan.sy(end[1]),
  }
}

const planRidges = computed(() => (roofPlanDetails.value.ridges || []).map(planSegment).filter(Boolean))

const planHipValleyLines = computed(() => (
  (roofPlanDetails.value.lines || []).map(planSegment).filter(Boolean)
))

const planWalls = computed(() => {
  const plan = housePlan.value
  if (!plan) return []
  const edges = []
  for (let index = 0; index < plan.local.length; index += 1) {
    const a = plan.local[index]
    const b = plan.local[(index + 1) % plan.local.length]
    const length = Math.hypot(b.x - a.x, b.y - a.y)
    if (length < 1.2) continue
    const midX = (a.x + b.x) / 2
    const midY = (a.y + b.y) / 2
    const azimuth = (Math.atan2(midX, midY) * 180 / Math.PI + 360) % 360
    edges.push({ length, x: plan.sx(midX), y: plan.sy(midY), azimuth })
  }
  return edges.sort((a, b) => b.length - a.length).slice(0, 4)
})

const sideView = computed(() => {
  const plan = housePlan.value
  const roof = activeRoof.value
  if (!plan) return null
  const local = activeLocalPoints()
  if (!local.length) return null
  let geometry = null
  try {
    geometry = roofGeometry(local, roof)
  } catch {
    geometry = null
  }
  const boundingSpan = Math.max(
    Math.max(...local.map((point) => Math.abs(point[0]))) * 2,
    Math.max(...local.map((point) => Math.abs(point[1]))) * 2,
    4,
  )
  // Beim Walm zeigt die Vorderansicht die Traufe in voller Länge und den
  // kürzeren First; Giebel und Pult behalten ihre bisherige Skizze.
  const hipLike = Boolean(geometry) && geometry.type === 'hip'
    && (geometry.hipDepthStart > 0.01 || geometry.hipDepthEnd > 0.01)
  // Sattel/Pult: Blick entlang des Firsts → sichtbare Breite = Tiefe quer zum
  // First (vDepth), nicht die größte Ausdehnung des Dachteils (das wäre die Länge).
  const span = hipLike
    ? Math.max(geometry.uWidth, 4)
    : geometry && geometry.vDepth > 0.5 ? Math.max(geometry.vDepth, 4) : boundingSpan
  const pitch = Math.max(0, Math.min(90, Number(roof.pitch_deg) || 0))
  const eave = Math.max(0.5, Number(roof.eave_height_m) || 0)
  const halfDepth = geometry ? Math.max(geometry.vDepth / 2, 0.5) : span / 2
  const ridgeHeight = roof.type === 'flat'
    ? eave + 1.0
    : roof.type === 'shed'
      ? eave + (geometry ? geometry.vDepth : span) * Math.tan(pitch * Math.PI / 180)
      : eave + (hipLike ? geometry.ridgeHeight : halfDepth) * Math.tan(pitch * Math.PI / 180)
  const maxHeight = Math.max(ridgeHeight, eave, 3)
  const scale = Math.min((620 - 80) / span, (240 - 30) / maxHeight)
  const groundY = 235
  const centerX = 320
  const halfWidth = (span / 2) * scale
  const eaveY = groundY - eave * scale
  const ridgeY = groundY - ridgeHeight * scale
  const left = centerX - halfWidth
  const right = centerX + halfWidth
  const topLeft = hipLike ? left + geometry.hipDepthStart * scale : centerX
  const topRight = hipLike ? right - geometry.hipDepthEnd * scale : centerX
  const roofPath = hipLike
    ? `M ${left - 8} ${eaveY} L ${topLeft} ${ridgeY} L ${topRight} ${ridgeY} L ${right + 8} ${eaveY} Z`
    : `M ${left - 8} ${eaveY} L ${centerX} ${ridgeY} L ${right + 8} ${eaveY} Z`
  const roofEdges = hipLike
    ? [
      { x1: left, y1: eaveY, x2: topLeft, y2: ridgeY },
      { x1: topLeft, y1: ridgeY, x2: topRight, y2: ridgeY },
      { x1: topRight, y1: ridgeY, x2: right, y2: eaveY },
    ]
    : [
      { x1: left, y1: eaveY, x2: centerX, y2: ridgeY },
      { x1: centerX, y1: ridgeY, x2: right, y2: eaveY },
    ]
  return {
    width: 640,
    height: 270,
    groundY,
    centerX,
    halfWidth,
    eaveY,
    ridgeY,
    eave,
    ridgeHeight,
    pitch,
    scale,
    type: roof.type,
    hipLike,
    roofPath,
    roofEdges,
  }
})

// ---------------------------------------------------------------------------
// Hilfen
// ---------------------------------------------------------------------------
function fmt(value, digits = 1) {
  return Number(value).toLocaleString('de-DE', { maximumFractionDigits: digits })
}

function deg(value, digits = 1) {
  return `${Number(value).toLocaleString('de-DE', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}°`
}

function targetValue(surface) {
  return surface.mppt_id || ''
}

function surfaceKindLabel(kind) {
  return { roof: 'Dach', wall: 'Wand', ground: 'Freifläche' }[kind] || 'Fläche'
}

function openStep(n) {
  if (n !== 5) autoLayoutPreview.value = null
  step.value = n
}

async function saveAndClose() {
  try {
    await persist({ quiet: true })
    toast.success('Anlagen-Planer gespeichert.')
    emit('close')
  } catch (error) {
    toast.error(error.message || 'Planer konnte nicht gespeichert werden.')
  }
}

function close() {
  if (busy.value) return
  emit('close')
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Anlagen-Planer"
    subtitle="Haus aus OpenStreetMap, Dachflächen, Module und Nachbarn – alles auf Knopfdruck, ohne Automatik."
    size="full"
    :saving="busy"
    @close="close"
  >
    <div class="space-y-4">
      <div class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-raised/50 p-2.5">
        <ol class="grid w-full grid-cols-2 gap-1.5 sm:grid-cols-5">
          <li v-for="item in STEPS" :key="item.n">
            <button
              type="button"
              class="flex w-full items-center gap-2 rounded-xl border px-2 py-1.5 text-left transition"
              :class="step === item.n
                ? 'border-accent-500 bg-accent-50 text-accent-800 dark:bg-accent-900/25 dark:text-accent-200'
                : step > item.n
                  ? 'border-accent-200 bg-card text-muted dark:border-accent-800/60'
                  : 'border-line bg-raised/40 text-faint'"
              :aria-current="step === item.n ? 'step' : undefined"
              @click="openStep(item.n)"
            >
              <span
                class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-bold"
                :class="step >= item.n ? 'bg-accent-600 text-white' : 'bg-raised text-faint'"
              >
                <AppIcon v-if="step > item.n" name="check" :size="12" />
                <template v-else>{{ item.n }}</template>
              </span>
              <span class="min-w-0">
                <span class="block text-[11px] font-semibold leading-tight">{{ item.short }}</span>
                <span class="block truncate text-[9.5px] font-normal text-faint">{{ item.label }}</span>
              </span>
            </button>
          </li>
        </ol>
        <div class="flex flex-wrap items-center gap-1.5">
          <span v-if="mockMode" class="badge-amber">Demo-Modus</span>
          <span class="chip">{{ nf(totals.kwp, 2) }} kWp · {{ totals.count }} Module</span>
          <span
            v-if="targetKwp > 0"
            class="chip border-accent-300 bg-accent-50 text-accent-800 dark:border-accent-800/60 dark:bg-accent-900/20 dark:text-accent-200"
          >
            Ziel: {{ nf(targetKwp, 1) }} kWp<template v-if="targetBatteryKwh > 0"> · {{ nf(targetBatteryKwh, 1) }} kWh Akku</template>
            – belegt: {{ nf(totals.kwp, 1) }} kWp
          </span>
        </div>
      </div>

      <!-- Schritt 1: Bedarf & Ziel -->
      <section v-if="step === 1" class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-ink">Was brauchst du?</h3>
            <p class="help mt-0.5">
              Ein paar Fragen zu deinem Strombedarf und deinem Ziel. Wenn du etwas nicht weißt,
              nimm die Schätzung – du kannst alles später ändern.
            </p>
          </div>
          <span v-if="energyBusy" class="chip">
            <AppIcon name="refresh" :size="13" class="animate-spin" />
            Wird geladen…
          </span>
        </div>

        <div class="flex items-start gap-2 rounded-xl border border-sky-200 bg-sky-50/70 px-3 py-2 text-[11px] leading-relaxed text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-100">
          <AppIcon name="info" :size="14" class="mt-0.5 shrink-0" />
          <span>
            Diese Angaben bestimmen den Vorschlag. Pflicht sind nur Land, Stromverbrauch
            (oder Personenzahl) und dein Ziel. Alles andere ist optional und mit einer
            Schätzung vorbelegt.
          </span>
        </div>

        <div class="grid gap-3 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div class="space-y-3">
            <!-- Land + Haushalt -->
            <div class="rounded-2xl border border-line bg-card p-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p class="text-[12px] font-semibold text-ink">1. Wo steht dein Haus?</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Land und Strompreis. Österreich und Deutschland sind verfügbar; Tschechien folgt später.
                  </p>
                </div>
                <div class="segmented" role="group" aria-label="Land">
                  <button
                    v-for="option in countryOptions"
                    :key="option.code"
                    type="button"
                    :aria-pressed="energyDraft.country === option.code"
                    @click="applyCountryDefaults(option.code)"
                  >
                    {{ option.label }}
                  </button>
                </div>
              </div>

              <div class="mt-3 flex flex-wrap gap-2">
                <button type="button" class="btn-secondary btn-sm" :aria-pressed="energyDraft.household.annual_kwh !== null" @click="useBillConsumption">
                  Ich kenne meinen Jahresverbrauch
                </button>
                <button type="button" class="btn-secondary btn-sm" :aria-pressed="energyDraft.household.annual_kwh === null" @click="useHouseholdEstimate">
                  Weiß ich nicht – über Personen schätzen
                </button>
              </div>

              <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                <label class="block sm:col-span-2">
                  <span class="label mb-1 text-[10px]">Jahresverbrauch (kWh/Jahr)</span>
                  <input
                    v-model.number="energyDraft.household.annual_kwh"
                    type="number"
                    min="0"
                    max="50000"
                    step="100"
                    class="input input-sm"
                    placeholder="z. B. 4500"
                    @input="energyDraft.household.source = 'bill'"
                  />
                  <span class="mt-1 block text-[9.5px] text-faint">
                    Steht auf der Stromrechnung. Leer lassen = Schätzung über die Personenzahl.
                  </span>
                </label>
                <label class="block">
                  <span class="label mb-1 text-[10px]">Personen im Haushalt</span>
                  <input v-model.number="energyDraft.household.persons" type="number" min="1" max="12" step="1" class="input input-sm" />
                </label>
                <label class="block">
                  <span class="label mb-1 text-[10px]">Gebäude</span>
                  <select v-model="energyDraft.household.building_type" class="select input-sm">
                    <option value="sfh">Einfamilienhaus</option>
                    <option value="apartment">Wohnung</option>
                    <option value="mfh">Mehrfamilienhaus</option>
                  </select>
                </label>
              </div>

              <div class="mt-2 grid gap-2 sm:grid-cols-2">
                <label class="flex items-start gap-2 rounded-lg border border-line bg-raised/30 p-2 text-[10.5px] text-ink">
                  <input v-model="energyDraft.household.electric_dhw" type="checkbox" class="mt-0.5 h-3.5 w-3.5 rounded accent-accent-600" />
                  <span>
                    Warmwasser mit Strom
                    <span class="mt-0.5 block text-[9.5px] text-faint">Elektroboiler, Durchlauferhitzer oder Heizstab.</span>
                  </span>
                </label>
                <label class="block">
                  <span class="label mb-1 text-[10px]">Ist tagsüber jemand zu Hause?</span>
                  <select v-model="energyDraft.household.presence_daytime" class="select input-sm">
                    <option value="mixed">Manchmal / gemischt</option>
                    <option value="home">Ja, meistens</option>
                    <option value="away">Nein, meistens nicht</option>
                  </select>
                </label>
              </div>
              <p class="mt-2 rounded-lg border border-line bg-raised/30 px-2 py-1.5 text-[10px] leading-relaxed text-muted">
                Unsere Schätzung: <b class="text-ink">{{ formatKwh(energyEstimate) }}/Jahr</b>
                für {{ energyDraft.household.persons }} Person{{ energyDraft.household.persons === 1 ? '' : 'en' }}
                im {{ energyDraft.household.building_type === 'sfh' ? 'Einfamilienhaus' : energyDraft.household.building_type === 'apartment' ? 'Wohnung' : 'Mehrfamilienhaus' }}.
                Das ist ein Startwert, kein Messwert.
              </p>
            </div>

            <!-- E-Auto -->
            <div class="rounded-2xl border border-line bg-card p-3">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p class="text-[12px] font-semibold text-ink">2. Fährst du elektrisch?</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Auch ein geplantes E-Auto zählt. Wir rechnen nur die Ladung zu Hause.
                  </p>
                </div>
                <div class="segmented" role="group" aria-label="E-Auto">
                  <button type="button" :aria-pressed="evMode() === 'none'" @click="setEvMode('none')">Kein E-Auto</button>
                  <button type="button" :aria-pressed="evMode() === 'present'" @click="setEvMode('present')">Vorhanden</button>
                  <button type="button" :aria-pressed="evMode() === 'planned'" @click="setEvMode('planned')">Geplant</button>
                </div>
              </div>

              <div v-if="evMode() !== 'none'" class="mt-3 space-y-2">
                <div class="rounded-lg border border-line bg-raised/30 p-2">
                  <p class="text-[10.5px] font-semibold text-ink">
                    Was fährst du heute bzw. was würdest du sonst fahren?
                  </p>
                  <div class="mt-2 grid gap-2 sm:grid-cols-3">
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Kraftstoff</span>
                      <select :value="energyDraft.ev.fuel" class="select input-sm" @change="setEvFuel($event.target.value)">
                        <option v-for="(label, key) in FUEL_LABELS" :key="key" :value="key">{{ label }}</option>
                      </select>
                    </label>
                    <label v-if="energyDraft.ev.fuel !== 'none'" class="block">
                      <span class="label mb-1 text-[10px]">Verbrauch (l/100 km)</span>
                      <input v-model.number="energyDraft.ev.fuel_consumption_l_per_100km" type="number" min="0" max="30" step="0.1" class="input input-sm" />
                    </label>
                    <label v-if="energyDraft.ev.fuel !== 'none'" class="block">
                      <span class="label mb-1 text-[10px]">Kraftstoffpreis (€/l)</span>
                      <input v-model.number="energyDraft.ev.fuel_price_eur_per_l" type="number" min="0.2" max="5" step="0.01" class="input input-sm" />
                    </label>
                  </div>
                  <p v-if="energyDraft.ev.fuel !== 'none'" class="mt-1 text-[9.5px] leading-relaxed text-faint">
                    Standard Diesel 6,0 l / Benzin 7,0 l je 100 km. Preise: Stand Nov. 2026 –
                    bitte an deine Region anpassen. Die Ersparnis wird nur in Sicht (b)
                    „Gesamtpaket“ gezeigt.
                  </p>
                  <p v-else class="mt-1 text-[9.5px] leading-relaxed text-faint">
                    Schon elektrisch: Wir rechnen keine Treibstoff-Ersparnis, sondern nur den Strom.
                  </p>
                </div>
                <div class="grid gap-2 sm:grid-cols-3">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Kilometer pro Jahr</span>
                    <input v-model.number="energyDraft.ev.km_per_year" type="number" min="0" max="80000" step="500" class="input input-sm" />
                    <button type="button" class="mt-1 text-[9.5px] font-semibold text-accent-700 dark:text-accent-300" @click="energyDraft.ev.km_per_year = 12000">
                      Weiß ich nicht – 12.000 km
                    </button>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Anteil zu Hause geladen</span>
                    <select v-model.number="energyDraft.ev.home_share" class="select input-sm">
                      <option :value="0.4">ca. 40 %</option>
                      <option :value="0.6">ca. 60 % (typisch)</option>
                      <option :value="0.8">ca. 80 %</option>
                      <option :value="1">100 %</option>
                    </select>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Ladegewohnheit</span>
                    <select v-model="energyDraft.ev.strategy" class="select input-sm">
                      <option value="mixed">Gemischt (Standard)</option>
                      <option value="pv">Möglichst tagsüber / PV-Überschuss</option>
                      <option value="night">Nachts</option>
                      <option value="immediate">Sofort bei Ankunft</option>
                    </select>
                  </label>
                </div>
                <label class="flex items-start gap-2 rounded-lg border border-line bg-raised/30 p-2">
                  <input v-model="energyDraft.ev.cheapest_hours" type="checkbox" class="mt-0.5" />
                  <span class="text-[10px] leading-relaxed text-muted">
                    <b class="text-ink">In den günstigsten Stunden laden</b> (dynamischer Tarif):
                    PV-Überschuss zuerst, den Rest im Fenster Ankunft–Abfahrt nach dem Preis
                    verteilen. Standard 18–7 Uhr.
                  </span>
                </label>
                <div v-if="energyDraft.ev.cheapest_hours" class="grid gap-2 sm:grid-cols-2">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Ankunft / Stecker ab</span>
                    <input v-model="energyDraft.ev.plugged_from" type="time" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Abfahrt / Stecker bis</span>
                    <input v-model="energyDraft.ev.plugged_to" type="time" class="input input-sm" />
                  </label>
                </div>
                <details class="rounded-lg border border-line bg-raised/30 p-2">
                  <summary class="cursor-pointer text-[10px] font-semibold text-muted">Fachwerte: Verbrauch, Ladeleistung, Verluste</summary>
                  <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Verbrauch (kWh/100 km)</span>
                      <input v-model.number="energyDraft.ev.consumption_kwh_per_100km" type="number" min="5" max="50" step="0.5" class="input input-sm" />
                      <span class="mt-1 block text-[9px] text-faint">typisch 16–22, im Winter mehr</span>
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Tage pro Woche zu Hause</span>
                      <input v-model.number="energyDraft.ev.home_days_per_week" type="number" min="0" max="7" step="1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Ladeleistung (kW)</span>
                      <input v-model.number="energyDraft.ev.charger_kw" type="number" min="1.4" max="22" step="0.1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Ladeverluste (%)</span>
                      <input v-model.number="energyDraft.ev.charging_loss_pct" type="number" min="0" max="35" step="1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Wartung/Steuer-Differenz (€/Jahr)</span>
                      <input v-model.number="energyDraft.ev.maintenance_difference_eur_year" type="number" min="-5000" max="5000" step="10" class="input input-sm" />
                      <span class="mt-1 block text-[9px] text-faint">positiv = Ersparnis durch das E-Auto</span>
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Mehrpreis E-Auto (€, optional)</span>
                      <input v-model.number="energyDraft.ev.extra_cost_eur" type="number" min="0" max="100000" step="100" class="input input-sm" placeholder="leer = nicht eingerechnet" />
                      <span class="mt-1 block text-[9px] text-faint">nur für Sicht (b); leer lassen, wenn du ihn nicht einrechnen willst</span>
                    </label>
                    <div class="flex items-end">
                      <button type="button" class="btn-ghost btn-xs" @click="resetEvDefaults">Standardwerte</button>
                    </div>
                  </div>
                </details>
              </div>
            </div>

            <!-- Wärmepumpe -->
            <div class="rounded-2xl border border-line bg-card p-3">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p class="text-[12px] font-semibold text-ink">3. Heizt du mit Strom?</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Wärmepumpe, Klimaanlage oder Heizstab. Wir rechnen den Strombedarf aus Fläche,
                    Baujahr und JAZ.
                  </p>
                </div>
                <div class="segmented" role="group" aria-label="Wärmepumpe">
                  <button type="button" :aria-pressed="heatPumpMode() === 'none'" @click="setHeatPumpMode('none')">Keine</button>
                  <button type="button" :aria-pressed="heatPumpMode() === 'present'" @click="setHeatPumpMode('present')">Vorhanden</button>
                  <button type="button" :aria-pressed="heatPumpMode() === 'planned'" @click="setHeatPumpMode('planned')">Geplant</button>
                </div>
              </div>

              <div v-if="heatPumpMode() !== 'none'" class="mt-3 space-y-2">
                <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Wärmequelle</span>
                    <select v-model="energyDraft.heat_pump.source" class="select input-sm">
                      <option value="air">Luft/Wasser</option>
                      <option value="ground">Sole/Wasser</option>
                      <option value="water">Wasser/Wasser</option>
                    </select>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Beheizte Fläche (m²)</span>
                    <input v-model.number="energyDraft.heat_pump.heated_area_m2" type="number" min="10" max="1000" step="5" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Baujahr / Effizienz</span>
                    <select :value="energyDraft.heat_pump.building_age" class="select input-sm" @change="applyBuildingAge($event.target.value)">
                      <option v-for="entry in BUILDING_AGE_CLASSES" :key="entry.id" :value="entry.id">{{ entry.label }}</option>
                    </select>
                    <span class="mt-1 block text-[9px] leading-snug text-faint">Damit schätzen wir den Wärmebedarf – kein Fachwert nötig.</span>
                  </label>
                  <label class="flex items-start gap-2 rounded-lg border border-line bg-raised/30 p-2 text-[10.5px] text-ink">
                    <input v-model="energyDraft.heat_pump.dhw_included" type="checkbox" class="mt-0.5 h-3.5 w-3.5 rounded accent-accent-600" />
                    <span>Warmwasser enthalten<span class="mt-0.5 block text-[9px] text-faint">ca. 20 % der Wärme</span></span>
                  </label>
                </div>
                <label
                  class="flex items-start gap-2 rounded-lg border p-2 text-[10.5px] text-ink"
                  :class="heatPumpUsesFuel
                    ? 'border-accent-300 bg-accent-50/60 dark:border-accent-800/60 dark:bg-accent-900/15'
                    : 'border-line bg-raised/30'"
                >
                  <input
                    v-model="energyDraft.heat_pump.use_fuel_demand"
                    type="checkbox"
                    class="mt-0.5 h-3.5 w-3.5 rounded accent-accent-600"
                    :disabled="!hotWaterFuel.active"
                  />
                  <span>
                    Wärmebedarf aus meinem Brennstoffverbrauch übernehmen
                    <span v-if="hotWaterFuel.active" class="mt-0.5 block text-[9px] leading-relaxed text-faint">
                      Nutzt die
                      <b>{{ formatKwh(hotWaterFuel.usefulKwh, 0) }}</b> Nutzwärme aus Abschnitt 4
                      statt der Schätzung aus Fläche und Baujahr. Die Heizwärme ist dann
                      Nutzwärme minus Warmwasser
                      ({{ formatKwh(hotWaterFuel.heatingKwh, 0) }} Wärme).
                    </span>
                    <span v-else class="mt-0.5 block text-[9px] leading-relaxed text-faint">
                      Trage dazu in Abschnitt 4 deinen Jahresverbrauch ein. Ohne Angabe schätzen
                      wir den Wärmebedarf wie bisher aus Fläche und Baujahr.
                    </span>
                  </span>
                </label>
                <details class="rounded-lg border border-line bg-raised/30 p-2">
                  <summary class="cursor-pointer text-[10px] font-semibold text-muted">
                    Fachwerte: Heizwärmebedarf, JAZ, Vorlauf, Heizgrenze, Heizstab
                  </summary>
                  <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Heizwärmebedarf (kWh/m²a)</span>
                      <input v-model.number="energyDraft.heat_pump.hwb_kwh_m2a" type="number" min="5" max="400" step="1" class="input input-sm" />
                      <button type="button" class="mt-1 text-[9.5px] font-semibold text-accent-700 dark:text-accent-300" @click="applyBuildingAge(energyDraft.heat_pump.building_age)">
                        Weiß ich nicht – aus Baujahr schätzen
                      </button>
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Jahresarbeitszahl (JAZ)</span>
                      <input v-model.number="energyDraft.heat_pump.jaz" type="number" min="1.5" max="6" step="0.1" class="input input-sm" />
                      <button type="button" class="mt-1 text-[9.5px] font-semibold text-accent-700 dark:text-accent-300" @click="energyDraft.heat_pump.jaz = energyDraft.heat_pump.source === 'ground' ? 4.1 : 3.4">
                        Weiß ich nicht – Standard
                      </button>
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Vorlauftemperatur (°C)</span>
                      <select v-model.number="energyDraft.heat_pump.flow_temp_c" class="select input-sm">
                        <option :value="35">35 (Fußbodenheizung)</option>
                        <option :value="45">45 (Standard)</option>
                        <option :value="55">55 (alte Radiatoren)</option>
                      </select>
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Heizgrenze (°C)</span>
                      <input v-model.number="energyDraft.heat_pump.heat_limit_temp_c" type="number" min="10" max="18" step="0.5" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Heizstab (kW, optional)</span>
                      <input v-model.number="energyDraft.heat_pump.heizstab_kw" type="number" min="0" max="20" step="0.5" class="input input-sm" />
                    </label>
                    <div class="flex items-end">
                      <button type="button" class="btn-ghost btn-xs" @click="resetHeatPumpDefaults">Standardwerte</button>
                    </div>
                  </div>
                </details>
              </div>
            </div>

            <!-- Warmwasser -->
            <div class="rounded-2xl border border-line bg-card p-3">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p class="text-[12px] font-semibold text-ink">4. Warmwasser im Sommer mit PV?</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Viele heizen mit Pellets, Hackschnitzeln, Scheitholz, Öl oder Gas – im Sommer
                    läuft der Kessel oft nur fürs Warmwasser. Ein Heizstab oder eine
                    Warmwasser-Wärmepumpe kann den PV-Überschuss nutzen. Wir rechnen ganzjährig
                    und zeigen den Sommer separat.
                  </p>
                </div>
                <span v-if="hotWaterDemand > 0" class="chip">
                  {{ formatKwh(hotWaterDemand, 0) }} Wärme/Jahr
                </span>
              </div>

              <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                <label class="block">
                  <span class="label mb-1 text-[10px]">Warmwasser derzeit über</span>
                  <select :value="energyDraft.hot_water.source" class="select input-sm" aria-label="Warmwasserquelle" @change="setHotWaterSource($event.target.value)">
                    <option v-for="(label, key) in HOT_WATER_SOURCE_LABELS" :key="key" :value="key">{{ label }}</option>
                  </select>
                </label>
                <label v-if="hotWaterPriceField" class="block">
                  <span class="label mb-1 text-[10px]">{{ hotWaterPriceField.label }}</span>
                  <input
                    v-model.number="energyDraft.hot_water[hotWaterPriceField.field]"
                    type="number"
                    :min="hotWaterPriceField.min"
                    :max="hotWaterPriceField.max"
                    :step="hotWaterPriceField.step"
                    class="input input-sm"
                  />
                  <span class="mt-1 block text-[9px] text-faint">Annahme Stand Nov. 2026 – bitte anpassen</span>
                </label>
                <label class="block sm:col-span-2 lg:col-span-3">
                  <span class="label mb-1 text-[10px]">Art des Speichers</span>
                  <select
                    :value="energyDraft.hot_water.storage_kind"
                    class="select input-sm"
                    aria-label="Art des Speichers"
                    @change="setStorageKind($event.target.value)"
                  >
                    <option v-for="(label, key) in storageKindLabels" :key="key" :value="key">{{ label }}</option>
                  </select>
                  <span class="mt-1 block text-[9px] leading-snug text-faint">
                    <template v-if="bufferStorage">
                      Im Pufferspeicher steckt Heizungswasser. Das Warmwasser kommt über ein
                      Frischwassermodul oder einen Wärmetauscher aus dem Puffer; der Heizstab
                      heizt den Puffer.
                    </template>
                    <template v-else>
                      Bisheriger Warmwasserspeicher/Boiler. Alte Daten rechnen unverändert so.
                    </template>
                  </span>
                </label>
                <label class="block">
                  <span class="label mb-1 text-[10px]">Warmwasserbedarf (kWh Wärme je Person/Tag)</span>
                  <input v-model.number="energyDraft.hot_water.demand_kwh_per_person_day" type="number" min="0.2" max="10" step="0.1" class="input input-sm" />
                </label>
                <label v-if="!bufferStorage" class="block">
                  <span class="label mb-1 text-[10px]">Speicher-/Boilergröße (l)</span>
                  <input v-model.number="energyDraft.hot_water.storage_liters" type="number" min="0" max="2000" step="10" class="input input-sm" />
                </label>
                <label v-else class="block">
                  <span class="label mb-1 text-[10px]">Puffervolumen (l)</span>
                  <input v-model.number="energyDraft.hot_water.buffer_liters" type="number" min="50" max="5000" step="10" class="input input-sm" />
                  <span class="mt-1 block text-[9px] leading-snug text-faint">
                    Steht auf dem Typenschild des Puffers – Standard 1.000 l. Typisch sind 500–2.000 l.
                  </span>
                </label>
                <label class="block">
                  <span class="label mb-1 text-[10px]">Personen für Warmwasser (optional)</span>
                  <input v-model.number="energyDraft.hot_water.persons" type="number" min="1" max="12" step="1" class="input input-sm" :placeholder="String(energyDraft.household.persons)" />
                </label>
              </div>

              <div v-if="bufferStorage" class="mt-2 rounded-lg border border-line bg-raised/30 p-2">
                <p class="text-[10.5px] font-semibold text-ink">Pufferspeicher: Fachwerte</p>
                <p class="mt-0.5 text-[9px] leading-relaxed text-faint">
                  Das sind Annahmen – ändere sie nur, wenn du deine Anlage kennst. Die
                  Temperaturspreizung bestimmt, wie viel Wärme der Puffer speichern kann.
                </p>
                <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">WW-Mindesttemperatur oben (°C)</span>
                    <input v-model.number="energyDraft.hot_water.buffer_min_temp_c" type="number" min="36" max="74" step="1" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">Standard 55 °C – damit liefert das Frischwassermodul ca. 45 °C.</span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Max. Ladetemperatur Heizstab (°C)</span>
                    <input v-model.number="energyDraft.hot_water.buffer_max_temp_c" type="number" :min="Number(energyDraft.hot_water.buffer_min_temp_c) + 1" max="95" step="1" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">Standard 85 °C – Thermostat des Heizstabs.</span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Rücklauf im Heizbetrieb (°C)</span>
                    <input v-model.number="energyDraft.hot_water.buffer_return_temp_c" type="number" min="15" :max="Number(energyDraft.hot_water.buffer_min_temp_c) - 1" step="1" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">Standard 35 °C – bis hierhin ist die Wärme nutzbar.</span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Wärmeverlust Standby (kWh/Tag)</span>
                    <input v-model.number="energyDraft.hot_water.buffer_loss_kwh_day" type="number" min="0" max="50" step="0.1" class="input input-sm" :placeholder="nf(bufferLossDefault, 1)" />
                    <span class="mt-1 block text-[9px] text-faint">
                      Leer = Annahme {{ nf(bufferLossDefault, 1) }} kWh/Tag (ca. 0,5 kWh/Tag je 100 l).
                    </span>
                  </label>
                </div>
                <label v-if="bufferHeatingAvailable" class="mt-2 flex items-start gap-2 rounded-lg border border-line bg-card/60 p-2 text-[10.5px] text-ink">
                  <input
                    v-model="energyDraft.hot_water.buffer_use_for_heating"
                    type="checkbox"
                    class="mt-0.5 h-3.5 w-3.5 rounded accent-accent-600"
                  />
                  <span>
                    PV-Überschuss auch zum Heizen nutzen
                    <span class="mt-0.5 block text-[9px] text-faint">
                      Der Heizstab lädt den Puffer, der auch Heizwärme abgibt. Im Winter ist
                      seine Leistung begrenzt – rechne mit nur einem kleinen Anteil.
                    </span>
                  </span>
                </label>
                <p v-else class="mt-2 rounded-lg border border-line bg-card/60 px-2 py-1.5 text-[9.5px] leading-relaxed text-muted">
                  „Auch zum Heizen“ braucht einen bekannten Heizwärmebedarf aus dem
                  Jahresverbrauch und keine geplante Wärmepumpe. Trage oben deinen
                  Brennstoffverbrauch ein, dann erscheint die Option.
                </p>
                <p v-if="bufferHeatPumpWarning" class="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
                  Eine Warmwasser-Wärmepumpe hat meist einen eigenen Speicher und lädt keinen
                  Pufferspeicher – rechne mit einem eigenen Speicher. Die Rechnung nutzt deshalb
                  die bisherige Warmwasserspeicher-Logik.
                </p>
              </div>

              <!-- Deine Heizung: Jahresverbrauch aus der Lieferrechnung -->
              <div v-if="fuelQuantitySource" class="mt-2 rounded-lg border border-line bg-raised/30 p-2">
                <div class="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p class="text-[10.5px] font-semibold text-ink">Deine Heizung</p>
                    <p class="mt-0.5 text-[9px] leading-relaxed text-faint">
                      Wie viel Brennstoff verbrauchst du im Jahr? Das steht auf der Lieferrechnung –
                      nimm am besten den Durchschnitt der letzten 2–3 Jahre. Leer lassen = wir
                      schätzen wie bisher über Personen und Wohnfläche.
                    </p>
                  </div>
                  <span class="chip">{{ hotWaterFuel.unitLabel }}</span>
                </div>
                <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Wie viel verbrauchst du im Jahr? ({{ hotWaterFuel.unit }})</span>
                    <input
                      v-model.number="energyDraft.hot_water.annual_fuel_quantity"
                      type="number"
                      min="0"
                      max="100000"
                      :step="fuelQuantityStep"
                      class="input input-sm"
                      :placeholder="fuelQuantityPlaceholder"
                    />
                    <button
                      type="button"
                      class="mt-1 text-[9.5px] font-semibold text-accent-700 dark:text-accent-300"
                      @click="energyDraft.hot_water.annual_fuel_quantity = null"
                    >
                      Weiß ich nicht – Feld leer lassen
                    </button>
                  </label>
                  <div class="block sm:col-span-2">
                    <span class="label mb-1 text-[10px]">Heizbetrieb (Heizung läuft) von – bis</span>
                    <div class="flex flex-wrap items-center gap-1.5">
                      <select v-model="seasonFrom" class="input input-sm w-auto">
                        <option v-for="option in seasonOptions" :key="'f' + option.value" :value="option.value">{{ option.label }}</option>
                      </select>
                      <span class="text-[10px] text-faint">bis</span>
                      <select v-model="seasonTo" class="input input-sm w-auto">
                        <option v-for="option in seasonOptions" :key="'t' + option.value" :value="option.value">{{ option.label }}</option>
                      </select>
                      <button
                        v-if="energyDraft.hot_water.heating_season_from"
                        type="button"
                        class="text-[9.5px] font-semibold text-accent-700 dark:text-accent-300"
                        @click="energyDraft.hot_water.heating_season_from = null; energyDraft.hot_water.heating_season_to = null"
                      >
                        Vorschlag verwenden
                      </button>
                    </div>
                    <span class="mt-1 block text-[9px] leading-snug text-faint">
                      <template v-if="!energyDraft.hot_water.heating_season_from">
                        Vorschlag für deinen Standort: {{ heatingSeasonText(suggestedSeason) }} (aus Seehöhe und Lage;
                        die Berechnung nimmt die Temperaturen deines Orts). Ändere es, wenn bei dir länger oder kürzer geheizt wird.
                      </template>
                      <template v-else>Deine Angabe: {{ heatingSeasonText([energyDraft.hot_water.heating_season_from, energyDraft.hot_water.heating_season_to]) }}.</template>
                    </span>
                  </div>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Verbrauch {{ summerPeriodLabel }} ({{ hotWaterFuel.unit }}, optional)</span>
                    <div class="mb-1 inline-flex rounded-lg border border-line p-0.5 text-[9.5px]">
                      <button
                        type="button"
                        class="rounded-md px-2 py-0.5"
                        :class="energyDraft.hot_water.summer_fuel_period !== 'outside_heating' ? 'bg-accent-600 text-white' : 'text-muted'"
                        @click="energyDraft.hot_water.summer_fuel_period = 'may_sep'"
                      >Mai–September</button>
                      <button
                        type="button"
                        class="rounded-md px-2 py-0.5"
                        :class="energyDraft.hot_water.summer_fuel_period === 'outside_heating' ? 'bg-accent-600 text-white' : 'text-muted'"
                        @click="energyDraft.hot_water.summer_fuel_period = 'outside_heating'"
                      >außerhalb der Heizperiode</button>
                    </div>
                    <input
                      v-model.number="energyDraft.hot_water.summer_fuel_quantity"
                      type="number"
                      min="0"
                      max="100000"
                      :step="fuelQuantityStep"
                      class="input input-sm"
                      :disabled="!energyDraft.hot_water.annual_fuel_quantity"
                      placeholder="falls bekannt"
                    />
                    <span class="mt-1 block text-[9px] leading-snug text-faint">
                      Nur wenn du den <b>Verbrauch</b> in dieser Zeit wirklich kennst (z. B. Füllstand im Bunker
                      gemessen). <b>Liefer- oder Nachfüllmengen eignen sich nicht</b> – dann einfach leer lassen,
                      die Rechnung stimmt trotzdem: Den Warmwasserbedarf rechnen wir aus der Personenzahl, den
                      Jahresverbrauch nimmst du aus den Lieferungen.
                    </span>
                  </label>
                  <label class="flex items-start gap-2 rounded-lg border border-line bg-card/60 p-2 text-[10.5px] text-ink">
                    <input
                      v-model="energyDraft.hot_water.heating_includes_hot_water"
                      type="checkbox"
                      class="mt-0.5 h-3.5 w-3.5 rounded accent-accent-600"
                    />
                    <span>
                      Der Kessel macht auch das Warmwasser
                      <span class="mt-0.5 block text-[9px] text-faint">
                        Dann steckt der Warmwasser-Anteil im Jahresverbrauch. Ohne Haken ist der
                        Verbrauch nur fürs Heizen.
                      </span>
                    </span>
                  </label>
                </div>
                <details class="mt-2">
                  <summary class="cursor-pointer text-[9.5px] font-semibold text-muted">
                    Fachwerte: Jahresnutzungsgrad des Kessels
                  </summary>
                  <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Jahresnutzungsgrad (0,3–1,0)</span>
                      <input
                        v-model.number="energyDraft.hot_water.annual_efficiency"
                        type="number"
                        min="0.3"
                        max="1"
                        step="0.01"
                        class="input input-sm"
                        :placeholder="String(annualEfficiencyDefault)"
                      />
                      <span class="mt-1 block text-[9px] text-faint">
                        Annahme – leer = Standard {{ annualEfficiencyDefault }}. Das ist der
                        Jahresmittelwert, nicht der Sommer-Wirkungsgrad.
                      </span>
                    </label>
                  </div>
                </details>
                <p v-if="hotWaterFuel.active" class="mt-2 rounded-lg border border-line bg-card/60 px-2 py-1.5 text-[10px] leading-relaxed text-muted">
                  Dein Kessel liefert ca.
                  <b class="text-ink">{{ formatKwh(hotWaterFuel.usefulKwh, 0) }}</b> Wärme im Jahr.
                  <template v-if="hotWaterFuel.heatingIncludesHotWater">
                    Davon ca. <b class="text-ink">{{ formatKwh(hotWaterFuel.dhwKwh, 0) }}</b> Warmwasser
                    ({{ nf(hotWaterFuel.dhwShare * 100, 0) }} %).
                    Den Warmwasserbedarf rechnen wir aus der Personenzahl.
                    <span v-if="hotWaterFuel.demandSource === 'persons_summer_fuel'">
                      Außerhalb der Heizperiode ({{ hotWaterFuel.nonHeatingDays }} Tage) verbrennt dein Kessel
                      ca. {{ nf(hotWaterFuel.summerDhwUnits, 2) }} {{ hotWaterFuel.unit }} nur fürs Warmwasser –
                      davon kommen nur ca. <b class="text-ink">{{ nf((hotWaterFuel.impliedSummerEfficiency || 0) * 100, 0) }} %</b>
                      als Warmwasser an. Bleibt der Kessel dank PV in dieser Zeit aus, sparst du genau diesen Brennstoff.
                    </span>
                  </template>
                  <template v-else>
                    Der Verbrauch gilt nur fürs Heizen. Das Warmwasser
                    (ca. {{ formatKwh(hotWaterFuel.dhwKwh, 0) }}) schätzen wir separat aus der
                    Personenzahl.
                  </template>
                </p>
                <p v-if="hotWaterFuel.plausibilityWarning" class="mt-1 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
                  {{ hotWaterFuel.plausibilityWarning }}
                </p>
              </div>

              <details
                v-if="!['none', 'heat_pump'].includes(energyDraft.hot_water.source)"
                class="mt-2 rounded-lg border border-line bg-raised/30 p-2"
              >
                <summary class="cursor-pointer text-[9.5px] font-semibold text-muted">
                  Fachwerte: Heizwert und Sommer-Wirkungsgrad
                </summary>
                <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  <label v-if="hotWaterHeatingValue" class="block">
                    <span class="label mb-1 text-[10px]">Heizwert ({{ hotWaterHeatingValue.unit }})</span>
                    <input
                      v-model.number="energyDraft.hot_water.heating_value_override"
                      type="number"
                      :min="hotWaterHeatingRange?.min"
                      :max="hotWaterHeatingRange?.max"
                      step="1"
                      class="input input-sm"
                      :placeholder="String(hotWaterHeatingValue.value)"
                    />
                    <span class="mt-1 block text-[9px] text-faint">
                      Leer = Standard {{ hotWaterHeatingValue.value }} {{ hotWaterHeatingValue.unit }}
                    </span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Kesselwirkungsgrad im Sommer</span>
                    <input
                      v-model.number="energyDraft.hot_water.boiler_efficiency"
                      type="number"
                      min="0.2"
                      max="1"
                      step="0.01"
                      class="input input-sm"
                      :placeholder="String(hotWaterEfficiencyDefault)"
                    />
                    <span class="mt-1 block text-[9px] text-faint">Teillast-Annahme, kein Normnutzungsgrad</span>
                  </label>
                </div>
                <p class="mt-1 text-[9px] leading-relaxed text-faint">
                  Heizwert und Wirkungsgrad sind überschreibbar; leer heißt Standard der gewählten Quelle.
                </p>
              </details>
              <p v-if="['pellets', 'woodchips', 'logwood', 'oil', 'gas', 'district'].includes(energyDraft.hot_water.source)" class="mt-1 text-[9.5px] leading-relaxed text-faint">
                Preise: Annahme Stand Nov. 2026 – bitte anpassen. Heizwerte: Pellets 4,8 kWh/kg,
                Hackschnitzel 750 kWh/srm (Fichte, ca. 30 % Wassergehalt), Scheitholz 1.800 kWh/rm
                (Mischung Hart-/Weichholz, lufttrocken), Heizöl 10 kWh/l. Die Kesselwirkungsgrade
                sind Sommer-Teillastannahmen (Pellets 0,55 / Hackschnitzel 0,50 / Scheitholz 0,45 /
                Öl 0,65 / Gas 0,75).
              </p>
              <p v-if="energyDraft.hot_water.source === 'electric'" class="mt-1 text-[9.5px] leading-relaxed text-faint">
                Strom: Trage den Warmwasser-Strom nicht zusätzlich im Haushaltsverbrauch ein –
                wir rechnen ihn hier als eigenen Wärmebedarf. Sonst zählt er doppelt.
              </p>

              <details v-if="!bufferStorage" class="mt-2">
                <summary class="cursor-pointer text-[9.5px] font-semibold text-muted">Fachwerte: nutzbare Temperaturdifferenz, Speicherverluste</summary>
                <div class="mt-2 grid gap-2 sm:grid-cols-3">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Nutzbare ΔT (K)</span>
                    <input v-model.number="energyDraft.hot_water.usable_delta_t_k" type="number" min="10" max="70" step="1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Speicherverluste (kWh/Tag)</span>
                    <input v-model.number="energyDraft.hot_water.storage_loss_kwh_day" type="number" min="0" max="10" step="0.1" class="input input-sm" />
                  </label>
                  <div class="flex items-end">
                    <button type="button" class="btn-ghost btn-xs" @click="resetHotWaterDefaults">Standardwerte</button>
                  </div>
                </div>
              </details>

              <!-- Thermische Solaranlage fürs Warmwasser -->
              <div v-if="energyDraft.hot_water.source !== 'heat_pump'" class="mt-2 rounded-lg border border-line bg-raised/30 p-2">
                <div class="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p class="text-[10.5px] font-semibold text-ink">
                      Hast du eine thermische Solaranlage (Sonnenkollektoren) fürs Warmwasser?
                    </p>
                    <p class="mt-0.5 text-[9px] leading-relaxed text-faint">
                      Die Kollektoren laden denselben Warmwasserspeicher wie bisher – du brauchst
                      keinen zweiten Speicher. Die Solarthermie wird zuerst genutzt, danach der
                      PV-Überschuss, den Rest liefert der bisherige Kessel.
                    </p>
                  </div>
                  <div class="segmented" role="group" aria-label="Solarthermie für Warmwasser">
                    <button
                      type="button"
                      :aria-pressed="!energyDraft.hot_water.solar_thermal_enabled"
                      @click="energyDraft.hot_water.solar_thermal_enabled = false"
                    >
                      Nein
                    </button>
                    <button
                      type="button"
                      :aria-pressed="energyDraft.hot_water.solar_thermal_enabled"
                      @click="energyDraft.hot_water.solar_thermal_enabled = true"
                    >
                      Ja, Sonnenkollektoren
                    </button>
                  </div>
                </div>
                <div v-if="energyDraft.hot_water.solar_thermal_enabled" class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Kollektorfläche (m²)</span>
                    <input v-model.number="energyDraft.hot_water.solar_thermal_area_m2" type="number" min="0" max="100" step="0.5" class="input input-sm" />
                    <span class="mt-1 block text-[9px] leading-snug text-faint">
                      Standard {{ SOLAR_THERMAL_AREA_DEFAULT }} m² Flachkollektor – Annahme, bitte anpassen.
                    </span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Neigung (°, optional)</span>
                    <input v-model.number="energyDraft.hot_water.solar_thermal_tilt_deg" type="number" min="0" max="90" step="1" class="input input-sm" placeholder="wie Hauptdach / 45" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Ausrichtung (°, optional)</span>
                    <input v-model.number="energyDraft.hot_water.solar_thermal_azimuth_deg" type="number" min="0" max="360" step="5" class="input input-sm" placeholder="wie Hauptdach / 180 = Süd" />
                  </label>
                  <div class="flex items-end">
                    <p class="text-[9px] leading-relaxed text-faint">
                      Leer = Ausrichtung und Neigung wie dein Hauptdach, sonst Süd mit 45°.
                      Rechnung mit stündlicher Einstrahlung aus denselben Wetterdaten wie die PV.
                    </p>
                  </div>
                </div>
              </div>

              <div v-if="energyDraft.hot_water.source !== 'heat_pump'" class="mt-2 rounded-lg border border-line bg-raised/30 p-2">
                <p class="text-[10.5px] font-semibold text-ink">Mit PV-Strom zusätzlich heizen</p>
                <p class="mt-0.5 text-[9px] leading-relaxed text-faint">
                  Heizstab und Warmwasser-Wärmepumpe verbrauchen Strom aus deiner PV-Anlage –
                  die Sonnenkollektoren oben brauchen keinen Strom.
                </p>
                <div class="segmented mt-2" role="group" aria-label="Warmwasser-Gerät">
                  <button
                    v-for="(label, key) in HOT_WATER_DEVICE_LABELS"
                    :key="key"
                    type="button"
                    :aria-pressed="energyDraft.hot_water.device === key"
                    @click="setHotWaterDevice(key)"
                  >
                    {{ label }}
                  </button>
                </div>
                <div v-if="energyDraft.hot_water.device !== 'none'" class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  <label v-if="energyDraft.hot_water.device === 'heating_rod'" class="block">
                    <span class="label mb-1 text-[10px]">Heizstab-Leistung (kW)</span>
                    <input v-model.number="energyDraft.hot_water.heating_rod_kw" type="number" min="0" max="15" step="0.5" class="input input-sm" />
                  </label>
                  <template v-else>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Elektrische Leistung (kW)</span>
                      <input v-model.number="energyDraft.hot_water.heat_pump_kw" type="number" min="0.1" max="5" step="0.1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">COP</span>
                      <input v-model.number="energyDraft.hot_water.heat_pump_cop" type="number" min="1.2" max="6" step="0.1" class="input input-sm" />
                    </label>
                  </template>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Investition (€, optional)</span>
                    <input v-model.number="energyDraft.hot_water.investment_eur" type="number" min="0" max="50000" step="50" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Reihenfolge des PV-Überschusses</span>
                    <select v-model="energyDraft.hot_water.priority" class="select input-sm">
                      <option value="battery_first">Haus → Batterie → Warmwasser → Einspeisung</option>
                      <option value="hot_water_first">Haus → Warmwasser → Batterie → Einspeisung</option>
                    </select>
                  </label>
                </div>
              </div>

              <p v-if="hotWaterDemand > 0" class="mt-2 rounded-lg border border-line bg-raised/30 px-2 py-1.5 text-[10px] leading-relaxed text-muted">
                Rechenwert: <b class="text-ink">{{ formatKwh(hotWaterDemand, 0) }} Wärme/Jahr</b>
                für {{ energyDraft.hot_water.persons || energyDraft.household.persons }} Personen.
                <template v-if="energyDraft.hot_water.solar_thermal_enabled">
                  Solarthermie, PV-Anteil, Kessel-Ersparnis und der Sommer-Anteil stehen im Ergebnis.
                </template>
                <template v-else>
                  Der PV-Anteil, die Kessel-Ersparnis und der Sommer-Anteil stehen im Ergebnis.
                </template>
              </p>
              <p v-else class="mt-2 text-[10px] leading-relaxed text-faint">
                Ohne Warmwasser-Angabe rechnen wir wie bisher nur Strom. Wähle einen Brennstoff
                und ein PV-Gerät, um die Warmwasser-Nutzung zu sehen.
              </p>
            </div>

            <!-- Weitere Verbraucher -->
            <details class="rounded-2xl border border-line bg-card p-3">
              <summary class="cursor-pointer text-[11.5px] font-semibold text-ink">
                Weitere Verbraucher (optional): Pool, Wärmepumpe, Sauna, Solarium, Server
              </summary>
              <p class="mt-1 text-[10px] leading-relaxed text-faint">
                Nur eintragen, wenn du den Jahresverbrauch grob kennst. Diese Lasten werden
                zusätzlich zum Haushalt gerechnet. Die Jahreswerte sind Annahmen – bitte anpassen.
              </p>
              <div class="mt-2 flex flex-wrap gap-1.5">
                <button
                  v-for="preset in OTHER_LOAD_PRESETS"
                  :key="preset.kind"
                  type="button"
                  class="btn-secondary btn-xs"
                  :disabled="energyDraft.other_loads.some((item) => item.kind === preset.kind)
                    || (preset.kind === 'hot_water_heat_pump' && hotWaterHeatPumpSelected)"
                  @click="addOtherLoad(preset)"
                >
                  <AppIcon name="plus" :size="12" />
                  {{ preset.label }}
                </button>
              </div>
              <p v-if="hotWaterHeatPumpSelected" class="mt-2 rounded-lg border border-line bg-card/60 px-2 py-1.5 text-[9.5px] leading-relaxed text-muted">
                Die Warmwasser-Wärmepumpe ist im Abschnitt Warmwasser schon als Wärmequelle
                oder Gerät angegeben. Trage sie hier nicht noch einmal ein – sonst zählt der
                Strom doppelt.
              </p>
              <p v-else-if="otherLoadDoubleCount" class="mt-2 rounded-lg border border-line bg-card/60 px-2 py-1.5 text-[9.5px] leading-relaxed text-muted">
                Die Warmwasser-Wärmepumpe ist bereits im Warmwasser-Abschnitt angegeben. Der
                Eintrag hier zählt deshalb nicht zusätzlich.
              </p>
              <div v-if="energyDraft.other_loads.length" class="mt-2 space-y-2">
                <div v-for="(load, index) in energyDraft.other_loads" :key="`${load.kind}-${index}`" class="flex flex-wrap items-end gap-2 rounded-lg border border-line bg-raised/30 p-2">
                  <div class="min-w-[120px]">
                    <p class="text-[10.5px] font-semibold text-ink">{{ OTHER_LOAD_LABELS[load.kind] || 'Verbraucher' }}</p>
                    <p class="text-[9px] text-faint">Jahresverbrauch · Annahme – bitte anpassen</p>
                    <p v-if="load.kind === 'hot_water_heat_pump' && hotWaterHeatPumpSelected" class="text-[9px] font-semibold text-amber-700 dark:text-amber-300">
                      Zählt nicht doppelt – WW-Wärmepumpe ist schon im Warmwasser-Abschnitt.
                    </p>
                  </div>
                  <label class="block w-36">
                    <input v-model.number="load.annual_kwh" type="number" min="0" max="20000" step="50" class="input input-sm" :aria-label="`Jahresverbrauch ${OTHER_LOAD_LABELS[load.kind] || 'Verbraucher'}`" />
                  </label>
                  <span class="pb-1 text-[10px] text-faint">kWh/Jahr</span>
                  <button type="button" class="icon-btn ml-auto h-7 w-7 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30" :aria-label="`${OTHER_LOAD_LABELS[load.kind] || 'Verbraucher'} entfernen`" @click="removeOtherLoad(index)">
                    <AppIcon name="trash" :size="13" />
                  </button>
                </div>
              </div>
            </details>

            <!-- Bestehende PV-Anlage -->
            <div class="rounded-2xl border border-line bg-card p-3">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p class="text-[12px] font-semibold text-ink">Bestehende PV-Anlage (optional)</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Hast du schon eine PV-Anlage? Viele Anlagen sind 20–25 Jahre alt und ihre
                    Förderung läuft aus. Wir vergleichen Weiterbetreiben, Erweitern und Erneuern.
                  </p>
                </div>
                <div class="segmented" role="group" aria-label="Bestehende PV-Anlage">
                  <button type="button" :aria-pressed="!existingPv.present" @click="setExistingPvPresent(false)">Nein</button>
                  <button type="button" :aria-pressed="existingPv.present" @click="setExistingPvPresent(true)">Ja</button>
                </div>
              </div>

              <div v-if="existingPv.present" class="mt-3 flex flex-wrap items-center gap-2">
                <span class="text-[10.5px] font-semibold text-ink">Art der Anlage</span>
                <div class="segmented" role="group" aria-label="Art der bestehenden Anlage">
                  <button type="button" :aria-pressed="existingPv.kind !== 'balcony'" @click="setExistingPvKind('roof')">Dachanlage</button>
                  <button type="button" :aria-pressed="existingPv.kind === 'balcony'" @click="setExistingPvKind('balcony')">Balkonkraftwerk</button>
                </div>
              </div>

              <div v-if="existingPv.present && existingPv.kind === 'balcony'" class="mt-3 space-y-2">
                <div class="flex flex-wrap gap-1.5">
                  <button
                    v-for="preset in BALCONY_PRESETS"
                    :key="preset.key"
                    type="button"
                    class="rounded-full border px-2.5 py-1 text-[10.5px] font-semibold transition"
                    :class="balconyPresetActive(preset)
                      ? 'border-accent-500 bg-accent-50 text-accent-800 dark:bg-accent-950/40 dark:text-accent-200'
                      : 'border-line bg-raised/40 text-muted hover:text-ink'"
                    @click="applyBalconyPreset(preset)"
                  >
                    {{ preset.label }}
                  </button>
                </div>
                <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Modulleistung (kWp)</span>
                    <input v-model.number="energyDraft.existing_pv.kwp" type="number" min="0" max="10" step="0.1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Speicher (kWh, 0 = keiner)</span>
                    <input v-model.number="energyDraft.existing_pv.battery_kwh" type="number" min="0" max="30" step="0.5" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Ausrichtung (Azimut, °)</span>
                    <input v-model.number="energyDraft.existing_pv.azimuth" type="number" min="0" max="360" step="5" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">180 = Süd, 90 = Ost, 270 = West</span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Neigung (°)</span>
                    <input v-model.number="energyDraft.existing_pv.tilt" type="number" min="0" max="90" step="1" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">Am Geländer senkrecht = 90°</span>
                  </label>
                </div>
                <p class="rounded-lg border border-line bg-raised/30 px-2 py-1.5 text-[10px] leading-relaxed text-muted">
                  Das Balkonkraftwerk gibt höchstens <b class="text-ink">800 W</b> ins Hausnetz ab. Wir rechnen
                  stündlich, wie viel davon dein Haus selbst verbraucht (mit Speicher auch abends) und planen
                  die neue Anlage für den restlichen Bedarf. Eingespeister Überschuss bringt beim
                  Balkonkraftwerk normalerweise kein Geld und zählt nicht.
                </p>
              </div>

              <div v-if="existingPv.present && existingPv.kind !== 'balcony'" class="mt-3 space-y-2">
                <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Leistung (kWp)</span>
                    <input v-model.number="energyDraft.existing_pv.kwp" type="number" min="0" max="100" step="0.1" class="input input-sm" placeholder="z. B. 5" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Genehmigte Einspeiseleistung (kW, falls bekannt)</span>
                    <input v-model.number="energyDraft.existing_pv.approved_feed_in_kw" type="number" min="0" max="100" step="0.1" class="input input-sm" placeholder="leer = kWp als Annahme" />
                    <span class="mt-1 block text-[9px] text-faint">
                      Aktuell angenommen: {{ nf(existingPvApprovedFeedIn, 1) }} kW
                      <template v-if="existingPvApprovedAssumed"> (aus kWp – bitte beim Netzbetreiber nachfragen)</template>
                    </span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Baujahr der Anlage</span>
                    <input v-model.number="energyDraft.existing_pv.install_year" type="number" min="1980" max="2100" step="1" class="input input-sm" placeholder="z. B. 2003" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Ausrichtung (Azimut, °)</span>
                    <input v-model.number="energyDraft.existing_pv.azimuth" type="number" min="0" max="360" step="5" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">180 = Süd, 90 = Ost, 270 = West</span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Neigung (°)</span>
                    <input v-model.number="energyDraft.existing_pv.tilt" type="number" min="0" max="90" step="1" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">Standard 30°</span>
                  </label>
                </div>

                <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Modulfläche (m², optional)</span>
                    <input v-model.number="energyDraft.existing_pv.module_area_m2" type="number" min="0" max="1000" step="1" class="input input-sm" placeholder="leer = aus kWp geschätzt" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Wechselrichter (Baujahr / getauscht im Jahr)</span>
                    <input v-model.number="energyDraft.existing_pv.inverter_year" type="number" min="1980" max="2100" step="1" class="input input-sm" :placeholder="existingPv.install_year ? String(existingPv.install_year) : 'wie Anlagen-Baujahr'" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Alterung (%/Jahr)</span>
                    <input v-model.number="energyDraft.existing_pv.degradation_pct" type="number" min="0" max="5" step="0.1" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">Fachwert, Standard {{ EXISTING_PV_DEGRADATION_PCT_DEFAULT }} %/Jahr</span>
                  </label>
                </div>

                <div class="rounded-lg border border-line bg-raised/30 p-2">
                  <p class="text-[10.5px] font-semibold text-ink">Betriebsart</p>
                  <div class="segmented mt-2" role="group" aria-label="Betriebsart der Bestandsanlage">
                    <button type="button" :aria-pressed="existingPv.operation === 'surplus'" @click="setExistingPvOperation('surplus')">
                      Überschusseinspeisung (Eigenverbrauch)
                    </button>
                    <button type="button" :aria-pressed="existingPv.operation === 'full_feed'" @click="setExistingPvOperation('full_feed')">
                      Volleinspeisung
                    </button>
                  </div>

                  <div v-if="existingPv.operation === 'full_feed'" class="mt-2 space-y-2">
                    <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                      <label class="block">
                        <span class="label mb-1 text-[10px]">Erlös der Volleinspeisung</span>
                        <input
                          v-model.number="energyDraft.existing_pv[existingPvRevenueField]"
                          type="number"
                          min="0"
                          :max="existingPvRevenueMeta.max"
                          :step="existingPvRevenueMeta.step"
                          class="input input-sm"
                          :placeholder="existingPv.feed_in_revenue_unit === 'eur_year' ? 'z. B. 400' : 'z. B. 8'"
                        />
                        <span class="mt-1 block text-[9px] text-faint">Annahme – bitte aus dem Vertrag übernehmen</span>
                      </label>
                      <label class="block">
                        <span class="label mb-1 text-[10px]">Einheit des Erlöses</span>
                        <div class="segmented" role="group" aria-label="Einheit des Volleinspeise-Erlöses">
                          <button type="button" :aria-pressed="existingPv.feed_in_revenue_unit === 'ct_kwh'" @click="setExistingPvRevenueUnit('ct_kwh')">ct/kWh</button>
                          <button type="button" :aria-pressed="existingPv.feed_in_revenue_unit === 'eur_year'" @click="setExistingPvRevenueUnit('eur_year')">€ pro Jahr</button>
                        </div>
                      </label>
                      <label class="block">
                        <span class="label mb-1 text-[10px]">Gilt noch bis (Jahr, optional)</span>
                        <input v-model.number="energyDraft.existing_pv.feed_in_until_year" type="number" min="1980" max="2100" step="1" class="input input-sm" placeholder="leer = unbefristet/aktuell" />
                      </label>
                    </div>
                    <p class="text-[9.5px] leading-relaxed text-faint">
                      Bei Volleinspeisung zählt der Strom <b>nicht</b> als Eigenverbrauch. Der Erlös
                      wird als Einnahme der Altanlage gerechnet – ein eigenes Zählerkonzept
                      modellieren wir nicht. Nach „gilt noch bis“ gilt die Standard-Einspeisevergütung
                      des Landes.
                    </p>
                  </div>
                  <p v-else class="mt-2 text-[9.5px] leading-relaxed text-faint">
                    Die Altanlage nutzt ihren Strom zuerst selbst; der Überschuss wird eingespeist.
                  </p>
                </div>

                <p class="rounded-lg border border-line bg-raised/30 px-2 py-1.5 text-[10px] leading-relaxed text-muted">
                  Alter: <b class="text-ink">{{ existingPvAge }} Jahre</b>
                  · Wechselrichter: <b class="text-ink">{{ existingPvInverterAge }} Jahre</b>
                  · Modulfläche: <b class="text-ink">{{ nf(existingPvArea, 1) }} m²</b>
                  <span v-if="!(Number(existingPv.module_area_m2) > 0)"> (aus kWp geschätzt)</span>
                  · auf der gleichen Fläche heute ca.
                  <b class="text-ink">{{ nf(existingPvSameAreaKwp, 1) }} kWp</b> statt
                  {{ nf(existingPv.kwp, 1) }} kWp.
                  <span v-if="existingPvInverterAge > 15">
                    Ein Wechselrichter-Tausch ist in den nächsten Jahren wahrscheinlich
                    (Annahme ca. {{ formatEur(Number(existingPv.kwp) * EXISTING_PV_INVERTER_COST_EUR_KWP) }}).
                  </span>
                  <span v-if="existingPv.operation === 'full_feed'">
                    Ein Umbau auf Eigenverbrauch kostet nach Annahme ca. {{ formatEur(EXISTING_PV_CONVERSION_COST_EUR) }}.
                  </span>
                </p>

                <p class="rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
                  <b>Mehr Leistung nur mit Zustimmung des Netzbetreibers:</b>
                  Eine Erweiterung oder neue, größere Anlage musst du vor dem Bau neu beantragen.
                  Ohne Genehmigung darfst du nicht mehr einspeisen als bisher genehmigt (bisher ca.
                  {{ nf(existingPvApprovedFeedIn, 1) }} kW).
                  Der Netzbetreiber kann eine Einspeisebegrenzung vorschreiben – dann wird der
                  Wechselrichter auf diese Leistung begrenzt.
                </p>
              </div>
            </div>

            <!-- Ziel -->
            <div class="rounded-2xl border border-line bg-card p-3">
              <p class="text-[12px] font-semibold text-ink">5. Was ist dir wichtig?</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Dein Ziel bestimmt, welche Variante wir dir zuerst zeigen. Du kannst unten trotzdem
                alle Varianten vergleichen.
              </p>
              <div class="mt-2 grid gap-2 sm:grid-cols-2">
                <button
                  v-for="key in GOAL_ORDER"
                  :key="key"
                  type="button"
                  class="rounded-xl border p-2.5 text-left transition"
                  :class="energyDraft.goal.primary === key
                    ? 'border-accent-500 bg-accent-50/60 ring-2 ring-accent-500/15 dark:bg-accent-900/15'
                    : 'border-line bg-raised/30 hover:border-faint/50'"
                  :aria-pressed="energyDraft.goal.primary === key"
                  @click="energyDraft.goal.primary = key"
                >
                  <span class="block text-[11.5px] font-semibold text-ink">{{ GOAL_LABELS[key] }}</span>
                  <span class="mt-0.5 block text-[9.5px] leading-relaxed text-faint">
                    <template v-if="key === 'economics'">Möglichst günstig, gute Amortisation.</template>
                    <template v-else-if="key === 'self_consumption'">Möglichst viel Solarstrom selbst nutzen.</template>
                    <template v-else-if="key === 'autarky'">Möglichst unabhängig vom Netz.</template>
                    <template v-else>Ersatzstrom für die ganze Wohnung bei Netzausfall.</template>
                  </span>
                </button>
              </div>
              <div v-if="energyDraft.goal.primary === 'backup' || energyDraft.goal.backup_hours" class="mt-2 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-raised/30 px-2.5 py-2">
                <span class="text-[10.5px] font-semibold text-ink">Notstrom-Dauer:</span>
                <div class="segmented" role="group" aria-label="Notstromdauer">
                  <button type="button" :aria-pressed="Number(energyDraft.goal.backup_hours) === 12" @click="energyDraft.goal.backup_hours = 12">12 Stunden</button>
                  <button type="button" :aria-pressed="Number(energyDraft.goal.backup_hours) === 24" @click="energyDraft.goal.backup_hours = 24">24 Stunden</button>
                </div>
                <span class="text-[9.5px] leading-relaxed text-faint">
                  Ausgelegt auf einen mittleren Wintertag der ganzen Wohnung – keine USV-Garantie.
                </span>
              </div>
              <div class="mt-2 flex flex-wrap items-center gap-2 rounded-xl border border-line bg-raised/30 px-2.5 py-2">
                <span class="text-[10.5px] font-semibold text-ink">Akkusystem:</span>
                <div class="segmented" role="group" aria-label="Akkusystem">
                  <button type="button" :aria-pressed="(energyDraft.goal.battery_system || 'auto') === 'auto'" @click="energyDraft.goal.battery_system = 'auto'">Egal</button>
                  <button type="button" :aria-pressed="energyDraft.goal.battery_system === 'low_voltage'" @click="energyDraft.goal.battery_system = 'low_voltage'">Niedervolt</button>
                  <button type="button" :aria-pressed="energyDraft.goal.battery_system === 'high_voltage'" @click="energyDraft.goal.battery_system = 'high_voltage'">Hochvolt</button>
                </div>
                <span class="text-[9.5px] leading-relaxed text-faint">
                  <template v-if="energyDraft.goal.battery_system === 'low_voltage'">Empfohlen werden nur übliche Niedervolt-Größen: 10, 15, 30, 45 kWh (15-kWh-Blöcke).</template>
                  <template v-else-if="energyDraft.goal.battery_system === 'high_voltage'">Hochvolt-Speicher wachsen in 5-kWh-Modulen: 5, 10, 15 … 25, 30, 35 kWh.</template>
                  <template v-else>Empfohlen werden kaufbare Größen in 5-kWh-Stufen. Niedervolt (15-kWh-Blöcke) oder Hochvolt kannst du festlegen.</template>
                </span>
              </div>
              <div v-if="energyDraft.costs" class="mt-2 rounded-xl border border-line bg-raised/30 px-2.5 py-2">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="text-[10.5px] font-semibold text-ink">Kosten – wer baut?</span>
                  <div class="segmented" role="group" aria-label="Wer baut die Anlage">
                    <button type="button" :aria-pressed="energyDraft.costs.mode !== 'diy'" @click="energyDraft.costs.mode = 'installer'">Installateur komplett</button>
                    <button type="button" :aria-pressed="energyDraft.costs.mode === 'diy'" @click="energyDraft.costs.mode = 'diy'">Eigenleistung + Elektriker</button>
                  </div>
                </div>
                <div v-if="energyDraft.costs.mode === 'diy'" class="mt-2 grid gap-2 sm:grid-cols-3">
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Module (€/kWp)</span><input v-model.number="energyDraft.costs.diy_modules_eur_kwp" type="number" min="0" step="10" class="input input-sm" :placeholder="String(diyDefaults.diy_modules_eur_kwp)" /></label>
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Wechselrichter (€/kWp)</span><input v-model.number="energyDraft.costs.diy_inverter_eur_kwp" type="number" min="0" step="10" class="input input-sm" :placeholder="String(diyDefaults.diy_inverter_eur_kwp)" /></label>
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Unterkonstruktion (€/kWp)</span><input v-model.number="energyDraft.costs.diy_mounting_eur_kwp" type="number" min="0" step="5" class="input input-sm" :placeholder="String(diyDefaults.diy_mounting_eur_kwp)" /></label>
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Speicher (€/kWh)</span><input v-model.number="energyDraft.costs.diy_battery_eur_kwh" type="number" min="0" step="10" class="input input-sm" :placeholder="String(diyDefaults.diy_battery_eur_kwh)" /></label>
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Kabel & Kleinteile (€)</span><input v-model.number="energyDraft.costs.diy_cabling_eur" type="number" min="0" step="50" class="input input-sm" :placeholder="String(diyDefaults.diy_cabling_eur)" /></label>
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Elektriker, Zählerkasten, Anmeldung (€)</span><input v-model.number="energyDraft.costs.diy_electrician_eur" type="number" min="0" step="100" class="input input-sm" :placeholder="String(diyDefaults.diy_electrician_eur)" /></label>
                </div>
                <div v-else class="mt-2 grid gap-2 sm:grid-cols-3">
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">PV komplett (€/kWp)</span><input v-model.number="energyDraft.costs.installer_pv_eur_kwp" type="number" min="100" step="50" class="input input-sm" placeholder="Standard, sinkt mit Größe" /></label>
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Speicher (€/kWh)</span><input v-model.number="energyDraft.costs.installer_battery_eur_kwh" type="number" min="20" step="10" class="input input-sm" placeholder="Standard" /></label>
                  <label class="block"><span class="label mb-0.5 text-[9.5px]">Fixkosten (€)</span><input v-model.number="energyDraft.costs.installer_fixed_eur" type="number" min="0" step="100" class="input input-sm" placeholder="Standard" /></label>
                </div>
                <p class="mt-1.5 text-[10px] leading-relaxed text-muted">
                  <template v-if="costPreviewSize.valid">
                    Für die berechnete Empfehlung ({{ nf(costPreviewSize.kwp, 1) }} kWp + {{ nf(costPreviewSize.kwh, 0) }} kWh Speicher):
                    <b class="text-ink">ca. {{ formatEur(costPreview.total) }}</b>
                    ({{ nf(costPreview.pvRate, 0) }} €/kWp · {{ nf(costPreview.batteryRate, 0) }} €/kWh · {{ formatEur(costPreview.fixed) }} pauschal).
                  </template>
                  <template v-else>
                    Gerechnet wird mit {{ nf(costPreview.pvRate, 0) }} €/kWp<template v-if="energyDraft.costs.mode !== 'diy'"> (bei 5 kWp; größere Anlagen günstiger)</template>,
                    {{ nf(costPreview.batteryRate, 0) }} €/kWh Speicher und {{ formatEur(costPreview.fixed) }} pauschal.
                    Den Gesamtbetrag siehst du nach „Empfehlung berechnen“.
                  </template>
                  <template v-if="energyDraft.costs.mode === 'diy'">
                    Leere Felder = Marktpreise für Eigenbau{{ energyDraft.country === 'DE' ? ' ohne MwSt. (0 % für PV in Deutschland)' : ' inkl. 20 % USt' }}
                    (Module ca. 100 € je 450-Wp-Modul, Hybrid-WR, Schienen ~5,80 €/m + Haken) – mit deinen Angeboten überschreiben.
                    <button type="button" class="font-semibold text-accent-700 dark:text-accent-300" @click="resetDiyCosts">Vorgaben wiederherstellen</button>
                  </template>
                  <template v-else>Leer = Standardwert; der Preis je kWp sinkt bei größeren Anlagen, außer du trägst einen eigenen ein.</template>
                </p>
                <p class="mt-1 text-[10px] font-semibold text-amber-800 dark:text-amber-200">
                  Förderungen sind nicht berücksichtigt.
                  <span class="font-normal text-muted">Falls du eine bekommst, verkürzt sie die Amortisation.</span>
                </p>
              </div>
            </div>
          </div>

          <div class="space-y-3">
            <div class="rounded-2xl border border-accent-300 bg-accent-50/60 p-3 dark:border-accent-800/60 dark:bg-accent-900/15">
              <p class="section-eyebrow">Deine Angaben auf einen Blick</p>
              <p class="mt-1 text-[12px] leading-relaxed text-ink">
                Bedarf ca. <b>{{ formatKwh(demandSummary.total, 0) }}/Jahr</b>.
              </p>
              <ul class="mt-2 space-y-1 text-[10.5px] text-muted">
                <li>Haushalt: {{ formatKwh(demandSummary.household, 0) }}</li>
                <li v-if="demandSummary.ev > 0">E-Auto: {{ formatKwh(demandSummary.ev, 0) }}</li>
                <li v-if="demandSummary.heatPump > 0">Wärmepumpe: {{ formatKwh(demandSummary.heatPump, 0) }}</li>
                <li v-if="demandSummary.other > 0">Sonstiges: {{ formatKwh(demandSummary.other, 0) }}</li>
                <li v-if="demandSummary.hotWater > 0">Warmwasser: {{ formatKwh(demandSummary.hotWater, 0) }} Wärme</li>
                <li v-if="existingPv.present">
                  Bestand: {{ nf(existingPv.kwp, 1) }} kWp ({{ existingPv.operation === 'full_feed' ? 'Volleinspeisung' : 'Überschuss' }}, {{ existingPvAge }} Jahre)
                </li>
                <li v-if="mobilityPreview.active && mobilityPreview.fuel !== 'none'">
                  Treibstoff heute: {{ formatEur(mobilityPreview.fuelCost) }}/Jahr
                  ({{ nf(mobilityPreview.liters, 0) }} l {{ mobilityPreview.label }})
                </li>
              </ul>
              <p class="mt-2 text-[10px] leading-relaxed text-faint">
                Ziel: <b class="text-ink">{{ GOAL_LABELS[energyDraft.goal.primary] }}</b>.
                Land: {{ energyDraft.country === 'DE' ? 'Deutschland' : 'Österreich' }}.
              </p>
            </div>

            <div class="rounded-2xl border border-line bg-card p-3">
              <p class="text-[11px] font-semibold text-ink">{{ offGrid ? 'Inselanlage & Ersatzstrom' : 'Strompreis & Einspeisung' }}</p>
              <div class="segmented mt-2" role="group" aria-label="Netzanschluss">
                <button type="button" :aria-pressed="!offGrid" @click="setGridConnection('grid')">
                  Mit Netzanschluss
                </button>
                <button type="button" :aria-pressed="offGrid" @click="setGridConnection('off_grid')">
                  Insel (kein Netz)
                </button>
              </div>
              <p v-if="offGrid" class="mt-2 text-[10px] leading-relaxed text-faint">
                Ohne Netz gibt es keine Einspeisung: Was Haus, Akku und Warmwasser nicht
                aufnehmen, wird abgeregelt. Was PV und Akku nicht decken, rechnen wir als
                Ersatzstrom vom Generator. Trag dessen Kosten ein (Sprit + Wartung), oder 0,
                wenn du nur sehen willst, wie viel fehlt.
              </p>
              <p v-if="!offGrid" class="mt-2 text-[10px] leading-relaxed text-faint">
                Festpreis oder dynamischer Börsentarif. Beim dynamischen Tarif rechnen wir
                stündlich mit echten Day-Ahead-Preisen (Energy-Charts, Fallback aWATTar).
              </p>
              <div v-if="!offGrid" class="segmented mt-2" role="group" aria-label="Tarifart">
                <button
                  type="button"
                  :aria-pressed="energyDraft.tariff.type !== 'dynamic'"
                  @click="energyDraft.tariff.type = 'fixed'"
                >
                  Festpreis
                </button>
                <button
                  type="button"
                  :aria-pressed="energyDraft.tariff.type === 'dynamic'"
                  @click="energyDraft.tariff.type = 'dynamic'"
                >
                  Dynamisch (Börse)
                </button>
              </div>
              <div class="mt-2 space-y-2">
                <label v-if="energyDraft.tariff.type !== 'dynamic' || offGrid" class="block">
                  <span class="label mb-1 text-[10px]">{{ offGrid ? 'Ersatzstrom vom Generator (ct/kWh)' : 'Strompreis (ct/kWh)' }}</span>
                  <input v-model.number="energyDraft.tariff.retail_ct_kwh" type="number" :min="offGrid ? 0 : 5" max="80" step="0.1" class="input input-sm" />
                  <span v-if="offGrid" class="mt-1 block text-[9px] text-faint">
                    Richtwert Benzin-/Dieselgenerator: etwa 50–80 ct/kWh inkl. Wartung.
                  </span>
                </label>
                <div v-else class="space-y-2 rounded-lg border border-accent-200 bg-accent-50/40 p-2 dark:border-accent-900/50 dark:bg-accent-950/10">
                  <p class="text-[10px] leading-relaxed text-muted">
                    Endpreis je Stunde = (Börsenpreis + Aufschlag) × (1 + MwSt) + Netz/Abgaben.
                    Negative Börsenpreise sind erlaubt.
                  </p>
                  <div class="grid gap-2 sm:grid-cols-2">
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Anbieter-Aufschlag (ct/kWh, netto)</span>
                      <input v-model.number="energyDraft.tariff.dynamic_markup_ct_kwh" type="number" min="0" max="20" step="0.1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">MwSt. (%)</span>
                      <input v-model.number="energyDraft.tariff.dynamic_vat_pct" type="number" min="0" max="30" step="0.1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Netz + Abgaben (ct/kWh, brutto)</span>
                      <input v-model.number="energyDraft.tariff.dynamic_grid_fees_ct_kwh" type="number" min="0" max="50" step="0.1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Grundgebühr (€/Monat)</span>
                      <input v-model.number="energyDraft.tariff.dynamic_base_fee_eur_month" type="number" min="0" max="100" step="0.5" class="input input-sm" />
                    </label>
                  </div>
                  <p class="text-[9px] leading-relaxed text-faint">
                    Aufschlag, Netzanteil und Grundgebühr sind Annahmen (Stand 2026) – bitte
                    an deinen Tarif anpassen.
                  </p>
                </div>
                <label v-if="!offGrid" class="block">
                  <span class="label mb-1 text-[10px]">
                    {{ energyDraft.tariff.type === 'dynamic' ? 'Feste Einspeisevergütung (ct/kWh)' : 'Einspeisevergütung (ct/kWh)' }}
                  </span>
                  <input v-model.number="energyDraft.tariff.feed_in_ct_kwh" type="number" min="0" max="40" step="0.1" class="input input-sm" />
                  <span v-if="energyDraft.tariff.type === 'dynamic'" class="mt-1 block text-[9px] text-faint">
                    Gilt, wenn die Einspeisung fest vergütet wird (z. B. EEG). Bei Markteinspeisung
                    zählt der Börsenpreis abzüglich Abschlag.
                  </span>
                </label>
                <label v-if="energyDraft.tariff.type === 'dynamic'" class="block">
                  <span class="label mb-1 text-[10px]">Abschlag Markteinspeisung (ct/kWh)</span>
                  <input v-model.number="energyDraft.tariff.feed_in_deduction_ct_kwh" type="number" min="0" max="20" step="0.1" class="input input-sm" />
                </label>
                <label v-if="energyDraft.tariff.type === 'dynamic'" class="flex items-start gap-2">
                  <input v-model="energyDraft.tariff.feed_in_allow_negative" type="checkbox" class="mt-0.5" />
                  <span class="text-[10px] leading-relaxed text-muted">
                    Negative Börsenpreise auch bei der Einspeisung weitergeben (sonst mindestens 0 ct).
                  </span>
                </label>
                <label v-if="!offGrid" class="block">
                  <span class="label mb-1 text-[10px]">Einspeisebegrenzung (kW, optional)</span>
                  <input v-model.number="energyDraft.feed_in_limit_kw" type="number" min="0" max="100" step="0.1" class="input input-sm" placeholder="leer = keine Begrenzung" />
                  <span class="mt-1 block text-[9px] text-faint">
                    Vorgabe des Netzbetreibers: Die Einspeisung wird je Stunde begrenzt; Überschuss
                    wird abgeregelt, wenn Speicher oder Warmwasser ihn nicht aufnehmen.
                  </span>
                </label>
                <button
                  v-if="existingPv.present && !offGrid"
                  type="button"
                  class="btn-ghost btn-xs text-left"
                  @click="useApprovedFeedInLimit"
                >
                  Wie bisher genehmigt begrenzen ({{ nf(existingPvApprovedFeedIn, 1) }} kW)
                </button>
                <details v-if="energyDraft.tariff.type === 'dynamic'" class="rounded-lg border border-line bg-raised/30 p-2">
                  <summary class="cursor-pointer text-[10px] font-semibold text-muted">
                    Preisoptimierung: Verschleiß, Wirkungsgrad, Vorausschau
                  </summary>
                  <div class="mt-2 grid gap-2 sm:grid-cols-2">
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Akku-Verschleiß (ct/kWh)</span>
                      <input v-model.number="energyDraft.price_strategy.battery_wear_ct_kwh" type="number" min="0" max="20" step="0.5" class="input input-sm" />
                      <span class="mt-1 block text-[9px] text-faint">nur für aus dem Netz geladene kWh, Annahme</span>
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Wirkungsgrad hin+zurück (%)</span>
                      <input
                        :value="Math.round((energyDraft.price_strategy.roundtrip_efficiency || 0.9) * 100)"
                        type="number"
                        min="50"
                        max="100"
                        step="1"
                        class="input input-sm"
                        @input="energyDraft.price_strategy.roundtrip_efficiency = Math.max(0.5, Math.min(1, Number($event.target.value) / 100))"
                      />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Vorausschau (Stunden)</span>
                      <input v-model.number="energyDraft.price_strategy.horizon_hours" type="number" min="12" max="48" step="1" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-1 text-[10px]">Max. Netzladeleistung (kW, optional)</span>
                      <input v-model.number="energyDraft.price_strategy.charge_power_kw" type="number" min="0" max="30" step="0.1" class="input input-sm" placeholder="leer = Akku-Ladeleistung" />
                    </label>
                  </div>
                  <p class="mt-1 text-[9px] leading-relaxed text-faint">
                    Standard: 3 ct/kWh Verschleiß, 90 % Wirkungsgrad, 36 h Vorausschau. Die
                    Day-Ahead-Preise für morgen sind bekannt; PV kommt aus dem Profil.
                  </p>
                </details>
                <button type="button" class="btn-ghost btn-xs" @click="showTariffHelp = !showTariffHelp">
                  {{ showTariffHelp ? 'Weniger anzeigen' : 'Weitere Tarif-Annahmen' }}
                </button>
                <div v-if="showTariffHelp" class="space-y-2 rounded-lg border border-line bg-raised/30 p-2">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Strompreis-Steigerung (%/Jahr)</span>
                    <input v-model.number="energyDraft.tariff.price_escalation_pct" type="number" min="-2" max="8" step="0.1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Einspeise-Steigerung (%/Jahr)</span>
                    <input v-model.number="energyDraft.tariff.feed_in_escalation_pct" type="number" min="-2" max="4" step="0.1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Kraftstoffpreis-Steigerung (%/Jahr)</span>
                    <input v-model.number="energyDraft.tariff.fuel_price_escalation_pct" type="number" min="-2" max="10" step="0.1" class="input input-sm" />
                    <span class="mt-1 block text-[9px] text-faint">eigene Annahme für Treibstoff und Brennstoffe, Standard 2 %/a</span>
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Einspeiseart</span>
                    <select v-model="energyDraft.tariff.feed_in_type" class="select input-sm">
                      <option value="fixed">Fest vergütet</option>
                      <option value="market">Marktgekoppelt (Börse − Abschlag)</option>
                      <option value="eeg">EEG-Einspeisevergütung</option>
                      <option value="none">Keine Einspeisevergütung</option>
                    </select>
                  </label>
                  <p class="text-[9.5px] leading-relaxed text-faint">
                    Preise 2026. Förderungen und Steuern sind nicht garantiert; die App zeigt
                    nur eine Schätzung.
                  </p>
                </div>
              </div>
            </div>

            <details class="rounded-2xl border border-line bg-card p-3">
              <summary class="cursor-pointer text-[11px] font-semibold text-ink">Warum fragt die App das?</summary>
              <div class="mt-2 space-y-2 text-[10px] leading-relaxed text-muted">
                <p>
                  <b class="text-ink">Haushalt:</b> Ein 4-Personen-Haushalt braucht im Einfamilienhaus
                  typisch 4.000 kWh/Jahr. Deine Rechnung ist genauer.
                </p>
                <p>
                  <b class="text-ink">E-Auto:</b> 12.000 km × 18 kWh/100 km sind rund 2.400 kWh
                  inklusive Ladeverlusten. Nur der zu Hause geladene Anteil zählt.
                </p>
                <p>
                  <b class="text-ink">Wärmepumpe:</b> Wir verteilen den Wärmebedarf auf die
                  Außentemperaturen und kalibrieren den COP auf deine JAZ. Die Werte sind
                  Bandbreiten aus der Vorplanung, keine Normwerte.
                </p>
                <p>
                  <b class="text-ink">Warmwasser:</b> Der PV-Überschuss lädt zuerst den
                  Warmwasserspeicher (oder die Batterie, je nach Reihenfolge). Was nicht reicht,
                  liefert der bisherige Kessel. Deshalb ist die Kessel-Laufzeit im Sommer oft
                  deutlich geringer als im Winter.
                </p>
                <p>
                  <b class="text-ink">Treibstoff:</b> Die Ersparnis rechnet Diesel/Benzin gegen
                  den Ladestrom. Sie erscheint getrennt in Sicht (b), damit die PV-Anlage allein
                  nicht schöngerechnet wird.
                </p>
                <p>
                  <b class="text-ink">Ziel:</b> „Wirtschaftlich“ maximiert den Kapitalwert,
                  „Unabhängig“ die Autarkie, „Eigenverbrauch“ die selbst genutzte Menge.
                  „Notstrom“ ist eine Zusatzanforderung an die ganze Wohnung.
                </p>
              </div>
            </details>
          </div>
        </div>

        <p v-if="demandErrors.length" class="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
          {{ demandErrors[0] }}
        </p>

        <!-- Kurzempfehlung direkt nach der Bedarfseingabe -->
        <div class="rounded-2xl border border-accent-300 bg-gradient-to-br from-accent-50/80 to-card p-4 dark:border-accent-800/60 dark:from-accent-900/20" data-testid="step1-recommendation">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div class="min-w-0">
              <p class="section-eyebrow">Was heißt das für deine Anlage?</p>
              <template v-if="step1Result?.recommendation && !step1RecoStale">
                <h4 class="mt-1 text-lg font-bold text-ink">
                  ca. {{ fmt(step1Result.recommendation.pv_kwp?.base, 1) }} kWp PV
                  · {{ fmt(step1Result.recommendation.battery_kwh?.base, 1) }} kWh Speicher
                </h4>
                <p class="mt-1 text-[12px] leading-relaxed text-muted">
                  {{ step1Result.recommendation.label }}<template v-if="step1Result.recommendation.autarky?.base != null">
                    · Autarkie ca. {{ Math.round(step1Result.recommendation.autarky.base * 100) }} %</template>.
                  {{ step1Result.recommendation.reason }}
                </p>
                <p v-if="step1Result.recommendation.existing_pv_text" class="mt-1 rounded-lg border border-line bg-card/70 px-2 py-1.5 text-[11px] leading-relaxed text-ink">
                  {{ step1Result.recommendation.existing_pv_text }}
                </p>
                <p class="mt-1 text-[11px] leading-relaxed text-faint">
                  Gerechnet ohne Begrenzung durch das Dach (Annahme Süd, 35°).
                  <template v-if="step1Result.inputs?.planned_kwp > 0">
                    Auf deinem bisher geplanten Dach liegen {{ fmt(step1Result.inputs.planned_kwp, 1) }} kWp<template v-if="step1Result.inputs.planned_kwp < (step1Result.recommendation.pv_kwp?.base || 0) - 0.3"> – für die Empfehlung brauchst du mehr Module bzw. Dachfläche</template>.
                  </template>
                  <template v-else> Wie viel wirklich aufs Dach passt, siehst du nach den Schritten 2–5.</template>
                  Den genauen Vergleich mit deinem Dach zeigt Schritt 7.
                </p>
                <p v-if="step1InverterHint" class="mt-2 flex flex-wrap items-center gap-1.5 rounded-lg border border-line bg-card/70 px-2 py-1.5 text-[11px] leading-relaxed text-ink">
                  <AppIcon name="bolt" :size="13" class="shrink-0 text-accent-600 dark:text-accent-300" />
                  <span>
                    {{ step1InverterHint.text }} Das ist nur ein Hinweis – die Auswahl bleibt bei dir.
                    <button type="button" class="font-semibold text-accent-700 underline decoration-dotted underline-offset-2 hover:text-accent-800 dark:text-accent-300" @click="openInverterStepFromHint">
                      Zu Schritt 4 (Wechselrichter)
                    </button>
                  </span>
                </p>
              </template>
              <p v-else-if="step1Loading" class="mt-1 text-[12px] text-muted">Jahressimulation läuft… (dauert ein paar Sekunden)</p>
              <p v-else-if="step1Error" class="mt-1 text-[12px] text-red-700 dark:text-red-300">{{ step1Error }}</p>
              <p v-else class="mt-1 text-[12px] leading-relaxed text-muted">
                Aus deinem Bedarf rechnen wir ein ganzes Jahr Stunde für Stunde durch und
                empfehlen eine Anlagengröße und einen Speicher.
                <template v-if="step1Result && step1RecoStale"> Deine Angaben haben sich geändert – bitte neu berechnen.</template>
              </p>
            </div>
            <div class="flex shrink-0 flex-wrap gap-2">
              <button
                v-if="step1Result?.recommendation && !step1RecoStale"
                type="button"
                class="btn-primary btn-sm"
                :disabled="applyingVariant"
                :title="step1Applied ? 'Dieser Vorschlag ist schon als Ziel übernommen.' : 'PV-Größe und Akku als Ziel für die Planung übernehmen.'"
                @click="applyStep1Suggestion"
              >
                <AppIcon v-if="applyingVariant" name="refresh" :size="13" class="animate-spin" />
                <AppIcon v-else-if="step1Applied" name="check" :size="13" />
                {{ step1Applied ? 'Vorschlag übernommen' : 'Diesen Vorschlag übernehmen' }}
              </button>
              <button
                type="button"
                class="btn-primary btn-sm"
                :disabled="step1Loading || demandErrors.length > 0"
                @click="loadStep1Recommendation"
              >
                {{ step1Result && !step1RecoStale ? 'Neu berechnen' : 'Empfehlung berechnen' }}
              </button>
              <button type="button" class="btn-secondary btn-sm" @click="openStep(7)">
                Details &amp; Vergleich (Schritt 7)
              </button>
            </div>
          </div>
        </div>
      </section>

      <!-- Schritt 2: Haus -->
      <section v-else-if="step === 2" class="space-y-3">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-ink">Dein Haus aus OpenStreetMap</h3>
            <p class="help mt-0.5">
              Schieb die Karte zu deinem Haus, lade die Gebäude rund um die Kartenmitte und tippe dein eigenes Haus an. Ohne Netz kannst du
              stattdessen ein Rechteck zeichnen.
            </p>
          </div>
          <div class="flex flex-wrap items-end gap-2">
            <label class="block">
              <span class="label mb-1 text-[10px]">Umkreis (m)</span>
              <input v-model.number="radius" type="number" min="10" max="300" step="10" class="input input-sm w-24" />
            </label>
            <button
              type="button"
              :class="osmLoaded && !osmLoading ? 'btn-secondary btn-sm' : 'btn-primary btn-sm'"
              :disabled="osmLoading"
              :title="osmLoaded ? 'Gebäude sind geladen. Erneut klicken lädt rund um die aktuelle Kartenmitte neu.' : undefined"
              @click="loadOsm"
            >
              <AppIcon v-if="osmLoading" name="refresh" :size="14" class="animate-spin" />
              <AppIcon v-else-if="osmLoaded" name="check" :size="14" />
              <AppIcon v-else name="map-pin" :size="14" />
              {{ osmLoading ? 'Lädt…' : osmLoaded ? 'Gebäude geladen – neu laden' : 'Gebäude aus OpenStreetMap laden' }}
            </button>
          </div>
        </div>
        <div class="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-2 text-[11px] leading-relaxed text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
          <AppIcon name="info" :size="14" class="mt-0.5 shrink-0" />
          <span>
            „Gebäude aus OpenStreetMap laden“ sendet die Koordinaten deines Standorts an
            OpenStreetMap (Overpass). Es wird nichts gespeichert, solange du nicht selbst speicherst.
          </span>
        </div>
        <p v-if="osmError" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11.5px] text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
          {{ osmError }} Du kannst unten trotzdem ein Rechteck verwenden.
        </p>

        <div class="grid gap-3 xl:grid-cols-[minmax(0,1fr)_310px]">
          <div>
            <PlannerMap
              ref="ownMapRef"
              :site="site"
              mode="own"
              :buildings="mapBuildings"
              :trees="showOsmTrees ? mapTrees : []"
              :woods="mapWoods"
              :own-polygon="ownPolygon"
              :fallback-polygon="fallbackPolygon"
              :fallback-center="{ lat: fallback.lat, lon: fallback.lon }"
              :fallback-enabled="fallbackEnabled"
              :selected-osm-id="selectedOwnId"
              :fit-token="mapFitToken"
              @select-own="selectOwn"
              @fallback-center="updateFallbackCenter"
            />
            <p v-if="osmCenterNote" class="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">{{ osmCenterNote }}</p>
            <div class="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[10px] text-faint">
              <span>Kartendaten: OpenStreetMap-Mitwirkende (ODbL)</span>
              <span>{{ osm.attribution || '© OpenStreetMap-Mitwirkende (ODbL)' }}</span>
            </div>
          </div>

          <div class="space-y-3">
            <div class="rounded-xl border border-line bg-card p-3">
              <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Dein Haus</p>
              <p v-if="planner.own_building.polygon" class="mt-1 text-[12px] leading-relaxed text-ink">
                <span class="font-semibold text-accent-700 dark:text-accent-300">Markiert.</span>
                {{ planner.own_building.osm_id ? 'Aus OpenStreetMap gewählt.' : 'Als Rechteck gezeichnet.' }}
              </p>
              <p v-else class="mt-1 text-[12px] leading-relaxed text-muted">
                Noch kein Haus gewählt. Tippe ein Gebäude auf der Karte an oder zeichne ein Rechteck.
              </p>
              <p v-if="ownDims" class="mt-2 text-[12px] leading-relaxed text-ink">
                Grundfläche ca. <span class="font-semibold tabular-nums">{{ fmt(ownDims.length) }} × {{ fmt(ownDims.width) }} m</span>
                · <span class="tabular-nums">{{ Math.round(ownDims.area) }} m²</span>
              </p>
              <p v-if="ownDims && planner.own_building.osm_id" class="mt-1 text-[10.5px] leading-relaxed text-faint">
                Die Maße kommen direkt aus dem Gebäudeumriss in OpenStreetMap und werden so übernommen – du musst nichts einstellen.
                Höhe, Dachform und Neigung legst du im nächsten Schritt fest.
              </p>
              <div v-if="planner.own_building.polygon" class="mt-2 flex flex-wrap gap-1.5">
                <span class="chip">{{ planner.own_building.osm_id || 'Rechteck' }}</span>
                <span class="chip">{{ planner.surfaces.filter((surface) => surface.kind === 'roof').length }} Dachflächen</span>
              </div>
            </div>

            <label class="flex items-start gap-2 rounded-xl border border-line bg-card p-3 text-[11.5px] text-ink">
              <input v-model="showOsmTrees" type="checkbox" class="mt-0.5 h-3.5 w-3.5 rounded accent-accent-600" />
              <span>
                Bäume aus OpenStreetMap anzeigen
                <span class="mt-0.5 block text-[10.5px] text-faint">
                  Die grünen Punkte sind von Freiwilligen eingetragene Bäume – manche gibt es nicht mehr. Sie zählen nur,
                  wenn du sie in Schritt 6 als Nachbarn auswählst.
                </span>
              </span>
            </label>

            <details class="rounded-xl border border-line bg-card p-3" :open="!planner.own_building.osm_id">
              <summary class="cursor-pointer text-[11px] font-semibold uppercase tracking-wide text-muted">
                Ohne OSM: Rechteck {{ planner.own_building.osm_id ? '(nur nötig, wenn dein Haus nicht in der Karte ist)' : '' }}
              </summary>
              <div class="mt-2 flex items-center justify-between gap-2">
                <p class="text-[10.5px] text-faint">Ersetzt das gewählte Haus durch ein Rechteck.</p>
                <button type="button" class="btn-secondary btn-xs" @click="useFallback">
                  <AppIcon name="plus" :size="12" />
                  Rechteck verwenden
                </button>
              </div>
              <p class="mt-1 text-[10.5px] leading-relaxed text-faint">
                Mittelpunkt auf der Karte ziehen, Länge, Breite und Drehung mit den Reglern einstellen.
              </p>
              <div class="mt-2 space-y-2">
                <label class="block">
                  <span class="flex justify-between text-[10.5px] font-semibold text-muted">
                    <span>Länge</span><span class="tabular-nums text-ink">{{ fmt(fallback.length) }} m</span>
                  </span>
                  <input v-model.number="fallback.length" type="range" min="3" max="30" step="0.5" class="range mt-1" aria-label="Länge des Hauses" />
                </label>
                <label class="block">
                  <span class="flex justify-between text-[10.5px] font-semibold text-muted">
                    <span>Breite</span><span class="tabular-nums text-ink">{{ fmt(fallback.width) }} m</span>
                  </span>
                  <input v-model.number="fallback.width" type="range" min="3" max="25" step="0.5" class="range mt-1" aria-label="Breite des Hauses" />
                </label>
                <label class="block">
                  <span class="flex justify-between text-[10.5px] font-semibold text-muted">
                    <span>Drehung</span><span class="tabular-nums text-ink">{{ Math.round(fallback.bearing) }}°</span>
                  </span>
                  <input v-model.number="fallback.bearing" type="range" min="0" max="180" step="1" class="range mt-1" aria-label="Drehung des Hauses" />
                </label>
              </div>
            </details>

            <div class="rounded-xl border border-line bg-raised/50 p-3 text-[10.5px] leading-relaxed text-faint">
              <p class="flex gap-2">
                <AppIcon name="info" :size="13" class="mt-0.5 shrink-0" />
                <span>Antippen mit Maus oder Finger. Ziehen und Zoomen funktioniert wie gewohnt.</span>
              </p>
            </div>
          </div>
        </div>
      </section>

      <!-- Schritt 3: Dach -->
      <section v-else-if="step === 3" class="space-y-4">
        <div>
          <h3 class="text-sm font-semibold text-ink">Dachform und Firstrichtung</h3>
          <p class="help mt-0.5">
            Wähle die Form, die zu deinem Haus passt. Die Firstrichtung schlagen wir aus der längsten
            Grundrissseite vor – du kannst sie jederzeit drehen.
          </p>
        </div>

        <div v-if="roofDecomposition && roofDecomposition.parts.length" class="rounded-xl border border-sky-200 bg-sky-50/70 p-3 text-[11.5px] leading-relaxed text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-100">
          <p class="font-semibold">
            Dein Haus ist {{ roofSuggestionLabel }} – wir haben es in {{ roofDecomposition.parts.length }} Dachteile zerlegt.
          </p>
          <p class="mt-1">
            Jedes Teil bekommt seine eigene Firstrichtung und Neigung. So liegen keine Module neben dem Dach.
            Firstenden, die an ein anderes Teil stoßen, werden als Kehle erkannt und ausgespart.
          </p>
          <p class="mt-1 font-semibold">
            Erst übernehmen, dann kannst du jedem Teil eine eigene Dachform geben (z. B. Walmdach + Satteldach).
          </p>
          <svg v-if="roofSuggestionPreview" :viewBox="roofSuggestionPreview.viewBox" class="mt-2 h-24 w-full rounded-lg bg-white/60 dark:bg-slate-900/30" role="img" aria-label="Vorschlag für die Dachteile">
            <polygon
              v-for="part in roofSuggestionPreview.parts"
              :key="`suggest-${part.id}`"
              :points="part.points"
              :fill="part.color"
              fill-opacity="0.35"
              :stroke="part.color"
              stroke-width="1.2"
            />
            <g v-if="roofSuggestionPreview.north" aria-hidden="true">
              <line
                :x1="roofSuggestionPreview.north.line.x1"
                :y1="roofSuggestionPreview.north.line.y1"
                :x2="roofSuggestionPreview.north.line.x2"
                :y2="roofSuggestionPreview.north.line.y2"
                stroke="#0f172a"
                stroke-width="1.4"
                class="dark:stroke-slate-100"
              />
              <polygon :points="roofSuggestionPreview.north.arrow" fill="#0f172a" class="dark:fill-slate-100" />
              <text :x="roofSuggestionPreview.north.text.x" :y="roofSuggestionPreview.north.text.y" text-anchor="middle" class="fill-ink text-[10px] font-semibold">N</text>
            </g>
          </svg>
          <div class="mt-2 flex flex-wrap gap-1.5">
            <button type="button" class="btn-primary btn-xs" @click="applyRoofPartsSuggestion">
              Übernehmen
            </button>
            <button type="button" class="btn-secondary btn-xs" @click="treatAsSingleRoof">
              Als ein Dach behandeln
            </button>
          </div>
        </div>

        <div v-else-if="roofPartsActive" class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-accent-200 bg-accent-50/60 p-3 text-[11.5px] text-accent-900 dark:border-accent-800/60 dark:bg-accent-900/15 dark:text-accent-100">
          <span>
            <b>Zusammengesetztes Dach:</b> {{ planner.roof_parts.length }} Teile.
            Angeschlossene Firstenden bilden Kehlen; bei ungleicher Neigung/Höhe bleiben sie vereinfacht.
          </span>
          <button type="button" class="btn-secondary btn-xs" @click="treatAsSingleRoof">
            Als ein Dach behandeln
          </button>
        </div>

        <div v-if="roofPartsActive" class="rounded-xl border border-line bg-card p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">
              Dachteile – einzeln bearbeiten
            </p>
            <span class="text-[10.5px] text-faint">Teil antippen oder in der Draufsicht anklicken</span>
          </div>
          <div class="mt-2 flex flex-wrap gap-1.5" role="tablist" aria-label="Dachteile">
            <button
              v-for="(part, index) in planner.roof_parts"
              :key="`part-tab-${part.id}`"
              type="button"
              role="tab"
              :aria-selected="selectedPartIndex === index"
              class="flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-semibold transition"
              :class="selectedPartIndex === index
                ? 'border-2 text-ink ring-2 ring-accent-500/20'
                : 'border-line text-muted hover:bg-raised/60'"
              :style="{ borderColor: roofPartColor(index), backgroundColor: selectedPartIndex === index ? `${roofPartColor(index)}22` : undefined }"
              @click="selectRoofPart(index)"
            >
              <span class="h-2.5 w-2.5 shrink-0 rounded-full" :style="{ backgroundColor: roofPartColor(index) }"></span>
              <span>{{ part.name || `Dachteil ${index + 1}` }}</span>
            </button>
          </div>
          <label v-if="selectedPart" class="mt-2 block">
            <span class="label mb-0.5 text-[9.5px]">Name von Dachteil {{ selectedPartIndex + 1 }}</span>
            <input
              v-model="selectedPart.name"
              type="text"
              class="input input-sm"
              :aria-label="`Name von Dachteil ${selectedPartIndex + 1}`"
            />
          </label>
          <p class="mt-2 text-[12px] font-semibold text-ink">
            Einstellungen für: {{ selectedPart?.name || `Dachteil ${selectedPartIndex + 1}` }}
            ({{ roofPartColorName(selectedPartIndex) }})
          </p>
        </div>

        <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <button
            v-for="roof in ROOF_TYPES"
            :key="roof.value"
            type="button"
            class="flex flex-col items-center gap-1.5 rounded-xl border p-3 text-center transition"
            :class="activeRoof.type === roof.value
              ? 'border-accent-500 bg-accent-50 ring-2 ring-accent-500/20 dark:bg-accent-900/20'
              : 'border-line bg-raised/30 hover:border-faint/60 hover:bg-raised/60'"
            :aria-pressed="activeRoof.type === roof.value"
            @click="setRoofType(roof.value)"
          >
            <svg viewBox="0 0 80 56" class="h-12 w-16" aria-hidden="true">
              <g v-if="roof.value === 'gable'">
                <path d="M8 44 L8 32 L40 14 L72 32 L72 44 Z" fill="#94a3b8" stroke="#475569" stroke-width="1.5" />
                <path d="M8 32 L40 14 L72 32" fill="none" stroke="#0ea5e9" stroke-width="3" />
              </g>
              <g v-else-if="roof.value === 'hip'">
                <path d="M8 44 L8 33 L24 20 L56 20 L72 33 L72 44 Z" fill="#94a3b8" stroke="#475569" stroke-width="1.5" />
                <path d="M8 33 L24 20 L56 20 L72 33" fill="none" stroke="#0ea5e9" stroke-width="3" />
              </g>
              <g v-else-if="roof.value === 'shed'">
                <path d="M8 44 L8 36 L72 16 L72 24 Z" fill="#94a3b8" stroke="#475569" stroke-width="1.5" />
                <path d="M8 36 L72 16" fill="none" stroke="#0ea5e9" stroke-width="3" />
              </g>
              <g v-else>
                <path d="M8 42 L8 30 L72 30 L72 42 Z" fill="#94a3b8" stroke="#475569" stroke-width="1.5" />
                <path d="M18 30 L28 20 M38 30 L48 20 M58 30 L68 20" stroke="#0ea5e9" stroke-width="3" />
              </g>
            </svg>
            <span class="text-xs font-semibold text-ink">{{ roof.label }}</span>
            <span class="text-[10px] leading-tight text-faint">{{ roof.hint }}</span>
          </button>
        </div>

        <div class="rounded-xl border border-line bg-card p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Firstenden</p>
            <span v-if="roofRidgeLength !== null" class="text-[10.5px] text-faint">Firstlänge {{ fmt(roofRidgeLength) }} m</span>
          </div>
          <p class="mt-0.5 text-[10px] leading-relaxed text-faint">
            „Start“ ist das Firstende in Richtung Firstrichtung + 180°, „Ende“ in Richtung Firstrichtung.
            Walm = abgeschrägte Fläche, Giebel = senkrechte Wand. Läuft das Firstende in ein anderes
            Dachteil, entsteht eine Kehle.
          </p>
          <div class="mt-2 grid gap-2 sm:grid-cols-2">
            <div v-for="control in roofEndControls" :key="`roof-end-${control.end}`" class="rounded-lg border border-line/70 bg-raised/30 p-2">
              <div class="flex items-center justify-between gap-2">
                <span class="text-[11px] font-semibold text-ink">{{ control.label }}</span>
                <span class="text-[9.5px] tabular-nums text-faint">{{ control.azimuth }}°</span>
              </div>
              <select
                class="select input-sm mt-1"
                :aria-label="`Firstende ${control.label}`"
                :value="control.kind"
                @change="setRoofEnd(control.end, $event.target.value)"
              >
                <option value="hip">Walm (abgeschrägt)</option>
                <option value="gable">Giebel (senkrechte Wand)</option>
                <option v-if="roofPartsActive" value="joined">An anderes Dachteil angeschlossen</option>
              </select>
              <div v-if="control.kind === 'hip'" class="mt-2">
                <div class="flex items-center justify-between text-[10px] font-semibold text-muted">
                  <span>Walmtiefe</span>
                  <span class="tabular-nums text-ink">{{ fmt(control.hip.value) }} m</span>
                </div>
                <input
                  type="range"
                  min="0"
                  :max="control.hip.max"
                  step="0.1"
                  class="range mt-1"
                  :aria-label="`Walmtiefe ${control.label}`"
                  :value="control.hip.value"
                  @input="setHipDepth(control.end, $event)"
                />
                <div class="mt-1 flex flex-wrap items-center justify-between gap-1 text-[9.5px] text-faint">
                  <span>Walmneigung {{ deg(control.hip.tilt) }}</span>
                  <span v-if="control.hip.automatic">automatisch (gleiche Neigung)</span>
                  <button v-else type="button" class="btn-secondary btn-xs" @click="resetHipDepth(control.end)">
                    automatisch
                  </button>
                </div>
                <p class="mt-1 text-[9px] leading-relaxed text-faint">
                  0 m = Giebel, {{ fmt(control.hip.max) }} m = automatisch (bei kurzen Dächern
                  wird der First zum Punkt).
                </p>
              </div>
              <p v-else-if="control.kind === 'joined'" class="mt-1.5 text-[9.5px] leading-relaxed text-faint">
                Die beiden Hauptflächen enden an der Kehle zum angrenzenden Dachteil.
              </p>
              <p v-else class="mt-1.5 text-[9.5px] leading-relaxed text-faint">
                Senkrechte Giebelwand am Firstende.
              </p>
            </div>
          </div>
          <p v-if="activeJoinNotes" class="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
            {{ activeJoinNotes }}
          </p>
        </div>

        <div v-if="!ownPolygon" class="rounded-lg border border-dashed border-line px-3 py-6 text-center text-[12px] text-muted">
          Bitte wähle zuerst in Schritt 2 dein Haus.
        </div>

        <div v-else class="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
          <div class="space-y-3">
            <div class="rounded-xl border border-line bg-raised/30 p-2">
              <svg
                v-if="housePlan"
                :viewBox="`0 0 ${PLAN_W} ${PLAN_H}`"
                class="mx-auto block max-h-[420px] w-full"
                role="img"
                aria-label="Draufsicht des Hauses mit Dachflächen und Wänden"
              >
                <polygon :points="housePlan.points.map((point) => point.join(',')).join(' ')" fill="#e2e8f0" stroke="#475569" stroke-width="2" class="dark:fill-slate-700" />
                <polygon
                  v-for="area in planSurfaceAreas"
                  :key="area.id"
                  :points="area.points"
                  :fill="area.color"
                  :fill-opacity="area.fillOpacity"
                  :stroke="area.color"
                  :stroke-width="area.strokeWidth"
                  class="cursor-pointer"
                  @click="selectSurface(area.id)"
                ><title>{{ area.name }} – anklicken, um dieses Dachteil zu bearbeiten</title></polygon>
                <g v-for="obstacle in planObstacles" :key="`plan-obstacle-${obstacle.id}`">
                  <polygon :points="obstacle.points" fill="#ef4444" fill-opacity="0.3" stroke="#b91c1c" stroke-width="1" stroke-dasharray="2 1.5" />
                  <text :x="obstacle.cx" :y="obstacle.cy" text-anchor="middle" class="fill-red-900 text-[7px] font-semibold dark:fill-red-100">{{ obstacle.title }}</text>
                </g>
                <line
                  v-for="(ridge, ridgeIndex) in planRidges"
                  :key="`ridge-${ridgeIndex}`"
                  :x1="ridge.x1"
                  :y1="ridge.y1"
                  :x2="ridge.x2"
                  :y2="ridge.y2"
                  stroke="#0f172a"
                  stroke-width="2.5"
                  class="dark:stroke-slate-100"
                />
                <line
                  v-for="(line, lineIndex) in planHipValleyLines"
                  :key="`hip-valley-${lineIndex}`"
                  :x1="line.x1"
                  :y1="line.y1"
                  :x2="line.x2"
                  :y2="line.y2"
                  stroke="#64748b"
                  stroke-width="1"
                  stroke-dasharray="4 2"
                  class="dark:stroke-slate-400"
                ><title>{{ line.kind === 'valley' ? 'Kehle' : 'Grat' }}</title></line>
                <g v-for="area in planSurfaceAreas" :key="`label-${area.id}`">
                  <line :x1="area.arrow.x1" :y1="area.arrow.y1" :x2="area.arrow.x2" :y2="area.arrow.y2" :stroke="area.color" stroke-width="2.5" />
                  <circle :cx="area.arrow.x2" :cy="area.arrow.y2" r="3" :fill="area.color" />
                  <text
                    :x="area.cx"
                    :y="area.cy - 8"
                    text-anchor="middle"
                    class="fill-ink text-[10px] font-semibold"
                    stroke="rgb(var(--c-card))"
                    stroke-width="3"
                    paint-order="stroke"
                  >{{ area.label }}</text>
                  <text
                    :x="area.cx"
                    :y="area.cy + 6"
                    text-anchor="middle"
                    class="fill-muted text-[8.5px]"
                    stroke="rgb(var(--c-card))"
                    stroke-width="3"
                    paint-order="stroke"
                  >{{ area.name }}</text>
                </g>
                <g v-for="(wall, index) in planWalls" :key="`wall-${index}`">
                  <line
                    :x1="wall.x"
                    :y1="wall.y"
                    :x2="wall.x + Math.sin(wall.azimuth * Math.PI / 180) * 16"
                    :y2="wall.y - Math.cos(wall.azimuth * Math.PI / 180) * 16"
                    stroke="#64748b"
                    stroke-width="1.5"
                    stroke-dasharray="3 2"
                  />
                  <text
                    :x="wall.x + Math.sin(wall.azimuth * Math.PI / 180) * 27"
                    :y="wall.y - Math.cos(wall.azimuth * Math.PI / 180) * 27 + 3"
                    text-anchor="middle"
                    class="fill-faint text-[8px] font-semibold"
                  >{{ compassName(wall.azimuth) }} {{ Math.round(wall.azimuth) }}° · 90°</text>
                </g>
                <text :x="PLAN_W - 12" :y="20" text-anchor="end" class="fill-faint text-[9px] font-semibold">N ↑</text>
              </svg>
            </div>

            <div class="rounded-xl border border-line bg-raised/30 p-2">
              <svg
                v-if="sideView"
                viewBox="0 0 640 270"
                class="w-full"
                role="img"
                aria-label="Seitenansicht des Hauses mit Dachneigung und Traufhöhe"
              >
                <line x1="30" :y1="sideView.groundY" x2="610" :y2="sideView.groundY" class="stroke-line" stroke-width="2" />
                <g v-if="sideView.type === 'gable' || sideView.type === 'hip'">
                  <rect
                    :x="sideView.centerX - sideView.halfWidth"
                    :y="sideView.eaveY"
                    :width="sideView.halfWidth * 2"
                    :height="sideView.groundY - sideView.eaveY"
                    class="fill-card stroke-ink/25"
                    stroke-width="1.5"
                  />
                  <path
                    :d="sideView.roofPath"
                    fill="#b45309"
                    stroke="#92400e"
                    stroke-width="1.5"
                  />
                  <line
                    v-for="(edge, edgeIndex) in sideView.roofEdges"
                    :key="`side-edge-${edgeIndex}`"
                    :x1="edge.x1"
                    :y1="edge.y1"
                    :x2="edge.x2"
                    :y2="edge.y2"
                    stroke="#166534"
                    stroke-width="6"
                    stroke-linecap="round"
                  />
                </g>
                <g v-else-if="sideView.type === 'shed'">
                  <path
                    :d="`M ${sideView.centerX - sideView.halfWidth} ${sideView.eaveY} L ${sideView.centerX + sideView.halfWidth} ${sideView.ridgeY} L ${sideView.centerX + sideView.halfWidth} ${sideView.groundY} L ${sideView.centerX - sideView.halfWidth} ${sideView.groundY} Z`"
                    fill="#f1f5f9"
                    stroke="#475569"
                    stroke-width="1.5"
                  />
                  <line :x1="sideView.centerX - sideView.halfWidth + 6" :y1="sideView.eaveY" :x2="sideView.centerX + sideView.halfWidth - 6" :y2="sideView.ridgeY + 4" stroke="#166534" stroke-width="7" stroke-linecap="round" />
                </g>
                <g v-else>
                  <rect
                    :x="sideView.centerX - sideView.halfWidth"
                    :y="sideView.eaveY"
                    :width="sideView.halfWidth * 2"
                    :height="sideView.groundY - sideView.eaveY"
                    class="fill-card stroke-ink/25"
                    stroke-width="1.5"
                  />
                  <line :x1="sideView.centerX - sideView.halfWidth + 8" :y1="sideView.eaveY - 5" :x2="sideView.centerX + sideView.halfWidth - 8" :y2="sideView.eaveY - 5" stroke="#166534" stroke-width="7" stroke-linecap="round" />
                </g>
                <line :x1="sideView.centerX - sideView.halfWidth" :y1="sideView.eaveY" :x2="sideView.centerX - sideView.halfWidth - 18" :y2="sideView.eaveY" stroke="#64748b" stroke-dasharray="3 3" />
                <text :x="sideView.centerX - sideView.halfWidth - 22" :y="sideView.eaveY + 3" text-anchor="end" class="fill-faint text-[9px] font-semibold">Traufe {{ fmt(sideView.eave) }} m</text>
                <text :x="sideView.centerX" :y="Math.max(16, sideView.ridgeY - 10)" text-anchor="middle" class="fill-ink text-[10px] font-semibold">First {{ fmt(sideView.ridgeHeight) }} m</text>
                <text :x="sideView.centerX" :y="sideView.groundY + 20" text-anchor="middle" class="fill-muted text-[10px] font-semibold">Dachneigung {{ Math.round(sideView.pitch) }}° · {{ sideView.hipLike ? 'Länge an der Traufe' : 'Breite quer zum First' }} {{ fmt(sideView.halfWidth * 2 / sideView.scale) }} m</text>
                <text :x="PLAN_W - 12" :y="20" text-anchor="end" class="fill-faint text-[9px] font-semibold">gleicher Boden · maßstäblich</text>
              </svg>
            </div>
          </div>

          <div class="space-y-2.5">
            <div v-if="roofPartsActive" class="rounded-xl border border-line bg-card p-3">
              <div class="flex items-center justify-between gap-2">
                <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">
                  Dachteile ({{ planner.roof_parts.length }})
                </p>
                <button type="button" class="btn-ghost btn-xs text-red-600 dark:text-red-400" @click="treatAsSingleRoof">
                  <AppIcon name="trash" :size="12" />
                  Alle entfernen
                </button>
              </div>
              <div v-for="(part, index) in planner.roof_parts" :key="part.id" class="mt-2 rounded-lg border border-line bg-raised/30 p-2" :class="selectedPartIndex === index ? 'ring-2 ring-accent-500/25' : ''">
                <div class="flex items-center gap-1.5">
                  <span class="h-2.5 w-2.5 shrink-0 rounded-full" :style="{ backgroundColor: roofPartColor(index) }"></span>
                  <input v-model="part.name" type="text" class="input input-sm flex-1" :aria-label="`Name von Dachteil ${index + 1}`" />
                  <button type="button" class="btn-secondary btn-xs" @click="selectRoofPart(index)">Bearbeiten</button>
                  <button type="button" class="icon-btn h-7 w-7 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30" :aria-label="`Dachteil ${index + 1} löschen`" @click="removeRoofPart(index)">
                    <AppIcon name="trash" :size="13" />
                  </button>
                </div>
                <details class="mt-2 rounded-lg border border-line/70 bg-card p-2">
                  <summary class="cursor-pointer text-[10px] font-semibold text-muted">Geometrie des Teils</summary>
                  <div class="mt-2 grid grid-cols-2 gap-2">
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Mitte X (m)</span>
                      <input :value="partCenter(part).x" type="number" step="0.1" class="input input-sm" @change="setPartCenter(part, 'x', $event)" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Mitte Y (m)</span>
                      <input :value="partCenter(part).y" type="number" step="0.1" class="input input-sm" @change="setPartCenter(part, 'y', $event)" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Drehung (°)</span>
                      <input :value="partRotation(part)" type="number" min="0" max="360" step="1" class="input input-sm" @change="setPartRotation(part, $event)" />
                    </label>
                    <div class="rounded-lg bg-card px-2 py-1.5">
                      <p class="text-[9px] uppercase tracking-wide text-faint">Grundfläche</p>
                      <p class="text-[11px] font-semibold text-ink">{{ fmt(partArea(part), 1) }} m²</p>
                    </div>
                  </div>
                </details>
              </div>
              <details class="mt-2 rounded-lg border border-dashed border-line bg-card p-2">
                <summary class="cursor-pointer text-[10.5px] font-semibold text-muted">Teil hinzufügen (Rechteck mit Maßen)</summary>
                <div class="mt-2 grid grid-cols-2 gap-2">
                  <label class="block">
                    <span class="label mb-0.5 text-[9.5px]">Name</span>
                    <input v-model="roofPartForm.name" type="text" class="input input-sm" placeholder="z. B. Anbau" />
                  </label>
                  <label class="block">
                    <span class="label mb-0.5 text-[9.5px]">Drehung (°)</span>
                    <input v-model.number="roofPartForm.rotation_deg" type="number" min="0" max="360" step="1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-0.5 text-[9.5px]">Breite (m)</span>
                    <input v-model.number="roofPartForm.width_m" type="number" min="0.5" max="100" step="0.1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-0.5 text-[9.5px]">Tiefe (m)</span>
                    <input v-model.number="roofPartForm.height_m" type="number" min="0.5" max="100" step="0.1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-0.5 text-[9.5px]">Mitte X (m)</span>
                    <input v-model.number="roofPartForm.center_x_m" type="number" step="0.1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-0.5 text-[9.5px]">Mitte Y (m)</span>
                    <input v-model.number="roofPartForm.center_y_m" type="number" step="0.1" class="input input-sm" />
                  </label>
                </div>
                <button type="button" class="btn-secondary btn-xs mt-2 w-full" @click="addRoofPart">
                  <AppIcon name="plus" :size="12" />
                  Teil hinzufügen
                </button>
              </details>
            </div>
            <div class="rounded-xl border border-line bg-card p-3">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Firstrichtung</span>
                <span class="tabular-nums text-ink">{{ Math.round(activeRoof.ridge_azimuth) }}° · {{ compassName(activeRoof.ridge_azimuth) }}</span>
              </span>
              <input v-model.number="activeRoof.ridge_azimuth" type="range" min="0" max="360" step="1" class="range mt-2" aria-label="Firstrichtung" />
              <button type="button" class="btn-secondary btn-xs mt-2 w-full" @click="applySuggestedRidge">
                <AppIcon name="reset" :size="12" />
                {{ selectedPart ? `Aus längster Seite von ${selectedPart.name || 'Dachteil'} vorschlagen` : 'Aus längster Grundrissseite vorschlagen' }}
              </button>
              <p v-if="ridgeMisaligned" class="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[10.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                Der First steht schräg zu den Hauswänden. Dann passen die Module nicht sauber aufs Dach. Meist hilft „Aus längster Grundrissseite vorschlagen“.
              </p>
              <span v-if="activeRoof.type === 'gable' || activeRoof.type === 'hip'" class="mt-3 flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>First verschieben</span>
                <span class="tabular-nums text-ink">{{ (Number(activeRoof.ridge_offset_m) || 0) === 0 ? 'mittig' : `${fmt(activeRoof.ridge_offset_m)} m` }}</span>
              </span>
              <input
                v-if="activeRoof.type === 'gable' || activeRoof.type === 'hip'"
                v-model.number="activeRoof.ridge_offset_m"
                type="range"
                :min="-ridgeOffsetMax"
                :max="ridgeOffsetMax"
                step="0.1"
                class="range mt-2"
                aria-label="First verschieben"
              />
              <button
                v-if="(Number(activeRoof.ridge_offset_m) || 0) !== 0"
                type="button"
                class="btn-secondary btn-xs mt-2 w-full"
                @click="activeRoof.ridge_offset_m = 0"
              >
                First wieder mittig setzen (gleich große Dachflächen)
              </button>
              <p class="mt-1.5 text-[10px] leading-relaxed text-faint">
                Standard: First genau in der Mitte, beide Dachflächen gleich groß. Nur verschieben, wenn dein Dach ungleich ist.
              </p>
            </div>
            <div class="rounded-xl border border-line bg-card p-3">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Dachneigung</span>
                <span class="tabular-nums text-ink">{{ Math.round(activeRoof.pitch_deg) }}°</span>
              </span>
              <input v-model.number="activeRoof.pitch_deg" type="range" min="0" max="70" step="1" class="range mt-2" aria-label="Dachneigung" />
            </div>
            <div class="rounded-xl border border-line bg-card p-3">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Traufhöhe</span>
                <span class="tabular-nums text-ink">{{ fmt(activeRoof.eave_height_m) }} m</span>
              </span>
              <input v-model.number="activeRoof.eave_height_m" type="range" min="1" max="20" step="0.1" class="range mt-2" aria-label="Traufhöhe" />
            </div>
            <div v-if="activeRoof.type === 'flat'" class="rounded-lg border border-line bg-raised/40 p-3">
              <p class="text-[11px] font-semibold text-muted">Aufständerung auf dem Flachdach</p>
              <div class="segmented mt-2" role="group" aria-label="Aufständerung">
                <button type="button" :aria-pressed="(activeRoof.flat_mount || 'south') === 'south'" @click="activeRoof.flat_mount = 'south'; activeRoof.flat_azimuth = null; activeRoof.flat_tilt_deg = null">Süd aufgeständert</button>
                <button type="button" :aria-pressed="activeRoof.flat_mount === 'eastwest'" @click="activeRoof.flat_mount = 'eastwest'; activeRoof.flat_azimuth = null; activeRoof.flat_tilt_deg = null">Ost-West</button>
              </div>
              <p class="help mt-2">
                <template v-if="activeRoof.flat_mount === 'eastwest'">Ost-West: Doppelreihen, Ost- und Westmodul treffen sich am First (Standard 10°). Mehr Module auf derselben Fläche, gleichmäßigere Tageskurve, etwas weniger Ertrag je Modul.</template>
                <template v-else>Süd: Reihen mit Abstand, damit sich die Reihen im Winter nicht verschatten (Standard 15°). Mehr Ertrag je Modul, aber weniger Module auf derselben Fläche.</template>
                Den Vergleich beider Varianten siehst du in Schritt 5.
              </p>
              <p class="help mt-1">Ballast-Aufständerungen wiegen grob {{ FLAT_BALLAST_KG_PER_M2[0] }}–{{ FLAT_BALLAST_KG_PER_M2[1] }} kg/m² zusätzlich: Dachstatik und Abdichtung bitte prüfen lassen.</p>
            </div>
            <div class="rounded-lg border border-accent-200 bg-accent-50/60 p-3 text-[10.5px] leading-relaxed text-accent-900 dark:border-accent-800/60 dark:bg-accent-900/15 dark:text-accent-100">
              <p class="font-semibold">So liest du die Zeichnung</p>
              <ul class="mt-1 list-disc space-y-0.5 pl-4">
                <li>Draufsicht von oben, Norden ist oben.</li>
                <li>Jede <b>Farbe</b> ist {{ roofPartsActive ? 'ein Dachteil' : 'eine Dachfläche' }}, beschriftet mit Himmelsrichtung · Neigung (z. B. „Osten 96° · 35°“).</li>
                <li>Die <b>schwarze Linie</b> ist der First. Drehe ihn mit „Firstrichtung“, bis er auf dem Luftbild zum echten First passt.</li>
                <li v-if="roofPartsActive">Oben wählst du das Dachteil. Kacheln und Regler gelten nur für das ausgewählte Teil – ein Klick in die Draufsicht wählt es ebenfalls.</li>
                <li>Die kleinen grauen Beschriftungen am Rand sind die <b>Wände</b> (Richtung · 90°) – für Fassaden-Module.</li>
              </ul>
              <p class="mt-2 font-semibold">So entstehen die Flächen</p>
              <p class="mt-1">
                Satteldach: zwei Flächen, First ± 90°. Walmdach: Hauptflächen als Trapeze, an den
                Enden Dreiecke – bei gleicher Neigung reicht der First bis zur halben Haustiefe.
                Unter „Firstenden“ stellst du je Ende Walm, Giebel oder „angeschlossen“ ein und
                begrenzt die Walmtiefe (Krüppelwalm). Pultdach: eine Fläche. Flachdach:
                Aufständerung Süd (eine Fläche) oder Ost-West (zwei Flächen) – Ausrichtung,
                Neigung und Reihenabstand stellst du in Schritt 5 ein.
              </p>
            </div>
          </div>
        </div>

        <div v-if="housePlan && planSurfaceAreas.length" class="rounded-xl border border-line bg-card p-3">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h3 class="text-sm font-semibold text-ink">Was ist auf dem Dach?</h3>
              <p class="help mt-0.5">
                Dachfenster, Kamin, Lüfter, Sat-Schüssel … jetzt eintragen – dann lässt die automatische
                Belegung diese Stellen gleich frei. Typ wählen und im Luftbild auf die Stelle klicken.
              </p>
            </div>
            <label class="inline-flex items-center gap-1.5 text-[10.5px] text-muted">
              <input v-model="showAerial" type="checkbox" class="h-3.5 w-3.5 rounded accent-accent-600" />
              Luftbild
            </label>
          </div>
          <div class="mt-2 flex flex-wrap gap-1.5">
            <button
              v-for="preset in OBSTACLE_PRESETS"
              :key="preset.key"
              type="button"
              class="rounded-full border px-2.5 py-1 text-[10.5px] font-semibold"
              :class="obstaclePresetKey === preset.key ? 'border-accent-600 bg-accent-600 text-white' : 'border-line text-muted hover:text-ink'"
              @click="obstaclePresetKey = preset.key"
            >
              {{ preset.label }}
            </button>
          </div>
          <svg
            ref="obstaclePlanSvgRef"
            :viewBox="`0 0 ${PLAN_W} ${PLAN_H}`"
            class="mt-2 block w-full cursor-crosshair rounded-lg bg-raised/40"
            :class="aerialActive ? 'max-h-[460px]' : 'max-h-[320px]'"
            role="img"
            aria-label="Draufsicht zum Eintragen von Dachhindernissen"
            @click="placeObstacleFromPlan"
          >
            <template v-if="aerialActive">
              <image v-for="tile in aerialTiles.images" :key="`o-${tile.key}`" :href="tile.href" :x="tile.x" :y="tile.y" :width="tile.width" :height="tile.height" preserveAspectRatio="none" />
            </template>
            <polygon :points="housePlan.points.map((point) => point.join(',')).join(' ')" :fill="aerialActive ? 'none' : '#e2e8f0'" stroke="#475569" stroke-width="2" />
            <polygon
              v-for="area in planSurfaceAreas"
              :key="`o-${area.id}`"
              :points="area.points"
              :fill="area.color"
              :fill-opacity="aerialActive ? 0.12 : 0.3"
              :stroke="area.color"
              stroke-width="1.5"
            />
            <g v-for="obstacle in planObstacles" :key="`o-obstacle-${obstacle.id}`">
              <polygon :points="obstacle.points" fill="#ef4444" fill-opacity="0.45" stroke="#b91c1c" stroke-width="1.2" />
              <text :x="obstacle.cx" :y="obstacle.cy - 6" text-anchor="middle" class="fill-red-900 text-[8px] font-semibold dark:fill-red-100" style="paint-order: stroke; stroke: white; stroke-width: 2px">{{ obstacle.title }}</text>
            </g>
            <line v-for="(ridge, ridgeIndex) in planRidges" :key="`o-ridge-${ridgeIndex}`" :x1="ridge.x1" :y1="ridge.y1" :x2="ridge.x2" :y2="ridge.y2" stroke="#0f172a" stroke-width="2" />
          </svg>
          <p class="mt-1 text-[9.5px] leading-snug text-faint">
            <template v-if="aerialActive">{{ aerialTiles.attribution }} · </template>
            Das Luftbild ist fast senkrecht von oben aufgenommen; bei steilen Dächern weicht es um einige Dezimeter ab.
            Höhe und Größe stellst du direkt unten in der Liste ein; die Position kannst du in Schritt 5 feinjustieren.
          </p>
          <ul v-if="allRoofObstacles.length" class="mt-2 space-y-1.5">
            <li
              v-for="item in allRoofObstacles"
              :key="`ol-${item.obstacle.id}`"
              class="flex flex-wrap items-end gap-2 rounded-lg border border-red-200 bg-red-50 px-2 py-1.5 text-[10px] text-red-800 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-200"
            >
              <span class="min-w-[9rem] self-center font-semibold">{{ item.obstacle.label || 'Hindernis' }} · {{ item.surface.name }}</span>
              <label class="flex flex-col gap-0.5">
                <span>Höhe über Dach (m)</span>
                <input v-model.number="item.obstacle.height_above_roof_m" type="number" min="0" max="10" step="0.1" class="input input-sm w-20" />
              </label>
              <label class="flex flex-col gap-0.5">
                <span>Breite (m)</span>
                <input v-model.number="item.obstacle.width_m" type="number" min="0.05" max="20" step="0.05" class="input input-sm w-20" />
              </label>
              <label class="flex flex-col gap-0.5">
                <span>Tiefe (m)</span>
                <input v-model.number="item.obstacle.height_m" type="number" min="0.05" max="20" step="0.05" class="input input-sm w-20" />
              </label>
              <button type="button" class="btn-ghost btn-sm ml-auto self-center font-bold" title="Entfernen" @click="removeObstacleById(item.surface.id, item.obstacle.id)">× Entfernen</button>
            </li>
          </ul>
        </div>
      </section>

      <!-- Schritt 4: Modul & Wechselrichter -->
      <section v-else-if="step === 4" class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-ink">Modul &amp; Wechselrichter</h3>
            <p class="help mt-0.5">
              Wähle zuerst Modultyp und Wechselrichter. Dann rechnen wir schon beim Auflegen
              der Module mit der kalten Leerlaufspannung – bevor du aufs Dach steigst.
            </p>
          </div>
          <button type="button" class="btn-secondary btn-sm" @click="showStep3Help = !showStep3Help">
            <AppIcon name="info" :size="14" />
            Warum zuerst die Spannung?
          </button>
        </div>

        <div v-if="showStep3Help" class="rounded-xl border border-sky-200 bg-sky-50/70 p-3 text-[11.5px] leading-relaxed text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-100">
          <p>
            <b>Kälte erhöht die Spannung.</b> Ein Modul, das bei 25 °C etwa 37 V liefert, kann
            bei −20 °C deutlich über 40 V erreichen. Bei vielen Modulen in Serie addiert sich das.
          </p>
          <p class="mt-1.5">
            <b>Zu hohe Spannung zerstört den Wechselrichter sofort.</b> Deshalb prüfen wir die
            kalte Leerlaufspannung, bevor Module aufgelegt werden. Lieber vorher wissen als nach
            der Montage feststellen.
          </p>
        </div>

        <div class="rounded-xl border border-line bg-card p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">1. Modultyp</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Voc, Isc und der Temperaturkoeffizient stehen auf dem Typenschild bzw. im Datenblatt.
                Ohne diese Werte bleibt die Spannungsprüfung grau.
              </p>
            </div>
            <button type="button" class="btn-secondary btn-xs" :disabled="!plannerModuleType" @click="applyModuleToAllSurfaces">
              Für alle Flächen übernehmen
            </button>
          </div>

          <div class="mt-2 grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto]">
            <select v-model="planner.module_type_id" class="select">
              <option v-for="module in planner.module_types" :key="module.id" :value="module.id">
                {{ module.name }}
              </option>
            </select>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="template in MODULE_TEMPLATES"
                :key="`step3-${template.id}`"
                type="button"
                class="btn-secondary btn-xs"
                @click="addPlannerModuleTemplate(template)"
              >
                + {{ template.name }}
              </button>
            </div>
          </div>

          <div v-if="plannerModuleType" class="mt-2 grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
            <div class="rounded-lg bg-raised/50 px-2 py-1.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Leistung</p>
              <p class="text-[12px] font-semibold text-ink">{{ nf(plannerModuleType.wp, 0) }} Wp</p>
            </div>
            <div class="rounded-lg bg-raised/50 px-2 py-1.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Voc</p>
              <p class="text-[12px] font-semibold text-ink">{{ plannerModuleType.voc_v ?? '–' }} V</p>
            </div>
            <div class="rounded-lg bg-raised/50 px-2 py-1.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Vmp</p>
              <p class="text-[12px] font-semibold text-ink">{{ plannerModuleType.vmp_v ?? '–' }} V</p>
            </div>
            <div class="rounded-lg bg-raised/50 px-2 py-1.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Isc</p>
              <p class="text-[12px] font-semibold text-ink">{{ plannerModuleType.isc_a ?? '–' }} A</p>
            </div>
            <div class="rounded-lg bg-raised/50 px-2 py-1.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Temp.-Koeff. Voc</p>
              <p class="text-[12px] font-semibold text-ink">{{ plannerModuleType.tc_voc_pct_per_k ?? '–' }} %/K</p>
            </div>
            <div class="rounded-lg bg-raised/50 px-2 py-1.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Systemspannung</p>
              <p class="text-[12px] font-semibold text-ink">{{ plannerModuleType.max_system_voltage_v ?? '–' }} V</p>
            </div>
          </div>

          <details v-if="plannerModuleType" class="mt-2 rounded-lg border border-line/70 bg-raised/30 px-2.5 py-2">
            <summary class="cursor-pointer text-[10.5px] font-semibold text-muted">Eigene Datenblattwerte bearbeiten</summary>
            <p class="mt-1 text-[9.5px] leading-relaxed text-faint">
              Diese Werte gelten für den gewählten Modultyp im Planer. Sie werden nicht automatisch
              in die Wechselrichter-Konfiguration übernommen.
            </p>
            <div class="mt-2 grid gap-2 sm:grid-cols-3 lg:grid-cols-5">
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Leistung (Wp)</span>
                <input v-model.number="plannerModuleType.wp" type="number" min="1" max="2000" step="5" class="input input-sm" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Voc (V)</span>
                <input v-model.number="plannerModuleType.voc_v" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 37,45" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Vmp (V)</span>
                <input v-model.number="plannerModuleType.vmp_v" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 31,46" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Isc (A)</span>
                <input v-model.number="plannerModuleType.isc_a" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 13,85" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Imp (A)</span>
                <input v-model.number="plannerModuleType.imp_a" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 13,04" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Max. Systemspannung (V)</span>
                <input v-model.number="plannerModuleType.max_system_voltage_v" type="number" min="1" max="2000" step="10" class="input input-sm" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Temp.-Koeff. Voc (%/K)</span>
                <input v-model.number="plannerModuleType.tc_voc_pct_per_k" type="number" min="-2" max="1" step="0.01" class="input input-sm" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Temp.-Koeff. Isc (%/K)</span>
                <input v-model.number="plannerModuleType.tc_isc_pct_per_k" type="number" min="-2" max="2" step="0.01" class="input input-sm" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Breite (m)</span>
                <input v-model.number="plannerModuleType.width_m" type="number" min="0.1" max="5" step="0.01" class="input input-sm" />
              </label>
              <label class="block">
                <span class="label mb-0.5 text-[9.5px]">Höhe (m)</span>
                <input v-model.number="plannerModuleType.height_m" type="number" min="0.1" max="5" step="0.01" class="input input-sm" />
              </label>
            </div>
          </details>
        </div>

        <div class="rounded-xl border border-line bg-card p-3">
          <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">2. Wechselrichter</p>
          <div class="mt-2 grid gap-2 sm:grid-cols-3">
            <button
              type="button"
              class="rounded-lg border p-2.5 text-left text-[11.5px] transition"
              :class="plannerInverterMode === 'template' ? 'border-accent-500 bg-accent-50/70 ring-2 ring-accent-500/15 dark:bg-accent-900/15' : 'border-line bg-raised/30 hover:border-faint/50'"
              @click="setPlannerInverterMode('template')"
            >
              <span class="font-semibold text-ink">Vorlage wählen</span>
              <span class="mt-0.5 block text-[10px] leading-relaxed text-faint">Datenblattwerte und MPPTs werden angelegt.</span>
            </button>
            <button
              type="button"
              class="rounded-lg border p-2.5 text-left text-[11.5px] transition"
              :class="plannerInverterMode === 'existing' ? 'border-accent-500 bg-accent-50/70 ring-2 ring-accent-500/15 dark:bg-accent-900/15' : 'border-line bg-raised/30 hover:border-faint/50'"
              @click="setPlannerInverterMode('existing')"
            >
              <span class="font-semibold text-ink">Vorhandener Wechselrichter</span>
              <span class="mt-0.5 block text-[10px] leading-relaxed text-faint">Aus deiner gespeicherten Konfiguration.</span>
            </button>
            <button
              type="button"
              class="rounded-lg border p-2.5 text-left text-[11.5px] transition"
              :class="plannerInverterMode === 'none' ? 'border-accent-500 bg-accent-50/70 ring-2 ring-accent-500/15 dark:bg-accent-900/15' : 'border-line bg-raised/30 hover:border-faint/50'"
              @click="setPlannerInverterMode('none')"
            >
              <span class="font-semibold text-ink">Noch keinen Wechselrichter</span>
              <span class="mt-0.5 block text-[10px] leading-relaxed text-faint">Nur ausprobieren – ohne Übertragen auf die Anlage.</span>
            </button>
          </div>

          <div v-if="plannerInverterMode === 'template'" class="mt-2 space-y-2">
            <div class="grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto]">
              <label class="block">
                <span class="label mb-0.5 text-[10px]">Vorlage suchen (filtert alle Gruppen)</span>
                <input v-model="plannerTemplateSearch" type="search" class="input input-sm" placeholder="Hersteller, Modell, Hybrid, Victron, 48 V, 20 kW oder 20k" />
              </label>
              <div class="flex flex-wrap items-end gap-1.5">
                <span class="pb-1.5 text-[10px] font-semibold text-faint">Leistung:</span>
                <button
                  v-for="range in INVERTER_POWER_RANGES"
                  :key="range.value"
                  type="button"
                  class="btn-xs border"
                  :class="plannerTemplateRange === range.value
                    ? 'border-accent-500 bg-accent-50 font-semibold text-accent-700 dark:bg-accent-900/25 dark:text-accent-300'
                    : 'border-line bg-card text-muted hover:bg-raised'"
                  @click="plannerTemplateRange = range.value"
                >
                  {{ range.label }}
                </button>
                <span class="pb-1.5 text-[10px] text-faint">{{ filteredPlannerTemplates.length }} Vorlagen</span>
              </div>
            </div>
            <p class="text-[10px] leading-relaxed text-faint">
              Neuplanung mit Speicher oder Notstrom? Nimm links eine Hybrid-Vorlage. Die rechte Spalte
              ist für Bestandsanlagen und AC-gekoppelte Erweiterungen gedacht. Victron-Geräte findest
              du darunter in der eigenen Gruppe.
            </p>

            <div class="grid gap-2 sm:grid-cols-2">
              <div
                v-for="group in plannerTemplateGroups"
                :key="group.value"
                class="rounded-xl border p-2.5"
                :class="[
                  group.value === 'without_battery' && existingPvPresent
                    ? 'order-first border-amber-300 bg-amber-50/60 ring-2 ring-amber-300/30 dark:border-amber-800/70 dark:bg-amber-950/20 sm:order-none'
                    : 'border-line bg-raised/30',
                  plannerSelectedTemplateGroup === group.value && plannerSelectedTemplate
                    ? 'ring-1 ring-accent-400/50'
                    : '',
                ]"
              >
                <div class="flex items-start justify-between gap-2">
                  <div>
                    <p class="text-[11px] font-semibold text-ink">{{ group.label }}</p>
                    <p class="text-[9.5px] leading-relaxed text-faint">{{ group.description }}</p>
                  </div>
                  <span class="chip shrink-0">{{ group.templates.length }}</span>
                </div>
                <p
                  v-if="group.value === 'without_battery' && existingPvPresent"
                  class="mt-1.5 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[9.5px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100"
                >
                  <b>Bestandsanlage erkannt:</b> Trage hier zuerst den vorhandenen String-Wechselrichter
                  ein. Für eine Erweiterung mit Speicher brauchst du zusätzlich einen Hybrid- oder
                  AC-gekoppelten Batterie-Wechselrichter.
                </p>
                <select
                  class="select input-sm mt-2"
                  :aria-label="`${group.label}: Wechselrichter-Vorlage`"
                  :value="planner.inverter_template_id || ''"
                  @change="setPlannerTemplate($event)"
                >
                  <option value="">– bitte wählen –</option>
                  <option v-for="template in group.templates" :key="template.id" :value="template.id">
                    {{ inverterTemplateOptionLabel(template) }}
                  </option>
                </select>
                <div
                  v-if="plannerSelectedTemplate && plannerSelectedTemplateGroup === group.value"
                  class="mt-1.5 flex flex-wrap gap-1"
                >
                  <span class="chip">{{ inverterBatteryBadge(plannerSelectedTemplate) }}</span>
                  <span v-if="inverterBatteryVoltageLabel(plannerSelectedTemplate)" class="chip">
                    {{ inverterBatteryVoltageLabel(plannerSelectedTemplate) }}
                  </span>
                  <span v-if="plannerSelectedTemplate.backup" class="chip">Notstrom-Ausgang</span>
                </div>
              </div>
            </div>

            <details class="rounded-xl border border-line/80 bg-raised/20">
              <summary class="flex cursor-pointer list-none items-center gap-2 px-2.5 py-2 text-[10.5px] text-muted">
                <AppIcon name="chevron-down" :size="13" class="text-faint" />
                <span class="font-semibold">Victron (für Kenner)</span>
                <span class="chip !px-1.5 !py-0.5 !text-[9px]">{{ plannerTemplateColumns.victron.length }}</span>
                <span class="ml-auto hidden text-[9.5px] text-faint sm:inline">MultiPlus-II · Quattro · SmartSolar</span>
              </summary>
              <div class="space-y-2 border-t border-line/70 p-2.5">
                <p class="text-[9.5px] leading-relaxed text-faint">
                  Nur für Victron-Anlagen: Laderegler für PV, MultiPlus-II/Quattro für Akku und
                  Notstrom. MultiPlus-II und Quattro haben keinen PV-Eingang.
                </p>
                <select
                  class="select input-sm"
                  aria-label="Victron (für Kenner): Wechselrichter-Vorlage"
                  :value="planner.inverter_template_id || ''"
                  @change="setPlannerTemplate($event)"
                >
                  <option value="">– bitte wählen –</option>
                  <option v-for="template in plannerTemplateColumns.victron" :key="template.id" :value="template.id">
                    {{ inverterTemplateOptionLabel(template) }}
                  </option>
                </select>

                <div
                  v-if="plannerSelectedTemplate && plannerSelectedTemplateGroup === 'victron'"
                  class="flex flex-wrap gap-1"
                >
                  <span class="chip">{{ inverterBatteryBadge(plannerSelectedTemplate) }}</span>
                  <span v-if="inverterBatteryVoltageLabel(plannerSelectedTemplate)" class="chip">
                    {{ inverterBatteryVoltageLabel(plannerSelectedTemplate) }}
                  </span>
                  <span v-if="plannerSelectedTemplate.backup" class="chip">Notstrom-Ausgang</span>
                </div>

                <div v-if="plannerNoPvHint" class="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-2 text-[10.5px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
                  {{ plannerNoPvHint }}
                </div>

                <div v-if="plannerSelectedIsBatteryInverter" class="rounded-lg border border-line bg-card p-2.5">
                  <p class="label mb-1 text-[10px]">Laderegler für die PV-Module (Mehrfachauswahl)</p>
                  <div class="space-y-1">
                    <label
                      v-for="charger in plannerVictronChargerTemplates"
                      :key="`victron-charger-${charger.id}`"
                      class="flex items-start gap-2 rounded-lg px-1.5 py-1 text-[10.5px] leading-relaxed hover:bg-raised"
                    >
                      <input
                        type="checkbox"
                        class="mt-0.5"
                        :value="charger.id"
                        :checked="plannerVictronChargerIds.includes(charger.id)"
                        @change="togglePlannerVictronCharger(charger.id, $event.target.checked)"
                      />
                      <span>{{ inverterTemplateOptionLabel(charger) }}</span>
                    </label>
                  </div>
                  <p v-if="!plannerSelectedVictronChargers.length" class="mt-1.5 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[9.5px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
                    Wähle mindestens einen SmartSolar-Laderegler – sonst gibt es im Planer keinen
                    MPPT für die Stringprüfung.
                  </p>
                  <p v-else class="mt-1.5 text-[9.5px] leading-relaxed text-muted">
                    Stringprüfung gegen {{ plannerSelectedVictronChargers.length }} Laderegler ·
                    max. {{ plannerVictronVoltageLimit }} V DC
                  </p>
                </div>

                <div v-if="plannerSelectedTemplate && plannerSelectedTemplateGroup === 'victron'" class="space-y-1.5">
                  <p v-if="plannerSourceInfo?.text" class="text-[9.5px] leading-relaxed text-faint">
                    <a
                      v-if="plannerSourceInfo.url"
                      :href="plannerSourceInfo.url"
                      target="_blank"
                      rel="noopener noreferrer"
                      class="underline decoration-dotted underline-offset-2 hover:text-accent-700"
                    >{{ plannerSourceInfo.text }}</a>
                    <span v-else>{{ plannerSourceInfo.text }}</span>
                  </p>
                  <p v-if="plannerSecondaryHint" class="rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[9.5px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
                    {{ plannerSecondaryHint }}
                  </p>
                  <p class="text-[9.5px] leading-relaxed text-faint">{{ INVERTER_LIABILITY_HINT }}</p>
                </div>
              </div>
            </details>

            <div v-if="plannerBatteryHint" class="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-2 text-[10.5px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
              <b>Passt nicht zu deinem Ziel:</b> {{ plannerBatteryHint }}
            </div>
            <div v-if="plannerBackupHint" class="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-2 text-[10.5px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
              <b>Notstrom:</b> {{ plannerBackupHint }}
            </div>

            <div v-if="plannerSelectedTemplate" class="space-y-1.5">
              <p v-if="plannerSourceInfo?.text" class="text-[10px] leading-relaxed text-faint">
                <a
                  v-if="plannerSourceInfo.url"
                  :href="plannerSourceInfo.url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="underline decoration-dotted underline-offset-2 hover:text-accent-700"
                >{{ plannerSourceInfo.text }}</a>
                <span v-else>{{ plannerSourceInfo.text }}</span>
                · max. {{ plannerSelectedTemplate.max_dc_voltage_v ?? '?' }} V DC ·
                {{ plannerSelectedTemplate.mppts.length }} MPPT
              </p>
              <p v-else class="text-[10px] leading-relaxed text-faint">
                Generische Vorlage ohne Datenblattquelle · max.
                {{ plannerSelectedTemplate.max_dc_voltage_v ?? '?' }} V DC ·
                {{ plannerSelectedTemplate.mppts.length }} MPPT
              </p>
              <p v-if="plannerSecondaryHint" class="rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-2 text-[10px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
                {{ plannerSecondaryHint }}
              </p>
              <p class="text-[10px] leading-relaxed text-faint">
                {{ INVERTER_LIABILITY_HINT }}
              </p>
            </div>
          </div>

          <label v-else-if="plannerInverterMode === 'existing'" class="mt-2 block">
            <span class="label mb-0.5 text-[10px]">Vorhandener Wechselrichter</span>
            <select class="select input-sm" :value="planner.inverter_id || ''" @change="setPlannerExistingInverter($event)">
              <option value="">– bitte wählen –</option>
              <option v-for="inverter in (site.inverters || [])" :key="inverter.id" :value="inverter.id">
                {{ inverter.name }} ({{ inverter.mppts.length }} MPPT)
              </option>
            </select>
          </label>
          <p v-else class="mt-2 rounded-lg border border-dashed border-line px-2.5 py-2 text-[10.5px] leading-relaxed text-faint">
            Ohne Wechselrichter prüfen wir nur die Spannung auf den Flächen. Eine Verschaltung
            kannst du erst mit Wechselrichter auf die Anlage übertragen.
          </p>

          <div class="mt-3 rounded-lg border border-line/70 bg-raised/30 p-2.5">
            <label class="block">
              <span class="label">
                Wie viel Volt verträgt dein Wechselrichter maximal (DC-Eingang)?
                <span v-if="designVoltageRequired" class="text-red-600 dark:text-red-400">*</span>
              </span>
              <div class="mt-1 flex flex-wrap items-center gap-1.5">
                <button
                  v-for="volt in [500, 800, 1000, 1100]"
                  :key="`v-${volt}`"
                  type="button"
                  class="btn-xs border"
                  :class="Number(planner.design_max_voltage_v) === volt ? 'border-accent-500 bg-accent-50 font-semibold text-accent-700 dark:bg-accent-900/25 dark:text-accent-300' : 'border-line bg-card text-muted hover:bg-raised'"
                  @click="planner.design_max_voltage_v = volt"
                >
                  {{ volt }} V
                </button>
                <input
                  v-model.number="planner.design_max_voltage_v"
                  type="number"
                  min="1"
                  max="2000"
                  step="1"
                  class="input input-sm w-28"
                  placeholder="z. B. 1100"
                />
              </div>
              <span class="help">
                Pflicht, wenn der Wechselrichter sein Spannungslimit nicht kennt. Der Wert steht
                im Datenblatt unter „Max. DC-Eingangsspannung“.
              </span>
              <span v-if="plannerSelectedTemplate?.max_dc_voltage_v" class="help font-semibold text-accent-700 dark:text-accent-300">
                Aus dem Datenblatt von {{ plannerSelectedTemplate.manufacturer }} {{ plannerSelectedTemplate.model }} übernommen: {{ plannerSelectedTemplate.max_dc_voltage_v }} V.
              </span>
              <span v-if="plannerSelectedIsBatteryInverter && plannerVictronVoltageLimit !== null" class="help font-semibold text-accent-700 dark:text-accent-300">
                Der MultiPlus/Quattro hat keinen PV-Eingang. Es gilt der strengste gewählte Laderegler:
                {{ plannerVictronVoltageLimit }} V DC.
              </span>
            </label>
            <p v-if="plannerMaxSeries && plannerModuleType && voltageLimitKnown" class="mt-2 rounded-lg bg-card px-2.5 py-2 text-[11.5px] font-semibold text-ink">
              Damit passen höchstens {{ plannerMaxSeries }} Module in einen String
              (bei {{ props.site.design_min_temp_c ?? -20 }} °C gerechnet).
            </p>
            <p v-else class="mt-2 text-[10.5px] text-amber-700 dark:text-amber-300">
              Trage Voc und die Spannungsgrenze ein – dann rechnen wir die maximale Modulzahl.
            </p>
            <p v-if="inverterPvLimitText" class="mt-2 rounded-lg border border-line bg-raised/30 px-2.5 py-2 text-[11.5px] leading-relaxed text-ink">
              {{ inverterPvLimitText }}
            </p>
          </div>
        </div>

        <p class="rounded-lg border border-line bg-raised/30 px-3 py-2 text-[10px] leading-relaxed text-faint">
          <b>Werte vor der Montage mit Typenschild/Datenblatt vergleichen.</b>
          Ohne Gewähr – Hersteller-Datenblatt und Montageanleitung haben Vorrang.
          Bei Abweichungen gilt immer der ungünstigere Wert.
        </p>
      </section>

      <!-- Schritt 5 (Teil 1): Module auf Flächen -->
      <section v-else-if="step === 5" class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-ink">Module platzieren</h3>
            <p class="help mt-0.5">
              Fläche antippen, Modultyp wählen, Reihen und Spalten einstellen. Die Vorschau zeigt,
              ob die Module auf die Fläche passen.
            </p>
          </div>
          <span class="chip">{{ nf(totals.kwp, 2) }} kWp · {{ totals.count }} Module</span>
        </div>

        <div
          v-if="targetKwp > 0"
          class="flex flex-wrap items-center justify-between gap-2 rounded-xl border px-3 py-2"
          :class="targetReached
            ? 'border-accent-200 bg-accent-50/60 dark:border-accent-800/60 dark:bg-accent-900/15'
            : 'border-sky-200 bg-sky-50/70 dark:border-sky-900/60 dark:bg-sky-950/25'"
        >
          <div>
            <p class="text-[11.5px] font-semibold" :class="targetReached ? 'text-accent-800 dark:text-accent-200' : 'text-sky-900 dark:text-sky-100'">
              Geplant {{ nf(totals.kwp, 2) }} kWp von Ziel {{ nf(targetKwp, 2) }} kWp
              · {{ totals.count }} von {{ targetModules }} Modulen
            </p>
            <p class="text-[10px] leading-relaxed text-faint">
              <template v-if="targetReached">Ziel erreicht. Du kannst Module verschieben oder das Ziel im Ergebnis neu wählen.</template>
              <template v-else>Noch {{ modulesToTarget }} Modul{{ modulesToTarget === 1 ? '' : 'e' }} verlegen.</template>
              <span v-if="targetBatteryKwh > 0"> · Speicherziel {{ nf(targetBatteryKwh, 1) }} kWh</span>
            </p>
          </div>
          <div class="flex flex-wrap gap-1.5">
            <button type="button" class="btn-secondary btn-xs" :disabled="targetReached" @click="fillToTarget">
              <AppIcon name="modules" :size="12" />
              Bis zum Ziel füllen
            </button>
            <button type="button" class="btn-ghost btn-xs" @click="step = 7">
              <AppIcon name="activity" :size="12" />
              Zum Ergebnis
            </button>
          </div>
        </div>

        <div class="rounded-xl border border-line bg-card p-3">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div class="min-w-0">
              <p class="text-[12px] font-semibold text-ink">Dach nach Vorschlag belegen</p>
              <p class="mt-0.5 text-[10.5px] leading-relaxed text-faint">
                Wir belegen die Flächen nach Ertrag, lassen starken Kaminschatten bevorzugt aus und
                runden auf gültige Strings. Erst „Übernehmen“ ändert die Belegung – „Abbrechen“ lässt alles, wie es ist.
              </p>
            </div>
            <div class="flex flex-wrap gap-1.5">
              <button
                type="button"
                class="btn-secondary btn-sm"
                :disabled="!autoLayoutReady || layoutCompareBusy"
                title="Rechnet mehrere Belegungen mit deinem Verbrauch, Akku und E-Auto durch"
                @click="compareLayoutVariants"
              >
                <AppIcon v-if="layoutCompareBusy" name="refresh" :size="13" class="animate-spin" />
                <AppIcon v-else name="compare" :size="13" />
                Varianten vergleichen
              </button>
              <button
                type="button"
                class="btn-secondary btn-sm"
                :disabled="!autoLayoutReady || autoLayoutBusy"
                @click="previewAutoLayout"
              >
                <AppIcon v-if="autoLayoutBusy" name="refresh" :size="13" class="animate-spin" />
                <AppIcon v-else name="modules" :size="13" />
                Dach nach Vorschlag belegen
              </button>
            </div>
          </div>
          <div v-if="layoutCompare" class="mt-2 overflow-x-auto rounded-lg border border-line">
            <table class="w-full min-w-[640px] text-[10.5px]">
              <thead class="bg-raised/50 text-left text-faint">
                <tr>
                  <th class="px-2 py-1.5 font-semibold">Variante</th>
                  <th class="px-2 py-1.5 font-semibold">Module</th>
                  <th class="px-2 py-1.5 text-right font-semibold">kWp</th>
                  <th class="px-2 py-1.5 text-right font-semibold">Ertrag/Jahr</th>
                  <th class="px-2 py-1.5 text-right font-semibold">Eigenverbr.</th>
                  <th class="px-2 py-1.5 text-right font-semibold">Autarkie</th>
                  <th class="px-2 py-1.5 text-right font-semibold">Ersparnis/Jahr</th>
                  <th class="px-2 py-1.5 text-right font-semibold" title="Mittlerer PV-Ertrag 17–21 Uhr je Tag">Abend Frühj./Herbst</th>
                  <th class="px-2 py-1.5 text-right font-semibold" title="Mittlerer PV-Ertrag 17–21 Uhr je Tag">Abend Sommer</th>
                  <th class="px-2 py-1.5" />
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in layoutCompare.layouts" :key="`cmp-${item.key}`" class="border-t border-line" :class="item.bestSavings ? 'bg-accent-50/60 dark:bg-accent-900/15' : ''">
                  <td class="px-2 py-1.5 font-semibold text-ink">{{ item.label }}<span v-if="item.bestSavings" class="ml-1 text-accent-700 dark:text-accent-300">★</span></td>
                  <td class="px-2 py-1.5 text-muted">{{ item.surfaceText }}</td>
                  <td class="px-2 py-1.5 text-right">{{ nf(item.kwp, 1) }}</td>
                  <td class="px-2 py-1.5 text-right">{{ formatKwh(item.annual_pv_kwh, 0) }}</td>
                  <td class="px-2 py-1.5 text-right">{{ nf(item.self_consumption * 100, 0) }} %</td>
                  <td class="px-2 py-1.5 text-right">{{ nf(item.autarky * 100, 0) }} %</td>
                  <td class="px-2 py-1.5 text-right font-semibold text-ink">{{ formatEur(item.savings_eur) }}</td>
                  <td class="px-2 py-1.5 text-right">{{ nf(item.evening_shoulder_kwh_day, 1) }} kWh</td>
                  <td class="px-2 py-1.5 text-right">{{ nf(item.evening_summer_kwh_day, 1) }} kWh</td>
                  <td class="px-2 py-1.5 text-right">
                    <button type="button" class="btn-secondary btn-xs" @click="previewComparedLayout(item)">Anzeigen</button>
                  </td>
                </tr>
              </tbody>
            </table>
            <p class="border-t border-line px-2 py-1.5 text-[9.5px] leading-snug text-faint">
              Stündlich gerechnet mit deinem Verbrauch (inkl. E-Auto und Warmwasser), Akku {{ nf(layoutCompare.battery_kwh, 0) }} kWh,
              Strompreis {{ nf(layoutCompare.retail_ct_kwh, 1) }} ct, Einspeisung {{ nf(layoutCompare.feed_in_ct_kwh, 1) }} ct, typisches Wetterjahr.
              „Abend“ = PV-Ertrag 17–21 Uhr im Tagesmittel. ★ = höchste Ersparnis. Ohne Investitionskosten – mehr Module kosten mehr.
              „Anzeigen“ lädt die Belegung als Vorschlag; erst „Übernehmen“ ändert etwas.
            </p>
          </div>
          <div class="mt-2 flex flex-wrap items-center gap-1.5" role="group" aria-label="Ziel für den Belegungsvorschlag">
            <button
              type="button"
              class="btn-secondary btn-xs"
              :aria-pressed="autoLayoutTargetMode === 'target'"
              :class="autoLayoutTargetMode === 'target' ? 'ring-2 ring-accent-400' : ''"
              @click="setAutoLayoutTargetMode('target')"
            >
              Bis zum übernommenen Vorschlag
            </button>
            <button
              type="button"
              class="btn-secondary btn-xs"
              :aria-pressed="autoLayoutTargetMode === 'maximize'"
              :class="autoLayoutTargetMode === 'maximize' ? 'ring-2 ring-accent-400' : ''"
              @click="setAutoLayoutTargetMode('maximize')"
            >
              Wechselrichter ausreizen
            </button>
            <span class="text-[10px] leading-relaxed text-faint">
              <template v-if="autoLayoutTargetMode === 'maximize'">
                Maximale elektrisch mögliche Belegung: alle MPPT-Anschlüsse mit der bevorzugten
                Stringlänge, begrenzt durch die WR-Grenze und die Dachfläche. Der stärkere MPPT
                bekommt die ertragreichere Fläche.
              </template>
              <template v-else>
                Belegt bis zum Ziel aus Schritt 1/7 – nicht mehr, als du brauchst.
              </template>
            </span>
          </div>
          <div v-if="!autoLayoutReady" class="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-2 text-[10.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
            <span class="min-w-0 flex-1">
              Noch nicht möglich – es fehlt: {{ autoLayoutMissing.join(' · ') }}.
              <template v-if="autoLayoutTargetMode !== 'maximize' && !(targetKwp > 0)">
                Alternativ: „Wechselrichter ausreizen“ braucht kein Ziel.
              </template>
            </span>
            <button
              v-if="autoLayoutTargetMode !== 'maximize' && !(targetKwp > 0) && step1Result?.recommendation && !step1RecoStale"
              type="button"
              class="btn-primary btn-xs"
              :disabled="applyingVariant"
              @click="applyStep1Suggestion"
            >
              Berechneten Vorschlag übernehmen ({{ nf(Number(step1Result.recommendation?.pv_kwp?.base || 0), 1) }} kWp)
            </button>
          </div>
          <p v-else-if="inverterPvLimitText" class="mt-2 text-[10.5px] leading-relaxed text-muted">
            {{ inverterPvLimitText }}
          </p>

          <div
            v-if="autoLayoutPreview"
            class="mt-3 rounded-xl border border-accent-300 bg-accent-50/50 p-3 dark:border-accent-800/60 dark:bg-accent-900/10"
          >
            <p class="text-[11.5px] font-semibold leading-relaxed text-ink">{{ autoLayoutPreview.summary }}</p>
            <div class="mt-2 overflow-x-auto">
              <table class="data-table min-w-[560px]">
                <thead>
                  <tr>
                    <th>Fläche</th>
                    <th>Vorher</th>
                    <th>Nachher</th>
                    <th>Strings</th>
                    <th>MPPT</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="row in autoLayoutPreview.surfaces"
                    :key="`auto-${row.surfaceId}`"
                    :class="row.mpptOvervoltage ? 'bg-amber-50 dark:bg-amber-950/20' : ''"
                  >
                    <td>
                      <span class="font-semibold text-ink">{{ row.name }}</span>
                      <span class="block text-[10px] text-faint">
                        {{ row.compass }} · {{ Math.round(row.azimuth) }}° / {{ Math.round(row.tilt) }}°
                      </span>
                    </td>
                    <td class="tabular-nums">{{ row.beforeModules }} Module</td>
                    <td class="tabular-nums">
                      <span class="font-semibold">{{ row.afterModules }} Module</span>
                      <span class="block text-[10px] text-faint">
                        {{ nf(row.afterModules * (plannerModuleType?.wp || 410) / 1000, 2) }} kWp
                      </span>
                    </td>
                    <td class="tabular-nums">
                      <template v-if="row.strings > 0">{{ row.strings }} × {{ row.stringLength }}</template>
                      <template v-else>–</template>
                      <span v-if="row.mpptOvervoltage" class="block text-[9.5px] font-semibold text-amber-700 dark:text-amber-300">
                        gelb: Vmp kalt über MPPT-Max
                      </span>
                    </td>
                    <td>{{ row.mpptNames.join(', ') || '–' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div class="mt-2 flex flex-wrap items-start justify-between gap-2">
              <div class="min-w-0 text-[10.5px] leading-relaxed text-muted">
                <p>
                  Vorher {{ nf(autoLayoutPreview.beforeKwp, 2) }} kWp ·
                  Nachher {{ nf(autoLayoutPreview.plannedKwp, 2) }} kWp
                  <template v-if="autoLayoutPreview.targetMode === 'maximize'">
                    (Wechselrichter ausgereizt, elektrisch bis
                    {{ nf(autoLayoutPreview.effectiveTargetKwp, 1) }} kWp).
                  </template>
                  <template v-else>
                    (Ziel {{ nf(autoLayoutPreview.targetKwp, 1) }} kWp).
                  </template>
                </p>
                <ul v-if="autoLayoutPreview.reasons.length" class="mt-1 list-disc space-y-0.5 pl-4">
                  <li v-for="reason in autoLayoutPreview.reasons" :key="reason">{{ reason }}</li>
                </ul>
              </div>
              <div class="flex shrink-0 gap-1.5">
                <button
                  type="button"
                  class="btn-primary btn-sm"
                  :disabled="autoLayoutPreview.plannedModules <= 0"
                  @click="applyAutoLayout"
                >
                  Übernehmen
                </button>
                <button type="button" class="btn-ghost btn-sm" @click="cancelAutoLayout">
                  Abbrechen
                </button>
              </div>
            </div>
          </div>
        </div>

        <div class="rounded-xl border border-line">
          <button type="button" class="flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left" @click="showModuleTypes = !showModuleTypes">
            <span class="text-[12px] font-semibold text-ink">Modultypen</span>
            <AppIcon :name="showModuleTypes ? 'chevron-up' : 'chevron-down'" :size="15" class="text-faint" />
          </button>
          <div v-if="showModuleTypes" class="space-y-2 border-t border-line p-3">
            <div class="overflow-x-auto">
              <table class="data-table min-w-[1050px]">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Leistung (Wp)</th>
                    <th>Breite (m)</th>
                    <th>Höhe (m)</th>
                    <th>Voc (V)</th>
                    <th>Vmp (V)</th>
                    <th>Isc (A)</th>
                    <th>Imp (A)</th>
                    <th>Systemspannung (V)</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="module in planner.module_types" :key="module.id">
                    <td><input v-model="module.name" type="text" class="input input-sm" /></td>
                    <td><input v-model.number="module.wp" type="number" min="50" max="1200" step="5" class="input input-sm w-24" /></td>
                    <td><input v-model.number="module.width_m" type="number" min="0.1" max="5" step="0.01" class="input input-sm w-24" /></td>
                    <td><input v-model.number="module.height_m" type="number" min="0.1" max="5" step="0.01" class="input input-sm w-24" /></td>
                    <td><input v-model.number="module.voc_v" type="number" min="0" step="0.01" class="input input-sm w-24" placeholder="–" /></td>
                    <td><input v-model.number="module.vmp_v" type="number" min="0" step="0.01" class="input input-sm w-24" placeholder="–" /></td>
                    <td><input v-model.number="module.isc_a" type="number" min="0" step="0.01" class="input input-sm w-24" placeholder="–" /></td>
                    <td><input v-model.number="module.imp_a" type="number" min="0" step="0.01" class="input input-sm w-24" placeholder="–" /></td>
                    <td><input v-model.number="module.max_system_voltage_v" type="number" min="1" max="2000" step="10" class="input input-sm w-28" /></td>
                    <td class="text-right">
                      <button type="button" class="icon-btn h-7 w-7 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30" aria-label="Modultyp löschen" @click="removeModuleType(module.id)">
                        <AppIcon name="trash" :size="14" />
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p class="text-[10px] leading-relaxed text-faint">
              Die elektrischen Werte stehen im Datenblatt. Fehlt ein Wert, wird der Punkt bei der
              String-Prüfung grau als „nicht geprüft“ angezeigt.
            </p>
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="text-[10px] font-semibold uppercase tracking-wide text-faint">Vorlagen</span>
              <button
                v-for="template in MODULE_TEMPLATES"
                :key="template.id"
                type="button"
                class="btn-secondary btn-xs"
                @click="addModuleTemplate(template)"
              >
                + {{ template.name }}
              </button>
            </div>
          </div>
        </div>

        <div class="grid gap-4 xl:grid-cols-[300px_minmax(0,1fr)]">
          <div class="space-y-2.5">
            <p class="text-[10.5px] font-semibold uppercase tracking-wide text-faint">Flächen</p>
            <button
              v-for="surface in planner.surfaces"
              :key="surface.id"
              type="button"
              class="w-full rounded-xl border p-2.5 text-left transition"
              :class="surface.id === selectedSurfaceId
                ? 'border-accent-500 bg-accent-50/60 ring-2 ring-accent-500/15 dark:bg-accent-900/15'
                : 'border-line bg-card hover:border-faint/50'"
              @click="selectSurface(surface.id)"
            >
              <div class="flex items-center justify-between gap-2">
                <span class="truncate text-[12px] font-semibold text-ink">{{ surface.name }}</span>
                <span class="flex shrink-0 items-center gap-1.5">
                  <span :class="surfaceBadgeClass(surfaceStatus(surface.id).tone)">{{ surfaceStatus(surface.id).label }}</span>
                  <span class="chip">{{ surfaceKindLabel(surface.kind) }}</span>
                </span>
              </div>
              <div class="mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[10px] text-faint">
                <span>{{ compassName(surface.azimuth) }} {{ Math.round(surface.azimuth) }}° / {{ Math.round(surface.tilt) }}°</span>
                <span>{{ surfaceModuleGrid(planner, surface).count }} Module</span>
                <span>{{ nf(surfaceKwp(surface), 2) }} kWp</span>
                <span v-if="surface.mppt_id" class="text-accent-700 dark:text-accent-300">MPPT</span>
              </div>
              <p class="mt-1 text-[10px] leading-relaxed" :class="surfaceMessageClass(surfaceStatus(surface.id).tone)">
                {{ surfaceStatus(surface.id).message }}
              </p>
              <p v-if="!surface.polygon_local" class="mt-1 text-[10px] text-amber-700 dark:text-amber-300">Keine Fläche hinterlegt.</p>
            </button>

            <div class="rounded-xl border border-dashed border-line bg-card p-3">
              <p class="text-[11px] font-semibold text-ink">Zaun/Freifläche anlegen</p>
              <div class="mt-2 space-y-2">
                <input v-model="freeForm.name" type="text" class="input input-sm" aria-label="Name der freien Fläche" placeholder="z. B. Gartenzaun" />
                <div class="segmented w-full" role="group" aria-label="Art der freien Fläche">
                  <button type="button" class="flex-1" :aria-pressed="freeForm.kind === 'wall'" @click="freeForm.kind = 'wall'">Wand/Zaun</button>
                  <button type="button" class="flex-1" :aria-pressed="freeForm.kind === 'ground'" @click="freeForm.kind = 'ground'">Freifläche</button>
                </div>
                <div class="grid grid-cols-2 gap-2">
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Breite (m)</span>
                    <input v-model.number="freeForm.width" type="number" min="0.5" max="100" step="0.5" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Höhe (m)</span>
                    <input v-model.number="freeForm.height" type="number" min="0.5" max="20" step="0.5" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Azimut (°)</span>
                    <input v-model.number="freeForm.azimuth" type="number" min="0" max="360" step="1" class="input input-sm" />
                  </label>
                  <label class="block">
                    <span class="label mb-1 text-[10px]">Neigung (°)</span>
                    <input v-model.number="freeForm.tilt" type="number" min="0" max="90" step="1" class="input input-sm" />
                  </label>
                </div>
                <button type="button" class="btn-secondary btn-sm w-full" @click="addFree">
                  <AppIcon name="plus" :size="13" />
                  Fläche hinzufügen
                </button>
              </div>
            </div>

            <div v-if="thumbPlan && thumbAerial.images.length" class="sticky top-2 rounded-xl border border-line bg-card p-2">
              <div class="mb-1 flex items-center justify-between gap-2">
                <p class="text-[11px] font-semibold text-ink">Luftbild deines Dachs</p>
                <label class="inline-flex items-center gap-1 text-[9.5px] text-muted">
                  <input v-model="thumbOutline" type="checkbox" class="h-3 w-3 rounded accent-accent-600" />
                  Umriss
                </label>
              </div>
              <svg :viewBox="`0 0 ${THUMB_W} ${THUMB_H}`" class="block w-full rounded-lg" role="img" aria-label="Luftbild des Dachs (Norden oben)">
                <image v-for="tile in thumbAerial.images" :key="`t-${tile.key}`" :href="tile.href" :x="tile.x" :y="tile.y" :width="tile.width" :height="tile.height" preserveAspectRatio="none" />
                <polygon
                  v-if="thumbOutline"
                  :points="thumbPlan.points.map((point) => point.join(',')).join(' ')"
                  fill="none"
                  stroke="#facc15"
                  stroke-width="1"
                  stroke-dasharray="3 2"
                />
              </svg>
              <p class="mt-1 text-[9px] leading-snug text-faint">
                Norden oben, wie die Draufsicht. Dachfenster, Kamin oder Lüfter hier suchen und in der
                Modulansicht das Modul darüber anklicken (= weglassen) – oder in Schritt 3 als Hindernis eintragen.
                {{ thumbAerial.attribution }}
              </p>
            </div>
          </div>

          <div v-if="selectedSurface && selectedGrid" class="space-y-3">
            <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              <label class="block">
                <span class="label mb-1 text-[10px]">Name</span>
                <input v-model="selectedSurface.name" type="text" class="input input-sm" />
              </label>
              <label class="block">
                <span class="label mb-1 text-[10px]">Modultyp</span>
                <select v-model="selectedSurface.module_type_id" class="select input-sm">
                  <option :value="null">– bitte wählen –</option>
                  <option v-for="module in planner.module_types" :key="module.id" :value="module.id">
                    {{ module.name }}
                  </option>
                </select>
              </label>
              <div class="block">
                <span class="label mb-1 text-[10px]">Ausrichtung</span>
                <div class="flex items-center gap-2">
                  <input v-model.number="selectedSurface.azimuth" type="number" min="0" max="360" step="1" class="input input-sm w-20" :disabled="(selectedSurface.kind === 'roof' && selectedSurfaceRoofType !== 'flat') || (selectedSurface.mount === 'eastwest' && /flat_2$/.test(selectedSurface.id))" />
                  <input v-model.number="selectedSurface.tilt" type="number" min="0" max="90" step="1" class="input input-sm w-20" :disabled="(selectedSurface.kind === 'roof' && selectedSurfaceRoofType !== 'flat') || (selectedSurface.mount === 'eastwest' && /flat_2$/.test(selectedSurface.id))" />
                  <span class="text-[10px] text-faint">Azimut / Neigung</span>
                </div>
              </div>
            </div>

            <div v-if="selectedRack" class="space-y-3 rounded-xl border border-line bg-raised/40 p-3 text-[11.5px]">
              <div class="flex flex-wrap items-baseline justify-between gap-2">
                <p class="font-semibold text-ink">{{ selectedRack.eastwest ? 'Ost-West-Doppelreihen' : 'Süd-Aufständerung' }} · Reihenabstand {{ fmt(selectedRack.pitch, 2) }} m</p>
                <p class="text-[10.5px] text-faint">Modultiefe {{ fmt(selectedRack.depth, 2) }} m · Höhe {{ fmt(selectedRack.rise, 2) }} m</p>
              </div>
              <div class="flex flex-wrap items-end gap-3">
                <label v-if="!selectedRack.eastwest" class="block">
                  <span class="label mb-1 text-[10px]">Grenzwinkel (°)</span>
                  <input v-model.number="selectedSurface.rack_limit_angle_deg" type="number" min="5" max="60" step="0.5" class="input input-sm w-24" />
                </label>
                <label v-if="selectedRack.eastwest" class="block">
                  <span class="label mb-1 text-[10px]">Gang zwischen Doppelreihen (m)</span>
                  <input v-model.number="selectedSurface.rack_aisle_m" type="number" min="0" max="5" step="0.05" class="input input-sm w-24" :placeholder="fmt(selectedRack.aisle, 2)" />
                </label>
                <p class="help flex-1">
                  <template v-if="!selectedRack.eastwest">Bis zu dieser Sonnenhöhe bleibt die nächste Reihe schattenfrei. Vorbelegt mit der Mittagssonne am 21. Dezember an deinem Standort ({{ fmt(selectedRackWinterAngle, 1) }}°). Größer = engere Reihen, mehr Module, aber mehr Winterschatten.</template>
                  <template v-else>Die West-Fläche übernimmt Ausrichtung, Neigung und Raster der Ost-Fläche automatisch.</template>
                </p>
              </div>
              <p v-if="selectedRackYield">Reihenverschattung im Jahr: ca. <b>{{ fmt(selectedRackYield.rowLossPct, 1) }} %</b> des Ertrags.</p>
              <div v-if="flatMountComparison.length" class="overflow-x-auto">
                <table class="w-full text-left text-[11px]">
                  <thead class="text-[10px] uppercase tracking-wide text-faint">
                    <tr><th class="py-1 pr-2">Variante</th><th class="py-1 pr-2 text-right">Module</th><th class="py-1 pr-2 text-right">kWp</th><th class="py-1 pr-2 text-right">kWh/kWp</th><th class="py-1 pr-2 text-right">Jahresertrag</th><th></th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in flatMountComparison" :key="item.key" class="border-t border-line/70" :class="(selectedRack.eastwest ? 'eastwest' : 'south') === item.key ? 'font-semibold text-ink' : 'text-muted'">
                      <td class="py-1 pr-2">{{ item.label }} {{ fmt(item.tilt, 0) }}°</td>
                      <td class="py-1 pr-2 text-right tabular-nums">{{ item.modules }}</td>
                      <td class="py-1 pr-2 text-right tabular-nums">{{ fmt(item.kwp, 1) }}</td>
                      <td class="py-1 pr-2 text-right tabular-nums">{{ fmt(item.kwhPerKwp, 0) }}</td>
                      <td class="py-1 pr-2 text-right tabular-nums">{{ fmt(item.annualKwh, 0) }} kWh</td>
                      <td class="py-1 text-right">
                        <button v-if="(selectedRack.eastwest ? 'eastwest' : 'south') !== item.key" type="button" class="btn-ghost btn-xs" @click="setFlatMount(item.key)">wechseln</button>
                        <span v-else class="text-[10px] text-accent-700 dark:text-accent-300">gewählt</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
                <p class="help mt-1">Grobe Schätzung bei voll belegter Fläche (Klarhimmel-Modell, Reihenverschattung eingerechnet), nur zum Vergleich der Varianten. Ost-West liefert zudem morgens und abends mehr – das hilft beim Eigenverbrauch.</p>
              </div>
            </div>

            <div v-if="selectedGrid.count === 0" class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-sky-200 bg-sky-50/70 px-3 py-2.5 text-[11.5px] leading-relaxed text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-100">
              <p>
                Diese Fläche ist noch leer. Mit „Passend füllen“ legen wir die Module passend aufs Dach –
                oder du stellst Reihen und Spalten selbst ein.
              </p>
              <button type="button" class="btn-primary btn-xs" @click="fillSurface">
                <AppIcon name="modules" :size="12" />
                Passend füllen
              </button>
            </div>

            <div class="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-raised/40 p-3">
              <div class="flex items-center gap-2">
                <span class="text-[11px] font-semibold text-muted">Hoch/Quer</span>
                <div class="segmented" role="group" aria-label="Modulausrichtung">
                  <button type="button" :aria-pressed="selectedSurface.orientation === 'portrait'" @click="changeOrientation(selectedSurface, 'portrait')">Hoch</button>
                  <button type="button" :aria-pressed="selectedSurface.orientation === 'landscape'" @click="changeOrientation(selectedSurface, 'landscape')">Quer</button>
                </div>
              </div>
              <label class="block min-w-[110px] flex-1">
                <span class="flex justify-between text-[10.5px] font-semibold text-muted">
                  <span>Reihen</span><span class="tabular-nums text-ink">{{ selectedSurface.rows }}</span>
                </span>
                <input v-model.number="selectedSurface.rows" type="range" min="0" max="60" step="1" class="range mt-1" aria-label="Modulreihen" />
              </label>
              <label class="block min-w-[110px] flex-1">
                <span class="flex justify-between text-[10.5px] font-semibold text-muted">
                  <span>Spalten</span><span class="tabular-nums text-ink">{{ selectedSurface.cols }}</span>
                </span>
                <input v-model.number="selectedSurface.cols" type="range" min="0" max="60" step="1" class="range mt-1" aria-label="Modulspalten" />
              </label>
              <button type="button" class="btn-secondary btn-xs" @click="fillSurface">
                <AppIcon name="modules" :size="12" />
                Passend füllen
              </button>
            </div>

            <div class="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-card p-3">
              <label class="block w-28">
                <span class="label mb-0.5 text-[10px]">Randabstand (m)</span>
                <input v-model.number="selectedSurface.edge_margin_m" type="number" min="0" max="5" step="0.05" class="input input-sm" />
              </label>
              <div class="min-w-[180px] flex-1">
                <span class="text-[10.5px] font-semibold text-muted">Raster verschieben</span>
                <div class="mt-1 space-y-1">
                  <div class="flex items-center gap-1">
                    <span class="w-8 text-[10px] text-faint">X</span>
                    <button type="button" class="btn-secondary btn-xs" :aria-label="'Raster nach links'" @click="shiftGrid(selectedSurface, 'x', -0.1)">−10 cm</button>
                    <span class="min-w-14 text-center text-[10.5px] tabular-nums text-ink">{{ fmt(selectedSurface.grid_offset_x_m, 2) }} m</span>
                    <button type="button" class="btn-secondary btn-xs" :aria-label="'Raster nach rechts'" @click="shiftGrid(selectedSurface, 'x', 0.1)">+10 cm</button>
                  </div>
                  <div class="flex items-center gap-1">
                    <span class="w-8 text-[10px] text-faint">Y</span>
                    <button type="button" class="btn-secondary btn-xs" :aria-label="'Raster nach unten'" @click="shiftGrid(selectedSurface, 'y', -0.1)">−10 cm</button>
                    <span class="min-w-14 text-center text-[10.5px] tabular-nums text-ink">{{ fmt(selectedSurface.grid_offset_y_m, 2) }} m</span>
                    <button type="button" class="btn-secondary btn-xs" :aria-label="'Raster nach oben'" @click="shiftGrid(selectedSurface, 'y', 0.1)">+10 cm</button>
                  </div>
                </div>
              </div>
              <button type="button" class="btn-secondary btn-xs" @click="centerGrid(selectedSurface)">
                <AppIcon name="reset" :size="12" />
                Zentrieren
              </button>
            </div>

            <div class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-raised/40 px-3 py-2">
              <p class="text-[10.5px] leading-relaxed text-faint">
                <b class="text-ink">{{ selectedGrid.rasterCount }}</b> von {{ selectedGrid.totalCells }} Rasterzellen belegt.
                <span v-if="selectedGrid.blockedCount"> {{ selectedGrid.blockedCount }} passen nicht – davon {{ selectedGrid.clippedCount }} außerhalb der Dachfläche, {{ selectedGrid.excludedCount }} von dir weggelassen, {{ selectedGrid.obstacleCount }} durch Hindernisse.</span>
                <span v-if="selectedGrid.freeCount || selectedGrid.invalidFreeCount" class="block text-ink">
                  {{ selectedGrid.freeCount }} freie{{ selectedGrid.freeCount === 1 ? 's Modul' : ' Module' }} gezählt
                  <span v-if="selectedGrid.invalidFreeCount" class="text-red-600 dark:text-red-400">
                    · {{ selectedGrid.invalidFreeCount }} ungültig
                  </span>
                </span>
              </p>
              <button type="button" class="btn-ghost btn-xs" :disabled="!selectedSurface.excluded_cells?.length" @click="resetExcludedCells(selectedSurface)">
                <AppIcon name="reset" :size="12" />
                Alle wieder einsetzen
              </button>
            </div>
            <p class="rounded-lg border border-accent-200 bg-accent-50/60 px-3 py-1.5 text-[10.5px] leading-relaxed text-accent-900 dark:border-accent-800/60 dark:bg-accent-900/15 dark:text-accent-100">
              Tipp: Modul anklicken, um es wegzulassen (z. B. Dachfenster). Noch einmal anklicken setzt es wieder ein.
              Ziehen verschiebt ein Modul als freies Modul – so kannst du zwei fehlende Module an anderer Stelle ergänzen.
            </p>

            <div class="grid gap-2 sm:grid-cols-4">
              <div class="rounded-lg border border-line bg-card p-2">
                <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Module</p>
                <p class="mt-0.5 text-lg font-semibold text-ink">{{ selectedGrid.count }}</p>
              </div>
              <div class="rounded-lg border border-line bg-card p-2">
                <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Leistung</p>
                <p class="mt-0.5 text-lg font-semibold text-ink">{{ nf(selectedGrid.kwp, 2) }} <span class="text-[10px] font-medium text-faint">kWp</span></p>
              </div>
              <div class="rounded-lg border border-line bg-card p-2">
                <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Fläche</p>
                <p class="mt-0.5 text-[12px] font-semibold text-ink">{{ fmt(selectedGrid.availableWidth) }} × {{ fmt(selectedGrid.availableHeight) }} m</p>
              </div>
              <div class="rounded-lg border p-2" :class="selectedGrid.fits ? 'border-accent-200 bg-accent-50/60 dark:border-accent-800/60 dark:bg-accent-900/15' : 'border-red-200 bg-red-50/70 dark:border-red-900/50 dark:bg-red-950/25'">
                <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Passt?</p>
                <p class="mt-0.5 text-[12px] font-semibold" :class="selectedGrid.fits ? 'text-accent-800 dark:text-accent-200' : 'text-red-700 dark:text-red-300'">
                  {{ selectedGrid.fits ? 'Ja' : 'Nein – zu groß' }}
                </p>
              </div>
            </div>
            <div v-if="selectedSurfaceStrings.length" class="grid gap-2" :class="selectedSurfaceStrings.length > 1 ? 'sm:grid-cols-2' : ''">
              <div
                v-for="item in selectedSurfaceStrings"
                :key="`sum-${item.key}`"
                class="rounded-lg border border-line bg-card p-2"
              >
                <p class="flex items-center gap-1.5 text-[10.5px] font-semibold text-ink">
                  <span class="inline-block h-3 w-3 rounded-sm" :style="{ background: item.color }" />
                  String {{ item.index + 1 }}<span v-if="item.mppt" class="font-normal text-faint">· {{ item.mppt }}</span>
                </p>
                <p class="mt-1 text-[11px] text-ink">
                  <b>{{ item.modules }}</b> Module · <b>{{ nf(item.kwp, 2) }}</b> kWp
                </p>
                <p class="mt-0.5 text-[10.5px] leading-snug text-muted">
                  <template v-if="item.vmpStc">
                    Stringspannung (MPP) ca. <b class="text-ink">{{ nf(item.vmpStc, 0) }} V</b> bei 25 °C,
                    {{ nf(item.vmpHot, 0) }} V bei {{ item.tHot }} °C Zelle ·
                  </template>
                  <template v-if="item.vocCold">Leerlauf max. <b class="text-ink">{{ nf(item.vocCold, 0) }} V</b> bei {{ item.tMin }} °C</template>
                  <template v-if="!item.vmpStc && !item.vocCold">Spannung: Moduldaten (Voc/Vmp) fehlen.</template>
                </p>
              </div>
            </div>
            <div v-if="selectedSurfaceStrings.length > 1" class="flex flex-wrap items-center gap-1.5 rounded-lg border border-line bg-raised/30 px-2 py-1.5">
              <span class="text-[10.5px] font-semibold text-ink">Klick auf ein Modul gehört zu:</span>
              <button
                type="button"
                class="rounded-full border px-2.5 py-0.5 text-[10.5px] font-semibold transition"
                :class="stringBrush === null ? 'border-accent-500 bg-accent-50 text-accent-800 dark:bg-accent-950/40 dark:text-accent-200' : 'border-line text-muted hover:text-ink'"
                @click="stringBrush = null"
              >
                Automatisch
              </button>
              <button
                v-for="item in selectedSurfaceStrings"
                :key="`brush-${item.key}`"
                type="button"
                class="flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[10.5px] font-semibold transition"
                :class="stringBrush === item.key ? 'border-ink text-ink ring-2 ring-offset-1 ring-offset-card' : 'border-line text-muted hover:text-ink'"
                :style="stringBrush === item.key ? { '--tw-ring-color': item.color } : undefined"
                @click="stringBrush = item.key"
              >
                <span class="inline-block h-3 w-3 rounded-sm" :style="{ background: item.color }" />
                String {{ item.index + 1 }}
              </button>
              <span class="basis-full text-[9.5px] leading-snug text-faint">
                <template v-if="stringBrush">
                  Leeres Feld anklicken = Modul in diesen String setzen · Modul eines anderen Strings anklicken =
                  umhängen · eigenes Modul anklicken = entfernen.
                </template>
                <template v-else>
                  Die Farben zeigen, welches Modul zu welchem String gehört. Wähle einen String, um Module gezielt
                  zuzuordnen (z. B. links und rechts vom Kamin).
                </template>
              </span>
            </div>
            <p v-if="!selectedGrid.fits" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11px] leading-relaxed text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
              Die Module sind {{ fmt(selectedGrid.gridWidth) }} × {{ fmt(selectedGrid.gridHeight) }} m groß,
              die Fläche bietet {{ fmt(selectedGrid.availableWidth) }} × {{ fmt(selectedGrid.availableHeight) }} m.
              Weniger Reihen/Spalten, „Quer“ oder eine größere Fläche hilft.
            </p>

            <div v-if="housePlan && planModules.length" class="rounded-xl border border-line bg-raised/30 p-2">
              <div class="mb-1 px-1 text-[10.5px] font-semibold text-muted">So liegen die Module auf deinem Dach (Draufsicht, Norden oben)</div>
              <svg :viewBox="`0 0 ${PLAN_W} ${PLAN_H}`" class="mx-auto block max-h-[300px] w-full" role="img" aria-label="Draufsicht mit Modulen">
                <polygon :points="housePlan.points.map((point) => point.join(',')).join(' ')" fill="#e2e8f0" stroke="#475569" stroke-width="2" class="dark:fill-slate-700" />
                <polygon
                  v-for="area in planSurfaceAreas"
                  :key="`m3-${area.id}`"
                  :points="area.points"
                  :fill="area.id === selectedSurfaceId ? '#22c55e' : '#94a3b8'"
                  :fill-opacity="area.id === selectedSurfaceId ? 0.32 : 0.12"
                  :stroke="area.id === selectedSurfaceId ? '#16a34a' : '#64748b'"
                  :stroke-width="area.id === selectedSurfaceId ? 2.5 : 1"
                  class="cursor-pointer"
                  @click="selectSurface(area.id)"
                ><title>{{ planner.surfaces.find((surface) => surface.id === area.id)?.name || 'Fläche' }} – anklicken zum Auswählen</title></polygon>
                <polygon v-for="module in planModules" :key="`m3-${module.key}`" :points="module.points" :fill="module.freeId && module.valid === false ? '#ef4444' : moduleStringColor(module.surfaceId, module.freeId ? `free:${module.freeId}` : `cell:${module.row}:${module.col}`)" fill-opacity="0.85" stroke="#ffffff" stroke-opacity="0.6" stroke-width="0.6" class="cursor-pointer" @click="module.freeId ? selectPlanFreeModule(module) : togglePlanModule(module)" />
                <g v-for="obstacle in planObstacles" :key="`m3-obstacle-${obstacle.id}`">
                  <polygon :points="obstacle.points" fill="#ef4444" fill-opacity="0.3" stroke="#b91c1c" stroke-width="1" stroke-dasharray="2 1.5" />
                  <text :x="obstacle.cx" :y="obstacle.cy" text-anchor="middle" class="fill-red-900 text-[7px] font-semibold dark:fill-red-100">{{ obstacle.title }}</text>
                </g>
                <line v-for="(ridge, ridgeIndex) in planRidges" :key="`m3-ridge-${ridgeIndex}`" :x1="ridge.x1" :y1="ridge.y1" :x2="ridge.x2" :y2="ridge.y2" stroke="#0f172a" stroke-width="2" class="dark:stroke-slate-100" />
                <line v-for="(line, lineIndex) in planHipValleyLines" :key="`m3-hip-valley-${lineIndex}`" :x1="line.x1" :y1="line.y1" :x2="line.x2" :y2="line.y2" stroke="#64748b" stroke-width="1" stroke-dasharray="4 2" class="dark:stroke-slate-400" />
              </svg>
            </div>

            <div
              ref="surfaceViewRef"
              tabindex="0"
              class="rounded-xl border border-line bg-raised/30 p-2 outline-none focus:ring-2 focus:ring-accent-400"
              @keydown="handleSurfaceKeydown"
            >
              <div class="mb-1 flex flex-wrap items-center justify-between gap-2 px-1">
                <span class="text-[10.5px] font-semibold text-muted">{{ selectedSurface.kind === 'roof' ? 'Blick senkrecht auf die Dachfläche (oben First, unten Traufe)' : 'Frontansicht der Fläche' }} · Module</span>
                <div class="flex items-center gap-1.5">
                  <span class="text-[10px] text-faint">{{ selectedSurface.name }}</span>
                  <label class="flex items-center gap-1 text-[10px] text-muted" title="Gestrichelt: Verschaltung Modul zu Modul, rot + und schwarz − = Anschluss zum Wechselrichter">
                    <input v-model="showWiring" type="checkbox" />
                    Verkabelung
                  </label>
                  <button type="button" class="btn-secondary btn-xs" :disabled="!undoStack.length" title="Letzte Änderung rückgängig (Strg+Z)" @click="undoLast">
                    <AppIcon name="reset" :size="12" />
                    Rückgängig
                  </button>
                </div>
              </div>
              <svg
                ref="surfaceSvgRef"
                :viewBox="surfacePreview.viewBox"
                class="max-h-[340px] w-full"
                style="touch-action: none"
                role="img"
                aria-label="Modulvorschau der Fläche"
                @pointerdown="focusSurfaceView"
                @pointermove="moveSurfacePointer"
                @pointerup="endSurfacePointer"
                @pointercancel="cancelSurfacePointer"
              >
                <defs>
                  <clipPath id="planner-shadow-clip">
                    <polygon :points="surfacePreview.points" />
                  </clipPath>
                </defs>
                <polygon
                  :points="surfacePreview.points"
                  fill="rgba(148,163,184,0.22)"
                  stroke="#94a3b8"
                  stroke-width="0.04"
                  class="cursor-copy"
                  @click="handleSurfaceBackgroundClick"
                />
                <g v-for="module in surfacePreview.modules" :key="`${module.row}-${module.col}`">
                  <title v-if="module.shadow && module.shadow.level !== 'none'">{{ shadowTooltipFor(module.shadow) }}</title>
                  <rect
                    v-if="module.state === 'usable'"
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    :fill="moduleStringColor(selectedSurface.id, `cell:${module.row}:${module.col}`)"
                    fill-opacity="0.78"
                    :stroke="shadowStroke(module.shadow) || '#ffffff'"
                    :stroke-width="module.shadow && module.shadow.level !== 'none' ? 0.07 : 0.02"
                    class="cursor-pointer"
                    @pointerdown.stop="startCellDrag(module, $event)"
                    @click="handleCellClick(selectedSurface, module)"
                  />
                  <rect
                    v-else-if="module.state === 'excluded'"
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    fill="#ffffff"
                    fill-opacity="0.65"
                    stroke="#f59e0b"
                    stroke-width="0.035"
                    stroke-dasharray="0.09 0.06"
                    class="cursor-pointer"
                    @pointerdown.stop="startCellDrag(module, $event)"
                    @click="handleCellClick(selectedSurface, module)"
                  />
                  <rect
                    v-else-if="module.state === 'clipped'"
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    fill="#e2e8f0"
                    fill-opacity="0.25"
                    stroke="#94a3b8"
                    stroke-width="0.025"
                    stroke-dasharray="0.08 0.07"
                  />
                  <rect
                    v-else-if="module.state === 'obstacle'"
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    fill="#ffffff"
                    fill-opacity="0.7"
                    stroke="#ef4444"
                    stroke-width="0.03"
                    stroke-dasharray="0.08 0.07"
                  />
                  <rect
                    v-else
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    fill="#e2e8f0"
                    fill-opacity="0.3"
                    stroke="#94a3b8"
                    stroke-width="0.025"
                    stroke-dasharray="0.08 0.07"
                  />
                  <g v-if="module.shadow && module.shadow.level !== 'none'" pointer-events="none">
                    <circle
                      :cx="module.x + module.width - 0.09"
                      :cy="module.y + 0.09"
                      r="0.075"
                      :fill="module.shadow.level === 'red' ? '#dc2626' : '#f59e0b'"
                      stroke="#ffffff"
                      stroke-width="0.015"
                    />
                    <text
                      :x="module.x + module.width - 0.09"
                      :y="module.y + 0.09"
                      text-anchor="middle"
                      dominant-baseline="central"
                      font-size="0.11"
                      font-weight="700"
                      fill="#ffffff"
                    >!</text>
                  </g>
                </g>
                <g v-for="wire in surfaceWiring" :key="`wire-${wire.index}`" pointer-events="none">
                  <polyline :points="wire.points" fill="none" stroke="#0f172a" stroke-opacity="0.55" :stroke-width="wire.radius * 0.55" stroke-linejoin="round" />
                  <polyline :points="wire.points" fill="none" stroke="#ffffff" :stroke-width="wire.radius * 0.28" stroke-dasharray="0.12 0.08" stroke-linejoin="round" />
                  <circle :cx="wire.plus[0]" :cy="wire.plus[1]" :r="wire.radius" fill="#dc2626" stroke="#ffffff" stroke-width="0.02" />
                  <text :x="wire.plus[0]" :y="wire.plus[1]" text-anchor="middle" dominant-baseline="central" :font-size="wire.radius * 1.5" font-weight="700" fill="#ffffff">+</text>
                  <circle :cx="wire.minus[0]" :cy="wire.minus[1]" :r="wire.radius" fill="#111827" stroke="#ffffff" stroke-width="0.02" />
                  <text :x="wire.minus[0]" :y="wire.minus[1]" text-anchor="middle" dominant-baseline="central" :font-size="wire.radius * 1.5" font-weight="700" fill="#ffffff">−</text>
                </g>
                <g
                  v-for="item in surfacePreview.freeModules"
                  :key="`free-${item.id}`"
                  class="cursor-move"
                  @pointerdown.stop="startFreeDrag(item.module, $event)"
                >
                  <title v-if="!item.valid">Wird nicht gezählt: {{ freeReasonText(item.reasons) }}. Verschieben oder mit Entf löschen.</title>
                  <title v-else-if="item.shadow && item.shadow.level !== 'none'">{{ shadowTooltipFor(item.shadow) }}</title>
                  <polygon
                    :points="item.points"
                    :fill="item.valid ? '#1d4ed8' : '#ef4444'"
                    :fill-opacity="item.valid ? 0.8 : 0.28"
                    :stroke="selectedFreeModuleId === item.id
                      ? '#f59e0b'
                      : (shadowStroke(item.shadow) || (item.valid ? '#ffffff' : '#b91c1c'))"
                    :stroke-width="selectedFreeModuleId === item.id
                      ? 0.06
                      : (item.shadow && item.shadow.level !== 'none' ? 0.07 : 0.025)"
                    :stroke-dasharray="item.valid ? undefined : '0.1 0.06'"
                  />
                  <g v-if="item.shadow && item.shadow.level !== 'none'" pointer-events="none">
                    <circle
                      :cx="item.cx + 0.22"
                      :cy="item.cy + 0.22"
                      r="0.075"
                      :fill="item.shadow.level === 'red' ? '#dc2626' : '#f59e0b'"
                      stroke="#ffffff"
                      stroke-width="0.015"
                    />
                    <text
                      :x="item.cx + 0.22"
                      :y="item.cy + 0.22"
                      text-anchor="middle"
                      dominant-baseline="central"
                      font-size="0.11"
                      font-weight="700"
                      fill="#ffffff"
                    >!</text>
                  </g>
                </g>
                <polygon
                  v-if="dragPreview"
                  :points="dragPreview.points"
                  :fill="dragPreview.valid ? 'rgba(34,197,94,0.35)' : 'rgba(239,68,68,0.3)'"
                  :stroke="dragPreview.valid ? '#16a34a' : '#dc2626'"
                  stroke-width="0.05"
                  stroke-dasharray="0.12 0.08"
                  pointer-events="none"
                />
                <g
                  v-if="showShadow && shadowOverlay.length"
                  clip-path="url(#planner-shadow-clip)"
                  pointer-events="none"
                >
                  <polygon
                    v-for="item in shadowOverlay"
                    :key="`shadow-${item.obstacleId}`"
                    :points="item.points"
                    fill="#334155"
                    :fill-opacity="shadowPreview?.weak ? 0.12 : 0.32"
                    stroke="#1e293b"
                    stroke-width="0.03"
                    stroke-dasharray="0.12 0.08"
                  />
                </g>
                <g
                  v-for="item in surfacePreview.obstacles"
                  :key="`obstacle-${item.id}`"
                  class="cursor-move"
                  @pointerdown.prevent.stop="startObstacleDrag(item.obstacle, $event)"
                >
                  <polygon
                    :points="item.points"
                    fill="#ef4444"
                    fill-opacity="0.28"
                    stroke="#b91c1c"
                    stroke-width="0.035"
                    stroke-dasharray="0.1 0.06"
                  />
                  <text
                    :x="item.cx"
                    :y="item.cy + 0.05"
                    text-anchor="middle"
                    dominant-baseline="auto"
                    font-size="0.16"
                    font-weight="600"
                    pointer-events="none"
                    class="fill-red-900 dark:fill-red-100"
                    paint-order="stroke"
                    stroke="rgba(255,255,255,0.75)"
                    stroke-width="0.03"
                  >{{ item.obstacle.label || 'Hindernis' }}</text>
                </g>
              </svg>
              <p v-if="surfacePreview.tooMany" class="mt-1 px-1 text-[10.5px] text-amber-700 dark:text-amber-300">
                Sehr viele Module – die Vorschau ist vereinfacht.
              </p>
              <p class="mt-1 px-1 text-[10px] leading-relaxed text-faint">
                Blau = belegt, gestrichelt = weggelassen oder außerhalb der Dachfläche. Rot schraffiert = Hindernis (per Maus oder Finger verschiebbar).
                Rot/gelb umrandet = Modul mit spürbarem Schatten (Tooltip mit Zahlen). Grau = aktueller Schattenwurf.
                Rot umrandet = freies Modul außerhalb oder überlappend.
              </p>
              <p class="mt-1 px-1 text-[10px] leading-relaxed text-faint">
                Klick = Modul weglassen/einsetzen · Klick auf freie Stelle = Modul hinzufügen ·
                Ziehen = Modul verschieben · R = drehen · Entf = löschen
              </p>
              <p class="px-1 text-[10px] leading-relaxed text-faint">
                Alt beim Ziehen = ohne Einrasten · Pfeiltasten = 1 cm (Umschalt = 10 cm) · Esc = Auswahl aufheben
              </p>
              <p v-if="selectedGrid.invalidFreeCount" class="mt-1 px-1 text-[10.5px] font-semibold text-red-600 dark:text-red-400">
                {{ selectedGrid.invalidFreeCount }} frei gesetzte{{ selectedGrid.invalidFreeCount === 1 ? 's Modul wird' : ' Module werden' }} nicht gezählt (rot/hellrosa): {{ freeReasonText([...new Set(selectedGrid.freeModules.filter((m) => !m.valid).flatMap((m) => m.reasons))]) }}. Verschieben, löschen oder die Zelle per Klick wieder einsetzen.
              </p>

              <div class="mt-2 rounded-lg border border-line bg-card p-2.5">
                <div class="flex flex-wrap items-center gap-2">
                  <button type="button" class="btn-secondary btn-xs" @click="addFreeModule">
                    <AppIcon name="plus" :size="12" />
                    Modul hinzufügen
                  </button>
                  <button
                    v-if="selectedSurface.free_modules?.length"
                    type="button"
                    class="btn-ghost btn-xs text-red-600 dark:text-red-400"
                    @click="confirmDeleteFree = !confirmDeleteFree"
                  >
                    <AppIcon name="trash" :size="12" />
                    Alle freien Module löschen
                  </button>
                  <span class="text-[10px] text-faint">
                    {{ selectedSurface.free_modules?.length || 0 }} freie Module
                  </span>
                </div>

                <div v-if="selectedFreeModule" class="mt-2 rounded-md border border-accent-300 bg-accent-50/50 p-2 dark:border-accent-800/60 dark:bg-accent-900/10">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <span class="text-[10.5px] font-semibold text-ink">
                      Ausgewähltes Modul · {{ freeOrientationLabel(selectedFreeModule.orientation) }}
                    </span>
                    <div class="flex flex-wrap gap-1.5">
                      <button type="button" class="btn-secondary btn-xs" @click="rotateSelectedFreeModule">
                        <AppIcon name="refresh" :size="12" />
                        Drehen (hoch/quer)
                      </button>
                      <button type="button" class="btn-ghost btn-xs text-red-600 dark:text-red-400" @click="deleteSelectedFreeModule">
                        <AppIcon name="trash" :size="12" />
                        Löschen
                      </button>
                    </div>
                  </div>
                  <div class="mt-2 grid grid-cols-2 gap-2">
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Abstand links (cm)</span>
                      <input :value="freeLeftCm(selectedFreeModule)" type="number" step="1" class="input input-sm" @change="setFreeLeftCm(selectedFreeModule, $event)" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Abstand unten (cm)</span>
                      <input :value="freeBottomCm(selectedFreeModule)" type="number" step="1" class="input input-sm" @change="setFreeBottomCm(selectedFreeModule, $event)" />
                    </label>
                  </div>
                </div>

                <div v-if="confirmDeleteFree" class="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-[11px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
                  <p>Wirklich alle freien Module auf „{{ selectedSurface.name }}“ löschen? Das Raster bleibt unverändert.</p>
                  <div class="mt-2 flex flex-wrap gap-2">
                    <button type="button" class="btn-primary btn-xs" @click="deleteAllFreeModules">Ja, alle löschen</button>
                    <button type="button" class="btn-secondary btn-xs" @click="confirmDeleteFree = false">Abbrechen</button>
                  </div>
                </div>
              </div>
            </div>

            <div class="rounded-xl border border-line bg-card p-3">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <p class="text-[11px] font-semibold text-ink">Schatten der Hindernisse</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Kamine und andere hohe Hindernisse werfen im Winter einen langen Schatten dachaufwärts.
                    Rot/gelb markierte Module werden im Jahr nennenswert verschattet – lieber weglassen oder versetzen.
                  </p>
                </div>
                <label class="flex items-center gap-2 text-[11px] font-semibold text-ink">
                  <input v-model="showShadow" type="checkbox" class="h-4 w-4 rounded accent-accent-600" />
                  Schatten anzeigen
                </label>
              </div>

              <div class="mt-2 grid gap-2 lg:grid-cols-[auto_1fr_auto] lg:items-end">
                <div class="flex flex-wrap gap-1">
                  <button
                    v-for="option in SHADOW_DATES"
                    :key="`shadow-date-${option.key}`"
                    type="button"
                    class="btn-secondary btn-xs"
                    :class="shadowDate === option.key ? 'ring-2 ring-accent-400' : ''"
                    :aria-pressed="shadowDate === option.key"
                    @click="shadowDate = option.key"
                  >
                    {{ option.label }}
                  </button>
                </div>
                <label class="block min-w-[180px]">
                  <span class="flex justify-between text-[10px] font-semibold text-muted">
                    <span>Uhrzeit</span>
                    <span class="tabular-nums text-ink">{{ shadowClock }}</span>
                  </span>
                  <input
                    v-model.number="shadowMinutes"
                    type="range"
                    min="240"
                    max="1320"
                    step="10"
                    class="range mt-1"
                    :disabled="!showShadow"
                    aria-label="Uhrzeit für die Schattenvorschau"
                  />
                </label>
                <span class="text-[10px] leading-relaxed text-faint lg:max-w-[220px]">
                  {{ shadowSunHint }}
                </span>
              </div>

              <p v-if="shadowReportBusy" class="mt-2 rounded-lg border border-line bg-raised/40 px-3 py-2 text-[10.5px] text-faint">
                Schatten wird berechnet…
              </p>
              <p v-else-if="shadowReportError" class="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[10.5px] text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                {{ shadowReportError }}
              </p>
              <div
                v-else-if="shadowSummary"
                class="mt-2 rounded-lg border px-3 py-2"
                :class="shadowReport?.counts.red
                  ? 'border-red-200 bg-red-50/70 dark:border-red-900/50 dark:bg-red-950/25'
                  : shadowReport?.counts.yellow
                    ? 'border-amber-200 bg-amber-50/70 dark:border-amber-900/60 dark:bg-amber-950/25'
                    : 'border-accent-200 bg-accent-50/60 dark:border-accent-800/60 dark:bg-accent-900/15'"
              >
                <p
                  class="text-[11.5px] font-semibold"
                  :class="shadowReport?.counts.red
                    ? 'text-red-700 dark:text-red-300'
                    : shadowReport?.counts.yellow
                      ? 'text-amber-800 dark:text-amber-200'
                      : 'text-accent-800 dark:text-accent-200'"
                >
                  {{ shadowSummary }}
                </p>
                <p class="mt-0.5 text-[10.5px] leading-relaxed text-muted">
                  Ein verschattetes Modul bremst den ganzen String (Bypass-Dioden helfen nur teilweise).
                  Lieber weglassen oder an eine schattenfreie Stelle ziehen.
                </p>
              </div>

              <p class="mt-1 text-[10px] leading-relaxed text-faint">
                Nachbargebäude und Bäume kommen weiterhin über Schritt 6 und die Verschattung je MPPT dazu.
                Hier zählt nur der Schatten von Hindernissen auf deinem eigenen Dach. Weggelassene Module
                werden nicht bewertet.
              </p>
            </div>

            <div class="rounded-xl border border-line bg-card p-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p class="text-[11px] font-semibold text-ink">Hindernisse auf dieser Fläche</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Dachfenster, Kamin, Lüfter oder Antenne. Betroffene Module werden automatisch weggelassen.
                    Die Höhe über Dach steuert den Schatten: Kamine werfen im Winter einen langen Schatten
                    dachaufwärts – die Vorschau unten zeigt, welche Module er trifft.
                  </p>
                </div>
                <button type="button" class="btn-secondary btn-xs" @click="addRoofObstacle(OBSTACLE_PRESETS[0])">
                  <AppIcon name="plus" :size="12" />
                  Hindernis hinzufügen
                </button>
              </div>
              <div class="mt-2 flex flex-wrap gap-1.5">
                <button
                  v-for="preset in OBSTACLE_PRESETS"
                  :key="preset.key"
                  type="button"
                  class="btn-secondary btn-xs"
                  @click="addRoofObstacle(preset)"
                >
                  {{ preset.label }}
                </button>
              </div>
              <p v-if="!selectedSurface.roof_obstacles?.length" class="mt-2 rounded-lg border border-dashed border-line px-3 py-3 text-center text-[10.5px] text-faint">
                Noch kein Hindernis. Wähle oben eine Schnellwahl oder „Eigene Maße“.
              </p>
              <div v-else class="mt-2 space-y-2">
                <div v-for="obstacle in selectedSurface.roof_obstacles" :key="obstacle.id" class="rounded-lg border border-line bg-raised/30 p-2">
                  <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Art</span>
                      <select :value="obstacle.kind" class="select input-sm" @change="setObstacleKind(obstacle, $event)">
                        <option value="skylight">Dachfenster</option>
                        <option value="chimney">Kamin</option>
                        <option value="vent">Lüfter</option>
                        <option value="other">Sonstiges</option>
                      </select>
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Breite (m) · entlang der Traufe</span>
                      <input v-model.number="obstacle.width_m" type="number" min="0.05" max="50" step="0.01" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Länge (m) · Richtung First</span>
                      <input v-model.number="obstacle.height_m" type="number" min="0.05" max="50" step="0.01" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Sicherheitsabstand (m)</span>
                      <input v-model.number="obstacle.margin_m" type="number" min="0" max="5" step="0.05" class="input input-sm" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Abstand links (m)</span>
                      <input :value="obstacleLeft(obstacle)" type="number" min="0" step="0.05" class="input input-sm" @change="setObstacleLeft(obstacle, $event)" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Abstand unten (m) · ab Traufe</span>
                      <input :value="obstacleBottom(obstacle)" type="number" min="0" step="0.05" class="input input-sm" @change="setObstacleBottom(obstacle, $event)" />
                    </label>
                    <label class="block">
                      <span class="label mb-0.5 text-[9.5px]">Höhe über Dach (m)</span>
                      <input :value="obstacleHeightAboveRoof(obstacle)" type="number" min="0" max="10" step="0.05" class="input input-sm" @change="setObstacleHeightAboveRoof(obstacle, $event)" />
                      <span class="mt-0.5 block text-[9px] leading-snug text-faint">
                        senkrecht gemessen, an der Traufseite des Kamins – wichtig für den Schatten
                      </span>
                    </label>
                    <div class="col-span-2 flex items-end justify-end sm:col-span-1">
                      <button type="button" class="btn-ghost btn-xs text-red-600 dark:text-red-400" @click="removeRoofObstacle(obstacle)">
                        <AppIcon name="trash" :size="12" />
                        Hindernis löschen
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <div v-if="!String(selectedSurface.id).startsWith('roof_')" class="flex justify-end">
              <button type="button" class="btn-ghost btn-xs text-red-600 dark:text-red-400" @click="removeSurface(selectedSurface)">
                <AppIcon name="trash" :size="12" />
                Fläche löschen
              </button>
            </div>
          </div>
          <div v-else class="rounded-xl border border-dashed border-line px-4 py-10 text-center text-[12px] text-muted">
            Wähle links eine Fläche oder lege eine Zaun-/Freifläche an.
          </div>
        </div>
      </section>

      <!-- Schritt 5 (Teil 2): Verschaltung / Übertragung -->
      <section v-if="step === 5" class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-ink">Strings auf Anschlüsse verteilen</h3>
            <p class="help mt-0.5">
              Der Vorschlag verteilt die Module gleichmäßig auf Strings. Du kannst jeden String
              einem anderen Wechselrichter, MPPT und Anschluss zuordnen. Erst „Auf Wechselrichter
              übertragen“ schreibt die Verschaltung in die Konfiguration.
            </p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" class="btn-primary btn-sm" @click="buildStringPlan">
              <AppIcon name="modules" :size="14" />
              Verschaltung vorschlagen
            </button>
            <button type="button" class="btn-secondary btn-sm" @click="applySuggestedStrings">
              <AppIcon name="refresh" :size="14" />
              Zuordnung zurücksetzen
            </button>
            <button type="button" class="btn-secondary btn-sm" :disabled="estimateBusy" @click="loadEstimate">
              <AppIcon :name="estimateBusy ? 'refresh' : 'activity'" :size="14" :class="estimateBusy ? 'animate-spin' : ''" />
              Jahresertrag schätzen
            </button>
            <button type="button" class="btn-secondary btn-sm" :disabled="!planner.surfaces.length" @click="printPlanner">
              <AppIcon name="download" :size="14" />
              Drucken / PDF
            </button>
            <button type="button" class="btn-primary btn-sm" :disabled="applyBusy || !planner.surfaces.length || !effectiveMppts.length" @click="previewApply">
              <AppIcon v-if="applyBusy" name="refresh" :size="14" class="animate-spin" />
              <AppIcon v-else name="arrow-right" :size="14" />
              Auf Wechselrichter übertragen
            </button>
          </div>
        </div>

        <div v-if="!effectiveMppts.length" class="rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-[11.5px] leading-relaxed text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
          <p class="font-semibold">Noch kein Wechselrichter mit MPPT vorhanden.</p>
          <p class="mt-0.5">
            Die Spannungsprüfung läuft trotzdem. Zum Verteilen und Übertragen wähle in Schritt 4
            eine Vorlage oder einen vorhandenen Wechselrichter.
          </p>
          <button type="button" class="btn-secondary btn-xs mt-2" @click="step = 4">Zu Schritt 4</button>
        </div>

        <div
          v-if="stringOverall === 'error'"
          class="rounded-xl border border-red-200 bg-red-50/80 p-3 text-[11.5px] leading-relaxed text-red-900 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-100"
        >
          <p class="font-semibold">Mit diesem Wechselrichter so nicht möglich.</p>
          <p class="mt-0.5">
            Mindestens ein MPPT ist rot. Prüfe die Hinweise unten oder nimm eine dieser Alternativen:
          </p>
          <ul class="mt-1 list-disc pl-4">
            <li v-if="stringPlanAlternatives.length">
              Modell mit mehr MPPT:
              <span v-for="(alternative, index) in stringPlanAlternatives" :key="alternative.id">
                <span v-if="index > 0">, </span>{{ alternative.label }}
              </span>
            </li>
            <li v-else>Ein zweiter Wechselrichter oder Mikro-Wechselrichter/Optimierer für die Restflächen.</li>
            <li>Oder weniger Flächen belegen und die übrigen später anschließen.</li>
          </ul>
        </div>

        <div
          v-if="stringPlanPreview"
          class="rounded-xl border border-accent-300 bg-card p-3 dark:border-accent-800/60"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[12px] font-semibold text-ink">Vorschlag vorher/nachher – erst bestätigen ändert die Zuordnung</p>
            <span class="badge-amber">Vorschau</span>
          </div>
          <p class="mt-1 text-[10.5px] leading-relaxed" :class="stringPlanPreview.feasible ? 'text-emerald-700 dark:text-emerald-300' : 'text-red-700 dark:text-red-300'">
            {{ stringPlanPreview.message }}
          </p>
          <div class="mt-2 overflow-x-auto">
            <table class="data-table min-w-[760px]">
              <thead>
                <tr>
                  <th>MPPT</th>
                  <th>Vorher (Flächen/MPPT)</th>
                  <th>Nachher (Strings)</th>
                  <th>Begründung</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="mppt in stringPlanPreview.mppts" :key="`plan-${mppt.mppt_id}`">
                  <td>
                    <span class="block text-[11.5px] font-semibold text-ink">{{ mppt.name }}</span>
                    <span class="text-[10px] text-faint">{{ mppt.input_count }} Anschlüsse</span>
                  </td>
                  <td class="text-[10.5px] text-faint">
                    {{ (stringPlanPreview.before || []).filter((item) => item.mppt_id === mppt.mppt_id).map((item) => item.name).join(', ') || '–' }}
                  </td>
                  <td class="text-[10.5px]">
                    <span class="font-semibold">{{ mppt.strings }} Strings · {{ mppt.modules }} Module · {{ nf(mppt.kwp, 2) }} kWp</span>
                    <span class="mt-0.5 block text-faint">{{ mppt.message }}</span>
                    <span v-for="warning in mppt.warnings" :key="warning" class="mt-0.5 block text-amber-700 dark:text-amber-300">{{ warning }}</span>
                  </td>
                  <td class="text-[10.5px] text-faint">
                    {{ mppt.status === 'error' ? 'rot – so nicht anschließen' : mppt.status === 'warn' ? 'gelb – bitte prüfen' : 'grün – passt' }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="stringPlanPreview.unassigned.length" class="mt-2 rounded-lg border border-amber-200 bg-amber-50 p-2 text-[10.5px] leading-relaxed text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
            <p class="font-semibold">Nicht anschließbar:</p>
            <p v-for="item in stringPlanPreview.unassigned" :key="`unassigned-${item.surface_id}`">
              {{ item.name }} ({{ item.modules }} Module): {{ item.reason }}
            </p>
          </div>
          <div v-if="stringPlanPreview.shadow_notes?.length" class="mt-2 rounded-lg border border-sky-200 bg-sky-50/70 p-2 text-[10.5px] leading-relaxed text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-100">
            <p class="font-semibold">Teilschatten-Hinweis</p>
            <p v-for="note in stringPlanPreview.shadow_notes" :key="`plan-shadow-${note.mppt_id}`">
              {{ note.text }}
            </p>
          </div>
          <div class="mt-3 flex flex-wrap justify-end gap-2">
            <button type="button" class="btn-secondary btn-sm" @click="stringPlanPreview = null">Abbrechen</button>
            <button type="button" class="btn-primary btn-sm" @click="confirmStringPlan">Vorschlag übernehmen</button>
          </div>
        </div>

        <div class="rounded-xl border border-line p-3">
          <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
            <span class="text-[11px] font-semibold uppercase tracking-wide text-muted">Flächen &amp; Strings</span>
            <span class="chip">{{ plannedStrings.length }} Strings · {{ availableInputs.length }} Anschlüsse</span>
          </div>
          <div v-if="!planner.surfaces.length" class="rounded-lg border border-dashed border-line px-3 py-5 text-center text-[11.5px] text-faint">
            Noch keine Flächen. Lege sie oben an.
          </div>
          <div v-else class="space-y-2">
            <article v-for="info in surfaceInfos" :key="info.surface.id" class="rounded-lg border border-line bg-card p-2.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div class="min-w-0">
                  <p class="truncate text-[12px] font-semibold text-ink">{{ info.surface.name }}</p>
                  <p class="text-[10px] text-faint">
                    {{ compassName(info.surface.azimuth) }} {{ Math.round(info.surface.azimuth) }}° ·
                    {{ Math.round(info.surface.tilt) }}° · {{ info.count }} Module ·
                    {{ nf(info.grid.kwp, 2) }} kWp
                  </p>
                </div>
                <span :class="surfaceBadgeClass(surfaceStatus(info.surface.id).tone)">
                  {{ surfaceStatus(info.surface.id).label }}
                </span>
              </div>
              <p class="mt-1 text-[10.5px] leading-relaxed" :class="surfaceMessageClass(surfaceStatus(info.surface.id).tone)">
                {{ surfaceStatus(info.surface.id).message }}
              </p>

              <div v-if="info.suggestion && info.count" class="mt-2 space-y-1.5">
                <label class="flex flex-wrap items-center gap-2 text-[10.5px] font-semibold text-muted">
                  Strings auf dieser Fläche
                  <select
                    class="select input-sm w-auto"
                    :value="info.surface.string_count || ''"
                    :aria-label="`Anzahl Strings für ${info.surface.name}`"
                    @change="setSurfaceStringCount(info.surface, $event)"
                  >
                    <option value="">Automatisch (so wenige wie möglich)</option>
                    <option
                      v-for="n in Math.min(8, info.count)"
                      :key="n"
                      :value="n"
                    >
                      {{ n }} {{ n === 1 ? 'String' : 'Strings' }}{{ info.count % n === 0 ? ` à ${info.count / n} Module` : ' (ungleich)' }}
                    </option>
                  </select>
                  <span class="font-normal text-faint">z. B. 2 Strings, um beide Anschlüsse eines MPPT parallel zu belegen</span>
                </label>
                <div
                  v-for="item in resolvedStrings.filter((entry) => entry.surfaceId === info.surface.id)"
                  :key="item.key"
                  class="flex flex-wrap items-center gap-2 rounded-md border border-line bg-raised/30 px-2 py-1.5"
                >
                  <span class="text-[10.5px] font-semibold text-ink">
                    String {{ resolvedStrings.filter((entry) => entry.surfaceId === info.surface.id).indexOf(item) + 1 }}:
                    {{ item.modules }} Module
                  </span>
                  <select
                    class="select input-sm ml-auto w-full sm:w-72"
                    :value="item.assignmentValue"
                    :aria-label="`Anschluss für ${info.surface.name} String ${item.modules}`"
                    @change="setStringAssignment(item.key, $event)"
                  >
                    <option value="">– nicht zugeordnet –</option>
                    <option
                      v-for="option in stringAssignmentOptions(item.assignmentValue)"
                      :key="option.value"
                      :value="option.value"
                    >
                      {{ option.label }}
                    </option>
                  </select>
                </div>
                <p v-if="info.suggestion.hint" class="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                  {{ info.suggestion.hint }}
                </p>
              </div>
            </article>
          </div>
        </div>

        <div class="rounded-xl border border-line p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Teilschatten je String</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Einzelne verschattete Module bremsen über die Bypass-Dioden den ganzen String.
                Ein eigener MPPT ist meist nicht möglich – deshalb zeigen wir praktikable Lösungen.
                Nichts wird automatisch umgebaut.
              </p>
            </div>
            <span class="chip">{{ stringShadowNotes.length }} Hinweis{{ stringShadowNotes.length === 1 ? '' : 'e' }}</span>
          </div>
          <p v-if="stringShadowEstimateMissing" class="mt-1 text-[9.5px] leading-relaxed text-faint">
            Noch keine Jahresertrag-Schätzung – wir rechnen mit 1.000 kWh/kWp als Annahme.
            Mit „Jahresertrag schätzen“ wird die Zahl genauer.
          </p>
          <p v-if="stringShadowBusy" class="mt-2 rounded-lg border border-line bg-raised/40 px-3 py-2 text-[10.5px] text-faint">
            Teilschatten je String wird berechnet…
          </p>
          <p v-else-if="stringShadowError" class="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[10.5px] text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
            {{ stringShadowError }}
          </p>
          <p v-else-if="!stringShadowNotes.length" class="mt-2 rounded-lg border border-line bg-raised/40 px-3 py-2 text-[10.5px] leading-relaxed text-faint">
            {{ stringShadowSummaryText }}
            Unter 1,5 % Mehrverlust zeigen wir bewusst keinen Hinweis – das wäre nur Verunsicherung.
          </p>
          <div v-else class="mt-2 space-y-2">
            <article
              v-for="note in stringShadowNotesWithSplit"
              :key="note.key"
              class="rounded-xl border p-2.5"
              :class="shadowNoteClass(note.level)"
            >
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div class="min-w-0">
                  <p class="text-[11.5px] font-semibold text-ink">{{ note.text }}</p>
                  <p class="mt-0.5 text-[10px] leading-relaxed text-faint">
                    ca. {{ formatShadowNumber(note.mismatchKwh, 0) }} kWh/Jahr Mismatch im String<span v-if="note.parallelUnshaded">, dazu ca. {{ formatShadowNumber(note.parallelLossKwh, 0) }} kWh/Jahr am parallelen String</span>.
                    Nur eine Größenordnung – echte Verkabelung und Modulverhalten können abweichen.
                  </p>
                </div>
                <span :class="note.level === 'warn' ? 'badge-amber' : 'badge-neutral'">
                  {{ stringShadowLevelLabel(note.level) }}
                </span>
              </div>
              <div class="mt-2 grid gap-2 md:grid-cols-2 xl:grid-cols-4">
                <div class="rounded-lg border border-line bg-card/70 p-2">
                  <p class="text-[10px] font-semibold text-ink">1. Optimierer nur für diese Module</p>
                  <p class="mt-0.5 text-[9.5px] leading-relaxed text-muted">
                    {{ note.optimizer?.text }}
                  </p>
                </div>
                <div class="rounded-lg border border-line bg-card/70 p-2">
                  <p class="text-[10px] font-semibold text-ink">2. Strings anders verlegen</p>
                  <template v-if="note.splitAdvice?.recommendation">
                    <p class="mt-0.5 text-[9.5px] leading-relaxed text-muted">
                      {{ note.splitAdvice.recommendation.text }}
                    </p>
                    <p class="mt-0.5 text-[9.5px] leading-relaxed text-ink">
                      {{ note.splitAdvice.recommendation.summary }}
                    </p>
                    <div class="mt-1 grid grid-cols-2 gap-1 text-[9px] leading-tight">
                      <div class="rounded bg-raised/50 px-1.5 py-1">
                        <span class="block font-semibold text-ink">Strings umlegen</span>
                        <span class="block">+ca. {{ formatShadowNumber(note.splitAdvice.recommendation.recoveredKwh, 0) }} kWh/Jahr</span>
                        <span class="block text-faint">{{ formatShadowNumber(note.splitAdvice.recommendation.recoveredEur, 0) }} €/Jahr · 0 € Mehrkosten</span>
                      </div>
                      <div class="rounded bg-raised/50 px-1.5 py-1">
                        <span class="block font-semibold text-ink">Optimierer</span>
                        <span class="block">+ca. {{ formatShadowNumber(note.splitAdvice.optimizer?.recoveredKwh || 0, 0) }} kWh/Jahr</span>
                        <span class="block text-faint">
                          {{ formatShadowNumber(note.splitAdvice.optimizer?.recoveredEur || 0, 0) }} €/Jahr ·
                          {{ note.splitAdvice.optimizer?.costMinEur }}–{{ note.splitAdvice.optimizer?.costMaxEur }} €
                        </span>
                      </div>
                    </div>
                    <p
                      v-if="note.splitAdvice.comparison"
                      class="mt-1 rounded px-1.5 py-1 text-[9px] leading-relaxed"
                      :class="note.splitAdvice.comparison.verdict === 'split'
                        ? 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-200'
                        : 'bg-amber-50 text-amber-800 dark:bg-amber-950/30 dark:text-amber-200'"
                    >
                      <b>{{ note.splitAdvice.comparison.verdictLabel }}:</b>
                      {{ verdictRest(note.splitAdvice.comparison) }}
                    </p>
                    <p v-if="note.splitAdvice.recommendation.requiresSeparateMppts" class="mt-1 text-[9px] font-semibold leading-relaxed text-ink">
                      Die Strings gehören auf getrennte MPPTs – bei ungleichen Längen ist das Pflicht.
                    </p>
                    <p v-for="warning in note.splitAdvice.recommendation.warnings" :key="warning" class="mt-1 text-[9px] leading-relaxed text-amber-700 dark:text-amber-300">
                      {{ warning }}
                    </p>
                    <button
                      type="button"
                      class="btn-secondary btn-xs mt-1"
                      @click="previewStringSplit(note)"
                    >
                      <AppIcon name="modules" :size="11" />
                      Diese Aufteilung ansehen
                    </button>
                  </template>
                  <p v-else-if="surfaceStringCount(note.surfaceId) < 2" class="mt-0.5 text-[9.5px] leading-relaxed text-muted">
                    Auf dieser Fläche liegt nur ein String – da gibt es nichts umzulegen. Hilft nur, wenn du
                    die Fläche auf zwei Strings an getrennten MPPTs aufteilst (Auswahl „Strings auf dieser Fläche“).
                  </p>
                  <p v-else-if="splitNoReason(note.splitAdvice)" class="mt-0.5 text-[9.5px] leading-relaxed text-muted">
                    Keine bessere Aufteilung möglich. {{ splitNoReason(note.splitAdvice) }}
                  </p>
                  <p v-else class="mt-0.5 text-[9.5px] leading-relaxed text-muted">
                    Keine bessere Aufteilung gefunden – die Schattenmodule liegen zu verstreut
                    oder die Spannung passt bei einer anderen Verteilung nicht.
                  </p>
                </div>
                <div class="rounded-lg border border-line bg-card/70 p-2">
                  <p class="text-[10px] font-semibold text-ink">3. Module an dieser Stelle weglassen</p>
                  <p class="mt-0.5 text-[9.5px] leading-relaxed text-muted">
                    {{ note.leaveOut?.text }}
                  </p>
                  <button
                    v-if="note.leaveOut?.available"
                    type="button"
                    class="btn-secondary btn-xs mt-1"
                    @click="previewLeaveOut(note)"
                  >
                    <AppIcon name="trash" :size="11" />
                    Diese Module weglassen
                  </button>
                  <p
                    v-else-if="note.leaveOut?.reason && note.leaveOut.reason !== note.leaveOut.text"
                    class="mt-1 text-[9.5px] leading-relaxed text-amber-700 dark:text-amber-300"
                  >
                    {{ note.leaveOut.reason }}
                  </p>
                </div>
                <div v-if="note.ownMppt" class="rounded-lg border border-line bg-card/70 p-2">
                  <p class="text-[10px] font-semibold text-ink">4. Eigener MPPT</p>
                  <p class="mt-0.5 text-[9.5px] leading-relaxed text-muted">
                    {{ note.ownMppt.text }}
                  </p>
                </div>
              </div>
              <p class="mt-1 text-[9px] leading-relaxed text-faint">
                Annahmen: Bypass-Diode, Bündelungsverlust je betroffenem String,
                25 % Zusatzverlust am parallelen String, 80 % Rückgewinn durch Optimierer.
                Preise und Wirkung nur als Größenordnung.
              </p>
            </article>
          </div>
        </div>

        <div v-if="leaveOutPreview" class="rounded-xl border border-accent-300 bg-card p-3 dark:border-accent-800/60">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[12px] font-semibold text-ink">Vorher/Nachher – erst bestätigen lässt die Module weg</p>
            <span class="badge-amber">Vorschau</span>
          </div>
          <p class="mt-1 text-[10.5px] leading-relaxed text-muted">
            {{ leaveOutPreview.surfaceName }}: Diese Module werden aus der Belegung genommen
            (Rastermodule landen in „weggelassen“, freie Module werden entfernt). Danach werden
            Ampel und Spannungsprüfung neu gerechnet – nichts wird automatisch gespeichert.
          </p>
          <div class="mt-2 grid gap-2 sm:grid-cols-2">
            <div class="rounded-lg border border-line bg-raised/30 p-2">
              <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Vorher</p>
              <p class="mt-0.5 text-[11px] text-ink">
                {{ leaveOutPreview.beforeModules }} Module ·
                {{ leaveOutPreview.beforeStrings }} String{{ leaveOutPreview.beforeStrings === 1 ? '' : 's' }}
              </p>
            </div>
            <div class="rounded-lg border border-line bg-raised/30 p-2">
              <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Nachher</p>
              <p class="mt-0.5 text-[11px] text-ink">
                {{ leaveOutPreview.afterModules }} Module ·
                {{ leaveOutPreview.leaveOut.count }} Modul{{ leaveOutPreview.leaveOut.count === 1 ? '' : 'e' }} weniger
              </p>
            </div>
          </div>
          <p class="mt-2 rounded-lg border border-line bg-raised/30 px-2 py-1.5 text-[10px] leading-relaxed text-muted">
            {{ leaveOutPreview.leaveOut.text }}
          </p>
          <p class="mt-1 text-[9.5px] leading-relaxed text-faint">
            Spannung nach dem Weglassen:
            {{ leaveOutPreview.leaveOut.vmpWarmV === null ? 'nicht prüfbar' : `${formatShadowNumber(leaveOutPreview.leaveOut.vmpWarmV, 0)} V bei 70 °C` }}
            <span v-if="leaveOutPreview.leaveOut.minV !== null"> · MPPT-Mindestspannung {{ formatShadowNumber(leaveOutPreview.leaveOut.minV, 0) }} V</span>
            <span v-if="leaveOutPreview.leaveOut.startV !== null"> · Startspannung {{ formatShadowNumber(leaveOutPreview.leaveOut.startV, 0) }} V</span>
          </p>
          <div class="mt-3 flex flex-wrap justify-end gap-2">
            <button type="button" class="btn-secondary btn-sm" @click="leaveOutPreview = null">Abbrechen</button>
            <button type="button" class="btn-primary btn-sm" @click="confirmLeaveOut">
              Jetzt weglassen
            </button>
          </div>
        </div>

        <div
          v-if="stringSplitPreview && stringSplitPreviewView && surfacePreview"
          class="rounded-xl border border-accent-300 bg-card p-3 dark:border-accent-800/60"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[12px] font-semibold text-ink">
              {{ stringSplitPreview.surfaceName }}: Strings anders verlegen – erst bestätigen speichert
            </p>
            <span class="badge-amber">Vorschau</span>
          </div>
          <p class="mt-1 text-[10.5px] leading-relaxed text-muted">
            Die Farben zeigen, welche Module zusammen in einem String liegen.
            „Vorher“ ist die heutige Verteilung, „Nachher“ der Vorschlag.
            Nichts wird automatisch gespeichert – erst „Übernehmen“ schreibt die
            Modul→String-Zuordnung und die Stringlängen in die MPPT-Anschlüsse.
          </p>
          <div class="mt-2 flex flex-wrap items-center gap-2">
            <button
              type="button"
              class="btn-secondary btn-xs"
              :class="!stringSplitShowAfter ? 'ring-2 ring-accent-400' : ''"
              @click="stringSplitShowAfter = false"
            >
              Vorher
            </button>
            <button
              type="button"
              class="btn-secondary btn-xs"
              :class="stringSplitShowAfter ? 'ring-2 ring-accent-400' : ''"
              @click="stringSplitShowAfter = true"
            >
              Nachher ({{ stringSplitPreview.advice.best.label }})
            </button>
            <span class="text-[10px] text-faint">
              Vorher: {{ formatShadowNumber(stringSplitPreview.advice.reference.lossKwh, 0) }} kWh/Jahr ·
              Nachher: {{ formatShadowNumber(stringSplitPreview.advice.best.lossKwh, 0) }} kWh/Jahr
            </span>
          </div>
          <div class="mt-2 grid gap-2 lg:grid-cols-[minmax(0,1fr)_240px]">
            <div class="rounded-lg border border-line bg-raised/30 p-2">
              <svg :viewBox="surfacePreview.viewBox" class="max-h-[320px] w-full" role="img" aria-label="Draufsicht der Module mit Stringfarben">
                <polygon :points="surfacePreview.points" fill="rgba(148,163,184,0.18)" stroke="#94a3b8" stroke-width="0.04" />
                <g v-for="module in stringSplitPreviewCells" :key="`split-cell-${module.row}-${module.col}`">
                  <rect
                    v-if="module.state === 'usable'"
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    :fill="module.split?.color || '#94a3b8'"
                    fill-opacity="0.9"
                    stroke="#ffffff"
                    stroke-width="0.025"
                  />
                </g>
                <polygon
                  v-for="module in stringSplitPreviewFreeModules"
                  :key="`split-free-${module.id}`"
                  :points="module.points"
                  :fill="module.split?.color || '#94a3b8'"
                  fill-opacity="0.9"
                  stroke="#ffffff"
                  stroke-width="0.025"
                />
              </svg>
            </div>
            <div class="space-y-1">
              <div v-for="item in stringSplitPreviewView.strings" :key="`split-legend-${item.index}`" class="flex items-start gap-2 rounded border border-line bg-raised/30 px-2 py-1">
                <span class="mt-0.5 h-3 w-3 shrink-0 rounded-sm" :style="{ backgroundColor: item.color }" />
                <span class="text-[10px] leading-relaxed text-ink">
                  <b>{{ item.legend }}</b>
                  <span class="block text-faint">{{ item.mpptName || 'ohne MPPT-Zuordnung' }}<span v-if="item.inputIndex"> · Anschluss {{ item.inputIndex }}</span></span>
                </span>
              </div>
              <p class="rounded border border-line bg-raised/30 px-2 py-1 text-[9.5px] leading-relaxed text-muted">
                {{ stringSplitPreviewView.after ? stringSplitPreview.advice.best.summary : stringSplitPreview.advice.reference.summary }}
              </p>
              <p
                v-if="stringSplitPreviewView.after && stringSplitPreview.advice.best.reasons?.length"
                class="rounded border border-red-200 bg-red-50 px-2 py-1 text-[9.5px] leading-relaxed text-red-700 dark:border-red-900/60 dark:bg-red-950/25 dark:text-red-300"
              >
                {{ stringSplitPreview.advice.best.reasons.join(' ') }}
              </p>
              <p
                v-else-if="stringSplitPreviewView.after && stringSplitPreview.advice.best.warnings?.length"
                class="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[9.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
              >
                {{ stringSplitPreview.advice.best.warnings.join(' ') }}
              </p>
              <p v-if="stringSplitPreview.advice.recommendation?.requiresSeparateMppts" class="text-[9.5px] font-semibold leading-relaxed text-ink">
                Die Strings gehören auf getrennte MPPTs.
              </p>
            </div>
          </div>
          <div class="mt-3 flex flex-wrap justify-end gap-2">
            <button type="button" class="btn-secondary btn-sm" @click="cancelStringSplit">Abbrechen</button>
            <button type="button" class="btn-primary btn-sm" @click="confirmStringSplit">
              Übernehmen
            </button>
          </div>
        </div>

        <div v-if="mpptPreviews.length" class="rounded-xl border border-line p-3">
          <p class="mb-2 text-[11px] font-semibold uppercase tracking-wide text-muted">Ampel je MPPT</p>
          <div class="grid gap-2 md:grid-cols-2">
            <div v-for="preview in mpptPreviews" :key="preview.mppt.id" class="rounded-lg border border-line bg-raised/30 p-2.5">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <p class="text-[11.5px] font-semibold text-ink">{{ preview.inverter.name }} · {{ preview.mppt.name }}</p>
                <span class="chip">{{ preview.strings.length }} Strings</span>
              </div>
              <p class="mt-1 text-[10px] leading-relaxed text-faint">
                <b class="text-muted">Parallel an diesem MPPT:</b>
                {{ preview.strings.map((item) => `${item.surfaceName} (${item.modules} Module)`).join(' · ') }}
              </p>
              <p
                v-for="shadowNote in mpptShadowNotes(preview.mppt.id)"
                :key="`shadow-${shadowNote.key}`"
                class="mt-1 rounded border border-sky-200 bg-sky-50/70 px-2 py-1 text-[10px] leading-relaxed text-sky-800 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-200"
              >
                {{ shadowNote.text }}
              </p>
              <p v-if="preview.result.overall === 'error'" class="mt-1 text-[10.5px] font-semibold text-red-700 dark:text-red-300">
                Mit diesem Wechselrichter so nicht möglich – Alternative oben prüfen.
              </p>
              <p v-else-if="preview.result.overall === 'warn'" class="mt-1 text-[10.5px] text-amber-700 dark:text-amber-300">
                Gelb: technisch möglich, aber bitte die Hinweise prüfen.
              </p>
              <StringCheckList :result="preview.result" compact class="mt-2" />
            </div>
          </div>
        </div>

        <p class="rounded-lg border border-line bg-raised/30 px-3 py-2 text-[10px] leading-relaxed text-faint">
          <b>Werte vor der Montage mit Typenschild/Datenblatt vergleichen.</b>
          Ohne Gewähr – Hersteller-Datenblatt und Montageanleitung haben Vorrang.
          Bei Abweichungen gilt immer der ungünstigere Wert.
        </p>

        <div v-if="applyPreview" class="rounded-xl border border-accent-300 bg-card p-3 dark:border-accent-800/60">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[12px] font-semibold text-ink">Vorher/Nachher – erst bestätigen speichert</p>
            <span class="badge-amber">Vorschau</span>
          </div>
          <div v-if="applyPreview.warnings?.length" class="mt-2 space-y-1">
            <p v-for="warning in applyPreview.warnings" :key="warning" class="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[10.5px] text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
              {{ warning }}
            </p>
          </div>
          <div v-if="!applyPreview.mppts?.length" class="mt-2 rounded-lg border border-dashed border-line px-3 py-4 text-center text-[11.5px] text-faint">
            Keine Fläche ist einem MPPT zugeordnet.
          </div>
          <div v-else class="mt-2 overflow-x-auto">
            <table class="data-table min-w-[780px]">
              <thead>
                <tr>
                  <th>MPPT</th>
                  <th>Vorher kWp</th>
                  <th>Nachher kWp</th>
                  <th>Verschaltung</th>
                  <th>Vorher Az/Neig</th>
                  <th>Nachher Az/Neig</th>
                  <th>Flächen</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in applyPreview.mppts" :key="row.mppt_id">
                  <td>
                    <span class="block text-[11.5px] font-semibold text-ink">{{ row.name }}</span>
                    <span class="text-[10px] text-faint">{{ row.inverter_name }}</span>
                  </td>
                  <td class="tabular-nums">{{ nf(row.before.power_kwp, 2) }}</td>
                  <td class="tabular-nums font-semibold">{{ row.after.power_kwp === null ? 'unverändert' : nf(row.after.power_kwp, 2) }}</td>
                  <td class="text-[10.5px]">
                    <span v-if="row.strings">
                      {{ row.strings.strings_parallel }} × {{ row.strings.modules_per_string }} Module
                      <span class="text-faint">({{ nf(row.strings.kwp, 2) }} kWp)</span>
                    </span>
                    <span v-else class="text-faint">–</span>
                  </td>
                  <td class="tabular-nums">{{ Math.round(row.before.azimuth) }}° / {{ Math.round(row.before.tilt) }}°</td>
                  <td class="tabular-nums">{{ row.after.azimuth === null ? 'unverändert' : `${Math.round(row.after.azimuth)}° / ${Math.round(row.after.tilt)}°` }}</td>
                  <td class="text-[10.5px] text-faint">{{ row.surfaces.map((surface) => surface.name).join(', ') }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="mt-3 flex flex-wrap justify-end gap-2">
            <button type="button" class="btn-secondary btn-sm" :disabled="applyBusy" @click="applyPreview = null">Abbrechen</button>
            <button type="button" class="btn-primary btn-sm" :disabled="applyBusy || !applyPreview.mppts?.length" @click="confirmApply">
              <AppIcon v-if="applyBusy" name="refresh" :size="14" class="animate-spin" />
              Jetzt übernehmen
            </button>
          </div>
        </div>

        <div class="rounded-xl border border-line p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Zusammenfassung als Montagehilfe</p>
              <p class="text-[10.5px] text-faint">{{ estimate?.label || 'Grobe Schätzung aus Klarhimmel × 0,55 für Mitteleuropa.' }}</p>
            </div>
            <span v-if="estimate" class="chip">≈ {{ nf(estimate.total_kwh, 0) }} kWh/Jahr</span>
          </div>
          <p v-if="estimateError" class="mt-2 rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[10.5px] text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
            {{ estimateError }}
          </p>
          <div v-if="!planner.surfaces.length" class="mt-2 rounded-lg border border-dashed border-line px-3 py-4 text-center text-[11.5px] text-faint">
            Noch keine Flächen. Lege sie in Schritt 5 an.
          </div>
          <div v-else class="mt-2 overflow-x-auto">
            <table class="data-table min-w-[640px]">
              <thead>
                <tr>
                  <th>Fläche</th>
                  <th>Module</th>
                  <th>kWp</th>
                  <th>Ausrichtung</th>
                  <th>Jahresertrag (grobe Schätzung)</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="surface in planner.surfaces" :key="`summary-${surface.id}`">
                  <td>
                    <span class="block text-[11.5px] font-semibold text-ink">{{ surface.name }}</span>
                    <span class="text-[9.5px] text-faint">{{ surfaceKindLabel(surface.kind) }}</span>
                  </td>
                  <td class="tabular-nums">{{ surfaceModuleGrid(planner, surface).count }}</td>
                  <td class="tabular-nums">{{ nf(surfaceKwp(surface), 2) }}</td>
                  <td class="tabular-nums">{{ compassName(surface.azimuth) }} {{ Math.round(surface.azimuth) }}° / {{ Math.round(surface.tilt) }}°</td>
                  <td class="tabular-nums">
                    <span v-if="estimateFor(surface.id)" class="font-semibold text-ink">{{ nf(estimateFor(surface.id).annual_kwh, 0) }} kWh</span>
                    <span v-else class="text-faint">–</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="mt-2 flex items-start gap-1.5 text-[10px] leading-relaxed text-faint">
            <AppIcon name="info" :size="12" class="mt-0.5 shrink-0" />
            <span>
              Grobe Schätzung: 365-Tage-Klarhimmel mit pvlib, pauschal × 0,55 für Mitteleuropa.
              Keine Wetterhistorie, keine Verschattung, keine automatische Kalibrierung – als
              Größenordnung für die Montage gedacht.
            </span>
          </p>
        </div>

        <section v-if="printMode" class="planner-print rounded-xl border border-line bg-white p-4 text-slate-900">
          <div class="mb-3 flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 class="text-lg font-bold">Montagehilfe · {{ site.name }}</h2>
              <p class="text-[11px] text-slate-600">
                Standort {{ Number(site.latitude).toFixed(4) }}°, {{ Number(site.longitude).toFixed(4) }}° ·
                {{ site.timezone }} · {{ nf(totals.kwp, 2) }} kWp · {{ totals.count }} Module
              </p>
            </div>
            <button type="button" class="btn-secondary btn-xs no-print" @click="printMode = false">
              Druckansicht schließen
            </button>
          </div>

          <div v-if="stringShadowNotes.length" class="mb-4 rounded border border-slate-300 p-3" style="page-break-inside: avoid">
            <h3 class="text-sm font-bold">Teilschatten je String</h3>
            <p class="text-[9px] leading-relaxed text-slate-600">
              Einzelne verschattete Module bremsen den ganzen String. Die Schätzung ist eine
              Größenordnung; nichts wird automatisch umgebaut. Annahmen: Bypass-Diode,
              25 % Zusatzverlust am parallelen String, 80 % Rückgewinn durch Optimierer.
            </p>
            <div v-for="note in stringShadowNotes" :key="`print-string-shadow-${note.key}`" class="mt-2 border-t border-slate-200 pt-2">
              <p class="text-[10px] font-semibold">{{ note.text }}</p>
              <ul class="mt-1 list-disc pl-4 text-[9px] leading-relaxed text-slate-700">
                <li v-if="note.optimizer">1. {{ note.optimizer.text }}</li>
                <li v-if="note.leaveOut">2. {{ note.leaveOut.text }}</li>
                <li v-if="note.ownMppt">3. {{ note.ownMppt.text }}</li>
              </ul>
            </div>
            <p class="mt-2 text-[8.5px] text-slate-500">
              Vor dem Bau mit Datenblatt, Wechselrichter-Handbuch und Elektrofachkraft prüfen.
            </p>
          </div>

          <div v-if="sizingResult" class="mb-4" style="page-break-after: always">
            <div class="rounded border border-slate-300 p-3">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h3 class="text-base font-bold">Bedarf &amp; Empfehlung</h3>
                  <p class="text-[10px] text-slate-600">
                    {{ site.name }} · Standort {{ Number(site.latitude).toFixed(4) }}°, {{ Number(site.longitude).toFixed(4) }}° ·
                    {{ sizingResult.country === 'DE' ? 'Deutschland' : 'Österreich' }}
                  </p>
                </div>
                <span class="rounded border border-amber-400 bg-amber-50 px-2 py-1 text-[9px] font-bold text-amber-900">
                  Schätzung, ohne Gewähr
                </span>
              </div>
              <div class="mt-3 grid gap-3 sm:grid-cols-3">
                <div class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Jahresbedarf</p>
                  <p class="text-sm font-bold">{{ formatKwh(sizingResult.inputs?.load?.annual_kwh, 0) }}</p>
                  <p class="text-[9px] text-slate-500">
                    Haushalt {{ formatKwh(sizingResult.inputs?.load?.household_kwh, 0) }} ·
                    E-Auto {{ formatKwh(sizingResult.inputs?.load?.ev_kwh, 0) }} ·
                    Wärmepumpe {{ formatKwh(sizingResult.inputs?.load?.heat_pump_kwh, 0) }}
                  </p>
                </div>
                <div class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Empfehlung</p>
                  <p class="text-sm font-bold">
                    {{ nf(sizingResult.recommendation?.pv_kwp?.base, 1) }} kWp ·
                    {{ nf(sizingResult.recommendation?.battery_kwh?.base, 1) }} kWh
                  </p>
                  <p class="text-[9px] text-slate-500">
                    {{ nf(sizingResult.recommendation?.autarky?.base * 100, 0) }} % Autarkie
                    (Bandbreite {{ nf(sizingResult.recommendation?.autarky?.low * 100, 0) }}–{{ nf(sizingResult.recommendation?.autarky?.high * 100, 0) }} %)
                  </p>
                </div>
                <div class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Notstrom</p>
                  <p class="text-sm font-bold">{{ nf(sizingResult.backup?.hours_12?.nominal_battery_kwh, 1) }} / {{ nf(sizingResult.backup?.hours_24?.nominal_battery_kwh, 1) }} kWh</p>
                  <p class="text-[9px] text-slate-500">für 12 h / 24 h ganze Wohnung (dreiphasig)</p>
                </div>
              </div>
              <p class="mt-2 text-[10px] leading-relaxed text-slate-700">{{ sizingResult.recommendation?.reason }}</p>

              <div v-if="sizingResult.grid_registration" class="mt-2 rounded border-2 border-amber-400 bg-amber-50 p-2 text-[9.5px] leading-relaxed text-amber-900">
                <p class="font-bold">Netzbetreiber: vor dem Bau anmelden</p>
                <p>{{ sizingResult.grid_registration.message }}</p>
                <p>{{ sizingResult.grid_registration.country_note }}</p>
                <ul v-if="sizingResult.checklist?.length" class="mt-1 list-disc pl-4">
                  <li v-for="item in sizingResult.checklist" :key="`grid-check-${item}`">{{ item }}</li>
                </ul>
                <p v-if="sizingResult.curtailment?.feed_in_limit_kw != null" class="mt-1 font-semibold">
                  Einspeisebegrenzung {{ nf(sizingResult.curtailment.feed_in_limit_kw, 1) }} kW:
                  abgeregelt {{ nf(sizingResult.curtailment.curtailed_kwh, 0) }} kWh/Jahr,
                  {{ formatEur(sizingResult.curtailment.loss_eur) }}/Jahr Einspeiseerlös.
                </p>
              </div>

              <div v-if="sizingResult.existing_pv?.present" class="mt-2 rounded border border-slate-300 p-2">
                <div class="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p class="text-[9px] uppercase tracking-wide text-slate-500">Deine Bestandsanlage – was tun?</p>
                    <p class="text-[11px] font-bold text-slate-900">
                      {{ nf(sizingResult.existing_pv.kwp, 1) }} kWp · Baujahr
                      {{ sizingResult.existing_pv.install_year }} ·
                      {{ sizingResult.existing_pv.operation_label }}
                    </p>
                    <p class="text-[8.5px] text-slate-600">
                      Bisher genehmigt ca.
                      {{ nf(sizingResult.existing_pv.approved_feed_in_kw, 1) }} kW
                      <template v-if="sizingResult.existing_pv.approved_feed_in_assumed">
                        (Annahme aus der Anlagenleistung – beim Netzbetreiber nachfragen)
                      </template>.
                    </p>
                  </div>
                  <span class="rounded border border-slate-300 px-1.5 py-0.5 text-[8.5px]">
                    {{ sizingResult.existing_pv.pathways?.length || 0 }} Wege verglichen
                  </span>
                </div>
                <div v-if="sizingResult.existing_pv.grid_approval?.required" class="mt-1 rounded border-2 border-amber-400 bg-amber-50 p-1.5 text-[8.5px] leading-relaxed text-amber-900">
                  <b>Mehr Leistung nur mit Zustimmung des Netzbetreibers:</b>
                  {{ sizingResult.existing_pv.grid_approval.message }}
                </div>
                <p v-if="sizingResult.existing_pv.recommendation?.reason" class="mt-1 text-[9px] leading-relaxed text-slate-800">
                  <b>Empfehlung:</b> {{ sizingResult.existing_pv.recommendation.reason }}
                </p>
                <table v-if="sizingResult.existing_pv.pathways?.length" class="mt-1 w-full border-collapse text-[8.5px]">
                  <thead>
                    <tr class="bg-slate-100 text-left">
                      <th class="border border-slate-300 px-1 py-0.5">Weg</th>
                      <th class="border border-slate-300 px-1 py-0.5">PV</th>
                      <th class="border border-slate-300 px-1 py-0.5">Speicher</th>
                      <th class="border border-slate-300 px-1 py-0.5">Autarkie</th>
                      <th class="border border-slate-300 px-1 py-0.5">Vorteil/Jahr</th>
                      <th class="border border-slate-300 px-1 py-0.5">Investition</th>
                      <th class="border border-slate-300 px-1 py-0.5">Kapitalwert</th>
                      <th class="border border-slate-300 px-1 py-0.5">Amortisation</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="path in sizingResult.existing_pv.pathways" :key="`print-existing-${path.key}-${path.subvariant}`">
                      <td class="border border-slate-300 px-1 py-0.5 font-semibold">
                        {{ path.label }}
                        <span v-if="path.curtailed_by_feed_in_limit_kwh > 0" class="block text-[7.5px] text-amber-800">
                          abgeregelt {{ nf(path.curtailed_by_feed_in_limit_kwh, 0) }} kWh/Jahr,
                          {{ formatEur(path.curtailment_loss_eur) }}
                        </span>
                      </td>
                      <td class="border border-slate-300 px-1 py-0.5">{{ nf(path.pv_kwp, 1) }} kWp</td>
                      <td class="border border-slate-300 px-1 py-0.5">{{ nf(path.battery_kwh, 1) }} kWh</td>
                      <td class="border border-slate-300 px-1 py-0.5">{{ nf(path.autarky * 100, 0) }} %</td>
                      <td class="border border-slate-300 px-1 py-0.5">{{ formatEur(path.annual_savings_eur) }}</td>
                      <td class="border border-slate-300 px-1 py-0.5">{{ formatEur(path.capex_eur) }}</td>
                      <td class="border border-slate-300 px-1 py-0.5">{{ formatEur(path.npv_eur) }}</td>
                      <td class="border border-slate-300 px-1 py-0.5">
                        {{ path.capex_eur <= 0 ? 'sofort' : (path.payback_years === null ? '> 20 a' : `${nf(path.payback_years, 1)} a`) }}
                      </td>
                    </tr>
                  </tbody>
                </table>
                <div v-if="sizingResult.existing_pv.checklist?.length" class="mt-1">
                  <p class="text-[8.5px] font-bold uppercase tracking-wide text-slate-500">Checkliste vor dem Umbau</p>
                  <ul class="list-disc pl-4 text-[8px] leading-relaxed text-slate-700">
                    <li v-for="item in sizingResult.existing_pv.checklist" :key="`existing-check-${item}`">{{ item }}</li>
                  </ul>
                </div>
              </div>

              <div class="mt-2 grid gap-2 sm:grid-cols-2">
                <div v-if="sizingResult.mobility?.active && sizingResult.mobility?.fuel !== 'none'" class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Treibstoff gespart</p>
                  <p class="text-[11px] font-bold text-slate-900">
                    {{ formatEur(sizingResult.mobility?.fuel_cost_eur) }}/Jahr
                    <span class="font-normal text-slate-600">
                      ({{ nf(sizingResult.mobility?.fuel_liters_year, 0) }} l {{ sizingResult.mobility?.fuel_label }})
                    </span>
                  </p>
                  <p class="text-[8.5px] text-slate-600">
                    Ladestrom aus PV: {{ nf((sizingResult.ev_pv_share || 0) * 100, 0) }} % ·
                    Wartung/Steuer {{ formatEur(sizingResult.mobility?.maintenance_eur) }}/Jahr
                  </p>
                </div>
                <div v-if="sizingResult.hot_water?.solar_configured" class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Solarthermie fürs Warmwasser</p>
                  <p class="text-[11px] font-bold text-slate-900">
                    deckt ca. {{ nf((sizingResult.hot_water?.solar_share || 0) * 100, 0) }} % im Jahr
                    <span class="font-normal text-slate-600">(Mai–Sept {{ nf((sizingResult.hot_water?.solar_summer_share || 0) * 100, 0) }} %)</span>
                  </p>
                  <p class="text-[8.5px] text-slate-600">
                    Kollektorfläche {{ nf(sizingResult.hot_water?.solar_area_m2, 1) }} m² ·
                    Solarwärme {{ nf(sizingResult.hot_water?.solar_heat_kwh, 0) }} kWh/Jahr ·
                    PV-Anteil {{ nf((sizingResult.hot_water?.pv_share || 0) * 100, 0) }} %
                  </p>
                  <p v-if="sizingResult.hot_water?.solar_summer_high" class="text-[8.5px] font-semibold text-amber-800">
                    Im Sommer über 85 % gedeckt: Ein Heizstab für PV-Überschuss bringt dort wenig –
                    eher im Frühjahr und Herbst.
                  </p>
                </div>
                <div v-if="sizingResult.hot_water?.configured && sizingResult.hot_water?.device !== 'none'" class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Warmwasser aus PV</p>
                  <p class="text-[11px] font-bold text-slate-900">
                    {{ nf((sizingResult.hot_water?.pv_share || 0) * 100, 0) }} % im Jahr
                    <span class="font-normal text-slate-600">(Mai–Sept {{ nf((sizingResult.hot_water?.summer_share || 0) * 100, 0) }} %)</span>
                  </p>
                  <p class="text-[8.5px] text-slate-600">
                    Brennstoff gespart: {{ nf(sizingResult.hot_water?.fuel_saved_kwh, 0) }} kWh
                    = {{ formatEur(sizingResult.hot_water?.savings_eur) }}
                    ({{ nf(
                      sizingResult.hot_water?.fuel_saved_units,
                      ['srm', 'rm'].includes(sizingResult.hot_water?.fuel_unit) ? 1 : 0,
                    ) }} {{ sizingResult.hot_water?.fuel_unit_label }})
                  </p>
                  <p v-if="sizingResult.hot_water?.boiler_runtime_avoidable" class="text-[8.5px] font-semibold text-emerald-700">
                    Kessel-Laufzeit im Sommer weitgehend vermeidbar.
                  </p>
                </div>
              </div>

              <div v-if="sizingResult.hot_water?.boiler_useful_kwh > 0" class="mt-2 rounded border border-slate-300 p-2">
                <div class="flex flex-wrap items-start justify-between gap-2">
                  <p class="text-[9px] font-bold uppercase tracking-wide text-slate-500">Deine Heizung</p>
                  <span class="text-[8.5px] text-slate-600">
                    Jahresverbrauch {{ nf(sizingResult.hot_water?.annual_fuel_quantity, 2) }}
                    {{ sizingResult.hot_water?.quantity_unit_label }}
                    · Jahresnutzungsgrad {{ nf((sizingResult.hot_water?.annual_efficiency || 0) * 100, 0) }} %
                  </span>
                </div>
                <p class="mt-1 text-[10px] leading-relaxed text-slate-800">
                  Dein Kessel liefert ca.
                  <b>{{ nf(sizingResult.hot_water?.boiler_useful_kwh, 0) }} kWh</b> Wärme im Jahr.
                  <template v-if="sizingResult.hot_water?.heating_includes_hot_water !== false">
                    Davon ca. <b>{{ nf(sizingResult.hot_water?.demand_kwh, 0) }} kWh</b> Warmwasser
                    ({{ nf((sizingResult.hot_water?.dhw_share_of_useful || 0) * 100, 0) }} %).
                    <span v-if="sizingResult.hot_water?.summer_fuel_quantity">
                      Im Sommer (Mai–Sept) verbrauchst du ca.
                      {{ nf(sizingResult.hot_water.summer_fuel_quantity, 2) }}
                      {{ sizingResult.hot_water?.quantity_unit_label }};
                      davon ca. {{ nf(sizingResult.hot_water.summer_fuel_dhw_units, 2) }}
                      {{ sizingResult.hot_water?.quantity_unit_label }} nur fürs Warmwasser.
                    </span>
                  </template>
                  <template v-else>
                    Der Verbrauch gilt nur fürs Heizen. Das Warmwasser
                    (ca. {{ nf(sizingResult.hot_water?.demand_kwh, 0) }} kWh) schätzen wir
                    separat aus der Personenzahl.
                  </template>
                </p>
                <p class="mt-1 text-[8.5px] leading-relaxed text-slate-600">
                  Brennstoff-Ersparnis durch PV:
                  {{ nf((sizingResult.hot_water?.fuel_saved_pct || 0) * 100, 0) }} % des
                  Jahresverbrauchs ({{ formatEur(sizingResult.hot_water?.savings_eur) }}/Jahr).
                  <span v-if="sizingResult.heat_pump_fuel?.active">
                    Wärmepumpe aus Brennstoff:
                    {{ nf(sizingResult.heat_pump_fuel?.wp_electric_kwh, 0) }} kWh Strom/Jahr,
                    entfallende Brennstoffkosten
                    {{ formatEur(sizingResult.heat_pump_fuel?.fuel_savings_eur) }}/Jahr
                    (Sicht Gesamtpaket).
                  </span>
                </p>
                <p v-if="sizingResult.hot_water?.plausibility_warning" class="mt-1 text-[8.5px] font-semibold text-amber-800">
                  {{ sizingResult.hot_water.plausibility_warning }}
                </p>
              </div>

              <div v-if="sizingResult.economics" class="mt-2 grid gap-2 sm:grid-cols-2">
                <div class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Sicht (a) · PV-Anlage allein</p>
                  <p class="text-[10px] text-slate-800">
                    Ersparnis {{ formatEur(sizingResult.economics?.pv_only?.annual_savings_eur) }}/Jahr ·
                    Kapitalwert {{ formatEur(sizingResult.economics?.pv_only?.npv_eur) }} ·
                    Amortisation {{ sizingResult.economics?.pv_only?.payback_years === null ? '> 20 a' : `${nf(sizingResult.economics?.pv_only?.payback_years, 1)} a` }}
                  </p>
                </div>
                <div class="rounded border border-slate-300 p-2">
                  <p class="text-[9px] uppercase tracking-wide text-slate-500">Sicht (b) · Gesamtpaket mit E-Auto</p>
                  <p class="text-[10px] text-slate-800">
                    Ersparnis {{ formatEur(sizingResult.economics?.total_package?.annual_savings_eur) }}/Jahr ·
                    Kapitalwert {{ formatEur(sizingResult.economics?.total_package?.npv_eur) }} ·
                    Amortisation {{ sizingResult.economics?.total_package?.payback_years === null ? '> 20 a' : `${nf(sizingResult.economics?.total_package?.payback_years, 1)} a` }}
                  </p>
                  <p class="text-[8.5px] text-slate-600">
                    E-Auto-Anschaffung nur enthalten, wenn ein Mehrpreis eingetragen ist
                    ({{ formatEur(sizingResult.economics?.total_package?.ev_extra_cost_eur) }}).
                  </p>
                </div>
              </div>

              <table class="mt-3 w-full border-collapse text-[9.5px]">
                <thead>
                  <tr class="bg-slate-100 text-left">
                    <th class="border border-slate-300 px-1.5 py-1">Variante</th>
                    <th class="border border-slate-300 px-1.5 py-1">PV</th>
                    <th class="border border-slate-300 px-1.5 py-1">Speicher</th>
                    <th class="border border-slate-300 px-1.5 py-1">Autarkie</th>
                    <th class="border border-slate-300 px-1.5 py-1">Eigenverbrauch</th>
                    <th class="border border-slate-300 px-1.5 py-1">Investition</th>
                    <th class="border border-slate-300 px-1.5 py-1">Amortisation</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="item in sizingResult.variants" :key="`print-variant-${item.key}`">
                    <td class="border border-slate-300 px-1.5 py-1 font-semibold">{{ item.label }}</td>
                    <td class="border border-slate-300 px-1.5 py-1">{{ nf(item.pv_kwp, 1) }} kWp</td>
                    <td class="border border-slate-300 px-1.5 py-1">{{ nf(item.battery_kwh, 1) }} kWh</td>
                    <td class="border border-slate-300 px-1.5 py-1">{{ nf(item.autarky * 100, 0) }} %</td>
                    <td class="border border-slate-300 px-1.5 py-1">{{ nf(item.self_consumption * 100, 0) }} %</td>
                    <td class="border border-slate-300 px-1.5 py-1">
                      {{ formatEur(item.capex_eur) }}
                      <span v-if="item.band?.capex_eur" class="block text-[8px] text-slate-500">
                        {{ formatEur(item.band.capex_eur.low) }}–{{ formatEur(item.band.capex_eur.high) }}
                      </span>
                    </td>
                    <td class="border border-slate-300 px-1.5 py-1">
                      {{ item.payback_years === null ? '> 20 a' : `${nf(item.payback_years, 1)} a` }}
                      <span v-if="item.band?.payback_years" class="block text-[8px] text-slate-500">
                        {{ item.band.payback_years.low === null ? '> 20' : nf(item.band.payback_years.low, 1) }}–{{ item.band.payback_years.high === null ? '> 20' : nf(item.band.payback_years.high, 1) }} a
                      </span>
                    </td>
                  </tr>
                </tbody>
              </table>
              <div class="mt-2 grid gap-3 sm:grid-cols-2">
                <div>
                  <p class="text-[9px] font-bold uppercase tracking-wide text-slate-500">Monatsbilanz (kWh)</p>
                  <table class="mt-1 w-full border-collapse text-[8.5px]">
                    <thead><tr class="bg-slate-100"><th class="border border-slate-300 px-1">Monat</th><th class="border border-slate-300 px-1">PV</th><th class="border border-slate-300 px-1">Last</th><th class="border border-slate-300 px-1">Bezug</th><th class="border border-slate-300 px-1">Einspeisung</th><th class="border border-slate-300 px-1">WW PV</th></tr></thead>
                    <tbody>
                      <tr v-for="month in sizingResult.monthly" :key="`print-month-${month.month}`">
                        <td class="border border-slate-300 px-1">{{ MONTH_LABELS[month.month - 1] }}</td>
                        <td class="border border-slate-300 px-1">{{ nf(month.pv_kwh, 0) }}</td>
                        <td class="border border-slate-300 px-1">{{ nf(month.load_kwh, 0) }}</td>
                        <td class="border border-slate-300 px-1">{{ nf(month.import_kwh, 0) }}</td>
                        <td class="border border-slate-300 px-1">{{ nf(month.export_kwh, 0) }}</td>
                        <td class="border border-slate-300 px-1">{{ nf(month.dhw_pv_kwh || 0, 0) }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <div>
                  <p class="text-[9px] font-bold uppercase tracking-wide text-slate-500">Annahmen &amp; Quellen</p>
                  <ul class="mt-1 space-y-0.5 text-[8.5px] leading-relaxed text-slate-700">
                    <li v-for="source in sizingResult.assumptions" :key="`print-source-${source.key}`">
                      {{ source.label }}: {{ source.value }} ({{ source.source }}, {{ source.year }})
                    </li>
                  </ul>
                  <p class="mt-1 text-[8.5px] leading-relaxed text-slate-600">
                    Wetter: {{ sizingResult.meta?.weather_source }} · {{ sizingResult.meta?.weather_attribution }}.
                    Lastprofile synthetisch (keine BDEW-/APCS-/HTW-Daten). Keine Rechts-, Steuer- oder Finanzberatung.
                    Netztrennung/Umschalteinrichtung und Notstromleistung durch Elektrofachkraft prüfen.
                  </p>
                </div>
              </div>
            </div>
          </div>

          <div class="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 rounded border border-slate-300 bg-slate-50 px-2 py-1.5 text-[9.5px] text-slate-700">
            <span class="inline-flex items-center gap-1">
              <span class="inline-block h-3 w-3 rounded-sm bg-blue-700"></span>
              belegt
            </span>
            <span class="inline-flex items-center gap-1">
              <span class="inline-block h-3 w-3 rounded-sm bg-red-600"></span>
              rot = starker Schatten (Jahr ≥ 10 % oder 21.12. &gt; 2 h)
            </span>
            <span class="inline-flex items-center gap-1">
              <span class="inline-block h-3 w-3 rounded-sm bg-amber-500"></span>
              gelb = mäßiger Schatten (Jahr ≥ 3 % oder 21.12. &gt; 30 min)
            </span>
            <span class="text-slate-500">Nur Hindernisse auf dem eigenen Dach; Nachbarn/Bäume folgen in Schritt 6.</span>
          </div>
          <div class="grid gap-4 sm:grid-cols-2">
            <article v-for="item in printSurfaces" :key="`print-${item.surface.id}`" class="rounded-lg border border-slate-300 p-3">
              <div class="flex items-start justify-between gap-2">
                <div>
                  <p class="text-[12px] font-bold">{{ item.surface.name }}</p>
                  <p class="text-[10px] text-slate-600">
                    {{ compassName(item.surface.azimuth) }} {{ Math.round(item.surface.azimuth) }}° ·
                    Neigung {{ Math.round(item.surface.tilt) }}° · {{ item.count }} Module · {{ nf(item.kwp, 2) }} kWp
                  </p>
                </div>
                <span v-if="item.annual_kwh !== null" class="text-[10px] font-semibold">≈ {{ nf(item.annual_kwh, 0) }} kWh/a</span>
              </div>
              <svg :viewBox="item.viewBox" class="mt-2 w-full" role="img" :aria-label="`Modulraster ${item.surface.name}`">
                <polygon :points="item.points" fill="#e2e8f0" stroke="#475569" stroke-width="0.03" />
                <g v-for="module in item.modules" :key="`print-module-${module.row}-${module.col}`">
                  <rect
                    v-if="module.state === 'usable'"
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    :fill="module.shadow?.level === 'red'
                      ? '#dc2626'
                      : module.shadow?.level === 'yellow' ? '#f59e0b' : '#1d4ed8'"
                    :fill-opacity="module.shadow && module.shadow.level !== 'none' ? 0.9 : 0.8"
                    :stroke="module.shadow && module.shadow.level !== 'none'
                      ? (module.shadow.level === 'red' ? '#7f1d1d' : '#92400e')
                      : '#ffffff'"
                    :stroke-width="module.shadow && module.shadow.level !== 'none' ? 0.05 : 0.015"
                  />
                  <rect
                    v-else
                    :x="module.x"
                    :y="module.y"
                    :width="module.width"
                    :height="module.height"
                    fill="#ffffff"
                    fill-opacity="0.5"
                    :stroke="module.state === 'excluded' ? '#f59e0b' : '#94a3b8'"
                    stroke-width="0.02"
                    stroke-dasharray="0.08 0.06"
                  />
                </g>
                <g v-for="(free, freeIndex) in item.freeModules" :key="`print-free-${freeIndex}`">
                  <polygon
                    :points="free.points"
                    :fill="free.shadow?.level === 'red'
                      ? '#dc2626'
                      : free.shadow?.level === 'yellow'
                        ? '#f59e0b'
                        : (free.valid ? '#1d4ed8' : '#ffffff')"
                    :fill-opacity="free.shadow && free.shadow.level !== 'none' ? 0.9 : (free.valid ? 0.8 : 0.4)"
                    :stroke="free.shadow && free.shadow.level !== 'none'
                      ? (free.shadow.level === 'red' ? '#7f1d1d' : '#92400e')
                      : (free.valid ? '#ffffff' : '#dc2626')"
                    stroke-width="0.02"
                    :stroke-dasharray="free.valid ? undefined : '0.08 0.05'"
                  />
                </g>
                <g v-for="(obstacle, obstacleIndex) in item.obstacles" :key="`print-obstacle-${obstacleIndex}`">
                  <polygon :points="obstacle.points" fill="#ef4444" fill-opacity="0.28" stroke="#b91c1c" stroke-width="0.03" stroke-dasharray="0.08 0.05" />
                  <text :x="obstacle.cx" :y="obstacle.cy" text-anchor="middle" fill="#7f1d1d" font-size="0.16" font-weight="600">{{ obstacle.label }}</text>
                </g>
              </svg>
              <p class="mt-1 text-[9.5px] leading-relaxed text-slate-600">
                Fläche {{ fmt(item.dimensions.width) }} × {{ fmt(item.dimensions.height) }} m ·
                Randabstand links {{ fmt(item.margins.left) }} m, rechts {{ fmt(item.margins.right) }} m,
                oben {{ fmt(item.margins.top) }} m, unten {{ fmt(item.margins.bottom) }} m
              </p>
              <p v-if="item.obstacles.length" class="mt-1 text-[9.5px] leading-relaxed text-slate-600">
                Hindernisse:
                <span v-for="(obstacle, obstacleIndex) in item.obstacles" :key="`print-obstacle-label-${obstacleIndex}`">
                  {{ obstacle.obstacle.label || 'Hindernis' }} {{ obstacle.label }}<span v-if="obstacleIndex < item.obstacles.length - 1">, </span>
                </span>
              </p>
              <p v-if="item.freeModules.length" class="mt-1 text-[9.5px] leading-relaxed text-slate-600">
                Freie Module:
                <span v-for="(free, freeIndex) in item.freeModules" :key="`print-free-label-${freeIndex}`">
                  Modul {{ free.number }}: {{ free.left_cm }} cm von links, {{ free.bottom_cm }} cm von unten ({{ free.orientationLabel }})<span v-if="!free.valid"> – außerhalb oder überlappend</span><span v-if="freeIndex < item.freeModules.length - 1">, </span>
                </span>
              </p>
              <p v-if="item.shadowCounts.red || item.shadowCounts.yellow" class="mt-1 text-[9.5px] font-semibold leading-relaxed text-slate-700">
                Schatten: {{ item.shadowCounts.red }} Modul{{ item.shadowCounts.red === 1 ? '' : 'e' }} rot,
                {{ item.shadowCounts.yellow }} gelb – im Winter besonders prüfen, lieber weglassen oder versetzen.
              </p>
            </article>
          </div>
          <p class="mt-3 border-t border-slate-300 pt-2 text-[9.5px] text-slate-600">
            SolarSicht · grobe Jahresertrag-Schätzung, keine Statik- oder Dachprüfung. Schatten aus
            Hindernissen auf dem eigenen Dach (Jahres-Direktverlust und 21.12.); Nachbargebäude/Bäume
            folgen über Schritt 6. Maße vor der Montage prüfen.
          </p>
        </section>
      </section>

      <!-- Schritt 6: Nachbarn -->
      <section v-else-if="step === 6" class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h3 class="text-sm font-semibold text-ink">Nachbarn und Hindernisse</h3>
            <p class="help mt-0.5">
              Tippe Nachbargebäude oder Bäume auf der Karte an. Wir berechnen daraus az_from, az_to
              und height – als Vorschlag, den du erst übernehmen musst.
            </p>
          </div>
          <div class="flex flex-wrap items-end gap-2">
            <label class="block">
              <span class="label mb-1 text-[10px]">Umkreis (m)</span>
              <input v-model.number="radius" type="number" min="10" max="300" step="10" class="input input-sm w-24" />
            </label>
            <button type="button" class="btn-secondary btn-sm" :disabled="osmLoading" @click="loadOsm">
              <AppIcon v-if="osmLoading" name="refresh" :size="14" class="animate-spin" />
              <AppIcon v-else name="map-pin" :size="14" />
              Gebäude laden
            </button>
            <button type="button" class="btn-primary btn-sm" :disabled="obstaclesBusy || !planner.neighbors.length" @click="calculateObstacles">
              <AppIcon v-if="obstaclesBusy" name="refresh" :size="14" class="animate-spin" />
              <AppIcon v-else name="shading" :size="14" />
              Hindernisse berechnen
            </button>
          </div>
        </div>

        <div class="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
          <div class="space-y-2">
            <PlannerMap
              ref="neighborMapRef"
              :site="site"
              mode="neighbors"
              :buildings="mapBuildings"
              :trees="mapTrees"
              :woods="mapWoods"
              :own-polygon="ownPolygon"
              :selected-neighbor-ids="selectedNeighborIds"
              :fit-token="mapFitToken"
              @toggle-neighbor="toggleNeighbor"
            />
            <div class="flex flex-wrap items-center justify-between gap-2 text-[10px] text-faint">
              <span>Antippen = auswählen/abwählen. Kartendaten: OpenStreetMap-Mitwirkende (ODbL)</span>
              <span>{{ osm.attribution || '© OpenStreetMap-Mitwirkende (ODbL)' }}</span>
            </div>
            <p v-if="!planner.own_building.polygon" class="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
              Für die Hindernis-Berechnung fehlt dein Haus. Bitte wähle es in Schritt 2 aus.
            </p>
          </div>

          <div class="space-y-2">
            <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Ausgewählte Nachbarn ({{ planner.neighbors.length }})</p>
            <div v-if="!planner.neighbors.length" class="rounded-xl border border-dashed border-line px-3 py-6 text-center text-[11.5px] text-faint">
              Noch keine Nachbarn ausgewählt.
            </div>
            <div v-for="(neighbor, index) in planner.neighbors" :key="`${neighbor.osm_id}-${index}`" class="rounded-xl border border-line bg-card p-2.5">
              <div class="flex items-start justify-between gap-2">
                <div class="min-w-0">
                  <p class="truncate text-[11.5px] font-semibold text-ink">{{ neighbor.name || neighbor.osm_id }}</p>
                  <p class="text-[9.5px] text-faint">{{ neighbor.kind === 'tree' ? 'Baum' : neighbor.kind === 'wood' ? 'Wald' : 'Gebäude' }} · {{ neighbor.osm_id }}</p>
                </div>
                <button type="button" class="icon-btn h-7 w-7 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30" :aria-label="`${neighbor.name || 'Nachbar'} entfernen`" @click="removeNeighbor(index)">
                  <AppIcon name="x" :size="13" />
                </button>
              </div>
              <div class="mt-2">
                <span class="flex justify-between text-[10px] font-semibold text-muted">
                  <span>Höhe über Boden</span>
                  <span class="tabular-nums text-ink">{{ neighbor.height_m === null ? 'unbekannt' : `${fmt(neighbor.height_m)} m` }}</span>
                </span>
                <input
                  :value="neighbor.height_m ?? 8"
                  type="range"
                  min="0"
                  max="30"
                  step="0.5"
                  class="range mt-1"
                  :aria-label="`Höhe von ${neighbor.name || neighbor.osm_id}`"
                  @input="neighbor.height_m = Number($event.target.value)"
                />
                <div class="mt-1 flex items-center gap-1">
                  <button v-for="floors in neighborFloors" :key="floors" type="button" class="btn-secondary btn-xs" @click="quickHeight(neighbor, floors)">
                    {{ floors }} Stock{{ floors > 1 ? 'werke' : 'werk' }} + Dach
                  </button>
                  <input v-model.number="neighbor.height_m" type="number" min="0" max="30" step="0.5" class="input input-sm ml-auto w-20 text-right" :aria-label="`Höhe als Zahl für ${neighbor.name || neighbor.osm_id}`" />
                </div>
              </div>
              <label class="mt-2 block">
                <span class="label mb-1 text-[10px]">Ziel</span>
                <select v-model="neighbor.obstacle_target" class="select input-sm">
                  <option value="global">Für alle Flächen</option>
                  <optgroup v-for="group in inverterGroups" :key="group.id" :label="group.name">
                    <option v-for="mppt in group.mppts" :key="mppt.id" :value="mppt.id">{{ mppt.name }}</option>
                  </optgroup>
                </select>
              </label>
            </div>
          </div>
        </div>

        <div v-if="proposals" class="space-y-3 rounded-xl border border-accent-300 bg-card p-3 dark:border-accent-800/60">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[12px] font-semibold text-ink">Vorschau: Sonnenbahn und Klartext</p>
            <span class="badge-amber">{{ proposals.obstacles.length }} Vorschläge – noch nicht gespeichert</span>
          </div>
          <div v-if="proposals.warnings?.length" class="space-y-1">
            <p v-for="warning in proposals.warnings" :key="warning" class="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[10.5px] text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
              {{ warning }}
            </p>
          </div>
          <div class="grid gap-3 lg:grid-cols-[minmax(0,1fr)_300px]">
            <svg viewBox="0 0 560 270" class="w-full rounded-xl border border-line bg-raised/40" role="img" aria-label="Sonnenbahn mit den vorgeschlagenen Hindernissen">
              <g class="text-faint">
                <line v-for="tick in AZ_TICKS" :key="`az-${tick}`" :x1="chartX(tick)" :y1="CHART.top" :x2="chartX(tick)" :y2="CHART.top + CHART_PLOT.height" class="stroke-line" stroke-width="1" />
                <line v-for="tick in ELEVATION_TICKS" :key="`el-${tick}`" :x1="CHART.left" :y1="chartY(tick)" :x2="CHART.left + CHART_PLOT.width" :y2="chartY(tick)" class="stroke-line" stroke-width="1" />
              </g>
              <g class="fill-faint text-[8px]">
                <text v-for="tick in ELEVATION_TICKS" :key="`el-label-${tick}`" :x="CHART.left - 6" :y="chartY(tick) + 3" text-anchor="end">{{ tick }}°</text>
                <text v-for="tick in AZ_TICKS" :key="`az-label-${tick}`" :x="chartX(tick)" :y="CHART.height - 18" text-anchor="middle">{{ tick }}°</text>
              </g>
              <rect
                v-for="(rect, index) in proposalRects"
                :key="`prop-${index}`"
                :x="rect.x"
                :y="rect.y"
                :width="rect.width"
                :height="rect.height"
                :fill="rect.target === 'global' ? '#64748b' : '#0ea5e9'"
                fill-opacity="0.26"
                :stroke="rect.target === 'global' ? '#64748b' : '#0ea5e9'"
                stroke-opacity="0.55"
                stroke-width="1"
              />
              <polyline :points="summerPolyline" fill="none" stroke="#f59e0b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
              <polyline :points="winterPolyline" fill="none" stroke="#0ea5e9" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
              <g class="text-[9px] font-semibold">
                <line :x1="CHART.left + 2" :y1="CHART.top + 2" :x2="CHART.left + 20" :y2="CHART.top + 2" stroke="#f59e0b" stroke-width="2.4" />
                <text :x="CHART.left + 25" :y="CHART.top + 5" class="fill-muted">21. Juni</text>
                <line :x1="CHART.left + 92" :y1="CHART.top + 2" :x2="CHART.left + 110" :y2="CHART.top + 2" stroke="#0ea5e9" stroke-width="2.4" />
                <text :x="CHART.left + 115" :y="CHART.top + 5" class="fill-muted">21. Dezember</text>
              </g>
            </svg>
            <div class="space-y-2">
              <div v-for="item in proposalTexts" :key="`${item.osm_id}-${item.target}-${item.az_from}`" class="rounded-lg border border-line bg-raised/40 p-2.5">
                <p class="text-[11px] font-semibold text-ink">
                  {{ item.name }} <span class="font-normal text-faint">· {{ item.object_height_m }} m · {{ item.targetLabel }}</span>
                </p>
                <p class="mt-1 text-[11px] leading-relaxed text-muted">
                  Im Winter {{ item.winterText }}, im Sommer {{ item.summerText }}.
                </p>
                <p class="mt-0.5 text-[9.5px] text-faint">
                  Azimut {{ Math.round(item.az_from) }}°–{{ Math.round(item.az_to) }}° · Höhenwinkel {{ item.height }}° · {{ item.distance_m }} m entfernt
                </p>
              </div>
              <div class="flex flex-wrap justify-end gap-2 border-t border-line pt-2">
                <button type="button" class="btn-secondary btn-sm" :disabled="obstaclesBusy" @click="proposals = null">Abbrechen</button>
                <button type="button" class="btn-primary btn-sm" :disabled="obstaclesBusy || !proposals.obstacles.length" @click="applyProposals">
                  <AppIcon v-if="obstaclesBusy" name="refresh" :size="14" class="animate-spin" />
                  Übernehmen
                </button>
              </div>
            </div>
          </div>
        </div>

        <p v-if="osmApplied" class="rounded-lg border border-accent-200 bg-accent-50 px-3 py-2 text-[11.5px] text-accent-800 dark:border-accent-800/60 dark:bg-accent-900/15 dark:text-accent-200">
          {{ osmApplied }} Hindernisse wurden als „osm“ gespeichert. Beim nächsten Berechnen werden nur
          diese ersetzt – deine manuellen Hindernisse bleiben.
        </p>
      </section>

      <!-- Schritt 7: Ergebnis -->
      <section v-else-if="step === 7" class="space-y-4">
        <PlannerResultStep
          :result="sizingResult"
          :loading="sizingLoading"
          :error="sizingError"
          :planned-kwp="totals.kwp"
          :planned-modules="totals.count"
          :module-wp="Number(plannerModuleType?.wp || 410)"
          :target-kwp="targetKwp"
          :inverter-info="resultInverterInfo"
          :occupied-kwp="totals.kwp"
          :occupied-surfaces="occupiedSurfaceCount"
          :applying="applyingVariant"
          :demo="mockMode"
          :string-shadow-notes="stringShadowNotes"
          @refresh="loadSizing({ force: true })"
          @apply="applySizingVariant"
          @go-modules="step = 5"
          @print="printPlanner"
        />
      </section>
    </div>

    <template #footer>
      <div class="flex flex-wrap items-center gap-2">
        <button type="button" class="btn-ghost btn-sm" :disabled="busy" @click="close">Abbrechen</button>
        <button
          v-if="!confirmResetPlanner"
          type="button"
          class="btn-ghost btn-sm"
          :disabled="busy"
          title="Haus, Dach, Module, Nachbarn und Ziel leeren – z. B. für ein anderes Haus"
          @click="confirmResetPlanner = true"
        >
          <AppIcon name="refresh" :size="14" />
          Neu beginnen
        </button>
        <span v-else class="flex flex-wrap items-center gap-1.5 text-[11px] text-ink">
          Alles im Planer leeren?
          <button type="button" class="btn-secondary btn-xs" @click="resetPlanner">Ja, leeren</button>
          <button type="button" class="btn-ghost btn-xs" @click="confirmResetPlanner = false">Nein</button>
        </span>
        <span v-if="busy" class="text-[11px] font-medium text-accent-700 dark:text-accent-300">{{ busyLabel }}</span>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <button v-if="step > 1" type="button" class="btn-secondary btn-sm" :disabled="busy" @click="goBack">
          <AppIcon name="arrow-left" :size="14" />
          Zurück
        </button>
        <button
          v-if="step < 7"
          type="button"
          class="btn-secondary btn-sm"
          :disabled="busy || (step === 4 && !step3Valid) || plannerInverterBusy || (step === 1 && energyBusy)"
          :title="step === 4 && !step3Valid ? 'Bitte Modultyp und Spannungsgrenze festlegen.' : undefined"
          @click="goNext"
        >
          <AppIcon v-if="plannerInverterBusy" name="refresh" :size="14" class="animate-spin" />
          Weiter
          <AppIcon v-if="!plannerInverterBusy" name="arrow-right" :size="14" />
        </button>
        <button type="button" class="btn-primary btn-sm" :disabled="busy" @click="saveAndClose">
          <AppIcon v-if="busy" name="refresh" :size="14" class="animate-spin" />
          {{ busy ? busyLabel : 'Planer speichern' }}
        </button>
      </div>
    </template>
  </ModalShell>
</template>


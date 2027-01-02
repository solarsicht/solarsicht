<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import StringCheckList from '@/components/config/StringCheckList.vue'
import {
  COMPASS,
  MODULE_TECHS,
  MOUNTING_OPTIONS,
  TRACKING_OPTIONS,
  azCompass,
  deepClone,
  moduleTech,
  nf,
} from '@/lib/utils'
import {
  defaultInverter,
  defaultMppt,
  ensureUniqueIds,
  getModuleDefaults,
  inverterKwp,
  normalizeMppt,
  normalizeVictronRef,
  sectionReset,
} from '@/lib/site'
import { MODULE_TEMPLATES } from '@/lib/planner'
import { GENERIC_INVERTER_TEMPLATES, INVERTER_TEMPLATES } from '@/data/inverterTemplates'
import {
  INVERTER_BATTERY_GROUPS,
  inverterBatteryBadge,
  inverterBatteryVoltageLabel,
  inverterSecondaryHint,
  inverterSourceInfo,
  inverterTemplateOptionLabel,
  splitInverterTemplates,
  INVERTER_LIABILITY_HINT,
} from '@/lib/inverterPicker'
import {
  checkMpptStrings,
  checkStringInput,
  normalizeModuleData,
  normalizeStringInputs,
  suggestLayout,
} from '@/lib/stringCheck'
import { api } from '@/lib/api'
import { LOCAL_SOURCE_DEFAULT_UNIT, LOCAL_SOURCE_KINDS, LOCAL_SOURCE_PV_INPUTS, normalizeLocalSource, normalizeLocalPvInputs } from '@/lib/site'
import {
  parseVictronRefKey,
  victronDeviceOptions,
  victronRefKey,
  victronRefLabel,
} from '@/lib/victron'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const inverters = ref([])
const openInverters = ref({})
const openMppts = ref({})
const pendingDelete = ref('')
const validationMessage = ref('')
const victronDevices = ref([])
const victronLoading = ref(false)
const victronError = ref('')
const designMin = ref(-20)
const designColdSunny = ref(0)
const designMaxCell = ref(70)
const templateSearch = ref({})
const templateChoice = ref({})
const pendingTemplate = ref(null)

const templateList = computed(() => INVERTER_TEMPLATES)

function optionalNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}

function templateById(id) {
  return templateList.value.find((template) => template.id === id) || null
}

function filteredTemplates(inv) {
  const query = String(templateSearch.value[inv.id] || '').toLowerCase().trim()
  if (!query) return templateList.value
  return templateList.value.filter((template) => (
    inverterTemplateOptionLabel(template).toLowerCase().includes(query)
  ))
}

/** Beide Gruppen als optgroups – keine Vorlage wird ausgeblendet. */
function filteredTemplateGroups(inv) {
  const split = splitInverterTemplates(filteredTemplates(inv))
  return INVERTER_BATTERY_GROUPS
    .map((group) => ({
      ...group,
      templates: group.value === 'with_battery'
        ? split.withBattery
        : group.value === 'without_battery'
          ? split.withoutBattery
          : split.victron,
    }))
    .filter((group) => group.templates.length > 0)
}

function templateValue(inv) {
  return templateChoice.value[inv.id] || ''
}

function selectedTemplate(inv) {
  return templateById(templateChoice.value[inv.id])
}

function selectedSource(inv) {
  return inverterSourceInfo(selectedTemplate(inv))
}

function selectedSecondaryHint(inv) {
  return inverterSecondaryHint(selectedTemplate(inv))
}

function setTemplateChoice(inv, event) {
  templateChoice.value = {
    ...templateChoice.value,
    [inv.id]: String(event.target.value || ''),
  }
}

function defaultInput(mppt, index) {
  const template = MODULE_TEMPLATES[0]
  return {
    id: `${mppt.id || 'mppt'}_in_${index + 1}`,
    module_type: deepClone(template),
    modules: 0,
    surface_id: null,
  }
}

function ensureInputSlots(mppt, inverter) {
  if (!Array.isArray(mppt.inputs)) mppt.inputs = []
  const target = Math.max(
    1,
    Math.min(8, Math.round(Number(mppt.input_count ?? inverter?.inputs_per_mppt) || 2)),
  )
  while (mppt.inputs.length < target) {
    mppt.inputs.push(defaultInput(mppt, mppt.inputs.length))
  }
  return mppt.inputs
}

function inputCount(mppt, inverter) {
  return Math.max(
    1,
    Math.min(8, Math.round(Number(mppt.input_count ?? inverter?.inputs_per_mppt) || 2)),
  )
}

function setInputCount(mppt, inverter) {
  mppt.input_count = Math.max(1, Math.min(8, Math.round(Number(mppt.input_count) || 1)))
  ensureInputSlots(mppt, inverter)
}

function addInput(mppt, inverter) {
  ensureInputSlots(mppt, inverter)
  if (mppt.inputs.length >= 8) return
  mppt.inputs.push(defaultInput(mppt, mppt.inputs.length))
}

function removeInput(mppt, index) {
  mppt.inputs.splice(index, 1)
}

function inputSurfaceName(input) {
  const surface = (props.site.planner?.surfaces || []).find(
    (item) => item.id === input.surface_id,
  )
  return surface?.name || ''
}

function moduleTemplateValue(input) {
  const id = input?.module_type?.id
  return MODULE_TEMPLATES.some((template) => template.id === id) ? id : 'custom'
}

function setModuleTemplate(input, event) {
  const selected = String(event.target.value || '')
  const template = MODULE_TEMPLATES.find((item) => item.id === selected)
  if (template) {
    input.module_type = deepClone(template)
    return
  }
  input.module_type = {
    ...normalizeModuleData(input.module_type),
    id: 'custom',
    name: 'Eigene Werte',
  }
}

function normalizeInputModules(input) {
  input.modules = Math.max(0, Math.min(200, Math.round(Number(input.modules) || 0)))
}

function markCustomModule(input) {
  if (!input?.module_type) return
  input.module_type.id = 'custom'
  input.module_type.name = 'Eigene Werte'
}

function copyFirstInput(mppt, input, index) {
  if (index === 0 || !mppt.inputs[0]) return
  input.module_type = deepClone(mppt.inputs[0].module_type)
}

function inputResult(input, mppt, inverter) {
  return checkStringInput(input, {
    ...inverter,
    max_dc_voltage_v: inverter.max_dc_voltage_v,
  }, {
    design_min_temp_c: designMin.value === '' ? -20 : Number(designMin.value),
    cold_sunny_cell_temp_c: designColdSunny.value === '' ? 0 : Number(designColdSunny.value),
    design_max_cell_temp_c: designMaxCell.value === '' ? 70 : Number(designMaxCell.value),
    planner: { design_max_voltage_v: props.site.planner?.design_max_voltage_v ?? null },
  })
}

const victronEnabled = computed(() => Boolean(props.site.sources?.victron?.enabled))
const victronOptions = computed(() => victronDeviceOptions(victronDevices.value))

async function loadVictronDevices() {
  victronDevices.value = []
  victronError.value = ''
  if (!victronEnabled.value) return
  victronLoading.value = true
  try {
    const payload = await api.get('sources/victron/devices', { timeout: 15000 })
    victronDevices.value = Array.isArray(payload?.devices) ? payload.devices : []
    if (!payload?.ok) victronError.value = payload?.error || ''
  } catch (error) {
    victronError.value = error?.message || 'Victron-Geräte konnten nicht geladen werden.'
  } finally {
    victronLoading.value = false
  }
}

const localTest = ref({})
function setLocalKind(inv, kind) {
  if (!kind) { inv.local_source = null; return }
  const previousKind = inv.local_source?.kind
  inv.local_source = normalizeLocalSource({ ...(inv.local_source || {}), kind, host: inv.local_source?.host || '' })
  if (previousKind !== kind) {
    inv.local_source.modbus_slave = LOCAL_SOURCE_DEFAULT_UNIT[kind] ?? 1
    inv.local_source.port = null
  }
  const inputs = LOCAL_SOURCE_PV_INPUTS[kind] || 0
  if (inputs) {
    inv.mppts.forEach((mppt, index) => {
      if (!mppt.local_pv_inputs?.length && index < inputs) mppt.local_pv_inputs = [index + 1]
    })
  }
}
function toggleLocalInput(mppt, n, on) {
  const set = new Set(mppt.local_pv_inputs || [])
  if (on) set.add(n); else set.delete(n)
  mppt.local_pv_inputs = normalizeLocalPvInputs([...set])
}
const localSearch = ref({})
async function searchSolarman(inv) {
  localSearch.value = { ...localSearch.value, [inv.id]: { busy: true } }
  try {
    const hint = typeof window !== 'undefined' ? window.location.hostname : ''
    const result = await api.get(`sources/local/discover?hint=${encodeURIComponent(hint)}`, { timeout: 20000 })
    const sticks = Array.isArray(result?.sticks) ? result.sticks : []
    localSearch.value = { ...localSearch.value, [inv.id]: { sticks, done: true } }
    if (sticks.length === 1 && !inv.local_source.host) useStick(inv, sticks[0])
  } catch (error) {
    localSearch.value = { ...localSearch.value, [inv.id]: { error: error?.message || 'Suche fehlgeschlagen.' } }
  }
}
function useStick(inv, stick) {
  inv.local_source = normalizeLocalSource({ ...inv.local_source, host: stick.ip, logger_serial: stick.serial })
  localTest.value = { ...localTest.value, [inv.id]: null }
}
async function testLocalSource(inv) {
  const source = normalizeLocalSource(inv.local_source)
  if (!source?.host) return
  localTest.value = { ...localTest.value, [inv.id]: { busy: true } }
  try {
    const result = await api.post('sources/local/test', source, { timeout: 20000 })
    localTest.value = { ...localTest.value, [inv.id]: result.ok ? { values: result.values } : { error: result.error || 'Keine Antwort.' } }
  } catch (error) {
    localTest.value = { ...localTest.value, [inv.id]: { error: error?.message || 'Test fehlgeschlagen.' } }
  }
}
function setInverterVictron(inv, event) {
  inv.victron_ref = parseVictronRefKey(event.target.value)
}

function setMpptVictron(mppt, event) {
  mppt.victron_ref = parseVictronRefKey(event.target.value)
}

function refValue(ref) {
  return victronRefKey(ref)
}

function refLabel(ref) {
  return victronRefLabel(ref, victronDevices.value)
}

const totalKwp = computed(() => inverters.value.reduce((sum, inv) => sum + inverterKwp(inv), 0))
const totalAc = computed(() => inverters.value.reduce((sum, inv) => sum + Number(inv.ac_power_kw || 0), 0))
const totalMppts = computed(() => inverters.value.reduce((sum, inv) => sum + inv.mppts.length, 0))
const totalRatio = computed(() => (totalAc.value ? totalKwp.value / totalAc.value : 0))
const errors = computed(() => {
  const list = []
  if (!inverters.value.length) list.push('Mindestens ein Wechselrichter ist erforderlich.')
  for (const [index, inv] of inverters.value.entries()) {
    if (!String(inv.name || '').trim()) list.push(`Wechselrichter ${index + 1}: Name fehlt.`)
    if (Number(inv.ac_power_kw) <= 0) list.push(`${inv.name || `Wechselrichter ${index + 1}`}: AC-Leistung muss größer als 0 sein.`)
    for (const mppt of inv.mppts) {
      if (!String(mppt.name || '').trim()) list.push(`MPPT bei ${inv.name || 'Wechselrichter'}: Name fehlt.`)
      if (Number(mppt.power_kwp) < 0) list.push(`${mppt.name || 'MPPT'}: kWp darf nicht negativ sein.`)
      for (const [inputIndex, input] of (mppt.inputs || []).entries()) {
        if (Number(input.modules) > 200) {
          list.push(`${mppt.name || 'MPPT'}, Anschluss ${inputIndex + 1}: höchstens 200 Module.`)
        }
        if (Number(input.modules) > 0 && !(Number(input.module_type?.wp) > 0)) {
          list.push(`${mppt.name || 'MPPT'}, Anschluss ${inputIndex + 1}: Modulleistung (Wp) fehlt.`)
        }
      }
    }
  }
  return [...new Set(list)]
})

function toggleInverter(id) {
  openInverters.value = { ...openInverters.value, [id]: !openInverters.value[id] }
}

function toggleMppt(id) {
  openMppts.value = { ...openMppts.value, [id]: !openMppts.value[id] }
}

// Alles auf einmal ein- oder ausklappen (lange Dialoge mit mehreren Flächen übersichtlich halten)
const anyOpen = computed(() => Object.values(openInverters.value).some(Boolean) || Object.values(openMppts.value).some(Boolean))
function setAllOpen(open) {
  const invOpen = {}
  const mpptOpen = {}
  for (const inv of inverters.value) {
    invOpen[inv.id] = open
    for (const mppt of inv.mppts) mpptOpen[mppt.id] = open
  }
  openInverters.value = invOpen
  openMppts.value = mpptOpen
}

// Einklappen vom Ende eines Abschnitts: danach zur Kopfzeile springen, damit man nicht sucht, wo man war
function collapseFromBottom(kind, id, event) {
  const box = event?.currentTarget?.closest(kind === 'mppt' ? 'article' : 'section')
  if (kind === 'mppt') openMppts.value = { ...openMppts.value, [id]: false }
  else openInverters.value = { ...openInverters.value, [id]: false }
  if (box) nextTick(() => box.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
}

function inverterIndex(inv) {
  const index = inverters.value.findIndex((item) => item.id === inv.id)
  return index >= 0 ? index + 1 : inverters.value.length + 1
}

function mpptDefaultName(inv, number) {
  return `WR ${inverterIndex(inv)} · MPPT ${number}`
}

function addInverter() {
  const inv = defaultInverter(inverters.value.length + 1)
  const mpptDefaults = getModuleDefaults(props.site)
  const mppt = normalizeMppt(defaultMppt(props.site, 1, {
    name: mpptDefaultName(inv, 1),
    power_kwp: 5,
    module_tech: mpptDefaults.module_tech,
    temp_coeff_pct: mpptDefaults.temp_coeff_pct,
  }), props.site)
  ensureInputSlots(mppt, inv)
  inv.mppts = [mppt]
  inverters.value.push(inv)
  openInverters.value = { ...openInverters.value, [inv.id]: true }
  openMppts.value = { ...openMppts.value, [mppt.id]: true }
}

function addMppt(inverter) {
  const nextIndex = inverter.mppts.length + 1
  const mppt = normalizeMppt(defaultMppt(props.site, nextIndex, {
    name: mpptDefaultName(inverter, nextIndex),
    power_kwp: 5,
  }), props.site)
  ensureInputSlots(mppt, inverter)
  inverter.mppts.push(mppt)
  openInverters.value = { ...openInverters.value, [inverter.id]: true }
  openMppts.value = { ...openMppts.value, [mppt.id]: true }
}

function removeInverter(index) {
  if (inverters.value.length <= 1) return
  inverters.value.splice(index, 1)
  pendingDelete.value = ''
}

function removeMppt(inverter, index) {
  inverter.mppts.splice(index, 1)
  pendingDelete.value = ''
}

function moveMppt(inverter, index, event) {
  const targetId = event.target.value
  if (!targetId) return
  const target = inverters.value.find((inv) => inv.id === targetId)
  if (!target) return
  const [mppt] = inverter.mppts.splice(index, 1)
  target.mppts.push(mppt)
  openInverters.value = { ...openInverters.value, [target.id]: true }
  openMppts.value = { ...openMppts.value, [mppt.id]: true }
  event.target.value = ''
}

function onTechChange(mppt) {
  const tech = moduleTech(mppt.module_tech)
  mppt.temp_coeff_pct = tech.coeff
}

function reset() {
  const defaults = sectionReset('inverters', props.site)
  inverters.value = deepClone(defaults.inverters)
  const invOpen = {}
  const mpptOpen = {}
  for (const inv of inverters.value) {
    invOpen[inv.id] = true
    for (const mppt of inv.mppts) {
      mppt.inputs = normalizeStringInputs(mppt)
      ensureInputSlots(mppt, inv)
      mpptOpen[mppt.id] = true
    }
  }
  openInverters.value = invOpen
  openMppts.value = mpptOpen
  pendingDelete.value = ''
  validationMessage.value = ''
  pendingTemplate.value = null
}

function save() {
  if (errors.value.length) {
    validationMessage.value = errors.value[0]
    return
  }
  const next = deepClone(props.site)
  const prepared = ensureUniqueIds({ ...deepClone(props.site), inverters: deepClone(inverters.value) })
  next.inverters = prepared.inverters
  for (const inverter of next.inverters) {
    for (const key of [
      'max_dc_voltage_v',
      'mppt_min_v',
      'mppt_max_v',
      'start_voltage_v',
      'max_input_current_a',
      'max_short_circuit_current_a',
    ]) {
      inverter[key] = optionalNumber(inverter[key])
    }
    inverter.inputs_per_mppt = Math.max(1, Math.min(8, Math.round(Number(inverter.inputs_per_mppt) || 2)))
    for (const mppt of inverter.mppts || []) {
      mppt.inputs = normalizeStringInputs(mppt)
      mppt.input_count = mppt.input_count === null || mppt.input_count === undefined
        ? null
        : Math.max(1, Math.min(8, Math.round(Number(mppt.input_count) || 1)))
      mppt.max_input_current_a = optionalNumber(mppt.max_input_current_a)
      mppt.max_short_circuit_current_a = optionalNumber(mppt.max_short_circuit_current_a)
    }
  }
  next.design_min_temp_c = designMin.value === '' ? -20 : Number(designMin.value)
  next.cold_sunny_cell_temp_c = designColdSunny.value === '' ? 0 : Number(designColdSunny.value)
  next.design_max_cell_temp_c = designMaxCell.value === '' ? 70 : Number(designMaxCell.value)
  emit('save', next)
}

function ratioLabel(inv) {
  const ac = Number(inv.ac_power_kw || 0)
  return ac ? (inverterKwp(inv) / ac).toFixed(2).replace('.', ',') : '–'
}

function mpptName(mppt) {
  return mppt.name || 'Unbenannter MPPT'
}

function checkFor(mppt, inverter) {
  return checkMpptStrings(mppt, inverter, {
    design_min_temp_c: designMin.value === '' ? -20 : Number(designMin.value),
    cold_sunny_cell_temp_c: designColdSunny.value === '' ? 0 : Number(designColdSunny.value),
    design_max_cell_temp_c: designMaxCell.value === '' ? 70 : Number(designMaxCell.value),
    planner: { design_max_voltage_v: props.site.planner?.design_max_voltage_v ?? null },
  })
}

function layoutKwp(mppt) {
  return (mppt.inputs || []).reduce((sum, input) => (
    sum + Math.max(0, Number(input.modules) || 0) * Number(input.module_type?.wp || 0) / 1000
  ), 0)
}

function kwpDiffers(mppt) {
  return layoutKwp(mppt) > 0
    && Math.abs(layoutKwp(mppt) - Number(mppt.power_kwp || 0)) > 0.005
}

function applyLayoutKwp(mppt) {
  mppt.power_kwp = Math.round(layoutKwp(mppt) * 100) / 100
}

function inputHint(mppt, inverter) {
  const total = (mppt.inputs || []).reduce((sum, input) => sum + Math.max(0, Number(input.modules) || 0), 0)
  if (!total) return ''
  const moduleType = (mppt.inputs || []).find((input) => input.modules > 0)?.module_type
  if (!moduleType) return ''
  const suggestion = suggestLayout(total, moduleType, {
    max_voltage_v: inverter.max_dc_voltage_v ?? props.site.planner?.design_max_voltage_v,
    max_input_current_a: mppt.max_input_current_a ?? inverter.max_input_current_a,
    max_short_circuit_current_a: mppt.max_short_circuit_current_a
      ?? inverter.max_short_circuit_current_a,
    design_min_temp_c: designMin.value === '' ? -20 : Number(designMin.value),
    cold_sunny_cell_temp_c: designColdSunny.value === '' ? 0 : Number(designColdSunny.value),
    design_max_cell_temp_c: designMaxCell.value === '' ? 70 : Number(designMaxCell.value),
  }, inputCount(mppt, inverter))
  return suggestion?.hint || ''
}

function startTemplateApply(inv, templateId) {
  const template = templateById(templateId)
  if (!template) return
  const mismatch = inv.mppts.length > 0 && inv.mppts.length !== template.mppts.length
  if (mismatch) {
    pendingTemplate.value = {
      inverterId: inv.id,
      templateId: template.id,
      message: `Die Vorlage „${template.model}“ hat ${template.mppts.length} MPPTs, `
        + `dein Wechselrichter hat ${inv.mppts.length}. `
        + 'Bestehende Ausrichtungen und Verschaltungen bleiben erhalten; '
        + 'zusätzliche MPPTs werden angelegt, überzählige bleiben bestehen.',
    }
    return
  }
  applyTemplate(inv, template)
}

function confirmTemplateApply() {
  const pending = pendingTemplate.value
  if (!pending) return
  const inv = inverters.value.find((item) => item.id === pending.inverterId)
  const template = templateById(pending.templateId)
  if (inv && template) applyTemplate(inv, template)
  pendingTemplate.value = null
}

function applyTemplate(inv, template) {
  inv.ac_power_kw = Number(template.ac_power_kw) || inv.ac_power_kw
  inv.max_dc_voltage_v = template.max_dc_voltage_v
  inv.mppt_min_v = template.mppt_min_v
  inv.mppt_max_v = template.mppt_max_v
  inv.start_voltage_v = template.start_voltage_v
  inv.template_id = template.id
  inv.inputs_per_mppt = Math.max(1, Math.min(8, Number(template.mppts?.[0]?.input_count) || 2))
  inv.max_input_current_a = template.mppts?.[0]?.max_input_current_a ?? null
  inv.max_short_circuit_current_a = template.mppts?.[0]?.max_short_circuit_current_a ?? null
  template.mppts.forEach((mpptTemplate, index) => {
    let mppt = inv.mppts[index]
    if (!mppt) {
      mppt = normalizeMppt(defaultMppt(props.site, index + 1, {
        name: mpptDefaultName(inv, index + 1),
        power_kwp: 5,
      }), props.site)
      inv.mppts.push(mppt)
    }
    mppt.input_count = Math.max(1, Math.min(8, Number(mpptTemplate.input_count) || 2))
    mppt.max_input_current_a = mpptTemplate.max_input_current_a ?? null
    mppt.max_short_circuit_current_a = mpptTemplate.max_short_circuit_current_a ?? null
    ensureInputSlots(mppt, inv)
    openMppts.value = { ...openMppts.value, [mppt.id]: true }
  })
  openInverters.value = { ...openInverters.value, [inv.id]: true }
  templateChoice.value = { ...templateChoice.value, [inv.id]: template.id }
  templateSearch.value = { ...templateSearch.value, [inv.id]: '' }
  validationMessage.value = ''
}

function templateSourceLabel(template) {
  if (!template) return ''
  const manufacturer = template.manufacturer || 'Unbekannt'
  return `${manufacturer} · ${template.model}`
}

// Placed at the end: the immediate watcher uses computed values/functions
// declared above (victronEnabled, loadVictronDevices) – calling them before
// their declaration threw "Cannot access ... before initialization".
watch(
  () => props.open,
  (open) => {
    if (!open) return
    inverters.value = deepClone(props.site.inverters || [])
    designMin.value = Number(props.site.design_min_temp_c ?? -20)
    designColdSunny.value = Number(props.site.cold_sunny_cell_temp_c ?? 0)
    designMaxCell.value = Number(props.site.design_max_cell_temp_c ?? 70)
    const invOpen = {}
    const mpptOpen = {}
    const choices = {}
    const searches = {}
    inverters.value.forEach((inv, index) => {
      inv.victron_ref = normalizeVictronRef(inv.victron_ref)
      inv.local_source = normalizeLocalSource(inv.local_source)
      for (const key of [
        'max_dc_voltage_v',
        'mppt_min_v',
        'mppt_max_v',
        'start_voltage_v',
        'max_input_current_a',
        'max_short_circuit_current_a',
      ]) {
        inv[key] = optionalNumber(inv[key])
      }
      inv.inputs_per_mppt = Math.max(1, Math.min(8, Math.round(Number(inv.inputs_per_mppt) || 2)))
      inv.template_id = inv.template_id ? String(inv.template_id) : null
      choices[inv.id] = inv.template_id || ''
      searches[inv.id] = ''
      invOpen[inv.id] = index === 0
      inv.mppts.forEach((mppt) => {
        mppt.victron_ref = normalizeVictronRef(mppt.victron_ref)
        mppt.local_pv_inputs = normalizeLocalPvInputs(mppt.local_pv_inputs)
        mppt.inputs = normalizeStringInputs(mppt)
        mppt.input_count = mppt.input_count === null || mppt.input_count === undefined
          ? null
          : Math.max(1, Math.min(8, Math.round(Number(mppt.input_count) || 1)))
        mppt.max_input_current_a = optionalNumber(mppt.max_input_current_a)
        mppt.max_short_circuit_current_a = optionalNumber(mppt.max_short_circuit_current_a)
        ensureInputSlots(mppt, inv)
        mpptOpen[mppt.id] = false
      })
    })
    templateChoice.value = choices
    templateSearch.value = searches
    pendingTemplate.value = null
    openInverters.value = invOpen
    openMppts.value = mpptOpen
    pendingDelete.value = ''
    validationMessage.value = ''
    loadVictronDevices()
  },
  { immediate: true },
)
</script>

<template>
  <ModalShell
    :open="open"
    title="Wechselrichter & MPPT"
    subtitle="Jede Fläche gehört genau einem Wechselrichter. Clipping, Verluste und HA-Sensoren werden je Gerät gepflegt."
    size="2xl"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="space-y-4">
      <div class="grid grid-cols-2 gap-2 rounded-xl border border-line bg-raised/50 p-3 sm:grid-cols-4">
        <div>
          <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Wechselrichter</p>
          <p class="mt-0.5 text-lg font-semibold tabular-nums text-ink">{{ inverters.length }}</p>
        </div>
        <div>
          <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">MPPTs</p>
          <p class="mt-0.5 text-lg font-semibold tabular-nums text-ink">{{ totalMppts }}</p>
        </div>
        <div>
          <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">DC-Leistung</p>
          <p class="mt-0.5 text-lg font-semibold tabular-nums text-ink">{{ nf(totalKwp, 2) }} <span class="text-[11px] font-medium text-faint">kWp</span></p>
        </div>
        <div>
          <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">DC/AC gesamt</p>
          <p class="mt-0.5 text-lg font-semibold tabular-nums text-ink">{{ nf(totalRatio, 2) }}</p>
        </div>
      </div>

      <div class="rounded-xl border border-line bg-raised/40 p-3">
        <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Auslegungstemperaturen</p>
        <p class="mt-0.5 text-[10.5px] leading-relaxed text-faint">
          Damit prüfen wir die Leerlaufspannung an kalten Tagen, die MPP-Spannung an
          kalten, sonnigen Tagen und an heißen Tagen. Die Standardwerte passen für Mitteleuropa.
        </p>
        <div class="mt-2 grid gap-3 sm:grid-cols-3">
          <label class="block">
            <span class="label">Kälteste Modultemperatur (°C)</span>
            <input v-model.number="designMin" type="number" min="-60" max="30" step="1" class="input" />
            <span class="help">Standard −20 °C. Nachts kann das Modul diese Temperatur annehmen – dann ohne Leistung.</span>
          </label>
          <label class="block">
            <span class="label">Zelltemperatur an kalten Sonnentagen (°C)</span>
            <input v-model.number="designColdSunny" type="number" min="-40" max="60" step="1" class="input" />
            <span class="help">Standard 0 °C. Die Sonne erwärmt die Zellen 15–30 K über die Luft; gilt für die obere MPP-Spannung.</span>
          </label>
          <label class="block">
            <span class="label">Heißeste Zellentemperatur (°C)</span>
            <input v-model.number="designMaxCell" type="number" min="0" max="120" step="1" class="input" />
            <span class="help">Standard 70 °C. An sonnigen Sommertagen wird das Modul deutlich wärmer als die Luft.</span>
          </label>
        </div>
      </div>

      <div
        v-if="victronEnabled"
        class="flex flex-wrap items-center gap-2 rounded-xl border border-sky-200 bg-sky-50/70 px-3 py-2 text-[11px] leading-relaxed text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-200"
      >
        <AppIcon name="activity" :size="14" class="shrink-0" />
        <span v-if="victronLoading">Victron-Geräte werden geladen …</span>
        <span v-else-if="victronError">{{ victronError }}</span>
        <span v-else-if="!victronOptions.length">
          Victron ist aktiv, aber es wurden noch keine Geräte gefunden. Prüfe die Datenquelle
          und schalte im Cerbo GX unter Einstellungen → Dienste → „MQTT on LAN“ ein.
        </span>
        <span v-else>{{ victronOptions.length }} Victron-Geräte/Tracker verfügbar.</span>
        <button type="button" class="btn-ghost btn-xs ml-auto" :disabled="victronLoading" @click="loadVictronDevices">
          <AppIcon name="refresh" :size="12" :class="victronLoading ? 'animate-spin' : ''" />
          Neu laden
        </button>
      </div>

      <div v-if="errors.length" class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50/80 p-3 text-[12px] text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
        <AppIcon name="alert" :size="16" class="mt-0.5 shrink-0" />
        <div>
          <p class="font-semibold">Bitte prüfen:</p>
          <ul class="mt-1 list-inside list-disc space-y-0.5">
            <li v-for="error in errors" :key="error">{{ error }}</li>
          </ul>
        </div>
      </div>

      <div v-if="inverters.length > 1 || totalMppts > 1" class="flex flex-wrap items-center justify-end gap-2 text-[11px] text-faint">
        <span class="mr-auto">Abschnitte per Klick auf die Kopfzeile auf- und zuklappen.</span>
        <button type="button" class="btn-ghost btn-xs" :disabled="!anyOpen" @click="setAllOpen(false)">
          <AppIcon name="chevron-up" :size="12" />
          Alle einklappen
        </button>
        <button type="button" class="btn-ghost btn-xs" @click="setAllOpen(true)">
          <AppIcon name="chevron-down" :size="12" />
          Alle aufklappen
        </button>
      </div>

      <div class="space-y-3">
        <section
          v-for="(inv, invIndex) in inverters"
          :key="inv.id"
          class="overflow-hidden rounded-xl border border-line bg-card"
        >
          <div class="flex items-start gap-3 p-3.5" :class="openInverters[inv.id] ? 'border-b border-line/70 bg-raised/40' : ''">
            <button
              type="button"
              class="flex min-w-0 flex-1 items-start gap-3 text-left"
              :aria-expanded="Boolean(openInverters[inv.id])"
              @click="toggleInverter(inv.id)"
            >
              <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-700 dark:bg-accent-900/30 dark:text-accent-300">
                <AppIcon name="inverter" :size="18" />
              </span>
              <span class="min-w-0 flex-1">
                <span class="flex flex-wrap items-center gap-2">
                  <span class="truncate text-[13px] font-semibold text-ink">{{ inv.name || `Wechselrichter ${invIndex + 1}` }}</span>
                  <span class="badge-neutral">{{ inv.mppts.length }} MPPT</span>
                  <span class="chip">{{ nf(inv.ac_power_kw, 1) }} kW AC</span>
                </span>
                <span class="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[10.5px] text-faint">
                  <span>{{ nf(inverterKwp(inv), 2) }} kWp DC</span>
                  <span>DC/AC {{ ratioLabel(inv) }}</span>
                  <span>Clip {{ nf(inv.clip_max_pct, 0) }} %</span>
                  <span>AC-Verlust {{ nf(inv.ac_loss_pct, 1) }} %</span>
                  <span>Faktor {{ nf(inv.manual_factor, 2) }}</span>
                </span>
              </span>
              <AppIcon
                :name="openInverters[inv.id] ? 'chevron-up' : 'chevron-down'"
                :size="16"
                class="mt-1.5 shrink-0 text-faint"
              />
            </button>
            <button
              type="button"
              class="icon-btn mt-0.5 h-8 w-8 shrink-0 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30"
              :disabled="inverters.length <= 1"
              :title="inverters.length <= 1 ? 'Mindestens ein Wechselrichter erforderlich' : 'Wechselrichter löschen'"
              :aria-label="`${inv.name} löschen`"
              @click="pendingDelete = `inv:${inv.id}`"
            >
              <AppIcon name="trash" :size="15" />
            </button>
          </div>

          <div v-if="pendingDelete === `inv:${inv.id}`" class="flex flex-wrap items-center justify-between gap-2 border-b border-red-200 bg-red-50 px-4 py-2.5 text-[11.5px] text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
            <span>„{{ inv.name }}“ mit {{ inv.mppts.length }} MPPT wirklich löschen?</span>
            <span class="flex gap-2">
              <button type="button" class="btn-danger btn-xs" @click="removeInverter(invIndex)">Ja, löschen</button>
              <button type="button" class="btn-secondary btn-xs" @click="pendingDelete = ''">Abbrechen</button>
            </span>
          </div>

          <div v-show="openInverters[inv.id]" class="space-y-4 p-4">
            <div class="rounded-xl border border-sky-200 bg-sky-50/50 p-3 dark:border-sky-900/60 dark:bg-sky-950/20">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p class="text-[11px] font-semibold uppercase tracking-wide text-sky-800 dark:text-sky-200">Vorlage wählen</p>
                  <p class="text-[10px] leading-relaxed text-sky-800/80 dark:text-sky-200/75">
                    Zwei Gruppen: „Mit Akku-Anschluss (Hybrid)“ und „Ohne Akku-Anschluss (String)“. Durchsuchbar nach
                    Hersteller, Modell und Akku-Badge. Die Werte werden übernommen und bleiben änderbar.
                  </p>
                </div>
                <span class="chip border-sky-300 text-sky-800 dark:border-sky-800 dark:text-sky-200">Werte vor der Montage mit Typenschild/Datenblatt vergleichen</span>
              </div>
              <div class="mt-2 grid gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_auto]">
                <input
                  v-model="templateSearch[inv.id]"
                  type="search"
                  class="input input-sm"
                  :aria-label="`Vorlagen suchen für ${inv.name}`"
                  placeholder="Suchen: Hersteller oder Modell"
                />
                <select
                  class="select input-sm"
                  :aria-label="`Wechselrichter-Vorlage für ${inv.name}`"
                  :value="templateValue(inv)"
                  @change="setTemplateChoice(inv, $event)"
                >
                  <option value="">– Vorlage wählen –</option>
                  <optgroup
                    v-for="group in filteredTemplateGroups(inv)"
                    :key="group.value"
                    :label="group.label"
                  >
                    <option v-for="template in group.templates" :key="template.id" :value="template.id">
                      {{ inverterTemplateOptionLabel(template) }}
                    </option>
                  </optgroup>
                </select>
                <button
                  type="button"
                  class="btn-secondary btn-sm"
                  :disabled="!templateValue(inv)"
                  @click="startTemplateApply(inv, templateValue(inv))"
                >
                  <AppIcon name="download" :size="13" />
                  Übernehmen
                </button>
              </div>
              <div v-if="selectedTemplate(inv)" class="mt-1.5 flex flex-wrap gap-1">
                <span class="chip border-sky-300 text-sky-800 dark:border-sky-800 dark:text-sky-200">
                  {{ inverterBatteryBadge(selectedTemplate(inv)) }}
                </span>
                <span
                  v-if="inverterBatteryVoltageLabel(selectedTemplate(inv))"
                  class="chip border-sky-300 text-sky-800 dark:border-sky-800 dark:text-sky-200"
                >
                  {{ inverterBatteryVoltageLabel(selectedTemplate(inv)) }}
                </span>
              </div>
              <p v-if="selectedTemplate(inv)?.battery === 'battery_inverter'" class="mt-1.5 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100">
                Kein PV-Eingang – Module über SmartSolar-MPPT-Laderegler oder einen AC-gekoppelten
                Wechselrichter anschließen. Vorhandene MPPTs an diesem Gerät bitte prüfen/entfernen.
              </p>
              <div v-if="selectedTemplate(inv)" class="mt-1.5 space-y-1.5">
                <p class="text-[10px] leading-relaxed text-sky-900/80 dark:text-sky-200/80">
                  <a
                    v-if="selectedSource(inv)?.url"
                    :href="selectedSource(inv).url"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="underline decoration-dotted underline-offset-2"
                  >{{ selectedSource(inv).text }}</a>
                  <span v-else>{{ selectedSource(inv)?.text || 'Generische Vorlage ohne Datenblattquelle.' }}</span>
                </p>
                <p
                  v-if="selectedSecondaryHint(inv)"
                  class="rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100"
                >{{ selectedSecondaryHint(inv) }}</p>
                <p class="text-[9.5px] leading-relaxed text-sky-900/70 dark:text-sky-200/60">
                  {{ INVERTER_LIABILITY_HINT }}
                </p>
              </div>
              <div
                v-if="pendingTemplate && pendingTemplate.inverterId === inv.id"
                class="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-[11px] leading-relaxed text-amber-900 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100"
              >
                <p>{{ pendingTemplate.message }}</p>
                <div class="mt-2 flex flex-wrap gap-2">
                  <button type="button" class="btn-primary btn-xs" @click="confirmTemplateApply">Trotzdem übernehmen</button>
                  <button type="button" class="btn-secondary btn-xs" @click="pendingTemplate = null">Abbrechen</button>
                </div>
              </div>
            </div>

            <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <label class="block sm:col-span-2">
                <span class="label">Name</span>
                <input v-model="inv.name" type="text" class="input" placeholder="z. B. Wechselrichter Dach" />
              </label>
              <label class="block">
                <span class="label">AC-Nennleistung (kW)</span>
                <input v-model.number="inv.ac_power_kw" type="number" min="0" step="0.1" class="input" />
              </label>
              <label class="block">
                <span class="label">Anschlüsse pro MPPT</span>
                <input
                  v-model.number="inv.inputs_per_mppt"
                  type="number"
                  min="1"
                  max="8"
                  step="1"
                  class="input"
                  @change="inv.inputs_per_mppt = Math.max(1, Math.min(8, Math.round(Number(inv.inputs_per_mppt) || 2)))"
                />
                <span class="help">Standard für alle MPPTs; je MPPT überschreibbar.</span>
              </label>
              <label class="block">
                <span class="label">Clipping max. (% DC)</span>
                <input v-model.number="inv.clip_max_pct" type="number" min="0" max="300" step="1" class="input" />
              </label>
              <label class="block">
                <span class="label">Standby-Schwelle (% DC)</span>
                <input v-model.number="inv.standby_min_pct" type="number" min="0" max="100" step="0.1" class="input" />
              </label>
              <label class="block">
                <span class="label">AC-Verlust (%)</span>
                <input v-model.number="inv.ac_loss_pct" type="number" min="0" max="30" step="0.1" class="input" />
              </label>
              <label class="block">
                <span class="label">Manueller Faktor</span>
                <input v-model.number="inv.manual_factor" type="number" min="0" max="2" step="0.01" class="input" />
              </label>
              <div class="flex items-end pb-1">
                <span class="chip w-full justify-center">{{ nf(inverterKwp(inv), 2) }} kWp · DC/AC {{ ratioLabel(inv) }}</span>
              </div>
              <label class="block sm:col-span-2">
                <span class="label">HA-Entität Energie heute</span>
                <input v-model="inv.ha_energy_today_entity" type="text" class="input font-mono text-[12px]" placeholder="sensor.…" />
              </label>
              <label class="block sm:col-span-2">
                <span class="label">HA-Entität Leistung</span>
                <input v-model="inv.ha_power_entity" type="text" class="input font-mono text-[12px]" placeholder="sensor.…" />
              </label>
              <div class="sm:col-span-2 lg:col-span-4 rounded-xl border border-line bg-raised/30 p-3">
                <div class="flex flex-wrap items-end gap-2">
                  <label class="block min-w-[14rem] flex-1">
                    <span class="label">Direkt im Heimnetz auslesen (ohne Home Assistant)</span>
                    <select class="select" :value="inv.local_source?.kind || ''" @change="setLocalKind(inv, $event.target.value)">
                      <option value="">Aus</option>
                      <option v-for="kind in LOCAL_SOURCE_KINDS" :key="kind.value" :value="kind.value">{{ kind.label }}</option>
                    </select>
                  </label>
                  <template v-if="inv.local_source">
                    <label class="block w-40">
                      <span class="label">IP-Adresse</span>
                      <input v-model.trim="inv.local_source.host" type="text" class="input font-mono text-[12px]" placeholder="IP-Adresse, z. B. 192.168.x.x" />
                    </label>
                    <template v-if="['sma_modbus', 'huawei_modbus'].includes(inv.local_source.kind)">
                      <label class="block w-24">
                        <span class="label">Port</span>
                        <input v-model.number="inv.local_source.port" type="number" min="1" max="65535" class="input font-mono text-[12px]" placeholder="502" />
                      </label>
                      <label class="block w-24">
                        <span class="label">Unit-ID</span>
                        <input v-model.number="inv.local_source.modbus_slave" type="number" min="0" max="247" class="input font-mono text-[12px]" />
                      </label>
                    </template>
                    <label v-if="inv.local_source.kind === 'deye_solarman'" class="block w-40">
                      <span class="label">Seriennr. Stick</span>
                      <input v-model.number="inv.local_source.logger_serial" type="number" min="1" class="input font-mono text-[12px]" placeholder="27xxxxxxxx" />
                    </label>
                    <button
                      v-if="inv.local_source.kind === 'deye_solarman'"
                      type="button"
                      class="btn-secondary btn-sm"
                      :disabled="localSearch[inv.id]?.busy"
                      @click="searchSolarman(inv)"
                    >
                      {{ localSearch[inv.id]?.busy ? 'Suche …' : 'Im Netz suchen' }}
                    </button>
                    <button type="button" class="btn-secondary btn-sm" :disabled="localTest[inv.id]?.busy || !inv.local_source.host" @click="testLocalSource(inv)">
                      {{ localTest[inv.id]?.busy ? 'Lese …' : 'Verbindung testen' }}
                    </button>
                  </template>
                </div>
                <p v-if="inv.local_source" class="help mt-1">
                  Nur lesend, einmal pro Minute. Liefert Ist-Leistung und Tagesertrag für den Prognose-Vergleich.
                  <template v-if="inv.local_source.kind === 'deye_solarman'">Seriennummer steht auf dem WLAN-Stick (meist 10 Ziffern, beginnt oft mit 27, 23 oder 40). Die Zuordnung der PV-Eingänge stellst Du je MPPT ein.</template>
                  <template v-else-if="inv.local_source.kind === 'sma_modbus'">SMA: Modbus muss am Gerät eingeschaltet sein (Webinterface bzw. Sunny Portal → Geräteparameter → „Modbus TCP-Server“). Port 502, Unit-ID 3. Liefert DC-Eingang A und B, Tagesertrag und – mit Energy Meter – Bezug/Einspeisung.</template>
                  <template v-else-if="inv.local_source.kind === 'huawei_modbus'">Huawei: über den SDongle Port 502 mit Unit-ID 1, direkt am WLAN des Wechselrichters Port 6607 mit Unit-ID 0. „Modbus TCP“ muss in der FusionSolar-App (Inbetriebnahme → Kommunikation) freigegeben sein. Liefert die PV-Strings einzeln, Tagesertrag, Akku und Zähler.</template>
                  <template v-else>Bei Fronius genügt die IP-Adresse des Wechselrichters (Solar API ist ab Werk eingeschaltet; bei Gen24 ggf. unter „Kommunikation“ aktivieren).</template>
                </p>
                <div v-if="localSearch[inv.id]?.sticks?.length" class="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span class="text-muted">Gefunden – zum Übernehmen anklicken:</span>
                  <button
                    v-for="stick in localSearch[inv.id].sticks"
                    :key="stick.serial"
                    type="button"
                    class="chip font-mono"
                    :class="inv.local_source.logger_serial === stick.serial ? '!border-emerald-500 !text-emerald-700 dark:!text-emerald-300' : ''"
                    @click="useStick(inv, stick)"
                  >
                    {{ stick.ip }} · {{ stick.serial }}
                  </button>
                </div>
                <p v-else-if="localSearch[inv.id]?.done" class="mt-1 text-[11px] text-amber-700 dark:text-amber-300">
                  Kein Solarman-Stick gefunden. Ist der Stick im selben WLAN? Sonst IP (Router-Liste) und Seriennummer (Aufkleber am Stick) von Hand eintragen.
                </p>
                <p v-if="localSearch[inv.id]?.error" class="mt-1 text-[11px] font-semibold text-red-600 dark:text-red-400">{{ localSearch[inv.id].error }}</p>
                <p v-if="localTest[inv.id]?.error" class="mt-1 text-[11px] font-semibold text-red-600 dark:text-red-400">{{ localTest[inv.id].error }}</p>
                <p v-else-if="localTest[inv.id]?.values" class="mt-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                  Verbunden: PV {{ nf((localTest[inv.id].values.pv_power_w || 0) / 1000, 2) }} kW<template v-if="localTest[inv.id].values.today_kwh !== null"> · heute {{ nf(localTest[inv.id].values.today_kwh, 1) }} kWh</template><template v-if="localTest[inv.id].values.battery_soc_pct !== null"> · Akku {{ nf(localTest[inv.id].values.battery_soc_pct, 0) }} %</template><template v-if="localTest[inv.id].values.pv_inputs_w?.length"> · Eingänge {{ localTest[inv.id].values.pv_inputs_w.map((w) => nf(w / 1000, 2)).join(' / ') }} kW</template>
                </p>
              </div>
              <label class="block sm:col-span-2 lg:col-span-4">
                <span class="label">Victron-Gerät (Tagesertrag &amp; Leistung)</span>
                <select
                  class="select"
                  :value="refValue(inv.victron_ref)"
                  :disabled="!victronEnabled || victronLoading"
                  @change="setInverterVictron(inv, $event)"
                >
                  <option value="">Kein Victron-Gerät</option>
                  <option v-for="option in victronOptions" :key="`inv-${option.value}`" :value="option.value">
                    {{ option.label }}
                  </option>
                </select>
                <span class="help">
                  {{ victronEnabled
                    ? refLabel(inv.victron_ref)
                    : 'Aktiviere Victron zuerst unter Konfiguration → Datenquellen.' }}
                </span>
              </label>
            </div>

            <div class="rounded-xl border border-line bg-raised/30 p-3">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Grenzwerte laut Datenblatt</p>
                  <p class="text-[10px] leading-relaxed text-faint">
                    Leer lassen = dieser Punkt wird nicht geprüft. Die Werte stehen im Datenblatt des Wechselrichters.
                  </p>
                </div>
                <span class="chip">pro MPPT</span>
              </div>
              <div class="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <label class="block">
                  <span class="label">Max. DC-Eingangsspannung (V)</span>
                  <input v-model.number="inv.max_dc_voltage_v" type="number" min="0" max="2000" step="1" class="input" placeholder="z. B. 1100" />
                  <span class="help">„Max. DC-Eingangsspannung“ im Datenblatt.</span>
                </label>
                <label class="block">
                  <span class="label">MPP-Spannung min. (V)</span>
                  <input v-model.number="inv.mppt_min_v" type="number" min="0" max="2000" step="1" class="input" placeholder="z. B. 200" />
                  <span class="help">Unterer Wert aus „MPP-Spannungsbereich“.</span>
                </label>
                <label class="block">
                  <span class="label">MPP-Spannung max. (V)</span>
                  <input v-model.number="inv.mppt_max_v" type="number" min="0" max="2000" step="1" class="input" placeholder="z. B. 850" />
                  <span class="help">Oberer Wert aus „MPP-Spannungsbereich“.</span>
                </label>
                <label class="block">
                  <span class="label">Startspannung (V)</span>
                  <input v-model.number="inv.start_voltage_v" type="number" min="0" max="2000" step="1" class="input" placeholder="z. B. 150" />
                  <span class="help">Ab dieser Spannung startet der Wechselrichter.</span>
                </label>
                <label class="block">
                  <span class="label">Max. Eingangsstrom pro MPPT (A)</span>
                  <input v-model.number="inv.max_input_current_a" type="number" min="0" max="500" step="0.1" class="input" placeholder="z. B. 25" />
                  <span class="help">„Max. Eingangsstrom pro MPPT“ – mehr Strom wird abgeschnitten.</span>
                </label>
                <label class="block">
                  <span class="label">Max. Kurzschlussstrom pro MPPT (A)</span>
                  <input v-model.number="inv.max_short_circuit_current_a" type="number" min="0" max="500" step="0.1" class="input" placeholder="z. B. 30" />
                  <span class="help">„Max. Kurzschlussstrom pro MPPT“ – darf nicht überschritten werden.</span>
                </label>
              </div>
            </div>

            <div class="flex items-center justify-between gap-3 border-t border-line/70 pt-3">
              <div>
                <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">MPPT-Flächen</p>
                <p class="text-[10px] text-faint">Jede Fläche wird diesem Wechselrichter zugeordnet.</p>
              </div>
              <button type="button" class="btn-secondary btn-xs" @click="addMppt(inv)">
                <AppIcon name="plus" :size="13" />
                MPPT
              </button>
            </div>

            <div v-if="!inv.mppts.length" class="rounded-lg border border-dashed border-line px-3 py-5 text-center text-[11.5px] text-faint">
              Noch kein MPPT. Füge oben eine Fläche hinzu.
            </div>

            <article
              v-for="(mppt, mpptIndex) in inv.mppts"
              :key="mppt.id"
              class="overflow-hidden rounded-lg border border-line bg-raised/20"
            >
              <div class="flex items-center gap-2.5 p-3">
                <button
                  type="button"
                  class="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                  :aria-expanded="Boolean(openMppts[mppt.id])"
                  @click="toggleMppt(mppt.id)"
                >
                  <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-card text-accent-600 shadow-sm">
                    <AppIcon name="modules" :size="14" />
                  </span>
                  <span class="min-w-0 flex-1">
                    <span class="block truncate text-[12.5px] font-semibold text-ink">{{ mpptName(mppt) }}</span>
                    <span class="block text-[10px] text-faint">
                      {{ nf(mppt.power_kwp, 2) }} kWp · {{ mppt.tilt }}° / {{ mppt.azimuth }}° ({{ azCompass(mppt.azimuth) }})
                      · {{ moduleTech(mppt.module_tech).label }}
                    </span>
                  </span>
                  <span v-if="!openMppts[mppt.id]" class="hidden shrink-0 text-[10px] text-faint sm:inline">bearbeiten</span>
                  <AppIcon :name="openMppts[mppt.id] ? 'chevron-up' : 'chevron-down'" :size="14" class="shrink-0 text-faint" />
                </button>

                <select
                  v-if="inverters.length > 1"
                  class="select input-sm hidden w-32 sm:block"
                  aria-label="MPPT zu einem anderen Wechselrichter verschieben"
                  @change="moveMppt(inv, mpptIndex, $event)"
                >
                  <option value="">Verschieben…</option>
                  <option v-for="target in inverters.filter((i) => i.id !== inv.id)" :key="target.id" :value="target.id">
                    {{ target.name || 'Wechselrichter' }}
                  </option>
                </select>
                <button
                  type="button"
                  class="icon-btn h-7 w-7 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30"
                  :aria-label="`${mpptName(mppt)} löschen`"
                  @click="pendingDelete = `mppt:${mppt.id}`"
                >
                  <AppIcon name="trash" :size="14" />
                </button>
              </div>

              <div v-if="pendingDelete === `mppt:${mppt.id}`" class="flex flex-wrap items-center justify-between gap-2 border-y border-red-200 bg-red-50 px-3 py-2 text-[11px] text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
                <span>„{{ mpptName(mppt) }}“ wirklich löschen?</span>
                <span class="flex gap-1.5">
                  <button type="button" class="btn-danger btn-xs" @click="removeMppt(inv, mpptIndex)">Ja, löschen</button>
                  <button type="button" class="btn-secondary btn-xs" @click="pendingDelete = ''">Abbrechen</button>
                </span>
              </div>

              <div v-if="openMppts[mppt.id]" class="space-y-4 border-t border-line/70 bg-card p-3.5">
                <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <label class="block sm:col-span-2">
                    <span class="label">Name der Fläche</span>
                    <input v-model="mppt.name" type="text" class="input" placeholder="z. B. Ost-Dach" />
                  </label>
                  <label class="block">
                    <span class="label">kWp</span>
                    <input v-model.number="mppt.power_kwp" type="number" min="0" step="0.01" class="input" />
                  </label>
                  <label class="block">
                    <span class="label">Modultechnik</span>
                    <select v-model="mppt.module_tech" class="select" @change="onTechChange(mppt)">
                      <option v-for="tech in MODULE_TECHS" :key="tech.value" :value="tech.value">{{ tech.label }}</option>
                    </select>
                  </label>
                </div>

                <div class="rounded-xl border border-line bg-raised/30 p-3">
                  <div class="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p class="text-[11px] font-semibold uppercase tracking-wide text-muted">Anschlüsse &amp; Stringprüfung</p>
                      <p class="text-[10px] leading-relaxed text-faint">
                        Ein Anschluss = ein Steckerpaar = ein String. Module in Serie 0 = Anschluss frei.
                      </p>
                    </div>
                    <label class="block w-36">
                      <span class="label mb-0.5 text-[9.5px]">Anschlüsse an diesem MPPT</span>
                      <input
                        v-model.number="mppt.input_count"
                        type="number"
                        min="1"
                        max="8"
                        step="1"
                        class="input input-sm"
                        :placeholder="String(inv.inputs_per_mppt || 2)"
                        @change="setInputCount(mppt, inv)"
                      />
                    </label>
                  </div>

                  <div class="mt-2 space-y-2">
                    <article
                      v-for="(input, inputIndex) in mppt.inputs"
                      :key="input.id"
                      class="rounded-lg border border-line bg-card p-2.5"
                    >
                      <div class="flex flex-wrap items-center justify-between gap-2">
                        <div class="flex flex-wrap items-center gap-2">
                          <span class="text-[11.5px] font-semibold text-ink">Anschluss {{ inputIndex + 1 }}</span>
                          <span v-if="Number(input.modules) > 0" class="badge-neutral">{{ input.modules }} Module</span>
                          <span v-else class="badge-neutral">frei</span>
                          <span v-if="input.surface_id" class="chip">{{ inputSurfaceName(input) }}</span>
                        </div>
                        <button
                          v-if="mppt.inputs.length > 1"
                          type="button"
                          class="btn-ghost btn-xs text-red-600 dark:text-red-400"
                          @click="removeInput(mppt, inputIndex)"
                        >
                          <AppIcon name="trash" :size="12" />
                          entfernen
                        </button>
                      </div>

                      <div class="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                        <label class="block sm:col-span-2">
                          <span class="label mb-0.5 text-[9.5px]">Modultyp</span>
                          <select class="select input-sm" :value="moduleTemplateValue(input)" @change="setModuleTemplate(input, $event)">
                            <option v-for="template in MODULE_TEMPLATES" :key="template.id" :value="template.id">
                              {{ template.name }}
                            </option>
                            <option value="custom">Eigene Werte</option>
                          </select>
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Module in Serie</span>
                          <input
                            v-model.number="input.modules"
                            type="number"
                            min="0"
                            max="200"
                            step="1"
                            class="input input-sm"
                            @change="normalizeInputModules(input)"
                          />
                          <span class="help">0 = Anschluss frei</span>
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Fläche (optional)</span>
                          <select v-model="input.surface_id" class="select input-sm">
                            <option :value="null">– keine Fläche –</option>
                            <option v-for="surface in (site.planner?.surfaces || [])" :key="surface.id" :value="surface.id">
                              {{ surface.name }}
                            </option>
                          </select>
                        </label>
                      </div>

                      <div class="mt-1.5 flex flex-wrap items-center gap-2">
                        <button
                          v-if="inputIndex > 0"
                          type="button"
                          class="btn-ghost btn-xs"
                          @click="copyFirstInput(mppt, input, inputIndex)"
                        >
                          <AppIcon name="copy" :size="12" />
                          wie Anschluss 1
                        </button>
                        <button
                          v-if="moduleTemplateValue(input) === 'custom'"
                          type="button"
                          class="btn-ghost btn-xs"
                          @click="input.showModuleValues = !input.showModuleValues"
                        >
                          <AppIcon name="pencil" :size="12" />
                          Datenblattwerte
                        </button>
                      </div>

                      <div v-if="input.showModuleValues || moduleTemplateValue(input) === 'custom'" class="mt-2 grid gap-2 rounded-lg border border-line/70 bg-raised/30 p-2 sm:grid-cols-3 lg:grid-cols-5">
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Leistung (Wp)</span>
                          <input v-model.number="input.module_type.wp" type="number" min="1" max="2000" step="5" class="input input-sm" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Voc (V)</span>
                          <input v-model.number="input.module_type.voc_v" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 37,45" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Vmp (V)</span>
                          <input v-model.number="input.module_type.vmp_v" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 31,46" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Isc (A)</span>
                          <input v-model.number="input.module_type.isc_a" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 13,85" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Imp (A)</span>
                          <input v-model.number="input.module_type.imp_a" type="number" min="0" step="0.01" class="input input-sm" placeholder="z. B. 13,04" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Max. Systemspannung (V)</span>
                          <input v-model.number="input.module_type.max_system_voltage_v" type="number" min="1" max="2000" step="10" class="input input-sm" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Temp.-Koeff. Voc (%/K)</span>
                          <input v-model.number="input.module_type.tc_voc_pct_per_k" type="number" min="-2" max="1" step="0.01" class="input input-sm" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Temp.-Koeff. Isc (%/K)</span>
                          <input v-model.number="input.module_type.tc_isc_pct_per_k" type="number" min="-2" max="2" step="0.01" class="input input-sm" @input="markCustomModule(input)" />
                        </label>
                        <label class="block">
                          <span class="label mb-0.5 text-[9.5px]">Temp.-Koeff. Pmax (%/K)</span>
                          <input v-model.number="input.module_type.tc_pmax_pct_per_k" type="number" min="-2" max="1" step="0.01" class="input input-sm" @input="markCustomModule(input)" />
                        </label>
                      </div>

                      <div class="mt-2">
                        <StringCheckList :result="inputResult(input, mppt, inv)" compact :show-explain="false" />
                      </div>
                    </article>
                  </div>

                  <div class="mt-3 rounded-lg border border-line/70 bg-card/60 p-2.5">
                    <p class="text-[10px] font-semibold uppercase tracking-wide text-muted">Stromgrenzen je MPPT (optional)</p>
                    <p class="text-[9.5px] leading-relaxed text-faint">
                      Leer lassen = Wert vom Wechselrichter. Ein eigener Wert überschreibt ihn nur an diesem MPPT.
                    </p>
                    <div class="mt-1.5 grid gap-2 sm:grid-cols-2">
                      <label class="block">
                        <span class="label mb-0.5 text-[9.5px]">Max. Eingangsstrom (A)</span>
                        <input
                          v-model.number="mppt.max_input_current_a"
                          type="number"
                          min="0"
                          max="500"
                          step="0.1"
                          class="input input-sm"
                          :placeholder="inv.max_input_current_a ? `WR: ${inv.max_input_current_a}` : 'z. B. 26'"
                        />
                      </label>
                      <label class="block">
                        <span class="label mb-0.5 text-[9.5px]">Max. Kurzschlussstrom (A)</span>
                        <input
                          v-model.number="mppt.max_short_circuit_current_a"
                          type="number"
                          min="0"
                          max="500"
                          step="0.1"
                          class="input input-sm"
                          :placeholder="inv.max_short_circuit_current_a ? `WR: ${inv.max_short_circuit_current_a}` : 'z. B. 30'"
                        />
                      </label>
                    </div>
                  </div>

                  <p v-if="inputHint(mppt, inv)" class="mt-2 rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[10.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
                    {{ inputHint(mppt, inv) }}
                  </p>

                  <div class="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-card/70 px-2.5 py-2">
                    <span class="text-[11.5px] font-semibold text-ink">{{ checkFor(mppt, inv)?.summary }}</span>
                    <button
                      v-if="kwpDiffers(mppt)"
                      type="button"
                      class="btn-secondary btn-xs ml-auto"
                      @click="applyLayoutKwp(mppt)"
                    >
                      <AppIcon name="refresh" :size="12" />
                      kWp aus Modulen übernehmen
                    </button>
                  </div>

                  <div class="mt-2">
                    <StringCheckList :result="checkFor(mppt, inv)" />
                  </div>
                </div>

                <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <div>
                    <label class="label" :for="`tilt-${mppt.id}`">Neigung (°)</label>
                    <input :id="`tilt-${mppt.id}`" v-model.number="mppt.tilt" type="number" min="0" max="90" class="input" />
                    <div class="mt-1.5 flex flex-wrap gap-1">
                      <button
                        v-for="tilt in [0, 15, 30, 45, 60, 90]"
                        :key="tilt"
                        type="button"
                        class="btn-xs border"
                        :class="Number(mppt.tilt) === tilt ? 'border-accent-500 bg-accent-50 font-semibold text-accent-700 dark:bg-accent-900/25 dark:text-accent-300' : 'border-line bg-card text-muted hover:bg-raised'"
                        @click="mppt.tilt = tilt"
                      >
                        {{ tilt }}°
                      </button>
                    </div>
                  </div>
                  <div>
                    <label class="label" :for="`azimuth-${mppt.id}`">Azimut (°)</label>
                    <input :id="`azimuth-${mppt.id}`" v-model.number="mppt.azimuth" type="number" min="0" max="360" class="input" />
                    <div class="mt-1.5 flex flex-wrap gap-1">
                      <button
                        v-for="dir in COMPASS"
                        :key="dir.label"
                        type="button"
                        class="btn-xs border"
                        :class="Number(mppt.azimuth) === dir.value ? 'border-accent-500 bg-accent-50 font-semibold text-accent-700 dark:bg-accent-900/25 dark:text-accent-300' : 'border-line bg-card text-muted hover:bg-raised'"
                        @click="mppt.azimuth = dir.value"
                      >
                        {{ dir.label }}
                      </button>
                    </div>
                  </div>
                  <label class="block">
                    <span class="label">Temp.-Koeffizient (%/°C)</span>
                    <input v-model.number="mppt.temp_coeff_pct" type="number" min="-1" max="0" step="0.01" class="input" />
                  </label>
                  <label class="block">
                    <span class="label">Installationsjahr</span>
                    <input v-model="mppt.install_year" type="number" min="1980" max="2100" class="input" placeholder="optional" />
                  </label>
                </div>

                <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <label class="block">
                    <span class="label">Montage</span>
                    <select v-model="mppt.mounting" class="select">
                      <option v-for="option in MOUNTING_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option>
                    </select>
                  </label>
                  <label class="block">
                    <span class="label">Montagehöhe (m)</span>
                    <input v-model.number="mppt.mount_height_m" type="number" min="0" step="0.1" class="input" />
                  </label>
                  <label class="block">
                    <span class="label">Tracking</span>
                    <select v-model="mppt.tracking" class="select">
                      <option v-for="option in TRACKING_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option>
                    </select>
                  </label>
                  <label class="block">
                    <span class="label">DC-Verlust (%)</span>
                    <input v-model.number="mppt.dc_loss_pct" type="number" min="0" max="20" step="0.1" class="input" />
                  </label>
                  <label class="block">
                    <span class="label">Reihenverschattung (gcr)</span>
                    <input v-model.number="mppt.gcr" type="number" min="0" max="1" step="0.01" class="input" />
                    <span class="help">0 = keine Reihenverschattung</span>
                  </label>
                  <label class="block sm:col-span-2 lg:col-span-3">
                    <span class="label">HA-Entität Leistung (MPPT)</span>
                    <input v-model="mppt.ha_power_entity" type="text" class="input font-mono text-[12px]" placeholder="sensor.…" />
                  </label>
                  <div v-if="LOCAL_SOURCE_PV_INPUTS[inv.local_source?.kind]" class="block sm:col-span-2 lg:col-span-4">
                    <span class="label">PV-Eingänge des Wechselrichters für diesen MPPT</span>
                    <div class="flex flex-wrap gap-3 text-[12px]">
                      <label v-for="n in LOCAL_SOURCE_PV_INPUTS[inv.local_source.kind]" :key="`pvin-${mppt.id}-${n}`" class="inline-flex items-center gap-1">
                        <input type="checkbox" :checked="(mppt.local_pv_inputs || []).includes(n)" @change="toggleLocalInput(mppt, n, $event.target.checked)" />
                        PV{{ n }}
                      </label>
                    </div>
                  </div>
                  <label class="block sm:col-span-2 lg:col-span-4">
                    <span class="label">Victron-Gerät/Tracker</span>
                    <select
                      class="select"
                      :value="refValue(mppt.victron_ref)"
                      :disabled="!victronEnabled || victronLoading"
                      @change="setMpptVictron(mppt, $event)"
                    >
                      <option value="">Kein Victron-Gerät/Tracker</option>
                      <option v-for="option in victronOptions" :key="`mppt-${option.value}`" :value="option.value">
                        {{ option.label }}
                      </option>
                    </select>
                    <span class="help">
                      {{ victronEnabled
                        ? refLabel(mppt.victron_ref)
                        : 'Aktiviere Victron zuerst unter Konfiguration → Datenquellen.' }}
                    </span>
                  </label>
                </div>

                <div class="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-raised/50 px-3 py-2">
                  <div class="flex flex-wrap items-center gap-2 text-[10.5px] text-faint">
                    <span class="chip">{{ moduleTech(mppt.module_tech).label }}</span>
                    <span class="chip">{{ mppt.tilt }}° / {{ mppt.azimuth }}°</span>
                    <span v-if="mppt.ha_power_entity" class="chip">HA-Sensor</span>
                  </div>
                  <select
                    v-if="inverters.length > 1"
                    class="select input-sm w-auto sm:hidden"
                    aria-label="MPPT zu einem anderen Wechselrichter verschieben"
                    @change="moveMppt(inv, mpptIndex, $event)"
                  >
                    <option value="">Zu WR verschieben…</option>
                    <option v-for="target in inverters.filter((i) => i.id !== inv.id)" :key="target.id" :value="target.id">
                      {{ target.name || 'Wechselrichter' }}
                    </option>
                  </select>
                </div>
              </div>
              <div v-if="openMppts[mppt.id]" class="flex justify-end border-t border-line/70 bg-card px-3.5 py-2">
                <button type="button" class="btn-secondary btn-xs" @click="collapseFromBottom('mppt', mppt.id, $event)">
                  <AppIcon name="chevron-up" :size="12" />
                  Fertig – Fläche einklappen
                </button>
              </div>
            </article>
            <div class="flex justify-end pt-1">
              <button type="button" class="btn-ghost btn-xs" @click="collapseFromBottom('inv', inv.id, $event)">
                <AppIcon name="chevron-up" :size="12" />
                Wechselrichter einklappen
              </button>
            </div>
          </div>
        </section>
      </div>

      <button type="button" class="btn-secondary w-full" @click="addInverter">
        <AppIcon name="plus" :size="16" />
        Wechselrichter hinzufügen
      </button>

      <div class="flex items-start gap-2 rounded-lg bg-raised/50 p-3 text-[10.5px] leading-relaxed text-faint">
        <AppIcon name="info" :size="13" class="mt-0.5 shrink-0" />
        <span>
          MPPT verschieben: In der Kopfzeile einer Fläche den Ziel-Wechselrichter wählen. IDs bleiben beim Verschieben erhalten.
          Löschbestätigungen erfolgen direkt im Dialog.
        </span>
      </div>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost btn-sm text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30" :disabled="saving" @click="reset">
        <AppIcon name="reset" :size="14" />
        Auf Standard zurücksetzen
      </button>
      <div class="flex items-center gap-2">
        <span v-if="validationMessage" class="text-[11px] font-medium text-red-600 dark:text-red-400">{{ validationMessage }}</span>
        <button type="button" class="btn-secondary btn-sm" :disabled="saving" @click="emit('close')">Abbrechen</button>
        <button type="button" class="btn-primary btn-sm" :disabled="saving || errors.length > 0" @click="save">
          <AppIcon v-if="saving" name="refresh" :size="14" class="animate-spin" />
          {{ saving ? 'Speichern…' : 'Speichern' }}
        </button>
      </div>
    </template>
  </ModalShell>
</template>

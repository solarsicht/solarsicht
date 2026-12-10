<script setup>
import { computed, defineAsyncComponent, ref } from 'vue'
import AppIcon from '@/components/AppIcon.vue'

// Leaflet is only needed while the location dialog is open, so this component
// (and the Leaflet bundle) is loaded on demand.
const LocationDialog = defineAsyncComponent(() => import('./config/LocationDialog.vue'))
const PlannerDialog = defineAsyncComponent(() => import('./config/PlannerDialog.vue'))
const QuickCheckDialog = defineAsyncComponent(() => import('./config/QuickCheckDialog.vue'))
import SystemDialog from './config/SystemDialog.vue'
import DataSourceDialog from './config/DataSourceDialog.vue'
import ShadingDialog from './config/ShadingDialog.vue'
import HorizonDialog from './config/HorizonDialog.vue'
import SnowDialog from './config/SnowDialog.vue'
import ModuleDefaultsDialog from './config/ModuleDefaultsDialog.vue'
import LossesDialog from './config/LossesDialog.vue'
import ChargePlanDialog from './config/ChargePlanDialog.vue'
import { useSiteStore } from '@/stores/site'
import { toast } from '@/lib/toast'
import {
  DIFFUSE_MODELS,
  WEATHER_MODELS,
  moduleTech,
  nf,
  optionLabel,
} from '@/lib/utils'
import { flattenMppts, getModuleDefaults } from '@/lib/site'
import { checkSiteStrings } from '@/lib/stringCheck'
import { SYSTEM_CARD_HINT, sortSetupCards } from '@/lib/setupSteps'

const props = defineProps({
  site: { type: Object, required: true },
  forecast: { type: Object, default: null },
  selectedDate: { type: String, default: null },
})

const { state, saveSite, saveSnowSettings, siteUpdatedLabel } = useSiteStore()

const activeDialog = ref('')
const snowInitialMppt = ref('')

const mppts = computed(() => flattenMppts(props.site))
const totalKwp = computed(() => mppts.value.reduce((sum, m) => sum + Number(m.power_kwp || 0), 0))
const totalAc = computed(() => props.site.inverters.reduce((sum, inv) => sum + Number(inv.ac_power_kw || 0), 0))
const ratio = computed(() => (totalAc.value ? totalKwp.value / totalAc.value : 0))
const shadingCount = computed(() => mppts.value.filter((m) =>
  m.shading_profile?.mode !== 'off' || (m.obstacles?.length || 0) > 0,
).length)
const shadingObstacles = computed(() => mppts.value.reduce((sum, m) => sum + (m.obstacles?.length || 0), 0))
const snowManual = computed(() => mppts.value.filter((m) => m.snow?.manual?.active).length)
const snowModel = computed(() => mppts.value.filter((m) => m.snow?.model_enabled !== false).length)
const moduleDefaults = computed(() => getModuleDefaults(props.site))
const moduleDefaultTech = computed(() => moduleTech(moduleDefaults.value.module_tech))
const systemCheck = computed(() => checkSiteStrings(props.site))
const systemStatus = computed(() => systemCheck.value.overall)
const systemProblems = computed(() => {
  const entries = systemCheck.value.mppts || []
  return {
    error: entries.filter((entry) => entry.overall === 'error').length,
    warn: entries.filter((entry) => entry.overall === 'warn').length,
  }
})
const victron = computed(() => props.site.sources?.victron || {})
const station = computed(() => props.site.station || {})
const chargePlan = computed(() => props.site.charge_plan || {})
const chargePlanTariff = computed(() => props.site.energy?.tariff?.type === 'dynamic'
  ? 'Dynamischer Tarif'
  : 'Festpreis')
const chargePlanBattery = computed(() => {
  const usable = Number(props.site.battery?.usable_kwh || 0)
  if (usable > 0) return `${nf(usable, 1)} kWh nutzbar`
  const capacity = Number(props.site.battery?.capacity_kwh || 0)
  return capacity > 0 ? `${nf(capacity, 1)} kWh Akku` : 'Kein Akku hinterlegt'
})
const victronRefCount = computed(() => {
  let count = 0
  for (const inverter of props.site.inverters || []) {
    if (inverter.victron_ref) count += 1
    count += (inverter.mppts || []).filter((mppt) => mppt.victron_ref).length
  }
  return count
})
const plannerStats = computed(() => {
  const planner = props.site.planner || {}
  const surfaces = Array.isArray(planner.surfaces) ? planner.surfaces : []
  const moduleTypes = Array.isArray(planner.module_types) ? planner.module_types : []
  let count = 0
  let kwp = 0
  for (const surface of surfaces) {
    const moduleType = moduleTypes.find((item) => item.id === surface.module_type_id)
    if (!moduleType) continue
    const modules = Math.max(0, Number(surface.rows) || 0) * Math.max(0, Number(surface.cols) || 0)
    count += modules
    kwp += (modules * Number(moduleType.wp || 0)) / 1000
  }
  return {
    surfaces: surfaces.length,
    count,
    kwp,
    neighbors: Array.isArray(planner.neighbors) ? planner.neighbors.length : 0,
    own: Boolean(planner.own_building?.polygon),
  }
})

const cards = computed(() => sortSetupCards([
  {
    key: 'location',
    title: 'Standort',
    icon: 'map-pin',
    accent: 'text-emerald-700 bg-emerald-50 dark:bg-emerald-900/25 dark:text-emerald-300',
    lines: [
      `${Number(props.site.latitude).toFixed(4)}° N · ${Number(props.site.longitude).toFixed(4)}° O`,
      `${nf(props.site.elevation, 0)} m · ${props.site.timezone}`,
    ],
    badge: '',
  },
  {
    key: 'quickcheck',
    title: 'Schnellcheck: Lohnt sich PV?',
    icon: 'sun',
    accent: 'text-amber-700 bg-amber-50 dark:bg-amber-900/25 dark:text-amber-300',
    lines: [
      'Grobe Abschätzung in einer Minute',
      'Ohne Dachplanung · mit echtem Wetter am Standort',
    ],
    badge: '',
  },
  {
    key: 'planner',
    title: 'Anlagen-Planer',
    icon: 'layers',
    accent: 'text-teal-700 bg-teal-50 dark:bg-teal-900/25 dark:text-teal-300',
    lines: [
      plannerStats.value.own
        ? `${plannerStats.value.surfaces} Flächen · ${nf(plannerStats.value.kwp, 2)} kWp geplant`
        : 'Haus aus OpenStreetMap wählen',
      `${plannerStats.value.count} Module · ${plannerStats.value.neighbors} Nachbarn`,
    ],
    badge: plannerStats.value.own ? 'plan' : '',
  },
  {
    key: 'system',
    title: 'Wechselrichter & MPPT',
    icon: 'inverter',
    accent: 'text-sky-700 bg-sky-50 dark:bg-sky-900/25 dark:text-sky-300',
    lines: [
      `${props.site.inverters.length} WR · ${mppts.value.length} MPPT · ${nf(totalKwp, 2)} kWp`,
      systemStatus.value === 'error'
        ? `${systemProblems.value.error} MPPT rot · String-Prüfung prüfen`
        : systemStatus.value === 'warn'
          ? `${systemProblems.value.warn} MPPT gelb · String-Prüfung prüfen`
          : `DC/AC ${nf(ratio, 2)} · ${nf(totalAc, 1)} kW AC`,
    ],
    hint: SYSTEM_CARD_HINT,
    badge: systemStatus.value === 'error' ? 'rot' : systemStatus.value === 'warn' ? 'gelb' : '',
    badgeClass: systemStatus.value === 'error'
      ? 'badge border-red-200 bg-red-50 text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-300 !px-1.5 !py-0.5 !text-[9px]'
      : 'badge-amber !px-1.5 !py-0.5 !text-[9px]',
  },
  {
    key: 'sources',
    title: 'Datenquellen',
    icon: 'activity',
    accent: 'text-cyan-700 bg-cyan-50 dark:bg-cyan-900/25 dark:text-cyan-300',
    lines: [
      victron.value.enabled
        ? `Victron: ${victron.value.host || 'Adresse fehlt'}:${victron.value.port || 1883}`
        : 'Victron aus – Ist-Werte nur über HA',
      `${victronRefCount.value} Geräte/Tracker zugeordnet`,
    ],
    badge: victron.value.enabled ? 'MQTT' : '',
  },
  {
    key: 'shading',
    title: 'Verschattung je MPPT',
    icon: 'shading',
    accent: 'text-amber-700 bg-amber-50 dark:bg-amber-900/25 dark:text-amber-300',
    lines: [
      `${shadingCount.value} von ${mppts.value.length} MPPT mit Profil`,
      `${shadingObstacles.value} lokale Hindernisse`,
    ],
    badge: shadingCount.value ? 'aktiv' : '',
  },
  {
    key: 'horizon',
    title: 'Horizont & Hindernisse',
    icon: 'horizon',
    accent: 'text-indigo-700 bg-indigo-50 dark:bg-indigo-900/25 dark:text-indigo-300',
    lines: [
      `${props.site.obstacles.length} globale Hindernisse`,
      `Horizont bis ${nf(Math.max(...(props.site.horizon || [0])), 1)}°`,
    ],
    badge: '',
  },
  {
    key: 'snow',
    title: 'Schnee',
    icon: 'snow',
    accent: 'text-cyan-700 bg-cyan-50 dark:bg-cyan-900/25 dark:text-cyan-300',
    lines: [
      snowManual.value ? `${snowManual.value} MPPT manuell belegt` : 'Kein manueller Schnee',
      `${snowModel.value} MPPT mit Modell · Abrutschen ${nf(props.site.model?.snow_slide, 2)}`,
    ],
    badge: snowManual.value ? `${snowManual.value}` : '',
  },
  {
    key: 'modules',
    title: 'Modul-Vorgaben',
    icon: 'modules',
    accent: 'text-violet-700 bg-violet-50 dark:bg-violet-900/25 dark:text-violet-300',
    lines: [
      `${moduleDefaultTech.value.label}, ${nf(moduleDefaults.value.temp_coeff_pct, 2)} %/°C`,
      'Vorlage für neue MPPTs',
    ],
    badge: '',
  },
  {
    key: 'charge',
    title: 'Strompreis & Laden',
    icon: 'bolt',
    accent: 'text-orange-700 bg-orange-50 dark:bg-orange-900/25 dark:text-orange-300',
    lines: [
      chargePlan.value.enabled
        ? `${chargePlanTariff.value} · Ladeplan aktiv`
        : 'Aus – keine Ladeplan-Sensoren',
      chargePlan.value.enabled
        ? `${chargePlanBattery.value}${chargePlan.value.ev_enabled ? ' · E-Auto im Plan' : ''}`
        : 'Tarif, Akku und E-Auto für Empfehlungen einstellen',
    ],
    badge: chargePlan.value.enabled ? 'Plan' : '',
  },
  {
    key: 'losses',
    title: 'Verluste & Gewinne',
    icon: 'activity',
    accent: 'text-rose-700 bg-rose-50 dark:bg-rose-900/25 dark:text-rose-300',
    lines: [
      `${optionLabel(DIFFUSE_MODELS, props.site.model?.diffuse_model)} · Albedo ${nf(props.site.model?.albedo, 2)} · Schnee-Albedo ${props.site.model?.snow_albedo_enabled !== false ? `auto ab ${nf(props.site.model?.snow_albedo_min_tilt ?? 60, 0)}°` : 'aus'}`,
      optionLabel(WEATHER_MODELS, props.site.model?.weather_model),
      `Hochnebel ${props.site.model?.fog_detection !== false ? 'an' : 'aus'} · ${station.value.ghi_entity ? 'Wetterstation aktiv' : 'keine Wetterstation'}`,
    ],
    badge: station.value.ghi_entity ? 'Sensor' : '',
  },
]))

const createdLabel = computed(() => {
  if (!props.site.created_at) return '–'
  try {
    return new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium' }).format(new Date(props.site.created_at))
  } catch {
    return '–'
  }
})

function openDialog(key) {
  snowInitialMppt.value = ''
  activeDialog.value = key
}

function closeDialog() {
  if (state.siteSaving) return
  activeDialog.value = ''
  snowInitialMppt.value = ''
}

async function handleSave(nextSite) {
  try {
    await saveSite(nextSite)
    activeDialog.value = ''
  } catch (error) {
    toast.error(error.message || 'Konfiguration konnte nicht gespeichert werden.')
  }
}

async function handleSnowSave(payload) {
  try {
    await saveSnowSettings(payload.site, payload.changes)
    activeDialog.value = ''
    snowInitialMppt.value = ''
  } catch (error) {
    toast.error(error.message || 'Schnee-Einstellungen konnten nicht gespeichert werden.')
  }
}

function openSnowFor(mpptId) {
  snowInitialMppt.value = mpptId || ''
  activeDialog.value = 'snow'
}

function openLocation() {
  openDialog('location')
}

function openSystem() {
  openDialog('system')
}

function openChargePlan() {
  openDialog('charge')
}

defineExpose({ openSnowFor, openLocation, openSystem, openChargePlan })
</script>

<template>
  <aside class="space-y-4">
    <div class="flex items-end justify-between gap-3 px-0.5">
      <div>
        <p class="section-eyebrow">Konfiguration</p>
        <h2 class="mt-1 text-lg font-semibold tracking-tight text-ink">Deine Anlage</h2>
      </div>
      <span class="badge-neutral hidden sm:inline-flex">{{ cards.length }} Bereiche</span>
    </div>

    <div class="space-y-2.5">
      <button
        v-for="card in cards"
        :key="card.key"
        type="button"
        class="group w-full rounded-xl border border-line bg-card p-3.5 text-left shadow-soft transition hover:-translate-y-px hover:border-faint/40 hover:shadow-lift"
        @click="openDialog(card.key)"
      >
        <div class="flex items-start gap-3">
          <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg" :class="card.accent">
            <AppIcon :name="card.icon" :size="17" />
          </span>
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2">
              <span class="truncate text-[12.5px] font-semibold text-ink">{{ card.title }}</span>
              <span v-if="card.badge" :class="card.badgeClass || 'badge-green !px-1.5 !py-0.5 !text-[9px]'">{{ card.badge }}</span>
              <AppIcon name="chevron-right" :size="14" class="ml-auto shrink-0 text-faint transition group-hover:translate-x-0.5 group-hover:text-ink" />
            </div>
            <p v-for="line in card.lines" :key="line" class="mt-0.5 truncate text-[10.5px] leading-relaxed text-faint">{{ line }}</p>
            <p v-if="card.hint" class="mt-1 text-[10px] leading-relaxed text-sky-700/80 dark:text-sky-300/80">{{ card.hint }}</p>
          </div>
        </div>
      </button>
    </div>

    <div class="rounded-xl border border-line/80 bg-raised/40 p-3.5 text-[10.5px] leading-relaxed text-faint">
      <div class="flex items-center justify-between gap-2">
        <span>Erstellt</span>
        <span class="font-medium text-muted">{{ createdLabel }}</span>
      </div>
      <div class="mt-1 flex items-center justify-between gap-2">
        <span>Aktualisiert</span>
        <span class="font-medium text-muted">{{ siteUpdatedLabel || '–' }}</span>
      </div>
      <div class="mt-2.5 flex items-start gap-1.5 border-t border-line/70 pt-2.5">
        <AppIcon name="info" :size="12" class="mt-0.5 shrink-0" />
        <span>Jede Karte öffnet einen Dialog. Änderungen werden erst mit „Speichern“ übernommen.</span>
      </div>
    </div>

    <LocationDialog
      v-if="activeDialog === 'location'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
    <SystemDialog
      v-if="activeDialog === 'system'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
    <DataSourceDialog
      v-if="activeDialog === 'sources'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
    <QuickCheckDialog
      v-if="activeDialog === 'quickcheck'"
      :open="true"
      :site="site"
      @close="closeDialog"
      @plan="openDialog('planner')"
    />
    <PlannerDialog
      v-if="activeDialog === 'planner'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
    />
    <ShadingDialog
      v-if="activeDialog === 'shading'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
    <HorizonDialog
      v-if="activeDialog === 'horizon'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
    <SnowDialog
      v-if="activeDialog === 'snow'"
      :open="true"
      :site="site"
      :forecast="forecast"
      :date="selectedDate"
      :initial-mppt-id="snowInitialMppt"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSnowSave"
    />
    <ModuleDefaultsDialog
      v-if="activeDialog === 'modules'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
    <LossesDialog
      v-if="activeDialog === 'losses'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
    <ChargePlanDialog
      v-if="activeDialog === 'charge'"
      :open="true"
      :site="site"
      :saving="state.siteSaving"
      @close="closeDialog"
      @save="handleSave"
    />
  </aside>
</template>

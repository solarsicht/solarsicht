<script setup>
import { computed, defineAsyncComponent, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import SiteConfigPanel from '@/components/SiteConfigPanel.vue'
import ForecastTab from '@/components/forecast/ForecastTab.vue'
import HistoryTab from '@/components/HistoryTab.vue'
import CompareTab from '@/components/CompareTab.vue'
import IntegrationsTab from '@/components/IntegrationsTab.vue'
import ChargePlanTab from '@/components/ChargePlanTab.vue'
import OnboardingDialog from '@/components/OnboardingDialog.vue'
import { useSiteStore } from '@/stores/site'
import { useAuthStore } from '@/stores/auth'
import { newPlanningSite, normalizeSite } from '@/lib/site'
import { deepClone, nf } from '@/lib/utils'
import { toast } from '@/lib/toast'
import { api } from '@/lib/api'

const route = useRoute()
const router = useRouter()
const {
  state,
  load,
  totalKwp,
  mppts,
  saveSite,
  saveSnowSettings,
  refreshForecast,
} = useSiteStore()
const { state: authState } = useAuthStore()
const LocationDialog = defineAsyncComponent(() => import('@/components/config/LocationDialog.vue'))
const PlannerDialog = defineAsyncComponent(() => import('@/components/config/PlannerDialog.vue'))
const configPanel = ref(null)
const configPanelApi = ref(null)
const showOnboarding = ref(false)
const showPlanLocation = ref(false)
const showPlanPlanner = ref(false)
const planningSite = ref(null)
const onboardingKey = 'solarsicht.onboarding.example.seen'

const tabs = [
  { key: 'forecast', label: 'Prognose', icon: 'chart' },
  { key: 'history', label: 'Historie', icon: 'history' },
  { key: 'compare', label: 'Vergleich', icon: 'compare' },
  { key: 'charge', label: 'Strompreis & Ladeplan', icon: 'bolt' },
  { key: 'integrations', label: 'Integrationen', icon: 'integrations' },
]

const validTabs = new Set(tabs.map((tab) => tab.key))
const activeTab = computed(() => {
  const tab = String(route.query.tab || 'forecast')
  return validTabs.has(tab) ? tab : 'forecast'
})
const site = computed(() => state.site)
const activeTabLabel = computed(() => tabs.find((tab) => tab.key === activeTab.value)?.label || 'Prognose')
const showExampleHint = computed(() => {
  const current = site.value
  if (!current) return false
  return current.id === 'site_example'
    && Math.abs(Number(current.latitude) - 48.3) < 1e-6
    && Math.abs(Number(current.longitude) - 14.3) < 1e-6
})

function onboardingAlreadySeen() {
  try {
    return localStorage.getItem(onboardingKey) === '1'
  } catch {
    return false
  }
}

function rememberOnboarding() {
  try {
    localStorage.setItem(onboardingKey, '1')
  } catch {
    // localStorage kann in seltenen In-App-Browsern blockiert sein.
  }
}

// Nur im eigenständigen Docker-/Python-Betrieb: Im HA-Add-on ist der
// Beispielcharakter über den bestehenden Hinweis bereits klar.
watch(
  [site, () => authState.checked, () => authState.addon, () => state.usingMock],
  () => {
    const current = site.value
    if (!current || showOnboarding.value || onboardingAlreadySeen()) return
    if (!authState.checked || authState.addon || state.usingMock) return
    if (showExampleHint.value) showOnboarding.value = true
  },
  { immediate: true },
)

function viewExample() {
  rememberOnboarding()
  showOnboarding.value = false
}

function startPlanning() {
  const current = site.value
  showOnboarding.value = false
  planningSite.value = newPlanningSite({
    name: 'Neue Anlage',
    latitude: Number(current?.latitude ?? 48.3),
    longitude: Number(current?.longitude ?? 14.3),
    elevation: Number(current?.elevation ?? 300),
    timezone: current?.timezone || 'Europe/Vienna',
  })
  showPlanLocation.value = true
}

async function handlePlanningLocation(nextSite) {
  if (!nextSite) return
  const prepared = normalizeSite(nextSite)
  prepared.name = prepared.name && prepared.name !== 'Beispielanlage SolarSicht'
    ? prepared.name
    : 'Neue Anlage'
  try {
    const saved = await saveSite(prepared)
    planningSite.value = saved || prepared
    showPlanLocation.value = false
    showPlanPlanner.value = true
    rememberOnboarding()
  } catch (error) {
    toast.error(error?.message || 'Anlage konnte nicht angelegt werden.')
  }
}

function openExampleLocation() {
  scrollToConfig()
  configPanelApi.value?.openLocation?.()
}

function openChargePlanSettings() {
  scrollToConfig()
  configPanelApi.value?.openChargePlan?.()
}

function openExampleSystem() {
  scrollToConfig()
  configPanelApi.value?.openSystem?.()
}

function setTab(tab) {
  if (tab === activeTab.value) return
  router.push({ name: 'anlage', query: { ...route.query, tab } })
}

function scrollToConfig() {
  configPanel.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function handleOpenSnow(mpptId) {
  configPanelApi.value?.openSnowFor(mpptId)
}

async function handleResetSnow(mpptId) {
  if (!state.site || !mpptId) return
  const next = deepClone(state.site)
  let found = false
  for (const inverter of next.inverters) {
    for (const mppt of inverter.mppts) {
      if (mppt.id !== mpptId) continue
      mppt.snow.manual.active = false
      mppt.snow.manual.set_at = null
      found = true
    }
  }
  if (!found) return
  try {
    await saveSnowSettings(next, [{ id: mpptId, manual: { active: false } }])
    await refreshForecast()
  } catch (error) {
    toast.error(error?.message || 'Schnee-Einstellung konnte nicht zurückgesetzt werden.')
  }
}

watch(
  () => route.query.tab,
  (tab) => {
    if (!tab) {
      router.replace({ query: { ...route.query, tab: 'forecast' } })
      return
    }
    if (!validTabs.has(String(tab))) {
      router.replace({ query: { ...route.query, tab: 'forecast' } })
    }
  },
  { immediate: true },
)

watch(
  [() => site.value?.name, activeTabLabel],
  () => {
    if (site.value?.name) document.title = `${activeTabLabel.value} · ${site.value.name} · SolarSicht`
  },
  { immediate: true },
)

const appVersion = ref('')
const footerHostText = computed(() => (authState.addon
  ? 'Daten werden lokal auf deinem Home-Assistant-Host verarbeitet.'
  : 'Daten werden lokal auf deinem eigenen Rechner verarbeitet.'))

async function loadAppVersion() {
  try {
    const health = await api.get('/api/health')
    appVersion.value = String(health?.version || '')
  } catch {
    appVersion.value = ''
  }
}

onMounted(() => {
  load()
  loadAppVersion()
})
</script>

<template>
  <div class="mx-auto w-full max-w-[1600px] px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
    <div v-if="state.loading" class="space-y-4">
      <p class="text-[12.5px] text-muted" role="status">
        Prognose wird berechnet – beim ersten Start kann das bis zu einer Minute dauern
        (Wetterdaten werden geladen).
      </p>
      <div class="card p-5">
        <div class="h-3 w-20 animate-pulse rounded bg-line" />
        <div class="mt-3 h-8 w-56 animate-pulse rounded-lg bg-line" />
        <div class="mt-3 flex gap-2">
          <div class="h-7 w-32 animate-pulse rounded-full bg-raised" />
          <div class="h-7 w-24 animate-pulse rounded-full bg-raised" />
        </div>
      </div>
      <div class="grid gap-4 lg:grid-cols-3">
        <div class="space-y-4 lg:col-span-2">
          <div class="h-[176px] animate-pulse rounded-2xl border border-line bg-card" />
          <div class="h-[360px] animate-pulse rounded-2xl border border-line bg-card" />
        </div>
        <div class="space-y-2.5">
          <div v-for="n in 5" :key="n" class="h-[78px] animate-pulse rounded-xl border border-line bg-card" />
        </div>
      </div>
    </div>

    <div v-else-if="site" class="space-y-4">
      <header class="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <p class="section-eyebrow">Anlage</p>
            <span class="badge-green">
              <span class="h-1.5 w-1.5 rounded-full bg-accent-500" />
              {{ site.status === 'active' ? 'Aktiv' : (site.status || 'Aktiv') }}
            </span>
            <span v-if="state.usingMock" class="badge-amber">Demo-Daten</span>
            <span v-else class="badge-neutral">Live</span>
          </div>
          <h1 class="mt-1.5 truncate text-[28px] font-semibold leading-tight tracking-[-0.035em] text-ink sm:text-[32px]">{{ site.name }}</h1>
          <div class="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
            <span class="inline-flex items-center gap-1">
              <AppIcon name="map-pin" :size="12" class="text-faint" />
              {{ Number(site.latitude).toFixed(4) }}° N, {{ Number(site.longitude).toFixed(4) }}° O
            </span>
            <span class="text-line">·</span>
            <span>{{ nf(site.elevation, 0) }} m</span>
            <span class="text-line">·</span>
            <span>{{ site.timezone }}</span>
            <span class="hidden text-line sm:inline">·</span>
            <span class="hidden sm:inline">{{ nf(totalKwp, 2) }} kWp</span>
            <span class="hidden text-line sm:inline">·</span>
            <span class="hidden sm:inline">{{ site.inverters.length }} WR / {{ mppts.length }} MPPT</span>
          </div>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <button type="button" class="btn-secondary btn-sm xl:hidden" @click="scrollToConfig">
            <AppIcon name="settings" :size="14" />
            Konfiguration
          </button>
          <div class="hidden items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1.5 text-[10.5px] text-muted sm:flex">
            <span class="h-1.5 w-1.5 rounded-full" :class="state.usingMock ? 'bg-amber-400' : 'bg-accent-500'" />
            {{ state.usingMock ? 'Demo-Quelle' : 'API verbunden' }}
          </div>
        </div>
      </header>

      <div
        v-if="showExampleHint"
        class="flex flex-col gap-3 rounded-2xl border border-amber-300 bg-amber-50/90 p-4 sm:flex-row sm:items-center sm:justify-between dark:border-amber-900/60 dark:bg-amber-950/30"
        role="status"
      >
        <div class="flex items-start gap-3">
          <span class="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300">
            <AppIcon name="alert" :size="18" />
          </span>
          <div class="min-w-0">
            <p class="text-[13px] font-semibold text-amber-900 dark:text-amber-200">
              Beispielanlage – bitte Standort und Anlage anpassen
            </p>
            <p class="mt-0.5 text-[11.5px] leading-relaxed text-amber-800/90 dark:text-amber-200/80">
              Die vorinstallierten Werte (48,3° N / 14,3° O) gehören zur Demo-Anlage. Trage deinen
              echten Standort und deine Wechselrichter/MPPT ein, damit die Prognose stimmt.
            </p>
          </div>
        </div>
        <div class="flex shrink-0 flex-wrap gap-2">
          <button
            v-if="!authState.addon"
            type="button"
            class="btn-primary btn-sm"
            title="Beispiel verwerfen und eine eigene Anlage von Null an planen"
            @click="startPlanning"
          >
            <AppIcon name="layers" :size="14" />
            Neue Anlage planen
          </button>
          <button type="button" class="btn-secondary btn-sm" @click="openExampleSystem">
            <AppIcon name="inverter" :size="14" />
            Anlage anpassen
          </button>
          <button type="button" class="btn-secondary btn-sm" @click="openExampleLocation">
            <AppIcon name="map-pin" :size="14" />
            Standort anpassen
          </button>
        </div>
      </div>

      <div class="grid items-start gap-4 lg:grid-cols-3 lg:gap-5">
        <div class="min-w-0 space-y-4 lg:col-span-2">
          <div class="card flex gap-1 overflow-x-auto p-1.5">
            <button
              v-for="tab in tabs"
              :key="tab.key"
              type="button"
              class="flex shrink-0 items-center gap-2 rounded-xl px-3 py-2 text-[12px] font-semibold transition sm:px-4"
              :class="activeTab === tab.key
                ? 'bg-accent-600 text-white shadow-sm'
                : 'text-muted hover:bg-raised hover:text-ink'"
              :aria-pressed="activeTab === tab.key"
              @click="setTab(tab.key)"
            >
              <AppIcon :name="tab.icon" :size="15" />
              {{ tab.label }}
            </button>
            <div class="ml-auto hidden items-center gap-1.5 pr-2 text-[10px] text-faint sm:flex">
              <AppIcon name="calendar" :size="12" />
              {{ activeTabLabel }}
            </div>
          </div>

          <ForecastTab
            v-if="activeTab === 'forecast'"
            @open-snow="handleOpenSnow"
            @reset-snow="handleResetSnow"
          />
          <HistoryTab v-else-if="activeTab === 'history'" />
          <CompareTab v-else-if="activeTab === 'compare'" />
          <ChargePlanTab
            v-else-if="activeTab === 'charge'"
            @open-settings="openChargePlanSettings"
          />
          <IntegrationsTab v-else-if="activeTab === 'integrations'" />
        </div>

        <div id="config-panel" ref="configPanel" class="min-w-0 scroll-mt-20 lg:col-span-1">
          <SiteConfigPanel
            ref="configPanelApi"
            :site="site"
            :forecast="state.forecast"
            :selected-date="state.selectedDate"
          />
        </div>
      </div>

      <footer class="flex flex-col gap-1 border-t border-line/60 px-1 pb-2 pt-4 text-[10px] text-faint sm:flex-row sm:items-center sm:justify-between">
        <span>SolarSicht · PV-Ertragsprognose ohne automatische Kalibrierung.</span>
        <span><template v-if="appVersion">Version {{ appVersion }} · </template>{{ footerHostText }}</span>
      </footer>
    </div>

    <OnboardingDialog
      :open="showOnboarding"
      @close="viewExample"
      @example="viewExample"
      @plan="startPlanning"
    />
    <LocationDialog
      v-if="showPlanLocation && planningSite"
      :open="true"
      :site="planningSite"
      :saving="state.siteSaving"
      @close="showPlanLocation = false"
      @save="handlePlanningLocation"
    />
    <PlannerDialog
      v-if="showPlanPlanner && (state.site || planningSite)"
      :open="true"
      :site="state.site || planningSite"
      :saving="state.siteSaving"
      @close="showPlanPlanner = false"
    />

    <div v-if="!state.loading && !site" class="card mx-auto mt-20 max-w-lg p-8 text-center">
      <span class="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-red-50 text-red-600 dark:bg-red-950/30 dark:text-red-400">
        <AppIcon name="alert" :size="24" />
      </span>
      <h2 class="mt-3 text-lg font-semibold text-ink">Anlage konnte nicht geladen werden</h2>
      <p class="mt-1 text-sm text-muted">{{ state.loadError || 'Unbekannter Fehler.' }}</p>
      <button type="button" class="btn-primary mt-4" @click="load">Erneut versuchen</button>
    </div>
  </div>
</template>

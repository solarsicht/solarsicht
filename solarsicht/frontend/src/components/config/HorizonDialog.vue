<script setup>
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import BaseChart from '@/components/BaseChart.vue'
import AppIcon from '@/components/AppIcon.vue'
import ObstacleHelp from './ObstacleHelp.vue'
import { useDarkMode } from '@/composables/useDarkMode'
import { api } from '@/lib/api'
import { clamp, deepClone } from '@/lib/utils'
import { defaultHorizon, sectionReset } from '@/lib/site'
import { horizonSeries, summerSunPath, winterSunPath } from '@/lib/solar'
import { sectorSegments } from '@/lib/obstacleGeometry'
import { useSiteStore } from '@/stores/site'
import { toast } from '@/lib/toast'

const ObstacleWizard = defineAsyncComponent(() => import('./ObstacleWizard.vue'))

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const { chartColors } = useDarkMode()
const { state } = useSiteStore()
const draft = ref({
  horizon: defaultHorizon(),
  obstacles: [],
})
const autoLoading = ref(false)
const autoMessage = ref('')
const autoError = ref('')
const helpOpen = ref(false)
const wizardIndex = ref(-1)
const wizardSnapshot = ref(null)
const wizardIsNew = ref(false)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    draft.value = {
      horizon: Array.from({ length: 72 }, (_, i) => Number(props.site.horizon?.[i] || 0)),
      obstacles: deepClone(props.site.obstacles || []),
    }
    autoMessage.value = ''
    autoError.value = ''
    helpOpen.value = false
    wizardIndex.value = -1
    wizardSnapshot.value = null
    wizardIsNew.value = false
  },
  { immediate: true },
)

const summer = computed(() => summerSunPath(props.site.latitude, props.site.longitude, props.site.timezone))
const winter = computed(() => winterSunPath(props.site.latitude, props.site.longitude, props.site.timezone))
const horizonMin = computed(() => Math.min(...draft.value.horizon))
const horizonMax = computed(() => Math.max(...draft.value.horizon))

const chartOption = computed(() => {
  const c = chartColors.value
  const horizonData = horizonSeries(draft.value.horizon)
  horizonData.push([360, horizonData[0]?.[1] || 0])
  const obstacleAreas = draft.value.obstacles.flatMap((o) => {
    const height = Number(o.height) || 0
    return sectorSegments(o.az_from, o.az_to).map(([from, to]) => [
      { xAxis: from, yAxis: 0, name: `${height}°` },
      { xAxis: to, yAxis: height },
    ])
  })

  return {
    animationDuration: 450,
    grid: { left: 42, right: 18, top: 34, bottom: 42 },
    legend: {
      top: 0,
      right: 0,
      icon: 'roundRect',
      itemWidth: 14,
      itemHeight: 3,
      textStyle: { color: c.text, fontSize: 11, fontFamily: 'Outfit' },
      data: ['Horizont', 'Sonne 21. Juni', 'Sonne 21. Dezember'],
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: c.tooltipBg,
      borderColor: c.split,
      textStyle: { color: c.tooltipText, fontSize: 11, fontFamily: 'Outfit' },
      axisPointer: { type: 'cross', lineStyle: { color: c.axis } },
      valueFormatter: (v) => `${Number(v).toFixed(1)}°`,
    },
    xAxis: {
      type: 'value',
      min: 0,
      max: 360,
      interval: 45,
      name: 'Azimut',
      nameGap: 26,
      nameTextStyle: { color: c.text, fontSize: 10, fontFamily: 'Outfit' },
      axisLine: { lineStyle: { color: c.axis } },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: c.split } },
      axisLabel: {
        color: c.text,
        fontSize: 10,
        fontFamily: 'Outfit',
        formatter: (value) => `${value}°`,
      },
    },
    yAxis: {
      type: 'value',
      min: 0,
      max: 90,
      interval: 15,
      name: 'Höhe (°)',
      nameTextStyle: { color: c.text, fontSize: 10, fontFamily: 'Outfit' },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: c.split } },
      axisLabel: { color: c.text, fontSize: 10, fontFamily: 'Outfit' },
    },
    series: [
      {
        name: 'Horizont',
        type: 'line',
        data: horizonData,
        step: 'end',
        showSymbol: false,
        lineStyle: { color: c.grey, width: 1.8 },
        areaStyle: { color: 'rgba(100, 116, 139, 0.18)' },
        emphasis: { disabled: true },
        markArea: obstacleAreas.length
          ? {
              silent: true,
              itemStyle: { color: 'rgba(100, 116, 139, 0.11)' },
              data: obstacleAreas,
            }
          : undefined,
        z: 1,
      },
      {
        name: 'Sonne 21. Juni',
        type: 'line',
        data: summer.value,
        showSymbol: false,
        smooth: true,
        lineStyle: { color: '#f59e0b', width: 2.2 },
        z: 4,
      },
      {
        name: 'Sonne 21. Dezember',
        type: 'line',
        data: winter.value,
        showSymbol: false,
        smooth: true,
        lineStyle: { color: '#38bdf8', width: 2.2 },
        z: 4,
      },
    ],
  }
})

function syntheticHorizon() {
  return Array.from({ length: 72 }, (_, index) => {
    const azimuth = index * 5
    const east = 8.5 * Math.exp(-((azimuth - 100) ** 2) / 2200)
    const west = 6.5 * Math.exp(-((azimuth - 255) ** 2) / 2600)
    const south = 2.5 * Math.exp(-((azimuth - 180) ** 2) / 4200)
    return Math.round(Math.max(0, 1.6 + east + west + south) * 10) / 10
  })
}

async function loadAutoHorizon() {
  if (autoLoading.value) return
  autoLoading.value = true
  autoError.value = ''
  autoMessage.value = ''
  try {
    if (state.usingMock) {
      await new Promise((resolve) => setTimeout(resolve, 320))
      draft.value.horizon = syntheticHorizon()
      autoMessage.value = 'Demo-Geländeprofil erzeugt – noch nicht gespeichert.'
      return
    }
    const response = await api.post('site/horizon/auto', undefined, { timeout: 30000 })
    const horizon = Array.isArray(response?.horizon) ? response.horizon : []
    if (horizon.length !== 72) {
      throw new Error('PVGIS lieferte kein vollständiges Horizontprofil (72 Werte erwartet).')
    }
    draft.value.horizon = horizon.map((value) => Number(value) || 0)
    autoMessage.value = 'Geländehorizont geladen – noch nicht gespeichert.'
    toast.success('Geländehorizont von PVGIS geladen.')
  } catch (error) {
    autoError.value = error?.message || 'Geländehorizont konnte nicht geladen werden.'
    toast.error(autoError.value)
  } finally {
    autoLoading.value = false
  }
}

function openWizard(index, isNew = false) {
  const obstacle = draft.value.obstacles[index]
  if (!obstacle) return
  helpOpen.value = false
  wizardIndex.value = index
  wizardSnapshot.value = deepClone(obstacle)
  wizardIsNew.value = isNew
}

function finishWizard(apply = false) {
  const index = wizardIndex.value
  if (index < 0) return
  if (!apply) {
    if (wizardIsNew.value) {
      draft.value.obstacles.splice(index, 1)
    } else if (wizardSnapshot.value) {
      Object.assign(draft.value.obstacles[index], wizardSnapshot.value)
    }
  }
  wizardIndex.value = -1
  wizardSnapshot.value = null
  wizardIsNew.value = false
}

function addObstacle() {
  if (draft.value.obstacles.length >= 10) return
  draft.value.obstacles.push({ az_from: 100, az_to: 130, height: 20 })
  openWizard(draft.value.obstacles.length - 1, true)
}

function editObstacle(index) {
  openWizard(index, false)
}

function removeObstacle(index) {
  if (wizardIndex.value === index) {
    wizardIndex.value = -1
    wizardSnapshot.value = null
    wizardIsNew.value = false
  } else if (wizardIndex.value > index) {
    wizardIndex.value -= 1
  }
  draft.value.obstacles.splice(index, 1)
}

function reset() {
  const defaults = sectionReset('horizon', props.site)
  wizardIndex.value = -1
  wizardSnapshot.value = null
  wizardIsNew.value = false
  helpOpen.value = false
  draft.value = {
    horizon: defaults.horizon,
    obstacles: defaults.obstacles,
  }
}

function save() {
  const next = deepClone(props.site)
  next.horizon = draft.value.horizon.map((v) => Number(v) || 0)
  // Geometrie plus optionale OSM-Metadaten – source/osm_id nicht verlieren.
  next.obstacles = draft.value.obstacles.map((o) => {
    const obstacle = {
      az_from: clamp(o.az_from, 0, 360),
      az_to: clamp(o.az_to, 0, 360),
      height: clamp(o.height, 0, 90),
    }
    if (o.source === 'osm' || o.source === 'manual') obstacle.source = o.source
    if (o.osm_id !== null && o.osm_id !== undefined && o.osm_id !== '') {
      obstacle.osm_id = String(o.osm_id)
    }
    return obstacle
  })
  wizardIndex.value = -1
  wizardSnapshot.value = null
  wizardIsNew.value = false
  emit('save', next)
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Horizont & Hindernisse"
    subtitle="Geländemodell und globale Himmelshindernisse für den Sonnenstand."
    size="xl"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="space-y-5">
      <div class="rounded-xl border border-line bg-raised/30 p-2.5 sm:p-4">
        <div class="mb-1 flex flex-wrap items-center justify-between gap-2 px-1">
          <div>
            <h3 class="text-sm font-semibold text-ink">Horizont und Sonnenbahn</h3>
            <p class="help">Tag-/Nachtgleiche nicht dargestellt; die Sonnenbahn wird im Browser berechnet.</p>
          </div>
          <div class="flex gap-1.5">
            <span class="chip">Horizont {{ horizonMin.toFixed(1) }}–{{ horizonMax.toFixed(1) }}°</span>
            <span class="chip">0° N · 90° O · 180° S · 270° W</span>
          </div>
        </div>
        <BaseChart :option="chartOption" :height="300" />
      </div>

      <div class="grid gap-4 lg:grid-cols-[0.8fr_1.2fr]">
        <section class="rounded-xl border border-line p-4">
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-sm font-semibold text-ink">Geländehorizont</h3>
            <span class="badge-neutral">72 Werte</span>
          </div>
          <p class="mt-2 text-[12px] leading-relaxed text-muted">
            Der Horizont wird vom Geländemodell mit 5° Auflösung geliefert. Hindernisse in der Nähe
            (Bäume, Gebäude, Schornsteine) trägst du rechts als eigene Objekte ein.
          </p>
          <div class="mt-3 rounded-lg border border-line bg-raised/40 p-3">
            <button
              type="button"
              class="btn-secondary btn-sm w-full"
              :disabled="autoLoading || saving"
              @click="loadAutoHorizon"
            >
              <AppIcon v-if="autoLoading" name="refresh" :size="14" class="animate-spin" />
              <AppIcon v-else name="download" :size="14" />
              {{ autoLoading ? 'Lade Geländehorizont…' : 'Geländehorizont laden (PVGIS)' }}
            </button>
            <p class="help mt-2">
              Sendet die Koordinaten an PVGIS (EU-Kommission). Das Ergebnis erscheint im Diagramm
              und wird erst mit „Speichern“ übernommen.
            </p>
            <p v-if="autoMessage" class="mt-2 text-[11px] font-medium text-emerald-700 dark:text-emerald-400">
              {{ autoMessage }}
            </p>
            <p v-if="autoError" class="mt-2 text-[11px] font-medium text-red-600 dark:text-red-400">
              {{ autoError }}
            </p>
          </div>
          <dl class="mt-4 grid grid-cols-3 gap-2 text-center">
            <div class="rounded-lg bg-raised/60 p-2.5">
              <dt class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Ost</dt>
              <dd class="mt-1 text-sm font-semibold text-ink">{{ draft.horizon[18].toFixed(1) }}°</dd>
            </div>
            <div class="rounded-lg bg-raised/60 p-2.5">
              <dt class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Süd</dt>
              <dd class="mt-1 text-sm font-semibold text-ink">{{ draft.horizon[36].toFixed(1) }}°</dd>
            </div>
            <div class="rounded-lg bg-raised/60 p-2.5">
              <dt class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">West</dt>
              <dd class="mt-1 text-sm font-semibold text-ink">{{ draft.horizon[54].toFixed(1) }}°</dd>
            </div>
          </dl>
        </section>

        <section class="rounded-xl border border-line p-4">
          <div class="mb-3 flex items-start justify-between gap-3">
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <h3 class="text-sm font-semibold text-ink">Globale Hindernisse</h3>
                <button
                  type="button"
                  class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line bg-card text-[11px] font-bold text-accent-700 transition hover:border-accent-400 hover:bg-accent-50 dark:text-accent-300 dark:hover:bg-accent-900/30"
                  :aria-expanded="helpOpen"
                  aria-label="Hindernisse einfach erklärt"
                  @click="helpOpen = !helpOpen"
                >?</button>
              </div>
              <p class="help mt-0.5">Bis zu 10 Objekte. Assistent für Einsteiger, Zahlenfelder für Profis.</p>
            </div>
            <span class="badge-neutral shrink-0">{{ draft.obstacles.length }} / 10</span>
          </div>

          <ObstacleHelp v-if="helpOpen" @close="helpOpen = false" />

          <ObstacleWizard
            v-if="wizardIndex >= 0"
            :key="`global-wizard-${wizardIndex}`"
            class="mt-3"
            :obstacle="draft.obstacles[wizardIndex]"
            :site="site"
            :default-module-height="4"
            :fresh="wizardIsNew"
            @close="finishWizard(false)"
            @apply="finishWizard(true)"
          />

          <div v-if="!draft.obstacles.length" class="mt-3 rounded-lg border border-dashed border-line px-3 py-6 text-center text-xs text-faint">
            Noch keine globalen Hindernisse.
          </div>
          <div v-else class="mt-3 space-y-2.5">
            <div
              v-for="(obstacle, index) in draft.obstacles"
              :key="index"
              class="rounded-lg border p-3 transition"
              :class="wizardIndex === index
                ? 'border-accent-500 bg-accent-50/60 ring-2 ring-accent-500/15 dark:bg-accent-900/15'
                : 'border-line bg-raised/40'"
            >
              <p v-if="wizardIndex === index" class="mb-2 text-[10px] font-semibold text-accent-700 dark:text-accent-300">
                Assistent geöffnet – diese drei Felder aktualisieren sich live.
              </p>
              <div class="flex flex-wrap items-end gap-2">
                <label class="block min-w-[76px] flex-1">
                  <span class="label mb-1 text-[10px]">Von (°)</span>
                  <input v-model.number="obstacle.az_from" type="number" inputmode="decimal" min="0" max="360" step="0.1" class="input input-sm" />
                </label>
                <label class="block min-w-[76px] flex-1">
                  <span class="label mb-1 text-[10px]">Bis (°)</span>
                  <input v-model.number="obstacle.az_to" type="number" inputmode="decimal" min="0" max="360" step="0.1" class="input input-sm" />
                </label>
                <label class="block min-w-[76px] flex-1">
                  <span class="label mb-1 text-[10px]">Höhe (°)</span>
                  <input v-model.number="obstacle.height" type="number" inputmode="decimal" min="0" max="90" step="0.1" class="input input-sm" />
                </label>
                <div class="flex items-center gap-1">
                  <button
                    type="button"
                    class="icon-btn mb-0.5 h-8 w-8"
                    :class="wizardIndex === index
                      ? 'bg-accent-100 text-accent-700 dark:bg-accent-900/40 dark:text-accent-300'
                      : 'text-faint hover:bg-accent-50 hover:text-accent-700 dark:hover:bg-accent-900/30'"
                    :aria-label="`Hindernis ${index + 1} bearbeiten`"
                    @click="editObstacle(index)"
                  >
                    <AppIcon name="pencil" :size="15" />
                  </button>
                  <button
                    type="button"
                    class="icon-btn mb-0.5 h-8 w-8 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30"
                    :aria-label="`Hindernis ${index + 1} löschen`"
                    @click="removeObstacle(index)"
                  >
                    <AppIcon name="trash" :size="15" />
                  </button>
                </div>
              </div>
            </div>
          </div>

          <button
            type="button"
            class="btn-secondary btn-sm mt-3 w-full"
            :disabled="draft.obstacles.length >= 10"
            @click="addObstacle"
          >
            <AppIcon name="plus" :size="14" />
            Hindernis hinzufügen
          </button>
        </section>
      </div>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost btn-sm text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30" :disabled="saving" @click="reset">
        <AppIcon name="reset" :size="14" />
        Auf Standard zurücksetzen
      </button>
      <div class="flex items-center gap-2">
        <button type="button" class="btn-secondary btn-sm" :disabled="saving" @click="emit('close')">Abbrechen</button>
        <button type="button" class="btn-primary btn-sm" :disabled="saving" @click="save">
          <AppIcon v-if="saving" name="refresh" :size="14" class="animate-spin" />
          <AppIcon v-else name="check" :size="14" />
          {{ saving ? 'Speichern…' : 'Speichern' }}
        </button>
      </div>
    </template>
  </ModalShell>
</template>

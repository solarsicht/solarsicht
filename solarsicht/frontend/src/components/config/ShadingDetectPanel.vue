<script setup>
import { computed, ref, watch } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { api } from '@/lib/api'
import { toast } from '@/lib/toast'
import {
  SHADING_CHART,
  azimuthToSvgX,
  cellColor,
  cellRect,
  clearDaysSummary,
  detectGridTable,
  detectStatusInfo,
  elevationToSvgY,
  formatObstacleLabel,
  normalizeDetectEntry,
  obstacleLineSegments,
  summerSunPathForLatitude,
  sunPathSvgPolyline,
  winterSunPathForLatitude,
} from '@/lib/shadingDetect'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  mppt: { type: Object, required: true },
  obstacles: { type: Array, default: () => [] },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['applied'])

const PLOT_WIDTH = SHADING_CHART.width - SHADING_CHART.left - SHADING_CHART.right
const PLOT_HEIGHT = SHADING_CHART.height - SHADING_CHART.top - SHADING_CHART.bottom
const AZ_TICKS = [60, 90, 120, 150, 180, 210, 240, 270, 300]
const EL_TICKS = [0, 10, 20, 30, 40, 50, 60, 70]
const clipId = `shading-detect-clip-${Math.random().toString(36).slice(2, 8)}`

const detection = ref(null)
const loading = ref(false)
const running = ref(false)
const acting = ref('')
const error = ref('')
let requestSeq = 0

const entry = computed(() => {
  const id = props.mppt?.id
  if (!id) return null
  const raw = detection.value?.mppts?.[id]
  return raw ? normalizeDetectEntry(raw) : null
})
const isOk = computed(() => entry.value?.status === 'ok' && Boolean(entry.value?.entity))
const statusInfo = computed(() => {
  if (entry.value && entry.value.status === 'ok' && !entry.value.entity) {
    return detectStatusInfo('keine_quelle')
  }
  return detectStatusInfo(entry.value?.status || 'unbekannt')
})
const busy = computed(() => loading.value || running.value || Boolean(acting.value) || props.saving)
const canApply = computed(() => isOk.value && !entry.value?.dismissed && !busy.value)
const canRun = computed(() => !busy.value && Boolean(props.mppt?.id))

const latitude = computed(() => {
  const value = Number(props.site?.latitude)
  return Number.isFinite(value) ? value : 48.31
})
const summerPolyline = computed(() => sunPathSvgPolyline(summerSunPathForLatitude(latitude.value)))
const winterPolyline = computed(() => sunPathSvgPolyline(winterSunPathForLatitude(latitude.value)))

const savedSegments = computed(() => obstacleLineSegments(props.obstacles || []))
const proposalSegments = computed(() => obstacleLineSegments(entry.value?.obstacles || []))

const cellRects = computed(() => {
  const cells = entry.value?.cells || []
  return cells
    .map((cell, index) => {
      const rect = cellRect(cell)
      const color = cellColor(cell.t, cell.n)
      return {
        key: `${cell.az}-${cell.el}-${index}`,
        ...rect,
        ...color,
        az: cell.az,
        el: cell.el,
        t: cell.t,
        n: cell.n,
      }
    })
    .filter((rect) => rect.width > 0 && rect.height > 0)
})

const gridTable = computed(() => detectGridTable(entry.value?.grid || {}))
const lastRunLabel = computed(() => {
  const value = detection.value?.generated_at
  if (!value) return ''
  try {
    return new Intl.DateTimeFormat('de-DE', {
      dateStyle: 'medium',
      timeStyle: 'short',
    }).format(new Date(value))
  } catch {
    return ''
  }
})

function azTickLabel(az) {
  if (az === 90) return '90° O'
  if (az === 180) return '180° S'
  if (az === 270) return '270° W'
  return `${az}°`
}

async function loadDetect() {
  const seq = ++requestSeq
  loading.value = true
  error.value = ''
  try {
    const data = await api.get('shading/detect', { timeout: 15000 })
    if (seq !== requestSeq) return
    detection.value = data && typeof data === 'object'
      ? data
      : { generated_at: null, samples_days: 0, mppts: {} }
  } catch (err) {
    if (seq !== requestSeq) return
    error.value = err?.message || 'Auswertung konnte nicht geladen werden.'
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

async function runDetect() {
  if (!canRun.value) return
  running.value = true
  error.value = ''
  try {
    const data = await api.post('shading/detect/run', undefined, { timeout: 120000 })
    detection.value = data && typeof data === 'object'
      ? data
      : { generated_at: null, samples_days: 0, mppts: {} }
    toast.success('Auswertung abgeschlossen.')
  } catch (err) {
    error.value = err?.message || 'Auswertung konnte nicht gestartet werden.'
    toast.error(error.value)
  } finally {
    running.value = false
  }
}

async function applyProposal(which) {
  const id = props.mppt?.id
  if (!id || !canApply.value) return
  acting.value = which
  error.value = ''
  try {
    const body = {
      obstacles: which === 'obstacles' || which === 'both',
      grid: which === 'grid' || which === 'both',
    }
    const response = await api.post(
      `shading/detect/${encodeURIComponent(id)}/apply`,
      body,
      { timeout: 30000 },
    )
    if (response?.detect) detection.value = response.detect
    if (response?.site) emit('applied', { site: response.site, mpptId: id, which })
    if (which === 'both') toast.success('Hindernisse und Raster übernommen.')
    else if (which === 'obstacles') toast.success('Hindernisse übernommen.')
    else toast.success('Raster übernommen.')
  } catch (err) {
    error.value = err?.message || 'Vorschlag konnte nicht übernommen werden.'
    toast.error(error.value)
  } finally {
    acting.value = ''
  }
}

async function dismissProposal() {
  const id = props.mppt?.id
  if (!id || busy.value) return
  acting.value = 'dismiss'
  error.value = ''
  try {
    const response = await api.post(
      `shading/detect/${encodeURIComponent(id)}/dismiss`,
      undefined,
      { timeout: 15000 },
    )
    if (response?.mppts) {
      detection.value = response
    } else if (detection.value) {
      detection.value = {
        ...detection.value,
        mppts: {
          ...(detection.value.mppts || {}),
          [id]: {
            ...(detection.value.mppts?.[id] || {}),
            dismissed: true,
          },
        },
      }
    }
    toast.info('Vorschlag verworfen – bis sich etwas ändert.')
  } catch (err) {
    error.value = err?.message || 'Vorschlag konnte nicht verworfen werden.'
    toast.error(error.value)
  } finally {
    acting.value = ''
  }
}

watch(
  () => props.open,
  (open) => {
    if (open) loadDetect()
  },
  { immediate: true },
)

watch(
  () => props.mppt?.id,
  () => {
    error.value = ''
  },
)
</script>

<template>
  <section class="rounded-xl border border-line p-4">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <h3 class="text-sm font-semibold text-ink">Aus Messdaten erkannt</h3>
          <span
            v-if="isOk && !entry.dismissed && entry.is_new"
            class="badge-green"
          >Neu</span>
          <span v-if="lastRunLabel" class="text-[10.5px] text-faint">Stand {{ lastRunLabel }}</span>
        </div>
        <p class="help mt-0.5">
          SolarSicht wertet klare Tage dieses MPPT aus. Übernommen wird nur, was du bestätigst.
        </p>
      </div>
      <button
        type="button"
        class="btn-secondary btn-xs shrink-0"
        :disabled="!canRun"
        @click="runDetect"
      >
        <AppIcon :name="running ? 'refresh' : 'sun'" :size="13" :class="running ? 'animate-spin' : ''" />
        {{ running ? 'Werte aus…' : 'Jetzt auswerten' }}
      </button>
    </div>

    <div
      v-if="loading && !entry"
      class="mt-4 rounded-lg border border-dashed border-line px-3 py-6 text-center text-xs text-faint"
    >
      Auswertung wird geladen …
    </div>

    <div
      v-else-if="error && !entry"
      class="mt-4 rounded-lg border border-red-200 bg-red-50/70 px-3.5 py-3 text-[11.5px] text-red-700 dark:border-red-900/60 dark:bg-red-950/25 dark:text-red-300"
    >
      <p>{{ error }}</p>
      <button type="button" class="btn-secondary btn-xs mt-2" :disabled="busy" @click="loadDetect">
        Erneut laden
      </button>
    </div>

    <div
      v-else-if="!entry"
      class="mt-4 rounded-lg border border-dashed border-line px-3 py-6 text-center text-xs text-faint"
    >
      Für diesen MPPT liegt noch keine Auswertung vor. „Jetzt auswerten“ startet sie.
    </div>

    <template v-else>
      <div
        v-if="!isOk"
        class="mt-4 rounded-lg border px-3.5 py-3"
        :class="statusInfo.key === 'keine_quelle'
          ? 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-200'
          : 'border-line bg-raised/50 text-muted'"
      >
        <p class="text-xs font-semibold">{{ statusInfo.title }}</p>
        <p class="mt-1 text-[11.5px] leading-relaxed">{{ statusInfo.message }}</p>
        <p v-if="statusInfo.hint" class="mt-1 text-[11px] leading-relaxed opacity-80">{{ statusInfo.hint }}</p>
      </div>

      <template v-else>
        <div
          v-if="entry.dismissed"
          class="mt-4 rounded-lg border border-dashed border-line px-3.5 py-4 text-[11.5px] leading-relaxed text-muted"
        >
          Vorschlag ausgeblendet. SolarSicht meldet sich wieder, sobald sich an den Messdaten etwas ändert.
        </div>

        <template v-else>
          <div class="mt-4 rounded-lg border border-line bg-raised/40 p-2 sm:p-3">
            <div class="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
              <p class="text-[11px] font-semibold text-muted">Himmelskarte</p>
              <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-faint">
                <span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-accent-500/60" />frei</span>
                <span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-amber-500/80" />Teilschatten</span>
                <span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-slate-600/80" />verdeckt</span>
                <span class="inline-flex items-center gap-1"><span class="h-0.5 w-3.5 bg-slate-400" />gespeichert</span>
                <span class="inline-flex items-center gap-1"><span class="h-0.5 w-3.5 border-t-2 border-dashed border-orange-500" />Vorschlag</span>
              </div>
            </div>

            <div class="overflow-x-auto">
              <svg
                :viewBox="`0 0 ${SHADING_CHART.width} ${SHADING_CHART.height}`"
                class="h-auto w-full min-w-[520px] text-muted"
                role="img"
                aria-label="Himmelskarte der erkannten Verschattung"
              >
                <defs>
                  <clipPath :id="clipId">
                    <rect
                      :x="SHADING_CHART.left"
                      :y="SHADING_CHART.top"
                      :width="PLOT_WIDTH"
                      :height="PLOT_HEIGHT"
                    />
                  </clipPath>
                </defs>

                <rect
                  :x="SHADING_CHART.left"
                  :y="SHADING_CHART.top"
                  :width="PLOT_WIDTH"
                  :height="PLOT_HEIGHT"
                  rx="4"
                  style="fill: rgb(var(--c-card))"
                />

                <!-- Gitter -->
                <g style="stroke: rgb(var(--c-line)); stroke-width: 0.7">
                  <line
                    v-for="el in EL_TICKS"
                    :key="`grid-el-${el}`"
                    :x1="SHADING_CHART.left"
                    :x2="SHADING_CHART.width - SHADING_CHART.right"
                    :y1="elevationToSvgY(el)"
                    :y2="elevationToSvgY(el)"
                  />
                  <line
                    v-for="az in AZ_TICKS"
                    :key="`grid-az-${az}`"
                    :x1="azimuthToSvgX(az)"
                    :x2="azimuthToSvgX(az)"
                    :y1="SHADING_CHART.top"
                    :y2="SHADING_CHART.height - SHADING_CHART.bottom"
                  />
                </g>

                <g :clip-path="`url(#${clipId})`">
                  <rect
                    v-for="cell in cellRects"
                    :key="cell.key"
                    :x="cell.x"
                    :y="cell.y"
                    :width="cell.width"
                    :height="cell.height"
                    :fill="cell.fill"
                    :fill-opacity="cell.opacity"
                  >
                    <title>{{ cell.az }}° / {{ cell.el }}°: {{ Math.round(cell.t * 100) }} % frei · {{ cell.n }} Tage</title>
                  </rect>

                  <polyline
                    :points="summerPolyline"
                    fill="none"
                    stroke="#f59e0b"
                    stroke-width="1.4"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />
                  <polyline
                    :points="winterPolyline"
                    fill="none"
                    stroke="#38bdf8"
                    stroke-width="1.4"
                    stroke-linecap="round"
                    stroke-linejoin="round"
                  />

                  <line
                    v-for="(segment, index) in savedSegments"
                    :key="`saved-${index}`"
                    :x1="segment.x1"
                    :x2="segment.x2"
                    :y1="segment.y"
                    :y2="segment.y"
                    stroke="#94a3b8"
                    stroke-width="1.8"
                  />
                  <line
                    v-for="(segment, index) in proposalSegments"
                    :key="`proposal-${index}`"
                    :x1="segment.x1"
                    :x2="segment.x2"
                    :y1="segment.y"
                    :y2="segment.y"
                    stroke="#f97316"
                    stroke-width="1.8"
                    stroke-dasharray="5 4"
                  />
                </g>

                <!-- Achsenbeschriftung -->
                <g fill="currentColor" font-size="10">
                  <text
                    v-for="az in AZ_TICKS"
                    :key="`label-az-${az}`"
                    :x="azimuthToSvgX(az)"
                    :y="SHADING_CHART.height - 14"
                    text-anchor="middle"
                  >{{ azTickLabel(az) }}</text>
                  <text
                    v-for="el in EL_TICKS"
                    :key="`label-el-${el}`"
                    :x="SHADING_CHART.left - 7"
                    :y="elevationToSvgY(el) + 3.5"
                    text-anchor="end"
                  >{{ el }}°</text>
                  <text
                    :x="SHADING_CHART.left"
                    :y="SHADING_CHART.height - 2"
                  >Azimut · 90° O · 180° S · 270° W</text>
                </g>
              </svg>
            </div>
          </div>

          <div class="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
            <div class="min-w-0">
              <p class="text-xs font-semibold text-ink">{{ clearDaysSummary(entry.clear_days) }}</p>
              <p v-if="entry.clear_days.length" class="mt-0.5 break-words text-[10.5px] leading-relaxed text-faint">
                Klare Tage: {{ entry.clear_days.join(' · ') }}
              </p>

              <div v-if="entry.obstacles.length" class="mt-3">
                <p class="text-[11px] font-semibold text-muted">Vorgeschlagene Hindernisse</p>
                <ul class="mt-1 space-y-1">
                  <li
                    v-for="(obstacle, index) in entry.obstacles"
                    :key="`${obstacle.az_from}-${obstacle.az_to}-${index}`"
                    class="flex items-start gap-2 text-[11.5px] leading-relaxed text-ink"
                  >
                    <span class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-orange-500" />
                    <span>{{ formatObstacleLabel(obstacle) }}</span>
                  </li>
                </ul>
              </div>
              <p v-else class="mt-3 text-[11px] text-faint">Keine Hindernisse vorgeschlagen.</p>
            </div>

            <div class="min-w-0">
              <template v-if="gridTable.rows.length">
                <p class="mb-1 text-[11px] font-semibold text-muted">Teilverschattung (%) nach Monat und Stunde</p>
                <div class="overflow-x-auto">
                  <table class="w-full border-collapse text-center text-[10.5px]">
                    <thead>
                      <tr>
                        <th class="border-b border-line px-1.5 py-1 text-left font-semibold text-faint">Monat</th>
                        <th
                          v-for="hour in gridTable.hours"
                          :key="`hour-${hour}`"
                          class="border-b border-line px-1.5 py-1 font-semibold tabular-nums text-faint"
                        >{{ hour }}</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="row in gridTable.rows" :key="`month-${row.month}`">
                        <th class="border-b border-line/70 px-1.5 py-1 text-left font-medium text-muted">{{ row.label }}</th>
                        <td
                          v-for="hour in gridTable.hours"
                          :key="`cell-${row.month}-${hour}`"
                          class="border-b border-line/70 px-1.5 py-1 tabular-nums text-ink"
                          :title="row.values[hour] !== undefined ? `${row.label}, ${hour}–${hour + 1} Uhr: ${row.values[hour]} %` : ''"
                        >{{ row.values[hour] ?? '–' }}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </template>
              <p v-else class="text-[11px] text-faint">Kein Verschattungsraster vorgeschlagen.</p>
            </div>
          </div>

          <div
            v-if="entry.loss_hint"
            class="mt-3 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 text-[11.5px] leading-relaxed text-amber-800 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-200"
          >
            <AppIcon name="alert" :size="14" class="mt-0.5 shrink-0" />
            <p>{{ entry.loss_hint.text }}</p>
          </div>

          <div class="mt-4 flex flex-wrap items-center gap-2">
            <button
              type="button"
              class="btn-primary btn-xs"
              :disabled="!canApply"
              @click="applyProposal('both')"
            >
              <AppIcon v-if="acting === 'both'" name="refresh" :size="13" class="animate-spin" />
              Beides übernehmen
            </button>
            <button
              type="button"
              class="btn-secondary btn-xs"
              :disabled="!canApply"
              @click="applyProposal('obstacles')"
            >
              <AppIcon v-if="acting === 'obstacles'" name="refresh" :size="13" class="animate-spin" />
              Hindernisse übernehmen
            </button>
            <button
              type="button"
              class="btn-secondary btn-xs"
              :disabled="!canApply"
              @click="applyProposal('grid')"
            >
              <AppIcon v-if="acting === 'grid'" name="refresh" :size="13" class="animate-spin" />
              Raster übernehmen
            </button>
            <button
              type="button"
              class="btn-ghost btn-xs text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30"
              :disabled="busy"
              @click="dismissProposal"
            >
              Verwerfen
            </button>
            <span v-if="!entry.is_new" class="text-[10.5px] text-faint">
              Entspricht der gespeicherten Konfiguration.
            </span>
          </div>
        </template>
      </template>

      <p v-if="error" class="mt-2 text-[11px] font-medium text-red-600 dark:text-red-400">{{ error }}</p>
    </template>
  </section>
</template>

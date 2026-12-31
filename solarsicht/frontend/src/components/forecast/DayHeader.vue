<script setup>
import { computed, ref } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { useSiteStore } from '@/stores/site'
import { toast } from '@/lib/toast'
import {
  addDays,
  formatDateShort,
  nf,
  relativeDayLabel,
  todayKey,
} from '@/lib/utils'

const props = defineProps({
  date: { type: String, required: true },
  daily: { type: Object, default: null },
  values: { type: Array, default: () => [] },
  albedoMinTilt: { type: Number, default: 60 },
})

const { state, refreshForecast, downloadDay } = useSiteStore()
const downloading = ref(false)

const energy = computed(() => Number(props.daily?.pv_energy_kwh || 0))
const clearEnergy = computed(() => Number(props.daily?.pv_energy_kwh_clearsky || 0))
const percentClear = computed(() => (clearEnergy.value > 0 ? (energy.value / clearEnergy.value) * 100 : 0))
const peak = computed(() => Math.max(0, ...props.values.map((v) => Number(v.pv_power) || 0)) / 1000)
const actual = computed(() => (props.daily?.actual_kwh === null || props.daily?.actual_kwh === undefined
  ? null
  : Number(props.daily.actual_kwh)))

const dayType = computed(() => {
  const today = todayKey()
  if (props.date === today) return 'live'
  if (props.date < today) return 'archive'
  return 'forecast'
})
const typeLabel = computed(() => ({
  live: 'Live-Prognose',
  archive: 'Archivierte Prognose',
  forecast: 'Vorhersage',
})[dayType.value])

const label = computed(() => {
  const relative = relativeDayLabel(props.date)
  return `${relative.toUpperCase()}, ${formatDateShort(props.date).toUpperCase()}`
})

const actualLabel = computed(() => (props.date === todayKey() ? 'Ist bisher' : 'Ist'))

async function refresh() {
  await refreshForecast()
}

async function download() {
  if (downloading.value) return
  downloading.value = true
  try {
    await downloadDay(props.date)
  } catch (error) {
    toast.error(error.message || 'Download fehlgeschlagen.')
  } finally {
    downloading.value = false
  }
}
</script>

<template>
  <section class="card overflow-hidden">
    <div class="relative p-5 sm:p-6">
      <div class="pointer-events-none absolute inset-x-0 top-0 h-28 bg-gradient-to-br from-accent-50/80 via-transparent to-transparent dark:from-accent-900/15" />
      <div class="relative flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <p class="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-accent-700 dark:text-accent-300">{{ label }}</p>
            <span class="badge-neutral">{{ typeLabel }}</span>
            <span v-if="date === addDays(todayKey(), 1)" class="badge-green">Morgen</span>
            <span
              v-if="daily?.fog_likely"
              class="badge border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-800/60 dark:bg-sky-950/30 dark:text-sky-300"
              :title="`Hochnebel wahrscheinlich – etwa ${Math.round(Number(daily.fog_share_pct || 0))} % der Tagesstunden. Die Prognose ist bereits reduziert.`"
            >
              <AppIcon name="cloud" :size="11" class="mr-1" />
              Hochnebel
            </span>
            <span
              v-if="daily?.bias_factor != null"
              class="badge border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-800/60 dark:bg-violet-950/30 dark:text-violet-300"
              :title="`Aus eigenen Messwerten korrigiert (Wetterlage ${daily.weather_class || '–'}): Faktor ${nf(daily.bias_factor, 2)}, unkorrigiert ${nf(daily.pv_energy_kwh_raw, 1)} kWh`"
            >
              korrigiert ×{{ nf(daily.bias_factor, 2) }}
            </span>
            <span
              v-if="daily?.albedo_snow"
              class="badge border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-300"
              :title="`Bodenreflexion durch Schnee erhöht (Albedo ${nf(daily.albedo_mean, 1)}) – gilt für steile Flächen und Fassaden ab ${nf(albedoMinTilt, 0)}°`"
            >
              <AppIcon name="snow" :size="11" class="mr-1" />
              Schnee-Albedo
            </span>
          </div>
          <div class="mt-2 flex flex-wrap items-end gap-x-3 gap-y-1">
            <span class="text-[46px] font-semibold leading-none tracking-[-0.045em] tabular-nums text-ink sm:text-[56px]">{{ nf(energy, 1) }}</span>
            <span class="pb-1.5 text-lg font-medium text-muted">kWh</span>
          </div>
          <div class="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11.5px] text-muted">
            <span class="flex items-center gap-1.5">
              <span class="h-1.5 w-1.5 rounded-full bg-accent-500" />
              Ertragsprognose für den gewählten Tag
            </span>
            <span v-if="daily?.bias_factor != null && daily?.pv_energy_kwh_raw != null" class="flex items-center gap-1.5">
              <span class="h-1.5 w-1.5 rounded-full bg-violet-400" />
              unkorrigiert: {{ nf(daily.pv_energy_kwh_raw, 1) }} kWh
            </span>
            <span v-if="actual !== null" class="flex items-center gap-1.5 font-medium text-ink">
              <span class="h-1.5 w-1.5 rounded-full bg-slate-500" />
              {{ actualLabel }}: {{ nf(actual, 1) }} kWh
            </span>
          </div>
        </div>

        <div class="flex flex-col items-stretch gap-3 sm:flex-row sm:items-start">
          <div class="grid grid-cols-2 gap-2 sm:w-[260px]">
            <div class="rounded-xl border border-line bg-card/80 p-3 backdrop-blur">
              <p class="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-faint">Spitze</p>
              <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ nf(peak, 1) }} <span class="text-[10.5px] font-medium text-muted">kW</span></p>
            </div>
            <div class="rounded-xl border border-line bg-card/80 p-3 backdrop-blur">
              <p class="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-faint">Wolkenlos</p>
              <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ nf(percentClear, 0) }} <span class="text-[10.5px] font-medium text-muted">%</span></p>
            </div>
          </div>
          <div class="flex gap-2">
            <button type="button" class="btn-secondary btn-sm flex-1 sm:flex-none" :disabled="state.forecastLoading" @click="refresh">
              <AppIcon :name="state.forecastLoading ? 'refresh' : 'refresh'" :size="14" :class="state.forecastLoading ? 'animate-spin' : ''" />
              {{ state.forecastLoading ? 'Lädt…' : 'Aktualisieren' }}
            </button>
            <button type="button" class="btn-primary btn-sm flex-1 sm:flex-none" :disabled="downloading" @click="download">
              <AppIcon :name="downloading ? 'refresh' : 'download'" :size="14" :class="downloading ? 'animate-spin' : ''" />
              Download
            </button>
          </div>
        </div>
      </div>
    </div>

    <div class="grid grid-cols-3 border-t border-line/70 bg-raised/30 text-center">
      <div class="border-r border-line/70 px-2 py-2.5">
        <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Klarhimmel</p>
        <p class="mt-0.5 text-[12px] font-semibold tabular-nums text-muted">{{ nf(clearEnergy, 1) }} kWh</p>
      </div>
      <div class="border-r border-line/70 px-2 py-2.5">
        <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Variabilität</p>
        <p class="mt-0.5 text-[12px] font-semibold tabular-nums text-muted">
          {{ nf(daily?.pv_energy_kwh_min, 1) }}–{{ nf(daily?.pv_energy_kwh_max, 1) }} kWh
        </p>
      </div>
      <div class="px-2 py-2.5">
        <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Temperatur</p>
        <p class="mt-0.5 text-[12px] font-semibold tabular-nums text-muted">
          {{ nf(daily?.temp_max, 0) }}° / {{ nf(daily?.temp_min, 0) }}°
        </p>
      </div>
    </div>
  </section>
</template>

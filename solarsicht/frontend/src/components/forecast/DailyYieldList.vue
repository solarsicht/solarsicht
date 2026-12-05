<script setup>
import { computed } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import WeatherIcon from '@/components/WeatherIcon.vue'
import { nf, todayKey, formatWeekday, formatDateShort } from '@/lib/utils'

const props = defineProps({
  days: { type: Array, default: () => [] },
  selected: { type: String, default: '' },
  albedoMinTilt: { type: Number, default: 60 },
})
const emit = defineEmits(['select'])

function percent(day) {
  if (!day.pv_energy_kwh_clearsky) return 0
  return (day.pv_energy_kwh / day.pv_energy_kwh_clearsky) * 100
}

const maxEnergy = computed(() => Math.max(1, ...props.days.map((day) => Number(day.pv_energy_kwh) || 0)))

function fogLabel(day) {
  const share = Math.round(Number(day.fog_share_pct || 0))
  return `Hochnebel wahrscheinlich – etwa ${share} % der Tagesstunden betroffen. Die Prognose ist bereits reduziert.`
}

function albedoLabel(day) {
  return `Bodenreflexion durch Schnee erhöht (Albedo ${nf(day.albedo_mean, 1)}) – gilt für steile Flächen und Fassaden ab ${nf(props.albedoMinTilt, 0)}°`
}
</script>

<template>
  <section class="card overflow-hidden">
    <div class="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
      <div>
        <h2 class="text-[13px] font-semibold text-ink">15-Tagesertrag</h2>
        <p class="text-[10.5px] text-faint">kWh und Anteil am wolkenlosen Himmel</p>
      </div>
      <span class="hidden text-[10px] font-medium uppercase tracking-wide text-faint sm:block">Tag · Ertrag</span>
    </div>
    <div class="divide-y divide-line/60">
      <button
        v-for="day in days"
        :key="day.date"
        type="button"
        class="grid w-full grid-cols-[auto_auto_1fr_auto] items-center gap-2.5 px-3 py-[9px] text-left transition hover:bg-raised/50 sm:grid-cols-[auto_auto_1fr_58px_48px_72px] sm:px-4"
        :class="[
          day.date === selected ? 'bg-accent-50/45 dark:bg-accent-900/10' : '',
          day.date === todayKey() ? 'border-l-2 border-l-accent-500' : 'border-l-2 border-l-transparent',
        ]"
        @click="emit('select', day.date)"
      >
        <WeatherIcon :code="day.weather_code" :size="24" />
        <span class="min-w-0">
          <span class="flex items-center gap-1.5">
            <span class="text-[11.5px] font-semibold text-ink">{{ formatWeekday(day.date) }}</span>
            <span class="text-[10.5px] tabular-nums text-faint">{{ formatDateShort(day.date) }}</span>
            <span
              v-if="day.albedo_snow"
              class="text-amber-600 dark:text-amber-300"
              :title="albedoLabel(day)"
              :aria-label="albedoLabel(day)"
            >
              <AppIcon name="snow" :size="12" />
            </span>
            <span
              v-if="day.fog_likely"
              class="text-sky-600 dark:text-sky-300"
              :title="fogLabel(day)"
              :aria-label="fogLabel(day)"
            >
              <AppIcon name="cloud" :size="12" />
            </span>
          </span>
          <span v-if="day.date === todayKey()" class="text-[8.5px] font-bold uppercase tracking-wide text-accent-700 dark:text-accent-300">Heute</span>
        </span>
        <span class="flex items-center gap-2">
          <span class="h-1.5 flex-1 overflow-hidden rounded-full bg-accent-100 dark:bg-accent-900/35">
            <span
              class="block h-full rounded-full bg-accent-500 transition-all duration-500"
              :class="day.date === selected ? 'bg-accent-600' : ''"
              :style="{ width: `${Math.max(2, (Number(day.pv_energy_kwh) / maxEnergy) * 100)}%` }"
            />
          </span>
        </span>
        <span class="text-right text-[12px] font-semibold tabular-nums text-ink">{{ nf(day.pv_energy_kwh, 1) }}<span class="ml-0.5 text-[9px] font-medium text-faint">kWh</span></span>
        <span class="hidden text-right text-[10.5px] tabular-nums text-muted sm:block">{{ nf(percent(day), 0) }} %</span>
        <span class="hidden text-right text-[10.5px] tabular-nums text-faint sm:block">
          <template v-if="day.actual_kwh !== null && day.actual_kwh !== undefined">
            Ist {{ nf(day.actual_kwh, 1) }}
          </template>
          <template v-else>–</template>
        </span>
      </button>
    </div>
  </section>
</template>

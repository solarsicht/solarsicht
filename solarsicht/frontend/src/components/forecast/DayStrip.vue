<script setup>
import { nextTick, ref, watch } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import WeatherIcon from '@/components/WeatherIcon.vue'
import {
  formatDateShort,
  formatWeekday,
  nf,
  todayKey,
} from '@/lib/utils'

const props = defineProps({
  days: { type: Array, default: () => [] },
  selected: { type: String, default: '' },
})
const emit = defineEmits(['select'])
const activeButton = ref(null)

watch(
  () => props.selected,
  async () => {
    await nextTick()
    activeButton.value?.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' })
  },
  { immediate: true },
)

function select(date) {
  emit('select', date)
}

function setActive(el) {
  activeButton.value = el
}

function isDarkCard(day) {
  return props.selected === day.date
}

function fogLabel(day) {
  const share = Math.round(Number(day.fog_share_pct || 0))
  return `Hochnebel wahrscheinlich – etwa ${share} % der Tagesstunden betroffen. Die Prognose ist bereits reduziert.`
}
</script>

<template>
  <section class="card overflow-hidden">
    <div class="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
      <div>
        <h2 class="text-[13px] font-semibold text-ink">15 Tage</h2>
        <p class="text-[10.5px] text-faint">7 Tage Archiv · heute · 7 Tage Vorhersage</p>
      </div>
      <div class="flex items-center gap-2 text-[10px] text-faint">
        <span class="flex items-center gap-1"><span class="h-1.5 w-1.5 rounded-full bg-accent-500" /> Heute</span>
        <span class="hidden items-center gap-1 sm:flex"><span class="h-1.5 w-1.5 rounded-full bg-slate-400" /> Auswahl</span>
      </div>
    </div>
    <div class="overflow-x-auto px-3 py-3">
      <div class="flex min-w-max gap-2">
        <button
          v-for="day in days"
          :key="day.date"
          :ref="(el) => { if (isDarkCard(day)) setActive(el) }"
          type="button"
          class="group relative flex w-[94px] shrink-0 flex-col items-center rounded-xl border px-2 pb-2.5 pt-2 text-center transition"
          :class="isDarkCard(day)
            ? 'border-transparent bg-[#14251c] text-white shadow-md dark:bg-[#1c3a2a]'
            : 'border-line bg-raised/30 text-ink hover:-translate-y-0.5 hover:border-accent-300 hover:bg-card hover:shadow-sm dark:hover:border-accent-700'"
          :aria-pressed="isDarkCard(day)"
          :aria-label="`${formatWeekday(day.date, true)}, ${formatDateShort(day.date)} auswählen`"
          @click="select(day.date)"
        >
          <span
            v-if="day.date === todayKey()"
            class="absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full"
            :class="isDarkCard(day) ? 'bg-accent-400' : 'bg-accent-500'"
          />
          <span
            v-if="day.fog_likely"
            class="absolute left-1.5 top-1.5"
            :class="isDarkCard(day) ? 'text-sky-200' : 'text-sky-600 dark:text-sky-300'"
            :title="fogLabel(day)"
            :aria-label="fogLabel(day)"
          >
            <AppIcon name="cloud" :size="12" />
          </span>
          <span
            class="text-[9.5px] font-semibold uppercase tracking-[0.08em]"
            :class="isDarkCard(day) ? 'text-white/65' : 'text-faint'"
          >
            {{ formatWeekday(day.date, false) }}
          </span>
          <span class="mt-0.5 text-[11.5px] font-semibold" :class="isDarkCard(day) ? 'text-white' : 'text-ink'">
            {{ formatDateShort(day.date) }}
          </span>
          <WeatherIcon :code="day.weather_code" :size="30" class="my-1.5" />
          <span class="text-[15px] font-semibold leading-none tabular-nums" :class="isDarkCard(day) ? 'text-white' : 'text-ink'">
            {{ nf(day.pv_energy_kwh, 1) }}
          </span>
          <span class="mt-0.5 text-[8.5px] font-medium uppercase tracking-wide" :class="isDarkCard(day) ? 'text-white/55' : 'text-faint'">kWh</span>
          <span class="mt-1.5 flex items-center gap-1 text-[9.5px] font-medium tabular-nums">
            <span :class="isDarkCard(day) ? 'text-amber-200' : 'text-amber-600 dark:text-amber-400'">{{ nf(day.temp_max, 0) }}°</span>
            <span :class="isDarkCard(day) ? 'text-white/35' : 'text-faint'">/</span>
            <span :class="isDarkCard(day) ? 'text-sky-200' : 'text-sky-600 dark:text-sky-400'">{{ nf(day.temp_min, 0) }}°</span>
          </span>
        </button>
      </div>
    </div>
  </section>
</template>

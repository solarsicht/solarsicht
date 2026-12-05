<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import WeatherIcon from '@/components/WeatherIcon.vue'
import { dateFromTimestamp, nf, timeFromTimestamp, todayKey } from '@/lib/utils'
import { isNightHour } from '@/lib/weather'

const props = defineProps({
  date: { type: String, required: true },
  values: { type: Array, default: () => [] },
})

const nowHour = new Date().getHours()

const hourly = computed(() => {
  const items = []
  for (let hour = 0; hour < 24; hour += 1) {
    const slots = props.values.filter((value) => {
      if (dateFromTimestamp(value.timestamp) !== props.date) return false
      return Number(timeFromTimestamp(value.timestamp).slice(0, 2)) === hour
    })
    if (!slots.length) continue
    const average = (key) => slots.reduce((sum, value) => sum + (Number(value[key]) || 0), 0) / slots.length
    const weatherCode = slots[Math.floor(slots.length / 2)]?.weather_code ?? 3
    items.push({
      hour,
      label: `${String(hour).padStart(2, '0')}:00`,
      power: average('pv_power') / 1000,
      temp: average('temp'),
      code: weatherCode,
      night: isNightHour(hour),
    })
  }
  return items
})

const maxPower = computed(() => Math.max(1, ...hourly.value.map((item) => item.power)))
const isToday = computed(() => props.date === todayKey())
const currentTile = ref(null)

onMounted(async () => {
  await nextTick()
  if (isToday.value) currentTile.value?.scrollIntoView({ inline: 'center', block: 'nearest', behavior: 'smooth' })
})

function isNow(item) {
  return isToday.value && item.hour === nowHour
}
</script>

<template>
  <section class="card overflow-hidden">
    <div class="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
      <div>
        <h2 class="text-[13px] font-semibold text-ink">Stündlich</h2>
        <p class="text-[10.5px] text-faint">Durchschnittliche Leistung je Stunde</p>
      </div>
      <span v-if="isToday" class="flex items-center gap-1.5 text-[10px] font-medium text-accent-700 dark:text-accent-300">
        <span class="h-1.5 w-1.5 rounded-full bg-accent-500" />
        Jetzt grün markiert
      </span>
    </div>
    <div class="overflow-x-auto px-3 py-3">
      <div class="flex min-w-max gap-1.5">
        <div
          v-for="item in hourly"
          :key="item.hour"
          :ref="(el) => { if (isNow(item)) currentTile = el }"
          class="flex w-[66px] shrink-0 flex-col items-center rounded-xl border px-1.5 py-2.5 transition"
          :class="isNow(item)
            ? 'border-accent-500 bg-accent-50/70 ring-2 ring-accent-500/20 dark:bg-accent-900/25'
            : 'border-line/70 bg-raised/30'"
        >
          <span class="text-[10px] font-semibold tabular-nums text-muted">{{ item.label }}</span>
          <WeatherIcon :code="item.code" :night="item.night" :size="24" class="my-1.5" />
          <span class="text-[10px] font-medium tabular-nums text-faint">{{ nf(item.temp, 1) }} °C</span>
          <span class="mt-1 text-[12.5px] font-semibold tabular-nums text-ink">{{ nf(item.power, 1) }}</span>
          <span class="text-[8px] font-medium uppercase tracking-wide text-faint">kW</span>
          <div class="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-line/80">
            <div
              class="h-full rounded-full transition-all duration-500"
              :class="isNow(item) ? 'bg-accent-500' : 'bg-accent-400/70'"
              :style="{ width: `${Math.max(2, (item.power / maxPower) * 100)}%` }"
            />
          </div>
          <span
            v-if="isNow(item)"
            class="mt-1.5 rounded-full bg-accent-600 px-1.5 py-0.5 text-[8px] font-bold uppercase tracking-wide text-white"
          >Jetzt</span>
          <span v-else class="mt-1.5 h-[15px]" />
        </div>
      </div>
    </div>
  </section>
</template>

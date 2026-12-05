<script setup>
import { computed, onMounted, onUnmounted, watch } from 'vue'
import DayHeader from '@/components/forecast/DayHeader.vue'
import DayStrip from '@/components/forecast/DayStrip.vue'
import HintBanner from '@/components/forecast/HintBanner.vue'
import PowerChart from '@/components/forecast/PowerChart.vue'
import HourlyStrip from '@/components/forecast/HourlyStrip.vue'
import DailyYieldList from '@/components/forecast/DailyYieldList.vue'
import WeatherCharts from '@/components/forecast/WeatherCharts.vue'
import ShorttermTile from '@/components/forecast/ShorttermTile.vue'
import { useSiteStore } from '@/stores/site'
import { todayKey } from '@/lib/utils'

const emit = defineEmits(['open-snow', 'reset-snow'])
const { state, selectedDay, selectDate, loadShortterm } = useSiteStore()

const forecast = computed(() => state.forecast)
const site = computed(() => state.site)
const date = computed(() => state.selectedDate)
const daily = computed(() => selectedDay.value.daily)
const values = computed(() => selectedDay.value.values)
const days = computed(() => forecast.value?.daily || [])
const targetDaily = computed(() => days.value.find((d) => d.date === date.value) || daily.value)
const isToday = computed(() => date.value === todayKey())

// Die 5-Minuten-Aktualisierung läuft im Backend; die Kachel fragt sie nur ab,
// solange die Heute-Ansicht sichtbar ist.  So bleibt eine Entscheidung für
// Wallbox/Heizstab aktuell, ohne die große Prognose neu zu rechnen.
let shorttermTimer = null

function stopShorttermPolling() {
  if (shorttermTimer !== null) {
    clearInterval(shorttermTimer)
    shorttermTimer = null
  }
}

function startShorttermPolling() {
  stopShorttermPolling()
  if (!isToday.value || state.usingMock || !forecast.value) return
  loadShortterm()
  shorttermTimer = setInterval(() => {
    if (isToday.value) loadShortterm()
  }, 5 * 60 * 1000)
}

onMounted(startShorttermPolling)
onUnmounted(stopShorttermPolling)
watch([isToday, () => state.usingMock], startShorttermPolling)
</script>

<template>
  <div v-if="forecast && site" class="space-y-3.5">
    <DayHeader
      :date="date"
      :daily="daily"
      :values="values"
      :albedo-min-tilt="Number(site.model?.snow_albedo_min_tilt ?? 60)"
    />

    <ShorttermTile
      v-if="isToday && forecast.shortterm"
      :shortterm="forecast.shortterm"
    />

    <HintBanner
      :hints="forecast.hints"
      :manual-snow-hints="forecast.manual_snow_hints"
      :date="date"
      :site="site"
      @open-snow="(mpptId) => emit('open-snow', mpptId)"
      @reset-snow="(mpptId) => emit('reset-snow', mpptId)"
    />

    <DayStrip
      :days="days"
      :selected="date"
      @select="selectDate"
    />

    <PowerChart
      :site="site"
      :forecast="forecast"
      :date="date"
    />

    <HourlyStrip :date="date" :values="values" />

    <DailyYieldList
      :days="days"
      :selected="date"
      :albedo-min-tilt="Number(site.model?.snow_albedo_min_tilt ?? 60)"
      @select="selectDate"
    />

    <WeatherCharts
      :date="date"
      :values="values"
      :weather-code="targetDaily?.weather_code ?? 3"
    />

    <p class="px-1 pt-1 text-center text-[10px] leading-relaxed text-faint">
      Prognose ohne automatische Kalibrierung. Abweichungen zu Ist-Werten bleiben sichtbar – das ist gewollt.
    </p>
  </div>
  <div v-else class="card flex h-64 items-center justify-center text-sm text-faint">
    Prognosedaten werden geladen…
  </div>
</template>

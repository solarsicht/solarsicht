<script setup>
import { computed } from 'vue'
import BaseChart from '@/components/BaseChart.vue'
import WeatherIcon from '@/components/WeatherIcon.vue'
import { useDarkMode } from '@/composables/useDarkMode'
import { nf, timeFromTimestamp } from '@/lib/utils'
import { weatherLabel } from '@/lib/weather'

const props = defineProps({
  date: { type: String, required: true },
  values: { type: Array, default: () => [] },
  weatherCode: { type: [Number, String], default: 3 },
})

const { chartColors } = useDarkMode()

const labels = computed(() => props.values.map((value) => timeFromTimestamp(value.timestamp)))
const seriesData = (key) => props.values.map((value) => Number(value[key]) || 0)

const summary = computed(() => {
  const temp = seriesData('temp')
  const humidity = seriesData('relative_humidity')
  const precipitation = seriesData('precipitation_mm')
  const wind = seriesData('wind_speed')
  const snow = seriesData('snow_water_equivalent')
  const snowfall = seriesData('snowfall_cm')
  return {
    tempMin: temp.length ? Math.min(...temp) : 0,
    tempMax: temp.length ? Math.max(...temp) : 0,
    humidityAvg: humidity.length ? humidity.reduce((a, b) => a + b, 0) / humidity.length : 0,
    precipitationSum: precipitation.reduce((a, b) => a + b, 0),
    windMax: wind.length ? Math.max(...wind) : 0,
    snowMax: snow.length ? Math.max(...snow) : 0,
    snowfallSum: snowfall.reduce((a, b) => a + b, 0),
  }
})

function baseOption(color, unit, type = 'line', formatter = (v) => nf(v, 1)) {
  const c = chartColors.value
  return {
    animationDuration: 400,
    grid: { left: 35, right: 12, top: 12, bottom: 24 },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: c.tooltipBg,
      borderColor: c.split,
      textStyle: { color: c.tooltipText, fontSize: 10.5, fontFamily: 'Outfit' },
      axisPointer: { type: 'line', lineStyle: { color, opacity: 0.4 } },
      valueFormatter: (value) => `${nf(value, 1)} ${unit}`,
    },
    xAxis: {
      type: 'category',
      data: labels.value,
      boundaryGap: type === 'bar',
      axisLine: { lineStyle: { color: c.axis } },
      axisTick: { show: false },
      axisLabel: {
        color: c.text,
        fontSize: 9,
        fontFamily: 'Outfit',
        interval: 24,
        formatter: (value) => String(value).slice(0, 2),
      },
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: c.split } },
      axisLabel: { color: c.text, fontSize: 9, fontFamily: 'Outfit', formatter },
    },
    series: [],
  }
}

const tempOption = computed(() => {
  const c = chartColors.value
  const option = baseOption('#f59e0b', '°C')
  option.series = [{
    name: 'Temperatur',
    type: 'line',
    data: seriesData('temp'),
    smooth: 0.3,
    symbol: 'none',
    lineStyle: { color: '#f59e0b', width: 2 },
    areaStyle: { color: 'rgba(245, 158, 11, 0.10)' },
    markLine: {
      silent: true,
      symbol: 'none',
      label: { show: false },
      lineStyle: { color: c.grey, type: 'dashed', width: 1, opacity: 0.5 },
      data: [{ yAxis: 0 }],
    },
  }]
  return option
})

const humidityOption = computed(() => {
  const c = chartColors.value
  const option = baseOption('#0ea5e9', '%', 'line', (v) => `${nf(v, 0)}%`)
  option.yAxis.min = 0
  option.yAxis.max = 100
  option.series = [{
    name: 'Luftfeuchte',
    type: 'line',
    data: seriesData('relative_humidity'),
    smooth: 0.3,
    symbol: 'none',
    lineStyle: { color: '#0ea5e9', width: 2 },
    areaStyle: { color: 'rgba(14, 165, 233, 0.10)' },
  }]
  return option
})

const precipitationOption = computed(() => {
  const c = chartColors.value
  const option = baseOption('#3b82f6', 'mm', 'bar')
  option.series = [{
    name: 'Niederschlag',
    type: 'bar',
    data: seriesData('precipitation_mm'),
    barMaxWidth: 5,
    itemStyle: { color: '#60a5fa', borderRadius: [2, 2, 0, 0] },
  }]
  return option
})

const windOption = computed(() => {
  const option = baseOption('#14b8a6', 'm/s')
  option.series = [{
    name: 'Wind',
    type: 'line',
    data: seriesData('wind_speed'),
    smooth: 0.32,
    symbol: 'none',
    lineStyle: { color: '#14b8a6', width: 2 },
    areaStyle: { color: 'rgba(20, 184, 166, 0.09)' },
  }]
  return option
})

const snowOption = computed(() => {
  const c = chartColors.value
  const option = baseOption('#8b5cf6', 'mm')
  option.grid = { left: 35, right: 34, top: 12, bottom: 24 }
  option.yAxis = [
    option.yAxis,
    {
      type: 'value',
      name: 'cm',
      nameTextStyle: { color: c.text, fontSize: 8.5 },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { show: false },
      axisLabel: { color: c.text, fontSize: 8.5, fontFamily: 'Outfit' },
    },
  ]
  option.series = [
    {
      name: 'Schneewasseräquivalent',
      type: 'line',
      data: seriesData('snow_water_equivalent'),
      smooth: 0.3,
      symbol: 'none',
      lineStyle: { color: '#8b5cf6', width: 1.8 },
      areaStyle: { color: 'rgba(139, 92, 246, 0.10)' },
    },
    {
      name: 'Schneefall',
      type: 'bar',
      yAxisIndex: 1,
      data: seriesData('snowfall_cm'),
      barMaxWidth: 4,
      itemStyle: { color: '#c4b5fd', borderRadius: [2, 2, 0, 0] },
    },
  ]
  return option
})

function lastValueLabel(value, unit, digits = 1) {
  return `${nf(value, digits)} ${unit}`
}
</script>

<template>
  <section class="card overflow-hidden">
    <div class="flex flex-wrap items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
      <div class="flex items-center gap-3">
        <span class="flex h-10 w-10 items-center justify-center rounded-xl bg-raised">
          <WeatherIcon :code="weatherCode" :size="30" />
        </span>
        <div>
          <h2 class="text-[13px] font-semibold text-ink">Wetter am gewählten Tag</h2>
          <p class="text-[10.5px] text-faint">{{ weatherLabel(weatherCode) }} · 15-Minuten-Werte</p>
        </div>
      </div>
      <div class="flex flex-wrap gap-1.5 text-[9.5px] text-faint">
        <span class="chip">{{ nf(summary.tempMin, 0) }}–{{ nf(summary.tempMax, 0) }} °C</span>
        <span class="chip">{{ nf(summary.windMax, 1) }} m/s max</span>
        <span v-if="summary.snowMax > 0" class="chip">Schnee {{ nf(summary.snowMax, 1) }} mm SWE</span>
      </div>
    </div>

    <div class="grid gap-3 p-3 sm:grid-cols-2 sm:p-4">
      <div class="rounded-xl border border-line/70 bg-raised/20 p-3">
        <div class="mb-1 flex items-center justify-between gap-2">
          <h3 class="text-[11px] font-semibold text-ink">Temperatur</h3>
          <span class="text-[9.5px] tabular-nums text-faint">{{ lastValueLabel(summary.tempMin, '°C', 0) }} – {{ lastValueLabel(summary.tempMax, '°C', 0) }}</span>
        </div>
        <BaseChart :option="tempOption" :height="132" />
      </div>
      <div class="rounded-xl border border-line/70 bg-raised/20 p-3">
        <div class="mb-1 flex items-center justify-between gap-2">
          <h3 class="text-[11px] font-semibold text-ink">Relative Luftfeuchte</h3>
          <span class="text-[9.5px] tabular-nums text-faint">⌀ {{ nf(summary.humidityAvg, 0) }} %</span>
        </div>
        <BaseChart :option="humidityOption" :height="132" />
      </div>
      <div class="rounded-xl border border-line/70 bg-raised/20 p-3">
        <div class="mb-1 flex items-center justify-between gap-2">
          <h3 class="text-[11px] font-semibold text-ink">Niederschlag</h3>
          <span class="text-[9.5px] tabular-nums text-faint">{{ nf(summary.precipitationSum, 1) }} mm</span>
        </div>
        <BaseChart :option="precipitationOption" :height="132" />
      </div>
      <div class="rounded-xl border border-line/70 bg-raised/20 p-3">
        <div class="mb-1 flex items-center justify-between gap-2">
          <h3 class="text-[11px] font-semibold text-ink">Wind</h3>
          <span class="text-[9.5px] tabular-nums text-faint">max {{ nf(summary.windMax, 1) }} m/s</span>
        </div>
        <BaseChart :option="windOption" :height="132" />
      </div>
      <div class="rounded-xl border border-line/70 bg-raised/20 p-3 sm:col-span-2">
        <div class="mb-1 flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-[11px] font-semibold text-ink">Schneewasseräquivalent / Schneefall</h3>
          <span class="flex gap-2 text-[9.5px] tabular-nums text-faint">
            <span>SWE max {{ nf(summary.snowMax, 1) }} mm</span>
            <span>Neuschnee {{ nf(summary.snowfallSum, 1) }} cm</span>
          </span>
        </div>
        <BaseChart :option="snowOption" :height="142" />
      </div>
    </div>
  </section>
</template>

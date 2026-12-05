<script setup>
import { computed, onMounted, ref } from 'vue'
import BaseChart from '@/components/BaseChart.vue'
import AppIcon from '@/components/AppIcon.vue'
import { useDarkMode } from '@/composables/useDarkMode'
import { useSiteStore } from '@/stores/site'
import { toast } from '@/lib/toast'
import {
  addDays,
  daysBetween,
  formatDateNumeric,
  formatDateShort,
  nf,
  todayKey,
} from '@/lib/utils'

const { state, loadHistory } = useSiteStore()
const { chartColors } = useDarkMode()

const selectedPeriod = ref(30)
const customOpen = ref(false)
const startDate = ref(addDays(todayKey(), -29))
const endDate = ref(todayKey())
const applyBusy = ref(false)

const history = computed(() => state.history)
const days = computed(() => history.value?.daily || [])
const inverters = computed(() => (history.value?.inverters || []).filter((inv) => inv.daily?.length))
const totalForecast = computed(() => days.value.reduce((sum, day) => sum + Number(day.forecast_kwh || 0), 0))
const actualDays = computed(() => days.value.filter((day) => day.actual_kwh !== null && day.actual_kwh !== undefined))
const totalActual = computed(() => actualDays.value.reduce((sum, day) => sum + Number(day.actual_kwh || 0), 0))
const totalDeviation = computed(() => (totalForecast.value ? ((totalActual.value - totalForecast.value) / totalForecast.value) * 100 : 0))
const averageForecast = computed(() => (days.value.length ? totalForecast.value / days.value.length : 0))

const chartOption = computed(() => {
  const c = chartColors.value
  const labels = days.value.map((day) => formatDateShort(day.date))
  const longRange = days.value.length > 30
  return {
    animationDuration: 500,
    grid: { left: 44, right: 18, top: 34, bottom: longRange ? 52 : 30 },
    legend: {
      top: 0,
      left: 0,
      icon: 'roundRect',
      itemWidth: 14,
      itemHeight: 4,
      textStyle: { color: c.text, fontSize: 10.5, fontFamily: 'Outfit' },
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: c.tooltipBg,
      borderColor: c.split,
      textStyle: { color: c.tooltipText, fontSize: 11, fontFamily: 'Outfit' },
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(22,163,74,0.05)' } },
      formatter: (params) => {
        const index = params?.[0]?.dataIndex ?? 0
        const day = days.value[index]
        if (!day) return ''
        const dev = day.actual_kwh !== null && day.actual_kwh !== undefined && day.forecast_kwh
          ? ((day.actual_kwh - day.forecast_kwh) / day.forecast_kwh) * 100
          : null
        return `<div style="font-weight:600;margin-bottom:5px">${formatDateNumeric(day.date)}</div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>Prognose</span><b>${nf(day.forecast_kwh, 1)} kWh</b></div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>Ist</span><b>${day.actual_kwh === null || day.actual_kwh === undefined ? '–' : `${nf(day.actual_kwh, 1)} kWh`}</b></div>
          ${dev === null ? '' : `<div style="display:flex;justify-content:space-between;gap:18px;margin-top:2px"><span>Abweichung</span><b style="color:${dev >= 0 ? '#16a34a' : '#dc2626'}">${dev >= 0 ? '+' : ''}${nf(dev, 1)} %</b></div>`}`
      },
    },
    xAxis: {
      type: 'category',
      data: labels,
      axisLine: { lineStyle: { color: c.axis } },
      axisTick: { show: false },
      axisLabel: {
        color: c.text,
        fontSize: 9.5,
        fontFamily: 'Outfit',
        interval: longRange ? 6 : days.value.length > 14 ? 1 : 0,
        rotate: longRange ? 35 : 0,
      },
    },
    yAxis: {
      type: 'value',
      name: 'kWh',
      nameTextStyle: { color: c.text, fontSize: 10, fontFamily: 'Outfit' },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: c.split } },
      axisLabel: { color: c.text, fontSize: 10, fontFamily: 'Outfit' },
    },
    dataZoom: longRange
      ? [
          { type: 'inside', start: 0, end: 100 },
          {
            type: 'slider',
            height: 13,
            bottom: 6,
            borderColor: 'transparent',
            backgroundColor: c.split,
            fillerColor: 'rgba(22, 163, 74, 0.15)',
            handleStyle: { color: c.green },
            textStyle: { color: c.text, fontSize: 9 },
          },
        ]
      : undefined,
    series: [
      {
        name: 'Prognose',
        type: 'bar',
        data: days.value.map((day) => day.forecast_kwh),
        barMaxWidth: 16,
        itemStyle: { color: '#86efac', borderRadius: [4, 4, 0, 0] },
        emphasis: { itemStyle: { color: '#4ade80' } },
      },
      {
        name: 'Ist',
        type: 'bar',
        data: days.value.map((day) => (day.actual_kwh === null || day.actual_kwh === undefined ? null : day.actual_kwh)),
        barMaxWidth: 16,
        itemStyle: { color: '#0f766e', borderRadius: [4, 4, 0, 0] },
        emphasis: { itemStyle: { color: '#115e59' } },
      },
    ],
  }
})

async function choosePeriod(period) {
  selectedPeriod.value = period
  customOpen.value = false
  endDate.value = todayKey()
  startDate.value = addDays(endDate.value, -(period - 1))
  await loadHistory({ days: period })
}

async function applyCustom() {
  if (startDate.value > endDate.value) {
    toast.error('Der Start darf nicht nach dem Ende liegen.')
    return
  }
  const span = daysBetween(startDate.value, endDate.value) + 1
  if (span > 366) {
    toast.error('Bitte einen Zeitraum von maximal 366 Tagen wählen.')
    return
  }
  applyBusy.value = true
  try {
    selectedPeriod.value = 'custom'
    await loadHistory({ start: startDate.value, end: endDate.value, days: span })
  } finally {
    applyBusy.value = false
  }
}

function inverterTotals(inv) {
  const forecast = inv.daily.reduce((sum, day) => sum + Number(day.forecast_kwh || 0), 0)
  const actuals = inv.daily.filter((day) => day.actual_kwh !== null && day.actual_kwh !== undefined)
  const actual = actuals.reduce((sum, day) => sum + Number(day.actual_kwh || 0), 0)
  const deviation = actuals.length && forecast ? ((actual - forecast) / forecast) * 100 : null
  return { forecast, actual, deviation }
}

function rowDeviation(day) {
  if (day.actual_kwh === null || day.actual_kwh === undefined || !day.forecast_kwh) return null
  return ((day.actual_kwh - day.forecast_kwh) / day.forecast_kwh) * 100
}

onMounted(async () => {
  await loadHistory({ days: 30 })
})
</script>

<template>
  <div class="space-y-3.5">
    <section class="card p-4 sm:p-5">
      <div class="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p class="section-eyebrow">Rückblick</p>
          <h2 class="mt-1 text-xl font-semibold tracking-tight text-ink">Historie</h2>
          <p class="mt-1 max-w-xl text-[12px] leading-relaxed text-muted">
            Archivierte Prognose vom Vorabend trifft auf die tatsächlich gemessenen Werte deiner Home-Assistant-Sensoren.
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <div class="segmented" role="group" aria-label="Zeitraum">
            <button v-for="period in [7, 30, 90]" :key="period" type="button" :aria-pressed="selectedPeriod === period" @click="choosePeriod(period)">
              {{ period }} Tage
            </button>
            <button type="button" :aria-pressed="selectedPeriod === 'custom'" @click="customOpen = !customOpen">
              Frei
            </button>
          </div>
          <span v-if="state.historyFallback" class="badge-amber">Demo-Daten</span>
        </div>
      </div>

      <div v-if="customOpen" class="mt-4 flex flex-col gap-2 rounded-xl border border-line bg-raised/50 p-3 sm:flex-row sm:items-end">
        <label class="block flex-1">
          <span class="label">Von</span>
          <input v-model="startDate" type="date" class="input" :max="endDate" />
        </label>
        <label class="block flex-1">
          <span class="label">Bis</span>
          <input v-model="endDate" type="date" class="input" :min="startDate" :max="todayKey()" />
        </label>
        <button type="button" class="btn-primary btn-sm sm:mb-0.5" :disabled="applyBusy || state.historyLoading" @click="applyCustom">
          <AppIcon :name="applyBusy ? 'refresh' : 'calendar'" :size="14" :class="applyBusy ? 'animate-spin' : ''" />
          Anwenden
        </button>
      </div>

      <div v-if="days.length" class="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Tage</p>
          <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ days.length }}</p>
          <p class="text-[10px] text-faint">{{ formatDateShort(days[0].date) }} – {{ formatDateShort(days[days.length - 1].date) }}</p>
        </div>
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Prognose</p>
          <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ nf(totalForecast, 0) }} <span class="text-[10px] font-medium text-faint">kWh</span></p>
          <p class="text-[10px] text-faint">⌀ {{ nf(averageForecast, 1) }} kWh/Tag</p>
        </div>
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Ist</p>
          <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ nf(totalActual, 0) }} <span class="text-[10px] font-medium text-faint">kWh</span></p>
          <p class="text-[10px] text-faint">{{ actualDays.length }} Tage mit Ist-Wert</p>
        </div>
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Abweichung</p>
          <p class="mt-1 text-lg font-semibold tabular-nums" :class="totalDeviation >= 0 ? 'text-accent-700 dark:text-accent-300' : 'text-red-600 dark:text-red-400'">
            {{ totalDeviation >= 0 ? '+' : '' }}{{ nf(totalDeviation, 1) }} %
          </p>
          <p class="text-[10px] text-faint">Ist gegenüber Prognose</p>
        </div>
      </div>
    </section>

    <section class="card overflow-hidden">
      <div class="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
        <div>
          <h3 class="text-[13px] font-semibold text-ink">Prognose vs. Ist</h3>
          <p class="text-[10.5px] text-faint">Tagesenergie in kWh</p>
        </div>
        <span class="chip">{{ selectedPeriod === 'custom' ? 'Freier Zeitraum' : `${selectedPeriod} Tage` }}</span>
      </div>
      <div v-if="state.historyLoading && !days.length" class="space-y-3 p-5">
        <div class="h-4 w-32 animate-pulse rounded bg-line" />
        <div class="h-56 animate-pulse rounded-xl bg-raised" />
      </div>
      <div v-else-if="days.length" class="px-1.5 pb-2 pt-3 sm:px-3">
        <BaseChart :option="chartOption" :height="300" />
      </div>
      <div v-else class="flex h-56 flex-col items-center justify-center gap-2 text-faint">
        <AppIcon name="history" :size="28" />
        <p class="text-sm font-medium">Keine Historienwerte im gewählten Zeitraum.</p>
      </div>
    </section>

    <section class="card overflow-hidden">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
        <div>
          <h3 class="text-[13px] font-semibold text-ink">Tabelle je Wechselrichter</h3>
          <p class="text-[10.5px] text-faint">Prognose, Ist und Abweichung je Tag</p>
        </div>
        <span class="text-[10px] text-faint">{{ inverters.length }} Geräte</span>
      </div>

      <div v-if="inverters.length" class="divide-y divide-line/70">
        <details
          v-for="(inv, index) in inverters"
          :key="inv.inverter_id"
          class="group"
          :open="index === 0"
        >
          <summary class="flex cursor-pointer list-none items-center gap-3 px-4 py-3 hover:bg-raised/50 sm:px-5">
            <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-raised text-accent-600">
              <AppIcon name="inverter" :size="16" />
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[12.5px] font-semibold text-ink">{{ inv.name || inv.inverter_id }}</span>
              <span class="block text-[10px] text-faint">
                Prognose {{ nf(inverterTotals(inv).forecast, 0) }} kWh · Ist {{ nf(inverterTotals(inv).actual, 0) }} kWh
              </span>
            </span>
            <span
              class="hidden text-[11px] font-semibold tabular-nums sm:block"
              :class="inverterTotals(inv).deviation === null ? 'text-faint' : inverterTotals(inv).deviation >= 0 ? 'text-accent-700 dark:text-accent-300' : 'text-red-600 dark:text-red-400'"
            >
              {{ inverterTotals(inv).deviation === null ? '–' : `${inverterTotals(inv).deviation >= 0 ? '+' : ''}${nf(inverterTotals(inv).deviation, 1)} %` }}
            </span>
            <AppIcon name="chevron-down" :size="15" class="shrink-0 text-faint transition group-open:rotate-180" />
          </summary>
          <div class="border-t border-line/60 bg-raised/20">
            <div class="max-h-72 overflow-auto">
              <table class="w-full min-w-[540px] border-collapse text-left text-[11.5px]">
                <thead class="sticky top-0 z-[1] bg-card">
                  <tr class="border-b border-line text-[9.5px] uppercase tracking-wide text-faint">
                    <th class="px-4 py-2 font-semibold sm:px-5">Datum</th>
                    <th class="px-3 py-2 text-right font-semibold">Prognose</th>
                    <th class="px-3 py-2 text-right font-semibold">Ist</th>
                    <th class="px-3 py-2 text-right font-semibold">Abweichung</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="day in [...inv.daily].sort((a, b) => String(b.date).localeCompare(String(a.date)))" :key="day.date" class="border-b border-line/50 last:border-0 hover:bg-raised/40">
                    <td class="px-4 py-2 text-muted sm:px-5">{{ formatDateNumeric(day.date) }}</td>
                    <td class="px-3 py-2 text-right font-medium tabular-nums text-ink">{{ nf(day.forecast_kwh, 1) }} kWh</td>
                    <td class="px-3 py-2 text-right font-medium tabular-nums text-ink">{{ day.actual_kwh === null || day.actual_kwh === undefined ? '–' : `${nf(day.actual_kwh, 1)} kWh` }}</td>
                    <td class="px-3 py-2 text-right font-semibold tabular-nums" :class="rowDeviation(day) === null ? 'text-faint' : rowDeviation(day) >= 0 ? 'text-accent-700 dark:text-accent-300' : 'text-red-600 dark:text-red-400'">
                      {{ rowDeviation(day) === null ? '–' : `${rowDeviation(day) >= 0 ? '+' : ''}${nf(rowDeviation(day), 1)} %` }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </details>
      </div>
      <div v-else class="flex h-32 flex-col items-center justify-center gap-1.5 text-faint">
        <AppIcon name="inverter" :size="22" />
        <p class="text-xs">Keine Daten je Wechselrichter verfügbar.</p>
      </div>
    </section>
  </div>
</template>

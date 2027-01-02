<script setup>
import { computed, onMounted, ref } from 'vue'
import BaseChart from '@/components/BaseChart.vue'
import AppIcon from '@/components/AppIcon.vue'
import ActualImportDialog from '@/components/ActualImportDialog.vue'
import { useDarkMode } from '@/composables/useDarkMode'
import { useSiteStore } from '@/stores/site'
import { formatDateNumeric, formatDateShort, nf } from '@/lib/utils'

const { state, loadCompare } = useSiteStore()
const { chartColors } = useDarkMode()
const selectedPeriod = ref(30)
const expanded = ref(new Set())
const showImport = ref(false)
const importInverters = computed(() => (state.site?.inverters || []).map((inv) => ({ id: inv.id, name: inv.name || inv.id })))

const compare = computed(() => state.compare)
const days = computed(() => compare.value?.daily || [])
const source = computed(() => compare.value?.source || 'Referenzquelle')

function isComparable(day) {
  return day.actual_kwh !== null
    && day.actual_kwh !== undefined
    && day.deviation_pct !== null
    && day.deviation_pct !== undefined
    && !(day.inverters_missing || []).length
}

const comparableDays = computed(() => days.value.filter(isComparable))

const totals = computed(() => {
  const summary = compare.value?.summary
  if (summary) {
    return {
      forecast: summary.forecast_kwh ?? 0,
      actual: summary.actual_kwh ?? 0,
      comparison: summary.comparison_kwh ?? 0,
      devForecast: summary.deviation_pct ?? null,
      meanAbs: summary.mean_abs_deviation_pct ?? null,
      daysCompared: summary.days_comparable ?? 0,
    }
  }
  // Fallback for old API responses/demo data: aggregate only fair days.
  const valid = comparableDays.value
  const forecast = valid.reduce((sum, day) => sum + Number(day.forecast_kwh || 0), 0)
  const actual = valid.reduce((sum, day) => sum + Number(day.actual_kwh || 0), 0)
  const comparison = valid.reduce(
    (sum, day) => sum + Number(day.comparison_kwh || 0),
    0,
  )
  const devForecast = forecast ? ((actual - forecast) / forecast) * 100 : null
  const meanAbs = valid.length
    ? valid.reduce((sum, day) => sum + Math.abs(Number(day.deviation_pct)), 0) / valid.length
    : null
  return { forecast, actual, comparison, devForecast, meanAbs, daysCompared: valid.length }
})

const chartOption = computed(() => {
  const c = chartColors.value
  const labels = days.value.map((day) => formatDateShort(day.date))
  return {
    animationDuration: 500,
    grid: { left: 44, right: 18, top: 36, bottom: 32 },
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
        const missing = (day.inverters_missing || []).length
          ? `<div style="margin-top:4px;color:#b45309">ohne ${day.inverters_missing.join(', ')} – keine Ist-Werte</div>`
          : ''
        const total = day.forecast_total_kwh !== null && day.forecast_total_kwh !== undefined
          ? `<div style="font-size:10px;opacity:.7">Prognose alle WR: ${nf(day.forecast_total_kwh, 1)} kWh</div>`
          : ''
        const weather = day.weather_class
          ? `<div style="font-size:10px;opacity:.8;margin-top:3px">${weatherTitle(day)}</div>`
          : ''
        const plant = day.plant_under_expected
          ? '<div style="font-size:10px;color:#b45309;margin-top:2px">Anlage unter Erwartung</div>'
          : ''
        return `<div style="font-weight:600;margin-bottom:5px">${formatDateNumeric(day.date)}</div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>Prognose (vergleichbar)</span><b>${nf(day.forecast_kwh, 1)} kWh</b></div>
          ${total}
          <div style="display:flex;justify-content:space-between;gap:18px"><span>Ist</span><b>${day.actual_kwh === null ? '–' : `${nf(day.actual_kwh, 1)} kWh`}</b></div>
          <div style="display:flex;justify-content:space-between;gap:18px"><span>${source.value}</span><b>${day.comparison_kwh === null ? '–' : `${nf(day.comparison_kwh, 1)} kWh`}</b></div>
          ${weather}
          ${plant}
          ${missing}`
      },
    },
    xAxis: {
      type: 'category',
      data: labels,
      axisLine: { lineStyle: { color: c.axis } },
      axisTick: { show: false },
      axisLabel: { color: c.text, fontSize: 9.5, fontFamily: 'Outfit', interval: days.value.length > 14 ? 1 : 0 },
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
    series: [
      {
        name: 'Prognose (vergleichbar)',
        type: 'bar',
        data: days.value.map((day) => day.forecast_kwh),
        barMaxWidth: 14,
        barGap: '10%',
        itemStyle: { color: '#86efac', borderRadius: [3, 3, 0, 0] },
      },
      {
        name: 'Ist',
        type: 'bar',
        data: days.value.map((day) => (day.actual_kwh === null ? null : day.actual_kwh)),
        barMaxWidth: 14,
        itemStyle: { color: '#0f766e', borderRadius: [3, 3, 0, 0] },
      },
      {
        name: source.value,
        type: 'bar',
        data: days.value.map((day) => (day.comparison_kwh === null ? null : day.comparison_kwh)),
        barMaxWidth: 14,
        itemStyle: { color: '#f59e0b', borderRadius: [3, 3, 0, 0] },
      },
    ],
  }
})

function deviationForecast(day) {
  return day.deviation_pct === null || day.deviation_pct === undefined
    ? null
    : Number(day.deviation_pct)
}

function deviationComparison(day) {
  return day.comparison_deviation_pct === null || day.comparison_deviation_pct === undefined
    ? null
    : Number(day.comparison_deviation_pct)
}

function missingLabel(day) {
  const names = day.inverters_missing || []
  if (!names.length) return ''
  return `ohne ${names.join(', ')} – keine Ist-Werte`
}

function snowLabel(day) {
  const names = (day.snow_mppts || []).join(', ')
  const kind = day.snow_manual ? 'manuell gesetzt' : 'Modell erkannt'
  return `Schnee auf Modulen (${kind})${names ? `: ${names}` : ''}`
}

function weatherIcon(day) {
  if (day.weather_class === 'worse') return 'cloud'
  if (day.weather_class === 'better') return 'sun'
  if (day.weather_class === 'as_forecast') return 'check'
  return null
}

function weatherShort(day) {
  if (day.weather_class === 'worse') return 'Wetter schlechter'
  if (day.weather_class === 'better') return 'Wetter besser'
  if (day.weather_class === 'as_forecast') return 'Wetter wie erwartet'
  return '–'
}

function weatherTitle(day) {
  if (day.weather_class === 'worse') {
    return `${day.weather_label || 'Wetter schlechter als vorhergesagt'} (Einstrahlung ${nf(day.weather_ratio, 2)} × Prognose)`
  }
  if (day.weather_class === 'better') {
    return `${day.weather_label || 'Wetter besser als vorhergesagt'} (Einstrahlung ${nf(day.weather_ratio, 2)} × Prognose)`
  }
  if (day.weather_class === 'as_forecast') {
    return `${day.weather_label || 'Wetter wie vorhergesagt'} (Einstrahlung ${nf(day.weather_ratio, 2)} × Prognose)`
  }
  return 'Keine gemessene Tages-Einstrahlung verfügbar.'
}

function weatherClass(day) {
  if (day.weather_class === 'worse') return 'text-sky-700 dark:text-sky-300'
  if (day.weather_class === 'better') return 'text-amber-700 dark:text-amber-300'
  return 'text-faint'
}

function toggleDetails(date) {
  const next = new Set(expanded.value)
  if (next.has(date)) next.delete(date)
  else next.add(date)
  expanded.value = next
}

function deviationClass(value) {
  if (value === null) return 'text-faint'
  return value >= 0
    ? 'text-accent-700 dark:text-accent-300'
    : 'text-red-600 dark:text-red-400'
}

async function choosePeriod(period) {
  selectedPeriod.value = period
  await loadCompare(period)
}

onMounted(async () => {
  await loadCompare(30)
})
</script>

<template>
  <div class="space-y-3.5">
    <section class="card p-4 sm:p-5">
      <div class="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p class="section-eyebrow">Plausibilität</p>
          <h2 class="mt-1 text-xl font-semibold tracking-tight text-ink">Vergleich</h2>
          <p class="mt-1 max-w-xl text-[12px] leading-relaxed text-muted">
            Verglichen werden nur Wechselrichter, für die an diesem Tag ein Ist-Wert vorliegt.
            Fehlt ein Wechselrichter, ist der Tag nicht vergleichbar – die Prognose bleibt trotzdem sichtbar.
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <div class="segmented" role="group" aria-label="Vergleichszeitraum">
            <button v-for="period in [7, 30, 90]" :key="period" type="button" :aria-pressed="selectedPeriod === period" @click="choosePeriod(period)">
              {{ period }} Tage
            </button>
          </div>
          <span v-if="state.compareFallback" class="badge-amber">Demo-Daten</span>
          <button type="button" class="btn-secondary btn-sm" title="Ist-Werte aus einer CSV-Datei (Export aus der Wechselrichter-App) einlesen" @click="showImport = true">
            <AppIcon name="download" :size="14" class="rotate-180" />
            Ist-Werte aus CSV
          </button>
        </div>
      </div>

      <div class="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Prognose (fair)</p>
          <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ nf(totals.forecast, 0) }} <span class="text-[10px] font-medium text-faint">kWh</span></p>
          <p class="text-[10px] text-faint">nur vergleichbare Tage</p>
        </div>
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Ist</p>
          <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ totals.daysCompared ? nf(totals.actual, 0) : '–' }} <span v-if="totals.daysCompared" class="text-[10px] font-medium text-faint">kWh</span></p>
          <p class="text-[10px] text-faint">gemessen</p>
        </div>
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">{{ source }}</p>
          <p class="mt-1 text-lg font-semibold tabular-nums text-ink">{{ totals.daysCompared ? nf(totals.comparison, 0) : '–' }} <span v-if="totals.daysCompared" class="text-[10px] font-medium text-faint">kWh</span></p>
          <p class="text-[10px] text-faint">Vergleichsquelle</p>
        </div>
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Abweichung Prognose</p>
          <p class="mt-1 text-lg font-semibold tabular-nums" :class="deviationClass(totals.devForecast)">
            {{ totals.devForecast === null ? '–' : `${totals.devForecast >= 0 ? '+' : ''}${nf(totals.devForecast, 1)} %` }}
          </p>
          <p class="text-[10px] text-faint">
            {{ totals.daysCompared }} vergleichbare Tage
            <template v-if="totals.meanAbs !== null"> · ⌀ |Abw.| {{ nf(totals.meanAbs, 1) }} %</template>
          </p>
        </div>
      </div>
      <p v-if="!totals.daysCompared" class="mt-2 text-[10.5px] leading-relaxed text-amber-700 dark:text-amber-300">
        Noch kein Tag mit vollständigen Ist-Werten. Summen und Abweichungen bleiben deshalb leer.
      </p>
    </section>

    <section class="card overflow-hidden">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
        <div>
          <h3 class="text-[13px] font-semibold text-ink">Je Tag</h3>
          <p class="text-[10.5px] text-faint">Drei Quellen, eine Skala – Prognose nur für verglichene Wechselrichter</p>
        </div>
        <div class="flex items-center gap-2 text-[10px] text-faint">
          <span class="chip">{{ source }}</span>
          <span class="chip">{{ days.length }} Tage</span>
        </div>
      </div>
      <div v-if="state.compareLoading && !days.length" class="p-5">
        <div class="h-56 animate-pulse rounded-xl bg-raised" />
      </div>
      <div v-else-if="days.length" class="px-1.5 pb-2 pt-3 sm:px-3">
        <BaseChart :option="chartOption" :height="300" />
      </div>
      <div v-else class="flex h-56 flex-col items-center justify-center gap-2 text-faint">
        <AppIcon name="compare" :size="28" />
        <p class="text-sm font-medium">Keine Vergleichsdaten verfügbar.</p>
      </div>
    </section>

    <section class="card overflow-hidden">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
        <div>
          <h3 class="text-[13px] font-semibold text-ink">Tagesvergleich</h3>
          <p class="text-[10.5px] text-faint">Abweichungen in Prozent · Details je Wechselrichter aufklappbar</p>
        </div>
        <span class="chip">{{ source }}</span>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full min-w-[920px] border-collapse text-left text-[11.5px]">
          <thead>
            <tr class="border-b border-line text-[9.5px] uppercase tracking-wide text-faint">
              <th class="px-4 py-2.5 font-semibold sm:px-5">Datum</th>
              <th class="px-3 py-2.5 text-right font-semibold">Prognose (fair)</th>
              <th class="px-3 py-2.5 text-right font-semibold">Ist</th>
              <th class="px-3 py-2.5 text-center font-semibold">Wetter</th>
              <th class="px-3 py-2.5 text-right font-semibold">{{ source }}</th>
              <th class="px-3 py-2.5 text-right font-semibold">Abw. Prognose</th>
              <th class="px-3 py-2.5 text-right font-semibold">Abw. Vergleich</th>
              <th class="px-4 py-2.5 text-right font-semibold sm:px-5">Je WR</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="day in [...days].reverse()" :key="day.date">
              <tr class="border-b border-line/60 hover:bg-raised/40">
                <td class="whitespace-nowrap px-4 py-2.5 font-medium text-muted sm:px-5">
                  <span class="inline-flex items-center gap-1.5">
                    <span
                      v-if="day.snow_day"
                      class="text-sky-600 dark:text-sky-300"
                      :title="snowLabel(day)"
                      :aria-label="snowLabel(day)"
                    >
                      <AppIcon name="snow" :size="13" />
                    </span>
                    {{ formatDateNumeric(day.date) }}
                  </span>
                </td>
                <td class="px-3 py-2.5 text-right font-medium tabular-nums text-ink">
                  {{ nf(day.forecast_kwh, 1) }} kWh
                  <span
                    v-if="day.forecast_total_kwh !== null && day.forecast_total_kwh !== undefined && Math.abs(day.forecast_total_kwh - day.forecast_kwh) >= 0.1"
                    class="block text-[9px] font-normal text-faint"
                    :title="`Prognose aller Wechselrichter: ${nf(day.forecast_total_kwh, 1)} kWh`"
                  >alle WR: {{ nf(day.forecast_total_kwh, 1) }}</span>
                </td>
                <td class="px-3 py-2.5 text-right font-medium tabular-nums text-ink">{{ day.actual_kwh === null ? '–' : `${nf(day.actual_kwh, 1)} kWh` }}</td>
                <td class="px-3 py-2.5 text-center">
                  <span
                    v-if="day.weather_class"
                    class="inline-flex items-center gap-1 text-[10px] font-medium"
                    :class="weatherClass(day)"
                    :title="weatherTitle(day)"
                    :aria-label="weatherTitle(day)"
                  >
                    <AppIcon :name="weatherIcon(day)" :size="12" />
                    <span class="hidden xl:inline">{{ weatherShort(day) }}</span>
                    <span class="xl:hidden">{{ nf(day.weather_ratio, 2) }}×</span>
                  </span>
                  <span
                    v-if="day.plant_under_expected"
                    class="ml-1 inline-flex items-center text-amber-700 dark:text-amber-300"
                    title="Anlage unter Erwartung (z. B. Schnee, Verschattung, Störung): Wetter wie vorhergesagt, aber Ist unter 70 % der Prognose."
                    aria-label="Anlage unter Erwartung (z. B. Schnee, Verschattung, Störung)"
                  >
                    <AppIcon name="alert" :size="12" />
                  </span>
                  <span v-if="!day.weather_class" class="text-[10px] text-faint" title="Keine gemessene Tages-Einstrahlung verfügbar.">–</span>
                </td>
                <td class="px-3 py-2.5 text-right font-medium tabular-nums text-ink">
                  {{ day.comparison_kwh === null ? '–' : `${nf(day.comparison_kwh, 1)} kWh` }}
                  <span v-if="day.comparison_note" class="block text-[9px] font-normal text-amber-700 dark:text-amber-300">{{ day.comparison_note }}</span>
                </td>
                <td class="px-3 py-2.5 text-right font-semibold tabular-nums" :class="deviationClass(deviationForecast(day))">
                  {{ deviationForecast(day) === null ? '–' : `${deviationForecast(day) >= 0 ? '+' : ''}${nf(deviationForecast(day), 1)} %` }}
                </td>
                <td class="px-3 py-2.5 text-right font-semibold tabular-nums" :class="deviationClass(deviationComparison(day))">
                  {{ deviationComparison(day) === null ? '–' : `${deviationComparison(day) >= 0 ? '+' : ''}${nf(deviationComparison(day), 1)} %` }}
                </td>
                <td class="px-4 py-2.5 text-right sm:px-5">
                  <button
                    type="button"
                    class="btn-ghost btn-sm"
                    :aria-expanded="expanded.has(day.date)"
                    :disabled="!(day.inverters || []).length"
                    @click="toggleDetails(day.date)"
                  >
                    <AppIcon name="chevron-down" :size="13" :class="expanded.has(day.date) ? 'rotate-180' : ''" />
                    Details
                  </button>
                </td>
              </tr>
              <tr v-if="(day.inverters_missing || []).length" class="border-b border-line/60 bg-amber-50/50 dark:bg-amber-950/15">
                <td colspan="8" class="px-4 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:text-amber-200 sm:px-5">
                  <AppIcon name="alert" :size="11" class="mr-1 inline" />
                  {{ missingLabel(day) }} · Prognose hier nur aus den gemessenen Wechselrichtern.
                </td>
              </tr>
              <tr v-if="expanded.has(day.date)" class="border-b border-line/60 bg-raised/30">
                <td colspan="8" class="px-4 py-3 sm:px-5">
                  <div class="overflow-x-auto rounded-lg border border-line/70 bg-card">
                    <table class="w-full min-w-[480px] border-collapse text-left text-[10.5px]">
                      <thead>
                        <tr class="border-b border-line/70 text-[9px] uppercase tracking-wide text-faint">
                          <th class="px-3 py-1.5 font-semibold">Wechselrichter</th>
                          <th class="px-3 py-1.5 text-right font-semibold">Prognose</th>
                          <th class="px-3 py-1.5 text-right font-semibold">Ist</th>
                          <th class="px-3 py-1.5 text-right font-semibold">Abweichung</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-for="inv in day.inverters" :key="inv.inverter_id" class="border-b border-line/50 last:border-0">
                          <td class="px-3 py-1.5 text-muted">{{ inv.name }}</td>
                          <td class="px-3 py-1.5 text-right tabular-nums text-ink">{{ nf(inv.forecast_kwh, 1) }} kWh</td>
                          <td class="px-3 py-1.5 text-right tabular-nums text-ink">{{ inv.actual_kwh === null ? '–' : `${nf(inv.actual_kwh, 1)} kWh` }}</td>
                          <td class="px-3 py-1.5 text-right tabular-nums" :class="deviationClass(inv.deviation_pct)">
                            {{ inv.deviation_pct === null ? '–' : `${inv.deviation_pct >= 0 ? '+' : ''}${nf(inv.deviation_pct, 1)} %` }}
                          </td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <p class="mt-2 text-[9.5px] leading-relaxed text-faint">
                    Die Tagesprognose „fair“ ist die Summe der hier verglichenen Wechselrichter.
                    <template v-if="day.forecast_total_kwh !== null">Prognose aller Wechselrichter: {{ nf(day.forecast_total_kwh, 1) }} kWh.</template>
                  </p>
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
    </section>

    <p class="px-1 text-center text-[10px] leading-relaxed text-faint">
      Die Vergleichsquelle ist eine externe REST-Schnittstelle. Sie dient nur der Einordnung und verändert keine Prognose.
    </p>
    <ActualImportDialog :open="showImport" :inverters="importInverters" @close="showImport = false" @imported="loadCompare(selectedPeriod)" />
  </div>
</template>

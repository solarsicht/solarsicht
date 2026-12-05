<script setup>
import { computed, ref, watch } from 'vue'
import BaseChart from '@/components/BaseChart.vue'
import AppIcon from '@/components/AppIcon.vue'
import { useDarkMode } from '@/composables/useDarkMode'
import {
  dateFromTimestamp,
  formatDateLong,
  nf,
  timeFromTimestamp,
} from '@/lib/utils'

const props = defineProps({
  site: { type: Object, required: true },
  forecast: { type: Object, required: true },
  date: { type: String, required: true },
})

const { chartColors } = useDarkMode()

const view = ref('site')
const selectedInverterId = ref('all')
const selectedMpptId = ref('all')
const showVariability = ref(true)

const palette = ['#16a34a', '#0ea5e9', '#8b5cf6', '#f59e0b', '#14b8a6', '#ec4899', '#84cc16', '#f97316']

const values = computed(() =>
  (props.forecast.values || [])
    .filter((v) => dateFromTimestamp(v.timestamp) === props.date)
    .sort((a, b) => String(a.timestamp).localeCompare(String(b.timestamp))),
)
const inverterRows = computed(() =>
  (props.forecast.inverters || []).filter((v) => dateFromTimestamp(v.timestamp) === props.date),
)
const stringRows = computed(() =>
  (props.forecast.strings || []).filter((v) => dateFromTimestamp(v.timestamp) === props.date),
)
const xLabels = computed(() => values.value.map((v) => timeFromTimestamp(v.timestamp)))

const inverterOptions = computed(() => props.site.inverters.map((inv, index) => ({
  id: inv.id,
  name: inv.name || `Wechselrichter ${index + 1}`,
  color: palette[index % palette.length],
})))
const mpptOptions = computed(() => {
  let counter = 0
  return props.site.inverters.flatMap((inv) =>
    inv.mppts.map((mppt) => ({
      id: mppt.id,
      name: mppt.name,
      inverter: inv.name,
      color: palette[counter++ % palette.length],
    })),
  )
})

const dayInverterData = computed(() => {
  const map = new Map()
  for (const inv of props.site.inverters) {
    const rows = inverterRows.value
      .filter((row) => row.inverter_id === inv.id)
      .sort((a, b) => String(a.timestamp).localeCompare(String(b.timestamp)))
    map.set(inv.id, rows)
  }
  return map
})
const dayStringData = computed(() => {
  const map = new Map()
  for (const mppt of mpptOptions.value) {
    const rows = stringRows.value
      .filter((row) => row.mppt_id === mppt.id)
      .sort((a, b) => String(a.timestamp).localeCompare(String(b.timestamp)))
    map.set(mppt.id, rows)
  }
  return map
})

const visibleInverters = computed(() => {
  if (selectedInverterId.value === 'all') return inverterOptions.value
  return inverterOptions.value.filter((inv) => inv.id === selectedInverterId.value)
})
const visibleMppts = computed(() => {
  if (selectedMpptId.value === 'all') return mpptOptions.value
  return mpptOptions.value.filter((m) => m.id === selectedMpptId.value)
})

const hasActualSite = computed(() => values.value.some((v) => v.actual_power !== null && v.actual_power !== undefined))
const selectedInverterHasActual = computed(() => {
  if (selectedInverterId.value === 'all') return false
  return (dayInverterData.value.get(selectedInverterId.value) || []).some(
    (row) => row.actual_power !== null && row.actual_power !== undefined,
  )
})
const hasClip = computed(() => {
  if (view.value !== 'inverter') return false
  return dayInverterData.value.size > 0 && [...dayInverterData.value.values()].some((rows) =>
    visibleInverters.value.some((inv) => {
      const row = rows.find((r) => r.inverter_id === inv.id)
      return row && Number(row.clipped_w) > 0
    }),
  )
})

function kw(value) {
  return Number(value || 0) / 1000
}

const aggregateBand = computed(() => {
  if (view.value === 'site') {
    const min = values.value.map((v) => kw(v.pv_power_min))
    const max = values.value.map((v) => kw(v.pv_power_max))
    return { min, max }
  }
  if (view.value === 'inverter') {
    const shown = visibleInverters.value
    if (!shown.length) return null
    const min = []
    const max = []
    for (let i = 0; i < values.value.length; i += 1) {
      let low = 0
      let high = 0
      for (const inv of shown) {
        const row = dayInverterData.value.get(inv.id)?.[i]
        low += kw(row?.pv_power_min)
        high += kw(row?.pv_power_max)
      }
      min.push(low)
      max.push(high)
    }
    return { min, max }
  }
  return null
})

const primaryHeights = computed(() => {
  if (view.value === 'site') return values.value.map((v) => kw(v.pv_power))
  if (view.value === 'inverter') {
    if (selectedInverterId.value === 'all') {
      return values.value.map((_, index) =>
        visibleInverters.value.reduce((sum, inv) => sum + kw(dayInverterData.value.get(inv.id)?.[index]?.pv_power), 0),
      )
    }
    return (dayInverterData.value.get(selectedInverterId.value) || []).map((row) => kw(row.pv_power))
  }
  if (selectedMpptId.value === 'all') {
    return values.value.map((_, index) =>
      Math.max(0, ...visibleMppts.value.map((m) => kw(dayStringData.value.get(m.id)?.[index]?.pv_power_dc))),
    )
  }
  return (dayStringData.value.get(selectedMpptId.value) || []).map((row) => kw(row.pv_power_dc))
})

const peak = computed(() => {
  let max = 0
  let index = -1
  primaryHeights.value.forEach((value, i) => {
    if (value > max) {
      max = value
      index = i
    }
  })
  if (index < 0 || max <= 0) return null
  return { value: max, index, label: xLabels.value[index] }
})

const clipPoints = computed(() => {
  if (!hasClip.value) return []
  const points = []
  for (let i = 0; i < values.value.length; i += 1) {
    let clipped = 0
    for (const inv of visibleInverters.value) {
      clipped += Number(dayInverterData.value.get(inv.id)?.[i]?.clipped_w || 0)
    }
    if (clipped > 0) {
      points.push({
        value: [xLabels.value[i], primaryHeights.value[i]],
        clipped: clipped / 1000,
        time: xLabels.value[i],
      })
    }
  }
  return points
})

const title = computed(() => {
  if (view.value === 'inverter') {
    const inv = inverterOptions.value.find((i) => i.id === selectedInverterId.value)
    return inv ? inv.name : 'Alle Wechselrichter'
  }
  if (view.value === 'mppt') {
    const mppt = mpptOptions.value.find((m) => m.id === selectedMpptId.value)
    return mppt ? `${mppt.name} · ${mppt.inverter}` : 'Alle MPPT'
  }
  return 'Gesamtanlage'
})

const legendNames = computed(() => {
  const names = []
  if (view.value === 'site') {
    names.push('PV-Leistung')
    if (showVariability.value && aggregateBand.value) names.push('Variabilität')
    names.push('Wolkenloser Himmel')
    if (hasActualSite.value) names.push('Ist')
  } else if (view.value === 'inverter') {
    for (const inv of visibleInverters.value) names.push(inv.name)
    if (hasClip.value) names.push('Abregelung')
    if (showVariability.value && aggregateBand.value) names.push('Variabilität')
    names.push('Wolkenloser Himmel')
    if ((hasActualSite.value && selectedInverterId.value === 'all') || selectedInverterHasActual.value) names.push('Ist')
  } else {
    for (const mppt of visibleMppts.value) names.push(mppt.name)
    names.push('Wolkenloser Himmel')
  }
  return [...new Set(names)]
})

function bandSeries(c) {
  if (!showVariability.value || !aggregateBand.value) return []
  const lower = aggregateBand.value.min
  const delta = aggregateBand.value.max.map((value, i) => Math.max(0, value - lower[i]))
  return [
    {
      name: 'Variabilität',
      type: 'line',
      stack: 'variability',
      data: lower,
      symbol: 'none',
      lineStyle: { opacity: 0 },
      areaStyle: { color: 'transparent' },
      silent: true,
      z: 1,
    },
    {
      name: 'Variabilität',
      type: 'line',
      stack: 'variability',
      data: delta,
      symbol: 'none',
      lineStyle: { opacity: 0 },
      areaStyle: { color: c.greenSoft },
      silent: true,
      z: 1,
    },
  ]
}

const chartSeries = computed(() => {
  const c = chartColors.value
  const series = []
  if (view.value === 'site') {
    series.push(...bandSeries(c))
    series.push({
      name: 'Wolkenloser Himmel',
      type: 'line',
      data: values.value.map((v) => kw(v.pv_power_clearsky)),
      symbol: 'none',
      lineStyle: { color: c.grey, width: 1.5, type: 'dashed' },
      z: 2,
    })
    series.push({
      name: 'PV-Leistung',
      type: 'line',
      data: values.value.map((v) => kw(v.pv_power)),
      symbol: 'none',
      smooth: 0.22,
      lineStyle: { color: c.green, width: 2.6 },
      itemStyle: { color: c.green },
      areaStyle: {
        color: {
          type: 'linear',
          x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [
            { offset: 0, color: c.greenSoft },
            { offset: 1, color: 'rgba(22, 163, 74, 0)' },
          ],
        },
      },
      z: 5,
    })
    if (hasActualSite.value) {
      series.push({
        name: 'Ist',
        type: 'line',
        data: values.value.map((v) => (v.actual_power === null || v.actual_power === undefined ? null : kw(v.actual_power))),
        symbol: 'none',
        smooth: 0.18,
        lineStyle: { color: c.actual, width: 2 },
        itemStyle: { color: c.actual },
        connectNulls: false,
        z: 6,
      })
    }
  } else if (view.value === 'inverter') {
    series.push(...bandSeries(c))
    series.push({
      name: 'Wolkenloser Himmel',
      type: 'line',
      data: selectedInverterId.value === 'all'
        ? values.value.map((v) => kw(v.pv_power_clearsky))
        : (dayInverterData.value.get(selectedInverterId.value) || []).map((row) => kw(row.pv_power_clearsky)),
      symbol: 'none',
      lineStyle: { color: c.grey, width: 1.5, type: 'dashed' },
      z: 2,
    })
    visibleInverters.value.forEach((inv) => {
      const rows = dayInverterData.value.get(inv.id) || []
      series.push({
        name: inv.name,
        type: 'line',
        stack: 'inverters',
        data: values.value.map((_, i) => kw(rows[i]?.pv_power)),
        symbol: 'none',
        smooth: 0.18,
        lineStyle: { color: inv.color, width: 1.8 },
        itemStyle: { color: inv.color },
        areaStyle: { color: inv.color, opacity: 0.17 },
        emphasis: { focus: 'series' },
        z: 4,
      })
    })
    if (hasClip.value) {
      series.push({
        name: 'Abregelung',
        type: 'scatter',
        data: clipPoints.value.map((p) => p.value),
        symbol: 'triangle',
        symbolSize: 9,
        itemStyle: { color: '#f59e0b', borderColor: '#fff', borderWidth: 1 },
        z: 8,
        tooltip: { show: false },
      })
    }
    if (hasActualSite.value && selectedInverterId.value === 'all') {
      series.push({
        name: 'Ist',
        type: 'line',
        data: values.value.map((v) => (v.actual_power === null || v.actual_power === undefined ? null : kw(v.actual_power))),
        symbol: 'none',
        lineStyle: { color: c.actual, width: 1.8 },
        connectNulls: false,
        z: 6,
      })
    } else if (selectedInverterId.value !== 'all' && selectedInverterHasActual.value) {
      const rows = dayInverterData.value.get(selectedInverterId.value) || []
      series.push({
        name: 'Ist',
        type: 'line',
        data: rows.map((row) => (row.actual_power === null || row.actual_power === undefined ? null : kw(row.actual_power))),
        symbol: 'none',
        lineStyle: { color: c.actual, width: 1.8 },
        connectNulls: false,
        z: 6,
      })
    }
  } else {
    series.push({
      name: 'Wolkenloser Himmel',
      type: 'line',
      data: selectedMpptId.value === 'all'
        ? values.value.map((v) => kw(v.pv_power_clearsky))
        : (dayStringData.value.get(selectedMpptId.value) || []).map((row) => kw(row.pv_power_clearsky)),
      symbol: 'none',
      lineStyle: { color: c.grey, width: 1.5, type: 'dashed' },
      z: 2,
    })
    visibleMppts.value.forEach((mppt) => {
      const rows = dayStringData.value.get(mppt.id) || []
      series.push({
        name: mppt.name,
        type: 'line',
        data: values.value.map((_, i) => kw(rows[i]?.pv_power_dc)),
        symbol: 'none',
        smooth: 0.18,
        lineStyle: { color: mppt.color, width: selectedMpptId.value === 'all' ? 1.8 : 2.5 },
        itemStyle: { color: mppt.color },
        areaStyle: selectedMpptId.value === 'all' ? undefined : { color: mppt.color, opacity: 0.12 },
        emphasis: { focus: 'series' },
        z: 5,
      })
    })
  }

  if (peak.value) {
    series.push({
      name: '__peak',
      type: 'scatter',
      data: [[xLabels.value[peak.value.index], peak.value.value]],
      symbol: 'circle',
      symbolSize: 9,
      itemStyle: { color: c.green, borderColor: c.tooltipBg, borderWidth: 2 },
      label: {
        show: true,
        position: 'top',
        distance: 6,
        formatter: `${nf(peak.value.value, 1)} kW`,
        color: c.title,
        fontWeight: 600,
        fontSize: 10,
        fontFamily: 'Outfit',
        backgroundColor: c.tooltipBg,
        padding: [3, 5],
        borderRadius: 5,
      },
      z: 10,
      silent: true,
    })
  }
  return series
})

const chartOption = computed(() => {
  const c = chartColors.value
  return {
    animationDuration: 500,
    grid: { left: 46, right: 18, top: 42, bottom: 32 },
    legend: {
      type: 'scroll',
      top: 0,
      left: 0,
      right: 0,
      icon: 'roundRect',
      itemWidth: 16,
      itemHeight: 3,
      itemGap: 12,
      textStyle: { color: c.text, fontSize: 10.5, fontFamily: 'Outfit' },
      data: legendNames.value,
      pageIconColor: c.green,
      pageTextStyle: { color: c.text },
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      backgroundColor: c.tooltipBg,
      borderColor: c.split,
      borderWidth: 1,
      padding: [9, 11],
      textStyle: { color: c.tooltipText, fontSize: 11, fontFamily: 'Outfit' },
      axisPointer: { type: 'line', lineStyle: { color: c.green, opacity: 0.4, type: 'dashed' } },
      formatter: (params) => tooltipHtml(params),
    },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: xLabels.value,
      axisLine: { lineStyle: { color: c.axis } },
      axisTick: { show: false },
      axisLabel: {
        color: c.text,
        fontSize: 10,
        fontFamily: 'Outfit',
        interval: (index) => index % 4 === 0,
        formatter: (value) => value,
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      name: 'kW',
      nameTextStyle: { color: c.text, fontSize: 10, fontFamily: 'Outfit', padding: [0, 0, 0, -26] },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: c.split } },
      axisLabel: {
        color: c.text,
        fontSize: 10,
        fontFamily: 'Outfit',
        formatter: (value) => nf(value, 1),
      },
    },
    series: chartSeries.value,
  }
})

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;',
  })[character])
}

function tooltipRows(index) {
  const rows = []
  if (index < 0) return rows
  if (view.value === 'site') {
    rows.push({ name: 'PV-Leistung', value: `${nf(kw(values.value[index]?.pv_power), 2)} kW`, color: chartColors.value.green })
    if (hasActualSite.value) rows.push({ name: 'Ist', value: `${nf(kw(values.value[index]?.actual_power), 2)} kW`, color: chartColors.value.actual })
    rows.push({ name: 'Wolkenloser Himmel', value: `${nf(kw(values.value[index]?.pv_power_clearsky), 2)} kW`, color: chartColors.value.grey })
    if (showVariability.value && aggregateBand.value) {
      rows.push({
        name: 'Variabilität',
        value: `${nf(aggregateBand.value.min[index], 2)} – ${nf(aggregateBand.value.max[index], 2)} kW`,
        color: '#86efac',
      })
    }
  } else if (view.value === 'inverter') {
    for (const inv of visibleInverters.value) {
      const row = dayInverterData.value.get(inv.id)?.[index]
      rows.push({ name: inv.name, value: `${nf(kw(row?.pv_power), 2)} kW`, color: inv.color })
    }
    if (hasClip.value && Number(clipPoints.value.find((p) => p.time === xLabels.value[index])?.clipped) > 0) {
      rows.push({
        name: 'Abregelung',
        value: `${nf(clipPoints.value.find((p) => p.time === xLabels.value[index]).clipped, 2)} kW`,
        color: '#f59e0b',
      })
    }
    const clearValue = selectedInverterId.value === 'all'
      ? values.value[index]?.pv_power_clearsky
      : dayInverterData.value.get(selectedInverterId.value)?.[index]?.pv_power_clearsky
    rows.push({ name: 'Wolkenloser Himmel', value: `${nf(kw(clearValue), 2)} kW`, color: chartColors.value.grey })
    if (hasActualSite.value && selectedInverterId.value === 'all') {
      rows.push({ name: 'Ist', value: `${nf(kw(values.value[index]?.actual_power), 2)} kW`, color: chartColors.value.actual })
    } else if (selectedInverterHasActual.value) {
      const actual = dayInverterData.value.get(selectedInverterId.value)?.[index]?.actual_power
      rows.push({ name: 'Ist', value: `${nf(kw(actual), 2)} kW`, color: chartColors.value.actual })
    }
  } else {
    for (const mppt of visibleMppts.value) {
      const row = dayStringData.value.get(mppt.id)?.[index]
      rows.push({ name: mppt.name, value: `${nf(kw(row?.pv_power_dc), 2)} kW`, color: mppt.color })
    }
    rows.push({ name: 'Wolkenloser Himmel', value: `${nf(kw(values.value[index]?.pv_power_clearsky), 2)} kW`, color: chartColors.value.grey })
  }
  return rows
}

function tooltipHtml(params) {
  const index = params?.[0]?.dataIndex ?? -1
  const time = xLabels.value[index] || ''
  const rows = tooltipRows(index)
  return `
    <div style="min-width:160px">
      <div style="font-weight:600;margin-bottom:6px;font-size:11.5px">${escapeHtml(props.date.split('-').reverse().join('.'))} · ${escapeHtml(time)} Uhr</div>
      ${rows.map((row) => `
        <div style="display:flex;align-items:center;justify-content:space-between;gap:16px;margin-top:3px">
          <span style="display:flex;align-items:center;gap:6px;opacity:.85"><span style="width:7px;height:7px;border-radius:2px;background:${row.color}"></span>${escapeHtml(row.name)}</span>
          <span style="font-weight:600;font-variant-numeric:tabular-nums">${escapeHtml(row.value)}</span>
        </div>`).join('')}
    </div>`
}

watch([view], () => {
  if (view.value === 'inverter' && selectedInverterId.value !== 'all' && !inverterOptions.value.some((i) => i.id === selectedInverterId.value)) {
    selectedInverterId.value = 'all'
  }
  if (view.value === 'mppt' && selectedMpptId.value !== 'all' && !mpptOptions.value.some((m) => m.id === selectedMpptId.value)) {
    selectedMpptId.value = 'all'
  }
})
</script>

<template>
  <section class="card overflow-hidden">
    <div class="flex flex-col gap-3 border-b border-line/70 px-4 py-3.5 sm:px-5 lg:flex-row lg:items-center lg:justify-between">
      <div class="min-w-0">
        <div class="flex items-center gap-2">
          <h2 class="text-[15px] font-semibold tracking-tight text-ink">Leistung</h2>
          <span class="badge-neutral hidden sm:inline-flex">{{ title }}</span>
        </div>
        <p class="mt-0.5 truncate text-[11px] text-faint">{{ formatDateLong(date) }} · 15-Minuten-Werte</p>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <div class="segmented" role="group" aria-label="Ansicht wählen">
          <button type="button" :aria-pressed="view === 'site'" @click="view = 'site'">Anlage</button>
          <button type="button" :aria-pressed="view === 'inverter'" @click="view = 'inverter'">je Wechselrichter</button>
          <button type="button" :aria-pressed="view === 'mppt'" @click="view = 'mppt'">je MPPT</button>
        </div>
        <select v-if="view === 'inverter'" v-model="selectedInverterId" class="select !w-auto !py-1.5 text-xs" aria-label="Wechselrichter auswählen">
          <option value="all">Alle Wechselrichter</option>
          <option v-for="inv in inverterOptions" :key="inv.id" :value="inv.id">{{ inv.name }}</option>
        </select>
        <select v-else-if="view === 'mppt'" v-model="selectedMpptId" class="select !w-auto !py-1.5 text-xs" aria-label="MPPT auswählen">
          <option value="all">Alle MPPT</option>
          <option v-for="mppt in mpptOptions" :key="mppt.id" :value="mppt.id">{{ mppt.name }}</option>
        </select>
        <label
          v-if="view !== 'mppt'"
          class="flex items-center gap-1.5 rounded-lg border border-line bg-raised/60 px-2.5 py-1.5 text-[11px] font-medium text-muted"
          title="Unsicherheitsband aus Wetter-Ensemble"
        >
          <input v-model="showVariability" type="checkbox" class="h-3.5 w-3.5 rounded accent-accent-600" />
          Variabilität
        </label>
      </div>
    </div>

    <div v-if="!values.length" class="flex h-64 flex-col items-center justify-center gap-2 text-center text-faint">
      <AppIcon name="chart" :size="28" />
      <p class="text-sm font-medium">Keine Leistungswerte für diesen Tag.</p>
    </div>
    <div v-else class="px-1.5 pb-2 pt-2 sm:px-3">
      <BaseChart :option="chartOption" :height="338" />
    </div>

    <div v-if="hasClip && view === 'inverter'" class="flex items-center gap-2 border-t border-line/60 bg-amber-50/60 px-4 py-2 text-[10.5px] text-amber-800 dark:bg-amber-950/20 dark:text-amber-300">
      <span class="inline-block h-0 w-0 border-x-[5px] border-b-[8px] border-x-transparent border-b-amber-500" />
      Abregelung: Die Wechselrichter erreichen ihr AC-Limit. Die Marker zeigen betroffene Viertelstunden.
    </div>
  </section>
</template>

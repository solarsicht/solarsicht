<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import BaseChart from '@/components/BaseChart.vue'
import { useSiteStore } from '@/stores/site'
import { useDarkMode } from '@/composables/useDarkMode'
import { api } from '@/lib/api'
import {
  actionTone,
  chargeActionHint,
  chargeActionLabel,
  formatCt,
  formatDayHour,
  formatEuro,
  formatKwh,
} from '@/lib/chargePlan'

const emit = defineEmits(['open-settings'])
const { state } = useSiteStore()
const { chartColors } = useDarkMode()

const plan = ref(null)
const loading = ref(false)
const error = ref('')
let timer = null

const site = computed(() => state.site)
const enabled = computed(() => Boolean(site.value?.charge_plan?.enabled))
const hours = computed(() => (Array.isArray(plan.value?.hours) ? plan.value.hours : []))
const current = computed(() => plan.value?.current || null)
const today = computed(() => plan.value?.today || {})
const tomorrow = computed(() => plan.value?.tomorrow || {})
const warnings = computed(() => (Array.isArray(plan.value?.warnings) ? plan.value.warnings : []))
const hasPlan = computed(() => plan.value?.status === 'ok' && hours.value.length > 0)
const timezone = computed(() => plan.value?.timezone || site.value?.timezone || 'Europe/Vienna')

const actionWindows = computed(() => {
  const groups = []
  for (const row of hours.value) {
    const action = String(row.action || 'normal')
    if (action === 'normal') continue
    const last = groups[groups.length - 1]
    if (last && last.action === action && last.rows[last.rows.length - 1].hour + 1 === row.hour && last.rows[last.rows.length - 1].date === row.date) {
      last.rows.push(row)
    } else {
      groups.push({ action, rows: [row] })
    }
  }
  return groups.map((group) => ({
    ...group,
    start: group.rows[0].stunde,
    end: group.rows[group.rows.length - 1].stunde,
    label: group.action,
  }))
})

const chartOption = computed(() => {
  const colors = chartColors.value
  const labels = hours.value.map((row) => formatDayHour(row.stunde, timezone.value))
  const priceData = hours.value.map((row) => ({
    value: Number(row.price_ct_kwh || 0),
    itemStyle: { color: actionTone(row.action).bar, borderRadius: [3, 3, 0, 0] },
    action: row.action,
  }))
  const pvData = hours.value.map((row) => Number(row.pv_kwh || 0))
  const socData = hours.value.map((row) => Number(row.target_soc_pct || 0))
  const autoData = hours.value
    .map((row, index) => (row.auto_laden ? [index, Number(row.target_soc_pct || 0)] : null))
    .filter(Boolean)

  const markAreas = actionWindows.value.map((window) => {
    const startIndex = hours.value.findIndex((row) => row.stunde === window.start)
    const endIndex = hours.value.findIndex((row) => row.stunde === window.end)
    const color = window.action === 'netz_laden'
      ? 'rgba(22, 163, 74, 0.12)'
      : window.action === 'halten'
        ? 'rgba(245, 158, 11, 0.12)'
        : 'rgba(220, 38, 38, 0.10)'
    return [
      {
        name: chargeActionLabel(window.action),
        xAxis: labels[startIndex],
        itemStyle: { color },
      },
      { xAxis: labels[endIndex] },
    ]
  })

  return {
    animationDuration: 350,
    color: [colors.green, '#0ea5e9', '#8b5cf6'],
    grid: { left: 44, right: 50, top: 42, bottom: 34 },
    legend: {
      top: 0,
      textStyle: { color: colors.text, fontSize: 10 },
      itemWidth: 12,
      itemHeight: 8,
      data: ['Preis', 'PV-Prognose', 'Geplanter SOC', 'Auto laden'],
    },
    tooltip: {
      trigger: 'axis',
      backgroundColor: colors.tooltipBg,
      borderColor: colors.axis,
      textStyle: { color: colors.tooltipText, fontSize: 11 },
      formatter(params) {
        const index = params?.[0]?.dataIndex ?? 0
        const row = hours.value[index] || {}
        const parts = [
          `<strong>${formatDayHour(row.stunde, timezone.value)}</strong>`,
          `${chargeActionLabel(row.action)} · ${Number(row.price_ct_kwh || 0).toFixed(1)} ct/kWh`,
          `PV ${formatKwh(row.pv_kwh)} · Last ${formatKwh(row.last_kwh)}`,
          `Akku-Ziel ${Math.round(Number(row.target_soc_pct || 0))} %`,
        ]
        if (row.auto_laden) parts.push(`Auto ${formatKwh(row.auto_kwh)}`)
        return parts.join('<br/>')
      },
    },
    xAxis: {
      type: 'category',
      data: labels,
      axisLabel: { color: colors.text, fontSize: 9, interval: Math.max(0, Math.floor(labels.length / 12)) },
      axisLine: { lineStyle: { color: colors.axis } },
      axisTick: { show: false },
    },
    yAxis: [
      {
        type: 'value',
        name: 'ct/kWh',
        nameTextStyle: { color: colors.text, fontSize: 9 },
        axisLabel: { color: colors.text, fontSize: 9 },
        splitLine: { lineStyle: { color: colors.split } },
      },
      {
        type: 'value',
        name: 'kWh',
        nameTextStyle: { color: colors.text, fontSize: 9 },
        axisLabel: { color: colors.text, fontSize: 9 },
        splitLine: { show: false },
      },
      {
        type: 'value',
        name: 'SOC %',
        min: 0,
        max: 100,
        nameTextStyle: { color: colors.text, fontSize: 9 },
        axisLabel: { color: colors.text, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    series: [
      {
        name: 'Preis',
        type: 'bar',
        data: priceData,
        yAxisIndex: 0,
        barMaxWidth: 18,
        markArea: { silent: true, data: markAreas },
        z: 2,
      },
      {
        name: 'PV-Prognose',
        type: 'line',
        data: pvData,
        yAxisIndex: 1,
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, color: '#0ea5e9' },
        areaStyle: { color: 'rgba(14, 165, 233, 0.10)' },
        z: 3,
      },
      {
        name: 'Geplanter SOC',
        type: 'line',
        data: socData,
        yAxisIndex: 2,
        smooth: false,
        symbol: 'none',
        lineStyle: { width: 2.5, color: '#8b5cf6' },
        z: 4,
      },
      {
        name: 'Auto laden',
        type: 'scatter',
        data: autoData,
        yAxisIndex: 2,
        symbol: 'pin',
        symbolSize: 15,
        itemStyle: { color: '#f97316' },
        z: 5,
      },
    ],
  }
})

async function load(refresh = false) {
  if (!enabled.value) {
    plan.value = null
    return
  }
  loading.value = true
  error.value = ''
  try {
    plan.value = await api.get(`charge-plan${refresh ? '?refresh=true' : ''}`, { timeout: 20000 })
  } catch (cause) {
    error.value = cause?.message || 'Ladeplan konnte nicht geladen werden.'
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  // Beim Öffnen einmal frisch rechnen, damit geänderte Einstellungen sofort
  // sichtbar sind. Der Preis-Cache verhindert dabei unnötige Netzabrufe.
  load(true)
  timer = setInterval(() => load(), 60 * 1000)
})
onBeforeUnmount(() => {
  if (timer !== null) clearInterval(timer)
})
</script>

<template>
  <div class="space-y-3.5">
    <div v-if="!enabled" class="card p-5">
      <div class="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div class="flex items-start gap-3">
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-orange-50 text-orange-700 dark:bg-orange-900/30 dark:text-orange-300">
            <AppIcon name="bolt" :size="19" />
          </span>
          <div>
            <h2 class="text-[15px] font-semibold text-ink">Strompreis & Ladeplan</h2>
            <p class="mt-1 max-w-2xl text-[11.5px] leading-relaxed text-muted">
              Der tägliche Ladeplan ist ausgeschaltet. Wenn du ihn einschaltest,
              berechnet SolarSicht Empfehlungen für Akku, Netzladung und E-Auto –
              gesteuert wird nichts automatisch.
            </p>
          </div>
        </div>
        <button type="button" class="btn-primary btn-sm shrink-0" @click="emit('open-settings')">
          <AppIcon name="settings" :size="14" />
          Einstellungen öffnen
        </button>
      </div>
    </div>

    <template v-else>
      <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p class="section-eyebrow">Dynamischer Tarif</p>
          <h2 class="mt-1 text-lg font-semibold tracking-tight text-ink">Strompreis & Ladeplan</h2>
          <p class="mt-1 text-[11px] text-faint">
            Empfehlung, keine Steuerung. Die Ausführung übernimmt deine Automation.
          </p>
        </div>
        <div class="flex shrink-0 items-center gap-2">
          <button type="button" class="btn-secondary btn-sm" :disabled="loading" @click="load(true)">
            <AppIcon name="refresh" :size="14" :class="loading ? 'animate-spin' : ''" />
            Aktualisieren
          </button>
          <button type="button" class="btn-ghost btn-sm" @click="emit('open-settings')">
            <AppIcon name="settings" :size="14" />
            Einstellungen
          </button>
        </div>
      </div>

      <div v-if="error" class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-[12px] leading-relaxed text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-300">
        <AppIcon name="alert" :size="15" class="mt-0.5 shrink-0" />
        <span>{{ error }}</span>
      </div>

      <div v-if="loading && !plan" class="card p-5">
        <div class="h-4 w-48 animate-pulse rounded bg-line" />
        <div class="mt-3 h-44 animate-pulse rounded-xl bg-raised" />
      </div>

      <div v-else-if="!hasPlan" class="card p-5">
        <div class="flex items-start gap-3">
          <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-amber-50 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300">
            <AppIcon name="info" :size="17" />
          </span>
          <div>
            <p class="text-[13px] font-semibold text-ink">{{ plan?.summary || 'Noch kein Ladeplan verfügbar.' }}</p>
            <ul v-if="warnings.length" class="mt-2 space-y-1 text-[11px] leading-relaxed text-muted">
              <li v-for="warning in warnings" :key="warning">{{ warning }}</li>
            </ul>
            <p v-if="state.usingMock" class="mt-2 text-[11px] text-faint">
              Im Demo-Modus werden keine echten Day-Ahead-Preise geladen.
            </p>
          </div>
        </div>
      </div>

      <template v-else>
        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <div class="card p-4">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-faint">Jetzt</p>
            <p class="mt-1 text-[20px] font-semibold tracking-tight text-ink">{{ formatCt(current?.price_ct_kwh) }}<span class="text-[11px] font-normal text-faint">/kWh</span></p>
            <p class="mt-1 text-[11px] text-muted">{{ plan?.source || 'Day-Ahead' }}<span v-if="plan?.is_fallback"> · Näherung</span></p>
          </div>
          <div class="card p-4">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-faint">Empfehlung jetzt</p>
            <span class="mt-1 inline-flex rounded-full px-2 py-1 text-[11px] font-semibold" :class="actionTone(current?.action).badge">
              {{ chargeActionLabel(current?.action) }}
            </span>
            <p class="mt-1 text-[11px] leading-relaxed text-muted">{{ chargeActionHint(current?.action) }}</p>
          </div>
          <div class="card p-4">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-faint">Akku-Ziel nach dieser Stunde</p>
            <p class="mt-1 text-[20px] font-semibold tracking-tight text-ink">{{ Math.round(Number(current?.target_soc_pct || 0)) }} %</p>
            <p class="mt-1 text-[11px] text-muted">Auto laden: {{ current?.auto_laden ? 'ja' : 'nein' }}</p>
          </div>
          <div class="card p-4">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-faint">Ersparnis im Plan</p>
            <p class="mt-1 text-[20px] font-semibold tracking-tight" :class="Number(plan?.totals?.savings_eur || 0) >= 0 ? 'text-accent-700 dark:text-accent-300' : 'text-red-600 dark:text-red-400'">
              {{ formatEuro(plan?.totals?.savings_eur) }}
            </p>
            <p class="mt-1 text-[11px] text-muted">Heute {{ formatEuro(plan?.savings_today_eur) }} · Morgen {{ plan?.tomorrow?.available === false ? 'Preise fehlen' : formatEuro(plan?.savings_tomorrow_eur) }}</p>
          </div>
        </div>

        <div class="card p-4 sm:p-5">
          <div class="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <h3 class="text-[13px] font-semibold text-ink">Was der Plan empfiehlt</h3>
              <p class="mt-1 max-w-3xl text-[12px] leading-relaxed text-muted">{{ plan.summary }}</p>
            </div>
            <span class="badge-green shrink-0">bis {{ formatDayHour(plan.known_until, timezone) }}</span>
          </div>
          <ul v-if="warnings.length" class="mt-3 space-y-1.5 border-t border-line/70 pt-3 text-[11px] leading-relaxed text-amber-700 dark:text-amber-300">
            <li v-for="warning in warnings" :key="warning" class="flex items-start gap-1.5">
              <AppIcon name="alert" :size="12" class="mt-0.5 shrink-0" />
              <span>{{ warning }}</span>
            </li>
          </ul>
        </div>

        <div class="card p-3 sm:p-4">
          <div class="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
            <h3 class="text-[13px] font-semibold text-ink">Preis, PV und geplanter Akku</h3>
            <div class="flex flex-wrap items-center gap-2 text-[10px] text-faint">
              <span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-full bg-accent-500" /> Netz laden</span>
              <span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-full bg-amber-400" /> Halten</span>
              <span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-full bg-red-500" /> Entladen</span>
              <span class="inline-flex items-center gap-1"><span class="h-2 w-2 rounded-full bg-orange-500" /> Auto</span>
            </div>
          </div>
          <BaseChart :option="chartOption" :height="320" :loading="loading" />
        </div>

        <div class="card overflow-hidden">
          <div class="flex flex-wrap items-center justify-between gap-2 border-b border-line/70 px-4 py-3">
            <h3 class="text-[13px] font-semibold text-ink">Stundenplan</h3>
            <p class="text-[10.5px] text-faint">
              {{ Array.isArray(plan.hours) ? plan.hours.length : 0 }} Stunden ·
              {{ plan.load_profile_source || 'Standardprofil' }}
            </p>
          </div>
          <div class="max-h-[460px] overflow-auto">
            <table class="w-full min-w-[660px] text-left text-[11px]">
              <thead class="sticky top-0 z-10 bg-card text-[10px] uppercase tracking-wide text-faint">
                <tr>
                  <th class="px-4 py-2 font-semibold">Zeit</th>
                  <th class="px-3 py-2 font-semibold">Aktion</th>
                  <th class="px-3 py-2 text-right font-semibold">Preis</th>
                  <th class="px-3 py-2 text-right font-semibold">PV</th>
                  <th class="px-3 py-2 text-right font-semibold">Last</th>
                  <th class="px-3 py-2 text-right font-semibold">Netz / Akku</th>
                  <th class="px-3 py-2 text-right font-semibold">Ziel-SOC</th>
                  <th class="px-4 py-2 text-center font-semibold">Auto</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="row in hours"
                  :key="row.stunde"
                  class="border-t border-line/50 transition hover:bg-raised/50"
                  :class="row.stunde === current?.stunde ? 'bg-accent-50/60 dark:bg-accent-900/15' : ''"
                >
                  <td class="whitespace-nowrap px-4 py-2 font-medium text-ink">{{ formatDayHour(row.stunde, timezone) }}</td>
                  <td class="px-3 py-2">
                    <span class="inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold" :class="actionTone(row.action).badge">
                      {{ chargeActionLabel(row.action) }}
                    </span>
                  </td>
                  <td class="px-3 py-2 text-right text-muted">{{ formatCt(row.price_ct_kwh) }}</td>
                  <td class="px-3 py-2 text-right text-muted">{{ formatKwh(row.pv_kwh) }}</td>
                  <td class="px-3 py-2 text-right text-muted">{{ formatKwh(row.last_kwh) }}</td>
                  <td class="px-3 py-2 text-right text-muted">
                    <span v-if="Number(row.grid_charge_kwh) > 0" class="text-accent-700 dark:text-accent-300">+{{ formatKwh(row.grid_charge_kwh) }}</span>
                    <span v-else-if="Number(row.discharge_kwh) > 0" class="text-red-600 dark:text-red-400">−{{ formatKwh(row.discharge_kwh) }}</span>
                    <span v-else>–</span>
                  </td>
                  <td class="px-3 py-2 text-right font-medium text-ink">{{ Math.round(Number(row.target_soc_pct || 0)) }} %</td>
                  <td class="px-4 py-2 text-center">
                    <span v-if="row.auto_laden" class="inline-flex rounded-full bg-orange-50 px-2 py-0.5 text-[10px] font-semibold text-orange-700 dark:bg-orange-900/30 dark:text-orange-300">
                      {{ formatKwh(row.auto_kwh) }}
                    </span>
                    <span v-else class="text-faint">–</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="grid gap-3 sm:grid-cols-3">
          <div class="card p-4">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-faint">Heute</p>
            <p class="mt-1 text-[17px] font-semibold text-ink">{{ formatEuro(today.cost_plan_eur) }}</p>
            <p class="mt-1 text-[10.5px] leading-relaxed text-muted">ohne Plan {{ formatEuro(today.cost_without_plan_eur) }} · Netzladung {{ formatKwh(today.grid_charge_kwh) }}</p>
          </div>
          <div class="card p-4">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-faint">Morgen</p>
            <p class="mt-1 text-[17px] font-semibold text-ink">{{ plan.tomorrow?.available === false ? 'Preise fehlen' : formatEuro(tomorrow.cost_plan_eur) }}</p>
            <p class="mt-1 text-[10.5px] leading-relaxed text-muted">ohne Plan {{ formatEuro(tomorrow.cost_without_plan_eur) }} · Netzladung {{ formatKwh(tomorrow.grid_charge_kwh) }}</p>
          </div>
          <div class="card p-4">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-faint">Günstigstes Fenster</p>
            <p class="mt-1 text-[17px] font-semibold text-ink">{{ plan.cheapest_window?.label || '–' }}</p>
            <p class="mt-1 text-[10.5px] leading-relaxed text-muted">Ø {{ formatCt(plan.cheapest_window?.avg_ct_kwh) }}/kWh · Auto und Netzladung orientieren sich daran.</p>
          </div>
        </div>

        <p class="px-1 pt-1 text-center text-[10px] leading-relaxed text-faint">
          SolarSicht sendet keine Schaltbefehle. Netzladung muss am Wechselrichter
          freigegeben sein; die Ausführung erfolgt über deine Automation.
        </p>
      </template>
    </template>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import BaseChart from '@/components/BaseChart.vue'
import {
  MONTH_LABELS,
  formatEur,
  formatKwh,
  formatPercent,
} from '@/lib/planning.js'

const props = defineProps({
  result: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
  plannedKwp: { type: Number, default: 0 },
  plannedModules: { type: Number, default: 0 },
  moduleWp: { type: Number, default: 410 },
  targetKwp: { type: Number, default: 0 },
  inverterInfo: { type: Object, default: null },
  occupiedKwp: { type: Number, default: 0 },
  occupiedSurfaces: { type: Number, default: 0 },
  applying: { type: Boolean, default: false },
  demo: { type: Boolean, default: false },
  stringShadowNotes: { type: Array, default: () => [] },
})
const emit = defineEmits(['refresh', 'apply', 'go-modules', 'print'])

const variants = computed(() => props.result?.variants || [])
const recommendation = computed(() => props.result?.recommendation || null)
const load = computed(() => props.result?.inputs?.load || {})
const backup = computed(() => props.result?.backup || null)
const backupRecommendedKw = computed(() => Number(
  backup.value?.recommended_inverter_backup_kw || 0
))
const inverterAcKw = computed(() => Number(props.inverterInfo?.acPowerKw || 0))
const backupFitsInverter = computed(() => (
  inverterAcKw.value > 0
  && backupRecommendedKw.value > 0
  && backupRecommendedKw.value <= inverterAcKw.value + 0.05
))
const economics = computed(() => props.result?.economics || null)
const existingPv = computed(() => props.result?.existing_pv || null)
const existingActive = computed(() => Boolean(existingPv.value?.present))
const existingPathways = computed(() => existingPv.value?.pathways || [])
const existingRecommendation = computed(() => existingPv.value?.recommendation || null)
const existingChecklist = computed(() => existingPv.value?.checklist || [])
const existingGridApproval = computed(() => existingPv.value?.grid_approval || null)
const gridRegistration = computed(() => props.result?.grid_registration || null)
const planningChecklist = computed(() => props.result?.checklist || [])
const curtailment = computed(() => props.result?.curtailment || null)
// Inselanlage: „Netzbezug“ ist dort Ersatzstrom (Generator), Einspeisung gibt es nicht.
const offGrid = computed(() => Boolean(props.result?.off_grid))
const importLabel = computed(() => (offGrid.value ? 'Ersatzstrom' : 'Netzbezug'))
const pvOnly = computed(() => economics.value?.pv_only || null)
const totalPackage = computed(() => economics.value?.total_package || null)
const hotWater = computed(() => props.result?.hot_water || null)
const bufferActive = computed(() => Boolean(hotWater.value?.buffer_mode))
const bufferHeatingActive = computed(() => Boolean(
  hotWater.value?.buffer_heating_enabled
  && Number(hotWater.value?.heating_demand_kwh) > 0
))
const pvHeatHeating = computed(() => Number(hotWater.value?.pv_heat_heating_kwh || 0))
const pvHeatDhw = computed(() => Number(
  hotWater.value?.pv_heat_dhw_kwh ?? hotWater.value?.pv_heat_kwh ?? 0
))
const heatPumpFuel = computed(() => props.result?.heat_pump_fuel || null)
const boilerUsefulKwh = computed(() => Number(
  hotWater.value?.boiler_useful_kwh ?? hotWater.value?.useful_heat_kwh ?? 0
))
const fuelSavedPct = computed(() => Number(hotWater.value?.fuel_saved_pct || 0))
const mobility = computed(() => props.result?.mobility || null)
const hotWaterActive = computed(() => Boolean(
  hotWater.value?.configured
  && Number(hotWater.value?.demand_kwh) > 0
  && (
    hotWater.value?.device !== 'none'
    || Number(hotWater.value?.pv_heat_kwh) > 0
    || Number(hotWater.value?.solar_heat_kwh) > 0
  )
))
const solarActive = computed(() => Boolean(
  hotWater.value?.solar_configured || Number(hotWater.value?.solar_heat_kwh) > 0
))
const mobilityActive = computed(() => Boolean(
  mobility.value?.active && mobility.value?.fuel && mobility.value.fuel !== 'none'
))
const mobilityFuelCost = computed(() => Number(
  mobility.value?.fuel_cost_eur ?? mobility.value?.fuelCost ?? 0
))
const mobilityLiters = computed(() => Number(
  mobility.value?.fuel_liters_year ?? mobility.value?.liters ?? 0
))
const mobilityLabel = computed(() => mobility.value?.fuel_label
  || mobility.value?.label || 'Kraftstoff')
const evPvShare = computed(() => Number(
  props.result?.ev_pv_share ?? mobility.value?.pv_share ?? 0
))

function paybackText(value) {
  return value === null || value === undefined ? '> 20 Jahre' : `${rounded(value)} Jahre`
}
const targetModules = computed(() => (
  props.targetKwp > 0 ? Math.ceil(props.targetKwp * 1000 / Math.max(1, props.moduleWp)) : 0
))
const modulesToTarget = computed(() => Math.max(0, targetModules.value - props.plannedModules))
const targetReached = computed(() => props.targetKwp > 0 && props.plannedKwp >= props.targetKwp - 0.05)

const chartOption = computed(() => {
  const curves = props.result?.curves || []
  const allPv = [...new Set(curves.flatMap((curve) => (
    (curve.points || []).map((point) => Number(point.pv_kwp) || 0)
  )))].sort((a, b) => a - b)
  return {
    color: ['#16a34a', '#0ea5e9', '#f59e0b', '#8b5cf6', '#ef4444', '#64748b'],
    tooltip: {
      trigger: 'axis',
      valueFormatter: (value) => `${Number(value).toFixed(1)} %`,
    },
    legend: { type: 'scroll', bottom: 0, textStyle: { fontSize: 10 } },
    grid: { left: 44, right: 16, top: 24, bottom: 54 },
    xAxis: {
      type: 'category',
      name: 'PV (kWp)',
      nameLocation: 'middle',
      nameGap: 26,
      data: allPv.map((value) => Number(value).toLocaleString('de-DE')),
      axisLabel: { fontSize: 10 },
    },
    yAxis: {
      type: 'value',
      name: 'Autarkie (%)',
      min: 0,
      max: 100,
      axisLabel: { fontSize: 10 },
      splitLine: { lineStyle: { opacity: 0.25 } },
    },
    series: curves.map((curve) => {
      const byPv = new Map((curve.points || []).map((point) => [Number(point.pv_kwp), point]))
      return {
        name: `${Number(curve.battery_kwh).toLocaleString('de-DE')} kWh`,
        type: 'line',
        smooth: true,
        showSymbol: false,
        data: allPv.map((pv) => {
          const point = byPv.get(pv)
          return point ? Math.round(Number(point.autarky) * 1000) / 10 : null
        }),
      }
    }),
  }
})

const monthlyOption = computed(() => {
  const monthly = props.result?.monthly || []
  return {
    color: ['#16a34a', '#64748b', '#ef4444', '#0ea5e9', '#f59e0b', '#a855f7'],
    tooltip: { trigger: 'axis', valueFormatter: (value) => `${Number(value).toFixed(0)} kWh` },
    legend: { bottom: 0, textStyle: { fontSize: 10 } },
    grid: { left: 44, right: 12, top: 18, bottom: 46 },
    xAxis: {
      type: 'category',
      data: MONTH_LABELS,
      axisLabel: { fontSize: 10 },
    },
    yAxis: { type: 'value', name: 'kWh', axisLabel: { fontSize: 10 } },
    series: [
      { name: 'PV', type: 'bar', data: monthly.map((item) => item.pv_kwh) },
      { name: 'Last', type: 'bar', data: monthly.map((item) => item.load_kwh) },
      { name: importLabel.value, type: 'line', data: monthly.map((item) => item.import_kwh) },
      ...(offGrid.value ? [] : [{ name: 'Einspeisung', type: 'line', data: monthly.map((item) => item.export_kwh) }]),
      ...(hotWaterActive.value ? [
        ...(solarActive.value ? [
          {
            name: 'Warmwasser Solarthermie',
            type: 'line',
            smooth: true,
            data: monthly.map((item) => item.dhw_solar_kwh || 0),
          },
        ] : []),
        {
          name: 'Warmwasser aus PV',
          type: 'line',
          smooth: true,
          data: monthly.map((item) => item.dhw_pv_kwh || 0),
        },
        ...(bufferHeatingActive.value ? [
          {
            name: 'PV-Wärme Heizung',
            type: 'line',
            smooth: true,
            data: monthly.map((item) => item.dhw_heat_pv_kwh || 0),
          },
        ] : []),
        {
          name: 'Warmwasser Kessel',
          type: 'line',
          smooth: true,
          lineStyle: { type: 'dashed' },
          data: monthly.map((item) => item.dhw_boiler_kwh || 0),
        },
      ] : []),
    ],
  }
})

const priceComparison = computed(() => props.result?.price_comparison || null)
const priceActive = computed(() => Boolean(priceComparison.value?.enabled))
const priceScenarios = computed(() => priceComparison.value?.scenarios || [])
const winterDay = computed(() => priceComparison.value?.winter_day || null)
const priceSavings = computed(() => Number(priceComparison.value?.savings_vs_fixed_eur || 0))
const priceWorthIt = computed(() => Boolean(priceComparison.value?.worth_it))
const priceEvSources = computed(() => priceComparison.value?.ev_sources || null)

const winterOption = computed(() => {
  const day = winterDay.value
  if (!day) return null
  return {
    color: ['#f59e0b', '#16a34a', '#64748b', '#0ea5e9', '#8b5cf6'],
    tooltip: { trigger: 'axis' },
    legend: { bottom: 0, textStyle: { fontSize: 10 } },
    grid: { left: 46, right: 46, top: 20, bottom: 46 },
    xAxis: {
      type: 'category',
      data: (day.hours || []).map((hour) => `${String(hour).padStart(2, '0')}:00`),
      axisLabel: { fontSize: 9, interval: 2 },
    },
    yAxis: [
      { type: 'value', name: 'ct/kWh', axisLabel: { fontSize: 9 } },
      { type: 'value', name: 'kWh', axisLabel: { fontSize: 9 } },
      { type: 'value', name: 'SOC %', min: 0, max: 100, axisLabel: { fontSize: 9 } },
    ],
    series: [
      {
        name: 'Endpreis',
        type: 'line',
        smooth: true,
        yAxisIndex: 0,
        data: day.price_ct_kwh || [],
      },
      {
        name: 'PV',
        type: 'bar',
        yAxisIndex: 1,
        data: day.pv_kwh || [],
      },
      {
        name: 'Last',
        type: 'line',
        yAxisIndex: 1,
        lineStyle: { type: 'dashed' },
        data: day.load_kwh || [],
      },
      {
        name: 'Netzladung Akku',
        type: 'bar',
        yAxisIndex: 1,
        data: day.grid_charge_kwh || [],
      },
      {
        name: 'Akku-SOC (%)',
        type: 'line',
        yAxisIndex: 2,
        lineStyle: { width: 2, type: 'dotted' },
        data: (day.soc || []).map((value) => Math.round(Number(value) * 1000) / 10),
      },
    ],
  }
})

function rounded(value, digits = 1) {
  return Number(value || 0).toLocaleString('de-DE', { maximumFractionDigits: digits })
}

function cardTitle(item) {
  return item?.label || 'Variante'
}

function variantBadge(item) {
  if (item?.is_recommended) return 'Empfehlung für dein Ziel'
  if (item?.key === 'backup') return 'Ersatzstrom'
  return ''
}

function cardAccent(item) {
  if (item?.is_recommended) return 'border-accent-400 bg-accent-50/60 dark:border-accent-700 dark:bg-accent-900/15'
  return 'border-line bg-card'
}

function pathwayAccent(item) {
  if (item?.is_recommended) return 'border-accent-400 bg-accent-50/60 dark:border-accent-700 dark:bg-accent-900/15'
  return 'border-line bg-raised/20'
}

function pathwayBadge(item) {
  return item?.is_recommended ? 'Empfehlung für dein Ziel' : ''
}

// Haken nur bei der Variante, die hier angeklickt UND als Ziel gespeichert
// wurde (Ziel-kWp passt). Neue Berechnung = wieder ohne Haken.
const appliedKey = ref('')
// Nach dem Übernehmen ersetzt der Planer das Ergebnis-Objekt (gleiche Zahlen) –
// nur eine echte Neuberechnung setzt den Haken zurück.
watch(
  () => [props.result?.compute_ms, ...(props.result?.variants || []).map((v) => [v.key, v.pv_kwp, v.battery_kwh, v.npv_eur].join(':'))].join('|'),
  () => { appliedKey.value = '' },
)
function variantApplied(item) {
  return Boolean(item) && appliedKey.value === item.key
    && Math.abs(Number(item.pv_kwp || 0) - Number(props.targetKwp || 0)) < 0.05
}
function applyVariant(item) {
  if (!item || props.applying) return
  appliedKey.value = item.key
  emit('apply', item)
}
</script>

<template>
  <section class="space-y-4">
    <div class="flex flex-wrap items-end justify-between gap-2">
      <div>
        <h3 class="text-sm font-semibold text-ink">Bedarf &amp; Empfehlung</h3>
        <p class="help mt-0.5">
          Deine Planung als Bandbreite, nicht als einzelner „optimaler“ Wert. Alle Annahmen
          findest du unten zum Aufklappen.
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <span v-if="demo" class="badge-amber">Demo – nicht gerechnet</span>
        <span v-else-if="result?.meta?.weather_fallback" class="badge-amber">Ersatzwetter</span>
        <button type="button" class="btn-secondary btn-sm" :disabled="loading" @click="emit('refresh')">
          <AppIcon :name="loading ? 'refresh' : 'activity'" :size="14" :class="loading ? 'animate-spin' : ''" />
          {{ loading ? 'Rechnet…' : 'Neu rechnen' }}
        </button>
        <button type="button" class="btn-secondary btn-sm" :disabled="loading || !result" @click="emit('print')">
          <AppIcon name="download" :size="14" />
          Drucken / PDF
        </button>
      </div>
    </div>

    <div class="rounded-xl border border-amber-300 bg-amber-50/90 p-3 text-[11.5px] leading-relaxed text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
      <p class="flex items-start gap-2 font-semibold">
        <AppIcon name="alert" :size="16" class="mt-0.5 shrink-0" />
        <span>Schätzung, ohne Gewähr.</span>
      </p>
      <p class="mt-1">
        Förderungen sind nicht berücksichtigt. Ertrag, Autarkie, Amortisation und Notstrom sind unverbindliche Schätzungen. Sie ersetzen
        keine Statik, keine Elektroplanung, keine Netzanschluss- oder Förderzusage und keine
        Rechts-, Steuer- oder Finanzberatung. Vor der Montage mit Datenblatt und Elektrofachkraft prüfen.
      </p>
    </div>

    <div
      v-if="result"
      class="rounded-2xl border border-sky-200 bg-sky-50/70 p-3 text-[11.5px] leading-relaxed text-sky-900 dark:border-sky-900/60 dark:bg-sky-950/25 dark:text-sky-100"
      data-testid="planner-inverter-summary"
    >
      <p class="flex flex-wrap items-center gap-2 font-semibold">
        <AppIcon name="modules" :size="14" class="shrink-0" />
        <span v-if="inverterInfo">Wechselrichter: {{ inverterInfo.label }}</span>
        <span v-else>Kein Wechselrichter gewählt – bitte in Schritt 4 eine Vorlage wählen.</span>
      </p>
      <p class="mt-1">
        <template v-if="occupiedKwp > 0">
          Belegt: <b>{{ rounded(occupiedKwp, 1) }} kWp</b> auf
          {{ occupiedSurfaces }} Fläche{{ occupiedSurfaces === 1 ? '' : 'n' }} – damit rechnet
          Schritt 7, auch wenn die Belegung noch nicht gespeichert ist.
        </template>
        <template v-else>
          Noch keine Module belegt. Die Simulation nimmt wie in Schritt 1 eine Südfläche mit
          35° und bis zu 20 kWp an – klar als Annahme gekennzeichnet, nicht als deine Belegung.
        </template>
      </p>
    </div>

    <div
      v-if="result && gridRegistration"
      class="rounded-xl border border-amber-300 bg-amber-50/90 p-3 text-[11.5px] leading-relaxed text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100"
      data-testid="grid-registration"
    >
      <p class="flex items-start gap-2 font-semibold">
        <AppIcon name="alert" :size="16" class="mt-0.5 shrink-0" />
        <span>Netzbetreiber: vor dem Bau anmelden</span>
      </p>
      <p class="mt-1">{{ gridRegistration.message }}</p>
      <p class="mt-1">{{ gridRegistration.country_note }}</p>
      <div v-if="planningChecklist.length" class="mt-2">
        <p class="text-[10px] font-semibold uppercase tracking-wide">Checkliste</p>
        <ul class="mt-1 space-y-0.5">
          <li v-for="item in planningChecklist" :key="item" class="flex items-start gap-1.5">
            <AppIcon name="check" :size="11" class="mt-0.5 shrink-0" />
            <span>{{ item }}</span>
          </li>
        </ul>
      </div>
      <p v-if="offGrid && curtailment" class="mt-2 font-semibold">
        Inselanlage – ungenutzter Überschuss (abgeregelt): {{ formatKwh(curtailment.curtailed_kwh, 0) }}/Jahr.
      </p>
      <p v-else-if="curtailment && curtailment.feed_in_limit_kw != null" class="mt-2 font-semibold">
        Einspeisebegrenzung {{ rounded(curtailment.feed_in_limit_kw, 1) }} kW aktiv –
        durch Einspeisebegrenzung abgeregelt:
        {{ formatKwh(curtailment.curtailed_kwh, 0) }}/Jahr und
        {{ formatEur(curtailment.loss_eur) }}/Jahr Einspeiseerlös.
      </p>
    </div>

    <div
      v-if="stringShadowNotes.length"
      class="rounded-2xl border border-sky-200 bg-sky-50/60 p-4 dark:border-sky-900/60 dark:bg-sky-950/25"
      data-testid="string-shadow-card"
    >
      <p class="section-eyebrow">Teilschatten je String</p>
      <p class="mt-1 text-[11.5px] leading-relaxed text-muted">
        Einzelne verschattete Module bremsen über die Bypass-Dioden den ganzen String – und
        ein paralleler String am selben MPPT verliert mit. Die Zahlen sind eine Größenordnung,
        kein Messwert. Nichts wird automatisch umgebaut.
      </p>
      <div
        v-for="note in stringShadowNotes"
        :key="`result-shadow-${note.key}`"
        class="mt-2 rounded-xl border border-line bg-card/80 p-2.5"
      >
        <p class="text-[11.5px] font-semibold text-ink">{{ note.text }}</p>
        <ul class="mt-1 space-y-0.5 text-[10px] leading-relaxed text-muted">
          <li v-if="note.optimizer">
            <b>1. Optimierer:</b> {{ note.optimizer.text }}
          </li>
          <li v-if="note.leaveOut">
            <b>2. Weglassen:</b> {{ note.leaveOut.text }}
          </li>
          <li v-if="note.ownMppt">
            <b>3. Eigener MPPT:</b> {{ note.ownMppt.text }}
          </li>
        </ul>
      </div>
      <p class="mt-2 text-[9.5px] leading-relaxed text-faint">
        Annahmen: Bypass-Diode, 25 % Zusatzverlust am parallelen String, 80 % Rückgewinn
        durch Optimierer. Preise und Wirkung nur als Größenordnung; vor dem Bau prüfen.
      </p>
    </div>

    <div v-if="loading" class="space-y-3 rounded-xl border border-line bg-card p-6">
      <div class="flex items-center gap-2 text-[12px] font-semibold text-ink">
        <AppIcon name="refresh" :size="16" class="animate-spin text-accent-600" />
        Wir rechnen 8.760 Stunden für dein Dach, deine Lasten und den Speicher…
      </div>
      <p class="text-[11px] leading-relaxed text-faint">
        Das kann einige Sekunden dauern. Die Simulation läuft im Backend, nicht in deinem Browser.
      </p>
    </div>

    <div v-else-if="error" class="rounded-xl border border-red-200 bg-red-50 p-4 text-[12px] leading-relaxed text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
      <p class="font-semibold">Die Simulation konnte nicht berechnet werden.</p>
      <p class="mt-1">{{ error }}</p>
      <button type="button" class="btn-secondary btn-sm mt-3" @click="emit('refresh')">Noch einmal versuchen</button>
    </div>

    <template v-else-if="result">
      <div class="grid gap-3 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,0.75fr)]">
        <div class="rounded-2xl border border-accent-300 bg-gradient-to-br from-accent-50/80 to-card p-4 dark:border-accent-800/60 dark:from-accent-900/20">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p class="section-eyebrow">Deine Empfehlung</p>
              <h4 class="mt-1 text-lg font-bold text-ink">
                {{ recommendation?.label }}
                <span v-if="recommendation?.pv_kwp" class="font-medium text-muted">
                  · {{ rounded(recommendation.pv_kwp.base) }} kWp PV
                  · {{ rounded(recommendation.battery_kwh.base) }} kWh Speicher
                </span>
              </h4>
            </div>
            <span class="badge-green">{{ result.country === 'DE' ? 'Deutschland' : 'Österreich' }}</span>
          </div>
          <p class="mt-2 text-[12px] leading-relaxed text-muted">{{ recommendation?.reason }}</p>
          <div class="mt-3 grid gap-2 sm:grid-cols-3">
            <div class="rounded-xl border border-line bg-card/80 p-2.5">
              <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Autarkie</p>
              <p class="mt-0.5 text-lg font-bold text-ink">
                {{ formatPercent(recommendation?.autarky?.base) }}
              </p>
              <p class="text-[9.5px] text-faint">
                Bandbreite {{ formatPercent(recommendation?.autarky?.low) }}–{{ formatPercent(recommendation?.autarky?.high) }}
              </p>
            </div>
            <div class="rounded-xl border border-line bg-card/80 p-2.5">
              <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">PV-Größe</p>
              <p class="mt-0.5 text-lg font-bold text-ink">
                {{ rounded(recommendation?.pv_kwp?.base) }} <span class="text-[10px] text-faint">kWp</span>
              </p>
              <p class="text-[9.5px] text-faint">
                {{ rounded(recommendation?.pv_kwp?.low) }}–{{ rounded(recommendation?.pv_kwp?.high) }} kWp
              </p>
            </div>
            <div class="rounded-xl border border-line bg-card/80 p-2.5">
              <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Speicher</p>
              <p class="mt-0.5 text-lg font-bold text-ink">
                {{ rounded(recommendation?.battery_kwh?.base) }} <span class="text-[10px] text-faint">kWh</span>
              </p>
              <p class="text-[9.5px] text-faint">
                {{ rounded(recommendation?.battery_kwh?.low) }}–{{ rounded(recommendation?.battery_kwh?.high) }} kWh
              </p>
            </div>
          </div>
          <div class="mt-3 flex flex-wrap items-center gap-2">
            <span class="chip">Bedarf {{ formatKwh(load.annual_kwh, 0) }}/Jahr</span>
            <span class="chip">Haushalt {{ formatKwh(load.household_kwh, 0) }}</span>
            <span v-if="load.ev_kwh > 0" class="chip">E-Auto {{ formatKwh(load.ev_kwh, 0) }}</span>
            <span v-if="load.heat_pump_kwh > 0" class="chip">Wärmepumpe {{ formatKwh(load.heat_pump_kwh, 0) }}</span>
            <span v-if="hotWaterActive" class="chip">Warmwasser aus PV {{ formatPercent(hotWater?.pv_share) }}</span>
            <span v-if="mobilityActive" class="chip">
              {{ mobilityLabel }} entfällt: {{ formatEur(mobilityFuelCost) }}/Jahr
              ({{ rounded(mobilityLiters, 0) }} l)
            </span>
            <span v-if="mobilityActive" class="chip">Ladestrom aus PV {{ formatPercent(evPvShare) }}</span>
            <span class="chip">Wintertag {{ rounded(load.winter_daily_kwh) }} kWh</span>
          </div>
        </div>

        <div class="rounded-2xl border border-line bg-card p-4">
          <p class="section-eyebrow">Ziel &amp; Belegung</p>
          <p class="mt-1 text-[12px] leading-relaxed text-muted">
            <template v-if="targetKwp > 0">
              Ziel: <b class="text-ink">{{ rounded(targetKwp) }} kWp</b>
              ({{ targetModules }} Module). Geplant:
              <b class="text-ink">{{ rounded(plannedKwp, 2) }} kWp</b>
              ({{ plannedModules }} Module).
            </template>
            <template v-else>
              Noch kein Ziel übernommen. Wähle unten eine Variante – dann zeigen wir dir,
              wie viele Module noch fehlen.
            </template>
          </p>
          <div v-if="targetKwp > 0" class="mt-2 rounded-xl border px-3 py-2"
            :class="targetReached
              ? 'border-accent-200 bg-accent-50/60 dark:border-accent-800/60 dark:bg-accent-900/15'
              : 'border-amber-200 bg-amber-50/70 dark:border-amber-900/60 dark:bg-amber-950/25'">
            <p class="text-[11.5px] font-semibold" :class="targetReached ? 'text-accent-800 dark:text-accent-200' : 'text-amber-800 dark:text-amber-200'">
              <template v-if="targetReached">Ziel erreicht – deine Belegung passt.</template>
              <template v-else>Noch {{ modulesToTarget }} Modul{{ modulesToTarget === 1 ? '' : 'e' }} bis zum Ziel.</template>
            </p>
            <p class="mt-0.5 text-[10px] leading-relaxed text-faint">
              Module lassen sich im Schritt „Module &amp; Verschaltung“ verschieben oder ergänzen.
            </p>
          </div>
          <button type="button" class="btn-secondary btn-sm mt-3" @click="emit('go-modules')">
            <AppIcon name="modules" :size="14" />
            Zur Modulbelegung
          </button>
        </div>
      </div>

      <div
        v-if="existingActive"
        class="rounded-2xl border border-accent-300 bg-gradient-to-br from-accent-50/60 to-card p-4 dark:border-accent-800/60 dark:from-accent-900/15"
        data-testid="existing-pv-card"
      >
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div>
            <p class="section-eyebrow">Deine Bestandsanlage – was tun?</p>
            <h4 class="mt-1 text-lg font-bold text-ink">
              {{ rounded(existingPv.kwp) }} kWp Bestand
              <span class="font-medium text-muted">
                · Baujahr {{ existingPv.install_year }} ({{ existingPv.age_years }} Jahre)
                · {{ existingPv.operation_label }}
              </span>
            </h4>
            <p class="mt-1 text-[11px] leading-relaxed text-muted">
              Wir rechnen die Altanlage mit rund {{ formatKwh(existingPv.annual_kwh, 0) }}/Jahr
              (Alterung {{ rounded(existingPv.degradation_pct, 1) }} %/Jahr,
              Faktor {{ rounded(existingPv.degradation_factor, 3) }}).
              <template v-if="existingPv.feed_in?.full_feed">
                Erlös {{ existingPv.feed_in.tariff_ct_kwh != null
                  ? `${rounded(existingPv.feed_in.tariff_ct_kwh, 1)} ct/kWh`
                  : 'nach Standardvergütung' }}
                <template v-if="existingPv.feed_in.until_year">
                  bis {{ existingPv.feed_in.until_year }}, danach
                  {{ rounded(existingPv.feed_in.standard_feed_in_ct_kwh, 1) }} ct/kWh.
                </template>
                <template v-else> – unbefristet/aktuell.</template>
              </template>
            </p>
          </div>
          <span class="chip">{{ existingPathways.length }} Wege verglichen</span>
        </div>

        <p v-if="existingRecommendation?.reason" class="mt-2 rounded-xl border border-line bg-card/80 px-3 py-2 text-[11.5px] leading-relaxed text-ink">
          <b>Empfehlung:</b> {{ existingRecommendation.reason }}
        </p>

        <div
          v-if="existingGridApproval?.required"
          class="mt-2 rounded-xl border-2 border-amber-400 bg-amber-50 p-3 text-[11px] leading-relaxed text-amber-900 dark:border-amber-700 dark:bg-amber-950/30 dark:text-amber-100"
          data-testid="existing-grid-approval"
        >
          <p class="flex items-start gap-2 font-semibold">
            <AppIcon name="alert" :size="16" class="mt-0.5 shrink-0" />
            <span>Mehr Leistung nur mit Zustimmung des Netzbetreibers</span>
          </p>
          <p class="mt-1">{{ existingGridApproval.message }}</p>
          <p class="mt-1">
            Bisher genehmigt: ca. {{ rounded(existingGridApproval.approved_feed_in_kw, 1) }} kW<template
              v-if="existingGridApproval.approved_assumed"
            > (Annahme aus der Anlagenleistung – bitte beim Netzbetreiber nachfragen)</template>.
            Neue Modulleistung im Vergleich bis ca.
            {{ rounded(existingGridApproval.max_total_kwp, 1) }} kWp.
          </p>
          <p v-if="existingGridApproval.country_note" class="mt-1 font-medium">
            {{ existingGridApproval.country_note }}
          </p>
        </div>

        <p
          v-if="existingPv.feed_in_limit_kw != null"
          class="mt-2 rounded-xl border border-line bg-card/80 px-3 py-2 text-[10.5px] leading-relaxed text-muted"
        >
          Einspeisebegrenzung {{ rounded(existingPv.feed_in_limit_kw, 1) }} kW aktiv. Die
          Netzeinspeisung wird je Stunde begrenzt; Überschuss wird abgeregelt, wenn Speicher
          oder Warmwasser ihn nicht aufnehmen.
        </p>

        <div v-if="existingPathways.length" class="mt-3 grid gap-3 md:grid-cols-3">
          <article
            v-for="pathway in existingPathways"
            :key="`${pathway.key}-${pathway.subvariant}`"
            class="flex flex-col rounded-2xl border p-3"
            :class="pathwayAccent(pathway)"
          >
            <div class="flex items-start justify-between gap-2">
              <div>
                <p class="text-[12px] font-semibold text-ink">{{ pathway.label }}</p>
                <p class="mt-0.5 text-[10px] leading-relaxed text-muted">{{ pathway.description }}</p>
              </div>
              <span v-if="pathwayBadge(pathway)" class="badge-green shrink-0">{{ pathwayBadge(pathway) }}</span>
            </div>

            <div class="mt-2 grid grid-cols-2 gap-x-2 gap-y-1.5 text-[11px]">
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Gesamtleistung</p>
                <p class="font-semibold text-ink">{{ rounded(pathway.pv_kwp) }} kWp</p>
                <p v-if="pathway.new_kwp > 0" class="text-[9px] text-faint">davon neu {{ rounded(pathway.new_kwp) }} kWp</p>
              </div>
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Speicher</p>
                <p class="font-semibold text-ink">{{ rounded(pathway.battery_kwh) }} kWh</p>
              </div>
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Jahresertrag</p>
                <p class="font-semibold text-ink">{{ formatKwh(pathway.annual_kwh, 0) }}</p>
              </div>
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Autarkie</p>
                <p class="font-semibold text-ink">{{ formatPercent(pathway.autarky) }}</p>
              </div>
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Eigenverbrauch</p>
                <p class="font-semibold text-ink">{{ formatPercent(pathway.self_consumption) }}</p>
              </div>
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Vorteil/Jahr</p>
                <p class="font-semibold text-ink">{{ formatEur(pathway.annual_savings_eur) }}</p>
              </div>
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Investition</p>
                <p class="font-semibold text-ink">{{ formatEur(pathway.capex_eur) }}</p>
              </div>
              <div>
                <p class="text-[9px] uppercase tracking-wide text-faint">Amortisation</p>
                <p class="font-semibold text-ink">
                  {{ pathway.capex_eur <= 0 ? 'sofort' : paybackText(pathway.payback_years) }}
                </p>
              </div>
            </div>

            <div class="mt-2 grid grid-cols-2 gap-2 text-[10px]">
              <div class="rounded-lg border border-line bg-card/70 px-2 py-1.5">
                <p class="text-[9px] uppercase tracking-wide text-faint">Kapitalwert PV</p>
                <p class="font-semibold text-ink">{{ formatEur(pathway.pv_only?.npv_eur ?? pathway.npv_eur) }}</p>
              </div>
              <div class="rounded-lg border border-line bg-card/70 px-2 py-1.5">
                <p class="text-[9px] uppercase tracking-wide text-faint">Kapitalwert gesamt</p>
                <p class="font-semibold text-ink">{{ formatEur(pathway.total_package?.npv_eur ?? pathway.npv_eur) }}</p>
              </div>
            </div>

            <p v-if="pathway.alternative" class="mt-2 rounded-lg border border-line bg-card/70 px-2 py-1.5 text-[9.5px] leading-relaxed text-muted">
              Alternative: <b class="text-ink">{{ pathway.alternative.label }}</b> ·
              {{ formatEur(pathway.alternative.annual_savings_eur) }}/Jahr ·
              Kapitalwert {{ formatEur(pathway.alternative.npv_eur) }}
            </p>

            <p
              v-if="pathway.curtailed_by_feed_in_limit_kwh > 0"
              class="mt-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2 py-1.5 text-[9.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200"
            >
              Durch Einspeisebegrenzung
              ({{ rounded(pathway.feed_in_limit_kw, 1) }} kW) abgeregelt:
              {{ formatKwh(pathway.curtailed_by_feed_in_limit_kwh, 0) }}/Jahr und
              {{ formatEur(pathway.curtailment_loss_eur) }}/Jahr Einspeiseerlös.
            </p>

            <p v-if="pathway.inverter_replacement" class="mt-1.5 text-[9.5px] leading-relaxed text-muted">
              Ersatz-Wechselrichter in der Rechnung:
              {{ formatEur(pathway.inverter_replacement.cost_eur) }} im Jahr
              {{ pathway.inverter_replacement.year }}
              <template v-if="pathway.inverter_replacement.immediate">(sofort)</template>.
            </p>

            <p v-for="note in pathway.notes" :key="note" class="mt-1.5 text-[9.5px] leading-relaxed text-faint">
              {{ note }}
            </p>
            <p v-for="warning in pathway.warnings" :key="warning" class="mt-1.5 rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[9.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
              {{ warning }}
            </p>
          </article>
        </div>

        <p v-else class="mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-[11px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
          Für die Bestandsanlage fehlen noch vollständige Angaben (Leistung und Baujahr).
          Bitte in Schritt 1 ergänzen.
        </p>

        <div v-if="existingChecklist.length" class="mt-3 rounded-xl border border-line bg-card/80 p-3">
          <p class="text-[11px] font-semibold text-ink">Checkliste vor dem Umbau</p>
          <ul class="mt-1.5 space-y-1">
            <li v-for="item in existingChecklist" :key="item" class="flex items-start gap-1.5 text-[10px] leading-relaxed text-muted">
              <AppIcon name="check" :size="11" class="mt-0.5 shrink-0 text-accent-600" />
              <span>{{ item }}</span>
            </li>
          </ul>
        </div>

        <p v-for="warning in existingPv.warnings || []" :key="warning" class="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
          {{ warning }}
        </p>
      </div>

      <div v-if="pvOnly && totalPackage" class="grid gap-3 lg:grid-cols-2">
        <div class="rounded-2xl border border-line bg-card p-3">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p class="section-eyebrow">Sicht (a) · PV-Anlage allein</p>
              <p class="mt-0.5 text-[11px] leading-relaxed text-muted">
                Strom mit versus ohne PV. Das E-Auto ist eine Last, Warmwasser aus PV zählt als
                echte PV-Nutzung. Keine Treibstoff-Ersparnis in dieser Sicht.
              </p>
            </div>
            <span class="chip">nicht schöngerechnet</span>
          </div>
          <div class="mt-2 grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-4">
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Ersparnis/Jahr</p>
              <p class="font-semibold text-ink">{{ formatEur(pvOnly.annual_savings_eur) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Investition</p>
              <p class="font-semibold text-ink">{{ formatEur(pvOnly.capex_eur) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Kapitalwert</p>
              <p class="font-semibold text-ink">{{ formatEur(pvOnly.npv_eur) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Amortisation</p>
              <p class="font-semibold text-ink">{{ paybackText(pvOnly.payback_years) }}</p>
            </div>
          </div>
          <p v-if="pvOnly.hot_water_savings_eur > 0" class="mt-2 text-[10px] leading-relaxed text-faint">
            Darin enthalten: {{ formatEur(pvOnly.hot_water_savings_eur) }}/Jahr Brennstoff-Ersparnis
            durch {{ bufferActive ? 'Warmwasser und Heizung' : 'Warmwasser' }} aus PV.
          </p>
        </div>

        <div class="rounded-2xl border border-accent-300 bg-accent-50/50 p-3 dark:border-accent-800/60 dark:bg-accent-900/10">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p class="section-eyebrow">Sicht (b) · Gesamtpaket</p>
              <p class="mt-0.5 text-[11px] leading-relaxed text-muted">
                Zusätzlich Treibstoff und Wartung/Steuer gegenüber dem Verbrenner sowie – falls
                gewählt – die entfallenden Brennstoffkosten der Wärmepumpe. Die Anschaffung
                des E-Autos ist nur enthalten, wenn du einen Mehrpreis eingetragen hast.
              </p>
            </div>
            <span class="badge-green">Gesamtbild</span>
          </div>
          <div class="mt-2 grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-4">
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Ersparnis/Jahr</p>
              <p class="font-semibold text-ink">{{ formatEur(totalPackage.annual_savings_eur) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Investition</p>
              <p class="font-semibold text-ink">{{ formatEur(totalPackage.capex_eur) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Kapitalwert</p>
              <p class="font-semibold text-ink">{{ formatEur(totalPackage.npv_eur) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Amortisation</p>
              <p class="font-semibold text-ink">{{ paybackText(totalPackage.payback_years) }}</p>
            </div>
          </div>
          <p v-if="totalPackage.fuel_cost_eur" class="mt-2 text-[10px] leading-relaxed text-faint">
            Treibstoff-Vorteil netto {{ formatEur(totalPackage.mobility_savings_eur) }}/Jahr:
            {{ formatEur(totalPackage.fuel_cost_eur) }} {{ mobilityLabel }} minus
            {{ formatEur(totalPackage.ev_charging_cost_without_pv_eur) }} Ladestrom ohne PV
            (zuhause zum Netzpreis{{ mobility?.ev_away_kwh ? `, unterwegs ${rounded(mobility.ev_away_kwh, 0)} kWh zu ${String(mobility.public_charging_eur_kwh ?? 0.5).replace('.', ',')} €/kWh` : '' }}).
            Den PV-Vorteil beim Laden zuhause enthält bereits die Sicht „PV-Anlage allein“.
          </p>
          <p v-if="mobilityActive" class="mt-2 text-[10px] leading-relaxed text-faint">
            Treibstoff-Ersparnis {{ formatEur(mobilityFuelCost) }}/Jahr
            ({{ rounded(mobilityLiters, 0) }} l {{ mobilityLabel }})
            <span v-if="Number(mobility?.maintenance_eur || 0) !== 0">
              · Wartung/Steuer {{ formatEur(mobility?.maintenance_eur) }}/Jahr
            </span>
            <span v-if="Number(totalPackage.ev_extra_cost_eur || 0) > 0">
              · Mehrpreis E-Auto {{ formatEur(totalPackage.ev_extra_cost_eur) }} eingerechnet
            </span>
          </p>
          <p v-else class="mt-2 text-[10px] leading-relaxed text-faint">
            Kein Verbrenner-Vergleich gewählt – Sicht (b) entspricht deshalb Sicht (a).
          </p>
        </div>
      </div>

      <div v-if="priceActive" class="rounded-2xl border border-accent-300 bg-gradient-to-br from-accent-50/70 to-card p-3 dark:border-accent-800/60 dark:from-accent-900/15" data-testid="price-comparison">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div>
            <p class="section-eyebrow">Dynamischer Tarif · lohnt sich das?</p>
            <h4 class="mt-0.5 text-[14px] font-semibold text-ink">
              {{ priceComparison.summary }}
            </h4>
            <p class="mt-1 text-[10px] leading-relaxed text-muted">
              Vergleich für deine gewählte Anlage mit stündlichen Börsenpreisen. Der Festpreis
              nutzt deinen eingetragenen Strompreis, der dynamische Tarif Aufschlag, MwSt. und
              Netz/Abgaben. Die preisoptimierte Variante lädt den Akku in günstigen Stunden aus
              dem Netz und entlädt ihn in teuren Stunden – PV-Überschuss hat Vorrang.
              <span class="block mt-1 text-[9px] text-faint">{{ priceComparison.note }}</span>
            </p>
          </div>
          <div class="flex flex-col items-end gap-1">
            <span v-if="priceWorthIt" class="badge-green">Vorteil über 50 €/Jahr</span>
            <span v-else-if="priceSavings > 0" class="badge-amber">Vorteil klein</span>
            <span v-else class="badge-amber">kein Vorteil</span>
            <span class="chip">{{ priceComparison.reference_period }}</span>
          </div>
        </div>

        <div class="mt-3 grid gap-2 md:grid-cols-3">
          <article
            v-for="scenario in priceScenarios"
            :key="scenario.key"
            class="rounded-xl border p-2.5"
            :class="scenario.key === 'dynamic_optimized' ? 'border-accent-300 bg-card' : 'border-line bg-card/70'"
          >
            <p class="text-[11px] font-semibold text-ink">{{ scenario.label }}</p>
            <p class="mt-1 text-lg font-bold text-ink">{{ formatEur(scenario.annual_cost_eur) }}<span class="text-[10px] font-normal text-faint">/Jahr</span></p>
            <div class="mt-2 grid grid-cols-2 gap-1.5 text-[10px]">
              <div>
                <p class="text-[8.5px] uppercase tracking-wide text-faint">Mittlerer Bezugspreis</p>
                <p class="font-semibold text-ink">{{ rounded(scenario.avg_import_ct_kwh, 1) }} ct/kWh</p>
              </div>
              <div>
                <p class="text-[8.5px] uppercase tracking-wide text-faint">Netzladung</p>
                <p class="font-semibold text-ink">{{ rounded(scenario.grid_charge_kwh, 0) }} kWh</p>
              </div>
              <div>
                <p class="text-[8.5px] uppercase tracking-wide text-faint">Zyklen/Jahr</p>
                <p class="font-semibold text-ink">{{ rounded(scenario.cycles, 0) }}</p>
              </div>
              <div>
                <p class="text-[8.5px] uppercase tracking-wide text-faint">{{ importLabel }}</p>
                <p class="font-semibold text-ink">{{ rounded(scenario.import_kwh, 0) }} kWh</p>
              </div>
            </div>
            <p v-if="scenario.key === 'dynamic_optimized'" class="mt-2 text-[9px] leading-relaxed text-faint">
              Davon Verschleiß {{ formatEur(priceComparison.wear_cost_eur) }} und Grundgebühr
              {{ formatEur(scenario.base_fee_eur) }}/Jahr.
            </p>
          </article>
        </div>

        <div class="mt-3 grid gap-2 sm:grid-cols-3">
          <div class="rounded-xl border border-line bg-card/70 p-2">
            <p class="text-[9px] uppercase tracking-wide text-faint">Ersparnis gegenüber Festpreis</p>
            <p class="text-[15px] font-bold" :class="priceSavings > 0 ? 'text-accent-700 dark:text-accent-300' : 'text-ink'">
              {{ formatEur(priceSavings) }}/Jahr
            </p>
          </div>
          <div class="rounded-xl border border-line bg-card/70 p-2">
            <p class="text-[9px] uppercase tracking-wide text-faint">davon Winter (Nov–März)</p>
            <p class="text-[15px] font-bold text-ink">{{ formatEur(priceComparison.winter_savings_eur) }}</p>
          </div>
          <div class="rounded-xl border border-line bg-card/70 p-2">
            <p class="text-[9px] uppercase tracking-wide text-faint">davon Sommer (Mai–Sept.)</p>
            <p class="text-[15px] font-bold text-ink">{{ formatEur(priceComparison.summer_savings_eur) }}</p>
          </div>
        </div>

        <div v-if="priceEvSources" class="mt-3 rounded-xl border border-line bg-card/70 p-2.5">
          <p class="text-[11px] font-semibold text-ink">Woher kommt der Strom fürs E-Auto?</p>
          <div class="mt-1.5 grid grid-cols-2 gap-2 text-[10px] sm:grid-cols-4">
            <div>
              <p class="text-[8.5px] uppercase tracking-wide text-faint">direkt aus PV</p>
              <p class="font-semibold text-ink">{{ rounded(priceEvSources.pv_direct_kwh, 0) }} kWh</p>
            </div>
            <div>
              <p class="text-[8.5px] uppercase tracking-wide text-faint">Akku (PV)</p>
              <p class="font-semibold text-ink">{{ rounded(priceEvSources.battery_pv_kwh, 0) }} kWh</p>
            </div>
            <div>
              <p class="text-[8.5px] uppercase tracking-wide text-faint">Akku (Netz, billig)</p>
              <p class="font-semibold text-ink">{{ rounded(priceEvSources.battery_grid_kwh, 0) }} kWh</p>
            </div>
            <div>
              <p class="text-[8.5px] uppercase tracking-wide text-faint">direkt aus Netz</p>
              <p class="font-semibold text-ink">{{ rounded(priceEvSources.grid_kwh, 0) }} kWh</p>
            </div>
          </div>
          <p class="mt-1 text-[9px] leading-relaxed text-faint">
            PV-Anteil am Auto-Strom: {{ formatPercent(priceEvSources.pv_share) }}. Die Zuordnung
            ist eine Näherung aus dem stündlichen Dispatch.
          </p>
        </div>

        <div v-if="winterOption" class="mt-3 grid gap-3 lg:grid-cols-[1.4fr_1fr]">
          <div class="rounded-xl border border-line bg-card p-2">
            <p class="text-[11px] font-semibold text-ink">Typischer Wintertag</p>
            <p class="text-[9.5px] text-faint">
              Preis, PV, Last, Akku-SOC und Netzladung am {{ winterDay.date }}.
            </p>
            <BaseChart :option="winterOption" :height="280" class="mt-1" />
          </div>
          <div class="space-y-2 rounded-xl border border-line bg-card p-2.5 text-[10px] leading-relaxed text-muted">
            <p>
              <b class="text-ink">Wann lohnt es sich?</b> Vor allem im Winter, wenn wenig PV
              kommt, und wenn ein E-Auto abends oder nachts lädt. Im Sommer ist der Akku oft
              schon mit PV voll; dann bringt der Netzvorldademodus kaum etwas.
            </p>
            <p v-if="priceComparison.small_advantage">
              Der Vorteil liegt unter 50 €/Jahr. Prüfe deinen echten Tarif, die Grundgebühr und
              ob du den Aufwand wirklich willst – ein Wechsel lohnt sich dann nicht automatisch.
            </p>
            <p v-if="Number(priceComparison.wear_cost_eur || 0) > 0">
              Der Akku-Verschleiß ist mit {{ formatEur(priceComparison.wear_cost_eur) }}/Jahr
              bereits abgezogen. Wenn der Vorteil kleiner als der Verschleiß ist, frisst er ihn auf.
            </p>
            <p class="text-[9.5px] text-faint">
              Preise: {{ priceComparison.source }} ({{ priceComparison.attribution }}).
              <span v-if="priceComparison.is_fallback">
                Achtung: Das ist eine Offline-Näherung, keine echte Preiszeitreihe.
              </span>
            </p>
            <p v-for="warning in priceComparison.warnings || []" :key="warning" class="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[9.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
              {{ warning }}
            </p>
          </div>
        </div>
      </div>

      <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <article
          v-for="item in variants"
          :key="item.key"
          class="flex flex-col rounded-2xl border p-3"
          :class="cardAccent(item)"
        >
          <div class="flex items-start justify-between gap-2">
            <div>
              <p class="text-[12px] font-semibold text-ink">{{ cardTitle(item) }}</p>
              <p class="mt-0.5 text-[10px] leading-relaxed text-muted">{{ item.description }}</p>
            </div>
            <span v-if="variantBadge(item)" class="badge-green shrink-0">{{ variantBadge(item) }}</span>
          </div>
          <div class="mt-3 grid grid-cols-2 gap-2 text-[11px]">
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">PV</p>
              <p class="font-semibold text-ink">{{ rounded(item.pv_kwp) }} kWp</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Speicher</p>
              <p class="font-semibold text-ink">{{ rounded(item.battery_kwh) }} kWh</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Autarkie</p>
              <p class="font-semibold text-ink">{{ formatPercent(item.autarky) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Eigenverbrauch</p>
              <p class="font-semibold text-ink">{{ formatPercent(item.self_consumption) }}</p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Investition</p>
              <p class="font-semibold text-ink">{{ formatEur(item.capex_eur) }}</p>
              <p v-if="item.band?.capex_eur" class="text-[9px] text-faint">
                {{ formatEur(item.band.capex_eur.low) }}–{{ formatEur(item.band.capex_eur.high) }}
              </p>
            </div>
            <div>
              <p class="text-[9px] uppercase tracking-wide text-faint">Amortisation</p>
              <p class="font-semibold text-ink">
                {{ item.payback_years === null ? '> 20 Jahre' : `${rounded(item.payback_years)} Jahre` }}
              </p>
              <p v-if="item.band?.payback_years" class="text-[9px] text-faint">
                {{ item.band.payback_years.low === null ? '> 20' : rounded(item.band.payback_years.low) }}–
                {{ item.band.payback_years.high === null ? '> 20' : rounded(item.band.payback_years.high) }} Jahre
              </p>
            </div>
          </div>
          <p class="mt-2 text-[9.5px] leading-relaxed text-faint">
            Bandbreite {{ rounded(item.band?.pv_kwp?.low) }}–{{ rounded(item.band?.pv_kwp?.high) }} kWp,
            {{ rounded(item.band?.battery_kwh?.low) }}–{{ rounded(item.band?.battery_kwh?.high) }} kWh;
            Autarkie {{ formatPercent(item.band?.autarky?.low) }}–{{ formatPercent(item.band?.autarky?.high) }}.
            Kapitalwert {{ formatEur(item.band?.npv_eur?.low ?? item.npv_eur) }}–{{ formatEur(item.band?.npv_eur?.high ?? item.npv_eur) }}.
          </p>
          <p v-if="item.total_package" class="mt-2 rounded-lg border border-line bg-raised/30 px-2 py-1.5 text-[9.5px] leading-relaxed text-muted">
            Mit E-Auto-Umstieg:
            <b class="text-ink">{{ formatEur(item.total_package.annual_savings_eur) }}/Jahr</b>,
            Amortisation {{ paybackText(item.total_package.payback_years) }},
            Kapitalwert {{ formatEur(item.total_package.npv_eur) }}.
          </p>
          <p v-for="warning in item.warnings" :key="warning" class="mt-1.5 rounded border border-amber-200 bg-amber-50 px-2 py-1 text-[9.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
            {{ warning }}
          </p>
          <button
            type="button"
            class="btn-primary btn-sm mt-3 w-full"
            :disabled="applying"
            @click="applyVariant(item)"
          >
            <AppIcon v-if="applying" name="refresh" :size="13" class="animate-spin" />
            <AppIcon v-else-if="variantApplied(item)" name="check" :size="13" />
            {{ variantApplied(item) ? 'Variante übernommen' : 'Diese Variante übernehmen' }}
          </button>
        </article>
      </div>

      <div class="rounded-2xl border border-line bg-card p-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p class="text-[12px] font-semibold text-ink">Autarkie über PV-Größe und Speicher</p>
            <p class="text-[10px] leading-relaxed text-faint">
              Jede Linie ist eine Speichergröße. Mehr Speicher bringt ab dem Knick nur noch wenig.
            </p>
          </div>
          <span class="chip">Raster {{ result.meta?.grid_points || 0 }} Punkte</span>
        </div>
        <BaseChart :option="chartOption" :height="300" class="mt-2" />
      </div>

      <div class="grid gap-3 lg:grid-cols-2">
        <div class="rounded-2xl border border-line bg-card p-3">
          <p class="text-[12px] font-semibold text-ink">Monatsbilanz</p>
          <p class="text-[10px] text-faint">{{ offGrid ? 'PV-Erzeugung, Last und Ersatzstrom (Generator) im Jahresverlauf.' : 'PV-Erzeugung, Last, Netzbezug und Einspeisung im Jahresverlauf.' }}</p>
          <BaseChart :option="monthlyOption" :height="260" class="mt-2" />
          <div class="mt-2 max-h-52 overflow-auto">
            <table class="data-table min-w-[620px]">
              <thead>
                <tr>
                  <th>Monat</th><th>PV</th><th>Last</th><th>{{ importLabel }}</th><th v-if="!offGrid">Einspeisung</th>
                  <th v-if="hotWaterActive">WW aus PV</th>
                  <th v-if="hotWaterActive">WW Kessel</th>
                  <th>Autarkie</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in result.monthly" :key="`month-${item.month}`">
                  <td>{{ MONTH_LABELS[item.month - 1] }}</td>
                  <td class="tabular-nums">{{ rounded(item.pv_kwh, 0) }}</td>
                  <td class="tabular-nums">{{ rounded(item.load_kwh, 0) }}</td>
                  <td class="tabular-nums">{{ rounded(item.import_kwh, 0) }}</td>
                  <td v-if="!offGrid" class="tabular-nums">{{ rounded(item.export_kwh, 0) }}</td>
                  <td v-if="hotWaterActive" class="tabular-nums">{{ rounded(item.dhw_pv_kwh, 0) }}</td>
                  <td v-if="hotWaterActive" class="tabular-nums">{{ rounded(item.dhw_boiler_kwh, 0) }}</td>
                  <td class="tabular-nums">{{ formatPercent(item.autarky) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-if="backup" class="rounded-2xl border border-line bg-card p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p class="text-[12px] font-semibold text-ink">Notstrom / Ersatzstrom</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Für die <b>ganze Wohnung</b>, nicht nur einzelne Notstromkreise.
              </p>
            </div>
            <span class="badge-amber">dreiphasig planen</span>
          </div>
          <div class="mt-2 grid gap-2 sm:grid-cols-2">
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[10px] font-semibold text-ink">12 Stunden</p>
              <p class="text-[11px] text-muted">
                {{ rounded(backup.hours_12?.nominal_battery_kwh) }} kWh Speicher
                <span class="text-faint">({{ formatKwh(backup.hours_12?.energy_need_kwh, 1) }} Nutzenergie)</span>
              </p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[10px] font-semibold text-ink">24 Stunden</p>
              <p class="text-[11px] text-muted">
                {{ rounded(backup.hours_24?.nominal_battery_kwh) }} kWh Speicher
                <span class="text-faint">({{ formatKwh(backup.hours_24?.energy_need_kwh, 1) }} Nutzenergie)</span>
              </p>
            </div>
          </div>
          <p class="mt-2 text-[11px] leading-relaxed text-muted">
            Mittlere Winterlast ca. <b>{{ rounded(backup.average_winter_day_kwh) }} kWh/Tag</b>.
            Geschätzte Spitzenlast ca. <b>{{ rounded(backup.peak_load_kw) }} kW</b>.
            Die Notstromleistung des Wechselrichters muss mindestens diese Spitzenlast dreiphasig
            abdecken – Schieflast und Anlaufströme von Wärmepumpe/Herd kommen hinzu.
          </p>
          <p
            v-if="backupRecommendedKw > 0"
            class="mt-2 rounded-lg border px-2.5 py-2 text-[10.5px] leading-relaxed"
            :class="backupFitsInverter
              ? 'border-accent-200 bg-accent-50/60 text-accent-800 dark:border-accent-800/60 dark:bg-accent-900/15 dark:text-accent-200'
              : 'border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200'"
            data-testid="planner-backup-inverter-hint"
          >
            <template v-if="inverterInfo && inverterAcKw > 0">
              <template v-if="backupFitsInverter">
                <b>Passt:</b> Die empfohlene Notstromleistung von
                {{ rounded(backupRecommendedKw, 1) }} kW liegt innerhalb der AC-Leistung des
                gewählten Wechselrichters ({{ rounded(inverterAcKw, 1) }} kW). Notstrom-Ausgang
                und Umschaltung trotzdem mit der Elektrofachkraft prüfen.
              </template>
              <template v-else>
                <b>Achtung:</b> Die empfohlene Notstrom-/Ersatzstromleistung von
                {{ rounded(backupRecommendedKw, 1) }} kW liegt über der AC-Leistung des gewählten
                Wechselrichters ({{ rounded(inverterAcKw, 1) }} kW). Im Notstrombetrieb bleiben
                dann Verbraucher aus – größeren Wechselrichter oder kleinere Notstromkreise planen.
              </template>
            </template>
            <template v-else>
              Empfohlene Notstromleistung: {{ rounded(backupRecommendedKw, 1) }} kW. Wähle einen
              Wechselrichter, um zu prüfen, ob seine AC-Leistung dafür reicht.
            </template>
          </p>
          <ul class="mt-2 space-y-1">
            <li v-for="note in backup.notes" :key="note" class="flex items-start gap-1.5 text-[10px] leading-relaxed text-faint">
              <AppIcon name="info" :size="11" class="mt-0.5 shrink-0" />
              <span>{{ note }}</span>
            </li>
          </ul>
        </div>

        <div v-if="solarActive" class="rounded-2xl border border-line bg-card p-3 lg:col-span-2">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p class="text-[12px] font-semibold text-ink">Solarthermie fürs Warmwasser</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Die Kollektoren laden denselben Warmwasserspeicher. Sie werden zuerst genutzt,
                danach der PV-Überschuss; den Rest liefert dein bisheriger Kessel.
              </p>
            </div>
            <span class="chip">{{ rounded(hotWater?.solar_area_m2, 1) }} m² Kollektor</span>
          </div>
          <div class="mt-2 grid gap-2 text-[11px] sm:grid-cols-2 lg:grid-cols-4">
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Deckung im Jahr</p>
              <p class="font-semibold text-ink">{{ formatPercent(hotWater?.solar_share) }}</p>
              <p class="text-[9.5px] text-faint">Mai–Sept {{ formatPercent(hotWater?.solar_summer_share) }}</p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Solarwärme</p>
              <p class="font-semibold text-ink">{{ formatKwh(hotWater?.solar_heat_kwh, 0) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                davon im Sommer {{ formatKwh(hotWater?.summer_solar_kwh, 0) }}
              </p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">PV-Beitrag Warmwasser</p>
              <p class="font-semibold text-ink">{{ formatPercent(hotWater?.pv_share) }}</p>
              <p class="text-[9.5px] text-faint">{{ formatKwh(hotWater?.pv_heat_kwh, 0) }} Wärme aus PV</p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Kessel/Netz</p>
              <p class="font-semibold text-ink">{{ formatKwh(hotWater?.boiler_heat_kwh, 0) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                Restwärme, die der bisherige Erzeuger liefert
              </p>
            </div>
          </div>
          <p v-if="hotWater?.solar_summer_high" class="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
            Die Solarthermie deckt im Sommer über 85 % des Warmwassers. Ein Heizstab für
            PV-Überschuss bringt im Sommer wenig zusätzlich – eher im Frühjahr und Herbst.
          </p>
        </div>

        <div v-if="hotWaterActive" class="rounded-2xl border border-line bg-card p-3 lg:col-span-2">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p class="text-[12px] font-semibold text-ink">Warmwasser mit PV-Überschuss</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Ganzjährig gerechnet. „Mai–Sept“ zeigt, wie viel des Warmwasserbedarfs im Sommer
                aus PV kommt – dort läuft der Kessel sonst oft nur fürs Warmwasser.
              </p>
            </div>
            <span v-if="hotWater?.boiler_runtime_avoidable" class="badge-green">
              Kessel im Sommer weitgehend vermeidbar
            </span>
            <span v-else class="chip">Kessel bleibt im Winter nötig</span>
          </div>
          <div class="mt-2 grid gap-2 text-[11px] sm:grid-cols-2 lg:grid-cols-4">
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Warmwasser aus PV</p>
              <p class="font-semibold text-ink">{{ formatPercent(hotWater?.pv_share) }} im Jahr</p>
              <p class="text-[9.5px] text-faint">Mai–Sept {{ formatPercent(hotWater?.summer_share) }}</p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Brennstoff gespart</p>
              <p class="font-semibold text-ink">{{ formatEur(hotWater?.savings_eur) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                {{ rounded(hotWater?.fuel_saved_kwh, 0) }} kWh
                = {{ rounded(
                  hotWater?.fuel_saved_units,
                  ['srm', 'rm'].includes(hotWater?.fuel_unit) ? 1 : 0,
                ) }} {{ hotWater?.fuel_unit_label }}
                <span v-if="fuelSavedPct > 0">
                  · {{ formatPercent(fuelSavedPct) }} des Jahresverbrauchs
                </span>
              </p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Entgangene Einspeisung</p>
              <p class="font-semibold text-ink">{{ formatEur(hotWater?.opportunity_cost_eur) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">gegen die Brennstoff-Ersparnis gerechnet</p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Investition Gerät</p>
              <p class="font-semibold text-ink">{{ formatEur(hotWater?.investment_eur) }}</p>
              <p class="text-[9.5px] text-faint">im Kapitalwert beider Sichten enthalten</p>
            </div>
          </div>
          <p class="mt-2 text-[10px] leading-relaxed text-faint">
            Bedarf {{ formatKwh(hotWater?.demand_kwh, 0) }} Wärme/Jahr,
            <template v-if="solarActive">
              davon {{ formatKwh(hotWater?.solar_heat_kwh, 0) }} aus Solarthermie,
            </template>
            davon {{ formatKwh(hotWater?.pv_heat_kwh, 0) }} aus PV und
            {{ formatKwh(hotWater?.boiler_heat_kwh, 0) }} vom bisherigen Erzeuger.
            Winter-Anteil PV: {{ formatPercent(hotWater?.winter_share) }}.
            Speicherverluste {{ formatKwh(hotWater?.loss_kwh, 0) }}/Jahr.
          </p>
          <p v-if="hotWater?.boiler_runtime_avoidable" class="mt-1 text-[10px] leading-relaxed text-accent-800 dark:text-accent-200">
            Im Sommer deckt die PV-Anlage über 85 % des Warmwassers – die Kessel-Laufzeit lässt
            sich dort weitgehend vermeiden. Prüfe trotzdem Legionellen-Schutz und die Regelung
            mit deiner Fachkraft.
          </p>
        </div>

        <div v-if="bufferActive" class="rounded-2xl border border-line bg-card p-3 lg:col-span-2">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p class="text-[12px] font-semibold text-ink">Pufferspeicher mit Frischwassermodul</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Der Heizstab lädt den Puffer, das Warmwasser kommt über das Frischwassermodul
                aus dem Puffer. PV-Wärme für Warmwasser und Heizung sind getrennt ausgewiesen.
              </p>
            </div>
            <span class="chip">{{ rounded(hotWater?.buffer_volume_l, 0) }} l Puffer</span>
          </div>
          <div class="mt-2 grid gap-2 text-[11px] sm:grid-cols-2 lg:grid-cols-4">
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">PV-Wärme Warmwasser</p>
              <p class="font-semibold text-ink">{{ formatKwh(pvHeatDhw, 0) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">über Heizstab in den Puffer</p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">PV-Wärme Heizung</p>
              <p class="font-semibold text-ink">{{ formatKwh(pvHeatHeating, 0) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                {{ bufferHeatingActive ? 'im Frühjahr/Herbst am größten' : 'nicht aktiviert' }}
              </p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Brennstoff gespart</p>
              <p class="font-semibold text-ink">{{ formatEur(hotWater?.savings_eur) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                {{ rounded(hotWater?.fuel_saved_kwh, 0) }} kWh
                = {{ rounded(
                  hotWater?.fuel_saved_units,
                  ['srm', 'rm'].includes(hotWater?.fuel_unit) ? 1 : 0,
                ) }} {{ hotWater?.fuel_unit_label }}
              </p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Standby-Verluste</p>
              <p class="font-semibold text-ink">{{ formatKwh(hotWater?.buffer_loss_kwh, 0) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                Annahme {{ rounded(hotWater?.buffer_loss_kwh_day, 1) }} kWh/Tag
              </p>
            </div>
          </div>
          <p class="mt-2 text-[10px] leading-relaxed text-faint">
            Nutzbare Pufferkapazität {{ formatKwh(hotWater?.buffer_capacity_kwh, 1) }}
            (davon Warmwasser {{ formatKwh(hotWater?.buffer_ww_capacity_kwh, 1) }},
            Heizung {{ formatKwh(hotWater?.buffer_heating_capacity_kwh, 1) }}).
            Heizwärmebedarf {{ formatKwh(hotWater?.heating_demand_kwh, 0) }}/Jahr,
            davon {{ formatKwh(hotWater?.heating_boiler_heat_kwh, 0) }} vom Kessel.
            Ein großer Puffer verliert im Sommer mehr Wärme – das ist hier ehrlich abgezogen.
          </p>
          <p v-if="hotWater?.buffer_warning" class="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
            {{ hotWater.buffer_warning }}
          </p>
        </div>

        <div v-if="boilerUsefulKwh > 0" class="rounded-2xl border border-line bg-card p-3 lg:col-span-2">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div>
              <p class="text-[12px] font-semibold text-ink">Deine Heizung</p>
              <p class="text-[10px] leading-relaxed text-faint">
                Aus deinem eingetragenen Jahresverbrauch – nicht aus Personenzahl oder Wohnfläche.
              </p>
            </div>
            <span class="chip">{{ hotWater?.quantity_unit_label || 'Brennstoff' }}</span>
          </div>
          <p class="mt-2 text-[11.5px] leading-relaxed text-ink">
            Dein Kessel liefert ca.
            <b>{{ formatKwh(boilerUsefulKwh, 0) }}</b> Wärme im Jahr.
            <template v-if="hotWater?.heating_includes_hot_water !== false">
              Davon ca. <b>{{ formatKwh(hotWater?.demand_kwh, 0) }}</b> Warmwasser
              ({{ formatPercent(hotWater?.dhw_share_of_useful) }}).
              <span v-if="hotWater?.summer_fuel_quantity">
                Im Sommer (Mai–Sept) verbrauchst du ca.
                {{ rounded(hotWater.summer_fuel_quantity, 2) }}
                {{ hotWater?.quantity_unit_label || '' }};
                davon ca.
                {{ rounded(hotWater.summer_fuel_dhw_units, 2) }}
                {{ hotWater?.quantity_unit_label || '' }} nur fürs Warmwasser.
              </span>
              <span v-else>
                Den Warmwasser-Anteil schätzen wir aus der Personenzahl, weil kein
                Sommer-Verbrauch angegeben ist.
              </span>
            </template>
            <template v-else>
              Der Verbrauch gilt nur fürs Heizen. Das Warmwasser
              (ca. {{ formatKwh(hotWater?.demand_kwh, 0) }}) schätzen wir separat aus der
              Personenzahl.
            </template>
          </p>
          <div class="mt-2 grid gap-2 text-[11px] sm:grid-cols-2 lg:grid-cols-4">
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Jahresnutzungsgrad</p>
              <p class="font-semibold text-ink">{{ formatPercent(hotWater?.annual_efficiency) }}</p>
              <p class="text-[9.5px] text-faint">Annahme, im Formular änderbar</p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Brennstoff im Jahr</p>
              <p class="font-semibold text-ink">
                {{ rounded(hotWater?.annual_fuel_quantity, 2) }}
                {{ hotWater?.quantity_unit_label || '' }}
              </p>
              <p class="text-[9.5px] text-faint">
                {{ formatKwh(hotWater?.annual_fuel_kwh, 0) }} Brennstoff-Energie
              </p>
            </div>
            <div class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Brennstoff-Ersparnis durch PV</p>
              <p class="font-semibold text-ink">{{ formatEur(hotWater?.savings_eur) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                {{ formatPercent(fuelSavedPct) }} des Jahresverbrauchs
              </p>
            </div>
            <div v-if="heatPumpFuel?.active" class="rounded-xl border border-line bg-raised/40 p-2.5">
              <p class="text-[9px] uppercase tracking-wide text-faint">Wärmepumpe aus Brennstoff</p>
              <p class="font-semibold text-ink">{{ formatKwh(heatPumpFuel.wp_electric_kwh, 0) }}/Jahr</p>
              <p class="text-[9.5px] text-faint">
                Strombedarf; entfallende Brennstoffkosten
                {{ formatEur(heatPumpFuel.fuel_savings_eur) }}/Jahr (Sicht Gesamtpaket)
              </p>
            </div>
          </div>
          <p v-if="hotWater?.plausibility_warning" class="mt-2 rounded-lg border border-amber-300 bg-amber-50 px-2 py-1.5 text-[10px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/25 dark:text-amber-200">
            {{ hotWater.plausibility_warning }}
          </p>
          <p v-if="heatPumpFuel?.active" class="mt-2 text-[10px] leading-relaxed text-faint">
            {{ heatPumpFuel.note }}
            Wärmebedarf der Wärmepumpe:
            {{ formatKwh(heatPumpFuel.wp_heat_kwh, 0) }}/Jahr.
            In Sicht „PV-Anlage allein“ zählt die Wärmepumpe nur als Last; die entfallenden
            Brennstoffkosten stehen nur in Sicht „Gesamtpaket“. Die Anschaffung der Wärmepumpe
            ist in der Investition nicht enthalten.
          </p>
        </div>
      </div>

      <details class="rounded-2xl border border-line bg-card p-3">
        <summary class="cursor-pointer text-[11.5px] font-semibold text-ink">
          Alle Annahmen, Quellen und Rechenwege anzeigen
        </summary>
        <div class="mt-3 grid gap-3 lg:grid-cols-2">
          <div>
            <p class="section-eyebrow">Dein Bedarf</p>
            <table class="data-table mt-1">
              <tbody>
                <tr><td>Haushalt</td><td class="tabular-nums">{{ formatKwh(load.household_kwh) }}</td></tr>
                <tr><td>E-Auto (zu Hause)</td><td class="tabular-nums">{{ formatKwh(load.ev_kwh) }}</td></tr>
                <tr><td>Wärmepumpe</td><td class="tabular-nums">{{ formatKwh(load.heat_pump_kwh) }}</td></tr>
                <tr><td>Sonstiges</td><td class="tabular-nums">{{ formatKwh(load.other_kwh) }}</td></tr>
                <tr v-if="hotWaterActive">
                  <td>Warmwasser (Wärme, nicht im Strom enthalten)</td>
                  <td class="tabular-nums">{{ formatKwh(load.hot_water_thermal_kwh ?? hotWater?.demand_kwh) }}</td>
                </tr>
                <tr v-if="mobilityActive">
                  <td>Treibstoff heute ({{ mobilityLabel }})</td>
                  <td class="tabular-nums">{{ rounded(mobilityLiters, 0) }} l/Jahr</td>
                </tr>
                <tr><td class="font-semibold text-ink">Gesamtstrom</td><td class="font-semibold tabular-nums text-ink">{{ formatKwh(load.annual_kwh) }}</td></tr>
              </tbody>
            </table>
          </div>
          <div>
            <p class="section-eyebrow">Dachflächen</p>
            <div class="mt-1 space-y-1.5">
              <div v-for="surface in result.inputs?.pv_surfaces || []" :key="surface.surface_id" class="rounded-lg border border-line bg-raised/30 p-2">
                <p class="text-[11px] font-semibold text-ink">{{ surface.name }}</p>
                <p class="text-[10px] text-muted">
                  {{ rounded(surface.kwp) }} kWp · {{ Math.round(surface.azimuth) }}° / {{ Math.round(surface.tilt) }}° ·
                  {{ rounded(surface.annual_kwh_per_kwp, 0) }} kWh/kWp
                  <span v-if="surface.shadow_loss_pct > 0" class="text-amber-700 dark:text-amber-300">
                    · Schatten {{ rounded(surface.shadow_loss_pct, 1) }} %
                  </span>
                </p>
                <p v-if="surface.is_assumption" class="text-[9.5px] text-amber-700 dark:text-amber-300">
                  Annahme, weil noch keine Module im Planer liegen.
                </p>
              </div>
            </div>
          </div>
        </div>
        <div class="mt-3">
          <p class="section-eyebrow">Quellen</p>
          <ul class="mt-1 space-y-1">
            <li v-for="source in result.assumptions || []" :key="source.key" class="text-[10px] leading-relaxed text-muted">
              <b class="text-ink">{{ source.label }}:</b> {{ source.value }}
              <span class="text-faint">({{ source.source }}, {{ source.year }})</span>
            </li>
          </ul>
          <p class="mt-2 text-[9.5px] leading-relaxed text-faint">
            Wetter: {{ result.meta?.weather_source }} · {{ result.meta?.weather_attribution }}.
            Lastprofile: synthetisch von SolarSicht (keine BDEW-/APCS-/HTW-Profile).
            Berechnung: {{ result.compute_ms }} ms. {{ result.meta?.disclaimer }}
          </p>
        </div>
      </details>
    </template>

    <div v-else class="rounded-xl border border-dashed border-line bg-card p-6 text-center text-[12px] text-muted">
      Noch kein Ergebnis. Klicke oben auf „Neu rechnen“.
    </div>
  </section>
</template>

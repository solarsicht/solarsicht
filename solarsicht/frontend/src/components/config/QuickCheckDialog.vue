<script setup>
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import { api } from '@/lib/api'
import { nf } from '@/lib/utils'
import { toast } from '@/lib/toast'
import {
  MONTH_SHORT,
  QUICK_BATTERY_SIZES,
  QUICK_EV_PRESETS,
  QUICK_HEAT_STANDARDS,
  QUICK_ORIENTATIONS,
  QUICK_PRESENCE,
  QUICK_TILTS,
  cumulativePath,
  defaultQuickForm,
  quickEnergyPatch,
  quickRequest,
  quickVerdict,
} from '@/lib/quickCheck'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, default: null },
})
const emit = defineEmits(['close', 'plan'])

const form = reactive(defaultQuickForm(props.site?.energy?.country || 'AT'))
const result = ref(null)
const loading = ref(false)
const error = ref('')
const handing = ref(false)
let sequence = 0
let timer = null

async function compute() {
  const id = ++sequence
  loading.value = true
  error.value = ''
  try {
    // Der erste Aufruf lädt evtl. das Wetter-Typjahr (PVGIS) – darum großzügig.
    const data = await api.post('quickcheck', quickRequest(form), { timeout: 90000 })
    if (id !== sequence) return
    result.value = data
  } catch (err) {
    if (id !== sequence) return
    error.value = err?.message || 'Schnellcheck konnte nicht berechnet werden.'
  } finally {
    if (id === sequence) loading.value = false
  }
}

function schedule(delay = 350) {
  clearTimeout(timer)
  timer = setTimeout(compute, delay)
}

watch(form, () => schedule(), { deep: true })
watch(() => props.open, (isOpen) => {
  if (isOpen) schedule(0)
}, { immediate: true })
onBeforeUnmount(() => clearTimeout(timer))

const res = computed(() => result.value?.result || null)
const suggestion = computed(() => result.value?.suggestion || null)
const verdict = computed(() => quickVerdict(res.value))
const kwpValue = computed(() => form.kwp ?? res.value?.pv_kwp ?? 8)
const retailValue = computed(() => form.retailCt ?? result.value?.inputs?.retail_ct_kwh ?? 28)
const feedInValue = computed(() => form.feedInCt ?? result.value?.inputs?.feed_in_ct_kwh ?? 8)
const chosenBattery = computed(() => res.value?.battery_kwh ?? null)
const curve = computed(() => (res.value
  ? cumulativePath(res.value.capex_net_eur, res.value.cumulative_eur, 320, 110, 14)
  : null))
const monthlyMax = computed(() => Math.max(1, ...(result.value?.monthly || []).map((m) => m.load_kwh)))
const batteryRows = computed(() => (result.value?.battery_compare || []).filter(
  (row) => QUICK_BATTERY_SIZES.includes(Number(row.battery_kwh)) || row.battery_kwh === chosenBattery.value,
))
const suggestedBattery = computed(() => suggestion.value?.battery_for_chosen_kwp ?? null)
const demandParts = computed(() => {
  const d = result.value?.demand
  if (!d) return []
  return [
    { label: 'Haushalt', kwh: d.household_kwh },
    d.ev_kwh > 0 ? { label: 'E-Auto (zu Hause)', kwh: d.ev_kwh } : null,
    d.heat_pump_kwh > 0 ? { label: 'Wärmepumpe', kwh: d.heat_pump_kwh } : null,
  ].filter(Boolean)
})
const toneClass = computed(() => ({
  good: 'border-accent-300 bg-accent-50 text-accent-900 dark:border-accent-800/70 dark:bg-accent-900/25 dark:text-accent-100',
  ok: 'border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-100',
  weak: 'border-red-300 bg-red-50 text-red-900 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-100',
}[verdict.value.tone]))

// Kompass: Halbkreis von Ost (links) über Süd (unten) nach West (rechts).
const compass = computed(() => {
  const cx = 110
  const cy = 22
  const r1 = 34
  const r2 = 88
  const point = (deg, r) => {
    // 90° (Ost) links, 180° (Süd) unten, 270° (West) rechts.
    const angle = ((deg - 90) / 180) * Math.PI
    return [cx - Math.cos(angle) * r, cy + Math.sin(angle) * r]
  }
  return QUICK_ORIENTATIONS.filter((item) => item.deg !== null).map((item) => {
    const from = item.deg - 22.5
    const to = item.deg + 22.5
    const [ax, ay] = point(Math.max(90, from), r2)
    const [bx, by] = point(Math.min(270, to), r2)
    const [cx2, cy2] = point(Math.min(270, to), r1)
    const [dx, dy] = point(Math.max(90, from), r1)
    const [lx, ly] = point(item.deg, (r1 + r2) / 2)
    return {
      ...item,
      path: `M${ax.toFixed(1)},${ay.toFixed(1)} A${r2},${r2} 0 0 0 ${bx.toFixed(1)},${by.toFixed(1)} `
        + `L${cx2.toFixed(1)},${cy2.toFixed(1)} A${r1},${r1} 0 0 1 ${dx.toFixed(1)},${dy.toFixed(1)} Z`,
      lx,
      ly,
    }
  })
})

function setKwp(value) {
  form.kwp = Math.round(Number(value) * 2) / 2
}
function useSuggestion() {
  form.kwp = null
  form.batteryKwh = null
}

async function continueInPlanner() {
  if (!props.site) return
  handing.value = true
  try {
    await api.put('site/energy', quickEnergyPatch(form))
    emit('plan', {
      pv_kwp: res.value?.pv_kwp ?? null,
      battery_kwh: res.value?.battery_kwh ?? null,
      orientation: form.orientation,
      tilt: form.tilt,
    })
  } catch (err) {
    toast.error(err?.message || 'Angaben konnten nicht übernommen werden.')
  } finally {
    handing.value = false
  }
}
</script>

<template>
  <ModalShell
    :open="open"
    size="2xl"
    title="Schnellcheck: Lohnt sich PV bei dir?"
    subtitle="Ein paar Fragen, sofort ein Ergebnis – mit echtem Wetter-Typjahr für deinen Standort. Für die genaue Planung mit Dach, Modulen und Wechselrichter geht es danach im Planer weiter."
    @close="emit('close')"
  >
    <div class="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
      <!-- Fragen -->
      <div class="space-y-3">
        <section class="rounded-xl border border-line bg-raised/30 p-3.5">
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-[12.5px] font-semibold text-ink">1 · Wer wohnt hier?</h3>
            <div class="segmented" role="group" aria-label="Land">
              <button type="button" :aria-pressed="form.country === 'AT'" @click="form.country = 'AT'; form.retailCt = null; form.feedInCt = null">AT</button>
              <button type="button" :aria-pressed="form.country === 'DE'" @click="form.country = 'DE'; form.retailCt = null; form.feedInCt = null">DE</button>
            </div>
          </div>
          <div class="mt-2.5 flex flex-wrap items-center gap-1.5">
            <button
              v-for="count in [1, 2, 3, 4, 5, 6]"
              :key="count"
              type="button"
              class="flex h-9 min-w-9 items-center justify-center gap-1 rounded-lg border px-2 text-[12px] font-semibold transition"
              :class="form.persons === count && !form.knowsConsumption
                ? 'border-accent-500 bg-accent-600 text-white'
                : 'border-line bg-card text-muted hover:text-ink'"
              :aria-pressed="form.persons === count && !form.knowsConsumption"
              @click="form.persons = count; form.knowsConsumption = false"
            >
              {{ count }}{{ count === 6 ? '+' : '' }}
            </button>
            <span class="ml-1 text-[11px] text-faint">Personen</span>
          </div>
          <label class="mt-2.5 flex items-center gap-2 text-[11.5px] text-muted">
            <input v-model="form.knowsConsumption" type="checkbox" class="toggle">
            Ich kenne meinen Jahresverbrauch
          </label>
          <div v-if="form.knowsConsumption" class="mt-2 flex items-center gap-2">
            <input v-model.number="form.annualKwh" type="range" min="1000" max="15000" step="100" class="range flex-1" aria-label="Jahresverbrauch">
            <span class="w-24 text-right text-[12px] font-semibold text-ink">{{ nf(form.annualKwh, 0) }} kWh</span>
          </div>
          <p class="help">Ohne Wärmepumpe und E-Auto – die kommen unten extra dazu.</p>
        </section>

        <section class="rounded-xl border border-line bg-raised/30 p-3.5">
          <h3 class="text-[12.5px] font-semibold text-ink">2 · Ist tagsüber jemand zu Hause?</h3>
          <div class="mt-2 grid gap-1.5 sm:grid-cols-3">
            <button
              v-for="item in QUICK_PRESENCE"
              :key="item.key"
              type="button"
              class="rounded-lg border p-2 text-left transition"
              :class="form.presence === item.key ? 'border-accent-500 bg-accent-50 dark:bg-accent-900/25' : 'border-line bg-card hover:border-faint/50'"
              :aria-pressed="form.presence === item.key"
              @click="form.presence = item.key"
            >
              <span class="block text-[11.5px] font-semibold text-ink">{{ item.label }}</span>
              <span class="mt-0.5 block text-[10px] leading-snug text-faint">{{ item.hint }}</span>
            </button>
          </div>
        </section>

        <section class="rounded-xl border border-line bg-raised/30 p-3.5">
          <h3 class="text-[12.5px] font-semibold text-ink">3 · E-Auto und Wärmepumpe</h3>
          <div class="mt-2 flex flex-wrap items-center gap-1.5">
            <span class="w-20 text-[11px] text-faint">E-Auto</span>
            <button
              v-for="km in QUICK_EV_PRESETS"
              :key="km"
              type="button"
              class="chip transition"
              :class="Number(form.evKm) === km ? '!border-accent-500 !bg-accent-600 !text-white' : 'hover:text-ink'"
              :aria-pressed="Number(form.evKm) === km"
              @click="form.evKm = km"
            >
              {{ km === 0 ? 'keins' : `${nf(km / 1000, 0)}.000 km` }}
            </button>
          </div>
          <div v-if="form.evKm > 0" class="mt-2 flex items-center gap-2 pl-[5.5rem]">
            <input v-model.number="form.evKm" type="range" min="2000" max="40000" step="1000" class="range flex-1" aria-label="Kilometer pro Jahr">
            <span class="w-24 text-right text-[11.5px] font-semibold text-ink">{{ nf(form.evKm, 0) }} km/J</span>
          </div>
          <div class="mt-3 flex flex-wrap items-center gap-1.5">
            <span class="w-20 text-[11px] text-faint">Wärmepumpe</span>
            <button type="button" class="chip transition" :class="!form.heatPump ? '!border-accent-500 !bg-accent-600 !text-white' : 'hover:text-ink'" :aria-pressed="!form.heatPump" @click="form.heatPump = false">keine</button>
            <button
              v-for="item in QUICK_HEAT_STANDARDS"
              :key="item.key"
              type="button"
              class="chip transition"
              :class="form.heatPump && form.heatStandard === item.key ? '!border-accent-500 !bg-accent-600 !text-white' : 'hover:text-ink'"
              :title="item.hint"
              :aria-pressed="form.heatPump && form.heatStandard === item.key"
              @click="form.heatPump = true; form.heatStandard = item.key"
            >
              {{ item.label }}
            </button>
          </div>
          <div v-if="form.heatPump" class="mt-2 flex items-center gap-2 pl-[5.5rem]">
            <input v-model.number="form.heatArea" type="range" min="60" max="350" step="10" class="range flex-1" aria-label="Beheizte Fläche">
            <span class="w-24 text-right text-[11.5px] font-semibold text-ink">{{ nf(form.heatArea, 0) }} m²</span>
          </div>
        </section>

        <section class="rounded-xl border border-line bg-raised/30 p-3.5">
          <h3 class="text-[12.5px] font-semibold text-ink">4 · Wohin zeigt dein Dach?</h3>
          <div class="mt-1 flex flex-wrap items-end gap-4">
            <svg viewBox="0 0 220 118" class="w-[220px] max-w-full" role="group" aria-label="Dachausrichtung">
              <text x="110" y="12" text-anchor="middle" class="fill-current text-faint" font-size="9">Haus</text>
              <rect x="96" y="15" width="28" height="14" rx="2" class="fill-current text-line" />
              <g
                v-for="seg in compass"
                :key="seg.key"
                class="cursor-pointer"
                role="button"
                :aria-pressed="form.orientation === seg.key"
                :aria-label="seg.label"
                tabindex="0"
                @click="form.orientation = seg.key"
                @keydown.enter.prevent="form.orientation = seg.key"
                @keydown.space.prevent="form.orientation = seg.key"
              >
                <path
                  :d="seg.path"
                  :class="form.orientation === seg.key ? 'fill-accent-600 stroke-accent-700' : 'fill-raised stroke-line hover:fill-accent-100 dark:hover:fill-accent-900/40'"
                  stroke-width="1"
                />
                <text
                  :x="seg.lx"
                  :y="seg.ly + 3.5"
                  text-anchor="middle"
                  font-size="10"
                  font-weight="600"
                  class="pointer-events-none"
                  :class="form.orientation === seg.key ? 'fill-white' : 'fill-current text-muted'"
                >{{ seg.short }}</text>
              </g>
            </svg>
            <div class="space-y-2">
              <button
                type="button"
                class="chip transition"
                :class="form.orientation === 'EW' ? '!border-accent-500 !bg-accent-600 !text-white' : 'hover:text-ink'"
                :aria-pressed="form.orientation === 'EW'"
                @click="form.orientation = 'EW'"
              >
                Ost-West (Satteldach, beide Seiten)
              </button>
              <div>
                <p class="text-[10.5px] text-faint">Neigung</p>
                <div class="segmented mt-1" role="group" aria-label="Dachneigung">
                  <button
                    v-for="item in QUICK_TILTS"
                    :key="item.value"
                    type="button"
                    :title="item.hint"
                    :aria-pressed="form.tilt === item.value"
                    @click="form.tilt = item.value"
                  >
                    {{ item.label }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section class="rounded-xl border border-line bg-raised/30 p-3.5">
          <div class="flex items-center justify-between gap-2">
            <h3 class="text-[12.5px] font-semibold text-ink">5 · Größe und Strompreis</h3>
            <button
              v-if="form.kwp !== null || form.batteryKwh !== null"
              type="button"
              class="btn-ghost btn-xs"
              @click="useSuggestion"
            >
              <AppIcon name="reset" :size="12" />
              Vorschlag verwenden
            </button>
          </div>
          <div class="mt-2.5">
            <div class="flex items-baseline justify-between">
              <span class="text-[11px] text-faint">Anlage <span v-if="form.kwp === null" class="badge-green !px-1.5 !py-0 !text-[9px]">Vorschlag</span></span>
              <span class="text-[13px] font-semibold text-ink">{{ nf(kwpValue, 1) }} kWp</span>
            </div>
            <input :value="kwpValue" type="range" min="1" max="20" step="0.5" class="range mt-1" aria-label="Anlagengröße" @input="setKwp($event.target.value)">
            <p class="help">≈ {{ nf(kwpValue * 5, 0) }} m² Dachfläche · bis 20 kWp</p>
          </div>
          <div class="mt-3">
            <span class="text-[11px] text-faint">Speicher</span>
            <div class="mt-1 flex flex-wrap gap-1.5">
              <button
                type="button"
                class="chip transition"
                :class="form.batteryKwh === null ? '!border-accent-500 !bg-accent-600 !text-white' : 'hover:text-ink'"
                :aria-pressed="form.batteryKwh === null"
                @click="form.batteryKwh = null"
              >
                automatisch
              </button>
              <button
                v-for="size in QUICK_BATTERY_SIZES"
                :key="size"
                type="button"
                class="chip transition"
                :class="form.batteryKwh === size ? '!border-accent-500 !bg-accent-600 !text-white' : 'hover:text-ink'"
                :aria-pressed="form.batteryKwh === size"
                @click="form.batteryKwh = size"
              >
                {{ size === 0 ? 'ohne' : `${size} kWh` }}
              </button>
            </div>
          </div>
          <div class="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <div class="flex items-baseline justify-between">
                <span class="text-[11px] text-faint">Strompreis heute</span>
                <span class="text-[12px] font-semibold text-ink">{{ nf(retailValue, 1) }} ct/kWh</span>
              </div>
              <input :value="retailValue" type="range" min="15" max="50" step="0.5" class="range mt-1" aria-label="Strompreis" @input="form.retailCt = Number($event.target.value)">
              <p class="help">Arbeitspreis inkl. Netz, ohne Grundgebühr</p>
            </div>
            <div>
              <div class="flex items-baseline justify-between">
                <span class="text-[11px] text-faint">Einspeisung</span>
                <span class="text-[12px] font-semibold text-ink">{{ nf(feedInValue, 1) }} ct/kWh</span>
              </div>
              <input :value="feedInValue" type="range" min="0" max="15" step="0.5" class="range mt-1" aria-label="Einspeisevergütung" @input="form.feedInCt = Number($event.target.value)">
              <p class="help">Was du für eingespeisten Strom bekommst</p>
            </div>
          </div>
        </section>
      </div>

      <!-- Ergebnis -->
      <div class="space-y-3 lg:sticky lg:top-0 lg:self-start">
        <div v-if="error && !res" class="rounded-xl border border-red-300 bg-red-50 p-4 text-[12px] text-red-800 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-200">
          {{ error }}
          <button type="button" class="btn-secondary btn-xs ml-2" @click="compute">Erneut</button>
        </div>
        <div v-else-if="!res" class="flex min-h-[240px] items-center justify-center rounded-xl border border-dashed border-line text-[12px] text-faint">
          <AppIcon name="refresh" :size="14" class="mr-2 animate-spin" />
          Rechne ein ganzes Jahr Stunde für Stunde …
        </div>

        <template v-else>
          <div class="relative rounded-xl border p-4 transition" :class="[toneClass, loading ? 'opacity-70' : '']">
            <AppIcon v-if="loading" name="refresh" :size="13" class="absolute right-3 top-3 animate-spin opacity-60" />
            <p class="text-[15px] font-semibold leading-snug">{{ verdict.title }}</p>
            <p class="mt-1 text-[11.5px] leading-relaxed opacity-80">{{ verdict.text }}</p>
            <p class="mt-2 text-[11px] opacity-75">
              {{ nf(res.pv_kwp, 1) }} kWp {{ result.inputs.orientation_label }}
              <template v-if="res.battery_kwh > 0">+ {{ nf(res.battery_kwh, 0) }} kWh Speicher</template>
              <template v-else>ohne Speicher</template>
              · Investition ≈ {{ nf(res.capex_net_eur, 0) }} €
              <template v-if="res.subsidy_eur > 0">(nach {{ nf(res.subsidy_eur, 0) }} € Förderung)</template>
            </p>
          </div>

          <div class="grid grid-cols-2 gap-2 sm:grid-cols-4" :class="loading ? 'opacity-70' : ''">
            <div class="rounded-xl border border-line bg-card p-3">
              <p class="text-[10px] font-semibold uppercase tracking-[0.08em] text-faint">Ertrag</p>
              <p class="mt-1 text-[17px] font-semibold text-ink">{{ nf(res.pv_kwh, 0) }}</p>
              <p class="text-[10px] text-faint">kWh im Jahr</p>
            </div>
            <div class="rounded-xl border border-line bg-card p-3">
              <p class="text-[10px] font-semibold uppercase tracking-[0.08em] text-faint">Selbst versorgt</p>
              <p class="mt-1 text-[17px] font-semibold text-ink">{{ nf(res.autarky * 100, 0) }} %</p>
              <p class="text-[10px] text-faint">deines Verbrauchs</p>
            </div>
            <div class="rounded-xl border border-line bg-card p-3">
              <p class="text-[10px] font-semibold uppercase tracking-[0.08em] text-faint">Ersparnis</p>
              <p class="mt-1 text-[17px] font-semibold text-ink">{{ nf(res.annual_savings_eur, 0) }} €</p>
              <p class="text-[10px] text-faint">im 1. Jahr</p>
            </div>
            <div class="rounded-xl border border-line bg-card p-3">
              <p class="text-[10px] font-semibold uppercase tracking-[0.08em] text-faint">Nach 20 Jahren</p>
              <p class="mt-1 text-[17px] font-semibold" :class="res.gain_20y_eur >= 0 ? 'text-accent-700 dark:text-accent-300' : 'text-red-600 dark:text-red-400'">{{ res.gain_20y_eur >= 0 ? '+' : '' }}{{ nf(res.gain_20y_eur, 0) }} €</p>
              <p class="text-[10px] text-faint">Bilanz</p>
            </div>
          </div>

          <div class="rounded-xl border border-line bg-card p-3.5">
            <div class="flex items-baseline justify-between gap-2">
              <h4 class="text-[12px] font-semibold text-ink">Dein Jahr: wie viel kommt vom eigenen Dach?</h4>
              <span class="text-[10px] text-faint">Verbrauch {{ nf(result.demand.total_kwh, 0) }} kWh</span>
            </div>
            <div class="mt-3 flex h-28 items-end gap-1.5">
              <div v-for="m in result.monthly" :key="m.month" class="flex flex-1 flex-col items-center gap-1">
                <div class="relative w-full overflow-hidden rounded-md bg-raised" :style="{ height: `${Math.max(14, (m.load_kwh / monthlyMax) * 92)}px` }" :title="`${nf(m.autarky * 100, 0)} % vom Dach · Verbrauch ${nf(m.load_kwh, 0)} kWh`">
                  <div class="absolute inset-x-0 bottom-0 rounded-md bg-amber-400 dark:bg-amber-500" :style="{ height: `${m.autarky * 100}%` }" />
                </div>
                <span class="text-[9.5px] text-faint">{{ MONTH_SHORT[m.month - 1] }}</span>
              </div>
            </div>
            <p class="mt-2 text-[10.5px] text-faint">
              Balkenhöhe = Verbrauch im Monat, gelb = davon vom eigenen Dach (inkl. Speicher).
              <template v-for="(part, index) in demandParts" :key="part.label">
                {{ index === 0 ? 'Verbrauch:' : '·' }} {{ part.label }} {{ nf(part.kwh, 0) }} kWh
              </template>
            </p>
          </div>

          <div class="rounded-xl border border-line bg-card p-3.5">
            <div class="flex items-baseline justify-between gap-2">
              <h4 class="text-[12px] font-semibold text-ink">Welcher Speicher passt?</h4>
              <span class="text-[10px] text-faint">bei {{ nf(res.pv_kwp, 1) }} kWp · Zeile anklicken zum Wählen</span>
            </div>
            <div class="mt-2 space-y-1">
              <button
                v-for="row in batteryRows"
                :key="row.battery_kwh"
                type="button"
                class="grid w-full grid-cols-[3.4rem_minmax(4.5rem,1fr)_2.8rem_4.4rem] items-center gap-1.5 sm:grid-cols-[4.5rem_minmax(0,1fr)_4.5rem_5.5rem] sm:gap-2 rounded-lg px-2 py-1.5 text-left text-[11px] transition"
                :class="row.battery_kwh === chosenBattery ? 'bg-accent-50 ring-1 ring-accent-400 dark:bg-accent-900/25' : 'hover:bg-raised'"
                @click="form.batteryKwh = row.battery_kwh"
              >
                <span class="flex items-center gap-1 font-semibold text-ink">
                  {{ row.battery_kwh === 0 ? 'ohne' : `${nf(row.battery_kwh, 1)} kWh` }}
                  <span v-if="row.battery_kwh === suggestedBattery" class="h-1.5 w-1.5 rounded-full bg-accent-500" title="Vorschlag" />
                </span>
                <span class="flex items-center gap-1.5">
                  <span class="bar-track flex-1"><span class="bar-fill block" :style="{ width: `${row.autarky * 100}%` }" /></span>
                  <span class="w-9 text-right text-muted">{{ nf(row.autarky * 100, 0) }} %</span>
                </span>
                <span class="text-right text-muted" :title="'Amortisation'">{{ row.payback_years ? `${nf(row.payback_years, 1)} J.` : '–' }}</span>
                <span class="text-right font-semibold" :class="row.battery_kwh === suggestedBattery ? 'text-accent-700 dark:text-accent-300' : 'text-muted'">
                  {{ row.gain_20y_eur >= 0 ? '+' : '' }}{{ nf(row.gain_20y_eur, 0) }} €
                </span>
              </button>
            </div>
            <p class="mt-2 text-[10.5px] leading-relaxed text-faint">
              Balken = selbst versorgt · dann Amortisation · Bilanz nach 20 Jahren. Grüner Punkt = Vorschlag (beste Bilanz; ein größerer Akku muss spürbar mehr bringen).
              Ein Speicher macht unabhängiger, rechnet sich aber nicht immer.
            </p>
          </div>

          <div class="grid gap-3 sm:grid-cols-2">
            <div class="rounded-xl border border-line bg-card p-3.5">
              <h4 class="text-[12px] font-semibold text-ink">Geld über 20 Jahre</h4>
              <svg v-if="curve" :viewBox="`0 0 ${curve.width} ${curve.height}`" class="mt-2 w-full" role="img" aria-label="Kumulierte Bilanz über 20 Jahre">
                <line x1="0" :x2="curve.width" :y1="curve.zeroY" :y2="curve.zeroY" class="stroke-current text-line" stroke-width="1" stroke-dasharray="3 3" />
                <polyline :points="curve.points" fill="none" class="stroke-accent-600 dark:stroke-accent-400" stroke-width="2.2" stroke-linejoin="round" />
                <circle v-if="curve.breakEven" :cx="curve.breakEven.x" :cy="curve.breakEven.y" r="4" class="fill-amber-400 stroke-card" stroke-width="1.5" />
                <text x="2" :y="curve.zeroY - 3" font-size="8.5" class="fill-current text-faint">0 €</text>
                <text x="14" :y="curve.height - 2" font-size="8.5" class="fill-current text-faint">Start</text>
                <text :x="curve.width - 14" :y="curve.height - 2" font-size="8.5" text-anchor="end" class="fill-current text-faint">Jahr {{ res.cumulative_eur.length }}</text>
                <text :x="curve.width - 14" y="10" font-size="9.5" font-weight="600" text-anchor="end" class="fill-current" :class="res.gain_20y_eur >= 0 ? 'text-accent-700 dark:text-accent-300' : 'text-red-600 dark:text-red-400'">{{ res.gain_20y_eur >= 0 ? '+' : '' }}{{ nf(res.gain_20y_eur, 0) }} €</text>
              </svg>
              <p class="mt-1 text-[10.5px] text-faint">
                Start bei −{{ nf(res.capex_net_eur, 0) }} €<template v-if="curve?.breakEven">, Punkt = bezahlt nach ≈ {{ nf(curve.breakEven.year, 1) }} Jahren</template>.
                Mit {{ nf(result.assumptions.price_escalation_pct, 1) }} % Strompreisanstieg pro Jahr.
              </p>
            </div>
            <div class="rounded-xl border border-line bg-card p-3.5">
              <h4 class="text-[12px] font-semibold text-ink">Größer oder kleiner?</h4>
              <p class="mt-1.5 text-[11px] leading-relaxed text-muted">
                Vorschlag für dich: <strong class="text-ink">{{ nf(suggestion.pv_kwp, 0) }} kWp</strong> – {{ suggestion.rule }}
              </p>
              <p v-if="suggestion.extra_npv_per_kwp_eur > 0" class="mt-1.5 text-[11px] leading-relaxed text-muted">
                Hast du mehr Dach, lohnt sich auch größer: Jedes weitere kWp bis 20 kWp bringt über 20 Jahre
                rund <strong class="text-ink">{{ nf(suggestion.extra_npv_per_kwp_eur, 0) }} €</strong> – vor allem über die Einspeisung.
              </p>
              <p v-else-if="suggestion.extra_npv_per_kwp_eur !== null" class="mt-1.5 text-[11px] leading-relaxed text-muted">
                Größer bringt hier kaum mehr: Zusätzlicher Strom würde fast nur eingespeist.
              </p>
              <p class="mt-1.5 text-[10.5px] text-faint">
                Standort: {{ result.weather.source }}<template v-if="result.weather.is_fallback"> (Ersatzdaten!)</template>,
                {{ nf(result.specific_yield_kwh_kwp, 0) }} kWh je kWp bei {{ result.inputs.orientation_label }}.
              </p>
            </div>
          </div>

          <details class="rounded-xl border border-line bg-raised/30 p-3 text-[10.5px] leading-relaxed text-faint">
            <summary class="cursor-pointer font-semibold text-muted">Was steckt in der Rechnung – und was nicht?</summary>
            <p class="mt-2">
              Gerechnet wird jede Stunde eines typischen Wetterjahres an deinem Standort: Verbrauchsprofil
              (Haushalt, E-Auto, Wärmepumpe), PV-Ertrag und Speicher. Kosten nach Richtwerten
              ({{ nf(result.assumptions.capex_pv_eur_kwp, 0) }} €/kWp, bei größeren Anlagen günstiger;
              Speicher {{ nf(result.assumptions.capex_battery_eur_kwh, 0) }} €/kWh); Wartung und
              Wechselrichter-Tausch sind enthalten, ebenso {{ result.assumptions.horizon_years }} Jahre Laufzeit.
            </p>
            <p class="mt-1.5">
              Nicht enthalten: Förderungen, Verschattung, genaue Dachfläche, Einspeisegrenzen, dynamische Tarife und
              Finanzierung. Ersparnis beim Sprit oder Heizen zählt hier nicht zur PV-Bilanz<template v-if="res.total_package.mobility_savings_eur > 0 || res.total_package.heat_pump_savings_eur > 0"> (mit E-Auto/Wärmepumpe kämen im 1. Jahr rund {{ nf(res.total_package.annual_savings_eur - res.annual_savings_eur, 0) }} € dazu)</template>.
              Das genaue Ergebnis liefert der Planer.
            </p>
          </details>
        </template>
      </div>
    </div>

    <template #footer>
      <span class="text-[10.5px] text-faint">Grobe Abschätzung – speichert nichts, bis du weitergehst.</span>
      <div class="flex gap-2">
        <button type="button" class="btn-secondary btn-sm" @click="emit('close')">Schließen</button>
        <button
          type="button"
          class="btn-primary btn-sm"
          :disabled="!res || handing"
          title="Personen, Verbrauch, E-Auto, Wärmepumpe und Preise in „Bedarf & Ziel“ übernehmen und den Planer öffnen"
          @click="continueInPlanner"
        >
          <AppIcon :name="handing ? 'refresh' : 'layers'" :size="14" :class="handing ? 'animate-spin' : ''" />
          Im Planer genau planen
        </button>
      </div>
    </template>
  </ModalShell>
</template>

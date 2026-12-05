<script setup>
import { computed } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { nf } from '@/lib/utils'

const props = defineProps({
  shortterm: { type: Object, default: null },
})

const h30 = computed(() => props.shortterm?.horizons?.['30'] || null)
const h60 = computed(() => props.shortterm?.horizons?.['60'] || null)
const isNight = computed(() => props.shortterm?.status === 'nacht')
const isMissing = computed(() => !props.shortterm || props.shortterm.status === 'keine_daten')
const curtailed = computed(() => Boolean(props.shortterm?.possibly_curtailed))
const possible30 = computed(() => h30.value?.moegliche_leistung_w)
const k = computed(() => props.shortterm?.k)

const reason = computed(() => {
  const parts = []
  if (props.shortterm?.grund) parts.push(`Grund: ${props.shortterm.grund}`)
  if (k.value !== null && k.value !== undefined) {
    parts.push(`Klarheitsindex k = ${nf(k.value, 2)}`)
  }
  if (props.shortterm?.hinweis) parts.push(props.shortterm.hinweis)
  return parts.join(' · ')
})

function kw(watts) {
  return nf((Number(watts) || 0) / 1000, 1)
}

function kwh(value) {
  return nf(Number(value) || 0, 1)
}
</script>

<template>
  <section v-if="shortterm" class="card overflow-hidden" :title="reason || 'Kurzfrist-Prognose aus der aktuellen Ist-Leistung'">
    <div class="p-4 sm:p-5">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex items-center gap-2">
          <span class="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-50 text-accent-700 dark:bg-accent-900/30 dark:text-accent-300">
            <AppIcon name="clock" :size="16" />
          </span>
          <div>
            <p class="text-[9.5px] font-semibold uppercase tracking-[0.12em] text-faint">Kurzfrist</p>
            <h3 class="text-[13px] font-semibold text-ink">Nächste 30 / 60 Minuten</h3>
          </div>
        </div>
        <span class="badge-neutral" :title="reason">{{ shortterm.grund || 'Kurzfrist-Prognose' }}</span>
      </div>

      <p v-if="isMissing" class="mt-3 text-[12px] text-muted">
        Die Kurzfrist-Prognose wird beim nächsten Durchlauf berechnet.
      </p>
      <p v-else-if="isNight" class="mt-3 text-[12px] text-muted">
        Die Sonne ist unter dem Horizont – für die nächste Stunde werden 0 W erwartet.
      </p>
      <div v-else class="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-faint">Nächste 30 Minuten</p>
          <p class="mt-1 text-xl font-semibold tabular-nums text-ink">
            ca. {{ kw(h30?.leistung_w) }} <span class="text-[11px] font-medium text-muted">kW</span>
            <span class="ml-1 text-[11px] font-normal text-muted">(mind. {{ kw(h30?.leistung_pessimistisch_w) }} kW)</span>
          </p>
          <p class="mt-0.5 text-[11px] text-muted">≈ {{ kwh(h30?.energie_kwh) }} kWh Energie</p>
        </div>
        <div class="rounded-xl border border-line bg-raised/40 p-3">
          <p class="text-[9.5px] font-semibold uppercase tracking-[0.1em] text-faint">Nächste 60 Minuten</p>
          <p class="mt-1 text-xl font-semibold tabular-nums text-ink">
            ca. {{ kw(h60?.leistung_w) }} <span class="text-[11px] font-medium text-muted">kW</span>
            <span class="ml-1 text-[11px] font-normal text-muted">(mind. {{ kw(h60?.leistung_pessimistisch_w) }} kW)</span>
          </p>
          <p class="mt-0.5 text-[11px] text-muted">≈ {{ kwh(h60?.energie_kwh) }} kWh Energie</p>
        </div>
      </div>

      <p
        v-if="curtailed && !isNight && !isMissing"
        class="mt-2.5 flex items-start gap-1.5 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] leading-snug text-amber-800 dark:border-amber-800/60 dark:bg-amber-950/30 dark:text-amber-300"
      >
        <AppIcon name="alert" :size="13" class="mt-0.5 shrink-0" />
        <span>
          Die Anlage liefert weniger, als das Licht erwarten lässt – evtl. abgeregelt oder Schnee.
          Möglich wären in 30 Minuten ca. {{ kw(possible30) }} kW.
        </span>
      </p>

      <p class="mt-2 text-[10px] leading-relaxed text-faint">
        Persistenz aus der aktuellen Ist-Leistung, Rücklauf zur Prognose über 90 Minuten.
        <span v-if="k !== null && k !== undefined">k = {{ nf(k, 2) }}.</span>
      </p>
    </div>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { timeFromTimestamp } from '@/lib/utils'

const props = defineProps({
  hints: { type: Array, default: () => [] },
  manualSnowHints: { type: Array, default: () => [] },
  date: { type: String, default: '' },
  site: { type: Object, default: null },
})
const emit = defineEmits(['open-snow', 'reset-snow'])

const ignored = ref(new Set())

const mpptMap = computed(() => {
  const map = new Map()
  for (const inverter of props.site?.inverters || []) {
    for (const mppt of inverter.mppts) {
      map.set(mppt.id, { name: mppt.name, inverter: inverter.name })
    }
  }
  return map
})

const fogHints = computed(() => props.hints.filter((hint) =>
  hint.type === 'fog_expected' && (!hint.date || hint.date === props.date),
))

const nowcastHints = computed(() => props.hints.filter((hint) =>
  hint.type === 'nowcast_invalid' && (!hint.date || hint.date === props.date),
))

const visible = computed(() => props.hints.filter((hint) => {
  if (hint.type === 'fog_expected' || hint.type === 'nowcast_invalid') return false
  const key = `${hint.type}:${hint.mppt_id}:${hint.since}`
  return !ignored.value.has(key)
}))

function hintKey(hint) {
  return `${hint.type}:${hint.mppt_id}:${hint.since}`
}

function ignore(hint) {
  ignored.value = new Set([...ignored.value, hintKey(hint)])
}

function mpptName(hint) {
  return mpptMap.value.get(hint.mppt_id)?.name || hint.mppt_id || 'MPPT'
}

function sinceLabel(hint) {
  if (!hint.since) return ''
  return `seit ${timeFromTimestamp(hint.since)} Uhr`
}
</script>

<template>
  <div v-if="visible.length || manualSnowHints.length || fogHints.length || nowcastHints.length" class="space-y-2">
    <div
      v-for="hint in fogHints"
      :key="`fog:${hint.date}`"
      class="flex items-start gap-3 rounded-xl border border-sky-300 bg-sky-50/90 p-3.5 shadow-soft dark:border-sky-800/60 dark:bg-sky-950/25"
      role="status"
    >
      <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300">
        <AppIcon name="cloud" :size="18" />
      </span>
      <div class="min-w-0">
        <p class="text-[12.5px] font-semibold text-sky-950 dark:text-sky-100">
          {{ hint.message || 'Hochnebel erwartet – Prognose deutlich reduziert' }}
        </p>
        <p class="mt-0.5 text-[11px] leading-relaxed text-sky-800/80 dark:text-sky-200/80">
          {{ hint.detail || 'Die Einstrahlung ist an diesem Tag voraussichtlich deutlich geringer als bei klarem Himmel.' }}
          <template v-if="hint.fog_share_pct !== null && hint.fog_share_pct !== undefined">
            ({{ Math.round(hint.fog_share_pct) }} % der Tagesstunden)
          </template>
        </p>
      </div>
    </div>

    <div
      v-for="hint in nowcastHints"
      :key="`nowcast:${hint.date}`"
      class="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50/80 p-3.5 shadow-soft dark:border-amber-900/50 dark:bg-amber-950/20"
      role="status"
    >
      <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300">
        <AppIcon name="alert" :size="18" />
      </span>
      <div class="min-w-0">
        <p class="text-[12.5px] font-semibold text-amber-950 dark:text-amber-100">
          {{ hint.message || 'Einstrahlungssensor ungültig – lokaler Abgleich aus' }}
        </p>
        <p class="mt-0.5 text-[11px] leading-relaxed text-amber-800/80 dark:text-amber-200/75">
          {{ hint.detail || 'Die Prognose bleibt unverändert. Prüfe den Sensor in Home Assistant.' }}
        </p>
      </div>
    </div>

    <div
      v-for="hint in manualSnowHints"
      :key="`manual:${hint.mppt_id}:${hint.since}`"
      class="flex flex-col gap-3 rounded-xl border border-sky-300 bg-sky-50/90 p-3.5 shadow-soft dark:border-sky-800/60 dark:bg-sky-950/25 sm:flex-row sm:items-center sm:justify-between"
      role="status"
    >
      <div class="flex min-w-0 items-start gap-3">
        <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-sky-100 text-sky-700 dark:bg-sky-900/40 dark:text-sky-300">
          <AppIcon name="snow" :size="18" />
        </span>
        <div class="min-w-0">
          <p class="text-[12.5px] font-semibold text-sky-950 dark:text-sky-100">
            {{ hint.message || 'Schnee scheint weg – Schnee-Einstellung zurücksetzen?' }}
          </p>
          <p class="mt-0.5 text-[11px] leading-relaxed text-sky-800/80 dark:text-sky-200/80">
            {{ hint.name || mpptName(hint) }} · seit mind. 2 Stunden wieder mindestens 70 % der
            schneefreien Prognose. Deine manuelle Einstellung bleibt aktiv, bis du sie zurücksetzt.
            <template v-if="sinceLabel(hint)"> ({{ sinceLabel(hint) }})</template>
          </p>
        </div>
      </div>
      <div class="flex shrink-0 items-center gap-1.5 pl-12 sm:pl-0">
        <button
          v-if="hint.mppt_id"
          type="button"
          class="btn-primary btn-sm"
          @click="emit('reset-snow', hint.mppt_id)"
        >
          <AppIcon name="check" :size="14" />
          Schnee zurücksetzen
        </button>
      </div>
    </div>

    <div
      v-for="hint in visible"
      :key="hintKey(hint)"
      class="flex flex-col gap-3 rounded-xl border border-amber-200 bg-amber-50/80 p-3.5 shadow-soft dark:border-amber-900/50 dark:bg-amber-950/20 sm:flex-row sm:items-center sm:justify-between"
    >
      <div class="flex min-w-0 items-start gap-3">
        <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300">
          <AppIcon name="snow" :size="18" />
        </span>
        <div class="min-w-0">
          <p class="text-[12.5px] font-semibold text-amber-950 dark:text-amber-100">{{ hint.message || `Auffälligkeit bei ${mpptName(hint)}` }}</p>
          <p class="mt-0.5 text-[11px] leading-relaxed text-amber-800/80 dark:text-amber-200/75">
            {{ mpptName(hint) }} · {{ sinceLabel(hint) }}
            <template v-if="hint.type === 'snow_suspected'"> · Ist-Wert deutlich unter Erwartung bei sonnigem Wetter. Nur ein Vorschlag – nichts wird automatisch geändert.</template>
          </p>
        </div>
      </div>
      <div class="flex shrink-0 items-center gap-1.5 pl-12 sm:pl-0">
        <button
          v-if="hint.type === 'snow_suspected' && hint.mppt_id"
          type="button"
          class="btn-primary btn-sm"
          @click="emit('open-snow', hint.mppt_id)"
        >
          <AppIcon name="snow" :size="14" />
          Schnee eintragen
        </button>
        <button type="button" class="btn-ghost btn-sm text-amber-900/70 hover:bg-amber-100/80 dark:text-amber-200/80 dark:hover:bg-amber-900/30" @click="ignore(hint)">
          <AppIcon name="eye-off" :size="14" />
          Ignorieren
        </button>
      </div>
    </div>
  </div>
</template>

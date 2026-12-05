<script setup>
import { computed } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { statusLabel } from '@/lib/stringCheck'

const props = defineProps({
  result: { type: Object, default: null },
  compact: { type: Boolean, default: false },
  showExplain: { type: Boolean, default: true },
})

const overall = computed(() => props.result?.overall || 'unknown')
const checks = computed(() => props.result?.checks || [])

const tone = computed(() => {
  if (overall.value === 'error') {
    return {
      box: 'border-red-200 bg-red-50/70 dark:border-red-900/50 dark:bg-red-950/25',
      badge: 'bg-red-100 text-red-700 dark:bg-red-900/40 dark:text-red-300',
      dot: 'text-red-600 dark:text-red-400',
    }
  }
  if (overall.value === 'warn') {
    return {
      box: 'border-amber-200 bg-amber-50/70 dark:border-amber-900/50 dark:bg-amber-950/25',
      badge: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200',
      dot: 'text-amber-600 dark:text-amber-400',
    }
  }
  if (overall.value === 'ok') {
    return {
      box: 'border-emerald-200 bg-emerald-50/60 dark:border-emerald-900/50 dark:bg-emerald-950/20',
      badge: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-200',
      dot: 'text-emerald-600 dark:text-emerald-400',
    }
  }
  return {
    box: 'border-line bg-raised/40',
    badge: 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300',
    dot: 'text-slate-400 dark:text-slate-500',
  }
})

function checkIcon(status) {
  if (status === 'ok') return 'check'
  if (status === 'warn') return 'alert'
  if (status === 'error') return 'x'
  return 'minus'
}

function checkTone(status) {
  if (status === 'ok') return 'text-emerald-600 dark:text-emerald-400'
  if (status === 'warn') return 'text-amber-600 dark:text-amber-400'
  if (status === 'error') return 'text-red-600 dark:text-red-400'
  return 'text-slate-400 dark:text-slate-500'
}
</script>

<template>
  <div v-if="result" class="rounded-lg border p-2.5" :class="tone.box">
    <div class="flex flex-wrap items-center gap-2">
      <span class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold" :class="tone.badge">
        <span aria-hidden="true">●</span>
        {{ statusLabel(overall) }}
      </span>
      <span v-if="result.summary" class="text-[11px] font-semibold text-ink">{{ result.summary }}</span>
      <span v-if="result.module_name" class="text-[10px] text-faint">{{ result.module_name }}</span>
    </div>

    <ul v-if="checks.length" class="mt-1.5 space-y-0.5" :class="compact ? 'text-[10px]' : 'text-[10.5px]'">
      <li
        v-for="check in checks"
        :key="check.key"
        class="flex items-start gap-1.5 leading-relaxed"
        :title="check.explanation || undefined"
      >
        <AppIcon :name="checkIcon(check.status)" :size="12" class="mt-[2px]" :class="checkTone(check.status)" />
        <span :class="check.status === 'unknown' ? 'text-faint' : 'text-muted'">{{ check.message }}</span>
      </li>
    </ul>
    <p v-else class="mt-1 text-[10.5px] leading-relaxed text-faint">
      Noch keine Verschaltung hinterlegt – trage je Anschluss Modultyp und Module in Serie ein.
    </p>

    <p class="mt-1.5 border-t border-line/60 pt-1.5 text-[9.5px] leading-relaxed text-faint">
      Ohne Gewähr – vor der Montage mit dem Datenblatt und einer Elektrofachkraft prüfen.
    </p>

    <details v-if="showExplain" class="mt-2 rounded-md border border-line/70 bg-card/60 px-2 py-1.5">
      <summary class="cursor-pointer text-[10px] font-semibold text-muted">Warum diese Prüfung?</summary>
      <div class="mt-1.5 space-y-1 text-[10px] leading-relaxed text-faint">
        <p>
          <b>Leerlaufspannung steigt bei Kälte.</b> Eine zu hohe Spannung zerstört den MPPT-Eingang.
          Deshalb rechnen wir mit der kältesten Auslegungstemperatur (Standard −20 °C).
        </p>
        <p>
          <b>Zu viel Strom wird nur begrenzt.</b> Der Tracker schneidet die Spitze ab – das kostet
          Ertrag, ist aber meist nicht gefährlich.
        </p>
        <p>
          <b>Zu hoher Kurzschlussstrom kann das Gerät beschädigen.</b> Vergleiche Isc mit dem
          maximalen Kurzschlussstrom pro MPPT im Datenblatt.
        </p>
        <p>
          <b>Arbeitsspannung über dem MPPT-Bereich:</b> Zwischen MPPT-Maximum und max. DC-Spannung
          entsteht kein Schaden, aber der Wechselrichter kann den optimalen Arbeitspunkt an kalten
          Tagen nicht einstellen – das kostet Ertrag.
        </p>
      </div>
    </details>
  </div>
</template>

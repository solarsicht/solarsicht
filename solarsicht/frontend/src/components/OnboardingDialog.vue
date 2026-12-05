<script setup>
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'

defineProps({
  open: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'plan', 'example'])
</script>

<template>
  <ModalShell
    :open="open"
    title="Willkommen bei SolarSicht"
    subtitle="Noch keine eigene Anlage? Du kannst die Beispielanlage ansehen oder direkt mit der Planung beginnen."
    size="lg"
    @close="emit('close')"
  >
    <div class="space-y-3">
      <button
        type="button"
        class="group flex w-full items-start gap-4 rounded-2xl border border-line bg-card p-4 text-left transition hover:border-accent-300 hover:bg-accent-50/50 dark:hover:bg-accent-900/10"
        @click="emit('example')"
      >
        <span class="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-700 dark:bg-sky-900/30 dark:text-sky-300">
          <AppIcon name="chart" :size="21" />
        </span>
        <span class="min-w-0 flex-1">
          <span class="block text-[13.5px] font-semibold text-ink">Beispielanlage ansehen</span>
          <span class="mt-1 block text-[11.5px] leading-relaxed text-muted">
            Die vorinstallierte Demo-Anlage mit drei Wechselrichtern und sechs MPPT-Flächen
            erkunden. Standort und Anlage kannst du später jederzeit anpassen.
          </span>
        </span>
        <AppIcon name="chevron-right" :size="17" class="mt-2 shrink-0 text-faint transition group-hover:translate-x-0.5" />
      </button>

      <button
        type="button"
        class="group flex w-full items-start gap-4 rounded-2xl border border-accent-300 bg-accent-50/60 p-4 text-left transition hover:border-accent-400 hover:bg-accent-50 dark:border-accent-800/60 dark:bg-accent-900/15 dark:hover:bg-accent-900/25"
        @click="emit('plan')"
      >
        <span class="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-accent-100 text-accent-700 dark:bg-accent-900/40 dark:text-accent-300">
          <AppIcon name="layers" :size="21" />
        </span>
        <span class="min-w-0 flex-1">
          <span class="block text-[13.5px] font-semibold text-ink">Neue Anlage planen</span>
          <span class="mt-1 block text-[11.5px] leading-relaxed text-muted">
            Leere Anlage mit Standortwahl auf der Karte. Danach wählst du im Anlagen-Planer deinen
            Wechselrichter – er wird automatisch übernommen. Unter „Wechselrichter &amp; MPPT“
            kontrollierst du ihn oder trägst ihn ohne Planer direkt ein (z. B. bestehende Anlage).
          </span>
        </span>
        <AppIcon name="chevron-right" :size="17" class="mt-2 shrink-0 text-faint transition group-hover:translate-x-0.5" />
      </button>

      <p class="flex items-start gap-2 rounded-xl border border-line/70 bg-raised/40 p-3 text-[10.5px] leading-relaxed text-faint">
        <AppIcon name="info" :size="13" class="mt-0.5 shrink-0" />
        <span>
          Beides lässt sich später umschalten: Die Beispielanlage kann jederzeit durch deine
          eigene Konfiguration ersetzt werden. Es gibt keine automatische Kalibrierung.
        </span>
      </p>
    </div>

    <template #footer>
      <button type="button" class="btn-secondary btn-sm" @click="emit('close')">Später</button>
    </template>
  </ModalShell>
</template>

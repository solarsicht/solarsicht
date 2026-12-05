<script setup>
import { computed, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import {
  LEGAL_CONSENT_LABEL,
  LEGAL_INTRO,
  LEGAL_SECTIONS,
  LEGAL_TITLE,
  LEGAL_VERSION,
} from '@/data/legal'

const props = defineProps({
  open: { type: Boolean, default: false },
  onboarding: { type: Boolean, default: false },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'accept'])

const understood = ref(false)

watch(
  () => props.open,
  (open) => {
    if (open) understood.value = false
  },
)

const title = computed(() => (props.onboarding ? 'Bevor du loslegst' : LEGAL_TITLE))
const canAccept = computed(() => !props.onboarding || understood.value)
</script>

<template>
  <ModalShell
    :open="open"
    :title="title"
    :subtitle="onboarding
      ? 'Bitte lies diesen Hinweis einmal. Danach kannst du SolarSicht ohne weitere Unterbrechung nutzen.'
      : 'Der Hinweis gilt dauerhaft für alle Prognosen und Berechnungen in SolarSicht.'"
    size="lg"
    :saving="saving"
    :closable="!onboarding"
    @close="emit('close')"
  >
    <div class="space-y-4">
      <div class="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-[12px] leading-relaxed text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
        <AppIcon name="alert" :size="17" class="mt-0.5 shrink-0" />
        <p>{{ LEGAL_INTRO }}</p>
      </div>

      <div class="max-h-[52vh] space-y-3 overflow-y-auto pr-1">
        <section v-for="section in LEGAL_SECTIONS" :key="section.title" class="rounded-xl border border-line bg-raised/30 p-3">
          <h3 class="text-[12px] font-semibold text-ink">{{ section.title }}</h3>
          <p
            v-for="paragraph in section.paragraphs"
            :key="paragraph"
            class="mt-1.5 text-[11.5px] leading-relaxed text-muted"
          >
            {{ paragraph }}
          </p>
        </section>
      </div>

      <label
        v-if="onboarding"
        class="flex cursor-pointer items-start gap-2.5 rounded-xl border border-line bg-card p-3 text-[12px] leading-relaxed text-ink"
      >
        <input v-model="understood" type="checkbox" class="mt-0.5 h-4 w-4 shrink-0 accent-accent-600" />
        <span>{{ LEGAL_CONSENT_LABEL }}</span>
      </label>

      <p class="text-[10px] text-faint">Textversion {{ LEGAL_VERSION }}</p>
    </div>

    <template #footer>
      <button v-if="!onboarding" type="button" class="btn-secondary btn-sm" @click="emit('close')">
        Schließen
      </button>
      <button
        v-if="onboarding"
        type="button"
        class="btn-primary btn-sm"
        :disabled="!canAccept || saving"
        @click="emit('accept')"
      >
        <AppIcon :name="saving ? 'refresh' : 'check'" :size="14" :class="saving ? 'animate-spin' : ''" />
        {{ saving ? 'Speichert…' : 'Verstanden & weiter' }}
      </button>
    </template>
  </ModalShell>
</template>

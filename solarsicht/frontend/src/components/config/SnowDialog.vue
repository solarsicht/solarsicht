<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import { deepClone, dateFromTimestamp, todayKey } from '@/lib/utils'
import { defaultSnow, sectionReset } from '@/lib/site'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  forecast: { type: Object, default: null },
  date: { type: String, default: null },
  initialMpptId: { type: String, default: '' },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const allMppts = computed(() => props.site.inverters.flatMap((inverter) =>
  inverter.mppts.map((mppt) => ({
    ...mppt,
    inverter_name: inverter.name,
  })),
))

const drafts = ref({})
const snowSlide = ref(0.3)
const highlighted = ref('')

watch(
  () => props.open,
  async (open) => {
    if (!open) return
    const next = {}
    for (const mppt of allMppts.value) {
      next[mppt.id] = deepClone(mppt.snow || defaultSnow())
      if (next[mppt.id].manual.until === undefined) next[mppt.id].manual.until = 'manual'
    }
    if (props.initialMpptId && next[props.initialMpptId]) {
      next[props.initialMpptId].manual.active = true
      next[props.initialMpptId].manual.coverage_pct = 100
      next[props.initialMpptId].manual.until = 'manual'
      highlighted.value = props.initialMpptId
    } else {
      highlighted.value = ''
    }
    drafts.value = next
    snowSlide.value = Number(props.site.model?.snow_slide ?? 0.3)
    await nextTick()
    if (props.initialMpptId) {
      setTimeout(() => {
        document.querySelector(`[data-snow-mppt="${props.initialMpptId}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' })
      }, 160)
    }
  },
  { immediate: true },
)

const targetDate = computed(() => props.date || todayKey())

function modelValue(mpptId) {
  const entries = (props.forecast?.strings || []).filter((entry) =>
    entry.mppt_id === mpptId && dateFromTimestamp(entry.timestamp) === targetDate.value,
  )
  if (!entries.length) return 0
  const max = Math.max(...entries.map((entry) => Number(entry.snow_coverage) || 0))
  return Math.round(max <= 1 ? max * 100 : max)
}

function toggleSnow(mpptId) {
  const draft = drafts.value[mpptId]
  if (!draft) return
  if (draft.manual.active && !draft.manual.set_at) draft.manual.set_at = new Date().toISOString()
  if (!draft.manual.active) draft.manual.set_at = null
}

function resetAll() {
  const next = {}
  for (const mppt of allMppts.value) next[mppt.id] = defaultSnow()
  drafts.value = next
  snowSlide.value = sectionReset('snow', props.site).snow_slide
  highlighted.value = ''
}

function save() {
  const next = deepClone(props.site)
  const changes = []
  for (const inverter of next.inverters) {
    for (const mppt of inverter.mppts) {
      const draft = drafts.value[mppt.id]
      if (!draft) continue
      const original = allMppts.value.find((m) => m.id === mppt.id)?.snow
      const changed = JSON.stringify(original || {}) !== JSON.stringify(draft)
      if (draft.manual.active) {
        draft.manual.set_at = draft.manual.set_at || new Date().toISOString()
      } else {
        draft.manual.set_at = null
      }
      mppt.snow = deepClone(draft)
      if (changed) {
        changes.push({
          id: mppt.id,
          manual: draft.manual.active
            ? {
                active: true,
                coverage_pct: draft.manual.coverage_pct,
                until: draft.manual.until,
              }
            : { active: false },
        })
      }
    }
  }
  next.model.snow_slide = Number(snowSlide.value)
  emit('save', { site: next, changes })
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Schnee auf Modulen"
    subtitle="Manuelle Bedeckung je MPPT – der Modellwert bleibt sichtbar, hat aber keinen Vorrang."
    size="xl"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="space-y-4">
      <div class="flex flex-col gap-4 rounded-xl border border-line bg-raised/50 p-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p class="text-[10.5px] font-semibold uppercase tracking-[0.12em] text-faint">Globaler Abrutsch-Koeffizient</p>
          <p class="mt-1 text-xs leading-relaxed text-muted">
            0 = Schnee bleibt lange liegen, 1 = rutscht schnell ab.
          </p>
        </div>
        <div class="flex w-full items-center gap-3 sm:w-64">
          <span class="text-[10px] text-faint">langsam</span>
          <input v-model.number="snowSlide" type="range" min="0" max="1" step="0.05" class="range flex-1" aria-label="Schnee-Abrutschkoeffizient" />
          <span class="text-[10px] text-faint">schnell</span>
          <span class="w-10 text-right text-sm font-semibold tabular-nums text-ink">{{ Number(snowSlide).toFixed(2).replace('.', ',') }}</span>
        </div>
      </div>

      <div class="space-y-2.5">
        <div
          v-for="mppt in allMppts"
          :key="mppt.id"
          :data-snow-mppt="mppt.id"
          class="rounded-xl border bg-card transition"
          :class="[
            highlighted === mppt.id ? 'border-accent-400 ring-2 ring-accent-500/15' : 'border-line',
            drafts[mppt.id]?.manual.active ? 'bg-accent-50/30 dark:bg-accent-900/10' : '',
          ]"
        >
          <div class="flex flex-wrap items-center gap-3 p-3.5">
            <span class="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-raised text-accent-600">
              <AppIcon name="snow" :size="18" />
            </span>
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-2">
                <p class="truncate text-[13px] font-semibold text-ink">{{ mppt.name }}</p>
                <span class="badge-neutral">{{ mppt.inverter_name }}</span>
                <span
                  v-if="drafts[mppt.id]?.manual.active"
                  class="badge-green"
                >Manuell</span>
              </div>
              <p class="mt-0.5 text-[11px] text-faint">
                {{ Number(mppt.power_kwp).toLocaleString('de-DE', { maximumFractionDigits: 2 }) }} kWp ·
                {{ mppt.tilt }}° Neigung · Modellwert: <span class="font-semibold text-muted">{{ modelValue(mppt.id) }} %</span>
              </p>
            </div>
            <label class="flex items-center gap-2 text-[11.5px] font-medium text-muted">
              <span class="hidden sm:inline">Schnee auf Modulen</span>
              <input
                v-model="drafts[mppt.id].manual.active"
                type="checkbox"
                class="toggle"
                :aria-label="`Schnee auf Modulen für ${mppt.name}`"
                @change="toggleSnow(mppt.id)"
              />
            </label>
          </div>

          <div v-if="drafts[mppt.id]?.manual.active" class="border-t border-line/70 px-3.5 py-3">
            <div class="grid gap-4 sm:grid-cols-[1fr_1fr]">
              <div>
                <span class="label">Bedeckung</span>
                <div class="segmented w-full" role="group" aria-label="Schneebedeckung">
                  <button
                    v-for="coverage in [25, 50, 75, 100]"
                    :key="coverage"
                    type="button"
                    class="flex-1"
                    :aria-pressed="drafts[mppt.id].manual.coverage_pct === coverage"
                    @click="drafts[mppt.id].manual.coverage_pct = coverage"
                  >
                    {{ coverage }} %
                  </button>
                </div>
              </div>
              <label class="block">
                <span class="label">Gilt bis</span>
                <select v-model="drafts[mppt.id].manual.until" class="select">
                  <option value="manual">ich abschalte</option>
                  <option value="tomorrow">morgen</option>
                  <option value="thaw">Tauwetter (Modell)</option>
                </select>
              </label>
            </div>
            <p class="mt-2.5 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-faint">
              <AppIcon name="info" :size="12" class="mt-0.5 shrink-0" />
              Der manuelle Wert übersteuert das Rechenmodell. Die Prognose berücksichtigt ihn ab dem nächsten Lauf.
            </p>
          </div>

          <div class="flex items-center justify-between gap-2 border-t border-line/60 px-3.5 py-2">
            <label class="flex items-center gap-2 text-[10.5px] text-faint">
              <input v-model="drafts[mppt.id].model_enabled" type="checkbox" class="h-3.5 w-3.5 rounded accent-accent-600" />
              Schneemodell für diesen MPPT aktiv
            </label>
            <span class="text-[10px] text-faint">{{ mppt.ha_power_entity ? 'HA-Sensor vorhanden' : 'kein HA-Sensor' }}</span>
          </div>
        </div>
      </div>

      <div class="flex items-start gap-3 rounded-xl border border-amber-200/70 bg-amber-50/80 p-3.5 dark:border-amber-900/50 dark:bg-amber-950/20">
        <span class="mt-0.5 text-amber-600 dark:text-amber-400"><AppIcon name="alert" :size="17" /></span>
        <p class="text-[12px] leading-relaxed text-amber-900/80 dark:text-amber-200/80">
          Der Hinweis „liefert kaum – Schnee?“ ist nur ein Vorschlag aus Ist-Werten. Ohne deine Bestätigung
          wird keine Einstellung verändert.
        </p>
      </div>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost btn-sm text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30" :disabled="saving" @click="resetAll">
        <AppIcon name="reset" :size="14" />
        Auf Standard zurücksetzen
      </button>
      <div class="flex items-center gap-2">
        <button type="button" class="btn-secondary btn-sm" :disabled="saving" @click="emit('close')">Abbrechen</button>
        <button type="button" class="btn-primary btn-sm" :disabled="saving" @click="save">
          <AppIcon v-if="saving" name="refresh" :size="14" class="animate-spin" />
          <AppIcon v-else name="check" :size="14" />
          {{ saving ? 'Speichern…' : 'Speichern' }}
        </button>
      </div>
    </template>
  </ModalShell>
</template>

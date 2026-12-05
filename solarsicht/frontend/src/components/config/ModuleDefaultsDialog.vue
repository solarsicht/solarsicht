<script setup>
import { computed, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import {
  MODULE_TECHS,
  MOUNTING_OPTIONS,
  TRACKING_OPTIONS,
  deepClone,
  moduleTech,
} from '@/lib/utils'
import { getModuleDefaults, sectionReset } from '@/lib/site'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const draft = ref(getModuleDefaults(props.site))
const applyToAll = ref(false)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    draft.value = getModuleDefaults(props.site)
    applyToAll.value = false
  },
  { immediate: true },
)

const currentTech = computed(() => moduleTech(draft.value.module_tech))
const mpptCount = computed(() => props.site.inverters.reduce((sum, inv) => sum + inv.mppts.length, 0))

function chooseTech(value) {
  draft.value.module_tech = value
  draft.value.temp_coeff_pct = moduleTech(value).coeff
}

function reset() {
  const defaults = sectionReset('modules', props.site).module_defaults
  draft.value = { ...defaults }
  applyToAll.value = false
}

function save() {
  const next = deepClone(props.site)
  next.model.module_defaults = {
    module_tech: draft.value.module_tech,
    temp_coeff_pct: Number(draft.value.temp_coeff_pct),
    install_year: draft.value.install_year === null || draft.value.install_year === '' ? null : Number(draft.value.install_year),
    mounting: draft.value.mounting,
    tracking: draft.value.tracking,
    dc_loss_pct: Number(draft.value.dc_loss_pct),
  }
  if (applyToAll.value) {
    for (const inverter of next.inverters) {
      for (const mppt of inverter.mppts) {
        mppt.module_tech = draft.value.module_tech
        mppt.temp_coeff_pct = Number(draft.value.temp_coeff_pct)
        mppt.install_year = next.model.module_defaults.install_year
        mppt.mounting = draft.value.mounting
        mppt.tracking = draft.value.tracking
        mppt.dc_loss_pct = Number(draft.value.dc_loss_pct)
      }
    }
  }
  emit('save', next)
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Module-Defaults"
    subtitle="Vorlage für neue MPPTs – bestehende Flächen bleiben unverändert, sofern du es nicht anwendest."
    size="lg"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="space-y-5">
      <section>
        <span class="label">Standard-Modultechnik</span>
        <div class="grid grid-cols-2 gap-2 sm:grid-cols-5">
          <button
            v-for="tech in MODULE_TECHS"
            :key="tech.value"
            type="button"
            class="rounded-xl border p-3 text-left transition"
            :class="draft.module_tech === tech.value ? 'border-accent-500 bg-accent-50/70 ring-2 ring-accent-500/15 dark:bg-accent-900/20' : 'border-line hover:border-faint/50 hover:bg-raised/60'"
            @click="chooseTech(tech.value)"
          >
            <span class="block text-[12px] font-semibold text-ink">{{ tech.label }}</span>
            <span class="mt-0.5 block text-[10.5px] text-faint">{{ tech.coeff.toFixed(2).replace('.', ',') }} %/°C</span>
          </button>
        </div>
        <p class="help">Die Technik setzt den Temperaturkoeffizienten als Standard – er kann je MPPT abweichen.</p>
      </section>

      <div class="grid gap-4 sm:grid-cols-2">
        <label class="block">
          <span class="label">Temperaturkoeffizient (%/°C)</span>
          <input v-model.number="draft.temp_coeff_pct" type="number" min="-1" max="0" step="0.01" class="input" />
          <span class="help">Typisch −0,50 bis −0,20. Aktuell: {{ currentTech.label }}</span>
        </label>
        <label class="block">
          <span class="label">Installationsjahr (optional)</span>
          <input v-model="draft.install_year" type="number" min="1980" max="2100" step="1" class="input" placeholder="z. B. 2022" />
          <span class="help">Wird für die jährliche Degradation verwendet.</span>
        </label>
        <label class="block">
          <span class="label">Montage</span>
          <select v-model="draft.mounting" class="select">
            <option v-for="option in MOUNTING_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select>
        </label>
        <label class="block">
          <span class="label">Tracking</span>
          <select v-model="draft.tracking" class="select">
            <option v-for="option in TRACKING_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option>
          </select>
        </label>
        <label class="block">
          <span class="label">DC-Verlust (%)</span>
          <input v-model.number="draft.dc_loss_pct" type="number" min="0" max="20" step="0.1" class="input" />
        </label>
      </div>

      <label class="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-raised/50 p-3.5">
        <input v-model="applyToAll" type="checkbox" class="mt-0.5 h-4 w-4 rounded accent-accent-600" />
        <span>
          <span class="block text-[12.5px] font-semibold text-ink">Auf alle {{ mpptCount }} vorhandenen MPPTs anwenden</span>
          <span class="mt-0.5 block text-[11px] leading-relaxed text-faint">
            Überschreibt Technik, Temperaturkoeffizient, Installationsjahr, Montage, Tracking und DC-Verlust.
          </span>
        </span>
      </label>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost btn-sm text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30" :disabled="saving" @click="reset">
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

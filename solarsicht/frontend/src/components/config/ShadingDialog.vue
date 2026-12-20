<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import ObstacleHelp from './ObstacleHelp.vue'
import ShadingDetectPanel from './ShadingDetectPanel.vue'
import {
  MONTHS_SHORT,
  clamp,
  deepClone,
  emptyGrid,
  normalizeGrid,
  normalizeMonthly,
} from '@/lib/utils'
import { defaultShadingProfile, normalizeSite } from '@/lib/site'
import { useSiteStore } from '@/stores/site'

const ObstacleWizard = defineAsyncComponent(() => import('./ObstacleWizard.vue'))

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])
const { state: siteState } = useSiteStore()

const allMppts = computed(() => props.site.inverters.flatMap((inverter) =>
  inverter.mppts.map((mppt) => ({
    ...mppt,
    inverter_name: inverter.name,
  })),
))

const drafts = ref({})
const selectedId = ref('')
const brush = ref(50)
const painting = ref(false)
const helpOpen = ref(false)
const wizardIndex = ref(-1)
const wizardSnapshot = ref(null)
const wizardIsNew = ref(false)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    const next = {}
    for (const mppt of allMppts.value) {
      next[mppt.id] = {
        obstacles: deepClone(mppt.obstacles || []),
        shading_profile: {
          mode: ['off', 'monthly', 'grid'].includes(mppt.shading_profile?.mode) ? mppt.shading_profile.mode : 'off',
          monthly: normalizeMonthly(mppt.shading_profile?.monthly),
          grid: normalizeGrid(mppt.shading_profile?.grid),
        },
      }
    }
    drafts.value = next
    selectedId.value = allMppts.value[0]?.id || ''
    helpOpen.value = false
    wizardIndex.value = -1
    wizardSnapshot.value = null
    wizardIsNew.value = false
  },
  { immediate: true },
)

watch(selectedId, () => {
  // Der Assistent gehört immer zu genau einem MPPT.
  if (wizardIndex.value >= 0) finishWizard(true)
})

const current = computed(() => (selectedId.value ? drafts.value[selectedId.value] : null))
const selectedMppt = computed(() => allMppts.value.find((m) => m.id === selectedId.value))
const selectedInverter = computed(() => selectedMppt.value?.inverter_name || '')
const wizardModuleHeight = computed(() => {
  const height = Number(selectedMppt.value?.mount_height_m)
  return Number.isFinite(height) && height > 0 ? Math.min(height, 30) : 4
})

function modeLabel(mode) {
  return { off: 'Aus', monthly: 'Monatlich', grid: 'Raster' }[mode] || 'Aus'
}

function paintCell(month, hour) {
  if (!current.value) return
  current.value.shading_profile.grid[month][hour] = brush.value
}

function beginPaint(event, month, hour) {
  if (event.button !== undefined && event.button !== 0) return
  painting.value = true
  paintCell(month, hour)
  event.preventDefault()
}

function windowPointerMove(event) {
  if (!painting.value) return
  const element = document.elementFromPoint(event.clientX, event.clientY)
  const cell = element?.closest?.('[data-heat-month]')
  if (!cell) return
  const month = Number(cell.getAttribute('data-heat-month'))
  const hour = Number(cell.getAttribute('data-heat-hour'))
  if (Number.isInteger(month) && Number.isInteger(hour)) paintCell(month, hour)
  event.preventDefault()
}

function endPaint() {
  painting.value = false
}

onMounted(() => {
  window.addEventListener('pointermove', windowPointerMove, { passive: false })
  window.addEventListener('pointerup', endPaint)
  window.addEventListener('pointercancel', endPaint)
})
onBeforeUnmount(() => {
  window.removeEventListener('pointermove', windowPointerMove)
  window.removeEventListener('pointerup', endPaint)
  window.removeEventListener('pointercancel', endPaint)
})

function heatStyle(value) {
  const v = Number(value) || 0
  if (v === 0) return { backgroundColor: 'rgba(100, 116, 139, 0.07)' }
  const alpha = 0.12 + (v / 100) * 0.72
  return {
    backgroundColor: `rgba(22, 163, 74, ${alpha})`,
    color: v >= 60 ? '#ffffff' : '#14532d',
  }
}

function openWizard(index, isNew = false) {
  const obstacles = current.value?.obstacles
  const obstacle = obstacles?.[index]
  if (!obstacle) return
  helpOpen.value = false
  wizardIndex.value = index
  wizardSnapshot.value = deepClone(obstacle)
  wizardIsNew.value = isNew
}

function finishWizard(apply = false) {
  const index = wizardIndex.value
  if (index < 0) return
  const obstacles = current.value?.obstacles
  if (!apply && obstacles) {
    if (wizardIsNew.value) {
      obstacles.splice(index, 1)
    } else if (wizardSnapshot.value) {
      Object.assign(obstacles[index], wizardSnapshot.value)
    }
  }
  wizardIndex.value = -1
  wizardSnapshot.value = null
  wizardIsNew.value = false
}

function addObstacle() {
  if (!current.value) return
  current.value.obstacles.push({ az_from: 100, az_to: 130, height: 20 })
  openWizard(current.value.obstacles.length - 1, true)
}

function editObstacle(index) {
  openWizard(index, false)
}

function removeObstacle(index) {
  if (wizardIndex.value === index) {
    wizardIndex.value = -1
    wizardSnapshot.value = null
    wizardIsNew.value = false
  } else if (wizardIndex.value > index) {
    wizardIndex.value -= 1
  }
  current.value?.obstacles.splice(index, 1)
}

function clearGrid() {
  if (!current.value) return
  current.value.shading_profile.grid = emptyGrid()
  current.value.shading_profile.monthly = Array(12).fill(0)
}

function applyTemplate(template) {
  if (!current.value) return
  const profile = current.value.shading_profile
  profile.mode = 'grid'
  const grid = emptyGrid()
  if (template === 'winter-morning') {
    for (const month of [10, 11, 0, 1]) {
      for (let hour = 8; hour <= 12; hour += 1) {
        grid[month][hour] = hour <= 10 ? 75 : 50
      }
    }
  } else if (template === 'winter-afternoon') {
    for (const month of [10, 11, 0, 1]) {
      for (let hour = 12; hour <= 16; hour += 1) {
        grid[month][hour] = hour <= 14 ? 50 : 75
      }
    }
  } else if (template === 'all-year-morning') {
    for (let month = 0; month < 12; month += 1) {
      for (let hour = 6; hour <= 11; hour += 1) {
        grid[month][hour] = hour <= 8 ? 50 : 25
      }
    }
  }
  profile.grid = grid
}

function resetCurrent() {
  if (!current.value) return
  wizardIndex.value = -1
  wizardSnapshot.value = null
  wizardIsNew.value = false
  helpOpen.value = false
  drafts.value[selectedId.value] = {
    obstacles: [],
    shading_profile: defaultShadingProfile(),
  }
}

function handleDetectApplied({ site: savedSite, mpptId }) {
  const id = mpptId || selectedId.value
  const savedMppt = savedSite?.inverters
    ?.flatMap((inverter) => inverter.mppts || [])
    .find((mppt) => mppt.id === id)
  if (savedMppt && drafts.value[id]) {
    drafts.value[id] = {
      obstacles: deepClone(savedMppt.obstacles || []),
      shading_profile: {
        mode: ['off', 'monthly', 'grid'].includes(savedMppt.shading_profile?.mode)
          ? savedMppt.shading_profile.mode
          : 'off',
        monthly: normalizeMonthly(savedMppt.shading_profile?.monthly),
        grid: normalizeGrid(savedMppt.shading_profile?.grid),
      },
    }
  }
  // Der Vorschlag wurde serverseitig gespeichert: Geöffneten Assistenten
  // schließen, weil sich seine Hindernisliste geändert haben kann.
  wizardIndex.value = -1
  wizardSnapshot.value = null
  wizardIsNew.value = false
  if (savedSite) {
    siteState.site = normalizeSite({
      ...savedSite,
      updated_at: savedSite.updated_at || props.site.updated_at || new Date().toISOString(),
    })
  }
}

function save() {
  const next = deepClone(props.site)
  for (const inverter of next.inverters) {
    for (const mppt of inverter.mppts) {
      const draft = drafts.value[mppt.id]
      if (!draft) continue
      // Das Backend erlaubt bei Obstacle nur die drei Geometriefelder plus
      // die optionalen OSM-Metadaten. source/osm_id dürfen nicht verloren
      // gehen, sonst könnte der Planer seine Hindernisse nicht ersetzen.
      mppt.obstacles = draft.obstacles.map((obstacle) => {
        const nextObstacle = {
          az_from: clamp(obstacle.az_from, 0, 360),
          az_to: clamp(obstacle.az_to, 0, 360),
          height: clamp(obstacle.height, 0, 90),
        }
        if (obstacle.source === 'osm' || obstacle.source === 'manual' || obstacle.source === 'messung') {
          nextObstacle.source = obstacle.source
        }
        if (obstacle.osm_id !== null && obstacle.osm_id !== undefined && obstacle.osm_id !== '') {
          nextObstacle.osm_id = String(obstacle.osm_id)
        }
        return nextObstacle
      })
      mppt.shading_profile = {
        mode: draft.shading_profile.mode,
        monthly: [...draft.shading_profile.monthly],
        grid: draft.shading_profile.grid.map((row) => [...row]),
      }
    }
  }
  wizardIndex.value = -1
  wizardSnapshot.value = null
  wizardIsNew.value = false
  emit('save', next)
}

const brushChoices = [0, 25, 50, 75, 100]
</script>

<template>
  <ModalShell
    :open="open"
    title="Verschattung je MPPT"
    subtitle="Hindernisse und ein selbst eingeschätztes Profil – ohne Automatik."
    size="2xl"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="space-y-5">
      <div class="flex flex-col gap-3 rounded-xl border border-line bg-raised/50 p-3.5 sm:flex-row sm:items-center sm:justify-between">
        <div class="min-w-0">
          <label class="label" for="shading-mppt">MPPT auswählen</label>
          <select id="shading-mppt" v-model="selectedId" class="select max-w-lg">
            <optgroup v-for="inverter in site.inverters" :key="inverter.id" :label="inverter.name">
              <option v-for="mppt in inverter.mppts" :key="mppt.id" :value="mppt.id">
                {{ mppt.name }} · {{ Number(mppt.power_kwp).toLocaleString('de-DE', { maximumFractionDigits: 2 }) }} kWp
              </option>
            </optgroup>
          </select>
        </div>
        <div class="flex flex-wrap items-center gap-2 text-[11px]">
          <span class="chip">{{ selectedInverter }}</span>
          <span class="chip">{{ selectedMppt?.azimuth ?? '–' }}° / {{ selectedMppt?.tilt ?? '–' }}°</span>
          <span class="badge-green">{{ modeLabel(current?.shading_profile.mode) }}</span>
        </div>
      </div>

      <div class="grid gap-5 xl:grid-cols-2">
        <section class="rounded-xl border border-line p-4">
          <div class="mb-3 flex items-start justify-between gap-3">
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <h3 class="text-sm font-semibold text-ink">Hindernisse an diesem MPPT</h3>
                <button
                  type="button"
                  class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-line bg-card text-[11px] font-bold text-accent-700 transition hover:border-accent-400 hover:bg-accent-50 dark:text-accent-300 dark:hover:bg-accent-900/30"
                  :aria-expanded="helpOpen"
                  aria-label="Hindernisse einfach erklärt"
                  @click="helpOpen = !helpOpen"
                >?</button>
              </div>
              <p class="help mt-0.5">
                für {{ selectedMppt?.name || 'MPPT' }}, Ausrichtung {{ selectedMppt?.azimuth ?? '–' }}°/{{ selectedMppt?.tilt ?? '–' }}°.
                Der Assistent erklärt die Geometrie, die Zahlenfelder bleiben für Profis.
              </p>
            </div>
            <button type="button" class="btn-secondary btn-xs shrink-0" :disabled="!current" @click="addObstacle">
              <AppIcon name="plus" :size="13" />
              Hindernis hinzufügen
            </button>
          </div>

          <ObstacleHelp v-if="helpOpen" @close="helpOpen = false" />

          <ObstacleWizard
            v-if="wizardIndex >= 0 && current"
            :key="`mppt-${selectedId}-wizard-${wizardIndex}`"
            class="mt-3"
            :obstacle="current.obstacles[wizardIndex]"
            :site="site"
            :mppt="selectedMppt"
            :default-module-height="wizardModuleHeight"
            :fresh="wizardIsNew"
            @close="finishWizard(false)"
            @apply="finishWizard(true)"
          />

          <div v-if="!current?.obstacles.length" class="mt-3 rounded-lg border border-dashed border-line px-3 py-5 text-center text-xs text-faint">
            Keine eigenen Hindernisse. Der globale Horizont gilt trotzdem.
          </div>
          <div v-else class="mt-3 space-y-2.5">
            <div
              v-for="(obstacle, index) in current.obstacles"
              :key="index"
              class="rounded-lg border p-3 transition"
              :class="wizardIndex === index
                ? 'border-accent-500 bg-accent-50/60 ring-2 ring-accent-500/15 dark:bg-accent-900/15'
                : 'border-line bg-raised/40'"
            >
              <p v-if="wizardIndex === index" class="mb-2 text-[10px] font-semibold text-accent-700 dark:text-accent-300">
                Assistent geöffnet – diese drei Felder aktualisieren sich live.
              </p>
              <div class="flex flex-wrap items-end gap-2">
                <label class="block min-w-[76px] flex-1">
                  <span class="label mb-1 text-[10px]">Azimut von</span>
                  <input v-model.number="obstacle.az_from" type="number" inputmode="decimal" min="0" max="360" step="0.1" class="input input-sm" />
                </label>
                <label class="block min-w-[76px] flex-1">
                  <span class="label mb-1 text-[10px]">bis</span>
                  <input v-model.number="obstacle.az_to" type="number" inputmode="decimal" min="0" max="360" step="0.1" class="input input-sm" />
                </label>
                <label class="block min-w-[76px] flex-1">
                  <span class="label mb-1 text-[10px]">Höhe (°)</span>
                  <input v-model.number="obstacle.height" type="number" inputmode="decimal" min="0" max="90" step="0.1" class="input input-sm" />
                </label>
                <div class="flex items-center gap-1">
                  <button
                    type="button"
                    class="icon-btn mb-0.5 h-8 w-8"
                    :class="wizardIndex === index
                      ? 'bg-accent-100 text-accent-700 dark:bg-accent-900/40 dark:text-accent-300'
                      : 'text-faint hover:bg-accent-50 hover:text-accent-700 dark:hover:bg-accent-900/30'"
                    :aria-label="`Hindernis ${index + 1} bearbeiten`"
                    @click="editObstacle(index)"
                  >
                    <AppIcon name="pencil" :size="15" />
                  </button>
                  <button
                    type="button"
                    class="icon-btn mb-0.5 h-8 w-8 text-faint hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/30"
                    :aria-label="`Hindernis ${index + 1} löschen`"
                    @click="removeObstacle(index)"
                  >
                    <AppIcon name="trash" :size="15" />
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div class="mt-4 space-y-2 rounded-lg bg-raised/50 p-3 text-[11px] leading-relaxed text-muted">
            <p class="flex gap-2"><AppIcon name="info" :size="14" class="mt-0.5 shrink-0 text-accent-600" />Hindernisse wirken nur auf Direktstrahlung. Diffuslicht bleibt erhalten.</p>
            <p class="flex gap-2"><AppIcon name="info" :size="14" class="mt-0.5 shrink-0 text-accent-600" />Globale Hindernisse werden zusätzlich auf der Karte „Horizont & Hindernisse“ gepflegt.</p>
          </div>
        </section>

        <section class="rounded-xl border border-line p-4">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h3 class="text-sm font-semibold text-ink">Verschattungsprofil</h3>
              <p class="help mt-0.5">Schätzung in Prozent, angewendet auf den Direktanteil.</p>
            </div>
            <div class="segmented" role="group" aria-label="Profilmodus">
              <button
                v-for="mode in ['off', 'monthly', 'grid']"
                :key="mode"
                type="button"
                :aria-pressed="current?.shading_profile.mode === mode"
                @click="current.shading_profile.mode = mode"
              >
                {{ modeLabel(mode) }}
              </button>
            </div>
          </div>

          <div v-if="current?.shading_profile.mode === 'off'" class="mt-4 rounded-lg border border-dashed border-line px-4 py-9 text-center">
            <span class="mx-auto mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-raised text-faint">
              <AppIcon name="shading" :size="20" />
            </span>
            <p class="text-xs font-medium text-muted">Kein Profil aktiv</p>
            <p class="mt-1 text-[11px] text-faint">Nur geometrische Hindernisse und der Horizont wirken.</p>
          </div>

          <div v-else-if="current?.shading_profile.mode === 'monthly'" class="mt-4 space-y-1.5">
            <div v-for="(value, month) in current.shading_profile.monthly" :key="month" class="flex items-center gap-3">
              <span class="w-8 shrink-0 text-[11px] font-medium text-muted">{{ MONTHS_SHORT[month] }}</span>
              <input
                v-model.number="current.shading_profile.monthly[month]"
                type="range"
                min="0"
                max="100"
                step="5"
                class="range flex-1"
                :aria-label="`Verschattung ${MONTHS_SHORT[month]}`"
              />
              <span class="w-11 text-right text-[11px] font-semibold tabular-nums text-ink">{{ value }} %</span>
            </div>
          </div>

          <div v-else-if="current?.shading_profile.mode === 'grid'" class="mt-4">
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-1.5">
                <span class="mr-0.5 text-[10.5px] font-semibold uppercase tracking-wide text-faint">Pinsel</span>
                <button
                  v-for="choice in brushChoices"
                  :key="choice"
                  type="button"
                  class="flex h-7 items-center gap-1.5 rounded-md border px-1.5 text-[10.5px] font-semibold transition"
                  :class="brush === choice ? 'border-accent-600 ring-2 ring-accent-500/20' : 'border-line'"
                  :aria-pressed="brush === choice"
                  @click="brush = choice"
                >
                  <span
                    class="h-3.5 w-3.5 rounded-sm border border-black/10"
                    :style="heatStyle(choice)"
                  />
                  {{ choice }}
                </button>
              </div>
              <span class="text-[10px] text-faint">Ziehen zum Malen (Maus & Touch)</span>
            </div>

            <div class="overflow-x-auto pb-2">
              <div class="min-w-[680px] select-none" style="touch-action: none">
                <div
                  class="grid gap-[2px]"
                  style="grid-template-columns: 2.25rem repeat(24, minmax(0, 1fr))"
                >
                  <span />
                  <span
                    v-for="hour in 24"
                    :key="`h-${hour}`"
                    class="text-center text-[8.5px] font-medium text-faint"
                  >
                    {{ hour - 1 }}
                  </span>
                  <template v-for="(row, month) in current.shading_profile.grid" :key="month">
                    <span class="flex items-center text-[9.5px] font-medium text-muted">{{ MONTHS_SHORT[month] }}</span>
                    <button
                      v-for="(value, hour) in row"
                      :key="`${month}-${hour}`"
                      type="button"
                      :data-heat-month="month"
                      :data-heat-hour="hour"
                      class="group relative aspect-square min-h-[18px] rounded-[3px] border border-black/[0.03] transition hover:ring-1 hover:ring-accent-500/60"
                      :style="heatStyle(value)"
                      :title="`${MONTHS_SHORT[month]}, ${hour}–${hour + 1} Uhr: ${value} %`"
                      :aria-label="`${MONTHS_SHORT[month]} ${hour} Uhr: ${value} Prozent`"
                      @pointerdown="beginPaint($event, month, hour)"
                    >
                      <span class="absolute inset-0 hidden items-center justify-center text-[8px] font-bold group-hover:flex">{{ value }}</span>
                    </button>
                  </template>
                </div>
              </div>
            </div>

            <div class="mt-3 flex flex-wrap items-center gap-1.5">
              <span class="mr-1 text-[10px] font-semibold uppercase tracking-wide text-faint">Vorlagen</span>
              <button type="button" class="btn-secondary btn-xs" @click="applyTemplate('winter-morning')">Winter vormittags</button>
              <button type="button" class="btn-secondary btn-xs" @click="applyTemplate('winter-afternoon')">Winter nachmittags</button>
              <button type="button" class="btn-secondary btn-xs" @click="applyTemplate('all-year-morning')">Ganzjährig morgens</button>
              <button type="button" class="btn-ghost btn-xs" @click="clearGrid">Leeren</button>
            </div>
            <p class="mt-2 text-[10.5px] leading-relaxed text-faint">
              Der Pinsel setzt den gewählten Prozentwert. Werte bleiben erhalten, wenn du zwischen Monatlich und Raster wechselst.
            </p>
          </div>
        </section>
      </div>

      <ShadingDetectPanel
        v-if="selectedMppt"
        :open="open"
        :site="site"
        :mppt="selectedMppt"
        :obstacles="current?.obstacles || []"
        :saving="saving"
        @applied="handleDetectApplied"
      />
    </div>

    <template #footer>
      <button type="button" class="btn-ghost btn-sm text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30" :disabled="saving" @click="resetCurrent">
        <AppIcon name="reset" :size="14" />
        Auf Standard zurücksetzen
      </button>
      <div class="flex items-center gap-2">
        <button type="button" class="btn-secondary btn-sm" :disabled="saving" @click="emit('close')">Abbrechen</button>
        <button type="button" class="btn-primary btn-sm" :disabled="saving" @click="save">
          <AppIcon v-if="saving" name="refresh" :size="14" class="animate-spin" />
          {{ saving ? 'Speichern…' : 'Speichern' }}
        </button>
      </div>
    </template>
  </ModalShell>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import { api } from '@/lib/api'
import { DIFFUSE_MODELS, WEATHER_MODELS, deepClone } from '@/lib/utils'
import { sectionReset } from '@/lib/site'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const draft = ref({
  diffuse_model: 'perez',
  albedo: 0.15,
  snow_albedo_enabled: true,
  snow_albedo_min_tilt: 60,
  weather_model: 'best_match',
  fog_detection: true,
  bias_learning: false,
  ghi_entity: '',
  temperature_entity: '',
})

const ghiEntities = ref([])
const temperatureEntities = ref([])
const entitiesAvailable = ref(true)
const entitiesLoading = ref(false)

async function loadEntities() {
  if (entitiesLoading.value) return
  entitiesLoading.value = true
  try {
    const [irradiance, temperature] = await Promise.all([
      api.get('ha/entities?kind=irradiance'),
      api.get('ha/entities?kind=temperature'),
    ])
    ghiEntities.value = irradiance?.entities || []
    temperatureEntities.value = temperature?.entities || []
    entitiesAvailable.value = Boolean(irradiance?.available || temperature?.available)
  } catch {
    ghiEntities.value = []
    temperatureEntities.value = []
    entitiesAvailable.value = false
  } finally {
    entitiesLoading.value = false
  }
}

watch(
  () => props.open,
  (open) => {
    if (!open) return
    draft.value = {
      diffuse_model: props.site.model?.diffuse_model === 'hay_davies' ? 'hay_davies' : 'perez',
      albedo: Number(props.site.model?.albedo ?? 0.15),
      snow_albedo_enabled: props.site.model?.snow_albedo_enabled !== false,
      snow_albedo_min_tilt: Number(props.site.model?.snow_albedo_min_tilt ?? 60),
      weather_model: props.site.model?.weather_model || 'best_match',
      fog_detection: props.site.model?.fog_detection !== false,
      bias_learning: props.site.model?.bias_learning === true,
      ghi_entity: props.site.station?.ghi_entity || '',
      temperature_entity: props.site.station?.temperature_entity || '',
    }
    loadEntities()
  },
  { immediate: true },
)

const totalKwp = computed(() =>
  props.site.inverters.reduce((sum, inv) => sum + inv.mppts.reduce((s, m) => s + Number(m.power_kwp || 0), 0), 0),
)
const totalAc = computed(() =>
  props.site.inverters.reduce((sum, inv) => sum + Number(inv.ac_power_kw || 0), 0),
)
const avgDcLoss = computed(() => {
  if (!totalKwp.value) return 0
  const weighted = props.site.inverters.reduce((sum, inv) =>
    sum + inv.mppts.reduce((s, m) => s + Number(m.power_kwp || 0) * Number(m.dc_loss_pct || 0), 0), 0)
  return weighted / totalKwp.value
})
const avgAcLoss = computed(() => {
  if (!totalAc.value) return 0
  const weighted = props.site.inverters.reduce((sum, inv) =>
    sum + Number(inv.ac_power_kw || 0) * Number(inv.ac_loss_pct || 0), 0)
  return weighted / totalAc.value
})
const selectedWeatherModel = computed(() =>
  WEATHER_MODELS.find((model) => model.value === draft.value.weather_model) || WEATHER_MODELS[0],
)

function reset() {
  draft.value = {
    ...sectionReset('losses', props.site),
    ghi_entity: props.site.station?.ghi_entity || '',
    temperature_entity: props.site.station?.temperature_entity || '',
  }
}

function save() {
  const next = deepClone(props.site)
  next.model.diffuse_model = draft.value.diffuse_model
  next.model.albedo = Number(draft.value.albedo)
  next.model.snow_albedo_enabled = draft.value.snow_albedo_enabled !== false
  next.model.snow_albedo_min_tilt = Math.min(
    90,
    Math.max(0, Number(draft.value.snow_albedo_min_tilt ?? 60)),
  )
  next.model.weather_model = draft.value.weather_model
  next.model.fog_detection = draft.value.fog_detection !== false
  next.model.bias_learning = draft.value.bias_learning === true
  next.station = {
    ...(next.station || {}),
    ghi_entity: String(draft.value.ghi_entity || '').trim() || null,
    temperature_entity: String(draft.value.temperature_entity || '').trim() || null,
  }
  emit('save', next)
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Verluste & Gewinne"
    subtitle="Strahlungsmodell, Albedo und Wetterquelle für die Berechnung."
    size="lg"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="space-y-5">
      <section>
        <span class="label">Diffusstrahlungsmodell</span>
        <div class="grid grid-cols-2 gap-2">
          <button
            v-for="model in DIFFUSE_MODELS"
            :key="model.value"
            type="button"
            class="rounded-xl border p-3.5 text-left transition"
            :class="draft.diffuse_model === model.value ? 'border-accent-500 bg-accent-50/70 ring-2 ring-accent-500/15 dark:bg-accent-900/20' : 'border-line hover:bg-raised/60'"
            @click="draft.diffuse_model = model.value"
          >
            <span class="block text-[13px] font-semibold text-ink">{{ model.label }}</span>
            <span class="mt-1 block text-[11px] leading-relaxed text-faint">
              {{ model.value === 'perez' ? 'Genauer bei wechselndem Himmel, Standard.' : 'Einfacher, schnell – gut für klare Tage.' }}
            </span>
          </button>
        </div>
      </section>

      <div class="grid gap-4 sm:grid-cols-2">
        <div class="block">
          <label class="block">
            <span class="label">Albedo (Bodenreflexion)</span>
            <div class="flex items-center gap-3">
              <input v-model.number="draft.albedo" type="range" min="0" max="0.4" step="0.01" class="range flex-1" aria-label="Albedo (Bodenreflexion)" />
              <input v-model.number="draft.albedo" type="number" min="0" max="0.4" step="0.01" class="input w-20 text-center" />
            </div>
            <span class="help">
              Gras 0,15–0,20 · heller Kies oder Beton 0,25–0,30 · Asphalt 0,08.
              Schnee hier <b>nicht</b> einstellen – der wird im Winter automatisch berücksichtigt (Schalter „Bei Schnee am Boden automatisch erhöhen“).
            </span>
            <span v-if="Number(draft.albedo) > 0.35" class="help font-semibold text-amber-700 dark:text-amber-300">
              Ein so hoher Wert gilt das ganze Jahr, auch im Sommer. Für Schnee bitte den Normalwert lassen.
            </span>
          </label>

          <label class="mt-3 flex items-start gap-3 rounded-xl border border-line bg-raised/40 p-3.5">
            <input
              v-model="draft.snow_albedo_enabled"
              type="checkbox"
              class="mt-0.5 h-4 w-4 rounded border-line text-accent-600 focus:ring-accent-500"
            />
            <span>
              <span class="block text-[13px] font-semibold text-ink">Bei Schnee am Boden automatisch erhöhen</span>
              <span class="mt-1 block text-[11px] leading-relaxed text-muted">
                Liegt Schnee am Boden, reflektiert er viel mehr Licht. Das gilt nur für steile Flächen
                und Fassaden ab der eingestellten Neigung – flachere Dächer rechnen weiter mit dem
                normalen Albedo-Wert. Frischer Schnee wird mit 0,8 angenommen, älterer mit 0,6 und bei
                Tauwetter Richtung 0,45. Die Schneehöhe kommt aus dem Wettermodell; fehlt sie, schätzt
                SolarSicht sie aus Schneefall und Schmelze. Ist irgendwo Schnee auf den Modulen
                gesetzt oder erkannt, gilt das auch als Hinweis auf Schnee am Boden. Das ist
                unabhängig von „Schnee auf den Modulen“.
              </span>
            </span>
          </label>

          <div class="mt-3 flex items-center gap-3 rounded-xl border border-line/70 bg-card/50 px-3 py-2.5">
            <span class="whitespace-nowrap text-[11px] font-medium text-muted">Albedo-Schnee ab Neigung</span>
            <input
              v-model.number="draft.snow_albedo_min_tilt"
              type="range"
              min="0"
              max="90"
              step="1"
              class="range flex-1"
              aria-label="Albedo-Schnee ab Neigung in Grad"
              :disabled="draft.snow_albedo_enabled === false"
            />
            <input
              v-model.number="draft.snow_albedo_min_tilt"
              type="number"
              min="0"
              max="90"
              step="1"
              class="input w-16 text-center"
              :disabled="draft.snow_albedo_enabled === false"
            />
            <span class="text-[11px] font-medium text-muted">°</span>
          </div>
          <p class="mt-1.5 px-1 text-[10px] leading-relaxed text-faint">
            Standard 60°. Darunter gilt immer der Regler „Albedo ohne Schnee“.
          </p>
        </div>
      </div>

      <section class="rounded-xl border border-line bg-raised/40 p-4">
        <label class="flex items-start gap-3">
          <input
            v-model="draft.fog_detection"
            type="checkbox"
            class="mt-0.5 h-4 w-4 rounded border-line text-accent-600 focus:ring-accent-500"
          />
          <span>
            <span class="block text-[13px] font-semibold text-ink">Hochnebel-Erkennung</span>
            <span class="mt-1 block text-[11px] leading-relaxed text-muted">
              Bei winterlichem Hochnebel rechnen Wettermodelle oft Sonne, obwohl unten dichter
              Nebel liegt. Ist die Luftfeuchte hoch, die Luft in der Höhe deutlich wärmer und der
              Wind schwach, begrenzt SolarSicht die Einstrahlung für heute und morgen. Die
              Vorhersage wird dadurch vorsichtiger – nie höher.
            </span>
          </span>
        </label>
      </section>

      <section class="rounded-xl border border-line bg-raised/40 p-4">
        <label class="flex items-start gap-3">
          <input
            v-model="draft.bias_learning"
            type="checkbox"
            class="mt-0.5 h-4 w-4 rounded border-line text-accent-600 focus:ring-accent-500"
          />
          <span>
            <span class="block text-[13px] font-semibold text-ink">Aus eigenen Messwerten lernen</span>
            <span class="mt-1 block text-[11px] leading-relaxed text-muted">
              SolarSicht vergleicht die Prognose der letzten 30 Tage mit dem gemessenen Ertrag und
              korrigiert die Prognose ab heute mit einem Faktor je Wetterlage (sonnig, wechselhaft,
              trüb, Hochnebel). Neuere Tage zählen stärker. Ab drei Vergleichstagen aktiv; die
              unkorrigierte Prognose bleibt im Tagesbalken und in Home Assistant sichtbar.
            </span>
          </span>
        </label>
      </section>

      <section>
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <span class="label">Lokale Wetterstation (optional)</span>
          <span v-if="entitiesLoading" class="text-[10px] text-faint">HA-Entitäten werden geladen…</span>
        </div>
        <p class="help mb-2">
          Misst deine Station die Globalstrahlung, gleicht SolarSicht die heutige Prognose mit den
          Messwerten seit Sonnenaufgang ab. Leer lassen = Funktion aus. Der Windsensor der Station
          wird nicht verwendet – der Wind kommt weiter aus dem Wettermodell.
        </p>
        <div class="grid gap-3 sm:grid-cols-2">
          <label class="block">
            <span class="label">Globalstrahlung (W/m², horizontal)</span>
            <input
              v-model="draft.ghi_entity"
              list="solarsicht-irradiance-entities"
              type="text"
              class="input font-mono text-[12px]"
              placeholder="sensor.…"
            />
            <datalist id="solarsicht-irradiance-entities">
              <option v-for="entity in ghiEntities" :key="entity.entity_id" :value="entity.entity_id">
                {{ entity.name }} · {{ entity.unit || 'W/m²' }}
              </option>
            </datalist>
            <span class="help">Nur Sensoren mit Geräteklasse „Einstrahlung“ bzw. Einheit W/m².</span>
          </label>
          <label class="block">
            <span class="label">Temperatur (optional, °C)</span>
            <input
              v-model="draft.temperature_entity"
              list="solarsicht-temperature-entities"
              type="text"
              class="input font-mono text-[12px]"
              placeholder="sensor.…"
            />
            <datalist id="solarsicht-temperature-entities">
              <option v-for="entity in temperatureEntities" :key="entity.entity_id" :value="entity.entity_id">
                {{ entity.name }} · {{ entity.unit || '°C' }}
              </option>
            </datalist>
            <span class="help">Wird für die Statusanzeige des lokalen Abgleichs gelesen.</span>
          </label>
        </div>
        <p v-if="!entitiesAvailable && !entitiesLoading" class="mt-2 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-amber-700 dark:text-amber-300">
          <AppIcon name="info" :size="12" class="mt-0.5 shrink-0" />
          Keine Home-Assistant-Verbindung oder keine passenden Sensoren gefunden. Du kannst die
          Entity-ID trotzdem von Hand eintragen.
        </p>
      </section>

      <section>
        <div class="flex flex-wrap items-baseline justify-between gap-2">
          <span class="label">Wettermodell</span>
          <span class="text-[10px] text-faint">Nur gültige Open-Meteo-Modelle für Österreich/Deutschland</span>
        </div>
        <div class="grid gap-2 sm:grid-cols-2">
          <button
            v-for="model in WEATHER_MODELS"
            :key="model.value"
            type="button"
            class="rounded-xl border p-3 text-left transition"
            :class="draft.weather_model === model.value ? 'border-accent-500 bg-accent-50/70 ring-2 ring-accent-500/15 dark:bg-accent-900/20' : 'border-line hover:bg-raised/60'"
            :aria-pressed="draft.weather_model === model.value"
            @click="draft.weather_model = model.value"
          >
            <span class="flex flex-wrap items-center gap-2">
              <span class="text-[12.5px] font-semibold text-ink">{{ model.label }}</span>
              <span class="chip">{{ model.horizon }}</span>
            </span>
            <span class="mt-0.5 block text-[10px] font-medium text-faint">{{ model.resolution }}</span>
            <span class="mt-1 block text-[11px] leading-relaxed text-muted">{{ model.description }}</span>
          </button>
        </div>
        <p class="help mt-2">
          Kurzreichweitige Modelle werden nach ihrer Reichweite automatisch mit ICON-Seamless aufgefüllt,
          damit die 7-Tage-Vorschau vollständig bleibt. Fehlt einem Modell die Strahlung, nutzt SolarSicht
          Best Match und weist darauf hin.
        </p>
        <p v-if="selectedWeatherModel" class="mt-1 text-[10px] text-faint">
          Ausgewählt: {{ selectedWeatherModel.label }} · {{ selectedWeatherModel.resolution }} ·
          Vorschau {{ selectedWeatherModel.horizon }}.
        </p>
      </section>

      <div class="rounded-xl border border-line bg-raised/50 p-4">
        <div class="flex items-center justify-between gap-2">
          <h3 class="text-sm font-semibold text-ink">Aktuell wirksame Verluste</h3>
          <span class="badge-neutral">aus Wechselrichtern & MPPTs</span>
        </div>
        <div class="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div class="rounded-lg bg-card p-3 text-center">
            <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">MPPTs</p>
            <p class="mt-1 text-sm font-semibold text-ink">{{ site.inverters.reduce((s, i) => s + i.mppts.length, 0) }}</p>
          </div>
          <div class="rounded-lg bg-card p-3 text-center">
            <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">DC gesamt</p>
            <p class="mt-1 text-sm font-semibold text-ink">{{ totalKwp.toFixed(2).replace('.', ',') }} kWp</p>
          </div>
          <div class="rounded-lg bg-card p-3 text-center">
            <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">DC-Verlust ⌀</p>
            <p class="mt-1 text-sm font-semibold text-ink">{{ avgDcLoss.toFixed(2).replace('.', ',') }} %</p>
          </div>
          <div class="rounded-lg bg-card p-3 text-center">
            <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">AC-Verlust ⌀</p>
            <p class="mt-1 text-sm font-semibold text-ink">{{ avgAcLoss.toFixed(2).replace('.', ',') }} %</p>
          </div>
        </div>
        <p class="mt-3 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-faint">
          <AppIcon name="info" :size="12" class="mt-0.5 shrink-0" />
          Die einzelnen Verluste stellst du je MPPT im Dialog „Wechselrichter & MPPT“ und je Wechselrichter direkt in dessen Karte ein.
        </p>
      </div>

      <div class="flex items-start gap-3 rounded-xl border border-accent-200/60 bg-accent-50/60 p-3.5 dark:border-accent-800/50 dark:bg-accent-900/15">
        <span class="mt-0.5 text-accent-700 dark:text-accent-300"><AppIcon name="activity" :size="16" /></span>
        <p class="text-[12px] leading-relaxed text-muted">
          Gewinne entstehen durch tiefere Temperaturen, Reflexion der Umgebung und ggf. bifaziale Module.
          Eine automatische Kalibrierung gibt es bewusst nicht.
        </p>
      </div>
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
          {{ saving ? 'Speichern…' : 'Speichern' }}
        </button>
      </div>
    </template>
  </ModalShell>
</template>

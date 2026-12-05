<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import 'leaflet/dist/leaflet.css'
import L from 'leaflet'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import { deepClone } from '@/lib/utils'
import { sectionReset } from '@/lib/site'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const timezones = [
  'Europe/Vienna', 'Europe/Berlin', 'Europe/Zurich', 'Europe/Paris',
  'Europe/Rome', 'Europe/Madrid', 'Europe/London', 'Europe/Amsterdam',
  'Europe/Brussels', 'Europe/Copenhagen', 'Europe/Stockholm', 'Europe/Warsaw',
  'Europe/Prague', 'Europe/Ljubljana', 'Europe/Budapest',
]

const draft = ref({
  latitude: 48.31,
  longitude: 14.29,
  elevation: 312,
  timezone: 'Europe/Vienna',
})
const mapEl = ref(null)
let map = null
let marker = null

const valid = computed(() => {
  const lat = Number(draft.value.latitude)
  const lon = Number(draft.value.longitude)
  return Number.isFinite(lat) && Number.isFinite(lon) && lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180
})

function loadDraft() {
  draft.value = {
    latitude: Number(props.site.latitude),
    longitude: Number(props.site.longitude),
    elevation: Number(props.site.elevation),
    timezone: props.site.timezone || 'Europe/Vienna',
  }
}

watch(
  () => props.open,
  async (open) => {
    if (!open) return
    loadDraft()
    await nextTick()
    setTimeout(initMap, 80)
  },
)

watch(
  () => [draft.value.latitude, draft.value.longitude],
  () => {
    if (!marker) return
    const lat = Number(draft.value.latitude)
    const lon = Number(draft.value.longitude)
    if (Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
      marker.setLatLng([lat, lon])
    }
  },
)

function initMap() {
  if (!mapEl.value || !props.open) return
  if (!map) {
    map = L.map(mapEl.value, {
      zoomControl: false,
      attributionControl: true,
    }).setView([Number(draft.value.latitude), Number(draft.value.longitude)], 13)
    L.control.zoom({ position: 'bottomright' }).addTo(map)
    L.tileLayer(new URLSearchParams(window.location.search).has('mock') ? 'https://tile.openstreetmap.org/{z}/{x}/{y}.png' : 'api/tiles/osm/{z}/{x}/{y}', {
      referrerPolicy: 'strict-origin-when-cross-origin',
      maxZoom: 20,
      attribution: '&copy; OpenStreetMap-Mitwirkende', maxNativeZoom: 19,
    }).addTo(map)
    const icon = L.divIcon({
      className: 'bg-transparent border-0',
      html: '<div class="map-pin"></div>',
      iconSize: [28, 28],
      iconAnchor: [14, 28],
    })
    marker = L.marker([Number(draft.value.latitude), Number(draft.value.longitude)], {
      icon,
      draggable: true,
    }).addTo(map)
    marker.on('dragend', () => {
      const position = marker.getLatLng()
      draft.value.latitude = Number(position.lat.toFixed(6))
      draft.value.longitude = Number(position.lng.toFixed(6))
    })
    map.on('click', (event) => {
      draft.value.latitude = Number(event.latlng.lat.toFixed(6))
      draft.value.longitude = Number(event.latlng.lng.toFixed(6))
      marker.setLatLng(event.latlng)
    })
  }
  map.invalidateSize()
  map.setView([Number(draft.value.latitude), Number(draft.value.longitude)], map.getZoom() || 13)
}

function centerMap() {
  if (!map) return
  const lat = Number(draft.value.latitude)
  const lon = Number(draft.value.longitude)
  if (Number.isFinite(lat) && Number.isFinite(lon)) {
    map.setView([lat, lon], Math.max(map.getZoom(), 13))
    marker?.setLatLng([lat, lon])
  }
}

function reset() {
  draft.value = { ...sectionReset('location', props.site) }
  centerMap()
}

function save() {
  if (!valid.value) return
  const next = deepClone(props.site)
  next.latitude = Number(draft.value.latitude)
  next.longitude = Number(draft.value.longitude)
  next.elevation = Number(draft.value.elevation)
  next.timezone = draft.value.timezone
  emit('save', next)
}

onMounted(async () => {
  if (props.open) {
    loadDraft()
    await nextTick()
    setTimeout(initMap, 80)
  }
})

onBeforeUnmount(() => {
  map?.remove()
  map = null
  marker = null
})
</script>

<template>
  <ModalShell
    :open="open"
    title="Standort"
    subtitle="Koordinaten, Höhe und Zeitzone bestimmen Sonnenstand und Wetterdaten."
    size="xl"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="grid gap-5 lg:grid-cols-[1.1fr_0.9fr]">
      <div class="order-2 space-y-4 lg:order-1">
        <div class="grid gap-4 sm:grid-cols-2">
          <label class="block">
            <span class="label">Breitengrad</span>
            <input v-model.number="draft.latitude" type="number" min="-90" max="90" step="0.000001" class="input" />
          </label>
          <label class="block">
            <span class="label">Längengrad</span>
            <input v-model.number="draft.longitude" type="number" min="-180" max="180" step="0.000001" class="input" />
          </label>
        </div>
        <div class="grid gap-4 sm:grid-cols-2">
          <label class="block">
            <span class="label">Höhe über Meer (m)</span>
            <input v-model.number="draft.elevation" type="number" min="0" max="5000" step="1" class="input" />
          </label>
          <label class="block">
            <span class="label">Zeitzone</span>
            <input v-model="draft.timezone" list="solarsicht-timezones" class="input" autocomplete="off" />
            <datalist id="solarsicht-timezones">
              <option v-for="tz in timezones" :key="tz" :value="tz" />
            </datalist>
          </label>
        </div>

        <div class="flex items-start gap-3 rounded-xl border border-accent-200/70 bg-accent-50/70 p-3.5 dark:border-accent-800/50 dark:bg-accent-900/15">
          <span class="mt-0.5 text-accent-700 dark:text-accent-300"><AppIcon name="info" :size="17" /></span>
          <p class="text-[12px] leading-relaxed text-muted">
            Der Pin lässt sich auf der Karte verschieben oder per Klick setzen. Änderungen am Standort
            verändern Horizont und Sonnenbahn – bitte nach dem Speichern die Prognose aktualisieren.
          </p>
        </div>

        <div class="grid grid-cols-2 gap-3">
          <div class="rounded-xl border border-line bg-raised/60 p-3">
            <p class="text-[10.5px] font-semibold uppercase tracking-wide text-faint">Breite</p>
            <p class="mt-1 font-mono text-sm font-medium text-ink">{{ Number(draft.latitude || 0).toFixed(5) }}°</p>
          </div>
          <div class="rounded-xl border border-line bg-raised/60 p-3">
            <p class="text-[10.5px] font-semibold uppercase tracking-wide text-faint">Länge</p>
            <p class="mt-1 font-mono text-sm font-medium text-ink">{{ Number(draft.longitude || 0).toFixed(5) }}°</p>
          </div>
        </div>
        <p v-if="!valid" class="text-xs font-medium text-red-600 dark:text-red-400">
          Bitte gültige Koordinaten eingeben (Breite −90…90, Länge −180…180).
        </p>
      </div>

      <div class="order-1 lg:order-2">
        <div class="overflow-hidden rounded-xl border border-line">
          <div ref="mapEl" class="h-[300px] w-full lg:h-[352px]" />
        </div>
        <div class="mt-2 flex items-center justify-between gap-3">
          <p class="text-[10.5px] text-faint">Kartendaten: OpenStreetMap-Mitwirkende (ODbL)</p>
          <button type="button" class="btn-ghost btn-xs" @click="centerMap">
            <AppIcon name="map-pin" :size="13" />
            Pin zentrieren
          </button>
        </div>
      </div>
    </div>

    <template #footer>
      <button type="button" class="btn-ghost btn-sm text-red-600 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/30" :disabled="saving" @click="reset">
        <AppIcon name="reset" :size="14" />
        Auf Standard zurücksetzen
      </button>
      <div class="flex items-center gap-2">
        <button type="button" class="btn-secondary btn-sm" :disabled="saving" @click="emit('close')">Abbrechen</button>
        <button type="button" class="btn-primary btn-sm" :disabled="saving || !valid" @click="save">
          <AppIcon v-if="saving" name="refresh" :size="14" class="animate-spin" />
          <AppIcon v-else name="check" :size="14" />
          {{ saving ? 'Speichern…' : 'Speichern' }}
        </button>
      </div>
    </template>
  </ModalShell>
</template>

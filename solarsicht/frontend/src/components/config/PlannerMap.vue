<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import 'leaflet/dist/leaflet.css'
import L from 'leaflet'
import { useDarkMode } from '@/composables/useDarkMode'

const props = defineProps({
  site: { type: Object, required: true },
  mode: { type: String, default: 'own' }, // 'own' | 'neighbors'
  buildings: { type: Array, default: () => [] },
  trees: { type: Array, default: () => [] },
  woods: { type: Array, default: () => [] },
  ownPolygon: { type: Array, default: null },
  fallbackPolygon: { type: Array, default: null },
  fallbackCenter: { type: Object, default: null },
  fallbackEnabled: { type: Boolean, default: false },
  selectedOsmId: { type: String, default: '' },
  selectedNeighborIds: { type: Array, default: () => [] },
  fitToken: { type: Number, default: 0 },
})
const emit = defineEmits(['select-own', 'toggle-neighbor', 'fallback-center', 'ready'])

const { isDark } = useDarkMode()
const mapEl = ref(null)
let map = null
let tiles = null
let featureLayer = null
let fallbackLayer = null
let centerMarker = null

// Tiles come through the SolarSicht server (api/tiles/...): Home Assistant
// suppresses the Referer for panel pages and the OSM tile servers block such
// requests (403). The server fetches with a proper User-Agent and caches.
// In the offline demo (?mock=1, no backend) the public URLs are used directly.
const TILE_LAYERS = {
  osm: {
    label: 'Karte',
    proxy: 'api/tiles/osm/{z}/{x}/{y}',
    direct: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>-Mitwirkende',
    darkFilter: true,
  },
  ortho_at: {
    label: 'Luftbild (Österreich)',
    proxy: 'api/tiles/ortho_at/{z}/{x}/{y}',
    direct: 'https://mapsneu.wien.gv.at/basemap/bmaporthofoto30cm/normal/google3857/{z}/{y}/{x}.jpeg',
    attribution: 'Luftbild: <a href="https://basemap.at" target="_blank" rel="noopener">basemap.at</a>',
    darkFilter: false,
  },
  ortho_world: {
    label: 'Luftbild (weltweit)',
    proxy: 'api/tiles/ortho_world/{z}/{x}/{y}',
    direct: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Luftbild: Esri, Maxar, Earthstar Geographics',
    darkFilter: false,
  },
}
const useProxy = !new URLSearchParams(window.location.search).has('mock')
let currentLayer = 'osm'
try {
  const saved = window.localStorage.getItem('solarsicht.mapLayer')
  if (saved && TILE_LAYERS[saved]) currentLayer = saved
} catch {
  // storage not available
}
let layerControl = null

function makeTileLayer(key) {
  const def = TILE_LAYERS[key]
  return L.tileLayer(useProxy ? def.proxy : def.direct, {
    maxNativeZoom: 19,
    maxZoom: 21,
    referrerPolicy: 'strict-origin-when-cross-origin',
    className: def.darkFilter && isDark.value ? 'solarsicht-dark-tiles' : '',
    attribution: def.attribution,
  })
}

function addTileLayer() {
  if (!map) return
  if (layerControl) {
    map.removeControl(layerControl)
    layerControl = null
  }
  if (tiles) map.removeLayer(tiles)
  const baseLayers = {}
  for (const key of Object.keys(TILE_LAYERS)) {
    const layer = makeTileLayer(key)
    baseLayers[TILE_LAYERS[key].label] = layer
    if (key === currentLayer) {
      tiles = layer
      layer.addTo(map)
    }
  }
  layerControl = L.control.layers(baseLayers, null, { position: 'topright', collapsed: false }).addTo(map)
  map.off('baselayerchange')
  map.on('baselayerchange', (event) => {
    tiles = event.layer
    const key = Object.keys(TILE_LAYERS).find((k) => TILE_LAYERS[k].label === event.name)
    if (key) {
      currentLayer = key
      try {
        window.localStorage.setItem('solarsicht.mapLayer', key)
      } catch {
        // ignore
      }
    }
  })
}

function getCenter() {
  if (!map) return null
  const c = map.getCenter()
  return { lat: Number(c.lat.toFixed(6)), lon: Number(c.lng.toFixed(6)) }
}

function latLngs(polygon) {
  return (polygon || []).map((point) => [Number(point[0]), Number(point[1])])
}

function onClickFeature(kind, feature) {
  if (props.mode === 'own') {
    if (kind === 'building') emit('select-own', feature)
    return
  }
  emit('toggle-neighbor', { kind, feature })
}

function addPolygon(polygon, options, clickHandler, tooltip) {
  if (!polygon || polygon.length < 3) return null
  const layer = L.polygon(latLngs(polygon), options)
  if (clickHandler) {
    layer.on('click', (event) => {
      L.DomEvent.stopPropagation(event.originalEvent || event)
      clickHandler()
    })
  }
  if (tooltip) layer.bindTooltip(tooltip, { sticky: true, direction: 'top' })
  layer.addTo(featureLayer)
  return layer
}

function isSelectedNeighbor(id) {
  return props.selectedNeighborIds.includes(String(id))
}

function renderFeatures() {
  if (!map || !featureLayer) return
  featureLayer.clearLayers()

  for (const wood of props.woods) {
    addPolygon(wood.polygon, {
      color: '#16a34a',
      weight: 1,
      fillColor: '#22c55e',
      fillOpacity: 0.12,
      interactive: false,
    }, null, null)
  }

  for (const building of props.buildings) {
    const id = String(building.id)
    const isOwn = props.mode === 'own' && id === String(props.selectedOsmId)
    const selected = props.mode === 'neighbors' && isSelectedNeighbor(id)
    const color = isOwn || selected ? '#15803d' : '#64748b'
    const fill = isOwn ? '#22c55e' : selected ? '#f59e0b' : '#94a3b8'
    const tooltip = [
      building.name || 'Gebäude',
      building.height_m ? `${building.height_m} m hoch` : 'Höhe unbekannt',
      props.mode === 'own' ? 'Antippen = dein Haus' : 'Antippen = Nachbar',
    ].join(' · ')
    addPolygon(building.polygon, {
      color,
      weight: isOwn || selected ? 3 : 1.6,
      fillColor: fill,
      fillOpacity: isOwn ? 0.35 : selected ? 0.3 : 0.16,
    }, () => onClickFeature('building', building), tooltip)
  }

  for (const tree of props.trees) {
    const id = String(tree.id)
    const selected = props.mode === 'neighbors' && isSelectedNeighbor(id)
    const marker = L.circleMarker([Number(tree.lat), Number(tree.lon)], {
      radius: selected ? 10 : 7,
      color: selected ? '#b45309' : '#15803d',
      weight: 2,
      fillColor: selected ? '#f59e0b' : '#22c55e',
      fillOpacity: 0.8,
    }).addTo(featureLayer)
    marker.bindTooltip(
      `${tree.name || 'Baum'}${tree.height_m ? ` · ${tree.height_m} m` : ''}`,
      { direction: 'top' },
    )
    marker.on('click', (event) => {
      L.DomEvent.stopPropagation(event.originalEvent || event)
      onClickFeature('tree', tree)
    })
  }

  if (props.ownPolygon && props.ownPolygon.length >= 3) {
    addPolygon(props.ownPolygon, {
      color: '#16a34a',
      weight: 3,
      dashArray: '5 3',
      fill: false,
      interactive: false,
    }, null, 'Dein Haus')
  }
}

function renderFallback() {
  if (!map || !fallbackLayer) return
  fallbackLayer.clearLayers()
  if (centerMarker) {
    map.removeLayer(centerMarker)
    centerMarker = null
  }
  if (!props.fallbackEnabled) return
  if (props.fallbackPolygon && props.fallbackPolygon.length >= 3) {
    L.polygon(latLngs(props.fallbackPolygon), {
      color: '#0ea5e9',
      weight: 2.5,
      dashArray: '6 4',
      fillColor: '#38bdf8',
      fillOpacity: 0.18,
      interactive: false,
    }).addTo(fallbackLayer)
  }
  const center = props.fallbackCenter
  if (center) {
    const icon = L.divIcon({
      className: 'bg-transparent border-0',
      html: '<div class="map-pin"></div>',
      iconSize: [28, 28],
      iconAnchor: [14, 28],
    })
    centerMarker = L.marker([Number(center.lat), Number(center.lon)], {
      icon,
      draggable: true,
      zIndexOffset: 500,
    }).addTo(fallbackLayer)
    centerMarker.on('dragend', () => {
      const position = centerMarker.getLatLng()
      emit('fallback-center', {
        lat: Number(position.lat.toFixed(7)),
        lon: Number(position.lng.toFixed(7)),
      })
    })
  }
}

let resizeObserver = null

function fitToData(attempt = 0) {
  if (!map) return
  // Inside the opening dialog the container can still be 0 px wide; a
  // fitBounds then zooms out to a whole region. Wait until it has a size.
  map.invalidateSize()
  const size = map.getSize()
  if ((size.x < 80 || size.y < 80) && attempt < 20) {
    setTimeout(() => fitToData(attempt + 1), 150)
    return
  }
  // Neu geladene Gebäude ohne das bisher markierte Haus (Karte zu einem
  // anderen Haus geschoben): nicht zum alten Haus zurückspringen. 07.12.26
  let ownInLoadedArea = true
  if (props.ownPolygon?.length >= 3 && props.buildings.length) {
    try {
      const loaded = L.latLngBounds(props.buildings.flatMap((building) => latLngs(building.polygon)))
      ownInLoadedArea = loaded.pad(0.2).contains(L.latLngBounds(latLngs(props.ownPolygon)).getCenter())
    } catch {
      ownInLoadedArea = true
    }
  }
  const target = props.ownPolygon?.length >= 3 && ownInLoadedArea
    ? latLngs(props.ownPolygon)
    : props.fallbackPolygon?.length >= 3 && ownInLoadedArea
      ? latLngs(props.fallbackPolygon)
      : props.buildings.length
        ? props.buildings.flatMap((building) => latLngs(building.polygon))
        : null
  if (target && target.length >= 3) {
    try {
      map.fitBounds(L.latLngBounds(target), { padding: [24, 24], maxZoom: 19 })
      if (map.getZoom() < 15) map.setView(L.latLngBounds(target).getCenter(), 17)
      return
    } catch {
      // Bei kaputten Polygonen bleibt die Standortansicht.
    }
  }
  map.setView([Number(props.site.latitude), Number(props.site.longitude)], 17)
}

function invalidate() {
  nextTick(() => {
    map?.invalidateSize()
    renderFeatures()
    renderFallback()
  })
}

watch(
  () => [props.buildings, props.trees, props.woods, props.ownPolygon,
    props.selectedOsmId, props.selectedNeighborIds, props.mode, props.fallbackEnabled],
  () => {
    renderFeatures()
    renderFallback()
  },
  { deep: true },
)

watch(() => props.fallbackPolygon, renderFallback, { deep: true })
watch(() => props.fallbackCenter, renderFallback, { deep: true })

watch(isDark, () => {
  addTileLayer()
})

watch(() => props.fitToken, () => {
  nextTick(() => {
    map?.invalidateSize()
    fitToData()
  })
})

onMounted(async () => {
  if (!mapEl.value) return
  await nextTick()
  map = L.map(mapEl.value, {
    zoomControl: true,
    attributionControl: true,
    preferCanvas: true,
  }).setView([Number(props.site.latitude), Number(props.site.longitude)], 17)
  addTileLayer()
  L.control.scale({ imperial: false, position: 'bottomleft' }).addTo(map)
  featureLayer = L.layerGroup().addTo(map)
  fallbackLayer = L.layerGroup().addTo(map)
  map.on('click', (event) => {
    if (props.mode !== 'own' || !props.fallbackEnabled) return
    emit('fallback-center', {
      lat: Number(event.latlng.lat.toFixed(7)),
      lon: Number(event.latlng.lng.toFixed(7)),
    })
  })
  renderFeatures()
  renderFallback()
  setTimeout(() => {
    map?.invalidateSize()
    fitToData()
  }, 120)
  // 08.12.26: Im Dialog bzw. beim Schrittwechsel bekommt der Container seine
  // endgültige Größe oft erst später. Ohne Nachmessen lädt Leaflet dann nur
  // die Kacheln für die alte (schmale) Größe – Rest bleibt grau.
  if (typeof ResizeObserver !== 'undefined') {
    let pending = 0
    resizeObserver = new ResizeObserver(() => {
      cancelAnimationFrame(pending)
      pending = requestAnimationFrame(() => map?.invalidateSize({ pan: false }))
    })
    resizeObserver.observe(mapEl.value)
  }
  emit('ready')
})

onBeforeUnmount(() => {
  resizeObserver?.disconnect()
  resizeObserver = null
  map?.remove()
  map = null
  tiles = null
  featureLayer = null
  fallbackLayer = null
  centerMarker = null
})

defineExpose({ invalidate, fitToData, getCenter })
</script>

<template>
  <div class="relative overflow-hidden rounded-xl border border-line bg-raised/40">
    <div ref="mapEl" class="h-[300px] w-full sm:h-[420px]" />
    <div class="pointer-events-none absolute left-2 top-2 z-[400] rounded-lg border border-line bg-card/90 px-2.5 py-1.5 text-[10.5px] font-semibold text-muted shadow-sm backdrop-blur">
      {{ mode === 'own' ? 'Antippen: dein Haus' : 'Antippen: Nachbar oder Baum' }}
    </div>
  </div>
</template>

<style>
.solarsicht-dark-tiles {
  filter: invert(1) hue-rotate(180deg) brightness(0.9) contrast(0.9);
}
</style>

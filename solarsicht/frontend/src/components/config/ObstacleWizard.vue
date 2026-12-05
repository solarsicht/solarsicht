<script>
// Hilfswerte bleiben bewusst außerhalb des Hindernis-Objekts: Das Backend
// erlaubt bei Obstacle nur az_from/az_to/height (extra="forbid"). Der Cache
// hält die Assistenten-Eingaben nur im Browser, solange der Dialog offen ist.
const helperCache = new WeakMap()
</script>

<script setup>
defineOptions({ inheritAttrs: false })
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import ObstacleGlyph from './ObstacleGlyph.vue'
import { sunPosition } from '@/lib/solar'
import {
  centerAzimuth,
  clampNumber,
  elevationAngle,
  formatClock,
  obstacleHeightFromAngle,
  roundTo,
  sectorPath,
  sectorSegments,
  sectorSpan,
  shadeTimes,
  wedgeFromPosition,
  widthFromSector,
  wrapAzimuth,
} from '@/lib/obstacleGeometry'

const props = defineProps({
  obstacle: { type: Object, required: true },
  site: { type: Object, required: true },
  mppt: { type: Object, default: null },
  defaultModuleHeight: { type: Number, default: 4 },
  fresh: { type: Boolean, default: false },
  initialStep: { type: Number, default: 1 },
})
const emit = defineEmits(['close', 'apply'])

// Shown as its own full-width overlay above the settings dialog, so the
// map and side view get enough room. Escape closes only the assistant.
// (Muss in <script setup> stehen: nur dort sind `emit` und die
// Lifecycle-Hooks an die Komponenteninstanz gebunden.)
function onWizardKey(event) {
  if (event.key === 'Escape') {
    event.stopImmediatePropagation()
    emit('close')
  }
}
onMounted(() => document.addEventListener('keydown', onWizardKey, true))
onBeforeUnmount(() => document.removeEventListener('keydown', onWizardKey, true))

const KIND_PRESETS = {
  tree: {
    label: 'Baum',
    hint: '12 m hoch · 6 m breit · 15 m weg',
    height: 12,
    width: 6,
    distance: 15,
  },
  forest: {
    label: 'Wald / Baumreihe',
    hint: '20 m hoch · 60 m breit · 40 m weg',
    height: 20,
    width: 60,
    distance: 40,
  },
  house: {
    label: 'Nachbarhaus',
    hint: '8 m hoch · 12 m breit · 20 m weg',
    height: 8,
    width: 12,
    distance: 20,
  },
  chimney: {
    label: 'Schornstein / Gaube',
    hint: '1,5 m hoch · 0,6 m breit · 4 m weg',
    height: 1.5,
    width: 0.6,
    distance: 4,
  },
  hill: {
    label: 'Hügel / Berg',
    hint: 'nur der Winkel zählt',
    height: 12,
    width: 40,
    distance: 50,
    direct: true,
  },
  other: {
    label: 'Sonstiges',
    hint: 'frei einstellbar',
    height: 6,
    width: 5,
    distance: 12,
  },
}
const KINDS = Object.entries(KIND_PRESETS).map(([kind, preset]) => ({ kind, ...preset }))
const KIND_ARTICLES = {
  tree: 'der Baum',
  forest: 'der Wald',
  house: 'das Nachbarhaus',
  chimney: 'der Schornstein',
  hill: 'der Hügel',
  other: 'das Hindernis',
}

const STEPS = [
  { n: 1, short: 'Schatten', label: 'Was wirft Schatten?' },
  { n: 2, short: 'Standort', label: 'Wo steht es?' },
  { n: 3, short: 'Höhe', label: 'Wie hoch ragt es auf?' },
  { n: 4, short: 'Vorschau', label: 'Was bedeutet das?' },
]

function fmt(value, digits = 1) {
  return Number(value).toLocaleString('de-DE', { maximumFractionDigits: digits })
}

function fmtDegrees(value, digits = 1) {
  return `${Number(value).toLocaleString('de-DE', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })}°`
}

// ---------------------------------------------------------------------------
// Startwerte: vorhandene Hilfswerte aus dem Cache oder aus az/height ableiten.
// Der Cache zählt nur, wenn er zu den aktuellen az/height-Werten passt. So
// bleibt nach „Abbrechen“ nichts Stale zurück.
// ---------------------------------------------------------------------------
const startAzFrom = Number(props.obstacle.az_from) || 0
const startAzTo = Number(props.obstacle.az_to) || 0
const startHeight = clampNumber(props.obstacle.height, 0, 90)
const cachedRaw = helperCache.get(props.obstacle)
const cached = cachedRaw
  && Math.abs(Number(cachedRaw.az_from) - startAzFrom) < 0.11
  && Math.abs(Number(cachedRaw.az_to) - startAzTo) < 0.11
  && Math.abs(Number(cachedRaw.height) - startHeight) < 0.11
  ? cachedRaw
  : null
const startDistance = cached?.distance ?? 20
const startModuleHeight = Math.max(
  0.2,
  Number(cached?.moduleHeight ?? props.defaultModuleHeight ?? 4) || 4,
)
const startWidth = Math.max(
  0.2,
  Number(cached?.width ?? widthFromSector(startAzFrom, startAzTo, startDistance)) || 0.2,
)
const startObjectHeight = Math.max(
  0,
  Number(cached?.objectHeight ?? obstacleHeightFromAngle(
    startHeight,
    startModuleHeight,
    startDistance,
  )) || 0,
)
const startKind = cached?.kind ?? (props.fresh ? 'tree' : 'other')

const step = ref(Math.min(4, Math.max(1, Math.round(Number(props.initialStep) || 1))))
const kind = ref(startKind)
const centerAz = ref(centerAzimuth(startAzFrom, startAzTo))
const distanceM = ref(roundTo(clampNumber(startDistance, 1, 100), 1))
const widthM = ref(roundTo(clampNumber(startWidth, 0.2, 120), 2))
const moduleHeightM = ref(roundTo(clampNumber(startModuleHeight, 0, 30), 1))
const objectHeightM = ref(roundTo(clampNumber(startObjectHeight, 0, 80), 1))
const directAngle = ref(roundTo(clampNumber(cached?.directAngle ?? startHeight, 0, 90), 1))
const angleDirect = ref(Boolean(cached?.angleDirect ?? false))
const houseRotation = ref(wrapAzimuth(props.mppt?.azimuth ?? 180))
const showRings = ref(true)

function applyKindPreset(kindKey) {
  const preset = KIND_PRESETS[kindKey]
  if (!preset) return
  kind.value = kindKey
  distanceM.value = roundTo(clampNumber(preset.distance, 1, 100), 1)
  widthM.value = roundTo(clampNumber(preset.width, 0.2, 120), 2)
  if (preset.direct) {
    angleDirect.value = true
    directAngle.value = roundTo(clampNumber(preset.height, 0, 90), 1)
    objectHeightM.value = roundTo(
      clampNumber(obstacleHeightFromAngle(preset.height, moduleHeightM.value, distanceM.value), 0, 80),
      1,
    )
  } else {
    angleDirect.value = false
    objectHeightM.value = roundTo(clampNumber(preset.height, 0, 80), 1)
    directAngle.value = roundTo(
      elevationAngle(preset.height, moduleHeightM.value, distanceM.value),
      1,
    )
  }
}

function selectKind(kindKey) {
  applyKindPreset(kindKey)
}

// ---------------------------------------------------------------------------
// Eingaben (Regler + Zahlen) immer sauber begrenzen.
// ---------------------------------------------------------------------------
const distanceInput = computed({
  get: () => distanceM.value,
  set: (value) => { distanceM.value = roundTo(clampNumber(value, 1, 100), 1) },
})
const widthInput = computed({
  get: () => widthM.value,
  set: (value) => { widthM.value = roundTo(clampNumber(value, 0.2, 120), 2) },
})
const moduleHeightInput = computed({
  get: () => moduleHeightM.value,
  set: (value) => { moduleHeightM.value = roundTo(clampNumber(value, 0, 30), 1) },
})
const objectHeightInput = computed({
  get: () => objectHeightM.value,
  set: (value) => { objectHeightM.value = roundTo(clampNumber(value, 0, 80), 1) },
})
const directAngleInput = computed({
  get: () => directAngle.value,
  set: (value) => { directAngle.value = roundTo(clampNumber(value, 0, 90), 1) },
})
const houseRotationInput = computed({
  get: () => houseRotation.value,
  set: (value) => { houseRotation.value = roundTo(wrapAzimuth(value), 1) },
})

const wedge = computed(() => wedgeFromPosition(centerAz.value, distanceM.value, widthM.value))
const effectiveHeight = computed(() => {
  if (angleDirect.value) return roundTo(clampNumber(directAngle.value, 0, 90), 1)
  return roundTo(elevationAngle(objectHeightM.value, moduleHeightM.value, distanceM.value), 1)
})
const contextLine = computed(() => (
  props.mppt
    ? `für ${props.mppt.name}, Ausrichtung ${fmt(props.mppt.azimuth, 1)}°/${fmt(props.mppt.tilt, 1)}°`
    : 'für deine ganze Anlage (global)'
))

// ---------------------------------------------------------------------------
// Live-Synchronisation mit den drei Zahlenfeldern im Dialog.
// ---------------------------------------------------------------------------
const lastWritten = {
  az_from: Number(props.obstacle.az_from),
  az_to: Number(props.obstacle.az_to),
  height: Number(props.obstacle.height),
}

function sameNumber(a, b) {
  return Math.abs(Number(a) - Number(b)) < 0.051
}

function writeObstacle() {
  const next = {
    az_from: roundTo(wedge.value.az_from, 1),
    az_to: roundTo(wedge.value.az_to, 1),
    height: effectiveHeight.value,
  }
  lastWritten.az_from = next.az_from
  lastWritten.az_to = next.az_to
  lastWritten.height = next.height
  if (!sameNumber(props.obstacle.az_from, next.az_from)) props.obstacle.az_from = next.az_from
  if (!sameNumber(props.obstacle.az_to, next.az_to)) props.obstacle.az_to = next.az_to
  if (!sameNumber(props.obstacle.height, next.height)) props.obstacle.height = next.height
  helperCache.set(props.obstacle, {
    kind: kind.value,
    distance: distanceM.value,
    width: widthM.value,
    objectHeight: objectHeightM.value,
    moduleHeight: moduleHeightM.value,
    angleDirect: angleDirect.value,
    directAngle: directAngle.value,
    az_from: next.az_from,
    az_to: next.az_to,
    height: next.height,
  })
}

function ingestObstacle() {
  const azFrom = Number(props.obstacle.az_from)
  const azTo = Number(props.obstacle.az_to)
  const height = clampNumber(props.obstacle.height, 0, 90)
  if (!Number.isFinite(azFrom) || !Number.isFinite(azTo)) return
  const span = sectorSpan(azFrom, azTo)
  if (span > 0) {
    centerAz.value = centerAzimuth(azFrom, azTo)
    widthM.value = roundTo(
      clampNumber(widthFromSector(azFrom, azTo, distanceM.value), 0.2, 120),
      2,
    )
  } else {
    centerAz.value = wrapAzimuth(azFrom)
    widthM.value = 0.2
  }
  directAngle.value = roundTo(height, 1)
  objectHeightM.value = roundTo(
    clampNumber(obstacleHeightFromAngle(height, moduleHeightM.value, distanceM.value), 0, 80),
    1,
  )
  lastWritten.az_from = roundTo(azFrom, 1)
  lastWritten.az_to = roundTo(azTo, 1)
  lastWritten.height = roundTo(height, 1)
  helperCache.set(props.obstacle, {
    kind: kind.value,
    distance: distanceM.value,
    width: widthM.value,
    objectHeight: objectHeightM.value,
    moduleHeight: moduleHeightM.value,
    angleDirect: angleDirect.value,
    directAngle: directAngle.value,
    az_from: lastWritten.az_from,
    az_to: lastWritten.az_to,
    height: lastWritten.height,
  })
}

if (props.fresh && !cached) {
  applyKindPreset('tree')
  writeObstacle()
}

watch(
  [centerAz, distanceM, widthM, objectHeightM, moduleHeightM, directAngle, angleDirect],
  () => writeObstacle(),
)

watch(
  () => [Number(props.obstacle.az_from), Number(props.obstacle.az_to), Number(props.obstacle.height)],
  (values) => {
    if (
      sameNumber(values[0], lastWritten.az_from)
      && sameNumber(values[1], lastWritten.az_to)
      && sameNumber(values[2], lastWritten.height)
    ) return
    ingestObstacle()
  },
)

watch(
  [directAngle, moduleHeightM, distanceM, angleDirect],
  () => {
    if (!angleDirect.value) return
    objectHeightM.value = roundTo(
      clampNumber(obstacleHeightFromAngle(directAngle.value, moduleHeightM.value, distanceM.value), 0, 80),
      1,
    )
  },
)

function toggleAngleDirect() {
  if (!angleDirect.value) {
    directAngle.value = effectiveHeight.value
  } else {
    objectHeightM.value = roundTo(
      clampNumber(obstacleHeightFromAngle(directAngle.value, moduleHeightM.value, distanceM.value), 0, 80),
      1,
    )
  }
  angleDirect.value = !angleDirect.value
}

function setModulePreset(value) {
  moduleHeightM.value = roundTo(clampNumber(value, 0, 30), 1)
}

// ---------------------------------------------------------------------------
// Draufsicht
// ---------------------------------------------------------------------------
const MAP_SIZE = 320
const MAP_CENTER = 160
const MAP_RADIUS = 150
const mapSvg = ref(null)
const mapDrag = ref('')
const mapPointer = ref(null)

const mapRange = computed(() => Math.max(50, distanceM.value * 1.15))
const pxPerMeter = computed(() => MAP_RADIUS / mapRange.value)

const obstaclePoint = computed(() => {
  const radius = distanceM.value * pxPerMeter.value
  const az = (centerAz.value * Math.PI) / 180
  return {
    x: MAP_CENTER + Math.sin(az) * radius,
    y: MAP_CENTER - Math.cos(az) * radius,
  }
})

const wedgePath = computed(() => (
  sectorPath(MAP_CENTER, MAP_CENTER, MAP_RADIUS, wedge.value.az_from, wedge.value.az_to)
))

const ringRadii = computed(() => [10, 25, 50]
  .filter((meters) => meters <= mapRange.value + 0.001)
  .map((meters) => ({ meters, radius: meters * pxPerMeter.value })))

const wedgeLabel = computed(() => {
  // Outside the house and beyond the obstacle symbol, inside the wedge.
  const radius = clampNumber(distanceM.value * pxPerMeter.value + 62, 100, 138)
  const az = (centerAz.value * Math.PI) / 180
  return {
    x: clampNumber(MAP_CENTER + Math.sin(az) * radius, 62, 258),
    y: clampNumber(MAP_CENTER - Math.cos(az) * radius, 28, 292),
    text: `von ${Math.round(wedge.value.az_from)}° bis ${Math.round(wedge.value.az_to)}°`,
  }
})

const rotateHandle = computed(() => {
  const az = (houseRotation.value * Math.PI) / 180
  return {
    x: MAP_CENTER + Math.sin(az) * 88,
    y: MAP_CENTER - Math.cos(az) * 88,
  }
})

const rotateLineStart = computed(() => {
  const az = (houseRotation.value * Math.PI) / 180
  return {
    x: MAP_CENTER + Math.sin(az) * 28,
    y: MAP_CENTER - Math.cos(az) * 28,
  }
})

function mapPoint(event) {
  const element = mapSvg.value
  if (!element) return { x: MAP_CENTER, y: MAP_CENTER }
  const rect = element.getBoundingClientRect()
  const width = rect.width || 1
  const height = rect.height || 1
  return {
    x: ((event.clientX - rect.left) / width) * MAP_SIZE,
    y: ((event.clientY - rect.top) / height) * MAP_SIZE,
  }
}

function dragMap(event) {
  const point = mapPoint(event)
  const dx = point.x - MAP_CENTER
  const dy = point.y - MAP_CENTER
  if (mapDrag.value === 'rotate') {
    houseRotation.value = roundTo(wrapAzimuth((Math.atan2(dx, -dy) * 180) / Math.PI), 1)
    return
  }
  const radius = Math.hypot(dx, dy)
  if (radius > 4) {
    centerAz.value = roundTo(wrapAzimuth((Math.atan2(dx, -dy) * 180) / Math.PI), 1)
  }
  distanceM.value = roundTo(clampNumber(radius / pxPerMeter.value, 1, 100), 1)
}

function startMapDrag(event) {
  if (event.pointerType === 'mouse' && event.button !== 0) return
  const rotate = event.target?.closest?.('[data-rotate-handle]')
  mapDrag.value = rotate ? 'rotate' : 'obstacle'
  mapPointer.value = event.pointerId
  try {
    mapSvg.value?.setPointerCapture(event.pointerId)
  } catch {
    // Pointer-Capture ist nur eine Komfortfunktion.
  }
  dragMap(event)
  event.preventDefault()
}

function moveMapDrag(event) {
  if (!mapDrag.value || event.pointerId !== mapPointer.value) return
  dragMap(event)
  event.preventDefault()
}

function endMapDrag(event) {
  if (mapPointer.value !== null && event.pointerId !== mapPointer.value) return
  mapDrag.value = ''
  mapPointer.value = null
}

// ---------------------------------------------------------------------------
// Seitenansicht
// ---------------------------------------------------------------------------
const SIDE_WIDTH = 640
const SIDE_HEIGHT = 320
const sideSvg = ref(null)
const sideDragging = ref(false)
const sidePointer = ref(null)

// Everything is drawn to ONE scale (metres -> px), both houses stand on the
// same ground line, the module sits on the own roof (or on the wall for a
// facade) in its real tilt, and the sight line ends exactly at the top
// (ridge / tree top) of the obstacle.
const moduleTilt = computed(() => clampNumber(Number(props.mppt?.tilt ?? 35), 0, 90))
const isFacade = computed(() => moduleTilt.value >= 75)
const OWN_HOUSE_W = 9 // m

const ownHouse = computed(() => {
  const mh = moduleHeightM.value
  if (isFacade.value) {
    const wall = Math.max(mh + 1.2, 3)
    return { eave: wall, ridge: wall + (OWN_HOUSE_W / 2) * Math.tan((30 * Math.PI) / 180), pitch: 30 }
  }
  // Roof pitch = module tilt (at least 15 deg so the roof is visible).
  const pitch = Math.max(moduleTilt.value, 15)
  const t = Math.tan((pitch * Math.PI) / 180)
  // Module in the middle of the right roof slope at height mh.
  const eave = Math.max(1.8, mh - (OWN_HOUSE_W / 4) * t)
  return { eave, ridge: eave + (OWN_HOUSE_W / 2) * t, pitch }
})

// Depth along the line of sight. This is a different dimension than the
// sideways width from step 2 (that one only sets the wedge), so it stays
// fixed: a taller house just gets more storeys, the footprint and the roof
// stay the same.
const SIDE_DEPTH = { house: 10, tree: 5, forest: 12, chimney: 0.8, hill: 30, other: 4 }
const HOUSE_ROOF_PITCH = 35 // deg, neighbour house in the side view

const obstacleShape = computed(() => {
  const h = Math.max(objectHeightM.value, 0.5)
  const w = SIDE_DEPTH[kind.value] ?? 4
  // roof height of a neighbour house: fixed pitch, at most half the height
  const roof = Math.min((w / 2) * Math.tan((HOUSE_ROOF_PITCH * Math.PI) / 180), h * 0.5)
  return { w, h, roof }
})

const sideLayout = computed(() => {
  const padding = { left: 28, right: 28, top: 30, bottom: 40 }
  const groundY = SIDE_HEIGHT - padding.bottom
  const house = ownHouse.value
  const mh = moduleHeightM.value
  const t = Math.tan((house.pitch * Math.PI) / 180)
  // module position relative to own house centre (metres)
  const moduleDx = isFacade.value
    ? OWN_HOUSE_W / 2
    : clampNumber((house.ridge - mh) / t, 0, OWN_HOUSE_W / 2)
  const dist = Math.max(distanceM.value, 1)
  const obst = obstacleShape.value
  const spanM = OWN_HOUSE_W / 2 + moduleDx + Math.max(dist, 30) + obst.w / 2 + 2
  const tallM = Math.max(obst.h, house.ridge, mh, 14) * 1.18
  const scale = Math.max(
    1.5,
    Math.min((SIDE_WIDTH - padding.left - padding.right) / spanM, (groundY - padding.top) / tallM),
  )
  const houseX = padding.left + (OWN_HOUSE_W / 2 + 1) * scale
  const originX = houseX + moduleDx * scale
  const obstacleX = originX + dist * scale
  return {
    groundY,
    scale,
    houseX,
    houseHalfW: (OWN_HOUSE_W / 2) * scale,
    eaveY: groundY - house.eave * scale,
    ridgeY: groundY - house.ridge * scale,
    originX,
    moduleY: groundY - mh * scale,
    obstacleX,
    obstHalfW: (obst.w / 2) * scale,
    tipY: groundY - objectHeightM.value * scale,
    obstH: obst.h * scale,
    obstRoof: obst.roof * scale,
  }
})

// Module drawn as a small panel in its real tilt (tilt 90 = vertical on the wall).
const modulePanel = computed(() => {
  const L = Math.max(1.8 * sideLayout.value.scale, 14)
  const tiltRad = (moduleTilt.value * Math.PI) / 180
  const dx = (Math.cos(tiltRad) * L) / 2
  const dy = (Math.sin(tiltRad) * L) / 2
  const x = sideLayout.value.originX
  const y = sideLayout.value.moduleY
  return { x1: x - dx, y1: y - dy, x2: x + dx, y2: y + dy }
})

const sideArc = computed(() => {
  const angle = (effectiveHeight.value * Math.PI) / 180
  const radius = 58
  const startX = sideLayout.value.originX + radius
  const startY = sideLayout.value.moduleY
  const endX = sideLayout.value.originX + Math.cos(angle) * radius
  const endY = sideLayout.value.moduleY - Math.sin(angle) * radius
  return {
    path: effectiveHeight.value < 0.4
      ? ''
      : `M ${startX} ${startY} A ${radius} ${radius} 0 0 0 ${endX} ${endY}`,
    labelX: sideLayout.value.originX + Math.cos(angle / 2) * (radius + 36),
    labelY: sideLayout.value.moduleY - Math.sin(angle / 2) * (radius + 36),
  }
})

const obstaclePixelHeight = computed(() => Math.max(
  8,
  Math.min(objectHeightM.value * sideLayout.value.scale, SIDE_HEIGHT - 20),
))

function sidePoint(event) {
  const element = sideSvg.value
  if (!element) return { x: 0, y: 0 }
  const rect = element.getBoundingClientRect()
  return {
    x: ((event.clientX - rect.left) / (rect.width || 1)) * SIDE_WIDTH,
    y: ((event.clientY - rect.top) / (rect.height || 1)) * SIDE_HEIGHT,
  }
}

function dragSide(event) {
  const point = sidePoint(event)
  const layout = sideLayout.value
  const nextDistance = roundTo(
    clampNumber((point.x - layout.originX) / layout.scale, 1, 100),
    1,
  )
  const nextObjectHeight = roundTo(
    clampNumber((layout.groundY - point.y) / layout.scale, 0, 80),
    1,
  )
  if (angleDirect.value) {
    directAngle.value = roundTo(
      elevationAngle(nextObjectHeight, moduleHeightM.value, nextDistance),
      1,
    )
    objectHeightM.value = roundTo(
      clampNumber(obstacleHeightFromAngle(directAngle.value, moduleHeightM.value, nextDistance), 0, 80),
      1,
    )
  } else {
    objectHeightM.value = nextObjectHeight
  }
  distanceM.value = nextDistance
}

function startSideDrag(event) {
  if (event.pointerType === 'mouse' && event.button !== 0) return
  sideDragging.value = true
  sidePointer.value = event.pointerId
  try {
    sideSvg.value?.setPointerCapture(event.pointerId)
  } catch {
    // Pointer-Capture ist nur eine Komfortfunktion.
  }
  dragSide(event)
  event.preventDefault()
}

function moveSideDrag(event) {
  if (!sideDragging.value || event.pointerId !== sidePointer.value) return
  dragSide(event)
  event.preventDefault()
}

function endSideDrag(event) {
  if (sidePointer.value !== null && event.pointerId !== sidePointer.value) return
  sideDragging.value = false
  sidePointer.value = null
}

// ---------------------------------------------------------------------------
// Sonnenbahn & Vorschau
// ---------------------------------------------------------------------------
function buildSunPath(month, day) {
  const latitude = Number(props.site?.latitude ?? 48.31)
  const longitude = Number(props.site?.longitude ?? 14.29)
  const timezone = props.site?.timezone || 'Europe/Vienna'
  const year = new Date().getFullYear()
  const points = []
  for (let minutes = 0; minutes <= 1440; minutes += 5) {
    const date = new Date(year, month - 1, day, Math.floor(minutes / 60), minutes % 60, 0, 0)
    const position = sunPosition(date, latitude, longitude, timezone)
    if (position.elevation > 0) {
      points.push({
        minutes,
        azimuth: position.azimuth,
        elevation: position.elevation,
      })
    }
  }
  return points
}

const sunPaths = computed(() => ({
  summer: buildSunPath(6, 21),
  winter: buildSunPath(12, 21),
}))

const winterShade = computed(() => shadeTimes(sunPaths.value.winter, {
  az_from: wedge.value.az_from,
  az_to: wedge.value.az_to,
  height: effectiveHeight.value,
}))
const summerShade = computed(() => shadeTimes(sunPaths.value.summer, {
  az_from: wedge.value.az_from,
  az_to: wedge.value.az_to,
  height: effectiveHeight.value,
}))

function intervalsText(intervals) {
  return intervals
    .map((interval) => `von ${formatClock(interval.start)} bis ${formatClock(interval.end)} Uhr`)
    .join(' und ')
}

const summary = computed(() => {
  const winter = intervalsText(winterShade.value)
  const summer = intervalsText(summerShade.value)
  const article = KIND_ARTICLES[kind.value] || KIND_ARTICLES.other
  if (winter && summer) {
    return `Im Winter verdeckt ${article} die Sonne ungefähr ${winter}. Im Sommer ungefähr ${summer}.`
  }
  if (winter) {
    return `Im Winter verdeckt ${article} die Sonne ungefähr ${winter}. Im Sommer gar nicht.`
  }
  if (summer) {
    return `Im Winter gar nicht. Im Sommer verdeckt ${article} die Sonne ungefähr ${summer}.`
  }
  const start = article.charAt(0).toUpperCase() + article.slice(1)
  return `${start} verdeckt die Sonne nach dieser Berechnung gar nicht.`
})

const CHART = {
  width: 560,
  height: 270,
  left: 42,
  right: 16,
  top: 26,
  bottom: 38,
}
const CHART_PLOT = {
  width: CHART.width - CHART.left - CHART.right,
  height: CHART.height - CHART.top - CHART.bottom,
}
const AZ_TICKS = [0, 90, 180, 270, 360]
const ELEVATION_TICKS = [0, 30, 60, 90]

function chartX(azimuth) {
  return CHART.left + (clampNumber(azimuth, 0, 360) / 360) * CHART_PLOT.width
}

function chartY(elevation) {
  return CHART.top + (1 - clampNumber(elevation, 0, 90) / 90) * CHART_PLOT.height
}

function polyline(path) {
  return path.map((point) => `${chartX(point.azimuth)},${chartY(point.elevation)}`).join(' ')
}

const summerPolyline = computed(() => polyline(sunPaths.value.summer))
const winterPolyline = computed(() => polyline(sunPaths.value.winter))

const previewRects = computed(() => sectorSegments(wedge.value.az_from, wedge.value.az_to)
  .map(([from, to]) => {
    const x = chartX(from)
    const x2 = chartX(to)
    return {
      x,
      y: chartY(effectiveHeight.value),
      width: Math.max(0, x2 - x),
      height: chartY(0) - chartY(effectiveHeight.value),
    }
  })
  .filter((rect) => rect.width > 0.2))
</script>

<template>
  <Teleport to="body">
  <div
    class="fixed inset-0 z-[110] flex items-start justify-center overflow-y-auto bg-[#07120b]/55 p-2 backdrop-blur-[2px] sm:items-center sm:p-6"
    role="dialog"
    aria-modal="true"
    aria-label="Hindernis-Assistent"
    @mousedown.self="emit('close')"
  >
  <section class="w-full max-w-5xl overflow-hidden rounded-2xl border border-accent-300 bg-card shadow-soft dark:border-accent-800/60">
    <header class="flex items-start justify-between gap-3 border-b border-line bg-accent-50/70 px-3.5 py-3 dark:bg-accent-900/20 sm:px-4">
      <div class="min-w-0">
        <div class="flex flex-wrap items-center gap-2">
          <span class="badge-green">Assistent</span>
          <h4 class="text-sm font-semibold text-ink">Hindernis in 4 Schritten</h4>
        </div>
        <p class="mt-1 text-[11.5px] leading-relaxed text-muted">
          {{ contextLine }}. Du kannst nichts kaputt machen – „Abbrechen“ stellt alles wieder her.
        </p>
      </div>
      <button type="button" class="icon-btn h-8 w-8" aria-label="Assistent schließen" @click="emit('close')">
        <AppIcon name="x" :size="16" />
      </button>
    </header>

    <div class="p-3.5 sm:p-4">
      <ol class="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
        <li v-for="item in STEPS" :key="item.n">
          <button
            type="button"
            class="flex w-full items-center gap-2 rounded-xl border px-2 py-1.5 text-left transition"
            :class="step === item.n
              ? 'border-accent-500 bg-accent-50 text-accent-800 dark:bg-accent-900/25 dark:text-accent-200'
              : step > item.n
                ? 'border-accent-200 bg-card text-muted dark:border-accent-800/60'
                : 'border-line bg-raised/40 text-faint'"
            :aria-current="step === item.n ? 'step' : undefined"
            @click="step = item.n"
          >
            <span
              class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-bold"
              :class="step > item.n
                ? 'bg-accent-600 text-white'
                : step === item.n
                  ? 'bg-accent-600 text-white'
                  : 'bg-raised text-faint'"
            >
              <AppIcon v-if="step > item.n" name="check" :size="12" />
              <template v-else>{{ item.n }}</template>
            </span>
            <span class="text-[11px] font-semibold leading-tight">{{ item.short }}</span>
          </button>
        </li>
      </ol>

      <!-- Schritt 1 -->
      <div v-if="step === 1" class="mt-4">
        <h5 class="text-sm font-semibold text-ink">Was wirft Schatten?</h5>
        <p class="help">
          Wähle das, was am besten passt. Wir starten mit typischen Werten – du kannst alles noch ändern.
        </p>
        <div class="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
          <button
            v-for="item in KINDS"
            :key="item.kind"
            type="button"
            class="flex flex-col items-center gap-1.5 rounded-xl border p-3 text-center transition"
            :class="kind === item.kind
              ? 'border-accent-500 bg-accent-50 ring-2 ring-accent-500/20 dark:bg-accent-900/20'
              : 'border-line bg-raised/30 hover:border-faint/60 hover:bg-raised/60'"
            :aria-pressed="kind === item.kind"
            @click="selectKind(item.kind)"
          >
            <ObstacleGlyph :kind="item.kind" :size="58" />
            <span class="text-xs font-semibold text-ink">{{ item.label }}</span>
            <span class="text-[10px] leading-tight text-faint">{{ item.hint }}</span>
          </button>
        </div>
        <p v-if="kind === 'hill'" class="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
          Bei einem Hügel zählt vor allem der Winkel. Ferne Berge trägst du besser als
          „Geländehorizont“ ein – der kommt automatisch von PVGIS.
        </p>
      </div>

      <!-- Schritt 2 -->
      <div v-else-if="step === 2" class="mt-4">
        <h5 class="text-sm font-semibold text-ink">Wo steht es?</h5>
        <div class="mt-3 grid gap-4 lg:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
          <div class="mx-auto w-full max-w-[360px]">
            <svg
              ref="mapSvg"
              viewBox="0 0 320 320"
              class="aspect-square w-full touch-none select-none rounded-xl border border-line bg-raised/40"
              style="touch-action: none"
              role="img"
              aria-label="Draufsicht: Ziehe das Hindernis an seine Position rund um das Haus."
              @pointerdown="startMapDrag"
              @pointermove="moveMapDrag"
              @pointerup="endMapDrag"
              @pointercancel="endMapDrag"
            >
              <circle :cx="MAP_CENTER" :cy="MAP_CENTER" :r="MAP_RADIUS" class="fill-card/50 stroke-line" />
              <circle :cx="MAP_CENTER" :cy="MAP_CENTER" :r="MAP_RADIUS - 8" class="fill-none stroke-line/70" stroke-dasharray="2 6" />
              <circle :cx="MAP_CENTER" :cy="MAP_CENTER" r="112" class="fill-none stroke-line/60" />

              <g v-if="showRings">
                <circle
                  v-for="ring in ringRadii"
                  :key="`ring-${ring.meters}`"
                  :cx="MAP_CENTER"
                  :cy="MAP_CENTER"
                  :r="ring.radius"
                  class="fill-none stroke-line"
                  stroke-dasharray="3 6"
                />
                <text
                  v-for="ring in ringRadii"
                  :key="`ring-label-${ring.meters}`"
                  :x="MAP_CENTER - ring.radius * 0.707 + 3"
                  :y="MAP_CENTER + ring.radius * 0.707 + 7"
                  class="fill-faint text-[8px] font-medium"
                >{{ ring.meters }} m</text>
              </g>

              <g class="fill-muted text-[9.5px] font-semibold">
                <text :x="MAP_CENTER" y="18" text-anchor="middle">N</text>
                <text x="258" y="64" text-anchor="middle">NO</text>
                <text x="298" y="163" text-anchor="middle">O</text>
                <text x="258" y="262" text-anchor="middle">SO</text>
                <text :x="MAP_CENTER" y="308" text-anchor="middle">S</text>
                <text x="62" y="262" text-anchor="middle">SW</text>
                <text x="22" y="163" text-anchor="middle">W</text>
                <text x="62" y="64" text-anchor="middle">NW</text>
              </g>
              <g class="fill-faint text-[8.5px] font-medium">
                <text :x="MAP_CENTER" y="47" text-anchor="middle">0°</text>
                <text x="276" y="163" text-anchor="middle">90°</text>
                <text :x="MAP_CENTER" y="280" text-anchor="middle">180°</text>
                <text x="44" y="163" text-anchor="middle">270°</text>
              </g>

              <path
                :d="wedgePath"
                fill="#64748b"
                fill-opacity="0.18"
                stroke="#94a3b8"
                stroke-opacity="0.55"
                stroke-width="1"
              />

              <g :transform="`rotate(${houseRotation - 180} ${MAP_CENTER} ${MAP_CENTER}) translate(${MAP_CENTER} ${MAP_CENTER}) scale(0.62) translate(${-MAP_CENTER} ${-MAP_CENTER})`">
                <rect :x="MAP_CENTER - 29" :y="MAP_CENTER - 33" width="58" height="66" rx="5" class="fill-card stroke-ink/30" stroke-width="1.4" />
                <line :x1="MAP_CENTER - 29" :y1="MAP_CENTER - 10" :x2="MAP_CENTER + 29" :y2="MAP_CENTER - 10" class="stroke-ink/20" stroke-width="1.2" />
                <rect :x="MAP_CENTER - 23" :y="MAP_CENTER - 4" width="46" height="30" rx="2" class="fill-accent-500" opacity="0.9" />
                <path
                  :d="`M ${MAP_CENTER - 23} ${MAP_CENTER + 2} H ${MAP_CENTER + 23} M ${MAP_CENTER - 23} ${MAP_CENTER + 10} H ${MAP_CENTER + 23} M ${MAP_CENTER - 23} ${MAP_CENTER + 18} H ${MAP_CENTER + 23}`"
                  stroke="#ffffff"
                  stroke-opacity="0.45"
                  stroke-width="1"
                />
                <path
                  :d="`M ${MAP_CENTER - 15} ${MAP_CENTER - 4} V ${MAP_CENTER + 26} M ${MAP_CENTER - 5} ${MAP_CENTER - 4} V ${MAP_CENTER + 26} M ${MAP_CENTER + 5} ${MAP_CENTER - 4} V ${MAP_CENTER + 26} M ${MAP_CENTER + 15} ${MAP_CENTER - 4} V ${MAP_CENTER + 26}`"
                  stroke="#ffffff"
                  stroke-opacity="0.35"
                  stroke-width="0.8"
                />
                <text :x="MAP_CENTER" :y="MAP_CENTER + 15" text-anchor="middle" fill="#ffffff" font-size="9" font-weight="700">PV</text>
              </g>

              <line
                :x1="rotateLineStart.x"
                :y1="rotateLineStart.y"
                :x2="rotateHandle.x"
                :y2="rotateHandle.y"
                class="stroke-accent-500/70"
                stroke-width="1.2"
                stroke-dasharray="3 3"
              />
              <g data-rotate-handle class="cursor-grab">
                <title>Haus drehen</title>
                <circle :cx="rotateHandle.x" :cy="rotateHandle.y" r="18" fill="transparent" />
                <circle :cx="rotateHandle.x" :cy="rotateHandle.y" r="8" class="fill-accent-500 stroke-white" stroke-width="2" />
                <circle :cx="rotateHandle.x" :cy="rotateHandle.y" r="2.6" fill="#ffffff" />
              </g>

              <g :transform="`translate(${obstaclePoint.x} ${obstaclePoint.y})`">
                <circle r="21" fill="transparent" />
                <circle r="18" class="fill-card/95 stroke-line" stroke-width="1.2" />
                <ObstacleGlyph
                  :kind="kind"
                  :size="30"
                  :x="-15"
                  :y="-15"
                  class="pointer-events-none"
                />
              </g>
              <text
                :x="obstaclePoint.x"
                :y="obstaclePoint.y - 25"
                text-anchor="middle"
                class="fill-ink text-[9px] font-semibold"
                stroke="rgb(var(--c-card))"
                stroke-width="3"
                paint-order="stroke"
              >{{ KIND_PRESETS[kind].label }}</text>

              <g :transform="`translate(${wedgeLabel.x} ${wedgeLabel.y})`">
                <rect x="-53" y="-10" width="106" height="20" rx="6" class="fill-card/90 stroke-line" stroke-width="1" />
                <text y="4" text-anchor="middle" class="fill-ink text-[9.5px] font-semibold">{{ wedgeLabel.text }}</text>
              </g>

              <g v-if="showRings" :transform="`translate(22 ${MAP_SIZE - 18})`">
                <line x1="0" y1="0" :x2="10 * pxPerMeter" y2="0" class="stroke-faint" stroke-width="2" />
                <line x1="0" y1="-3" x2="0" y2="3" class="stroke-faint" stroke-width="1.4" />
                <line :x1="10 * pxPerMeter" y1="-3" :x2="10 * pxPerMeter" y2="3" class="stroke-faint" stroke-width="1.4" />
                <text x="0" y="-6" class="fill-faint text-[8px] font-semibold">10 m</text>
              </g>
            </svg>
          </div>

          <div class="space-y-3">
            <p class="rounded-lg border border-line bg-raised/50 px-3 py-2.5 text-[12px] leading-relaxed text-muted">
              Zieh das Symbol dorthin, wo das Hindernis von deiner PV-Anlage aus gesehen steht.
              Der graue Keil zeigt die Himmelsrichtungen, die es verdeckt.
            </p>
            <div class="grid grid-cols-3 gap-2 text-center">
              <div class="rounded-lg border border-line bg-raised/40 px-2 py-2">
                <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Richtung</p>
                <p class="mt-0.5 text-[12px] font-semibold tabular-nums text-ink">{{ Math.round(wedge.centerAzimuth) }}°</p>
              </div>
              <div class="rounded-lg border border-line bg-raised/40 px-2 py-2">
                <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Abstand</p>
                <p class="mt-0.5 text-[12px] font-semibold tabular-nums text-ink">{{ fmt(distanceM) }} m</p>
              </div>
              <div class="rounded-lg border border-line bg-raised/40 px-2 py-2">
                <p class="text-[9px] font-semibold uppercase tracking-wide text-faint">Breite</p>
                <p class="mt-0.5 text-[12px] font-semibold tabular-nums text-ink">{{ fmt(widthM) }} m</p>
              </div>
            </div>

            <label class="block rounded-lg border border-line bg-card p-2.5">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Breite des Hindernisses</span>
                <span class="tabular-nums text-ink">{{ fmt(widthM) }} m</span>
              </span>
              <input v-model.number="widthInput" type="range" min="0.2" max="120" step="0.2" class="range mt-2" aria-label="Breite des Hindernisses in Metern" />
            </label>

            <label class="block rounded-lg border border-line bg-card p-2.5">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Haus drehen</span>
                <span class="tabular-nums text-ink">{{ Math.round(houseRotation) }}°</span>
              </span>
              <input v-model.number="houseRotationInput" type="range" min="0" max="360" step="1" class="range mt-2" aria-label="Haus drehen" />
              <span class="help mt-1 block">Nur zur Orientierung: Die PV-Fläche zeigt in Modulrichtung.</span>
            </label>

            <label class="flex cursor-pointer items-center gap-2 rounded-lg border border-line bg-card px-2.5 py-2 text-[11.5px] text-muted">
              <input v-model="showRings" type="checkbox" class="h-4 w-4 accent-accent-600" />
              Maßstab einblenden (Ringe 10 / 25 / 50 m)
            </label>

            <p class="text-[11px] leading-relaxed text-faint">
              Der Keil rechnet mit <b class="text-muted">Mittel-Azimut ± halber Öffnungswinkel</b>.
              Über Norden (z. B. 350° bis 10°) funktioniert das automatisch.
            </p>
          </div>
        </div>
      </div>

      <!-- Schritt 3 -->
      <div v-else-if="step === 3" class="mt-4">
        <h5 class="text-sm font-semibold text-ink">Wie hoch ragt es auf?</h5>
        <div class="mt-3 grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
          <div>
            <svg
              ref="sideSvg"
              viewBox="0 0 640 320"
              class="w-full touch-none select-none rounded-xl border border-line bg-raised/40"
              style="touch-action: none"
              role="img"
              aria-label="Seitenansicht: Ziehe die Hindernisspitze nach oben oder unten."
              @pointerdown="startSideDrag"
              @pointermove="moveSideDrag"
              @pointerup="endSideDrag"
              @pointercancel="endSideDrag"
            >
              <line x1="24" :y1="sideLayout.groundY" x2="616" :y2="sideLayout.groundY" class="stroke-line" stroke-width="1.5" />

              <!-- Eigenes Haus mit PV-Fläche (maßstäblich) -->
              <g>
                <rect
                  :x="sideLayout.houseX - sideLayout.houseHalfW"
                  :y="sideLayout.eaveY"
                  :width="sideLayout.houseHalfW * 2"
                  :height="sideLayout.groundY - sideLayout.eaveY"
                  rx="2"
                  class="fill-card stroke-ink/25"
                  stroke-width="1.5"
                />
                <path
                  :d="`M ${sideLayout.houseX - sideLayout.houseHalfW - 4} ${sideLayout.eaveY} L ${sideLayout.houseX} ${sideLayout.ridgeY} L ${sideLayout.houseX + sideLayout.houseHalfW + 4} ${sideLayout.eaveY} Z`"
                  fill="#b45309"
                  stroke="#92400e"
                  stroke-width="1.2"
                />
                <rect
                  :x="sideLayout.houseX - sideLayout.houseHalfW * 0.14"
                  :y="sideLayout.groundY - Math.min(2.1 * sideLayout.scale, (sideLayout.groundY - sideLayout.eaveY) * 0.8)"
                  :width="sideLayout.houseHalfW * 0.28"
                  :height="Math.min(2.1 * sideLayout.scale, (sideLayout.groundY - sideLayout.eaveY) * 0.8)"
                  rx="1.5"
                  fill="#92400e"
                  opacity="0.75"
                />
                <line
                  :x1="modulePanel.x1"
                  :y1="modulePanel.y1"
                  :x2="modulePanel.x2"
                  :y2="modulePanel.y2"
                  class="stroke-accent-500"
                  stroke-width="7"
                  stroke-linecap="round"
                />
                <line
                  :x1="modulePanel.x1"
                  :y1="modulePanel.y1"
                  :x2="modulePanel.x2"
                  :y2="modulePanel.y2"
                  stroke="#ffffff"
                  stroke-opacity="0.5"
                  stroke-width="1"
                  stroke-dasharray="4 4"
                />
                <text
                  :x="sideLayout.originX"
                  :y="Math.min(sideLayout.moduleY, modulePanel.y1, modulePanel.y2) - 12"
                  text-anchor="middle"
                  class="fill-accent-700 text-[10px] font-bold dark:fill-accent-300"
                  stroke="rgb(var(--c-card))"
                  stroke-width="3"
                  paint-order="stroke"
                >{{ mppt ? mppt.name : 'PV' }} · {{ fmt(moduleHeightM) }} m · {{ Math.round(moduleTilt) }}°</text>
              </g>

              <!-- Hindernis (maßstäblich, steht auf demselben Boden) -->
              <line
                :x1="sideLayout.obstacleX"
                :y1="sideLayout.groundY"
                :x2="sideLayout.obstacleX"
                :y2="sideLayout.tipY"
                class="stroke-faint"
                stroke-width="1"
                stroke-dasharray="3 4"
              />
              <g v-if="kind === 'house'">
                <rect
                  :x="sideLayout.obstacleX - sideLayout.obstHalfW"
                  :y="sideLayout.tipY + sideLayout.obstRoof"
                  :width="sideLayout.obstHalfW * 2"
                  :height="Math.max(sideLayout.groundY - sideLayout.tipY - sideLayout.obstRoof, 1)"
                  rx="2"
                  fill="#fde68a"
                  stroke="#b45309"
                  stroke-width="1.2"
                />
                <path
                  :d="`M ${sideLayout.obstacleX - sideLayout.obstHalfW - 4} ${sideLayout.tipY + sideLayout.obstRoof} L ${sideLayout.obstacleX} ${sideLayout.tipY} L ${sideLayout.obstacleX + sideLayout.obstHalfW + 4} ${sideLayout.tipY + sideLayout.obstRoof} Z`"
                  fill="#d97706"
                  stroke="#b45309"
                  stroke-width="1.2"
                />
              </g>
              <g v-else-if="kind === 'tree' || kind === 'forest'">
                <rect
                  :x="sideLayout.obstacleX - Math.max(sideLayout.obstHalfW * 0.15, 2)"
                  :y="sideLayout.groundY - sideLayout.obstH * 0.25"
                  :width="Math.max(sideLayout.obstHalfW * 0.3, 4)"
                  :height="sideLayout.obstH * 0.25"
                  fill="#92400e"
                />
                <path
                  :d="`M ${sideLayout.obstacleX - sideLayout.obstHalfW} ${sideLayout.groundY - sideLayout.obstH * 0.2} L ${sideLayout.obstacleX} ${sideLayout.tipY} L ${sideLayout.obstacleX + sideLayout.obstHalfW} ${sideLayout.groundY - sideLayout.obstH * 0.2} Z`"
                  fill="#16a34a"
                  stroke="#15803d"
                  stroke-width="1.2"
                />
              </g>
              <g v-else-if="kind === 'hill'">
                <path
                  :d="`M ${sideLayout.obstacleX - sideLayout.obstHalfW * 1.6} ${sideLayout.groundY} Q ${sideLayout.obstacleX} ${sideLayout.tipY - (sideLayout.groundY - sideLayout.tipY) * 0.35} ${sideLayout.obstacleX + sideLayout.obstHalfW * 1.6} ${sideLayout.groundY} Z`"
                  fill="#a3a35a"
                  opacity="0.8"
                />
              </g>
              <rect
                v-else
                :x="sideLayout.obstacleX - Math.max(sideLayout.obstHalfW, 3)"
                :y="sideLayout.tipY"
                :width="Math.max(sideLayout.obstHalfW * 2, 6)"
                :height="sideLayout.groundY - sideLayout.tipY"
                rx="2"
                class="fill-faint/50 stroke-ink/30"
                stroke-width="1.2"
              />
              <text
                :x="sideLayout.obstacleX"
                :y="sideLayout.groundY + 20"
                text-anchor="middle"
                class="fill-muted text-[9px] font-semibold"
              >{{ fmt(distanceM) }} m bis zum höchsten Punkt</text>
              <text
                :x="sideLayout.obstacleX + 12"
                :y="Math.max(18, sideLayout.tipY - 10)"
                class="fill-ink text-[10px] font-semibold"
                stroke="rgb(var(--c-card))"
                stroke-width="3"
                paint-order="stroke"
              >{{ fmt(objectHeightM) }} m hoch</text>

              <!-- Sichtlinie und Winkel -->
              <line
                :x1="sideLayout.originX"
                :y1="sideLayout.moduleY"
                :x2="sideLayout.obstacleX"
                :y2="sideLayout.tipY"
                class="stroke-accent-600"
                stroke-width="2"
                stroke-dasharray="7 5"
              />
              <line
                :x1="sideLayout.originX"
                :y1="sideLayout.moduleY"
                :x2="sideLayout.obstacleX"
                :y2="sideLayout.moduleY"
                class="stroke-faint"
                stroke-width="1"
                stroke-dasharray="3 4"
              />
              <path v-if="sideArc.path" :d="sideArc.path" fill="none" class="stroke-accent-700 dark:stroke-accent-300" stroke-width="2" />
              <circle :cx="sideLayout.originX" :cy="sideLayout.moduleY" r="3.5" class="fill-accent-600" />
              <text
                :x="sideArc.labelX"
                :y="sideArc.labelY"
                text-anchor="middle"
                class="fill-accent-700 text-[20px] font-bold dark:fill-accent-300"
              >{{ fmtDegrees(effectiveHeight, 1) }}</text>
              <text
                :x="sideArc.labelX"
                :y="sideArc.labelY + 14"
                text-anchor="middle"
                class="fill-faint text-[8.5px] font-semibold uppercase tracking-wide"
              >Höhenwinkel</text>

              <!-- Ziehbarer Griff an der Spitze -->
              <g class="cursor-ns-resize">
                <circle :cx="sideLayout.obstacleX" :cy="sideLayout.tipY" r="19" fill="transparent" />
                <circle :cx="sideLayout.obstacleX" :cy="sideLayout.tipY" r="7" class="fill-accent-500 stroke-white" stroke-width="2" />
                <path
                  :d="`M ${sideLayout.obstacleX} ${sideLayout.tipY - 14} v -7 M ${sideLayout.obstacleX - 4} ${sideLayout.tipY - 18} l 4 -4 l 4 4`"
                  fill="none"
                  class="stroke-accent-600"
                  stroke-width="2"
                  stroke-linecap="round"
                  stroke-linejoin="round"
                />
              </g>
            </svg>
            <p class="mt-2 text-[12px] leading-relaxed text-muted">
              Das ist der Winkel, ab dem die Sonne über das Hindernis scheint. Steht die Sonne tiefer,
              liegt deine Fläche im Schatten.
            </p>
          </div>

          <div class="space-y-2.5">
            <div class="rounded-lg border border-line bg-card p-2.5">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Höhe deiner Module über dem Boden</span>
                <span class="tabular-nums text-ink">{{ fmt(moduleHeightM) }} m</span>
              </span>
              <input v-model.number="moduleHeightInput" type="range" min="0" max="30" step="0.1" class="range mt-2" aria-label="Höhe der Module über dem Boden" />
              <div class="mt-2 flex gap-1.5">
                <button type="button" class="btn-secondary btn-xs" @click="setModulePreset(4)">Dach · 4 m</button>
                <button type="button" class="btn-secondary btn-xs" @click="setModulePreset(1)">Zaun/Fassade · 1 m</button>
              </div>
            </div>

            <div class="rounded-lg border border-line bg-card p-2.5">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Abstand bis zum höchsten Punkt (First, Baumspitze)</span>
                <span class="tabular-nums text-ink">{{ fmt(distanceM) }} m</span>
              </span>
              <div class="mt-2 flex items-center gap-2">
                <input v-model.number="distanceInput" type="range" min="1" max="100" step="0.5" class="range flex-1" aria-label="Abstand zum Hindernis in Metern" />
                <input v-model.number="distanceInput" type="number" min="1" max="100" step="0.5" class="input input-sm w-[70px] text-right" aria-label="Abstand zum Hindernis als Zahl" />
              </div>
            </div>

            <div v-if="!angleDirect" class="rounded-lg border border-line bg-card p-2.5">
              <span class="flex items-center justify-between text-[11px] font-semibold text-muted">
                <span>Höhe des Hindernisses</span>
                <span class="tabular-nums text-ink">{{ fmt(objectHeightM) }} m</span>
              </span>
              <div class="mt-2 flex items-center gap-2">
                <input v-model.number="objectHeightInput" type="range" min="0" max="80" step="0.5" class="range flex-1" aria-label="Höhe des Hindernisses in Metern" />
                <input v-model.number="objectHeightInput" type="number" min="0" max="80" step="0.5" class="input input-sm w-[70px] text-right" aria-label="Höhe des Hindernisses als Zahl" />
              </div>
            </div>

            <div v-else class="rounded-lg border border-accent-200 bg-accent-50/60 p-2.5 dark:border-accent-800/60 dark:bg-accent-900/15">
              <span class="flex items-center justify-between text-[11px] font-semibold text-accent-800 dark:text-accent-200">
                <span>Winkel direkt eingeben</span>
                <span class="tabular-nums">{{ fmt(directAngle) }}°</span>
              </span>
              <div class="mt-2 flex items-center gap-2">
                <input v-model.number="directAngleInput" type="range" min="0" max="90" step="0.1" class="range flex-1" aria-label="Höhenwinkel direkt in Grad" />
                <input v-model.number="directAngleInput" type="number" min="0" max="90" step="0.1" class="input input-sm w-[70px] text-right" aria-label="Höhenwinkel als Zahl" />
              </div>
              <p class="help mt-1">Zum Beispiel mit einer Neigungsmesser-App gemessen.</p>
            </div>

            <button
              type="button"
              class="btn-secondary btn-sm w-full"
              :aria-pressed="angleDirect"
              @click="toggleAngleDirect"
            >
              <AppIcon :name="angleDirect ? 'reset' : 'settings'" :size="14" />
              {{ angleDirect ? 'Zurück zu Höhe & Abstand' : 'Winkel direkt eingeben' }}
            </button>

            <div class="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-[11px] leading-relaxed text-amber-900 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              <p class="font-semibold">So misst du's</p>
              <p class="mt-1">
                Stell dich zur PV-Fläche, öffne die Kompass-App am Handy und peile den linken und
                rechten Rand des Hindernisses an – das sind „von“ und „bis“. Den Winkel zur Spitze
                misst eine Neigungsmesser-App.
              </p>
            </div>
          </div>
        </div>
      </div>

      <!-- Schritt 4 -->
      <div v-else class="mt-4">
        <h5 class="text-sm font-semibold text-ink">Was bedeutet das?</h5>
        <p class="help">Sonnenbahn am 21. Juni und 21. Dezember – berechnet für deinen Standort im Browser.</p>
        <div class="mt-3 grid gap-4 lg:grid-cols-[minmax(0,1fr)_280px]">
          <svg viewBox="0 0 560 270" class="w-full rounded-xl border border-line bg-raised/40" role="img" aria-label="Sonnenbahn mit dem Hindernis als graues Rechteck">
            <g class="text-faint">
              <line
                v-for="tick in AZ_TICKS"
                :key="`az-${tick}`"
                :x1="chartX(tick)"
                :y1="CHART.top"
                :x2="chartX(tick)"
                :y2="CHART.top + CHART_PLOT.height"
                class="stroke-line"
                stroke-width="1"
              />
              <line
                v-for="tick in ELEVATION_TICKS"
                :key="`el-${tick}`"
                :x1="CHART.left"
                :y1="chartY(tick)"
                :x2="CHART.left + CHART_PLOT.width"
                :y2="chartY(tick)"
                class="stroke-line"
                stroke-width="1"
              />
            </g>
            <g class="fill-faint text-[8px]">
              <text
                v-for="tick in ELEVATION_TICKS"
                :key="`el-label-${tick}`"
                :x="CHART.left - 6"
                :y="chartY(tick) + 3"
                text-anchor="end"
              >{{ tick }}°</text>
              <text
                v-for="tick in AZ_TICKS"
                :key="`az-label-${tick}`"
                :x="chartX(tick)"
                :y="CHART.height - 18"
                text-anchor="middle"
              >{{ tick }}°</text>
            </g>
            <text :x="CHART.left - 30" :y="CHART.top - 10" class="fill-faint text-[8px] font-semibold">Höhe</text>
            <text :x="CHART.left + CHART_PLOT.width - 12" :y="CHART.height - 5" class="fill-faint text-[8px] font-semibold">Azimut</text>

            <rect
              v-for="(rect, index) in previewRects"
              :key="`obstacle-${index}`"
              :x="rect.x"
              :y="rect.y"
              :width="rect.width"
              :height="rect.height"
              fill="#64748b"
              fill-opacity="0.28"
              stroke="#64748b"
              stroke-opacity="0.55"
              stroke-width="1"
            />
            <text
              v-if="previewRects.length"
              :x="Math.min(CHART.left + CHART_PLOT.width - 54, previewRects[0].x + previewRects[0].width / 2)"
              :y="chartY(effectiveHeight) - 4"
              text-anchor="middle"
              class="fill-muted text-[8px] font-semibold"
            >Hindernis</text>

            <polyline :points="summerPolyline" fill="none" stroke="#f59e0b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />
            <polyline :points="winterPolyline" fill="none" stroke="#0ea5e9" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />

            <g class="text-[9px] font-semibold">
              <line :x1="CHART.left + 2" :y1="CHART.top + 2" :x2="CHART.left + 20" :y2="CHART.top + 2" stroke="#f59e0b" stroke-width="2.4" />
              <text :x="CHART.left + 25" :y="CHART.top + 5" class="fill-muted">21. Juni</text>
              <line :x1="CHART.left + 92" :y1="CHART.top + 2" :x2="CHART.left + 110" :y2="CHART.top + 2" stroke="#0ea5e9" stroke-width="2.4" />
              <text :x="CHART.left + 115" :y="CHART.top + 5" class="fill-muted">21. Dezember</text>
            </g>
          </svg>

          <div class="space-y-3">
            <div class="rounded-xl border border-accent-200 bg-accent-50/60 p-3 dark:border-accent-800/60 dark:bg-accent-900/15">
              <p class="text-[11px] font-semibold uppercase tracking-wide text-accent-700 dark:text-accent-300">In Klartext</p>
              <p class="mt-1.5 text-[13px] font-medium leading-relaxed text-ink">{{ summary }}</p>
            </div>
            <dl class="grid grid-cols-2 gap-2 text-center">
              <div class="rounded-lg border border-line bg-raised/40 p-2">
                <dt class="text-[9px] font-semibold uppercase tracking-wide text-faint">Höhenwinkel</dt>
                <dd class="mt-0.5 text-sm font-bold tabular-nums text-ink">{{ fmtDegrees(effectiveHeight, 1) }}</dd>
              </div>
              <div class="rounded-lg border border-line bg-raised/40 p-2">
                <dt class="text-[9px] font-semibold uppercase tracking-wide text-faint">Keil</dt>
                <dd class="mt-0.5 text-[11px] font-semibold tabular-nums text-ink">{{ Math.round(wedge.az_from) }}° – {{ Math.round(wedge.az_to) }}°</dd>
              </div>
            </dl>
            <div class="rounded-lg border border-line bg-card p-2.5 text-[11px] leading-relaxed text-muted">
              <p class="flex gap-2">
                <AppIcon name="info" :size="14" class="mt-0.5 shrink-0 text-accent-600" />
                <span>Gezeigt sind typische Tage. Deine echte Verschattung hängt zusätzlich vom Wetter und der diffusen Strahlung ab.</span>
              </p>
            </div>
          </div>
        </div>
      </div>

      <div class="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
        <button type="button" class="btn-ghost btn-sm" @click="emit('close')">Abbrechen</button>
        <div class="flex items-center gap-2">
          <button v-if="step > 1" type="button" class="btn-secondary btn-sm" @click="step -= 1">
            <AppIcon name="arrow-left" :size="14" />
            Zurück
          </button>
          <button v-if="step < 4" type="button" class="btn-primary btn-sm" @click="step += 1">
            Weiter
            <AppIcon name="arrow-right" :size="14" />
          </button>
          <button v-else type="button" class="btn-primary btn-sm" @click="emit('apply')">
            <AppIcon name="check" :size="14" />
            Übernehmen
          </button>
        </div>
      </div>
    </div>
  </section>
  </div>
  </Teleport>
</template>

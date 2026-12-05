<script setup>
import { computed } from 'vue'

const props = defineProps({
  name: { type: String, required: true },
  size: { type: [Number, String], default: 20 },
  strokeWidth: { type: [Number, String], default: 1.7 },
})

const icons = {
  menu: ['M3.75 6.75h16.5', 'M3.75 12h16.5', 'M3.75 17.25h16.5'],
  x: ['M6 18L18 6', 'M6 6l12 12'],
  'chevron-left': ['M15.75 19.5L8.25 12l7.5-7.5'],
  'chevron-right': ['M8.25 4.5l7.5 7.5-7.5 7.5'],
  'chevron-down': ['M19.5 8.25l-7.5 7.5-7.5-7.5'],
  'chevron-up': ['M4.5 15.75l7.5-7.5 7.5 7.5'],
  plus: ['M12 4.5v15', 'M4.5 12h15'],
  minus: ['M4.5 12h15'],
  trash: ['M4 7h16', 'M10 11v6', 'M14 11v6', 'M6 7l1 13h10l1-13', 'M9 7V4h6v3'],
  pencil: ['M4 20h4L19 9l-4-4L4 16v4z', 'M13.5 6.5l4 4'],
  check: ['M4.5 12.75l6 6 9-13.5'],
  refresh: [
    'M4 4v5h5',
    'M20 20v-5h-5',
    'M5.5 9a7.5 7.5 0 0112.5-2.8L20 8',
    'M18.5 15a7.5 7.5 0 01-12.5 2.8L4 16',
  ],
  download: ['M12 3v12', 'M12 15l-4.5-4.5', 'M12 15l4.5-4.5', 'M4 17v3h16v-3'],
  settings: [
    'M4 7h6',
    'M14 7h6',
    'M4 17h10',
    'M18 17h2',
    'M12.5 5a2 2 0 100 4 2 2 0 000-4z',
    'M15.5 15a2 2 0 100 4 2 2 0 000-4z',
  ],
  'map-pin': ['M12 21s-7-6.2-7-11a7 7 0 1114 0c0 4.8-7 11-7 11z', 'M12 12.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5z'],
  inverter: [
    'M5 5h14v14H5z',
    'M9.5 9.5h5v5h-5z',
    'M9 2v3',
    'M15 2v3',
    'M9 19v3',
    'M15 19v3',
    'M2 9h3',
    'M2 15h3',
    'M19 9h3',
    'M19 15h3',
  ],
  layers: [
    'M12 3l9 4.5-9 4.5-9-4.5L12 3z',
    'M3 12l9 4.5 9-4.5',
    'M3 16.5L12 21l9-4.5',
  ],
  shading: [
    'M12 9a3 3 0 100 6 3 3 0 000-6z',
    'M12 2.5v2',
    'M12 19.5v2',
    'M4.2 4.2l1.4 1.4',
    'M18.4 18.4l1.4 1.4',
    'M2.5 12h2',
    'M19.5 12h2',
    'M4.2 19.8l1.4-1.4',
    'M4 21L21 4',
  ],
  horizon: ['M3 18h18', 'M7 18a5 5 0 0110 0', 'M12 6v2', 'M6.5 8.5l1.4 1.4', 'M17.5 8.5l-1.4 1.4'],
  snow: [
    'M12 2.5v19',
    'M3.8 7.2l16.4 9.6',
    'M20.2 7.2L3.8 16.8',
    'M9.5 4.5L12 7l2.5-2.5',
    'M9.5 19.5L12 17l2.5 2.5',
    'M4.3 10.2l3.4.9.9-3.4',
    'M19.7 13.8l-3.4-.9-.9 3.4',
  ],
  modules: [
    'M4 4h6v6H4z',
    'M14 4h6v6h-6z',
    'M4 14h6v6H4z',
    'M14 14h6v6h-6z',
  ],
  activity: ['M3 12h4l2.5-6 5 12 2.5-6h4'],
  home: ['M2.5 12l9.5-9 9.5 9', 'M5 10v11h14V10', 'M9.5 21v-6h5v6'],
  history: ['M21 12a9 9 0 11-3.2-6.9', 'M21 3v6h-6', 'M12 7v5l3.5 2'],
  compare: ['M7.5 21L3 16.5m0 0L7.5 12M3 16.5h13.5m0-13.5L21 7.5m0 0L16.5 12M21 7.5H7.5'],
  integrations: ['M9 7V3', 'M15 7V3', 'M7 7h10v4a5 5 0 01-10 0V7z', 'M12 16v5'],
  copy: ['M8 8h11v12H8z', 'M5 16H3V4h11v2'],
  calendar: ['M4 6h16v15H4z', 'M4 10h16', 'M8 3v5', 'M16 3v5'],
  clock: ['M12 21a9 9 0 100-18 9 9 0 000 18z', 'M12 7v5l3.5 2'],
  alert: ['M12 3L2.5 20h19L12 3z', 'M12 9v5', 'M12 17.2v.1'],
  info: ['M12 21a9 9 0 100-18 9 9 0 000 18z', 'M12 11v5', 'M12 7.5v.1'],
  external: ['M14 4h6v6', 'M20 4l-9 9', 'M18 14v5H5V6h5'],
  'arrow-left': ['M10.5 19.5L3 12l7.5-7.5', 'M3 12h18'],
  'arrow-right': ['M13.5 4.5L21 12l-7.5 7.5', 'M21 12H3'],
  code: ['M8 6l-6 6 6 6', 'M16 6l6 6-6 6'],
  chart: ['M4 20V10', 'M10 20V4', 'M16 20v-7', 'M22 20H2'],
  sun: ['M12 16a4 4 0 100-8 4 4 0 000 8z', 'M12 2v2', 'M12 20v2', 'M2 12h2', 'M20 12h2', 'M4.9 4.9l1.4 1.4', 'M17.7 17.7l1.4 1.4', 'M4.9 19.1l1.4-1.4', 'M17.7 6.3l1.4-1.4'],
  moon: ['M20.5 14.5A8.5 8.5 0 019.5 3.5a8.5 8.5 0 1011 11z'],
  leaf: ['M20 4C10 4 4 9 4 16c0 2 .7 3.3 2 4 8 0 14-6 14-16z', 'M4 20c2-5 6-8 11-10'],
  bolt: ['M13 2L4 14h6l-1 8 9-12h-6l1-8z'],
  eye: ['M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z', 'M12 15a3 3 0 100-6 3 3 0 000 6z'],
  'eye-off': ['M3 3l18 18', 'M9.9 5.8A9.8 9.8 0 0112 5.5c6 0 9.5 6.5 9.5 6.5a17 17 0 01-2.4 3.4', 'M6.2 6.8A17 17 0 002.5 12S6 18.5 12 18.5c1.3 0 2.5-.3 3.6-.8'],
  thermometer: ['M14 14.8V5a2 2 0 10-4 0v9.8a4.5 4.5 0 104 0z'],
  drop: ['M12 3s6 6.4 6 11a6 6 0 11-12 0c0-4.6 6-11 6-11z'],
  wind: ['M3 8h11a3 3 0 100-6', 'M3 12h16a3 3 0 110 6', 'M3 16h7'],
  cloud: ['M7 18h10a4 4 0 000-8 6 6 0 00-11.5 2A3 3 0 007 18z'],
  grip: ['M9 5h.01', 'M15 5h.01', 'M9 12h.01', 'M15 12h.01', 'M9 19h.01', 'M15 19h.01'],
  power: ['M12 3v9', 'M6.3 6.3a8 8 0 1011.4 0'],
  lock: ['M6 10.5V7.5a6 6 0 0112 0v3', 'M4.5 10.5h15v10h-15z', 'M12 14.5v2.5'],
  logout: ['M15 4h4.5v16H15', 'M10.5 16.5L15 12l-4.5-4.5', 'M15 12H3'],
  filter: ['M3 5h18l-7 8v6l-4 2v-8L3 5z'],
  save: ['M5 3h12l3 3v15H4V3h1z', 'M8 3v6h8V3', 'M8 21v-7h8v7'],
  reset: ['M4 4v5h5', 'M5.5 9a7.5 7.5 0 1112.5 2.2'],
  infoDot: ['M12 21a9 9 0 100-18 9 9 0 000 18z', 'M12 11v5', 'M12 7.2v.1'],
}

const paths = computed(() => icons[props.name] || icons.info)
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    :stroke-width="strokeWidth"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    class="shrink-0"
  >
    <path v-for="(d, index) in paths" :key="index" :d="d" />
  </svg>
</template>

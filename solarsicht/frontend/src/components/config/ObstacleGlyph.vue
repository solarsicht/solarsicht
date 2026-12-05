<script setup>
import { computed } from 'vue'

const props = defineProps({
  kind: { type: String, default: 'other' },
  size: { type: [Number, String], default: 64 },
})

const labels = {
  tree: 'Baum',
  forest: 'Wald oder Baumreihe',
  house: 'Nachbarhaus',
  chimney: 'Schornstein oder Gaube',
  hill: 'Hügel oder Berg',
  other: 'Sonstiges Hindernis',
}

const label = computed(() => labels[props.kind] || labels.other)
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 64 64"
    fill="none"
    aria-hidden="true"
    class="shrink-0 overflow-visible"
  >
    <title>{{ label }}</title>

    <g v-if="kind === 'tree'">
      <ellipse cx="32" cy="56" rx="15" ry="3.2" fill="#0f172a" opacity="0.1" />
      <rect x="29" y="36" width="6.5" height="19" rx="2.4" fill="#8b5a2b" />
      <path d="M32 5 L19 28 H26 L14 44 H50 L38 28 H45 Z" fill="#15803d" />
      <path d="M32 5 L19 28 H26 L19 41 H32 Z" fill="#22c55e" opacity="0.55" />
      <path d="M32 5 L39 19 H25 Z" fill="#4ade80" opacity="0.9" />
    </g>

    <g v-else-if="kind === 'forest'">
      <ellipse cx="32" cy="56" rx="26" ry="3.2" fill="#0f172a" opacity="0.1" />
      <rect x="12" y="39" width="4.5" height="15" rx="1.8" fill="#7c4a22" />
      <path d="M14 23 L5 45 H23 Z" fill="#166534" />
      <path d="M14 23 L19 33 H9 Z" fill="#22c55e" opacity="0.7" />
      <rect x="29.5" y="39" width="5" height="17" rx="2" fill="#8b5a2b" />
      <path d="M32 7 L21 32 H27 L17 49 H47 L37 32 H43 Z" fill="#15803d" />
      <path d="M32 7 L38 20 H26 Z" fill="#4ade80" opacity="0.85" />
      <rect x="47" y="38" width="4.5" height="16" rx="1.8" fill="#7c4a22" />
      <path d="M49 18 L39 43 H59 Z" fill="#166534" />
      <path d="M49 18 L54 29 H44 Z" fill="#22c55e" opacity="0.7" />
    </g>

    <g v-else-if="kind === 'house'">
      <ellipse cx="32" cy="58" rx="24" ry="3" fill="#0f172a" opacity="0.1" />
      <rect x="12" y="30" width="40" height="26" rx="2.5" fill="#fde68a" />
      <path d="M7 32 L32 9 L57 32 Z" fill="#b45309" />
      <path d="M7 32 L32 9 L36 12.5 L13 32 Z" fill="#d97706" />
      <rect x="27.5" y="42" width="9" height="14" rx="1.5" fill="#92400e" />
      <rect x="17" y="36" width="7.5" height="6.5" rx="1.2" fill="#fffbeb" />
      <rect x="39.5" y="36" width="7.5" height="6.5" rx="1.2" fill="#fffbeb" />
      <path d="M32 9 V32" stroke="#7c2d12" stroke-width="1.2" opacity="0.25" />
    </g>

    <g v-else-if="kind === 'chimney'">
      <ellipse cx="32" cy="58" rx="24" ry="3" fill="#0f172a" opacity="0.1" />
      <rect x="8" y="36" width="40" height="21" rx="2.5" fill="#e7d3a1" />
      <path d="M4 37 L28 16 L52 37 Z" fill="#9a3412" />
      <path d="M4 37 L28 16 L31 19 L8 37 Z" fill="#c2410c" />
      <rect x="37" y="1" width="9" height="24" rx="1.5" fill="#b91c1c" />
      <rect x="35" y="0" width="13" height="4.5" rx="1.4" fill="#7f1d1d" />
      <path d="M37 10 H46 M37 16 H46" stroke="#7f1d1d" stroke-width="1.1" opacity="0.55" />
      <circle cx="52" cy="8" r="3.5" fill="#cbd5e1" opacity="0.6" />
      <circle cx="57" cy="2" r="2.3" fill="#cbd5e1" opacity="0.4" />
      <rect x="15" y="42" width="8" height="8" rx="1.2" fill="#fffbeb" />
    </g>

    <g v-else-if="kind === 'hill'">
      <ellipse cx="32" cy="54" rx="28" ry="3" fill="#0f172a" opacity="0.08" />
      <circle cx="49" cy="13" r="6.5" fill="#f59e0b" />
      <path d="M3 52 L21 15 L38 45 L45 31 L61 52 Z" fill="#64748b" />
      <path d="M21 15 L37 46 L33 52 H12 Z" fill="#475569" opacity="0.5" />
      <path d="M21 15 L14.5 28.5 L19 26.5 L23 31 L27.5 27 L31 30 Z" fill="#e2e8f0" />
      <path d="M45 31 L41.5 39 L45.5 38 L48 42 L51 38 Z" fill="#e2e8f0" opacity="0.8" />
    </g>

    <g v-else>
      <ellipse cx="32" cy="56" rx="22" ry="3" fill="#0f172a" opacity="0.08" />
      <rect x="12" y="12" width="40" height="42" rx="8" fill="#e2e8f0" stroke="#64748b" stroke-width="2" />
      <text
        x="32"
        y="41.5"
        text-anchor="middle"
        font-family="Outfit, ui-sans-serif, sans-serif"
        font-size="25"
        font-weight="700"
        fill="#475569"
      >?</text>
    </g>
  </svg>
</template>

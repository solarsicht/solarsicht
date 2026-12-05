<script setup>
defineProps({
  size: { type: [Number, String], default: 40 },
  wordmark: { type: Boolean, default: false },
})
</script>

<template>
  <span class="inline-flex items-center gap-2.5">
    <svg
      :width="size"
      :height="size"
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      class="drop-shadow-[0_4px_10px_rgba(22,163,74,0.22)]"
      role="img"
      aria-label="SolarSicht Logo"
    >
      <defs>
        <linearGradient id="solar-logo-gradient" x1="10" y1="4" x2="54" y2="60" gradientUnits="userSpaceOnUse">
          <stop stop-color="#22c55e" />
          <stop offset="1" stop-color="#15803d" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="17" fill="url(#solar-logo-gradient)" />
      <circle cx="32" cy="30" r="10.5" fill="#fff" fill-opacity=".96" />
      <g stroke="#fff" stroke-width="3.1" stroke-linecap="round" opacity=".95">
        <path d="M32 9.5v4.6" />
        <path d="M32 45.9v4.6" />
        <path d="M11.5 30h4.6" />
        <path d="M47.9 30h4.6" />
        <path d="M17.4 15.4l3.3 3.3" />
        <path d="M43.3 41.3l3.3 3.3" />
        <path d="M46.6 15.4l-3.3 3.3" />
        <path d="M20.7 41.3l-3.3 3.3" />
      </g>
      <path d="M13 51.5h38" stroke="#fff" stroke-width="3.1" stroke-linecap="round" opacity=".62" />
    </svg>
    <span v-if="wordmark" class="flex flex-col leading-none">
      <span class="text-[19px] font-semibold tracking-[-0.03em] text-ink">SolarSicht</span>
      <span class="mt-1 text-[10px] font-medium uppercase tracking-[0.16em] text-faint">PV-Prognose</span>
    </span>
  </span>
</template>

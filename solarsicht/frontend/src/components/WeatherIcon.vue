<script setup>
import { computed } from 'vue'
import { weatherGroup, weatherLabel } from '@/lib/weather'

const props = defineProps({
  code: { type: [Number, String], default: 3 },
  night: { type: Boolean, default: false },
  size: { type: [Number, String], default: 34 },
})

const group = computed(() => weatherGroup(props.code))
const label = computed(() => weatherLabel(props.code))
const isClear = computed(() => group.value === 'clear')
const isPartly = computed(() => group.value === 'partly')
const isCloudy = computed(() => group.value === 'cloudy')
const isFog = computed(() => group.value === 'fog')
const isDrizzle = computed(() => group.value === 'drizzle')
const isRain = computed(() => group.value === 'rain')
const isSnow = computed(() => group.value === 'snow')
const isThunder = computed(() => group.value === 'thunder')
const showSun = computed(() => !props.night && (isClear.value || isPartly.value))
const showMoon = computed(() => props.night && (isClear.value || isPartly.value))
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 48 48"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    role="img"
    :aria-label="label"
    class="shrink-0"
  >
    <g v-if="showSun">
      <circle cx="18" cy="17" r="7.3" fill="#FBBF24" />
      <g stroke="#F59E0B" stroke-width="2.1" stroke-linecap="round">
        <path d="M18 5.5v2.6M18 25.9v2.6M6.5 17h2.6M26.9 17h2.6M9.9 8.9l1.8 1.8M24.3 23.3l1.8 1.8M26.1 8.9l-1.8 1.8M11.7 23.3l-1.8 1.8" />
      </g>
    </g>
    <g v-if="showMoon">
      <path d="M28.8 25.6A12.2 12.2 0 0116.7 10a10.5 10.5 0 1012.1 15.6z" fill="#FCD34D" />
      <g fill="#FDE68A">
        <path d="M32.5 8l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9L32.5 8z" />
        <circle cx="38" cy="17" r="1" />
      </g>
    </g>
    <g v-if="isClear && night">
      <g fill="#FDE68A" opacity=".9">
        <circle cx="11" cy="12" r="0.9" />
        <circle cx="13" cy="31" r="0.8" />
        <circle cx="35" cy="34" r="0.8" />
      </g>
    </g>
    <g v-if="night && !showMoon && !isClear">
      <path d="M39.5 5.2a5.8 5.8 0 01-7.7 8.8 6.8 6.8 0 007.7-8.8z" fill="#FCD34D" opacity=".95" />
      <circle cx="30.5" cy="6" r=".8" fill="#FDE68A" />
    </g>

    <g v-if="isCloudy || isPartly || isFog || isDrizzle || isRain || isSnow || isThunder">
      <path
        d="M13.8 34.4h21.6a6.9 6.9 0 001-13.7 10.8 10.8 0 00-20.9 2.4 5.8 5.8 0 00-1.7 11.3z"
        :fill="isThunder ? '#94A3B8' : '#E2E8F0'"
        :stroke="isThunder ? '#64748B' : '#CBD5E1'"
        stroke-width="1.5"
      />
      <path
        v-if="isPartly"
        d="M28.5 23.7a8.3 8.3 0 00-15.9 2 4.9 4.9 0 00-1.2 9.3h17.2"
        fill="#F1F5F9"
        stroke="#CBD5E1"
        stroke-width="1.4"
      />
      <path
        v-if="isPartly"
        d="M32 18.5a3.8 3.8 0 00-7.4 1.1 3.1 3.1 0 00.4 6.1"
        fill="#F8FAFC"
        stroke="#E2E8F0"
        stroke-width="1.2"
      />
      <g v-if="isCloudy" opacity=".8">
        <path d="M9 18.2a5.2 5.2 0 014.9-4.8 7.6 7.6 0 0114.4 2.3 4.9 4.9 0 011.2 9.6H13.8" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1.4" />
      </g>
    </g>

    <g v-if="isFog" stroke="#94A3B8" stroke-width="2" stroke-linecap="round">
      <path d="M11 37.5h24M15 41.5h17M9 33.5h8" opacity=".65" />
    </g>
    <g v-if="isDrizzle" stroke="#38BDF8" stroke-width="2.2" stroke-linecap="round">
      <path d="M16 37l-1 2.5M23 37l-1 2.5M30 37l-1 2.5M36 38l-1 2" />
    </g>
    <g v-if="isRain" stroke="#3B82F6" stroke-width="2.2" stroke-linecap="round">
      <path d="M15 37l-1.6 4M22 37l-1.6 4M29 37l-1.6 4M36 37l-1.4 3.5" />
    </g>
    <g v-if="isSnow" stroke="#60A5FA" stroke-width="1.5" stroke-linecap="round">
      <path d="M15 38v4.5M12.9 39.2l4.2 2.1M17.1 39.2l-4.2 2.1" />
      <path d="M26 38v4.5M23.9 39.2l4.2 2.1M28.1 39.2l-4.2 2.1" />
      <path d="M36 38v4.5M33.9 39.2l4.2 2.1M38.1 39.2l-4.2 2.1" />
    </g>
    <path v-if="isThunder" d="M24 31.5l-4.8 7.4h3.6l-1.6 5.2 6-7.7h-4l1.7-4.9z" fill="#FBBF24" stroke="#F59E0B" stroke-width="1" stroke-linejoin="round" />
  </svg>
</template>

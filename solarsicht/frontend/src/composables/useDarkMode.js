import { computed, ref } from 'vue'

const media = typeof window !== 'undefined'
  ? window.matchMedia('(prefers-color-scheme: dark)')
  : null

const dark = ref(Boolean(media?.matches))

if (media) {
  const handler = (event) => {
    dark.value = event.matches
  }
  if (media.addEventListener) media.addEventListener('change', handler)
  else media.addListener(handler)
}

export function useDarkMode() {
  return {
    isDark: dark,
    chartColors: computed(() => (dark.value
      ? {
          text: '#9fb3a7',
          title: '#e6f0ea',
          axis: '#3a4d43',
          split: 'rgba(159, 179, 167, 0.14)',
          tooltipBg: 'rgba(13, 22, 17, 0.96)',
          tooltipText: '#e6f0ea',
          green: '#4ade80',
          greenSoft: 'rgba(74, 222, 128, 0.16)',
          grey: '#7b8f83',
          actual: '#f0f5f2',
        }
      : {
          text: '#6b7a72',
          title: '#14251c',
          axis: '#d6e0da',
          split: 'rgba(107, 122, 114, 0.12)',
          tooltipBg: 'rgba(255, 255, 255, 0.98)',
          tooltipText: '#14251c',
          green: '#16a34a',
          greenSoft: 'rgba(34, 197, 94, 0.14)',
          grey: '#9aa8a0',
          actual: '#1c3a2a',
        })),
  }
}

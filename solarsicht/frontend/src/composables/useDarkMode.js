import { computed, ref, watchEffect } from 'vue'

// Farbschema: 'auto' folgt dem System, 'light'/'dark' sind fest gewählt.
// Die Wahl liegt nur im Browser (localStorage); index.html setzt die Klasse
// schon vor dem ersten Zeichnen, damit nichts hell aufblitzt.
export const THEME_KEY = 'solarsicht-theme'
const THEMES = ['auto', 'light', 'dark']

const media = typeof window !== 'undefined' && window.matchMedia
  ? window.matchMedia('(prefers-color-scheme: dark)')
  : null

function readTheme() {
  try {
    const value = window.localStorage.getItem(THEME_KEY)
    return THEMES.includes(value) ? value : 'auto'
  } catch {
    return 'auto'
  }
}

const theme = ref(typeof window !== 'undefined' ? readTheme() : 'auto')
const systemDark = ref(Boolean(media?.matches))

if (media) {
  const handler = (event) => {
    systemDark.value = event.matches
  }
  if (media.addEventListener) media.addEventListener('change', handler)
  else media.addListener(handler)
}

const dark = computed(() => (
  theme.value === 'dark' || (theme.value === 'auto' && systemDark.value)
))

if (typeof document !== 'undefined') {
  watchEffect(() => {
    document.documentElement.classList.toggle('dark', dark.value)
  })
}

export function setTheme(value) {
  if (!THEMES.includes(value)) return
  theme.value = value
  try {
    window.localStorage.setItem(THEME_KEY, value)
  } catch {
    // Ohne Speicher gilt die Wahl nur bis zum Neuladen.
  }
}

/** Auto → Hell → Dunkel → Auto */
export function cycleTheme() {
  const index = THEMES.indexOf(theme.value)
  setTheme(THEMES[(index + 1) % THEMES.length])
}

export function useDarkMode() {
  return {
    isDark: dark,
    theme,
    setTheme,
    cycleTheme,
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

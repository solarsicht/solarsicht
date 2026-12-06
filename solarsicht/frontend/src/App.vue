<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import AppSidebar from '@/components/AppSidebar.vue'
import LegalNotice from '@/components/LegalNotice.vue'
import LogoMark from '@/components/LogoMark.vue'
import ToastHost from '@/components/ToastHost.vue'
import { LEGAL_VERSION } from '@/data/legal'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth'
import { useSiteStore } from '@/stores/site'

const route = useRoute()
const router = useRouter()
const { state: auth, loadStatus, markUnauthorized } = useAuthStore()
const { state: siteState, reset: resetSite } = useSiteStore()

const collapsed = ref(false)
const mobileOpen = ref(false)
const ready = ref(false)
const legalOpen = ref(false)
const legalOnboarding = ref(false)
const legalSaving = ref(false)
const legalChecked = ref(false)

const isAuthRoute = computed(() => route.name === 'login' || route.name === 'setup')

onMounted(() => {
  try {
    collapsed.value = localStorage.getItem('solarsicht.sidebar') === 'collapsed'
  } catch {
    // localStorage kann in seltenen In-App-Browsern blockiert sein.
  }
  window.addEventListener('solarsicht:unauthorized', handleUnauthorized)
  boot()
})

onBeforeUnmount(() => {
  window.removeEventListener('solarsicht:unauthorized', handleUnauthorized)
})

function toggleSidebar() {
  collapsed.value = !collapsed.value
  try {
    localStorage.setItem('solarsicht.sidebar', collapsed.value ? 'collapsed' : 'expanded')
  } catch {
    // optional
  }
}

function handleUnauthorized() {
  markUnauthorized()
  resetSite()
  if (route.name !== 'login') {
    router.replace({ name: 'login' })
  }
}

async function routeForAuth() {
  if (!auth.checked) return
  if (auth.setupRequired) {
    if (route.name !== 'setup') await router.replace({ name: 'setup' })
    return
  }
  if (auth.enabled && !auth.authenticated) {
    if (route.name !== 'login') await router.replace({ name: 'login' })
    return
  }
  if (route.name === 'login' || route.name === 'setup') {
    await router.replace({ name: 'anlage', query: { tab: 'forecast' } })
  }
}

async function boot() {
  await loadStatus()
  // Erst zur passenden Login-/Setup-Seite navigieren, dann die App-Shell
  // zeigen – so blitzt bei geschützten Routen kein 401-Fehler auf.
  await routeForAuth()
  ready.value = true
}

function localLegalKey() {
  return 'solarsicht.legal.accepted'
}

async function checkLegal() {
  if (!ready.value || isAuthRoute.value || legalChecked.value) return
  legalChecked.value = true
  try {
    const payload = await api.get('legal', { timeout: 4000 })
    if (payload?.accepted) return
    legalOnboarding.value = true
    legalOpen.value = true
  } catch {
    // Demo-Modus oder Backend nicht erreichbar: lokal merken, damit der
    // Dialog nicht bei jedem Reload erscheint.
    let stored = ''
    try {
      stored = localStorage.getItem(localLegalKey()) || ''
    } catch {
      stored = ''
    }
    if (stored !== LEGAL_VERSION) {
      legalOnboarding.value = true
      legalOpen.value = true
    }
  }
}

async function acceptLegal() {
  if (legalSaving.value) return
  legalSaving.value = true
  try {
    await api.post('legal', { version: LEGAL_VERSION, accepted: true }, { timeout: 6000 })
  } catch {
    // Ohne Backend (Demo) gilt die lokale Zustimmung.
  }
  try {
    localStorage.setItem(localLegalKey(), LEGAL_VERSION)
  } catch {
    // localStorage kann blockiert sein; der Dialog erscheint dann erneut.
  }
  legalOpen.value = false
  legalOnboarding.value = false
  legalSaving.value = false
}

function openLegalNotice() {
  legalOnboarding.value = false
  legalOpen.value = true
  mobileOpen.value = false
}

watch(
  () => [ready.value, isAuthRoute.value],
  () => {
    checkLegal()
  },
  { immediate: true },
)

watch(
  () => siteState.usingMock,
  () => {
    if (siteState.usingMock) checkLegal()
  },
)

watch(
  () => [auth.checked, auth.enabled, auth.authenticated, auth.setupRequired, route.name],
  () => {
    routeForAuth()
  },
)

watch(
  () => route.fullPath,
  () => {
    mobileOpen.value = false
  },
)
</script>

<template>
  <div class="min-h-screen bg-canvas text-ink">
    <div class="pointer-events-none fixed inset-x-0 top-0 -z-10 h-[420px] bg-[radial-gradient(ellipse_at_top_right,rgba(34,197,94,0.10),transparent_60%)] dark:bg-[radial-gradient(ellipse_at_top_right,rgba(34,197,94,0.09),transparent_60%)]" />

    <div v-if="!ready" class="flex min-h-screen items-center justify-center">
      <div class="animate-pulse">
        <LogoMark :size="52" :wordmark="true" />
      </div>
    </div>

    <template v-else-if="isAuthRoute">
      <RouterView />
      <ToastHost />
    </template>

    <template v-else>
      <AppSidebar
        :collapsed="collapsed"
        :mobile-open="mobileOpen"
        @toggle="toggleSidebar"
        @navigate="mobileOpen = false"
        @legal="openLegalNotice"
      />

      <div class="min-h-screen transition-[padding] duration-300" :class="collapsed ? 'lg:pl-[84px]' : 'lg:pl-[252px]'">
        <div class="sticky top-0 z-30 border-b border-line/70 bg-canvas/85 px-4 py-3 backdrop-blur-xl lg:hidden">
          <div class="flex items-center justify-between">
            <button class="icon-btn h-10 w-10" aria-label="Menü öffnen" @click="mobileOpen = true">
              <AppIcon name="menu" :size="21" />
            </button>
            <RouterLink :to="{ name: 'anlage', query: { tab: 'forecast' } }">
              <LogoMark :size="32" :wordmark="true" />
            </RouterLink>
            <span class="w-10" />
          </div>
        </div>

        <div
          v-if="auth.authDisabled && !auth.desktop"
          class="border-b border-amber-200 bg-amber-50/90 px-4 py-2.5 text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
          role="status"
        >
          <div class="mx-auto flex max-w-[1600px] items-start gap-2 text-[11.5px] leading-relaxed">
            <AppIcon name="alert" :size="15" class="mt-0.5 shrink-0" />
            <p>
              <strong>Kein Login aktiv</strong> – diese Installation ist ohne Passwort erreichbar
              (SOLARSICHT_AUTH=off). Entferne die Variable und starte neu, um den Login zu aktivieren.
            </p>
          </div>
        </div>

        <main>
          <RouterView />
        </main>
      </div>

      <LegalNotice
        :open="legalOpen"
        :onboarding="legalOnboarding"
        :saving="legalSaving"
        @close="legalOpen = false"
        @accept="acceptLegal"
      />

      <ToastHost />
    </template>
  </div>
</template>

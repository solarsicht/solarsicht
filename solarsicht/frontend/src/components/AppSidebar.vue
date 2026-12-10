<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from './AppIcon.vue'
import LogoMark from './LogoMark.vue'
import ModalShell from './ModalShell.vue'
import { useAuthStore } from '@/stores/auth'
import { useSiteStore } from '@/stores/site'
import { toast } from '@/lib/toast'
import { api } from '@/lib/api'
import { useDarkMode } from '@/composables/useDarkMode'

defineProps({
  collapsed: { type: Boolean, default: false },
  mobileOpen: { type: Boolean, default: false },
})

const emit = defineEmits(['toggle', 'navigate', 'legal'])

const { theme, cycleTheme } = useDarkMode()
const themeLabel = computed(() => ({
  auto: 'Farbschema: wie das System',
  light: 'Farbschema: hell',
  dark: 'Farbschema: dunkel',
}[theme.value]))
const themeIcon = computed(() => ({ auto: 'eye', light: 'sun', dark: 'moon' }[theme.value]))

const route = useRoute()
const router = useRouter()
const { state, usingFallbackData, reset: resetSite } = useSiteStore()
const { state: authState, logout, changePassword } = useAuthStore()

const loginActive = computed(() => authState.enabled)
// Echte Programmversion aus /api/health statt einer festen Zahl.
const appVersion = ref('')
const dataDir = ref('')
// Wo läuft SolarSicht? Sichtbar machen, dass nichts in einer Cloud liegt.
const runsOn = computed(() => {
  if (authState.desktop) return 'Läuft auf diesem PC'
  if (authState.addon) return 'Läuft in deinem Home Assistant'
  return 'Läuft auf deinem eigenen Gerät'
})
onMounted(async () => {
  // Beim ersten Start ist der Server noch mit der Prognose beschäftigt –
  // daher einige Male mit wachsendem Abstand nachfragen.
  for (let attempt = 0; attempt < 6 && !appVersion.value; attempt += 1) {
    try {
      const health = await api.get('/api/health', { timeout: 15000 })
      appVersion.value = String(health?.version || '')
      dataDir.value = String(health?.data_dir || '')
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 3000 * (attempt + 1)))
    }
  }
})
const passwordDialog = ref(false)
const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const passwordError = ref('')
const passwordSaving = ref(false)

function openPasswordDialog() {
  currentPassword.value = ''
  newPassword.value = ''
  confirmPassword.value = ''
  passwordError.value = ''
  passwordDialog.value = true
}

function closePasswordDialog() {
  if (passwordSaving.value) return
  passwordDialog.value = false
}

async function savePassword() {
  passwordError.value = ''
  if (!currentPassword.value) {
    passwordError.value = 'Bitte gib dein aktuelles Passwort ein.'
    return
  }
  if (newPassword.value.length < 8) {
    passwordError.value = 'Das neue Passwort muss mindestens 8 Zeichen lang sein.'
    return
  }
  if (newPassword.value !== confirmPassword.value) {
    passwordError.value = 'Die beiden neuen Passwörter stimmen nicht überein.'
    return
  }
  passwordSaving.value = true
  try {
    await changePassword(currentPassword.value, newPassword.value)
    passwordDialog.value = false
    toast.success('Passwort wurde geändert.')
  } catch (error) {
    passwordError.value = error?.message || 'Passwort konnte nicht geändert werden.'
  } finally {
    passwordSaving.value = false
  }
}

async function handleLogout() {
  await logout()
  resetSite()
  router.push({ name: 'login' })
  emit('navigate')
}

const activeTab = computed(() => {
  if (route.name !== 'anlage') return 'forecast'
  return String(route.query.tab || 'forecast')
})

const navItems = [
  { label: 'Anlage', tab: 'forecast', icon: 'home' },
  { label: 'Historie', tab: 'history', icon: 'history' },
  { label: 'Vergleich', tab: 'compare', icon: 'compare' },
  { label: 'Strompreis & Laden', tab: 'charge', icon: 'bolt' },
  { label: 'Integrationen', tab: 'integrations', icon: 'integrations' },
]

function go(tab) {
  router.push({ name: 'anlage', query: { tab } })
  emit('navigate')
}
</script>

<template>
  <Teleport to="body">
    <Transition name="backdrop">
      <button
        v-if="mobileOpen"
        class="fixed inset-0 z-40 bg-[#07120b]/45 backdrop-blur-[2px] lg:hidden"
        aria-label="Seitenleiste schließen"
        @click="emit('navigate')"
      />
    </Transition>
  </Teleport>

  <aside
    class="fixed inset-y-0 left-0 z-50 flex flex-col border-r border-line bg-card/95 backdrop-blur-xl transition-transform duration-300 lg:translate-x-0"
    :class="[
      mobileOpen ? 'translate-x-0' : '-translate-x-full',
      collapsed ? 'lg:w-[84px]' : 'lg:w-[252px]',
      'w-[276px]',
    ]"
  >
    <button
      class="absolute -right-3 top-7 z-10 hidden h-7 w-7 items-center justify-center rounded-full border border-line bg-card text-muted shadow-sm transition hover:text-ink hover:shadow lg:flex"
      :aria-label="collapsed ? 'Seitenleiste ausklappen' : 'Seitenleiste einklappen'"
      @click="emit('toggle')"
    >
      <AppIcon :name="collapsed ? 'chevron-right' : 'chevron-left'" :size="14" />
    </button>

    <div class="flex h-[86px] items-center justify-between border-b border-line/70 px-5" :class="collapsed ? 'lg:justify-center lg:px-0' : ''">
      <RouterLink :to="{ name: 'anlage', query: { tab: 'forecast' } }" class="min-w-0" aria-label="Zu SolarSicht Anlage">
        <LogoMark :size="39" :wordmark="!collapsed" class="hidden lg:inline-flex" />
        <LogoMark :size="39" :wordmark="true" class="lg:hidden" />
      </RouterLink>
      <button
        class="icon-btn h-9 w-9 lg:hidden"
        aria-label="Seitenleiste schließen"
        @click="emit('navigate')"
      >
        <AppIcon name="x" :size="19" />
      </button>
    </div>

    <div class="flex-1 overflow-y-auto px-3 py-5">
      <p
        class="mb-2 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-faint"
        :class="collapsed ? 'lg:hidden' : ''"
      >
        Übersicht
      </p>
      <nav class="space-y-1" aria-label="Hauptnavigation">
        <button
          v-for="item in navItems"
          :key="item.tab"
          type="button"
          class="group relative flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-[13.5px] font-medium transition"
          :class="[
            activeTab === item.tab
              ? 'bg-accent-50 text-accent-800 dark:bg-accent-900/25 dark:text-accent-300'
              : 'text-muted hover:bg-raised hover:text-ink',
            collapsed ? 'lg:justify-center lg:px-0' : '',
          ]"
          :title="collapsed ? item.label : undefined"
          :aria-current="activeTab === item.tab ? 'page' : undefined"
          @click="go(item.tab)"
        >
          <span
            v-if="activeTab === item.tab"
            class="absolute left-0 top-1/2 hidden h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-accent-600 lg:block"
          />
          <span
            class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition"
            :class="activeTab === item.tab ? 'bg-white text-accent-600 shadow-sm dark:bg-accent-900/40 dark:text-accent-300' : 'text-faint group-hover:text-ink'"
          >
            <AppIcon :name="item.icon" :size="18" />
          </span>
          <span class="truncate" :class="collapsed ? 'lg:hidden' : ''">{{ item.label }}</span>
        </button>
      </nav>

      <div class="mt-7 rounded-xl border border-line/80 bg-raised/60 p-3.5" :class="collapsed ? 'lg:hidden' : ''">
        <div class="flex items-center gap-2">
          <span
            class="h-2 w-2 rounded-full"
            :class="usingFallbackData ? 'bg-amber-400' : 'bg-accent-500'"
          />
          <span class="text-[11px] font-semibold uppercase tracking-wide text-muted">
            {{ usingFallbackData ? 'Demo-Modus' : 'Live verbunden' }}
          </span>
        </div>
        <p class="mt-1.5 text-[12px] leading-relaxed text-faint">
          {{ usingFallbackData ? 'Beispieldaten – die App bleibt voll bedienbar.' : 'Daten kommen direkt aus deiner Anlage.' }}
        </p>
      </div>
    </div>

    <div class="border-t border-line/70 px-4 py-4" :class="collapsed ? 'lg:px-2' : ''">
      <div class="mb-3 flex items-center gap-2.5 rounded-xl px-1" :class="collapsed ? 'lg:hidden' : ''">
        <span class="flex h-8 w-8 items-center justify-center rounded-lg bg-accent-50 text-accent-700 dark:bg-accent-900/30 dark:text-accent-300">
          <AppIcon name="sun" :size="17" />
        </span>
        <div class="min-w-0">
          <p class="truncate text-xs font-semibold text-ink">{{ state.site?.name || 'SolarSicht' }}</p>
          <p class="truncate text-[10.5px] text-faint">{{ state.site?.timezone || 'Europe/Vienna' }}</p>
        </div>
      </div>

      <div
        v-if="loginActive"
        class="mb-3 flex gap-1.5 border-t border-line/70 pt-3"
        :class="collapsed ? 'lg:flex-col lg:items-center' : 'flex-col'"
      >
        <button
          type="button"
          class="btn-ghost btn-xs w-full justify-start"
          :class="collapsed ? 'lg:w-10 lg:justify-center lg:px-0' : ''"
          :title="collapsed ? 'Passwort ändern' : undefined"
          @click="openPasswordDialog"
        >
          <AppIcon name="lock" :size="14" />
          <span :class="collapsed ? 'lg:hidden' : ''">Passwort ändern</span>
        </button>
        <button
          type="button"
          class="btn-ghost btn-xs w-full justify-start"
          :class="collapsed ? 'lg:w-10 lg:justify-center lg:px-0' : ''"
          :title="collapsed ? 'Abmelden' : undefined"
          @click="handleLogout"
        >
          <AppIcon name="logout" :size="14" />
          <span :class="collapsed ? 'lg:hidden' : ''">Abmelden</span>
        </button>
      </div>

      <div
        class="mb-2 flex items-start gap-2 rounded-xl border border-accent-200/70 bg-accent-50/60 px-2.5 py-2 text-accent-800 dark:border-accent-800/50 dark:bg-accent-900/20 dark:text-accent-300"
        :class="collapsed ? 'lg:justify-center lg:px-0 lg:py-2' : ''"
        :title="`${runsOn} – keine Cloud, keine Anmeldung bei einem Dienst.${dataDir ? ' Daten: ' + dataDir : ''}`"
      >
        <AppIcon name="home" :size="14" class="mt-0.5 shrink-0" />
        <div class="min-w-0" :class="collapsed ? 'lg:hidden' : ''">
          <p class="text-[11px] font-semibold leading-tight">{{ runsOn }}</p>
          <p class="mt-0.5 text-[10px] leading-snug text-accent-700/80 dark:text-accent-300/80">
            Deine Daten bleiben bei dir – keine Cloud.
          </p>
        </div>
      </div>
      <button
        type="button"
        class="btn-ghost btn-xs mb-2 w-full justify-start"
        :class="collapsed ? 'lg:w-10 lg:justify-center lg:px-0' : ''"
        :title="collapsed ? 'Hinweise & Haftung' : undefined"
        @click="emit('legal')"
      >
        <AppIcon name="info" :size="14" />
        <span :class="collapsed ? 'lg:hidden' : ''">Hinweise &amp; Haftung</span>
      </button>
      <button
        type="button"
        class="btn-ghost btn-xs mb-2 w-full justify-start"
        :class="collapsed ? 'lg:w-10 lg:justify-center lg:px-0' : ''"
        :title="themeLabel + ' – klicken zum Wechseln (Auto → Hell → Dunkel)'"
        @click="cycleTheme"
      >
        <AppIcon :name="themeIcon" :size="14" />
        <span :class="collapsed ? 'lg:hidden' : ''">{{ themeLabel }}</span>
      </button>
      <a
        href="https://ko-fi.com/solarsicht"
        target="_blank"
        rel="noopener"
        class="mb-3 flex w-full items-center justify-center gap-2 rounded-full bg-accent-600 px-3 py-2 text-[12px] font-semibold text-white shadow-sm transition hover:bg-accent-700 active:scale-[0.985]"
        :class="collapsed ? 'lg:w-10 lg:px-0' : ''"
        :title="collapsed ? 'SolarSicht unterstützen' : 'SolarSicht ist kostenlos – öffnet Ko-fi in einem neuen Fenster'"
      >
        <AppIcon name="heart" :size="14" />
        <span :class="collapsed ? 'lg:hidden' : ''">SolarSicht unterstützen</span>
      </a>

      <div class="flex items-center justify-between px-1" :class="collapsed ? 'lg:justify-center' : ''">
        <span class="text-[10.5px] font-medium tracking-wide text-faint" :class="collapsed ? 'lg:hidden' : ''">Version {{ appVersion || '–' }}</span>
        <span class="hidden text-[10px] font-medium text-faint" :class="collapsed ? 'lg:block' : ''">v{{ appVersion ? appVersion.split('.').slice(0, 2).join('.') : '–' }}</span>
        <span class="text-[10px] text-faint/80" :class="collapsed ? 'lg:hidden' : ''">© SolarSicht</span>
      </div>
    </div>
  </aside>

  <ModalShell
    :open="passwordDialog"
    title="Passwort ändern"
    subtitle="Nach der Änderung gilt nur noch das neue Passwort."
    size="sm"
    :saving="passwordSaving"
    @close="closePasswordDialog"
  >
    <form id="change-password-form" class="space-y-4" @submit.prevent="savePassword">
      <div>
        <label class="label" for="current-password">Aktuelles Passwort</label>
        <input
          id="current-password"
          v-model="currentPassword"
          type="password"
          class="input"
          autocomplete="current-password"
          :disabled="passwordSaving"
        />
      </div>
      <div>
        <label class="label" for="new-password">Neues Passwort</label>
        <input
          id="new-password"
          v-model="newPassword"
          type="password"
          class="input"
          autocomplete="new-password"
          placeholder="Mindestens 8 Zeichen"
          :disabled="passwordSaving"
        />
      </div>
      <div>
        <label class="label" for="confirm-password">Neues Passwort wiederholen</label>
        <input
          id="confirm-password"
          v-model="confirmPassword"
          type="password"
          class="input"
          autocomplete="new-password"
          :disabled="passwordSaving"
        />
      </div>
      <div
        v-if="passwordError"
        class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-[12px] leading-relaxed text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-300"
        role="alert"
      >
        <AppIcon name="alert" :size="15" class="mt-0.5 shrink-0" />
        <span>{{ passwordError }}</span>
      </div>
    </form>
    <template #footer>
      <button type="button" class="btn-secondary btn-sm" :disabled="passwordSaving" @click="closePasswordDialog">
        Abbrechen
      </button>
      <button type="submit" form="change-password-form" class="btn-primary btn-sm" :disabled="passwordSaving">
        <AppIcon :name="passwordSaving ? 'refresh' : 'save'" :size="14" :class="passwordSaving ? 'animate-spin' : ''" />
        {{ passwordSaving ? 'Speichern …' : 'Passwort speichern' }}
      </button>
    </template>
  </ModalShell>
</template>

<style scoped>
.backdrop-enter-active,
.backdrop-leave-active {
  transition: opacity 0.25s ease;
}
.backdrop-enter-from,
.backdrop-leave-to {
  opacity: 0;
}
</style>

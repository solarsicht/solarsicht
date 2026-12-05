<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import LogoMark from '@/components/LogoMark.vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const { state, login } = useAuthStore()

const password = ref('')
const remember = ref(true)
const showPassword = ref(false)
const submitting = ref(false)
const error = ref('')
const passwordInput = ref(null)

const loginInactive = computed(() => state.checked && !state.enabled && !state.setupRequired)
const disabledReason = computed(() => {
  if (state.authDisabled) return 'Der Login wurde per SOLARSICHT_AUTH=off deaktiviert.'
  if (state.addon) return 'Im Home-Assistant-Add-on schützt Home Assistant den Zugriff – kein Login nötig.'
  return 'Der Login ist für diese Installation nicht aktiv.'
})

onMounted(async () => {
  await nextTick()
  passwordInput.value?.focus?.()
})

async function submit() {
  error.value = ''
  if (!password.value) {
    error.value = 'Bitte gib dein Passwort ein.'
    return
  }
  submitting.value = true
  try {
    await login(password.value, remember.value)
    router.replace({ name: 'anlage', query: { tab: 'forecast' } })
  } catch (caught) {
    error.value = caught?.message || 'Anmeldung fehlgeschlagen.'
    password.value = ''
    await nextTick()
    passwordInput.value?.focus?.()
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="relative flex min-h-screen items-center justify-center overflow-hidden bg-canvas px-4 py-10 text-ink">
    <div class="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_top_right,rgba(34,197,94,0.16),transparent_58%),radial-gradient(ellipse_at_bottom_left,rgba(34,197,94,0.08),transparent_55%)]" />

    <div class="w-full max-w-md">
      <div class="mb-6 flex items-center justify-center">
        <LogoMark :size="52" :wordmark="true" />
      </div>

      <section class="card overflow-hidden shadow-lift">
        <div class="h-1.5 w-full bg-gradient-to-r from-accent-400 via-accent-600 to-accent-500" />
        <div class="p-6 sm:p-8">
          <p class="section-eyebrow">Standalone-Installation</p>
          <h1 class="mt-1.5 text-2xl font-semibold tracking-[-0.03em] text-ink">Anmelden</h1>
          <p class="mt-1.5 text-[12.5px] leading-relaxed text-muted">
            Diese SolarSicht-Installation ist mit einem Passwort geschützt. Bitte melde dich an,
            um Prognose, Historie und Konfiguration zu sehen.
          </p>

          <div
            v-if="loginInactive"
            class="mt-5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-[12px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200"
          >
            <div class="flex items-start gap-2">
              <AppIcon name="alert" :size="15" class="mt-0.5 shrink-0" />
              <div>
                <p class="font-semibold">Kein Login aktiv</p>
                <p class="mt-0.5">{{ disabledReason }}</p>
              </div>
            </div>
          </div>

          <form v-if="!loginInactive" class="mt-5 space-y-4" @submit.prevent="submit">
            <div>
              <label class="label" for="login-password">Passwort</label>
              <div class="relative">
                <input
                  id="login-password"
                  ref="passwordInput"
                  v-model="password"
                  :type="showPassword ? 'text' : 'password'"
                  class="input pr-11"
                  autocomplete="current-password"
                  placeholder="Dein Passwort"
                  :disabled="submitting"
                />
                <button
                  type="button"
                  class="icon-btn absolute inset-y-0 right-0 h-full w-10 rounded-l-none text-faint"
                  :aria-label="showPassword ? 'Passwort verbergen' : 'Passwort anzeigen'"
                  :disabled="submitting"
                  @click="showPassword = !showPassword"
                >
                  <AppIcon :name="showPassword ? 'eye-off' : 'eye'" :size="17" />
                </button>
              </div>
            </div>

            <label class="flex cursor-pointer select-none items-center gap-2 text-[12.5px] text-muted">
              <input
                v-model="remember"
                type="checkbox"
                class="h-4 w-4 rounded border-line accent-[#16a34a] focus:ring-accent-500"
                :disabled="submitting"
              />
              Angemeldet bleiben
              <span class="text-[10.5px] text-faint">(30 Tage)</span>
            </label>

            <div
              v-if="error"
              class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-[12px] leading-relaxed text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-300"
              role="alert"
            >
              <AppIcon name="alert" :size="15" class="mt-0.5 shrink-0" />
              <span>{{ error }}</span>
            </div>

            <button type="submit" class="btn-primary w-full py-2.5" :disabled="submitting">
              <AppIcon :name="submitting ? 'refresh' : 'lock'" :size="16" :class="submitting ? 'animate-spin' : ''" />
              {{ submitting ? 'Anmeldung läuft …' : 'Anmelden' }}
            </button>
          </form>

          <div v-else class="mt-5">
            <RouterLink :to="{ name: 'anlage', query: { tab: 'forecast' } }" class="btn-primary w-full py-2.5">
              <AppIcon name="arrow-right" :size="16" />
              Zur Anlage
            </RouterLink>
          </div>

          <div v-if="state.setupRequired" class="mt-4 text-center">
            <RouterLink :to="{ name: 'setup' }" class="link text-[12px]">Ersteinrichtung starten</RouterLink>
          </div>
        </div>
      </section>

      <p class="mt-5 text-center text-[10.5px] leading-relaxed text-faint">
        Deine Daten bleiben auf diesem Gerät. SolarSicht speichert nur den Passwort-Hash und
        ein zufälliges Session-Secret im Datenordner.
      </p>
    </div>
  </div>
</template>

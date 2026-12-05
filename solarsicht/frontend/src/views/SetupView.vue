<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import LogoMark from '@/components/LogoMark.vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const { state, setup } = useAuthStore()

const password = ref('')
const confirmation = ref('')
const showPassword = ref(false)
const submitting = ref(false)
const error = ref('')
const passwordInput = ref(null)

const alreadyConfigured = computed(() => state.checked && state.enabled && !state.setupRequired)
const longEnough = computed(() => password.value.length >= 8)
const matches = computed(() => password.value.length > 0 && password.value === confirmation.value)

onMounted(async () => {
  await nextTick()
  passwordInput.value?.focus?.()
})

async function submit() {
  error.value = ''
  if (!longEnough.value) {
    error.value = 'Das Passwort muss mindestens 8 Zeichen lang sein.'
    return
  }
  if (!matches.value) {
    error.value = 'Die beiden Passwörter stimmen nicht überein.'
    return
  }
  submitting.value = true
  try {
    await setup(password.value)
    router.replace({ name: 'anlage', query: { tab: 'forecast' } })
  } catch (caught) {
    error.value = caught?.message || 'Passwort konnte nicht gespeichert werden.'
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
          <p class="section-eyebrow">Willkommen bei SolarSicht</p>
          <h1 class="mt-1.5 text-2xl font-semibold tracking-[-0.03em] text-ink">Passwort festlegen</h1>
          <p class="mt-1.5 text-[12.5px] leading-relaxed text-muted">
            Schütze deine Installation mit einem eigenen Passwort. Danach ist die Oberfläche und
            die API nur noch nach der Anmeldung erreichbar.
          </p>

          <div
            v-if="alreadyConfigured"
            class="mt-5 rounded-xl border border-line bg-raised/60 p-4 text-[12.5px] leading-relaxed text-muted"
          >
            <div class="flex items-start gap-2">
              <AppIcon name="check" :size="16" class="mt-0.5 shrink-0 text-accent-600" />
              <div>
                <p class="font-semibold text-ink">Die Einrichtung ist bereits abgeschlossen.</p>
                <p class="mt-0.5">Du kannst dich mit deinem Passwort anmelden.</p>
              </div>
            </div>
            <RouterLink :to="{ name: 'login' }" class="btn-primary mt-4 w-full py-2.5">
              <AppIcon name="lock" :size="16" />
              Zur Anmeldung
            </RouterLink>
          </div>

          <form v-else class="mt-5 space-y-4" @submit.prevent="submit">
            <div>
              <label class="label" for="setup-password">Neues Passwort</label>
              <div class="relative">
                <input
                  id="setup-password"
                  ref="passwordInput"
                  v-model="password"
                  :type="showPassword ? 'text' : 'password'"
                  class="input pr-11"
                  autocomplete="new-password"
                  placeholder="Mindestens 8 Zeichen"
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

            <div>
              <label class="label" for="setup-confirmation">Passwort wiederholen</label>
              <input
                id="setup-confirmation"
                v-model="confirmation"
                :type="showPassword ? 'text' : 'password'"
                class="input"
                autocomplete="new-password"
                placeholder="Passwort erneut eingeben"
                :disabled="submitting"
              />
            </div>

            <ul class="space-y-1.5 text-[11.5px]">
              <li class="flex items-center gap-2" :class="longEnough ? 'text-accent-700 dark:text-accent-300' : 'text-faint'">
                <AppIcon :name="longEnough ? 'check' : 'minus'" :size="13" />
                Mindestens 8 Zeichen
              </li>
              <li class="flex items-center gap-2" :class="matches ? 'text-accent-700 dark:text-accent-300' : 'text-faint'">
                <AppIcon :name="matches ? 'check' : 'minus'" :size="13" />
                Beide Eingaben stimmen überein
              </li>
            </ul>

            <div
              v-if="error"
              class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-[12px] leading-relaxed text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-300"
              role="alert"
            >
              <AppIcon name="alert" :size="15" class="mt-0.5 shrink-0" />
              <span>{{ error }}</span>
            </div>

            <button type="submit" class="btn-primary w-full py-2.5" :disabled="submitting">
              <AppIcon :name="submitting ? 'refresh' : 'save'" :size="16" :class="submitting ? 'animate-spin' : ''" />
              {{ submitting ? 'Wird gespeichert …' : 'Passwort speichern und starten' }}
            </button>
          </form>
        </div>
      </section>

      <p class="mt-5 text-center text-[10.5px] leading-relaxed text-faint">
        Das Passwort wird als scrypt-Hash in <code class="font-mono">data/auth.json</code> gespeichert.
        Es kann später in der Seitenleiste geändert werden.
      </p>
    </div>
  </div>
</template>

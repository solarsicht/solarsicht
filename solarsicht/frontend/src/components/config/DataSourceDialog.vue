<script setup>
import { computed, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import { api } from '@/lib/api'
import { deepClone } from '@/lib/utils'
import { normalizeSources } from '@/lib/site'
import { toast } from '@/lib/toast'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const draft = ref(normalizeSources(null).victron)
const testing = ref(false)
const testError = ref('')
const result = ref(null)

watch(
  () => props.open,
  (open) => {
    if (!open) return
    draft.value = deepClone(normalizeSources(props.site.sources).victron)
    result.value = null
    testError.value = ''
  },
  { immediate: true },
)

const devices = computed(() => result.value?.devices || [])
const testDisabled = computed(() => testing.value || !String(draft.value.host || '').trim())

async function testConnection() {
  if (testDisabled.value) return
  testing.value = true
  testError.value = ''
  result.value = null
  try {
    result.value = await api.post('sources/victron/test', {
      host: String(draft.value.host || '').trim(),
      port: Number(draft.value.port) || 1883,
      username: draft.value.username || null,
      password: draft.value.password || null,
      tls: Boolean(draft.value.tls),
    }, { timeout: 15000 })
    if (result.value?.ok) {
      toast.success(`Verbindung erfolgreich – ${result.value.portal_id || 'Venus OS'} gefunden.`)
    } else {
      testError.value = result.value?.error || 'Verbindung fehlgeschlagen.'
    }
  } catch (error) {
    testError.value = error?.message || 'Verbindung konnte nicht getestet werden.'
  } finally {
    testing.value = false
  }
}

function save() {
  const next = deepClone(props.site)
  next.sources = {
    ...normalizeSources(next.sources),
    victron: {
      enabled: Boolean(draft.value.enabled),
      host: String(draft.value.host || '').trim(),
      port: Number(draft.value.port) || 1883,
      username: String(draft.value.username || '').trim() || null,
      password: draft.value.password || null,
      tls: Boolean(draft.value.tls),
    },
  }
  emit('save', next)
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Datenquellen"
    subtitle="Ist-Werte direkt vom Cerbo GX lesen – nur lesend, ohne Automatik und ohne Kalibrierung."
    size="lg"
    :saving="saving"
    @close="emit('close')"
  >
    <div class="space-y-4">
      <div class="flex items-start gap-2 rounded-xl border border-line bg-raised/50 p-3 text-[11.5px] leading-relaxed text-muted">
        <AppIcon name="info" :size="15" class="mt-0.5 shrink-0" />
        <span>
          <b class="text-ink">Fronius, Deye, SMA oder Huawei</b> direkt im Heimnetz auslesen: Das stellst du
          je Wechselrichter ein – Karte <b class="text-ink">„Wechselrichter &amp; MPPT“</b> → Kasten
          „Direkt im Heimnetz auslesen“. Dieses Fenster ist nur für Victron (Cerbo GX).
        </span>
      </div>
      <div class="flex items-start gap-2 rounded-xl border border-accent-200 bg-accent-50/70 p-3 text-[11.5px] leading-relaxed text-accent-900 dark:border-accent-800/60 dark:bg-accent-900/15 dark:text-accent-100">
        <AppIcon name="info" :size="15" class="mt-0.5 shrink-0" />
        <span>
          Im Cerbo GX unter Einstellungen → Dienste → „MQTT on LAN“ einschalten.
          SolarSicht verbindet sich mit dem lokalen Broker und liest ausschließlich.
        </span>
      </div>

      <label class="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-raised/50 p-3.5">
        <input v-model="draft.enabled" type="checkbox" class="mt-0.5 h-4 w-4 rounded accent-accent-600" />
        <span>
          <span class="block text-[12.5px] font-semibold text-ink">Victron (Venus OS) als Ist-Quelle verwenden</span>
          <span class="mt-0.5 block text-[11px] leading-relaxed text-faint">
            Ersetzt die HA-Ist-Werte für Wechselrichter und MPPTs, denen unten ein Victron-Gerät zugeordnet ist.
          </span>
        </span>
      </label>

      <div class="grid gap-3 sm:grid-cols-2">
        <label class="block sm:col-span-2">
          <span class="label">Adresse des Cerbo GX / Venus OS</span>
          <input v-model="draft.host" type="text" class="input font-mono text-[12px]" placeholder="z. B. venus.local oder 192.168.0.50" />
          <span class="help">Hostname oder IP im lokalen Netz, ohne http://.</span>
        </label>
        <label class="block">
          <span class="label">Port</span>
          <input v-model.number="draft.port" type="number" min="1" max="65535" class="input" />
        </label>
        <label class="block">
          <span class="label">TLS</span>
          <select v-model="draft.tls" class="select">
            <option :value="false">Aus (Port 1883)</option>
            <option :value="true">An (verschlüsselt)</option>
          </select>
        </label>
        <label class="block">
          <span class="label">Benutzer (optional)</span>
          <input v-model="draft.username" type="text" class="input font-mono text-[12px]" autocomplete="off" />
        </label>
        <label class="block">
          <span class="label">Passwort (optional)</span>
          <input v-model="draft.password" type="password" class="input" autocomplete="new-password" placeholder="wird nicht angezeigt" />
          <span class="help">Wird gespeichert, aber nie über die API zurückgegeben.</span>
        </label>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        <button type="button" class="btn-secondary btn-sm" :disabled="testDisabled" @click="testConnection">
          <AppIcon :name="testing ? 'refresh' : 'activity'" :size="14" :class="testing ? 'animate-spin' : ''" />
          {{ testing ? 'Suche Geräte…' : 'Verbindung testen' }}
        </button>
        <span class="text-[10.5px] text-faint">Discovery dauert bis zu 10 Sekunden.</span>
      </div>

      <p v-if="testError" class="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-[11.5px] leading-relaxed text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
        {{ testError }}
      </p>

      <div v-if="result?.ok" class="rounded-xl border border-accent-300 bg-card p-3 dark:border-accent-800/60">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <p class="text-[12px] font-semibold text-ink">Gefundene Geräte</p>
          <span class="badge-green">Portal {{ result.portal_id }}</span>
        </div>
        <p v-if="!devices.length" class="mt-2 text-[11.5px] text-faint">
          Keine Solarladeregler oder PV-Wechselrichter gefunden. Sind die Geräte im Cerbo GX sichtbar?
        </p>
        <div v-else class="mt-2 space-y-1.5">
          <div v-for="device in devices" :key="`${device.type}-${device.instance}`" class="flex flex-wrap items-center gap-2 rounded-lg border border-line/70 bg-raised/30 px-2.5 py-2">
            <span class="chip shrink-0">{{ device.type === 'pvinverter' ? 'PV-WR' : 'MPPT' }}</span>
            <div class="min-w-0 flex-1">
              <p class="truncate text-[11.5px] font-semibold text-ink">{{ device.name }}</p>
              <p class="text-[9.5px] text-faint">Instanz {{ device.instance }} · {{ device.tracker_count || 0 }} Tracker</p>
            </div>
            <span class="chip shrink-0">{{ device.product_name || 'Venus OS' }}</span>
          </div>
        </div>
        <p class="mt-2 text-[10.5px] leading-relaxed text-faint">
          Die Zuordnung zu Wechselrichtern und MPPTs nimmst du anschließend im Bereich „Wechselrichter &amp; MPPT“ vor.
        </p>
      </div>
    </div>

    <template #footer>
      <button type="button" class="btn-secondary btn-sm" :disabled="saving" @click="emit('close')">Abbrechen</button>
      <button type="button" class="btn-primary btn-sm" :disabled="saving" @click="save">
        <AppIcon v-if="saving" name="refresh" :size="14" class="animate-spin" />
        {{ saving ? 'Speichern…' : 'Speichern' }}
      </button>
    </template>
  </ModalShell>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { useAuthStore } from '@/stores/auth'
import { useSiteStore } from '@/stores/site'
import { toast } from '@/lib/toast'
import { deepClone, nf } from '@/lib/utils'
import { api } from '@/lib/api'
import { normalizeEos } from '@/lib/site'

const { state, saveSite } = useSiteStore()

// ---- Akkudoktor-EOS -------------------------------------------------------
const eosEntity = 'sensor.solarsicht_pv_prognose_eos'
const eosDraft = ref(normalizeEos(state.site?.eos))
const eosSaving = ref(false)
const eosTesting = ref(false)
const eosInfo = ref(null)
const eosResult = ref(null)

const eosDirty = computed(
  () => JSON.stringify(eosDraft.value) !== JSON.stringify(normalizeEos(state.site?.eos)),
)
const inverterChoices = computed(() =>
  (state.site?.inverters || []).map((inv) => ({ id: inv.id, name: inv.name || inv.id })),
)

function toggleEosInverter(id) {
  const ids = new Set(eosDraft.value.inverter_ids)
  if (ids.has(id)) ids.delete(id)
  else ids.add(id)
  eosDraft.value.inverter_ids = [...ids]
}

async function loadEosInfo() {
  if (state.usingMock) return
  try {
    eosInfo.value = await api.get('eos')
    if (eosInfo.value?.last_push) eosResult.value = eosInfo.value.last_push
  } catch {
    eosInfo.value = null
  }
}

async function saveEos() {
  if (!state.site) return
  eosSaving.value = true
  try {
    const next = deepClone(state.site)
    next.eos = normalizeEos(eosDraft.value)
    await saveSite(next)
    eosDraft.value = normalizeEos(state.site?.eos)
    await loadEosInfo()
  } catch (error) {
    toast.error(error?.message || 'EOS-Einstellungen konnten nicht gespeichert werden.')
  } finally {
    eosSaving.value = false
  }
}

async function testEosPush() {
  eosTesting.value = true
  try {
    if (eosDirty.value) await saveEos()
    eosResult.value = await api.post('eos/push', {})
    if (eosResult.value?.ok) toast.success('Prognose an EOS übertragen.')
    else toast.error(eosResult.value?.message || 'EOS hat die Prognose nicht angenommen.')
  } catch (error) {
    eosResult.value = { ok: false, message: error?.message || 'EOS nicht erreichbar.' }
    toast.error(eosResult.value.message)
  } finally {
    eosTesting.value = false
  }
}

const eosConfigJson = computed(() => JSON.stringify({
  pvforecast: {
    provider: 'PVForecastHomeAssistant',
    homeassistant: { entity_id: eosEntity, attribute: 'forecast', datetime_key: 'datetime', value_key: 'watts', value_unit: 'W' },
  },
}, null, 2))
const { state: authState, loadTokens, createToken, deleteToken } = useAuthStore()

const codeTab = ref('curl')
const copied = ref('')
const tokenName = ref('EVCC')
const tokenBusy = ref(false)
const tokenError = ref('')
const newToken = ref(null)

onMounted(() => {
  if (authState.enabled) loadTokens()
  loadEosInfo()
})

async function handleCreateToken() {
  tokenError.value = ''
  if (!tokenName.value.trim()) {
    tokenError.value = 'Bitte einen Namen für den Token angeben.'
    return
  }
  tokenBusy.value = true
  try {
    newToken.value = await createToken(tokenName.value.trim())
    tokenName.value = ''
  } catch (error) {
    tokenError.value = error?.message || 'Token konnte nicht erzeugt werden.'
  } finally {
    tokenBusy.value = false
  }
}

async function handleDeleteToken(id) {
  tokenError.value = ''
  try {
    await deleteToken(id)
    if (newToken.value?.id === id) newToken.value = null
    toast.success('API-Token gelöscht.')
  } catch (error) {
    tokenError.value = error?.message || 'Token konnte nicht gelöscht werden.'
  }
}

function formatTokenDate(value) {
  if (!value) return '–'
  try {
    return new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium' }).format(new Date(value))
  } catch {
    return String(value)
  }
}

const siteName = computed(() => state.site?.name || 'Meine Anlage')
const siteId = computed(() => state.site?.id || 'site_solarsicht')
const inverterSensorList = computed(() =>
  (state.site?.inverters || []).map((inv) => ({
    name: inv.name || 'Wechselrichter',
    entity: `sensor.solarsicht_${slug(inv.name || 'wechselrichter')}_prognose_heute`,
    ac: Number(inv.ac_power_kw || 0),
  })),
)

const centralSensors = [
  { entity: 'sensor.solarsicht_prognose_heute', label: 'Prognose heute', unit: 'kWh', desc: 'Ertragsprognose des aktuellen Tages' },
  { entity: 'sensor.solarsicht_prognose_morgen', label: 'Prognose morgen', unit: 'kWh', desc: 'Ertragsprognose für morgen' },
  { entity: 'sensor.solarsicht_prognose_uebermorgen', label: 'Prognose übermorgen', unit: 'kWh', desc: 'Ertragsprognose für übermorgen' },
  { entity: 'sensor.solarsicht_rest_heute', label: 'Rest heute', unit: 'kWh', desc: 'Noch erwarteter Ertrag bis Tagesende' },
  { entity: 'sensor.solarsicht_spitze_heute', label: 'Spitze heute', unit: 'kW', desc: 'Erwartete Tagesleistungsspitze' },
]

function slug(value) {
  return String(value)
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/ß/g, 'ss')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
}

const baseUrl = 'http://<SOLARSICHT-HOST>:8000'

const loxoneKeys = computed(() => {
  const keys = [
    'prognose_heute_kwh',
    'prognose_morgen_kwh',
    'prognose_uebermorgen_kwh',
    'rest_heute_kwh',
    'spitze_heute_kw',
    'leistung_jetzt_w',
    'leistung_naechste_stunde_w',
    'prognose_heute_min_kwh',
    'prognose_morgen_min_kwh',
    'sonnenstunden_heute',
  ]
  for (const inverter of state.site?.inverters || []) {
    const key = slug(inverter.id)
    keys.push(`inv_${key}_heute_kwh`, `inv_${key}_morgen_kwh`)
  }
  // Ladeempfehlung (immer vorhanden; alle 0, solange der Ladeplan aus ist)
  keys.push(
    'ladeplan_aktiv',
    'ladeplan_aktion',
    'netzladen_empfohlen',
    'akku_entladesperre',
    'auto_laden_empfohlen',
    'akku_ziel_soc',
    'strompreis_jetzt_ct',
    'guenstigstes_fenster_start_h',
  )
  return keys
})

const loxoneCommands = computed(() => loxoneKeys.value.map((key) => `${key}=\\v`).join('\n'))

const loxoneUrl = computed(() => `${baseUrl}/api/loxone?token=<API-TOKEN>`)

const evccYaml = computed(() => `# evcc.yaml – eigener Solar-Forecast von SolarSicht
# UNGETESTET: Das Datenformat ist eine Liste aus
# [{"start": ISO, "end": ISO, "value": W}], stündlich für 48 Stunden.
tariffs:
  - name: solar
    type: custom
    forecast:
      source: http
      uri: "${baseUrl}/api/evcc"
      method: GET
      jq: '.'

# Im Add-on stattdessen die Ingress-URL verwenden; im Standalone-Betrieb
# den API-Token als ?token= anhängen oder einen Bearer-Header setzen.`)

const codeSamples = computed(() => ({
  curl: `# Standalone (Docker/Python): API-Token unter Integrationen erzeugen.
# Add-on: stattdessen die Ingress-Basis aus der Adresszeile verwenden.
BASE="${baseUrl}"
TOKEN="<API-TOKEN>"   # nur bei aktivem Login nötig

curl --fail --silent --show-error \\
  "$BASE/api/forecast" \\
  -H "Accept: application/json" \\
  -H "Authorization: Bearer $TOKEN"

# Historie für einen Zeitraum
curl --fail --silent --show-error \\
  "$BASE/api/history?start=2026-10-28&end=2026-11-25" \\
  -H "Accept: application/json" \\
  -H "Authorization: Bearer $TOKEN"`,
  python: `import requests

BASE = "${baseUrl}"
TOKEN = "<API-TOKEN>"  # im Add-on: Ingress-Token bzw. weglassen

headers = {"Accept": "application/json", "Authorization": f"Bearer {TOKEN}"}
response = requests.get(f"{BASE}/api/forecast", headers=headers, timeout=15)
response.raise_for_status()
data = response.json()

heute = next(d for d in data["daily"] if d["date"] == data["daily"][7]["date"])
print(f"Prognose heute: {heute['pv_energy_kwh']} kWh")
print(f"Klarhimmel:     {heute['pv_energy_kwh_clearsky']} kWh")
print(f"Spitze:         {max(v['pv_power'] for v in data['values']) / 1000:.1f} kW")`,
  ha: `# configuration.yaml – Home Assistant REST-Sensoren
# Im Add-on die Ingress-URL verwenden; im Standalone-Betrieb den API-Token.
rest:
  - resource: "${baseUrl}/api/forecast"
    headers:
      Authorization: "Bearer <API-TOKEN>"
    scan_interval: 900
    sensor:
      - name: "SolarSicht Prognose heute"
        unique_id: solarsicht_prognose_heute
        unit_of_measurement: "kWh"
        device_class: energy
        state_class: total
        value_template: "{{ value_json.daily[7].pv_energy_kwh }}"

      - name: "SolarSicht Prognose morgen"
        unique_id: solarsicht_prognose_morgen
        unit_of_measurement: "kWh"
        device_class: energy
        state_class: total
        value_template: "{{ value_json.daily[8].pv_energy_kwh }}"

      - name: "SolarSicht Spitze heute"
        unique_id: solarsicht_spitze_heute
        unit_of_measurement: "kW"
        device_class: power
        state_class: measurement
        value_template: "{{ (value_json.values | map(attribute='pv_power') | max / 1000) | round(2) }}"`,
}))

const activeCode = computed(() => codeSamples.value[codeTab.value] || '')
const codeTabs = [
  { value: 'curl', label: 'cURL' },
  { value: 'python', label: 'Python' },
  { value: 'ha', label: 'Home Assistant' },
]

const endpoints = [
  { method: 'GET', path: '/api/forecast', desc: '15 Tage × 96 Viertelstunden, inkl. WR- und MPPT-Werten' },
  { method: 'POST', path: '/api/forecast/refresh', desc: 'Prognose sofort neu berechnen' },
  { method: 'GET', path: '/api/history?start=&end=', desc: 'Archivierte Prognose und Ist-Werte' },
  { method: 'GET', path: '/api/compare?days=30', desc: 'Eigene Prognose, Ist und Vergleichsquelle' },
  { method: 'GET', path: '/api/loxone', desc: 'Text für den Loxone Virtuellen HTTP-Eingang' },
  { method: 'GET', path: '/api/evcc', desc: 'Stündlicher Solar-Forecast für evcc (48 h)' },
  { method: 'GET', path: '/api/sources/victron/devices', desc: 'Victron-Geräte und Tracker' },
  { method: 'POST', path: '/api/sources/victron/test', desc: 'Victron-Verbindung testen' },
  { method: 'GET', path: '/api/site', desc: 'Anlagenkonfiguration lesen' },
  { method: 'PUT', path: '/api/site', desc: 'Anlagenkonfiguration vollständig speichern' },
  { method: 'POST', path: '/api/mppt/{id}/snow', desc: 'Manuellen Schnee setzen oder löschen' },
  { method: 'GET', path: '/api/export.xlsx?date=', desc: 'Excel-Export eines Tages' },
  { method: 'POST', path: '/api/auth/login', desc: 'Standalone: mit Passwort anmelden' },
  { method: 'POST', path: '/api/auth/tokens', desc: 'Standalone: API-Token erzeugen (Session nötig)' },
]

async function copyText(text, label = 'Inhalt') {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      const area = document.createElement('textarea')
      area.value = text
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      document.execCommand('copy')
      area.remove()
    }
    copied.value = label
    toast.success(`${label} kopiert.`)
    setTimeout(() => {
      if (copied.value === label) copied.value = ''
    }, 2200)
  } catch {
    toast.error('Kopieren war nicht möglich. Bitte den Text manuell markieren.')
  }
}
</script>

<template>
  <div class="space-y-3.5">
    <section class="card overflow-hidden">
      <div class="relative p-5 sm:p-6">
        <div class="pointer-events-none absolute inset-x-0 top-0 h-32 bg-gradient-to-br from-accent-50/80 via-transparent to-transparent dark:from-accent-900/15" />
        <div class="relative flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div class="max-w-2xl">
            <p class="section-eyebrow">Schnittstellen</p>
            <h2 class="mt-1 text-xl font-semibold tracking-tight text-ink">Integrationen</h2>
            <p class="mt-1.5 text-[12.5px] leading-relaxed text-muted">
              Im Home-Assistant-Add-on läuft SolarSicht hinter dem Ingress. In der Standalone-Installation
              (Docker/Python) schützt ein Login die API. Alle Endpunkte sind relativ – du kannst sie direkt
              in Automatisierungen, EVCC, Node-RED oder eigene Skripte einbinden.
            </p>
          </div>
          <span class="badge-green self-start">
            <span class="h-1.5 w-1.5 rounded-full bg-accent-500" />
            API bereit
          </span>
        </div>

        <div class="relative mt-4 grid gap-2 sm:grid-cols-2">
          <div class="flex items-center justify-between gap-3 rounded-xl border border-line bg-raised/50 p-3">
            <div class="min-w-0">
              <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">Anlagen-ID</p>
              <p class="mt-0.5 truncate font-mono text-[11.5px] text-ink">{{ siteId }}</p>
            </div>
            <button type="button" class="icon-btn h-8 w-8 shrink-0" aria-label="Anlagen-ID kopieren" @click="copyText(siteId, 'Anlagen-ID')">
              <AppIcon :name="copied === 'Anlagen-ID' ? 'check' : 'copy'" :size="15" />
            </button>
          </div>
          <div class="flex items-center justify-between gap-3 rounded-xl border border-line bg-raised/50 p-3">
            <div class="min-w-0">
              <p class="text-[9.5px] font-semibold uppercase tracking-wide text-faint">API-Basis</p>
              <p class="mt-0.5 truncate font-mono text-[11.5px] text-ink">
                ./api/ · {{ authState.enabled ? 'Session/Bearer' : 'Ingress' }}
              </p>
            </div>
            <span class="chip shrink-0">{{ authState.enabled ? 'Token' : 'relativ' }}</span>
          </div>
        </div>
      </div>
    </section>

    <section v-if="authState.enabled" class="card overflow-hidden">
      <div class="flex items-start justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
        <div>
          <h3 class="text-[13px] font-semibold text-ink">API-Token für Integrationen</h3>
          <p class="text-[10.5px] text-faint">
            Für EVCC, Node-RED oder Skripte, die sich nicht über die Weboberfläche anmelden.
          </p>
        </div>
        <span class="badge-green shrink-0">Bearer</span>
      </div>
      <div class="space-y-3 p-4 sm:p-5">
        <p class="text-[11.5px] leading-relaxed text-muted">
          Ein Token gilt nur für den API-Zugriff. Er wird <strong>einmalig angezeigt</strong> – SolarSicht
          speichert ausschließlich einen SHA-256-Hash. Zum Verwalten von Tokens ist eine angemeldete
          Browser-Session nötig.
        </p>

        <div class="flex flex-col gap-2 sm:flex-row">
          <input
            v-model="tokenName"
            class="input input-sm flex-1"
            maxlength="80"
            placeholder="Name, z. B. EVCC"
            :disabled="tokenBusy"
            @keyup.enter="handleCreateToken"
          />
          <button type="button" class="btn-primary btn-sm shrink-0" :disabled="tokenBusy" @click="handleCreateToken">
            <AppIcon :name="tokenBusy ? 'refresh' : 'plus'" :size="14" :class="tokenBusy ? 'animate-spin' : ''" />
            Token erzeugen
          </button>
        </div>

        <div
          v-if="tokenError"
          class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-[11.5px] text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-300"
          role="alert"
        >
          <AppIcon name="alert" :size="14" class="mt-0.5 shrink-0" />
          <span>{{ tokenError }}</span>
        </div>

        <div
          v-if="newToken"
          class="rounded-xl border border-accent-300 bg-accent-50/70 p-3 dark:border-accent-800/60 dark:bg-accent-900/20"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[11.5px] font-semibold text-accent-900 dark:text-accent-200">
              Neuer Token „{{ newToken.name }}“ – jetzt kopieren
            </p>
            <div class="flex gap-1.5">
              <button type="button" class="btn-secondary btn-xs" @click="copyText(newToken.token, 'API-Token')">
                <AppIcon :name="copied === 'API-Token' ? 'check' : 'copy'" :size="12" />
                Kopieren
              </button>
              <button type="button" class="btn-ghost btn-xs" @click="newToken = null">Ausblenden</button>
            </div>
          </div>
          <code class="mt-2 block overflow-x-auto rounded-lg bg-[#0c1711] px-3 py-2 font-mono text-[11px] text-[#d4e7dc]">{{ newToken.token }}</code>
          <p class="mt-2 flex items-start gap-1.5 text-[10.5px] leading-relaxed text-accent-800 dark:text-accent-300">
            <AppIcon name="alert" :size="12" class="mt-0.5 shrink-0" />
            Diesen Token sicher speichern. Nach dem Ausblenden kann er nicht erneut angezeigt werden.
          </p>
        </div>

        <div>
          <p class="mb-1.5 text-[10px] font-semibold uppercase tracking-[0.1em] text-faint">Vorhandene Token</p>
          <p v-if="authState.tokensLoading" class="text-[11.5px] text-faint">Token werden geladen …</p>
          <p v-else-if="!authState.tokens.length" class="rounded-lg border border-dashed border-line px-3 py-3 text-center text-[11.5px] text-faint">
            Noch keine API-Token erzeugt.
          </p>
          <div v-else class="space-y-1.5">
            <div
              v-for="token in authState.tokens"
              :key="token.id"
              class="flex items-center gap-2.5 rounded-lg border border-line/70 bg-raised/30 px-2.5 py-2"
            >
              <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-accent-50 text-accent-700 dark:bg-accent-900/30 dark:text-accent-300">
                <AppIcon name="lock" :size="14" />
              </span>
              <div class="min-w-0 flex-1">
                <p class="truncate text-[11.5px] font-medium text-ink">{{ token.name }}</p>
                <p class="text-[9.5px] text-faint">Erstellt am {{ formatTokenDate(token.created_at) }}</p>
              </div>
              <button
                type="button"
                class="icon-btn h-8 w-8 text-faint hover:text-red-600"
                :aria-label="`Token ${token.name} löschen`"
                :title="`Token ${token.name} löschen`"
                @click="handleDeleteToken(token.id)"
              >
                <AppIcon name="trash" :size="15" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>

    <section v-else class="card p-4 sm:p-5">
      <div class="flex items-start gap-2.5">
        <span class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-raised text-muted">
          <AppIcon name="info" :size="16" />
        </span>
        <div>
          <p class="text-[12.5px] font-semibold text-ink">Kein API-Token nötig</p>
          <p class="mt-0.5 text-[11.5px] leading-relaxed text-muted">
            {{ authState.addon
              ? 'Im Home-Assistant-Add-on übernimmt der Ingress den Zugriff. EVCC & Co. nutzen die Ingress-URL ohne zusätzlichen Bearer-Token.'
              : 'Der Login ist für diese Installation deaktiviert. Die API ist ohne Token erreichbar.' }}
          </p>
        </div>
      </div>
    </section>

    <section class="card overflow-hidden">
      <div class="flex flex-col gap-3 border-b border-line/70 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
        <div>
          <h3 class="text-[13px] font-semibold text-ink">Code-Beispiele</h3>
          <p class="text-[10.5px] text-faint">Platzhalter für Host und API-Token bitte ersetzen</p>
        </div>
        <div class="flex items-center gap-2">
          <div class="segmented" role="group" aria-label="Codebeispiel">
            <button v-for="tab in codeTabs" :key="tab.value" type="button" :aria-pressed="codeTab === tab.value" @click="codeTab = tab.value">
              {{ tab.label }}
            </button>
          </div>
          <button type="button" class="btn-secondary btn-sm" @click="copyText(activeCode, 'Code')">
            <AppIcon :name="copied === 'Code' ? 'check' : 'copy'" :size="14" />
            Kopieren
          </button>
        </div>
      </div>
      <div class="bg-[#0c1711] p-3 sm:p-4">
        <pre class="max-h-[390px] overflow-auto rounded-lg p-2 text-[11.5px] leading-relaxed text-[#d4e7dc]"><code>{{ activeCode }}</code></pre>
      </div>
      <div class="flex items-start gap-2 border-t border-line/70 px-4 py-2.5 text-[10.5px] text-faint sm:px-5">
        <AppIcon name="info" :size="13" class="mt-0.5 shrink-0" />
        <span>
          Im Add-on ist der Ingress-Token kein klassischer API-Schlüssel. Im Standalone-Betrieb ist der
          Bearer-Token ein eigener API-Token, den du hier jederzeit löschen kannst.
        </span>
      </div>
    </section>

    <div class="grid gap-3.5 xl:grid-cols-2">
      <section class="card overflow-hidden">
        <div class="flex flex-wrap items-start justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
          <div>
            <h3 class="text-[13px] font-semibold text-ink">Loxone</h3>
            <p class="text-[10.5px] text-faint">Virtueller HTTP-Eingang, Abfragezyklus 300 s</p>
          </div>
          <span class="badge-green">text/plain</span>
        </div>
        <div class="space-y-3 p-4 sm:p-5">
          <ol class="list-decimal space-y-1.5 pl-4 text-[11.5px] leading-relaxed text-muted">
            <li>Im Loxone Config einen <strong>Virtuellen HTTP-Eingang</strong> anlegen.</li>
            <li>URL: <code class="rounded bg-raised px-1 py-0.5 font-mono text-[10.5px] text-ink">{{ loxoneUrl }}</code></li>
            <li>Abfragezyklus auf <strong>300 s</strong> stellen.</li>
            <li>Je Wert einen <strong>Virtuellen HTTP-Eingang Befehl</strong> anlegen und die Befehlserkennung aus der Liste übernehmen.</li>
          </ol>
          <div class="rounded-xl border border-line bg-[#0c1711] p-3">
            <div class="mb-2 flex items-center justify-between gap-2">
              <span class="text-[10px] font-semibold uppercase tracking-wide text-[#9fb8aa]">Befehlserkennung</span>
              <button type="button" class="btn-secondary btn-xs" @click="copyText(loxoneCommands, 'Loxone-Liste')">
                <AppIcon :name="copied === 'Loxone-Liste' ? 'check' : 'copy'" :size="12" />
                Kopieren
              </button>
            </div>
            <pre class="max-h-64 overflow-auto rounded-lg p-1 font-mono text-[11px] leading-relaxed text-[#d4e7dc]"><code>{{ loxoneCommands }}</code></pre>
          </div>
          <p class="text-[10.5px] leading-relaxed text-faint">
            Bei aktivem Login den API-Token in die URL einsetzen. Im Add-on entfällt der Token,
            weil Home Assistant den Zugriff schützt. Werte werden mit Dezimalpunkt geliefert.
          </p>
        </div>
      </section>

      <section class="card overflow-hidden">
        <div class="flex flex-wrap items-start justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
          <div>
            <h3 class="text-[13px] font-semibold text-ink">evcc</h3>
            <p class="text-[10.5px] text-faint">Eigener Solar-Forecast, stündlich für 48 h</p>
          </div>
          <span class="badge-amber">ungetestet</span>
        </div>
        <div class="space-y-3 p-4 sm:p-5">
          <p class="text-[11.5px] leading-relaxed text-muted">
            <code class="rounded bg-raised px-1 py-0.5 font-mono text-[10.5px] text-ink">GET /api/evcc</code>
            liefert eine Liste <code class="font-mono text-[10.5px]">[{ start, end, value }]</code>
            mit der Leistung in Watt. Das Format ist bewusst schlicht gehalten; die Einbindung in
            evcc ist <strong>ungetestet</strong>.
          </p>
          <div class="rounded-xl border border-line bg-[#0c1711] p-3">
            <div class="mb-2 flex items-center justify-between gap-2">
              <span class="text-[10px] font-semibold uppercase tracking-wide text-[#9fb8aa]">evcc.yaml</span>
              <button type="button" class="btn-secondary btn-xs" @click="copyText(evccYaml, 'evcc-YAML')">
                <AppIcon :name="copied === 'evcc-YAML' ? 'check' : 'copy'" :size="12" />
                Kopieren
              </button>
            </div>
            <pre class="max-h-64 overflow-auto rounded-lg p-1 font-mono text-[11px] leading-relaxed text-[#d4e7dc]"><code>{{ evccYaml }}</code></pre>
          </div>
          <p class="text-[10.5px] leading-relaxed text-faint">
            Host und Token bitte ersetzen. Falls deine evcc-Version ein anderes Schema erwartet,
            kannst du die Antwort mit <code class="font-mono">jq '.'</code> unverändert weiterreichen.
          </p>
        </div>
      </section>
    </div>

    <section class="card overflow-hidden">
      <div class="flex flex-wrap items-start justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
        <div>
          <h3 class="text-[13px] font-semibold text-ink">Akkudoktor-EOS</h3>
          <p class="text-[10.5px] text-faint">PV-Prognose für die EOS-Energieplanung (Akku, E-Auto, Wärmepumpe)</p>
        </div>
        <span class="badge-amber">neu</span>
      </div>
      <div class="grid gap-4 p-4 sm:p-5 lg:grid-cols-2">
        <div class="space-y-3">
          <p class="text-[11.5px] leading-relaxed text-muted">
            EOS plant aus PV-Prognose, Verbrauch und Strompreis, wann Akku und Auto laden.
            SolarSicht liefert dafür die Prognose in 15-Minuten-Schritten (AC-Leistung in Watt).
          </p>

          <label class="flex items-start gap-2.5">
            <input v-model="eosDraft.ha_sensor" type="checkbox" class="mt-0.5 h-4 w-4 rounded accent-accent-600" />
            <span>
              <span class="block text-[12.5px] font-semibold text-ink">Über Home Assistant (empfohlen)</span>
              <span class="block text-[11px] leading-relaxed text-muted">
                Sensor <code class="font-mono text-[10.5px] text-ink">{{ eosEntity }}</code> mit der Prognose als
                Attribut. In EOS als PV-Anbieter <strong>PVForecastHomeAssistant</strong> wählen und diesen Sensor
                eintragen. Braucht „Sensoren in Home Assistant veröffentlichen“.
              </span>
            </span>
          </label>

          <label class="flex items-start gap-2.5">
            <input v-model="eosDraft.push_enabled" type="checkbox" class="mt-0.5 h-4 w-4 rounded accent-accent-600" />
            <span>
              <span class="block text-[12.5px] font-semibold text-ink">Direkt an EOS senden</span>
              <span class="block text-[11px] leading-relaxed text-muted">
                Für Installationen ohne Home Assistant. Nach jeder Aktualisierung schickt SolarSicht die Prognose an
                EOS (Anbieter <strong>PVForecastImport</strong>).
              </span>
            </span>
          </label>
          <div v-if="eosDraft.push_enabled" class="pl-6">
            <span class="mb-1 block text-[11px] font-semibold text-muted">EOS-Adresse</span>
            <input v-model="eosDraft.url" type="text" class="input font-mono text-[12px]" placeholder="z. B. http://eos-host:8503" />
          </div>

          <div v-if="inverterChoices.length > 1">
            <span class="mb-1 block text-[11px] font-semibold text-muted">Welche Wechselrichter? (leer = ganze Anlage)</span>
            <div class="flex flex-wrap gap-2">
              <label
                v-for="inv in inverterChoices"
                :key="inv.id"
                class="flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-[11.5px]"
              >
                <input
                  type="checkbox"
                  class="h-3.5 w-3.5 accent-accent-600"
                  :checked="eosDraft.inverter_ids.includes(inv.id)"
                  @change="toggleEosInverter(inv.id)"
                />
                {{ inv.name }}
              </label>
            </div>
          </div>

          <div>
            <span class="mb-1 block text-[11px] font-semibold text-muted">Zeitraum</span>
            <select v-model.number="eosDraft.horizon_hours" class="input w-auto text-[12px]">
              <option :value="24">24 Stunden</option>
              <option :value="48">48 Stunden</option>
              <option :value="72">72 Stunden</option>
            </select>
          </div>

          <div class="flex flex-wrap gap-2 pt-1">
            <button type="button" class="btn-primary btn-sm" :disabled="eosSaving || !eosDirty" @click="saveEos">
              {{ eosSaving ? 'Speichert …' : 'Speichern' }}
            </button>
            <button
              v-if="eosDraft.push_enabled"
              type="button"
              class="btn-secondary btn-sm"
              :disabled="eosTesting || !eosDraft.url"
              @click="testEosPush"
            >
              {{ eosTesting ? 'Sendet …' : 'Jetzt an EOS senden' }}
            </button>
          </div>
          <p
            v-if="eosResult"
            class="rounded-lg px-3 py-2 text-[11px]"
            :class="eosResult.ok ? 'bg-accent-50 text-accent-800 dark:bg-accent-900/25 dark:text-accent-300' : 'bg-red-50 text-red-700 dark:bg-red-900/25 dark:text-red-300'"
          >
            {{ eosResult.message }}
            <span v-if="eosResult.ok"> {{ eosResult.points }} Werte, {{ nf(eosResult.energy_kwh, 1) }} kWh.</span>
          </p>
        </div>

        <div class="space-y-3">
          <p v-if="eosInfo" class="text-[11.5px] text-muted">
            Aktuell gehen <strong>{{ eosInfo.points }}</strong> Viertelstunden-Werte mit zusammen
            <strong>{{ nf(eosInfo.energy_kwh, 1) }} kWh</strong> an EOS.
          </p>
          <div class="rounded-xl border border-line bg-[#0c1711] p-3">
            <div class="mb-2 flex items-center justify-between gap-2">
              <span class="text-[10px] font-semibold uppercase tracking-wide text-[#9fb8aa]">EOS-Konfiguration (Auszug)</span>
              <button type="button" class="btn-secondary btn-xs" @click="copyText(eosConfigJson, 'EOS-Konfiguration')">
                <AppIcon :name="copied === 'EOS-Konfiguration' ? 'check' : 'copy'" :size="12" />
                Kopieren
              </button>
            </div>
            <pre class="max-h-64 overflow-auto rounded-lg p-1 font-mono text-[11px] leading-relaxed text-[#d4e7dc]"><code>{{ eosConfigJson }}</code></pre>
          </div>
          <p class="text-[10.5px] leading-relaxed text-faint">
            In EOS unter Konfiguration → PV-Prognose den Anbieter wählen. EOS schaltet selbst nichts und SolarSicht
            auch nicht: Beide liefern nur Daten und Pläne.
          </p>
        </div>
      </div>
    </section>

    <div class="grid gap-3.5 xl:grid-cols-2">
      <section class="card overflow-hidden">
        <div class="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
          <div>
            <h3 class="text-[13px] font-semibold text-ink">Home-Assistant-Sensoren</h3>
            <p class="text-[10.5px] text-faint">Von SolarSicht bereitgestellte Entitäten</p>
          </div>
          <span class="badge-green">automatisch</span>
        </div>
        <div class="p-4">
          <p class="mb-2 text-[10px] font-semibold uppercase tracking-[0.1em] text-faint">Zentrale Sensoren</p>
          <div class="space-y-1.5">
            <div v-for="sensor in centralSensors" :key="sensor.entity" class="flex items-center gap-2.5 rounded-lg border border-line/70 bg-raised/30 px-2.5 py-2">
              <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-accent-50 text-accent-700 dark:bg-accent-900/30 dark:text-accent-300">
                <AppIcon name="bolt" :size="14" />
              </span>
              <div class="min-w-0 flex-1">
                <p class="truncate font-mono text-[10.5px] text-ink">{{ sensor.entity }}</p>
                <p class="truncate text-[9.5px] text-faint">{{ sensor.desc }}</p>
              </div>
              <span class="chip shrink-0">{{ sensor.unit }}</span>
            </div>
          </div>

          <p class="mb-2 mt-4 text-[10px] font-semibold uppercase tracking-[0.1em] text-faint">Je Wechselrichter</p>
          <div class="space-y-1.5">
            <div v-for="sensor in inverterSensorList" :key="sensor.entity" class="flex items-center gap-2.5 rounded-lg border border-line/70 bg-raised/30 px-2.5 py-2">
              <span class="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-sky-50 text-sky-700 dark:bg-sky-900/30 dark:text-sky-300">
                <AppIcon name="inverter" :size="14" />
              </span>
              <div class="min-w-0 flex-1">
                <p class="truncate font-mono text-[10.5px] text-ink">{{ sensor.entity }}</p>
                <p class="truncate text-[9.5px] text-faint">{{ sensor.name }} · {{ nf(sensor.ac, 1) }} kW AC</p>
              </div>
              <span class="chip shrink-0">kWh</span>
            </div>
          </div>
          <p class="mt-3 flex items-start gap-1.5 text-[10px] leading-relaxed text-faint">
            <AppIcon name="info" :size="12" class="mt-0.5 shrink-0" />
            Die genauen Entity-IDs legt Home Assistant beim Anlegen fest. Prüfe sie in Entwicklerwerkzeuge → Zustände.
          </p>
        </div>
      </section>

      <section class="card overflow-hidden">
        <div class="flex items-center justify-between gap-3 border-b border-line/70 px-4 py-3 sm:px-5">
          <div>
            <h3 class="text-[13px] font-semibold text-ink">API-Endpunkte</h3>
            <p class="text-[10.5px] text-faint">Alle unterhalb der Ingress-Basis</p>
          </div>
          <span class="chip">JSON</span>
        </div>
        <div class="divide-y divide-line/60">
          <div v-for="endpoint in endpoints" :key="endpoint.method + endpoint.path" class="flex items-start gap-2.5 px-4 py-2.5">
            <span
              class="mt-0.5 w-11 shrink-0 rounded-md px-1.5 py-0.5 text-center text-[8.5px] font-bold tracking-wide"
              :class="endpoint.method === 'GET'
                ? 'bg-emerald-50 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300'
                : endpoint.method === 'POST'
                  ? 'bg-amber-50 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300'
                  : 'bg-sky-50 text-sky-700 dark:bg-sky-900/30 dark:text-sky-300'"
            >{{ endpoint.method }}</span>
            <div class="min-w-0 flex-1">
              <p class="truncate font-mono text-[10.5px] text-ink">{{ endpoint.path }}</p>
              <p class="text-[9.5px] leading-relaxed text-faint">{{ endpoint.desc }}</p>
            </div>
          </div>
        </div>
        <div class="flex items-center justify-between gap-2 border-t border-line/70 px-4 py-3">
          <span class="text-[10px] text-faint">Standort: {{ siteName }}</span>
          <button type="button" class="btn-ghost btn-xs" @click="copyText('api/forecast', 'Endpunkt')">
            <AppIcon name="copy" :size="12" />
            api/forecast
          </button>
        </div>
      </section>
    </div>

    <div class="flex items-start gap-3 rounded-xl border border-accent-200/60 bg-accent-50/60 p-3.5 dark:border-accent-800/50 dark:bg-accent-900/15">
      <span class="mt-0.5 text-accent-700 dark:text-accent-300"><AppIcon name="code" :size="17" /></span>
      <p class="text-[11.5px] leading-relaxed text-muted">
        Tipp für EVCC, ioBroker oder Node-RED: Der Endpunkt <code class="rounded bg-card px-1 py-0.5 font-mono text-[10.5px]">api/forecast</code>
        liefert bereits alle Tages- und Leistungswerte. Für einen schlanken Sensor genügt <code class="rounded bg-card px-1 py-0.5 font-mono text-[10.5px]">daily[7].pv_energy_kwh</code>.
        Bei aktivem Login den Header <code class="rounded bg-card px-1 py-0.5 font-mono text-[10.5px]">Authorization: Bearer &lt;API-TOKEN&gt;</code> mitsenden.
      </p>
    </div>
  </div>
</template>

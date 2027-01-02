<script setup>
import { computed, ref, watch } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import { api } from '@/lib/api'
import { toast } from '@/lib/toast'
import { formatDateNumeric, nf } from '@/lib/utils'

const props = defineProps({
  open: { type: Boolean, default: false },
  inverters: { type: Array, default: () => [] },
})
const emit = defineEmits(['close', 'imported'])

const MODES = [
  { value: 'auto', label: 'Automatisch erkennen' },
  { value: 'daily_kwh', label: 'Tagesertrag in kWh (eine Zeile je Tag)' },
  { value: 'power_w', label: 'Leistungskurve in W' },
  { value: 'power_kw', label: 'Leistungskurve in kW' },
  { value: 'counter_kwh', label: 'Zählerstand in kWh' },
]

const fileName = ref('')
const csvText = ref('')
const mode = ref('auto')
const mapping = ref({}) // inverter_id -> Spaltenindex ('' = nicht einlesen)
const overwrite = ref(true)
const preview = ref(null)
const error = ref('')
const busy = ref(false)

watch(() => props.open, (open) => {
  if (open) return
  fileName.value = ''
  csvText.value = ''
  preview.value = null
  error.value = ''
  mapping.value = {}
})

function mappingList() {
  return Object.entries(mapping.value)
    .filter(([, column]) => column !== '' && column !== null && column !== undefined)
    .map(([inverter_id, column]) => ({ inverter_id, column: Number(column) }))
}

async function readFile(file) {
  const buffer = await file.arrayBuffer()
  let text = new TextDecoder('utf-8').decode(buffer)
  // Exporte aus Windows-Programmen sind oft noch Windows-1252 (Umlaute kaputt)
  if (text.includes('�')) text = new TextDecoder('windows-1252').decode(buffer)
  return text
}

async function onFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (file.size > 8 * 1024 * 1024) {
    error.value = 'Die Datei ist zu groß (höchstens 8 MB).'
    return
  }
  fileName.value = file.name
  csvText.value = await readFile(file)
  mapping.value = Object.fromEntries(props.inverters.map((inv) => [inv.id, '']))
  await runPreview(true)
}

async function runPreview(autoMap = false) {
  if (!csvText.value) return
  busy.value = true
  error.value = ''
  try {
    let result = await api.post('actuals/import/preview', { csv: csvText.value, mode: mode.value, mapping: mappingList() }, { timeout: 30000 })
    if (autoMap && result.columns?.length && props.inverters.length) {
      // Vorschlag: Spalten der Reihe nach den Wechselrichtern zuordnen, nur wenn es eindeutig passt
      const numeric = result.columns.filter((column) => column.numeric_share >= 0.5)
      const next = Object.fromEntries(props.inverters.map((inv) => [inv.id, '']))
      if (props.inverters.length === 1 && numeric.length) next[props.inverters[0].id] = numeric[0].index
      else if (numeric.length === props.inverters.length) props.inverters.forEach((inv, i) => { next[inv.id] = numeric[i].index })
      if (Object.values(next).some((column) => column !== '')) {
        mapping.value = next
        result = await api.post('actuals/import/preview', { csv: csvText.value, mode: mode.value, mapping: mappingList() }, { timeout: 30000 })
      }
    }
    preview.value = result
  } catch (err) {
    preview.value = null
    error.value = err?.message || 'Die Datei konnte nicht gelesen werden.'
  } finally {
    busy.value = false
  }
}

const columns = computed(() => preview.value?.columns || [])
const results = computed(() => preview.value?.results || [])
const dayRows = computed(() => {
  const map = new Map()
  for (const result of results.value) {
    for (const day of result.days) {
      const row = map.get(day.date) || { date: day.date, today: day.today, values: {} }
      row.values[result.inverter_id] = day
      map.set(day.date, row)
    }
  }
  return [...map.values()].sort((a, b) => a.date.localeCompare(b.date))
})
const existingCount = computed(() => dayRows.value.reduce(
  (sum, row) => sum + Object.values(row.values).filter((day) => day.existing_kwh !== null && day.existing_kwh !== undefined).length,
  0,
))
const hasToday = computed(() => dayRows.value.some((row) => row.today))
const canApply = computed(() => results.value.length > 0 && dayRows.value.length > 0 && !busy.value)

async function apply() {
  busy.value = true
  error.value = ''
  try {
    const result = await api.post('actuals/import/apply', {
      csv: csvText.value, mode: mode.value, mapping: mappingList(), overwrite: overwrite.value,
    }, { timeout: 30000 })
    toast.success(`${result.written} Tageswerte übernommen${result.kept ? `, ${result.kept} vorhandene behalten` : ''}.`)
    emit('imported')
    emit('close')
  } catch (err) {
    error.value = err?.message || 'Übernehmen hat nicht geklappt.'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Ist-Werte aus CSV einlesen"
    subtitle="Für Anlagen ohne Home Assistant: Export aus der Wechselrichter-App oder dem Portal einlesen. Daraus wird je Tag der Ertrag in kWh."
    size="xl"
    :saving="busy"
    @close="emit('close')"
  >
    <div class="space-y-4">
      <div class="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-raised/40 p-3.5">
        <label class="btn-secondary btn-sm cursor-pointer">
          <AppIcon name="download" :size="14" class="rotate-180" />
          CSV-Datei wählen
          <input type="file" accept=".csv,.txt,text/csv,text/plain" class="sr-only" @change="onFile">
        </label>
        <span class="text-[12px] text-muted">{{ fileName || 'Noch keine Datei gewählt.' }}</span>
        <span v-if="preview" class="text-[11px] text-faint">
          {{ preview.rows }} Zeilen · Trennzeichen „{{ preview.delimiter }}“ · Zeitspalte „{{ preview.time_column.name }}“
        </span>
      </div>

      <div v-if="error" class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50/80 p-3 text-[12px] text-red-700 dark:border-red-900/50 dark:bg-red-950/25 dark:text-red-300">
        <AppIcon name="alert" :size="16" class="mt-0.5 shrink-0" />
        <span>{{ error }}</span>
      </div>

      <template v-if="preview">
        <div class="grid gap-3 sm:grid-cols-2">
          <label class="block">
            <span class="label">Was steht in den Spalten?</span>
            <select v-model="mode" class="select" @change="runPreview()">
              <option v-for="item in MODES" :key="item.value" :value="item.value">{{ item.label }}</option>
            </select>
            <span class="mt-1 block text-[10.5px] leading-relaxed text-faint">„Automatisch“: nur Datum → Tagesertrag; mit Uhrzeit → Leistung (W, bzw. kW wenn alle Werte unter 100).</span>
          </label>
          <div class="space-y-2">
            <span class="label">Welche Spalte gehört zu welchem Wechselrichter?</span>
            <label v-for="inv in inverters" :key="inv.id" class="flex items-center gap-2">
              <span class="w-40 shrink-0 truncate text-[12px] text-ink">{{ inv.name }}</span>
              <select v-model="mapping[inv.id]" class="select input-sm" @change="runPreview()">
                <option value="">– nicht einlesen –</option>
                <option v-for="column in columns" :key="column.index" :value="column.index">{{ column.name }}</option>
              </select>
            </label>
          </div>
        </div>

        <div v-if="preview.sample?.length" class="overflow-x-auto rounded-lg border border-line">
          <table class="w-full text-[11px]">
            <thead class="bg-raised/60 text-faint">
              <tr><th v-for="(name, i) in preview.header" :key="i" class="px-2 py-1 text-left font-medium">{{ name }}</th></tr>
            </thead>
            <tbody>
              <tr v-for="(row, r) in preview.sample" :key="r" class="border-t border-line/60">
                <td v-for="(cell, c) in row" :key="c" class="px-2 py-1 tabular-nums text-muted">{{ cell }}</td>
              </tr>
            </tbody>
          </table>
          <p class="px-2 py-1 text-[10px] text-faint">Die ersten Zeilen der Datei, zur Kontrolle.</p>
        </div>

        <div v-if="results.length">
          <p class="mb-1.5 text-[12px] font-semibold text-ink">
            Ergebnis: {{ dayRows.length }} {{ dayRows.length === 1 ? 'Tag' : 'Tage' }}
            <span class="font-normal text-faint">· {{ results.map((r) => `${r.inverter_name}: ${r.mode_label}`).join(' · ') }}</span>
          </p>
          <div class="max-h-72 overflow-auto rounded-lg border border-line">
            <table class="w-full text-[11.5px]">
              <thead class="sticky top-0 bg-raised text-faint">
                <tr>
                  <th class="px-2 py-1 text-left font-medium">Tag</th>
                  <th v-for="r in results" :key="r.inverter_id" class="px-2 py-1 text-right font-medium">{{ r.inverter_name }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in dayRows" :key="row.date" class="border-t border-line/60">
                  <td class="px-2 py-1 text-muted">{{ formatDateNumeric(row.date) }}<span v-if="row.today" class="ml-1 text-amber-600">(heute)</span></td>
                  <td v-for="r in results" :key="r.inverter_id" class="px-2 py-1 text-right tabular-nums text-ink">
                    <template v-if="row.values[r.inverter_id]">
                      {{ nf(row.values[r.inverter_id].kwh, 2) }} kWh
                      <span v-if="row.values[r.inverter_id].existing_kwh !== null && row.values[r.inverter_id].existing_kwh !== undefined" class="block text-[10px] text-faint">
                        bisher {{ nf(row.values[r.inverter_id].existing_kwh, 2) }}
                      </span>
                    </template>
                    <span v-else class="text-faint">–</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <label v-if="existingCount" class="mt-2 flex items-center gap-2 text-[12px] text-ink">
            <input v-model="overwrite" type="checkbox">
            Vorhandene Werte überschreiben ({{ existingCount === 1 ? 'einen Tageswert' : `${existingCount} Tageswerte` }} gibt es schon)
          </label>
          <p v-if="hasToday" class="mt-1 text-[11px] text-amber-700 dark:text-amber-300">
            Der heutige Tag ist vermutlich noch nicht fertig. Am besten am Abend einlesen oder die Datei später noch einmal laden.
          </p>
          <p class="mt-1 text-[11px] leading-relaxed text-faint">
            Verglichen werden nur Tage, für die SolarSicht damals auch eine Prognose gespeichert hat. Ältere Tage landen trotzdem im Verlauf.
          </p>
        </div>
        <p v-else class="text-[12px] text-muted">Wähle oben für mindestens einen Wechselrichter die passende Spalte.</p>
      </template>

      <div v-else class="rounded-xl border border-line bg-raised/30 p-3.5 text-[11.5px] leading-relaxed text-muted">
        Geeignet sind fast alle Exporte mit einer Datums- bzw. Zeitspalte und einer Spalte mit Zahlen, zum Beispiel
        „Datum;Ertrag (kWh)“ je Tag oder „Zeit;Leistung (W)“ alle 5 bis 15 Minuten. Deutsche Zahlen mit Komma und
        Vorspann-Zeilen über der Tabelle sind kein Problem. Es wird erst gespeichert, wenn du auf „Übernehmen“ klickst.
      </div>
    </div>

    <template #footer>
      <span />
      <div class="flex items-center gap-2">
        <button type="button" class="btn-secondary btn-sm" :disabled="busy" @click="emit('close')">Abbrechen</button>
        <button type="button" class="btn-primary btn-sm" :disabled="!canApply" @click="apply">
          <AppIcon v-if="busy" name="refresh" :size="14" class="animate-spin" />
          Übernehmen
        </button>
      </div>
    </template>
  </ModalShell>
</template>

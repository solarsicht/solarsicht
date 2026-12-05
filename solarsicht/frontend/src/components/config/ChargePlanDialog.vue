<script setup>
import { computed, ref } from 'vue'
import ModalShell from '@/components/ModalShell.vue'
import AppIcon from '@/components/AppIcon.vue'
import { COUNTRY_DEFAULTS, defaultBattery, defaultEnergy, normalizeBattery, normalizeEnergy } from '@/lib/planning'
import { deepClone } from '@/lib/utils'
import { normalizeChargePlan } from '@/lib/chargePlan'

const props = defineProps({
  open: { type: Boolean, default: false },
  site: { type: Object, required: true },
  saving: { type: Boolean, default: false },
})
const emit = defineEmits(['close', 'save'])

const country = ref(props.site.energy?.country || props.site.energy?.tariff?.country || 'AT')
const energy = ref(normalizeEnergy(
  props.site.energy || defaultEnergy(country.value),
  country.value,
))
const battery = ref(normalizeBattery(props.site.battery || defaultBattery(country.value)))
const chargePlan = ref(normalizeChargePlan(props.site.charge_plan))
const socMinPct = ref(Math.round(Number(battery.value.soc_min ?? 0.05) * 100))
const roundtripPct = ref(Math.round(Number(energy.value.price_strategy?.roundtrip_efficiency ?? 0.9) * 100))
const error = ref('')

const tariff = computed(() => energy.value.tariff || {})
const strategy = computed(() => energy.value.price_strategy || {})
const defaults = computed(() => COUNTRY_DEFAULTS[country.value] || COUNTRY_DEFAULTS.AT)
const dynamic = computed(() => tariff.value.type === 'dynamic')

function setCountry() {
  const selected = COUNTRY_DEFAULTS[country.value] || COUNTRY_DEFAULTS.AT
  energy.value.country = country.value
  energy.value.tariff.country = country.value
  if (!dynamic.value) {
    energy.value.tariff.retail_ct_kwh = selected.retail_ct_kwh
    energy.value.tariff.feed_in_ct_kwh = selected.feed_in_ct_kwh
  }
  energy.value.tariff.dynamic_markup_ct_kwh = selected.dynamic_markup_ct_kwh
  energy.value.tariff.dynamic_vat_pct = selected.dynamic_vat_pct
  energy.value.tariff.dynamic_grid_fees_ct_kwh = selected.dynamic_grid_fees_ct_kwh
  energy.value.tariff.dynamic_base_fee_eur_month = selected.dynamic_base_fee_eur_month
  energy.value.tariff.feed_in_deduction_ct_kwh = selected.feed_in_deduction_ct_kwh
}

function setEvMode() {
  chargePlan.value.ev_mode = 'pv_first_cheap'
}

function save() {
  error.value = ''
  if (chargePlan.value.enabled && Number(battery.value.usable_kwh || battery.value.capacity_kwh || 0) <= 0) {
    error.value = 'Bitte trage für den Ladeplan eine nutzbare Akku-Kapazität ein.'
    return
  }
  if (chargePlan.value.ev_enabled && !(Number(chargePlan.value.ev_energy_kwh) > 0)) {
    error.value = 'Bitte trage den Energiebedarf je E-Auto-Ladung ein.'
    return
  }
  const next = deepClone(props.site)
  const selectedCountry = country.value
  const nextEnergy = normalizeEnergy({
    ...energy.value,
    country: selectedCountry,
    tariff: {
      ...energy.value.tariff,
      country: selectedCountry,
    },
    price_strategy: {
      ...energy.value.price_strategy,
      roundtrip_efficiency: Math.max(0.5, Math.min(1, Number(roundtripPct.value) / 100)),
    },
    ev: {
      ...energy.value.ev,
      present: chargePlan.value.ev_enabled ? true : energy.value.ev?.present,
      cheapest_hours: chargePlan.value.ev_enabled ? true : energy.value.ev?.cheapest_hours,
      plugged_from: chargePlan.value.ev_arrival,
      plugged_to: chargePlan.value.ev_departure,
    },
  }, selectedCountry)
  const nextBattery = normalizeBattery({
    ...battery.value,
    soc_min: Math.max(0, Math.min(0.2, Number(socMinPct.value) / 100)),
    enabled: battery.value.enabled || Number(battery.value.capacity_kwh) > 0,
  })
  if (nextBattery.usable_kwh !== null && Number(nextBattery.usable_kwh) > Number(nextBattery.capacity_kwh)) {
    error.value = 'Die nutzbare Kapazität darf nicht größer als die Gesamtkapazität sein.'
    return
  }
  next.energy = nextEnergy
  next.battery = nextBattery
  next.charge_plan = normalizeChargePlan(chargePlan.value)
  next.charge_plan.ev_arrival = nextEnergy.ev.plugged_from
  next.charge_plan.ev_departure = nextEnergy.ev.plugged_to
  emit('save', next)
}
</script>

<template>
  <ModalShell
    :open="open"
    title="Strompreis & Laden"
    subtitle="SolarSicht berechnet nur einen Plan und stellt Empfehlungen bereit. Es schaltet keine Geräte."
    size="xl"
    :saving="saving"
    @close="emit('close')"
  >
    <form id="charge-plan-form" class="space-y-5" @submit.prevent="save">
      <div class="rounded-xl border border-line bg-raised/50 p-4">
        <label class="flex cursor-pointer items-start gap-3">
          <input
            v-model="chargePlan.enabled"
            type="checkbox"
            class="mt-0.5 h-4 w-4 rounded border-line text-accent-600 focus:ring-accent-500"
          />
          <span>
            <span class="block text-[13px] font-semibold text-ink">Täglichen Ladeplan einschalten</span>
            <span class="mt-0.5 block text-[11.5px] leading-relaxed text-muted">
              Standardmäßig aus. Der Plan erscheint nach jeder Prognose und wenn die
              Day-Ahead-Preise für morgen da sind (ca. 13–14 Uhr).
            </span>
          </span>
        </label>
      </div>

      <div
        v-if="error"
        class="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 p-3 text-[12px] leading-relaxed text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-300"
        role="alert"
      >
        <AppIcon name="alert" :size="15" class="mt-0.5 shrink-0" />
        <span>{{ error }}</span>
      </div>

      <section class="space-y-3">
        <div class="flex items-center gap-2">
          <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-accent-50 text-accent-700 dark:bg-accent-900/30 dark:text-accent-300">
            <AppIcon name="bolt" :size="15" />
          </span>
          <div>
            <h3 class="text-[13px] font-semibold text-ink">Tarif</h3>
            <p class="text-[10.5px] text-faint">Wie in der Planung: Festpreis oder dynamischer Stundentarif.</p>
          </div>
        </div>
        <div class="grid gap-3 sm:grid-cols-3">
          <div>
            <label class="label" for="cp-country">Land</label>
            <select id="cp-country" v-model="country" class="input" @change="setCountry">
              <option value="AT">Österreich (AT)</option>
              <option value="DE">Deutschland (DE)</option>
            </select>
          </div>
          <div>
            <label class="label" for="cp-tariff">Tarifart</label>
            <select id="cp-tariff" v-model="tariff.type" class="input">
              <option value="fixed">Festpreis</option>
              <option value="dynamic">Dynamisch (Börsenpreis)</option>
            </select>
          </div>
          <div v-if="!dynamic">
            <label class="label" for="cp-retail">Arbeitspreis (ct/kWh)</label>
            <input id="cp-retail" v-model.number="tariff.retail_ct_kwh" type="number" min="5" max="80" step="0.1" class="input" />
          </div>
        </div>
        <div v-if="dynamic" class="grid gap-3 sm:grid-cols-4">
          <div>
            <label class="label" for="cp-markup">Aufschlag netto (ct/kWh)</label>
            <input id="cp-markup" v-model.number="tariff.dynamic_markup_ct_kwh" type="number" min="0" max="20" step="0.1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-vat">MwSt. (%)</label>
            <input id="cp-vat" v-model.number="tariff.dynamic_vat_pct" type="number" min="0" max="30" step="0.5" class="input" />
          </div>
          <div>
            <label class="label" for="cp-fees">Netz + Abgaben (ct/kWh)</label>
            <input id="cp-fees" v-model.number="tariff.dynamic_grid_fees_ct_kwh" type="number" min="0" max="50" step="0.1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-base">Grundgebühr (€/Monat)</label>
            <input id="cp-base" v-model.number="tariff.dynamic_base_fee_eur_month" type="number" min="0" max="100" step="0.5" class="input" />
          </div>
        </div>
        <p class="text-[10.5px] leading-relaxed text-faint">
          Die Aufschläge sind Annahmen und im Formular änderbar. Endpreis =
          (Börsenpreis + Aufschlag) × (1 + MwSt.) + Netz/Abgaben.
        </p>
      </section>

      <section class="space-y-3 border-t border-line/70 pt-4">
        <div class="flex items-center gap-2">
          <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-50 text-sky-700 dark:bg-sky-900/30 dark:text-sky-300">
            <AppIcon name="activity" :size="15" />
          </span>
          <div>
            <h3 class="text-[13px] font-semibold text-ink">Akku</h3>
            <p class="text-[10.5px] text-faint">Nutzbare Kapazität, Leistungsgrenzen und Alterung.</p>
          </div>
        </div>
        <div class="grid gap-3 sm:grid-cols-3">
          <div>
            <label class="label" for="cp-capacity">Kapazität gesamt (kWh)</label>
            <input id="cp-capacity" v-model.number="battery.capacity_kwh" type="number" min="0" max="100" step="0.5" class="input" />
          </div>
          <div>
            <label class="label" for="cp-usable">Davon nutzbar (kWh)</label>
            <input id="cp-usable" v-model.number="battery.usable_kwh" type="number" min="0" max="100" step="0.5" class="input" placeholder="leer = aus SOC-Fenster" />
          </div>
          <div>
            <label class="label" for="cp-soc-min">Min-SOC (%)</label>
            <input id="cp-soc-min" v-model.number="socMinPct" type="number" min="0" max="20" step="1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-charge-kw">Max. Ladeleistung (kW)</label>
            <input id="cp-charge-kw" v-model.number="battery.max_charge_kw" type="number" min="0" max="30" step="0.1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-discharge-kw">Max. Entladeleistung (kW)</label>
            <input id="cp-discharge-kw" v-model.number="battery.max_discharge_kw" type="number" min="0" max="30" step="0.1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-roundtrip">Wirkungsgrad hin+zurück (%)</label>
            <input id="cp-roundtrip" v-model.number="roundtripPct" type="number" min="50" max="100" step="1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-wear">Verschleiß (ct/kWh netzgeladen)</label>
            <input id="cp-wear" v-model.number="strategy.battery_wear_ct_kwh" type="number" min="0" max="20" step="0.1" class="input" />
          </div>
          <div class="sm:col-span-2">
            <label class="label" for="cp-battery-soc">HA-Sensor Akku-SOC (optional)</label>
            <input id="cp-battery-soc" v-model="chargePlan.battery_soc_entity" type="text" class="input" placeholder="sensor.akku_soc" />
          </div>
        </div>
        <div>
          <label class="label" for="cp-house-load">HA-Sensor Hausverbrauch (optional)</label>
          <input id="cp-house-load" v-model="chargePlan.household_power_entity" type="text" class="input" placeholder="sensor.hausverbrauch_leistung" />
          <p class="mt-1 text-[10.5px] leading-relaxed text-faint">
            Leistung in W/kW oder ein Energiezähler in Wh/kWh. SolarSicht bildet daraus
            das mittlere Lastprofil der letzten 14 Tage je Stunde und Wochentag. Ohne
            Sensor gilt das Standardprofil aus dem Jahresverbrauch. Bitte ohne
            E-Auto-Ladung verwenden, sonst zählt der Plan sie doppelt.
          </p>
        </div>
      </section>

      <section class="space-y-3 border-t border-line/70 pt-4">
        <div class="flex items-center gap-2">
          <span class="flex h-7 w-7 items-center justify-center rounded-lg bg-violet-50 text-violet-700 dark:bg-violet-900/30 dark:text-violet-300">
            <AppIcon name="power" :size="15" />
          </span>
          <div>
            <h3 class="text-[13px] font-semibold text-ink">E-Auto (optional)</h3>
            <p class="text-[10.5px] text-faint">PV zuerst, den Rest in den günstigsten Stunden des Standfensters.</p>
          </div>
        </div>
        <label class="flex cursor-pointer items-start gap-3 rounded-xl border border-line/80 bg-raised/40 p-3">
          <input
            v-model="chargePlan.ev_enabled"
            type="checkbox"
            class="mt-0.5 h-4 w-4 rounded border-line text-accent-600 focus:ring-accent-500"
          />
          <span>
            <span class="block text-[12px] font-semibold text-ink">E-Auto im Ladeplan berücksichtigen</span>
            <span class="mt-0.5 block text-[10.5px] leading-relaxed text-muted">
              Das Auto lädt typischerweise zu Hause. Der Plan verschiebt nur die
              Netzladung; er startet keine Wallbox.
            </span>
          </span>
        </label>
        <div v-if="chargePlan.ev_enabled" class="grid gap-3 sm:grid-cols-3">
          <div>
            <label class="label" for="cp-ev-arrival">Ankunft</label>
            <input id="cp-ev-arrival" v-model="chargePlan.ev_arrival" type="time" class="input" />
          </div>
          <div>
            <label class="label" for="cp-ev-departure">Abfahrt</label>
            <input id="cp-ev-departure" v-model="chargePlan.ev_departure" type="time" class="input" />
          </div>
          <div>
            <label class="label" for="cp-ev-energy">Bedarf je Ladung (kWh)</label>
            <input id="cp-ev-energy" v-model.number="chargePlan.ev_energy_kwh" type="number" min="0" max="200" step="1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-ev-soc">HA-Sensor Auto-SOC (optional)</label>
            <input id="cp-ev-soc" v-model="chargePlan.ev_soc_entity" type="text" class="input" placeholder="sensor.auto_soc" />
          </div>
          <div>
            <label class="label" for="cp-ev-battery">Akkugröße Auto (kWh)</label>
            <input id="cp-ev-battery" v-model.number="chargePlan.ev_battery_kwh" type="number" min="0" max="200" step="1" class="input" />
          </div>
          <div>
            <label class="label" for="cp-ev-target">Ziel-SOC Auto (%)</label>
            <input id="cp-ev-target" v-model.number="chargePlan.ev_target_soc" type="number" min="0" max="100" step="5" class="input" />
          </div>
          <div class="sm:col-span-3">
            <label class="label" for="cp-ev-mode">Lademodus</label>
            <select id="cp-ev-mode" v-model="chargePlan.ev_mode" class="input" @change="setEvMode">
              <option value="pv_first_cheap">PV zuerst, Rest günstig</option>
            </select>
          </div>
        </div>
      </section>

      <div class="rounded-xl border border-amber-200 bg-amber-50/80 p-3 text-[10.5px] leading-relaxed text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-200">
        <strong>Wichtig:</strong> Netzladung muss am Wechselrichter freigegeben sein
        (z. B. „Grid Charge“ bei Deye oder „Netzladung erlaubt“ bei Victron). SolarSicht
        sendet keine Schaltbefehle – deine Automation entscheidet, ob sie den
        Empfehlungen folgt.
      </div>
    </form>
    <template #footer>
      <button type="button" class="btn-secondary btn-sm" :disabled="saving" @click="emit('close')">
        Abbrechen
      </button>
      <button type="submit" form="charge-plan-form" class="btn-primary btn-sm" :disabled="saving">
        <AppIcon :name="saving ? 'refresh' : 'save'" :size="14" :class="saving ? 'animate-spin' : ''" />
        {{ saving ? 'Speichern …' : 'Speichern' }}
      </button>
    </template>
  </ModalShell>
</template>

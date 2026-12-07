"""Planning defaults for SolarSicht – one file, one source of truth.

The values follow ``docs/04_Konzept_Planungstool.md`` (section C.13) and are
kept in a plain Python module without Pydantic imports so that both the data
models and the API can use them without circular imports.

Only data with a free / commercially usable licence is used:

* household, electric-car and heat-pump **load profiles are synthetic** and
  generated in :mod:`solarsicht.load_profiles` – no BDEW/APCS/HTW profile is
  embedded,
* weather comes from **PVGIS TMY** (© European Union, Joint Research Centre)
  with an **Open-Meteo archive** fallback (CC BY 4.0).

Every value carries its source and reference year.  The list is returned by
``GET /api/planning/defaults`` and shown in the UI/PDF.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

DEFAULTS_YEAR = 2026
# Annahmen zur Bestandsanlage (PV aus den 1990er-/2000er-Jahren).
EXISTING_PV_DEGRADATION_PCT_DEFAULT = 0.5
EXISTING_PV_MODULE_KWP_PER_M2 = 0.21
EXISTING_PV_OLD_KWP_PER_M2 = 0.12
EXISTING_PV_CONVERSION_COST_EUR = 300.0
EXISTING_PV_INVERTER_COST_EUR_KWP = 250.0
# ISO country codes.  Adding ``"CZ"`` later only needs one entry here, one in
# ``COUNTRY_LABELS`` and one in the Pydantic ``CountryCode`` literal.
SUPPORTED_COUNTRIES = ("AT", "DE")
COUNTRY_LABELS = {"AT": "Österreich", "DE": "Deutschland", "CZ": "Tschechien"}

# Typisches Börsenpreis-Profil (EPEX Day-Ahead) als **Näherung**, abgeleitet aus
# den Jahren 2024/2025.  Zeilen = Monat (Januar…Dezember), Spalten = lokale
# Stunde 0…23, Werte in ct/kWh.  Es wird nur verwendet, wenn weder
# Energy-Charts noch aWATTar erreichbar sind, und im Ergebnis klar als Näherung
# gekennzeichnet.  Die Aufschläge/Netzentgelte kommen erst im Tarifmodell dazu.
_TYPICAL_PRICE_BASE_CT = (
    8.5, 8.0, 7.8, 7.8, 8.2, 9.0, 11.0, 13.0, 13.5, 12.0, 10.5, 9.8,
    9.5, 9.2, 9.5, 10.5, 12.5, 15.5, 18.0, 17.5, 15.0, 13.0, 11.0, 9.5,
)
_TYPICAL_PRICE_MONTH_FACTOR = (
    1.45, 1.40, 1.20, 1.00, 0.90, 0.80, 0.75, 0.80, 0.95, 1.10, 1.25, 1.40,
)
TYPICAL_PRICE_CT_KWH: list[list[float]] = [
    [round(base * factor * 0.80, 2) for base in _TYPICAL_PRICE_BASE_CT]
    for factor in _TYPICAL_PRICE_MONTH_FACTOR
]


COUNTRY_DEFAULTS: dict[str, dict[str, Any]] = {
    "AT": {
        "retail_ct_kwh": 28.0,
        "retail_range_ct_kwh": [24.0, 30.0],
        "feed_in_ct_kwh": 8.0,
        "feed_in_range_ct_kwh": [5.72, 14.87],
        "feed_in_type": "market",
        "price_escalation_pct": 2.0,
        "feed_in_escalation_pct": 0.0,
        "fuel_price_escalation_pct": 2.0,
        # Treibstoff- und Brennstoffpreise: Annahme Stand Nov. 2026.
        "fuel_diesel_eur_l": 2.00,
        "fuel_petrol_eur_l": 1.85,
        "pellets_eur_t": 450.0,
        "woodchips_eur_srm": 35.0,
        "logwood_eur_rm": 110.0,
        "oil_eur_l": 1.10,
        "gas_eur_kwh": 0.11,
        "district_eur_kwh": 0.13,
        "hot_water_kwh_per_person_day": 2.0,
        "hot_water_storage_liters": 300.0,
        "hot_water_delta_t_k": 45.0,
        "hot_water_loss_kwh_day": 1.5,
        "solar_thermal_area_m2": 6.0,
        "boiler_efficiency_pellets": 0.55,
        "boiler_efficiency_woodchips": 0.50,
        "boiler_efficiency_logwood": 0.45,
        "boiler_efficiency_oil": 0.65,
        "boiler_efficiency_gas": 0.75,
        "annual_efficiency_pellets": 0.85,
        "annual_efficiency_woodchips": 0.80,
        "annual_efficiency_logwood": 0.70,
        "annual_efficiency_oil": 0.85,
        "annual_efficiency_gas": 0.90,
        "capex_heating_rod_eur": 400.0,
        "capex_hw_heat_pump_eur": 2500.0,
        "hw_heating_rod_kw": 3.0,
        "hw_heat_pump_kw": 0.5,
        "hw_heat_pump_cop": 3.0,
        "vat_included": True,
        # Dynamischer Tarif: Endpreis = (Börsenpreis + Aufschlag) × (1 + MwSt)
        # + Netz/Abgaben (brutto).  Aufschlag und Netzanteil sind Annahmen
        # (Stand 2026) und im Formular änderbar.
        "dynamic_markup_ct_kwh": 1.5,
        "dynamic_vat_pct": 20.0,
        "dynamic_grid_fees_ct_kwh": 12.0,
        "dynamic_base_fee_eur_month": 0.0,
        "feed_in_deduction_ct_kwh": 1.0,
        "feed_in_allow_negative": False,
        "battery_wear_ct_kwh": 3.0,
        "dynamic_roundtrip_efficiency": 0.90,
        "dynamic_horizon_hours": 36,
        "feed_in_limit_pct": 100.0,
        # Fertig installiert inkl. 20 % USt, Bezug 5 kWp; sinkt mit der Größe
        # (Exponent 0,3: 10 kWp ≈ 1.050 €/kWp, 20 kWp ≈ 860 €/kWp).  Abgleich
        # mit Beispielrechnungen 12/2026 (5 kWp 6.500 €, 10 kWp 10.500 €).
        "capex_pv_eur_kwp": 1300.0,
        "capex_pv_range_eur_kwp": [1050.0, 1550.0],
        "capex_pv_size_exponent": 0.30,
        "capex_battery_eur_kwh": 530.0,
        "capex_battery_range_eur_kwh": [400.0, 700.0],
        "fixed_cost_eur": 0.0,
        # Eigenleistung inkl. 20 % USt (Material + Elektriker für Anschluss/Anmeldung)
        "diy_costs": {
            "diy_modules_eur_kwp": 220.0,
            "diy_inverter_eur_kwp": 150.0,
            "diy_mounting_eur_kwp": 60.0,
            "diy_battery_eur_kwh": 200.0,
            "diy_cabling_eur": 200.0,
            "diy_electrician_eur": 3000.0,
        },
        "subsidy": {
            "pv_eur_kwp": 150.0,
            "pv_steps_eur_kwp": [[10.0, 150.0], [20.0, 140.0], [100.0, 130.0], [1000.0, 120.0]],
            "battery_eur_kwh": 150.0,
            "max_battery_kwh": 50.0,
            "min_battery_kwh_per_kwp": 0.5,
            "max_share_of_cost": 0.30,
            "note": "EAG-Investitionszuschuss 2026 – nur bei neuer PV, jährliche Calls, "
                    "max. 30 % der förderfähigen Nettokosten. Keine Förderzusage.",
        },
        "discount_rate_pct": 3.0,
        "horizon_years": 20,
        "om_pct_capex": 1.0,
        "pv_degradation_pct": 0.5,
        "battery_degradation_pct": 2.0,
        "replacement_year": 15,
        "inverter_replacement_share": 0.15,
        "battery_replacement_share": 0.50,
        "max_battery_simulation_kwh": 30.0,
    },
    "DE": {
        "retail_ct_kwh": 37.0,
        "retail_range_ct_kwh": [35.0, 39.0],
        "feed_in_ct_kwh": 7.70,
        "feed_in_range_ct_kwh": [6.66, 7.78],
        "feed_in_type": "eeg",
        "price_escalation_pct": 2.0,
        "feed_in_escalation_pct": 0.0,
        "fuel_price_escalation_pct": 2.0,
        # Treibstoff- und Brennstoffpreise: Annahme Stand Nov. 2026.
        "fuel_diesel_eur_l": 1.95,
        "fuel_petrol_eur_l": 1.90,
        "pellets_eur_t": 420.0,
        "woodchips_eur_srm": 33.0,
        "logwood_eur_rm": 105.0,
        "oil_eur_l": 1.05,
        "gas_eur_kwh": 0.115,
        "district_eur_kwh": 0.14,
        "hot_water_kwh_per_person_day": 2.0,
        "hot_water_storage_liters": 300.0,
        "hot_water_delta_t_k": 45.0,
        "hot_water_loss_kwh_day": 1.5,
        "solar_thermal_area_m2": 6.0,
        "boiler_efficiency_pellets": 0.55,
        "boiler_efficiency_woodchips": 0.50,
        "boiler_efficiency_logwood": 0.45,
        "boiler_efficiency_oil": 0.65,
        "boiler_efficiency_gas": 0.75,
        "annual_efficiency_pellets": 0.85,
        "annual_efficiency_woodchips": 0.80,
        "annual_efficiency_logwood": 0.70,
        "annual_efficiency_oil": 0.85,
        "annual_efficiency_gas": 0.90,
        "capex_heating_rod_eur": 400.0,
        "capex_hw_heat_pump_eur": 2500.0,
        "hw_heating_rod_kw": 3.0,
        "hw_heat_pump_kw": 0.5,
        "hw_heat_pump_cop": 3.0,
        "vat_included": True,
        # Dynamischer Tarif (Annahmen 2026, im Formular änderbar).
        "dynamic_markup_ct_kwh": 1.5,
        "dynamic_vat_pct": 19.0,
        "dynamic_grid_fees_ct_kwh": 15.0,
        "dynamic_base_fee_eur_month": 0.0,
        "feed_in_deduction_ct_kwh": 1.0,
        "feed_in_allow_negative": False,
        "battery_wear_ct_kwh": 3.0,
        "dynamic_roundtrip_efficiency": 0.90,
        "dynamic_horizon_hours": 36,
        # 60 % Einspeisebegrenzung für neue Anlagen 2–<25 kWp ohne iMSys/Steuerbox.
        "feed_in_limit_pct": 60.0,
        "capex_pv_eur_kwp": 1200.0,
        "capex_pv_range_eur_kwp": [900.0, 1500.0],
        "capex_pv_size_exponent": 0.15,
        "capex_battery_eur_kwh": 500.0,
        "capex_battery_range_eur_kwh": [300.0, 700.0],
        "fixed_cost_eur": 1500.0,
        # Eigenleistung ohne USt (0 % für PV inkl. Speicher und Montage, § 12 Abs. 3 UStG)
        "diy_costs": {
            "diy_modules_eur_kwp": 185.0,
            "diy_inverter_eur_kwp": 125.0,
            "diy_mounting_eur_kwp": 50.0,
            "diy_battery_eur_kwh": 165.0,
            "diy_cabling_eur": 170.0,
            "diy_electrician_eur": 2500.0,
        },
        "subsidy": {
            "pv_eur_kwp": 0.0,
            "pv_steps_eur_kwp": [],
            "battery_eur_kwh": 0.0,
            "max_battery_kwh": 0.0,
            "min_battery_kwh_per_kwp": 0.0,
            "max_share_of_cost": 0.0,
            "note": "0 % Mehrwertsteuer für private Anlagen ≤ 30 kWp (§ 12 Abs. 3 UStG, 2026); "
                    "kein direkter Zuschuss im Modell. KfW-Kredit ist keine Förderung.",
        },
        "discount_rate_pct": 3.0,
        "horizon_years": 20,
        "om_pct_capex": 1.0,
        "pv_degradation_pct": 0.5,
        "battery_degradation_pct": 2.0,
        "replacement_year": 15,
        "inverter_replacement_share": 0.15,
        "battery_replacement_share": 0.50,
        "max_battery_simulation_kwh": 30.0,
    },
}

# Orientierungswerte Stromspiegel 2025 (DE) / E-Control-Umfeld (AT).
# Einfamilienhaus liegt 20–40 % über der Wohnung gleicher Personenzahl.
HOUSEHOLD_KWH: dict[str, dict[str, dict[int, float]]] = {
    "AT": {
        "apartment": {1: 1500, 2: 2200, 3: 2800, 4: 3200, 5: 3600},
        "sfh": {1: 1800, 2: 2800, 3: 3500, 4: 4000, 5: 4600},
        "mfh": {1: 1200, 2: 1900, 3: 2400, 4: 2600, 5: 3000},
    },
    "DE": {
        "apartment": {1: 1200, 2: 1900, 3: 2400, 4: 2600, 5: 3000},
        "sfh": {1: 1800, 2: 2800, 3: 3500, 4: 4000, 5: 4600},
        "mfh": {1: 1200, 2: 1900, 3: 2400, 4: 2600, 5: 3000},
    },
}
# Zuschlag für elektrische Warmwasserbereitung (kWh/a), Mitte der Bandbreite.
ELECTRIC_DHW_ADD_KWH = {1: 500, 2: 650, 3: 750, 4: 850, 5: 1000}

# Spezifischer Heizwärmebedarf nach Bauperiode (kWh/m²a), Vorplanungsband.
BUILDING_AGE_CLASSES: list[dict[str, Any]] = [
    {"id": "before_1945", "label": "vor 1945", "hwb_kwh_m2a": 275, "range": [200, 350]},
    {"id": "1945_1960", "label": "1945–1960", "hwb_kwh_m2a": 230, "range": [160, 300]},
    {"id": "1961_1980", "label": "1961–1980", "hwb_kwh_m2a": 195, "range": [140, 250]},
    {"id": "1981_1990", "label": "1981–1990", "hwb_kwh_m2a": 140, "range": [100, 180]},
    {"id": "1991_2000", "label": "1991–2000", "hwb_kwh_m2a": 100, "range": [70, 130]},
    {"id": "2001_2010", "label": "2001–2010", "hwb_kwh_m2a": 62, "range": [45, 80]},
    {"id": "2011_2020", "label": "2011–2020", "hwb_kwh_m2a": 37, "range": [25, 50]},
    {"id": "passive", "label": "Passivhaus", "hwb_kwh_m2a": 15, "range": [5, 15]},
]

DEFAULT_BUILDING_AGE = "1991_2000"

GOAL_LABELS = {
    "economics": "Wirtschaftlich",
    "self_consumption": "Eigenverbrauch",
    "autarky": "Unabhängig",
    "backup": "Notstrom / Ersatzstrom",
}

# Voreinstellungen für weitere Verbraucher (Schritt 1).  Die Jahreswerte sind
# Annahmen und im Formular als "Annahme – bitte anpassen" gekennzeichnet.
OTHER_LOAD_PRESETS: list[dict[str, Any]] = [
    {"kind": "pool", "label": "Poolpumpe", "annual_kwh": 800.0},
    {"kind": "pool_heat_pump", "label": "Pool-Wärmepumpe", "annual_kwh": 2000.0},
    {"kind": "hot_water_heat_pump", "label": "Warmwasser-Wärmepumpe", "annual_kwh": 800.0},
    {"kind": "ac", "label": "Klimaanlage", "annual_kwh": 500.0},
    {"kind": "sauna", "label": "Sauna", "annual_kwh": 600.0},
    {"kind": "solarium", "label": "Solarium", "annual_kwh": 400.0},
    {"kind": "server", "label": "Server/NAS", "annual_kwh": 300.0},
    {"kind": "other", "label": "Sonstiges", "annual_kwh": 500.0},
]

OTHER_LOAD_LABELS: dict[str, str] = {
    item["kind"]: str(item["label"]) for item in OTHER_LOAD_PRESETS
}
OTHER_LOAD_LABELS["heizstab"] = "Heizstab"


DEFAULT_ASSUMPTIONS: dict[str, float] = {
    "inverter_efficiency": 0.96,
    "dc_loss_pct": 1.5,
    "battery_charge_efficiency": 0.95,
    "battery_discharge_efficiency": 0.95,
    "battery_c_rate": 0.5,
    "battery_standby_kw": 0.01,
    "battery_soc_min": 0.05,
    "battery_soc_max": 0.95,
    "battery_backup_reserve": 0.20,
    "night_share_estimate": 0.35,
}

SOURCES: list[dict[str, Any]] = [
    {
        "key": "household_profile",
        "label": "Haushaltslastprofil",
        "value": "synthetisch (Tages-, Wochen- und Jahresgang)",
        "source": "SolarSicht, eigenes synthetisches Profil – keine BDEW-, APCS- oder HTW-Daten",
        "year": DEFAULTS_YEAR,
        "license": "eigene Entwicklung, frei verwendbar",
    },
    {
        "key": "ev_profile",
        "label": "E-Auto-Lastprofil",
        "value": "synthetisch aus km/Jahr, Verbrauch und Ladegewohnheit",
        "source": "SolarSicht, eigenes synthetisches Profil",
        "year": DEFAULTS_YEAR,
        "license": "eigene Entwicklung, frei verwendbar",
    },
    {
        "key": "heat_pump_profile",
        "label": "Wärmepumpen-Lastprofil",
        "value": "temperaturabhängig über Stundentemperaturen, JAZ-kalibriert",
        "source": "SolarSicht, eigenes synthetisches Profil; Heizwärmebedarf nach Land Tirol 2025",
        "year": DEFAULTS_YEAR,
        "license": "eigene Entwicklung, frei verwendbar",
    },
    {
        "key": "weather",
        "label": "Wetterjahr",
        "value": "PVGIS-TMY, Fallback Open-Meteo-Archiv des Vorjahres",
        "source": "Data and calculations based on PVGIS – © European Union, Joint Research Centre; "
                  "Open-Meteo-Archiv, CC BY 4.0",
        "year": DEFAULTS_YEAR,
        "license": "PVGIS: kostenlos mit Quellenangabe; Open-Meteo: CC BY 4.0",
    },
    {
        "key": "yield",
        "label": "PV-Ertrag",
        "value": "pvlib, stündliche POA-Einstrahlung, Zelltemperatur, DC-Verluste",
        "source": "pvlib / PVGIS-Wetter; Dachschatten aus dem Planer (roofShadow-Logik)",
        "year": DEFAULTS_YEAR,
        "license": "pvlib BSD-3-Clause",
    },
    {
        "key": "autarky_benchmark",
        "label": "Plausibilitätsband Autarkie",
        "value": "4.000 kWh, 4 kWp, 4 kWh → ca. 55 %",
        "source": "HTW Berlin, Dimensionierung und Netzintegration von PV-Speichersystemen, 2013 "
                  "(nur als Prüfband, keine eingebetteten Profildaten)",
        "year": 2013,
        "license": "Quellenangabe / Zitat",
    },
    {
        "key": "retail_at",
        "label": "Strompreis Österreich",
        "value": "28 ct/kWh (Bandbreite 24–30)",
        "source": "Eurostat nrg_pc_204 2025; E-Control Preismonitor 2026",
        "year": 2026,
        "license": "Quellenangabe",
    },
    {
        "key": "retail_de",
        "label": "Strompreis Deutschland",
        "value": "37 ct/kWh (Bandbreite 35–39)",
        "source": "BDEW-Strompreisanalyse 10/2026",
        "year": 2026,
        "license": "Quellenangabe",
    },
    {
        "key": "feed_in_at",
        "label": "Einspeisevergütung Österreich",
        "value": "8,0 ct/kWh (Bandbreite 5,72–14,87)",
        "source": "OeMAG Marktpreis 2026",
        "year": 2026,
        "license": "Quellenangabe",
    },
    {
        "key": "feed_in_de",
        "label": "Einspeisevergütung Deutschland",
        "value": "7,70 ct/kWh (Bandbreite 6,66–7,78)",
        "source": "BSW/DGS EEG-Vergütungssätze 2026",
        "year": 2026,
        "license": "Quellenangabe",
    },
    {
        "key": "dynamic_tariff_at",
        "label": "Dynamischer Tarif Österreich",
        "value": "Börsenpreis + 1,5 ct/kWh Aufschlag (netto), 20 % MwSt., "
                 "12 ct/kWh Netz + Abgaben (brutto); Grundgebühr 0 €/Monat "
                 "(Annahme – bitte anpassen)",
        "source": "Annahme SolarSicht nach aWATTar HOURLY, smartENERGY smartCONTROL "
                  "und Tibber (Stand 2026); Börsenpreis EPEX Day-Ahead über "
                  "Energy-Charts (Fraunhofer ISE) bzw. aWATTar",
        "year": 2026,
        "license": "Annahme, keine Gewähr; Energy-Charts CC BY 4.0",
    },
    {
        "key": "dynamic_tariff_de",
        "label": "Dynamischer Tarif Deutschland",
        "value": "Börsenpreis + 1,5 ct/kWh Aufschlag (netto), 19 % MwSt., "
                 "15 ct/kWh Netz + Abgaben (brutto); Grundgebühr 0 €/Monat "
                 "(Annahme – bitte anpassen)",
        "source": "Annahme SolarSicht nach Tibber/aWATTar (Stand 2026); "
                  "Börsenpreis EPEX Day-Ahead über Energy-Charts bzw. aWATTar",
        "year": 2026,
        "license": "Annahme, keine Gewähr; Energy-Charts CC BY 4.0",
    },
    {
        "key": "dynamic_prices",
        "label": "Börsenpreise (dynamischer Tarif)",
        "value": "EPEX Day-Ahead, 15-Minuten-Werte auf Stunden gemittelt, "
                 "letzte 12 vollständige Monate; Offline-Näherung aus 2024/2025",
        "source": "Energy-Charts (Fraunhofer ISE, CC BY 4.0), Fallback aWATTar; "
                  "ohne Netz das typische Monat-×-Stunde-Profil in planning_defaults",
        "year": 2026,
        "license": "Energy-Charts CC BY 4.0; aWATTar-API kostenlos; Näherung eigene Entwicklung",
    },
    {
        "key": "dynamic_strategy",
        "label": "Preisoptimierte Batterie",
        "value": "Akku-Verschleiß 3 ct/kWh, Roundtrip-Wirkungsgrad 90 %, "
                 "Vorausschau 36 h (Annahme – bitte anpassen)",
        "source": "Annahme SolarSicht; Day-Ahead-Preise sind für den nächsten Tag "
                  "tatsächlich bekannt, PV mit Profilwerten",
        "year": 2026,
        "license": "Annahme, keine Gewähr",
    },
    {
        "key": "fuel_at",
        "label": "Kraftstoffpreise Österreich",
        "value": "Diesel 2,00 €/l, Benzin 1,85 €/l (Annahme, bitte anpassen)",
        "source": "Annahme SolarSicht, Stand November 2026 – kein amtlicher Preis, regionale Schwankungen",
        "year": 2026,
        "license": "Annahme, keine Gewähr",
    },
    {
        "key": "fuel_de",
        "label": "Kraftstoffpreise Deutschland",
        "value": "Diesel 1,95 €/l, Benzin 1,90 €/l (Annahme, bitte anpassen)",
        "source": "Annahme SolarSicht, Stand November 2026 – kein amtlicher Preis, regionale Schwankungen",
        "year": 2026,
        "license": "Annahme, keine Gewähr",
    },
    {
        "key": "hot_water",
        "label": "Warmwasser und Brennstoffpreise",
        "value": "2,0 kWh Wärme je Person und Tag; Pellets 450/420 €/t, Hackschnitzel 35/33 €/srm, "
                 "Scheitholz 110/105 €/rm, Öl 1,10/1,05 €/l, Gas 0,11/0,115 €/kWh, "
                 "Fernwärme 0,13/0,14 €/kWh (AT/DE, Annahme Nov. 2026, bitte anpassen); "
                 "Kesselwirkungsgrad Sommer Pellets 0,55 / Hackschnitzel 0,50 / "
                 "Scheitholz 0,45 / Öl 0,65 / Gas 0,75 (Annahme Teillast); "
                 "Jahresnutzungsgrad Pellets 0,85 / Hackschnitzel 0,80 / Scheitholz 0,70 / "
                 "Öl 0,85 / Gas 0,90 (Annahme)",
        "source": "Annahme SolarSicht auf Basis üblicher Planungswerte; Kesselwirkungsgrade "
                  "sind Sommer-Teillastannahmen, keine Normnutzungsgrade; Jahresnutzungsgrade "
                  "sind Jahresmittelannahmen. Pellets 4,8 kWh/kg (4.800 kWh/t), "
                  "Hackschnitzel 750 kWh/srm (Fichte, ~30 % Wassergehalt), Scheitholz "
                  "1.800 kWh/rm (Mischung Hart-/Weichholz, lufttrocken), Heizöl 10 kWh/l.",
        "year": 2026,
        "license": "Annahme, keine Gewähr",
    },
    {
        "key": "existing_pv",
        "label": "Bestehende PV-Anlage",
        "value": "Alterung 0,5 %/Jahr (Fachwert); Modulfläche 0,21 kWp/m² heute, "
                 "alte Anlage 0,12 kWp/m² (Annahme); Umbau Zähler/Verkabelung 300 €; "
                 "Wechselrichter-Tausch ca. 250 €/kWp (Annahme), in der Rechnung "
                 "im Jahr max(1; 20 − Wechselrichter-Alter)",
        "source": "Annahme SolarSicht für die Vorplanung: typische Modulleistung je m² "
                  "und Marktpreise; keine Messung, keine Förderzusage",
        "year": 2026,
        "license": "Annahme, keine Gewähr",
    },
    {
        "key": "solar_thermal",
        "label": "Solarthermie für Warmwasser",
        "value": "6 m² Flachkollektor, η0 0,75, a1 3,5 W/(m²K), a2 0,015 W/(m²K²), "
                 "Kollektor-Mitteltemperatur 48 °C, 11 % Systemverluste "
                 "(Annahme – bitte anpassen)",
        "source": "Annahme SolarSicht nach gängigen Flachkollektor-Kennwerten "
                  "(z. B. SPF/ISE); stündliche Einstrahlung auf Kollektorebene aus "
                  "denselben Wetterdaten wie die PV-Simulation",
        "year": 2026,
        "license": "Annahme, keine Gewähr",
    },
    {
        "key": "capex",
        "label": "Investitionskosten",
        "value": "PV 1.100–1.700 €/kWp (AT), 900–1.500 €/kWp (DE); Speicher 300–700 €/kWh",
        "source": "AEA Kostencheck 2025, Fraunhofer ISE Photovoltaics Report 2025, "
                  "Verbraucherzentrale 2026, Echtsolar Marktindex 10/2026",
        "year": 2026,
        "license": "Quellenangabe",
    },
    {
        "key": "subsidy",
        "label": "Förderung",
        "value": "Förderungen sind NICHT berücksichtigt (AT ab 2027 nur noch Speicherförderung geplant, DE eigene Programme). "
                 "Preise DE ohne MwSt. (0 % für PV), AT inkl. 20 % USt.",
        "source": "RIS EAG-Investitionszuschüsseverordnung 2026, WKO 2026, § 12 Abs. 3 UStG",
        "year": 2026,
        "license": "Quellenangabe; keine Förderzusage",
    },
    {
        "key": "disclaimer",
        "label": "Hinweis",
        "value": "Schätzung, ohne Gewähr",
        "source": "SolarSicht – keine Rechts-, Steuer- oder Finanzberatung",
        "year": DEFAULTS_YEAR,
        "license": "–",
    },
]


def country_defaults(country: str = "AT") -> dict[str, Any]:
    """Return a deep copy of the country defaults (or AT for unknown codes)."""

    code = str(country or "AT").upper()
    if code not in COUNTRY_DEFAULTS:
        code = "AT"
    payload = deepcopy(COUNTRY_DEFAULTS[code])
    payload["country"] = code
    payload["country_label"] = COUNTRY_LABELS.get(code, code)
    payload["year"] = DEFAULTS_YEAR
    return payload


def household_estimate(
    persons: int = 4,
    building_type: str = "sfh",
    electric_dhw: bool = False,
    country: str = "AT",
) -> float:
    """Annual household electricity estimate from persons/building type."""

    code = str(country or "AT").upper()
    table = HOUSEHOLD_KWH.get(code, HOUSEHOLD_KWH["AT"])
    building = building_type if building_type in table else "sfh"
    persons_clamped = max(1, min(12, int(persons or 4)))
    values = table[building]
    # For >5 persons continue linearly with the last step.
    base = values.get(persons_clamped)
    if base is None:
        base = values[max(values)] + (persons_clamped - max(values)) * 500
    if electric_dhw:
        top = max(ELECTRIC_DHW_ADD_KWH)
        base += ELECTRIC_DHW_ADD_KWH.get(
            persons_clamped,
            ELECTRIC_DHW_ADD_KWH[top] + (persons_clamped - top) * 150,
        )
    return float(base)


def building_age_defaults(age_id: str | None = None) -> dict[str, Any]:
    wanted = str(age_id or DEFAULT_BUILDING_AGE)
    return next(
        (item for item in BUILDING_AGE_CLASSES if item["id"] == wanted),
        BUILDING_AGE_CLASSES[4],
    )


def planning_defaults(country: str = "AT", year: int = DEFAULTS_YEAR) -> dict[str, Any]:
    """Payload for ``GET /api/planning/defaults``."""

    code = str(country or "AT").upper()
    payload = country_defaults(code)
    payload["household_estimates"] = deepcopy(HOUSEHOLD_KWH.get(code, HOUSEHOLD_KWH["AT"]))
    payload["building_age_classes"] = deepcopy(BUILDING_AGE_CLASSES)
    payload["goals"] = dict(GOAL_LABELS)
    payload["other_load_presets"] = deepcopy(OTHER_LOAD_PRESETS)
    payload["existing_pv_defaults"] = {
        "degradation_pct": EXISTING_PV_DEGRADATION_PCT_DEFAULT,
        "module_kwp_per_m2": EXISTING_PV_MODULE_KWP_PER_M2,
        "old_kwp_per_m2": EXISTING_PV_OLD_KWP_PER_M2,
        "conversion_cost_eur": EXISTING_PV_CONVERSION_COST_EUR,
        "inverter_cost_eur_kwp": EXISTING_PV_INVERTER_COST_EUR_KWP,
    }
    payload["assumptions"] = dict(DEFAULT_ASSUMPTIONS)
    # Vollständiges Offline-Profil für den dynamischen Tarif (Monat × Stunde,
    # ct/kWh, Näherung aus 2024/2025).  Wird nur ohne Netzzugriff genutzt.
    payload["typical_exchange_price_ct_kwh"] = deepcopy(TYPICAL_PRICE_CT_KWH)
    payload["price_zones"] = {"AT": "AT", "DE": "DE-LU"}
    payload["sources"] = [item for item in SOURCES if not item["key"].endswith(("_at", "_de")) or item["key"].endswith(code.lower())]
    payload["supported_countries"] = [
        {"code": item, "label": COUNTRY_LABELS[item]} for item in SUPPORTED_COUNTRIES
    ]
    payload["requested_year"] = int(year)
    return payload


def energy_defaults(country: str = "AT", year: int = DEFAULTS_YEAR) -> dict[str, Any]:
    """Nested defaults used by :class:`solarsicht.config_model.EnergyDemand`."""

    values = country_defaults(country)
    return {
        "country": values["country"],
        "household": {
            "persons": 4,
            "building_type": "sfh",
            "electric_dhw": False,
            "annual_kwh": None,
            "source": "estimate",
            "presence_daytime": "mixed",
        },
        "ev": {
            "present": False,
            "planned": False,
            "count": 1,
            "km_per_year": 12000.0,
            "consumption_kwh_per_100km": 18.0,
            "charging_loss_pct": 10.0,
            "home_share": 0.6,
            "charger_kw": 11.0,
            "strategy": "mixed",
            "home_days_per_week": 5,
            "plugged_from": "17:00",
            "plugged_to": "07:00",
            "grid_fallback": True,
            "fuel": "diesel",
            "fuel_consumption_l_per_100km": 6.0,
            "fuel_price_eur_per_l": values["fuel_diesel_eur_l"],
            "maintenance_difference_eur_year": 0.0,
            "extra_cost_eur": None,
        },
        "heat_pump": {
            "present": False,
            "planned": False,
            "source": "air",
            "heated_area_m2": 140.0,
            "hwb_kwh_m2a": 80.0,
            "building_age": "1991_2000",
            "jaz": 3.4,
            "dhw_included": True,
            "dhw_share": 0.20,
            "flow_temp_c": 45.0,
            "heat_limit_temp_c": 15.0,
            "heating_kw": None,
            "heizstab_kw": 0.0,
            "use_fuel_demand": False,
        },
        "hot_water": {
            "source": "none",
            "pellets_price_eur_t": values["pellets_eur_t"],
            "woodchips_price_eur_srm": values["woodchips_eur_srm"],
            "logwood_price_eur_rm": values["logwood_eur_rm"],
            "oil_price_eur_l": values["oil_eur_l"],
            "gas_price_eur_kwh": values["gas_eur_kwh"],
            "district_price_eur_kwh": values["district_eur_kwh"],
            "electricity_price_ct_kwh": None,
            "heating_value_override": None,
            "boiler_efficiency": None,
            "annual_fuel_quantity": None,
            "summer_fuel_quantity": None,
            "heating_includes_hot_water": True,
            "annual_efficiency": None,
            "demand_kwh_per_person_day": values["hot_water_kwh_per_person_day"],
            "persons": None,
            "storage_liters": values["hot_water_storage_liters"],
            "usable_delta_t_k": values["hot_water_delta_t_k"],
            "storage_loss_kwh_day": values["hot_water_loss_kwh_day"],
            "storage_kind": "boiler",
            "buffer_liters": 1_000.0,
            "buffer_min_temp_c": 55.0,
            "buffer_max_temp_c": 85.0,
            "buffer_return_temp_c": 35.0,
            "buffer_loss_kwh_day": None,
            "buffer_use_for_heating": True,
            "device": "none",
            "heating_rod_kw": values["hw_heating_rod_kw"],
            "heat_pump_cop": values["hw_heat_pump_cop"],
            "heat_pump_kw": values["hw_heat_pump_kw"],
            "priority": "battery_first",
            "investment_eur": None,
            "solar_thermal_enabled": False,
            "solar_thermal_area_m2": values["solar_thermal_area_m2"],
            "solar_thermal_tilt_deg": None,
            "solar_thermal_azimuth_deg": None,
        },
        "existing_pv": {
            "present": False,
            "kwp": 0.0,
            "install_year": None,
            "azimuth": 180.0,
            "tilt": 30.0,
            "module_area_m2": None,
            "operation": "surplus",
            "feed_in_revenue_ct_kwh": None,
            "feed_in_revenue_eur_year": None,
            "feed_in_revenue_unit": "ct_kwh",
            "feed_in_until_year": None,
            "inverter_year": None,
            "degradation_pct": EXISTING_PV_DEGRADATION_PCT_DEFAULT,
        },
        "other_loads": [],
        "tariff": {
            "country": values["country"],
            "type": "fixed",
            "retail_ct_kwh": values["retail_ct_kwh"],
            "feed_in_ct_kwh": values["feed_in_ct_kwh"],
            "feed_in_type": values["feed_in_type"],
            "price_escalation_pct": values["price_escalation_pct"],
            "feed_in_escalation_pct": values["feed_in_escalation_pct"],
            "fuel_price_escalation_pct": values["fuel_price_escalation_pct"],
            "vat_included": values["vat_included"],
            "grid_fee_14a_eur_year": 0.0,
            "dynamic_markup_ct_kwh": values["dynamic_markup_ct_kwh"],
            "dynamic_vat_pct": values["dynamic_vat_pct"],
            "dynamic_grid_fees_ct_kwh": values["dynamic_grid_fees_ct_kwh"],
            "dynamic_base_fee_eur_month": values["dynamic_base_fee_eur_month"],
            "feed_in_deduction_ct_kwh": values["feed_in_deduction_ct_kwh"],
            "feed_in_allow_negative": values["feed_in_allow_negative"],
        },
        "price_strategy": {
            "battery_wear_ct_kwh": values["battery_wear_ct_kwh"],
            "roundtrip_efficiency": values["dynamic_roundtrip_efficiency"],
            "horizon_hours": values["dynamic_horizon_hours"],
            "charge_power_kw": None,
        },
        "goal": {
            "primary": "economics",
            "budget_eur": None,
            "max_battery_kwh": None,
            "backup_whole_home": True,
            "backup_hours": 12.0,
            "backup_critical_kw": 0.5,
        },
        "assumptions": {},
    }


def battery_defaults(country: str = "AT") -> dict[str, Any]:
    values = country_defaults(country)
    return {
        "enabled": False,
        "capacity_kwh": 0.0,
        "usable_kwh": None,
        "max_charge_kw": 5.0,
        "max_discharge_kw": 5.0,
        "efficiency_charge": 0.95,
        "efficiency_discharge": 0.95,
        "soc_min": 0.05,
        "soc_max": 0.95,
        "backup_reserve": 0.20,
        "backup_capable": False,
        "standby_kw": 0.01,
        "c_rate": 0.5,
    }

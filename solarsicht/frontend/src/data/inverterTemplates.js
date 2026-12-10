/**
 * Wechselrichter-Vorlagen für den Planer und den Systemdialog.
 *
 * Die generischen Einträge stehen immer vorne. Recherchierte Einträge werden
 * aus research/inverters/inverters.json mit
 * `node scripts/import-inverters.mjs` importiert (nicht von Hand pflegen).
 * Alle Werte bleiben im Dialog änderbar.
 */

export const GENERIC_INVERTER_TEMPLATES = [
  {
    "id": "generic_1mppt_500v",
    "manufacturer": "Generisch",
    "model": "1 MPPT · 500 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 3,
    "max_dc_voltage_v": 500,
    "mppt_min_v": 60,
    "mppt_max_v": 450,
    "start_voltage_v": 80,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 25
      }
    ],
    "source_note": "Generisches Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_2mppt_1000v",
    "manufacturer": "Generisch",
    "model": "2 MPPT · 1000 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 8,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 120,
    "mppt_max_v": 800,
    "start_voltage_v": 150,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 2,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Generisches Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_2mppt_1100v",
    "manufacturer": "Generisch",
    "model": "2 MPPT · 1100 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 10,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 16
      }
    ],
    "source_note": "Generisches Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_hybrid_2mppt_800v",
    "manufacturer": "Generisch",
    "model": "Hybrid · 2 MPPT · 800 V",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "ac_power_kw": 10,
    "max_dc_voltage_v": 800,
    "mppt_min_v": 150,
    "mppt_max_v": 650,
    "start_voltage_v": 180,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      }
    ],
    "source_note": "Generisches Hybrid-Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_string_2mppt_1100v",
    "manufacturer": "Generisch",
    "model": "String · 2 MPPT · 1100 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 15,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 250,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      }
    ],
    "source_note": "Generisches String-Beispiel ohne Akku – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  }
]

/** Alle Vorlagen, generische zuerst, danach nach Hersteller/Modell sortiert. */
export const INVERTER_TEMPLATES = [
  {
    "id": "generic_1mppt_500v",
    "manufacturer": "Generisch",
    "model": "1 MPPT · 500 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 3,
    "max_dc_voltage_v": 500,
    "mppt_min_v": 60,
    "mppt_max_v": 450,
    "start_voltage_v": 80,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 25
      }
    ],
    "source_note": "Generisches Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_2mppt_1000v",
    "manufacturer": "Generisch",
    "model": "2 MPPT · 1000 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 8,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 120,
    "mppt_max_v": 800,
    "start_voltage_v": 150,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 2,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Generisches Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_2mppt_1100v",
    "manufacturer": "Generisch",
    "model": "2 MPPT · 1100 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 10,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 16
      }
    ],
    "source_note": "Generisches Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_hybrid_2mppt_800v",
    "manufacturer": "Generisch",
    "model": "Hybrid · 2 MPPT · 800 V",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "ac_power_kw": 10,
    "max_dc_voltage_v": 800,
    "mppt_min_v": 150,
    "mppt_max_v": 650,
    "start_voltage_v": 180,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      }
    ],
    "source_note": "Generisches Hybrid-Beispiel – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "generic_string_2mppt_1100v",
    "manufacturer": "Generisch",
    "model": "String · 2 MPPT · 1100 V",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "ac_power_kw": 15,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 250,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      }
    ],
    "source_note": "Generisches String-Beispiel ohne Akku – Werte aus keinem konkreten Datenblatt.",
    "source_url": null
  },
  {
    "id": "deye-sun-10k-sg01hp3-eu",
    "manufacturer": "Deye",
    "model": "SUN-10K-SG01HP3-EU",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 16,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 30
      },
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 30
      }
    ],
    "source_note": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte mit Suffix -AM2) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://deye.com/wp-content/uploads/2026/07/%E3%80%90b%E3%80%91datasheet_sun-5-25k-sg01hp3-eu-am2_20260706_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte mit Suffix -AM2)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-10k-sg04lp3-eu",
    "manufacturer": "Deye",
    "model": "SUN-10K-SG04LP3-EU",
    "battery": "hybrid",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 800,
    "mppt_min_v": 200,
    "mppt_max_v": 650,
    "start_voltage_v": 160,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 34
      },
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 17
      }
    ],
    "source_note": "Deye datasheet SUN-5/6/8/10/12K-SG04LP3-EU, 2026-07-06 | Akku: Hybrid (Niedervolt 48 V), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://deye.com/wp-content/uploads/2026/07/%E3%80%90b%E3%80%91datasheet_sun-5-12k-sg04lp3_20260706_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye datasheet SUN-5/6/8/10/12K-SG04LP3-EU, 2026-07-06",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-12k-sg04lp3-eu",
    "manufacturer": "Deye",
    "model": "SUN-12K-SG04LP3-EU",
    "battery": "hybrid",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": 18,
    "max_dc_voltage_v": 800,
    "mppt_min_v": 200,
    "mppt_max_v": 650,
    "start_voltage_v": 160,
    "ac_power_kw": 12,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 34
      },
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 17
      }
    ],
    "source_note": "Deye datasheet SUN-5/6/8/10/12K-SG04LP3-EU, 2026-07-06 (Werte 10K und 12K im Datenblatt zusammengefasst) | Akku: Hybrid (Niedervolt 48 V), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://deye.com/wp-content/uploads/2026/07/%E3%80%90b%E3%80%91datasheet_sun-5-12k-sg04lp3_20260706_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye datasheet SUN-5/6/8/10/12K-SG04LP3-EU, 2026-07-06 (Werte 10K und 12K im Datenblatt zusammengefasst)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-15k-sg01hp3-eu-am2",
    "manufacturer": "Deye",
    "model": "SUN-15K-SG01HP3-EU-AM2",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 24,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 39
      },
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 30
      }
    ],
    "source_note": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte SUN-15K-SG01HP3-EU-AM2; MPPT1 2 Strings, MPPT2 1 String) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://deye.com/wp-content/uploads/2026/07/%E3%80%90b%E3%80%91datasheet_sun-5-25k-sg01hp3-eu-am2_20260706_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte SUN-15K-SG01HP3-EU-AM2; MPPT1 2 Strings, MPPT2 1 String)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-20k-g05",
    "manufacturer": "Deye",
    "model": "SUN-20K-G05",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 26,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 250,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 39
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 39
      }
    ],
    "source_note": "Deye Produkt-/Spezifikationsseite SUN-(18-25)K-G05, Modellspalte SUN-20K-G05, abgerufen 2026-11-28 (kein PDF-Datenblatt mit DC-Tabelle auffindbar). Die Herstellerseite nennt 1100 V; ältere Revisionen und Händlerangaben nennen 1000 V. Nach der Regel „bei Widerspruch der ungünstigere Wert“ sind hier konservativ 1000 V eingetragen. Typenschild prüfen! Reiner String-WR ohne Akku – nicht verwechseln mit dem Hybrid SUN-20K-SG05LP3 (800 V).",
    "source_url": "https://www.deyeinverter.com/product/three-phase-string-inverter/sun18-20-25kg04-1825kw-three-phase-2-mppt-237.html",
    "verification": "datasheet",
    "source_title": "Deye Technische Spezifikation SUN-(18-25)K-G05, Modellspalte SUN-20K-G05 (Herstellerseite), abgerufen 2026-11-28",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-20k-sg01hp3-eu-am2",
    "manufacturer": "Deye",
    "model": "SUN-20K-SG01HP3-EU-AM2",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 32,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 39
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 39
      }
    ],
    "source_note": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte SUN-20K-SG01HP3-EU-AM2; MPPT1 und MPPT2 je 2 Strings) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): MPPT2 2 Strings, 26 A / Isc 39 A",
    "source_url": "https://deye.com/wp-content/uploads/2026/07/%E3%80%90b%E3%80%91datasheet_sun-5-25k-sg01hp3-eu-am2_20260706_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte SUN-20K-SG01HP3-EU-AM2; MPPT1 und MPPT2 je 2 Strings)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-20k-sg05lp3-eu-sm2",
    "manufacturer": "Deye",
    "model": "SUN-20K-SG05LP3-EU-SM2 (4 Strings: 2+2)",
    "battery": "hybrid",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": 32,
    "max_dc_voltage_v": 800,
    "mppt_min_v": 160,
    "mppt_max_v": 650,
    "start_voltage_v": 160,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 36,
        "max_short_circuit_current_a": 54
      },
      {
        "input_count": 2,
        "max_input_current_a": 36,
        "max_short_circuit_current_a": 54
      }
    ],
    "source_note": "Aktuelle Deye-Produktseite (Abruf 2026-12-07, Screenshot Nutzer): 2 MPPT / 2+2 Strings, Max. Operating PV Input Current 36+36 A, Isc 54+54 A, Max. PV Input Power 32 kW (Max. PV Access Power 40 kW), MPPT 160–650 V, max. 800 V. Ältere Geräte haben nur 3 Strings (2+1, 20 A an MPPT2) – dafür die Vorlage „3 Strings: 2+1“ wählen. Im Zweifel DC-Steckerpaare am Gerät zählen.",
    "source_url": "https://www.deyeinverter.com/product/three-phase-hybrid-inverter-1/sun14-15-16-18-20ksg05lp3eusm2-1420kw-three-phase-2-mppt-hybrid-inverter-lv-battery-supported.html",
    "verification": "datasheet",
    "source_title": "Deye Produktseite SUN-14/15/16/18/20K-SG05LP3-EU-SM2 (aktuell)",
    "retrieved": "2026-12-07"
  },
  {
    "id": "deye-sun-20k-sg05lp3-eu-sm2-3str",
    "manufacturer": "Deye",
    "model": "SUN-20K-SG05LP3-EU-SM2 (ältere 3-String-Version: 2+1)",
    "battery": "hybrid",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 800,
    "mppt_min_v": 160,
    "mppt_max_v": 650,
    "start_voltage_v": 160,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 36,
        "max_short_circuit_current_a": 54
      },
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 30
      }
    ],
    "source_note": "Ältere Ausführung mit 3 DC-Eingängen: MPPT1 2 Strings (36 A/54 A), MPPT2 1 String (20 A/30 A, Isc als Annahme 1,5 × 20 A), 30 kW – laut Datenblatt 2024-09-27 und Handbuch. Aktuelle Geräte haben 2+2 (eigene Vorlage).",
    "source_url": "https://www.deyeinverter.com/deyeinverter/2024/09/27/datasheet_sun-14-20k-sg05lp3-eu-sm2_240927_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye Datenblatt SUN-14/15/16/18/20K-SG05LP3-EU-SM2 (3-String-Version), 2024-09-27",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-5k-sg01hp3-eu",
    "manufacturer": "Deye",
    "model": "SUN-5K-SG01HP3-EU",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 8,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 30
      },
      {
        "input_count": 1,
        "max_input_current_a": 20,
        "max_short_circuit_current_a": 30
      }
    ],
    "source_note": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte mit Suffix -AM2) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://deye.com/wp-content/uploads/2026/07/%E3%80%90b%E3%80%91datasheet_sun-5-25k-sg01hp3-eu-am2_20260706_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye datasheet SUN-(5-25)K-SG01HP3-EU-AM2, 2026-07-06 (Modellspalte mit Suffix -AM2)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-5k-sg04lp3-eu",
    "manufacturer": "Deye",
    "model": "SUN-5K-SG04LP3-EU",
    "battery": "hybrid",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 800,
    "mppt_min_v": 200,
    "mppt_max_v": 650,
    "start_voltage_v": 160,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 17
      },
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 17
      }
    ],
    "source_note": "Deye datasheet SUN-5/6/8/10/12K-SG04LP3-EU, 2026-07-06 | Akku: Hybrid (Niedervolt 48 V), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://deye.com/wp-content/uploads/2026/07/%E3%80%90b%E3%80%91datasheet_sun-5-12k-sg04lp3_20260706_en.pdf",
    "verification": "datasheet",
    "source_title": "Deye datasheet SUN-5/6/8/10/12K-SG04LP3-EU, 2026-07-06",
    "retrieved": "2026-11-28"
  },
  {
    "id": "deye-sun-5k-sg05lp1-eu",
    "manufacturer": "Deye",
    "model": "SUN-5K-SG05LP1-EU",
    "battery": "hybrid",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": 8,
    "max_dc_voltage_v": 500,
    "mppt_min_v": 150,
    "mppt_max_v": 425,
    "start_voltage_v": 125,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 17
      },
      {
        "input_count": 1,
        "max_input_current_a": 13,
        "max_short_circuit_current_a": 17
      }
    ],
    "source_note": "Deye Inverter Brochure (ES), 2025-10-27, S. 26/49 | Akku: Hybrid (Niedervolt 48 V), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://deyeinverter.com/deyeinverter/2025/10/27/rand/2300/%E3%80%90b%E3%80%91inverter%20brochure%20_spain%20spanish_20251027_es-es.pdf",
    "verification": "datasheet",
    "source_title": "Deye Inverter Brochure (ES), 2025-10-27, S. 26/49",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fox-ess-h3-10-0",
    "manufacturer": "Fox ESS",
    "model": "H3-10.0-E",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 20,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 160,
    "mppt_max_v": 950,
    "start_voltage_v": 160,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 1,
        "max_input_current_a": 14,
        "max_short_circuit_current_a": 16
      }
    ],
    "source_note": "Fox ESS Datenblatt H3/AC3 (H3-5.0-E bis H3-12.0-E), Version 3.9 | 2025/02/28 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://it.fox-ess.com/Public/Uploads/uploadfile/files/20260425/ITAH3AC3DatasheetV3.920250228.pdf",
    "verification": "datasheet",
    "source_title": "Fox ESS Datenblatt H3/AC3 (H3-5.0-E bis H3-12.0-E), Version 3.9",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fox-ess-h3-5-0",
    "manufacturer": "Fox ESS",
    "model": "H3-5.0-E",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 10,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 160,
    "mppt_max_v": 950,
    "start_voltage_v": 160,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 14,
        "max_short_circuit_current_a": 16
      },
      {
        "input_count": 1,
        "max_input_current_a": 14,
        "max_short_circuit_current_a": 16
      }
    ],
    "source_note": "Fox ESS Datenblatt H3/AC3 (H3-5.0-E bis H3-12.0-E), Version 3.9 | 2025/02/28 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://it.fox-ess.com/Public/Uploads/uploadfile/files/20260425/ITAH3AC3DatasheetV3.920250228.pdf",
    "verification": "datasheet",
    "source_title": "Fox ESS Datenblatt H3/AC3 (H3-5.0-E bis H3-12.0-E), Version 3.9",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fox-ess-h3-pro-15-0",
    "manufacturer": "Fox ESS",
    "model": "H3-Pro-15.0",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 850,
    "start_voltage_v": 160,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      }
    ],
    "source_note": "Fox ESS H3 PRO Datasheet, Version 2.0, 2025/12/28 (IT), Spalte H3-Pro-15.0; Stromwerte 16+16 A bzw. 20+20 A je MPPT sind pro String-Eingang, nicht aufsummiert | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): Ströme je MPPT 32 A / Isc 40 A (16/20 A gelten je String-Eingang)",
    "source_url": "https://it.fox-ess.com/Public/Uploads/uploadfile/files/20260425/ITAH3ProDatasheetV2.020251228.pdf",
    "verification": "datasheet",
    "source_title": "Fox ESS H3 PRO Datasheet, Version 2.0, 2025/12/28 (IT), Spalte H3-Pro-15.0; Stromwerte 16+16 A bzw. 20+20 A je MPPT sind pro String-Eingang, nicht aufsummiert",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fox-ess-h3-pro-20-0",
    "manufacturer": "Fox ESS",
    "model": "H3-Pro-20.0",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 40,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 850,
    "start_voltage_v": 160,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      }
    ],
    "source_note": "Fox ESS H3 PRO Datasheet, Version 2.0, 2025/12/28 (IT), Spalte H3-Pro-20.0; Stromwerte 16+16 A bzw. 20+20 A je MPPT sind pro String-Eingang, nicht aufsummiert | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): Ströme je MPPT 32 A / Isc 40 A (16/20 A gelten je String-Eingang)",
    "source_url": "https://it.fox-ess.com/Public/Uploads/uploadfile/files/20260425/ITAH3ProDatasheetV2.020251228.pdf",
    "verification": "datasheet",
    "source_title": "Fox ESS H3 PRO Datasheet, Version 2.0, 2025/12/28 (IT), Spalte H3-Pro-20.0; Stromwerte 16+16 A bzw. 20+20 A je MPPT sind pro String-Eingang, nicht aufsummiert",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fronius-primo-gen24-3-0-plus",
    "manufacturer": "Fronius",
    "model": "Primo GEN24 3.0 Plus",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 4.5,
    "max_dc_voltage_v": 600,
    "mppt_min_v": 190,
    "mppt_max_v": 530,
    "start_voltage_v": 80,
    "ac_power_kw": 3,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 22,
        "max_short_circuit_current_a": 41.25
      },
      {
        "input_count": 2,
        "max_input_current_a": 12,
        "max_short_circuit_current_a": 22
      }
    ],
    "source_note": "Fronius Primo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://www.fronius.com/de/help-center/solar-energie/products/solarwechselrichter/gen24/primo-gen24-plus/fronius-primo-gen24-3-0-plus",
    "verification": "datasheet",
    "source_title": "Fronius Primo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "fronius-primo-gen24-5-0-plus",
    "manufacturer": "Fronius",
    "model": "Primo GEN24 5.0 Plus",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 600,
    "mppt_min_v": 230,
    "mppt_max_v": 530,
    "start_voltage_v": 80,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 22,
        "max_short_circuit_current_a": 41.25
      },
      {
        "input_count": 2,
        "max_input_current_a": 12,
        "max_short_circuit_current_a": 22
      }
    ],
    "source_note": "Fronius Primo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://www.fronius.com/de/help-center/solar-energie/products/solarwechselrichter/gen24/primo-gen24-plus/fronius-primo-gen24-5-0-plus",
    "verification": "datasheet",
    "source_title": "Fronius Primo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "fronius-primo-gen24-6-0-plus",
    "manufacturer": "Fronius",
    "model": "Primo GEN24 6.0 Plus",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 9,
    "max_dc_voltage_v": 600,
    "mppt_min_v": 230,
    "mppt_max_v": 480,
    "start_voltage_v": 80,
    "ac_power_kw": 6,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 22,
        "max_short_circuit_current_a": 41.25
      },
      {
        "input_count": 2,
        "max_input_current_a": 12,
        "max_short_circuit_current_a": 22
      }
    ],
    "source_note": "Fronius Primo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://www.fronius.com/de/help-center/solar-energie/products/solarwechselrichter/gen24/primo-gen24-plus/fronius-primo-gen24-6-0-plus",
    "verification": "datasheet",
    "source_title": "Fronius Primo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "fronius-symo-15-0-3-m",
    "manufacturer": "Fronius",
    "model": "Symo 15.0-3-M",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 22.5,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 800,
    "start_voltage_v": 200,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 3,
        "max_input_current_a": 33,
        "max_short_circuit_current_a": 68
      },
      {
        "input_count": 3,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 56
      }
    ],
    "source_note": "Fronius Symo Technische Daten, M,06,0092,DE v24 Dec 2022 (S. 5, Spalte SYMO 15.0-3-M) | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://www.fronius.com/~/downloads/Solar%20Energy/Datasheets/SE_DS_Fronius_Symo_DE.pdf",
    "verification": "datasheet",
    "source_title": "Fronius Symo Technische Daten, M,06,0092,DE v24 Dec 2022 (S. 5, Spalte SYMO 15.0-3-M)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fronius-symo-17-5-3-m",
    "manufacturer": "Fronius",
    "model": "Symo 17.5-3-M",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 26.3,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 800,
    "start_voltage_v": 200,
    "ac_power_kw": 17.5,
    "mppts": [
      {
        "input_count": 3,
        "max_input_current_a": 33,
        "max_short_circuit_current_a": 68
      },
      {
        "input_count": 3,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 56
      }
    ],
    "source_note": "Fronius Symo Technische Daten, M,06,0092,DE v24 Dec 2022 (S. 5, Spalte SYMO 17.5-3-M) | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://www.fronius.com/~/downloads/Solar%20Energy/Datasheets/SE_DS_Fronius_Symo_DE.pdf",
    "verification": "datasheet",
    "source_title": "Fronius Symo Technische Daten, M,06,0092,DE v24 Dec 2022 (S. 5, Spalte SYMO 17.5-3-M)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fronius-symo-20-0-3-m",
    "manufacturer": "Fronius",
    "model": "Symo 20.0-3-M",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 800,
    "start_voltage_v": 200,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 3,
        "max_input_current_a": 33,
        "max_short_circuit_current_a": 68
      },
      {
        "input_count": 3,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 56
      }
    ],
    "source_note": "Fronius Symo Technische Daten, M,06,0092,DE v24 Dec 2022 (S. 5, Spalte SYMO 20.0-3-M) | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://www.fronius.com/~/downloads/Solar%20Energy/Datasheets/SE_DS_Fronius_Symo_DE.pdf",
    "verification": "datasheet",
    "source_title": "Fronius Symo Technische Daten, M,06,0092,DE v24 Dec 2022 (S. 5, Spalte SYMO 20.0-3-M)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "fronius-symo-gen24-10-0-plus",
    "manufacturer": "Fronius",
    "model": "Symo GEN24 10.0 Plus",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 278,
    "mppt_max_v": 800,
    "start_voltage_v": 80,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Fronius Symo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): max. PV-Generatorleistung 15 kWp (statt nutzbarer DC-Leistung)",
    "source_url": "https://www.fronius.com/de/help-center/solar-energie/products/solarwechselrichter/gen24/symo-gen24-plus/fronius-symo-gen24-10-0-plus",
    "verification": "datasheet",
    "source_title": "Fronius Symo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "fronius-symo-gen24-6-0-plus",
    "manufacturer": "Fronius",
    "model": "Symo GEN24 6.0 Plus",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 9,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 174,
    "mppt_max_v": 800,
    "start_voltage_v": 80,
    "ac_power_kw": 6,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Fronius Symo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): max. PV-Generatorleistung 9 kWp (statt nutzbarer DC-Leistung)",
    "source_url": "https://www.fronius.com/de/help-center/solar-energie/products/solarwechselrichter/gen24/symo-gen24-plus/fronius-symo-gen24-6-0-plus",
    "verification": "datasheet",
    "source_title": "Fronius Symo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "fronius-symo-gen24-8-0-plus",
    "manufacturer": "Fronius",
    "model": "Symo GEN24 8.0 Plus",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 12,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 224,
    "mppt_max_v": 800,
    "start_voltage_v": 80,
    "ac_power_kw": 8,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Fronius Symo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): max. PV-Generatorleistung 12 kWp (statt nutzbarer DC-Leistung)",
    "source_url": "https://www.fronius.com/de/help-center/solar-energie/products/solarwechselrichter/gen24/symo-gen24-plus/fronius-symo-gen24-8-0-plus",
    "verification": "datasheet",
    "source_title": "Fronius Symo GEN24 Plus, Technische Daten (Herstellerseite), abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "goodwe-gw10k-et",
    "manufacturer": "GoodWe",
    "model": "GW10K-ET",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 15.2
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 15.2
      }
    ],
    "source_note": "GoodWe ET / ET PLUS+ Series Datasheet, EMEA-EN, V1.1, 2024-03-12 (DC-Eingangsdaten identisch mit ET-Datasheet V5.0, 2020) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://emea.goodwe.com/Ftp/Downloads/Datasheet/EMEA/GW_ET%20PLUS+_Datasheet_EMEA-EN.pdf",
    "verification": "datasheet",
    "source_title": "GoodWe ET / ET PLUS+ Series Datasheet, EMEA-EN, V1.1, 2024-03-12 (DC-Eingangsdaten identisch mit ET-Datasheet V5.0, 2020)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "goodwe-gw10kn-et-plus-16a",
    "manufacturer": "GoodWe",
    "model": "GW10KN-ET",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 21.2
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 21.2
      }
    ],
    "source_note": "GoodWe ET PLUS+ (16A) Series Datasheet, EMEA-EN, V1.1, 2024-03-06 (GoodWe-Single page-20240306-EN-EMEA-V1.1) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://emea.goodwe.com/Ftp/Downloads/Datasheet/EMEA/GW_ET%20PLUS+(16A)_Datasheet_EMEA-EN.pdf",
    "verification": "datasheet",
    "source_title": "GoodWe ET PLUS+ (16A) Series Datasheet, EMEA-EN, V1.1, 2024-03-06 (GoodWe-Single page-20240306-EN-EMEA-V1.1)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "goodwe-gw10k-sdt-g2",
    "manufacturer": "GoodWe",
    "model": "GW10KT-DT",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 180,
    "mppt_max_v": 850,
    "start_voltage_v": 160,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 15.6
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 15.6
      }
    ],
    "source_note": "GoodWe SDT G2 Series 4-15K Datasheet, EN, V2.1, 2023-04-18 (GoodWe-Single page-20230418-EN-V2.1) | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://emea.goodwe.com/Ftp/EN/Downloads/Datasheet/GW_SDT%20G2%204-15K_Datasheet-EN.pdf",
    "verification": "datasheet",
    "source_title": "GoodWe SDT G2 Series 4-15K Datasheet, EN, V2.1, 2023-04-18 (GoodWe-Single page-20230418-EN-V2.1)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "goodwe-gw15k-et",
    "manufacturer": "GoodWe",
    "model": "GW15K-ET",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 22.5,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 850,
    "start_voltage_v": 200,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 38
      },
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 38
      }
    ],
    "source_note": "GoodWe ET Series 15-30kW Datasheet, EMEA-EN, V2.1, 2024-12-03 (GoodWe-Single page-20241203-EN-V2.1), Spalte GW15K-ET | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://emea.goodwe.com/Ftp/Downloads/Datasheet/EMEA/GW_ET%2015-30kW_Datasheet-EN.pdf",
    "verification": "datasheet",
    "source_title": "GoodWe ET Series 15-30kW Datasheet, EMEA-EN, V2.1, 2024-12-03 (GoodWe-Single page-20241203-EN-V2.1), Spalte GW15K-ET",
    "retrieved": "2026-11-28"
  },
  {
    "id": "goodwe-gw20k-et",
    "manufacturer": "GoodWe",
    "model": "GW20K-ET",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 850,
    "start_voltage_v": 200,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 38
      },
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 38
      }
    ],
    "source_note": "GoodWe ET 20-30kW Series Datasheet, EMEA-EN, V1.1, 2025-09-28 (GoodWe-Single page-20250928-EMEA-EN-V1.1) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://emea.goodwe.com/Ftp/Downloads/Datasheet/EMEA/GW_ET-20-30kW_Datasheet_EMEA-EN.pdf",
    "verification": "datasheet",
    "source_title": "GoodWe ET 20-30kW Series Datasheet, EMEA-EN, V1.1, 2025-09-28 (GoodWe-Single page-20250928-EMEA-EN-V1.1)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "goodwe-gw5k-dns",
    "manufacturer": "GoodWe",
    "model": "GW5000D-NS",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": 600,
    "mppt_min_v": 80,
    "mppt_max_v": 550,
    "start_voltage_v": 80,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 11,
        "max_short_circuit_current_a": 13.8
      },
      {
        "input_count": 1,
        "max_input_current_a": 11,
        "max_short_circuit_current_a": 13.8
      }
    ],
    "source_note": "GoodWe DNS Series 3-6kW Datasheet, EMEA-EN, V1.1, 2022-10-10 (GoodWe-Single page-20221010-EN-EMEA-V1.1). Ein GW10K-DNS existiert nicht; daher GW5000D-NS als 5-kW-Vertreter der DNS-Serie. | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://emea.goodwe.com/Ftp/Downloads/Datasheet/EMEA/GW_DNS_Datasheet_EMEA-EN.pdf",
    "verification": "datasheet",
    "source_title": "GoodWe DNS Series 3-6kW Datasheet, EMEA-EN, V1.1, 2022-10-10 (GoodWe-Single page-20221010-EN-EMEA-V1.1). Ein GW10K-DNS existiert nicht; daher GW5000D-NS als 5-kW-Vertreter der DNS-Serie.",
    "retrieved": "2026-11-28"
  },
  {
    "id": "goodwe-gw5k-et",
    "manufacturer": "GoodWe",
    "model": "GW5K-ET",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 850,
    "start_voltage_v": 180,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 15.2
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 15.2
      }
    ],
    "source_note": "GoodWe ET / ET PLUS+ Series Datasheet, EMEA-EN, V1.1, 2024-03-12 (DC-Eingangsdaten identisch mit ET-Datasheet V5.0, 2020) | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://emea.goodwe.com/Ftp/Downloads/Datasheet/EMEA/GW_ET%20PLUS+_Datasheet_EMEA-EN.pdf",
    "verification": "datasheet",
    "source_title": "GoodWe ET / ET PLUS+ Series Datasheet, EMEA-EN, V1.1, 2024-03-12 (DC-Eingangsdaten identisch mit ET-Datasheet V5.0, 2020)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-mid-15ktl3-x",
    "manufacturer": "Growatt",
    "model": "MID 15KTL3-X",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 22.5,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 250,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 33.8
      },
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 33.8
      }
    ],
    "source_note": "Growatt MID 15~25KTL3-X datasheet (EN), Update 2026.5 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://en.growatt.com/upload/file/MID%2015~25KTL3-X%202026.5%20Update.pdf",
    "verification": "datasheet",
    "source_title": "Growatt MID 15~25KTL3-X datasheet (EN), Update 2026.5",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-mid-20ktl3-x",
    "manufacturer": "Growatt",
    "model": "MID 20KTL3-X",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 250,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 33.8
      },
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 33.8
      }
    ],
    "source_note": "Growatt MID 15~25KTL3-X datasheet (EN), Update 2026.5 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://en.growatt.com/upload/file/MID%2015~25KTL3-X%202026.5%20Update.pdf",
    "verification": "datasheet",
    "source_title": "Growatt MID 15~25KTL3-X datasheet (EN), Update 2026.5",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-mid-25ktl3-x",
    "manufacturer": "Growatt",
    "model": "MID 25KTL3-X",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 37.5,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 250,
    "ac_power_kw": 25,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 33.8
      },
      {
        "input_count": 3,
        "max_input_current_a": 40.5,
        "max_short_circuit_current_a": 50.7
      }
    ],
    "source_note": "Growatt MID 15~25KTL3-X datasheet (EN), Update 2026.5; MPPT2 hat 3 String-Eingänge (Handbuch MID 17-25KTL3-X, Hinweis S. 32) | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://en.growatt.com/upload/file/MID%2015~25KTL3-X%202026.5%20Update.pdf",
    "verification": "datasheet",
    "source_title": "Growatt MID 15~25KTL3-X datasheet (EN), Update 2026.5; MPPT2 hat 3 String-Eingänge (Handbuch MID 17-25KTL3-X, Hinweis S. 32)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-mid-30ktl3-x",
    "manufacturer": "Growatt",
    "model": "MID 30KTL3-X",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 45,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 250,
    "ac_power_kw": 30,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 2,
        "max_input_current_a": 26,
        "max_short_circuit_current_a": 32
      }
    ],
    "source_note": "Growatt MID 25~40KTL3-X EU datasheet (EN), Update 2026.5, preliminary | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://en.growatt.com/upload/file/Growatt%20MID%2025~40KTL3-X_EU%202026.5%20Update.pdf",
    "verification": "datasheet",
    "source_title": "Growatt MID 25~40KTL3-X EU datasheet (EN), Update 2026.5, preliminary",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-min-5000tl-xh",
    "manufacturer": "Growatt",
    "model": "MIN 5000TL-XH",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 10,
    "max_dc_voltage_v": 550,
    "mppt_min_v": 70,
    "mppt_max_v": 550,
    "start_voltage_v": 100,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 16.9
      },
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 16.9
      }
    ],
    "source_note": "Growatt MIN 2500~6000TL-XH datasheet (ES), 2022-11-23 | Akku: nachrüstbar (Hochvolt, ARK XH), Notstrom: nein (kein Backup-Ausgang) laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): MPPT1 2 String-Anschlüsse; Notstrom nur mit externer Back-up-Box (ASB), daher backup=false belassen",
    "source_url": "https://es.growatt.com/upload/file/20221123/7d22523b1dc5e6d92dbbfb4225138edd.pdf",
    "verification": "datasheet",
    "source_title": "Growatt MIN 2500~6000TL-XH datasheet (ES), 2022-11-23",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-min-6000tl-xh",
    "manufacturer": "Growatt",
    "model": "MIN 6000TL-XH",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 10,
    "max_dc_voltage_v": 550,
    "mppt_min_v": 70,
    "mppt_max_v": 550,
    "start_voltage_v": 100,
    "ac_power_kw": 6,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 16.9
      },
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 16.9
      }
    ],
    "source_note": "Growatt MIN 2500~6000TL-XH datasheet (ES), 2022-11-23 | Akku: nachrüstbar (Hochvolt, ARK XH), Notstrom: nein (kein Backup-Ausgang) laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): MPPT1 2 String-Anschlüsse; Notstrom nur mit externer Back-up-Box (ASB), daher backup=false belassen",
    "source_url": "https://es.growatt.com/upload/file/20221123/7d22523b1dc5e6d92dbbfb4225138edd.pdf",
    "verification": "datasheet",
    "source_title": "Growatt MIN 2500~6000TL-XH datasheet (ES), 2022-11-23",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-mod-10ktl3-xh",
    "manufacturer": "Growatt",
    "model": "MOD 10KTL3-XH",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 20,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 140,
    "mppt_max_v": 1000,
    "start_voltage_v": 160,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Growatt MOD 3~10KTL3-XH datasheet (NL), 2022-11-21 | Akku: nachrüstbar (Hochvolt, ARK XH), Notstrom: nein (kein Backup-Ausgang) laut Datenblatt.",
    "source_url": "https://nl.growatt.com/upload/file/20221121/02740b7ae3cca45f77073b645be057d3.pdf",
    "verification": "datasheet",
    "source_title": "Growatt MOD 3~10KTL3-XH datasheet (NL), 2022-11-21",
    "retrieved": "2026-11-28"
  },
  {
    "id": "growatt-sph-10000tl3-bh",
    "manufacturer": "Growatt",
    "model": "SPH 10000TL3 BH",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 13,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 160,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12,
        "max_short_circuit_current_a": null
      },
      {
        "input_count": 1,
        "max_input_current_a": 12,
        "max_short_circuit_current_a": null
      }
    ],
    "source_note": "Growatt SPH8000TL3-BH / SPH10000TL3-BH datasheet (PL), 2020; Kurzschlussstrom im Datenblatt nicht angegeben | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://growatt.pl/wp-content/uploads/2020/04/Growatt-SPH7000TL3-BH-SPH10000TL3-BH.pdf",
    "verification": "datasheet",
    "source_title": "Growatt SPH8000TL3-BH / SPH10000TL3-BH datasheet (PL), 2020; Kurzschlussstrom im Datenblatt nicht angegeben",
    "retrieved": "2026-11-28"
  },
  {
    "id": "huawei-sun2000-10k-map0",
    "manufacturer": "Huawei",
    "model": "SUN2000-10K-MAP0",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 18,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 160,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 22
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 22
      }
    ],
    "source_note": "Huawei SUN2000-5/6/8/10/12K-MAP0, Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/de/products/SUN2000-5-12K-MAP0/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-5/6/8/10/12K-MAP0, Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "huawei-sun2000-10ktl-m1",
    "manufacturer": "Huawei",
    "model": "SUN2000-10KTL-M1",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 140,
    "mppt_max_v": 980,
    "start_voltage_v": 200,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 19.5
      },
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 19.5
      }
    ],
    "source_note": "Huawei SUN2000-3/4/5/6/8/10KTL-M1 (High Current Version), Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/eg/products/SUN2000-3-4-5-6-8-10KTL-M1/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-3/4/5/6/8/10KTL-M1 (High Current Version), Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "huawei-sun2000-12k-map0",
    "manufacturer": "Huawei",
    "model": "SUN2000-12K-MAP0",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 22,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 160,
    "ac_power_kw": 12,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 22
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 22
      }
    ],
    "source_note": "Huawei SUN2000-5/6/8/10/12K-MAP0, Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/de/products/SUN2000-5-12K-MAP0/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-5/6/8/10/12K-MAP0, Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "huawei-sun2000-15ktl-m5",
    "manufacturer": "Huawei",
    "model": "SUN2000-15KTL-M5",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 22.5,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 200,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 40
      }
    ],
    "source_note": "Huawei SUN2000-12/15/17/20/25KTL-M5, Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/th/products/SUN2000-12-15-17-20-25KTL-M5/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-12/15/17/20/25KTL-M5, Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "huawei-sun2000-17ktl-m2",
    "manufacturer": "Huawei",
    "model": "SUN2000-17KTL-M2",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 25.5,
    "max_dc_voltage_v": 1080,
    "mppt_min_v": 160,
    "mppt_max_v": 950,
    "start_voltage_v": 200,
    "ac_power_kw": 17,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 39
      },
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 39
      }
    ],
    "source_note": "Huawei SUN2000-12/15/17/20KTL-M2 (Versión de Alta Corriente) Datenblatt (ES), solar.huawei.com, ohne Datumsangabe; MPP-Bereich bei Nennleistung 17KTL 400–850 V | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/download?p=%2F-%2Fmedia%2FSolarV4%2Fsolar-version2%2Feurope%2Fes%2Fprofessionals%2Fall-products%2Fresidential%2Fsmart-energy-controller%2FSUN2000-12-15-17-20KTL-M2-High-Current-Version%2FSUN2000-12-20KTL-M2-High-Current-Version.pdf",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-12/15/17/20KTL-M2 (Versión de Alta Corriente) Datenblatt (ES), solar.huawei.com, ohne Datumsangabe; MPP-Bereich bei Nennleistung 17KTL 400–850 V",
    "retrieved": "2026-11-28"
  },
  {
    "id": "huawei-sun2000-20ktl-m2",
    "manufacturer": "Huawei",
    "model": "SUN2000-20KTL-M2",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1080,
    "mppt_min_v": 160,
    "mppt_max_v": 950,
    "start_voltage_v": 200,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 39
      },
      {
        "input_count": 2,
        "max_input_current_a": 27,
        "max_short_circuit_current_a": 39
      }
    ],
    "source_note": "Huawei SUN2000-12/15/17/20KTL-M2 (Versión de Alta Corriente) Datenblatt (ES), solar.huawei.com, ohne Datumsangabe; MPP-Bereich bei Nennleistung 20KTL 450–850 V | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/download?p=%2F-%2Fmedia%2FSolarV4%2Fsolar-version2%2Feurope%2Fes%2Fprofessionals%2Fall-products%2Fresidential%2Fsmart-energy-controller%2FSUN2000-12-15-17-20KTL-M2-High-Current-Version%2FSUN2000-12-20KTL-M2-High-Current-Version.pdf",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-12/15/17/20KTL-M2 (Versión de Alta Corriente) Datenblatt (ES), solar.huawei.com, ohne Datumsangabe; MPP-Bereich bei Nennleistung 20KTL 450–850 V",
    "retrieved": "2026-11-28"
  },
  {
    "id": "huawei-sun2000-25ktl-m5",
    "manufacturer": "Huawei",
    "model": "SUN2000-25KTL-M5",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 37.5,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 200,
    "mppt_max_v": 1000,
    "start_voltage_v": 200,
    "ac_power_kw": 25,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 40
      }
    ],
    "source_note": "Huawei SUN2000-12/15/17/20/25KTL-M5, Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/th/products/SUN2000-12-15-17-20-25KTL-M5/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-12/15/17/20/25KTL-M5, Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "huawei-sun2000-5k-map0",
    "manufacturer": "Huawei",
    "model": "SUN2000-5K-MAP0",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 9,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 160,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 22
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 22
      }
    ],
    "source_note": "Huawei SUN2000-5/6/8/10/12K-MAP0, Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/de/products/SUN2000-5-12K-MAP0/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-5/6/8/10/12K-MAP0, Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "huawei-sun2000-5ktl-m1",
    "manufacturer": "Huawei",
    "model": "SUN2000-5KTL-M1",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 140,
    "mppt_max_v": 980,
    "start_voltage_v": 200,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 19.5
      },
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 19.5
      }
    ],
    "source_note": "Huawei SUN2000-3/4/5/6/8/10KTL-M1 (High Current Version), Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/eg/products/SUN2000-3-4-5-6-8-10KTL-M1/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-3/4/5/6/8/10KTL-M1 (High Current Version), Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "huawei-sun2000-8ktl-m1",
    "manufacturer": "Huawei",
    "model": "SUN2000-8KTL-M1",
    "battery": "battery_ready",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 12,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 140,
    "mppt_max_v": 980,
    "start_voltage_v": 200,
    "ac_power_kw": 8,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 19.5
      },
      {
        "input_count": 1,
        "max_input_current_a": 13.5,
        "max_short_circuit_current_a": 19.5
      }
    ],
    "source_note": "Huawei SUN2000-3/4/5/6/8/10KTL-M1 (High Current Version), Technische Daten, abgerufen 2026-11-27 | Akku: nachrüstbar (Hochvolt, LUNA2000), Notstrom: nein (nur mit separater Backup-Box) laut Datenblatt.",
    "source_url": "https://solar.huawei.com/eg/products/SUN2000-3-4-5-6-8-10KTL-M1/specs/",
    "verification": "datasheet",
    "source_title": "Huawei SUN2000-3/4/5/6/8/10KTL-M1 (High Current Version), Technische Daten, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "kostal-plenticore-g3-l-15",
    "manufacturer": "Kostal",
    "model": "PLENTICORE G3 L 15",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 22.5,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 170,
    "mppt_max_v": 800,
    "start_voltage_v": 95,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 42
      },
      {
        "input_count": 1,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 42
      }
    ],
    "source_note": "KOSTAL PLENTICORE G3 Technische Daten (BA) + Technical Specification with battery, DOC03307617, 11/2026; Spalte L 15; DC3 ist kombinierter PV-/Batterie-Eingang und hier nicht als PV-MPPT gezählt. | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: nein (nur mit Zubehör/Schalter) laut Datenblatt.",
    "source_url": "https://documents.kostal.com/PLENTICORE-G3/BA/en-GB/417216395.html",
    "verification": "datasheet",
    "source_title": "KOSTAL PLENTICORE G3 Technische Daten (BA) + Technical Specification with battery, DOC03307617, 11/2026; Spalte L 15; DC3 ist kombinierter PV-/Batterie-Eingang und hier nicht als PV-MPPT gezählt.",
    "retrieved": "2026-11-28"
  },
  {
    "id": "kostal-plenticore-g3-l-20",
    "manufacturer": "Kostal",
    "model": "PLENTICORE G3 L 20",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 227,
    "mppt_max_v": 800,
    "start_voltage_v": 95,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 42
      },
      {
        "input_count": 1,
        "max_input_current_a": 30,
        "max_short_circuit_current_a": 42
      }
    ],
    "source_note": "KOSTAL PLENTICORE G3 Technische Daten (BA) + Technical Specification with battery, DOC03307617, 11/2026; Spalte L 20; DC3 ist kombinierter PV-/Batterie-Eingang und hier nicht als PV-MPPT gezählt. | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: nein (nur mit Zubehör/Schalter) laut Datenblatt.",
    "source_url": "https://documents.kostal.com/PLENTICORE-G3/BA/en-GB/417216395.html",
    "verification": "datasheet",
    "source_title": "KOSTAL PLENTICORE G3 Technische Daten (BA) + Technical Specification with battery, DOC03307617, 11/2026; Spalte L 20; DC3 ist kombinierter PV-/Batterie-Eingang und hier nicht als PV-MPPT gezählt.",
    "retrieved": "2026-11-28"
  },
  {
    "id": "kostal-plenticore-g3-m-10",
    "manufacturer": "Kostal",
    "model": "PLENTICORE G3 M 10",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 800,
    "start_voltage_v": 95,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 17,
        "max_short_circuit_current_a": 23.8
      },
      {
        "input_count": 1,
        "max_input_current_a": 17,
        "max_short_circuit_current_a": 23.8
      }
    ],
    "source_note": "KOSTAL PLENTICORE G3 Technische Daten (BA) + Technical Specification with battery, DOC03307617, 11/2026. Hinweis: Ein 'G3 L 10' existiert nicht; die 10-kW-Klasse ist PLENTICORE G3 M 10 (L = 15/17.5/20 kW). DC3 ist kombinierter PV-/Batterie-Eingang und hier nicht als PV-MPPT gezählt. | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: nein (nur mit Zubehör/Schalter) laut Datenblatt.",
    "source_url": "https://documents.kostal.com/PLENTICORE-G3/BA/en-GB/417216395.html",
    "verification": "datasheet",
    "source_title": "KOSTAL PLENTICORE G3 Technische Daten (BA) + Technical Specification with battery, DOC03307617, 11/2026. Hinweis: Ein 'G3 L 10' existiert nicht; die 10-kW-Klasse ist PLENTICORE G3 M 10 (L = 15/17.5/20 kW). DC3 ist kombinierter PV-/Batterie-Eingang und hier nicht als PV-MPPT gezählt.",
    "retrieved": "2026-11-28"
  },
  {
    "id": "kostal-plenticore-plus-10",
    "manufacturer": "Kostal",
    "model": "PLENTICORE plus 10 G2",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 405,
    "mppt_max_v": 720,
    "start_voltage_v": 150,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 21
      },
      {
        "input_count": 1,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 21
      }
    ],
    "source_note": "KOSTAL PLENTICORE plus G2 Datenblatt, 3.0-10 kW, EN, DOC02993348, 02/2026 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: nein (nur mit Zubehör/Schalter) laut Datenblatt.",
    "source_url": "https://www.kostal-solar-electric.com/fileadmin/downloadcenter/kse/DB/PLENTICORE-G2/DB_PLENTICORE_plus-G2_en.pdf",
    "verification": "datasheet",
    "source_title": "KOSTAL PLENTICORE plus G2 Datenblatt, 3.0-10 kW, EN, DOC02993348, 02/2026",
    "retrieved": "2026-11-28"
  },
  {
    "id": "kostal-plenticore-plus-5-5",
    "manufacturer": "Kostal",
    "model": "PLENTICORE plus 5.5 G2",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": false,
    "max_pv_power_kw": 8.25,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 225,
    "mppt_max_v": 720,
    "start_voltage_v": 150,
    "ac_power_kw": 5.5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 21
      },
      {
        "input_count": 1,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 21
      }
    ],
    "source_note": "KOSTAL PLENTICORE plus G2 Datenblatt, 3.0-10 kW, EN, DOC02993348, 02/2026 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: nein (nur mit Zubehör/Schalter) laut Datenblatt.",
    "source_url": "https://www.kostal-solar-electric.com/fileadmin/downloadcenter/kse/DB/PLENTICORE-G2/DB_PLENTICORE_plus-G2_en.pdf",
    "verification": "datasheet",
    "source_title": "KOSTAL PLENTICORE plus G2 Datenblatt, 3.0-10 kW, EN, DOC02993348, 02/2026",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sma-sunny-boy-3-0",
    "manufacturer": "SMA",
    "model": "Sunny Boy 3.0",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 5.5,
    "max_dc_voltage_v": 600,
    "mppt_min_v": 110,
    "mppt_max_v": 500,
    "start_voltage_v": 125,
    "ac_power_kw": 3,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 2,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "SMA Sunny Boy 3.0/3.6/4.0 (SBxx-1AV-41), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://manuals.sma.de/SBxx-1AV-41/de-DE/4177679243.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Boy 3.0/3.6/4.0 (SBxx-1AV-41), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "sma-sunny-boy-5-0",
    "manufacturer": "SMA",
    "model": "Sunny Boy 5.0",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 600,
    "mppt_min_v": 175,
    "mppt_max_v": 500,
    "start_voltage_v": 125,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 2,
        "max_input_current_a": 15,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "SMA Sunny Boy 5.0/6.0 (SBxx-1AV-41), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://manuals.sma.de/SBxx-1AV-41/de-DE/4177754251.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Boy 5.0/6.0 (SBxx-1AV-41), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "sma-sunny-tripower-15000tl-30",
    "manufacturer": "SMA",
    "model": "Sunny Tripower 15000TL-30",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 27,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 240,
    "mppt_max_v": 800,
    "start_voltage_v": 188,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 3,
        "max_input_current_a": 33,
        "max_short_circuit_current_a": 43
      },
      {
        "input_count": 3,
        "max_input_current_a": 33,
        "max_short_circuit_current_a": 43
      }
    ],
    "source_note": "SMA Sunny Tripower 15000TL/20000TL/25000TL Betriebsanleitung, Kapitel Technische Daten (DC-Eingang), manuals.sma.de, abgerufen 2026-11-28; Spalte STP 15000TL-30 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): max. Generatorleistung 27 kWp (statt Bemessungsleistung DC)",
    "source_url": "https://manuals.sma.de/STPTL-30/de-DE/43470603.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Tripower 15000TL/20000TL/25000TL Betriebsanleitung, Kapitel Technische Daten (DC-Eingang), manuals.sma.de, abgerufen 2026-11-28; Spalte STP 15000TL-30",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sma-sunny-tripower-20000tl-30",
    "manufacturer": "SMA",
    "model": "Sunny Tripower 20000TL-30",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 36,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 320,
    "mppt_max_v": 800,
    "start_voltage_v": 188,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 3,
        "max_input_current_a": 33,
        "max_short_circuit_current_a": 43
      },
      {
        "input_count": 3,
        "max_input_current_a": 33,
        "max_short_circuit_current_a": 43
      }
    ],
    "source_note": "SMA Sunny Tripower 15000TL/20000TL/25000TL Betriebsanleitung, Kapitel Technische Daten (DC-Eingang), manuals.sma.de, abgerufen 2026-11-28; Spalte STP 20000TL-30 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt. | Korrigiert 10.12.2026 nach Datenblatt-Gegenprüfung (verify-2026-12-09): max. Generatorleistung 36 kWp (statt Bemessungsleistung DC)",
    "source_url": "https://manuals.sma.de/STPTL-30/de-DE/43470603.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Tripower 15000TL/20000TL/25000TL Betriebsanleitung, Kapitel Technische Daten (DC-Eingang), manuals.sma.de, abgerufen 2026-11-28; Spalte STP 20000TL-30",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sma-sunny-tripower-smart-energy-10-0",
    "manufacturer": "SMA",
    "model": "Sunny Tripower Smart Energy 10.0",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 280,
    "mppt_max_v": 800,
    "start_voltage_v": 180,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 40
      }
    ],
    "source_note": "SMA Sunny Tripower 5.0/6.0/8.0/10.0 Smart Energy (STPx0-3SE-40), Betriebsanleitung DC-Eingang PV, abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://manuals.sma.de/STPxx3SE40/de-DE/14416373771.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Tripower 5.0/6.0/8.0/10.0 Smart Energy (STPx0-3SE-40), Betriebsanleitung DC-Eingang PV, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "sma-sunny-tripower-smart-energy-5-0",
    "manufacturer": "SMA",
    "model": "Sunny Tripower Smart Energy 5.0",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 210,
    "mppt_max_v": 800,
    "start_voltage_v": 180,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "SMA Sunny Tripower 5.0/6.0/8.0/10.0 Smart Energy (STPx0-3SE-40), Betriebsanleitung DC-Eingang PV, abgerufen 2026-11-27 | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://manuals.sma.de/STPxx3SE40/de-DE/14416373771.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Tripower 5.0/6.0/8.0/10.0 Smart Energy (STPx0-3SE-40), Betriebsanleitung DC-Eingang PV, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "sma-sunny-tripower-x-12",
    "manufacturer": "SMA",
    "model": "Sunny Tripower X 12",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 18,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 1000,
    "start_voltage_v": 188,
    "ac_power_kw": 12,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      },
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      },
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      }
    ],
    "source_note": "SMA Sunny Tripower X 12/15/20/25 (STPxx-50), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://manuals.sma.de/STPxx50/de-DE/12078744715.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Tripower X 12/15/20/25 (STPxx-50), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "sma-sunny-tripower-x-20",
    "manufacturer": "SMA",
    "model": "Sunny Tripower X 20",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 1000,
    "start_voltage_v": 188,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      },
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      },
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      }
    ],
    "source_note": "SMA Sunny Tripower X 12/15/20/25 (STPxx-50), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://manuals.sma.de/STPxx50/de-DE/12078744715.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Tripower X 12/15/20/25 (STPxx-50), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "sma-sunny-tripower-x-25",
    "manufacturer": "SMA",
    "model": "Sunny Tripower X 25",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 37.5,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 1000,
    "start_voltage_v": 188,
    "ac_power_kw": 25,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      },
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      },
      {
        "input_count": 2,
        "max_input_current_a": 24,
        "max_short_circuit_current_a": 37.5
      }
    ],
    "source_note": "SMA Sunny Tripower X 12/15/20/25 (STPxx-50), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27 | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://manuals.sma.de/STPxx50/de-DE/12078744715.html",
    "verification": "datasheet",
    "source_title": "SMA Sunny Tripower X 12/15/20/25 (STPxx-50), Betriebsanleitung Technische Daten DC-Eingang, abgerufen 2026-11-27",
    "retrieved": "2026-11-27"
  },
  {
    "id": "solax-x3-hybrid-g4-10-0",
    "manufacturer": "SolaX",
    "model": "X3-HYBRID-10.0-D",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 20,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 180,
    "mppt_max_v": 950,
    "start_voltage_v": 200,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 28,
        "max_short_circuit_current_a": 35
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Datenblatt X3-HYBRID G4, V3.5.1 (Doc 650.00010.00), Dreiphasiger Hybridwechselrichter für den Heimbereich | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://de.solaxpower.com/uploads/file/x3-hybrid-g4-datasheet-de.pdf",
    "verification": "datasheet",
    "source_title": "Datenblatt X3-HYBRID G4, V3.5.1 (Doc 650.00010.00), Dreiphasiger Hybridwechselrichter für den Heimbereich",
    "retrieved": "2026-11-28"
  },
  {
    "id": "solax-x3-hybrid-g4-5-0",
    "manufacturer": "SolaX",
    "model": "X3-HYBRID-5.0-D",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 10,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 180,
    "mppt_max_v": 950,
    "start_voltage_v": 200,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Datenblatt X3-HYBRID G4, V3.5.1 (Doc 650.00010.00), Dreiphasiger Hybridwechselrichter für den Heimbereich | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://de.solaxpower.com/uploads/file/x3-hybrid-g4-datasheet-de.pdf",
    "verification": "datasheet",
    "source_title": "Datenblatt X3-HYBRID G4, V3.5.1 (Doc 650.00010.00), Dreiphasiger Hybridwechselrichter für den Heimbereich",
    "retrieved": "2026-11-28"
  },
  {
    "id": "solax-x3-ultra-15",
    "manufacturer": "SolaX",
    "model": "X3-ULT-15K",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 160,
    "mppt_max_v": 950,
    "start_voltage_v": 200,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 36,
        "max_short_circuit_current_a": 45
      },
      {
        "input_count": 2,
        "max_input_current_a": 36,
        "max_short_circuit_current_a": 45
      }
    ],
    "source_note": "Datenblatt X3-ULTRA, V2.1.1 (Doc 650.00038.00), Dreiphasiger Hybridwechselrichter für Gewerbe und Industrie | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://de.solaxpower.com/uploads/file/x3-ultra-datasheet-de.pdf",
    "verification": "datasheet",
    "source_title": "Datenblatt X3-ULTRA, V2.1.1 (Doc 650.00038.00), Dreiphasiger Hybridwechselrichter für Gewerbe und Industrie",
    "retrieved": "2026-11-28"
  },
  {
    "id": "solax-x3-ultra-20",
    "manufacturer": "SolaX",
    "model": "X3-ULT-20K",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 40,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 160,
    "mppt_max_v": 950,
    "start_voltage_v": 200,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 36,
        "max_short_circuit_current_a": 45
      },
      {
        "input_count": 2,
        "max_input_current_a": 36,
        "max_short_circuit_current_a": 45
      }
    ],
    "source_note": "Datenblatt X3-ULTRA, V2.1.1 (Doc 650.00038.00), Dreiphasiger Hybridwechselrichter für Gewerbe und Industrie | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://de.solaxpower.com/uploads/file/x3-ultra-datasheet-de.pdf",
    "verification": "datasheet",
    "source_title": "Datenblatt X3-ULTRA, V2.1.1 (Doc 650.00038.00), Dreiphasiger Hybridwechselrichter für Gewerbe und Industrie",
    "retrieved": "2026-11-28"
  },
  {
    "id": "solis-s6-gr3p10k",
    "manufacturer": "Solis",
    "model": "S6-GR3P10K",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 160,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 21,
        "max_short_circuit_current_a": 26.5
      },
      {
        "input_count": 1,
        "max_input_current_a": 21,
        "max_short_circuit_current_a": 26.5
      }
    ],
    "source_note": "Solis Datenblatt S6-GR3P(3-10)K02-NV-ND, GLOBAL V2.7, 2025-07 (Modellspalte 10K) | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://www.solisinverters.com/uploads/file/Solis_Inverter_S6-GR3P(3-10)K02-NV-ND_Datasheet_GLOBAL_V2,7_202507.pdf",
    "verification": "datasheet",
    "source_title": "Solis Datenblatt S6-GR3P(3-10)K02-NV-ND, GLOBAL V2.7, 2025-07 (Modellspalte 10K)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "solis-s6-gr3p5k",
    "manufacturer": "Solis",
    "model": "S6-GR3P5K",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 160,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 21,
        "max_short_circuit_current_a": 26.5
      },
      {
        "input_count": 1,
        "max_input_current_a": 21,
        "max_short_circuit_current_a": 26.5
      }
    ],
    "source_note": "Solis Datenblatt S6-GR3P(3-10)K02-NV-ND, GLOBAL V2.7, 2025-07 (Modellspalte 5K) | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://www.solisinverters.com/uploads/file/Solis_Inverter_S6-GR3P(3-10)K02-NV-ND_Datasheet_GLOBAL_V2,7_202507.pdf",
    "verification": "datasheet",
    "source_title": "Solis Datenblatt S6-GR3P(3-10)K02-NV-ND, GLOBAL V2.7, 2025-07 (Modellspalte 5K)",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sungrow-sg10rt",
    "manufacturer": "Sungrow",
    "model": "SG10RT",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 180,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 16
      }
    ],
    "source_note": "Datasheet SG5.0/6.0/7.0/8.0/10/12RT, Version 18 (© 2022), Multi-MPPT String Inverter for 1000 Vdc System | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://info-support.sungrowpower.com/application/pdf/2023/03/15/DS_20230228_SG5.0_6.0_7.0_8.0_10_12RT_Datasheet_V18_EN.pdf",
    "verification": "datasheet",
    "source_title": "Datasheet SG5.0/6.0/7.0/8.0/10/12RT, Version 18 (© 2022), Multi-MPPT String Inverter for 1000 Vdc System",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sungrow-sg20rt",
    "manufacturer": "Sungrow",
    "model": "SG20RT",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 180,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 32
      },
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 32
      }
    ],
    "source_note": "Datasheet SG15/17/20RT, Version 18 (© 2022), Multi-MPPT String Inverter for 1000 Vdc System | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://info-support.sungrowpower.com/application/pdf/2023/03/15/DS_20230228_SG15_17_20RT_Datasheet_V18_EN.pdf",
    "verification": "datasheet",
    "source_title": "Datasheet SG15/17/20RT, Version 18 (© 2022), Multi-MPPT String Inverter for 1000 Vdc System",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sungrow-sg5-0rt",
    "manufacturer": "Sungrow",
    "model": "SG5.0RT",
    "battery": "none",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 1100,
    "mppt_min_v": 160,
    "mppt_max_v": 1000,
    "start_voltage_v": 180,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 16
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 16
      }
    ],
    "source_note": "Datasheet SG5.0/6.0/7.0/8.0/10/12RT, Version 18 (© 2022), Multi-MPPT String Inverter for 1000 Vdc System | Akku: keiner (reiner String-Wechselrichter) laut Datenblatt.",
    "source_url": "https://info-support.sungrowpower.com/application/pdf/2023/03/15/DS_20230228_SG5.0_6.0_7.0_8.0_10_12RT_Datasheet_V18_EN.pdf",
    "verification": "datasheet",
    "source_title": "Datasheet SG5.0/6.0/7.0/8.0/10/12RT, Version 18 (© 2022), Multi-MPPT String Inverter for 1000 Vdc System",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sungrow-sh10rt",
    "manufacturer": "Sungrow",
    "model": "SH10RT",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 15,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 200,
    "mppt_max_v": 950,
    "start_voltage_v": 250,
    "ac_power_kw": 10,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 16
      },
      {
        "input_count": 2,
        "max_input_current_a": 25,
        "max_short_circuit_current_a": 32
      }
    ],
    "source_note": "Datenblatt SH5.0/6.0/8.0/10RT, Version 22.1 (© 2024), Dreiphasiger Hybrid-Wechselrichter für Eigenheime | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://ger.sungrowpower.com/upload/file/20240916/DE_DS_SH5.0RT_6.0RT_8.0RT_10RT_Datenblatt.pdf",
    "verification": "datasheet",
    "source_title": "Datenblatt SH5.0/6.0/8.0/10RT, Version 22.1 (© 2024), Dreiphasiger Hybrid-Wechselrichter für Eigenheime",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sungrow-sh15t",
    "manufacturer": "Sungrow",
    "model": "SH15T",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 30,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 950,
    "start_voltage_v": 180,
    "ac_power_kw": 15,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Sungrow SH5T–SH25T User Manual, SH5_6_8_10_12_15_20_25T-UEN-Ver17-202504, Kapitel 11.1 Technical Data, Spalte SH15T | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://info-support.sungrowpower.com/product-materials/6c107da6-9979-42e0-8247-2e8b515125e8.pdf",
    "verification": "datasheet",
    "source_title": "Sungrow SH5T–SH25T User Manual, SH5_6_8_10_12_15_20_25T-UEN-Ver17-202504, Kapitel 11.1 Technical Data, Spalte SH15T",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sungrow-sh20t",
    "manufacturer": "Sungrow",
    "model": "SH20T",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 40,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 950,
    "start_voltage_v": 180,
    "ac_power_kw": 20,
    "mppts": [
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 2,
        "max_input_current_a": 32,
        "max_short_circuit_current_a": 40
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Sungrow SH5T–SH25T User Manual, SH5_6_8_10_12_15_20_25T-UEN-Ver17-202504, Kapitel 11.1 Technical Data, Spalte SH20T | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://info-support.sungrowpower.com/product-materials/6c107da6-9979-42e0-8247-2e8b515125e8.pdf",
    "verification": "datasheet",
    "source_title": "Sungrow SH5T–SH25T User Manual, SH5_6_8_10_12_15_20_25T-UEN-Ver17-202504, Kapitel 11.1 Technical Data, Spalte SH20T",
    "retrieved": "2026-11-28"
  },
  {
    "id": "sungrow-sh5-0rt",
    "manufacturer": "Sungrow",
    "model": "SH5.0RT",
    "battery": "hybrid",
    "battery_voltage": "high",
    "backup": true,
    "max_pv_power_kw": 7.5,
    "max_dc_voltage_v": 1000,
    "mppt_min_v": 150,
    "mppt_max_v": 950,
    "start_voltage_v": 180,
    "ac_power_kw": 5,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 16
      },
      {
        "input_count": 1,
        "max_input_current_a": 12.5,
        "max_short_circuit_current_a": 16
      }
    ],
    "source_note": "Datenblatt SH5.0/6.0/8.0/10RT, Version 22.1 (© 2024), Dreiphasiger Hybrid-Wechselrichter für Eigenheime | Akku: Hybrid (Hochvolt), Notstrom/Ersatzstrom: ja laut Datenblatt.",
    "source_url": "https://ger.sungrowpower.com/upload/file/20240916/DE_DS_SH5.0RT_6.0RT_8.0RT_10RT_Datenblatt.pdf",
    "verification": "datasheet",
    "source_title": "Datenblatt SH5.0/6.0/8.0/10RT, Version 22.1 (© 2024), Dreiphasiger Hybrid-Wechselrichter für Eigenheime",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-multiplus-ii-48-10000",
    "manufacturer": "Victron Energy",
    "model": "MultiPlus-II 48/10000/140-100",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 10,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 10.000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-MultiPlus-II-inverter-charger-EN.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 10.000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-multiplus-ii-48-15000",
    "manufacturer": "Victron Energy",
    "model": "MultiPlus-II 48/15000/200-100",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 15,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 15.000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-MultiPlus-II-inverter-charger-EN.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 15.000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-multiplus-ii-48-3000",
    "manufacturer": "Victron Energy",
    "model": "MultiPlus-II 48/3000/35-32",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 3,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 3000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-MultiPlus-II-inverter-charger-EN.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 3000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-multiplus-ii-48-5000",
    "manufacturer": "Victron Energy",
    "model": "MultiPlus-II 48/5000/70-50",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 5,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 5000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-MultiPlus-II-inverter-charger-EN.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 5000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-multiplus-ii-48-8000",
    "manufacturer": "Victron Energy",
    "model": "MultiPlus-II 48/8000/110-100",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 8,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 8000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-MultiPlus-II-inverter-charger-EN.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"MultiPlus-II Inverter/Charger 3 kVA–15 kVA 230 V\" (EN), Dauerausgang bei 25 °C: 8000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-quattro-48-10000",
    "manufacturer": "Victron Energy",
    "model": "Quattro 48/10000/140-100/100",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 10,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 10.000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-Quattro-3kVA-15kVA-DE.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 10.000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-quattro-48-15000",
    "manufacturer": "Victron Energy",
    "model": "Quattro 48/15000/200-100/100",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 15,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 15.000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-Quattro-3kVA-15kVA-DE.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 15.000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-quattro-48-5000",
    "manufacturer": "Victron Energy",
    "model": "Quattro 48/5000/70-100/100",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 5,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 5000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-Quattro-3kVA-15kVA-DE.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 5000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-quattro-48-8000",
    "manufacturer": "Victron Energy",
    "model": "Quattro 48/8000/110-100/100",
    "battery": "battery_inverter",
    "battery_voltage": "low",
    "backup": true,
    "max_pv_power_kw": null,
    "max_dc_voltage_v": null,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 8,
    "mppts": [],
    "source_note": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 8000 VA | Akku: Batterie-Wechselrichter (48 V, kein PV-Eingang), Notstrom: ja laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-Quattro-3kVA-15kVA-DE.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"Quattro 3 kVA–15 kVA 230 V\" (DE), Dauerausgang bei 25 °C: 8000 VA",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-smartsolar-mppt-150-35",
    "manufacturer": "Victron Energy",
    "model": "SmartSolar MPPT 150/35",
    "battery": "charger",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 2,
    "max_dc_voltage_v": 150,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 0,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": null,
        "max_short_circuit_current_a": 40
      }
    ],
    "source_note": "Victron Energy Datenblatt \"SmartSolar Charge Controller MPPT 150/35 & 150/45\", Version nicht angegeben | Akku: Laderegler (DC-gekoppelt), kein AC-/Notstrom-Ausgang laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-SmartSolar-charge-controller-MPPT-150-35-&-150-45-EN.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"SmartSolar Charge Controller MPPT 150/35 & 150/45\", Version nicht angegeben",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-smartsolar-mppt-250-100",
    "manufacturer": "Victron Energy",
    "model": "SmartSolar MPPT 250/100",
    "battery": "charger",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 5.8,
    "max_dc_voltage_v": 250,
    "mppt_min_v": null,
    "mppt_max_v": null,
    "start_voltage_v": null,
    "ac_power_kw": 0,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": null,
        "max_short_circuit_current_a": 70
      }
    ],
    "source_note": "Victron Energy Datenblatt \"SmartSolar Charge Controller with VE.Can interface 250/70, 250/85, 250/100\", Version nicht angegeben | Akku: Laderegler (DC-gekoppelt), kein AC-/Notstrom-Ausgang laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-SmartSolar-charge-controller-MPPT-250-70-up-to-250-100-VE.Can-EN.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"SmartSolar Charge Controller with VE.Can interface 250/70, 250/85, 250/100\", Version nicht angegeben",
    "retrieved": "2026-11-28"
  },
  {
    "id": "victron-smartsolar-mppt-rs-450-100",
    "manufacturer": "Victron Energy",
    "model": "SmartSolar MPPT RS 450/100",
    "battery": "charger",
    "battery_voltage": null,
    "backup": false,
    "max_pv_power_kw": 14.4,
    "max_dc_voltage_v": 450,
    "mppt_min_v": 65,
    "mppt_max_v": 450,
    "start_voltage_v": 120,
    "ac_power_kw": 0,
    "mppts": [
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      },
      {
        "input_count": 1,
        "max_input_current_a": 16,
        "max_short_circuit_current_a": 20
      }
    ],
    "source_note": "Victron Energy Datenblatt \"SmartSolar MPPT RS 450|100 & 450|200 - Isolated\", Version nicht angegeben | Akku: Laderegler (DC-gekoppelt), kein AC-/Notstrom-Ausgang laut Datenblatt.",
    "source_url": "https://www.victronenergy.com/upload/documents/Datasheet-SmartSolar-MPPT-RS-EN-.pdf",
    "verification": "datasheet",
    "source_title": "Victron Energy Datenblatt \"SmartSolar MPPT RS 450",
    "retrieved": "2026-11-28"
  }
]

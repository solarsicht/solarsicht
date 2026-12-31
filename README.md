# SolarSicht

**PV-Anlage planen, Verschattung prüfen und jeden Tag eine ehrliche Ertragsprognose – kostenlos und lokal bei dir zu Hause.**

Webseite und Erklärvideo: **https://solarsicht.at**

> **Testphase:** SolarSicht wird gerade von einigen Testern ausprobiert. Rückmeldungen bitte als
> [Issue](../../issues) oder an kontakt@solarsicht.at.

## Was SolarSicht kann

- **Bedarf & Größe:** Jahresverbrauch, E-Auto, Warmwasser → drei Varianten (günstig, Eigenverbrauch, unabhängig)
- **Dachplaner:** Haus aus OpenStreetMap, Dachform, Module automatisch belegen, String-/MPPT-Prüfung mit Ampel
- **Verschattung:** Nachbarhäuser, Bäume, Kamine; Optimierer-Rechnung und „Strings anders verlegen“
- **Prognose:** heute/morgen je Wechselrichter und Fläche, mit Hochnebel- und Schnee-Erkennung (Wetter: Open-Meteo)
- **Anbindung:** Home Assistant (Sensoren, MQTT), Loxone, Victron, evcc, Akkudoktor-EOS – Ladeempfehlung fürs E-Auto
- Beliebig viele Wechselrichter und MPPTs, kein Konto, kein Tracking

## Installation in Home Assistant

1. **Einstellungen → Add-ons → Add-on-Store**, rechts oben ⋮ → **Repositories**
2. Diese Adresse hinzufügen: `https://github.com/solarsicht/solarsicht`
3. **SolarSicht** installieren und starten – die Oberfläche erscheint in der Seitenleiste.

Das Add-on wird beim Installieren auf deinem Gerät gebaut (amd64 und aarch64). Das dauert beim ersten Mal einige Minuten.

## Installation mit Docker

Für NAS, Raspberry Pi oder Heimserver ohne Home Assistant – siehe [docker/README.md](docker/README.md).

**Mit Loxone und/oder Victron (Cerbo GX)?** Siehe [docs/LOXONE_VICTRON.md](docs/LOXONE_VICTRON.md).

## Hinweise

SolarSicht ist ein privates Hilfsprogramm. Alle Berechnungen sind Schätzungen und ersetzen weder Datenblatt noch
Planung und Abnahme durch eine Elektrofachkraft. Arbeiten an der DC-Seite einer PV-Anlage sind lebensgefährlich.

Kartendaten © OpenStreetMap-Mitwirkende (ODbL) · Wetterdaten Open-Meteo (CC BY 4.0)

## Unterstützen

SolarSicht ist kostenlos. Wenn es dir hilft: **https://ko-fi.com/solarsicht**

## Lizenz

GPL-3.0 – siehe [LICENSE](LICENSE).

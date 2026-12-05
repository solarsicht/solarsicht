# SolarSicht – Home-Assistant-Add-on

SolarSicht berechnet eine 15-Tage-PV-Prognose (7 Tage Archiv, heute und
7 Tage Vorhersage) im 15-Minuten-Raster. Die App läuft als lokales
Home-Assistant-Add-on mit Ingress-Panel und kann zusätzlich Sensoren an
Home Assistant veröffentlichen.

Es gibt **keine automatische Kalibrierung** und keine Lernlogik. Ein
manueller Faktor je Wechselrichter bleibt manuell.

## Installation als lokales Add-on

1. Den mit `addon/build.ps1` erzeugten Ordner `addon/dist/solarsicht`
   auf den Home-Assistant-Host kopieren, z. B. per Samba/SSH nach
   `/addons/solarsicht`.
   Der Ordner muss direkt `config.yaml`, `Dockerfile`, `run.sh`, `backend/`
   und `frontend/` enthalten.
2. In Home Assistant: **Einstellungen → Add-ons → Add-on-Store** öffnen.
3. Oben rechts über das Drei-Punkte-Menü **Nach Add-ons suchen** bzw.
   die Seite neu laden. Unter **Lokale Add-ons** erscheint **SolarSicht**.
4. **Installieren** und anschließend **Starten**.
5. Das Add-on erscheint in der Seitenleiste mit dem Icon `mdi:solar-power`.
   Der Einstieg erfolgt über Ingress; ein eigener Port muss nicht geöffnet
   werden.

Beim ersten Start wird `backend/example_site.json` als Beispielanlage
geladen. Die Anlage kann direkt in der App unter **Konfiguration** angepasst
werden.

### Update

Neuen Ordner nach `/addons/solarsicht` kopieren, im Add-on-Store
**Neu laden** und das Add-on aktualisieren. Die Datenbank unter `/data`
bleibt erhalten.

## Daten und Speicherung

| Pfad | Inhalt |
|---|---|
| `/data/solarsicht.db` | SQLite: Anlage, Prognoseläufe, Tagesarchiv, Ist-Werte, Vergleichswerte |
| `/data` | persistenter Add-on-Datenbereich, kein `map` nötig |

Die letzten drei Tage an Prognoseläufen werden komprimiert vorgehalten; das
Tagesarchiv bleibt dauerhaft. Ein Backup des Add-ons sichert `/data` mit.

## Konfiguration

Die Anlage wird in der App bearbeitet. Die wichtigsten Felder:

### Standort und Modell

* Breiten-/Längengrad, Höhe, Zeitzone
* Horizont (72 Werte), globale und MPPT-Hindernisse
* Diffusmodell (`perez` oder `hay_davies`), Albedo, Schnee-Abrutschkoeffizient

### Wechselrichter und MPPT

* AC-Nennleistung, Clipping, Standby-Schwelle, AC-Verluste, manueller Faktor
* je MPPT: Neigung, Azimut, kWp, Modultechnik, Montage, DC-Verluste,
  Verschattungsprofil und Schnee-Einstellungen
* optionale HA-Sensoren:
  * `ha_energy_today_entity` – Tagesenergiesensor des Wechselrichters
  * `ha_power_entity` – optionaler Leistungssensor für Schnee-Hinweise
  * `ha_snow_entity` – `input_boolean`; bei `on` wird manueller Schnee mit
    100 % Bedeckung aktiviert

### Vergleichsquellen und Veröffentlichung

```yaml
compare_sources:
  - name: "Referenz-API"
    entity: sensor.meine_referenz_energie_heute
ha_publish: true
```

* `compare_sources`: je Quelle wird der letzte gültige Zustand des Tages
  (vor 23:59) als Tages-kWh gespeichert.
* `ha_publish`: veröffentlicht die Sensoren unten. Ohne HA-Verbindung oder
  ohne diese Option läuft die App normal weiter.

### Home-Assistant-Verbindung

* **Als Add-on**: automatisch über `SUPERVISOR_TOKEN` und
  `http://supervisor/core/api`; `homeassistant_api: true` ist gesetzt.
* **Standalone/lokal**: `HA_URL` (z. B. `http://homeassistant.local:8123`)
  und `HA_TOKEN` (Long-Lived Access Token) als Umgebungsvariablen setzen.

Ohne `SUPERVISOR_TOKEN`, `HA_URL` oder `HA_TOKEN` sind alle HA-Funktionen
deaktiviert; die Prognose funktioniert trotzdem.

## Veröffentlichte Sensoren

Bei `ha_publish: true` werden die Entitäten bevorzugt per **MQTT-Discovery**
angelegt. Dadurch besitzen sie eine `unique_id`, überleben einen Neustart von
Home Assistant und erscheinen als Gerät **SolarSicht** (Hersteller
`SolarSicht`, Modell `PV-Prognose`, Version aus der Paketversion). Jeder
Wechselrichter ist ein Untergerät (`via_device`).

* **Als Add-on** werden die Zugangsdaten automatisch über den Supervisor
  gelesen (`GET http://supervisor/services/mqtt` mit `SUPERVISOR_TOKEN`);
  dafür ist `services: ["mqtt:want"]` gesetzt. Der Mosquitto-Broker muss
  installiert und in Home Assistant eingerichtet sein.
* **Standalone** werden `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER` und
  `MQTT_PASSWORD` als Umgebungsvariablen gesetzt (`MQTT_TLS=1` optional).
* Ohne MQTT-Zugangsdaten fällt SolarSicht automatisch auf die bisherigen
  REST-Zustände (`POST /api/states`) zurück. Diese sind flüchtig und haben
  keine `unique_id`.

Discovery-Topics liegen unter
`homeassistant/sensor/solarsicht_<site>/<object>/config` (retain). Die
Zustände stehen als JSON auf `solarsicht/<site>/state`, die Verfügbarkeit auf
`solarsicht/<site>/status` (`online`/`offline` via MQTT-Last-Will). Für jeden
MPPT gibt es einen Schalter **Schnee <MPPT-Name>** mit
`command_topic: solarsicht/<site>/snow/<mppt_id>/set`; `ON` setzt manuellen
Schnee mit 100 % und `until: manual`, `OFF` schaltet ihn aus. Danach wird die
Prognose neu berechnet und veröffentlicht. Wird der Schnee-Schalter in der
App geändert, wird der MQTT-Zustand ebenfalls aktualisiert. Beim Löschen oder
Umbenennen von Wechselrichtern/MPPTs werden veraltete Discovery-Konfigurationen
mit einer leeren retained Nachricht entfernt.

Bei `ha_publish: true` und funktionierender HA-Verbindung werden stündlich
und beim Start folgende Entitäten geschrieben:

| Entität | Einheit | Bedeutung |
|---|---|---|
| `sensor.solarsicht_prognose_heute` | kWh | Prognose des aktuellen Tages |
| `sensor.solarsicht_prognose_morgen` | kWh | Prognose für morgen |
| `sensor.solarsicht_prognose_uebermorgen` | kWh | Prognose für übermorgen |
| `sensor.solarsicht_rest_heute` | kWh | erwarteter Restertrag ab jetzt |
| `sensor.solarsicht_spitze_heute` | kW | erwartete Tagesleistungsspitze |
| `sensor.solarsicht_leistung_jetzt` | W | Leistung im aktuellen 15-Minuten-Intervall |
| `sensor.solarsicht_<inverter_id>_prognose_heute` | kWh | Prognose je Wechselrichter |
| `sensor.solarsicht_<inverter_id>_prognose_morgen` | kWh | Prognose je Wechselrichter |

`<inverter_id>` wird für die Entity-ID in Kleinbuchstaben mit Unterstrichen
umgewandelt (z. B. `inv_growatt` → `inv_growatt`). Die Entitäten enthalten
`unique_id`, `unit_of_measurement`, `device_class`, den deutschen Namen und
`computed_at`. Energie-Prognosen haben bewusst **kein** `state_class`
(insbesondere kein `total_increasing`), Leistungssensoren nutzen
`measurement`. `sensor.solarsicht_prognose_heute` hat zusätzlich das Attribut
`forecast` mit der 15-Minuten-Liste:

```json
[{"t": "2026-11-26T12:00:00+01:00", "w": 8420.5}]
```

## API

Die App liefert ihre eigene API unter `/api`:

* `GET /api/site`, `PUT /api/site`
* `POST /api/site/horizon/auto` – Geländehorizont von PVGIS laden (speichert nicht)
* `POST /api/site/reset/{section}`
* `GET /api/forecast`, `POST /api/forecast/refresh`
* `GET /api/history?start=&end=`
* `GET /api/compare?days=30`
* `POST /api/mppt/{id}/snow`
* `GET /api/export.xlsx?date=YYYY-MM-DD`
* `GET /api/health`

Im Ingress-Betrieb liegt die API unter
`https://<HA-INSTANZ>/api/hassio_ingress/<TOKEN>/api/...`. Die gebaute
Oberfläche verwendet relative Pfade und berücksichtigt `X-Ingress-Path`.

## Fehlersuche

* **Add-on startet nicht**: Protokoll des Add-ons prüfen. Meist fehlt eine
  Abhängigkeit oder der Port 8000 ist belegt.
* **Keine Sensoren**: `ha_publish: true` setzen, HA-Verbindung prüfen und
  im Protokoll nach „SolarSicht-Sensoren veröffentlicht“ suchen.
* **Keine Ist-Werte**: Entity-IDs der Wechselrichter prüfen; ungültige
  Zustände (`unknown`, `unavailable`) werden ignoriert.
* **Leere Historie**: Das Archiv füllt sich mit den stündlichen Läufen.
  Der Vorabend-Stand stammt aus dem letzten Lauf vor 21:00 Uhr am Vortag.
* **Wetter nicht erreichbar**: Open-Meteo wird ohne Schlüssel verwendet;
  bei Netzwerkfehlern läuft der letzte gespeicherte Stand weiter.

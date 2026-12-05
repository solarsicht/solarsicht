# SolarSicht Backend

FastAPI-Backend, Prognoserechner, SQLite-Archiv und Home-Assistant-Anbindung
der PV-Prognose-App **SolarSicht**.

## Betriebsarten

SolarSicht läuft in drei Varianten. Die Prognoserechnung, das Archiv und der
Excel-Export sind in allen gleich; Unterschiede gibt es bei Zugriffsschutz und
Home-Assistant-Anbindung.

| Betriebsart | Start | Login | HA-Funktionen |
|---|---|---|---|
| **HA-Add-on** | Ordner `addon/` als lokales Add-on installieren | **aus** – Home Assistant schützt über Ingress (`X-Ingress-Path`, `SUPERVISOR_TOKEN`) | ja, Supervisor-API und MQTT-Discovery |
| **Docker standalone** | `cd docker && docker compose up -d --build` | **aktiv**, sobald ein Passwort gesetzt ist (Ersteinrichtung im Browser oder `SOLARSICHT_PASSWORD`); mit `SOLARSICHT_AUTH=off` abschaltbar | nur bei gesetztem `HA_URL`/`HA_TOKEN` bzw. MQTT |
| **Python direkt** | `python -m solarsicht` | **aktiv**, gleiche Regeln wie Docker | nur bei gesetztem `HA_URL`/`HA_TOKEN` bzw. MQTT |

Die Docker-Installation ist in [`docker/README.md`](../docker/README.md)
beschrieben (Raspberry Pi, Synology, Unraid, Linux, Update, Backup).

### Was ohne Home Assistant wegfällt

Ohne HA-Instanz (`HA_URL`/`HA_TOKEN`) bzw. ohne Supervisor laufen Prognose,
Archiv, Historie, Excel-Export und die MQTT-Veröffentlichung normal weiter.
Es fehlen jedoch Funktionen, die eine HA-Instanz voraussetzen:

* **Ist-Werte** aus HA-Energiesensoren – Historie und Vergleich zeigen dann
  nur die Prognose, `actual_kwh` bleibt `null`.
* der **Schnee-Hinweis** aus der Ist-Leistung je MPPT (das Schnee-Modell und
  der manuelle Schalter funktionieren weiterhin).
* **HA-Vergleichsquellen** (`compare_sources`), die ihre Werte über die
  HA-REST-API beziehen.

Im Standalone-Betrieb können Ist-Werte stattdessen über MQTT-fähige
Integrationen oder die optionale HA-Anbindung nachgerüstet werden.

## Voraussetzungen

* Python 3.12
* Node.js 22 (nur für den Frontend-Build)
* Internetzugang zu Open-Meteo für echte Wetterdaten
  (die Tests laufen vollständig offline)

## Lokal starten

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt

cd ..\frontend
npm ci
npm run build                         # erzeugt frontend/dist

cd ..\backend
python -m solarsicht                  # http://localhost:8000
```

Der Server liefert die API unter `/api` und die gebaute Oberfläche unter `/`.
Der Port lässt sich mit `PORT` ändern (Standard `8000`).

Beim ersten Aufruf ohne gesetztes `SOLARSICHT_PASSWORD` führt die Oberfläche
zur Seite **„Passwort festlegen“** (mindestens 8 Zeichen). Für einen schnellen
Start kann das Passwort auch per Umgebung vorgegeben werden:

```powershell
$env:SOLARSICHT_PASSWORD = "testtest12"
python -m solarsicht
```

Im Home-Assistant-Add-on ist der Login automatisch aus.

### Frontend-Verzeichnis

Das Backend sucht die gebaute Oberfläche standardmäßig unter
`../frontend/dist` (relativ zu `backend/solarsicht/api.py`). Ein anderer Pfad
kann über `FRONTEND_DIR` gesetzt werden.

## Umgebungsvariablen

| Variable | Standard | Bedeutung |
|---|---|---|
| `PORT` | `8000` | HTTP-Port |
| `HOST` | `0.0.0.0` | Bind-Adresse |
| `DATA_DIR` | `backend/data` | SQLite-Datenbank (`solarsicht.db`) |
| `FRONTEND_DIR` | `frontend/dist` | gebaute Oberfläche |
| `HA_URL` | – | Home-Assistant-URL im Standalone-Betrieb, z. B. `http://homeassistant.local:8123` |
| `HA_TOKEN` | – | Long-Lived Access Token |
| `SUPERVISOR_TOKEN` | – | wird im Add-on automatisch gesetzt; hat Vorrang vor `HA_URL`/`HA_TOKEN` |
| `MQTT_HOST` | – | MQTT-Broker im Standalone-Betrieb; im Add-on automatisch über den Supervisor |
| `MQTT_PORT` | `1883` | MQTT-Port |
| `MQTT_USER` / `MQTT_PASSWORD` | – | optionale MQTT-Zugangsdaten |
| `MQTT_TLS` | – | `1` aktiviert TLS zum MQTT-Broker |
| `SOLARSICHT_CACHE_DIR` | `backend/.cache/weather` | Wetter-Cache |
| `SOLARSICHT_PASSWORD` | – | Startpasswort für den Standalone-Login (nur solange kein Hash in `data/auth.json` liegt) |
| `SOLARSICHT_AUTH` | – | `off` deaktiviert den Login vollständig (Warnbanner „Kein Login aktiv“) |
| `SOLARSICHT_DISABLE_SCHEDULER` | – | `1` deaktiviert den stündlichen Hintergrund-Task |
| `LOG_LEVEL` | `INFO` | Log-Level |

`HA_URL`/`HA_TOKEN` sind **optional**. Ohne HA-Konfiguration laufen Prognose,
Archiv, Export und Oberfläche normal; HA-Funktionen liefern `None` und der
Scheduler überspringt Ist-Werte und das Veröffentlichen von Sensoren.

Sind MQTT-Zugangsdaten vorhanden, werden die Sensoren per MQTT-Discovery mit
`unique_id` und Gerätezuordnung veröffentlicht; ohne MQTT bleibt der bisherige
REST-Weg (`POST /api/states`) als Fallback aktiv.

## Login (nur Standalone)

Im HA-Add-on ist der Login aus, weil Home Assistant den Zugriff über Ingress
schützt. Im Standalone-Betrieb (Docker oder Python direkt) ist er aktiv, sobald
`SOLARSICHT_PASSWORD` gesetzt ist **oder** in `data/auth.json` ein Passwort-Hash
liegt. Ohne beides zeigt die Oberfläche beim ersten Aufruf die Ersteinrichtung.

* Passwort-Hash: `hashlib.scrypt` mit zufälligem Salt; `n`, `r`, `p` und
  `dklen` werden neben dem Hash gespeichert. Vergleich mit
  `hmac.compare_digest`.
* Session: signiertes HttpOnly-Cookie (HMAC-SHA256 mit `data/secret.key`),
  `SameSite=Lax`, `Secure` bei HTTPS (`X-Forwarded-Proto`), 30 Tage mit
  „Angemeldet bleiben“, sonst Browser-Session.
* Brute-Force-Schutz: nach 5 Fehlversuchen je IP 60 Sekunden Sperre
  (im Speicher, `429` mit `Retry-After`).
* API-Token für EVCC/Node-RED: im Reiter „Integrationen“ erzeugbar/löschbar,
  Header `Authorization: Bearer <token>`. Gespeichert wird nur der
  SHA-256-Hash; der Token wird einmalig angezeigt.
* Alle `/api/*` außer `/api/health` und `/api/auth/*` verlangen eine gültige
  Session oder einen gültigen Bearer-Token. `/api/health` bleibt für
  Monitoring/Healthchecks offen.
* `SOLARSICHT_AUTH=off` deaktiviert den Login; die App zeigt dann dauerhaft
  das Warnbanner „Kein Login aktiv“.

| Endpunkt | Zweck |
|---|---|
| `GET /api/auth/status` | `{enabled, authenticated, setup_required, addon, auth_disabled, warning}` |
| `POST /api/auth/login` | `{password, remember}` |
| `POST /api/auth/logout` | Cookie löschen |
| `POST /api/auth/setup` | `{password}` – Ersteinrichtung, nur solange kein Passwort existiert |
| `POST /api/auth/change` | `{old, new}` – Passwort ändern (Session nötig) |
| `GET/POST /api/auth/tokens` | API-Token auflisten / erzeugen (Session nötig) |
| `DELETE /api/auth/tokens/{id}` | API-Token löschen (Session nötig) |

## Datenbank

Beim ersten Start wird `example_site.json` als Anlage gespeichert. Danach
liegt die eine Konfiguration in der Tabelle `site`. Weitere Tabellen:

* `forecast_runs` – komprimierte Prognoseläufe, nur die letzten drei Tage
* `forecast_archive` – je Tag und Scope (`site`, Wechselrichter-ID,
  MPPT-ID): `latest_kwh`, `vorabend_kwh` (letzter Lauf vor 21:00 lokal am
  Vortag) und die 15-Minuten-Werte des Tages
* `actual_daily` – Ist-Tageswerte je Wechselrichter
* `compare_daily` – Tageswerte der Vergleichsquellen

Im Datenordner liegen außerdem:

* `auth.json` – scrypt-Passwort-Hash (inkl. Salt/Parameter) und
  API-Token-Hashes (nur im Standalone-Betrieb),
* `secret.key` – zufälliges Secret für die Session-Signatur (wird beim ersten
  Start erzeugt),
* `cache/weather` – Wetter-Cache, sofern `SOLARSICHT_CACHE_DIR` nicht anders
  gesetzt ist.

`data/` enthält damit alle dauerhaften Daten und sollte gesichert werden.

## Scheduler

Der Hintergrund-Task rechnet beim Start und danach stündlich:

1. Wetter von Open-Meteo (7 Tage rückwirkend, 7 Tage Vorhersage),
2. `compute_forecast` inkl. optionaler Ist-Leistung je MPPT für Schnee-Hinweise,
3. Speichern und Archivieren,
4. Ist-Tageswerte je Wechselrichter für heute und die letzten 7 Tage,
5. Vergleichsquellen,
6. HA-Sensoren, sofern `ha_publish` aktiv ist.

Fehler werden geloggt und stoppen den Task nicht.

## Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

Die Tests sind offline: Wetter und Home Assistant sind gemockt. Sie prüfen
den Rechenkern, die Konfigurationsvalidierung, die Archivlogik, die
API-Endpunkte, den Excel-Export, das Verhalten ohne HA-Konfiguration sowie
Login, Ersteinrichtung, Add-on-Modus, API-Token, Passwortwechsel und die
Brute-Force-Sperre.

## Wichtige API-Endpunkte

* `GET/PUT /api/site`, `POST /api/site/reset/{section}`
* `POST /api/site/horizon/auto` – Geländehorizont von PVGIS laden (speichert nicht)
* `GET /api/forecast` – 15 Tage, 1440 Viertelstundenwerte
* `POST /api/forecast/refresh`
* `GET /api/history?start=&end=`
* `GET /api/compare?days=30`
* `POST /api/mppt/{id}/snow`
* `GET /api/export.xlsx?date=YYYY-MM-DD`
* `GET /api/health` – ohne Login erreichbar
* `GET /api/auth/status`, `POST /api/auth/login`, `POST /api/auth/logout`
* `POST /api/auth/setup`, `POST /api/auth/change`
* `GET/POST /api/auth/tokens`, `DELETE /api/auth/tokens/{id}`

Die vollständige Schnittstellenbeschreibung steht in
`docs/03_Schnittstellen.md`.

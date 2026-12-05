# SolarSicht – Frontend

Vue-3-Frontend für die PV-Ertragsprognose **SolarSicht**. Die App läuft hinter einem
Home-Assistant-Ingress unter einem Unterpfad. Deshalb sind `base` in Vite, alle API-Aufrufe
und der Router (Hash-Modus) relativ konfiguriert.

## Entwicklung

```bash
npm install
npm run dev
```

Der Dev-Server läuft auf `http://localhost:5173`; `/api` wird an `http://localhost:8000`
weitergeleitet (siehe `vite.config.js`).

## Build

```bash
npm run build
```

Das Ergebnis liegt in `dist/` und kann direkt als statisches Verzeichnis hinter dem
Ingress ausgeliefert werden.

## Demo-Daten

Wenn das Backend nicht erreichbar ist, startet die App automatisch mit den Beispieldaten
aus `src/mock/data.json`. Der Mock-Loader importiert die Daten dynamisch als eigenen
Lazy-Chunk; im Build wird dafür automatisch `src/mock/data.json.gz` erzeugt. Derselbe
Modus lässt sich erzwingen:

```text
http://<host>/?mock=1#/anlage?tab=forecast
```

Die Mock-Daten werden mit `npm run mock` aus `scripts/generate-mock.mjs` neu erzeugt:
15 Tage × 96 Viertelstunden, 3 Wechselrichter, 6 MPPTs, Historie und Vergleich.

## Struktur

- `src/components/forecast/` – Tageskopf, Tagesleiste, Leistungsdiagramm, Stundenkacheln,
  Ertragsliste, Wetterdiagramme, Hinweise
- `src/components/config/` – Dialoge für Standort, Wechselrichter/MPPT, Verschattung,
  Horizont, Schnee, Modul-Defaults und Verluste
- `src/components/HistoryTab.vue`, `CompareTab.vue`, `IntegrationsTab.vue`
- `src/stores/site.js` – API-Zugriff, Mock-Fallback, lokaler Zustand
- `src/lib/` – API, Formatierung, Sonnenstand, Konfigurations-Normalisierung

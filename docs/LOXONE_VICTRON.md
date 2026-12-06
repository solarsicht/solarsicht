# SolarSicht mit Loxone und Victron

Diese Anleitung ist für alle, die **kein Home Assistant** haben, sondern Loxone als Smart Home und eine Victron-Anlage mit Cerbo GX (Venus OS). Beides ist unabhängig voneinander – du kannst auch nur Loxone oder nur Victron anbinden.

**So hängt alles zusammen**

```
Open-Meteo (Wetter) ──► SolarSicht (Docker auf NAS/Pi) ◄── Cerbo GX: Ist-Leistung per MQTT (nur lesen)
                                  │
                                  └──► Loxone Miniserver holt alle 5 min die Prognosewerte
```

SolarSicht **liest** nur. Es schaltet und steuert nichts – weder am Victron noch in Loxone. Was du mit den Werten machst, entscheidest du in deiner Loxone-Programmierung.

---

## 1. SolarSicht mit Docker starten

Du brauchst einen Rechner, der dauerhaft läuft: NAS mit Docker (z. B. Synology Container Manager), Raspberry Pi 4/5 mit 64-Bit-System oder einen kleinen Heimserver. Der **Cerbo GX selbst kann SolarSicht nicht ausführen** (zu schwach, kein Docker).

```bash
git clone https://github.com/solarsicht/solarsicht.git
cd solarsicht/docker
cp .env.example .env
docker compose up -d --build
```

Der erste Build dauert einige Minuten (auf einem Pi auch 15–20 Minuten).

Danach im Browser **http://\<IP-des-Rechners\>:8000** öffnen und beim ersten Aufruf ein Passwort festlegen. Lege anschließend deine Anlage an – am einfachsten mit **„Neue Anlage planen“** (Haus auf der Karte wählen, Dach, Module, Wechselrichter) oder direkt unter **Anlage → Wechselrichter & MPPT**.

**Tipp:** Gib dem Rechner im Router eine **feste IP-Adresse**. Loxone und SolarSicht finden sich sonst nach einem Neustart nicht mehr.

---

## 2. Victron Cerbo GX anbinden (Ist-Werte)

Damit SolarSicht Prognose und echten Ertrag vergleichen kann, liest es die PV-Leistung direkt vom Cerbo GX. Die Prognose selbst funktioniert auch ohne – du kannst diesen Schritt also nachholen, wenn die Victron-Anlage fertig ist.

### 2.1 Am Cerbo GX MQTT einschalten

Am Cerbo (Display, VictronConnect oder Remote Console):

- **Einstellungen → Dienste → MQTT im LAN (Klartext)** einschalten.
  Bei neueren Venus-OS-Versionen heißt der Punkt **Einstellungen → Integrationen → MQTT-Zugang** (dort „Klartext“/„Plaintext“ erlauben).

SolarSicht verbindet sich über **Port 1883 ohne Verschlüsselung**.

> **Sicherheit:** Mit MQTT im LAN kann jedes Gerät in deinem Heimnetz Werte am Cerbo lesen und auch Einstellungen ändern. SolarSicht schreibt nur das nötige „Keep-Alive“, aber das Heimnetz sollte vertrauenswürdig sein. Den Cerbo nicht ins Internet freigeben.

### 2.2 In SolarSicht eintragen

1. **Anlage → Datenquellen → Victron**
2. **Adresse des Cerbo GX:** IP-Adresse (z. B. `192.168.x.y`) oder `venus.local`, ohne `http://`
3. Speichern. SolarSicht findet die Anlage selbst und listet alle **Solarladeregler (MPPT)** und **PV-Wechselrichter**.
4. Jeden Tracker der passenden **Fläche/MPPT in SolarSicht zuordnen** (z. B. „MPPT 150/45 #1 → Dach Süd“).

Ab jetzt sammelt SolarSicht 15-Minuten-Werte und Tageserträge. Den Vergleich siehst du unter **Historie** und **Vergleich** – sinnvoll ab etwa einer Woche.

**Wenn keine Geräte erscheinen**

- Ist MQTT am Cerbo wirklich eingeschaltet? Nach dem Einschalten 1–2 Minuten warten.
- Stimmt die IP, und ist der Cerbo vom Docker-Rechner aus erreichbar (`ping`)?
- Steckt der Cerbo in einem anderen Netz/VLAN als der Docker-Rechner?
- Bitte melde uns dann Venus-OS-Version und Gerätetypen – genau das wollen wir in der Testphase herausfinden.

---

## 3. Loxone anbinden (Prognosewerte)

Loxone holt die Werte über einen **Virtuellen HTTP-Eingang** als einfache Textliste ab.

### 3.1 API-Token in SolarSicht anlegen

1. **Integrationen** öffnen
2. Unter **API-Tokens** einen Token mit Namen `Loxone` anlegen
3. Den Token **gleich kopieren** – er wird nur einmal angezeigt

Der Virtuelle HTTP-Eingang kann keine Anmeldedaten im Kopf mitschicken, deshalb steht der Token in der Adresse.

### 3.2 Virtuellen HTTP-Eingang in Loxone Config anlegen

1. **Peripherie → Virtuelle Eingänge → Virtueller HTTP-Eingang**
2. **URL:**
   ```
   http://<IP-des-Rechners>:8000/api/loxone?token=<DEIN-TOKEN>
   ```
3. **Abfragezyklus:** `300` Sekunden (die Prognose ändert sich nicht schneller; kürzer bringt nichts)

Zum Testen die URL einfach im Browser öffnen – du siehst eine Liste wie:

```
prognose_heute_kwh=34.82
prognose_morgen_kwh=12.40
rest_heute_kwh=8.15
leistung_jetzt_w=4210
...
```

### 3.3 Je Wert einen „Virtuellen HTTP-Eingang Befehl“

Für jeden Wert, den du brauchst, einen **Virtuellen HTTP-Eingang Befehl** anlegen und bei **Befehlserkennung** den Namen mit `=\v` eintragen, z. B.:

| Befehlserkennung | Bedeutung | Einheit |
|---|---|---|
| `prognose_heute_kwh=\v` | erwarteter Ertrag heute (ganzer Tag) | kWh |
| `prognose_morgen_kwh=\v` | erwarteter Ertrag morgen | kWh |
| `prognose_uebermorgen_kwh=\v` | erwarteter Ertrag übermorgen | kWh |
| `rest_heute_kwh=\v` | was heute ab jetzt noch kommt | kWh |
| `leistung_jetzt_w=\v` | erwartete Leistung jetzt | W |
| `leistung_naechste_stunde_w=\v` | mittlere Leistung der nächsten Stunde | W |
| `spitze_heute_kw=\v` | höchste erwartete Leistung heute | kW |
| `prognose_heute_min_kwh=\v` | vorsichtige (pessimistische) Prognose heute | kWh |
| `prognose_morgen_min_kwh=\v` | vorsichtige Prognose morgen | kWh |
| `sonnenstunden_heute=\v` | Stunden über 10 % der Anlagenleistung | h |
| `kurzfrist_30min_leistung_w=\v` | Kurzfrist-Prognose nächste 30 min | W |
| `kurzfrist_60min_leistung_w=\v` | Kurzfrist-Prognose nächste 60 min | W |
| `inv_<id>_heute_kwh=\v` | Ertrag heute je Wechselrichter | kWh |
| `inv_<id>_morgen_kwh=\v` | Ertrag morgen je Wechselrichter | kWh |

Die **genaue Liste für deine Anlage** (inkl. der Wechselrichter-Namen) zeigt SolarSicht unter **Integrationen → Loxone** mit einem Knopf zum Kopieren.

**Ideen für die Loxone-Programmierung**

- `prognose_morgen_min_kwh` unter einem Schwellwert → Akku nachts über das Netz laden oder E-Auto heute Nacht laden
- `rest_heute_kwh` groß genug → Wärmepumpe/Heizstab/Pool erst mittags einschalten
- `kurzfrist_30min_leistung_w` → Verbraucher kurzfristig verschieben, wenn eine Wolke kommt

### 3.4 Ladeempfehlung (dynamischer Stromtarif)

Wenn in SolarSicht unter **Konfiguration → Strompreis & Laden** der Ladeplan eingeschaltet ist, enthält die Liste zusätzlich die Empfehlung für die **aktuelle Stunde**. SolarSicht steuert dabei selbst nichts – Loxone entscheidet.

| Befehlserkennung | Bedeutung | Werte |
|---|---|---|
| `ladeplan_aktiv=` | Plan gültig für die aktuelle Stunde | 0 / 1 |
| `ladeplan_aktion=` | empfohlene Aktion | 0 normal, 1 Akku aus dem Netz laden, 2 Akku halten (nicht entladen), 3 entladen |
| `netzladen_empfohlen=` | Akku jetzt aus dem Netz laden | 0 / 1 |
| `akku_entladesperre=` | Akku jetzt nicht entladen | 0 / 1 |
| `auto_laden_empfohlen=` | E-Auto jetzt laden | 0 / 1 |
| `akku_ziel_soc=` | Ziel-Ladestand des Akkus | % |
| `strompreis_jetzt_ct=` | Strompreis jetzt | ct/kWh |
| `guenstigstes_fenster_start_h=` | Startstunde des günstigsten Zeitfensters | 0–23, −1 = keins |

Ist der Ladeplan ausgeschaltet oder gerade nicht verfügbar, stehen alle diese Werte auf 0 (bzw. −1) – Loxone schaltet dann also nichts zu. Tipp: in der Programmierung immer zusätzlich `ladeplan_aktiv = 1` abfragen.

---

## 4. Rückmeldung

Das interessiert uns bei dieser Kombination besonders:

- Hat die Docker-Installation auf deinem NAS/Pi geklappt? Welches Gerät?
- Venus-OS-Version und Victron-Geräte: Wurden alle MPPTs/PV-Wechselrichter gefunden, stimmen die Werte?
- Loxone: Kommen alle Werte an? Welche fehlen dir?

Rückmeldung gern als [Issue](https://github.com/solarsicht/solarsicht/issues) oder an **kontakt@solarsicht.at**. Bitte keine Tokens, Passwörter oder deine genaue Adresse mitschicken.

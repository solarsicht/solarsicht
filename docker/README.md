# SolarSicht mit Docker

```bash
git clone https://github.com/solarsicht/solarsicht.git
cd solarsicht/docker
cp .env.example .env        # optional anpassen (Zeitzone, Startpasswort, Home Assistant)
docker compose up -d --build
```

Danach im Browser **http://<Rechner>:8000** öffnen. Beim ersten Aufruf legst du ein Passwort fest
(oder vorher `SOLARSICHT_PASSWORD` in `.env` setzen). Deine Daten liegen im Ordner `docker/data`.

**Update:** `git pull` im Ordner `solarsicht`, dann wieder `docker compose up -d --build`.

Läuft auf amd64 und arm64 (z. B. Raspberry Pi 4/5 mit 64-Bit-System).

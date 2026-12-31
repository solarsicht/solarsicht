"""Hourly background forecast and Home Assistant integration.

:class:`ForecastService` contains the reusable synchronous work (weather,
forecast, archive, HA reads/writes).  :class:`Scheduler` runs it every hour
and on startup, catching every exception so a network outage or a missing
sensor can never stop the app.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
import logging
import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any, Callable

import pandas as pd

from . import bias, charge_plan, eos_export, ha_client, local_sources, mqtt_publisher, shade_detect, shortterm, victron
from .config_model import Site
from .engine import compute_forecast
from .prices import PriceSeries, load_price_series
from .storage import Storage
from .weather import fetch_weather

LOGGER = logging.getLogger("solarsicht.scheduler")

INTERVAL_SECONDS = 60 * 60
SHORTTERM_INTERVAL_SECONDS = 5 * 60
ACTUAL_DAYS = 8  # today + the last seven days
COMPARE_DAYS = 8
ACTUAL_POWER_HOURS = 36

# Lightweight HA reads for the 30/60-minute nowcast.  History is averaged over
# the most recent minutes; a single current state is the fallback.
SHORTTERM_LOOKBACK_MIN = 20
SHORTTERM_ACTUAL_MEAN_MIN = 10
SHORTTERM_STATION_MEAN_MIN = 15

SENSOR_PREFIX = "sensor.solarsicht"
# Shading detection from measured MPPT power.
SHADING_BACKFILL_DAYS = 10      # HA keeps fine-grained history ~10 days
SHADING_KEEP_DAYS = 400         # one year of sun positions + margin
SHADING_ANALYZE_AFTER_HOUR = 17 # local hour after which the daily analysis runs
SHADING_SENSOR = "sensor.solarsicht_verschattung_vorschlaege"


def entity_slug(value: str) -> str:
    """Turn an id/name into a valid HA entity-id fragment."""

    text = unicodedata.normalize("NFD", str(value))
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    text = text.replace("ß", "ss").lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text or "wechselrichter"


def _number(value: Any, digits: int = 3) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    text = f"{number:.{digits}f}".rstrip("0").rstrip(".")
    return text or "0"


def _parse_timestamp(value: Any) -> pd.Timestamp | None:
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    if timestamp.tzinfo is None:
        return timestamp
    return timestamp


def _effective_site(site: Site) -> Site:
    """Apply HA snow switches (``input_boolean``) to a copy of the config."""

    if not ha_client.configured():
        return site
    effective = site.model_copy(deep=True)
    now = datetime.now(effective.tz)
    for inverter in effective.inverters:
        for mppt in inverter.mppts:
            if not mppt.ha_snow_entity:
                continue
            state = ha_client.get_state(mppt.ha_snow_entity)
            if state and str(state.get("state", "")).strip().lower() == "on":
                manual = mppt.snow.manual
                # Keep the original timestamp while the HA switch stays on,
                # otherwise the "snow may be gone" hint could never reach 2 h.
                if not manual.active or manual.until != "manual" or manual.set_at is None:
                    manual.set_at = now
                manual.active = True
                manual.coverage_pct = 100.0
                manual.until = "manual"
    return effective


class ForecastService:
    """Reusable forecast/HA operations for API and scheduler."""

    def __init__(
        self,
        storage: Storage,
        weather_fetcher: Callable[..., pd.DataFrame] | None = None,
        price_loader: Callable[..., PriceSeries] | None = None,
    ) -> None:
        self.storage = storage
        self.weather_fetcher = weather_fetcher or fetch_weather
        self.price_loader = price_loader or load_price_series
        self._lock = asyncio.Lock()
        self.last_error: str | None = None
        self.mqtt_publisher = mqtt_publisher.MqttPublisher(
            storage,
            on_snow_change=self._handle_mqtt_snow_change,
        )
        self.victron = victron.VictronReader()
        self.local = local_sources.LocalSourcePoller()
        self.last_shortterm: dict[str, Any] | None = None
        self.last_eos: dict[str, Any] | None = None

    # ------------------------------------------------------------------
    # lifecycle / MQTT
    # ------------------------------------------------------------------
    def start(self) -> None:
        """Start optional integrations (MQTT, Victron).  Safe to call repeatedly."""

        try:
            self.mqtt_publisher.start()
        except Exception as exc:  # noqa: BLE001 - MQTT must never stop the app
            LOGGER.warning("MQTT konnte nicht gestartet werden: %s", exc)
        try:
            self.update_victron(self.storage.get_site())
        except Exception as exc:  # noqa: BLE001 - Victron must never stop the app
            LOGGER.warning("Victron konnte nicht gestartet werden: %s", exc)
        try:
            # Läuft immer; fragt nur Wechselrichter mit ``local_source`` ab.
            self.local.start(self.storage.get_site, self.storage)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Direktes Auslesen konnte nicht gestartet werden: %s", exc)

    def update_victron(self, site: Site) -> None:
        """Apply a changed Victron configuration (start/stop/reconnect)."""

        try:
            self.victron.restart(site)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Victron-Konfiguration konnte nicht angewendet werden: %s", exc)

    def stop(self) -> None:
        try:
            self.mqtt_publisher.stop()
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("MQTT konnte nicht sauber beendet werden: %s", exc)
        try:
            self.victron.stop()
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Victron konnte nicht sauber beendet werden: %s", exc)
        self.local.stop()

    def _handle_mqtt_snow_change(self, site: Site, mppt: Any) -> None:
        """Recompute and publish after a snow switch command (paho thread)."""

        payload = self.refresh_sync(site)
        if site.ha_publish and payload is not None:
            self.publish(payload, site)

    # ------------------------------------------------------------------
    # forecast
    # ------------------------------------------------------------------
    def _compute(self, site: Site) -> dict[str, Any]:
        effective = _effective_site(site)
        self.victron.configure(effective)
        now = datetime.now(effective.tz)
        weather = self.weather_fetcher(effective, past_days=7, forecast_days=8)
        actual_power = None
        if self.victron.configured():
            actual_power = self.victron.actual_mppt_power(effective)
        if actual_power is None:
            actual_power = self._actual_mppt_power(effective)
        actual_inverter_power = self._actual_inverter_power(effective)
        if self.local.configured(effective):
            # Direkt gelesene Wechselrichter haben Vorrang vor HA-Sensoren.
            local_mppt = self.local.actual_mppt_power(effective)
            if local_mppt:
                actual_power = {**(actual_power or {}), **local_mppt}
            local_inv = self.local.actual_inverter_power(effective)
            if local_inv:
                actual_inverter_power = {**(actual_inverter_power or {}), **local_inv}
        actual_ghi, actual_temperature = self._actual_station_values(effective, now)
        # Hat die Kurzfrist-Prognose die Station zuletzt als unplausibel erkannt
        # (Anlage liefert deutlich mehr als das gemessene Licht – Sensor
        # verdeckt, z. B. Schnee), wird die Station auch für die Tageskorrektur
        # nicht verwendet.
        last_short = self.last_shortterm or {}
        if "Station unplausibel" in str(last_short.get("grund") or ""):
            actual_ghi = None
        payload = compute_forecast(
            effective,
            weather,
            now=now,
            actual_mppt_power=actual_power,
            actual_inverter_power=actual_inverter_power,
            actual_ghi=actual_ghi,
            actual_temperature=actual_temperature,
        )
        payload["site_id"] = site.id
        if bool(getattr(effective.model, "bias_learning", False)):
            try:
                samples = bias.collect_samples(self.storage, effective, now.date())
                learned = bias.learn_factors(samples, now.date())
                bias.apply_bias_correction(payload, learned, effective, now)
            except Exception as exc:  # noqa: BLE001 - the forecast must still work
                LOGGER.warning("Lernende Korrektur fehlgeschlagen: %s", exc)
                payload["bias_correction"] = {"enabled": True, "active": False,
                                              "reason": f"Fehler: {exc}"}
        else:
            payload["bias_correction"] = {"enabled": False, "active": False}
        return payload

    def refresh_sync(self, site: Site | None = None) -> dict[str, Any]:
        """Synchronous forecast refresh (used by the MQTT network thread)."""

        site = site or self.storage.get_site()
        payload = self._compute(site)
        self.storage.save_forecast(payload, site)
        self.last_error = None
        return payload

    async def refresh(self) -> dict[str, Any]:
        """Fetch weather, compute and archive a new forecast."""

        async with self._lock:
            site = self.storage.get_site()
            try:
                payload = await asyncio.to_thread(self._compute, site)
            except Exception as exc:  # noqa: BLE001 - reported to the caller
                self.last_error = str(exc)
                raise
            self.storage.save_forecast(payload, site)
            self.last_error = None
            return payload

    async def ensure_forecast(self) -> dict[str, Any]:
        latest = self.storage.get_latest_forecast()
        if latest is not None:
            return latest
        return await self.refresh()

    # ------------------------------------------------------------------
    # daily charge plan (dynamischer Tarif, Teil 2)
    # ------------------------------------------------------------------
    def refresh_charge_plan(self, site: Site | None = None) -> dict[str, Any]:
        """Compute and store the daily plan; never controls any device."""

        site = site or self.storage.get_site()
        if not getattr(site.charge_plan, "enabled", False):
            return {
                "enabled": False,
                "status": "disabled",
                "generated_at": datetime.now(site.tz).isoformat(),
                "timezone": site.timezone,
                "hours": [],
                "warnings": [],
                "summary": "Der Ladeplan ist ausgeschaltet.",
            }

        now = datetime.now(site.tz)
        energy = getattr(site, "energy", None)
        tariff = getattr(energy, "tariff", None) if energy is not None else None
        country = str(
            getattr(tariff, "country", None)
            or getattr(energy, "country", None)
            or "AT"
        ).upper()
        if country not in ("AT", "DE"):
            country = "AT"
        try:
            prices = self.price_loader(
                country,
                data_dir=str(self.storage.data_dir),
                start=now.date(),
                end=now.date() + timedelta(days=2),
            )
        except Exception as exc:  # noqa: BLE001 - API/scheduler must still answer
            LOGGER.warning("Day-Ahead-Preise konnten nicht geladen werden: %s", exc)
            payload = {
                "enabled": True,
                "status": "price_error",
                "generated_at": now.isoformat(),
                "timezone": site.timezone,
                "hours": [],
                "warnings": [
                    "Die Day-Ahead-Preise konnten nicht geladen werden. "
                    "Bitte prüfe die Internetverbindung und versuche es später erneut."
                ],
                "summary": "Ohne Preise kann kein Ladeplan berechnet werden.",
                "error": str(exc),
            }
            self.storage.save_charge_plan(payload)
            return payload

        forecast = self.storage.get_latest_forecast()
        shortterm_payload = self.storage.get_shortterm()
        horizon = charge_plan.plan_horizon(prices, site, now=now)
        hours = horizon["hours"]
        load_profile = None
        load_source = None
        if len(hours):
            load_profile, load_error = charge_plan.read_measured_load_profile(
                site, hours, now=now
            )
            if load_profile is not None:
                load_source = "Gemessener Hausverbrauch (14 Tage)"
            elif load_error:
                LOGGER.info("Hausverbrauch-Sensor nicht nutzbar: %s", load_error)
        battery_soc = charge_plan.read_soc_percent(
            getattr(site.charge_plan, "battery_soc_entity", None)
        )
        ev_soc = None
        if getattr(site.charge_plan, "ev_enabled", False):
            ev_soc = charge_plan.read_soc_percent(
                getattr(site.charge_plan, "ev_soc_entity", None)
            )

        payload = charge_plan.build_charge_plan(
            site,
            forecast,
            prices,
            now=now,
            shortterm=shortterm_payload,
            load_profile=load_profile,
            load_profile_source=load_source,
            battery_soc_pct=battery_soc,
            ev_soc_pct=ev_soc,
        )
        self.storage.save_charge_plan(payload)
        return payload

    # ------------------------------------------------------------------
    # measured values
    # ------------------------------------------------------------------
    def _actual_mppt_power(self, site: Site) -> dict[str, pd.Series] | None:
        if not ha_client.configured():
            return None
        end = datetime.now(site.tz)
        start = end - timedelta(hours=ACTUAL_POWER_HOURS)
        result: dict[str, pd.Series] = {}
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                if not mppt.ha_power_entity:
                    continue
                series = ha_client.power_series(
                    mppt.ha_power_entity, start, end, tz=site.timezone
                )
                if series is not None and len(series):
                    result[mppt.id] = series
        return result or None

    def _actual_inverter_power(self, site: Site) -> dict[str, pd.Series] | None:
        """Measured AC power per inverter (used for snow feedback).

        A power sensor on the inverter is preferred; without one the engine
        sums the MPPT sensors itself.  Energy-today sensors are deliberately
        not used here: feedback needs the intraday shape up to noon.
        """

        if not ha_client.configured():
            return None
        end = datetime.now(site.tz)
        start = end - timedelta(hours=ACTUAL_POWER_HOURS)
        result: dict[str, pd.Series] = {}
        for inverter in site.inverters:
            if not inverter.ha_power_entity:
                continue
            series = ha_client.power_series(
                inverter.ha_power_entity, start, end, tz=site.timezone
            )
            if series is not None and len(series):
                result[inverter.id] = series
        return result or None

    def _actual_station_values(
        self, site: Site, now: datetime
    ) -> tuple[pd.Series | None, pd.Series | None]:
        """Read today's measured irradiance/temperature for the nowcast."""

        entity = getattr(getattr(site, "station", None), "ghi_entity", None)
        if not entity or not ha_client.configured():
            return None, None
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
            hours=1
        )
        ghi = ha_client.irradiance_series(
            entity, start, now, tz=site.timezone
        )
        temperature = None
        temperature_entity = getattr(
            getattr(site, "station", None), "temperature_entity", None
        )
        if temperature_entity:
            temperature = ha_client.sensor_series(
                temperature_entity, start, now, tz=site.timezone
            )
        return ghi, temperature

    # ------------------------------------------------------------------
    # short-term nowcast (30/60 minutes)
    # ------------------------------------------------------------------
    @staticmethod
    def _recent_mean(
        series: pd.Series | None, now: datetime, minutes: float
    ) -> tuple[float | None, float | None]:
        """Mean of the values of the last *minutes* and their age."""

        if series is None or series.empty:
            return None, None
        now_utc = pd.Timestamp(now)
        if now_utc.tzinfo is None:
            now_utc = now_utc.tz_localize("UTC")
        else:
            now_utc = now_utc.tz_convert("UTC")
        cutoff = now_utc - pd.Timedelta(minutes=float(minutes))
        values = series.loc[series.index >= cutoff].dropna()
        if values.empty:
            return None, None
        newest = values.index.max()
        age = max(0.0, (now_utc - newest).total_seconds() / 60.0)
        return float(values.mean()), age

    def _shortterm_inverter_power(
        self, site: Site, now: datetime
    ) -> tuple[dict[str, float], dict[str, float]]:
        """Mean measured AC power per inverter over the last few minutes."""

        if not ha_client.configured():
            return {}, {}
        end = now
        start = end - timedelta(minutes=SHORTTERM_LOOKBACK_MIN)
        powers: dict[str, float] = {}
        ages: dict[str, float] = {}
        for inverter in site.inverters:
            entities = []
            if inverter.ha_power_entity:
                entities.append(inverter.ha_power_entity)
            else:
                entities.extend(
                    mppt.ha_power_entity
                    for mppt in inverter.mppts
                    if mppt.ha_power_entity
                )
            if not entities:
                continue

            parts: list[pd.Series] = []
            complete = True
            for entity in entities:
                series = ha_client.power_series(
                    entity, start, end, tz=site.timezone
                )
                if series is None or series.empty:
                    reading = ha_client.power_now(entity)
                    if reading is None:
                        complete = False
                        break
                    series = pd.Series(
                        [reading[0]], index=pd.DatetimeIndex([reading[1]])
                    )
                parts.append(series)
            if not complete or not parts:
                continue

            total = parts[0]
            if len(parts) > 1:
                total = pd.concat(parts, axis=1).sum(axis=1, min_count=len(parts))
            value, age = self._recent_mean(
                total.dropna(), now, SHORTTERM_ACTUAL_MEAN_MIN
            )
            if value is None:
                continue
            powers[inverter.id] = value
            ages[inverter.id] = age if age is not None else 0.0
        return powers, ages

    def _shortterm_station_ghi(
        self, site: Site, now: datetime
    ) -> tuple[float | None, float | None]:
        """Mean measured global irradiance of the local station."""

        entity = getattr(getattr(site, "station", None), "ghi_entity", None)
        if not entity or not ha_client.configured():
            return None, None
        end = now
        start = end - timedelta(minutes=SHORTTERM_LOOKBACK_MIN)
        series = ha_client.irradiance_series(
            entity, start, end, tz=site.timezone
        )
        value, age = self._recent_mean(
            series, now, SHORTTERM_STATION_MEAN_MIN
        )
        if value is not None:
            return value, age if age is not None else 0.0
        reading = ha_client.irradiance_now(entity)
        if reading is None:
            return None, None
        now_utc = pd.Timestamp(now).tz_convert("UTC")
        age = max(0.0, (now_utc - reading[1]).total_seconds() / 60.0)
        return float(reading[0]), age

    def refresh_shortterm(
        self, site: Site | None = None
    ) -> dict[str, Any] | None:
        """Compute and store the 30/60-minute nowcast without weather calls.

        At night no Home-Assistant reads happen; a zero payload with the
        visible reason ``Nacht`` is stored instead.  Returns ``None`` only if
        the forecast is missing and no neutral payload could be built.
        """

        site = site or self.storage.get_site()
        now = datetime.now(site.tz)
        latest = self.storage.get_latest_forecast()
        if not shortterm.is_daytime(site, now):
            payload = shortterm.night_payload(site, now=now)
        elif latest is None:
            payload = shortterm.empty_payload(site, now=now)
        else:
            powers, ages = self._shortterm_inverter_power(site, now)
            ghi, ghi_age = self._shortterm_station_ghi(site, now)
            payload = shortterm.compute_shortterm(
                site,
                latest,
                now=now,
                actual_power_w=powers or None,
                actual_age_min=ages or None,
                station_ghi_wm2=ghi,
                station_age_min=ghi_age,
            )
        self.storage.save_shortterm(payload)
        self.last_shortterm = payload
        return payload

    def _current_night_payload(
        self, site: Site, now: datetime
    ) -> dict[str, Any] | None:
        """Reuse tonight's stored night payload instead of writing every 5 min."""

        stored = self.storage.get_shortterm()
        if not isinstance(stored, dict) or stored.get("status") != "nacht":
            return None
        try:
            calculated = pd.Timestamp(stored.get("berechnet_um"))
            if calculated.tzinfo is None:
                calculated = calculated.tz_localize("UTC")
            calculated = calculated.tz_convert(site.timezone)
        except (TypeError, ValueError):
            return None
        if calculated.date() != now.date():
            return None
        return stored

    # ------------------------------------------------------------------
    # shading detection
    # ------------------------------------------------------------------
    @staticmethod
    def _fine_power(entity: str, start: datetime, end: datetime) -> pd.Series | None:
        """Time-weighted 5-minute mean power (W) from HA history."""

        history = ha_client.get_history(entity, start, end)
        if history is None:
            return None
        stamps: list[pd.Timestamp] = []
        values: list[float] = []
        for state in history:
            number = ha_client._number(state)
            stamp = ha_client._timestamp(state)
            if number is None or stamp is None:
                continue
            stamps.append(stamp)
            values.append(number * ha_client._power_factor(ha_client._unit(state)))
        if not values:
            return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
        series = pd.Series(values, index=pd.DatetimeIndex(stamps))
        series = series[~series.index.duplicated(keep="last")].sort_index()
        # HA stores changes only: hold each value until the next change.
        minute = series.resample("1min").last().ffill(limit=30)
        five = minute.resample("5min").mean().dropna()
        # Drop the still running bucket.
        cutoff = pd.Timestamp(end).tz_convert("UTC").floor("5min")
        return five[five.index < cutoff]

    def collect_mppt_samples(self, site: Site | None = None) -> int:
        """Archive 5-minute MPPT power for the shading detection."""

        site = site or self.storage.get_site()
        if not ha_client.configured():
            return 0
        now = datetime.now(site.tz)
        written = 0
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                if not mppt.ha_power_entity:
                    continue
                last = self.storage.last_mppt_sample_ts(mppt.id)
                if last is None:
                    start = now - timedelta(days=SHADING_BACKFILL_DAYS)
                else:
                    start = max(
                        datetime.fromtimestamp(last, tz=site.tz) - timedelta(minutes=15),
                        now - timedelta(days=SHADING_BACKFILL_DAYS),
                    )
                # Fetch day by day to keep single HA requests small.
                cursor = start
                while cursor < now:
                    chunk_end = min(cursor + timedelta(days=1), now)
                    try:
                        series = self._fine_power(mppt.ha_power_entity, cursor, chunk_end)
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.warning("MPPT-Verlauf %s nicht lesbar: %s", mppt.ha_power_entity, exc)
                        series = None
                    if series is not None and len(series):
                        written += self.storage.save_mppt_samples(mppt.id, series)
                    cursor = chunk_end
        cutoff = now - timedelta(days=SHADING_KEEP_DAYS)
        self.storage.prune_mppt_samples(int(cutoff.timestamp()))
        return written

    def run_shading_detect(self, site: Site | None = None) -> dict[str, Any]:
        """Analyse the archive and store suggestions (never changes the site)."""

        site = site or self.storage.get_site()
        previous = self.storage.get_shading_detect() or {}
        dismissed = {
            key
            for key, value in (previous.get("mppts") or {}).items()
            if value.get("dismissed")
        }
        results: dict[str, dict[str, Any]] = {}
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                power = self.storage.get_mppt_samples(mppt.id) if mppt.ha_power_entity else None
                result = shade_detect.analyze_mppt(site, mppt, power).as_dict()
                result["inverter"] = inverter.name
                result["is_new"] = shade_detect.is_new(result, mppt)
                old = (previous.get("mppts") or {}).get(mppt.id) or {}
                same = (
                    old.get("obstacles") == result["obstacles"]
                    and old.get("grid") == result["grid"]
                )
                result["dismissed"] = mppt.id in dismissed and same
                results[mppt.id] = result
        stats = self.storage.mppt_sample_stats()
        days = 0
        if stats.get("first") and stats.get("last"):
            days = int((stats["last"] - stats["first"]) / 86400) + 1
        payload = shade_detect.summary_payload(results, days, datetime.now(site.tz))
        self.storage.save_shading_detect(payload)
        self.publish_shading_state(site, payload)
        return payload

    def publish_shading_state(self, site: Site, payload: dict[str, Any] | None = None) -> None:
        if not site.ha_publish or not ha_client.configured():
            return
        payload = payload or self.storage.get_shading_detect() or {}
        open_items = [
            value
            for value in (payload.get("mppts") or {}).values()
            if (value.get("is_new") or value.get("loss_hint")) and not value.get("dismissed")
        ]
        attributes = {
            "friendly_name": "SolarSicht Verschattungs-Vorschläge",
            "icon": "mdi:weather-sunny-off",
            "ausgewertet": payload.get("generated_at"),
            "tage_mit_daten": payload.get("samples_days"),
            "vorschlaege": [
                {
                    "mppt": value.get("name"),
                    "hindernisse": len(value.get("obstacles") or []),
                    "raster_monate": sorted((value.get("grid") or {}).keys()),
                    "dauerverlust": (value.get("loss_hint") or {}).get("factor"),
                    "klare_tage": len(value.get("clear_days") or []),
                }
                for value in open_items
            ],
        }
        try:
            ha_client.set_state(SHADING_SENSOR, len(open_items), attributes)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Verschattungs-Sensor nicht veröffentlicht: %s", exc)

    def shading_detect_due(self, site: Site) -> bool:
        now = datetime.now(site.tz)
        if now.hour < SHADING_ANALYZE_AFTER_HOUR:
            return False
        previous = self.storage.get_shading_detect()
        if not previous or not previous.get("generated_at"):
            return True
        try:
            last = datetime.fromisoformat(previous["generated_at"]).astimezone(site.tz)
        except ValueError:
            return True
        return last.date() < now.date()

    def collect_irradiance(self, site: Site | None = None) -> int:
        """Store measured daily irradiation for the weather comparison."""

        site = site or self.storage.get_site()
        entity = getattr(getattr(site, "station", None), "ghi_entity", None)
        if not entity or not ha_client.configured():
            return 0
        today = datetime.now(site.tz).date()
        stored = 0
        for offset in range(ACTUAL_DAYS - 1, -1, -1):
            day = today - timedelta(days=offset)
            try:
                value = ha_client.daily_irradiance(
                    entity, day, tz=site.timezone
                )
            except Exception as exc:  # noqa: BLE001 - one day must not stop the rest
                LOGGER.warning(
                    "Einstrahlung %s für %s fehlgeschlagen: %s",
                    entity,
                    day,
                    exc,
                )
                continue
            if value is None:
                continue
            self.storage.set_irradiance(day, value)
            stored += 1
        return stored

    def collect_actuals(self, site: Site | None = None) -> int:
        """Read the daily energy of every inverter for 8 days.

        When Victron is active it is the primary source for inverters with a
        ``victron_ref``; Home Assistant is only used for the remaining
        inverters (and as a fallback when Victron is disabled).
        """

        site = site or self.storage.get_site()
        self.victron.configure(site)
        stored = 0
        if self.victron.configured():
            try:
                stored += self.victron.collect_actuals(self.storage, site)
            except Exception as exc:  # noqa: BLE001 - one source must not stop the rest
                LOGGER.warning("Victron-Ist-Werte konnten nicht gelesen werden: %s", exc)
        if not ha_client.configured():
            return stored
        today = datetime.now(site.tz).date()
        for offset in range(ACTUAL_DAYS - 1, -1, -1):
            day = today - timedelta(days=offset)
            for inverter in site.inverters:
                if inverter.victron_ref is not None and self.victron.configured():
                    continue
                if inverter.local_source is not None:
                    continue  # Tagesertrag schreibt der LocalSourcePoller
                entity = inverter.ha_energy_today_entity
                if not entity:
                    continue
                try:
                    value = ha_client.daily_energy(entity, day, tz=site.timezone)
                except Exception as exc:  # noqa: BLE001 - one sensor must not stop the rest
                    LOGGER.warning("Ist-Wert %s für %s fehlgeschlagen: %s", entity, day, exc)
                    continue
                if value is None:
                    continue
                self.storage.set_actual(day, inverter.id, value)
                stored += 1
        return stored

    def collect_comparisons(self, site: Site | None = None) -> int:
        """Read the configured comparison sources (last state per day)."""

        if not ha_client.configured():
            return 0
        site = site or self.storage.get_site()
        if not site.compare_sources:
            return 0
        today = datetime.now(site.tz).date()
        stored = 0
        for source in site.compare_sources:
            for offset in range(COMPARE_DAYS - 1, -1, -1):
                day = today - timedelta(days=offset)
                try:
                    value = ha_client.daily_last_value(
                        source.entity, day, tz=site.timezone
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.warning(
                        "Vergleichsquelle %s für %s fehlgeschlagen: %s",
                        source.entity,
                        day,
                        exc,
                    )
                    continue
                if value is None:
                    continue
                self.storage.set_compare(day, source.name, value)
                stored += 1
        return stored

    # ------------------------------------------------------------------
    # HA publishing
    # ------------------------------------------------------------------
    def publish(self, payload: dict[str, Any], site: Site | None = None) -> int:
        site = site or self.storage.get_site()
        if not site.ha_publish:
            return 0

        # The hourly payload usually has no short-term block; merge the
        # independently refreshed 5-minute nowcast so publishing it never
        # overwrites the new sensors with zeros.
        if isinstance(payload, dict) and "shortterm" not in payload:
            stored_shortterm = self.storage.get_shortterm()
            if stored_shortterm is not None:
                payload = {**payload, "shortterm": stored_shortterm}

        # Preferred path: permanent MQTT discovery entities.
        if self.mqtt_publisher.available():
            try:
                published = self.mqtt_publisher.publish_forecast(site, payload)
                if published is not None:
                    self._cleanup_legacy_rest_states(site)
                    return published
            except Exception as exc:  # noqa: BLE001 - fall back to REST
                LOGGER.warning("MQTT-Veröffentlichung fehlgeschlagen: %s", exc)

        # Legacy fallback without MQTT: volatile REST states, as before.
        if not ha_client.configured():
            return 0
        plan = None
        if getattr(site.charge_plan, "enabled", False):
            plan = self.storage.get_charge_plan()
        return _publish_sensors(site, payload, plan)

    def _cleanup_legacy_rest_states(self, site: Site) -> None:
        """Once after switching to MQTT: drop the old volatile REST states.

        They have the same entity ids as the MQTT entities should get and
        would otherwise force HA to append ``_2`` until the next HA restart.
        """

        marker = Path(self.storage.data_dir) / "legacy_rest_cleanup_done"
        if marker.exists() or not ha_client.configured():
            return
        ids = [
            "sensor.solarsicht_prognose_heute",
            "sensor.solarsicht_prognose_morgen",
            "sensor.solarsicht_prognose_uebermorgen",
            "sensor.solarsicht_rest_heute",
            "sensor.solarsicht_spitze_heute",
            "sensor.solarsicht_leistung_jetzt",
        ]
        for inverter in site.inverters:
            slug = entity_slug(inverter.id)
            ids += [f"sensor.solarsicht_{slug}_prognose_heute", f"sensor.solarsicht_{slug}_prognose_morgen"]
        for entity_id in ids:
            try:
                ha_client.delete_state(entity_id)
            except Exception:  # noqa: BLE001
                pass
        try:
            marker.write_text("done", encoding="utf-8")
        except OSError:
            pass
        LOGGER.info("Alte REST-Zustände entfernt: %d", len(ids))

    def push_eos(self, payload: dict[str, Any] | None = None, site: Site | None = None) -> dict[str, Any]:
        """Push the forecast to Akkudoktor-EOS and remember the result."""

        site = site or self.storage.get_site()
        if payload is None:
            payload = self.storage.get_latest_forecast() or {}
        result = eos_export.push(site, payload)
        self.last_eos = result
        if result.get("ok"):
            LOGGER.info("EOS: %s Werte übertragen", result.get("points"))
        return result

    def publish_snow_states(self, site: Site | None = None) -> int:
        """Publish snow switch states after a change made in the app."""

        site = site or self.storage.get_site()
        if not site.ha_publish:
            return 0
        if not self.mqtt_publisher.available():
            return 0
        try:
            return self.mqtt_publisher.publish_snow_states(site)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Schnee-Schalter konnten nicht veröffentlicht werden: %s", exc)
            return 0


def _publish_sensors(
    site: Site,
    payload: dict[str, Any],
    charge_plan_payload: dict[str, Any] | None = None,
) -> int:
    """Publish all documented sensors.  Individual errors are only logged."""

    computed_at = payload.get("computed_at")
    values = payload.get("values") or []
    daily = {str(item.get("date")): item for item in payload.get("daily") or []}
    inverter_daily: dict[tuple[str, str], dict] = {}
    for item in payload.get("inverter_daily") or []:
        inverter_daily[(str(item.get("date")), str(item.get("inverter_id")))] = item

    now = datetime.now(site.tz)
    today = now.date()
    dates = {
        "heute": today.isoformat(),
        "morgen": (today + timedelta(days=1)).isoformat(),
        "uebermorgen": (today + timedelta(days=2)).isoformat(),
    }

    inverter_today: dict[str, list[dict[str, Any]]] = {}
    for row in payload.get("inverters") or []:
        timestamp = _parse_timestamp(row.get("timestamp"))
        if timestamp is None:
            continue
        try:
            local_day = timestamp.tz_convert(site.timezone).date().isoformat()
        except (TypeError, ValueError):
            local_day = timestamp.date().isoformat()
        if local_day != today.isoformat():
            continue
        inverter_id = str(row.get("inverter_id"))
        inverter_today.setdefault(inverter_id, []).append(
            {"t": row.get("timestamp"), "w": round(float(row.get("pv_power") or 0.0), 1)}
        )

    today_values: list[dict[str, Any]] = []
    for row in values:
        timestamp = _parse_timestamp(row.get("timestamp"))
        if timestamp is None:
            continue
        try:
            local_day = timestamp.tz_convert(site.timezone).date().isoformat()
        except (TypeError, ValueError):
            local_day = timestamp.date().isoformat()
        if local_day == dates["heute"]:
            today_values.append(
                {
                    "t": row.get("timestamp"),
                    "w": round(float(row.get("pv_power") or 0.0), 1),
                }
            )

    def daily_kwh(key: str) -> float:
        item = daily.get(dates[key]) or {}
        try:
            return round(float(item.get("pv_energy_kwh") or 0.0), 2)
        except (TypeError, ValueError):
            return 0.0

    def bias_attrs(key: str) -> dict[str, Any]:
        """Uncorrected value and factor of the learning correction, if any."""

        item = daily.get(dates[key]) or {}
        attrs: dict[str, Any] = {}
        if item.get("bias_factor") is not None:
            attrs["unkorrigiert_kwh"] = item.get("pv_energy_kwh_raw")
            attrs["korrekturfaktor"] = item.get("bias_factor")
        if item.get("weather_class"):
            attrs["wetterlage"] = item.get("weather_class")
        return attrs

    peak_kw = 0.0
    current_w = 0.0
    remaining_kwh = 0.0
    current_seen = False
    for row in values:
        timestamp = _parse_timestamp(row.get("timestamp"))
        if timestamp is None:
            continue
        try:
            local = timestamp.tz_convert(site.timezone)
        except (TypeError, ValueError):
            local = timestamp
        if local.date().isoformat() != dates["heute"]:
            continue
        power = float(row.get("pv_power") or 0.0)
        peak_kw = max(peak_kw, power / 1000.0)
        if local <= now:
            current_w = power
            current_seen = True
        if local + pd.Timedelta(minutes=15) > now:
            remaining_kwh += power * 0.25 / 1000.0
    if not current_seen and today_values:
        current_w = float(today_values[0].get("w") or 0.0)
    remaining_kwh = round(remaining_kwh, 3)
    peak_kw = round(peak_kw, 3)
    current_w = round(current_w, 1)

    published = 0
    central = [
        (
            f"{SENSOR_PREFIX}_prognose_heute",
            daily_kwh("heute"),
            "kWh",
            "energy",
            "SolarSicht Prognose heute",
            {"forecast": today_values, **bias_attrs("heute")},
            "total",
        ),
        (
            f"{SENSOR_PREFIX}_prognose_morgen",
            daily_kwh("morgen"),
            "kWh",
            "energy",
            "SolarSicht Prognose morgen",
            bias_attrs("morgen"),
            "total",
        ),
        (
            f"{SENSOR_PREFIX}_prognose_uebermorgen",
            daily_kwh("uebermorgen"),
            "kWh",
            "energy",
            "SolarSicht Prognose übermorgen",
            bias_attrs("uebermorgen"),
            "total",
        ),
        (
            f"{SENSOR_PREFIX}_rest_heute",
            remaining_kwh,
            "kWh",
            "energy",
            "SolarSicht Rest heute",
            {},
            "total",
        ),
        (
            f"{SENSOR_PREFIX}_spitze_heute",
            peak_kw,
            "kW",
            "power",
            "SolarSicht Spitze heute",
            {},
            "measurement",
        ),
        (
            f"{SENSOR_PREFIX}_leistung_jetzt",
            current_w,
            "W",
            "power",
            "SolarSicht Leistung jetzt",
            {},
            "measurement",
        ),
    ]

    # 30/60-minute nowcast sensors (central).  The per-inverter values live in
    # the attributes, so a multi-inverter site stays at eight extra entities.
    short_state = shortterm.sensor_state(payload.get("shortterm"))
    for horizon in shortterm.SHORTTERM_HORIZONS_MIN:
        prefix = f"kurzfrist_{horizon}min"
        attrs = short_state[f"{prefix}_attribute"]
        for suffix, unit, device_class, state_class, label in (
            ("leistung", "W", "power", "measurement", "Leistung"),
            ("energie", "kWh", "energy", None, "Energie"),
            (
                "leistung_pessimistisch",
                "W",
                "power",
                "measurement",
                "Leistung pessimistisch",
            ),
            (
                "energie_pessimistisch",
                "kWh",
                "energy",
                None,
                "Energie pessimistisch",
            ),
        ):
            central.append(
                (
                    f"{SENSOR_PREFIX}_naechste_{horizon}min_{suffix}",
                    short_state[f"{prefix}_{suffix}"],
                    unit,
                    device_class,
                    f"SolarSicht nächste {horizon} Minuten {label}",
                    attrs,
                    state_class,
                )
            )

    for entity_id, value, unit, device_class, friendly_name, extra, state_class in central:
        attributes = {
            "unit_of_measurement": unit,
            "device_class": device_class,
            "friendly_name": friendly_name,
            "computed_at": computed_at,
            **extra,
        }
        if state_class:
            attributes["state_class"] = state_class
        if ha_client.set_state(entity_id, _number(value, 3), attributes) is not None:
            published += 1

    for inverter in site.inverters:
        slug = entity_slug(inverter.id)
        for key, suffix in (("heute", "heute"), ("morgen", "morgen")):
            item = inverter_daily.get((dates[key], inverter.id)) or {}
            try:
                value = round(float(item.get("pv_energy_kwh") or 0.0), 2)
            except (TypeError, ValueError):
                value = 0.0
            entity_id = f"{SENSOR_PREFIX}_{slug}_prognose_{suffix}"
            attributes = {
                "unit_of_measurement": "kWh",
                "device_class": "energy",
                "friendly_name": f"SolarSicht {inverter.name} Prognose {key}",
                "computed_at": computed_at,
                "state_class": "total",
            }
            if key == "heute":
                attributes["forecast"] = inverter_today.get(inverter.id, [])
            if ha_client.set_state(entity_id, _number(value, 3), attributes) is not None:
                published += 1

    if (
        getattr(site.charge_plan, "enabled", False)
        and isinstance(charge_plan_payload, dict)
        and charge_plan_payload.get("status") == "ok"
        and charge_plan_payload.get("current")
    ):
        plan_state = charge_plan.sensor_state(charge_plan_payload)
        computed = charge_plan_payload.get("generated_at") or computed_at
        plan_sensors = [
            (
                f"{SENSOR_PREFIX}_ladeplan_aktion",
                plan_state["ladeplan_aktion"],
                "",
                None,
                "SolarSicht Ladeplan Aktion",
                plan_state["ladeplan_attribute"],
            ),
            (
                f"{SENSOR_PREFIX}_akku_ziel_soc",
                plan_state["akku_ziel_soc"],
                "%",
                "battery",
                "SolarSicht Akku Ziel-SOC",
                plan_state["ladeplan_attribute"],
            ),
            (
                f"{SENSOR_PREFIX}_strompreis_aktuell",
                plan_state["strompreis_aktuell"],
                "ct/kWh",
                None,
                "SolarSicht Strompreis aktuell",
                plan_state["strompreis_attribute"],
            ),
            (
                f"{SENSOR_PREFIX}_guenstigstes_fenster",
                plan_state["guenstigstes_fenster"],
                "",
                None,
                "SolarSicht günstigstes Fenster",
                plan_state["guenstigstes_fenster_attribute"],
            ),
        ]
        for entity_id, value, unit, device_class, friendly_name, extra in plan_sensors:
            attributes = {
                "friendly_name": friendly_name,
                "computed_at": computed,
                **extra,
            }
            if unit:
                attributes["unit_of_measurement"] = unit
            if device_class:
                attributes["device_class"] = device_class
            if entity_id.endswith("akku_ziel_soc") or entity_id.endswith("strompreis_aktuell"):
                attributes["state_class"] = "measurement"
            if ha_client.set_state(entity_id, value, attributes) is not None:
                published += 1
        binary_prefix = "binary_sensor.solarsicht"
        for entity_id, key, friendly_name in (
            (
                f"{binary_prefix}_netzladen_empfohlen",
                "netzladen_empfohlen",
                "SolarSicht Netzladen empfohlen",
            ),
            (
                f"{binary_prefix}_akku_entladesperre",
                "akku_entladesperre",
                "SolarSicht Akku Entladesperre",
            ),
            (
                f"{binary_prefix}_auto_laden_empfohlen",
                "auto_laden_empfohlen",
                "SolarSicht Auto laden empfohlen",
            ),
        ):
            attributes = {
                "friendly_name": friendly_name,
                "computed_at": computed,
            }
            if ha_client.set_state(entity_id, plan_state[key], attributes) is not None:
                published += 1

    LOGGER.info("%d SolarSicht-Sensoren veröffentlicht", published)
    return published


class Scheduler:
    """Async hourly forecast loop plus an independent 5-minute nowcast loop."""

    def __init__(
        self,
        service: ForecastService,
        *,
        interval_seconds: int = INTERVAL_SECONDS,
        shortterm_interval_seconds: int = SHORTTERM_INTERVAL_SECONDS,
        run_on_start: bool = True,
    ) -> None:
        self.service = service
        self.interval_seconds = max(30, int(interval_seconds))
        self.shortterm_interval_seconds = max(60, int(shortterm_interval_seconds))
        self.run_on_start = run_on_start
        self._task: asyncio.Task | None = None
        self._shortterm_task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    async def start(self) -> None:
        self.service.start()
        self._stopping.clear()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(
                self._loop(), name="solarsicht-scheduler"
            )
        if self._shortterm_task is None or self._shortterm_task.done():
            self._shortterm_task = asyncio.create_task(
                self._shortterm_loop(), name="solarsicht-shortterm"
            )

    async def stop(self) -> None:
        self._stopping.set()
        tasks = [
            task
            for task in (self._task, self._shortterm_task)
            if task is not None
        ]
        self._task = None
        self._shortterm_task = None
        if not tasks:
            self.service.stop()
            return
        for task in tasks:
            task.cancel()
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            self.service.stop()

    async def _loop(self) -> None:
        if self.run_on_start:
            await self.run_once()
        while not self._stopping.is_set():
            try:
                await asyncio.wait_for(
                    self._stopping.wait(), timeout=self.interval_seconds
                )
            except asyncio.TimeoutError:
                pass
            if self._stopping.is_set():
                break
            await self.run_once()

    async def _shortterm_loop(self) -> None:
        if self.run_on_start:
            await self.run_shortterm_once()
        while not self._stopping.is_set():
            try:
                await asyncio.wait_for(
                    self._stopping.wait(), timeout=self.shortterm_interval_seconds
                )
            except asyncio.TimeoutError:
                pass
            if self._stopping.is_set():
                break
            await self.run_shortterm_once()

    async def run_shortterm_once(self) -> dict[str, Any] | None:
        """Refresh and publish the 30/60-minute nowcast; never raises.

        This path performs no weather API request.  During the night the
        stored zero payload of the same night is reused, so neither HA nor the
        database is touched every five minutes.
        """

        site: Site | None = None
        try:
            site = self.service.storage.get_site()
        except Exception:  # noqa: BLE001
            LOGGER.exception("Anlagenkonfiguration konnte nicht geladen werden")

        if site is not None:
            now = datetime.now(site.tz)
            if not shortterm.is_daytime(site, now):
                stored = self.service._current_night_payload(site, now)
                if stored is not None:
                    return stored

        payload: dict[str, Any] | None = None
        try:
            payload = await asyncio.to_thread(
                self.service.refresh_shortterm, site
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.error("Kurzfrist-Prognose fehlgeschlagen: %s", exc)

        if site is not None and site.ha_publish and payload is not None:
            try:
                latest = self.service.storage.get_latest_forecast()
                if latest is None:
                    latest = {"shortterm": payload}
                await asyncio.to_thread(self.service.publish, latest, site)
            except Exception as exc:  # noqa: BLE001
                LOGGER.error(
                    "Kurzfrist-Sensoren konnten nicht veröffentlicht werden: %s", exc
                )
        return payload

    async def run_once(self) -> dict[str, Any] | None:
        """One complete refresh; never raises."""

        payload: dict[str, Any] | None = None
        site: Site | None = None
        try:
            site = self.service.storage.get_site()
        except Exception:  # noqa: BLE001
            LOGGER.exception("Anlagenkonfiguration konnte nicht geladen werden")

        try:
            payload = await self.service.refresh()
        except Exception as exc:  # noqa: BLE001
            LOGGER.error("Prognoseberechnung fehlgeschlagen: %s", exc)

        if site is not None:
            try:
                await asyncio.to_thread(self.service.collect_actuals, site)
            except Exception as exc:  # noqa: BLE001
                LOGGER.error("Ist-Werte konnten nicht geladen werden: %s", exc)
            try:
                await asyncio.to_thread(self.service.collect_comparisons, site)
            except Exception as exc:  # noqa: BLE001
                LOGGER.error("Vergleichswerte konnten nicht geladen werden: %s", exc)
            try:
                await asyncio.to_thread(self.service.collect_irradiance, site)
            except Exception as exc:  # noqa: BLE001
                LOGGER.error("Einstrahlungswerte konnten nicht geladen werden: %s", exc)
            try:
                await asyncio.to_thread(self.service.collect_mppt_samples, site)
                if self.service.shading_detect_due(site):
                    await asyncio.to_thread(self.service.run_shading_detect, site)
            except Exception as exc:  # noqa: BLE001
                LOGGER.error("Verschattungs-Erkennung fehlgeschlagen: %s", exc)
            if getattr(site.charge_plan, "enabled", False):
                try:
                    await asyncio.to_thread(
                        self.service.refresh_charge_plan, site
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.error("Ladeplan konnte nicht berechnet werden: %s", exc)

        if site is not None and site.ha_publish:
            try:
                if payload is None:
                    payload = self.service.storage.get_latest_forecast()
                if payload is not None:
                    await asyncio.to_thread(self.service.publish, payload, site)
            except Exception as exc:  # noqa: BLE001
                LOGGER.error("Sensoren konnten nicht veröffentlicht werden: %s", exc)

        if site is not None and site.eos.push_configured:
            try:
                if payload is None:
                    payload = self.service.storage.get_latest_forecast()
                if payload is not None:
                    await asyncio.to_thread(self.service.push_eos, payload, site)
            except Exception as exc:  # noqa: BLE001
                LOGGER.error("Prognose konnte nicht an EOS gesendet werden: %s", exc)

        return payload

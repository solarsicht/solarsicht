"""Home Assistant MQTT discovery for SolarSicht.

The publisher creates permanent Home Assistant entities with ``unique_id``
and a device registry entry instead of the volatile ``POST /api/states``
calls.  Discovery messages are retained, so they survive a Home Assistant
restart and are re-sent by the broker after a reconnect.

Deployment modes:

* **Add-on**: the MQTT service is read from the Supervisor
  (``GET http://supervisor/services/mqtt`` with ``SUPERVISOR_TOKEN``).
* **Standalone**: ``MQTT_HOST``, ``MQTT_PORT``, ``MQTT_USER`` and
  ``MQTT_PASSWORD`` environment variables.

If no MQTT credentials are available, :meth:`MqttPublisher.publish_forecast`
returns ``None`` and the caller falls back to the legacy REST state API.
"""

from __future__ import annotations

import importlib.metadata
import json
import logging
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import httpx
import pandas as pd

from . import charge_plan, eos_export
from .config_model import Inverter, Mppt, Site
from .shortterm import sensor_state as shortterm_sensor_state
from .snow import UnknownMpptError, apply_manual_snow

try:  # paho-mqtt >= 2.0 is listed in requirements.txt
    import paho.mqtt.client as mqtt
    from paho.mqtt.enums import CallbackAPIVersion
except Exception:  # pragma: no cover - only when the optional dependency is missing
    mqtt = None  # type: ignore[assignment]
    CallbackAPIVersion = None  # type: ignore[assignment]

LOGGER = logging.getLogger("solarsicht.mqtt")

SUPERVISOR_MQTT_URL = "http://supervisor/services/mqtt"
DISCOVERY_PREFIX = "homeassistant"
DEFAULT_PORT = 1883
REQUEST_TIMEOUT = 5.0
STATUS_ONLINE = "online"
STATUS_OFFLINE = "offline"
DISCOVERY_FILE = "mqtt_discovery.json"


def package_version() -> str:
    """Return the installed package version (source-tree fallback)."""

    try:
        return importlib.metadata.version("solarsicht")
    except importlib.metadata.PackageNotFoundError:
        from . import __version__

        return __version__
    except Exception:  # pragma: no cover - defensive
        from . import __version__

        return __version__


def entity_slug(value: str) -> str:
    """Turn an id/name into a valid HA object-id fragment."""

    text = unicodedata.normalize("NFD", str(value))
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    text = text.replace("ß", "ss").lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text or "solarsicht"


@dataclass(frozen=True)
class MqttConfig:
    """Connection settings for one MQTT broker."""

    host: str
    port: int = DEFAULT_PORT
    username: str | None = None
    password: str | None = None
    tls: bool = False
    client_id: str | None = None


def _int_port(value: Any) -> int:
    try:
        port = int(value)
    except (TypeError, ValueError):
        return DEFAULT_PORT
    return port if 0 < port <= 65535 else DEFAULT_PORT


def _supervisor_mqtt_config(token: str) -> MqttConfig | None:
    """Read the MQTT service credentials from the HA Supervisor."""

    try:
        response = httpx.get(
            SUPERVISOR_MQTT_URL,
            headers={"Authorization": f"Bearer {token}"},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        LOGGER.warning("MQTT-Dienst des Supervisors nicht erreichbar: %s", exc)
        return None

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        data = payload if isinstance(payload, dict) else {}
    host = str(data.get("host") or "").strip()
    if not host:
        LOGGER.warning("Supervisor lieferte keinen MQTT-Host")
        return None
    return MqttConfig(
        host=host,
        port=_int_port(data.get("port")),
        username=str(data.get("username") or "").strip() or None,
        password=str(data.get("password") or "") or None,
        tls=bool(data.get("ssl") or data.get("tls")),
    )


def load_mqtt_config() -> MqttConfig | None:
    """Return MQTT credentials from the Supervisor or environment."""

    token = (os.environ.get("SUPERVISOR_TOKEN") or "").strip()
    if token:
        supervisor = _supervisor_mqtt_config(token)
        if supervisor is not None:
            return supervisor
        # In the add-on the Supervisor is authoritative.  Falling back to
        # standalone variables is still useful for development containers.

    host = (os.environ.get("MQTT_HOST") or "").strip()
    if not host:
        return None
    return MqttConfig(
        host=host,
        port=_int_port(os.environ.get("MQTT_PORT")),
        username=(os.environ.get("MQTT_USER") or "").strip() or None,
        password=os.environ.get("MQTT_PASSWORD") or None,
        tls=(os.environ.get("MQTT_TLS") or "").strip().lower()
        in {"1", "true", "yes", "on"},
    )


def configured() -> bool:
    """Whether MQTT credentials are available."""

    return load_mqtt_config() is not None


# Alias kept for callers that use a more explicit name.
mqtt_configured = configured


def _number(value: Any, digits: int = 3) -> float:
    try:
        return round(float(value), digits)
    except (TypeError, ValueError):
        return 0.0


def _timestamp(value: Any) -> pd.Timestamp | None:
    try:
        return pd.Timestamp(value)
    except (TypeError, ValueError):
        return None


def _local_day(value: Any, site: Site) -> str | None:
    timestamp = _timestamp(value)
    if timestamp is None:
        return None
    try:
        if timestamp.tzinfo is not None:
            timestamp = timestamp.tz_convert(site.timezone)
    except (TypeError, ValueError):
        pass
    return timestamp.date().isoformat()


def site_key(site: Site) -> str:
    return entity_slug(site.id)


def site_device(site: Site) -> dict[str, Any]:
    """Discovery ``device`` block for the main SolarSicht device."""

    return {
        "identifiers": [f"solarsicht_{site_key(site)}"],
        "name": "SolarSicht",
        "manufacturer": "SolarSicht",
        "model": "PV-Prognose",
        "sw_version": package_version(),
    }


def inverter_device(site: Site, inverter: Inverter) -> dict[str, Any]:
    """Discovery ``device`` block for an inverter sub-device."""

    return {
        "identifiers": [f"solarsicht_{site_key(site)}_{entity_slug(inverter.id)}"],
        "name": f"SolarSicht {inverter.name}",
        "manufacturer": "SolarSicht",
        "model": "Wechselrichter",
        "via_device": f"solarsicht_{site_key(site)}",
    }


@dataclass(frozen=True)
class SensorSpec:
    """One discovered sensor entity."""

    object_id: str
    name: str
    value_key: str
    unit: str | None
    device_class: str | None
    state_class: str | None
    device: dict[str, Any]
    icon: str | None = None
    attributes_key: str | None = None


@dataclass(frozen=True)
class BinarySensorSpec:
    """One discovered binary sensor (ON/OFF recommendation)."""

    object_id: str
    name: str
    value_key: str
    device: dict[str, Any]
    icon: str | None = None
    attributes_key: str | None = None


@dataclass(frozen=True)
class SwitchSpec:
    """One discovered MQTT switch for a manual snow override."""

    object_id: str
    name: str
    command_topic: str
    state_topic: str
    state_key: str
    device: dict[str, Any]


class MqttPublisher:
    """Publish SolarSicht sensors and snow switches via MQTT discovery.

    The object is deliberately usable from the scheduler worker thread and
    from paho's network thread.  A missing broker or a missing dependency only
    disables MQTT; callers can keep using the REST fallback.
    """

    def __init__(
        self,
        storage: Any,
        *,
        on_snow_change: Callable[[Site, Mppt], Any] | None = None,
        config: MqttConfig | dict[str, Any] | None = None,
        client: Any | None = None,
        client_factory: Callable[[MqttConfig], Any] | None = None,
    ) -> None:
        self.storage = storage
        self.on_snow_change = on_snow_change
        self._config = self._coerce_config(config)
        self._client = client
        self._explicit_client = client is not None
        self._client_factory = client_factory
        self._started = False
        self._connected = False
        self._loop_started = False
        self._subscribed_site: str | None = None
        self._published_topics: set[str] = self._load_published_topics()

    # ------------------------------------------------------------------
    # configuration / lifecycle
    # ------------------------------------------------------------------
    @staticmethod
    def _coerce_config(config: MqttConfig | dict[str, Any] | None) -> MqttConfig | None:
        if config is None or isinstance(config, MqttConfig):
            return config
        host = str(config.get("host") or "").strip()
        if not host:
            return None
        return MqttConfig(
            host=host,
            port=_int_port(config.get("port")),
            username=str(config.get("username") or "").strip() or None,
            password=str(config.get("password") or "") or None,
            tls=bool(config.get("tls") or config.get("ssl")),
            client_id=str(config.get("client_id") or "").strip() or None,
        )

    def available(self) -> bool:
        """Whether MQTT publishing is possible."""

        if self._client is not None:
            return True
        if self._config is not None:
            return True
        return load_mqtt_config() is not None

    def start(self) -> bool:
        """Create and connect the paho client if MQTT is configured."""

        if self._started and self._client is not None:
            return True
        if self._client is None:
            if mqtt is None and self._client_factory is None:
                LOGGER.warning("paho-mqtt ist nicht installiert; MQTT deaktiviert")
                return False
            config = self._config or load_mqtt_config()
            if config is None:
                return False
            self._config = config
            try:
                self._client = self._create_client(config)
            except Exception as exc:  # noqa: BLE001 - no MQTT must never stop the app
                LOGGER.warning("MQTT-Client konnte nicht erstellt werden: %s", exc)
                return False
        self._started = True
        if self._explicit_client:
            return True
        return self._connect_client()

    def _create_client(self, config: MqttConfig) -> Any:
        if self._client_factory is not None:
            return self._client_factory(config)

        client_id = config.client_id or f"solarsicht-{os.getpid()}"
        if CallbackAPIVersion is not None:
            client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)
        else:  # pragma: no cover - paho 1.x fallback
            client = mqtt.Client(client_id=client_id)
        if config.username:
            client.username_pw_set(config.username, config.password or None)
        if config.tls:
            client.tls_set()
        return client

    def _connect_client(self) -> bool:
        client = self._client
        config = self._config
        if client is None or config is None:
            return False
        site = self._current_site()
        status_topic = self.status_topic(site)
        try:
            if hasattr(client, "will_set"):
                client.will_set(status_topic, STATUS_OFFLINE, qos=0, retain=True)
            if hasattr(client, "on_connect"):
                client.on_connect = self._on_connect
            if hasattr(client, "on_message"):
                client.on_message = self._on_message
            if hasattr(client, "on_disconnect"):
                client.on_disconnect = self._on_disconnect
            if hasattr(client, "connect_async"):
                client.connect_async(config.host, config.port, keepalive=60)
            else:  # pragma: no cover - very small fake clients
                client.connect(config.host, config.port, keepalive=60)
            if hasattr(client, "loop_start"):
                client.loop_start()
                self._loop_started = True
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("MQTT-Verbindung zu %s:%s fehlgeschlagen: %s", config.host, config.port, exc)
            return False
        return True

    def stop(self) -> None:
        """Disconnect cleanly and mark the availability topic offline."""

        client = self._client
        if client is None:
            self._started = False
            return
        try:
            site = self._current_site()
            self._publish(self.status_topic(site), STATUS_OFFLINE, retain=True)
        except Exception:  # noqa: BLE001 - shutdown must not raise
            pass
        try:
            if self._loop_started and hasattr(client, "loop_stop"):
                client.loop_stop()
            if not self._explicit_client and hasattr(client, "disconnect"):
                client.disconnect()
        except Exception:  # noqa: BLE001
            pass
        self._loop_started = False
        self._connected = False
        self._started = False
        if not self._explicit_client:
            self._client = None

    # ------------------------------------------------------------------
    # topics / discovery payloads
    # ------------------------------------------------------------------
    @staticmethod
    def status_topic(site: Site) -> str:
        return f"solarsicht/{site.id}/status"

    @staticmethod
    def state_topic(site: Site) -> str:
        return f"solarsicht/{site.id}/state"

    @staticmethod
    def switch_state_topic(site: Site, mppt_id: str) -> str:
        return f"solarsicht/{site.id}/snow/{mppt_id}/state"

    @staticmethod
    def switch_command_topic(site: Site, mppt_id: str) -> str:
        return f"solarsicht/{site.id}/snow/{mppt_id}/set"

    def _discovery_topic(self, site: Site, component: str, object_id: str) -> str:
        return (
            f"{DISCOVERY_PREFIX}/{component}/solarsicht_{site_key(site)}/"
            f"{object_id}/config"
        )

    def _state_payload(self, site: Site, payload: dict[str, Any]) -> dict[str, Any]:
        """Build the shared JSON state and the sensor/switch specifications."""

        now = datetime.now(site.tz)
        today = now.date()
        dates = {
            "heute": today.isoformat(),
            "morgen": (today + timedelta(days=1)).isoformat(),
            "uebermorgen": (today + timedelta(days=2)).isoformat(),
        }
        daily = {str(item.get("date")): item for item in payload.get("daily") or []}
        inverter_daily: dict[tuple[str, str], dict] = {}
        for item in payload.get("inverter_daily") or []:
            inverter_daily[
                (str(item.get("date")), str(item.get("inverter_id")))
            ] = item

        today_values: list[dict[str, Any]] = []
        for row in payload.get("values") or []:
            if _local_day(row.get("timestamp"), site) != dates["heute"]:
                continue
            today_values.append(
                {
                    "t": row.get("timestamp"),
                    "w": _number(row.get("pv_power"), 1),
                }
            )

        inverter_today: dict[str, list[dict[str, Any]]] = {}
        for row in payload.get("inverters") or []:
            if _local_day(row.get("timestamp"), site) != dates["heute"]:
                continue
            inverter_id = str(row.get("inverter_id"))
            inverter_today.setdefault(inverter_id, []).append(
                {
                    "t": row.get("timestamp"),
                    "w": _number(row.get("pv_power"), 1),
                }
            )

        def daily_kwh(key: str) -> float:
            item = daily.get(dates[key]) or {}
            return _number(item.get("pv_energy_kwh"), 2)

        peak_kw = 0.0
        current_w = 0.0
        remaining_kwh = 0.0
        current_seen = False
        for row in payload.get("values") or []:
            timestamp = _timestamp(row.get("timestamp"))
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

        state: dict[str, Any] = {
            "prognose_heute": daily_kwh("heute"),
            "prognose_morgen": daily_kwh("morgen"),
            "prognose_uebermorgen": daily_kwh("uebermorgen"),
            "rest_heute": _number(remaining_kwh, 3),
            "spitze_heute": _number(peak_kw, 3),
            "leistung_jetzt": _number(current_w, 1),
            "forecast": today_values,
            "forecast_attributes": {"forecast": today_values},
            "computed_at": payload.get("computed_at"),
        }

        shortterm_payload = payload.get("shortterm")
        if not isinstance(shortterm_payload, dict):
            getter = getattr(self.storage, "get_shortterm", None)
            if callable(getter):
                try:
                    shortterm_payload = getter()
                except Exception:  # noqa: BLE001 - missing data must not stop MQTT
                    shortterm_payload = None
        state.update(shortterm_sensor_state(shortterm_payload))

        # Täglicher Ladeplan (dynamischer Tarif, Teil 2).  Er wird nur
        # veröffentlicht, wenn der Nutzer ihn ausdrücklich eingeschaltet hat.
        plan_payload = payload.get("charge_plan")
        if not isinstance(plan_payload, dict) and getattr(site, "charge_plan", None) is not None:
            if site.charge_plan.enabled:
                getter = getattr(self.storage, "get_charge_plan", None)
                if callable(getter):
                    try:
                        plan_payload = getter()
                    except Exception:  # noqa: BLE001 - stale/missing plan is harmless
                        plan_payload = None
        plan_available = bool(
            getattr(site, "charge_plan", None) is not None
            and site.charge_plan.enabled
            and isinstance(plan_payload, dict)
            and plan_payload.get("status") == "ok"
            and plan_payload.get("current")
        )
        if plan_available:
            state.update(charge_plan.sensor_state(plan_payload))

        central = [
            (
                "solarsicht_prognose_heute",
                "Prognose heute",
                "prognose_heute",
                "kWh",
                "energy",
                None,
                "mdi:solar-power",
                "forecast_attributes",
            ),
            (
                "solarsicht_prognose_morgen",
                "Prognose morgen",
                "prognose_morgen",
                "kWh",
                "energy",
                None,
                "mdi:solar-power",
                None,
            ),
            (
                "solarsicht_prognose_uebermorgen",
                "Prognose übermorgen",
                "prognose_uebermorgen",
                "kWh",
                "energy",
                None,
                "mdi:solar-power",
                None,
            ),
            (
                "solarsicht_rest_heute",
                "Rest heute",
                "rest_heute",
                "kWh",
                "energy",
                None,
                "mdi:weather-sunny",
                None,
            ),
            (
                "solarsicht_spitze_heute",
                "Spitze heute",
                "spitze_heute",
                "kW",
                "power",
                "measurement",
                "mdi:chart-line",
                None,
            ),
            (
                "solarsicht_leistung_jetzt",
                "Leistung jetzt",
                "leistung_jetzt",
                "W",
                "power",
                "measurement",
                "mdi:flash",
                None,
            ),
        ]

        # 30/60-minute nowcast: four central power/energy sensors per horizon.
        # The per-inverter values are attributes of these entities, so adding
        # an inverter does not flood Home Assistant with new sensors.
        for horizon in (30, 60):
            prefix = f"kurzfrist_{horizon}min"
            for suffix, label, unit, device_class, state_class in (
                ("leistung", "Leistung", "W", "power", "measurement"),
                ("energie", "Energie", "kWh", "energy", None),
                (
                    "leistung_pessimistisch",
                    "Leistung pessimistisch",
                    "W",
                    "power",
                    "measurement",
                ),
                (
                    "energie_pessimistisch",
                    "Energie pessimistisch",
                    "kWh",
                    "energy",
                    None,
                ),
            ):
                central.append(
                    (
                        f"solarsicht_naechste_{horizon}min_{suffix}",
                        f"Nächste {horizon} Minuten {label}",
                        f"{prefix}_{suffix}",
                        unit,
                        device_class,
                        state_class,
                        "mdi:clock-fast",
                        f"{prefix}_attribute",
                    )
                )

        if plan_available:
            central.extend(
                [
                    (
                        "solarsicht_ladeplan_aktion",
                        "Ladeplan Aktion",
                        "ladeplan_aktion",
                        None,
                        None,
                        None,
                        "mdi:calendar-clock",
                        "ladeplan_attribute",
                    ),
                    (
                        "solarsicht_akku_ziel_soc",
                        "Akku Ziel-SOC",
                        "akku_ziel_soc",
                        "%",
                        "battery",
                        "measurement",
                        "mdi:battery-charging",
                        "ladeplan_attribute",
                    ),
                    (
                        "solarsicht_strompreis_aktuell",
                        "Strompreis aktuell",
                        "strompreis_aktuell",
                        "ct/kWh",
                        None,
                        "measurement",
                        "mdi:currency-eur",
                        "strompreis_attribute",
                    ),
                    (
                        "solarsicht_guenstigstes_fenster",
                        "Günstigstes Fenster",
                        "guenstigstes_fenster",
                        None,
                        None,
                        None,
                        "mdi:clock-check-outline",
                        "guenstigstes_fenster_attribute",
                    ),
                ]
            )

        # PV-Prognose für Akkudoktor-EOS (Anbieter "PVForecastHomeAssistant"):
        # Attribut "forecast" mit den EOS-Standardschlüsseln datetime/watts.
        eos_cfg = getattr(site, "eos", None)
        if eos_cfg is None or eos_cfg.ha_sensor:
            eos_series = eos_export.power_series(
                site,
                payload,
                now,
                getattr(eos_cfg, "horizon_hours", eos_export.DEFAULT_HOURS),
                getattr(eos_cfg, "inverter_ids", None),
            )
            state["eos_prognose_kwh"] = eos_export.series_energy_kwh(eos_series)
            state["eos_attribute"] = {
                "forecast": eos_export.ha_forecast_rows(eos_series),
                "interval_minutes": 15,
                "unit": "W",
                "source": "SolarSicht",
            }
            central.append(
                (
                    "solarsicht_pv_prognose_eos",
                    "PV-Prognose für EOS",
                    "eos_prognose_kwh",
                    "kWh",
                    "energy",
                    None,
                    "mdi:solar-power-variant",
                    "eos_attribute",
                )
            )

        sensors: list[SensorSpec] = []
        device = site_device(site)
        for object_id, label, value_key, unit, device_class, state_class, icon, attrs in central:
            sensors.append(
                SensorSpec(
                    object_id=object_id,
                    name=label,
                    value_key=value_key,
                    unit=unit,
                    device_class=device_class,
                    state_class=state_class,
                    device=device,
                    icon=icon,
                    attributes_key=attrs,
                )
            )

        for inverter in site.inverters:
            slug = entity_slug(inverter.id)
            inverter_device_info = inverter_device(site, inverter)
            for key, suffix in (("heute", "heute"), ("morgen", "morgen")):
                item = inverter_daily.get((dates[key], inverter.id)) or {}
                value_key = f"solarsicht_{slug}_prognose_{suffix}"
                state[value_key] = _number(item.get("pv_energy_kwh"), 2)
                attrs_key = None
                if key == "heute":
                    attrs_key = "inverter_forecast_attributes"
                    state.setdefault(attrs_key, {})[slug] = {
                        "forecast": inverter_today.get(inverter.id, [])
                    }
                    attrs_key = f'inverter_forecast_attributes["{slug}"]'
                sensors.append(
                    SensorSpec(
                        object_id=value_key,
                        name=f"Prognose {key}",
                        value_key=value_key,
                        unit="kWh",
                        device_class="energy",
                        state_class=None,
                        device=inverter_device_info,
                        icon="mdi:solar-power",
                        attributes_key=attrs_key,
                    )
                )

        binary_sensors: list[BinarySensorSpec] = []
        if plan_available:
            for object_id, label, value_key, icon in (
                (
                    "solarsicht_netzladen_empfohlen",
                    "Netzladen empfohlen",
                    "netzladen_empfohlen",
                    "mdi:transmission-tower-import",
                ),
                (
                    "solarsicht_akku_entladesperre",
                    "Akku Entladesperre",
                    "akku_entladesperre",
                    "mdi:battery-lock",
                ),
                (
                    "solarsicht_auto_laden_empfohlen",
                    "Auto laden empfohlen",
                    "auto_laden_empfohlen",
                    "mdi:car-electric",
                ),
            ):
                binary_sensors.append(
                    BinarySensorSpec(
                        object_id=object_id,
                        name=label,
                        value_key=value_key,
                        device=device,
                        icon=icon,
                        attributes_key="ladeplan_attribute",
                    )
                )

        switches: list[SwitchSpec] = []
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                mppt_slug = entity_slug(mppt.id)
                object_id = f"solarsicht_{mppt_slug}_schnee"
                state_key = f"snow_{mppt_slug}"
                manual = mppt.snow.manual
                state[state_key] = "ON" if manual.active else "OFF"
                switches.append(
                    SwitchSpec(
                        object_id=object_id,
                        name=f"Schnee {mppt.name}",
                        command_topic=self.switch_command_topic(site, mppt.id),
                        state_topic=self.switch_state_topic(site, mppt.id),
                        state_key=state_key,
                        device=inverter_device(site, inverter),
                    )
                )

        return {
            "state": state,
            "sensors": sensors,
            "binary_sensors": binary_sensors,
            "switches": switches,
            "state_topic": self.state_topic(site),
            "status_topic": self.status_topic(site),
        }

    def _sensor_config(
        self, site: Site, spec: SensorSpec, *, state_topic: str, status_topic: str
    ) -> dict[str, Any]:
        config: dict[str, Any] = {
            "name": spec.name,
            "unique_id": f"solarsicht_{site_key(site)}_{spec.object_id}",
            # object_id for older HA, default_entity_id for HA >= 2025.10
            "object_id": spec.object_id,
            "default_entity_id": f"sensor.{spec.object_id}",
            "state_topic": state_topic,
            "value_template": f"{{{{ value_json.{spec.value_key} }}}}",
            "device": spec.device,
            "availability_topic": status_topic,
            "payload_available": STATUS_ONLINE,
            "payload_not_available": STATUS_OFFLINE,
        }
        if spec.unit:
            config["unit_of_measurement"] = spec.unit
        if spec.device_class:
            config["device_class"] = spec.device_class
        if spec.state_class:
            config["state_class"] = spec.state_class
        if spec.icon:
            config["icon"] = spec.icon
        if spec.attributes_key:
            config["json_attributes_topic"] = state_topic
            config["json_attributes_template"] = (
                f"{{{{ value_json.{spec.attributes_key} | tojson }}}}"
            )
        return config

    def _binary_sensor_config(
        self, site: Site, spec: BinarySensorSpec, *, state_topic: str, status_topic: str
    ) -> dict[str, Any]:
        config: dict[str, Any] = {
            "name": spec.name,
            "unique_id": f"solarsicht_{site_key(site)}_{spec.object_id}",
            "object_id": spec.object_id,
            "default_entity_id": f"binary_sensor.{spec.object_id}",
            "state_topic": state_topic,
            "value_template": f"{{{{ value_json.{spec.value_key} }}}}",
            "payload_on": "ON",
            "payload_off": "OFF",
            "device": spec.device,
            "availability_topic": status_topic,
            "payload_available": STATUS_ONLINE,
            "payload_not_available": STATUS_OFFLINE,
        }
        if spec.icon:
            config["icon"] = spec.icon
        if spec.attributes_key:
            config["json_attributes_topic"] = state_topic
            config["json_attributes_template"] = (
                f"{{{{ value_json.{spec.attributes_key} | tojson }}}}"
            )
        return config

    def _switch_config(
        self, site: Site, spec: SwitchSpec, *, status_topic: str
    ) -> dict[str, Any]:
        return {
            "name": spec.name,
            "unique_id": f"solarsicht_{site_key(site)}_{spec.object_id}",
            "object_id": spec.object_id,
            "default_entity_id": f"switch.{spec.object_id}",
            "command_topic": spec.command_topic,
            "state_topic": spec.state_topic,
            "payload_on": "ON",
            "payload_off": "OFF",
            "state_on": "ON",
            "state_off": "OFF",
            "icon": "mdi:snowflake",
            "device": spec.device,
            "availability_topic": status_topic,
            "payload_available": STATUS_ONLINE,
            "payload_not_available": STATUS_OFFLINE,
        }

    # ------------------------------------------------------------------
    # publishing
    # ------------------------------------------------------------------
    def _current_site(self) -> Site:
        return self.storage.get_site()

    def publish_forecast(self, site: Site, payload: dict[str, Any]) -> int | None:
        """Publish discovery, state, snow switches and availability.

        Returns the number of discovered sensor states or ``None`` when MQTT
        is not configured (the caller then uses the REST fallback).
        """

        if not self.available():
            return None
        if not self.start() or self._client is None:
            return None

        built = self._state_payload(site, payload)
        state_topic = built["state_topic"]
        status_topic = built["status_topic"]

        self._publish(status_topic, STATUS_ONLINE, retain=True)
        self._publish(
            state_topic,
            json.dumps(built["state"], ensure_ascii=False, separators=(",", ":")),
            retain=True,
        )

        current_topics: set[str] = set()
        for spec in built["sensors"]:
            topic = self._discovery_topic(site, "sensor", spec.object_id)
            config = self._sensor_config(
                site, spec, state_topic=state_topic, status_topic=status_topic
            )
            self._publish(topic, json.dumps(config, ensure_ascii=False), retain=True)
            current_topics.add(topic)

        for spec in built["binary_sensors"]:
            topic = self._discovery_topic(site, "binary_sensor", spec.object_id)
            config = self._binary_sensor_config(
                site, spec, state_topic=state_topic, status_topic=status_topic
            )
            self._publish(topic, json.dumps(config, ensure_ascii=False), retain=True)
            current_topics.add(topic)

        for switch in built["switches"]:
            topic = self._discovery_topic(site, "switch", switch.object_id)
            config = self._switch_config(site, switch, status_topic=status_topic)
            self._publish(topic, json.dumps(config, ensure_ascii=False), retain=True)
            current_topics.add(topic)
            self._publish(
                switch.state_topic,
                built["state"].get(switch.state_key, "OFF"),
                retain=True,
            )

        self._remove_stale_topics(current_topics)
        self._subscribe(site)
        return len(built["sensors"]) + len(built["binary_sensors"])

    # Backwards-friendly alias.
    def publish(self, site: Site, payload: dict[str, Any]) -> int | None:
        return self.publish_forecast(site, payload)

    def publish_snow_states(self, site: Site) -> int:
        """Publish every snow switch state (after an in-app change)."""

        if not self.available() or not self.start() or self._client is None:
            return 0
        published = 0
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                if self.publish_snow_state(site, mppt):
                    published += 1
        return published

    def publish_snow_state(self, site: Site, mppt: Mppt) -> bool:
        if not self.available() or not self.start() or self._client is None:
            return False
        payload = "ON" if mppt.snow.manual.active else "OFF"
        return self._publish(
            self.switch_state_topic(site, mppt.id), payload, retain=True
        )

    def handle_snow_command(
        self,
        mppt_id: str,
        payload: Any,
        *,
        site: Site | None = None,
    ) -> bool:
        """Apply an MQTT ``ON``/``OFF`` snow command to the stored site.

        The same helper as ``POST /api/mppt/{id}/snow`` is used, so the
        resulting manual override is identical.  ``on_snow_change`` is called
        afterwards (the scheduler wires it to a new forecast calculation).
        """

        if isinstance(payload, bytes):
            payload = payload.decode("utf-8", errors="replace")
        command = str(payload).strip().upper()
        if command not in {"ON", "OFF"}:
            LOGGER.warning("Unbekanntes Schnee-Kommando %r für %s", payload, mppt_id)
            return False

        site = site or self._current_site()
        try:
            updated = apply_manual_snow(
                site,
                mppt_id,
                active=command == "ON",
                coverage_pct=100.0,
                until="manual",
            )
        except UnknownMpptError:
            LOGGER.warning("Schnee-Kommando für unbekannten MPPT %s", mppt_id)
            return False

        saved = self.storage.save_site(updated)
        mppt = None
        for inverter in saved.inverters:
            for candidate in inverter.mppts:
                if candidate.id == mppt_id:
                    mppt = candidate
                    break
            if mppt is not None:
                break
        if mppt is not None:
            self.publish_snow_state(saved, mppt)

        if self.on_snow_change is not None:
            try:
                self.on_snow_change(saved, mppt)
            except Exception as exc:  # noqa: BLE001 - command itself already succeeded
                LOGGER.exception("Neuberechnung nach Schnee-Kommando fehlgeschlagen: %s", exc)
        return True

    # ------------------------------------------------------------------
    # paho callbacks
    # ------------------------------------------------------------------
    def _on_connect(self, *args: Any) -> None:
        reason_code = args[3] if len(args) > 3 else 0
        failed = getattr(reason_code, "is_failure", None)
        if callable(failed) and failed():
            LOGGER.warning("MQTT-Verbindung abgelehnt: %s", reason_code)
            return
        if isinstance(reason_code, int) and reason_code != 0:
            LOGGER.warning("MQTT-Verbindung abgelehnt: %s", reason_code)
            return
        self._connected = True
        site = self._current_site()
        self._publish(self.status_topic(site), STATUS_ONLINE, retain=True)
        self._subscribe(site)

    def _on_disconnect(self, *args: Any) -> None:
        self._connected = False

    def _on_message(self, *args: Any) -> None:
        message = args[2] if len(args) > 2 else None
        topic = str(getattr(message, "topic", "") or "")
        payload = getattr(message, "payload", b"")
        parts = topic.split("/")
        if len(parts) != 5 or parts[0] != "solarsicht" or parts[2] != "snow":
            return
        if parts[4] != "set":
            return
        self.handle_snow_command(parts[3], payload)

    def _subscribe(self, site: Site) -> None:
        client = self._client
        if client is None or not hasattr(client, "subscribe"):
            return
        if self._subscribed_site == site.id:
            return
        try:
            client.subscribe(f"solarsicht/{site.id}/snow/+/set")
            self._subscribed_site = site.id
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("MQTT-Subscribe fehlgeschlagen: %s", exc)

    # ------------------------------------------------------------------
    # low-level helpers
    # ------------------------------------------------------------------
    def _publish(self, topic: str, payload: str, *, retain: bool = True) -> bool:
        client = self._client
        if client is None:
            return False
        try:
            result = client.publish(topic, payload, qos=0, retain=retain)
        except TypeError:
            try:  # pragma: no cover - simplified fake clients
                result = client.publish(topic, payload)
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("MQTT-Publish %s fehlgeschlagen: %s", topic, exc)
                return False
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("MQTT-Publish %s fehlgeschlagen: %s", topic, exc)
            return False
        return int(getattr(result, "rc", 0) or 0) == 0

    def _topics_path(self) -> Path | None:
        data_dir = getattr(self.storage, "data_dir", None)
        if data_dir is None:
            return None
        try:
            return Path(data_dir) / DISCOVERY_FILE
        except TypeError:  # pragma: no cover - defensive
            return None

    def _load_published_topics(self) -> set[str]:
        path = self._topics_path()
        if path is None or not path.exists():
            return set()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return set()
        if isinstance(raw, list):
            return {str(item) for item in raw if str(item).startswith("homeassistant/")}
        return set()

    def _save_published_topics(self, topics: set[str]) -> None:
        path = self._topics_path()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(sorted(topics), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except OSError:
            LOGGER.debug("Konnte MQTT-Discovery-Liste nicht speichern", exc_info=True)

    def _remove_stale_topics(self, current: set[str]) -> None:
        stale = self._published_topics - current
        for topic in sorted(stale):
            self._publish(topic, "", retain=True)
        if stale:
            LOGGER.info("%d veraltete MQTT-Discovery-Einträge entfernt", len(stale))
        self._published_topics = set(current)
        self._save_published_topics(self._published_topics)

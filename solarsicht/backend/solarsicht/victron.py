"""Read-only Victron (Venus OS / Cerbo GX) values via the local MQTT broker.

The module implements the small subset of the Venus OS MQTT API that
SolarSicht needs for measured values:

* discover the portal id from ``N/<portal>/system/0/Serial``,
* discover solar chargers and PV inverters on
  ``N/<portal>/solarcharger/+/#`` and ``N/<portal>/pvinverter/+/#``,
* publish the required keep-alive on ``R/<portal>/keepalive`` every 30 s,
* buffer the received power values and aggregate them to 15-minute means,
* keep the daily energy counters so the scheduler can store them in the
  same ``actual_daily`` table as the Home Assistant values.

Everything is deliberately defensive: a missing broker, a dropped
connection or a malformed payload only disables the measured values for the
moment and never raises into the scheduler/API.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

from .config_model import Site, VictronRef, VictronSource

try:  # paho-mqtt >= 2.0 is listed in requirements.txt
    import paho.mqtt.client as mqtt
    from paho.mqtt.enums import CallbackAPIVersion
except Exception:  # pragma: no cover - only when the optional dependency is missing
    mqtt = None  # type: ignore[assignment]
    CallbackAPIVersion = None  # type: ignore[assignment]

LOGGER = logging.getLogger("solarsicht.victron")

DEFAULT_PORT = 1883
KEEPALIVE_INTERVAL = 30.0
DISCOVERY_TIMEOUT = 10.0
DISCOVERY_SETTLE = 0.4
RECONNECT_MAX_SECONDS = 60.0
SAMPLE_RETENTION = timedelta(hours=48)
DAILY_RETENTION = timedelta(days=14)
ACTUAL_DAYS = 8

SOLARCHARGER = "solarcharger"
PVINVERTER = "pvinverter"

# Read-only topics.  The values are all JSON objects with a ``value`` key,
# e.g. ``{"value": 1234.5}``; the parser also accepts a bare number.
POWER_PATHS = {
    SOLARCHARGER: "Yield/Power",
    PVINVERTER: "Ac/Power",
}
DAILY_PATHS = {
    SOLARCHARGER: "History/Daily/0/Yield",
    PVINVERTER: "Ac/Energy/Forward",
}
PRODUCT_PATHS = {"ProductName", "CustomName", "Serial"}

# Last discovery result per broker, used by GET /api/sources/victron/devices
# while the background reader has not seen any devices yet.
_DEVICE_CACHE: dict[str, dict[str, Any]] = {}
_DEVICE_CACHE_LOCK = threading.Lock()


def _cache_key(config: VictronSource | dict[str, Any]) -> str:
    if isinstance(config, dict):
        host = str(config.get("host") or "").strip().lower()
        port = int(config.get("port") or DEFAULT_PORT)
    else:
        host = str(config.host or "").strip().lower()
        port = int(config.port or DEFAULT_PORT)
    return f"{host}:{port}"


def remember_devices(config: VictronSource | dict[str, Any], result: dict[str, Any]) -> None:
    with _DEVICE_CACHE_LOCK:
        _DEVICE_CACHE[_cache_key(config)] = {
            **result,
            "cached_at": datetime.now(timezone.utc).isoformat(),
        }


def cached_devices(config: VictronSource | dict[str, Any]) -> dict[str, Any] | None:
    with _DEVICE_CACHE_LOCK:
        entry = _DEVICE_CACHE.get(_cache_key(config))
        return dict(entry) if entry else None


# ----------------------------------------------------------------------
# small parsing helpers
# ----------------------------------------------------------------------
def decode_payload(payload: Any) -> str:
    if payload is None:
        return ""
    if isinstance(payload, bytes):
        try:
            return payload.decode("utf-8", errors="replace").strip()
        except Exception:  # noqa: BLE001 - defensive
            return ""
    return str(payload).strip()


def payload_number(payload: Any) -> float | None:
    """Return the numeric ``value`` of a Venus OS JSON payload."""

    text = decode_payload(payload)
    if not text:
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        try:
            return float(text.replace(",", "."))
        except (TypeError, ValueError):
            return None
    if isinstance(data, dict):
        value = data.get("value")
    else:
        value = data
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def payload_text(payload: Any) -> str | None:
    text = decode_payload(payload)
    if not text:
        return None
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return text or None
    if isinstance(data, dict):
        value = data.get("value")
        return str(value).strip() if value is not None else None
    return str(data).strip() or None


def split_topic(topic: Any) -> tuple[str, str, int, str] | None:
    """Split ``N/<portal>/<category>/<instance>/<path>``.

    Returns ``(portal, category, instance, path)`` or ``None``.  The
    ``system/0/Serial`` topic is covered by the same pattern.
    """

    parts = str(topic or "").split("/")
    if len(parts) < 5 or parts[0] != "N":
        return None
    portal = parts[1].strip()
    category = parts[2].strip()
    try:
        instance = int(parts[3])
    except (TypeError, ValueError):
        return None
    path = "/".join(parts[4:])
    if not portal or not category or not path:
        return None
    return portal, category, instance, path


def tracker_from_path(path: str) -> int | None:
    match = re.match(r"^Pv/(\d+)(?:/|$)", str(path or ""))
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def keepalive_topic(portal_id: str) -> str:
    return f"R/{portal_id}/keepalive"


def system_serial_topic() -> str:
    return "N/+/system/0/Serial"


def discovery_topic(pattern: str) -> str:
    return f"N/+/{pattern}/+/#"


# ----------------------------------------------------------------------
# discovery
# ----------------------------------------------------------------------
@dataclass
class _Device:
    type: str
    instance: int
    product_name: str | None = None
    custom_name: str | None = None
    serial: str | None = None
    trackers: set[int] = field(default_factory=set)
    nr_of_trackers: int | None = None
    values: dict[str, float] = field(default_factory=dict)

    @property
    def name(self) -> str:
        custom = (self.custom_name or "").strip()
        product = (self.product_name or "").strip()
        if custom and product and custom != product:
            return f"{custom} ({product})"
        return custom or product or f"{self.type} {self.instance}"

    def as_dict(self) -> dict[str, Any]:
        trackers = sorted(self.trackers)
        count = max(len(trackers), int(self.nr_of_trackers or 0))
        return {
            "type": self.type,
            "instance": self.instance,
            "name": self.name,
            "product_name": self.product_name,
            "custom_name": self.custom_name,
            "serial": self.serial,
            "trackers": trackers,
            "tracker_count": count,
            "values": {key: round(value, 3) for key, value in self.values.items()},
        }


class DiscoveryCollector:
    """Collects portal id and device metadata from MQTT messages."""

    def __init__(self) -> None:
        self.portal_id: str | None = None
        self.devices: dict[tuple[str, int], _Device] = {}
        self.messages = 0

    def _device(self, kind: str, instance: int) -> _Device:
        key = (kind, instance)
        if key not in self.devices:
            self.devices[key] = _Device(type=kind, instance=instance)
        return self.devices[key]

    def handle(self, topic: Any, payload: Any) -> bool:
        """Process one message.  Returns ``True`` when the portal was found."""

        parsed = split_topic(topic)
        if parsed is None:
            return False
        portal, category, instance, path = parsed

        if category == "system" and instance == 0 and path == "Serial":
            if self.portal_id is None:
                self.portal_id = portal
                self.messages += 1
                return True
            return False

        if category not in (SOLARCHARGER, PVINVERTER):
            return False
        if self.portal_id is not None and portal != self.portal_id:
            return False

        device = self._device(category, instance)
        self.messages += 1
        if path in PRODUCT_PATHS:
            text = payload_text(payload)
            if path == "ProductName":
                device.product_name = text
            elif path == "CustomName":
                device.custom_name = text
            else:
                device.serial = text
        elif path == "NrOfTrackers":
            number = payload_number(payload)
            if number is not None:
                device.nr_of_trackers = int(number)
        tracker = tracker_from_path(path)
        if tracker is not None:
            device.trackers.add(tracker)
        number = payload_number(payload)
        if number is not None and path in {
            "Yield/Power",
            "Ac/Power",
            "History/Daily/0/Yield",
            "Ac/Energy/Forward",
            "Pv/0/P",
        }:
            device.values[path] = number
        return False

    def devices_list(self) -> list[dict[str, Any]]:
        return [
            device.as_dict()
            for _key, device in sorted(
                self.devices.items(), key=lambda item: (item[0][0], item[0][1])
            )
        ]

    def result(self, *, ok: bool, error: str | None = None) -> dict[str, Any]:
        return {
            "ok": ok,
            "portal_id": self.portal_id,
            "devices": self.devices_list(),
            "error": error,
        }


def _make_client(config: VictronSource, client_factory: Callable[[Any], Any] | None = None) -> Any:
    if client_factory is not None:
        return client_factory(config)
    if mqtt is None:
        raise RuntimeError(
            "paho-mqtt ist nicht installiert; Victron-Werte sind nicht verfügbar."
        )
    client_id = f"solarsicht-victron-{os.getpid()}-{int(time.time() * 1000) % 100000}"
    if CallbackAPIVersion is not None:
        client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)
    else:  # pragma: no cover - paho 1.x fallback
        client = mqtt.Client(client_id=client_id)
    if config.username:
        client.username_pw_set(config.username, config.password or None)
    if config.tls:
        client.tls_set()
    return client


def _reason_ok(reason_code: Any) -> bool:
    failed = getattr(reason_code, "is_failure", None)
    if callable(failed):
        try:
            return not failed()
        except Exception:  # noqa: BLE001
            pass
    try:
        return int(reason_code) == 0
    except (TypeError, ValueError):
        return True


def discover_devices(
    config: VictronSource,
    *,
    client_factory: Callable[[Any], Any] | None = None,
    timeout: float = DISCOVERY_TIMEOUT,
    settle: float = DISCOVERY_SETTLE,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Connect, subscribe read-only topics and return the discovered devices.

    The function always returns a dictionary with ``ok``, ``portal_id``,
    ``devices`` and ``error``.  It never raises so the API can show a clear
    message for a wrong host or a disabled MQTT service.
    """

    collector = DiscoveryCollector()
    client: Any = None
    loop_started = False
    last_message = [time.monotonic()]
    last_keepalive = [0.0]
    lock = threading.Lock()
    subscribed_specific = [False]

    def subscribe_specific(portal: str) -> None:
        if subscribed_specific[0] or client is None:
            return
        subscribed_specific[0] = True
        for topic in (
            f"N/{portal}/solarcharger/+/#",
            f"N/{portal}/pvinverter/+/#",
        ):
            try:
                client.subscribe(topic)
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Victron-Subscribe %s fehlgeschlagen: %s", topic, exc)

    def on_connect(*args: Any) -> None:
        reason = args[3] if len(args) > 3 else 0
        if not _reason_ok(reason):
            return
        for topic in (
            system_serial_topic(),
            discovery_topic(SOLARCHARGER),
            discovery_topic(PVINVERTER),
        ):
            try:
                client.subscribe(topic)
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Victron-Subscribe %s fehlgeschlagen: %s", topic, exc)
        if collector.portal_id:
            subscribe_specific(collector.portal_id)

    def on_message(_client: Any, _userdata: Any, message: Any) -> None:
        with lock:
            found = collector.handle(
                getattr(message, "topic", ""), getattr(message, "payload", b"")
            )
            last_message[0] = time.monotonic()
        if found:
            subscribe_specific(str(collector.portal_id))
        elif collector.portal_id and not subscribed_specific[0]:
            subscribe_specific(str(collector.portal_id))

    try:
        client = _make_client(config, client_factory)
        if hasattr(client, "on_connect"):
            client.on_connect = on_connect
        if hasattr(client, "on_message"):
            client.on_message = on_message
        if hasattr(client, "connect_async"):
            client.connect_async(config.host, int(config.port or DEFAULT_PORT), keepalive=60)
        else:
            client.connect(config.host, int(config.port or DEFAULT_PORT), keepalive=60)
        if hasattr(client, "loop_start"):
            client.loop_start()
            loop_started = True
    except Exception as exc:  # noqa: BLE001 - wrong host, missing dependency, ...
        if client is not None and loop_started:
            _stop_client(client, loop_started)
        return {
            "ok": False,
            "portal_id": None,
            "devices": [],
            "error": f"Verbindung zum Venus-OS-MQTT-Broker fehlgeschlagen: {exc}",
        }

    deadline = time.monotonic() + max(0.5, float(timeout))
    while time.monotonic() < deadline:
        with lock:
            has_devices = bool(collector.devices)
            last = last_message[0]
            portal = collector.portal_id
            now = time.monotonic()
            keepalive_due = bool(portal) and (now - last_keepalive[0]) >= 2.0
        if keepalive_due:
            try:
                client.publish(keepalive_topic(str(portal)), payload="", qos=0, retain=False)
                last_keepalive[0] = now
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Victron-Keepalive während Discovery fehlgeschlagen: %s", exc)
        # Give the broker a moment to deliver all retained messages after
        # the first device arrived, then return early instead of waiting the
        # full ten seconds.
        if portal and has_devices and (time.monotonic() - last) >= settle:
            break
        sleep(0.05)

    if client is not None:
        _stop_client(client, loop_started)

    if collector.portal_id is None:
        return collector.result(
            ok=False,
            error=(
                "Kein Venus-OS-System gefunden. Prüfe die Adresse und schalte im "
                "Cerbo GX unter Einstellungen → Dienste → „MQTT on LAN“ ein."
            ),
        )
    result = collector.result(ok=True)
    remember_devices(config, result)
    return result


def _stop_client(client: Any, loop_started: bool) -> None:
    try:
        if loop_started and hasattr(client, "loop_stop"):
            client.loop_stop()
    except Exception:  # noqa: BLE001
        pass
    try:
        if hasattr(client, "disconnect"):
            client.disconnect()
    except Exception:  # noqa: BLE001
        pass


# ----------------------------------------------------------------------
# reader / buffer
# ----------------------------------------------------------------------
class VictronReader:
    """Background reader that buffers values and aggregates 15-min means.

    The class is also usable without its background thread (tests and the
    discovery endpoint): call :meth:`configure`, then feed
    :meth:`handle_message` and call :meth:`tick` for keep-alives.
    """

    def __init__(
        self,
        *,
        client_factory: Callable[[Any], Any] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._client_factory = client_factory
        self._clock = clock or time.monotonic
        self._lock = threading.RLock()
        self._config: VictronSource | None = None
        self._tz = ZoneInfo("UTC")
        self._client: Any = None
        self._connected = False
        self._portal_id: str | None = None
        self._devices: dict[tuple[str, int], _Device] = {}
        self._samples: dict[str, deque[tuple[datetime, float]]] = {}
        self._latest: dict[str, float] = {}
        self._last_keepalive = -KEEPALIVE_INTERVAL
        self._last_error: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._subscribed: set[str] = set()
        self._started_at: datetime | None = None

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    @property
    def portal_id(self) -> str | None:
        with self._lock:
            return self._portal_id

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._connected

    @property
    def last_error(self) -> str | None:
        with self._lock:
            return self._last_error

    def configured(self) -> bool:
        with self._lock:
            return bool(self._config and self._config.configured)

    def configure(self, site: Site | None) -> None:
        with self._lock:
            if site is None:
                self._config = None
                return
            new_config = site.sources.victron.model_copy(deep=True)
            old_config = self._config
            if old_config is not None and (
                old_config.host != new_config.host
                or old_config.port != new_config.port
                or old_config.username != new_config.username
                or old_config.tls != new_config.tls
            ):
                # A different broker means different devices and values.
                self._devices.clear()
                self._samples.clear()
                self._latest.clear()
                self._portal_id = None
            self._config = new_config
            try:
                self._tz = ZoneInfo(site.timezone)
            except (ZoneInfoNotFoundError, ValueError):
                self._tz = ZoneInfo("UTC")

    def start(self, site: Site | None = None) -> bool:
        """Start the background reader if Victron is enabled."""

        if site is not None:
            self.configure(site)
        self.stop()
        with self._lock:
            config = self._config
        if config is None or not config.configured:
            return False
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            args=(config,),
            name="solarsicht-victron",
            daemon=True,
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=3.0)
        with self._lock:
            client = self._client
            self._client = None
            self._connected = False
            self._subscribed.clear()
        if client is not None:
            _stop_client(client, True)

    def restart(self, site: Site | None) -> bool:
        self.stop()
        if site is not None:
            self.configure(site)
        with self._lock:
            config = self._config
        if config is None or not config.configured:
            return False
        return self.start()

    def _run(self, config: VictronSource) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            client: Any = None
            loop_started = False
            try:
                client = _make_client(config, self._client_factory)
                self._attach(client)
                with self._lock:
                    self._client = client
                    self._started_at = datetime.now(timezone.utc)
                if hasattr(client, "connect_async"):
                    client.connect_async(
                        config.host, int(config.port or DEFAULT_PORT), keepalive=60
                    )
                else:
                    client.connect(
                        config.host, int(config.port or DEFAULT_PORT), keepalive=60
                    )
                if hasattr(client, "loop_start"):
                    client.loop_start()
                    loop_started = True

                # Wait for the connection callback (max. 15 s) before the
                # loop below starts monitoring the keep-alive.
                deadline = self._clock() + 15.0
                while (
                    not self._stop.is_set()
                    and not self.connected
                    and self._clock() < deadline
                ):
                    self._stop.wait(0.2)
                if not self.connected:
                    raise RuntimeError("Keine Verbindung zum MQTT-Broker")

                backoff = 1.0
                while not self._stop.is_set() and self.connected:
                    self.tick()
                    self._stop.wait(1.0)
            except Exception as exc:  # noqa: BLE001 - must never crash the app
                with self._lock:
                    self._last_error = str(exc)
                LOGGER.warning("Victron-Verbindung fehlgeschlagen: %s", exc)
            finally:
                with self._lock:
                    self._client = None
                    self._connected = False
                    self._subscribed.clear()
                if client is not None:
                    _stop_client(client, loop_started)
            if self._stop.is_set():
                break
            self._stop.wait(backoff)
            backoff = min(backoff * 2.0, RECONNECT_MAX_SECONDS)
        with self._lock:
            self._connected = False

    def _attach(self, client: Any) -> None:
        try:
            client.on_connect = self._on_connect
            client.on_message = self._on_message
            client.on_disconnect = self._on_disconnect
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Victron-Callbacks konnten nicht gesetzt werden: %s", exc)

    # ------------------------------------------------------------------
    # MQTT callbacks
    # ------------------------------------------------------------------
    def _on_connect(self, *args: Any) -> None:
        reason = args[3] if len(args) > 3 else 0
        if not _reason_ok(reason):
            LOGGER.warning("Victron-MQTT-Verbindung abgelehnt: %s", reason)
            return
        with self._lock:
            self._connected = True
            self._last_keepalive = -KEEPALIVE_INTERVAL
            self._subscribed.clear()
        self._subscribe_all()

    def _on_disconnect(self, *args: Any) -> None:
        with self._lock:
            self._connected = False

    def _on_message(self, _client: Any, _userdata: Any, message: Any) -> None:
        self.handle_message(
            getattr(message, "topic", ""), getattr(message, "payload", b"")
        )

    def _subscribe_all(self) -> None:
        client = self._client
        if client is None:
            return
        topics = [
            system_serial_topic(),
            discovery_topic(SOLARCHARGER),
            discovery_topic(PVINVERTER),
        ]
        with self._lock:
            portal = self._portal_id
        if portal:
            topics.extend(
                [f"N/{portal}/solarcharger/+/#", f"N/{portal}/pvinverter/+/#"]
            )
        for topic in topics:
            with self._lock:
                if topic in self._subscribed:
                    continue
            try:
                client.subscribe(topic)
                with self._lock:
                    self._subscribed.add(topic)
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Victron-Subscribe %s fehlgeschlagen: %s", topic, exc)

    # ------------------------------------------------------------------
    # message parsing / aggregation
    # ------------------------------------------------------------------
    def _key(self, kind: str, instance: int, path: str) -> str:
        return f"{kind}:{instance}:{path}"

    @staticmethod
    def _normalize_ref(ref: Any) -> VictronRef | None:
        if ref is None:
            return None
        if isinstance(ref, VictronRef):
            return ref
        if isinstance(ref, dict):
            try:
                return VictronRef.model_validate(ref)
            except Exception:  # noqa: BLE001
                return None
        return None

    def _device(self, kind: str, instance: int) -> _Device:
        key = (kind, instance)
        if key not in self._devices:
            self._devices[key] = _Device(type=kind, instance=instance)
        return self._devices[key]

    def _append(
        self,
        kind: str,
        instance: int,
        path: str,
        value: float,
        received_at: datetime,
    ) -> None:
        key = self._key(kind, instance, path)
        bucket = self._samples.setdefault(key, deque())
        bucket.append((received_at, float(value)))
        self._latest[key] = float(value)
        cutoff = received_at - SAMPLE_RETENTION
        while bucket and bucket[0][0] < cutoff:
            bucket.popleft()

    def handle_message(
        self,
        topic: Any,
        payload: Any,
        received_at: datetime | None = None,
    ) -> None:
        """Process one MQTT message (public for tests and discovery reuse)."""

        parsed = split_topic(topic)
        if parsed is None:
            return
        portal, category, instance, path = parsed
        now = received_at or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        if category == "system" and instance == 0 and path == "Serial":
            with self._lock:
                if self._portal_id is None:
                    self._portal_id = portal
                    self._last_keepalive = -KEEPALIVE_INTERVAL
            self._subscribe_all()
            return

        if category not in (SOLARCHARGER, PVINVERTER):
            return
        with self._lock:
            if self._portal_id is not None and portal != self._portal_id:
                return
            device = self._device(category, instance)
            if path in PRODUCT_PATHS:
                text = payload_text(payload)
                if path == "ProductName":
                    device.product_name = text
                elif path == "CustomName":
                    device.custom_name = text
                else:
                    device.serial = text
            elif path == "NrOfTrackers":
                number = payload_number(payload)
                if number is not None:
                    device.nr_of_trackers = int(number)
            tracker = tracker_from_path(path)
            if tracker is not None:
                device.trackers.add(tracker)

            number = payload_number(payload)
            if number is not None:
                self._append(category, instance, path, number, now)
                # Derive the tracker power when only voltage and current are
                # available.  The derived value is stored under a synthetic
                # path so the regular power series code can use it.
                if tracker is not None and path.endswith("/V"):
                    current = self._latest.get(
                        self._key(category, instance, f"Pv/{tracker}/I")
                    )
                    if current is not None:
                        self._append(
                            category,
                            instance,
                            f"Pv/{tracker}/_power",
                            number * current,
                            now,
                        )
                elif tracker is not None and path.endswith("/I"):
                    voltage = self._latest.get(
                        self._key(category, instance, f"Pv/{tracker}/V")
                    )
                    if voltage is not None:
                        self._append(
                            category,
                            instance,
                            f"Pv/{tracker}/_power",
                            voltage * number,
                            now,
                        )
            self._prune(now)

    def _prune(self, now: datetime) -> None:
        cutoff = now - SAMPLE_RETENTION
        for key in list(self._samples):
            bucket = self._samples[key]
            while bucket and bucket[0][0] < cutoff:
                bucket.popleft()
            if not bucket:
                self._samples.pop(key, None)

    def tick(self, now: float | None = None) -> bool:
        """Publish the Venus OS keep-alive when 30 s have elapsed."""

        current = self._clock() if now is None else float(now)
        with self._lock:
            client = self._client
            portal = self._portal_id
            connected = self._connected
            if (
                client is None
                or not connected
                or not portal
                or current - self._last_keepalive < KEEPALIVE_INTERVAL
            ):
                return False
            self._last_keepalive = current
        try:
            client.publish(keepalive_topic(portal), payload="", qos=0, retain=False)
            return True
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Victron-Keepalive fehlgeschlagen: %s", exc)
            return False

    # ------------------------------------------------------------------
    # read access
    # ------------------------------------------------------------------
    def devices(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                device.as_dict()
                for _key, device in sorted(
                    self._devices.items(), key=lambda item: (item[0][0], item[0][1])
                )
            ]

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "configured": bool(self._config and self._config.configured),
                "connected": self._connected,
                "portal_id": self._portal_id,
                "devices": self.devices(),
                "last_error": self._last_error,
            }

    def _ref_key(self, ref: VictronRef) -> str | None:
        kind = ref.type
        instance = int(ref.instance)
        if kind == SOLARCHARGER:
            if ref.tracker is not None:
                return self._key(kind, instance, f"Pv/{ref.tracker}/P")
            return self._key(kind, instance, POWER_PATHS[kind])
        if kind == PVINVERTER:
            return self._key(kind, instance, POWER_PATHS[kind])
        return None

    def _series_from_key(self, key: str) -> pd.Series:
        with self._lock:
            bucket = list(self._samples.get(key, ()))
        if not bucket:
            return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
        index = pd.DatetimeIndex([item[0] for item in bucket], name="timestamp")
        series = pd.Series([item[1] for item in bucket], index=index, dtype=float)
        series = series[~series.index.duplicated(keep="last")].sort_index()
        return series.resample("15min").mean().dropna()

    def _tracker_series(self, instance: int, tracker: int) -> pd.Series:
        primary = self._series_from_key(
            self._key(SOLARCHARGER, instance, f"Pv/{tracker}/P")
        )
        if len(primary):
            return primary
        return self._series_from_key(
            self._key(SOLARCHARGER, instance, f"Pv/{tracker}/_power")
        )

    def _solarcharger_total_series(self, instance: int) -> pd.Series:
        primary = self._series_from_key(
            self._key(SOLARCHARGER, instance, POWER_PATHS[SOLARCHARGER])
        )
        if len(primary):
            return primary
        with self._lock:
            device = self._devices.get((SOLARCHARGER, instance))
            trackers = sorted(device.trackers) if device else []
        series = [
            self._tracker_series(instance, tracker)
            for tracker in trackers
        ]
        series = [item for item in series if len(item)]
        if not series:
            return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
        return sum(series[1:], series[0])

    def power_series(self, ref: Any, *, hours: int = 36) -> pd.Series | None:
        parsed = self._normalize_ref(ref)
        if parsed is None:
            return None
        if parsed.type == SOLARCHARGER and parsed.tracker is not None:
            series = self._tracker_series(parsed.instance, int(parsed.tracker))
        elif parsed.type == SOLARCHARGER:
            series = self._solarcharger_total_series(parsed.instance)
        else:
            series = self._series_from_key(self._ref_key(parsed) or "")
        if not len(series):
            return None
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, int(hours)))
        series = series[series.index >= cutoff]
        return series if len(series) else None

    def latest_power(self, ref: Any) -> float | None:
        parsed = self._normalize_ref(ref)
        if parsed is None:
            return None
        if parsed.type == SOLARCHARGER and parsed.tracker is not None:
            with self._lock:
                value = self._latest.get(
                    self._key(SOLARCHARGER, parsed.instance, f"Pv/{parsed.tracker}/P")
                )
                if value is None:
                    value = self._latest.get(
                        self._key(
                            SOLARCHARGER,
                            parsed.instance,
                            f"Pv/{parsed.tracker}/_power",
                        )
                    )
                return value
        key = self._ref_key(parsed)
        with self._lock:
            return self._latest.get(key or "")

    def _daily_samples(
        self, kind: str, instance: int, path: str, day: date
    ) -> list[tuple[datetime, float]]:
        key = self._key(kind, instance, path)
        with self._lock:
            bucket = list(self._samples.get(key, ()))
        result = []
        for timestamp, value in bucket:
            try:
                local = timestamp.astimezone(self._tz)
            except (TypeError, ValueError, OverflowError):
                continue
            if local.date() == day:
                result.append((timestamp, value))
        return result

    def daily_energy(self, ref: Any, day: date | str) -> float | None:
        """Daily energy of one device in kWh.

        A solar charger reports ``History/Daily/0/Yield`` directly.  A PV
        inverter's ``Ac/Energy/Forward`` is a cumulative counter, so the
        difference between the last and first value of the day is used.
        """

        parsed = self._normalize_ref(ref)
        if parsed is None:
            return None
        try:
            day_value = date.fromisoformat(str(day)[:10])
        except ValueError:
            return None
        samples = self._daily_samples(
            parsed.type, parsed.instance, DAILY_PATHS[parsed.type], day_value
        )
        if not samples:
            return None
        values = [value for _timestamp, value in samples]
        if parsed.type == SOLARCHARGER:
            result = max(values)
        else:
            # Cumulative counter: use the last value of the day; if it
            # decreased, the device was reset, so fall back to the maximum.
            first = values[0]
            last = values[-1]
            result = last - first if last >= first else max(values)
        if result < 0:
            return None
        return round(float(result), 4)

    def actual_mppt_power(
        self, site: Site, *, hours: int = 36
    ) -> dict[str, pd.Series] | None:
        """15-minute mean power per MPPT configured with a Victron reference."""

        result: dict[str, pd.Series] = {}
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                # The inverter-level reference is deliberately not reused for
                # its MPPTs: a solar charger's total power is not the power of
                # one tracker, and reusing it would distort the snow hint.
                ref = mppt.victron_ref
                if ref is None:
                    continue
                series = self.power_series(ref, hours=hours)
                if series is not None and len(series):
                    result[mppt.id] = series
        return result or None

    def actual_inverter_power(self, site: Site, *, hours: int = 36) -> dict[str, pd.Series]:
        result: dict[str, pd.Series] = {}
        for inverter in site.inverters:
            if inverter.victron_ref is None:
                continue
            series = self.power_series(inverter.victron_ref, hours=hours)
            if series is not None and len(series):
                result[inverter.id] = series
        return result

    def collect_actuals(self, storage: Any, site: Site, *, now: datetime | None = None) -> int:
        """Store the daily Victron yield for all referenced inverters."""

        current = now or datetime.now(self._tz)
        today = current.astimezone(self._tz).date()
        stored = 0
        for offset in range(ACTUAL_DAYS):
            day = today - timedelta(days=offset)
            for inverter in site.inverters:
                if inverter.victron_ref is None:
                    continue
                value = self.daily_energy(inverter.victron_ref, day)
                if value is None:
                    continue
                storage.set_actual(day, inverter.id, value)
                stored += 1
        return stored

    def mppt_refs(self, site: Site) -> dict[str, VictronRef]:
        refs: dict[str, VictronRef] = {}
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                if mppt.victron_ref is not None:
                    refs[mppt.id] = mppt.victron_ref
        return refs


__all__ = [
    "VictronReader",
    "VictronSource",
    "VictronRef",
    "DiscoveryCollector",
    "discover_devices",
    "payload_number",
    "payload_text",
    "split_topic",
    "keepalive_topic",
    "cached_devices",
    "remember_devices",
]

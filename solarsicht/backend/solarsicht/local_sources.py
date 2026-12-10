"""Wechselrichter direkt im Heimnetz auslesen – ohne Home Assistant, nur lesend.

* **Fronius**: offene „Solar API“ (HTTP, ohne Passwort),
  ``/solar_api/v1/GetPowerFlowRealtimeData.fcgi``.
* **Deye (3-phasige Hybrid-Geräte SG0xLP3/HP3)** über den Solarman-WLAN-Stick:
  Protokoll „Solarman V5“ auf TCP-Port 8899, darin Modbus-RTU-Lesebefehle
  (Funktion 0x03).  Registerbelegung wie im eigenen ESP32-Regler bestätigt:
  PV1–4 = 672–675 (W), SOC = 588 (%), Akku = 590 (W, Vorzeichen),
  Netz = 625 (W, Vorzeichen), Last = 653 (W), PV heute = 529 (0,1 kWh).

* **SMA** (Sunny Tripower/Boy, Sunny Island/Boy Storage) über **Modbus TCP**
  (Port 502, Unit-ID 3).  Modbus muss am Gerät eingeschaltet sein
  (Sunny Portal/Webinterface → Geräteparameter → „Modbus TCP-Server“).
* **Huawei SUN2000** über **Modbus TCP** am SDongle (Port 502, Unit-ID 1)
  oder am internen WLAN des Wechselrichters (Port 6607, Unit-ID 0).  Im
  FusionSolar-Inbetriebnahme-Menü muss „Modbus TCP“ freigegeben sein.

Es werden ausschließlich Lesebefehle gesendet.  ``LocalSourcePoller`` fragt
alle konfigurierten Geräte einmal pro Minute ab, hält die Messwerte 36 h im
Speicher (Ist-Leistung je MPPT/Wechselrichter) und speichert den Tagesertrag.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import socket
import struct
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime, timedelta
from typing import Any, Callable

import pandas as pd

from .config_model import LocalInverterSource, Site

LOGGER = logging.getLogger(__name__)

POLL_SECONDS = 60.0
KEEP_HOURS = 36
SOLARMAN_PORT = 8899
TIMEOUT_S = 6.0

# Deye 3-phasig (P3-Protokoll): (Startregister, Anzahl)
DEYE_BLOCKS = ((529, 1), (588, 3), (625, 1), (653, 1), (672, 4))


class LocalSourceError(RuntimeError):
    """Gerät nicht erreichbar oder Antwort unbrauchbar (Text für die Oberfläche)."""


# --------------------------------------------------------------------------
# Modbus RTU + Solarman V5
# --------------------------------------------------------------------------

def modbus_crc(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def modbus_read_request(slave: int, start: int, count: int) -> bytes:
    body = struct.pack(">BBHH", slave, 0x03, start, count)
    return body + struct.pack("<H", modbus_crc(body))


def parse_modbus_read_response(frame: bytes, slave: int, count: int) -> list[int]:
    if len(frame) < 5:
        raise LocalSourceError("Antwort vom Wechselrichter zu kurz.")
    if modbus_crc(frame[:-2]) != struct.unpack("<H", frame[-2:])[0]:
        raise LocalSourceError("Prüfsumme der Modbus-Antwort falsch.")
    if frame[1] & 0x80:
        raise LocalSourceError(f"Wechselrichter meldet Modbus-Fehler {frame[2]}.")
    if frame[0] != slave or frame[1] != 0x03 or frame[2] != 2 * count:
        raise LocalSourceError("Unerwartete Modbus-Antwort (Adresse/Länge).")
    return list(struct.unpack(f">{count}H", frame[3:3 + 2 * count]))


def v5_request(serial: int, modbus_frame: bytes, sequence: int = 1) -> bytes:
    payload = struct.pack("<BHIII", 0x02, 0x0000, 0, 0, 0) + modbus_frame
    header = struct.pack("<BHHHI", 0xA5, len(payload), 0x4510, sequence & 0xFFFF, serial)
    checksum = sum(header[1:] + payload) & 0xFF
    return header + payload + bytes([checksum, 0x15])


def v5_unwrap(frame: bytes) -> bytes:
    """Modbus-Teil aus einer Solarman-V5-Antwort holen."""

    if len(frame) < 29 or frame[0] != 0xA5 or frame[-1] != 0x15:
        raise LocalSourceError(
            "Keine gültige Solarman-Antwort – stimmt die Seriennummer des Sticks?"
        )
    if sum(frame[1:-2]) & 0xFF != frame[-2]:
        raise LocalSourceError("Prüfsumme der Solarman-Antwort falsch.")
    control = struct.unpack("<H", frame[3:5])[0]
    if control != 0x1510:
        raise LocalSourceError("Solarman-Stick hat keine Datenantwort geschickt.")
    return frame[25:-2]


def _recv_frame(sock: socket.socket) -> bytes:
    head = b""
    while len(head) < 3:
        chunk = sock.recv(3 - len(head))
        if not chunk:
            raise LocalSourceError("Verbindung vom Solarman-Stick getrennt.")
        head += chunk
    length = struct.unpack("<H", head[1:3])[0]
    rest = b""
    need = length + 10  # restlicher Kopf (8) + Nutzdaten + Prüfsumme/Ende (2)
    while len(rest) < need:
        chunk = sock.recv(need - len(rest))
        if not chunk:
            raise LocalSourceError("Antwort vom Solarman-Stick unvollständig.")
        rest += chunk
    return head + rest


def solarman_read_blocks(
    host: str,
    serial: int,
    blocks: tuple[tuple[int, int], ...],
    *,
    port: int = SOLARMAN_PORT,
    slave: int = 1,
    timeout: float = TIMEOUT_S,
    connect: Callable[..., socket.socket] = socket.create_connection,
) -> dict[int, int]:
    """Holding-Register blockweise lesen -> {Register: Rohwert (uint16)}."""

    values: dict[int, int] = {}
    try:
        with connect((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            for index, (start, count) in enumerate(blocks, start=1):
                sock.sendall(v5_request(serial, modbus_read_request(slave, start, count), index))
                registers = parse_modbus_read_response(
                    v5_unwrap(_recv_frame(sock)), slave, count
                )
                for offset, raw in enumerate(registers):
                    values[start + offset] = raw
    except (OSError, socket.timeout) as exc:
        raise LocalSourceError(
            f"Solarman-Stick {host}:{port} nicht erreichbar ({exc.__class__.__name__})."
        ) from exc
    return values


def _signed(raw: int) -> int:
    return raw - 0x10000 if raw >= 0x8000 else raw


def decode_deye_three_phase(registers: dict[int, int]) -> dict[str, Any]:
    pv = [float(registers.get(672 + index, 0)) for index in range(4)]
    return {
        "pv_inputs_w": pv,
        "pv_power_w": sum(pv),
        "today_kwh": registers.get(529, 0) / 10.0,
        "battery_soc_pct": float(registers[588]) if 588 in registers else None,
        "battery_power_w": float(_signed(registers[590])) if 590 in registers else None,
        "grid_power_w": float(_signed(registers[625])) if 625 in registers else None,
        "load_power_w": float(registers[653]) if 653 in registers else None,
    }


# --------------------------------------------------------------------------
# Fronius Solar API
# --------------------------------------------------------------------------

def _fetch_json(url: str, timeout: float = TIMEOUT_S) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - Heimnetz-Adresse des Nutzers
            return json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise LocalSourceError(
            f"Fronius unter {url.split('/solar_api')[0]} nicht erreichbar ({exc.__class__.__name__})."
        ) from exc


def decode_fronius_powerflow(data: dict[str, Any]) -> dict[str, Any]:
    try:
        site = data["Body"]["Data"]["Site"]
    except (KeyError, TypeError) as exc:
        raise LocalSourceError("Unerwartete Antwort der Fronius Solar API.") from exc

    def num(value: Any) -> float | None:
        try:
            return None if value is None else float(value)
        except (TypeError, ValueError):
            return None

    pv = num(site.get("P_PV")) or 0.0  # nachts null
    load = num(site.get("P_Load"))
    e_day = num(site.get("E_Day"))
    soc = None
    for inverter in (data["Body"]["Data"].get("Inverters") or {}).values():
        soc = num(inverter.get("SOC")) if soc is None else soc
    return {
        "pv_inputs_w": [],
        "pv_power_w": max(0.0, pv),
        # Gen24 liefert E_Day nicht – dann rechnet der Poller aus der Leistung.
        "today_kwh": None if e_day is None else e_day / 1000.0,
        "battery_soc_pct": soc,
        "battery_power_w": num(site.get("P_Akku")),
        "grid_power_w": num(site.get("P_Grid")),
        "load_power_w": None if load is None else abs(load),
    }


# --------------------------------------------------------------------------
# Modbus TCP (SMA, Huawei) – nur Funktion 0x03/0x04 (lesen)
# --------------------------------------------------------------------------

MODBUS_TCP_PORT = 502


def modbus_tcp_request(transaction: int, unit: int, function: int, start: int, count: int) -> bytes:
    pdu = struct.pack(">BHH", function, start, count)
    return struct.pack(">HHHB", transaction & 0xFFFF, 0, len(pdu) + 1, unit) + pdu


def parse_modbus_tcp_response(frame: bytes, transaction: int, function: int, count: int) -> list[int]:
    if len(frame) < 9:
        raise LocalSourceError("Antwort vom Wechselrichter zu kurz (Modbus TCP).")
    tid, protocol, _length, _unit = struct.unpack(">HHHB", frame[:7])
    if protocol != 0 or tid != (transaction & 0xFFFF):
        raise LocalSourceError("Unerwartete Modbus-Antwort (falsche Kennung).")
    code = frame[7]
    if code == (function | 0x80):
        raise LocalSourceError(
            f"Wechselrichter lehnt die Abfrage ab (Modbus-Fehler {frame[8]}). "
            "Unit-ID prüfen und ob Modbus TCP am Gerät freigegeben ist."
        )
    if code != function or frame[8] != count * 2 or len(frame) < 9 + count * 2:
        raise LocalSourceError("Unvollständige Modbus-Antwort.")
    return list(struct.unpack(f">{count}H", frame[9 : 9 + count * 2]))


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise LocalSourceError("Verbindung vom Wechselrichter getrennt.")
        data += chunk
    return data


def modbus_tcp_read_blocks(
    host: str,
    blocks: tuple[tuple[int, int], ...],
    *,
    port: int = MODBUS_TCP_PORT,
    unit: int = 1,
    function: int = 0x03,
    connect_delay_s: float = 0.0,
    pause_s: float = 0.0,
    optional: tuple[int, ...] = (),
) -> dict[int, int]:
    """Liest Registerblöcke ``(start, anzahl)``.  Blöcke in ``optional`` dürfen
    fehlen (z. B. Akku-Register bei Geräten ohne Akku)."""

    registers: dict[int, int] = {}
    try:
        with socket.create_connection((host, port), timeout=TIMEOUT_S) as sock:
            sock.settimeout(TIMEOUT_S)
            if connect_delay_s:
                time.sleep(connect_delay_s)  # Huawei-Dongle braucht nach dem Verbinden kurz
            for index, (start, count) in enumerate(blocks, start=1):
                sock.sendall(modbus_tcp_request(index, unit, function, start, count))
                header = _recv_exact(sock, 7)
                length = struct.unpack(">H", header[4:6])[0]
                frame = header + _recv_exact(sock, max(0, length - 1))
                try:
                    values = parse_modbus_tcp_response(frame, index, function, count)
                except LocalSourceError:
                    if start in optional:
                        continue
                    raise
                for offset, value in enumerate(values):
                    registers[start + offset] = value
                if pause_s:
                    time.sleep(pause_s)
    except LocalSourceError:
        raise
    except OSError as exc:
        raise LocalSourceError(
            f"Wechselrichter unter {host}:{port} nicht erreichbar ({exc.__class__.__name__}). "
            "IP-Adresse prüfen und ob Modbus TCP eingeschaltet ist."
        ) from exc
    return registers


def _u32(registers: dict[int, int], address: int) -> int | None:
    if address not in registers or address + 1 not in registers:
        return None
    return (registers[address] << 16) | registers[address + 1]


def _s32(registers: dict[int, int], address: int) -> int | None:
    value = _u32(registers, address)
    if value is None:
        return None
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


# SMA: Unit-ID 3, 32-Bit-Werte; NaN = 0x80000000 (S32) bzw. 0xFFFFFFFF (U32).
SMA_BLOCKS = ((30529, 2), (30535, 2), (30773, 4), (30845, 2), (30865, 4), (30961, 2))
SMA_OPTIONAL = (30845, 30865, 30961)


def decode_sma(registers: dict[int, int]) -> dict[str, Any]:
    def s32(address: int) -> float | None:
        value = _s32(registers, address)
        return None if value is None or value == -0x8000_0000 else float(value)

    def u32(address: int) -> float | None:
        value = _u32(registers, address)
        return None if value is None or value in (0xFFFF_FFFF, 0x8000_0000) else float(value)

    pv_a = s32(30773)
    pv_b = s32(30961)
    inputs = [max(0.0, value) for value in (pv_a, pv_b) if value is not None]
    ac = s32(30775)
    drawn = u32(30865)
    fed = u32(30867)
    grid = None if drawn is None and fed is None else (drawn or 0.0) - (fed or 0.0)
    today = u32(30535)
    pv_total = sum(inputs) if inputs else max(0.0, ac or 0.0)
    return {
        "pv_inputs_w": inputs,
        "pv_power_w": pv_total,
        "today_kwh": None if today is None else today / 1000.0,
        "battery_soc_pct": u32(30845),
        "battery_power_w": None,
        # Vorzeichen wie bei Deye/Fronius: + = Bezug aus dem Netz.
        "grid_power_w": grid,
        "load_power_w": None,
    }


# Huawei SUN2000: Unit-ID 1 (SDongle) bzw. 0 (internes WLAN).
HUAWEI_BLOCKS = ((32016, 8), (32064, 2), (32114, 2), (37113, 2), (37760, 1), (37765, 2))
HUAWEI_OPTIONAL = (37113, 37760, 37765)


def decode_huawei(registers: dict[int, int]) -> dict[str, Any]:
    inputs: list[float] = []
    for index in range(4):
        volt_raw = registers.get(32016 + index * 2)
        amp_raw = registers.get(32017 + index * 2)
        if volt_raw is None or amp_raw is None:
            continue
        volts = _signed(volt_raw) / 10.0
        amps = _signed(amp_raw) / 100.0
        inputs.append(max(0.0, volts * amps))
    dc = _s32(registers, 32064)
    today = _u32(registers, 32114)
    meter = _s32(registers, 37113)
    soc = registers.get(37760)
    battery = _s32(registers, 37765)
    while inputs and inputs[-1] == 0.0 and len(inputs) > 2:
        inputs.pop()  # nicht vorhandene Eingänge (PV3/PV4) weglassen
    return {
        "pv_inputs_w": inputs,
        "pv_power_w": max(0.0, float(dc)) if dc is not None else sum(inputs),
        "today_kwh": None if today is None else today / 100.0,
        "battery_soc_pct": None if soc is None else soc / 10.0,
        # Huawei: + = Akku lädt; hier wie Deye: + = Entladen.
        "battery_power_w": None if battery is None else float(-battery),
        # Huawei-Zähler: + = Einspeisung; hier: + = Bezug.
        "grid_power_w": None if meter is None else float(-meter),
        "load_power_w": None,
    }


# --------------------------------------------------------------------------
# Gemeinsamer Einstieg
# --------------------------------------------------------------------------

def read_source(source: LocalInverterSource) -> dict[str, Any]:
    """Einmal lesen; wirft ``LocalSourceError`` mit verständlichem Text."""

    if source.kind == "fronius":
        port = f":{source.port}" if source.port else ""
        data = _fetch_json(
            f"http://{source.host}{port}/solar_api/v1/GetPowerFlowRealtimeData.fcgi"
        )
        return decode_fronius_powerflow(data)
    if source.kind == "deye_solarman":
        if not source.logger_serial:
            raise LocalSourceError("Seriennummer des Solarman-Sticks fehlt (steht auf dem Stick).")
        registers = solarman_read_blocks(
            source.host,
            int(source.logger_serial),
            DEYE_BLOCKS,
            port=source.port or SOLARMAN_PORT,
            slave=source.modbus_slave,
        )
        return decode_deye_three_phase(registers)
    if source.kind == "sma_modbus":
        registers = modbus_tcp_read_blocks(
            source.host,
            SMA_BLOCKS,
            port=source.port or MODBUS_TCP_PORT,
            unit=source.modbus_slave if source.modbus_slave not in (None, 1) else 3,
            function=0x03,
            optional=SMA_OPTIONAL,
        )
        return decode_sma(registers)
    if source.kind == "huawei_modbus":
        port = source.port or MODBUS_TCP_PORT
        registers = modbus_tcp_read_blocks(
            source.host,
            HUAWEI_BLOCKS,
            port=port,
            unit=source.modbus_slave if source.modbus_slave is not None else (0 if port == 6607 else 1),
            function=0x03,
            connect_delay_s=1.0,
            pause_s=0.1,
            optional=HUAWEI_OPTIONAL,
        )
        return decode_huawei(registers)
    raise LocalSourceError(f"Unbekannte Quelle {source.kind!r}.")


class LocalSourcePoller:
    """Fragt alle direkt angebundenen Wechselrichter regelmäßig ab."""

    def __init__(
        self,
        reader: Callable[[LocalInverterSource], dict[str, Any]] = read_source,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._reader = reader
        self._clock = clock or (lambda: datetime.now().astimezone())
        self._lock = threading.Lock()
        self._samples: dict[str, deque[tuple[datetime, dict[str, Any]]]] = {}
        self._errors: dict[str, str] = {}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._site_getter: Callable[[], Site] | None = None
        self._storage: Any = None

    # -- Lebenszyklus -----------------------------------------------------
    def start(self, site_getter: Callable[[], Site], storage: Any) -> None:
        self._site_getter = site_getter
        self._storage = storage
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="local-sources", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                if self._site_getter is not None:
                    self.poll_once(self._site_getter(), self._storage)
            except Exception:  # noqa: BLE001 - der Hintergrunddienst darf nie sterben
                LOGGER.exception("Direktes Auslesen fehlgeschlagen")
            self._stop.wait(POLL_SECONDS)

    # -- Abfrage ------------------------------------------------------------
    @staticmethod
    def configured(site: Site) -> bool:
        return any(inverter.local_source is not None for inverter in site.inverters)

    def poll_once(self, site: Site, storage: Any = None) -> int:
        now = self._clock()
        read = 0
        for inverter in site.inverters:
            source = inverter.local_source
            if source is None:
                continue
            try:
                values = self._reader(source)
            except LocalSourceError as exc:
                with self._lock:
                    self._errors[inverter.id] = str(exc)
                continue
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._errors[inverter.id] = f"Lesefehler: {exc}"
                continue
            read += 1
            with self._lock:
                self._errors.pop(inverter.id, None)
                samples = self._samples.setdefault(inverter.id, deque())
                samples.append((now, values))
                cutoff = now - timedelta(hours=KEEP_HOURS)
                while samples and samples[0][0] < cutoff:
                    samples.popleft()
            today_kwh = values.get("today_kwh")
            if today_kwh is None:
                today_kwh = self._integrated_today_kwh(inverter.id, now)
            if storage is not None and today_kwh is not None:
                try:
                    storage.set_actual(now.date(), inverter.id, round(float(today_kwh), 3))
                except Exception as exc:  # noqa: BLE001
                    LOGGER.warning("Tagesertrag %s nicht gespeichert: %s", inverter.id, exc)
        return read

    def _integrated_today_kwh(self, inverter_id: str, now: datetime) -> float | None:
        with self._lock:
            samples = [s for s in self._samples.get(inverter_id, ()) if s[0].date() == now.date()]
        if len(samples) < 2:
            return None
        energy_wh = 0.0
        for (t0, v0), (t1, v1) in zip(samples, samples[1:]):
            hours = (t1 - t0).total_seconds() / 3600.0
            if hours <= 0 or hours > 0.25:  # Lücke > 15 min nicht überbrücken
                continue
            energy_wh += (float(v0.get("pv_power_w") or 0) + float(v1.get("pv_power_w") or 0)) / 2 * hours
        return energy_wh / 1000.0

    # -- Auswertung -----------------------------------------------------------
    def latest(self, inverter_id: str) -> tuple[datetime, dict[str, Any]] | None:
        with self._lock:
            samples = self._samples.get(inverter_id)
            return samples[-1] if samples else None

    def last_error(self, inverter_id: str) -> str | None:
        with self._lock:
            return self._errors.get(inverter_id)

    def _series(self, inverter_id: str, pick: Callable[[dict[str, Any]], float | None]) -> pd.Series | None:
        with self._lock:
            samples = list(self._samples.get(inverter_id, ()))
        points = [(t, pick(v)) for t, v in samples]
        points = [(t, float(v)) for t, v in points if v is not None]
        if not points:
            return None
        series = pd.Series([v for _, v in points], index=pd.DatetimeIndex([t for t, _ in points]))
        return series.resample("15min").mean().dropna()

    def actual_inverter_power(self, site: Site) -> dict[str, pd.Series]:
        result: dict[str, pd.Series] = {}
        for inverter in site.inverters:
            if inverter.local_source is None:
                continue
            series = self._series(inverter.id, lambda v: v.get("pv_power_w"))
            if series is not None and len(series):
                result[inverter.id] = series
        return result

    def actual_mppt_power(self, site: Site) -> dict[str, pd.Series]:
        result: dict[str, pd.Series] = {}
        for inverter in site.inverters:
            if inverter.local_source is None:
                continue
            for mppt in inverter.mppts:
                inputs = [i for i in (mppt.local_pv_inputs or []) if 1 <= int(i) <= 4]
                if not inputs:
                    continue

                def pick(values: dict[str, Any], inputs: list[int] = inputs) -> float | None:
                    pv = values.get("pv_inputs_w") or []
                    if not pv:
                        return None
                    return sum(float(pv[i - 1]) for i in inputs if i - 1 < len(pv))

                series = self._series(inverter.id, pick)
                if series is not None and len(series):
                    result[mppt.id] = series
        return result


# --------------------------------------------------------------------------
# Solarman-Sticks im Heimnetz finden (UDP 48899)
# --------------------------------------------------------------------------

DISCOVERY_PORT = 48899
DISCOVERY_MESSAGE = b"WIFIKIT-214028-READ"
_REPLY = re.compile(rb"^(\d{1,3}(?:\.\d{1,3}){3}),([0-9A-Fa-f]{12}),(\d{6,10})$")


def parse_discovery_reply(data: bytes) -> dict[str, Any] | None:
    match = _REPLY.match(data.strip())
    if not match:
        return None
    return {
        "ip": match.group(1).decode(),
        "mac": match.group(2).decode().upper(),
        "serial": int(match.group(3)),
    }


def _private_ipv4(text: str) -> ipaddress.IPv4Address | None:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if address.version != 4 or not address.is_private or address.is_loopback:
        return None
    return address  # type: ignore[return-value]


def candidate_networks(hints: list[str] | None = None) -> list[ipaddress.IPv4Network]:
    """/24-Netze, in denen gesucht wird: eigene Adressen + Hinweise aus dem Browser.

    Im HA-Add-on läuft SolarSicht in einem Container-Netz (meist 172.30.x);
    dort hilft nur der Hinweis, unter welcher Adresse der Browser SolarSicht
    öffnet (z. B. homeassistant.local bzw. dessen IP) – deren /24 wird einzeln abgefragt.
    """

    addresses: list[ipaddress.IPv4Address] = []
    for hint in hints or []:
        hint = (hint or "").strip().strip("[]")
        if not hint:
            continue
        found = _private_ipv4(hint)
        if found is None:
            try:
                found = _private_ipv4(socket.gethostbyname(hint))
            except OSError:
                found = None
        if found is not None:
            addresses.append(found)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))  # sendet nichts, liefert nur die eigene Adresse
            found = _private_ipv4(probe.getsockname()[0])
            if found is not None:
                addresses.append(found)
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found = _private_ipv4(info[4][0])
            if found is not None:
                addresses.append(found)
    except OSError:
        pass
    networks: list[ipaddress.IPv4Network] = []
    for address in addresses:
        network = ipaddress.ip_network(f"{address}/24", strict=False)
        if network not in networks:
            networks.append(network)
    return networks[:4]


def discover_solarman(
    hints: list[str] | None = None,
    *,
    timeout: float = 3.0,
    sock_factory: Callable[[], socket.socket] | None = None,
) -> list[dict[str, Any]]:
    """Solarman-Sticks suchen (Rundruf + Einzelabfrage je /24-Netz)."""

    networks = candidate_networks(hints)
    sock = sock_factory() if sock_factory else socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    found: dict[int, dict[str, Any]] = {}
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if hasattr(socket, "SIO_UDP_CONNRESET"):
            try:
                sock.ioctl(socket.SIO_UDP_CONNRESET, False)  # type: ignore[attr-defined]
            except (OSError, AttributeError):
                pass
        sock.settimeout(0.2)
        targets = ["255.255.255.255"] + [str(net.broadcast_address) for net in networks]
        for net in networks:
            targets += [str(host) for host in net.hosts()]
        for target in targets:
            try:
                sock.sendto(DISCOVERY_MESSAGE, (target, DISCOVERY_PORT))
            except OSError:
                continue
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                data, _addr = sock.recvfrom(512)
            except (socket.timeout, BlockingIOError, ConnectionResetError):
                # Windows meldet „Port nicht erreichbar“ anderer Geräte als
                # ConnectionResetError – einfach weiter auf Antworten warten.
                continue
            except OSError:
                break
            reply = parse_discovery_reply(data)
            if reply:
                found[reply["serial"]] = reply
    finally:
        sock.close()
    return sorted(found.values(), key=lambda item: item["ip"])


def test_source(source: LocalInverterSource) -> dict[str, Any]:
    """Für „Verbindung testen“: einmal lesen und Dauer mitliefern."""

    started = time.monotonic()
    values = read_source(source)
    return {"ok": True, "values": values, "duration_ms": round((time.monotonic() - started) * 1000)}


__all__ = [
    "LocalSourceError",
    "LocalSourcePoller",
    "candidate_networks",
    "decode_deye_three_phase",
    "discover_solarman",
    "parse_discovery_reply",
    "decode_fronius_powerflow",
    "decode_huawei",
    "decode_sma",
    "modbus_tcp_read_blocks",
    "modbus_tcp_request",
    "parse_modbus_tcp_response",
    "modbus_crc",
    "modbus_read_request",
    "read_source",
    "solarman_read_blocks",
    "test_source",
    "v5_request",
    "v5_unwrap",
]

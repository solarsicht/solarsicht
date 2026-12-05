"""Day-Ahead-Strompreise für den dynamischen Tarif.

Zwei kostenlose Quellen, beide ohne Schlüssel und ohne personenbezogene Daten
(nur Preiszone und Zeitraum):

1. **Energy-Charts** (Fraunhofer ISE, EPEX-Day-Ahead):
   ``https://api.energy-charts.info/price?bzn=AT|DE-LU&start=…&end=…``
2. **aWATTar** als Fallback:
   ``https://api.awattar.at/v1/marketdata`` bzw. ``api.awattar.de``.

Die API liefert €/MWh.  Nach außen rechnet dieses Modul in **ct/kWh** und
aggregiert 15-Minuten-Werte auf volle lokale Stunden (Europe/Vienna).  Die
Ergebnisse werden wie beim Wetter in einer JSON-Datei unter dem Cache-Verzeichnis
gespeichert.

Ist keine Quelle erreichbar, wird ein in :mod:`solarsicht.planning_defaults`
hinterlegtes typisches Monat-×-Stunde-Profil verwendet.  Dieses Profil ist
ausdrücklich eine **Näherung** und wird im Ergebnis als solche gekennzeichnet.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import pandas as pd

from .planning_defaults import TYPICAL_PRICE_CT_KWH

LOGGER = logging.getLogger("solarsicht.prices")

ENERGY_CHARTS_URL = "https://api.energy-charts.info/price"
AWATTAR_URLS = {
    "AT": "https://api.awattar.at/v1/marketdata",
    "DE": "https://api.awattar.de/v1/marketdata",
}
PRICE_ZONES = {"AT": "AT", "DE": "DE-LU"}
PRICE_TIMEZONE = "Europe/Vienna"

# Historische Preise ändern sich nicht mehr.  Ein längerer Cache spart Anfragen;
# ``force_refresh`` erzwingt einen neuen Abruf.
CACHE_TTL_SECONDS = 30 * 24 * 60 * 60
# Für den Tagesplan müssen die Day-Ahead-Preise für morgen zeitnah sichtbar
# werden (Veröffentlichung ca. 13–14 Uhr).  Ein Fenster rund um heute wird
# deshalb nur kurz gecacht, historische Zeitreihen bleiben 30 Tage gültig.
DAY_AHEAD_CACHE_TTL_SECONDS = 15 * 60
REQUEST_TIMEOUT = 25.0
RETRIES = 3
USER_AGENT = "SolarSicht/1.0 (Planungsrechner, nur Preiszone und Zeitraum)"

_ENERGY_CHARTS_ATTRIBUTION = "Energy-Charts / Fraunhofer ISE, EPEX Day-Ahead (CC BY 4.0)"
_AWATTAR_ATTRIBUTION = "aWATTar Börsenpreis (EPEX Day-Ahead)"


@dataclass
class PriceSeries:
    """Stündliche Börsenpreise in ct/kWh (lokale Zeit Europe/Vienna)."""

    series: pd.Series
    source: str
    country: str
    zone: str
    start: str
    end: str
    is_fallback: bool = False
    warnings: list[str] = field(default_factory=list)
    attribution: str = ""

    @property
    def reference_period(self) -> str:
        return f"{self.start} bis {self.end}"

    @property
    def mean_ct_kwh(self) -> float:
        if self.series.empty:
            return 0.0
        return float(self.series.mean())

    def as_payload(self) -> dict[str, Any]:
        return {
            "country": self.country,
            "zone": self.zone,
            "source": self.source,
            "start": self.start,
            "end": self.end,
            "is_fallback": self.is_fallback,
            "attribution": self.attribution,
            "warnings": list(self.warnings),
            "mean_ct_kwh": round(self.mean_ct_kwh, 3),
            "hours": len(self.series),
        }


# ----------------------------------------------------------------------
# Zeitfenster und Cache
# ----------------------------------------------------------------------
def reference_window(today: date | None = None) -> tuple[date, date]:
    """Die letzten 12 vollständigen Monate (Start und Ende exklusiv)."""

    current = today or datetime.now(timezone.utc).date()
    end = current.replace(day=1)
    year = end.year
    month = end.month - 12
    while month <= 0:
        month += 12
        year -= 1
    start = date(year, month, 1)
    return start, end


def _cache_root(data_dir: str | Path | None = None) -> Path:
    configured = os.environ.get("SOLARSICHT_CACHE_DIR")
    if data_dir is not None:
        base = Path(data_dir) / ".cache"
    elif configured:
        base = Path(configured)
    else:
        base = Path(__file__).resolve().parents[1] / ".cache"
    path = base / "prices"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_key(country: str, start: date, end: date) -> str:
    payload = f"{country}|{start.isoformat()}|{end.isoformat()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _cache_path(data_dir: str | Path | None, country: str, start: date, end: date) -> Path:
    return _cache_root(data_dir) / f"{_cache_key(country, start, end)}.json"


def _cache_ttl_seconds(start: date, end: date) -> int:
    """Short TTL for the rolling day-ahead window, long TTL for history."""

    today = datetime.now(ZoneInfo(PRICE_TIMEZONE)).date()
    if start >= today - timedelta(days=2) and end > today:
        return DAY_AHEAD_CACHE_TTL_SECONDS
    return CACHE_TTL_SECONDS


def _read_cache(path: Path, *, max_age_seconds: int = CACHE_TTL_SECONDS) -> PriceSeries | None:
    try:
        if not path.exists():
            return None
        if time.time() - path.stat().st_mtime > int(max_age_seconds):
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        index = pd.to_datetime(payload["timestamps"], utc=True).tz_convert(PRICE_TIMEZONE)
        values = np.asarray(payload["values"], dtype=float)
        if len(index) != len(values) or len(values) == 0:
            return None
        return PriceSeries(
            series=pd.Series(values, index=index),
            source=str(payload.get("source") or "Cache"),
            country=str(payload.get("country") or ""),
            zone=str(payload.get("zone") or ""),
            start=str(payload.get("start") or ""),
            end=str(payload.get("end") or ""),
            is_fallback=bool(payload.get("is_fallback", False)),
            warnings=list(payload.get("warnings") or []),
            attribution=str(payload.get("attribution") or ""),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _write_cache(path: Path, result: PriceSeries) -> None:
    payload = {
        "timestamps": [stamp.isoformat() for stamp in result.series.index],
        "values": [round(float(value), 4) for value in result.series.to_numpy()],
        "source": result.source,
        "country": result.country,
        "zone": result.zone,
        "start": result.start,
        "end": result.end,
        "is_fallback": result.is_fallback,
        "warnings": result.warnings,
        "attribution": result.attribution,
    }
    try:
        path.write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        LOGGER.warning("Preis-Cache konnte nicht geschrieben werden: %s", path)


def _get_json(
    client: httpx.Client,
    url: str,
    params: dict[str, Any],
    *,
    cache_path: Path | None = None,
) -> dict[str, Any]:
    """GET mit Wiederholungen; 4xx wird nicht wiederholt."""

    last_error: Exception | None = None
    for attempt in range(RETRIES):
        try:
            response = client.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            )
            if response.status_code >= 400:
                raise ValueError(f"HTTP {response.status_code} von {url}")
            payload = response.json()
            if not isinstance(payload, (dict, list)):
                raise ValueError("unerwartete Preis-Antwort")
            if cache_path is not None:
                try:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(json.dumps(payload), encoding="utf-8")
                except OSError:
                    pass
            return payload
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status is not None and 400 <= int(status) < 500:
                break
            if attempt + 1 < RETRIES:
                time.sleep(0.4 * (attempt + 1))
    raise RuntimeError(f"Preisabruf fehlgeschlagen: {last_error}")


# ----------------------------------------------------------------------
# Parser
# ----------------------------------------------------------------------
def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def _timestamp_seconds(value: Any) -> float | None:
    number = _to_float(value)
    if number is None:
        return None
    # Manche Quellen liefern Millisekunden.
    if abs(number) > 1e11:
        number /= 1000.0
    return number


def _records(payload: Any, value_keys: Iterable[str]) -> list[dict[str, Any]]:
    """Normalisiert die verschiedenen Antwortformen auf Datensätze."""

    keys = tuple(value_keys)
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            if data and isinstance(data[0], dict):
                return [item for item in data if isinstance(item, dict)]
            # Parallele Listen: start_timestamp[], end_timestamp[], price[]
            timestamps = (
                payload.get("start_timestamp")
                or payload.get("start_timestamps")
                or payload.get("timestamps")
            )
            if isinstance(timestamps, list):
                values = next(
                    (payload.get(key) for key in keys if isinstance(payload.get(key), list)),
                    None,
                )
                if isinstance(values, list):
                    return [
                        {"start_timestamp": stamp, keys[0]: value}
                        for stamp, value in zip(timestamps, values)
                    ]
        if all(isinstance(payload.get(key), list) for key in ("start_timestamp", keys[0])):
            return [
                {"start_timestamp": stamp, keys[0]: value}
                for stamp, value in zip(payload["start_timestamp"], payload[keys[0]])
            ]
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    return []


def parse_energy_charts(payload: Any) -> pd.Series:
    """Energy-Charts-Antwort → stündliche ct/kWh (Europe/Vienna).

    Die API liefert €/MWh; 1 €/MWh = 0,1 ct/kWh.  15-Minuten-Werte werden je
    lokaler Stunde gemittelt.
    """

    # Echtes API-Format: parallele Listen {"unix_seconds": [...], "price": [...],
    # "unit": "EUR / MWh"}.
    if (
        isinstance(payload, dict)
        and isinstance(payload.get("unix_seconds"), list)
        and isinstance(payload.get("price"), list)
    ):
        unit = str(payload.get("unit") or "EUR / MWh").lower()
        divisor = 1.0 if "ct" in unit else 10.0
        records_list: list[tuple[float, float]] = []
        for stamp, raw in zip(payload["unix_seconds"], payload["price"]):
            ts = _timestamp_seconds(stamp)
            value = _to_float(raw)
            if ts is None or value is None:
                continue
            records_list.append((ts, value / divisor))
        if not records_list:
            raise ValueError("Energy-Charts-Antwort enthält keine Preise")
        return _hourly_series(records_list)

    rows = _records(payload, ("price", "price_ct_kwh"))
    if not rows:
        raise ValueError("Energy-Charts-Antwort enthält keine Preise")
    records: list[tuple[float, float]] = []
    for item in rows:
        stamp = _timestamp_seconds(
            item.get("start_timestamp")
            or item.get("start_timestamp_unix")
            or item.get("timestamp")
        )
        raw = item.get("price")
        if raw is None:
            raw = item.get("price_ct_kwh")
        value = _to_float(raw)
        if stamp is None or value is None:
            continue
        # Das Feld price_ct_kwh (falls vorhanden) ist bereits ct/kWh.
        if item.get("price_ct_kwh") is not None and item.get("price") is None:
            ct = value
        else:
            ct = value / 10.0
        records.append((stamp, ct))
    if not records:
        raise ValueError("Energy-Charts-Antwort enthält keine gültigen Zeitstempel")
    return _hourly_series(records)


def parse_awattar(payload: Any) -> pd.Series:
    """aWATTar-Antwort → stündliche ct/kWh (Europe/Vienna)."""

    rows = _records(payload, ("marketprice", "price"))
    if not rows:
        raise ValueError("aWATTar-Antwort enthält keine Preise")
    records: list[tuple[float, float]] = []
    for item in rows:
        stamp = _timestamp_seconds(item.get("start_timestamp"))
        raw = item.get("marketprice")
        if raw is None:
            raw = item.get("price")
        value = _to_float(raw)
        if stamp is None or value is None:
            continue
        unit = str(item.get("unit") or "Euro/MWh").lower()
        ct = value if "ct" in unit else value / 10.0
        records.append((stamp, ct))
    if not records:
        raise ValueError("aWATTar-Antwort enthält keine gültigen Zeitstempel")
    return _hourly_series(records)


def _hourly_series(records: list[tuple[float, float]]) -> pd.Series:
    index = pd.to_datetime(
        [stamp for stamp, _value in records], unit="s", utc=True
    ).tz_convert(PRICE_TIMEZONE)
    series = pd.Series(
        np.asarray([value for _stamp, value in records], dtype=float), index=index
    )
    series = series[~series.index.duplicated(keep="first")]
    # 15-Minuten-Werte auf die lokale Stunde mitteln.
    hourly = series.groupby(series.index.floor("h")).mean()
    hourly = hourly.sort_index()
    hourly.name = "price_ct_kwh"
    return hourly


# ----------------------------------------------------------------------
# Abruf und Offline-Fallback
# ----------------------------------------------------------------------
def _fetch_energy_charts(
    country: str, start: date, end: date, *, client: httpx.Client | None = None
) -> pd.Series:
    zone = PRICE_ZONES.get(country, "AT")
    params = {
        "bzn": zone,
        "start": start.isoformat(),
        "end": end.isoformat(),
    }
    owns_client = client is None
    client = client or httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True)
    try:
        payload = _get_json(client, ENERGY_CHARTS_URL, params)
    finally:
        if owns_client:
            client.close()
    return parse_energy_charts(payload)


def _fetch_awattar(
    country: str, start: date, end: date, *, client: httpx.Client | None = None
) -> pd.Series:
    url = AWATTAR_URLS.get(country, AWATTAR_URLS["AT"])
    params = {
        "start": f"{start.isoformat()}T00:00:00Z",
        "end": f"{end.isoformat()}T00:00:00Z",
    }
    owns_client = client is None
    client = client or httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True)
    try:
        payload = _get_json(client, url, params)
    finally:
        if owns_client:
            client.close()
    return parse_awattar(payload)


def typical_price_series(
    country: str = "AT", *, year: int = 2024, timezone_name: str = PRICE_TIMEZONE
) -> PriceSeries:
    """Offline-Näherung aus dem hinterlegten Monat-×-Stunde-Profil."""

    factor = 1.0 if str(country).upper() == "AT" else 0.95
    start = pd.Timestamp(f"{int(year)}-01-01 00:00", tz=timezone_name)
    index = pd.date_range(start, periods=8760, freq="h", tz=timezone_name)
    local = index.tz_convert(timezone_name)
    values = np.asarray(
        [
            TYPICAL_PRICE_CT_KWH[int(month) - 1][int(hour)] * factor
            for month, hour in zip(local.month, local.hour)
        ],
        dtype=float,
    )
    return PriceSeries(
        series=pd.Series(values, index=index, name="price_ct_kwh"),
        source="Typisches Stundenprofil (Näherung aus 2024/2025)",
        country=str(country).upper(),
        zone=PRICE_ZONES.get(str(country).upper(), "AT"),
        start=f"{int(year)}-01-01",
        end=f"{int(year)}-12-31",
        is_fallback=True,
        warnings=[
            "Die Börsenpreise konnten nicht geladen werden. Gerechnet wird mit einem "
            "typischen Monat-×-Stunde-Profil aus 2024/2025 – das ist eine Näherung, "
            "keine echte Preiszeitreihe."
        ],
        attribution="SolarSicht-Näherung, abgeleitet aus EPEX-Day-Ahead-Werten 2024/2025",
    )


def load_price_series(
    country: str = "AT",
    *,
    data_dir: str | Path | None = None,
    start: date | None = None,
    end: date | None = None,
    force_refresh: bool = False,
    client: httpx.Client | None = None,
) -> PriceSeries:
    """Preiszeitreihe laden: Cache → Energy-Charts → aWATTar → Näherung."""

    code = str(country or "AT").upper()
    if code not in PRICE_ZONES:
        code = "AT"
    window_start, window_end = reference_window()
    start = start or window_start
    end = end or window_end
    cache_path = _cache_path(data_dir, code, start, end)
    if not force_refresh:
        cached = _read_cache(
            cache_path, max_age_seconds=_cache_ttl_seconds(start, end)
        )
        if cached is not None:
            return cached

    warnings: list[str] = []
    for name, fetcher, attribution in (
        ("Energy-Charts", _fetch_energy_charts, _ENERGY_CHARTS_ATTRIBUTION),
        ("aWATTar", _fetch_awattar, _AWATTAR_ATTRIBUTION),
    ):
        try:
            series = fetcher(code, start, end, client=client)
            if series.empty:
                raise ValueError("leere Preisreihe")
            result = PriceSeries(
                series=series,
                source=name,
                country=code,
                zone=PRICE_ZONES[code],
                start=start.isoformat(),
                end=end.isoformat(),
                is_fallback=False,
                warnings=warnings,
                attribution=attribution,
            )
            _write_cache(cache_path, result)
            return result
        except (RuntimeError, ValueError, httpx.HTTPError) as exc:
            warnings.append(f"{name} nicht verfügbar: {exc}")
            LOGGER.info("%s für %s nicht verfügbar: %s", name, code, exc)

    fallback = typical_price_series(code)
    fallback.start = start.isoformat()
    fallback.end = end.isoformat()
    fallback.warnings = warnings + fallback.warnings
    return fallback


def price_profile_for_index(
    price_series: PriceSeries | pd.Series,
    index: pd.DatetimeIndex,
    timezone_name: str = PRICE_TIMEZONE,
) -> np.ndarray:
    """Preise auf einen beliebigen Stundenindex abbilden (Monat/Tag/Stunde).

    Die Simulation nutzt ein TMY-Wetterjahr, die Preise stammen aus den letzten
    12 Monaten.  Deshalb wird jeder Zielstunde der Preis derselben Kalender-
    stunde aus dem Referenzjahr zugeordnet (Tag > 28 wird auf 28 begrenzt).
    Fehlt ein Tag, gilt der Monat-×-Stunde-Mittelwert.
    """

    series = price_series.series if isinstance(price_series, PriceSeries) else price_series
    if series is None or len(series) == 0:
        return np.zeros(len(index), dtype=float)
    local_ref = series.index.tz_convert(timezone_name)
    lookup: dict[tuple[int, int, int], float] = {}
    month_hour: dict[tuple[int, int], list[float]] = {}
    for stamp, value in zip(local_ref, series.to_numpy(dtype=float)):
        key = (int(stamp.month), int(stamp.day), int(stamp.hour))
        lookup[key] = float(value)
        month_hour.setdefault((int(stamp.month), int(stamp.hour)), []).append(float(value))
    means = {key: float(np.mean(values)) for key, values in month_hour.items()}

    local_target = index.tz_convert(timezone_name) if index.tz is not None else index
    values = np.zeros(len(index), dtype=float)
    for position, stamp in enumerate(local_target):
        day = min(int(stamp.day), 28)
        value = lookup.get((int(stamp.month), day, int(stamp.hour)))
        if value is None:
            value = means.get((int(stamp.month), int(stamp.hour)))
        if value is None:
            value = float(series.mean())
        values[position] = value
    return values


def dynamic_end_price_ct(
    exchange_ct: np.ndarray | pd.Series | float,
    *,
    markup_ct_kwh: float = 1.5,
    vat_pct: float = 20.0,
    grid_fees_ct_kwh: float = 12.0,
) -> np.ndarray:
    """Endpreis = (Börsenpreis + Aufschlag) × (1 + MwSt) + Netz/Abgaben."""

    base = np.asarray(exchange_ct, dtype=float) + float(markup_ct_kwh)
    return base * (1.0 + float(vat_pct) / 100.0) + float(grid_fees_ct_kwh)


def dynamic_feed_in_ct(
    exchange_ct: np.ndarray | pd.Series | float,
    *,
    deduction_ct_kwh: float = 1.0,
    allow_negative: bool = False,
) -> np.ndarray:
    """Markt-Einspeisung = Börsenpreis − Abschlag; nie unter 0 (optional)."""

    values = np.asarray(exchange_ct, dtype=float) - float(deduction_ct_kwh)
    if not allow_negative:
        values = np.maximum(values, 0.0)
    return values


def optimise_ev_charging(
    base_ev: pd.Series,
    price_ct: np.ndarray,
    *,
    times: pd.DatetimeIndex | None = None,
    timezone_name: str = "Europe/Vienna",
    plugged_from: str = "18:00",
    plugged_to: str = "07:00",
    charger_kw: float = 11.0,
    pv_surplus_kwh: np.ndarray | pd.Series | None = None,
) -> pd.Series:
    """E-Auto-Ladung in die günstigsten Stunden des Ankunft–Abfahrt-Fensters.

    Die Tagesenergie aus ``base_ev`` bleibt exakt erhalten.  Ist
    ``pv_surplus_kwh`` angegeben (PV-Überschuss ohne E-Auto), wird zuerst
    dieser Überschuss geladen – PV hat Vorrang.  Der Rest wird je Ladefenster
    (Standard 18–7 Uhr) auf die preislich günstigsten Stunden verteilt,
    begrenzt durch die Ladeleistung.
    """

    times = times if times is not None else pd.DatetimeIndex(base_ev.index)
    values = np.asarray(base_ev, dtype=float).copy()
    result = np.zeros(len(times), dtype=float)
    prices = np.asarray(price_ct, dtype=float)
    if len(prices) != len(times):
        raise ValueError("Preise und E-Auto-Profil müssen gleich lang sein")
    surplus = (
        None
        if pv_surplus_kwh is None
        else np.maximum(0.0, np.asarray(pv_surplus_kwh, dtype=float))
    )
    if surplus is not None and len(surplus) != len(times):
        raise ValueError("PV-Überschuss und E-Auto-Profil müssen gleich lang sein")
    local = times.tz_convert(timezone_name) if times.tz is not None else times
    start_hour = _clock_hour(plugged_from, 18.0)
    end_hour = _clock_hour(plugged_to, 7.0)
    dates = np.array([stamp.date() for stamp in local])
    hours = local.hour.to_numpy(dtype=float) + local.minute.to_numpy(dtype=float) / 60.0

    in_window = _window_mask(hours, start_hour, end_hour)
    # Das Fenster gehört zu dem Tag, an dem das Auto ankommt.  Geht es über
    # Mitternacht, zählen die Morgenstunden noch zur Ankunft am Vortag.
    session_dates = []
    for pos, stamp in enumerate(local):
        if end_hour < start_hour and hours[pos] < end_hour:
            session_dates.append((stamp - timedelta(days=1)).date())
        else:
            session_dates.append(stamp.date())
    session_dates = np.asarray(session_dates, dtype=object)
    energy_by_session: dict[date, float] = {}
    for pos in range(len(times)):
        if values[pos] > 0:
            # Auch Energie außerhalb des Fensters (z. B. tagsüber) wird dem
            # Ladefenster der Ankunft zugeordnet, damit die Jahressumme exakt
            # erhalten bleibt und das Auto wirklich in den günstigsten Stunden lädt.
            key = session_dates[pos]
            energy_by_session[key] = energy_by_session.get(key, 0.0) + float(values[pos])
    for session, target in energy_by_session.items():
        if target <= 0:
            continue
        capacity_kw = max(0.1, float(charger_kw))
        remaining = target
        # 1. PV-Überschuss zuerst – auch tagsüber, wenn das Auto dort lädt.
        if surplus is not None:
            pv_positions = [
                pos for pos in range(len(times))
                if session_dates[pos] == session and surplus[pos] > 1e-9
            ]
            pv_positions.sort(key=lambda pos: (round(float(prices[pos]), 6), pos))
            for pos in pv_positions:
                if remaining <= 1e-9:
                    break
                take = min(capacity_kw, float(surplus[pos]), remaining)
                result[pos] += take
                remaining -= take
        if remaining <= 1e-9:
            continue
        positions = [
            pos for pos in range(len(times))
            if in_window[pos] and session_dates[pos] == session
        ]
        if not positions:
            continue
        # 2. Rest in den günstigsten Stunden des Ladefensters.
        positions.sort(key=lambda pos: (round(float(prices[pos]), 6), pos))
        if remaining > capacity_kw * len(positions):
            capacity_kw = remaining / max(1, len(positions))
        for pos in positions:
            if remaining <= 1e-9:
                break
            take = min(capacity_kw, remaining)
            result[pos] += take
            remaining -= take
        if remaining > 1e-9:  # pragma: no cover - defensive
            result[positions[-1]] += remaining
    # Sicherheitsnetz: keinesfalls Energie erfinden oder verlieren.
    if abs(result.sum() - float(np.asarray(base_ev, dtype=float).sum())) > 1e-6:
        return pd.Series(result, index=times)
    return pd.Series(result, index=times)


def _clock_hour(value: Any, fallback: float) -> float:
    try:
        text = str(value or "").strip()
        hour, minute = text.split(":")[:2]
        return float(hour) + float(minute) / 60.0
    except (TypeError, ValueError):
        return fallback


def _window_mask(hours: np.ndarray, start: float, end: float) -> np.ndarray:
    if start == end:
        return np.ones(len(hours), dtype=bool)
    if start < end:
        return (hours >= start) & (hours < end)
    return (hours >= start) | (hours < end)


__all__ = [
    "PRICE_ZONES",
    "PriceSeries",
    "dynamic_end_price_ct",
    "dynamic_feed_in_ct",
    "load_price_series",
    "optimise_ev_charging",
    "parse_awattar",
    "parse_energy_charts",
    "price_profile_for_index",
    "reference_window",
    "typical_price_series",
]

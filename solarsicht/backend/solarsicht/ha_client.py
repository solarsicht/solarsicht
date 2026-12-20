"""Minimal Home Assistant REST client.

Two deployment modes are supported:

* **Add-on**: ``SUPERVISOR_TOKEN`` is present, the Core API is reached via
  ``http://supervisor/core/api``.
* **Standalone**: ``HA_URL`` and ``HA_TOKEN`` are set.

If neither is configured every public function returns ``None`` (or an empty
series for :func:`power_series`), so SolarSicht keeps working without HA.
Network errors are logged and also yield ``None``; callers never crash.
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import pandas as pd

LOGGER = logging.getLogger("solarsicht.ha")

REQUEST_TIMEOUT = 15.0
INVALID_STATES = {"", "unknown", "unavailable", "none", "null", "nan"}


def _configuration() -> tuple[str, str] | None:
    """Return ``(base_url, token)`` or ``None`` if HA is not configured."""

    supervisor_token = os.environ.get("SUPERVISOR_TOKEN")
    if supervisor_token:
        return "http://supervisor/core/api", supervisor_token

    url = (os.environ.get("HA_URL") or "").strip()
    token = (os.environ.get("HA_TOKEN") or "").strip()
    if not url or not token:
        return None
    url = url.rstrip("/")
    if not url.endswith("/api"):
        url = f"{url}/api"
    return url, token


def configured() -> bool:
    """Whether Home Assistant credentials are available."""

    return _configuration() is not None


def _client() -> tuple[httpx.Client, str] | None:
    configuration = _configuration()
    if configuration is None:
        return None
    base_url, token = configuration
    client = httpx.Client(
        base_url=base_url,
        headers={"Authorization": f"Bearer {token}"},
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    )
    return client, base_url


def _request(
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> Any:
    created = _client()
    if created is None:
        return None
    client, _ = created
    try:
        response = client.request(method, path, params=params, json=json_body)
        response.raise_for_status()
        if not response.content:
            return None
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        LOGGER.warning("Home-Assistant-Aufruf %s %s fehlgeschlagen: %s", method, path, exc)
        return None
    finally:
        client.close()


def _iso(value: datetime | date | str) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return datetime.combine(value, time.min).isoformat()
    text = str(value)
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except ValueError:
        return text


def get_state(entity: str) -> dict[str, Any] | None:
    """Return the current state object of *entity*."""

    if not entity:
        return None
    payload = _request("GET", f"/states/{quote(entity, safe='')}")
    return payload if isinstance(payload, dict) else None


def get_states() -> list[dict[str, Any]] | None:
    """Return all current HA states (used for the entity picker)."""

    payload = _request("GET", "/states")
    if not isinstance(payload, list):
        return None
    return [item for item in payload if isinstance(item, dict)]


def get_history(entity: str, start: Any, end: Any) -> list[dict[str, Any]] | None:
    """Return state changes of *entity* between *start* and *end*.

    HA normally answers with a list of lists (one list per entity); the
    result is flattened to a single chronological list.
    """

    if not entity:
        return None
    payload = _request(
        "GET",
        f"/history/period/{quote(_iso(start), safe='')}",
        params={"filter_entity_id": entity, "end_time": _iso(end)},
    )
    if payload is None:
        return None
    rows: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, list):
                rows.extend(row for row in item if isinstance(row, dict))
            elif isinstance(item, dict):
                rows.append(item)
    return rows


def _timestamp(state: dict[str, Any]) -> pd.Timestamp | None:
    raw = state.get("last_changed") or state.get("last_updated")
    if not raw:
        return None
    try:
        timestamp = pd.Timestamp(raw)
    except (TypeError, ValueError):
        return None
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize("UTC")
    return timestamp.tz_convert("UTC")


def _number(state: dict[str, Any]) -> float | None:
    value = state.get("state")
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in INVALID_STATES:
        return None
    try:
        number = float(text.replace(",", "."))
    except ValueError:
        return None
    if not pd.notna(number):
        return None
    return number


def _unit(state: dict[str, Any]) -> str:
    attributes = state.get("attributes")
    if not isinstance(attributes, dict):
        return ""
    return str(attributes.get("unit_of_measurement") or "").strip()


def _energy_factor(unit: str) -> float:
    normalized = unit.replace(" ", "").lower()
    if normalized in {"wh", "w·h", "wattstunden"}:
        return 1.0 / 1000.0
    if normalized in {"mwh", "megawattstunden"}:
        return 1000.0
    if normalized in {"gwh"}:
        return 1_000_000.0
    return 1.0


def _power_factor(unit: str) -> float:
    normalized = unit.replace(" ", "").lower()
    if normalized in {"kw", "kilowatt"}:
        return 1000.0
    if normalized in {"mw", "megawatt"}:
        return 1_000_000.0
    if normalized in {"gw"}:
        return 1_000_000_000.0
    return 1.0


def _irradiance_factor(unit: str) -> float:
    """Convert common irradiance units to W/m²."""

    normalized = unit.replace(" ", "").lower().replace("²", "2")
    if normalized in {"kw/m2", "kwm-2", "kwm2"}:
        return 1000.0
    return 1.0


def _day_bounds(day: Any, tz: ZoneInfo) -> tuple[datetime, datetime]:
    if isinstance(day, datetime):
        day_value = day.astimezone(tz).date()
    elif isinstance(day, date):
        day_value = day
    else:
        day_value = date.fromisoformat(str(day)[:10])
    start = datetime.combine(day_value, time.min, tzinfo=tz)
    return start, start + timedelta(days=1)


def _timezone(tz: str | ZoneInfo | None) -> ZoneInfo | timezone:
    if isinstance(tz, ZoneInfo):
        return tz
    if tz:
        try:
            return ZoneInfo(str(tz))
        except ZoneInfoNotFoundError:
            pass
    return datetime.now().astimezone().tzinfo or timezone.utc


def daily_energy(entity: str, day: Any, tz: str | ZoneInfo | None = None) -> float | None:
    """Daily value of a ``today`` energy sensor (maximum of the day).

    Invalid states (``unknown``/``unavailable``/non-numeric) are ignored.
    Wh/MWh units are converted to kWh.
    """

    if not entity or not configured():
        return None
    zone = _timezone(tz)
    start, end = _day_bounds(day, zone)  # type: ignore[arg-type]
    history = get_history(entity, start, end)
    if not history:
        return None
    values: list[float] = []
    unit = ""
    # The first history record is the state valid at period start, i.e.
    # usually yesterday's final value before the midnight reset. Skip it and
    # also ignore the first minutes of the day, when "today" sensors can still
    # carry yesterday's total until they reset.
    settle = start + timedelta(minutes=5)
    for state in history[1:] if len(history) > 1 else []:
        number = _number(state)
        if number is None:
            continue
        timestamp = _timestamp(state)
        if timestamp is None:
            continue
        if settle <= timestamp.to_pydatetime() < end:
            values.append(number)
            unit = _unit(state) or unit
    if not values:
        return None
    return round(max(values) * _energy_factor(unit), 4)


def daily_last_value(entity: str, day: Any, tz: str | ZoneInfo | None = None) -> float | None:
    """Last valid state of a day (before 23:59), converted to kWh.

    Used for the freely configurable comparison sources.
    """

    if not entity or not configured():
        return None
    zone = _timezone(tz)
    start, end = _day_bounds(day, zone)  # type: ignore[arg-type]
    history = get_history(entity, start, end)
    if not history:
        return None
    last: tuple[pd.Timestamp, float, str] | None = None
    for state in history:
        number = _number(state)
        timestamp = _timestamp(state)
        if number is None or timestamp is None:
            continue
        if start <= timestamp.to_pydatetime() < end:
            if last is None or timestamp >= last[0]:
                last = (timestamp, number, _unit(state))
    if last is None:
        return None
    return round(last[1] * _energy_factor(last[2]), 4)


def power_series(
    entity: str,
    start: Any,
    end: Any,
    tz: str | ZoneInfo | None = None,
    freq: str = "15min",
) -> pd.Series | None:
    """Mean power in W (default 15-minute buckets) for *entity*.

    ``kW`` (and ``MW``) are converted to Watt using
    ``unit_of_measurement``.  Invalid states are skipped.  Without HA
    configuration the function returns ``None``.
    """

    if not entity or not configured():
        return None
    if tz is not None and isinstance(start, (date, datetime)):
        zone = _timezone(tz)
        if isinstance(start, datetime) and start.tzinfo is None:
            start = start.replace(tzinfo=zone)
    history = get_history(entity, start, end)
    if history is None:
        return None
    timestamps: list[pd.Timestamp] = []
    values: list[float] = []
    for state in history:
        number = _number(state)
        timestamp = _timestamp(state)
        if number is None or timestamp is None:
            continue
        timestamps.append(timestamp)
        values.append(number * _power_factor(_unit(state)))
    if not values:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    series = pd.Series(values, index=pd.DatetimeIndex(timestamps, name="timestamp"))
    series = series[~series.index.duplicated(keep="last")].sort_index()
    return series.resample(freq).mean().dropna()


def sensor_series(
    entity: str,
    start: Any,
    end: Any,
    tz: str | ZoneInfo | None = None,
    *,
    factor: Callable[[str], float] | None = None,
) -> pd.Series | None:
    """15-minute mean of an arbitrary numeric sensor.

    Invalid states are skipped.  ``factor`` converts the HA unit to the unit
    the caller wants (for example kW/m² → W/m²).
    """

    if not entity or not configured():
        return None
    if tz is not None and isinstance(start, (date, datetime)):
        zone = _timezone(tz)
        if isinstance(start, datetime) and start.tzinfo is None:
            start = start.replace(tzinfo=zone)
    history = get_history(entity, start, end)
    if history is None:
        return None
    timestamps: list[pd.Timestamp] = []
    values: list[float] = []
    units = ""
    for state in history:
        number = _number(state)
        timestamp = _timestamp(state)
        if number is None or timestamp is None:
            continue
        unit = _unit(state) or units
        units = unit
        timestamps.append(timestamp)
        values.append(number * (factor(unit) if factor is not None else 1.0))
    if not values:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
    series = pd.Series(values, index=pd.DatetimeIndex(timestamps, name="timestamp"))
    series = series[~series.index.duplicated(keep="last")].sort_index()
    series = series.resample("15min").mean().dropna()
    series.attrs["unit"] = units
    return series


def irradiance_series(
    entity: str, start: Any, end: Any, tz: str | ZoneInfo | None = None
) -> pd.Series | None:
    """Horizontal global irradiance in W/m² (15-minute means).

    kW/m² is converted.  The current state is appended when the history
    response does not include it, so a stale state can be detected by the
    nowcast (last timestamp older than two hours).
    """

    series = sensor_series(entity, start, end, tz, factor=_irradiance_factor)
    if series is None:
        return None
    current = get_state(entity)
    if isinstance(current, dict):
        state_text = str(current.get("state") or "").strip().lower()
        if state_text in INVALID_STATES:
            # A currently unavailable sensor must switch the nowcast off,
            # even if the history still contains yesterday's values.
            return None
        number = _number(current)
        timestamp = _timestamp(current)
        if number is not None and timestamp is not None:
            unit = _unit(current) or series.attrs.get("unit", "")
            value = number * _irradiance_factor(unit)
            if series.empty or timestamp > series.index.max():
                series.loc[timestamp] = value
                series = series.sort_index()
            series.attrs["current_state"] = str(current.get("state", ""))
            series.attrs["last_updated"] = str(
                current.get("last_updated") or current.get("last_changed") or ""
            )
            series.attrs["unit"] = unit
    return series


def current_value(
    entity: str,
    *,
    factor: Callable[[str], float] | None = None,
) -> tuple[float, pd.Timestamp, str] | None:
    """Current numeric state with its unit converted by *factor*.

    Returns ``(value, last_changed, unit)`` or ``None`` for a missing,
    unavailable or non-numeric sensor.  This is the lightweight fallback for
    the short-term nowcast when the history response is empty.
    """

    if not entity or not configured():
        return None
    state = get_state(entity)
    if not isinstance(state, dict):
        return None
    text = str(state.get("state") or "").strip().lower()
    if text in INVALID_STATES:
        return None
    number = _number(state)
    timestamp = _timestamp(state)
    if number is None or timestamp is None:
        return None
    unit = _unit(state)
    value = number * (factor(unit) if factor is not None else 1.0)
    return value, timestamp, unit


def power_now(entity: str) -> tuple[float, pd.Timestamp] | None:
    """Current power in W (kW/MW converted)."""

    result = current_value(entity, factor=_power_factor)
    return (result[0], result[1]) if result is not None else None


def irradiance_now(entity: str) -> tuple[float, pd.Timestamp] | None:
    """Current horizontal global irradiance in W/m²."""

    result = current_value(entity, factor=_irradiance_factor)
    return (result[0], result[1]) if result is not None else None


def daily_irradiance(
    entity: str, day: Any, tz: str | ZoneInfo | None = None
) -> float | None:
    """Time-weighted daily global irradiation in kWh/m².

    The HA history is a list of state changes.  Each valid state is held
    until the next change and clipped to the requested local day.  This avoids
    the common mistake of simply averaging the state values, which would
    under-count long constant periods.
    """

    if not entity or not configured():
        return None
    zone = _timezone(tz)
    start, end = _day_bounds(day, zone)  # type: ignore[arg-type]
    history = get_history(entity, start, end)
    if not history:
        return None

    target_date = start.date()
    is_today = target_date == datetime.now(zone).date()
    points: list[tuple[pd.Timestamp, float]] = []
    units = ""
    for state in history:
        number = _number(state)
        timestamp = _timestamp(state)
        if number is None or timestamp is None:
            continue
        unit = _unit(state) or units
        units = unit
        points.append((timestamp, number * _irradiance_factor(unit)))
    if not points:
        return None
    if is_today:
        current = get_state(entity)
        if isinstance(current, dict):
            number = _number(current)
            timestamp = _timestamp(current)
            if number is not None and timestamp is not None:
                points.append((timestamp, number * _irradiance_factor(_unit(current))))
    points.sort(key=lambda item: item[0])

    start_ts = pd.Timestamp(start).tz_convert("UTC")
    end_ts = pd.Timestamp(end).tz_convert("UTC")
    if is_today:
        # Never extrapolate today's morning value until midnight.
        end_ts = min(end_ts, pd.Timestamp.now(tz="UTC"))
    total = 0.0
    covered_seconds = 0.0
    for position, (timestamp, value) in enumerate(points):
        next_timestamp = (
            points[position + 1][0]
            if position + 1 < len(points)
            else end_ts
        )
        left = max(timestamp, start_ts)
        right = min(next_timestamp, end_ts)
        seconds = (right - left).total_seconds()
        if seconds <= 0:
            continue
        total += max(0.0, value) * seconds
        covered_seconds += seconds
    if covered_seconds <= 0:
        return None
    # W/m² × s / 3_600_000 = kWh/m².
    return round(total / 3_600_000.0, 3)


def delete_state(entity_id: str) -> Any:
    """Remove a volatile state created via ``POST /api/states`` (no registry entry)."""

    if not entity_id or not configured():
        return None
    return _request("DELETE", f"/states/{quote(entity_id, safe='')}")


def set_state(entity_id: str, state: Any, attributes: dict[str, Any] | None = None) -> Any:
    """Create/update an HA state via ``POST /api/states/<entity_id>``."""

    if not entity_id or not configured():
        return None
    return _request(
        "POST",
        f"/states/{quote(entity_id, safe='')}",
        json_body={"state": str(state), "attributes": attributes or {}},
    )

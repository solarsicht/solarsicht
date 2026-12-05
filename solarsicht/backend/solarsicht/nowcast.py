"""Local irradiance nowcast from a Home Assistant weather station.

The station measures horizontal global irradiance.  Since sunrise the hourly
means are compared with the forecast GHI of the same hours.  A robust median
ratio then scales the remaining hours of today and fades back to the model
forecast over a few hours.

The nowcast only touches today, only future quarter-hour steps, and never
runs without a configured station.  Invalid sensor data (unavailable, stale,
night-time values above 20 W/m²) switches the correction off and produces a
visible hint instead of silently using nonsense.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

# --- Named assumptions ---------------------------------------------------
NOWCAST_MIN_SUN_ELEVATION_DEG = 5.0  # requirement
NOWCAST_MIN_FORECAST_GHI = 50.0  # W/m², below this the ratio is noise
NOWCAST_MIN_HOURS = 2  # requirement
NOWCAST_DECAY_HOURS = 3.5  # assumption: fade back to the model within 3–4 h
NOWCAST_FACTOR_MIN = 0.1  # requirement
NOWCAST_FACTOR_MAX = 1.5  # requirement
NOWCAST_DIRECT_REDUCE_BELOW = 0.4  # assumption: very diffuse/dark weather
NOWCAST_STALE_HOURS = 2.0  # requirement: frozen > 2 h -> invalid
NOWCAST_NIGHT_MAX_WM2 = 20.0  # requirement: night values above this are invalid


def station_configured(site) -> bool:
    return bool(getattr(getattr(site, "station", None), "ghi_entity", None))


def _as_series(values, index: pd.DatetimeIndex) -> pd.Series | None:
    if values is None:
        return None
    if isinstance(values, pd.Series):
        series = values.copy()
    else:
        array = np.asarray(values, dtype=float)
        if array.size != len(index):
            return None
        series = pd.Series(array, index=index)
    if not isinstance(series.index, pd.DatetimeIndex):
        return None
    if series.index.tz is None:
        series.index = series.index.tz_localize("UTC")
    else:
        series.index = series.index.tz_convert("UTC")
    series = pd.to_numeric(series, errors="coerce")
    series = series[~series.index.duplicated(keep="last")].sort_index()
    return series


def _now_local(site, now: datetime | None) -> pd.Timestamp:
    if now is None:
        return pd.Timestamp(datetime.now(site.tz))
    value = pd.Timestamp(now)
    if value.tzinfo is None:
        return value.tz_localize(site.timezone)
    return value.tz_convert(site.timezone)


def _invalid_report(message: str, *, now_local: pd.Timestamp) -> dict[str, Any]:
    return {
        "status": "invalid",
        "applied": False,
        "ratio": None,
        "hours_used": 0,
        "decay_hours": NOWCAST_DECAY_HOURS,
        "message": message,
        "temperature_c": None,
        "checked_at": now_local.isoformat(),
    }


def apply_nowcast(
    weather: pd.DataFrame,
    site,
    actual_ghi,
    solar_position: pd.DataFrame,
    *,
    now: datetime | None = None,
    actual_temperature=None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Scale the remaining hours of today from measured GHI.

    ``weather`` must contain the forecast ``ghi``/``dni``/``dhi`` columns and
    be indexed in UTC.  ``solar_position`` must contain
    ``apparent_elevation``/``apparent_zenith`` on the same index.
    """

    frame = weather.copy()
    index = pd.DatetimeIndex(frame.index)
    now_local = _now_local(site, now)
    now_utc = now_local.tz_convert("UTC")

    if not station_configured(site):
        return frame, {
            "status": "off",
            "applied": False,
            "ratio": None,
            "hours_used": 0,
            "decay_hours": NOWCAST_DECAY_HOURS,
            "message": "Kein lokaler Einstrahlungssensor konfiguriert.",
            "temperature_c": None,
            "checked_at": now_local.isoformat(),
        }

    source_attrs = (
        dict(actual_ghi.attrs) if isinstance(actual_ghi, pd.Series) else {}
    )
    actual = _as_series(actual_ghi, index)
    if actual is None or actual.dropna().empty:
        return frame, _invalid_report(
            "Der lokale Einstrahlungssensor liefert keine gültigen Werte.",
            now_local=now_local,
        )
    actual = actual.dropna()
    if actual.empty:
        return frame, _invalid_report(
            "Der lokale Einstrahlungssensor liefert keine gültigen Werte.",
            now_local=now_local,
        )

    # Frozen/unavailable: prefer Home Assistant's current ``last_updated``
    # because a sensor may legitimately report the same foggy value for hours.
    # Without that metadata (tests, other callers) the newest history state is
    # the best available staleness signal.
    stale = False
    last_updated_raw = source_attrs.get("last_updated")
    if last_updated_raw:
        try:
            last_updated = pd.Timestamp(last_updated_raw)
            if last_updated.tzinfo is None:
                last_updated = last_updated.tz_localize("UTC")
            else:
                last_updated = last_updated.tz_convert("UTC")
            stale = now_utc - last_updated > pd.Timedelta(hours=NOWCAST_STALE_HOURS)
        except (TypeError, ValueError):
            stale = False
    else:
        last_actual = actual.index.max()
        stale = now_utc - last_actual > pd.Timedelta(hours=NOWCAST_STALE_HOURS)
    if stale:
        return frame, _invalid_report(
            "Der lokale Einstrahlungssensor ist seit über 2 Stunden eingefroren "
            "oder nicht erreichbar.",
            now_local=now_local,
        )

    elevation = pd.to_numeric(
        solar_position.get("apparent_elevation"), errors="coerce"
    ).reindex(index)
    if elevation.dropna().empty:
        elevation = pd.Series(0.0, index=index)
    night_values = actual.reindex(index).where(elevation < 0.0)
    if (night_values > NOWCAST_NIGHT_MAX_WM2).any():
        return frame, _invalid_report(
            "Der lokale Einstrahlungssensor meldet nachts über "
            f"{NOWCAST_NIGHT_MAX_WM2:.0f} W/m² – die Messwerte sind unplausibel.",
            now_local=now_local,
        )

    local = index.tz_convert(site.timezone)
    today = now_local.normalize()
    today_mask = local.normalize() == today
    if not today_mask.any():
        return frame, _invalid_report(
            "Für heute liegen keine Wetterdaten für den Nowcast vor.",
            now_local=now_local,
        )

    # Hourly means of measurement and forecast, only fully elapsed hours since
    # sunrise with meaningful irradiance.
    actual_hourly = actual.resample("1h").mean()
    forecast_hourly = (
        pd.to_numeric(frame["ghi"], errors="coerce")
        .reindex(index)
        .astype(float)
        .resample("1h")
        .mean()
    )
    elevation_hourly = elevation.resample("1h").mean()
    sun_hourly = elevation_hourly > NOWCAST_MIN_SUN_ELEVATION_DEG
    hour_index = forecast_hourly.index.tz_convert(site.timezone)
    elapsed = pd.Series(
        (forecast_hourly.index + pd.Timedelta(hours=1)) <= now_utc,
        index=forecast_hourly.index,
    )
    candidates = (
        sun_hourly
        & (forecast_hourly > NOWCAST_MIN_FORECAST_GHI)
        & elapsed
        & pd.Series(hour_index.normalize() == today, index=forecast_hourly.index)
    )
    forecast_values = forecast_hourly.where(candidates).dropna()
    measured_values = actual_hourly.reindex(forecast_values.index)
    valid = measured_values.notna() & (forecast_values > 0)
    hours_used = int(valid.sum())
    if hours_used < NOWCAST_MIN_HOURS:
        return frame, {
            "status": "insufficient",
            "applied": False,
            "ratio": None,
            "hours_used": hours_used,
            "decay_hours": NOWCAST_DECAY_HOURS,
            "message": (
                "Noch zu wenige sonnige Messstunden für den lokalen Abgleich "
                f"({hours_used} von mindestens {NOWCAST_MIN_HOURS})."
            ),
            "temperature_c": _last_number(actual_temperature, index),
            "checked_at": now_local.isoformat(),
        }

    ratios = (measured_values[valid] / forecast_values[valid]).replace(
        [np.inf, -np.inf], np.nan
    ).dropna()
    if ratios.empty:
        return frame, _invalid_report(
            "Aus den Messwerten ließ sich kein Strahlungsverhältnis bilden.",
            now_local=now_local,
        )
    ratio = float(np.median(ratios))
    ratio = float(np.clip(ratio, NOWCAST_FACTOR_MIN, NOWCAST_FACTOR_MAX))

    # Apply only to the remaining quarter-hour steps of today.
    future = (index >= now_utc) & today_mask
    if not future.any():
        return frame, {
            "status": "ok",
            "applied": False,
            "ratio": round(ratio, 3),
            "hours_used": hours_used,
            "decay_hours": NOWCAST_DECAY_HOURS,
            "message": "Für heute sind keine Stunden mehr zu korrigieren.",
            "temperature_c": _last_number(actual_temperature, index),
            "checked_at": now_local.isoformat(),
        }

    elapsed_hours = (
        (index - now_utc).total_seconds() / 3600.0
    )
    decay = np.clip(elapsed_hours / NOWCAST_DECAY_HOURS, 0.0, 1.0)
    factors = np.clip(
        ratio + (1.0 - ratio) * decay,
        NOWCAST_FACTOR_MIN,
        NOWCAST_FACTOR_MAX,
    )
    factor_series = pd.Series(factors, index=index).where(future, 1.0)

    old_ghi = pd.to_numeric(frame["ghi"], errors="coerce").fillna(0.0).clip(lower=0.0)
    new_ghi = (old_ghi * factor_series).clip(lower=0.0)
    old_dni = (
        pd.to_numeric(frame.get("dni"), errors="coerce").fillna(0.0).clip(lower=0.0)
        if "dni" in frame.columns
        else pd.Series(0.0, index=index)
    )
    zenith = pd.to_numeric(
        solar_position.get("apparent_zenith"), errors="coerce"
    ).reindex(index)
    cos_zenith = np.cos(np.deg2rad(zenith)).clip(lower=0.0, upper=1.0)

    if ratio < NOWCAST_DIRECT_REDUCE_BELOW:
        # Very little light: treat the remaining hours as almost fully
        # diffuse, otherwise a single surviving beam component would still
        # produce an unrealistic POA spike.
        new_dni = pd.Series(0.0, index=index)
        new_dhi = new_ghi.copy()
    else:
        new_dni = old_dni * factor_series
        new_dhi = (new_ghi - new_dni * cos_zenith).clip(lower=0.0, upper=new_ghi)

    frame["ghi"] = new_ghi
    frame["dni"] = new_dni
    frame["dhi"] = new_dhi
    for column in ("ghi_min", "ghi_max"):
        if column in frame.columns:
            values = pd.to_numeric(frame[column], errors="coerce").fillna(new_ghi)
            frame[column] = (values * factor_series).clip(lower=0.0)

    applied = bool((future & (np.abs(factor_series - 1.0) > 1e-6)).any())
    return frame, {
        "status": "ok",
        "applied": applied,
        "ratio": round(ratio, 3),
        "hours_used": hours_used,
        "decay_hours": NOWCAST_DECAY_HOURS,
        "factor_now": round(float(factor_series[future].iloc[0]), 3),
        "message": (
            f"Lokaler Sensor: {ratio * 100:.0f} % der prognostizierten "
            f"Einstrahlung, Korrektur läuft über {NOWCAST_DECAY_HOURS:g} h aus."
            if applied
            else "Lokaler Sensor bestätigt die Prognose."
        ),
        "temperature_c": _last_number(actual_temperature, index),
        "checked_at": now_local.isoformat(),
    }


def _last_number(values, index: pd.DatetimeIndex) -> float | None:
    series = _as_series(values, index)
    if series is None:
        return None
    valid = series.dropna()
    return round(float(valid.iloc[-1]), 1) if not valid.empty else None

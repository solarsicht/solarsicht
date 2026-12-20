"""Open-Meteo weather client for SolarSicht.

The client requests 15-minute data where the model provides it and falls
back to hourly values (shifted to the centre of the averaging interval)
otherwise.  An ensemble request supplies a 10/90 % GHI band.  All requests
use a small on-disk cache with a 30 minute lifetime and require no API key.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd

from .weather_models import (
    DEFAULT_WEATHER_MODEL,
    SHORT_RANGE_WEATHER_MODELS,
    VALID_WEATHER_MODELS,
    WEATHER_MODEL_DETAILS,
    WEATHER_MODEL_FALLBACK,
    normalize_weather_model,
)

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HISTORICAL_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"
ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"

# Blend the regional model into the seamless fallback during its last hours.
# A three-hour ramp avoids a visible step in the 7-day preview without hiding
# the high-resolution forecast where it is still available.
WEATHER_MODEL_BLEND_HOURS = 3

CACHE_TTL_SECONDS = 30 * 60
REQUEST_TIMEOUT = 25.0
RETRIES = 3

HOURLY_FIELDS = {
    "shortwave_radiation": "ghi",
    "direct_normal_irradiance": "dni",
    "diffuse_radiation": "dhi",
    "temperature_2m": "temp_air",
    "relative_humidity_2m": "relative_humidity",
    "precipitation": "precipitation",
    "wind_speed_10m": "wind_speed",
    "weather_code": "weather_code",
    "snowfall": "snowfall_cm",
    "snow_depth": "snow_depth_m",
    "cloud_cover": "cloud_cover",
    # High-fog (Hochnebel) diagnostics.  Open-Meteo returns null for model
    # combinations that do not provide a variable; the fog module treats
    # missing values explicitly.
    "cloud_cover_low": "cloud_cover_low",
    "cloud_cover_mid": "cloud_cover_mid",
    "cloud_cover_high": "cloud_cover_high",
    "visibility": "visibility",
    "temperature_850hPa": "temp_850",
    "temperature_925hPa": "temp_925",
    "boundary_layer_height": "boundary_layer_height",
    "dew_point_2m": "dew_point",
}

MINUTELY_FIELDS = {
    "shortwave_radiation": "ghi",
    "direct_normal_irradiance": "dni",
    "diffuse_radiation": "dhi",
    "temperature_2m": "temp_air",
    "relative_humidity_2m": "relative_humidity",
    "precipitation": "precipitation",
    "wind_speed_10m": "wind_speed",
    # weather_code deliberately hourly only: minutely_15 often returns it
    # empty, and zero-filled gaps would override the real hourly codes.
}

RADIATION_COLUMNS = ("ghi", "dni", "dhi")
OUTPUT_COLUMNS = [
    "ghi",
    "dni",
    "dhi",
    "temp_air",
    "wind_speed",
    "relative_humidity",
    "precipitation",
    "snowfall_cm",
    "snow_depth_m",
    "weather_code",
    "cloud_cover_low",
    "cloud_cover_mid",
    "cloud_cover_high",
    "visibility",
    "temp_850",
    "temp_925",
    "boundary_layer_height",
    "dew_point",
    "ghi_min",
    "ghi_max",
]


def _cache_dir() -> Path:
    configured = os.environ.get("SOLARSICHT_CACHE_DIR")
    if configured:
        path = Path(configured)
    else:
        path = Path(__file__).resolve().parents[1] / ".cache" / "weather"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_key(url: str, params: dict[str, Any]) -> str:
    payload = url + "?" + json.dumps(params, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _read_cache(path: Path) -> dict[str, Any] | None:
    try:
        if path.exists() and time.time() - path.stat().st_mtime < CACHE_TTL_SECONDS:
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return None


def _write_cache(path: Path, payload: dict[str, Any]) -> None:
    try:
        path.write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        pass


def _get_json(client: httpx.Client, url: str, params: dict[str, Any]) -> dict[str, Any]:
    """GET with cache and retry.  4xx errors are not retried."""

    cache_path = _cache_dir() / f"{_cache_key(url, params)}.json"
    cached = _read_cache(cache_path)
    if cached is not None:
        return cached

    last_error: Exception | None = None
    for attempt in range(RETRIES):
        try:
            response = client.get(url, params=params)
            if response.status_code == 429:
                response.raise_for_status()
            if 400 <= response.status_code < 500 and response.status_code != 429:
                response.raise_for_status()
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("error"):
                reason = payload.get("reason") if isinstance(payload, dict) else None
                raise ValueError(f"Open-Meteo error: {reason or 'invalid response'}")
            _write_cache(cache_path, payload)
            return payload
        except (httpx.HTTPError, ValueError) as exc:
            last_error = exc
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status is not None and 400 <= status < 500 and status != 429:
                break
            if attempt < RETRIES - 1:
                time.sleep(0.5 * (2**attempt))
    raise RuntimeError(f"Open-Meteo request failed: {last_error}") from last_error


def _column_map(block: dict[str, Any]) -> dict[str, str]:
    available = {key for key in block if key != "time"}
    return {source: target for source, target in HOURLY_FIELDS.items() if source in available}


def _parse_times(values, timezone: str) -> pd.DatetimeIndex:
    """Parse Open-Meteo local timestamps and convert them to UTC."""

    index = pd.DatetimeIndex(pd.to_datetime(values))
    if index.tz is None:
        index = index.tz_localize(
            timezone, ambiguous="infer", nonexistent="shift_forward"
        )
    else:
        index = index.tz_convert("UTC")
    return index.tz_convert("UTC")


def _block_frame(
    block: dict[str, Any] | None,
    mapping: dict[str, str],
    shift_minutes: float,
    timezone: str,
) -> pd.DataFrame | None:
    if not isinstance(block, dict) or "time" not in block or not block["time"]:
        return None
    index = _parse_times(block["time"], timezone)
    data: dict[str, Any] = {}
    for source, target in mapping.items():
        if source in block:
            data[target] = block[source]
    if not data:
        return None
    frame = pd.DataFrame(data, index=index)
    frame = frame[~frame.index.duplicated(keep="first")].sort_index()
    # Open-Meteo radiation values are the mean of the PRECEDING interval
    # (the 13:00 value covers 12:00-13:00).  Move them back to the interval
    # centre.  All other variables are instantaneous and keep their stamp.
    # Fix 19.12.2026: the shift was added instead of subtracted, which put
    # the whole irradiance curve one hour late (hourly data).
    radiation = [column for column in frame.columns if column in RADIATION_COLUMNS]
    if radiation and shift_minutes:
        shifted = frame[radiation].copy()
        shifted.index = shifted.index - pd.Timedelta(minutes=shift_minutes)
        others = frame.drop(columns=radiation)
        frame = pd.concat([others, shifted], axis=1).sort_index()
    return frame


def _to_target(
    frame: pd.DataFrame | None,
    target: pd.DatetimeIndex,
    extrapolate: bool = True,
) -> pd.DataFrame | None:
    if frame is None or frame.empty:
        return None
    result = pd.DataFrame(index=target)
    for column in frame.columns:
        series = frame[column].reindex(target)
        if column == "weather_code":
            filled = series.ffill().bfill()
            result[column] = filled.fillna(0).round().astype(int)
        else:
            # Only fill gaps inside the source range for data whose time
            # coverage may be shorter than the forecast (ensemble API).
            filled = series.interpolate(method="time", limit_area="inside")
            if extrapolate:
                filled = filled.ffill().bfill()
            result[column] = filled
    return result


def _ensemble_quantiles(
    site,
    past_days: int,
    forecast_days: int,
    target: pd.DatetimeIndex,
) -> tuple[pd.Series, pd.Series] | None:
    """10/90 % GHI quantiles from the Open-Meteo ensemble API, if available."""

    models = ["icon_seamless", "ecmwf_ifs025"]
    for model in models:
        params = {
            "latitude": site.latitude,
            "longitude": site.longitude,
            "elevation": site.elevation,
            "timezone": site.timezone,
            "past_days": past_days,
            "forecast_days": forecast_days,
            "hourly": "shortwave_radiation",
            "models": model,
        }
        try:
            with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
                payload = _get_json(client, ENSEMBLE_URL, params)
            hourly = payload.get("hourly") or {}
            if not hourly or "time" not in hourly:
                continue
            index = _parse_times(hourly["time"], site.timezone)
            member_columns = [
                key for key in hourly if key.startswith("shortwave_radiation")
            ]
            if not member_columns:
                continue
            frame = pd.DataFrame({key: hourly[key] for key in member_columns}, index=index)
            frame = frame.dropna(axis=1, how="all")
            if frame.empty:
                continue
            quantiles = frame.quantile([0.1, 0.9], axis=1).T
            quantiles.columns = ["ghi_min", "ghi_max"]
            # Preceding-hour means -> interval centre (fix 19.12.2026, was +30).
            quantiles.index = quantiles.index - pd.Timedelta(minutes=30)
            quantiles = _to_target(quantiles, target, extrapolate=False)
            if quantiles is None:
                continue
            if quantiles["ghi_min"].notna().sum() < max(4, len(target) // 10):
                continue
            return (
                quantiles["ghi_min"].clip(lower=0).astype(float),
                quantiles["ghi_max"].clip(lower=0).astype(float),
            )
        except (RuntimeError, ValueError, httpx.HTTPError):
            continue
    return None


def _cloud_band(ghi: pd.Series, cloud_cover: pd.Series | None) -> tuple[pd.Series, pd.Series]:
    """Fallback variability band: +/- up to 25 % with a cloud heuristic."""

    if cloud_cover is None:
        spread = pd.Series(0.25, index=ghi.index)
    else:
        cloud = (cloud_cover.reindex(ghi.index).interpolate(limit_direction="both").fillna(50) / 100.0)
        cloud = cloud.clip(0.0, 1.0)
        # Clear and fully overcast skies are more predictable, broken cloud
        # cover is the uncertain case.
        spread = 0.10 + 0.15 * (4.0 * cloud * (1.0 - cloud))
    spread = spread.clip(0.10, 0.25)
    lower = (ghi * (1.0 - spread)).clip(lower=0.0)
    upper = (ghi * (1.0 + spread)).clip(lower=0.0)
    return lower, upper


FOG_VARIABLE_KEYS = frozenset(
    {
        "cloud_cover_low",
        "cloud_cover_mid",
        "cloud_cover_high",
        "visibility",
        "temperature_850hPa",
        "temperature_925hPa",
        "boundary_layer_height",
        "dew_point_2m",
    }
)


def _forecast_params(
    site,
    past_days: int,
    forecast_days: int,
    include_minutely: bool,
    *,
    model: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    include_fog: bool = True,
) -> dict[str, Any]:
    hourly_fields = [
        key for key in HOURLY_FIELDS if include_fog or key not in FOG_VARIABLE_KEYS
    ]
    params: dict[str, Any] = {
        "latitude": site.latitude,
        "longitude": site.longitude,
        "elevation": site.elevation,
        "timezone": site.timezone,
        "wind_speed_unit": "ms",
        "hourly": ",".join(hourly_fields),
    }
    if start_date and end_date:
        params["start_date"] = str(start_date)[:10]
        params["end_date"] = str(end_date)[:10]
    else:
        params["past_days"] = past_days
        params["forecast_days"] = forecast_days
    if include_minutely:
        params["minutely_15"] = ",".join(MINUTELY_FIELDS.keys())
    selected = normalize_weather_model(
        model if model is not None else getattr(site.model, "weather_model", None)
    )
    if selected != DEFAULT_WEATHER_MODEL:
        params["models"] = selected
    return params


def _payload_has_radiation(payload: dict[str, Any] | None) -> bool:
    """True if the response contains usable short-wave radiation.

    Some model combinations omit ``shortwave_radiation`` (or return only
    ``null``).  Looking at both hourly and 15-minutely blocks catches that
    before a forecast made of zeros reaches the engine.
    """

    if not isinstance(payload, dict):
        return False
    for block_name in ("hourly", "minutely_15"):
        block = payload.get(block_name) or {}
        for key, values in block.items():
            if not str(key).startswith(
                ("shortwave_radiation", "direct_normal_irradiance", "diffuse_radiation")
            ):
                continue
            if not isinstance(values, (list, tuple)):
                continue
            for value in values:
                try:
                    if value is not None and float(value) > 0.1:
                        return True
                except (TypeError, ValueError):
                    continue
    return False


def _payload_index(payload: dict[str, Any], site) -> pd.DatetimeIndex | None:
    hourly = payload.get("hourly") or {}
    minutely = payload.get("minutely_15") or {}
    indices = []
    if hourly.get("time"):
        indices.append(_parse_times(hourly["time"], site.timezone))
    if minutely.get("time"):
        indices.append(_parse_times(minutely["time"], site.timezone))
    if not indices:
        return None
    # Radiation is moved back to the interval centre (up to 30 min).
    start = min(index.min() for index in indices) - pd.Timedelta(minutes=30)
    end = max(index.max() for index in indices)
    if hourly.get("time") and (
        not minutely.get("time")
        or _parse_times(hourly["time"], site.timezone).max()
        >= _parse_times(minutely["time"], site.timezone).max()
    ):
        end = max(
            end,
            _parse_times(hourly["time"], site.timezone).max()
            + pd.Timedelta(minutes=45),
        )
    return pd.date_range(start=start.floor("15min"), end=end, freq="15min")


def _payload_raw_frame(
    payload: dict[str, Any], site, target: pd.DatetimeIndex
) -> pd.DataFrame | None:
    """Extract one payload into a target grid without filling across gaps.

    Leaving NaNs outside the source range is important for the seamless
    fallback: otherwise a two-day regional model would be extended with its
    last value over the whole seven-day preview.
    """

    hourly_block = payload.get("hourly") or {}
    minutely_block = payload.get("minutely_15") or {}
    hourly_map = _column_map(hourly_block)
    minutely_map = {
        source: target_name
        for source, target_name in MINUTELY_FIELDS.items()
        if source in minutely_block
    }
    hourly = _block_frame(
        hourly_block, hourly_map, shift_minutes=30.0, timezone=site.timezone
    )
    minutely = _block_frame(
        minutely_block, minutely_map, shift_minutes=7.5, timezone=site.timezone
    )
    if hourly is None and minutely is None:
        return None

    frame = pd.DataFrame(index=target)
    all_columns = set(hourly.columns if hourly is not None else []) | set(
        minutely.columns if minutely is not None else []
    )
    for column in all_columns:
        values = pd.Series(np.nan, index=target, dtype=float)
        sources = [
            part
            for part in (minutely, hourly)
            if part is not None and column in part.columns
        ]
        for part in sources:
            source = part[column].dropna()
            if column == "weather_code":
                series = source.reindex(target)
            else:
                # Interpolate on the union of source and target stamps: source
                # points off the 15-minute grid (e.g. shifted 15-minute
                # radiation at hh:52:30) must not be dropped.
                source = source.astype(float)
                series = (
                    source.reindex(source.index.union(target))
                    .interpolate(method="time", limit_area="inside")
                    .reindex(target)
                )
            values = values.combine_first(series)
        frame[column] = values
    return frame if not frame.empty else None


def _merge_primary_fallback(
    primary: pd.DataFrame,
    fallback: pd.DataFrame,
    blend_hours: float = WEATHER_MODEL_BLEND_HOURS,
) -> pd.DataFrame:
    """Fill missing tail of a short-range model and soften the transition."""

    if primary is None or primary.empty:
        return fallback.copy()
    if fallback is None or fallback.empty:
        return primary.copy()

    index = primary.index.union(fallback.index)
    merged = pd.DataFrame(index=index)
    for column in sorted(set(primary.columns) | set(fallback.columns)):
        first = primary[column].reindex(index) if column in primary else None
        second = fallback[column].reindex(index) if column in fallback else None
        if first is None:
            merged[column] = second
            continue
        if second is None:
            merged[column] = first
            continue
        if column == "weather_code":
            merged[column] = first.combine_first(second)
            continue

        result = first.combine_first(second)
        last_valid = first.last_valid_index()
        if last_valid is not None and second.notna().any():
            start = last_valid - pd.Timedelta(hours=float(blend_hours))
            window = index[(index >= start) & (index <= last_valid)]
            if len(window) >= 2:
                weight = np.linspace(0.0, 1.0, len(window))
                blended = (
                    first.reindex(window).to_numpy(dtype=float) * (1.0 - weight)
                    + second.reindex(window).to_numpy(dtype=float) * weight
                )
                result.loc[window] = blended
        merged[column] = result
    return merged


def _finalize_frame(
    frame: pd.DataFrame,
    site,
    target: pd.DatetimeIndex,
    past_days: int,
    forecast_days: int,
    *,
    include_ensemble: bool = True,
) -> pd.DataFrame:
    """Normalise columns and add the minimum/maximum radiation band."""

    frame = frame.reindex(target)
    # ``snow_depth`` is optional per model.  Remember whether the payload
    # really delivered it before the missing values are filled with 0; the
    # engine uses this flag for its snow-balance fallback.
    snow_depth_available = (
        "snow_depth_m" in frame.columns
        and bool(
            pd.to_numeric(frame["snow_depth_m"], errors="coerce").notna().any()
        )
    )
    for column in RADIATION_COLUMNS:
        if column not in frame:
            frame[column] = np.nan
        frame[column] = frame[column].astype(float).clip(lower=0).fillna(0.0)
    if "temp_air" not in frame:
        frame["temp_air"] = 10.0
    frame["temp_air"] = (
        frame["temp_air"].astype(float).interpolate(limit_direction="both").fillna(10.0)
    )
    if "wind_speed" not in frame:
        frame["wind_speed"] = 0.0
    frame["wind_speed"] = (
        frame["wind_speed"].astype(float).clip(lower=0).fillna(0.0)
    )
    if "relative_humidity" not in frame:
        frame["relative_humidity"] = 50.0
    frame["relative_humidity"] = (
        frame["relative_humidity"]
        .astype(float)
        .interpolate(limit_direction="both")
        .fillna(50.0)
        .clip(0, 100)
    )
    for column in ("precipitation", "snowfall_cm", "snow_depth_m"):
        if column not in frame:
            frame[column] = 0.0
        frame[column] = frame[column].astype(float).clip(lower=0).fillna(0.0)
    if "weather_code" not in frame:
        frame["weather_code"] = 0
    frame["weather_code"] = (
        frame["weather_code"].interpolate(limit_direction="both").fillna(0).round().astype(int)
    )
    if "cloud_cover" not in frame:
        frame["cloud_cover"] = np.nan
    frame["cloud_cover"] = frame["cloud_cover"].astype(float).clip(0, 100)
    for column in (
        "cloud_cover_low",
        "cloud_cover_mid",
        "cloud_cover_high",
    ):
        if column not in frame:
            frame[column] = np.nan
        frame[column] = frame[column].astype(float).clip(0, 100)
    for column in (
        "visibility",
        "temp_850",
        "temp_925",
        "boundary_layer_height",
        "dew_point",
    ):
        if column not in frame:
            frame[column] = np.nan
        frame[column] = frame[column].astype(float)

    # Variability band: ensemble first, cloud heuristic second.
    ensemble = (
        _ensemble_quantiles(site, past_days, forecast_days, target)
        if include_ensemble
        else None
    )
    fallback_min, fallback_max = _cloud_band(frame["ghi"], frame["cloud_cover"])
    if ensemble is not None:
        band_min, band_max = ensemble
        frame["ghi_min"] = band_min.reindex(target).interpolate(
            method="time", limit_area="inside"
        )
        frame["ghi_max"] = band_max.reindex(target).interpolate(
            method="time", limit_area="inside"
        )
        frame["ghi_min"] = frame["ghi_min"].where(
            frame["ghi_min"].notna(), fallback_min
        )
        frame["ghi_max"] = frame["ghi_max"].where(
            frame["ghi_max"].notna(), fallback_max
        )
    else:
        frame["ghi_min"] = fallback_min
        frame["ghi_max"] = fallback_max
    frame["ghi_min"] = np.minimum(frame["ghi_min"], frame["ghi_max"]).clip(lower=0.0)
    frame["ghi_max"] = frame["ghi_max"].clip(lower=0.0)

    frame = frame[OUTPUT_COLUMNS].sort_index()
    frame.index.name = "timestamp"
    frame.attrs["snow_depth_available"] = bool(snow_depth_available)
    return frame


def _request_payload(
    client: httpx.Client,
    url: str,
    site,
    *,
    model: str,
    past_days: int,
    forecast_days: int,
    include_minutely: bool,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Request the forecast, degrading optional fields if necessary.

    A model that does not know a fog variable, or one that does not offer
    ``minutely_15``, must not break the whole forecast.  We therefore try the
    full request first and then drop optional parts one by one.  The radiation
    fields themselves are never dropped.
    """

    def request(*, minutely: bool, fog: bool) -> dict[str, Any]:
        params = _forecast_params(
            site,
            past_days,
            forecast_days,
            minutely,
            model=model,
            start_date=start_date,
            end_date=end_date,
            include_fog=fog,
        )
        if url == HISTORICAL_FORECAST_URL:
            # Explicit ``models=`` is part of the evaluation contract,
            # including best_match (the normal app request omits the default).
            params["models"] = model
        return _get_json(client, url, params)

    try:
        return request(minutely=include_minutely, fog=True)
    except RuntimeError:
        if include_minutely:
            # Older models / variables may not offer minutely_15 at all.
            try:
                return request(minutely=False, fog=True)
            except RuntimeError:
                pass
        # Some model combinations reject a fog variable with HTTP 400.
        return request(minutely=False, fog=False)


def _model_payload(
    client: httpx.Client,
    url: str,
    site,
    model: str,
    *,
    past_days: int,
    forecast_days: int,
    include_minutely: bool = True,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    try:
        payload = _request_payload(
            client,
            url,
            site,
            model=model,
            past_days=past_days,
            forecast_days=forecast_days,
            include_minutely=include_minutely,
            start_date=start_date,
            end_date=end_date,
        )
    except (RuntimeError, httpx.HTTPError) as exc:
        return None, str(exc)
    if not _payload_has_radiation(payload):
        return None, "keine Strahlung im Modell"
    return payload, None


def fetch_weather(
    site,
    past_days: int = 7,
    forecast_days: int = 8,
) -> pd.DataFrame:
    """Fetch a 15-minute weather frame (UTC) for *site*.

    Returns a DataFrame with a tz-aware UTC ``DatetimeIndex`` and the
    columns ``ghi, dni, dhi, temp_air, wind_speed, relative_humidity,
    precipitation, snowfall_cm, snow_depth_m, weather_code, ghi_min,
    ghi_max``.  Short-range models are blended into ``icon_seamless`` after
    their horizon; if a model has no radiation, ``best_match`` is used and the
    fallback is reported in ``frame.attrs`` (and later in the API payload).
    """

    if past_days < 0 or forecast_days < 1:
        raise ValueError("past_days must be >= 0 and forecast_days >= 1")

    requested = normalize_weather_model(
        getattr(site.model, "weather_model", DEFAULT_WEATHER_MODEL)
    )
    used = requested
    fill_model: str | None = None
    note: str | None = None
    fallback_reason: str | None = None
    merge_target: pd.DatetimeIndex | None = None

    with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        primary, primary_error = _model_payload(
            client,
            FORECAST_URL,
            site,
            requested,
            past_days=past_days,
            forecast_days=forecast_days,
        )
        if primary is None:
            used = DEFAULT_WEATHER_MODEL
            fallback_reason = primary_error or "keine nutzbaren Wetterdaten"
            primary, fallback_error = _model_payload(
                client,
                FORECAST_URL,
                site,
                DEFAULT_WEATHER_MODEL,
                past_days=past_days,
                forecast_days=forecast_days,
            )
            if primary is None:
                raise RuntimeError(
                    "Open-Meteo lieferte keine nutzbaren Wetterdaten: "
                    + (fallback_error or fallback_reason)
                )
            note = (
                f"{requested} liefert keine nutzbaren Wetterdaten – "
                f"best_match wird verwendet ({fallback_reason})."
            )

        fallback_frame = None
        if used in SHORT_RANGE_WEATHER_MODELS:
            fill_model = WEATHER_MODEL_FALLBACK
            fill_payload, fill_error = _model_payload(
                client,
                FORECAST_URL,
                site,
                fill_model,
                past_days=past_days,
                forecast_days=forecast_days,
            )
            if fill_payload is None:
                fill_model = DEFAULT_WEATHER_MODEL
                fill_payload, fill_error = _model_payload(
                    client,
                    FORECAST_URL,
                    site,
                    fill_model,
                    past_days=past_days,
                    forecast_days=forecast_days,
                )
            if fill_payload is not None:
                primary_target = _payload_index(primary, site)
                fill_target = _payload_index(fill_payload, site)
                if primary_target is None:
                    target = fill_target
                elif fill_target is None:
                    target = primary_target
                else:
                    # Use the union so a short model that returns only two
                    # days of timestamps cannot truncate the 7-day preview.
                    target = primary_target.union(fill_target)
                if target is None:
                    raise RuntimeError("Open-Meteo response contained no usable weather data")
                merge_target = target
                primary_frame = _payload_raw_frame(primary, site, target)
                fallback_frame = _payload_raw_frame(fill_payload, site, target)
                note = (
                    f"{used} reicht nur rund "
                    f"{int(WEATHER_MODEL_DETAILS.get(used, {}).get('horizon_days', 3))} Tage – "
                    f"danach wird nahtlos mit {fill_model} aufgefüllt."
                )
            else:
                note = (
                    f"{used} liefert nur Kurzfristdaten; das Auffüllen mit "
                    f"{fill_model} ist fehlgeschlagen ({fill_error})."
                )

    target = merge_target
    if target is None:
        target = _payload_index(primary, site)
    if target is None:
        raise RuntimeError("Open-Meteo response contained no usable weather data")
    primary_frame = _payload_raw_frame(primary, site, target)
    if primary_frame is None:
        raise RuntimeError("Open-Meteo response contained no usable weather data")
    if fallback_frame is not None:
        frame = _merge_primary_fallback(primary_frame, fallback_frame)
    else:
        frame = primary_frame
    frame = _finalize_frame(frame, site, target, past_days, forecast_days)

    # ``weather_model`` metadata is copied into the forecast payload by the
    # engine so the UI and API clients can see whether a fallback was used.
    frame.attrs.update(
        {
            "weather_model_requested": requested,
            "weather_model_used": used,
            "weather_model_fill": fill_model,
            "weather_model_fallback": used if used != requested else None,
            "weather_model_note": note,
            "weather_valid_models": list(VALID_WEATHER_MODELS),
        }
    )
    return frame


def fetch_historical_weather(
    site,
    start,
    end,
    model: str,
) -> pd.DataFrame:
    """Fetch hourly historical forecasts for the model evaluation tool.

    The Historical Forecast API is deliberately requested with exactly one
    model.  It is not silently topped up: the evaluation must show which days
    a short-range model really covered.
    """

    selected = normalize_weather_model(model)
    with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        payload, error = _model_payload(
            client,
            HISTORICAL_FORECAST_URL,
            site,
            selected,
            past_days=0,
            forecast_days=1,
            include_minutely=False,
            start_date=str(start)[:10],
            end_date=str(end)[:10],
        )
    if payload is None:
        raise RuntimeError(f"Open-Meteo Historical Forecast ({selected}): {error}")

    target = _payload_index(payload, site)
    if target is None:
        raise RuntimeError("Open-Meteo response contained no usable weather data")
    raw = _payload_raw_frame(payload, site, target)
    if raw is None:
        raise RuntimeError("Open-Meteo response contained no usable weather data")
    frame = _finalize_frame(
        raw,
        site,
        target,
        0,
        1,
        include_ensemble=False,
    )
    snow_depth_available = frame.attrs.get("snow_depth_available")
    frame = frame.loc[frame[["ghi", "dni", "dhi"]].sum(axis=1) > 0]
    if snow_depth_available is not None:
        # Keep the optional-field flag across the row filtering.
        frame.attrs["snow_depth_available"] = bool(snow_depth_available)
    frame.attrs.update(
        {
            "weather_model_requested": selected,
            "weather_model_used": selected,
            "weather_model_fill": None,
            "weather_model_fallback": None,
            "weather_model_note": None,
        }
    )
    return frame

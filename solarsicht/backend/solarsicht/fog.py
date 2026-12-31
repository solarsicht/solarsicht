"""High-fog (Hochnebel) detection for the next 48 hours.

The real-world problem this module addresses: during a winter inversion the
weather models often predict a sunny day while a shallow high-fog layer keeps
the global irradiance at 30–80 W/m².  The forecast is then several times too
high.

The indicator is deliberately simple and transparent.  Every threshold is a
named assumption, so the behaviour can be reviewed and tuned without reading
undocumented magic numbers:

* inversion: T at 850 hPa (fallback 925 hPa) minus T at 2 m,
* high relative humidity,
* weak 10 m wind,
* high low-cloud cover **or** low horizontal visibility,
* stronger weight from October to February,
* or the weather model's own fog code (WMO 45/48).

Only today and tomorrow (the next 48 hours) are corrected.  A foggy hour is
capped at 15–30 % of the clear-sky GHI and the direct share is removed.  The
correction never raises the model value.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

# --- Named assumptions / thresholds -------------------------------------
# Inversions of +2 K are weak, +5 K is a pronounced winter inversion.  The
# 850 hPa level is the standard free-atmosphere level used by Open-Meteo;
# 925 hPa is only a fallback for models without 850 hPa.
FOG_INVERSION_WEAK_K = 2.0
FOG_INVERSION_STRONG_K = 5.0
# Fog needs near-saturated air.  The ramp starts at 80 % so that 90 % is
# already a full score; below 80 % the indicator is zero.
FOG_RH_RAMP_MIN_PCT = 80.0
FOG_RH_FULL_PCT = 90.0
# Calm air is required for a stable inversion.  3 m/s is the full score,
# 6 m/s fades the indicator out.
FOG_WIND_WEAK_MS = 3.0
FOG_WIND_STRONG_MS = 6.0
# Low stratus/fog is represented by cloud_cover_low.  40 % starts the ramp,
# 80 % is a full score.  Visibility is an alternative signal (Open-Meteo
# only provides it for some models): <= 1 km is dense fog, >= 5 km is clear.
FOG_LOW_CLOUD_RAMP_PCT = 40.0
FOG_LOW_CLOUD_FULL_PCT = 80.0
FOG_VISIBILITY_LOW_M = 1_000.0
FOG_VISIBILITY_CLEAR_M = 5_000.0
# Assumption: a combined score of 0.55 is "high fog likely".  It is reached
# by a weak inversion with saturated air and calm wind, even when the cloud
# signal is only moderately developed.
FOG_INDICATOR_THRESHOLD = 0.55
# Assumption: a fully developed high-fog layer still lets 15 % of the
# clear-sky GHI through, a marginal case 30 %.  Measurements in the
# Waldviertel were 30–80 W/m² at a clear-sky value of several hundred W/m².
FOG_GHI_SHARE_STRONG = 0.15
FOG_GHI_SHARE_WEAK = 0.30
FOG_MAX_FORECAST_HOURS = 48.0
# Season weight: high fog is a classic October–February phenomenon.  The
# shoulder months keep some weight, summer mornings are much rarer.
FOG_SEASON_WEIGHTS = {
    1: 1.0,
    2: 1.0,
    3: 0.80,
    4: 0.55,
    5: 0.45,
    6: 0.45,
    7: 0.45,
    8: 0.50,
    9: 0.75,
    10: 1.0,
    11: 1.0,
    12: 1.0,
}
FOG_DAYTIME_ELEVATION_DEG = 5.0
# WMO codes 45 (fog) and 48 (depositing rime fog) mean that the weather model
# itself expects fog.  The model's own radiation is then usually still far too
# optimistic (it dissolves the layer too early), so the hour counts as a fog
# hour even without the inversion signal.  Score 0.8 = clearly above the
# threshold, the GHI share then ends near 18 % of clear sky.
FOG_MODEL_CODES = (45, 48)
FOG_MODEL_CODE_SCORE = 0.8
# (The code only counts with near-saturated air, see fog_indicator.)


def _number_column(weather: pd.DataFrame, names: tuple[str, ...]) -> pd.Series | None:
    """First available numeric column, aligned to the weather index."""

    for name in names:
        if name in weather.columns:
            series = pd.to_numeric(weather[name], errors="coerce")
            if series.notna().any():
                return series.astype(float)
    return None


def _rising(values: pd.Series | None, low: float, high: float) -> pd.Series:
    if values is None:
        return pd.Series(0.0, index=values.index if values is not None else [])
    return ((values - low) / max(high - low, 1e-9)).clip(0.0, 1.0)


def _falling(values: pd.Series | None, high: float, low: float) -> pd.Series:
    if values is None:
        return pd.Series(0.0, index=values.index if values is not None else [])
    return ((high - values) / max(high - low, 1e-9)).clip(0.0, 1.0)


def fog_indicator(weather: pd.DataFrame) -> tuple[pd.Series, pd.DataFrame]:
    """Return (indicator 0…1, transparent component frame).

    Missing optional variables are handled explicitly: if neither low cloud
    nor visibility is available at all, the cloud/visibility criterion is
    treated as "unknown" and does not suppress a clear inversion signal.  If
    either variable is present, it is used; a present but sunny low-cloud
    value therefore prevents a false fog reduction.
    """

    index = pd.DatetimeIndex(weather.index)
    temp_850 = _number_column(weather, ("temp_850", "temperature_850hPa"))
    temp_925 = _number_column(weather, ("temp_925", "temperature_925hPa"))
    temp_2m = _number_column(weather, ("temp_air", "temperature_2m"))
    humidity = _number_column(weather, ("relative_humidity", "relative_humidity_2m"))
    wind = _number_column(weather, ("wind_speed", "wind_speed_10m"))
    low_cloud = _number_column(weather, ("cloud_cover_low",))
    visibility = _number_column(weather, ("visibility",))
    weather_code = _number_column(weather, ("weather_code",))

    inversion = None
    if temp_2m is not None:
        if temp_850 is not None:
            inversion = temp_850 - temp_2m
        elif temp_925 is not None:
            inversion = temp_925 - temp_2m

    if inversion is not None:
        inversion_score = _rising(inversion, FOG_INVERSION_WEAK_K, FOG_INVERSION_STRONG_K)
    else:
        inversion_score = pd.Series(0.0, index=index)
    if humidity is not None:
        humidity_score = _rising(humidity, FOG_RH_RAMP_MIN_PCT, FOG_RH_FULL_PCT)
    else:
        humidity_score = pd.Series(0.0, index=index)
    if wind is not None:
        wind_score = _falling(wind, FOG_WIND_STRONG_MS, FOG_WIND_WEAK_MS)
    else:
        wind_score = pd.Series(0.0, index=index)

    cloud_score = (
        _rising(low_cloud, FOG_LOW_CLOUD_RAMP_PCT, FOG_LOW_CLOUD_FULL_PCT)
        if low_cloud is not None
        else pd.Series(0.0, index=index)
    )
    visibility_score = (
        _falling(visibility, FOG_VISIBILITY_CLEAR_M, FOG_VISIBILITY_LOW_M)
        if visibility is not None
        else pd.Series(0.0, index=index)
    )
    if low_cloud is None and visibility is None:
        # No cloud/visibility data for this model: do not hide a clear
        # inversion + humidity + calm-wind signal.
        signal_score = pd.Series(1.0, index=index)
    else:
        signal_score = pd.concat([cloud_score, visibility_score], axis=1).max(axis=1)

    try:
        months = index.tz_convert("Europe/Vienna").month
    except (TypeError, ValueError):
        months = index.month
    season = pd.Series(
        [FOG_SEASON_WEIGHTS.get(int(month), 0.60) for month in months],
        index=index,
        dtype=float,
    )

    physical = (
        inversion_score * humidity_score * wind_score * signal_score * season
    ).clip(0.0, 1.0)
    if weather_code is not None:
        model_fog = weather_code.round().isin(FOG_MODEL_CODES).astype(float)
        # Plausibility: fog needs near-saturated air.  A fog code next to
        # dry model air (< 80 % RH) is ignored.
        if humidity is not None:
            model_fog = model_fog.where(humidity >= FOG_RH_RAMP_MIN_PCT, 0.0)
    else:
        model_fog = pd.Series(0.0, index=index)
    # The season weight is not applied to the model's own fog code: the model
    # already decided that it is foggy.
    indicator = pd.concat(
        [physical, model_fog * FOG_MODEL_CODE_SCORE], axis=1
    ).max(axis=1).clip(0.0, 1.0)
    components = pd.DataFrame(
        {
            "inversion_k": inversion if inversion is not None else np.nan,
            "inversion": inversion_score,
            "humidity": humidity_score,
            "wind": wind_score,
            "low_cloud": cloud_score,
            "visibility": visibility_score,
            "signal": signal_score,
            "season": season,
            "model_fog_code": model_fog,
            "indicator": indicator,
        },
        index=index,
    )
    return indicator, components


def _fog_ghi_share(indicator: pd.Series) -> pd.Series:
    """Interpolate 30 % (weak) … 15 % (strong) of clear-sky GHI."""

    share = FOG_GHI_SHARE_WEAK + (
        FOG_GHI_SHARE_STRONG - FOG_GHI_SHARE_WEAK
    ) * indicator.clip(0.0, 1.0)
    return share.clip(FOG_GHI_SHARE_STRONG, FOG_GHI_SHARE_WEAK)


def _window_mask(
    times: pd.DatetimeIndex,
    now: datetime | None,
    site,
    max_hours: float = FOG_MAX_FORECAST_HOURS,
) -> pd.Series:
    if now is None:
        now_local = pd.Timestamp(datetime.now(site.tz))
    else:
        now_local = pd.Timestamp(now)
        if now_local.tzinfo is None:
            now_local = now_local.tz_localize(site.timezone)
        else:
            now_local = now_local.tz_convert(site.timezone)
    now_utc = now_local.tz_convert("UTC")
    end_utc = now_utc + pd.Timedelta(hours=float(max_hours))
    local_dates = pd.DatetimeIndex(times).tz_convert(site.timezone).normalize()
    today = now_local.normalize()
    day_count = max(1, int(np.ceil(float(max_hours) / 24.0)))
    allowed_dates = {
        today + pd.Timedelta(days=offset) for offset in range(day_count)
    }
    allowed = pd.Series(
        [timestamp in allowed_dates for timestamp in local_dates], index=times
    )
    return pd.Series((times >= now_utc) & (times <= end_utc), index=times) & allowed


def apply_fog_correction(
    weather: pd.DataFrame,
    site,
    clear_ghi: pd.Series,
    *,
    now: datetime | None = None,
    solar_elevation: pd.Series | None = None,
    max_hours: float = FOG_MAX_FORECAST_HOURS,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Cap GHI/DNI/DHI on likely high-fog hours.

    Returns a copy of the frame plus a report with the indicator, the applied
    mask and daily flags.  The frame must already contain the radiation
    columns (``ghi``, ``dni``, ``dhi``) and the optional fog variables.
    """

    frame = weather.copy()
    indicator, components = fog_indicator(frame)
    window = _window_mask(
        pd.DatetimeIndex(frame.index), now, site, max_hours=max_hours
    )
    likely = indicator >= FOG_INDICATOR_THRESHOLD
    fog_hours = (likely & window).fillna(False)

    clear = pd.to_numeric(clear_ghi, errors="coerce").reindex(frame.index).fillna(0.0)
    share = _fog_ghi_share(indicator)
    cap = (clear * share).clip(lower=0.0)
    model_ghi = pd.to_numeric(frame["ghi"], errors="coerce").fillna(0.0).clip(lower=0.0)
    limited = fog_hours & (model_ghi > cap + 0.1)

    if limited.any():
        corrected_ghi = model_ghi.where(~limited, np.minimum(model_ghi, cap))
        if "dni" in frame.columns:
            frame.loc[limited, "dni"] = 0.0
        else:
            frame["dni"] = 0.0
        if "dhi" in frame.columns:
            frame.loc[limited, "dhi"] = corrected_ghi.loc[limited]
        else:
            frame["dhi"] = corrected_ghi
        frame["ghi"] = corrected_ghi
        for column in ("ghi_min", "ghi_max"):
            if column in frame.columns:
                values = pd.to_numeric(frame[column], errors="coerce").fillna(corrected_ghi)
                frame[column] = values.where(~limited, np.minimum(values, corrected_ghi))
    else:
        corrected_ghi = model_ghi

    # Daily share of daylight forecast hours in the 48 h window.
    local = pd.DatetimeIndex(frame.index).tz_convert(site.timezone)
    local_days = pd.Series(local.normalize(), index=frame.index)
    if solar_elevation is not None:
        solar_elevation = pd.to_numeric(solar_elevation, errors="coerce").reindex(
            frame.index
        )
    daily: dict[pd.Timestamp, dict[str, Any]] = {}
    for day, group_index in local_days.groupby(local_days).groups.items():
        positions = pd.DatetimeIndex(group_index)
        day_mask_window = window.reindex(positions).fillna(False)
        day_mask_fog = fog_hours.reindex(positions).fillna(False)
        day_mask_limited = limited.reindex(positions).fillna(False)
        if solar_elevation is not None:
            daylight = (solar_elevation.reindex(positions) > FOG_DAYTIME_ELEVATION_DEG)
        else:
            daylight = pd.Series(True, index=positions)
        denominator = int((day_mask_window & daylight).sum())
        numerator = int((day_mask_fog & daylight).sum())
        limited_count = int((day_mask_limited & daylight).sum())
        daily[day] = {
            # Counts are quarter-hour samples; report whole hours.
            "fog_hours": round(numerator * 0.25, 1),
            "fog_limited_hours": round(limited_count * 0.25, 1),
            "fog_share_pct": round(100.0 * numerator / denominator, 0)
            if denominator
            else 0.0,
            "fog_likely": bool(numerator > 0),
        }

    report = {
        "indicator": indicator,
        "components": components,
        "window": window,
        "fog_hours": fog_hours,
        "limited": limited,
        "daily": daily,
        "threshold": FOG_INDICATOR_THRESHOLD,
        "variables_available": {
            "temperature_850hPa": bool(
                _number_column(frame, ("temp_850", "temperature_850hPa")) is not None
            ),
            "temperature_925hPa": bool(
                _number_column(frame, ("temp_925", "temperature_925hPa")) is not None
            ),
            "cloud_cover_low": "cloud_cover_low" in frame.columns,
            "visibility": "visibility" in frame.columns,
            "relative_humidity_2m": "relative_humidity" in frame.columns,
            "wind_speed_10m": "wind_speed" in frame.columns,
        },
    }
    return frame, report


def fog_is_limited(report: dict[str, Any], timestamp: Any) -> bool:
    """Helper for tests/UI: was a specific timestamp capped?"""

    limited = report.get("limited")
    if not isinstance(limited, pd.Series):
        return False
    return bool(limited.get(pd.Timestamp(timestamp), False))

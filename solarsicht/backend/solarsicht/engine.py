"""Forecast engine for SolarSicht.

One call to :func:`compute_forecast` evaluates the complete physical chain
for every MPPT, inverter and for the whole site:

weather -> POA (Perez/Hay-Davies) -> shading -> snow -> cell temperature
-> DC power -> inverter losses/clipping/standby -> AC power.

The same chain is evaluated for the clear-sky reference and for the
ensemble min/max band.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd
import pvlib

from .albedo import (
    clearness_index,
    daily_albedo_mean,
    has_snow_depth,
    hourly_albedo,
    snow_albedo_coupling_factor,
)
from .fog import (
    FOG_INDICATOR_THRESHOLD,
    FOG_MAX_FORECAST_HOURS,
    apply_fog_correction,
)
from .iam import reflection_corrected
from .nowcast import apply_nowcast
from .shading import direct_shading_factor
from .snow import (
    SNOWFALL_EVENT_CM_PER_HOUR,
    SNOWFALL_LOOKBACK_HOURS,
    manual_snow_mask,
    model_snow_coverage,
    snow_coverage,
    tilt_coverage,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config_model import Inverter, Mppt, Site

SAPM_TEMPERATURE_PARAMETERS = {
    # SAPM cell temperature parameters (a, b, deltaT) per mounting type.
    "open": (-3.56, -0.075, 3.0),
    "mix": (-3.20, -0.060, 2.0),
    "insulated": (-2.81, -0.0455, 0.0),
}

SERIES_FREQ_HOURS = 0.25
DEGRADATION_PCT_PER_YEAR = 0.5

# Feedback from measured power (snow on the modules).
FEEDBACK_LOW_RATIO = 0.30
FEEDBACK_CLEAR_RATIO = 0.70
FEEDBACK_MIN_FORECAST_KWH = 0.10  # "nennenswerte" Strahlung/Erwartung
FEEDBACK_ACTUAL_MAX_AGE_HOURS = 1.0  # actual values must reach close to noon
# If the local station measures less than half of the forecast irradiance,
# a low yield is explained by the weather (high fog/diffuse light), not snow.
SNOW_WEATHER_EXCUSE_RATIO = 0.50
MANUAL_HINT_RATIO = 0.70
MANUAL_HINT_MIN_HOURS = 2.0
MANUAL_HINT_LOOKBACK_HOURS = 8.0
SNOW_ACTIVE_THRESHOLD = 0.05


def _as_utc_index(index) -> pd.DatetimeIndex:
    result = pd.DatetimeIndex(index)
    if result.tz is None:
        result = result.tz_localize("UTC")
    else:
        result = result.tz_convert("UTC")
    return result


def _prepare_weather(weather: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(weather, pd.DataFrame):
        raise TypeError("weather must be a pandas DataFrame")
    if weather.empty:
        raise ValueError("weather DataFrame is empty")

    frame = weather.copy()
    frame.index = _as_utc_index(frame.index)
    frame = frame[~frame.index.duplicated(keep="first")].sort_index()

    if "ghi" not in frame.columns:
        raise ValueError("weather needs a 'ghi' column")
    frame["ghi"] = pd.to_numeric(frame["ghi"], errors="coerce").clip(lower=0).fillna(0.0)
    for column in ("dni", "dhi"):
        if column not in frame.columns:
            frame[column] = np.nan
        frame[column] = pd.to_numeric(frame[column], errors="coerce").clip(lower=0)

    defaults = {
        "temp_air": 10.0,
        "wind_speed": 0.0,
        "relative_humidity": 50.0,
        "precipitation": 0.0,
        "snowfall_cm": 0.0,
        "snow_depth_m": 0.0,
        "weather_code": 0,
    }
    for column, default in defaults.items():
        if column not in frame.columns:
            frame[column] = default
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["temp_air"] = frame["temp_air"].interpolate(limit_direction="both").fillna(10.0)
    frame["wind_speed"] = frame["wind_speed"].clip(lower=0).interpolate(limit_direction="both").fillna(0.0)
    frame["relative_humidity"] = (
        frame["relative_humidity"].interpolate(limit_direction="both").fillna(50.0).clip(0, 100)
    )
    for column in ("precipitation", "snowfall_cm", "snow_depth_m"):
        frame[column] = frame[column].clip(lower=0).fillna(0.0)
    frame["weather_code"] = frame["weather_code"].ffill().bfill().fillna(0).round().astype(int)

    fallback_min = frame["ghi"] * 0.75
    fallback_max = frame["ghi"] * 1.25
    for column, fallback in (("ghi_min", fallback_min), ("ghi_max", fallback_max)):
        if column not in frame.columns:
            frame[column] = fallback
        frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(fallback).clip(lower=0)
    frame["ghi_min"] = np.minimum(frame["ghi_min"], frame["ghi_max"])
    return frame


def _solar_position(times: pd.DatetimeIndex, site: "Site", temp_air: pd.Series) -> pd.DataFrame:
    return pvlib.solarposition.get_solarposition(
        times,
        site.latitude,
        site.longitude,
        altitude=site.elevation,
        temperature=temp_air,
    )


def _clear_sky(
    times: pd.DatetimeIndex,
    site: "Site",
    solar_pos: pd.DataFrame,
    dni_extra: pd.Series,
) -> pd.DataFrame:
    """Ineichen clear-sky irradiance; Linke turbidity falls back to 3.0."""

    local_times = times.tz_convert(site.timezone)
    try:
        turbidity = pvlib.clearsky.lookup_linke_turbidity(
            local_times, site.latitude, site.longitude, interp_turbidity=True
        )
        turbidity_values = np.asarray(turbidity, dtype=float)
    except Exception:
        turbidity_values = 3.0

    relative_airmass = pvlib.atmosphere.get_relative_airmass(
        solar_pos["apparent_zenith"].to_numpy()
    )
    pressure = pvlib.atmosphere.alt2pres(site.elevation)
    absolute_airmass = pvlib.atmosphere.get_absolute_airmass(relative_airmass, pressure)
    zenith = solar_pos["apparent_zenith"].to_numpy(dtype=float)
    daytime = np.isfinite(zenith) & (zenith < 90.0)

    result = pd.DataFrame(0.0, index=times, columns=["ghi", "dni", "dhi"])
    if daytime.any():
        turbidity_day = (
            np.full(daytime.sum(), float(turbidity_values))
            if np.ndim(turbidity_values) == 0
            else np.asarray(turbidity_values, dtype=float)[daytime]
        )
        try:
            clear = pvlib.clearsky.ineichen(
                zenith[daytime],
                absolute_airmass[daytime],
                turbidity_day,
                altitude=site.elevation,
                dni_extra=dni_extra.to_numpy()[daytime],
            )
        except Exception:
            clear = pvlib.clearsky.ineichen(
                zenith[daytime],
                absolute_airmass[daytime],
                3.0,
                altitude=site.elevation,
                dni_extra=dni_extra.to_numpy()[daytime],
            )
        if isinstance(clear, dict):
            values = np.column_stack(
                [np.asarray(clear["ghi"]), np.asarray(clear["dni"]), np.asarray(clear["dhi"])]
            )
        else:
            values = np.asarray(clear, dtype=float)
            if values.ndim == 1:
                values = values.reshape(-1, 3)
        result.loc[daytime, :] = values

    return result.clip(lower=0).fillna(0.0)


def _surface_orientation(solar_pos: pd.DataFrame, mppt: "Mppt") -> tuple[pd.Series, pd.Series]:
    index = solar_pos.index
    if mppt.tracking == "fixed":
        return (
            pd.Series(float(mppt.tilt), index=index),
            pd.Series(float(mppt.azimuth), index=index),
        )

    if mppt.tracking == "single_axis":
        tracker = pvlib.tracking.singleaxis(
            solar_pos["apparent_zenith"],
            solar_pos["azimuth"],
            axis_tilt=0.0,
            axis_azimuth=float(mppt.azimuth),
            max_angle=90.0,
            backtrack=True,
            gcr=float(mppt.gcr) if mppt.gcr > 0 else 0.2,
        )
        tilt = tracker["surface_tilt"].fillna(0.0).clip(0.0, 90.0)
        azimuth = tracker["surface_azimuth"].fillna(float(mppt.azimuth)) % 360.0
        return tilt, azimuth

    # Dual-axis tracker: the module normal follows the sun.
    tilt = solar_pos["apparent_zenith"].clip(lower=0.0, upper=90.0)
    azimuth = solar_pos["azimuth"] % 360.0
    return tilt, azimuth


def _poa(
    solar_pos: pd.DataFrame,
    dni: pd.Series,
    ghi: pd.Series,
    dhi: pd.Series,
    dni_extra: pd.Series,
    site: "Site",
    mppt: "Mppt",
    albedo=None,
) -> tuple[pd.Series, pd.Series, pd.Series]:
    tilt, azimuth = _surface_orientation(solar_pos, mppt)
    if albedo is None:
        albedo = site.model.albedo
    diffuse_model = "haydavies" if site.model.diffuse_model == "hay_davies" else site.model.diffuse_model
    # pvlib adds the ground reflection exactly once:
    #   poa_ground_diffuse = GHI × albedo × (1 − cos tilt) / 2.
    # Perez/Hay-Davies only model the sky diffuse part; they do not use the
    # albedo.  The snow surcharge is already damped by the cloud factor in
    # hourly_albedo(), so GHI and the ground term stay proportional.
    poa = pvlib.irradiance.get_total_irradiance(
        surface_tilt=tilt,
        surface_azimuth=azimuth,
        solar_zenith=solar_pos["apparent_zenith"],
        solar_azimuth=solar_pos["azimuth"],
        dni=dni,
        ghi=ghi,
        dhi=dhi,
        dni_extra=dni_extra,
        albedo=albedo,
        model=diffuse_model,
    )
    if site.model.reflection_losses:
        direct, diffuse = reflection_corrected(
            poa, tilt, azimuth, solar_pos["apparent_zenith"], solar_pos["azimuth"]
        )
    else:
        direct = poa["poa_direct"].astype(float).fillna(0.0).clip(lower=0.0)
        diffuse = poa["poa_diffuse"].astype(float).fillna(0.0).clip(lower=0.0)
    total = (direct + diffuse).clip(lower=0.0)
    return total, direct, diffuse


def _cell_temperature(
    poa_global: pd.Series,
    temp_air: pd.Series,
    wind_speed: pd.Series,
    mounting: str,
) -> pd.Series:
    a, b, delta_t = SAPM_TEMPERATURE_PARAMETERS[mounting]
    return pvlib.temperature.sapm_cell(
        poa_global,
        temp_air,
        wind_speed,
        a=a,
        b=b,
        deltaT=delta_t,
    )


def _dc_power(
    poa_effective: pd.Series,
    temp_air: pd.Series,
    wind_speed: pd.Series,
    mppt: "Mppt",
    local_years: np.ndarray,
    cell_temp: pd.Series | None = None,
) -> pd.Series:
    if cell_temp is None:
        cell_temp = _cell_temperature(poa_effective, temp_air, wind_speed, mppt.mounting)
    temp_factor = 1.0 + (float(mppt.temp_coeff_pct) / 100.0) * (cell_temp - 25.0)
    temp_factor = temp_factor.clip(lower=0.0)

    if mppt.install_year is None:
        degradation = pd.Series(1.0, index=poa_effective.index)
    else:
        years = np.maximum(0, local_years - int(mppt.install_year))
        degradation = pd.Series(
            np.power(1.0 - DEGRADATION_PCT_PER_YEAR / 100.0, years),
            index=poa_effective.index,
        )

    dc = (
        float(mppt.power_kwp)
        * poa_effective
        * temp_factor
        * degradation
        * (1.0 - float(mppt.dc_loss_pct) / 100.0)
    )
    return dc.clip(lower=0.0)


def _current_limit_power(
    mppt: "Mppt", inverter: "Inverter", cell_temp: pd.Series
) -> pd.Series | None:
    """Tracker input-current limit as a DC power cap in W.

    ``max_input_current_a × Vmp(T_Zelle)`` – the MPP voltage shrinks on hot
    days, so the same current limit clips more power then.  The current is the
    sum over all occupied connections; the voltage is taken from the first
    occupied string.  Returns ``None`` when no wiring or no data-sheet current
    limit is known.
    """

    occupied = [item for item in getattr(mppt, "inputs", []) if item.modules > 0]
    limit_current = (
        mppt.max_input_current_a
        if mppt.max_input_current_a is not None
        else inverter.max_input_current_a
    )
    if not occupied or limit_current is None:
        return None
    module = occupied[0].module_type
    if module.vmp_v is None:
        return None
    coefficient = float(module.tc_voc_pct_per_k)
    vmp_cell = (
        float(occupied[0].modules)
        * float(module.vmp_v)
        * (1.0 + coefficient / 100.0 * (cell_temp - 25.0))
    )
    return (float(limit_current) * vmp_cell).clip(lower=0.0)


def _inverter_series(
    dc_by_mppt: dict[str, pd.Series],
    inverter: "Inverter",
    index: pd.DatetimeIndex | None = None,
) -> tuple[pd.Series, pd.Series]:
    """Return (AC power after losses/clipping/standby/factor, clipped W).

    A planning site may have a placeholder inverter without any MPPT yet.
    In that case the return series is simply all zero instead of failing on
    an empty dictionary.
    """

    if dc_by_mppt:
        empty_index = next(iter(dc_by_mppt.values())).index
    elif index is not None:
        empty_index = index
    else:
        empty_index = pd.DatetimeIndex([], tz="UTC")
    total_dc = sum(
        (series for series in dc_by_mppt.values()),
        pd.Series(0.0, index=empty_index),
    )
    after_loss = total_dc * (1.0 - float(inverter.ac_loss_pct) / 100.0)

    cap_w = min(
        float(inverter.ac_power_kw) * 1000.0,
        (float(inverter.clip_max_pct) / 100.0) * inverter.total_kwp * 1000.0,
    )
    clipped = (after_loss - cap_w).clip(lower=0.0)
    ac = after_loss.clip(upper=cap_w)

    standby_w = (float(inverter.standby_min_pct) / 100.0) * inverter.total_kwp * 1000.0
    ac = ac.where(ac >= standby_w, 0.0)
    ac = ac * float(inverter.manual_factor)
    return ac, clipped


def _daily_energy(power: pd.Series, local_days: pd.Series) -> pd.Series:
    frame = pd.DataFrame({"day": local_days.to_numpy(), "power": power.to_numpy(dtype=float)})
    return frame.groupby("day", sort=True)["power"].sum() * SERIES_FREQ_HOURS / 1000.0


def _optional_text(value) -> str | None:
    """Return None for missing/NaN values, otherwise a string."""

    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


def _weather_rank(code: int) -> int:
    """Rough WMO severity ranking used to pick the day's headline code."""

    if code >= 95:
        return 7
    if 85 <= code <= 86:
        return 6
    if 71 <= code <= 77:
        return 5
    if 61 <= code <= 67 or 80 <= code <= 82:
        return 4
    if 51 <= code <= 57:
        return 3
    if code in (45, 48):
        return 2
    if 1 <= code <= 3:
        return 1
    return 0


def _daytime_weather_code(
    weather_code: pd.Series,
    local_days: pd.Series,
    is_daytime: np.ndarray,
) -> dict[pd.Timestamp, int]:
    frame = pd.DataFrame(
        {
            "day": local_days.to_numpy(),
            "code": weather_code.to_numpy(dtype=int),
            "rank": [_weather_rank(int(code)) for code in weather_code],
            "daytime": is_daytime,
        }
    )
    result: dict[pd.Timestamp, int] = {}
    for day, group in frame.groupby("day", sort=True):
        daytime = group[group["daytime"]]
        candidates = daytime if not daytime.empty else group
        if candidates.empty:
            result[day] = 0
        else:
            row = candidates.loc[candidates["rank"].idxmax()]
            result[day] = int(row["code"])
    return result


def _actual_series(values, times: pd.DatetimeIndex) -> pd.Series | None:
    if values is None:
        return None
    if isinstance(values, pd.Series):
        series = values.copy()
        if not isinstance(series.index, pd.DatetimeIndex):
            if len(series) != len(times):
                return None
            series.index = times
    else:
        array = np.asarray(values, dtype=float)
        if array.size != len(times):
            return None
        series = pd.Series(array, index=times)
    if not isinstance(series.index, pd.DatetimeIndex):
        return None
    if series.index.tz is None:
        series.index = series.index.tz_localize("UTC")
    else:
        series.index = series.index.tz_convert("UTC")
    series = pd.to_numeric(series, errors="coerce")
    series = series[~series.index.duplicated(keep="first")].sort_index()
    if len(series) > 1:
        series = series.resample("15min").mean()
    return series.reindex(times).interpolate(limit=1).ffill().bfill()


def _snow_hints(
    times: pd.DatetimeIndex,
    site: "Site",
    mppt_results: dict[str, dict],
    actual_mppt_power: dict | None,
) -> list[dict]:
    if not actual_mppt_power:
        return []

    ratios: dict[str, pd.Series] = {}
    sun: dict[str, pd.Series] = {}
    expected: dict[str, pd.Series] = {}
    for mppt_id, values in actual_mppt_power.items():
        if mppt_id not in mppt_results:
            continue
        actual = _actual_series(values, times)
        if actual is None:
            continue
        forecast = mppt_results[mppt_id]["actual"]["dc"]
        gti = mppt_results[mppt_id]["actual"]["gti"]
        ratio = actual / forecast.where(forecast > 0)
        ratios[mppt_id] = ratio
        sun[mppt_id] = gti > 300.0
        expected[mppt_id] = forecast

    hints: list[dict] = []
    for mppt_id, ratio in ratios.items():
        others = [other for other in ratios if other != mppt_id]
        if not others:
            continue
        other_good = pd.concat(
            [(ratios[other] >= 0.60) & sun[other] for other in others], axis=1
        ).any(axis=1)
        bad = sun[mppt_id] & (ratio < 0.30) & (expected[mppt_id] > 0) & other_good
        flags = bad.fillna(False).to_numpy(dtype=bool)

        run_start: int | None = None
        qualifying: tuple[int, int] | None = None
        for i, flag in enumerate(flags):
            if flag and run_start is None:
                run_start = i
            elif not flag and run_start is not None:
                if i - run_start >= 4:
                    qualifying = (run_start, i)
                    break
                run_start = None
        if qualifying is None and run_start is not None:
            if len(flags) - run_start >= 4:
                qualifying = (run_start, len(flags))
        if qualifying is None:
            continue

        start = times[qualifying[0]]
        mppt = next(
            mppt
            for inverter in site.inverters
            for mppt in inverter.mppts
            if mppt.id == mppt_id
        )
        hints.append(
            {
                "type": "snow_suspected",
                "mppt_id": mppt_id,
                "since": start.tz_convert(site.timezone).isoformat(),
                "message": f"{mppt.name}: Sonne laut Modell, aber Ist-Leistung unter 30 % – Schnee?",
            }
        )
    return hints


def _actual_inverter_series(
    inverter: "Inverter",
    actual_mppt_power: dict[str, pd.Series] | None,
    actual_inverter_power: dict[str, pd.Series] | None,
    times: pd.DatetimeIndex,
) -> pd.Series | None:
    """Measured inverter power, from its own sensor or summed MPPT sensors."""

    if actual_inverter_power and inverter.id in actual_inverter_power:
        direct = _actual_series(actual_inverter_power[inverter.id], times)
        if direct is not None:
            return direct
    if not actual_mppt_power or not inverter.mppts:
        return None
    parts: list[pd.Series] = []
    for mppt in inverter.mppts:
        series = _actual_series(actual_mppt_power.get(mppt.id), times)
        if series is None:
            return None  # an incomplete inverter total would look like snow
        parts.append(series)
    return sum(parts[1:], parts[0].copy())


def _energy_between(series: pd.Series | None, start, end) -> float:
    if series is None or series.empty:
        return 0.0
    mask = (series.index >= start) & (series.index < end)
    values = series.loc[mask].dropna()
    if values.empty:
        return 0.0
    return float(values.sum() * SERIES_FREQ_HOURS / 1000.0)


def _reference_now(
    site: "Site",
    times: pd.DatetimeIndex,
    actual: pd.Series | None,
    now: datetime | None,
) -> pd.Timestamp:
    """Local decision time; infers a useful day for synthetic/test frames."""

    local = times.tz_convert(site.timezone)
    if now is None:
        candidate = pd.Timestamp(datetime.now(timezone.utc)).tz_convert(site.timezone)
    else:
        candidate = pd.Timestamp(now)
        if candidate.tzinfo is None:
            candidate = candidate.tz_localize(site.timezone)
        else:
            candidate = candidate.tz_convert(site.timezone)

    if candidate.date() in set(local.date):
        return candidate
    if actual is not None:
        measured = actual.dropna()
        if not measured.empty:
            day = measured.index.max().tz_convert(site.timezone).normalize()
            return day + pd.Timedelta(hours=13)
    return local.max().normalize() + pd.Timedelta(hours=13)


def _snow_feedback_decision(
    *,
    site: "Site",
    inverter: "Inverter",
    actual: pd.Series | None,
    snow_free_ac: pd.Series,
    mppt_snow: list[pd.Series],
    weather: pd.DataFrame,
    times: pd.DatetimeIndex,
    now_local: pd.Timestamp,
    weather_ratio: float | None = None,
) -> dict | None:
    """Low/high measured yield feedback per inverter (requirement section 2).

    A low ratio is not evidence of snow when the local station also measured
    far less irradiance than forecast.  In that case the weather is the
    explanation and the snow feedback must stay inactive.
    """

    if actual is None or actual.dropna().empty:
        return None

    # Coverage today is only inferred after the morning comparison has enough
    # data.  An inferred day (tests / archived runs) starts at 13:00.
    local = times.tz_convert(site.timezone)
    day_local = now_local.normalize()
    if day_local.date() not in set(local.date):
        measured_day = actual.dropna().index.max().tz_convert(site.timezone).normalize()
        day_local = measured_day
        now_local = day_local + pd.Timedelta(hours=13)
    noon = day_local + pd.Timedelta(hours=12)
    if now_local < noon:
        return None

    day_start_utc = day_local.tz_convert("UTC")
    noon_utc = noon.tz_convert("UTC")
    actual_last = actual.dropna().index.max()
    if actual_last < noon_utc - pd.Timedelta(hours=FEEDBACK_ACTUAL_MAX_AGE_HOURS):
        return None

    # Compare the same window on both sides.  The last measured 15-minute
    # value covers the following quarter hour; missing later values must not
    # look like snow.
    window_end = min(noon_utc, actual_last + pd.Timedelta(minutes=15))
    expected_kwh = _energy_between(snow_free_ac, day_start_utc, window_end)
    if expected_kwh < FEEDBACK_MIN_FORECAST_KWH:
        return None
    actual_kwh = _energy_between(actual, day_start_utc, window_end)
    ratio = actual_kwh / expected_kwh if expected_kwh > 0 else None
    if ratio is None:
        return None

    # Requirement: only when snow fell/laid in the last 72 hours.
    lookback_start = now_local - pd.Timedelta(hours=SNOWFALL_LOOKBACK_HOURS)
    recent_snow = any(
        series.loc[(series.index >= lookback_start) & (series.index <= now_local)]
        .gt(SNOW_ACTIVE_THRESHOLD)
        .any()
        for series in mppt_snow
        if series is not None and not series.empty
    )
    if not recent_snow and "snowfall_cm" in weather.columns:
        snowfall = pd.to_numeric(weather["snowfall_cm"], errors="coerce").fillna(0.0)
        lookback_utc = lookback_start.tz_convert("UTC")
        recent_snow = bool(
            (
                snowfall.loc[snowfall.index >= lookback_utc]
                .rolling(f"{SNOWFALL_LOOKBACK_HOURS}h", min_periods=1)
                .sum()
                .max()
                or 0.0
            )
            >= SNOWFALL_EVENT_CM_PER_HOUR
        )
    if not recent_snow:
        return None

    if ratio < FEEDBACK_LOW_RATIO:
        action = "cover"
        reason = "Ertrag deutlich unter Prognose"
    elif ratio >= FEEDBACK_CLEAR_RATIO:
        action = "clear"
        reason = "abgetaut"
    else:
        return None

    # Requirement: do not infer snow while the station sees high fog / too
    # little light.  Clearing an existing model snow cover is still allowed,
    # because a measured high yield is positive evidence either way.
    if (
        action == "cover"
        and weather_ratio is not None
        and float(weather_ratio) < SNOW_WEATHER_EXCUSE_RATIO
    ):
        return None

    # Requirement: cover/clear "for the rest of the day" after the midday
    # comparison, so the current run also shows the corrected afternoon.
    start_local = noon
    end_local = day_local + pd.Timedelta(days=1)
    if start_local >= end_local:
        return None
    return {
        "inverter_id": inverter.id,
        "action": action,
        "reason": reason,
        "ratio": round(float(ratio), 3),
        "start": start_local,
        "end": end_local,
        "actual_kwh": round(actual_kwh, 2),
        "forecast_kwh": round(expected_kwh, 2),
    }


def _apply_snow_feedback(
    *,
    site: "Site",
    inverter: "Inverter",
    decision: dict,
    mppt_results: dict[str, dict],
    snow_reasons: dict[str, pd.Series],
    snow_sources: dict[str, pd.Series],
    weather: pd.DataFrame,
    local: pd.DatetimeIndex,
) -> None:
    """Apply inverter feedback to all its non-manual MPPTs."""

    for mppt in inverter.mppts:
        if mppt.snow.manual.active:
            continue  # user setting always wins
        result = mppt_results[mppt.id]
        mask = (local >= decision["start"]) & (local < decision["end"])
        if not mask.any():
            continue
        ground = 0.0
        if "snow_depth_m" in weather.columns:
            try:
                ground = float(weather["snow_depth_m"].max() or 0.0) * 100.0
            except (TypeError, ValueError):
                ground = 0.0
        # Work on the local-indexed absolute values via the UTC positions.
        positions = np.flatnonzero(mask)
        if decision["action"] == "cover":
            coverage = tilt_coverage(float(mppt.tilt), ground)
            result["snow"].iloc[positions] = coverage
            snow_reasons[mppt.id].iloc[positions] = decision["reason"]
            snow_sources[mppt.id].iloc[positions] = "Ist-Rückmeldung"
        else:
            result["snow"].iloc[positions] = 0.0
            snow_reasons[mppt.id].iloc[positions] = decision["reason"]
            snow_sources[mppt.id].iloc[positions] = "Ist-Rückmeldung"


def _manual_snow_hints(
    *,
    site: "Site",
    inverter: "Inverter",
    actual_mppt_power: dict[str, pd.Series] | None,
    actual_inverter: pd.Series | None,
    snow_free_inverter_ac: pd.Series | None,
    mppt_results: dict[str, dict],
    times: pd.DatetimeIndex,
    now_local: pd.Timestamp,
) -> list[dict]:
    """Hints only; never changes a user's manual snow switch."""

    hints: list[dict] = []
    for mppt in inverter.mppts:
        manual = mppt.snow.manual
        if not manual.active or manual.until != "manual":
            continue
        if manual.set_at is None:
            continue
        set_at = pd.Timestamp(manual.set_at)
        if set_at.tzinfo is None:
            set_at = set_at.tz_localize(site.tz)
        else:
            set_at = set_at.tz_convert(site.timezone)
        if now_local - set_at < pd.Timedelta(hours=MANUAL_HINT_MIN_HOURS):
            continue

        actual = _actual_series(
            (actual_mppt_power or {}).get(mppt.id), times
        )
        expected = None
        if actual is not None:
            expected = mppt_results[mppt.id].get("snow_free_dc")
        elif actual_inverter is not None:
            actual = actual_inverter
            expected = snow_free_inverter_ac
        if actual is None or expected is None or expected.empty:
            continue

        end = min(now_local, expected.index.max().tz_convert(site.timezone))
        start = max(set_at, now_local - pd.Timedelta(hours=MANUAL_HINT_LOOKBACK_HOURS))
        if end <= start:
            continue
        expected_utc = expected
        ratio = actual.reindex(expected_utc.index) / expected_utc.where(
            expected_utc > 1.0
        )
        flag = (ratio >= MANUAL_HINT_RATIO).fillna(False)
        window_index = expected_utc.index.tz_convert(site.timezone)
        selected = flag.loc[(window_index >= start) & (window_index <= end)]
        if selected.empty:
            continue

        run_start = None
        run_end = None
        best = None
        previous = None
        for timestamp, value in selected.items():
            if bool(value) and run_start is None:
                run_start = timestamp
            if bool(value):
                run_end = timestamp
            elif run_start is not None:
                duration = (run_end - run_start).total_seconds() / 3600.0
                if duration >= MANUAL_HINT_MIN_HOURS:
                    best = (run_start, run_end)
                run_start = None
            previous = timestamp
        if run_start is not None and run_end is not None:
            duration = (run_end - run_start).total_seconds() / 3600.0
            if duration >= MANUAL_HINT_MIN_HOURS:
                best = (run_start, run_end)
        if best is None:
            continue
        latest = best[1]
        if (end - latest.tz_convert(site.timezone)).total_seconds() > 3600:
            continue
        hints.append(
            {
                "type": "snow_manual_reset",
                "mppt_id": mppt.id,
                "inverter_id": inverter.id,
                "name": mppt.name,
                "since": best[0].tz_convert(site.timezone).isoformat(),
                "message": (
                    "Schnee scheint weg – Schnee-Einstellung zurücksetzen?"
                ),
            }
        )
    return hints


def compute_forecast(
    site: "Site",
    weather: pd.DataFrame,
    now: datetime | None = None,
    actual_mppt_power: dict[str, pd.Series] | None = None,
    actual_inverter_power: dict[str, pd.Series] | None = None,
    actual_ghi: pd.Series | None = None,
    actual_temperature: pd.Series | None = None,
    fog_horizon_hours: float | None = None,
) -> dict:
    """Compute the complete forecast dictionary (see ``03_Schnittstellen.md``).

    ``actual_ghi`` and ``actual_temperature`` are optional measured series
    from the local weather station.  They drive the today-nowcast and the
    weather/snow distinction; without them the behaviour is unchanged.
    """

    weather_meta = dict(getattr(weather, "attrs", {}) or {})
    # ``_prepare_weather`` fills a missing snow_depth column with 0.  Whether
    # the model really delivered the variable must therefore be decided
    # before that normalisation, otherwise the snow-balance fallback would
    # never run.
    snow_depth_available = weather_meta.get("snow_depth_available")
    if snow_depth_available is None:
        snow_depth_available = has_snow_depth(weather)
    snow_depth_available = bool(snow_depth_available)
    weather = _prepare_weather(weather)
    times = pd.DatetimeIndex(weather.index)
    local = times.tz_convert(site.timezone)
    local_years = local.year.to_numpy()
    local_days = pd.Series(local.normalize(), index=times)

    solar_pos = _solar_position(times, site, weather["temp_air"])
    dni_extra = pvlib.irradiance.get_extra_radiation(times)

    # Fill missing beam/diffuse components from GHI with Erbs.
    if weather["dni"].isna().any() or weather["dhi"].isna().any():
        erbs = pvlib.irradiance.erbs(weather["ghi"], solar_pos["zenith"], times)
        weather["dni"] = weather["dni"].fillna(erbs["dni"]).clip(lower=0).fillna(0.0)
        weather["dhi"] = weather["dhi"].fillna(erbs["dhi"]).clip(lower=0).fillna(0.0)

    clear = _clear_sky(times, site, solar_pos, dni_extra)

    # --- local-station nowcast and high fog (Hochnebel) -----------------
    # The station ratio is computed against the raw model GHI first, so the
    # snow feedback later sees the real weather ratio and not an already
    # fog-corrected forecast.
    weather, nowcast_report = apply_nowcast(
        weather,
        site,
        actual_ghi,
        solar_pos,
        now=now,
        actual_temperature=actual_temperature,
    )
    station_ratio = (
        nowcast_report.get("ratio")
        if nowcast_report.get("status") == "ok"
        else None
    )

    if bool(getattr(site.model, "fog_detection", True)):
        weather, fog_report = apply_fog_correction(
            weather,
            site,
            clear["ghi"],
            now=now,
            solar_elevation=solar_pos["apparent_elevation"],
            max_hours=(
                FOG_MAX_FORECAST_HOURS
                if fog_horizon_hours is None
                else float(fog_horizon_hours)
            ),
        )
    else:
        fog_report = {
            "enabled": False,
            "daily": {},
            "limited": pd.Series(False, index=times),
            "fog_hours": pd.Series(False, index=times),
            "threshold": FOG_INDICATOR_THRESHOLD,
            "variables_available": {},
        }
    fog_report["enabled"] = bool(getattr(site.model, "fog_detection", True))

    # --- snow-albedo coupling on the corrected irradiance ----------------
    # Order matters: nowcast and high-fog have already modified GHI/DNI/DHI.
    # The clearness index kt (and therefore the snow-albedo surcharge) must
    # use this corrected light, not the raw model GHI.  Module snow is also
    # computed below from the corrected GHI; the ground albedo is applied
    # afterwards in apply_albedo_and_poa().
    snow_albedo_factor = snow_albedo_coupling_factor(
        clearness_index(
            weather["ghi"],
            dni_extra,
            solar_pos["apparent_zenith"],
        )
    )

    erbs_min = pvlib.irradiance.erbs(weather["ghi_min"], solar_pos["zenith"], times)
    erbs_max = pvlib.irradiance.erbs(weather["ghi_max"], solar_pos["zenith"], times)
    scenarios = {
        "actual": (weather["ghi"], weather["dni"], weather["dhi"]),
        "clearsky": (clear["ghi"], clear["dni"], clear["dhi"]),
        "min": (
            weather["ghi_min"],
            erbs_min["dni"].fillna(0.0).clip(lower=0),
            erbs_min["dhi"].fillna(0.0).clip(lower=0),
        ),
        "max": (
            weather["ghi_max"],
            erbs_max["dni"].fillna(0.0).clip(lower=0),
            erbs_max["dhi"].fillna(0.0).clip(lower=0),
        ),
    }

    # --- per MPPT: module snow (independent of the ground albedo) --------
    mppt_results: dict[str, dict] = {}
    snow_reasons: dict[str, pd.Series] = {}
    snow_sources: dict[str, pd.Series] = {}
    for inverter in site.inverters:
        for mppt in inverter.mppts:
            shading = direct_shading_factor(times, solar_pos, site, mppt)
            model_snow, model_reason = model_snow_coverage(
                times,
                weather,
                scenarios["actual"][0],
                site,
                mppt,
                with_reasons=True,
            )
            snow = snow_coverage(
                times, weather, scenarios["actual"][0], site, mppt, now=now
            )
            manual_mask = manual_snow_mask(times, weather, site, mppt, now=now)
            reasons = model_reason.copy()
            sources = pd.Series(None, index=times, dtype=object)
            sources.loc[model_snow > SNOW_ACTIVE_THRESHOLD] = "Modell"
            sources.loc[reasons.notna() & sources.isna()] = "Modell"
            manual_active = manual_mask & (snow > SNOW_ACTIVE_THRESHOLD)
            if manual_active.any():
                reasons.loc[manual_active] = "manuell gesetzt"
                sources.loc[manual_active] = "manuell"
            snow_reasons[mppt.id] = reasons
            snow_sources[mppt.id] = sources
            mppt_results[mppt.id] = {
                "mppt": mppt,
                "inverter": inverter,
                "shading": shading,
                "snow": snow,
                "manual_mask": manual_mask,
            }

    min_albedo_tilt = float(
        getattr(site.model, "snow_albedo_min_tilt", 60.0)
    )
    auto_snow_albedo = bool(
        getattr(site.model, "snow_albedo_enabled", True)
    )

    def ground_snow_hint() -> pd.Series:
        """Zeitmaske: liegt irgendwo Schnee (manuell oder Modell/Ist)?

        Ein manueller Schalter auf irgendeiner Fläche oder erkannter
        Modulschnee bedeutet, dass auch am Boden Schnee liegt.  Das gilt
        bewusst unabhängig von ``snow_depth`` (das 0 sein oder fehlen kann).
        """

        module_snow_any = pd.Series(False, index=times)
        manual_any = pd.Series(False, index=times)
        manual_configured = False
        for result in mppt_results.values():
            module_snow_any |= result["snow"] > SNOW_ACTIVE_THRESHOLD
            manual_any |= result["manual_mask"]
            manual_configured = manual_configured or bool(
                result["mppt"].snow.manual.active
            )
        # Ohne gesetzten Zeitpunkt (set_at) kann die Maske leer sein; der
        # bloss aktive Schalter zählt trotzdem als Hinweis „Schnee liegt“.
        if manual_configured and not bool(manual_any.any()):
            manual_any[:] = True
        return module_snow_any | manual_any

    def apply_albedo_and_poa(ground_mask: pd.Series) -> None:
        for result in mppt_results.values():
            mppt = result["mppt"]
            inverter = result["inverter"]
            if auto_snow_albedo:
                albedo_series, albedo_source = hourly_albedo(
                    times,
                    weather,
                    float(site.model.albedo),
                    tilt=float(mppt.tilt),
                    min_tilt=min_albedo_tilt,
                    snow_depth_available=snow_depth_available,
                    module_snow_mask=ground_mask,
                    snow_albedo_factor=snow_albedo_factor,
                )
            else:
                albedo_series = pd.Series(
                    float(site.model.albedo), index=times, name="albedo"
                )
                albedo_source = "fester Wert"

            poa_by_scenario: dict[str, tuple[pd.Series, pd.Series, pd.Series]] = {}
            for name, (ghi, dni, dhi) in scenarios.items():
                poa_by_scenario[name] = _poa(
                    solar_pos, dni, ghi, dhi, dni_extra, site, mppt, albedo_series
                )

            # Snow-free expectation for measured-value feedback.  It uses the
            # same DC/current-limit chain; only the snow factor is left out.
            _gti, direct, diffuse = poa_by_scenario["actual"]
            gti_shaded = (direct * result["shading"] + diffuse).clip(lower=0.0)
            snow_free_temp = _cell_temperature(
                gti_shaded, weather["temp_air"], weather["wind_speed"], mppt.mounting
            )
            snow_free_dc = _dc_power(
                gti_shaded,
                weather["temp_air"],
                weather["wind_speed"],
                mppt,
                local_years,
                cell_temp=snow_free_temp,
            )
            cap = _current_limit_power(mppt, inverter, snow_free_temp)
            if cap is not None:
                snow_free_dc = snow_free_dc.clip(upper=cap)

            result.update(
                {
                    "albedo": albedo_series,
                    "albedo_source": albedo_source,
                    "poa_by_scenario": poa_by_scenario,
                    "snow_free_dc": snow_free_dc,
                    "snow_free_temp": snow_free_temp,
                }
            )

    apply_albedo_and_poa(ground_snow_hint())

    # --- feedback from measured inverter power (snow only) --------------
    snow_free_inverter: dict[str, dict[str, pd.Series]] = {}
    for inverter in site.inverters:
        dc_by_mppt = {
            mppt.id: mppt_results[mppt.id]["snow_free_dc"] for mppt in inverter.mppts
        }
        ac, clipped = _inverter_series(dc_by_mppt, inverter, times)
        snow_free_inverter[inverter.id] = {"ac": ac, "clipped": clipped}

    for inverter in site.inverters:
        actual = _actual_inverter_series(
            inverter, actual_mppt_power, actual_inverter_power, times
        )
        now_local = _reference_now(site, times, actual, now)
        decision = _snow_feedback_decision(
            site=site,
            inverter=inverter,
            actual=actual,
            snow_free_ac=snow_free_inverter[inverter.id]["ac"],
            mppt_snow=[mppt_results[mppt.id]["snow"] for mppt in inverter.mppts],
            weather=weather,
            times=times,
            now_local=now_local,
            weather_ratio=station_ratio,
        )
        if decision is not None:
            _apply_snow_feedback(
                site=site,
                inverter=inverter,
                decision=decision,
                mppt_results=mppt_results,
                snow_reasons=snow_reasons,
                snow_sources=snow_sources,
                weather=weather,
                local=local,
            )

    # --- final scenarios with the effective snow coverage ----------------
    # The measured-value feedback can add or clear module snow.  Recompute
    # the ground albedo and POA so a detected snow cover also raises the
    # reflection for steep surfaces (independent of ``snow_depth``).
    apply_albedo_and_poa(ground_snow_hint())

    for inverter in site.inverters:
        for mppt in inverter.mppts:
            result = mppt_results[mppt.id]
            snow = result["snow"]
            for name, (gti, direct, diffuse) in result["poa_by_scenario"].items():
                gti_shaded = (direct * result["shading"] + diffuse).clip(lower=0.0)
                gti_effective = (gti_shaded * (1.0 - snow)).clip(lower=0.0)
                cell_temp = _cell_temperature(
                    gti_effective,
                    weather["temp_air"],
                    weather["wind_speed"],
                    mppt.mounting,
                )
                dc = _dc_power(
                    gti_effective,
                    weather["temp_air"],
                    weather["wind_speed"],
                    mppt,
                    local_years,
                    cell_temp=cell_temp,
                )
                current_cap = _current_limit_power(mppt, inverter, cell_temp)
                if current_cap is None:
                    dc_limited = dc
                    dc_clipped = pd.Series(0.0, index=dc.index)
                else:
                    dc_limited = dc.clip(upper=current_cap)
                    dc_clipped = (dc - dc_limited).clip(lower=0.0)
                result[name] = {
                    "gti": gti,
                    "gti_shaded": gti_shaded,
                    "snow": snow,
                    "dc": dc_limited,
                    "dc_clipped": dc_clipped,
                }
            result["snow_reasons"] = snow_reasons[mppt.id]
            result["snow_sources"] = snow_sources[mppt.id]

    # --- per inverter ---------------------------------------------------
    inverter_results: dict[str, dict] = {}
    for inverter in site.inverters:
        result: dict[str, dict] = {}
        for name in scenarios:
            dc_by_mppt = {
                mppt.id: mppt_results[mppt.id][name]["dc"] for mppt in inverter.mppts
            }
            ac, clipped = _inverter_series(dc_by_mppt, inverter, times)
            result[name] = {"ac": ac, "clipped": clipped}
        inverter_results[inverter.id] = {"inverter": inverter, **result}

    site_power = {
        name: sum(
            (inverter_results[inverter.id][name]["ac"] for inverter in site.inverters),
            pd.Series(0.0, index=times),
        )
        for name in scenarios
    }

    # --- hints for a manual switch that is probably no longer needed -----
    manual_snow_hints: list[dict] = []
    for inverter in site.inverters:
        actual_inverter = _actual_inverter_series(
            inverter, actual_mppt_power, actual_inverter_power, times
        )
        hint_now = _reference_now(site, times, actual_inverter, now)
        manual_snow_hints.extend(
            _manual_snow_hints(
                site=site,
                inverter=inverter,
                actual_mppt_power=actual_mppt_power,
                actual_inverter=actual_inverter,
                snow_free_inverter_ac=snow_free_inverter[inverter.id]["ac"],
                mppt_results=mppt_results,
                times=times,
                now_local=hint_now,
            )
        )
    manual_hint_map = {hint["mppt_id"]: hint for hint in manual_snow_hints}

    # --- output lists ---------------------------------------------------
    timestamps = [timestamp.isoformat() for timestamp in local]
    now_value = now or datetime.now(timezone.utc)
    if now_value.tzinfo is None:
        now_value = now_value.replace(tzinfo=site.tz)
    computed_at = now_value.astimezone(site.tz).isoformat()

    fog_limited_series = fog_report.get("limited")
    if not isinstance(fog_limited_series, pd.Series):
        fog_limited_series = pd.Series(False, index=times)
    fog_indicator_series = fog_report.get("indicator")
    if not isinstance(fog_indicator_series, pd.Series):
        fog_indicator_series = pd.Series(0.0, index=times)

    values: list[dict] = []
    for i, timestamp in enumerate(timestamps):
        values.append(
            {
                "timestamp": timestamp,
                "pv_power": round(float(site_power["actual"].iloc[i]), 1),
                "pv_power_clearsky": round(float(site_power["clearsky"].iloc[i]), 1),
                "pv_power_min": round(float(site_power["min"].iloc[i]), 1),
                "pv_power_max": round(float(site_power["max"].iloc[i]), 1),
                "ghi": round(float(weather["ghi"].iloc[i]), 1),
                "dhi": round(float(weather["dhi"].iloc[i]), 1),
                "bni": round(float(weather["dni"].iloc[i]), 1),
                "temp": round(float(weather["temp_air"].iloc[i]), 1),
                "relative_humidity": round(float(weather["relative_humidity"].iloc[i]), 1),
                "precipitation_mm": round(float(weather["precipitation"].iloc[i]), 2),
                "wind_speed": round(float(weather["wind_speed"].iloc[i]), 2),
                "snow_water_equivalent": round(float(weather["snow_depth_m"].iloc[i]) * 300.0, 1),
                "snowfall_cm": round(float(weather["snowfall_cm"].iloc[i]), 2),
                "weather_code": int(weather["weather_code"].iloc[i]),
                "fog_indicator": round(float(fog_indicator_series.iloc[i]), 2),
                "fog_limited": bool(fog_limited_series.iloc[i]),
            }
        )

    inverter_values: list[dict] = []
    for inverter in site.inverters:
        for i, timestamp in enumerate(timestamps):
            inverter_values.append(
                {
                    "timestamp": timestamp,
                    "inverter_id": inverter.id,
                    "pv_power": round(float(inverter_results[inverter.id]["actual"]["ac"].iloc[i]), 1),
                    "pv_power_clearsky": round(
                        float(inverter_results[inverter.id]["clearsky"]["ac"].iloc[i]), 1
                    ),
                    "pv_power_min": round(float(inverter_results[inverter.id]["min"]["ac"].iloc[i]), 1),
                    "pv_power_max": round(float(inverter_results[inverter.id]["max"]["ac"].iloc[i]), 1),
                    "clipped_w": round(float(inverter_results[inverter.id]["actual"]["clipped"].iloc[i]), 1),
                }
            )

    string_values: list[dict] = []
    for inverter in site.inverters:
        for mppt in inverter.mppts:
            result = mppt_results[mppt.id]
            hint = manual_hint_map.get(mppt.id)
            for i, timestamp in enumerate(timestamps):
                reason = _optional_text(result["snow_reasons"].iloc[i])
                source = _optional_text(result["snow_sources"].iloc[i])
                string_values.append(
                    {
                        "timestamp": timestamp,
                        "mppt_id": mppt.id,
                        "inverter_id": inverter.id,
                        "pv_power_dc": round(float(result["actual"]["dc"].iloc[i]), 1),
                        "pv_power_clearsky": round(float(result["clearsky"]["dc"].iloc[i]), 1),
                        "clipped_w": round(
                            float(result["actual"]["dc_clipped"].iloc[i]), 1
                        ),
                        "gti": round(float(result["actual"]["gti"].iloc[i]), 1),
                        "gti_shaded": round(float(result["actual"]["gti_shaded"].iloc[i]), 1),
                        "snow_coverage": round(float(result["actual"]["snow"].iloc[i]), 3),
                        "snow_source": None if source is None else str(source),
                        "snow_reason": None if reason is None else str(reason),
                        "manual_reset_suggested": hint is not None,
                        "manual_reset_since": hint["since"] if hint else None,
                    }
                )

    # --- daily aggregates ----------------------------------------------
    daily_energy = {
        name: _daily_energy(site_power[name], local_days) for name in scenarios
    }
    daily_ghi = _daily_energy(weather["ghi"], local_days)
    temp_daily = pd.DataFrame(
        {"day": local_days.to_numpy(), "temp": weather["temp_air"].to_numpy(dtype=float)}
    ).groupby("day", sort=True)["temp"].agg(["min", "max"])
    daytime = (solar_pos["apparent_elevation"] > 0.0).to_numpy()
    weather_codes = _daytime_weather_code(weather["weather_code"], local_days, daytime)

    albedo_daily = daily_albedo_mean(
        [
            (mppt_results[mppt.id]["albedo"], float(mppt.power_kwp))
            for inverter in site.inverters
            for mppt in inverter.mppts
        ],
        local_days,
        daytime,
        float(site.model.albedo),
    )

    snow_day_names: dict[pd.Timestamp, set[str]] = {}
    snow_manual_days: set[pd.Timestamp] = set()
    snow_per_mppt_day: dict[tuple[str, pd.Timestamp], dict] = {}
    for inverter in site.inverters:
        for mppt in inverter.mppts:
            result = mppt_results[mppt.id]
            frame = pd.DataFrame(
                {
                    "day": local_days.to_numpy(),
                    "snow": result["snow"].to_numpy(dtype=float),
                    "source": result["snow_sources"].to_numpy(dtype=object),
                    "reason": result["snow_reasons"].to_numpy(dtype=object),
                }
            )
            for day, group in frame.groupby("day", sort=True):
                active = group["snow"] > SNOW_ACTIVE_THRESHOLD
                if active.any():
                    snow_day_names.setdefault(day, set()).add(mppt.name)
                if (active & (group["source"] == "manuell")).any():
                    snow_manual_days.add(day)
                reasons = group.loc[active, "reason"].dropna()
                snow_per_mppt_day[(mppt.id, day)] = {
                    "active": bool(active.any()),
                    "max_pct": round(float(group["snow"].max()) * 100.0, 0),
                    "reason": str(reasons.iloc[-1]) if not reasons.empty else None,
                }

    daily: list[dict] = []
    for day in daily_energy["actual"].index:
        active_names = sorted(snow_day_names.get(day, set()))
        fog_day = (fog_report.get("daily") or {}).get(day, {})
        fog_likely = bool(fog_day.get("fog_likely"))
        albedo_day = albedo_daily.get(day, {})
        daily.append(
            {
                "date": pd.Timestamp(day).strftime("%Y-%m-%d"),
                "pv_energy_kwh": round(float(daily_energy["actual"].loc[day]), 2),
                "pv_energy_kwh_clearsky": round(float(daily_energy["clearsky"].loc[day]), 2),
                "pv_energy_kwh_min": round(float(daily_energy["min"].loc[day]), 2),
                "pv_energy_kwh_max": round(float(daily_energy["max"].loc[day]), 2),
                "ghi_kwh_m2": round(float(daily_ghi.loc[day]), 3),
                "temp_min": round(float(temp_daily.loc[day, "min"]), 1),
                "temp_max": round(float(temp_daily.loc[day, "max"]), 1),
                "weather_code": int(weather_codes.get(day, 0)),
                "actual_kwh": None,
                "albedo_mean": round(
                    float(albedo_day.get("albedo_mean", site.model.albedo)), 3
                ),
                "albedo_snow": bool(albedo_day.get("albedo_snow", False)),
                "snow_active": bool(active_names),
                "snow_days": bool(active_names),
                "snow_mppts": active_names,
                "snow_manual": day in snow_manual_days,
                "fog_likely": fog_likely,
                "fog_hours": round(float(fog_day.get("fog_hours") or 0.0), 1),
                "fog_limited_hours": round(
                    float(fog_day.get("fog_limited_hours") or 0.0), 1
                ),
                "fog_share_pct": round(
                    float(fog_day.get("fog_share_pct") or 0.0), 0
                ),
            }
        )

    inverter_daily: list[dict] = []
    for day in daily_energy["actual"].index:
        for inverter in site.inverters:
            result = inverter_results[inverter.id]
            snow_names = [
                mppt.name
                for mppt in inverter.mppts
                if snow_per_mppt_day.get((mppt.id, day), {}).get("active")
            ]
            inverter_daily.append(
                {
                    "date": pd.Timestamp(day).strftime("%Y-%m-%d"),
                    "inverter_id": inverter.id,
                    "pv_energy_kwh": round(
                        float(_daily_energy(result["actual"]["ac"], local_days).loc[day]), 2
                    ),
                    "pv_energy_kwh_clearsky": round(
                        float(_daily_energy(result["clearsky"]["ac"], local_days).loc[day]), 2
                    ),
                    "actual_kwh": None,
                    "snow_active": bool(snow_names),
                    "snow_mppts": sorted(snow_names),
                }
            )

    mppt_daily: list[dict] = []
    for day in daily_energy["actual"].index:
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                dc = mppt_results[mppt.id]["actual"]["dc"]
                snow_info = snow_per_mppt_day.get((mppt.id, day), {})
                mppt_daily.append(
                    {
                        "date": pd.Timestamp(day).strftime("%Y-%m-%d"),
                        "mppt_id": mppt.id,
                        "pv_energy_kwh": round(
                            float(_daily_energy(dc, local_days).loc[day]), 2
                        ),
                        "snow_active": bool(snow_info.get("active")),
                        "snow_max_pct": snow_info.get("max_pct"),
                        "snow_reason": snow_info.get("reason"),
                    }
                )

    try:
        now_local_date = pd.Timestamp(nowcast_report.get("checked_at")).date()
    except (TypeError, ValueError):
        now_local_date = datetime.now(site.tz).date()
    hints = _snow_hints(times, site, mppt_results, actual_mppt_power)
    for day_row in daily:
        if not day_row.get("fog_likely"):
            continue
        share = int(round(float(day_row.get("fog_share_pct") or 0.0)))
        hints.append(
            {
                "type": "fog_expected",
                "date": day_row["date"],
                "fog_hours": day_row.get("fog_hours"),
                "fog_share_pct": day_row.get("fog_share_pct"),
                "message": "Hochnebel erwartet – Prognose deutlich reduziert",
                "detail": (
                    f"Hochnebel wahrscheinlich an etwa {share} % der "
                    "Tagesstunden. Die Einstrahlung ist entsprechend begrenzt."
                ),
            }
        )
    if nowcast_report.get("status") == "invalid":
        hints.append(
            {
                "type": "nowcast_invalid",
                "date": now_local_date.isoformat(),
                "message": "Einstrahlungssensor ungültig – lokaler Abgleich aus",
                "detail": nowcast_report.get("message"),
            }
        )

    status_position = int(
        local.searchsorted(
            pd.Timestamp(now_value).tz_convert(site.timezone), side="right"
        )
        - 1
    )
    status_position = max(0, min(status_position, len(times) - 1))
    snow_status = []
    for inverter in site.inverters:
        for mppt in inverter.mppts:
            result = mppt_results[mppt.id]
            snow_status.append(
                {
                    "mppt_id": mppt.id,
                    "inverter_id": inverter.id,
                    "name": mppt.name,
                    "coverage": round(
                        float(result["snow"].iloc[status_position]), 3
                    ),
                    "source": _optional_text(
                        result["snow_sources"].iloc[status_position]
                    ),
                    "reason": _optional_text(
                        result["snow_reasons"].iloc[status_position]
                    ),
                    "manual": bool(mppt.snow.manual.active),
                    "manual_reset_suggested": mppt.id in manual_hint_map,
                }
            )

    requested_model = weather_meta.get(
        "weather_model_requested",
        getattr(site.model, "weather_model", "best_match"),
    )
    used_model = weather_meta.get("weather_model_used", requested_model)
    weather_model_payload = {
        "requested": requested_model,
        "used": used_model,
        "fill": weather_meta.get("weather_model_fill"),
        "fallback": weather_meta.get("weather_model_fallback"),
        "note": weather_meta.get("weather_model_note"),
    }
    fog_days = [
        {
            "date": row["date"],
            "fog_likely": row["fog_likely"],
            "fog_hours": row["fog_hours"],
            "fog_limited_hours": row["fog_limited_hours"],
            "fog_share_pct": row["fog_share_pct"],
        }
        for row in daily
        if row.get("fog_likely")
    ]
    fog_payload = {
        "enabled": fog_report.get("enabled", True),
        "threshold": fog_report.get("threshold", FOG_INDICATOR_THRESHOLD),
        "max_hours": (
            FOG_MAX_FORECAST_HOURS
            if fog_horizon_hours is None
            else float(fog_horizon_hours)
        ),
        "days": fog_days,
        "variables_available": fog_report.get("variables_available") or {},
    }

    return {
        "site_id": site.id,
        "computed_at": computed_at,
        "timezone": site.timezone,
        "daily": daily,
        "values": values,
        "inverters": inverter_values,
        "strings": string_values,
        "inverter_daily": inverter_daily,
        "mppt_daily": mppt_daily,
        "hints": hints,
        "manual_snow_hints": manual_snow_hints,
        "snow_status": snow_status,
        "fog_detection": fog_payload,
        "nowcast": nowcast_report,
        "weather_model": weather_model_payload,
        "weather_model_requested": requested_model,
        "weather_model_used": used_model,
        "weather_model_fill": weather_model_payload["fill"],
        "weather_model_fallback": weather_model_payload["fallback"],
        "weather_model_note": weather_model_payload["note"],
    }

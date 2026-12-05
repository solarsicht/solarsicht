"""Snow coverage on the modules.

The model is deliberately simple and transparent:

* snow that fell during the last 72 hours (or an existing snow pack on the
  ground) covers a shallow roof almost completely (≤ 50° tilt),
* 50–75° surfaces are covered only partially,
* vertical facades (≥ 75°) keep a strip at the lower module edge because
  snow cannot slide off there.  The default strip is 15 % of the module
  area; with more than 20 cm snow on the ground the lower edge can be buried
  deeper, so 30 % is assumed.  Framed and frameless modules are not
  distinguished (assumption, as requested).

Coverage thaws hour by hour using irradiance in the module plane, air
temperature and tilt.  Steep, sunny surfaces become free earlier.  Manual
overrides always take precedence and are never overwritten by the model or
by feedback from measured values.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config_model import Mppt, Site

# --- Named assumptions / thresholds -------------------------------------
# Open-Meteo provides snowfall in cm per hour.  The hourly value is small even
# during a real snow event, so 1 cm/h (the NREL default) is far too strict.
SNOWFALL_LOOKBACK_HOURS = 72
SNOWFALL_EVENT_CM_PER_HOUR = 0.10  # assumption: any measurable hourly snowfall
COLD_TEMP_C = 1.0  # requirement: snow only sticks/remains at ≤ +1 °C
INITIAL_GROUND_SNOW_CM = 1.0  # existing snow pack can cover modules
DEEP_GROUND_SNOW_CM = 20.0  # lower facade edge can be buried deeper
FULL_COVER_TILT_DEG = 50.0
VERTICAL_TILT_DEG = 75.0
VERTICAL_EDGE_COVERAGE = 0.15  # assumption: lower 15 % of a vertical module
VERTICAL_EDGE_COVERAGE_DEEP = 0.30  # assumption: buried lower edge
SNOW_EVENT_START_COVERAGE = 0.02

# Melt is intentionally conservative in cold weather and clearly stronger in
# sun and above freezing.  These are empirical assumptions, not measured
# coefficients: ~4–6 sunny hours free a 36° roof at +5 °C, a 90° facade is
# about one to two hours earlier.
BASE_MELT_PER_HOUR = 0.00005  # very slow sublimation below freezing
RADIATION_MELT_PER_HOUR = 0.35  # at 1000 W/m² module plane
TEMP_MELT_PER_HOUR = 0.015  # per °C above zero
MIN_MELT_TILT_FACTOR = 0.55
# Assumption: the remaining lower edge of a vertical module is shaded by the
# frame/ground and holds snow much longer than the open roof surface.
VERTICAL_EDGE_MELT_FACTOR = 0.15
STEEP_MELT_FACTOR = 0.60


class UnknownMpptError(KeyError):
    """Raised when a manual snow switch references an unknown MPPT."""


def apply_manual_snow(
    site: "Site",
    mppt_id: str,
    *,
    active: bool,
    coverage_pct: float = 100.0,
    until: str = "manual",
    now: datetime | None = None,
) -> "Site":
    """Return a copy of *site* with the manual snow switch of one MPPT set.

    This is the single implementation used by the REST endpoint and by the
    Home Assistant MQTT switch, so both paths behave identically.
    """

    from .config_model import Site

    data = site.model_dump(mode="json")
    found = False
    set_at = (now or datetime.now(site.tz)).isoformat() if active else None
    for inverter in data.get("inverters", []):
        for mppt in inverter.get("mppts", []):
            if mppt.get("id") != mppt_id:
                continue
            found = True
            mppt["snow"] = {
                "model_enabled": bool(
                    (mppt.get("snow") or {}).get("model_enabled", True)
                ),
                "manual": {
                    "active": bool(active),
                    "coverage_pct": float(coverage_pct),
                    "until": until,
                    "set_at": set_at,
                },
            }
    if not found:
        raise UnknownMpptError(mppt_id)
    return Site.model_validate(data)


def _utc_index(times: pd.DatetimeIndex | pd.Series | list) -> pd.DatetimeIndex:
    index = pd.DatetimeIndex(times)
    if index.tz is None:
        return index.tz_localize("UTC")
    return index.tz_convert("UTC")


def _series(values, index: pd.DatetimeIndex, default: float = 0.0) -> pd.Series:
    """Align a value series to the UTC index, accepting local timestamps."""

    if isinstance(values, pd.Series):
        series = values.copy()
        if isinstance(series.index, pd.DatetimeIndex):
            if series.index.tz is None:
                series.index = series.index.tz_localize("UTC")
            else:
                series.index = series.index.tz_convert("UTC")
            series = series[~series.index.duplicated(keep="first")].sort_index()
            series = series.reindex(index)
        elif len(series) == len(index):
            series.index = index
        else:
            raise ValueError("value series length does not match the time index")
    else:
        array = np.asarray(values, dtype=float)
        if array.ndim == 0:
            array = np.full(len(index), float(array))
        if array.size != len(index):
            raise ValueError("values length does not match the time index")
        series = pd.Series(array, index=index, dtype=float)

    return series.interpolate(method="time", limit_direction="both").fillna(default)


def tilt_coverage(tilt: float, ground_snow_cm: float = 0.0) -> float:
    """Coverage right after a snow event, depending only on tilt.

    ≤ 50°: fully covered.  50–75°: linearly less.  ≥ 75°: only the lower
    module edge remains covered.  More than 20 cm ground snow raises that
    edge share from 15 % to 30 % (assumption: the lower edge is buried).
    """

    angle = float(np.clip(tilt, 0.0, 90.0))
    edge = (
        VERTICAL_EDGE_COVERAGE_DEEP
        if float(ground_snow_cm) > DEEP_GROUND_SNOW_CM
        else VERTICAL_EDGE_COVERAGE
    )
    if angle <= FULL_COVER_TILT_DEG:
        return 1.0
    if angle >= VERTICAL_TILT_DEG:
        return edge
    fraction = (angle - FULL_COVER_TILT_DEG) / (
        VERTICAL_TILT_DEG - FULL_COVER_TILT_DEG
    )
    return float(1.0 - fraction * (1.0 - edge))


def model_snow_coverage(
    times: pd.DatetimeIndex,
    weather: pd.DataFrame,
    poa_global: pd.Series,
    site: "Site",
    mppt: "Mppt",
    *,
    with_reasons: bool = False,
):
    """Physical snow coverage (0..1) for one MPPT, without manual override.

    Returns a ``Series`` by default.  With ``with_reasons=True`` a tuple
    ``(coverage, reasons)`` is returned; each reason is one of
    ``"Schneefall erkannt"``, ``"abgetaut"`` or ``None``.
    """

    index = _utc_index(times)
    if not mppt.snow.model_enabled:
        empty = pd.Series(0.0, index=index, name="snow_coverage")
        if with_reasons:
            return empty, pd.Series(None, index=index, dtype=object)
        return empty

    def column(name: str, default: float = 0.0) -> pd.Series:
        if name in weather.columns:
            return _series(weather[name], index, default)
        return pd.Series(default, index=index, dtype=float)

    snowfall = column("snowfall_cm").clip(lower=0)
    temp_air = column("temp_air", 0.0)
    poa = _series(poa_global, index).clip(lower=0)
    ground_cm = (
        (column("snow_depth_m") * 100.0).clip(lower=0)
        if "snow_depth_m" in weather.columns
        else pd.Series(0.0, index=index)
    )

    # Snow that fell early in the 72 h window still counts at the beginning
    # of the frame.  The running state then thaws it; we do not reset the
    # roof every step just because ground snow is still lying around.
    recent_snow = snowfall.rolling(
        f"{SNOWFALL_LOOKBACK_HOURS}h", min_periods=1
    ).sum()
    first_has_snow = bool(
        recent_snow.iloc[0] >= SNOWFALL_EVENT_CM_PER_HOUR
        or ground_cm.iloc[0] >= INITIAL_GROUND_SNOW_CM
    )
    if first_has_snow and float(temp_air.iloc[0]) <= COLD_TEMP_C:
        state = tilt_coverage(float(mppt.tilt), float(ground_cm.iloc[0]))
    else:
        state = 0.0

    # Use seconds instead of raw integer ticks: pandas 3/4 may store
    # timestamps in microseconds, so dividing by a nanosecond constant would
    # make melt 1000× too slow (the bug that kept facades covered).
    seconds = index.to_series().diff().dt.total_seconds().fillna(0.0).to_numpy()
    dt_hours = np.clip(seconds / 3600.0, 0.0, 1.5)
    # Steep surfaces receive more effective irradiance and shed earlier.
    tilt_factor = MIN_MELT_TILT_FACTOR + (1.0 - MIN_MELT_TILT_FACTOR) * np.sin(
        np.radians(np.clip(float(mppt.tilt), 0.0, 90.0))
    )
    # A higher setting of the existing slider means faster sliding.
    slide_setting = float(getattr(site.model, "snow_slide", 0.3))
    slide_scale = 0.6 + 1.4 * np.clip(slide_setting, 0.0, 1.0)
    if float(mppt.tilt) >= VERTICAL_TILT_DEG:
        edge_melt_factor = VERTICAL_EDGE_MELT_FACTOR
    elif float(mppt.tilt) > FULL_COVER_TILT_DEG:
        edge_melt_factor = STEEP_MELT_FACTOR
    else:
        edge_melt_factor = 1.0

    coverage_values = np.zeros(len(index), dtype=float)
    reasons = np.full(len(index), None, dtype=object)
    for i in range(len(index)):
        temperature = float(temp_air.iloc[i])
        irradiance = float(poa.iloc[i])
        new_snow = (
            float(snowfall.iloc[i]) >= SNOWFALL_EVENT_CM_PER_HOUR
            and temperature <= COLD_TEMP_C
        )
        if new_snow:
            target = tilt_coverage(float(mppt.tilt), float(ground_cm.iloc[i]))
            state = max(state, target)
            reasons[i] = "Schneefall erkannt"
        elif i == 0 and state > 0:
            reasons[i] = "Schneefall erkannt"

        if state > 0 and not new_snow:
            melt = (
                BASE_MELT_PER_HOUR
                + RADIATION_MELT_PER_HOUR * max(irradiance, 0.0) / 1000.0
                + TEMP_MELT_PER_HOUR * max(temperature, 0.0)
            )
            melt *= tilt_factor * slide_scale * edge_melt_factor
            next_state = max(0.0, state - melt * dt_hours[i])
            if next_state <= 0.0 < state:
                reasons[i] = "abgetaut"
            state = next_state

        if state > 0.0 and reasons[i] is None:
            reasons[i] = "Schneefall erkannt"
        coverage_values[i] = min(1.0, max(0.0, state))

    coverage = pd.Series(coverage_values, index=index, name="snow_coverage")
    if with_reasons:
        return coverage, pd.Series(reasons, index=index, name="snow_reason")
    return coverage


def _manual_mask(
    manual,
    times_local: pd.DatetimeIndex,
    model_coverage: pd.Series,
    temp_air: pd.Series,
    site: "Site",
    now: datetime,
) -> tuple[np.ndarray, float]:
    """Return (rows overridden, override coverage) for the manual switch."""

    mask = np.zeros(len(times_local), dtype=bool)
    if not manual.active:
        return mask, 0.0

    if manual.set_at is None:
        set_at = now
    elif manual.set_at.tzinfo is None:
        set_at = manual.set_at.replace(tzinfo=site.tz)
    else:
        set_at = manual.set_at
    set_at_local = pd.Timestamp(set_at).tz_convert(site.timezone)
    start_utc = pd.Timestamp(set_at_local).tz_convert("UTC")

    if manual.until == "manual":
        mask = times_local >= set_at_local
    elif manual.until == "tomorrow":
        end_local = (set_at_local + pd.Timedelta(days=1)).normalize()
        mask = (times_local >= set_at_local) & (times_local < end_local)
    else:  # "thaw"
        after = times_local >= set_at_local
        thawed = after & (model_coverage.to_numpy() <= 1e-6) & (temp_air.to_numpy() > 2.0)
        if thawed.any():
            end_local = times_local[np.argmax(thawed)]
            mask = (times_local >= set_at_local) & (times_local < end_local)
        else:
            mask = after

    # Guard against a set_at in the future and align to the UTC index.
    mask &= pd.DatetimeIndex(times_local).tz_convert("UTC") >= start_utc
    return mask, float(manual.coverage_pct) / 100.0


def manual_snow_mask(
    times: pd.DatetimeIndex,
    weather: pd.DataFrame,
    site: "Site",
    mppt: "Mppt",
    now: datetime | None = None,
) -> pd.Series:
    """Boolean Series: where the user's manual snow override is active."""

    index = _utc_index(times)
    result_index = pd.DatetimeIndex(times)
    manual = mppt.snow.manual
    if not manual.active:
        return pd.Series(False, index=result_index, name="manual_snow")
    if now is None:
        now = datetime.now(tz=site.tz)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=site.tz)
    temp = (
        _series(weather["temp_air"], index, 0.0)
        if "temp_air" in weather.columns
        else pd.Series(0.0, index=index)
    )
    local = index.tz_convert(site.timezone)
    mask, _coverage = _manual_mask(
        manual, local, pd.Series(0.0, index=index), temp, site, now
    )
    return pd.Series(mask, index=result_index, name="manual_snow")


def snow_coverage(
    times: pd.DatetimeIndex,
    weather: pd.DataFrame,
    poa_global: pd.Series,
    site: "Site",
    mppt: "Mppt",
    now: datetime | None = None,
) -> pd.Series:
    """Coverage 0..1 for one MPPT including the manual override.

    ``weather`` is expected to be indexed like ``times`` and to contain
    ``snowfall_cm`` (cm/h), ``temp_air`` (C) and optionally
    ``snow_depth_m``.  Manual overrides have priority over the model.
    """

    index = _utc_index(times)
    result_index = pd.DatetimeIndex(times)
    model_coverage = model_snow_coverage(index, weather, poa_global, site, mppt)

    manual = mppt.snow.manual
    if not manual.active:
        return pd.Series(
            model_coverage.clip(0.0, 1.0).to_numpy(),
            index=result_index,
            name="snow_coverage",
        )

    if now is None:
        now = datetime.now(tz=site.tz)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=site.tz)

    temp = (
        _series(weather["temp_air"], index, 0.0)
        if "temp_air" in weather.columns
        else pd.Series(0.0, index=index)
    )
    local = index.tz_convert(site.timezone)
    mask, override = _manual_mask(manual, local, model_coverage, temp, site, now)

    result = model_coverage.copy()
    result.loc[mask] = override
    return pd.Series(
        result.clip(0.0, 1.0).to_numpy(),
        index=result_index,
        name="snow_coverage",
    )

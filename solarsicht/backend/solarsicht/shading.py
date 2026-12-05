"""Horizon, obstacle and manual shading for SolarSicht."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config_model import Mppt, Site


def _as_utc_index(times: pd.DatetimeIndex | pd.Series | list) -> pd.DatetimeIndex:
    index = pd.DatetimeIndex(times)
    if index.tz is None:
        return index.tz_localize("UTC")
    return index.tz_convert("UTC")


def _solar_columns(
    times: pd.DatetimeIndex, solar_pos: pd.DataFrame
) -> tuple[np.ndarray, np.ndarray]:
    """Return (apparent_elevation, azimuth) aligned positionally to *times*."""

    if not isinstance(solar_pos, pd.DataFrame):
        raise TypeError("solar_pos must be a pandas DataFrame with solar position")

    elevation_col = "apparent_elevation" if "apparent_elevation" in solar_pos else "elevation"
    if elevation_col not in solar_pos or "azimuth" not in solar_pos:
        raise ValueError("solar_pos needs apparent_elevation/elevation and azimuth columns")

    if len(solar_pos) != len(times):
        raise ValueError("solar_pos and times must have the same length")

    elevation = pd.to_numeric(solar_pos[elevation_col], errors="coerce").to_numpy(dtype=float)
    azimuth = pd.to_numeric(solar_pos["azimuth"], errors="coerce").to_numpy(dtype=float)
    return elevation, azimuth


def horizon_elevation(azimuth: np.ndarray | pd.Series, horizon: list[float]) -> np.ndarray:
    """Linearly interpolate the 72-point horizon at arbitrary azimuths.

    The horizon array covers 0..355 degrees in 5 degree steps.  For
    interpolation the value at 360 degrees is the value at 0 degrees, so
    the profile is continuous across north.
    """

    horizon_values = np.asarray(horizon, dtype=float)
    if horizon_values.size != 72:
        raise ValueError("horizon must contain exactly 72 values")
    angles = np.arange(0.0, 361.0, 5.0)
    values = np.concatenate([horizon_values, horizon_values[:1]])
    az = np.mod(np.asarray(azimuth, dtype=float), 360.0)
    return np.interp(az, angles, values)


def azimuth_in_sector(
    azimuth: np.ndarray | pd.Series, az_from: float, az_to: float
) -> np.ndarray:
    """Return a mask for an azimuth sector, correctly wrapping over north."""

    az = np.mod(np.asarray(azimuth, dtype=float), 360.0)
    start = float(az_from) % 360.0
    end = float(az_to) % 360.0
    if float(az_from) == 0.0 and float(az_to) == 360.0:
        return np.ones(az.shape, dtype=bool)
    if start <= end:
        return (az >= start) & (az <= end)
    return (az >= start) | (az <= end)


def direct_shading_factor(
    times: pd.DatetimeIndex,
    solar_pos: pd.DataFrame,
    site: "Site",
    mppt: "Mppt",
) -> pd.Series:
    """Fraction of the direct beam that reaches one MPPT (0..1).

    The factor combines three effects:

    * terrain horizon (interpolated from the 72 values),
    * global site obstacles and MPPT-specific obstacles,
    * the optional manual shading profile (monthly or 12x24 grid) in
      local time.

    A value of 0 means the sun is hidden, 1 means unobstructed.
    """

    index = _as_utc_index(times)
    result_index = pd.DatetimeIndex(times)
    elevation, azimuth = _solar_columns(index, solar_pos)

    factor = np.ones(len(index), dtype=float)
    factor[~np.isfinite(elevation) | ~np.isfinite(azimuth)] = 0.0
    factor[elevation <= 0.0] = 0.0

    # Terrain horizon.
    horizon = horizon_elevation(azimuth, site.horizon)
    factor[elevation < horizon] = 0.0

    # Geometrical obstacles: site-wide + MPPT-specific.
    for obstacle in list(site.obstacles) + list(mppt.obstacles):
        blocked = azimuth_in_sector(azimuth, obstacle.az_from, obstacle.az_to)
        below = elevation < float(obstacle.height)
        factor[blocked & below] = 0.0

    # Manual shading profile, evaluated in the site's local time.
    profile = mppt.shading_profile
    if profile.mode != "off":
        local = index.tz_convert(site.timezone)
        months = local.month.to_numpy() - 1
        hours = local.hour.to_numpy()
        if profile.mode == "monthly":
            shading = np.asarray(profile.monthly, dtype=float)[months]
        else:
            grid = np.asarray(profile.grid, dtype=float)
            shading = grid[months, hours]
        factor *= 1.0 - np.clip(shading, 0.0, 100.0) / 100.0

    factor = np.clip(np.nan_to_num(factor, nan=0.0), 0.0, 1.0)
    return pd.Series(
        factor, index=result_index, name="direct_shading_factor", dtype=float
    )

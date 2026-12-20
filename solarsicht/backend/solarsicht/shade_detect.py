"""Shading detection from measured MPPT power (no automatic changes).

Idea: shading by terrain, trees or buildings depends only on the sun
position.  On clear days we compare the measured power of every MPPT with a
clear-sky model of the same MPPT WITHOUT any shading and estimate how much of
the direct beam arrives (``t``: 1 = free, 0 = hidden).  Results are binned on
a sky map (azimuth x elevation).  Only cells confirmed on several clear days
become a suggestion.  The user applies a suggestion explicitly; nothing is
written to the configuration by this module.

Steps per MPPT:

1. 5-minute mean power from the archive (``mppt_samples``).
2. Clear-sky POA (beam + diffuse) for the MPPT orientation, unshaded.
3. Per day a scale ``s`` (90th percentile of measured/expected) absorbs kWp,
   temperature and soiling errors, so only the *shape* of the day is used.
4. A day is "clear" when enough samples sit close to ``s`` and the scale is
   plausible.  Cloud dips land at random sun positions and do not repeat;
   shading repeats at the same sun position.
5. ``t = (P/(s*kWp) - diffuse) / beam`` per sample, median per sky cell.
6. Hidden cells -> obstacle sectors; partly shaded cells (tree crowns) ->
   month x hour percentage grid.  A consistently low ``s`` is reported as a
   permanent loss (e.g. mismatched parallel strings), not as shading.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd
import pvlib

from .iam import reflection_corrected

if TYPE_CHECKING:  # pragma: no cover
    from .config_model import Mppt, Site

AZ_STEP = 2.5
EL_STEP = 1.0
MIN_ELEVATION = 2.0
MIN_BEAM_SHARE = 0.35          # beam share of POA needed to judge a sample
CLEAR_NEAR = 0.85              # sample counts as "sunny" if r >= CLEAR_NEAR * s
CLEAR_MIN_SHARE = 0.35         # share of sunny samples for a clear day
CLEAR_MIN_SAMPLES = 24         # at least 2 h of judged daylight
MIN_DAYS_CELL = 2              # cell needs this many clear days
HIDDEN_T = 0.25
PARTIAL_T = 0.8
GRID_MIN_PCT = 10
LOSS_FACTOR = 0.7              # median scale below this -> permanent loss hint
LOSS_MIN_DAYS = 3


@dataclass
class MpptResult:
    mppt_id: str
    name: str
    entity: str | None
    status: str
    clear_days: list[str]
    cells: list[dict[str, Any]]
    obstacles: list[dict[str, Any]]
    grid: dict[str, dict[str, int]]
    loss_hint: dict[str, Any] | None
    scale_median: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "mppt_id": self.mppt_id,
            "name": self.name,
            "entity": self.entity,
            "status": self.status,
            "clear_days": self.clear_days,
            "cells": self.cells,
            "obstacles": self.obstacles,
            "grid": self.grid,
            "loss_hint": self.loss_hint,
            "scale_median": self.scale_median,
        }


def _clear_sky_poa(index: pd.DatetimeIndex, site: "Site", mppt: "Mppt") -> pd.DataFrame:
    """Unshaded clear-sky beam/diffuse on the MPPT plane plus sun position."""

    solar = pvlib.solarposition.get_solarposition(
        index, site.latitude, site.longitude, altitude=site.elevation
    )
    location = pvlib.location.Location(
        site.latitude, site.longitude, tz="UTC", altitude=site.elevation
    )
    clear = location.get_clearsky(index, model="ineichen", solar_position=solar)
    dni_extra = pvlib.irradiance.get_extra_radiation(index)
    poa = pvlib.irradiance.get_total_irradiance(
        surface_tilt=float(mppt.tilt),
        surface_azimuth=float(mppt.azimuth),
        solar_zenith=solar["apparent_zenith"],
        solar_azimuth=solar["azimuth"],
        dni=clear["dni"],
        ghi=clear["ghi"],
        dhi=clear["dhi"],
        dni_extra=dni_extra,
        albedo=site.model.albedo,
        model="haydavies",
    )
    if site.model.reflection_losses:
        beam, diffuse = reflection_corrected(
            poa, float(mppt.tilt), float(mppt.azimuth), solar["apparent_zenith"], solar["azimuth"]
        )
    else:
        beam = poa["poa_direct"].fillna(0.0).clip(lower=0.0)
        diffuse = poa["poa_diffuse"].fillna(0.0).clip(lower=0.0)
    return pd.DataFrame(
        {
            "beam": beam,
            "diffuse": diffuse,
            "az": solar["azimuth"].astype(float),
            "el": solar["apparent_elevation"].astype(float),
        },
        index=index,
    )


def _day_frame(power: pd.Series, site: "Site", mppt: "Mppt") -> pd.DataFrame:
    index = pd.DatetimeIndex(power.index)
    if index.tz is None:
        index = index.tz_localize("UTC")
    index = index.tz_convert("UTC")
    frame = _clear_sky_poa(index, site, mppt)
    kwp = max(float(mppt.power_kwp), 0.01)
    frame["p"] = power.to_numpy(dtype=float)
    # Expected W at the given clear-sky POA for 1x scale (1 kWp @ 1000 W/m2 = 1000 W).
    frame["exp"] = kwp * (frame["beam"] + frame["diffuse"])
    frame["local"] = frame.index.tz_convert(site.timezone)
    return frame


def _evaluate_day(frame: pd.DataFrame) -> tuple[bool, float, pd.DataFrame]:
    """Return (is_clear, scale, judged samples with column t)."""

    usable = frame[(frame["el"] > MIN_ELEVATION) & (frame["exp"] > 0)].copy()
    share = usable["beam"] / (usable["beam"] + usable["diffuse"]).replace(0, np.nan)
    usable = usable[share >= MIN_BEAM_SHARE]
    if len(usable) < CLEAR_MIN_SAMPLES:
        return False, float("nan"), usable.iloc[0:0]
    ratio = (usable["p"] / usable["exp"]).clip(lower=0.0)
    scale = float(np.nanpercentile(ratio, 90))
    if not math.isfinite(scale) or scale < 0.15:
        return False, scale, usable.iloc[0:0]
    sunny_share = float((ratio >= CLEAR_NEAR * scale).mean())
    # Clear-day test: a good part of the day sits on the scale level and the
    # sunny samples are not scattered (cloud edges).
    sunny = ratio[ratio >= CLEAR_NEAR * scale]
    spread = float(sunny.std() / scale) if len(sunny) > 3 else 1.0
    is_clear = sunny_share >= CLEAR_MIN_SHARE and spread <= 0.12
    kwp_scale = usable["exp"] / (usable["beam"] + usable["diffuse"])  # = kWp
    normalized = usable["p"] / (scale * kwp_scale)                    # W/m2 equivalent
    t = (normalized - usable["diffuse"]) / usable["beam"].replace(0, np.nan)
    usable["t"] = t.clip(lower=0.0, upper=1.2)
    return is_clear, scale, usable


def _cell_key(az: float, el: float) -> tuple[float, float]:
    return (
        math.floor(az / AZ_STEP) * AZ_STEP + AZ_STEP / 2,
        math.floor(el / EL_STEP) * EL_STEP + EL_STEP / 2,
    )


def _obstacles_from_cells(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Hidden cells -> per-azimuth hidden height -> merged sectors."""

    by_az: dict[float, dict[str, float]] = {}
    for cell in cells:
        slot = by_az.setdefault(cell["az"], {"hidden": -1.0, "free": 99.0})
        if cell["t"] <= HIDDEN_T:
            slot["hidden"] = max(slot["hidden"], cell["el"] + EL_STEP / 2)
        elif cell["t"] >= PARTIAL_T:
            slot["free"] = min(slot["free"], cell["el"] - EL_STEP / 2)
    heights: list[tuple[float, float]] = []
    for az in sorted(by_az):
        slot = by_az[az]
        if slot["hidden"] <= 0:
            continue
        # A free cell below the hidden one means a gap, keep the lower edge.
        height = min(slot["hidden"], slot["free"]) if slot["free"] < slot["hidden"] else slot["hidden"]
        if height >= 1.0:
            heights.append((az, round(height, 1)))
    sectors: list[dict[str, Any]] = []
    for az, height in heights:
        if (
            sectors
            and abs(az - AZ_STEP / 2 - sectors[-1]["az_to"]) < 1e-6
            and abs(height - sectors[-1]["_h"][-1]) <= 3.0
        ):
            sectors[-1]["az_to"] = az + AZ_STEP / 2
            sectors[-1]["_h"].append(height)
        else:
            sectors.append({"az_from": az - AZ_STEP / 2, "az_to": az + AZ_STEP / 2, "_h": [height]})
    result = []
    for sector in sectors:
        if sector["az_to"] - sector["az_from"] < AZ_STEP * 2 - 1e-6:
            continue  # single cells are noise
        result.append(
            {
                "az_from": round(sector["az_from"], 1),
                "az_to": round(sector["az_to"], 1),
                # Hidden cells only give a lower bound for the obstacle (the
                # sun was there and hidden; higher up it was never seen).
                # The highest confirmed edge is the best estimate.
                "height": round(float(max(sector["_h"])), 1),
                "source": "messung",
            }
        )
    return result


def analyze_mppt(
    site: "Site", mppt: "Mppt", power: pd.Series | None
) -> MpptResult:
    entity = getattr(mppt, "ha_power_entity", None)
    empty = MpptResult(mppt.id, mppt.name, entity, "keine_quelle", [], [], [], {}, None, None)
    if power is None or power.dropna().empty:
        return empty
    power = power.dropna()
    frame_all = _day_frame(power, site, mppt)
    clear_days: list[str] = []
    scales: list[float] = []
    judged: list[pd.DataFrame] = []
    for day, frame in frame_all.groupby(frame_all["local"].dt.date):
        is_clear, scale, usable = _evaluate_day(frame)
        if is_clear:
            clear_days.append(day.isoformat())
            scales.append(scale)
            usable = usable.assign(day=day.isoformat())
            judged.append(usable)
    if not judged:
        empty.status = "zu_wenig_daten"
        return empty

    data = pd.concat(judged)
    keys = [_cell_key(a, e) for a, e in zip(data["az"], data["el"])]
    data["caz"] = [k[0] for k in keys]
    data["cel"] = [k[1] for k in keys]
    cells: list[dict[str, Any]] = []
    for (caz, cel), group in data.groupby(["caz", "cel"]):
        per_day = group.groupby("day")["t"].median()
        cells.append(
            {
                "az": float(caz),
                "el": float(cel),
                "t": round(float(per_day.median()), 2),
                "n": int(per_day.size),
            }
        )
    confirmed = [cell for cell in cells if cell["n"] >= MIN_DAYS_CELL]
    obstacles = _obstacles_from_cells(confirmed)

    # Partial shading grid: month x local hour, only where the sun is above
    # the suggested obstacles and the beam is clearly reduced.
    grid: dict[str, dict[str, int]] = {}
    confirmed_map = {(c["az"], c["el"]): c for c in confirmed}
    partial_rows = []
    for _, row in data.iterrows():
        cell = confirmed_map.get((row["caz"], row["cel"]))
        if cell is None or cell["t"] <= HIDDEN_T:
            continue
        partial_rows.append((row["local"].month, row["local"].hour, row["day"], 1.0 - min(1.0, cell["t"])))
    if partial_rows:
        partial = pd.DataFrame(partial_rows, columns=["month", "hour", "day", "loss"])
        for (month, hour), group in partial.groupby(["month", "hour"]):
            if group["day"].nunique() < MIN_DAYS_CELL:
                continue
            pct = int(round(float(group["loss"].mean()) * 100 / 5) * 5)
            if pct >= GRID_MIN_PCT:
                grid.setdefault(str(int(month)), {})[str(int(hour))] = min(pct, 90)

    scale_median = float(np.median(scales)) if scales else None
    loss_hint = None
    if scale_median is not None and len(scales) >= LOSS_MIN_DAYS and scale_median < LOSS_FACTOR:
        loss_hint = {
            "factor": round(scale_median, 2),
            "text": (
                f"Liefert an klaren Tagen auch bei freier Sonne nur rund {round(scale_median * 100)} % "
                "der berechneten Leistung. Das ist keine Verschattung, sondern ein Dauerverlust – "
                "z. B. ungleich lange Strings parallel, falsche kWp-Angabe, defekte Module oder Schmutz."
            ),
        }
    status = "ok" if (obstacles or grid or confirmed) else "zu_wenig_daten"
    return MpptResult(
        mppt.id,
        mppt.name,
        entity,
        status,
        clear_days,
        cells,
        obstacles,
        grid,
        loss_hint,
        round(scale_median, 3) if scale_median is not None else None,
    )


def _grid_from_profile(mppt: "Mppt") -> dict[str, dict[str, int]]:
    profile = mppt.shading_profile
    result: dict[str, dict[str, int]] = {}
    if profile.mode != "grid":
        return result
    for month_index, row in enumerate(profile.grid):
        for hour, value in enumerate(row):
            if value:
                result.setdefault(str(month_index + 1), {})[str(hour)] = int(round(value))
    return result


def is_new(result: dict[str, Any], mppt: "Mppt") -> bool:
    """Does the suggestion differ from what is stored for the MPPT?"""

    stored = sorted(
        (round(o.az_from), round(o.az_to), round(o.height))
        for o in mppt.obstacles
        if getattr(o, "source", "manual") == "messung"
    )
    suggested = sorted(
        (round(o["az_from"]), round(o["az_to"]), round(o["height"])) for o in result["obstacles"]
    )
    if suggested and suggested != stored:
        return True
    stored_grid = _grid_from_profile(mppt)
    for month, hours in result["grid"].items():
        for hour, pct in hours.items():
            if abs(int(stored_grid.get(month, {}).get(hour, 0)) - int(pct)) >= 10:
                return True
    return False


def apply_to_mppt(mppt: "Mppt", result: dict[str, Any], *, obstacles: bool, grid: bool) -> None:
    """Write a suggestion into an MPPT config object (caller saves the site)."""

    from .config_model import Obstacle  # local import: avoid cycles

    if obstacles:
        kept = [o for o in mppt.obstacles if getattr(o, "source", "manual") != "messung"]
        new = [
            Obstacle(az_from=o["az_from"], az_to=o["az_to"], height=o["height"], source="messung")
            for o in result["obstacles"]
        ]
        mppt.obstacles = kept + new
    if grid and result["grid"]:
        profile = mppt.shading_profile
        matrix = [list(row) for row in profile.grid]
        for month, hours in result["grid"].items():
            month_index = int(month) - 1
            # Replace the whole month row with the measured values.
            matrix[month_index] = [0.0] * 24
            for hour, pct in hours.items():
                matrix[month_index][int(hour)] = float(pct)
        profile.grid = matrix
        profile.mode = "grid"


def summary_payload(
    results: dict[str, dict[str, Any]], samples_days: int, generated_at: datetime | None
) -> dict[str, Any]:
    return {
        "generated_at": generated_at.isoformat() if generated_at else None,
        "samples_days": samples_days,
        "mppts": results,
    }

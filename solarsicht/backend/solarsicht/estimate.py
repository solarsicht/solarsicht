"""Fast annual yield estimate for the planner (clearly a rough estimate).

The planner is also usable before the real system exists.  A full weather
simulation would need a year of historical data; for a mounting aid a
clear-sky calculation with a conservative Central-European factor is
sufficient.  The result is deliberately labelled as an estimate and is not
used anywhere in the forecast.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import pandas as pd
import pvlib

from .config_model import Site, planner_surface_kwp
from .planner_geometry import surface_modules

LOGGER = logging.getLogger("solarsicht.estimate")

# 0.55 turns the pure clear-sky yield of a Central-European site into a
# plausible all-weather annual yield (clouds, temperature, soiling, ...).
DEFAULT_FACTOR = 0.55
ESTIMATE_YEAR = 2023  # 365 days, no leap-day special case


def _surface_energy(
    site: Site,
    azimuth: float,
    tilt: float,
    kwp: float,
    solar_position: pd.DataFrame,
    clearsky: pd.DataFrame,
    dni_extra: pd.Series,
    factor: float,
) -> float:
    if kwp <= 0:
        return 0.0
    poa = pvlib.irradiance.get_total_irradiance(
        float(tilt),
        float(azimuth),
        solar_position["apparent_zenith"],
        solar_position["azimuth"],
        clearsky["dni"],
        clearsky["ghi"],
        clearsky["dhi"],
        dni_extra=dni_extra,
        model="haydavies",
    )
    plane = poa["poa_global"].fillna(0.0).clip(lower=0.0)
    annual = float((plane / 1000.0).sum() * float(kwp) * float(factor))
    return round(max(0.0, annual), 1)


def estimate_planner_yields(
    site: Site,
    *,
    year: int = ESTIMATE_YEAR,
    factor: float = DEFAULT_FACTOR,
) -> dict[str, Any]:
    """Return the annual yield estimate per planner surface and in total."""

    start = datetime(int(year), 1, 1, 0, 0, tzinfo=site.tz)
    end = datetime(int(year), 12, 31, 23, 0, tzinfo=site.tz)
    times = pd.date_range(start, end, freq="h", tz=site.timezone)

    location = pvlib.location.Location(
        site.latitude, site.longitude, tz=site.timezone, altitude=site.elevation
    )
    solar_position = location.get_solarposition(times)
    clearsky = location.get_clearsky(times, model="ineichen")
    dni_extra = pvlib.irradiance.get_extra_radiation(times)

    module_types = {item.id: item for item in site.planner.module_types}
    surfaces: list[dict[str, Any]] = []
    total_kwh = 0.0
    total_kwp = 0.0
    for surface in site.planner.surfaces:
        module_type = module_types.get(surface.module_type_id or "")
        modules = (
            surface_modules(surface, module_type, site.planner.roof_parts)
            if module_type is not None
            else 0
        )
        kwp = planner_surface_kwp(
            surface, site.planner.module_types, site.planner.roof_parts
        )
        note = None
        if module_type is None:
            note = "Kein Modultyp zugeordnet."
        elif modules <= 0:
            note = "Keine Module platziert."
        annual = _surface_energy(
            site,
            surface.azimuth,
            surface.tilt,
            kwp,
            solar_position,
            clearsky,
            dni_extra,
            factor,
        )
        total_kwh += annual
        total_kwp += kwp
        surfaces.append(
            {
                "surface_id": surface.id,
                "name": surface.name,
                "kind": surface.kind,
                "modules": modules,
                "kwp": round(kwp, 3),
                "azimuth": round(float(surface.azimuth), 1),
                "tilt": round(float(surface.tilt), 1),
                "annual_kwh": annual,
                "annual_kwh_per_kwp": round(annual / kwp, 0) if kwp > 0 else 0,
                "note": note,
            }
        )

    return {
        "year": int(year),
        "factor": float(factor),
        "source": "pvlib-Klarhimmel",
        "label": "Grobe Schätzung: Klarhimmel × 0,55 für Mitteleuropa",
        "total_kwh": round(total_kwh, 1),
        "total_kwp": round(total_kwp, 3),
        "surfaces": surfaces,
    }


__all__ = ["estimate_planner_yields", "DEFAULT_FACTOR", "ESTIMATE_YEAR"]

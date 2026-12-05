"""Terrain horizon from the PVGIS service.

PVGIS uses a different azimuth convention than SolarSicht:

* PVGIS: ``0`` = south, ``-90`` = east, ``90`` = west, ``±180`` = north
* SolarSicht: ``0`` = north, ``90`` = east, ``180`` = south, ``270`` = west

The profile returned by PVGIS is converted to 72 values in 5 degree steps
and interpolated linearly (periodically across north).  Nothing is stored
automatically: the API returns the values and the user decides whether to
save them in the horizon dialog.
"""

from __future__ import annotations

import logging
import math
from typing import Any, Callable, Iterable

import httpx
import numpy as np

LOGGER = logging.getLogger("solarsicht.horizon")

PVGIS_HORIZON_URL = "https://re.jrc.ec.europa.eu/api/v5_2/printhorizon"
REQUEST_TIMEOUT = 25.0
HORIZON_POINTS = 72
HORIZON_STEP = 5.0


class HorizonError(RuntimeError):
    """Raised when PVGIS is unreachable or returns unusable data."""


def pvgis_azimuth_to_solarsicht(azimuth: float) -> float:
    """Convert a PVGIS azimuth (0 = south) to our convention (0 = north)."""

    return (float(azimuth) + 180.0) % 360.0


def _extract_profile(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise HorizonError("PVGIS lieferte keine gültige Antwort.")
    outputs = payload.get("outputs")
    if isinstance(outputs, dict):
        profile = outputs.get("horizon_profile")
        if profile is None:
            profile = outputs.get("horizon")
    else:
        profile = payload.get("horizon_profile")
    if not isinstance(profile, list) or not profile:
        raise HorizonError("PVGIS lieferte kein Geländehorizont-Profil.")
    return [item for item in profile if isinstance(item, dict)]


def convert_pvgis_profile(profile: Iterable[dict[str, Any]]) -> list[float]:
    """Convert PVGIS ``A``/``H`` points to 72 SolarSicht horizon values."""

    points: dict[float, float] = {}
    for item in profile:
        try:
            azimuth = float(item.get("A"))
            # PVGIS v5.2 uses "H_hor"; older/other variants used "H".
            raw_height = item.get("H_hor", item.get("H"))
            height = float(raw_height)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(azimuth) or not math.isfinite(height):
            continue
        converted = pvgis_azimuth_to_solarsicht(azimuth)
        # A few PVGIS responses contain both -180 and 180; both mean north.
        points[converted] = min(90.0, max(0.0, height))
    if not points:
        raise HorizonError("PVGIS lieferte kein auswertbares Geländehorizont-Profil.")

    angles = np.array(sorted(points), dtype=float)
    heights = np.array([points[angle] for angle in angles], dtype=float)

    # Periodic linear interpolation: duplicate the profile one turn to the
    # left and right so targets around 0/360 are handled correctly.
    extended_angles = np.concatenate([angles - 360.0, angles, angles + 360.0])
    extended_heights = np.concatenate([heights, heights, heights])
    targets = np.arange(0.0, 360.0, HORIZON_STEP)
    interpolated = np.interp(targets, extended_angles, extended_heights)
    return [round(float(value), 2) for value in interpolated]


def fetch_pvgis_horizon(
    latitude: float,
    longitude: float,
    *,
    getter: Callable[..., Any] | None = None,
) -> list[float]:
    """Fetch and convert the PVGIS horizon for a location.

    Raises :class:`HorizonError` with a German message on network errors or
    unusable responses.  ``getter`` is injectable for offline tests.
    """

    get = getter or httpx.get
    params = {
        "lat": f"{float(latitude):.6f}",
        "lon": f"{float(longitude):.6f}",
        "outputformat": "json",
    }
    try:
        response = get(PVGIS_HORIZON_URL, params=params, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise HorizonError(
            "PVGIS hat nicht rechtzeitig geantwortet. Bitte später erneut versuchen."
        ) from exc
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code if exc.response is not None else "?"
        raise HorizonError(f"PVGIS antwortete mit HTTP {status}.") from exc
    except httpx.HTTPError as exc:
        raise HorizonError(f"PVGIS ist nicht erreichbar: {exc}") from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise HorizonError("PVGIS lieferte keine gültige JSON-Antwort.") from exc
    return convert_pvgis_profile(_extract_profile(payload))

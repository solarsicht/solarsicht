"""Hourly PV yield for the planning simulation.

The module provides:

* a cached **PVGIS TMY** weather year (fallback: Open-Meteo archive of the
  previous year, last resort: a clearly labelled synthetic clear-sky year),
* one 8760 h series per planner surface with orientation, tilt, temperature
  and DC losses,
* an annual roof-obstacle shadow loss per surface.  The shadow geometry is a
  Python port of the relevant parts of ``frontend/src/lib/roofShadow.js`` so
  that the planning result uses the same chimney/skylight logic as the
  planner display.

Only hourly data is used; the planner's own forecast engine keeps its existing
15-minute/Open-Meteo path unchanged.
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

import httpx
import numpy as np
import pandas as pd
import pvlib

from .load_profiles import hourly_year_index
from .planner_geometry import grid_layout, surface_frame

LOGGER = logging.getLogger("solarsicht.pv_profile")

PVGIS_TMY_URL = "https://re.jrc.ec.europa.eu/api/v5_3/tmy"
OPEN_METEO_ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
CACHE_TTL_SECONDS = 365 * 24 * 3600
REQUEST_TIMEOUT = 40.0
# Ohne Module im Planer rechnen wir wie in Schritt 1 ohne Dachgrenze und
# nehmen bis zu 20 kWp an (früher 10 kWp – zu niedrig).
FALLBACK_KWP = 20.0
# Systemverluste ohne Wechselrichter: Leitungen, Mismatch, Verschmutzung, Modultoleranz,
# Verfügbarkeit. Zusammen mit 96 % Wechselrichter ≈ 13,6 % Gesamtverlust – entspricht
# dem PVGIS-Standardwert von 14 % (EU JRC, PVGIS-Hilfe "system loss").
DEFAULT_DC_LOSS_PCT = 10.0
DEFAULT_INVERTER_EFFICIENCY = 0.96
DEFAULT_TEMP_COEFF_PCT = -0.35
SHADOW_STEP_HOURS = 2

# Einfaches Flachkollektor-Modell für die optionale Solarthermie.  Die Werte
# sind Annahmen (typische Flachkollektor-Kennlinien nach SPF/ISE: η0 0,75–0,80,
# a1 3–4 W/(m²K), a2 0,01–0,02 W/(m²K²)); die Kollektor-Mitteltemperatur von
# 48 °C passt zu einem Warmwasserspeicher mit ca. 45–55 °C.  11 % Systemverluste
# decken Rohrleitungen, Wärmetauscher, Speicher und Regelung ab (Annahme; der
# Wert ist so gewählt, dass die typische Ausbeute einer 6-m²-Anlage im Modell
# bei 300–450 kWh/m²a liegt).
SOLAR_THERMAL_ETA0 = 0.75
SOLAR_THERMAL_A1_W_M2K = 3.5
SOLAR_THERMAL_A2_W_M2K2 = 0.015
SOLAR_THERMAL_MEAN_TEMP_C = 48.0
SOLAR_THERMAL_SYSTEM_LOSS_PCT = 11.0
# Fallback-Ausrichtung, wenn im Planer kein Hauptdach bekannt ist.
SOLAR_THERMAL_DEFAULT_TILT = 45.0
SOLAR_THERMAL_DEFAULT_AZIMUTH = 180.0

SURFACE_KINDS = {"roof", "wall", "ground"}


@dataclass
class PlanningWeather:
    frame: pd.DataFrame
    source: str
    year: int
    attribution: str
    is_fallback: bool = False
    warnings: list[str] | None = None


@dataclass
class PVSurface:
    surface_id: str
    name: str
    kwp: float
    azimuth: float
    tilt: float
    specific_kwh_per_kwp: np.ndarray
    annual_specific_kwh_per_kwp: float
    shadow_loss_pct: float
    is_assumption: bool = False
    kind: str = "roof"


def _weather_cache_dir(data_dir: str | Path | None) -> Path:
    if data_dir is None:
        data_dir = os.environ.get("DATA_DIR") or Path(__file__).resolve().parents[1] / "data"
    path = Path(data_dir) / "planning_weather"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_key(site: Any, year: int | None = None) -> str:
    lat = round(float(getattr(site, "latitude", 0.0)), 4)
    lon = round(float(getattr(site, "longitude", 0.0)), 4)
    elevation = round(float(getattr(site, "elevation", 0.0)), 0)
    return f"tmy_{lat:+.4f}_{lon:+.4f}_{elevation:.0f}_{year or 'tmy'}".replace("+", "p").replace("-", "m")


def _cache_paths(data_dir: str | Path | None, site: Any, year: int | None) -> tuple[Path, Path]:
    base = _weather_cache_dir(data_dir) / _cache_key(site, year)
    return base.with_suffix(".csv.gz"), base.with_suffix(".json")


def _parse_pvgis_tmy(payload: dict[str, Any], site: Any) -> pd.DataFrame:
    rows = (payload.get("outputs") or {}).get("tmy_hourly") or []
    if not rows:
        raise ValueError("PVGIS-Antwort enthält keine tmy_hourly-Daten")
    records: list[dict[str, Any]] = []
    times: list[pd.Timestamp] = []
    for row in rows:
        # PVGIS uses the key "time(UTC)" in the JSON response; older
        # responses / other endpoints use "time".
        stamp = str(row.get("time(UTC)") or row.get("time") or "")
        if len(stamp) < 13:
            continue
        try:
            parsed = pd.to_datetime(stamp, format="%Y%m%d:%H%M", utc=True)
        except (TypeError, ValueError):
            continue
        if parsed.month == 2 and parsed.day == 29:
            continue
        # A TMY is a sequence of typical months from different real years.
        # Re-base it onto one non-leap planning year so the hourly index is
        # continuous (Jan 1 … Dec 31) instead of jumping between years.
        times.append(
            pd.Timestamp(
                year=2023,
                month=parsed.month,
                day=parsed.day,
                hour=parsed.hour,
                tz="UTC",
            )
        )
        records.append(
            {
                "ghi": _num(row.get("G(h)")),
                "dni": _num(row.get("Gb(n)")),
                "dhi": _num(row.get("Gd(h)")),
                "temp_air": _num(row.get("T2m"), 10.0),
                "wind_speed": _num(row.get("WS10m"), 2.0),
                "relative_humidity": _num(row.get("RH", row.get("RH2m")), 60.0),
            }
        )
    if len(times) < 8000:
        raise ValueError(f"PVGIS lieferte nur {len(times)} Stunden")
    frame = pd.DataFrame(records, index=pd.DatetimeIndex(times))
    return _normalise_weather_frame(frame, site)


def _fetch_pvgis(site: Any) -> pd.DataFrame:
    params = {
        "lat": float(getattr(site, "latitude")),
        "lon": float(getattr(site, "longitude")),
        "outputformat": "json",
        "browser": "0",
    }
    with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        response = client.get(PVGIS_TMY_URL, params=params, headers={"User-Agent": "SolarSicht/1.0"})
        response.raise_for_status()
        payload = response.json()
    return _parse_pvgis_tmy(payload, site)


def _fetch_open_meteo(site: Any, year: int) -> pd.DataFrame:
    params = {
        "latitude": float(getattr(site, "latitude")),
        "longitude": float(getattr(site, "longitude")),
        "elevation": float(getattr(site, "elevation", 0.0)),
        "start_date": f"{int(year)}-01-01",
        "end_date": f"{int(year)}-12-31",
        "hourly": "shortwave_radiation,direct_normal_irradiance,diffuse_radiation,"
                  "temperature_2m,wind_speed_10m,relative_humidity_2m",
        "timezone": getattr(site, "timezone", "Europe/Vienna"),
        "wind_speed_unit": "ms",
    }
    with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        response = client.get(
            OPEN_METEO_ARCHIVE_URL, params=params, headers={"User-Agent": "SolarSicht/1.0"}
        )
        response.raise_for_status()
        payload = response.json()
    hourly = payload.get("hourly") or {}
    if not hourly.get("time"):
        raise ValueError("Open-Meteo-Archiv lieferte keine Stundenwerte")
    index = pd.DatetimeIndex(pd.to_datetime(hourly["time"]))
    index = index.tz_localize(
        getattr(site, "timezone", "Europe/Vienna"), ambiguous="infer", nonexistent="shift_forward"
    ).tz_convert("UTC")
    frame = pd.DataFrame(
        {
            "ghi": hourly.get("shortwave_radiation"),
            "dni": hourly.get("direct_normal_irradiance"),
            "dhi": hourly.get("diffuse_radiation"),
            "temp_air": hourly.get("temperature_2m"),
            "wind_speed": hourly.get("wind_speed_10m"),
            "relative_humidity": hourly.get("relative_humidity_2m"),
        },
        index=index,
    )
    frame = frame.apply(pd.to_numeric, errors="coerce")
    return _normalise_weather_frame(frame, site)


def _synthetic_weather(site: Any, year: int) -> pd.DataFrame:
    """Last-resort offline year, clearly labelled as synthetic."""

    times = hourly_year_index(year, getattr(site, "timezone", "Europe/Vienna")).tz_convert("UTC")
    loc = pvlib.location.Location(
        float(getattr(site, "latitude")), float(getattr(site, "longitude")),
        tz=getattr(site, "timezone", "Europe/Vienna"),
        altitude=float(getattr(site, "elevation", 0.0)),
    )
    local = times.tz_convert(loc.tz)
    clear = loc.get_clearsky(times, model="ineichen")
    doy = local.day_of_year.to_numpy(dtype=float)
    # The clear-sky model is cloudless; a mean cloud/all-weather factor around
    # 0.62 brings the synthetic year into the 950–1,200 kWh/kWp band of
    # Central Europe.  It is only a fallback and labelled as such.
    cloud = 0.60 + 0.08 * np.sin(2.0 * np.pi * (doy - 40.0) / 365.0)
    temp = 10.0 + 9.5 * np.sin(2.0 * np.pi * (doy - 110.0) / 365.0) + 4.0 * np.sin(
        2.0 * np.pi * local.hour.to_numpy(dtype=float) / 24.0
    )
    frame = pd.DataFrame(
        {
            "ghi": clear["ghi"].to_numpy() * cloud,
            "dni": clear["dni"].to_numpy() * cloud,
            "dhi": clear["dhi"].to_numpy() * cloud,
            "temp_air": temp,
            "wind_speed": 2.0,
            "relative_humidity": 65.0,
        },
        index=times,
    )
    return _normalise_weather_frame(frame, site)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _normalise_weather_frame(frame: pd.DataFrame, site: Any) -> pd.DataFrame:
    frame = frame[~frame.index.duplicated(keep="first")].sort_index()
    # Ignore 29 February so every planning year has exactly 8760 hours.
    frame = frame[~((frame.index.month == 2) & (frame.index.day == 29))]
    if len(frame) > 8760:
        frame = frame.iloc[:8760]
    if len(frame) < 8760:
        # Build a complete hourly index in UTC and interpolate small gaps.
        start = frame.index.min()
        target = pd.date_range(start, periods=8760, freq="h", tz="UTC")
        frame = frame.reindex(target)
    for column, default in (
        ("ghi", 0.0), ("dni", 0.0), ("dhi", 0.0),
        ("temp_air", 10.0), ("wind_speed", 2.0), ("relative_humidity", 60.0),
    ):
        if column not in frame:
            frame[column] = default
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    for column in ("ghi", "dni", "dhi"):
        frame[column] = frame[column].clip(lower=0).fillna(0.0)
    frame["temp_air"] = frame["temp_air"].interpolate(limit_direction="both").fillna(10.0)
    frame["wind_speed"] = frame["wind_speed"].clip(lower=0).interpolate(
        limit_direction="both"
    ).fillna(2.0)
    frame["relative_humidity"] = frame["relative_humidity"].clip(0, 100).interpolate(
        limit_direction="both"
    ).fillna(60.0)
    # Fill missing beam/diffuse components from GHI with Erbs.
    solar = pvlib.solarposition.get_solarposition(
        frame.index,
        float(getattr(site, "latitude")),
        float(getattr(site, "longitude")),
    )
    erbs = pvlib.irradiance.erbs(frame["ghi"], solar["zenith"], frame.index)
    if frame["dni"].sum() <= 1.0 and frame["ghi"].sum() > 1.0:
        frame["dni"] = erbs["dni"].fillna(0.0).clip(lower=0)
        frame["dhi"] = erbs["dhi"].fillna(0.0).clip(lower=0)
    return frame[["ghi", "dni", "dhi", "temp_air", "wind_speed", "relative_humidity"]]


def _read_cache(data_dir: str | Path | None, site: Any, year: int | None) -> PlanningWeather | None:
    csv_path, meta_path = _cache_paths(data_dir, site, year)
    if not csv_path.exists() or not meta_path.exists():
        return None
    try:
        if time.time() - csv_path.stat().st_mtime > CACHE_TTL_SECONDS:
            return None
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        frame = pd.read_csv(csv_path, compression="gzip", index_col=0, parse_dates=True)
        frame.index = pd.DatetimeIndex(frame.index)
        if frame.index.tz is None:
            frame.index = frame.index.tz_localize("UTC")
        else:
            frame.index = frame.index.tz_convert("UTC")
        if len(frame) != 8760:
            return None
        return PlanningWeather(
            frame=frame,
            source=str(meta.get("source") or "PVGIS-TMY"),
            year=int(meta.get("year") or year or 2026),
            attribution=str(meta.get("attribution") or ""),
            is_fallback=bool(meta.get("is_fallback")),
            warnings=list(meta.get("warnings") or []),
        )
    except (OSError, ValueError, KeyError, TypeError):
        LOGGER.warning("Planungswetter-Cache konnte nicht gelesen werden")
        return None


def _write_cache(
    data_dir: str | Path | None,
    site: Any,
    year: int | None,
    weather: PlanningWeather,
) -> None:
    csv_path, meta_path = _cache_paths(data_dir, site, year)
    try:
        frame = weather.frame.copy()
        frame.index = frame.index.tz_convert("UTC")
        frame.to_csv(csv_path, compression="gzip")
        meta_path.write_text(
            json.dumps(
                {
                    "source": weather.source,
                    "year": weather.year,
                    "attribution": weather.attribution,
                    "is_fallback": weather.is_fallback,
                    "warnings": weather.warnings or [],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError:
        LOGGER.warning("Planungswetter konnte nicht zwischengespeichert werden")


def load_planning_weather(
    site: Any,
    *,
    data_dir: str | Path | None = None,
    year: int | None = None,
    force_refresh: bool = False,
) -> PlanningWeather:
    """Load a typical weather year with cache and documented fallbacks."""

    if not force_refresh:
        cached = _read_cache(data_dir, site, year)
        if cached is not None:
            return cached
    warnings: list[str] = []
    chosen_year = int(year or max(1970, datetime.now(timezone.utc).year - 1))
    try:
        frame = _fetch_pvgis(site)
        weather = PlanningWeather(
            frame=frame,
            source="PVGIS-TMY",
            year=chosen_year,
            attribution="Data and calculations based on PVGIS – © European Union, Joint Research Centre",
            is_fallback=False,
            warnings=[],
        )
        _write_cache(data_dir, site, year, weather)
        return weather
    except Exception as exc:  # noqa: BLE001 - network/parsing fallback
        LOGGER.warning("PVGIS-TMY nicht verfügbar (%s), versuche Open-Meteo-Archiv", exc)
        warnings.append(f"PVGIS war nicht erreichbar ({exc}). Es wurde das Open-Meteo-Archiv verwendet.")
    try:
        frame = _fetch_open_meteo(site, chosen_year)
        weather = PlanningWeather(
            frame=frame,
            source=f"Open-Meteo-Archiv {chosen_year}",
            year=chosen_year,
            attribution="Wetterdaten: Open-Meteo-Archiv, CC BY 4.0 (Fallback, kein TMY)",
            is_fallback=True,
            warnings=warnings,
        )
        _write_cache(data_dir, site, year, weather)
        return weather
    except Exception as exc:  # noqa: BLE001 - offline fallback
        LOGGER.warning("Open-Meteo-Archiv nicht verfügbar (%s), nutze Ersatz-Wettermodell", exc)
        warnings.append(
            "PVGIS und Open-Meteo waren nicht erreichbar. Die Simulation nutzt ein "
            "synthetisches Ersatz-Wettermodell – das Ergebnis ist nur eine Orientierung."
        )
    frame = _synthetic_weather(site, chosen_year)
    return PlanningWeather(
        frame=frame,
        source="Ersatz-Wettermodell (synthetisch)",
        year=chosen_year,
        attribution="Keine echten Wetterdaten – SolarSicht-Ersatzmodell",
        is_fallback=True,
        warnings=warnings,
    )


# ----------------------------------------------------------------------
# roof obstacle shadow (port of the relevant roofShadow.js geometry)
# ----------------------------------------------------------------------
def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(float(x) * float(y) for x, y in zip(a, b))


def _cross(a: Sequence[float], b: Sequence[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _normalise3(values: Sequence[float]) -> list[float]:
    length = math.sqrt(sum(float(v) ** 2 for v in values))
    if length <= 1e-12:
        return [1.0, 0.0, 0.0]
    return [float(v) / length for v in values]


def _normalise2(values: Sequence[float]) -> tuple[float, float]:
    length = math.hypot(float(values[0]), float(values[1]))
    if length <= 1e-12:
        return (1.0, 0.0)
    return (float(values[0]) / length, float(values[1]) / length)


def _sun_vector(elevation_deg: float, azimuth_deg: float) -> list[float]:
    elevation = math.radians(float(elevation_deg))
    azimuth = math.radians(float(azimuth_deg))
    horizontal = math.cos(elevation)
    return [
        horizontal * math.sin(azimuth),
        horizontal * math.cos(azimuth),
        math.sin(elevation),
    ]


def _surface_basis(surface: Any) -> dict[str, Any]:
    frame = surface_frame(surface)
    tilt = math.radians(max(0.0, min(90.0, float(getattr(surface, "tilt", 35.0)))))
    azimuth = float(getattr(surface, "azimuth", 180.0)) % 360.0
    n = [
        math.sin(tilt) * math.sin(math.radians(azimuth)),
        math.sin(tilt) * math.cos(math.radians(azimuth)),
        math.cos(tilt),
    ]
    ex = _normalise2(frame.get("ex") or (1.0, 0.0))
    ex3 = [ex[0], ex[1], 0.0]
    dot = _dot(ex3, n)
    u = _normalise3([ex3[i] - dot * n[i] for i in range(3)])
    v = _cross(n, u)
    ey = _normalise2(frame.get("ey") or (0.0, 1.0))
    horizontal_dot = v[0] * ey[0] + v[1] * ey[1]
    if abs(horizontal_dot) > 1e-9:
        if horizontal_dot < 0:
            v = [-x for x in v]
    elif v[2] < 0:
        v = [-x for x in v]
    return {"u": u, "v": _normalise3(v), "n": n}


def _convex_hull(points: Iterable[Sequence[float]]) -> list[tuple[float, float]]:
    cleaned: list[tuple[float, float]] = []
    for point in points:
        try:
            x, y = float(point[0]), float(point[1])
        except (TypeError, ValueError, IndexError):
            continue
        if not (math.isfinite(x) and math.isfinite(y)):
            continue
        if cleaned and abs(cleaned[-1][0] - x) < 1e-9 and abs(cleaned[-1][1] - y) < 1e-9:
            continue
        cleaned.append((x, y))
    cleaned.sort()
    if len(cleaned) <= 2:
        return cleaned

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for point in cleaned:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 1e-12:
            lower.pop()
        lower.append(point)
    upper: list[tuple[float, float]] = []
    for point in reversed(cleaned):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 1e-12:
            upper.pop()
        upper.append(point)
    lower.pop()
    upper.pop()
    hull = lower + upper
    return hull if len(hull) >= 3 else cleaned


def _project_shadow(obstacle: Any, basis: dict[str, Any], sun: Sequence[float]) -> list[tuple[float, float]] | None:
    height = max(0.0, _num(getattr(obstacle, "height_above_roof_m", 0.0), 0.0))
    if height <= 0:
        return None
    ndot = _dot(basis["n"], sun)
    if ndot <= 0.02:
        return None
    factor = basis["n"][2] / ndot
    delta_u = height * (basis["u"][2] - factor * _dot(basis["u"], sun))
    delta_v = height * (basis["v"][2] - factor * _dot(basis["v"], sun))
    x = _num(getattr(obstacle, "x_m", 0.0))
    y = _num(getattr(obstacle, "y_m", 0.0))
    width = max(0.0, _num(getattr(obstacle, "width_m", 0.0)))
    height_m = max(0.0, _num(getattr(obstacle, "height_m", 0.0)))
    base = [(x, y), (x + width, y), (x + width, y + height_m), (x, y + height_m)]
    points = base + [(u + delta_u, v + delta_v) for u, v in base]
    return _convex_hull(points)


def _polygon_area(polygon: Sequence[Sequence[float]]) -> float:
    if len(polygon) < 3:
        return 0.0
    total = 0.0
    for index, point in enumerate(polygon):
        nxt = polygon[(index + 1) % len(polygon)]
        total += float(point[0]) * float(nxt[1]) - float(nxt[0]) * float(point[1])
    return abs(total) / 2.0


def _clip_polygon(subject: Sequence[Sequence[float]], clip: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
    if len(clip) < 3 or len(subject) < 3:
        return []
    clip_points = [(float(x), float(y)) for x, y in clip]
    area = sum(
        clip_points[i][0] * clip_points[(i + 1) % len(clip_points)][1]
        - clip_points[(i + 1) % len(clip_points)][0] * clip_points[i][1]
        for i in range(len(clip_points))
    )
    if area < 0:
        clip_points.reverse()
    output = [(float(x), float(y)) for x, y in subject]
    for index, a in enumerate(clip_points):
        b = clip_points[(index + 1) % len(clip_points)]
        input_points = output
        output = []
        if not input_points:
            break

        def inside(point, a=a, b=b):
            return (b[0] - a[0]) * (point[1] - a[1]) - (b[1] - a[1]) * (point[0] - a[0]) >= -1e-10

        previous = input_points[-1]
        previous_inside = inside(previous)
        for current in input_points:
            current_inside = inside(current)
            if current_inside:
                if not previous_inside:
                    output.append(_line_intersection(previous, current, a, b))
                output.append(current)
            elif previous_inside:
                output.append(_line_intersection(previous, current, a, b))
            previous = current
            previous_inside = current_inside
    return output if len(output) >= 3 else []


def _line_intersection(p, q, a, b):
    rx, ry = q[0] - p[0], q[1] - p[1]
    sx, sy = b[0] - a[0], b[1] - a[1]
    denominator = rx * sy - ry * sx
    if abs(denominator) < 1e-12:
        return q
    t = ((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / denominator
    return (p[0] + t * rx, p[1] + t * ry)


def _shaded_fraction(module_corners: Sequence[Sequence[float]], shadow: Sequence[Sequence[float]]) -> float:
    module_area = _polygon_area(module_corners)
    if module_area <= 0:
        return 0.0
    intersection = _polygon_area(_clip_polygon(module_corners, shadow))
    return max(0.0, min(1.0, intersection / module_area))


def _module_rectangles(surface: Any, module_type: Any) -> list[tuple[float, float, float, float]]:
    if module_type is None:
        return []
    grid = grid_layout(surface, module_type)
    rectangles: list[tuple[float, float, float, float]] = []
    for cell in grid.get("cells", []):
        if cell.get("usable"):
            rectangles.append(
                (float(cell["x"]), float(cell["y"]), float(cell["width"]), float(cell["height"]))
            )
    for free in grid.get("free_modules", []):
        if free.get("valid"):
            rectangles.append(
                (
                    float(free.get("x_m") or 0.0),
                    float(free.get("y_m") or 0.0),
                    float(free.get("width_m") or 0.0),
                    float(free.get("height_m") or 0.0),
                )
            )
    return [item for item in rectangles if item[2] > 0 and item[3] > 0]


def surface_shadow_loss_pct(site: Any, surface: Any, module_type: Any) -> float:
    """Annual direct-light loss from roof obstacles, in percent (0…100)."""

    obstacles = [item for item in (getattr(surface, "roof_obstacles", []) or []) if _num(getattr(item, "height_above_roof_m", 0.0)) > 0]
    if not obstacles:
        return 0.0
    modules = _module_rectangles(surface, module_type)
    if not modules:
        return 0.0
    timezone = getattr(site, "timezone", "Europe/Vienna")
    year = 2023
    stamps: list[pd.Timestamp] = []
    for month in range(1, 13):
        day = pd.Timestamp(year=year, month=month, day=21, tz=timezone)
        for hour in range(5, 21, SHADOW_STEP_HOURS):
            stamps.append(day + pd.Timedelta(hours=hour))
    local = pd.DatetimeIndex(stamps)
    solar = pvlib.solarposition.get_solarposition(
        local,
        float(getattr(site, "latitude")),
        float(getattr(site, "longitude")),
        altitude=float(getattr(site, "elevation", 0.0)),
    )
    basis = _surface_basis(surface)
    total_weight = 0.0
    shaded_weight = 0.0
    for timestamp, row in solar.iterrows():
        elevation = float(row.get("apparent_elevation") or 0.0)
        if elevation <= 0:
            continue
        sun = _sun_vector(elevation, float(row.get("azimuth") or 0.0))
        ndot = _dot(basis["n"], sun)
        if ndot <= 0.02:
            continue
        sin_el = max(math.sin(math.radians(elevation)), 1e-3)
        airmass = 1.0 / (sin_el + 0.50572 * (elevation + 6.07995) ** -1.6364)
        dni = 1000.0 * 0.7 ** (airmass ** 0.678)
        weight = dni * ndot
        if weight <= 0:
            continue
        shadows = [poly for poly in (_project_shadow(item, basis, sun) for item in obstacles) if poly]
        if not shadows:
            total_weight += weight
            continue
        module_fraction = 0.0
        for x, y, width, height_m in modules:
            corners = [(x, y), (x + width, y), (x + width, y + height_m), (x, y + height_m)]
            fraction = 0.0
            for shadow in shadows:
                value = _shaded_fraction(corners, shadow)
                if value > 0:
                    fraction += value
            module_fraction += min(1.0, fraction)
        if modules:
            module_fraction /= len(modules)
        total_weight += weight
        shaded_weight += weight * module_fraction
    if total_weight <= 0:
        return 0.0
    return round(shaded_weight / total_weight * 100.0, 2)


# ----------------------------------------------------------------------
# PV surface yields
# ----------------------------------------------------------------------
def _module_temperature(poa: pd.Series, temp_air: pd.Series, wind: pd.Series) -> pd.Series:
    return pvlib.temperature.sapm_cell(
        poa, temp_air, wind, a=-3.56, b=-0.075, deltaT=3.0
    )


def _specific_series(
    site: Any,
    weather: PlanningWeather,
    surface: Any,
    module_type: Any,
    shadow_pct: float,
) -> np.ndarray:
    frame = weather.frame
    solar = pvlib.solarposition.get_solarposition(
        frame.index,
        float(getattr(site, "latitude")),
        float(getattr(site, "longitude")),
        altitude=float(getattr(site, "elevation", 0.0)),
        temperature=frame["temp_air"],
    )
    dni_extra = pvlib.irradiance.get_extra_radiation(frame.index)
    poa = pvlib.irradiance.get_total_irradiance(
        float(getattr(surface, "tilt", 35.0)),
        float(getattr(surface, "azimuth", 180.0)),
        solar["apparent_zenith"],
        solar["azimuth"],
        frame["dni"],
        frame["ghi"],
        frame["dhi"],
        dni_extra=dni_extra,
        albedo=0.15,
        model="haydavies",
    )
    direct = poa["poa_direct"].astype(float).fillna(0.0).clip(lower=0.0)
    diffuse = poa["poa_diffuse"].astype(float).fillna(0.0).clip(lower=0.0)
    effective = (diffuse + direct * (1.0 - shadow_pct / 100.0)).clip(lower=0.0)
    cell = _module_temperature(effective, frame["temp_air"], frame["wind_speed"])
    coefficient = DEFAULT_TEMP_COEFF_PCT
    if module_type is not None:
        coefficient = _num(getattr(module_type, "tc_pmax_pct_per_k", DEFAULT_TEMP_COEFF_PCT), DEFAULT_TEMP_COEFF_PCT)
    temp_factor = (1.0 + coefficient / 100.0 * (cell - 25.0)).clip(lower=0.0)
    specific = (
        effective
        / 1000.0
        * temp_factor
        * (1.0 - DEFAULT_DC_LOSS_PCT / 100.0)
        * DEFAULT_INVERTER_EFFICIENCY
    )
    return specific.clip(lower=0.0).to_numpy(dtype=float)


def solar_thermal_yield(
    site: Any,
    weather: PlanningWeather,
    area_m2: float,
    tilt: float = SOLAR_THERMAL_DEFAULT_TILT,
    azimuth: float = SOLAR_THERMAL_DEFAULT_AZIMUTH,
) -> np.ndarray:
    """Hourly useful heat of a flat-plate collector field in kWh per hour.

    Uses the same weather year and the same plane-of-array model as the PV
    simulation.  The collector equation is the standard simple efficiency
    model

    ``q = A · (η0 · G_poa − a1 · ΔT − a2 · ΔT²) · (1 − system losses)``

    with ``ΔT = collector mean temperature − ambient temperature``.  Negative
    values (cold, dark hours) are clipped to zero.  The constants are documented
    assumptions, not measured collector data.
    """

    area = max(0.0, float(area_m2 or 0.0))
    if area <= 0:
        return np.zeros(len(weather.frame), dtype=float)
    frame = weather.frame
    solar = pvlib.solarposition.get_solarposition(
        frame.index,
        float(getattr(site, "latitude")),
        float(getattr(site, "longitude")),
        altitude=float(getattr(site, "elevation", 0.0)),
        temperature=frame["temp_air"],
    )
    dni_extra = pvlib.irradiance.get_extra_radiation(frame.index)
    poa = pvlib.irradiance.get_total_irradiance(
        float(tilt),
        float(azimuth),
        solar["apparent_zenith"],
        solar["azimuth"],
        frame["dni"],
        frame["ghi"],
        frame["dhi"],
        dni_extra=dni_extra,
        albedo=0.15,
        model="haydavies",
    )
    global_poa = poa["poa_global"].astype(float).fillna(0.0).clip(lower=0.0)
    delta_t = np.maximum(0.0, SOLAR_THERMAL_MEAN_TEMP_C - frame["temp_air"].to_numpy(dtype=float))
    useful_w_m2 = (
        SOLAR_THERMAL_ETA0 * global_poa.to_numpy(dtype=float)
        - SOLAR_THERMAL_A1_W_M2K * delta_t
        - SOLAR_THERMAL_A2_W_M2K2 * delta_t**2
    )
    useful_w_m2 = np.maximum(0.0, useful_w_m2)
    system_efficiency = 1.0 - SOLAR_THERMAL_SYSTEM_LOSS_PCT / 100.0
    # W/m² · m² / 1000 = kWh/h.
    return useful_w_m2 * area * system_efficiency / 1000.0


def build_pv_surfaces(site: Any, weather: PlanningWeather) -> list[PVSurface]:
    """One specific-yield series (kWh/h per kWp) per planner surface."""

    planner = getattr(site, "planner", None)
    module_types = {item.id: item for item in getattr(planner, "module_types", []) or []}
    roof_parts = getattr(planner, "roof_parts", []) or []
    from .config_model import planner_surface_kwp

    surfaces: list[PVSurface] = []
    for surface in getattr(planner, "surfaces", []) or []:
        module_type = module_types.get(getattr(surface, "module_type_id", None) or "")
        kwp = float(planner_surface_kwp(surface, list(module_types.values()), roof_parts))
        if kwp <= 0:
            continue
        shadow_pct = surface_shadow_loss_pct(site, surface, module_type)
        specific = _specific_series(site, weather, surface, module_type, shadow_pct)
        annual = float(specific.sum())
        surfaces.append(
            PVSurface(
                surface_id=str(getattr(surface, "id", "")),
                name=str(getattr(surface, "name", "Dachfläche")),
                kwp=kwp,
                azimuth=float(getattr(surface, "azimuth", 180.0)),
                tilt=float(getattr(surface, "tilt", 35.0)),
                specific_kwh_per_kwp=specific,
                annual_specific_kwh_per_kwp=annual,
                shadow_loss_pct=shadow_pct,
                kind=str(getattr(surface, "kind", "roof") or "roof"),
            )
        )
    if surfaces:
        return sorted(surfaces, key=lambda item: item.annual_specific_kwh_per_kwp, reverse=True)

    # No placed modules: a clearly labelled south / 35° assumption.
    return [assumed_pv_surface(site, weather)]


def assumed_pv_surface(
    site: Any,
    weather: PlanningWeather,
    kwp: float = FALLBACK_KWP,
    name: str = "Annahme: Dach Süd, 35° (ohne Dachbegrenzung, bis 20 kWp)",
) -> PVSurface:
    """South / 35° assumption surface (no planner modules or roof limit off)."""

    fake = type(
        "AssumedSurface",
        (),
        {"tilt": 35.0, "azimuth": 180.0, "roof_obstacles": [], "id": "assumption"},
    )()
    specific = _specific_series(site, weather, fake, None, 0.0)
    return PVSurface(
        surface_id="assumption",
        name=name,
        kwp=float(kwp),
        azimuth=180.0,
        tilt=35.0,
        specific_kwh_per_kwp=specific,
        annual_specific_kwh_per_kwp=float(specific.sum()),
        shadow_loss_pct=0.0,
        is_assumption=True,
    )


def existing_pv_surface(
    site: Any,
    weather: PlanningWeather,
    *,
    kwp: float,
    tilt: float = 30.0,
    azimuth: float = 180.0,
    degradation_factor: float = 1.0,
    name: str = "Bestehende PV-Anlage",
    surface_id: str = "existing_pv",
) -> PVSurface:
    """Specific-yield series of an existing plant.

    The physics is identical to a new plant (same weather, module temperature,
    DC/inverter losses).  ``degradation_factor`` is applied afterwards and
    represents the ageing of the old modules.  This keeps the calculation
    traceable: annual yield = simulated yield × (1 − ageing) ** age.
    """

    fake = type(
        "ExistingSurface",
        (),
        {
            "tilt": float(tilt),
            "azimuth": float(azimuth),
            "roof_obstacles": [],
            "id": surface_id,
        },
    )()
    specific = _specific_series(site, weather, fake, None, 0.0)
    factor = max(0.0, min(1.0, float(degradation_factor)))
    specific = specific * factor
    return PVSurface(
        surface_id=surface_id,
        name=name,
        kwp=max(0.0, float(kwp)),
        azimuth=float(azimuth) % 360.0,
        tilt=float(tilt),
        specific_kwh_per_kwp=specific,
        annual_specific_kwh_per_kwp=float(specific.sum()),
        shadow_loss_pct=0.0,
        is_assumption=False,
        kind="existing",
    )


def total_potential_kwp(surfaces: Sequence[PVSurface]) -> float:
    return round(sum(item.kwp for item in surfaces), 3)


def combine_pv(surfaces: Sequence[PVSurface], target_kwp: float) -> tuple[np.ndarray, float, list[dict[str, Any]]]:
    """Build the hourly PV series for a target kWp.

    Surfaces are filled in descending specific-yield order.  That is a
    planning heuristic, not an optimizer; the user can still change the actual
    roof layout.  Returns ``(series, actual_kwp, used_surfaces)``.
    """

    target = max(0.0, float(target_kwp))
    series = np.zeros(len(surfaces[0].specific_kwh_per_kwp), dtype=float) if surfaces else np.zeros(8760)
    remaining = target
    used: list[dict[str, Any]] = []
    for surface in sorted(surfaces, key=lambda item: item.annual_specific_kwh_per_kwp, reverse=True):
        if remaining <= 1e-9:
            break
        take = min(surface.kwp, remaining)
        if take <= 0:
            continue
        series = series + surface.specific_kwh_per_kwp * take
        used.append({"surface_id": surface.surface_id, "name": surface.name, "kwp": round(take, 3)})
        remaining -= take
    actual = target - max(0.0, remaining)
    return series, round(actual, 3), used


__all__ = [
    "FALLBACK_KWP",
    "PVSurface",
    "PlanningWeather",
    "SOLAR_THERMAL_A1_W_M2K",
    "SOLAR_THERMAL_A2_W_M2K2",
    "SOLAR_THERMAL_DEFAULT_AZIMUTH",
    "SOLAR_THERMAL_DEFAULT_TILT",
    "SOLAR_THERMAL_ETA0",
    "SOLAR_THERMAL_MEAN_TEMP_C",
    "SOLAR_THERMAL_SYSTEM_LOSS_PCT",
    "build_pv_surfaces",
    "combine_pv",
    "existing_pv_surface",
    "load_planning_weather",
    "solar_thermal_yield",
    "surface_shadow_loss_pct",
    "total_potential_kwp",
]

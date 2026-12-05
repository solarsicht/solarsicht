"""Kurzfrist-Prognose (Nowcast) für die nächsten 30 und 60 Minuten.

Für Lade- und Energie-Entscheidungen (Wallbox, Batterie, Heizstab) ist die
nächste halbe bis ganze Stunde wichtiger als der große Tageszyklus.  Kurzfristig
ist „es bleibt ungefähr wie jetzt" (Persistenz) robuster als ein Wettermodell –
besonders bei kleinräumigem Nebel: 200 m entfernt kann eine Nebelwand stehen,
während am Haus die Sonne scheint.

Das Modul ist bewusst leichtgewichtig und rein rechnend:

* Eingang sind die gespeicherte App-Prognose (15-Minuten-Raster), die aktuellen
  Ist-Leistungen je Wechselrichter (bereits in Watt) und optional die gemessene
  Globalstrahlung der lokalen Wetterstation.
* Der Klarheitsindex ``k`` ist das Verhältnis Ist-Leistung / Prognose-Leistung
  zum aktuellen Zeitpunkt, begrenzt auf 0…1,5.
* Die Erwartung für ``t + Δ`` ist ``P(t+Δ) = k_Δ × P_prog(t+Δ)``.  ``k_Δ`` läuft
  linear innerhalb von 90 Minuten auf 1,0 zurück (Halbwertszeit 45 Minuten).
  Damit fällt die Erwartung am Abend automatisch mit der Prognose auf 0.
* Ist die Prognose jetzt fast 0, wird nicht durch ~0 geteilt: dann dient die
  Klarhimmel-Leistung als Bezug, sonst wird die Ist-Leistung absolut
  fortgeschrieben (mit Sonnenhöhen-Gate, damit es nachts 0 wird).

Alle Annahmen stehen als benannte Konstanten oben.  Die Funktionen sind frei
von Netzwerkzugriffen und damit offline testbar.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

try:  # pragma: no cover - pvlib is a hard dependency, the guard is defensive
    import pvlib
except Exception:  # noqa: BLE001
    pvlib = None  # type: ignore[assignment]

# --- benannte Annahmen ---------------------------------------------------
SHORTTERM_HORIZONS_MIN = (30, 60)

# Halbwertszeit des Rücklaufs von k auf 1,0.  Linear bedeutet: nach 45 min ist
# die halbe Differenz zur Prognose abgebaut, nach 90 min ist k = 1,0.
SHORTTERM_HALF_LIFE_MIN = 45.0
SHORTTERM_FADE_MIN = 2.0 * SHORTTERM_HALF_LIFE_MIN

SHORTTERM_K_MAX = 1.5
SHORTTERM_MIN_REFERENCE_W = 50.0  # darunter ist das Verhältnis Rauschen
SHORTTERM_ACTUAL_MAX_AGE_MIN = 15.0  # ältere Ist-Werte gelten als „keine Daten"
SHORTTERM_STATION_MAX_AGE_MIN = 15.0
SHORTTERM_MIN_STATION_GHI = 10.0  # W/m²; darunter kein sinnvolles Stations-k
SHORTTERM_CURTAIL_DIFF = 0.3  # Stations-k ≥ PV-k + 0,3 → evtl. abgeregelt
SHORTTERM_PESSIMISTIC_K_MAX = 1.0  # pessimistisch nie besser als die Prognose
SHORTTERM_PESSIMISTIC_FALLBACK_RATIO = 0.75  # wenn pv_power_min fehlt
SHORTTERM_ABSOLUTE_PESSIMISTIC_RATIO = 0.5
SHORTTERM_DAY_MIN_ELEVATION_DEG = -2.0  # Scheduler rechnet nur tagsüber
SHORTTERM_ABSOLUTE_GATE_DEG = 3.0  # absoluter Wert läuft bei Sonnenuntergang aus
SHORTTERM_SAMPLE_MINUTES = 1  # Abtastung für die Mittelwertbildung


def _timestamp(value: Any) -> pd.Timestamp | None:
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if stamp is pd.NaT:
        return None
    if stamp.tzinfo is None:
        return stamp.tz_localize("UTC")
    return stamp.tz_convert("UTC")


def _now_utc(site, now: datetime | None) -> pd.Timestamp:
    if now is None:
        stamp = pd.Timestamp(datetime.now(site.tz))
    else:
        stamp = pd.Timestamp(now)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize(site.timezone)
    return stamp.tz_convert("UTC")


def _local_iso(site, value: pd.Timestamp) -> str:
    return value.tz_convert(site.timezone).isoformat()


def _series_from_rows(rows: Any, key: str) -> pd.Series:
    """Build a clean, UTC-indexed float series from forecast payload rows."""

    if not isinstance(rows, (list, tuple)):
        return pd.Series(dtype=float)
    points: list[tuple[pd.Timestamp, float]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        stamp = _timestamp(row.get("timestamp"))
        if stamp is None:
            continue
        try:
            value = float(row.get(key))
        except (TypeError, ValueError):
            continue
        if not np.isfinite(value):
            continue
        points.append((stamp, value))
    if not points:
        return pd.Series(dtype=float)
    series = pd.Series(
        [value for _stamp, value in points],
        index=pd.DatetimeIndex([stamp for stamp, _value in points]),
        dtype=float,
    )
    series = series[~series.index.duplicated(keep="last")].sort_index()
    return series


def _interpolate(series: pd.Series, grid: pd.DatetimeIndex) -> np.ndarray:
    """Linear interpolate *series* onto *grid* (clamped at the edges)."""

    if series is None or series.empty or len(grid) == 0:
        return np.zeros(len(grid), dtype=float)
    # Seconds since epoch are precise enough for one-minute sampling.
    x = series.index.view("int64").astype(float) / 1e9
    y = series.to_numpy(dtype=float)
    gx = grid.view("int64").astype(float) / 1e9
    return np.interp(gx, x, y, left=float(y[0]), right=float(y[-1]))


def _value_at(series: pd.Series, stamp: pd.Timestamp) -> float | None:
    if series is None or series.empty:
        return None
    value = float(_interpolate(series, pd.DatetimeIndex([stamp]))[0])
    return value if np.isfinite(value) else None


def _solar_elevation(site, grid: pd.DatetimeIndex) -> np.ndarray | None:
    if pvlib is None or len(grid) == 0:
        return None
    try:
        position = pvlib.solarposition.get_solarposition(
            grid,
            site.latitude,
            site.longitude,
            altitude=getattr(site, "elevation", 0.0),
        )
        values = np.asarray(position["apparent_elevation"], dtype=float)
    except Exception:  # noqa: BLE001 - a missing sun position must not break it
        return None
    return values if np.isfinite(values).any() else None


def is_daytime(site, now: datetime | None = None) -> bool:
    """Whether the short-term recalculation is worthwhile (sun > −2°)."""

    now_utc = _now_utc(site, now)
    elevation = _solar_elevation(site, pd.DatetimeIndex([now_utc]))
    if elevation is None:
        # Without a sun position, better calculate than show stale values.
        return True
    return bool(float(elevation[0]) > SHORTTERM_DAY_MIN_ELEVATION_DEG)


def _clip_k(value: float) -> float:
    return float(np.clip(value, 0.0, SHORTTERM_K_MAX))


def _fade_factor(minutes: np.ndarray) -> np.ndarray:
    return np.clip(np.asarray(minutes, dtype=float) / SHORTTERM_FADE_MIN, 0.0, 1.0)


def _round_power(value: float | None) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return round(max(0.0, float(value)), 1)


def _round_k(value: float | None) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return round(float(value), 3)


def _round_energy(value: float | None) -> float | None:
    if value is None or not np.isfinite(value):
        return None
    return round(max(0.0, float(value)), 3)


def _grid(now_utc: pd.Timestamp, horizon_min: int) -> pd.DatetimeIndex:
    end = now_utc + pd.Timedelta(minutes=int(horizon_min))
    return pd.date_range(
        now_utc,
        end,
        freq=f"{SHORTTERM_SAMPLE_MINUTES}min",
        inclusive="left",
    )


def _mean_power(
    series: pd.Series,
    now_utc: pd.Timestamp,
    horizon_min: int,
    k: float,
) -> tuple[float, float]:
    """Time-weighted mean power (W) and energy (kWh) over one horizon."""

    if series is None or series.empty or horizon_min <= 0:
        return 0.0, 0.0
    grid = _grid(now_utc, horizon_min)
    if len(grid) == 0:
        return 0.0, 0.0
    minutes = (grid - now_utc).total_seconds() / 60.0
    reference = _interpolate(series, grid)
    k_at = k + (1.0 - k) * _fade_factor(minutes)
    values = np.clip(k_at * reference, 0.0, None)
    mean = float(np.mean(values))
    energy = mean * (horizon_min / 60.0) / 1000.0
    return mean, energy


def _horizon_stats(
    site,
    reference: pd.Series,
    pessimistic_reference: pd.Series,
    now_utc: pd.Timestamp,
    horizon_min: int,
    *,
    k: float,
    absolute_w: float | None = None,
) -> dict[str, Any]:
    grid = _grid(now_utc, horizon_min)
    if len(grid) == 0:
        return {
            "minuten": horizon_min,
            "leistung_w": 0.0,
            "energie_kwh": 0.0,
            "leistung_pessimistisch_w": 0.0,
            "energie_pessimistisch_kwh": 0.0,
        }

    minutes = (grid - now_utc).total_seconds() / 60.0
    if absolute_w is not None:
        elevation = _solar_elevation(site, grid)
        if elevation is None:
            gate = np.ones(len(grid), dtype=float)
        else:
            gate = np.clip(
                elevation / SHORTTERM_ABSOLUTE_GATE_DEG, 0.0, 1.0
            )
        values = np.clip(abs(absolute_w) * gate, 0.0, None)
        pessimistic = values * SHORTTERM_ABSOLUTE_PESSIMISTIC_RATIO
    else:
        reference_values = _interpolate(reference, grid)
        k_at = k + (1.0 - k) * _fade_factor(minutes)
        values = np.clip(k_at * reference_values, 0.0, None)
        min_values = _interpolate(pessimistic_reference, grid)
        k_pess = min(k, SHORTTERM_PESSIMISTIC_K_MAX)
        pessimistic = np.clip(np.minimum(values, k_pess * min_values), 0.0, None)

    mean = float(np.mean(values))
    mean_pess = float(np.mean(pessimistic))
    return {
        "minuten": int(horizon_min),
        "leistung_w": _round_power(mean),
        "energie_kwh": _round_energy(mean * (horizon_min / 60.0) / 1000.0),
        "leistung_pessimistisch_w": _round_power(mean_pess),
        "energie_pessimistisch_kwh": _round_energy(
            mean_pess * (horizon_min / 60.0) / 1000.0
        ),
    }


def _component(
    rows: Any,
    *,
    site,
    now_utc: pd.Timestamp,
    actual_w: float | None,
    actual_age_min: float | None,
    station_k: float | None,
) -> dict[str, Any] | None:
    """Persistence calculation for one inverter or for the whole site."""

    pv = _series_from_rows(rows, "pv_power")
    if pv.empty:
        return None
    pv_min = _series_from_rows(rows, "pv_power_min")
    if pv_min.empty:
        pv_min = pv * SHORTTERM_PESSIMISTIC_FALLBACK_RATIO
    else:
        pv_min = pv_min.reindex(pv.index).interpolate(limit_direction="both")
        pv_min = pv_min.fillna(pv * SHORTTERM_PESSIMISTIC_FALLBACK_RATIO)
    clear = _series_from_rows(rows, "pv_power_clearsky")
    if clear.empty:
        clear = pv.copy()

    pv_now = _value_at(pv, now_utc)
    clear_now = _value_at(clear, now_utc)
    pv_now = 0.0 if pv_now is None else max(0.0, pv_now)
    clear_now = 0.0 if clear_now is None else max(0.0, clear_now)

    usable_actual = (
        actual_w is not None
        and np.isfinite(actual_w)
        and (actual_age_min is None or actual_age_min <= SHORTTERM_ACTUAL_MAX_AGE_MIN)
    )

    curtailed = False
    hint: str | None = None
    k_pv: float | None = None
    k_used: float | None = None
    reference = pv
    absolute_w: float | None = None

    if not usable_actual:
        if station_k is not None:
            k_used = _clip_k(station_k)
            grund = "Station (keine PV-Ist-Daten)"
        else:
            k_used = 1.0
            grund = "nur Prognose (keine Ist-Daten)"
    elif pv_now >= SHORTTERM_MIN_REFERENCE_W:
        k_pv = _clip_k(float(actual_w) / pv_now)
        k_used = k_pv
        grund = "Persistenz aus Ist-Leistung"
        if station_k is not None:
            difference = float(station_k) - k_pv
            if difference >= SHORTTERM_CURTAIL_DIFF:
                # Die Anlage liefert deutlich weniger, als das Licht erwarten
                # lässt: Abregelung, Schnee, Störung oder ein voller Akku.
                curtailed = True
                k_used = k_pv  # für die Energieerwartung zählt die Anlage
                hint = (
                    "Anlage liefert weniger als Licht erwarten lässt – evtl. "
                    "abgeregelt, Schnee oder Störung."
                )
            elif -difference >= SHORTTERM_CURTAIL_DIFF:
                # Die Anlage liefert deutlich MEHR, als die Station an Licht
                # misst: Sensor vermutlich verdeckt (Schnee, Laub, Schatten)
                # → Station ignorieren, die Anlage ist die bessere Messung.
                k_used = k_pv
                grund = "Persistenz aus Ist-Leistung (Station unplausibel)"
                hint = (
                    "Die Wetterstation misst weniger Licht, als die Anlage "
                    "erzeugt – Sensor verdeckt (z. B. Schnee)? Station ignoriert."
                )
            else:
                k_used = _clip_k((k_pv + float(station_k)) / 2.0)
                grund = "Persistenz + Station"
    elif clear_now >= SHORTTERM_MIN_REFERENCE_W:
        k_pv = _clip_k(float(actual_w) / clear_now)
        k_used = k_pv
        reference = clear
        grund = "Persistenz aus Klarhimmel-Leistung"
    elif float(actual_w) >= SHORTTERM_MIN_REFERENCE_W:
        # Prognose und Klarhimmel sind jetzt fast 0 (z. B. kurz vor
        # Sonnenuntergang): Ist-Leistung absolut fortschreiben, aber mit
        # Sonnenhöhen-Gate, damit sie nachts sicher auf 0 geht.
        absolute_w = max(0.0, float(actual_w))
        k_used = None
        grund = "absolute Persistenz (Prognose zu klein)"
    else:
        k_used = 1.0
        grund = "nur Prognose (Referenz zu klein)"

    horizons: dict[str, dict[str, Any]] = {}
    possible_horizons: dict[str, dict[str, Any]] = {}
    for horizon in SHORTTERM_HORIZONS_MIN:
        if absolute_w is not None:
            stats = _horizon_stats(
                site,
                pv,
                pv_min,
                now_utc,
                horizon,
                k=1.0,
                absolute_w=absolute_w,
            )
        else:
            stats = _horizon_stats(
                site,
                reference,
                pv_min,
                now_utc,
                horizon,
                k=float(k_used if k_used is not None else 1.0),
            )
        stats["moegliche_leistung_w"] = None
        stats["moegliche_energie_kwh"] = None
        if curtailed and station_k is not None:
            possible_mean, possible_energy = _mean_power(
                pv, now_utc, horizon, _clip_k(float(station_k))
            )
            stats["moegliche_leistung_w"] = _round_power(possible_mean)
            stats["moegliche_energie_kwh"] = _round_energy(possible_energy)
            possible_horizons[str(horizon)] = {
                "leistung_w": stats["moegliche_leistung_w"],
                "energie_kwh": stats["moegliche_energie_kwh"],
            }
        horizons[str(horizon)] = stats

    return {
        "status": "ok",
        "mode": (
            "absolut"
            if absolute_w is not None
            else ("klarhimmel" if reference is clear else "prognose")
        ),
        "grund": grund,
        "hinweis": hint,
        "k": _round_k(k_used),
        "k_pv": _round_k(k_pv),
        "k_station": _round_k(station_k),
        "ist_leistung_w": _round_power(actual_w) if usable_actual else None,
        "prognose_leistung_jetzt_w": _round_power(pv_now),
        "referenz_leistung_jetzt_w": _round_power(
            absolute_w if absolute_w is not None else _value_at(reference, now_utc)
        ),
        "possibly_curtailed": curtailed,
        "horizons": horizons,
        "_possible_horizons": possible_horizons,
        "_reference_now_w": (
            absolute_w if absolute_w is not None else max(1.0, _value_at(reference, now_utc) or 0.0)
        ),
    }


def _horizon_key(value: int) -> str:
    return str(int(value))


def _flatten_horizons(
    result: dict[str, Any], combined: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    """Add the convenience fields the MQTT/REST sensors read."""

    flat: dict[str, Any] = {}
    for horizon in SHORTTERM_HORIZONS_MIN:
        stats = combined.get(_horizon_key(horizon)) or {}
        flat[f"naechste_{horizon}min_leistung_w"] = stats.get("leistung_w")
        flat[f"naechste_{horizon}min_energie_kwh"] = stats.get("energie_kwh")
        flat[f"naechste_{horizon}min_leistung_pessimistisch_w"] = stats.get(
            "leistung_pessimistisch_w"
        )
        flat[f"naechste_{horizon}min_energie_pessimistisch_kwh"] = stats.get(
            "energie_pessimistisch_kwh"
        )
        flat[f"naechste_{horizon}min_moegliche_leistung_w"] = stats.get(
            "moegliche_leistung_w"
        )
        flat[f"naechste_{horizon}min_moegliche_energie_kwh"] = stats.get(
            "moegliche_energie_kwh"
        )
    result.update(flat)
    return result


def empty_payload(
    site,
    *,
    now: datetime | None = None,
    grund: str = "keine Prognose verfügbar",
) -> dict[str, Any]:
    """Neutral payload with zero horizons (no forecast stored yet)."""

    now_utc = _now_utc(site, now)
    horizons = {
        _horizon_key(horizon): {
            "minuten": int(horizon),
            "leistung_w": 0.0,
            "energie_kwh": 0.0,
            "leistung_pessimistisch_w": 0.0,
            "energie_pessimistisch_kwh": 0.0,
            "moegliche_leistung_w": None,
            "moegliche_energie_kwh": None,
        }
        for horizon in SHORTTERM_HORIZONS_MIN
    }
    result = {
        "status": "keine_daten",
        "berechnet_um": _local_iso(site, now_utc),
        "zeitpunkt": _local_iso(site, now_utc),
        "grund": grund,
        "hinweis": None,
        "k": None,
        "k_pv": None,
        "k_station": None,
        "possibly_curtailed": False,
        "ist_leistung_w": None,
        "prognose_leistung_jetzt_w": None,
        "station": None,
        "horizons": horizons,
        "inverters": [],
    }
    return _flatten_horizons(result, horizons)


def night_payload(site, *, now: datetime | None = None) -> dict[str, Any]:
    """Zero expectation for the night (no PV, sun below the horizon)."""

    result = empty_payload(site, now=now, grund="Nacht – keine PV-Leistung")
    result["status"] = "nacht"
    return result


def _extract_actual(
    actual_power_w: Any, actual_age_min: Any
) -> tuple[dict[str, float], dict[str, float], float | None, float | None]:
    """Normalise the different convenient test/caller input shapes."""

    values: dict[str, float] = {}
    ages: dict[str, float] = {}
    central: float | None = None
    central_age: float | None = None

    if isinstance(actual_power_w, dict):
        age_map = actual_age_min if isinstance(actual_age_min, dict) else {}
        for key, raw in actual_power_w.items():
            if isinstance(raw, dict):
                value = raw.get("leistung_w", raw.get("wert_w", raw.get("value")))
                age = raw.get("alter_min", raw.get("age_min"))
            else:
                value = raw
                age = age_map.get(key)
            try:
                number = float(value)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(number):
                continue
            values[str(key)] = number
            if age is not None:
                try:
                    ages[str(key)] = float(age)
                except (TypeError, ValueError):
                    pass
    elif actual_power_w is not None:
        try:
            central = float(actual_power_w)
        except (TypeError, ValueError):
            central = None
        try:
            central_age = float(actual_age_min) if actual_age_min is not None else None
        except (TypeError, ValueError):
            central_age = None
    return values, ages, central, central_age


def _station_context(
    site,
    rows: Any,
    now_utc: pd.Timestamp,
    station_ghi_wm2: float | None,
    station_age_min: float | None,
) -> tuple[float | None, dict[str, Any] | None]:
    if station_ghi_wm2 is None:
        return None, None
    try:
        measured = float(station_ghi_wm2)
    except (TypeError, ValueError):
        return None, None
    if not np.isfinite(measured) or measured < 0.0:
        return None, None
    if (
        station_age_min is not None
        and station_age_min > SHORTTERM_STATION_MAX_AGE_MIN
    ):
        return None, None
    forecast_ghi = _series_from_rows(rows, "ghi")
    forecast_now = _value_at(forecast_ghi, now_utc) if not forecast_ghi.empty else None
    k_station = None
    if (
        forecast_now is not None
        and forecast_now >= SHORTTERM_MIN_STATION_GHI
    ):
        k_station = _clip_k(measured / forecast_now)
    context = {
        "ghi_wm2": round(measured, 1),
        "prognose_ghi_wm2": (
            round(float(forecast_now), 1) if forecast_now is not None else None
        ),
        "alter_min": (
            round(float(station_age_min), 1)
            if station_age_min is not None
            else None
        ),
        "k": _round_k(k_station),
    }
    return k_station, context


def compute_shortterm(
    site,
    forecast: dict[str, Any] | None,
    *,
    now: datetime | None = None,
    actual_power_w: Any = None,
    actual_age_min: Any = None,
    station_ghi_wm2: float | None = None,
    station_age_min: float | None = None,
) -> dict[str, Any]:
    """Berechne die Kurzfrist-Erwartung für 30 und 60 Minuten.

    Parameters
    ----------
    site:
        Geladene :class:`~solarsicht.config_model.Site`.
    forecast:
        Gespeicherter Prognose-Payload (``values`` mit ``pv_power``,
        ``pv_power_min``, ``pv_power_clearsky``, ``ghi``; optional
        ``inverters`` je Wechselrichter).
    actual_power_w:
        ``{inverter_id: Watt}`` oder eine Zahl für die Gesamtanlage.
        Einzelwerte dürfen auch ``{"leistung_w": …, "alter_min": …}`` sein.
    station_ghi_wm2:
        Mittel der letzten 10–15 Minuten der lokalen Globalstrahlung.
    """

    now_utc = _now_utc(site, now)
    if not is_daytime(site, now):
        return night_payload(site, now=now)

    if not isinstance(forecast, dict) or not forecast.get("values"):
        return empty_payload(site, now=now)

    values = forecast.get("values") or []
    station_k, station_context = _station_context(
        site, values, now_utc, station_ghi_wm2, station_age_min
    )
    actuals, ages, central_actual, central_age = _extract_actual(
        actual_power_w, actual_age_min
    )

    inverter_rows: dict[str, list[dict[str, Any]]] = {}
    for row in forecast.get("inverters") or []:
        if not isinstance(row, dict):
            continue
        inverter_id = str(row.get("inverter_id") or "")
        if not inverter_id:
            continue
        inverter_rows.setdefault(inverter_id, []).append(row)

    components: list[dict[str, Any]] = []
    inverter_results: list[dict[str, Any]] = []
    for inverter in getattr(site, "inverters", []) or []:
        rows = inverter_rows.get(str(inverter.id))
        if not rows:
            continue
        actual = actuals.get(str(inverter.id))
        age = ages.get(str(inverter.id))
        component = _component(
            rows,
            site=site,
            now_utc=now_utc,
            actual_w=actual,
            actual_age_min=age,
            station_k=station_k,
        )
        if component is None:
            continue
        components.append(component)
        inverter_results.append(
            {
                "inverter_id": str(inverter.id),
                "name": getattr(inverter, "name", str(inverter.id)),
                "status": component["status"],
                "grund": component["grund"],
                "hinweis": component["hinweis"],
                "k": component["k"],
                "k_pv": component["k_pv"],
                "k_station": component["k_station"],
                "ist_leistung_w": component["ist_leistung_w"],
                "prognose_leistung_jetzt_w": component["prognose_leistung_jetzt_w"],
                "possibly_curtailed": component["possibly_curtailed"],
                "horizons": component["horizons"],
            }
        )

    if components and central_actual is not None and not any(
        component["ist_leistung_w"] is not None for component in components
    ):
        # A scalar actual value for the whole site cannot be split reliably;
        # fall back to the central series instead of pretending every inverter
        # has no measured value.
        components = []
        inverter_results = []

    if components:
        combined: dict[str, dict[str, Any]] = {}
        for horizon in SHORTTERM_HORIZONS_MIN:
            key = _horizon_key(horizon)
            power = sum(
                float(component["horizons"][key]["leistung_w"] or 0.0)
                for component in components
            )
            energy = sum(
                float(component["horizons"][key]["energie_kwh"] or 0.0)
                for component in components
            )
            pessimistic = sum(
                float(
                    component["horizons"][key]["leistung_pessimistisch_w"] or 0.0
                )
                for component in components
            )
            pessimistic_energy = sum(
                float(
                    component["horizons"][key]["energie_pessimistisch_kwh"] or 0.0
                )
                for component in components
            )
            possible_power: float | None = None
            possible_energy: float | None = None
            if any(component["possibly_curtailed"] for component in components):
                possible_power = 0.0
                possible_energy = 0.0
                for component in components:
                    if component["possibly_curtailed"]:
                        possible_power += float(
                            component["horizons"][key]["moegliche_leistung_w"] or 0.0
                        )
                        possible_energy += float(
                            component["horizons"][key]["moegliche_energie_kwh"] or 0.0
                        )
                    else:
                        possible_power += float(
                            component["horizons"][key]["leistung_w"] or 0.0
                        )
                        possible_energy += float(
                            component["horizons"][key]["energie_kwh"] or 0.0
                        )
            combined[key] = {
                "minuten": int(horizon),
                "leistung_w": _round_power(power),
                "energie_kwh": _round_energy(energy),
                "leistung_pessimistisch_w": _round_power(pessimistic),
                "energie_pessimistisch_kwh": _round_energy(pessimistic_energy),
                "moegliche_leistung_w": _round_power(possible_power),
                "moegliche_energie_kwh": _round_energy(possible_energy),
            }

        weighted_sum = 0.0
        weight_total = 0.0
        for component in components:
            k_value = component["k"]
            if k_value is None:
                continue
            weight = float(component["_reference_now_w"] or 0.0)
            weighted_sum += float(k_value) * weight
            weight_total += weight
        k_central = (
            _clip_k(weighted_sum / weight_total) if weight_total > 0 else None
        )

        actual_rows = [component for component in components if component["ist_leistung_w"] is not None]
        k_pv_central = None
        if actual_rows:
            actual_sum = sum(
                float(component["ist_leistung_w"] or 0.0)
                for component in actual_rows
            )
            forecast_sum = sum(
                float(component["prognose_leistung_jetzt_w"] or 0.0)
                for component in actual_rows
            )
            if forecast_sum >= SHORTTERM_MIN_REFERENCE_W:
                k_pv_central = _clip_k(actual_sum / forecast_sum)

        possibly_curtailed = any(
            component["possibly_curtailed"] for component in components
        )
        if (
            not possibly_curtailed
            and station_k is not None
            and k_pv_central is not None
            and float(station_k) - k_pv_central >= SHORTTERM_CURTAIL_DIFF
        ):
            possibly_curtailed = True
        if possibly_curtailed:
            # Per-inverter results normally carry the "possible" expectation.
            # If the central rule fires while no single inverter crossed the
            # threshold, derive it from the whole-site forecast.
            total_pv = _series_from_rows(values, "pv_power")
            for horizon in SHORTTERM_HORIZONS_MIN:
                key = _horizon_key(horizon)
                if combined[key].get("moegliche_leistung_w") is None and station_k is not None:
                    possible_mean, possible_energy = _mean_power(
                        total_pv, now_utc, horizon, _clip_k(float(station_k))
                    )
                    combined[key]["moegliche_leistung_w"] = _round_power(possible_mean)
                    combined[key]["moegliche_energie_kwh"] = _round_energy(possible_energy)

        hints = [
            component["hinweis"]
            for component in components
            if component["hinweis"]
        ]
        station_used = any(
            component["grund"] in ("Persistenz + Station", "Station (keine PV-Ist-Daten)")
            for component in components
        )
        if not actual_rows:
            grund = (
                "Station (keine PV-Ist-Daten)"
                if station_k is not None
                else "nur Prognose (keine Ist-Daten)"
            )
        elif possibly_curtailed:
            grund = "Persistenz aus Ist-Leistung"
        elif any("Station unplausibel" in str(component["grund"]) for component in components):
            grund = "Persistenz aus Ist-Leistung (Station unplausibel)"
        elif station_used:
            grund = "Persistenz + Station"
        else:
            grund = "Persistenz aus Ist-Leistung"

        ist_power = (
            sum(float(component["ist_leistung_w"] or 0.0) for component in actual_rows)
            if actual_rows
            else None
        )
        forecast_now = sum(
            float(component["prognose_leistung_jetzt_w"] or 0.0)
            for component in components
        )
        central = {
            "status": "ok",
            "grund": grund,
            "hinweis": " ".join(dict.fromkeys(hints)) or None,
            "k": _round_k(k_central),
            "k_pv": _round_k(k_pv_central),
            "k_station": _round_k(station_k),
            "possibly_curtailed": possibly_curtailed,
            "ist_leistung_w": _round_power(ist_power),
            "prognose_leistung_jetzt_w": _round_power(forecast_now),
            "horizons": combined,
        }
    else:
        component = _component(
            values,
            site=site,
            now_utc=now_utc,
            actual_w=central_actual if central_actual is not None else (
                sum(actuals.values()) if actuals else None
            ),
            actual_age_min=(
                central_age
                if central_actual is not None
                else (max(ages.values()) if ages else None)
            ),
            station_k=station_k,
        )
        if component is None:
            return empty_payload(site, now=now)
        central = {
            "status": component["status"],
            "grund": component["grund"],
            "hinweis": component["hinweis"],
            "k": component["k"],
            "k_pv": component["k_pv"],
            "k_station": component["k_station"],
            "possibly_curtailed": component["possibly_curtailed"],
            "ist_leistung_w": component["ist_leistung_w"],
            "prognose_leistung_jetzt_w": component["prognose_leistung_jetzt_w"],
            "horizons": component["horizons"],
        }

    result: dict[str, Any] = {
        "status": central["status"],
        "berechnet_um": _local_iso(site, now_utc),
        "zeitpunkt": _local_iso(site, now_utc),
        "grund": central["grund"],
        "hinweis": central["hinweis"],
        "k": central["k"],
        "k_pv": central["k_pv"],
        "k_station": central["k_station"],
        "possibly_curtailed": bool(central["possibly_curtailed"]),
        "ist_leistung_w": central["ist_leistung_w"],
        "prognose_leistung_jetzt_w": central["prognose_leistung_jetzt_w"],
        "station": station_context,
        "horizons": central["horizons"],
        "inverters": inverter_results,
    }
    return _flatten_horizons(result, central["horizons"])


def horizon_for_mqtt(shortterm: dict[str, Any], horizon_min: int) -> dict[str, Any]:
    """Return the horizon block, defensively also for old/empty payloads."""

    horizons = shortterm.get("horizons") if isinstance(shortterm, dict) else None
    if not isinstance(horizons, dict):
        return {}
    value = horizons.get(_horizon_key(horizon_min))
    return value if isinstance(value, dict) else {}


def sensor_state(shortterm: dict[str, Any] | None) -> dict[str, Any]:
    """Values and attributes used by MQTT and the REST fallback.

    The keys match the ``SensorSpec``/REST entity names.  Missing data yields
    0 W / 0 kWh and a visible ``grund`` attribute instead of silently stale
    values.
    """

    payload = shortterm if isinstance(shortterm, dict) else {}
    state: dict[str, Any] = {}
    for horizon in SHORTTERM_HORIZONS_MIN:
        stats = horizon_for_mqtt(payload, horizon)
        prefix = f"kurzfrist_{horizon}min"
        state[f"{prefix}_leistung"] = _round_power(
            stats.get("leistung_w") or 0.0
        ) or 0.0
        state[f"{prefix}_energie"] = _round_energy(
            stats.get("energie_kwh") or 0.0
        ) or 0.0
        state[f"{prefix}_leistung_pessimistisch"] = _round_power(
            stats.get("leistung_pessimistisch_w") or 0.0
        ) or 0.0
        state[f"{prefix}_energie_pessimistisch"] = _round_energy(
            stats.get("energie_pessimistisch_kwh") or 0.0
        ) or 0.0
        state[f"{prefix}_attribute"] = attributes_for_horizon(payload, horizon)
    return state


def attributes_for_horizon(
    shortterm: dict[str, Any] | None, horizon_min: int
) -> dict[str, Any]:
    payload = shortterm if isinstance(shortterm, dict) else {}
    stats = horizon_for_mqtt(payload, horizon_min)
    inverters: list[dict[str, Any]] = []
    for item in payload.get("inverters") or []:
        if not isinstance(item, dict):
            continue
        inverter_stats = (item.get("horizons") or {}).get(_horizon_key(horizon_min)) or {}
        inverters.append(
            {
                "inverter_id": item.get("inverter_id"),
                "name": item.get("name"),
                "leistung_w": inverter_stats.get("leistung_w"),
                "energie_kwh": inverter_stats.get("energie_kwh"),
                "leistung_pessimistisch_w": inverter_stats.get(
                    "leistung_pessimistisch_w"
                ),
                "k": item.get("k"),
                "grund": item.get("grund"),
                "possibly_curtailed": bool(item.get("possibly_curtailed")),
                "moegliche_leistung_w": inverter_stats.get("moegliche_leistung_w"),
            }
        )
    return {
        "grund": payload.get("grund") or "keine Kurzfrist-Prognose",
        "k": payload.get("k"),
        "possibly_curtailed": bool(payload.get("possibly_curtailed")),
        "moegliche_leistung_w": stats.get("moegliche_leistung_w"),
        "berechnet_um": payload.get("berechnet_um"),
        "hinweis": payload.get("hinweis"),
        "wechselrichter": inverters,
    }

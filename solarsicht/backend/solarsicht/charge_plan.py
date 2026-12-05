"""Täglicher Ladeplan im Prognosebetrieb (dynamischer Tarif, Teil 2).

SolarSicht **steuert nichts**.  Dieses Modul berechnet aus der gespeicherten
PV-Prognose, dem Day-Ahead-Preis, einem Lastprofil und dem Akku-/E-Auto-Bedarf
einen stündlichen Vorschlag.  Die Werte werden als API-Antwort und als
Home-Assistant-Sensoren veröffentlicht; die Ausführung übernimmt eine
Automation des Nutzers.

Die Heuristik ist bewusst dieselbe wie in Teil 1
(:mod:`solarsicht.sizing`): PV-Überschuss hat Vorrang, Netzladung nur bei
erwartetem Defizit und ausreichendem Preis-Spread, Entladen in den teuersten
Stunden.  Dieses Modul erweitert sie nur um den kurzen Tageshorizont, den
aktuellen Akku-SOC und die Ausgabe je Stunde.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, time, timedelta
from typing import Any

import numpy as np
import pandas as pd

from . import ha_client
from .config_model import ChargePlanConfig, Site, Tariff
from .load_profiles import household_profile, hourly_year_index
from .prices import PriceSeries, dynamic_end_price_ct, optimise_ev_charging
from .sizing import BatteryParameters, _dispatch_price_optimized

LOGGER = logging.getLogger("solarsicht.charge_plan")

ACTION_GRID_CHARGE = "netz_laden"
ACTION_HOLD = "halten"
ACTION_DISCHARGE = "entladen"
ACTION_NORMAL = "normal"

ACTION_LABELS = {
    ACTION_GRID_CHARGE: "Netz laden",
    ACTION_HOLD: "Halten (Entladesperre)",
    ACTION_DISCHARGE: "Entladen",
    ACTION_NORMAL: "Normal",
}

# Der Plan endet spätestens am Ende von morgen.  Mehr ist mit Day-Ahead-Preisen
# nicht belastbar und für den Alltag nicht nötig.
MAX_PLAN_HOURS = 48
LOAD_PROFILE_DAYS = 14
DEFAULT_HOUSEHOLD_KWH = 3_500.0
CHEAPEST_WINDOW_HOURS = 2


def _now_local(site: Site, now: datetime | None = None) -> datetime:
    current = now or datetime.now(site.tz)
    if current.tzinfo is None:
        current = current.replace(tzinfo=site.tz)
    return current.astimezone(site.tz)


def _round(value: Any, digits: int = 3) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return round(number, digits)


def _clock_minutes(value: str, fallback: int) -> int:
    try:
        hour, minute = str(value or "").split(":")[:2]
        return max(0, min(23, int(hour))) * 60 + max(0, min(59, int(minute)))
    except (TypeError, ValueError):
        return fallback


def _is_in_window(hour: float, start_hour: float, end_hour: float) -> bool:
    if abs(start_hour - end_hour) < 1e-9:
        return True
    if start_hour < end_hour:
        return start_hour <= hour < end_hour
    return hour >= start_hour or hour < end_hour


def _price_series_local(
    price_series: PriceSeries | pd.Series | None, timezone: str
) -> pd.Series:
    if price_series is None:
        return pd.Series(dtype=float)
    series = (
        price_series.series
        if isinstance(price_series, PriceSeries)
        else price_series
    )
    if not isinstance(series, pd.Series) or series.empty:
        return pd.Series(dtype=float)
    series = series.dropna().sort_index()
    if series.index.tz is None:
        series = series.tz_localize(timezone)
    else:
        series = series.tz_convert(timezone)
    return series


def plan_horizon(
    price_series: PriceSeries | pd.Series | None,
    site: Site,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Stundenraster bis zum Ende der bekannten Preise (heute + ggf. morgen)."""

    current = _now_local(site, now)
    start = pd.Timestamp(current).floor("h")
    prices = _price_series_local(price_series, site.timezone)
    tomorrow = start.normalize() + pd.Timedelta(days=1)
    day_after_tomorrow = tomorrow + pd.Timedelta(days=1)

    if prices.empty:
        return {
            "hours": pd.DatetimeIndex([], tz=site.timezone),
            "prices": pd.Series(dtype=float),
            "known_until": start,
            "last_price_at": None,
            "has_tomorrow": False,
            "end_of_today": tomorrow,
            "start": start,
            "no_prices": True,
        }

    last_price_at = prices.index.max()
    has_tomorrow = bool((prices.index >= tomorrow).any())
    # Der Plan reicht nur so weit, wie echte Stundenpreise vorliegen.  Fehlt
    # morgen, endet er an Mitternacht; das ist im Ergebnis sichtbar.
    if last_price_at < tomorrow:
        known_until = tomorrow
    else:
        known_until = min(last_price_at.floor("h") + pd.Timedelta(hours=1), day_after_tomorrow)
    known_until = min(known_until, start + pd.Timedelta(hours=MAX_PLAN_HOURS))
    if known_until <= start:
        hours = pd.DatetimeIndex([], tz=site.timezone)
    else:
        hours = pd.date_range(start, known_until, freq="h", inclusive="left")

    aligned = prices.reindex(hours, method="ffill").ffill().bfill()
    # Ein Preis darf nur bis zu seinem letzten bekannten Zeitpunkt fortgeschrieben
    # werden; danach ist der Horizont ohnehin zu Ende.
    aligned = aligned.where(aligned.index <= last_price_at, np.nan)
    return {
        "hours": hours,
        "prices": aligned,
        "known_until": known_until,
        "last_price_at": last_price_at,
        "has_tomorrow": has_tomorrow,
        "end_of_today": tomorrow,
        "start": start,
        "no_prices": bool(hours.empty),
    }


def hourly_pv(forecast: dict[str, Any] | None, timezone: str) -> pd.Series:
    """15-Minuten-Prognose → stündliche PV-Energie in kWh."""

    rows = (forecast or {}).get("values") or []
    if not isinstance(rows, list) or not rows:
        return pd.Series(dtype=float)
    points: list[tuple[pd.Timestamp, float]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            stamp = pd.Timestamp(row.get("timestamp"))
            power = float(row.get("pv_power") or 0.0)
        except (TypeError, ValueError):
            continue
        if stamp is pd.NaT or not math.isfinite(power):
            continue
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize("UTC")
        points.append((stamp, max(0.0, power)))
    if not points:
        return pd.Series(dtype=float)
    series = pd.Series(
        [value for _stamp, value in points],
        index=pd.DatetimeIndex([stamp for stamp, _value in points]),
    )
    series = series[~series.index.duplicated(keep="last")].sort_index()
    local = series.tz_convert(timezone)
    # Mittelwert der Leistung (W) je Stunde × 1 h / 1000 = kWh in dieser Stunde.
    hourly = (local.groupby(local.index.floor("h")).mean() / 1000.0).rename("pv_kwh")
    return hourly


def household_annual_kwh(site: Site) -> float:
    energy = getattr(site, "energy", None)
    household = getattr(energy, "household", None) if energy is not None else None
    annual = getattr(household, "annual_kwh", None) if household is not None else None
    try:
        value = float(annual)
        if value > 0:
            return value
    except (TypeError, ValueError):
        pass
    try:
        persons = int(getattr(household, "persons", 4) or 4)
    except (TypeError, ValueError):
        persons = 4
    return max(1_200.0, persons * 850.0)


def standard_load_profile(site: Site, hours: pd.DatetimeIndex) -> np.ndarray:
    """Standardprofil aus dem Jahresverbrauch, gemittelt je Wochentag/Stunde."""

    if len(hours) == 0:
        return np.zeros(0, dtype=float)
    annual = household_annual_kwh(site)
    energy = getattr(site, "energy", None)
    household = getattr(energy, "household", None) if energy is not None else None
    persons = int(getattr(household, "persons", 4) or 4)
    building_type = str(getattr(household, "building_type", "sfh") or "sfh")
    presence = str(getattr(household, "presence_daytime", "mixed") or "mixed")
    electric_dhw = bool(getattr(household, "electric_dhw", False))
    year_index = hourly_year_index(2023, site.timezone)
    year = household_profile(
        annual,
        persons=persons,
        building_type=building_type,
        presence_daytime=presence,
        electric_dhw=electric_dhw,
        times=year_index,
        timezone=site.timezone,
    )
    local = year.index.tz_convert(site.timezone)
    frame = pd.DataFrame(
        {
            "weekday": local.day_of_week.to_numpy(dtype=int),
            "hour": local.hour.to_numpy(dtype=int),
            "kwh": year.to_numpy(dtype=float),
        }
    )
    lookup = frame.groupby(["weekday", "hour"])["kwh"].mean()
    target = hours.tz_convert(site.timezone)
    values = np.zeros(len(hours), dtype=float)
    fallback = max(0.0, annual / 8760.0)
    for position, stamp in enumerate(target):
        value = lookup.get((int(stamp.day_of_week), int(stamp.hour)))
        values[position] = float(value) if value is not None else fallback
    return values


def _hourly_from_measured(profile: np.ndarray, hours: pd.DatetimeIndex) -> np.ndarray:
    """7×24-Mittelwerte eines gemessenen Profils auf die Zielstunden legen."""

    if len(hours) == 0:
        return np.zeros(0, dtype=float)
    if profile.ndim != 2 or profile.shape != (7, 24):
        return np.zeros(len(hours), dtype=float)
    values = np.asarray(
        [profile[int(stamp.dayofweek), int(stamp.hour)] for stamp in hours],
        dtype=float,
    )
    return np.maximum(0.0, values)


def measured_load_profile(values: pd.Series, timezone: str) -> np.ndarray:
    """14-Tage-Leistungsreihe (W) → mittleres kWh-Profil je Wochentag/Stunde."""

    if values is None or values.empty:
        return np.zeros((7, 24), dtype=float)
    series = values.copy()
    if series.index.tz is None:
        series.index = series.index.tz_localize("UTC")
    local = series.tz_convert(timezone)
    hourly = local.resample("1h").mean() / 1000.0
    if hourly.empty:
        return np.zeros((7, 24), dtype=float)
    frame = pd.DataFrame(
        {
            "weekday": hourly.index.day_of_week.to_numpy(dtype=int),
            "hour": hourly.index.hour.to_numpy(dtype=int),
            "kwh": hourly.to_numpy(dtype=float),
        }
    )
    means = frame.groupby(["weekday", "hour"])["kwh"].mean()
    profile = np.zeros((7, 24), dtype=float)
    for (weekday, hour), value in means.items():
        profile[int(weekday), int(hour)] = max(0.0, float(value))
    return profile


def read_measured_load_profile(
    site: Site, hours: pd.DatetimeIndex, *, now: datetime | None = None
) -> tuple[np.ndarray | None, str | None]:
    """Optionalen HA-Hausverbrauch lesen; ohne Daten ``None`` zurückgeben."""

    config = getattr(site, "charge_plan", None)
    entity = getattr(config, "household_power_entity", None)
    if not entity or not ha_client.configured() or len(hours) == 0:
        return None, None
    current = _now_local(site, now)
    start = current - timedelta(days=LOAD_PROFILE_DAYS)
    try:
        state = ha_client.get_state(entity)
        unit = ""
        if isinstance(state, dict):
            attrs = state.get("attributes")
            if isinstance(attrs, dict):
                unit = str(attrs.get("unit_of_measurement") or "").strip().lower()
        if unit in {"wh", "kwh", "mwh"}:
            # Energiezähler: Zuwachs je Stunde.  sensor_series liefert die
            # 15-Minuten-Mittelwerte des Zählerstands; die Differenz ist die
            # verbrauchte Energie in diesem Intervall.
            counter = ha_client.sensor_series(entity, start, current, tz=site.timezone)
            if counter is None or counter.empty:
                return None, "Hausverbrauch-Sensor liefert keine Historie."
            factor = 1_000.0 if unit == "mwh" else (1.0 / 1000.0 if unit == "wh" else 1.0)
            hourly = (counter * factor).diff().clip(lower=0.0).resample("1h").sum()
            if hourly.empty or float(hourly.sum()) <= 0:
                return None, "Hausverbrauch-Sensor liefert keine verwertbaren Zählerstände."
            # Wie beim Leistungssensor ein 7×24-Mittel bilden.
            local = hourly.tz_convert(site.timezone)
            frame = pd.DataFrame(
                {
                    "weekday": local.index.day_of_week.to_numpy(dtype=int),
                    "hour": local.index.hour.to_numpy(dtype=int),
                    "kwh": hourly.to_numpy(dtype=float),
                }
            )
            means = frame.groupby(["weekday", "hour"])["kwh"].mean()
            profile = np.zeros((7, 24), dtype=float)
            for (weekday, hour), value in means.items():
                profile[int(weekday), int(hour)] = max(0.0, float(value))
        else:
            power = ha_client.power_series(entity, start, current, tz=site.timezone)
            if power is None or power.empty:
                return None, "Hausverbrauch-Sensor liefert keine Historie."
            profile = measured_load_profile(power, site.timezone)
        values = _hourly_from_measured(profile, hours)
        if float(np.sum(values)) <= 0:
            return None, "Hausverbrauch-Sensor liefert keine verwertbaren Werte."
        return values, None
    except Exception as exc:  # noqa: BLE001 - the plan must still be computed
        LOGGER.warning("Hausverbrauch-Sensor konnte nicht gelesen werden: %s", exc)
        return None, "Hausverbrauch-Sensor konnte nicht gelesen werden."


def read_soc_percent(entity: str | None) -> float | None:
    """Aktuellen SOC eines HA-Sensors in Prozent lesen (0–100)."""

    if not entity or not ha_client.configured():
        return None
    try:
        result = ha_client.current_value(entity)
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("SOC-Sensor %s konnte nicht gelesen werden: %s", entity, exc)
        return None
    if result is None:
        return None
    value, _timestamp, unit = result
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    normalized = str(unit or "").strip().lower()
    if normalized in {"%", "percent", "prozent"} or number > 1.5:
        pct = number
    elif 0.0 <= number <= 1.5:
        pct = number * 100.0
    else:
        pct = number
    return round(max(0.0, min(100.0, pct)), 1)


def _ev_energy_needed(
    site: Site, ev_soc_pct: float | None
) -> float:
    config: ChargePlanConfig = site.charge_plan
    energy = max(0.0, float(config.ev_energy_kwh or 0.0))
    if ev_soc_pct is None:
        return energy
    battery = max(0.0, float(config.ev_battery_kwh or 0.0))
    target = max(0.0, min(100.0, float(config.ev_target_soc or 0.0)))
    needed = max(0.0, (target - float(ev_soc_pct)) / 100.0 * battery)
    # Ein kleiner Puffer ist im Alltag realistisch; ohne SOC-Sensor gilt die
    # eingegebene Energiemenge.
    return max(0.0, needed)


def build_ev_plan(
    site: Site,
    hours: pd.DatetimeIndex,
    prices: np.ndarray,
    pv: np.ndarray,
    household: np.ndarray,
    *,
    now: datetime | None = None,
    ev_soc_pct: float | None = None,
) -> tuple[np.ndarray, list[dict[str, Any]], list[str]]:
    """E-Auto in das Standfenster legen: PV zuerst, Rest günstigste Stunden."""

    config: ChargePlanConfig = site.charge_plan
    warnings: list[str] = []
    result = np.zeros(len(hours), dtype=float)
    if not config.ev_enabled or len(hours) == 0:
        return result, [], warnings
    needed = _ev_energy_needed(site, ev_soc_pct)
    if needed <= 1e-6:
        if ev_soc_pct is not None:
            warnings.append(
                "Das E-Auto hat seinen Ziel-SOC bereits erreicht – für den "
                "Plan ist keine Autoladung nötig."
            )
        return result, [], warnings

    start_minutes = _clock_minutes(config.ev_arrival, 18 * 60)
    end_minutes = _clock_minutes(config.ev_departure, 7 * 60)
    start_hour = start_minutes / 60.0
    end_hour = end_minutes / 60.0
    local = hours.tz_convert(site.timezone)
    hour_values = local.hour.to_numpy(dtype=float) + local.minute.to_numpy(dtype=float) / 60.0
    now_local = _now_local(site, now)

    # Eine Sitzung beginnt jetzt, wenn das Auto gerade im Fenster steht; sonst
    # bei der nächsten Ankunft.  Danach je weiterem Ankunftstag eine Sitzung.
    base = pd.Series(0.0, index=hours)
    session_starts: list[pd.Timestamp] = []
    first_day = now_local.date()
    last_day = local[-1].date()
    cursor = first_day
    while cursor <= last_day:
        arrival = pd.Timestamp(
            datetime.combine(cursor, time.min, tzinfo=site.tz)
            + timedelta(minutes=start_minutes)
        )
        if cursor == first_day and _is_in_window(
            now_local.hour + now_local.minute / 60.0, start_hour, end_hour
        ):
            arrive = pd.Timestamp(now_local).floor("h")
        else:
            arrive = arrival
        if arrive >= hours[0] and arrive < hours[-1] + pd.Timedelta(hours=1):
            # Keine Sitzung doppelt anlegen, wenn jetzt bereits im Fenster
            # gestartet wurde und die heutige Ankunft davor liegt.
            if not session_starts or arrive > session_starts[-1]:
                session_starts.append(arrive)
                position = int(hours.searchsorted(arrive, side="left"))
                if position < len(hours):
                    base.iloc[position] = needed
        cursor += timedelta(days=1)

    if not session_starts:
        return result, [], ["Der Planhorizont enthält kein E-Auto-Ladefenster."]

    charger_kw = 11.0
    energy = getattr(site, "energy", None)
    ev = getattr(energy, "ev", None) if energy is not None else None
    if ev is not None:
        try:
            charger_kw = max(1.4, float(getattr(ev, "charger_kw", 11.0) or 11.0))
        except (TypeError, ValueError):
            charger_kw = 11.0
    surplus = np.maximum(0.0, np.asarray(pv, dtype=float) - np.asarray(household, dtype=float))
    # PV-Vorrang gilt nur, solange das Auto tatsächlich im Standfenster ist.
    # Sonst würde der Plan tagsüber PV für ein erst abends ankommendes Auto
    # reservieren.
    in_window = np.asarray(
        [_is_in_window(float(hour), start_hour, end_hour) for hour in hour_values],
        dtype=bool,
    )
    surplus = np.where(in_window, surplus, 0.0)
    optimized = optimise_ev_charging(
        base,
        prices,
        times=hours,
        timezone_name=site.timezone,
        plugged_from=config.ev_arrival,
        plugged_to=config.ev_departure,
        charger_kw=charger_kw,
        pv_surplus_kwh=surplus,
    )
    result = np.maximum(0.0, optimized.to_numpy(dtype=float))
    sessions = [
        {
            "start": pd.Timestamp(item).isoformat(),
            "start_label": pd.Timestamp(item).strftime("%d.%m. %H:%M"),
            "energy_kwh": round(float(needed), 1),
        }
        for item in session_starts
    ]
    if ev_soc_pct is None:
        warnings.append(
            "Kein Auto-SOC-Sensor: Der Plan rechnet mit "
            f"{needed:.1f} kWh je Ladung."
        )
    return result, sessions, warnings


def _baseline_self_consumption(
    pv: np.ndarray,
    load: np.ndarray,
    capacity_kwh: float,
    params: BatteryParameters,
    prices: np.ndarray,
    *,
    soc_start_fraction: float,
) -> tuple[float, np.ndarray]:
    """Kosten ohne Preisstrategie (nur PV-Eigenverbrauch) als Vergleich."""

    n = len(pv)
    soc = capacity_kwh * min(params.soc_max, max(params.soc_min, soc_start_fraction))
    soc_min = capacity_kwh * params.soc_min
    soc_max = capacity_kwh * params.soc_max
    charge_limit = max(
        0.0,
        min(
            params.max_charge_kw if params.max_charge_kw > 0 else capacity_kwh * params.c_rate,
            capacity_kwh * params.c_rate,
        ),
    )
    discharge_limit = max(
        0.0,
        min(
            params.max_discharge_kw
            if params.max_discharge_kw > 0
            else capacity_kwh * params.c_rate,
            capacity_kwh * params.c_rate,
        ),
    )
    imports = np.zeros(n, dtype=float)
    for index in range(n):
        pv_t = max(0.0, float(pv[index]))
        load_t = max(0.0, float(load[index]))
        direct = min(pv_t, load_t)
        surplus = pv_t - direct
        deficit = load_t - direct
        room = max(0.0, soc_max - soc)
        charge = min(surplus, charge_limit, room / max(params.efficiency_charge, 1e-9))
        soc += charge * params.efficiency_charge
        available = max(0.0, soc - soc_min)
        discharge = min(
            deficit,
            discharge_limit,
            available * params.efficiency_discharge,
        )
        soc -= discharge / max(params.efficiency_discharge, 1e-9)
        imports[index] = max(0.0, deficit - discharge)
    cost = float(np.sum(imports * prices) / 100.0)
    return cost, imports


def _cheapest_window(
    hours: pd.DatetimeIndex, prices: np.ndarray, *, window_hours: int = 2
) -> dict[str, Any] | None:
    n = len(hours)
    if n == 0:
        return None
    size = max(1, min(int(window_hours), n))
    values = np.asarray(prices, dtype=float)
    best_pos = 0
    best_mean = float("inf")
    for pos in range(0, n - size + 1):
        mean = float(np.mean(values[pos : pos + size]))
        if mean < best_mean - 1e-9:
            best_mean = mean
            best_pos = pos
    start = hours[best_pos]
    end = start + pd.Timedelta(hours=size)
    same_day = start.date() == end.date()
    if same_day:
        label = f"{start.strftime('%H:%M')}–{end.strftime('%H:%M')}"
    else:
        label = f"{start.strftime('%d.%m. %H:%M')}–{end.strftime('%d.%m. %H:%M')}"
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "label": label,
        "avg_ct_kwh": _round(best_mean, 2),
        "hours": size,
    }


def _window_label(hours: list[pd.Timestamp]) -> str:
    if not hours:
        return ""
    first = hours[0]
    last = hours[-1] + pd.Timedelta(hours=1)
    if first.date() == last.date():
        return f"{first.strftime('%H:%M')}–{last.strftime('%H:%M')}"
    return f"{first.strftime('%d.%m. %H:%M')}–{last.strftime('%d.%m. %H:%M')}"


def _group_hours(hours: list[pd.Timestamp]) -> list[list[pd.Timestamp]]:
    groups: list[list[pd.Timestamp]] = []
    for stamp in hours:
        if groups and stamp - groups[-1][-1] == pd.Timedelta(hours=1):
            groups[-1].append(stamp)
        else:
            groups.append([stamp])
    return groups


def _day_totals(
    hours: pd.DatetimeIndex,
    plan_cost: np.ndarray,
    baseline_cost: np.ndarray,
    import_kwh: np.ndarray,
    discharge_kwh: np.ndarray,
    grid_charge_kwh: np.ndarray,
    ev_kwh: np.ndarray,
) -> dict[str, Any]:
    local = hours.tz_convert(hours.tz)
    days = sorted({stamp.date() for stamp in local})
    result: dict[str, Any] = {}
    for day in days:
        mask = np.asarray([stamp.date() == day for stamp in local], dtype=bool)
        result[day.isoformat()] = {
            "cost_plan_eur": _round(float(np.sum(plan_cost[mask])), 2),
            "cost_without_plan_eur": _round(float(np.sum(baseline_cost[mask])), 2),
            "savings_eur": _round(
                float(np.sum(baseline_cost[mask] - plan_cost[mask])), 2
            ),
            "import_kwh": _round(float(np.sum(import_kwh[mask])), 2),
            "discharge_kwh": _round(float(np.sum(discharge_kwh[mask])), 2),
            "grid_charge_kwh": _round(float(np.sum(grid_charge_kwh[mask])), 2),
            "ev_kwh": _round(float(np.sum(ev_kwh[mask])), 2),
        }
    return result


def build_charge_plan(
    site: Site,
    forecast: dict[str, Any] | None,
    price_series: PriceSeries | pd.Series | None,
    *,
    now: datetime | None = None,
    shortterm: dict[str, Any] | None = None,
    load_profile: np.ndarray | None = None,
    battery_soc_pct: float | None = None,
    ev_soc_pct: float | None = None,
    load_profile_source: str | None = None,
) -> dict[str, Any]:
    """Reinen Tagesplan berechnen (ohne Netzwerkzugriffe)."""

    config: ChargePlanConfig = site.charge_plan
    current = _now_local(site, now)
    if not config.enabled:
        return {
            "enabled": False,
            "status": "disabled",
            "generated_at": current.isoformat(),
            "timezone": site.timezone,
            "hours": [],
            "warnings": [],
            "summary": "Der Ladeplan ist ausgeschaltet.",
        }

    horizon = plan_horizon(price_series, site, now=current)
    hours: pd.DatetimeIndex = horizon["hours"]
    prices_series: pd.Series = horizon["prices"]
    warnings: list[str] = []
    price_meta = (
        price_series
        if isinstance(price_series, PriceSeries)
        else None
    )
    if price_meta is not None and price_meta.is_fallback:
        warnings.extend(price_meta.warnings)
        warnings.append(
            "Es liegen keine echten Day-Ahead-Preise vor. Der Plan nutzt das "
            "typische Preisprofil und ist nur eine Näherung."
        )
    if horizon["no_prices"] or len(hours) == 0:
        warnings.append(
            "Für den aktuellen Zeitraum liegen keine Day-Ahead-Preise vor. "
            "Bitte später erneut versuchen."
        )
        return {
            "enabled": True,
            "status": "no_prices",
            "generated_at": current.isoformat(),
            "timezone": site.timezone,
            "hours": [],
            "warnings": warnings,
            "summary": "Ohne Preise kann kein Ladeplan berechnet werden.",
            "source": price_meta.source if price_meta else None,
            "is_fallback": bool(price_meta.is_fallback) if price_meta else False,
        }

    if not forecast or not forecast.get("values"):
        warnings.append(
            "Es liegt noch keine PV-Prognose vor. Starte zuerst eine "
            "Prognoseberechnung, damit der Ladeplan entstehen kann."
        )
        return {
            "enabled": True,
            "status": "no_forecast",
            "generated_at": current.isoformat(),
            "timezone": site.timezone,
            "hours": [],
            "warnings": warnings,
            "summary": "Ohne PV-Prognose kann kein Ladeplan berechnet werden.",
            "source": price_meta.source if price_meta else None,
            "is_fallback": bool(price_meta.is_fallback) if price_meta else False,
        }

    if not horizon["has_tomorrow"]:
        warnings.append(
            "Die Day-Ahead-Preise für morgen fehlen noch. Der Plan endet daher "
            "um Mitternacht; die Preise erscheinen üblicherweise gegen 13–14 Uhr."
        )
    elif horizon["known_until"] < horizon["end_of_today"] + pd.Timedelta(days=1):
        warnings.append(
            "Für morgen sind noch nicht alle Stundenpreise bekannt. Der Plan "
            "endet mit der letzten bekannten Stunde."
        )

    # Preise: dynamisch je Stunde, bei Festpreis der feste Arbeitspreis.
    energy = getattr(site, "energy", None)
    tariff = getattr(energy, "tariff", None) if energy is not None else None
    if tariff is None:
        tariff = Tariff()
    exchange = prices_series.to_numpy(dtype=float)
    if str(tariff.type) == "dynamic":
        price_values = dynamic_end_price_ct(
            exchange,
            markup_ct_kwh=float(tariff.dynamic_markup_ct_kwh),
            vat_pct=float(tariff.dynamic_vat_pct),
            grid_fees_ct_kwh=float(tariff.dynamic_grid_fees_ct_kwh),
        )
    else:
        price_values = np.full(len(hours), float(tariff.retail_ct_kwh))
        warnings.append(
            "Der Tarif ist als Festpreis eingestellt. Der Plan zeigt dann nur "
            "die Verbrauchs- und Akkuführung, nicht die Preisersparnis eines "
            "dynamischen Tarifs."
        )

    pv_series = hourly_pv(forecast, site.timezone)
    pv_values = pv_series.reindex(hours, fill_value=0.0).to_numpy(dtype=float)
    pv_values = np.maximum(0.0, pv_values)
    nowcast_applied = False
    if isinstance(shortterm, dict) and shortterm.get("status") in {"ok", "nacht"}:
        try:
            k = float(shortterm.get("k"))
        except (TypeError, ValueError):
            k = None
        if k is not None and math.isfinite(k) and len(hours) and hours[0] == pd.Timestamp(current).floor("h"):
            pv_values[0] = max(0.0, pv_values[0] * min(1.5, max(0.0, k)))
            nowcast_applied = True

    if load_profile is not None and len(load_profile) == len(hours):
        household = np.maximum(0.0, np.asarray(load_profile, dtype=float))
        source = load_profile_source or "Gemessener Hausverbrauch (14 Tage)"
    else:
        household = standard_load_profile(site, hours)
        source = load_profile_source or "Standardprofil aus Jahresverbrauch"
        if config.household_power_entity:
            warnings.append(
                "Der Hausverbrauch-Sensor lieferte keine nutzbaren Werte. "
                "Der Plan nutzt das Standardprofil aus dem Jahresverbrauch."
            )

    ev_values, ev_sessions, ev_warnings = build_ev_plan(
        site,
        hours,
        price_values,
        pv_values,
        household,
        now=current,
        ev_soc_pct=ev_soc_pct,
    )
    warnings.extend(ev_warnings)
    total_load = household + ev_values

    battery = getattr(site, "battery", None)
    capacity = 0.0
    params = BatteryParameters()
    strategy = getattr(energy, "price_strategy", None) if energy is not None else None
    if battery is not None:
        try:
            usable = float(battery.usable_capacity_kwh or 0.0)
        except (TypeError, ValueError):
            usable = 0.0
        if usable > 0 and battery.enabled:
            window = max(0.05, float(battery.soc_max) - float(battery.soc_min))
            capacity = usable / window
    if capacity <= 0:
        warnings.append(
            "Kein nutzbarer Akku konfiguriert. Der Plan empfiehlt dann nur die "
            "E-Auto-Ladung und zeigt den Preisverlauf."
        )
    roundtrip = 0.90
    if strategy is not None:
        try:
            roundtrip = min(1.0, max(0.5, float(strategy.roundtrip_efficiency)))
        except (TypeError, ValueError):
            roundtrip = 0.90
    efficiency = math.sqrt(roundtrip)
    if capacity > 0 and battery is not None:
        params = BatteryParameters(
            efficiency_charge=efficiency,
            efficiency_discharge=efficiency,
            soc_min=float(battery.soc_min),
            soc_max=float(battery.soc_max),
            c_rate=float(battery.c_rate),
            max_charge_kw=float(battery.max_charge_kw),
            max_discharge_kw=float(battery.max_discharge_kw),
            standby_kw=0.0,
        )
    else:
        params = BatteryParameters(
            efficiency_charge=efficiency,
            efficiency_discharge=efficiency,
            soc_min=0.05,
            soc_max=0.95,
            c_rate=0.5,
            max_charge_kw=0.0,
            max_discharge_kw=0.0,
            standby_kw=0.0,
        )

    if battery_soc_pct is None and capacity > 0:
        warnings.append(
            "Kein Akku-SOC-Sensor verbunden. Der Plan startet konservativ bei "
            f"{float(battery.soc_min) * 100:.0f} %."
        )
    soc_start = (
        float(battery_soc_pct) / 100.0
        if battery_soc_pct is not None and capacity > 0
        else (float(params.soc_min) if capacity > 0 else 0.0)
    )
    soc_start = min(params.soc_max, max(params.soc_min, soc_start))

    if capacity > 0:
        optimized = _dispatch_price_optimized(
            pv_values,
            total_load,
            capacity,
            params,
            price_values,
            hours,
            site.timezone,
            strategy=strategy,
            ev_load=ev_values,
            soc_start_fraction=soc_start,
            charge_scope="horizon",
        )
        series = optimized["series"]
        import_values = np.asarray(series["import"], dtype=float)
        grid_charge = np.asarray(series["grid_charge"], dtype=float)
        discharge = np.asarray(series["discharge"], dtype=float)
        pv_charge = np.asarray(series["pv_charge"], dtype=float)
        soc_values = np.asarray(series["soc"], dtype=float)
    else:
        direct = np.minimum(pv_values, total_load)
        deficits = np.maximum(0.0, total_load - direct)
        import_values = deficits
        grid_charge = np.zeros(len(hours), dtype=float)
        discharge = np.zeros(len(hours), dtype=float)
        pv_charge = np.maximum(0.0, pv_values - direct)
        soc_values = np.zeros(len(hours), dtype=float)

    baseline_cost, baseline_import = _baseline_self_consumption(
        pv_values,
        total_load,
        capacity,
        params,
        price_values,
        soc_start_fraction=soc_start,
    )

    wear_ct = 0.0
    if strategy is not None:
        try:
            wear_ct = max(0.0, float(strategy.battery_wear_ct_kwh))
        except (TypeError, ValueError):
            wear_ct = 0.0
    plan_import_cost = float(np.sum(import_values * price_values) / 100.0)
    plan_wear_cost = float(np.sum(grid_charge) * wear_ct / 100.0)
    plan_cost_hourly = import_values * price_values / 100.0 + grid_charge * wear_ct / 100.0
    baseline_cost_hourly = baseline_import * price_values / 100.0
    total_plan_cost = float(np.sum(plan_cost_hourly))
    total_savings = baseline_cost - total_plan_cost

    local = hours.tz_convert(site.timezone)
    day_keys = local.normalize()
    day_low = (
        pd.DataFrame({"price": price_values, "day": day_keys})
        .groupby("day")["price"]
        .transform(lambda values: values.quantile(0.20))
        .to_numpy(dtype=float)
    )
    price_min = float(np.min(price_values))
    price_max = float(np.max(price_values))
    cheap_hold_limit = price_min + max(1.0, 0.10 * (price_max - price_min))
    future_max = np.empty(len(hours), dtype=float)
    deficit_future = np.empty(len(hours), dtype=float)
    deficit = np.maximum(0.0, total_load - pv_values)
    for index in range(len(hours)):
        future_max[index] = float(np.max(price_values[index : min(len(hours), index + 24)]))
        deficit_future[index] = float(np.sum(deficit[index : min(len(hours), index + 24)]))

    rows: list[dict[str, Any]] = []
    for index, stamp in enumerate(local):
        target_soc = _round(soc_values[index] * 100.0, 0)
        netz = float(grid_charge[index])
        entladen = float(discharge[index])
        auto = float(ev_values[index])
        if netz > 0.01:
            action = ACTION_GRID_CHARGE
        elif entladen > 0.01:
            action = ACTION_DISCHARGE
        else:
            future_is_higher = (
                future_max[index] > price_values[index] / max(roundtrip, 1e-9) + wear_ct + 0.01
            )
            hold = bool(
                capacity > 0
                and target_soc > params.soc_min * 100.0 + 0.5
                and price_values[index] <= min(day_low[index], cheap_hold_limit) + 0.5
                and future_is_higher
                and deficit_future[index] > 0.5
                and pv_values[index] <= total_load[index] + 0.05
            )
            action = ACTION_HOLD if hold else ACTION_NORMAL
        rows.append(
            {
                "stunde": stamp.isoformat(),
                "date": stamp.date().isoformat(),
                "hour": int(stamp.hour),
                "action": action,
                "aktion_label": ACTION_LABELS[action],
                "target_soc_pct": target_soc,
                "auto_laden": bool(auto > 0.01),
                "price_ct_kwh": _round(price_values[index], 2),
                "exchange_ct_kwh": _round(exchange[index], 2),
                "pv_kwh": _round(pv_values[index], 2),
                "last_kwh": _round(total_load[index], 2),
                "household_kwh": _round(household[index], 2),
                "auto_kwh": _round(auto, 2),
                "grid_charge_kwh": _round(netz, 2),
                "discharge_kwh": _round(entladen, 2),
                "pv_charge_kwh": _round(float(pv_charge[index]), 2),
                "import_kwh": _round(float(import_values[index]), 2),
                "netz_bezug_ct": _round(price_values[index] * float(import_values[index]), 2),
            }
        )

    current_position = None
    for index, stamp in enumerate(local):
        if stamp.floor("h") == pd.Timestamp(current).floor("h"):
            current_position = index
            break
    if current_position is None:
        current_position = 0
    current_row = rows[current_position] if rows else None
    cheapest = _cheapest_window(hours, price_values, window_hours=CHEAPEST_WINDOW_HOURS)

    charge_hours = [stamp for stamp, row in zip(local, rows) if row["action"] == ACTION_GRID_CHARGE]
    discharge_hours = [stamp for stamp, row in zip(local, rows) if row["action"] == ACTION_DISCHARGE]
    hold_hours = [stamp for stamp, row in zip(local, rows) if row["action"] == ACTION_HOLD]
    auto_hours = [stamp for stamp, row in zip(local, rows) if row["auto_laden"]]
    max_price_row = max(rows, key=lambda item: item["price_ct_kwh"]) if rows else None

    summary_parts: list[str] = []
    if charge_hours:
        groups = _group_hours(charge_hours)
        labels = []
        for group in groups[:2]:
            prefix = "heute" if group[0].date() == current.date() else "morgen"
            labels.append(f"{prefix} {_window_label(group)}")
        label = ", ".join(labels)
        peak_text = (
            f"bis zu {max_price_row['price_ct_kwh']:.0f} ct/kWh"
            if max_price_row
            else "einem höheren Preis später"
        )
        summary_parts.append(
            f"Lade {label} aus dem Netz, weil später {peak_text} anliegen und "
            "die PV-Prognose in dieser Zeit wenig liefert."
        )
    elif capacity > 0:
        summary_parts.append(
            "Kein Netzladen nötig: PV und Akku decken den erwarteten Bedarf, "
            "oder die Preisdifferenz ist zu klein."
        )
    if hold_hours:
        hold_text = (
            "In einer billigen Stunde"
            if len(hold_hours) == 1
            else f"In {len(hold_hours)} billigen Stunden"
        )
        summary_parts.append(
            f"{hold_text} hält der Akku seine Ladung "
            "(Entladesperre), damit sie am Abend zur Verfügung steht."
        )
    if discharge_hours:
        summary_parts.append(
            "Der Akku entlädt in den teuersten Stunden, statt Strom zuzukaufen."
        )
    if auto_hours:
        auto_groups = _group_hours(auto_hours)
        auto_label = ", ".join(_window_label(group) for group in auto_groups[:2])
        summary_parts.append(
            "Das E-Auto lädt zuerst mit PV-Überschuss; den Rest legt der Plan "
            f"in die günstigsten Stunden ({auto_label})."
        )
    if not summary_parts:
        summary_parts.append(
            "Der Plan kommt ohne Netzladen und ohne Preiseingriff aus."
        )
    if not horizon["has_tomorrow"]:
        summary_parts.append(
            "Für morgen fehlen die Preise noch – der Plan reicht deshalb nur bis Mitternacht."
        )

    days = _day_totals(
        hours,
        plan_cost_hourly,
        baseline_cost_hourly,
        import_values,
        discharge,
        grid_charge,
        ev_values,
    )
    today_key = current.date().isoformat()
    tomorrow_key = (current.date() + timedelta(days=1)).isoformat()
    today_data = days.get(
        today_key,
        {
            "cost_plan_eur": 0.0,
            "cost_without_plan_eur": 0.0,
            "savings_eur": 0.0,
            "import_kwh": 0.0,
            "discharge_kwh": 0.0,
            "grid_charge_kwh": 0.0,
            "ev_kwh": 0.0,
        },
    )
    tomorrow_data = days.get(
        tomorrow_key,
        {
            "cost_plan_eur": 0.0,
            "cost_without_plan_eur": 0.0,
            "savings_eur": 0.0,
            "import_kwh": 0.0,
            "discharge_kwh": 0.0,
            "grid_charge_kwh": 0.0,
            "ev_kwh": 0.0,
        },
    )
    if not horizon["has_tomorrow"]:
        tomorrow_data = {**tomorrow_data, "available": False}
    else:
        tomorrow_data = {**tomorrow_data, "available": True}

    result = {
        "enabled": True,
        "status": "ok",
        "generated_at": current.isoformat(),
        "timezone": site.timezone,
        "source": price_meta.source if price_meta else "Preiszeitreihe",
        "zone": price_meta.zone if price_meta else None,
        "attribution": price_meta.attribution if price_meta else None,
        "is_fallback": bool(price_meta.is_fallback) if price_meta else False,
        "known_until": horizon["known_until"].isoformat(),
        "has_tomorrow": bool(horizon["has_tomorrow"]),
        "horizon_hours": len(hours),
        "nowcast_applied": nowcast_applied,
        "load_profile_source": source,
        "hours": rows,
        "current": current_row,
        "cheapest_window": cheapest,
        "summary": " ".join(summary_parts),
        "warnings": list(dict.fromkeys(warnings)),
        "assumptions": {
            "tariff_type": str(tariff.type),
            "roundtrip_efficiency": _round(roundtrip, 3),
            "battery_wear_ct_kwh": _round(wear_ct, 2),
            "usable_battery_kwh": _round(
                capacity * max(0.0, params.soc_max - params.soc_min), 1
            ),
            "soc_start_pct": _round(soc_start * 100.0, 0),
            "load_profile_days": LOAD_PROFILE_DAYS,
            "ev_sessions": ev_sessions,
            "ev_mode": config.ev_mode,
        },
        "totals": {
            "cost_plan_eur": _round(total_plan_cost, 2),
            "cost_without_plan_eur": _round(baseline_cost, 2),
            "savings_eur": _round(total_savings, 2),
            "import_kwh": _round(float(np.sum(import_values)), 2),
            "grid_charge_kwh": _round(float(np.sum(grid_charge)), 2),
            "discharge_kwh": _round(float(np.sum(discharge)), 2),
            "pv_kwh": _round(float(np.sum(pv_values)), 2),
            "load_kwh": _round(float(np.sum(total_load)), 2),
            "auto_kwh": _round(float(np.sum(ev_values)), 2),
            "wear_cost_eur": _round(plan_wear_cost, 2),
            "plan_import_cost_eur": _round(plan_import_cost, 2),
        },
        "today": today_data,
        "tomorrow": tomorrow_data,
        "savings_today_eur": today_data["savings_eur"],
        "savings_tomorrow_eur": tomorrow_data["savings_eur"],
        "ev_sessions": ev_sessions,
        "hours_count": len(rows),
    }
    return result


def sensor_state(plan: dict[str, Any] | None) -> dict[str, Any]:
    """Werte und Attribute für MQTT-Discovery und REST-Fallback."""

    payload = plan if isinstance(plan, dict) else {}
    current = payload.get("current") if isinstance(payload.get("current"), dict) else {}
    hours = payload.get("hours") if isinstance(payload.get("hours"), list) else []
    stunden = [
        {
            "stunde": row.get("stunde"),
            "aktion": row.get("action"),
            "preis_ct_kwh": row.get("price_ct_kwh"),
            "pv_kwh": row.get("pv_kwh"),
            "last_kwh": row.get("last_kwh"),
            "soc_prozent": row.get("target_soc_pct"),
            "auto_laden": bool(row.get("auto_laden")),
        }
        for row in hours
        if isinstance(row, dict)
    ]
    cheapest = payload.get("cheapest_window") or {}
    return {
        "ladeplan_aktion": str(current.get("action") or ACTION_NORMAL),
        "ladeplan_aktion_label": str(
            current.get("aktion_label") or ACTION_LABELS[ACTION_NORMAL]
        ),
        "akku_ziel_soc": _round(current.get("target_soc_pct"), 0),
        "netzladen_empfohlen": "ON" if current.get("action") == ACTION_GRID_CHARGE else "OFF",
        "akku_entladesperre": "ON" if current.get("action") == ACTION_HOLD else "OFF",
        "auto_laden_empfohlen": "ON" if current.get("auto_laden") else "OFF",
        "strompreis_aktuell": _round(current.get("price_ct_kwh"), 2),
        "guenstigstes_fenster": str(cheapest.get("label") or ""),
        "ladeplan_stunden": stunden,
        "strompreis_attribute": {
            "stunden": stunden,
            "guenstigstes_fenster": cheapest or None,
            "stand": payload.get("generated_at"),
            "zusammenfassung": payload.get("summary"),
            "warnungen": payload.get("warnings") or [],
        },
        "ladeplan_attribute": {
            "status": payload.get("status"),
            "stand": payload.get("generated_at"),
            "known_until": payload.get("known_until"),
            "has_tomorrow": payload.get("has_tomorrow"),
            "summary": payload.get("summary"),
            "warnings": payload.get("warnings") or [],
            "totals": payload.get("totals") or {},
            "today": payload.get("today"),
            "tomorrow": payload.get("tomorrow"),
            "hours": stunden,
        },
        "guenstigstes_fenster_attribute": {
            "start": cheapest.get("start"),
            "ende": cheapest.get("end"),
            "avg_ct_kwh": cheapest.get("avg_ct_kwh"),
        },
    }


__all__ = [
    "ACTION_DISCHARGE",
    "ACTION_GRID_CHARGE",
    "ACTION_HOLD",
    "ACTION_LABELS",
    "ACTION_NORMAL",
    "LOAD_PROFILE_DAYS",
    "build_charge_plan",
    "build_ev_plan",
    "household_annual_kwh",
    "hourly_pv",
    "measured_load_profile",
    "plan_horizon",
    "read_measured_load_profile",
    "read_soc_percent",
    "sensor_state",
    "standard_load_profile",
]

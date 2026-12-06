"""Synthetic 8760-hour load profiles for the SolarSicht planning tool.

Everything in this module is generated from a small, documented set of
behavioural assumptions.  No BDEW, APCS or HTW profile data is embedded; those
profiles either have no open licence or are CC BY-NC.  The synthetic profiles
are deterministic (same inputs → same output) and are normalised so that their
annual sum equals the requested annual energy exactly (within floating-point
tolerance).

The profiles model:

* household electricity with a morning/evening peak, weekday/weekend and
  seasonal modulation (and an optional electric hot-water boost),
* electric-car charging at home, distributed over the days the car is at home
  and over an evening, night, daytime or mixed charging window,
* a heat pump whose heat demand follows heating-degree hours of the weather
  year, with a temperature-dependent COP calibrated to the user's JAZ and a
  separate hot-water base load,
* optional other loads (pool, air conditioning, heating rod, sauna, server).

All functions work on a timezone-aware hourly ``DatetimeIndex`` with 8760
values (29 February is ignored).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

HOURS_PER_YEAR = 8760
DEFAULT_YEAR = 2023
# Heizwerte für die Umrechnung der Brennstoffpreise.
PELLETS_KWH_PER_KG = 4.8
WOODCHIPS_KWH_PER_SRM = 750.0
LOGWOOD_KWH_PER_RM = 1800.0
HEATING_OIL_KWH_PER_L = 10.0
# Sommer-Teillastwirkungsgrade der bestehenden Kessel.
BOILER_EFFICIENCY_DEFAULTS = {
    "pellets": 0.55,
    "woodchips": 0.50,
    "logwood": 0.45,
    "oil": 0.65,
    "gas": 0.75,
}
# Jahresnutzungsgrade (Jahresmittel, nicht Sommer-Teillast).  Annahme, im
# Formular überschreibbar; Pellets/Hackgut/Scheitholz/Öl/Gas wie im Auftrag.
ANNUAL_EFFICIENCY_DEFAULTS = {
    "pellets": 0.85,
    "woodchips": 0.80,
    "logwood": 0.70,
    "oil": 0.85,
    "gas": 0.90,
    "district": 1.00,
    "electric": 1.00,
}
# Einheit der vom Nutzer eingetragenen Jahres-/Sommer-Brennstoffmenge.
# ``factor`` rechnet die Menge in die Einheit des Heizwerts um
# (Pellets: t -> kg, sonst 1:1).
FUEL_QUANTITY_LABELS = {
    "pellets": ("t", "t Pellets", 1000.0),
    "woodchips": ("srm", "srm Hackschnitzel", 1.0),
    "logwood": ("rm", "rm Scheitholz", 1.0),
    "oil": ("l", "l Heizöl", 1.0),
    "gas": ("kWh", "kWh Gas", 1.0),
    "district": ("kWh", "kWh Fernwärme", 1.0),
    "electric": ("kWh", "kWh Strom", 1.0),
}
# Mai–September hat 153 Tage.  Mai und September zählen nur zur Hälfte als
# reiner Warmwasser-Zeitraum (in den Randmonaten heizt der Kessel noch mit).
SUMMER_PERIOD_DAYS = 153.0
SUMMER_HOT_WATER_DAYS = 31.0 * 0.5 + 30.0 + 31.0 + 31.0 + 30.0 * 0.5  # 122,5

# Heizperiode (06.12.26): Statt pauschal "Mai/September halb" fragt der
# Planer, von wann bis wann geheizt wird.  Ohne Angabe wird sie aus den
# Stundentemperaturen des Standorts bestimmt: Heiztag = 15-Tage-Mittel der
# Tagesmitteltemperatur unter der Heizgrenze.  Grenzen auf halbe Monate.
HEATING_SEASON_LIMIT_C = 14.0
HEATING_SEASON_FALLBACK = ("10-01", "04-30")
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _season_doy(value: str, *, end: bool) -> int:
    """'MM-DD' (DD = 01, 15 oder 31 = Monatsende) -> Tag im Jahr 1..365."""

    month_text, day_text = str(value).split("-", 1)
    month = max(1, min(12, int(month_text)))
    day = int(day_text)
    last = _MONTH_DAYS[month - 1]
    day = last if day >= 28 else max(1, min(last, day))
    return sum(_MONTH_DAYS[: month - 1]) + day


def heating_season_mask_doy(season: tuple[str, str]) -> np.ndarray:
    """Bool-Array über 365 Tage: True = Heiztag (inklusive Grenzen)."""

    start = _season_doy(season[0], end=False)
    stop = _season_doy(season[1], end=True)
    days = np.arange(1, 366)
    if start <= stop:
        return (days >= start) & (days <= stop)
    return (days >= start) | (days <= stop)


def _half_month_label(doy: int, *, end: bool) -> str:
    """Tag im Jahr auf 'MM-01' / 'MM-15' / 'MM-31' runden."""

    doy = int(max(1, min(365, doy)))
    month = 1
    remaining = doy
    while remaining > _MONTH_DAYS[month - 1]:
        remaining -= _MONTH_DAYS[month - 1]
        month += 1
    last = _MONTH_DAYS[month - 1]
    if end:
        if remaining < 8:
            month = 12 if month == 1 else month - 1
            return f"{month:02d}-31"
        return f"{month:02d}-15" if remaining < 23 else f"{month:02d}-31"
    if remaining < 8:
        return f"{month:02d}-01"
    if remaining < 23:
        return f"{month:02d}-15"
    month = 1 if month == 12 else month + 1
    return f"{month:02d}-01"


def suggest_heating_season(
    times: pd.DatetimeIndex | None,
    temperatures_c: Any,
    timezone: str = "Europe/Vienna",
    limit_c: float = HEATING_SEASON_LIMIT_C,
) -> tuple[str, str]:
    """Heizperiode aus Stundentemperaturen (Herbstbeginn, Frühjahrsende)."""

    try:
        temps = pd.Series(np.asarray(temperatures_c, dtype=float), index=times)
        local = (
            temps.index.tz_convert(timezone)
            if temps.index.tz is not None
            else temps.index.tz_localize(timezone)
        )
        temps.index = local
        daily = temps.groupby(local.day_of_year).mean()
        daily = daily.reindex(range(1, 367)).interpolate(limit_direction="both").iloc[:365]
        smooth = pd.concat([daily.iloc[-15:], daily, daily.iloc[:15]]).rolling(
            15, center=True
        ).mean().iloc[15:-15].to_numpy()
    except Exception:  # noqa: BLE001 - ohne Temperaturen: Standardwert
        return HEATING_SEASON_FALLBACK
    heating = smooth < float(limit_c)
    if heating.all() or not heating.any():
        return HEATING_SEASON_FALLBACK
    # Letzter Heiztag im Frühjahr (vor dem Sommer-Minimum) und erster im Herbst.
    summer_centre = int(np.argmax(smooth))
    spring = np.where(heating[:summer_centre])[0]
    autumn = np.where(heating[summer_centre:])[0]
    if not len(spring) or not len(autumn):
        return HEATING_SEASON_FALLBACK
    last_spring = int(spring[-1]) + 1
    first_autumn = int(autumn[0]) + summer_centre + 1
    return (
        _half_month_label(first_autumn, end=False),
        _half_month_label(last_spring, end=True),
    )


def resolve_heating_season(
    hot_water: Any,
    times: pd.DatetimeIndex | None = None,
    temperatures_c: Any = None,
    timezone: str = "Europe/Vienna",
) -> tuple[tuple[str, str], str]:
    """(Heizperiode, Quelle 'user' | 'auto' | 'default')."""

    start = _get(hot_water, "heating_season_from", None)
    stop = _get(hot_water, "heating_season_to", None)
    if start and stop:
        return (str(start), str(stop)), "user"
    if temperatures_c is not None and times is not None:
        return suggest_heating_season(times, temperatures_c, timezone), "auto"
    return HEATING_SEASON_FALLBACK, "default"
HOT_WATER_FUEL_LABELS = {
    "pellets": ("kg", "kg Pellets", "Pellets"),
    "woodchips": ("srm", "srm Hackschnitzel", "Hackschnitzel"),
    "logwood": ("rm", "rm Scheitholz", "Scheitholz"),
    "oil": ("l", "l Öl", "Öl"),
    "gas": ("kWh", "kWh Gas", "Gas"),
    "district": ("kWh", "kWh Fernwärme", "Fernwärme"),
    "electric": ("kWh", "kWh Strom", "Strom (Boiler)"),
}

# Monatsfaktoren der optionalen Verbraucher.  Die Werte sind Annahmen und
# werden im Formular als "Annahme – bitte anpassen" gekennzeichnet.  Die
# Faktoren werden auf die Jahressumme normiert; der Monatsanteil bleibt damit
# exakt erhalten.
OTHER_LOAD_MONTH_FACTORS: dict[str, tuple[float, ...]] = {
    # Poolpumpe: Filterlaufzeit vor allem in der Badesaison.
    "pool": (0.15, 0.2, 0.4, 0.8, 1.2, 1.8, 2.2, 2.1, 1.3, 0.6, 0.2, 0.1),
    # Pool-Wärmepumpe: nur Mai–September, Peak Juli/August.
    "pool_heat_pump": (0.0, 0.0, 0.0, 0.0, 0.8, 1.6, 2.0, 1.8, 0.8, 0.0, 0.0, 0.0),
    # Warmwasser-Wärmepumpe (als Verbraucher): ganzjährig, leicht winterlastig.
    "hot_water_heat_pump": (1.2, 1.15, 1.1, 1.0, 0.9, 0.85, 0.85, 0.9, 1.0, 1.1, 1.15, 1.2),
    "heizstab": (2.3, 2.1, 1.7, 1.0, 0.4, 0.1, 0.0, 0.0, 0.2, 0.8, 1.6, 2.2),
    "ac": (0.0, 0.0, 0.0, 0.2, 0.7, 1.6, 2.4, 2.2, 0.9, 0.2, 0.0, 0.0),
    "sauna": (1.5, 1.4, 1.2, 1.0, 0.8, 0.6, 0.5, 0.6, 0.8, 1.1, 1.4, 1.6),
    # Solarium: November–Februar höher, im Hochsommer am niedrigsten.
    "solarium": (1.45, 1.35, 1.15, 0.95, 0.8, 0.7, 0.65, 0.7, 0.85, 1.05, 1.35, 1.5),
}



def hourly_year_index(year: int = DEFAULT_YEAR, timezone: str = "Europe/Vienna") -> pd.DatetimeIndex:
    """Return 8760 local hourly timestamps for a non-leap planning year."""

    start = pd.Timestamp(f"{int(year)}-01-01 00:00", tz=timezone)
    index = pd.date_range(start, periods=HOURS_PER_YEAR, freq="h", tz=timezone)
    return index


def _normalise(
    values: np.ndarray | pd.Series,
    annual_kwh: float,
    index: pd.DatetimeIndex | None = None,
) -> pd.Series:
    array = np.asarray(values, dtype=float)
    array = np.where(np.isfinite(array), np.maximum(array, 0.0), 0.0)
    total = float(array.sum())
    target_index = index if index is not None else getattr(values, "index", None)
    if annual_kwh <= 0 or total <= 0:
        return pd.Series(np.zeros(len(array)), index=target_index)
    return pd.Series(array / total * float(annual_kwh), index=target_index)


def _local_parts(times: pd.DatetimeIndex, timezone: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    local = times.tz_convert(timezone) if times.tz is not None else times.tz_localize(timezone)
    return (
        local.hour.to_numpy(dtype=float) + local.minute.to_numpy(dtype=float) / 60.0,
        local.day_of_week.to_numpy(dtype=int),
        local.day_of_year.to_numpy(dtype=int),
    )


def _gauss(hour: np.ndarray, centre: float, width: float) -> np.ndarray:
    return np.exp(-0.5 * ((hour - centre) / max(width, 0.05)) ** 2)


def _window(hour: np.ndarray, start: float, end: float) -> np.ndarray:
    """1 inside a (possibly wrapping) hour window, soft edges at boundaries."""

    start %= 24.0
    end %= 24.0
    if start < end:
        return ((hour >= start) & (hour < end)).astype(float)
    return ((hour >= start) | (hour < end)).astype(float)


def household_profile(
    annual_kwh: float,
    *,
    persons: int = 4,
    building_type: str = "sfh",
    presence_daytime: str = "mixed",
    electric_dhw: bool = False,
    times: pd.DatetimeIndex | None = None,
    timezone: str = "Europe/Vienna",
) -> pd.Series:
    """Synthetic household load in kWh per hour.

    The shape is deliberately simple but reproducible: a base load, a morning
    and an evening peak, a midday component when somebody is at home, a
    weekend uplift and a winter uplift.  ``annual_kwh`` is the *total* annual
    household electricity; an electric hot-water system only changes the
    shape, not the sum.
    """

    times = times if times is not None else hourly_year_index(timezone=timezone)
    hour, weekday, doy = _local_parts(times, timezone)
    persons = max(1, min(12, int(persons or 4)))
    weekend = weekday >= 5
    # Winter factor: +1 around New Year, -1 in July.
    season = 0.82 + 0.18 * np.cos(2.0 * np.pi * (doy - 15.0) / 365.0)
    base = (0.13 + 0.075 * season) * (0.75 + 0.08 * persons)
    morning = _gauss(hour, 7.1, 1.25) * np.where(weekend, 0.42, 0.52)
    midday = _gauss(hour, 13.1, 2.0) * (
        0.30 if presence_daytime == "home" else 0.12 if presence_daytime == "away" else 0.20
    )
    evening = _gauss(hour, 19.3, 1.75) * np.where(weekend, 0.62, 0.78)
    if electric_dhw:
        morning += _gauss(hour, 6.8, 0.9) * 0.30
        evening += _gauss(hour, 20.0, 1.1) * 0.10
    # Small deterministic ripple so the profile is not a smooth periodogram.
    ripple = 1.0 + 0.025 * np.sin(hour * 2.0 * np.pi / 24.0 + persons) + 0.015 * np.sin(
        np.arange(len(times)) * 2.0 * np.pi / 168.0
    )
    shape = (base + morning + midday + evening + 0.035) * season * ripple
    if building_type == "apartment":
        shape *= 0.92
    elif building_type == "mfh":
        shape *= 0.85
    return _normalise(shape, annual_kwh, times)


def ev_annual_kwh(ev: Any) -> float:
    """Annual electricity drawn at home by the electric car(s).

    ``km × kWh/100 km / (1 − charging loss) × home share × count``.
    The charging loss is added on top of the measured driving consumption.
    """

    if not (bool(_get(ev, "present")) or bool(_get(ev, "planned"))):
        return 0.0
    count = max(0, int(_get(ev, "count", 1) or 0))
    km = max(0.0, float(_get(ev, "km_per_year", 12000) or 0))
    consumption = max(0.0, float(_get(ev, "consumption_kwh_per_100km", 18) or 0))
    loss = min(0.95, max(0.0, float(_get(ev, "charging_loss_pct", 10) or 0) / 100.0))
    home_share = min(1.0, max(0.0, float(_get(ev, "home_share", 0.6) or 0)))
    return count * km * consumption / 100.0 / (1.0 - loss) * home_share


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _optional_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _hot_water_fuel_details(hot_water: Any) -> dict[str, Any]:
    """Resolve heating value, price, units and efficiencies of the source.

    The heating value is returned in the *heating* unit (kWh/kg for pellets,
    kWh/srm for wood chips, …).  ``quantity_factor`` converts the user's
    annual quantity into that unit (tonnes -> kg for pellets).
    """

    source = str(_get(hot_water, "source", "none") or "none")
    default_heating_value = {
        "pellets": PELLETS_KWH_PER_KG,
        "woodchips": WOODCHIPS_KWH_PER_SRM,
        "logwood": LOGWOOD_KWH_PER_RM,
        "oil": HEATING_OIL_KWH_PER_L,
        "gas": 1.0,
        "district": 1.0,
        "electric": 1.0,
    }.get(source)
    heating_value: float | None = None
    if default_heating_value is not None:
        heating_value = default_heating_value
        raw_override = _get(hot_water, "heating_value_override", None)
        if raw_override not in (None, "") and source in (
            "pellets",
            "woodchips",
            "logwood",
            "oil",
        ):
            try:
                heating_value = max(0.01, float(raw_override))
            except (TypeError, ValueError):
                heating_value = default_heating_value

    def _price(value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return None

    fuel_price: float | None = None
    if source == "pellets":
        price_per_t = _price(_get(hot_water, "pellets_price_eur_t", None))
        fuel_price = None if price_per_t is None else price_per_t / 1000.0
    elif source == "woodchips":
        fuel_price = _price(_get(hot_water, "woodchips_price_eur_srm", None))
    elif source == "logwood":
        fuel_price = _price(_get(hot_water, "logwood_price_eur_rm", None))
    elif source == "oil":
        fuel_price = _price(_get(hot_water, "oil_price_eur_l", None))
    elif source == "gas":
        fuel_price = _price(_get(hot_water, "gas_price_eur_kwh", None))
    elif source == "district":
        fuel_price = _price(_get(hot_water, "district_price_eur_kwh", None))
    elif source == "electric":
        price_ct = _price(_get(hot_water, "electricity_price_ct_kwh", None))
        fuel_price = None if price_ct is None else price_ct / 100.0

    fuel_unit, fuel_unit_label, fuel_label = HOT_WATER_FUEL_LABELS.get(
        source, ("kWh", "kWh", "kein Brennstoff")
    )
    quantity_unit, quantity_unit_label, quantity_factor = FUEL_QUANTITY_LABELS.get(
        source, ("kWh", "kWh", 1.0)
    )

    raw_efficiency = _get(hot_water, "boiler_efficiency", None)
    try:
        summer_efficiency = (
            float(raw_efficiency) if raw_efficiency not in (None, "") else None
        )
    except (TypeError, ValueError):
        summer_efficiency = None
    if summer_efficiency is None:
        if source in BOILER_EFFICIENCY_DEFAULTS:
            summer_efficiency = BOILER_EFFICIENCY_DEFAULTS[source]
        else:
            summer_efficiency = 1.0 if source in ("district", "electric") else 0.65
    summer_efficiency = min(1.0, max(0.2, summer_efficiency))

    raw_annual = _optional_float(_get(hot_water, "annual_efficiency", None))
    annual_efficiency = (
        float(raw_annual)
        if raw_annual not in (None, "")
        else ANNUAL_EFFICIENCY_DEFAULTS.get(source, 1.0)
    )
    annual_efficiency = min(1.0, max(0.3, annual_efficiency))

    per_person = max(0.0, float(_get(hot_water, "demand_kwh_per_person_day", 2.0) or 0.0))
    return {
        "source": source,
        "heating_value": heating_value,
        "heating_value_per_quantity": (
            None if heating_value is None else heating_value * quantity_factor
        ),
        "fuel_price": fuel_price,
        "price_per_quantity": (
            None if fuel_price is None else fuel_price * quantity_factor
        ),
        "fuel_unit": fuel_unit,
        "fuel_unit_label": fuel_unit_label,
        "fuel_label": fuel_label,
        "quantity_unit": quantity_unit,
        "quantity_unit_label": quantity_unit_label,
        "quantity_factor": quantity_factor,
        "summer_efficiency": summer_efficiency,
        "summer_efficiency_user": raw_efficiency not in (None, ""),
        "annual_efficiency": annual_efficiency,
        "per_person": per_person,
    }


@dataclass
class FuelHeat:
    """Useful heat from the fuel quantity entered by the user.

    ``dhw_kwh`` is the hot-water demand derived from the summer consumption
    (or the previous persons estimate).  ``heating_kwh`` is the part of the
    useful heat that remains for space heating.  All values are annual.
    """

    active: bool = False
    source: str = "none"
    annual_quantity: float | None = None
    summer_quantity: float | None = None
    heating_value_kwh_per_unit: float | None = None
    annual_efficiency: float = 1.0
    fuel_energy_kwh: float = 0.0
    useful_heat_kwh: float = 0.0
    dhw_kwh: float = 0.0
    heating_kwh: float = 0.0
    unit: str = "kWh"
    unit_label: str = "kWh"
    price_eur_per_unit: float | None = None
    annual_cost_eur: float = 0.0
    heating_fuel_units: float = 0.0
    heating_cost_eur: float = 0.0
    demand_source: str = "persons"
    summer_fuel_dhw_units: float | None = None
    summer_fuel_dhw_kwh: float = 0.0
    solar_summer_kwh: float = 0.0
    plausibility_warning: str = ""
    heating_includes_hot_water: bool = True
    heating_season_from: str = HEATING_SEASON_FALLBACK[0]
    heating_season_to: str = HEATING_SEASON_FALLBACK[1]
    heating_season_source: str = "default"
    non_heating_days: int = 0
    # Wirkungsgrad, mit dem der Kessel außerhalb der Heizperiode real arbeitet
    # (aus Sommerverbrauch und Warmwasserbedarf), sonst der Standard.
    effective_summer_efficiency: float = 0.0
    implied_summer_efficiency: float | None = None
    persons_dhw_kwh: float = 0.0

    @property
    def dhw_share_of_useful(self) -> float:
        if not self.heating_includes_hot_water or self.useful_heat_kwh <= 0:
            return 0.0
        return self.dhw_kwh / self.useful_heat_kwh


def fuel_heat_summary(
    hot_water: Any,
    persons: int = 4,
    *,
    per_person_kwh_day: float | None = None,
    solar_thermal_summer_kwh: float | None = None,
    heating_season: tuple[str, str] | None = None,
    heating_season_source: str = "default",
) -> FuelHeat:
    """Annual fuel energy, useful heat, hot water and space heating.

    Fuel energy = quantity × heating value; useful heat = fuel energy × annual
    utilisation rate.  If the boiler also provides hot water and a summer
    quantity is known, the daily hot-water heat is derived from the summer
    fuel (May/September count at 50 %, June–August fully).  Otherwise the
    previous persons estimate is kept.

    With thermal solar collectors the measured summer fuel consumption is
    already reduced by the solar share.  ``solar_thermal_summer_kwh`` is the
    simulated solar yield May–September and is added back before deriving the
    hot-water demand, so the collector output is not counted twice.  The value
    is an annualisation of the summer measurement, exactly like the fuel path.
    """

    details = _hot_water_fuel_details(hot_water)
    source = details["source"]
    if source not in FUEL_QUANTITY_LABELS or source in ("none", "heat_pump"):
        return FuelHeat()

    try:
        people = int(persons or 4)
    except (TypeError, ValueError):
        people = 4
    people = max(1, min(12, people))
    per_person = (
        max(0.0, float(per_person_kwh_day))
        if per_person_kwh_day is not None
        else details["per_person"]
    )

    annual_quantity = _optional_float(_get(hot_water, "annual_fuel_quantity", None))
    summer_quantity = _optional_float(_get(hot_water, "summer_fuel_quantity", None))
    annual_quantity = None if annual_quantity is None else max(0.0, annual_quantity)
    summer_quantity = None if summer_quantity is None else max(0.0, summer_quantity)
    includes = bool(_get(hot_water, "heating_includes_hot_water", True))

    heating_value = details["heating_value_per_quantity"]
    annual_efficiency = details["annual_efficiency"]
    fuel_energy = (
        annual_quantity * heating_value
        if annual_quantity is not None and heating_value is not None
        else 0.0
    )
    useful_heat = fuel_energy * annual_efficiency
    active = bool(annual_quantity is not None and annual_quantity > 0 and heating_value)

    persons_dhw = people * per_person * 365.0
    # Warmwasser-Wärme kommt immer aus Personen × kWh/Tag.  Der Sommer-
    # verbrauch des Kessels enthält Bereitschaftsverluste und – in den
    # Randmonaten – Heizen; er ist darum kein Maß für die Warmwasser-Wärme,
    # sondern für das, was der Kessel außerhalb der Heizperiode verbrennt.
    dhw = persons_dhw
    demand_source = "persons"
    summer_dhw_units: float | None = None
    summer_dhw_kwh = 0.0
    solar_summer = max(0.0, float(solar_thermal_summer_kwh or 0.0))
    season = tuple(heating_season or HEATING_SEASON_FALLBACK)
    season_mask = heating_season_mask_doy(season)  # type: ignore[arg-type]
    non_heating = ~season_mask
    non_heating_days = int(non_heating.sum())
    effective_eff = float(details["summer_efficiency"])
    implied_eff: float | None = None
    summer_warning = ""
    if (
        includes
        and summer_quantity is not None
        and summer_quantity > 0
        and heating_value is not None
    ):
        period = str(_get(hot_water, "summer_fuel_period", "may_sep") or "may_sep")
        if period == "outside_heating":
            period_mask = non_heating
        else:  # Mai–September
            days = np.arange(1, 366)
            period_mask = (days >= 121) & (days <= 273)
        period_days = int(period_mask.sum())
        quiet_days = int((period_mask & non_heating).sum())
        if quiet_days > 0 and period_days > 0:
            # Heiztage im angegebenen Zeitraum verbrauchen mehr als reine
            # Warmwassertage; tageweise anteilig ist die vorsichtige Annahme.
            summer_dhw_units = summer_quantity * quiet_days / period_days
            summer_dhw_kwh = summer_dhw_units * heating_value
            daily_fuel_kwh = summer_dhw_kwh / quiet_days
            solar_daily = solar_summer / SUMMER_PERIOD_DAYS
            boiler_daily_heat = max(0.0, people * per_person - solar_daily)
            if daily_fuel_kwh > 0:
                implied_eff = boiler_daily_heat / daily_fuel_kwh
                if not details.get("summer_efficiency_user"):
                    # Untergrenze 30 %: unsichere Angaben (z. B. eine Liefermenge
                    # statt des Verbrauchs) sollen die Ersparnis nicht aufblähen.
                    effective_eff = min(0.9, max(0.30, implied_eff))
            demand_source = "persons_summer_fuel"
            if implied_eff is not None and implied_eff < 0.3:
                summer_warning = (
                    "Außerhalb der Heizperiode verbraucht der Kessel sehr viel "
                    f"für das Warmwasser (nur ca. {implied_eff * 100:.0f} % kommen als "
                    "Warmwasser an). Entweder wird in dieser Zeit noch geheizt "
                    "(Heizperiode prüfen) oder der Kessel hat hohe Bereitschafts"
                    "verluste – dann bringt Warmwasser aus PV im Sommer besonders viel. "
                    "Hast du eine Liefer- oder Nachfüllmenge eingetragen? Die sagt nichts "
                    "über den Verbrauch in diesem Zeitraum – dann das Feld besser leer lassen."
                )

    heating = useful_heat - dhw if includes else useful_heat
    heating = max(0.0, heating)

    warning = ""
    if active and useful_heat > 0 and includes and dhw > 0:
        share = dhw / useful_heat
        if share < 0.10 or share > 0.25:
            warning = (
                f"Bitte Angaben prüfen: Der Warmwasser-Anteil liegt bei "
                f"{share * 100:.0f} % der Nutzwärme (typisch sind 10–25 %). "
                "Stimmen Jahresverbrauch, Sommerverbrauch und Kesselwirkungsgrad?"
            )

    if summer_warning:
        warning = (warning + " " + summer_warning).strip() if warning else summer_warning

    price = details["price_per_quantity"]
    annual_cost = (
        annual_quantity * price
        if annual_quantity is not None and price is not None
        else 0.0
    )
    heating_fuel_units = (
        heating / max(1e-9, annual_efficiency) / heating_value
        if heating_value not in (None, 0)
        else 0.0
    )
    heating_cost = heating_fuel_units * (price or 0.0)

    return FuelHeat(
        active=active,
        source=source,
        annual_quantity=annual_quantity,
        summer_quantity=summer_quantity,
        heating_value_kwh_per_unit=heating_value,
        annual_efficiency=annual_efficiency,
        fuel_energy_kwh=fuel_energy,
        useful_heat_kwh=useful_heat,
        dhw_kwh=dhw,
        heating_kwh=heating,
        unit=details["quantity_unit"],
        unit_label=details["quantity_unit_label"],
        price_eur_per_unit=price,
        annual_cost_eur=annual_cost,
        heating_fuel_units=heating_fuel_units,
        heating_cost_eur=heating_cost,
        demand_source=demand_source,
        summer_fuel_dhw_units=summer_dhw_units,
        summer_fuel_dhw_kwh=summer_dhw_kwh,
        solar_summer_kwh=solar_summer,
        plausibility_warning=warning,
        heating_includes_hot_water=includes,
        heating_season_from=str(season[0]),
        heating_season_to=str(season[1]),
        heating_season_source=heating_season_source,
        non_heating_days=non_heating_days,
        effective_summer_efficiency=effective_eff,
        implied_summer_efficiency=implied_eff,
        persons_dhw_kwh=persons_dhw,
    )


@dataclass
class HotWaterProfile:
    """Thermal hot-water demand and the storage/device parameters.

    ``demand_kwh`` is *useful heat at the tap*.  Storage losses are handled by
    the dispatch, not added here; that keeps the energy balance testable:
    ``demand = solar thermal share + PV share + existing producer``.
    """

    demand_kwh: pd.Series
    annual_demand_kwh: float
    persons: int
    source: str
    device: str
    tank_kwh: float
    storage_loss_kwh_day: float
    electric_kw: float
    cop: float
    priority: str
    boiler_efficiency: float
    investment_eur: float | None
    # Fuel conversion for the saved-fuel display.  ``None`` means "use the
    # country default" (prices) or "not a fuel unit" (heating value).
    heating_value_kwh_per_unit: float | None = None
    fuel_price_eur_per_unit: float | None = None
    fuel_unit: str = "kWh"
    fuel_unit_label: str = "kWh"
    fuel_label: str = "kein Brennstoff"

    # Fuel quantity from the delivery note and the resulting heat balance.
    annual_fuel_quantity: float | None = None
    summer_fuel_quantity: float | None = None
    quantity_unit: str = "kWh"
    quantity_unit_label: str = "kWh"
    annual_efficiency: float = 1.0
    fuel_annual_kwh: float = 0.0
    useful_heat_kwh: float = 0.0
    heating_demand_kwh: float = 0.0
    dhw_demand_source: str = "persons"
    summer_fuel_dhw_units: float | None = None
    summer_fuel_dhw_kwh: float = 0.0
    solar_summer_kwh: float = 0.0
    plausibility_warning: str = ""
    heating_includes_hot_water: bool = True
    heating_season_from: str = HEATING_SEASON_FALLBACK[0]
    heating_season_to: str = HEATING_SEASON_FALLBACK[1]
    heating_season_source: str = "default"
    implied_summer_efficiency: float | None = None
    persons_dhw_kwh: float = 0.0
    # Wirkungsgrad, mit dem Warmwasser in der Heizperiode ersetzt wird (dort
    # läuft der Kessel ohnehin – Jahresnutzungsgrad statt Sommer-Teillast).
    heating_season_efficiency: float = 1.0

    # Optional thermal solar collectors that charge the same hot-water tank.
    solar_thermal_enabled: bool = False
    solar_area_m2: float = 0.0
    solar_tilt_deg: float | None = None
    solar_azimuth_deg: float | None = None

    # Pufferspeicher mit Frischwassermodul / Wärmetauscher.  For the previous
    # boiler these stay at their defaults, so old results do not change.
    storage_kind: str = "boiler"
    buffer_mode: bool = False
    buffer_volume_l: float = 0.0
    # DHW-usable band (min→max temperature) and the additional heating band
    # (return→min temperature), both already reduced by the 70 % mixing share.
    ww_tank_kwh: float = 0.0
    buffer_ww_capacity_kwh: float = 0.0
    buffer_heating_capacity_kwh: float = 0.0
    buffer_loss_kwh_day: float = 0.0
    buffer_heating_enabled: bool = False
    buffer_heating_series_kwh: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    buffer_heating_annual_kwh: float = 0.0
    heating_efficiency: float = 1.0
    buffer_warning: str = ""

    @property
    def dhw_share_of_useful(self) -> float:
        if not self.heating_includes_hot_water or self.useful_heat_kwh <= 0:
            return 0.0
        return self.annual_demand_kwh / self.useful_heat_kwh

    @property
    def active(self) -> bool:
        return self.annual_demand_kwh > 0 or self.device != "none" or self.solar_thermal_enabled


# Pufferspeicher: Annahmen, die im Formular als Fachwerte sichtbar sind.
# 70 % der rechnerischen Kapazität sind wegen Durchmischung/Schichtung nutzbar.
BUFFER_USABLE_SHARE = 0.70
# Standby-Verlust bei ~60 °C: 0,5 kWh/Tag je 100 l (Annahme, überschreibbar).
BUFFER_LOSS_KWH_DAY_PER_100L = 0.5
# Heizgrenze für das aus dem Brennstoffverbrauch abgeleitete Heizwärmeprofil.
BUFFER_HEATING_LIMIT_C = 15.0


def heating_degree_profile(
    annual_kwh: float,
    temperatures_c: pd.Series | np.ndarray,
    *,
    times: pd.DatetimeIndex | None = None,
    heating_limit_c: float = BUFFER_HEATING_LIMIT_C,
) -> pd.Series:
    """Hourly space-heating demand from annual useful heat and degree hours.

    The shape follows the heating-degree hours of the weather data, exactly
    like the heat-pump heating profile.  It is only used for the buffer
    ("PV-Überschuss auch zum Heizen") and never changes the boiler results.
    """

    if times is None:
        times = (
            temperatures_c.index
            if isinstance(temperatures_c, pd.Series)
            else hourly_year_index()
        )
    temps = pd.Series(np.asarray(temperatures_c, dtype=float), index=times).interpolate(
        limit_direction="both"
    ).fillna(10.0)
    annual = max(0.0, float(annual_kwh or 0.0))
    hdd = np.maximum(0.0, float(heating_limit_c) - temps.to_numpy(dtype=float))
    if annual <= 0:
        return pd.Series(np.zeros(len(times)), index=times)
    if float(hdd.sum()) > 0:
        values = annual * hdd / float(hdd.sum())
    else:
        # Mild year without heating-degree hours: keep a winter-only shape.
        local = times.tz_convert("Europe/Vienna") if times.tz is not None else times.tz_localize("Europe/Vienna")
        winter = np.isin(local.month.to_numpy(), [11, 12, 1, 2, 3]).astype(float)
        values = annual * winter / max(float(winter.sum()), 1e-9)
    return pd.Series(values, index=times)


def hot_water_demand_profile(
    hot_water: Any,
    persons: int = 4,
    *,
    times: pd.DatetimeIndex | None = None,
    timezone: str = "Europe/Vienna",
    solar_thermal_summer_kwh: float | None = None,
    temperatures_c: pd.Series | np.ndarray | None = None,
    heat_pump_active: bool = False,
) -> HotWaterProfile:
    """Thermal domestic-hot-water profile (useful heat, not electricity).

    Default shape: 60 % in the morning (06–10), 30 % in the evening (17–22)
    and 10 % spread over the day.  The annual sum is exactly
    ``persons × kWh/person/day × 365``.

    A heat pump that already supplies hot water is part of the heat-pump load
    in :func:`build_load_profile`; this function then returns an empty profile
    to avoid double counting.  An optional thermal solar system charges the
    same tank; its summer yield is passed to the fuel derivation so that a
    measured summer fuel consumption is not understated.
    """

    times = times if times is not None else hourly_year_index(timezone=timezone)
    zero = pd.Series(np.zeros(len(times)), index=times)
    source = str(_get(hot_water, "source", "none") or "none")
    device = str(_get(hot_water, "device", "none") or "none")
    persons_override = _get(hot_water, "persons", None)
    try:
        people = int(persons_override) if persons_override not in (None, "") else int(persons or 4)
    except (TypeError, ValueError):
        people = int(persons or 4)
    people = max(1, min(12, people))

    details = _hot_water_fuel_details(hot_water)
    season, season_source = resolve_heating_season(
        hot_water, times, temperatures_c, timezone
    )
    fuel = fuel_heat_summary(
        hot_water,
        people,
        solar_thermal_summer_kwh=solar_thermal_summer_kwh,
        heating_season=season,
        heating_season_source=season_source,
    )
    priority = str(_get(hot_water, "priority", "battery_first") or "battery_first")
    solar_enabled = bool(_get(hot_water, "solar_thermal_enabled", False))
    solar_area = max(0.0, float(_get(hot_water, "solar_thermal_area_m2", 6.0) or 0.0))
    solar_tilt = _optional_float(_get(hot_water, "solar_thermal_tilt_deg", None))
    solar_azimuth = _optional_float(_get(hot_water, "solar_thermal_azimuth_deg", None))
    storage_kind = str(_get(hot_water, "storage_kind", "boiler") or "boiler")
    if storage_kind not in ("boiler", "buffer", "combi"):
        storage_kind = "boiler"
    # A hot-water heat pump brings its own tank in practice; the buffer is then
    # not simulated (see the warning below) and the previous boiler logic runs.
    buffer_kind = storage_kind in ("buffer", "combi")
    buffer_mode = buffer_kind and source != "heat_pump" and device != "heat_pump"
    buffer_warning = ""
    if buffer_kind and device == "heat_pump" and source != "heat_pump":
        buffer_warning = (
            "Eine Warmwasser-Wärmepumpe hat meist einen eigenen Speicher und lädt "
            "keinen Pufferspeicher – gerechnet wird deshalb mit einem eigenen "
            "Warmwasserspeicher (bisherige Logik)."
        )
    buffer_volume = max(0.0, float(_get(hot_water, "buffer_liters", 1_000.0) or 0.0))
    if buffer_mode:
        buffer_min_temp = max(0.0, float(_get(hot_water, "buffer_min_temp_c", 55.0) or 55.0))
        buffer_max_temp = max(
            buffer_min_temp, float(_get(hot_water, "buffer_max_temp_c", 85.0) or 85.0)
        )
        buffer_return_temp = max(
            0.0, min(buffer_min_temp, float(_get(hot_water, "buffer_return_temp_c", 35.0) or 35.0))
        )
        ww_capacity = (
            buffer_volume
            * 1.163
            * max(0.0, buffer_max_temp - buffer_min_temp)
            / 1000.0
            * BUFFER_USABLE_SHARE
        )
        # "Auch zum Heizen" only makes sense when a heating demand is known and
        # no heat pump is already modelled as the heating source.
        heating_enabled = bool(
            _get(hot_water, "buffer_use_for_heating", True)
        ) and fuel.heating_kwh > 0 and temperatures_c is not None and not heat_pump_active
        heating_capacity = (
            buffer_volume
            * 1.163
            * max(0.0, buffer_min_temp - buffer_return_temp)
            / 1000.0
            * BUFFER_USABLE_SHARE
            if heating_enabled
            else 0.0
        )
        raw_loss = _get(hot_water, "buffer_loss_kwh_day", None)
        if raw_loss in (None, ""):
            loss_day = BUFFER_LOSS_KWH_DAY_PER_100L * buffer_volume / 100.0
        else:
            loss_day = max(0.0, float(raw_loss))
        heating_series = (
            heating_degree_profile(
                fuel.heating_kwh,
                temperatures_c,
                times=times,
            )
            if heating_enabled
            else pd.Series(np.zeros(len(times)), index=times)
        )
        heating_efficiency = max(0.3, min(1.0, float(details["annual_efficiency"])))
    else:
        ww_capacity = 0.0
        heating_capacity = 0.0
        loss_day = 0.0
        heating_enabled = False
        heating_series = pd.Series(np.zeros(len(times)), index=times)
        heating_efficiency = 1.0
    common = {
        "persons": people,
        "source": source,
        "device": device,
        "priority": priority,
        "boiler_efficiency": fuel.effective_summer_efficiency or details["summer_efficiency"],
        "heating_season_from": fuel.heating_season_from,
        "heating_season_to": fuel.heating_season_to,
        "heating_season_source": fuel.heating_season_source,
        "implied_summer_efficiency": fuel.implied_summer_efficiency,
        "persons_dhw_kwh": fuel.persons_dhw_kwh,
        "heating_season_efficiency": details["annual_efficiency"],
        "heating_value_kwh_per_unit": details["heating_value"],
        "fuel_price_eur_per_unit": details["fuel_price"],
        "fuel_unit": details["fuel_unit"],
        "fuel_unit_label": details["fuel_unit_label"],
        "fuel_label": details["fuel_label"],
        "annual_fuel_quantity": fuel.annual_quantity,
        "summer_fuel_quantity": fuel.summer_quantity,
        "quantity_unit": details["quantity_unit"],
        "quantity_unit_label": details["quantity_unit_label"],
        "annual_efficiency": details["annual_efficiency"],
        "fuel_annual_kwh": fuel.fuel_energy_kwh,
        "useful_heat_kwh": fuel.useful_heat_kwh,
        "heating_demand_kwh": fuel.heating_kwh,
        "dhw_demand_source": fuel.demand_source,
        "summer_fuel_dhw_units": fuel.summer_fuel_dhw_units,
        "summer_fuel_dhw_kwh": fuel.summer_fuel_dhw_kwh,
        "solar_summer_kwh": fuel.solar_summer_kwh,
        "plausibility_warning": fuel.plausibility_warning,
        "heating_includes_hot_water": fuel.heating_includes_hot_water,
        "solar_thermal_enabled": solar_enabled,
        "solar_area_m2": solar_area,
        "solar_tilt_deg": solar_tilt,
        "solar_azimuth_deg": solar_azimuth,
        "storage_kind": storage_kind,
        "buffer_warning": buffer_warning,
    }

    if source == "heat_pump":
        # Already included in the heat-pump electricity and hot-water profile.
        # A separate thermal collector simulation would double count here.
        common["solar_thermal_enabled"] = False
        common["solar_area_m2"] = 0.0
        common["solar_tilt_deg"] = None
        common["solar_azimuth_deg"] = None
        common["solar_summer_kwh"] = 0.0
        return HotWaterProfile(
            demand_kwh=zero,
            annual_demand_kwh=0.0,
            tank_kwh=0.0,
            storage_loss_kwh_day=0.0,
            electric_kw=0.0,
            cop=1.0,
            investment_eur=None,
            **common,
        )

    per_person = max(0.0, float(_get(hot_water, "demand_kwh_per_person_day", 2.0) or 0.0))
    annual = fuel.dhw_kwh if fuel.dhw_kwh > 0 else people * per_person * 365.0
    if source == "none" and device == "none" and not solar_enabled:
        annual = 0.0
    if annual <= 0 and device == "none" and not solar_enabled:
        return HotWaterProfile(
            demand_kwh=zero,
            annual_demand_kwh=0.0,
            tank_kwh=0.0,
            storage_loss_kwh_day=0.0,
            electric_kw=0.0,
            cop=1.0,
            investment_eur=None,
            **common,
        )

    hour, _weekday, _doy = _local_parts(times, timezone)
    shape = (
        0.60 * _window(hour, 6.0, 10.0)
        + 0.30 * _window(hour, 17.0, 22.0)
        + 0.10 * np.ones(len(times))
    )
    demand = _normalise(shape, annual, times)
    if buffer_mode:
        tank_kwh = ww_capacity + heating_capacity
        ww_tank_kwh = ww_capacity
        buffer_volume_l = buffer_volume
        buffer_heating_series = heating_series
        buffer_heating_annual = float(fuel.heating_kwh) if heating_enabled else 0.0
    else:
        liters = max(0.0, float(_get(hot_water, "storage_liters", 300.0) or 0.0))
        delta_t = max(0.0, float(_get(hot_water, "usable_delta_t_k", 45.0) or 0.0))
        tank_kwh = liters * 1.163 * delta_t / 1000.0
        ww_tank_kwh = tank_kwh
        buffer_volume_l = 0.0
        buffer_heating_series = pd.Series(np.zeros(len(times)), index=times)
        buffer_heating_annual = 0.0
        loss_day = max(0.0, float(_get(hot_water, "storage_loss_kwh_day", 1.5) or 0.0))

    if device == "heating_rod":
        electric_kw = max(0.0, float(_get(hot_water, "heating_rod_kw", 3.0) or 0.0))
        cop = 1.0
    elif device == "heat_pump":
        electric_kw = max(0.0, float(_get(hot_water, "heat_pump_kw", 0.5) or 0.0))
        cop = max(1.0, float(_get(hot_water, "heat_pump_cop", 3.0) or 3.0))
    else:
        electric_kw = 0.0
        cop = 1.0

    investment = _get(hot_water, "investment_eur", None)
    try:
        investment_value = None if investment in (None, "") else max(0.0, float(investment))
    except (TypeError, ValueError):
        investment_value = None

    return HotWaterProfile(
        demand_kwh=demand,
        annual_demand_kwh=float(annual),
        tank_kwh=tank_kwh,
        storage_loss_kwh_day=loss_day,
        electric_kw=electric_kw,
        cop=cop,
        investment_eur=investment_value,
        buffer_mode=buffer_mode,
        buffer_volume_l=buffer_volume_l,
        ww_tank_kwh=ww_tank_kwh,
        buffer_ww_capacity_kwh=ww_capacity if buffer_mode else 0.0,
        buffer_heating_capacity_kwh=heating_capacity if buffer_mode else 0.0,
        buffer_loss_kwh_day=loss_day if buffer_mode else 0.0,
        buffer_heating_enabled=bool(buffer_mode and heating_enabled),
        buffer_heating_series_kwh=buffer_heating_series,
        buffer_heating_annual_kwh=buffer_heating_annual,
        heating_efficiency=heating_efficiency,
        **common,
    )


def ev_profile(
    ev: Any,
    *,
    presence_daytime: str = "mixed",
    times: pd.DatetimeIndex | None = None,
    timezone: str = "Europe/Vienna",
) -> pd.Series:
    """Synthetic home-charging profile with the correct annual energy.

    The car is at home on ``home_days_per_week`` days (Monday first).  The
    daily home energy is spread over the chosen charging window.  This keeps
    the annual sum exact, which is more important for the energy balance than
    modelling a single 11 kW peak imperfectly.
    """

    times = times if times is not None else hourly_year_index(timezone=timezone)
    total = ev_annual_kwh(ev)
    if total <= 0:
        return pd.Series(np.zeros(len(times)), index=times)
    hour, weekday, _doy = _local_parts(times, timezone)
    home_days = max(0, min(7, int(_get(ev, "home_days_per_week", 5) or 0)))
    if home_days <= 0:
        return pd.Series(np.zeros(len(times)), index=times)
    home_mask = weekday < home_days
    days_with_home = len(np.unique(times.tz_convert(timezone).normalize()[home_mask]))
    if days_with_home <= 0:
        return pd.Series(np.zeros(len(times)), index=times)
    daily_energy = total / days_with_home

    strategy = str(_get(ev, "strategy", "mixed") or "mixed")
    if strategy == "night":
        windows = [(22.0, 6.0, 1.0)]
    elif strategy == "immediate":
        from_hour = _clock_hour(_get(ev, "plugged_from", "17:00"), 17.0)
        windows = [(from_hour, from_hour + 4.0, 1.0)]
    elif strategy == "pv":
        if presence_daytime in ("home", "mixed"):
            windows = [(10.0, 16.0, 1.0)]
        else:
            windows = [(17.0, 22.0, 1.0)]
    else:  # mixed
        if presence_daytime == "away":
            windows = [(17.0, 23.0, 1.0)]
        else:
            windows = [(10.0, 15.5, 0.4), (17.0, 22.0, 0.6)]

    weight = np.zeros(len(times), dtype=float)
    for start, end, share in windows:
        weight += _window(hour, start, end) * share
    # Only home days and only the daily energy, not the full annual sum.
    weight = np.where(home_mask, weight, 0.0)
    daily_total = float(weight.sum())
    if daily_total <= 0:
        return pd.Series(np.zeros(len(times)), index=times)
    # Re-normalise per home-day window so each home day gets `daily_energy`.
    values = weight / daily_total * total
    return pd.Series(values, index=times)


def _clock_hour(value: Any, fallback: float) -> float:
    try:
        text = str(value or "").strip()
        hour, minute = text.split(":")[:2]
        return float(hour) + float(minute) / 60.0
    except (TypeError, ValueError):
        return fallback


@dataclass
class HeatPumpProfile:
    electric_kwh: pd.Series
    heat_kwh: pd.Series
    dhw_kwh: pd.Series
    cop: pd.Series
    jaz: float
    heizstab_kwh: pd.Series
    delivered_heat_kwh: float
    annual_electric_kwh: float
    heating_limit_c: float
    annual_heat_demand_kwh: float = 0.0
    annual_dhw_demand_kwh: float = 0.0


def heat_pump_profile(
    heat_pump: Any,
    temperatures_c: pd.Series | np.ndarray,
    *,
    times: pd.DatetimeIndex | None = None,
    timezone: str = "Europe/Vienna",
    heating_demand_kwh: float | None = None,
    dhw_demand_kwh: float | None = None,
) -> HeatPumpProfile:
    """Temperature-dependent heat-pump electricity, calibrated to the JAZ.

    ``heating_demand_kwh``/``dhw_demand_kwh`` optionally replace the estimate
    from floor area and building age (used when the heat demand is taken from
    the entered fuel consumption).  Both are annual useful heat.
    """

    if not (bool(_get(heat_pump, "present")) or bool(_get(heat_pump, "planned"))):
        zero = pd.Series(np.zeros(len(temperatures_c)), index=getattr(temperatures_c, "index", None))
        return HeatPumpProfile(zero, zero, zero, zero, 0.0, zero, 0.0, 0.0, 15.0)

    times = times if times is not None else (
        temperatures_c.index if isinstance(temperatures_c, pd.Series) else hourly_year_index(timezone=timezone)
    )
    temps = pd.Series(np.asarray(temperatures_c, dtype=float), index=times).interpolate(
        limit_direction="both"
    ).fillna(10.0)
    area = max(1.0, float(_get(heat_pump, "heated_area_m2", 140) or 0))
    hwb = max(0.0, float(_get(heat_pump, "hwb_kwh_m2a", 80) or 0))
    dhw_share = min(0.5, max(0.0, float(_get(heat_pump, "dhw_share", 0.2) or 0)))
    dhw_included = bool(_get(heat_pump, "dhw_included", True))
    if heating_demand_kwh is not None:
        # Annual useful heat from the entered fuel consumption.  The DHW part
        # is passed separately so it is not counted twice.
        annual_heat = max(0.0, float(heating_demand_kwh))
        annual_dhw = max(0.0, float(dhw_demand_kwh or 0.0))
    else:
        annual_heat = area * hwb
        annual_dhw = annual_heat * dhw_share if dhw_included else 0.0
    heating_limit = float(_get(heat_pump, "heat_limit_temp_c", 15) or 15)

    hdd = np.maximum(0.0, heating_limit - temps.to_numpy(dtype=float))
    if float(hdd.sum()) > 0:
        heat_values = annual_heat * hdd / float(hdd.sum())
    else:
        # Mild year / no heating-degree hours: keep a small winter-only shape.
        hour = times.tz_convert(timezone).hour.to_numpy(dtype=float)
        winter = np.isin(times.tz_convert(timezone).month.to_numpy(), [11, 12, 1, 2, 3]).astype(float)
        shape = winter * (0.5 + 0.5 * _gauss(hour, 6.0, 3.0))
        heat_values = annual_heat * shape / max(shape.sum(), 1e-9)
    q_heat = pd.Series(heat_values, index=times)

    hour = times.tz_convert(timezone).hour.to_numpy(dtype=float) + (
        times.tz_convert(timezone).minute.to_numpy(dtype=float) / 60.0
    )
    dhw_weight = (
        0.60 * _window(hour, 6.0, 10.0)
        + 0.30 * _window(hour, 17.0, 22.0)
        + 0.10 * np.ones(len(times))
    )
    q_dhw = pd.Series(
        annual_dhw * dhw_weight / max(float(dhw_weight.sum()), 1e-9), index=times
    )

    source = str(_get(heat_pump, "source", "air") or "air")
    if source == "ground":
        source_temp = np.full(len(times), 10.0)
    elif source == "water":
        source_temp = np.full(len(times), 12.0)
    else:
        source_temp = temps.to_numpy(dtype=float)
    sink = float(_get(heat_pump, "flow_temp_c", 45) or 45)
    carnot = (sink + 273.15) / np.maximum(sink - source_temp, 1.0)
    cop_raw = np.clip(carnot, 1.5, 6.0)
    q_total = q_heat.to_numpy(dtype=float) + q_dhw.to_numpy(dtype=float)
    jaz_target = float(_get(heat_pump, "jaz", 3.4) or 3.4)
    jaz_target = min(6.0, max(1.5, jaz_target))
    weighted_inverse = float(np.sum(q_total / np.maximum(cop_raw, 0.1)) / max(q_total.sum(), 1e-9))
    calibration = max(0.1, jaz_target * weighted_inverse)
    cop = np.clip(cop_raw * calibration, 1.5, 6.0)

    # Heating capacity: thermal kW; hot water is served first.
    heating_kw = _get(heat_pump, "heating_kw")
    if heating_kw is None:
        heating_kw = max(4.0, (annual_heat + annual_dhw) / 2000.0)
    heating_kw = max(0.0, float(heating_kw or 0))
    served_dhw = np.minimum(q_dhw.to_numpy(dtype=float), heating_kw)
    served_heat = np.minimum(
        q_heat.to_numpy(dtype=float), np.maximum(heating_kw - served_dhw, 0.0)
    )
    deficit = np.maximum(q_total - served_dhw - served_heat, 0.0)
    heizstab_kw = max(0.0, float(_get(heat_pump, "heizstab_kw", 0) or 0))
    heizstab = np.minimum(deficit, heizstab_kw)
    electric = (served_dhw + served_heat) / cop + heizstab
    delivered = float(served_dhw.sum() + served_heat.sum() + heizstab.sum())
    annual_electric = float(electric.sum())
    return HeatPumpProfile(
        electric_kwh=pd.Series(electric, index=times),
        heat_kwh=pd.Series(served_heat, index=times),
        dhw_kwh=pd.Series(served_dhw, index=times),
        cop=pd.Series(cop, index=times),
        jaz=jaz_target,
        heizstab_kwh=pd.Series(heizstab, index=times),
        delivered_heat_kwh=delivered,
        annual_electric_kwh=annual_electric,
        heating_limit_c=heating_limit,
        annual_heat_demand_kwh=annual_heat,
        annual_dhw_demand_kwh=annual_dhw,
    )


def _other_load_day_shape(
    kind: str, times: pd.DatetimeIndex, timezone: str
) -> np.ndarray:
    """Daily shape of an other load (relative weights, one value per hour).

    All shapes are normalised per calendar day in :func:`other_load_profile`,
    so the daily and monthly sums stay exactly at the monthly factor.  The
    windows are deliberately simple assumptions:

    * pool / pool heat pump: 09–18 (filter run time / PV-friendly heat pump),
    * sauna / solarium: 18–23 (evening use),
    * air conditioning: 12–18 (afternoon heat),
    * server: constant,
    * heating rod and "other": flat like before.
    """

    hour, _weekday, _doy = _local_parts(times, timezone)
    if kind in ("pool", "pool_heat_pump"):
        return _window(hour, 9.0, 18.0)
    if kind in ("sauna", "solarium"):
        return _window(hour, 18.0, 23.0)
    if kind == "ac":
        return _window(hour, 12.0, 18.0)
    return np.ones(len(times), dtype=float)


def other_load_profile(other_loads: Any, times: pd.DatetimeIndex, timezone: str = "Europe/Vienna") -> pd.Series:
    """Annual other loads with a monthly and daily shape per load type.

    The monthly factors are assumptions (see ``OTHER_LOAD_MONTH_FACTORS``).
    The daily shape is normalised within every day, so adding it does not
    change the annual or monthly energy: the annual sum stays exactly at
    ``annual_kwh`` and the monthly shares stay at the selected factors.
    """

    result = pd.Series(np.zeros(len(times)), index=times)
    loads = other_loads if isinstance(other_loads, list) else []
    local = times.tz_convert(timezone) if times.tz is not None else times.tz_localize(timezone)
    month = local.month.to_numpy()
    day = local.normalize()
    for load in loads:
        energy = max(0.0, float(_get(load, "annual_kwh", 0) or 0))
        if energy <= 0:
            continue
        kind = str(_get(load, "kind", "other") or "other")
        monthly = _get(load, "monthly_share")
        if isinstance(monthly, (list, tuple)) and len(monthly) == 12:
            weights = np.zeros(12, dtype=float)
            for index, share in enumerate(monthly):
                try:
                    weights[index] = max(0.0, float(share))
                except (TypeError, ValueError):
                    weights[index] = 0.0
            if weights.sum() <= 0:
                weights[:] = 1.0
            month_factor = weights / weights.sum() * 12.0
        else:
            month_factor = np.asarray(
                OTHER_LOAD_MONTH_FACTORS.get(kind, np.ones(12)), dtype=float
            )
        # Daily shape, normalised per day to the number of hours in that day.
        # A flat shape therefore stays exactly 1.0 per hour (as before), while
        # the daily and monthly sums do not change.
        shape = _other_load_day_shape(kind, times, timezone)
        shape_series = pd.Series(shape, index=times)
        daily_sum = shape_series.groupby(day).transform("sum").to_numpy(dtype=float)
        daily_count = shape_series.groupby(day).transform("size").to_numpy(dtype=float)
        shape_normalised = np.divide(
            shape * daily_count,
            daily_sum,
            out=np.zeros_like(shape, dtype=float),
            where=daily_sum > 0,
        )
        values = (
            energy
            * month_factor[month - 1]
            / max(float(month_factor[month - 1].sum()), 1e-9)
            * shape_normalised
        )
        result = result.add(pd.Series(values, index=times), fill_value=0.0)
    return result


@dataclass
class LoadProfile:
    times: pd.DatetimeIndex
    household_kwh: pd.Series
    ev_kwh: pd.Series
    heat_pump_electric_kwh: pd.Series
    heat_pump_heat_kwh: pd.Series
    other_kwh: pd.Series
    total_kwh: pd.Series
    cop: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    winter_daily_kwh: float = 0.0
    annual_kwh: float = 0.0
    household_annual_kwh: float = 0.0
    ev_annual_kwh: float = 0.0
    heat_pump_annual_kwh: float = 0.0
    other_annual_kwh: float = 0.0
    peak_load_kw: float = 0.0
    night_share: float = 0.0
    daytime_share: float = 0.0
    heating_limit_c: float = 15.0
    heat_pump_heat_annual_kwh: float = 0.0
    # Thermal hot water (not part of the electrical total).
    hot_water_kwh: pd.Series = field(default_factory=lambda: pd.Series(dtype=float))
    hot_water_annual_kwh: float = 0.0
    hot_water_profile: HotWaterProfile | None = None
    heat_pump_fuel: dict[str, Any] | None = None


def build_load_profile(
    energy: Any,
    temperatures_c: pd.Series | np.ndarray,
    *,
    times: pd.DatetimeIndex | None = None,
    timezone: str = "Europe/Vienna",
    solar_thermal_summer_kwh: float | None = None,
) -> LoadProfile:
    """Combine household, EV, heat-pump and other loads into one 8760 h series."""

    temperatures = np.asarray(temperatures_c, dtype=float)
    times = times if times is not None else (
        temperatures_c.index if isinstance(temperatures_c, pd.Series) else hourly_year_index(timezone=timezone)
    )
    household = _get(energy, "household", {}) or {}
    annual_household = _get(household, "annual_kwh", None)
    if annual_household is None or float(annual_household) <= 0:
        from .planning_defaults import household_estimate

        annual_household = household_estimate(
            int(_get(household, "persons", 4) or 4),
            str(_get(household, "building_type", "sfh") or "sfh"),
            bool(_get(household, "electric_dhw", False)),
            str(_get(energy, "country", "AT") or "AT"),
        )
    annual_household = float(annual_household)
    hh = household_profile(
        annual_household,
        persons=int(_get(household, "persons", 4) or 4),
        building_type=str(_get(household, "building_type", "sfh") or "sfh"),
        presence_daytime=str(_get(household, "presence_daytime", "mixed") or "mixed"),
        electric_dhw=bool(_get(household, "electric_dhw", False)),
        times=times,
        timezone=timezone,
    )
    ev = ev_profile(
        _get(energy, "ev", {}) or {},
        presence_daytime=str(_get(household, "presence_daytime", "mixed") or "mixed"),
        times=times,
        timezone=timezone,
    )
    hot_water_cfg = _get(energy, "hot_water", {}) or {}
    heat_pump_cfg = _get(energy, "heat_pump", {}) or {}
    persons = int(_get(household, "persons", 4) or 4)
    hot_water = hot_water_demand_profile(
        hot_water_cfg,
        persons,
        times=times,
        timezone=timezone,
        solar_thermal_summer_kwh=solar_thermal_summer_kwh,
        temperatures_c=temperatures_c,
        heat_pump_active=bool(
            _get(heat_pump_cfg, "present", False)
            or _get(heat_pump_cfg, "planned", False)
        ),
    )
    season, season_source = resolve_heating_season(
        hot_water_cfg, times, temperatures_c, timezone
    )
    fuel = fuel_heat_summary(
        hot_water_cfg,
        persons,
        solar_thermal_summer_kwh=solar_thermal_summer_kwh,
        heating_season=season,
        heating_season_source=season_source,
    )
    # Doppelzählung: Ist die Warmwasser-Wärmepumpe schon im Warmwasser-
    # Abschnitt als Quelle oder PV-Gerät angegeben, zählt der gleichnamige
    # Verbraucher nicht zusätzlich.
    other_loads = list(_get(energy, "other_loads", []) or [])
    if (
        str(_get(hot_water_cfg, "source", "none") or "none") == "heat_pump"
        or str(_get(hot_water_cfg, "device", "none") or "none") == "heat_pump"
    ):
        other_loads = [
            load
            for load in other_loads
            if str(_get(load, "kind", "") or "") != "hot_water_heat_pump"
        ]
    use_fuel_demand = bool(_get(heat_pump_cfg, "use_fuel_demand", False))
    heat_pump_active = bool(
        _get(heat_pump_cfg, "present", False) or _get(heat_pump_cfg, "planned", False)
    )
    hp_heating_override: float | None = None
    hp_dhw_override: float | None = None
    heat_pump_fuel: dict[str, Any] | None = None
    if use_fuel_demand and fuel.active and heat_pump_active:
        hp_source = str(_get(hot_water_cfg, "source", "none") or "none")
        hp_heating_override = fuel.heating_kwh
        if hp_source == "heat_pump":
            # The heat pump becomes the only producer and also takes over DHW.
            hp_dhw_override = fuel.dhw_kwh
            avoided_fuel_kwh = fuel.fuel_energy_kwh
            avoided_fuel_units = fuel.annual_quantity or 0.0
            avoided_fuel_eur = fuel.annual_cost_eur
            replaces_dhw = True
        else:
            # The existing boiler keeps the hot water; the heat pump replaces
            # only the space-heating part.
            hp_dhw_override = 0.0
            avoided_fuel_kwh = (
                fuel.heating_kwh / fuel.annual_efficiency
                if fuel.annual_efficiency > 0
                else 0.0
            )
            avoided_fuel_units = fuel.heating_fuel_units
            avoided_fuel_eur = fuel.heating_cost_eur
            replaces_dhw = False
        heat_pump_fuel = {
            "active": True,
            "source": fuel.source,
            "fuel_unit": fuel.unit,
            "fuel_unit_label": fuel.unit_label,
            "fuel_label": HOT_WATER_FUEL_LABELS.get(
                fuel.source, ("", "", "kein Brennstoff")
            )[2],
            "heating_kwh": round(fuel.heating_kwh, 1),
            "dhw_kwh": round(fuel.dhw_kwh, 1) if replaces_dhw else 0.0,
            "total_heat_kwh": round(
                fuel.heating_kwh + (fuel.dhw_kwh if replaces_dhw else 0.0), 1
            ),
            "avoided_fuel_kwh": round(avoided_fuel_kwh, 1),
            "avoided_fuel_units": round(avoided_fuel_units, 3),
            "avoided_fuel_eur": round(avoided_fuel_eur, 0),
            "fuel_savings_eur": round(avoided_fuel_eur, 0),
            "replaces_dhw": replaces_dhw,
            "note": (
                "Aus dem eingetragenen Jahresverbrauch; die Wärmepumpe übernimmt "
                "Heizung und Warmwasser."
                if replaces_dhw
                else "Aus dem eingetragenen Jahresverbrauch; die Wärmepumpe übernimmt "
                "nur die Heizung, das Warmwasser bleibt beim bestehenden Kessel."
            ),
        }
    hp = heat_pump_profile(
        heat_pump_cfg,
        pd.Series(temperatures, index=times),
        times=times,
        timezone=timezone,
        heating_demand_kwh=hp_heating_override,
        dhw_demand_kwh=hp_dhw_override,
    )
    if heat_pump_fuel is not None:
        heat_pump_fuel["wp_heat_kwh"] = round(
            float(hp.annual_heat_demand_kwh + hp.annual_dhw_demand_kwh), 1
        )
        heat_pump_fuel["wp_electric_kwh"] = round(float(hp.annual_electric_kwh), 1)
    other = other_load_profile(other_loads, times, timezone)
    total = (hh + ev + hp.electric_kwh + other).clip(lower=0.0)

    local = times.tz_convert(timezone) if times.tz is not None else times.tz_localize(timezone)
    winter = local.month.isin([12, 1, 2])
    winter_days = max(1, len(np.unique(local.normalize()[winter])))
    winter_daily = float(total[winter].sum() / winter_days) if winter.any() else float(total.sum() / 365.0)
    night = (local.hour < 6) | (local.hour >= 18)
    night_share = float(total[night].sum() / max(total.sum(), 1e-9))
    day_share = float(total[~night].sum() / max(total.sum(), 1e-9))

    return LoadProfile(
        times=times,
        household_kwh=hh,
        ev_kwh=ev,
        heat_pump_electric_kwh=hp.electric_kwh,
        heat_pump_heat_kwh=hp.heat_kwh,
        other_kwh=other,
        total_kwh=total,
        cop=hp.cop,
        winter_daily_kwh=winter_daily,
        annual_kwh=float(total.sum()),
        household_annual_kwh=float(hh.sum()),
        ev_annual_kwh=float(ev.sum()),
        heat_pump_annual_kwh=float(hp.electric_kwh.sum()),
        heat_pump_heat_annual_kwh=float(
            hp.annual_heat_demand_kwh + hp.annual_dhw_demand_kwh
        ),
        other_annual_kwh=float(other.sum()),
        peak_load_kw=float(total.max()),
        night_share=night_share,
        daytime_share=day_share,
        heating_limit_c=hp.heating_limit_c,
        hot_water_kwh=hot_water.demand_kwh,
        hot_water_annual_kwh=hot_water.annual_demand_kwh,
        hot_water_profile=hot_water,
        heat_pump_fuel=heat_pump_fuel,
    )


def annual_energy_summary(load: LoadProfile) -> dict[str, float]:
    """JSON-friendly breakdown for the API and result screen."""

    return {
        "annual_kwh": round(load.annual_kwh, 1),
        "household_kwh": round(load.household_annual_kwh, 1),
        "ev_kwh": round(load.ev_annual_kwh, 1),
        "heat_pump_kwh": round(load.heat_pump_annual_kwh, 1),
        "heat_pump_heat_kwh": round(load.heat_pump_heat_annual_kwh, 1),
        "other_kwh": round(load.other_annual_kwh, 1),
        "hot_water_kwh": round(load.hot_water_annual_kwh, 1),
        "winter_daily_kwh": round(load.winter_daily_kwh, 2),
        "peak_load_kw": round(load.peak_load_kw, 2),
        "night_share": round(load.night_share, 3),
        "daytime_share": round(load.daytime_share, 3),
    }


__all__ = [
    "HOURS_PER_YEAR",
    "ANNUAL_EFFICIENCY_DEFAULTS",
    "BOILER_EFFICIENCY_DEFAULTS",
    "FUEL_QUANTITY_LABELS",
    "HEATING_OIL_KWH_PER_L",
    "HOT_WATER_FUEL_LABELS",
    "LOGWOOD_KWH_PER_RM",
    "OTHER_LOAD_MONTH_FACTORS",
    "PELLETS_KWH_PER_KG",
    "SUMMER_HOT_WATER_DAYS",
    "HEATING_SEASON_FALLBACK",
    "heating_season_mask_doy",
    "resolve_heating_season",
    "suggest_heating_season",
    "SUMMER_PERIOD_DAYS",
    "WOODCHIPS_KWH_PER_SRM",
    "FuelHeat",
    "LoadProfile",
    "HeatPumpProfile",
    "HotWaterProfile",
    "annual_energy_summary",
    "build_load_profile",
    "ev_annual_kwh",
    "ev_profile",
    "fuel_heat_summary",
    "heat_pump_profile",
    "hot_water_demand_profile",
    "hourly_year_index",
    "household_profile",
    "other_load_profile",
]

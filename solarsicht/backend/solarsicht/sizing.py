"""Hourly PV battery sizing and economics for SolarSicht.

The module keeps the physics and the money model in one place:

1. a synthetic load profile (household / EV / heat pump / other),
2. hourly PV yield per planner surface (PVGIS-TMY via :mod:`pv_profile`),
3. a battery dispatch with efficiencies, C-rate, SoC window and backup reserve,
4. annual KPIs and a 20-year NPV / payback calculation,
5. a raster over PV kWp × battery kWh and four planning variants
   (wirtschaftlich, Eigenverbrauch, unabhängig, Notstrom/Ersatzstrom).

The dispatch is vectorised across all battery sizes of one PV size, so a
typical 40 × 7 = 280-combination raster stays well below five seconds on the
target hardware.  It is a planning aid, not a guarantee.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

from .config_model import (
    BatteryConfig,
    EnergyDemand,
    PlannerModuleType,
    Site,
    SizingTarget,
    planner_surface_kwp,
)
from .load_profiles import (
    HEATING_OIL_KWH_PER_L,
    LOGWOOD_KWH_PER_RM,
    PELLETS_KWH_PER_KG,
    WOODCHIPS_KWH_PER_SRM,
    LoadProfile,
    annual_energy_summary,
    build_load_profile,
    heating_season_mask_doy,
)
from .planning_defaults import (
    COUNTRY_DEFAULTS,
    DEFAULT_ASSUMPTIONS,
    DEFAULTS_YEAR,
    EXISTING_PV_CONVERSION_COST_EUR,
    EXISTING_PV_DEGRADATION_PCT_DEFAULT,
    EXISTING_PV_INVERTER_COST_EUR_KWP,
    EXISTING_PV_MODULE_KWP_PER_M2,
    EXISTING_PV_OLD_KWP_PER_M2,
    SOURCES,
    battery_defaults,
    country_defaults,
    energy_defaults,
)
from .pv_profile import (
    FALLBACK_KWP,
    PVSurface,
    PlanningWeather,
    SOLAR_THERMAL_DEFAULT_AZIMUTH,
    SOLAR_THERMAL_DEFAULT_TILT,
    assumed_pv_surface,
    build_pv_surfaces,
    combine_pv,
    existing_pv_surface,
    load_planning_weather,
    solar_thermal_yield,
    total_potential_kwp,
)
from .prices import (
    PriceSeries,
    dynamic_end_price_ct,
    dynamic_feed_in_ct,
    load_price_series,
    optimise_ev_charging,
    price_profile_for_index,
)

# Upper bound for the unconstrained quick recommendation (roof_limit=False).
UNLIMITED_ROOF_KWP = 20.0

DEFAULT_DISCOUNT_RATE_PCT = 3.0
DEFAULT_HORIZON_YEARS = 20
FV = 2.5

# Marktübliche Akkugrößen statt eines 2,5-kWh-Rasters (Nutzerwunsch 06.12.26):
# 27,5 kWh oder 7,5 kWh kauft niemand.  Niedervolt-Speicher gibt es heute
# praktisch in 15-kWh-Blöcken (10 kWh noch als kleine Größe), Hochvolt in
# 5-kWh-Modulen.
BATTERY_SIZES = {
    "low_voltage": (10.0, 15.0, 30.0, 45.0, 60.0, 75.0, 90.0),
    "high_voltage": tuple(float(v) for v in range(5, 101, 5)),
    "auto": tuple(float(v) for v in range(5, 101, 5)),
}


# Installateur-Preis je kWp sinkt mit der Größe (Fixanteile für Gerüst,
# Anfahrt, Planung verteilen sich).  Bezug 5 kWp, Exponent 0,15, max. −30 %.
INSTALLER_SIZE_REFERENCE_KWP = 5.0
INSTALLER_SIZE_EXPONENT = 0.15
INSTALLER_SIZE_MIN_FACTOR = 0.60


def installer_size_factor(pv_kwp: float, exponent: float = INSTALLER_SIZE_EXPONENT) -> float:
    kwp = max(0.5, float(pv_kwp or 0.0))
    if exponent <= 0 or kwp <= INSTALLER_SIZE_REFERENCE_KWP:
        return 1.0
    return max(INSTALLER_SIZE_MIN_FACTOR, (kwp / INSTALLER_SIZE_REFERENCE_KWP) ** -exponent)


def apply_cost_settings(defaults: dict[str, Any], costs: Any) -> dict[str, Any]:
    """Länder-Standardwerte mit den Kosten-Angaben des Nutzers überschreiben."""

    result = dict(defaults)
    mode = str(getattr(costs, "mode", "installer") or "installer")
    if mode == "diy":
        diy_defaults = dict(defaults.get("diy_costs") or {})

        def _diy(field: str, fallback: float) -> float:
            value = getattr(costs, field, None)
            if value is None:
                value = diy_defaults.get(field, fallback)
            return float(value)

        pv_rate = (
            _diy("diy_modules_eur_kwp", 220.0)
            + _diy("diy_inverter_eur_kwp", 150.0)
            + _diy("diy_mounting_eur_kwp", 60.0)
        )
        battery_rate = _diy("diy_battery_eur_kwh", 200.0)
        fixed = _diy("diy_cabling_eur", 200.0) + _diy("diy_electrician_eur", 3000.0)
        result["capex_pv_eur_kwp"] = pv_rate
        result["capex_pv_range_eur_kwp"] = [round(pv_rate * 0.85, 1), round(pv_rate * 1.2, 1)]
        result["capex_battery_eur_kwh"] = battery_rate
        result["capex_battery_range_eur_kwh"] = [round(battery_rate * 0.8, 1), round(battery_rate * 1.3, 1)]
        result["fixed_cost_eur"] = fixed
        result["capex_pv_size_exponent"] = 0.0
        result["cost_mode"] = "diy"
        return result
    pv_user = getattr(costs, "installer_pv_eur_kwp", None)
    battery_user = getattr(costs, "installer_battery_eur_kwh", None)
    fixed_user = getattr(costs, "installer_fixed_eur", None)
    if pv_user is not None:
        rate = float(pv_user)
        result["capex_pv_eur_kwp"] = rate
        result["capex_pv_range_eur_kwp"] = [round(rate * 0.85, 1), round(rate * 1.15, 1)]
        result["capex_pv_size_exponent"] = 0.0  # eigener Preis gilt wie angegeben
    else:
        result["capex_pv_size_exponent"] = float(
            defaults.get("capex_pv_size_exponent", INSTALLER_SIZE_EXPONENT)
        )
    if battery_user is not None:
        rate = float(battery_user)
        result["capex_battery_eur_kwh"] = rate
        result["capex_battery_range_eur_kwh"] = [round(rate * 0.8, 1), round(rate * 1.2, 1)]
    if fixed_user is not None:
        result["fixed_cost_eur"] = float(fixed_user)
    result["cost_mode"] = "installer"
    return result


def round_up_market_battery(kwh: float, system: str = "auto") -> float:
    """Kleinste übliche Akkugröße, die ``kwh`` abdeckt (sonst auf 5 kWh)."""

    need = max(0.0, float(kwh or 0.0))
    if need <= 0:
        return 0.0
    sizes = BATTERY_SIZES.get(str(system or "auto"), BATTERY_SIZES["auto"])
    for size in sizes:
        if size >= need - 1e-9:
            return float(size)
    return float(math.ceil(need / 5.0) * 5.0)


def market_battery_steps(max_battery: float, system: str = "auto") -> list[float]:
    """0 kWh plus alle üblichen Größen bis zum Simulationsmaximum.

    Liegt das Maximum knapp unter einer üblichen Größe (bis 15 %), wird diese
    noch mitgerechnet – sonst fiele z. B. 30 kWh bei einem Maximum von 27 kWh
    weg, obwohl genau diese Größe gekauft würde.
    """

    limit = max(0.0, float(max_battery or 0.0))
    sizes = BATTERY_SIZES.get(str(system or "auto"), BATTERY_SIZES["auto"])
    steps = [0.0] + [size for size in sizes if size <= limit * 1.15 + 1e-9]
    # Kleiner Haushalt: die kleinste übliche Größe trotzdem anbieten, solange
    # sie nicht weit über dem rechnerischen Maximum liegt.
    if len(steps) == 1 and limit >= 4.0 and sizes[0] <= limit * 2.0:
        steps.append(sizes[0])
    return steps
LOGGER = logging.getLogger("solarsicht.sizing")
# Old inverter: a replacement is likely after about 15 years of service.
EXISTING_PV_INVERTER_WARNING_AGE = 15
# A day counts as "significant solar thermal yield" when the forecast reaches
# this share of the tank capacity (or at least 2 kWh).
SOLAR_THERMAL_STRONG_DAY_TANK_SHARE = 0.15
SOLAR_THERMAL_STRONG_DAY_MIN_KWH = 2.0
# PV heating rod waits until this local hour on days with significant solar
# thermal forecast, so the collectors can charge the tank first.
SOLAR_THERMAL_PV_HEAT_START_HOUR = 14.0


def _de_number(value: Any, digits: int = 1) -> str:
    """German decimal comma for user-facing text."""

    try:
        return f"{float(value):.{int(digits)}f}".replace(".", ",")
    except (TypeError, ValueError):
        return "0"


def existing_pv_age(existing: Any, reference_year: int | None = None) -> int:
    """Age of the existing plant in completed years (never negative)."""

    install_year = getattr(existing, "install_year", None)
    if install_year is None:
        return 0
    year = int(
        reference_year
        if reference_year is not None
        else max(DEFAULTS_YEAR, datetime.now(timezone.utc).year)
    )
    return max(0, year - int(install_year))


def existing_pv_degradation_factor(
    existing: Any, reference_year: int | None = None
) -> float:
    """Ageing factor ``(1 - degradation_pct/100) ** age``."""

    pct = getattr(existing, "degradation_pct", EXISTING_PV_DEGRADATION_PCT_DEFAULT)
    try:
        rate = min(0.05, max(0.0, float(pct) / 100.0))
    except (TypeError, ValueError):
        rate = EXISTING_PV_DEGRADATION_PCT_DEFAULT / 100.0
    return (1.0 - rate) ** existing_pv_age(existing, reference_year)


def existing_pv_area(existing: Any) -> tuple[float, bool]:
    """Module area in m² and whether it was estimated from the old kWp."""

    raw = getattr(existing, "module_area_m2", None)
    try:
        area = float(raw) if raw not in (None, "") else 0.0
    except (TypeError, ValueError):
        area = 0.0
    if area > 0:
        return area, False
    kwp = max(0.0, float(getattr(existing, "kwp", 0.0) or 0.0))
    return kwp / EXISTING_PV_OLD_KWP_PER_M2, True


def existing_pv_same_area_kwp(existing: Any) -> float:
    """Today's module power that fits on the old module area."""

    area, _estimated = existing_pv_area(existing)
    return min(100.0, area * EXISTING_PV_MODULE_KWP_PER_M2)


def existing_pv_approved_feed_in(existing: Any) -> tuple[float, bool]:
    """Approved feed-in power in kW and whether it was assumed from kWp.

    The grid connection approval limits the feed-in power, not the module
    power.  If the user does not know the approved value, the installed kWp
    is used as a clearly marked assumption.
    """

    raw = getattr(existing, "approved_feed_in_kw", None)
    if raw is not None:
        try:
            return max(0.0, float(raw)), False
        except (TypeError, ValueError):
            pass
    return max(0.0, float(getattr(existing, "kwp", 0.0) or 0.0)), True


# Target service life of an inverter.  A replacement is planned for
# max(1, 20 - age) years from now, i.e. immediately (year 1) from age 20.
EXISTING_PV_INVERTER_TARGET_AGE = 20


def existing_pv_inverter_replacement(
    existing: Any, reference_year: int | None = None
) -> dict[str, Any] | None:
    """Planned inverter replacement for an old existing plant.

    Returns ``None`` for a young inverter and otherwise the year (1-based,
    within the 20-year cashflow horizon), the cost and the age used.
    """

    age = max(0, int(reference_year or DEFAULTS_YEAR) - int(
        getattr(existing, "inverter_year", None)
        or getattr(existing, "install_year", None)
        or (reference_year or DEFAULTS_YEAR)
    ))
    if age <= EXISTING_PV_INVERTER_WARNING_AGE:
        return None
    year = max(1, EXISTING_PV_INVERTER_TARGET_AGE - age)
    kwp = max(0.0, float(getattr(existing, "kwp", 0.0) or 0.0))
    return {
        "age_years": age,
        "year": int(year),
        "cost_eur": round(kwp * EXISTING_PV_INVERTER_COST_EUR_KWP, 0),
        "immediate": bool(age >= EXISTING_PV_INVERTER_TARGET_AGE),
        "note": (
            f"Der alte Wechselrichter ist ca. {age} Jahre alt. Tausch in den nächsten "
            f"Jahren wahrscheinlich – ca. {kwp * EXISTING_PV_INVERTER_COST_EUR_KWP:.0f} € "
            "einplanen (Annahme 250 €/kWp). "
            + (
                "In der Rechnung ist dieser Ersatz sofort (Jahr 1) enthalten."
                if age >= EXISTING_PV_INVERTER_TARGET_AGE
                else f"In der Rechnung ist dieser Ersatz im Jahr {year} enthalten."
            )
        ),
    }


BALCONY_DEFAULT_AC_KW = 0.8
BALCONY_ROUND_TRIP = 0.9


def balcony_dispatch(
    pv_kwh: np.ndarray,
    load_kwh: np.ndarray,
    *,
    ac_limit_kw: float = BALCONY_DEFAULT_AC_KW,
    battery_kwh: float = 0.0,
    round_trip: float = BALCONY_ROUND_TRIP,
) -> dict[str, np.ndarray]:
    """Stundenweise Rechnung eines Balkonkraftwerks (07.12.26).

    Der Wechselrichter gibt höchstens ``ac_limit_kw`` ins Hausnetz ab
    (800 W). Ohne Speicher geht der Rest verloren bzw. wird gedrosselt; mit
    Speicher lädt der DC-Überschuss den Akku, der abends wieder bis zur
    AC-Grenze ins Haus liefert. Eingespeister Strom bringt beim
    Balkonkraftwerk normalerweise kein Geld und zählt deshalb nicht.
    """

    pv = np.maximum(np.asarray(pv_kwh, dtype=float), 0.0)
    load = np.maximum(np.asarray(load_kwh, dtype=float), 0.0)
    n = len(pv)
    cap = max(0.0, float(ac_limit_kw))
    usable = max(0.0, float(battery_kwh)) * 0.9
    eff = math.sqrt(max(0.5, min(1.0, float(round_trip))))
    covered = np.zeros(n)
    export = np.zeros(n)
    lost = np.zeros(n)
    soc = 0.0
    for t in range(n):
        p = pv[t]
        need = load[t]
        direct = min(p, cap, need)
        rest = p - direct
        ac_left = cap - direct
        if usable > 0 and rest > 0:
            charge = min(rest, (usable - soc) / eff)
            soc += charge * eff
            rest -= charge
        out = min(rest, ac_left)
        export[t] = out
        lost[t] = rest - out
        ac_left -= out
        served = direct
        if usable > 0 and soc > 0 and need > direct and ac_left > 0:
            discharge = min(need - direct, ac_left, soc * eff)
            soc -= discharge / eff
            served += discharge
        covered[t] = served
    return {"covered": covered, "export": export, "lost": lost}


def _thousands(value: float) -> str:
    return f"{int(round(value)):,}".replace(",", ".")


def _apply_balcony(
    site: Any,
    weather: Any,
    existing: Any,
    load: Any,
) -> tuple[Any, dict[str, Any]]:
    """Balkonkraftwerk vom Hausverbrauch abziehen; liefert Last und Info."""

    kwp = max(0.0, float(existing.kwp))
    ac = existing.ac_limit_kw
    ac_kw = BALCONY_DEFAULT_AC_KW if ac is None else max(0.0, float(ac))
    battery = max(0.0, float(getattr(existing, "battery_kwh", 0.0) or 0.0))
    surface = existing_pv_surface(
        site,
        weather,
        kwp=kwp,
        tilt=float(existing.tilt),
        azimuth=float(existing.azimuth),
        degradation_factor=1.0,
        name="Balkonkraftwerk",
        surface_id="balcony",
    )
    pv = np.asarray(surface.specific_kwh_per_kwp, dtype=float) * kwp
    total = load.total_kwh.to_numpy(dtype=float)
    result = balcony_dispatch(pv, total, ac_limit_kw=ac_kw, battery_kwh=battery)
    covered = result["covered"]
    new_total = np.maximum(total - covered, 0.0)
    household = load.household_kwh.to_numpy(dtype=float)
    new_household = np.maximum(household - covered, 0.0)
    covered_kwh = float(covered.sum())
    load = replace(
        load,
        total_kwh=pd.Series(new_total, index=load.total_kwh.index),
        household_kwh=pd.Series(new_household, index=load.household_kwh.index),
        annual_kwh=max(0.0, float(load.annual_kwh) - covered_kwh),
        household_annual_kwh=max(1.0, float(load.household_annual_kwh) - covered_kwh),
    )
    produced = float(pv.sum())
    info = {
        "kwp": round(kwp, 2),
        "ac_limit_kw": round(ac_kw, 2),
        "battery_kwh": round(battery, 1),
        "annual_kwh": round(produced, 0),
        "covered_kwh": round(covered_kwh, 0),
        "export_kwh": round(float(result["export"].sum()), 0),
        "lost_kwh": round(float(result["lost"].sum()), 0),
    }
    info["text"] = (
        f"Dein Balkonkraftwerk ({_de_number(kwp)} kWp, {_de_number(ac_kw)} kW Ausgang"
        + (f", {_de_number(battery)} kWh Speicher" if battery > 0 else ", ohne Speicher")
        + f") erzeugt ca. {_thousands(produced)} kWh im Jahr und deckt davon ca. "
        f"{_thousands(covered_kwh)} kWh deines Verbrauchs. Es läuft weiter – die "
        "neue Anlage wird für den restlichen Bedarf geplant."
    )
    return load, info


def _grid_registration_info(country: str, existing_present: bool) -> dict[str, Any]:
    """Short, country-specific grid-registration note (no legal advice)."""

    code = str(country or "AT").upper()
    if code == "DE":
        country_note = (
            "Deutschland: Anmeldung beim Netzbetreiber und im Marktstammdatenregister."
        )
    else:
        country_note = "Österreich: Netzzugangsantrag beim Netzbetreiber stellen."
    if existing_present:
        message = (
            "Erweiterung, Repowering oder Leistungserhöhung vor dem Bau beim "
            "Netzbetreiber beantragen. Die Einspeiseleistung legt der Netzbetreiber "
            "fest – ggf. mit Begrenzung."
        )
    else:
        message = (
            "Anlage vor dem Bau beim Netzbetreiber anmelden; die Einspeiseleistung "
            "wird vom Netzbetreiber festgelegt (ggf. Begrenzung)."
        )
    return {
        "country": code,
        "existing_pv": bool(existing_present),
        "message": message,
        "country_note": country_note,
        "note": f"{message} {country_note}",
    }


@dataclass(frozen=True)
class BatteryParameters:
    efficiency_charge: float = 0.95
    efficiency_discharge: float = 0.95
    soc_min: float = 0.05
    soc_max: float = 0.95
    c_rate: float = 0.5
    max_charge_kw: float = 5.0
    max_discharge_kw: float = 5.0
    standby_kw: float = 0.01

    @classmethod
    def from_config(cls, battery: BatteryConfig | None) -> "BatteryParameters":
        if battery is None:
            values = battery_defaults("AT")
            return cls(
                efficiency_charge=float(values["efficiency_charge"]),
                efficiency_discharge=float(values["efficiency_discharge"]),
                soc_min=float(values["soc_min"]),
                soc_max=float(values["soc_max"]),
                c_rate=float(values["c_rate"]),
                max_charge_kw=float(values["max_charge_kw"]),
                max_discharge_kw=float(values["max_discharge_kw"]),
                standby_kw=float(values["standby_kw"]),
            )
        return cls(
            efficiency_charge=float(battery.efficiency_charge),
            efficiency_discharge=float(battery.efficiency_discharge),
            soc_min=float(battery.soc_min),
            soc_max=float(battery.soc_max),
            c_rate=float(battery.c_rate),
            max_charge_kw=float(battery.max_charge_kw),
            max_discharge_kw=float(battery.max_discharge_kw),
            standby_kw=float(battery.standby_kw),
        )


def _dispatch(
    pv: np.ndarray,
    load: np.ndarray,
    capacities: np.ndarray,
    params: BatteryParameters,
    *,
    reserve_fraction: float = 0.0,
    keep_series: bool = False,
    hot_water: dict[str, Any] | None = None,
    ev_load: np.ndarray | None = None,
    export_limit_kw: float | None = None,
) -> dict[str, Any]:
    """Dispatch PV, battery and optional hot water for one or many PV series.

    ``pv`` is either a 1-D series (then ``capacities`` is the battery vector)
    or a 2-D array ``(n_pv, 8760)``.  In the 2-D case every PV size is
    combined with every battery size, and the totals are returned with shape
    ``(n_pv, n_battery)``.  This vectorises the whole raster over the time
    axis: one Python loop over 8760 hours, not one loop per combination.

    ``hot_water`` is an optional dispatch specification (see
    :func:`_hot_water_spec`).  The heating rod / hot-water heat pump only uses
    PV *surplus*; the existing boiler covers the rest.  With
    ``priority="battery_first"`` the battery charges before the hot water,
    with ``"hot_water_first"`` the other way round.

    ``export_limit_kw`` optionally caps the hourly grid feed-in (kWh in one
    hour = average kW).  Battery and hot water are dispatched first; only the
    remaining surplus is curtailed.  The lost energy is returned in
    ``totals["curtail"]``.
    """

    pv_array = np.asarray(pv, dtype=float)
    load = np.asarray(load, dtype=float)
    capacities = np.asarray(capacities, dtype=float).ravel()
    limit_kw = None if export_limit_kw is None else max(0.0, float(export_limit_kw))

    pv_array = np.asarray(pv, dtype=float)
    load = np.asarray(load, dtype=float)
    capacities = np.asarray(capacities, dtype=float).ravel()
    if pv_array.ndim == 1:
        pv_matrix = pv_array.reshape(1, -1)
        single = True
    elif pv_array.ndim == 2:
        pv_matrix = pv_array
        single = False
    else:
        raise ValueError("pv must be a 1-D or 2-D array")

    n_pv, n_time = pv_matrix.shape
    n_bat = len(capacities)
    if load.shape[0] != n_time:
        raise ValueError("pv and load must have the same number of hours")
    ev_series = None if ev_load is None else np.asarray(ev_load, dtype=float)
    if ev_series is not None and ev_series.shape[0] != n_time:
        raise ValueError("ev_load and load must have the same number of hours")

    # Combination order: PV block, inside it one entry per battery size.
    pv_flat = np.repeat(pv_matrix, n_bat, axis=0)
    cap = np.tile(np.maximum(capacities, 0.0), n_pv)
    n = len(cap)
    soc_max = cap * float(params.soc_max)
    reserve = min(float(params.soc_max), max(float(params.soc_min), float(reserve_fraction)))
    soc_min = cap * reserve
    soc = soc_min.copy()

    charge_power = np.where(
        cap > 0,
        np.minimum(
            np.where(params.max_charge_kw > 0, params.max_charge_kw, cap * params.c_rate),
            cap * params.c_rate,
        ),
        0.0,
    )
    discharge_power = np.where(
        cap > 0,
        np.minimum(
            np.where(params.max_discharge_kw > 0, params.max_discharge_kw, cap * params.c_rate),
            cap * params.c_rate,
        ),
        0.0,
    )
    standby = np.where(cap > 0, max(0.0, float(params.standby_kw)), 0.0)

    totals_flat = {
        "direct": np.zeros(n),
        "charge": np.zeros(n),
        "discharge": np.zeros(n),
        "import": np.zeros(n),
        "export": np.zeros(n),
        "loss": np.zeros(n),
        "curtail": np.zeros(n),
        "standby": np.zeros(n),
    }
    series: dict[str, list[np.ndarray]] | None = None
    if keep_series:
        if n != 1:
            raise ValueError("keep_series is only supported for one combination")
        series = {
            key: [] for key in ("pv", "load", "direct", "charge", "discharge", "import", "export", "soc")
        }

    # Hot water: thermal tank state per combination, vectorised like the SoC.
    dhw_flat: dict[str, np.ndarray] | None = None
    tank = None
    tank_solar = None
    tank_pv = None
    # Buffer: separate usable pools for DHW (min→max) and heating (return→min).
    tank_ww = None
    tank_heat = None
    tank_ww_solar = None
    tank_ww_pv = None
    tank_heat_solar = None
    tank_heat_pv = None
    hw_demand = None
    hw_heating = None
    hw_solar = None
    hw_tank_kwh = 0.0
    hw_ww_tank_kwh = 0.0
    hw_heat_cap = 0.0
    hw_buffer_mode = False
    hw_loss_hour = 0.0
    hw_device_kw = 0.0
    hw_cop = 1.0
    hw_priority = "battery_first"
    hw_solar_remaining = None
    hw_solar_strong = None
    hw_local_hour = None
    hw_season = None
    if hot_water is not None:
        demand_array = np.asarray(hot_water.get("demand_kwh"), dtype=float)
        if demand_array.shape[0] != n_time:
            raise ValueError("hot_water demand and load must have the same number of hours")
        hw_demand = demand_array
        solar_array = np.asarray(
            hot_water.get("solar_heat_kwh", np.zeros(n_time)), dtype=float
        )
        if solar_array.shape[0] != n_time:
            raise ValueError("solar thermal yield and load must have the same number of hours")
        hw_solar = np.maximum(0.0, solar_array)
        hw_tank_kwh = max(0.0, float(hot_water.get("tank_kwh") or 0.0))
        hw_buffer_mode = bool(hot_water.get("buffer_mode", False))
        raw_heating = hot_water.get("heating_kwh")
        hw_heating = (
            np.zeros(n_time)
            if raw_heating is None
            else np.maximum(0.0, np.asarray(raw_heating, dtype=float))
        )
        if hw_heating.shape[0] != n_time:
            raise ValueError("buffer heating demand and load must have the same number of hours")
        hw_ww_tank_kwh = max(
            0.0, min(hw_tank_kwh, float(hot_water.get("ww_tank_kwh", hw_tank_kwh) or 0.0))
        )
        hw_heat_cap = max(0.0, hw_tank_kwh - hw_ww_tank_kwh) if hw_buffer_mode else 0.0
        hw_loss_hour = max(0.0, float(hot_water.get("loss_kwh_hour") or 0.0))
        hw_device_kw = max(0.0, float(hot_water.get("electric_kw") or 0.0))
        hw_cop = max(1.0, float(hot_water.get("cop") or 1.0))
        hw_priority = str(hot_water.get("priority") or "battery_first")
        raw_remaining = hot_water.get("solar_remaining_kwh")
        if raw_remaining is not None:
            hw_solar_remaining = np.asarray(raw_remaining, dtype=float)
        raw_strong = hot_water.get("solar_strong_day")
        if raw_strong is not None:
            hw_solar_strong = np.asarray(raw_strong, dtype=bool)
        raw_hour = hot_water.get("local_hour")
        if raw_hour is not None:
            hw_local_hour = np.asarray(raw_hour, dtype=float)
        raw_season = hot_water.get("heating_season")
        if raw_season is not None and len(raw_season) == n_time:
            hw_season = np.asarray(raw_season, dtype=float)
        tank = np.zeros(n)
        if hw_buffer_mode:
            # Both pools start empty (buffer at the return temperature).  The
            # annual balance therefore uses their change explicitly.
            tank_ww = np.zeros(n)
            tank_heat = np.zeros(n)
            tank_ww_solar = np.zeros(n)
            tank_ww_pv = np.zeros(n)
            tank_heat_solar = np.zeros(n)
            tank_heat_pv = np.zeros(n)
        else:
            # Solar/PV heat is tracked separately in the shared tank so that
            # the coverage can be attributed: solar thermal first, then PV
            # surplus, then the existing boiler.
            tank_solar = np.zeros(n)
            tank_pv = np.zeros(n)
        dhw_flat = {
            "demand": np.zeros(n),
            "pv_heat": np.zeros(n),
            # PV-Warmwasser innerhalb der Heizperiode (Kessel läuft dort ohnehin)
            "pv_heat_hs": np.zeros(n),
            "solar_heat": np.zeros(n),
            "boiler_heat": np.zeros(n),
            "pv_electric": np.zeros(n),
            "heat_input": np.zeros(n),
            "solar_input": np.zeros(n),
            "solar_dumped": np.zeros(n),
            "loss": np.zeros(n),
            "heating_demand": np.zeros(n),
            "heat_pv_heat": np.zeros(n),
            "heat_solar_heat": np.zeros(n),
            "heat_boiler_heat": np.zeros(n),
        }
        if series is not None:
            for key in (
                "dhw_demand",
                "dhw_pv_heat",
                "dhw_solar_heat",
                "dhw_boiler_heat",
                "dhw_pv_electric",
                "dhw_solar_input",
                "dhw_solar_dumped",
                "dhw_loss",
                "dhw_tank",
                "dhw_heating_demand",
                "dhw_heat_pv_heat",
                "dhw_heat_solar_heat",
                "dhw_heat_boiler_heat",
            ):
                series[key] = []

    ev_pv_total = np.zeros(n)
    ev_load_total = np.zeros(n)

    def _use_pv_surplus(
        available: np.ndarray, hour_index: int
    ) -> tuple[np.ndarray, np.ndarray]:
        """Heat the tank from PV surplus; returns (electric kWh, heat kWh).

        Solar thermal has priority.  On days with a significant collector
        forecast the electric rod starts only after 14:00, and at any time it
        leaves enough free tank space for the solar heat still expected today.
        The forecast is perfect foresight of the simulation, so this rule
        never reduces the solar yield compared with "no electric rod".
        """

        if hw_device_kw <= 0 or hw_tank_kwh <= 0:
            return np.zeros(n), np.zeros(n)
        if hw_solar_strong is not None and bool(hw_solar_strong[hour_index]):
            if hw_local_hour is None or float(hw_local_hour[hour_index]) < SOLAR_THERMAL_PV_HEAT_START_HOUR:
                return np.zeros(n), np.zeros(n)
        reserve = 0.0
        if hw_solar_remaining is not None:
            reserve = max(0.0, float(hw_solar_remaining[hour_index]))
        electric_cap = np.minimum(np.maximum(available, 0.0), hw_device_kw)
        if hw_buffer_mode:
            total = tank_ww + tank_heat
            room = np.maximum(hw_tank_kwh - total - reserve, 0.0)
            heat_total = np.minimum(electric_cap * hw_cop, room)
            # Charge the DHW pool first, then the heating band.
            take_ww = np.minimum(heat_total, np.maximum(hw_ww_tank_kwh - tank_ww, 0.0))
            take_heat = np.minimum(
                heat_total - take_ww, np.maximum(hw_heat_cap - tank_heat, 0.0)
            )
            tank_ww[:] = tank_ww + take_ww
            tank_heat[:] = tank_heat + take_heat
            tank_ww_pv[:] = tank_ww_pv + take_ww
            tank_heat_pv[:] = tank_heat_pv + take_heat
            tank[:] = tank_ww + tank_heat
            heat = take_ww + take_heat
            return heat / hw_cop, heat
        room = np.maximum(hw_tank_kwh - tank - reserve, 0.0)
        heat = np.minimum(electric_cap * hw_cop, room)
        electric = heat / hw_cop
        tank[:] = tank + heat
        if tank_pv is not None:
            tank_pv[:] = tank_pv + heat
        return electric, heat

    for index in range(n_time):
        pv_t = pv_flat[:, index]
        load_t = float(load[index])
        direct = np.minimum(pv_t, load_t)
        surplus = np.maximum(0.0, pv_t - direct)
        deficit = np.maximum(0.0, load_t - direct)

        hour_dhw = {
            "demand": 0.0,
            "pv_heat": 0.0,
            "solar_heat": 0.0,
            "boiler_heat": 0.0,
            "pv_electric": 0.0,
            "solar_input": 0.0,
            "solar_dumped": 0.0,
            "loss": 0.0,
            "heating_demand": 0.0,
            "heat_pv_heat": 0.0,
            "heat_solar_heat": 0.0,
            "heat_boiler_heat": 0.0,
        }
        if dhw_flat is not None:
            # Storage losses first, then the solar thermal input, then the
            # draws.  The boiler path keeps its exact, faster calculation;
            # the buffer uses separate DHW and heating pools so heating never
            # takes the warm-water reserve.
            solar_yield = float(hw_solar[index]) if hw_solar is not None else 0.0
            draw = float(hw_demand[index])
            if hw_buffer_mode:
                total = tank_ww + tank_heat
                loss = np.minimum(total, hw_loss_hour)
                ww_share = np.divide(
                    tank_ww, total, out=np.zeros(n), where=total > 1e-9
                )
                loss_ww = loss * ww_share
                loss_heat = loss - loss_ww
                for pool, pool_solar, pool_pv, loss_pool in (
                    (tank_ww, tank_ww_solar, tank_ww_pv, loss_ww),
                    (tank_heat, tank_heat_solar, tank_heat_pv, loss_heat),
                ):
                    solar_part = np.divide(
                        pool_solar, pool, out=np.zeros(n), where=pool > 1e-9
                    )
                    pv_part = np.divide(
                        pool_pv, pool, out=np.zeros(n), where=pool > 1e-9
                    )
                    pool[:] = np.maximum(pool - loss_pool, 0.0)
                    pool_solar[:] = np.maximum(pool_solar - loss_pool * solar_part, 0.0)
                    pool_pv[:] = np.maximum(pool_pv - loss_pool * pv_part, 0.0)
                    pool_solar[:] = np.minimum(pool_solar, pool)
                    pool_pv[:] = np.minimum(pool_pv, pool)
                dhw_flat["loss"] += loss

                # Solar thermal charges the DHW pool first, then heating.
                room_ww = np.maximum(hw_ww_tank_kwh - tank_ww, 0.0)
                solar_in_ww = np.minimum(solar_yield, room_ww)
                room_heat = np.maximum(hw_heat_cap - tank_heat, 0.0)
                solar_in_heat = np.minimum(solar_yield - solar_in_ww, room_heat)
                tank_ww[:] = tank_ww + solar_in_ww
                tank_heat[:] = tank_heat + solar_in_heat
                tank_ww_solar[:] = tank_ww_solar + solar_in_ww
                tank_heat_solar[:] = tank_heat_solar + solar_in_heat
                solar_in = solar_in_ww + solar_in_heat
                dhw_flat["solar_input"] += solar_in
                dhw_flat["solar_dumped"] += np.maximum(solar_yield - solar_in, 0.0)

                # Domestic hot water from the DHW pool only.
                served = np.minimum(tank_ww, draw)
                solar_served = np.minimum(tank_ww_solar, served)
                pv_served = np.minimum(tank_ww_pv, served - solar_served)
                tank_ww[:] = tank_ww - served
                tank_ww_solar[:] = np.maximum(tank_ww_solar - solar_served, 0.0)
                tank_ww_pv[:] = np.maximum(tank_ww_pv - pv_served, 0.0)
                dhw_flat["demand"] += draw
                dhw_flat["solar_heat"] += solar_served
                dhw_flat["pv_heat"] += pv_served
                if hw_season is not None and hw_season[index]:
                    dhw_flat["pv_heat_hs"] += pv_served
                dhw_flat["boiler_heat"] += np.maximum(0.0, draw - served)

                # Space heating from the heating band (return→min temperature).
                heat_draw = float(hw_heating[index]) if hw_heating is not None else 0.0
                heat_served = np.minimum(tank_heat, heat_draw)
                heat_solar = np.minimum(tank_heat_solar, heat_served)
                heat_pv = np.minimum(tank_heat_pv, heat_served - heat_solar)
                tank_heat[:] = tank_heat - heat_served
                tank_heat_solar[:] = np.maximum(tank_heat_solar - heat_solar, 0.0)
                tank_heat_pv[:] = np.maximum(tank_heat_pv - heat_pv, 0.0)
                if heat_draw > 0:
                    dhw_flat["heating_demand"] += heat_draw
                    dhw_flat["heat_solar_heat"] += heat_solar
                    dhw_flat["heat_pv_heat"] += heat_pv
                    dhw_flat["heat_boiler_heat"] += np.maximum(
                        0.0, heat_draw - heat_served
                    )
                tank[:] = tank_ww + tank_heat
                if n == 1:
                    hour_dhw["demand"] = draw
                    hour_dhw["solar_heat"] = float(solar_served[0])
                    hour_dhw["pv_heat"] = float(pv_served[0])
                    hour_dhw["boiler_heat"] = float(max(0.0, draw - served[0]))
                    hour_dhw["solar_input"] = float(solar_in[0])
                    hour_dhw["solar_dumped"] = float(
                        max(0.0, solar_yield - solar_in[0])
                    )
                    hour_dhw["loss"] = float(loss[0])
                    hour_dhw["heating_demand"] = heat_draw
                    hour_dhw["heat_solar_heat"] = float(heat_solar[0])
                    hour_dhw["heat_pv_heat"] = float(heat_pv[0])
                    hour_dhw["heat_boiler_heat"] = float(
                        max(0.0, heat_draw - heat_served[0])
                    )
            else:
                loss = np.minimum(tank, hw_loss_hour)
                solar_share_of_tank = np.divide(
                    tank_solar,
                    tank,
                    out=np.zeros(n),
                    where=tank > 1e-9,
                )
                tank[:] = tank - loss
                tank_solar[:] = np.maximum(tank_solar - loss * solar_share_of_tank, 0.0)
                tank_solar[:] = np.minimum(tank_solar, tank)
                dhw_flat["loss"] += loss

                room = np.maximum(hw_tank_kwh - tank, 0.0)
                solar_in = np.minimum(solar_yield, room)
                tank[:] = tank + solar_in
                tank_solar[:] = tank_solar + solar_in
                dhw_flat["solar_input"] += solar_in
                dhw_flat["solar_dumped"] += np.maximum(solar_yield - solar_in, 0.0)

                served = np.minimum(tank, draw)
                solar_served = np.minimum(tank_solar, served)
                pv_served = served - solar_served
                tank[:] = tank - served
                tank_solar[:] = np.maximum(tank_solar - solar_served, 0.0)
                if tank_pv is not None:
                    tank_pv[:] = np.maximum(tank_pv - pv_served, 0.0)
                dhw_flat["demand"] += draw
                dhw_flat["solar_heat"] += solar_served
                dhw_flat["pv_heat"] += pv_served
                if hw_season is not None and hw_season[index]:
                    dhw_flat["pv_heat_hs"] += pv_served
                dhw_flat["boiler_heat"] += np.maximum(0.0, draw - served)
                if n == 1:
                    hour_dhw["demand"] = draw
                    hour_dhw["solar_heat"] = float(solar_served[0])
                    hour_dhw["pv_heat"] = float(pv_served[0])
                    hour_dhw["boiler_heat"] = float(max(0.0, draw - served[0]))
                    hour_dhw["solar_input"] = float(solar_in[0])
                    hour_dhw["solar_dumped"] = float(max(0.0, solar_yield - solar_in[0]))
                    hour_dhw["loss"] = float(loss[0])

        remaining_surplus = surplus
        if dhw_flat is not None and hw_priority == "hot_water_first":
            electric, heat = _use_pv_surplus(remaining_surplus, index)
            dhw_flat["pv_electric"] += electric
            dhw_flat["heat_input"] += heat
            if n == 1:
                hour_dhw["pv_electric"] += float(electric[0])
            remaining_surplus = np.maximum(0.0, remaining_surplus - electric)

        room = np.maximum(soc_max - soc, 0.0)
        charge = np.minimum(
            np.minimum(remaining_surplus, charge_power),
            room / max(params.efficiency_charge, 1e-6),
        )
        charge = np.where(cap > 0, np.maximum(charge, 0.0), 0.0)
        soc = soc + charge * params.efficiency_charge
        remaining_surplus = np.maximum(0.0, remaining_surplus - charge)

        if dhw_flat is not None and hw_priority != "hot_water_first":
            electric, heat = _use_pv_surplus(remaining_surplus, index)
            dhw_flat["pv_electric"] += electric
            dhw_flat["heat_input"] += heat
            if n == 1:
                hour_dhw["pv_electric"] += float(electric[0])
            remaining_surplus = np.maximum(0.0, remaining_surplus - electric)

        available = np.maximum(soc - soc_min, 0.0)
        discharge = np.minimum(
            np.minimum(deficit, discharge_power),
            available * params.efficiency_discharge,
        )
        discharge = np.where(cap > 0, np.maximum(discharge, 0.0), 0.0)
        soc = soc - discharge / max(params.efficiency_discharge, 1e-6)

        # Standby consumption is taken from the usable SoC window.  It is
        # small (10 W by default) but keeps the energy balance honest.
        standby_used = np.minimum(np.maximum(soc - soc_min, 0.0), standby)
        soc = soc - standby_used
        import_kwh = np.maximum(0.0, deficit - discharge)
        export_kwh = np.maximum(0.0, remaining_surplus)
        curtail_kwh = np.zeros(n)
        if limit_kw is not None:
            # Feed-in cap per hour: storage and hot water already took their
            # share above, the rest is curtailed (lost).
            curtailed_now = np.maximum(0.0, export_kwh - limit_kw)
            export_kwh = export_kwh - curtailed_now
            curtail_kwh = curtailed_now

        if ev_series is not None:
            ev_t = float(ev_series[index])
            ratio = ev_t / load_t if load_t > 0 else 0.0
            ev_load_total += ev_t
            ev_pv_total += (direct + discharge) * ratio

        totals_flat["direct"] += direct
        totals_flat["charge"] += charge
        totals_flat["discharge"] += discharge
        totals_flat["import"] += import_kwh
        totals_flat["export"] += export_kwh
        totals_flat["curtail"] += curtail_kwh
        totals_flat["standby"] += standby_used
        totals_flat["loss"] += (
            charge * (1.0 - params.efficiency_charge)
            + discharge * (1.0 / max(params.efficiency_discharge, 1e-6) - 1.0)
            + standby_used
        )

        if series is not None:
            series["pv"].append(np.full(1, pv_t[0]))
            series["load"].append(np.full(1, load_t))
            series["direct"].append(np.full(1, direct[0]))
            series["charge"].append(charge.copy())
            series["discharge"].append(discharge.copy())
            series["import"].append(import_kwh.copy())
            series["export"].append(export_kwh.copy())
            series["soc"].append(np.divide(soc, cap, out=np.zeros(1), where=cap > 0))
            if dhw_flat is not None:
                series["dhw_demand"].append(np.full(1, hour_dhw["demand"]))
                series["dhw_pv_heat"].append(np.full(1, hour_dhw["pv_heat"]))
                series["dhw_solar_heat"].append(np.full(1, hour_dhw["solar_heat"]))
                series["dhw_boiler_heat"].append(np.full(1, hour_dhw["boiler_heat"]))
                series["dhw_pv_electric"].append(np.full(1, hour_dhw["pv_electric"]))
                series["dhw_solar_input"].append(np.full(1, hour_dhw["solar_input"]))
                series["dhw_solar_dumped"].append(np.full(1, hour_dhw["solar_dumped"]))
                series["dhw_loss"].append(np.full(1, hour_dhw["loss"]))
                series["dhw_heating_demand"].append(np.full(1, hour_dhw["heating_demand"]))
                series["dhw_heat_pv_heat"].append(np.full(1, hour_dhw["heat_pv_heat"]))
                series["dhw_heat_solar_heat"].append(
                    np.full(1, hour_dhw["heat_solar_heat"])
                )
                series["dhw_heat_boiler_heat"].append(
                    np.full(1, hour_dhw["heat_boiler_heat"])
                )
                series["dhw_tank"].append(
                    np.divide(tank, hw_tank_kwh, out=np.zeros(1), where=hw_tank_kwh > 0)
                )

    def _reshape(values: np.ndarray) -> np.ndarray:
        shaped = values.reshape(n_pv, n_bat)
        return shaped[0] if single else shaped

    totals: dict[str, Any] = {key: _reshape(value) for key, value in totals_flat.items()}
    pv_sum = np.repeat(pv_matrix.sum(axis=1), n_bat)
    load_sum = np.full(n, float(load.sum()))
    totals["pv"] = _reshape(pv_sum)
    totals["load"] = _reshape(load_sum)
    totals["autarky"] = _reshape(
        np.where(load_sum > 0, 1.0 - totals_flat["import"] / np.maximum(load_sum, 1e-9), 0.0)
    )
    self_used = totals_flat["direct"] + totals_flat["discharge"]
    if dhw_flat is not None:
        self_used = self_used + dhw_flat["pv_electric"]
    totals["self_consumption"] = _reshape(
        np.where(pv_sum > 0, self_used / np.maximum(pv_sum, 1e-9), 0.0)
    )
    totals["direct_autarky"] = _reshape(
        np.where(load_sum > 0, totals_flat["direct"] / np.maximum(load_sum, 1e-9), 0.0)
    )
    totals["cycles"] = _reshape(
        np.where(
            cap > 0,
            totals_flat["discharge"]
            / np.maximum(cap * max(params.soc_max - params.soc_min, 1e-6), 1e-9),
            0.0,
        )
    )
    if dhw_flat is not None:
        for key, value in dhw_flat.items():
            totals[f"dhw_{key}"] = _reshape(value)
        totals["dhw_tank_end"] = _reshape(tank)
        totals["dhw_tank_start"] = _reshape(np.zeros(n))
        totals["dhw_buffer_mode"] = _reshape(np.full(n, 1.0 if hw_buffer_mode else 0.0))
    if ev_series is not None:
        totals["ev_load"] = _reshape(ev_load_total)
        totals["ev_pv"] = _reshape(ev_pv_total)
        totals["ev_pv_share"] = _reshape(
            np.where(ev_load_total > 0, ev_pv_total / np.maximum(ev_load_total, 1e-9), 0.0)
        )
    if series is not None:
        totals["series"] = {key: np.asarray(value) for key, value in series.items()}
    return totals


def _price_charge_limit(
    capacity: float, params: BatteryParameters, strategy: Any
) -> float:
    """Maximale Netzladeleistung = Wechselrichter-/Akku-Ladeleistung."""

    if capacity <= 0:
        return 0.0
    configured = getattr(strategy, "charge_power_kw", None)
    limit = min(
        float(params.max_charge_kw) if params.max_charge_kw > 0 else capacity * params.c_rate,
        capacity * float(params.c_rate),
    )
    if configured is not None:
        limit = min(limit, max(0.0, float(configured)))
    return max(0.0, limit)


def _price_charge_plan(
    pv: np.ndarray,
    load: np.ndarray,
    prices: np.ndarray,
    capacity: float,
    params: BatteryParameters,
    times: pd.DatetimeIndex,
    timezone: str,
    *,
    strategy: Any,
) -> np.ndarray:
    """Deterministische Tagesplanung: in den günstigsten Stunden netzladen.

    Für jeden lokalen Tag werden die nächsten ``horizon_hours`` Stunden
    betrachtet.  Der erwartete Defizitbedarf abzüglich des noch erwarteten
    PV-Überschusses wird auf die günstigsten Stunden verteilt – aber nur, wenn
    eine spätere Stunde teurer ist als ``Ladepreis / Roundtrip + Verschleiß``.
    PV-Überschuss hat immer Vorrang; in Stunden mit starkem PV-Überschuss wird
    nicht aus dem Netz geladen.
    """

    n = len(pv)
    plan = np.zeros(n, dtype=float)
    if capacity <= 0 or n == 0:
        return plan
    usable = capacity * max(0.0, params.soc_max - params.soc_min)
    charge_limit = _price_charge_limit(capacity, params, strategy)
    if usable <= 0 or charge_limit <= 0:
        return plan
    roundtrip = min(1.0, max(0.5, float(getattr(strategy, "roundtrip_efficiency", 0.90))))
    wear = max(0.0, float(getattr(strategy, "battery_wear_ct_kwh", 3.0)))
    horizon = int(getattr(strategy, "horizon_hours", 36) or 36)
    horizon = max(12, min(48, horizon))

    local = times.tz_convert(timezone) if times.tz is not None else times
    dates = np.asarray([stamp.date() for stamp in local], dtype=object)
    day_starts = [0] + [index for index in range(1, n) if dates[index] != dates[index - 1]]
    prices = np.asarray(prices, dtype=float)

    for start in day_starts:
        end = min(n, start + horizon)
        if end - start < 2:
            continue
        pv_h = pv[start:end]
        load_h = load[start:end]
        price_h = prices[start:end]
        deficit = float(np.sum(np.maximum(load_h - pv_h, 0.0)))
        surplus = float(np.sum(np.maximum(pv_h - load_h, 0.0)))
        # Was der Akku aus dem erwarteten PV-Überschuss aufnehmen kann, muss
        # nicht gekauft werden.
        pv_storable = min(usable, surplus * max(params.efficiency_charge, 1e-6))
        needed = max(0.0, min(usable, deficit - pv_storable))
        if needed <= 1e-9:
            continue
        effective = price_h / roundtrip + wear
        # Kandidaten: günstigste Stunden, die vor einer teureren Stunde liegen.
        order = sorted(range(end - start), key=lambda pos: (round(float(effective[pos]), 6), pos))
        budget = needed
        for pos in order:
            if budget <= 1e-9:
                break
            index = start + pos
            later = price_h[pos + 1:]
            if len(later) == 0 or float(np.max(later)) <= float(effective[pos]) + 0.01:
                continue
            if pv[index] > load[index] + 0.2:
                # PV-Überschuss lädt zuerst; hier nicht zusätzlich aus dem Netz.
                continue
            take = min(charge_limit, budget)
            plan[index] = max(plan[index], take)
            budget -= take
    return plan


def _dispatch_price_optimized(
    pv: np.ndarray,
    load: np.ndarray,
    capacity: float,
    params: BatteryParameters,
    prices: np.ndarray,
    times: pd.DatetimeIndex,
    timezone: str,
    *,
    strategy: Any,
    ev_load: np.ndarray | None = None,
    soc_start_fraction: float | None = None,
    charge_scope: str = "day",
) -> dict[str, Any]:
    """Stündlicher Dispatch mit Netzladen und preisbewusstem Entladen.

    Die Batterie wird in den geplanten günstigen Stunden aus dem Netz geladen.
    Entladen wird bevorzugt, wenn der aktuelle Preis über dem Tagesmedian liegt
    (oder der Speicher fast voll ist).  Damit bleibt die Energie für die teuren
    Abendstunden erhalten, statt sie tagsüber zu billigen Preisen zu verbrauchen.
    """

    pv = np.asarray(pv, dtype=float)
    load = np.asarray(load, dtype=float)
    n = len(pv)
    prices = np.asarray(prices, dtype=float)
    if len(prices) != n:
        raise ValueError("Preise und Last müssen gleich lang sein")
    cap = max(0.0, float(capacity))
    soc_max = cap * float(params.soc_max)
    soc_min = cap * float(params.soc_min)
    if soc_start_fraction is None:
        soc = soc_min
    else:
        soc = min(
            soc_max,
            max(soc_min, cap * float(soc_start_fraction)),
        )
    soc_pv = 0.0
    soc_grid = 0.0
    charge_limit = _price_charge_limit(cap, params, strategy)
    discharge_limit = (
        min(params.max_discharge_kw, cap * params.c_rate)
        if params.max_discharge_kw > 0
        else cap * params.c_rate
    )
    usable = cap * max(0.0, params.soc_max - params.soc_min)
    roundtrip = min(1.0, max(0.5, float(getattr(strategy, "roundtrip_efficiency", 0.90))))
    wear = max(0.0, float(getattr(strategy, "battery_wear_ct_kwh", 3.0)))
    horizon = int(getattr(strategy, "horizon_hours", 36) or 36)
    horizon = max(12, min(48, horizon))
    local = times.tz_convert(timezone) if times.tz is not None else times
    day_keys = local.normalize()
    frame = pd.DataFrame({"price": prices, "day": day_keys})
    day_median = frame.groupby("day")["price"].transform("median").to_numpy(dtype=float)
    # Günstigste ~20 % des jeweiligen lokalen Tages gelten als Ladefenster.
    # Der Tagesplan (Teil 2) kann stattdessen den gesamten Planhorizont
    # vergleichen; sonst würde ein Plan, der mittags beginnt, den halben Tag
    # als „billig“ ansehen und vor der günstigeren Nacht laden.
    day_low = frame.groupby("day")["price"].transform(
        lambda values: values.quantile(0.20)
    ).to_numpy(dtype=float)
    if n:
        price_min = float(np.min(prices))
        price_max = float(np.max(prices))
        # Für den kurzen Tagesplan zählt „nahe am Minimum“ statt eines
        # Tagesquantils: Ein Plan, der mittags beginnt, soll nicht vor der
        # günstigeren Nacht laden, nur weil der halbe Tag im Raster liegt.
        horizon_low = price_min + max(1.0, 0.10 * (price_max - price_min))
    else:
        horizon_low = 0.0
    # Ab diesem Preis wird entladen (oberes Viertel des Tages).
    day_high = frame.groupby("day")["price"].transform(
        lambda values: values.quantile(0.75)
    ).to_numpy(dtype=float)
    # Höchstpreis der nächsten 24 h – entscheidet, ob Warten lohnt.
    future_max = np.empty(n, dtype=float)
    for index in range(n):
        future_max[index] = float(np.max(prices[index: min(n, index + 24)]))
    # Erwarteter PV-Überschuss der nächsten 24 h.  Ist er groß, wird der Akku
    # bewusst für den PV-Strom geleert, statt auf einen Preispeak zu warten.
    pv_surplus_24 = np.empty(n, dtype=float)
    pv_surplus_values = np.maximum(pv - load, 0.0)
    for index in range(n):
        pv_surplus_24[index] = float(np.sum(pv_surplus_values[index: min(n, index + 24)]))

    series = {
        key: np.zeros(n)
        for key in (
            "pv", "load", "direct", "charge", "pv_charge", "grid_charge",
            "discharge", "discharge_pv", "discharge_grid", "import", "export",
            "soc", "ev", "ev_direct_pv", "ev_battery_pv", "ev_battery_grid",
            "ev_grid",
        )
    }
    totals = {
        "charge": 0.0,
        "pv_charge": 0.0,
        "grid_charge": 0.0,
        "discharge": 0.0,
        "discharge_pv": 0.0,
        "discharge_grid": 0.0,
        "import": 0.0,
        "export": 0.0,
        "direct": 0.0,
        "ev_direct_pv": 0.0,
        "ev_battery_pv": 0.0,
        "ev_battery_grid": 0.0,
        "ev_grid": 0.0,
    }
    for index in range(n):
        pv_t = float(pv[index])
        load_t = float(load[index])
        price_t = float(prices[index])
        direct = min(pv_t, load_t)
        surplus = max(0.0, pv_t - direct)
        deficit = max(0.0, load_t - direct)

        room = max(0.0, soc_max - soc)
        pv_charge = min(surplus, charge_limit, room / max(params.efficiency_charge, 1e-9))
        pv_charge = max(0.0, pv_charge)
        soc += pv_charge * params.efficiency_charge
        soc_pv += pv_charge * params.efficiency_charge
        surplus -= pv_charge
        room = max(0.0, soc_max - soc)
        grid_charge = 0.0
        if (
            cap > 0
            and room > 1e-9
            and charge_limit > pv_charge + 1e-9
            and price_t <= day_median[index] + 1e-9
        ):
            end = min(n, index + horizon)
            pv_future = pv[index:end]
            load_future = load[index:end]
            deficit_future = float(np.sum(np.maximum(load_future - pv_future, 0.0)))
            surplus_future = float(np.sum(np.maximum(pv_future - load_future, 0.0)))
            pv_storable = min(
                usable, surplus_future * max(params.efficiency_charge, 1e-9)
            )
            # PV-Überschuss hat Vorrang: Platz, den der erwartete PV-Überschuss
            # noch füllen wird, wird nicht aus dem Netz belegt.  Sonst würde
            # teurer Netzstrom den eigenen PV-Strom verdrängen.
            pv_reserve = pv_storable
            grid_room = max(0.0, room - pv_reserve)
            energy_need = max(
                0.0,
                deficit_future
                - pv_storable
                - max(0.0, soc - soc_min),
            )
            energy_need = min(energy_need, grid_room / max(params.efficiency_charge, 1e-9))
            # Nur kaufen, wenn ein späterer Preis den Ladepreis inklusive
            # Roundtrip-Verlust und Verschleiß wirklich übersteigt.  Die
            # günstigsten ~40 % der nächsten 24 h gelten als Ladefenster.
            later = prices[index + 1:end]
            effective = price_t / roundtrip + wear
            cheap_limit = (
                horizon_low
                if str(charge_scope) == "horizon"
                else float(day_low[index])
            )
            if (
                energy_need > 1e-9
                and len(later) > 0
                and float(np.max(later)) > effective + 0.01
                and price_t <= cheap_limit + 1e-9
            ):
                grid_charge = min(
                    energy_need,
                    max(0.0, charge_limit - pv_charge),
                    room / max(params.efficiency_charge, 1e-9),
                )
                grid_charge = max(0.0, grid_charge)
        soc += grid_charge * params.efficiency_charge
        soc_grid += grid_charge * params.efficiency_charge

        # Preisbewusstes Entladen: teure Stunden zuerst, aber nichts horten,
        # wenn kein höherer Preis folgt.
        allow_discharge = bool(
            deficit > 1e-9
            and (
                price_t >= day_high[index] - 1e-9
                or future_max[index] <= price_t + 1e-9
                # PV-Überschuss kommt: Akku leeren, damit PV ihn wieder füllen
                # kann.  Das ist wertvoller als teurer Netzbezug am Abend.
                or pv_surplus_24[index] > 0.35 * usable
            )
        )
        available = max(0.0, soc - soc_min)
        discharge = 0.0
        if allow_discharge:
            discharge = min(
                deficit,
                discharge_limit,
                available * params.efficiency_discharge,
            )
            discharge = max(0.0, discharge)
        stored_discharge = discharge / max(params.efficiency_discharge, 1e-9)
        frac_pv = soc_pv / soc if soc > 1e-9 else 0.0
        discharge_pv = stored_discharge * frac_pv
        discharge_grid = stored_discharge - discharge_pv
        soc -= stored_discharge
        soc_pv = max(0.0, soc_pv - discharge_pv)
        soc_grid = max(0.0, soc_grid - discharge_grid)

        # Standby aus dem nutzbaren Fenster (wie im Eigenverbrauchs-Dispatch).
        standby_used = min(max(0.0, soc - soc_min), max(0.0, params.standby_kw))
        if standby_used > 0 and soc > 1e-9:
            frac = standby_used / soc
            soc_pv = max(0.0, soc_pv - soc_pv * frac)
            soc_grid = max(0.0, soc_grid - soc_grid * frac)
            soc -= standby_used

        import_kwh = max(0.0, deficit - discharge) + grid_charge
        export_kwh = max(0.0, surplus)
        ev_t = float(ev_load[index]) if ev_load is not None else 0.0
        share = ev_t / load_t if load_t > 0 else 0.0
        ev_direct = direct * share
        ev_battery_pv = discharge * share * frac_pv
        ev_battery_grid = discharge * share * (1.0 - frac_pv)
        ev_grid = max(0.0, deficit - discharge) * share

        series["pv"][index] = pv_t
        series["load"][index] = load_t
        series["direct"][index] = direct
        series["charge"][index] = pv_charge + grid_charge
        series["pv_charge"][index] = pv_charge
        series["grid_charge"][index] = grid_charge
        series["discharge"][index] = discharge
        series["discharge_pv"][index] = discharge * frac_pv
        series["discharge_grid"][index] = discharge * (1.0 - frac_pv)
        series["import"][index] = import_kwh
        series["export"][index] = export_kwh
        series["soc"][index] = soc / cap if cap > 0 else 0.0
        series["ev"][index] = ev_t
        series["ev_direct_pv"][index] = ev_direct
        series["ev_battery_pv"][index] = ev_battery_pv
        series["ev_battery_grid"][index] = ev_battery_grid
        series["ev_grid"][index] = ev_grid
        totals["charge"] += pv_charge + grid_charge
        totals["pv_charge"] += pv_charge
        totals["grid_charge"] += grid_charge
        totals["discharge"] += discharge
        totals["discharge_pv"] += discharge * frac_pv
        totals["discharge_grid"] += discharge * (1.0 - frac_pv)
        totals["import"] += import_kwh
        totals["export"] += export_kwh
        totals["direct"] += direct
        totals["ev_direct_pv"] += ev_direct
        totals["ev_battery_pv"] += ev_battery_pv
        totals["ev_battery_grid"] += ev_battery_grid
        totals["ev_grid"] += ev_grid

    totals["pv"] = float(pv.sum())
    totals["load"] = float(load.sum())
    totals["cycles"] = (
        totals["discharge"] / max(cap * (params.soc_max - params.soc_min), 1e-9)
        if cap > 0
        else 0.0
    )
    totals["autarky"] = (
        1.0 - totals["import"] / totals["load"] if totals["load"] > 0 else 0.0
    )
    totals["self_consumption"] = (
        (totals["direct"] + totals["discharge"]) / totals["pv"]
        if totals["pv"] > 0
        else 0.0
    )
    totals["series"] = series
    return totals


def _price_comparison(
    *,
    pv: np.ndarray,
    load: np.ndarray,
    ev_load: np.ndarray | None,
    capacity: float,
    params: BatteryParameters,
    detail: dict[str, Any],
    tariff: Any,
    strategy: Any,
    times: pd.DatetimeIndex,
    timezone: str,
    price_series: PriceSeries,
    ev_config: Any = None,
) -> dict[str, Any]:
    """Festpreis vs. dynamisch (Eigenverbrauch) vs. dynamisch (preisoptimiert)."""

    local = times.tz_convert(timezone) if times.tz is not None else times
    import_self = np.asarray(detail["series"]["import"][:, 0], dtype=float)
    export_self = np.asarray(detail["series"]["export"][:, 0], dtype=float)
    discharge_self = np.asarray(detail["series"]["discharge"][:, 0], dtype=float)
    direct_self = np.asarray(detail["series"]["direct"][:, 0], dtype=float)
    pv_self_total = float(np.sum(detail["series"]["pv"][:, 0]))

    exchange = price_profile_for_index(price_series, times, timezone)
    dyn_price = dynamic_end_price_ct(
        exchange,
        markup_ct_kwh=float(tariff.dynamic_markup_ct_kwh),
        vat_pct=float(tariff.dynamic_vat_pct),
        grid_fees_ct_kwh=float(tariff.dynamic_grid_fees_ct_kwh),
    )
    dyn_feed = (
        dynamic_feed_in_ct(
            exchange,
            deduction_ct_kwh=float(tariff.feed_in_deduction_ct_kwh),
            allow_negative=bool(tariff.feed_in_allow_negative),
        )
        if str(tariff.feed_in_type) == "market"
        else np.full(len(times), float(tariff.feed_in_ct_kwh))
    )
    fixed_feed = (
        np.zeros(len(times))
        if str(tariff.feed_in_type) == "none"
        else np.full(len(times), float(tariff.feed_in_ct_kwh))
    )
    base_fee = float(tariff.dynamic_base_fee_eur_month) * 12.0

    def _scenario(
        key: str,
        label: str,
        import_kwh: np.ndarray,
        export_kwh: np.ndarray,
        price_ct: np.ndarray,
        feed_ct: np.ndarray,
        discharge_kwh: np.ndarray,
        *,
        base_fee_eur: float = 0.0,
        wear_cost_eur: float = 0.0,
        grid_charge_kwh: float = 0.0,
        direct_kwh: float = 0.0,
        pv_kwh: float = 0.0,
    ) -> dict[str, Any]:
        import_total = float(np.sum(import_kwh))
        export_total = float(np.sum(export_kwh))
        import_cost = float(np.sum(import_kwh * price_ct) / 100.0)
        feed_revenue = float(np.sum(export_kwh * feed_ct) / 100.0)
        total = import_cost + float(base_fee_eur) + float(wear_cost_eur) - feed_revenue
        cycles = (
            float(np.sum(discharge_kwh)) / max(capacity * (params.soc_max - params.soc_min), 1e-9)
            if capacity > 0
            else 0.0
        )
        return {
            "key": key,
            "label": label,
            "annual_cost_eur": round(total, 0),
            "import_kwh": round(import_total, 1),
            "export_kwh": round(export_total, 1),
            "import_cost_eur": round(import_cost, 0),
            "feed_in_revenue_eur": round(feed_revenue, 0),
            "base_fee_eur": round(float(base_fee_eur), 0),
            "wear_cost_eur": round(float(wear_cost_eur), 0),
            "avg_import_ct_kwh": round(
                import_cost / import_total * 100.0 if import_total > 0 else 0.0, 2
            ),
            "cycles": round(cycles, 1),
            "grid_charge_kwh": round(float(grid_charge_kwh), 1),
            "autarky": round(
                1.0 - import_total / float(np.sum(load)) if float(np.sum(load)) > 0 else 0.0,
                4,
            ),
            "self_consumption": round(
                (float(direct_kwh) + float(np.sum(discharge_kwh))) / float(pv_kwh)
                if float(pv_kwh) > 0
                else 0.0,
                4,
            ),
        }

    fixed = _scenario(
        "fixed",
        "Festpreis (Eigenverbrauch)",
        import_self,
        export_self,
        np.full(len(times), float(tariff.retail_ct_kwh)),
        fixed_feed,
        discharge_self,
        direct_kwh=float(np.sum(direct_self)),
        pv_kwh=pv_self_total,
    )
    dynamic_self = _scenario(
        "dynamic_self",
        "Dynamisch (Eigenverbrauch)",
        import_self,
        export_self,
        dyn_price,
        dyn_feed,
        discharge_self,
        base_fee_eur=base_fee,
        direct_kwh=float(np.sum(direct_self)),
        pv_kwh=pv_self_total,
    )

    # Preisoptimiert: optional das E-Auto in die günstigsten Stunden legen.
    optimized_ev = None if ev_load is None else np.asarray(ev_load, dtype=float)
    if (
        optimized_ev is not None
        and bool(getattr(ev_config, "cheapest_hours", False))
    ):
        optimized_ev = optimise_ev_charging(
            pd.Series(optimized_ev, index=times),
            dyn_price,
            times=times,
            timezone_name=timezone,
            plugged_from=str(getattr(ev_config, "plugged_from", "18:00") or "18:00"),
            plugged_to=str(getattr(ev_config, "plugged_to", "07:00") or "07:00"),
            charger_kw=float(getattr(ev_config, "charger_kw", 11.0) or 11.0),
            pv_surplus_kwh=np.maximum(
                0.0, np.asarray(pv, dtype=float) - (np.asarray(load, dtype=float) - np.asarray(ev_load, dtype=float))
            ),
        ).to_numpy(dtype=float)
    optimized_load = np.asarray(load, dtype=float).copy()
    if ev_load is not None and optimized_ev is not None:
        optimized_load = optimized_load - np.asarray(ev_load, dtype=float) + optimized_ev
    optimized = _dispatch_price_optimized(
        pv,
        optimized_load,
        capacity,
        params,
        dyn_price,
        times,
        timezone,
        strategy=strategy,
        ev_load=optimized_ev,
    )
    wear_ct = max(0.0, float(getattr(strategy, "battery_wear_ct_kwh", 3.0)))
    wear_cost = optimized["grid_charge"] * wear_ct / 100.0
    dynamic_opt = _scenario(
        "dynamic_optimized",
        "Dynamisch (preisoptimiert)",
        optimized["series"]["import"],
        optimized["series"]["export"],
        dyn_price,
        dyn_feed,
        optimized["series"]["discharge"],
        base_fee_eur=base_fee,
        wear_cost_eur=wear_cost,
        grid_charge_kwh=optimized["grid_charge"],
        direct_kwh=optimized["direct"],
        pv_kwh=optimized["pv"],
    )

    scenarios = [fixed, dynamic_self, dynamic_opt]
    advantage = float(fixed["annual_cost_eur"] - dynamic_opt["annual_cost_eur"])
    advantage_self = float(fixed["annual_cost_eur"] - dynamic_self["annual_cost_eur"])
    arbitrage = float(dynamic_self["annual_cost_eur"] - dynamic_opt["annual_cost_eur"])

    # Monatsvergleich für den ehrlichen Winter-/Sommerhinweis.
    months = local.month.to_numpy()
    fixed_hourly = import_self * float(tariff.retail_ct_kwh) / 100.0 - export_self * fixed_feed / 100.0
    opt_hourly = (
        optimized["series"]["import"] * dyn_price / 100.0
        - optimized["series"]["export"] * dyn_feed / 100.0
    )
    monthly_savings = []
    for month in range(1, 13):
        mask = months == month
        monthly_savings.append(
            {
                "month": month,
                "savings_eur": round(float(np.sum(fixed_hourly[mask] - opt_hourly[mask])), 1),
            }
        )
    winter_savings = sum(
        item["savings_eur"] for item in monthly_savings if item["month"] in (11, 12, 1, 2, 3)
    )
    summer_savings = sum(
        item["savings_eur"] for item in monthly_savings if item["month"] in (5, 6, 7, 8, 9)
    )

    # Typischer Wintertag: Tag mit der Last am nächsten am Winter-Median.
    winter_mask = np.isin(months, [11, 12, 1, 2, 3])
    winter_day = None
    if winter_mask.any():
        day_load = pd.Series(optimized_load, index=local).groupby(local.normalize()).sum()
        winter_days = [day for day in day_load.index if day.month in (11, 12, 1, 2, 3)]
        if winter_days:
            median_load = float(np.median([day_load[day] for day in winter_days]))
            chosen = min(winter_days, key=lambda day: abs(float(day_load[day]) - median_load))
            mask = np.asarray(local.normalize() == chosen, dtype=bool)
            positions = np.where(mask)[0]
            if len(positions) >= 20:
                winter_day = {
                    "date": chosen.date().isoformat(),
                    "hours": [int(hour) for hour in local.hour[positions]],
                    "price_ct_kwh": [round(float(dyn_price[pos]), 2) for pos in positions],
                    "exchange_ct_kwh": [round(float(exchange[pos]), 2) for pos in positions],
                    "pv_kwh": [round(float(pv[pos]), 2) for pos in positions],
                    "load_kwh": [round(float(optimized_load[pos]), 2) for pos in positions],
                    "import_kwh": [round(float(optimized["series"]["import"][pos]), 2) for pos in positions],
                    "grid_charge_kwh": [round(float(optimized["series"]["grid_charge"][pos]), 2) for pos in positions],
                    "soc": [round(float(optimized["series"]["soc"][pos]), 3) for pos in positions],
                    "ev_kwh": [round(float(optimized["series"]["ev"][pos]), 2) for pos in positions],
                }

    ev_active = bool(
        ev_config is not None
        and (bool(getattr(ev_config, "present", False)) or bool(getattr(ev_config, "planned", False)))
    )
    ev_sources = {
        "pv_direct_kwh": round(optimized["ev_direct_pv"], 1),
        "battery_pv_kwh": round(optimized["ev_battery_pv"], 1),
        "battery_grid_kwh": round(optimized["ev_battery_grid"], 1),
        "grid_kwh": round(optimized["ev_grid"], 1),
        "pv_share": round(
            (optimized["ev_direct_pv"] + optimized["ev_battery_pv"])
            / max(optimized["ev_direct_pv"] + optimized["ev_battery_pv"]
                  + optimized["ev_battery_grid"] + optimized["ev_grid"], 1e-9),
            3,
        ),
    }

    warnings: list[str] = []
    if price_series.is_fallback:
        warnings.extend(price_series.warnings)
    if advantage < 0:
        warnings.append(
            "Der dynamische Tarif ist unter diesen Annahmen teurer als dein Festpreis. "
            "Das kann bei hohen Aufschlägen, niedriger Einspeisung oder ohne E-Auto passieren."
        )
    elif advantage < 50:
        warnings.append(
            f"Der Vorteil ist klein (ca. {_de_number(advantage, 0)} €/Jahr, unter 50 €). "
            "Ob sich der Wechsel lohnt, hängt von deinem echten Tarif und deinem Verbrauch ab."
        )
    if arbitrage < wear_cost + 1e-9 and optimized["grid_charge"] > 0:
        warnings.append(
            "Der Akku-Verschleiß frisst den Vorteil des Netzvorldadens auf. "
            "Ohne günstige Preisdifferenz besser beim Eigenverbrauch bleiben."
        )
    if optimized["grid_charge"] > 0 and not ev_active and capacity > 0:
        warnings.append(
            "Der Netzbezug steigt durch das Vorladen, dafür sinken die Kosten in den teuren "
            "Stunden. Die Jahreskosten unten sind die entscheidende Zahl, nicht der Netzbezug."
        )

    if advantage > 50:
        summary = (
            f"Der dynamische Tarif spart unter deinen Annahmen ca. "
            f"{_de_number(advantage, 0)} €/Jahr gegenüber dem Festpreis. "
        )
    elif advantage > 0:
        summary = (
            "Der dynamische Tarif bringt nur einen kleinen Vorteil von unter 50 €/Jahr. "
        )
    else:
        summary = "Der dynamische Tarif bringt unter diesen Annahmen keinen Vorteil. "
    if winter_savings > summer_savings:
        summary += "Der größte Teil kommt aus dem Winter. "
    if ev_active:
        summary += "Das E-Auto verstärkt den Effekt, weil es abends und nachts lädt. "

    return {
        "enabled": True,
        "country": price_series.country,
        "zone": price_series.zone,
        "source": price_series.source,
        "attribution": price_series.attribution,
        "reference_period": price_series.reference_period,
        "is_fallback": price_series.is_fallback,
        "mean_exchange_ct_kwh": round(price_series.mean_ct_kwh, 2),
        "assumptions": {
            "markup_ct_kwh": round(float(tariff.dynamic_markup_ct_kwh), 2),
            "vat_pct": round(float(tariff.dynamic_vat_pct), 1),
            "grid_fees_ct_kwh": round(float(tariff.dynamic_grid_fees_ct_kwh), 2),
            "base_fee_eur_month": round(float(tariff.dynamic_base_fee_eur_month), 2),
            "feed_in_deduction_ct_kwh": round(float(tariff.feed_in_deduction_ct_kwh), 2),
            "feed_in_allow_negative": bool(tariff.feed_in_allow_negative),
            "battery_wear_ct_kwh": round(wear_ct, 2),
            "roundtrip_efficiency": round(
                float(getattr(strategy, "roundtrip_efficiency", 0.90)), 3
            ),
            "horizon_hours": int(getattr(strategy, "horizon_hours", 36) or 36),
        },
        "scenarios": scenarios,
        "savings_vs_fixed_eur": round(advantage, 0),
        "savings_dynamic_self_eur": round(advantage_self, 0),
        "savings_optimized_vs_self_eur": round(arbitrage, 0),
        "wear_cost_eur": round(wear_cost, 0),
        "winter_savings_eur": round(winter_savings, 0),
        "summer_savings_eur": round(summer_savings, 0),
        "monthly_savings": monthly_savings,
        "ev_sources": ev_sources if ev_active else None,
        "winter_day": winter_day,
        "warnings": warnings,
        "summary": summary,
        "worth_it": bool(advantage > 50),
        "small_advantage": bool(0 < advantage < 50),
        "note": (
            "Die Variantenempfehlung oben rechnet weiter mit dem Festpreis. "
            "Dieser Block vergleicht zusätzlich den dynamischen Tarif für dieselbe Anlage."
        ),
    }


def _hot_water_spec(
    profile: Any | None,
    solar_heat_kwh: np.ndarray | None = None,
    *,
    times: pd.DatetimeIndex | None = None,
    timezone: str = "Europe/Vienna",
) -> dict[str, Any] | None:
    """Turn a hot-water profile/dict into the dispatch specification.

    With ``times`` the solar-thermal forecast is grouped per local day.  The
    dispatch then keeps enough tank space free for the remaining collectors
    that day and lets the PV heating rod start only after 14:00 on days with
    significant solar yield.  This is a documented planning assumption: in
    reality solar thermal has priority over the electric rod.
    """

    if profile is None:
        return None
    get = (lambda key, default=None: profile.get(key, default)) if isinstance(profile, dict) else (
        lambda key, default=None: getattr(profile, key, default)
    )
    demand = get("demand_kwh")
    if demand is None:
        return None
    demand_array = np.asarray(demand, dtype=float)
    if (
        float(demand_array.sum()) <= 0
        and str(get("device", "none") or "none") == "none"
        and not bool(get("solar_thermal_enabled", False))
    ):
        return None
    solar_array = (
        np.zeros(len(demand_array), dtype=float)
        if solar_heat_kwh is None
        else np.asarray(solar_heat_kwh, dtype=float)
    )
    if len(solar_array) != len(demand_array):
        raise ValueError("solar_heat_kwh and hot-water demand must have the same length")
    spec = {
        "demand_kwh": demand_array,
        "tank_kwh": max(0.0, float(get("tank_kwh", 0.0) or 0.0)),
        "loss_kwh_hour": max(0.0, float(get("storage_loss_kwh_day", 0.0) or 0.0)) / 24.0,
        "electric_kw": max(0.0, float(get("electric_kw", 0.0) or 0.0)),
        "cop": max(1.0, float(get("cop", 1.0) or 1.0)),
        "priority": str(get("priority", "battery_first") or "battery_first"),
        "solar_heat_kwh": np.maximum(0.0, solar_array),
    }
    # Pufferspeicher: thermal capacity for DHW and (optionally) heating.  For
    # the previous boiler these keys are absent and the dispatch is unchanged.
    buffer_mode = bool(get("buffer_mode", False))
    if buffer_mode:
        heating = get("buffer_heating_series_kwh", None)
        heating_array = (
            np.zeros(len(demand_array), dtype=float)
            if heating is None
            else np.asarray(heating, dtype=float)
        )
        if len(heating_array) != len(demand_array):
            raise ValueError("buffer heating demand and hot-water demand must have the same length")
        spec["buffer_mode"] = True
        spec["heating_kwh"] = np.maximum(0.0, heating_array)
        spec["ww_tank_kwh"] = min(
            max(0.0, float(get("ww_tank_kwh", spec["tank_kwh"]) or 0.0)),
            spec["tank_kwh"],
        )
        spec["heating_efficiency"] = max(
            0.3, min(1.0, float(get("heating_efficiency", 1.0) or 1.0))
        )
    else:
        spec["buffer_mode"] = False
        spec["heating_kwh"] = np.zeros(len(demand_array), dtype=float)
        spec["ww_tank_kwh"] = spec["tank_kwh"]
        spec["heating_efficiency"] = 1.0
    if times is not None and len(times) == len(solar_array):
        local = (
            times.tz_convert(timezone)
            if times.tz is not None
            else times.tz_localize(timezone)
        )
        day_codes = local.normalize().asi8
        hours = local.hour.to_numpy(dtype=float) + local.minute.to_numpy(dtype=float) / 60.0
        remaining = np.zeros(len(solar_array), dtype=float)
        strong = np.zeros(len(solar_array), dtype=bool)
        threshold = max(
            SOLAR_THERMAL_STRONG_DAY_MIN_KWH,
            SOLAR_THERMAL_STRONG_DAY_TANK_SHARE * float(spec["tank_kwh"]),
        )
        days = list(np.unique(day_codes))
        daily_totals = {
            day: float(
                np.maximum(
                    0.0,
                    np.asarray(solar_array)[np.where(day_codes == day)[0]],
                    dtype=float,
                ).sum()
            )
            for day in days
        }
        for position, day in enumerate(days):
            index = np.where(day_codes == day)[0]
            values = np.maximum(0.0, np.asarray(solar_array)[index], dtype=float)
            # Solar heat still expected today plus tomorrow.  Keeping this
            # space free prevents the electric rod from filling the tank before
            # the collectors get warm – also across midnight.
            next_total = (
                daily_totals[days[position + 1]]
                if position + 1 < len(days)
                else 0.0
            )
            remaining[index] = np.cumsum(values[::-1])[::-1] + next_total
            strong[index] = float(values.sum()) >= threshold
        spec["solar_remaining_kwh"] = remaining
        spec["solar_strong_day"] = strong
        spec["local_hour"] = hours
        season_from = getattr(profile, "heating_season_from", None)
        season_to = getattr(profile, "heating_season_to", None)
        if season_from and season_to:
            day_mask = heating_season_mask_doy((str(season_from), str(season_to)))
            doy = np.minimum(local.day_of_year.to_numpy(), 365) - 1
            spec["heating_season"] = day_mask[doy]
    return spec


def _monthly_balance(
    times: pd.DatetimeIndex,
    pv: np.ndarray,
    load: np.ndarray,
    detail: dict[str, Any],
    timezone: str,
) -> list[dict[str, Any]]:
    local = times.tz_convert(timezone) if times.tz is not None else times.tz_localize(timezone)
    months = local.month.to_numpy()
    rows: list[dict[str, Any]] = []
    series = detail["series"]
    soc = series["soc"][:, 0] if series.get("soc") is not None and len(series["soc"]) else np.zeros(len(times))
    has_dhw = "dhw_demand" in series and len(series["dhw_demand"])
    for month in range(1, 13):
        mask = months == month
        if not mask.any():
            rows.append(
                {
                    "month": month,
                    "pv_kwh": 0.0,
                    "load_kwh": 0.0,
                    "import_kwh": 0.0,
                    "export_kwh": 0.0,
                    "autarky": 0.0,
                    "soc_end": 0.0,
                    "dhw_demand_kwh": 0.0,
                    "dhw_pv_kwh": 0.0,
                    "dhw_solar_kwh": 0.0,
                    "dhw_boiler_kwh": 0.0,
                    "dhw_pv_electric_kwh": 0.0,
                    "dhw_heating_demand_kwh": 0.0,
                    "dhw_heat_pv_kwh": 0.0,
                    "dhw_heat_solar_kwh": 0.0,
                    "dhw_heat_boiler_kwh": 0.0,
                    "dhw_loss_kwh": 0.0,
                }
            )
            continue
        pv_m = float(np.sum(pv[mask]))
        load_m = float(np.sum(load[mask]))
        import_m = float(np.sum(series["import"][mask, 0]))
        export_m = float(np.sum(series["export"][mask, 0]))
        row = {
            "month": month,
            "pv_kwh": round(pv_m, 1),
            "load_kwh": round(load_m, 1),
            "import_kwh": round(import_m, 1),
            "export_kwh": round(export_m, 1),
            "autarky": round(1.0 - import_m / load_m, 3) if load_m > 0 else 0.0,
            "soc_end": round(float(soc[mask][-1]) if len(soc[mask]) else 0.0, 3),
        }
        if has_dhw:
            row["dhw_demand_kwh"] = round(float(np.sum(series["dhw_demand"][mask, 0])), 1)
            row["dhw_pv_kwh"] = round(float(np.sum(series["dhw_pv_heat"][mask, 0])), 1)
            row["dhw_solar_kwh"] = round(float(np.sum(series["dhw_solar_heat"][mask, 0])), 1)
            row["dhw_boiler_kwh"] = round(float(np.sum(series["dhw_boiler_heat"][mask, 0])), 1)
            row["dhw_pv_electric_kwh"] = round(float(np.sum(series["dhw_pv_electric"][mask, 0])), 1)
            if "dhw_heating_demand" in series:
                row["dhw_heating_demand_kwh"] = round(
                    float(np.sum(series["dhw_heating_demand"][mask, 0])), 1
                )
                row["dhw_heat_pv_kwh"] = round(
                    float(np.sum(series["dhw_heat_pv_heat"][mask, 0])), 1
                )
                row["dhw_heat_solar_kwh"] = round(
                    float(np.sum(series["dhw_heat_solar_heat"][mask, 0])), 1
                )
                row["dhw_heat_boiler_kwh"] = round(
                    float(np.sum(series["dhw_heat_boiler_heat"][mask, 0])), 1
                )
            if "dhw_loss" in series:
                row["dhw_loss_kwh"] = round(float(np.sum(series["dhw_loss"][mask, 0])), 1)
        rows.append(row)
    return rows


def _economics(
    pv_kwp: float,
    battery_kwh: float,
    totals: dict[str, float],
    *,
    defaults: dict[str, Any],
    assumptions: dict[str, float],
    tariff: Any,
    capex_pv_override: float | None = None,
    capex_battery_override: float | None = None,
    hot_water: dict[str, Any] | None = None,
    mobility: dict[str, Any] | None = None,
    heat_pump: dict[str, Any] | None = None,
    fixed_cost_override: float | None = None,
    capex_extra_eur: float = 0.0,
    existing_revenue_kwh: float = 0.0,
    existing_tariff_eur_kwh: float | None = None,
    existing_until_year: int | None = None,
    reference_year: int | None = None,
    suppress_standard_feed_in: bool = False,
    extra_replacement_eur: float = 0.0,
    extra_replacement_year: int | None = None,
    curtail_kwh: float = 0.0,
    curtail_value_eur_kwh: float | None = None,
    feed_in_limit_kw: float | None = None,
) -> dict[str, Any]:
    """CAPEX, subsidy and two cashflow views for one configuration.

    View (a) ``pv_only`` is the previous calculation: electricity with versus
    without PV, including real PV hot-water use.  View (b) ``total_package``
    adds the fuel and maintenance saving compared with the combustion car.
    The extra cost of the electric car is only included when the user entered
    it; otherwise the car purchase is explicitly *not* part of the view.
    ``heat_pump`` optionally adds the fuel cost that a planned heat pump
    replaces; it is only part of view (b), view (a) treats the heat pump as
    a pure load.
    """

    capex_pv_rate = float(capex_pv_override if capex_pv_override is not None else defaults["capex_pv_eur_kwp"])
    capex_pv_rate *= installer_size_factor(
        pv_kwp, float(defaults.get("capex_pv_size_exponent", 0.0) or 0.0)
    )
    capex_battery_rate = float(
        capex_battery_override if capex_battery_override is not None else defaults["capex_battery_eur_kwh"]
    )
    fixed = (
        max(0.0, float(fixed_cost_override))
        if fixed_cost_override is not None
        else float(defaults.get("fixed_cost_eur") or 0.0)
    )
    capex_pv = pv_kwp * capex_pv_rate
    capex_battery = battery_kwh * capex_battery_rate
    extra_cost = max(0.0, float(capex_extra_eur or 0.0))
    hot_water_capex = max(0.0, float((hot_water or {}).get("investment_eur") or 0.0))
    ev_extra_cost = max(0.0, float((mobility or {}).get("extra_cost_eur") or 0.0))
    capex_base = capex_pv + capex_battery + fixed + extra_cost
    capex_pv_only = capex_base + hot_water_capex
    capex_total = capex_pv_only + ev_extra_cost
    subsidy_info = _subsidy(pv_kwp, battery_kwh, capex_pv, capex_battery, defaults)
    subsidy = float(subsidy_info["amount_eur"])
    capex_net_pv = max(0.0, capex_pv_only - subsidy)
    capex_net_total = max(0.0, capex_total - subsidy)

    direct = float(totals["direct"])
    discharge = float(totals["discharge"])
    pv_kwh = float(totals["pv"])
    export = float(totals["export"])
    limit_pct = min(100.0, max(0.0, float(defaults.get("feed_in_limit_pct", 100.0))))
    export_limited = min(export, pv_kwh * limit_pct / 100.0) if pv_kwh > 0 else 0.0
    if suppress_standard_feed_in:
        # Full-feed plants are paid through their own tariff below; their
        # electricity must not additionally earn the standard feed-in tariff.
        export_limited = 0.0
    curtail = max(0.0, export - export_limited)
    # Additional curtailment from the explicit hourly feed-in limit set by the
    # user (kWh lost because the grid connection may not take more).
    limit_curtail = max(0.0, float(curtail_kwh or 0.0))
    extra_replacement = max(0.0, float(extra_replacement_eur or 0.0))
    replacement_year_extra = (
        max(1, int(extra_replacement_year))
        if extra_replacement_year is not None and extra_replacement > 0
        else None
    )
    retail = max(0.0, float(getattr(tariff, "retail_ct_kwh", 28.0))) / 100.0
    feed_in = max(0.0, float(getattr(tariff, "feed_in_ct_kwh", 8.0))) / 100.0
    curtail_rate = (
        max(0.0, float(curtail_value_eur_kwh))
        if curtail_value_eur_kwh is not None
        else feed_in
    )
    curtail_loss_eur = limit_curtail * curtail_rate
    retail_escalation = float(getattr(tariff, "price_escalation_pct", 2.0)) / 100.0
    feed_escalation = float(getattr(tariff, "feed_in_escalation_pct", 0.0)) / 100.0
    fuel_escalation = float(getattr(tariff, "fuel_price_escalation_pct", 2.0)) / 100.0
    reference = int(reference_year if reference_year is not None else DEFAULTS_YEAR)
    existing_kwh = max(0.0, float(existing_revenue_kwh or 0.0))
    existing_rate = (
        max(0.0, float(existing_tariff_eur_kwh))
        if existing_tariff_eur_kwh is not None
        else None
    )

    pv_degradation = float(assumptions.get("pv_degradation_pct", defaults["pv_degradation_pct"])) / 100.0
    battery_degradation = float(
        assumptions.get("battery_degradation_pct", defaults["battery_degradation_pct"])
    ) / 100.0
    horizon = int(assumptions.get("horizon_years", defaults["horizon_years"]))
    discount = float(assumptions.get("discount_rate_pct", defaults["discount_rate_pct"])) / 100.0
    om_pct = float(assumptions.get("om_pct", defaults["om_pct_capex"])) / 100.0
    replacement_year = int(defaults.get("replacement_year", 15))
    inverter_share = float(defaults.get("inverter_replacement_share", 0.15))
    battery_share = float(defaults.get("battery_replacement_share", 0.50))

    hot_water_saving = max(0.0, float((hot_water or {}).get("savings_eur") or 0.0))
    heat_pump_fuel_saving = max(
        0.0, float((heat_pump or {}).get("fuel_savings_eur") or 0.0)
    )
    mobility_fuel = max(0.0, float((mobility or {}).get("fuel_cost_eur") or 0.0))
    mobility_maintenance = float((mobility or {}).get("maintenance_eur") or 0.0)
    # Ladekosten des E-Autos ohne PV (Basis der Sicht b): Zuhause zum Netzpreis,
    # unterwegs zum öffentlichen Ladepreis. Der PV-Vorteil beim Zuhause-Laden
    # steckt bereits in den Stromersparnissen der Sicht (a).
    ev_home_kwh = max(0.0, float((mobility or {}).get("ev_home_kwh") or 0.0))
    ev_away_cost = max(0.0, float((mobility or {}).get("ev_away_cost_eur") or 0.0))

    cashflows_pv: list[float] = []
    cashflows_total: list[float] = []
    for year in range(1, horizon + 1):
        pv_factor = (1.0 - pv_degradation) ** (year - 1)
        battery_factor = (1.0 - battery_degradation) ** max(0, year - 1)
        retail_t = retail * (1.0 + retail_escalation) ** (year - 1)
        feed_t = feed_in * (1.0 + feed_escalation) ** (year - 1)
        fuel_t = (1.0 + fuel_escalation) ** (year - 1)
        savings = (
            direct * pv_factor * retail_t
            + discharge * battery_factor * retail_t
            + export_limited * pv_factor * feed_t
            + hot_water_saving * fuel_t
        )
        if existing_kwh > 0:
            # Full-feed tariff until the entered year, afterwards the standard
            # feed-in tariff of the country (market value / EEG / OeMAG).
            still_special = (
                existing_until_year is None
                or reference + (year - 1) <= int(existing_until_year)
            )
            rate = (
                existing_rate
                if still_special and existing_rate is not None
                else feed_t
            )
            savings += existing_kwh * pv_factor * rate
        opex = om_pct * capex_pv_only
        replacement = 0.0
        if year == replacement_year:
            replacement = inverter_share * capex_pv + battery_share * capex_battery
        if replacement_year_extra is not None and year == replacement_year_extra:
            replacement += extra_replacement
        cashflow_pv = savings - opex - replacement
        cashflows_pv.append(cashflow_pv)
        charging_cost_t = ev_home_kwh * retail_t + ev_away_cost * (1.0 + retail_escalation) ** (year - 1)
        cashflows_total.append(
            cashflow_pv
            + mobility_fuel * fuel_t
            + mobility_maintenance
            - charging_cost_t
            + heat_pump_fuel_saving * fuel_t
        )

    def _npv_payback(net_capex: float, cashflows: list[float]) -> tuple[float, float | None]:
        npv = -net_capex + sum(
            cashflow / (1.0 + discount) ** year for year, cashflow in enumerate(cashflows, start=1)
        )
        cumulative = 0.0
        payback: float | None = None
        for year, cashflow in enumerate(cashflows, start=1):
            previous = cumulative
            cumulative += cashflow
            if payback is None and cumulative >= net_capex:
                payback = float(year - 1) + (net_capex - previous) / max(cashflow, 1e-9)
                payback = max(0.0, min(float(horizon), payback))
        return npv, payback

    npv_pv, payback_pv = _npv_payback(capex_net_pv, cashflows_pv)
    npv_total, payback_total = _npv_payback(capex_net_total, cashflows_total)
    year1_pv = cashflows_pv[0] if cashflows_pv else 0.0
    year1_total = cashflows_total[0] if cashflows_total else 0.0
    # "Jährlicher Vorteil" is the operating saving, not a one-off replacement.
    if replacement_year == 1:
        year1_pv += inverter_share * capex_pv + battery_share * capex_battery
        year1_total += inverter_share * capex_pv + battery_share * capex_battery
    if replacement_year_extra == 1:
        year1_pv += extra_replacement
        year1_total += extra_replacement
    return {
        "capex_eur": round(capex_pv_only, 0),
        "capex_pv_eur": round(capex_pv, 0),
        "capex_battery_eur": round(capex_battery, 0),
        "fixed_cost_eur": round(fixed, 0),
        "hot_water_capex_eur": round(hot_water_capex, 0),
        "ev_extra_cost_eur": round(ev_extra_cost, 0),
        "subsidy_eur": round(subsidy, 0),
        "subsidy_detail": subsidy_info,
        "capex_net_eur": round(capex_net_pv, 0),
        "annual_savings_eur": round(year1_pv, 0),
        "npv_eur": round(npv_pv, 0),
        "payback_years": None if payback_pv is None else round(payback_pv, 1),
        "horizon_years": horizon,
        "discount_rate_pct": round(discount * 100.0, 2),
        "export_revenue_kwh": round(export_limited, 1),
        "curtailed_kwh": round(curtail, 1),
        "curtailed_by_feed_in_limit_kwh": round(limit_curtail, 1),
        "curtailment_loss_eur": round(curtail_loss_eur, 0),
        "feed_in_limit_kw": (
            None if feed_in_limit_kw is None else round(max(0.0, float(feed_in_limit_kw)), 2)
        ),
        "extra_replacement_eur": round(extra_replacement, 0),
        "extra_replacement_year": replacement_year_extra,
        "om_eur_year": round(om_pct * capex_pv_only, 0),
        "capex_extra_eur": round(extra_cost, 0),
        "existing_feed_in_eur": round(
            existing_kwh
            * (
                existing_rate
                if existing_rate is not None
                else feed_in
            ),
            0,
        ),
        "cashflows_pv": [round(float(value), 0) for value in cashflows_pv],
        "pv_only": {
            "capex_eur": round(capex_pv_only, 0),
            "capex_net_eur": round(capex_net_pv, 0),
            "annual_savings_eur": round(year1_pv, 0),
            "npv_eur": round(npv_pv, 0),
            "payback_years": None if payback_pv is None else round(payback_pv, 1),
            "hot_water_savings_eur": round(hot_water_saving, 0),
        },
        "total_package": {
            "capex_eur": round(capex_total, 0),
            "capex_net_eur": round(capex_net_total, 0),
            "annual_savings_eur": round(year1_total, 0),
            "npv_eur": round(npv_total, 0),
            "payback_years": None if payback_total is None else round(payback_total, 1),
            "mobility_savings_eur": round(
                mobility_fuel + mobility_maintenance - ev_home_kwh * retail - ev_away_cost, 0
            ),
            "fuel_cost_eur": round(mobility_fuel, 0),
            "ev_charging_cost_without_pv_eur": round(ev_home_kwh * retail + ev_away_cost, 0),
            "ev_extra_cost_eur": round(ev_extra_cost, 0),
            "hot_water_savings_eur": round(hot_water_saving, 0),
            "heat_pump_savings_eur": round(heat_pump_fuel_saving, 0),
        },
    }


# Öffentliches Laden (AC/DC-Mix), Annahme Stand Nov. 2026 – im Ergebnis als Annahme gekennzeichnet.
PUBLIC_CHARGING_EUR_KWH_DEFAULT = 0.50


def _mobility_savings(energy: EnergyDemand, tariff: Any, defaults: dict[str, Any]) -> dict[str, Any]:
    """Fuel and maintenance saving compared with the combustion car."""

    ev = energy.ev
    fuel = str(getattr(ev, "fuel", "none") or "none")
    active = bool(getattr(ev, "present", False) or getattr(ev, "planned", False))
    count = max(0, int(getattr(ev, "count", 1) or 0))
    km = max(0.0, float(getattr(ev, "km_per_year", 0) or 0.0)) * count
    if fuel == "diesel":
        default_consumption = 6.0
        default_price = float(defaults.get("fuel_diesel_eur_l", 2.0))
        label = "Diesel"
    elif fuel == "petrol":
        default_consumption = 7.0
        default_price = float(defaults.get("fuel_petrol_eur_l", 1.85))
        label = "Benzin"
    else:
        default_consumption = 0.0
        default_price = 0.0
        label = "kein Kraftstoff (schon elektrisch)"

    consumption = getattr(ev, "fuel_consumption_l_per_100km", None)
    consumption = float(consumption) if consumption is not None else default_consumption
    price = getattr(ev, "fuel_price_eur_per_l", None)
    price = float(price) if price is not None else default_price
    liters = km * max(0.0, consumption) / 100.0 if fuel in ("diesel", "petrol") and active else 0.0
    fuel_cost = liters * max(0.0, price)
    maintenance = float(getattr(ev, "maintenance_difference_eur_year", 0.0) or 0.0) if active else 0.0
    extra_cost = getattr(ev, "extra_cost_eur", None)
    extra_cost_value = max(0.0, float(extra_cost)) if extra_cost is not None else 0.0
    escalation = float(getattr(tariff, "fuel_price_escalation_pct", 2.0) or 0.0)
    return {
        "active": active,
        "fuel": fuel,
        "fuel_label": label,
        "count": count,
        "km_per_year": round(km, 0),
        "consumption_l_per_100km": round(max(0.0, consumption), 2),
        "fuel_price_eur_per_l": round(max(0.0, price), 3),
        "fuel_liters_year": round(liters, 1),
        "fuel_cost_eur": round(fuel_cost, 0),
        "maintenance_eur": round(maintenance, 0),
        "savings_eur": round(fuel_cost + maintenance, 0),
        "extra_cost_eur": round(extra_cost_value, 0),
        "extra_cost_entered": extra_cost is not None,
        "fuel_price_escalation_pct": round(escalation, 2),
        "note": (
            "Die Anschaffung des E-Autos ist in Sicht (b) nicht enthalten, "
            "außer du trägst einen Mehrpreis gegenüber dem Verbrenner ein."
            if extra_cost is None
            else "Der eingetragene Mehrpreis des E-Autos wird in Sicht (b) als Investition berücksichtigt."
        ),
    }


def _hot_water_annual(
    profile: Any,
    totals: dict[str, Any],
    defaults: dict[str, Any],
    tariff: Any,
) -> dict[str, Any]:
    """Annual hot-water KPIs from the dispatch totals of one configuration."""

    def _value(key: str, default: float = 0.0) -> float:
        if isinstance(totals, dict):
            value = totals.get(key)
            if value is None and key.startswith("dhw_"):
                value = totals.get(key[4:], default)
        else:
            value = getattr(totals, key, default)
        try:
            if isinstance(value, np.ndarray):
                return float(np.sum(value))
            return float(value)
        except (TypeError, ValueError):
            return float(default)

    demand = _value("dhw_demand")
    pv_heat = _value("dhw_pv_heat")
    pv_heat_hs = min(pv_heat, max(0.0, _value("dhw_pv_heat_hs")))
    solar_heat = _value("dhw_solar_heat")
    solar_input = _value("dhw_solar_input")
    solar_dumped = _value("dhw_solar_dumped")
    boiler_heat = _value("dhw_boiler_heat")
    pv_electric = _value("dhw_pv_electric")
    loss = _value("dhw_loss")
    heating_demand = _value("dhw_heating_demand")
    heating_pv_heat = _value("dhw_heat_pv_heat")
    heating_solar_heat = _value("dhw_heat_solar_heat")
    heating_boiler_heat = _value("dhw_heat_boiler_heat")
    pv_heat_input = _value("dhw_heat_input")
    tank_start = _value("dhw_tank_start")
    tank_end = _value("dhw_tank_end")
    source = str(getattr(profile, "source", "none") or "none")
    device = str(getattr(profile, "device", "none") or "none")
    solar_enabled = bool(getattr(profile, "solar_thermal_enabled", False))
    solar_area = max(0.0, float(getattr(profile, "solar_area_m2", 0.0) or 0.0))
    efficiency = max(0.2, min(1.0, float(getattr(profile, "boiler_efficiency", 1.0) or 1.0)))
    buffer_mode = bool(getattr(profile, "buffer_mode", False))
    heating_efficiency = max(
        0.3, min(1.0, float(getattr(profile, "heating_efficiency", 1.0) or 1.0))
    )
    buffer_volume = max(0.0, float(getattr(profile, "buffer_volume_l", 0.0) or 0.0))
    buffer_ww_capacity = max(
        0.0, float(getattr(profile, "buffer_ww_capacity_kwh", 0.0) or 0.0)
    )
    buffer_heating_capacity = max(
        0.0, float(getattr(profile, "buffer_heating_capacity_kwh", 0.0) or 0.0)
    )
    buffer_heating_enabled = bool(
        getattr(profile, "buffer_heating_enabled", False)
    )
    buffer_loss_day = max(
        0.0, float(getattr(profile, "buffer_loss_kwh_day", 0.0) or 0.0)
    )
    buffer_warning = str(getattr(profile, "buffer_warning", "") or "")
    feed_in = max(0.0, float(getattr(tariff, "feed_in_ct_kwh", 0.0))) / 100.0
    investment = getattr(profile, "investment_eur", None)
    if investment is None:
        if device == "heating_rod":
            investment = float(defaults.get("capex_heating_rod_eur", 400.0))
        elif device == "heat_pump":
            investment = float(defaults.get("capex_hw_heat_pump_eur", 2500.0))
        else:
            investment = 0.0
    investment = max(0.0, float(investment))

    heating_value = getattr(profile, "heating_value_kwh_per_unit", None)
    fuel_price = getattr(profile, "fuel_price_eur_per_unit", None)
    unit = str(getattr(profile, "fuel_unit", "kWh") or "kWh")
    unit_label = str(getattr(profile, "fuel_unit_label", "kWh") or "kWh")
    label = str(getattr(profile, "fuel_label", "kein Brennstoff") or "kein Brennstoff")

    fuel_kwh = 0.0
    fuel_units = 0.0
    fuel_cost = 0.0
    if source in ("pellets", "woodchips", "logwood", "oil", "gas", "district", "electric"):
        # Heating operation of a buffer has no summer part-load losses, so the
        # replaced heating fuel uses the annual utilisation rate.  The DHW part
        # keeps the configured summer efficiency (unchanged for boilers).
        # In der Heizperiode läuft der Kessel ohnehin: PV-Warmwasser ersetzt
        # dort Brennstoff zum Jahresnutzungsgrad.  Außerhalb kann der Kessel
        # ganz aus bleiben – dort zählt der reale Sommer-Wirkungsgrad
        # (inkl. Bereitschaftsverlusten, aus dem Sommerverbrauch).
        season_efficiency = max(
            efficiency,
            min(1.0, float(getattr(profile, "heating_season_efficiency", efficiency) or efficiency)),
        )
        fuel_kwh = (pv_heat - pv_heat_hs) / efficiency + pv_heat_hs / season_efficiency
        if buffer_mode and heating_pv_heat > 0:
            fuel_kwh += heating_pv_heat / max(1e-9, heating_efficiency)
        if source in ("gas", "district", "electric"):
            fuel_units = fuel_kwh
            if fuel_price is None:
                if source == "gas":
                    fuel_price = float(defaults.get("gas_eur_kwh", 0.11))
                elif source == "district":
                    fuel_price = float(defaults.get("district_eur_kwh", 0.13))
                else:
                    fuel_price = max(
                        0.0, float(getattr(tariff, "retail_ct_kwh", 28.0))
                    ) / 100.0
        else:
            default_heating_value = {
                "pellets": PELLETS_KWH_PER_KG,
                "woodchips": WOODCHIPS_KWH_PER_SRM,
                "logwood": LOGWOOD_KWH_PER_RM,
                "oil": HEATING_OIL_KWH_PER_L,
            }[source]
            heating_value = (
                float(heating_value)
                if heating_value not in (None, 0)
                else default_heating_value
            )
            fuel_units = fuel_kwh / max(1e-9, heating_value)
            if fuel_price is None:
                fuel_price = {
                    "pellets": float(defaults.get("pellets_eur_t", 450.0)) / 1000.0,
                    "woodchips": float(defaults.get("woodchips_eur_srm", 35.0)),
                    "logwood": float(defaults.get("logwood_eur_rm", 110.0)),
                    "oil": float(defaults.get("oil_eur_l", 1.10)),
                }[source]
        fuel_cost = fuel_units * max(0.0, float(fuel_price or 0.0))

    # Fuel that the thermal collectors replace (informational only; the PV
    # economics keep the PV share, so nothing is counted twice).
    solar_fuel_kwh = 0.0
    solar_fuel_units = 0.0
    solar_fuel_cost = 0.0
    if (solar_heat + heating_solar_heat) > 0 and fuel_kwh > 1e-9:
        solar_fuel_kwh = solar_heat / efficiency
        if buffer_mode and heating_solar_heat > 0:
            solar_fuel_kwh += heating_solar_heat / max(1e-9, heating_efficiency)
        unit_per_kwh = fuel_units / fuel_kwh
        solar_fuel_units = solar_fuel_kwh * unit_per_kwh
        solar_fuel_cost = solar_fuel_units * max(0.0, float(fuel_price or 0.0))

    annual_fuel_kwh = max(0.0, float(getattr(profile, "fuel_annual_kwh", 0.0) or 0.0))
    useful_heat_kwh = max(0.0, float(getattr(profile, "useful_heat_kwh", 0.0) or 0.0))
    annual_quantity = getattr(profile, "annual_fuel_quantity", None)
    annual_efficiency = float(getattr(profile, "annual_efficiency", 1.0) or 1.0)
    summer_quantity = getattr(profile, "summer_fuel_quantity", None)
    summer_dhw_units = getattr(profile, "summer_fuel_dhw_units", None)
    summer_dhw_kwh = float(getattr(profile, "summer_fuel_dhw_kwh", 0.0) or 0.0)
    heating_kwh = max(0.0, float(getattr(profile, "heating_demand_kwh", 0.0) or 0.0))
    heating_includes_hot_water = bool(
        getattr(profile, "heating_includes_hot_water", True)
    )
    dhw_share = (
        demand / useful_heat_kwh
        if useful_heat_kwh > 0 and heating_includes_hot_water
        else 0.0
    )
    fuel_saved_pct = (
        fuel_kwh / annual_fuel_kwh
        if annual_fuel_kwh > 0 and heating_includes_hot_water
        else 0.0
    )
    total_pv_heat = pv_heat + heating_pv_heat
    total_demand = demand + heating_demand
    # Closed energy balance including the stored heat at the start/end:
    # demand = solar input + PV input + boiler − standby loss − Δtank.
    buffer_balance_error = (
        demand
        + heating_demand
        - (
            solar_input
            + pv_heat_input
            + boiler_heat
            + heating_boiler_heat
            - loss
            - (tank_end - tank_start)
        )
    )

    return {
        "configured": demand > 0 or device != "none" or solar_enabled,
        "source": source,
        "device": device,
        "demand_kwh": round(demand, 1),
        "pv_heat_kwh": round(pv_heat, 1),
        "pv_heat_dhw_kwh": round(pv_heat, 1),
        "pv_heat_heating_kwh": round(heating_pv_heat, 1),
        "pv_heat_total_kwh": round(total_pv_heat, 1),
        "pv_heat_total_share": (
            round(total_pv_heat / total_demand, 4) if total_demand > 0 else 0.0
        ),
        "solar_heat_kwh": round(solar_heat, 1),
        "solar_heat_heating_kwh": round(heating_solar_heat, 1),
        "solar_heat_total_kwh": round(solar_heat + heating_solar_heat, 1),
        "solar_input_kwh": round(solar_input, 1),
        "solar_dumped_kwh": round(solar_dumped, 1),
        # Collector yield that actually reached the tank (input minus heat
        # that did not fit).  This value is independent of the PV heating rod
        # and is therefore the fair "Solarertrag" for the plausibility check.
        "solar_yield_kwh": round(max(0.0, solar_input - solar_dumped), 1),
        "solar_yield_per_m2_kwh": (
            round(max(0.0, solar_input - solar_dumped) / solar_area, 1)
            if solar_area > 0
            else 0.0
        ),
        "solar_heat_per_m2_kwh": (
            round(solar_heat / solar_area, 1) if solar_area > 0 else 0.0
        ),
        "solar_share": round(solar_heat / demand, 4) if demand > 0 else 0.0,
        "solar_configured": bool(solar_enabled or solar_heat > 0),
        "solar_area_m2": round(solar_area, 2),
        "solar_summer_share": 0.0,
        "solar_winter_share": 0.0,
        "solar_summer_high": False,
        "solar_savings_eur": round(solar_fuel_cost, 0),
        "solar_fuel_saved_kwh": round(solar_fuel_kwh, 1),
        "solar_fuel_saved_units": round(solar_fuel_units, 1),
        "boiler_heat_kwh": round(boiler_heat, 1),
        "heating_boiler_heat_kwh": round(heating_boiler_heat, 1),
        "heating_demand_kwh": round(heating_demand, 1),
        "balance_error_kwh": round(demand - (pv_heat + solar_heat + boiler_heat), 2),
        "buffer_balance_error_kwh": round(buffer_balance_error, 2),
        "storage_kind": str(getattr(profile, "storage_kind", "boiler") or "boiler"),
        "buffer_mode": buffer_mode,
        "buffer_volume_l": round(buffer_volume, 0),
        "buffer_capacity_kwh": round(
            float(getattr(profile, "tank_kwh", 0.0) or 0.0), 1
        ),
        "buffer_ww_capacity_kwh": round(buffer_ww_capacity, 1),
        "buffer_heating_capacity_kwh": round(buffer_heating_capacity, 1),
        "buffer_heating_enabled": buffer_heating_enabled,
        "buffer_loss_kwh_day": round(buffer_loss_day, 2),
        "buffer_loss_kwh": round(loss, 1),
        "buffer_tank_start_kwh": round(tank_start, 1),
        "buffer_tank_end_kwh": round(tank_end, 1),
        "buffer_warning": buffer_warning,
        "heating_efficiency": round(heating_efficiency, 2),
        "pv_share": round(pv_heat / demand, 4) if demand > 0 else 0.0,
        "pv_electric_kwh": round(pv_electric, 1),
        "loss_kwh": round(loss, 1),
        "tank_kwh": round(float(getattr(profile, "tank_kwh", 0.0) or 0.0), 1),
        "boiler_efficiency": round(efficiency, 2),
        "savings_eur": round(fuel_cost, 0),
        "fuel_saved_kwh": round(fuel_kwh, 1),
        "fuel_saved_units": round(fuel_units, 1),
        "fuel_unit": unit,
        "fuel_unit_label": unit_label,
        "fuel_label": label,
        # Fuel quantity from the delivery note and the resulting heat balance.
        "annual_fuel_quantity": (
            None if annual_quantity is None else round(float(annual_quantity), 3)
        ),
        "annual_fuel_kwh": round(annual_fuel_kwh, 1),
        "annual_efficiency": round(annual_efficiency, 2),
        "useful_heat_kwh": round(useful_heat_kwh, 1),
        "boiler_useful_kwh": round(useful_heat_kwh, 1),
        "dhw_share_of_useful": round(dhw_share, 4),
        "heating_kwh": round(heating_kwh, 1),
        "quantity_unit": str(getattr(profile, "quantity_unit", "kWh") or "kWh"),
        "quantity_unit_label": str(
            getattr(profile, "quantity_unit_label", "kWh") or "kWh"
        ),
        "summer_fuel_quantity": (
            None if summer_quantity is None else round(float(summer_quantity), 3)
        ),
        "summer_fuel_dhw_units": (
            None if summer_dhw_units is None else round(float(summer_dhw_units), 3)
        ),
        "summer_fuel_dhw_kwh": round(summer_dhw_kwh, 1),
        "dhw_demand_source": str(
            getattr(profile, "dhw_demand_source", "persons") or "persons"
        ),
        "plausibility_warning": str(
            getattr(profile, "plausibility_warning", "") or ""
        ),
        "heating_includes_hot_water": heating_includes_hot_water,
        "fuel_saved_pct": round(fuel_saved_pct, 4),
        "opportunity_cost_eur": round(pv_electric * feed_in, 0),
        "investment_eur": round(investment, 0),
        "summer_share": 0.0,
        "winter_share": 0.0,
        "boiler_runtime_avoidable": False,
    }


def _subsidy(
    pv_kwp: float,
    battery_kwh: float,
    capex_pv: float,
    capex_battery: float,
    defaults: dict[str, Any],
) -> dict[str, Any]:
    # Förderungen werden nicht mehr berücksichtigt (Nutzerentscheid 07.12.26):
    # AT ab 2027 voraussichtlich nur noch Speicherförderung, DE eigene Programme.
    return {
        "amount_eur": 0.0,
        "raw_eur": 0.0,
        "cap_eur": 0.0,
        "pv_eur": 0.0,
        "battery_eur": 0.0,
        "note": "Förderungen sind nicht berücksichtigt.",
    }
    rules = defaults.get("subsidy") or {}  # noqa: F841 - alte Logik bleibt zum Nachlesen
    pv_raw = 0.0
    remaining = max(0.0, pv_kwp)
    steps = rules.get("pv_steps_eur_kwp") or []
    previous_limit = 0.0
    for limit, rate in steps:
        limit = float(limit)
        take = max(0.0, min(remaining, limit - previous_limit))
        pv_raw += take * float(rate)
        remaining -= take
        previous_limit = limit
        if remaining <= 0:
            break
    if remaining > 0 and steps:
        pv_raw += remaining * float(steps[-1][1])
    battery_raw = 0.0
    battery_note = ""
    battery_rate = float(rules.get("battery_eur_kwh") or 0.0)
    battery_limit = float(rules.get("max_battery_kwh") or 0.0)
    min_ratio = float(rules.get("min_battery_kwh_per_kwp") or 0.0)
    if (
        battery_rate > 0
        and battery_kwh > 0
        and pv_kwp > 0
        and battery_kwh <= battery_limit
        and battery_kwh >= min_ratio * pv_kwp
    ):
        battery_raw = battery_kwh * battery_rate
    elif battery_rate > 0 and battery_kwh > 0:
        battery_note = (
            "Speicherförderung nicht angesetzt: Bedingung min. "
            f"{min_ratio:g} kWh/kWp und max. {battery_limit:g} kWh nicht erfüllt."
        )
    gross = max(0.0, capex_pv + capex_battery)
    raw = pv_raw + battery_raw
    max_share = float(rules.get("max_share_of_cost") or 0.0)
    cap = gross * max_share if max_share > 0 else raw
    amount = min(raw, cap)
    note = str(rules.get("note") or "")
    if battery_note:
        note = f"{note} {battery_note}".strip()
    return {
        "amount_eur": round(max(0.0, amount), 0),
        "raw_eur": round(raw, 0),
        "cap_eur": round(cap, 0),
        "pv_eur": round(pv_raw, 0),
        "battery_eur": round(battery_raw, 0),
        "note": note,
    }


def _record(
    row: dict[str, Any],
    key: str,
    label: str,
    *,
    description: str,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "description": description,
        "pv_kwp": round(float(row["pv_kwp"]), 2),
        "battery_kwh": round(float(row["battery_kwh"]), 1),
        "autarky": round(float(row["autarky"]), 3),
        "self_consumption": round(float(row["self_consumption"]), 3),
        "import_kwh": round(float(row["import"]), 1),
        "export_kwh": round(float(row["export_limited"]), 1),
        "pv_kwh": round(float(row["pv"]), 1),
        "load_kwh": round(float(row["load"]), 1),
        "capex_eur": int(round(row["capex_eur"])),
        "subsidy_eur": int(round(row["subsidy_eur"])),
        "capex_net_eur": int(round(row["capex_net_eur"])),
        "npv_eur": int(round(row["npv_eur"])),
        "payback_years": row["payback_years"],
        "annual_savings_eur": int(round(row["annual_savings_eur"])),
        "curtailed_kwh": round(float(row.get("curtailed_kwh") or 0.0), 1),
        "curtailed_by_feed_in_limit_kwh": round(
            float(row.get("curtailed_by_feed_in_limit_kwh") or 0.0), 1
        ),
        "curtailment_loss_eur": int(round(row.get("curtailment_loss_eur") or 0.0)),
        "feed_in_limit_kw": row.get("feed_in_limit_kw"),
        "cycles": round(float(row["cycles"]), 1),
        "warnings": list(warnings or []),
        "backup": row.get("backup"),
        "pv_only": row.get("pv_only"),
        "total_package": row.get("total_package"),
        "hot_water": row.get("hot_water"),
        "mobility": row.get("mobility"),
        "ev_pv_share": round(float(row.get("ev_pv_share") or 0.0), 4),
    }


def _find_row(rows: list[dict[str, Any]], pv_kwp: float, battery_kwh: float) -> dict[str, Any]:
    return min(
        rows,
        key=lambda item: (
            abs(float(item["pv_kwp"]) - pv_kwp) + abs(float(item["battery_kwh"]) - battery_kwh) / 4.0
        ),
    )


def _backup_need(
    load: LoadProfile,
    battery: BatteryConfig | None,
    hours: float,
    system: str = "auto",
) -> dict[str, Any]:
    params = BatteryParameters.from_config(battery)
    usable_ratio = max(0.05, params.soc_max - params.soc_min)
    delivered = max(0.0, load.winter_daily_kwh * float(hours) / 24.0)
    nominal = delivered / max(usable_ratio * params.efficiency_discharge, 1e-9)
    rounded = round_up_market_battery(nominal, system)
    return {
        "hours": float(hours),
        "winter_daily_kwh": round(load.winter_daily_kwh, 2),
        "energy_need_kwh": round(delivered, 2),
        "nominal_battery_kwh": round(rounded, 1),
        "usable_ratio": round(usable_ratio, 3),
    }


def _variant_band(
    base: dict[str, Any],
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    pv_low = max(0.0, float(base["pv_kwp"]) - 0.5)
    pv_high = float(base["pv_kwp"]) + 0.5
    bat_low = max(0.0, float(base["battery_kwh"]) - FV)
    bat_high = float(base["battery_kwh"]) + FV
    low = _find_row(rows, pv_low, bat_low)
    high = _find_row(rows, pv_high, bat_high)
    return {
        "pv_kwp": {
            "low": round(min(float(low["pv_kwp"]), float(base["pv_kwp"])), 2),
            "base": round(float(base["pv_kwp"]), 2),
            "high": round(max(float(high["pv_kwp"]), float(base["pv_kwp"])), 2),
        },
        "battery_kwh": {
            "low": round(min(float(low["battery_kwh"]), float(base["battery_kwh"])), 1),
            "base": round(float(base["battery_kwh"]), 1),
            "high": round(max(float(high["battery_kwh"]), float(base["battery_kwh"])), 1),
        },
        "autarky": {
            "low": round(min(float(low["autarky"]), float(base["autarky"])), 3),
            "base": round(float(base["autarky"]), 3),
            "high": round(max(float(high["autarky"]), float(base["autarky"])), 3),
        },
    }


def _reason(
    *,
    goal: str,
    base: dict[str, Any],
    load: LoadProfile,
    max_kwp: float,
    max_battery: float,
    backup: dict[str, Any],
    fallback: bool,
) -> str:
    parts: list[str] = []
    annual_text = f"{load.annual_kwh:,.0f}".replace(",", ".")
    parts.append(
        f"Für deinen Bedarf von rund {annual_text} kWh/Jahr passen "
        f"{base['pv_kwp']:.1f} kWp PV und {base['battery_kwh']:.1f} kWh Speicher."
    )
    parts.append(
        f"Damit kommst du auf etwa {base['autarky'] * 100:.0f} % Autarkie und "
        f"{base['self_consumption'] * 100:.0f} % Eigenverbrauch."
    )
    if goal == "economics":
        parts.append(
            "Diese Variante hat unter deinen Annahmen den besten Kapitalwert. "
            "Ist der Wert negativ, rechnet sich die Anlage nur mit anderen Preisen oder Förderungen."
        )
    elif goal == "self_consumption":
        parts.append(
            "Die Variante ist auf einen hohen Eigenverbrauch ausgelegt: nicht die größte, "
            "aber eine gut nutzbare Anlage."
        )
    elif goal == "autarky":
        parts.append(
            "Die Speichergröße liegt am Knick der Autarkiekurve. Mehr Speicher bringt nur noch "
            "wenig zusätzliche Unabhängigkeit und wird teurer."
        )
    else:
        parts.append(
            f"Für Ersatzstrom ist der Speicher auf {backup['hours']:.0f} h mittlere Winterlast "
            f"ausgelegt (ca. {backup['energy_need_kwh']:.1f} kWh Nutzenergie)."
        )
    if base["pv_kwp"] >= max_kwp - 0.3:
        parts.append("Dein Dach ist damit weitgehend ausgenutzt.")
    if base["battery_kwh"] >= max_battery - 0.2 and max_battery > 0:
        parts.append("Der Speicher liegt am oberen Ende des hier betrachteten Korridors.")
    if fallback:
        parts.append(
            "Ohne Module im Planer wurde eine Südfläche mit 35° Neigung und 10 kWp als Annahme "
            "gerechnet – belege dein Dach, um die Zahl zu verbessern."
        )
    return " ".join(parts)


def _solar_thermal_orientation(
    site: Site,
    surfaces: Sequence[PVSurface],
    hot_water: Any,
) -> tuple[float, float]:
    """Collector tilt/azimuth: user value, else main roof, else south / 45°."""

    tilt_raw = getattr(hot_water, "solar_thermal_tilt_deg", None)
    azimuth_raw = getattr(hot_water, "solar_thermal_azimuth_deg", None)
    default_tilt = SOLAR_THERMAL_DEFAULT_TILT
    default_azimuth = SOLAR_THERMAL_DEFAULT_AZIMUTH
    planned = [item for item in surfaces if not getattr(item, "is_assumption", False)]
    if planned:
        main = max(planned, key=lambda item: float(item.kwp))
        default_tilt = float(main.tilt)
        default_azimuth = float(main.azimuth)
    tilt = default_tilt if tilt_raw in (None, "") else float(tilt_raw)
    azimuth = default_azimuth if azimuth_raw in (None, "") else float(azimuth_raw)
    return tilt, azimuth


def _build_existing_pathways(
    *,
    site: Site,
    weather: PlanningWeather,
    energy: EnergyDemand,
    existing: Any,
    planned_surfaces: Sequence[PVSurface],
    hot_water_spec: dict[str, Any] | None,
    hot_water_profile: Any | None,
    load: LoadProfile,
    params: BatteryParameters,
    battery_steps: Sequence[float],
    defaults: dict[str, Any],
    assumptions: dict[str, float],
    mobility: dict[str, Any],
    heat_pump_fuel: dict[str, Any] | None,
    max_kwp: float,
    ev_series: np.ndarray | None,
    reference_year: int | None,
) -> dict[str, Any]:
    """Calculate the three pathways for an existing PV plant.

    All pathways use the same hourly dispatch and the same economics as the
    new-build variants.  The old plant is either a separate full-feed income,
    an existing generation series, or replaced on the same module area.
    """

    year_now = int(reference_year if reference_year is not None else DEFAULTS_YEAR)
    age = existing_pv_age(existing, year_now)
    factor = existing_pv_degradation_factor(existing, year_now)
    area_m2, area_estimated = existing_pv_area(existing)
    same_area_kwp = existing_pv_same_area_kwp(existing)
    old_kwp = max(0.0, float(existing.kwp))
    old_specific = existing_pv_surface(
        site,
        weather,
        kwp=old_kwp,
        tilt=float(existing.tilt),
        azimuth=float(existing.azimuth),
        degradation_factor=factor,
        name="Bestehende PV-Anlage",
    )
    old_series = old_specific.specific_kwh_per_kwp * old_kwp
    old_annual_kwh = float(old_series.sum())
    full_feed = str(existing.operation) == "full_feed"
    approved_feed_in_kw, approved_assumed = existing_pv_approved_feed_in(existing)
    raw_limit = getattr(energy, "feed_in_limit_kw", None)
    feed_in_limit_kw = (
        None
        if raw_limit is None or raw_limit == ""
        else max(0.0, float(raw_limit))
    )
    inverter_replacement = existing_pv_inverter_replacement(existing, year_now)
    grid_approval_warning = (
        "Mehr Leistung nur mit Zustimmung des Netzbetreibers: Eine "
        "Erweiterung oder neue, größere Anlage musst du vor dem Bau neu "
        "beantragen (Netzzugang/Anschluss). Ohne Genehmigung darfst du "
        "nicht mehr einspeisen als bisher genehmigt (bisher ca. "
        f"{_de_number(approved_feed_in_kw)} kW"
        + (" – Annahme aus der Anlagenleistung" if approved_assumed else "")
        + "). Der Netzbetreiber kann eine Einspeisebegrenzung vorschreiben "
        "– dann wird der Wechselrichter auf diese Leistung begrenzt."
    )

    def _steps(limit: float, step: float) -> list[float]:
        if limit <= 0:
            return [0.0]
        values = list(np.arange(0.0, limit + 1e-9, step))
        if not values or values[-1] < limit - 1e-9:
            values.append(round(limit, 3))
        return [round(float(value), 3) for value in values]

    def _battery_values() -> list[float]:
        return [round(float(value), 3) for value in battery_steps] or [0.0]

    batteries = _battery_values()
    load_array = load.total_kwh.to_numpy(dtype=float)

    def _dhw_totals(totals: dict[str, Any], pv_index: int, bat_index: int) -> dict[str, float] | None:
        if hot_water_spec is None:
            return None
        return {
            key: float(totals[f"dhw_{key}"][pv_index, bat_index])
            for key in (
                "demand",
                "pv_heat",
                "pv_heat_hs",
                "solar_heat",
                "solar_input",
                "solar_dumped",
                "boiler_heat",
                "pv_electric",
                "loss",
                "heating_demand",
                "heat_pv_heat",
                "heat_solar_heat",
                "heat_boiler_heat",
                "heat_input",
                "tank_start",
                "tank_end",
            )
        }

    def _economics_for(
        new_kwp: float,
        battery_kwh: float,
        totals: dict[str, float],
        dhw_totals: dict[str, float] | None,
        *,
        fixed_cost_override: float | None,
        capex_extra: float,
        extra_replacement_eur: float = 0.0,
        extra_replacement_year: int | None = None,
        curtail_value_eur_kwh: float | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        hot_water_summary = (
            _hot_water_annual(hot_water_profile, dhw_totals, defaults, energy.tariff)
            if hot_water_profile is not None and dhw_totals is not None
            else None
        )
        econ = _economics(
            new_kwp,
            battery_kwh,
            totals,
            defaults=defaults,
            assumptions=assumptions,
            tariff=energy.tariff,
            hot_water=hot_water_summary,
            mobility=mobility,
            heat_pump=heat_pump_fuel,
            fixed_cost_override=fixed_cost_override,
            capex_extra_eur=capex_extra,
            extra_replacement_eur=extra_replacement_eur,
            extra_replacement_year=extra_replacement_year,
            curtail_kwh=float(totals.get("curtail", 0.0) or 0.0),
            curtail_value_eur_kwh=curtail_value_eur_kwh,
            feed_in_limit_kw=feed_in_limit_kw,
        )
        return econ, hot_water_summary

    def _feed_in_info() -> dict[str, Any]:
        standard_ct = max(0.0, float(getattr(energy.tariff, "feed_in_ct_kwh", 8.0)))
        rate_ct: float | None = None
        if full_feed:
            if (
                str(existing.feed_in_revenue_unit) == "eur_year"
                and existing.feed_in_revenue_eur_year is not None
            ):
                rate_ct = (
                    float(existing.feed_in_revenue_eur_year)
                    / max(old_annual_kwh, 1e-9)
                    * 100.0
                )
            elif existing.feed_in_revenue_ct_kwh is not None:
                rate_ct = float(existing.feed_in_revenue_ct_kwh)
        until = existing.feed_in_until_year
        return {
            "full_feed": full_feed,
            "tariff_ct_kwh": None if rate_ct is None else round(rate_ct, 2),
            "annual_revenue_eur": (
                round(old_annual_kwh * rate_ct / 100.0, 0)
                if full_feed and rate_ct is not None
                else 0
            ),
            "until_year": until,
            "special_tariff_active": (
                bool(full_feed)
                and (until is None or int(until) >= year_now)
                and rate_ct is not None
            ),
            "after_until_revenue_eur": round(old_annual_kwh * standard_ct / 100.0, 0),
            "standard_feed_in_ct_kwh": round(standard_ct, 2),
            "unit": str(existing.feed_in_revenue_unit),
        }

    feed_in_info = _feed_in_info()

    def _subvariant(
        key: str,
        subvariant: str,
        label: str,
        description: str,
        *,
        total_kwh: float,
        total_pv_kwp: float,
        new_kwp: float,
        existing_kwp: float,
        battery_kwh: float,
        autarky: float,
        self_consumption: float,
        econ: dict[str, Any],
        hot_water_summary: dict[str, Any] | None,
        notes: list[str] | None = None,
        warnings: list[str] | None = None,
    ) -> dict[str, Any]:
        return {
            "key": key,
            "subvariant": subvariant,
            "label": label,
            "description": description,
            "pv_kwp": round(total_pv_kwp, 2),
            "new_kwp": round(new_kwp, 2),
            "existing_kwp": round(existing_kwp, 2),
            "battery_kwh": round(battery_kwh, 1),
            "annual_kwh": round(total_kwh, 1),
            "autarky": round(float(autarky), 4),
            "self_consumption": round(float(self_consumption), 4),
            "annual_savings_eur": int(round(econ["annual_savings_eur"])),
            "capex_eur": int(round(econ["capex_eur"])),
            "capex_net_eur": int(round(econ["capex_net_eur"])),
            "npv_eur": int(round(econ["npv_eur"])),
            "payback_years": econ["payback_years"],
            "pv_only": econ["pv_only"],
            "total_package": econ["total_package"],
            "feed_in_limit_kw": econ.get("feed_in_limit_kw"),
            "curtailed_by_feed_in_limit_kwh": econ.get(
                "curtailed_by_feed_in_limit_kwh", 0.0
            ),
            "curtailment_loss_eur": econ.get("curtailment_loss_eur", 0),
            "extra_replacement_eur": econ.get("extra_replacement_eur", 0),
            "extra_replacement_year": econ.get("extra_replacement_year"),
            "inverter_replacement": (
                inverter_replacement if key in ("continue", "extend") else None
            ),
            "grid_approval_required": key in ("extend", "repower"),
            "hot_water": hot_water_summary,
            "feed_in": dict(feed_in_info),
            "notes": list(notes or []),
            "warnings": list(warnings or []),
        }

    # ------------------------------------------------------------------
    # a) Weiterbetreiben: full feed as-is, or converted to surplus.
    # ------------------------------------------------------------------
    continue_variants: list[dict[str, Any]] = []
    if full_feed:
        # Full feed as before: no self-consumption, revenue from the old tariff
        # until the entered year, afterwards the country's standard tariff.
        if feed_in_limit_kw is None:
            full_export_kwh = old_annual_kwh
            full_curtail_kwh = 0.0
        else:
            full_export_kwh = float(np.minimum(old_series, feed_in_limit_kw).sum())
            full_curtail_kwh = max(0.0, old_annual_kwh - full_export_kwh)
        full_totals = {
            "direct": 0.0,
            "discharge": 0.0,
            "pv": old_annual_kwh,
            "export": full_export_kwh,
            "curtail": full_curtail_kwh,
        }
        rate_eur = (
            float(feed_in_info["tariff_ct_kwh"]) / 100.0
            if feed_in_info["tariff_ct_kwh"] is not None
            else None
        )
        full_econ = _economics(
            0.0,
            0.0,
            full_totals,
            defaults=defaults,
            assumptions=assumptions,
            tariff=energy.tariff,
            hot_water=None,
            mobility=mobility,
            heat_pump=heat_pump_fuel,
            fixed_cost_override=0.0,
            existing_revenue_kwh=full_export_kwh,
            existing_tariff_eur_kwh=rate_eur,
            existing_until_year=existing.feed_in_until_year,
            reference_year=year_now,
            suppress_standard_feed_in=True,
            curtail_kwh=full_curtail_kwh,
            curtail_value_eur_kwh=(
                rate_eur
                if rate_eur is not None
                and (
                    existing.feed_in_until_year is None
                    or int(existing.feed_in_until_year) >= year_now
                )
                else None
            ),
            feed_in_limit_kw=feed_in_limit_kw,
            extra_replacement_eur=(
                inverter_replacement["cost_eur"] if inverter_replacement else 0.0
            ),
            extra_replacement_year=(
                inverter_replacement["year"] if inverter_replacement else None
            ),
        )
        continue_variants.append(
            _subvariant(
                "continue",
                "full_feed",
                "Weiterbetreiben – Volleinspeisung",
                "Die Altanlage speist weiter voll ein. Ihr Strom zählt nicht als "
                "Eigenverbrauch; der Erlös läuft bis zum eingegebenen Jahr, danach "
                "gilt die Standard-Einspeisevergütung.",
                total_kwh=old_annual_kwh,
                total_pv_kwp=old_kwp,
                new_kwp=0.0,
                existing_kwp=old_kwp,
                battery_kwh=0.0,
                autarky=0.0,
                self_consumption=0.0,
                econ=full_econ,
                hot_water_summary=None,
                notes=[
                    "Keine Investition – die Altanlage bleibt unverändert.",
                    (
                        f"Der Erlös gilt bis {existing.feed_in_until_year}; danach "
                        f"rechnen wir mit {energy.tariff.feed_in_ct_kwh:.1f} ct/kWh."
                        if existing.feed_in_until_year is not None
                        else "Der Erlös gilt unbefristet/aktuell weiter."
                    ),
                    *(
                        [inverter_replacement["note"]]
                        if inverter_replacement is not None
                        else []
                    ),
                ],
                warnings=(
                    *(
                        ["Der eingegebene Volleinspeise-Erlös ist bereits ausgelaufen – "
                         "gerechnet wird mit der Standard-Einspeisevergütung."]
                        if existing.feed_in_until_year is not None
                        and int(existing.feed_in_until_year) < year_now
                        else []
                    ),
                    *(
                        [inverter_replacement["note"]]
                        if inverter_replacement is not None
                        else []
                    ),
                ),
            )
        )

    # Conversion to surplus (also used for a surplus plant as continuation).
    conversion_extra = EXISTING_PV_CONVERSION_COST_EUR if full_feed else 0.0
    matrix = np.vstack([old_series])
    conversion_totals = _dispatch(
        matrix,
        load_array,
        np.asarray(batteries, dtype=float),
        params,
        hot_water=hot_water_spec,
        ev_load=ev_series,
        export_limit_kw=feed_in_limit_kw,
    )
    conversion_rows: list[dict[str, Any]] = []
    for bat_index, battery_kwh in enumerate(batteries):
        total_pv = float(conversion_totals["pv"][0, bat_index])
        totals = {
            "direct": float(conversion_totals["direct"][0, bat_index]),
            "discharge": float(conversion_totals["discharge"][0, bat_index]),
            "pv": total_pv,
            "export": float(conversion_totals["export"][0, bat_index]),
            "curtail": float(conversion_totals["curtail"][0, bat_index]),
        }
        dhw_totals = _dhw_totals(conversion_totals, 0, bat_index)
        econ, hot_water_summary = _economics_for(
            0.0,
            battery_kwh,
            totals,
            dhw_totals,
            fixed_cost_override=0.0,
            capex_extra=conversion_extra,
            extra_replacement_eur=(
                inverter_replacement["cost_eur"] if inverter_replacement else 0.0
            ),
            extra_replacement_year=(
                inverter_replacement["year"] if inverter_replacement else None
            ),
        )
        conversion_rows.append(
            _subvariant(
                "continue",
                "surplus",
                (
                    "Weiterbetreiben – Eigenverbrauch"
                    if full_feed
                    else "Weiterbetreiben (Überschusseinspeisung)"
                ),
                (
                    (
                        "Die Altanlage wird auf Überschusseinspeisung umgebaut: "
                        "Eigenverbrauch zuerst, der Rest wird eingespeist. "
                        f"Für Zähler/Verkabelung setzen wir {conversion_extra:.0f} € an (Annahme)."
                    )
                    if full_feed
                    else "Die Altanlage läuft schon als Überschusseinspeisung: "
                         "Eigenverbrauch zuerst, der Rest wird eingespeist."
                ),
                total_kwh=total_pv,
                total_pv_kwp=old_kwp,
                new_kwp=0.0,
                existing_kwp=old_kwp,
                battery_kwh=battery_kwh,
                autarky=float(conversion_totals["autarky"][0, bat_index]),
                self_consumption=float(conversion_totals["self_consumption"][0, bat_index]),
                econ=econ,
                hot_water_summary=hot_water_summary,
                notes=[
                    *(
                        ["Der bisherige Volleinspeise-Erlös entfällt nach dem Umbau."]
                        if full_feed
                        else []
                    ),
                    "Zähler/Messkonzept und Anmeldung beim Netzbetreiber prüfen lassen.",
                    *(
                        [inverter_replacement["note"]]
                        if inverter_replacement is not None
                        else []
                    ),
                ],
                warnings=(
                    *(
                        ["Der Umbau auf Eigenverbrauch ist eine Annahme (300 €); "
                         "die tatsächlichen Kosten hängen von Zähler und Verkabelung ab."]
                        if conversion_extra > 0
                        else []
                    ),
                    *(
                        [inverter_replacement["note"]]
                        if inverter_replacement is not None
                        else []
                    ),
                ),
            )
        )
    continue_variants.extend(conversion_rows)

    # ------------------------------------------------------------------
    # b) Erweitern: old plant stays as surplus, new modules on the roof.
    # ------------------------------------------------------------------
    pv_step = 0.5 if max_kwp <= 12.0 else 1.0
    extend_candidates = _steps(max_kwp, pv_step)
    extend_rows: list[dict[str, Any]] = []
    if extend_candidates:
        matrix_rows: list[np.ndarray] = []
        candidates: list[tuple[float, float, list[dict[str, Any]]]] = []
        for candidate in extend_candidates:
            if candidate <= 1e-9:
                continue
            new_series, actual, used = combine_pv(planned_surfaces, candidate)
            if actual <= 1e-9:
                continue
            matrix_rows.append(old_series + new_series)
            candidates.append((float(actual), float(actual), used))
        if matrix_rows:
            totals_grid = _dispatch(
                np.vstack(matrix_rows),
                load_array,
                np.asarray(batteries, dtype=float),
                params,
                hot_water=hot_water_spec,
                ev_load=ev_series,
                export_limit_kw=feed_in_limit_kw,
            )
            extend_warnings: list[str] = []
            if inverter_replacement is not None:
                extend_warnings.append(inverter_replacement["note"])
            extend_warnings.append(grid_approval_warning)
            if full_feed:
                extend_warnings.append(
                    "Für die gemeinsame Nutzung wird die Altanlage auf "
                    "Überschusseinspeisung umgebaut (300 € Annahme)."
                )
            for pv_index, (actual_new, _unused, used) in enumerate(candidates):
                for bat_index, battery_kwh in enumerate(batteries):
                    total_pv = float(totals_grid["pv"][pv_index, bat_index])
                    totals = {
                        "direct": float(totals_grid["direct"][pv_index, bat_index]),
                        "discharge": float(totals_grid["discharge"][pv_index, bat_index]),
                        "pv": total_pv,
                        "export": float(totals_grid["export"][pv_index, bat_index]),
                        "curtail": float(totals_grid["curtail"][pv_index, bat_index]),
                    }
                    dhw_totals = _dhw_totals(totals_grid, pv_index, bat_index)
                    econ, hot_water_summary = _economics_for(
                        actual_new,
                        battery_kwh,
                        totals,
                        dhw_totals,
                        fixed_cost_override=None,
                        capex_extra=conversion_extra,
                        extra_replacement_eur=(
                            inverter_replacement["cost_eur"]
                            if inverter_replacement
                            else 0.0
                        ),
                        extra_replacement_year=(
                            inverter_replacement["year"]
                            if inverter_replacement
                            else None
                        ),
                    )
                    extend_rows.append(
                        _subvariant(
                            "extend",
                            "surplus",
                            "Erweitern",
                            "Die Altanlage bleibt am Netz, neue Module kommen dazu. "
                            "Der alte Strom zählt zuerst für den Eigenverbrauch.",
                            total_kwh=total_pv,
                            total_pv_kwp=old_kwp + actual_new,
                            new_kwp=actual_new,
                            existing_kwp=old_kwp,
                            battery_kwh=battery_kwh,
                            autarky=float(totals_grid["autarky"][pv_index, bat_index]),
                            self_consumption=float(
                                totals_grid["self_consumption"][pv_index, bat_index]
                            ),
                            econ=econ,
                            hot_water_summary=hot_water_summary,
                            notes=[
                                "Zusatz-kWp sind hier die neuen Module; die Altanlage "
                                "ist als vorhandene Erzeugung mitgerechnet.",
                                *(
                                    [f"Genutzte Flächen: {', '.join(str(item['name']) for item in used)}"]
                                    if used
                                    else []
                                ),
                            ],
                            warnings=list(extend_warnings),
                        )
                    )

    # ------------------------------------------------------------------
    # c) Erneuern (Repowering) on the same module area.
    # ------------------------------------------------------------------
    repower_rows: list[dict[str, Any]] = []
    replacement_specific = existing_pv_surface(
        site,
        weather,
        kwp=same_area_kwp,
        tilt=float(existing.tilt),
        azimuth=float(existing.azimuth),
        degradation_factor=1.0,
        name="Erneuerte PV-Anlage (gleiche Fläche)",
    )
    planned_potential = (
        0.0
        if all(item.is_assumption for item in planned_surfaces)
        else total_potential_kwp(planned_surfaces)
    )
    max_repower = max(float(same_area_kwp), float(planned_potential))
    repower_candidates = _steps(max_repower, pv_step)
    repower_candidates = [
        value
        for value in repower_candidates
        if value >= float(same_area_kwp) - 1e-9
    ] or [float(same_area_kwp)]
    if repower_candidates:
        matrix_rows = []
        candidates = []
        for candidate in repower_candidates:
            candidate = max(float(candidate), float(same_area_kwp))
            base_kwp = min(candidate, same_area_kwp)
            extra_kwp = max(0.0, candidate - same_area_kwp)
            series = replacement_specific.specific_kwh_per_kwp * base_kwp
            actual_extra = 0.0
            if extra_kwp > 1e-9 and planned_potential > 0:
                extra_series, actual_extra, _used = combine_pv(planned_surfaces, extra_kwp)
                series = series + extra_series
            actual_total = base_kwp + actual_extra
            matrix_rows.append(series)
            candidates.append(actual_total)
        totals_grid = _dispatch(
            np.vstack(matrix_rows),
            load_array,
            np.asarray(batteries, dtype=float),
            params,
            hot_water=hot_water_spec,
            ev_load=ev_series,
            export_limit_kw=feed_in_limit_kw,
        )
        area_text = (
            f"{_de_number(area_m2)} m²"
            + (
                f" (geschätzt aus {_de_number(old_kwp)} kWp / 0,12 kWp/m²)"
                if area_estimated
                else ""
            )
        )
        repower_warnings: list[str] = []
        if area_estimated:
            repower_warnings.append(
                "Die Modulfläche war nicht bekannt und wurde aus der alten Leistung "
                "geschätzt (5 kWp / 0,12 kWp/m²). Bitte die tatsächliche Fläche prüfen."
            )
        repower_warnings.append(
            "Vor dem Repowering den Dachzustand prüfen – bei alter Eindeckung erst "
            "sanieren, dann neu belegen."
        )
        repower_warnings.append(grid_approval_warning)
        for pv_index, actual_total in enumerate(candidates):
            for bat_index, battery_kwh in enumerate(batteries):
                total_pv = float(totals_grid["pv"][pv_index, bat_index])
                totals = {
                    "direct": float(totals_grid["direct"][pv_index, bat_index]),
                    "discharge": float(totals_grid["discharge"][pv_index, bat_index]),
                    "pv": total_pv,
                    "export": float(totals_grid["export"][pv_index, bat_index]),
                    "curtail": float(totals_grid["curtail"][pv_index, bat_index]),
                }
                dhw_totals = _dhw_totals(totals_grid, pv_index, bat_index)
                econ, hot_water_summary = _economics_for(
                    actual_total,
                    battery_kwh,
                    totals,
                    dhw_totals,
                    fixed_cost_override=None,
                    capex_extra=0.0,
                )
                repower_rows.append(
                    _subvariant(
                        "repower",
                        "new",
                        "Erneuern (Repowering)",
                        "Die Altanlage wird abgebaut und auf derselben Fläche durch "
                        "heutige Module ersetzt. Der alte Volleinspeise-Erlös entfällt.",
                        total_kwh=total_pv,
                        total_pv_kwp=actual_total,
                        new_kwp=actual_total,
                        existing_kwp=0.0,
                        battery_kwh=battery_kwh,
                        autarky=float(totals_grid["autarky"][pv_index, bat_index]),
                        self_consumption=float(
                            totals_grid["self_consumption"][pv_index, bat_index]
                        ),
                        econ=econ,
                        hot_water_summary=hot_water_summary,
                        notes=[
                            f"Auf der gleichen Fläche ({area_text}) passen heute ca. "
                            f"{_de_number(same_area_kwp)} kWp statt {_de_number(old_kwp)} kWp "
                            "(0,21 statt 0,12 kWp/m², Annahme).",
                            *(
                                [
                                    f"Zusätzlich genutzte Flächen bis "
                                    f"{_de_number(actual_total)} kWp gesamt."
                                ]
                                if actual_total > same_area_kwp + 0.05
                                else []
                            ),
                        ],
                        warnings=list(repower_warnings),
                    )
                )

    # ------------------------------------------------------------------
    # Choose one record per pathway for the selected goal.
    # ------------------------------------------------------------------
    goal = str(getattr(energy.goal, "primary", "economics") or "economics")

    def _score(row: dict[str, Any]) -> tuple[float, float]:
        if goal == "self_consumption":
            return (float(row["self_consumption"]), float(row["npv_eur"]))
        if goal in ("autarky", "backup"):
            return (float(row["autarky"]), float(row["npv_eur"]))
        return (float(row["npv_eur"]), float(row["autarky"]))

    # One record per subvariant: full feed and the best surplus/battery option
    # for the selected goal.  The UI then shows exactly the two alternatives.
    deduplicated: dict[str, dict[str, Any]] = {}
    for item in continue_variants:
        key = str(item.get("subvariant") or "surplus")
        if key not in deduplicated or _score(item) > _score(deduplicated[key]):
            deduplicated[key] = item
    continue_variants = list(deduplicated.values())

    chosen_continue = max(continue_variants, key=_score) if continue_variants else None
    chosen_extend = max(extend_rows, key=_score) if extend_rows else None
    chosen_repower = max(repower_rows, key=_score) if repower_rows else None

    if chosen_continue is not None:
        chosen_continue = dict(chosen_continue)
        chosen_continue["subvariants"] = [
            {
                key: item[key]
                for key in (
                    "subvariant",
                    "label",
                    "description",
                    "new_kwp",
                    "existing_kwp",
                    "annual_kwh",
                    "battery_kwh",
                    "autarky",
                    "self_consumption",
                    "annual_savings_eur",
                    "capex_eur",
                    "npv_eur",
                    "payback_years",
                    "feed_in",
                    "pv_only",
                    "total_package",
                    "feed_in_limit_kw",
                    "curtailed_by_feed_in_limit_kwh",
                    "curtailment_loss_eur",
                    "extra_replacement_eur",
                    "extra_replacement_year",
                    "inverter_replacement",
                    "grid_approval_required",
                    "notes",
                    "warnings",
                )
            }
            for item in continue_variants
        ]
    pathways = [
        item
        for item in (chosen_continue, chosen_extend, chosen_repower)
        if item is not None
    ]
    recommended = max(pathways, key=_score) if pathways else None
    for item in pathways:
        item["is_recommended"] = recommended is not None and item["key"] == recommended["key"]
        # The chosen subvariant of "continue" may differ from the best-NPV one;
        # keep both visible.
        if item["key"] == "continue" and len(continue_variants) > 1:
            item["alternative"] = next(
                (
                    other
                    for other in continue_variants
                    if other["subvariant"] != item["subvariant"]
                ),
                None,
            )

    reason_parts: list[str] = []
    if recommended is not None:
        if recommended["key"] == "continue":
            if recommended["subvariant"] == "full_feed":
                reason_parts.append(
                    f"Deine {_de_number(old_kwp)} kWp Bestand können unverändert weiterlaufen. "
                    "Das kostet nichts und bringt weiter den eingegebenen Volleinspeise-Erlös."
                )
            elif full_feed:
                reason_parts.append(
                    f"Deine {_de_number(old_kwp)} kWp Bestand werden auf Eigenverbrauch umgebaut. "
                    "So nutzt du den alten Strom selbst und beziehst weniger Netzstrom."
                )
            else:
                reason_parts.append(
                    f"Deine {_de_number(old_kwp)} kWp Bestand laufen weiter als Überschusseinspeisung. "
                    "So nutzt du den alten Strom selbst und beziehst weniger Netzstrom."
                )
        elif recommended["key"] == "extend":
            reason_parts.append(
                f"Zusätzlich zu deinen {_de_number(old_kwp)} kWp Bestand lohnen sich "
                f"ca. {_de_number(recommended['new_kwp'])} kWp neue Module. "
                "Die Altanlage bleibt als vorhandene Erzeugung mitgerechnet."
            )
        else:
            reason_parts.append(
                f"Auf der gleichen Fläche passen heute ca. {_de_number(same_area_kwp)} kWp "
                f"statt {_de_number(old_kwp)} kWp. Ein Repowering ersetzt die alte Anlage komplett."
            )
        reason_parts.append(
            f"Autarkie ca. {recommended['autarky'] * 100:.0f} %, "
            f"Eigenverbrauch ca. {recommended['self_consumption'] * 100:.0f} %, "
            f"jährlicher Vorteil ca. {recommended['annual_savings_eur']:.0f} €."
        )
        if recommended["npv_eur"] < 0:
            reason_parts.append(
                "Unter diesen Annahmen ist der Kapitalwert negativ – prüfe Preise, "
                "Förderung oder eine kleinere Lösung."
            )

    old_inverter_age = year_now - int(existing.inverter_year or existing.install_year or year_now)
    warnings: list[str] = []
    if inverter_replacement is not None:
        warnings.append(inverter_replacement["note"])
    if area_estimated:
        warnings.append(
            "Die Modulfläche der Altanlage war nicht bekannt und wurde aus der "
            "Leistung geschätzt (alte Anlage ca. 0,12 kWp/m²)."
        )
    if full_feed and existing.feed_in_until_year is not None:
        if int(existing.feed_in_until_year) < year_now:
            warnings.append(
                f"Der Volleinspeise-Erlös ist seit {existing.feed_in_until_year} ausgelaufen. "
                "Für die Altanlage gilt jetzt die Standard-Einspeisevergütung."
            )
    if feed_in_limit_kw is not None:
        warnings.append(
            f"Einspeisebegrenzung {_de_number(feed_in_limit_kw)} kW: Die Netzeinspeisung "
            "wird stündlich auf diesen Wert begrenzt. Überschuss darüber geht verloren, "
            "wenn Speicher oder Warmwasser ihn nicht aufnehmen."
        )

    max_pathway_kwp = max((float(item["pv_kwp"]) for item in pathways), default=old_kwp)
    grid_approval_required = any(
        item["key"] in ("extend", "repower") for item in pathways
    )
    grid_registration = _grid_registration_info(country=energy.country, existing_present=True)
    checklist = [
        "Netzzugang/Anschluss vor dem Bau neu beantragen: Erweiterung, Repowering oder "
        "Leistungserhöhung müssen vor dem Bau beim Netzbetreiber angemeldet werden; der "
        "Netzbetreiber legt die Einspeiseleistung fest und kann sie begrenzen.",
        f"Bisher genehmigte Einspeiseleistung ca. {_de_number(approved_feed_in_kw)} kW"
        + (" (Annahme aus der Anlagenleistung – bitte beim Netzbetreiber nachfragen)."
           if approved_assumed else "."),
        "Zähler und Messkonzept prüfen lassen (Zweirichtungszähler, ggf. Wandlermessung); "
        "der Umbau von Volleinspeisung auf Eigenverbrauch braucht einen passenden Zähler.",
        "Zustand der Module prüfen: Sichtprüfung auf Hotspots, Delamination und "
        "Verschmutzung, bei Bedarf Leistungsmessung.",
        "Wechselrichter-Alter prüfen: ab ca. 15 Jahren ist ein Tausch wahrscheinlich.",
        "Dach-Zustand vor dem Repowering prüfen – bei alter Eindeckung erst sanieren, "
        "dann neu belegen.",
        grid_registration["country_note"],
    ]

    return {
        "present": True,
        "kwp": round(old_kwp, 2),
        "install_year": existing.install_year,
        "age_years": age,
        "degradation_pct": round(float(existing.degradation_pct), 2),
        "degradation_factor": round(factor, 4),
        "annual_kwh": round(old_annual_kwh, 1),
        "annual_specific_kwh_per_kwp": round(
            float(old_specific.annual_specific_kwh_per_kwp), 1
        ),
        "operation": str(existing.operation),
        "operation_label": (
            "Volleinspeisung" if full_feed else "Überschusseinspeisung (Eigenverbrauch)"
        ),
        "tilt": round(float(existing.tilt), 1),
        "azimuth": round(float(existing.azimuth), 1),
        "module_area_m2": round(area_m2, 1),
        "area_estimated": bool(area_estimated),
        "same_area_kwp": round(same_area_kwp, 2),
        "approved_feed_in_kw": round(approved_feed_in_kw, 2),
        "approved_feed_in_assumed": bool(approved_assumed),
        "feed_in_limit_kw": (
            None if feed_in_limit_kw is None else round(feed_in_limit_kw, 2)
        ),
        "inverter_year": existing.inverter_year,
        "inverter_age_years": max(
            0, year_now - int(existing.inverter_year or existing.install_year or year_now)
        ),
        "inverter_replacement_eur": round(
            old_kwp * EXISTING_PV_INVERTER_COST_EUR_KWP, 0
        ),
        "inverter_replacement": inverter_replacement,
        "grid_approval": {
            "required": bool(grid_approval_required),
            "approved_feed_in_kw": round(approved_feed_in_kw, 2),
            "approved_assumed": bool(approved_assumed),
            "max_total_kwp": round(max_pathway_kwp, 2),
            "message": grid_approval_warning,
            "country_note": grid_registration["country_note"],
        },
        "feed_in": feed_in_info,
        "pathways": pathways,
        "recommendation": {
            "pathway": recommended["key"] if recommended else None,
            "subvariant": recommended.get("subvariant") if recommended else None,
            "label": recommended["label"] if recommended else "",
            "reason": " ".join(reason_parts),
            "new_kwp": recommended["new_kwp"] if recommended else 0.0,
            "battery_kwh": recommended["battery_kwh"] if recommended else 0.0,
            "npv_eur": recommended["npv_eur"] if recommended else 0,
        },
        "checklist": checklist,
        "warnings": warnings,
    }


def effective_energy(energy: Any) -> Any:
    """Inselanlage: Einspeisung 0 und auf 0 kW begrenzt, fester Preis für Ersatzstrom.

    Die gespeicherten Netz-Werte bleiben unverändert – sie gelten wieder, sobald
    der Netzanschluss eingeschaltet wird.
    """

    if energy is None or getattr(energy, "grid_connection", "grid") != "off_grid":
        return energy
    tariff = energy.tariff.model_copy(update={"type": "fixed", "feed_in_ct_kwh": 0.0, "feed_in_escalation_pct": 0.0})
    return energy.model_copy(update={"tariff": tariff, "feed_in_limit_kw": 0.0})


def _effective_site(site: Site) -> Site:
    if site.energy is None or getattr(site.energy, "grid_connection", "grid") != "off_grid":
        return site
    return site.model_copy(update={"energy": effective_energy(site.energy)})


def simulate_sizing(
    site: Site,
    *,
    weather: PlanningWeather | None = None,
    data_dir: str | None = None,
    include_timeseries: bool = False,
    refresh_weather: bool = False,
    roof_limit: bool = True,
    reference_year: int | None = None,
) -> dict[str, Any]:
    """Run the complete planning simulation and return a JSON-friendly result.

    ``roof_limit=False`` ignores the modules placed in the planner and sizes
    against an unconstrained south / 35° assumption (up to 20 kWp) – used for
    the quick recommendation right after the demand step, before the roof is
    planned. Without any placed module the roof-limited run uses the same
    clearly labelled 20 kWp assumption instead of the old 10 kWp.
    """

    started = time.perf_counter()
    site = _effective_site(site)
    reference = int(
        reference_year
        if reference_year is not None
        else max(DEFAULTS_YEAR, datetime.now(timezone.utc).year)
    )
    country = str(site.energy.country if site.energy else "AT")
    if country not in COUNTRY_DEFAULTS:
        country = "AT"
    energy = site.energy or EnergyDemand.model_validate(energy_defaults(country))
    country = energy.country
    defaults = apply_cost_settings(country_defaults(country), getattr(energy, "costs", None))
    battery_config = site.battery
    params = BatteryParameters.from_config(battery_config)
    assumptions = {**DEFAULT_ASSUMPTIONS, **defaults, **dict(energy.assumptions or {})}
    numeric_assumptions = {
        key: float(value)
        for key, value in assumptions.items()
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    raw_feed_in_limit = getattr(energy, "feed_in_limit_kw", None)
    feed_in_limit_kw = (
        None
        if raw_feed_in_limit is None or raw_feed_in_limit == ""
        else max(0.0, float(raw_feed_in_limit))
    )

    if weather is None:
        weather = load_planning_weather(site, data_dir=data_dir, force_refresh=refresh_weather)
    times = pd.DatetimeIndex(weather.frame.index)
    planned_surfaces = build_pv_surfaces(site, weather)
    # Optional solarthermische Kollektoren laden denselben Warmwasserspeicher.
    # Ausrichtung/Neigung: Nutzerwert, sonst Hauptdach, sonst Süd 45°.
    solar_thermal_series: np.ndarray | None = None
    solar_thermal_summer_kwh = 0.0
    if (
        bool(getattr(energy.hot_water, "solar_thermal_enabled", False))
        and str(getattr(energy.hot_water, "source", "none") or "none") != "heat_pump"
    ):
        tilt, azimuth = _solar_thermal_orientation(
            site, planned_surfaces, energy.hot_water
        )
        solar_thermal_series = solar_thermal_yield(
            site,
            weather,
            float(getattr(energy.hot_water, "solar_thermal_area_m2", 6.0) or 0.0),
            tilt,
            azimuth,
        )
        local_weather = times.tz_convert(site.timezone)
        solar_thermal_summer_kwh = float(
            np.sum(solar_thermal_series[local_weather.month.isin([5, 6, 7, 8, 9])])
        )
    load = build_load_profile(
        energy,
        weather.frame["temp_air"],
        times=times,
        timezone=site.timezone,
        solar_thermal_summer_kwh=solar_thermal_summer_kwh,
    )
    balcony_info: dict[str, Any] | None = None
    existing_raw = getattr(energy, "existing_pv", None)
    if existing_raw is not None and getattr(existing_raw, "balcony_active", False):
        try:
            load, balcony_info = _apply_balcony(site, weather, existing_raw, load)
        except Exception:  # noqa: BLE001 - Planung soll trotzdem laufen
            LOGGER.exception("Balkonkraftwerk konnte nicht gerechnet werden")
    hot_water_profile = load.hot_water_profile
    hot_water_spec = _hot_water_spec(
        hot_water_profile,
        solar_thermal_series,
        times=times,
        timezone=site.timezone,
    )
    heat_pump_fuel = load.heat_pump_fuel
    mobility = _mobility_savings(energy, energy.tariff, defaults)
    # Ladestrom des E-Autos: Zuhause-Anteil steckt in der Last (ohne PV zum
    # Netzpreis), der Rest wird unterwegs/öffentlich geladen. Beides muss von
    # der Treibstoff-Ersparnis abgezogen werden, sonst wird Sicht (b) geschönt.
    if mobility.get("active"):
        ev_cfg = energy.ev
        _count = max(0, int(getattr(ev_cfg, "count", 1) or 0))
        _km = max(0.0, float(getattr(ev_cfg, "km_per_year", 0) or 0.0))
        _cons = max(0.0, float(getattr(ev_cfg, "consumption_kwh_per_100km", 18) or 0.0))
        _loss = min(0.95, max(0.0, float(getattr(ev_cfg, "charging_loss_pct", 10) or 0.0) / 100.0))
        _total_kwh = _count * _km * _cons / 100.0 / (1.0 - _loss)
        _home_kwh = float(load.ev_annual_kwh)
        _away_kwh = max(0.0, _total_kwh - _home_kwh)
        _public = float(defaults.get("public_charging_eur_kwh", PUBLIC_CHARGING_EUR_KWH_DEFAULT))
        mobility["ev_home_kwh"] = round(_home_kwh, 1)
        mobility["ev_away_kwh"] = round(_away_kwh, 1)
        mobility["public_charging_eur_kwh"] = round(_public, 3)
        mobility["ev_away_cost_eur"] = round(_away_kwh * _public, 0)
    ev_series = load.ev_kwh.to_numpy(dtype=float) if load.ev_annual_kwh > 0 else None
    planned_kwp = (
        0.0
        if all(item.is_assumption for item in planned_surfaces)
        else total_potential_kwp(planned_surfaces)
    )
    if roof_limit:
        pv_surfaces = planned_surfaces
    else:
        pv_surfaces = [
            assumed_pv_surface(
                site,
                weather,
                kwp=UNLIMITED_ROOF_KWP,
                name="Annahme: Dach Süd, 35° (ohne Dachbegrenzung)",
            )
        ]
    assumed = bool(pv_surfaces and all(item.is_assumption for item in pv_surfaces))
    potential = total_potential_kwp(pv_surfaces)
    if assumed:
        max_kwp = min(20.0, float(pv_surfaces[0].kwp))
    else:
        max_kwp = min(20.0, max(0.5, potential))

    household_annual = max(1.0, load.household_annual_kwh)
    max_battery = min(
        1.5 * household_annual / 1000.0,
        1.5 * max_kwp,
        float(defaults.get("max_battery_simulation_kwh", 30.0)),
    )
    if energy.goal.max_battery_kwh is not None:
        max_battery = min(max_battery, float(energy.goal.max_battery_kwh))
    max_battery = max(0.0, max_battery)

    def _steps(limit: float, step: float) -> list[float]:
        if limit <= 0:
            return [0.0]
        values = list(np.arange(0.0, limit + 1e-9, step))
        if not values or values[-1] < limit - 1e-9:
            values.append(round(limit, 3))
        return [round(float(value), 3) for value in values]

    # 0.5 kWp resolution for normal roofs; 1.0 kWp above 12 kWp keeps the
    # full raster below the five-second target on small servers.
    pv_step = 0.5 if max_kwp <= 12.0 else 1.0
    pv_steps = _steps(max_kwp, pv_step)
    battery_steps = market_battery_steps(
        max_battery, getattr(energy.goal, "battery_system", "auto")
    )
    if not battery_steps:
        battery_steps = [0.0]

    rows: list[dict[str, Any]] = []
    pv_matrix: list[np.ndarray] = []
    actual_pv_values: list[float] = []
    used_by_step: list[list[dict[str, Any]]] = []
    for pv_kwp in pv_steps:
        pv_series, actual_kwp, used = combine_pv(pv_surfaces, pv_kwp)
        pv_matrix.append(pv_series)
        actual_pv_values.append(float(actual_kwp))
        used_by_step.append(used)
    totals_grid = _dispatch(
        np.vstack(pv_matrix) if pv_matrix else np.zeros((1, len(times))),
        load.total_kwh.to_numpy(dtype=float),
        np.asarray(battery_steps, dtype=float),
        params,
        hot_water=hot_water_spec,
        ev_load=ev_series,
        export_limit_kw=feed_in_limit_kw,
    )
    for pv_index, pv_kwp in enumerate(pv_steps):
        actual_kwp = actual_pv_values[pv_index]
        used = used_by_step[pv_index]
        for bat_index, battery_kwh in enumerate(battery_steps):
            dhw_totals = None
            if hot_water_spec is not None:
                dhw_totals = {
                    key: float(totals_grid[f"dhw_{key}"][pv_index, bat_index])
                    for key in (
                        "demand",
                        "pv_heat",
                        "pv_heat_hs",
                        "solar_heat",
                        "solar_input",
                        "solar_dumped",
                        "boiler_heat",
                        "pv_electric",
                        "loss",
                        "heating_demand",
                        "heat_pv_heat",
                        "heat_solar_heat",
                        "heat_boiler_heat",
                        "heat_input",
                        "tank_start",
                        "tank_end",
                    )
                }
            hot_water = (
                _hot_water_annual(hot_water_profile, dhw_totals, defaults, energy.tariff)
                if hot_water_profile is not None and dhw_totals is not None
                else None
            )
            econ = _economics(
                actual_kwp,
                battery_kwh,
                {
                    "direct": float(totals_grid["direct"][pv_index, bat_index]),
                    "discharge": float(totals_grid["discharge"][pv_index, bat_index]),
                    "pv": float(totals_grid["pv"][pv_index, bat_index]),
                    "export": float(totals_grid["export"][pv_index, bat_index]),
                    "curtail": float(totals_grid["curtail"][pv_index, bat_index]),
                },
                defaults=defaults,
                assumptions=numeric_assumptions,
                tariff=energy.tariff,
                hot_water=hot_water,
                mobility=mobility,
                heat_pump=heat_pump_fuel,
                curtail_kwh=float(totals_grid["curtail"][pv_index, bat_index]),
                feed_in_limit_kw=feed_in_limit_kw,
            )
            ev_pv_share = (
                float(totals_grid["ev_pv_share"][pv_index, bat_index])
                if ev_series is not None and "ev_pv_share" in totals_grid
                else 0.0
            )
            rows.append(
                {
                    "pv_kwp": float(actual_kwp),
                    "battery_kwh": float(battery_kwh),
                    "autarky": float(totals_grid["autarky"][pv_index, bat_index]),
                    "self_consumption": float(totals_grid["self_consumption"][pv_index, bat_index]),
                    "direct": float(totals_grid["direct"][pv_index, bat_index]),
                    "charge": float(totals_grid["charge"][pv_index, bat_index]),
                    "discharge": float(totals_grid["discharge"][pv_index, bat_index]),
                    "import": float(totals_grid["import"][pv_index, bat_index]),
                    "export": float(totals_grid["export"][pv_index, bat_index]),
                    "loss": float(totals_grid["loss"][pv_index, bat_index]),
                    "standby": float(totals_grid["standby"][pv_index, bat_index]),
                    "cycles": float(totals_grid["cycles"][pv_index, bat_index]),
                    "pv": float(totals_grid["pv"][pv_index, bat_index]),
                    "load": float(totals_grid["load"][pv_index, bat_index]),
                    "export_limited": min(
                        float(totals_grid["export"][pv_index, bat_index]),
                        float(totals_grid["pv"][pv_index, bat_index]) * float(defaults.get("feed_in_limit_pct", 100.0)) / 100.0,
                    ),
                    "ev_pv_share": ev_pv_share,
                    "hot_water": hot_water,
                    "mobility": mobility,
                    "used_surfaces": used,
                    **econ,
                }
            )

    if not rows:  # defensive; pv_steps always contains 0
        raise RuntimeError("Keine Simulationskombination erzeugt")

    economic = max(rows, key=lambda item: (item["npv_eur"], -item["capex_eur"]))
    viable = [item for item in rows if item["npv_eur"] >= -1.0 and item["pv_kwp"] >= 0.6 * max_kwp] or rows
    self_consumption = max(
        viable,
        key=lambda item: (item["self_consumption"] * 100.0 + item["autarky"] * 25.0, -item["capex_eur"]),
    )

    max_pv_rows = sorted(
        [item for item in rows if abs(float(item["pv_kwp"]) - max_kwp) <= 0.51],
        key=lambda item: item["battery_kwh"],
    ) or [economic]
    independent = max_pv_rows[0]
    for index in range(2, len(max_pv_rows)):
        earlier = max_pv_rows[index - 2]
        current = max_pv_rows[index]
        delta_capacity = max(current["battery_kwh"] - earlier["battery_kwh"], 1e-9)
        gain_per_kwh = (current["autarky"] - earlier["autarky"]) / delta_capacity
        if gain_per_kwh < 0.005 and current["autarky"] >= 0.35:
            independent = max_pv_rows[index - 1]
            break
        independent = current

    battery_system = getattr(energy.goal, "battery_system", "auto")
    need_12 = _backup_need(load, battery_config, 12.0, battery_system)
    need_24 = _backup_need(load, battery_config, 24.0, battery_system)
    selected_hours = float(energy.goal.backup_hours or 12.0)
    selected_need = _backup_need(load, battery_config, selected_hours, battery_system)
    backup_capacity = max(
        float(independent["battery_kwh"]),
        float(selected_need["nominal_battery_kwh"]),
    )
    pv_series_backup, actual_backup_pv, _used = combine_pv(pv_surfaces, float(independent["pv_kwp"]))
    backup_totals = _dispatch(
        pv_series_backup,
        load.total_kwh.to_numpy(dtype=float),
        np.asarray([backup_capacity], dtype=float),
        params,
        reserve_fraction=min(0.9, max(float(getattr(battery_config, "backup_reserve", 0.2) or 0.2), params.soc_min)),
        hot_water=hot_water_spec,
        ev_load=ev_series,
        export_limit_kw=feed_in_limit_kw,
    )
    backup_dhw_totals = None
    if hot_water_spec is not None:
        backup_dhw_totals = {
            key: float(backup_totals[f"dhw_{key}"][0])
            for key in (
                "demand",
                "pv_heat",
                "pv_heat_hs",
                "solar_heat",
                "solar_input",
                "solar_dumped",
                "boiler_heat",
                "pv_electric",
                "loss",
                "heating_demand",
                "heat_pv_heat",
                "heat_solar_heat",
                "heat_boiler_heat",
                "heat_input",
                "tank_start",
                "tank_end",
            )
        }
    backup_hot_water = (
        _hot_water_annual(hot_water_profile, backup_dhw_totals, defaults, energy.tariff)
        if hot_water_profile is not None and backup_dhw_totals is not None
        else None
    )
    backup_econ = _economics(
        actual_backup_pv,
        backup_capacity,
        {
            "direct": float(backup_totals["direct"][0]),
            "discharge": float(backup_totals["discharge"][0]),
            "pv": float(backup_totals["pv"][0]),
            "export": float(backup_totals["export"][0]),
            "curtail": float(backup_totals["curtail"][0]),
        },
        defaults=defaults,
        assumptions=numeric_assumptions,
        tariff=energy.tariff,
        hot_water=backup_hot_water,
        mobility=mobility,
        heat_pump=heat_pump_fuel,
        curtail_kwh=float(backup_totals["curtail"][0]),
        feed_in_limit_kw=feed_in_limit_kw,
    )
    backup = {
        "pv_kwp": round(actual_backup_pv, 2),
        "battery_kwh": round(backup_capacity, 1),
        "autarky": float(backup_totals["autarky"][0]),
        "self_consumption": float(backup_totals["self_consumption"][0]),
        "direct": float(backup_totals["direct"][0]),
        "charge": float(backup_totals["charge"][0]),
        "discharge": float(backup_totals["discharge"][0]),
        "import": float(backup_totals["import"][0]),
        "export": float(backup_totals["export"][0]),
        "loss": float(backup_totals["loss"][0]),
        "standby": float(backup_totals["standby"][0]),
        "cycles": float(backup_totals["cycles"][0]),
        "pv": float(backup_totals["pv"][0]),
        "load": float(backup_totals["load"][0]),
        "export_limited": min(
            float(backup_totals["export"][0]),
            float(backup_totals["pv"][0]) * float(defaults.get("feed_in_limit_pct", 100.0)) / 100.0,
        ),
        "ev_pv_share": (
            float(backup_totals["ev_pv_share"][0])
            if ev_series is not None and "ev_pv_share" in backup_totals
            else 0.0
        ),
        "hot_water": backup_hot_water,
        "mobility": mobility,
        "used_surfaces": [],
        **backup_econ,
    }

    base_key = str(energy.goal.primary)
    if base_key not in ("economics", "self_consumption", "autarky", "backup"):
        base_key = "economics"
    base = {
        "economics": economic,
        "self_consumption": self_consumption,
        "autarky": independent,
        "backup": backup,
    }[base_key]

    # Detailed monthly balance and optional time series for the selected base.
    pv_series_base, actual_base, used_base = combine_pv(pv_surfaces, float(base["pv_kwp"]))
    detail = _dispatch(
        pv_series_base,
        load.total_kwh.to_numpy(dtype=float),
        np.asarray([float(base["battery_kwh"])], dtype=float),
        params,
        reserve_fraction=(
            min(0.9, max(float(getattr(battery_config, "backup_reserve", 0.2) or 0.2), params.soc_min))
            if base_key == "backup"
            else 0.0
        ),
        keep_series=True,
        hot_water=hot_water_spec,
        ev_load=ev_series,
        export_limit_kw=feed_in_limit_kw,
    )
    monthly = _monthly_balance(
        times, pv_series_base, load.total_kwh.to_numpy(dtype=float), detail, site.timezone
    )
    base = dict(base)
    base["pv_kwp"] = actual_base
    base["used_surfaces"] = used_base
    base["autarky"] = float(detail["autarky"][0])
    base["self_consumption"] = float(detail["self_consumption"][0])
    base["import"] = float(detail["import"][0])
    base["export"] = float(detail["export"][0])
    base["pv"] = float(detail["pv"][0])
    base["load"] = float(detail["load"][0])
    base["direct"] = float(detail["direct"][0])
    base["charge"] = float(detail["charge"][0])
    base["discharge"] = float(detail["discharge"][0])
    base["loss"] = float(detail["loss"][0])
    base["standby"] = float(detail["standby"][0])
    base["cycles"] = float(detail["cycles"][0])
    base["export_limited"] = min(
        base["export"], base["pv"] * float(defaults.get("feed_in_limit_pct", 100.0)) / 100.0
    )
    base["ev_pv_share"] = (
        float(detail["ev_pv_share"][0]) if ev_series is not None and "ev_pv_share" in detail else 0.0
    )

    hot_water_summary = base.get("hot_water")
    if hot_water_profile is not None and hot_water_spec is not None:
        detail_dhw_totals = {
            key: float(detail[f"dhw_{key}"][0])
            for key in (
                "demand",
                "pv_heat",
                "pv_heat_hs",
                "solar_heat",
                "solar_input",
                "solar_dumped",
                "boiler_heat",
                "pv_electric",
                "loss",
                "heating_demand",
                "heat_pv_heat",
                "heat_solar_heat",
                "heat_boiler_heat",
                "heat_input",
                "tank_start",
                "tank_end",
            )
        }
        hot_water_summary = _hot_water_annual(
            hot_water_profile, detail_dhw_totals, defaults, energy.tariff
        )

        def _season_share(months: tuple[int, ...], key: str = "dhw_pv_kwh") -> float:
            demand = sum(
                float(item.get("dhw_demand_kwh", 0.0))
                for item in monthly
                if int(item.get("month", 0)) in months
            )
            heat = sum(
                float(item.get(key, 0.0))
                for item in monthly
                if int(item.get("month", 0)) in months
            )
            return heat / demand if demand > 0 else 0.0

        hot_water_summary["summer_share"] = round(_season_share((5, 6, 7, 8, 9)), 4)
        hot_water_summary["winter_share"] = round(_season_share((11, 12, 1, 2, 3)), 4)
        hot_water_summary["solar_summer_share"] = round(
            _season_share((5, 6, 7, 8, 9), "dhw_solar_kwh"), 4
        )
        hot_water_summary["solar_winter_share"] = round(
            _season_share((11, 12, 1, 2, 3), "dhw_solar_kwh"), 4
        )
        hot_water_summary["solar_summer_high"] = (
            hot_water_summary["solar_configured"]
            and hot_water_summary["solar_summer_share"] > 0.85
        )
        hot_water_summary["boiler_runtime_avoidable"] = (
            hot_water_summary["summer_share"] > 0.85
        )
        hot_water_summary["summer_pv_kwh"] = round(
            sum(
                float(item.get("dhw_pv_kwh", 0.0))
                for item in monthly
                if int(item.get("month", 0)) in (5, 6, 7, 8, 9)
            ),
            1,
        )
        hot_water_summary["summer_solar_kwh"] = round(
            sum(
                float(item.get("dhw_solar_kwh", 0.0))
                for item in monthly
                if int(item.get("month", 0)) in (5, 6, 7, 8, 9)
            ),
            1,
        )
        base["hot_water"] = hot_water_summary
    mobility_summary = {**mobility, "pv_share": base.get("ev_pv_share", 0.0)}

    # ------------------------------------------------------------------
    # Dynamischer Tarif: ehrlicher Vergleich Festpreis / dynamisch /
    # preisoptimiert.  Nur wenn der Nutzer den dynamischen Tarif gewählt hat,
    # damit normale Planungen ohne Netzzugriff und ohne zusätzliche Laufzeit
    # bleiben.
    # ------------------------------------------------------------------
    warnings: list[str] = []
    price_comparison: dict[str, Any] | None = None
    price_series: PriceSeries | None = None
    if str(getattr(energy.tariff, "type", "fixed")) == "dynamic":
        try:
            price_series = load_price_series(country, data_dir=data_dir)
            price_comparison = _price_comparison(
                pv=np.asarray(pv_series_base, dtype=float),
                load=load.total_kwh.to_numpy(dtype=float),
                ev_load=ev_series,
                capacity=float(base["battery_kwh"]),
                params=params,
                detail=detail,
                tariff=energy.tariff,
                strategy=energy.price_strategy,
                times=times,
                timezone=site.timezone,
                price_series=price_series,
                ev_config=energy.ev,
            )
            warnings.extend(price_comparison.get("warnings") or [])
        except Exception:  # noqa: BLE001 - Vergleich darf Planung nicht sprengen
            LOGGER.exception("Dynamischer Tarifvergleich fehlgeschlagen")
            price_comparison = {
                "enabled": False,
                "error": "Der dynamische Tarifvergleich konnte nicht gerechnet werden.",
                "warnings": [
                    "Der dynamische Tarifvergleich konnte nicht gerechnet werden. "
                    "Bitte Preisannahmen prüfen."
                ],
            }
            warnings.extend(price_comparison["warnings"])

    def _financial_band(row: dict[str, Any]) -> dict[str, Any]:
        pv_values = defaults.get("capex_pv_range_eur_kwp") or [defaults["capex_pv_eur_kwp"]] * 2
        battery_values = defaults.get("capex_battery_range_eur_kwh") or [
            defaults["capex_battery_eur_kwh"]
        ] * 2
        totals_for_econ = {
            "direct": float(row["direct"]),
            "discharge": float(row["discharge"]),
            "pv": float(row["pv"]),
            "export": float(row["export"]),
            "curtail": float(row.get("curtailed_by_feed_in_limit_kwh") or 0.0),
        }
        common = {
            "defaults": defaults,
            "assumptions": numeric_assumptions,
            "tariff": energy.tariff,
            "hot_water": row.get("hot_water"),
            "mobility": row.get("mobility"),
            "heat_pump": heat_pump_fuel,
            "curtail_kwh": float(row.get("curtailed_by_feed_in_limit_kwh") or 0.0),
            "feed_in_limit_kw": feed_in_limit_kw,
            "extra_replacement_eur": float(row.get("extra_replacement_eur") or 0.0),
            "extra_replacement_year": row.get("extra_replacement_year"),
        }
        low = _economics(
            float(row["pv_kwp"]),
            float(row["battery_kwh"]),
            totals_for_econ,
            capex_pv_override=float(min(pv_values)),
            capex_battery_override=float(min(battery_values)),
            **common,
        )
        high = _economics(
            float(row["pv_kwp"]),
            float(row["battery_kwh"]),
            totals_for_econ,
            capex_pv_override=float(max(pv_values)),
            capex_battery_override=float(max(battery_values)),
            **common,
        )
        total = row.get("total_package") or {}
        total_low = low.get("total_package") or {}
        total_high = high.get("total_package") or {}
        return {
            "capex_eur": {
                "low": int(round(min(low["capex_eur"], high["capex_eur"]))),
                "base": int(round(row["capex_eur"])),
                "high": int(round(max(low["capex_eur"], high["capex_eur"]))),
            },
            "npv_eur": {
                "low": int(round(min(low["npv_eur"], high["npv_eur"]))),
                "base": int(round(row["npv_eur"])),
                "high": int(round(max(low["npv_eur"], high["npv_eur"]))),
            },
            "payback_years": {
                "low": low["payback_years"],
                "base": row["payback_years"],
                "high": high["payback_years"],
            },
            "total_npv_eur": {
                "low": int(round(min(total_low.get("npv_eur", 0), total_high.get("npv_eur", 0)))),
                "base": int(round(total.get("npv_eur", row["npv_eur"]))),
                "high": int(round(max(total_low.get("npv_eur", 0), total_high.get("npv_eur", 0)))),
            },
            "total_payback_years": {
                "low": total_low.get("payback_years"),
                "base": total.get("payback_years"),
                "high": total_high.get("payback_years"),
            },
        }

    variant_specs = [
        (
            "economics",
            "Wirtschaftlich",
            "Bester Kapitalwert unter deinen Annahmen – oft nahe der vollen Dachnutzung, "
            "Speicher nur so groß, wie er sich rechnet.",
            economic,
        ),
        (
            "self_consumption",
            "Eigenverbrauch",
            "Möglichst viel Solarstrom selbst nutzen, ohne die Wirtschaftlichkeit aus den Augen zu verlieren.",
            self_consumption,
        ),
        (
            "autarky",
            "Unabhängig",
            "Volle Dachnutzung und Speicher bis zum Knick der Autarkiekurve.",
            independent,
        ),
        (
            "backup",
            "Notstrom / Ersatzstrom",
            "Auslegung für die ganze Wohnung: ein mittlerer Wintertag mit der gewählten Dauer.",
            backup,
        ),
    ]
    variants: list[dict[str, Any]] = []
    for key, label, description, row in variant_specs:
        variant_warnings: list[str] = []
        if key == "backup":
            variant_warnings.extend(
                [
                    "Ersatzstrom für die ganze Wohnung braucht eine Netztrennung/Umschalteinrichtung "
                    "durch eine Elektrofachkraft.",
                    "Wechselrichter-Notstromleistung muss die Spitzenlast dreiphasig abdecken; "
                    "Schieflast und Anlaufströme von Wärmepumpe/Herd prüfen.",
                ]
            )
            if backup_capacity > 20:
                variant_warnings.append(
                    "Der rechnerische Speicher für die ganze Wohnung ist sehr groß. "
                    "Prüfe, ob 12 h statt 24 h oder eine kleinere Notstromversorgung besser passt."
                )
        if row["npv_eur"] < 0:
            variant_warnings.append("Unter diesen Annahmen ist der Kapitalwert negativ.")
        record = _record(row, key, label, description=description, warnings=variant_warnings)
        record["band"] = {**_variant_band(row, rows), **_financial_band(row)}
        record["is_recommended"] = key == base_key
        variants.append(record)

    # ------------------------------------------------------------------
    # Bestandsanlage: drei Wege (Weiterbetreiben, Erweitern, Repowering)
    # ------------------------------------------------------------------
    existing_payload: dict[str, Any] = {"present": False, "pathways": []}
    existing_cfg = getattr(energy, "existing_pv", None)
    if existing_cfg is not None and getattr(existing_cfg, "active", False):
        try:
            existing_payload = _build_existing_pathways(
                site=site,
                weather=weather,
                energy=energy,
                existing=existing_cfg,
                planned_surfaces=pv_surfaces,
                hot_water_spec=hot_water_spec,
                hot_water_profile=hot_water_profile,
                load=load,
                params=params,
                battery_steps=battery_steps,
                defaults=defaults,
                assumptions=numeric_assumptions,
                mobility=mobility,
                heat_pump_fuel=heat_pump_fuel,
                max_kwp=max_kwp,
                ev_series=ev_series,
                reference_year=reference,
            )
        except Exception:  # noqa: BLE001 - never break the whole simulation
            # The existing-plant card must not make the standard planning
            # result unusable.  The error is still visible in the log.
            LOGGER.exception("Bestandsanlage konnte nicht gerechnet werden")
            existing_payload = {
                "present": True,
                "kwp": float(getattr(existing_cfg, "kwp", 0.0) or 0.0),
                "pathways": [],
                "warnings": [
                    "Die Bestandsanlage konnte nicht gerechnet werden. "
                    "Bitte Angaben prüfen."
                ],
            }

    recommended = next(item for item in variants if item["key"] == base_key)
    # Ersatzstrom für die ganze Wohnung: Stundenmittelwerte unterschätzen die
    # Momentanspitzen (Herd, Wasserkocher, Backofen, Waschmaschine) deutlich.
    # Haushalt: mindestens 6 kW, sonst 2,5 × höchster Stundenmittelwert.
    # Wärmepumpe: höchste stündliche elektrische Leistung zusätzlich (läuft im
    # Winter durch). Die Wallbox wird im Notstrombetrieb gesperrt.
    household_series = getattr(load, "household_kwh", None)
    household_hourly_peak = float(household_series.max()) if household_series is not None and len(household_series) else 0.0
    household_peak_kw = max(6.0, 2.5 * household_hourly_peak)
    hp_series = getattr(load, "heat_pump_electric_kwh", None)
    heat_pump_peak_kw = float(hp_series.max()) if hp_series is not None and len(hp_series) else 0.0
    recommended_backup_kw = float(round(household_peak_kw + heat_pump_peak_kw + 0.49, 0))
    backup_info = {
        "scope": "whole_home",
        "hours_selected": selected_hours,
        "hours_12": need_12,
        "hours_24": need_24,
        "selected": selected_need,
        "average_winter_day_kwh": round(load.winter_daily_kwh, 2),
        "peak_load_kw": round(load.peak_load_kw, 2),
        "household_peak_kw": round(household_peak_kw, 1),
        "heat_pump_peak_kw": round(heat_pump_peak_kw, 1),
        "recommended_inverter_backup_kw": recommended_backup_kw,
        "phases": 3,
        "notes": [
            "Ersatzstrom für die ganze Wohnung, nicht nur für einzelne Notstromkreise.",
            "Dreiphasige Notstromversorgung vorsehen; Schieflast und Anlaufströme von Wärmepumpe, "
            "Herd und Wallbox mit der Elektrofachkraft prüfen.",
            "Netztrennung, Umschalteinrichtung und Erdung müssen von einer Elektrofachkraft "
            "ausgelegt und abgenommen werden. Keine USV-Garantie.",
            "Die Wallbox im Notstrombetrieb sperren – ein E-Auto würde den Speicher in kurzer "
            "Zeit leeren und die Notstromleistung überschreiten.",
            "Die empfohlene Notstromleistung ist eine Schätzung aus typischen Momentanspitzen "
            "(mind. 6 kW Haushalt plus Wärmepumpe). Viele Hybrid-Wechselrichter liefern im "
            "Notstrom weniger als ihre Nennleistung – Datenblatt prüfen.",
        ],
    }

    if assumed:
        warnings.append(
            "Im Planer sind noch keine Module platziert. Die Simulation nimmt eine Südfläche "
            "mit 35° Neigung und bis zu 20 kWp an – klar als Annahme gekennzeichnet."
        )
    if weather.is_fallback:
        warnings.extend(weather.warnings or [])
    if economic["npv_eur"] < 0:
        warnings.append(
            "Unter deinen Annahmen rechnet sich die Anlage nicht. Die wirtschaftliche Variante "
            "zeigt den kleinsten Verlust; prüfe Preise, Förderung oder eine kleinere Anlage."
        )
    if potential < 4.0 and not assumed:
        warnings.append(
            f"Auf dem geplanten Dach liegen nur {potential:.1f} kWp. Für eine wirtschaftliche "
            "Anlage ist das wenig – prüfe weitere Flächen."
        )
    if load.peak_load_kw > 15:
        warnings.append(
            "Deine geschätzte Spitzenlast ist hoch. Hausanschluss und Gleichzeitigkeit von "
            "Wallbox, Wärmepumpe und Speicher mit der Elektrofachkraft prüfen."
        )
    if hot_water_summary and hot_water_summary.get("plausibility_warning"):
        warnings.append(str(hot_water_summary["plausibility_warning"]))
    if hot_water_summary and hot_water_summary.get("buffer_warning"):
        warnings.append(str(hot_water_summary["buffer_warning"]))
    if (
        hot_water_summary
        and hot_water_summary.get("buffer_mode")
        and hot_water_summary.get("buffer_heating_enabled")
    ):
        warnings.append(
            "Der Heizstab ist leistungsbegrenzt: Im Winter deckt er nur einen "
            "kleinen Teil der Heizwärme, im Frühjahr und Herbst mehr. Die "
            "Pufferspeicher-Verluste sind als Annahme abgezogen."
        )
    if hot_water_summary and hot_water_summary.get("solar_summer_high"):
        warnings.append(
            "Die Solarthermie deckt im Sommer über 85 % des Warmwassers. Ein zusätzlicher "
            "Heizstab für PV-Überschuss bringt im Sommer wenig – eher im Frühjahr und Herbst."
        )
    if (
        energy.heat_pump.active
        and energy.heat_pump.use_fuel_demand
        and not (heat_pump_fuel and heat_pump_fuel.get("active"))
    ):
        warnings.append(
            "Für die Wärmepumpe aus dem Brennstoffverbrauch fehlt ein eingetragener "
            "Jahresverbrauch. Wir schätzen den Wärmebedarf weiter aus Fläche und Baujahr."
        )

    # Sources & assumptions for the UI/PDF.
    assumptions_list: list[dict[str, Any]] = []
    for item in SOURCES:
        if item["key"].endswith(("_at", "_de")) and not item["key"].endswith(country.lower()):
            continue
        assumptions_list.append(dict(item))
    assumptions_list.extend(
        [
            {
                "key": "retail_ct_kwh",
                "label": "Strompreis",
                "value": round(float(energy.tariff.retail_ct_kwh), 2),
                "unit": "ct/kWh",
                "source": "Nutzerangabe oder Landesstandardwert",
                "year": 2026,
            },
            {
                "key": "feed_in_ct_kwh",
                "label": "Einspeisevergütung",
                "value": round(float(energy.tariff.feed_in_ct_kwh), 2),
                "unit": "ct/kWh",
                "source": "Nutzerangabe oder Landesstandardwert",
                "year": 2026,
            },
            {
                "key": "max_kwp",
                "label": "Dachpotenzial",
                "value": round(max_kwp, 2),
                "unit": "kWp",
                "source": "Planer-Flächen" if not assumed else "Annahme Süd 35° (keine Module platziert)",
                "year": 2026,
            },
            {
                "key": "max_battery",
                "label": "untersuchter Speicherkorridor",
                "value": round(max_battery, 1),
                "unit": "kWh",
                "source": "HTW-Obergrenze min(1,5 × Haushaltsstrom/1.000, 1,5 × kWp)",
                "year": 2026,
            },
            {
                "key": "weather_source",
                "label": "Wetterjahr",
                "value": weather.source,
                "unit": "",
                "source": weather.attribution,
                "year": weather.year,
            },
        ]
    )

    if hot_water_summary and hot_water_summary.get("solar_configured"):
        assumptions_list.append(
            {
                "key": "solar_thermal_detail",
                "label": "Solarthermie (Detail)",
                "value": (
                    f"{float(hot_water_summary.get('solar_area_m2') or 0):g} m² Flachkollektor, "
                    "η0 0,75, a1 3,5 W/(m²K), a2 0,015 W/(m²K²), "
                    "Kollektor-Mitteltemperatur 48 °C, 11 % Systemverluste"
                ),
                "unit": "",
                "source": "Annahme SolarSicht nach gängigen Flachkollektor-Kennwerten "
                          "(z. B. SPF/ISE); Einstrahlung aus denselben Wetterdaten wie die PV",
                "year": 2026,
            }
        )

    if existing_payload.get("present"):
        assumptions_list.append(
            {
                "key": "existing_pv_detail",
                "label": "Bestehende PV-Anlage (Detail)",
                "value": (
                    f"{_de_number(existing_payload.get('kwp') or 0)} kWp, Baujahr "
                    f"{existing_payload.get('install_year')}, "
                    f"Alterung {_de_number(existing_payload.get('degradation_pct') or 0)} %/Jahr, "
                    f"Faktor {_de_number(existing_payload.get('degradation_factor') or 1, 3)}, "
                    f"Ertrag ca. {_de_number(existing_payload.get('annual_kwh') or 0, 0)} kWh/Jahr, "
                    f"genehmigte Einspeiseleistung ca. "
                    f"{_de_number(existing_payload.get('approved_feed_in_kw') or 0)} kW"
                    + (
                        " (Annahme aus kWp)"
                        if existing_payload.get("approved_feed_in_assumed")
                        else ""
                    )
                ),
                "unit": "",
                "source": "Nutzerangabe; Ertrag aus derselben PV-Simulation, "
                          "Alterung als Fachwert (Standard 0,5 %/Jahr) – Annahme",
                "year": reference,
            }
        )

    if feed_in_limit_kw is not None:
        assumptions_list.append(
            {
                "key": "feed_in_limit_kw",
                "label": "Einspeisebegrenzung",
                "value": round(feed_in_limit_kw, 2),
                "unit": "kW",
                "source": "Nutzerangabe; stündliche Begrenzung der Netzeinspeisung "
                          "(Vorgabe des Netzbetreibers) – Überschuss wird abgeregelt",
                "year": reference,
            }
        )

    if mobility_summary.get("active"):
        assumptions_list.append(
            {
                "key": "mobility_fuel",
                "label": "Treibstoffpreis",
                "value": mobility_summary.get("fuel_price_eur_per_l"),
                "unit": "€/l",
                "source": "Nutzerangabe oder Landesstandardwert, Annahme Stand Nov. 2026 – bitte anpassen",
                "year": 2026,
            }
        )
        assumptions_list.append(
            {
                "key": "mobility_escalation",
                "label": "Kraftstoffpreis-Steigerung",
                "value": mobility_summary.get("fuel_price_escalation_pct"),
                "unit": "%/a",
                "source": "Annahme, im Tarif einstellbar",
                "year": 2026,
            }
        )
    if hot_water_summary and hot_water_summary.get("configured"):
        annual_fuel_quantity = hot_water_summary.get("annual_fuel_quantity")
        annual_fuel_text = (
            f", Jahresverbrauch {annual_fuel_quantity:.3g} "
            f"{hot_water_summary.get('quantity_unit_label', '')}"
            if annual_fuel_quantity
            else ""
        )
        assumptions_list.append(
            {
                "key": "hot_water",
                "label": "Warmwasser",
                "value": (
                    f"{hot_water_summary.get('demand_kwh', 0):.0f} kWh Wärme/Jahr, "
                    f"Speicher {hot_water_summary.get('tank_kwh', 0):.1f} kWh, "
                    f"PV-Anteil {hot_water_summary.get('pv_share', 0) * 100:.0f} %"
                    f"{annual_fuel_text}"
                ),
                "unit": "",
                "source": "Nutzerangabe; Kesselwirkungsgrade sind Sommer-Teillastannahmen, "
                          "Jahresnutzungsgrade Jahresmittelannahmen – keine Normnutzungsgrade",
                "year": 2026,
            }
        )
    if heat_pump_fuel and heat_pump_fuel.get("active"):
        assumptions_list.append(
            {
                "key": "heat_pump_fuel",
                "label": "Wärmepumpe aus Brennstoffverbrauch",
                "value": (
                    f"{heat_pump_fuel.get('wp_heat_kwh', 0):.0f} kWh Wärme/Jahr, "
                    f"{heat_pump_fuel.get('wp_electric_kwh', 0):.0f} kWh Strom/Jahr; "
                    f"entfallender Brennstoff {heat_pump_fuel.get('avoided_fuel_units', 0):.2f} "
                    f"{heat_pump_fuel.get('fuel_unit_label', '')}"
                ),
                "unit": "",
                "source": "Nutzerangabe zum Jahresverbrauch; JAZ und Heizwärmebedarf "
                          "aus dem eingetragenen Brennstoffverbrauch",
                "year": 2026,
            }
        )

    if price_comparison and price_comparison.get("enabled"):
        assumptions_list.append(
            {
                "key": "dynamic_tariff",
                "label": "Dynamischer Tarif",
                "value": (
                    f"Endpreis = (Börsenpreis + {_de_number(price_comparison['assumptions']['markup_ct_kwh'], 2)} ct) "
                    f"× (1 + {_de_number(price_comparison['assumptions']['vat_pct'], 1)} %) "
                    f"+ {_de_number(price_comparison['assumptions']['grid_fees_ct_kwh'], 2)} ct Netz/Abgaben; "
                    f"Grundgebühr {_de_number(price_comparison['assumptions']['base_fee_eur_month'], 2)} €/Monat"
                ),
                "unit": "",
                "source": (
                    f"Börsenpreise: {price_comparison.get('source')} "
                    f"({price_comparison.get('reference_period')}); "
                    + (
                        "Offline-Näherung, keine echten Preise. "
                        if price_comparison.get("is_fallback")
                        else ""
                    )
                    + "Aufschläge/Netzanteil sind Annahmen und im Formular änderbar."
                ),
                "year": reference,
            }
        )
        assumptions_list.append(
            {
                "key": "dynamic_strategy",
                "label": "Preisoptimierte Batterie",
                "value": (
                    f"Verschleiß {_de_number(price_comparison['assumptions']['battery_wear_ct_kwh'], 2)} ct/kWh, "
                    f"Roundtrip {_de_number(price_comparison['assumptions']['roundtrip_efficiency'] * 100, 0)} %, "
                    f"Vorausschau {price_comparison['assumptions']['horizon_hours']} h"
                ),
                "unit": "",
                "source": "Annahme: Day-Ahead-Preise für den nächsten Tag bekannt, PV aus Profilwerten; "
                          "deterministische Heuristik, kein Optimierer.",
                "year": reference,
            }
        )

    compute_ms = int(round((time.perf_counter() - started) * 1000))
    existing_present = bool(existing_payload.get("present"))
    grid_registration = _grid_registration_info(country, existing_present)
    planning_checklist = [
        "Anlage vor dem Bau beim Netzbetreiber anmelden; die Einspeiseleistung wird "
        "vom Netzbetreiber festgelegt (ggf. Begrenzung).",
        grid_registration["country_note"],
    ]
    if existing_present:
        planning_checklist.extend(
            [
                "Erweiterung, Repowering oder Leistungserhöhung vor dem Bau neu "
                "beantragen (Netzzugang/Anschluss) – ohne Genehmigung nicht mehr "
                "einspeisen als bisher genehmigt.",
                "Beim Netzbetreiber nachfragen, welche Einspeiseleistung bisher "
                "genehmigt ist – die Angabe in der Planung ist eine Annahme.",
            ]
        )
    off_grid = getattr(energy, "grid_connection", "grid") == "off_grid"
    if off_grid:
        planning_checklist = [
            "Inselanlage: keine Netzanmeldung und keine Einspeisung – was Haus und "
            "Akku nicht aufnehmen, regelt der Wechselrichter ab.",
            "Inselwechselrichter mit genug Dauer- und Spitzenleistung für die größten "
            "Verbraucher wählen (Anlaufströme von Pumpen, Kompressoren).",
            "Für lange Schlechtwetterphasen im Winter Ersatzstrom einplanen "
            "(Generator) – die Menge steht in der Auswertung als Ersatzstrom.",
        ]
    elif feed_in_limit_kw is not None:
        planning_checklist.append(
            f"Einspeisebegrenzung {_de_number(feed_in_limit_kw)} kW: Der Wechselrichter "
            "wird auf diese Leistung begrenzt; Überschuss wird abgeregelt."
        )
    existing_pv_text = None
    if existing_payload.get("present") and existing_payload.get("recommendation"):
        existing_pv_text = (
            f"Zusätzlich zu deinen {_de_number(existing_payload.get('kwp') or 0)} kWp "
            f"Bestand: {existing_payload['recommendation']['label']} – "
            f"{existing_payload['recommendation']['reason']}"
        )
        if str(existing_payload["recommendation"].get("pathway") or "") in (
            "extend",
            "repower",
        ) or float(existing_payload["recommendation"].get("new_kwp") or 0.0) > 0:
            existing_pv_text += (
                " Mehr Leistung als bisher nur nach neuer Genehmigung durch den "
                "Netzbetreiber."
            )
    curtailment_source: dict[str, Any] = base
    if existing_payload.get("present") and existing_payload.get("recommendation"):
        rec = existing_payload["recommendation"]
        match = next(
            (
                item
                for item in (existing_payload.get("pathways") or [])
                if item.get("key") == rec.get("pathway")
                and item.get("subvariant") == rec.get("subvariant")
            ),
            None,
        )
        if match is not None:
            curtailment_source = match
    result: dict[str, Any] = {
        "site_id": site.id,
        "run_id": f"sz_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}",
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "compute_ms": compute_ms,
        "country": country,
        "currency": "EUR",
        "inputs": {
            "roof_limit": bool(roof_limit),
            "planned_kwp": round(planned_kwp, 2),
            "load": annual_energy_summary(load),
            "household_annual_kwh": round(load.household_annual_kwh, 1),
            "ev_annual_kwh": round(load.ev_annual_kwh, 1),
            "heat_pump_annual_kwh": round(load.heat_pump_annual_kwh, 1),
            "heat_pump_heat_kwh": round(load.heat_pump_heat_annual_kwh, 1),
            "other_annual_kwh": round(load.other_annual_kwh, 1),
            "hot_water_thermal_kwh": round(load.hot_water_annual_kwh, 1),
            "hot_water": hot_water_summary,
            "heat_pump_fuel": heat_pump_fuel,
            "mobility": mobility_summary,
            "pv_surfaces": [
                {
                    "surface_id": item.surface_id,
                    "name": item.name,
                    "kwp": round(item.kwp, 3),
                    "azimuth": round(item.azimuth, 1),
                    "tilt": round(item.tilt, 1),
                    "annual_kwh_per_kwp": round(item.annual_specific_kwh_per_kwp, 1),
                    "annual_kwh_full": round(item.annual_specific_kwh_per_kwp * item.kwp, 1),
                    "shadow_loss_pct": item.shadow_loss_pct,
                    "is_assumption": item.is_assumption,
                }
                for item in pv_surfaces
            ],
            "max_kwp": round(max_kwp, 2),
            "max_battery_kwh": round(max_battery, 1),
            "existing_pv": (
                {
                    "present": bool(existing_payload.get("present")),
                    "kwp": existing_payload.get("kwp"),
                    "annual_kwh": existing_payload.get("annual_kwh"),
                    "age_years": existing_payload.get("age_years"),
                    "operation": existing_payload.get("operation"),
                }
                if existing_payload.get("present")
                else {"present": False}
            ),
        },
        "recommendation": {
            "variant": recommended["key"],
            "label": recommended["label"],
            "pv_kwp": recommended["band"]["pv_kwp"],
            "battery_kwh": recommended["band"]["battery_kwh"],
            "autarky": recommended["band"]["autarky"],
            "reason": _reason(
                goal=recommended["key"],
                base=base,
                load=load,
                max_kwp=max_kwp,
                max_battery=max_battery,
                backup=selected_need,
                fallback=assumed,
            ),
            "existing_pv": existing_payload.get("recommendation"),
            "existing_pv_text": existing_pv_text or (balcony_info or {}).get("text"),
        },
        "balcony": balcony_info,
        "existing_pv": existing_payload,
        "feed_in_limit_kw": (
            None if feed_in_limit_kw is None else round(feed_in_limit_kw, 2)
        ),
        "grid_registration": grid_registration,
        "checklist": planning_checklist,
        "off_grid": off_grid,
        "curtailment": {
            "feed_in_limit_kw": (
                None if feed_in_limit_kw is None else round(feed_in_limit_kw, 2)
            ),
            "curtailed_kwh": round(
                float(curtailment_source.get("curtailed_by_feed_in_limit_kwh") or 0.0), 1
            ),
            "loss_eur": int(
                round(float(curtailment_source.get("curtailment_loss_eur") or 0.0))
            ),
        },
        "variants": variants,
        "curves": _curve_payload(rows),
        "monthly": monthly,
        "backup": backup_info,
        "hot_water": hot_water_summary,
        "heat_pump_fuel": heat_pump_fuel,
        "mobility": mobility_summary,
        "ev_pv_share": round(float(base.get("ev_pv_share") or 0.0), 4),
        "economics": {
            "pv_only": base.get("pv_only"),
            "total_package": base.get("total_package"),
            "notes": [
                "Sicht (a) „PV-Anlage allein“: Strom mit versus ohne PV. E-Auto und "
                "Warmwasser sind Lasten; Warmwasser aus PV zählt als echte PV-Nutzung.",
                "Sicht (b) „Gesamtpaket mit E-Auto-Umstieg“: zusätzlich Treibstoff- und "
                "Wartungs-/Steuerdifferenz gegenüber dem Verbrenner. Die Anschaffung des "
                "E-Autos ist nur enthalten, wenn du einen Mehrpreis eingetragen hast.",
                "Entgangene Einspeisevergütung ist in beiden Sichten bereits im "
                "Strom-Cashflow enthalten (die PV-KWh wird nicht doppelt vergütet).",
            ],
        },
        "price_comparison": price_comparison,
        "warnings": [
            *warnings,
            *(
                str(item)
                for item in (existing_payload.get("warnings") or [])
                if str(item) not in warnings
            ),
        ],
        "assumptions": assumptions_list,
        "sources": [
            dict(item)
            for item in SOURCES
            if not item["key"].endswith(("_at", "_de")) or item["key"].endswith(country.lower())
        ],
        "meta": {
            "weather_source": weather.source,
            "weather_year": weather.year,
            "weather_attribution": weather.attribution,
            "weather_fallback": weather.is_fallback,
            "assumption_south_35": assumed,
            "grid_points": len(rows),
            "pv_steps": len(pv_steps),
            "battery_steps": len(battery_steps),
            "price_source": (
                price_comparison.get("source")
                if price_comparison and price_comparison.get("enabled")
                else None
            ),
            "price_is_fallback": bool(
                price_comparison.get("is_fallback")
                if price_comparison and price_comparison.get("enabled")
                else False
            ),
            "price_reference_period": (
                price_comparison.get("reference_period")
                if price_comparison and price_comparison.get("enabled")
                else None
            ),
            "disclaimer": "Schätzung, ohne Gewähr – keine Rechts-, Steuer- oder Finanzberatung.",
        },
    }
    if include_timeseries:
        result["timeseries"] = {
            "timestamps": [stamp.isoformat() for stamp in times.tz_convert(site.timezone)],
            "pv_kwh": [round(float(value), 3) for value in pv_series_base],
            "load_kwh": [round(float(value), 3) for value in load.total_kwh.to_numpy(dtype=float)],
            "import_kwh": [round(float(value), 3) for value in detail["series"]["import"][:, 0]],
            "export_kwh": [round(float(value), 3) for value in detail["series"]["export"][:, 0]],
            "soc": [round(float(value), 3) for value in detail["series"]["soc"][:, 0]],
        }
    return result


def _curve_payload(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Autarky/PV curves for the ECharts view (one line per battery size)."""

    battery_values = sorted({round(float(item["battery_kwh"]), 2) for item in rows})
    curves: list[dict[str, Any]] = []
    for battery in battery_values:
        points = sorted(
            [item for item in rows if abs(float(item["battery_kwh"]) - battery) < 1e-6],
            key=lambda item: item["pv_kwp"],
        )
        curves.append(
            {
                "battery_kwh": battery,
                "points": [
                    {
                        "pv_kwp": round(float(item["pv_kwp"]), 2),
                        "autarky": round(float(item["autarky"]), 4),
                        "self_consumption": round(float(item["self_consumption"]), 4),
                        "npv_eur": int(round(item["npv_eur"])),
                    }
                    for item in points
                ],
            }
        )
    return curves


def apply_sizing_result(
    site: Site,
    *,
    variant: str,
    pv_kwp: float | None = None,
    battery_kwh: float | None = None,
    surface_ids: list[str] | None = None,
    result_payload: dict[str, Any] | None = None,
    source: str | None = None,
) -> tuple[Site, list[str], dict[str, Any]]:
    """Write the chosen variant into ``planner.sizing_target`` and ``battery``.

    The UI normally sends ``pv_kwp`` and ``battery_kwh`` from the result card,
    so no second full simulation is necessary.  If they are missing, the
    engine falls back to the saved target or runs the simulation once.
    """

    updated = site.model_copy(deep=True)
    if (pv_kwp is None or battery_kwh is None) and result_payload is None:
        result_payload = simulate_sizing(updated, include_timeseries=False)
    variants = {item["key"]: item for item in (result_payload or {}).get("variants", [])}
    chosen = variants.get(variant) or variants.get("economics")
    target_pv = float(
        pv_kwp
        if pv_kwp is not None
        else chosen["pv_kwp"] if chosen
        else (updated.planner.sizing_target.pv_kwp if updated.planner.sizing_target else 0.0)
    )
    target_battery = float(
        battery_kwh
        if battery_kwh is not None
        else chosen["battery_kwh"] if chosen
        else (updated.planner.sizing_target.battery_kwh if updated.planner.sizing_target else 0.0)
    )
    warnings: list[str] = []

    # Round to whole modules and derive a concrete placement hint.
    module_types = list(updated.planner.module_types)
    module_type: PlannerModuleType | None = next(
        (item for item in module_types if item.id == updated.planner.module_type_id),
        module_types[0] if module_types else None,
    )
    wp = float(module_type.wp) if module_type is not None else 410.0
    target_modules = int(math.ceil(max(0.0, target_pv) * 1000.0 / max(wp, 1.0)))
    current_modules = int(round(
        sum(
            planner_surface_kwp(surface, module_types, updated.planner.roof_parts)
            for surface in updated.planner.surfaces
        )
        * 1000.0
        / max(wp, 1.0)
    ))
    max_kwp = float((result_payload or {}).get("inputs", {}).get("max_kwp") or 0.0)
    if max_kwp <= 0:
        potential = sum(
            planner_surface_kwp(surface, module_types, updated.planner.roof_parts)
            for surface in updated.planner.surfaces
        )
        max_kwp = min(20.0, potential) if potential > 0 else FALLBACK_KWP
    modules_to_add = max(0, target_modules - current_modules)
    if target_pv > max_kwp + 0.05:
        warnings.append(
            f"Dein Dach bietet nur {max_kwp:.1f} kWp. "
            f"Für das Ziel fehlen rund {modules_to_add} Module – prüfe weitere Flächen."
        )
    if modules_to_add > 0:
        warnings.append(f"Noch {modules_to_add} Modul(e) verlegen, um das Ziel zu erreichen.")
    elif current_modules > target_modules:
        warnings.append(
            f"Deine Belegung liegt mit {current_modules} Modulen über dem Ziel "
            f"({target_modules} Module). Du kannst Module weglassen."
        )
    preferred = surface_ids or [
        str(item["surface_id"])
        for item in sorted(
            [
                {
                    "surface_id": surface.id,
                    "annual_kwh_per_kwp": 0.0,
                }
                for surface in updated.planner.surfaces
            ],
            key=lambda value: value["annual_kwh_per_kwp"],
            reverse=True,
        )[:3]
    ]
    if result_payload:
        preferred = surface_ids or [
            item["surface_id"] for item in sorted(
                result_payload["inputs"]["pv_surfaces"],
                key=lambda value: value["annual_kwh_per_kwp"],
                reverse=True,
            )[:3]
        ]
    updated.planner.sizing_target = SizingTarget(
        pv_kwp=round(target_pv, 2),
        battery_kwh=round(target_battery, 1),
        variant=variant,
        source=source,
        preferred_surface_ids=[str(item) for item in preferred],
        max_kwp=round(max_kwp, 2),
        created_at=datetime.now(timezone.utc),
    )
    old_battery = updated.battery or BatteryConfig()
    updated.battery = BatteryConfig(
        enabled=target_battery > 0,
        capacity_kwh=round(target_battery, 1),
        usable_kwh=round(target_battery * max(0.05, old_battery.soc_max - old_battery.soc_min), 2),
        max_charge_kw=min(30.0, max(0.0, round(target_battery * old_battery.c_rate, 1))),
        max_discharge_kw=min(30.0, max(0.0, round(target_battery * old_battery.c_rate, 1))),
        efficiency_charge=old_battery.efficiency_charge,
        efficiency_discharge=old_battery.efficiency_discharge,
        soc_min=old_battery.soc_min,
        soc_max=old_battery.soc_max,
        backup_reserve=old_battery.backup_reserve,
        backup_capable=variant == "backup" or old_battery.backup_capable,
        standby_kw=old_battery.standby_kw,
        c_rate=old_battery.c_rate,
    )

    suggestion = {
        "pv_kwp": round(target_pv, 2),
        "battery_kwh": round(target_battery, 1),
        "variant": variant,
        "target_modules": target_modules,
        "current_modules": current_modules,
        "modules_to_add": modules_to_add,
        "module_wp": wp,
        "preferred_surface_ids": preferred,
        "hint": (
            "Ziel übernommen. "
            + (f"Noch {modules_to_add} Modul(e) verlegen." if modules_to_add > 0 else "Deine Belegung passt zum Ziel.")
        ),
        "warnings": warnings,
    }
    return updated, warnings, suggestion


__all__ = [
    "BatteryParameters",
    "apply_sizing_result",
    "simulate_sizing",
]


# ---------------------------------------------------------------------------
# Variantenvergleich der Dachbelegung (06.12.26)
# ---------------------------------------------------------------------------
SHOULDER_MONTHS = (3, 4, 9, 10)
SUMMER_MONTHS = (6, 7, 8)
EVENING_HOURS = (17, 18, 19, 20)


def compare_layouts(
    site: Site,
    layouts: Sequence[dict[str, Any]],
    *,
    battery_kwh: float | None = None,
    weather: PlanningWeather | None = None,
    data_dir: str | None = None,
) -> dict[str, Any]:
    """Mehrere Belegungen mit Lastprofil, Akku, E-Auto und Warmwasser rechnen.

    ``layouts``: ``[{key, label, kwp_by_surface: {surface_id: kWp}}]``.  Jede
    Fläche bekommt ihre eigene stündliche Ertragsreihe (auch leere Flächen),
    damit z. B. „aufgeteilt“ mit „alles auf die beste Fläche“ vergleichbar ist.
    """

    from .pv_profile import _specific_series, surface_shadow_loss_pct  # noqa: PLC0415

    site = _effective_site(site)
    energy = site.energy or EnergyDemand.model_validate(energy_defaults("AT"))
    defaults = country_defaults(energy.country if energy.country in COUNTRY_DEFAULTS else "AT")
    params = BatteryParameters.from_config(site.battery)
    if weather is None:
        weather = load_planning_weather(site, data_dir=data_dir)
    times = pd.DatetimeIndex(weather.frame.index)
    local = times.tz_convert(site.timezone)
    load = build_load_profile(
        energy, weather.frame["temp_air"], times=times, timezone=site.timezone
    )
    hot_water_spec = _hot_water_spec(load.hot_water_profile, None, times=times, timezone=site.timezone)
    ev_series = load.ev_kwh.to_numpy(dtype=float) if load.ev_annual_kwh > 0 else None

    module_types = {item.id: item for item in site.planner.module_types}
    specific: dict[str, np.ndarray] = {}
    names: dict[str, str] = {}
    for surface in site.planner.surfaces:
        module_type = module_types.get(surface.module_type_id or "") or (
            site.planner.module_types[0] if site.planner.module_types else None
        )
        shadow = surface_shadow_loss_pct(site, surface, module_type)
        specific[str(surface.id)] = _specific_series(site, weather, surface, module_type, shadow)
        names[str(surface.id)] = surface.name

    if battery_kwh is None:
        target = site.planner.sizing_target
        battery_kwh = (
            float(site.battery.capacity_kwh)
            if site.battery and site.battery.enabled and site.battery.capacity_kwh
            else float(target.battery_kwh) if target and target.battery_kwh else 0.0
        )
    capacity = np.asarray([max(0.0, float(battery_kwh))], dtype=float)
    retail = float(energy.tariff.retail_ct_kwh) / 100.0
    feed_in = float(energy.tariff.feed_in_ct_kwh) / 100.0
    months = local.month.to_numpy()
    hours = local.hour.to_numpy()
    shoulder = np.isin(months, SHOULDER_MONTHS)
    summer = np.isin(months, SUMMER_MONTHS)
    evening = np.isin(hours, EVENING_HOURS)
    shoulder_days = max(1, len(np.unique(local[shoulder].normalize())))
    summer_days = max(1, len(np.unique(local[summer].normalize())))
    load_array = load.total_kwh.to_numpy(dtype=float)

    results = []
    for layout in layouts:
        kwp_by_surface = {str(k): max(0.0, float(v or 0.0)) for k, v in (layout.get("kwp_by_surface") or {}).items()}
        pv = np.zeros(len(times), dtype=float)
        for surface_id, kwp in kwp_by_surface.items():
            series = specific.get(surface_id)
            if series is not None and kwp > 0:
                pv = pv + series * kwp
        totals = _dispatch(
            pv, load_array, capacity, params,
            hot_water=hot_water_spec, ev_load=ev_series,
        )
        value = lambda key: float(np.asarray(totals[key]).ravel()[0])  # noqa: E731
        pv_total = float(pv.sum())
        imported = value("import")
        exported = value("export")
        load_total = float(load_array.sum())
        savings = (load_total - imported) * retail + exported * feed_in
        results.append({
            "key": str(layout.get("key") or ""),
            "label": str(layout.get("label") or ""),
            "kwp": round(sum(kwp_by_surface.values()), 2),
            "kwp_by_surface": {k: round(v, 2) for k, v in kwp_by_surface.items() if v > 0},
            "annual_pv_kwh": round(pv_total, 0),
            "self_consumption": round(value("self_consumption"), 4),
            "autarky": round(value("autarky"), 4),
            "import_kwh": round(imported, 0),
            "export_kwh": round(exported, 0),
            "savings_eur": round(savings, 0),
            "evening_shoulder_kwh_day": round(float(pv[shoulder & evening].sum()) / shoulder_days, 2),
            "evening_summer_kwh_day": round(float(pv[summer & evening].sum()) / summer_days, 2),
            "monthly_pv_kwh": [round(float(pv[months == m].sum()), 0) for m in range(1, 13)],
        })
    return {
        "battery_kwh": float(capacity[0]),
        "load_kwh": round(float(load_array.sum()), 0),
        "retail_ct_kwh": round(retail * 100, 2),
        "feed_in_ct_kwh": round(feed_in * 100, 2),
        "surfaces": [{"id": k, "name": names[k], "annual_kwh_per_kwp": round(float(v.sum()), 0)} for k, v in specific.items()],
        "evening_hours": "17–21 Uhr",
        "layouts": results,
    }

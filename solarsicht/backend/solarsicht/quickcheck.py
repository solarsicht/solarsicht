"""Schnellcheck: grobe PV-Abschätzung in wenigen Eingaben.

Der Schnellcheck ist bewusst klein gehalten – keine Dachplanung, keine
Wechselrichter, keine Strings.  Er nutzt trotzdem dieselben Bausteine wie der
große Planer:

* echtes Typjahr am Standort der Anlage (PVGIS-TMY, Cache),
* das Lastprofil aus :func:`build_load_profile` (Haushalt, E-Auto, Wärmepumpe),
* die stündliche Akku-Simulation :func:`_dispatch`,
* die Wirtschaftlichkeit :func:`_economics` (Landeswerte AT/DE).

Gerechnet wird ein kleines Raster (1–20 kWp × übliche Akkugrößen) in einem
einzigen vektorisierten Durchlauf, damit die Oberfläche beim Verschieben eines
Reglers nach Bruchteilen einer Sekunde ein Ergebnis zeigt.
"""

from __future__ import annotations

import threading
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from .config_model import EnergyDemand
from .load_profiles import build_load_profile
from .planning_defaults import country_defaults, energy_defaults
from .pv_profile import PlanningWeather, _specific_series, load_planning_weather
from .sizing import (
    PUBLIC_CHARGING_EUR_KWH_DEFAULT,
    BatteryParameters,
    _dispatch,
    _economics,
    _mobility_savings,
    apply_cost_settings,
)

Orientation = Literal["S", "SE", "SW", "E", "W", "EW"]
Presence = Literal["home", "mixed", "away"]
HeatStandard = Literal["new", "renovated", "old"]

# Ausrichtung → Teilflächen (Azimut in Grad, Anteil an der Leistung).
ORIENTATIONS: dict[str, tuple[tuple[float, float], ...]] = {
    "S": ((180.0, 1.0),),
    "SE": ((135.0, 1.0),),
    "SW": ((225.0, 1.0),),
    "E": ((90.0, 1.0),),
    "W": ((270.0, 1.0),),
    "EW": ((90.0, 0.5), (270.0, 0.5)),
}
ORIENTATION_LABELS = {
    "S": "Süd",
    "SE": "Südost",
    "SW": "Südwest",
    "E": "Ost",
    "W": "West",
    "EW": "Ost-West",
}
# Heizwärmebedarf (kWh/m²a) für die drei groben Gebäudestandards.
HEAT_STANDARD_HWB = {"new": 40.0, "renovated": 80.0, "old": 150.0}
HEAT_STANDARD_LABELS = {"new": "Neubau", "renovated": "saniert", "old": "unsaniert"}

QUICK_PV_STEPS = tuple(float(value) for value in range(1, 21))
# 08.12.26: übliche Niedervolt-Blöcke 16 kWh (bzw. 2 × 16 parallel)
QUICK_BATTERY_STEPS = (0.0, 5.0, 10.0, 16.0, 32.0)
MAX_QUICK_KWP = 20.0
MAX_QUICK_BATTERY = 32.0


class QuickCheckRequest(BaseModel):
    """Eingaben des Schnellchecks – alles optional mit sinnvollen Standards."""

    model_config = ConfigDict(extra="forbid")

    country: Literal["AT", "DE"] | None = None
    persons: int = Field(3, ge=1, le=8)
    annual_kwh: float | None = Field(default=None, ge=500, le=30_000)
    presence: Presence = "mixed"
    ev_km: float = Field(0, ge=0, le=60_000)
    heat_pump_area_m2: float = Field(0, ge=0, le=500)
    heat_standard: HeatStandard = "renovated"
    orientation: Orientation = "S"
    tilt: float = Field(30, ge=0, le=60)
    kwp: float | None = Field(default=None, ge=0.5, le=MAX_QUICK_KWP)
    battery_kwh: float | None = Field(default=None, ge=0, le=MAX_QUICK_BATTERY)
    retail_ct_kwh: float | None = Field(default=None, ge=5, le=80)
    feed_in_ct_kwh: float | None = Field(default=None, ge=0, le=40)


# Ertrag je kWp für (Standort, Ausrichtung, Neigung) – pvlib ist der teure Teil.
_SPECIFIC_CACHE: dict[tuple[Any, ...], np.ndarray] = {}
_SPECIFIC_LOCK = threading.Lock()
# Ergebnisse der stündlichen Simulation.  Die 8760-Stunden-Schleife dauert
# rund eine Sekunde; Preise ändern nur die Wirtschaftlichkeit und kommen ohne
# neue Simulation aus, eine andere Anlagen-/Akkugröße braucht nur die
# Einzel-Simulation für die Monatswerte.
_DISPATCH_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}
_DISPATCH_LOCK = threading.Lock()
_DISPATCH_CACHE_MAX = 48


def _cached_dispatch(key: tuple[Any, ...], compute) -> dict[str, Any]:
    with _DISPATCH_LOCK:
        cached = _DISPATCH_CACHE.get(key)
    if cached is not None:
        return cached
    value = compute()
    with _DISPATCH_LOCK:
        if len(_DISPATCH_CACHE) >= _DISPATCH_CACHE_MAX:
            # Älteste Einträge zuerst verwerfen (dict behält die Reihenfolge).
            for old in list(_DISPATCH_CACHE)[: _DISPATCH_CACHE_MAX // 2]:
                _DISPATCH_CACHE.pop(old, None)
        _DISPATCH_CACHE[key] = value
    return value


def _orientation_series(
    site: Any, weather: PlanningWeather, orientation: str, tilt: float
) -> np.ndarray:
    """Stündlicher Ertrag je installiertem kWp für die gewählte Ausrichtung."""

    parts = ORIENTATIONS.get(orientation, ORIENTATIONS["S"])
    total = np.zeros(len(weather.frame.index), dtype=float)
    for azimuth, share in parts:
        key = (
            round(float(site.latitude), 4),
            round(float(site.longitude), 4),
            round(float(getattr(site, "elevation", 0.0) or 0.0), 0),
            weather.source,
            int(weather.year),
            round(float(tilt), 1),
            round(float(azimuth), 1),
        )
        with _SPECIFIC_LOCK:
            cached = _SPECIFIC_CACHE.get(key)
        if cached is None:
            fake = type(
                "QuickSurface",
                (),
                {
                    "tilt": float(tilt),
                    "azimuth": float(azimuth),
                    "roof_obstacles": [],
                    "id": f"quick_{orientation}",
                },
            )()
            cached = np.asarray(_specific_series(site, weather, fake, None, 0.0), dtype=float)
            with _SPECIFIC_LOCK:
                if len(_SPECIFIC_CACHE) > 64:
                    _SPECIFIC_CACHE.clear()
                _SPECIFIC_CACHE[key] = cached
        total = total + cached * float(share)
    return total


def _energy_for(request: QuickCheckRequest, country: str) -> EnergyDemand:
    values = energy_defaults(country)
    household = values["household"]
    household["persons"] = int(request.persons)
    household["presence_daytime"] = request.presence
    if request.annual_kwh is not None:
        household["annual_kwh"] = float(request.annual_kwh)
        household["source"] = "bill"
    ev = values["ev"]
    if request.ev_km > 0:
        ev["planned"] = True
        ev["km_per_year"] = float(request.ev_km)
        # Pendler laden tagsüber selten zu Hause – ohne Anwesenheit am Tag
        # bleibt das Auto meist abends/nachts am Kabel.
        ev["strategy"] = "pv" if request.presence == "home" else "mixed"
    heat = values["heat_pump"]
    if request.heat_pump_area_m2 > 0:
        heat["planned"] = True
        heat["heated_area_m2"] = float(request.heat_pump_area_m2)
        heat["hwb_kwh_m2a"] = HEAT_STANDARD_HWB[request.heat_standard]
    tariff = values["tariff"]
    if request.retail_ct_kwh is not None:
        tariff["retail_ct_kwh"] = float(request.retail_ct_kwh)
    if request.feed_in_ct_kwh is not None:
        tariff["feed_in_ct_kwh"] = float(request.feed_in_ct_kwh)
    # Der Schnellcheck rechnet immer mit Festpreis und ohne Ziel-Sonderfälle.
    tariff["type"] = "fixed"
    return EnergyDemand.model_validate(values)


def _round(value: float, digits: int = 0) -> float:
    return round(float(value), digits)


def _row_summary(row: dict[str, Any]) -> dict[str, Any]:
    econ = row["econ"]
    pv_only = econ["pv_only"]
    total = econ["total_package"]
    cashflows = econ.get("cashflows_pv") or []
    cumulative: list[float] = []
    running = -float(pv_only["capex_net_eur"])
    for value in cashflows:
        running += float(value)
        cumulative.append(round(running, 0))
    return {
        "pv_kwp": _round(row["pv_kwp"], 1),
        "battery_kwh": _round(row["battery_kwh"], 1),
        "pv_kwh": _round(row["pv"]),
        "self_used_kwh": _round(row["direct"] + row["discharge"]),
        "export_kwh": _round(row["export"]),
        "import_kwh": _round(row["import"]),
        "load_kwh": _round(row["load"]),
        "autarky": round(float(row["autarky"]), 3),
        "self_consumption": round(float(row["self_consumption"]), 3),
        "capex_eur": pv_only["capex_eur"],
        "capex_net_eur": pv_only["capex_net_eur"],
        "subsidy_eur": econ.get("subsidy_eur", 0.0),
        "annual_savings_eur": pv_only["annual_savings_eur"],
        "payback_years": pv_only["payback_years"],
        "npv_eur": pv_only["npv_eur"],
        "gain_20y_eur": cumulative[-1] if cumulative else None,
        "cumulative_eur": cumulative,
        "total_package": {
            "annual_savings_eur": total["annual_savings_eur"],
            "payback_years": total["payback_years"],
            "mobility_savings_eur": total.get("mobility_savings_eur", 0.0),
            "heat_pump_savings_eur": total.get("heat_pump_savings_eur", 0.0),
        },
    }


def run_quick_check(
    site: Any,
    request: QuickCheckRequest,
    *,
    data_dir: str | None = None,
    weather: PlanningWeather | None = None,
) -> dict[str, Any]:
    """Grobe Abschätzung für ein Einfamilienhaus am Standort ``site``."""

    country = request.country or str(
        getattr(getattr(site, "energy", None), "country", None) or "AT"
    )
    if country not in ("AT", "DE"):
        country = "AT"
    energy = _energy_for(request, country)
    defaults = apply_cost_settings(country_defaults(country), None)
    if weather is None:
        weather = load_planning_weather(site, data_dir=data_dir)
    times = pd.DatetimeIndex(weather.frame.index)
    load = build_load_profile(
        energy,
        weather.frame["temp_air"],
        times=times,
        timezone=str(getattr(site, "timezone", "Europe/Vienna") or "Europe/Vienna"),
    )
    specific = _orientation_series(site, weather, request.orientation, request.tilt)
    params = BatteryParameters.from_config(None)
    mobility = _mobility_savings(energy, energy.tariff, defaults)
    if mobility.get("active"):
        # Wie im Planer: Ladestrom zu Hause und unterwegs zählt gegen die
        # Spritersparnis, sonst wäre das E-Auto zu gut gerechnet.
        ev_cfg = energy.ev
        loss = min(0.95, max(0.0, float(ev_cfg.charging_loss_pct) / 100.0))
        total_ev = (
            max(0, int(ev_cfg.count)) * float(ev_cfg.km_per_year)
            * float(ev_cfg.consumption_kwh_per_100km) / 100.0 / (1.0 - loss)
        )
        home_ev = float(load.ev_annual_kwh)
        away_ev = max(0.0, total_ev - home_ev)
        public = float(defaults.get("public_charging_eur_kwh", PUBLIC_CHARGING_EUR_KWH_DEFAULT))
        mobility["ev_home_kwh"] = round(home_ev, 1)
        mobility["ev_away_kwh"] = round(away_ev, 1)
        mobility["public_charging_eur_kwh"] = round(public, 3)
        mobility["ev_away_cost_eur"] = round(away_ev * public, 0)
    ev_series = load.ev_kwh.to_numpy(dtype=float) if load.ev_annual_kwh > 0 else None
    load_array = load.total_kwh.to_numpy(dtype=float)

    pv_steps = list(QUICK_PV_STEPS)
    if request.kwp is not None and all(abs(request.kwp - step) > 1e-6 for step in pv_steps):
        pv_steps.append(float(request.kwp))
        pv_steps.sort()
    battery_steps = list(QUICK_BATTERY_STEPS)
    if request.battery_kwh is not None and all(
        abs(request.battery_kwh - step) > 1e-6 for step in battery_steps
    ):
        battery_steps.append(float(request.battery_kwh))
        battery_steps.sort()

    base_key = (
        round(float(site.latitude), 4),
        round(float(site.longitude), 4),
        weather.source,
        int(weather.year),
        country,
        int(request.persons),
        request.annual_kwh,
        request.presence,
        float(request.ev_km),
        float(request.heat_pump_area_m2),
        request.heat_standard,
        request.orientation,
        round(float(request.tilt), 1),
    )
    totals = _cached_dispatch(
        ("grid", *base_key, tuple(pv_steps), tuple(battery_steps)),
        lambda: _dispatch(
            np.vstack([specific * step for step in pv_steps]),
            load_array,
            np.asarray(battery_steps, dtype=float),
            params,
            ev_load=ev_series,
        ),
    )
    rows: list[dict[str, Any]] = []
    for pv_index, pv_kwp in enumerate(pv_steps):
        for bat_index, battery_kwh in enumerate(battery_steps):
            pick = {key: float(totals[key][pv_index, bat_index]) for key in (
                "direct", "discharge", "pv", "export", "curtail", "import", "load",
                "autarky", "self_consumption",
            )}
            econ = _economics(
                float(pv_kwp),
                float(battery_kwh),
                pick,
                defaults=defaults,
                assumptions={},
                tariff=energy.tariff,
                mobility=mobility,
                heat_pump=load.heat_pump_fuel,
            )
            rows.append({"pv_kwp": float(pv_kwp), "battery_kwh": float(battery_kwh), **pick, "econ": econ})

    def _find(kwp: float, battery: float) -> dict[str, Any]:
        return min(
            rows,
            key=lambda row: (abs(row["pv_kwp"] - kwp), abs(row["battery_kwh"] - battery)),
        )

    def _npv(row: dict[str, Any]) -> float:
        # Bilanz nach 20 Jahren (nicht abgezinst) – genau die Zahl, die die
        # Oberfläche zeigt.  Summe der Jahresvorteile minus Investition.
        econ = row["econ"]
        return float(sum(econ.get("cashflows_pv") or [])) - float(econ["pv_only"]["capex_net_eur"])

    def _best_battery(candidates: list[dict[str, Any]]) -> dict[str, Any]:
        # Beste 20-Jahres-Bilanz; ein größerer Akku muss mindestens 1 %
        # (≥ 100 €) mehr bringen, sonst gewinnt der kleinere.
        ordered = sorted(candidates, key=lambda row: row["battery_kwh"])
        best = ordered[0]
        for row in ordered[1:]:
            margin = max(100.0, abs(_npv(best)) * 0.01)
            if _npv(row) > _npv(best) + margin:
                best = row
        return best

    # Vorschlag Anlagengröße: Mit Einspeisevergütung steigt der Kapitalwert
    # oft bis zur Obergrenze fast linear weiter – "so groß wie möglich" ist als
    # Vorschlag aber wenig hilfreich.  Vorgeschlagen wird daher eine Größe, die
    # im Jahr rund 120 % des Verbrauchs erzeugt (guter Eigenverbrauch, im
    # Winter noch nennenswert Ertrag).  Zusätzlich wird ausgewiesen, was jedes
    # weitere kWp über 20 Jahre bringt, damit ein größeres Dach bewertet
    # werden kann.
    standard_rows = [
        row for row in rows
        if row["pv_kwp"] in QUICK_PV_STEPS and row["battery_kwh"] in QUICK_BATTERY_STEPS
    ]
    best_by_kwp: dict[float, dict[str, Any]] = {}
    for kwp in QUICK_PV_STEPS:
        candidates = [row for row in standard_rows if row["pv_kwp"] == kwp]
        if candidates:
            best_by_kwp[kwp] = _best_battery(candidates)
    annual_specific = max(1.0, float(specific.sum()))
    target_kwp = float(load.annual_kwh) * 1.2 / annual_specific
    fit_kwp = min(MAX_QUICK_KWP, max(2.0, float(round(target_kwp))))
    suggestion = best_by_kwp.get(fit_kwp) or max(best_by_kwp.values(), key=_npv)
    largest = best_by_kwp[max(best_by_kwp)]
    extra_kwp = largest["pv_kwp"] - suggestion["pv_kwp"]
    marginal_per_kwp = (
        (_npv(largest) - _npv(suggestion)) / extra_kwp if extra_kwp > 0.5 else None
    )
    best_overall = max(best_by_kwp.values(), key=_npv)
    chosen_kwp = float(request.kwp) if request.kwp is not None else suggestion["pv_kwp"]
    # Akku-Vorschlag für die gewählte Anlagengröße.
    for_kwp = [row for row in rows if abs(row["pv_kwp"] - chosen_kwp) < 1e-6]
    battery_suggestion = _best_battery(
        [row for row in for_kwp if row["battery_kwh"] in QUICK_BATTERY_STEPS] or for_kwp
    )
    chosen_battery = (
        float(request.battery_kwh)
        if request.battery_kwh is not None
        else battery_suggestion["battery_kwh"]
    )
    chosen = _find(chosen_kwp, chosen_battery)

    # Monatswerte der gewählten Kombination (eigene Simulation mit Zeitreihe).
    detail = _cached_dispatch(
        ("detail", *base_key, round(chosen["pv_kwp"], 3), round(chosen["battery_kwh"], 3)),
        lambda: _dispatch(
            specific * chosen["pv_kwp"],
            load_array,
            np.asarray([chosen["battery_kwh"]], dtype=float),
            params,
            keep_series=True,
            ev_load=ev_series,
        ),
    )
    series = detail["series"]
    local = times.tz_convert(str(getattr(site, "timezone", "Europe/Vienna") or "Europe/Vienna"))
    months = local.month.to_numpy()
    monthly: list[dict[str, Any]] = []
    pv_hours = np.asarray(series["pv"]).reshape(-1)
    load_hours = np.asarray(series["load"]).reshape(-1)
    import_hours = np.asarray(series["import"]).reshape(-1)
    for month in range(1, 13):
        mask = months == month
        demand = float(load_hours[mask].sum())
        bought = float(import_hours[mask].sum())
        monthly.append(
            {
                "month": month,
                "pv_kwh": _round(pv_hours[mask].sum()),
                "load_kwh": _round(demand),
                "import_kwh": _round(bought),
                "autarky": round(max(0.0, 1.0 - bought / demand), 3) if demand > 0 else 0.0,
            }
        )

    battery_compare = [
        _row_summary(row)
        for row in sorted(for_kwp, key=lambda item: item["battery_kwh"])
        if row["battery_kwh"] in QUICK_BATTERY_STEPS
        or abs(row["battery_kwh"] - chosen_battery) < 1e-6
    ]
    curve = [
        {
            "pv_kwp": _round(row["pv_kwp"], 1),
            "npv_eur": row["econ"]["pv_only"]["npv_eur"],
            "autarky": round(float(row["autarky"]), 3),
        }
        for row in rows
        if abs(row["battery_kwh"] - chosen["battery_kwh"]) < 1e-6
    ]

    hp_kwh = float(getattr(load, "heat_pump_annual_kwh", 0.0) or 0.0)
    return {
        "country": country,
        "location": {
            "latitude": round(float(site.latitude), 3),
            "longitude": round(float(site.longitude), 3),
            "name": str(getattr(site, "name", "") or ""),
        },
        "weather": {
            "source": weather.source,
            "is_fallback": bool(weather.is_fallback),
            "attribution": weather.attribution,
        },
        "inputs": {
            **request.model_dump(mode="json"),
            "country": country,
            "orientation_label": ORIENTATION_LABELS.get(request.orientation, request.orientation),
            "heat_standard_label": HEAT_STANDARD_LABELS.get(request.heat_standard, request.heat_standard),
            "retail_ct_kwh": float(energy.tariff.retail_ct_kwh),
            "feed_in_ct_kwh": float(energy.tariff.feed_in_ct_kwh),
        },
        "demand": {
            "total_kwh": _round(load.annual_kwh),
            "household_kwh": _round(load.household_annual_kwh),
            "ev_kwh": _round(load.ev_annual_kwh),
            "heat_pump_kwh": _round(hp_kwh),
        },
        "specific_yield_kwh_kwp": _round(float(specific.sum())),
        "suggestion": {
            "pv_kwp": _round(suggestion["pv_kwp"], 1),
            "battery_kwh": _round(suggestion["battery_kwh"], 1),
            "battery_for_chosen_kwp": _round(battery_suggestion["battery_kwh"], 1),
            "rule": "Erzeugt im Jahr rund 120 % deines Verbrauchs.",
            # Zuwachs der 20-Jahres-Bilanz je weiterem kWp bis 20 kWp.
            "extra_npv_per_kwp_eur": (
                None if marginal_per_kwp is None else round(marginal_per_kwp, 0)
            ),
            "best_npv_kwp": _round(best_overall["pv_kwp"], 1),
        },
        "result": _row_summary(chosen),
        "battery_compare": battery_compare,
        "kwp_curve": curve,
        "monthly": monthly,
        "assumptions": {
            "capex_pv_eur_kwp": round(float(defaults.get("capex_pv_eur_kwp", 0.0)), 0),
            "capex_battery_eur_kwh": round(float(defaults.get("capex_battery_eur_kwh", 0.0)), 0),
            "fixed_cost_eur": round(float(defaults.get("fixed_cost_eur", 0.0) or 0.0), 0),
            "horizon_years": int(defaults.get("horizon_years", 20)),
            "price_escalation_pct": float(energy.tariff.price_escalation_pct),
        },
    }


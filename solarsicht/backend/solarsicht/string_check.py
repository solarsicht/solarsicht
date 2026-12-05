"""Electrical string check per MPPT connection.

The same rules are implemented in ``frontend/src/lib/stringCheck.js`` so that
the dialog can show the traffic light immediately while this module serves
``GET /api/site/strings/check``.  Both implementations use the design
temperatures from the site: the coldest temperature for the Voc protection
limit, a realistic cold-but-sunny cell temperature (default 0 °C) for the
upper MPP voltage limit and the hot cell temperature for the lower MPP limit.
Problems are only *reported*: nothing in the configuration is changed
automatically.

A real inverter input has one or more DC connections (plug pairs).  Each
connection carries one string, therefore the check works per connection and
aggregates the currents at the MPPT level.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .config_model import Inverter, ModuleSpec, Mppt, Site

STATUS_UNKNOWN = "unknown"
STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_ERROR = "error"

# Realistische Zelltemperatur an einem kalten, sonnigen Tag.  Module erwärmen
# sich in der Sonne um 15–30 K über die Lufttemperatur.  Die tiefste
# Auslegungstemperatur gilt dagegen nachts, wenn keine Leistung fließt.
COLD_SUNNY_CELL_TEMP_C = 0.0

_SEVERITY = {STATUS_UNKNOWN: 0, STATUS_OK: 1, STATUS_WARN: 2, STATUS_ERROR: 3}
STATUS_SYMBOL = {
    STATUS_OK: "✓",
    STATUS_WARN: "⚠",
    STATUS_ERROR: "✗",
    STATUS_UNKNOWN: "",
}


# ----------------------------------------------------------------------
# small formatting helpers (German decimal comma)
# ----------------------------------------------------------------------
def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _num(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _number(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "–"
    text = f"{float(value):.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _temperature(value: float) -> str:
    return f"{_number(value, 1)} °C".replace("-", "−")


def _status_of(values: list[str]) -> str:
    concrete = [status for status in values if status != STATUS_UNKNOWN]
    if not concrete:
        return STATUS_UNKNOWN
    return max(concrete, key=lambda status: _SEVERITY[status])


# ----------------------------------------------------------------------
# electrical helpers (also used by the planner suggestion)
# ----------------------------------------------------------------------
def _coefficient(module: Any, name: str, default: float) -> float:
    value = getattr(module, name, None)
    return default if value is None else float(value)


def _vmp_coefficient(module: Any) -> float:
    """Temperaturkoeffizient der MPP-Spannung (%/K).

    Eigener Vmp-Koeffizient aus dem Datenblatt, sonst ersatzweise der
    Pmax-Koeffizient (üblich ≈ −0,35 %/K).
    """

    value = getattr(module, "tc_vmp_pct_per_k", None)
    if value is not None:
        return float(value)
    return _coefficient(module, "tc_pmax_pct_per_k", -0.35)


def voc_cold_voltage(
    module: "ModuleSpec", modules_per_string: int, design_min_temp_c: float
) -> float | None:
    """Cold open-circuit voltage of one string (V)."""

    voc = getattr(module, "voc_v", None)
    if voc is None:
        return None
    coefficient = _coefficient(module, "tc_voc_pct_per_k", -0.28)
    factor = 1.0 + coefficient / 100.0 * (float(design_min_temp_c) - 25.0)
    return float(modules_per_string) * float(voc) * factor


def vmp_at_temperature(
    module: "ModuleSpec", modules_per_string: int, cell_temp_c: float
) -> float | None:
    """String MPP voltage at a given cell temperature (V).

    Uses the Vmp temperature coefficient when the data sheet provides it,
    otherwise the Pmax coefficient (≈ −0.35 %/K) as documented assumption.
    """

    vmp = getattr(module, "vmp_v", None)
    if vmp is None:
        return None
    coefficient = _vmp_coefficient(module)
    factor = 1.0 + coefficient / 100.0 * (float(cell_temp_c) - 25.0)
    return float(modules_per_string) * float(vmp) * factor


def max_modules_for_mppt_range(
    module: "ModuleSpec | None",
    mppt_max_v: float | None,
    cold_sunny_cell_temp_c: float,
) -> int | None:
    """Largest string length whose Vmp at a cold sunny day stays in range.

    This is the *soft* limit: above it there is no damage, but the inverter
    cannot track the optimum on cold sunny days.  The coldest design
    temperature is a night value without irradiance and is therefore *not*
    used here (it remains the limit for Voc).
    """

    if module is None or mppt_max_v is None:
        return None
    limit = float(mppt_max_v)
    vmp_cold = vmp_at_temperature(module, 1, float(cold_sunny_cell_temp_c))
    if limit <= 0 or vmp_cold is None or vmp_cold <= 0:
        return None
    return max(1, int(math.floor(limit / vmp_cold + 1e-9)))


def max_modules_per_string(
    module: "ModuleSpec | None",
    max_voltage_v: float | None,
    design_min_temp_c: float,
) -> int | None:
    """Largest number of modules whose cold Voc stays below the limits.

    The effective limit is ``min(max_voltage_v, module.max_system_voltage_v)``;
    a missing limit is simply ignored.  Returns ``None`` when no cold Voc or
    no limit is known.
    """

    if module is None:
        return None
    voc = getattr(module, "voc_v", None)
    if not voc:
        return None
    limits: list[float] = []
    if max_voltage_v:
        limits.append(float(max_voltage_v))
    system_voltage = getattr(module, "max_system_voltage_v", None)
    if system_voltage:
        limits.append(float(system_voltage))
    if not limits:
        return None
    coefficient = _coefficient(module, "tc_voc_pct_per_k", -0.28)
    factor = 1.0 + coefficient / 100.0 * (float(design_min_temp_c) - 25.0)
    cold_voc = float(voc) * factor
    if cold_voc <= 0:
        return None
    return max(1, int(math.floor(min(limits) / cold_voc)))


def _limit_value(limits: Any, key: str) -> float | None:
    if limits is None:
        return None
    if isinstance(limits, (int, float)) and key == "max_voltage_v":
        return float(limits)
    if isinstance(limits, dict):
        value = limits.get(key)
    else:
        value = getattr(limits, key, None)
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _temperature_value(limits: Any, key: str) -> float | None:
    if not isinstance(limits, dict):
        return None
    value = limits.get(key)
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _isc_hot(module: Any, t_cell_max: float) -> float | None:
    isc = getattr(module, "isc_a", None)
    if isc is None:
        return None
    factor = 1.0 + _coefficient(module, "tc_isc_pct_per_k", 0.05) / 100.0 * (
        float(t_cell_max) - 25.0
    )
    return float(isc) * factor


def suggest_layout(
    total_modules: int,
    module: "ModuleSpec | None",
    limits: Any,
    inputs_available: int | None = None,
) -> dict[str, Any] | None:
    """Smallest string count with equal-length strings.

    ``limits`` accepts a dict with ``max_voltage_v``, ``max_input_current_a``,
    ``max_short_circuit_current_a`` and the design temperatures, or a plain
    number for the voltage limit.  The result always describes the best
    feasible layout and carries a German ``hint`` when modules cannot be split
    evenly or when the available connections are not enough.
    """

    modules = max(0, int(total_modules))
    if modules <= 0:
        return None

    max_voltage = _limit_value(limits, "max_voltage_v")
    max_current = _limit_value(limits, "max_input_current_a")
    max_short = _limit_value(limits, "max_short_circuit_current_a")
    mppt_max = _limit_value(limits, "mppt_max_v")
    t_min = _temperature_value(limits, "design_min_temp_c")
    if t_min is None:
        t_min = -20.0
    t_cell_max = _temperature_value(limits, "design_max_cell_temp_c")
    if t_cell_max is None:
        t_cell_max = 70.0
    t_cold_sunny = _temperature_value(limits, "cold_sunny_cell_temp_c")
    if t_cold_sunny is None:
        t_cold_sunny = COLD_SUNNY_CELL_TEMP_C
    mppt_range_limited = False
    if module is None:
        max_per_string = None
        max_per_string_mppt = None
        limited_by = None
    else:
        max_per_string = max_modules_per_string(module, max_voltage, t_min)
        max_per_string_mppt = max_modules_for_mppt_range(
            module, mppt_max, t_cold_sunny
        )
        limited_by = None
        if max_per_string is not None:
            limits_used: list[tuple[float, str]] = []
            if max_voltage:
                limits_used.append((float(max_voltage), "wechselrichter"))
            system_voltage = getattr(module, "max_system_voltage_v", None)
            if system_voltage:
                limits_used.append((float(system_voltage), "modul"))
            if limits_used:
                limited_by = min(limits_used, key=lambda item: item[0])[1]
        if (
            max_per_string_mppt is not None
            and (max_per_string is None or max_per_string_mppt < max_per_string)
        ):
            limited_by = "mppt-bereich"

    if max_per_string is None:
        preferred_per_string = max_per_string_mppt
    elif max_per_string_mppt is None:
        preferred_per_string = max_per_string
    else:
        preferred_per_string = min(max_per_string, max_per_string_mppt)

    if preferred_per_string is None:
        # No voltage data: put everything into one string.  The check will
        # report the missing data sheet values as "unknown".
        max_per_string_effective = modules
    else:
        max_per_string_effective = preferred_per_string

    strings_by_voltage = max(1, int(math.ceil(modules / max_per_string_effective)))

    strings_by_current: int | None = None
    if module is not None:
        isc_hot = _isc_hot(module, t_cell_max)
        imp = getattr(module, "imp_a", None)
        current_limits: list[int] = []
        if max_short is not None and isc_hot:
            current_limits.append(int(math.floor(max_short / float(isc_hot))))
        if max_current is not None and imp:
            current_limits.append(int(math.floor(max_current / float(imp))))
        if current_limits:
            strings_by_current = min(current_limits)

    available = None
    if inputs_available is not None:
        try:
            available = int(inputs_available)
        except (TypeError, ValueError):
            available = None
        if available is not None and available < 1:
            available = 0

    min_strings = max(1, strings_by_voltage)
    if strings_by_current is not None:
        min_strings = max(min_strings, strings_by_current)
    max_strings = None
    if strings_by_current is not None:
        max_strings = max(0, strings_by_current)
    if available is not None:
        max_strings = available if max_strings is None else min(max_strings, available)

    # Bevorzugt bleibt die Stringlänge im MPPT-Arbeitsbereich. Nur wenn es
    # sonst gar nicht aufgeht (zu viele Strings für die Anschlüsse), gehen wir
    # bis zur harten Voc-Grenze und kennzeichnen das gelb.
    if (
        max_strings is not None
        and min_strings > max_strings
        and max_per_string is not None
        and max_per_string_effective < max_per_string
    ):
        max_per_string_effective = max_per_string
        mppt_range_limited = True
        strings_by_voltage = max(
            1, int(math.ceil(modules / max_per_string_effective))
        )
        min_strings = max(1, strings_by_voltage)
        if strings_by_current is not None:
            min_strings = max(min_strings, strings_by_current)

    def _distribution(count: int) -> list[int]:
        base, remainder = divmod(modules, count)
        return [base + 1] * remainder + [base] * (count - remainder)

    feasible = True
    selected = min_strings
    hint = ""
    if max_strings is not None and selected > max_strings:
        feasible = False
        # Keep the voltage-compliant distribution so the user can still see
        # what would be needed; the hint explains why it is not possible.
        if max_strings <= 0:
            hint = "Kein Anschluss verfügbar – die Module können nicht verschaltet werden."
        elif strings_by_current is not None and max_strings == strings_by_current:
            hint = (
                f"{modules} Module brauchen mindestens {min_strings} Strings, "
                f"die Strom-/Anschlussgrenzen lassen aber nur {max_strings} zu."
            )
        else:
            hint = (
                f"{modules} Module brauchen mindestens {min_strings} Strings, "
                f"es sind aber nur {max_strings} Anschlüsse verfügbar."
            )
    else:
        # Prefer an even split: search the smallest string count that divides
        # the module count exactly (e.g. 27 modules -> 3 × 9 instead of 14/13).
        if modules % selected == 0:
            pass
        else:
            chosen = None
            upper = max_strings if max_strings is not None else modules
            for candidate in range(selected + 1, upper + 1):
                if modules % candidate == 0:
                    chosen = candidate
                    break
            if chosen is not None:
                selected = chosen
        distribution = _distribution(selected)
        even = modules % selected == 0
        if not even:
            base = modules // selected
            hint = (
                f"{modules} Module lassen sich nicht gleichmäßig auf "
                f"{selected} Strings verteilen – z. B. {selected} × {base} "
                f"oder {selected} × {base + 1} Module."
            )
        # Helpful alternative for one module less, e.g. 27 -> 3 × 9,
        # or 26 modules as 2 × 13.
        if selected > 1 and (modules - 1) % (selected - 1) == 0:
            smaller = (modules - 1) // (selected - 1)
            if smaller <= max_per_string_effective:
                hint = (
                    f"{modules} Module → {selected} Strings à {modules // selected}, "
                    f"oder {modules - 1} Module als {selected - 1} × {smaller}."
                )

    distribution = _distribution(selected)
    modules_per_string = max(distribution) if distribution else 0
    voc_values = (
        voc_cold_voltage(module, modules_per_string, t_min)
        if module is not None
        else None
    )
    if mppt_range_limited:
        hint = (
            "Gelb: Die bevorzugte Stringlänge hätte die MPPT-Anschlüsse "
            f"überschritten. Mit {modules_per_string} Modulen in Reihe liegt die "
            "Arbeitsspannung bei Kälte über dem MPPT-Bereich – 1 Modul weniger "
            f"pro String wäre optimal. {hint}"
        )
    return {
        "modules_per_string": int(modules_per_string),
        "strings_parallel": int(selected),
        "max_modules_per_string": max_per_string,
        "max_modules_per_string_mppt": max_per_string_mppt,
        "mppt_range_limited": mppt_range_limited,
        "distribution": [int(value) for value in distribution],
        "total_modules": modules,
        "voc_cold_v": round(float(voc_values), 2) if voc_values is not None else None,
        "limited_by": limited_by,
        "feasible": feasible,
        "even": modules % selected == 0,
        "hint": hint,
    }


def suggest_string_layout(
    total_modules: int,
    module: "ModuleSpec | None",
    max_voltage_v: float | None,
    design_min_temp_c: float,
) -> dict[str, Any] | None:
    """Backward-compatible wrapper around :func:`suggest_layout`."""

    return suggest_layout(
        total_modules,
        module,
        {
            "max_voltage_v": max_voltage_v,
            "design_min_temp_c": design_min_temp_c,
        },
        1,
    )


def _normalize_azimuth(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(number):
        return 0.0
    return number % 360.0


def _azimuth_difference(first: float, second: float) -> float:
    diff = abs(float(first) - float(second)) % 360.0
    return min(diff, 360.0 - diff)


def group_surfaces_by_orientation(
    surfaces: list[Any],
    azimuth_tolerance: float = 20.0,
    tilt_tolerance: float = 10.0,
) -> list[dict[str, Any]]:
    """Group surfaces by azimuth (±20°) and tilt (±10°), stable order."""

    groups: list[dict[str, Any]] = []
    for surface in surfaces or []:
        modules = max(
            0,
            int(round(_num(_get(surface, "modules", _get(surface, "count", 0))))),
        )
        if not modules:
            continue
        azimuth = _normalize_azimuth(_get(surface, "azimuth", 0))
        tilt = _num(_get(surface, "tilt", 0))
        group = next(
            (
                item
                for item in groups
                if _azimuth_difference(item["azimuth"], azimuth) <= azimuth_tolerance
                and abs(item["tilt"] - tilt) <= tilt_tolerance
            ),
            None,
        )
        if group is None:
            group = {
                "key": f"{round(azimuth)}|{round(tilt)}",
                "azimuth": azimuth,
                "tilt": tilt,
                "surfaces": [],
            }
            groups.append(group)
        entry = dict(surface) if isinstance(surface, dict) else {
            "id": _get(surface, "id"),
            "name": _get(surface, "name"),
            "azimuth": _get(surface, "azimuth"),
            "tilt": _get(surface, "tilt"),
            "modules": modules,
            "module_type": _get(surface, "module_type"),
        }
        entry.update({"modules": modules, "azimuth": azimuth, "tilt": tilt})
        group["surfaces"].append(entry)
    return groups


def _min_modules_for_mppt(
    module: Any,
    inverter: Any,
    mppt: Any,
    t_min: float,
    t_cell_max: float,
) -> int:
    vmp_hot = vmp_at_temperature(module, 1, t_cell_max)
    voc_cold = voc_cold_voltage(module, 1, t_min)
    min_vmp = _get(mppt, "mppt_min_v", None)
    if min_vmp is None:
        min_vmp = _get(inverter, "mppt_min_v", None)
    start = _get(inverter, "start_voltage_v", None)
    needed = 1
    if min_vmp and vmp_hot:
        needed = max(needed, int(math.ceil(float(min_vmp) / float(vmp_hot))))
    if start and voc_cold:
        needed = max(needed, int(math.ceil(float(start) / float(voc_cold))))
    return needed


def _module_current(module: Any, t_cell_max: float) -> tuple[float | None, float | None]:
    imp = getattr(module, "imp_a", None) if module is not None else None
    isc = _isc_hot(module, t_cell_max) if module is not None else None
    return (
        None if imp is None else float(imp),
        None if isc is None else float(isc),
    )


def suggest_string_plan(
    surfaces: list[Any],
    inverter: Any,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Group surfaces by orientation, build equal strings and fill the MPPTs.

    Mirrors ``suggestStringPlan`` in the frontend.  Surfaces are dictionaries
    or objects with ``id``, ``name``, ``azimuth``, ``tilt``, ``modules`` and
    ``module_type``.  Rest faces are combined in series when that reaches the
    MPPT minimum voltage; otherwise they are reported as not connectable.
    """

    options = options or {}
    t_min = float(options.get("design_min_temp_c", -20.0))
    t_cell_max = float(options.get("design_max_cell_temp_c", 70.0))
    t_cold_sunny = float(
        options.get("cold_sunny_cell_temp_c", COLD_SUNNY_CELL_TEMP_C)
    )
    max_voltage = options.get("max_voltage_v")
    if max_voltage is None:
        max_voltage = _get(inverter, "max_dc_voltage_v", None)
    raw_mppts = list(_get(inverter, "mppts", []) or [])
    entries: list[dict[str, Any]] = []
    for index, mppt in enumerate(raw_mppts):
        inputs_per = _get(inverter, "inputs_per_mppt", 2)
        input_count = _get(mppt, "input_count", None)
        if input_count is None:
            input_count = inputs_per
        limit_current = _get(mppt, "max_input_current_a", None)
        if limit_current is None:
            limit_current = _get(inverter, "max_input_current_a", None)
        limit_short = _get(mppt, "max_short_circuit_current_a", None)
        if limit_short is None:
            limit_short = _get(inverter, "max_short_circuit_current_a", None)
        entries.append(
            {
                "mppt": mppt,
                "index": index,
                "input_count": max(1, int(round(_num(input_count, 2)))),
                "limit_current": None if limit_current is None else float(limit_current),
                "limit_short": None if limit_short is None else float(limit_short),
                "units": [],
                "groups": [],
                "imp": 0.0,
                "isc": 0.0,
                "status": STATUS_OK,
                "warnings": [],
            }
        )
    if not entries:
        return {
            "mppts": [],
            "unassigned": [
                {
                    "surface_id": _get(surface, "id"),
                    "name": _get(surface, "name"),
                    "modules": int(round(_num(_get(surface, "modules", 0)))),
                    "reason": "Kein MPPT vorhanden – zuerst einen Wechselrichter wählen.",
                }
                for surface in surfaces or []
            ],
            "feasible": False,
            "message": (
                "Mit diesem Wechselrichter so nicht möglich: Es ist kein MPPT vorhanden."
            ),
            "total_modules": 0,
        }
    groups = group_surfaces_by_orientation(list(surfaces or []))
    minimum_by_group: list[int] = []
    for group in groups:
        module = group["surfaces"][0].get("module_type")
        if module is None:
            minimum_by_group.append(1)
            continue
        minimum_by_group.append(
            min(
                _min_modules_for_mppt(module, inverter, entry["mppt"], t_min, t_cell_max)
                for entry in entries
            )
        )
    unassigned: list[dict[str, Any]] = []

    for group_index, group in enumerate(groups):
        module = group["surfaces"][0].get("module_type")
        if module is None:
            for surface in group["surfaces"]:
                unassigned.append(
                    {
                        "surface_id": surface.get("id"),
                        "name": surface.get("name"),
                        "modules": surface["modules"],
                        "reason": "Kein Modultyp gewählt – nicht anschließbar.",
                    }
                )
            continue
        max_series = max_modules_per_string(module, max_voltage, t_min)
        if max_series is None:
            max_series = max(surface["modules"] for surface in group["surfaces"])
        mppt_limits = []
        for entry in entries:
            limit = _get(entry["mppt"], "mppt_max_v", None)
            if limit is None:
                limit = _get(inverter, "mppt_max_v", None)
            limit_modules = max_modules_for_mppt_range(module, limit, t_cold_sunny)
            if limit_modules is not None:
                mppt_limits.append(limit_modules)
        preferred_series = min([max_series, *mppt_limits]) if mppt_limits else max_series
        min_needed = minimum_by_group[group_index] if minimum_by_group else 1
        eligible = [
            surface
            for surface in group["surfaces"]
            if surface["modules"] >= min_needed
        ]
        common_length = preferred_series
        if eligible:
            common_length = min(
                preferred_series, min(surface["modules"] for surface in eligible)
            )
        common_length = max(1, int(round(common_length)))
        units: list[dict[str, Any]] = []
        leftovers: list[dict[str, Any]] = []
        for surface in group["surfaces"]:
            remaining = int(surface["modules"])
            if remaining >= min_needed and remaining >= common_length:
                while remaining >= common_length:
                    units.append(
                        {
                            "surface_ids": [str(surface.get("id"))],
                            "surface_names": [
                                str(surface.get("name") or surface.get("id"))
                            ],
                            "modules": common_length,
                            "mode": "parallel",
                        }
                    )
                    remaining -= common_length
            if remaining > 0:
                leftovers.append({"surface": surface, "modules": remaining})
        rest_modules = sum(item["modules"] for item in leftovers)
        if 0 < rest_modules <= preferred_series and rest_modules >= min_needed:
            units.append(
                {
                    "surface_ids": [
                        str(item["surface"].get("id")) for item in leftovers
                    ],
                    "surface_names": [
                        str(item["surface"].get("name") or item["surface"].get("id"))
                        for item in leftovers
                    ],
                    "modules": rest_modules,
                    "mode": "series",
                }
            )
        elif rest_modules > preferred_series:
            remaining = rest_modules
            ids = [str(item["surface"].get("id")) for item in leftovers]
            names = [
                str(item["surface"].get("name") or item["surface"].get("id"))
                for item in leftovers
            ]
            while remaining >= min_needed:
                take = min(preferred_series, remaining)
                units.append(
                    {
                        "surface_ids": ids,
                        "surface_names": names,
                        "modules": take,
                        "mode": "series",
                    }
                )
                remaining -= take
            if remaining > 0:
                unassigned.append(
                    {
                        "surface_id": ids[-1],
                        "name": names[-1],
                        "modules": remaining,
                        "reason": (
                            f"Rest von {remaining} Modulen – zu wenig Module in "
                            f"Reihe (mind. {min_needed})."
                        ),
                    }
                )
        elif rest_modules > 0:
            for item in leftovers:
                surface = item["surface"]
                # Combine a small rest surface in series with an existing
                # equally oriented string (e.g. 10 + 4 = 14 modules), but only
                # when no unequal parallel strings remain.
                index = next(
                    (
                        unit_index
                        for unit_index, unit in enumerate(units)
                        if unit["mode"] == "parallel"
                        and unit["modules"] + item["modules"] <= preferred_series
                    ),
                    None,
                )
                merged = False
                if index is not None:
                    base = units[index]
                    merged_modules = base["modules"] + item["modules"]
                    remaining = [
                        unit["modules"]
                        for unit_index, unit in enumerate(units)
                        if unit_index != index
                    ]
                    if all(modules == merged_modules for modules in remaining):
                        units.pop(index)
                        units.append(
                            {
                                "surface_ids": list(
                                    dict.fromkeys(
                                        base["surface_ids"] + [str(surface.get("id"))]
                                    )
                                ),
                                "surface_names": list(
                                    dict.fromkeys(
                                        base["surface_names"]
                                        + [str(surface.get("name") or surface.get("id"))]
                                    )
                                ),
                                "modules": merged_modules,
                                "mode": "series",
                            }
                        )
                        merged = True
                if merged:
                    continue
                unassigned.append(
                    {
                        "surface_id": surface.get("id"),
                        "name": surface.get("name") or surface.get("id"),
                        "modules": item["modules"],
                        "reason": (
                            f"{item['modules']} Module – zu wenig Module in Reihe "
                            f"(mind. {min_needed}) und keine gleich ausgerichtete "
                            "Fläche zum Ergänzen. Weglassen, zweiter Wechselrichter "
                            "oder Mikro-Wechselrichter/Optimierer."
                        ),
                    }
                )
        if not units:
            continue
        imp, isc = _module_current(module, t_cell_max)

        def _fits(entry: dict[str, Any], unit_list: list[dict[str, Any]]) -> bool:
            entry_imp = entry["imp"] + len(unit_list) * (imp or 0.0)
            entry_isc = entry["isc"] + len(unit_list) * (isc or 0.0)
            return (
                len(entry["units"]) + len(unit_list) <= entry["input_count"]
                and (entry["limit_current"] is None or entry_imp <= entry["limit_current"] + 1e-9)
                and (entry["limit_short"] is None or entry_isc <= entry["limit_short"] + 1e-9)
            )

        empty = [entry for entry in entries if not entry["groups"]]
        target = next((entry for entry in empty if _fits(entry, units)), None)
        if target is None:
            target = next(
                (
                    entry
                    for entry in entries
                    if any(item["group"]["key"] == group["key"] for item in entry["groups"])
                    and _fits(entry, units)
                ),
                None,
            )
        if target is None:
            target = next((entry for entry in entries if _fits(entry, units)), None)
        if target is None and empty:
            target = empty[0]
        if target is None:
            for unit in units:
                destination = next(
                    (entry for entry in entries if _fits(entry, [unit])), None
                )
                if destination is None:
                    unassigned.append(
                        {
                            "surface_id": unit["surface_ids"][0],
                            "name": unit["surface_names"][0],
                            "modules": unit["modules"],
                            "reason": (
                                "Kein MPPT hat mehr Stromreserve – zweiter "
                                "Wechselrichter nötig."
                            ),
                        }
                    )
                    continue
                destination["units"].append(unit)
                destination["imp"] += imp or 0.0
                destination["isc"] += isc or 0.0
                same = next(
                    (
                        item
                        for item in destination["groups"]
                        if item["group"]["key"] == group["key"]
                    ),
                    None,
                )
                if same is None:
                    destination["groups"].append(
                        {"group": group, "module": module, "units": [unit]}
                    )
                else:
                    same["units"].append(unit)
            continue
        target["units"].extend(units)
        target["imp"] += len(units) * (imp or 0.0)
        target["isc"] += len(units) * (isc or 0.0)
        target["groups"].append({"group": group, "module": module, "units": units})

    result_mppts: list[dict[str, Any]] = []
    for entry in entries:
        unit_entries = [
            (unit, group_entry["module"])
            for group_entry in entry["groups"]
            for unit in group_entry["units"]
        ]
        strings = len(unit_entries)
        modules = sum(unit["modules"] for unit, _module in unit_entries)
        kwp = round(
            sum(
                unit["modules"] * float(getattr(module, "wp", 0) or 0) / 1000.0
                for unit, module in unit_entries
            ),
            3,
        )
        warnings: list[str] = []
        status = STATUS_OK
        if strings > entry["input_count"]:
            status = STATUS_ERROR
            warnings.append(
                f"{strings} Strings an {entry['input_count']} Anschlüssen – das "
                "ist elektrisch nicht zulässig. Stringzahl reduzieren oder einen "
                "anderen MPPT bzw. Wechselrichter wählen."
            )
        for group_entry in entry["groups"]:
            module = group_entry["module"]
            for unit in group_entry["units"]:
                vmp_hot = vmp_at_temperature(module, unit["modules"], t_cell_max)
                voc_cold = voc_cold_voltage(module, unit["modules"], t_min)
                min_v = _get(entry["mppt"], "mppt_min_v", None)
                if min_v is None:
                    min_v = _get(inverter, "mppt_min_v", None)
                start = _get(inverter, "start_voltage_v", None)
                if min_v and vmp_hot is not None and vmp_hot < float(min_v):
                    status = STATUS_ERROR
                    warnings.append(
                        f"{unit['modules']} Module in Reihe sind zu wenig: "
                        f"{_number(vmp_hot)} V bei {_temperature(t_cell_max)} "
                        f"< {_number(min_v)} V MPP-Untergrenze."
                    )
                if start and voc_cold is not None and voc_cold < float(start):
                    status = STATUS_ERROR
                    warnings.append(
                        f"{unit['modules']} Module in Reihe erreichen die "
                        f"Startspannung nicht ({_number(voc_cold)} V kalt < "
                        f"{_number(start)} V)."
                    )
        if entry["limit_current"] is not None and entry["imp"] > entry["limit_current"]:
            status = STATUS_ERROR
            warnings.append(
                f"Summe der Ströme {_number(entry['imp'])} A > "
                f"{_number(entry['limit_current'])} A."
            )
        if entry["limit_short"] is not None and entry["isc"] > entry["limit_short"]:
            status = STATUS_ERROR
            warnings.append(
                f"Summe der Kurzschlussströme {_number(entry['isc'])} A > "
                f"{_number(entry['limit_short'])} A."
            )
        parallel = [
            unit
            for group_entry in entry["groups"]
            for unit in group_entry["units"]
            if unit["mode"] == "parallel"
        ]
        series = [
            unit
            for group_entry in entry["groups"]
            for unit in group_entry["units"]
            if unit["mode"] == "series"
        ]
        parts: list[str] = []
        if parallel:
            parts.append(
                f"{len(parallel)} × {parallel[0]['modules']} Module parallel ("
                + ", ".join(" + ".join(unit["surface_names"]) for unit in parallel)
                + ")"
            )
        if series:
            parts.append(
                f"{len(series)} Reihe{'n' if len(series) != 1 else ''} über mehrere "
                "Flächen ("
                + ", ".join(
                    " + ".join(unit["surface_names"]) + f" = {unit['modules']}"
                    for unit in series
                )
                + ")"
            )
        message = " · ".join(parts) if parts else "Keine Strings zugeordnet."
        result_mppts.append(
            {
                "mppt_id": str(_get(entry["mppt"], "id", "")),
                "name": str(_get(entry["mppt"], "name", f"MPPT {entry['index'] + 1}")),
                "strings": strings,
                "modules": modules,
                "kwp": kwp,
                "input_count": entry["input_count"],
                "groups": [
                    {
                        "azimuth": round(group_entry["group"]["azimuth"], 1),
                        "tilt": round(group_entry["group"]["tilt"], 1),
                        "units": [
                            {
                                "surface_ids": unit["surface_ids"],
                                "surface_names": unit["surface_names"],
                                "modules": unit["modules"],
                                "mode": unit["mode"],
                                "strings": 1,
                            }
                            for unit in group_entry["units"]
                        ],
                    }
                    for group_entry in entry["groups"]
                ],
                "status": status,
                "warnings": warnings,
                "message": message,
            }
        )

    feasible = not unassigned and all(
        entry["status"] != STATUS_ERROR for entry in result_mppts
    )
    error_mppts = [
        entry for entry in result_mppts if entry["status"] == STATUS_ERROR
    ]
    if feasible:
        message = (
            "Der Vorschlag passt zu diesem Wechselrichter."
            if all(entry["status"] == STATUS_OK for entry in result_mppts)
            else "Der Vorschlag ist möglich, aber mit gelben Hinweisen – bitte prüfen."
        )
    else:
        details = [
            warning for entry in error_mppts for warning in entry["warnings"]
        ] + [f"{item['name']}: {item['reason']}" for item in unassigned]
        message = (
            "Mit diesem Wechselrichter so nicht möglich: "
            + " ".join(details[:3])
        )
    total_modules = sum(
        max(0, int(round(_num(_get(surface, "modules", 0)))))
        for surface in surfaces or []
    )
    return {
        "mppts": result_mppts,
        "unassigned": unassigned,
        "feasible": feasible,
        "message": message,
        "total_modules": total_modules,
    }


def inverter_alternative_suggestions(
    templates: list[Any],
    kwp: float,
    min_mppts: int = 0,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Templates with more MPPTs in a similar AC power class."""

    candidates: list[dict[str, Any]] = []
    for template in templates or []:
        mppts = _get(template, "mppts", []) or []
        ac_power = _num(_get(template, "ac_power_kw", 0))
        if len(mppts) <= min_mppts:
            continue
        if ac_power < float(kwp) * 0.6 or ac_power > max(float(kwp) * 2.5, 10.0):
            continue
        candidates.append(
            {
                "id": _get(template, "id"),
                "label": (
                    f"{_get(template, 'manufacturer', '')} "
                    f"{_get(template, 'model', '')}"
                ).strip(),
                "ac_power_kw": ac_power,
                "mppts": len(mppts),
            }
        )
    candidates.sort(
        key=lambda item: (
            abs(item["ac_power_kw"] - float(kwp)),
            -item["mppts"],
        )
    )
    return candidates[:limit]


# ----------------------------------------------------------------------
# check points
# ----------------------------------------------------------------------
def _point(
    key: str,
    label: str,
    value: float | None,
    unit: str,
    limit: float | None,
    status: str,
    message: str,
    loss_pct: float | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "key": key,
        "label": label,
        "value": None if value is None else round(float(value), 2),
        "unit": unit,
        "limit": None if limit is None else round(float(limit), 2),
        "status": status,
        "message": message,
    }
    if loss_pct is not None:
        result["loss_pct"] = round(float(loss_pct), 2)
    return result


def _limit_point(
    key: str,
    label: str,
    value: float | None,
    unit: str,
    limit: float | None,
    mode: str,
    *,
    detail: str = "",
) -> dict[str, Any]:
    """Build one check point.

    ``mode`` is one of ``max_error``, ``max_warn_95``, ``max_warn``,
    ``min_warn`` and ``min_error``.
    """

    if value is None or limit is None:
        return _point(
            key,
            label,
            value,
            unit,
            limit,
            STATUS_UNKNOWN,
            f"{label}: nicht geprüft – Datenblattwert fehlt",
        )
    value = float(value)
    limit = float(limit)
    if mode == "max_error":
        status = STATUS_ERROR if value > limit else STATUS_OK
    elif mode == "max_warn_95":
        status = (
            STATUS_ERROR
            if value > limit
            else STATUS_WARN
            if value > 0.95 * limit
            else STATUS_OK
        )
    elif mode == "max_warn":
        status = STATUS_WARN if value > limit else STATUS_OK
    elif mode == "min_warn":
        status = STATUS_WARN if value < limit else STATUS_OK
    elif mode == "min_error":
        status = STATUS_ERROR if value < limit else STATUS_OK
    else:  # pragma: no cover - programming error
        raise ValueError(f"unknown check mode: {mode}")
    symbol = STATUS_SYMBOL[status]
    near = (
        " – knapp an der Grenze (über 95 %), bei noch tieferen Temperaturen riskant"
        if mode == "max_warn_95" and status == STATUS_WARN
        else ""
    )
    message = (
        f"{label}: {_number(value)} {unit} – Grenze {_number(limit)} {unit}"
        f" {symbol}{detail}{near}"
    )
    return _point(key, label, value, unit, limit, status, message)


def _input_checks(
    item: Any,
    position: int,
    suffix: str,
    site: "Site",
    inverter: "Inverter",
    voltage_limit: float | None,
    voltage_label: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Voltage checks for one physical connection (one string)."""

    module = item.module_type
    modules = int(item.modules)
    t_min = float(site.design_min_temp_c)
    t_cell_max = float(site.design_max_cell_temp_c)
    t_cold_sunny = float(
        getattr(site, "cold_sunny_cell_temp_c", COLD_SUNNY_CELL_TEMP_C)
    )
    label_suffix = f" (Anschluss {position})" if suffix else ""
    cold_label = f"Leerlaufspannung bei {_temperature(t_min)}{label_suffix}"
    mpp_cold_label = (
        f"MPP-Spannung bei {_temperature(t_cold_sunny)} "
        f"(kalter Sonnentag){label_suffix}"
    )
    mpp_warm_label = f"MPP-Spannung bei {_temperature(t_cell_max)}{label_suffix}"
    voc_cold = voc_cold_voltage(module, modules, t_min)
    vmp_cold = vmp_at_temperature(module, modules, t_cold_sunny)
    vmp_warm = vmp_at_temperature(module, modules, t_cell_max)
    vmp_min = _limit_point(
        f"vmp_warm_min:{suffix}" if suffix else "vmp_warm_min",
        f"{mpp_warm_label} (MPP-Bereich)",
        vmp_warm,
        "V",
        inverter.mppt_min_v,
        "min_error",
    )
    if vmp_min["status"] == STATUS_ERROR:
        vmp_min["message"] = (
            f"{mpp_warm_label}: {_number(vmp_warm)} V liegt unter der "
            f"MPP-Untergrenze von {_number(inverter.mppt_min_v)} V – "
            "zu wenig Module in Reihe. ✗"
        )
    voc_start = _limit_point(
        f"voc_cold_start:{suffix}" if suffix else "voc_cold_start",
        f"{cold_label} (Startspannung)",
        voc_cold,
        "V",
        inverter.start_voltage_v,
        "min_error",
    )
    if voc_start["status"] == STATUS_ERROR:
        voc_start["message"] = (
            f"{cold_label}: {_number(voc_cold)} V liegt unter der "
            f"Startspannung von {_number(inverter.start_voltage_v)} V – "
            "zu wenig Module in Reihe. ✗"
        )
    vmp_start = _limit_point(
        f"vmp_warm_start:{suffix}" if suffix else "vmp_warm_start",
        f"{mpp_warm_label} (Startspannung)",
        vmp_warm,
        "V",
        inverter.start_voltage_v,
        "min_error",
    )
    if vmp_start["status"] == STATUS_ERROR:
        vmp_start["message"] = (
            f"{mpp_warm_label}: {_number(vmp_warm)} V liegt unter der "
            f"Startspannung von {_number(inverter.start_voltage_v)} V – "
            "zu wenig Module in Reihe. ✗"
        )
    vmp_cold_max = _limit_point(
        f"vmp_cold_max:{suffix}" if suffix else "vmp_cold_max",
        f"{mpp_cold_label} (oberer MPP-Bereich)",
        vmp_cold,
        "V",
        inverter.mppt_max_v,
        "max_warn",
    )
    if vmp_cold_max["status"] == STATUS_WARN:
        vmp_cold_max["message"] = (
            "Ertragsverlust an kalten, sonnigen Tagen: die Arbeitsspannung liegt "
            f"über dem MPPT-Bereich ({_number(vmp_cold)} V > "
            f"{_number(inverter.mppt_max_v)} V) – 1 Modul weniger pro String "
            "wäre optimal."
        )
        vmp_cold_max["explanation"] = (
            "Die tiefste Auslegungstemperatur gilt nachts – dann ist keine "
            "Einstrahlung da und es fließt kein Strom. An kalten, sonnigen "
            "Tagen erwärmt die Sonne die Zellen um 15–30 K über die Luft; "
            f"deshalb prüfen wir die MPP-Spannung hier bei {_temperature(t_cold_sunny)}. "
            "Zwischen dem oberen MPPT-Bereich und der maximalen DC-Spannung "
            "entsteht kein Schaden, aber der Wechselrichter kann den optimalen "
            "Arbeitspunkt nicht einstellen. Die Voc-Grenze bleibt bei der "
            "tiefsten Temperatur."
        )
    checks = [
        _limit_point(
            f"voc_cold_wr:{suffix}" if suffix else "voc_cold_wr",
            f"{cold_label} ({voltage_label})",
            voc_cold,
            "V",
            voltage_limit,
            "max_warn_95",
        ),
        _limit_point(
            f"voc_cold_module:{suffix}" if suffix else "voc_cold_module",
            f"{cold_label} (Modul-Grenze)",
            voc_cold,
            "V",
            getattr(module, "max_system_voltage_v", None),
            "max_warn_95",
        ),
        vmp_min,
        voc_start,
        vmp_start,
        vmp_cold_max,
    ]
    result = {
        "input_id": item.id,
        "modules": modules,
        "module_name": module.name or "",
        "surface_id": item.surface_id,
        "voc_cold_v": None if voc_cold is None else round(float(voc_cold), 2),
        "vmp_warm_v": None if vmp_warm is None else round(float(vmp_warm), 2),
        "vmp_cold_v": None if vmp_cold is None else round(float(vmp_cold), 2),
        "cold_sunny_cell_temp_c": t_cold_sunny,
        "overall": _status_of([check["status"] for check in checks]),
        "checks": checks,
    }
    return checks, result


def _surface_lookup(site: "Site") -> dict[str, Any]:
    return {surface.id: surface for surface in site.planner.surfaces}


def _orientation_check(
    occupied: list[Any], site: "Site"
) -> dict[str, Any] | None:
    if len(occupied) < 2:
        return None
    surfaces = _surface_lookup(site)
    known = [
        (item, surfaces.get(item.surface_id))
        for item in occupied
        if item.surface_id and item.surface_id in surfaces
    ]
    key = "orientation_mix"
    label = "Ausrichtung der parallelen Strings"
    if len(known) < 2:
        return _point(
            key,
            label,
            None,
            "",
            None,
            STATUS_UNKNOWN,
            f"{label}: nicht geprüft – Flächenzuordnung fehlt",
        )

    def _azimuth_difference(first: float, second: float) -> float:
        diff = abs(float(first) - float(second)) % 360.0
        return min(diff, 360.0 - diff)

    worst: tuple[Any, Any, float] | None = None
    for index, (item_a, surface_a) in enumerate(known):
        for item_b, surface_b in known[index + 1:]:
            az_diff = _azimuth_difference(surface_a.azimuth, surface_b.azimuth)
            tilt_diff = abs(float(surface_a.tilt) - float(surface_b.tilt))
            difference = max(az_diff, tilt_diff)
            if worst is None or difference > worst[2]:
                worst = (surface_a, surface_b, difference)
    if worst is None:
        return None
    first, second, difference = worst
    if difference > 20.0:
        return _point(
            key,
            label,
            round(difference, 1),
            "°",
            20.0,
            STATUS_OK,
            "Verschiedene Ausrichtungen parallel sind erlaubt: "
            f"„{first.name}“ ({_number(first.azimuth, 0)}°/{_number(first.tilt, 0)}°) "
            f"und „{second.name}“ ({_number(second.azimuth, 0)}°/{_number(second.tilt, 0)}°). "
            "Rechne mit einem geringen Ertragsverlust, weil die Strings nicht "
            "gleichzeitig ihren besten Punkt treffen.",
        )
    return _point(
        key,
        label,
        round(difference, 1),
        "°",
        20.0,
        STATUS_OK,
        "Alle parallelen Strings sind ähnlich ausgerichtet "
        f"(größter Unterschied {_number(difference, 0)}°).",
    )


def _series_orientation_check(
    occupied: list[Any], site: "Site"
) -> dict[str, Any] | None:
    """Warn when one string combines modules from differently oriented faces."""

    if not occupied:
        return None
    surfaces = _surface_lookup(site)

    def _azimuth_difference(first: float, second: float) -> float:
        diff = abs(float(first) - float(second)) % 360.0
        return min(diff, 360.0 - diff)

    worst: tuple[Any, Any, float] | None = None
    for item in occupied:
        ids = list(getattr(item, "surface_ids", []) or [])
        if not ids and getattr(item, "surface_id", None):
            ids = [item.surface_id]
        known = [surfaces.get(str(surface_id)) for surface_id in ids]
        known = [surface for surface in known if surface is not None]
        if len(known) < 2:
            continue
        for index, first in enumerate(known):
            for second in known[index + 1:]:
                difference = max(
                    _azimuth_difference(first.azimuth, second.azimuth),
                    abs(float(first.tilt) - float(second.tilt)),
                )
                if worst is None or difference > worst[2]:
                    worst = (first, second, difference)
    if worst is None or worst[2] <= 20.0:
        return None
    first, second, difference = worst
    return _point(
        "series_orientation",
        "Ausrichtung in Reihe",
        round(difference, 1),
        "°",
        20.0,
        STATUS_WARN,
        "In Reihe über zwei Ausrichtungen: "
        f"„{first.name}“ und „{second.name}“ liegen {_number(difference, 0)}° "
        "auseinander. Ein String hat nur einen Arbeitspunkt – das kostet Ertrag. "
        "Besser parallel auf zwei Anschlüsse verteilen oder je Ausrichtung einen "
        "eigenen MPPT nutzen.",
    )


def _sum_or_none(values: list[float | None]) -> float | None:
    if any(value is None for value in values):
        return None
    return sum(float(value) for value in values if value is not None)


def check_mppt_strings(mppt: "Mppt", inverter: "Inverter", site: "Site") -> dict[str, Any]:
    """Return the traffic light result for one MPPT and all its connections."""

    entry: dict[str, Any] = {
        "mppt_id": mppt.id,
        "mppt_name": mppt.name,
        "inverter_id": inverter.id,
        "inverter_name": inverter.name,
        "overall": STATUS_UNKNOWN,
        "summary": "",
        "checks": [],
        "inputs": [],
    }
    all_inputs = list(getattr(mppt, "inputs", []) or [])
    occupied = [item for item in all_inputs if int(item.modules) > 0]
    if not occupied:
        entry["summary"] = (
            f"Keine Verschaltung hinterlegt · {_number(mppt.power_kwp, 2)} kWp"
        )
        return entry

    input_count = (
        int(mppt.input_count)
        if getattr(mppt, "input_count", None) is not None
        else int(inverter.inputs_per_mppt)
    )
    voltage_limit = (
        float(inverter.max_dc_voltage_v)
        if inverter.max_dc_voltage_v is not None
        else (
            float(site.planner.design_max_voltage_v)
            if site.planner.design_max_voltage_v is not None
            else None
        )
    )
    voltage_label = (
        "Wechselrichter"
        if inverter.max_dc_voltage_v is not None
        else "Planer-Annahme"
        if site.planner.design_max_voltage_v is not None
        else "Wechselrichter"
    )

    checks: list[dict[str, Any]] = []
    input_results: list[dict[str, Any]] = []
    multiple = len(occupied) > 1
    for position, item in enumerate(occupied):
        suffix = str(item.id) if multiple else ""
        item_checks, item_result = _input_checks(
            item,
            position + 1,
            suffix,
            site,
            inverter,
            voltage_limit,
            voltage_label,
        )
        checks.extend(item_checks)
        input_results.append(item_result)

    module_types = [item.module_type for item in occupied]
    isc_values = [
        _isc_hot(item.module_type, float(site.design_max_cell_temp_c))
        for item in occupied
    ]
    imp_values = [
        getattr(item.module_type, "imp_a", None) for item in occupied
    ]
    isc_total = _sum_or_none(isc_values)
    imp_total = _sum_or_none(imp_values)
    limit_short = (
        mppt.max_short_circuit_current_a
        if mppt.max_short_circuit_current_a is not None
        else inverter.max_short_circuit_current_a
    )
    limit_current = (
        mppt.max_input_current_a
        if mppt.max_input_current_a is not None
        else inverter.max_input_current_a
    )
    isc_label = f"Kurzschlussstrom bei {_temperature(float(site.design_max_cell_temp_c))}"
    checks.append(
        _limit_point(
            "isc_total",
            isc_label,
            isc_total,
            "A",
            limit_short,
            "max_error",
        )
    )

    if imp_total is None or limit_current is None or imp_total <= 0:
        status = (
            STATUS_UNKNOWN
            if (imp_total is None or limit_current is None)
            else STATUS_OK
        )
        message = (
            "Eingangsstrom: nicht geprüft – Datenblattwert fehlt"
            if status == STATUS_UNKNOWN
            else (
                f"Eingangsstrom: {_number(imp_total)} A – Grenze "
                f"{_number(limit_current)} A {STATUS_SYMBOL[status]}"
            )
        )
        checks.append(
            _point(
                "imp_total",
                "Eingangsstrom bei voller Sonne",
                imp_total,
                "A",
                limit_current,
                status,
                message,
            )
        )
    else:
        loss_pct = max(0.0, (1.0 - float(limit_current) / float(imp_total)) * 100.0)
        status = STATUS_ERROR if imp_total > limit_current else STATUS_OK
        detail = (
            " · die Stromsumme liegt über der Grenze – Strings aufteilen oder "
            "einen Wechselrichter mit mehr Eingangsstrom wählen"
            if status == STATUS_ERROR
            else ""
        )
        checks.append(
            _point(
                "imp_total",
                "Eingangsstrom bei voller Sonne",
                imp_total,
                "A",
                limit_current,
                status,
                f"Eingangsstrom: {_number(imp_total)} A – Grenze "
                f"{_number(limit_current)} A {STATUS_SYMBOL[status]}{detail}",
                loss_pct=loss_pct if status == STATUS_ERROR else None,
            )
        )

    # --- topology checks ------------------------------------------------
    if len(occupied) > input_count:
        checks.append(
            _point(
                "input_count",
                "Belegte Anschlüsse",
                len(occupied),
                "Anschlüsse",
                input_count,
                STATUS_ERROR,
                f"{len(occupied)} Strings an {input_count} Anschlüssen: Das ist "
                "elektrisch nicht zulässig – pro MPPT sind nur so viele Strings "
                "erlaubt, wie das Datenblatt als Eingänge nennt. Strings "
                "zusammenfassen oder einen anderen MPPT/Wechselrichter verwenden.",
            )
        )
    else:
        checks.append(
            _point(
                "input_count",
                "Belegte Anschlüsse",
                len(occupied),
                "Anschlüsse",
                input_count,
                STATUS_OK,
                f"{len(occupied)} von {input_count} Anschlüssen belegt.",
            )
        )

    if len(occupied) > 1:
        module_counts = sorted({int(item.modules) for item in occupied}, reverse=True)
        same_module = all(
            (item.module_type.id or item.module_type.name)
            == (module_types[0].id or module_types[0].name)
            for item in occupied
        )
        joined = " und ".join(str(value) for value in module_counts[:2])
        if len(module_counts) > 2:
            joined = ", ".join(str(value) for value in module_counts[:-1])
            joined += f" und {module_counts[-1]}"
        vmp_values = [
            vmp_at_temperature(item.module_type, int(item.modules), 25.0)
            for item in occupied
        ]
        if any(value is None for value in vmp_values):
            checks.append(
                _point(
                    "parallel_length",
                    "Gleich lange Strings",
                    module_counts[0],
                    "Module",
                    module_counts[-1],
                    STATUS_UNKNOWN,
                    f"Strings {joined} Module – Spannung nicht geprüft, weil "
                    "Vmp im Datenblatt fehlt.",
                )
            )
        else:
            known = [float(value) for value in vmp_values if value is not None]
            max_vmp = max(known)
            min_vmp = min(known)
            difference = ((max_vmp - min_vmp) / max_vmp * 100.0) if max_vmp > 0 else 0.0
            if difference > 10.0:
                status = STATUS_ERROR
                message = (
                    "Nicht parallel schalten: Die String-Spannung unterscheidet "
                    f"sich um {_number(difference)} % (Grenze 10 %). {joined} Module – "
                    "gleiche Länge und gleicher Modultyp sind nötig, sonst je "
                    "Ausrichtung ein eigener MPPT."
                )
            elif difference > 5.0:
                status = STATUS_WARN
                message = (
                    "Ertragsverlust durch ungleiche Strings: Die String-Spannung "
                    f"unterscheidet sich um {_number(difference)} % (grün bis 5 %, "
                    f"gelb bis 10 %). {joined} Module – gleiche Länge und gleicher "
                    "Modultyp wären besser."
                )
            elif len(module_counts) == 1 and same_module:
                status = STATUS_OK
                message = (
                    f"Alle parallelen Strings sind gleich lang ({module_counts[0]} "
                    "Module) und nutzen denselben Modultyp."
                )
            else:
                status = STATUS_OK
                message = (
                    f"Strings mit {joined} Modulen bzw. unterschiedlichem Modultyp: "
                    f"Die Spannung passt trotzdem (Unterschied {_number(difference)} %)."
                )
            checks.append(
                _point(
                    "parallel_length",
                    "Gleich lange Strings",
                    module_counts[0],
                    "Module",
                    module_counts[-1],
                    status,
                    message,
                )
            )
            checks.append(
                _point(
                    "parallel_voltage",
                    "Spannung der parallelen Strings",
                    round(max_vmp, 1),
                    "V",
                    round(min_vmp, 1),
                    status,
                    f"String-Spannung bei 25 °C: {_number(min_vmp)}–{_number(max_vmp)} V "
                    f"(Unterschied {_number(difference)} %).",
                )
            )
    orientation = _orientation_check(occupied, site)
    if orientation is not None:
        checks.append(orientation)
    series_orientation = _series_orientation_check(occupied, site)
    if series_orientation is not None:
        checks.append(series_orientation)

    # --- summary --------------------------------------------------------
    total_modules = sum(int(item.modules) for item in occupied)
    kwp = round(
        sum(
            float(item.modules) * float(item.module_type.wp) / 1000.0
            for item in occupied
        ),
        3,
    )
    first_module = module_types[0]
    same_module = all(
        (item.module_type.id or item.module_type.name)
        == (first_module.id or first_module.name)
        for item in occupied
    )
    same_length = len({int(item.modules) for item in occupied}) == 1
    if same_length and same_module:
        summary = (
            f"{len(occupied)} × {int(occupied[0].modules)} Module = "
            f"{_number(kwp, 2)} kWp"
        )
    else:
        summary = (
            " + ".join(str(int(item.modules)) for item in occupied)
            + f" Module = {_number(kwp, 2)} kWp"
        )
    entry["summary"] = summary
    entry["module_name"] = first_module.name or "" if same_module else ""
    entry["modules_per_string"] = max(int(item.modules) for item in occupied)
    entry["strings_parallel"] = len(occupied)
    entry["total_modules"] = total_modules
    entry["kwp"] = kwp
    entry["power_kwp"] = kwp
    entry["input_count"] = input_count
    entry["occupied_inputs"] = len(occupied)
    entry["inputs"] = input_results
    entry["checks"] = checks
    entry["overall"] = _status_of(
        [check["status"] for check in checks]
        + [result["overall"] for result in input_results]
    )
    return entry


def check_site_strings(site: "Site") -> dict[str, Any]:
    """Check every MPPT of the site and return the API payload."""

    mppts = [
        check_mppt_strings(mppt, inverter, site)
        for inverter in site.inverters
        for mppt in inverter.mppts
    ]
    return {
        "design_min_temp_c": site.design_min_temp_c,
        "cold_sunny_cell_temp_c": float(
            getattr(site, "cold_sunny_cell_temp_c", COLD_SUNNY_CELL_TEMP_C)
        ),
        "design_max_cell_temp_c": site.design_max_cell_temp_c,
        "planner_max_voltage_v": site.planner.design_max_voltage_v,
        "overall": _status_of([entry["overall"] for entry in mppts]),
        "mppts": mppts,
    }

"""Pydantic-v2 data models for the SolarSicht configuration.

The field names follow ``docs/03_Schnittstellen.md`` exactly.  The models
perform all validation that is required to keep the forecast engine safe:
horizon length, shading grid shape, angle ranges and positive array sizes.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .string_check import (
    max_modules_per_string,
    suggest_layout,
    suggest_string_layout,
    voc_cold_voltage,
)
from .weather_models import normalize_weather_model
from .planner_geometry import (
    DEFAULT_EDGE_MARGIN_M,
    DEFAULT_OBSTACLE_MARGIN_M,
    surface_kwp as _surface_kwp_geometry,
    surface_modules as _surface_modules_geometry,
)

# Default temperature coefficients (percent per Kelvin) per module technology.
MODULE_TEMP_COEFF_PCT: dict[str, float] = {
    "mono_si": -0.40,
    "multi_si": -0.42,
    "perc": -0.35,
    "topcon": -0.30,
    "cdte": -0.25,
}

ModuleTech = Literal["mono_si", "multi_si", "perc", "topcon", "cdte"]
Mounting = Literal["open", "mix", "insulated"]
Tracking = Literal["fixed", "single_axis", "dual_axis"]
ShadingMode = Literal["off", "monthly", "grid"]
ManualSnowUntil = Literal["manual", "tomorrow", "thaw"]
# ISO country codes.  CZ can be added here together with an entry in
# planning_defaults.py without touching API or persistence code.
CountryCode = Literal["AT", "DE"]
PlanningGoalPrimary = Literal["economics", "autarky", "self_consumption", "backup"]
BuildingType = Literal["apartment", "sfh", "mfh"]
PresenceDaytime = Literal["home", "away", "mixed"]
EnergySourceKind = Literal["bill", "estimate", "measured"]
EvStrategy = Literal["pv", "night", "mixed", "immediate"]
EvFuel = Literal["none", "diesel", "petrol"]
HeatPumpSource = Literal["air", "ground", "water"]
HotWaterSource = Literal[
    "none",
    "pellets",
    "woodchips",
    "logwood",
    "oil",
    "gas",
    "district",
    "electric",
    "heat_pump",
]
HotWaterDevice = Literal["none", "heating_rod", "heat_pump"]
HotWaterPriority = Literal["battery_first", "hot_water_first"]
# ``boiler`` is the previous behaviour (separate domestic hot-water tank).
# ``buffer`` is a heating-water buffer with a fresh-water module / heat
# exchanger; ``combi`` (hygiene tank) is calculated exactly like a buffer.
HotWaterStorageKind = Literal["boiler", "buffer", "combi"]
ExistingPvOperation = Literal["full_feed", "surplus"]
ExistingPvRevenueUnit = Literal["ct_kwh", "eur_year"]
ExistingPvKind = Literal["roof", "balcony"]
OtherLoadKind = Literal[
    "ac",
    "pool",
    "pool_heat_pump",
    "hot_water_heat_pump",
    "heizstab",
    "sauna",
    "solarium",
    "server",
    "other",
]
FeedInType = Literal["fixed", "market", "eeg", "none"]
TariffType = Literal["fixed", "dynamic"]
BatteryBackupMode = Literal["none", "backup", "whole_home"]
ChargePlanEvMode = Literal["pv_first_cheap"]
ObstacleSource = Literal["manual", "osm", "messung"]
PlannerRoofType = Literal["gable", "hip", "shed", "flat"]
PlannerRoofEnd = Literal["hip", "gable", "joined"]
PlannerSurfaceKind = Literal["roof", "wall", "ground"]
PlannerOrientation = Literal["portrait", "landscape"]
PlannerNeighborKind = Literal["building", "tree", "wood"]
RoofObstacleKind = Literal["skylight", "chimney", "vent", "other"]
VictronDeviceType = Literal["solarcharger", "pvinverter"]

HORIZON_POINTS = 72
SHADING_MONTHS = 12
SHADING_HOURS = 24


def _validate_percent_list(values: list[float], length: int, label: str) -> list[float]:
    if len(values) != length:
        raise ValueError(f"{label} must contain exactly {length} values, got {len(values)}")
    for value in values:
        if not 0 <= value <= 100:
            raise ValueError(f"{label} values must be between 0 and 100")
    return values


def _validate_polygon(
    value: list[list[float]] | None, label: str, *, geodetic: bool
) -> list[list[float]] | None:
    """Validate an open polygon ring (no repeated closing point required)."""

    if value is None:
        return None
    if len(value) < 3:
        raise ValueError(f"{label} muss mindestens 3 Punkte enthalten")
    points: list[list[float]] = []
    for index, point in enumerate(value):
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError(f"{label}[{index}] muss aus [x, y] bzw. [lat, lon] bestehen")
        try:
            first = float(point[0])
            second = float(point[1])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label}[{index}] enthält keine gültigen Zahlen") from exc
        if geodetic:
            if not -90.0 <= first <= 90.0:
                raise ValueError(f"{label}[{index}] Breitengrad muss zwischen -90 und 90 liegen")
            if not -180.0 <= second <= 180.0:
                raise ValueError(f"{label}[{index}] Längengrad muss zwischen -180 und 180 liegen")
        points.append([first, second])
    if len({(round(point[0], 9), round(point[1], 9)) for point in points}) < 3:
        raise ValueError(f"{label} muss mindestens 3 verschiedene Punkte enthalten")
    area = 0.0
    for index, point in enumerate(points):
        nxt = points[(index + 1) % len(points)]
        area += point[0] * nxt[1] - nxt[0] * point[1]
    if abs(area) < 1e-12:
        raise ValueError(f"{label} hat keine Fläche")
    return points


class Obstacle(BaseModel):
    """A sky obstacle described by an azimuth sector and an elevation.

    ``source`` and ``osm_id`` are optional bookkeeping fields.  Manual
    obstacles keep the default ``source="manual"``; obstacles generated from
    OpenStreetMap are marked ``source="osm"`` so that a later recalculation can
    replace exactly those and leave manual entries untouched.
    """

    model_config = ConfigDict(extra="forbid")

    az_from: float = Field(..., ge=0, le=360, description="Start azimuth (0=N, 90=E)")
    az_to: float = Field(..., ge=0, le=360, description="End azimuth, may wrap over north")
    height: float = Field(..., ge=0, le=90, description="Obstacle elevation in degrees")
    source: ObstacleSource = "manual"
    osm_id: str | None = Field(
        default=None,
        description="OpenStreetMap object id, e.g. 'way/123' (only for source='osm')",
    )

    @field_validator("osm_id", mode="before")
    @classmethod
    def _coerce_osm_id(cls, value: Any) -> str | None:
        if value is None or value == "":
            return None
        return str(value)



class ShadingProfile(BaseModel):
    """Manual shading estimate applied to the direct beam only."""

    model_config = ConfigDict(extra="forbid")

    mode: ShadingMode = "off"
    monthly: list[float] = Field(
        default_factory=lambda: [0.0] * SHADING_MONTHS,
        description="12 monthly shading percentages (0..100)",
    )
    grid: list[list[float]] = Field(
        default_factory=lambda: [[0.0] * SHADING_HOURS for _ in range(SHADING_MONTHS)],
        description="12 months x 24 local hours shading percentages (0..100)",
    )

    @field_validator("monthly")
    @classmethod
    def _check_monthly(cls, value: list[float]) -> list[float]:
        return _validate_percent_list(value, SHADING_MONTHS, "monthly")

    @field_validator("grid")
    @classmethod
    def _check_grid(cls, value: list[list[float]]) -> list[list[float]]:
        if len(value) != SHADING_MONTHS:
            raise ValueError(f"grid must contain exactly {SHADING_MONTHS} months")
        for month, row in enumerate(value):
            _validate_percent_list(row, SHADING_HOURS, f"grid[{month}]")
        return value


class SnowManual(BaseModel):
    """Manual snow override for one MPPT."""

    model_config = ConfigDict(extra="forbid")

    active: bool = False
    coverage_pct: float = Field(100.0, ge=0, le=100)
    until: ManualSnowUntil = "manual"
    set_at: datetime | None = None


class SnowConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_enabled: bool = True
    manual: SnowManual = Field(default_factory=SnowManual)


class VictronRef(BaseModel):
    """Reference to one device (and optionally one tracker) on Venus OS."""

    model_config = ConfigDict(extra="forbid")

    type: VictronDeviceType
    instance: int = Field(..., ge=0, le=9999)
    tracker: int | None = Field(
        default=None,
        ge=0,
        le=32,
        description="0-based PV tracker index; only for solarcharger",
    )


LocalSourceKind = Literal["fronius", "deye_solarman", "sma_modbus", "huawei_modbus"]


class LocalInverterSource(BaseModel):
    """Direktes Auslesen eines Wechselrichters im Heimnetz (nur lesend).

    Für Nutzer ohne Home Assistant: Fronius über die offene „Solar API“
    (HTTP), Deye über den Solarman-WLAN-Stick (Port 8899, Protokoll V5).
    """

    model_config = ConfigDict(extra="forbid")

    kind: LocalSourceKind
    host: str = Field(..., min_length=1, max_length=253)
    port: int | None = Field(default=None, ge=1, le=65535)
    logger_serial: int | None = Field(
        default=None, ge=1, le=4_294_967_295, description="Seriennummer des Solarman-Sticks (Deye)"
    )
    modbus_slave: int = Field(default=1, ge=0, le=247)

    @field_validator("host", mode="before")
    @classmethod
    def _strip_host(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = value.strip()
            for prefix in ("http://", "https://"):
                if value.lower().startswith(prefix):
                    value = value[len(prefix):]
            value = value.rstrip("/")
        return value


class VictronSource(BaseModel):
    """Connection settings for the local Venus OS MQTT broker.

    ``password`` is persisted but deliberately never returned by the API
    (see ``solarsicht.api``).  The remaining fields are optional so old
    configurations stay valid and Victron can be disabled by default.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    host: str = ""
    port: int = Field(1883, ge=1, le=65535)
    username: str | None = None
    password: str | None = None
    tls: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.enabled and str(self.host or "").strip())


class SourcesConfig(BaseModel):
    """All optional measured-value sources (currently Victron)."""

    model_config = ConfigDict(extra="forbid")

    victron: VictronSource = Field(default_factory=VictronSource)


class EosExportConfig(BaseModel):
    """PV forecast export for Akkudoktor-EOS.

    ``ha_sensor`` publishes ``sensor.solarsicht_pv_prognose_eos`` (needs the
    Home Assistant publishing).  ``url`` additionally pushes the forecast to
    the EOS REST API after every refresh, e.g. ``http://eos-host:8503``.
    """

    model_config = ConfigDict(extra="forbid")

    ha_sensor: bool = True
    push_enabled: bool = False
    url: str = ""
    inverter_ids: list[str] = Field(default_factory=list)
    horizon_hours: int = Field(48, ge=6, le=96)

    @field_validator("url", mode="before")
    @classmethod
    def _clean_url(cls, value: Any) -> str:
        text = str(value or "").strip().rstrip("/")
        if text and not re.match(r"^https?://", text, re.IGNORECASE):
            text = f"http://{text}"
        return text

    @property
    def push_configured(self) -> bool:
        return bool(self.push_enabled and self.url)


class StationConfig(BaseModel):
    """Optional local weather station in Home Assistant.

    Only the horizontal global irradiance is needed for the nowcast.  The
    temperature sensor is optional and is currently read for diagnostics and
    the UI status; it does not change the physics chain by itself.
    """

    model_config = ConfigDict(extra="forbid")

    ghi_entity: str | None = Field(
        default=None,
        description="HA sensor for horizontal global irradiance in W/m²",
    )
    temperature_entity: str | None = Field(
        default=None,
        description="Optional HA temperature sensor in °C",
    )

    @field_validator("ghi_entity", "temperature_entity", mode="before")
    @classmethod
    def _blank_entity_is_none(cls, value: Any) -> str | None:
        text = str(value or "").strip()
        return text or None


class ModelConfig(BaseModel):
    """Global physical model settings.

    ``hay_davies`` is accepted as a spelling variant because the frontend
    uses it; the forecast engine translates it to pvlib's ``haydavies``.
    """

    model_config = ConfigDict(extra="forbid")

    diffuse_model: Literal["perez", "haydavies", "hay_davies"] = "perez"
    albedo: float = Field(
        0.15,
        ge=0,
        le=1,
        description="Albedo des Bodens ohne Schnee (Grundwert)",
    )
    snow_albedo_enabled: bool = Field(
        default=True,
        description=(
            "Bodenreflexion bei Schnee am Boden automatisch erhöhen "
            "(unabhängig von Schnee auf den Modulen)"
        ),
    )
    snow_albedo_min_tilt: float = Field(
        default=60.0,
        ge=0.0,
        le=90.0,
        description=(
            "Mindestneigung in Grad, ab der die erhöhte Schnee-Albedo gilt"
        ),
    )
    snow_slide: float = Field(0.3, ge=0, le=1, description="Snow slide-off coefficient")
    reflection_losses: bool = Field(
        default=True,
        description=(
            "Reflexionsverluste am Modulglas bei flachem Lichteinfall "
            "berücksichtigen (IAM); wichtig für Ost/West-Dächer im Winter"
        ),
    )
    fog_detection: bool = Field(
        default=True,
        description="Reduce today's/tomorrow's forecast when high fog is likely",
    )
    bias_learning: bool = Field(
        default=False,
        description=(
            "Prognose aus den eigenen Messwerten der letzten Wochen nachkorrigieren "
            "(je Wetterlage ein Faktor; die unkorrigierte Prognose bleibt sichtbar)"
        ),
    )
    weather_model: str = "best_match"

    @field_validator("weather_model", mode="before")
    @classmethod
    def _normalize_weather_model(cls, value: Any) -> str:
        """Migrate old/invalid model ids without breaking stored configs.

        ``ecmwf`` was never a valid Open-Meteo identifier.  It is mapped to
        ``ecmwf_ifs025``; unknown values fall back to ``best_match`` instead
        of making a previously saved site unloadable.
        """

        return normalize_weather_model(value)

    # Fields written by the existing frontend.  They are kept so that a
    # configuration round-trip through the UI does not lose settings.
    module_defaults: dict[str, Any] = Field(default_factory=dict)
    comparison_source_name: str = "Referenz-API"
    comparison_source_url: str = ""


class CompareSource(BaseModel):
    """An external/HA energy sensor used as an optional comparison series."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    entity: str = Field(..., min_length=1)


# ----------------------------------------------------------------------
# planning demand models (Etappe E0/E1)
# ----------------------------------------------------------------------
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _check_time(value: str, label: str) -> str:
    text = str(value or "").strip()
    if not _TIME_RE.match(text):
        raise ValueError(f"{label} muss im Format HH:MM vorliegen")
    return text


class HouseholdDemand(BaseModel):
    """Household electricity demand – annual consumption or an estimate."""

    model_config = ConfigDict(extra="forbid")

    persons: int = Field(4, ge=1, le=12)
    building_type: BuildingType = "sfh"
    electric_dhw: bool = False
    annual_kwh: float | None = Field(default=None, ge=0, le=50_000)
    source: EnergySourceKind = "estimate"
    profile: Literal["synthetic", "opsd", "lpg", "measured"] = "synthetic"
    measured_profile_id: str | None = None
    presence_daytime: PresenceDaytime = "mixed"


class EvDemand(BaseModel):
    """Electric-car demand at home."""

    model_config = ConfigDict(extra="forbid")

    present: bool = False
    planned: bool = False
    count: int = Field(1, ge=0, le=4)
    km_per_year: float = Field(12_000, ge=0, le=80_000)
    consumption_kwh_per_100km: float = Field(18.0, ge=5, le=50)
    charging_loss_pct: float = Field(10.0, ge=0, le=35)
    home_share: float = Field(0.6, ge=0, le=1)
    charger_kw: float = Field(11.0, ge=1.4, le=22)
    strategy: EvStrategy = "mixed"
    home_days_per_week: int = Field(5, ge=0, le=7)
    plugged_from: str = "17:00"
    plugged_to: str = "07:00"
    grid_fallback: bool = True
    # Ladeoption für den dynamischen Tarif: Das Auto lädt im Fenster
    # ``plugged_from``–``plugged_to`` in den günstigsten Stunden.  Die
    # PV-Überschuss-Ladung hat in der Simulation weiterhin Vorrang.
    cheapest_hours: bool = Field(
        default=False,
        description="E-Auto in den günstigsten Stunden des Ladefensters laden",
    )

    # Comparison with the combustion car that is replaced (or would be driven).
    # ``none`` means "already electric" and therefore no fuel saving.
    fuel: EvFuel = "diesel"
    fuel_consumption_l_per_100km: float | None = Field(default=None, ge=0, le=30)
    fuel_price_eur_per_l: float | None = Field(default=None, ge=0.2, le=5.0)
    maintenance_difference_eur_year: float = Field(0.0, ge=-5_000, le=5_000)
    extra_cost_eur: float | None = Field(default=None, ge=0, le=100_000)

    @field_validator("plugged_from", "plugged_to")
    @classmethod
    def _check_clock(cls, value: str, info) -> str:
        return _check_time(value, info.field_name)

    @model_validator(mode="before")
    @classmethod
    def _legacy_fuel(cls, value: Any) -> Any:
        """Old configs did not know the fuel comparison.

        They must keep loading, but an existing electric car must not suddenly
        acquire a diesel saving.  New configs send ``fuel`` explicitly.
        """

        if isinstance(value, dict) and "fuel" not in value:
            if bool(value.get("present")) or bool(value.get("planned")):
                return {**value, "fuel": "none"}
        return value

    @property
    def active(self) -> bool:
        return bool(self.present or self.planned)


class HeatPumpDemand(BaseModel):
    """Air/ground/water heat pump with optional hot water and heating rod."""

    model_config = ConfigDict(extra="forbid")

    present: bool = False
    planned: bool = False
    source: HeatPumpSource = "air"
    heated_area_m2: float = Field(140, ge=10, le=1_000)
    hwb_kwh_m2a: float = Field(80, ge=5, le=400)
    building_age: str = "1991_2000"
    jaz: float = Field(3.4, ge=1.5, le=6.0)
    dhw_included: bool = True
    dhw_share: float = Field(0.20, ge=0, le=0.5)
    flow_temp_c: float = Field(45, ge=25, le=70)
    heat_limit_temp_c: float = Field(15, ge=10, le=18)
    heating_kw: float | None = Field(default=None, ge=0, le=50)
    heizstab_kw: float = Field(0, ge=0, le=20)
    # Use the useful heat from ``hot_water.annual_fuel_quantity`` instead of
    # the area × HWB estimate.  That is more accurate when the user knows the
    # yearly fuel consumption.  The DHW part stays with the existing boiler so
    # the heat-pump heat demand is "useful heat − hot water".
    use_fuel_demand: bool = Field(
        default=False,
        description="Take the heat demand from the entered annual fuel quantity",
    )

    @property
    def active(self) -> bool:
        return bool(self.present or self.planned)


# Plausible heating values per fuel unit.  The single ``heating_value_override``
# field is interpreted in the unit of the selected source, so the allowed range
# depends on the source.
HEATING_VALUE_RANGES: dict[str, tuple[float, float]] = {
    "pellets": (1.5, 8.0),  # kWh/kg
    "woodchips": (300.0, 1_500.0),  # kWh/srm
    "logwood": (800.0, 3_000.0),  # kWh/rm
    "oil": (5.0, 15.0),  # kWh/l
}


class HotWaterDemand(BaseModel):
    """Domestic hot water and the optional PV device (heating rod / WW heat pump).

    The existing producer (pellets, wood chips, log wood, oil, gas, district
    heat or an electric boiler) only covers what the PV surplus cannot deliver.
    A heat pump that already supplies hot water is part of
    :class:`HeatPumpDemand`; then this block is informational only and must not
    count the heat twice.
    """

    model_config = ConfigDict(extra="forbid")

    # Existing producer.  ``none`` = no separate hot-water system / no data.
    source: HotWaterSource = "none"
    pellets_price_eur_t: float = Field(450.0, ge=50, le=2_000)
    woodchips_price_eur_srm: float = Field(35.0, ge=5, le=500)
    logwood_price_eur_rm: float = Field(110.0, ge=10, le=1_000)
    oil_price_eur_l: float = Field(1.10, ge=0.2, le=5.0)
    gas_price_eur_kwh: float = Field(0.11, ge=0.01, le=1.0)
    district_price_eur_kwh: float = Field(0.13, ge=0.01, le=1.0)
    electricity_price_ct_kwh: float | None = Field(default=None, ge=0, le=100)
    # Optional user heating value in the unit of the selected source:
    # pellets kWh/kg, wood chips kWh/srm, log wood kWh/rm, oil kWh/l.
    heating_value_override: float | None = Field(default=None, ge=0.5, le=5_000)
    # Summer part-load efficiency of the existing boiler (not the annual norm).
    # ``None`` uses the source-specific default (pellets 0.55, wood chips 0.50,
    # log wood 0.45, oil 0.65, gas 0.75).
    boiler_efficiency: float | None = Field(default=None, ge=0.2, le=1.0)

    # Fuel consumption from the delivery note.  ``annual_fuel_quantity`` is in
    # the unit of the selected source: tonnes for pellets, srm for wood chips,
    # rm for log wood, litres for oil and kWh for gas/district heat.  ``None``
    # (the default) keeps the previous estimate from persons and floor area.
    annual_fuel_quantity: float | None = Field(default=None, ge=0, le=100_000)
    summer_fuel_quantity: float | None = Field(
        default=None,
        ge=0,
        le=100_000,
        description="Fuel consumption May–September in the unit of the source",
    )
    heating_includes_hot_water: bool = Field(
        default=True,
        description="Does the boiler also provide domestic hot water?",
    )
    # Heizperiode als halbe Monate ('MM-01', 'MM-15', 'MM-31' = Monatsende),
    # z. B. von '09-15' bis '05-31'.  ``None`` = automatisch aus den
    # Temperaturen des Standorts.
    heating_season_from: str | None = Field(
        default=None, pattern=r"^(0[1-9]|1[0-2])-(01|15|31)$"
    )
    heating_season_to: str | None = Field(
        default=None, pattern=r"^(0[1-9]|1[0-2])-(01|15|31)$"
    )
    # Auf welchen Zeitraum bezieht sich ``summer_fuel_quantity``?
    summer_fuel_period: Literal["may_sep", "outside_heating"] = "may_sep"
    # Annual utilisation rate of the boiler (Jahresnutzungsgrad), not the
    # summer part-load efficiency.  ``None`` uses the source default:
    # pellets 0.85, wood chips 0.80, log wood 0.70, oil 0.85, gas 0.90.
    annual_efficiency: float | None = Field(default=None, ge=0.3, le=1.0)

    # Demand and thermal storage.
    demand_kwh_per_person_day: float = Field(2.0, ge=0.2, le=10.0)
    persons: int | None = Field(default=None, ge=1, le=12)
    storage_liters: float = Field(300.0, ge=0, le=2_000)
    usable_delta_t_k: float = Field(45.0, ge=10, le=70)
    storage_loss_kwh_day: float = Field(1.5, ge=0, le=10.0)

    # Type of thermal storage.  Old configurations do not contain the field and
    # therefore stay on the previous boiler behaviour.
    storage_kind: HotWaterStorageKind = Field(
        default="boiler",
        description=(
            "boiler = Warmwasserspeicher/Boiler (bisher), buffer = Pufferspeicher "
            "mit Frischwassermodul, combi = Kombispeicher/Hygienespeicher"
        ),
    )
    # Buffer parameters (ignored for ``storage_kind = boiler``).  The volume is
    # deliberately a separate field so that an old 300 l boiler does not turn
    # into a 300 l buffer when the user only switches the type.
    buffer_liters: float = Field(1_000.0, ge=50, le=5_000)
    # Fresh-water module needs about 55 °C at the top to deliver ~45 °C.
    buffer_min_temp_c: float = Field(55.0, ge=35, le=75)
    # Thermostat of the electric heating rod.
    buffer_max_temp_c: float = Field(85.0, ge=55, le=95)
    # Return temperature in heating operation (lower usable limit).
    buffer_return_temp_c: float = Field(35.0, ge=15, le=55)
    # Standby loss.  ``None`` = volume-based assumption 0.5 kWh/day per 100 l.
    buffer_loss_kwh_day: float | None = Field(default=None, ge=0, le=50)
    buffer_use_for_heating: bool = Field(
        default=True,
        description="PV-Überschuss über den Heizstab auch für die Heizung nutzen",
    )

    # PV device.  ``heating_rod``: COP 1; ``heat_pump``: electric power × COP.
    device: HotWaterDevice = "none"
    heating_rod_kw: float = Field(3.0, ge=0, le=15)
    heat_pump_cop: float = Field(3.0, ge=1.2, le=6.0)
    heat_pump_kw: float = Field(0.5, ge=0.1, le=5.0)
    priority: HotWaterPriority = "battery_first"
    investment_eur: float | None = Field(default=None, ge=0, le=50_000)

    # Optional thermal solar system (flat-plate collectors) for hot water.  The
    # collector field charges the *existing* hot-water tank, so no second tank
    # is simulated.  ``None`` for tilt/azimuth means "like the main roof",
    # with a documented south / 45° fallback when no roof is planned.
    solar_thermal_enabled: bool = False
    solar_thermal_area_m2: float = Field(6.0, ge=0, le=100)
    solar_thermal_tilt_deg: float | None = Field(default=None, ge=0, le=90)
    solar_thermal_azimuth_deg: float | None = Field(default=None, ge=0, le=360)

    @model_validator(mode="after")
    def _check_summer_quantity(self) -> "HotWaterDemand":
        if (
            self.annual_fuel_quantity is not None
            and self.summer_fuel_quantity is not None
            and self.summer_fuel_quantity > self.annual_fuel_quantity
        ):
            raise ValueError(
                "summer_fuel_quantity darf nicht größer als annual_fuel_quantity sein"
            )
        return self

    @model_validator(mode="after")
    def _check_heating_value(self) -> "HotWaterDemand":
        if self.heating_value_override is not None:
            limits = HEATING_VALUE_RANGES.get(self.source)
            if limits is not None:
                lower, upper = limits
                if not lower <= self.heating_value_override <= upper:
                    unit = {
                        "pellets": "kWh/kg",
                        "woodchips": "kWh/srm",
                        "logwood": "kWh/rm",
                        "oil": "kWh/l",
                    }[self.source]
                    raise ValueError(
                        f"heating_value_override für {self.source} muss zwischen "
                        f"{lower:g} und {upper:g} {unit} liegen"
                    )
        return self

    @model_validator(mode="after")
    def _check_buffer_temperatures(self) -> "HotWaterDemand":
        if self.storage_kind in ("buffer", "combi"):
            if not self.buffer_min_temp_c > self.buffer_return_temp_c:
                raise ValueError(
                    "buffer_min_temp_c muss größer als buffer_return_temp_c sein"
                )
            if not self.buffer_max_temp_c > self.buffer_min_temp_c:
                raise ValueError(
                    "buffer_max_temp_c muss größer als buffer_min_temp_c sein"
                )
        return self

    @property
    def buffer_mode(self) -> bool:
        """True when the storage is a heating-water buffer (not a boiler)."""

        return self.storage_kind in ("buffer", "combi")

    @property
    def effective_buffer_loss_kwh_day(self) -> float:
        """Standby loss of the buffer (volume-based assumption when not set)."""

        if self.buffer_loss_kwh_day is not None:
            return max(0.0, float(self.buffer_loss_kwh_day))
        # 0.5 kWh/day per 100 l at ~60 °C – a documented planning assumption.
        return max(0.0, 0.5 * float(self.buffer_liters) / 100.0)

    @property
    def active(self) -> bool:
        """True when a separate hot-water system should be simulated."""

        return (
            self.source not in ("none", "heat_pump")
            or self.device != "none"
            or self.solar_thermal_enabled
        )


class ExistingPv(BaseModel):
    """An existing PV system of the user (optional, old configs stay valid).

    The model only describes the plant and its tariff.  The hourly yield is
    calculated by the same PV simulation as a new plant, multiplied by the
    ageing factor ``(1 - degradation_pct / 100) ** age``.  A full-feed plant
    does **not** feed the household; its revenue is an income of the old plant
    and its electricity never counts as self-consumption.
    """

    model_config = ConfigDict(extra="forbid")

    present: bool = False
    # roof = Dachanlage (Weiterbetreiben/Erweitern/Erneuern), balcony =
    # Balkonkraftwerk: läuft einfach weiter und senkt den Strombezug (07.12.26).
    kind: ExistingPvKind = "roof"
    kwp: float = Field(0.0, ge=0.0, le=100.0)
    battery_kwh: float = Field(
        0.0, ge=0.0, le=30.0, description="Speicher des Balkonkraftwerks (kWh)"
    )
    ac_limit_kw: float | None = Field(
        default=None,
        ge=0.0,
        le=10.0,
        description="Ausgangsleistung des Balkonkraftwerks; leer = 0,8 kW",
    )
    install_year: int | None = Field(default=None, ge=1980, le=2100)
    azimuth: float = Field(180.0, ge=0.0, le=360.0)
    tilt: float = Field(30.0, ge=0.0, le=90.0)
    module_area_m2: float | None = Field(
        default=None,
        ge=0.0,
        le=1_000.0,
        description="Module area; empty = estimated from the old kWp",
    )
    operation: ExistingPvOperation = Field(
        "surplus",
        description="full_feed = Volleinspeisung, surplus = Überschusseinspeisung",
    )
    approved_feed_in_kw: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description=(
            "Vom Netzbetreiber genehmigte Einspeiseleistung in kW; leer = "
            "die installierte kWp der Altanlage werden als Annahme verwendet"
        ),
    )
    # Full-feed revenue may be entered per kWh or as a yearly amount.  The
    # frontend stores which unit the user chose, so a reload keeps the value.
    feed_in_revenue_ct_kwh: float | None = Field(default=None, ge=0.0, le=100.0)
    feed_in_revenue_eur_year: float | None = Field(default=None, ge=0.0, le=100_000.0)
    feed_in_revenue_unit: ExistingPvRevenueUnit = "ct_kwh"
    feed_in_until_year: int | None = Field(
        default=None,
        ge=1980,
        le=2100,
        description="Last year of the full-feed tariff; empty = unlimited",
    )
    inverter_year: int | None = Field(
        default=None,
        ge=1980,
        le=2100,
        description="Year of the current inverter; empty = install_year",
    )
    degradation_pct: float = Field(
        0.5,
        ge=0.0,
        le=5.0,
        description="Annual module degradation in percent (expert value)",
    )

    @model_validator(mode="after")
    def _fill_inverter_year(self) -> "ExistingPv":
        # The current inverter is normally the original one.  An explicit
        # replacement year can be entered by the user.
        if self.inverter_year is None:
            self.inverter_year = self.install_year
        if self.feed_in_until_year is not None and self.install_year is not None:
            if self.feed_in_until_year < self.install_year:
                raise ValueError(
                    "feed_in_until_year darf nicht vor dem Baujahr der Anlage liegen"
                )
        if (
            self.inverter_year is not None
            and self.install_year is not None
            and self.inverter_year < self.install_year
        ):
            raise ValueError(
                "inverter_year darf nicht vor dem Baujahr der Anlage liegen"
            )
        return self

    @property
    def active(self) -> bool:
        """True when a usable existing roof plant was entered."""

        return bool(
            self.present
            and self.kind == "roof"
            and self.kwp > 0
            and self.install_year is not None
        )

    @property
    def balcony_active(self) -> bool:
        """True when a balcony plant (Balkonkraftwerk) was entered."""

        return bool(self.present and self.kind == "balcony" and self.kwp > 0)


class OtherLoad(BaseModel):
    """Optional additional load with an annual energy and monthly shape."""

    model_config = ConfigDict(extra="forbid")

    kind: OtherLoadKind = "other"
    annual_kwh: float = Field(0, ge=0, le=20_000)
    monthly_share: list[float] | None = None

    @field_validator("monthly_share")
    @classmethod
    def _check_monthly_share(cls, value: list[float] | None) -> list[float] | None:
        if value is None:
            return None
        if len(value) != 12:
            raise ValueError("monthly_share muss genau 12 Werte enthalten")
        if any(not 0 <= float(item) <= 1 for item in value):
            raise ValueError("monthly_share-Werte müssen zwischen 0 und 1 liegen")
        total = sum(float(item) for item in value)
        if total > 0 and abs(total - 1.0) > 0.02:
            raise ValueError("monthly_share muss in Summe 1,0 ergeben")
        return [float(item) for item in value]


class PriceStrategy(BaseModel):
    """Annahmen für den preisoptimierten Batteriebetrieb (dynamischer Tarif).

    Die Werte sind Planungsannahmen und im Formular änderbar.  Der Verschleiß
    wird pro aus dem Netz geladener kWh angesetzt; der Roundtrip-Wirkungsgrad
    entscheidet, ob sich eine Preisdifferenz überhaupt lohnt.
    """

    model_config = ConfigDict(extra="forbid")

    battery_wear_ct_kwh: float = Field(
        default=3.0,
        ge=0.0,
        le=20.0,
        description="Akku-Verschleiß je aus dem Netz geladener kWh (ct/kWh, Annahme)",
    )
    roundtrip_efficiency: float = Field(
        default=0.90,
        ge=0.50,
        le=1.0,
        description="Wirkungsgrad hin und zurück (Standard 0,90)",
    )
    horizon_hours: int = Field(
        default=36,
        ge=12,
        le=48,
        description="Vorausschau für die Preisplanung in Stunden (24–36 h)",
    )
    charge_power_kw: float | None = Field(
        default=None,
        ge=0.0,
        le=30.0,
        description="Max. Netzladeleistung; leer = Ladeleistung des Akkus",
    )


class Tariff(BaseModel):
    """Retail and feed-in tariff; defaults are country-specific in the UI/API.

    ``type="fixed"`` ist der bisherige Festpreis.  ``type="dynamic"`` rechnet
    den Endpreis je Stunde aus dem Börsenpreis:

    ``(Börsenpreis + Aufschlag) × (1 + MwSt) + Netz/Abgaben``.

    Negative Börsenpreise sind erlaubt.  Die Einspeisung kann fest oder
    marktgekoppelt sein; bei ``market`` wird der Abschlag abgezogen und das
    Ergebnis optional bei 0 gedeckelt.
    """

    model_config = ConfigDict(extra="forbid")

    country: CountryCode = "AT"
    type: TariffType = "fixed"
    # Inselanlage: Preis des Ersatzstroms (Generator); 0 = kein Ersatzstrom-Preis.
    retail_ct_kwh: float = Field(28.0, ge=0, le=80)
    feed_in_ct_kwh: float = Field(8.0, ge=0, le=40)
    feed_in_type: FeedInType = "market"
    price_escalation_pct: float = Field(2.0, ge=-2, le=8)
    feed_in_escalation_pct: float = Field(0.0, ge=-2, le=4)
    fuel_price_escalation_pct: float = Field(2.0, ge=-2, le=10)
    vat_included: bool = True
    grid_fee_14a_eur_year: float = Field(0, ge=0, le=500)
    # Dynamischer Tarif (nur bei ``type="dynamic"`` wirksam).
    dynamic_markup_ct_kwh: float = Field(1.5, ge=0, le=20)
    dynamic_vat_pct: float = Field(20.0, ge=0, le=30)
    dynamic_grid_fees_ct_kwh: float = Field(12.0, ge=0, le=50)
    dynamic_base_fee_eur_month: float = Field(0.0, ge=0, le=100)
    feed_in_deduction_ct_kwh: float = Field(1.0, ge=0, le=20)
    feed_in_allow_negative: bool = False


class CostSettings(BaseModel):
    """Investitionskosten (06.12.26).

    ``installer``: Komplettpreis eines Installateurs (Standardwerte des Landes,
    Preis je kWp sinkt mit der Anlagengröße).  ``diy``: Eigenleistung – Material
    selbst gekauft, Elektriker nur für Anschluss, Zählerkasten und Anmeldung.
    ``None`` = Standardwert des Landes (AT inkl. 20 % USt, DE ohne USt).
    """

    model_config = ConfigDict(extra="forbid")

    mode: Literal["installer", "diy"] = "installer"
    installer_pv_eur_kwp: float | None = Field(default=None, ge=100, le=5_000)
    installer_battery_eur_kwh: float | None = Field(default=None, ge=20, le=3_000)
    installer_fixed_eur: float | None = Field(default=None, ge=0, le=50_000)
    diy_modules_eur_kwp: float | None = Field(default=None, ge=0, le=3_000)
    diy_inverter_eur_kwp: float | None = Field(default=None, ge=0, le=3_000)
    diy_mounting_eur_kwp: float | None = Field(default=None, ge=0, le=2_000)
    diy_battery_eur_kwh: float | None = Field(default=None, ge=0, le=3_000)
    diy_cabling_eur: float | None = Field(default=None, ge=0, le=20_000)
    diy_electrician_eur: float | None = Field(default=None, ge=0, le=50_000)


class PlanningGoal(BaseModel):
    """What the user wants to optimise, plus the backup requirement."""

    model_config = ConfigDict(extra="forbid")

    primary: PlanningGoalPrimary = "economics"
    budget_eur: float | None = Field(default=None, ge=0)
    max_battery_kwh: float | None = Field(default=None, ge=0, le=100)
    # Marktübliche Akkugrößen (06.12.26): Niedervolt in 15-kWh-Blöcken (10 kWh
    # als kleinste Größe), Hochvolt in 5-kWh-Modulen; ``auto`` = 5-kWh-Stufen.
    battery_system: Literal["auto", "low_voltage", "high_voltage"] = "auto"
    backup_whole_home: bool = True
    backup_hours: float = Field(12, ge=1, le=72)
    backup_critical_kw: float = Field(0.5, ge=0.1, le=10)


class EnergyDemand(BaseModel):
    """Complete planning demand.  All fields have defaults so old configs load."""

    model_config = ConfigDict(extra="forbid")

    country: CountryCode = "AT"
    household: HouseholdDemand = Field(default_factory=HouseholdDemand)
    ev: EvDemand = Field(default_factory=EvDemand)
    heat_pump: HeatPumpDemand = Field(default_factory=HeatPumpDemand)
    hot_water: HotWaterDemand = Field(default_factory=HotWaterDemand)
    existing_pv: ExistingPv = Field(default_factory=ExistingPv)
    other_loads: list[OtherLoad] = Field(default_factory=list)
    tariff: Tariff = Field(default_factory=Tariff)
    price_strategy: PriceStrategy = Field(default_factory=PriceStrategy)
    # 08.12.26: "off_grid" = Inselanlage ohne Netzanschluss. Keine Einspeisung
    # (Überschuss wird abgeregelt); was PV und Akku nicht decken, kommt vom
    # Generator / Ersatzstrom zum Preis tariff.retail_ct_kwh.
    grid_connection: Literal["grid", "off_grid"] = "grid"
    feed_in_limit_kw: float | None = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description=(
            "Optionale Einspeisebegrenzung in kW; leer = keine Begrenzung. "
            "Die Netzeinspeisung wird stündlich auf diesen Wert begrenzt."
        ),
    )
    goal: PlanningGoal = Field(default_factory=PlanningGoal)
    costs: CostSettings = Field(default_factory=CostSettings)
    assumptions: dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _sync_country(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        data = dict(value)
        tariff = data.get("tariff")
        country = data.get("country")
        if country is None and isinstance(tariff, dict):
            country = tariff.get("country")
        if country is not None:
            data["country"] = country
        if isinstance(tariff, dict) and country is not None:
            # Dynamische Tarifwerte sind länderspezifisch.  Alte Konfigurationen
            # ohne diese Felder bekommen die Werte ihres Landes, nicht die
            # Pydantic-Defaults (die AT entsprechen).
            from .planning_defaults import country_defaults

            values = country_defaults(str(country).upper())
            tariff = {
                "dynamic_markup_ct_kwh": values["dynamic_markup_ct_kwh"],
                "dynamic_vat_pct": values["dynamic_vat_pct"],
                "dynamic_grid_fees_ct_kwh": values["dynamic_grid_fees_ct_kwh"],
                "dynamic_base_fee_eur_month": values["dynamic_base_fee_eur_month"],
                "feed_in_deduction_ct_kwh": values["feed_in_deduction_ct_kwh"],
                **tariff,
                "country": country,
            }
            data["tariff"] = tariff
        # Fuel prices are country defaults.  Old configurations often do not
        # contain a price at all; fill the missing country values without
        # touching any price the user (or an older version) already stored.
        code = str(country or "AT").upper()
        hot_water = data.get("hot_water")
        if hot_water is None or isinstance(hot_water, dict):
            from .planning_defaults import country_defaults

            values = country_defaults(code)
            data["hot_water"] = {
                "pellets_price_eur_t": values["pellets_eur_t"],
                "woodchips_price_eur_srm": values["woodchips_eur_srm"],
                "logwood_price_eur_rm": values["logwood_eur_rm"],
                "oil_price_eur_l": values["oil_eur_l"],
                "gas_price_eur_kwh": values["gas_eur_kwh"],
                "district_price_eur_kwh": values["district_eur_kwh"],
                **(hot_water or {}),
            }
        return data

    @model_validator(mode="after")
    def _sync_tariff_country(self) -> "EnergyDemand":
        self.tariff.country = self.country
        return self

    @property
    def active_ev(self) -> bool:
        return self.ev.active

    @property
    def active_heat_pump(self) -> bool:
        return self.heat_pump.active


class BatteryConfig(BaseModel):
    """Planning battery data; never used by the forecast engine."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    capacity_kwh: float = Field(0, ge=0, le=100)
    usable_kwh: float | None = Field(default=None, ge=0, le=100)
    max_charge_kw: float = Field(5, ge=0, le=30)
    max_discharge_kw: float = Field(5, ge=0, le=30)
    efficiency_charge: float = Field(0.95, ge=0.8, le=1.0)
    efficiency_discharge: float = Field(0.95, ge=0.8, le=1.0)
    soc_min: float = Field(0.05, ge=0, le=0.2)
    soc_max: float = Field(0.95, ge=0.8, le=1.0)
    backup_reserve: float = Field(0.2, ge=0, le=0.5)
    backup_capable: bool = False
    standby_kw: float = Field(0.01, ge=0, le=0.2)
    c_rate: float = Field(0.5, ge=0.1, le=2.0)

    @model_validator(mode="after")
    def _check_soc(self) -> "BatteryConfig":
        if self.soc_max <= self.soc_min:
            raise ValueError("soc_max muss größer als soc_min sein")
        return self

    @property
    def usable_capacity_kwh(self) -> float:
        if self.usable_kwh is not None and self.usable_kwh > 0:
            return float(self.usable_kwh)
        return float(self.capacity_kwh) * max(0.0, float(self.soc_max) - float(self.soc_min))


class SizingTarget(BaseModel):
    """Planner target written by ``POST /api/site/sizing/apply``."""

    model_config = ConfigDict(extra="forbid")

    pv_kwp: float = Field(0, ge=0, le=100)
    battery_kwh: float = Field(0, ge=0, le=100)
    variant: str = "economics"
    source: str | None = Field(
        default=None,
        max_length=40,
        description="Woher das Ziel kommt, z. B. 'step1' oder 'step7'",
    )
    preferred_surface_ids: list[str] = Field(default_factory=list)
    max_kwp: float | None = Field(default=None, ge=0, le=100)
    created_at: datetime | None = None


class StringInput(BaseModel):
    """One physical connection (plug pair) of an MPPT with one string.

    ``modules == 0`` means the connection is free.  ``surface_id`` optionally
    links the string to a planner surface so that mixed orientations on one
    MPPT can be detected.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    module_type: "ModuleSpec"
    modules: int = Field(0, ge=0, le=200, description="Modules in series; 0 = free")
    surface_id: str | None = None
    surface_ids: list[str] = Field(
        default_factory=list,
        description=(
            "Planner surfaces in this series string; more than one is a series "
            "connection across faces (for orientation checks)."
        ),
    )

    @model_validator(mode="after")
    def _sync_surface_ids(self) -> "StringInput":
        if not self.surface_ids and self.surface_id:
            self.surface_ids = [str(self.surface_id)]
        return self


class Mppt(BaseModel):
    """One MPPT input / string group with its own orientation."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)

    tilt: float = Field(..., ge=0, le=90)
    azimuth: float = Field(..., ge=0, le=360)
    power_kwp: float = Field(..., gt=0)

    module_tech: ModuleTech = "perc"
    temp_coeff_pct: float | None = Field(
        default=None,
        ge=-1.0,
        le=0.0,
        description="Temperature coefficient in %/K; defaults per module_tech",
    )
    install_year: int | None = Field(default=None, ge=1980, le=2100)

    mounting: Mounting = "open"
    mount_height_m: float = Field(0.0, ge=0)
    tracking: Tracking = "fixed"
    dc_loss_pct: float = Field(1.5, ge=0, lt=100)
    gcr: float = Field(0.0, ge=0, le=1)

    obstacles: list[Obstacle] = Field(default_factory=list)
    shading_profile: ShadingProfile = Field(default_factory=ShadingProfile)
    snow: SnowConfig = Field(default_factory=SnowConfig)
    ha_power_entity: str | None = None
    ha_snow_entity: str | None = Field(
        default=None,
        description="Optional input_boolean; 'on' forces manual snow coverage 100 %",
    )
    victron_ref: VictronRef | None = Field(
        default=None,
        description="Optional measured power / tracker for this MPPT",
    )
    local_pv_inputs: list[int] = Field(
        default_factory=list,
        description="PV-Eingänge (1–4) des direkt gelesenen Wechselrichters, deren Leistung zu diesem MPPT gehört",
    )
    inputs: list[StringInput] = Field(
        default_factory=list,
        description="One entry per physical connection; empty = no wiring stored yet",
    )
    input_count: int | None = Field(
        default=None,
        ge=1,
        le=8,
        description="Number of connections; None = use inverter.inputs_per_mppt",
    )
    max_input_current_a: float | None = Field(
        default=None,
        gt=0,
        le=500,
        description="Overrides inverter.max_input_current_a for this MPPT",
    )
    max_short_circuit_current_a: float | None = Field(
        default=None,
        gt=0,
        le=500,
        description="Overrides inverter.max_short_circuit_current_a for this MPPT",
    )

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_strings(cls, value: Any) -> Any:
        """Convert the old ``strings`` block into per-connection inputs.

        Old configurations stored one symmetric layout
        (``module_type``/``modules_per_string``/``strings_parallel``).  It is
        expanded into that many parallel ``StringInput`` entries.  ``strings``
        is removed and is never written again.
        """

        if not isinstance(value, dict):
            return value
        data = dict(value)
        legacy = data.pop("strings", None)
        if not legacy or data.get("inputs"):
            return data
        if not isinstance(legacy, dict):
            return data
        module_type = legacy.get("module_type")
        try:
            modules = int(legacy.get("modules_per_string") or 0)
            parallel = int(legacy.get("strings_parallel") or 0)
        except (TypeError, ValueError):
            return data
        if not module_type or modules < 1 or parallel < 1:
            return data
        mppt_id = str(data.get("id") or "mppt")
        data["inputs"] = [
            {
                "id": f"{mppt_id}_in_{index + 1}",
                "module_type": module_type,
                "modules": modules,
                "surface_id": None,
            }
            for index in range(min(parallel, 100))
        ]
        return data

    @model_validator(mode="after")
    def _apply_default_temp_coeff(self) -> "Mppt":
        if self.temp_coeff_pct is None:
            self.temp_coeff_pct = MODULE_TEMP_COEFF_PCT[self.module_tech]
        seen: set[str] = set()
        for item in self.inputs:
            if item.id in seen:
                raise ValueError(f"duplicate string input id on MPPT {self.id!r}: {item.id!r}")
            seen.add(item.id)
        return self


class PlannerOwnBuilding(BaseModel):
    """The user's own house as selected on the OpenStreetMap map."""

    model_config = ConfigDict(extra="forbid")

    osm_id: str | None = None
    polygon: list[list[float]] | None = Field(
        default=None, description="[[lat, lon], ...] of the building footprint"
    )

    @field_validator("osm_id", mode="before")
    @classmethod
    def _coerce_osm_id(cls, value: Any) -> str | None:
        if value is None or value == "":
            return None
        return str(value)

    @field_validator("polygon")
    @classmethod
    def _check_polygon(cls, value: list[list[float]] | None) -> list[list[float]] | None:
        return _validate_polygon(value, "own_building.polygon", geodetic=True)


class PlannerRoof(BaseModel):
    """Roof shape parameters of the own house."""

    model_config = ConfigDict(extra="forbid")

    type: PlannerRoofType = "gable"
    ridge_azimuth: float = Field(
        90.0,
        ge=0,
        le=360,
        description="Direction of the ridge line (0=N, 90=E), not the slope normal",
    )
    pitch_deg: float = Field(35.0, ge=0, le=90)
    eave_height_m: float = Field(3.0, ge=0, le=50)
    ridge_offset_m: float = Field(
        0.0,
        ge=-50,
        le=50,
        description="Shift of the ridge from the middle of the house (m, across the ridge)",
    )
    hip_depth_start_m: float | None = Field(
        default=None,
        ge=0,
        le=50,
        description=(
            "Hip depth at the start of the ridge (direction ridge_azimuth+180°) "
            "in metres; None = automatic from equal pitch, 0 = gable"
        ),
    )
    hip_depth_end_m: float | None = Field(
        default=None,
        ge=0,
        le=50,
        description=(
            "Hip depth at the end of the ridge (direction ridge_azimuth) "
            "in metres; None = automatic from equal pitch, 0 = gable"
        ),
    )
    end_start: PlannerRoofEnd | None = Field(
        default=None,
        description=(
            "Ridge end in direction ridge_azimuth+180°: hip (sloped), "
            "gable (vertical wall) or joined (valley into another roof part); "
            "None = default from the roof type"
        ),
    )
    end_end: PlannerRoofEnd | None = Field(
        default=None,
        description=(
            "Ridge end in direction ridge_azimuth: hip, gable or joined; "
            "None = default from the roof type"
        ),
    )
    flat_mount: Literal["south", "eastwest"] = Field(
        "south", description="Flat roof only: south-facing racks or east-west double rows"
    )
    flat_azimuth: float | None = Field(
        default=None, ge=0, le=360,
        description="Flat roof only: facing of the racks (south) or of the east half (east-west); None = default",
    )
    flat_tilt_deg: float | None = Field(default=None, ge=0, le=60, description="Flat roof only: rack tilt; None = default")


class RoofObstacle(BaseModel):
    """A geometric obstacle on one roof surface (skylight, chimney, vent …).

    ``x_m``/``y_m`` are face coordinates: the distance from the left face edge
    along the eave and from the eave towards the ridge.  The rectangle is
    therefore parallel to the module grid, also on rotated roof faces.
    ``margin_m`` keeps a safety distance around it.  ``height_above_roof_m``
    is the vertical height of the obstacle above the roof surface (0/None =
    flush, no shadow).  The shadow itself is only evaluated in the planner
    frontend; it is not part of the forecast engine.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=120)
    kind: RoofObstacleKind = "other"
    label: str | None = Field(default=None, max_length=120)
    x_m: float = Field(..., ge=-10000, le=10000)
    y_m: float = Field(..., ge=-10000, le=10000)
    width_m: float = Field(..., gt=0, le=50)
    height_m: float = Field(..., gt=0, le=50)
    margin_m: float = Field(DEFAULT_OBSTACLE_MARGIN_M, ge=0, le=10)
    height_above_roof_m: float | None = Field(
        default=None,
        ge=0,
        le=10,
        description=(
            "Vertical height above the roof surface in metres; "
            "0/None = flush (no shadow)"
        ),
    )


class PlannerRoofPart(BaseModel):
    """One rectangular/simple part of a composed roof (L, T or U shape)."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=120)
    name: str = Field(..., min_length=1, max_length=120)
    polygon_local: list[list[float]] = Field(
        ..., description="Footprint of this roof part in local metres"
    )
    type: PlannerRoofType = "gable"
    ridge_azimuth: float = Field(90.0, ge=0, le=360)
    pitch_deg: float = Field(35.0, ge=0, le=90)
    eave_height_m: float = Field(3.0, ge=0, le=50)
    ridge_offset_m: float = Field(0.0, ge=-50, le=50)
    hip_depth_start_m: float | None = Field(default=None, ge=0, le=50)
    hip_depth_end_m: float | None = Field(default=None, ge=0, le=50)
    end_start: PlannerRoofEnd | None = None
    end_end: PlannerRoofEnd | None = None
    flat_mount: Literal["south", "eastwest"] = Field(
        "south", description="Flat roof only: south-facing racks or east-west double rows"
    )
    flat_azimuth: float | None = Field(
        default=None, ge=0, le=360,
        description="Flat roof only: facing of the racks (south) or of the east half (east-west); None = default",
    )
    flat_tilt_deg: float | None = Field(default=None, ge=0, le=60, description="Flat roof only: rack tilt; None = default")

    @field_validator("polygon_local")
    @classmethod
    def _check_polygon(cls, value: list[list[float]]) -> list[list[float]]:
        checked = _validate_polygon(value, "roof_part.polygon_local", geodetic=False)
        if checked is None:  # pragma: no cover - Field(...) is required
            raise ValueError("roof_part.polygon_local darf nicht leer sein")
        return checked


class ModuleSpec(BaseModel):
    """Electrical data sheet values of one PV module.

    All electrical fields are optional so that old planner module types stay
    valid.  ``None`` means "not known" and is reported as *not checked* by the
    string check instead of inventing a value.  The temperature coefficients
    and the maximum system voltage carry the documented defaults.
    """

    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    name: str | None = None
    wp: float = Field(..., gt=0, le=2000)
    width_m: float | None = Field(default=None, gt=0, le=10)
    height_m: float | None = Field(default=None, gt=0, le=10)
    voc_v: float | None = Field(default=None, gt=0, le=200)
    vmp_v: float | None = Field(default=None, gt=0, le=200)
    isc_a: float | None = Field(default=None, gt=0, le=100)
    imp_a: float | None = Field(default=None, gt=0, le=100)
    tc_voc_pct_per_k: float = Field(default=-0.28, ge=-2, le=1)
    tc_isc_pct_per_k: float = Field(default=0.05, ge=-2, le=2)
    tc_pmax_pct_per_k: float = Field(default=-0.35, ge=-2, le=1)
    tc_vmp_pct_per_k: float | None = Field(default=None, ge=-2, le=1)
    max_system_voltage_v: float = Field(default=1000.0, gt=0, le=2000)


class PlannerModuleType(ModuleSpec):
    """One solar module type used by the planner (geometry is mandatory)."""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    width_m: float = Field(..., gt=0, le=10)
    height_m: float = Field(..., gt=0, le=10)


class StringConfig(BaseModel):
    """How the modules of one MPPT are wired (optional, per MPPT)."""

    model_config = ConfigDict(extra="forbid")

    module_type: ModuleSpec
    modules_per_string: int = Field(..., ge=1, le=200)
    strings_parallel: int = Field(..., ge=1, le=100)

    @property
    def total_modules(self) -> int:
        return self.modules_per_string * self.strings_parallel

    @property
    def kwp(self) -> float:
        return self.total_modules * float(self.module_type.wp) / 1000.0


class PlannerFreeModule(BaseModel):
    """A single module placed freely on a surface (drag & drop).

    ``x_m``/``y_m`` is the lower-left corner in face coordinates: the distance
    from the left face edge along the eave and from the eave towards the ridge
    (parallel to the module grid, also on rotated roof faces).  The module type
    comes from the surface; ``orientation`` only rotates the module on the
    surface.  Validity (inside the polygon, no overlaps) is derived in
    ``planner_geometry`` and deliberately not stored.
    """

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=120)
    x_m: float = Field(..., ge=-200, le=200)
    y_m: float = Field(..., ge=-200, le=200)
    orientation: PlannerOrientation = "portrait"


class PlannerStringAssignment(BaseModel):
    """A saved module-to-string assignment on one planner surface.

    ``modules`` contains the module keys used by the shadow report: a grid
    cell is ``cell:<row>:<col>``, a freely placed module is ``free:<id>``.
    ``mppt_id``/``input_index`` optionally remember which physical connection
    the string belongs to.  Old configurations without this field stay valid.
    """

    model_config = ConfigDict(extra="forbid")

    modules: list[str] = Field(
        default_factory=list,
        max_length=400,
        description="Module keys (cell:<row>:<col> or free:<id>) in this string",
    )
    mppt_id: str | None = Field(
        default=None, description="MPPT the string is connected to (optional)"
    )
    input_index: int | None = Field(
        default=None, ge=1, le=8, description="Connection number on the MPPT (optional)"
    )

    @field_validator("modules")
    @classmethod
    def _check_modules(cls, value: list[str]) -> list[str]:
        result: list[str] = []
        seen: set[str] = set()
        for raw in value:
            text = str(raw).strip()
            if not text:
                continue
            if len(text) > 120:
                raise ValueError("Modul-Schlüssel darf höchstens 120 Zeichen haben")
            if text in seen:
                continue
            seen.add(text)
            result.append(text)
        return result


class PlannerSurface(BaseModel):
    """A roof, wall or ground surface with a module grid."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    kind: PlannerSurfaceKind = "roof"
    azimuth: float = Field(180.0, ge=0, le=360)
    tilt: float = Field(35.0, ge=0, le=90)
    polygon_local: list[list[float]] | None = Field(
        default=None, description="[[x, y], ...] in metres in the surface coordinate system"
    )
    module_type_id: str | None = None
    rows: int = Field(0, ge=0, le=200)
    cols: int = Field(0, ge=0, le=200)
    orientation: PlannerOrientation = "portrait"
    mppt_id: str | None = None
    string_count: int | None = Field(
        default=None,
        ge=1,
        le=20,
        description="Number of strings the user wants on this surface (None = automatic)",
    )
    string_modules: list[PlannerStringAssignment] = Field(
        default_factory=list,
        max_length=20,
        description=(
            "Optional saved module-to-string assignment. Empty = automatic "
            "row-wise split in stringShadow.js."
        ),
    )

    # Grid placement inside the polygon.  Defaults reproduce the previous
    # centred grid; the offset moves it by up to ±50 cm.
    grid_offset_x_m: float = Field(0.0, ge=-50, le=50)
    grid_offset_y_m: float = Field(0.0, ge=-50, le=50)
    edge_margin_m: float = Field(DEFAULT_EDGE_MARGIN_M, ge=0, le=10)
    mount: Literal["south", "eastwest"] | None = Field(
        default=None, description="Flat roof rack type of this surface (None = not a rack)"
    )
    rack_limit_angle_deg: float | None = Field(
        default=None, ge=5, le=60,
        description="Rack row spacing: sun elevation up to which the next row stays unshaded",
    )
    rack_aisle_m: float | None = Field(default=None, ge=0, le=5, description="East-west: aisle between double rows")
    excluded_cells: list[tuple[int, int]] = Field(
        default_factory=list,
        description="Cells the user removed intentionally, as [row, col]",
    )
    roof_obstacles: list[RoofObstacle] = Field(default_factory=list)
    free_modules: list[PlannerFreeModule] = Field(
        default_factory=list,
        max_length=400,
        description="Single modules moved or added by hand (drag & drop)",
    )

    @field_validator("polygon_local")
    @classmethod
    def _check_polygon(cls, value: list[list[float]] | None) -> list[list[float]] | None:
        return _validate_polygon(value, "surface.polygon_local", geodetic=False)

    @field_validator("string_modules", mode="before")
    @classmethod
    def _check_string_modules(cls, value: Any) -> list[Any]:
        if value is None:
            return []
        if not isinstance(value, (list, tuple)):
            raise ValueError("string_modules muss eine Liste sein")
        result: list[Any] = []
        for index, entry in enumerate(value):
            if isinstance(entry, (list, tuple)):
                result.append({"modules": list(entry)})
            elif isinstance(entry, dict):
                item = dict(entry)
                if "modules" not in item and "module_keys" in item:
                    item["modules"] = item["module_keys"]
                result.append(item)
            else:
                raise ValueError(
                    f"string_modules[{index}] muss ein Objekt oder eine Liste sein"
                )
        return result

    @field_validator("excluded_cells", mode="before")
    @classmethod
    def _check_excluded_cells(cls, value: Any) -> list[tuple[int, int]]:
        if value is None:
            return []
        if not isinstance(value, (list, tuple)):
            raise ValueError("excluded_cells muss eine Liste von [row, col] sein")
        result: list[tuple[int, int]] = []
        for index, entry in enumerate(value):
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise ValueError(
                    f"excluded_cells[{index}] muss aus [row, col] bestehen"
                )
            try:
                row = int(entry[0])
                col = int(entry[1])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"excluded_cells[{index}] enthält keine ganzen Zahlen"
                ) from exc
            if row < 0 or col < 0:
                raise ValueError(
                    f"excluded_cells[{index}] darf keine negativen Werte enthalten"
                )
            result.append((row, col))
        return result

    @model_validator(mode="after")
    def _prune_excluded_cells(self) -> "PlannerSurface":
        seen: set[tuple[int, int]] = set()
        pruned: list[tuple[int, int]] = []
        for row, col in self.excluded_cells:
            if row < self.rows and col < self.cols and (row, col) not in seen:
                seen.add((row, col))
                pruned.append((row, col))
        self.excluded_cells = pruned
        obstacle_ids = [obstacle.id for obstacle in self.roof_obstacles]
        if len(set(obstacle_ids)) != len(obstacle_ids):
            raise ValueError(
                f"duplicate roof obstacle id on planner surface {self.id!r}"
            )
        free_ids = [module.id for module in self.free_modules]
        if len(set(free_ids)) != len(free_ids):
            raise ValueError(
                f"duplicate free module id on planner surface {self.id!r}"
            )
        # A module may appear in at most one saved string.  Stale keys are
        # kept (the grid may have changed) but duplicates are removed so a
        # later re-save cannot double-count modules.
        seen_modules: set[str] = set()
        cleaned_strings: list[PlannerStringAssignment] = []
        for entry in self.string_modules:
            unique = [key for key in entry.modules if key not in seen_modules]
            for key in unique:
                seen_modules.add(key)
            if unique:
                entry.modules = unique
                cleaned_strings.append(entry)
        self.string_modules = cleaned_strings
        return self


class PlannerNeighbor(BaseModel):
    """A building/tree selected from OpenStreetMap for shading calculation.

    The geometry fields (``kind``, ``polygon``, ``lat``/``lon``) go beyond the
    minimal documented neighbour entry.  They are optional and let the
    obstacle endpoint work from the saved planner state without contacting
    OpenStreetMap again.
    """

    model_config = ConfigDict(extra="forbid")

    osm_id: str | None = None
    height_m: float | None = Field(default=None, ge=0, le=300)
    roof_height_m: float | None = Field(default=None, ge=0, le=100)
    obstacle_target: str = Field(
        "global", description="'global' or an MPPT id"
    )
    kind: PlannerNeighborKind = "building"
    polygon: list[list[float]] | None = Field(
        default=None, description="[[lat, lon], ...] for buildings/woods"
    )
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    name: str | None = None

    @field_validator("osm_id", mode="before")
    @classmethod
    def _coerce_osm_id(cls, value: Any) -> str | None:
        if value is None or value == "":
            return None
        return str(value)

    @field_validator("polygon")
    @classmethod
    def _check_polygon(cls, value: list[list[float]] | None) -> list[list[float]] | None:
        return _validate_polygon(value, "neighbor.polygon", geodetic=True)


COMPASS_SECTORS_8 = [
    "Nord",
    "Nordost",
    "Ost",
    "Südost",
    "Süd",
    "Südwest",
    "West",
    "Nordwest",
]
_AUTO_NAME_PATTERN = re.compile(
    r"^(Dach|Wand|Freifläche) (Nord|Nordost|Ost|Südost|Süd|Südwest|West|Nordwest)"
    r"( \(\d+°\))?( \d+)?$"
)
_LEGACY_AUTO_NAME_PATTERN = re.compile(
    r"^(Dachfläche|Walmfläche|Pultfläche|Aufständerung|Fläche)( \d+)?$"
)


def compass_sector(azimuth: float) -> str:
    """Return the 8-sector compass name for an azimuth (0=N, 90=E)."""

    index = int(((float(azimuth) % 360.0) + 22.5) // 45.0) % 8
    return COMPASS_SECTORS_8[index]


def surface_prefix(kind: str) -> str:
    if kind == "wall":
        return "Wand"
    if kind == "ground":
        return "Freifläche"
    return "Dach"


def is_auto_surface_name(name: str | None) -> bool:
    """True for names the planner generated (safe to replace on rebuild)."""

    text = str(name or "").strip()
    if not text:
        return True
    return bool(_AUTO_NAME_PATTERN.match(text) or _LEGACY_AUTO_NAME_PATTERN.match(text))


def auto_surface_name(
    azimuth: float, kind: str = "roof", taken: set[str] | None = None
) -> str:
    """Unique orientation-based name such as ``Dach Ost (112°)``."""

    base = f"{surface_prefix(kind)} {compass_sector(azimuth)} ({round(float(azimuth))}°)"
    used = taken if taken is not None else set()
    name = base
    counter = 2
    while name in used:
        name = f"{base} {counter}"
        counter += 1
    return name


def assign_auto_surface_names(surfaces: list["PlannerSurface"]) -> None:
    """Give auto-generated surfaces unique names; keep manual names untouched."""

    taken = {
        surface.name
        for surface in surfaces
        if surface.name and not is_auto_surface_name(surface.name)
    }
    for surface in surfaces:
        if is_auto_surface_name(surface.name):
            name = auto_surface_name(surface.azimuth, surface.kind, taken)
            surface.name = name
            taken.add(name)


class PlannerConfig(BaseModel):
    """Everything the site planner stores inside ``Site.planner``."""

    model_config = ConfigDict(extra="forbid")

    own_building: PlannerOwnBuilding = Field(default_factory=PlannerOwnBuilding)
    roof: PlannerRoof = Field(default_factory=PlannerRoof)
    roof_parts: list[PlannerRoofPart] = Field(
        default_factory=list,
        description="Composed roof parts; empty = one roof for the whole house",
    )
    surfaces: list[PlannerSurface] = Field(default_factory=list)
    module_types: list[PlannerModuleType] = Field(default_factory=list)
    neighbors: list[PlannerNeighbor] = Field(default_factory=list)

    # New planner selections.  All optional so old configurations keep loading.
    module_type_id: str | None = Field(
        default=None, description="Module type selected in planner step 3"
    )
    design_max_voltage_v: float | None = Field(
        default=None,
        gt=0,
        le=2000,
        description="DC voltage limit used when no inverter limit is known",
    )
    inverter_id: str | None = Field(
        default=None, description="Existing inverter selected in the planner"
    )
    inverter_template_id: str | None = Field(
        default=None, description="Inverter template selected in the planner"
    )
    sizing_target: SizingTarget | None = Field(
        default=None,
        description="Target from the sizing result; optional and backwards compatible",
    )

    @model_validator(mode="after")
    def _check_ids(self) -> "PlannerConfig":
        surface_ids: set[str] = set()
        for surface in self.surfaces:
            if surface.id in surface_ids:
                raise ValueError(f"duplicate planner surface id: {surface.id!r}")
            surface_ids.add(surface.id)
        module_ids: set[str] = set()
        for module_type in self.module_types:
            if module_type.id in module_ids:
                raise ValueError(f"duplicate module type id: {module_type.id!r}")
            module_ids.add(module_type.id)
        part_ids: set[str] = set()
        for part in self.roof_parts:
            if part.id in part_ids:
                raise ValueError(f"duplicate roof part id: {part.id!r}")
            part_ids.add(part.id)
        if self.module_type_id is not None and self.module_type_id not in module_ids:
            self.module_type_id = None
        assign_auto_surface_names(self.surfaces)
        return self


class Inverter(BaseModel):
    """One inverter with one or more MPPT inputs."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)

    ac_power_kw: float = Field(..., gt=0)
    clip_max_pct: float = Field(100.0, gt=0, le=200)
    standby_min_pct: float = Field(0.1, ge=0, le=100)
    ac_loss_pct: float = Field(2.5, ge=0, lt=100)
    manual_factor: float = Field(1.0, ge=0, le=10)

    # Optional data-sheet limits for the string check.  ``None``/empty means
    # "do not check this point"; old configurations stay valid.
    max_dc_voltage_v: float | None = Field(default=None, gt=0, le=2000)
    mppt_min_v: float | None = Field(default=None, gt=0, le=2000)
    mppt_max_v: float | None = Field(default=None, gt=0, le=2000)
    start_voltage_v: float | None = Field(default=None, gt=0, le=2000)
    max_input_current_a: float | None = Field(
        default=None, gt=0, le=500, description="Maximum input current per MPPT"
    )
    max_short_circuit_current_a: float | None = Field(
        default=None, gt=0, le=500, description="Maximum short-circuit current per MPPT"
    )
    inputs_per_mppt: int = Field(
        2,
        ge=1,
        le=8,
        description="Default number of DC connections per MPPT",
    )
    template_id: str | None = Field(
        default=None,
        description="Inverter template the data-sheet values were taken from",
    )

    ha_energy_today_entity: str | None = None
    ha_power_entity: str | None = None
    victron_ref: VictronRef | None = Field(
        default=None,
        description="Optional Victron device used for this inverter's actual values",
    )
    local_source: LocalInverterSource | None = Field(
        default=None,
        description="Optional direkt im Heimnetz gelesener Wechselrichter (ohne Home Assistant)",
    )

    # A planning site may start with a placeholder inverter and no MPPT yet.
    # The planner creates the first MPPT from a surface (see
    # ``POST /api/site/planner/mppt``).
    mppts: list[Mppt] = Field(default_factory=list)

    @property
    def total_kwp(self) -> float:
        return sum(mppt.power_kwp for mppt in self.mppts)


class ChargePlanConfig(BaseModel):
    """Täglicher Ladeplan im Prognosebetrieb (dynamischer Tarif, Teil 2).

    Der Plan steuert **nichts** selbst.  Er beschreibt nur, was für den
    konfigurierten Tarif, den Akku und das E-Auto wirtschaftlich sinnvoll wäre.
    Die eigentliche Ausführung bleibt eine Automation des Nutzers.
    """

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    battery_soc_entity: str | None = Field(
        default=None,
        max_length=255,
        description="Optionaler HA-Sensor mit dem aktuellen Akku-SOC in Prozent",
    )
    household_power_entity: str | None = Field(
        default=None,
        max_length=255,
        description=(
            "Optionaler HA-Sensor für den Hausverbrauch (Leistung in W/kW "
            "oder Energiezähler in Wh/kWh); ohne Sensor gilt das Standardprofil "
            "aus dem Jahresverbrauch"
        ),
    )
    ev_enabled: bool = False
    ev_energy_kwh: float = Field(
        default=30.0,
        ge=0.0,
        le=200.0,
        description="Energiebedarf je Ladung, wenn kein Auto-SOC-Sensor vorliegt",
    )
    ev_arrival: str = Field(default="18:00", description="Typische Ankunft (HH:MM)")
    ev_departure: str = Field(default="07:00", description="Typische Abfahrt (HH:MM)")
    ev_soc_entity: str | None = Field(
        default=None,
        max_length=255,
        description="Optionaler HA-Sensor mit dem Auto-SOC in Prozent",
    )
    ev_battery_kwh: float = Field(
        default=60.0,
        ge=0.0,
        le=200.0,
        description="Akkugröße des E-Autos in kWh (für den SOC-Sensor)",
    )
    ev_target_soc: float = Field(
        default=80.0,
        ge=0.0,
        le=100.0,
        description="Ziel-SOC des E-Autos in Prozent",
    )
    ev_mode: ChargePlanEvMode = "pv_first_cheap"

    @field_validator("ev_arrival", "ev_departure")
    @classmethod
    def _check_clock(cls, value: str, info) -> str:
        return _check_time(value, info.field_name)


class Site(BaseModel):
    """Complete site configuration."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)

    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)
    elevation: float = Field(0.0, ge=-500, le=9000)
    timezone: str = "Europe/Vienna"
    design_min_temp_c: float = Field(
        default=-20.0,
        ge=-60,
        le=30,
        description="Cold design ambient temperature for the string voltage check",
    )
    cold_sunny_cell_temp_c: float = Field(
        default=0.0,
        ge=-40,
        le=60,
        description=(
            "Realistic cell temperature on a cold but sunny day. Modules warm up "
            "15–30 K above the air temperature in the sun. Used for the upper MPP "
            "voltage limit; the Voc limit keeps using design_min_temp_c."
        ),
    )
    design_max_cell_temp_c: float = Field(
        default=70.0,
        ge=0,
        le=120,
        description="Hot design cell temperature for the MPP voltage check",
    )

    horizon: list[float] = Field(
        default_factory=lambda: [0.0] * HORIZON_POINTS,
        description="72 horizon elevations in degrees, 5-degree steps",
    )
    obstacles: list[Obstacle] = Field(default_factory=list)
    model: ModelConfig = Field(default_factory=ModelConfig)
    inverters: list[Inverter] = Field(..., min_length=1)
    planner: PlannerConfig = Field(default_factory=PlannerConfig)
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    station: StationConfig = Field(default_factory=StationConfig)

    # Planning demand and battery are optional.  Missing values mean "old
    # configuration" and the forecast engine ignores them completely.
    energy: EnergyDemand | None = None
    battery: BatteryConfig | None = None
    charge_plan: ChargePlanConfig = Field(default_factory=ChargePlanConfig)

    compare_sources: list[CompareSource] = Field(default_factory=list)
    ha_publish: bool = False
    eos: EosExportConfig = Field(default_factory=EosExportConfig)

    # Bookkeeping fields used by the frontend.
    status: str = "active"
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @field_validator("horizon")
    @classmethod
    def _check_horizon(cls, value: list[float]) -> list[float]:
        if len(value) != HORIZON_POINTS:
            raise ValueError(f"horizon must contain exactly {HORIZON_POINTS} values, got {len(value)}")
        for elevation in value:
            if not 0 <= elevation <= 90:
                raise ValueError("horizon elevations must be between 0 and 90 degrees")
        return value

    @field_validator("planner", mode="before")
    @classmethod
    def _empty_planner_is_default(cls, value: Any) -> Any:
        return {} if value is None else value

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone: {value!r}") from exc
        return value

    @model_validator(mode="after")
    def _check_ids_and_shapes(self) -> "Site":
        inverter_ids: set[str] = set()
        mppt_ids: set[str] = set()
        for inverter in self.inverters:
            if inverter.id in inverter_ids:
                raise ValueError(f"duplicate inverter id: {inverter.id!r}")
            inverter_ids.add(inverter.id)
            for mppt in inverter.mppts:
                if mppt.id in mppt_ids:
                    raise ValueError(f"duplicate MPPT id: {mppt.id!r}")
                mppt_ids.add(mppt.id)

        module_type_ids = {module.id for module in self.planner.module_types}
        if (
            self.planner.inverter_id is not None
            and self.planner.inverter_id not in inverter_ids
        ):
            # The selected inverter may have been deleted after planning.
            self.planner.inverter_id = None
        for surface in self.planner.surfaces:
            if surface.mppt_id is not None and surface.mppt_id not in mppt_ids:
                raise ValueError(
                    f"planner surface {surface.id!r} references unknown MPPT "
                    f"{surface.mppt_id!r}"
                )
            if (
                surface.module_type_id is not None
                and surface.module_type_id not in module_type_ids
            ):
                raise ValueError(
                    f"planner surface {surface.id!r} references unknown module type "
                    f"{surface.module_type_id!r}"
                )
        for neighbor in self.planner.neighbors:
            target = neighbor.obstacle_target
            if target != "global" and target not in mppt_ids:
                raise ValueError(
                    f"planner neighbor {neighbor.osm_id!r} references unknown MPPT "
                    f"{target!r}"
                )
        return self

    @property
    def total_kwp(self) -> float:
        return sum(inverter.total_kwp for inverter in self.inverters)

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


# ----------------------------------------------------------------------
# planner helpers
# ----------------------------------------------------------------------
def planner_surface_kwp(
    surface: PlannerSurface,
    module_types: list[PlannerModuleType],
    roof_parts: list[PlannerRoofPart] | None = None,
) -> float:
    """Installed DC power of one planner surface in kWp.

    Only modules that actually fit are counted: cells outside the surface
    polygon, cells excluded by the user, cells blocked by a roof obstacle and
    cells inside another roof part are left out.  Valid free-standing modules
    (``free_modules``) are added.  This mirrors the frontend ``moduleGrid``
    logic (shared test cases in
    ``frontend/tests/fixtures/plannerGridCases.json``).
    """

    return _surface_kwp_geometry(surface, module_types, roof_parts)


def _mppt_lookup(site: Site) -> dict[str, tuple[Inverter, Mppt]]:
    return {
        mppt.id: (inverter, mppt)
        for inverter in site.inverters
        for mppt in inverter.mppts
    }


def planner_apply_preview(
    site: Site,
    string_layouts: dict[str, dict[str, Any]] | None = None,
    inputs_by_mppt: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Describe what ``POST /api/site/planner/apply`` would change.

    The planner never changes an MPPT automatically: this preview is returned
    first and only a confirmed apply writes the values.  If several surfaces
    of one MPPT have different orientations, the kWp is still summed but the
    orientation is left untouched and a warning is emitted.

    ``string_layouts`` optionally overrides the suggested wiring per MPPT
    (``{mppt_id: {"modules_per_string": int, "strings_parallel": int}}``).
    ``inputs_by_mppt`` is the newer, per-connection form used by the planner:
    ``{mppt_id: [{id, module_type, modules, surface_id}, ...]}``.  It wins over
    ``string_layouts`` and writes the real ``inputs`` list on apply.
    """

    module_types = site.planner.module_types
    roof_parts = site.planner.roof_parts
    strings_by_mppt = string_layouts or {}
    planned_by_mppt = inputs_by_mppt or {}
    surfaces_by_mppt: dict[str, list[dict[str, Any]]] = {}
    surface_infos: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    for surface in site.planner.surfaces:
        kwp = planner_surface_kwp(surface, module_types, roof_parts)
        module_type = next(
            (item for item in module_types if item.id == surface.module_type_id),
            None,
        )
        module_count = (
            _surface_modules_geometry(surface, module_type, roof_parts)
            if module_type is not None
            else 0
        )
        if surface.module_type_id is None:
            warnings.append(
                f"Fläche „{surface.name}“ hat keinen Modultyp – sie zählt mit 0 kWp."
            )
        elif kwp <= 0 and surface.rows * surface.cols > 0:
            warnings.append(
                f"Fläche „{surface.name}“ verweist auf einen unbekannten Modultyp."
            )
        info = {
            "id": surface.id,
            "name": surface.name,
            "kind": surface.kind,
            "kwp": kwp,
            "azimuth": surface.azimuth,
            "tilt": surface.tilt,
            "rows": surface.rows,
            "cols": surface.cols,
            "module_type_id": surface.module_type_id,
            "module_count": module_count if surface.module_type_id else 0,
        }
        surface_infos[surface.id] = info
        if surface.mppt_id:
            surfaces_by_mppt.setdefault(surface.mppt_id, []).append(info)

    # A planner wiring may target an MPPT whose surfaces no longer carry an
    # ``mppt_id`` (the new per-string assignment does not need that field).
    # Create the row from the surface referenced by the planned inputs.
    for mppt_id, planned in planned_by_mppt.items():
        if surfaces_by_mppt.get(mppt_id):
            continue
        linked_ids: list[str] = []
        for item in planned or []:
            surface_id = item.get("surface_id") if isinstance(item, dict) else None
            if surface_id and surface_id in surface_infos and surface_id not in linked_ids:
                linked_ids.append(str(surface_id))
        surfaces_by_mppt[mppt_id] = [surface_infos[sid] for sid in linked_ids]

    lookup = _mppt_lookup(site)
    rows: list[dict[str, Any]] = []
    for mppt_id, assigned in surfaces_by_mppt.items():
        entry = lookup.get(mppt_id)
        if entry is None:
            warnings.append(f"Unbekannter MPPT in den Planer-Flächen: {mppt_id}")
            continue
        inverter, mppt = entry
        total_kwp = round(sum(float(item["kwp"]) for item in assigned), 3)
        orientation_keys = {
            (round(float(item["azimuth"]), 1) % 360, round(float(item["tilt"]), 1))
            for item in assigned
        }
        uniform = len(orientation_keys) <= 1
        after_azimuth: float | None = None
        after_tilt: float | None = None
        if uniform and total_kwp > 0:
            # kWp-weighted mean; with a uniform orientation all weights are
            # equal in effect, but this also documents the intended rule.
            weight = sum(float(item["kwp"]) for item in assigned) or 1.0
            after_azimuth = round(
                sum(float(item["kwp"]) * float(item["azimuth"]) for item in assigned)
                / weight,
                2,
            ) % 360
            after_tilt = round(
                sum(float(item["kwp"]) * float(item["tilt"]) for item in assigned)
                / weight,
                2,
            )
        elif not uniform:
            warnings.append(
                f"MPPT „{mppt.name}“ hat Flächen mit unterschiedlicher Ausrichtung "
                "– die Ausrichtung bleibt unverändert."
            )
        if total_kwp <= 0 and not planned_by_mppt.get(mppt.id):
            warnings.append(
                f"MPPT „{mppt.name}“ hat keine Module (Reihen × Spalten = 0) "
                "– die Leistung bleibt unverändert."
            )

        # --- suggested / overridden string layout -----------------------
        module_counts: dict[str, int] = {}
        for item in assigned:
            module_id = item.get("module_type_id")
            if module_id:
                module_counts[module_id] = (
                    module_counts.get(module_id, 0)
                    + int(item.get("module_count") or 0)
                )
        module_type: PlannerModuleType | None = None
        total_modules = sum(module_counts.values())
        if module_counts:
            dominant_id = max(module_counts, key=module_counts.get)
            module_type = next(
                (item for item in module_types if item.id == dominant_id), None
            )
            if len(module_counts) > 1:
                warnings.append(
                    f"MPPT „{mppt.name}“ hat Flächen mit unterschiedlichen "
                    "Modultypen – für die Verschaltung wird "
                    f"„{module_type.name if module_type else dominant_id}“ verwendet."
                )
        strings_info: dict[str, Any] | None = None
        planned_inputs: list[StringInput] | None = None
        raw_inputs = planned_by_mppt.get(mppt.id)
        if raw_inputs is not None:
            # The planner sent the exact per-connection wiring.
            try:
                planned_inputs = [
                    StringInput.model_validate(item) for item in raw_inputs
                ]
            except Exception as exc:  # noqa: BLE001 - reported as warning
                warnings.append(
                    f"MPPT „{mppt.name}“: Die geplante Verschaltung ist ungültig "
                    f"({exc})."
                )
                planned_inputs = None
            if planned_inputs is not None:
                occupied = [item for item in planned_inputs if item.modules > 0]
                planned_modules = sum(int(item.modules) for item in occupied)
                planned_kwp = round(
                    sum(
                        float(item.modules) * float(item.module_type.wp) / 1000.0
                        for item in occupied
                    ),
                    3,
                )
                max_series = max((int(item.modules) for item in occupied), default=0)
                voc_values = [
                    value
                    for value in (
                        voc_cold_voltage(
                            item.module_type, item.modules, site.design_min_temp_c
                        )
                        for item in occupied
                    )
                    if value is not None
                ]
                first_module = occupied[0].module_type if occupied else module_type
                strings_info = {
                    "module_type": (
                        first_module.model_dump(mode="json") if first_module else None
                    ),
                    "modules_per_string": max_series,
                    "strings_parallel": len(occupied),
                    "total_modules": planned_modules,
                    "kwp": planned_kwp,
                    "voc_cold_v": round(max(voc_values), 2) if voc_values else None,
                    "source": "manual",
                    "distribution": [int(item.modules) for item in occupied],
                    "inputs": [item.model_dump(mode="json") for item in planned_inputs],
                }
                if planned_modules != total_modules and total_modules > 0:
                    warnings.append(
                        f"MPPT „{mppt.name}“: Die geplante Verschaltung hat "
                        f"{planned_modules} Module, auf den Flächen liegen "
                        f"{total_modules}."
                    )
        if strings_info is None and module_type is not None and total_modules > 0:
            override = strings_by_mppt.get(mppt.id) or {}
            try:
                override_series = int(override.get("modules_per_string") or 0)
                override_parallel = int(override.get("strings_parallel") or 0)
            except (TypeError, ValueError):
                override_series = override_parallel = 0
            voltage_limit = inverter.max_dc_voltage_v or site.planner.design_max_voltage_v
            input_count = mppt.input_count or inverter.inputs_per_mppt
            suggestion = suggest_layout(
                total_modules,
                module_type,
                {
                    "max_voltage_v": voltage_limit,
                    "max_input_current_a": (
                        mppt.max_input_current_a
                        if mppt.max_input_current_a is not None
                        else inverter.max_input_current_a
                    ),
                    "max_short_circuit_current_a": (
                        mppt.max_short_circuit_current_a
                        if mppt.max_short_circuit_current_a is not None
                        else inverter.max_short_circuit_current_a
                    ),
                    "design_min_temp_c": site.design_min_temp_c,
                    "design_max_cell_temp_c": site.design_max_cell_temp_c,
                },
                input_count,
            )
            if override_series > 0 and override_parallel > 0:
                modules_per_string = override_series
                strings_parallel = override_parallel
                distribution = [modules_per_string] * strings_parallel
                source = "manual"
            elif suggestion is not None and suggestion.get("modules_per_string"):
                modules_per_string = int(suggestion["modules_per_string"])
                strings_parallel = int(suggestion["strings_parallel"])
                distribution = list(suggestion.get("distribution") or [])
                source = "suggested"
                if not suggestion.get("feasible", True) and suggestion.get("hint"):
                    warnings.append(f"MPPT „{mppt.name}“: {suggestion['hint']}")
            else:
                modules_per_string = strings_parallel = 0
                distribution = []
                source = "none"
            if modules_per_string > 0 and strings_parallel > 0:
                layout_modules = sum(distribution) if distribution else (
                    modules_per_string * strings_parallel
                )
                layout_inputs = [
                    StringInput(
                        id=f"{mppt.id}_in_{index + 1}",
                        module_type=module_type,
                        modules=int(count),
                        surface_id=None,
                    )
                    for index, count in enumerate(distribution)
                ]
                strings_info = {
                    "module_type": module_type.model_dump(mode="json"),
                    "modules_per_string": modules_per_string,
                    "strings_parallel": strings_parallel,
                    "total_modules": layout_modules,
                    "kwp": round(
                        layout_modules * float(module_type.wp) / 1000.0, 3
                    ),
                    "voc_cold_v": voc_cold_voltage(
                        module_type, modules_per_string, site.design_min_temp_c
                    ),
                    "source": source,
                    "distribution": distribution,
                    "inputs": [item.model_dump(mode="json") for item in layout_inputs],
                    "limited_by": (suggestion or {}).get("limited_by"),
                    "hint": (suggestion or {}).get("hint"),
                }
                if layout_modules < total_modules:
                    warnings.append(
                        f"MPPT „{mppt.name}“: Die Verschaltung deckt nur "
                        f"{layout_modules} von {total_modules} Modulen ab."
                    )
                elif layout_modules > total_modules:
                    warnings.append(
                        f"MPPT „{mppt.name}“: Die Verschaltung hat "
                        f"{layout_modules} Plätze für {total_modules} Module."
                    )

        after_power = total_kwp if total_kwp > 0 else None
        if planned_inputs is not None and strings_info is not None:
            planned_kwp = float(strings_info.get("kwp") or 0.0)
            if planned_kwp > 0:
                after_power = round(planned_kwp, 3)
        rows.append(
            {
                "mppt_id": mppt.id,
                "name": mppt.name,
                "inverter_id": inverter.id,
                "inverter_name": inverter.name,
                "surface_count": len(assigned),
                "surfaces": assigned,
                "uniform_orientation": uniform,
                "total_modules": total_modules,
                "strings": strings_info,
                "planned_inputs": (
                    [item.model_dump(mode="json") for item in planned_inputs]
                    if planned_inputs is not None
                    else None
                ),
                "before": {
                    "power_kwp": mppt.power_kwp,
                    "azimuth": mppt.azimuth,
                    "tilt": mppt.tilt,
                },
                "after": {
                    "power_kwp": after_power,
                    "azimuth": after_azimuth,
                    "tilt": after_tilt,
                    "strings": strings_info,
                    "inputs": (
                        [item.model_dump(mode="json") for item in planned_inputs]
                        if planned_inputs is not None
                        else None
                    ),
                },
            }
        )

    rows.sort(key=lambda item: (item["inverter_name"], item["name"]))
    return {
        "mppts": rows,
        "warnings": warnings,
        "surface_count": sum(item["surface_count"] for item in rows),
    }


def apply_planner_to_site(
    site: Site,
    string_layouts: dict[str, dict[str, Any]] | None = None,
    inputs_by_mppt: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[Site, list[str], dict[str, Any]]:
    """Return a copy of *site* with the planner values applied to its MPPTs."""

    preview = planner_apply_preview(site, string_layouts, inputs_by_mppt)
    updated = site.model_copy(deep=True)
    lookup = _mppt_lookup(updated)
    for row in preview["mppts"]:
        entry = lookup.get(row["mppt_id"])
        if entry is None:
            continue
        _inverter, mppt = entry
        after = row["after"]
        if after["power_kwp"] is not None:
            mppt.power_kwp = float(after["power_kwp"])
        if after["azimuth"] is not None:
            mppt.azimuth = float(after["azimuth"])
        if after["tilt"] is not None:
            mppt.tilt = float(after["tilt"])
        layout = row.get("strings")
        if layout and layout.get("inputs"):
            mppt.inputs = [
                StringInput.model_validate(item) for item in layout["inputs"]
            ]
    return updated, list(preview["warnings"]), preview


def load_site(path: str | Path) -> Site:
    """Load and validate a site configuration from a JSON file."""

    raw = Path(path).read_text(encoding="utf-8")
    return Site.model_validate_json(raw)


def save_site(site: Site, path: str | Path) -> None:
    """Write a validated site configuration as human-readable JSON."""

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = site.model_dump(mode="json")
    target.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


# ``StringInput`` and ``Mppt`` use forward references to ``ModuleSpec`` which
# is declared later in this module.  Rebuilding here keeps model construction
# working for direct imports as well as for ``model_validate``.
StringInput.model_rebuild()
Mppt.model_rebuild()
Inverter.model_rebuild()
PlannerConfig.model_rebuild()
Site.model_rebuild()

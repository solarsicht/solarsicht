"""FastAPI application for SolarSicht.

All endpoints from ``docs/03_Schnittstellen.md`` are implemented here.  The
response shapes follow the existing frontend (``frontend/src``) and the mock
data, so the Vue app can be served unchanged.  The built frontend is served
from ``frontend/dist`` (or ``FRONTEND_DIR``) under the same origin; relative
asset paths and the ``X-Ingress-Path`` header make it work behind HA ingress.
"""

from __future__ import annotations

import asyncio
import copy
import io
import json
import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from . import __version__, actual_import, ha_client, local_sources, shade_detect, shortterm, victron
from .auth import (
    COOKIE_NAME,
    SESSION_DAYS,
    AuthManager,
    client_ip,
    request_is_https,
)
from .config_model import (
    BatteryConfig,
    EnergyDemand,
    Inverter,
    LocalInverterSource,
    Mppt,
    PlannerConfig,
    PlannerModuleType,
    PlannerRoofPart,
    PlannerSurface,
    Site,
    StringInput,
    VictronSource,
    apply_planner_to_site,
    planner_apply_preview,
    planner_surface_kwp,
)
from .estimate import estimate_planner_yields
from .horizon import HorizonError, fetch_pvgis_horizon
from .osm import OsmError, PlannerError, fetch_osm_buildings, propose_obstacles
from .planning_defaults import (
    battery_defaults,
    country_defaults,
    energy_defaults,
    planning_defaults,
)
from .scheduler import ForecastService, Scheduler
from .sizing import apply_sizing_result, compare_layouts, simulate_sizing
from .quickcheck import QuickCheckRequest, run_quick_check
from .snow import UnknownMpptError, apply_manual_snow
from .storage import Storage, default_data_dir
from .string_check import check_site_strings
from .tiles import TileError, get_tile

LOGGER = logging.getLogger("solarsicht.api")

APP_VERSION = __version__
LEGAL_VERSION = "1.1"
LEGAL_FILENAME = "legal_consent.json"
EMPTY_MONTHLY = [0.0] * 12
EMPTY_GRID = [[0.0] * 24 for _ in range(12)]

_EMPTY_DAILY = {
    "pv_energy_kwh": 0.0,
    "pv_energy_kwh_clearsky": 0.0,
    "pv_energy_kwh_min": 0.0,
    "pv_energy_kwh_max": 0.0,
    "ghi_kwh_m2": 0.0,
    "temp_min": 0.0,
    "temp_max": 0.0,
    "weather_code": 0,
    "actual_kwh": None,
    "fog_likely": False,
    "fog_hours": 0.0,
    "fog_limited_hours": 0.0,
    "fog_share_pct": 0.0,
    "albedo_mean": None,
    "albedo_snow": False,
}

VICTRON_PASSWORD_MASK = "********"


# ----------------------------------------------------------------------
# request models / validation helpers
# ----------------------------------------------------------------------
class ActualImportRequest(BaseModel):
    """CSV-Ist-Werte: Vorschau bzw. Übernahme."""

    csv: str = Field(..., max_length=actual_import.MAX_BYTES)
    mode: Literal["auto", "daily_kwh", "power_w", "power_kw", "counter_kwh"] = "auto"
    mapping: list[dict[str, Any]] = Field(default_factory=list)
    overwrite: bool = True


class SnowRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    active: bool
    coverage_pct: float = Field(100.0, ge=0, le=100)
    until: Literal["manual", "tomorrow", "thaw"] = "manual"


class OsmBuildingsRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    radius_m: int = Field(120, ge=1, le=300)
    # optional centre (e.g. the current map centre); default = site location
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)


class PlannerApplyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # ``None`` means "not specified": a bare POST applies the planner values.
    # The UI sends False for the preview and True for the confirmed apply.
    confirm: bool | None = None
    # Optional manual wiring per MPPT (legacy, symmetric layout):
    # {"mppt_1": {"modules_per_string": 14, "strings_parallel": 2}}
    strings: dict[str, dict[str, Any]] | None = None
    # New per-connection wiring written by planner step 4:
    # {"mppt_1": [{"id": "...", "module_type": {...}, "modules": 14,
    #              "surface_id": "surface_1"}]}
    inputs: dict[str, list[dict[str, Any]]] | None = None


class PlannerObstaclesRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # Optional fresh geometry from the last OSM response.  Normally the
    # geometry is already stored in site.planner.neighbors.
    features: dict[str, Any] | None = None


class PlannerMpptTemplateInput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    input_count: int = Field(2, ge=1, le=8)
    max_input_current_a: float | None = Field(default=None, gt=0, le=500)
    max_short_circuit_current_a: float | None = Field(default=None, gt=0, le=500)


class PlannerInverterRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field("Neuer Wechselrichter", min_length=1, max_length=120)
    ac_power_kw: float = Field(10.0, gt=0, le=1000)
    # Optional data-sheet values from the inverter template.  They fill the
    # new inverter and create its MPPTs directly.
    template_id: str | None = Field(default=None, max_length=120)
    max_dc_voltage_v: float | None = Field(default=None, gt=0, le=2000)
    mppt_min_v: float | None = Field(default=None, gt=0, le=2000)
    mppt_max_v: float | None = Field(default=None, gt=0, le=2000)
    start_voltage_v: float | None = Field(default=None, gt=0, le=2000)
    inputs_per_mppt: int = Field(2, ge=1, le=8)
    mppts: list[PlannerMpptTemplateInput] = Field(default_factory=list)


class PlannerMpptRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    surface_id: str = Field(..., min_length=1)
    inverter_id: str | None = None
    name: str | None = Field(default=None, max_length=120)
    # Optional exact wiring for the newly created MPPT.
    inputs: list[dict[str, Any]] | None = None
    input_count: int | None = Field(default=None, ge=1, le=8)


class SizingSimulateRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    include_timeseries: bool = False
    refresh_weather: bool = False
    # False = Kurzempfehlung ohne Begrenzung durch die geplanten Module
    roof_limit: bool = True
    # Optional temporary overrides for tests / expert mode; normally the
    # stored site.energy and site.battery are used.
    energy: EnergyDemand | None = None
    battery: BatteryConfig | None = None
    # Unsaved planner state from the dialog.  It is used only for this
    # simulation run and never written back to the stored site.
    planner: PlannerConfig | None = None
    surfaces: list[PlannerSurface] | None = None
    module_types: list[PlannerModuleType] | None = None
    roof_parts: list[PlannerRoofPart] | None = None
    # Inverter template/device selected in the planner (informational for the
    # result header; the hourly PV model does not depend on it).
    inverter: Inverter | None = None


class SizingApplyRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    variant: str = Field("economics", min_length=1, max_length=40)
    pv_kwp: float | None = Field(default=None, ge=0, le=100)
    battery_kwh: float | None = Field(default=None, ge=0, le=100)
    surface_ids: list[str] | None = None
    source: str | None = Field(default=None, max_length=40)


class LegalRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    version: str = Field(LEGAL_VERSION, min_length=1, max_length=40)
    accepted: bool = True


class VictronTestRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    host: str = Field(..., min_length=1)
    port: int = Field(1883, ge=1, le=65535)
    username: str | None = None
    password: str | None = None
    tls: bool = False


class NewSiteRequest(BaseModel):
    """First-start choice: look at the example or plan a new, empty site."""

    model_config = ConfigDict(extra="ignore")

    mode: Literal["empty", "example"] = "empty"
    name: str = Field("Neue Anlage", min_length=1, max_length=120)
    latitude: float = Field(48.3, ge=-90, le=90)
    longitude: float = Field(14.3, ge=-180, le=180)
    elevation: float = Field(300.0, ge=-500, le=9000)
    timezone: str = "Europe/Vienna"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    password: str
    remember: bool = False


class SetupRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    password: str

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Das Passwort muss mindestens 8 Zeichen lang sein.")
        if len(value) > 1024:
            raise ValueError("Das Passwort darf höchstens 1024 Zeichen lang sein.")
        return value


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    old: str
    new: str

    @field_validator("new")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        if len(value) < 8:
            raise ValueError("Das neue Passwort muss mindestens 8 Zeichen lang sein.")
        if len(value) > 1024:
            raise ValueError("Das neue Passwort darf höchstens 1024 Zeichen lang sein.")
        return value


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = "Integration"

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        cleaned = str(value or "").strip()
        if len(cleaned) > 80:
            raise ValueError("Der Name darf höchstens 80 Zeichen lang sein.")
        return cleaned or "Integration"


def _validation_message(errors: list[dict[str, Any]]) -> str:
    messages: list[str] = []
    for error in errors:
        location = ".".join(
            str(part)
            for part in error.get("loc", ())
            if part not in ("body", "query", "path")
        )
        message = str(error.get("msg") or "Ungültiger Wert")
        if message.startswith("Value error, "):
            message = message[len("Value error, ") :]
        messages.append(f"{location}: {message}" if location else message)
    return "Ungültige Eingabe: " + "; ".join(messages)


def _validate_site(raw: Any) -> Site:
    if not isinstance(raw, dict):
        raise HTTPException(422, detail="Ungültige Eingabe: Die Anlage muss ein JSON-Objekt sein.")
    if "site" in raw and "inverters" not in raw:
        raw = raw["site"]
    try:
        return Site.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(422, detail=_validation_message(exc.errors())) from exc


def _site_payload(site: Site) -> dict[str, Any]:
    """Serialize a site and mask the Victron password for every API response."""

    payload = site.model_dump(mode="json")
    sources = payload.get("sources")
    if isinstance(sources, dict):
        victron_payload = sources.get("victron")
        if isinstance(victron_payload, dict) and victron_payload.get("password"):
            victron_payload["password"] = VICTRON_PASSWORD_MASK
    return payload


def _preserve_ha_fields(raw: dict[str, Any], existing: Site) -> dict[str, Any]:
    """Keep fields an older/UI client does not know.

    The Vue frontend omits ``ha_publish``, ``compare_sources``,
    ``ha_snow_entity``, ``sources`` and the Victron references when it was
    built before these features.  A normal "save site" from the UI therefore
    must not silently disable them.  The Victron password is sent masked by
    GET /api/site; an unchanged/blank mask keeps the stored password.
    """

    data = copy.deepcopy(raw)
    if "ha_publish" not in data:
        data["ha_publish"] = existing.ha_publish
    if "energy" not in data and existing.energy is not None:
        data["energy"] = existing.energy.model_dump(mode="json")
    if "battery" not in data and existing.battery is not None:
        data["battery"] = existing.battery.model_dump(mode="json")
    if "charge_plan" not in data:
        data["charge_plan"] = existing.charge_plan.model_dump(mode="json")
    if "compare_sources" not in data:
        data["compare_sources"] = [
            source.model_dump(mode="json") for source in existing.compare_sources
        ]
    if "station" not in data:
        data["station"] = existing.station.model_dump(mode="json")
    if "eos" not in data:
        data["eos"] = existing.eos.model_dump(mode="json")
    if isinstance(data.get("model"), dict) and "fog_detection" not in data["model"]:
        data["model"]["fog_detection"] = existing.model.fog_detection

    # sources / Victron connection settings (including the secret password)
    existing_sources = existing.sources.model_dump(mode="json")
    supplied_sources = data.get("sources")
    if not isinstance(supplied_sources, dict):
        data["sources"] = existing_sources
    else:
        supplied_victron = supplied_sources.get("victron")
        if not isinstance(supplied_victron, dict):
            supplied_sources["victron"] = existing_sources.get("victron", {})
        else:
            incoming_password = supplied_victron.get("password")
            if incoming_password in (None, "", VICTRON_PASSWORD_MASK):
                supplied_victron["password"] = (
                    existing.sources.victron.password or None
                )

    existing_snow = {
        mppt.id: mppt.ha_snow_entity
        for inverter in existing.inverters
        for mppt in inverter.mppts
    }
    existing_victron = {
        inverter.id: inverter.victron_ref for inverter in existing.inverters
    }
    existing_mppt_victron = {
        mppt.id: mppt.victron_ref
        for inverter in existing.inverters
        for mppt in inverter.mppts
    }
    for inverter in data.get("inverters") or []:
        if not isinstance(inverter, dict):
            continue
        inverter_id = inverter.get("id")
        if "victron_ref" not in inverter and inverter_id in existing_victron:
            ref = existing_victron[inverter_id]
            inverter["victron_ref"] = ref.model_dump(mode="json") if ref else None
        for mppt in inverter.get("mppts") or []:
            if not isinstance(mppt, dict):
                continue
            mppt_id = mppt.get("id")
            if "ha_snow_entity" not in mppt and mppt_id in existing_snow:
                mppt["ha_snow_entity"] = existing_snow[mppt_id]
            if "victron_ref" not in mppt and mppt_id in existing_mppt_victron:
                ref = existing_mppt_victron[mppt_id]
                mppt["victron_ref"] = ref.model_dump(mode="json") if ref else None
    return data


_PLANNER_DICT_FIELDS = ("own_building", "roof")
_PLANNER_LIST_FIELDS = ("roof_parts", "surfaces", "module_types", "neighbors")


def _deep_merge(base: Any, patch: Any) -> Any:
    """Recursively merge *patch* into *base*; lists are replaced as a whole."""

    if not isinstance(base, dict) or not isinstance(patch, dict):
        return copy.deepcopy(patch)
    result = copy.deepcopy(base)
    for key, value in patch.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _default_country_for_site(site: Site) -> str:
    timezone_name = str(site.timezone or "")
    if "Berlin" in timezone_name or "Busingen" in timezone_name:
        return "DE"
    return "AT"


def _current_country(site: Site) -> str:
    if site.energy is not None:
        return site.energy.country
    return _default_country_for_site(site)


def _energy_state(site: Site) -> dict[str, Any]:
    country = _current_country(site)
    energy = site.energy or EnergyDemand.model_validate(energy_defaults(country))
    battery = site.battery or BatteryConfig.model_validate(battery_defaults(country))
    return {
        "energy": energy,
        "battery": battery,
        "country": country,
        "defaults": planning_defaults(country),
        "sources": planning_defaults(country).get("sources", []),
    }


def _check_site_version(sent: str | None, existing: Site) -> None:
    """Optimistic locking for PUT /api/site (fix 19.12.2026).

    The frontend always sends the whole site as it was loaded.  When a second
    client (another browser tab, the API, a script) saved in between, the
    older copy silently overwrote the newer one.  The web frontend sends the
    ``updated_at`` it loaded in the header ``X-SolarSicht-Site-Version``; if
    the stored site is newer, refuse with 409 so it reloads instead of
    overwriting.  Requests without the header (scripts, older clients) keep
    the previous behaviour.
    """

    stored = existing.updated_at
    if not sent or stored is None:
        return
    try:
        sent_dt = datetime.fromisoformat(str(sent).replace("Z", "+00:00"))
    except ValueError:
        return
    if sent_dt.tzinfo is None:
        sent_dt = sent_dt.replace(tzinfo=timezone.utc)
    stored_dt = stored if stored.tzinfo else stored.replace(tzinfo=timezone.utc)
    if abs((stored_dt - sent_dt).total_seconds()) > 0.001:
        raise HTTPException(
            409,
            detail=(
                "Die Anlage wurde inzwischen an anderer Stelle geändert. "
                "Der aktuelle Stand wird neu geladen – bitte die Änderung noch einmal machen."
            ),
        )


def _merge_planner(raw: dict[str, Any], existing: Site) -> dict[str, Any]:
    """Merge a partially supplied ``planner`` object with the stored one.

    A client may send only the part it changed (for example just ``roof``).
    Missing planner keys and missing nested dict fields are taken from the
    saved configuration; lists (surfaces, module types, neighbours) are
    replaced only when they are present, so an explicit empty list clears
    them.
    """

    data = copy.deepcopy(raw)
    planner = data.get("planner")
    if planner is None:
        data["planner"] = existing.planner.model_dump(mode="json")
        return data
    if not isinstance(planner, dict):
        return data
    base = existing.planner.model_dump(mode="json")
    for key in _PLANNER_DICT_FIELDS:
        supplied = planner.get(key)
        if isinstance(supplied, dict):
            planner[key] = {**base.get(key, {}), **supplied}
        else:
            planner[key] = base.get(key, {})
    for key in _PLANNER_LIST_FIELDS:
        if key not in planner:
            planner[key] = base.get(key, [])
    if "sizing_target" not in planner:
        planner["sizing_target"] = base.get("sizing_target")
    return data


# ----------------------------------------------------------------------
# legal consent (small JSON file next to the SQLite database)
# ----------------------------------------------------------------------
def _legal_path(storage: Storage) -> Path:
    return Path(storage.data_dir) / LEGAL_FILENAME


def _legal_state(storage: Storage) -> dict[str, Any]:
    path = _legal_path(storage)
    record: dict[str, Any] = {}
    try:
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                record = loaded
    except (OSError, ValueError):
        LOGGER.warning("Zustimmung zu den Hinweisen konnte nicht gelesen werden")
    version = str(record.get("version") or "")
    accepted_at = record.get("accepted_at")
    return {
        "version": LEGAL_VERSION,
        "accepted": bool(version == LEGAL_VERSION and accepted_at),
        "accepted_at": accepted_at if version == LEGAL_VERSION else None,
    }


def _save_legal_state(storage: Storage, version: str) -> dict[str, Any]:
    path = _legal_path(storage)
    accepted_at = datetime.now(timezone.utc).isoformat()
    payload = {"version": version, "accepted_at": accepted_at}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        raise HTTPException(
            500, detail="Die Zustimmung konnte nicht gespeichert werden."
        ) from exc
    return {
        "version": LEGAL_VERSION,
        "accepted": version == LEGAL_VERSION,
        "accepted_at": accepted_at if version == LEGAL_VERSION else None,
    }


# ----------------------------------------------------------------------
# date / payload helpers
# ----------------------------------------------------------------------
def _today(site: Site) -> date:
    return datetime.now(site.tz).date()


def _window(site: Site) -> list[date]:
    today = _today(site)
    return [today + timedelta(days=offset) for offset in range(-7, 8)]


def _parse_day(value: str | None, fallback: date) -> date:
    if not value:
        return fallback
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise HTTPException(
            422, detail=f"Ungültiges Datum {value!r}; erwartet wird YYYY-MM-DD."
        ) from exc


def _timestamp(value: Any) -> pd.Timestamp | None:
    try:
        return pd.Timestamp(value)
    except (TypeError, ValueError):
        return None


def _local_day(value: Any, site: Site) -> str | None:
    timestamp = _timestamp(value)
    if timestamp is None:
        return None
    try:
        if timestamp.tzinfo is not None:
            timestamp = timestamp.tz_convert(site.timezone)
    except (TypeError, ValueError):
        pass
    return timestamp.date().isoformat()


def _sort_timestamp(value: Any) -> int:
    timestamp = _timestamp(value)
    if timestamp is None:
        return 0
    try:
        return int(timestamp.timestamp())
    except (OSError, OverflowError, ValueError):
        return 0


def _group_rows(rows: list[dict], site: Site, key_name: str) -> dict[tuple[str, str], list[dict]]:
    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in rows or []:
        day = _local_day(row.get("timestamp"), site)
        key = str(row.get(key_name) or "")
        if day and key:
            grouped.setdefault((day, key), []).append(row)
    return grouped


def _group_values(rows: list[dict], site: Site) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in rows or []:
        day = _local_day(row.get("timestamp"), site)
        if day:
            grouped.setdefault(day, []).append(row)
    return grouped


def _payload_maps(payload: dict[str, Any], site: Site) -> dict[str, Any]:
    daily = {
        str(item.get("date") or "")[:10]: item
        for item in payload.get("daily") or []
        if item.get("date")
    }
    inverter_daily = {
        (str(item.get("date") or "")[:10], str(item.get("inverter_id") or "")): item
        for item in payload.get("inverter_daily") or []
    }
    mppt_daily = {
        (str(item.get("date") or "")[:10], str(item.get("mppt_id") or "")): item
        for item in payload.get("mppt_daily") or []
    }
    return {
        "daily": daily,
        "values": _group_values(payload.get("values") or [], site),
        "inverters": _group_rows(payload.get("inverters") or [], site, "inverter_id"),
        "strings": _group_rows(payload.get("strings") or [], site, "mppt_id"),
        "inverter_daily": inverter_daily,
        "mppt_daily": mppt_daily,
    }


def _actual_maps(
    storage: Storage, start: date, end: date
) -> tuple[dict[str, list[float]], dict[tuple[str, str], float]]:
    rows = storage.get_actuals(start, end)
    by_day: dict[str, list[float]] = {}
    for (day, _inverter_id), value in rows.items():
        by_day.setdefault(day, []).append(float(value))
    return by_day, rows


async def _ensure_latest(
    service: ForecastService, storage: Storage, dates: list[date]
) -> dict[str, Any]:
    latest = storage.get_latest_forecast()
    expected = {day.isoformat() for day in dates}

    def covers(payload: dict[str, Any] | None) -> bool:
        if not payload:
            return False
        available = {
            str(item.get("date") or "")[:10]
            for item in payload.get("daily") or []
        }
        return expected.issubset(available)

    if not covers(latest):
        try:
            latest = await service.refresh()
        except Exception as exc:  # noqa: BLE001 - weather/network errors
            LOGGER.exception("Prognose konnte nicht berechnet werden")
            if latest is None:
                raise HTTPException(
                    503,
                    detail=f"Die Prognose konnte nicht berechnet werden: {exc}",
                ) from exc
    return latest or {}


def _empty_daily(day: str) -> dict[str, Any]:
    return {"date": day, **_EMPTY_DAILY}


def _empty_inverter_daily(day: str, inverter: Inverter) -> dict[str, Any]:
    return {
        "date": day,
        "inverter_id": inverter.id,
        "pv_energy_kwh": 0.0,
        "pv_energy_kwh_clearsky": 0.0,
        "actual_kwh": None,
    }


def _empty_mppt_daily(day: str, mppt: Mppt) -> dict[str, Any]:
    return {"date": day, "mppt_id": mppt.id, "pv_energy_kwh": 0.0}


def _assemble_forecast(
    site: Site,
    latest: dict[str, Any],
    archive: dict[tuple[str, str], dict[str, Any]],
    storage: Storage,
) -> dict[str, Any]:
    dates = _window(site)
    today = _today(site)
    maps = _payload_maps(latest, site)
    actual_by_day, actual_rows = _actual_maps(storage, dates[0], dates[-1])

    daily_out: list[dict[str, Any]] = []
    values_out: list[dict[str, Any]] = []
    inverter_values_out: list[dict[str, Any]] = []
    strings_out: list[dict[str, Any]] = []
    inverter_daily_out: list[dict[str, Any]] = []
    mppt_daily_out: list[dict[str, Any]] = []

    for day_value in dates:
        day = day_value.isoformat()
        is_past = day_value < today
        archive_site = archive.get((day, "site"))

        item = None
        if is_past and archive_site:
            item = copy.deepcopy(archive_site.get("daily"))
        if item is None:
            item = copy.deepcopy(maps["daily"].get(day))
        item = {**_empty_daily(day), **(item or {}), "date": day}
        if is_past and archive_site and archive_site.get("latest_kwh") is not None:
            item["pv_energy_kwh"] = round(float(archive_site["latest_kwh"]), 2)
        actual_values = actual_by_day.get(day, [])
        item["actual_kwh"] = round(sum(actual_values), 2) if actual_values else None
        daily_out.append(item)

        if is_past and archive_site and archive_site.get("values"):
            day_values = archive_site["values"]
        else:
            day_values = maps["values"].get(day, [])
        values_out.extend(day_values)

        for inverter in site.inverters:
            archive_inverter = archive.get((day, inverter.id))
            inv_item = None
            if is_past and archive_inverter:
                inv_item = copy.deepcopy(archive_inverter.get("daily"))
            if inv_item is None:
                inv_item = copy.deepcopy(
                    maps["inverter_daily"].get((day, inverter.id))
                )
            inv_item = {
                **_empty_inverter_daily(day, inverter),
                **(inv_item or {}),
                "date": day,
                "inverter_id": inverter.id,
            }
            if (
                is_past
                and archive_inverter
                and archive_inverter.get("latest_kwh") is not None
            ):
                inv_item["pv_energy_kwh"] = round(
                    float(archive_inverter["latest_kwh"]), 2
                )
            inv_item["actual_kwh"] = (
                round(actual_rows[(day, inverter.id)], 2)
                if (day, inverter.id) in actual_rows
                else None
            )
            inverter_daily_out.append(inv_item)

            if is_past and archive_inverter and archive_inverter.get("values"):
                inverter_values_out.extend(archive_inverter["values"])
            else:
                inverter_values_out.extend(
                    maps["inverters"].get((day, inverter.id), [])
                )

            for mppt in inverter.mppts:
                archive_mppt = archive.get((day, mppt.id))
                mppt_item = None
                if is_past and archive_mppt:
                    mppt_item = copy.deepcopy(archive_mppt.get("daily"))
                if mppt_item is None:
                    mppt_item = copy.deepcopy(maps["mppt_daily"].get((day, mppt.id)))
                mppt_item = {
                    **_empty_mppt_daily(day, mppt),
                    **(mppt_item or {}),
                    "date": day,
                    "mppt_id": mppt.id,
                }
                if (
                    is_past
                    and archive_mppt
                    and archive_mppt.get("latest_kwh") is not None
                ):
                    mppt_item["pv_energy_kwh"] = round(
                        float(archive_mppt["latest_kwh"]), 2
                    )
                mppt_daily_out.append(mppt_item)

                if is_past and archive_mppt and archive_mppt.get("values"):
                    strings_out.extend(archive_mppt["values"])
                else:
                    strings_out.extend(maps["strings"].get((day, mppt.id), []))

    daily_out.sort(key=lambda row: row.get("date") or "")
    values_out.sort(key=lambda row: _sort_timestamp(row.get("timestamp")))
    inverter_values_out.sort(
        key=lambda row: (_sort_timestamp(row.get("timestamp")), row.get("inverter_id") or "")
    )
    strings_out.sort(
        key=lambda row: (_sort_timestamp(row.get("timestamp")), row.get("mppt_id") or "")
    )
    inverter_daily_out.sort(
        key=lambda row: (row.get("date") or "", row.get("inverter_id") or "")
    )
    mppt_daily_out.sort(
        key=lambda row: (row.get("date") or "", row.get("mppt_id") or "")
    )

    return {
        "site_id": site.id,
        "computed_at": latest.get("computed_at") or datetime.now(site.tz).isoformat(),
        "timezone": site.timezone,
        "daily": daily_out,
        "values": values_out,
        "inverters": inverter_values_out,
        "strings": strings_out,
        "inverter_daily": inverter_daily_out,
        "mppt_daily": mppt_daily_out,
        "hints": latest.get("hints") or [],
        "bias_correction": latest.get("bias_correction")
        or {"enabled": False, "active": False},
        "shortterm": storage.get_shortterm(),
    }


def _archive_kwh(entry: dict[str, Any] | None, prefer_vorabend: bool = True) -> float:
    if not entry:
        return 0.0
    value = entry.get("vorabend_kwh") if prefer_vorabend else None
    if value is None:
        value = entry.get("latest_kwh")
    if value is None:
        daily = entry.get("daily") or {}
        value = daily.get("pv_energy_kwh") if isinstance(daily, dict) else None
    try:
        return round(float(value or 0.0), 2)
    except (TypeError, ValueError):
        return 0.0


WEATHER_BAD_RATIO = 0.70
WEATHER_GOOD_RATIO = 1.30
PLANT_LOW_RATIO = 0.70


def _archive_irradiance(entry: dict[str, Any] | None) -> float | None:
    """Archived forecast irradiation of a day in kWh/m².

    New archives carry the daily aggregate ``ghi_kwh_m2``.  Older archives
    only have the quarter-hour ``values`` (with GHI) of the day they were
    written for; those are summed as a fallback.
    """

    if not entry:
        return None
    daily = entry.get("daily") or {}
    if isinstance(daily, dict):
        for key in ("ghi_kwh_m2", "irradiation_kwh_m2", "ghi_kwh"):
            value = daily.get(key)
            if value is None:
                continue
            try:
                return round(float(value), 3)
            except (TypeError, ValueError):
                continue
    rows = [row for row in (entry.get("values") or []) if isinstance(row, dict)]
    if not rows:
        return None
    total = 0.0
    seen = False
    parsed: list[tuple[pd.Timestamp | None, float]] = []
    for row in rows:
        if row.get("ghi") is None:
            continue
        try:
            value = float(row.get("ghi"))
        except (TypeError, ValueError):
            continue
        try:
            timestamp = pd.Timestamp(row.get("timestamp"))
        except (TypeError, ValueError):
            timestamp = None
        parsed.append((timestamp, value))
    for index, (timestamp, value) in enumerate(parsed):
        # Engine values are quarter-hourly; older/third-party archives may be
        # hourly.  Use the real timestamp spacing when available.
        hours = 0.25
        if timestamp is not None and index + 1 < len(parsed):
            next_timestamp = parsed[index + 1][0]
            if next_timestamp is not None:
                delta = (next_timestamp - timestamp).total_seconds() / 3600.0
                if 0.0 < delta <= 2.0:
                    hours = delta
        total += value * hours
        seen = True
    if not seen:
        return None
    return round(total / 1000.0, 3)


def _assemble_history(storage: Storage, site: Site, start: date, end: date) -> dict[str, Any]:
    archive = storage.get_archive(start, end)
    actuals = storage.get_actuals(start, end)
    dates = []
    cursor = start
    while cursor <= end:
        dates.append(cursor)
        cursor += timedelta(days=1)

    daily_out: list[dict[str, Any]] = []
    inverters_out = [
        {"inverter_id": inverter.id, "name": inverter.name, "daily": []}
        for inverter in site.inverters
    ]
    by_inverter = {item["inverter_id"]: item for item in inverters_out}

    for day_value in dates:
        day = day_value.isoformat()
        entry = archive.get((day, "site"))
        forecast_kwh = _archive_kwh(entry)
        actual_values = [
            value
            for (actual_day, _inverter_id), value in actuals.items()
            if actual_day == day
        ]
        actual_kwh = round(sum(actual_values), 2) if actual_values else None
        per_inverter: list[dict[str, Any]] = []
        for inverter in site.inverters:
            inv_entry = archive.get((day, inverter.id))
            inv_forecast = _archive_kwh(inv_entry)
            inv_actual = actuals.get((day, inverter.id))
            inv_actual = round(float(inv_actual), 2) if inv_actual is not None else None
            row = {
                "inverter_id": inverter.id,
                "name": inverter.name,
                "forecast_kwh": inv_forecast,
                "actual_kwh": inv_actual,
            }
            per_inverter.append(row)
            by_inverter[inverter.id]["daily"].append(
                {
                    "date": day,
                    "forecast_kwh": inv_forecast,
                    "actual_kwh": inv_actual,
                }
            )
        daily_out.append(
            {
                "date": day,
                "forecast_kwh": forecast_kwh,
                "actual_kwh": actual_kwh,
                "inverters": per_inverter,
            }
        )

    return {
        "site_id": site.id,
        "timezone": site.timezone,
        "start": dates[0].isoformat(),
        "end": dates[-1].isoformat(),
        "daily": daily_out,
        "inverters": inverters_out,
    }


def _snow_day_info(
    archive: dict[tuple[str, str], dict[str, Any]],
    site: Site,
    day: date,
) -> dict[str, Any]:
    """Snow flag from archived daily data, with a fallback for old archives."""

    key = day.isoformat()
    names: set[str] = set()
    manual = False
    has_flag = False
    scopes = [(key, "site")]
    for inverter in site.inverters:
        scopes.append((key, inverter.id))
        for mppt in inverter.mppts:
            scopes.append((key, mppt.id))
    for archive_key in scopes:
        entry = archive.get(archive_key) or {}
        daily = entry.get("daily") or {}
        if isinstance(daily, dict):
            if (
                daily.get("snow_active")
                or daily.get("snow_days")
                or daily.get("snow_day")
            ):
                has_flag = True
                manual = manual or bool(daily.get("snow_manual"))
                for name in daily.get("snow_mppts") or []:
                    names.add(str(name))
            max_cov = daily.get("snow_max_pct")
            if max_cov is not None:
                try:
                    if float(max_cov) >= 5.0:
                        has_flag = True
                except (TypeError, ValueError):
                    pass
        # Older archives only contain the quarter-hour values of the day on
        # which they were written.  They still carry snow_coverage.
        for row in entry.get("values") or []:
            try:
                if float(row.get("snow_coverage") or 0.0) >= 0.05:
                    has_flag = True
                    break
            except (TypeError, ValueError):
                continue

    # A currently active manual switch is visible even if the archived day
    # predates the new snow_active field.
    for inverter in site.inverters:
        for mppt in inverter.mppts:
            manual_cfg = mppt.snow.manual
            if not manual_cfg.active:
                continue
            set_at = manual_cfg.set_at
            if set_at is None:
                # Legacy manual switch without a timestamp: only the current
                # day can be inferred safely.
                if day == datetime.now(site.tz).date():
                    has_flag = True
                    manual = True
                    names.add(mppt.name)
                continue
            set_day = set_at.date() if hasattr(set_at, "date") else day
            if set_day > day:
                continue
            if manual_cfg.until == "tomorrow" and day != set_day:
                continue
            has_flag = True
            manual = True
            names.add(mppt.name)

    return {
        "snow_day": bool(has_flag),
        "snow_mppts": sorted(names),
        "snow_manual": bool(manual),
    }


def _assemble_compare(storage: Storage, site: Site, days: int) -> dict[str, Any]:
    today = _today(site)
    start = today - timedelta(days=max(1, days) - 1)
    archive = storage.get_archive(start, today)
    actuals = storage.get_actuals(start, today)
    compare_rows = storage.get_compare(start, today)
    measured_irradiance = storage.get_irradiance(start, today)

    source_name = (
        site.compare_sources[0].name if site.compare_sources else "Referenzquelle"
    )
    if not site.compare_sources and compare_rows:
        source_name = sorted({source for _day, source in compare_rows})[0]

    daily_out: list[dict[str, Any]] = []
    cursor = start
    while cursor <= today:
        day = cursor.isoformat()
        site_entry = archive.get((day, "site"))
        forecast_total_kwh = _archive_kwh(site_entry)
        if site_entry is None:
            forecast_total_kwh = round(
                sum(
                    _archive_kwh(archive.get((day, inverter.id)))
                    for inverter in site.inverters
                ),
                2,
            )

        inverters_compared: list[str] = []
        inverters_missing: list[str] = []
        per_inverter: list[dict[str, Any]] = []
        actual_values: list[float] = []
        forecast_values: list[float] = []
        for inverter in site.inverters:
            inv_actual = actuals.get((day, inverter.id))
            inv_actual = (
                round(float(inv_actual), 2) if inv_actual is not None else None
            )
            inv_forecast = _archive_kwh(archive.get((day, inverter.id)))
            inv_deviation = (
                round((inv_actual - inv_forecast) / inv_forecast * 100.0, 1)
                if inv_actual is not None and inv_forecast
                else None
            )
            per_inverter.append(
                {
                    "inverter_id": inverter.id,
                    "name": inverter.name,
                    "forecast_kwh": inv_forecast,
                    "actual_kwh": inv_actual,
                    "deviation_pct": inv_deviation,
                }
            )
            if inv_actual is None:
                inverters_missing.append(inverter.name)
            else:
                inverters_compared.append(inverter.name)
                actual_values.append(inv_actual)
                forecast_values.append(inv_forecast)

        # Fair comparison: only inverters with a measured value on that day.
        forecast_kwh = round(sum(forecast_values), 2)
        actual_kwh = round(sum(actual_values), 2) if actual_values else None
        deviation_pct = (
            round((actual_kwh - forecast_kwh) / forecast_kwh * 100.0, 1)
            if actual_kwh is not None and forecast_kwh
            else None
        )

        comparison = compare_rows.get((day, source_name))
        comparison_kwh = round(float(comparison), 2) if comparison is not None else None
        comparison_deviation_pct = None
        comparison_note = None
        comparison_reference_missing = False
        if inverters_missing:
            comparison_note = "nicht vergleichbar – Ist-Werte unvollständig"
        elif comparison_kwh is not None and actual_kwh is not None and actual_kwh:
            comparison_deviation_pct = round(
                (comparison_kwh - actual_kwh) / actual_kwh * 100.0, 1
            )
        if (
            comparison_kwh is not None
            and comparison_kwh == 0.0
            and actual_kwh is not None
            and actual_kwh > 0.5
            and not inverters_missing
        ):
            comparison_note = "Referenz liefert keine Daten"
            comparison_reference_missing = True

        # Weather vs. plant: measured daily irradiation compared with the
        # archived forecast irradiation of that day.
        forecast_irradiance = _archive_irradiance(site_entry)
        measured = measured_irradiance.get(day)
        weather_ratio = None
        # Today's irradiation is still incomplete; a full-day ratio would
        # compare a partial measurement with a full-day forecast.
        if (
            cursor < today
            and measured is not None
            and forecast_irradiance is not None
            and forecast_irradiance > 0.05
        ):
            weather_ratio = round(float(measured) / forecast_irradiance, 2)
        weather_class = None
        weather_label = None
        weather_note = None
        if weather_ratio is not None:
            if weather_ratio < WEATHER_BAD_RATIO:
                weather_class = "worse"
                weather_label = "Wetter schlechter als vorhergesagt"
                weather_note = (
                    "Die gemessene Einstrahlung lag deutlich unter der "
                    "archivierten Prognose – die Prognose war wetterbedingt "
                    "zu hoch."
                )
            elif weather_ratio > WEATHER_GOOD_RATIO:
                weather_class = "better"
                weather_label = "Wetter besser als vorhergesagt"
                weather_note = (
                    "Die gemessene Einstrahlung lag deutlich über der "
                    "archivierten Prognose – die Prognose war wetterbedingt "
                    "zu niedrig."
                )
            else:
                weather_class = "as_forecast"
                weather_label = "Wetter wie vorhergesagt"
                weather_note = (
                    "Die gemessene Einstrahlung passt zur archivierten "
                    "Prognose."
                )
        plant_under_expected = bool(
            weather_class == "as_forecast"
            and actual_kwh is not None
            and forecast_kwh > 0
            and actual_kwh < forecast_kwh * PLANT_LOW_RATIO
        )
        if plant_under_expected:
            weather_note = (
                "Wetter wie vorhergesagt, aber die Anlage liefert weniger als "
                "70 % der Prognose – z. B. Schnee, Verschattung oder Störung."
            )

        snow = _snow_day_info(archive, site, cursor)
        daily_out.append(
            {
                "date": day,
                "forecast_kwh": forecast_kwh,
                "forecast_total_kwh": forecast_total_kwh,
                "actual_kwh": actual_kwh,
                "comparison_kwh": comparison_kwh,
                "source": source_name,
                "deviation_pct": deviation_pct,
                "comparison_deviation_pct": comparison_deviation_pct,
                "comparison_note": comparison_note,
                "comparison_reference_missing": comparison_reference_missing,
                "inverters_compared": inverters_compared,
                "inverters_missing": inverters_missing,
                "inverters": per_inverter,
                "weather_ratio": weather_ratio,
                "forecast_irradiance_kwh_m2": forecast_irradiance,
                "measured_irradiance_kwh_m2": (
                    round(float(measured), 3) if measured is not None else None
                ),
                "weather_class": weather_class,
                "weather_label": weather_label,
                "weather_note": weather_note,
                "plant_under_expected": plant_under_expected,
                **snow,
            }
        )
        cursor += timedelta(days=1)

    comparable = [
        row
        for row in daily_out
        if row["actual_kwh"] is not None
        and row["deviation_pct"] is not None
        and not row["inverters_missing"]
    ]
    comparable_forecast = round(
        sum(float(row["forecast_kwh"]) for row in comparable), 2
    )
    comparable_actual = round(sum(float(row["actual_kwh"]) for row in comparable), 2)
    comparable_comparison = round(
        sum(float(row["comparison_kwh"]) for row in comparable if row["comparison_kwh"] is not None),
        2,
    )
    deviations = [float(row["deviation_pct"]) for row in comparable]
    comparison_deviations = [
        float(row["comparison_deviation_pct"])
        for row in comparable
        if row["comparison_deviation_pct"] is not None
    ]
    summary = {
        "days_total": len(daily_out),
        "days_comparable": len(comparable),
        "forecast_kwh": comparable_forecast,
        "actual_kwh": comparable_actual,
        "comparison_kwh": comparable_comparison,
        "deviation_pct": (
            round(
                (comparable_actual - comparable_forecast)
                / comparable_forecast
                * 100.0,
                1,
            )
            if comparable_forecast
            else None
        ),
        "mean_deviation_pct": (
            round(sum(deviations) / len(deviations), 1) if deviations else None
        ),
        "mean_abs_deviation_pct": (
            round(sum(abs(value) for value in deviations) / len(deviations), 1)
            if deviations
            else None
        ),
        "comparison_deviation_pct": (
            round(
                (comparable_comparison - comparable_actual)
                / comparable_actual
                * 100.0,
                1,
            )
            if comparable_actual and comparable_comparison
            else None
        ),
        "comparison_days": len(comparison_deviations),
    }

    return {
        "site_id": site.id,
        "timezone": site.timezone,
        "source": source_name,
        "days": days,
        "daily": daily_out,
        "snow_days": [row["date"] for row in daily_out if row["snow_day"]],
        "summary": summary,
    }


# ----------------------------------------------------------------------
# Loxone / evcc text and JSON integrations
# ----------------------------------------------------------------------
def _decimal(value: Any, digits: int = 2) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = 0.0
    if number != number:  # NaN
        number = 0.0
    return f"{number:.{digits}f}"


_LOXONE_ACTION_CODES = {"normal": 0, "netz_laden": 1, "halten": 2, "entladen": 3}


def _loxone_charge_plan_lines(
    site: Site, plan: dict[str, Any] | None, now: pd.Timestamp
) -> list[str]:
    """Ladeempfehlung als Zahlen (0/1, Codes) für den Virtuellen HTTP-Eingang.

    Es zählt die Planstunde, in der ``now`` liegt – nicht der beim Berechnen
    gespeicherte ``current``-Eintrag, der bis zu 15 Minuten alt sein kann.
    """

    plan = plan if isinstance(plan, dict) else {}
    active = bool(plan.get("enabled")) and plan.get("status") == "ok"
    row: dict[str, Any] = {}
    if active:
        hour_start = now.floor("h")
        for item in plan.get("hours") or []:
            stamp = _timestamp((item or {}).get("stunde"))
            if stamp is None or pd.isna(stamp):
                continue
            if stamp.tzinfo is not None:
                stamp = stamp.tz_convert(site.timezone)
            if stamp == hour_start:
                row = item
                break
        if not row:
            # Plan deckt die aktuelle Stunde nicht ab → nichts empfehlen.
            active = False
    action = str(row.get("action") or "normal")
    code = _LOXONE_ACTION_CODES.get(action, 0)
    cheapest = plan.get("cheapest_window") if active else None
    cheapest = cheapest if isinstance(cheapest, dict) else {}
    window_start = _timestamp(cheapest.get("start")) if cheapest.get("start") else None
    window_hour = -1.0
    if window_start is not None and not pd.isna(window_start):
        if window_start.tzinfo is not None:
            window_start = window_start.tz_convert(site.timezone)
        window_hour = float(window_start.hour)
    return [
        f"ladeplan_aktiv={1 if active else 0}",
        f"ladeplan_aktion={code}",
        f"netzladen_empfohlen={1 if active and action == 'netz_laden' else 0}",
        f"akku_entladesperre={1 if active and action == 'halten' else 0}",
        f"auto_laden_empfohlen={1 if active and row.get('auto_laden') else 0}",
        f"akku_ziel_soc={_decimal(row.get('target_soc_pct') if active else 0, 0)}",
        f"strompreis_jetzt_ct={_decimal(row.get('price_ct_kwh') if active else 0, 2)}",
        f"guenstigstes_fenster_start_h={_decimal(window_hour, 0)}",
    ]


def _loxone_text(
    site: Site, forecast: dict[str, Any], charge_plan: dict[str, Any] | None = None
) -> str:
    """One ``key=value`` line per value, decimal point, Loxone-friendly."""

    now = pd.Timestamp(datetime.now(site.tz))
    daily = {
        str(item.get("date") or "")[:10]: item
        for item in forecast.get("daily") or []
    }
    today = now.date().isoformat()
    tomorrow = (now.date() + timedelta(days=1)).isoformat()
    day_after = (now.date() + timedelta(days=2)).isoformat()

    rows: list[tuple[pd.Timestamp, float]] = []
    for row in forecast.get("values") or []:
        timestamp = _timestamp(row.get("timestamp"))
        if timestamp is None:
            continue
        if timestamp.tzinfo is not None:
            timestamp = timestamp.tz_convert(site.timezone)
        if timestamp.date().isoformat() == today:
            rows.append((timestamp, float(row.get("pv_power") or 0.0)))
    rows.sort(key=lambda item: item[0])

    peak_kw = max((power for _timestamp_value, power in rows), default=0.0) / 1000.0
    current_w = 0.0
    for timestamp, power in rows:
        if timestamp <= now:
            current_w = power
        else:
            break
    if not current_w and rows:
        current_w = rows[0][1]

    next_hour = [
        power for timestamp, power in rows
        if now <= timestamp < now + pd.Timedelta(hours=1)
    ]
    next_hour_w = sum(next_hour) / len(next_hour) if next_hour else current_w

    remaining_kwh = 0.0
    for timestamp, power in rows:
        if timestamp + pd.Timedelta(minutes=15) > now:
            remaining_kwh += power * 0.25 / 1000.0

    nominal_w = max(0.0, float(site.total_kwp) * 1000.0)
    threshold = nominal_w * 0.10
    sun_slots = sum(1 for _timestamp_value, power in rows if power > threshold)
    sun_hours = round(sun_slots * 0.25, 2)

    def daily_value(day: str, key: str) -> float:
        try:
            return float((daily.get(day) or {}).get(key) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    lines = [
        f"prognose_heute_kwh={_decimal(daily_value(today, 'pv_energy_kwh'), 2)}",
        f"prognose_morgen_kwh={_decimal(daily_value(tomorrow, 'pv_energy_kwh'), 2)}",
        f"prognose_uebermorgen_kwh={_decimal(daily_value(day_after, 'pv_energy_kwh'), 2)}",
        f"rest_heute_kwh={_decimal(remaining_kwh, 2)}",
        f"spitze_heute_kw={_decimal(peak_kw, 2)}",
        f"leistung_jetzt_w={_decimal(current_w, 0)}",
        f"leistung_naechste_stunde_w={_decimal(next_hour_w, 0)}",
        f"prognose_heute_min_kwh={_decimal(daily_value(today, 'pv_energy_kwh_min'), 2)}",
        f"prognose_morgen_min_kwh={_decimal(daily_value(tomorrow, 'pv_energy_kwh_min'), 2)}",
        f"sonnenstunden_heute={_decimal(sun_hours, 2)}",
    ]

    # Kurzfrist-Prognose (30/60 min) für generische Loxone-Live-Felder.
    short = forecast.get("shortterm") or {}
    short_horizons = short.get("horizons") if isinstance(short, dict) else None
    for horizon in (30, 60):
        stats = (short_horizons or {}).get(str(horizon)) or {}
        lines.extend(
            [
                f"kurzfrist_{horizon}min_leistung_w="
                f"{_decimal(stats.get('leistung_w'), 0)}",
                f"kurzfrist_{horizon}min_energie_kwh="
                f"{_decimal(stats.get('energie_kwh'), 3)}",
                f"kurzfrist_{horizon}min_leistung_pessimistisch_w="
                f"{_decimal(stats.get('leistung_pessimistisch_w'), 0)}",
                f"kurzfrist_{horizon}min_moeglich_w="
                f"{_decimal(stats.get('moegliche_leistung_w'), 0)}",
            ]
        )
    inverter_daily = {
        (str(item.get("date") or "")[:10], str(item.get("inverter_id") or "")): item
        for item in forecast.get("inverter_daily") or []
    }
    for inverter in site.inverters:
        key = re.sub(r"[^A-Za-z0-9_]+", "_", inverter.id).strip("_") or "wr"
        today_item = inverter_daily.get((today, inverter.id)) or {}
        tomorrow_item = inverter_daily.get((tomorrow, inverter.id)) or {}
        lines.append(
            f"inv_{key}_heute_kwh="
            f"{_decimal(today_item.get('pv_energy_kwh'), 2)}"
        )
        lines.append(
            f"inv_{key}_morgen_kwh="
            f"{_decimal(tomorrow_item.get('pv_energy_kwh'), 2)}"
        )
    lines.extend(_loxone_charge_plan_lines(site, charge_plan, now))
    return "\n".join(lines) + "\n"


def _evcc_forecast(site: Site, forecast: dict[str, Any], hours: int = 48) -> list[dict[str, Any]]:
    """Hourly PV power in W for the next 48 hours (evcc custom forecast)."""

    now = pd.Timestamp(datetime.now(site.tz)).floor("h")
    start = now
    end = now + pd.Timedelta(hours=hours)
    buckets: dict[pd.Timestamp, list[float]] = {
        start + pd.Timedelta(hours=index): [] for index in range(hours)
    }
    for row in forecast.get("values") or []:
        timestamp = _timestamp(row.get("timestamp"))
        if timestamp is None:
            continue
        if timestamp.tzinfo is not None:
            timestamp = timestamp.tz_convert(site.timezone)
        key = timestamp.floor("h")
        if start <= key < end:
            buckets[key].append(float(row.get("pv_power") or 0.0))
    result: list[dict[str, Any]] = []
    for index in range(hours):
        key = start + pd.Timedelta(hours=index)
        values = buckets[key]
        value = sum(values) / len(values) if values else 0.0
        result.append(
            {
                "start": key.isoformat(),
                "end": (key + pd.Timedelta(hours=1)).isoformat(),
                "value": round(max(0.0, value), 1),
            }
        )
    return result


# ----------------------------------------------------------------------
# Excel export
# ----------------------------------------------------------------------
def _build_workbook(
    site: Site, forecast: dict[str, Any], day: str
) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    workbook = Workbook()
    overview = workbook.active
    overview.title = "Übersicht"

    daily = next(
        (item for item in forecast.get("daily", []) if item.get("date") == day), None
    )
    if daily is None:
        raise HTTPException(404, detail=f"Keine Prognose für {day} gefunden.")

    bold = Font(bold=True)
    overview.append(["SolarSicht – Tagesübersicht"])
    overview["A1"].font = Font(bold=True, size=14)
    overview.append(["Anlage", site.name])
    overview.append(["Datum", day])
    overview.append(["Berechnet", forecast.get("computed_at")])
    overview.append([])
    overview.append(["Kennzahl", "Wert", "Einheit"])
    for cell in overview[6]:
        cell.font = bold
    rows = [
        ("Prognose", daily.get("pv_energy_kwh"), "kWh"),
        ("Klarhimmel", daily.get("pv_energy_kwh_clearsky"), "kWh"),
        ("Prognose minimal", daily.get("pv_energy_kwh_min"), "kWh"),
        ("Prognose maximal", daily.get("pv_energy_kwh_max"), "kWh"),
        ("Ist", daily.get("actual_kwh"), "kWh"),
        ("Temperatur minimal", daily.get("temp_min"), "°C"),
        ("Temperatur maximal", daily.get("temp_max"), "°C"),
        ("Wettercode", daily.get("weather_code"), ""),
    ]
    for row in rows:
        overview.append(list(row))

    overview.append([])
    overview.append(["Wechselrichter", "Prognose kWh", "Klarhimmel kWh", "Ist kWh"])
    for cell in overview[overview.max_row]:
        cell.font = bold
    for item in forecast.get("inverter_daily", []):
        if item.get("date") != day:
            continue
        inverter = next(
            (inv for inv in site.inverters if inv.id == item.get("inverter_id")), None
        )
        overview.append(
            [
                inverter.name if inverter else item.get("inverter_id"),
                item.get("pv_energy_kwh"),
                item.get("pv_energy_kwh_clearsky"),
                item.get("actual_kwh"),
            ]
        )

    overview.append([])
    overview.append(["MPPT", "Prognose kWh"])
    for cell in overview[overview.max_row]:
        cell.font = bold
    mppt_names = {
        mppt.id: mppt.name
        for inverter in site.inverters
        for mppt in inverter.mppts
    }
    for item in forecast.get("mppt_daily", []):
        if item.get("date") != day:
            continue
        overview.append(
            [
                mppt_names.get(str(item.get("mppt_id")), item.get("mppt_id")),
                item.get("pv_energy_kwh"),
            ]
        )
    overview.column_dimensions["A"].width = 28
    overview.column_dimensions["B"].width = 22
    overview.column_dimensions["C"].width = 18

    detail = workbook.create_sheet("15 min")
    inverter_names = {inv.id: inv.name for inv in site.inverters}
    header = ["Zeit", "Anlage W", "Anlage Klarhimmel W"]
    for inverter in site.inverters:
        header.append(f"{inverter.name} W")
    for inverter in site.inverters:
        for mppt in inverter.mppts:
            header.append(f"{mppt.name} DC W")
    header.extend(
        [
            "GHI W/m²",
            "DHI W/m²",
            "BNI W/m²",
            "Temperatur °C",
            "Luftfeuchte %",
            "Niederschlag mm",
            "Wind m/s",
            "Schneewasseräquivalent mm",
            "Schneefall cm",
            "Wettercode",
        ]
    )
    detail.append(header)
    for cell in detail[1]:
        cell.font = bold
    detail.freeze_panes = "A2"

    inverter_power: dict[tuple[str, str], float] = {}
    for item in forecast.get("inverters", []):
        if item.get("date") == day or str(item.get("timestamp", ""))[:10] == day:
            inverter_power[(str(item.get("timestamp")), str(item.get("inverter_id")))] = float(
                item.get("pv_power") or 0.0
            )
    mppt_power: dict[tuple[str, str], float] = {}
    for item in forecast.get("strings", []):
        if str(item.get("timestamp", ""))[:10] == day:
            mppt_power[(str(item.get("timestamp")), str(item.get("mppt_id")))] = float(
                item.get("pv_power_dc") or 0.0
            )

    for row in forecast.get("values", []):
        if str(row.get("timestamp", ""))[:10] != day:
            continue
        timestamp = str(row.get("timestamp"))
        values = [
            timestamp,
            row.get("pv_power"),
            row.get("pv_power_clearsky"),
        ]
        for inverter in site.inverters:
            values.append(inverter_power.get((timestamp, inverter.id)))
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                values.append(mppt_power.get((timestamp, mppt.id)))
        values.extend(
            [
                row.get("ghi"),
                row.get("dhi"),
                row.get("bni"),
                row.get("temp"),
                row.get("relative_humidity"),
                row.get("precipitation_mm"),
                row.get("wind_speed"),
                row.get("snow_water_equivalent"),
                row.get("snowfall_cm"),
                row.get("weather_code"),
            ]
        )
        detail.append(values)

    detail.column_dimensions["A"].width = 26
    for column in range(2, len(header) + 1):
        detail.column_dimensions[detail.cell(row=1, column=column).column_letter].width = 18

    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


# ----------------------------------------------------------------------
# authentication helpers
# ----------------------------------------------------------------------
def _set_session_cookie(
    response: Response,
    manager: AuthManager,
    request: Request,
    *,
    remember: bool,
) -> None:
    response.set_cookie(
        COOKIE_NAME,
        manager.create_session(remember=remember),
        max_age=SESSION_DAYS * 86400 if remember else None,
        httponly=True,
        samesite="lax",
        secure=request_is_https(request),
        path="/",
    )


def _require_login_manager(request: Request) -> AuthManager:
    """Protect token management and password changes with a real session.

    ``/api/auth/*`` is exempt from the global middleware so that login and
    setup work without a session.  The sensitive auth endpoints therefore
    check the session themselves (an API token is deliberately not enough to
    create further API tokens).
    """

    manager: AuthManager = request.app.state.auth
    if manager.auth_disabled():
        raise HTTPException(400, detail="Der Login ist per SOLARSICHT_AUTH=off deaktiviert.")
    if manager.addon_mode(request):
        raise HTTPException(
            400, detail="Im Home-Assistant-Add-on ist kein Login und kein API-Token nötig."
        )
    if not manager.enabled(request):
        raise HTTPException(400, detail="Der Login ist noch nicht eingerichtet.")
    if not manager.session_authenticated(request):
        raise HTTPException(401, detail="Nicht angemeldet.")
    return manager


# ----------------------------------------------------------------------
# app factory
# ----------------------------------------------------------------------
def _frontend_dir() -> Path:
    configured = os.environ.get("FRONTEND_DIR")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(
    storage: Storage | None = None,
    service: ForecastService | None = None,
    *,
    start_scheduler: bool | None = None,
    frontend_dir: str | Path | None = None,
    auth: AuthManager | None = None,
) -> FastAPI:
    if start_scheduler is None:
        start_scheduler = os.environ.get("SOLARSICHT_DISABLE_SCHEDULER", "").lower() not in {
            "1",
            "true",
            "yes",
        }

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # noqa: ANN202
        active_storage = storage or Storage(default_data_dir())
        active_service = service or ForecastService(active_storage)
        active_auth = auth or AuthManager(active_storage.data_dir)
        app.state.storage = active_storage
        app.state.forecast_service = active_service
        app.state.auth = active_auth
        app.state.mqtt_publisher = active_service.mqtt_publisher
        # MQTT switches must also work when the hourly scheduler is disabled
        # (tests, manual mode); without credentials this is a no-op.
        active_service.start()
        scheduler = Scheduler(active_service) if start_scheduler else None
        app.state.scheduler = scheduler
        if scheduler is not None:
            await scheduler.start()
        try:
            yield
        finally:
            if scheduler is not None:
                await scheduler.stop()
            else:
                active_service.stop()

    app = FastAPI(
        title="SolarSicht",
        version=APP_VERSION,
        description="PV-Ertragsprognose mit Home-Assistant-Anbindung",
        lifespan=lifespan,
    )
    app.state.frontend_dir = Path(frontend_dir) if frontend_dir else _frontend_dir()
    # Last sizing result per site, used by ``/sizing/apply`` without a second
    # network weather fetch.  Only kept in memory; no personal data in logs.
    app.state.sizing_results = {}

    @app.middleware("http")
    async def _authentication_guard(request: Request, call_next):  # noqa: ANN001, ANN202
        """Require a session (or API token) for every protected API route.

        ``/api/health`` and ``/api/auth/*`` stay reachable so monitoring,
        login and the first-run setup work.  In the Home-Assistant add-on and
        with ``SOLARSICHT_AUTH=off`` the manager reports that authentication
        is not required at all.
        """

        path = request.url.path
        is_api = path == "/api" or path.startswith("/api/")
        is_public = path == "/api/health" or path.startswith("/api/auth/")
        if is_api and not is_public:
            manager: AuthManager | None = getattr(request.app.state, "auth", None)
            if manager is not None and manager.authentication_required(request):
                authenticated = manager.request_authenticated(request)
                # Loxone's virtual HTTP input cannot send headers, therefore
                # the documented endpoint additionally accepts the normal
                # API token as a query parameter.
                if (
                    not authenticated
                    and path == "/api/loxone"
                    and manager.verify_api_token(request.query_params.get("token"))
                ):
                    authenticated = True
                if not authenticated:
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "Nicht angemeldet."},
                    )
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def _request_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": _validation_message(exc.errors())},
        )

    # ------------------------------------------------------------------
    # authentication endpoints
    # ------------------------------------------------------------------
    @app.get("/api/auth/status")
    async def auth_status(request: Request) -> dict[str, Any]:
        return request.app.state.auth.status(request)

    @app.post("/api/auth/login")
    async def auth_login(request: Request, payload: LoginRequest) -> Response:
        manager: AuthManager = request.app.state.auth
        if not manager.enabled(request):
            raise HTTPException(
                400,
                detail=(
                    "Der Login ist nicht aktiv. Im Add-on schützt Home Assistant "
                    "den Zugriff; bei SOLARSICHT_AUTH=off ist der Login deaktiviert."
                ),
            )
        ip = client_ip(request)
        wait = manager.locked_seconds(ip)
        if wait:
            raise HTTPException(
                429,
                detail=f"Zu viele Fehlversuche. Bitte in {wait} Sekunden erneut versuchen.",
                headers={"Retry-After": str(wait)},
            )
        if not manager.verify_password(payload.password):
            manager.record_failure(ip)
            raise HTTPException(401, detail="Das Passwort ist falsch.")
        manager.reset_failures(ip)
        response = JSONResponse(
            {
                "ok": True,
                "enabled": True,
                "authenticated": True,
                "setup_required": False,
            }
        )
        _set_session_cookie(response, manager, request, remember=payload.remember)
        return response

    @app.post("/api/auth/logout")
    async def auth_logout() -> Response:
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.post("/api/auth/setup")
    async def auth_setup(request: Request, payload: SetupRequest) -> Response:
        manager: AuthManager = request.app.state.auth
        if manager.auth_disabled():
            raise HTTPException(
                400, detail="Der Login ist per SOLARSICHT_AUTH=off deaktiviert."
            )
        if manager.addon_mode(request):
            raise HTTPException(
                400,
                detail="Im Home-Assistant-Add-on ist kein Login nötig; Home Assistant schützt den Zugriff.",
            )
        if not manager.setup_required(request):
            raise HTTPException(
                409, detail="Es ist bereits ein Passwort gesetzt."
            )
        manager.set_password(payload.password)
        response = JSONResponse(
            {
                "ok": True,
                "enabled": True,
                "authenticated": True,
                "setup_required": False,
            }
        )
        _set_session_cookie(response, manager, request, remember=False)
        return response

    @app.post("/api/auth/change")
    async def auth_change(request: Request, payload: ChangePasswordRequest) -> dict[str, Any]:
        manager = _require_login_manager(request)
        if not manager.verify_password(payload.old):
            # 400 statt 401: Die Session ist gültig, nur die alte Eingabe war
            # falsch. Ein 401 würde im Frontend fälschlich zum Logout führen.
            raise HTTPException(400, detail="Das aktuelle Passwort ist falsch.")
        manager.set_password(payload.new)
        return {
            "ok": True,
            "enabled": True,
            "authenticated": True,
            "setup_required": False,
        }

    @app.get("/api/auth/tokens")
    async def auth_tokens(request: Request) -> dict[str, Any]:
        manager = _require_login_manager(request)
        return {"tokens": manager.list_tokens()}

    @app.post("/api/auth/tokens")
    async def auth_create_token(request: Request, payload: TokenRequest) -> dict[str, Any]:
        manager = _require_login_manager(request)
        record, raw = manager.create_token(payload.name)
        return {**record, "token": raw}

    @app.delete("/api/auth/tokens/{token_id}")
    async def auth_delete_token(token_id: str, request: Request) -> dict[str, Any]:
        manager = _require_login_manager(request)
        if not manager.delete_token(token_id):
            raise HTTPException(404, detail="API-Token nicht gefunden.")
        return {"ok": True}

    @app.get("/api/health")
    async def health(request: Request) -> dict[str, Any]:
        return {
            "status": "ok",
            "app": "SolarSicht",
            "version": APP_VERSION,
            "time": datetime.now(timezone.utc).isoformat(),
            "ha_configured": ha_client.configured(),
            "data_dir": str(request.app.state.storage.data_dir),
        }

    @app.get("/api/ha/entities")
    async def ha_entities(kind: str = Query("irradiance")) -> dict[str, Any]:
        """HA entity picker for the local weather station.

        ``kind=irradiance`` only offers sensors with ``device_class:
        irradiance`` or a W/m² unit.  ``kind=temperature`` offers temperature
        sensors.  A missing HA connection returns an empty list instead of an
        error, so the settings dialog stays usable.
        """

        states = ha_client.get_states()
        if states is None:
            return {"available": False, "kind": kind, "entities": []}
        normalized_kind = str(kind or "irradiance").strip().lower()
        result: list[dict[str, Any]] = []
        for state in states:
            entity_id = str(state.get("entity_id") or "")
            if not entity_id:
                continue
            attributes = state.get("attributes")
            if not isinstance(attributes, dict):
                attributes = {}
            device_class = str(attributes.get("device_class") or "").lower()
            unit = str(attributes.get("unit_of_measurement") or "").strip()
            unit_key = unit.replace(" ", "").lower().replace("²", "2")
            if normalized_kind == "irradiance":
                if device_class != "irradiance" and unit_key not in {
                    "w/m2",
                    "wm-2",
                    "kw/m2",
                }:
                    continue
            elif normalized_kind == "temperature":
                if device_class != "temperature" and unit not in {"°C", "°F", "K"}:
                    continue
            else:
                continue
            result.append(
                {
                    "entity_id": entity_id,
                    "name": str(
                        attributes.get("friendly_name")
                        or state.get("name")
                        or entity_id
                    ),
                    "unit": unit,
                    "device_class": device_class or None,
                    "state": state.get("state"),
                }
            )
        result.sort(key=lambda item: (item["name"].lower(), item["entity_id"]))
        return {"available": True, "kind": normalized_kind, "entities": result}

    @app.get("/api/legal")
    async def get_legal(request: Request) -> dict[str, Any]:
        """Return the current liability-notice version and stored consent."""

        return _legal_state(request.app.state.storage)

    @app.post("/api/legal")
    async def post_legal(
        request: Request, payload: LegalRequest = Body(...)
    ) -> dict[str, Any]:
        """Store the user's consent (version + timestamp) in DATA_DIR."""

        if not payload.accepted:
            raise HTTPException(
                400,
                detail="Ohne Zustimmung kann SolarSicht nicht weiter verwendet werden.",
            )
        return _save_legal_state(request.app.state.storage, payload.version)

    @app.get("/api/site")
    async def get_site(request: Request) -> dict[str, Any]:
        return _site_payload(request.app.state.storage.get_site())

    @app.get("/api/site/strings/check")
    async def strings_check(request: Request) -> dict[str, Any]:
        """Electrical check per MPPT (cold Voc, hot Vmp, currents)."""

        site = request.app.state.storage.get_site()
        return check_site_strings(site)

    @app.put("/api/site")
    async def put_site(request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
        raw = payload
        if isinstance(raw, dict) and "site" in raw and "inverters" not in raw:
            raw = raw["site"]
        if isinstance(raw, dict):
            try:
                existing = request.app.state.storage.get_site()
            except Exception:  # noqa: BLE001 - first save has no stored site
                existing = None
            if existing is not None:
                _check_site_version(request.headers.get("x-solarsicht-site-version"), existing)
                raw = _preserve_ha_fields(raw, existing)
                raw = _merge_planner(raw, existing)
        site = _validate_site(raw)
        saved = request.app.state.storage.save_site(site)
        request.app.state.forecast_service.update_victron(saved)
        request.app.state.forecast_service.publish_snow_states(saved)
        return _site_payload(saved)

    # ------------------------------------------------------------------
    # planning demand (Etappe E0/E1)
    # ------------------------------------------------------------------
    @app.get("/api/planning/defaults")
    async def get_planning_defaults(
        country: str = Query("AT", max_length=2),
        year: int = Query(2026, ge=2020, le=2100),
    ) -> dict[str, Any]:
        """Country defaults with source, year and licence."""

        return planning_defaults(country.upper(), year)

    @app.get("/api/site/energy")
    async def get_site_energy(request: Request) -> dict[str, Any]:
        site = request.app.state.storage.get_site()
        state = _energy_state(site)
        return {
            "energy": state["energy"].model_dump(mode="json"),
            "battery": state["battery"].model_dump(mode="json"),
            "country": state["country"],
            "defaults": state["defaults"],
            "stored": site.energy is not None,
        }

    @app.put("/api/site/energy")
    async def put_site_energy(
        request: Request, payload: dict[str, Any] = Body(...)
    ) -> dict[str, Any]:
        """Partially update demand and battery; nested fields are merged."""

        storage = request.app.state.storage
        site = storage.get_site()
        country = _current_country(site)
        current = site.energy or EnergyDemand.model_validate(energy_defaults(country))
        current_battery = site.battery or BatteryConfig.model_validate(battery_defaults(country))

        incoming = payload if isinstance(payload, dict) else {}
        energy_patch = incoming.get("energy") if isinstance(incoming.get("energy"), dict) else {
            key: value for key, value in incoming.items() if key not in ("battery",)
        }
        battery_patch = incoming.get("battery") if isinstance(incoming.get("battery"), dict) else None

        base = current.model_dump(mode="json")
        merged = _deep_merge(base, energy_patch)
        target_country = str(merged.get("country") or country).upper()
        if target_country not in ("AT", "DE"):
            raise HTTPException(422, detail="Unbekanntes Land. Erlaubt sind AT und DE.")
        # If the country changes and the caller did not send a tariff block,
        # apply the new country defaults so the user does not keep AT prices in DE.
        if target_country != country:
            values = country_defaults(target_country)
            if "tariff" not in energy_patch:
                merged["tariff"] = {
                    **(merged.get("tariff") or {}),
                    "country": target_country,
                    "retail_ct_kwh": values["retail_ct_kwh"],
                    "feed_in_ct_kwh": values["feed_in_ct_kwh"],
                    "feed_in_type": values["feed_in_type"],
                    "price_escalation_pct": values["price_escalation_pct"],
                    "feed_in_escalation_pct": values["feed_in_escalation_pct"],
                    "fuel_price_escalation_pct": values["fuel_price_escalation_pct"],
                    "dynamic_markup_ct_kwh": values["dynamic_markup_ct_kwh"],
                    "dynamic_vat_pct": values["dynamic_vat_pct"],
                    "dynamic_grid_fees_ct_kwh": values["dynamic_grid_fees_ct_kwh"],
                    "dynamic_base_fee_eur_month": values["dynamic_base_fee_eur_month"],
                    "feed_in_deduction_ct_kwh": values["feed_in_deduction_ct_kwh"],
                }
            # Fuel and hot-water prices are country defaults; only overwrite
            # them when the caller did not send the whole block.
            if "ev" not in energy_patch:
                ev_block = {**(merged.get("ev") or {})}
                fuel = str(ev_block.get("fuel") or "diesel")
                ev_block["fuel_price_eur_per_l"] = (
                    values["fuel_petrol_eur_l"] if fuel == "petrol" else values["fuel_diesel_eur_l"]
                )
                merged["ev"] = ev_block
            if "hot_water" not in energy_patch:
                hot_water_block = {**(merged.get("hot_water") or {})}
                hot_water_block.update(
                    {
                        "pellets_price_eur_t": values["pellets_eur_t"],
                        "woodchips_price_eur_srm": values["woodchips_eur_srm"],
                        "logwood_price_eur_rm": values["logwood_eur_rm"],
                        "oil_price_eur_l": values["oil_eur_l"],
                        "gas_price_eur_kwh": values["gas_eur_kwh"],
                        "district_price_eur_kwh": values["district_eur_kwh"],
                    }
                )
                merged["hot_water"] = hot_water_block
        merged["tariff"] = {**(merged.get("tariff") or {}), "country": target_country}
        merged["country"] = target_country
        try:
            energy = EnergyDemand.model_validate(merged)
        except ValidationError as exc:
            raise HTTPException(422, detail=_validation_message(exc.errors())) from exc

        battery = current_battery
        if battery_patch is not None:
            try:
                battery = BatteryConfig.model_validate(
                    _deep_merge(current_battery.model_dump(mode="json"), battery_patch)
                )
            except ValidationError as exc:
                raise HTTPException(422, detail=_validation_message(exc.errors())) from exc
        elif target_country != country and current_battery.capacity_kwh == 0:
            battery = BatteryConfig.model_validate(battery_defaults(target_country))

        site.energy = energy
        site.battery = battery
        saved = storage.save_site(site)
        return {
            "energy": saved.energy.model_dump(mode="json") if saved.energy else None,
            "battery": saved.battery.model_dump(mode="json") if saved.battery else None,
            "country": target_country,
            "defaults": planning_defaults(target_country),
            "stored": True,
        }

    @app.post("/api/quickcheck")
    async def quick_check(
        request: Request,
        payload: QuickCheckRequest | None = Body(default=None),
    ) -> dict[str, Any]:
        """Schnellcheck: grobe PV-Abschätzung am Standort der Anlage (speichert nichts)."""

        storage = request.app.state.storage
        site = storage.get_site()
        try:
            return await asyncio.to_thread(
                run_quick_check,
                site,
                payload or QuickCheckRequest(),
                data_dir=str(storage.data_dir),
            )
        except Exception as exc:  # noqa: BLE001 - reported to the UI
            LOGGER.exception("Schnellcheck fehlgeschlagen")
            raise HTTPException(
                503, detail=f"Schnellcheck konnte nicht berechnet werden: {exc}"
            ) from exc

    @app.post("/api/site/sizing/simulate")
    async def sizing_simulate(
        request: Request,
        payload: SizingSimulateRequest | None = Body(default=None),
    ) -> dict[str, Any]:
        """Run the hourly planning simulation (backend, not browser)."""

        storage = request.app.state.storage
        site = storage.get_site()
        # The planner state may be unsaved.  Work on a deep copy so that a
        # simulation never modifies (or persists) the stored site.
        planner_override = bool(
            payload is not None
            and (
                payload.planner is not None
                or payload.surfaces is not None
                or payload.module_types is not None
                or payload.roof_parts is not None
            )
        )
        if (
            planner_override
            or (payload is not None and payload.energy is not None)
            or (payload is not None and payload.battery is not None)
        ):
            site = site.model_copy(deep=True)
        if planner_override and payload is not None:
            if payload.planner is not None:
                site.planner = payload.planner.model_copy(deep=True)
            if payload.surfaces is not None:
                site.planner.surfaces = [
                    item.model_copy(deep=True) for item in payload.surfaces
                ]
            if payload.module_types is not None:
                site.planner.module_types = [
                    item.model_copy(deep=True) for item in payload.module_types
                ]
            if payload.roof_parts is not None:
                site.planner.roof_parts = [
                    item.model_copy(deep=True) for item in payload.roof_parts
                ]
        if payload is not None and payload.energy is not None:
            site.energy = payload.energy
        if payload is not None and payload.battery is not None:
            site.battery = payload.battery
        try:
            result = await asyncio.to_thread(
                simulate_sizing,
                site,
                data_dir=str(storage.data_dir),
                include_timeseries=bool(payload.include_timeseries if payload else False),
                refresh_weather=bool(payload.refresh_weather if payload else False),
                roof_limit=bool(payload.roof_limit if payload else True),
            )
        except Exception as exc:  # noqa: BLE001 - reported to the UI
            LOGGER.exception("Planungs-Simulation fehlgeschlagen")
            raise HTTPException(
                503, detail=f"Simulation konnte nicht berechnet werden: {exc}"
            ) from exc
        if planner_override:
            inputs = result.setdefault("inputs", {})
            inputs["planner_source"] = "request"
            inputs["planner_surfaces"] = sum(
                1
                for surface in site.planner.surfaces
                if planner_surface_kwp(
                    surface, site.planner.module_types, site.planner.roof_parts
                ) > 0
            )
        if payload is not None and payload.inverter is not None:
            result.setdefault("inputs", {})["selected_inverter"] = {
                "id": payload.inverter.id,
                "name": payload.inverter.name,
                "ac_power_kw": payload.inverter.ac_power_kw,
                "template_id": payload.inverter.template_id,
            }
        # Only roof-limited results are the basis for "apply" (max kWp check).
        if payload is None or payload.roof_limit:
            request.app.state.sizing_results[site.id] = result
        return result

    @app.post("/api/site/planner/compare-layouts")
    async def planner_compare_layouts(
        request: Request,
        payload: dict[str, Any] = Body(...),
    ) -> dict[str, Any]:
        """Belegungs-Varianten mit Lastprofil/Akku vergleichen (ändert nichts)."""

        storage = request.app.state.storage
        site = storage.get_site()
        # Der Planer arbeitet mit einem ungespeicherten Entwurf: Planer/Bedarf
        # aus der Anfrage verwenden, wenn mitgeschickt.
        if isinstance(payload, dict) and (payload.get("planner") or payload.get("energy")):
            from .config_model import EnergyDemand as _Energy, PlannerConfig as _Planner  # noqa: PLC0415

            site = site.model_copy(deep=True)
            try:
                if payload.get("planner"):
                    site.planner = _Planner.model_validate(payload["planner"])
                if payload.get("energy"):
                    site.energy = _Energy.model_validate(payload["energy"])
            except Exception as exc:  # noqa: BLE001 - Eingabefehler melden
                raise HTTPException(422, detail=f"Ungültige Planerdaten: {exc}") from exc
        layouts = payload.get("layouts") if isinstance(payload, dict) else None
        if not isinstance(layouts, list) or not layouts or len(layouts) > 6:
            raise HTTPException(422, detail="1–6 Varianten erwartet")
        battery = payload.get("battery_kwh")
        try:
            return await asyncio.to_thread(
                compare_layouts,
                site,
                layouts,
                battery_kwh=None if battery in (None, "") else float(battery),
                data_dir=str(storage.data_dir),
            )
        except Exception as exc:  # noqa: BLE001 - reported to the UI
            LOGGER.exception("Variantenvergleich fehlgeschlagen")
            raise HTTPException(503, detail=f"Vergleich nicht möglich: {exc}") from exc

    @app.post("/api/site/sizing/apply")
    async def sizing_apply(
        request: Request,
        payload: SizingApplyRequest = Body(...),
    ) -> dict[str, Any]:
        """Adopt a variant as planner target and battery configuration."""

        storage = request.app.state.storage
        site = storage.get_site()
        result = getattr(request.app.state, "sizing_results", {}).get(site.id)
        try:
            updated, warnings, suggestion = apply_sizing_result(
                site,
                variant=payload.variant,
                pv_kwp=payload.pv_kwp,
                battery_kwh=payload.battery_kwh,
                surface_ids=payload.surface_ids,
                result_payload=result,
                source=payload.source,
            )
        except Exception as exc:  # noqa: BLE001 - user input / runtime
            LOGGER.exception("Planungs-Variante konnte nicht übernommen werden")
            raise HTTPException(
                422, detail=f"Variante konnte nicht übernommen werden: {exc}"
            ) from exc
        saved = storage.save_site(updated)
        return {
            "applied": True,
            "variant": payload.variant,
            "suggestion": suggestion,
            "warnings": warnings,
            "site": _site_payload(saved),
        }

    # ------------------------------------------------------------------
    # measured-value sources (Victron / Venus OS)
    # ------------------------------------------------------------------
    @app.post("/api/sources/victron/test")
    async def victron_test(
        request: Request, payload: VictronTestRequest
    ) -> dict[str, Any]:
        """Try a connection with the entered settings (10 s discovery)."""

        existing = request.app.state.storage.get_site().sources.victron
        password = payload.password
        if password in (None, "", VICTRON_PASSWORD_MASK):
            password = existing.password
        source = VictronSource(
            enabled=True,
            host=payload.host.strip(),
            port=payload.port,
            username=(payload.username or "").strip() or None,
            password=password or None,
            tls=bool(payload.tls),
        )
        result = await asyncio.to_thread(
            victron.discover_devices, source, timeout=10.0
        )
        if result.get("ok"):
            victron.remember_devices(source, result)
        return result

    @app.post("/api/sources/local/test")
    async def local_source_test(payload: LocalInverterSource) -> dict[str, Any]:
        """Wechselrichter direkt im Heimnetz einmal lesen (nur lesend)."""

        try:
            return await asyncio.to_thread(local_sources.test_source, payload)
        except local_sources.LocalSourceError as exc:
            return {"ok": False, "error": str(exc)}

    @app.get("/api/sources/local/discover")
    async def local_source_discover(hint: str | None = None) -> dict[str, Any]:
        """Solarman-Sticks im Heimnetz suchen (nur Abfrage, ca. 3 s)."""

        hints = [hint] if hint else []
        sticks = await asyncio.to_thread(local_sources.discover_solarman, hints)
        return {"sticks": sticks}

    @app.get("/api/sources/local/status")
    async def local_source_status(request: Request) -> dict[str, Any]:
        site = request.app.state.storage.get_site()
        poller = request.app.state.forecast_service.local
        result: dict[str, Any] = {}
        for inverter in site.inverters:
            if inverter.local_source is None:
                continue
            latest = poller.latest(inverter.id)
            result[inverter.id] = {
                "time": latest[0].isoformat() if latest else None,
                "values": latest[1] if latest else None,
                "error": poller.last_error(inverter.id),
            }
        return {"inverters": result}

    @app.get("/api/sources/victron/devices")
    async def victron_devices(request: Request) -> dict[str, Any]:
        """Return the devices of the saved Victron connection."""

        source = request.app.state.storage.get_site().sources.victron
        if not source.configured:
            return {
                "ok": False,
                "portal_id": None,
                "devices": [],
                "error": "Victron ist nicht aktiviert oder es fehlt die Adresse.",
                "cached": False,
            }
        reader = request.app.state.forecast_service.victron
        devices = reader.devices()
        if devices:
            return {
                "ok": True,
                "portal_id": reader.portal_id,
                "devices": devices,
                "error": None,
                "cached": True,
            }
        cached = victron.cached_devices(source)
        if cached is not None:
            return {**cached, "cached": True}
        result = await asyncio.to_thread(victron.discover_devices, source, timeout=10.0)
        return {**result, "cached": False}

    # ------------------------------------------------------------------
    # shading detection from measured MPPT power (suggestions only)
    # ------------------------------------------------------------------
    def _shading_payload(request: Request) -> dict[str, Any]:
        payload = request.app.state.storage.get_shading_detect()
        if payload is None:
            payload = {"generated_at": None, "samples_days": 0, "mppts": {}}
        return payload

    @app.get("/api/shading/detect")
    async def get_shading_detect(request: Request) -> dict[str, Any]:
        return _shading_payload(request)

    @app.post("/api/shading/detect/run")
    async def run_shading_detect(request: Request) -> dict[str, Any]:
        service = request.app.state.forecast_service
        site = request.app.state.storage.get_site()
        await asyncio.to_thread(service.collect_mppt_samples, site)
        return await asyncio.to_thread(service.run_shading_detect, site)

    def _find_mppt(site: Any, mppt_id: str) -> Any:
        for inverter in site.inverters:
            for mppt in inverter.mppts:
                if mppt.id == mppt_id:
                    return mppt
        raise HTTPException(404, detail="MPPT nicht gefunden.")

    @app.post("/api/shading/detect/{mppt_id}/apply")
    async def apply_shading_detect(
        request: Request, mppt_id: str, payload: dict[str, Any] = Body(default={})
    ) -> dict[str, Any]:
        storage = request.app.state.storage
        detect = _shading_payload(request)
        result = (detect.get("mppts") or {}).get(mppt_id)
        if not result:
            raise HTTPException(404, detail="Für diesen MPPT liegt kein Vorschlag vor.")
        use_obstacles = bool(payload.get("obstacles", True))
        use_grid = bool(payload.get("grid", True))
        site = storage.get_site()
        mppt = _find_mppt(site, mppt_id)
        shade_detect.apply_to_mppt(mppt, result, obstacles=use_obstacles, grid=use_grid)
        saved = storage.save_site(_validate_site(site.model_dump(mode="json")))
        result["is_new"] = shade_detect.is_new(result, _find_mppt(saved, mppt_id))
        result["dismissed"] = False
        detect["mppts"][mppt_id] = result
        storage.save_shading_detect(detect)
        service = request.app.state.forecast_service
        await asyncio.to_thread(service.publish_shading_state, saved, detect)
        return {"site": _site_payload(saved), "detect": detect}

    @app.post("/api/shading/detect/{mppt_id}/dismiss")
    async def dismiss_shading_detect(request: Request, mppt_id: str) -> dict[str, Any]:
        storage = request.app.state.storage
        detect = _shading_payload(request)
        result = (detect.get("mppts") or {}).get(mppt_id)
        if not result:
            raise HTTPException(404, detail="Für diesen MPPT liegt kein Vorschlag vor.")
        result["dismissed"] = True
        storage.save_shading_detect(detect)
        site = storage.get_site()
        service = request.app.state.forecast_service
        await asyncio.to_thread(service.publish_shading_state, site, detect)
        return detect

    @app.post("/api/site/horizon/auto")
    async def auto_horizon(request: Request) -> dict[str, Any]:
        """Load the terrain horizon from PVGIS (never saved automatically)."""

        site = request.app.state.storage.get_site()
        try:
            horizon = await asyncio.to_thread(
                fetch_pvgis_horizon, site.latitude, site.longitude
            )
        except HorizonError as exc:
            raise HTTPException(502, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - unexpected network/parse error
            LOGGER.exception("Geländehorizont konnte nicht geladen werden")
            raise HTTPException(
                502,
                detail=f"Geländehorizont konnte nicht geladen werden: {exc}",
            ) from exc
        return {"horizon": horizon}

    # ------------------------------------------------------------------
    # site planner (OpenStreetMap + roof/module planning)
    # ------------------------------------------------------------------
    @app.get("/api/tiles/{layer}/{z}/{x}/{y}")
    async def map_tile(request: Request, layer: str, z: int, x: int, y: int) -> Response:
        """Caching tile proxy (OSM blocks referer-less requests from HA panels)."""

        cache_dir = Path(request.app.state.storage.data_dir) / "tiles"
        try:
            content, media_type = await asyncio.to_thread(get_tile, cache_dir, layer, z, x, y)
        except TileError as exc:
            raise HTTPException(404, detail=str(exc)) from exc
        return Response(
            content=content,
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=604800"},
        )

    @app.post("/api/site/osm/buildings")
    async def osm_buildings(
        request: Request,
        payload: OsmBuildingsRequest | None = Body(default=None),
    ) -> dict[str, Any]:
        """Load buildings/trees/woods from Overpass – only on this request."""

        site = request.app.state.storage.get_site()
        radius = payload.radius_m if payload is not None else 120
        try:
            lat = payload.latitude if payload is not None and payload.latitude is not None else site.latitude
            lon = payload.longitude if payload is not None and payload.longitude is not None else site.longitude
            result = await asyncio.to_thread(fetch_osm_buildings, lat, lon, radius)
        except OsmError as exc:
            raise HTTPException(502, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - unexpected network/parse error
            LOGGER.exception("OpenStreetMap-Daten konnten nicht geladen werden")
            raise HTTPException(
                502,
                detail=f"OpenStreetMap-Daten konnten nicht geladen werden: {exc}",
            ) from exc
        # Explicitly not stored: the response is a proposal for the planner.
        return result

    @app.post("/api/site/planner/apply")
    async def planner_apply(
        request: Request,
        payload: PlannerApplyRequest | None = Body(default=None),
    ) -> dict[str, Any]:
        """Preview or confirm transferring planner surfaces to MPPTs.

        Without ``confirm`` the endpoint only describes the change.  The
        confirmed call is the only place where the planner overwrites MPPT
        power/orientation – never automatically.
        """

        storage = request.app.state.storage
        site = storage.get_site()
        confirm = (
            payload.confirm
            if payload is not None and payload.confirm is not None
            else True
        )
        if not confirm:
            preview = planner_apply_preview(
                site,
                payload.strings if payload else None,
                payload.inputs if payload else None,
            )
            return {"applied": False, **preview}
        updated, warnings, preview = apply_planner_to_site(
            site,
            payload.strings if payload else None,
            payload.inputs if payload else None,
        )
        saved = storage.save_site(updated)
        request.app.state.forecast_service.publish_snow_states(saved)
        return {
            "applied": True,
            **preview,
            "warnings": warnings,
            "site": _site_payload(saved),
        }

    @app.post("/api/site/planner/obstacles")
    async def planner_obstacles(
        request: Request,
        payload: PlannerObstaclesRequest | None = Body(default=None),
    ) -> dict[str, Any]:
        """Calculate obstacle proposals from the saved planner (no saving)."""

        site = request.app.state.storage.get_site()
        features = payload.features if payload is not None else None
        try:
            return await asyncio.to_thread(
                propose_obstacles, site, features=features
            )
        except PlannerError as exc:
            raise HTTPException(422, detail=str(exc)) from exc
        except Exception as exc:  # noqa: BLE001 - unexpected geometry error
            LOGGER.exception("Hindernisse aus dem Planer konnten nicht berechnet werden")
            raise HTTPException(
                422,
                detail=f"Hindernisse konnten nicht berechnet werden: {exc}",
            ) from exc

    @app.post("/api/site/new")
    async def create_site(
        request: Request, payload: NewSiteRequest = Body(...)
    ) -> dict[str, Any]:
        """Create the first-start configuration (example or empty planning site)."""

        storage = request.app.state.storage
        if payload.mode == "example":
            example = storage._load_example()  # noqa: SLF001 - shared loader
            saved = storage.save_site(example)
        else:
            default_modules = [
                PlannerModuleType(
                    id="module_austa_410",
                    name="Austa AU410-27V-MH",
                    wp=410,
                    width_m=1.134,
                    height_m=1.722,
                    voc_v=37.45,
                    vmp_v=31.46,
                    isc_a=13.85,
                    imp_a=13.04,
                    tc_voc_pct_per_k=-0.28,
                    max_system_voltage_v=1500,
                ),
                PlannerModuleType(
                    id="module_410",
                    name="410 Wp · typisch, bitte Datenblatt prüfen",
                    wp=410,
                    width_m=1.13,
                    height_m=1.72,
                    voc_v=37.0,
                    vmp_v=31.0,
                    isc_a=14.0,
                    imp_a=13.3,
                ),
                PlannerModuleType(
                    id="module_450",
                    name="450 Wp · typisch, bitte Datenblatt prüfen",
                    wp=450,
                    width_m=1.13,
                    height_m=1.9,
                    voc_v=41.0,
                    vmp_v=34.4,
                    isc_a=14.0,
                    imp_a=13.1,
                ),
            ]
            site = Site(
                id=f"site_{uuid.uuid4().hex[:8]}",
                name=payload.name,
                latitude=payload.latitude,
                longitude=payload.longitude,
                elevation=payload.elevation,
                timezone=payload.timezone,
                inverters=[
                    Inverter(
                        id=f"inv_{uuid.uuid4().hex[:8]}",
                        name="Wechselrichter (Platzhalter)",
                        ac_power_kw=10.0,
                        mppts=[],
                    )
                ],
                planner=PlannerConfig(module_types=default_modules),
            )
            saved = storage.save_site(site)
        request.app.state.forecast_service.update_victron(saved)
        return _site_payload(saved)

    @app.post("/api/site/planner/inverter")
    async def planner_create_inverter(
        request: Request, payload: PlannerInverterRequest = Body(...)
    ) -> dict[str, Any]:
        """Create an inverter directly from the planner.

        With template data the matching MPPTs are created as well; without it
        the inverter starts empty, as before.
        """

        storage = request.app.state.storage
        site = storage.get_site()
        inverter_index = len(site.inverters) + 1
        name = payload.name.strip() or f"Wechselrichter {inverter_index}"
        mppt_templates = payload.mppts
        mppt_count = len(mppt_templates)
        mppt_power = (
            round(float(payload.ac_power_kw) / mppt_count, 3)
            if mppt_count
            else 0.0
        )
        mppts: list[Mppt] = []
        for index, template in enumerate(mppt_templates, start=1):
            mppts.append(
                Mppt(
                    id=f"mppt_{uuid.uuid4().hex[:8]}",
                    name=f"WR {inverter_index} · MPPT {index}",
                    tilt=30.0,
                    azimuth=180.0,
                    power_kwp=max(0.1, mppt_power),
                    input_count=template.input_count,
                    max_input_current_a=template.max_input_current_a,
                    max_short_circuit_current_a=template.max_short_circuit_current_a,
                )
            )
        inverter = Inverter(
            id=f"inv_{uuid.uuid4().hex[:8]}",
            name=name,
            ac_power_kw=float(payload.ac_power_kw),
            max_dc_voltage_v=payload.max_dc_voltage_v,
            mppt_min_v=payload.mppt_min_v,
            mppt_max_v=payload.mppt_max_v,
            start_voltage_v=payload.start_voltage_v,
            max_input_current_a=(
                mppt_templates[0].max_input_current_a if mppt_templates else None
            ),
            max_short_circuit_current_a=(
                mppt_templates[0].max_short_circuit_current_a
                if mppt_templates
                else None
            ),
            inputs_per_mppt=payload.inputs_per_mppt,
            template_id=payload.template_id,
            mppts=mppts,
        )
        site.inverters.append(inverter)
        saved = storage.save_site(site)
        request.app.state.forecast_service.update_victron(saved)
        return {
            "inverter": inverter.model_dump(mode="json"),
            "site": _site_payload(saved),
        }

    @app.post("/api/site/planner/mppt")
    async def planner_create_mppt(
        request: Request, payload: PlannerMpptRequest = Body(...)
    ) -> dict[str, Any]:
        """Create an MPPT from one planner surface (orientation, tilt, kWp)."""

        storage = request.app.state.storage
        site = storage.get_site()
        surface = next(
            (item for item in site.planner.surfaces if item.id == payload.surface_id),
            None,
        )
        if surface is None:
            raise HTTPException(
                404, detail=f"Unbekannte Planer-Fläche: {payload.surface_id}"
            )
        if payload.inverter_id:
            inverter = next(
                (item for item in site.inverters if item.id == payload.inverter_id),
                None,
            )
            if inverter is None:
                raise HTTPException(
                    404, detail=f"Unbekannter Wechselrichter: {payload.inverter_id}"
                )
        else:
            inverter = site.inverters[0]
        kwp = planner_surface_kwp(
            surface, site.planner.module_types, site.planner.roof_parts
        )
        if kwp <= 0:
            raise HTTPException(
                422,
                detail=(
                    f"Fläche „{surface.name}“ hat keine Module. Bitte zuerst "
                    "Modultyp, Reihen und Spalten in Schritt 4 festlegen."
                ),
            )
        inverter_index = site.inverters.index(inverter) + 1
        inputs: list[StringInput] = []
        if payload.inputs:
            try:
                inputs = [StringInput.model_validate(item) for item in payload.inputs]
            except Exception as exc:  # noqa: BLE001 - user-provided payload
                raise HTTPException(
                    422,
                    detail=f"Ungültige Verschaltung für den neuen MPPT: {exc}",
                ) from exc
        mppt = Mppt(
            id=f"mppt_{uuid.uuid4().hex[:8]}",
            name=(payload.name or "").strip()
            or f"WR {inverter_index} · MPPT {len(inverter.mppts) + 1}",
            tilt=float(surface.tilt),
            azimuth=float(surface.azimuth),
            power_kwp=round(float(kwp), 3),
            inputs=inputs,
            input_count=payload.input_count
            or (len(inputs) if inputs else None),
        )
        inverter.mppts.append(mppt)
        surface.mppt_id = mppt.id
        saved = storage.save_site(site)
        request.app.state.forecast_service.update_victron(saved)
        return {
            "mppt": mppt.model_dump(mode="json"),
            "surface_id": surface.id,
            "site": _site_payload(saved),
        }

    @app.get("/api/site/planner/estimate")
    async def planner_estimate(request: Request) -> dict[str, Any]:
        """Rough annual yield estimate for the planner summary / print view."""

        site = request.app.state.storage.get_site()
        try:
            return await asyncio.to_thread(estimate_planner_yields, site)
        except Exception as exc:  # noqa: BLE001 - pvlib/clearsky data errors
            LOGGER.exception("Jahresertrag-Schätzung fehlgeschlagen")
            raise HTTPException(
                503,
                detail=f"Jahresertrag konnte nicht geschätzt werden: {exc}",
            ) from exc

    @app.post("/api/site/reset/{section}")
    async def reset_site_section(section: str, request: Request) -> dict[str, Any]:
        site = request.app.state.storage.get_site()
        data = site.model_dump(mode="json")
        normalized = section.strip().lower()

        if normalized == "location":
            data.update(
                {
                    "latitude": 48.3,
                    "longitude": 14.3,
                    "elevation": 300.0,
                    "timezone": "Europe/Vienna",
                }
            )
        elif normalized == "inverters":
            inverter = Inverter(
                id="inv_1",
                name="Wechselrichter 1",
                ac_power_kw=10.0,
                mppts=[
                    Mppt(
                        id="mppt_1",
                        name="Dachfläche",
                        tilt=30.0,
                        azimuth=180.0,
                        power_kwp=5.0,
                    )
                ],
            )
            data["inverters"] = [inverter.model_dump(mode="json")]
        elif normalized == "shading":
            data["obstacles"] = []
            for inverter in data.get("inverters", []):
                for mppt in inverter.get("mppts", []):
                    mppt["obstacles"] = []
                    mppt["shading_profile"] = {
                        "mode": "off",
                        "monthly": list(EMPTY_MONTHLY),
                        "grid": copy.deepcopy(EMPTY_GRID),
                    }
        elif normalized == "horizon":
            data["horizon"] = [0.0] * 72
            data["obstacles"] = []
        elif normalized == "snow":
            data.setdefault("model", {})["snow_slide"] = 0.3
            for inverter in data.get("inverters", []):
                for mppt in inverter.get("mppts", []):
                    mppt["snow"] = {"model_enabled": True}
        elif normalized == "modules":
            data.setdefault("model", {})["module_defaults"] = {}
        elif normalized == "losses":
            model = data.setdefault("model", {})
            model.update(
                {
                    "diffuse_model": "perez",
                    "albedo": 0.15,
                    "snow_albedo_enabled": True,
                    "snow_albedo_min_tilt": 60.0,
                    "snow_slide": 0.3,
                    "weather_model": "best_match",
                }
            )
            for inverter in data.get("inverters", []):
                inverter["ac_loss_pct"] = 2.5
        else:
            raise HTTPException(
                404,
                detail=(
                    f"Unbekannter Abschnitt {section!r}. Erlaubt sind: location, "
                    "inverters, shading, horizon, snow, modules, losses."
                ),
            )

        site = Site.model_validate(data)
        saved = request.app.state.storage.save_site(site)
        request.app.state.forecast_service.update_victron(saved)
        request.app.state.forecast_service.publish_snow_states(saved)
        return _site_payload(saved)

    @app.get("/api/forecast")
    async def get_forecast(request: Request) -> dict[str, Any]:
        storage = request.app.state.storage
        site = storage.get_site()
        dates = _window(site)
        latest = await _ensure_latest(
            request.app.state.forecast_service, storage, dates
        )
        archive = storage.get_archive(dates[0], dates[-1])
        return _assemble_forecast(site, latest, archive, storage)

    @app.get("/api/shortterm")
    async def get_shortterm(request: Request) -> dict[str, Any]:
        """Aktuelle 30/60-Minuten-Prognose (Persistenz aus Ist-Leistung)."""

        storage = request.app.state.storage
        site = storage.get_site()
        now = datetime.now(site.tz)
        latest = storage.get_latest_forecast()
        payload = storage.get_shortterm()

        stale = False
        try:
            calculated = pd.Timestamp(payload.get("berechnet_um")) if payload else None
            if calculated is not None and not pd.isna(calculated):
                if calculated.tzinfo is None:
                    calculated = calculated.tz_localize("UTC")
                stale = (
                    pd.Timestamp(now).tz_convert("UTC") - calculated.tz_convert("UTC")
                    > pd.Timedelta(minutes=15)
                )
            elif payload is not None:
                stale = True
        except (TypeError, ValueError):
            stale = True

        if latest is not None and (payload is None or stale):
            try:
                payload = await asyncio.to_thread(
                    request.app.state.forecast_service.refresh_shortterm, site
                )
            except Exception:  # noqa: BLE001 - API must still answer
                LOGGER.exception("Kurzfrist-Prognose konnte nicht berechnet werden")

        if payload is None:
            payload = (
                shortterm.night_payload(site, now=now)
                if not shortterm.is_daytime(site, now)
                else shortterm.empty_payload(site, now=now)
            )
        return payload

    @app.post("/api/forecast/refresh")
    async def refresh_forecast(request: Request) -> dict[str, Any]:
        try:
            scheduler = getattr(request.app.state, "scheduler", None)
            payload = None
            if scheduler is not None:
                # Full cycle: forecast, actual values, comparisons, HA sensors.
                payload = await scheduler.run_once()
            if payload is None:
                payload = await request.app.state.forecast_service.refresh()
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("Manuelle Prognoseberechnung fehlgeschlagen")
            raise HTTPException(
                503, detail=f"Prognose konnte nicht berechnet werden: {exc}"
            ) from exc
        return {
            "status": "ok",
            "site_id": payload.get("site_id"),
            "computed_at": payload.get("computed_at"),
        }

    async def _load_charge_plan(
        app_state: Any, site: Site, *, refresh: bool = False
    ) -> dict[str, Any]:
        """Gespeicherten Ladeplan liefern, bei Bedarf (alt/neuer Tag) neu rechnen."""

        storage = app_state.storage
        if not getattr(site.charge_plan, "enabled", False):
            return {
                "enabled": False,
                "status": "disabled",
                "timezone": site.timezone,
                "hours": [],
                "warnings": [],
                "summary": (
                    "Der Ladeplan ist ausgeschaltet. Öffne „Strompreis & Laden“ "
                    "in der Konfiguration, um ihn einzuschalten."
                ),
            }

        plan = storage.get_charge_plan()
        stale = plan is None
        if plan is not None:
            try:
                generated = pd.Timestamp(plan.get("generated_at"))
                if generated.tzinfo is None:
                    generated = generated.tz_localize("UTC")
                now = pd.Timestamp(datetime.now(site.tz)).tz_convert("UTC")
                age = now - generated.tz_convert("UTC")
                # Ein fehlerhafter Plan darf nicht bei jedem Seitenaufruf einen
                # neuen Preisabruf auslösen; nach 2 Minuten wird es erneut
                # versucht, ein gültiger Plan erst nach 15 Minuten.
                max_age = (
                    pd.Timedelta(minutes=15)
                    if plan.get("status") == "ok"
                    else pd.Timedelta(minutes=2)
                )
                stale = age > max_age
                if generated.tz_convert(site.timezone).date() != now.tz_convert(site.timezone).date():
                    stale = True
            except (TypeError, ValueError):
                stale = True
        if refresh or stale:
            try:
                plan = await asyncio.to_thread(
                    app_state.forecast_service.refresh_charge_plan, site
                )
            except Exception as exc:  # noqa: BLE001 - UI gets a readable state
                LOGGER.exception("Ladeplan konnte nicht berechnet werden")
                return {
                    "enabled": True,
                    "status": "error",
                    "timezone": site.timezone,
                    "hours": [],
                    "warnings": [
                        "Der Ladeplan konnte gerade nicht berechnet werden. "
                        "Bitte versuche es in einigen Minuten erneut."
                    ],
                    "summary": "Ladeplan vorübergehend nicht verfügbar.",
                    "error": str(exc),
                }
        return plan or {
            "enabled": True,
            "status": "unavailable",
            "timezone": site.timezone,
            "hours": [],
            "warnings": ["Noch kein Ladeplan gespeichert."],
            "summary": "Der Ladeplan wird bei der nächsten Prognose berechnet.",
        }

    @app.get("/api/charge-plan")
    async def get_charge_plan(
        request: Request, refresh: bool = Query(False)
    ) -> dict[str, Any]:
        """Tagesplan für dynamischen Tarif, Akku und E-Auto.

        SolarSicht steuert nichts: Die Antwort ist eine Empfehlung.  Der Plan
        wird nach jeder Prognose neu gespeichert und hier höchstens alle
        15 Minuten bzw. auf Wunsch (``?refresh=true``) neu berechnet.
        """

        storage = request.app.state.storage
        site = storage.get_site()
        return await _load_charge_plan(request.app.state, site, refresh=refresh)

    @app.get("/api/loxone")
    async def get_loxone(request: Request) -> Response:
        """Plain-text values for a Loxone virtual HTTP input.

        Authentication works like every other API endpoint; additionally the
        normal API token may be passed as ``?token=`` because a Loxone
        virtual HTTP input cannot set headers.
        """

        storage = request.app.state.storage
        site = storage.get_site()
        dates = _window(site)
        latest = await _ensure_latest(
            request.app.state.forecast_service, storage, dates
        )
        archive = storage.get_archive(dates[0], dates[-1])
        forecast = _assemble_forecast(site, latest, archive, storage)
        charge_plan: dict[str, Any] | None = None
        if getattr(site.charge_plan, "enabled", False):
            try:
                charge_plan = await _load_charge_plan(request.app.state, site)
            except Exception:  # noqa: BLE001 - Prognosewerte trotzdem liefern
                LOGGER.exception("Ladeplan für Loxone nicht verfügbar")
        return Response(
            content=_loxone_text(site, forecast, charge_plan),
            media_type="text/plain; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/eos")
    async def get_eos(request: Request) -> dict[str, Any]:
        """EOS export: the 15-minute rows EOS receives and the last push result."""

        from . import eos_export

        storage = request.app.state.storage
        site = storage.get_site()
        latest = storage.get_latest_forecast() or {}
        series = eos_export.power_series(
            site, latest, None, site.eos.horizon_hours, site.eos.inverter_ids
        )
        return {
            "config": site.eos.model_dump(mode="json"),
            "entity_id": "sensor.solarsicht_pv_prognose_eos",
            "points": len(series),
            "energy_kwh": eos_export.series_energy_kwh(series),
            "forecast": eos_export.ha_forecast_rows(series),
            "last_push": request.app.state.forecast_service.last_eos,
        }

    def _actual_import(request: Request, payload: ActualImportRequest) -> tuple[dict[str, Any], Site]:
        site = request.app.state.storage.get_site()
        known = {inverter.id: inverter.name for inverter in site.inverters}
        for item in payload.mapping:
            if str(item.get("inverter_id") or "") not in known:
                raise HTTPException(400, detail="Unbekannter Wechselrichter in der Zuordnung.")
        try:
            result = actual_import.build(payload.csv, site.tz, payload.mapping, payload.mode)
        except actual_import.ActualImportError as exc:
            raise HTTPException(400, detail=str(exc)) from exc
        today = datetime.now(site.tz).date().isoformat()
        for entry in result["results"]:
            entry["inverter_name"] = known[entry["inverter_id"]]
            if not entry["days"]:
                continue
            existing = request.app.state.storage.get_actuals(entry["days"][0]["date"], entry["days"][-1]["date"])
            for day in entry["days"]:
                day["existing_kwh"] = existing.get((day["date"], entry["inverter_id"]))
                day["today"] = day["date"] == today
        return result, site

    @app.post("/api/actuals/import/preview")
    async def actual_import_preview(request: Request, payload: ActualImportRequest = Body(...)) -> dict[str, Any]:
        """CSV lesen und je Tag die kWh zeigen – schreibt nichts."""

        result, _site = _actual_import(request, payload)
        return result

    @app.post("/api/actuals/import/apply")
    async def actual_import_apply(request: Request, payload: ActualImportRequest = Body(...)) -> dict[str, Any]:
        """Tageserträge aus der CSV als Ist-Werte speichern."""

        result, _site = _actual_import(request, payload)
        if not result["results"]:
            raise HTTPException(400, detail="Bitte mindestens eine Spalte einem Wechselrichter zuordnen.")
        storage = request.app.state.storage
        written = kept = 0
        for entry in result["results"]:
            for day in entry["days"]:
                if day["existing_kwh"] is not None and not payload.overwrite:
                    kept += 1
                    continue
                storage.set_actual(day["date"], entry["inverter_id"], day["kwh"])
                written += 1
        return {"written": written, "kept": kept, "results": result["results"]}

    @app.post("/api/eos/push")
    async def post_eos_push(request: Request) -> dict[str, Any]:
        """Send the latest forecast to EOS now (test button in the UI)."""

        site = request.app.state.storage.get_site()
        if not site.eos.url:
            raise HTTPException(status_code=400, detail="EOS-Adresse nicht eingetragen.")
        service = request.app.state.forecast_service
        test_site = site.model_copy(
            update={"eos": site.eos.model_copy(update={"push_enabled": True})}
        )
        return await asyncio.to_thread(service.push_eos, None, test_site)

    @app.get("/api/evcc")
    async def get_evcc(request: Request) -> list[dict[str, Any]]:
        """Hourly PV power for evcc (custom solar forecast)."""

        storage = request.app.state.storage
        site = storage.get_site()
        dates = _window(site)
        latest = await _ensure_latest(
            request.app.state.forecast_service, storage, dates
        )
        archive = storage.get_archive(dates[0], dates[-1])
        forecast = _assemble_forecast(site, latest, archive, storage)
        return _evcc_forecast(site, forecast, hours=48)

    @app.get("/api/history")
    async def get_history(
        request: Request,
        start: str | None = Query(None),
        end: str | None = Query(None),
    ) -> dict[str, Any]:
        storage = request.app.state.storage
        site = storage.get_site()
        today = _today(site)
        end_day = _parse_day(end, today)
        start_day = _parse_day(start, end_day - timedelta(days=29))
        if start_day > end_day:
            raise HTTPException(422, detail="Der Start darf nicht nach dem Ende liegen.")
        if (end_day - start_day).days > 366:
            raise HTTPException(422, detail="Bitte einen Zeitraum von maximal 366 Tagen wählen.")
        return _assemble_history(storage, site, start_day, end_day)

    @app.get("/api/compare")
    async def get_compare(
        request: Request, days: int = Query(30, ge=1, le=366)
    ) -> dict[str, Any]:
        storage = request.app.state.storage
        site = storage.get_site()
        return _assemble_compare(storage, site, days)

    @app.post("/api/mppt/{mppt_id}/snow")
    async def set_snow(
        mppt_id: str, request: Request, payload: dict[str, Any] = Body(...)
    ) -> dict[str, Any]:
        if "manual" in payload and isinstance(payload["manual"], dict):
            payload = payload["manual"]
        try:
            snow_request = SnowRequest.model_validate(payload)
        except ValidationError as exc:
            raise HTTPException(422, detail=_validation_message(exc.errors())) from exc

        site = request.app.state.storage.get_site()
        try:
            updated = apply_manual_snow(
                site,
                mppt_id,
                active=snow_request.active,
                coverage_pct=snow_request.coverage_pct,
                until=snow_request.until,
            )
        except UnknownMpptError as exc:
            raise HTTPException(404, detail=f"Unbekannter MPPT: {mppt_id}") from exc
        saved = request.app.state.storage.save_site(updated)
        request.app.state.forecast_service.publish_snow_states(saved)
        return _site_payload(saved)

    @app.get("/api/export.xlsx")
    async def export_xlsx(
        request: Request, day: str | None = Query(None, alias="date")
    ) -> Response:
        storage = request.app.state.storage
        site = storage.get_site()
        dates = _window(site)
        selected = _parse_day(day, _today(site))
        if selected not in dates:
            # The export is still allowed, but needs a matching forecast.
            pass
        latest = await _ensure_latest(
            request.app.state.forecast_service, storage, dates
        )
        archive = storage.get_archive(dates[0], dates[-1])
        forecast = _assemble_forecast(site, latest, archive, storage)
        content = _build_workbook(site, forecast, selected.isoformat())
        filename = f"SolarSicht_{selected.isoformat()}.xlsx"
        return Response(
            content=content,
            media_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    # ------------------------------------------------------------------
    # built frontend (must be the last route)
    # ------------------------------------------------------------------
    @app.get("/{full_path:path}", include_in_schema=False)
    async def frontend(full_path: str, request: Request) -> Response:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, detail="Unbekannter API-Endpunkt")
        root = Path(request.app.state.frontend_dir)
        index = root / "index.html"
        if not root.is_dir() or not index.is_file():
            if full_path:
                raise HTTPException(404, detail="Nicht gefunden")
            return HTMLResponse(
                "<html lang='de'><body><h1>SolarSicht</h1>"
                "<p>Das Frontend ist noch nicht gebaut. Bitte <code>npm run build</code> "
                "im Verzeichnis <code>frontend</code> ausführen.</p></body></html>",
                status_code=200,
            )

        candidate = (root / full_path).resolve() if full_path else index
        try:
            candidate.relative_to(root.resolve())
        except ValueError:
            raise HTTPException(404, detail="Nicht gefunden") from None
        if full_path and candidate.is_file():
            headers = {}
            if full_path.startswith("assets/"):
                headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return FileResponse(candidate, headers=headers)

        # SPA / ingress fallback: serve index with a correct <base href>.
        html = index.read_text(encoding="utf-8")
        prefix = (request.headers.get("x-ingress-path") or "").strip()
        if prefix:
            prefix = "/" + prefix.strip("/")
            base_href = prefix + "/"
        else:
            base_href = "./"
        if "<base " not in html.lower():
            import re

            html = re.sub(
                r"<head(\s[^>]*)?>",
                lambda match: f'{match.group(0)}\n    <base href="{base_href}">',
                html,
                count=1,
                flags=re.IGNORECASE,
            )
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    return app


app = create_app()

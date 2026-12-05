"""Validated Open-Meteo model identifiers and their practical limits.

Open-Meteo rejects unknown ``models`` values with HTTP 400.  Keeping the
catalogue in one place means the API, the configuration migration and the
evaluation tool always agree.  The forecast lengths are the ones published on
open-meteo.com (checked 2026-11-28); short-range models are topped up with
``icon_seamless`` so SolarSicht keeps its complete 7-day preview.

Only models that are useful in Austria/Germany are offered.  ``best_match`` is
Open-Meteo's automatic blend and the safe default.
"""

from __future__ import annotations

from typing import Any

# The order is also the order of the selection in the frontend.
WEATHER_MODEL_DETAILS: dict[str, dict[str, Any]] = {
    "best_match": {
        "label": "Best Match (automatisch)",
        "resolution": "je nach Region 1–11 km",
        "horizon_days": 16,
        "description": (
            "Open-Meteo wählt automatisch das passende Modell. Für den "
            "Alltag die robusteste Wahl."
        ),
        "short_range": False,
    },
    "icon_d2": {
        "label": "DWD ICON-D2",
        "resolution": "2,2 km (Deutschland/Alpenraum)",
        "horizon_days": 2,
        "description": (
            "Sehr fein für die nächsten zwei Tage, danach füllt SolarSicht "
            "nahtlos mit ICON-Seamless auf."
        ),
        "short_range": True,
    },
    "icon_eu": {
        "label": "DWD ICON-EU",
        "resolution": "7 km (Europa)",
        "horizon_days": 5,
        "description": (
            "Guter Kompromiss für Mitteleuropa mit fünf Tagen Vorschau."
        ),
        "short_range": False,
    },
    "icon_seamless": {
        "label": "DWD ICON-Seamless",
        "resolution": "2–11 km, nahtlos kombiniert",
        "horizon_days": 7,
        "description": (
            "Kombiniert ICON-D2, ICON-EU und ICON-Global ohne Sprung an den "
            "Modellgrenzen."
        ),
        "short_range": False,
    },
    "ecmwf_ifs025": {
        "label": "ECMWF IFS 0,25°",
        "resolution": "25 km (global)",
        "horizon_days": 15,
        "description": (
            "Das europäische Globalmodell: längere Vorschau, gröbere "
            "Auflösung als die ICON-Regionalmodelle."
        ),
        "short_range": False,
    },
    "geosphere_claef_austria": {
        "label": "GeoSphere C-LAEF Österreich",
        "resolution": "1 km (Österreich/Alpenraum)",
        "horizon_days": 3,
        "description": (
            "Das feinste Modell für Österreich (rund 2,5 Tage). Danach wird "
            "mit ICON-Seamless aufgefüllt."
        ),
        "short_range": True,
    },
}

VALID_WEATHER_MODELS: tuple[str, ...] = tuple(WEATHER_MODEL_DETAILS)

# Old configurations and old frontend values.
LEGACY_WEATHER_MODELS: dict[str, str] = {
    "ecmwf": "ecmwf_ifs025",
    "ecmwf_ifs": "ecmwf_ifs025",
    "geosphere_arome_austria": "geosphere_claef_austria",
    "geosphere_seamless": "geosphere_claef_austria",
}

SHORT_RANGE_WEATHER_MODELS = frozenset(
    model for model, details in WEATHER_MODEL_DETAILS.items() if details["short_range"]
)
DEFAULT_WEATHER_MODEL = "best_match"
WEATHER_MODEL_FALLBACK = "icon_seamless"


def normalize_weather_model(value: Any) -> str:
    """Return a valid model id, migrating old values and invalid input."""

    text = str(value or "").strip()
    if text in VALID_WEATHER_MODELS:
        return text
    mapped = LEGACY_WEATHER_MODELS.get(text)
    if mapped in VALID_WEATHER_MODELS:
        return mapped
    return DEFAULT_WEATHER_MODEL


def weather_model_details(model: str) -> dict[str, Any]:
    return dict(WEATHER_MODEL_DETAILS[normalize_weather_model(model)])

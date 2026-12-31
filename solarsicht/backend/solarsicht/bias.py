"""Self-learning correction from the plant's own measurements (Ist/Prognose).

Optional (``site.model.bias_learning``).  The weather models make the same
mistakes again and again in the same weather situation, e.g. they dissolve a
winter high-fog layer far too early.  This module compares the forecast of
the last days with the measured daily yield and derives one factor per
weather class.  The factor scales the forecast of today and the coming days.

Transparent by design:

* the uncorrected forecast stays in the payload (``pv_energy_kwh_raw``),
* the learned factors, the number of days and the class of every day are
  reported in ``payload["bias_correction"]``,
* only the forecast is scaled, the clear-sky curve stays unchanged.

The learning always uses the *uncorrected* forecast of the past days, so the
correction never learns from itself.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable

# --- Named assumptions ----------------------------------------------------
# Learning window and recency weight: weather situations change with the
# season, therefore recent days count more (half-life 14 days).
BIAS_WINDOW_DAYS = 30
BIAS_HALF_LIFE_DAYS = 14.0
# At least three usable days overall, otherwise no correction at all.
BIAS_MIN_DAYS = 3
# A class with few days is pulled towards the overall factor
# (shrinkage weight = n / (n + BIAS_SHRINK_DAYS)).
BIAS_SHRINK_DAYS = 2.0
# Safety limits for the factor.  Upwards only a little: a forecast that is too
# low is rare and the inverter limits are already applied.
BIAS_FACTOR_MIN = 0.25
BIAS_FACTOR_MAX = 1.10
# Days with less forecast energy are too noisy to learn from.
BIAS_MIN_FORECAST_KWH = 1.0
# Ratios outside this range are measurement errors (outage, missing sensor).
BIAS_RATIO_MIN = 0.02
BIAS_RATIO_MAX = 3.0

# Weather classes.  "hochnebel": winter day with humid, calm air near the
# ground; otherwise the class follows the forecast clearness
# (forecast energy / clear-sky energy).
CLASS_HOCHNEBEL = "hochnebel"
CLASS_SONNIG = "sonnig"
CLASS_WECHSELHAFT = "wechselhaft"
CLASS_TRUEB = "trueb"
CLASS_LABELS = {
    CLASS_HOCHNEBEL: "Hochnebel-Lage",
    CLASS_SONNIG: "sonnig",
    CLASS_WECHSELHAFT: "wechselhaft",
    CLASS_TRUEB: "trüb",
}
HOCHNEBEL_MONTHS = (10, 11, 12, 1, 2)
HOCHNEBEL_RH_PCT = 85.0
HOCHNEBEL_WIND_MS = 4.0
CLEARNESS_SUNNY = 0.65
CLEARNESS_CLOUDY = 0.30
# Daylight rows for the day features: rows with model GHI above this value.
DAYLIGHT_GHI_WM2 = 5.0


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number


def day_features(values: Iterable[dict[str, Any]] | None) -> dict[str, float | None]:
    """Daytime mean relative humidity and wind from 15-min forecast rows."""

    humidity: list[float] = []
    wind: list[float] = []
    for row in values or []:
        ghi = _num(row.get("ghi"))
        if ghi is None or ghi <= DAYLIGHT_GHI_WM2:
            continue
        rh = _num(row.get("relative_humidity"))
        ws = _num(row.get("wind_speed"))
        if rh is not None:
            humidity.append(rh)
        if ws is not None:
            wind.append(ws)
    return {
        "rh_mean": sum(humidity) / len(humidity) if humidity else None,
        "wind_mean": sum(wind) / len(wind) if wind else None,
    }


def classify_day(
    day: date,
    forecast_kwh: float | None,
    clearsky_kwh: float | None,
    rh_mean: float | None,
    wind_mean: float | None,
) -> str:
    """Weather class of one day (see the named assumptions above)."""

    if (
        day.month in HOCHNEBEL_MONTHS
        and rh_mean is not None
        and wind_mean is not None
        and rh_mean >= HOCHNEBEL_RH_PCT
        and wind_mean <= HOCHNEBEL_WIND_MS
    ):
        return CLASS_HOCHNEBEL
    forecast = _num(forecast_kwh)
    clear = _num(clearsky_kwh)
    if forecast is None or clear is None or clear <= 0:
        return CLASS_WECHSELHAFT
    clearness = forecast / clear
    if clearness >= CLEARNESS_SUNNY:
        return CLASS_SONNIG
    if clearness < CLEARNESS_CLOUDY:
        return CLASS_TRUEB
    return CLASS_WECHSELHAFT


def _clamp(value: float) -> float:
    return max(BIAS_FACTOR_MIN, min(BIAS_FACTOR_MAX, value))


def learn_factors(samples: list[dict[str, Any]], today: date) -> dict[str, Any]:
    """Learn one factor per class from past days.

    Each sample: ``date`` (date), ``forecast_kwh`` (uncorrected), ``actual_kwh``,
    ``cls`` (weather class).  Returns a report with the overall and the
    per-class factors; ``active`` is False when there are too few days.
    """

    used: list[dict[str, Any]] = []
    for sample in samples:
        day = sample.get("date")
        forecast = _num(sample.get("forecast_kwh"))
        actual = _num(sample.get("actual_kwh"))
        if not isinstance(day, date) or forecast is None or actual is None:
            continue
        age = (today - day).days
        if age < 1 or age > BIAS_WINDOW_DAYS:
            continue
        if forecast < BIAS_MIN_FORECAST_KWH:
            continue
        ratio = actual / forecast
        if not BIAS_RATIO_MIN <= ratio <= BIAS_RATIO_MAX:
            continue
        weight = 0.5 ** ((age - 1) / BIAS_HALF_LIFE_DAYS)
        used.append(
            {
                "date": day,
                "forecast_kwh": forecast,
                "actual_kwh": actual,
                "ratio": ratio,
                "weight": weight,
                "cls": sample.get("cls") or CLASS_WECHSELHAFT,
            }
        )

    report: dict[str, Any] = {
        "active": False,
        "days_used": len(used),
        "window_days": BIAS_WINDOW_DAYS,
        "overall_factor": 1.0,
        "classes": {},
        "days": [
            {
                "date": item["date"].isoformat(),
                "class": item["cls"],
                "forecast_kwh": round(item["forecast_kwh"], 2),
                "actual_kwh": round(item["actual_kwh"], 2),
                "ratio": round(item["ratio"], 3),
            }
            for item in sorted(used, key=lambda entry: entry["date"])
        ],
    }
    if len(used) < BIAS_MIN_DAYS:
        report["reason"] = (
            f"Noch zu wenig Vergleichstage ({len(used)} von {BIAS_MIN_DAYS})"
        )
        return report

    # Energy-weighted ratio: sum(w * actual) / sum(w * forecast).  Large days
    # count more than tiny ones, a single dark day cannot dominate.
    def weighted(items: list[dict[str, Any]]) -> float:
        num = sum(item["weight"] * item["actual_kwh"] for item in items)
        den = sum(item["weight"] * item["forecast_kwh"] for item in items)
        return num / den if den > 0 else 1.0

    overall = _clamp(weighted(used))
    report["overall_factor"] = round(overall, 3)
    for cls in CLASS_LABELS:
        items = [item for item in used if item["cls"] == cls]
        n_eff = sum(item["weight"] for item in items)
        if items:
            own = weighted(items)
            factor = (n_eff * own + BIAS_SHRINK_DAYS * overall) / (
                n_eff + BIAS_SHRINK_DAYS
            )
        else:
            own = None
            factor = overall
        report["classes"][cls] = {
            "label": CLASS_LABELS[cls],
            "days": len(items),
            "own_factor": round(own, 3) if own is not None else None,
            "factor": round(_clamp(factor), 3),
        }
    report["active"] = True
    return report


# ---------------------------------------------------------------------------
# applying the factors to a forecast payload
# ---------------------------------------------------------------------------
_POWER_KEYS = ("pv_power", "pv_power_min", "pv_power_max")
_ENERGY_KEYS = ("pv_energy_kwh", "pv_energy_kwh_min", "pv_energy_kwh_max")


def _local_day(timestamp: Any, tz) -> str | None:
    try:
        moment = datetime.fromisoformat(str(timestamp))
    except ValueError:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone(tz)
    return moment.date().isoformat()


def _scale_rows(rows: list[dict[str, Any]] | None, factors: dict[str, float], tz) -> None:
    for row in rows or []:
        day = _local_day(row.get("timestamp"), tz)
        factor = factors.get(day or "")
        if factor is None:
            continue
        for key in _POWER_KEYS:
            value = _num(row.get(key))
            if value is not None:
                row[key] = round(value * factor, 1)


def _scale_daily(items: list[dict[str, Any]] | None, factors: dict[str, float]) -> None:
    for item in items or []:
        day = str(item.get("date") or "")[:10]
        factor = factors.get(day)
        if factor is None:
            continue
        raw = _num(item.get("pv_energy_kwh"))
        if raw is not None:
            item["pv_energy_kwh_raw"] = round(raw, 2)
        for key in _ENERGY_KEYS:
            value = _num(item.get(key))
            if value is not None:
                item[key] = round(value * factor, 2)
        item["bias_factor"] = round(factor, 3)


def apply_bias_correction(
    payload: dict[str, Any],
    learned: dict[str, Any],
    site,
    now: datetime,
) -> dict[str, Any]:
    """Scale today's and the following days' forecast in place.

    Today is skipped when the local station nowcast already corrects it
    (status "ok"), so the two corrections do not add up.
    """

    tz = site.tz
    today = now.astimezone(tz).date()
    values_by_day: dict[str, list[dict[str, Any]]] = {}
    for row in payload.get("values") or []:
        day = _local_day(row.get("timestamp"), tz)
        if day:
            values_by_day.setdefault(day, []).append(row)

    nowcast_ok = (payload.get("nowcast") or {}).get("status") == "ok"
    factors: dict[str, float] = {}
    applied: list[dict[str, Any]] = []
    for item in payload.get("daily") or []:
        day_key = str(item.get("date") or "")[:10]
        try:
            day = date.fromisoformat(day_key)
        except ValueError:
            continue
        if day < today:
            continue
        feats = day_features(values_by_day.get(day_key))
        cls = classify_day(
            day,
            item.get("pv_energy_kwh"),
            item.get("pv_energy_kwh_clearsky"),
            feats["rh_mean"],
            feats["wind_mean"],
        )
        item["weather_class"] = cls
        if not learned.get("active"):
            continue
        if day == today and nowcast_ok:
            applied.append({"date": day_key, "class": cls, "factor": None,
                            "skipped": "Wetterstation korrigiert heute bereits"})
            continue
        factor = float(
            (learned.get("classes") or {}).get(cls, {}).get(
                "factor", learned.get("overall_factor", 1.0)
            )
        )
        factors[day_key] = factor
        applied.append({"date": day_key, "class": cls, "factor": round(factor, 3)})

    if factors:
        _scale_rows(payload.get("values"), factors, tz)
        _scale_rows(payload.get("inverters"), factors, tz)
        _scale_rows(payload.get("strings"), factors, tz)
        _scale_daily(payload.get("daily"), factors)
        _scale_daily(payload.get("inverter_daily"), factors)
        _scale_daily(payload.get("mppt_daily"), factors)

    payload["bias_correction"] = {
        **learned,
        "enabled": True,
        "applied": applied,
    }
    return payload


def collect_samples(storage, site, today: date) -> list[dict[str, Any]]:
    """Past days with an uncorrected forecast and a measured yield.

    Fair comparison as in the comparison view: only inverters that have a
    measured value on that day are summed, on both sides.
    """

    start = today - timedelta(days=BIAS_WINDOW_DAYS)
    end = today - timedelta(days=1)
    archive = storage.get_archive(start.isoformat(), end.isoformat())
    actuals = storage.get_actuals(start, end)
    samples: list[dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        key = cursor.isoformat()
        forecast_sum = 0.0
        actual_sum = 0.0
        count = 0
        for inverter in site.inverters:
            actual = _num(actuals.get((key, inverter.id)))
            entry = archive.get((key, inverter.id))
            if actual is None or entry is None:
                continue
            daily = entry.get("daily") or {}
            forecast = _num(daily.get("pv_energy_kwh_raw"))
            if forecast is None:
                forecast = _num(entry.get("latest_kwh"))
            if forecast is None:
                continue
            forecast_sum += forecast
            actual_sum += actual
            count += 1
        site_entry = archive.get((key, "site")) or {}
        site_daily = site_entry.get("daily") or {}
        if count:
            feats = day_features(site_entry.get("values"))
            site_raw = _num(site_daily.get("pv_energy_kwh_raw"))
            if site_raw is None:
                site_raw = _num(site_entry.get("latest_kwh"))
            samples.append(
                {
                    "date": cursor,
                    "forecast_kwh": forecast_sum,
                    "actual_kwh": actual_sum,
                    "cls": classify_day(
                        cursor,
                        site_raw,
                        site_daily.get("pv_energy_kwh_clearsky"),
                        feats["rh_mean"],
                        feats["wind_mean"],
                    ),
                }
            )
        cursor += timedelta(days=1)
    return samples

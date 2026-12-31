"""PV forecast export for Akkudoktor-EOS.

EOS (https://github.com/Akkudoktor-EOS/EOS) plans battery, EV and heat pump
from a PV forecast.  SolarSicht can deliver that forecast in two ways:

* Home Assistant sensor ``sensor.solarsicht_pv_prognose_eos`` with the
  attribute ``forecast`` = ``[{"datetime": ..., "watts": ...}, ...]``.  This
  is exactly the default format of the EOS provider ``PVForecastHomeAssistant``
  (EOS >= 0.5), so the user only enters the entity id in EOS.
* Direct push to the EOS REST API
  (``PUT /v1/prediction/import/PVForecastImport``) for installations without
  Home Assistant (Docker, Windows).

Both use the AC power of the whole site or of selected inverters in W, in
15-minute steps, starting at the current quarter hour.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx
import pandas as pd

from .config_model import Site

LOGGER = logging.getLogger(__name__)

IMPORT_PROVIDER = "PVForecastImport"
DEFAULT_HOURS = 48


def _timestamp(value: Any) -> pd.Timestamp | None:
    if value in (None, ""):
        return None
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    return stamp


def power_series(
    site: Site,
    payload: dict[str, Any],
    now: datetime | None = None,
    hours: int = DEFAULT_HOURS,
    inverter_ids: list[str] | None = None,
) -> pd.Series:
    """15-minute AC power in W from the current quarter hour on.

    ``inverter_ids`` empty/None means the whole site.  Missing slots inside
    the window are 0 W (night); the series ends where the forecast ends.
    """

    tz = site.tz
    now = now or datetime.now(tz)
    start = pd.Timestamp(now).tz_convert(site.timezone).floor("15min")
    end = start + pd.Timedelta(hours=hours)

    wanted = [i for i in (inverter_ids or []) if i]
    if wanted:
        rows = [
            row for row in payload.get("inverters") or []
            if str(row.get("inverter_id")) in wanted
        ]
    else:
        rows = list(payload.get("values") or [])

    sums: dict[pd.Timestamp, float] = {}
    for row in rows:
        stamp = _timestamp(row.get("timestamp"))
        if stamp is None:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.tz_localize(site.timezone)
        stamp = stamp.tz_convert(site.timezone).floor("15min")
        if not (start <= stamp < end):
            continue
        try:
            value = float(row.get("pv_power") or 0.0)
        except (TypeError, ValueError):
            value = 0.0
        sums[stamp] = sums.get(stamp, 0.0) + max(0.0, value)

    if not sums:
        return pd.Series(dtype=float)
    last = max(sums)
    index = pd.date_range(start, last, freq="15min")
    return pd.Series([round(sums.get(t, 0.0), 1) for t in index], index=index)


def ha_forecast_rows(series: pd.Series) -> list[dict[str, Any]]:
    """Rows for the EOS provider ``PVForecastHomeAssistant`` (default keys)."""

    return [
        {"datetime": stamp.isoformat(), "watts": float(value)}
        for stamp, value in series.items()
    ]


def series_energy_kwh(series: pd.Series) -> float:
    return round(float(series.sum()) * 0.25 / 1000.0, 2) if len(series) else 0.0


def import_payload(series: pd.Series) -> dict[str, Any]:
    """Body for ``PUT /v1/prediction/import/PVForecastImport``."""

    if not len(series):
        raise ValueError("Keine Prognosewerte für EOS vorhanden.")
    start = series.index[0]
    values = [float(v) for v in series.tolist()]
    return {
        "start_datetime": start.isoformat(),
        "interval": "15 minutes",
        "pvforecast_ac_power": values,
        # SolarSicht rechnet AC am Wechselrichterausgang; DC wird für
        # DC-gekoppelte Akkus näherungsweise mit 4 % Wandlerverlust ergänzt.
        "pvforecast_dc_power": [round(v / 0.96, 1) for v in values],
    }


def push(site: Site, payload: dict[str, Any], now: datetime | None = None,
         client: httpx.Client | None = None) -> dict[str, Any]:
    """Send the forecast to EOS.  Never raises; returns a status dict."""

    cfg = site.eos
    sent_at = datetime.now(timezone.utc).isoformat()
    if not cfg.push_configured:
        return {"ok": False, "message": "EOS-Adresse nicht eingetragen.", "sent_at": sent_at}
    try:
        series = power_series(site, payload, now, cfg.horizon_hours, cfg.inverter_ids)
        body = import_payload(series)
    except ValueError as exc:
        return {"ok": False, "message": str(exc), "sent_at": sent_at}

    url = f"{cfg.url}/v1/prediction/import/{IMPORT_PROVIDER}"
    own_client = client is None
    http = client or httpx.Client(timeout=15.0)
    try:
        response = http.put(url, json=body, params={"force_enable": "true"})
    except httpx.HTTPError as exc:
        LOGGER.warning("EOS nicht erreichbar (%s): %s", url, exc)
        return {"ok": False, "message": f"EOS nicht erreichbar: {exc}", "sent_at": sent_at}
    finally:
        if own_client:
            http.close()

    if response.status_code >= 400:
        text = response.text[:300]
        LOGGER.warning("EOS lehnte die Prognose ab (%s): %s", response.status_code, text)
        return {
            "ok": False,
            "status_code": response.status_code,
            "message": f"EOS antwortet mit Fehler {response.status_code}: {text}",
            "sent_at": sent_at,
        }
    return {
        "ok": True,
        "status_code": response.status_code,
        "message": "Prognose an EOS übertragen.",
        "points": len(body["pvforecast_ac_power"]),
        "start": body["start_datetime"],
        "energy_kwh": series_energy_kwh(series),
        "sent_at": sent_at,
    }

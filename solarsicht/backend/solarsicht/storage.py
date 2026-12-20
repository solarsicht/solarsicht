"""SQLite persistence for SolarSicht.

The database stores:

* the single site configuration (JSON),
* recent forecast runs (zlib-compressed JSON, three days retained),
* a per-day forecast archive for the site, every inverter and every MPPT,
* measured daily energy per inverter,
* optional comparison values from external/HA sensors.

The module is deliberately synchronous.  The scheduler calls it from a
worker thread via :func:`asyncio.to_thread`; the API only performs short
reads/writes.  Every operation uses a fresh SQLite connection so the object
is safe to share between the event loop and worker threads.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import zlib
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

from .config_model import Site

LOGGER = logging.getLogger("solarsicht.storage")

RETENTION_DAYS = 3
_UNCHANGED = object()


def default_data_dir() -> Path:
    configured = os.environ.get("DATA_DIR")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[1] / "data"


def _encode(value: Any) -> bytes | None:
    if value is None:
        return None
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return zlib.compress(raw, level=6)


def _decode(blob: bytes | None) -> Any:
    if blob is None:
        return None
    try:
        return json.loads(zlib.decompress(blob).decode("utf-8"))
    except (zlib.error, ValueError, UnicodeDecodeError):
        LOGGER.warning("Konnte archivierte Prognosedaten nicht lesen")
        return None


def _as_datetime(value: datetime | str | None, tz: ZoneInfo) -> datetime:
    """Parse a timestamp and return an aware datetime in *tz*."""

    if value is None:
        parsed = datetime.now(timezone.utc)
    elif isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def _local_date(timestamp: Any, tz: ZoneInfo) -> str | None:
    if timestamp is None:
        return None
    try:
        return _as_datetime(timestamp, tz).date().isoformat()
    except (TypeError, ValueError):
        return None


def _date_arg(value: date | datetime | str) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)[:10]


class Storage:
    """Small SQLite repository used by API, scheduler and tests."""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        *,
        example_path: str | Path | None = None,
        db_name: str = "solarsicht.db",
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir is not None else default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / db_name
        self.example_path = (
            Path(example_path)
            if example_path is not None
            else Path(__file__).resolve().parents[1] / "example_site.json"
        )
        self._init_schema()
        self._init_shading_schema()

    # ------------------------------------------------------------------
    # shading detection (5-minute MPPT samples + last analysis)
    # ------------------------------------------------------------------
    def _init_shading_schema(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS mppt_samples (
                    mppt_id TEXT NOT NULL,
                    ts INTEGER NOT NULL,
                    power REAL NOT NULL,
                    PRIMARY KEY (mppt_id, ts)
                );
                CREATE TABLE IF NOT EXISTS shading_detect (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    computed_at TEXT NOT NULL,
                    payload BLOB NOT NULL
                );
                """
            )

    def save_mppt_samples(self, mppt_id: str, series: Any) -> int:
        """Upsert 5-minute mean power (W) for one MPPT; index must be tz-aware."""

        rows = []
        for timestamp, value in series.items():
            if value is None or value != value:  # NaN
                continue
            rows.append((mppt_id, int(timestamp.timestamp()), float(value)))
        if not rows:
            return 0
        with self._connect() as connection:
            connection.executemany(
                "INSERT INTO mppt_samples (mppt_id, ts, power) VALUES (?, ?, ?) "
                "ON CONFLICT(mppt_id, ts) DO UPDATE SET power = excluded.power",
                rows,
            )
        return len(rows)

    def get_mppt_samples(self, mppt_id: str, since_ts: int | None = None) -> Any:
        import pandas as pd

        query = "SELECT ts, power FROM mppt_samples WHERE mppt_id = ?"
        params: list[Any] = [mppt_id]
        if since_ts is not None:
            query += " AND ts >= ?"
            params.append(int(since_ts))
        query += " ORDER BY ts"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        if not rows:
            return pd.Series(dtype=float, index=pd.DatetimeIndex([], tz="UTC"))
        index = pd.to_datetime([row["ts"] for row in rows], unit="s", utc=True)
        return pd.Series([row["power"] for row in rows], index=index, dtype=float)

    def mppt_sample_stats(self) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT MIN(ts) AS first, MAX(ts) AS last, COUNT(*) AS n FROM mppt_samples"
            ).fetchone()
        return {"first": row["first"], "last": row["last"], "count": row["n"]}

    def last_mppt_sample_ts(self, mppt_id: str) -> int | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT MAX(ts) AS last FROM mppt_samples WHERE mppt_id = ?", (mppt_id,)
            ).fetchone()
        return row["last"] if row and row["last"] is not None else None

    def prune_mppt_samples(self, before_ts: int) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM mppt_samples WHERE ts < ?", (int(before_ts),))

    def save_shading_detect(self, payload: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO shading_detect (id, computed_at, payload) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET computed_at = excluded.computed_at, "
                "payload = excluded.payload",
                (now, _encode(payload)),
            )

    def get_shading_detect(self) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM shading_detect WHERE id = 1"
            ).fetchone()
        return _decode(row["payload"]) if row else None

    # ------------------------------------------------------------------
    # connection helpers
    # ------------------------------------------------------------------
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(str(self.db_path), timeout=30.0)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _init_schema(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS site (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    config TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS forecast_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    computed_at TEXT NOT NULL,
                    payload BLOB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_forecast_runs_computed
                    ON forecast_runs (computed_at);

                CREATE TABLE IF NOT EXISTS forecast_archive (
                    date TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    latest_kwh REAL,
                    vorabend_kwh REAL,
                    latest_values BLOB,
                    latest_daily BLOB,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (date, scope)
                );
                CREATE INDEX IF NOT EXISTS idx_forecast_archive_date
                    ON forecast_archive (date);

                CREATE TABLE IF NOT EXISTS actual_daily (
                    date TEXT NOT NULL,
                    inverter_id TEXT NOT NULL,
                    kwh REAL NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (date, inverter_id)
                );

                CREATE TABLE IF NOT EXISTS compare_daily (
                    date TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    kwh REAL NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (date, source_name)
                );

                CREATE TABLE IF NOT EXISTS irradiance_daily (
                    date TEXT PRIMARY KEY,
                    kwh_m2 REAL NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS shortterm_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    computed_at TEXT NOT NULL,
                    payload BLOB NOT NULL
                );

                CREATE TABLE IF NOT EXISTS charge_plan_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    computed_at TEXT NOT NULL,
                    payload BLOB NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------
    # site configuration
    # ------------------------------------------------------------------
    def _load_example(self) -> Site:
        if not self.example_path.exists():
            raise FileNotFoundError(
                f"Startkonfiguration {self.example_path} fehlt und es ist noch keine Anlage gespeichert"
            )
        return Site.model_validate_json(self.example_path.read_text(encoding="utf-8"))

    def get_site(self) -> Site:
        with self._connect() as connection:
            row = connection.execute("SELECT config FROM site WHERE id = 1").fetchone()
        if row is None:
            site = self._load_example()
            self.save_site(site)
            return site
        return Site.model_validate_json(row["config"])

    def save_site(self, site: Site) -> Site:
        now = datetime.now(timezone.utc)
        if site.created_at is None:
            site.created_at = now
        site.updated_at = now
        payload = json.dumps(site.model_dump(mode="json"), ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO site (id, config, updated_at) VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET config = excluded.config,
                                              updated_at = excluded.updated_at
                """,
                (payload, now.isoformat()),
            )
        return site

    # ------------------------------------------------------------------
    # forecast runs
    # ------------------------------------------------------------------
    def save_forecast(
        self,
        payload: dict[str, Any],
        site: Site,
        *,
        computed_at: datetime | str | None = None,
        now: datetime | None = None,
    ) -> str:
        """Persist a forecast run and update the per-day archive.

        ``computed_at`` overrides the timestamp inside *payload* (used by
        tests and by imports).  ``now`` only controls how old runs are
        pruned; it does not affect the archive timestamp.
        """

        if not isinstance(payload, dict):
            raise TypeError("forecast payload must be a dict")
        tz = ZoneInfo(site.timezone)
        computed_local = _as_datetime(computed_at or payload.get("computed_at"), tz)
        stored_payload = dict(payload)
        stored_payload["computed_at"] = computed_local.isoformat()

        now_utc = now or datetime.now(timezone.utc)
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=timezone.utc)
        cutoff = now_utc.astimezone(timezone.utc) - timedelta(days=RETENTION_DAYS)

        with self._connect() as connection:
            connection.execute(
                "INSERT INTO forecast_runs (computed_at, payload) VALUES (?, ?)",
                (computed_local.astimezone(timezone.utc).isoformat(), _encode(stored_payload)),
            )
            connection.execute(
                "DELETE FROM forecast_runs WHERE computed_at < ?",
                (cutoff.isoformat(),),
            )
            self._update_archive(connection, stored_payload, site, computed_local)

        return computed_local.isoformat()

    def get_latest_forecast(self) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT payload FROM forecast_runs ORDER BY computed_at DESC, id DESC LIMIT 1"
            ).fetchone()
        if row is None:
            return None
        return _decode(row["payload"])

    def get_forecast_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT computed_at, payload FROM forecast_runs "
                "ORDER BY computed_at DESC, id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [
            {"computed_at": row["computed_at"], "payload": _decode(row["payload"])}
            for row in rows
        ]

    # ------------------------------------------------------------------
    # short-term persistence forecast (30/60 min)
    # ------------------------------------------------------------------
    def save_shortterm(
        self, payload: dict[str, Any], *, computed_at: str | None = None
    ) -> str:
        """Store the latest 30/60-minute nowcast (single row, overwritten)."""

        if not isinstance(payload, dict):
            raise TypeError("shortterm payload must be a dict")
        stored = dict(payload)
        timestamp = (
            computed_at
            or stored.get("berechnet_um")
            or datetime.now(timezone.utc).isoformat()
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO shortterm_state (id, computed_at, payload)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    computed_at = excluded.computed_at,
                    payload = excluded.payload
                """,
                (str(timestamp), _encode(stored)),
            )
        return str(timestamp)

    def get_shortterm(self) -> dict[str, Any] | None:
        """Latest stored short-term payload (``None`` for old databases)."""

        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT payload FROM shortterm_state WHERE id = 1"
                ).fetchone()
        except sqlite3.Error:
            return None
        return _decode(row["payload"]) if row is not None else None

    # ------------------------------------------------------------------
    # daily charge plan (dynamischer Tarif, Teil 2)
    # ------------------------------------------------------------------
    def save_charge_plan(
        self, payload: dict[str, Any], *, computed_at: str | None = None
    ) -> str:
        """Store the latest charge plan (single row, overwritten)."""

        if not isinstance(payload, dict):
            raise TypeError("charge plan payload must be a dict")
        stored = dict(payload)
        timestamp = (
            computed_at
            or stored.get("generated_at")
            or datetime.now(timezone.utc).isoformat()
        )
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO charge_plan_state (id, computed_at, payload)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    computed_at = excluded.computed_at,
                    payload = excluded.payload
                """,
                (str(timestamp), _encode(stored)),
            )
        return str(timestamp)

    def get_charge_plan(self) -> dict[str, Any] | None:
        """Latest stored charge plan (``None`` for old databases)."""

        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT payload FROM charge_plan_state WHERE id = 1"
                ).fetchone()
        except sqlite3.Error:
            return None
        return _decode(row["payload"]) if row is not None else None

    def _update_archive(
        self,
        connection: sqlite3.Connection,
        payload: dict[str, Any],
        site: Site,
        computed_local: datetime,
    ) -> None:
        tz = ZoneInfo(site.timezone)
        computed_date = computed_local.date().isoformat()
        before_21 = computed_local.time() < time(21, 0)

        daily_by_date: dict[str, dict] = {}
        for item in payload.get("daily", []) or []:
            key = str(item.get("date") or "")[:10]
            if key:
                daily_by_date[key] = item

        inverter_daily: dict[tuple[str, str], dict] = {}
        for item in payload.get("inverter_daily", []) or []:
            key = (str(item.get("date") or "")[:10], str(item.get("inverter_id") or ""))
            if key[0] and key[1]:
                inverter_daily[key] = item

        mppt_daily: dict[tuple[str, str], dict] = {}
        for item in payload.get("mppt_daily", []) or []:
            key = (str(item.get("date") or "")[:10], str(item.get("mppt_id") or ""))
            if key[0] and key[1]:
                mppt_daily[key] = item

        values_by_date: dict[str, list] = {}
        for item in payload.get("values", []) or []:
            key = _local_date(item.get("timestamp"), tz)
            if key:
                values_by_date.setdefault(key, []).append(item)

        inverter_values: dict[tuple[str, str], list] = {}
        for item in payload.get("inverters", []) or []:
            key = (_local_date(item.get("timestamp"), tz), str(item.get("inverter_id") or ""))
            if key[0] and key[1]:
                inverter_values.setdefault(key, []).append(item)

        string_values: dict[tuple[str, str], list] = {}
        for item in payload.get("strings", []) or []:
            key = (_local_date(item.get("timestamp"), tz), str(item.get("mppt_id") or ""))
            if key[0] and key[1]:
                string_values.setdefault(key, []).append(item)

        all_dates = set(daily_by_date)
        all_dates.update(date_key for date_key, _ in inverter_daily)
        all_dates.update(date_key for date_key, _ in mppt_daily)
        all_dates.update(values_by_date)

        for day in sorted(all_dates):
            site_daily = daily_by_date.get(day)
            site_kwh = None
            if site_daily is not None:
                site_kwh = site_daily.get("pv_energy_kwh")
            elif values_by_date.get(day):
                site_kwh = round(
                    sum(float(row.get("pv_power") or 0.0) for row in values_by_date[day])
                    * 0.25
                    / 1000.0,
                    2,
                )

            site_values = _UNCHANGED
            if computed_date == day and values_by_date.get(day):
                site_values = values_by_date[day]
            self._upsert_archive(
                connection,
                day,
                "site",
                site_kwh,
                site_daily,
                site_values,
                computed_local,
                before_21,
            )

            for (inv_day, inverter_id), item in inverter_daily.items():
                if inv_day != day:
                    continue
                rows = _UNCHANGED
                if computed_date == day and inverter_values.get((day, inverter_id)):
                    rows = inverter_values[(day, inverter_id)]
                self._upsert_archive(
                    connection,
                    day,
                    inverter_id,
                    item.get("pv_energy_kwh"),
                    item,
                    rows,
                    computed_local,
                    before_21,
                )

            for (mppt_day, mppt_id), item in mppt_daily.items():
                if mppt_day != day:
                    continue
                rows = _UNCHANGED
                if computed_date == day and string_values.get((day, mppt_id)):
                    rows = string_values[(day, mppt_id)]
                self._upsert_archive(
                    connection,
                    day,
                    mppt_id,
                    item.get("pv_energy_kwh"),
                    item,
                    rows,
                    computed_local,
                    before_21,
                )

    def _upsert_archive(
        self,
        connection: sqlite3.Connection,
        day: str,
        scope: str,
        latest_kwh: float | None,
        latest_daily: dict | None,
        latest_values: Any,
        computed_local: datetime,
        before_21: bool,
    ) -> None:
        existing = connection.execute(
            "SELECT latest_kwh, vorabend_kwh, latest_values, latest_daily "
            "FROM forecast_archive WHERE date = ? AND scope = ?",
            (day, scope),
        ).fetchone()

        if latest_kwh is None and existing is not None:
            latest_kwh = existing["latest_kwh"]

        vorabend_kwh = existing["vorabend_kwh"] if existing is not None else None
        try:
            target_day = date.fromisoformat(day)
        except ValueError:
            target_day = None
        if target_day is not None and before_21:
            if computed_local.date() == target_day - timedelta(days=1):
                if latest_kwh is not None:
                    vorabend_kwh = latest_kwh

        if latest_values is _UNCHANGED:
            values_blob = existing["latest_values"] if existing is not None else None
        else:
            values_blob = _encode(latest_values) if latest_values else None
            if values_blob is None and existing is not None:
                values_blob = existing["latest_values"]

        if latest_daily is None and existing is not None:
            daily_blob = existing["latest_daily"]
        else:
            daily_blob = _encode(latest_daily)

        now_iso = datetime.now(timezone.utc).isoformat()
        connection.execute(
            """
            INSERT INTO forecast_archive
                (date, scope, latest_kwh, vorabend_kwh, latest_values, latest_daily, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(date, scope) DO UPDATE SET
                latest_kwh = excluded.latest_kwh,
                vorabend_kwh = excluded.vorabend_kwh,
                latest_values = excluded.latest_values,
                latest_daily = excluded.latest_daily,
                updated_at = excluded.updated_at
            """,
            (day, scope, latest_kwh, vorabend_kwh, values_blob, daily_blob, now_iso),
        )

    # ------------------------------------------------------------------
    # archive
    # ------------------------------------------------------------------
    def get_archive(
        self, start: str, end: str
    ) -> dict[tuple[str, str], dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT date, scope, latest_kwh, vorabend_kwh, latest_values, "
                "latest_daily, updated_at FROM forecast_archive "
                "WHERE date BETWEEN ? AND ? ORDER BY date, scope",
                (str(start)[:10], str(end)[:10]),
            ).fetchall()
        result: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows:
            result[(row["date"], row["scope"])] = {
                "date": row["date"],
                "scope": row["scope"],
                "latest_kwh": row["latest_kwh"],
                "vorabend_kwh": row["vorabend_kwh"],
                "values": _decode(row["latest_values"]),
                "daily": _decode(row["latest_daily"]),
                "updated_at": row["updated_at"],
            }
        return result

    def get_archive_entry(self, day: str, scope: str = "site") -> dict[str, Any] | None:
        return self.get_archive(str(day)[:10], str(day)[:10]).get((str(day)[:10], scope))

    # ------------------------------------------------------------------
    # measured values
    # ------------------------------------------------------------------
    def set_actual(self, day: date | datetime | str, inverter_id: str, kwh: float) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO actual_daily (date, inverter_id, kwh, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(date, inverter_id) DO UPDATE SET
                    kwh = excluded.kwh, updated_at = excluded.updated_at
                """,
                (_date_arg(day), inverter_id, float(kwh), now),
            )

    def get_actuals(
        self, start: date | datetime | str, end: date | datetime | str
    ) -> dict[tuple[str, str], float]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT date, inverter_id, kwh FROM actual_daily "
                "WHERE date BETWEEN ? AND ? ORDER BY date, inverter_id",
                (_date_arg(start), _date_arg(end)),
            ).fetchall()
        return {(row["date"], row["inverter_id"]): float(row["kwh"]) for row in rows}

    def get_actual(self, day: date | datetime | str) -> dict[str, float]:
        key = _date_arg(day)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT inverter_id, kwh FROM actual_daily WHERE date = ?", (key,)
            ).fetchall()
        return {row["inverter_id"]: float(row["kwh"]) for row in rows}

    def set_compare(self, day: date | datetime | str, source_name: str, kwh: float) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO compare_daily (date, source_name, kwh, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(date, source_name) DO UPDATE SET
                    kwh = excluded.kwh, updated_at = excluded.updated_at
                """,
                (_date_arg(day), source_name, float(kwh), now),
            )

    def get_compare(
        self, start: date | datetime | str, end: date | datetime | str
    ) -> dict[tuple[str, str], float]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT date, source_name, kwh FROM compare_daily "
                "WHERE date BETWEEN ? AND ? ORDER BY date, source_name",
                (_date_arg(start), _date_arg(end)),
            ).fetchall()
        return {(row["date"], row["source_name"]): float(row["kwh"]) for row in rows}

    def set_irradiance(self, day: date | datetime | str, kwh_m2: float) -> None:
        """Store measured daily global irradiation in kWh/m²."""

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO irradiance_daily (date, kwh_m2, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    kwh_m2 = excluded.kwh_m2, updated_at = excluded.updated_at
                """,
                (_date_arg(day), float(kwh_m2), now),
            )

    def get_irradiance(
        self, start: date | datetime | str, end: date | datetime | str
    ) -> dict[str, float]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT date, kwh_m2 FROM irradiance_daily "
                "WHERE date BETWEEN ? AND ? ORDER BY date",
                (_date_arg(start), _date_arg(end)),
            ).fetchall()
        return {row["date"]: float(row["kwh_m2"]) for row in rows}

    # ------------------------------------------------------------------
    # maintenance helpers
    # ------------------------------------------------------------------
    def prune(self, now: datetime | None = None) -> int:
        """Delete forecast runs older than :data:`RETENTION_DAYS`."""

        now_utc = now or datetime.now(timezone.utc)
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=timezone.utc)
        cutoff = now_utc.astimezone(timezone.utc) - timedelta(days=RETENTION_DAYS)
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM forecast_runs WHERE computed_at < ?", (cutoff.isoformat(),)
            )
            return int(cursor.rowcount or 0)

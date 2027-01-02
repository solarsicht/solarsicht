"""Ist-Werte aus einer CSV-Datei einlesen (z. B. Export aus der Hersteller-App).

Für Anlagen ohne Home Assistant und ohne direkt auslesbaren Wechselrichter:
Man exportiert am Abend (oder für einen ganzen Zeitraum) die Erzeugung als CSV
und liest sie ein. Daraus entsteht je Tag und Wechselrichter ein Tagesertrag
in kWh (Tabelle ``actual_daily``), genau wie bei den automatischen Quellen.

Unterstützte Inhalte einer Wertespalte:

* ``daily_kwh``   – eine Zeile je Tag mit dem Tagesertrag in kWh
* ``power_w``     – Leistungskurve in W (wird je Tag aufsummiert)
* ``power_kw``    – Leistungskurve in kW
* ``counter_kwh`` – Zählerstand in kWh (Tagesertrag = Differenz im Tag)
* ``auto``        – Datum ohne Uhrzeit → Tagesertrag, sonst Leistung
  (W, oder kW, wenn kein Wert über 100 liegt)

Das Einlesen läuft in zwei Schritten: ``preview`` zeigt Spalten, erkannte Tage
und die errechneten kWh, erst ``apply`` schreibt. Es wird nichts geraten, was
der Benutzer nicht in der Vorschau sieht.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

MAX_BYTES = 8 * 1024 * 1024
MAX_GAP = timedelta(minutes=90)
MODES = ("auto", "daily_kwh", "power_w", "power_kw", "counter_kwh")
MODE_LABELS = {
    "daily_kwh": "Tagesertrag (kWh je Zeile)",
    "power_w": "Leistung in W",
    "power_kw": "Leistung in kW",
    "counter_kwh": "Zählerstand in kWh",
}


class ActualImportError(ValueError):
    """Verständliche Fehlermeldung für die Oberfläche."""


@dataclass
class Parsed:
    delimiter: str
    header: list[str]
    rows: list[list[str]]
    time_column: int


_DATE_PATTERNS = [
    # 31.12.2026 14:05(:00)
    (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})(?:[ ,T]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$"), "dmy"),
    # 2026-12-31[ T]14:05(:00)(.fff)(Z|+01:00)
    (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?\s*(Z|[+-]\d{2}:?\d{2})?$"), "ymd"),
    # 2026/12/31 14:05
    (re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$"), "ymd"),
    # 31/12/2026 14:05
    (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$"), "dmy"),
]


def parse_timestamp(text: str, tz: ZoneInfo) -> tuple[datetime, bool] | None:
    """Return (local datetime, has_time) or None. Naive times count as site-local."""

    value = str(text or "").strip().strip('"')
    if not value:
        return None
    if re.fullmatch(r"\d{10}(\.\d+)?|\d{13}", value):  # Unix-Zeit (s oder ms)
        seconds = float(value) / (1000 if len(value) == 13 else 1)
        return datetime.fromtimestamp(seconds, tz), True
    for pattern, order in _DATE_PATTERNS:
        match = pattern.match(value)
        if not match:
            continue
        groups = match.groups()
        if order == "dmy":
            d, m, y = int(groups[0]), int(groups[1]), int(groups[2])
        else:
            y, m, d = int(groups[0]), int(groups[1]), int(groups[2])
        hour = groups[3]
        try:
            if hour is None:
                return datetime(y, m, d, tzinfo=tz), False
            stamp = datetime(y, m, d, int(hour), int(groups[4]), int(groups[5] or 0))
        except ValueError:
            return None
        offset = groups[6] if order == "ymd" and len(groups) > 6 else None
        if offset:
            iso = stamp.isoformat() + ("+00:00" if offset == "Z" else offset if ":" in offset else offset[:3] + ":" + offset[3:])
            return datetime.fromisoformat(iso).astimezone(tz), True
        return stamp.replace(tzinfo=tz), True
    return None


def parse_number(text: str) -> float | None:
    """Accept '1234.5', '1234,5', '1.234,5', '1,234.5', '1 234,5', '850 W'."""

    value = str(text or "").strip().strip('"').replace(" ", " ")
    value = re.sub(r"\s*(k?wh?|k?w|%)\s*$", "", value, flags=re.I).replace(" ", "")
    if not value or value in ("-", "--", "n/a", "NaN", "null"):
        return None
    if "," in value and "." in value:
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")
    elif "," in value:
        value = value.replace(",", ".")
    try:
        number = float(value)
    except ValueError:
        return None
    return number if number == number else None  # NaN raus


def _sniff_delimiter(sample: str) -> str:
    lines = [line for line in sample.splitlines() if line.strip()][:20]
    best, best_score = ";", -1
    for delimiter in (";", "\t", ",", "|"):
        counts = [line.count(delimiter) for line in lines]
        if not counts or max(counts) == 0:
            continue
        # gleichmäßige Spaltenzahl gewinnt; Komma verliert bei Dezimalkommas gegen ';'
        score = min(counts) * 10 - (max(counts) - min(counts))
        if score > best_score:
            best, best_score = delimiter, score
    return best


def parse_csv(text: str, tz: ZoneInfo) -> Parsed:
    if len(text.encode("utf-8", errors="ignore")) > MAX_BYTES:
        raise ActualImportError("Die Datei ist zu groß (höchstens 8 MB).")
    text = text.lstrip("﻿")
    delimiter = _sniff_delimiter(text[:20000])
    rows = [row for row in csv.reader(io.StringIO(text), delimiter=delimiter) if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise ActualImportError("In der Datei stehen zu wenige Zeilen.")
    # Kopfzeile: erste Zeile, in der keine Spalte ein Datum ist (Exporte haben oft Vorspann-Zeilen)
    start = 0
    for index, row in enumerate(rows[:30]):
        if any(parse_timestamp(cell, tz) for cell in row):
            start = index
            break
    header_index = start - 1 if start > 0 else None
    width = max(len(row) for row in rows[start:start + 50])
    header = rows[header_index] if header_index is not None else []
    header = [(header[i].strip() if i < len(header) else "") or f"Spalte {i + 1}" for i in range(width)]
    data = rows[start:]
    hits = [0] * width
    for row in data[:200]:
        for i, cell in enumerate(row[:width]):
            if parse_timestamp(cell, tz):
                hits[i] += 1
    time_column = max(range(width), key=lambda i: hits[i])
    if hits[time_column] == 0:
        raise ActualImportError("Keine Spalte mit Datum/Uhrzeit gefunden (z. B. 31.12.2026 14:05 oder 2026-12-31T14:05).")
    return Parsed(delimiter=delimiter, header=header, rows=data, time_column=time_column)


def _series(parsed: Parsed, column: int, tz: ZoneInfo) -> tuple[list[tuple[datetime, float]], bool, int]:
    points: list[tuple[datetime, float]] = []
    any_time = False
    skipped = 0
    for row in parsed.rows:
        if column >= len(row) or parsed.time_column >= len(row):
            skipped += 1
            continue
        stamp = parse_timestamp(row[parsed.time_column], tz)
        number = parse_number(row[column])
        if stamp is None or number is None:
            skipped += 1
            continue
        any_time = any_time or stamp[1]
        points.append((stamp[0], number))
    points.sort(key=lambda item: item[0])
    return points, any_time, skipped


def resolve_mode(mode: str, points: list[tuple[datetime, float]], has_time: bool) -> str:
    if mode != "auto":
        return mode
    if not has_time:
        return "daily_kwh"
    peak = max((value for _, value in points), default=0.0)
    return "power_kw" if peak <= 100 else "power_w"


def daily_kwh(points: list[tuple[datetime, float]], mode: str) -> dict[date, float]:
    result: dict[date, float] = {}
    if mode == "daily_kwh":
        for stamp, value in points:
            result[stamp.date()] = result.get(stamp.date(), 0.0) + value
        return result
    if mode == "counter_kwh":
        by_day: dict[date, list[float]] = {}
        for stamp, value in points:
            by_day.setdefault(stamp.date(), []).append(value)
        for day, values in by_day.items():
            result[day] = max(0.0, max(values) - min(values))
        return result
    factor = 1000.0 if mode == "power_w" else 1.0
    for (t0, p0), (t1, p1) in zip(points, points[1:]):
        if t0.date() != t1.date() or t1 <= t0 or t1 - t0 > MAX_GAP:
            result.setdefault(t0.date(), result.get(t0.date(), 0.0))
            continue
        hours = (t1 - t0).total_seconds() / 3600.0
        kwh = max(0.0, (p0 + p1) / 2.0) * hours / factor
        result[t0.date()] = result.get(t0.date(), 0.0) + kwh
    if points:
        result.setdefault(points[-1][0].date(), result.get(points[-1][0].date(), 0.0))
    return result


def build(text: str, tz: ZoneInfo, mapping: list[dict[str, Any]], mode: str) -> dict[str, Any]:
    """Parse and compute; ``mapping`` = [{column, inverter_id}]. No writes."""

    if mode not in MODES:
        raise ActualImportError("Unbekannte Art der Werte.")
    parsed = parse_csv(text, tz)
    columns = []
    for index, name in enumerate(parsed.header):
        if index == parsed.time_column:
            continue
        sample = [row[index] for row in parsed.rows[:400] if index < len(row)]
        numeric = sum(1 for cell in sample if parse_number(cell) is not None)
        if numeric:
            columns.append({"index": index, "name": name, "numeric_share": round(numeric / max(1, len(sample)), 2)})
    out: dict[str, Any] = {
        "delimiter": {"\t": "Tabulator"}.get(parsed.delimiter, parsed.delimiter),
        "rows": len(parsed.rows),
        "time_column": {"index": parsed.time_column, "name": parsed.header[parsed.time_column]},
        "columns": columns,
        "sample": [row[: len(parsed.header)] for row in parsed.rows[:5]],
        "header": parsed.header,
        "results": [],
    }
    for item in mapping or []:
        column = int(item.get("column", -1))
        inverter_id = str(item.get("inverter_id") or "")
        if column < 0 or column >= len(parsed.header) or column == parsed.time_column or not inverter_id:
            continue
        points, has_time, skipped = _series(parsed, column, tz)
        if not points:
            raise ActualImportError(f"In „{parsed.header[column]}“ stehen keine lesbaren Zahlen.")
        used = resolve_mode(mode, points, has_time)
        if used != "daily_kwh" and not has_time:
            raise ActualImportError("Für Leistung oder Zählerstand braucht die Datei Uhrzeiten, es stehen aber nur Tage drin.")
        days = daily_kwh(points, used)
        out["results"].append({
            "column": column,
            "column_name": parsed.header[column],
            "inverter_id": inverter_id,
            "mode": used,
            "mode_label": MODE_LABELS[used],
            "points": len(points),
            "skipped": skipped,
            "days": [{"date": d.isoformat(), "kwh": round(v, 3)} for d, v in sorted(days.items())],
        })
    return out

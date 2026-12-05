"""Bodenreflexion (Albedo) bei Schnee am Boden.

Dieses Modul ist bewusst **unabhängig** von :mod:`solarsicht.snow`:

* ``snow.py`` beschreibt Schnee **auf den Modulen** (Bedeckung der Zellen).
* Hier geht es nur um die Reflexion des **Bodens** unter/an der Anlage.

Beide Effekte dürfen sich nicht gegenseitig verändern: Eine hohe
Boden-Albedo bedeckt keine Module mit Schnee.  Umgekehrt ist erkannter oder
manuell gesetzter Modulschnee ein Hinweis darauf, dass auch am Boden Schnee
liegt – dann gilt für steile Flächen mindestens die alte Schnee-Albedo
(0,60).  Die Modulbedeckung selbst bleibt davon unberührt.

Physikalische Annahmen (dokumentiert, keine Messwerte):

* Ohne Schnee gilt der vom Nutzer eingestellte Grundwert (Regler
  „Albedo ohne Schnee“, Standard 0,15).
* Die erhöhte Schnee-Albedo gilt nur für Flächen ab der konfigurierten
  Mindestneigung („Albedo-Schnee ab Neigung“, Standard 60°).  Flachere
  Flächen rechnen immer mit dem Grundwert.
* Schneehöhe ≥ 3 cm: Schnee-Albedo. 1–3 cm: linear zwischen Grundwert und
  Schnee-Albedo. Darunter: Grundwert.  Liegt laut Modulschnee Schnee, gilt
  für steile Flächen mindestens 0,60.
* Frischer Schnee (Schneefall in den letzten 48 h): 0,80. Älterer Schnee:
  0,60. Bei Tauwetter (Lufttemperatur > +2 °C über mehrere Stunden) nimmt
  die Albedo Richtung 0,45 ab.
* Die Werte liegen im Bereich der in der Literatur genannten Albedo von
  Schnee (0,45–0,90; z. B. AMS Glossary / WMO, „Albedo of snow“). Die
  konkreten Zahlen sind bewusst gerundete Annahmen für ein transparentes
  Modell, keine Standortmessung.
* Der **Schnee-Aufschlag** (Schnee-Albedo minus Grund-Albedo) wird an die
  Bewölkung gekoppelt.  Maßgeblich ist der Klarheitsindex
  ``kt = GHI / (DNI_extra · cos(Zenit)`` **der bereits korrigierten**
  Einstrahlung (Nowcast/Hochnebel).  Bei bedecktem Himmel ist die
  Schneedecke selbst schwächer beleuchtet und der Horizont-/Bodenanteil
  steckt teilweise schon in der Diffusmodellierung.  Deshalb gilt
  ``f = 0,3`` für ``kt < 0,3``, ``f = 1`` für ``kt > 0,6`` und dazwischen
  linear.  Effektive Albedo = Grundwert + f · (Schnee-Albedo − Grundwert).

Fehlt ``snow_depth_m`` im Wettermodell, wird die Schneehöhe aus der
Schneebilanz geschätzt: Schneefall minus einfache Gradtag-Schmelze. Das ist
eine grobe Näherung innerhalb des Vorhersagefensters (Startwert 0 m) und
wird im Payload nicht als Messwert ausgegeben. Ist auch kein Schneefall
verfügbar und meldet auch kein Modul-Schnee einen Hinweis, bleibt es beim
Grundwert.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - nur für Typen
    from .config_model import Mppt

# --- benannte Annahmen -------------------------------------------------
# Albedo von Schnee.  Frischer, trockener Schnee reflektiert am stärksten,
# alter/verschmutzter Schnee weniger, nasse Schmelze am wenigsten.
SNOW_ALBEDO_FRESH = 0.80
SNOW_ALBEDO_OLD = 0.60
SNOW_ALBEDO_MELTING = 0.45

# Schwellen der Schneehöhe in Metern (Open-Meteo liefert ``snow_depth`` in m).
SNOW_DEPTH_START_M = 0.01
SNOW_DEPTH_FULL_M = 0.03

# „Frisch“ = messbarer Schneefall innerhalb der letzten 48 Stunden.
FRESH_SNOW_LOOKBACK_HOURS = 48.0
FRESH_SNOW_EVENT_CM = 0.01  # mindestens 0,1 mm Neuschnee im Zeitfenster

# Tauwetter: ab +2 °C über mehrere Stunden sinkt die Albedo langsam.
THAW_TEMP_C = 2.0
THAW_START_HOURS = 4.0
THAW_FULL_HOURS = 8.0

# Einfache Gradtag-Schmelze für die Schneebilanz, wenn ``snow_depth_m``
# fehlt: ca. 3,6 cm Schnee pro °C und Tag (0,0015 m/°C/h).  Das ist eine
# bewusst konservative Annahme (vgl. übliche Degree-Day-Faktoren für
# Schneeschmelze von wenigen mm Wasseräquivalent pro °C und Tag).
DEGREE_DAY_MELT_M_PER_C_HOUR = 0.0015

# --- Kopplung des Schnee-Aufschlags an die Bewölkung -------------------
# Annahme: Unter bedecktem Himmel ist die Schneedecke nur schwach beleuchtet
# und der vom Boden reflektierte Anteil wird von der Diffusmodellierung
# bereits teilweise erfasst.  Der volle Schnee-Aufschlag gilt daher nur bei
# klarem Himmel.  Maßgeblich ist der Klarheitsindex kt der *korrigierten*
# GHI (Nowcast/Hochnebel sind vorher gelaufen):
#   kt < 0,30  -> f = 0,30 (bedeckt)
#   kt > 0,60  -> f = 1,00 (klar)
#   dazwischen -> linear
SNOW_ALBEDO_COUPLING_KT_OVERCAST = 0.30
SNOW_ALBEDO_COUPLING_KT_CLEAR = 0.60
SNOW_ALBEDO_COUPLING_MIN = 0.30
SNOW_ALBEDO_COUPLING_MAX = 1.00
# Unter diesem cos(Zenit) ist die extraterrestrische Horizontalstrahlung zu
# klein für einen belastbaren kt (Morgendämmerung/Dämmerung).
SNOW_ALBEDO_COUPLING_MIN_COS_ZENITH = 0.05


def _utc_index(index) -> pd.DatetimeIndex:
    result = pd.DatetimeIndex(index)
    if result.tz is None:
        return result.tz_localize("UTC")
    return result.tz_convert("UTC")


def _series(
    weather: pd.DataFrame,
    name: str,
    index: pd.DatetimeIndex,
    default: float = 0.0,
) -> pd.Series:
    """Spalte zeitlich auf *index* ausrichten (fehlend = *default*)."""

    if name not in weather.columns:
        return pd.Series(default, index=index, dtype=float)
    values = pd.to_numeric(weather[name], errors="coerce")
    if isinstance(values, pd.Series):
        series = values.copy()
        if isinstance(series.index, pd.DatetimeIndex):
            if series.index.tz is None:
                series.index = series.index.tz_localize("UTC")
            else:
                series.index = series.index.tz_convert("UTC")
            series = series[~series.index.duplicated(keep="first")].sort_index()
            series = series.reindex(index)
        elif len(series) == len(index):
            series.index = index
        else:
            series = pd.Series(default, index=index, dtype=float)
    else:  # pragma: no cover - pandas liefert hier normalerweise Series
        array = np.asarray(values, dtype=float)
        if array.ndim == 0:
            array = np.full(len(index), float(array))
        series = pd.Series(array, index=index, dtype=float)
    return (
        series.interpolate(method="time", limit_direction="both")
        .fillna(default)
        .astype(float)
    )


def _step_hours(index: pd.DatetimeIndex) -> pd.Series:
    seconds = index.to_series().diff().dt.total_seconds()
    fallback = float(seconds.dropna().median()) if seconds.notna().any() else 900.0
    return (
        seconds.fillna(fallback)
        .clip(lower=0.0, upper=1.5 * 3600.0)
        .div(3600.0)
    )


def has_snow_depth(weather: pd.DataFrame) -> bool:
    """True, wenn das Wettermodell eine nutzbare Schneehöhe mitbringt."""

    if "snow_depth_m" not in weather.columns:
        return False
    values = pd.to_numeric(weather["snow_depth_m"], errors="coerce")
    return bool(values.notna().any())


def estimate_ground_snow_depth(
    weather: pd.DataFrame,
    index: pd.DatetimeIndex | None = None,
) -> pd.Series:
    """Schneehöhe (m) aus Schneefall minus Gradtag-Schmelze schätzen.

    Bewusste Näherung: Der Schnee beginnt am Anfang des Wetterfensters bei
    0 m.  ``snowfall_cm`` ist eine stündliche Rate und wird mit dem
    tatsächlichen Zeitabstand integriert (15-min-Raster = 0,25 h).
    """

    target = _utc_index(index if index is not None else weather.index)
    snowfall_m = _series(weather, "snowfall_cm", target).clip(lower=0.0) / 100.0
    temperature = _series(weather, "temp_air", target).clip(lower=0.0)
    hours = _step_hours(target)

    values = np.zeros(len(target), dtype=float)
    depth = 0.0
    for i in range(len(target)):
        depth += float(snowfall_m.iloc[i]) * float(hours.iloc[i])
        depth -= (
            DEGREE_DAY_MELT_M_PER_C_HOUR
            * float(temperature.iloc[i])
            * float(hours.iloc[i])
        )
        depth = max(0.0, depth)
        values[i] = depth
    return pd.Series(values, index=target, name="snow_depth_estimate_m")


def ground_snow_depth(
    weather: pd.DataFrame,
    index: pd.DatetimeIndex | None = None,
    *,
    snow_depth_available: bool | None = None,
) -> tuple[pd.Series, str]:
    """Schneehöhe am Boden (m) und ihre Quelle.

    Quelle ist ``"Modell"`` (Open-Meteo ``snow_depth``), ``"Schneebilanz"``
    (Schätzung) oder ``"kein Schnee"`` (weder Messwert noch Schneefall).
    """

    target = _utc_index(index if index is not None else weather.index)
    available = (
        has_snow_depth(weather)
        if snow_depth_available is None
        else bool(snow_depth_available)
    )
    if available and "snow_depth_m" in weather.columns:
        depth = _series(weather, "snow_depth_m", target).clip(lower=0.0)
        return depth.rename("snow_depth_m"), "Modell"

    snowfall = _series(weather, "snowfall_cm", target).clip(lower=0.0)
    if float(snowfall.max()) > 0.0:
        depth = estimate_ground_snow_depth(weather, target)
        return depth, "Schneebilanz"

    return pd.Series(0.0, index=target, name="snow_depth_m"), "kein Schnee"


def snow_surface_albedo(
    weather: pd.DataFrame,
    index: pd.DatetimeIndex | None = None,
) -> pd.Series:
    """Albedo einer vollständig schneebedeckten Fläche (0,45–0,80)."""

    target = _utc_index(index if index is not None else weather.index)
    snowfall_cm = _series(weather, "snowfall_cm", target).clip(lower=0.0)
    temperature = _series(weather, "temp_air", target)
    hours = _step_hours(target)

    # Schneefallmenge (cm) je Zeitschritt; danach zeitbasiert über 48 h.
    amount_cm = snowfall_cm * hours
    fresh = (
        amount_cm.rolling(
            f"{int(FRESH_SNOW_LOOKBACK_HOURS)}h", min_periods=1
        ).sum()
        >= FRESH_SNOW_EVENT_CM
    ).to_numpy(dtype=bool)

    values = np.empty(len(target), dtype=float)
    warm_hours = 0.0
    for i in range(len(target)):
        if float(temperature.iloc[i]) > THAW_TEMP_C:
            warm_hours += float(hours.iloc[i])
        else:
            warm_hours = 0.0
        thaw = float(
            np.clip(
                (warm_hours - THAW_START_HOURS) / THAW_FULL_HOURS,
                0.0,
                1.0,
            )
        )
        fresh_albedo = SNOW_ALBEDO_FRESH if fresh[i] else SNOW_ALBEDO_OLD
        values[i] = fresh_albedo - (fresh_albedo - SNOW_ALBEDO_MELTING) * thaw
    return pd.Series(values, index=target, name="snow_surface_albedo")


def albedo_from_snow_depth(
    base_albedo: float,
    snow_depth_m: float,
    snow_albedo: float,
) -> float:
    """Albedo für eine Schneehöhe (lineare Übergangszone 1–3 cm)."""

    base = float(np.clip(base_albedo, 0.0, 1.0))
    snow = float(np.clip(snow_albedo, 0.0, 1.0))
    depth = max(0.0, float(snow_depth_m))
    if depth <= SNOW_DEPTH_START_M:
        return base
    if depth >= SNOW_DEPTH_FULL_M:
        return max(base, snow)
    fraction = (depth - SNOW_DEPTH_START_M) / (
        SNOW_DEPTH_FULL_M - SNOW_DEPTH_START_M
    )
    return max(base, base + fraction * (snow - base))


def clearness_index(
    ghi: pd.Series,
    dni_extra: pd.Series,
    solar_zenith: pd.Series,
    *,
    min_cos_zenith: float = SNOW_ALBEDO_COUPLING_MIN_COS_ZENITH,
) -> pd.Series:
    """Klarheitsindex ``kt = GHI / (DNI_extra · cos(Zenit))`` (0…1).

    Nachts bzw. bei zu kleiner extraterrestrischer Horizontalstrahlung ist
    ``kt`` nicht definiert und wird als 0 zurückgegeben.  Der Index wird
    bewusst aus der **bereits korrigierten** GHI gebildet; so wirken
    Nowcast/Hochnebel vor der Albedo-Erhöhung.
    """

    ghi_values = pd.to_numeric(pd.Series(ghi), errors="coerce").fillna(0.0)
    extra_values = pd.to_numeric(pd.Series(dni_extra), errors="coerce")
    zenith_values = pd.to_numeric(pd.Series(solar_zenith), errors="coerce")
    cos_zenith = np.cos(np.deg2rad(zenith_values)).clip(lower=0.0)
    horizontal_extra = extra_values * cos_zenith
    usable = cos_zenith >= float(min_cos_zenith)
    horizontal_extra = horizontal_extra.where(usable & (horizontal_extra > 1.0))
    kt = ghi_values / horizontal_extra
    return kt.clip(0.0, 1.0).fillna(0.0).astype(float)


def snow_albedo_coupling_factor(clearness_index: pd.Series) -> pd.Series:
    """Faktor f (0,3…1,0) für den Schnee-Albedo-Aufschlag.

    Lineare Rampe zwischen ``kt = 0,3`` (bedeckt, f = 0,3) und ``kt = 0,6``
    (klar, f = 1,0).  Die Konstanten sind benannte Annahmen (siehe oben).
    """

    values = pd.to_numeric(pd.Series(clearness_index), errors="coerce").fillna(0.0)
    span = (
        SNOW_ALBEDO_COUPLING_KT_CLEAR - SNOW_ALBEDO_COUPLING_KT_OVERCAST
    )
    ramp = ((values - SNOW_ALBEDO_COUPLING_KT_OVERCAST) / span).clip(0.0, 1.0)
    factor = SNOW_ALBEDO_COUPLING_MIN + (
        SNOW_ALBEDO_COUPLING_MAX - SNOW_ALBEDO_COUPLING_MIN
    ) * ramp
    return factor.clip(
        SNOW_ALBEDO_COUPLING_MIN, SNOW_ALBEDO_COUPLING_MAX
    ).astype(float)


def hourly_albedo(
    times: pd.DatetimeIndex,
    weather: pd.DataFrame,
    base_albedo: float,
    *,
    tilt: float = 90.0,
    min_tilt: float = 60.0,
    snow_depth_available: bool | None = None,
    module_snow_mask: pd.Series | None = None,
    snow_albedo_factor: pd.Series | float | None = None,
) -> tuple[pd.Series, str]:
    """Stündliche Boden-Albedo für eine Fläche.

    Die erhöhte Schnee-Albedo gilt **nur ab** ``min_tilt`` Grad Neigung.
    Flachere Flächen rechnen immer mit ``base_albedo``.

    ``module_snow_mask`` ist die zeitliche Maske „irgendwo liegt Schnee auf
    den Modulen“ (manuell gesetzt oder vom Schneemodell/Ist-Rückmeldung
    erkannt).  Dann liegt auch am Boden Schnee: Der Schnee-Albedo-Kandidat
    steigt für steile Flächen auf mindestens 0,60 – unabhängig davon, ob
    ``snow_depth_m`` 0 ist oder fehlt.

    ``snow_albedo_factor`` ist der Bewölkungsfaktor f (0,3…1,0) aus
    :func:`snow_albedo_coupling_factor`.  Er skaliert **nur den Aufschlag**
    gegenüber ``base_albedo``.  Ohne Angabe bleibt das bisherige Verhalten
    (f = 1) erhalten; die Engine übergibt immer den Faktor aus der bereits
    korrigierten Einstrahlung.
    """

    target = _utc_index(times)
    base = float(np.clip(base_albedo, 0.0, 1.0))
    if float(tilt) < float(min_tilt):
        return (
            pd.Series(base, index=target, name="albedo"),
            f"Grundwert (Neigung {float(tilt):g}° < {float(min_tilt):g}°)",
        )

    depth, source = ground_snow_depth(
        weather, target, snow_depth_available=snow_depth_available
    )
    snow_albedo = snow_surface_albedo(weather, target)

    if module_snow_mask is not None:
        mask_series = pd.Series(
            module_snow_mask, index=target, dtype=bool
        ).fillna(False)
        mask_values = mask_series.to_numpy(dtype=bool)
        if mask_values.any():
            source = f"{source} + Modul-Schnee (Boden)"
    else:
        mask_values = np.zeros(len(target), dtype=bool)

    if snow_albedo_factor is None:
        factors = np.ones(len(target), dtype=float)
    else:
        factor_series = pd.Series(snow_albedo_factor, index=target, dtype=float)
        # Fehlende Werte (z. B. außerhalb des Wetterrasters) fallen bewusst
        # auf den vollen Aufschlag zurück – der Aufrufer ohne Wetterbezug
        # soll das bisherige Verhalten behalten.
        factors = (
            factor_series.fillna(SNOW_ALBEDO_COUPLING_MAX)
            .clip(SNOW_ALBEDO_COUPLING_MIN, SNOW_ALBEDO_COUPLING_MAX)
            .to_numpy(dtype=float)
        )

    values = np.empty(len(target), dtype=float)
    depths = depth.to_numpy(dtype=float)
    snows = snow_albedo.to_numpy(dtype=float)
    for i in range(len(target)):
        candidate = albedo_from_snow_depth(base, depths[i], snows[i])
        if mask_values[i]:
            candidate = max(candidate, SNOW_ALBEDO_OLD)
        # Nur der Schnee-Aufschlag wird gedämpft, der Grundwert bleibt.
        values[i] = base + factors[i] * (candidate - base)

    result = pd.Series(values, index=target, name="albedo")
    return result, source


def daily_albedo_mean(
    albedo_by_mppt: list[tuple[pd.Series, float]],
    local_days: pd.Series,
    daytime: np.ndarray,
    base_albedo: float,
) -> dict[pd.Timestamp, dict]:
    """Tagesmittel der Albedo (nach kWp gewichtet) und Schnee-Hinweis.

    Gemittelt wird über die Tagesstunden (Sonnenhöhe > 0).  Ein Tag gilt als
    „Schnee-Albedo“, wenn die Albedo irgendwo am Tag über dem Grundwert lag.
    """

    result: dict[pd.Timestamp, dict] = {}
    if not albedo_by_mppt:
        return result

    days = pd.DatetimeIndex(local_days).normalize()
    base = float(np.clip(base_albedo, 0.0, 1.0))
    for day in sorted(set(days)):
        mask = (days == day) & np.asarray(daytime, dtype=bool)
        if not mask.any():
            mask = days == day
        weighted_sum = 0.0
        weight_total = 0.0
        snow_active = False
        for series, weight in albedo_by_mppt:
            values = np.asarray(series, dtype=float)[mask]
            if values.size == 0:
                continue
            if not np.isfinite(values).any():
                continue
            mean_value = float(np.nanmean(values))
            weighted_sum += mean_value * max(float(weight), 0.0)
            weight_total += max(float(weight), 0.0)
            if float(np.nanmax(values)) > base + 0.005:
                snow_active = True
        if weight_total <= 0.0:
            continue
        result[pd.Timestamp(day)] = {
            "albedo_mean": float(weighted_sum / weight_total),
            "albedo_snow": bool(snow_active),
        }
    return result

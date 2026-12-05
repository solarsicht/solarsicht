"""OpenStreetMap (Overpass) support for the SolarSicht site planner.

The module does two things:

* fetch buildings, trees and woods around the site from the Overpass API –
  only when the user presses a button, never during a forecast;
* turn the own building footprint and the selected neighbours into sky
  obstacles (azimuth sector + elevation) with plain polygon geometry.

Coordinates are sent to OpenStreetMap only on an explicit request.  The
caller's IP address is not part of the query; the ``User-Agent`` contains
only the app name and version.
"""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable

import httpx

from . import __version__
from .config_model import (
    PlannerModuleType,
    PlannerNeighbor,
    PlannerSurface,
    Site,
)

OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
# Each mirror gets its own short budget: one overloaded server must not use
# up the whole time (that happened with a shared 25 s budget).
PER_MIRROR_TIMEOUT = 8.0
REQUEST_TIMEOUT = 18.0
EARTH_RADIUS_M = 6_371_000.0
ATTRIBUTION = "© OpenStreetMap-Mitwirkende (ODbL)"
USER_AGENT = f"SolarSicht/{__version__}"
TREE_CROWN_RADIUS_M = 3.0
DEFAULT_TREE_HEIGHT_M = 10.0
DEFAULT_WOOD_HEIGHT_M = 20.0


class OsmError(RuntimeError):
    """Raised when Overpass is unreachable or returns unusable data."""


class PlannerError(RuntimeError):
    """Raised when the saved planner cannot produce obstacles."""


# ----------------------------------------------------------------------
# Overpass request
# ----------------------------------------------------------------------
def build_query(latitude: float, longitude: float, radius_m: int) -> str:
    """Build the Overpass QL query for a radius around the site."""

    # A bounding box is much cheaper for Overpass than "around".
    dlat = float(radius_m) / 111_320.0
    dlon = float(radius_m) / (111_320.0 * max(math.cos(math.radians(float(latitude))), 0.01))
    bbox = (
        f"{float(latitude) - dlat:.6f},{float(longitude) - dlon:.6f},"
        f"{float(latitude) + dlat:.6f},{float(longitude) + dlon:.6f}"
    )
    return (
        "[out:json][timeout:20];\n"
        "(\n"
        f'  way["building"]({bbox});\n'
        f'  relation["building"]({bbox});\n'
        f'  node["natural"="tree"]({bbox});\n'
        f'  way["natural"="wood"]({bbox});\n'
        f'  way["landuse"="forest"]({bbox});\n'
        ");\n"
        "out body geom;\n"
    )


def _request_overpass(
    query: str, *, poster: Callable[..., Any] | None = None
) -> dict[str, Any]:
    """POST the query to Overpass, falling back to a second mirror."""

    post = poster or httpx.post
    errors: list[str] = []
    deadline = time.monotonic() + REQUEST_TIMEOUT
    for url in OVERPASS_URLS:
        remaining = deadline - time.monotonic()
        if remaining <= 0.5:
            errors.append(f"{url}: Zeitbudget aufgebraucht")
            continue
        try:
            response = post(
                url,
                data={"data": query},
                timeout=min(remaining, PER_MIRROR_TIMEOUT),
                headers={"User-Agent": USER_AGENT},
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(
                payload.get("elements"), list
            ):
                raise OsmError("Overpass lieferte keine gültige Antwort.")
            return payload
        except OsmError:
            raise
        except httpx.TimeoutException:
            errors.append(f"{url}: Zeitüberschreitung")
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else "?"
            errors.append(f"{url}: HTTP {status}")
        except httpx.HTTPError as exc:
            errors.append(f"{url}: {exc}")
        except ValueError:
            errors.append(f"{url}: keine gültige JSON-Antwort")
    detail = "; ".join(errors[-2:]) if errors else "unbekannter Fehler"
    raise OsmError(
        "OpenStreetMap (Overpass) ist momentan nicht erreichbar. "
        f"Bitte später erneut versuchen ({detail})."
    )


# ----------------------------------------------------------------------
# tag parsing
# ----------------------------------------------------------------------
_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def parse_length(value: Any) -> float | None:
    """Parse an OSM length/level value like ``"8 m"`` or ``"2,5"``."""

    if value is None:
        return None
    text = str(value).strip().replace(",", ".")
    match = _NUMBER_RE.search(text)
    if not match:
        return None
    try:
        number = float(match.group(0))
    except ValueError:
        return None
    if number <= 0:
        return None
    lowered = text.lower()
    if "ft" in lowered or "'" in lowered:
        number *= 0.3048
    return number


def derive_height(tags: dict[str, Any]) -> dict[str, Any]:
    """Derive height, levels, roof height and roof shape from OSM tags.

    ``height``/``building:height`` are used first.  Otherwise
    ``building:levels`` (or ``levels``) is multiplied by 3 m and
    ``roof:height`` is added.  The returned ``height_m`` is always the total
    height used for shading.
    """

    levels = parse_length(tags.get("building:levels") or tags.get("levels"))
    roof_height = parse_length(
        tags.get("roof:height") or tags.get("building:roof:height")
    )
    raw_height = parse_length(tags.get("height") or tags.get("building:height"))
    height: float | None
    if raw_height is not None:
        height = raw_height
    elif levels is not None:
        height = levels * 3.0 + (roof_height or 0.0)
    else:
        height = None
    roof_shape = tags.get("roof:shape")
    return {
        "height_m": round(height, 1) if height is not None else None,
        "levels": round(levels, 1) if levels is not None else None,
        "roof_shape": str(roof_shape) if roof_shape else None,
        "roof_height_m": round(roof_height, 1) if roof_height is not None else None,
    }


# ----------------------------------------------------------------------
# geometry parsing
# ----------------------------------------------------------------------
def _point(raw: Any) -> list[float] | None:
    if isinstance(raw, dict):
        lat, lon = raw.get("lat"), raw.get("lon")
    elif isinstance(raw, (list, tuple)) and len(raw) >= 2:
        lat, lon = raw[0], raw[1]
    else:
        return None
    try:
        lat_f, lon_f = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        return None
    return [round(lat_f, 7), round(lon_f, 7)]


def _ring(points: Iterable[Any]) -> list[list[float]]:
    ring: list[list[float]] = []
    for raw in points or []:
        point = _point(raw)
        if point is None:
            continue
        if not ring or ring[-1] != point:
            ring.append(point)
    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring.pop()
    return ring if len(ring) >= 3 else []


def _geometry(element: dict[str, Any]) -> list[list[float]]:
    if isinstance(element.get("geometry"), list):
        return _ring(element["geometry"])
    if element.get("type") == "relation":
        return _relation_ring(element)
    return []


def _relation_ring(element: dict[str, Any]) -> list[list[float]]:
    """Stitch the outer ways of a building relation into one ring."""

    parts: list[list[list[float]]] = []
    for member in element.get("members") or []:
        if not isinstance(member, dict):
            continue
        if member.get("role") not in (None, "", "outer"):
            continue
        ring = _ring(member.get("geometry") or [])
        if ring:
            parts.append(ring)
    if not parts:
        return []
    if len(parts) == 1:
        return parts[0]

    # The members may be separate closed rings or open ways that need to be
    # joined.  Join greedily and keep the largest resulting ring.
    remaining = [list(part) for part in parts]
    rings: list[list[list[float]]] = []
    while remaining:
        current = remaining.pop(0)
        changed = True
        while changed:
            changed = False
            for index, candidate in enumerate(remaining):
                if current[-1] == candidate[0]:
                    current.extend(candidate[1:])
                elif current[-1] == candidate[-1]:
                    current.extend(list(reversed(candidate))[1:])
                elif current[0] == candidate[-1]:
                    current = candidate[:-1] + current
                elif current[0] == candidate[0]:
                    current = list(reversed(candidate))[:-1] + current
                else:
                    continue
                remaining.pop(index)
                changed = True
                break
        rings.append(current)
    best = max(rings, key=len)
    return _ring(best)


def _osm_id(element: dict[str, Any]) -> str:
    return f"{element.get('type', 'way')}/{element.get('id', '')}"


def parse_overpass(payload: dict[str, Any]) -> dict[str, Any]:
    """Convert an Overpass ``out geom`` payload to the planner response."""

    buildings: list[dict[str, Any]] = []
    trees: list[dict[str, Any]] = []
    woods: list[dict[str, Any]] = []

    for element in payload.get("elements") or []:
        if not isinstance(element, dict):
            continue
        tags = element.get("tags") or {}
        if not isinstance(tags, dict):
            tags = {}
        osm_type = element.get("type")
        osm_id = _osm_id(element)

        if osm_type == "node" and tags.get("natural") == "tree":
            lat, lon = element.get("lat"), element.get("lon")
            point = _point({"lat": lat, "lon": lon})
            if point is None:
                continue
            trees.append(
                {
                    "id": osm_id,
                    "lat": point[0],
                    "lon": point[1],
                    "height_m": derive_height(tags)["height_m"],
                }
            )
            continue

        if tags.get("building") is not None or "building" in tags:
            polygon = _geometry(element)
            if not polygon:
                continue
            derived = derive_height(tags)
            buildings.append(
                {
                    "id": osm_id,
                    "polygon": polygon,
                    **derived,
                    "name": tags.get("name"),
                }
            )
            continue

        if element.get("type") == "way" and (
            tags.get("natural") == "wood" or tags.get("landuse") == "forest"
        ):
            polygon = _geometry(element)
            if not polygon:
                continue
            woods.append({"id": osm_id, "polygon": polygon})

    buildings.sort(key=lambda item: item["id"])
    trees.sort(key=lambda item: item["id"])
    woods.sort(key=lambda item: item["id"])
    return {
        "buildings": buildings,
        "trees": trees,
        "woods": woods,
        "attribution": ATTRIBUTION,
    }


def fetch_osm_buildings(
    latitude: float,
    longitude: float,
    radius_m: int = 120,
    *,
    poster: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Fetch and parse OSM buildings, trees and woods around a location.

    Raises :class:`OsmError` with a German message when Overpass is
    unreachable or returns unusable data.  Nothing is stored.
    """

    radius = max(1, min(int(radius_m), 300))
    try:
        payload = _request_overpass(
            build_query(latitude, longitude, radius), poster=poster
        )
    except OsmError as overpass_error:
        # Overpass mirrors are often overloaded in the evening. The official
        # OSM editing API is slower to parse but practically always up.
        if poster is not None:  # tests with a fake poster: no real fallback
            raise
        try:
            payload = _request_osm_api(latitude, longitude, radius)
        except OsmError:
            raise overpass_error from None
    return parse_overpass(payload)


OSM_API_URL = "https://api.openstreetmap.org/api/0.6/map"


def _request_osm_api(latitude: float, longitude: float, radius_m: int) -> dict[str, Any]:
    """Fallback: OSM API 0.6 'map' call, converted to Overpass-like JSON."""

    import xml.etree.ElementTree as ET

    dlat = float(radius_m) / 111_320.0
    dlon = float(radius_m) / (111_320.0 * max(math.cos(math.radians(float(latitude))), 0.01))
    bbox = f"{longitude - dlon:.6f},{latitude - dlat:.6f},{longitude + dlon:.6f},{latitude + dlat:.6f}"
    try:
        response = httpx.get(
            OSM_API_URL,
            params={"bbox": bbox},
            headers={"User-Agent": USER_AGENT},
            timeout=25.0,
        )
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except (httpx.HTTPError, ET.ParseError) as exc:
        raise OsmError(f"OpenStreetMap-API nicht erreichbar: {exc}") from exc

    nodes: dict[str, tuple[float, float]] = {}
    elements: list[dict[str, Any]] = []
    for node in root.iter("node"):
        lat, lon = float(node.get("lat")), float(node.get("lon"))
        nodes[node.get("id")] = (lat, lon)
        tags = {t.get("k"): t.get("v") for t in node.findall("tag")}
        if tags.get("natural") == "tree":
            elements.append({"type": "node", "id": int(node.get("id")), "lat": lat, "lon": lon, "tags": tags})
    for way in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in way.findall("tag")}
        if not ("building" in tags or tags.get("natural") == "wood" or tags.get("landuse") == "forest"):
            continue
        geometry = []
        for nd in way.findall("nd"):
            point = nodes.get(nd.get("ref"))
            if point is not None:
                geometry.append({"lat": point[0], "lon": point[1]})
        if len(geometry) >= 3:
            elements.append({"type": "way", "id": int(way.get("id")), "tags": tags, "geometry": geometry})
    return {"elements": elements}


# ----------------------------------------------------------------------
# local geometry used for obstacles
# ----------------------------------------------------------------------
def local_xy(
    latitude: float, longitude: float, lat0: float, lon0: float
) -> tuple[float, float]:
    """Equirectangular projection around ``lat0/lon0``; x=east, y=north."""

    x = math.radians(longitude - lon0) * math.cos(math.radians(lat0)) * EARTH_RADIUS_M
    y = math.radians(latitude - lat0) * EARTH_RADIUS_M
    return x, y


def xy_to_latlon(
    x: float, y: float, lat0: float, lon0: float
) -> tuple[float, float]:
    lat = lat0 + math.degrees(y / EARTH_RADIUS_M)
    lon = lon0 + math.degrees(
        x / (EARTH_RADIUS_M * max(math.cos(math.radians(lat0)), 1e-9))
    )
    return lat, lon


def polygon_centroid(polygon: Iterable[Iterable[float]]) -> tuple[float, float]:
    points = [(float(point[0]), float(point[1])) for point in polygon]
    if not points:
        return 0.0, 0.0
    return (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )


def azimuth_from_xy(dx: float, dy: float) -> float:
    """Azimuth (0=N, 90=E, clockwise) of a vector."""

    return (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0


def minimal_azimuth_range(azimuths: Iterable[float]) -> tuple[float, float]:
    """Smallest azimuth sector that contains all given azimuths.

    Correctly wraps over north.  A single azimuth yields ``(az, az)``; a full
    circle yields ``(0, 360)``.
    """

    values = sorted({round(float(value) % 360.0, 9) for value in azimuths})
    if not values:
        return 0.0, 0.0
    if len(values) == 1:
        return values[0], values[0]
    gaps = [
        ((values[(index + 1) % len(values)] - values[index]) % 360.0)
        for index in range(len(values))
    ]
    largest = max(range(len(values)), key=lambda index: gaps[index])
    start = values[(largest + 1) % len(values)]
    end = values[largest]
    span = (end - start) % 360.0
    if span <= 1e-9:
        span = 360.0
    return start, end


def point_segment_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx, dy = bx - ax, by - ay
    if dx == 0.0 and dy == 0.0:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def point_in_polygon(px: float, py: float, points: list[tuple[float, float]]) -> bool:
    inside = False
    count = len(points)
    for index in range(count):
        ax, ay = points[index]
        bx, by = points[(index + 1) % count]
        if (ay > py) != (by > py):
            cross_x = (bx - ax) * (py - ay) / (by - ay) + ax
            if px < cross_x:
                inside = not inside
    return inside


def point_polygon_distance(
    px: float, py: float, polygon: Iterable[Iterable[float]]
) -> float:
    """Shortest distance from a point to a polygon boundary/inside (0 inside)."""

    points = [(float(point[0]), float(point[1])) for point in polygon]
    if len(points) < 3:
        return min((math.hypot(px - x, py - y) for x, y in points), default=0.0)
    if point_in_polygon(px, py, points):
        return 0.0
    return min(
        point_segment_distance(
            px, py,
            points[index][0], points[index][1],
            points[(index + 1) % len(points)][0],
            points[(index + 1) % len(points)][1],
        )
        for index in range(len(points))
    )


def elevation_angle(height_m: float, module_height_m: float, distance_m: float) -> float:
    """Elevation angle of an obstacle top as seen from the module."""

    rise = float(height_m) - float(module_height_m)
    distance = max(float(distance_m), 0.0)
    if distance < 0.05:
        return 90.0 if rise > 0 else 0.0
    return max(0.0, min(90.0, math.degrees(math.atan2(rise, distance))))


# ----------------------------------------------------------------------
# obstacle proposals
# ----------------------------------------------------------------------
@dataclass
class _Reference:
    lat: float
    lon: float
    module_height_m: float


def _feature_lookup(features: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    if not isinstance(features, dict):
        return lookup
    for key in ("buildings", "trees", "woods"):
        for feature in features.get(key) or []:
            if isinstance(feature, dict) and feature.get("id"):
                lookup[str(feature["id"])] = feature
    return lookup


def _surface_offset(surface: PlannerSurface) -> tuple[float, float]:
    if surface.polygon_local:
        return polygon_centroid(surface.polygon_local)
    return 0.0, 0.0


def _surface_reference(
    site: Site, target: str, own_lat: float, own_lon: float
) -> _Reference:
    """Reference point and module height for a target (global or MPPT)."""

    roof = site.planner.roof
    module_height = float(roof.eave_height_m) + 0.5
    if target == "global":
        return _Reference(own_lat, own_lon, module_height)

    assigned = [
        surface
        for surface in site.planner.surfaces
        if surface.mppt_id == target
    ]
    kinds = {surface.kind for surface in assigned}
    if "roof" in kinds:
        module_height = float(roof.eave_height_m) + 0.5
    elif "wall" in kinds:
        module_height = max(0.5, float(roof.eave_height_m) * 0.5)
    elif assigned:
        module_height = 0.5

    roof_surfaces = [surface for surface in assigned if surface.kind == "roof"]
    if not roof_surfaces:
        return _Reference(own_lat, own_lon, module_height)
    offsets = [_surface_offset(surface) for surface in roof_surfaces]
    x = sum(offset[0] for offset in offsets) / len(offsets)
    y = sum(offset[1] for offset in offsets) / len(offsets)
    if abs(x) > 0.01 or abs(y) > 0.01:
        lat, lon = xy_to_latlon(x, y, own_lat, own_lon)
        return _Reference(lat, lon, module_height)
    return _Reference(own_lat, own_lon, module_height)


def _neighbor_geometry(
    neighbor: PlannerNeighbor, lookup: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    feature = lookup.get(str(neighbor.osm_id)) if neighbor.osm_id else None
    geometry: dict[str, Any] = {
        "kind": neighbor.kind,
        "polygon": neighbor.polygon,
        "lat": neighbor.lat,
        "lon": neighbor.lon,
        "height_m": neighbor.height_m,
        "roof_height_m": neighbor.roof_height_m,
        "name": neighbor.name,
    }
    if isinstance(feature, dict):
        if geometry["polygon"] is None and feature.get("polygon"):
            geometry["polygon"] = feature["polygon"]
        if geometry["lat"] is None and feature.get("lat") is not None:
            geometry["lat"] = feature["lat"]
        if geometry["lon"] is None and feature.get("lon") is not None:
            geometry["lon"] = feature["lon"]
        if geometry["height_m"] is None and feature.get("height_m") is not None:
            geometry["height_m"] = feature["height_m"]
        if geometry["name"] is None and feature.get("name"):
            geometry["name"] = feature["name"]
        if feature.get("kind"):
            geometry["kind"] = feature["kind"]
    return geometry


def propose_obstacles(
    site: Site,
    *,
    features: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create obstacle proposals from the saved planner state.

    Nothing is written.  The caller shows the proposals and decides whether
    to store them as ``source="osm"`` obstacles.
    """

    planner = site.planner
    own_polygon = planner.own_building.polygon
    if not own_polygon:
        raise PlannerError(
            "Für die Hindernis-Berechnung fehlt dein Haus. Bitte wähle in "
            "Schritt 1 zuerst dein Gebäude aus."
        )
    own_lat, own_lon = polygon_centroid(own_polygon)
    lookup = _feature_lookup(features)

    mppt_names = {
        mppt.id: mppt.name
        for inverter in site.inverters
        for mppt in inverter.mppts
    }
    references: dict[str, _Reference] = {
        "global": _surface_reference(site, "global", own_lat, own_lon)
    }
    for neighbor in planner.neighbors:
        target = (
            neighbor.obstacle_target
            if neighbor.obstacle_target in ("global", *mppt_names)
            else "global"
        )
        if target not in references:
            references[target] = _surface_reference(site, target, own_lat, own_lon)

    warnings: list[str] = []
    obstacles: list[dict[str, Any]] = []
    for neighbor in planner.neighbors:
        geometry = _neighbor_geometry(neighbor, lookup)
        target = (
            neighbor.obstacle_target
            if neighbor.obstacle_target in ("global", *mppt_names)
            else "global"
        )
        if neighbor.obstacle_target not in ("global", *mppt_names):
            warnings.append(
                f"Unbekannter MPPT „{neighbor.obstacle_target}“ – das Hindernis "
                "gilt für alle Flächen."
            )
        reference = references[target]
        kind = str(geometry.get("kind") or "building")
        name = geometry.get("name") or (
            "Baum" if kind == "tree" else "Nachbargebäude"
        )
        osm_id = neighbor.osm_id
        distance_m: float
        azimuth_from: float
        azimuth_to: float
        top_height: float | None

        if kind == "tree":
            if geometry.get("lat") is None or geometry.get("lon") is None:
                warnings.append(
                    f"Baum {osm_id or name}: Standort fehlt – wird übersprungen."
                )
                continue
            x, y = local_xy(
                float(geometry["lat"]),
                float(geometry["lon"]),
                reference.lat,
                reference.lon,
            )
            dist_to_trunk = math.hypot(x, y)
            distance_m = max(0.0, dist_to_trunk - TREE_CROWN_RADIUS_M)
            center = azimuth_from_xy(x, y)
            half = math.degrees(
                math.atan2(TREE_CROWN_RADIUS_M, max(dist_to_trunk, 0.5))
            )
            azimuth_from = (center - half) % 360.0
            azimuth_to = (center + half) % 360.0
            top_height = geometry.get("height_m")
            if top_height is None:
                top_height = DEFAULT_TREE_HEIGHT_M
                warnings.append(
                    f"Für „{name}“ war keine Höhe hinterlegt – es wurden "
                    f"{DEFAULT_TREE_HEIGHT_M:.0f} m angenommen."
                )
            distance_for_height = max(dist_to_trunk, 0.5)
        else:
            polygon = geometry.get("polygon")
            if not polygon:
                warnings.append(
                    f"{name}: Grundriss fehlt – bitte das Gebäude erneut aus "
                    "OpenStreetMap laden."
                )
                continue
            points = [
                local_xy(
                    float(point[0]),
                    float(point[1]),
                    reference.lat,
                    reference.lon,
                )
                for point in polygon
            ]
            azimuths = [azimuth_from_xy(px, py) for px, py in points]
            azimuth_from, azimuth_to = minimal_azimuth_range(azimuths)
            distance_m = point_polygon_distance(
                0.0, 0.0, [(px, py) for px, py in points]
            )
            top_height = geometry.get("height_m")
            if top_height is None:
                top_height = DEFAULT_WOOD_HEIGHT_M if kind == "wood" else None
            if top_height is None:
                warnings.append(
                    f"Für „{name}“ war keine Höhe hinterlegt – es wurden 8 m "
                    "angenommen."
                )
                top_height = 8.0
            cx, cy = polygon_centroid(points)
            distance_for_height = max(math.hypot(cx, cy), 0.5)

        height = elevation_angle(
            float(top_height), reference.module_height_m, distance_for_height
        )
        obstacles.append(
            {
                "target": target,
                "target_name": mppt_names.get(target, "Alle Flächen"),
                "source_type": kind,
                "osm_id": osm_id,
                "name": name,
                "az_from": round(azimuth_from, 1),
                "az_to": round(azimuth_to, 1),
                "height": round(height, 1),
                "distance_m": round(distance_m, 1),
                "object_height_m": round(float(top_height), 1),
                "module_height_m": round(reference.module_height_m, 1),
                "reference_lat": round(reference.lat, 7),
                "reference_lon": round(reference.lon, 7),
            }
        )

    obstacles.sort(
        key=lambda item: (
            0 if item["target"] == "global" else 1,
            item["target"],
            item["az_from"],
        )
    )
    return {
        "obstacles": obstacles,
        "warnings": warnings,
        "attribution": ATTRIBUTION,
    }


def surface_module_types(site: Site) -> list[PlannerModuleType]:
    """Small helper used by tests and the apply endpoint."""

    return list(site.planner.module_types)

"""Small caching tile proxy for the planner/location maps.

Why: Home Assistant suppresses the HTTP Referer for panel pages, and the
OpenStreetMap tile servers block such anonymous requests ("403 Access
blocked"). Fetching the tiles server-side with a proper User-Agent and
caching them on disk follows the OSM tile usage policy and works the same in
the add-on, in Docker and behind any reverse proxy.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import httpx

from . import __version__

LOGGER = logging.getLogger(__name__)

# layer -> (url template, media type, max zoom)
LAYERS: dict[str, tuple[str, str, int]] = {
    # OpenStreetMap standard map
    "osm": ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", "image/png", 19),
    # basemap.at orthophoto (Austria only, free with attribution "basemap.at")
    "ortho_at": (
        "https://mapsneu.wien.gv.at/basemap/bmaporthofoto30cm/normal/google3857/{z}/{y}/{x}.jpeg",
        "image/jpeg",
        19,
    ),
    # Esri World Imagery (worldwide, attribution required)
    "ortho_world": (
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "image/jpeg",
        19,
    ),
}

CACHE_SECONDS = 30 * 24 * 3600
USER_AGENT = f"SolarSicht/{__version__} (PV forecast app; self-hosted)"


class TileError(Exception):
    pass


def get_tile(cache_dir: Path, layer: str, z: int, x: int, y: int) -> tuple[bytes, str]:
    if layer not in LAYERS:
        raise TileError("unknown layer")
    template, media_type, max_zoom = LAYERS[layer]
    if not (0 <= z <= max_zoom):
        raise TileError("zoom out of range")
    limit = 2 ** z
    if not (0 <= x < limit and 0 <= y < limit):
        raise TileError("tile out of range")

    path = cache_dir / layer / str(z) / str(x) / f"{y}.bin"
    if path.exists() and time.time() - path.stat().st_mtime < CACHE_SECONDS:
        return path.read_bytes(), media_type

    url = template.format(z=z, x=x, y=y)
    try:
        response = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=15.0, follow_redirects=True)
    except httpx.HTTPError as exc:
        if path.exists():  # stale cache is better than nothing
            return path.read_bytes(), media_type
        raise TileError(f"Kachel konnte nicht geladen werden: {exc}") from exc
    if response.status_code != 200 or not response.content:
        if path.exists():
            return path.read_bytes(), media_type
        raise TileError(f"Kartendienst antwortet mit HTTP {response.status_code}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
    except OSError:
        LOGGER.debug("Kachel-Cache nicht beschreibbar: %s", path)
    return response.content, response.headers.get("content-type", media_type)

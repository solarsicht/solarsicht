"""Geometric helpers shared by the planner and the backend.

The planner stores surfaces as ``polygon_local`` polygons (metres, house
coordinates).  Modules are placed on a rectangular grid inside that polygon.
Grid cells use the face system of :func:`surface_frame`: ``x`` runs along the
eave from the left edge, ``y`` from the eave towards the ridge.  Obstacles and
free modules use the same face coordinates, so their rectangles are always
parallel to the module grid – also on rotated roof faces.  This module mirrors
the clipping / exclusion logic of ``frontend/src/lib/plannerGeometry.js`` so
that backend counts (kWp, apply preview, annual estimate) match what the user
sees in the browser.

The shared test cases live in
``frontend/tests/fixtures/plannerGridCases.json`` and are checked by both the
node tests and the pytest suite.
"""

from __future__ import annotations

import math
import re
from typing import Any, Iterable, Sequence

Point = tuple[float, float]

DEFAULT_EDGE_MARGIN_M = 0.3
DEFAULT_OBSTACLE_MARGIN_M = 0.2
CLIP_TOLERANCE_M = 0.02
MAX_GRID = 200
# Free-standing modules may lie at most 200 m from the local origin; more is
# never a sensible roof coordinate and keeps the editor's viewBox finite.
FREE_MODULE_MAX_COORD_M = 200.0
MAX_FREE_MODULES = 400
# Touching rectangles are legal (modules are placed edge to edge); only a
# real overlap (more than a micrometre) counts as a collision.
OVERLAP_TOLERANCE_M = 1e-6


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _number(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def normalize_polygon(polygon: Any) -> list[Point]:
    if not isinstance(polygon, (list, tuple)):
        return []
    points: list[Point] = []
    for point in polygon:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        x = _number(point[0], float("nan"))
        y = _number(point[1], float("nan"))
        if math.isfinite(x) and math.isfinite(y):
            points.append((x, y))
    return points


def _signed_area(polygon: Sequence[Point]) -> float:
    total = 0.0
    for index, point in enumerate(polygon):
        nxt = polygon[(index + 1) % len(polygon)]
        total += point[0] * nxt[1] - nxt[0] * point[1]
    return total / 2.0


def _preferred_face_axes(
    polygon: Sequence[Point], surface: Any
) -> tuple[Point, Point] | None:
    """Eave direction ``ex`` and up-slope direction ``ey`` of a roof face.

    After a valley cut the first polygon edge is not necessarily the eave any
    more.  ``carveValley`` may start the polygon at a hip/valley edge, which
    would rotate the module grid and report the wrong face dimensions.  For
    real roof faces we therefore pick an edge that is horizontal to the
    down-slope bearing (``azimuth``) and orient ``ey`` from the eave to the
    ridge.  Old surfaces without azimuth/tilt keep the historical first edge.
    """

    if len(polygon) < 3:
        return None
    if str(_get(surface, "kind", "roof")) != "roof":
        return None
    # Only hip faces need the eave detection; gable/shed faces keep their
    # historical first edge so old grids and manual surfaces do not move.
    if not re.search(r"_hip_[1-4]$", str(_get(surface, "id", ""))):
        return None
    azimuth = _get(surface, "azimuth")
    tilt = _get(surface, "tilt")
    if azimuth is None or tilt is None:
        return None
    try:
        azimuth = float(azimuth)
        tilt = float(tilt)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(azimuth) or tilt <= 0.01:
        return None
    radians = math.radians(azimuth)
    up = (-math.sin(radians), -math.cos(radians))
    area = _signed_area(polygon)
    if abs(area) < 1e-9:
        return None
    candidates: list[tuple[Point, Point, float]] = []
    for index, point in enumerate(polygon):
        nxt = polygon[(index + 1) % len(polygon)]
        dx = nxt[0] - point[0]
        dy = nxt[1] - point[1]
        length = math.hypot(dx, dy)
        if length < 0.05:
            continue
        edge = (dx / length, dy / length)
        # Eave and ridge are horizontal to the down-slope direction.
        if abs(edge[0] * up[0] + edge[1] * up[1]) > 0.12:
            continue
        normal = (edge[1], -edge[0]) if area < 0 else (-edge[1], edge[0])
        if normal[0] * up[0] + normal[1] * up[1] < 0.85:
            continue
        candidates.append((edge, normal, length))
    if not candidates:
        return None
    longest = max(candidates, key=lambda item: item[2])
    chosen = next(
        (item for item in candidates if item[2] >= longest[2] * 0.6), longest
    )
    return chosen[0], chosen[1]


def surface_frame(surface: Any) -> dict[str, Any]:
    """Orthonormal face frame, identical to ``surfaceFrame`` in the frontend."""

    polygon = normalize_polygon(_get(surface, "polygon_local"))
    preferred = _preferred_face_axes(polygon, surface)
    ex: Point | None = preferred[0] if preferred else None
    ey: Point | None = preferred[1] if preferred else None
    if ex is None and len(polygon) >= 2:
        dx = polygon[1][0] - polygon[0][0]
        dy = polygon[1][1] - polygon[0][1]
        length = math.hypot(dx, dy)
        if length > 1e-9:
            ex = (dx / length, dy / length)
    if ex is None:
        ex = (1.0, 0.0)
    if ey is None:
        area = _signed_area(polygon) if len(polygon) >= 3 else 0.0
        if area < 0:
            ey = (ex[1], -ex[0])
        else:
            ey = (-ex[1], ex[0])

    if len(polygon) >= 3:
        us = [point[0] * ex[0] + point[1] * ex[1] for point in polygon]
        vs = [point[0] * ey[0] + point[1] * ey[1] for point in polygon]
        u_min = min(us)
        u_max = max(us)
        v_min = min(vs)
        v_max = max(vs)
        return {
            "origin": (
                ex[0] * u_min + ey[0] * v_min,
                ex[1] * u_min + ey[1] * v_min,
            ),
            "ex": ex,
            "ey": ey,
            "u_min": u_min,
            "v_min": v_min,
            "width": max(0.0, u_max - u_min),
            "height": max(0.0, v_max - v_min),
            "polygon": polygon,
        }

    width = max(0.0, _number(_get(surface, "width_m")))
    height = max(0.0, _number(_get(surface, "height_m")))
    return {
        "origin": (0.0, 0.0),
        "ex": ex,
        "ey": ey,
        "u_min": 0.0,
        "v_min": 0.0,
        "width": width,
        "height": height,
        "polygon": polygon,
    }


def local_to_face(frame: dict[str, Any], point: Sequence[float]) -> Point:
    dx = _number(point[0]) - frame["origin"][0]
    dy = _number(point[1]) - frame["origin"][1]
    return (
        dx * frame["ex"][0] + dy * frame["ex"][1],
        dx * frame["ey"][0] + dy * frame["ey"][1],
    )


def face_to_local(frame: dict[str, Any], u: float, v: float) -> Point:
    absolute_u = _number(u) + frame["u_min"]
    absolute_v = _number(v) + frame["v_min"]
    return (
        frame["ex"][0] * absolute_u + frame["ey"][0] * absolute_v,
        frame["ex"][1] * absolute_u + frame["ey"][1] * absolute_v,
    )


def point_in_polygon(px: float, py: float, polygon: Sequence[Point]) -> bool:
    inside = False
    for index, (ax, ay) in enumerate(polygon):
        bx, by = polygon[(index + 1) % len(polygon)]
        if (ay > py) != (by > py):
            cross_x = ((bx - ax) * (py - ay)) / (by - ay) + ax
            if px < cross_x:
                inside = not inside
    return inside


def point_segment_distance(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    dx = bx - ax
    dy = by - ay
    if dx == 0 and dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _point_near_polygon(
    px: float, py: float, polygon: Sequence[Point], tolerance: float
) -> bool:
    if len(polygon) >= 3 and point_in_polygon(px, py, polygon):
        return True
    if tolerance <= 0 or len(polygon) < 2:
        return False
    distance = min(
        point_segment_distance(px, py, point[0], point[1], polygon[(index + 1) % len(polygon)][0], polygon[(index + 1) % len(polygon)][1])
        for index, point in enumerate(polygon)
    )
    return distance <= tolerance


def _orientation(a: Point, b: Point, c: Point) -> int:
    value = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    if abs(value) < 1e-12:
        return 0
    return 1 if value > 0 else -1


def _segments_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    o1 = _orientation(a, b, c)
    o2 = _orientation(a, b, d)
    o3 = _orientation(c, d, a)
    o4 = _orientation(c, d, b)
    return o1 != 0 and o2 != 0 and o3 != 0 and o4 != 0 and o1 != o2 and o3 != o4


def _polygon_is_convex(polygon: Sequence[Point]) -> bool:
    if len(polygon) < 4:
        return True
    sign = 0
    for index in range(len(polygon)):
        a = polygon[index]
        b = polygon[(index + 1) % len(polygon)]
        c = polygon[(index + 2) % len(polygon)]
        value = _orientation(a, b, c)
        if value == 0:
            continue
        if sign == 0:
            sign = value
        elif value != sign:
            return False
    return True


def rectangle_inside_polygon(
    corners: Sequence[Point], polygon: Sequence[Point], tolerance: float = CLIP_TOLERANCE_M
) -> bool:
    points = normalize_polygon(polygon)
    if len(points) < 3:
        return True
    rect = normalize_polygon(corners)
    if len(rect) < 3:
        return False
    if not all(
        _point_near_polygon(x, y, points, tolerance) for x, y in rect
    ):
        return False
    if not _polygon_is_convex(points):
        diagonals = [(rect[0], rect[2]), (rect[1], rect[3])]
        for a, b in diagonals:
            for index, c in enumerate(points):
                d = points[(index + 1) % len(points)]
                if _segments_cross(a, b, c, d):
                    return False
    return True


def segment_segment_distance(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx: float,
    cy: float,
    dx: float,
    dy: float,
) -> float:
    """Shortest distance between two line segments (0 when they cross)."""

    if _segments_cross((ax, ay), (bx, by), (cx, cy), (dx, dy)):
        return 0.0
    return min(
        point_segment_distance(ax, ay, cx, cy, dx, dy),
        point_segment_distance(bx, by, cx, cy, dx, dy),
        point_segment_distance(cx, cy, ax, ay, bx, by),
        point_segment_distance(dx, dy, ax, ay, bx, by),
    )


def rectangle_inside_polygon_with_margin(
    corners: Sequence[Point],
    polygon: Sequence[Point],
    margin: float,
    tolerance: float = CLIP_TOLERANCE_M,
) -> bool:
    """Is a rectangle fully inside the polygon, keeping ``margin`` to the edge?

    ``margin`` erodes the polygon (the same rule as ``edge_margin_m``).  The
    clipping tolerance is allowed as a small leeway so that grid-aligned
    rectangles on a slanted edge do not flicker between valid and invalid.
    """

    points = normalize_polygon(polygon)
    if len(points) < 3:
        return True
    rect = normalize_polygon(corners)
    if len(rect) < 3:
        return False
    margin = max(0.0, _number(margin))
    if margin <= tolerance:
        return rectangle_inside_polygon(rect, points, tolerance)
    if not all(_point_near_polygon(x, y, points, tolerance) for x, y in rect):
        return False
    minimum = margin - tolerance
    for index, point in enumerate(rect):
        nxt = rect[(index + 1) % len(rect)]
        for edge_index, edge in enumerate(points):
            edge_next = points[(edge_index + 1) % len(points)]
            distance = segment_segment_distance(
                point[0],
                point[1],
                nxt[0],
                nxt[1],
                edge[0],
                edge[1],
                edge_next[0],
                edge_next[1],
            )
            if distance < minimum:
                return False
    return True


def _project(polygon: Sequence[Point], axis: Point) -> tuple[float, float]:
    values = [point[0] * axis[0] + point[1] * axis[1] for point in polygon]
    return min(values), max(values)


def convex_polygons_overlap(a: Sequence[Point], b: Sequence[Point]) -> bool:
    if len(a) < 3 or len(b) < 3:
        return False
    for polygon in (a, b):
        for index, point in enumerate(polygon):
            nxt = polygon[(index + 1) % len(polygon)]
            axis = (-(nxt[1] - point[1]), nxt[0] - point[0])
            min_a, max_a = _project(a, axis)
            min_b, max_b = _project(b, axis)
            if max_a < min_b - 1e-9 or max_b < min_a - 1e-9:
                return False
    return True


def rectangles_overlap(
    a: Sequence[Point],
    b: Sequence[Point],
    tolerance: float = OVERLAP_TOLERANCE_M,
) -> bool:
    """True when two convex rectangles share more than ``tolerance`` metres.

    Unlike :func:`convex_polygons_overlap`, rectangles that merely touch at an
    edge or corner are *not* a collision.  Free modules are allowed to sit
    flush against a grid cell or another module.
    """

    if len(a) < 3 or len(b) < 3:
        return False
    for polygon in (a, b):
        for index, point in enumerate(polygon):
            nxt = polygon[(index + 1) % len(polygon)]
            axis = (-(nxt[1] - point[1]), nxt[0] - point[0])
            min_a, max_a = _project(a, axis)
            min_b, max_b = _project(b, axis)
            if max_a <= min_b + tolerance or max_b <= min_a + tolerance:
                return False
    return True


def rectangle_corners(x: float, y: float, width: float, height: float) -> list[Point]:
    return [
        (x, y),
        (x + width, y),
        (x + width, y + height),
        (x, y + height),
    ]


def _resolve_frame(frame_or_surface: Any) -> dict[str, Any]:
    if (
        isinstance(frame_or_surface, dict)
        and "ex" in frame_or_surface
        and "ey" in frame_or_surface
        and "origin" in frame_or_surface
    ):
        return frame_or_surface
    return surface_frame(frame_or_surface or {})


def face_rectangle_corners(
    frame_or_surface: Any,
    x: float,
    y: float,
    width: float,
    height: float,
) -> list[Point]:
    """Four corners of a face-coordinate rectangle in ``polygon_local``.

    ``x``/``y`` are the distance from the left face edge along the eave and from
    the eave towards the ridge.  The rectangle is therefore always parallel to
    the module grid, also on rotated roof faces.  ``frame_or_surface`` is either
    a frame from :func:`surface_frame` or the surface itself.
    """

    frame = _resolve_frame(frame_or_surface)
    return [
        face_to_local(frame, u, v)
        for u, v in rectangle_corners(
            _number(x), _number(y), max(0.0, _number(width)), max(0.0, _number(height))
        )
    ]


def obstacle_polygon(obstacle: Any, frame_or_surface: Any = None) -> list[Point]:
    """Obstacle rectangle (including margin) in ``polygon_local``.

    ``x_m``/``y_m``/``width_m``/``height_m`` are face coordinates, so the
    rectangle is parallel to the module grid.
    """

    x = _number(_get(obstacle, "x_m"))
    y = _number(_get(obstacle, "y_m"))
    width = max(0.0, _number(_get(obstacle, "width_m")))
    height = max(0.0, _number(_get(obstacle, "height_m")))
    margin = max(
        0.0, _number(_get(obstacle, "margin_m", DEFAULT_OBSTACLE_MARGIN_M), DEFAULT_OBSTACLE_MARGIN_M)
    )
    return face_rectangle_corners(
        frame_or_surface,
        x - margin,
        y - margin,
        width + margin * 2,
        height + margin * 2,
    )


def _excluded_set(surface: Any) -> set[tuple[int, int]]:
    raw = _get(surface, "excluded_cells", []) or []
    result: set[tuple[int, int]] = set()
    for entry in raw:
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        try:
            row = int(entry[0])
            col = int(entry[1])
        except (TypeError, ValueError):
            continue
        if row >= 0 and col >= 0:
            result.add((row, col))
    return result


def module_cell_size(module_type: Any, orientation: str) -> tuple[float, float]:
    if module_type is None:
        return 0.0, 0.0
    width = max(0.0, _number(_get(module_type, "width_m")))
    height = max(0.0, _number(_get(module_type, "height_m")))
    if orientation == "landscape":
        return height, width
    return width, height


def _raster_layout(
    surface: Any,
    module_type: Any,
    *,
    exclude_polygons: Iterable[Sequence[Point]] | None = None,
) -> dict[str, Any]:
    """Cells of the regular grid only (without free-standing modules)."""

    frame = surface_frame(surface)
    available_width = frame["width"]
    available_height = frame["height"]
    orientation = "landscape" if _get(surface, "orientation") == "landscape" else "portrait"
    cell_width, cell_height = module_cell_size(module_type, orientation)
    rows = max(0, min(MAX_GRID, int(round(_number(_get(surface, "rows"))))))
    cols = max(0, min(MAX_GRID, int(round(_number(_get(surface, "cols"))))))
    grid_width = cols * cell_width
    grid_height = rows * cell_height
    fits = (
        module_type is not None
        and grid_width <= available_width + 1e-6
        and grid_height <= available_height + 1e-6
    )
    edge_margin = max(
        0.0,
        _number(_get(surface, "edge_margin_m", DEFAULT_EDGE_MARGIN_M), DEFAULT_EDGE_MARGIN_M),
    )
    offset_x = _number(_get(surface, "grid_offset_x_m"))
    offset_y = _number(_get(surface, "grid_offset_y_m"))
    origin_x = (available_width - grid_width) / 2 + offset_x
    origin_y = (available_height - grid_height) / 2 + offset_y

    polygon = frame["polygon"] if len(frame["polygon"]) >= 3 else None
    excluded = _excluded_set(surface)
    obstacles = [
        obstacle_polygon(item, frame)
        for item in (_get(surface, "roof_obstacles", []) or [])
    ]
    other_polygons = [
        normalized
        for normalized in (
            normalize_polygon(polygon_value)
            for polygon_value in (exclude_polygons or [])
        )
        if len(normalized) >= 3
    ]

    cells: list[dict[str, Any]] = []
    clipped_count = 0
    excluded_count = 0
    obstacle_count = 0
    other_part_count = 0
    if module_type is not None and cell_width > 0 and cell_height > 0:
        for row in range(rows):
            for col in range(cols):
                x = origin_x + col * cell_width
                y = origin_y + row * cell_height
                face_corners = rectangle_corners(x, y, cell_width, cell_height)
                local_corners = [face_to_local(frame, u, v) for u, v in face_corners]
                center = face_to_local(frame, x + cell_width / 2, y + cell_height / 2)
                clipped = bool(polygon) and not rectangle_inside_polygon(
                    local_corners, polygon, CLIP_TOLERANCE_M
                )
                is_excluded = (row, col) in excluded
                # A cell is blocked only when the obstacle (including margin)
                # shares area with it; touching edges stay usable.
                obstacle = any(
                    rectangles_overlap(local_corners, rect) for rect in obstacles
                )
                in_other = any(
                    point_in_polygon(center[0], center[1], other) for other in other_polygons
                )
                usable = not clipped and not is_excluded and not obstacle and not in_other
                if clipped:
                    clipped_count += 1
                if is_excluded:
                    excluded_count += 1
                if obstacle:
                    obstacle_count += 1
                if in_other:
                    other_part_count += 1
                cells.append(
                    {
                        "row": row,
                        "col": col,
                        "x": x,
                        "y": y,
                        "width": cell_width,
                        "height": cell_height,
                        "local": local_corners,
                        "clipped": clipped,
                        "excluded": is_excluded,
                        "obstacle": obstacle,
                        "in_other_part": in_other,
                        "usable": usable,
                    }
                )
    usable_count = sum(1 for cell in cells if cell["usable"])
    count = usable_count if module_type is not None else 0
    wp = _number(_get(module_type, "wp")) if module_type is not None else 0.0
    return {
        "rows": rows,
        "cols": cols,
        "count": count,
        "kwp": count * wp / 1000.0,
        "available_width": available_width,
        "available_height": available_height,
        "cell_width": cell_width,
        "cell_height": cell_height,
        "grid_width": grid_width,
        "grid_height": grid_height,
        "fits": fits,
        "origin_x": origin_x,
        "origin_y": origin_y,
        "edge_margin": edge_margin,
        "total_cells": rows * cols,
        "blocked_count": len(cells) - usable_count,
        "clipped_count": clipped_count,
        "excluded_count": excluded_count,
        "obstacle_count": obstacle_count,
        "other_part_count": other_part_count,
        "cells": cells,
        # Internal context for free-module validation (not a documented API).
        "frame": frame,
        "polygon": polygon,
        "obstacles": obstacles,
        "other_polygons": other_polygons,
    }


def free_module_corners(
    module: Any, module_type: Any, frame_or_surface: Any = None
) -> list[Point]:
    """Rectangle of a free module in local house coordinates.

    ``x_m``/``y_m`` are face coordinates (parallel to the module grid).
    """

    orientation = "landscape" if _get(module, "orientation") == "landscape" else "portrait"
    width, height = module_cell_size(module_type, orientation)
    return face_rectangle_corners(
        frame_or_surface,
        _number(_get(module, "x_m")),
        _number(_get(module, "y_m")),
        width,
        height,
    )


def _free_module_info(
    surface: Any,
    module: Any,
    module_type: Any,
    raster: dict[str, Any],
    *,
    skip_module: Any = None,
    ignore_free_id: str | None = None,
    ignore_cell: tuple[int, int] | None = None,
) -> dict[str, Any]:
    orientation = "landscape" if _get(module, "orientation") == "landscape" else "portrait"
    width, height = module_cell_size(module_type, orientation)
    x = _number(_get(module, "x_m"))
    y = _number(_get(module, "y_m"))
    frame = raster.get("frame") or surface_frame(surface)
    corners = face_rectangle_corners(frame, x, y, width, height)
    reasons: list[str] = []

    if module_type is None or width <= 0 or height <= 0:
        reasons.append("no_module")
    polygon = raster.get("polygon")
    if polygon and not rectangle_inside_polygon_with_margin(
        corners, polygon, raster.get("edge_margin", 0.0), CLIP_TOLERANCE_M
    ):
        reasons.append("outside")
    center = (x + width / 2, y + height / 2)
    local_center = face_to_local(frame, center[0], center[1])
    if any(
        point_in_polygon(local_center[0], local_center[1], other)
        for other in raster.get("other_polygons", [])
    ):
        reasons.append("other_part")
    for cell in raster.get("cells", []):
        if not cell.get("usable"):
            continue
        if ignore_cell is not None and (cell["row"], cell["col"]) == ignore_cell:
            continue
        if rectangles_overlap(corners, cell.get("local", [])):
            reasons.append("raster")
            break
    if any(
        rectangles_overlap(corners, rect)
        for rect in raster.get("obstacles", [])
    ):
        reasons.append("obstacle")
    module_id = str(_get(module, "id", ""))
    for other in _get(surface, "free_modules", []) or []:
        if skip_module is not None and other is skip_module:
            continue
        other_id = str(_get(other, "id", ""))
        if ignore_free_id is not None and other_id == ignore_free_id:
            continue
        if skip_module is None and ignore_free_id is None and module_id and other_id == module_id:
            continue
        if rectangles_overlap(corners, free_module_corners(other, module_type, frame)):
            reasons.append("free_module")
            break

    return {
        "id": str(_get(module, "id", "")),
        "x_m": x,
        "y_m": y,
        "orientation": orientation,
        "width_m": width,
        "height_m": height,
        "corners": corners,
        "center": center,
        "valid": not reasons,
        "reasons": reasons,
    }


def validate_free_module(
    surface: Any,
    module: Any,
    module_type: Any,
    *,
    exclude_polygons: Iterable[Sequence[Point]] | None = None,
    ignore_free_id: str | None = None,
    ignore_cell: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Check one free module without counting it (used by the editor preview)."""

    raster = _raster_layout(surface, module_type, exclude_polygons=exclude_polygons)
    return _free_module_info(
        surface,
        module,
        module_type,
        raster,
        ignore_free_id=ignore_free_id,
        ignore_cell=ignore_cell,
    )


def grid_layout(
    surface: Any,
    module_type: Any,
    *,
    exclude_polygons: Iterable[Sequence[Point]] | None = None,
) -> dict[str, Any]:
    """Return the usable module count and cell states for one surface.

    ``count``/``kwp`` cover the usable grid cells *and* the valid free-standing
    modules.  Mirrors ``moduleGrid`` in
    ``frontend/src/lib/plannerGeometry.js``.
    """

    raster = _raster_layout(surface, module_type, exclude_polygons=exclude_polygons)
    free_modules: list[dict[str, Any]] = []
    if module_type is not None:
        for raw in _get(surface, "free_modules", []) or []:
            free_modules.append(
                _free_module_info(surface, raw, module_type, raster, skip_module=raw)
            )
    free_count = sum(1 for item in free_modules if item["valid"])
    raster_count = raster["count"]
    total = raster_count + free_count
    wp = _number(_get(module_type, "wp")) if module_type is not None else 0.0
    raster.update(
        {
            "count": total,
            "kwp": total * wp / 1000.0,
            "raster_count": raster_count,
            "free_count": free_count,
            "invalid_free_count": len(free_modules) - free_count,
            "free_modules": free_modules,
        }
    )
    return raster


_PART_ID = re.compile(r"^roof_part(\d+)_")


def other_part_polygons(surface: Any, roof_parts: Sequence[Any] | None) -> list[list[Point]]:
    parts = list(roof_parts or [])
    match = _PART_ID.match(str(_get(surface, "id", "")))
    if not match or not parts:
        return []
    index = int(match.group(1)) - 1
    if index < 0 or index >= len(parts):
        return []
    return [
        normalized
        for part_index, part in enumerate(parts)
        if part_index != index
        for normalized in [normalize_polygon(_get(part, "polygon_local"))]
        if len(normalized) >= 3
    ]


def surface_modules(
    surface: Any,
    module_type: Any,
    roof_parts: Sequence[Any] | None = None,
) -> int:
    return int(
        grid_layout(
            surface,
            module_type,
            exclude_polygons=other_part_polygons(surface, roof_parts),
        )["count"]
    )


def surface_kwp(
    surface: Any,
    module_types: Sequence[Any],
    roof_parts: Sequence[Any] | None = None,
) -> float:
    module_id = _get(surface, "module_type_id")
    module_type = next(
        (item for item in module_types if _get(item, "id") == module_id),
        None,
    )
    if module_type is None:
        return 0.0
    count = surface_modules(surface, module_type, roof_parts)
    if count <= 0:
        return 0.0
    return round(count * _number(_get(module_type, "wp")) / 1000.0, 3)


__all__ = [
    "CLIP_TOLERANCE_M",
    "DEFAULT_EDGE_MARGIN_M",
    "DEFAULT_OBSTACLE_MARGIN_M",
    "FREE_MODULE_MAX_COORD_M",
    "MAX_FREE_MODULES",
    "OVERLAP_TOLERANCE_M",
    "convex_polygons_overlap",
    "face_rectangle_corners",
    "face_to_local",
    "free_module_corners",
    "grid_layout",
    "local_to_face",
    "module_cell_size",
    "normalize_polygon",
    "obstacle_polygon",
    "other_part_polygons",
    "point_in_polygon",
    "rectangle_corners",
    "rectangle_inside_polygon",
    "rectangle_inside_polygon_with_margin",
    "rectangles_overlap",
    "segment_segment_distance",
    "surface_frame",
    "surface_kwp",
    "surface_modules",
    "validate_free_module",
]

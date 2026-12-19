"""Pure-Python polygon checks for parcel verification (no external GIS dependency)."""

import math
from typing import Any

RADIUS_M = 6_371_008.8
SQM_PER_ACRE = 4046.8564224


def _xy(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    x = math.radians(lon - lon0) * RADIUS_M * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * RADIUS_M
    return x, y


def _ring(value: Any, *, closed: bool = True) -> list[tuple[float, float]]:
    if not isinstance(value, list) or len(value) < 3:
        raise ValueError("A ring needs at least three positions")
    points: list[tuple[float, float]] = []
    for item in value:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            raise ValueError("Each position is [longitude, latitude]")
        lon, lat = item[0], item[1]
        if not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)):
            raise ValueError("Coordinates must be numbers")
        if (
            isinstance(lon, bool)
            or isinstance(lat, bool)
            or not math.isfinite(lon)
            or not math.isfinite(lat)
            or not -180 <= lon <= 180
            or not -90 <= lat <= 90
        ):
            raise ValueError("Coordinates out of range")
        points.append((float(lon), float(lat)))
    if closed and points[0] != points[-1]:
        points.append(points[0])
    if len({p for p in points[:-1]}) < 3:
        raise ValueError("At least three distinct positions are required")
    return points


def polygons(geojson: dict[str, Any]) -> list[list[list[tuple[float, float]]]]:
    """Validate a GeoJSON polygon/multipolygon/feature and return rings."""
    if not isinstance(geojson, dict):
        raise ValueError("GeoJSON object required")
    if geojson.get("type") == "Feature":
        return polygons(geojson.get("geometry"))
    kind = geojson.get("type")
    coords = geojson.get("coordinates")
    if kind == "Polygon":
        rings = coords
    elif kind == "MultiPolygon":
        rings = coords
    else:
        raise ValueError("GeoJSON must be a Polygon, MultiPolygon or Feature")
    if not isinstance(rings, list) or not rings:
        raise ValueError("Polygon coordinates required")
    result: list[list[list[tuple[float, float]]]] = []
    if kind == "Polygon":
        result.append([_ring(ring) for ring in rings])
    else:
        for polygon in rings:
            if not isinstance(polygon, list) or not polygon:
                raise ValueError("Invalid multipolygon")
            result.append([_ring(ring) for ring in polygon])
    return result


def _in_ring(lat: float, lon: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:], strict=False):
        if (y1 > lat) != (y2 > lat):
            crossing = (x2 - x1) * (lat - y1) / (y2 - y1) + x1
            if lon < crossing:
                inside = not inside
    return inside


def _in_polygon(
    lat: float, lon: float, rings: list[list[tuple[float, float]]]
) -> bool:
    if not _in_ring(lat, lon, rings[0]):
        return False
    return not any(_in_ring(lat, lon, hole) for hole in rings[1:])


def _ring_area(points: list[tuple[float, float]], lat0: float) -> float:
    lon0 = points[0][0]
    projected = [_xy(lat0, lon0, lat, lon) for lon, lat in points]
    total = 0.0
    for (x1, y1), (x2, y2) in zip(projected, projected[1:], strict=False):
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def area_acres(geojson: dict[str, Any]) -> float:
    shapes = polygons(geojson)
    total = 0.0
    for rings in shapes:
        lat0 = sum(point[1] for point in rings[0]) / len(rings[0])
        area = _ring_area(rings[0], lat0)
        for hole in rings[1:]:
            area -= _ring_area(hole, lat0)
        total += max(area, 0.0)
    if total <= 1.0:
        raise ValueError("Polygon area is too small")
    return total / SQM_PER_ACRE


def _point_segment_distance(
    lat: float, lon: float, a: tuple[float, float], b: tuple[float, float]
) -> float:
    px, py = 0.0, 0.0
    ax, ay = _xy(lat, lon, a[1], a[0])
    bx, by = _xy(lat, lon, b[1], b[0])
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    if length == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def boundary_distance_m(
    lat: float, lon: float, shapes: list[list[list[tuple[float, float]]]]
) -> float:
    best = math.inf
    for rings in shapes:
        for ring in rings:
            for a, b in zip(ring, ring[1:], strict=False):
                best = min(best, _point_segment_distance(lat, lon, a, b))
    return best


def locate(
    lat: float, lon: float, shapes: list[list[list[tuple[float, float]]]]
) -> tuple[bool, float]:
    inside = any(_in_polygon(lat, lon, rings) for rings in shapes)
    return inside, boundary_distance_m(lat, lon, shapes)


def check_points(
    geojson: dict[str, Any],
    points: list[tuple[float, float, float | None]],
) -> tuple[str, float | None]:
    """Classify photo points as inside, outside or ambiguous."""
    shapes = polygons(geojson)
    if not points:
        return "ambiguous", None
    distances: list[float] = []
    verdicts: list[str] = []
    for lat, lon, accuracy in points:
        inside, distance = locate(lat, lon, shapes)
        distances.append(distance)
        tolerance = max(15.0, (accuracy or 0.0) * 2.0)
        if distance <= tolerance:
            verdicts.append("ambiguous")
        else:
            verdicts.append("inside" if inside else "outside")
    nearest = min(distances) if distances else None
    if "ambiguous" in verdicts:
        return "ambiguous", nearest
    if all(v == "inside" for v in verdicts):
        return "inside", nearest
    if all(v == "outside" for v in verdicts):
        return "outside", nearest
    return "ambiguous", nearest


def small_polygon(lat: float, lon: float, half_m: float = 50.0) -> dict[str, Any]:
    """Square GeoJSON polygon around a point, handy for fixtures and demos."""
    dlat = half_m / 111_320.0
    dlon = half_m / (111_320.0 * math.cos(math.radians(lat)))
    ring = [
        [lon - dlon, lat - dlat],
        [lon + dlon, lat - dlat],
        [lon + dlon, lat + dlat],
        [lon - dlon, lat + dlat],
        [lon - dlon, lat - dlat],
    ]
    return {"type": "Polygon", "coordinates": [ring]}


__all__ = [
    "area_acres",
    "boundary_distance_m",
    "check_points",
    "locate",
    "polygons",
    "small_polygon",
]

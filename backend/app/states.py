"""Offline point-in-polygon matching. See INDIA_STATES.md for attribution."""

import gzip
import json
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def boundaries():
    with gzip.open(Path(__file__).with_name("india_states.json.gz"), "rt") as data:
        features = json.load(data)
    result = {}
    for name, polygons in features.items():
        regions = []
        for polygon in polygons:
            xs, ys = zip(*polygon[0], strict=True)
            regions.append((min(xs), min(ys), max(xs), max(ys), polygon))
        result[name] = regions
    return result


def inside(ring, x: float, y: float) -> bool:
    hit = False
    last_x, last_y = ring[-1]
    for px, py in ring:
        if (py > y) != (last_y > y) and x < px + (last_x - px) * (y - py) / (
            last_y - py
        ):
            hit = not hit
        last_x, last_y = px, py
    return hit


def state_at(latitude: float, longitude: float) -> str | None:
    for state, regions in boundaries().items():
        for west, south, east, north, rings in regions:
            if not (west <= longitude <= east and south <= latitude <= north):
                continue
            if inside(rings[0], longitude, latitude) and not any(
                inside(hole, longitude, latitude) for hole in rings[1:]
            ):
                return state
    return None

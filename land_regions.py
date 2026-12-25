"""Landmasses: which places people can walk, drive or take a taxi between without a boat.

A map's water (its own water test, sampled on a raster of RASTER_STEP grid units) splits the land
into landmasses. Two landmasses are joined in a year when the map lists a bridge or tunnel open
then (map_preset_loader.get_preset_land_crossings). Trips between places on landmasses that are
not joined can only be made on a line (a ferry, or a railway that crosses), so the ridership
gives them no walking, driving or taxi option, and nobody walks to a station across the water
(ridership_matrix).

The raster takes minutes to sample, so it is saved in land_rasters/ (rebuilt when missing).
Maps without water have a single landmass: no restriction.
"""
from __future__ import annotations

import os
from collections import deque

import numpy as np

RASTER_STEP = 0.2            # grid units between raster samples
_RASTER_VERSION = 1
_NEAREST_LAND_CELLS = 3      # a place standing in the water belongs to land this many samples away
_RASTER_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'land_rasters')

_rasters: dict = {}          # (preset, width, height) -> int32 landmass labels (-1 water)
_joined: dict = {}           # (preset, width, height, crossings) -> label -> joined landmass id


def _raster_path(preset_name: str, width: int, height: int) -> str:
    from map_preset_loader import _preset_hook
    # (a map with another map's land and water names it and shares its raster)
    preset_name = _preset_hook(preset_name, 'SAME_GEOGRAPHY_AS', preset_name)
    return os.path.join(_RASTER_DIR, f'{preset_name}_{width}x{height}_{RASTER_STEP}_v{_RASTER_VERSION}.npz')


def _sample_water(preset_name: str, game_map, nx: int, ny: int) -> np.ndarray:
    from map_preset_loader import preset_is_point_in_water
    water = np.zeros((ny, nx), dtype=bool)
    for iy in range(ny):
        y = iy * RASTER_STEP
        for ix in range(nx):
            try:
                water[iy, ix] = bool(preset_is_point_in_water(preset_name, ix * RASTER_STEP, y, game_map, skip_osm=True))
            except Exception:
                water[iy, ix] = False
    return water


def _label_land(water: np.ndarray) -> np.ndarray:
    """Connected land (4-neighbour) gets one label each; water -1."""
    ny, nx = water.shape
    labels = np.full(water.shape, -1, dtype=np.int32)
    land = ~water
    count = 0
    for sy, sx in zip(*np.nonzero(land)):
        if labels[sy, sx] >= 0:
            continue
        labels[sy, sx] = count
        queue = deque([(sy, sx)])
        while queue:
            y, x = queue.popleft()
            for yy, xx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= yy < ny and 0 <= xx < nx and land[yy, xx] and labels[yy, xx] < 0:
                    labels[yy, xx] = count
                    queue.append((yy, xx))
        count += 1
    return labels


def land_labels(game_map):
    """Landmass label raster of the map (None when it has no water)."""
    preset_name = getattr(game_map, 'map_preset_name', None)
    if not preset_name:
        return None
    try:
        from map_preset_loader import preset_has_water_areas
        if not preset_has_water_areas(preset_name):
            return None
    except Exception:
        return None
    width, height = int(game_map.width), int(game_map.height)
    key = (preset_name, width, height)
    labels = _rasters.get(key)
    if labels is not None:
        return labels
    path = _raster_path(preset_name, width, height)
    try:
        labels = np.load(path)['labels']
    except Exception:
        labels = None
    if labels is None:
        nx, ny = int(width / RASTER_STEP) + 1, int(height / RASTER_STEP) + 1
        labels = _label_land(_sample_water(preset_name, game_map, nx, ny))
        try:
            os.makedirs(_RASTER_DIR, exist_ok=True)
            np.savez_compressed(path, labels=labels)
        except Exception:
            pass
    _rasters[key] = labels
    return labels


def _label_near(labels: np.ndarray, x: float, y: float) -> int:
    """Landmass at grid point (x, y), or the nearest within _NEAREST_LAND_CELLS samples (-1: none)."""
    ny, nx = labels.shape
    ix, iy = int(round(x / RASTER_STEP)), int(round(y / RASTER_STEP))
    best, best_d = -1, None
    for r in range(_NEAREST_LAND_CELLS + 1):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dx), abs(dy)) != r:
                    continue
                yy, xx = iy + dy, ix + dx
                if 0 <= yy < ny and 0 <= xx < nx and labels[yy, xx] >= 0:
                    d = dx * dx + dy * dy
                    if best_d is None or d < best_d:
                        best, best_d = int(labels[yy, xx]), d
        if best >= 0:
            return best
    return -1


def _joined_ids(game_map, labels: np.ndarray, year: int) -> np.ndarray:
    """For each landmass label, the id of the group it is joined into by the year's crossings."""
    from map_preset_loader import get_preset_land_crossings
    preset_name = getattr(game_map, 'map_preset_name', None)
    crossings = tuple(tuple((round(float(x), 3), round(float(y), 3)) for x, y in poly)
                      for poly in (get_preset_land_crossings(preset_name, game_map, int(year)) or [])
                      if len(poly) >= 2)
    key = (preset_name, int(game_map.width), int(game_map.height), crossings)
    ids = _joined.get(key)
    if ids is not None:
        return ids
    count = int(labels.max()) + 1 if labels.size else 0
    parent = list(range(count))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for poly in crossings:
        touched = set()
        for (x1, y1), (x2, y2) in zip(poly, poly[1:]):
            steps = max(1, int(np.hypot(x2 - x1, y2 - y1) / (RASTER_STEP / 2.0)))
            for i in range(steps + 1):
                t = i / steps
                lab = _label_near(labels, x1 + t * (x2 - x1), y1 + t * (y2 - y1))
                if lab >= 0:
                    touched.add(lab)
        touched = sorted(touched)
        for other in touched[1:]:
            ra, rb = find(touched[0]), find(other)
            if ra != rb:
                parent[rb] = ra
    ids = np.array([find(a) for a in range(count)], dtype=np.int32)
    if len(_joined) > 64:
        _joined.clear()
    _joined[key] = ids
    return ids


def regions_for_points(game_map, year: int, coords) -> np.ndarray | None:
    """Joined-landmass id of each grid point in ``coords`` (n x 2) in ``year``; -1 where unknown
    (no land nearby). None when the map has no water (everywhere is one landmass)."""
    labels = land_labels(game_map)
    if labels is None:
        return None
    ids = _joined_ids(game_map, labels, int(year))
    xy = np.asarray(coords, dtype=np.float64).reshape(-1, 2)
    ny, nx = labels.shape
    ix = np.clip(np.rint(xy[:, 0] / RASTER_STEP).astype(np.int64), 0, nx - 1)
    iy = np.clip(np.rint(xy[:, 1] / RASTER_STEP).astype(np.int64), 0, ny - 1)
    raw = labels[iy, ix].astype(np.int64)
    for i in np.flatnonzero(raw < 0):
        raw[i] = _label_near(labels, float(xy[i, 0]), float(xy[i, 1]))
    out = np.where(raw >= 0, ids[np.maximum(raw, 0)], -1).astype(np.int32)
    return out


def apart(regions_a: np.ndarray, regions_b: np.ndarray) -> np.ndarray:
    """Boolean matrix (len(a) x len(b)): True where the two places are on landmasses that are not
    joined (unknown places, -1, are never apart)."""
    a = regions_a[:, None]
    b = regions_b[None, :]
    return (a != b) & (a >= 0) & (b >= 0)

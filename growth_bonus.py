"""How much faster places grow near stations and where there are streets.

A place's yearly growth rate (the map's, with the area's own lean) is multiplied by its growth ratio:
STATION_GROWTH_RATIO near stations (more of them, more), ROAD_GROWTH_RATIO where streets are open
(more of them, more), and the two added together where it has both; 1 where it has neither. The
map's total still follows its targets, so this moves people toward stations and streets. A place
fills up: streets lift it at most 1 + ROAD_MAX_LIFT times, stations at most as in map.station_lift_step.
"""
import math
import os

import numpy as np

STATION_GROWTH_RATIO = (4.0, 5.0)    # one station ... STATIONS_FOR_MOST or more within reach
STATIONS_FOR_MOST = 5
ROAD_GROWTH_RATIO = (2.0, 3.0)       # one street ... ROADS_FOR_MOST or more in the map cell
ROADS_FOR_MOST = 40
ROAD_MAX_LIFT = 1.0
MIN_GROWTH_RATE = 0.01               # the ratios multiply at least this (in years the map hardly grows)

_streets: dict = {}                  # {(file, bounds, size): (sorted years, cell number of each)}


def _street_cells(game_map):
    """Every street of the map in every cell it passes through, by opening year: (years, cells), or
    None on maps without dated streets."""
    from map_preset_loader import get_map_bounds, get_preset_road_data_file
    name = get_preset_road_data_file(game_map)
    bounds = get_map_bounds(getattr(game_map, 'map_preset_name', None)) if name else None
    if not name or not bounds:
        return None
    width, height = int(game_map.width), int(game_map.height)
    key = (name, width, height, bounds['min_lat'], bounds['max_lat'], bounds['min_lon'], bounds['max_lon'])
    if key in _streets:
        return _streets[key]
    with np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), name)) as data:
        names = bytes(data['names']).decode('utf-8').split('\n')
        years, counts = data['years'], data['counts']
        lat = np.cumsum(data['lat_steps'], dtype=np.int64) / 1e6
        lon = np.cumsum(data['lon_steps'], dtype=np.int64) / 1e6
    x = (lon - bounds['min_lon']) / (bounds['max_lon'] - bounds['min_lon']) * width
    y = (lat - bounds['min_lat']) / (bounds['max_lat'] - bounds['min_lat']) * height
    numbers: dict = {}               # (the pieces of one street count once in a cell)
    street = np.array([numbers.setdefault(n.rsplit('~', 1)[0], len(numbers)) for n in names], dtype=np.int64)
    piece = np.repeat(np.arange(len(names)), counts)
    xs, ys, of = [x], [y], [piece]
    a = np.flatnonzero(piece[:-1] == piece[1:])
    n = np.ceil(np.maximum(np.abs(x[a + 1] - x[a]), np.abs(y[a + 1] - y[a])) / 0.5).astype(int)
    for parts in range(2, int(n.max(initial=1)) + 1):      # (long straight stretches: places in between)
        long = a[n == parts]
        for k in range(1, parts):
            xs.append(x[long] + (x[long + 1] - x[long]) * k / parts)
            ys.append(y[long] + (y[long + 1] - y[long]) * k / parts)
            of.append(piece[long])
    cx, cy = np.rint(np.concatenate(xs)).astype(np.int64), np.rint(np.concatenate(ys)).astype(np.int64)
    of = np.concatenate(of)
    inside = (cx >= 0) & (cx <= width) & (cy >= 0) & (cy <= height)
    cell, of = (cx * (height + 1) + cy)[inside], of[inside]
    # Each street once a cell, from the year its first piece there opened.
    order = np.lexsort((years[of], street[of], cell))
    cell, of = cell[order], of[order]
    first = np.ones(len(cell), dtype=bool)
    first[1:] = (cell[1:] != cell[:-1]) | (street[of[1:]] != street[of[:-1]])
    cell, opened = cell[first], years[of[first]]
    order = np.argsort(opened, kind='stable')
    _streets.clear()                 # (one map at a time)
    _streets[key] = (opened[order], cell[order])
    return _streets[key]


def street_counts(game_map, year: int) -> dict:
    """{cell: how many streets open by ``year`` run through it}; empty without dated streets."""
    try:
        streets = _street_cells(game_map)
    except Exception:
        streets = None
    if streets is None:
        return {}
    opened, cells = streets
    counts = np.bincount(cells[:np.searchsorted(opened, int(year), side='right')])
    side = int(game_map.height) + 1
    return {(int(c) // side, int(c) % side): int(counts[c]) for c in np.flatnonzero(counts)}


def _between(ratio: tuple, count: float, most: float) -> float:
    low, high = ratio
    return low + (high - low) * max(0.0, min(1.0, (count - 1.0) / (most - 1.0)))


def road_ratio(streets: int) -> float:
    return _between(ROAD_GROWTH_RATIO, streets, ROADS_FOR_MOST) if streets > 0 else 0.0


def station_ratio(pull: float, pulls: float) -> float:
    """``pull``: how near the closest station is (1 at it, fading to 0); ``pulls``: that of every
    station within reach added up."""
    if pull <= 0:
        return 0.0
    return pull * _between(STATION_GROWTH_RATIO, pulls / pull, STATIONS_FOR_MOST)


def extra_growth(rate: float, streets: int, pull: float = 0.0, pulls: float = 0.0) -> tuple:
    """(extra growth a year for its streets, for its stations) of a place whose own rate is ``rate``."""
    rate = max(MIN_GROWTH_RATE, float(rate) if math.isfinite(rate) else 0.0)
    roads = road_ratio(streets)
    ratio = max(1.0, roads + station_ratio(pull, pulls))
    for_roads = rate * max(0.0, roads - 1.0)
    return for_roads, rate * (ratio - 1.0) - for_roads


def road_lift_step(lifts: dict, cell, streets: int, wanted: float) -> float:
    """The growth factor a cell with ``streets`` gets this time: ``wanted``, held so that streets lift
    it at most 1 + ROAD_MAX_LIFT times in all (fewer streets, less). Records the new lift."""
    lift = float(lifts.get(cell, 1.0))
    cap = 1.0 + ROAD_MAX_LIFT * road_ratio(streets) / ROAD_GROWTH_RATIO[1]
    step = max(1.0, min(float(wanted), cap / lift))
    if step > 1.0:
        lifts[cell] = lift * step
    return step

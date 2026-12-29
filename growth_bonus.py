"""How much faster places grow near stations and where there are streets.

A place's yearly growth rate (the map's, with the area's own lean) is multiplied by its growth ratio:
STATION_GROWTH_RATIO near stations (more of them, more), ROAD_GROWTH_RATIO where streets are open
(more of them, more), and the two added together where it has both; 1 where it has neither. The
map's total still follows its targets, so this moves people toward stations and streets. A place
fills up: streets lift it at most 1 + ROAD_MAX_LIFT times, stations at most as in map.station_lift_step.

On top of that a town springs up around a train station in empty country: every year the places near
it close TOWN_GROWTH of the gap to a town of TOWN_SHARE of the map's people (at most
TOWN_PEOPLE_PER_SQUARE_MILE at the station). Places with more people than that are not empty and get
nothing. The stops of long bus and ferry lines do the same, up to LONG_LINE_STRENGTH as strongly.

Such a railroad town also grows as it is built up: every new mile of street in a place near a train
station brings STREET_SETTLERS_PER_MILE people (fewer farther from the station), until it has
STREET_TOWN_PEOPLE_PER_SQUARE_MILE.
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

TOWN_GROWTH = 0.15
TOWN_SHARE = 0.01
TOWN_PEOPLE_PER_SQUARE_MILE = 10_000
STREET_SETTLERS_PER_MILE = 140       # (fewer than the street_growth.PEOPLE_PER_MILE who call for one: it settles down)
STREET_TOWN_PEOPLE_PER_SQUARE_MILE = 20_000
LONG_LINE_MILES = (3.0, 10.0)        # a bus or ferry line this long starts to count ... counts in full
LONG_LINE_STRENGTH = 0.5             # (of a train line's growth close by and of its towns)

_streets: dict = {}                  # {(file, bounds, size): (sorted years, cell number of each)}


_pieces: dict = {}                   # {the same: StreetPieces}

_PIECES_AT_A_TIME = 20_000


def _cells_passed(x, y, counts, width: int, height: int) -> tuple:
    """(cell number, which line) of the cells that lines of ``counts`` points each (grid x, y) pass."""
    piece = np.repeat(np.arange(len(counts)), counts)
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
    inside = (cx >= 0) & (cx <= width) & (cy >= 0) & (cy <= height)
    return (cx * (height + 1) + cy)[inside], np.concatenate(of)[inside]


def _first_openings(cell, street, years) -> tuple:
    """Each street once a cell, with its earliest year there: (cells, streets, years)."""
    order = np.lexsort((years, street, cell))
    cell, street, years = cell[order], street[order], years[order]
    first = np.ones(len(cell), dtype=bool)
    first[1:] = (cell[1:] != cell[:-1]) | (street[1:] != street[:-1])
    return cell[first], street[first], years[first]


class StreetPieces:
    """The pieces of a map's dated streets, in the order of its street file, for counterfactual ones."""
    def __init__(self, data, bounds, width: int, height: int):
        from dated_roads import split_long
        from street_growth import through_streets, town_avenues
        names = bytes(data['names']).decode('utf-8').split('\n')
        points = np.stack([np.cumsum(data['lat_steps'], dtype=np.int32), np.cumsum(data['lon_steps'], dtype=np.int32)], axis=1)
        # Parks and such, where no new streets are built: their outlines, rows of (lat, lon).
        self.open_land = np.split(data['open_land'] / 1e6, np.cumsum(data['open_land_counts'])[:-1]) if len(data['open_land_counts']) else []
        # The file's streets, the main roads in stretches; ``parent``: the street each is part of.
        self.names, rows, counts, self.parent = split_long(
            names, points, data['counts'], through_streets(names, data['ranks']))
        names = self.names
        self.years = data['years'][self.parent]    # historical opening years
        self.file_years = data['years']            # (those of the file's streets)
        self.through = through_streets(names, data['ranks'][self.parent])
        self.avenue = self.through & town_avenues(names, data['ranks'][self.parent])
        lat, lon = points[rows, 0], points[rows, 1]
        ends = np.cumsum(counts)
        x = (lon / 1e6 - bounds['min_lon']) / (bounds['max_lon'] - bounds['min_lon']) * width
        y = (lat / 1e6 - bounds['min_lat']) / (bounds['max_lat'] - bounds['min_lat']) * height
        self.lat, self.lon, self.begins, self.counts = lat, lon, ends - counts, counts
        # Which junction or bend each point is: streets meet where they share one.
        self.vertex = np.unique(lat.astype(np.int64) * 400_000_000 + lon, return_inverse=True)[1].astype(np.int32)
        at = self.begins + counts // 2
        self.middle = (np.clip(np.rint(x[at]), 0, width).astype(np.int64) * (height + 1)
                       + np.clip(np.rint(y[at]), 0, height).astype(np.int64))      # (cell number)
        # Miles of side street (of avenue, for avenues) in the middle's cell up to and with each one,
        # in historical order.
        east = math.cos(math.radians((bounds['min_lat'] + bounds['max_lat']) / 2))
        along = np.concatenate(([0.0], np.cumsum(np.hypot(np.diff(lat / 1e6), np.diff(lon / 1e6) * east) * 69.05)))
        self.miles = along[ends - 1] - along[self.begins]
        order = np.argsort(self.middle, kind='stable')
        cells = self.middle[order]
        first = np.concatenate(([True], cells[1:] != cells[:-1]))
        self.miles_to_here = np.empty(len(counts))
        for kind in (~self.through, self.avenue):
            miles = np.where(kind, self.miles, 0.0)[order]
            total = np.cumsum(miles)
            up_to = total - np.maximum.accumulate(np.where(first, total - miles, 0.0))
            self.miles_to_here[order[kind[order]]] = up_to[kind[order]]
        numbers: dict = {}
        street = np.array([numbers.setdefault(n.rsplit('~', 1)[0], len(numbers)) for n in names], dtype=np.int64)
        found = []                                 # (cell, street, piece), each once
        for first in range(0, len(counts), _PIECES_AT_A_TIME):
            last = min(first + _PIECES_AT_A_TIME, len(counts))
            a, b = int(ends[first] - counts[first]), int(ends[last - 1])
            cell, of = _cells_passed(x[a:b], y[a:b], counts[first:last], width, height)
            both = np.unique(cell * len(counts) + first + of)
            found.append(both)
        both = np.concatenate(found)
        cell, piece = both // len(counts), both % len(counts)
        order = np.lexsort((street[piece], cell))
        self.cell, self.piece = cell[order].astype(np.int32), piece[order].astype(np.int32)
        self.street = street[self.piece].astype(np.int32)

    def joined_to(self, built, wanted):
        """Those of the pieces ``wanted`` that meet a ``built`` one, directly or through each other
        (both and the answer: a bool for each piece)."""
        reached = np.zeros(int(self.vertex.max()) + 1, dtype=bool)
        reached[self.vertex[np.repeat(built, self.counts)]] = True
        found = np.zeros(len(built), dtype=bool)
        waiting = np.flatnonzero(wanted)
        while len(waiting):
            counts = self.counts[waiting]
            starts = np.cumsum(counts) - counts
            vertex = self.vertex[np.repeat(self.begins[waiting] - starts, counts) + np.arange(int(counts.sum()))]
            meets = np.logical_or.reduceat(reached[vertex], starts)
            if not meets.any():
                break
            found[waiting[meets]] = True
            reached[vertex[np.repeat(meets, counts)]] = True
            waiting = waiting[~meets]
        return found

    def cells_with_open_streets(self, opening_years, year: int):
        """The cell number of every street open by ``year``, once for each cell it runs through."""
        is_open = opening_years[self.piece] <= year
        cell, street = self.cell[is_open], self.street[is_open]
        first = np.ones(len(cell), dtype=bool)
        first[1:] = (cell[1:] != cell[:-1]) | (street[1:] != street[:-1])
        return cell[first]


def street_pieces(game_map):
    """The map's StreetPieces (kept), or None on maps without dated streets."""
    from map_preset_loader import get_map_bounds, get_preset_road_data_file
    name = get_preset_road_data_file(game_map)
    bounds = get_map_bounds(getattr(game_map, 'map_preset_name', None)) if name else None
    if not name or not bounds:
        return None
    width, height = int(game_map.width), int(game_map.height)
    key = (name, width, height, bounds['min_lat'], bounds['max_lat'], bounds['min_lon'], bounds['max_lon'])
    pieces = _pieces.get(key)
    if pieces is None:
        with np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), name)) as data:
            pieces = StreetPieces(data, bounds, width, height)
        _pieces.clear()              # (one map at a time)
        _pieces[key] = pieces
    return pieces


def _street_cells(game_map):
    """Every street of the map in every cell it passes through, by historical opening year:
    (years, cells), or None on maps without dated streets."""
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
        numbers: dict = {}           # (the pieces of one street count once in a cell)
        street = np.array([numbers.setdefault(n.rsplit('~', 1)[0], len(numbers))
                           for n in bytes(data['names']).decode('utf-8').split('\n')], dtype=np.int64)
        years, counts = data['years'], data['counts']
        lat = np.cumsum(data['lat_steps'], dtype=np.int32)
        lon = np.cumsum(data['lon_steps'], dtype=np.int32)
    ends = np.cumsum(counts, dtype=np.int64)
    # Each street once a cell, from the year its first piece there opened: worked out for some
    # pieces at a time, which takes little memory, then for what is left of them together.
    cells, streets, opened = [], [], []
    for first in range(0, len(counts), _PIECES_AT_A_TIME):
        last = min(first + _PIECES_AT_A_TIME, len(counts))
        a, b = int(ends[first] - counts[first]), int(ends[last - 1])
        cell, of = _cells_passed((lon[a:b] / 1e6 - bounds['min_lon']) / (bounds['max_lon'] - bounds['min_lon']) * width,
                                 (lat[a:b] / 1e6 - bounds['min_lat']) / (bounds['max_lat'] - bounds['min_lat']) * height,
                                 counts[first:last], width, height)
        for kept, part in zip((cells, streets, opened), _first_openings(cell, street[first + of], years[first + of])):
            kept.append(part)
    cell, _street, opened = _first_openings(*(np.concatenate(part) for part in (cells, streets, opened)))
    order = np.argsort(opened, kind='stable')
    _streets.clear()                 # (one map at a time)
    _streets[key] = (opened[order], cell[order].astype(np.int32))
    return _streets[key]


def street_counts(game_map, year: int) -> dict:
    """{cell: how many streets open by ``year`` run through it}; empty without dated streets."""
    try:
        from street_growth import opening_years, street_state
        state = street_state(game_map)
        if state:
            pieces = street_pieces(game_map)
            cells = pieces.cells_with_open_streets(opening_years(state, pieces.years), int(year))
            more = {(cell, line) for _n, built, cell, line, _flat in state.get('grid') or [] if built <= int(year)}
            cells = np.concatenate([cells, np.array([cell for cell, _line in more], dtype=cells.dtype)])
        else:
            streets = _street_cells(game_map)
            if streets is None:
                return {}
            opened, cells = streets
            cells = cells[:np.searchsorted(opened, int(year), side='right')]
    except Exception:
        return {}
    counts = np.bincount(cells)
    side = int(game_map.height) + 1
    return {(int(c) // side, int(c) % side): int(counts[c]) for c in np.flatnonzero(counts)}


def new_street_miles(game_map, year: int) -> dict:
    """{cell: miles of street built in it in ``year``}; empty without dated streets."""
    from street_growth import opening_years, street_state
    try:
        state = street_state(game_map)
        if not state:                # (history's streets: each new one runs across the place)
            before, across = street_counts(game_map, int(year) - 1), game_map.miles_per_grid_unit()
            return {cell: (n - before.get(cell, 0)) * across
                    for cell, n in street_counts(game_map, int(year)).items() if n > before.get(cell, 0)}
        pieces = street_pieces(game_map)
        new = opening_years(state, pieces.years) == int(year)
        miles = np.bincount(pieces.middle[new], weights=pieces.miles[new])
        east = math.cos(math.radians(float(pieces.lat[0]) / 1e6))
        grid = [(cell, flat) for _name, built, cell, _line, flat in state.get('grid') or [] if built == int(year)]
    except Exception:
        return {}
    side = int(game_map.height) + 1
    found = {(int(c) // side, int(c) % side): float(miles[c]) for c in np.flatnonzero(miles)}
    for cell, flat in grid:
        lat, lon = np.array(flat[0::2]) / 1e6, np.array(flat[1::2]) / 1e6
        place = (int(cell) // side, int(cell) % side)
        found[place] = found.get(place, 0.0) + float(np.hypot(np.diff(lat), np.diff(lon) * east).sum()) * 69.05
    return found


def street_settlers(miles: float, pull: float, people: float, miles_per_grid_unit: float) -> float:
    """How many people ``miles`` of new street bring to a place of ``people`` near a train station
    (``pull``: 1 at it, fading out)."""
    room = STREET_TOWN_PEOPLE_PER_SQUARE_MILE * miles_per_grid_unit ** 2 - people
    return max(0.0, min(room, STREET_SETTLERS_PER_MILE * float(miles) * pull))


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


def long_line_strength(line, miles_per_grid_unit: float) -> float:
    """How much a line's stops count next to train stations: 1 for trains; for buses and ferries
    from 0 (LONG_LINE_MILES[0] or shorter) to LONG_LINE_STRENGTH (LONG_LINE_MILES[1] or longer)."""
    from line import Bus, Ferry
    if not isinstance(line, (Bus, Ferry)):
        return 1.0
    route = line.get_route() or []
    miles = sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(route, route[1:])) * miles_per_grid_unit
    low, high = LONG_LINE_MILES
    return LONG_LINE_STRENGTH * max(0.0, min(1.0, (miles - low) / (high - low)))


def strong_stops(lines, miles_per_grid_unit: float) -> dict:
    """{strength: {(x, y), ...}} of the stops of train lines and of long bus and ferry lines."""
    stops: dict = {}
    for line in lines:
        strength = long_line_strength(line, miles_per_grid_unit)
        if strength > 0:
            stops.setdefault(strength, set()).update(
                (round(float(st.get_x()), 3), round(float(st.get_y()), 3))
                for st in (getattr(line, 'stations', None) or []) if hasattr(st, 'get_x') and hasattr(st, 'get_y'))
    return stops


def town_people(pull: float, total: float, miles_per_grid_unit: float, scale_miles: float) -> float:
    """How many people a cell of a station's town grows to (``pull``: 1 at the station, fading out)."""
    per_square_mile = min(TOWN_PEOPLE_PER_SQUARE_MILE, TOWN_SHARE * total / (math.pi * scale_miles ** 2))
    return pull * per_square_mile * miles_per_grid_unit ** 2


def road_lift_step(lifts: dict, cell, streets: int, wanted: float) -> float:
    """The growth factor a cell with ``streets`` gets this time: ``wanted``, held so that streets lift
    it at most 1 + ROAD_MAX_LIFT times in all (fewer streets, less). Records the new lift."""
    lift = float(lifts.get(cell, 1.0))
    cap = 1.0 + ROAD_MAX_LIFT * road_ratio(streets) / ROAD_GROWTH_RATIO[1]
    step = max(1.0, min(float(wanted), cap / lift))
    if step > 1.0:
        lifts[cell] = lift * step
    return step

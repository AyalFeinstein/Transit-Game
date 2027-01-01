"""How much faster places grow near stations and where there are streets.

Every place has the map's yearly growth rate (in games without counterfactual population its area's own: map.py). It is multiplied by up to
ROAD_GROWTH_RATIO for its streets and by up to STATION_GROWTH_RATIO for the lines people there can take: by
both where it has both. How much depends on how many more people they can get to (travel_access: a matrix of
trips between places, with the times, fares and waits of the commute), not on how many streets or stations there
are. A place that normally shrinks, or hardly grows, gets as much growth added as one growing MIN_GROWTH_RATE
a year gets. The map's total still follows its targets, so this moves people toward stations and streets, but
every place keeps growing a little by itself (OWN_GROWTH), unless its area stagnates (declining_areas). A place
fills up: streets lift it at most 1 + ROAD_MAX_LIFT times, lines at most 1 + STATION_MAX_LIFT times (less where
they add less), and both do less the more crowded it is, nothing at CROWDED_PEOPLE_PER_SQUARE_MILE.

When lines first let the people of a place get about better, it also grows once, by up to OPENING_GROWTH.

On top of that a town springs up around a train station in empty country: every year the places near
it close TOWN_GROWTH of the gap to a town of TOWN_SHARE of the map's people (at most
TOWN_PEOPLE_PER_SQUARE_MILE at the station). Places with more people than that are not empty and get
nothing. The stops of long bus and ferry lines do the same, up to LONG_LINE_STRENGTH as strongly. All of it, and
what follows, is less where the lines take people to few others.

Such a railroad town then grows with its streets: every new mile of street in a place near a train
station brings STREET_SETTLERS_PER_MILE people at once, and every year the place closes
STREET_TOWN_GROWTH of the gap to STREET_TOWN_PEOPLE_PER_MILE people for each mile that stands in it (fewer
farther from the station), up to STREET_TOWN_PEOPLE_PER_SQUARE_MILE. More people call for more
streets (street_growth), and more streets bring more people, until the land is built up.
"""
import math
import os
import threading

import numpy as np

# (``strength``: travel_access.strength, how much streets or lines add to the people a place can get to)
STATION_GROWTH_RATIO = 20.0          # where lines add STATION_FULL_STRENGTH or more
STATION_FULL_STRENGTH = 0.04
STATION_CURVE = 0.2                  # (a line that adds a tenth of that does 63% as much, a hundredth 40%: weak lines count too)
STATION_MAX_LIFT = 10.0
ROAD_GROWTH_RATIO = 4.0              # where streets add ROAD_FULL_STRENGTH or more
ROAD_FULL_STRENGTH = 0.4
ROAD_MAX_LIFT = 3.0
OPENING_GROWTH = (0.10, 0.30)
CROWDED_PEOPLE_PER_SQUARE_MILE = 150_000
MIN_GROWTH_RATE = 0.01               # what the ratios add to a place that shrinks, or grows less than this

# Every place grows a little each year even without stations and streets: at least this, or this part of the
# map's own growth when that is slow; not a stagnating area in decline, below. What stations and streets add is shared out of the rest.
OWN_GROWTH = (0.003, 0.2)
TOWN_NEWCOMERS = 0.4                 # railroad towns come first, with at most this part of the rest

# An area (a square of about STAGNANT_AREA_MILES) where no street opened for STAGNANT_YEARS stagnates: every year
# it has this chance to fall into decline, for some years, losing people (streets and stations, where it has them, add growth to that). Never its last one.
STAGNANT_AREA_MILES = 5.0
STAGNANT_YEARS = 10
DECLINE_CHANCE = 0.05
DECLINE_YEARS = (3, 8)
DECLINE_A_YEAR = (0.01, 0.03)

TOWN_GROWTH = 0.15
TOWN_SHARE = 0.01
TOWN_PEOPLE_PER_SQUARE_MILE = 10_000
STREET_SETTLERS_PER_MILE = 140       # (fewer than the street_growth.PEOPLE_PER_MILE who call for one: it settles down)
STREET_TOWN_PEOPLE_PER_MILE = 800
STREET_TOWN_GROWTH = 0.08
STREET_TOWN_PEOPLE_PER_SQUARE_MILE = 30_000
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
        self.miles_to_here = np.zeros(len(counts))     # (0: other main streets, which nobody asks about)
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


_pieces_lock = threading.Lock()


def _pieces_cache_stamp(path: str, key: tuple) -> str:
    """Changes with the street file, the map's size and the code that works the pieces out."""
    import hashlib
    here = os.path.dirname(os.path.abspath(__file__))
    info = os.stat(path)
    digest = hashlib.sha256(repr((key, info.st_size, info.st_mtime_ns, np.__version__)).encode())
    for module in ('growth_bonus.py', 'street_growth.py', 'dated_roads.py'):
        with open(os.path.join(here, module), 'rb') as f:
            digest.update(f.read())
    return digest.hexdigest()


def _load_pieces(path: str, key: tuple, bounds, width: int, height: int):
    """The StreetPieces of a street file: working them out takes seconds, so they are kept next to it
    (.street_pieces_<file>.pkl, made again when anything they depend on changes)."""
    import pickle
    cache = os.path.join(os.path.dirname(path), f'.street_pieces_{os.path.basename(path)[:-4]}.pkl')
    try:
        stamp = _pieces_cache_stamp(path, key)
    except OSError:                  # (the program without its source files)
        stamp = None
    if stamp:
        try:
            with open(cache, 'rb') as f:
                if pickle.load(f) == stamp:
                    pieces = StreetPieces.__new__(StreetPieces)
                    pieces.__dict__.update(pickle.load(f))
                    return pieces
        except Exception:
            pass                     # (none yet, or unreadable: made again)
    with np.load(path) as data:
        pieces = StreetPieces(data, bounds, width, height)
    if stamp:
        partial = f'{cache}.{os.getpid()}.tmp'
        try:
            with open(partial, 'wb') as f:
                pickle.dump(stamp, f)
                pickle.dump(pieces.__dict__, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(partial, cache)   # (whole or not at all: other copies of the game may be reading it)
        except OSError:
            try:
                os.remove(partial)
            except OSError:
                pass
    return pieces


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
        with _pieces_lock:           # (a game may start while the setup window is still loading them)
            pieces = _pieces.get(key)
            if pieces is None:
                path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
                pieces = _load_pieces(path, key, bounds, width, height)
                _pieces.clear()      # (one map at a time)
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


def street_miles(game_map, year: int) -> tuple:
    """({cell: miles of street standing in it in ``year``}, {cell: those built that year}); empty
    without dated streets."""
    from street_growth import opening_years, street_state
    try:
        state = street_state(game_map)
        if not state:                # (history's streets: each one runs across the place)
            before, across = street_counts(game_map, int(year) - 1), game_map.miles_per_grid_unit()
            now = street_counts(game_map, int(year))
            return ({cell: n * across for cell, n in now.items()},
                    {cell: (n - before.get(cell, 0)) * across for cell, n in now.items() if n > before.get(cell, 0)})
        pieces = street_pieces(game_map)
        years = opening_years(state, pieces.years)
        side = int(game_map.height) + 1
        found = []
        for built in (years <= int(year), years == int(year)):
            miles = np.bincount(pieces.middle[built], weights=pieces.miles[built])
            found.append({(int(c) // side, int(c) % side): float(miles[c]) for c in np.flatnonzero(miles)})
        east = math.cos(math.radians(float(pieces.lat[0]) / 1e6))
        for _name, built, cell, line, flat in state.get('grid') or []:
            if built > int(year):
                continue
            ends = zip(flat[0::2], flat[1::2], flat[2::2], flat[3::2]) if line < 0 else ((*flat[:2], *flat[-2:]),)   # (straight)
            miles = sum(math.hypot(c - a, (d - b) * east) for a, b, c, d in ends) * 69.05e-6
            place = (int(cell) // side, int(cell) % side)
            for totals in found if built == int(year) else found[:1]:
                totals[place] = totals.get(place, 0.0) + miles
        return tuple(found)
    except Exception:
        return {}, {}


def street_settlers(standing: float, new: float, pull: float, people: float, miles_per_grid_unit: float) -> float:
    """How many people its streets bring this year to a place of ``people`` near a train station
    (``pull``: 1 at it, fading out) with ``standing`` miles of them, ``new`` ones among them."""
    most = STREET_TOWN_PEOPLE_PER_SQUARE_MILE * miles_per_grid_unit ** 2
    gap = min(most, STREET_TOWN_PEOPLE_PER_MILE * float(standing)) * pull - people
    return max(0.0, min(most - people, STREET_SETTLERS_PER_MILE * float(new) * pull + STREET_TOWN_GROWTH * max(0.0, gap)))


def room_to_grow(people: float, miles_per_grid_unit: float) -> float:
    """How much of the extra growth a place still gets: 1 when empty, 0 when it is crowded."""
    return max(0.0, 1.0 - people / (CROWDED_PEOPLE_PER_SQUARE_MILE * miles_per_grid_unit ** 2))


def least_growth(before: float, now: float) -> float:
    """The yearly growth every place gets when the map goes from ``before`` people to ``now``: a small part of
    the map's own. When the map loses people it is a loss, larger than the map's by as small a part."""
    most, part = OWN_GROWTH
    change = now / before - 1.0 if before > 0 else 0.0
    return min(most, part * change) if change >= 0 else change - min(most, -part * change)


def _last_openings(game_map, year: int, block: int):
    """The latest year up to ``year`` in which a street opened in each area of ``block`` cells a side (by
    x, y; 0: none ever), or None without dated streets."""
    from street_growth import opening_years, street_state
    side = int(game_map.height) + 1
    last = np.zeros((int(game_map.width) // block + 1, int(game_map.height) // block + 1), dtype=np.int64)
    state = street_state(game_map)
    if state:
        pieces = street_pieces(game_map)
        years, cells = opening_years(state, pieces.years).astype(np.int64), pieces.middle
    else:
        streets = _street_cells(game_map)
        if streets is None:
            return None
        years, cells = streets
    is_open = years <= int(year)
    np.maximum.at(last, (cells[is_open] // side // block, cells[is_open] % side // block), years[is_open])
    for _name, built, cell, _line, _flat in (state.get('grid') or []) if state else ():
        if built <= int(year):
            place = int(cell) // side // block, int(cell) % side // block
            last[place] = max(last[place], built)
    return last


def declining_areas(game_map, year: int, rng) -> tuple:
    """(cells in an area's side, {area: the share of its people it loses this year}) of the stagnating
    areas in decline. Which ones, and until when, is kept in the map's ``_declines``."""
    block = max(1, round(STAGNANT_AREA_MILES / game_map.miles_per_grid_unit()))
    try:
        last = _last_openings(game_map, year, block)
    except Exception:
        last = None
    if last is None:
        return block, {}
    declines = game_map.__dict__.setdefault('_declines', {})      # {area: (its last year, share a year)}
    # (at the start of a game nothing has stagnated yet)
    start = game_map.__dict__.setdefault('_declines_from', int(year) - 1)
    stagnant = np.maximum(last, start) <= int(year) - STAGNANT_YEARS
    for area in list(declines):
        if declines[area][0] < int(year) or not stagnant[area]:   # (over, or new streets came)
            del declines[area]
    for area in zip(*(a.tolist() for a in np.nonzero(stagnant))):
        if area not in declines and rng.random() < DECLINE_CHANCE:
            declines[area] = int(year) + rng.randint(*DECLINE_YEARS) - 1, rng.uniform(*DECLINE_A_YEAR)
    return block, {area: share for area, (_until, share) in declines.items()}


def road_share(strength: float) -> float:
    """How much of the most that streets can do they do, where they add ``strength`` to people's access."""
    return max(0.0, min(1.0, strength / ROAD_FULL_STRENGTH))


def station_share(strength: float) -> float:
    """The same for lines."""
    return max(0.0, min(1.0, strength / STATION_FULL_STRENGTH)) ** STATION_CURVE


def extra_growth(rate: float, roads: float, stations: float) -> tuple:
    """(extra growth a year for its streets, for its lines) of a place whose normal rate is ``rate``
    (``roads``, ``stations``: their road_share and station_share): together
    rate * (streets' ratio * lines' ratio - 1), to add to the rate."""
    rate = max(MIN_GROWTH_RATE, float(rate) if math.isfinite(rate) else 0.0)
    more = (ROAD_GROWTH_RATIO - 1.0) * roads
    return rate * more, rate * (1.0 + more) * (STATION_GROWTH_RATIO - 1.0) * stations


def keep_real_lift(lifts: tuple, cell, steps: tuple, share: float) -> None:
    """Count in ``lifts`` (each just multiplied by its one of ``steps``) only the growth a place really got:
    ``share`` of it (of its logarithm), once the map's growth was shared out. Else places would seem full
    long before they have grown that much, and their streets and lines would do no more for them."""
    share = max(0.0, min(1.0, share))
    for kept, step in zip(lifts, steps):
        if step > 1.0:
            kept[cell] *= step ** (share - 1.0)


def lift_step(lifts: dict, cell, most: float, wanted: float) -> float:
    """The growth factor a cell gets this time for its streets or its lines: ``wanted``, held so that they lift it at
    most 1 + ``most`` times in all (kept in ``lifts``). Records the new lift."""
    lift = float(lifts.get(cell, 1.0))
    step = max(1.0, min(float(wanted), (1.0 + most) / lift))
    if step > 1.0:
        lifts[cell] = lift * step
    return step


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

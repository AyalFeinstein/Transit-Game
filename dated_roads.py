"""The streets of a map whose streets open over time (preset ROAD_DATA_FILE), kept small.

The file (made by generate_nyc_historic_streets.py) holds every street up to today in a few numpy
arrays, sorted by (historical) opening year. Only the streets open by the year being played become road
dictionaries and enter the spatial index; those of later years are added as the game reaches them.
"""
import numpy as np

CELL_SIZE = 0.02          # degrees: the same cells as map_presets_nyc_road_utils
STRETCH_MILES = 0.5       # (counterfactual streets) main roads are built in stretches of about this length
YEARS_AHEAD = 5           # streets are added this many years at a time
_DEGREE_UNITS = 1e6       # points are kept in whole millionths of a degree


def save_dated_roads(path: str, roads: dict, open_land: list = ()) -> None:
    """Write {name: {'street', 'year', 'rank', 'route', ...}} to ``path`` (.npz). Names must be the street
    and a number ("Pearl_Street~3"); streets never close on these maps. ``open_land``: the outlines,
    [(lat, lon), ...], of parks, cemeteries and special locations' grounds, where no new streets are
    built (street_grid)."""
    items = sorted(roads.items(), key=lambda kv: kv[1]['year'])   # (stable: keeps the order in a year)
    names = [name for name, _road in items]
    for name, road in items:
        if name.rsplit('~', 1)[0] != road['street'] or road.get('removed_year') is not None or '\n' in name:
            raise ValueError(f'cannot store road {name!r}')
    points = np.array([p for _n, road in items for p in road['route']], dtype=np.float64).reshape(-1, 2)
    # Steps between points instead of the points: a much smaller file.
    units = np.rint(points * _DEGREE_UNITS).astype(np.int64)
    steps = np.diff(units, axis=0, prepend=np.zeros((1, 2), dtype=np.int64)).astype(np.int32)
    with open(path, 'wb') as f:
        np.savez_compressed(
            f, names=np.frombuffer('\n'.join(names).encode('utf-8'), dtype=np.uint8),
            years=np.array([road['year'] for _n, road in items], dtype=np.int16),
            ranks=np.array([road.get('rank', 0) for _n, road in items], dtype=np.int8),
            counts=np.array([len(road['route']) for _n, road in items], dtype=np.int32),
            lat_steps=steps[:, 0], lon_steps=steps[:, 1], **pack_open_land(open_land))


def pack_open_land(outlines: list) -> dict:
    """The arrays the file keeps for ``open_land``."""
    points = np.array([p for ring in outlines for p in ring], dtype=np.float64).reshape(-1, 2)
    return {'open_land': np.rint(points * _DEGREE_UNITS).astype(np.int32),
            'open_land_counts': np.array([len(ring) for ring in outlines], dtype=np.int32)}


class RoadRoute:
    """A street's points, [(lat, lon), ...], read from the shared array when asked for."""
    __slots__ = ('_points', '_start', '_end')

    def __init__(self, points, start: int, end: int):
        self._points, self._start, self._end = points, start, end

    def __len__(self) -> int:
        return self._end - self._start

    def array(self):
        """The points as an (n, 2) float array."""
        return self._points[self._start:self._end] / _DEGREE_UNITS

    def _list(self) -> list:
        a = self.array()
        return list(zip(a[:, 0].tolist(), a[:, 1].tolist()))

    def __iter__(self):
        return iter(self._list())

    def __getitem__(self, i):
        if isinstance(i, slice):
            return self._list()[i]
        n = self._end - self._start
        if i < 0:
            i += n
        if not 0 <= i < n:
            raise IndexError(i)
        lat, lon = self._points[self._start + i].tolist()
        return (lat / _DEGREE_UNITS, lon / _DEGREE_UNITS)


class CellEntries:
    """The street segments in one cell of the spatial index. Iterating gives (road name, road,
    segment number) one by one; ``runs`` has them as (road name, road, (first, last + 1)), far
    fewer, for callers that only want the roads."""
    __slots__ = ('runs',)

    def __init__(self):
        self.runs = []

    def __iter__(self):
        for name, road, (first, end) in self.runs:
            for i in range(first, end):
                yield (name, road, i)

    def __len__(self) -> int:
        return sum(end - first for _n, _r, (first, end) in self.runs)

    def __bool__(self) -> bool:
        return bool(self.runs)


def cell_roads(entries):
    """(road name, road, _) of a spatial index cell's roads: at least once each, not once per segment."""
    return entries.runs if isinstance(entries, CellEntries) else entries


def split_long(names: list, points, counts, long) -> tuple:
    """Streets in stretches of about STRETCH_MILES where ``long`` (a bool each) says so, so that a
    road can be built bit by bit: (names, point rows of all stretches in turn, points in each, the
    street each is part of). Neighbouring stretches share their end point."""
    counts = np.asarray(counts, dtype=np.int64)
    ends = np.cumsum(counts)
    begins = ends - counts
    degrees = points / _DEGREE_UNITS
    east = np.cos(np.radians(degrees[:, 0].mean()))
    step = np.hypot(np.diff(degrees[:, 0]), np.diff(degrees[:, 1]) * east) * 69.05
    along = np.concatenate(([0.0], np.cumsum(step)))
    length = along[ends - 1] - along[begins]
    parts = np.where(long, np.maximum(1, np.rint(length / STRETCH_MILES)), 1).astype(np.int64)
    of = np.repeat(np.arange(len(counts)), counts)
    part = np.floor((along - along[begins][of]) / np.maximum(length, 1e-9)[of] * parts[of]).astype(np.int64)
    first = np.zeros(len(points), dtype=bool)
    first[1:] = (of[1:] == of[:-1]) & (part[1:] != part[:-1])
    first[ends - 1] = False
    first[begins] = True
    starts = np.flatnonzero(first)
    parent = of[starts]
    lasts = np.append(starts[1:], len(points))            # (the next one's first point is this one's last)
    lasts = np.where(np.append(parent[1:] == parent[:-1], False), lasts, lasts - 1)
    sizes = lasts - starts + 1
    rows = np.repeat(starts - (np.cumsum(sizes) - sizes), sizes) + np.arange(int(sizes.sum()))
    number = np.arange(len(starts)) - np.searchsorted(parent, parent)
    alone = np.bincount(parent, minlength=len(counts))[parent] == 1
    names = [names[p] if one else f'{names[p]}/{k}' for p, k, one in zip(parent.tolist(), number.tolist(), alone.tolist())]
    return names, rows, sizes, parent


class DatedRoads:
    """One map's dated streets, and the spatial index of those loaded so far."""

    def __init__(self, path: str):
        with np.load(path) as data:
            self.names = bytes(data['names']).decode('utf-8').split('\n')
            self.years = data['years']   # (those of the game being played: see follow)
            counts, self.ranks = data['counts'], data['ranks']
            self.points = np.stack([np.cumsum(data['lat_steps'], dtype=np.int64),
                                    np.cumsum(data['lon_steps'], dtype=np.int64)], axis=1).astype(np.int32)
        self.offsets = np.concatenate(([0], np.cumsum(counts, dtype=np.int64)))
        self.history = self.years
        self.change_years = [float(y) for y in np.unique(self.years)]
        self.horizon = None       # streets open by this year are loaded
        self.loaded = np.zeros(len(self.years), dtype=bool)
        self.cuts: dict = {}
        self.grid, self.grid_loaded = [], 0     # streets history never had (street_grid)
        self.state = None         # the game's street state they follow (street_growth)
        self.roads: dict = {}
        self.index: dict = {}
        self.bridge_index: dict = {}

    def follow(self, state) -> bool:
        """Take over a later state of the game's opening years (street_growth; only streets not
        open yet change). True when streets were added."""
        if not state or (self.state and (state['id'] == self.state['id'] or state['year'] < self.state['year'])):
            return False
        from street_growth import NOT_BUILT, opening_years
        if self.state is None:       # (before anything is loaded)
            from street_growth import through_streets
            self.names, rows, counts, parent = split_long(
                self.names, self.points, np.diff(self.offsets), through_streets(self.names, self.ranks))
            self.points, self.history = self.points[rows], self.years[parent]
            self.offsets = np.concatenate(([0], np.cumsum(counts)))
            self.loaded = np.zeros(len(parent), dtype=bool)
        self.state, self.cuts, self.grid = state, state['cuts'], state.get('grid') or []
        self.years = opening_years(state, self.history)
        self.change_years = [float(y) for y in sorted(set(np.unique(self.years).tolist()) | {s[1] for s in self.grid})
                             if y != NOT_BUILT]
        return self._load_missing()

    def ensure_year(self, year: int) -> bool:
        """Load the streets open by ``year`` (and a few years on). True when any were added."""
        if self.horizon is not None and year <= self.horizon:
            return False
        self.horizon = int(year) + YEARS_AHEAD
        return self._load_missing()

    def _load_missing(self) -> bool:
        if self.horizon is None:
            return False
        more, self.grid_loaded = self.grid[self.grid_loaded:], len(self.grid)
        self._load_parts([(name, year, flat) for name, year, _cell, _line, flat in more])
        wanted = np.flatnonzero((self.years <= self.horizon) & ~self.loaded)
        if not len(wanted):
            return bool(more)
        self.loaded[wanted] = True
        cut = [i for i in wanted.tolist() if i in self.cuts]
        whole = wanted[~np.isin(wanted, cut)] if cut else wanted
        if len(whole):
            self._load([self.names[i] for i in whole.tolist()], self.years[whole], self.points,
                       self.offsets[whole], self.offsets[whole + 1])
        # Streets that end at train tracks: each part is a street of its own (of the same name).
        self._load_parts([(f'{self.names[i]}.{k}', self.years[i], flat)
                          for i in cut for k, flat in enumerate(self.cuts[i])])
        return True

    def _load_parts(self, parts: list) -> None:
        """Add streets given as (name, year, [lat, lon, lat, lon...])."""
        if parts:
            ends = np.cumsum([len(flat) // 2 for _n, _y, flat in parts])
            self._load([n for n, _y, _f in parts], np.array([y for _n, y, _f in parts]),
                       np.array([v for _n, _y, flat in parts for v in flat], dtype=np.int32).reshape(-1, 2),
                       np.concatenate(([0], ends[:-1])), ends)

    def _load(self, names: list, years, source, begins, ends) -> None:
        """Add streets whose points are the rows ``begins`` to ``ends`` of ``source``."""
        counts = ends - begins
        starts = np.cumsum(counts) - counts
        points = source[np.repeat(begins - starts, counts) + np.arange(int(counts.sum()))]
        low = np.minimum.reduceat(points, starts, axis=0) / _DEGREE_UNITS
        high = np.maximum.reduceat(points, starts, axis=0) / _DEGREE_UNITS
        new = []
        for name, year, a, b, (lat0, lon0), (lat1, lon1) in zip(
                names, years.tolist(), begins.tolist(),
                ends.tolist(), low.tolist(), high.tolist()):
            road = {'street': name.rsplit('~', 1)[0], 'year': year, 'removed_year': None,
                    'route': RoadRoute(source, a, b),
                    'bounds': {'min_lat': lat0, 'max_lat': lat1, 'min_lon': lon0, 'max_lon': lon1}}
            self.roads[name] = road
            new.append((name, road))
        self._index(new, points, starts, counts)

    def _index(self, new: list, points, starts, counts) -> None:
        """Add the new streets' segments to every cell each one passes through."""
        degrees = points / _DEGREE_UNITS
        cells = np.trunc(degrees / CELL_SIZE).astype(np.int64)
        road_of = np.repeat(np.arange(len(new)), counts)
        a = np.nonzero(road_of[:-1] == road_of[1:])[0]          # first point of each segment
        seg_road = road_of[a]
        seg_no = a - starts[seg_road]
        steps = (np.abs(degrees[a + 1] - degrees[a]).max(axis=1) / (CELL_SIZE * 0.5)).astype(np.int64)
        moves = (cells[a] != cells[a + 1]).any(axis=1)
        parts = [(cells[a], seg_road, seg_no)]
        two = moves & (steps <= 1)
        parts.append((cells[a + 1][two], seg_road[two], seg_no[two]))
        extra = []
        for k in np.nonzero(moves & (steps > 1))[0].tolist():   # (longer than a cell: a few)
            (lat0, lon0), (lat1, lon1) = degrees[a[k]].tolist(), degrees[a[k] + 1].tolist()
            n = int(steps[k])
            through = {(int((lat0 + (lat1 - lat0) * t / n) / CELL_SIZE),
                        int((lon0 + (lon1 - lon0) * t / n) / CELL_SIZE)) for t in range(n + 1)}
            through.discard(tuple(cells[a[k]].tolist()))
            extra.extend((c[0], c[1], int(seg_road[k]), int(seg_no[k])) for c in through)
        if extra:
            e = np.array(extra, dtype=np.int64)
            parts.append((e[:, :2], e[:, 2], e[:, 3]))
        cell = np.concatenate([p[0] for p in parts])
        road = np.concatenate([p[1] for p in parts])
        seg = np.concatenate([p[2] for p in parts])
        order = np.lexsort((seg, road, cell[:, 1], cell[:, 0]))
        cell, road, seg = cell[order], road[order], seg[order]
        if not len(seg):
            return
        breaks = np.nonzero((np.diff(cell, axis=0) != 0).any(axis=1) | (np.diff(road) != 0) | (np.diff(seg) != 1))[0] + 1
        heads = np.concatenate(([0], breaks))
        tails = np.concatenate((breaks, [len(seg)])) - 1
        is_bridge = [('bridge' in n.lower()) or ('tunnel' in n.lower()) for n, _r in new]
        for (clat, clon), r, s0, s1 in zip(cell[heads].tolist(), road[heads].tolist(),
                                           seg[heads].tolist(), seg[tails].tolist()):
            name, data = new[r]
            run = (name, data, (s0, s1 + 1))
            for index in ((self.index, self.bridge_index) if is_bridge[r] else (self.index,)):
                entries = index.get((clat, clon))
                if entries is None:
                    entries = index[(clat, clon)] = CellEntries()
                entries.runs.append(run)

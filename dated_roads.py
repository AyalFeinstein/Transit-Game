"""The streets of a map whose streets open over time (preset ROAD_DATA_FILE), kept small.

The file (made by generate_nyc_historic_streets.py) holds every street up to today in a few numpy
arrays, sorted by opening year. Only the streets open by the year being played become road
dictionaries and enter the spatial index; those of later years are added as the game reaches them.
"""
import numpy as np

CELL_SIZE = 0.02          # degrees: the same cells as map_presets_nyc_road_utils
YEARS_AHEAD = 5           # streets are added this many years at a time
_DEGREE_UNITS = 1e6       # points are kept in whole millionths of a degree


def save_dated_roads(path: str, roads: dict) -> None:
    """Write {name: {'street', 'year', 'route', ...}} to ``path`` (.npz). Names must be the street
    and a number ("Pearl_Street~3"); streets never close on these maps."""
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
            counts=np.array([len(road['route']) for _n, road in items], dtype=np.int32),
            lat_steps=steps[:, 0], lon_steps=steps[:, 1])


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


class DatedRoads:
    """One map's dated streets, and the spatial index of those loaded so far."""

    def __init__(self, path: str):
        with np.load(path) as data:
            self.names = bytes(data['names']).decode('utf-8').split('\n')
            self.years = data['years']
            counts = data['counts']
            self.points = np.stack([np.cumsum(data['lat_steps'], dtype=np.int64),
                                    np.cumsum(data['lon_steps'], dtype=np.int64)], axis=1).astype(np.int32)
        self.offsets = np.concatenate(([0], np.cumsum(counts, dtype=np.int64)))
        self.change_years = [float(y) for y in np.unique(self.years)]
        self.horizon = None       # streets open by this year are loaded
        self.loaded = 0           # how many: the first ones, as they are sorted by year
        self.roads: dict = {}
        self.index: dict = {}
        self.bridge_index: dict = {}

    def ensure_year(self, year: int) -> bool:
        """Load the streets open by ``year`` (and a few years on). True when any were added."""
        if self.horizon is not None and year <= self.horizon:
            return False
        self.horizon = int(year) + YEARS_AHEAD
        end = int(np.searchsorted(self.years, self.horizon, side='right'))
        first, self.loaded = self.loaded, end
        if end <= first:
            return False
        self._load(first, end)
        return True

    def _load(self, first: int, end: int) -> None:
        offsets = self.offsets[first:end + 1]
        base = int(offsets[0])
        points = self.points[base:int(offsets[-1])]
        starts = (offsets[:-1] - base)
        low = np.minimum.reduceat(points, starts, axis=0) / _DEGREE_UNITS
        high = np.maximum.reduceat(points, starts, axis=0) / _DEGREE_UNITS
        new = []
        for name, year, a, b, (lat0, lon0), (lat1, lon1) in zip(
                self.names[first:end], self.years[first:end].tolist(), offsets[:-1].tolist(),
                offsets[1:].tolist(), low.tolist(), high.tolist()):
            road = {'street': name.rsplit('~', 1)[0], 'year': year, 'removed_year': None,
                    'route': RoadRoute(self.points, a, b),
                    'bounds': {'min_lat': lat0, 'max_lat': lat1, 'min_lon': lon0, 'max_lon': lon1}}
            self.roads[name] = road
            new.append((name, road))
        self._index(new, points, starts, np.diff(offsets))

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

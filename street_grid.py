"""New street grids, for counterfactual streets: where the real ones are not enough.

A town (GRID_PEOPLE_PER_SQUARE_MILE) that calls for more side streets than history ever built there
gets new ones, in blocks of BLOCK_M metres: where history has no streets for CLEAR_M metres
around, on dry land, not in parks, cemeteries or special locations' grounds, at most GRID_MILES_A_YEAR in each map cell a year, and only joined to streets that stand. So a
grid spreads over its cell, and into the next one as that fills up. It never runs through another grid:
its streets go on only as far as the first of history's streets (built yet or not) they reach, end
there when it stands. Every one of its streets connects to others: it starts from a standing street or a
crossing of the grid, and ends at one too, never in the middle of a block (nor at a street that is
not built yet or at ground-level train tracks: it stops at the last crossing before them). When one of
history's streets opens beside the grid later, the streets that stopped before it go on to join it.

In a very crowded place (NUMBERED_PEOPLE_PER_SQUARE_MILE) they are numbered, elsewhere they have names
made up by Faker; a street that goes on from one built before keeps its name (a number only where it is crowded). Now and then
(ODD_STREET_CHANCE) a grid gets a street of its own that keeps to no direction: it runs slantwise from
corner to corner, straight or winding, under a made-up name.

The street state (street_growth) keeps them in 'grid': [(name, year, cell number, line, [lat, lon,
lat, lon...] in millionths of a degree), ...], only ever added to. ``line``: which line of the
lattice, even for east-west streets, odd for north-south avenues; below zero for a slanting one.
"""
import math
import random
import re

import numpy as np

GRID_PEOPLE_PER_SQUARE_MILE = 2_000
NUMBERED_PEOPLE_PER_SQUARE_MILE = 20_000
ODD_STREET_CHANCE = 0.3          # a year, for a map cell whose grid has none in or beside it
ODD_STREET_BLOCKS = (3, 12)      # how many blocks it crosses
ODD_STREET_CURVE_M = 22.0        # how far a winding one swings to each side (half of them are straight)
ODD_STREET_CLEAR_M = 15.0        # from history's streets and train tracks
GRID_MILES_A_YEAR = 1.5
BLOCK_M = (90.0, 220.0)          # between streets, between avenues
CLEAR_M = 70.0                   # most of a new street is farther than this from every real one, built yet or not
SHORTEST_M = 60.0
REACH_M = BLOCK_M[1] + 2 * CLEAR_M   # how far outside a cell its streets, and what they join, can lie
NEW_CELLS_A_YEAR = 40            # at most so many map cells are looked at for the first time a year, the most crowded first
SAMPLE_M = 20.0
_METRES = 111_320.0              # in a degree of latitude

_plans: dict = {}                # {(map, cell number): (what it was made from, the new streets with room)}
_open: dict = {}                 # {(map, cell number): _gaps' answer}


class _Frame:
    """The lattice of a map: metres east and north of its south-west corner."""
    def __init__(self, game_map):
        from map_preset_loader import get_map_bounds, get_preset_water_mask
        b = get_map_bounds(game_map.map_preset_name)
        self.name = game_map.map_preset_name, game_map.width, game_map.height
        self.lat0, self.lon0 = b['min_lat'], b['min_lon']
        self.east = _METRES * math.cos(math.radians((b['min_lat'] + b['max_lat']) / 2))
        self.cell_w = (b['max_lon'] - b['min_lon']) * self.east / game_map.width
        self.cell_h = (b['max_lat'] - b['min_lat']) * _METRES / game_map.height
        self.side = int(game_map.height) + 1
        self.water = get_preset_water_mask(game_map)

    def box(self, cell: int) -> tuple:
        x, y = divmod(int(cell), self.side)
        return (x - 0.5) * self.cell_w, (y - 0.5) * self.cell_h, (x + 0.5) * self.cell_w, (y + 0.5) * self.cell_h

    def metres(self, lat, lon) -> tuple:
        return (np.asarray(lon) - self.lon0) * self.east, (np.asarray(lat) - self.lat0) * _METRES

    def units(self, x: float, y: float) -> list:
        return [round((self.lat0 + y / _METRES) * 1e6), round((self.lon0 + x / self.east) * 1e6)]

    def is_dry(self, x: float, y: float) -> bool:
        if self.water is None:
            return True
        return not self.water.is_water_latlon(self.lat0 + y / _METRES, self.lon0 + x / self.east)

    def are_dry(self, points) -> np.ndarray:
        """is_dry for many points (rows of x, y)."""
        if self.water is None:
            return np.ones(len(points), dtype=bool)
        return ~self.water.are_water_latlon(self.lat0 + points[:, 1] / _METRES, self.lon0 + points[:, 0] / self.east)


def _crossings(across: float, axis: int, segments) -> list:
    """Where the line x = across (axis 1) or y = across (axis 0) meets the segments (x0, y0, x1, y1)."""
    if not len(segments):
        return []
    a, b = segments[:, 1 - axis], segments[:, 3 - axis]
    hit = (np.minimum(a, b) <= across) & (np.maximum(a, b) > across)
    a, b, s = a[hit], b[hit], segments[hit]
    return (s[:, axis] + (s[:, 2 + axis] - s[:, axis]) * (across - a) / (b - a)).tolist()


def _distance(points, segments):
    """From each point to the nearest of the segments."""
    if not len(segments):
        return np.full(len(points), np.inf)
    x, y = points[:, 0, None], points[:, 1, None]
    x0, y0 = segments[:, 0], segments[:, 1]
    dx, dy = segments[:, 2] - x0, segments[:, 3] - y0
    x, y = x - x0, y - y0
    t = np.clip((x * dx + y * dy) / np.maximum(dx * dx + dy * dy, 1e-9), 0.0, 1.0)
    x, y = x - t * dx, y - t * dy
    return np.sqrt((x * x + y * y).min(axis=1))


def _edges(rings) -> tuple:
    """The edges (x0, y0, x1, y1) of all the rings (rows of x, y), and the number of each one's ring."""
    if not len(rings):
        return np.empty((0, 4)), np.empty(0, dtype=np.int64)
    return (np.concatenate([np.concatenate([ring, np.roll(ring, -1, axis=0)], axis=1) for ring in rings]),
            np.repeat(np.arange(len(rings)), [len(ring) for ring in rings]))


def _inside(points, edges: tuple) -> np.ndarray:
    """Which of the points are inside any of the rings that have these _edges."""
    edge, ring = edges
    if not len(points) or not len(edge):
        return np.zeros(len(points), dtype=bool)
    x, y = points[:, 0, None], points[:, 1, None]
    # (no other edge can count)
    beside = ((np.minimum(edge[:, 1], edge[:, 3]) <= y.max()) & (np.maximum(edge[:, 1], edge[:, 3]) >= y.min())
              & (edge[:, 1] != edge[:, 3]))
    if not beside.any():
        return np.zeros(len(points), dtype=bool)
    (x0, y0, x1, y1), ring = edge[beside].T, ring[beside]
    cuts = ((y0 > y) != (y1 > y)) & (x < x0 + (x1 - x0) * (y - y0) / (y1 - y0))
    first = np.flatnonzero(np.diff(ring, prepend=-1))
    return (np.add.reduceat(cuts, first, axis=1, dtype=np.int64) % 2 == 1).any(axis=1)


def _span(box, axis: int) -> tuple:
    """The stretch of a lattice line that belongs to a cell: from crossing to crossing, so that each cell
    goes on exactly where the one before it ends."""
    gap = BLOCK_M[1 - axis]
    return math.ceil(box[axis] / gap) * gap, math.ceil(box[axis + 2] / gap) * gap


def _gaps(frame, cell: int, real, parks) -> list:
    """The lattice's lines in a cell that run through land without streets: [(line, sample numbers,
    whether each sample can be built on, whether it is far from every ``real`` street, where it crosses
    those), ...]."""
    box, lines = frame.box(cell), []
    parks = [p for p in parks if p[:, 0].min() <= box[2] + REACH_M and p[:, 0].max() >= box[0] - REACH_M
             and p[:, 1].min() <= box[3] + REACH_M and p[:, 1].max() >= box[1] - REACH_M]
    parks = _edges(parks)
    for axis in (0, 1):                                # (0: east-west streets, 1: avenues)
        gap = BLOCK_M[axis]
        begin, end = _span(box, axis)
        beyond = math.ceil((CLEAR_M + SAMPLE_M) / SAMPLE_M) + 1
        numbers = np.arange(math.floor(begin / SAMPLE_M) - beyond, math.ceil(end / SAMPLE_M) + beyond + 1)
        for n in range(math.ceil(box[1 - axis] / gap), math.ceil(box[3 - axis] / gap)):
            line, across = 2 * n + axis, n * gap
            places = np.stack([numbers * SAMPLE_M, np.full(len(numbers), across)][::1 if axis == 0 else -1], axis=1)
            beside = real[(np.maximum(real[:, 1 - axis], real[:, 3 - axis]) >= across - CLEAR_M)
                          & (np.minimum(real[:, 1 - axis], real[:, 3 - axis]) <= across + CLEAR_M)]
            far = _distance(places, beside) > CLEAR_M
            if not far.any():
                continue
            # (only the land far from streets matters, and what a new one crosses to join the nearest)
            reach = math.ceil((CLEAR_M + SAMPLE_M) / SAMPLE_M)
            free = np.convolve(far, np.ones(2 * reach + 1), mode='same') > 0
            free[free] = ~_inside(places[free], parks)
            lines.append((line, numbers, free, far, places))
    if not lines:
        return []
    # (the shore is looked at once for all of them: much faster than point by point)
    dry = frame.are_dry(np.concatenate([places[free] for _line, _numbers, free, _far, places in lines]))
    found, at = [], 0
    for line, numbers, free, far, _places in lines:
        some = int(free.sum())
        free[free] = dry[at:at + some]
        at += some
        if (free & far).any():
            axis = line % 2
            found.append((line, numbers, free, far, _crossings((line // 2) * BLOCK_M[axis], axis, real)))
    return found


def _plan(frame, cell: int, gaps: list, streets, tracks) -> list:
    """The new streets there is room for in a cell's ``gaps``, between its standing ``streets``
    (segments in metres): [(line, from, to, whether each end joins a standing street), ...]. An end that
    joins none is at a crossing of the lattice."""
    from street_growth import SETBACK_M
    box, found = frame.box(cell), []
    for line, numbers, free, far, real in gaps:
        axis = line % 2
        (begin, end), across, gap = _span(box, axis), (line // 2) * BLOCK_M[axis], BLOCK_M[1 - axis]
        standing = np.array(_crossings(across, axis, streets))
        rails = _crossings(across, axis, tracks)

        def reach(at: float, way: int) -> tuple:
            """(where a street through clear land up to ``at`` ends, going ``way``, whether it joins a street there)."""
            nearest = min((s for s in real if 0 <= (s - at) * way <= CLEAR_M + SAMPLE_M), key=lambda s: abs(s - at), default=None)
            if nearest is None or not len(standing) or np.abs(standing - nearest).min() > 0.01:
                return at, False
            between = (numbers * SAMPLE_M - at) * way
            if not free[(between >= 0) & (between <= abs(nearest - at))].all():
                return at, False
            return nearest, True

        clear = np.flatnonzero(np.diff(np.concatenate(([0], (free & far).astype(int), [0]))))
        for i, j in zip(clear[0::2].tolist(), clear[1::2].tolist()):
            at_lo, at_hi = float(numbers[i] * SAMPLE_M), float(numbers[j - 1] * SAMPLE_M)
            if at_hi <= begin or at_lo >= end:
                continue
            # (the cells before and after this one build what lies in them)
            lo, joins_lo = reach(at_lo, -1) if at_lo >= begin else (begin, False)
            hi, joins_hi = reach(at_hi, 1) if at_hi <= end else (end, False)
            stops = sorted(s for s in rails if lo < s < hi)
            ends = [lo] + [v for s in stops for v in (s - SETBACK_M, s + SETBACK_M)] + [hi]
            for k in range(0, len(ends), 2):
                a, b = ends[k], ends[k + 1]
                joins_a, joins_b = joins_lo and k == 0, joins_hi and k + 2 == len(ends)
                # (no end in the middle of a block)
                a = a if joins_a else math.ceil(a / gap - 1e-6) * gap
                b = b if joins_b else math.floor(b / gap + 1e-6) * gap
                if b - a >= (1.0 if a == begin or b == end else SHORTEST_M):
                    found.append((line, a, b, joins_a, joins_b))
    return found


def _unbuilt(begin: float, end: float, built) -> list:
    """The parts of a street that the ``built`` stretches of its line leave: [(from, to, whether each end
    goes on from one of them), ...]."""
    left, at, goes_on = [], begin, False
    for a, b in sorted(built):
        if b <= at - 1.0 or a >= end + 1.0:
            continue
        if a > at + 1.0:
            left.append((at, a, goes_on, True))
        at, goes_on = max(at, b), True
    if end > at + 1.0:
        left.append((at, end, goes_on, False))
    return left


def _points(frame, line: int, begin: float, end: float) -> list:
    """A new street's points: its ends and every crossing with the lattice's other lines."""
    axis, gap = line % 2, BLOCK_M[1 - line % 2]
    across = (line // 2) * BLOCK_M[axis]
    stops = [begin] + [n * gap for n in range(math.floor(begin / gap) + 1, math.ceil(end / gap))] + [end]
    return [v for s in stops for v in frame.units(*((s, across) if axis == 0 else (across, s)))]


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _numbered(frame, game_map, cell: int, line: int) -> str:
    """Numbered from the middle of the nearest town ("North_7th_Street")."""
    x, y = divmod(int(cell), frame.side)
    centers = getattr(game_map, '_population_centers', None) or [{'x': game_map.width / 2, 'y': game_map.height / 2}]
    town = min(centers, key=lambda c: math.hypot(c['x'] - x, c['y'] - y))
    middle = town['x'] * frame.cell_w if line % 2 else town['y'] * frame.cell_h
    n = line // 2 - round(middle / BLOCK_M[line % 2])
    side = (('East' if n >= 0 else 'West') if line % 2 else ('North' if n >= 0 else 'South'))
    return f"{side}_{_ordinal(abs(n) + 1)}_{'Avenue' if line % 2 else 'Street'}"


_faker = None
_NUMBER = re.compile(r'_\d')


def _made_up(kinds: tuple, rng, taken: set):
    """A street name made up by Faker ("Hartman_Street") that no grid street has (None without Faker)."""
    global _faker
    if _faker is None:
        try:
            from faker import Faker
        except ImportError:
            return None
        _faker = Faker('en_US')
    _faker.seed_instance(rng.getrandbits(32))
    for _ in range(50):
        first = _faker.last_name() if rng.random() < 0.75 else _faker.first_name()
        name = f"{first.replace(' ', '_').replace(chr(39), '')}_{rng.choice(kinds)}"
        if name not in taken:
            break
    return name


class _Names:
    """The names of the grid's streets: a street keeps its name along its whole line of the lattice."""
    def __init__(self, frame, game_map, people, crowd: float, rng, grid: list):
        self.frame, self.map, self.people, self.crowd, self.rng = frame, game_map, people, crowd, rng
        self.taken, self.on_line = set(), {}           # {line: [(from, to, name), ...]}
        for name, _year, _cell, line, flat in grid:
            if line >= 0:
                self._note(name.rsplit('~', 1)[0], line, flat)
            self.taken.add(name.rsplit('~', 1)[0])

    def _ends(self, line: int, flat: list) -> tuple:
        x, y = self.frame.metres(np.array(flat[0::2]) / 1e6, np.array(flat[1::2]) / 1e6)
        along = y if line % 2 else x
        return float(along[0]), float(along[-1])

    def _note(self, name: str, line: int, flat: list) -> str:
        self.on_line.setdefault(line, []).append((*self._ends(line, flat), name))
        self.taken.add(name)
        return name

    def of(self, cell: int, line: int, flat: list) -> str:
        a, b = self._ends(line, flat)
        made_up = self.people[cell] < self.crowd
        apart, name = min(((max(lo - b, a - hi, 0.0), name) for lo, hi, name in self.on_line.get(line, ())
                           if not (made_up and _NUMBER.search(name))), default=(math.inf, None))
        if apart > 300.0:                              # (it does not go on from another)
            name = None
            if made_up:
                name = _made_up(('Avenue', 'Avenue', 'Road') if line % 2 else ('Street', 'Street', 'Lane'), self.rng, self.taken)
            name = name or _numbered(self.frame, self.map, cell, line)
        return self._note(name, line, flat)


def _odd_street(frame, cell: int, grid: list, real, rails, parks, rng):
    """A street that keeps to none of its grid's directions: from corner to corner of the blocks in and
    around ``cell``, one block over and one up each time. Its points, or None where it has no room."""
    corners = ({}, {})                                 # {line's number: its points} of the streets, of the avenues
    for _name, _year, _cell, line, flat in grid:
        corners[line % 2].setdefault(line // 2, set()).update(zip(flat[0::2], flat[1::2]))

    def corner(i: int, j: int):
        point = tuple(frame.units(i * BLOCK_M[1], j * BLOCK_M[0]))
        return point if point in corners[0].get(j, ()) and point in corners[1].get(i, ()) else None
    box = frame.box(cell)
    starts = [(i, j) for j in corners[0] for i in corners[1]
              if box[0] <= i * BLOCK_M[1] <= box[2] and box[1] <= j * BLOCK_M[0] <= box[3] and corner(i, j)]
    rng.shuffle(starts)
    winding = rng.random() < 0.5
    solid = np.concatenate([real, rails]) if len(rails) else real

    def block(i, j, ways, bend) -> list:
        """The points from corner (i, j) to the next one, or None when it is not clear."""
        dx, dy = ways[0] * BLOCK_M[1], ways[1] * BLOCK_M[0]
        length, t = math.hypot(dx, dy), np.linspace(0.0, 1.0, 9)
        swing = bend * ODD_STREET_CURVE_M * np.sin(np.pi * t)
        points = np.stack([i * BLOCK_M[1] + t * dx - swing * dy / length, j * BLOCK_M[0] + t * dy + swing * dx / length], axis=1)
        inner = points[1:-1]
        if (_distance(inner, solid) <= ODD_STREET_CLEAR_M).any() or _inside(points, _edges(parks)).any() \
                or not all(frame.is_dry(*p) for p in points.tolist()):
            return None
        return inner.tolist() if bend else []
    wanted = rng.randint(*ODD_STREET_BLOCKS)
    for i, j in starts[:40]:
        ways = rng.choice((-1, 1)), rng.choice((-1, 1))
        flat, blocks, bend = list(corner(i, j)), 0, (rng.choice((-1, 1)) if winding else 0)
        while blocks < wanted:
            after = corner(i + ways[0], j + ways[1])
            inner = block(i, j, ways, bend) if after else None
            if inner is None:
                break
            for x, y in inner:
                flat += frame.units(x, y)
            flat += after
            i, j, bend, blocks = i + ways[0], j + ways[1], -bend, blocks + 1
        if blocks >= ODD_STREET_BLOCKS[0]:
            return flat
    return None


def grow(game_map, pieces, stands, people, year: int, grid: list, tracks) -> list:
    """The grid streets built in ``year``. ``stands``: which of the ``pieces`` do; ``people``: of each
    cell; ``grid``: the grid streets so far; ``tracks``: of the ground-level train lines."""
    from street_growth import PEOPLE_PER_MILE
    frame = _Frame(game_map)
    crowded = np.flatnonzero(people >= GRID_PEOPLE_PER_SQUARE_MILE * game_map.miles_per_grid_unit() ** 2)
    empty = getattr(game_map, '_uninhabited_cell_caps', None) or {}
    crowded = [c for c in crowded.tolist() if divmod(c, frame.side) not in empty]
    if not crowded:
        return []
    rng = random.Random(f"{frame.name} {year} {len(grid)}")
    names = _Names(frame, game_map, people, NUMBERED_PEOPLE_PER_SQUARE_MILE * game_map.miles_per_grid_unit() ** 2, rng, grid)
    side_miles = np.bincount(pieces.middle, weights=np.where(stands & ~pieces.through, pieces.miles, 0.0),
                             minlength=len(people))
    built, corners = {}, set()                         # {line: [(from, to), ...]}, the points of the grid
    with_grid = set()                                  # its cells
    for _name_, _year, cell, line, flat in grid:
        x, y = frame.metres(np.array(flat[0::2]) / 1e6, np.array(flat[1::2]) / 1e6)
        if line < 0:                                   # (a slanting one)
            side_miles[cell] += float(np.hypot(np.diff(x), np.diff(y)).sum()) / 1609.34
            continue
        along = y if line % 2 else x
        with_grid.add(cell)
        built.setdefault(line, []).append((float(along[0]), float(along[-1])))
        side_miles[cell] += (along[-1] - along[0]) / 1609.34
        corners.update(zip(flat[0::2], flat[1::2]))
    if len(tracks):
        x0, y0 = frame.metres(tracks[:, 0], tracks[:, 1])
        x1, y1 = frame.metres(tracks[:, 2], tracks[:, 3])
        tracks = np.stack([x0, y0, x1, y1], axis=1)

    def surroundings(cell: int) -> tuple:
        """The street pieces in the cell and in those around it, and the parks there."""
        here = np.concatenate([pieces.piece[slice(*np.searchsorted(pieces.cell, (first, first + 3)))]
                               for first in (cell - 1 - frame.side, cell - 1, cell - 1 + frame.side)])
        w, s, e, n = frame.box(cell)
        w, s, e, n = w - frame.cell_w, s - frame.cell_h, e + frame.cell_w, n + frame.cell_h
        return np.unique(here), [p for p, b in zip(*_parks(frame, pieces)) if b[0] <= e and b[2] >= w and b[1] <= n and b[3] >= s]
    waiting, connectors, room, first_looks = [], [], {}, 0
    for cell in sorted(crowded, key=lambda c: -people[c]):
        room[cell] = min(GRID_MILES_A_YEAR, people[cell] / PEOPLE_PER_MILE - side_miles[cell])
        if room[cell] <= 0 and cell not in with_grid:  # (a full grid still joins the streets that open beside it)
            continue
        box = frame.box(cell)
        gaps = _open.get((frame.name, cell))
        if gaps is None:
            first_looks += 1
            if first_looks > NEW_CELLS_A_YEAR:
                room[cell] = 0.0
                continue
        here, parks = surroundings(cell)
        if gaps is None:
            gaps = _open[(frame.name, cell)] = _gaps(frame, cell, _near(_segments(frame, pieces, here), box, REACH_M), parks)
        if not gaps:
            continue
        here = here[stands[here]]
        near = _near(_segments(frame, pieces, here), box, REACH_M)
        rails = _near(tracks, box, REACH_M) if len(tracks) else np.empty((0, 4))
        made_from = (near.tobytes(), rails.tobytes())
        known = _plans.get((frame.name, cell))
        if known is None or known[0] != made_from:
            known = made_from, _plan(frame, cell, gaps, near, rails)
            while len(_plans) >= 3000:
                _plans.pop(next(iter(_plans)))
            _plans[(frame.name, cell)] = known
        for line, begin, end, joins_begin, joins_end in known[1]:
            for a, b, goes_on_a, goes_on_b in _unbuilt(begin, end, built.get(line, ())):
                tied_a, tied_b = goes_on_a or joins_begin and a == begin, goes_on_b or joins_end and b == end
                street = cell, line, _points(frame, line, a, b), tied_a or tied_b, (b - a) / 1609.34
                if tied_a and tied_b and (goes_on_a or goes_on_b) and b - a <= CLEAR_M + BLOCK_M[1]:
                    connectors.append(street)          # (it closes a gap between two streets that stand)
                elif b - a >= SHORTEST_M or goes_on_a or goes_on_b or begin == a and end == b:
                    waiting.append(street)
    # Outward from what stands, the most crowded cells first.
    waiting.sort(key=lambda w: (-people[w[0]], w[0], -w[4]))
    new, added = [], True
    for cell, line, flat, _joined, miles in connectors:
        corners.update(zip(flat[0::2], flat[1::2]))
        room[cell] -= miles
        new.append((f"{names.of(cell, line, flat)}~g{len(grid) + len(new)}", int(year), cell, line, flat))
    while added:
        added, left = False, []
        for street in waiting:
            cell, line, flat, joined, miles = street
            if room[cell] <= 0:
                continue
            points = list(zip(flat[0::2], flat[1::2]))
            if joined or not corners.isdisjoint(points):
                corners.update(points)
                room[cell] -= miles
                new.append((f"{names.of(cell, line, flat)}~g{len(grid) + len(new)}", int(year), cell, line, flat))
                added = True
            else:
                left.append(street)
        waiting = left
    # Now and then a street that keeps to no direction, inside a grid that has none yet.
    near = [frame.side * dx + dy for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    streets, have = {}, set()
    for street in grid + new:
        if street[3] < 0:
            have.add(street[2])
        else:
            streets.setdefault(street[2], []).append(street)
    for cell in crowded:
        if cell not in streets or rng.random() >= ODD_STREET_CHANCE:
            continue
        around = [cell + d for d in near]
        if not have.isdisjoint(around):
            continue
        here, parks = surroundings(cell)
        flat = _odd_street(frame, cell, [s for c in around for s in streets.get(c, ())],
                           _segments(frame, pieces, here), tracks if len(tracks) else np.empty((0, 4)), parks, rng)
        name = flat and _made_up(('Way', 'Road', 'Lane', 'Drive', 'Boulevard', 'Row'), rng, names.taken)
        if name:
            names.taken.add(name)
            have.add(cell)
            new.append((f"{name}~g{len(grid) + len(new)}", int(year), cell, -1, flat))
    return new


def _parks(frame, pieces) -> tuple:
    """(the map's parks and such as rows of x, y in metres, their boxes), kept with the pieces."""
    if '_parks_in_metres' not in pieces.__dict__:
        rings = [np.stack(frame.metres(ring[:, 0], ring[:, 1]), axis=1) for ring in pieces.open_land]
        pieces._parks_in_metres = rings, [(*r.min(axis=0), *r.max(axis=0)) for r in rings]
    return pieces._parks_in_metres


def _segments(frame, pieces, numbers):
    """The segments of some of the pieces, in metres: rows of (x0, y0, x1, y1)."""
    if not len(numbers):
        return np.empty((0, 4))
    counts = pieces.counts[numbers]
    starts = np.cumsum(counts) - counts
    at = np.repeat(pieces.begins[numbers] - starts, counts) + np.arange(int(counts.sum()))
    of = np.repeat(np.arange(len(numbers)), counts)
    x, y = frame.metres(pieces.lat[at] / 1e6, pieces.lon[at] / 1e6)
    a = np.flatnonzero(of[:-1] == of[1:])
    return np.stack([x[a], y[a], x[a + 1], y[a + 1]], axis=1)


def _near(segments, box, margin: float = CLEAR_M):
    """Those of the segments within ``margin`` metres of the box."""
    s = segments
    return s[(np.maximum(s[:, 0], s[:, 2]) >= box[0] - margin) & (np.minimum(s[:, 0], s[:, 2]) <= box[2] + margin)
             & (np.maximum(s[:, 1], s[:, 3]) >= box[1] - margin) & (np.minimum(s[:, 1], s[:, 3]) <= box[3] + margin)]

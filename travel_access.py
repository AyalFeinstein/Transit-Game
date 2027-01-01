"""How well people get to other places from each place: what decides how much its streets and stations make
it grow (growth_bonus).

It is worked out from a matrix of trips between places, like the riders (ridership_matrix), with the same
scores: the time of a trip, its miles, its fare and the wait for its trains, in hours. A place's access is
the number of people living elsewhere, each counted exp(-score / TRIP_HOURS) of the trip there:

    access[i] = sum over j of people[j] * exp(-score[i, j] / TRIP_HOURS)

1. Without lines people walk, and those who have a car can drive (as in the ridership; taxis are too few
   to matter). Both take up to NO_STREETS_SLOWDOWN times as long where there are no streets, by the
   streets at the two ends of the trip. ``by_streets`` is what a place's own streets add to its access.
2. With lines each trip can also take the best line, or two lines with a transfer. As in the commute, people
   do not all take the best way: another one counts (1 - gap / RIDERSHIP_ROUTE_SPLIT_RANGE) squared, where gap is
   how much worse it is. So a trip with two equally good ways counts twice, and with a much faster line its new,
   lower score. ``by_lines`` is what the lines add: nothing for a station where nothing runs, or that leads
   only where nobody would go by line.

What is added is weighed against the access the place has without it, and at least TYPICAL_SHARE of what the
average person has: a few more people are no great gain in empty country (``strength``: 0 nothing, 0.5 as
much again, toward 1 far more).

The matrix would have billions of cells on a large map. Places in the same or a neighbouring block of
BLOCK cells are paired one by one; those farther off are taken together by block.
"""
from __future__ import annotations

import numpy as np

import ridership_matrix as rm

TRIP_HOURS = 0.75            # a trip with this score (hours) counts 37%, one twice as long 14%
NO_STREETS_SLOWDOWN = 2.5    # getting about takes this many times as long where there are no streets
STREETS_FOR_MOST = 12.0      # with this many streets in a place 63% of that is gone, with twice as many 86%
TYPICAL_SHARE = 0.1
BLOCK = 8
LINE_PLACES = 1000           # places reached by line are taken together until there are at most this many
_NEGLIGIBLE = 8.0            # (trips that count less than exp(-this) are left out)
_ROWS = 256                  # (rows of the trips by line worked out at once)


def strength(added, without, typical: float):
    """0 (nothing added) ... 1 (far more than the place had ``without`` it; ``typical``: the access of the average person)."""
    return added / np.maximum(added + without + TYPICAL_SHARE * typical, 1e-9)


def slowness(streets):
    """How many times longer getting about takes in places with ``streets`` streets."""
    return 1.0 + (NO_STREETS_SLOWDOWN - 1.0) * np.exp(-np.asarray(streets, dtype=np.float32) / STREETS_FOR_MOST)


class _Places:
    """Inhabited places as arrays, and what a mile takes at each: ``ways`` = [(share of the people who go
    this way, hours a mile for each place, the same if it had no streets)], a trip's being the average of
    its two ends', plus ``rm.DISTANCE_HOURS_PER_MILE`` and the gas."""

    def __init__(self, game, xy, people, streets, region, year: int):
        import game_presets
        self.xy, self.people, self.region = xy.astype(np.float32), people.astype(np.float32), region
        self.slow = slowness(streets).astype(np.float32)
        weight = rm.TIME_WEIGHT
        foot = weight / rm.FELT_WALKING_SPEED_MPH
        miles = weight * rm.DISTANCE_HOURS_PER_MILE
        self.ways = [(1.0, foot * self.slow + miles, foot * NO_STREETS_SLOWDOWN + miles + 0 * self.slow)]
        terms = rm.car_terms(year)
        owners = float(game_presets.car_owner_share(year)) if terms is not None else 0.0
        if owners > 0:
            traffic = rm.car_slowdowns(game, xy)
            self.ways = [(1.0 - owners, *self.ways[0][1:]),
                         (owners, np.minimum(terms[0] * traffic * self.slow + terms[1], self.ways[0][1]),
                          np.minimum(terms[0] * traffic * NO_STREETS_SLOWDOWN + terms[1], self.ways[0][2]))]
        self.ways = [(share, a.astype(np.float32), b.astype(np.float32)) for share, a, b in self.ways]

    def together(self, which, block: int):
        """The places ``which`` taken together by block (and landmass): (their middles, people, landmass,
        hours a mile of each way, block numbers x and y)."""
        bx, by = (self.xy[which] // block).astype(np.int64).T
        land = np.zeros(len(which), dtype=np.int64) if self.region is None else self.region[which].astype(np.int64)
        key = (bx * 100_003 + by) * (int(land.max(initial=0)) + 2) + land + 1
        _keys, first, of = np.unique(key, return_index=True, return_inverse=True)
        of = of.reshape(-1)
        w = self.people[which].astype(np.float64)
        total = np.bincount(of, weights=w)

        def mean(values):
            return (np.bincount(of, weights=w * values[which]) / total).astype(np.float32)
        middle = np.stack([mean(self.xy[:, 0]), mean(self.xy[:, 1])], axis=1)
        return (middle, total.astype(np.float32), None if self.region is None else land[first],
                [mean(a) for _s, a, _b in self.ways], bx[first], by[first])


def _apart(a, b):
    """Which of the places on landmasses ``a`` cannot walk or drive to those on ``b``."""
    if a is None or b is None:
        return None
    a, b = a[:, None], b[None, :]
    cut = (a != b) & (a >= 0) & (b >= 0)
    return cut if cut.any() else None


def _miles(a, b):
    return np.sqrt((a[:, 0, None] - b[None, :, 0]) ** 2 + (a[:, 1, None] - b[None, :, 1]) ** 2)


def _without_lines(places: _Places) -> tuple:
    """(access of each place, the same if it had no streets of its own), walking and driving."""
    n = len(places.xy)
    everyone = np.arange(n)
    far_xy, far_people, far_land, far_ways, fx, fy = places.together(everyone, BLOCK)
    bx, by = (places.xy // BLOCK).astype(np.int64).T
    key = bx * 100_003 + by
    order = np.argsort(key, kind='stable')
    keys, starts = np.unique(key[order], return_index=True)
    members = dict(zip(keys.tolist(), np.split(order, starts[1:])))
    access, bare = np.zeros(n), np.zeros(n)
    # (as far as anybody goes)
    reach = max(_NEGLIGIBLE * TRIP_HOURS / float(a.min()) for _s, a, _b in places.ways)

    def block(k, mine):
        x, y = divmod(k, 100_003)
        near = np.concatenate([members[c] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                               if (c := (x + dx) * 100_003 + y + dy) in members])
        off = np.maximum(np.abs(fx - x), np.abs(fy - y))
        far = np.flatnonzero((off > 1) & ((off - 1) * BLOCK <= reach))
        there = np.concatenate([places.people[near], far_people[far]])
        miles = _miles(places.xy[mine], np.concatenate([places.xy[near], far_xy[far]]))
        count = np.broadcast_to(there, miles.shape).copy()
        count[:, :len(near)][mine[:, None] == near[None, :]] = 0.0      # (nobody travels to their own place)
        cut = None if places.region is None else _apart(
            places.region[mine], np.concatenate([places.region[near], far_land[far]]))
        if cut is not None:
            count[cut] = 0.0
        miles *= np.float32(-0.5 / TRIP_HOURS)
        own, none = np.zeros(len(mine)), np.zeros(len(mine))
        for (share, a, b), far_a in zip(places.ways, far_ways):
            to = np.exp(miles * np.concatenate([a[near], far_a[far]]))
            to *= count
            own += share * np.einsum('ij,ij->i', to, np.exp(miles * a[mine, None]))
            none += share * np.einsum('ij,ij->i', to, np.exp(miles * b[mine, None]))
        return mine, own, none
    for mine, own, none in rm._side_by_side(block, list(members.items())):
        access[mine], bare[mine] = own, none
    return access, np.minimum(bare, access)


def _stops_and_rides(running, period: str) -> tuple:
    """(places of the stops, score of the best ride from each to each: by one line or two, with the waits
    and fares) of the ``running`` lines (ridership_matrix._running_lines)."""
    from game_presets import RIDERSHIP_WAIT_TIME_WEIGHT
    number, lines_at, legs = {}, {}, []
    for k, (line, _name, _stations, xy, ride, tph) in enumerate(running):
        wait = float(np.mean(rm.wait_samples_hours(tph.get(period, 0)))) * float(RIDERSHIP_WAIT_TIME_WEIGHT)
        if not np.isfinite(wait):
            continue             # (it does not run then)
        at = np.array([number.setdefault((round(x, 6), round(y, 6)), len(number)) for x, y in xy.tolist()])
        for stop in at.tolist():
            lines_at.setdefault(stop, set()).add(k)
        legs.append((at, (ride + wait) * rm.TIME_WEIGHT + float(getattr(line, 'fare', 10)) * rm._COST_FACTOR))
    rides = np.full((len(number), len(number)), np.inf, dtype=np.float32)
    for at, score in legs:
        np.minimum.at(rides, (at[:, None], at[None, :]), score.astype(np.float32))
    direct = rides.copy()
    change = np.float32(rm.TRANSFER_PENALTY_HOURS * rm.TIME_WEIGHT)
    for stop in (s for s, lines in lines_at.items() if len(lines) > 1):
        start, end = np.flatnonzero(np.isfinite(direct[:, stop])), np.flatnonzero(np.isfinite(direct[stop]))
        some = np.ix_(start, end)
        rides[some] = np.minimum(rides[some], direct[start, stop][:, None] + direct[stop, end] + change)
    return np.array(list(number), dtype=np.float64).reshape(-1, 2), rides


def _walks(places: _Places, stops, stop_land) -> tuple:
    """(stop, place, score of the walk between them) of every stop and place in walking distance."""
    by_x = np.argsort(places.xy[:, 0], kind='stable')
    xs, reach = places.xy[by_x, 0], rm.MAX_WALK_DISTANCE
    found = []
    for (x, y), lo, hi in zip(stops, np.searchsorted(xs, stops[:, 0] - reach), np.searchsorted(xs, stops[:, 0] + reach, 'right')):
        some = by_x[lo:hi]
        found.append(some[np.hypot(places.xy[some, 0] - x, places.xy[some, 1] - y) <= reach])
    stop, place = np.repeat(np.arange(len(stops)), [len(f) for f in found]), np.concatenate(found)
    if stop_land is not None and places.region is not None and len(place):
        a, b = places.region[place], stop_land[stop]
        dry = (a == b) | (a < 0) | (b < 0)
        stop, place = stop[dry], place[dry]
    # (people live all over a place, not at its middle: about 0.38 of its width from it)
    miles = np.hypot(*(places.xy[place] - stops[stop]).T)
    miles = np.sqrt(miles ** 2 + 0.38 ** 2)
    hours = miles * (places.slow[place] / rm.FELT_WALKING_SPEED_MPH + rm.DISTANCE_HOURS_PER_MILE)
    return stop, place, (hours * rm.TIME_WEIGHT).astype(np.float32)


def _by_lines(places: _Places, running, stop_regions, period: str):
    """What the ``running`` lines add to each place's access."""
    added = np.zeros(len(places.xy))
    stops, rides = _stops_and_rides(running, period)
    if len(stops) < 2:
        return added
    stop, place, walk = _walks(places, stops, stop_regions(stops))
    served = np.unique(place)
    if len(served) < 2:
        return added
    # The places people can ride to, taken together until they are few enough.
    block = 1
    while True:
        to_xy, to_people, to_land, to_ways, bx, by = places.together(served, block)
        if len(to_xy) <= LINE_PLACES:
            break
        block += 1
    cell = {(x, y, l): k for k, (x, y, l) in enumerate(zip(
        bx.tolist(), by.tolist(), [0] * len(bx) if to_land is None else to_land.tolist()))}
    px, py = (places.xy[place] // block).astype(np.int64).T
    land = np.zeros(len(place), dtype=np.int64) if places.region is None else places.region[place].astype(np.int64)
    goal = np.array([cell[c] for c in zip(px.tolist(), py.tolist(), land.tolist())], dtype=np.int64)
    # The walk from a stop to the people of such a place: the average one of those who are near enough.
    pair, of = np.unique(stop * len(to_xy) + goal, return_inverse=True)
    of = of.reshape(-1)
    w = places.people[place].astype(np.float64)
    near = np.bincount(of, weights=w)
    off_walk = (np.bincount(of, weights=w * walk) / near).astype(np.float32)
    onward = np.full((len(stops), len(to_xy)), np.inf, dtype=np.float32)     # stop -> place, at the best stop there
    for q, j, hours in zip((pair // len(to_xy)).tolist(), (pair % len(to_xy)).tolist(), off_walk):
        np.minimum(onward[:, j], rides[:, q] + hours, out=onward[:, j])
    order = np.argsort(place, kind='stable')
    stop, place, walk = stop[order], place[order], walk[order]
    first = np.flatnonzero(np.concatenate(([True], place[1:] != place[:-1])))
    ends = np.append(first, len(place))

    from game_presets import RIDERSHIP_ROUTE_SPLIT_RANGE
    split, per_hour = np.float32(max(1e-3, float(RIDERSHIP_ROUTE_SPLIT_RANGE))), np.float32(-1.0 / TRIP_HOURS)

    def considered(score, best):
        """How much a way with ``score`` counts next to the ``best`` one (ridership_matrix._split_shares)."""
        return np.clip(1.0 - (score / best - 1.0) / split, 0.0, 1.0) ** 2

    def rows(a: int, b: int):
        lo, hi = ends[a], ends[b]
        mine = place[first[a:b]]
        by_line = np.minimum.reduceat(onward[stop[lo:hi]] + walk[lo:hi, None], first[a:b] - lo, axis=0)
        miles = _miles(places.xy[mine], to_xy) * np.float32(0.5)
        cut = _apart(None if places.region is None else places.region[mine], to_land)
        self_trip = miles < 1e-6         # (nobody travels to their own place)
        out = np.zeros(b - a)
        for (share, own, _bare), theirs in zip(places.ways, to_ways):
            other = np.maximum(miles * (own[mine, None] + theirs[None, :]), np.float32(1e-6))
            if cut is not None:
                other[cut] = np.inf
            best = np.minimum(np.minimum(by_line, other), np.float32(1e6))     # (no way at all: nothing)
            more = np.exp(best * per_hour) * (considered(by_line, best) + considered(other, best)) - np.exp(other * per_hour)
            more[self_trip] = 0.0
            out += share * (more @ to_people)
        return mine, out
    tasks = [(a, min(len(first), a + _ROWS)) for a in range(0, len(first), _ROWS)]
    for mine, out in rm._side_by_side(rows, tasks):
        added[mine] = out
    return added


def growth_strengths(ops, game_map, year: int, streets: dict) -> tuple:
    """({place: how much its ``streets`` add to people's access to other places}, {place: how much the
    lines do}), each from 0 to 1 (``strength``); places with nothing are left out. ``ops``: the game's
    Operations, which knows the lines' times and trains (None: no lines)."""
    from game_presets import CAPACITY_PERIOD
    cells = [c for c, p in game_map.population.items() if p > 0]
    if len(cells) < 2:
        return {}, {}
    xy = np.array(cells, dtype=np.float64)
    people = np.array([game_map.population[c] for c in cells], dtype=np.float64)
    here = np.array([streets.get(c, 0) for c in cells], dtype=np.float64)
    import land_regions

    def regions(points):
        try:
            return land_regions.regions_for_points(game_map, int(year), points)
        except Exception:
            return None
    places = _Places(getattr(game_map, '_game', None), xy, people, here, regions(xy), int(year))
    access, bare = _without_lines(places)
    typical = float((access * people).sum() / people.sum())       # (that of the average person)
    by_streets = np.where(here > 0, strength(access - bare, bare, typical), 0.0)
    running = rm._running_lines(ops) if ops is not None and game_map.lines else []
    by_lines = strength(_by_lines(places, running, regions, CAPACITY_PERIOD), access, typical) if running else 0 * access
    return tuple({cells[i]: float(s[i]) for i in np.flatnonzero(s > 1e-4).tolist()} for s in (by_streets, by_lines))

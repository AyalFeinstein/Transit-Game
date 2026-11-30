"""Yearly ridership from a trip matrix (numpy).

The old calculation drew millions of random trips and looked up a route for each one. This one
computes the same expected numbers directly:

1. ``destination_probabilities`` is f(x): for a person living at one population point (with
   its population x and every other point's population), the probability of travelling to each
   other point. A destination is picked in proportion to its population.
2. ``trip_probability_matrix`` stacks f for every point into the n x n matrix P (n = number of
   population points): P[i, j] = probability that a person from point i travels to point j.
   Trips a year from i to j = everyone's trips x (share of people living at i) x P[i, j].
3. Every pair of points splits its riders between its options (walking or driving, one line, or
   two lines with one transfer: the scores of ``Operations.find_fastest_route``): the best gets
   the most, and each worse option a share that falls off quadratically with how much worse it
   is (``RIDERSHIP_ROUTE_SPLIT_RANGE``; 0 = all to the best, as before). Found for whole blocks of
   the matrix at once with numpy instead of pair by pair.
4. Riders per line = the trips whose route uses the line x the share of them who take the train
   (line quality, and how often it runs in each timetable period). Peak riders must fit in the
   line's peak seats; those who do not fit try a route without the full lines (up to
   ``RIDERSHIP_REROUTE_ATTEMPTS`` routes), as before.

Only points within walking distance of a station can ride, so the matrix is built over those
points (the others' rows and columns could never carry a rider). People live all over a cell,
not at its centre: the walk to a station is averaged over the same nine spots in the cell the
old calculation sampled at random.
"""
from __future__ import annotations

import math

import numpy as np

MAX_WALK_DISTANCE = 5.0        # Operations.find_stations_near_point
WALKING_SPEED_MPH = 3.0        # Operations.calculate_walking_time
DRIVING_SPEED_MPH = 25.0       # Operations.calculate_driving_time
DRIVING_COST = 10.0
DRIVING_FROM_YEAR = 1900
TIME_WEIGHT = 0.7
COST_WEIGHT = 0.3
COST_PER_HOUR_VALUE = 5.0
TRANSFER_PENALTY_HOURS = 0.25
_COST_FACTOR = COST_WEIGHT / COST_PER_HOUR_VALUE

# Matrix cells handled at once: rows are taken in blocks of about this many cells (memory: a few
# arrays of that size).
BLOCK_CELLS = 4_000_000
# Route choices of a round are kept in memory up to this many matrix cells; above it they are
# recomputed when needed (slower, but the memory stays bounded on very large networks).
MAX_STORED_CELLS = 60_000_000


# --- the trip matrix ---------------------------------------------------------------------------

def destination_probabilities(populations, index: int, map_total: float = None) -> np.ndarray:
    """f(x): where a person living at point ``index`` travels.

    ``populations`` holds the population of every point (x = populations[index] is the point's
    own; the rest are the other points). Returns, for every point, the probability that the
    person's yearly trip goes there: proportional to the destination's population. The point
    itself gets 0: someone who draws their own point makes no trip, so the row sums to
    1 - x / total. ``map_total``: the whole map's population when ``populations`` are only some
    of its points (destinations elsewhere then take the rest of the probability).
    """
    pops = np.asarray(populations, dtype=np.float64)
    total = float(map_total) if map_total else float(pops.sum())
    if total <= 0:
        return np.zeros_like(pops)
    row = pops / total
    row[int(index)] = 0.0
    return row


def trip_probability_matrix(populations, start: int = 0, stop: int = None, map_total: float = None) -> np.ndarray:
    """The n x n matrix P whose row i is ``destination_probabilities(populations, i)``:
    P[i, j] = probability that a person from point i travels to point j.

    ``start``/``stop`` return only rows start..stop-1 (the matrix is used a block of rows at a
    time, so a large map never needs all n x n cells in memory at once).
    """
    pops = np.asarray(populations, dtype=np.float64)
    n = len(pops)
    stop = n if stop is None else min(int(stop), n)
    start = max(0, int(start))
    total = float(map_total) if map_total else float(pops.sum())
    if total <= 0 or stop <= start:
        return np.zeros((max(0, stop - start), n))
    block = np.repeat((pops / total)[None, :], stop - start, axis=0)
    block[np.arange(stop - start), np.arange(start, stop)] = 0.0
    return block


def trips_matrix(populations, total_trips: float, start: int = 0, stop: int = None,
                 map_total: float = None) -> np.ndarray:
    """Trips a year between points: rows start..stop-1 of
    total_trips x (share of people living at i) x P[i, j]. ``map_total``: the whole map's
    population when ``populations`` are only the points near stations (people elsewhere, and
    trips to elsewhere, are then left out: they cannot ride)."""
    pops = np.asarray(populations, dtype=np.float64)
    total = float(map_total) if map_total else float(pops.sum())
    n = len(pops)
    stop = n if stop is None else min(int(stop), n)
    if total <= 0:
        return np.zeros((max(0, stop - start), n))
    origin_share = pops[start:stop] / total
    return trip_probability_matrix(pops, start, stop, map_total=total) * (float(total_trips) * origin_share)[:, None]


# --- the network, as arrays --------------------------------------------------------------------

_CELL_SPOTS = np.array([(dx / 3.0, dy / 3.0) for dx in (-1, 0, 1) for dy in (-1, 0, 1)], dtype=np.float64)


class _LineData:
    __slots__ = ('line', 'name', 'idx', 'walk', 'board', 'alight', 'fare_score', 'used_stops')


def _station_times(ops, line, stations) -> np.ndarray:
    """Hours between every two stations of the line on its fastest vehicle (inf: not possible).
    Cached on ``ops`` until the network changes (invalidate_ridership_cache)."""
    cache = ops.__dict__.setdefault('_station_times_cache', {})
    key = (id(line), tuple(id(st) for st in stations), tuple(id(v) for v in (line.get_vehicles() or [])),
           len(line.get_route() or []))
    hit = cache.get(key)
    if hit is not None:
        return hit
    times = _station_times_uncached(ops, line, stations)
    cache[key] = times
    return times


def _station_times_uncached(ops, line, stations) -> np.ndarray:
    k = len(stations)
    times = np.full((k, k), np.inf)
    from operations import vehicle_speed_source
    vehicles = [v for v in (line.get_vehicles() or []) if vehicle_speed_source(v) is not None]
    if not vehicles:
        return times
    for s in range(k):
        for t in range(k):
            best = None
            for vehicle in vehicles:
                hours = ops.calculate_train_route_time(stations[s], stations[t], line, vehicle)
                if hours is not None and (best is None or hours < best):
                    best = hours
            if best is not None:
                times[s, t] = best
    return times


def _prepare_lines(ops, coords: np.ndarray, exclude_names=()) -> tuple:
    """Per line: the points that can walk to it, and from each of the nine spots in such a point
    the walk to each station (walk), the fastest walk-and-ride to each station (board) and the
    fastest ride-and-walk from each station (alight)."""
    lines = []
    by_position = {}  # station position -> [(line number, station number)]
    for line in (ops.game.get_map().get_lines_by_name() or {}).values():
        if exclude_names and line.name in exclude_names:
            continue
        stations = list(line.get_stations() or [])
        if len(stations) < 2:
            continue
        ride = _station_times(ops, line, stations)
        if not np.isfinite(ride[~np.eye(len(stations), dtype=bool)]).any():
            continue  # nothing runs on it
        xy = np.array([(float(s.get_x()), float(s.get_y())) for s in stations], dtype=np.float64)
        delta = coords[:, None, :] - xy[None, :, :]                 # n x k x 2
        centre = np.hypot(delta[:, :, 0], delta[:, :, 1])
        close = np.flatnonzero((centre <= MAX_WALK_DISTANCE + 0.5).any(axis=1))
        if close.size == 0:
            continue
        # People live all over a cell: from each of nine spots, the walk to every station
        # within MAX_WALK_DISTANCE of the spot.
        spots = delta[close][:, None, :, :] + _CELL_SPOTS[None, :, None, :]   # c x 9 x k x 2
        dist = np.hypot(spots[..., 0], spots[..., 1])                         # c x 9 x k
        dist[dist > MAX_WALK_DISTANCE] = np.inf
        some = np.isfinite(dist).any(axis=(1, 2))
        if not some.any():
            continue
        idx = close[some]
        walk = dist[some] / WALKING_SPEED_MPH                                 # m x 9 x k
        k = len(stations)
        board = np.full(walk.shape, np.inf)    # spot -> (walk, ride) -> arriving at station t
        alight = np.full(walk.shape, np.inf)   # leaving station u -> (ride, walk) -> spot
        for s in range(k):
            np.minimum(board, walk[:, :, s, None] + ride[None, None, s, :], out=board)
            np.minimum(alight, ride[None, None, :, s] + walk[:, :, s, None], out=alight)
        data = _LineData()
        data.line, data.name, data.idx = line, line.name, idx
        data.walk = walk.astype(np.float32)
        data.board = board.astype(np.float32)
        data.alight = alight.astype(np.float32)
        data.fare_score = float(line.fare if hasattr(line, 'fare') else 10) * _COST_FACTOR
        data.used_stops = [t for t in range(k) if np.isfinite(board[:, :, t]).any() and np.isfinite(walk[:, :, t]).any()]
        number = len(lines)
        lines.append(data)
        seen = set()
        for s, station in enumerate(stations):
            pos = (station.get_x(), station.get_y())
            if pos not in seen:  # (a line's first station at a position, as _transfer_station_pairs)
                seen.add(pos)
                by_position.setdefault(pos, []).append((number, s))
    # Transfers: two different lines with a station at the same position.
    shared = {}
    for entries in by_position.values():
        if len(entries) < 2:
            continue
        for a, sa in entries:
            for b, sb in entries:
                if a != b:
                    shared.setdefault((a, b), []).append((sa, sb))
    transfers = [(a, b, [u for u, _ in pairs], [v for _, v in pairs]) for (a, b), pairs in sorted(shared.items())]
    return lines, transfers


# Each pair of cells is routed between nine pairs of spots (every origin spot once, each with a
# different destination spot), each carrying a ninth of the pair's trips: a stratified version
# of the random spots the old simulation drew for each trip.
SPOT_PAIRS = tuple((k, (4 * k) % 9) for k in range(9))


class _Router:
    """Best route for every pair of points, a block of origin rows and one spot pair at a time."""

    def __init__(self, ops, coords: np.ndarray):
        self.coords = coords
        self.n = len(coords)
        self.lines, self.transfers = _prepare_lines(ops, coords)
        self.driving = int(ops.game.get_year()) >= DRIVING_FROM_YEAR
        # Route numbers: a line's own number, then one per (first line, second line) transfer.
        self.route_lines = [(i,) for i in range(len(self.lines))] + [(a, b) for a, b, _u, _v in self.transfers]

    @property
    def route_count(self) -> int:
        return len(self.route_lines)

    def block(self, start: int, stop: int, excluded: frozenset, spot_pair: tuple) -> tuple:
        """Route choices for rows start..stop-1 (all columns) between origin spot and destination
        spot ``spot_pair``: (routes, shares), each ROUTE_CHOICES x rows x n. routes[k] is a pair's
        k-th best line route (-1: none) and shares[k] the share of its riders who take it. The
        rest walk or drive.

        Riders split between their options (walking or driving, and each route), not all to
        the best: an option gets weight (1 - gap / RIDERSHIP_ROUTE_SPLIT_RANGE) squared, where gap
        is how much worse its score (time and fare) is than the best option's, as a share of the
        best's. Options that much worse or more get nothing."""
        from game_presets import RIDERSHIP_ROUTE_SPLIT_RANGE
        K = ROUTE_CHOICES
        o_spot, d_spot = spot_pair
        origin = self.coords[start:stop] + _CELL_SPOTS[o_spot]
        dest = self.coords + _CELL_SPOTS[d_spot]
        rows = stop - start
        dist = np.hypot(origin[:, None, 0] - dest[None, :, 0], origin[:, None, 1] - dest[None, :, 1]).astype(np.float32)
        walk = dist * np.float32(TIME_WEIGHT / WALKING_SPEED_MPH)
        if self.driving:
            np.minimum(walk, dist * np.float32(TIME_WEIGHT / DRIVING_SPEED_MPH) + np.float32(DRIVING_COST * _COST_FACTOR), out=walk)
        del dist
        best_s = np.full((K, rows, self.n), np.inf, dtype=np.float32)
        best_r = np.full((K, rows, self.n), -1, dtype=np.int32)
        time_weight = np.float32(TIME_WEIGHT)
        ks = np.arange(K)

        def offer(row_idx, col_idx, hours, extra_score, number):
            scores = hours * time_weight + np.float32(extra_score)
            if not np.isfinite(scores).any():
                return
            window = np.ix_(ks, row_idx - start, col_idx)
            cur_s = best_s[window]
            cur_r = best_r[window]
            s_in = scores
            r_in = np.full(scores.shape, number, dtype=np.int32)
            for k in range(K):  # insert into the pair's sorted best-K list
                better = s_in < cur_s[k]
                s_out = np.where(better, cur_s[k], s_in)
                r_out = np.where(better, cur_r[k], r_in)
                cur_s[k] = np.where(better, s_in, cur_s[k])
                cur_r[k] = np.where(better, r_in, cur_r[k])
                s_in, r_in = s_out, r_out
            best_s[window] = cur_s
            best_r[window] = cur_r

        spans = {}
        for number, data in enumerate(self.lines):
            lo, hi = np.searchsorted(data.idx, (start, stop))
            spans[number] = (lo, hi)
            if lo == hi or number in excluded:
                continue
            hours = np.full((hi - lo, data.idx.size), np.inf, dtype=np.float32)
            for t in data.used_stops:
                np.minimum(hours, data.board[lo:hi, o_spot, t, None] + data.walk[None, :, d_spot, t], out=hours)
            offer(data.idx[lo:hi], data.idx, hours, data.fare_score, number)
        base = len(self.lines)
        for k, (a, b, stops_a, stops_b) in enumerate(self.transfers):
            lo, hi = spans[a]
            if lo == hi or a in excluded or b in excluded:
                continue
            first, second = self.lines[a], self.lines[b]
            hours = np.full((hi - lo, second.idx.size), np.inf, dtype=np.float32)
            for u, v in zip(stops_a, stops_b):
                np.minimum(hours, first.board[lo:hi, o_spot, u, None] + second.alight[None, :, d_spot, v], out=hours)
            hours += np.float32(TRANSFER_PENALTY_HOURS)
            offer(first.idx[lo:hi], second.idx, hours, first.fare_score + second.fare_score, base + k)

        # Shares: options weighted by (1 - relative gap / range)^2, walking/driving included.
        options = np.concatenate([walk[None], best_s], axis=0)          # (K + 1) x rows x n
        best = options.min(axis=0)
        split = float(RIDERSHIP_ROUTE_SPLIT_RANGE)
        with np.errstate(invalid='ignore', divide='ignore'):
            if split > 0:
                gap = (options - best[None]) / np.maximum(best[None], np.float32(1e-6))
                weight = np.clip(1.0 - gap / np.float32(split), 0.0, 1.0) ** 2
            else:  # the best option only (ties shared)
                weight = (options <= best[None]).astype(np.float32)
            weight[~np.isfinite(options)] = 0.0
            total = weight.sum(axis=0)
            shares = np.where(total[None] > 0, weight / np.maximum(total[None], np.float32(1e-12)), 0.0)
        return best_r, shares[1:].astype(np.float32)


# Line routes per pair of places that can share its riders (with walking/driving).
ROUTE_CHOICES = 3


# --- riders ------------------------------------------------------------------------------------

def calculate(ops, current_year: int, population: dict, served: list) -> tuple:
    """Riders per line for the year and riders full trains turned away:
    ({line name: riders}, {line name: riders turned away})."""
    from game_presets import (
        CAPACITY_PERIOD, RIDERSHIP_CAPACITY_RIDER_MULTIPLIER, SCHEDULE_PERIODS, frequency_ridership_factor,
        ridership_period_share,
    )
    from operations import RIDERSHIP_REROUTE_ATTEMPTS

    import game_presets
    total_population = float(sum(population.values()))
    n = len(served)
    if n < 2 or total_population <= 0:
        return {}, {}
    # Only part of the population travels (the rest stay home). Each timetable period is worked
    # out once (route choices for one trip, below) and scaled by its trips in the year: riders per
    # hour by period, times its hours a day, times 261 weekdays and 104 weekend days
    # (game_presets.annual_trips_by_period).
    travelers = (total_population * game_presets.trip_making_share(int(current_year))
                 * game_presets.early_rides_multiplier(int(current_year)))
    period_trips = game_presets.annual_trips_by_period(travelers, int(current_year))
    total_trips = 1.0   # the matrix gives each route's share of one trip
    coords = np.array(served, dtype=np.float64)
    pops = np.array([population[pt] for pt in served], dtype=np.float64)
    router = _Router(ops, coords)
    if not router.lines:
        return {}, {}
    line_count, route_count = len(router.lines), router.route_count

    period_share = {p: ridership_period_share(p, int(current_year)) for p in SCHEDULE_PERIODS}
    share_total = sum(period_share.values()) or 1.0
    # Of the people whose route uses a line, the share who take it: better lines and lines that
    # come often in the period draw more.
    take = {
        p: np.array([
            min(1.0, max(0.0, 0.5 + (data.line.quality - 1.0) * 0.15))
            * frequency_ridership_factor((getattr(data.line, 'schedule', None) or {}).get(p, 0))
            for data in router.lines
        ]) for p in SCHEDULE_PERIODS
    }
    capacity = np.zeros(line_count)
    for i, data in enumerate(router.lines):
        try:
            capacity[i] = float(ops.get_line_peak_capacity(data.line) or 0)
        except Exception:
            capacity[i] = 0.0

    # route -> lines, as index arrays for adding up per line
    pair_route = np.array([r for r, members in enumerate(router.route_lines) for _ in members], dtype=np.int64)
    pair_line = np.array([i for members in router.route_lines for i in members], dtype=np.int64)

    block_rows = max(32, min(n, BLOCK_CELLS // (n * ROUTE_CHOICES)))
    blocks = [(a, min(n, a + block_rows)) for a in range(0, n, block_rows)]
    spot_pairs = SPOT_PAIRS
    spot_weight = 1.0 / len(spot_pairs)
    keep_routes = n * n * len(spot_pairs) * ROUTE_CHOICES <= MAX_STORED_CELLS
    route_dtype = np.int16 if route_count < 32000 else np.int32
    stored = {}        # (block, spot pair) -> (routes, shares) of the latest round (when kept)
    history = []       # earlier rounds: (lines closed, share of each route's riders left over)
    previous_left = {}  # (block, spot pair) -> share of trips still looking, while routes are kept

    def choices_for(k, sp, excluded):
        a, b = blocks[k]
        return router.block(a, b, excluded, spot_pairs[sp])

    def turned_back(routes, shares, still):
        """Share of a pair's riders sent back by full lines (their routes' unfitted share)."""
        return (shares * still[routes]).sum(axis=0)

    def share_left(k, sp):
        """Share of each pair's trips still looking for a route after the earlier rounds."""
        left = None
        for excluded_then, still in history:
            routes, shares = choices_for(k, sp, excluded_then)
            part = turned_back(routes, shares, still)
            left = part if left is None else left * part
        return left

    def demand_by_route(excluded):
        """Trips a year on each route with ``excluded`` lines closed (the riders left over
        from earlier rounds), split between each pair's routes by their shares."""
        demand = np.zeros(route_count)
        for k, (a, b) in enumerate(blocks):
            trips = trips_matrix(pops, total_trips, a, b, map_total=total_population) * spot_weight
            for sp in range(len(spot_pairs)):
                routes, shares = choices_for(k, sp, excluded)
                looking = trips
                if history:
                    left = previous_left.get((k, sp))
                    if left is None:
                        left = share_left(k, sp)
                    looking = trips * left
                for c in range(ROUTE_CHOICES):
                    taken = routes[c] >= 0
                    if taken.any():
                        demand += np.bincount(routes[c][taken], weights=(looking * shares[c])[taken],
                                              minlength=route_count)
                if keep_routes:
                    stored[(k, sp)] = (routes.astype(route_dtype), shares.astype(np.float16))
        return demand

    riders = np.zeros(line_count)
    turned = np.zeros(line_count)

    # Off-peak and night: never limited by capacity, so every pair splits between its routes.
    all_day = demand_by_route(frozenset())
    for p in SCHEDULE_PERIODS:
        if p == CAPACITY_PERIOD:
            continue
        np.add.at(riders, pair_line, all_day[pair_route] * period_trips[p] * take[p][pair_line])

    # The peak: riders must fit in the peak seats. Those a full line turns away look for a route
    # without the full lines, up to RIDERSHIP_REROUTE_ATTEMPTS rounds in all.
    peak_fraction = period_trips[CAPACITY_PERIOD]   # the year's peak trips (route shares are per trip)
    peak_take = take[CAPACITY_PERIOD]
    load = np.zeros(line_count)          # peak seats taken so far
    excluded = frozenset()
    demand = all_day
    for attempt in range(int(RIDERSHIP_REROUTE_ATTEMPTS)):
        if attempt > 0:
            demand = demand_by_route(excluded)
        peak_demand = demand * peak_fraction                       # trips per route at the peak
        wanted = np.zeros(line_count)                              # seats those riders need
        np.add.at(wanted, pair_line, peak_demand[pair_route] * peak_take[pair_line] * RIDERSHIP_CAPACITY_RIDER_MULTIPLIER)
        room = np.maximum(0.0, capacity - load)
        with np.errstate(divide='ignore', invalid='ignore'):
            fits = np.where(wanted > 1e-9, np.minimum(1.0, room / wanted), 1.0)
        # A route carries the share of its riders that fits on its tightest line.
        route_fits = np.ones(route_count)
        np.minimum.at(route_fits, pair_route, fits[pair_line])
        carried = peak_demand * route_fits
        np.add.at(riders, pair_line, carried[pair_route] * peak_take[pair_line])
        np.add.at(load, pair_line, carried[pair_route] * peak_take[pair_line] * RIDERSHIP_CAPACITY_RIDER_MULTIPLIER)
        full = fits < 1.0 - 1e-12
        if not full.any():
            break
        # The rest did not fit: counted against the full lines on their route.
        left = peak_demand * (1.0 - route_fits)
        on_full = full[pair_line]
        np.add.at(turned, pair_line[on_full], left[pair_route[on_full]] * peak_take[pair_line[on_full]])
        if attempt + 1 >= int(RIDERSHIP_REROUTE_ATTEMPTS):
            break
        # Each pair's riders who were turned away go on looking (walkers have stopped).
        still = np.append(1.0 - route_fits, 0.0).astype(np.float32)    # last entry: no route (-1)
        if keep_routes:
            new_left = {}
            for key, (routes, shares) in stored.items():
                part = turned_back(routes, shares.astype(np.float32), still)
                old = previous_left.get(key)
                new_left[key] = (part if old is None else old * part).astype(np.float16)
            previous_left = new_left
            stored.clear()
        history.append((excluded, still))
        excluded = excluded | frozenset(int(i) for i in np.flatnonzero(full))

    names = [data.name for data in router.lines]
    line_passengers = {names[i]: int(riders[i]) for i in range(line_count) if riders[i] > 0 and int(riders[i]) > 0}
    turned_away = {names[i]: int(turned[i]) for i in range(line_count) if int(turned[i]) > 0}
    return line_passengers, turned_away


# --- planned lines (AI build decisions) --------------------------------------------------------

def _planned_stops(route_points: list, spacing: float) -> list:
    """Stops along a planned route: both ends and evenly spaced ones about ``spacing`` grid
    units apart."""
    pts = np.array([(float(p[0]), float(p[1])) for p in route_points], dtype=np.float64)
    seg = np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1]))
    total = float(seg.sum())
    if total <= 0:
        return [tuple(pts[0])]
    n = max(1, int(round(total / max(1e-6, spacing))))
    cum = np.concatenate(([0.0], np.cumsum(seg)))
    stops = []
    for d in np.linspace(0.0, total, n + 1):
        i = min(len(seg) - 1, int(np.searchsorted(cum, d, side='right') - 1))
        t = 0.0 if seg[i] <= 0 else (d - cum[i]) / seg[i]
        stops.append((float(pts[i, 0] + t * (pts[i + 1, 0] - pts[i, 0])),
                      float(pts[i, 1] + t * (pts[i + 1, 1] - pts[i, 1]))))
    return stops


def estimate_planned_route_riders(ops, route_points: list, current_year: int, *, speed_mph: float = None,
                                  stop_spacing: float = None, vehicles: int = 1, fare: float = None,
                                  exclude_lines=(), stops: list = None) -> float:
    """Riders a year a planned line along ``route_points`` would carry, from the same trip matrix
    as the real ridership: the people near its stops (this year's share of them making a trip,
    to destinations picked by population), each pair splitting between walking/driving, the
    existing lines and the planned one by the quadratic share rule. Only the places near the
    planned stops are computed, so it is fast enough for build decisions."""
    from game_presets import (
        SCHEDULE_PERIODS, TERMINAL_TURNAROUND_MINUTES, STATION_DWELL_MINUTES_PER_STOP,
        frequency_ridership_factor, ridership_period_share, trip_making_share,
    )
    if not route_points or len(route_points) < 2:
        return 0.0
    # Remembered until the network changes (AI turns ask about the same routes repeatedly).
    cache = ops.__dict__.setdefault('_planned_estimate_cache', {})
    key = (tuple((round(float(p[0]), 3), round(float(p[1]), 3)) for p in route_points), int(current_year),
           speed_mph, stop_spacing, vehicles, fare, tuple(sorted(exclude_lines or ())),
           tuple(tuple(p) for p in stops) if stops else None)
    if key in cache:
        return cache[key]
    value = _estimate_planned_route_riders(ops, route_points, current_year, speed_mph=speed_mph,
                                           stop_spacing=stop_spacing, vehicles=vehicles, fare=fare,
                                           exclude_lines=exclude_lines, stops=stops)
    if len(cache) > 5000:
        cache.clear()
    cache[key] = value
    return value


# A planned-line estimate covering more places than this merges nearby ones into small blocks
# (people weighted): the work grows with the square of the number of places.
ESTIMATE_MAX_POINTS = 300


def _coarsen_points(coords: np.ndarray, pops: np.ndarray, max_points: int) -> tuple:
    """Merge points into blocks of a few grid units (population-weighted centre, summed people)
    until there are at most ``max_points``."""
    block = 1.0
    while len(coords) > max_points and block <= 16.0:
        block *= 2.0
        keys = np.floor(coords / block).astype(np.int64)
        _uniq, inverse = np.unique(keys, axis=0, return_inverse=True)
        inverse = inverse.reshape(-1)
        weight = np.bincount(inverse, weights=pops)
        cx = np.bincount(inverse, weights=pops * coords[:, 0]) / np.maximum(weight, 1e-12)
        cy = np.bincount(inverse, weights=pops * coords[:, 1]) / np.maximum(weight, 1e-12)
        coords, pops = np.column_stack([cx, cy]), weight
    return coords, pops


# Spot pairs used for planned-line estimates: three of the nine, spread over the cell (an
# estimate does not need every pair; it is asked often during AI turns).
ESTIMATE_SPOT_PAIRS = (SPOT_PAIRS[0], SPOT_PAIRS[4], SPOT_PAIRS[8])


def _estimate_planned_route_riders(ops, route_points, current_year, *, speed_mph, stop_spacing, vehicles,
                                   fare, exclude_lines, stops):
    from game_presets import (
        SCHEDULE_PERIODS, TERMINAL_TURNAROUND_MINUTES, STATION_DWELL_MINUTES_PER_STOP,
        frequency_ridership_factor, ridership_period_share, trip_making_share,
    )
    game_map = ops.game.get_map()
    population = {pt: pop for pt, pop in game_map.population.items() if pop > 0}
    total_population = float(sum(population.values()))
    if total_population <= 0:
        return 0.0
    try:
        from map_preset_loader import get_preset_miles_per_grid_unit
        mpg = float(get_preset_miles_per_grid_unit(getattr(game_map, 'map_preset_name', None)) or 1.0)
    except Exception:
        mpg = 1.0
    spacing = float(stop_spacing) if stop_spacing else max(0.5, 1.0 / max(1e-6, mpg))  # ~a mile
    stops = list(stops) if stops else _planned_stops(route_points, spacing)
    sxy = np.array(stops, dtype=np.float64)
    keys = list(population.keys())
    all_xy = np.array(keys, dtype=np.float64)
    # Places near the planned stops, and near the stations of lines it meets (riders can change
    # to them at a shared stop).
    stop_keys = {(round(float(x), 6), round(float(y), 6)) for x, y in sxy}
    reach = [sxy]
    for line in (game_map.get_lines_by_name() or {}).values():
        if exclude_lines and line.name in exclude_lines:
            continue
        line_xy = [(float(st.get_x()), float(st.get_y())) for st in (line.get_stations() or [])]
        if any((round(x, 6), round(y, 6)) in stop_keys for x, y in line_xy):
            reach.append(np.array(line_xy, dtype=np.float64))
    reach = np.concatenate(reach, axis=0)
    near = np.hypot(all_xy[:, None, 0] - reach[None, :, 0], all_xy[:, None, 1] - reach[None, :, 1]).min(axis=1)
    idx = np.flatnonzero(near <= MAX_WALK_DISTANCE + 0.5)
    if idx.size < 2:
        return 0.0
    coords = all_xy[idx]
    pops = np.array([population[keys[i]] for i in idx], dtype=np.float64)
    coords, pops = _coarsen_points(coords, pops, ESTIMATE_MAX_POINTS)

    # The planned line: stop-to-stop times along the route at the expected speed.
    if not speed_mph:
        speeds = []
        for line in (game_map.get_lines_by_name() or {}).values():
            for v in (line.get_vehicles() or []):
                from operations import vehicle_speed_source
                src = vehicle_speed_source(v)
                if src is not None:
                    speeds.append(float(getattr(src, 'average_speed', 0) or 0))
        speed_mph = float(np.median(speeds)) if speeds else 10.0
    speed_mph = max(1.0, float(speed_mph))
    arc = np.concatenate(([0.0], np.cumsum(np.hypot(np.diff(sxy[:, 0]), np.diff(sxy[:, 1])))))
    k = len(stops)
    order = np.arange(k)
    ride = (np.abs(arc[:, None] - arc[None, :]) * mpg / speed_mph
            + np.abs(order[:, None] - order[None, :]) * STATION_DWELL_MINUTES_PER_STOP / 60.0)
    np.fill_diagonal(ride, np.inf)

    router = _Router.__new__(_Router)
    router.coords = coords
    router.n = len(coords)
    router.driving = int(current_year) >= DRIVING_FROM_YEAR
    lines, transfers = _prepare_lines(ops, coords, exclude_names=set(exclude_lines or ()))
    planned = _planned_line_data(coords, sxy, ride, fare if fare is not None else _year_fare(ops, current_year, arc[-1] * mpg))
    if planned is None:
        return 0.0
    planned_number = len(lines)
    router.lines = lines + [planned]
    # Riders can change between the planned line and a line with a station where it stops.
    stop_at = {}
    for t, (x, y) in enumerate(sxy):
        stop_at.setdefault((round(float(x), 6), round(float(y), 6)), t)
    for number, data in enumerate(lines):
        mine, theirs, seen = [], [], set()
        for s_, station in enumerate(data.line.get_stations() or []):
            pos = (round(float(station.get_x()), 6), round(float(station.get_y()), 6))
            if pos in seen or pos not in stop_at:
                continue
            seen.add(pos)
            mine.append(stop_at[pos])
            theirs.append(s_)
        if mine:
            transfers = transfers + [(planned_number, number, mine, theirs), (number, planned_number, theirs, mine)]
    router.transfers = transfers
    router.route_lines = [(i,) for i in range(len(router.lines))] + [(a, b) for a, b, _u, _v in transfers]
    uses_planned = np.array([planned_number in r for r in router.route_lines] + [False])  # last: no route (-1)

    # Riders on the planned line: trips between the places near it, split by the share rule.
    import game_presets
    period_trips = game_presets.annual_trips_by_period(
        total_population * trip_making_share(int(current_year)) * game_presets.early_rides_multiplier(int(current_year)),
        int(current_year))
    total_trips = 1.0   # route shares per trip; scaled by each period's trips below
    riders = 0.0
    pi = pops / total_population
    trips = total_trips * pi[:, None] * pi[None, :]
    np.fill_diagonal(trips, 0.0)
    for sp in ESTIMATE_SPOT_PAIRS:
        routes, shares = router.block(0, router.n, frozenset(), sp)
        riders += float((trips * shares * uses_planned[routes]).sum()) / len(ESTIMATE_SPOT_PAIRS)
    # How many of them take it: an average line's quality, at the service a fleet of
    # ``vehicles`` can run all day.
    one_way = arc[-1] * mpg / speed_mph + k * STATION_DWELL_MINUTES_PER_STOP / 60.0
    freq = max(0.0, vehicles / max(1e-6, 2 * one_way + TERMINAL_TURNAROUND_MINUTES / 60.0))
    take = 0.5 * frequency_ridership_factor(freq)
    return riders * sum(period_trips.values()) * take


def _year_fare(ops, year: int, length_miles: float) -> float:
    """The fare a new line would charge: what riders accept that year (longer lines more)."""
    try:
        from inflation_utils import get_nominal_fare_cap
        _, cap = get_nominal_fare_cap(int(year), start_year=ops.get_timeline_start_year(),
                                      end_year=ops.get_timeline_end_year())
        return float(cap)
    except Exception:
        return 10.0


def _planned_line_data(coords: np.ndarray, sxy: np.ndarray, ride: np.ndarray, fare: float):
    """_LineData for a planned line (stops ``sxy``, stop-to-stop hours ``ride``)."""
    delta = coords[:, None, :] - sxy[None, :, :]
    close = np.flatnonzero((np.hypot(delta[:, :, 0], delta[:, :, 1]) <= MAX_WALK_DISTANCE + 0.5).any(axis=1))
    if close.size == 0:
        return None
    spots = delta[close][:, None, :, :] + _CELL_SPOTS[None, :, None, :]
    dist = np.hypot(spots[..., 0], spots[..., 1])
    dist[dist > MAX_WALK_DISTANCE] = np.inf
    some = np.isfinite(dist).any(axis=(1, 2))
    if not some.any():
        return None
    idx = close[some]
    walk = dist[some] / WALKING_SPEED_MPH
    k = len(sxy)
    board = np.full(walk.shape, np.inf)
    alight = np.full(walk.shape, np.inf)
    for s_ in range(k):
        np.minimum(board, walk[:, :, s_, None] + ride[None, None, s_, :], out=board)
        np.minimum(alight, ride[None, None, :, s_] + walk[:, :, s_, None], out=alight)
    data = _LineData()
    data.line, data.name, data.idx = None, '(planned)', idx
    data.walk = walk.astype(np.float32)
    data.board = board.astype(np.float32)
    data.alight = alight.astype(np.float32)
    data.fare_score = float(fare) * _COST_FACTOR
    data.used_stops = [t for t in range(k) if np.isfinite(board[:, :, t]).any() and np.isfinite(walk[:, :, t]).any()]
    return data

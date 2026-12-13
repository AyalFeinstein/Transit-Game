"""Yearly ridership from a trip matrix (numpy).

The old calculation drew millions of random trips and looked up a route for each one. This one
computes the same expected numbers directly:

1. ``destination_probabilities`` is f(x): for a person living at one population point (with
   its population x and every other point's population), the probability of travelling to each
   other point. A destination is picked in proportion to its population.
2. ``trip_probability_matrix`` stacks f for every point into the n x n matrix P (n = number of
   population points): P[i, j] = probability that a person from point i travels to point j.
   Trips a year from i to j = everyone's trips x (share of people living at i) x P[i, j].
3. Every pair of points splits its riders between its options (walking or driving, a taxi
   (game_presets.TAXI_*), one line, or two lines with one transfer: the scores of ``Operations.find_fastest_route``): the best gets
   the most, and each worse option a share that falls off quadratically with how much worse it
   is (``RIDERSHIP_ROUTE_SPLIT_RANGE``; 0 = all to the best, as before). Found for whole blocks of
   the matrix at once with numpy instead of pair by pair.
4. Riders per line = the trips whose route uses the line x the share of them who take the train
   (line quality, and how often it runs in each timetable period). Waiting for a train counts
   ``game_presets.RIDERSHIP_WAIT_TIME_WEIGHT`` times as much as riding, and the time riding a
   line is weighed by its quality (``game_presets.quality_ride_time_factor``), so quality counts
   for more on long trips.
5. Every hour of the year is worked out: the 24 hours of a workday and of a weekend day, each
   with its own trips (``game_presets.daily_trips_by_hour``: the commute to work in the morning
   rush and home in the evening rush, other trips all day) on its period's route choices. In
   each hour riders must fit in that hour's seats; those who do not fit try a route without the
   full lines (up to ``RIDERSHIP_REROUTE_ATTEMPTS`` routes). Crowding puts riders off a line that
   is more than ``game_presets.CROWDING_COMFORT_LOAD`` full in that hour
   (``game_presets.crowding_take``).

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
# (driving: game_presets.CAR_*, see car_terms)
TIME_WEIGHT = 0.7
COST_WEIGHT = 0.3
COST_PER_HOUR_VALUE = 5.0
TRANSFER_PENALTY_HOURS = 0.25
_COST_FACTOR = COST_WEIGHT / COST_PER_HOUR_VALUE



def taxi_terms(year: int):
    """(score per mile, score per trip) of a taxi in ``year``: its door-to-door time at that
    year's speed, counted 1 / TAXI_COMFORT as much (it is comfortable), plus its fare (base and
    per mile, times that year's fare factor; fixed in money like the cost of driving), in the same score
    as walking and the lines."""
    import game_presets as g
    fare = g.taxi_fare_factor(int(year))
    per_mile = (TIME_WEIGHT / (g.taxi_speed_mph(int(year)) * float(g.TAXI_COMFORT))
                + float(g.TAXI_FARE_PER_MILE) * fare * _COST_FACTOR)
    return per_mile, float(g.TAXI_BASE_FARE) * fare * _COST_FACTOR


def car_terms(year: int):
    """(time score per mile on empty roads, cost score per mile, cost score per trip) of driving in
    ``year`` (None before game_presets.CAR_FROM_YEAR), in the same score as walking and the lines."""
    import game_presets as g
    if int(year) < int(g.CAR_FROM_YEAR):
        return None
    return (TIME_WEIGHT / g.car_speed_mph(int(year)),
            g.car_cost_per_mile(int(year)) * _COST_FACTOR,
            g.car_cost_per_trip(int(year)) * _COST_FACTOR)


def car_slowdowns(game, points) -> np.ndarray:
    """For each point (x, y), how many times longer driving takes there (game_presets.car_slowdown
    of the car trips a day per square mile recorded at the last year end; 1 where none)."""
    import game_presets as g
    density = getattr(game, '_car_trips_per_sq_mile', None) or {}
    out = np.ones(len(points), dtype=np.float32)
    if not density:
        return out
    for i, pt in enumerate(points):
        key = (int(round(float(pt[0]))), int(round(float(pt[1]))))
        d = density.get(key)
        if d:
            out[i] = g.car_slowdown(d)
    return out


def _setup_cars(router, game, year: int, points) -> None:
    router.car = car_terms(int(year))
    router.car_slow = car_slowdowns(game, points) if router.car is not None else None
    router.car_rows = {}     # (start, spot pair) -> share of each origin row's trips that drive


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
# The farthest a spot is from its point (a corner spot): a place can reach a station when its
# point is within MAX_WALK_DISTANCE + this of it.
CELL_SPOT_REACH = math.sqrt(2.0) / 3.0


def _cell_spots(scale=None) -> np.ndarray:
    """The nine spots around each point: (9 x 2) for one-cell places, or (n x 9 x 2) when the
    places stand for areas ``scale`` cells wide (merged blocks in estimates): people live all over
    the area nearest their point, not at the point."""
    if scale is None:
        return _CELL_SPOTS
    return np.asarray(scale, dtype=np.float64)[:, None, None] * _CELL_SPOTS[None, :, :]


class _LineData:
    __slots__ = ('line', 'name', 'idx', 'walk', 'board', 'alight', 'fare_score', 'used_stops', 'tph')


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
    """The same hours as Operations.calculate_train_route_time for every pair of stations, worked
    out at once: each station's operational portion and place among that portion's stations is
    looked up once, each portion's traversal time once per vehicle, and the k x k matrix is
    |place difference| / (stations on the portion - 1) x the portion's fastest traversal time
    (inf between portions; 0 between stations at the same spot)."""
    from operations import vehicle_speed_source
    k = len(stations)
    times = np.full((k, k), np.inf)
    vehicles = [v for v in (line.get_vehicles() or []) if vehicle_speed_source(v) is not None]
    line_stations = list(line.get_stations() or [])
    if not vehicles or len(line_stations) < 2 or k == 0:
        return times
    if not hasattr(ops, '_operational_portion_index_for_station'):
        return _station_times_pairwise(ops, line, stations)
    try:
        portions = ops.get_line_operational_route_portions(line)
        line_portion = [ops._operational_portion_index_for_station(line, st) for st in line_stations]
    except Exception:
        return _station_times_pairwise(ops, line, stations)
    xy = lambda st: (st.get_x(), st.get_y())
    # Place of a station on the line (the last one at its spot, as calculate_train_route_time) and
    # among its portion's stations.
    line_index = {}
    for i, st in enumerate(line_stations):
        line_index[xy(st)] = i
    local_index = {}
    portion_count = {}
    for st, p in zip(line_stations, line_portion):
        if p is None:
            continue
        local_index[(p, xy(st))] = portion_count.get(p, 0)
        portion_count[p] = portion_count.get(p, 0) + 1
    # Each portion's traversal time on its fastest vehicle (only positive times count).
    portion_time = {}
    for p in set(q for q in line_portion if q is not None):
        best = None
        for vehicle in vehicles:
            try:
                t = ops._calc_route_portion_traversal_time(line, portions[p], vehicle, p)
            except Exception:
                t = 0
            if t and t > 0 and (best is None or t < best):
                best = t
        portion_time[p] = best
    pos = np.full(k, np.nan)
    por = np.full(k, -1, dtype=np.int64)
    scale = np.full(k, np.nan)
    spot = np.full(k, -1, dtype=np.int64)
    for s_, st in enumerate(stations):
        i = line_index.get(xy(st))
        if i is None:
            continue
        spot[s_] = i
        p = ops._operational_portion_index_for_station(line, st)
        if p is None or portion_time.get(p) is None or (p, xy(st)) not in local_index:
            continue
        n = portion_count[p]
        por[s_] = p
        pos[s_] = local_index[(p, xy(st))]
        scale[s_] = portion_time[p] / (n - 1) if n > 1 else portion_time[p]
    same = (por[:, None] == por[None, :]) & (por[:, None] >= 0)
    with np.errstate(invalid='ignore'):
        hours = np.abs(pos[:, None] - pos[None, :]) * scale[:, None]
    single = np.array([portion_count.get(p, 0) <= 1 for p in por]) if k else np.zeros(0, dtype=bool)
    if single.any():
        hours[single, :] = scale[single, None]
    times = np.where(same, hours, np.inf)
    at_spot = (spot[:, None] == spot[None, :]) & (spot[:, None] >= 0)
    times[at_spot] = 0.0
    return times


def _station_times_pairwise(ops, line, stations) -> np.ndarray:
    """Station-to-station hours one pair at a time (Operations.calculate_train_route_time)."""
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


def _line_trains_per_hour(ops, line) -> dict:
    """Trains/hour the line really runs in each period (its schedule, within what its fleet and
    track allow): what riders wait for."""
    schedule = getattr(line, 'schedule', None) or {}
    out = {p: float(schedule.get(p, 0) or 0) for p in ('peak', 'off_peak', 'night')}
    try:
        speed = ops._line_fastest_trainset_speed(line)
        if speed and speed > 0 and hasattr(line, 'actual_frequency_per_hour'):
            year = int(ops.game.get_year())
            out = {p: float(line.actual_frequency_per_hour(p, trainset_avg_speed=speed, current_year=year) or 0)
                   for p in out}
    except Exception:
        pass
    return out


def _regions(ops, coords, year: int = None):
    """Joined-landmass id of each place (land_regions), or None where the map has no water."""
    try:
        import land_regions
        y = int(ops.game.get_year() if year is None else year)
        return land_regions.regions_for_points(ops.game.get_map(), y, coords)
    except Exception:
        return None


def _cut_walks_across_water(ops, dist: np.ndarray, place_regions, stop_xy: np.ndarray, year: int = None) -> None:
    """No walking to a station across water (dist: places x 9 spots x stations)."""
    if place_regions is None or dist.size == 0:
        return
    stop_regions = _regions(ops, stop_xy, year)
    if stop_regions is None:
        return
    import land_regions
    cut = land_regions.apart(np.asarray(place_regions), stop_regions)
    if cut.any():
        dist[np.broadcast_to(cut[:, None, :], dist.shape)] = np.inf


def _prepare_lines(ops, coords: np.ndarray, exclude_names=(), region=None, spot_scale=None) -> tuple:
    """Per line: the points that can walk to it, and from each of the nine spots in such a point
    the walk to each station (walk), the fastest walk-and-ride to each station (board) and the
    fastest ride-and-walk from each station (alight). Ride times are as riders feel them: times
    game_presets.quality_ride_time_factor of the line's quality.
    A line cut by damage counts as one line per piece (Operations.line_service_parts): riders
    cannot ride through the cut, and each piece has its own vehicles and trains/hour. The
    pieces keep the line's name, so their riders add up to the line's."""
    from game_presets import quality_ride_time_factor
    lines = []
    by_position = {}  # station position -> [(line number, station number)]
    every = []
    for whole in (ops.game.get_map().get_lines_by_name() or {}).values():
        if exclude_names and whole.name in exclude_names:
            continue
        parts = ops.line_service_parts(whole) if hasattr(ops, 'line_service_parts') else [whole]
        every.extend(parts)
    for line in every:
        stations = list(line.get_stations() or [])
        if len(stations) < 2:
            continue
        ride = _station_times(ops, line, stations)
        if not np.isfinite(ride[~np.eye(len(stations), dtype=bool)]).any():
            continue  # nothing runs on it
        # Riders weigh the ride by the line's quality (longer rides: quality counts for more).
        ride = ride * quality_ride_time_factor(getattr(line, 'quality', 1.0))
        xy = np.array([(float(s.get_x()), float(s.get_y())) for s in stations], dtype=np.float64)
        delta = coords[:, None, :] - xy[None, :, :]                 # n x k x 2
        centre = np.hypot(delta[:, :, 0], delta[:, :, 1])
        reach = MAX_WALK_DISTANCE + CELL_SPOT_REACH * (1.0 if spot_scale is None else float(np.max(spot_scale)))
        close = np.flatnonzero((centre <= reach + 1e-9).any(axis=1))
        if close.size == 0:
            continue
        # People live all over a cell: from each of nine spots, the walk to every station
        # within MAX_WALK_DISTANCE of the spot.
        cell = _cell_spots(None if spot_scale is None else np.asarray(spot_scale)[close])
        offsets = cell[None, :, None, :] if cell.ndim == 2 else cell[:, :, None, :]
        spots = delta[close][:, None, :, :] + offsets                         # c x 9 x k x 2
        dist = np.hypot(spots[..., 0], spots[..., 1])                         # c x 9 x k
        dist[dist > MAX_WALK_DISTANCE] = np.inf
        if region is not None:
            _cut_walks_across_water(ops, dist, region[close], xy)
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
        data.tph = _line_trains_per_hour(ops, line)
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


# Waiting: a rider arrives at a random moment, so the wait for a line that comes every H minutes
# is anywhere from 1 minute to H (1-60 minutes once an hour, 1-30 twice an hour, 1-120 every two
# hours). The wait is added to the trip time when riders choose between their options, so long
# waits send riders to walk, take a taxi or use another line. Each period (peak, off-peak, night)
# uses that period's trains/hour; the random wait is averaged over WAIT_SAMPLES evenly spread
# waits (the shares are worked out for each and averaged). A transfer adds the second line's
# average wait. A line that does not run in a period cannot be taken then. Waiting feels longer
# than riding: each hour of waiting counts game_presets.RIDERSHIP_WAIT_TIME_WEIGHT hours.
WAIT_SAMPLES = 3
WAIT_MIN_MINUTES = 1.0


def wait_minutes_range(trains_per_hour: float) -> tuple:
    """(shortest, longest) wait in minutes for a line coming ``trains_per_hour`` times an hour
    (None when it does not run)."""
    tph = float(trains_per_hour or 0.0)
    if tph <= 0.0:
        return None
    return WAIT_MIN_MINUTES, max(WAIT_MIN_MINUTES, 60.0 / tph)


def wait_samples_hours(trains_per_hour: float, samples: int = WAIT_SAMPLES) -> np.ndarray:
    """``samples`` evenly spread waits (hours) over the line's wait range (inf if it does not run)."""
    span = wait_minutes_range(trains_per_hour)
    if span is None:
        return np.full(samples, np.inf)
    lo, hi = span
    q = (np.arange(samples) + 0.5) / samples
    return (lo + (hi - lo) * q) / 60.0


def _split_shares(options: np.ndarray) -> np.ndarray:
    """Quadratic share rule over the options (first axis): weight (1 - gap / range)^2, gap = how
    much worse an option's score is than the best one's (as a share of it)."""
    from game_presets import RIDERSHIP_ROUTE_SPLIT_RANGE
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
        return np.where(total[None] > 0, weight / np.maximum(total[None], np.float32(1e-12)), 0.0)


# Each pair of cells is routed between nine pairs of spots (every origin spot once, each with a
# different destination spot), each carrying a ninth of the pair's trips: a stratified version
# of the random spots the old simulation drew for each trip.
SPOT_PAIRS = tuple((k, (4 * k) % 9) for k in range(9))


class _Router:
    """Best route for every pair of points, a block of origin rows and one spot pair at a time."""

    spot_scale = None   # (per place: how many cells wide its area is, for merged estimate blocks)

    def __init__(self, ops, coords: np.ndarray):
        self.coords = coords
        self.n = len(coords)
        # Places on landmasses no bridge joins cannot walk, drive or take a taxi between them.
        self.region = _regions(ops, coords)
        self.lines, self.transfers = _prepare_lines(ops, coords, region=self.region)
        _setup_cars(self, ops.game, int(ops.game.get_year()), coords)
        self.taxi = taxi_terms(int(ops.game.get_year()))
        self.dest_weight = None   # destination weights for the car shares (set by calculate)
        # Route numbers: a line's own number, then one per (first line, second line) transfer.
        self.route_lines = [(i,) for i in range(len(self.lines))] + [(a, b) for a, b, _u, _v in self.transfers]

    @property
    def route_count(self) -> int:
        return len(self.route_lines)

    def route_waits(self, period: str) -> np.ndarray:
        """(WAIT_SAMPLES x routes + 1) waits in hours for each route in ``period`` (last column:
        no route, 0), as riders feel them (times RIDERSHIP_WAIT_TIME_WEIGHT)."""
        from game_presets import RIDERSHIP_WAIT_TIME_WEIGHT
        cache = self.__dict__.setdefault('_wait_table', {})
        table = cache.get(period)
        if table is not None:
            return table
        table = np.zeros((WAIT_SAMPLES, len(self.route_lines) + 1), dtype=np.float32)
        for r, members in enumerate(self.route_lines):
            first = self.lines[members[0]]
            col = wait_samples_hours((getattr(first, 'tph', None) or {}).get(period, 0))
            for other in members[1:]:
                more = wait_samples_hours((getattr(self.lines[other], 'tph', None) or {}).get(period, 0))
                col = col + float(np.mean(more))
            table[:, r] = col * float(RIDERSHIP_WAIT_TIME_WEIGHT)
        cache[period] = table
        return table

    def block(self, start: int, stop: int, excluded: frozenset, spot_pair: tuple, periods=None,
              with_taxi: bool = False) -> tuple:
        """Route choices for rows start..stop-1 (all columns) between origin spot and destination
        spot ``spot_pair``: (routes, {period: shares}), each ROUTE_CHOICES x rows x n. routes[k]
        is a pair's k-th best line route (-1: none) and shares[period][k] the share of its riders
        who take it in that period, with the wait for its trains then (route_waits). The rest
        walk, drive or take a taxi. ``periods``: the periods wanted (default all).

        With ``with_taxi`` also {period: (moved, taxi)}: taxi[pair] is the share of riders who
        would take a taxi, and moved[k] the share of them who would take route k instead if no
        taxi were to be had (route share x taxi share / (1 - taxi share)), for limiting taxis
        (TAXI_MAX_TRIP_SHARE_BY_YEAR).

        Riders split between their options (walking or driving, a taxi, and each route), not all to
        the best: an option gets weight (1 - gap / RIDERSHIP_ROUTE_SPLIT_RANGE) squared, where gap
        is how much worse its score (time and fare) is than the best option's, as a share of the
        best's. Options that much worse or more get nothing."""
        from game_presets import RIDERSHIP_ROUTE_SPLIT_RANGE
        K = ROUTE_CHOICES
        o_spot, d_spot = spot_pair
        if self.spot_scale is None:
            origin = self.coords[start:stop] + _CELL_SPOTS[o_spot]
            dest = self.coords + _CELL_SPOTS[d_spot]
        else:
            origin = self.coords[start:stop] + self.spot_scale[start:stop, None] * _CELL_SPOTS[o_spot]
            dest = self.coords + self.spot_scale[:, None] * _CELL_SPOTS[d_spot]
        rows = stop - start
        dist = np.hypot(origin[:, None, 0] - dest[None, :, 0], origin[:, None, 1] - dest[None, :, 1]).astype(np.float32)
        walk = dist * np.float32(TIME_WEIGHT / WALKING_SPEED_MPH)
        car = None
        car_terms_ = getattr(self, 'car', None)
        if car_terms_ is not None:
            # Driving: slower where many drive (the average slowdown of the trip's two ends).
            slow = getattr(self, 'car_slow', None)
            per_mile_time = np.float32(car_terms_[0])
            if slow is not None:
                felt = (slow[start:stop, None] + slow[None, :]) * np.float32(0.5) * per_mile_time
            else:
                felt = per_mile_time
            car = dist * (felt + np.float32(car_terms_[1])) + np.float32(car_terms_[2])
        stage_terms = getattr(self, 'taxi', None)
        stage = None
        if stage_terms is not None:
            stage = dist * np.float32(stage_terms[0]) + np.float32(stage_terms[1])
        del dist
        region = getattr(self, 'region', None)
        if region is not None:
            import land_regions
            cut = land_regions.apart(region[start:stop], region)
            if cut.any():
                walk[cut] = np.inf
                if car is not None:
                    car = np.where(cut, np.float32(np.inf), car).astype(np.float32)
                if stage is not None:
                    stage = np.where(cut, np.float32(np.inf), stage).astype(np.float32)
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

        # Shares: options weighted by (1 - relative gap / range)^2, walking/driving and the taxi
        # included, with each route's wait for its trains (averaged over the possible waits).
        from game_presets import SCHEDULE_PERIODS
        others = [walk[None]]
        car_idx = taxi_idx = None
        if car is not None:
            car_idx = len(others)
            others.append(car[None])
        if stage is not None:
            taxi_idx = len(others)
            others.append(stage[None])
        extra = len(others)
        base_options = np.concatenate(others + [best_s], axis=0)        # (extra + K) x rows x n
        del stage, others, car
        out = {}
        taxi_out = {}
        has_taxi = taxi_idx is not None
        from game_presets import CAPACITY_PERIOD
        track_cars = (car_idx is not None and not excluded and getattr(self, 'dest_weight', None) is not None)
        for period in (periods or SCHEDULE_PERIODS):
            waits = self.route_waits(period)
            acc = np.zeros(best_s.shape, dtype=np.float32)
            moved = np.zeros(best_s.shape, dtype=np.float32) if with_taxi else None
            taxi = np.zeros(best_s.shape[1:], dtype=np.float32) if with_taxi else None
            car_acc = np.zeros(rows, dtype=np.float64) if (track_cars and period == CAPACITY_PERIOD) else None
            for sample in range(waits.shape[0]):
                options = base_options.copy()
                options[extra:] += time_weight * waits[sample][best_r]
                split_ = _split_shares(options)
                acc += split_[extra:].astype(np.float32)
                if car_acc is not None:
                    car_acc += split_[car_idx].astype(np.float64) @ self.dest_weight
                if with_taxi and has_taxi:
                    t = split_[taxi_idx].astype(np.float32)
                    taxi += t
                    with np.errstate(divide='ignore', invalid='ignore'):
                        moved += split_[extra:].astype(np.float32) * np.where(t < 0.999, t / (1.0 - t), 0.0)[None]
            n_samples = np.float32(waits.shape[0])
            if car_acc is not None:
                self.car_rows[(start, tuple(spot_pair))] = car_acc / float(waits.shape[0])
            out[period] = acc / n_samples
            if with_taxi:
                taxi_out[period] = (moved / n_samples, taxi / n_samples)
        if with_taxi:
            return best_r, out, taxi_out
        return best_r, out


# Line routes per pair of places that can share its riders (with walking/driving).
ROUTE_CHOICES = 3
# Forecasts (fast=True) route each pair of places between three of the nine spot pairs.
FAST_SPOT_PAIRS = (SPOT_PAIRS[0], SPOT_PAIRS[4], SPOT_PAIRS[8])


# --- riders ------------------------------------------------------------------------------------

def calculate(ops, current_year: int, population: dict, served: list, fast: bool = False) -> tuple:
    """Riders per line for the year and riders full trains turned away:
    ({line name: riders}, {line name: riders turned away}). ``fast``: route each pair of places
    between FAST_SPOT_PAIRS (3) pairs of spots instead of all nine (forecasts: about three
    times faster, nearly the same riders)."""
    from game_presets import (
        CAPACITY_PERIOD, HOUR_PERIODS, HOURS_PER_YEAR, RIDERSHIP_CAPACITY_RIDER_MULTIPLIER,
        SCHEDULE_PERIOD_YEAR_FRACTIONS, SCHEDULE_PERIODS, WEEKEND_HOUR_PERIODS,
    )
    from operations import RIDERSHIP_REROUTE_ATTEMPTS

    import game_presets
    total_population = float(sum(population.values()))
    n = len(served)
    if n < 2 or total_population <= 0:
        return {}, {}
    # The year's commuters (trip_making_share of the population) go to work and come home every
    # workday and make other trips through the day (game_presets.daily_trips_by_hour). Route
    # choices are worked out once per timetable period (they depend on its trains' waits), then
    # every hour of the year takes its own trips on them, with its own crowding and full trains.
    # Every trip chooses walking/driving, a taxi or a line.
    # Economic booms and downturns (events.EconomicEvent) change how many people travel.
    economy = ops.economic_ridership_multiplier(int(current_year)) if hasattr(
        ops, 'economic_ridership_multiplier') else 1.0
    travelers = (total_population * game_presets.trip_making_share(int(current_year))
                 * game_presets.early_rides_multiplier(int(current_year)) * economy)
    period_trips = game_presets.annual_trips_by_period(travelers, int(current_year))
    total_trips = 1.0   # the matrix gives each route's share of one trip
    coords = np.array(served, dtype=np.float64)
    pops = np.array([population[pt] for pt in served], dtype=np.float64)
    router = _Router(ops, coords)
    if not router.lines:
        return {}, {}
    line_count, route_count = len(router.lines), router.route_count
    # (trips from a place go to the others in proportion to their population: the weights of each
    # destination in the share of a place's trips that drive)
    if router.car is not None and not fast:
        router.dest_weight = pops / max(1e-12, float(pops.sum()))

    # Of the people whose route uses a line, the share who take it: better lines draw more. (How
    # often a line comes counts in the route choice itself: the wait for it, Router.route_waits.)
    take = np.array([min(1.0, max(0.0, 0.5 + (data.line.quality - 1.0) * 0.15)) for data in router.lines])
    # Seats an hour in each period (the period's seats a year over its hours a year).
    hourly_seats = {p: np.zeros(line_count) for p in SCHEDULE_PERIODS}
    for i, data in enumerate(router.lines):
        try:
            seats = ops.get_line_capacity_by_period(data.line)
        except Exception:
            seats = {}
        for p in SCHEDULE_PERIODS:
            hours = float(SCHEDULE_PERIOD_YEAR_FRACTIONS[p]) * float(HOURS_PER_YEAR)
            hourly_seats[p][i] = float(seats.get(p, 0) or 0) / hours if hours > 0 else 0.0

    # Every hour of the year: the 24 hours of a workday (each repeated on every workday) and of a
    # weekend day. Each has its own trips (game_presets.daily_trips_by_hour: the commute to work
    # and home in the rush hours, other trips all day) and its period's trains, so its own
    # crowding and full trains.
    workdays, weekend_days = game_presets.workdays_per_year(int(current_year))
    slots = []    # (weekend, hour, period, days a year, trips a year)
    for weekend, days, periods in ((False, workdays, HOUR_PERIODS), (True, weekend_days, WEEKEND_HOUR_PERIODS)):
        if days <= 0:
            continue
        for h, trips in enumerate(game_presets.daily_trips_by_hour(travelers, weekend)):
            if trips > 0:
                slots.append((weekend, h, periods[h], float(days), float(trips) * float(days)))
    slot_trips = np.array([t for *_x, t in slots])
    slot_cap = np.stack([hourly_seats[p] * days for _w, _h, p, days, _t in slots])     # S x lines

    # route -> lines: routes x lines (1 where the route rides the line); a route rides one line,
    # or two with a transfer.
    pair_route = np.array([r for r, members in enumerate(router.route_lines) for _ in members], dtype=np.int64)
    pair_line = np.array([i for members in router.route_lines for i in members], dtype=np.int64)
    on_route = np.zeros((route_count, line_count))
    np.add.at(on_route, (pair_route, pair_line), 1.0)
    route_first = np.array([members[0] for members in router.route_lines], dtype=np.int64)
    route_second = np.array([members[1] if len(members) > 1 else -1 for members in router.route_lines], dtype=np.int64)
    has_second = route_second >= 0

    def route_min(per_line):
        """S x routes: each route's smallest value over its lines (S x lines in)."""
        out = per_line[:, route_first]
        if has_second.any():
            out[:, has_second] = np.minimum(out[:, has_second], per_line[:, route_second[has_second]])
        return out

    block_rows = max(32, min(n, BLOCK_CELLS // (n * ROUTE_CHOICES)))
    blocks = [(a, min(n, a + block_rows)) for a in range(0, n, block_rows)]
    spot_pairs = FAST_SPOT_PAIRS if fast else SPOT_PAIRS
    spot_weight = 1.0 / len(spot_pairs)
    keep_routes = n * n * len(spot_pairs) * ROUTE_CHOICES <= MAX_STORED_CELLS
    route_dtype = np.int16 if route_count < 32000 else np.int32
    stored = {}        # (block, spot pair) -> (routes, peak shares) of the latest round (when kept)
    history = []       # earlier rounds: (lines closed, share of each route's riders left over)
    previous_left = {}  # (block, spot pair) -> share of trips still looking, while routes are kept

    def choices_for(k, sp, excluded, periods=(CAPACITY_PERIOD,)):
        a, b = blocks[k]
        return router.block(a, b, excluded, spot_pairs[sp], periods=periods, with_taxi=True)

    def turned_back(routes, shares, still):
        """Share of a pair's riders sent back by full lines (their routes' unfitted share)."""
        return (shares * still[routes]).sum(axis=0)

    def share_left(k, sp):
        """Share of each pair's trips still looking for a route after the earlier rounds."""
        left = None
        for excluded_then, still in history:
            routes, shares, _taxi = choices_for(k, sp, excluded_then)
            part = turned_back(routes, shares[CAPACITY_PERIOD], still)
            left = part if left is None else left * part
        return left

    # Taxis: only so many cabs (taxi_max_trip_share of the trips). Of the riders who would take
    # one, the share who get one in each period; the rest take their other options (set by the
    # first round of each period, from all its trips).
    taxi_availability = {}

    def demand_by_route(excluded, periods=SCHEDULE_PERIODS):
        """{period: share of one trip on each route} with ``excluded`` lines closed (the riders
        left over from earlier rounds), split between each pair's routes by that period's shares,
        plus the riders who wanted a taxi but found none."""
        demand = {p: np.zeros(route_count) for p in periods}
        moved = {p: np.zeros(route_count) for p in periods}
        taxi_trips = {p: 0.0 for p in periods}
        all_trips = {p: 0.0 for p in periods}
        for k, (a, b) in enumerate(blocks):
            trips = trips_matrix(pops, total_trips, a, b, map_total=total_population) * spot_weight
            for sp in range(len(spot_pairs)):
                routes, shares, taxi = choices_for(k, sp, excluded, periods)
                looking = trips
                if history:
                    left = previous_left.get((k, sp))
                    if left is None:
                        left = share_left(k, sp)
                    looking = trips * left
                for p in taxi:
                    taxi_trips[p] += float((looking * taxi[p][1]).sum())
                    all_trips[p] += float(looking.sum())
                for c in range(ROUTE_CHOICES):
                    taken = routes[c] >= 0
                    if taken.any():
                        for p in periods:
                            demand[p] += np.bincount(routes[c][taken], weights=(looking * shares[p][c])[taken],
                                                     minlength=route_count)
                            if p in taxi:
                                moved[p] += np.bincount(routes[c][taken], weights=(looking * taxi[p][0][c])[taken],
                                                        minlength=route_count)
                if keep_routes and CAPACITY_PERIOD in shares:
                    stored[(k, sp)] = (routes.astype(route_dtype), shares[CAPACITY_PERIOD].astype(np.float16))
        for p in periods:
            if p not in taxi_availability:
                room = game_presets.taxi_max_trip_share(int(current_year)) * all_trips[p]
                taxi_availability[p] = min(1.0, room / taxi_trips[p]) if taxi_trips[p] > 0 else 1.0
                taxi_wanted[p] = taxi_trips[p] * float(period_trips[p])
            demand[p] = demand[p] + (1.0 - taxi_availability[p]) * moved[p]
        return demand
    taxi_wanted = {}

    def slot_demand(demand):
        """S x routes: trips a year on each route in each hour of the year."""
        return np.stack([demand[p] for _w, _h, p, _d, _t in slots]) * slot_trips[:, None]

    mult = float(RIDERSHIP_CAPACITY_RIDER_MULTIPLIER)
    # Crowding (from everyone who wants each line in each hour) puts some riders off; the rest
    # must fit in that hour's seats. Those a full line turns away look for a route without the
    # full lines, up to RIDERSHIP_REROUTE_ATTEMPTS rounds in all (each round for every hour: the
    # riders left over in each hour, on the routes left open).
    demand = slot_demand(demand_by_route(frozenset()))
    wanted0 = (demand @ on_route) * take[None, :]
    with np.errstate(divide='ignore', invalid='ignore'):
        load0 = np.where(slot_cap > 0, wanted0 * mult / np.maximum(slot_cap, 1e-9), 0.0)
    hour_crowd = np.asarray(game_presets.crowding_take(load0), dtype=np.float64)
    crowded_slots = wanted0 * (1.0 - hour_crowd)
    hour_take = take[None, :] * hour_crowd                       # S x lines
    load = np.zeros(slot_cap.shape)                              # seats taken so far, each hour
    riders_slots = np.zeros(slot_cap.shape)
    turned_slots = np.zeros(slot_cap.shape)
    slot_factor = np.ones(len(slots))
    excluded = frozenset()
    for attempt in range(int(RIDERSHIP_REROUTE_ATTEMPTS)):
        if attempt > 0:
            demand = slot_demand(demand_by_route(excluded)) * slot_factor[:, None]
        wanted = (demand @ on_route) * hour_take * mult            # seats those riders need
        room = np.maximum(0.0, slot_cap - load)
        with np.errstate(divide='ignore', invalid='ignore'):
            fits = np.where(wanted > 1e-9, np.minimum(1.0, room / np.maximum(wanted, 1e-12)), 1.0)
        # A route carries the share of its riders that fits on its tightest line.
        route_fits = route_min(fits)
        carried = (demand * route_fits) @ on_route * hour_take
        riders_slots += carried
        load += carried * mult
        full = fits < 1.0 - 1e-12
        if not full.any():
            break
        # The rest did not fit: counted against the full lines on their route.
        left = demand * (1.0 - route_fits)
        turned_slots += ((left @ on_route) * hour_take) * full
        if attempt + 1 >= int(RIDERSHIP_REROUTE_ATTEMPTS):
            break
        # Each pair's riders who were turned away go on looking (walkers have stopped): the share
        # of each route's riders left over (all hours together), and how much more of its trips
        # each hour has left over than the average hour.
        route_total = demand.sum(axis=0)
        with np.errstate(divide='ignore', invalid='ignore'):
            still_route = np.where(route_total > 0, left.sum(axis=0) / np.maximum(route_total, 1e-12), 0.0)
            slot_share = np.where(demand.sum(axis=1) > 0, left.sum(axis=1) / np.maximum(demand.sum(axis=1), 1e-12), 0.0)
        average = float(left.sum() / demand.sum()) if demand.sum() > 0 else 0.0
        if average <= 0:
            break
        slot_factor = slot_factor * slot_share / average
        still = np.append(still_route, 0.0).astype(np.float32)    # last entry: no route (-1)
        if keep_routes:
            new_left = {}
            for key, (routes, shares) in stored.items():
                part = turned_back(routes, shares.astype(np.float32), still)
                old = previous_left.get(key)
                new_left[key] = (part if old is None else old * part).astype(np.float16)
            previous_left = new_left
            stored.clear()
        history.append((excluded, still))
        excluded = excluded | frozenset(int(i) for i in np.flatnonzero(full.any(axis=0)))

    riders = riders_slots.sum(axis=0)
    turned = turned_slots.sum(axis=0)
    crowded = crowded_slots.sum(axis=0)
    riders_by_period = {p: np.zeros(line_count) for p in SCHEDULE_PERIODS}
    for k, (_w, _h, p, _d, _t) in enumerate(slots):
        riders_by_period[p] += riders_slots[k]

    if router.car is not None and router.dest_weight is not None and router.car_rows:
        _record_car_use(ops, served, pops, blocks, spot_pairs, router.car_rows, period_trips, total_population)
    # (for reports: the share of would-be taxi riders who found a cab, and taxi rides a year)
    ops.last_taxi_report = {p: {'available': taxi_availability.get(p, 1.0),
                                'rides': int(taxi_wanted.get(p, 0.0) * taxi_availability.get(p, 1.0))}
                            for p in SCHEDULE_PERIODS}
    names = [data.name for data in router.lines]
    # (the pieces of a line cut by damage are separate entries with the line's name: added up)
    unique = list(dict.fromkeys(names))
    slot = {name: k for k, name in enumerate(unique)}
    where = np.array([slot[name] for name in names], dtype=np.int64)

    def by_name(values):
        out = np.zeros(len(unique))
        np.add.at(out, where, values)
        return out
    riders, turned, crowded = by_name(riders), by_name(turned), by_name(crowded)
    riders_by_period = {p: by_name(riders_by_period[p]) for p in SCHEDULE_PERIODS}
    # (for the AI's timetables: each line's riders in each period)
    ops.last_line_period_riders = {unique[i]: {p: float(riders_by_period[p][i]) for p in SCHEDULE_PERIODS}
                                   for i in range(len(unique))}
    # (riders on each line in each hour of a workday and of a weekend day)
    hourly = {name: {'weekday': [0.0] * 24, 'weekend': [0.0] * 24} for name in unique}
    for k, (weekend, h, _p, days, _t) in enumerate(slots):
        per_day = by_name(riders_slots[k]) / days
        for i, name in enumerate(unique):
            hourly[name]['weekend' if weekend else 'weekday'][h] += float(per_day[i])
    ops.last_line_hourly_riders = hourly
    line_passengers = {unique[i]: int(riders[i]) for i in range(len(unique)) if riders[i] > 0 and int(riders[i]) > 0}
    turned_away = {unique[i]: int(turned[i]) for i in range(len(unique)) if int(turned[i]) > 0}
    # (for reports: riders each line's crowding put off)
    ops.last_crowded_riders = {unique[i]: int(crowded[i]) for i in range(len(unique)) if int(crowded[i]) > 0}
    return line_passengers, turned_away


def _record_car_use(ops, served, pops, blocks, spot_pairs, car_rows, period_trips, total_population) -> None:
    """Year end: each place's car trips a day per square mile (the share of its trips that drove,
    times its people's trips), kept with CAR_CONGESTION_MEMORY of the year before, for next year's
    driving speeds (car_slowdowns)."""
    import game_presets as g
    share = np.zeros(len(served))
    for a, b in blocks:
        parts = [car_rows.get((a, tuple(sp))) for sp in spot_pairs]
        parts = [x for x in parts if x is not None]
        if parts:
            share[a:b] = np.mean(parts, axis=0)
    try:
        mpg = float(ops.get_map().miles_per_grid_unit())
    except Exception:
        mpg = 1.0
    area = max(1e-6, mpg * mpg)
    trips_per_person_day = float(sum(period_trips.values())) / max(1.0, total_population) / 365.0
    old = dict(getattr(ops.game, '_car_trips_per_sq_mile', None) or {})
    keep = float(g.CAR_CONGESTION_MEMORY)
    new = {}
    for i, pt in enumerate(served):
        key = (int(round(float(pt[0]))), int(round(float(pt[1]))))
        now = float(share[i]) * float(pops[i]) * trips_per_person_day / area
        new[key] = keep * float(old.get(key, now)) + (1.0 - keep) * now
    ops.game._car_trips_per_sq_mile = new
    ops.last_car_report = {'share': float((share * pops).sum() / max(1e-12, pops.sum())),
                           'slowest': float(max((g.car_slowdown(v) for v in new.values()), default=1.0))}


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


def _coarsen_points(coords: np.ndarray, pops: np.ndarray, max_points: int, regions=None,
                    with_scale: bool = False) -> tuple:
    """Merge points into blocks of a few grid units (population-weighted centre, summed people)
    until there are at most ``max_points``. With ``regions`` (landmass ids) a block never mixes
    landmasses, and their ids come back too: (coords, pops, regions). With ``with_scale`` each
    point's width in cells (the square root of how many cells it stands for) comes last."""
    block = 1.0
    cells = np.ones(len(coords))
    while len(coords) > max_points and block <= 16.0:
        block *= 2.0
        keys = np.floor(coords / block).astype(np.int64)
        if regions is not None:
            keys = np.column_stack([keys, np.asarray(regions, dtype=np.int64)])
        _uniq, first, inverse = np.unique(keys, axis=0, return_index=True, return_inverse=True)
        inverse = inverse.reshape(-1)
        weight = np.bincount(inverse, weights=pops)
        cells = np.bincount(inverse, weights=cells)
        cx = np.bincount(inverse, weights=pops * coords[:, 0]) / np.maximum(weight, 1e-12)
        cy = np.bincount(inverse, weights=pops * coords[:, 1]) / np.maximum(weight, 1e-12)
        if regions is not None:
            regions = np.asarray(regions)[first]
        coords, pops = np.column_stack([cx, cy]), weight
    out = (coords, pops) + ((regions,) if regions is not None else ())
    return out + (np.sqrt(cells),) if with_scale else out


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
    regions = _regions(ops, coords, current_year)
    if regions is not None:
        coords, pops, regions, scale = _coarsen_points(coords, pops, ESTIMATE_MAX_POINTS, regions, with_scale=True)
    else:
        coords, pops, scale = _coarsen_points(coords, pops, ESTIMATE_MAX_POINTS, with_scale=True)
    if np.all(scale == 1.0):
        scale = None   # (no blocks merged: one-cell places)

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
    # (riders weigh the ride by a new line's quality, as for running lines)
    from game_presets import PLANNED_LINE_QUALITY, quality_ride_time_factor
    felt_ride = ride * quality_ride_time_factor(PLANNED_LINE_QUALITY)

    router = _Router.__new__(_Router)
    router.coords = coords
    router.n = len(coords)
    _setup_cars(router, ops.game, int(current_year), coords)
    router.dest_weight = None
    router.taxi = taxi_terms(int(current_year))
    router.region = regions
    router.spot_scale = scale
    lines, transfers = _prepare_lines(ops, coords, exclude_names=set(exclude_lines or ()), region=regions,
                                      spot_scale=scale)
    planned = _planned_line_data(coords, sxy, felt_ride, fare if fare is not None else _year_fare(ops, current_year, arc[-1] * mpg),
                                 ops=ops, region=regions, year=current_year, spot_scale=scale)
    if planned is None:
        return 0.0
    planned_number = len(lines)
    # The service a fleet of ``vehicles`` can run all day: riders wait for it like any line.
    one_way = arc[-1] * mpg / speed_mph + k * STATION_DWELL_MINUTES_PER_STOP / 60.0
    freq = max(0.0, vehicles / max(1e-6, 2 * one_way + TERMINAL_TURNAROUND_MINUTES / 60.0))
    planned.tph = {p: freq for p in SCHEDULE_PERIODS}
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
    # (taxis are limited as in the real ridership: riders who find no cab take their other options)
    room = game_presets.taxi_max_trip_share(int(current_year))
    for sp in ESTIMATE_SPOT_PAIRS:
        routes, shares, taxi = router.block(0, router.n, frozenset(), sp, periods=SCHEDULE_PERIODS, with_taxi=True)
        for p in SCHEDULE_PERIODS:
            on_planned = uses_planned[routes]
            mine = float((trips * shares[p] * on_planned).sum())
            if p in taxi:
                moved, wanted = taxi[p]
                wanted_trips = float((trips * wanted).sum())
                available = min(1.0, room * float(trips.sum()) / wanted_trips) if wanted_trips > 0 else 1.0
                mine += (1.0 - available) * float((trips * moved * on_planned).sum())
            riders += float(period_trips[p]) * mine / len(ESTIMATE_SPOT_PAIRS)
    # How many of them take it: an average line's quality (how often it comes is in the waits).
    take = 0.5
    return riders * take


def _year_fare(ops, year: int, length_miles: float) -> float:
    """The fare a new line would charge: what riders accept that year (longer lines more)."""
    try:
        from inflation_utils import get_nominal_fare_cap
        _, cap = get_nominal_fare_cap(int(year), start_year=ops.get_timeline_start_year(),
                                      end_year=ops.get_timeline_end_year())
        return float(cap)
    except Exception:
        return 10.0


def _planned_line_data(coords: np.ndarray, sxy: np.ndarray, ride: np.ndarray, fare: float,
                       ops=None, region=None, year: int = None, spot_scale=None):
    """_LineData for a planned line (stops ``sxy``, stop-to-stop hours ``ride``). With ``region``
    (the places' landmass ids) nobody walks to a stop across water."""
    delta = coords[:, None, :] - sxy[None, :, :]
    reach = MAX_WALK_DISTANCE + CELL_SPOT_REACH * (1.0 if spot_scale is None else float(np.max(spot_scale)))
    close = np.flatnonzero((np.hypot(delta[:, :, 0], delta[:, :, 1]) <= reach + 1e-9).any(axis=1))
    if close.size == 0:
        return None
    cell = _cell_spots(None if spot_scale is None else np.asarray(spot_scale)[close])
    spots = delta[close][:, None, :, :] + (cell[None, :, None, :] if cell.ndim == 2 else cell[:, :, None, :])
    dist = np.hypot(spots[..., 0], spots[..., 1])
    dist[dist > MAX_WALK_DISTANCE] = np.inf
    if region is not None and ops is not None:
        _cut_walks_across_water(ops, dist, np.asarray(region)[close], sxy, year)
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

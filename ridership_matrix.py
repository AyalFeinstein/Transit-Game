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


def split_special_crowds(ops, points, pops, near=None) -> tuple:
    """(residents of each point, [(event days or 0 for daily, point indices, people)]): the people at
    special locations (special_locations.special_crowds) taken out of ``pops``, those whose own
    cell is one of ``points``. ``near``: the cells merged into ``points`` (each crowd goes to the nearest)."""
    from special_locations import special_crowds
    pops = np.array(pops, dtype=np.float64)
    points = np.asarray(points, dtype=np.float64)
    out = []
    for days, there in special_crowds(ops.game.get_map()) if len(points) else ():
        found = {}
        for cell, people in there.items():
            if near is not None and tuple(cell) not in near:
                continue
            gap = np.hypot(points[:, 0] - cell[0], points[:, 1] - cell[1])
            i = int(gap.argmin())
            people = min(float(people), float(pops[i]))
            if (near is not None or gap[i] < 1e-6) and people > 0:
                pops[i] -= people
                found[i] = found.get(i, 0.0) + people
        if found:
            out.append((int(days), np.array(list(found), dtype=np.int64), np.array(list(found.values()))))
    return pops, out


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
    out at once: the miles between them along the track at the fastest vehicle's speed, plus the
    dwell at each stop on the way (Operations.portion_station_visits: their places on the track,
    whatever the order of the station list); inf between pieces of a cut line, 0 at the same spot."""
    from game_presets import STATION_DWELL_MINUTES_PER_STOP
    from operations import vehicle_speed_source
    k = len(stations)
    times = np.full((k, k), np.inf)
    vehicles = [v for v in (line.get_vehicles() or []) if vehicle_speed_source(v) is not None]
    if not vehicles or len(line.get_stations() or []) < 2 or k == 0:
        return times
    if not hasattr(ops, 'portion_station_visits'):
        return _station_times_pairwise(ops, line, stations)
    at_place = {}
    for i, st in enumerate(stations):
        at_place.setdefault((float(st.get_x()), float(st.get_y())), []).append(i)
    served = {(float(st.get_x()), float(st.get_y())) for st in line.get_stations()}
    for place, same in at_place.items():
        if place in served:
            times[np.ix_(same, same)] = 0.0
    speed = max(float(getattr(vehicle_speed_source(v), 'average_speed', 0) or 0) for v in vehicles)
    if speed <= 0:
        return times
    for p, portion in enumerate(ops.get_line_operational_route_portions(line)):
        if len(portion) < 2:
            continue
        who, miles, number = [], [], []
        for place, mile, n in ops.portion_station_visits(line, portion, p):
            for i in at_place.get(place, ()):
                who.append(i)
                miles.append(mile)
                number.append(n)
        if not who:
            continue
        who, miles, number = np.array(who), np.array(miles), np.array(number)
        hours = (np.abs(miles[:, None] - miles[None, :]) / speed
                 + np.abs(number[:, None] - number[None, :]) * STATION_DWELL_MINUTES_PER_STOP / 60.0)
        np.minimum.at(times, (who[:, None], who[None, :]), hours)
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


def _board_alight(walk: np.ndarray, ride: np.ndarray, spot_pairs=None) -> tuple:
    """From each spot the fastest walk-and-ride to each station, and from each station the fastest
    ride-and-walk to each spot (places x 9 x stations, hours). ``spot_pairs``: only the origin
    and destination spots these use are worked out (the rest stay out of reach)."""
    board, alight = np.full(walk.shape, np.inf), np.full(walk.shape, np.inf)
    origins = range(9) if spot_pairs is None else sorted({o for o, _d in spot_pairs})
    dests = range(9) if spot_pairs is None else sorted({d for _o, d in spot_pairs})
    for out, spots, times in ((board, origins, ride), (alight, dests, ride.T)):
        for spot in spots:
            from_spot = walk[:, spot, :]                     # places x stations
            best = out[:, spot, :]
            for s in range(walk.shape[2]):
                near = np.flatnonzero(np.isfinite(from_spot[:, s]))
                if near.size:
                    best[near] = np.minimum(best[near], from_spot[near, s, None] + times[None, s, :])
    return board, alight


def _prepare_lines(ops, coords: np.ndarray, exclude_names=(), region=None, spot_scale=None, spot_pairs=None) -> tuple:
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
        board, alight = _board_alight(walk, ride, spot_pairs)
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
        flat_s, flat_r = best_s.reshape(K, -1), best_r.reshape(K, -1)
        time_weight = np.float32(TIME_WEIGHT)
        # A route so much worse than walking, driving or a taxi that nobody takes it (its wait
        # only makes it worse) is left out: most lines are of no use to most pairs.
        split_range = float(RIDERSHIP_ROUTE_SPLIT_RANGE)
        limit = None
        if split_range > 0:
            limit = walk.copy()
            for other in (car, stage):
                if other is not None:
                    np.minimum(limit, other, out=limit)
            limit *= np.float32((1.0 + split_range) * 1.00001)

        def offer(row_idx, col_idx, hours, extra_score, number):
            scores = hours * time_weight + np.float32(extra_score)
            rows_in = row_idx - start
            useful = np.isfinite(scores) if limit is None else scores < limit[np.ix_(rows_in, col_idx)]
            i, j = np.nonzero(useful)
            if not i.size:
                return
            pair = rows_in[i] * self.n + col_idx[j]
            s_in = scores[i, j]
            r_in = np.full(s_in.shape, number, dtype=np.int32)
            for k in range(K):  # insert into the pair's sorted best-K list
                cur_s, cur_r = flat_s[k][pair], flat_r[k][pair]
                better = s_in < cur_s
                flat_s[k][pair] = np.where(better, s_in, cur_s)
                flat_r[k][pair] = np.where(better, r_in, cur_r)
                s_in, r_in = np.where(better, cur_s, s_in), np.where(better, cur_r, r_in)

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
        # Only pairs with a route need that; for the rest the shares do not depend on the period.
        others = [walk]
        car_idx = taxi_idx = None
        if car is not None:
            car_idx = len(others)
            others.append(car)
        if stage is not None:
            taxi_idx = len(others)
            others.append(stage)
        extra = len(others)
        routed_mask = flat_r[0] >= 0
        routed = np.flatnonzero(routed_mask)
        unrouted = np.flatnonzero(~routed_mask)
        base_options = np.concatenate([np.stack([o.reshape(-1)[routed] for o in others]), flat_s[:, routed]], axis=0)
        routes_of = flat_r[:, routed]
        out = {}
        taxi_out = {}
        has_taxi = taxi_idx is not None
        from game_presets import CAPACITY_PERIOD
        periods = tuple(periods or SCHEDULE_PERIODS)
        track_cars = (car_idx is not None and not excluded and getattr(self, 'dest_weight', None) is not None
                      and CAPACITY_PERIOD in periods)
        without = None
        if unrouted.size and ((with_taxi and has_taxi) or track_cars):
            without = _split_shares(np.stack([o.reshape(-1)[unrouted] for o in others]))
        del stage, others, car, walk, limit

        def car_shares(pairs, shares):
            """Each row's share of its trips that drive, from the pairs given."""
            return np.bincount(pairs // self.n, weights=shares.astype(np.float64) * self.dest_weight[pairs % self.n],
                               minlength=rows)

        for period in periods:
            waits = self.route_waits(period)
            acc = np.zeros(routes_of.shape, dtype=np.float32)
            moved = np.zeros(routes_of.shape, dtype=np.float32) if with_taxi else None
            taxi = np.zeros(routes_of.shape[1:], dtype=np.float32) if with_taxi else None
            car_acc = np.zeros(rows, dtype=np.float64) if (track_cars and period == CAPACITY_PERIOD) else None
            for sample in range(waits.shape[0]):
                options = base_options.copy()
                options[extra:] += time_weight * waits[sample][routes_of]
                split_ = _split_shares(options)
                acc += split_[extra:].astype(np.float32)
                if car_acc is not None:
                    car_acc += car_shares(routed, split_[car_idx])
                if with_taxi and has_taxi:
                    t = split_[taxi_idx].astype(np.float32)
                    taxi += t
                    with np.errstate(divide='ignore', invalid='ignore'):
                        moved += split_[extra:].astype(np.float32) * np.where(t < 0.999, t / (1.0 - t), 0.0)[None]
            n_samples = np.float32(waits.shape[0])
            if car_acc is not None:
                car_acc /= float(waits.shape[0])
                if without is not None:
                    car_acc += car_shares(unrouted, without[car_idx])
                self.car_rows[(start, tuple(spot_pair))] = car_acc

            def spread(values):
                full = np.zeros((K, rows * self.n), dtype=np.float32)
                full[:, routed] = values / n_samples
                return full.reshape(K, rows, self.n)
            out[period] = spread(acc)
            if with_taxi:
                all_taxi = np.zeros(rows * self.n, dtype=np.float32)
                all_taxi[routed] = taxi / n_samples
                if without is not None and has_taxi:
                    all_taxi[unrouted] = without[taxi_idx]
                taxi_out[period] = (spread(moved), all_taxi.reshape(rows, self.n))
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
    n = len(served)
    if n < 2:
        return {}, {}
    # The people at special locations are not residents: they make their own trips (below).
    from special_locations import special_crowds
    total_population = float(sum(population.values()))
    total_population -= sum(min(float(v), float(population.get(c, 0) or 0))
                            for _days, there in special_crowds(ops.game.get_map()) for c, v in there.items())
    if total_population <= 0:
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
    pops, crowds = split_special_crowds(ops, coords, [population[pt] for pt in served])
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
    # Special locations: everyone there comes and goes home again every day, or on a stadium's event
    # days, from homes in proportion to their people (game_presets.special_trip_hours).
    # An event's evening hours are hours of their own: that day's trips and the event's together.
    slots = []    # (weekend, hour, period, days a year, trips a year)
    crowd_trips = [[] for _ in crowds]   # each crowd's trips a year a person in each slot
    event_total = sum(days for days, _i, _p in crowds)
    for weekend, days, periods in ((False, workdays, HOUR_PERIODS), (True, weekend_days, WEEKEND_HOUR_PERIODS)):
        if days <= 0:
            continue
        for h, trips in enumerate(game_presets.daily_trips_by_hour(travelers, weekend)):
            events = [] if weekend else [
                (k, float(d)) for k, (d, _i, _p) in enumerate(crowds)
                if d and event_total < days and game_presets.special_trip_hours(True).get(h)]
            plain = float(days) - sum(d for _k, d in events)
            for event, slot_days in [(None, plain)] + events:
                slots.append((weekend, h, periods[h], slot_days, float(trips) * slot_days))
                for k, (d, _i, _p) in enumerate(crowds):
                    there = d == 0 or event == k
                    crowd_trips[k].append(game_presets.special_trip_hours(d > 0).get(h, 0.0) * slot_days * economy
                                          if there else 0.0)
    slot_trips = np.array([t for *_x, t in slots])
    crowd_trips = np.array(crowd_trips, dtype=np.float64).reshape(len(crowds), len(slots))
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
        plus the riders who wanted a taxi but found none. Then a row for each special crowd: its
        trips on each route if each of its people made one (both ways count as the way there)."""
        demand = {p: np.zeros((1 + len(crowds), route_count)) for p in periods}
        moved = {p: np.zeros((1 + len(crowds), route_count)) for p in periods}
        homes = pops / total_population * spot_weight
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
                for j, (_days, at, people) in enumerate(crowds, start=1):
                    coming = homes[a:b, None] * people[None, :]
                    if history:
                        coming = coming * left[:, at]
                    for c in range(ROUTE_CHOICES):
                        to = routes[c][:, at]
                        taken = to >= 0
                        if taken.any():
                            for p in periods:
                                demand[p][j] += np.bincount(to[taken], weights=(coming * shares[p][c][:, at])[taken],
                                                            minlength=route_count)
                                if p in taxi:
                                    moved[p][j] += np.bincount(
                                        to[taken], weights=(coming * taxi[p][0][c][:, at])[taken], minlength=route_count)
                for c in range(ROUTE_CHOICES):
                    taken = routes[c] >= 0
                    if taken.any():
                        for p in periods:
                            demand[p][0] += np.bincount(routes[c][taken], weights=(looking * shares[p][c])[taken],
                                                     minlength=route_count)
                            if p in taxi:
                                moved[p][0] += np.bincount(routes[c][taken], weights=(looking * taxi[p][0][c])[taken],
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
        out = np.stack([demand[p][0] for _w, _h, p, _d, _t in slots]) * slot_trips[:, None]
        for k in range(len(crowds)):
            out += np.stack([demand[p][k + 1] for _w, _h, p, _d, _t in slots]) * crowd_trips[k][:, None]
        return out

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
    kind_days = {False: float(workdays), True: float(weekend_days)}
    for k, (weekend, h, _p, days, _t) in enumerate(slots):
        per_day = by_name(riders_slots[k]) / kind_days[weekend]   # (event evenings: averaged in)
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
                                  exclude_lines=(), stops: list = None, seats: int = None,
                                  quality: float = None) -> float:
    """Riders a year a planned line along ``route_points`` would carry, from the same trip matrix
    as the real ridership: the people near its stops (this year's share of them making a trip,
    to destinations picked by population), each pair splitting between walking/driving, the
    existing lines and the planned one by the quadratic share rule. Only the places near the
    planned stops are computed, so it is fast enough for build decisions. ``seats``: of one
    vehicle; the peak's riders are then limited to the seats it runs, as on real lines. ``quality``:
    the line's expected quality, which riders weigh the ride by (PLANNED_LINE_QUALITY)."""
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
           tuple(tuple(p) for p in stops) if stops else None, seats, quality)
    if key in cache:
        return cache[key]
    # (the same line at another fare or with another fleet: only the choices are worked out again)
    setting = key[:4] + key[6:8] + (quality,)
    prepared = cache.get('prepared')
    if prepared is None or prepared[0] != setting:
        prepared = cache['prepared'] = (setting, _prepare_planned_route(
            ops, route_points, current_year, speed_mph=speed_mph, stop_spacing=stop_spacing,
            exclude_lines=exclude_lines, stops=stops, cache=cache, quality=quality))
    value = (_planned_route_riders(ops, prepared[1], current_year, fare, vehicles, seats)
             if prepared[1] is not None else 0.0)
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


def _stops_along(ops, route_points, stops) -> tuple:
    """(the stops in order along the route, how far along it each lies in grid units), or the stops
    as given and None when one is not on it."""
    route = [tuple(p[:2]) for p in route_points]
    ends = [0.0]
    for a, b in zip(route, route[1:]):
        ends.append(ends[-1] + float(np.hypot(b[0] - a[0], b[1] - a[1])))
    placed = []
    for x, y in stops:
        try:
            at = ops._locate_position_on_route(route, x, y, max_distance=5.0)[0]
        except ValueError:
            return list(stops), None
        i = min(int(at), len(route) - 2)
        placed.append((ends[i] + (at - i) * (ends[i + 1] - ends[i]), (x, y)))
    placed.sort()
    return [stop for _at, stop in placed], [at for at, _stop in placed]


def _prepare_planned_route(ops, route_points, current_year, *, speed_mph, stop_spacing,
                           exclude_lines, stops, cache, quality=None):
    """All of a planned line's estimate that does not depend on its fare or fleet, for
    _planned_route_riders: (router, the planned line, which routes use it, people of each place,
    all people, its length in miles, hours of a vehicle's round trip), or None when nobody can use it."""
    from game_presets import SCHEDULE_PERIODS, TERMINAL_TURNAROUND_MINUTES, STATION_DWELL_MINUTES_PER_STOP
    game_map = ops.game.get_map()
    places = cache.get('places')    # (every inhabited place, its people, all people)
    if places is None:
        people = [(pt, pop) for pt, pop in game_map.population.items() if pop > 0]
        places = cache['places'] = (np.array([pt for pt, _pop in people], dtype=np.float64).reshape(-1, 2),
                                    np.array([pop for _pt, pop in people], dtype=np.float64))
    all_xy, all_pops = places
    from special_locations import special_crowds
    crowded = special_crowds(game_map)
    total_population = float(all_pops.sum()) - sum(sum(there.values()) for _days, there in crowded)
    if total_population <= 0:
        return None
    try:
        from map_preset_loader import get_preset_miles_per_grid_unit
        mpg = float(get_preset_miles_per_grid_unit(getattr(game_map, 'map_preset_name', None)) or 1.0)
    except Exception:
        mpg = 1.0
    spacing = float(stop_spacing) if stop_spacing else max(0.5, 1.0 / max(1e-6, mpg))  # ~a mile
    along = None
    if stops:
        stops, along = _stops_along(ops, route_points, stops)
    else:
        stops = _planned_stops(route_points, spacing)
    sxy = np.array(stops, dtype=np.float64)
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
    far = MAX_WALK_DISTANCE + 0.5
    idx = np.flatnonzero((all_xy >= reach.min(axis=0) - far).all(axis=1) & (all_xy <= reach.max(axis=0) + far).all(axis=1))
    if idx.size:
        close = all_xy[idx]
        idx = idx[np.hypot(close[:, None, 0] - reach[None, :, 0], close[:, None, 1] - reach[None, :, 1]).min(axis=1) <= far]
    if idx.size < 2:
        return None
    coords, pops = all_xy[idx], all_pops[idx]
    near = {(x, y) for x, y in coords.tolist()} if crowded else None
    regions = _regions(ops, coords, current_year)
    if regions is not None:
        coords, pops, regions, scale = _coarsen_points(coords, pops, ESTIMATE_MAX_POINTS, regions, with_scale=True)
    else:
        coords, pops, scale = _coarsen_points(coords, pops, ESTIMATE_MAX_POINTS, with_scale=True)
    # (the people at special locations make their own trips: _planned_route_riders)
    pops, crowds = split_special_crowds(ops, coords, pops, near) if crowded else (pops, [])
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
    if along is not None:   # (where the stops lie along the track, in grid units)
        arc = np.asarray(along, dtype=np.float64) - float(along[0])
    k = len(stops)
    order = np.arange(k)
    ride = (np.abs(arc[:, None] - arc[None, :]) * mpg / speed_mph
            + np.abs(order[:, None] - order[None, :]) * STATION_DWELL_MINUTES_PER_STOP / 60.0)
    np.fill_diagonal(ride, np.inf)
    # (riders weigh the ride by a new line's quality, as for running lines)
    from game_presets import PLANNED_LINE_QUALITY, quality_ride_time_factor
    felt_ride = ride * quality_ride_time_factor(PLANNED_LINE_QUALITY if quality is None else quality)

    router = _Router.__new__(_Router)
    router.coords = coords
    router.n = len(coords)
    _setup_cars(router, ops.game, int(current_year), coords)
    router.dest_weight = None
    router.taxi = taxi_terms(int(current_year))
    router.region = regions
    router.spot_scale = scale
    lines, transfers = _prepare_lines(ops, coords, exclude_names=set(exclude_lines or ()), region=regions,
                                      spot_scale=scale, spot_pairs=ESTIMATE_SPOT_PAIRS)
    planned = _planned_line_data(coords, sxy, felt_ride, 0.0, ops=ops, region=regions, year=current_year, spot_scale=scale)
    if planned is None:
        return None
    planned_number = len(lines)
    one_way = arc[-1] * mpg / speed_mph + k * STATION_DWELL_MINUTES_PER_STOP / 60.0
    round_trip = max(1e-6, 2 * one_way + TERMINAL_TURNAROUND_MINUTES / 60.0)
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

    return router, planned, uses_planned, (pops, crowds), total_population, float(arc[-1] * mpg), round_trip


def _planned_route_riders(ops, prepared, current_year, fare, vehicles=1, seats=None) -> float:
    """Riders a year on the planned line of _prepare_planned_route at ``fare`` (None: the year's)
    with ``vehicles`` vehicles (of ``seats`` seats: no more riders in the peak than those hold)."""
    import game_presets
    from game_presets import (
        CAPACITY_PERIOD, HOURS_PER_YEAR, SCHEDULE_PERIOD_YEAR_FRACTIONS, SCHEDULE_PERIODS, trip_making_share,
    )
    router, planned, uses_planned, (pops, crowds), total_population, miles, round_trip = prepared
    # The service its fleet can run all day: riders wait for it like any line.
    planned.tph = {p: max(0.0, vehicles / round_trip) for p in SCHEDULE_PERIODS}
    router.__dict__.pop('_wait_table', None)   # (the waits of the fleet asked about before)
    planned.fare_score = float(fare if fare is not None else _year_fare(ops, current_year, miles)) * _COST_FACTOR
    # Riders on the planned line: trips between the places near it, split by the share rule.
    period_trips = game_presets.annual_trips_by_period(
        total_population * trip_making_share(int(current_year)) * game_presets.early_rides_multiplier(int(current_year)),
        int(current_year))
    total_trips = 1.0   # route shares per trip; scaled by each period's trips below
    riders = dict.fromkeys(SCHEDULE_PERIODS, 0.0)
    pi = pops / total_population
    trips = total_trips * pi[:, None] * pi[None, :]
    np.fill_diagonal(trips, 0.0)
    # The trips of the people at special locations, there and home, each period of the year; an
    # event's at most what the fleet can carry on its evenings.
    special = [(days, at, pi[:, None] * people[None, :], game_presets.special_trips_by_period(int(current_year), days))
               for days, at, people in crowds]
    event_riders = [0.0] * len(special)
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
            riders[p] += float(period_trips[p]) * mine / len(ESTIMATE_SPOT_PAIRS)
            for k, (days, at, coming, by_period) in enumerate(special):
                if by_period[p] <= 0:
                    continue
                there = float((coming * (shares[p] * on_planned)[:, :, at]).sum())
                if p in taxi:
                    there += (1.0 - available) * float((coming * (moved * on_planned)[:, :, at]).sum())
                there *= by_period[p] / len(ESTIMATE_SPOT_PAIRS)
                if days:
                    event_riders[k] += there
                else:
                    riders[p] += there
    # How many of them take it: an average line's quality (how often it comes is in the waits).
    take = 0.5
    carried = {p: r * take for p, r in riders.items()}
    if seats:
        # (each trip runs both ways: its seats twice, operations.seats_per_scheduled_trip)
        carried[CAPACITY_PERIOD] = min(carried[CAPACITY_PERIOD], 2.0 * float(seats) * planned.tph[CAPACITY_PERIOD]
                                       * SCHEDULE_PERIOD_YEAR_FRACTIONS[CAPACITY_PERIOD] * HOURS_PER_YEAR)
    evening = len(game_presets.special_trip_hours(True)) * 2.0 * float(seats or 30) * vehicles / round_trip
    return sum(carried.values()) + sum(min(take * r, days * evening)
                                       for r, (days, *_x) in zip(event_riders, special) if days)


def estimate_duplicate_line_riders(ops, line, stops: list, current_year: int, own_names, *, speed_mph: float,
                                   vehicles: int, fare: float, quality: float, kept_service: float = 1.0) -> tuple:
    """What a duplicate of ``line`` stopping only at ``stops`` would do: (riders a year it would
    carry, riders a year the lines ``own_names`` would lose). ``kept_service``: the share of its
    service ``line`` keeps (less than 1 when its vehicles move to the duplicate)."""
    import copy
    route = [tuple(p[:2]) for p in (line.get_route() or [])]
    prepared = _prepare_planned_route(ops, route, current_year, speed_mph=speed_mph, stop_spacing=None,
                                      exclude_lines=(), stops=stops, cache={})
    if prepared is None:
        return 0.0, 0.0
    router, planned, uses_planned, *rest = prepared
    number = len(router.lines) - 1
    # (riders on two of the company's lines count for each)
    takes = [min(1.0, max(0.0, 0.5 + (float(getattr(d.line, 'quality', 1.0)) - 1.0) * 0.15))
             if d.line is not None and d.name in own_names else 0.0 for d in router.lines]
    alone = copy.copy(router)
    alone.lines = router.lines[:number]
    alone.transfers = [t for t in router.transfers if number not in t[:2]]
    alone.route_lines = [(i,) for i in range(number)] + [t[:2] for t in alone.transfers]

    def own(r):
        return np.array([sum(takes[i] for i in members) for members in r.route_lines] + [0.0])
    if kept_service < 1.0:
        router.lines = list(router.lines)
        for i, data in enumerate(router.lines[:number]):
            if data.name == line.name:
                router.lines[i] = data = copy.copy(data)
                data.tph = {p: f * kept_service for p, f in (data.tph or {}).items()}
    after = _planned_route_riders(ops, (router, planned, own(router), *rest), current_year, fare, vehicles) / 0.5
    before = _planned_route_riders(ops, (alone, planned, own(alone), *rest), current_year, fare, vehicles) / 0.5
    take = min(1.0, max(0.0, 0.5 + (float(quality) - 1.0) * 0.15))
    riders = _planned_route_riders(ops, prepared, current_year, fare, vehicles) / 0.5 * take
    return riders, max(0.0, before - after)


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
    board, alight = _board_alight(walk, ride, ESTIMATE_SPOT_PAIRS)
    data = _LineData()
    data.line, data.name, data.idx = None, '(planned)', idx
    data.walk = walk.astype(np.float32)
    data.board = board.astype(np.float32)
    data.alight = alight.astype(np.float32)
    data.fare_score = float(fare) * _COST_FACTOR
    data.used_stops = [t for t in range(k) if np.isfinite(board[:, :, t]).any() and np.isfinite(walk[:, :, t]).any()]
    return data

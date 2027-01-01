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
   A score is the trip's time (``game_presets.RIDERSHIP_TIME_WEIGHT`` an hour), its miles (each
   ``RIDERSHIP_DISTANCE_MINUTES_PER_MILE`` more minutes) and what it costs.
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
import os

import numpy as np

from game_presets import STEADY_PACE

from game_presets import (
    RIDERSHIP_COST_PER_HOUR_VALUE, RIDERSHIP_COST_WEIGHT, RIDERSHIP_DISTANCE_MINUTES_PER_MILE, RIDERSHIP_TIME_WEIGHT,
    walking_time_factor,
)

MAX_WALK_DISTANCE = 5.0        # Operations.find_stations_near_point
WALKING_SPEED_MPH = 2.8        # (3 until 30 December 2026)
# (driving: game_presets.CAR_*, see car_terms)
TIME_WEIGHT = float(RIDERSHIP_TIME_WEIGHT)
TRANSFER_PENALTY_HOURS = 0.25
_COST_FACTOR = float(RIDERSHIP_COST_WEIGHT) / float(RIDERSHIP_COST_PER_HOUR_VALUE)
# Every mile travelled counts this many hours besides the time it takes (all ways alike).
DISTANCE_HOURS_PER_MILE = float(RIDERSHIP_DISTANCE_MINUTES_PER_MILE) / 60.0
# A mile on foot as riders feel it: the time it takes (by the quality of walking) and the mile itself.
FELT_WALKING_SPEED_MPH = WALKING_SPEED_MPH / walking_time_factor()
WALK_HOURS_PER_MILE = 1.0 / FELT_WALKING_SPEED_MPH + DISTANCE_HOURS_PER_MILE



def taxi_terms(year: int):
    """(time score per mile on empty roads, distance and fare score per mile, score per trip) of a taxi in
    ``year``: its door-to-door time at that
    year's speed, counted 1 / TAXI_COMFORT as much (it is comfortable), the miles themselves, plus its fare (base and
    per mile, times the fare factor; fixed in money like the cost of driving), in the same score
    as walking and the lines. None while there are no taxis."""
    import game_presets as g
    if g.taxi_max_trip_share(int(year)) <= 0:
        return None
    fare = float(g.TAXI_FARE_FACTOR)
    return (TIME_WEIGHT / (g.taxi_speed_mph(int(year)) * float(g.TAXI_COMFORT)),
            TIME_WEIGHT * DISTANCE_HOURS_PER_MILE + float(g.TAXI_FARE_PER_MILE) * fare * _COST_FACTOR,
            float(g.TAXI_BASE_FARE) * fare * _COST_FACTOR)


def car_terms(year: int):
    """(time score per mile on empty roads, distance and gas score per mile, score per trip: none) of driving in
    ``year`` (None before game_presets.CAR_FROM_YEAR), in the same score as walking and the lines."""
    import game_presets as g
    if int(year) < int(g.CAR_FROM_YEAR):
        return None
    return (TIME_WEIGHT / g.car_speed_mph(int(year)),
            g.car_gas_per_mile(int(year)) * _COST_FACTOR + TIME_WEIGHT * DISTANCE_HOURS_PER_MILE, 0.0)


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
    import game_presets as g
    router.car = car_terms(int(year))
    router.car_owners = g.car_owner_share(int(year))
    router.car_slow = car_slowdowns(game, points) if router.car is not None else None
    router.car_rows = {}     # (start, spot pair) -> share of each origin row's trips that drive


# Matrix cells handled at once: rows are taken in blocks of about this many cells (memory: a few
# arrays of that size).
BLOCK_CELLS = 300_000
# Blocks worked out side by side (numpy leaves the other processor cores free to work meanwhile).
# Their results are added up in the same order as one by one, so the riders are the same.
WORKERS = max(1, min(4, (os.cpu_count() or 1) - 1))


# From this many pairs on, the shares of different service are worked out side by side.
SIDE_BY_SIDE_PAIRS = 100_000


def _side_by_side(work, tasks: list):
    """``work(*task)`` of every task, in their order."""
    if WORKERS < 2 or len(tasks) < 2:
        return (work(*task) for task in tasks)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(min(WORKERS, len(tasks)), thread_name_prefix='riders') as pool:
        return list(pool.map(lambda task: work(*task), tasks))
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
    __slots__ = ('line', 'name', 'idx', 'walk', 'board', 'alight', 'fare_score', 'used_stops', 'tph', 'stops', 'ride')


def _station_times(ops, line, stations) -> tuple:
    """(hours, miles) between every two stations of the line for its average rider (inf: not possible).
    Cached on ``ops`` until the network changes (invalidate_ridership_cache)."""
    cache = ops.__dict__.setdefault('_station_times_cache', {})
    key = (id(line), tuple(id(st) for st in stations), tuple(id(v) for v in (line.get_vehicles() or [])),
           len(line.get_route() or []), round(ops.line_ride_speed(line) or 0.0, 6), line.running_pace())
    hit = cache.get(key)
    if hit is not None:
        return hit
    times = _station_times_uncached(ops, line, stations)
    cache[key] = times
    return times


def _station_times_uncached(ops, line, stations) -> tuple:
    """(hours, miles): the same hours as Operations.calculate_train_route_time for every pair of stations, worked
    out at once: the miles between them along the track at the speed riders travel at (the average of
    its vehicles, a bus in its traffic: Operations.line_ride_speed; a train slowed by each stop:
    game_presets.running_hours), plus the
    stopping time at each stop on the way (Operations.portion_station_visits: their places on the track,
    whatever the order of the station list); inf between pieces of a cut line, 0 at the same spot."""
    from game_presets import running_hours
    from operations import vehicle_speed_source
    k = len(stations)
    times, apart = np.full((k, k), np.inf), np.full((k, k), np.inf)
    vehicles = [v for v in (line.get_vehicles() or []) if vehicle_speed_source(v) is not None]
    if not vehicles or len(line.get_stations() or []) < 2 or k == 0:
        return times, apart
    if not hasattr(ops, 'portion_station_visits'):
        return _station_times_pairwise(ops, line, stations)
    at_place = {}
    for i, st in enumerate(stations):
        at_place.setdefault((float(st.get_x()), float(st.get_y())), []).append(i)
    served = {(float(st.get_x()), float(st.get_y())) for st in line.get_stations()}
    for place, same in at_place.items():
        if place in served:
            times[np.ix_(same, same)] = apart[np.ix_(same, same)] = 0.0
    speed = ops.line_ride_speed(line) or 0.0
    if speed <= 0:
        return times, apart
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
        between = np.abs(miles[:, None] - miles[None, :])
        stops = np.abs(number[:, None] - number[None, :])
        pace = line.running_pace()
        hours = running_hours(between, stops, speed, pace) + stops * pace[2]
        np.minimum.at(times, (who[:, None], who[None, :]), hours)
        np.minimum.at(apart, (who[:, None], who[None, :]), between)
    return times, apart


def _station_times_pairwise(ops, line, stations) -> tuple:
    """Station-to-station (hours, miles) one pair at a time (Operations.calculate_train_route_time;
    the miles from the hours at the fastest vehicle's speed)."""
    k = len(stations)
    times = np.full((k, k), np.inf)
    from operations import vehicle_speed_source
    vehicles = [v for v in (line.get_vehicles() or []) if vehicle_speed_source(v) is not None]
    if not vehicles:
        return times, times.copy()
    for s in range(k):
        for t in range(k):
            best = None
            for vehicle in vehicles:
                hours = ops.calculate_train_route_time(stations[s], stations[t], line, vehicle)
                if hours is not None and (best is None or hours < best):
                    best = hours
            if best is not None:
                times[s, t] = best
    return times, times * max(float(getattr(vehicle_speed_source(v), 'average_speed', 0) or 0) for v in vehicles)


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
    m, _nine, k = walk.shape
    origins = list(range(9)) if spot_pairs is None else sorted({o for o, _d in spot_pairs})
    dests = list(range(9)) if spot_pairs is None else sorted({d for _o, d in spot_pairs})
    for out, spots, times in ((board, origins, ride), (alight, dests, ride.T)):
        from_spots = walk[:, spots, :].reshape(m * len(spots), k)
        who, station = np.nonzero(np.isfinite(from_spots))      # (every walk there is, by spot)
        if not who.size:
            continue
        first = np.flatnonzero(np.concatenate(([True], who[1:] != who[:-1])))
        best = np.full((m * len(spots), k), np.inf)
        best[who[first]] = np.minimum.reduceat(from_spots[who, station][:, None] + times[station], first, axis=0)
        out[:, spots, :] = best.reshape(m, len(spots), k)
    return board, alight


def _running_lines(ops, exclude_names=()) -> list:
    """(line, its name's own line, stations, their places, felt station-to-station hours, trains/hour)
    of every line something runs on. A line cut by damage counts as one line per piece
    (Operations.line_service_parts)."""
    from game_presets import quality_ride_time_factor
    out = []
    for whole in (ops.game.get_map().get_lines_by_name() or {}).values():
        if exclude_names and whole.name in exclude_names:
            continue
        for line in (ops.line_service_parts(whole) if hasattr(ops, 'line_service_parts') else [whole]):
            stations = list(line.get_stations() or [])
            if len(stations) < 2:
                continue
            ride, miles = _station_times(ops, line, stations)
            if not np.isfinite(ride[~np.eye(len(stations), dtype=bool)]).any():
                continue  # nothing runs on it
            # Riders weigh the ride by the line's quality (longer rides: quality counts for more), and
            # the miles along the track count too (a roundabout line loses riders).
            ride = ride * quality_ride_time_factor(getattr(line, 'quality', 1.0)) + miles * DISTANCE_HOURS_PER_MILE
            xy = np.array([(float(s.get_x()), float(s.get_y())) for s in stations], dtype=np.float64)
            out.append((line, whole.name, stations, xy, ride, _line_trains_per_hour(ops, line)))
    return out


def _prepare_lines(ops, coords: np.ndarray, exclude_names=(), region=None, spot_scale=None, spot_pairs=None,
                   running=None) -> tuple:
    """Per line: the points that can walk to it, and from each of the nine spots in such a point
    the walk to each station (walk), the fastest walk-and-ride to each station (board) and the
    fastest ride-and-walk from each station (alight). Times are as riders feel them: rides times
    game_presets.quality_ride_time_factor of the line's quality, and DISTANCE_HOURS_PER_MILE more for
    every mile ridden or walked.
    A line cut by damage counts as one line per piece (Operations.line_service_parts): riders
    cannot ride through the cut, and each piece has its own vehicles and trains/hour. The
    pieces keep the line's name, so their riders add up to the line's.
    ``running``: the lines (_running_lines) when they are already known."""
    lines = []
    by_position = {}  # station position -> [(line number, station number)]
    if running is None:
        running = _running_lines(ops, exclude_names)
    elif exclude_names:
        running = [r for r in running if r[1] not in exclude_names]
    reach = MAX_WALK_DISTANCE + CELL_SPOT_REACH * (1.0 if spot_scale is None else float(np.max(spot_scale)))
    if len(coords):
        low, high = coords.min(axis=0) - reach - 1e-6, coords.max(axis=0) + reach + 1e-6
    for line, _name, stations, xy, ride, tph in running:
        # (only the stations the places can walk to matter for getting on and off)
        by = np.flatnonzero(((xy >= low) & (xy <= high)).all(axis=1)) if len(coords) else ()
        if not len(by):
            continue
        around = np.flatnonzero(((coords >= xy[by].min(axis=0) - reach - 1e-6)
                                 & (coords <= xy[by].max(axis=0) + reach + 1e-6)).all(axis=1))
        delta = coords[around][:, None, :] - xy[None, by, :]        # n x k x 2
        near = (np.hypot(delta[:, :, 0], delta[:, :, 1]) <= reach + 1e-9).any(axis=1)
        close, delta = around[near], delta[near]
        if close.size == 0:
            continue
        # People live all over a cell: from each of nine spots, the walk to every station
        # within MAX_WALK_DISTANCE of the spot.
        cell = _cell_spots(None if spot_scale is None else np.asarray(spot_scale)[close])
        offsets = cell[None, :, None, :] if cell.ndim == 2 else cell[:, :, None, :]
        spots = delta[:, None, :, :] + offsets                                # c x 9 x k x 2
        near = np.hypot(spots[..., 0], spots[..., 1])                         # c x 9 x k
        near[near > MAX_WALK_DISTANCE] = np.inf
        if region is not None:
            _cut_walks_across_water(ops, near, region[close], xy[by])
        some = np.isfinite(near).any(axis=(1, 2))
        if not some.any():
            continue
        idx = close[some]
        k = len(stations)
        walk = np.full((idx.size, 9, k), np.inf)                              # m x 9 x k
        walk[:, :, by] = near[some] * WALK_HOURS_PER_MILE
        board, alight = _board_alight(walk, ride, spot_pairs)
        data = _LineData()
        data.line, data.name, data.idx = line, line.name, idx
        data.walk = walk.astype(np.float32)
        data.board = board.astype(np.float32)
        data.alight = alight.astype(np.float32)
        data.fare_score = float(line.fare if hasattr(line, 'fare') else 10) * _COST_FACTOR
        data.used_stops = np.flatnonzero(np.isfinite(board).any(axis=(0, 1)) & np.isfinite(walk).any(axis=(0, 1))).tolist()
        data.tph, data.stops, data.ride = tph, xy, ride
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
    split = float(RIDERSHIP_ROUTE_SPLIT_RANGE)
    if split > 0:
        return _split_shares_in_place(options.copy(), split)
    best = options.min(axis=0)
    with np.errstate(invalid='ignore', divide='ignore'):
        weight = (options <= best[None]).astype(np.float32)      # the best option only (ties shared)
        weight[~np.isfinite(options)] = 0.0
        total = weight.sum(axis=0)
        return np.where(total[None] > 0, weight / np.maximum(total[None], np.float32(1e-12)), 0.0)


def _split_shares_in_place(options: np.ndarray, split: float) -> np.ndarray:
    """_split_shares with a ``split`` range above 0, written over the options."""
    best = options.min(axis=0)
    with np.errstate(invalid='ignore', divide='ignore'):
        options -= best
        options /= np.maximum(best, np.float32(1e-6), out=best)
        options /= np.float32(split)
        np.subtract(np.float32(1.0), options, out=options)
        np.fmax(options, np.float32(0.0), out=options)           # (no way at all: nothing)
        np.minimum(options, np.float32(1.0), out=options)
        options *= options
        total = options.sum(axis=0)
        options /= np.maximum(total, np.float32(1e-12), out=total)
    return options


def _choosers(waits, car, owners: float) -> list:
    """Who chooses, as [(share of the travelers, their waits, whether they can drive)]: everyone without a
    car at each of the possible waits (rows of ``waits``), and the ``owners`` of one at the average wait.
    ``car``: whether driving is among the options at all."""
    if car is None:
        return [(np.float32(1.0 / len(waits)), wait, True) for wait in waits]
    return [(np.float32((1.0 - owners) / len(waits)), wait, False) for wait in waits] + (
        [(np.float32(owners), waits.mean(axis=0), True)] if owners > 0 else [])


def _split_by_owners(options: np.ndarray, car, owners: float) -> np.ndarray:
    """_split_shares of everyone together, when only the ``owners`` share of them has option ``car``."""
    if car is None:
        return _split_shares(options)
    walkers = options.copy()
    walkers[car] = np.inf
    return _split_shares(walkers) * np.float32(1.0 - owners) + _split_shares(options) * np.float32(owners)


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
        walk = dist * np.float32(TIME_WEIGHT * WALK_HOURS_PER_MILE)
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
            # (held up in traffic as much as a car)
            slow = getattr(self, 'car_slow', None)
            felt = np.float32(stage_terms[0])
            if slow is not None:
                felt = (slow[start:stop, None] + slow[None, :]) * np.float32(0.5) * felt
            stage = dist * (felt + np.float32(stage_terms[1])) + np.float32(stage_terms[2])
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
        # A route so much worse than walking or a taxi that nobody without a car takes it (its wait
        # only makes it worse) is left out: most lines are of no use to most pairs.
        split_range = float(RIDERSHIP_ROUTE_SPLIT_RANGE)
        limit = None
        if split_range > 0:
            limit = walk.copy()
            if stage is not None:
                np.minimum(limit, stage, out=limit)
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
        owners = float(getattr(self, 'car_owners', 0.0))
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
        # (pairs with as many routes to choose from together: most have one)
        many = np.count_nonzero(routes_of >= 0, axis=0)
        groups = [(count, np.flatnonzero(many == count)) for count in range(1, K + 1)]
        groups = [(count, at, base_options[:extra + count].take(at, axis=1), routes_of[:count].take(at, axis=1))
                  for count, at in groups if at.size]
        routes_used = np.unique(
            np.concatenate([np.flatnonzero(np.bincount(routes.reshape(-1))) for _c, _a, _f, routes in groups]
                           or [np.zeros(0, dtype=np.int64)]))
        del base_options
        out = {}
        taxi_out = {}
        has_taxi = taxi_idx is not None
        from game_presets import CAPACITY_PERIOD
        periods = tuple(periods or SCHEDULE_PERIODS)
        track_cars = (car_idx is not None and not excluded and getattr(self, 'dest_weight', None) is not None
                      and CAPACITY_PERIOD in periods)
        without = None
        if unrouted.size and ((with_taxi and has_taxi) or track_cars):
            without = _split_by_owners(np.stack([o.reshape(-1)[unrouted] for o in others]), car_idx, owners)
        del stage, others, car, walk, limit

        def car_shares(pairs, shares):
            """Each row's share of its trips that drive, from the pairs given."""
            return np.bincount(pairs // self.n, weights=shares.astype(np.float64) * self.dest_weight[pairs % self.n],
                               minlength=rows)

        worked_out = {}      # the waits of the routes used -> the period they were first worked out for
        for period in periods:
            waits = self.route_waits(period)
            cars_too = track_cars and period == CAPACITY_PERIOD
            same = worked_out.setdefault(waits[:, routes_used].tobytes(), period)
            if same != period and not cars_too:      # (the same service as in another period)
                out[period] = out[same]
                if with_taxi:
                    taxi_out[period] = taxi_out[same]
                continue
            acc = np.zeros(routes_of.shape, dtype=np.float32)
            moved = np.zeros(routes_of.shape, dtype=np.float32) if with_taxi else None
            taxi = np.zeros(routes_of.shape[1:], dtype=np.float32) if with_taxi else None
            car_acc = np.zeros(rows, dtype=np.float64) if cars_too else None
            driving = np.zeros(routes_of.shape[1:], dtype=np.float32) if cars_too else None
            for part, wait, drives in _choosers(waits, car_idx, owners):
                wait = time_weight * wait
                for count, at, fixed, routes in groups:
                    options = fixed.copy()
                    if car_idx is not None and not drives:
                        options[car_idx] = np.inf
                    options[extra:] += wait.take(routes)
                    split_ = (_split_shares_in_place(options, split_range) if split_range > 0
                              else _split_shares(options).astype(np.float32))
                    ride = split_[extra:]
                    ride *= part
                    acc[:count, at] += ride
                    if cars_too and drives:
                        driving[at] = split_[car_idx] * part
                    if with_taxi and has_taxi:
                        t = split_[taxi_idx]
                        taxi[at] += t * part
                        with np.errstate(divide='ignore', invalid='ignore'):
                            ride *= np.where(t < 0.999, t / (1.0 - t), np.float32(0.0))
                        moved[:count, at] += ride
            if car_acc is not None:
                car_acc += car_shares(routed, driving)
                if without is not None:
                    car_acc += car_shares(unrouted, without[car_idx])
                self.car_rows[(start, tuple(spot_pair))] = car_acc

            def spread(values):
                full = np.zeros((K, rows * self.n), dtype=np.float32)
                full[:, routed] = values
                return full.reshape(K, rows, self.n)
            out[period] = spread(acc)
            if with_taxi:
                all_taxi = np.zeros(rows * self.n, dtype=np.float32)
                all_taxi[routed] = taxi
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
    # Riders on slower vehicles, or on a bus stuck in the rush hour's traffic, put up with less of a fare.
    take = {p: np.array([min(1.0, max(0.0, 0.5 + (data.line.quality - 1.0) * 0.15))
                         * ops.line_fare_acceptance(data.line, getattr(data.line, 'fare', 0) or 0, int(current_year), p)[0]
                         for data in router.lines]) for p in SCHEDULE_PERIODS}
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
    slot_take = np.stack([take[p] for _w, _h, p, _d, _t in slots])                     # S x lines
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

        def block_demand(k, sp):
            """One block and spot pair: ([(period, taxi trips, all trips)], [(demand or moved, period,
            row, trips on each route)], routes and peak shares to keep or None)."""
            a, b = blocks[k]
            looking = trips_matrix(pops, total_trips, a, b, map_total=total_population) * spot_weight
            routes, shares, taxi = choices_for(k, sp, excluded, periods)
            if history:
                left = previous_left.get((k, sp))
                if left is None:
                    left = share_left(k, sp)
                looking = looking * left
            cabs = [(p, float((looking * taxi[p][1]).sum()), float(looking.sum())) for p in taxi]
            parts, ends = [], []

            if starts is not None and sp == STATION_SPOT_PAIR and not history:
                peak = shares[CAPACITY_PERIOD]
                for j, (_days, at, people) in enumerate([(0, None, None)] + list(crowds)):
                    for c in range(ROUTE_CHOICES):
                        to = routes[c] if at is None else routes[c][:, at]
                        going = (looking if at is None else homes[a:b, None] * people[None, :]) * (
                            peak[c] if at is None else peak[c][:, at])
                        row, col = np.nonzero(to >= 0)
                        ends.append((j, a, np.bincount(to[row, col] * (b - a) + row, weights=going[row, col],
                                                       minlength=route_count * (b - a)).reshape(route_count, b - a),
                                     None if at is None else np.bincount(
                                         to[row, col] * len(at) + col, weights=going[row, col],
                                         minlength=route_count * len(at)).reshape(route_count, len(at))))

            def add(j, to, going, at=None):
                """The riders of the c-th choices ``to`` of these pairs (``at``: only to these places)."""
                taken = np.flatnonzero(to >= 0)
                if not taken.size:
                    return
                to, going, known = to.take(taken), going.take(taken), {}
                for p in periods:
                    for total, share in ((demand, shares[p]), (moved, taxi[p][0] if p in taxi else None)):
                        if share is None:
                            continue
                        if id(share) not in known:       # (the same in periods with the same service)
                            of = share[c] if at is None else share[c][:, at]
                            known[id(share)] = np.bincount(to, weights=going * of.take(taken), minlength=route_count)
                        parts.append((total, p, j, known[id(share)]))
            for j, (_days, at, people) in enumerate(crowds, start=1):
                coming = homes[a:b, None] * people[None, :]
                if history:
                    coming = coming * left[:, at]
                for c in range(ROUTE_CHOICES):
                    add(j, routes[c][:, at], coming, at)
            for c in range(ROUTE_CHOICES):
                add(0, routes[c], looking)
            keep = (routes.astype(route_dtype), shares[CAPACITY_PERIOD].astype(np.float16)) if (
                keep_routes and CAPACITY_PERIOD in shares) else None
            return cabs, parts, keep, ends
        for p in periods:
            router.route_waits(p)       # (known before the blocks ask for them side by side)
        tasks = [(k, sp) for k in range(len(blocks)) for sp in range(len(spot_pairs))]
        for task, (cabs, parts, keep, ends) in zip(tasks, _side_by_side(block_demand, tasks)):
            for p, taken, looking in cabs:
                taxi_trips[p] += taken
                all_trips[p] += looking
            for total, p, j, part in parts:
                total[p][j] += part
            for j, first, here, there in ends:
                if j == 0:
                    starts[0][:, first:first + here.shape[1]] += here
                else:         # (as many go there as come home again)
                    starts[j][:, first:first + here.shape[1]] += 0.5 * here
                    starts[j][:, crowds[j - 1][1]] += 0.5 * there[back]
            if keep is not None:
                stored[task] = keep
        for p in periods:
            if p not in taxi_availability:
                room = game_presets.taxi_max_trip_share(int(current_year)) * all_trips[p]
                taxi_availability[p] = min(1.0, room / taxi_trips[p]) if taxi_trips[p] > 0 else 1.0
                taxi_wanted[p] = taxi_trips[p] * float(period_trips[p])
            demand[p] = demand[p] + (1.0 - taxi_availability[p]) * moved[p]
        return demand
    taxi_wanted = {}
    # Where riders of each route start: routes x places, for everyone's trips and then each special
    # crowd's (the ends of the way back are the starts of the route the other way round, ``back``).
    starts, back = None, None
    if not fast:
        starts = [np.zeros((route_count, n)) for _ in range(1 + len(crowds))]
        number = {tuple(members): r for r, members in enumerate(router.route_lines)}
        back = np.array([number[tuple(reversed(members))] for members in router.route_lines], dtype=np.int64)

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
    wanted0 = (demand @ on_route) * slot_take
    with np.errstate(divide='ignore', invalid='ignore'):
        load0 = np.where(slot_cap > 0, wanted0 * mult / np.maximum(slot_cap, 1e-9), 0.0)
    hour_crowd = np.asarray(game_presets.crowding_take(load0), dtype=np.float64)
    crowded_slots = wanted0 * (1.0 - hour_crowd)
    hour_take = slot_take * hour_crowd                       # S x lines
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

    if starts is not None:
        ops.last_station_shares = _station_shares(
            router, back, starts[0] * slot_trips.sum() + sum(crowd_trips[k].sum() * starts[k + 1] for k in range(len(crowds))))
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


# The spot pair whose trips tell how a line's riders are spread over its stations.
STATION_SPOT_PAIR = 4


def _station_shares(router, back, starts) -> dict:
    """{line name: {station position: share of the line's riders who board there}}, from how many
    riders of each route start at each place (``starts``: routes x places; the other way round:
    ``back``). A trip boards and leaves at the stations that make it fastest; riders changing
    lines board the second one where they change. Every trip is made both ways, so as many leave
    at a station as board there."""
    walks, rides, boards = [], [], []
    for data in router.lines:
        walk, ride = data.walk.min(axis=1), np.array(data.ride, dtype=np.float32)
        np.fill_diagonal(ride, np.inf)
        walks.append(walk)
        rides.append(ride)
        # (from each place to each station: the fastest walk and ride, and the station it boards at)
        best, where = np.full(walk.shape, np.inf, dtype=np.float32), np.zeros(walk.shape, dtype=np.int64)
        for s in range(ride.shape[0]):
            hours = walk[:, s, None] + ride[s]
            better = hours < best
            best[better], where[better] = hours[better], s
        boards.append((best, where))
    counts = [np.zeros(len(data.stops)) for data in router.lines]
    for r, members in enumerate(router.route_lines):
        first, last = members[0], members[-1]
        a, b = router.lines[first], router.lines[last]
        going, coming = starts[r][a.idx], starts[back[r]][b.idx]
        if not going.any() or not coming.any():
            continue
        best, where = boards[first]
        if len(members) == 1:
            off, onward = np.arange(best.shape[1]), walks[last]
        else:
            off, onto = router.transfers[r - len(router.lines)][2:]
            onward = boards[last][0][:, onto]       # (rides take as long both ways)
        rows, cols = np.flatnonzero(going > 0), np.flatnonzero(coming > 0)
        hours = np.full((rows.size, cols.size), np.inf, dtype=np.float32)
        stop = np.zeros(hours.shape, dtype=np.int64)
        for k, station in enumerate(off):
            way = best[rows, station][:, None] + onward[cols, k]
            better = way < hours
            hours[better], stop[better] = way[better], k
        people = going[rows][:, None] * (coming[cols] / coming.sum()) * np.isfinite(hours)
        boarded = where[rows][np.arange(rows.size)[:, None], np.asarray(off)[stop]]
        counts[first] += np.bincount(boarded.ravel(), weights=people.ravel(), minlength=counts[first].size)
        if len(members) > 1:
            counts[last] += np.bincount(np.asarray(onto)[stop].ravel(), weights=people.ravel(), minlength=counts[last].size)
    out = {}
    for data, count in zip(router.lines, counts):      # (the pieces of a cut line together)
        here = out.setdefault(data.name, {})
        for (x, y), riders in zip(data.stops.tolist(), count.tolist()):
            here[round(x, 6), round(y, 6)] = here.get((round(x, 6), round(y, 6)), 0.0) + riders
    for name, here in out.items():
        total = sum(here.values())
        out[name] = {at: riders / total for at, riders in here.items()} if total > 0 else {}
    return {name: here for name, here in out.items() if here}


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
                                  pace: tuple = STEADY_PACE, stop_spacing: float = None, vehicles: int = 1, fare: float = None,
                                  exclude_lines=(), stops: list = None, seats: int = None,
                                  quality: float = None) -> float:
    """Riders a year a planned line along ``route_points`` would carry, from the same trip matrix
    as the real ridership: the people near its stops (this year's share of them making a trip,
    to destinations picked by population), each pair splitting between walking/driving, the
    existing lines and the planned one by the quadratic share rule. Only the places near the
    planned stops are computed, so it is fast enough for build decisions. ``seats``: of one
    vehicle; the peak's riders are then limited to the seats it runs, as on real lines. ``quality``:
    the line's expected quality, which riders weigh the ride by (PLANNED_LINE_QUALITY). ``pace``: the
    line's Line.running_pace (a usual bus line's if not given)."""
    from game_presets import (
        SCHEDULE_PERIODS, TERMINAL_TURNAROUND_MINUTES,
        frequency_ridership_factor, ridership_period_share, trip_making_share,
    )
    if not route_points or len(route_points) < 2:
        return 0.0
    # Remembered until the network changes (AI turns ask about the same routes repeatedly).
    cache = ops.__dict__.setdefault('_planned_estimate_cache', {})
    key = (tuple((round(float(p[0]), 3), round(float(p[1]), 3)) for p in route_points), int(current_year),
           speed_mph, stop_spacing, vehicles, fare, tuple(sorted(exclude_lines or ())),
           tuple(tuple(p) for p in stops) if stops else None, seats, quality, pace)
    if key in cache:
        return cache[key]
    import ai_clock
    started = ai_clock.now()
    # (the same line at another fare or with another fleet: only the choices are worked out again)
    setting = key[:4] + key[6:8] + (quality, pace)
    kept = cache.setdefault('prepared', {})
    if setting not in kept:
        while len(kept) >= PREPARED_ROUTES_KEPT:
            kept.pop(next(iter(kept)))
        kept[setting] = _prepare_planned_route(
            ops, route_points, current_year, speed_mph=speed_mph, stop_spacing=stop_spacing,
            exclude_lines=exclude_lines, stops=stops, cache=cache, quality=quality, shared=True, pace=pace)
    prepared = kept[setting]
    value = (_planned_route_riders(ops, prepared, current_year, fare, vehicles, seats, choices=_PlannedChoices)
             if prepared is not None else 0.0)
    ai_clock.count(started, ESTIMATE_CLOCK_SECONDS
                   + (prepared[0].n ** 2 * ESTIMATE_CLOCK_SECONDS_PER_PAIR if prepared is not None else 0.0))
    if len(cache) > 5000:
        cache.clear()
    cache[key] = value
    return value


# What an estimate counts for on the AI turn clock (ai_clock), and for each pair of places in it.
ESTIMATE_CLOCK_SECONDS = 0.015
ESTIMATE_CLOCK_SECONDS_PER_PAIR = 3.5e-6

# Routes whose preparation is kept (an extension is compared with the line as it is, at several fares).
PREPARED_ROUTES_KEPT = 4


class _Ways:
    """What going without a line (walking, driving, a taxi) costs between places, for every spot pair of
    ESTIMATE_SPOT_PAIRS, as scores (time and fare)."""

    def __init__(self, ops, coords, year: int, region=None, scale=None, router=None):
        """``router``: takes the terms of cars and taxis from it."""
        if router is None:
            router = _Router.__new__(_Router)
            _setup_cars(router, ops.game, year, coords)
            router.taxi = taxi_terms(year)
        self.car, self.slow, self.cab, self.region = router.car, router.car_slow, router.taxi, region
        self.taxi = None if self.cab is None else 1 + (self.car is not None)      # (its number among the ways)
        self.drive, self.owners = None if self.car is None else 1, router.car_owners     # (driving's; who can)
        wide = 1.0 if scale is None else scale[:, None]
        self.start = np.stack([coords + wide * _CELL_SPOTS[o] for o, _d in ESTIMATE_SPOT_PAIRS])
        self.end = np.stack([coords + wide * _CELL_SPOTS[d] for _o, d in ESTIMATE_SPOT_PAIRS])

    def _costs(self, start, end, origins, dests) -> list:
        """The ways between places (their numbers, shaped to be paired, and their spots)."""
        dist = np.hypot(start[..., 0] - end[..., 0], start[..., 1] - end[..., 1]).astype(np.float32)
        out = [dist * np.float32(TIME_WEIGHT * WALK_HOURS_PER_MILE)]
        for terms in (self.car, self.cab):       # (both held up in traffic)
            if terms is None:
                continue
            felt = np.float32(terms[0])
            if self.slow is not None:
                felt = (self.slow[origins] + self.slow[dests]) * np.float32(0.5) * felt
            out.append(dist * (felt + np.float32(terms[1])) + np.float32(terms[2]))
        if self.region is not None:      # (as land_regions.apart: no way between landmasses not joined)
            a, b = self.region[origins], self.region[dests]
            cut = np.broadcast_to((a != b) & (a >= 0) & (b >= 0), dist.shape)
            if cut.any():
                for way in out:
                    way[cut] = np.inf
        return out

    def between(self, rows, cols) -> list:
        """Each way: spot pairs x ``rows`` x ``cols``."""
        return self._costs(self.start[:, rows, None], self.end[:, None, cols], rows[:, None], cols[None, :])

    def at(self, spot, origin, dest) -> np.ndarray:
        """Ways x pairs."""
        return np.stack(self._costs(self.start[spot, origin], self.end[spot, dest], origin, dest))


def _worth_a_thought(ways: list, drive=None):
    """The score from which nobody takes a route, so much worse is it than going without a line or a car
    (``drive``: driving's number among the ways; None: everybody considers every route)."""
    ways = [way for k, way in enumerate(ways) if k != drive]
    from game_presets import RIDERSHIP_ROUTE_SPLIT_RANGE
    split = float(RIDERSHIP_ROUTE_SPLIT_RANGE)
    return np.minimum.reduce(ways) * np.float32((1.0 + split) * 1.00001) if split > 0 else None


def _best_routes(found):
    """Every pair's ROUTE_CHOICES best of the routes ``found`` (of equals the lowest number):
    (pairs, scores, routes), the last two ROUTE_CHOICES x pairs (inf, -1: no more)."""
    found = [f for f in found if f[0].size]
    if not found:
        return (np.zeros(0, dtype=np.int64), np.zeros((ROUTE_CHOICES, 0), dtype=np.float32),
                np.zeros((ROUTE_CHOICES, 0), dtype=np.int64))
    pair, score, route = (np.concatenate(part) for part in zip(*found))
    low = int(route.max()).bit_length()
    high = low + 31
    if int(pair.max()).bit_length() + high < 64:
        # (all three in one whole number, which sorts much faster: a positive float's bits sort as it does)
        packed = np.sort((pair << high) | (score.view(np.int32).astype(np.int64) << low) | route)
        pair, route = packed >> high, packed & ((1 << low) - 1)
        score = ((packed >> low) & 0x7FFFFFFF).astype(np.int32).view(np.float32)
    else:
        order = np.lexsort((route, score, pair))
        pair, score, route = pair[order], score[order], route[order]
    first = np.flatnonzero(np.concatenate(([True], pair[1:] != pair[:-1])))
    column = np.repeat(np.arange(first.size), np.diff(np.append(first, pair.size)))
    rank = np.arange(pair.size) - first[column]
    kept = rank < ROUTE_CHOICES
    best_s = np.full((ROUTE_CHOICES, first.size), np.inf, dtype=np.float32)
    best_r = np.full((ROUTE_CHOICES, first.size), -1, dtype=np.int64)
    best_s[rank[kept], column[kept]] = score[kept]
    best_r[rank[kept], column[kept]] = route[kept]
    return pair[first], best_s, best_r

def _route_shares(others, best_s, best_r, waits, taxi=None, uses_planned=None, drive=None, owners=0.0) -> dict:
    """{period: (share of each pair's riders on the planned line, share who would be if no taxi came,
    share taking taxis)} for pairs with these ``others`` (ways without a line: ways x pairs) and best
    routes. ``waits``: period -> route_waits. ``taxi``: which of the others is the taxi (None: not asked)."""
    from game_presets import RIDERSHIP_ROUTE_SPLIT_RANGE
    split = float(RIDERSHIP_ROUTE_SPLIT_RANGE)
    extra, planned = len(others), uses_planned is not None
    one = np.float32(1.0)
    out = {p: tuple(np.zeros(best_s.shape[1], dtype=np.float32) for _ in range(3)) for p in waits}
    choices = np.count_nonzero(best_r >= 0, axis=0)
    # (pairs with as many routes to choose from together: most have one)
    for count in range(1, ROUTE_CHOICES + 1):
        at = np.flatnonzero(choices == count)
        if not at.size:
            continue
        routes = best_r[:count].take(at, axis=1)
        fixed = np.concatenate([others.take(at, axis=1), best_s[:count].take(at, axis=1)], axis=0)
        on_planned = uses_planned.take(routes) if planned else None
        used = np.flatnonzero(np.bincount(routes.reshape(-1), minlength=1))
        # (the same service in two periods: worked out once; the others side by side)
        services = {}
        for p in waits:
            table = waits[p] * np.float32(TIME_WEIGHT)
            services.setdefault(table[:, used].tobytes(), (table, []))[1].append(p)

        def shares_with(table):
            use, moved, cabs = (np.zeros(at.size, dtype=np.float32) for _ in range(3))
            for part, wait, drives in _choosers(table, drive, owners):
                options = fixed.copy()
                if drive is not None and not drives:
                    options[drive] = np.inf
                options[extra:] += wait.take(routes)
                if split > 0:      # _split_shares, in place
                    best = options.min(axis=0)
                    np.maximum(best, np.float32(1e-6), out=best)
                    best *= np.float32(split)
                    with np.errstate(invalid='ignore'):
                        options /= best
                    np.subtract(np.float32(1.0 + 1.0 / split), options, out=options)
                    np.fmax(options, np.float32(0.0), out=options)     # (out of reach: nothing)
                    np.minimum(options, one, out=options)
                    options *= options
                    total = options.sum(axis=0)
                    options /= np.maximum(total, np.float32(1e-12), out=total)
                else:
                    options = _split_shares(options)
                if planned:
                    mine = options[extra] * on_planned[0]
                    for k in range(1, count):
                        mine += options[extra + k] * on_planned[k]
                    mine *= part
                    use += mine
                if taxi is not None:
                    ride_taxi = options[taxi]
                    cabs += ride_taxi * part
                    if planned:
                        left = one - ride_taxi
                        ride_taxi /= np.maximum(left, np.float32(1e-6))
                        ride_taxi[left <= np.float32(0.001)] = 0.0
                        mine *= ride_taxi
                        moved += mine
            return use, moved, cabs
        tables = [table for table, _periods in services.values()]
        parts = (_side_by_side(shares_with, [(table,) for table in tables]) if at.size >= SIDE_BY_SIDE_PAIRS
                 else [shares_with(table) for table in tables])
        for (_table, periods), part in zip(services.values(), parts):
            for p in periods:
                for whole, x in zip(out[p], part):
                    whole[at] = x
    return out

class _Network:
    """The running lines as every estimate needs them, worked out once for all inhabited places until
    the network changes: who can walk to each line, every pair of places with a line worth taking,
    its best routes and who takes them (``choices``). A planned route takes the pairs of its own
    places out of them."""

    # Networks with more times between places than this are looked at around each planned route only.
    MAX_TIMES = 150_000_000

    def __init__(self, ops, places, region, running):
        self.lines, self.transfers = _prepare_lines(ops, places, region=region, spot_pairs=ESTIMATE_SPOT_PAIRS,
                                                    running=running)
        self.routes = [(i,) for i in range(len(self.lines))] + [t[:2] for t in self.transfers]
        self.total, self.places, self.region = len(places), places, region
        served = np.unique(np.concatenate([data.idx for data in self.lines])) if self.lines else np.zeros(0, dtype=np.int64)
        self.served = served                         # (places near a line; the pairs number these)
        self.number = np.full(len(places), -1, dtype=np.int64)
        self.number[served] = np.arange(served.size)
        self.small = sum(self.lines[r[0]].idx.size * self.lines[r[-1]].idx.size for r in self.routes) * len(
            ESTIMATE_SPOT_PAIRS) <= self.MAX_TIMES
        self._years: dict = {}
        self._waits: dict = {}
        # Station position -> [(line number, its first station there)].
        self.at: dict = {}
        for number, data in enumerate(self.lines):
            seen = set()
            for k, station in enumerate(data.line.get_stations() or []):
                pos = (round(float(station.get_x()), 6), round(float(station.get_y()), 6))
                if pos not in seen:
                    seen.add(pos)
                    self.at.setdefault(pos, []).append((number, k))

    def waits(self, period) -> np.ndarray:
        """_Router.route_waits of every route, without its last column."""
        if period not in self._waits:
            router = _Router.__new__(_Router)
            router.lines, router.route_lines = self.lines, self.routes
            self._waits[period] = router.route_waits(period)[:, :-1]
        return self._waits[period]

    def part(self, number: int, local: np.ndarray) -> _LineData:
        """Line ``number`` for some places only (``local``: every place's number there, or -1)."""
        data = self.lines[number]
        idx = local[data.idx]
        mine = np.flatnonzero(idx >= 0)
        out = _LineData()
        out.line, out.name, out.fare_score, out.tph = data.line, data.name, data.fare_score, data.tph
        out.idx = idx[mine]
        out.walk, out.board, out.alight = data.walk[mine], data.board[mine], data.alight[mine]
        out.used_stops = data.used_stops
        return out

    def entries(self, ops, year: int) -> dict:
        """Every pair of places and every route worth thinking of between them in ``year``: 'pair' (spot
        pair x served x served), 'score', 'route'; and the ways without a line ('ways')."""
        known = self._years.get(int(year))
        if known is None:
            ways = _Ways(ops, self.places[self.served], int(year), None if self.region is None else self.region[self.served])
            n = self.served.size

            def worth(k, members):
                first, second = self.lines[members[0]], self.lines[members[-1]]
                hours, rows, cols = _route_hours(first, second, self.transfers[k - len(self.lines)][2:]
                                                 if len(members) == 2 else None)
                if hours is None:
                    return None
                rows, cols = self.number[rows], self.number[cols]
                hours *= np.float32(TIME_WEIGHT)
                hours += np.float32(sum(self.lines[i].fare_score for i in members))
                limit = _worth_a_thought(ways.between(rows, cols), ways.drive)
                s, i, j = np.nonzero(np.isfinite(hours) if limit is None else hours < limit)
                return s * (n * n) + rows[i] * n + cols[j], hours[s, i, j], np.full(s.size, k, dtype=np.int64)
            parts = [part for part in _side_by_side(worth, list(enumerate(self.routes))) if part is not None]
            known = self._years[int(year)] = {'ways': ways, 'all': None, 'found': tuple(
                np.concatenate(part) for part in zip(*parts)) if parts else (
                np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.int64))}
        return known

    def choices(self, ops, year: int, local, excluded, n: int, periods) -> tuple:
        """(pairs, best scores, best routes, {period: share taking taxis}) for the ``n`` places with a
        number in ``local`` (every place's, or -1), without the lines ``excluded``; pairs and
        routes numbered as in _PlannedChoices."""
        known = self.entries(ops, year)
        ways, count, m = known['ways'], len(self.lines), self.served.size
        waits = {p: self.waits(p) for p in periods}
        of = local[self.served]

        def split(pair):
            rest, dest = np.divmod(pair, m)
            return (*np.divmod(rest, m), dest)

        def by_origin(places):
            """(the pairs in the order of their origins, where each origin's start)"""
            return np.argsort(places[1], kind='stable'), np.concatenate(([0], np.cumsum(np.bincount(places[1], minlength=m))))

        def mine(spot, origin, dest, order):
            """(which of the pairs join two of the places, their numbers there)"""
            order, starts = order
            here = np.flatnonzero(of >= 0)
            at = np.sort(np.concatenate([order[starts[i]:starts[i + 1]] for i in here.tolist()] or [order[:0]]))
            a = of.take(origin.take(at))
            b = of.take(dest.take(at))
            both = np.flatnonzero(b >= 0)
            at = at.take(both)
            return at, spot.take(at) * (n * n) + a.take(both) * n + b.take(both)

        def shares(places, best_s, best_r):
            if ways.taxi is None:
                return {}
            return {p: x[2] for p, x in _route_shares(ways.at(*places), best_s, best_r, waits, ways.taxi,
                                                       drive=ways.drive, owners=ways.owners).items()}
        if excluded:
            pair, score, route = known['found']
            if 'places' not in known:
                places = split(pair)
                known['places'] = (*places, by_origin(places))
            keep = np.array([not any(self.lines[i].name in excluded for i in members) for members in self.routes] or [False])
            at, pairs = mine(*known['places'])
            left = keep.take(route.take(at))
            at, pairs = at[left], pairs[left]
            back = np.flatnonzero(of >= 0)       # (this estimate's place -> the network's)
            home = np.zeros(n, dtype=np.int64)
            home[of[back]] = back
            pairs, best_s, best_r = _best_routes([(pairs, score.take(at), route.take(at))])
            taxi = shares((pairs // (n * n), home.take(pairs // n % n), home.take(pairs % n)), best_s, best_r)
        else:
            if known['all'] is None:
                pair, best_s, best_r = _best_routes([known['found']])
                places = split(pair)
                known['all'] = (*places, by_origin(places)), best_s, best_r, shares(places, best_s, best_r)
            places, best_s, best_r, taxi = known['all']
            at, pairs = mine(*places)
            best_s, best_r = best_s.take(at, axis=1), best_r.take(at, axis=1)
            taxi = {p: x.take(at) for p, x in taxi.items()}
        return pairs, best_s, np.where(best_r >= count, best_r + 1, best_r), taxi


def _network(ops, cache, year) -> _Network:
    """The running lines with the landmasses of ``year`` (kept in ``cache``, with 'places', the regions
    and 'running' already there)."""
    known = cache.setdefault('networks', [])
    region = cache[('regions', int(year))][0]
    for net_region, net in known:
        if net_region is region or (net_region is not None and region is not None and np.array_equal(net_region, region)):
            return net
    net = _Network(ops, cache['places'][0], region, cache['running'])
    known.append((region, net))
    return net


def _route_hours(first, second, stops=None):
    """(hours on ``first``, then ``second`` when it is another line met at ``stops`` (their station
    numbers on each), for every spot pair x origin x destination, those origins, those destinations),
    without fares and waits; three times None when nobody can take it."""
    origins, dests = [o for o, _d in ESTIMATE_SPOT_PAIRS], [d for _o, d in ESTIMATE_SPOT_PAIRS]
    if stops is None:
        on, off, extra, to_dest = first.used_stops, first.used_stops, 0.0, first.walk
    else:
        (on, off), extra, to_dest = stops, TRANSFER_PENALTY_HOURS, second.alight
    if not len(on):
        return None, None, None
    there = np.stack([first.board[:, o][:, on] for o in origins])          # spot pairs x origins x stops
    rest = np.stack([to_dest[:, d][:, off] for d in dests])
    rows, cols = np.isfinite(there).any(axis=(0, 2)), np.isfinite(rest).any(axis=(0, 2))
    there, rest = there[:, rows], rest[:, cols]
    rows, cols = first.idx[rows], second.idx[cols]
    if not rows.size or not cols.size:
        return None, None, None
    if there.shape[1] * rest.size <= 20_000:
        hours = (there[:, :, None, :] + rest[:, None, :, :]).min(axis=3)
    else:       # (a stop at a time: much faster than the smallest of short rows)
        hours = np.full((len(origins), rows.size, cols.size), np.inf, dtype=np.float32)
        there, rest = np.moveaxis(there, 2, 0).copy(), np.moveaxis(rest, 2, 0).copy()
        near, far = np.isfinite(there).any(axis=2), np.isfinite(rest).any(axis=2)     # (stop x spot pair)
        way = np.empty(hours.shape[1:], dtype=np.float32)
        for t, spot in zip(*np.nonzero(near & far)):
            np.add(there[t, spot][:, None], rest[t, spot], out=way)
            np.minimum(hours[spot], way, out=hours[spot])
    return hours + np.float32(extra), rows, cols


class _PlannedChoices:
    """What _Router.block gives a planned line's estimate, for all ESTIMATE_SPOT_PAIRS in one go and for
    the pairs of places the planned line can serve only. Everything that does not depend on the
    planned line's fare or fleet (the other lines' best routes for every pair, everyone's choices
    without the planned line) is worked out once and kept with the router; ``judge`` then takes a
    fare and a fleet. A "pair" is spot pair x n x n + origin x n + destination."""

    def __init__(self, router, uses_planned, trips, periods, room):
        n, spots = router.n, ESTIMATE_SPOT_PAIRS
        self.router, self.periods, self.uses_planned = router, periods, uses_planned
        self.planned_routes = np.flatnonzero(uses_planned[:-1])
        self.trips = np.tile(trips.reshape(-1), len(spots))
        self.all_trips = float(trips.sum())
        self._to_crowd = None
        self.spot = np.repeat(np.arange(len(spots)), n * n)
        ways = _Ways(None, router.coords, 0, router.region, router.spot_scale, router)
        self.taxi, self.drive, self.owners = ways.taxi, ways.drive, ways.owners
        others = ways.between(np.arange(n), np.arange(n))
        self.limit = _worth_a_thought(others, ways.drive)
        self.others = np.stack([o.reshape(-1) for o in others])
        number = len(router.lines) - 1
        network = getattr(router, 'network', None)
        # Everyone's taxis with no line at all. (Lines only ever take riders from taxis: when there are
        # cabs for everyone even so, nobody is turned away.)
        self.taxi_share, self.taxi_total, self.taxis_limited = {}, {}, False
        if self.taxi is not None:
            alone = _split_by_owners(self.others, self.drive, self.owners)[self.taxi].astype(np.float32)
            most = (self.trips * alone).reshape(len(spots), -1).sum(axis=1)
            self.taxis_limited = bool((most * (1.0 + 1e-6) > room * self.all_trips).any())
        # Each pair's best routes without the planned line; the planned line's own (without fares).
        found, self.planned = [], {}
        for r, members in enumerate(router.route_lines):
            if network is not None and number not in members:
                continue
            hours, rows, cols = self._hours(r, members)
            if hours is None:
                continue
            if number in members:
                self.planned[r] = self._possible(r, hours * np.float32(TIME_WEIGHT), rows, cols)
            else:
                found.append(self._useful(r, hours * np.float32(TIME_WEIGHT), rows, cols))
        if network is not None:
            net, ops, year, local, excluded = network
            self.pairs, self.best_s, self.best_r, taxis = net.choices(ops, year, local, excluded, n, periods)
            # (the waits of the running lines, the planned one, transfers, the planned line's, none)
            count = len(net.lines)
            self.waits = {}
            for p in periods:
                known = net.waits(p)
                table = np.zeros((len(known), len(router.route_lines) + 1), dtype=np.float32)
                table[:, :count], table[:, count + 1:known.shape[1] + 1] = known[:, :count], known[:, count:]
                self.waits[p] = table
        else:
            self.pairs, self.best_s, self.best_r = _best_routes(found)
            self.waits = {p: router.route_waits(p).copy() for p in periods}
            taxis = {} if not self.taxis_limited else {p: x[2] for p, x in _route_shares(
                self.others.take(self.pairs, axis=1), self.best_s, self.best_r, self.waits, self.taxi,
                drive=self.drive, owners=self.owners).items()}
        self.place = np.full(len(spots) * n * n, -1, dtype=np.int64)      # pair -> its column in best_s, best_r
        self.place[self.pairs] = np.arange(self.pairs.size)
        if self.taxis_limited:       # everyone's taxis without the planned line
            for p, taxi in taxis.items():
                share = alone.copy()
                share[self.pairs] = taxi
                self.taxi_share[p] = share
                self.taxi_total[p] = (self.trips * share).reshape(len(spots), -1).sum(axis=1)

    def _hours(self, r, members):
        """_route_hours of route ``r`` between this estimate's places."""
        router = self.router
        stops = router.transfers[r - len(router.lines)][2:] if len(members) == 2 else None
        return _route_hours(router.lines[members[0]], router.lines[members[-1]], stops)

    def _possible(self, r, scores, rows, cols):
        """(pairs, scores without fares, scores from which nobody takes it) of the pairs that would
        think of taking planned route ``r`` if the planned line were free."""
        n = self.router.n
        free = scores + np.float32(self._fares(r, 0.0))
        limit = None if self.limit is None else self.limit[:, rows[:, None], cols[None, :]]
        at = np.flatnonzero(np.isfinite(free) if limit is None else free < limit)
        s, i, j = np.unravel_index(at, scores.shape)
        return s * (n * n) + rows[i] * n + cols[j], scores.ravel()[at], None if limit is None else limit.ravel()[at]

    def _fares(self, r, planned=None) -> float:
        """The fares of route ``r`` (``planned``: with this one for the planned line)."""
        lines, number = self.router.lines, len(self.router.lines) - 1
        return sum(planned if planned is not None and i == number else lines[i].fare_score for i in self.router.route_lines[r])

    def _wanted(self, r, pairs, scores, limit):
        """_useful of planned route ``r`` at the fare the planned line has now (from _possible)."""
        scores = scores + np.float32(self._fares(r))
        good = np.flatnonzero(np.isfinite(scores) if limit is None else scores < limit)
        return pairs[good], scores[good], np.full(good.size, r, dtype=np.int64)

    def _useful(self, r, scores, rows, cols):
        """(pairs, scores, route) of the pairs that would think of taking route ``r``."""
        n = self.router.n
        scores = scores + np.float32(sum(self.router.lines[i].fare_score for i in self.router.route_lines[r]))
        if self.limit is None:
            good = np.isfinite(scores)
        else:
            good = scores < self.limit[:, rows[:, None], cols[None, :]]
        s, i, j = np.nonzero(good)
        return s * (n * n) + rows[i] * n + cols[j], scores[s, i, j], np.full(s.size, r, dtype=np.int64)

    def to_crowd(self, crowds) -> np.ndarray:
        """Which pairs go to a special location."""
        if self._to_crowd is None:
            there = np.zeros(self.router.n, dtype=bool)
            for _days, at, _people in crowds:
                there[at] = True
            self._to_crowd = np.tile(there, self.trips.size // self.router.n)
        return self._to_crowd

    def judge(self):
        """The planned line at the fare and trains/hour it has now: (pairs it can serve,
        {period: (use, moved, taxi trips wanted by everyone, per spot pair)})."""
        found = [self._wanted(r, *route) for r, route in self.planned.items()]
        found = [f for f in found if f[0].size]
        if not found:
            return np.zeros(0, dtype=np.int64), {}
        if len(found) == 1:
            pairs, score, route = found[0]
            alone = self.place.take(pairs) < 0
            only, found = (pairs[alone], score[alone], route[alone]), [tuple(x[~alone] for x in found[0])]
            pairs = found[0][0]
        else:
            served = np.zeros(self.place.size, dtype=bool)
            for f in found:
                served[f[0]] = True
            pairs, only = np.flatnonzero(served), None
        at = self.place.take(pairs)
        at = at[at >= 0]
        if only is not None and pairs.size and (np.diff(pairs) > 0).all():
            # (one more route for each of these pairs: put in its place among the best ones)
            old_s, old_r, new_s, new_r = self.best_s.take(at, axis=1), self.best_r.take(at, axis=1), found[0][1], found[0][2]
            better = ((old_s < new_s) | ((old_s == new_s) & (old_r < new_r))).sum(axis=0)
            best_s, best_r = old_s.copy(), old_r.copy()
            for k in range(ROUTE_CHOICES):
                here, moved = np.flatnonzero(better == k), np.flatnonzero(better < k)
                best_s[k, here], best_r[k, here] = new_s[here], new_r[here]
                if k:
                    best_s[k, moved], best_r[k, moved] = old_s[k - 1, moved], old_r[k - 1, moved]
        else:
            rank, column = np.nonzero(self.best_r.take(at, axis=1) >= 0)
            had = at[column]
            others = (self.pairs[had], self.best_s[rank, had], self.best_r[rank, had])
            pairs, best_s, best_r = _best_routes([others] + found)
        if only is not None and only[0].size:      # (pairs with no other line to take)
            more_s = np.full((ROUTE_CHOICES, only[0].size), np.inf, dtype=np.float32)
            more_r = np.full((ROUTE_CHOICES, only[0].size), -1, dtype=np.int64)
            more_s[0], more_r[0] = only[1], only[2]
            pairs = np.concatenate([pairs, only[0]])
            best_s, best_r = np.concatenate([best_s, more_s], axis=1), np.concatenate([best_r, more_r], axis=1)
        for p in self.periods:
            self.waits[p][:, self.planned_routes] = np.stack(
                [self._wait(self.router, r, p) for r in self.planned_routes], axis=1)
        out = {}
        spot = self.spot.take(pairs)
        trips = self.trips.take(pairs)
        for p, (use, moved, taxi) in _route_shares(self.others.take(pairs, axis=1), best_s, best_r, self.waits,
                                                      self.taxi if self.taxis_limited else None, self.uses_planned,
                                                      self.drive, self.owners).items():
            wanted = None
            if self.taxis_limited:
                change = np.bincount(spot, weights=trips * (taxi - self.taxi_share[p].take(pairs)),
                                     minlength=len(ESTIMATE_SPOT_PAIRS))
                wanted = self.taxi_total[p] + change
            out[p] = (use, moved, wanted)
        return pairs, out

    @staticmethod
    def _wait(router, route, period):
        from game_presets import RIDERSHIP_WAIT_TIME_WEIGHT
        members = router.route_lines[route]
        col = wait_samples_hours((getattr(router.lines[members[0]], 'tph', None) or {}).get(period, 0))
        for other in members[1:]:
            col = col + float(np.mean(wait_samples_hours((getattr(router.lines[other], 'tph', None) or {}).get(period, 0))))
        return col * float(RIDERSHIP_WAIT_TIME_WEIGHT)


# A planned-line estimate covering more places than this merges nearby ones into small blocks
# (people weighted): the work grows with the square of the number of places.
ESTIMATE_MAX_POINTS = 200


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


def planned_stops(route_points: list, stop_spacing: float, miles_per_grid_unit: float) -> list:
    """Where a planned line is taken to stop: every ``stop_spacing`` grid units (None: about a mile)."""
    return _planned_stops(route_points, float(stop_spacing) if stop_spacing else max(0.5, 1.0 / max(1e-6, miles_per_grid_unit)))


def _prepare_planned_route(ops, route_points, current_year, *, speed_mph, stop_spacing,
                           exclude_lines, stops, cache, quality=None, shared=False, pace=STEADY_PACE):
    """All of a planned line's estimate that does not depend on its fare or fleet, for
    _planned_route_riders: (router, the planned line, which routes use it, people of each place,
    all people, its length in miles, hours of a vehicle's round trip), or None when nobody can use it.
    ``shared``: for _PlannedChoices, which takes the running lines from the _Network in ``cache``."""
    from game_presets import (SCHEDULE_PERIODS, TERMINAL_TURNAROUND_MINUTES, running_hours,
                              running_speed)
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
    along = None
    if stops:
        stops, along = _stops_along(ops, route_points, stops)
    else:
        stops = planned_stops(route_points, stop_spacing, mpg)
    sxy = np.array(stops, dtype=np.float64)
    # Places near the planned stops, and near the stations of lines it meets (riders can change
    # to them at a shared stop).
    stop_keys = {(round(float(x), 6), round(float(y), 6)) for x, y in sxy}
    reach = [sxy]
    if 'meeting' not in cache:       # (station position -> names of the lines there; every line's stations)
        cache['meeting'], cache['stations'] = {}, {}
        for line in (game_map.get_lines_by_name() or {}).values():
            line_xy = [(float(st.get_x()), float(st.get_y())) for st in (line.get_stations() or [])]
            if line_xy:
                cache['stations'][line.name] = np.array(line_xy, dtype=np.float64)
            for x, y in line_xy:
                cache['meeting'].setdefault((round(x, 6), round(y, 6)), set()).add(line.name)
    met = {name for pos in stop_keys for name in cache['meeting'].get(pos, ())} - set(exclude_lines or ())
    reach.extend(xy for name, xy in cache['stations'].items() if name in met)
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
    known = cache.get(('regions', int(current_year)))      # (every place's landmass)
    if known is None:
        known = cache[('regions', int(current_year))] = (_regions(ops, all_xy, current_year),)
    regions = known[0][idx] if known[0] is not None else None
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
    miles = np.abs(arc[:, None] - arc[None, :]) * mpg
    ride = (running_hours(miles, np.abs(order[:, None] - order[None, :]), speed_mph, pace)
            + np.abs(order[:, None] - order[None, :]) * pace[2])
    np.fill_diagonal(ride, np.inf)
    # (riders weigh the ride by a new line's quality, as for running lines)
    from game_presets import PLANNED_LINE_QUALITY, quality_ride_time_factor
    felt_ride = (ride * quality_ride_time_factor(PLANNED_LINE_QUALITY if quality is None else quality)
                 + miles * DISTANCE_HOURS_PER_MILE)

    router = _Router.__new__(_Router)
    router.coords = coords
    router.n = len(coords)
    router.planned_speed = running_speed(float(arc[-1] * mpg), k - 1, speed_mph, pace)
    _setup_cars(router, ops.game, int(current_year), coords)
    router.dest_weight = None
    router.taxi = taxi_terms(int(current_year))
    router.region = regions
    router.spot_scale = scale
    if 'running' not in cache:
        cache['running'] = _running_lines(ops)
    # (places as they are: their part of the whole network's matrices)
    router.network = None
    net = _network(ops, cache, current_year) if shared and scale is None else None
    if net is not None and net.small:
        local = np.full(net.total, -1, dtype=np.int64)
        local[idx] = np.arange(idx.size)
        router.network = (net, ops, int(current_year), local, set(exclude_lines or ()))
        lines, transfers = list(net.lines), list(net.transfers)
    else:
        lines, transfers = _prepare_lines(ops, coords, exclude_names=set(exclude_lines or ()), region=regions,
                                          spot_scale=scale, spot_pairs=ESTIMATE_SPOT_PAIRS, running=cache['running'])
    planned = _planned_line_data(coords, sxy, felt_ride, 0.0, ops=ops, region=regions, year=current_year, spot_scale=scale)
    if planned is None:
        return None
    planned_number = len(lines)
    one_way = running_hours(float(arc[-1] * mpg), k - 1, speed_mph, pace) + k * pace[2]
    round_trip = max(1e-6, 2 * one_way + TERMINAL_TURNAROUND_MINUTES / 60.0)
    router.lines = lines + [planned]
    # Riders can change between the planned line and a line with a station where it stops.
    stop_at = {}
    for t, (x, y) in enumerate(sxy):
        stop_at.setdefault((round(float(x), 6), round(float(y), 6)), t)
    if router.network is not None:
        net, _ops, _year, local, excluded = router.network
        meet = {}
        for pos, t in stop_at.items():
            for number, k in net.at.get(pos, ()):
                if net.lines[number].name not in excluded:
                    meet.setdefault(number, []).append((k, t))
        for number, pairs in sorted(meet.items()):
            data = net.part(number, local)
            if data.idx.size:
                router.lines[number] = data
                theirs, mine = [k for k, _t in sorted(pairs)], [t for _k, t in sorted(pairs)]
                transfers = transfers + [(planned_number, number, mine, theirs), (number, planned_number, theirs, mine)]
    for number, data in enumerate(lines) if router.network is None else ():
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


def _planned_route_riders(ops, prepared, current_year, fare, vehicles=1, seats=None, choices=None) -> float:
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
    planned.fare_score = float(fare if fare is not None else _year_fare(ops, current_year, miles, router.planned_speed)) * _COST_FACTOR
    # Riders on the planned line: trips between the places near it, split by the share rule.
    period_trips = game_presets.annual_trips_by_period(
        total_population * trip_making_share(int(current_year)) * game_presets.early_rides_multiplier(int(current_year)),
        int(current_year))
    total_trips = 1.0   # route shares per trip; scaled by each period's trips below
    riders = dict.fromkeys(SCHEDULE_PERIODS, 0.0)
    pi = pops / total_population
    judge = router.__dict__.get('_planned_choices') if choices is not None else None
    if judge is None:
        trips = total_trips * pi[:, None] * pi[None, :]
        np.fill_diagonal(trips, 0.0)
    # The trips of the people at special locations, there and home, each period of the year; an
    # event's at most what the fleet can carry on its evenings.
    special = [(days, at, pi[:, None] * people[None, :] if choices is None else None, game_presets.special_trips_by_period(int(current_year), days))
               for days, at, people in crowds]
    event_riders = [0.0] * len(special)
    # (taxis are limited as in the real ridership: riders who find no cab take their other options)
    room = game_presets.taxi_max_trip_share(int(current_year))
    if choices is not None:
        # (only the pairs the planned line can serve: the same numbers as below, much faster)
        if judge is None:
            judge = router._planned_choices = choices(router, uses_planned, trips, SCHEDULE_PERIODS, room)
        pairs, shares = judge.judge()
        if pairs.size:
            spot = judge.spot.take(pairs)
            near = judge.trips.take(pairs)
            all_trips = judge.all_trips
            # (the trips to special locations: a row per crowd)
            crowd = np.zeros((len(special), router.n))
            for k, (_days, at, people) in enumerate(crowds):
                crowd[k, at] = people
            visiting = np.flatnonzero(judge.to_crowd(crowds).take(pairs)) if crowds else np.zeros(0, dtype=np.int64)
            there = pairs[visiting] % (router.n * router.n)
            coming = pi[there // router.n] * crowd[:, there % router.n]
            for p in SCHEDULE_PERIODS:
                use, moved, wanted = shares[p]
                riding = use
                if wanted is not None:
                    available = np.where(wanted > 0, np.minimum(1.0, room * all_trips / np.maximum(wanted, 1e-300)), 1.0)
                    riding = use + (1.0 - available).take(spot) * moved
                riding = np.asarray(riding, dtype=np.float64)
                riders[p] += float(period_trips[p]) * float(np.einsum('i,i->', near, riding)) / len(ESTIMATE_SPOT_PAIRS)
                for k, (days, _at, _coming, by_period) in enumerate(special):
                    if by_period[p] <= 0:
                        continue
                    visits = float(np.einsum('i,i->', coming[k], riding[visiting])) * by_period[p] / len(ESTIMATE_SPOT_PAIRS)
                    if days:
                        event_riders[k] += visits
                    else:
                        riders[p] += visits
    for sp in ESTIMATE_SPOT_PAIRS if choices is None else ():
        blocks = router.__dict__.get('_blocks')     # (asked for by estimate_duplicate_line_riders)
        block = blocks.get(sp) if blocks is not None else None
        if block is None:
            block = router.block(0, router.n, frozenset(), sp, periods=SCHEDULE_PERIODS, with_taxi=True)
            if blocks is not None:
                blocks[sp] = block
        routes, shares, taxi = block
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
                                      exclude_lines=(), stops=stops, cache={}, pace=line.running_pace())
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
    router._blocks = {}     # (everyone's choices are the same for the company's riders and the duplicate's)
    after = _planned_route_riders(ops, (router, planned, own(router), *rest), current_year, fare, vehicles) / 0.5
    before = _planned_route_riders(ops, (alone, planned, own(alone), *rest), current_year, fare, vehicles) / 0.5
    take = min(1.0, max(0.0, 0.5 + (float(quality) - 1.0) * 0.15))
    riders = _planned_route_riders(ops, prepared, current_year, fare, vehicles) / 0.5 * take
    return riders, max(0.0, before - after)


def _year_fare(ops, year: int, length_miles: float, speed_mph: float = None) -> float:
    """The fare a new line would charge: what riders accept that year (longer and faster lines more)."""
    try:
        return float(ops.planned_line_fare(int(year), length_miles, speed_mph))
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
    walk = dist[some] * WALK_HOURS_PER_MILE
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

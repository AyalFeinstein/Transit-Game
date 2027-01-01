"""Rent a company pays for building on what belongs to others.

Track: a train line built on top of another company's train line, at the same level, pays that
company TRACK_RENT_SHARE of the upkeep of the stretches they share for every train it has on the
line, and no upkeep of its own there (but the wear from its trains' weight). A line without trains pays no rent.
Each stretch is rented from the owner of the oldest train line still there, so nobody pays twice
for it, nor for track laid along their own older line. What was built on what is kept on the line
(``rented_track``) as it is built: a line does not pay for what others build over it later.

Stations: a line that stops at a station of the Public Transit Authority pays no upkeep for it, but
STATION_RENT_SHARE of that upkeep to the Authority.
"""
import math

import numpy as np

STEP_M = 25.0        # track is compared every this many metres
TOLERANCE_M = 6.0    # "on top of": no further apart than this
SHORTEST_M = 60.0    # shorter common stretches are crossings: no rent


def _is_train_line(line) -> bool:
    from line import Bus, Ferry
    return not isinstance(line, (Bus, Ferry))


def _points(route) -> list:
    return [(round(float(p[0]), 6), round(float(p[1]), 6)) for p in route or []]


def track_levels(line) -> list:
    """The level of each segment of a line's track ('' for one still being built, which is on no level)."""
    levels = list(getattr(line, 'elevation_levels', None) or [])
    for i in line.unbuilt_segments():
        levels += ['street'] * (i + 1 - len(levels))
        levels[i] = ''
    return levels


def _edge_at(places: np.ndarray, pts: list, edge_levels, place_levels, tolerance: float) -> np.ndarray:
    """For each of ``places`` the edge of the polyline ``pts`` it lies on at its own level, or -1."""
    out = np.full(len(places), -1, dtype=int)
    if len(pts) < 2 or not len(places):
        return out
    p = np.asarray(pts, dtype=np.float64)
    a, d = p[:-1], np.diff(p, axis=0)
    levels = np.asarray([(edge_levels[i] if edge_levels and i < len(edge_levels) else 'street')
                         for i in range(len(a))])
    lo, hi = places.min(axis=0) - tolerance, places.max(axis=0) + tolerance
    near = np.flatnonzero((np.maximum(p[:-1], p[1:]) >= lo).all(axis=1)
                          & (np.minimum(p[:-1], p[1:]) <= hi).all(axis=1))
    if not near.size:
        return out
    a, d, levels = a[near], d[near], levels[near]
    length2 = np.maximum((d * d).sum(axis=1), 1e-18)
    place_levels = np.asarray(place_levels)
    for at in range(0, len(places), 256):
        rel = places[at:at + 256, None, :] - a[None]
        t = np.clip((rel * d[None]).sum(axis=2) / length2[None], 0.0, 1.0)
        off = rel - t[..., None] * d[None]
        dist = np.hypot(off[..., 0], off[..., 1])
        dist[place_levels[at:at + 256, None] != levels[None]] = np.inf
        best = dist.argmin(axis=1)
        found = dist[np.arange(len(best)), best] <= tolerance
        out[at:at + 256][found] = near[best[found]]
    return out


def _pieces(edges: list, metres_per_unit: float) -> tuple:
    """The track ``edges`` ([(point, point, level)]) cut into pieces of about STEP_M:
    (middles, lengths in map units, levels, True where a piece does not follow on from the last)."""
    middles, lengths, levels, breaks = [], [], [], []
    last = None
    for a, b, level in edges:
        (ax, ay), (bx, by) = _points([a, b])
        length = math.hypot(bx - ax, by - ay)
        if length <= 0:
            continue
        n = max(1, int(math.ceil(length * metres_per_unit / STEP_M)))
        for k in range(n):
            t = (k + 0.5) / n
            middles.append((ax + (bx - ax) * t, ay + (by - ay) * t))
            lengths.append(length / n)
            levels.append(str(level or 'street'))
            breaks.append(k == 0 and last != (ax, ay))
        last = (bx, by)
    return np.asarray(middles, dtype=np.float64).reshape(-1, 2), lengths, levels, breaks


def built_on(game_map, edges: list, metres_per_unit: float, line_name: str = None, shortest_m: float = SHORTEST_M) -> list:
    """The stretches of new track ``edges`` that lie on train lines already there, at the same
    level: [(x, y, length, level, [those lines, oldest first])]. Crossings (shorter than ``shortest_m``) are left out."""
    middles, lengths, levels, breaks = _pieces(edges, metres_per_unit)
    hosts = [[] for _ in lengths]
    if not hosts:
        return []
    tolerance = TOLERANCE_M / max(1e-9, metres_per_unit)
    for name, other in list((game_map.get_lines_by_name() or {}).items()):
        if name == line_name or not _is_train_line(other):
            continue
        on = _edge_at(middles, _points(other.get_route()), track_levels(other), levels, tolerance)
        run = []
        for i in range(len(on) + 1):
            if run and (i == len(on) or on[i] < 0 or breaks[i]):
                if sum(lengths[j] for j in run) * metres_per_unit >= shortest_m:
                    for j in run:
                        hosts[j].append(other)
                run = []
            if i < len(on) and on[i] >= 0:
                run.append(i)
    return [(float(x), float(y), float(n), level, lines)
            for (x, y), n, level, lines in zip(middles, lengths, levels, hosts) if lines]


def own_track_parts(game_map, company, points: list, levels: list, metres_per_unit: float) -> list:
    """For each segment of a planned train line, the part of it (0-1) that lies on track ``company``
    already has there at the same level."""
    edges = list(zip(points, points[1:], levels))
    found = set() if company is None else {
        piece[:2] for piece in built_on(game_map, edges, metres_per_unit, shortest_m=0.0)
        if any(host.get_owner() is company for host in piece[4])}
    parts = []
    for edge in edges:
        middles, lengths, _levels, _breaks = _pieces([edge], metres_per_unit) if found else ((), (), (), ())
        there = sum(n for (x, y), n in zip(middles, lengths) if (float(x), float(y)) in found)
        parts.append(there / sum(lengths) if there else 0.0)
    return parts


def record_built_on(game_map, line, edges: list, metres_per_unit: float) -> None:
    """Remember on a train line which lines the track just built for it lies on."""
    if line is None or not _is_train_line(line):
        return
    found = built_on(game_map, edges, metres_per_unit, line.get_name())
    if found:
        line.rented_track = list(getattr(line, 'rented_track', None) or []) + found
        line.rent_metres_per_unit = float(metres_per_unit)


def _landlord(owner, hosts, lines_by_name):
    """Whom a stretch is rented from: the owner of the oldest line still on it (None: nobody)."""
    for host in hosts:
        if lines_by_name.get(host.get_name()) is host:
            other = host.get_owner()
            return None if other is owner else other
    return None


def _unit_upkeep(game_map, line, year: int) -> float:
    """Yearly upkeep of a unit of the line's track before each edge's own factor
    (Line.track_upkeep_factor), as in calc_line_maintenance_with_off_street_surcharge."""
    from game_presets import (
        LINE_MAINTENANCE_COST_MULTIPLIER, OFF_STREET_MAINTENANCE_COST_BONUS_PER_FRACTION, TRACK_UPKEEP_PER_UNIT)
    from operations import _line_off_street_length_fraction
    off_street = _line_off_street_length_fraction(
        game_map, line, line.get_route(), year, getattr(line, 'elevation_levels', None))
    return (float(TRACK_UPKEEP_PER_UNIT) * float(LINE_MAINTENANCE_COST_MULTIPLIER)
            * (1.0 + float(OFF_STREET_MAINTENANCE_COST_BONUS_PER_FRACTION) * max(0.0, off_street)))


def _shared_edges(game_map, line) -> list:
    """[(landlord, edge of the line's route, length)] of the stretches it pays rent for now: those
    still on its route and on a line of another company, at the same level."""
    record = getattr(line, 'rented_track', None)
    if not record or game_map is None:
        return []
    by_name = game_map.get_lines_by_name() or {}
    owner = line.get_owner()
    hosts = {id(h): h for piece in record for h in piece[4] if by_name.get(h.get_name()) is h}
    if owner is None or all(h.get_owner() is owner for h in hosts.values()):
        return []

    def shape(ln):
        return hash((tuple(_points(ln.get_route())), tuple(track_levels(ln))))
    key = (len(record), shape(line), id(owner), tuple((i, id(h.get_owner()), shape(h)) for i, h in hosts.items()))
    known = line.__dict__.get('_rent_edges')
    if known is not None and known[0] == key:
        return known[1]
    tolerance = TOLERANCE_M / max(1e-9, float(getattr(line, 'rent_metres_per_unit', 1000.0)))
    places = np.asarray([(p[0], p[1]) for p in record], dtype=np.float64)
    levels = [p[3] for p in record]
    own = _edge_at(places, _points(line.get_route()), track_levels(line), levels, tolerance)
    on = {i: _edge_at(places, _points(h.get_route()), track_levels(h), levels, tolerance)
          for i, h in hosts.items()}
    out = []
    for k, (x, y, length, level, lines) in enumerate(record):
        if own[k] < 0:
            continue
        landlord = _landlord(owner, [h for h in lines if id(h) in on and on[id(h)][k] >= 0], by_name)
        if landlord is not None:
            out.append((landlord, int(own[k]), length))
    line._rent_edges = (key, out)
    return out


def public_ta_owns(game_map, station) -> bool:
    """True for a station of the Public Transit Authority: the first line it was made for that
    still runs is the Authority's."""
    by_name = (game_map.get_lines_by_name() or {}) if game_map is not None else {}
    for name in getattr(station, 'line_names', None) or []:
        line = by_name.get(name)
        if line is not None:
            return bool(getattr(line.get_owner(), 'is_public_ta', False))
    return False


def rented_stations(game_map, line) -> list:
    """The line's stations that belong to the Public Transit Authority (none for its own lines)."""
    if getattr(line.get_owner(), 'is_public_ta', False):
        return []
    return [st for st in line.get_stations() or [] if public_ta_owns(game_map, st)]


def _station_upkeep(line, year: int) -> float:
    from game_presets import (
        BUS_STOP_MAINTENANCE_PER_YEAR, FERRY_TERMINAL_MAINTENANCE_PER_YEAR, RAIL_STATION_MAINTENANCE_PER_YEAR)
    from inflation_utils import get_inflation_factor
    from line import Bus, Ferry
    each = (BUS_STOP_MAINTENANCE_PER_YEAR if isinstance(line, Bus) else FERRY_TERMINAL_MAINTENANCE_PER_YEAR
            if isinstance(line, Ferry) else RAIL_STATION_MAINTENANCE_PER_YEAR)
    return float(each) * line.level_upkeep_factor() * get_inflation_factor(int(year), max_factor=5.5)


def train_rents(game_map, line, year: int) -> list:
    """[(company, dollars, not rounded)] each train on the line pays in a year for the track it shares
    with other companies' lines. (The whole of it for each train: lines of its own company on the same
    track, which split its upkeep, each have their own trains.)"""
    from game_presets import TRACK_RENT_SHARE
    if line is None or line.get_owner() is None or getattr(line.get_owner(), 'is_public_ta', False):
        return []
    shared = _shared_edges(game_map, line)
    if not shared:
        return []
    due = {}
    unit = _unit_upkeep(game_map, line, int(year)) * float(TRACK_RENT_SHARE)
    for landlord, edge, length in shared:
        known = due.setdefault(id(landlord), [landlord, 0.0])
        known[1] += length * line.ground_upkeep_factor(edge) * line.level_upkeep_factor(edge) * unit
    return [(landlord, dollars) for landlord, dollars in due.values()]


def line_rents(game_map, line, year: int) -> list:
    """[(company, dollars)] of the rent paid for the line in a year: by its trains for track
    (train_rents) and by the line for stations."""
    from game_presets import STATION_RENT_SHARE
    if line is None or line.get_owner() is None or getattr(line.get_owner(), 'is_public_ta', False):
        return []
    trains = len(getattr(line, 'vehicles', None) or [])
    due = {id(landlord): [landlord, dollars * trains]
           for landlord, dollars in (train_rents(game_map, line, year) if trains else ())}
    for station in rented_stations(game_map, line):
        first = next(n for n in station.line_names if n in game_map.get_lines_by_name())
        landlord = game_map.get_lines_by_name()[first].get_owner()
        known = due.setdefault(id(landlord), [landlord, 0.0])
        known[1] += _station_upkeep(line, year) * float(STATION_RENT_SHARE)
    return [(landlord, int(round(dollars))) for landlord, dollars in due.values() if round(dollars) > 0]


def line_rent(game_map, line, year: int) -> int:
    return sum(dollars for _landlord_, dollars in line_rents(game_map, line, year))


def planned_track_rents(game_map, player, edges: list, metres_per_unit: float, year: int,
                        line_name: str = None, found: list = None) -> list:
    """[(company, dollars a year)] each train on a line of ``player`` would pay for the new track ``edges``
    (``found``: what built_on says of them, if known)."""
    from game_presets import LEVEL_UPKEEP_FACTOR, LINE_MAINTENANCE_COST_MULTIPLIER, TRACK_RENT_SHARE, TRACK_UPKEEP_PER_UNIT
    from operations import _ground_track_upkeep, _normalize_route_edge
    by_name = game_map.get_lines_by_name() or {}
    ground = _ground_track_upkeep(game_map, edges, year) or {}
    # (upkeep factor of the ground-level track nearest each piece)
    centres = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, float(ground.get(_normalize_route_edge(a, b), 1.0)))
               for a, b, _level in edges] if ground else []
    due = {}
    for x, y, length, level, hosts in (built_on(game_map, edges, metres_per_unit, line_name) if found is None else found):
        landlord = _landlord(player, hosts, by_name)
        if landlord is None:
            continue
        factor = min(centres, key=lambda c: math.hypot(c[0] - x, c[1] - y))[2] if centres and level == 'ground' else 1.0
        known = due.setdefault(id(landlord), [landlord, 0.0])
        factor *= LEVEL_UPKEEP_FACTOR.get(level, 1.0)
        known[1] += (length * factor * float(TRACK_UPKEEP_PER_UNIT) * float(LINE_MAINTENANCE_COST_MULTIPLIER)
                     * float(TRACK_RENT_SHARE))
    return [(landlord, int(round(dollars))) for landlord, dollars in due.values() if round(dollars) > 0]

"""Counterfactual street construction: side streets are built when enough people live around them.

With the New Game setting on, the side streets of each map cell are built one after another, in the
order history built them, PEOPLE_PER_MILE people in the cell for every mile of them, and only where
they join a street that stands. The avenues of a town (StreetPieces.avenue: main roads that are no
highways) are built in the same way, as many miles again, whatever their historical dates. Main roads
of every kind, bridges and tunnels (StreetPieces.through) are also built once their historical dates
have come, highways never before, and wait for people too: a stretch of one is built in a
town (TOWN_PEOPLE in its cell) or once BETWEEN_TOWNS_PEOPLE live within BETWEEN_TOWNS_MILES of it. So
there are no roads between far towns until these and the land between them have grown.
Built streets never close. A side street built where a train line already runs at ground level
does not cross it: it ends at the tracks on both sides, SETBACK_M short of them. Where a town
calls for more streets than history had, new ones fill its gaps (street_grid).

The map keeps its streets in ``_street_state``: {'id': new with every change, 'year': up to when they
are settled, 'shift': years later than in history, one a street, packed, 'cuts': {street number: its
remaining parts, each [lat, lon, lat, lon...] in millionths of a degree}, 'grid': the streets history
never had (street_grid)}. None: history's streets.No errors so far. But one result needs explaining: total riders fell 4% in the 1895 save even though most lines got faster. I'll isolate the cause.


"""
import base64
import math
import threading
import uuid
import zlib

import numpy as np

PEOPLE_PER_MILE = 150
TOWN_PEOPLE = 500
BETWEEN_TOWNS_PEOPLE = 10_000
BETWEEN_TOWNS_MILES = 3.0
SETBACK_M = 15.0                 # (the AI's street graph joins street ends up to 10 m apart)
NOT_BUILT = 9999                 # opening year of a street not built yet
_FIXED_WORDS = {'bridge', 'tunnel', 'viaduct', 'expressway', 'parkway', 'freeway', 'thruway', 'interstate', 'ramp'}
_HIGHWAY_WORDS = _FIXED_WORDS | {'highway', 'turnpike', 'route', 'service'}
THROUGH_RANK = 2                 # streets of this size class (0 side street .. 3 highway) or larger go through

_lock = threading.Lock()
_decoded: dict = {}              # {state id: opening years}, the last few
_timeline_of: dict = {}          # {state id: its timeline's number}
_latest: dict = {}               # {timeline number: (year, opening years, cuts, grid)}, the last few
_last_number = 0
_drawn = (None, 'null')          # ((state id, year), what changes_for_drawing gave)


def through_streets(names: list, ranks):
    """Which streets are main roads, by their size class, or bridges, tunnels or motor roads by name."""
    return (ranks >= THROUGH_RANK) | np.array(
        [bool(set(n.lower().replace('~', '_').replace('-', '_').split('_')) & _FIXED_WORDS) for n in names], dtype=bool)


def town_avenues(names: list, ranks):
    """Which streets are main roads a town lays out itself: named ones that are no highway, bridge or tunnel."""
    def named(name: str) -> bool:
        words = set(name.lower().replace('~', '_').replace('-', '_').split('/')[0].rsplit('_', 1)[0].split('_'))
        return any(c.isalpha() for word in words for c in word if len(word) > 1) and not words & _HIGHWAY_WORDS
    return np.array([r == THROUGH_RANK and named(n) for n, r in zip(names, ranks.tolist())], dtype=bool)


def street_state(game_map):
    """The map's ``_street_state`` (or None), brought up to date when an earlier version of the game,
    which had main roads whole and on their historical dates, made it."""
    state = getattr(game_map, '_street_state', None)
    if not state or 'stretches' in state:
        return state
    from growth_bonus import street_pieces
    pieces = street_pieces(game_map)
    years = (pieces.file_years + np.frombuffer(zlib.decompress(state['shift']), dtype=np.int16))[pieces.parent]
    first = np.searchsorted(pieces.parent, np.arange(len(pieces.file_years)))
    game_map._street_state = _new_state(pieces, np.where(years <= state['year'], years, NOT_BUILT), state['year'],
                                        {int(first[i]): parts for i, parts in state['cuts'].items()}, [])
    return game_map._street_state


def _new_state(pieces, years, year: int, cuts: dict, grid: list) -> dict:
    return {'id': uuid.uuid4().hex, 'year': int(year), 'cuts': cuts, 'grid': grid, 'stretches': True,
            'shift': zlib.compress((years - pieces.years).astype(np.int16).tobytes(), 6)}


def _people_around(people, reach: float):
    """``people`` (by x, y) added up within ``reach`` cells of each cell."""
    r = int(reach)
    wide = np.pad(people, r)
    out = np.zeros_like(people)
    for dx in range(-r, r + 1):
        for dy in range(-r, r + 1):
            if math.hypot(dx, dy) <= reach:
                out += wide[r + dx:r + dx + people.shape[0], r + dy:r + dy + people.shape[1]]
    return out


def opening_years(state, history):
    """The opening year of every street in a game (``history``: the historical ones)."""
    if not state:
        return history
    years = _decoded.get(state['id'])
    if years is None:
        years = history + np.frombuffer(zlib.decompress(state['shift']), dtype=np.int16)
        with _lock:
            while len(_decoded) >= 4:
                _decoded.pop(next(iter(_decoded)))
            _decoded[state['id']] = years
    return years


def timeline_number(game_map) -> int:
    """0 for a map with history's streets, else a number shared by the successive states of one
    game: what was worked out from its streets stays right as its years pass, but not for another
    game or after going back to an earlier save and playing on differently."""
    global _last_number
    state = street_state(game_map)
    if not state:
        return 0
    number = _timeline_of.get(state['id'])
    if number is not None:
        return number
    from growth_bonus import street_pieces
    years = opening_years(state, street_pieces(game_map).years)
    grid = state.get('grid') or []
    with _lock:
        number = _timeline_of.get(state['id'])
        if number is not None:
            return number
        for known, (year, before, cuts, streets) in _latest.items():
            if (year <= state['year'] and len(before) == len(years)
                    and np.array_equal(np.where(before <= year, before, 0), np.where(years <= year, years, 0))
                    and all(state['cuts'].get(i) == parts for i, parts in cuts.items())
                    and all(i in cuts or years[i] > year for i in state['cuts'])
                    and grid[:len(streets)] == streets
                    and all(street[1] > year for street in grid[len(streets):])):
                number = known
                break
        else:
            _last_number += 1
            number = _last_number
            while len(_latest) >= 4:
                _latest.pop(next(iter(_latest)))
        _latest.pop(number, None)    # (the last used goes to the end)
        _latest[number] = (state['year'], years, state['cuts'], grid)
        _timeline_of[state['id']] = number
        return number


def update_streets(game_map, year: int) -> None:
    """Build the streets that the people of each cell call for by ``year``."""
    if not getattr(game_map, 'counterfactual_streets', False):
        return
    from growth_bonus import street_pieces
    pieces = street_pieces(game_map)
    if pieces is None:
        return
    state = street_state(game_map)
    # (at the start of a game nothing stands yet)
    before = opening_years(state, pieces.years) if state else np.full(len(pieces.years), NOT_BUILT, dtype=np.int16)
    side = int(game_map.height) + 1
    people = np.zeros((int(game_map.width) + 1) * side)
    for (x, y), n in (getattr(game_map, 'population', None) or {}).items():
        if 0 <= x <= game_map.width and 0 <= y <= game_map.height:
            people[int(x) * side + int(y)] = n
    around = _people_around(people.reshape(-1, side), BETWEEN_TOWNS_MILES / game_map.miles_per_grid_unit()).ravel()
    called_for = (people >= TOWN_PEOPLE) | (around >= BETWEEN_TOWNS_PEOPLE)
    roads = pieces.through & (before > year) & (pieces.years <= year) & called_for[pieces.middle]
    new = ((~pieces.through | pieces.avenue & (people[pieces.middle] >= TOWN_PEOPLE)) & (before > year) & ~roads
           & (pieces.miles_to_here * PEOPLE_PER_MILE <= people[pieces.middle]))
    new = pieces.joined_to((before <= year) | roads, new)
    years = np.where(new | roads, int(year), before)
    tracks = ground_tracks(game_map)
    from street_grid import grow
    grid = list(state.get('grid') or []) if state else []
    more = grow(game_map, pieces, years <= year, people, year, grid, tracks)
    if state and not more and not new.any() and not roads.any():
        return
    cuts = dict(state['cuts']) if state else {}
    if len(tracks):
        cuts.update(cut_at_tracks(pieces, np.flatnonzero(new & ~pieces.through), tracks))
    # (replaced, never changed in place: forecasts and saves may be reading the old one)
    game_map._street_state = _new_state(pieces, years, year, cuts, grid + more)


def ground_tracks(game_map):
    """The ground-level pieces of the map's finished train lines: rows of (lat, lon, lat, lon)."""
    from map_preset_loader import get_map_bounds
    b = get_map_bounds(getattr(game_map, 'map_preset_name', None))
    found = []
    for line in list((getattr(game_map, 'lines', None) or {}).values()):
        levels, route = getattr(line, 'elevation_levels', None) or [], line.get_route() or []
        for level, p, q in zip(levels, route, route[1:]):
            if level == 'ground':
                found.append((float(p[1]), float(p[0]), float(q[1]), float(q[0])))
    tracks = np.array(found, dtype=np.float64).reshape(-1, 4)
    if len(tracks):
        tracks[:, 0::2] = b['min_lat'] + tracks[:, 0::2] / game_map.height * (b['max_lat'] - b['min_lat'])
        tracks[:, 1::2] = b['min_lon'] + tracks[:, 1::2] / game_map.width * (b['max_lon'] - b['min_lon'])
    return tracks


def cut_at_tracks(pieces, numbers, tracks) -> dict:
    """{street number: the parts left of it} for those of the streets ``numbers`` that meet ``tracks``."""
    if not len(numbers):
        return {}
    counts = pieces.counts[numbers]
    begins = pieces.begins[numbers]
    starts = np.cumsum(counts) - counts
    at = np.repeat(begins - starts, counts) + np.arange(int(counts.sum()))
    of = np.repeat(np.arange(len(numbers)), counts)
    x_m = 111_320.0 * math.cos(math.radians(float(tracks[:, 0].mean())))
    lat, lon = pieces.lat[at] / 1e6, pieces.lon[at] / 1e6
    px, py = lon * x_m, lat * 111_320.0
    seg = np.flatnonzero(of[:-1] == of[1:])
    ax, ay, bx, by = px[seg], py[seg], px[seg + 1], py[seg + 1]
    hits: dict = {}                              # {place in numbers: [metres along the street]}
    length = np.hypot(bx - ax, by - ay)
    along = np.concatenate(([0.0], np.cumsum(np.where(of[:-1] == of[1:], np.hypot(np.diff(px), np.diff(py)), 0.0))))
    for lat0, lon0, lat1, lon1 in tracks.tolist():
        cx, cy, dx, dy = lon0 * x_m, lat0 * 111_320.0, lon1 * x_m, lat1 * 111_320.0
        near = np.flatnonzero((np.maximum(ax, bx) >= min(cx, dx)) & (np.minimum(ax, bx) <= max(cx, dx))
                              & (np.maximum(ay, by) >= min(cy, dy)) & (np.minimum(ay, by) <= max(cy, dy)))
        if not len(near):
            continue
        rx, ry, sx, sy = bx[near] - ax[near], by[near] - ay[near], dx - cx, dy - cy
        cross = rx * sy - ry * sx
        safe = np.where(cross == 0, 1.0, cross)
        t = ((cx - ax[near]) * sy - (cy - ay[near]) * sx) / safe
        u = ((cx - ax[near]) * ry - (cy - ay[near]) * rx) / safe
        for k in np.flatnonzero((cross != 0) & (t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)).tolist():
            i = int(near[k])
            hits.setdefault(int(of[seg[i]]), []).append(float(along[seg[i]] + t[k] * length[i]))
    cuts = {}
    for n, places in hits.items():
        a, b = int(starts[n]), int(starts[n] + counts[n])
        d = along[a:b]
        kept, begin = [], float(d[0])
        for s in sorted(places):
            kept.append((begin, s - SETBACK_M))
            begin = max(begin, s + SETBACK_M)
        kept.append((begin, float(d[-1])))
        parts = []
        for s0, s1 in kept:
            if s1 - s0 < 1.0:
                continue
            stops = np.concatenate(([s0], d[(d > s0 + 0.01) & (d < s1 - 0.01)], [s1]))
            flat = np.empty(2 * len(stops), dtype=np.int64)
            flat[0::2] = np.rint(np.interp(stops, d, lat[a:b]) * 1e6)
            flat[1::2] = np.rint(np.interp(stops, d, lon[a:b]) * 1e6)
            parts.append(flat.tolist())
        cuts[int(numbers[n])] = parts
    return cuts


def changes_for_drawing(game_map, year: int) -> str:
    """What stands in ``year`` for the drawn map (static/historic_streets_layer.js), as JSON: null
    where it is history's, else {"missing": [[lat, lon, km], ...] (special locations not there, whose
    grounds are not drawn), and with counterfactual streets "open": a bit for each street in the order
    of their historical years, base64, "partly": [[place in that order, [from, to, ...]], ...] (the
    standing shares of a road's length), "cuts": [[place, [part, ...]], ...], "grid":
    [[name, part], ...] (streets history never had)}, a part being [lon, lat, dlon, dlat, ...] in
    1e-5 degrees."""
    global _drawn
    import json
    from special_locations import missing_locations
    state = street_state(game_map)
    missing = [[loc['lat'], loc['lon'], loc.get('radius_km', 1.0)] for loc in missing_locations(game_map)]
    if not state and not missing:
        return 'null'
    key = (state and state['id'], int(year), json.dumps(missing))
    if _drawn[0] == key:
        return _drawn[1]
    out = {'missing': missing}
    if state:
        from growth_bonus import street_pieces
        pieces = street_pieces(game_map)
        parent = pieces.parent
        stands = opening_years(state, pieces.years) <= year
        whole = np.bincount(parent, minlength=len(pieces.file_years))
        built = np.bincount(parent[stands], minlength=len(whole))
        partly = []
        for i in np.flatnonzero((built > 0) & (built < whole)).tolist():
            a, b = np.searchsorted(parent, (i, i + 1)).tolist()
            ends = np.cumsum(pieces.miles[a:b])
            ends = np.concatenate(([0.0], ends / max(ends[-1], 1e-9)))
            up = np.diff(np.concatenate(([0], stands[a:b].astype(int), [0])))
            shares = np.stack([ends[np.flatnonzero(up == 1)], ends[np.flatnonzero(up == -1)]], axis=1)
            partly.append([i, np.round(shares, 4).ravel().tolist()])

        def drawn(flat):
            at = np.rint(np.array(flat, dtype=np.float64).reshape(-1, 2)[:, ::-1] / 10.0).astype(np.int64)
            return np.diff(at, axis=0, prepend=np.zeros((1, 2), dtype=np.int64)).ravel().tolist()
        cuts = [[int(parent[i]), [drawn(flat) for flat in parts]] for i, parts in state['cuts'].items()]
        # (straight ones: the ends are enough)
        grid = [[name.rsplit('~', 1)[0].replace('_', ' '), drawn(flat if line < 0 else flat[:2] + flat[-2:])]
                for name, built_in, _cell, line, flat in state.get('grid') or [] if built_in <= year]
        out.update(open=base64.b64encode(np.packbits(built > 0, bitorder='little').tobytes()).decode('ascii'),
                   partly=partly, cuts=cuts, grid=grid)
    text = json.dumps(out, separators=(',', ':'))
    _drawn = (key, text)
    return text
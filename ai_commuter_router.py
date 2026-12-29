"""Routes for AI commuter rail lines.

Commuter rail may leave the streets: between towns it runs in long straight sections, as long as
those sections

* do not cut through built-up street grids (crossing a lone road is fine; an area counts as
  built-up where its street density reaches BUILT_UP_DENSITY),
* stay off high ground (the map's ``HIGH_GROUND_AREAS``, see
  map_preset_loader.get_preset_high_ground_checker), and
* cross water only briefly (a bridge), never running along it.

Through built-up areas (the end towns and any town on the way) the line follows the streets, as
other AI lines do. The route is found with one shortest-path search over a lattice of straight
steps covering the corridor: a step that would cut through a street grid counts as an in-town
step, priced like the detour of following streets instead. Each run of in-town steps on the
chosen path is then routed along real streets (ai_street_router.find_ai_street_route), and the
open-country steps stay straight. ``commuter_route_violations`` applies the same rules to a
finished route, so the build checks accept exactly the routes this module produces.

Distances are in grid units unless the name says metres (_m) or miles.
"""
from __future__ import annotations

import heapq
import math

import numpy as np

import ai_clock
from ai_street_router import (
    MAX_CONNECTOR_M,
    MAX_ROUTE_SPAN_GRID,
    MAX_STREET_SEGMENT_M,
    ON_STREET_TOLERANCE_M,
    _road_utils,
    _road_year_bucket,
    _water_checker,
    find_ai_street_route,
    get_street_graph,
    grid_metric_scale,
)

LATTICE_STEP_M = 450.0          # length of one straight step in the corridor search
BUILT_UP_DENSITY = 13.0         # km of street per km² from which an area counts as built-up
BUILT_UP_GAP_M = 150.0          # streets crossed closer together than this: a street grid
DENSITY_SAMPLE_M = 150.0        # spacing of street-density samples along a section
CORNER_CUT_MAX_M = 100.0       # off-street sections this short (a corner cut for trains) may lie in town
TOWN_EDGE_M = 250.0             # a section's first and last metres may run among a town's streets
SAME_ROAD_M = 60.0              # crossings this close together are one road (divided roads, ramps)
CROSSING_IGNORE_END_M = 12.0    # a crossing this close to a section's end is its junction, not a crossing
STREET_CROSSING_PENALTY = 0.25  # extra cost (grid) per road crossed, so quieter paths win
IN_TOWN_COST_FACTOR = 2.0       # following streets through a town instead of a straight step (lines leave town soon)
IN_TOWN_MAX_DETOUR = 4.0        # longest street path for an in-town stretch, relative to straight
WATER_COST_FACTOR = 3.0         # cost multiplier for steps over water
MAX_WATER_RUN_MILES = 1.5       # longest stretch over water (a bridge), in real miles
MAX_DETOUR = 1.5                # longest route considered, relative to the straight line (AI limit 1.55)
HEURISTIC_WEIGHT = 1.6          # over 1: the search heads for the goal and is much faster, the route a little longer
STRAIGHT_STEPS = (32, 24, 16, 12, 8, 6, 4, 3, 2)   # steps joined into one straight section, longest first
CURVE_MIN_LEG_M = 500.0         # corners between open-country sections this long become curves,
CURVE_TANGENT_M = 700.0         # which start at most this far before the corner
CURVE_POINTS = 5
DEFAULT_TIME_BUDGET_SEC = 20.0  # one route search gives up after this long
MAX_SEARCH_ATTEMPTS = 6         # searches, each avoiding the in-town stretches streets could not route
STREET_RUN_PIECE_GRID = min(10.0, MAX_ROUTE_SPAN_GRID - 1.0)  # longest single street routing request
SAMPLE_M = 60.0                 # spacing of high-ground / water samples along a section
ON_STREET_SAMPLE_M = 25.0       # spacing of on-street samples along a section
_SEG_BUCKET_M = 200.0

# A section "on a street" is exempt from the crossing rule (side streets meet it all the time)
# and from the terrain rules: it follows the street network like any other AI line.


_ROADS_CACHE: dict = {}   # (map signature, road era) -> _Roads, grown area by area
_ROADS_CACHE_MAX = 4


class _Roads:
    """Street segments (as grid segments) for crossing and on-street tests.

    One instance per map and road era is kept (``_roads_for``) and loads the street data of new
    areas as they are asked for, so later routes reuse what earlier ones loaded."""

    def __init__(self, game_map, current_year: int):
        self.game_map = game_map
        self.year = int(current_year)
        self.mx, self.my = grid_metric_scale(game_map)
        self.segs: list[tuple[float, float, float, float]] = []
        self._segs_np = np.empty((0, 4))   # self.segs as an array (grown when segs grows)
        self.buckets: dict[tuple[int, int], list[int]] = {}
        self.loaded_cells: set = set()
        self._density: dict = {}
        self.seen: set = set()
        self.polys: dict = {}
        self.ru = _road_utils(game_map)
        try:
            self.ru._build_road_spatial_index(game_map, self.year)
        except Exception:
            pass
        self.index = getattr(self.ru, '_ROAD_SPATIAL_INDEX', None) or {}
        self.bounds = self.ru._get_bounds(game_map, None) if self.index else None

    def ensure_box(self, x0: float, y0: float, x1: float, y1: float) -> None:
        if not self.index:
            return
        ru, game_map, bounds = self.ru, self.game_map, self.bounds
        cs = ru._CELL_SIZE
        lats, lons = [], []
        for gx, gy in ((x0, y0), (x1, y1), (x0, y1), (x1, y0)):
            lat, lon = ru._grid_to_latlon(gx, gy, game_map, bounds)
            lats.append(lat)
            lons.append(lon)
        year = self.year
        wanted = []     # (the new segments, added together below)
        for clat in range(int(min(lats) / cs) - 1, int(max(lats) / cs) + 2):
            for clon in range(int(min(lons) / cs) - 1, int(max(lons) / cs) + 2):
                if (clat, clon) in self.loaded_cells:
                    continue
                self.loaded_cells.add((clat, clon))
                self._density.clear()  # densities near the new area change
                for _name, road, i in self.index.get((clat, clon), ()):
                    if road.get('year', 1800) > year:
                        continue
                    key = (id(road), i)
                    if key in self.seen:
                        continue
                    self.seen.add(key)
                    removed = road.get('removed_year')
                    if removed is not None and removed <= year:
                        continue
                    self._want_road_segment(wanted, road, i)
        self._add_all(wanted)

    def _want_road_segment(self, wanted: list, road, i: int) -> None:
        poly = self.polys.get(id(road))
        if poly is None:
            poly = self.polys[id(road)] = self.ru._road_grid_polyline(road, self.game_map, self.bounds)
        if i + 1 < len(poly):
            wanted.append(tuple(poly[i]) + tuple(poly[i + 1]))

    def advance_to(self, year: int) -> None:
        """(Dated streets) add the streets that opened since ``self.year`` in the areas loaded."""
        since, self.year = self.year, int(year)
        self.ru._build_road_spatial_index(self.game_map, self.year)
        wanted = []
        for cell in self.loaded_cells:
            for _name, road, (first, end) in getattr(self.index.get(cell), 'runs', ()):
                if since < road['year'] <= self.year:
                    for i in range(first, end):
                        if (id(road), i) not in self.seen:
                            self.seen.add((id(road), i))
                            self._want_road_segment(wanted, road, i)
        self._add_all(wanted)
        self._density.clear()

    def _bucket(self, x: float, y: float) -> tuple[int, int]:
        return int(x * self.mx // _SEG_BUCKET_M), int(y * self.my // _SEG_BUCKET_M)

    def _add_all(self, wanted: list) -> None:
        """Add street segments (grid ax, ay, bx, by), each to every bucket it may pass through."""
        if not wanted:
            return
        ends = np.array(wanted, dtype=np.float64)
        length_m = np.hypot((ends[:, 2] - ends[:, 0]) * self.mx, (ends[:, 3] - ends[:, 1]) * self.my)
        # (longer "segments" are data jumps, not streets, as in the street graph)
        ends = ends[(length_m > 0.0) & (length_m <= MAX_STREET_SEGMENT_M)]
        at = np.floor_divide(ends * (self.mx, self.my, self.mx, self.my), _SEG_BUCKET_M).astype(np.int64)
        low, high = np.minimum(at[:, :2], at[:, 2:]), np.maximum(at[:, :2], at[:, 2:])
        buckets = self.buckets
        first = len(self.segs)
        self.segs.extend(map(tuple, ends.tolist()))
        for sid, ((cx0, cy0), (cx1, cy1)) in enumerate(zip(low.tolist(), high.tolist()), first):
            if cx0 == cx1 and cy0 == cy1:
                buckets.setdefault((cx0, cy0), []).append(sid)
                continue
            for cx in range(cx0, cx1 + 1):
                for cy in range(cy0, cy1 + 1):
                    buckets.setdefault((cx, cy), []).append(sid)

    def _segments_along(self, ax, ay, bx, by):
        length_m = math.hypot((bx - ax) * self.mx, (by - ay) * self.my)
        n = max(1, int(length_m // (_SEG_BUCKET_M * 0.5)))
        cells, at = set(), None
        for k in range(n + 1):
            t = k / n
            here = self._bucket(ax + (bx - ax) * t, ay + (by - ay) * t)
            if here == at:
                continue
            at = here
            cx, cy = here
            cells.update(((cx - 1, cy - 1), (cx - 1, cy), (cx - 1, cy + 1), (cx, cy - 1), (cx, cy), (cx, cy + 1),
                          (cx + 1, cy - 1), (cx + 1, cy), (cx + 1, cy + 1)))
        buckets = self.buckets
        sids = set()
        for cell in cells:
            found = buckets.get(cell)
            if found:
                sids.update(found)
        return sids

    def _segment_array(self):
        """self.segs as an (n, 4) numpy array, extended with any segments added since."""
        have = len(self._segs_np)
        if have < len(self.segs):
            self._segs_np = np.concatenate(
                (self._segs_np, np.array(self.segs[have:], dtype=np.float64).reshape(-1, 4)))
        return self._segs_np

    def crossings_m(self, ax, ay, bx, by, *, ignore_start_m: float = CROSSING_IGNORE_END_M,
                    ignore_end_m: float = CROSSING_IGNORE_END_M, min_sine: float = 0.0) -> list[float]:
        """Distances (m) from A at which the section A-B crosses a street (one per road); the
        nearby street segments are tested all at once with numpy. ``min_sine``: streets meeting the
        section at a smaller angle than this run along it and are not counted."""
        mx, my = self.mx, self.my
        px, py = ax * mx, ay * my
        rx, ry = (bx - ax) * mx, (by - ay) * my
        length = math.hypot(rx, ry)
        if length <= 0:
            return []
        sids = self._segments_along(ax, ay, bx, by)
        if not sids:
            return []
        seg = self._segment_array()[np.fromiter(sids, dtype=np.int64, count=len(sids))]
        qx, qy = seg[:, 0] * mx, seg[:, 1] * my
        ux, uy = (seg[:, 2] - seg[:, 0]) * mx, (seg[:, 3] - seg[:, 1]) * my
        den = rx * uy - ry * ux
        ok = np.abs(den) >= 1e-9      # parallel: running beside a street is not crossing it
        if not ok.any():
            return []
        qx, qy, ux, uy, den = qx[ok], qy[ok], ux[ok], uy[ok], den[ok]
        t = ((qx - px) * uy - (qy - py) * ux) / den
        u = ((qx - px) * ry - (qy - py) * rx) / den
        d = t * length
        hit = ((t >= 0.0) & (t <= 1.0) & (u >= 0.0) & (u <= 1.0)
               & (d > ignore_start_m) & (d < length - ignore_end_m))
        if min_sine > 0.0:
            hit &= np.abs(den) >= min_sine * length * np.hypot(ux, uy)
        merged = []
        for dist in np.sort(d[hit]).tolist():
            if not merged or dist - merged[-1] > SAME_ROAD_M:
                merged.append(dist)
        return merged

    def _crossings_m_loop(self, ax, ay, bx, by) -> list[float]:
        """crossings_m one segment at a time (kept to check the numpy version)."""
        mx, my = self.mx, self.my
        px, py = ax * mx, ay * my
        rx, ry = (bx - ax) * mx, (by - ay) * my
        length = math.hypot(rx, ry)
        if length <= 0:
            return []
        hits = []
        for sid in self._segments_along(ax, ay, bx, by):
            sx1, sy1, sx2, sy2 = self.segs[sid]
            qx, qy = sx1 * mx, sy1 * my
            ux, uy = (sx2 - sx1) * mx, (sy2 - sy1) * my
            den = rx * uy - ry * ux
            if abs(den) < 1e-9:
                continue
            t = ((qx - px) * uy - (qy - py) * ux) / den
            u = ((qx - px) * ry - (qy - py) * rx) / den
            if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
                d = t * length
                if CROSSING_IGNORE_END_M < d < length - CROSSING_IGNORE_END_M:
                    hits.append(d)
        hits.sort()
        merged = []
        for d in hits:
            if not merged or d - merged[-1] > SAME_ROAD_M:
                merged.append(d)
        return merged

    def density_at(self, x: float, y: float) -> float:
        """Street length (km) per km² around (x, y): high in built-up street grids."""
        cx, cy = self._bucket(x, y)
        key = (cx, cy)
        cached = self._density.get(key)
        if cached is not None:
            return cached
        total_m = 0.0
        seen = set()
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for sid in self.buckets.get((cx + dx, cy + dy), ()):
                    if sid in seen:
                        continue
                    seen.add(sid)
                    sx1, sy1, sx2, sy2 = self.segs[sid]
                    mxm, mym = (sx1 + sx2) / 2.0, (sy1 + sy2) / 2.0
                    if self._bucket(mxm, mym) == key or (
                        abs(self._bucket(mxm, mym)[0] - cx) <= 1 and abs(self._bucket(mxm, mym)[1] - cy) <= 1
                    ):
                        total_m += math.hypot((sx2 - sx1) * self.mx, (sy2 - sy1) * self.my)
        area_km2 = (3 * _SEG_BUCKET_M / 1000.0) ** 2
        value = (total_m / 1000.0) / area_km2
        self._density[key] = value
        return value

    def near_street(self, x: float, y: float, tol_m: float = ON_STREET_TOLERANCE_M) -> bool:
        mx, my = self.mx, self.my
        px, py = x * mx, y * my
        cx, cy = self._bucket(x, y)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for sid in self.buckets.get((cx + dx, cy + dy), ()):
                    sx1, sy1, sx2, sy2 = self.segs[sid]
                    ax, ay, bx, by = sx1 * mx, sy1 * my, sx2 * mx, sy2 * my
                    ddx, ddy = bx - ax, by - ay
                    den = ddx * ddx + ddy * ddy
                    t = 0.0 if den <= 0 else max(0.0, min(1.0, ((px - ax) * ddx + (py - ay) * ddy) / den))
                    if math.hypot(px - (ax + t * ddx), py - (ay + t * ddy)) <= tol_m:
                        return True
        return False

    def on_street(self, ax, ay, bx, by) -> bool:
        """True when the whole section runs along streets (or is a short connector)."""
        length_m = math.hypot((bx - ax) * self.mx, (by - ay) * self.my)
        if length_m <= MAX_CONNECTOR_M:
            return True
        n = max(1, int(math.ceil(length_m / ON_STREET_SAMPLE_M)))
        return all(
            self.near_street(ax + (bx - ax) * k / n, ay + (by - ay) * k / n)
            for k in range(n + 1)
        )


def _roads_for(game_map, current_year: int, box: tuple) -> _Roads:
    ru = _road_utils(game_map)
    try:
        sig = ru._spatial_index_bounds_signature(game_map)
        era = _road_year_bucket(ru, int(current_year), ru._spatial_index_bounds_signature(game_map))
    except Exception:
        sig, era = id(game_map), int(current_year)
    dated = getattr(ru, '_ACTIVE_DATED_ROADS', None) is not None
    key = (getattr(game_map, 'map_preset_name', None), sig, 'dated' if dated else era)
    roads = _ROADS_CACHE.get(key)
    if dated and roads is not None and roads.year != int(current_year):
        if roads.year < int(current_year) and roads.index is ru._ROAD_SPATIAL_INDEX:
            roads.advance_to(int(current_year))
        else:
            roads = None
    if roads is None:
        roads = _ROADS_CACHE[key] = _Roads(game_map, current_year)
        while len(_ROADS_CACHE) > _ROADS_CACHE_MAX:
            _ROADS_CACHE.pop(next(iter(_ROADS_CACHE)))
    roads.ensure_box(*box)
    return roads


GROUND_CROSSING_MIN_SINE = math.sin(math.radians(10.0))   # flatter than this: along the street


def ground_street_crossings(game_map, points: list, ground: list, current_year: int) -> list:
    """[(segment index, x, y)]: where the segments of a route marked in ``ground`` cross the streets
    of ``current_year``. The two sides of a divided road count once, also around a bend of the
    route; the street a ground-level stretch starts or ends on is its junction, not a crossing."""
    from map_preset_loader import preset_has_road_support
    if not any(ground) or not preset_has_road_support(getattr(game_map, 'map_preset_name', None)):
        return []
    pts = [(float(p[0]), float(p[1])) for p in points]
    chosen = [i for i in range(len(pts) - 1) if ground[i]]
    ends = [pts[j] for i in chosen for j in (i, i + 1)]
    xs, ys = [p[0] for p in ends], [p[1] for p in ends]
    roads = _roads_for(game_map, current_year, (min(xs), min(ys), max(xs), max(ys)))
    found, last = [], None                   # last: metres from the last crossing to the coming corner
    for i in chosen:
        (ax, ay), (bx, by) = pts[i], pts[i + 1]
        length = math.hypot((bx - ax) * roads.mx, (by - ay) * roads.my)
        if length <= 0:
            continue
        joined = i > 0 and ground[i - 1]
        if not joined:
            last = None
        goes_on = i + 2 < len(pts) and ground[i + 1]
        for d in roads.crossings_m(ax, ay, bx, by, min_sine=GROUND_CROSSING_MIN_SINE,
                                   ignore_start_m=-1.0 if joined else CROSSING_IGNORE_END_M,
                                   ignore_end_m=-1.0 if goes_on else CROSSING_IGNORE_END_M):
            if last is None or last + d > SAME_ROAD_M:
                t = d / length
                found.append((i, ax + (bx - ax) * t, ay + (by - ay) * t))
            last = -d
        last = None if last is None else last + length
    return found


class _Terrain:
    """High-ground and water tests along sections."""

    def __init__(self, game_map):
        self.mx, self.my = grid_metric_scale(game_map)
        try:
            from map_preset_loader import get_preset_high_ground_checker
            self.is_high = get_preset_high_ground_checker(game_map)
        except Exception:
            self.is_high = None
        self.in_water = _water_checker(game_map)

    def _samples(self, ax, ay, bx, by):
        length_m = math.hypot((bx - ax) * self.mx, (by - ay) * self.my)
        n = max(2, int(math.ceil(length_m / SAMPLE_M)))
        return [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(n + 1)]

    def crosses_high_ground(self, ax, ay, bx, by) -> bool:
        if self.is_high is None:
            return False
        return any(self.is_high(x, y) for x, y in self._samples(ax, ay, bx, by))

    def water_share(self, ax, ay, bx, by) -> float:
        pts = self._samples(ax, ay, bx, by)[1:-1]
        if not pts:
            return 0.0
        return sum(1 for x, y in pts if self.in_water(x, y)) / len(pts)


def _miles_per_grid(game_map) -> float:
    try:
        from ai_specialties import miles_per_grid_unit
        return miles_per_grid_unit(game_map)
    except Exception:
        return 1.0


def _built_up(roads, crossings: list[float], ax, ay, bx, by) -> bool:
    """True when a straight section would cut through a built-up street grid."""
    if any(b - a < BUILT_UP_GAP_M for a, b in zip(crossings, crossings[1:])):
        return True
    length_m = math.hypot((bx - ax) * roads.mx, (by - ay) * roads.my)
    n = max(1, int(math.ceil(length_m / DENSITY_SAMPLE_M)))
    # The ends are where the section meets a town's streets or a station: judge only the
    # stretch more than TOWN_EDGE_M from either end.
    for k in range(1, n):
        along = length_m * k / n
        if along < TOWN_EDGE_M or length_m - along < TOWN_EDGE_M:
            continue
        if roads.density_at(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) >= BUILT_UP_DENSITY:
            return True
    return False


class _Checker:
    def __init__(self, game_map, current_year: int, box: tuple):
        self.roads = _roads_for(game_map, current_year, box)
        self.terrain = _Terrain(game_map)

    def step(self, ax, ay, bx, by, wet: float = None):
        """(cost, in_town) of a straight step, or None when it may not be built at all.

        A step through a street grid is an in-town step (the line will follow streets there);
        an open-country step must stay off high ground. ``wet``: share of the step over water,
        when the caller already knows it."""
        crossings = self.roads.crossings_m(ax, ay, bx, by)
        length = math.hypot(bx - ax, by - ay)
        if wet is None:
            wet = self.terrain.water_share(ax, ay, bx, by)
        water = 1.0 + (WATER_COST_FACTOR - 1.0) * wet
        if _built_up(self.roads, crossings, ax, ay, bx, by):
            return length * IN_TOWN_COST_FACTOR * water, True
        if self.terrain.crosses_high_ground(ax, ay, bx, by):
            return None
        return length * water + STREET_CROSSING_PENALTY * len(crossings), False


def _town_street_path(game_map, ax, ay, bx, by, current_year: int):
    """Street path for a short in-town stretch the street router turned down (its detour cap is
    tight for short hops around rail yards and the like): plain shortest street path, or the one
    vertex both ends snap to."""
    graph = get_street_graph(game_map, [(ax, ay), (bx, by)], current_year, margin_cells=1)
    if graph is None or not graph.nodes:
        return None
    snap_m = max(graph.mx, graph.my)
    a = graph.nearest_node(ax, ay, snap_m)
    b = graph.nearest_node(bx, by, snap_m)
    if a is None or b is None:
        return None
    if a == b:
        return [graph.nodes[a]]
    limit = IN_TOWN_MAX_DETOUR * math.hypot(bx - ax, by - ay) + 1.0
    dist, prev = graph.shortest_paths(a, b, max_dist=limit)
    if b not in dist or dist[b] > limit:
        return None
    return [graph.nodes[n] for n in graph.path_to(prev, b)]


def _street_run(game_map, pts: list, current_year: int):
    """Street route through the lattice points of an in-town run (split into routable pieces)."""
    out = []
    piece_start = 0
    k = 1
    while k < len(pts):
        sx, sy = pts[piece_start]
        last = k == len(pts) - 1
        nx_, ny_ = pts[k + 1] if not last else pts[k]
        if not last and math.hypot(nx_ - sx, ny_ - sy) <= STREET_RUN_PIECE_GRID:
            k += 1
            continue
        ex, ey = pts[k]
        leg = find_ai_street_route(game_map, sx, sy, ex, ey, current_year, max_snap_grid=1.0)
        if not leg:
            leg = _town_street_path(game_map, sx, sy, ex, ey, current_year)
        if not leg:
            return None
        leg = [(float(x), float(y)) for x, y in leg]
        if out and math.hypot(leg[0][0] - out[-1][0], leg[0][1] - out[-1][1]) < 1e-6:
            leg = leg[1:]
        out.extend(leg)
        piece_start = k
        k += 1
    return out


def find_ai_commuter_route(
    game_map, ax: float, ay: float, bx: float, by: float, current_year: int,
    *, time_budget_sec: float = DEFAULT_TIME_BUDGET_SEC,
) -> list:
    """Grid polyline from A to B for a commuter rail line ([] when none obeys the rules, or
    none was found within ``time_budget_sec``)."""
    import time
    ax, ay, bx, by = float(ax), float(ay), float(bx), float(by)
    span = math.hypot(bx - ax, by - ay)
    if span <= 0:
        return []
    mx, my = grid_metric_scale(game_map)
    sx, sy = LATTICE_STEP_M / mx, LATTICE_STEP_M / my
    margin = max(0.25 * span, 3000.0 / min(mx, my))
    x0, x1 = min(ax, bx) - margin, max(ax, bx) + margin
    y0, y1 = min(ay, by) - margin, max(ay, by) + margin
    w = max(0, int(getattr(game_map, 'width', 0) or 0))
    h = max(0, int(getattr(game_map, 'height', 0) or 0))
    if w and h:
        x0, x1 = max(0.0, x0), min(float(w), x1)
        y0, y1 = max(0.0, y0), min(float(h), y1)
    checker = _Checker(game_map, current_year, (x0, y0, x1, y1))
    # (loading the area's streets, once per area, does not count against the search)
    give_up_at = ai_clock.now() + max(1.0, float(time_budget_sec))
    ni, nj = int((x1 - x0) / sx) + 1, int((y1 - y0) / sy) + 1

    def node_xy(n):
        if n == 'A':
            return ax, ay
        if n == 'B':
            return bx, by
        return x0 + n[0] * sx, y0 + n[1] * sy

    def near_nodes(x, y):
        ci, cj = int(round((x - x0) / sx)), int(round((y - y0) / sy))
        return [(i, j) for i in range(ci - 1, ci + 2) for j in range(cj - 1, cj + 2)
                if 0 <= i < ni and 0 <= j < nj]

    goal_links = set(near_nodes(bx, by))
    moves = [(1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1),
             (2, 1), (1, 2), (-1, 2), (-2, 1), (-2, -1), (-1, -2), (1, -2), (2, -1)]
    limit = IN_TOWN_COST_FACTOR * (MAX_DETOUR * span + 1.0)   # (cost; the length is checked when done)
    edge_cache = {}
    wet_at = {}

    def wet(n):
        # Water looked up once per lattice point (the water mask is slow); steps use their ends.
        if n not in wet_at:
            wet_at[n] = 1.0 if checker.terrain.in_water(*node_xy(n)) else 0.0
        return wet_at[n]

    def edge_key(u, v):
        return (u, v) if str(u) < str(v) else (v, u)

    def step(u, v):
        known = edge_cache.get((u, v))
        if known is not None:
            return known
        key = edge_key(u, v)
        if key not in edge_cache:
            (uxx, uyy), (vxx, vyy) = node_xy(u), node_xy(v)
            edge_cache[key] = checker.step(uxx, uyy, vxx, vyy, wet=(wet(u) + wet(v)) / 2.0)
        return edge_cache[key]

    def heur(n):
        x, y = node_xy(n)
        return HEURISTIC_WEIGHT * math.hypot(bx - x, by - y)

    def search():
        g = {'A': 0.0}
        prev = {}
        heap = [(heur('A'), 0.0, 'A')]
        done = set()
        while heap:
            _f, cost, u = heapq.heappop(heap)
            if u in done:
                continue
            done.add(u)
            if len(done) % 256 == 0 and ai_clock.now() > give_up_at:
                return None
            if u == 'B':
                break
            if cost > limit:
                continue
            if u == 'A':
                nbrs = near_nodes(ax, ay)
            else:
                nbrs = [(u[0] + di, u[1] + dj) for di, dj in moves]
                nbrs = [v for v in nbrs if 0 <= v[0] < ni and 0 <= v[1] < nj]
                if u in goal_links:
                    nbrs.append('B')
            for v in nbrs:
                if v in done or v in blocked_nodes:
                    continue
                st = step(u, v)
                if st is None:
                    continue
                nc = cost + st[0]
                if nc < g.get(v, float('inf')):
                    g[v] = nc
                    prev[v] = (u, st[1])
                    heapq.heappush(heap, (nc + heur(v), nc, v))
        if 'B' not in prev:
            return None
        nodes = ['B']
        kinds = []
        while nodes[-1] in prev:
            u, in_town = prev[nodes[-1]]
            kinds.append(in_town)
            nodes.append(u)
        nodes.reverse()
        kinds.reverse()
        return nodes, kinds

    def block_around(x, y):
        for n in near_nodes(x, y):
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    blocked_nodes.add((n[0] + di, n[1] + dj))

    def straight(pts, costs):
        """The open-country points of a stretch with as few corners as the rules allow: each section
        as long as a straight one passes the checks and costs no more than the steps it replaces."""
        out, i = [pts[0]], 0
        while i < len(pts) - 1:
            goes = i + 1
            for k in STRAIGHT_STEPS:
                j = i + k
                if j >= len(pts):
                    if i + 1 >= len(pts) - 1 or k // 2 >= len(pts) - 1 - i:
                        continue
                    j = len(pts) - 1   # (all the rest)
                st = checker.step(*pts[i], *pts[j])
                if st is not None and not st[1] and st[0] <= 1.05 * sum(costs[i:j]):
                    goes = j
                    break
            out.append(pts[goes])
            i = goes
        return out

    blocked_nodes = set()
    for _attempt in range(MAX_SEARCH_ATTEMPTS):
        if ai_clock.now() > give_up_at:
            return []
        found = search()
        if found is None:
            return []
        nodes, kinds = found
        pts = [node_xy(n) for n in nodes]
        route = [pts[0]]
        k = 0
        failed_run = None
        while k < len(kinds):
            if not kinds[k]:
                open_end = k
                while open_end < len(kinds) and not kinds[open_end]:
                    open_end += 1
                route.extend(straight(pts[k:open_end + 1],
                                      [step(nodes[i], nodes[i + 1])[0] for i in range(k, open_end)])[1:])
                k = open_end
                continue
            run_end = k
            while run_end < len(kinds) and kinds[run_end]:
                run_end += 1
            streets = _street_run(game_map, pts[k:run_end + 1], current_year)
            if not streets:
                failed_run = (k, run_end)
                break
            # The open-country step before the run now ends where the streets begin.
            route[-1] = streets[0]
            route.extend(streets[1:])
            k = run_end
        if failed_run is not None:
            # No street route through that stretch: search again around it.
            for n in nodes[failed_run[0]:failed_run[1] + 1]:
                if n not in ('A', 'B'):
                    block_around(*node_xy(n))
            continue
        out = _finished_route(route, game_map, mx, my)
        if len(out) < 2:
            return []
        bad = commuter_route_violations(game_map, out, current_year)
        if bad and ai_clock.now() < give_up_at:
            # A section that breaks the rules (often where streets were joined on) follows the
            # streets instead, when they join its ends.
            repaired = _with_street_sections(out, bad, game_map, current_year)
            if repaired is not None:
                repaired = _finished_route(repaired, game_map, mx, my)
                if len(repaired) >= 2:
                    out = repaired
                    bad = commuter_route_violations(game_map, out, current_year)
        tight = _tight_train_corner(out, game_map)
        if tight is not None:
            bad = list(bad) + [(max(0, tight - 1), 'turns too sharply for trains')]
        if bad:
            # A section changed where streets were joined on (or merged with its neighbour) breaks
            # a rule: search again around it.
            for i, _reason in bad:
                (x1, y1), (x2, y2) = out[i], out[i + 1]
                for t in (0.0, 0.5, 1.0):
                    block_around(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)
            continue
        if _doubles_back(game_map, out):
            return []
        if sum(math.dist(p, q) for p, q in zip(out, out[1:])) > MAX_DETOUR * span + 1.0:
            return []
        curved = _with_curves(out, checker.roads)
        if len(curved) > len(out) and not commuter_route_violations(game_map, curved, current_year) \
                and _tight_train_corner(curved, game_map) is None and not _doubles_back(game_map, curved):
            return curved
        return out
    return []


SHORE_SAMPLE_M = 15.0      # spacing of the water samples that find the shores along a section
SHORE_MIN_SECTION_M = 80.0  # shorter sections are not split


def split_at_shores(game_map, route: list, current_year: int) -> list:
    """The route with a point on the land at each shore its sections cross, so that only what is
    under water has to be a tunnel, not the whole straight section."""
    pts = [(float(p[0]), float(p[1])) for p in route]
    mx, my = grid_metric_scale(game_map)
    terrain = _Terrain(game_map)
    out = pts[:1]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        length = math.hypot((x2 - x1) * mx, (y2 - y1) * my)
        stops = []
        if length >= SHORE_MIN_SECTION_M:
            n = int(math.ceil(length / SHORE_SAMPLE_M))
            wet = [bool(terrain.in_water(x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n)) for k in range(n + 1)]
            k = 0
            while k <= n:
                if not wet[k]:
                    k += 1
                    continue
                end = k
                # (islets and piers narrower than a few samples do not end the tunnel)
                while end < n and any(wet[end + 1:end + 5]):
                    end += 1
                stops += [j for j in (k - 2, end + 2) if 2 <= j <= n - 2]
                k = end + 1
        parts = [(x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n) for k in sorted(set(stops))]
        if parts and commuter_route_violations(game_map, [(x1, y1), *parts, (x2, y2)], current_year):
            parts = []      # (judged piece by piece it would break the rules)
        out += parts + [(x2, y2)]
    return out


def join_commuter_routes(game_map, legs: list, current_year: int) -> list:
    """One commuter rail route through all the ``legs`` (each ends where the next begins), or []
    when they cannot be joined within the rules."""
    mx, my = grid_metric_scale(game_map)
    out = _finished_route([p for leg in legs for p in leg], game_map, mx, my)
    if (len(out) < 2 or commuter_route_violations(game_map, out, current_year)
            or _tight_train_corner(out, game_map) is not None or _doubles_back(game_map, out)):
        return []
    return out


def _with_curves(pts: list, roads) -> list:
    """The route with its corners between long open-country sections drawn as smooth curves."""
    mx, my = roads.mx, roads.my
    metres = [math.hypot((q[0] - p[0]) * mx, (q[1] - p[1]) * my) for p, q in zip(pts, pts[1:])]
    is_open = [m >= CURVE_MIN_LEG_M and not roads.on_street(*p, *q) for m, p, q in zip(metres, pts, pts[1:])]
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        if not (is_open[i - 1] and is_open[i]):
            out.append(pts[i])
            continue
        f1, f2 = (min(0.45, CURVE_TANGENT_M / m) for m in (metres[i - 1], metres[i]))
        ax, ay, bx, by = x1 + (x0 - x1) * f1, y1 + (y0 - y1) * f1, x1 + (x2 - x1) * f2, y1 + (y2 - y1) * f2
        for k in range(CURVE_POINTS + 1):
            t = k / CURVE_POINTS
            out.append((round((1 - t) ** 2 * ax + 2 * t * (1 - t) * x1 + t * t * bx, 6),
                        round((1 - t) ** 2 * ay + 2 * t * (1 - t) * y1 + t * t * by, 6)))
    out.append(pts[-1])
    return out


REPAIR_SNAP_GRID = 0.2   # a street repair may start and end this far from the section's ends


def _with_street_sections(pts: list, bad: list, game_map, current_year: int):
    """The route with each rule-breaking section replaced by a street route between its ends
    (None when no section could be)."""
    pts = list(pts)
    changed = False
    for i in sorted({i for i, _reason in bad}, reverse=True):
        (ax_, ay_), (bx_, by_) = pts[i], pts[i + 1]
        try:
            leg = find_ai_street_route(game_map, ax_, ay_, bx_, by_, current_year,
                                       max_snap_grid=REPAIR_SNAP_GRID)
        except Exception:
            leg = None
        if not leg or len(leg) < 2:
            continue
        pts[i + 1:i + 1] = [(float(x), float(y)) for x, y in leg]
        changed = True
    return pts if changed else None


def _finished_route(route: list, game_map, mx: float, my: float) -> list:
    """The searched route as a line: straight runs of steps become single sections, and small
    loops, spikes and overlaps left where streets join straight sections are cut out."""
    out = []
    for p in route:
        q = (round(float(p[0]), 6), round(float(p[1]), 6))
        if out and math.hypot(q[0] - out[-1][0], q[1] - out[-1][1]) <= 1e-6:
            continue
        if len(out) >= 2:
            (pxa, pya), (pxb, pyb) = out[-2], out[-1]
            cross = (pxb - pxa) * (q[1] - pyb) - (pyb - pya) * (q[0] - pxb)
            dot = (pxb - pxa) * (q[0] - pxb) + (pyb - pya) * (q[1] - pyb)
            if abs(cross) < 1e-9 and dot > 0:
                out[-1] = q
                continue
        out.append(q)
    # Street jogs of a few metres read as the line overlapping itself: points this close to the
    # one before are dropped, unless that would swing the section after them off its street.
    def swing_m(p, q, r):
        """Metres from q to the straight line from p to r."""
        ax_, ay_, bx_, by_ = (r[0] - p[0]) * mx, (r[1] - p[1]) * my, (q[0] - p[0]) * mx, (q[1] - p[1]) * my
        return abs(ax_ * by_ - ay_ * bx_) / max(1e-9, math.hypot(ax_, ay_))

    thinned = out[:1]
    for q, after in zip(out[1:-1], out[2:]):
        gap = math.hypot((q[0] - thinned[-1][0]) * mx, (q[1] - thinned[-1][1]) * my)
        if gap >= MIN_POINT_GAP_M or swing_m(thinned[-1], q, after) > MAX_POINT_SWING_M:
            thinned.append(q)
    if len(out) > 1:
        # (an end this close to the last corner: the line ends at the corner)
        if len(thinned) < 2 or math.hypot((out[-1][0] - thinned[-1][0]) * mx,
                                          (out[-1][1] - thinned[-1][1]) * my) >= MIN_POINT_GAP_M:
            thinned.append(out[-1])
    out = _without_loops_and_spikes(thinned, mx, my)
    out = _without_self_overlaps(out, game_map, mx, my)
    return _eased_for_trains(out, game_map)


def _tight_train_corner(pts: list, game_map):
    """Index of the first corner sharper than AI train routes take (AI planning only:
    MAX_TRAIN_ROUTE_TURN_DEGREES; there is no building rule on turns), or None."""
    from game_presets import MAX_TRAIN_ROUTE_TURN_DEGREES, ROUTE_TURN_CHECK_MIN_SEGMENT_GRID
    from map_preset_utils import route_turn_angle_degrees
    from operations import _route_corner_borders_water_crossing
    for i in range(1, len(pts) - 1):
        l1 = math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        l2 = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        if l1 < ROUTE_TURN_CHECK_MIN_SEGMENT_GRID or l2 < ROUTE_TURN_CHECK_MIN_SEGMENT_GRID:
            continue
        angle = route_turn_angle_degrees(pts[i - 1], pts[i], pts[i + 1])
        if angle <= 8.0:
            continue
        if angle <= MAX_TRAIN_ROUTE_TURN_DEGREES:
            continue
        if _route_corner_borders_water_crossing(game_map, pts, i):
            continue
        return i
    return None


EASE_SHORT_LEG_GRID = 0.08   # a tight corner with a leg this short loses its corner point
EASE_CHAMFER_GRID = 0.06     # otherwise the corner is cut this far back along each leg


def _eased_for_trains(pts: list, game_map) -> list:
    """Ease corners where streets turn more sharply than trains may: drop the corner point
    when a leg is short (the line cuts the corner), else cut the corner back along both legs."""
    pts = [tuple(p) for p in pts]
    for _ in range(4 * len(pts) + 10):
        i = _tight_train_corner(pts, game_map)
        if i is None:
            break
        (x0, y0), (x1, y1), (x2, y2) = pts[i - 1], pts[i], pts[i + 1]
        l1, l2 = math.hypot(x1 - x0, y1 - y0), math.hypot(x2 - x1, y2 - y1)
        if min(l1, l2) <= EASE_SHORT_LEG_GRID:
            del pts[i]
            continue
        f1, f2 = min(0.45, EASE_CHAMFER_GRID / l1), min(0.45, EASE_CHAMFER_GRID / l2)
        pts[i:i + 1] = [(x1 + (x0 - x1) * f1, y1 + (y0 - y1) * f1),
                        (x1 + (x2 - x1) * f2, y1 + (y2 - y1) * f2)]
    return pts


MIN_POINT_GAP_M = 25.0
MAX_POINT_SWING_M = 3.0


def _reverse_corridor_pair(pts: list, tolerance: float):
    """(i, j) for the first two sections i < j that run opposite ways along the same corridor,
    by the test map_preset_utils.polyline_has_reverse_corridor applies, or None."""
    from map_preset_utils import _point_to_segment_distance
    tol = max(float(tolerance), 1e-6)
    corridor_tol = max(tol * 4.0, 0.06)
    segs = []
    for i in range(len(pts) - 1):
        (ax_, ay_), (bx_, by_) = pts[i], pts[i + 1]
        length = math.hypot(bx_ - ax_, by_ - ay_)
        if length >= tol * 0.25:
            segs.append((i, ((bx_ - ax_) / length, (by_ - ay_) / length), (ax_, ay_), (bx_, by_)))
    for k, (i, di, a_i, b_i) in enumerate(segs):
        mid_i = ((a_i[0] + b_i[0]) * 0.5, (a_i[1] + b_i[1]) * 0.5)
        for j, dj, a_j, b_j in segs[k + 1:]:
            if di[0] * dj[0] + di[1] * dj[1] > -0.65:
                continue
            mid_j = ((a_j[0] + b_j[0]) * 0.5, (a_j[1] + b_j[1]) * 0.5)
            if math.hypot(mid_j[0] - mid_i[0], mid_j[1] - mid_i[1]) > corridor_tol:
                continue
            if min(_point_to_segment_distance(a_i[0], a_i[1], a_j[0], a_j[1], b_j[0], b_j[1]),
                   _point_to_segment_distance(b_i[0], b_i[1], a_j[0], a_j[1], b_j[0], b_j[1])) <= corridor_tol:
                return i, j
    return None


OVERLAP_CUT_M = 120.0   # an overlap is cut out when its two sides come this close (or closer)


def _without_self_overlaps(pts: list, game_map, mx: float, my: float) -> list:
    """Where the route comes back within OVERLAP_CUT_M of a section it already ran (a street
    followed out and back where it joins a straight section), skip what lies between."""
    from map_preset_utils import ai_grid_polyline_overlap_tolerance, polyline_has_self_overlap
    tol = ai_grid_polyline_overlap_tolerance(game_map)
    pts = list(pts)

    def seg_dist_m(px, py, ax_, ay_, bx_, by_):
        vx, vy = (bx_ - ax_) * mx, (by_ - ay_) * my
        wx, wy = (px - ax_) * mx, (py - ay_) * my
        ll = vx * vx + vy * vy
        t = 0.0 if ll <= 0 else max(0.0, min(1.0, (wx * vx + wy * vy) / ll))
        return math.hypot(wx - t * vx, wy - t * vy)

    for _ in range(40):
        if len(pts) < 3 or not polyline_has_self_overlap(pts, tolerance=tol):
            break
        # Metres along the route to each point: an out-and-back runs far to return close by.
        along = [0.0]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            along.append(along[-1] + math.hypot((x2 - x1) * mx, (y2 - y1) * my))
        cut = None
        pair = _reverse_corridor_pair(pts, tol)
        if pair is not None:
            i, j = pair   # (segments i and j run opposite ways side by side: keep i's start, j's end)
            if not (i == 0 and j + 1 == len(pts) - 1):
                pts = pts[:i + 1] + pts[j + 1:]
                pts = _without_loops_and_spikes(pts, mx, my)
                continue
        for j in range(2, len(pts)):
            for i in range(0, j - 1):
                (ax_, ay_), (bx_, by_) = pts[i], pts[i + 1]
                gap = seg_dist_m(pts[j][0], pts[j][1], ax_, ay_, bx_, by_)
                if gap <= OVERLAP_CUT_M and along[j] - along[i + 1] >= 3.0 * max(gap, OVERLAP_CUT_M / 2.0):
                    cut = (i, j)
                    break
            if cut:
                break
        if cut is None:
            break
        i, j = cut
        if i == 0 and j == len(pts) - 1:
            break   # (the whole route: nothing sensible to cut)
        pts = pts[:i + 1] + pts[j:]
        pts = _without_loops_and_spikes(pts, mx, my)
    return pts


LOOP_CLOSE_M = 30.0        # the route coming back this close to an earlier point closes a loop
SPIKE_TURN_DEGREES = 150.0  # sharper turns are spikes where streets and straight sections meet


def _without_loops_and_spikes(pts: list, mx: float, my: float) -> list:
    """Cut small loops and back-and-forth spikes left where straight sections join streets."""
    pts = list(pts)
    changed = True
    while changed and len(pts) > 2:
        changed = False
        # Loops: a later point back near an earlier one; keep the route without what lies between.
        for i in range(len(pts)):
            for j in range(len(pts) - 1, i + 1, -1):
                if math.hypot((pts[j][0] - pts[i][0]) * mx, (pts[j][1] - pts[i][1]) * my) <= LOOP_CLOSE_M:
                    pts = pts[:i + 1] + pts[j + 1:]
                    changed = True
                    break
            if changed:
                break
        if changed:
            continue
        for k in range(1, len(pts) - 1):
            (ax_, ay_), (bx_, by_), (cx_, cy_) = pts[k - 1], pts[k], pts[k + 1]
            v1 = ((bx_ - ax_) * mx, (by_ - ay_) * my)
            v2 = ((cx_ - bx_) * mx, (cy_ - by_) * my)
            n1, n2 = math.hypot(*v1), math.hypot(*v2)
            if n1 <= 0 or n2 <= 0:
                del pts[k]
                changed = True
                break
            cos_turn = (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)
            if math.degrees(math.acos(max(-1.0, min(1.0, cos_turn)))) >= SPIKE_TURN_DEGREES:
                del pts[k]
                changed = True
                break
    return pts


def _doubles_back(game_map, pts: list) -> bool:
    """The game's own checks for AI lines that overlap, cross or double back on themselves."""
    try:
        from operations import _ai_route_has_backtracking, _require_ai_route_not_returning, ai_plan_checks

        class _AI:
            is_ai = True

        with ai_plan_checks():
            _require_ai_route_not_returning(_AI(), pts, game_map)
        return bool(_ai_route_has_backtracking(pts, game_map))
    except ValueError:
        return True
    except Exception:
        return False


def commuter_route_violations(game_map, route_points: list, current_year: int) -> list[tuple[int, str]]:
    """Sections of a commuter rail route breaking its rules, as (segment index, reason)."""
    pts = [(float(p[0]), float(p[1])) for p in (route_points or [])]
    if len(pts) < 2:
        return []
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    checker = _Checker(game_map, current_year, (min(xs) - 0.5, min(ys) - 0.5, max(xs) + 0.5, max(ys) + 0.5))
    roads, terrain = checker.roads, checker.terrain
    out = []
    max_water = MAX_WATER_RUN_MILES / _miles_per_grid(game_map)
    water_run = 0.0
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        if roads.segs and roads.on_street(x1, y1, x2, y2):
            water_run = 0.0
            continue
        short = math.hypot((x2 - x1) * roads.mx, (y2 - y1) * roads.my) < CORNER_CUT_MAX_M
        if not short and _built_up(roads, roads.crossings_m(x1, y1, x2, y2), x1, y1, x2, y2):
            out.append((i, "cuts straight through a built-up street grid"))
            continue
        if terrain.crosses_high_ground(x1, y1, x2, y2):
            out.append((i, "crosses high ground"))
            continue
        # Water: measure the stretch over water, carried across consecutive sections.
        for (sx_, sy_), (ex_, ey_) in zip(terrain._samples(x1, y1, x2, y2), terrain._samples(x1, y1, x2, y2)[1:]):
            if terrain.in_water((sx_ + ex_) / 2.0, (sy_ + ey_) / 2.0):
                water_run += math.hypot(ex_ - sx_, ey_ - sy_)
                if water_run > max_water:
                    out.append((i, "runs over water instead of crossing it"))
                    break
            else:
                water_run = 0.0
    return out


def commuter_route_rule_error(game_map, route_points: list, current_year: int, *, segments: tuple | None = None) -> str | None:
    """Readable rule violation for a commuter rail route, or None when it complies."""
    bad = commuter_route_violations(game_map, route_points, current_year)
    if segments is not None:
        lo, hi = segments
        bad = [(i, r) for i, r in bad if lo <= i < hi]
    if not bad:
        return None
    idx, reason = bad[0]
    return (
        "Commuter rail may run straight between towns, but not through built-up street grids, "
        f"over high ground or along water. Segment {idx + 1} {reason} ({len(bad)} bad segment(s))."
    )

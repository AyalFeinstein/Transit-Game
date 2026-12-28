"""Street-graph routing and validation for AI-built lines on OSM road presets.

Rules for AI land lines (ferries are exempt and never come through here):

* The route follows OSM street polylines.
* Moving from one polyline to another may use a short connector of at most
  ``MAX_CONNECTOR_M`` metres.
* A longer off-street segment is allowed only as a water crossing, and it must
  land on (snap to) a street on the far shore.

The road data merges same-named streets into one "polyline", which leaves bogus jump
segments (hundreds of metres to tens of kilometres) between unrelated ways.  Segments
longer than ``MAX_STREET_SEGMENT_M`` are therefore not treated as streets.
"""
from __future__ import annotations

import heapq
import math
import re

import numpy as np
from collections import OrderedDict

MAX_CONNECTOR_M = 10.0          # longest off-street link between two polylines
MAX_STREET_SEGMENT_M = 250.0    # longer "segments" are data jumps, not streets
ON_STREET_TOLERANCE_M = 5.0     # a sampled route point this close to a street is on it
SIMPLIFY_TOLERANCE_M = 1.5      # collinear-vertex removal tolerance for returned routes
MAX_ROUTE_SPAN_GRID = 12.0       # longer requests are refused (graph too large to build per query)
MAX_WATER_CROSSING_GRID = 8.0   # longest single water chord (grid units)
WATER_CROSSING_COST_FACTOR = 3.0
CONNECTOR_PENALTY_GRID = 0.02
MAX_DETOUR = 1.8               # longest street route considered, relative to the straight line
MIN_ROUTABLE_COMPONENT = 150    # vertices; smaller networks are isolated scraps
MIN_WATER_FRACTION = 0.4        # share of an off-street chord that must be over water
MAX_BRIDGE_SPAN_M = 3000.0      # a bridge or tunnel segment this long can still be a real span
BRIDGE_CROSSING_MATCH_M = 600.0  # a long bridge segment must lie this close to an open crossing
_BRIDGE_NAME_RE = re.compile(r'(?:^|[_\s])(?:bridge|tunnel)(?:[_\s]|$)', re.IGNORECASE)
_SEG_HASH_M = 30.0
_GRAPH_CACHE_MAX = 3
_GRAPH_CACHE: "OrderedDict[tuple, StreetGraph]" = OrderedDict()


class _NoRoads:
    """Stand-in for maps without street data: plain bounds-based geometry, no roads."""
    _CELL_SIZE = 0.02
    _ROAD_SPATIAL_INDEX = None

    @staticmethod
    def _get_bounds(game_map, bounds=None):
        if bounds is not None:
            return bounds
        from map_preset_loader import get_map_bounds
        return get_map_bounds(getattr(game_map, 'map_preset_name', None)) or {}

    @staticmethod
    def _grid_to_latlon(x, y, game_map, bounds=None):
        b = _NoRoads._get_bounds(game_map, bounds)
        w, h = max(1, game_map.width), max(1, game_map.height)
        return (b['min_lat'] + (y / h) * (b['max_lat'] - b['min_lat']),
                b['min_lon'] + (x / w) * (b['max_lon'] - b['min_lon']))

    @staticmethod
    def _build_road_spatial_index(game_map, year=None):
        return None

    @staticmethod
    def get_all_roads():
        return {}


def _road_utils(game_map):
    """The street-data module of the map's preset (see map_preset_loader.get_preset_road_utils)."""
    from map_preset_loader import get_preset_road_utils
    return get_preset_road_utils(game_map) or _NoRoads


def grid_metric_scale(game_map, bounds=None) -> tuple[float, float]:
    """Metres per grid unit along x and y."""
    ru = _road_utils(game_map)
    b = ru._get_bounds(game_map, bounds)
    w = max(1, game_map.width)
    h = max(1, game_map.height)
    mid_lat = math.radians((b['min_lat'] + b['max_lat']) / 2.0)
    mx = (b['max_lon'] - b['min_lon']) * 111_320.0 * math.cos(mid_lat) / w
    my = (b['max_lat'] - b['min_lat']) * 110_574.0 / h
    return (mx or 1.0, my or 1.0)


class _Places:
    """Points (n x 2) sorted by the ``tol``-wide cells they lie in, to find those near others at once."""

    def __init__(self, places: np.ndarray, tol: float, around: np.ndarray = None):
        """``around``: only the places near these points will be asked for."""
        self.tol = tol
        self.numbers = np.arange(len(places))
        if around is not None and len(around) and len(places):
            low, high = around.min(axis=0) - 2 * tol, around.max(axis=0) + 2 * tol
            self.numbers = np.flatnonzero(((places >= low) & (places <= high)).all(axis=1))
            places = places[self.numbers]
        if not len(places):
            self.keys = np.zeros(0, dtype=np.int64)
            return
        cells = np.floor_divide(places, tol).astype(np.int64)
        self.corner = cells.min(axis=0) - 2
        self.wide = int(cells[:, 1].max() - self.corner[1]) + 4
        keys = (cells[:, 0] - self.corner[0]) * self.wide + cells[:, 1] - self.corner[1]
        order = np.argsort(keys, kind='stable')
        self.keys, self.numbers, self.places = keys[order], self.numbers[order], places[order]

    def near(self, points: np.ndarray) -> tuple:
        """Which places lie within ``tol`` of which of ``points``: (point numbers, place numbers,
        which of the 3 x 3 cells around the point the place is in, 0-8)."""
        none = np.zeros(0, dtype=np.int64)
        if not len(points) or not len(self.keys):
            return none, none, none
        cells = np.floor_divide(points, self.tol).astype(np.int64) - self.corner
        x, y = cells[:, 0], cells[:, 1]
        inside = np.flatnonzero((y >= 1) & (y < self.wide - 1) & (x >= 0))
        out = []
        for column in range(3):      # (the three cells of a column follow each other in the order)
            key = (x[inside] + column - 1) * self.wide + y[inside]
            first = np.searchsorted(self.keys, key - 1, side='left')
            many = np.searchsorted(self.keys, key + 1, side='right') - first
            who = np.repeat(inside, many)
            if not who.size:
                continue
            which = np.arange(who.size) - np.repeat(np.cumsum(many) - many, many) + np.repeat(first, many)
            gap = self.places[which] - points[who]
            close = np.flatnonzero(gap[:, 0] ** 2 + gap[:, 1] ** 2 <= self.tol * self.tol)
            who, which = who[close], which[close]
            row = self.keys[which] - ((x[who] + column - 1) * self.wide + y[who]) + 1
            out.append((who, self.numbers[which], column * 3 + row))
        return tuple(np.concatenate(part) for part in zip(*out)) if out else (none, none, none)


class StreetGraph:
    """Street network in grid coordinates, grown incrementally one spatial-index cell at a time."""

    def __init__(self, mx: float, my: float):
        self.mx = mx
        self.my = my
        self.year = None        # (dated streets) the year its streets are those of
        self.index = None       # the spatial index they came from
        self.nodes: list[tuple[float, float]] = []
        self.adj: list[list[tuple[int, float]]] = []
        self._node_ids: dict[tuple[int, int], int] = {}
        self._node_hash: dict[tuple[int, int], list[int]] = {}
        self._seg_hash: dict[tuple[int, int], list[tuple[int, int]]] = {}
        self._street_pairs: set[tuple[int, int]] = set()
        self._linked: set[tuple[int, int]] = set()
        self._new_nodes: list[int] = []
        self._new_pairs: list[tuple[int, int]] = []
        self._comp = None
        # Connected components kept up to date as edges are added (union-find): the graph
        # only ever grows, and recomputing them over the whole graph after every growth step
        # was a large share of AI route time.
        self._uf_parent: list[int] = []
        self._uf_size: list[int] = []
        self.loaded_cells: set[tuple[int, int]] = set()
        self.loaded_segments: set[tuple[int, int]] = set()
        self._seg_pairs: dict[tuple[int, int], tuple[int, int]] = {}  # (road id, index) -> pair
        self._recheck_pairs: list[tuple[int, int]] = []
        self._spans: set[tuple[int, int]] = set()   # long bridge/tunnel spans (no junctions along them)

    # -- construction -------------------------------------------------------
    def _dist_m(self, ax, ay, bx, by) -> float:
        return math.hypot((bx - ax) * self.mx, (by - ay) * self.my)

    def _node(self, x: float, y: float) -> int:
        key = (int(round(x * self.mx * 2.0)), int(round(y * self.my * 2.0)))  # 0.5 m
        nid = self._node_ids.get(key)
        if nid is None:
            nid = self._new_node(x, y, key, (int(x * self.mx // MAX_CONNECTOR_M), int(y * self.my // MAX_CONNECTOR_M)))
        return nid

    def _new_node(self, x: float, y: float, key: tuple, cell: tuple) -> int:
        nid = len(self.nodes)
        self._node_ids[key] = nid
        self.nodes.append((x, y))
        self.adj.append([])
        self._uf_parent.append(nid)
        self._uf_size.append(1)
        self._node_hash.setdefault(cell, []).append(nid)
        self._new_nodes.append(nid)
        return nid

    def _add_edge(self, a: int, b: int, extra: float = 0.0) -> None:
        ax, ay = self.nodes[a]
        bx, by = self.nodes[b]
        w = math.hypot(bx - ax, by - ay) + extra
        self.adj[a].append((b, w))
        self.adj[b].append((a, w))
        ra, rb = self._uf_find(a), self._uf_find(b)
        if ra != rb:
            if self._uf_size[ra] < self._uf_size[rb]:
                ra, rb = rb, ra
            self._uf_parent[rb] = ra
            self._uf_size[ra] += self._uf_size[rb]

    def _uf_find(self, u: int) -> int:
        parent = self._uf_parent
        root = u
        while parent[root] != root:
            root = parent[root]
        while parent[u] != root:  # path compression
            parent[u], u = root, parent[u]
        return root

    def component_size(self, nid: int) -> int:
        """Number of vertices connected to ``nid`` (isolated street scraps are small)."""
        return self._uf_size[self._uf_find(nid)]

    def _add_street_pair(self, a: int, b: int) -> tuple[int, int] | None:
        if a == b:
            return None
        pair = (a, b) if a < b else (b, a)
        if pair in self._street_pairs:
            return None
        self._street_pairs.add(pair)
        self._add_edge(a, b)
        self._hash_segment(pair)
        return pair

    def add_street_segment(self, x1, y1, x2, y2) -> tuple[int, int] | None:
        length_m = self._dist_m(x1, y1, x2, y2)
        if length_m <= 0.0 or length_m > MAX_STREET_SEGMENT_M:
            return
        pair = self._add_street_pair(self._node(x1, y1), self._node(x2, y2))
        if pair is not None:
            self._new_pairs.append(pair)
        return pair

    def add_bridge_span(self, x1, y1, x2, y2) -> tuple[int, int] | None:
        """A bridge or tunnel segment longer than a street segment may be (see get_street_graph).
        Streets passing under or over it are not joined to it along the way, only at its ends."""
        pair = self._add_street_pair(self._node(x1, y1), self._node(x2, y2))
        if pair is not None:
            self._spans.add(pair)
        return pair

    def _hash_segment(self, pair: tuple[int, int]) -> None:
        (x1, y1), (x2, y2) = self.nodes[pair[0]], self.nodes[pair[1]]
        mx, my = self.mx, self.my
        cx1, cx2 = int(x1 * mx // _SEG_HASH_M), int(x2 * mx // _SEG_HASH_M)
        cy1, cy2 = int(y1 * my // _SEG_HASH_M), int(y2 * my // _SEG_HASH_M)
        cells = self._seg_hash
        if cx1 == cx2 and cy1 == cy2:
            cells.setdefault((cx1, cy1), []).append(pair)
            return
        if cx1 > cx2:
            cx1, cx2 = cx2, cx1
        if cy1 > cy2:
            cy1, cy2 = cy2, cy1
        for cx in range(cx1, cx2 + 1):
            for cy in range(cy1, cy2 + 1):
                cells.setdefault((cx, cy), []).append(pair)

    def _nodes_within(self, x: float, y: float, radius_m: float) -> list[tuple[float, int]]:
        hx = int(x * self.mx // MAX_CONNECTOR_M)
        hy = int(y * self.my // MAX_CONNECTOR_M)
        r = max(1, int(math.ceil(radius_m / MAX_CONNECTOR_M)))
        if r > 5:      # (a wide search: all the vertices at once)
            xy = self._node_array()
            gap_x, gap_y = np.abs(xy[:, 0] - x) * self.mx, np.abs(xy[:, 1] - y) * self.my
            box = np.flatnonzero((gap_x <= radius_m) & (gap_y <= radius_m))
            d = np.hypot(gap_x[box], gap_y[box])
            return [(d_, n) for d_, n in zip(d.tolist(), box.tolist()) if d_ <= radius_m]
        out = []
        for cx in range(hx - r, hx + r + 1):
            for cy in range(hy - r, hy + r + 1):
                for nid in self._node_hash.get((cx, cy), ()):
                    nx, ny = self.nodes[nid]
                    d = self._dist_m(x, y, nx, ny)
                    if d <= radius_m:
                        out.append((d, nid))
        return out

    def _segments_near(self, x: float, y: float, radius_m: float):
        """Street pairs whose hash cells are within radius_m of (x, y) (may include far ones)."""
        cx = int(x * self.mx // _SEG_HASH_M)
        cy = int(y * self.my // _SEG_HASH_M)
        r = max(1, int(math.ceil(radius_m / _SEG_HASH_M)))
        seen = set()
        for hx in range(cx - r, cx + r + 1):
            for hy in range(cy - r, cy + r + 1):
                for pair in self._seg_hash.get((hx, hy), ()):
                    if pair not in seen:
                        seen.add(pair)
                        yield pair

    def _node_array(self) -> np.ndarray:
        """The vertices as an (n, 2) array (grid units), extended with those added since."""
        known = self.__dict__.get('_node_xy')
        if known is None:
            known = np.zeros((0, 2))
        if len(known) < len(self.nodes):
            known = np.concatenate([known, np.array(self.nodes[len(known):], dtype=np.float64).reshape(-1, 2)])
            self._node_xy = known
        return known

    def _places(self, tol: float) -> _Places:
        """The vertices (metres) sorted for searches within ``tol``, until the graph grows."""
        known = self.__dict__.setdefault('_sorted_places', {})
        if tol not in known or known[tol][0] != len(self.nodes):
            known[tol] = (len(self.nodes), _Places(self._node_array() * (self.mx, self.my), tol))
        return known[tol][1]

    def streets_within(self, points, limit_m: float) -> np.ndarray:
        """For each of the grid points, whether a street segment lies within ``limit_m`` of it
        (distance_to_street_m for many points at once)."""
        at = np.asarray(points, dtype=np.float64).reshape(-1, 2) * (self.mx, self.my)
        out = np.zeros(len(at), dtype=bool)
        if not len(at):
            return out
        cells = np.floor_divide(at, _SEG_HASH_M).astype(np.int64)
        cells, of = np.unique(cells, axis=0, return_inverse=True)
        of = of.reshape(-1)
        r = max(1, int(math.ceil(limit_m / _SEG_HASH_M)))
        found, count, seg_hash = [], [], self._seg_hash
        for cx, cy in cells.tolist():
            pairs = set()
            for hx in range(cx - r, cx + r + 1):
                for hy in range(cy - r, cy + r + 1):
                    here = seg_hash.get((hx, hy))
                    if here:
                        pairs.update(here)
            found.extend(pairs)
            count.append(len(pairs))
        if not found:
            return out
        nodes = self.nodes
        seg = np.array([nodes[a] + nodes[b] for a, b in found], dtype=np.float64)
        ax, ay = seg[:, 0] * self.mx, seg[:, 1] * self.my
        dx, dy = seg[:, 2] * self.mx - ax, seg[:, 3] * self.my - ay
        den = dx * dx + dy * dy
        count = np.array(count)
        first = np.cumsum(count) - count
        # (every point with every segment of its cell's surroundings)
        many = count[of]
        who = np.repeat(np.arange(len(at)), many)
        which = np.arange(who.size) - np.repeat(np.cumsum(many) - many, many) + first[of[who]]
        px, py = at[who, 0] - ax[which], at[who, 1] - ay[which]
        t = np.clip((px * dx[which] + py * dy[which]) / np.where(den > 0, den, 1.0)[which], 0.0, 1.0)
        out[who[np.hypot(px - t * dx[which], py - t * dy[which]) <= limit_m]] = True
        return out

    def finalize(self) -> None:
        """Link the streets added since the last call to each other and to the existing graph.

        * a vertex within MAX_CONNECTOR_M of a segment's interior gets a junction there
          (T junctions / crossings that share no vertex);
        * vertices within MAX_CONNECTOR_M of each other get a connector edge.
        """
        nodes = self.nodes
        node_hash = self._node_hash
        mx, my = self.mx, self.my
        tol = MAX_CONNECTOR_M
        tol_sq = tol * tol
        new_pairs, self._new_pairs = self._new_pairs, []
        # Segments loaded earlier that also touch the newly loaded cells: their interior may
        # now have new vertices next to it, so sample them again too.
        recheck, self._recheck_pairs = self._recheck_pairs, []
        new_pairs = new_pairs + [p for p in recheck if p in self._street_pairs]
        # New segments: sample along them and add a junction wherever any vertex is close.
        ends = np.array([p for p in new_pairs if p not in self._spans], dtype=np.int64).reshape(-1, 2)
        if len(ends):
            xy = self._node_array()
            start, end = xy[ends[:, 0]], xy[ends[:, 1]]
            length_m = np.hypot((end[:, 0] - start[:, 0]) * mx, (end[:, 1] - start[:, 1]) * my)
            pieces = np.where(length_m > 2.0 * tol, length_m // tol, 1).astype(np.int64)
            of = np.repeat(np.arange(len(ends)), pieces - 1)
            k = np.arange(of.size) - np.repeat(np.cumsum(pieces - 1) - (pieces - 1), pieces - 1) + 1
            t = k / pieces[of]
            points = start[of] + (end[of] - start[of]) * t[:, None]
            points_m = points * (mx, my)
            near, vertex, _place = _Places(xy * (mx, my), tol, points_m).near(points_m)
            vertex_ok = (vertex != ends[of[near], 0]) & (vertex != ends[of[near], 1])
            hit = np.zeros(of.size, dtype=bool)
            hit[near[vertex_ok]] = True
            # Samples close to a junction that will be made may get one too, and so on.
            maybe, more = hit.copy(), np.flatnonzero(hit)
            every = _Places(points_m, tol + 1.0)
            while more.size:
                _other, beside, _place = every.near(points_m[more])
                fresh = np.unique(beside[~maybe[beside]])
                maybe[fresh] = True
                more = fresh
            chosen = np.flatnonzero(maybe)
            for (a, b), (px, py), sure in zip(ends[of[chosen]].tolist(), points[chosen].tolist(), hit[chosen].tolist()):
                if not sure:
                    pxm, pym = px * mx, py * my
                    hx, hy = int(pxm // tol), int(pym // tol)
                    if not any(
                            nid != a and nid != b
                            and (nodes[nid][0] * mx - pxm) ** 2 + (nodes[nid][1] * my - pym) ** 2 <= tol_sq
                            for cx in (hx - 1, hx, hx + 1) for cy in (hy - 1, hy, hy + 1)
                            for nid in node_hash.get((cx, cy), ())):
                        continue
                p = self._node(px, py)
                if p not in (a, b):
                    self._add_street_pair(a, p)
                    self._add_street_pair(p, b)
        new_nodes, self._new_nodes = self._new_nodes, []
        # Vertex to vertex connectors for every vertex added in this batch.
        if new_nodes:
            new = np.array(new_nodes, dtype=np.int64)
            xy_m = self._node_array() * (mx, my)
            i, v, place = _Places(xy_m, tol, xy_m[new]).near(xy_m[new])
            apart = v != new[i]
            i, v, place = i[apart], v[apart], place[apart]
            order = np.lexsort((v, place, i))
            for u, v in zip(new[i[order]].tolist(), v[order].tolist()):
                pair = (u, v) if u < v else (v, u)
                if pair in self._street_pairs or pair in self._linked:
                    continue
                self._linked.add(pair)
                self._add_edge(u, v, CONNECTOR_PENALTY_GRID)
        self._comp = None

    # -- queries ------------------------------------------------------------
    def _components(self) -> tuple[list[int], list[int]]:
        """(component id per node, size per component); isolated street scraps get small sizes."""
        if self._comp is None:
            comp = [-1] * len(self.nodes)
            sizes = []
            adj = self.adj
            for seed in range(len(self.nodes)):
                if comp[seed] != -1:
                    continue
                cid = len(sizes)
                comp[seed] = cid
                stack = [seed]
                size = 0
                while stack:
                    u = stack.pop()
                    size += 1
                    for v, _w in adj[u]:
                        if comp[v] == -1:
                            comp[v] = cid
                            stack.append(v)
                sizes.append(size)
            self._comp = (comp, sizes)
        return self._comp

    def nearest_node(self, x: float, y: float, max_m: float, min_component: int = MIN_ROUTABLE_COMPONENT) -> int | None:
        """Nearest vertex that belongs to a usable street network (not an isolated scrap)."""
        radius = MAX_CONNECTOR_M * 4.0
        while True:
            for _d, nid in sorted(self._nodes_within(x, y, min(radius, max_m))):
                if self.component_size(nid) >= min_component:
                    return nid
            if radius >= max_m:
                return None
            radius *= 3.0

    def distance_to_street_m(self, x: float, y: float, limit_m: float) -> float:
        """Distance (metres) to the nearest street segment, or inf when farther than limit_m."""
        best = float('inf')
        px, py = x * self.mx, y * self.my
        nodes = self.nodes
        for a, b in self._segments_near(x, y, limit_m):
            (x1, y1), (x2, y2) = nodes[a], nodes[b]
            ax, ay, bx, by = x1 * self.mx, y1 * self.my, x2 * self.mx, y2 * self.my
            dx, dy = bx - ax, by - ay
            den = dx * dx + dy * dy
            t = 0.0 if den <= 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d < best:
                best = d
        return best if best <= limit_m else float('inf')

    def shortest_paths(
        self, source: int, target: int | None = None, max_dist: float | None = None,
        blocked: set | None = None, costly: set | None = None,
    ) -> tuple[dict, dict]:
        """Shortest distances from source. Stops early when target is settled or max_dist is
        exceeded. Vertices in ``blocked`` are never entered; streets between two vertices in ``costly``
        count AVOID_LINE_COST times their length.

        With a target this is A*: every edge costs at least its straight-line length (grid
        distance plus non-negative penalties), so the straight line to the target never
        overestimates and the path found is as short as Dijkstra's while far fewer vertices
        are visited. Without a target (or when the target cannot be reached) every vertex within
        max_dist is settled, with the same distances as Dijkstra."""
        dist = {source: 0.0}
        prev: dict[int, int] = {}
        done = set()
        adj = self.adj
        nodes = self.nodes
        push, hypot, far = heapq.heappush, math.hypot, float('inf')
        known = dist.get
        if target is not None:
            tx, ty = nodes[target]
        heap = [(0.0, 0.0, source)]
        while heap:
            _f, d, u = heapq.heappop(heap)
            if u in done:
                continue
            done.add(u)
            if u == target:
                break
            if max_dist is not None and d > max_dist:
                continue
            dear = bool(costly) and u in costly
            for v, w in adj[u]:
                nd = d + (w * AVOID_LINE_COST if dear and v in costly else w)
                if nd < known(v, far):
                    if blocked is not None and v in blocked:
                        continue
                    dist[v] = nd
                    prev[v] = u
                    if target is None:
                        push(heap, (nd, nd, v))
                    else:
                        x, y = nodes[v]
                        push(heap, (nd + hypot(x - tx, y - ty), nd, v))
        return dist, prev

    def path_to(self, prev: dict, node: int) -> list[int]:
        out = [node]
        while out[-1] in prev:
            out.append(prev[out[-1]])
        out.reverse()
        return out


def _cell_range_for_points(points, game_map, bounds, margin_cells: int = 1) -> tuple[int, int, int, int]:
    ru = _road_utils(game_map)
    lats, lons = [], []
    for x, y in points:
        lat, lon = ru._grid_to_latlon(x, y, game_map, bounds)
        lats.append(lat)
        lons.append(lon)
    cs = ru._CELL_SIZE
    return (
        int(min(lats) / cs) - margin_cells, int(max(lats) / cs) + margin_cells,
        int(min(lons) / cs) - margin_cells, int(max(lons) / cs) + margin_cells,
    )


_YEAR_THRESHOLDS: dict = {}   # (road-data module name, map signature) -> sorted years in which roads open/close
_MAX_GRAPH_NODES = 700_000   # past this the graph is dropped and rebuilt on demand (memory cap)


def _road_year_bucket(ru, year: int, sig=None) -> int:
    """Index of the road-data era for a year: the graph only changes when a road opens/closes."""
    name = (getattr(ru, '__name__', ''), sig)   # (maps can share the module but not the streets)
    thresholds = _YEAR_THRESHOLDS.get(name)
    if thresholds is None and getattr(ru, '_ACTIVE_DATED_ROADS', None) is not None:
        thresholds = _YEAR_THRESHOLDS[name] = list(ru._ACTIVE_DATED_ROADS.change_years)
    if thresholds is None:
        marks = set()
        for road in (ru.get_all_roads() or {}).values():
            built = road.get('year')
            if isinstance(built, (int, float)):
                marks.add(int(built))
            removed = road.get('removed_year')
            if isinstance(removed, (int, float)):
                marks.add(int(removed))
        thresholds = _YEAR_THRESHOLDS[name] = sorted(marks)
    import bisect
    return bisect.bisect_right(thresholds, int(year))


_CROSSINGS_CACHE: dict = {}


def _open_land_crossings(game_map, year: int) -> list:
    """Grid chords of the bridges and tunnels open in ``year`` (the map preset's list; [] if none)."""
    preset = getattr(game_map, 'map_preset_name', None)
    key = (preset, id(game_map), int(year))
    out = _CROSSINGS_CACHE.get(key)
    if out is None:
        out = []
        try:
            from map_preset_loader import get_preset_land_crossings
            for poly in get_preset_land_crossings(preset, game_map, int(year)) or []:
                pts = [(float(p[0]), float(p[1])) for p in poly]
                out.extend(zip(pts, pts[1:]))
        except Exception:
            out = []
        if len(_CROSSINGS_CACHE) > 64:
            _CROSSINGS_CACHE.clear()
        _CROSSINGS_CACHE[key] = out
    return out


def _point_segment_m(mx, my, px, py, ax, ay, bx, by) -> float:
    px, py, ax, ay, bx, by = px * mx, py * my, ax * mx, ay * my, bx * mx, by * my
    dx, dy = bx - ax, by - ay
    den = dx * dx + dy * dy
    t = 0.0 if den <= 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _is_open_bridge_span(graph, name, x1, y1, x2, y2, crossings) -> bool:
    """A segment too long for a street that is really a bridge (or tunnel) span: its road is
    named as one, and both its ends lie by a crossing that is open this year."""
    if not crossings or not _BRIDGE_NAME_RE.search(str(name or '')):
        return False
    if graph._dist_m(x1, y1, x2, y2) > MAX_BRIDGE_SPAN_M:
        return False
    mx, my = graph.mx, graph.my
    for (ax, ay), (bx, by) in crossings:
        if (_point_segment_m(mx, my, x1, y1, ax, ay, bx, by) <= BRIDGE_CROSSING_MATCH_M
                and _point_segment_m(mx, my, x2, y2, ax, ay, bx, by) <= BRIDGE_CROSSING_MATCH_M):
            return True
    return False


def get_street_graph(game_map, points, current_year: int, bounds=None, margin_cells: int = 1) -> StreetGraph | None:
    """Street graph covering the given grid points. None when no road data is loaded.

    One graph per map and road era is kept and grown as new areas are requested, so
    repeated AI route queries reuse the work done for earlier ones. On a map with dated streets,
    which only ever open, the one graph also grows from year to year.
    """
    ru = _road_utils(game_map)
    ru._build_road_spatial_index(game_map, int(current_year))
    index = ru._ROAD_SPATIAL_INDEX
    if not index:
        return None
    b = ru._get_bounds(game_map, bounds)
    lat0, lat1, lon0, lon1 = _cell_range_for_points(points, game_map, b, margin_cells)
    sig = ru._spatial_index_bounds_signature(game_map)
    year = int(current_year)
    crossings = _open_land_crossings(game_map, year)
    dated = getattr(ru, '_ACTIVE_DATED_ROADS', None) is not None
    era = _road_year_bucket(ru, year, sig)
    key = (sig, 'dated' if dated else era, len(crossings))
    graph = _GRAPH_CACHE.get(key)
    if graph is not None and (len(graph.nodes) > _MAX_GRAPH_NODES or (
            dated and (year < graph.year or graph.index is not index))):
        graph = None
    if graph is None:
        _GRAPH_CACHE.pop(key, None)
        mx, my = grid_metric_scale(game_map, b)
        graph = StreetGraph(mx, my)
        graph.year, graph.index = year, index
        if dated:       # (an earlier graph of this map, from before a bridge opened)
            for old in [k for k in _GRAPH_CACHE if k[0] == sig]:
                del _GRAPH_CACHE[old]
        _GRAPH_CACHE[key] = graph
        while len(_GRAPH_CACHE) > _GRAPH_CACHE_MAX:
            _GRAPH_CACHE.popitem(last=False)
    else:
        _GRAPH_CACHE.move_to_end(key)
    missing = [
        (clat, clon)
        for clat in range(lat0, lat1 + 1)
        for clon in range(lon0, lon1 + 1)
        if (clat, clon) not in graph.loaded_cells
    ]
    opened_since = graph.year if dated and _road_year_bucket(ru, graph.year, sig) != era else None
    if dated:
        graph.year = year
    if not missing and opened_since is None:
        return graph
    seen = graph.loaded_segments
    polys: dict = {}
    wanted = []       # (road name, road, segment number, segment ends), added together below

    def add_segment(name, road, i):
        poly = polys.get(id(road))
        if poly is None:
            poly = polys[id(road)] = ru._road_grid_polyline(road, game_map, b)
        if i + 1 < len(poly):
            wanted.append((name, road, i, poly[i] + poly[i + 1]))

    def add_wanted():
        if not wanted:
            return
        ends = np.array([w[3] for w in wanted], dtype=np.float64)
        length_m = np.hypot((ends[:, 2] - ends[:, 0]) * graph.mx, (ends[:, 3] - ends[:, 1]) * graph.my)
        scaled = ends * (graph.mx, graph.my, graph.mx, graph.my)
        keys = np.rint(ends * (graph.mx * 2.0, graph.my * 2.0, graph.mx * 2.0, graph.my * 2.0))
        keys = np.where(np.abs(keys) < 2 ** 52, keys, 0).astype(np.int64).tolist()
        cells = np.trunc(np.floor_divide(scaled, MAX_CONNECTOR_M)).astype(np.int64).tolist()
        node_ids, seg_pairs = graph._node_ids, graph._seg_pairs
        for (name, road, i, (x1, y1, x2, y2)), length, key, cell in zip(wanted, length_m.tolist(), keys, cells):
            if length > MAX_STREET_SEGMENT_M:
                if not _is_open_bridge_span(graph, name, x1, y1, x2, y2, crossings):
                    continue
                pair = graph.add_bridge_span(x1, y1, x2, y2)
            elif length <= 0.0:
                continue
            else:
                u = node_ids.get((key[0], key[1]))
                if u is None:
                    u = graph._new_node(x1, y1, (key[0], key[1]), (cell[0], cell[1]))
                v = node_ids.get((key[2], key[3]))
                if v is None:
                    v = graph._new_node(x2, y2, (key[2], key[3]), (cell[2], cell[3]))
                pair = graph._add_street_pair(u, v)
                if pair is not None:
                    graph._new_pairs.append(pair)
            if pair is not None:
                seg_pairs[(id(road), i)] = pair
        wanted.clear()

    if opened_since is not None:
        # Streets that opened since the graph was last used, in the areas it has.
        for cell in graph.loaded_cells:
            for name, road, (first, end) in getattr(index.get(cell), 'runs', ()):
                if opened_since < road['year'] <= year:
                    for i in range(first, end):
                        if (id(road), i) not in seen:
                            seen.add((id(road), i))
                            add_segment(name, road, i)
        add_wanted()
        # Older streets the new ones meet or cross get their junctions.
        near = set()
        for nid in graph._new_nodes:
            near.update(graph._segments_near(*graph.nodes[nid], MAX_CONNECTOR_M))
        near.difference_update(graph._new_pairs)
        graph._recheck_pairs.extend(near)
    again = []
    for cell in missing:
        graph.loaded_cells.add(cell)
        for name, road, i in index.get(cell, ()):
            seg_key = (id(road), i)
            if seg_key in seen:
                again.append(seg_key)
                continue
            if road.get('year', 1800) > year:
                continue
            seen.add(seg_key)
            removed = road.get('removed_year')
            if removed is not None and removed <= year:
                continue
            add_segment(name, road, i)
    add_wanted()
    graph._recheck_pairs.extend(pair for pair in map(graph._seg_pairs.get, again) if pair is not None)
    graph.finalize()
    return graph


def _water_checker(game_map):
    """Offline point-in-water test in grid coordinates (the preset's water mask, else its water areas)."""
    ru = _road_utils(game_map)
    preset_name = getattr(game_map, 'map_preset_name', None)
    mask = None
    try:
        from map_preset_loader import get_preset_water_mask
        mask = get_preset_water_mask(preset_name)
        if mask is not None and not mask.has_data():
            mask = None
    except Exception:
        mask = None
    preset_check = None
    if mask is None and preset_name:
        try:
            from map_preset_loader import preset_has_water_areas, preset_is_point_in_water
            if preset_has_water_areas(preset_name):
                preset_check = preset_is_point_in_water
        except Exception:
            preset_check = None
    bounds = ru._get_bounds(game_map, None)
    cache: dict[tuple[int, int], bool] = {}

    def _in_water(x: float, y: float) -> bool:
        key = (int(round(x * 200)), int(round(y * 200)))
        hit = cache.get(key)
        if hit is not None:
            return hit
        hit = False
        if mask is not None:
            lat, lon = ru._grid_to_latlon(x, y, game_map, bounds)
            hit = mask.is_water_latlon(lat, lon)
        elif preset_check is not None:
            try:
                hit = bool(preset_check(preset_name, x, y, game_map, skip_osm=True))
            except Exception:
                hit = False
        cache[key] = hit
        return hit

    return _in_water


def _chord_water_fraction(in_water, ax, ay, bx, by, samples: int = 9) -> float:
    hits = 0
    for k in range(1, samples + 1):
        t = k / (samples + 1)
        if in_water(ax + (bx - ax) * t, ay + (by - ay) * t):
            hits += 1
    return hits / samples


def _simplify(points: list[tuple[float, float]], keep: set[int], mx: float, my: float) -> list[tuple[float, float]]:
    """Drop vertices lying within SIMPLIFY_TOLERANCE_M of the straight line being kept."""
    if len(points) <= 2:
        return list(points)
    out = [points[0]]
    anchor = 0
    i = 2
    while i <= len(points):
        end = i if i < len(points) else len(points) - 1
        ax, ay = points[anchor][0] * mx, points[anchor][1] * my
        bx, by = points[end][0] * mx, points[end][1] * my
        dx, dy = bx - ax, by - ay
        den = math.hypot(dx, dy)
        ok = den > 0 and i < len(points)
        if ok:
            for j in range(anchor + 1, end):
                if j in keep:
                    ok = False
                    break
                px, py = points[j][0] * mx, points[j][1] * my
                if abs((px - ax) * dy - (py - ay) * dx) / den > SIMPLIFY_TOLERANCE_M:
                    ok = False
                    break
        if ok:
            i += 1
            continue
        anchor = i - 1
        out.append(points[anchor])
        if i >= len(points):
            break
        i = anchor + 2
        if i > len(points) - 1:
            out.append(points[-1])
            break
    if out[-1] != points[-1]:
        out.append(points[-1])
    return out


def find_ai_street_route(
    game_map,
    ax: float,
    ay: float,
    bx: float,
    by: float,
    current_year: int,
    bounds=None,
    *,
    max_snap_grid: float = 1.5,
    allow_water_crossing: bool = True,
    avoid_route: list | None = None,
    start_snap_grid: float | None = None,
    avoid_lines: list | None = None,
) -> list[tuple[float, float]]:
    """Grid polyline from A to B along streets ([] when no compliant route exists).

    ``start_snap_grid``: tighter snap radius for A (an extension must start at the line end).
    ``avoid_route``: an existing line being extended from A. Street vertices within
    AVOID_LINE_M of it are not used (except right at A), so the extension leaves the line
    instead of running back along it.
    ``avoid_lines``: routes of other lines whose streets a new line keeps off (it may cross them).

    Endpoints are snapped to the nearest street vertex.  When the two ends are on
    different land masses, one straight water chord between shore streets is allowed.
    """
    ax, ay, bx, by = float(ax), float(ay), float(bx), float(by)
    span = math.hypot(bx - ax, by - ay)
    if span > MAX_ROUTE_SPAN_GRID:
        return []
    margin = 1 if span < 6.0 else 2
    graph = get_street_graph(game_map, [(ax, ay), (bx, by)], current_year, bounds, margin_cells=margin)
    if graph is None or not graph.nodes:
        return []
    snap_m = max_snap_grid * max(graph.mx, graph.my)
    start_snap_m = snap_m if start_snap_grid is None else start_snap_grid * max(graph.mx, graph.my)
    start = graph.nearest_node(ax, ay, start_snap_m, min_component=1 if start_snap_grid is not None else MIN_ROUTABLE_COMPONENT)
    goal = graph.nearest_node(bx, by, snap_m)
    if start is None or goal is None or start == goal:
        return []

    # Street routes longer than MAX_DETOUR x the straight line are rejected later anyway, so
    # the searches never need to look farther (and stay cheap when the goal is unreachable).
    sx0, sy0 = graph.nodes[start]
    gx0, gy0 = graph.nodes[goal]
    limit = MAX_DETOUR * math.hypot(gx0 - sx0, gy0 - sy0) + 0.5
    blocked = _vertices_near_route(graph, avoid_route, keep_near=(ax, ay)) if avoid_route else None
    along_lines = _vertices_along_lines(graph, avoid_lines) if avoid_lines else None
    if blocked:
        blocked.discard(start)
        blocked.discard(goal)
    dist_s, prev_s = graph.shortest_paths(start, goal, max_dist=limit, blocked=blocked, costly=along_lines)
    water_edges: set[int] = set()
    if goal in dist_s and dist_s[goal] <= limit:
        node_path = graph.path_to(prev_s, goal)
    else:
        if not allow_water_crossing:
            return []
        dist_g, prev_g = graph.shortest_paths(goal, max_dist=limit, blocked=blocked)
        nodes = graph.nodes
        # Alternating refinement over all reachable nodes finds the short shore-to-shore chord.
        f = WATER_CROSSING_COST_FACTOR
        u, v = start, goal
        ids_s, ids_g = (np.fromiter(d.keys(), dtype=np.int64, count=len(d)) for d in (dist_s, dist_g))
        far_s, far_g = (np.fromiter(d.values(), dtype=np.float64, count=len(d)) for d in (dist_s, dist_g))
        xy = graph._node_array()
        xy_s, xy_g = xy[ids_s], xy[ids_g]

        def reach(far, places, n):   # (each place's route length and the crossing from it to n)
            return far + f * np.hypot(places[:, 0] - nodes[n][0], places[:, 1] - nodes[n][1])
        for _round in range(4):
            u = int(ids_s[np.argmin(reach(far_s, xy_s, v))])
            v = int(ids_g[np.argmin(reach(far_g, xy_g, u))])
        cand_s = ids_s[np.argsort(reach(far_s, xy_s, v), kind='stable')[:60]].tolist()
        cand_g = ids_g[np.argsort(reach(far_g, xy_g, u), kind='stable')[:60]].tolist()
        pairs = []
        for cu in cand_s[::3] + [u]:
            cux, cuy = nodes[cu]
            for cv in cand_g[::3] + [v]:
                chord = math.hypot(nodes[cv][0] - cux, nodes[cv][1] - cuy)
                if chord <= MAX_WATER_CROSSING_GRID:
                    pairs.append((dist_s[cu] + chord * f + dist_g[cv], cu, cv))
        pairs.sort()
        in_water = _water_checker(game_map)
        node_path = None
        for _cost, u, v in pairs[:120]:
            ux, uy = nodes[u]
            vx, vy = nodes[v]
            if _chord_water_fraction(in_water, ux, uy, vx, vy) < MIN_WATER_FRACTION:
                continue
            first = graph.path_to(prev_s, u)
            second = graph.path_to(prev_g, v)
            second.reverse()
            water_edges.add(len(first) - 1)
            node_path = first + second
            break
        if node_path is None:
            return []

    points = [graph.nodes[n] for n in node_path]
    keep = set()
    for idx in water_edges:  # keep both shore vertices of a water chord
        keep.add(idx)
        keep.add(idx + 1)
    return _simplify(points, keep, graph.mx, graph.my)


SNAP_SEARCH_RADII_M = (60.0, 250.0, 1000.0, 3000.0)   # how far a clicked point looks for a street
SNAP_MAX_DETOUR = 3.0                                 # longest snapped street route vs the straight line
SNAP_WATER_CROSSING_PENALTY = 4.0   # a straight water crossing counts this many times its length,
                                    # so a bridge that is a longer way round is still preferred
SNAP_LINES_NEAR_GRID = 0.5          # lines this near a point are looked at first, others when nothing is
SNAP_LINES_TILE_GRID = 2.0
SNAP_BRIDGE_MAX_DETOUR = 6.0        # farthest street route searched when only water lies between


class _Joined:
    """Two sequences as one, without copying the first (the street graph's, which can be very long)."""
    __slots__ = ('first', 'second', 'count')

    def __init__(self, first, second):
        self.first, self.second, self.count = first, second, len(first)

    def __len__(self) -> int:
        return self.count + len(self.second)

    def __getitem__(self, i: int):
        return self.first[i] if i < self.count else self.second[i - self.count]


class _Links(_Joined):
    """The streets' neighbours of each vertex, with those the lines add to them (``more``)."""
    __slots__ = ('more',)

    def __init__(self, first, second, more: dict):
        super().__init__(first, second)
        self.more = more

    def __getitem__(self, i: int):
        if i >= self.count:
            return self.second[i - self.count]
        more = self.more.get(i)
        return self.first[i] + more if more else self.first[i]


class StreetsAndLines(StreetGraph):
    """The street graph with transit lines' routes added as if they were streets, for snapping the
    points a player clicks. The street graph itself, which the AIs share, is not changed. A line is
    joined to the streets (and to the other lines) where it crosses them and wherever a street
    vertex lies within MAX_CONNECTOR_M of it."""

    def __init__(self, streets: StreetGraph, routes: list):
        self.streets, self.mx, self.my = streets, streets.mx, streets.my
        self._own_nodes: list = []
        self._own_adj: list = []
        self._more: dict = {}
        self.nodes = _Joined(streets.nodes, self._own_nodes)
        self.adj = _Links(streets.adj, self._own_adj, self._more)
        self._own_ids: dict = {}
        self._seg_hash: dict = {}          # (of the lines' pieces only)
        self._add_routes(routes)

    def component_size(self, nid: int) -> int:
        if nid >= len(self.streets.nodes):
            return MIN_ROUTABLE_COMPONENT      # (a line is never a scrap)
        return self.streets.component_size(nid)

    def _segments_near(self, x: float, y: float, radius_m: float):
        yield from self.streets._segments_near(x, y, radius_m)
        yield from super()._segments_near(x, y, radius_m)

    def _own_node(self, x: float, y: float) -> int:
        key = (int(round(x * self.mx * 2.0)), int(round(y * self.my * 2.0)))  # 0.5 m
        nid = self._own_ids.get(key)
        if nid is None:
            nid = self._own_ids[key] = len(self.streets.nodes) + len(self._own_nodes)
            self._own_nodes.append((x, y))
            self._own_adj.append([])
        return nid

    def _link(self, a: int, b: int, extra: float = 0.0) -> None:
        (ax, ay), (bx, by) = self.nodes[a], self.nodes[b]
        w = math.hypot(bx - ax, by - ay) + extra
        first = len(self.streets.nodes)
        for u, v in ((a, b), (b, a)):
            (self._own_adj[u - first] if u >= first else self._more.setdefault(u, [])).append((v, w))

    def _add_routes(self, routes: list) -> None:
        streets, scale = self.streets, np.array([self.mx, self.my])
        parts = [np.array([(p[0], p[1]) for p in route], dtype=np.float64) for route in routes if len(route or []) > 1]
        if not parts:
            return
        a, b = np.concatenate([p[:-1] for p in parts]), np.concatenate([p[1:] for p in parts])
        there = (a != b).any(axis=1)
        a, b = a[there] * scale, b[there] * scale       # (metres)
        d = b - a
        length = np.hypot(d[:, 0], d[:, 1])
        # What each segment meets: (how far along it, 0-1; the street vertices joined to it there).
        meets: list = [[(0.0, ()), (1.0, ())] for _ in range(len(a))]
        many = np.maximum(1, np.ceil(length / _SEG_HASH_M)).astype(np.int64)
        of = np.repeat(np.arange(len(a)), many + 1)
        k = np.arange(of.size) - np.repeat(np.cumsum(many + 1) - (many + 1), many + 1)
        points = a[of] + d[of] * (k / many[of])[:, None]
        if streets.nodes:
            # Street vertices beside it.
            xy = streets._node_array() * scale
            reach = MAX_CONNECTOR_M + _SEG_HASH_M / 2
            who, vertex, _place = _Places(xy, reach, points).near(points)
            pairs = np.unique(of[who] * len(xy) + vertex)
            i, vertex = pairs // len(xy), pairs % len(xy)
            t = np.clip(((xy[vertex] - a[i]) * d[i]).sum(axis=1) / (length[i] ** 2), 0.0, 1.0)
            beside = np.hypot(*(xy[vertex] - a[i] - t[:, None] * d[i]).T) <= MAX_CONNECTOR_M
            for i_, t_, v in zip(i[beside].tolist(), t[beside].tolist(), vertex[beside].tolist()):
                meets[i_].append((t_, (v,)))
        # Streets and other lines that cross it.
        cells = np.floor_divide(points, _SEG_HASH_M).astype(np.int64)
        near_cells: dict = {}
        for i, (cx, cy) in zip(of.tolist(), cells.tolist()):
            near_cells.setdefault(i, set()).add((cx, cy))
        line_cells: dict = {}
        for i, own in near_cells.items():
            own.update([(cx + x, cy + y) for cx, cy in own for x in (-1, 0, 1) for y in (-1, 0, 1)])
            for cell in own:
                line_cells.setdefault(cell, []).append(i)
        nodes, street_hash = streets.nodes, streets._seg_hash
        for i, own in near_cells.items():
            pairs = {pair for cell in own for pair in street_hash.get(cell, ())}
            lines = {j for cell in own for j in line_cells[cell] if j != i}
            if pairs:
                pairs = list(pairs)
                ends = np.array([nodes[u] + nodes[v] for u, v in pairs], dtype=np.float64).reshape(-1, 2, 2) * scale
                for t, n in self._crossings(a[i], d[i], ends[:, 0], ends[:, 1] - ends[:, 0]):
                    meets[i].append((t, pairs[n]))
            if lines:
                lines = np.array(sorted(lines))
                meets[i].extend((t, ()) for t, _n in self._crossings(a[i], d[i], a[lines], d[lines]))
        linked = set()
        for i, here in enumerate(meets):
            before = None
            for t, joined in sorted(here):
                x, y = ((a[i] + d[i] * t) / scale).tolist()
                node = self._own_node(x, y)
                if before is not None and node != before:
                    pair = (before, node) if before < node else (node, before)
                    if pair not in linked:
                        linked.add(pair)
                        self._link(*pair)
                        self._hash_segment(pair)
                before = node
                for vertex in joined:
                    if (vertex, node) not in linked:
                        linked.add((vertex, node))
                        # (beside the line: a short step across; crossing it: along the street)
                        self._link(vertex, node, CONNECTOR_PENALTY_GRID if len(joined) == 1 else 0.0)

    @staticmethod
    def _crossings(start, along, starts, alongs) -> list:
        """[(how far along the segment, 0-1; which of the others it crosses there)]."""
        den = along[0] * alongs[:, 1] - along[1] * alongs[:, 0]
        ok = np.flatnonzero(np.abs(den) > 1e-9)
        gap, den, others = starts[ok] - start, den[ok], alongs[ok]
        t = (gap[:, 0] * others[:, 1] - gap[:, 1] * others[:, 0]) / den
        u = (gap[:, 0] * along[1] - gap[:, 1] * along[0]) / den
        hit = np.flatnonzero((t >= -1e-9) & (t <= 1 + 1e-9) & (u >= -1e-9) & (u <= 1 + 1e-9))
        return list(zip(np.clip(t[hit], 0.0, 1.0).tolist(), ok[hit].tolist()))


def _line_pieces_near(lines, points: list, reach: float) -> list:
    """The segments of the lines' routes that a route between the grid ``points`` might use, each
    once: those within ``reach`` of the points, and as far again as the points are apart (to whole
    SNAP_LINES_TILE_GRID tiles, so that the next click nearby finds the same ones)."""
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    reach += math.hypot(max(xs) - min(xs), max(ys) - min(ys))
    tile = SNAP_LINES_TILE_GRID
    x0, y0 = ((v - reach) // tile * tile for v in (min(xs), min(ys)))
    x1, y1 = (-(-(v + reach) // tile) * tile for v in (max(xs), max(ys)))
    out = {}
    for route in lines or ():
        for a, b in zip(route, route[1:]):
            if (max(a[0], b[0]) >= x0 and min(a[0], b[0]) <= x1 and max(a[1], b[1]) >= y0 and min(a[1], b[1]) <= y1):
                a, b = (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))
                out[(a, b) if a < b else (b, a)] = None
    return list(out)


def _with_lines(streets: StreetGraph, pieces: list, lines) -> StreetGraph:
    """``streets`` with ``pieces`` of the ``lines`` added. The last few are kept: one made with more
    pieces of the same lines does as well, so most clicks near an earlier one find theirs."""
    if not pieces:
        return streets
    state = (len(streets.nodes), len(streets._street_pairs), hash(tuple(tuple(route) for route in lines)))
    known = [k for k in streets.__dict__.get('_lines_joined', ()) if k[0] == state]
    wanted = set(pieces)
    for _state, has, graph in known:
        if wanted <= has:
            return graph
    known.append((state, wanted, StreetsAndLines(streets, pieces)))
    streets._lines_joined = known[-4:]
    return known[-1][2]


def _nearest_street_segment(graph: StreetGraph, x: float, y: float, max_m: float):
    """(distance m, (px, py), (node a, node b)) for the closest point on a real street segment
    (data jumps are not in the graph), preferring streets that are part of a usable network;
    None when no street is within ``max_m``."""
    px, py = x * graph.mx, y * graph.my
    nodes = graph.nodes
    for radius in SNAP_SEARCH_RADII_M:
        radius = min(radius, max_m)
        best = scrap = None
        for a, b in graph._segments_near(x, y, radius):
            (x1, y1), (x2, y2) = nodes[a], nodes[b]
            ax, ay, bx, by = x1 * graph.mx, y1 * graph.my, x2 * graph.mx, y2 * graph.my
            dx, dy = bx - ax, by - ay
            den = dx * dx + dy * dy
            t = 0.0 if den <= 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / den))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > radius:
                continue
            hit = (d, (x1 + t * (x2 - x1), y1 + t * (y2 - y1)), (a, b))
            if graph.component_size(a) >= MIN_ROUTABLE_COMPONENT:
                if best is None or d < best[0]:
                    best = hit
            elif scrap is None or d < scrap[0]:
                scrap = hit
        if best is not None:
            return best
        if radius >= max_m:
            return scrap
    return None


def snap_point_and_route(game_map, point, prev=None, prev_snapped: bool = False,
                         current_year: int = 1830, bounds=None, max_snap_grid: float = 3.0, lines=()):
    """Snap ``point`` to the nearest point on a street and route to it along the streets from
    ``prev`` (the route point before it), like a navigation app. Returns (snapped point, path,
    snapped): ``path`` is the street vertices between ``prev`` and the snapped point (the shortest
    way along the street polylines; [] when there is no ``prev``, both are on the same street
    segment, or no street route exists), ``snapped`` False when no street is near.
    ``prev_snapped``: ``prev`` is itself on a street; otherwise the route starts at the nearest
    point on a street to it.
    ``lines``: routes of transit lines, which count as streets here."""
    x, y = float(point[0]), float(point[1])
    pts = [(x, y)]
    if prev is not None:
        prev = (float(prev[0]), float(prev[1]))
        if math.hypot(prev[0] - x, prev[1] - y) <= MAX_ROUTE_SPAN_GRID:
            pts.append(prev)
        else:
            prev = None   # (too far apart to route: the connection stays straight)
    graph = get_street_graph(game_map, pts, current_year, bounds, margin_cells=1 if len(pts) == 1 else 2)
    if graph is None and lines:
        graph = StreetGraph(*grid_metric_scale(game_map, bounds))     # (no streets on this map)
    if graph is None:
        return (x, y), [], False
    streets, unit_m, hit = graph, max(graph.mx, graph.my), None
    for reach in (min(SNAP_LINES_NEAR_GRID, max_snap_grid), max_snap_grid) if lines else (max_snap_grid,):
        graph = _with_lines(streets, _line_pieces_near(lines, pts, reach), lines)
        hit = _nearest_street_segment(graph, x, y, max_snap_grid * unit_m)
        if hit is not None and hit[0] <= reach * min(graph.mx, graph.my):
            break      # (no line farther away can be nearer)
    if hit is None:
        return (x, y), [], False
    _d, q, (qa, qb) = hit
    if prev is None:
        return q, [], True
    start = _nearest_street_segment(graph, prev[0], prev[1], (0.05 if prev_snapped else max_snap_grid) * unit_m)
    if start is None:
        return q, [], True
    _ds, p0, (pa, pb) = start
    lead = [] if prev_snapped or math.hypot(p0[0] - prev[0], p0[1] - prev[1]) < 1e-9 else [p0]
    if {pa, pb} == {qa, qb}:
        return q, lead, True   # the same street segment: straight along it
    nodes = graph.nodes
    straight = math.hypot(q[0] - p0[0], q[1] - p0[1])

    def street_route(limit):
        best = None
        for s in (pa, pb):
            head = math.hypot(nodes[s][0] - p0[0], nodes[s][1] - p0[1])
            for g in (qa, qb):
                tail = math.hypot(nodes[g][0] - q[0], nodes[g][1] - q[1])
                if s == g:
                    total, node_path = head + tail, [s]
                else:
                    dist, prev_of = graph.shortest_paths(s, g, max_dist=limit)
                    if g not in dist or dist[g] > limit:
                        continue
                    total, node_path = head + dist[g] + tail, graph.path_to(prev_of, g)
                if best is None or total < best[0]:
                    best = (total, node_path)
        return best

    best = street_route(SNAP_MAX_DETOUR * straight + 1.0)
    crossing = []
    if best is None:
        # Nothing along the streets within an ordinary detour, usually because water lies
        # between: the route to the shore, one straight crossing and on from the far shore,
        # unless a bridge (or tunnel) gets there for less than the crossing counts
        # (SNAP_WATER_CROSSING_PENALTY times its length), even if it is a longer way round.
        try:
            crossing = find_ai_street_route(game_map, p0[0], p0[1], q[0], q[1], current_year, bounds,
                                            max_snap_grid=0.3)
        except Exception:
            crossing = []
        limit = SNAP_BRIDGE_MAX_DETOUR * straight + 1.0
        if crossing:
            legs = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(crossing, crossing[1:])]
            ends = (math.hypot(crossing[0][0] - p0[0], crossing[0][1] - p0[1])
                    + math.hypot(crossing[-1][0] - q[0], crossing[-1][1] - q[1]))
            in_water = _water_checker(game_map)
            wet = sum(leg for leg, a, b in zip(legs, crossing, crossing[1:])
                      if _chord_water_fraction(in_water, a[0], a[1], b[0], b[1]) >= MIN_WATER_FRACTION)
            cost = sum(legs) + ends + (SNAP_WATER_CROSSING_PENALTY - 1.0) * wet
            limit = min(limit, cost)
        best = street_route(limit)
    if best is not None:
        full = [prev] + lead + [nodes[n] for n in best[1]] + [q]
        full = _simplify(full, set(), graph.mx, graph.my)
    elif crossing:
        full = [prev] + lead + [(float(c[0]), float(c[1])) for c in crossing] + [q]
    else:
        return q, lead, True
    path = [pt for pt in full[1:-1]
            if math.hypot(pt[0] - prev[0], pt[1] - prev[1]) > 1e-7 and math.hypot(pt[0] - q[0], pt[1] - q[1]) > 1e-7]
    return q, path, True


AVOID_LINE_COST = 4.0   # streets another line runs along, for a route that should keep off them
AVOID_LINE_M = 25.0
AVOID_LINE_KEEP_M = 40.0


def _points_along(pts: np.ndarray, step: float) -> tuple:
    """(points along a polyline, at most about ``step`` apart on every segment and with both its ends,
    the segment each is on)."""
    if len(pts) < 2:
        return np.zeros((0, 2)), np.zeros(0, dtype=np.int64)
    d = np.diff(pts, axis=0)
    n = np.maximum(1, (np.hypot(d[:, 0], d[:, 1]) // step).astype(np.int64))
    of = np.repeat(np.arange(len(n)), n + 1)
    k = np.arange(of.size) - np.repeat(np.cumsum(n + 1) - (n + 1), n + 1)
    return pts[of] + d[of] * (k / n[of])[:, None], of


def _vertices_near_route(graph: StreetGraph, route: list, keep_near=None) -> set:
    """Street vertices within AVOID_LINE_M of a polyline (excluding those near keep_near)."""
    points = _points_along(np.array([(p[0], p[1]) for p in route or []], dtype=np.float64).reshape(-1, 2)
                           * (graph.mx, graph.my), 10.0)[0]
    out: set = set(graph._places(AVOID_LINE_M).near(points)[1].tolist())
    if keep_near is not None and out:
        kx, ky = keep_near
        out = {nid for nid in out if graph._dist_m(kx, ky, *graph.nodes[nid]) > AVOID_LINE_KEEP_M}
    return out


def _vertices_along_lines(graph: StreetGraph, lines: list) -> set:
    """Street vertices within AVOID_LINE_M of any of the lines' routes (each line's are kept)."""
    cache = graph.__dict__.setdefault('_along_lines', {})     # route -> [its vertices, how many were looked at]
    count = len(graph.nodes)
    xy = graph._node_array() * (graph.mx, graph.my)
    out: set = set()
    newer: dict = {}     # (vertices looked at before -> the others, sorted by place)
    for route in lines:
        key = tuple((round(float(p[0]), 4), round(float(p[1]), 4)) for p in route or [])
        known = cache.setdefault(key, [set(), 0])
        if known[1] < count and len(key) > 1:
            seen = known[1]
            if seen not in newer:
                newer[seen] = _Places(xy[seen:], 2 * AVOID_LINE_M)
            pts = np.array(key, dtype=np.float64).reshape(-1, 2) * (graph.mx, graph.my)
            points, segment = _points_along(pts, AVOID_LINE_M)
            who, vertex, _place = newer[seen].near(points)
            pairs = np.unique(segment[who] * count + vertex)     # (each vertex once with each segment)
            i, vertex = pairs // count, pairs % count + seen
            d = pts[i + 1] - pts[i]
            from_start = xy[vertex] - pts[i]
            t = np.clip((from_start * d).sum(axis=1) / np.maximum(1e-9, (d * d).sum(axis=1)), 0.0, 1.0)
            away = np.hypot(*(from_start - t[:, None] * d).T)
            known[0].update(vertex[away <= AVOID_LINE_M].tolist())
            known[1] = count
        out |= known[0]
    return out


def find_ai_street_route_toward(
    game_map,
    ax: float,
    ay: float,
    tx: float,
    ty: float,
    current_year: int,
    min_len: float,
    max_len: float,
    bounds=None,
    *,
    max_snap_grid: float = 1.5,
    accept=None,
) -> list[tuple[float, float]]:
    """Street route starting at A and heading toward T, between min_len and max_len long.

    Used when A and T cannot be joined (too far apart, or no compliant route): the line
    still starts at A and ends on the reachable street vertex closest to T.  ``accept(x, y)``
    may veto end points (e.g. no population there).
    """
    ax, ay, tx, ty = float(ax), float(ay), float(tx), float(ty)
    graph = get_street_graph(game_map, [(ax - max_len, ay - max_len), (ax + max_len, ay + max_len)],
                             current_year, bounds, margin_cells=0)
    if graph is None or not graph.nodes:
        return []
    start = graph.nearest_node(ax, ay, max_snap_grid * max(graph.mx, graph.my))
    if start is None:
        return []
    dist, prev = graph.shortest_paths(start, max_dist=max_len)
    nodes = graph.nodes
    sx, sy = nodes[start]
    ranked = sorted(
        (n for n, d in dist.items()
         if min_len <= d <= max_len and d <= 1.6 * math.hypot(nodes[n][0] - sx, nodes[n][1] - sy)),
        key=lambda n: math.hypot(nodes[n][0] - tx, nodes[n][1] - ty),
    )
    for n in ranked[:200]:
        if accept is not None and not accept(nodes[n][0], nodes[n][1]):
            continue
        points = [nodes[k] for k in graph.path_to(prev, n)]
        return _simplify(points, set(), graph.mx, graph.my)
    return []


def ai_route_violations(
    game_map,
    route_points: list,
    current_year: int,
    bounds=None,
    *,
    allow_water_crossing: bool = True,
    segments: tuple | None = None,
) -> list[tuple[int, str]]:
    """Segments breaking the AI street rules, as (segment_index, reason). [] when compliant.
    ``segments``: only the segments from the first up to (not with) the second number are judged.

    Returns [] as well when no road data is available for the map (nothing to check against).
    """
    pts = [(float(p[0]), float(p[1])) for p in (route_points or [])]
    if len(pts) < 2:
        return []
    first, end = 0, len(pts) - 1
    if segments is not None:
        first, end = max(0, int(segments[0])), min(end, int(segments[1]))
        if first >= end:
            return []
    graph = get_street_graph(game_map, pts[first:end + 1], current_year, bounds)
    if graph is None or not graph.nodes:
        return []
    in_water = None
    out = []
    step_m = MAX_CONNECTOR_M
    # Points every few metres along all the segments, checked together.
    samples, spans = [], []
    for i in range(first, end):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        length_m = graph._dist_m(x1, y1, x2, y2)
        if length_m <= MAX_CONNECTOR_M:
            continue
        n = max(1, int(math.ceil(length_m / step_m)))
        spans.append((i, n, length_m, len(samples)))
        samples.extend((x1 + (x2 - x1) * (k / n), y1 + (y2 - y1) * (k / n)) for k in range(n + 1))
    on_street = graph.streets_within(samples, ON_STREET_TOLERANCE_M)
    for i, n, length_m, at in spans:
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        off = [(int(k), *samples[at + k]) for k in np.flatnonzero(~on_street[at:at + n + 1])]
        if not off:
            continue
        # Off-street run no longer than a connector is fine (switching polylines mid-segment).
        ks = [k for k, _x, _y in off]
        longest_run = cur = 1
        for a, b in zip(ks, ks[1:]):
            cur = cur + 1 if b == a + 1 else 1
            longest_run = max(longest_run, cur)
        if (longest_run + 1) * (length_m / n) <= MAX_CONNECTOR_M:
            continue
        if not allow_water_crossing:
            out.append((i, "leaves the street network"))
            continue
        if in_water is None:
            in_water = _water_checker(game_map)
        interior = [(x, y) for k, x, y in off if 0 < k < n]
        wet = sum(1 for x, y in interior if in_water(x, y))
        wet_share = max(
            wet / len(interior) if interior else 0.0,
            _chord_water_fraction(in_water, x1, y1, x2, y2),  # same test the router applies
        )
        if wet_share < MIN_WATER_FRACTION:
            out.append((i, "off-street segment longer than 10 m that is not a water crossing"))
            continue
        ends_on_street = all(
            graph.distance_to_street_m(x, y, MAX_CONNECTOR_M) != float('inf')
            for x, y in ((x1, y1), (x2, y2))
        )
        if not ends_on_street:
            out.append((i, "water crossing does not start and end on a street"))
    return out


def ai_route_rule_error(
    game_map, route_points: list, current_year: int, *, allow_water_crossing: bool = True,
    for_extension: bool = False, segments: tuple | None = None,
) -> str | None:
    """Human-readable rule violation for an AI land route, or None when it complies.

    ``segments``: optional (first, end) segment-index range to judge; others are ignored.
    """
    bad = ai_route_violations(
        game_map, route_points, current_year, allow_water_crossing=allow_water_crossing, segments=segments,
    )
    if not bad:
        return None
    idx, reason = bad[0]
    kind = "AI extensions" if for_extension else "AI lines"
    return (
        f"{kind} must follow OSM street polylines (connectors up to {MAX_CONNECTOR_M:.0f} m; "
        f"longer off-street segments only as water crossings that land on a street). "
        f"Segment {idx + 1} {reason} ({len(bad)} bad segment(s))."
    )


def route_doubles_back(
    points: list,
    mx: float,
    my: float,
    *,
    lateral_m: float = 300.0,
    min_run_m: float = 150.0,
    hairpin_deg: float = 150.0,
    step_m: float = 5.0,
    revisit_m: float = 60.0,
    min_end_ratio: float = 0.3,
) -> bool:
    """True when a route doubles back on itself.

    * loop: the route returns within ``revisit_m`` of a point it passed at least 300 m
      earlier (closing a loop or crossing itself), or its two ends are closer together
      than ``min_end_ratio`` of its length (curling back toward its own start);
    * hairpin: a turn of ``hairpin_deg`` or more between two segments longer than 3 m;
    * reversal: for at least ``min_run_m`` the route heads the opposite way (within 30
      degrees) within ``lateral_m`` of an earlier part of itself - back along the same
      street, the other carriageway, or a nearby parallel street or avenue (city
      avenues can be ~250 m apart).

    Same-direction parallel legs (a "staircase" through a street grid) are not doubling back.
    """
    pts = [(float(p[0]) * mx, float(p[1]) * my) for p in (points or [])]
    if len(pts) < 3:
        return False
    # Curling back toward its own start: on a line over 1 km, the two ends must be at least
    # ``min_end_ratio`` of the route length apart (an L is ~0.7, a wide U ~0.33, a loop ~0).
    total_m = sum(
        math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)
    )
    if total_m > 1000.0:
        ends_m = math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
        if ends_m < min_end_ratio * total_m:
            return True
    cos_hairpin = math.cos(math.radians(hairpin_deg))
    for i in range(1, len(pts) - 1):
        ax, ay = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
        bx, by = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        la, lb = math.hypot(ax, ay), math.hypot(bx, by)
        if la < 3.0 or lb < 3.0:
            continue
        if (ax * bx + ay * by) / (la * lb) <= cos_hairpin:
            return True

    samples = []  # (x, y, arc, ux, uy)
    arc = 0.0
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        seg = math.hypot(x2 - x1, y2 - y1)
        if seg <= 0:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        n = max(1, int(seg // step_m))
        for k in range(n):
            t = k / n
            samples.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, arc + seg * t, ux, uy))
        arc += seg
    cos_rev = -math.cos(math.radians(30.0))
    lat2 = lateral_m * lateral_m
    revisit2 = revisit_m * revisit_m
    revisit_gap = max(4.0 * revisit_m, 300.0)  # arc distance that makes a nearby sample a "return"
    run = 0.0
    prev_flag = False
    for kind in _doubling_back_sample_kinds(samples, lateral_m, lat2, revisit2, revisit_gap, cos_rev):
        for flag in kind.tolist():
            if flag == 2:
                return True  # came back to a place the route already passed (a loop)
            flagged = flag == 1
            if flagged:
                run = run + step_m if prev_flag else step_m
                if run >= min_run_m:
                    return True
            prev_flag = flagged
    return False


def _doubling_back_sample_kinds(samples, lateral_m, lat2, revisit2, revisit_gap, cos_rev,
                                block: int = 256):
    """For each sample, a block of them at a time: 2 when it returns to a place passed earlier, 1 when it heads back the
    opposite way beside an earlier part of the route, else 0. Earlier samples in the 3 x 3 grid
    cells around it are looked at in the same order as the loop in _route_doubles_back_loop
    (cell by cell, then oldest first), and the first one that is a return or a reversal decides,
    as there; blocks of samples are compared with all the earlier ones at once."""
    n = len(samples)
    kind = np.zeros(n, dtype=np.int8)
    if n < 2:
        return
    arr = np.asarray(samples, dtype=np.float64)
    # Which straight pieces of the route (samples of one direction in a row) come near an earlier
    # one they could return to or head back beside: all other samples stay 0.
    head = np.flatnonzero(np.concatenate(([True], (arr[1:, 3:] != arr[:-1, 3:]).any(axis=1))))
    low, high = np.minimum.reduceat(arr[:, :3], head), np.maximum.reduceat(arr[:, :3], head)
    gap = np.maximum(0.0, np.maximum(low[:, None, :2] - high[None, :, :2], low[None, :, :2] - high[:, None, :2]))
    apart2 = (gap ** 2).sum(axis=2)
    heading = arr[head, 3:]
    may = (((heading @ heading.T) <= cos_rev + 1e-9) & (apart2 <= lat2 * (1 + 1e-9))) | (
        (apart2 <= revisit2 * (1 + 1e-9)) & (high[:, None, 2] - low[None, :, 2] >= revisit_gap - 1e-6))
    may &= np.arange(len(head))[None, :] <= np.arange(len(head))[:, None]
    if not may.any():
        return
    piece = np.repeat(np.arange(len(head)), np.diff(np.append(head, n)))
    looks, looked_at = may.any(axis=1)[piece], may.any(axis=0)[piece]
    x, y, s, ux, uy = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4]
    gx = np.floor_divide(x, lateral_m).astype(np.int64)
    gy = np.floor_divide(y, lateral_m).astype(np.int64)
    for lo in range(1, n, block):
        hi = min(n, lo + block)
        rows = np.arange(lo, hi)
        rows = rows[looks[lo:hi]]
        if not rows.size:
            yield kind[lo:hi]
            continue
        near = looked_at[:hi - 1] & ((gx[:hi - 1] >= gx[lo:hi].min() - 1) & (gx[:hi - 1] <= gx[lo:hi].max() + 1)
                & (gy[:hi - 1] >= gy[lo:hi].min() - 1) & (gy[:hi - 1] <= gy[lo:hi].max() + 1))
        cols = np.flatnonzero(near)
        if not len(cols):
            yield kind[lo:hi]
            continue
        # (only the few pairs of samples near enough to matter are looked at further)
        far2 = (x[cols][None, :] - x[rows][:, None]) ** 2
        far2 += (y[cols][None, :] - y[rows][:, None]) ** 2
        at, col = np.divmod(np.flatnonzero(far2 <= max(lat2, revisit2)), len(cols))
        row, col, d2 = rows[at], cols[col], far2[at, col]
        dcx, dcy = gx[col] - gx[row], gy[col] - gy[row]
        valid = (np.abs(dcx) <= 1) & (np.abs(dcy) <= 1) & (col < row)
        back = valid & (d2 <= revisit2) & (s[row] - s[col] >= revisit_gap)
        beside = valid & (ux[row] * ux[col] + uy[row] * uy[col] <= cos_rev) & (d2 <= lat2)
        hit = np.flatnonzero(back | beside)
        if hit.size:
            row, back = row[hit], back[hit]
            order = ((dcx[hit] + 1) * 3 + (dcy[hit] + 1)) * n + col[hit]
            first = np.lexsort((order, row))
            first = first[np.concatenate(([True], np.diff(row[first]) > 0))]
            kind[row[first]] = np.where(back[first], 2, 1)
        yield kind[lo:hi]


def _route_doubles_back_loop(
    points: list,
    mx: float,
    my: float,
    *,
    lateral_m: float = 300.0,
    min_run_m: float = 150.0,
    hairpin_deg: float = 150.0,
    step_m: float = 5.0,
    revisit_m: float = 60.0,
    min_end_ratio: float = 0.3,
) -> bool:
    """True when a route doubles back on itself.

    * loop: the route returns within ``revisit_m`` of a point it passed at least 300 m
      earlier (closing a loop or crossing itself), or its two ends are closer together
      than ``min_end_ratio`` of its length (curling back toward its own start);
    * hairpin: a turn of ``hairpin_deg`` or more between two segments longer than 3 m;
    * reversal: for at least ``min_run_m`` the route heads the opposite way (within 30
      degrees) within ``lateral_m`` of an earlier part of itself - back along the same
      street, the other carriageway, or a nearby parallel street or avenue (city
      avenues can be ~250 m apart).

    Same-direction parallel legs (a "staircase" through a street grid) are not doubling back.
    """
    pts = [(float(p[0]) * mx, float(p[1]) * my) for p in (points or [])]
    if len(pts) < 3:
        return False
    # Curling back toward its own start: on a line over 1 km, the two ends must be at least
    # ``min_end_ratio`` of the route length apart (an L is ~0.7, a wide U ~0.33, a loop ~0).
    total_m = sum(
        math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)
    )
    if total_m > 1000.0:
        ends_m = math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
        if ends_m < min_end_ratio * total_m:
            return True
    cos_hairpin = math.cos(math.radians(hairpin_deg))
    for i in range(1, len(pts) - 1):
        ax, ay = pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]
        bx, by = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        la, lb = math.hypot(ax, ay), math.hypot(bx, by)
        if la < 3.0 or lb < 3.0:
            continue
        if (ax * bx + ay * by) / (la * lb) <= cos_hairpin:
            return True

    samples = []  # (x, y, arc, ux, uy)
    arc = 0.0
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        seg = math.hypot(x2 - x1, y2 - y1)
        if seg <= 0:
            continue
        ux, uy = (x2 - x1) / seg, (y2 - y1) / seg
        n = max(1, int(seg // step_m))
        for k in range(n):
            t = k / n
            samples.append((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, arc + seg * t, ux, uy))
        arc += seg
    cos_rev = -math.cos(math.radians(30.0))
    lat2 = lateral_m * lateral_m
    revisit2 = revisit_m * revisit_m
    revisit_gap = max(4.0 * revisit_m, 300.0)  # arc distance that makes a nearby sample a "return"
    grid: dict[tuple[int, int], list[int]] = {}
    run = 0.0
    prev_flag = False
    for j, (x, y, s, ux, uy) in enumerate(samples):
        gx, gy = int(x // lateral_m), int(y // lateral_m)
        flagged = False
        for cx in (gx - 1, gx, gx + 1):
            for cy in (gy - 1, gy, gy + 1):
                for i in grid.get((cx, cy), ()):
                    xi, yi, si, uxi, uyi = samples[i]
                    d2 = (xi - x) ** 2 + (yi - y) ** 2
                    if d2 <= revisit2 and s - si >= revisit_gap:
                        return True  # came back to a place the route already passed (a loop)
                    if ux * uxi + uy * uyi > cos_rev:
                        continue  # not heading back the opposite way
                    if d2 <= lat2:
                        flagged = True
                        break
                if flagged:
                    break
            if flagged:
                break
        if flagged:
            run = run + step_m if prev_flag else step_m
            if run >= min_run_m:
                return True
        prev_flag = flagged
        grid.setdefault((gx, gy), []).append(j)
    return False

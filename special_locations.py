"""Special locations and uninhabited land: map features that shape where people are.

Both come from the map's preset file (read through map_preset_loader), never from this module:

* ``SPECIAL_LOCATIONS``: places such as airports or landmark office towers. Each is a dict::

      {'name': 'Example Airport', 'kind': 'airport', 'symbol': '✈',
       'lat': 40.69, 'lon': -74.17, 'radius_km': 1.5,
       'opens': 1928, 'closes': None,
       'population': {1928: 500, 1960: 15000, 2020: 40000}}

  An optional ``names`` dict ({year: name}) gives the name shown from each year on (a place
  renamed during the game); ``name`` stays its identity and the name before the first entry.

  ``kinds`` ({year: kind}) does the same for its kind. A place with ``reopens`` opens again in that
  year after closing in ``closes``; with ``'abandoned': True`` it stays on the map between the two (or
  for good), grey and without people.

  From ``opens`` (until ``closes``, if given) the place adds its population, interpolated
  between the listed years, to the population cells within ``radius_km`` of it, so it draws
  riders like any other population point. It appears on the map with its ``symbol``.

  The people of a special location are not residents: each travels there and home again every day
  (special_crowds, ridership_matrix). Those of a ``'kind': 'stadium'`` come only on
  ``event_days`` days a year (default game_presets.EVENT_DAYS_PER_YEAR); any place may set it.

* ``UNINHABITED_AREAS``: land where almost nobody lives (airfields, landfills, swamps, port and
  rail land). Dicts with a ``polygon`` of (lat, lon) points and an optional ``max_population``
  per cell (default UNINHABITED_MAX_POPULATION). Cells inside are held at that level.

* ``HYPOTHETICAL_LOCATIONS``: places that were never built, or not like this, in the same form. They
  belong only to games with counterfactual population, where every special location, real or
  hypothetical, waits until enough people live around it (open_special_locations).

The map keeps the population each special location added (``_special_location_shares``) so the
yearly update can take it out before growing the ordinary population and put the new amount back
afterwards: special locations follow their own schedule instead of compounding with growth.
"""
from __future__ import annotations

import math

UNINHABITED_MAX_POPULATION = 15   # people per cell on land with no houses
DEFAULT_RADIUS_KM = 1.0
DEFAULT_SYMBOL = '★'
# With counterfactual population a place is built only once PEOPLE_PER_VISITOR people for every one of
# its largest crowd live within NEEDED_WITHIN_MILES of it.
PEOPLE_PER_VISITOR = 20
NEEDED_WITHIN_MILES = {'office': 4.0, 'stadium': 6.0, None: 10.0}


def _preset_list(game_map, hook: str) -> list:
    try:
        from map_preset_loader import _preset_hook, _preset_name_of
        value = _preset_hook(_preset_name_of(game_map), hook, []) or []
    except Exception:
        value = []
    return [item for item in value if isinstance(item, dict)]


def _counterfactual(game_map) -> bool:
    return bool(getattr(game_map, '_population_centers', None))


def map_special_locations(game_map) -> list:
    """The map's special locations; with counterfactual population also its hypothetical ones."""
    locations = _preset_list(game_map, 'SPECIAL_LOCATIONS')
    if _counterfactual(game_map):
        locations = locations + _preset_list(game_map, 'HYPOTHETICAL_LOCATIONS')
    return [loc for loc in locations if 'lat' in loc and 'lon' in loc]


def people_needed(loc: dict) -> int:
    """How many people must live around a place before it is built (counterfactual population)."""
    schedule = loc.get('population') or {}
    return int(PEOPLE_PER_VISITOR * (max(schedule.values(), default=0) if isinstance(schedule, dict) else schedule))


def _needed_within_miles(loc: dict) -> float:
    return NEEDED_WITHIN_MILES.get(loc.get('kind'), NEEDED_WITHIN_MILES[None])


def open_special_locations(game_map, year: int) -> None:
    """With counterfactual population, build the places due by ``year`` that have people enough around
    them (``_special_opened``: {name: year}). They stay. Call it while no special crowds are counted."""
    if not _counterfactual(game_map):
        return
    opened = getattr(game_map, '_special_opened', None)
    if opened is None:               # (a game from before: what stood already stays)
        opened = {loc['name']: int(year) - 1 for loc in _preset_list(game_map, 'SPECIAL_LOCATIONS')
                  if getattr(game_map, '_special_locations_year', None) is not None
                  and location_population(loc, int(year) - 1) > 0}
    miles = float(game_map.miles_per_grid_unit())
    for loc in map_special_locations(game_map):
        if loc['name'] in opened or location_population(loc, year) <= 0:
            continue
        x, y = latlon_to_grid(game_map, float(loc['lat']), float(loc['lon']))
        reach = _needed_within_miles(loc) / miles
        around = sum(n for (cx, cy), n in game_map.population.items() if math.hypot(cx - x, cy - y) <= reach)
        if around >= people_needed(loc):
            opened = {**opened, loc['name']: int(year)}
    game_map._special_opened = opened


def is_built(game_map, loc: dict) -> bool:
    """Whether a place is there in this game (always so on a map with history's population)."""
    if not _counterfactual(game_map):
        return True
    opened = getattr(game_map, '_special_opened', None)
    return not loc.get('hypothetical') if opened is None else loc['name'] in opened


def missing_locations(game_map) -> list:
    return [loc for loc in _preset_list(game_map, 'SPECIAL_LOCATIONS') if not is_built(game_map, loc)]


def map_uninhabited_areas(game_map) -> list:
    return [a for a in _preset_list(game_map, 'UNINHABITED_AREAS') if len(a.get('polygon') or ()) >= 3]


def location_population(loc: dict, year: int) -> int:
    """People at a special location in ``year`` (0 before it opens or after it closes)."""
    year = int(year)
    opens = loc.get('opens')
    closes = loc.get('closes')
    if opens is not None and year < int(opens):
        return 0
    reopens = loc.get('reopens')
    if closes is not None and year >= int(closes) and (reopens is None or year < int(reopens)):
        return 0
    schedule = loc.get('population') or {}
    if isinstance(schedule, (int, float)):
        return max(0, int(schedule))
    points = sorted((int(y), float(p)) for y, p in schedule.items())
    if not points:
        return 0
    if year <= points[0][0]:
        return max(0, int(points[0][1]))
    for (y0, p0), (y1, p1) in zip(points, points[1:]):
        if year <= y1:
            t = (year - y0) / float(y1 - y0)
            return max(0, int(p0 + (p1 - p0) * t))
    return max(0, int(points[-1][1]))


def is_abandoned(loc: dict, year: int) -> bool:
    """Whether the place stands deserted in ``year`` (``'abandoned': True``, after ``closes``, before ``reopens``)."""
    if not loc.get('abandoned') or loc.get('closes') is None or int(year) < int(loc['closes']):
        return False
    return loc.get('reopens') is None or int(year) < int(loc['reopens'])


def active_locations(game_map, year: int) -> list:
    """[(location, population)] for the special locations open in ``year``."""
    out = []
    for loc in map_special_locations(game_map):
        pop = location_population(loc, year) if is_built(game_map, loc) else 0
        if pop > 0:
            out.append((loc, pop))
    return out


# --- geography -------------------------------------------------------------------------------

def _grid_to_latlon_fn(game_map):
    from map_preset_loader import get_map_bounds, get_preset_road_utils, _preset_name_of
    ru = get_preset_road_utils(game_map)
    if ru is not None and hasattr(ru, '_grid_to_latlon'):
        return lambda x, y: ru._grid_to_latlon(x, y, game_map, None)
    b = get_map_bounds(_preset_name_of(game_map)) or {}
    if not all(k in b for k in ('min_lat', 'max_lat', 'min_lon', 'max_lon')):
        return None
    w = max(1, int(getattr(game_map, 'width', 0) or b.get('width') or 1))
    h = max(1, int(getattr(game_map, 'height', 0) or b.get('height') or 1))
    return lambda x, y: (b['min_lat'] + (y / h) * (b['max_lat'] - b['min_lat']),
                         b['min_lon'] + (x / w) * (b['max_lon'] - b['min_lon']))


def latlon_to_grid(game_map, lat: float, lon: float):
    """Grid point for a lat/lon (inverts the map's own grid -> lat/lon conversion)."""
    to_latlon = _grid_to_latlon_fn(game_map)
    if to_latlon is None:
        return None
    w = float(getattr(game_map, 'width', 0) or 0)
    h = float(getattr(game_map, 'height', 0) or 0)
    if w <= 0 or h <= 0:
        return None
    lo_x, hi_x, lo_y, hi_y = -1.0, w + 1.0, -1.0, h + 1.0
    for _ in range(40):
        mx, my = (lo_x + hi_x) / 2.0, (lo_y + hi_y) / 2.0
        la, lo = to_latlon(mx, my)
        if lo < lon:
            lo_x = mx
        else:
            hi_x = mx
        if la < lat:
            lo_y = my
        else:
            hi_y = my
    return (lo_x + hi_x) / 2.0, (lo_y + hi_y) / 2.0


def _km_per_grid(game_map) -> float:
    try:
        return float(game_map.miles_per_grid_unit()) * 1.609344
    except Exception:
        try:
            from map_preset_loader import get_preset_miles_per_grid_unit, _preset_name_of
            return float(get_preset_miles_per_grid_unit(_preset_name_of(game_map))) * 1.609344
        except Exception:
            return 1.609344


def footprint_cells(game_map, loc: dict) -> list:
    """Population cells within the location's radius (the nearest land cell when none is)."""
    cache = getattr(game_map, '_special_location_cells', None)
    if not isinstance(cache, dict):
        cache = {}
        try:
            game_map._special_location_cells = cache
        except Exception:
            pass
    key = (loc.get('name'), float(loc['lat']), float(loc['lon']), float(loc.get('radius_km') or DEFAULT_RADIUS_KM))
    if key in cache:
        return cache[key]
    centre = latlon_to_grid(game_map, float(loc['lat']), float(loc['lon']))
    cells = []
    if centre is not None:
        cx, cy = centre
        r = float(loc.get('radius_km') or DEFAULT_RADIUS_KM) / max(1e-6, _km_per_grid(game_map))
        population = getattr(game_map, 'population', {}) or {}
        reach = int(math.ceil(r)) + 1
        for gx in range(int(math.floor(cx)) - reach, int(math.ceil(cx)) + reach + 1):
            for gy in range(int(math.floor(cy)) - reach, int(math.ceil(cy)) + reach + 1):
                if (gx, gy) in population and math.hypot(gx - cx, gy - cy) <= r:
                    cells.append((gx, gy))
        if not cells and population:
            cells = [min(population, key=lambda c: math.hypot(c[0] - cx, c[1] - cy))]
    cache[key] = cells
    return cells


# --- population ------------------------------------------------------------------------------

def remove_special_location_population(game_map) -> None:
    """Take out what the special locations added (before the ordinary population grows)."""
    shares = getattr(game_map, '_special_location_shares', None) or {}
    population = getattr(game_map, 'population', None)
    if population is None:
        return
    for cell, share in shares.items():
        if cell in population:
            population[cell] = max(1, int(population[cell]) - int(share))   # (never empty for good: 0 does not grow)
    game_map._special_location_shares = {}
    game_map._special_location_crowds = []


def add_special_location_population(game_map, year: int) -> None:
    """Add each open special location's population for ``year`` to its cells."""
    population = getattr(game_map, 'population', None)
    if population is None:
        return
    deleted = getattr(game_map, '_deleted_population_points', set()) or set()
    shares: dict = {}
    crowds: dict = {}
    from hostile_attack import remaining_share
    for loc, pop in active_locations(game_map, year):
        pop = int(pop * remaining_share(game_map, loc, year))
        cells = [c for c in footprint_cells(game_map, loc) if c not in deleted]
        if not cells:
            continue
        each, extra = divmod(int(pop), len(cells))
        for k, cell in enumerate(cells):
            add = each + (1 if k < extra else 0)
            if add > 0:
                shares[cell] = shares.get(cell, 0) + add
                days = event_days(loc)
                there = crowds.setdefault((loc.get('name') if days else None, days), {})
                there[cell] = there.get(cell, 0) + add
    for cell, add in shares.items():
        population[cell] = int(population.get(cell, 0)) + add
    game_map._special_location_shares = shares
    game_map._special_location_crowds = [(days, there) for (_name, days), there in crowds.items()]
    game_map._special_locations_year = int(year)


def event_days(loc: dict) -> int:
    """Days a year the location's crowd comes (stadiums); 0: every day."""
    if loc.get('event_days') is not None:
        return max(0, int(loc['event_days']))
    from game_presets import EVENT_DAYS_PER_YEAR
    return int(EVENT_DAYS_PER_YEAR) if loc.get('kind') == 'stadium' else 0


def special_crowds(game_map) -> list:
    """[(event days a year or 0 for every day, {cell: people})]: the crowds of the special locations
    in the map's population now (all daily ones together, each stadium on its own)."""
    crowds = getattr(game_map, '_special_location_crowds', None)
    if crowds is None:   # (a game saved before they were kept: one daily crowd until the year ends)
        shares = getattr(game_map, '_special_location_shares', None) or {}
        crowds = [(0, dict(shares))] if shares else []
    return crowds


def is_uninhabited(areas: list, lat: float, lon: float) -> bool:
    """True on the uninhabited land ``areas`` (a map's UNINHABITED_AREAS)."""
    from water_mask import _point_in_ring
    return any(_point_in_ring(lon, lat, [(b, a) for a, b in area['polygon']]) for area in areas)


def uninhabited_checker(game_map):
    """``limit(x, y)`` -> the population cap for a cell on uninhabited land, else None."""
    areas = map_uninhabited_areas(game_map)
    if not areas:
        return None
    to_latlon = _grid_to_latlon_fn(game_map)
    if to_latlon is None:
        return None
    polys = []
    for area in areas:
        pts = [(float(a), float(b)) for a, b in area['polygon']]
        lats = [p[0] for p in pts]
        lons = [p[1] for p in pts]
        cap = int(area.get('max_population', UNINHABITED_MAX_POPULATION))
        polys.append((min(lats), max(lats), min(lons), max(lons), pts, cap))

    def inside(lat, lon, pts):
        hit = False
        j = len(pts) - 1
        for i in range(len(pts)):
            (ai, bi), (aj, bj) = pts[i], pts[j]
            if (bi > lon) != (bj > lon) and lat < (aj - ai) * (lon - bi) / (bj - bi) + ai:
                hit = not hit
            j = i
        return hit

    def limit(x, y):
        lat, lon = to_latlon(float(x), float(y))
        caps = [cap for lat0, lat1, lon0, lon1, pts, cap in polys
                if lat0 <= lat <= lat1 and lon0 <= lon <= lon1 and inside(lat, lon, pts)]
        return min(caps) if caps else None

    return limit


def apply_uninhabited_areas(game_map) -> None:
    """Hold cells on uninhabited land (airfields, landfills, swamps...) to a handful of people."""
    population = getattr(game_map, 'population', None)
    if not population:
        return
    cells = getattr(game_map, '_uninhabited_cell_caps', None)
    if cells is None:
        limit = uninhabited_checker(game_map)
        cells = {}
        if limit is not None:
            for cell in population:
                cap = limit(*cell)
                if cap is not None:
                    cells[cell] = cap
        try:
            game_map._uninhabited_cell_caps = cells
        except Exception:
            pass
    for cell, cap in cells.items():
        if cell in population and population[cell] > cap:
            population[cell] = cap


def apply_map_population_features(game_map, year: int) -> None:
    """Uninhabited land held low, then special locations added (start of game and every year)."""
    remove_special_location_population(game_map)
    apply_uninhabited_areas(game_map)
    add_special_location_population(game_map, year)


def location_name(loc: dict, year: int) -> str:
    """The name a special location goes by in ``year``: its latest ``names`` entry at or before
    ``year``, else its ``name``."""
    name = str(loc.get('name') or '')
    names = loc.get('names') or {}
    for since in sorted(names):
        if int(since) <= int(year):
            name = str(names[since])
    return name


def location_kind(loc: dict, year: int) -> str:
    """The place's kind in ``year``: the latest entry of its ``kinds`` ({year: kind}), else its ``kind``."""
    kind = str(loc.get('kind') or '')
    kinds = loc.get('kinds') or {}
    for since in sorted(kinds):
        if not kind or int(since) <= int(year):
            kind = str(kinds[since])
    return kind


def map_markers(game_map, year: int) -> list:
    """Special locations open (or standing abandoned) in ``year`` for drawing: name, symbol, kind, lat,
    lon, radius, people."""
    abandoned = [(loc, 0) for loc in map_special_locations(game_map) if is_abandoned(loc, year) and is_built(game_map, loc)]
    return [
        {
            'name': location_name(loc, year),
            'symbol': str(loc.get('symbol') or DEFAULT_SYMBOL),
            'kind': location_kind(loc, year),
            'abandoned': is_abandoned(loc, year),
            'lat': float(loc['lat']),
            'lon': float(loc['lon']),
            'radius_m': float(loc.get('radius_km') or DEFAULT_RADIUS_KM) * 1000.0,
            'pop': int(pop),
            'event_days': event_days(loc),
        }
        for loc, pop in active_locations(game_map, year) + abandoned
    ]

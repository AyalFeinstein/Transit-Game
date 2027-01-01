"""Build the dated streets of the New York City (nyc_historic) and New York Metropolitan Zone
(ny_metro_region, and the smaller ny_metro_wide, ny_metro_large and ny_metro_historic of older saves) maps. For each map (MAPS):

    static/<map>_streets.js     what the map draws (land, water, parks, streets)
    <map>_roads.npz             the same streets for the game's rules (AI routes, bus lines...;
                                see dated_roads.py)

    pip install shapely          (needed only here, not by the game)
    python generate_nyc_historic_streets.py [nyc_historic | ny_metro_region | ny_metro_wide | ny_metro_large | ny_metro_historic]

Both files come from the same pieces with the same years, so a street that is not drawn does not
exist for the rules either. Geometry comes from OpenStreetMap (Overpass API; answers are kept in
.osm_road_tiles/, so only the first run downloads); the years are estimates, see nyc_street_dates.py.

Only streets that still exist can be shown: demolished ones are not in OSM. The city map keeps side
streets in the five boroughs only; elsewhere (New Jersey, Westchester, Nassau) main roads and
highways. The metropolitan map has them all.
"""
import collections
import heapq
import importlib
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import numpy as np
import shapely
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import linemerge, nearest_points, polygonize, unary_union

import nyc_street_dates as dates
from dated_roads import save_dated_roads
from nyc_long_roads import LATER_ROADS, LONG_ROADS

_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(_DIR, '.osm_road_tiles')
OVERPASS_URL = 'https://overpass-api.de/api/interpreter'

_REGION = '(40.47,-74.32,40.94,-73.68)'
_MINOR = ('way["highway"~"^(tertiary|unclassified|residential|living_street|motorway_link|trunk_link|primary_link'
          '|secondary_link|tertiary_link)$"]')
_PARK = '["leisure"~"^(park|nature_reserve|golf_course)$"]' + _REGION
QUERIES = {
    'historic_manhattan': 'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential'
                          '|living_street|pedestrian|motorway_link|trunk_link|primary_link|secondary_link'
                          '|tertiary_link)$"](40.680,-74.050,40.885,-73.902);out tags geom;',
    'historic_main_roads': f'way["highway"~"^(motorway|trunk|primary|secondary)$"]{_REGION};out tags geom;',
    'historic_minor_staten_island': _MINOR + '(40.49,-74.26,40.655,-74.05);out tags geom;',
    'historic_minor_brooklyn': _MINOR + '(40.56,-74.05,40.74,-73.88);out tags geom;',
    'historic_minor_queens_north': _MINOR + '(40.70,-73.965,40.805,-73.70);out tags geom;',
    'historic_minor_queens_south': _MINOR + '(40.54,-73.89,40.70,-73.70);out tags geom;',
    'historic_minor_bronx': _MINOR + '(40.785,-73.935,40.92,-73.74);out tags geom;',
    # Stretches of the streets above that have another class today: without them the streets have holes.
    'historic_other_classes': f'(way["highway"~"^(pedestrian|busway|construction)$"]["name"]{_REGION};'
                              f'way["highway"~"^(tertiary|unclassified)$"]["name"]{_REGION};);out tags geom;',
    # Stretches closed to cars or privately kept today (load_pieces keeps those that continue a street).
    'historic_closed_stretches': f'way["highway"~"^(service|footway|cycleway|steps)$"]["name"]["footway"!="sidewalk"]{_REGION};'
                                 'out tags geom;',
    'historic_park_areas': f'(way{_PARK};relation{_PARK};way["landuse"="cemetery"]{_REGION};'
                           f'relation["landuse"="cemetery"]{_REGION};);out geom;',
    'historic_places': '(' + ''.join(
        f'{kind}["aeroway"~"^(aerodrome|runway|terminal)$"]{_REGION};'
        f'{kind}["name"~"^(Brooklyn Navy Yard|Yankee Stadium|MetLife Stadium|Meadowlands Racetrack|American Dream|'
        f'Rockefeller Center|Port Newark.*|Port Elizabeth.*|Elizabeth.*Marine Terminal|Ellis Island|'
        f'World Trade Center|One World Trade Center|Luna Park|Deno.s Wonder Wheel.*|Coney Island Beach.*)$"]{_REGION};'
        for kind in ('way', 'relation')) + ');out geom;',
    'historic_boroughs': 'relation["boundary"="administrative"]["name"~"^(Manhattan|Brooklyn|Queens|The Bronx|Bronx'
                         f'|Staten Island)$"]{_REGION};out geom;',
}

_METRO_LATS, _METRO_LONS = (40.40, 40.85, 41.25, 41.85), (-74.53, -74.0, -73.45, -72.85, -71.90)
_NAMED_PARK = '["leisure"~"^(park|nature_reserve|golf_course)$"]["name"]'
for _i, (_s, _n) in enumerate(zip(_METRO_LATS, _METRO_LATS[1:])):
    for _j, (_w, _e) in enumerate(zip(_METRO_LONS, _METRO_LONS[1:])):
        _tile = f'({_s},{_w},{_n},{_e})'
        QUERIES[f'metro_roads_{_i}{_j}'] = (
            'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|motorway_link|trunk_link|primary_link'
            f'|secondary_link|tertiary_link|pedestrian|busway)$"]{_tile};out tags geom;')
        QUERIES[f'metro_parks_{_i}{_j}'] = (
            f'(way{_NAMED_PARK}{_tile};relation{_NAMED_PARK}{_tile};way["landuse"="cemetery"]["name"]{_tile};'
            f'relation["landuse"="cemetery"]["name"]{_tile};'
            f'relation["boundary"~"^(national_park|protected_area)$"]["name"]{_tile};);out geom;')
# The side streets there, in smaller tiles (there are many more of them).
_SIDE_LATS = (40.40, 40.62, 40.74, 40.85, 41.00, 41.15, 41.35, 41.60, 41.86)
_SIDE_LONS = (-74.53, -74.25, -74.0, -73.70, -73.45, -73.15, -72.85, -72.40, -71.90)
for _i, (_s, _n) in enumerate(zip(_SIDE_LATS, _SIDE_LATS[1:])):
    for _j, (_w, _e) in enumerate(zip(_SIDE_LONS, _SIDE_LONS[1:])):
        QUERIES[f'metro_side_streets_{_i}{_j}'] = (
            f'way["highway"~"^(unclassified|residential|living_street)$"]({_s},{_w},{_n},{_e});out tags geom;')
# The strip past Montauk that only the large map has.
_EAST = '(40.4,-71.9,41.86,-71.74)'
QUERIES['metro_roads_east'] = (
    'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|motorway_link|trunk_link|primary_link'
    f'|secondary_link|tertiary_link|pedestrian|busway)$"]{_EAST};out tags geom;')
QUERIES['metro_side_streets_east'] = f'way["highway"~"^(unclassified|residential|living_street)$"]{_EAST};out tags geom;'
QUERIES['metro_parks_east'] = (
    f'(way{_NAMED_PARK}{_EAST};relation{_NAMED_PARK}{_EAST};way["landuse"="cemetery"]["name"]{_EAST};'
    f'relation["landuse"="cemetery"]["name"]{_EAST};'
    f'relation["boundary"~"^(national_park|protected_area)$"]["name"]{_EAST};);out geom;')
# The strips around it that only the wide map has.
_WIDE = {'west': '(40.285,-74.70,41.91,-74.53)', 'south': '(40.285,-74.53,40.40,-71.72)',
         'north': '(41.86,-74.53,41.91,-71.72)', 'far_east': '(40.40,-71.74,41.86,-71.72)'}
# The strips around that one that only the region map has.
_REGION_STRIPS = {
    'southwest': '(40.04,-75.285,40.50,-74.70)', 'west': '(40.50,-75.285,41.20,-74.70)',
    'northwest': '(41.20,-75.285,42.166,-74.70)', 'south': '(40.04,-74.70,40.285,-71.272)',
    'north': '(41.91,-74.70,42.166,-73.30)', 'northeast': '(41.91,-73.30,42.166,-71.272)',
    'east': '(40.285,-71.72,41.91,-71.272)'}
for _side, _tile in [(f'wide_%s_{k}', v) for k, v in _WIDE.items()] + [(f'region_%s_{k}', v) for k, v in _REGION_STRIPS.items()]:
    QUERIES[_side % 'roads'] = (
        'way["highway"~"^(motorway|trunk|primary|secondary|tertiary|motorway_link|trunk_link|primary_link'
        f'|secondary_link|tertiary_link|pedestrian|busway)$"]{_tile};out tags geom;')
    QUERIES[_side % 'side_streets'] = f'way["highway"~"^(unclassified|residential|living_street)$"]{_tile};out tags geom;'
    QUERIES[_side % 'parks'] = (
        f'(way{_NAMED_PARK}{_tile};relation{_NAMED_PARK}{_tile};way["landuse"="cemetery"]["name"]{_tile};'
        f'relation["landuse"="cemetery"]["name"]{_tile};'
        f'relation["boundary"~"^(national_park|protected_area)$"]["name"]{_tile};);out geom;')
QUERIES['metro_airports'] = '(' + ''.join(
    f'{kind}["aeroway"~"^(aerodrome|runway|terminal)$"](around:3000,{at});'
    for at in ('41.0670,-73.7076', '40.7952,-73.1002', '41.2638,-72.8868') for kind in ('way', 'relation')) + ');out geom;'

_CITY_ROADS = [k for k in QUERIES if k.startswith('historic_') and k not in (
    'historic_park_areas', 'historic_places', 'historic_boroughs')]
MAPS = {
    'nyc_historic': {
        'area': (-74.45, 40.42, -73.62, 40.97),      # (west, south, east, north): a little more than the map's bounds
        'roads': _CITY_ROADS, 'side_streets': False, 'parks': ['historic_park_areas'], 'places': ['historic_places'],
        'special_locations_from': 'map_presets_nyc', 'river_areas': False,
    },
    'ny_metro_historic': {
        'area': (-74.53, 40.40, -71.90, 41.86),
        'roads': _CITY_ROADS + [k for k in QUERIES if k.startswith(('metro_roads', 'metro_side_streets')) and not k.endswith('_east')],
        'side_streets': True,
        'parks': ['historic_park_areas'] + [k for k in QUERIES if k.startswith('metro_parks') and not k.endswith('_east')],
        'places': ['historic_places', 'metro_airports'],
        'special_locations_from': 'map_presets_ny_metro', 'river_areas': True,
    },
}
MAPS['ny_metro_large'] = {
    **MAPS['ny_metro_historic'],
    'area': (-74.53, 40.40, -71.78, 41.86),
    'roads': MAPS['ny_metro_historic']['roads'] + ['metro_roads_east', 'metro_side_streets_east'],
    'parks': MAPS['ny_metro_historic']['parks'] + ['metro_parks_east'],
}
MAPS['ny_metro_wide'] = {
    **MAPS['ny_metro_large'],
    'area': (-74.69, 40.295, -71.73, 41.90),
    'roads': MAPS['ny_metro_large']['roads'] + [k for k in QUERIES if k.startswith(('wide_roads', 'wide_side_streets'))],
    'parks': MAPS['ny_metro_large']['parks'] + [k for k in QUERIES if k.startswith('wide_parks')],
}
MAPS['ny_metro_region'] = {
    **MAPS['ny_metro_wide'],
    'area': (-75.275, 40.05, -71.28, 42.156),
    'roads': MAPS['ny_metro_wide']['roads'] + [k for k in QUERIES if k.startswith(('region_roads', 'region_side_streets'))],
    'parks': MAPS['ny_metro_wide']['parks'] + [k for k in QUERIES if k.startswith('region_parks')],
}
MAP_NAME = sys.argv[1] if len(sys.argv) > 1 else 'nyc_historic'
if MAP_NAME not in MAPS:
    raise SystemExit(f'No such map: {MAP_NAME} (one of {", ".join(MAPS)})')
MAP = MAPS[MAP_NAME]
AREA = MAP['area']
DRAWN_FILE = os.path.join(_DIR, 'static', f'{MAP_NAME}_streets.js')
RULES_FILE = os.path.join(_DIR, f'{MAP_NAME}_roads.npz')
SPECIAL_LOCATIONS = importlib.import_module(MAP['special_locations_from']).SPECIAL_LOCATIONS

RANKS = {'motorway': 3, 'trunk': 3, 'primary': 2, 'secondary': 2, 'tertiary': 1}   # line weight; others 0
_PLAZA = re.compile(r'(POPS|[Pp]laza|Courtyard|Commons|Seating|Arches|Arcade|Pier |Stairs|Battery$|Boathouse|Park$|Walk$|'
                    r'Triangle|Fort Clinton|Linden Terrace)')
AREA_CELL = 0.005            # side streets are dated by ~500 m squares, so a neighbourhood opens together
YEAR_STEP = 2                # estimated years are rounded to this (every change of the network costs the AI time)
OLD_ROAD = 1800              # roads this old were unbroken: gaps left by today's plazas are bridged
MAX_BREAK_M = 40              # a street that stops and goes on this near was one street
SAME_STREET = 150 / 100000   # pieces of one name this close together are one street
MAX_GAP = 350 / 100000       # degrees, about 350 m
MAX_SEGMENT = 200 / 100000   # the rules take longer straight segments for jumps in the data


def fetch(key: str) -> list:
    """The OSM elements of one query, downloaded once."""
    path = os.path.join(CACHE_DIR, key + '.json')
    if not os.path.exists(path):
        body = urllib.parse.urlencode({'data': '[out:json][timeout:170];' + QUERIES[key]}).encode()
        request = urllib.request.Request(OVERPASS_URL, body, {'User-Agent': 'street-history-prototype/0.2'})
        for attempt in range(6):
            try:
                raw = urllib.request.urlopen(request, timeout=200).read()
                if json.loads(raw).get('remark'):
                    raise OSError('incomplete answer from the server')
                break
            except (OSError, ValueError) as e:
                if attempt == 5:
                    raise
                print(f'{key}: {e}; retrying', flush=True)
                time.sleep(15 * 2 ** attempt)
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(path, 'wb') as f:
            f.write(raw)
    with open(path, encoding='utf-8') as f:
        return json.load(f)['elements']


def element_area(element: dict):
    """Polygon of a closed way or multipolygon relation (None when it does not close)."""
    if element['type'] == 'way':
        points = [(p['lon'], p['lat']) for p in element['geometry']]
        return shapely.make_valid(Polygon(points)) if len(points) > 3 and points[0] == points[-1] else None
    sides = {'outer': [], 'inner': []}
    for member in element.get('members', ()):
        points = [(p['lon'], p['lat']) for p in member.get('geometry') or ()]
        if member['type'] == 'way' and len(points) > 1:
            sides['inner' if member.get('role') == 'inner' else 'outer'].append(LineString(points))
    outer = unary_union(list(polygonize(unary_union(sides['outer'])))) if sides['outer'] else None
    if outer is None or outer.is_empty:
        return None
    if sides['inner']:
        outer = outer.difference(unary_union(list(polygonize(unary_union(sides['inner'])))))
    return outer


def polygons(shape) -> list:
    if isinstance(shape, Polygon):
        return [shape]
    return [g for g in getattr(shape, 'geoms', ()) if isinstance(g, Polygon)]


def load_land_and_lakes() -> tuple:
    """(land polygons: the coastline cut to AREA, lakes and reservoirs)"""
    with open(os.path.join(_DIR, 'ny_metro_osm_relation_polygons.json'), encoding='utf-8') as f:
        data = json.load(f)
    from map_presets_ny_water_utils import WATER_MASK
    frame = box(*AREA)
    coast = [LineString(w) for w in data['metro_coastline'] if len(w) > 1]
    faces = polygonize(unary_union([c.intersection(frame) for c in coast if c.intersects(frame)] + [frame.exterior]))
    land = []
    for face in faces:
        p = face.representative_point()
        if face.area > 1e-8 and not WATER_MASK._sea_side(p.x, p.y):
            land.append(face)
    rings = data['metro_natural_water'] + (data['metro_river_areas'] if MAP['river_areas'] else [])
    lakes = [Polygon(r) for r in rings if len(r) > 3]
    return land, [p for p in lakes if p.is_valid and p.intersects(frame) and p.area > 2e-6]


# ---------------------------------------------------------------- years
_AREAS = np.array(dates.AREA_YEARS)


def round_year(year: float) -> int:
    return int(round(year / YEAR_STEP)) * YEAR_STEP


def area_year(lon: float, lat: float) -> float:
    """Year the side streets around a place were laid out (dates.AREA_YEARS)."""
    lon, lat = (math.floor(lon / AREA_CELL) + 0.5) * AREA_CELL, (math.floor(lat / AREA_CELL) + 0.5) * AREA_CELL
    d2 = ((_AREAS[:, 0] - lat) * 111) ** 2 + ((_AREAS[:, 1] - lon) * 84.2) ** 2 + 0.01
    near = np.argsort(d2)[:3]
    return float((_AREAS[near, 2] / d2[near]).sum() / (1 / d2[near]).sum())


def street_number(lon: float, lat: float) -> tuple:
    """(street number, metres east of Fifth Avenue) on Manhattan's grid, 29 degrees off north."""
    x, y = (lon + 73.9911) * 84200, (lat - 40.7359) * 111000     # from Fifth Avenue and 14th Street
    return 14 + (x * 0.4848 + y * 0.8746) / 79.3, x * 0.8746 - y * 0.4848


def grid_year(name: str, lon: float, lat: float) -> float:
    """Year of a street on Manhattan Island, by its place on the grid."""
    s, east = street_number(lon, lat)
    if lon < -74.0150 and 40.7045 < lat < 40.7185:
        return 1985                                              # Battery Park City
    numbered = re.match(r'(East|West) (\d+)(st|nd|rd|th) Street', name)
    if numbered:                                                 # the same year along the whole street
        s, east = int(numbered[2]), 1 if numbered[1] == 'East' else -1
    else:
        s = (math.floor(s / 4) + 0.5) * 4
    table = dates.EAST_SIDE if east > 0 else dates.WEST_SIDE
    year = float(np.interp(s, [t[0] for t in table], [t[1] for t in table]))
    if s > 2 and re.search(r'\b(Avenue|Boulevard|Central Park West)\b', name):
        year -= dates.AVENUE_LEAD_YEARS
    return year


def outer_highway_year(p):
    """Year of a highway outside the boroughs by its own entries there (None without one)."""
    for words, (toward, stages) in dates.OUTER_HIGHWAY_STAGES.items():
        if words in p.name:
            at = p.mid.x if toward == 'east' else p.mid.y
            return max((s for s in stages if s[0] <= at), default=stages[0])[1]
    for words, year in dates.OUTER_HIGHWAY_NAMES:
        if words in p.name:
            return year
    if p.kind in ('motorway', 'trunk') and not in_region(p.mid.x, p.mid.y):
        for part in p.ref.split(';'):
            number = ' '.join(part.split()[:2])
            if number in dates.OUTER_HIGHWAY_REFS:
                return dates.OUTER_HIGHWAY_REFS[number]
    return None


def in_region(x: float, y: float) -> bool:
    west, south, east, north = dates.CITY_REGION
    return west <= x <= east and south <= y <= north


def highway_year(name: str, ref: str, kind: str):
    """Year of a bridge, tunnel or highway; None for an ordinary street."""
    if name in dates.CROSSING_YEARS:
        return dates.CROSSING_YEARS[name]
    for words, year in dates.HIGHWAY_NAMES:
        if words in name:
            return year
    if kind == 'motorway' or not name:
        for part in ref.split(';'):
            number = ' '.join(part.split()[:2])
            if number in dates.HIGHWAY_REFS:
                return dates.HIGHWAY_REFS[number]
        if kind == 'motorway':
            return dates.MOTORWAY_DEFAULT
        if kind in ('trunk', 'primary', 'secondary'):
            return dates.NUMBERED_ROAD_DEFAULT if ref else dates.UNNAMED_ROAD_DEFAULT
    return None


# ---------------------------------------------------------------- streets
class Piece:
    """One OSM way while it is being dated."""
    __slots__ = ('name', 'kind', 'ref', 'line', 'mid', 'borough', 'year', 'rank', 'highway')

    def __init__(self, tags, line):
        self.name, self.kind, self.ref = tags.get('name') or '', tags['highway'], tags.get('ref') or ''
        if self.kind == 'construction':
            self.kind = tags.get('construction') or 'residential'
        self.rank = RANKS.get(self.kind, 0)
        self.line, self.mid = line, line.interpolate(0.5, normalized=True)
        self.borough, self.year, self.highway = '', None, False


def same_streets(pieces: list) -> list:
    """The pieces grouped into streets: one name, each piece near another (both sides of a divided
    road are one street; two streets of the same name in different places are not)."""
    by_name = collections.defaultdict(list)
    for p in pieces:
        by_name[p.name].append(p)
    streets = []
    for group in by_name.values():
        lines = np.array([p.line for p in group], dtype=object)
        tree, seen = shapely.STRtree(lines), set()
        near = collections.defaultdict(list)
        for a, b in tree.query(lines, predicate='dwithin', distance=SAME_STREET).T:
            near[a].append(b)
        for start in range(len(group)):
            if start in seen:
                continue
            seen.add(start)
            street, todo = [], [start]
            while todo:
                i = todo.pop()
                street.append(group[i])
                fresh = [j for j in near[i] if j not in seen]
                seen.update(fresh)
                todo += fresh
            streets.append(street)
    return streets


CLOSED_KINDS = ('service', 'footway', 'cycleway', 'steps')


def continuing_stretches(pieces: list, closed: list) -> list:
    """The stretches closed to cars today (Park Row by the police headquarters) that lead on from the end
    of a street of the same name to another street, in one or several pieces; the others are paths,
    driveways and car parks named after a street."""
    ends, corners = collections.Counter(), set()
    for p in pieces:
        points = list(p.line.coords)
        for i, c in enumerate(points):
            ends[p.name, c] += 1 if i in (0, len(points) - 1) else 2
            corners.add(c)
    names = {p.name for p in pieces if p.name}
    at = collections.defaultdict(list)
    for q in closed:
        if q.name in names:
            for c in (q.line.coords[0], q.line.coords[-1]):
                at[q.name, c].append(q)
    kept, seen = [], set()
    for q in closed:
        if id(q) in seen or q.name not in names:
            continue
        group, todo = [], [q]
        seen.add(id(q))
        while todo:
            r = todo.pop()
            group.append(r)
            for c in (r.line.coords[0], r.line.coords[-1]):
                for other in at[q.name, c]:
                    if id(other) not in seen:
                        seen.add(id(other))
                        todo.append(other)
        tips = {c for r in group for c in (r.line.coords[0], r.line.coords[-1])}
        if any(ends[q.name, c] == 1 for c in tips) and sum(c in corners for c in tips) > 1:
            for r in group:
                r.kind, r.rank = 'residential', 0
            kept += group
    return kept


def load_pieces(boroughs: dict) -> list:
    """Every street piece the map keeps, and a printed account of the ones it does not."""
    seen, dropped = set(), collections.Counter()
    pieces, closed = [], []
    for key in MAP['roads']:
        for way in fetch(key):                         # (one answer at a time: together they fill the memory)
            if way['id'] in seen:
                continue
            seen.add(way['id'])
            tags = way['tags']
            if tags['highway'] == 'pedestrian':
                if tags.get('area') == 'yes' or not tags.get('name') or _PLAZA.search(tags['name']):
                    dropped['pedestrian plazas and unnamed paths'] += 1
                    continue
            points = [(round(p['lon'], 6), round(p['lat'], 6)) for p in way['geometry']]
            if len(points) > 1:
                (closed if tags['highway'] in CLOSED_KINDS else pieces).append(Piece(tags, LineString(points)))
    kept_closed = continuing_stretches(pieces, closed)
    print(f'{len(kept_closed)} stretches closed to cars today continue a street')
    pieces += kept_closed
    mids = shapely.points([(p.mid.x, p.mid.y) for p in pieces])
    for borough, shape in boroughs.items():
        for i in np.flatnonzero(shapely.contains(shape, mids)):
            pieces[i].borough = borough
    if MAP['side_streets']:
        uses = collections.Counter(c for p in pieces for c in set(p.line.coords))
        # (a nameless lane is kept only where it joins two streets)
        kept = [p for p in pieces if p.borough or p.name or p.kind in RANKS or p.kind.endswith('_link')
                or min(uses[p.line.coords[0]], uses[p.line.coords[-1]]) > 1]
        simplify(kept)
        links = close_breaks(kept)
        print(f'{len(kept)} pieces kept; {len(links)} short breaks closed', flush=True)
        return kept + links
    # Outside the boroughs only main roads are kept, but whole: with their stretches of a lower class.
    def main_road(p):
        return p.kind in ('motorway', 'trunk', 'primary', 'secondary')
    whole = set()
    for street in same_streets([p for p in pieces if p.name]):
        if any(main_road(p) for p in street):
            whole.update(id(p) for p in street)
    kept, others = [], []
    for p in pieces:
        side_street = not p.borough and not main_road(p) and not p.kind.endswith('_link') and id(p) not in whole
        (others if side_street else kept).append(p)
    lead_on = leading_on(kept, others)
    kept += lead_on
    print(f'{len(lead_on)} side streets kept where a main road goes on as one')
    dropped['side streets outside the five boroughs'] = len(others) - len(lead_on)
    print(f'{len(seen)} OSM ways, {len(kept)} kept; left out: {dict(dropped)}')
    links = close_breaks(kept)
    print(f'{len(links)} short breaks closed')
    return kept + links


LEAD_ON = 4.0 / 97            # degrees (about 4 km): how far a main road is followed under other names


def leading_on(kept: list, others: list) -> list:
    """The stretches of the streets in ``others`` along which a main road that stops goes on to
    another of the ``kept`` streets, the shortest way."""
    uses = collections.Counter(c for p in kept for c in set(p.line.coords))
    at = collections.defaultdict(list)
    for i, p in enumerate(others):
        points = list(p.line.coords)
        for k, (a, b) in enumerate(zip(points, points[1:])):
            at[a].append((i, k, b))
            at[b].append((i, k, a))
    used = collections.defaultdict(set)
    for p in kept:
        for end in (p.line.coords[0], p.line.coords[-1]):
            if uses[end] > 1 or end not in at or p.kind.endswith('_link'):
                continue
            best, heap, came, seen = {end: 0.0}, [(0.0, end)], {}, set()
            while heap:
                cost, c = heapq.heappop(heap)
                if c in seen:
                    continue
                seen.add(c)
                if c != end and uses[c]:
                    while c != end:
                        c, i, k = came[c]
                        used[i].add(k)
                    break
                for i, k, d in at[c]:
                    total = cost + math.dist(c, d)
                    if total <= LEAD_ON and total < best.get(d, math.inf):
                        best[d], came[d] = total, (c, i, k)
                        heapq.heappush(heap, (total, d))
    result = []
    for i, stretches in used.items():
        p, points = others[i], list(others[i].line.coords)
        for k in sorted(stretches):
            if k - 1 in stretches:
                continue
            last = k
            while last + 1 in stretches:
                last += 1
            q = Piece({'highway': p.kind, 'name': p.name, 'ref': p.ref}, LineString(points[k:last + 2]))
            q.borough = p.borough
            result.append(q)
    return result


SIMPLER = 3 / 100000           # degrees (about 3 m): how far a simplified road may stray


def simplify(pieces: list) -> None:
    """Fewer points for the roads outside the boroughs. The corners where streets meet all stay."""
    uses = collections.Counter(c for p in pieces for c in p.line.coords)
    for p in pieces:
        points = list(p.line.coords)
        if p.borough or len(points) < 3:
            continue
        corners = [0] + [k for k in range(1, len(points) - 1) if uses[points[k]] > 1] + [len(points) - 1]
        line = points[:1]
        for a, b in zip(corners, corners[1:]):
            line += LineString(points[a:b + 1]).simplify(SIMPLER).coords[1:] if b - a > 1 else points[b:b + 1]
        p.line = LineString(line)
        p.mid = p.line.interpolate(0.5, normalized=True)


def cut_to_map(pieces: list) -> list:
    """The pieces without what lies beyond the map's edge."""
    frame, result = box(*AREA), []
    for p in pieces:
        if frame.contains(p.line):
            result.append(p)
            continue
        for line in getattr(p.line.intersection(frame), 'geoms', [p.line.intersection(frame)]):
            if isinstance(line, LineString) and not line.is_empty:
                q = Piece({'highway': p.kind, 'name': p.name, 'ref': p.ref}, line)
                q.borough = p.borough
                result.append(q)
    return result


def close_breaks(pieces: list) -> list:
    """Straight pieces over the breaks where a street stops at two ends that face each other: today's
    barriers and corners of plazas. Short breaks only, but any up to MAX_GAP on the oldest roads."""
    ends_at = collections.Counter()
    for p in pieces:
        points = list(p.line.coords)
        for i, c in enumerate(points):
            ends_at[p.name, c] += 1 if i in (0, len(points) - 1) else 2
    metres = np.array([84200.0, 111000.0])
    stops, by_name = collections.defaultdict(list), collections.defaultdict(list)
    for p in pieces:
        if not p.name or p.kind.endswith('_link'):
            continue
        by_name[p.name].append(p.line)
        c = p.line.coords
        for end, inner in ((c[0], c[1]), (c[-1], c[-2])):
            if ends_at[p.name, end] == 1:
                stops[p.name].append((p, end, np.subtract(end, inner) * metres))
    found = []
    for name, ends in stops.items():
        cells = collections.defaultdict(list)          # (only ends near each other are compared)
        for i, (_p, a, _u) in enumerate(ends):
            cells[int(a[0] // (2 * MAX_GAP)), int(a[1] // (2 * MAX_GAP))].append(i)
        for i, (p, a, u) in enumerate(ends):
            known = dates.STREET_YEARS.get(p.borough, {}).get(name)
            old = known and (known if isinstance(known, int) else min(y for _s, y in known)) <= OLD_ROAD
            limit = MAX_GAP * 100000 if old else MAX_BREAK_M
            x, y = int(a[0] // (2 * MAX_GAP)), int(a[1] // (2 * MAX_GAP))
            for j in sorted(j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in cells.get((x + dx, y + dy), ()) if j < i):
                _q, b, w = ends[j]
                v = np.subtract(b, a) * metres
                d = math.hypot(*v)
                if not 0 < d <= limit:
                    continue
                facing = min(u @ v / (math.hypot(*u) * d), -(w @ v) / (math.hypot(*w) * d))
                if facing > 0.8:
                    found.append((d, name, i, j, p, a, b))
    found.sort(key=lambda f: f[0])
    links, used = [], set()
    for d, name, i, j, p, a, b in found:
        if (name, i) in used and (name, j) in used:
            continue
        used.update(((name, i), (name, j)))
        line = LineString([a, b])
        if d > MAX_BREAK_M:                      # the other side of the road may run through here
            beside = unary_union([ln for ln in by_name[name] if ln.distance(line) < 0.0003]).buffer(0.00018)
            if line.intersection(beside).length > 0.7 * line.length:
                continue
        link = Piece({'highway': p.kind, 'name': name, 'ref': p.ref}, line)
        link.borough = p.borough
        links.append(link)
    return links


def date_pieces(pieces: list, manhattan) -> None:
    on_island = shapely.contains(manhattan.buffer(0.0003), shapely.points([(p.mid.x, p.mid.y) for p in pieces]))
    # A street counts as a main road if most of it is one, so its class changing on the way makes no difference.
    main_rank, km = {}, {}
    for street in same_streets([p for p in pieces if p.name]):
        total = sum(p.line.length for p in street)
        rank = max(r for r in range(4) if sum(p.line.length for p in street if p.rank >= r) * 2 >= total)
        for p in street:
            main_rank[id(p)], km[id(p)] = rank, total * 97
    for p, island in zip(pieces, on_island):
        if p.kind.endswith('_link'):
            continue
        later = None if p.borough else later_road_year(p)
        if later is not None and not (p.name and highway_year(p.name, p.ref, p.kind)):
            p.year, p.highway = later, later >= 1900 or p.kind in ('motorway', 'trunk')
            continue
        if not p.name and p.kind not in ('motorway', 'trunk'):
            continue                             # a bit of an intersection: dated by the streets it joins
        p.year = None if p.borough else outer_highway_year(p)
        for name, (west, south, east, north), year in dates.LATER_STRETCHES:
            if p.name == name and west <= p.mid.x <= east and south <= p.mid.y <= north:
                p.year = year
        if p.year is None:
            p.year = highway_year(p.name, p.ref, p.kind)
        p.highway = p.year is not None
        if p.year is None and not p.borough:
            p.year = outer_road_year(p, main_rank.get(id(p), 0), km.get(id(p), 0))
        known = dates.STREET_YEARS.get(p.borough, {}).get(p.name)
        if p.year is not None:
            continue
        if isinstance(known, list):
            place = street_number(p.mid.x, p.mid.y)[0] if p.borough == 'Manhattan' else p.mid.y
            p.year = max((k for k in known if k[0] <= place), default=known[0])[1]
        elif known:
            p.year = known
        elif island and p.borough == 'Manhattan':
            p.year = round_year(grid_year(p.name, p.mid.x, p.mid.y))
        else:
            lead = dates.MAIN_ROAD_LEAD_YEARS if main_rank.get(id(p), 0) >= 2 else 0
            p.year = round_year(area_year(p.mid.x, p.mid.y) - lead)
    join_unnamed_highways(pieces)
    pieces[:] = open_long_roads(pieces)
    pieces[:] = open_without_holes(pieces)
    date_ramps(pieces)
    pieces[:] = open_connected(pieces)
    pieces[:] = carry_ends_on(pieces)
    pieces[:] = no_loose_ends(pieces)


_OUTER_ROADS = [(re.compile(pattern), year) for pattern, year in dates.OUTER_ROADS]
_MODERN_ROAD = re.compile(dates.MODERN_ROAD)


def outer_road_year(p, rank: int, km: float):
    """Year of a road outside the boroughs: its own entry, or that of the old country roads for a
    through road. ``rank`` and ``km``: of the whole street it is part of."""
    if in_region(p.mid.x, p.mid.y):
        known = dates.STREET_YEARS[''].get(p.name)
        if known:
            return known
    for pattern, year in _OUTER_ROADS:
        if pattern.fullmatch(p.name):
            return year if rank or km > 1 else None
    by_area = area_year(p.mid.x, p.mid.y) - (dates.MAIN_ROAD_LEAD_YEARS if rank else 0)
    if rank and _MODERN_ROAD.fullmatch(p.name):
        return round_year(max(by_area, dates.MODERN_ROAD_FIRST))
    if rank and (p.ref or km > dates.THROUGH_ROAD_KM):
        return round_year(min(by_area, dates.THROUGH_ROAD_YEARS[rank]))
    return round_year(by_area)


_LATER_ROADS = [(re.compile(pattern), box, year) for pattern, box, year in LATER_ROADS]
_ROAD_NUMBER = re.compile(r"(?:(?:United States|U\.?S\.?|State|County|New Jersey|New York|Interstate) )?(?:Route|Highway) (?:US )?(\d+\w?)"
                          r"(?: (?:North|South|East|West|Truck|Business))?|(?:US|NJ|NY|CR|I|CT)[ -]\d+\w?(?:[ -]\d+)?")


def road_numbers(p) -> list:
    """The numbers a road has ("US 46", "NY 25A")."""
    return [' '.join(part.split()[-2:] if part.startswith('Truck') else part.split()[:2]) for part in p.ref.split(';') if part.strip()]


def later_road_year(p):
    """Year of a main road built after the 1830s (LATER_ROADS); None for any other. A road goes by its
    number only where it has no other name."""
    if p.kind.endswith('_link') or not (p.name or p.ref):
        return None
    called = [p.name] if p.name and not _ROAD_NUMBER.fullmatch(p.name) else road_numbers(p)
    for pattern, box, year in _LATER_ROADS:
        if (box is None or (box[0] <= p.mid.x <= box[2] and box[1] <= p.mid.y <= box[3])) and any(map(pattern.fullmatch, called)):
            return year
    return None


ROUTE_MARGIN = 0.035          # degrees: how far beside the straight line between two places a road is followed
ROUTE_COSTS = (1.0, 2.0, 3.5, 9.0)   # a metre on the roads known to carry it, a main road, a side street, a new highway
ROUTE_PLACE = 0.02            # how near a place the road must pass (about 2 km)
OTHER_SIDE = 45 / 100000      # the other side of a divided road lies this near


def open_long_roads(pieces: list) -> list:
    """Date the long roads of the 1830s (LONG_ROADS): each followed from place to place along today's
    roads, those known to carry it before others. Where one was a new road, the roads known to carry
    it open no earlier."""
    lines = [p.line for p in pieces]
    tree = shapely.STRtree(lines)
    numbers = [set(road_numbers(p)) for p in pieces]
    usable = [not p.kind.endswith('_link') and p.kind != 'motorway' for p in pieces]
    later = [not p.borough and bool(later_road_year(p)) for p in pieces]      # (roads of the 20th century: to be kept off)
    years, old = {}, set()

    def set_year(i, k, year):
        years.setdefault(i, [pieces[i].year] * (len(lines[i].coords) - 1))[k] = year

    def year_of(i, k):
        return years[i][k] if i in years else pieces[i].year

    for name, year, new, roads, places in sorted(LONG_ROADS, key=lambda road: road[2]):     # (the older ones first)
        pattern, known = re.compile(roads), {}

        def carries(i):
            if i not in known:
                known[i] = usable[i] and bool(pattern.fullmatch(pieces[i].name) or any(map(pattern.fullmatch, numbers[i])))
            return known[i]

        def corner(place):
            here = Point(place[1], place[0])
            near = [i for i in tree.query(here, predicate='dwithin', distance=ROUTE_PLACE) if usable[i]]
            near = [i for i in near if carries(i)] or [i for i in near if pieces[i].rank and not pieces[i].highway]
            return min((c for i in near for c in lines[i].coords), key=lambda c: math.dist(c, here.coords[0]), default=None)
        corners, path, missing, ways = [corner(p) for p in places], [], [], []
        for a, b, start, end in zip(places, places[1:], corners, corners[1:]):
            way = None
            if start and end:
                box = shapely.box(min(start[0], end[0]) - ROUTE_MARGIN, min(start[1], end[1]) - ROUTE_MARGIN,
                                  max(start[0], end[0]) + ROUTE_MARGIN, max(start[1], end[1]) + ROUTE_MARGIN)
                at = collections.defaultdict(list)
                for i in tree.query(box):
                    if usable[i]:
                        p = pieces[i]
                        cost = ROUTE_COSTS[0 if carries(i) else 3 if p.highway or later[i] else 1 if p.rank else 2]
                        points = lines[i].coords
                        for k, (c, d) in enumerate(zip(points, points[1:])):
                            length = math.dist(c, d) * cost
                            at[c].append((d, length, i, k))
                            at[d].append((c, length, i, k))
                way = shortest_way(at, start, end)
            ways.append(way)
            if way is None:
                if all(AREA[0] < lon < AREA[2] and AREA[1] < lat < AREA[3] for lat, lon in (a, b)):
                    missing.append((a, b))
            else:
                path += way
        if missing:
            print(f'  {name}: no road between {missing}')
        for i, k in path:
            p = pieces[i]
            if p.name in dates.CROSSING_YEARS and p.borough:
                continue
            if not new:
                if p.year is None or year_of(i, k) > year or p.highway:
                    set_year(i, k, year)
                old.add((i, k))
            elif (i, k) not in old and (carries(i) or p.year is None or year_of(i, k) > year):
                set_year(i, k, year)
        # The other side of a divided road, and its nameless bits.
        if path:
            beside = shapely.union_all([LineString(lines[i].coords[k:k + 2]) for i, k in path]).buffer(OTHER_SIDE, quad_segs=2)
            shapely.prepare(beside)
            on_path = {i for i, _k in path}
            for i in tree.query(beside, predicate='intersects'):
                p = pieces[i]
                if i in on_path or not carries(i) or (p.name in dates.CROSSING_YEARS and p.borough):
                    continue
                if shapely.intersection(lines[i], beside).length < 0.7 * lines[i].length:
                    continue
                for k in range(len(lines[i].coords) - 1):
                    if (i, k) not in old and (new or p.year is None or p.highway or year_of(i, k) > year):
                        set_year(i, k, year)
                        if not new:
                            old.add((i, k))
        if not path:
            continue
        km = sum(math.dist(*lines[i].coords[k:k + 2]) for i, k in path) * 97
        straight = sum(math.dist(a, b) for a, b, way in zip(corners, corners[1:], ways) if way) * 97
        on = sum(math.dist(*lines[i].coords[k:k + 2]) for i, k in path if carries(i)) * 97
        print(f'  {year} {name}: {km:.0f} km ({km / max(straight, 0.1):.2f} times straight, {100 * on / max(km, 0.1):.0f}% on the roads named)', flush=True)
    for i in years:                                # (what is a highway today was a road then)
        pieces[i].highway = False
        if pieces[i].kind == 'trunk':
            pieces[i].kind = 'primary'
    return split_by_year(pieces, {
        i: [pieces[i].year if y is None else y for y in ys] for i, ys in years.items()})


def shortest_way(at: dict, start, end):
    """[(piece, stretch)] of the cheapest way over ``at`` {point: [(next point, cost, piece, stretch)]}."""
    best, came, heap, seen = {start: 0.0}, {}, [(0.0, start)], set()
    while heap:
        cost, c = heapq.heappop(heap)
        if c == end:
            way = []
            while c != start:
                c, i, k = came[c]
                way.append((i, k))
            return way[::-1]
        if c in seen:
            continue
        seen.add(c)
        for d, length, i, k in at[c]:
            if cost + length < best.get(d, math.inf):
                best[d], came[d] = cost + length, (c, i, k)
                heapq.heappush(heap, (cost + length, d))
    return None


def join_unnamed_highways(pieces: list) -> None:
    """A nameless stretch of a highway opens with the named stretch of the same number it continues."""
    at = collections.defaultdict(list)
    for p in pieces:
        if not p.name and p.ref and p.kind in ('motorway', 'trunk'):
            for c in (p.line.coords[0], p.line.coords[-1]):
                at[c].append(p)
    todo = [p for p in pieces if p.name and p.ref and p.highway and p.kind in ('motorway', 'trunk')]
    done = set()
    while todo:
        p = todo.pop()
        for c in (p.line.coords[0], p.line.coords[-1]):
            for q in at.get(c, ()):
                if id(q) not in done and set(q.ref.split(';')) & set(p.ref.split(';')):
                    done.add(id(q))
                    q.year = p.year
                    todo.append(q)


STEP = 25 / 100000            # degrees (about 25 m): the steps in which a street's opening is followed


def open_without_holes(pieces: list) -> list:
    """Make every street open as one growing stretch: at each place along it both sides open in the
    same year, no block opens later than the blocks on both sides of it, and the stretches meet at
    intersections. Pieces are cut where their year changes."""
    later = {(name, year) for name, _place, year in dates.LATER_STRETCHES}
    result = [p for p in pieces if p.year is None or not p.name or (p.name, p.year) in later]
    names_at = collections.defaultdict(set)
    for p in pieces:
        for c in p.line.coords:
            names_at[c].add(p.name)
    for street in same_streets([
            p for p in pieces if p.year is not None and p.name and (p.name, p.year) not in later]):
        total = sum(p.line.length for p in street)
        rank = max(r for r in range(4) if sum(p.line.length for p in street if p.rank >= r) * 2 >= total)
        for p in street:
            p.rank = rank                        # (one line weight along the whole street)
        if len({p.year for p in street}) == 1:
            result += street
            continue
        points = np.concatenate([np.asarray(p.line.coords) for p in street]) * (0.7585, 1.0)
        centre = points.mean(axis=0)
        axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]

        def along(coords):
            return (np.asarray(coords) * (0.7585, 1.0) - centre) @ axis
        start = float(((points - centre) @ axis).min())
        steps = int((float(((points - centre) @ axis).max()) - start) / STEP) + 1
        opens = np.full(steps, np.inf)
        for p in street:
            t = along(p.line.coords)
            a, b = int((t.min() - start) / STEP), int((t.max() - start) / STEP)
            opens[a:b + 1] = np.minimum(opens[a:b + 1], p.year)
        holes = np.maximum(np.minimum.accumulate(opens), np.minimum.accumulate(opens[::-1])[::-1])
        opens = np.minimum(opens, holes)
        # Where the year changes, moved to the nearest intersection.
        corners = np.unique([t for p in street for c, t in zip(p.line.coords, along(p.line.coords))
                             if len(names_at[c]) > 1])
        cuts, years = [], [opens[0]]
        for k in range(1, steps):
            if opens[k] != years[-1]:
                at = start + k * STEP
                if len(corners):
                    nearest = float(corners[np.argmin(np.abs(corners - at))])
                    at = nearest if abs(nearest - at) < 300 / 100000 else at
                cuts.append(max(at, cuts[-1]) if cuts else at)
                years.append(opens[k])
        parts = [q for p in street for q in cut_piece(p, along(p.line.coords), cuts, years)]
        oldest = {}
        for q in parts:
            for c in (q.line.coords[0], q.line.coords[-1]):
                oldest[c] = min(oldest.get(c, q.year), q.year)
        for q in parts:                          # slivers (where the street doubles back) go with their neighbours
            if q.line.length < 40 / 100000:
                q.year = min(oldest[q.line.coords[0]], oldest[q.line.coords[-1]])
        result += parts
    return result


def cut_piece(p: Piece, t: np.ndarray, cuts: list, years: list) -> list:
    """The parts of a piece between ``cuts`` (places along its street), each with its year."""
    coords = [tuple(c) for c in p.line.coords]
    corner = 45 / 100000                         # a vertex this near a cut is where the piece is cut
    t = t.copy()
    for cut in cuts:
        k = int(np.argmin(np.abs(t - cut)))
        if abs(t[k] - cut) < corner:             # (with the vertices in between, to keep their order)
            t[(t >= min(t[k], cut)) & (t <= max(t[k], cut))] = cut
    parts, now, zone = [], [coords[0]], None
    for i in range(len(coords) - 1):
        a, b = float(t[i]), float(t[i + 1])
        inner = sorted((c for c in cuts if min(a, b) < c < max(a, b)), reverse=b < a)
        marks = [a] + inner + [b]
        for m0, m1 in zip(marks, marks[1:]):
            here = int(np.searchsorted(cuts, (m0 + m1) / 2, side='right'))
            if m0 == m1 and zone is not None:
                here = zone
            if zone is not None and years[here] != years[zone]:
                parts.append((years[zone], now))
                now = [now[-1]]
            zone = here
            f = 1.0 if m1 == b else (m1 - a) / (b - a)
            now.append(coords[i + 1] if f == 1.0 else tuple(
                u + (v - u) * f for u, v in zip(coords[i], coords[i + 1])))
    parts.append((years[zone], now))
    result = []
    for year, line in parts:
        if len(set(line)) > 1:
            q = Piece({'highway': p.kind, 'name': p.name, 'ref': p.ref}, LineString(line))
            q.borough, q.year, q.rank, q.highway = p.borough, int(year), p.rank, p.highway
            result.append(q)
    return result


def date_ramps(pieces: list) -> None:
    """Ramps and nameless bits of intersections open with the newest road that their connected group joins."""
    joined = collections.defaultdict(list)             # point -> years of the streets through it
    for p in pieces:
        if p.year is not None:
            for c in p.line.coords:
                joined[c].append(p.year)
    ramps = [p for p in pieces if p.year is None]
    parent = list(range(len(ramps)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    at = {}
    for i, p in enumerate(ramps):
        for c in p.line.coords:
            if c in at:
                parent[find(i)] = find(at[c])
            at[c] = i
    newest = {}
    for i, p in enumerate(ramps):
        years = [y for c in (p.line.coords[0], p.line.coords[-1]) for y in joined.get(c, ())]
        if years:
            newest[find(i)] = max(newest.get(find(i), 0), max(years))
    for i, p in enumerate(ramps):
        p.year = newest.get(find(i), dates.MOTORWAY_DEFAULT if 'motorway' in p.kind else dates.UNNAMED_ROAD_DEFAULT)


VILLAGE = 1.0 / 97            # degrees (1 km of streets): groups at least this long get a road to the others
JOIN = 15 / 100000            # an end this near another street meets it (side streets were simplified)
SIDE_STREET_COST = 2.5        # a road to a village rather follows today's main roads


def open_connected(pieces: list) -> list:
    """Let no street open joined to nothing. Year by year, a group of new streets that touches none
    of the older ones waits until one does; a larger group (a village) gets a road to them at once:
    the shortest way along today's streets opens with it, as one does to both ends of a new bridge.
    Bridges and highways join nothing here, so each island grows from its own first streets."""
    streets = [i for i, p in enumerate(pieces) if not p.highway and not p.kind.startswith(('motorway', 'trunk'))]
    coords = {i: list(pieces[i].line.coords) for i in streets}
    uses = collections.Counter(c for i in streets for c in set(coords[i]))
    # Ends that stop just short of another street count as its nearest corner.
    meets, lines = {}, [pieces[i].line for i in streets]
    tree = shapely.STRtree(lines)
    loose = [(i, end) for i in streets for end in (coords[i][0], coords[i][-1]) if uses[end] == 1]
    if loose:
        for a, b in tree.query(shapely.points([end for _i, end in loose]), predicate='dwithin', distance=JOIN).T:
            i, end = loose[a]
            other = streets[b]
            if other != i:
                meets.setdefault(end, []).append(min(coords[other], key=lambda c: math.dist(c, end)))
    bridge_ends = collections.defaultdict(set)         # year -> ends of bridges on a street
    for p in pieces:
        if p.highway and p.name in dates.CROSSING_YEARS and not p.kind.startswith('motorway'):
            bridge_ends[p.year].update(c for c in (p.line.coords[0], p.line.coords[-1]) if c in uses)
    shared = {c for c, n in uses.items() if n > 1} | {c for ends in bridge_ends.values() for c in ends} | set(meets) | {c for near in meets.values() for c in near}
    joints = {i: [k for k, c in enumerate(coords[i]) if c in shared] for i in streets}
    at = collections.defaultdict(list)                 # corner -> [(piece, place along it)]
    for i in streets:
        for k in joints[i]:
            at[coords[i][k]].append((i, k))
    for end, near in list(meets.items()):
        for c in near:
            meets.setdefault(c, []).append(end)
    along = {}

    def distance(i, k0, k1):
        if i not in along:
            total, marks = 0.0, [0.0]
            for a, b in zip(coords[i], coords[i][1:]):
                total += math.dist(a, b)
                marks.append(total)
            along[i] = marks
        return abs(along[i][k1] - along[i][k0])

    # Groups of open streets (union-find over the corners they reach).
    parent, length, joined, waiting = {}, collections.Counter(), set(), collections.defaultdict(list)

    def find(c):
        root = c
        while parent[root] != root:
            root = parent[root]
        while parent[c] != root:
            parent[c], c = root, parent[c]
        return root

    def merge(a, b):
        a, b = find(a), find(b)
        if a == b:
            return
        if len(waiting[a]) < len(waiting[b]):
            a, b = b, a
        parent[b] = a
        length[a] += length.pop(b, 0)
        waiting[a] += waiting.pop(b, [])
        if b in joined:
            joined.discard(b)
            joined.add(a)

    def add(corners, size):
        """Open a street through these corners; the group it is now in."""
        for c in corners:
            if c not in parent:
                parent[c] = c
            for near in meets.get(c, ()):
                if near in parent:
                    merge(c, near)
        for c in corners[1:]:
            merge(corners[0], c)
        root = find(corners[0])
        length[root] += size
        return root

    def way_to_others(corners):
        """Shortest way (pieces with the stretch used) from these corners to a joined group; None without one."""
        best, heap, seen = {}, [], set()
        for c in corners:
            best[c] = 0.0
            heap.append((0.0, c, None, None))
        heapq.heapify(heap)
        came = {}
        while heap:
            cost, c, before, step = heapq.heappop(heap)
            if c in seen:
                continue
            seen.add(c)
            came[c] = before, step
            if c in parent and find(c) in joined:
                way = []
                while c is not None:
                    before, step = came[c]
                    if step:
                        way.append(step)
                    c = before
                return way
            steps = [(near, 1e-7, None) for near in meets.get(c, ())]
            for i, k in at[c]:
                weight = 1.0 if pieces[i].rank else SIDE_STREET_COST
                place = joints[i].index(k)
                for other in joints[i][max(0, place - 1):place + 2]:
                    if other != k:
                        steps.append((coords[i][other], distance(i, k, other) * weight, (i, min(k, other), max(k, other))))
            for d, extra, step in steps:
                if d not in seen and cost + extra < best.get(d, math.inf):
                    best[d] = cost + extra
                    heapq.heappush(heap, (cost + extra, d, c, step))
        return None

    def open_road(way):
        for i, k0, k1 in way or ():
            stretches[i].append((k0, k1, year))
            add([coords[i][k] for k in joints[i] if k0 <= k <= k1], 0.0)

    by_year = collections.defaultdict(list)
    for i in streets:
        by_year[pieces[i].year].append(i)
    delayed, stretches = 0, collections.defaultdict(list)
    for year in sorted(set(by_year) | set(bridge_ends)):
        for i in by_year.get(year, ()):
            corners = [coords[i][k] for k in joints[i]]
            if corners:                                # (else it touches nothing even today: left as it is)
                waiting[add(corners, pieces[i].line.length)].append(i)
        for group in sorted((g for g in waiting if waiting[g] and g not in joined), key=lambda g: -length[g]):
            if group not in parent or find(group) != group or group in joined or length[group] < VILLAGE:
                continue
            open_road(way_to_others({coords[i][k] for i in waiting[group] for k in joints[i]}))
            joined.add(find(group))                    # (without a way: the first streets of an island)
        for end in bridge_ends.get(year, ()):
            if end not in parent or find(end) not in joined:
                open_road(way_to_others({end}))
        for group in list(joined):
            for i in waiting.pop(group, ()):
                if pieces[i].year < year:
                    pieces[i].year = year
                    delayed += 1
    print(f'{delayed} pieces wait for a street that joins them; {sum(map(len, stretches.values()))} stretches of '
          'road opened early to reach a village or bridge', flush=True)
    # Pieces that touch no other street even today open no earlier than the streets nearest to them.
    alone = [i for i in streets if not joints[i]] + [i for w in waiting.values() for i in w]
    others = sorted(set(streets) - set(alone))
    tree = shapely.STRtree([pieces[i].line for i in others])
    for i in alone:
        near = tree.query_nearest(pieces[i].line)
        pieces[i].year = max(pieces[i].year, min(pieces[others[k]].year for k in near))
    result = []
    for i, p in enumerate(pieces):
        if i not in stretches:
            result.append(p)
            continue
        points = coords[i]
        years = [min([p.year] + [y for k0, k1, y in stretches[i] if k0 <= s < k1]) for s in range(len(points) - 1)]
        start = 0
        for s in range(1, len(years) + 1):
            if s == len(years) or years[s] != years[start]:
                q = Piece({'highway': p.kind, 'name': p.name, 'ref': p.ref}, LineString(points[start:s + 1]))
                q.borough, q.year, q.rank = p.borough, years[start], p.rank
                result.append(q)
                start = s
    return result


CARRY_ON = 600 / 100000        # how far the end of a bridge or main street is carried on (about 600 m)
BRIDGE_CARRY_ON = 0.03        # the same for a bridge, whose approach may be a highway (about 3 km)
ROUNDABOUT = 2.2              # a way this many times longer than straight on is a modern loop


def carry_ends_on(pieces: list) -> list:
    """No old bridge or main street ends in mid-air: where one stops, in the year it opens, at a point from
    which today's roads go on under another name (ramps and links of a later year), the shortest way
    along them to the nearest street open by then opens with it."""
    at = collections.defaultdict(list)                 # point -> [(piece, place along it)]
    coords = [list(p.line.coords) for p in pieces]
    for i, points in enumerate(coords):
        for k, c in enumerate(points):
            at[c].append((i, k))
    tree = shapely.STRtree([p.line for p in pieces])
    changes, carried, links = collections.defaultdict(dict), 0, []

    def opens(i, k):                                   # year of the stretch of piece i from point k to k + 1
        return changes[i].get(k, pieces[i].year) if i in changes else pieces[i].year

    def open_at(c, year, name):
        return any(pieces[i].name != name and any(opens(i, s) <= year for s in (k - 1, k) if 0 <= s < len(coords[i]) - 1)
                   for i, k in at[c])
    order = sorted((p.year, i) for i, p in enumerate(pieces) if p.name and (
        p.name in dates.CROSSING_YEARS or (p.rank >= 1 and not p.kind.startswith('motorway') and not p.highway)))
    for year, i in order:
        name, crossing = pieces[i].name, pieces[i].name in dates.CROSSING_YEARS
        for end in (coords[i][0], coords[i][-1]):
            here = at[end]
            if len(here) < 2 or open_at(end, year, name):
                continue
            if any(j != i and pieces[j].name == name and (not crossing or opens(j, min(k, len(coords[j]) - 2)) <= year)
                   for j, k in here):
                continue                               # (the street itself goes on, now or later)
            near = tree.query(Point(end), predicate='dwithin', distance=JOIN)
            if not crossing and any(pieces[j].name != name and pieces[j].year <= year for j in near):
                continue                               # (it meets a street that was simplified)
            best, heap, came, seen = {end: 0.0}, [(0.0, end)], {}, set()
            while heap:
                cost, c = heapq.heappop(heap)
                if c in seen:
                    continue
                seen.add(c)
                if c != end and open_at(c, year, name):
                    carried += 1
                    straight = math.dist(c, end)
                    if cost > ROUNDABOUT * straight and straight < MAX_GAP:
                        links.append(Piece({'highway': 'unclassified'}, LineString([end, c])))
                        links[-1].borough, links[-1].year = pieces[i].borough, year
                        break                          # (today's ramp winds about: straight across instead)
                    while c != end:
                        c, j, k = came[c]
                        changes[j][k] = min(year, opens(j, k))
                    break
                for j, k in at[c]:
                    p = pieces[j]
                    if not crossing and (p.name == name or p.kind == 'motorway' or (p.highway and not p.kind.endswith('_link'))):
                        continue
                    for other, stretch in ((k - 1, k - 1), (k + 1, k)):
                        if 0 <= other < len(coords[j]):
                            d = coords[j][other]
                            total = cost + math.dist(c, d)
                            if total <= (BRIDGE_CARRY_ON if crossing else CARRY_ON) and total < best.get(d, math.inf):
                                best[d] = total
                                came[d] = c, j, stretch
                                heapq.heappush(heap, (total, d))
    print(f'{carried} ends of bridges and main streets carried on to the next street', flush=True)
    return split_by_year(pieces, {
        i: [opens(i, k) for k in range(len(coords[i]) - 1)] for i in changes if changes[i]}) + links


def split_by_year(pieces: list, years_of: dict) -> list:
    """The pieces, those in ``years_of`` {place in the list: year of each stretch between two points}
    cut where the year changes."""
    result = []
    for i, p in enumerate(pieces):
        years = years_of.get(i)
        if years is None:
            result.append(p)
            continue
        points, start = list(p.line.coords), 0
        for s in range(1, len(years) + 1):
            if s == len(years) or years[s] != years[start]:
                q = Piece({'highway': p.kind, 'name': p.name, 'ref': p.ref}, LineString(points[start:s + 1]))
                q.borough, q.year, q.rank, q.highway = p.borough, years[start], p.rank, p.highway
                result.append(q)
                start = s
    return result


KM = 1.0 / 97                 # degrees
# How far a street that would stop in mid-air is carried on to the next one, and how long a loose
# tail waits instead for the street it leads to: (in Manhattan, elsewhere), side streets then main roads.
CARRY_LOOSE = ((0.25 * KM, 0.6 * KM), (0.6 * KM, 6.0 * KM))
LOOSE_TAIL = ((0.6 * KM, 1.5 * KM), (0.6 * KM, 2.0 * KM))
DOUBLES_BACK = -0.35          # (cosine: a way on that leads back past the end is none)
CUL_DE_SAC = 0.6 * KM         # side streets outside the boroughs that end nowhere, up to this long, are of
CUL_DE_SAC_YEAR = 1946        # the suburbs built after the war


def no_loose_ends(pieces: list) -> list:
    """No street stops in mid-air where today's goes on. Year by year, at each end of the open streets
    from which today's streets lead on: the shortest way along them to another open street opens too,
    or, when that is far, the loose tail back to the last corner waits for the street it leads to.
    (Highways open in stages of their own. Today's dead ends stay, but the suburbs' come late.)"""
    coords = [list(p.line.coords) for p in pieces]
    years = [[p.year] * (len(c) - 1) for p, c in zip(pieces, coords)]
    fixed = [p.highway or p.kind.startswith(('motorway', 'trunk_link')) or p.name in dates.CROSSING_YEARS for p in pieces]
    at = collections.defaultdict(list)                 # point -> [(piece, stretch, point at its other end)]
    for i, points in enumerate(coords):
        for k, (a, b) in enumerate(zip(points, points[1:])):
            if a != b:
                at[a].append((i, k, b))
                at[b].append((i, k, a))
    tree = shapely.STRtree([p.line for p in pieces])

    def open_at(c, year):
        return [step for step in at[c] if years[step[0]][step[1]] <= year]

    def beside_open(c, year, own):
        """Another street open by then passes here (its corner is not the same point)."""
        here = Point(c)
        for j in tree.query(here, predicate='dwithin', distance=JOIN):
            if j != own and pieces[j].name != pieces[own].name and any(
                    y <= year and LineString((a, b)).distance(here) <= JOIN
                    for y, a, b in zip(years[j], coords[j], coords[j][1:])):
                return True
        return False

    def way_on(end, year, limit, own):
        """Shortest way from a loose end to a street other than the one it is the end of, ``own``
        (the points of its loose tail and the corner that begins at): not round the block to itself."""
        name = pieces[open_at(end, year)[0][0]].name
        back = next((c for c in own if math.dist(c, end) > 0.3 * KM), own[-1])
        ahead = np.subtract(end, back) * (0.7585, 1.0)

        def doubles_back(c):
            v = np.subtract(c, end) * (0.7585, 1.0)
            return ahead @ v < DOUBLES_BACK * math.hypot(*ahead) * math.hypot(*v)
        best, heap, came, seen = {end: 0.0}, [(0.0, end)], {}, set()
        while heap:
            cost, c = heapq.heappop(heap)
            if c in seen:
                continue
            seen.add(c)
            here = open_at(c, year) if c != end else ()
            if here and (c in own or doubles_back(c) or all(pieces[i].name == name for i, _k, _d in here)):
                continue
            if here:
                way = []
                while c != end:
                    c, i, k = came[c]
                    way.append((i, k))
                return way
            for i, k, d in at[c]:
                if years[i][k] > year and not fixed[i]:
                    total = cost + math.dist(c, d)
                    if total <= limit and total < best.get(d, math.inf):
                        best[d], came[d] = total, (c, i, k)
                        heapq.heappush(heap, (total, d))
        return None

    def tail(end, year, limit):
        """A loose end's (stretches back to the last corner, year that another street meets it, points
        on it); no stretches when they are longer than ``limit``."""
        stretches, c, length, meets, before, points = [], end, 0.0, math.inf, None, [end]
        while True:
            ways = [step for step in open_at(c, year) if step[:2] != before]
            if c != end and len(ways) != 1:
                return stretches, meets, points
            meets = min([meets] + [years[i][k] for i, k, _d in at[c] if years[i][k] > year])
            i, k, d = ways[0]
            length += math.dist(c, d)
            if length > limit or fixed[i] or d in points:
                return [], meets, points
            stretches.append((i, k))
            points.append(d)
            before, c = (i, k), d

    for c, steps in at.items():
        p = pieces[steps[0][0]]
        if len(steps) == 1 and not p.borough and not p.rank and not beside_open(c, math.inf, steps[0][0]):
            for i, k in tail(c, math.inf, CUL_DE_SAC)[0]:
                if not pieces[i].borough and not pieces[i].rank:
                    years[i][k] = max(years[i][k], CUL_DE_SAC_YEAR)
    ends = [(min(years[i][k] for i, k, _d in steps), c) for c, steps in at.items() if len(steps) > 1]
    heapq.heapify(ends)
    carried = waited = left = 0
    while ends:
        year, c = heapq.heappop(ends)
        here = open_at(c, year)
        if len(here) != 1 or fixed[here[0][0]] or beside_open(c, year, here[0][0]):
            continue
        p = pieces[here[0][0]]
        main, outside = min(p.rank, 1), p.borough != 'Manhattan'
        stretches, meets, own = tail(c, year, LOOSE_TAIL[main][outside])
        way = way_on(c, year, CARRY_LOOSE[main][outside], own)
        if way:
            for i, k in way:
                years[i][k] = year
            carried += 1
            continue
        if not stretches or meets == math.inf:
            left += 1
            continue
        for i, k in stretches:
            years[i][k] = meets
            for d in coords[i][k:k + 2]:
                heapq.heappush(ends, (meets, d))
        waited += 1
    print(f'{carried} loose ends carried on to the next street, {waited} loose tails wait for theirs, {left} left', flush=True)
    return split_by_year(pieces, {i: y for i, y in enumerate(years) if any(v != pieces[i].year for v in y)})


def bridge_gaps(borough: str, name: str, lines: list) -> list:
    """Straight links over the gaps of an old road, whose missing blocks are plazas or carry another name today."""
    parts = [g for g in getattr(unary_union([ln.buffer(0.00006) for ln in lines]), 'geoms', ())]
    links = []
    while len(parts) > 1:
        best = min(((parts[i].distance(parts[j]), i, j) for i in range(len(parts)) for j in range(i)), default=None)
        if best is None or best[0] > MAX_GAP:
            break
        _d, i, j = best
        a, b = nearest_points(parts[i], parts[j])
        # from line to line, not between the buffers
        inside_i = min(lines, key=lambda ln: ln.distance(a))
        inside_j = min(lines, key=lambda ln: ln.distance(b))
        a, b = nearest_points(inside_i, a)[0], nearest_points(inside_j, b)[0]
        if a.distance(b) > 0:
            links.append(LineString([a, b]))
            print(f'  {borough} {name}: bridged {a.distance(b) * 1e5:.0f} m at {a.y:.4f}, {a.x:.4f}')
        merged = unary_union([parts[i], parts[j], LineString([a, b]).buffer(0.00006)])
        parts = [p for k, p in enumerate(parts) if k not in (i, j)] + [merged]
    return links


def build_streets(pieces: list) -> list:
    """[(name, rank, year, line)]: the pieces of a street with the same year joined into long lines."""
    groups, ranks = collections.defaultdict(list), collections.Counter()
    for p in pieces:
        groups[p.borough, p.name, p.year].append(p.line)
        ranks[p.borough, p.name, p.year] = max(ranks[p.borough, p.name, p.year], p.rank)
    for borough, names in dates.STREET_YEARS.items():
        if not borough:
            continue
        for name, known in names.items():
            oldest = known if isinstance(known, int) else min(y for _s, y in known)
            keys = [k for k in groups if k[0] == borough and k[1] == name and k[2] <= OLD_ROAD]
            if oldest > OLD_ROAD or not keys:
                continue
            lines = [ln for k in keys for ln in groups[k]]
            beside = groups.get((borough, 'Union Square West', 1703), []) if name == 'Broadway' else []
            latest = max(k[2] for k in keys)
            groups[borough, name, latest].extend(bridge_gaps(borough, name, lines + beside))
    streets = []
    for (borough, name, year), lines in groups.items():
        rank = ranks[borough, name, year]
        merged = linemerge(lines) if len(lines) > 1 else lines[0]
        for line in getattr(merged, 'geoms', [merged]):
            if line.length:                      # (a tiny loop may have been simplified to a point)
                streets.append((name, rank, year, line))
    streets.sort(key=lambda s: (s[1], s[2], s[0]))
    return streets


def load_parks(land: list) -> list:
    """[(name, kind, year, polygon)], largest first so that a park inside another is still drawn."""
    ground, parks = unary_union(land), []
    shapely.prepare(ground)
    seen = set()
    for element in (e for key in MAP['parks'] for e in fetch(key)):
        if (element['type'], element['id']) in seen:
            continue
        seen.add((element['type'], element['id']))
        shape = element_area(element)
        if shape is None or shape.is_empty:
            continue
        shape = (shape if ground.contains(shape) else shape.intersection(ground)).simplify(0.00003)
        tags = element['tags']
        name = tags.get('name') or ''
        kind = 'cemetery' if tags.get('landuse') == 'cemetery' else tags.get('leisure') or 'nature_reserve'
        kind = kind if kind in dates.PARK_DEFAULTS else 'park'
        year = dates.PARK_YEARS.get(name, dates.PARK_DEFAULTS[kind])
        parks += [(name, kind, year, p) for p in polygons(shape) if p.area > 1.5e-7]     # about 1,400 m2
    parks.sort(key=lambda p: -p[3].area)
    undated = [f'{n} ({k})' for n, k, _y, p in parks if n not in dates.PARK_YEARS and p.area > 6e-5]
    print(f'{len(parks)} park areas; large ones with only a default year: {undated}')
    return parks


def load_places() -> tuple:
    """The grounds of the game's special locations (the map preset's SPECIAL_LOCATIONS), with the
    game's own years: ([(name, opens, closes, polygon)], [(opens, closes, runway line)])."""
    grounds, runways, found = [], [], collections.Counter()
    for element in (e for key in MAP['places'] for e in fetch(key)):
        tags = element['tags']
        runway = tags.get('aeroway') == 'runway' and element['type'] == 'way'
        shape = LineString([(p['lon'], p['lat']) for p in element['geometry']]) if runway else element_area(element)
        if shape is None or shape.is_empty:
            continue
        middle = shape.centroid
        for loc in SPECIAL_LOCATIONS:
            if ('aeroway' in tags) != (loc.get('kind') == 'airport'):
                continue
            km = math.hypot((middle.x - loc['lon']) * 84.2, (middle.y - loc['lat']) * 111)
            if km > loc['radius_km'] * 1.6:
                continue
            found[loc['name']] += 1
            years = loc['opens'], 0 if loc.get('abandoned') else loc.get('closes') or 0
            if runway:
                runways.append((*years, shape))
            else:
                grounds += [(tags.get('name') or '', *years, p) for p in polygons(shape.simplify(0.00003))]
    grounds.sort(key=lambda g: -g[3].area)             # terminals over the airfield
    print('special locations with grounds:', dict(found), '; marker only:',
          [loc['name'] for loc in SPECIAL_LOCATIONS if not found[loc['name']]])
    return grounds, runways


# ---------------------------------------------------------------- output
def pack(numbers: list) -> str:
    """Whole numbers as text, small ones in one character: 5 bits at a time, the lowest first, a sixth
    bit saying that more follow; the sign is the lowest bit. Quotes and backslashes are left out."""
    out = []
    for n in numbers:
        n = int(n)
        v = n * 2 if n >= 0 else -n * 2 - 1
        while True:
            c = (v & 31) | (32 if v > 31 else 0)
            out.append(chr(c + 35 if c < 57 else c + 36))
            v >>= 5
            if not v:
                break
    return ''.join(out)


def encode(coords) -> list:
    """[lon, lat, dlon, dlat, ...] in 1e-5 degrees, each point relative to the one before."""
    out, px, py = [], 0, 0
    for x, y in coords:
        ix, iy = round(x * 1e5), round(y * 1e5)
        if out and (ix, iy) == (px, py):
            continue
        out += [ix - px, iy - py]
        px, py = ix, iy
    return out


def encode_area(polygon) -> list:
    return [encode(polygon.exterior.coords)] + [encode(r.coords) for r in polygon.interiors]


def write_drawn(streets: list, land: list, lakes: list, parks: list, places: tuple) -> None:
    names = sorted({s[0] for s in streets} | {p[0] for p in parks})
    index = {n: i for i, n in enumerate(names)}
    data = {
        'area': encode(((AREA[0], AREA[1]), (AREA[2], AREA[3]))), 'names': names,
        'land': [encode_area(p.simplify(0.00005)) for p in land],
        'lakes': [encode_area(p.simplify(0.00005)) for p in lakes],
        'parks': [[index[n], 1 if kind == 'cemetery' else 0, year, encode_area(p)] for n, kind, year, p in parks],
        'grounds': [[opens, closes, encode_area(p)] for _n, opens, closes, p in places[0]],
        'runways': [[opens, closes, encode(line.coords)] for opens, closes, line in places[1]],
        'streets': [[index[n], rank, year, pack(encode(line.simplify(0.00003).coords))] for n, rank, year, line in streets],
    }
    with open(DRAWN_FILE, 'w', encoding='utf-8') as f:
        f.write('// Generated by generate_nyc_historic_streets.py. Map data (c) OpenStreetMap contributors, ODbL.\n')
        # A string for JSON.parse, all ASCII: the quickest for the browser to read.
        text = json.dumps(data, separators=(',', ':'))
        f.write('window.HISTORIC_STREETS = JSON.parse(' + json.dumps(text) + ');\n')


def write_rules(streets: list, open_land: list) -> int:
    """The street network for the game's rules, one entry per line."""
    roads, used = {}, collections.Counter()
    for name, rank, year, line in streets:
        street = name.replace(' ', '_').replace('~', '-')
        used[street] += 1
        line = line.segmentize(MAX_SEGMENT)
        route = [[round(y, 6), round(x, 6)] for x, y in line.coords]
        west, south, east, north = line.bounds
        roads[f'{street}~{used[street]}'] = {
            'street': street, 'year': year, 'rank': rank, 'removed_year': None, 'route': route,
            'bounds': {'min_lat': south, 'max_lat': north, 'min_lon': west, 'max_lon': east},
        }
    save_dated_roads(RULES_FILE, roads, [[(lat, lon) for lon, lat in p.exterior.coords] for p in open_land])
    return len(roads)


def main() -> None:
    land, lakes = load_land_and_lakes()
    manhattan = next(p for p in land if p.contains(Point(-73.9654, 40.7829)))
    boroughs = {}
    for element in fetch('historic_boroughs'):
        shape = element_area(element)
        if shape is not None and shape.area > 1e-3:
            boroughs[element['tags']['name'].replace('The ', '')] = shape
            shapely.prepare(shape)
    missing = {'Manhattan', 'Brooklyn', 'Queens', 'Bronx', 'Staten Island'} - set(boroughs)
    if missing:
        raise SystemExit(f'No boundary for {missing}')
    pieces = cut_to_map(load_pieces(boroughs))
    date_pieces(pieces, manhattan)
    streets = build_streets(pieces)
    parks, places = load_parks(land), load_places()
    write_drawn(streets, land, lakes, parks, places)
    count = write_rules(streets, [p[3] for p in parks] + [g[3] for g in places[0]])
    print(f'{count} street lines; {os.path.getsize(DRAWN_FILE) / 1e6:.1f} MB drawn, '
          f'{os.path.getsize(RULES_FILE) / 1e6:.1f} MB for the rules')
    for year in (1830, 1850, 1870, 1890, 1910, 1930, 1950, 1970, 2026):
        length = collections.Counter()
        for p in pieces:
            if p.year <= year:
                length[p.borough or 'elsewhere'] += p.line.length * 97
        print(f'  {year}: ' + ', '.join(f'{b} {km:.0f} km' for b, km in sorted(length.items())))


if __name__ == '__main__':
    main()

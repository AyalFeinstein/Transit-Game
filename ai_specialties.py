"""Line-type specialties for AI transit companies.

Every AI company specializes in one kind of line and builds only that kind until it is
profitable; after that it may also build the other kinds its map allows (mostly still its own).
Each map lists the specialties its AIs may have (``AI_LINE_SPECIALTIES`` in the map's preset
file, read through ``map_preset_loader.get_preset_ai_line_specialties``).

Distances are in grid units, like the rest of the AI code.
"""
from __future__ import annotations

import random
from typing import Optional

COMMUTER_RAIL = 'commuter_rail'
CITY_RAIL = 'city_rail'
LIGHT_RAIL = 'light_rail'
LOCAL_BUS = 'local_bus'
EXPRESS_BUS = 'express_bus'
ALL_BUS = 'all_bus'
FERRY = 'ferry'

SPECIALTIES = (COMMUTER_RAIL, CITY_RAIL, LIGHT_RAIL, LOCAL_BUS, EXPRESS_BUS, ALL_BUS, FERRY)

LABELS = {
    COMMUTER_RAIL: 'Commuter rail',
    CITY_RAIL: 'In-city rail',
    LIGHT_RAIL: 'Light rail',
    LOCAL_BUS: 'Local bus',
    EXPRESS_BUS: 'Commuter/express bus',
    ALL_BUS: 'All buses',
    FERRY: 'Ferries',
}

# Service types decide stop spacing (see ai._get_ai_station_spacing) and the timetable shape.
#   commuter      long gaps between stops (heavy rail)
#   local         medium gaps (in-city rail)
#   light         short gaps (trolleys, horse cars), a little shorter than local
#   express       longer bus gaps
#   commuter_bus  stops clustered at both ends, long run between the clusters
PEAK_SERVICE_TYPES = ('commuter', 'commuter_bus')

# Timetable as a share of the full feasible service in each period.
FULL_DAY_SCHEDULE = {'peak': 1.0, 'off_peak': 1.0, 'night': 1.0}
PEAK_FOCUSED_SCHEDULE = {'peak': 1.0, 'off_peak': 0.35, 'night': 0.1}

# Share of the route at each end where commuter/express bus stops cluster.
COMMUTER_BUS_CLUSTER_SHARE = 0.25

# Once profitable, this share of new lines is still of the company's own specialty.
OWN_SPECIALTY_SHARE_WHEN_EXPANDED = 0.65
# Games with fewer AI companies than this give each AI two specialties; it alternates between them.
SMALL_GAME_AI_COUNT = 4

PROFILES = {
    # Commuter rail: a few long, high-capacity lines between major population centres (a city
    # core and a distant city or large suburb), with few stops between them. Distances are in
    # real miles, converted with the map's scale (see route_length_bounds).
    COMMUTER_RAIL: {
        'mode': 'rail', 'service': 'commuter', 'vehicle': 'heavy',
        'min_route': None, 'max_route': None,
        'min_route_miles': 6.0, 'max_route_miles': 25.0,
        # A company's first commuter line is shorter, so it opens within a year or two and
        # earns before the money runs out.
        'first_line_min_route_miles': 4.0, 'first_line_max_route_miles': 8.0,
        # Endpoints: the most populous 2% of qualifying places (see ai._try_build_commuter_rail_line).
        'top_population_fraction': 0.02,
        'stop_spacing_miles': 3.0,
        'max_lines': 3,
        'extensions_before_new_line': None,
    },
    CITY_RAIL: {
        'mode': 'rail', 'service': 'local', 'vehicle': 'metro',
        'min_route': 1.0, 'max_route': 5.0, 'top_population_fraction': 0.10,
        'extensions_before_new_line': None,
    },
    # Light rail: short street lines inside the city, with a stop every few blocks (max_route_miles
    # also for its extensions and for a company with much idle cash).
    LIGHT_RAIL: {
        'mode': 'rail', 'service': 'light', 'vehicle': 'light',
        'min_route': None, 'max_route': None, 'top_population_fraction': 0.10,
        'min_route_miles': 0.5, 'max_route_miles': 1.75, 'stop_spacing_miles': 0.25, 'always_short': True,
        'extensions_before_new_line': None,
    },
    LOCAL_BUS: {
        'mode': 'bus', 'service': 'local', 'rail_fallback_service': 'light', 'vehicle': 'light',
        'min_route': None, 'max_route': 3.0, 'top_population_fraction': None,
        'extensions_before_new_line': None,
    },
    EXPRESS_BUS: {
        'mode': 'bus', 'service': 'commuter_bus', 'rail_fallback_service': 'commuter_bus',
        'vehicle': 'express_bus', 'min_route': 2.5, 'max_route': 10.0,
        'top_population_fraction': None,
        # Many lines rather than long ones: open a new line before extending.
        'extensions_before_new_line': 0,
    },
    ALL_BUS: {
        # (No longest line until 20 December 2026: cheap bus routes then ran 50 miles, decades
        # of construction for one crew.)
        'mode': 'bus', 'service': None, 'rail_fallback_service': 'light', 'vehicle': 'light',
        'min_route': None, 'max_route': 10.0, 'top_population_fraction': None,
        'extensions_before_new_line': None,
    },
    FERRY: {
        'mode': 'ferry', 'service': 'commuter', 'vehicle': 'ferry',
        'min_route': None, 'max_route': None, 'top_population_fraction': None,
        'extensions_before_new_line': None,
    },
}


# Service type chosen for each AI line, by line name. A line only joins the map when its
# construction finishes, so the type is recorded here first and copied onto the line object
# (where saves keep it) the first time the line is looked up.
LINE_SERVICE_TYPES: dict = {}


def line_service_type(line, line_name: str = None) -> Optional[str]:
    """Service type of an AI line ('commuter', 'local', 'light', ...), or None."""
    svc = getattr(line, '_ai_service_type', None) if line is not None else None
    if svc:
        return svc
    name = line_name or (getattr(line, 'name', None) if line is not None else None)
    svc = LINE_SERVICE_TYPES.get(name) if name else None
    if svc and line is not None:
        try:
            line._ai_service_type = svc
        except Exception:
            pass
    return svc


def label(specialty: Optional[str]) -> str:
    return LABELS.get(specialty or '', '')


def map_allowed_specialties(preset_name: Optional[str]) -> tuple:
    """Specialties AI companies may have on this map (the map's own list; all when it has none)."""
    try:
        from map_preset_loader import get_preset_ai_line_specialties
        listed = get_preset_ai_line_specialties(preset_name)
    except Exception:
        listed = None
    allowed = SPECIALTIES if not listed else tuple(s for s in SPECIALTIES if s in listed)
    # A ferry company needs water to sail on.
    try:
        from map_preset_loader import preset_has_water_areas
        has_water = bool(preset_name) and bool(preset_has_water_areas(preset_name))
    except Exception:
        has_water = False
    if not has_water:
        allowed = tuple(s for s in allowed if s != FERRY) or allowed
    return allowed


def _game_preset_name(game) -> Optional[str]:
    game_map = game.get_map() if game is not None and hasattr(game, 'get_map') else None
    return getattr(game_map, 'map_preset_name', None) if game_map is not None else None


def specialty_of(player) -> Optional[str]:
    """The company's (first) specialty."""
    spec = getattr(player, 'ai_line_specialty', None)
    return spec if spec in SPECIALTIES else None


def specialties_of(player) -> tuple:
    """All the company's specialties: one, or two in small games (see SMALL_GAME_AI_COUNT), and
    any it took up later (branch_out)."""
    first = specialty_of(player)
    if first is None:
        return ()
    second = getattr(player, 'ai_second_line_specialty', None)
    own = [first]
    for spec in (second, *(getattr(player, 'ai_extra_line_specialties', None) or ())):
        if spec in SPECIALTIES and spec not in own:
            own.append(spec)
    return tuple(own)


# What a company takes up when it has idle cash and nowhere left for its own kinds of line.
# (Not ferries: their terminals cost more a year than most crossings earn.)
BRANCH_OUT_ORDER = (COMMUTER_RAIL, CITY_RAIL, EXPRESS_BUS)
# (A train is three to five times as fast as a horse coach: railways in town come first.)
EARLY_BRANCH_OUT_ORDER = (CITY_RAIL, EXPRESS_BUS, LOCAL_BUS, COMMUTER_RAIL)
EARLY_BRANCH_OUT_LAST_YEAR = 1849


def branch_out(ops, player) -> Optional[str]:
    """Add another kind of line to the ones the company builds (None: nothing left to add)."""
    if not (player.get_line_names() or []):
        return None   # (its first line is of its own kind)
    game = ops.get_game() if ops is not None and hasattr(ops, 'get_game') else None
    allowed = map_allowed_specialties(_game_preset_name(game))
    own = specialties_of(player)
    early = int(ops.get_year()) <= EARLY_BRANCH_OUT_LAST_YEAR
    for spec in (EARLY_BRANCH_OUT_ORDER if early else BRANCH_OUT_ORDER):
        if spec in allowed and spec not in own:
            player.ai_extra_line_specialties = list(getattr(player, 'ai_extra_line_specialties', None) or []) + [spec]
            return spec
    return None


def _ai_player_count(game) -> int:
    return sum(1 for p in ((game.get_players() if game is not None else []) or []) if getattr(p, 'is_ai', False))


def assign_specialty(game, player, rng: random.Random = None) -> Optional[str]:
    """Give an AI player a specialty its map allows, preferring ones no other AI has yet. In a
    game with fewer than SMALL_GAME_AI_COUNT AI companies it gets a second, different one."""
    if not getattr(player, 'is_ai', False):
        return None
    allowed = map_allowed_specialties(_game_preset_name(game))
    if rng is None:
        # The game's own seed (random for every new game unless one is chosen), so specialties differ.
        seed = int(getattr(game, '_ai_rng_seed', 0) or 0) * 7919 + int(getattr(player, 'player_id', 0) or 0)
        rng = random.Random(seed)
    taken = {}
    for other in (game.get_players() if game is not None else []) or []:
        if other is player:
            continue
        for spec in specialties_of(other):
            taken[spec] = taken.get(spec, 0) + 1

    def pick(exclude=()):
        options = [s for s in allowed if s not in exclude]
        if not options:
            return None
        fewest = min(taken.get(s, 0) for s in options)
        return rng.choice([s for s in options if taken.get(s, 0) == fewest])

    if specialty_of(player) not in allowed:
        player.ai_line_specialty = pick()
    first = player.ai_line_specialty
    second = getattr(player, 'ai_second_line_specialty', None)
    if second is not None and (second not in allowed or second == first):
        player.ai_second_line_specialty = second = None
    # Companies that join during the game get a second kind of line too: on a crowded map one
    # kind alone may leave them nowhere to build.
    joined_late = isinstance(getattr(player, '_ai_join_game_year', None), int)
    if second is None and first is not None and (_ai_player_count(game) < SMALL_GAME_AI_COUNT or joined_late):
        player.ai_second_line_specialty = pick(exclude=(first,))
    return first


def ensure_specialties(game) -> None:
    """Every AI player in the game has a specialty its map allows (new, spawned and loaded games)."""
    if game is None or not hasattr(game, 'get_players'):
        return
    for player in game.get_players() or []:
        if getattr(player, 'is_ai', False):
            assign_specialty(game, player)


from game_presets import STARTING_TRAINSETS as STARTING_FLEET_SIZE  # vehicles an AI company starts with


def starting_vehicle_choice(specialty: str, options: list):
    """The starting option (from Operations.starting_vehicle_options) a company with this
    specialty picks: a boat for ferries, the roomiest bus for buses, a train that runs alone
    (a horsecar) for light rail, and a locomotive that pulls a coach for rail. None when the
    first year offers nothing for it."""
    mode = (PROFILES.get(specialty) or {}).get('mode')
    if mode == 'ferry':
        fits = [o for o in options if o['kind'] == 'ferry']
    elif mode == 'bus':
        fits = [o for o in options if o['kind'] == 'bus']
    elif specialty == LIGHT_RAIL:
        fits = [o for o in options if o['kind'] == 'trainset' and not o.get('pulls_cars')]
    else:
        fits = [o for o in options if o['kind'] == 'trainset' and o.get('pulls_cars')]
    fits = fits or [o for o in options if o['kind'] == 'trainset']
    if not fits:
        return None
    return max(fits, key=lambda o: o.get('capacity', 0))['key']


def give_starting_fleet(ops, player) -> None:
    """A new AI company picks its starting vehicles to suit its line specialties (its focus):
    steam locomotive and coach for commuter and in-city rail, omnibuses for buses, horsecars for
    light rail, boats for ferries (STARTING_TRAINSETS in all; with two specialties the second
    gets one of them). It picks with the same move a human player uses
    (choose_starting_vehicles), once, before it has any lines."""
    if not getattr(player, 'is_ai', False) or not ops.starting_vehicles_choosable(player):
        return
    own = specialties_of(player)
    if not own:
        return
    options = ops.starting_vehicle_options()
    plan = [own[0]] * (STARTING_FLEET_SIZE - (1 if len(own) > 1 else 0)) + list(own[1:2])
    choices = [starting_vehicle_choice(spec, options) for spec in plan]
    if None in choices:
        return
    try:
        ops.submit_move(player, 'choose_starting_vehicles', choices=choices)
    except Exception:
        pass   # (refused: the company keeps its default starting trains)


def is_profitable(ops, player) -> bool:
    """True when the company's lines made money in total over the last finished year."""
    try:
        year = int(ops.get_year()) - 1
        lines = ops.get_map().get_lines_by_name() or {}
    except Exception:
        return False
    total = 0
    counted = False
    for name in player.get_line_names() or []:
        line = lines.get(name)
        if line is None:
            continue
        try:
            total += int(ops.get_line_profit_for_year(line, year) or 0)
            counted = True
        except Exception:
            continue
    return counted and total > 0


def allowed_specialties(ops, player) -> tuple:
    """What the company may build: only its own specialties, profitable or not (a company with a
    line-type focus always builds that kind of line)."""
    return specialties_of(player)


def lines_started(ops, player) -> int:
    """Lines the company owns or has queued (counts which of its specialties comes next)."""
    names = set(player.get_line_names() or [])
    try:
        for build in ops.get_build_queue() or []:
            if build.get('player') is player and build.get('type') == 'line':
                name = (build.get('data') or {}).get('name')
                if name:
                    names.add(name)
    except Exception:
        pass
    return len(names)


def next_own_specialty(ops, player) -> Optional[str]:
    """The company's specialty for its next line: with two, they take turns line by line."""
    own = specialties_of(player)
    if not own:
        return None
    return own[lines_started(ops, player) % len(own)]


def choose_build_specialty(ops, player, rng: random.Random) -> Optional[str]:
    """The kind of line the company builds this turn."""
    allowed = allowed_specialties(ops, player)
    if not allowed:
        return None
    own = specialties_of(player)
    others = [s for s in allowed if s not in own]
    if not others or rng.random() < OWN_SPECIALTY_SHARE_WHEN_EXPANDED:
        return next_own_specialty(ops, player)
    return rng.choice(others)


def build_mode(specialty: Optional[str], buses_available: bool) -> Optional[str]:
    """'rail', 'bus' or 'ferry'. Bus companies run horse cars on rails if the game has no buses
    yet (with the horse omnibus, buses exist from the start)."""
    profile = PROFILES.get(specialty or '')
    if profile is None:
        return None
    if profile['mode'] == 'bus' and not buses_available:
        return 'rail'
    return profile['mode']


def service_type(specialty: Optional[str], *, is_bus: bool, route_length: float = None) -> Optional[str]:
    """Service type for a new line of this specialty (None: decide from the route as before)."""
    profile = PROFILES.get(specialty or '')
    if profile is None:
        return None
    if profile['mode'] == 'bus' and not is_bus:
        return profile.get('rail_fallback_service')
    return profile.get('service')


def schedule_shares(service: Optional[str]) -> dict:
    return dict(PEAK_FOCUSED_SCHEDULE if service in PEAK_SERVICE_TYPES else FULL_DAY_SCHEDULE)


def miles_per_grid_unit(game_map) -> float:
    """Real miles per grid unit on this map (1.0 when the map has no geography)."""
    preset = getattr(game_map, 'map_preset_name', None) if game_map is not None else None
    try:
        from map_preset_loader import get_preset_miles_per_grid_unit
        value = float(get_preset_miles_per_grid_unit(preset))
    except Exception:
        value = 1.0
    return value if value > 0 else 1.0


def route_length_bounds(specialty: Optional[str], game_map=None) -> tuple:
    """(shortest, longest) line for the specialty in grid units; None where it sets no limit.

    Lengths given in miles follow the map's scale and are kept within the map's size, so a small
    map can still hold a line."""
    profile = PROFILES.get(specialty or '') or {}
    lo, hi = profile.get('min_route'), profile.get('max_route')
    lo_mi, hi_mi = profile.get('min_route_miles'), profile.get('max_route_miles')
    if lo_mi is None and hi_mi is None:
        return lo, hi
    mpg = miles_per_grid_unit(game_map)
    lo = float(lo_mi) / mpg if lo_mi is not None else lo
    hi = float(hi_mi) / mpg if hi_mi is not None else hi
    width = float(getattr(game_map, 'width', 0) or 0) if game_map is not None else 0.0
    height = float(getattr(game_map, 'height', 0) or 0) if game_map is not None else 0.0
    if width > 0 and height > 0:
        if lo is not None:
            lo = min(lo, 0.35 * min(width, height))
        if hi is not None:
            hi = min(hi, 0.75 * (width ** 2 + height ** 2) ** 0.5)
    if lo is not None and hi is not None:
        hi = max(hi, lo + 1.0)
    return lo, hi


def horse_bus_length_bounds(specialty: Optional[str], year: int, game_map=None) -> tuple:
    """(shortest, longest) bus line in grid units while coaches are drawn by horses
    (AI_HORSE_BUS_LAST_YEAR), or (None, None) for other kinds of line and later years."""
    from game_presets import AI_HORSE_BUS_LAST_YEAR, AI_HORSE_BUS_MAX_MILES, AI_HORSE_BUS_MIN_MILES
    if (PROFILES.get(specialty or '') or {}).get('mode') != 'bus' or int(year) > AI_HORSE_BUS_LAST_YEAR:
        return None, None
    mpg = miles_per_grid_unit(game_map)
    return float(AI_HORSE_BUS_MIN_MILES) / mpg, float(AI_HORSE_BUS_MAX_MILES) / mpg


def first_line_length_bounds(specialty: Optional[str], game_map=None) -> tuple:
    """(shortest, longest) first line for the specialty in grid units, or (None, None) when it
    has no separate first-line lengths."""
    profile = PROFILES.get(specialty or '') or {}
    lo_mi, hi_mi = profile.get('first_line_min_route_miles'), profile.get('first_line_max_route_miles')
    if lo_mi is None and hi_mi is None:
        return None, None
    mpg = miles_per_grid_unit(game_map)
    return (float(lo_mi) / mpg if lo_mi is not None else None,
            float(hi_mi) / mpg if hi_mi is not None else None)


def stop_spacing_grid(specialty: Optional[str], game_map) -> Optional[float]:
    """Least gap between stops the specialty wants, in grid units (None: no own spacing)."""
    miles = (PROFILES.get(specialty or '') or {}).get('stop_spacing_miles')
    return float(miles) / miles_per_grid_unit(game_map) if miles else None


def max_lines(specialty: Optional[str]) -> Optional[int]:
    """Most lines of this specialty a company runs (None: no limit)."""
    value = (PROFILES.get(specialty or '') or {}).get('max_lines')
    return int(value) if value else None


def _rail_vehicle_class(trainset) -> str:
    """'heavy', 'metro' or 'light' from the locomotive's attributes (no names). Light: cars that run
    on their own in the street, drawn by horses or fed by an overhead wire (horsecars, trolleys, LRVs)."""
    loco = getattr(trainset, 'locomotive', None)
    if loco is None:
        return 'metro'
    speed = float(getattr(loco, 'top_speed', 0) or 0)
    own_capacity = float(getattr(loco, 'capacity', 0) or 0)
    hauls_cars = bool(getattr(loco, 'can_have_railcars', False))
    if hauls_cars and (own_capacity <= 0 or speed >= 80):
        return 'heavy'
    fuel = getattr(getattr(loco, 'fuel', None), 'name', getattr(loco, 'fuel', None))
    if not hauls_cars and (getattr(loco, 'needs_overhead_wire', False) or fuel == 'Food'):
        return 'light'
    return 'metro'


def vehicle_class_for_service(service: Optional[str], *, is_bus: bool) -> str:
    if is_bus:
        return 'express_bus' if service in ('express', 'commuter_bus') else 'light'
    return {'commuter': 'heavy', 'commuter_bus': 'heavy', 'local': 'metro', 'light': 'light'}.get(service or '', 'metro')


def vehicle_score(wanted_class: str, vehicle, price: float) -> float:
    """Higher is better for a line wanting ``wanted_class`` vehicles."""
    capacity = float(getattr(vehicle, 'capacity', 0) or 0)
    if not capacity and hasattr(vehicle, 'get_capacity'):
        try:
            capacity = float(vehicle.get_capacity() or 0)
        except Exception:
            capacity = 0.0
    loco = getattr(vehicle, 'locomotive', None)
    speed = float(getattr(loco if loco is not None else vehicle, 'top_speed', 0) or 0)
    price = max(1.0, float(price or 1))
    if loco is None:  # bus
        if wanted_class == 'express_bus':
            return capacity * 2 + speed * 3 - price / 50.0
        return -price + capacity * 0.5
    match = 10_000 if _rail_vehicle_class(vehicle) == wanted_class else 0
    if wanted_class == 'heavy':
        # Commuter trains: as many seats as possible, then speed for the long runs.
        return match + capacity * 4 + speed * 5 - price / 50.0
    if wanted_class == 'light':
        # The best street car on sale: seats and speed for the money.
        return match + capacity + speed * 3 - price / 50.0
    return match + capacity * 2 + speed * 4 - price / 50.0   # (a faster train carries more people with less crew)

"""Lawsuit excuses that need a real cause: a company only gives grounds for them by what its
lines do (see RULES.md, Lawsuits and Excuses).

- Noise Pollution: steam engines (coal or wood) running at street level or on elevated track
  through the most crowded parts of the map, from NOISE_COMPLAINT_START_YEAR.
- Environmental Damage: smoke-belching vehicles (coal or wood, and from
  SMOKE_COMPLAINT_OIL_FROM_YEAR also oil, i.e. diesel) running through the most crowded parts of
  the map, from ENVIRONMENTAL_COMPLAINT_START_YEAR (underground too: the smoke has to go somewhere).

These causes are never handed out at random. Each year end a company with cause may draw a
complaint (CONDUCT_COMPLAINT_CHANCE per cause), and a suit over one of them is a real case only
against a company that gives cause.
"""
import math
import random

NOISE_POLLUTION = 'Noise Pollution'
ENVIRONMENTAL_DAMAGE = 'Environmental Damage'
CAUSE_REQUIRED = frozenset({NOISE_POLLUTION, ENVIRONMENTAL_DAMAGE})

_NOISY_LEVELS = frozenset({'street', 'ground', 'above_ground'})
_SAMPLE_STEP_GRID = 0.25


def _fuel_name(vehicle) -> str:
    unit = getattr(vehicle, 'locomotive', None) or vehicle
    fuel = getattr(unit, 'fuel', None)
    if fuel is None:
        return ''
    return str(getattr(fuel, 'name', None) or type(fuel).__name__)


def _dense_population_threshold(game_map) -> float:
    """Population of a cell at the edge of the map's most crowded cells (top fraction)."""
    from game_presets import CONDUCT_COMPLAINT_DENSE_TOP_FRACTION
    population = getattr(game_map, 'population', None) or {}
    year = getattr(getattr(game_map, '_game', None), 'get_year', lambda: None)()
    cached = getattr(game_map, '_conduct_dense_threshold', None)
    if cached is not None and cached[0] == year and cached[1] == len(population):
        return cached[2]
    values = sorted((v for v in population.values() if v and v > 0), reverse=True)
    if not values:
        threshold = math.inf
    else:
        idx = min(len(values) - 1, int(len(values) * float(CONDUCT_COMPLAINT_DENSE_TOP_FRACTION)))
        threshold = float(max(1, values[idx]))
    try:
        game_map._conduct_dense_threshold = (year, len(population), threshold)
    except Exception:
        pass
    return threshold


def _dense_length_grid(game_map, route, levels, allowed_levels=None) -> float:
    """Grid length of the route through crowded cells (only segments at ``allowed_levels``)."""
    population = getattr(game_map, 'population', None) or {}
    threshold = _dense_population_threshold(game_map)
    if not population or threshold == math.inf:
        return 0.0
    total = 0.0
    for i in range(len(route) - 1):
        level = levels[i] if i < len(levels) else 'street'
        if allowed_levels is not None and level not in allowed_levels:
            continue
        (x0, y0), (x1, y1) = route[i][:2], route[i + 1][:2]
        length = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(math.ceil(length / _SAMPLE_STEP_GRID)))
        piece = length / steps
        for k in range(steps):
            t = (k + 0.5) / steps
            cell = (int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t)))
            if float(population.get(cell, 0) or 0) >= threshold:
                total += piece
    return total


def _miles_per_grid(game_map) -> float:
    try:
        return float(game_map.miles_per_grid_unit())
    except Exception:
        return 1.0


def line_conduct_causes(game_map, line, year: int) -> dict:
    """{cause: reason} this line gives grounds for in ``year`` (empty when none)."""
    from game_presets import (
        CONDUCT_COMPLAINT_MIN_DENSE_MILES, ENVIRONMENTAL_COMPLAINT_START_YEAR,
        NOISE_COMPLAINT_START_YEAR, SMOKE_COMPLAINT_OIL_FROM_YEAR,
    )
    vehicles = list(getattr(line, 'vehicles', None) or [])
    route = list(getattr(line, 'route', None) or [])
    if not vehicles or len(route) < 2 or game_map is None:
        return {}
    year = int(year)
    levels = list(getattr(line, 'elevation_levels', None) or [])
    fuels = {_fuel_name(v) for v in vehicles}
    name = getattr(line, 'name', 'line')
    mpg = _miles_per_grid(game_map)
    causes = {}
    if year >= NOISE_COMPLAINT_START_YEAR and fuels & {'Coal', 'Wood'}:
        miles = _dense_length_grid(game_map, route, levels, _NOISY_LEVELS) * mpg
        if miles >= CONDUCT_COMPLAINT_MIN_DENSE_MILES:
            causes[NOISE_POLLUTION] = f"steam engines on {name} through {miles:.1f} crowded miles above ground"
    smoky = {'Coal', 'Wood'} | ({'Oil'} if year >= SMOKE_COMPLAINT_OIL_FROM_YEAR else set())
    if year >= ENVIRONMENTAL_COMPLAINT_START_YEAR and fuels & smoky:
        miles = _dense_length_grid(game_map, route, levels, None) * mpg
        if miles >= CONDUCT_COMPLAINT_MIN_DENSE_MILES:
            causes[ENVIRONMENTAL_DAMAGE] = f"smoke from {name} over {miles:.1f} crowded miles"
    return causes


def player_conduct_causes(game_map, player, year: int) -> dict:
    """{cause: reason} the company's lines give grounds for in ``year``."""
    if game_map is None or player is None:
        return {}
    lines = game_map.get_lines_by_name() or {}
    causes = {}
    for line_name in player.get_line_names() or []:
        line = lines.get(line_name)
        if line is None:
            continue
        for cause, reason in line_conduct_causes(game_map, line, year).items():
            causes.setdefault(cause, reason)
    return causes


def excuse_for_cause(cause: str):
    from lawsuit import LAWSUIT_EXCUSES
    return next((e for e in LAWSUIT_EXCUSES if e.cause == cause), None)


def random_excuse(game_map, targets, year: int, rng=None):
    """A random excuse against all ``targets``: any that needs no cause, or one needing a cause
    that every target gives."""
    from lawsuit import LAWSUIT_EXCUSES
    rng = rng or random
    targets = [t for t in (targets or []) if t is not None]
    shared = None
    for t in targets:
        own = set(player_conduct_causes(game_map, t, year))
        shared = own if shared is None else shared & own
    pool = [e for e in LAWSUIT_EXCUSES if e.cause not in CAUSE_REQUIRED or e.cause in (shared or set())]
    return rng.choice(pool) if pool else None


def add_conduct_complaints(game_map, players, year: int, rng=None) -> list:
    """Year end: each company with cause may draw a complaint for it (one held at a time per
    cause). Returns [(player, cause, reason)] of complaints added."""
    from game_presets import CONDUCT_COMPLAINT_CHANCE
    rng = rng or random
    added = []
    for player in players or []:
        if player.is_player_eliminated():
            continue
        held = {getattr(e, 'cause', None) for e in player.get_lawsuit_excuses()}
        for cause, reason in player_conduct_causes(game_map, player, year).items():
            if cause in held or rng.random() >= float(CONDUCT_COMPLAINT_CHANCE):
                continue
            excuse = excuse_for_cause(cause)
            if excuse is not None:
                player.add_lawsuit_excuse(excuse)
                added.append((player, cause, reason))
    return added

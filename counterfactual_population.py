"""Counterfactual population: the map's great towns grow up somewhere else in every game.

A map preset lists the places a town may grow around in ``POPULATION_CENTERS`` ((name, lat, lon), ...)
and at least how many of them a game gets in ``POPULATION_CENTER_COUNT``. With the New Game setting on, one for
every LAND_PER_CENTER square miles of land is drawn at random, spread over the map. One of them is the largest
city, as large as history's (the preset's ``LARGEST_CENTER_PEOPLE``: Manhattan), and larger maps have more great
cities besides it: one for every LAND_PER_GREAT_CITY, GREAT_CITY_SIZE times as large as the other centres. People live
around each in a bell curve (Gaussian), wider for more people; a small share lives all over the land.
That is how a game starts: from then on every place grows by what is there (growth_bonus), the centres too.
The map's total is still history's. The map keeps the centres in ``_population_centers``:
[{'name', 'x', 'y', 'share'}, ...], the largest first ('share': how the others compare in size).
"""
import math

import numpy as np

COUNTRY_SHARE = 0.3          # of the people outside the largest city live evenly over all the land, the rest in the other centres
SIZE_SPREAD = (0.5, 1.5)     # how unequal the other centres are
LAND_PER_CENTER = 900        # square miles
CENTER_SPACING_MILES = 3.0   # at least; on larger maps a third of the side of the square each centre has
LAND_PER_GREAT_CITY = 4000   # square miles (the largest city is one of them)
GREAT_CITY_SIZE = 4.0
GREAT_CITY_SPACING_MILES = 25.0
LARGEST_EDGE_SHARE = 0.05    # the largest city is at least this share of the map's longer side from every edge
PEOPLE_PER_SQUARE_MILE = 60_000   # in the middle of a centre: more people, a wider bell curve
MIN_SPREAD_MILES = 0.7       # the narrowest one (its standard deviation)


def approved_centers(game_map) -> tuple:
    from map_preset_loader import _preset_hook
    return tuple(_preset_hook(getattr(game_map, 'map_preset_name', None), 'POPULATION_CENTERS', ()) or ())


def _homes(game_map) -> list:
    """The cells people can live in: land, without the uninhabited areas."""
    from special_locations import apply_uninhabited_areas
    apply_uninhabited_areas(game_map)    # (finds those areas' cells the first time, and keeps them)
    empty = getattr(game_map, '_uninhabited_cell_caps', None) or {}
    deleted = getattr(game_map, '_deleted_population_points', None) or ()
    return [c for c, people in game_map.population.items()
            if people > 0 and c not in deleted and c not in empty]


def choose_centers(game_map, rng) -> list:
    """Draw the game's centres from the approved places."""
    from map_preset_loader import _preset_hook, get_map_bounds
    b = get_map_bounds(game_map.map_preset_name)
    homes = np.array(_homes(game_map), dtype=float)
    miles = game_map.miles_per_grid_unit()
    places = []
    for name, lat, lon in approved_centers(game_map):
        x = (lon - b['min_lon']) / (b['max_lon'] - b['min_lon']) * game_map.width
        y = (lat - b['min_lat']) / (b['max_lat'] - b['min_lat']) * game_map.height
        if len(homes) and np.hypot(homes[:, 0] - x, homes[:, 1] - y).min() <= 1.0:   # (not in the water)
            places.append((name, x, y))
    rng.shuffle(places)
    land = len(homes) * miles ** 2
    wanted = max(int(_preset_hook(game_map.map_preset_name, 'POPULATION_CENTER_COUNT', 5) or 5), round(land / LAND_PER_CENTER))
    spacing = max(CENTER_SPACING_MILES, math.sqrt(land / wanted) / 3)
    chosen = []

    def apart(c, others, spacing: float) -> bool:
        return all(math.hypot(c['x'] - o['x'], c['y'] - o['y']) * miles >= spacing for o in others)
    for apart_by in {spacing: 1, CENTER_SPACING_MILES: 1}:   # (closer together only when there is no room)
        for name, x, y in places:
            c = {'name': name, 'x': x, 'y': y}
            if len(chosen) < wanted and apart(c, chosen, apart_by):
                chosen.append(c)
    if not chosen:
        return []
    margin = LARGEST_EDGE_SHARE * max(game_map.width, game_map.height)
    inside = [c for c in chosen
              if min(c['x'], c['y'], game_map.width - c['x'], game_map.height - c['y']) >= margin]
    if inside:       # (the largest city comes first)
        chosen.remove(inside[0])
        chosen.insert(0, inside[0])
    for c in chosen:
        c['share'] = rng.uniform(*SIZE_SPREAD)
    great = chosen[:1]
    for c in chosen[1:]:
        if len(great) < round(land / LAND_PER_GREAT_CITY) and apart(c, great, GREAT_CITY_SPACING_MILES):
            c['share'] *= GREAT_CITY_SIZE
            great.append(c)
    return chosen


def _largest_share(game_map, year: int) -> float:
    """The part of the map's people who live in and around the largest city."""
    from map import population_target_for_year
    from map_preset_loader import _preset_hook
    people = _preset_hook(game_map.map_preset_name, 'LARGEST_CENTER_PEOPLE')
    year = min(max(year, min(people)), max(people))
    return population_target_for_year(people, year) / _total(game_map, year)


def _spread(game_map, cells, total: float, year: int):
    """How many of ``total`` people live in each of ``cells`` (rows of x, y) in ``year``."""
    miles = game_map.miles_per_grid_unit()
    centers = game_map._population_centers
    people = np.zeros(len(cells))
    largest = total * _largest_share(game_map, year)
    in_others, sizes = (total - largest) * (1.0 - COUNTRY_SHARE), sum(c['share'] for c in centers[1:])
    for k, c in enumerate(centers):
        here = largest if k == 0 else in_others * c['share'] / sizes
        sigma = max(MIN_SPREAD_MILES, math.sqrt(here / (2 * math.pi * PEOPLE_PER_SQUARE_MILE)))
        d2 = ((cells[:, 0] - c['x']) ** 2 + (cells[:, 1] - c['y']) ** 2) * miles ** 2
        bell = np.exp(-d2 / (2 * sigma ** 2))
        people += here * bell / bell.sum()
    return people + max(0.0, total - people.sum()) / len(cells)


def _total(game_map, year: int) -> float:
    from map import population_target_for_year
    return float(population_target_for_year(game_map.population_settings()['population_targets_by_year'], year))


def start(game_map, year: int, rng) -> None:
    """Draw the centres and settle the starting population around them. Maps without approved
    places keep their own population."""
    if not approved_centers(game_map):
        return
    from special_locations import active_locations, add_special_location_population, open_special_locations, \
        remove_special_location_population
    centers = choose_centers(game_map, rng)
    if not centers:
        return
    everyone = sum(game_map.population.values())
    remove_special_location_population(game_map)
    game_map._population_centers, game_map._area_offsets = centers, {}
    game_map._special_opened = {}
    homes = _homes(game_map)
    cells = np.array(homes, dtype=float)
    others = sum(game_map.population.values()) - sum(game_map.population[c] for c in homes)

    def settle(total: int) -> None:
        """Put ``total`` people in the cells, at least one in each."""
        people = 1.0 + _spread(game_map, cells, total - len(homes), year)
        whole = np.floor(people).astype(int)
        whole[np.argsort(whole - people, kind='stable')[:total - int(whole.sum())]] += 1
        for cell, n in zip(homes, whole.tolist()):
            game_map.population[cell] = n
    # The same number of people as without this setting, with the crowds of the places that stand.
    settle(everyone - others)
    open_special_locations(game_map, year)
    crowds = sum(people for _loc, people in active_locations(game_map, year))
    if crowds:
        settle(everyone - others - crowds)
    add_special_location_population(game_map, year)


def correct_lifts(game_map, year: int) -> None:
    """Games saved before 30 December 2026 counted growth that places never got as done by their lines and
    streets (growth_bonus.keep_real_lift): bring that down to how many times more people than in the bell
    curves live there."""
    lifts = [getattr(game_map, name, None) or {} for name in ('_station_lifts', '_road_lifts')]
    if not getattr(game_map, '_population_centers', None) or not any(lifts):
        return
    homes = _homes(game_map)
    without = _spread(game_map, np.array(homes, dtype=float), _total(game_map, year), year)
    for cell, people in zip(homes, without.tolist()):
        counted = math.prod(kept.get(cell, 1.0) for kept in lifts)
        real = max(1.0, game_map.population[cell] / max(people, 1e-9))
        if counted > real:
            for kept in lifts:
                if cell in kept:
                    kept[cell] **= math.log(real) / math.log(counted)

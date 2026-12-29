"""Counterfactual population: the map's great towns grow up somewhere else in every game.

A map preset lists the places a town may grow around in ``POPULATION_CENTERS`` ((name, lat, lon), ...)
and how many of them a game gets in ``POPULATION_CENTER_COUNT``. With the New Game setting on, that
many are drawn at random, CENTER_SPACING_MILES apart, and one of them is the largest city, as large as
history's (the preset's ``LARGEST_CENTER_PEOPLE``: Manhattan). People live
around each in a bell curve (Gaussian) that widens as it grows; a small share lives all over the land.
The map's total is still history's. The map keeps the centres in ``_population_centers``:
[{'name', 'x', 'y', 'share'}, ...], the largest first ('share': how the others compare in size).
"""
import math

import numpy as np

COUNTRY_SHARE = 0.3          # of the people outside the largest city live evenly over all the land, the rest in the other centres
SIZE_SPREAD = (0.5, 1.5)     # how unequal the other centres are
CENTER_SPACING_MILES = 3.0
LARGEST_EDGE_SHARE = 0.05    # the largest city is at least this share of the map's longer side from every edge
PEOPLE_PER_SQUARE_MILE = 60_000   # in the middle of a centre: more people, a wider bell curve
KEEP_SHAPE = 0.05            # of a cell's gap to its place in the bell curves (random swings...) is closed a year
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
    wanted = int(_preset_hook(game_map.map_preset_name, 'POPULATION_CENTER_COUNT', 5) or 5)
    chosen = []
    for name, x, y in places:
        if len(chosen) < wanted and all(
                math.hypot(x - c['x'], y - c['y']) * miles >= CENTER_SPACING_MILES for c in chosen):
            chosen.append({'name': name, 'x': x, 'y': y})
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


def growth(game_map, year: int):
    """{cell: its growth factor from ``year`` - 1 to ``year``} as its centres grow (stations, streets
    and the random swing come on top), or None where the population is history's."""
    if not getattr(game_map, '_population_centers', None):
        return None
    homes = _homes(game_map)
    cells = np.array(homes, dtype=float)
    # (after the last census target the map declines as a whole: see post_end_population_factor)
    before, now = (
        _spread(game_map, cells, _total(game_map, y), y) for y in (year - 1, year))
    decline = game_map.post_end_population_factor(year) / game_map.post_end_population_factor(year - 1)
    # What stations and streets have added to a cell stays; other drift slowly goes back to the curves.
    stations, roads = getattr(game_map, '_station_lifts', None) or {}, getattr(game_map, '_road_lifts', None) or {}
    towns = getattr(game_map, '_station_towns', None) or {}
    lifts = np.array([stations.get(c, 1.0) * roads.get(c, 1.0) for c in homes])
    town = np.array([towns.get(c, 0.0) for c in homes])
    fitting = before * lifts + town * before.sum()
    fitting_now = now * lifts + town * now.sum()
    people = np.array([game_map.population[c] for c in homes], dtype=float)
    gap = fitting / fitting.sum() / (people / people.sum())
    return dict(zip(homes, (fitting_now / fitting * decline * gap ** KEEP_SHAPE).tolist()))

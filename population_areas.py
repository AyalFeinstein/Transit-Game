"""The towns of a map whose growth follows their own census history.

A preset names the data file with ``POPULATION_AREAS_FILE`` (ny_metro_town_populations.json): every
town with its people at the census years and the map cells in it. The yearly growth (map.py) then
gives every town the growth of its own history instead of one rate for the whole map; stations and
streets still draw people on top of it, so a town with good service outgrows its history.
"""
import json
import os
from functools import lru_cache

_DIR = os.path.dirname(os.path.abspath(__file__))
SPREAD_SHARE = 0.3          # of a town's new people this share settles evenly over its land, the rest where people are
OLDER_GAME_KEEP = 0.95      # a game from before towns had histories: this share of a town's gap to its own is left a year


class PopulationAreas:
    def __init__(self, path: str):
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        self.years = data['years']
        self.names = [(name, county) for name, county, _people in data['towns']]
        self.people = [people for _name, _county, people in data['towns']]
        self.area_of = {}
        for y, runs in data['rows'].items():
            for k in range(0, len(runs), 3):
                first, last, area = runs[k:k + 3]
                for x in range(first, last + 1):
                    self.area_of[(x, int(y))] = area

    def targets(self, year: int) -> list:
        """Every town's people in ``year``: steady percentage growth between two censuses."""
        years = self.years
        year = min(max(int(year), years[0]), years[-1])
        k = min(sum(1 for y in years if y <= year), len(years) - 1)
        t = (year - years[k - 1]) / (years[k] - years[k - 1])
        return [max(1.0, p[k - 1]) * (max(1.0, p[k]) / max(1.0, p[k - 1])) ** t for p in self.people]


@lru_cache(maxsize=4)
def _load(path: str) -> PopulationAreas:
    return PopulationAreas(path)


def areas_of(preset_name: str):
    """The preset's PopulationAreas, or None when its growth has no history by town."""
    from map_preset_loader import _preset_hook
    name = _preset_hook(preset_name, 'POPULATION_AREAS_FILE', None) if preset_name else None
    path = os.path.join(_DIR, name) if name else ''
    return _load(path) if path and os.path.exists(path) else None


def _people_by_area(areas: PopulationAreas, population: dict) -> list:
    totals = [0.0] * len(areas.people)
    for cell, people in population.items():
        area = areas.area_of.get(cell)
        if area is not None and people > 0:
            totals[area] += people
    return totals


def set_start(game_map, year: int) -> None:
    """Give every town its census count at the start of a game."""
    areas = areas_of(getattr(game_map, 'map_preset_name', None))
    if areas is None:
        return
    from special_locations import uninhabited_checker
    limit = uninhabited_checker(game_map)     # (marshes and airfields stay empty: the town lives beside them)
    homes = {cell: people for cell, people in game_map.population.items()
             if people > 0 and cell in areas.area_of and (limit is None or limit(*cell) is None)}
    totals, targets = _people_by_area(areas, homes), areas.targets(year)
    for cell, people in homes.items():
        area = areas.area_of[cell]
        game_map.population[cell] = max(1, int(round(people * targets[area] / totals[area])))
    game_map._area_offsets = {}      # (nothing to make up for: see growth)


def growth(game_map, year: int) -> tuple:
    """(area of each cell, each area's growth factor from ``year`` - 1 to ``year``), or (None, None)."""
    areas = areas_of(getattr(game_map, 'map_preset_name', None))
    if areas is None:
        return None, None
    before, now = areas.targets(year - 1), areas.targets(year)
    factors = [b / a for a, b in zip(before, now)]
    offsets = getattr(game_map, '_area_offsets', None)
    if offsets is None:              # (a game from before: its towns move to their own history bit by bit)
        totals = _people_by_area(areas, game_map.population)
        whole = sum(totals) / sum(before)
        offsets = game_map._area_offsets = {
            k: have / (want * whole) for k, (have, want) in enumerate(zip(totals, before)) if have > 0 and whole > 0}
    for k, offset in list(offsets.items()):
        left = offset ** OLDER_GAME_KEEP
        factors[k] *= left / offset
        offsets[k] = left
        if abs(left - 1.0) < 0.01:
            del offsets[k]
    return areas.area_of, factors

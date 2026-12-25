"""New York City map, with the streets of each game year.

The population, water, events and special locations of map_presets_nyc (which new games no longer
offer; see REPLACED_BY there), with streets that open over time. It draws land, water, parks and the
streets open in the game year instead of today's OpenStreetMap tiles, and lines and AI companies can
only use those same streets. Both street files are made by generate_nyc_historic_streets.py from the
years in nyc_street_dates.py.
"""
MAP_NAME = "New York City"
MAP_ID = "nyc_historic"
NEW_GAME_DEFAULT = False
REPLACED_BY = None
MAP_VIEW_CENTER = (40.758, -73.9855)

HISTORIC_STREETS_FILE = 'nyc_historic_streets.js'   # drawn, in static/
ROAD_DATA_FILE = 'nyc_historic_roads.npz'           # the same dated streets, for the rules and the AI
SAME_GEOGRAPHY_AS = 'nyc'                           # share its saved land raster and population cells


def is_nyc_historic_map(*_args, **_kwargs) -> bool:
    """Never guessed from a map's location (that is the NYC map's): only used when chosen by name."""
    return False


def get_nyc_historic_map_display_name() -> str:
    return MAP_NAME


def __getattr__(name: str):
    """Everything else is the NYC map's (get_nyc_historic_bounds -> get_nyc_bounds, ...)."""
    if name.startswith('__'):
        raise AttributeError(name)
    from map_preset_loader import load_map_preset
    value = getattr(load_map_preset('nyc'), name.replace('nyc_historic', 'nyc'))
    if callable(value):
        globals()[name] = value   # (asked for very often: found directly from now on)
    return value


def __dir__() -> list:
    """The game finds some hooks (population start and growth) by listing a preset's names."""
    from map_preset_loader import load_map_preset
    return sorted(set(globals()) | set(dir(load_map_preset('nyc'))))

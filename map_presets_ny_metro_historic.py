"""New York Metropolitan Zone map, with the streets of each game year.

map_presets_ny_metro (which new games no longer offer; see REPLACED_BY there) with streets that open
over time, made the same way as the city's (see map_presets_nyc_historic). Both street files are made
by "generate_nyc_historic_streets.py ny_metro_historic" from the years in nyc_street_dates.py.
"""
MAP_NAME = "New York Metropolitan Zone"
MAP_ID = "ny_metro_historic"
NEW_GAME_DEFAULT = False
REPLACED_BY = "ny_metro_region"   # (new games get the larger map; this one stays for games saved on it)
MAP_VIEW_CENTER = (40.758, -73.9855)

HISTORIC_STREETS_FILE = 'ny_metro_historic_streets.js'   # drawn, in static/
ROAD_DATA_FILE = 'ny_metro_historic_roads.npz'           # the same dated streets, for the rules and the AI
EXTRA_ROAD_DATA_FILES = ()                               # (none of today's streets besides them)
SAME_GEOGRAPHY_AS = 'ny_metro'                           # share its saved land raster and population cells


def is_ny_metro_historic_map(*_args, **_kwargs) -> bool:
    """Never guessed from a map's location (that is the metropolitan map's): only used when chosen by name."""
    return False


def get_ny_metro_historic_map_display_name() -> str:
    return MAP_NAME


def __getattr__(name: str):
    """Everything else is the metropolitan map's (get_ny_metro_historic_bounds -> get_ny_metro_bounds, ...)."""
    if name.startswith('__'):
        raise AttributeError(name)
    from map_preset_loader import load_map_preset
    value = getattr(load_map_preset('ny_metro'), name.replace('ny_metro_historic', 'ny_metro'))
    if callable(value):
        globals()[name] = value   # (asked for very often: found directly from now on)
    return value


def __dir__() -> list:
    """The game finds some hooks (population start and growth) by listing a preset's names."""
    from map_preset_loader import load_map_preset
    return sorted(set(globals()) | set(dir(load_map_preset('ny_metro'))))

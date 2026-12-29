"""NYC Map Presets
All configuration for the NYC proper map should be defined here.
Follows standardized preset format for easy customization.

Precomputed included points / population: run generate_nyc_*.py scripts (not at game startup).
"""

# Map identification
MAP_NAME = "New York City"
REPLACED_BY = "nyc_historic"   # (new games get the streets of their year; this one stays for old saves)
MAP_ID = "nyc"

from nyc_city_data import (  # shared with the NY Metro map
    AREA_BOXES, GOVERNORS_ISLAND_BOUNDS, GOVERNORS_ISLAND_OSM_RELATION_ID, NYC_BOUNDS,
    NYC_BOUNDS_EXTENDED_BROOKLYN_SW, NYC_HISTORICAL_BRIDGES, NYC_HISTORICAL_ROADS, PLACE_NAMES, POPULATION_CENTERS, LARGEST_CENTER_PEOPLE,
    TEMP_EXTEND_BROOKLYN_SW_BOUNDS, TRANSIT_COMPANY_NAMES, WORKPLACE_DENSITY_ZONES,
    HIGH_GROUND_AREAS, UNINHABITED_AREAS, SPECIAL_LOCATIONS, HYPOTHETICAL_LOCATIONS,
    _get_active_nyc_bounds, get_nyc_bounds, get_nyc_population_at_location, is_in_governors_island,
)
from nyc_city_data import MANHATTAN_AREAS as _MANHATTAN_AREAS, MANHATTAN_RESIDENTS_1830 as _MANHATTAN_RESIDENTS_1830

# Manhattan starts with its 1830 census count (map_preset_loader.apply_preset_start_population_shares
# keeps it so after the map's load-time fills; the precomputed grid is set the same way by
# generate_nyc_census_population_weights.py, which also counts its workplaces downtown).
START_POPULATION_SHARES = (
    {'name': 'Manhattan', 'areas': _MANHATTAN_AREAS, 'residents': _MANHATTAN_RESIDENTS_1830},
)


POPULATION_CENTER_COUNT = 5      # of the approved POPULATION_CENTERS in one game (counterfactual_population)

# Timeline settings
NYC_TIMELINE = {
    'start_year': 1830,
    'end_year': 2050,
}

# Public Transit Authority settings
PUBLIC_TA_CONFIG = {
    'establishment_year': 1930,
    'annual_funding': 50000,
    'starting_money': 140000,   # (x1.4 with the players' starting money on 13 December 2026)
}

# Zoom settings
NYC_ZOOM = {
    'default_zoom': 11,
    'min_zoom': 10,  # Can't zoom out too far
    'max_zoom': 20,  # (OSM tiles stop at 19: zoom 20 enlarges them)
}

# Default line names for companies on this map (first line A, second B, etc.)
# Boundaries (keys in ny_metro_osm_relation_polygons.json) whose population is not part of
# this map: the New York City map shows only New York City.
EXCLUDED_POPULATION_REGIONS = ('nj_state',)


DEFAULT_LINE_NAMES = [
    "Hudson Line",
    "Harlem Service",
    "Lexington Line",
    "Queens Boulevard Line",
    "Brooklyn Crosstown",
    "Seventh Avenue Line",
    "Fulton Street Line",
    "East Side Line",
    "West Side Line",
    "Rockaway Branch",
    "Crosstown Link",
    "Waterfront Line",
    "Midtown Connector",
    "Downtown Link",
    "River Line",
    "Park Avenue Line",
    "Bridge Line",
    "East River Line",
    "Harbor Shuttle",
    "Metro Local",
]
# Default schedule scheme for new lines
DEFAULT_SCHEDULE_SCHEME = {"peak": 1.0, "off_peak": 0.8, "night": 0.3}

# Water/land detection (for NYC - approximate boundaries)
# These are approximate rectangular areas for water bodies
# Includes all water areas: Hudson River, Harlem River, East River, Lower Bay, Long Island Sound
# Also includes areas outside NYC proper that should have no population
NYC_WATER_AREAS = [
    {'min_lat': 40.70, 'max_lat': 40.88, 'min_lon': -74.08, 'max_lon': -74.02},
    {'min_lat': 40.68, 'max_lat': 40.78, 'min_lon': -73.97, 'max_lon': -73.955},
    {'min_lat': 40.64, 'max_lat': 40.70, 'min_lon': -74.05, 'max_lon': -74.02},
    {'min_lat': 40.50, 'max_lat': 40.64, 'min_lon': -74.05, 'max_lon': -73.95},
    {'min_lat': 40.49, 'max_lat': 40.65, 'min_lon': -74.30, 'max_lon': -74.25},
    {'min_lat': 40.64, 'max_lat': 40.70, 'min_lon': -74.25, 'max_lon': -74.02},
    {'min_lat': 40.89, 'max_lat': 40.92, 'min_lon': -73.90, 'max_lon': -73.85},
    {'min_lat': 40.80, 'max_lat': 40.85, 'min_lon': -73.95, 'max_lon': -73.92},
    {'min_lat': 40.57, 'max_lat': 40.65, 'min_lon': -73.92, 'max_lon': -73.80},
    {'min_lat': 40.50, 'max_lat': 40.55, 'min_lon': -74.05, 'max_lon': -73.70},
]

# Areas outside NYC proper that should have no population
# NOTE: These are rectangular approximations. Actual borough boundaries and water bodies are not rectangles,
# so these bounds may include some water/outside areas or exclude some valid land. For more accurate
# boundaries, OSM polygon queries would be needed, but those are too slow for point generation.
    # New Jersey (Hoboken, Union City, Hackensack, etc.) - all of New Jersey including water around it
NYC_EXCLUDED_AREAS = [
    # New Jersey (west of Hudson River) - all of New Jersey should be excluded including water
    # Northern NJ (Hoboken, Jersey City, Newark, etc.) - west of Hudson River
    {'min_lat': 40.68, 'max_lat': 40.90, 'min_lon': -74.50, 'max_lon': -74.05},  # Northern NJ (west of Hudson)
    # Southern NJ area west of Staten Island (Staten Island is -74.30 to -74.02)
    {'min_lat': 40.49, 'max_lat': 40.65, 'min_lon': -74.50, 'max_lon': -74.30},  # Southern NJ west of Staten Island
    # New Jersey cities north of Staten Island (Bayonne, Elizabeth, etc.) - these are at 40.66-40.68, west of -74.05
    {'min_lat': 40.65, 'max_lat': 40.68, 'min_lon': -74.50, 'max_lon': -74.05},  # NJ cities north of Staten Island
    # Pelham Manor and north (north of Bronx) - extended to catch all areas north
    {'min_lat': 40.92, 'max_lat': 41.00, 'min_lon': -73.95, 'max_lon': -73.75},
    # East of Queens/Long Island (Great Neck, Nassau County, etc.) - extend further east
    {'min_lat': 40.50, 'max_lat': 40.90, 'min_lon': -73.70, 'max_lon': -73.50},
]

def is_water_location(lat: float, lon: float, osm_integration=None) -> bool:
    """True for water, and for places that are not part of this map (off the map, or in New
    Jersey). Uses the offline OSM coastline / lake data and the real New Jersey boundary; the
    rough rectangles below are only a fallback when that data file is missing."""
    active_bounds = _get_active_nyc_bounds()
    if (lat < active_bounds['min_lat'] or lat > active_bounds['max_lat'] or
            lon < active_bounds['min_lon'] or lon > active_bounds['max_lon']):
        return True
    try:
        mask = get_water_mask()
        if mask.has_data():
            if is_in_governors_island(lat, lon):
                return False
            if any(mask.in_region(name, lat, lon) for name in EXCLUDED_POPULATION_REGIONS):
                return True
            return mask.is_water_latlon(lat, lon)
    except Exception:
        pass
    return _is_water_location_rectangles(lat, lon, osm_integration)


def _is_water_location_rectangles(lat: float, lon: float, osm_integration=None) -> bool:
    """Fallback water test from rectangles (used only without the offline water data).
    Check if a location (lat, lon) is in a water area or excluded area.
    Uses OSM data if available for accurate water detection (rivers aren't straight).
    Returns True if the location is in water or outside NYC proper, False otherwise.
    Upper Manhattan and Bronx are included (even if population is 0)."""
    # Manhattan island bounds (includes Upper Manhattan)
    MANHATTAN_BOUNDS = {
        'min_lat': 40.70, 'max_lat': 40.88,  # Extended to include Upper Manhattan
        'min_lon': -74.02, 'max_lon': -73.93
    }
    
    # Bronx bounds (all of Bronx should be included)
    BRONX_BOUNDS = {
        'min_lat': 40.80, 'max_lat': 40.92,
        'min_lon': -73.95, 'max_lon': -73.75
    }
    
    # Brooklyn bounds (protect Brooklyn from water detection)
    # Extended south/west a bit to match TEMP_EXTEND_BROOKLYN_SW_BOUNDS usage.
    BROOKLYN_BOUNDS = {
        'min_lat': 40.50, 'max_lat': 40.75,
        'min_lon': -74.15, 'max_lon': -73.70
    }
    
    # Queens bounds (protect Queens from water detection) - stop at Long Island boundary
    QUEENS_BOUNDS = {
        'min_lat': 40.57, 'max_lat': 40.80,
        'min_lon': -74.05, 'max_lon': -73.70
    }
    
    # Staten Island bounds (protect Staten Island from water detection)
    STATEN_ISLAND_BOUNDS = {
        'min_lat': 40.49, 'max_lat': 40.65,
        'min_lon': -74.30, 'max_lon': -74.02
    }

    # Governors Island (included in buildable area; harbor water bbox must not swallow it)
    GOVERNORS_ISLAND = GOVERNORS_ISLAND_BOUNDS
    
    active_bounds = _get_active_nyc_bounds()

    # First check if outside NYC proper bounds (should have no population)
    if (lat < active_bounds['min_lat'] or lat > active_bounds['max_lat'] or
        lon < active_bounds['min_lon'] or lon > active_bounds['max_lon']):
        return True  # Outside bounds = no population
    
    for excluded_area in NYC_EXCLUDED_AREAS:
        if (excluded_area['min_lat'] <= lat <= excluded_area['max_lat'] and
            excluded_area['min_lon'] <= lon <= excluded_area['max_lon']):
            return True

    if is_in_governors_island(lat, lon):
        return False

    if osm_integration and hasattr(osm_integration, 'is_water_at_latlon'):
        try:
            if osm_integration.is_water_at_latlon(lat, lon):
                if (MANHATTAN_BOUNDS['min_lat'] <= lat <= MANHATTAN_BOUNDS['max_lat'] and
                    MANHATTAN_BOUNDS['min_lon'] <= lon <= MANHATTAN_BOUNDS['max_lon']):
                    # In Manhattan - check if it's actually in a defined water area (rivers)
                    for water_area in NYC_WATER_AREAS:
                        if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                            water_area['min_lon'] <= lon <= water_area['max_lon']):
                            return True  # In water (Hudson/East River)
                    return False  # In Manhattan, not water
                
                if (BRONX_BOUNDS['min_lat'] <= lat <= BRONX_BOUNDS['max_lat'] and
                    BRONX_BOUNDS['min_lon'] <= lon <= BRONX_BOUNDS['max_lon']):
                    for water_area in NYC_WATER_AREAS:
                        if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                            water_area['min_lon'] <= lon <= water_area['max_lon']):
                            return True  # In water
                    return False  # In Bronx, not water
                
                if (BROOKLYN_BOUNDS['min_lat'] <= lat <= BROOKLYN_BOUNDS['max_lat'] and
                    BROOKLYN_BOUNDS['min_lon'] <= lon <= BROOKLYN_BOUNDS['max_lon']):
                    # In Brooklyn - check if it's actually in a defined water area
                    for water_area in NYC_WATER_AREAS:
                        if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                            water_area['min_lon'] <= lon <= water_area['max_lon']):
                            return True  # In water
                    return False  # In Brooklyn, not water
                
                if (QUEENS_BOUNDS['min_lat'] <= lat <= QUEENS_BOUNDS['max_lat'] and
                    QUEENS_BOUNDS['min_lon'] <= lon <= QUEENS_BOUNDS['max_lon']):
                    # In Queens - check if it's actually in a defined water area
                    for water_area in NYC_WATER_AREAS:
                        if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                            water_area['min_lon'] <= lon <= water_area['max_lon']):
                            return True  # In water
                    return False  # In Queens, not water
                
                if (STATEN_ISLAND_BOUNDS['min_lat'] <= lat <= STATEN_ISLAND_BOUNDS['max_lat'] and
                    STATEN_ISLAND_BOUNDS['min_lon'] <= lon <= STATEN_ISLAND_BOUNDS['max_lon']):
                    # In Staten Island - check if it's actually in a defined water area
                    for water_area in NYC_WATER_AREAS:
                        if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                            water_area['min_lon'] <= lon <= water_area['max_lon']):
                            return True  # In water
                    return False  # In Staten Island, not water

                if (GOVERNORS_ISLAND['min_lat'] <= lat <= GOVERNORS_ISLAND['max_lat'] and
                    GOVERNORS_ISLAND['min_lon'] <= lon <= GOVERNORS_ISLAND['max_lon']):
                    return False  # Governors Island is land (buildable)
                
                # Outside Manhattan/Bronx/Brooklyn/Queens/Staten Island, trust OSM
                return True
        except:
            pass  # Fall back to preset water areas if OSM fails
    
    # Fallback: Check preset water areas (for areas not covered by OSM or if OSM unavailable)
    # Check if in Manhattan (including Upper Manhattan) - not water unless in river
    if (MANHATTAN_BOUNDS['min_lat'] <= lat <= MANHATTAN_BOUNDS['max_lat'] and
        MANHATTAN_BOUNDS['min_lon'] <= lon <= MANHATTAN_BOUNDS['max_lon']):
        # Check if it's actually in a water area (rivers)
        for water_area in NYC_WATER_AREAS:
            if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                water_area['min_lon'] <= lon <= water_area['max_lon']):
                return True  # In water (Hudson/East River)
        return False  # In Manhattan, not water (may have 0 population but is included)
    
    # Check if in Bronx - all Bronx is included (may have 0 population)
    if (BRONX_BOUNDS['min_lat'] <= lat <= BRONX_BOUNDS['max_lat'] and
        BRONX_BOUNDS['min_lon'] <= lon <= BRONX_BOUNDS['max_lon']):
        # Check if it's actually in a water area (Harlem River, Long Island Sound)
        for water_area in NYC_WATER_AREAS:
            if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                water_area['min_lon'] <= lon <= water_area['max_lon']):
                return True  # In water
        return False  # In Bronx, not water (may have 0 population but is included)
    
    # Check if in Brooklyn - protect from water detection
    if (BROOKLYN_BOUNDS['min_lat'] <= lat <= BROOKLYN_BOUNDS['max_lat'] and
        BROOKLYN_BOUNDS['min_lon'] <= lon <= BROOKLYN_BOUNDS['max_lon']):
        # Check if it's actually in a defined water area
        for water_area in NYC_WATER_AREAS:
            if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                water_area['min_lon'] <= lon <= water_area['max_lon']):
                return True  # In water
        return False  # In Brooklyn, not water
    
    # Check if in Queens - protect from water detection
    if (QUEENS_BOUNDS['min_lat'] <= lat <= QUEENS_BOUNDS['max_lat'] and
        QUEENS_BOUNDS['min_lon'] <= lon <= QUEENS_BOUNDS['max_lon']):
        # Check if it's actually in a defined water area
        for water_area in NYC_WATER_AREAS:
            if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                water_area['min_lon'] <= lon <= water_area['max_lon']):
                return True  # In water
        return False  # In Queens, not water
    
    # Check if in Staten Island - protect from water detection
    if (STATEN_ISLAND_BOUNDS['min_lat'] <= lat <= STATEN_ISLAND_BOUNDS['max_lat'] and
        STATEN_ISLAND_BOUNDS['min_lon'] <= lon <= STATEN_ISLAND_BOUNDS['max_lon']):
        # Check if it's actually in a defined water area
        for water_area in NYC_WATER_AREAS:
            if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
                water_area['min_lon'] <= lon <= water_area['max_lon']):
                return True  # In water
        return False  # In Staten Island, not water

    # Governors Island — land in the harbor (not harbor water)
    if (GOVERNORS_ISLAND['min_lat'] <= lat <= GOVERNORS_ISLAND['max_lat'] and
        GOVERNORS_ISLAND['min_lon'] <= lon <= GOVERNORS_ISLAND['max_lon']):
        return False
    
    # Check water areas for other locations
    for water_area in NYC_WATER_AREAS:
        if (water_area['min_lat'] <= lat <= water_area['max_lat'] and
            water_area['min_lon'] <= lon <= water_area['max_lon']):
            return True
    
    return False


# Line types AI companies may specialize in here (see ai_specialties.SPECIALTIES).
# The city map is too small for commuter rail.
AI_LINE_SPECIALTIES = (
    'city_rail', 'light_rail', 'local_bus', 'express_bus', 'all_bus', 'ferry',
)

# Population settings for NYC - historical milestones for realistic growth
# Sources: NYC Planning, US Census. Growth was rapid 1830-1900, moderate 1900-1950, flat 1950-2000.
NYC_POPULATION = {
    'base_year': 1830,
    'total_population_1830': 242_278,  # the five boroughs in 1830 (US Census)
    'min_population_per_location': 0,
    'max_population_per_location_1830': 5000,
    'population_growth_rate': 0.02,  # Fallback when targets not used
    'population_variation': (-0.01, 0.03),
    'location_growth_variation': (0.9, 1.1),
    'max_population_per_location': 50000,
    # US Census counts every decade for the five boroughs (present-day boundaries, so no jump at
    # the 1898 consolidation; the map has no people in New Jersey). 2030-2050: NYMTC's 2055
    # forecast. The starting grid is scaled to the 1830 figure.
    'population_targets_by_year': {
        1830: 242_278,
        1840: 391_114,
        1850: 696_115,
        1860: 1_174_779,
        1870: 1_478_103,
        1880: 1_911_698,
        1890: 2_507_414,
        1900: 3_437_202,
        1910: 4_766_883,
        1920: 5_620_048,
        1930: 6_930_446,
        1940: 7_454_995,
        1950: 7_891_957,
        1960: 7_781_984,
        1970: 7_894_862,
        1980: 7_071_639,
        1990: 7_322_564,
        2000: 8_008_278,
        2010: 8_175_133,
        2020: 8_804_190,
        2030: 8_763_000,  # projected (NYMTC 2055 forecast)
        2040: 9_136_000,  # projected (NYMTC 2055 forecast)
        2050: 9_419_000,  # projected (NYMTC 2055 forecast)
    },
}


def is_nyc_map(map_center_lat: float = None, map_center_lon: float = None, width: int = None, height: int = None) -> bool:
    """Determine if a map configuration matches NYC proper map.
    
    Args:
        map_center_lat: Center latitude of the map
        map_center_lon: Center longitude of the map
        width: Map width in grid squares
        height: Map height in grid squares
        
    Returns:
        True if the map matches NYC configuration, False otherwise
    """
    if map_center_lat is None or map_center_lon is None:
        return False
    
    active_bounds = _get_active_nyc_bounds()

    lat_match = abs(map_center_lat - active_bounds['center_lat']) < 0.1
    lon_match = abs(map_center_lon - active_bounds['center_lon']) < 0.1
    
    dim_match = True
    if width is not None and height is not None:
        dim_match = ((width == active_bounds['width'] or abs(width - active_bounds['width']) <= 5) and
                     (height == active_bounds['height'] or abs(height - active_bounds['height']) <= 5))
    
    return lat_match and lon_match and dim_match


# The lending bank is the "Bank of New York City" (the display name's "OSM" is the data source).
BANK_PLACE_NAME = "New York City"


def get_nyc_map_display_name() -> str:
    """Get the display name for NYC map in UI dropdowns."""
    return "OSM New York City"


def get_nyc_default_center_lat() -> float:
    """Get default center latitude for NYC map."""
    return _get_active_nyc_bounds()['center_lat']


def get_nyc_default_center_lon() -> float:
    """Get default center longitude for NYC map."""
    return _get_active_nyc_bounds()['center_lon']


def get_nyc_timeline() -> dict:
    """Get NYC timeline dictionary. All NYC-specific timeline logic should use this function."""
    return NYC_TIMELINE.copy()


def get_nyc_zoom() -> dict:
    """Get NYC zoom settings dictionary. All NYC-specific zoom logic should use this function."""
    return NYC_ZOOM.copy()


def get_nyc_population_settings() -> dict:
    """Get NYC population settings dictionary. All NYC-specific population settings should use this function."""
    return NYC_POPULATION.copy()


def get_place_names() -> tuple:
    """Neighbourhood centres used to name stations and lines on this map."""
    return PLACE_NAMES


def get_borough_labels() -> tuple:
    """The boroughs' names written on the map: (name, lat, lon)."""
    from nyc_city_data import BOROUGH_LABELS
    return BOROUGH_LABELS


def get_area_boxes() -> tuple:
    """Broad areas used for names when no neighbourhood is near."""
    return AREA_BOXES


def get_water_mask():
    """Offline coastline / lake / boundary data for this map."""
    from map_presets_ny_water_utils import WATER_MASK
    return WATER_MASK


# Small boosts to yearly population growth in Brooklyn and Queens while they grew fastest.
# Areas are lat/lon boxes that together cover each borough's land (rough at the borders).
_BROOKLYN_AREAS = (
    {'min_lat': 40.57, 'max_lat': 40.68, 'min_lon': -74.04, 'max_lon': -73.86},   # south and east
    {'min_lat': 40.68, 'max_lat': 40.70, 'min_lon': -74.00, 'max_lon': -73.90},   # Brooklyn Heights to Bushwick
    {'min_lat': 40.70, 'max_lat': 40.735, 'min_lon': -73.965, 'max_lon': -73.90},  # Williamsburg, Greenpoint
)
_QUEENS_AREAS = (
    {'min_lat': 40.735, 'max_lat': 40.765, 'min_lon': -73.958, 'max_lon': -73.70},  # Long Island City east
    {'min_lat': 40.765, 'max_lat': 40.80, 'min_lon': -73.935, 'max_lon': -73.70},   # Astoria to Bayside
    {'min_lat': 40.68, 'max_lat': 40.735, 'min_lon': -73.90, 'max_lon': -73.70},    # Ridgewood to Queens Village
    {'min_lat': 40.54, 'max_lat': 40.68, 'min_lon': -73.86, 'max_lon': -73.70},     # Jamaica, Rockaways
)
# (name, first year, last year, areas, extra yearly growth, description)
AREA_GROWTH_BONUSES = (
    ("Brooklyn Ferry Suburbs", 1835, 1860, _BROOKLYN_AREAS, 0.015,
     "Steam ferries make Brooklyn a commuter town for Manhattan."),
    ("Brooklyn Bridge Growth", 1883, 1898, _BROOKLYN_AREAS, 0.01,
     "The Brooklyn Bridge draws new residents across the East River."),
    ("Brooklyn Subway Era", 1905, 1930, _BROOKLYN_AREAS, 0.01,
     "New bridges and subway lines fill in Brooklyn's outer neighbourhoods."),
    ("Queens Bridge and Subway Boom", 1909, 1932, _QUEENS_AREAS, 0.015,
     "The Queensboro Bridge and new subway lines open Queens to development."),
    ("Queens Postwar Suburbs", 1946, 1965, _QUEENS_AREAS, 0.01,
     "Postwar housing spreads across eastern Queens."),
)


def get_events() -> list:
    """Historical events for this map: the city's, plus Brooklyn and Queens growth periods."""
    from events import AreaGrowthBonusEvent
    from nyc_events import get_nyc_events
    return get_nyc_events() + [AreaGrowthBonusEvent(*bonus) for bonus in AREA_GROWTH_BONUSES]


def get_road_utils():
    """Module holding this map's street network data and queries."""
    import map_presets_nyc_road_utils
    return map_presets_nyc_road_utils


def get_point_area_map() -> dict:
    """Get point-to-area mapping for area-specific population changes (borough, etc). Used by map_preset_loader."""
    try:
        from nyc_population_map import NYC_POPULATION_MAP
        return NYC_POPULATION_MAP
    except ImportError:
        return {}


def get_excluded_water_points() -> set:
    """Get grid points that are always water. Used by map_preset_loader."""
    try:
        return set(NYC_EXCLUDED_POINTS)
    except NameError:
        return set()


def is_point_on_road_at_year(x: float, y: float, current_year: int, game_map) -> bool:
    """Check if grid point is on a road at current_year. Used by map_preset_loader."""
    from map_presets_nyc_road_utils import is_point_on_road_at_year as _impl
    return _impl(x, y, current_year, game_map, bounds=get_nyc_bounds())


def get_land_crossings(game_map, current_year: int) -> list:
    """Bridges and tunnels riders can walk or drive across in ``current_year`` (grid polylines)."""
    from map_presets_nyc_road_utils import _latlon_to_grid as _to_grid
    from nyc_city_data import land_crossings_at_year
    bounds = get_nyc_bounds()
    return land_crossings_at_year(current_year, lambda lat, lon: _to_grid(lat, lon, game_map, bounds))


def is_point_on_bridge_at_year(x: float, y: float, current_year: int, game_map) -> bool:
    """Check if grid point is on a bridge at current_year. Used by map_preset_loader."""
    from map_presets_nyc_road_utils import is_point_on_bridge_at_year as _impl
    return _impl(x, y, current_year, game_map, bounds=get_nyc_bounds())


def polyline_follows_streets_for_ai(game_map, points: list, current_year: int) -> bool:
    """True when every land segment of an AI opener polyline lies on buildable streets."""
    from map_presets_nyc_road_utils import _polyline_land_segments_on_street
    return _polyline_land_segments_on_street(game_map, list(points or []), current_year)


def preload_road_data(game_map) -> None:
    """Preload road spatial index at game start. Avoids 2-5s load on first AI turn."""
    from map_presets_nyc_road_utils import _build_road_spatial_index
    _build_road_spatial_index(game_map)


def ai_station_population_at_grid(px: float, py: float, game_map, pop_map: dict) -> int:
    """AI station population: geodesic-capped so Hudson/NJ grid sites do not borrow Manhattan pop."""
    from map_presets_nyc_road_utils import population_at_station_site_geographic
    return population_at_station_site_geographic(game_map, px, py, pop_map, get_nyc_bounds())


def get_road_segment_points_for_ai(game_map, current_year: int, max_points: int = 12,
                                   existing_line_routes=None, min_length_grid=None, max_length_grid=None,
                                   min_endpoint_population=None, rng=None) -> list:
    """Return grid points along street polylines for AI line building. Used by map_preset_loader.
    Uses min_endpoint_population=50 to prioritize high-population areas (Manhattan, Brooklyn Heights)."""
    from map_presets_nyc_road_utils import get_road_segment_points_for_ai as _impl
    min_pop = 1000 if min_endpoint_population is None else min_endpoint_population  # Require 1000+ to avoid low-pop areas (e.g. NJ waterfront)
    return _impl(game_map, current_year, max_points, existing_line_routes=existing_line_routes,
                 min_length_grid=min_length_grid, max_length_grid=max_length_grid,
                 min_endpoint_population=min_pop, rng=rng)


def count_available_line_corridors(game_map, current_year: int, bounds=None) -> dict:
    from map_presets_nyc_road_utils import count_available_line_corridors as _impl
    return _impl(game_map, current_year, bounds=bounds)


def get_geo_feature_name_for_line_naming(
    game_map, x: float, y: float, current_year: int = None, max_distance_m: float = 150.0,
) -> str:
    """Geographic label within max_distance_m of (x,y) for AI line names (OSM roads)."""
    from map_presets_nyc_road_utils import get_geo_feature_name_for_line_naming as _impl
    year = int(current_year) if current_year is not None else (getattr(game_map, "start_year", 1830) or 1830)
    return _impl(game_map, float(x), float(y), year, bounds=get_nyc_bounds(), max_distance_m=max_distance_m)


def get_streets_route_runs_along(
    game_map,
    route_points: list,
    current_year: int = None,
    max_distance_m: float = 40.0,
    min_route_fraction: float = 0.5,
) -> list:
    """Street names whose OSM polylines the route follows within max_distance_m."""
    from map_presets_nyc_road_utils import get_streets_route_runs_along as _impl
    year = int(current_year) if current_year is not None else (getattr(game_map, "start_year", 1830) or 1830)
    return _impl(
        game_map, list(route_points or []), year, bounds=get_nyc_bounds(),
        max_distance_m=max_distance_m, min_route_fraction=min_route_fraction,
    )


def get_bridge_polyline_between_shores(
    game_map, shore_a: tuple, shore_b: tuple, current_year: int, max_points: int = 12,
) -> list:
    from map_presets_nyc_road_utils import get_bridge_polyline_between_shores as _impl
    return _impl(game_map, shore_a, shore_b, current_year, bounds=None, max_points=max_points)


def get_road_extension_points_from_end(game_map, base_pt: tuple, other_end_pt: tuple, current_year: int,
                                       extend_from_end: bool, max_points: int = 6, prefer_bridges: bool = False,
                                       exclude_road_names=None, _chain_depth: int = 0,
                                       max_neighbor_street_gap_grid: float = None) -> list:
    """Return grid points along street polylines for AI line extension. Used by map_preset_loader."""
    from map_presets_nyc_road_utils import get_road_extension_points_from_end as _impl
    return _impl(
        game_map, base_pt, other_end_pt, current_year, extend_from_end, max_points,
        bounds=None, prefer_bridges=prefer_bridges, exclude_road_names=exclude_road_names, _chain_depth=_chain_depth,
        max_neighbor_street_gap_grid=max_neighbor_street_gap_grid,
    )


def get_ferry_segment_points_for_ai(game_map, current_year: int, max_points: int = 12, existing_line_routes=None, rng=None, start_near=None) -> list:
    """NYC ferry route candidates: water crossings near population, ending on the shore."""
    from map_preset_utils import ai_ferry_segment_candidates
    return ai_ferry_segment_candidates('nyc', get_nyc_bounds(), game_map, max_points=max_points, rng=rng,
                                       start_near=start_near)


def get_station_name_for_point(x: float, y: float, game_map, current_year: int = None, line_name: str = None, existing_names: set = None) -> str:
    """Return a human-friendly station name for (x,y) on the NYC map.
    Prefers nearby road names; falls back to borough/area label. Intended for AI station naming."""
    try:
        year = int(current_year) if current_year is not None else getattr(game_map, "start_year", 1830) or 1830
    except Exception:
        year = 1830
    existing_names = existing_names or set()

    # Cross-streets ("Canal St & Broadway") or the neighbourhood; older logic below is the fallback.
    try:
        from geo_naming import station_name_for_point
        geo = station_name_for_point(game_map, x, y, year, existing_names)
        if geo:
            return geo
    except Exception:
        pass

    try:
        from game_presets import pick_major_terminal_station_name
        year_i = int(year)
        mix = (
            int(getattr(game_map, "start_year", 1830) or 1830)
            ^ year_i * 997
            ^ int(round(x * 1000))
            ^ (int(round(y * 1000)) << 7)
            ^ len(existing_names) * 31
        )
        major = pick_major_terminal_station_name(mix, existing_names)
        if major:
            return major
    except Exception:
        pass

    area_label = ""
    try:
        import math
        from game_presets import AI_STATION_STREET_NAME_MAX_DISTANCE_GRID
        area_map = get_point_area_map() or {}
        ix, iy = int(round(x)), int(round(y))
        best_d = float("inf")
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                key = (ix + dx, iy + dy)
                a = area_map.get(key)
                if not isinstance(a, str) or not a.strip():
                    continue
                d = math.hypot(x - key[0], y - key[1])
                if d <= AI_STATION_STREET_NAME_MAX_DISTANCE_GRID and d < best_d:
                    best_d = d
                    area_label = a.strip()
    except Exception:
        area_label = ""

    # 1) Nearest road name (best signal) — wider search catches dense street grid
    road_name = ""
    try:
        from map_presets_nyc_road_utils import get_nearest_road_name_for_point, format_osm_road_name_for_display
        from game_presets import AI_STATION_STREET_NAME_MAX_DISTANCE_GRID
        road_name = get_nearest_road_name_for_point(
            game_map, x, y, year, bounds=get_nyc_bounds(), tolerance_grid=2.0, max_segments=220,
            max_distance_grid=AI_STATION_STREET_NAME_MAX_DISTANCE_GRID,
        )
    except Exception:
        road_name = ""

    def _clean(s: str) -> str:
        s = (s or "").replace("_", " ").strip()
        # Drop common internal suffixes while keeping meaningful phrases
        for suf in (" Manhattan", " Brooklyn", " Queens", " Bronx", " Staten Island"):
            if s.endswith(suf) and len(s) > len(suf) + 3:
                s = s[: -len(suf)].strip()
        return s

    def _title_road_phrase(s: str) -> str:
        """Make OSM key fragments readable (preserve ordinals like 42nd)."""
        return format_osm_road_name_for_display(s)

    street_display = _title_road_phrase(road_name)
    name = street_display

    # Combine neighborhood + street when both are informative (e.g. "Harlem / Lexington Av")
    if area_label and street_display:
        al, sl = area_label.lower(), street_display.lower()
        if al not in sl and sl not in al:
            name = f"{area_label} — {street_display}"
    elif area_label and not street_display:
        name = area_label

    # 3) Last resort
    if not name:
        name = "Station"

    # Ensure uniqueness — prefer neighborhood or grid position over "Jackson Street (2)" for every stop.
    if name not in existing_names:
        return name
    if area_label and area_label.lower() not in name.lower():
        area_cand = f"{area_label} — {name}"
        if area_cand not in existing_names:
            return area_cand
    k = 2
    while f"{name} ({k})" in existing_names and k < 999:
        k += 1
    return f"{name} ({k})"


FILLED_CELL_POPULATION_1830 = 25   # (open country: the quietest cells of 1830's Queens, Bronx and Staten Island)


def population_fill_regions() -> dict:
    """All land of the five boroughs carries people (map.py fills in the cells the table below
    lacks), but for marshes, airfields and the like."""
    from special_locations import is_uninhabited
    return {'nyc_boroughs': lambda lat, lon: 0 if is_uninhabited(UNINHABITED_AREAS, lat, lon) else FILLED_CELL_POPULATION_1830}


def initialize_nyc_population(width: int, height: int, map_center_lat: float = None, map_center_lon: float = None) -> dict:
    """Initialize population dictionary for NYC map from NYC_INITIAL_POPULATION."""
    from map_preset_utils import get_preset_file_info, read_initial_population_from_file

    class _TempMap:
        map_preset_name = "nyc"

    source = dict(NYC_INITIAL_POPULATION)
    preset_info = get_preset_file_info(_TempMap())
    if preset_info:
        file_pop = read_initial_population_from_file(*preset_info)
        if file_pop:
            source = file_pop

    from map_preset_utils import spread_population_from_anchors

    anchors: dict[tuple[int, int], int] = {}
    for (x, y), pop in source.items():
        if 0 <= x <= width and 0 <= y <= height:
            anchors[(x, y)] = int(pop or 0)

    return spread_population_from_anchors(anchors, width, height)


# Pre-computed excluded points - cleared, will be regenerated from OSM
NYC_EXCLUDED_POINTS = []


NYC_INITIAL_POPULATION: dict[tuple[int, int], int] = {
    (10, 5): 58,
    (10, 6): 53,
    (10, 7): 13,
    (10, 10): 71,
    (11, 6): 64,
    (11, 7): 87,
    (11, 8): 111,
    (11, 9): 67,
    (11, 10): 44,
    (11, 11): 18,
    (12, 6): 107,
    (12, 7): 111,
    (12, 8): 58,
    (12, 9): 84,
    (12, 10): 58,
    (12, 11): 24,
    (13, 7): 104,
    (13, 8): 111,
    (13, 9): 107,
    (13, 10): 49,
    (13, 11): 20,
    (13, 12): 5,
    (13, 13): 15,
    (13, 14): 15,
    (14, 7): 102,
    (14, 8): 98,
    (14, 9): 111,
    (14, 10): 87,
    (14, 11): 64,
    (14, 12): 15,
    (14, 13): 15,
    (14, 14): 15,
    (14, 16): 64,
    (14, 17): 100,
    (14, 18): 56,
    (14, 19): 109,
    (14, 20): 67,
    (15, 8): 109,
    (15, 9): 78,
    (15, 10): 29,
    (15, 11): 100,
    (15, 12): 15,
    (15, 13): 15,
    (15, 14): 15,
    (15, 15): 15,
    (15, 16): 104,
    (15, 17): 24,
    (15, 18): 33,
    (15, 19): 58,
    (15, 20): 56,
    (16, 9): 22,
    (16, 10): 13,
    (16, 11): 11,
    (16, 12): 27,
    (16, 13): 76,
    (16, 14): 33,
    (16, 15): 53,
    (16, 16): 95,
    (16, 17): 78,
    (16, 18): 82,
    (16, 19): 16,
    (16, 20): 69,
    (17, 9): 93,
    (17, 10): 11,
    (17, 11): 100,
    (17, 12): 78,
    (17, 14): 104,
    (17, 16): 69,
    (17, 17): 100,
    (17, 18): 24,
    (17, 20): 98,
    (18, 11): 24,
    (18, 12): 11,
    (18, 13): 84,
    (18, 14): 20,
    (18, 15): 100,
    (18, 16): 67,
    (18, 17): 56,
    (18, 18): 95,
    (18, 19): 78,
    (18, 20): 89,
    (19, 10): 13,
    (19, 11): 62,
    (19, 12): 102,
    (19, 13): 76,
    (19, 14): 51,
    (19, 15): 33,
    (19, 16): 98,
    (19, 17): 67,
    (19, 18): 16,
    (19, 19): 87,
    (19, 20): 51,
    (20, 11): 20,
    (20, 12): 49,
    (20, 13): 71,
    (20, 14): 36,
    (20, 15): 38,
    (20, 16): 107,
    (20, 17): 69,
    (20, 18): 31,
    (20, 19): 24,
    (20, 20): 31,
    (21, 12): 84,
    (21, 13): 33,
    (21, 15): 62,
    (21, 19): 22,
    (21, 20): 53,
    (22, 14): 111,
    (22, 15): 56,
    (22, 16): 82,
    (22, 17): 38,
    (22, 18): 107,
    (22, 19): 89,
    (22, 20): 62,
    (22, 21): 27,
    (23, 15): 69,
    (23, 16): 84,
    (23, 17): 111,
    (23, 18): 16,
    (24, 15): 38,
    (24, 16): 64,
    (25, 18): 30,
    (25, 19): 6,
    (25, 20): 20,
    (26, 17): 7,
    (26, 18): 14,
    (26, 19): 40,
    (26, 20): 13,
    (26, 21): 13,
    (26, 25): 1,
    (26, 26): 1,
    (26, 29): 1,
    (27, 13): 71,
    (27, 14): 58,
    (27, 17): 45,
    (27, 18): 39,
    (27, 19): 57,
    (27, 20): 19,
    (27, 21): 79,
    (27, 22): 77,
    (27, 23): 54,
    (27, 24): 101,
    (27, 25): 1,
    (27, 26): 1,
    (27, 27): 25830,
    (27, 28): 21272,
    (27, 29): 9091,
    (27, 30): 9091,
    (27, 31): 1114,
    (27, 32): 1114,
    (27, 33): 144,
    (28, 13): 47,
    (28, 14): 58,
    (28, 15): 37,
    (28, 16): 76,
    (28, 17): 61,
    (28, 18): 78,
    (28, 19): 80,
    (28, 20): 51,
    (28, 21): 70,
    (28, 22): 131,
    (28, 23): 41,
    (28, 24): 123,
    (28, 25): 240,
    (28, 26): 238,
    (28, 27): 25830,
    (28, 28): 21272,
    (28, 29): 9091,
    (28, 30): 9091,
    (28, 31): 1114,
    (28, 32): 1114,
    (28, 33): 144,
    (28, 34): 144,
    (28, 35): 144,
    (29, 13): 38,
    (29, 14): 66,
    (29, 15): 51,
    (29, 16): 34,
    (29, 17): 30,
    (29, 18): 63,
    (29, 19): 53,
    (29, 20): 16,
    (29, 21): 54,
    (29, 22): 92,
    (29, 23): 63,
    (29, 24): 108,
    (29, 25): 210,
    (29, 26): 252,
    (29, 27): 1,
    (29, 28): 21272,
    (29, 29): 9091,
    (29, 30): 9091,
    (29, 31): 1114,
    (29, 32): 1114,
    (29, 33): 144,
    (29, 34): 144,
    (29, 35): 144,
    (29, 36): 144,
    (29, 37): 144,
    (30, 13): 31,
    (30, 14): 32,
    (30, 15): 64,
    (30, 16): 75,
    (30, 17): 36,
    (30, 18): 25,
    (30, 19): 37,
    (30, 20): 73,
    (30, 21): 25,
    (30, 22): 127,
    (30, 23): 63,
    (30, 24): 118,
    (30, 25): 356,
    (30, 26): 402,
    (30, 27): 1,
    (30, 28): 1,
    (30, 29): 9091,
    (30, 30): 9091,
    (30, 31): 1114,
    (30, 32): 1114,
    (30, 33): 144,
    (30, 34): 144,
    (30, 35): 144,
    (30, 36): 144,
    (30, 37): 144,
    (30, 38): 1,
    (30, 39): 1,
    (31, 13): 37,
    (31, 14): 66,
    (31, 15): 46,
    (31, 16): 57,
    (31, 17): 36,
    (31, 18): 37,
    (31, 19): 34,
    (31, 20): 80,
    (31, 21): 75,
    (31, 22): 63,
    (31, 23): 122,
    (31, 24): 144,
    (31, 25): 195,
    (31, 26): 322,
    (31, 27): 861,
    (31, 28): 762,
    (31, 29): 1210,
    (31, 30): 969,
    (31, 31): 1,
    (31, 32): 1,
    (31, 33): 1,
    (31, 34): 144,
    (31, 35): 144,
    (31, 36): 144,
    (31, 37): 144,
    (31, 38): 144,
    (31, 39): 144,
    (31, 40): 287,
    (31, 41): 287,
    (32, 10): 1,
    (32, 11): 1,
    (32, 13): 77,
    (32, 14): 17,
    (32, 15): 66,
    (32, 16): 79,
    (32, 17): 80,
    (32, 18): 19,
    (32, 19): 66,
    (32, 20): 49,
    (32, 21): 31,
    (32, 22): 71,
    (32, 23): 62,
    (32, 24): 34,
    (32, 25): 48,
    (32, 26): 63,
    (32, 27): 676,
    (32, 28): 686,
    (32, 29): 810,
    (32, 30): 1191,
    (32, 31): 626,
    (32, 32): 300,
    (32, 33): 291,
    (32, 34): 144,
    (32, 35): 144,
    (32, 36): 144,
    (32, 37): 144,
    (32, 38): 144,
    (32, 39): 144,
    (32, 40): 287,
    (32, 41): 287,
    (32, 42): 287,
    (33, 10): 1,
    (33, 11): 1,
    (33, 12): 1,
    (33, 14): 46,
    (33, 15): 16,
    (33, 16): 29,
    (33, 17): 78,
    (33, 18): 45,
    (33, 19): 66,
    (33, 20): 43,
    (33, 21): 39,
    (33, 22): 110,
    (33, 23): 95,
    (33, 24): 31,
    (33, 25): 44,
    (33, 26): 79,
    (33, 27): 667,
    (33, 28): 710,
    (33, 29): 726,
    (33, 30): 1195,
    (33, 31): 513,
    (33, 32): 348,
    (33, 33): 294,
    (33, 34): 213,
    (33, 35): 319,
    (33, 37): 290,
    (33, 43): 287,
    (33, 46): 22,
    (33, 47): 22,
    (33, 48): 18,
    (34, 10): 1,
    (34, 11): 1,
    (34, 12): 1,
    (34, 14): 74,
    (34, 15): 58,
    (34, 16): 24,
    (34, 17): 49,
    (34, 18): 38,
    (34, 19): 68,
    (34, 20): 62,
    (34, 21): 66,
    (34, 22): 58,
    (34, 23): 49,
    (34, 24): 109,
    (34, 25): 9,
    (34, 26): 78,
    (34, 27): 13,
    (34, 28): 45,
    (34, 29): 50,
    (34, 30): 41,
    (34, 31): 43,
    (34, 32): 17,
    (34, 33): 8,
    (34, 34): 36,
    (34, 35): 41,
    (34, 36): 38,
    (34, 37): 10,
    (34, 38): 10,
    (34, 39): 24,
    (34, 40): 12,
    (34, 41): 33,
    (34, 42): 20,
    (34, 43): 39,
    (34, 44): 25,
    (34, 45): 16,
    (34, 46): 6,
    (34, 47): 38,
    (34, 48): 12,
    (34, 49): 39,
    (35, 11): 1,
    (35, 12): 1,
    (35, 14): 15,
    (35, 15): 15,
    (35, 16): 28,
    (35, 17): 38,
    (35, 18): 62,
    (35, 19): 81,
    (35, 20): 79,
    (35, 21): 22,
    (35, 22): 116,
    (35, 23): 107,
    (35, 24): 86,
    (35, 25): 46,
    (35, 26): 38,
    (35, 27): 24,
    (35, 28): 29,
    (35, 29): 32,
    (35, 30): 12,
    (35, 31): 44,
    (35, 32): 16,
    (35, 33): 19,
    (35, 34): 24,
    (35, 35): 36,
    (35, 36): 40,
    (35, 37): 23,
    (35, 38): 18,
    (35, 39): 14,
    (35, 40): 43,
    (35, 41): 34,
    (35, 42): 25,
    (35, 43): 24,
    (35, 44): 42,
    (35, 45): 37,
    (35, 46): 5,
    (35, 47): 42,
    (35, 48): 44,
    (35, 49): 8,
    (36, 11): 1,
    (36, 12): 1,
    (36, 14): 15,
    (36, 15): 15,
    (36, 16): 35,
    (36, 17): 20,
    (36, 18): 71,
    (36, 19): 67,
    (36, 20): 19,
    (36, 21): 45,
    (36, 22): 55,
    (36, 23): 11,
    (36, 24): 54,
    (36, 25): 16,
    (36, 26): 6,
    (36, 27): 42,
    (36, 28): 37,
    (36, 29): 11,
    (36, 30): 34,
    (36, 31): 14,
    (36, 32): 41,
    (36, 33): 16,
    (36, 34): 45,
    (36, 35): 43,
    (36, 37): 35,
    (36, 38): 6,
    (36, 39): 8,
    (36, 40): 35,
    (36, 41): 14,
    (36, 42): 23,
    (36, 43): 47,
    (36, 44): 20,
    (36, 45): 39,
    (36, 46): 39,
    (37, 12): 1,
    (37, 13): 49,
    (37, 14): 74,
    (37, 15): 15,
    (37, 16): 15,
    (37, 17): 15,
    (37, 19): 15,
    (37, 20): 77,
    (37, 21): 39,
    (37, 22): 41,
    (37, 23): 11,
    (37, 24): 12,
    (37, 25): 28,
    (37, 26): 5,
    (37, 27): 41,
    (37, 28): 17,
    (37, 29): 9,
    (37, 30): 37,
    (37, 31): 33,
    (37, 32): 23,
    (37, 33): 5,
    (37, 34): 15,
    (37, 35): 15,
    (37, 37): 37,
    (37, 38): 43,
    (37, 39): 23,
    (37, 40): 19,
    (37, 41): 44,
    (37, 42): 42,
    (37, 43): 15,
    (37, 44): 43,
    (37, 45): 44,
    (37, 46): 45,
    (38, 12): 1,
    (38, 13): 10,
    (38, 14): 50,
    (38, 20): 41,
    (38, 21): 32,
    (38, 22): 50,
    (38, 23): 25,
    (38, 24): 27,
    (38, 25): 34,
    (38, 26): 11,
    (38, 27): 23,
    (38, 28): 43,
    (38, 29): 12,
    (38, 30): 6,
    (38, 31): 33,
    (38, 32): 10,
    (38, 33): 25,
    (38, 34): 15,
    (38, 35): 15,
    (38, 38): 47,
    (38, 39): 9,
    (38, 40): 40,
    (38, 41): 31,
    (38, 42): 26,
    (38, 43): 26,
    (38, 44): 8,
    (38, 45): 36,
    (38, 46): 34,
    (39, 13): 54,
    (39, 21): 20,
    (39, 22): 17,
    (39, 23): 66,
    (39, 24): 56,
    (39, 25): 9,
    (39, 26): 35,
    (39, 27): 11,
    (39, 28): 51,
    (39, 29): 22,
    (39, 30): 63,
    (39, 31): 59,
    (39, 32): 46,
    (39, 33): 59,
    (39, 34): 66,
    (39, 35): 52,
    (39, 37): 46,
    (39, 38): 46,
    (39, 39): 48,
    (39, 40): 48,
    (39, 41): 17,
    (39, 42): 25,
    (39, 43): 20,
    (39, 44): 22,
    (39, 45): 29,
    (39, 46): 15,
    (39, 47): 14,
    (39, 48): 15,
    (39, 49): 12,
    (40, 13): 7,
    (40, 21): 42,
    (40, 22): 49,
    (40, 23): 14,
    (40, 24): 56,
    (40, 25): 47,
    (40, 26): 31,
    (40, 27): 19,
    (40, 28): 15,
    (40, 29): 16,
    (40, 30): 9,
    (40, 31): 14,
    (40, 32): 29,
    (40, 33): 42,
    (40, 34): 40,
    (40, 35): 52,
    (40, 37): 5,
    (40, 38): 35,
    (40, 39): 31,
    (40, 40): 22,
    (40, 41): 43,
    (40, 42): 49,
    (40, 43): 25,
    (40, 44): 28,
    (40, 45): 13,
    (40, 46): 18,
    (40, 47): 16,
    (40, 48): 16,
    (41, 21): 15,
    (41, 22): 15,
    (41, 23): 37,
    (41, 24): 42,
    (41, 25): 50,
    (41, 26): 49,
    (41, 27): 9,
    (41, 28): 30,
    (41, 29): 52,
    (41, 30): 51,
    (41, 31): 61,
    (41, 32): 10,
    (41, 33): 63,
    (41, 34): 8,
    (41, 35): 56,
    (41, 38): 15,
    (41, 39): 27,
    (41, 40): 30,
    (41, 41): 44,
    (41, 42): 33,
    (41, 43): 21,
    (41, 44): 5,
    (41, 45): 17,
    (41, 46): 16,
    (41, 47): 5,
    (42, 21): 15,
    (42, 22): 15,
    (42, 23): 46,
    (42, 24): 48,
    (42, 25): 10,
    (42, 26): 13,
    (42, 27): 17,
    (42, 28): 23,
    (42, 29): 56,
    (42, 30): 27,
    (42, 31): 33,
    (42, 32): 20,
    (42, 33): 34,
    (42, 34): 44,
    (42, 35): 26,
    (42, 37): 60,
    (42, 38): 16,
    (42, 39): 42,
    (42, 40): 20,
    (42, 41): 35,
    (42, 42): 31,
    (42, 43): 9,
    (42, 44): 8,
    (42, 45): 10,
    (42, 46): 8,
    (42, 47): 7,
    (43, 21): 15,
    (43, 22): 15,
    (43, 23): 58,
    (43, 24): 34,
    (43, 25): 41,
    (43, 26): 14,
    (43, 27): 46,
    (43, 28): 51,
    (43, 29): 42,
    (43, 30): 21,
    (43, 31): 46,
    (43, 32): 42,
    (43, 33): 28,
    (43, 34): 59,
    (43, 35): 29,
    (43, 37): 49,
    (43, 38): 43,
    (43, 39): 32,
    (43, 40): 26,
    (43, 41): 20,
    (43, 42): 25,
    (43, 43): 22,
    (43, 44): 27,
    (43, 45): 8,
    (43, 46): 16,
    (44, 21): 15,
    (44, 22): 15,
    (44, 23): 32,
    (44, 24): 9,
    (44, 25): 21,
    (44, 26): 56,
    (44, 27): 12,
    (44, 28): 43,
    (44, 29): 37,
    (44, 30): 32,
    (44, 31): 19,
    (44, 32): 24,
    (44, 33): 38,
    (44, 34): 41,
    (44, 35): 60,
    (44, 37): 37,
    (44, 38): 28,
    (44, 39): 43,
    (44, 40): 40,
    (44, 41): 35,
    (44, 42): 28,
    (44, 43): 21,
    (44, 44): 9,
    (44, 45): 26,
    (44, 46): 5,
    (45, 21): 15,
    (45, 22): 15,
    (45, 23): 30,
    (45, 24): 61,
    (45, 25): 16,
    (45, 26): 59,
    (45, 27): 22,
    (45, 28): 68,
    (45, 29): 66,
    (45, 30): 54,
    (45, 31): 28,
    (45, 32): 14,
    (45, 33): 53,
    (45, 34): 13,
    (45, 35): 7,
    (45, 41): 26,
    (45, 42): 35,
    (45, 43): 10,
    (45, 44): 8,
    (45, 45): 9,
    (45, 46): 2,
    (46, 21): 15,
    (46, 22): 15,
    (46, 23): 58,
    (46, 24): 19,
    (46, 25): 18,
    (46, 26): 38,
    (46, 27): 22,
    (46, 28): 9,
    (46, 29): 42,
    (46, 30): 43,
    (46, 31): 56,
    (46, 32): 30,
    (46, 33): 46,
    (46, 34): 41,
    (46, 42): 1,
    (46, 43): 1,
    (46, 44): 1,
    (46, 45): 1,
    (47, 22): 63,
    (47, 23): 64,
    (47, 24): 8,
    (47, 25): 51,
    (47, 26): 33,
    (47, 27): 33,
    (47, 28): 36,
    (47, 29): 19,
    (47, 30): 5,
    (47, 31): 65,
    (47, 32): 14,
    (47, 33): 7,
    (48, 30): 48,
    (48, 31): 8,
    (48, 32): 13,
    (49, 31): 49,
    (49, 32): 48
}



















def ai_relax_polyline_self_overlap_for_osm_candidate(
    current_year: int, min_pop_road: int, existing_line_routes,
) -> bool:
    """If True, ai.py may build despite polyline_has_self_overlap on preset OSM routes.

    Dense Manhattan corridors often false-positive after grid sampling; the same relaxation exists in
    map_presets_nyc_road_utils when collecting candidates (relax_self_overlap).
    """
    if existing_line_routes:
        return False
    return current_year == 1830 and int(min_pop_road or 0) >= 1000

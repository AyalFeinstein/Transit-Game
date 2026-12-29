"""New York City data shared by the maps that contain the city (NYC and NY Metro).

Bounds, the 1830 population model, neighbourhood and borough names, company names,
workplace density and the historical street list live here so that each map file can use
them without importing another map's preset module.
"""


# OSM relation for Governors Island landmass (included in buildable area with population).
GOVERNORS_ISLAND_OSM_RELATION_ID = 2389631
GOVERNORS_ISLAND_BOUNDS = {
    'min_lat': 40.684,
    'max_lat': 40.696,
    'min_lon': -74.028,
    'max_lon': -74.012,
}


def is_in_governors_island(lat: float, lon: float) -> bool:
    """True when a lat/lon lies on Governors Island (approximate bounds)."""
    return (
        GOVERNORS_ISLAND_BOUNDS['min_lat'] <= lat <= GOVERNORS_ISLAND_BOUNDS['max_lat']
        and GOVERNORS_ISLAND_BOUNDS['min_lon'] <= lon <= GOVERNORS_ISLAND_BOUNDS['max_lon']
    )

# NYC Proper bounds - covers all five boroughs including Staten Island
# NOTE: Keep this as the *default* bounds used by scripts unless they explicitly opt into
# a temporary extension.
NYC_BOUNDS = {
    'center_lat': 40.7128,  # NYC center (Manhattan)
    'center_lon': -73.9352,  # NYC center
    'min_lat': 40.4900,  # Southern edge (Staten Island)
    'max_lat': 40.9200,  # Northern edge (Bronx)
    'min_lon': -74.3000,  # Western edge (Staten Island - must include all of Staten Island)
    'max_lon': -73.7000,  # Eastern edge (Queens)
    'width': 50,
    'height': 50
}

# Temporary: extend the playable population grid slightly south and west of Brooklyn.
# This is useful when you want a bit of extra buildable space near Brooklyn's edge without
# redoing the full polygon point generation.
#
# IMPORTANT: This changes the (lat/lon)<->(x/y) mapping for NYC maps, so treat it as
# a temporary experimentation flag.
TEMP_EXTEND_BROOKLYN_SW_BOUNDS = True

NYC_BOUNDS_EXTENDED_BROOKLYN_SW = {
    **NYC_BOUNDS,
    # Extend a bit further south and west
    'min_lat': 40.4500,
    'min_lon': -74.3800,
}


def _get_active_nyc_bounds() -> dict:
    """Internal helper to pick the active NYC bounds."""
    if TEMP_EXTEND_BROOKLYN_SW_BOUNDS:
        return NYC_BOUNDS_EXTENDED_BROOKLYN_SW
    return NYC_BOUNDS


# AI company names for New York City (historical and plausible)
TRANSIT_COMPANY_NAMES = [
    "Hudson River Railroad",
    "Brooklyn & Manhattan Transit",
    "New York Central",
    "Erie Railroad",
    "Long Island Rail Road",
    "Pennsylvania Railroad",
    "Manhattan Railway Company",
    "Brooklyn Rapid Transit",
    "Interborough Rapid Transit",
    "Hudson & Manhattan Railroad",
    "New York & Harlem Railroad",
    "New York & New Haven Railroad",
    "Staten Island Railway",
    "Queens County Railroad",
    "Bronx & Westchester Railway",
    "Jersey Central Railroad",
    "Metropolitan Railway",
    "Delaware & Hudson",
    "Reading Railroad",
]


# Population figures count workplaces as well as residents. Manhattan's business districts
# hold far more jobs than homes, so its starting density is raised slightly (applied by
# map_preset_loader.apply_preset_workplace_density; first matching zone wins).
# High ground straight commuter-rail segments must go around (see
# map_preset_loader.get_preset_high_ground_checker): polygons of (lat, lon), approximate.
HIGH_GROUND_AREAS = [
    {'name': 'Palisades', 'polygon': [
        (40.745, -74.025), (40.800, -73.995), (40.860, -73.962), (40.930, -73.935),
        (41.000, -73.915), (41.060, -73.905), (41.060, -73.930), (41.000, -73.932),
        (40.930, -73.952), (40.860, -73.977), (40.800, -74.010), (40.745, -74.037)]},
    {'name': 'Staten Island hills', 'polygon': [
        (40.640, -74.085), (40.640, -74.070), (40.600, -74.090), (40.570, -74.125),
        (40.565, -74.145), (40.580, -74.145), (40.605, -74.112)]},
]

# Land with no houses (airfields, landfills, marshes, port and rail land): cells whose centre
# lies inside hold only a handful of people. Areas much smaller than a grid cell (about 1 km)
# are left out: their cell also stands for the streets around them (special_locations.apply_uninhabited_areas).
# Polygons of (lat, lon), approximate.
UNINHABITED_AREAS = [
    {'name': 'Newark Airport', 'kind': 'airport', 'polygon': [
        (40.708, -74.190), (40.708, -74.158), (40.668, -74.158), (40.668, -74.190)]},
    {'name': 'Port Newark and Elizabeth', 'kind': 'port', 'polygon': [
        (40.700, -74.155), (40.700, -74.130), (40.655, -74.135), (40.655, -74.165)]},
    {'name': 'Kearny Meadows and landfills', 'kind': 'landfill', 'polygon': [
        (40.775, -74.135), (40.775, -74.090), (40.735, -74.095), (40.735, -74.125)]},
    {'name': 'Hackensack Meadowlands (west)', 'kind': 'swamp', 'polygon': [
        (40.830, -74.105), (40.830, -74.080), (40.775, -74.080), (40.775, -74.110)]},
    {'name': 'Hackensack Meadowlands (north)', 'kind': 'swamp', 'polygon': [
        (40.835, -74.080), (40.835, -74.050), (40.805, -74.050), (40.805, -74.080)]},
    {'name': 'Teterboro Airport', 'kind': 'airport', 'polygon': [
        (40.862, -74.070), (40.862, -74.050), (40.840, -74.050), (40.840, -74.070)]},
    {'name': 'Liberty State Park and rail yards', 'kind': 'park', 'polygon': [
        (40.708, -74.064), (40.708, -74.048), (40.692, -74.050), (40.692, -74.066)]},
    {'name': 'Idlewild / JFK Airport', 'kind': 'airport', 'polygon': [
        (40.665, -73.830), (40.665, -73.745), (40.620, -73.745), (40.620, -73.830)]},
    {'name': 'LaGuardia Airport', 'kind': 'airport', 'polygon': [
        (40.786, -73.890), (40.786, -73.855), (40.765, -73.855), (40.765, -73.890)]},
    {'name': 'Jamaica Bay marshes', 'kind': 'swamp', 'polygon': [
        (40.635, -73.880), (40.635, -73.790), (40.597, -73.790), (40.597, -73.815),   # (not Arverne, on the shore)
        (40.590, -73.815), (40.590, -73.880)]},
    {'name': 'Floyd Bennett Field and Marine Park', 'kind': 'airport', 'polygon': [
        (40.600, -73.905), (40.600, -73.880), (40.580, -73.880), (40.580, -73.905)]},
    {'name': 'Fresh Kills landfill', 'kind': 'landfill', 'polygon': [
        (40.600, -74.215), (40.600, -74.170), (40.560, -74.170), (40.560, -74.215)]},
]

# Special locations (special_locations.py): places that draw riders on their own schedule,
# drawn on the map with their symbol. Population by year is interpolated; from 'opens' until
# 'closes'. Each of these people travels there and home every day; a stadium's only on its few
# event days a year.
SPECIAL_LOCATIONS = [
    {'name': 'Newark Airport', 'kind': 'airport', 'symbol': '\u2708', 'lat': 40.6895, 'lon': -74.1745,
     'radius_km': 1.6, 'opens': 1928, 'population': {1928: 300, 1950: 6000, 1980: 25000, 2020: 45000}},
    {'name': 'LaGuardia Airport', 'kind': 'airport', 'symbol': '\u2708', 'lat': 40.7769, 'lon': -73.8740,
     'radius_km': 1.2, 'opens': 1939, 'population': {1939: 2000, 1960: 15000, 2020: 30000}},
    # Opened in 1948 as Idlewild (New York International Airport); renamed for President Kennedy
    # on 24 December 1963.
    {'name': 'JFK Airport', 'names': {1948: 'Idlewild Airport', 1964: 'JFK Airport'},
     'kind': 'airport', 'symbol': '\u2708', 'lat': 40.6413, 'lon': -73.7781,
     'radius_km': 2.5, 'opens': 1948, 'population': {1948: 2000, 1970: 30000, 2020: 60000}},
    {'name': 'Teterboro Airport', 'kind': 'airport', 'symbol': '\u2708', 'lat': 40.8501, 'lon': -74.0608,
     'radius_km': 0.8, 'opens': 1919, 'population': {1919: 100, 1950: 1500, 2020: 3000}},
    {'name': 'World Trade Center', 'kind': 'office', 'symbol': '\u265c', 'lat': 40.7118, 'lon': -74.0131,
     'radius_km': 0.5, 'opens': 1973, 'closes': 2001, 'population': {1973: 20000, 1985: 50000}},
    {'name': 'One World Trade Center', 'kind': 'office', 'symbol': '\u265c', 'lat': 40.7127, 'lon': -74.0134,
     'radius_km': 0.5, 'opens': 2014, 'population': {2014: 15000, 2020: 30000}},
    {'name': 'Rockefeller Center', 'kind': 'office', 'symbol': '\u265c', 'lat': 40.7587, 'lon': -73.9787,
     'radius_km': 0.4, 'opens': 1933, 'population': {1933: 10000, 1960: 30000, 2020: 35000}},
    {'name': 'Port Newark-Elizabeth', 'kind': 'port', 'symbol': '\u2693', 'lat': 40.6840, 'lon': -74.1480,
     'radius_km': 1.5, 'opens': 1915, 'population': {1915: 500, 1962: 5000, 2020: 12000}},
    {'name': 'Brooklyn Navy Yard', 'kind': 'port', 'symbol': '\u2693', 'lat': 40.7003, 'lon': -73.9703,
     'radius_km': 0.6, 'opens': 1830, 'population': {1830: 500, 1944: 20000, 1966: 3000, 2020: 6000}},
    # The immigration station, emptier every year after the quota laws of the early 1920s; then deserted
    # until the museum opened.
    {'name': 'Ellis Island', 'kinds': {1892: 'immigration center', 1990: 'tourist destination'},
     'symbol': '\u2605', 'lat': 40.6995, 'lon': -74.0396, 'radius_km': 0.3,
     'opens': 1892, 'closes': 1952, 'reopens': 1990, 'abandoned': True,
     'population': {1892: 3000, 1907: 8000, 1922: 7000, 1952: 300, 1990: 4000, 2007: 5500, 2020: 5500}},
    {'name': 'Yankee Stadium', 'kind': 'stadium', 'symbol': '\u26be', 'lat': 40.8296, 'lon': -73.9262,
     'radius_km': 0.4, 'opens': 1923, 'population': {1923: 58000, 1976: 55000, 2009: 50000, 2020: 47000}},
    {'name': 'Meadowlands Sports Complex', 'kind': 'stadium', 'symbol': '\u26be', 'lat': 40.8135, 'lon': -74.0745,
     'radius_km': 0.8, 'opens': 1976, 'population': {1976: 78000, 2010: 82000}},
    {'name': 'Coney Island', 'kind': 'amusement', 'symbol': '\u2638', 'lat': 40.5755, 'lon': -73.9707,
     'radius_km': 0.6, 'opens': 1884, 'population': {1884: 2000, 1920: 8000, 1960: 5000, 2020: 4000}},
]

# Places that were never built, or not like this: only in games with counterfactual population.
HYPOTHETICAL_LOCATIONS = [
    {'name': 'Red Hook Ocean Terminal', 'kind': 'port', 'symbol': '\u2693', 'lat': 40.676, 'lon': -74.012, 'radius_km': 0.8,
     'hypothetical': True, 'opens': 1850, 'population': {1850: 500, 1900: 8000, 2020: 5000}},
    {'name': 'St. George Harbor Terminal', 'kind': 'port', 'symbol': '\u2693', 'lat': 40.645, 'lon': -74.075, 'radius_km': 0.6,
     'hypothetical': True, 'opens': 1870, 'population': {1870: 500, 1920: 6000, 2020: 4000}},
    {'name': 'Pelham Bay Pleasure Gardens', 'kind': 'amusement', 'symbol': '\u2638', 'lat': 40.867, 'lon': -73.808, 'radius_km': 0.6,
     'hypothetical': True, 'opens': 1890, 'population': {1890: 1500, 1925: 7000, 2020: 4000}},
    {'name': 'Downtown Brooklyn Exchange', 'kind': 'office', 'symbol': '\u265c', 'lat': 40.692, 'lon': -73.987, 'radius_km': 0.4,
     'hypothetical': True, 'opens': 1915, 'population': {1915: 6000, 1960: 20000, 2020: 25000}},
    {'name': 'Long Island City Towers', 'kind': 'office', 'symbol': '\u265c', 'lat': 40.747, 'lon': -73.944, 'radius_km': 0.4,
     'hypothetical': True, 'opens': 1930, 'population': {1930: 5000, 1970: 18000, 2020: 25000}},
    {'name': 'Fordham Trade Center', 'kind': 'office', 'symbol': '\u265c', 'lat': 40.861, 'lon': -73.892, 'radius_km': 0.4,
     'hypothetical': True, 'opens': 1935, 'population': {1935: 5000, 1970: 18000, 2020: 22000}},
    {'name': 'Jamaica Trade Center', 'kind': 'office', 'symbol': '\u265c', 'lat': 40.702, 'lon': -73.8, 'radius_km': 0.4,
     'hypothetical': True, 'opens': 1965, 'population': {1965: 8000, 1990: 20000, 2020: 25000}},
    {'name': 'Floyd Bennett International Airport', 'kind': 'airport', 'symbol': '\u2708', 'lat': 40.591, 'lon': -73.891, 'radius_km': 1.4,
     'hypothetical': True, 'opens': 1931, 'population': {1931: 1000, 1960: 12000, 2020: 30000}},
    {'name': 'Brooklyn Dome', 'kind': 'stadium', 'symbol': '\u26be', 'lat': 40.684, 'lon': -73.977, 'radius_km': 0.4,
     'hypothetical': True, 'opens': 1958, 'population': {1958: 45000, 2020: 45000}},
    {'name': 'West Side Stadium', 'kind': 'stadium', 'symbol': '\u26be', 'lat': 40.756, 'lon': -74.002, 'radius_km': 0.4,
     'hypothetical': True, 'opens': 2009, 'population': {2009: 60000, 2020: 60000}},
]

WORKPLACE_DENSITY_ZONES = [
    # Financial District / Battery
    {'name': 'Financial District', 'min_lat': 40.700, 'max_lat': 40.715,
     'min_lon': -74.020, 'max_lon': -73.995, 'multiplier': 1.09},
    # Lower Manhattan through Midtown (south of Central Park)
    {'name': 'Lower Manhattan and Midtown', 'min_lat': 40.715, 'max_lat': 40.765,
     'min_lon': -74.015, 'max_lon': -73.965, 'multiplier': 1.09},
    # Upper West and Upper East Side
    {'name': 'Upper Manhattan', 'min_lat': 40.765, 'max_lat': 40.800,
     'min_lon': -74.000, 'max_lon': -73.940, 'multiplier': 1.08},
    # Harlem, Washington Heights, Inwood
    {'name': 'Northern Manhattan', 'min_lat': 40.800, 'max_lat': 40.880,
     'min_lon': -73.965, 'max_lon': -73.925, 'multiplier': 1.08},
]


# Manhattan at the start (map_preset_loader.apply_preset_start_population_shares): its 1830
# census residents, on the land of the workplace zones above (Manhattan island).
MANHATTAN_AREAS = tuple({k: z[k] for k in ('min_lat', 'max_lat', 'min_lon', 'max_lon')}
                        for z in WORKPLACE_DENSITY_ZONES) + (
    # Lower East Side below Grand Street (Two Bridges, east Chinatown)
    {'min_lat': 40.705, 'max_lat': 40.715, 'min_lon': -73.995, 'max_lon': -73.975},
)
MANHATTAN_RESIDENTS_1830 = 202_589
BROOKLYN_AREAS = (
    {'min_lat': 40.57, 'max_lat': 40.68, 'min_lon': -74.04, 'max_lon': -73.86},   # south and east
    {'min_lat': 40.68, 'max_lat': 40.70, 'min_lon': -74.00, 'max_lon': -73.90},   # Brooklyn Heights to Bushwick
    {'min_lat': 40.70, 'max_lat': 40.735, 'min_lon': -73.965, 'max_lon': -73.90},  # Williamsburg, Greenpoint
)
QUEENS_AREAS = (
    {'min_lat': 40.735, 'max_lat': 40.765, 'min_lon': -73.958, 'max_lon': -73.70},  # Long Island City east
    {'min_lat': 40.765, 'max_lat': 40.80, 'min_lon': -73.935, 'max_lon': -73.70},   # Astoria to Bayside
    {'min_lat': 40.68, 'max_lat': 40.735, 'min_lon': -73.90, 'max_lon': -73.70},    # Ridgewood to Queens Village
    {'min_lat': 40.54, 'max_lat': 40.68, 'min_lon': -73.86, 'max_lon': -73.70},     # Jamaica, Rockaways
)
STATEN_ISLAND_AREAS = ({'min_lat': 40.49, 'max_lat': 40.652, 'min_lon': -74.26, 'max_lon': -74.05},)
BRONX_AREAS = ({'min_lat': 40.785, 'max_lat': 40.92, 'min_lon': -73.935, 'max_lon': -73.76},)

# The five boroughs in the 1830 US Census (present-day borders; 242,278 in all): each starts with
# exactly its census count (generate_nyc_census_population_weights.py, using
# map_preset_utils.weight_population_by_census_and_workplaces; the NY Metro map gives the rest of
# its 1830 census total to the rest of the region).
# Inside Manhattan, by latitude band (upper edge, share), approximately: residents from the 1830
# wards (the 1st-3rd below City Hall, the 4th-7th and 10th to Canal Street, the 8th, 9th, 11th,
# 13th and 14th to 14th Street, the 12th - all the island north of it, farms and villages - a few
# percent), and workplaces, crowded at the wharves, Wall and Pearl Streets and the shipyards.
MANHATTAN_1830_RESIDENT_BANDS = ((40.7125, 0.15), (40.720, 0.33), (40.737, 0.44), (40.760, 0.05),
                                 (40.820, 0.02), (90.0, 0.01))
MANHATTAN_1830_WORKPLACE_BANDS = ((40.7125, 0.50), (40.720, 0.28), (40.737, 0.17), (40.760, 0.03),
                                  (40.820, 0.015), (90.0, 0.005))
# A place's people stand for trips from homes (sources) and to workplaces (sinks): this part of
# Manhattan's census count is spread like its workplaces, the rest like its residents.
MANHATTAN_1830_WORKPLACE_WEIGHT = 0.3


def nyc_1830_census_areas() -> list:
    """The boroughs' 1830 census areas for map_preset_utils.weight_population_by_census_and_workplaces."""
    return [
        {'name': 'Manhattan', 'areas': MANHATTAN_AREAS, 'residents': MANHATTAN_RESIDENTS_1830,
         'resident_bands': MANHATTAN_1830_RESIDENT_BANDS, 'workplace_bands': MANHATTAN_1830_WORKPLACE_BANDS,
         'workplace_weight': MANHATTAN_1830_WORKPLACE_WEIGHT},
        {'name': 'Brooklyn', 'areas': BROOKLYN_AREAS, 'residents': 20_535},
        {'name': 'Queens', 'areas': QUEENS_AREAS, 'residents': 9_049},
        {'name': 'Staten Island', 'areas': STATEN_ISLAND_AREAS, 'residents': 7_082},
        {'name': 'The Bronx', 'areas': BRONX_AREAS, 'residents': 3_023},
    ]
def get_nyc_population_at_location(lat: float, lon: float, is_water: bool) -> int:
    """Get population at a specific location for 1830 NYC.
    
    Args:
        lat: Latitude
        lon: Longitude
        is_water: Whether the location is in water
        
    Returns:
        Population count (0 if water, otherwise based on historical density)
    """
    if is_water:
        return 0
    
    import random
    
    if 40.70 <= lat <= 40.88 and -74.02 <= lon <= -73.93:
        if lat < 40.75:
            return random.randint(800, 1500)
        elif lat < 40.80:
            return random.randint(400, 800)
        elif 40.80 <= lat <= 40.82:
            return random.randint(50, 150)
        else:
            return random.randint(20, 80)
    
    # Brooklyn Heights (growing area in 1830)
    elif 40.68 <= lat <= 40.72 and -74.02 <= lon <= -73.95:
        return random.randint(200, 500)
    
    # Other Brooklyn (sparse, but includes southern and western Brooklyn)
    # Southern Brooklyn (Coney Island area) - sparse in 1830, but had some population
    elif 40.57 <= lat <= 40.65 and -74.02 <= lon <= -73.90:
        return random.randint(20, 100)  # Southern Brooklyn had some population
    # Western Brooklyn (near Manhattan) - more population
    elif 40.65 <= lat <= 40.68 and -74.02 <= lon <= -73.95:
        return random.randint(50, 200)
    # Eastern Brooklyn - sparse
    elif 40.65 <= lat <= 40.68 and -73.95 <= lon <= -73.90:
        return random.randint(30, 150)
    
    # Queens (very sparse in 1830)
    elif -73.98 <= lon <= -73.85:
        return random.randint(10, 100)
    elif 40.80 <= lat <= 40.92 and -73.95 <= lon <= -73.75:
        if 40.80 <= lat <= 40.85:
            return random.randint(30, 100) 
        elif 40.85 <= lat <= 40.88:
            return random.randint(10, 60) 
        else:
            return random.randint(5, 40)  
    elif lat <= 40.65 and lon <= -74.00:
        return random.randint(5, 50)
    
    # Roosevelt Island (Welfare Island in 1830) - had some population but sparse
    # Roosevelt Island is approximately 40.75-40.77 lat, -73.95 to -73.94 lon
    elif 40.75 <= lat <= 40.77 and -73.95 <= lon <= -73.94:
        return random.randint(20, 80)  # Sparse population in 1830

    # Governors Island — military garrison and sparse civilian settlement in 1830
    elif is_in_governors_island(lat, lon):
        return random.randint(50, 200)
    
    # Staten Island (Richmond County) - sparse population in 1830, mostly rural
    # Staten Island is approximately 40.49-40.65 lat, -74.30 to -74.02 lon
    elif 40.49 <= lat <= 40.65 and -74.30 <= lon <= -74.02:
        if 40.55 <= lat <= 40.62 and -74.20 <= lon <= -74.10:
            return random.randint(50, 150)  # More populated central area
        else:
            return random.randint(10, 80)  # Sparse rural areas
    
    # Long Island area (Brooklyn/Queens area between Long Island and New York relations)
    # This area includes parts of Brooklyn and Queens that were developing in 1830
    # Brooklyn Heights and nearby areas had more population
    elif 40.65 <= lat <= 40.75 and -74.00 <= lon <= -73.85:
        if 40.68 <= lat <= 40.72 and -74.00 <= lon <= -73.95:
            return random.randint(150, 400)  # Brooklyn Heights area
        elif 40.65 <= lat <= 40.68 and -74.00 <= lon <= -73.90:
            return random.randint(30, 150)  # Southern Brooklyn
        else:
            return random.randint(10, 100)  # Other Brooklyn/Queens areas
    
    # Default for other areas
    else:
        return random.randint(10, 150)


def get_nyc_bounds() -> dict:
    """Get NYC bounds dictionary. All NYC-specific bounds logic should use this function."""
    return _get_active_nyc_bounds().copy()


# Neighbourhood centres (name, lat, lon) used to name stations and lines. Centres are
# approximate; a point belongs to the nearest centre within geo_naming.NEIGHBORHOOD_MAX_KM.
# The size of the largest centre with counterfactual population: Manhattan's (US Census) while it grew;
# from then on the centre keeps its share of the map's people.
LARGEST_CENTER_PEOPLE = {
    1830: 202_589, 1840: 312_710, 1850: 515_547, 1860: 813_669, 1870: 942_292,
    1880: 1_164_673, 1890: 1_441_216, 1900: 1_850_093, 1910: 2_331_542,
}
# Places a town may grow around with counterfactual population (counterfactual_population.py).
POPULATION_CENTERS = (
    ("Financial District", 40.7075, -74.0090), ("Midtown", 40.7549, -73.9840), ("Harlem", 40.8116, -73.9465),
    ("Downtown Brooklyn", 40.6930, -73.9860), ("Williamsburg", 40.7081, -73.9571), ("Flatbush", 40.6409, -73.9624),
    ("Bay Ridge", 40.6340, -74.0280), ("East New York", 40.6590, -73.8759), ("Long Island City", 40.7447, -73.9485),
    ("Astoria", 40.7644, -73.9235), ("Flushing", 40.7654, -73.8318), ("Jamaica", 40.7027, -73.7890),
    ("Mott Haven", 40.8091, -73.9229), ("Fordham", 40.8615, -73.8905), ("St. George", 40.6437, -74.0736),
)

PLACE_NAMES = (
    # Manhattan
    ("Battery", 40.7033, -74.0170), ("Financial District", 40.7075, -74.0090),
    ("Tribeca", 40.7163, -74.0086), ("Chinatown", 40.7158, -73.9970),
    ("Lower East Side", 40.7150, -73.9843), ("SoHo", 40.7233, -74.0030),
    ("Greenwich Village", 40.7336, -74.0027), ("East Village", 40.7265, -73.9815),
    ("Chelsea", 40.7465, -74.0014), ("Gramercy", 40.7368, -73.9845),
    ("Murray Hill", 40.7479, -73.9757), ("Midtown", 40.7549, -73.9840),
    ("Hell's Kitchen", 40.7638, -73.9918), ("Turtle Bay", 40.7540, -73.9680),
    ("Upper West Side", 40.7870, -73.9754), ("Upper East Side", 40.7736, -73.9566),
    ("Yorkville", 40.7762, -73.9492), ("Central Park", 40.7812, -73.9665),
    ("Morningside Heights", 40.8100, -73.9625), ("Harlem", 40.8116, -73.9465),
    ("East Harlem", 40.7957, -73.9389), ("Hamilton Heights", 40.8252, -73.9499),
    ("Washington Heights", 40.8417, -73.9394), ("Inwood", 40.8677, -73.9212),
    ("Roosevelt Island", 40.7620, -73.9500), ("Governors Island", 40.6895, -74.0168),
    ("Battery Park City", 40.7110, -74.0169), ("Civic Center", 40.7137, -74.0024), ("Seaport", 40.7072, -74.0027),
    ("Two Bridges", 40.7113, -73.9922), ("Little Italy", 40.7193, -73.9982), ("NoHo", 40.7259, -73.9940),
    ("West Village", 40.7342, -74.0056), ("Alphabet City", 40.7251, -73.9796), ("Union Square", 40.7361, -73.9902),
    ("Flatiron District", 40.7411, -73.9897), ("Meatpacking District", 40.7408, -74.0081),
    ("Garment District", 40.7537, -73.9905), ("Kips Bay", 40.7395, -73.9771), ("Rose Hill", 40.7433, -73.9842),
    ("Tudor City", 40.7486, -73.9714), ("Hudson Yards", 40.7559, -74.0005), ("Lincoln Square", 40.7723, -73.9844),
    ("Lenox Hill", 40.7664, -73.9590), ("Carnegie Hill", 40.7842, -73.9543), ("Manhattan Valley", 40.7998, -73.9678),
    ("Manhattanville", 40.8158, -73.9516), ("Sugar Hill", 40.8275, -73.9436), ("Fort George", 40.8599, -73.9282),
    ("Hudson Heights", 40.8070, -74.0038), ("Marble Hill", 40.8763, -73.9104), ("Hudson Square", 40.7268, -74.0080),
    # Bronx
    ("Mott Haven", 40.8091, -73.9229), ("Melrose", 40.8245, -73.9104),
    ("Hunts Point", 40.8094, -73.8803), ("Morrisania", 40.8293, -73.9065),
    ("Highbridge", 40.8370, -73.9260), ("Tremont", 40.8477, -73.8985),
    ("Fordham", 40.8615, -73.8905), ("Belmont", 40.8550, -73.8870),
    ("Kingsbridge", 40.8788, -73.9051), ("Riverdale", 40.9005, -73.9060),
    ("Norwood", 40.8770, -73.8790), ("Woodlawn", 40.8976, -73.8669),
    ("Williamsbridge", 40.8780, -73.8570), ("Wakefield", 40.8980, -73.8520),
    ("Morris Park", 40.8540, -73.8600), ("Parkchester", 40.8383, -73.8566),
    ("Soundview", 40.8250, -73.8680), ("Castle Hill", 40.8190, -73.8480),
    ("Throgs Neck", 40.8226, -73.8195), ("Pelham Bay", 40.8500, -73.8330),
    ("Co-op City", 40.8740, -73.8290), ("City Island", 40.8468, -73.7868),
    ("Eastchester", 40.8870, -73.8280), ("West Farms", 40.8400, -73.8780),
    ("Port Morris", 40.8015, -73.9096), ("Morris Heights", 40.8498, -73.9199),
    ("University Heights", 40.8601, -73.9093), ("Bedford Park", 40.8701, -73.8857),
    ("Kingsbridge Heights", 40.8726, -73.9027), ("Spuyten Duyvil", 40.8812, -73.9173),
    ("Fieldston", 40.8944, -73.9033), ("East Tremont", 40.8454, -73.8910), ("Van Nest", 40.8484, -73.8637),
    ("Bronxdale", 40.8507, -73.8665), ("Unionport", 40.8273, -73.8501), ("Clason Point", 40.8147, -73.8600),
    ("Schuylerville", 40.8289, -73.8272), ("Country Club", 40.8392, -73.8197), ("Silver Beach", 40.8117, -73.8064),
    ("Locust Point", 40.8159, -73.8021), ("Edgewater Park", 40.8230, -73.8100),
    # Brooklyn
    ("Brooklyn Heights", 40.6960, -73.9940), ("Downtown Brooklyn", 40.6930, -73.9860),
    ("DUMBO", 40.7033, -73.9881), ("Fort Greene", 40.6920, -73.9740),
    ("Williamsburg", 40.7081, -73.9571), ("Greenpoint", 40.7300, -73.9540),
    ("Bushwick", 40.6944, -73.9213), ("Bedford-Stuyvesant", 40.6872, -73.9418),
    ("Clinton Hill", 40.6890, -73.9660), ("Park Slope", 40.6710, -73.9814),
    ("Gowanus", 40.6733, -73.9903), ("Red Hook", 40.6734, -74.0083),
    ("Carroll Gardens", 40.6795, -73.9992), ("Prospect Heights", 40.6775, -73.9690),
    ("Crown Heights", 40.6694, -73.9422), ("Brownsville", 40.6630, -73.9100),
    ("East New York", 40.6590, -73.8759), ("Cypress Hills", 40.6830, -73.8760),
    ("Flatbush", 40.6409, -73.9624), ("East Flatbush", 40.6480, -73.9300),
    ("Canarsie", 40.6402, -73.9060), ("Flatlands", 40.6210, -73.9350),
    ("Midwood", 40.6204, -73.9600), ("Kensington", 40.6380, -73.9730),
    ("Borough Park", 40.6340, -73.9920), ("Sunset Park", 40.6450, -74.0120),
    ("Bay Ridge", 40.6340, -74.0280), ("Dyker Heights", 40.6190, -74.0100),
    ("Bensonhurst", 40.6030, -73.9950), ("Bath Beach", 40.6020, -74.0050),
    ("Gravesend", 40.5950, -73.9740), ("Sheepshead Bay", 40.5910, -73.9440),
    ("Marine Park", 40.6110, -73.9290), ("Mill Basin", 40.6100, -73.9100),
    ("Coney Island", 40.5755, -73.9707), ("Brighton Beach", 40.5780, -73.9597),
    ("Windsor Terrace", 40.6540, -73.9760), ("Prospect Park", 40.6602, -73.9690),
    ("Cobble Hill", 40.6875, -73.9973), ("Brooklyn Navy Yard", 40.6993, -73.9756), ("South Slope", 40.6604, -73.9944),
    ("Ocean Hill", 40.6757, -73.9124), ("New Lots", 40.6607, -73.8915), ("City Line", 40.6762, -73.8870),
    ("Bergen Beach", 40.6204, -73.9068), ("Gerritsen Beach", 40.5930, -73.9264),
    ("Manhattan Beach", 40.5779, -73.9441), ("Sea Gate", 40.5768, -74.0073), ("Fort Hamilton", 40.6187, -74.0332),
    ("New Utrecht", 40.6132, -73.9960), ("Parkville", 40.6314, -73.9718), ("Paerdegat", 40.6315, -73.9182),
    ("Broadway Junction", 40.6768, -73.9001),
    # Queens
    ("Long Island City", 40.7447, -73.9485), ("Astoria", 40.7644, -73.9235),
    ("Sunnyside", 40.7433, -73.9196), ("Woodside", 40.7454, -73.9030),
    ("Jackson Heights", 40.7557, -73.8831), ("Elmhurst", 40.7370, -73.8800),
    ("Corona", 40.7450, -73.8640), ("East Elmhurst", 40.7640, -73.8670),
    ("Maspeth", 40.7230, -73.9120), ("Ridgewood", 40.7044, -73.9018),
    ("Middle Village", 40.7170, -73.8810), ("Glendale", 40.7010, -73.8780),
    ("Rego Park", 40.7260, -73.8620), ("Forest Hills", 40.7180, -73.8448),
    ("Kew Gardens", 40.7090, -73.8300), ("Richmond Hill", 40.6990, -73.8310),
    ("Woodhaven", 40.6890, -73.8570), ("Ozone Park", 40.6800, -73.8440),
    ("Howard Beach", 40.6571, -73.8430), ("Jamaica", 40.7027, -73.7890),
    ("South Jamaica", 40.6800, -73.7900), ("St. Albans", 40.6910, -73.7640),
    ("Hollis", 40.7130, -73.7620), ("Queens Village", 40.7157, -73.7419),
    ("Springfield Gardens", 40.6620, -73.7630), ("Laurelton", 40.6740, -73.7460),
    ("Rosedale", 40.6590, -73.7380), ("Flushing", 40.7654, -73.8318),
    ("College Point", 40.7860, -73.8450), ("Whitestone", 40.7920, -73.8100),
    ("Bayside", 40.7630, -73.7710), ("Douglaston", 40.7680, -73.7470),
    ("Fresh Meadows", 40.7350, -73.7850), ("Bellerose", 40.7320, -73.7180),
    ("Glen Oaks", 40.7470, -73.7120), ("Far Rockaway", 40.6050, -73.7550),
    ("Rockaway Beach", 40.5860, -73.8160), ("Breezy Point", 40.5560, -73.9260),
    ("Broad Channel", 40.6060, -73.8190),
    ("Hunters Point", 40.7425, -73.9566), ("Ravenswood", 40.7610, -73.9380), ("Steinway", 40.7745, -73.9037),
    ("Blissville", 40.7347, -73.9378), ("Fresh Pond", 40.7070, -73.9035), ("South Ozone Park", 40.6701, -73.8190),
    ("Briarwood", 40.7121, -73.8124), ("Kew Gardens Hills", 40.7245, -73.8207),
    ("Jamaica Estates", 40.7215, -73.7842), ("Jamaica Hills", 40.7137, -73.7964), ("Hillside (Queens)", 40.7079, -73.7868),
    ("Utopia", 40.7273, -73.7865), ("Addisleigh Park", 40.6931, -73.7758), ("Rochdale Village", 40.6764, -73.7739),
    ("Cambria Heights", 40.6945, -73.7385), ("Bellaire", 40.7140, -73.7540), ("Oakland Gardens", 40.7540, -73.7660),
    ("Little Neck", 40.7620, -73.7382), ("Beechhurst", 40.7915, -73.8046), ("Malba", 40.7907, -73.8268),
    ("Willets Point", 40.7598, -73.8426), ("Linden Hill", 40.7740, -73.8230),
    ("Murray Hill (Queens)", 40.7600, -73.8131), ("Hamilton Beach", 40.6523, -73.8278),
    ("Rockaway Park", 40.5805, -73.8362), ("Arverne", 40.5934, -73.7895), ("Edgemere", 40.5964, -73.7679),
    ("Bayswater", 40.6103, -73.7672), ("Hammels", 40.5888, -73.8112), ("Queensboro Hill", 40.7452, -73.8257),
    ("Sunnyside Gardens", 40.7478, -73.9183),
    # Staten Island
    ("St. George", 40.6437, -74.0736), ("Stapleton", 40.6266, -74.0760),
    ("Port Richmond", 40.6340, -74.1340), ("West Brighton", 40.6320, -74.1100),
    ("Mariners Harbor", 40.6360, -74.1590), ("New Springville", 40.5930, -74.1640),
    ("Todt Hill", 40.6010, -74.1040), ("New Dorp", 40.5730, -74.1170),
    ("South Beach", 40.5850, -74.0750), ("Great Kills", 40.5540, -74.1510),
    ("Eltingville", 40.5450, -74.1650), ("Annadale", 40.5400, -74.1780),
    ("Rossville", 40.5560, -74.2130), ("Tottenville", 40.5110, -74.2430),
    ("Travis", 40.5890, -74.1900), ("Bulls Head", 40.6090, -74.1620),
    ("New Brighton", 40.6423, -74.0929), ("Tompkinsville", 40.6365, -74.0854), ("Clifton (Staten Island)", 40.6201, -74.0771),
    ("Rosebank", 40.6140, -74.0663), ("Fort Wadsworth", 40.6090, -74.0626), ("Arrochar", 40.5984, -74.0726),
    ("Grasmere", 40.6043, -74.0871), ("Concord", 40.6082, -74.0843), ("Fox Hills", 40.6151, -74.0846),
    ("Grymes Hill", 40.6187, -74.0935), ("Emerson Hill", 40.6087, -74.0960), ("Dongan Hills", 40.5884, -74.0963),
    ("Grant City", 40.5820, -74.1049), ("Midland Beach", 40.5732, -74.0946), ("Oakwood", 40.5639, -74.1163),
    ("Bay Terrace", 40.5553, -74.1342), ("Richmondtown", 40.5740, -74.1304), ("Greenridge", 40.5612, -74.1699),
    ("Huguenot", 40.5373, -74.1946), ("Princes Bay", 40.5290, -74.1976), ("Pleasant Plains", 40.5240, -74.2157),
    ("Richmond Valley", 40.5201, -74.2293), ("Charleston", 40.5368, -74.2374), ("Woodrow", 40.5434, -74.1976),
    ("Bloomfield (Staten Island)", 40.6126, -74.1780), ("Chelsea (Staten Island)", 40.6007, -74.1949),
    ("Graniteville", 40.6251, -74.1487), ("Elm Park", 40.6315, -74.1488), ("Arlington", 40.6323, -74.1651),
    ("Westerleigh", 40.6212, -74.1318), ("Castleton Corners", 40.6132, -74.1224), ("Willowbrook", 40.6032, -74.1385),
    ("Heartland Village", 40.5883, -74.1578), ("Sunnyside (Staten Island)", 40.6162, -74.1038),
)

# The boroughs' names on the map (name, lat, lon).
BOROUGH_LABELS = (
    ("Manhattan", 40.7831, -73.9690), ("Brooklyn", 40.6500, -73.9500), ("Queens", 40.7180, -73.8200),
    ("The Bronx", 40.8480, -73.8820), ("Staten Island", 40.5800, -74.1500),
)

# Boroughs (name, min_lat, max_lat, min_lon, max_lon), used when no neighbourhood is near.
AREA_BOXES = (
    ("Staten Island", 40.49, 40.65, -74.27, -74.04),
    ("Manhattan", 40.70, 40.88, -74.02, -73.93),
    ("Bronx", 40.80, 40.92, -73.93, -73.76),
    ("Brooklyn", 40.57, 40.70, -74.04, -73.86),
    ("Queens", 40.54, 40.80, -73.96, -73.70),
)


NYC_HISTORICAL_ROADS = {
    # Major NYC streets and their construction/removal years
    # Format: road_name: {'year': construction_year, 'removed_year': removal_year (optional), 'bounds': {...}}
    # If 'removed_year' is specified, the road is not available after that year
    # Broadway (Manhattan) - one of the oldest streets, existed before 1830, never removed
    'Broadway_Manhattan': {
        'year': 1600,  # Pre-colonial, existed before game start
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.70,
            'max_lat': 40.78,
            'min_lon': -74.02,
            'max_lon': -73.98
        }
    },
    # Wall Street - existed before 1830, never removed
    'Wall_Street': {
        'year': 1650,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.70,
            'max_lat': 40.71,
            'min_lon': -74.02,
            'max_lon': -74.00
        }
    },
    # Fifth Avenue - constructed 1824, never removed
    'Fifth_Avenue': {
        'year': 1824,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.70,
            'max_lat': 40.78,
            'min_lon': -74.00,
            'max_lon': -73.97
        }
    },
    # Lexington Avenue - constructed 1832, never removed
    'Lexington_Avenue': {
        'year': 1832,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.72,
            'max_lat': 40.78,
            'min_lon': -73.98,
            'max_lon': -73.96
        }
    },
    # Park Avenue - constructed 1850s, never removed
    'Park_Avenue': {
        'year': 1850,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.72,
            'max_lat': 40.78,
            'min_lon': -73.99,
            'max_lon': -73.97
        }
    },
    # Madison Avenue - constructed 1840s, never removed
    'Madison_Avenue': {
        'year': 1840,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.72,
            'max_lat': 40.78,
            'min_lon': -73.99,
            'max_lon': -73.97
        }
    },
    # Brooklyn Bridge approach roads - 1883, never removed
    'Brooklyn_Bridge_Approach': {
        'year': 1883,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.70,
            'max_lat': 40.72,
            'min_lon': -74.00,
            'max_lon': -73.98
        }
    },
    # Queens Boulevard - constructed 1900s, never removed
    'Queens_Boulevard': {
        'year': 1900,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.72,
            'max_lat': 40.75,
            'min_lon': -73.90,
            'max_lon': -73.85
        }
    },
    # Grand Concourse (Bronx) - constructed 1909, never removed
    'Grand_Concourse': {
        'year': 1909,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.82,
            'max_lat': 40.88,
            'min_lon': -73.92,
            'max_lon': -73.88
        }
    },
    # FDR Drive - constructed 1930s, never removed
    'FDR_Drive': {
        'year': 1934,
        'removed_year': None,  # Never removed
        'bounds': {
            'min_lat': 40.70,
            'max_lat': 40.78,
            'min_lon': -73.98,
            'max_lon': -73.95
        }
    },
    # West Side Highway - constructed 1930, removed 1973 (replaced by West Side Highway replacement)
    'West_Side_Highway': {
        'year': 1930,
        'removed_year': 1973,  # Removed in 1973 (collapsed, replaced)
        'bounds': {
            'min_lat': 40.70,
            'max_lat': 40.78,
            'min_lon': -74.02,
            'max_lon': -74.00
        }
    }
}

NYC_HISTORICAL_BRIDGES = {
    # Major NYC bridges and their construction years (see LAND_CROSSINGS for the ones riders use)
    # Brooklyn Bridge: 1883
    # Manhattan Bridge: 1909
    # Williamsburg Bridge: 1903
    # Queensboro Bridge: 1909
}

# Bridges and tunnels people can walk or drive across between landmasses, with the year each
# opened: (name, year, (lat, lon) on one shore, (lat, lon) on the other). Until a crossing opens,
# trips between the shores it joins need a ferry or a railway (land_regions). Rail-only crossings
# (Hell Gate, the Hudson tubes) are not listed: riders can only cross on such a line.
LAND_CROSSINGS = (
    # Harlem River and Spuyten Duyvil: Manhattan to the mainland
    ("King's Bridge", 1693, (40.8745, -73.9110), (40.8790, -73.9060)),
    ("Harlem Bridge", 1797, (40.8060, -73.9335), (40.8105, -73.9280)),
    ("Macombs Dam Bridge", 1815, (40.8270, -73.9360), (40.8300, -73.9300)),
    # New Jersey rivers
    ("Hackensack River Bridge", 1795, (40.7380, -74.0780), (40.7450, -74.1050)),
    ("Passaic River Bridge", 1795, (40.7485, -74.1680), (40.7500, -74.1560)),
    ("Raritan River Bridge", 1795, (40.4930, -74.4420), (40.4990, -74.4330)),
    # East River
    ("Brooklyn Bridge", 1883, (40.7120, -74.0035), (40.7010, -73.9905)),
    ("Williamsburg Bridge", 1903, (40.7165, -73.9810), (40.7110, -73.9560)),
    ("Manhattan Bridge", 1909, (40.7145, -73.9940), (40.6990, -73.9870)),
    ("Queensboro Bridge", 1909, (40.7610, -73.9650), (40.7505, -73.9400)),
    ("Triborough Bridge (Manhattan)", 1936, (40.7990, -73.9340), (40.7955, -73.9240)),
    ("Triborough Bridge (Queens)", 1936, (40.7900, -73.9230), (40.7760, -73.9220)),
    ("Triborough Bridge (Bronx)", 1936, (40.8000, -73.9180), (40.8090, -73.9160)),
    ("Bronx-Whitestone Bridge", 1939, (40.8090, -73.8340), (40.7880, -73.8200)),
    ("Queens-Midtown Tunnel", 1940, (40.7460, -73.9740), (40.7430, -73.9480)),
    ("Brooklyn-Battery Tunnel", 1950, (40.7030, -74.0150), (40.6760, -74.0110)),
    ("Throgs Neck Bridge", 1961, (40.8190, -73.7980), (40.7880, -73.7900)),
    # Hudson River
    ("Bear Mountain Bridge", 1924, (41.3185, -73.9890), (41.3225, -73.9780)),
    ("Holland Tunnel", 1927, (40.7260, -74.0100), (40.7280, -74.0400)),
    ("Mid-Hudson Bridge", 1930, (41.7020, -73.9560), (41.7060, -73.9380)),
    ("George Washington Bridge", 1931, (40.8510, -73.9510), (40.8540, -73.9720)),
    ("Lincoln Tunnel", 1937, (40.7580, -73.9980), (40.7660, -74.0260)),
    ("Tappan Zee Bridge", 1955, (41.0720, -73.9260), (41.0710, -73.8760)),
    ("Newburgh-Beacon Bridge", 1963, (41.5180, -74.0020), (41.5190, -73.9790)),
    # Staten Island
    ("Goethals Bridge", 1928, (40.6320, -74.1780), (40.6390, -74.2070)),
    ("Outerbridge Crossing", 1928, (40.5270, -74.2380), (40.5250, -74.2650)),
    ("Bayonne Bridge", 1931, (40.6370, -74.1430), (40.6520, -74.1350)),
    ("Verrazzano-Narrows Bridge", 1964, (40.6010, -74.0600), (40.6160, -74.0290)),
    # Jamaica Bay
    ("Cross Bay Bridge", 1925, (40.6600, -73.8300), (40.5880, -73.8180)),
    ("Marine Parkway Bridge", 1937, (40.5800, -73.8850), (40.5640, -73.8800)),
)


def land_crossings_at_year(year: int, latlon_to_grid) -> list:
    """LAND_CROSSINGS open in ``year`` as grid polylines (``latlon_to_grid(lat, lon)`` -> (x, y))."""
    out = []
    for _name, opened, a, b in LAND_CROSSINGS:
        if int(opened) <= int(year):
            out.append([tuple(latlon_to_grid(*a)), tuple(latlon_to_grid(*b))])
    return out

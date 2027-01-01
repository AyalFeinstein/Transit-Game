"""New York Metropolitan Zone map, with the streets of each game year (for games saved on it: new games
get map_presets_ny_metro_region, whose edges are farther out still).

map_presets_ny_metro_large with more cells on every side (EXTRA_CELLS): from Princeton and the
Delaware's hills to Charlestown, Rhode Island, and from Long Branch to Winsted, so that every town a
large city may grow around has open country about it. Its rules are that file's, loaded a second time with these
edges; the smaller maps stay as they are for games saved on them, whose places are counted in their cells.
Both street files are made by "generate_nyc_historic_streets.py ny_metro_wide".
"""
import importlib.util
import os

MAP_NAME = "New York Metropolitan Zone"
MAP_ID = "ny_metro_wide"
NEW_GAME_DEFAULT = False
REPLACED_BY = "ny_metro_region"

HISTORIC_STREETS_FILE = 'ny_metro_wide_streets.js'      # drawn, in static/
ROAD_DATA_FILE = 'ny_metro_wide_roads.npz'              # the same dated streets, for the rules and the AI
POPULATION_AREAS_FILE = 'ny_metro_wide_town_populations.json'
EXTRA_CELLS = (15, 16, 16, 10)                           # west, south, east, north (of map_presets_ny_metro)

# The people of all its towns (POPULATION_AREAS_FILE): US Census counts; from 2030 NYMTC's 2055 forecast.
POPULATION_BY_YEAR = {
    1830: 922_200, 1840: 1_146_100, 1850: 1_607_000, 1860: 2_345_000, 1870: 2_944_000, 1880: 3_666_000,
    1890: 4_669_000, 1900: 6_201_000, 1910: 8_431_000, 1920: 10_131_000, 1930: 12_755_000, 1940: 13_706_000,
    1950: 15_321_000, 1960: 17_817_000, 1970: 19_884_000, 1980: 19_100_000, 1990: 19_662_000, 2000: 21_182_000,
    2010: 21_860_000, 2020: 23_099_000, 2030: 23_406_000, 2040: 24_628_000, 2050: 25_361_000,
}

# Towns and villages on the added edges (OpenStreetMap): (name, lat, lon, max_km).
_EDGE_PLACE_NAMES = tuple((name, lat, lon, 5.0) for name, lat, lon in (
    ("Princeton", 40.3497, -74.6597), ("Franklin NJ", 40.4785, -74.5392), ("Old Bridge NJ", 40.4141, -74.3042),
    ("Monroe NJ", 40.3358, -74.4334), ("South Brunswick", 40.3819, -74.5318), ("Bridgewater NJ", 40.5931, -74.6050),
    ("Marlboro NJ", 40.3154, -74.2463), ("Hillsborough", 40.5052, -74.6733), ("Long Branch", 40.3043, -73.9924),
    ("Windsor", 41.8526, -72.6437), ("South Windsor CT", 41.8352, -72.5563), ("Simsbury", 41.8759, -72.8012),
    ("Montgomery NJ", 40.4564, -74.6595), ("Roxbury NJ", 40.8748, -74.6565), ("Plainsboro", 40.3334, -74.6004),
    ("Sparta", 41.0402, -74.6310), ("Dover", 40.8840, -74.5621), ("Aberdeen", 40.4071, -74.2216),
    ("Holmdel", 40.3451, -74.1840), ("Hopatcong", 40.9332, -74.6601), ("Tolland", 41.8700, -72.3677),
    ("Somerville", 40.5743, -74.6099), ("Red Bank", 40.3471, -74.0643), ("Wantage", 41.2377, -74.6148),
    ("Manville", 40.5410, -74.5875), ("Long Hill NJ", 40.6847, -74.5042), ("Bedminster", 40.6811, -74.6443),
    ("Hopkinton", 41.4594, -71.7803), ("Bernardsville", 40.7187, -74.5692), ("Raritan", 40.5671, -74.6347),
    ("Willington", 41.8758, -72.2643), ("Mendham", 40.7759, -74.6010), ("Foster", 41.8538, -71.7584),
    ("Cranbury", 40.3134, -74.5202), ("Sharon", 41.8793, -73.4768), ("Succasunna", 40.8684, -74.6404),
    ("Spotswood", 40.3918, -74.3985), ("Rumson", 40.3721, -73.9990), ("Mount Hope", 41.4445, -74.5218),
    ("Jamesburg", 40.3526, -74.4402), ("Wharton", 40.8932, -74.5818), ("Fair Haven NJ", 40.3607, -74.0382),
    ("Oceanport", 40.3182, -74.0151), ("Mount Arlington", 40.9259, -74.6349), ("Marbletown", 41.8837, -74.1132),
    ("Lyons", 40.6854, -74.5471), ("Highlands", 40.4037, -73.9915), ("Greenville NY", 41.3606, -74.6166),
    ("South Bound Brook", 40.5534, -74.5315), ("Pomfret", 41.8976, -71.9626), ("Ashford", 41.8732, -72.1215),
    ("Shrewsbury", 40.3296, -74.0615), ("Mine Hill", 40.8798, -74.5994), ("Monmouth Beach", 40.3304, -73.9815),
    ("Hamburg", 41.1534, -74.5763), ("Neversink", 41.8473, -74.6190), ("Ogdensburg", 41.0818, -74.5924),
    ("Helmetta", 40.3768, -74.4246), ("Rock Hill", 41.6259, -74.5977), ("South Fallsburg", 41.7039, -74.6326),
    ("Sussex", 41.2098, -74.6077), ("Liberty Corner", 40.6648, -74.5774), ("Sea Bright", 40.3615, -73.9742),
    ("Brookside", 40.7943, -74.5682), ("Cornwall CT", 41.8437, -73.3293), ("Victory Gardens", 40.8759, -74.5424),
    ("New Hartford", 41.8788, -72.9796), ("Stone Ridge", 41.8502, -74.1415), ("Loch Sheldrake", 41.7701, -74.6571),
    ("Otisville", 41.4735, -74.5381), ("Port Morris NJ", 40.9051, -74.6849), ("Woodridge", 41.7100, -74.5734),
    ("Staatsburg", 41.8495, -73.9300), ("Rocky Hill NJ", 40.4005, -74.6378), ("Unionville NY", 41.3019, -74.5618),
    ("Millstone", 40.4993, -74.5888), ("Grahamsville", 41.8478, -74.5482), ("Ironia", 40.8228, -74.6258),
    ("Burrville", 41.8670, -73.0850), ("Bakersville", 41.8314, -73.0307), ("Dayville", 41.8465, -71.8876),
    ("Mount Freedom", 40.8263, -74.5736), ("Warrenville", 41.8634, -72.1625), ("Rockville", 41.5198, -71.7612),
    ("Oneco", 41.6937, -71.8093), ("South Willington", 41.8554, -72.3006), ("Clinton Corners", 41.8300, -73.7622),
    ("Rosendale", 41.8443, -74.0817), ("Weekapaug", 41.3309, -71.7551), ("Westbrookville", 41.4986, -74.5588),
    ("Mount Horeb", 40.6184, -74.5622), ("Rogers", 41.8404, -71.9062), ("West Willington", 41.8809, -72.3038),
    ("West Simsbury", 41.8722, -72.8551), ("Milton NJ", 41.0215, -74.5357), ("McAfee", 41.1789, -74.5397),
    ("Johnson", 41.3663, -74.5065), ("Shongum", 40.8444, -74.5331), ("Finderne", 40.5634, -74.5786),
    ("Huguenot NY", 41.4176, -74.6309), ("Abington", 41.8606, -72.0068), ("East Windsor Hill", 41.8604, -72.6031),
    ("Greene", 41.6912, -71.7459), ("Ballouville", 41.8729, -71.8616), ("North Foster", 41.8315, -71.7506),
    ("Kenvil", 40.8797, -74.6183), ("Bradford", 41.3993, -71.7475), ("Hasbrouck", 41.7913, -74.6144),
    ("Fallsburg", 41.7320, -74.6013), ("West Cornwall", 41.8715, -73.3618), ("Stanfordville", 41.8676, -73.7134),
    ("Weatogue", 41.8378, -72.8190), ("Mill Brook", 40.8644, -74.5578), ("Saint Remy", 41.8833, -74.0212),
    ("Attawaugan", 41.8660, -71.8816), ("Bloomington", 41.8789, -74.0443), ("Ashaway", 41.4235, -71.7855),
    ("Union Hill", 40.8677, -74.5227), ("Heathcote", 40.3887, -74.5757), ("Mountain Dale", 41.6895, -74.5313),
    ("Hurleyville", 41.7419, -74.6754), ("Rifton", 41.8376, -74.0374), ("Kiamesha Lake", 41.6831, -74.6607),
    ("Bridgeville", 41.6310, -74.6276), ("Birchwood", 41.8976, -72.7206), ("Tyler Lake Heights", 41.8379, -73.2704),
    ("Union Valley", 40.3037, -74.4560), ("Morganville", 40.3765, -74.2443), ("Mitcheltown", 41.8584, -73.4604),
    ("Thompsonville", 41.6681, -74.6252), ("Springdale", 40.6070, -74.5088), ("Phoenixville", 41.8770, -72.0859),
    ("Palentown", 41.8790, -74.3215), ("Aden", 41.8606, -74.6732), ("Sussex Mills", 41.0515, -74.6804),
    ("Black Horse", 40.4182, -74.5021), ("Princeton Junction", 40.3173, -74.6199), ("Phalanx", 40.3176, -74.1379),
    ("Sixmile Run", 40.4576, -74.5115), ("Prospect Point", 40.9632, -74.6271), ("North Centerville", 40.4251, -74.1607),
    ("Rockingham", 40.3840, -74.6192), ("Everett", 40.3543, -74.1462), ("Quarryville", 41.8649, -72.4208),
    ("Holland", 40.3909, -74.1451), ("Pellettown", 41.1615, -74.6746), ("Schultzville", 41.8776, -73.8040),
    ("Fresh Ponds", 40.4054, -74.4657), ("Upper Mohawk", 41.0312, -74.6632), ("Leedsville", 41.8554, -73.5137),
    ("Woodbourne", 41.2045, -74.6429), ("Canton Center", 41.8565, -72.9151), ("Spring Valley NJ", 40.3709, -74.2776),
    ("Newfield", 41.8579, -73.1293), ("Oak Hill", 40.3818, -74.0746), ("The Vly", 41.8865, -74.2043),
    ("Mine Brook", 40.6932, -74.6071), ("North Bloomfield", 41.8863, -72.7463), ("Prospect Plains", 40.3240, -74.4710),
    ("Bruceville", 41.8315, -74.1215), ("Hillsdale", 40.3393, -74.2251), ("Mount Salem", 41.3145, -74.6160),
    ("Pleasant Valley NJ", 40.3668, -74.2129), ("Market", 41.8829, -73.7407), ("Tabasco", 41.8476, -74.3007),
    ("Washington Valley", 40.8057, -74.5271), ("Kelly Corner", 41.8784, -73.2065), ("Cuddebackville", 41.4673, -74.5938),
    ("Pleasant Plains NY", 41.8479, -73.8662), ("Tracy", 40.3029, -74.3835), ("Logansville", 40.7259, -74.5218),
    ("Redshaw Corner", 40.3568, -74.3549), ("Clarks Mills", 40.3171, -74.3501), ("Pluckemin", 40.6457, -74.6390),
    ("Weldon", 40.9915, -74.5875), ("Tristates", 41.3606, -74.6818), ("North Branch Depot", 40.5898, -74.6813),
    ("Town Brook", 40.3923, -74.0996), ("Union Center", 41.8512, -73.9971), ("Van Syckles", 41.2709, -74.5779),
    ("Mount Prosper", 41.5909, -74.5354), ("Hamilton", 40.5062, -74.6202), ("Krumville", 41.8848, -74.2424),
    ("Brunswick Gardens", 40.3907, -74.3363), ("Woodruffs Gap", 41.0715, -74.6552), ("Princeton Meadows", 40.3318, -74.5638),
    ("Waterloo Mills", 41.3226, -74.5771), ("North Cornwall", 41.8709, -73.3146), ("Greater Cross Roads", 40.6690, -74.6799),
    ("Plumbsock", 41.2187, -74.6707), ("Lower Longwood", 40.9648, -74.5646), ("Libertyville", 41.2398, -74.6543),
    ("Canton Valley", 41.8343, -72.8918), ("Case Corner", 41.8359, -72.7704), ("Matchaponix", 40.3384, -74.3790),
    ("Kripplebush", 41.8404, -74.1940), ("Windsorville", 41.8907, -72.5357), ("Gordons Corner", 40.3179, -74.3054),
    ("Guymard", 41.4290, -74.5988), ("Bushville", 41.3726, -74.5699), ("Sunset Hill Garden", 40.4368, -74.5871),
    ("Hayden", 41.8893, -72.6289), ("Gravel Hill", 40.2998, -74.4193), ("Independence Corner", 41.2103, -74.5509),
    ("Dairyland", 41.7470, -74.5374), ("Yagerville", 41.8454, -74.4129), ("Vanderburg", 40.3143, -74.1890),
    ("Gladstone", 40.7226, -74.6654), ("Melody Lake", 41.5948, -74.6652), ("Haven", 41.5409, -74.5240),
    ("Hopewell", 41.0493, -74.5496), ("Papakating", 41.1940, -74.5885), ("Clarks Falls", 41.4562, -71.8142),
    ("Big Springs", 41.1279, -74.6218), ("Hilltown", 40.9212, -74.5507), ("Glen Wild", 41.6540, -74.5868),
    ("Mahola", 41.0357, -74.5924), ("East Killingly", 41.8493, -71.8187), ("Wurtemburg", 41.8959, -73.8671),
    ("Atwood", 41.8929, -74.1599), ("Sand Hills", 40.4062, -74.5468), ("Berkshire Valley", 40.9301, -74.5907),
    ("Clinton Hollow", 41.8451, -73.8160), ("Culvertown", 41.5576, -74.5568), ("Stockholm", 41.0899, -74.5201),
    ("Ellsworth", 41.8301, -73.4271), ("Sundown", 41.8879, -74.4602), ("Westtown", 41.3368, -74.5399),
    ("Lefever Falls", 41.8573, -74.0579), ("Colesville", 41.2751, -74.6499), ("Carey", 40.8557, -74.6785),
    ("Curry", 41.8584, -74.5813), ("Logtown", 41.3434, -74.5985), ("Paradise", 41.4968, -74.6446),
    ("Franklin Park", 40.4390, -74.5352), ("Montrose", 40.3018, -74.2213), ("Tinton Falls", 40.3159, -74.0851),
    ("Port Mercer", 40.3043, -74.6849), ("McIntyre", 41.8898, -73.6982), ("Shore Road Estates", 40.3612, -74.3926),
    ("Woodstock", 40.9954, -74.5260), ("Windermere", 41.8779, -72.4843), ("Ellerslie", 41.8943, -73.9429),
    ("Bradley", 41.8240, -74.6763), ("Cranbury Station", 40.3021, -74.4918), ("Owens", 41.2637, -74.5279),
    ("Prospect Hill NY", 41.4587, -74.6385), ("Smithfield", 41.8856, -73.6001), ("Town Hill", 41.8532, -72.9990),
    ("Samsonville", 41.8876, -74.2940), ("Beaver Lake", 41.1076, -74.5535), ("Moerls Corner", 40.3607, -74.3174),
    ("Blackwells Mills", 40.4756, -74.5718), ("The Mount Bruderhof", 41.8433, -73.9604),
))

# Their larger villages of 1830 (each town's people are then brought to its census count).
_EDGE_CENTERS = [{'name': name, 'lat': lat, 'lon': lon, 'pop_1830': people, 'spread_km': 2.5}
                 for name, lat, lon, people in (
    ('Princeton', 40.349, -74.659, 1200), ('Somerville', 40.574, -74.610, 700), ('Middletown NJ', 40.397, -74.093, 600),
    ('Red Bank', 40.347, -74.064, 400), ('Dover', 40.884, -74.562, 600), ('Newton', 41.058, -74.753, 700),
    ('Port Jervis', 41.375, -74.692, 500), ('Winsted', 41.921, -73.060, 1000), ('Westerly', 41.377, -71.827, 1200),
)]

_AREA_BOXES = (("Mercer County", 40.15, 40.42, -74.94, -74.46), ("Sussex County", 40.92, 41.36, -75.00, -74.37))


def _load_rules():
    """map_presets_ny_metro_large again, as a module of its own with this map's edges."""
    spec = importlib.util.spec_from_file_location(
        '_ny_metro_wide_rules', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'map_presets_ny_metro_large.py'))
    module = importlib.util.module_from_spec(spec)
    module.MAP_ID, module.EXTRA_CELLS, module.POPULATION_BY_YEAR = MAP_ID, EXTRA_CELLS, POPULATION_BY_YEAR
    spec.loader.exec_module(module)
    geography = module._geography
    for part in (module, geography):       # (saved games name some of their functions: found again here)
        for value in vars(part).values():
            if getattr(value, '__module__', None) == spec.name:
                value.__module__ = __name__
    geography.PLACE_NAMES += _EDGE_PLACE_NAMES
    geography.METRO_SUBURB_POPULATION_CENTERS += _EDGE_CENTERS
    geography.AREA_BOXES += _AREA_BOXES
    return module


_rules = _load_rules()
_ADDED = (EXTRA_CELLS[0] - 3, EXTRA_CELLS[1] - 4)       # cells added west and south of map_presets_ny_metro_large's


def is_ny_metro_wide_map(*_args, **_kwargs) -> bool:
    """Never guessed from a map's location: only used when chosen by name."""
    return False


def get_ny_metro_wide_map_display_name() -> str:
    return MAP_NAME


def initialize_ny_metro_wide_population(width: int, height: int, map_center_lat: float = None, map_center_lon: float = None) -> dict:
    """The 1830 population grid: the smaller map's, moved by the cells added (its gaps are filled at
    map load, see population_fill_regions)."""
    moved = {(x + _ADDED[0], y + _ADDED[1]): people for (x, y), people in _rules.NY_METRO_LARGE_INITIAL_POPULATION.items()}
    return {(x, y): people for (x, y), people in moved.items() if x <= width and y <= height and people > 0}


def __getattr__(name: str):
    """Everything else is the smaller map's (get_ny_metro_wide_bounds -> get_ny_metro_bounds, ...)."""
    if name.startswith('__') or name == '_rules':
        raise AttributeError(name)
    value = getattr(_rules, name.replace('ny_metro_wide', 'ny_metro_large'))
    if callable(value):
        globals()[name] = value   # (asked for very often: found directly from now on)
    return value


def __dir__() -> list:
    """The game finds some hooks (population start and growth) by listing a preset's names."""
    return sorted(set(globals()) | {name for name in dir(_rules) if 'ny_metro_large' not in name})

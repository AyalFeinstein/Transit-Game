"""Estimated opening years of New York's streets, highways and parks.

Used only by generate_nyc_historic_streets.py (for the city map and the metropolitan one): edit a
year here and run that script again.
Exact dates are rare in OpenStreetMap, so these are estimates. A street's year is, in order:
its bridge or highway year, its own entry in STREET_YEARS (or OUTER_ROADS), or the year its area
was built up; then the long roads of the 1830s get theirs, from nyc_long_roads.py. The script then holds back any street that would open joined to nothing.
"""
from nyc_city_data import LAND_CROSSINGS

# ---------------------------------------------------------------- bridges and tunnels
# The game's own years where it has the crossing, so a bridge is drawn when riders can use it.
_GAME = {name: year for name, year, _a, _b in LAND_CROSSINGS}
CROSSING_YEARS = {
    'Brooklyn Bridge': _GAME['Brooklyn Bridge'], 'Manhattan Bridge': _GAME['Manhattan Bridge'],
    'Williamsburg Bridge': _GAME['Williamsburg Bridge'], 'Queensboro Bridge': _GAME['Queensboro Bridge'],
    'Queens–Midtown Tunnel': _GAME['Queens-Midtown Tunnel'], 'Brooklyn–Battery Tunnel': _GAME['Brooklyn-Battery Tunnel'],
    'Holland Tunnel': _GAME['Holland Tunnel'], 'Lincoln Tunnel': _GAME['Lincoln Tunnel'],
    'Lincoln Tunnel Helix': _GAME['Lincoln Tunnel'],
    'George Washington Bridge Upper Level': _GAME['George Washington Bridge'],
    'George Washington Bridge Lower Level': 1962,
    'Robert F. Kennedy Bridge': _GAME['Triborough Bridge (Manhattan)'],
    'Third Avenue Bridge': _GAME['Harlem Bridge'], 'Macombs Dam Bridge': _GAME['Macombs Dam Bridge'],
    'Washington Bridge': 1889, 'Madison Avenue Bridge': 1884, 'Willis Avenue Bridge': 1901, '145th Street Bridge': 1905,
    'University Heights Bridge': 1908, 'Alexander Hamilton Bridge': 1963,
    'Bronx–Whitestone Bridge': _GAME['Bronx-Whitestone Bridge'], 'Throgs Neck Bridge': _GAME['Throgs Neck Bridge'],
    'Goethals Bridge': _GAME['Goethals Bridge'], 'Outerbridge Crossing': _GAME['Outerbridge Crossing'],
    'Bayonne Bridge': _GAME['Bayonne Bridge'], 'Verrazzano–Narrows Bridge': _GAME['Verrazzano-Narrows Bridge'],
    'Marine Parkway Bridge': _GAME['Marine Parkway Bridge'],
    'Marine Parkway–Gil Hodges Memorial Bridge': _GAME['Marine Parkway Bridge'],
    'Cross Bay Veterans Memorial Bridge': _GAME['Cross Bay Bridge'],
    'Joseph P. Addabbo Memorial Bridge': _GAME['Cross Bay Bridge'], 'Cross Bay Boulevard': 1925,
    'Roosevelt Island Bridge': 1955, 'Rikers Island Bridge': 1966, 'Kosciuszko Bridge': 1939, 'Pulaski Bridge': 1954,
    'New Wittpenn Bridge': 1930, 'Hunters Point Bridge': 1910,
}

# ---------------------------------------------------------------- highways
# First match wins: (words in the road's name, year). None of these are ever dated by area.
HIGHWAY_NAMES = (
    ('Trans-Manhattan Expressway', 1962), ('Cross Bronx Expressway Extension', 1963), ('Cross Bronx', 1955),
    ('Long Island Expressway', 1955), ('Horace Harding', 1935), ('Brooklyn–Queens Expressway', 1950),
    ('Brooklyn-Queens Expressway', 1950), ('Gowanus Expressway', 1941), ('Prospect Expressway', 1960),
    ('Van Wyck Expressway', 1950), ('Whitestone Expressway', 1939), ('Clearview Expressway', 1961),
    ('Major Deegan', 1950), ('Bruckner Expressway', 1962), ('Sheridan Boulevard', 1962), ('Sheridan Expressway', 1962), ('Throgs Neck Expressway', 1961),
    ('New England Thruway', 1958), ('New York State Thruway', 1956), ('Nassau Expressway', 1970),
    ('JFK Expressway', 1991), ('Hutchinson River Expressway', 1941), ('Hutchinson River Parkway', 1941),
    ('Staten Island Expressway', 1964), ('West Shore Expressway', 1976), ('Korean War Veterans', 1972),
    ('Martin Luther King Jr. Expressway', 1988), ('Cross County Parkway', 1931),
    ('Belt Parkway', 1940), ('Shore Parkway', 1940), ('Laurelton Parkway', 1940), ('Cross Island Parkway', 1940),
    ('Grand Central Parkway', 1933), ('Jackie Robinson Parkway', 1935), ('Northern State Parkway', 1934),
    ('Southern State Parkway', 1927), ('Bronx River Parkway', 1925), ('Saw Mill River Parkway', 1929),
    ('Sprain Brook', 1961), ('Henry Hudson Parkway', 1937), ('West Side Highway', 1931), ('Joe DiMaggio Highway', 1931),
    ('FDR Drive', 1938), ('Harlem River Drive', 1964), ('Lincoln Tunnel Expressway', 1937),
    ('Palisades Interstate Parkway', 1950), ('Garden State Parkway', 1954),
    ('Turnpike Western Spur', 1970), ('Newark Bay Extension', 1956), ('New Jersey Turnpike', 1951),
    ('Christopher Columbus Highway', 1964), ('Essex Freeway', 1970), ('Pulaski Skyway', 1932),
    ('Conrail Viaduct', 1928), ('14th Street Viaduct', 1951), ('12th Street Viaduct', 1951),
    ('US 1-9', 1930), ('Larry Doby', 1970), ('McCarter Highway', 1935), ('McLean Boulevard', 1935),
    ('Port Jersey', 1975), ('Conduit', 1930), ('Queens-Midtown Expressway', 1940), ('East River Esplanade', 1950),
    ('Hudson River Greenway', 1999), ('Ferry Point Park Service Road', 1985),
)
# Highways without a usable name, by route number
HIGHWAY_REFS = {
    'I 78': 1970, 'I 80': 1964, 'I 95': 1960, 'I 278': 1960, 'I 280': 1970, 'I 287': 1968, 'I 495': 1939, 'NJ 495': 1939,
    'NJ 3': 1949, 'NJ 4': 1932, 'NJ 7': 1930, 'NJ 17': 1936, 'NJ 19': 1970, 'NJ 20': 1935, 'NJ 21': 1958, 'NJ 81': 1982,
    'NJ 139': 1928, 'NJ 208': 1950, 'NJ 440': 1955, 'NY 440': 1955, 'US 1': 1930, 'US 9': 1930, 'US 22': 1932, 'US 46': 1935,
}
MOTORWAY_DEFAULT = 1958      # any other motorway or its ramps
NUMBERED_ROAD_DEFAULT = 1932  # an unnamed main road with only a route number
UNNAMED_ROAD_DEFAULT = 1935

# Newer stretches of old streets: (name, (west, south, east, north), year).
LATER_STRETCHES = (
    ('Park Avenue', (-73.9795, 40.7503, -73.9745, 40.7551), 1919),     # the viaduct around Grand Central
)

# ---------------------------------------------------------------- Manhattan's grid
# "Street number" -> year the cross streets there were in use, east and west of Fifth Avenue.
# Below 1st Street the numbers go negative (Houston about -2, Canal -12, Chambers -21, Wall -31).
_DOWNTOWN = [(-50, 1650), (-31, 1660), (-27, 1730), (-21, 1765), (-12, 1800), (-2, 1820), (8, 1828)]
EAST_SIDE = _DOWNTOWN + [(14, 1832), (23, 1842), (34, 1850), (42, 1855), (59, 1866), (72, 1872), (86, 1880),
                         (100, 1887), (112, 1882), (125, 1875), (140, 1885), (155, 1895), (190, 1908), (225, 1920)]
WEST_SIDE = _DOWNTOWN + [(14, 1830), (23, 1838), (34, 1848), (42, 1853), (59, 1868), (72, 1880), (86, 1887),
                         (96, 1891), (110, 1896), (125, 1888), (145, 1897), (155, 1900), (181, 1908), (200, 1915),
                         (225, 1925)]
AVENUE_LEAD_YEARS = 8        # avenues were opened ahead of the cross streets beside them

# ---------------------------------------------------------------- streets by name
# borough -> name -> year. A list gives stages: (from this street number in Manhattan, or from this
# latitude elsewhere, year), south to north.
STREET_YEARS = {
    'Manhattan': {
        # colonial roads and paths (Broadway includes the Bloomingdale and Kingsbridge Roads)
        'Bowery': 1650, 'Pearl Street': 1650, 'Stone Street': 1658, 'Park Row': 1700,
        'Broadway': [(-60, 1650), (-24, 1703)], 'Union Square West': 1703, 'Old Broadway': 1703,
        'Greenwich Street': [(-60, 1760), (-12, 1767)], 'Saint Nicholas Avenue': 1703,
        'Greenwich Avenue': 1710, 'Stuyvesant Street': 1787, 'Hudson Street': 1797,
        'Canal Street': 1821, 'West Street': 1830, 'South Street': 1800,
        'West 125th Street': 1820, 'East 125th Street': 1820, 'Irving Place': 1833, 'Vanderbilt Avenue': 1871,
        'Lexington Avenue': [(20, 1833), (43, 1850), (60, 1870), (100, 1880)], 'Union Square East': 1839,
        'East Drive': 1861, 'West Drive': 1861, 'Center Drive': 1861, 'Terrace Drive': 1861,
        '65th Street Transverse': 1861, '79th Street Transverse': 1861, '86th Street Transverse': 1861,
        '97th Street Transverse': 1862, 'Columbus Circle': 1869, 'Frederick Douglass Circle': 1880,
        'Duke Ellington Circle': 1880,
        'Riverside Drive': [(70, 1880), (126, 1901), (160, 1911)], 'West End Avenue': 1880, 'Morningside Drive': 1890,
        'Harlem River Driveway': 1898,
        'Lafayette Street': [(-30, 1904), (3, 1826)], 'Kenmare Street': 1911, '7th Avenue South': 1917,
        '6th Avenue': [(-20, 1930), (3, 1830), (23, 1836), (34, 1845), (42, 1850)],
        'Tudor City Place': 1927, 'Rockefeller Plaza': 1933, 'Dyer Avenue': 1937, 'Peter Cooper Road': 1947,
        '14th Street Loop': 1947, '20th Street Loop': 1947, 'First Avenue Loop': 1947, 'Avenue C Loop': 1947,
        'Baruch Drive': 1959, 'Queensboro Bridge Approach': 1909, 'Queensboro Bridge Exit': 1909,
        '1st Avenue Tunnel': 1953, 'Park Avenue Tunnel': 1870, 'Tunnel Approach Street': 1940,
        'Tunnel Exit Street': 1940, 'Holland Tunnel Rotary': 1927, 'Avenue of the Finest': 1973,
        'Waterside Plaza': 1974, 'Marginal Street': 1940,
        # Battery Park City (landfill of the 1970s) and later building
        'South End Avenue': 1980, 'North End Avenue': 1990, 'North End Way': 2009, 'River Terrace': 1992,
        'West Thames Street': 1982, 'Rector Place': 1982, '1st Place': 1995, '2nd Place': 1995,
        '3rd Place': 1995, 'Vesey Place': 1992, 'Little West Street': 1995, 'Riverside Boulevard': 1998,
        # later streets and names inside old neighbourhoods
        'Shubert Alley': 1913, 'Joseph P. Ward Street': 1946, 'Cortlandt Way': 2014, 'Liberty Street Bridge': 1982,
        'Peter Minuit Plaza': 1955, 'Cherokee Place': 1909, 'General Douglas MacArthur Plaza': 1945,
        'Riverview Terrace': 1880, 'Sutton Square': 1920, 'Lenox Terrace Place': 1958, 'Hudson View Gardens': 1924,
        'Margaret Corbin Plaza': 1935, 'Nathan D. Perlman Place': 1850, 'Hudson River Greenway': 1999,
        'East Way': 1959, 'West Way': 1959, 'Henderson Place': 1882, 'Pomander Walk': 1921, 'Asser Levy Place': 1906,
        'Lafayette Plaza': 1938, 'Edgar Street': 1795, 'Old Slip': 1690, 'Coenties Alley': 1690, 'Exchange Alley': 1690,
        'Seigel Court': 1949, 'Cabrini Boulevard': 1910, 'Overlook Terrace': 1915, 'Thelonious Monk Circle': 1983,
        'Mount Carmel Place': 1931, 'Fashion Avenue': 1830, 'Bogardus Place': 1912, 'Hillside Avenue': 1911,
        'North Loop Road': 1975, 'South Loop Road': 1975, 'East Loop Road': 1975, 'West Loop Road': 1975,
        'Freedom Place': 1963, 'Freedom Place South': 2012, 'Hudson Boulevard West': 2015, 'Hudson Boulevard East': 2015,
    },
    'Brooklyn': {
        'Dumbo Archway': 2008, 'Old Dock Street': 1815, "Banker's Anchor": 2015, 'McKibbin Court': 1949, 'Seigel Court': 1949,
        'Cadman Plaza West': 1939, 'Cadman Plaza East': 1939, 'Ship Ways Avenue': 1942, 'Bell Slip': 2016, 'Blue Slip': 2016,
        'Brooklyn Bridge Boulevard': 1883, 'Anchorage Place': 1883, 'Juliana Place': 1880, 'K Avenue': 1941, 'Main Avenue': 1941,
        'Gee Avenue': 1941, '13th Row': 1941, '2nd Row': 1941, 'Wharf Drive': 1980,
        'Fulton Street': 1704, 'Old Fulton Street': 1704, 'Flatbush Avenue': [(40.0, 1925), (40.606, 1704), (40.672, 1855)],
        'Flatbush Avenue Extension': 1909, 'Kings Highway': 1704, 'Jamaica Avenue': 1704, 'Bushwick Avenue': 1700,
        'Church Avenue': 1700, 'New Lots Avenue': 1700, 'Gravesend Neck Road': 1700, '18th Avenue': 1700,
        'Flatlands Avenue': 1800, 'Red Hook Lane': 1760, 'Flushing Avenue': 1805, 'Broadway': 1812, 'Grand Street': 1812,
        'Metropolitan Avenue': 1814, 'Myrtle Avenue': 1835, 'Atlantic Avenue': 1836, 'Court Street': 1835,
        'McDonald Avenue': 1838, '3rd Avenue': 1840, 'Fort Hamilton Parkway': 1840, 'Hamilton Avenue': 1848,
        'Coney Island Avenue': 1850, 'New Utrecht Avenue': 1864, 'Rockaway Parkway': 1868, 'Cropsey Avenue': 1870,
        'Eastern Parkway': 1874, 'Ocean Parkway': 1876, 'Surf Avenue': 1880, 'Bay Parkway': 1895, 'Linden Boulevard': 1930,
        'Meeker Avenue': 1838,      # (the turnpike to Newtown)
    },
    'Queens': {
        'Malt Drive': 2013, 'Bridge Plaza South': 1909, 'South Bridge Plaza': 1909, 'North Basin Road': 1940,
        'Court Square West': 1908, 'Court Square East': 1908, 'Center Boulevard': 2002,
        'Jamaica Avenue': 1704, 'Hempstead Avenue': 1704, 'Newtown Road': 1700, 'Grand Avenue': 1700, 'Broadway': 1700,
        'Main Street': 1700, 'Kissena Boulevard': 1800, 'Rockaway Boulevard': 1800, 'Springfield Boulevard': 1800,
        'Guy R. Brewer Boulevard': 1800, 'Metropolitan Avenue': 1816, 'Astoria Boulevard': 1840, 'Vernon Boulevard': 1840,
        'Merrick Boulevard': 1853, 'Myrtle Avenue': 1853, 'Jackson Avenue': 1860, 'Borden Avenue': 1860,
        'Northern Boulevard': 1860, 'Woodhaven Boulevard': 1668, 'Laurel Hill Boulevard': 1838, 'Hillside Avenue': 1875, 'Rockaway Beach Boulevard': 1886,
        'Queens Boulevard': 1910, 'Union Turnpike': 1925, 'Linden Boulevard': 1930, 'Francis Lewis Boulevard': 1935,
    },
    'Bronx': {
        'Roberto Clemente State Park Bridge': 1973, 'Concourse Village East': 1965, 'Concourse Village West': 1965,
        'Boston Road': 1673, 'Broadway': 1703, 'West Kingsbridge Road': 1700, 'East Kingsbridge Road': 1700,
        'East Fordham Road': 1700, 'West Fordham Road': 1700, 'Eastchester Road': 1700, 'East Gun Hill Road': 1750,
        'West Gun Hill Road': 1750, '3rd Avenue': 1800, 'Westchester Avenue': 1800, 'White Plains Road': 1800,
        'Williamsbridge Road': 1800, 'East Tremont Avenue': 1820, 'Riverdale Avenue': 1853, 'Jerome Avenue': 1874,
        'Southern Boulevard': 1880, 'Webster Avenue': 1880, 'Sedgwick Avenue': 1880, 'Mosholu Parkway': 1890,
        'Grand Concourse': 1909, 'Pelham Parkway': 1911, 'Co-op City Boulevard': 1970, 'Marconi Street': 1960,
    },
    'Staten Island': {
        'Richmond Road': 1700, 'Amboy Road': 1700, 'Arthur Kill Road': 1700, 'Clove Road': 1700, 'New Dorp Lane': 1700,
        'Richmond Terrace': 1705, 'Manor Road': 1750, 'Richmond Avenue': 1750, 'Port Richmond Avenue': 1800,
        'Bloomingdale Road': 1800, 'Victory Boulevard': 1816, 'Van Duzer Street': 1816, 'Bay Street': 1820,
        'Forest Avenue': 1850, 'Castleton Avenue': 1850, 'Hylan Boulevard': 1924, 'Father Capodanno Boulevard': 1955,
    },
    '': {   # New Jersey, Westchester and Nassau near the city (within CITY_REGION)
        'Boston Post Road': 1673, 'Broad Street': 1700, 'Market Street': 1700, 'Kinderkamack Road': 1750,
        'River Road': 1750, 'Ridge Road': 1800, 'Newark Avenue': 1765, 'Communipaw Avenue': 1765,
        'Belleville Turnpike': 1794, 'Saint Georges Avenue': 1800, 'Frelinghuysen Avenue': 1800, 'Hempstead Turnpike': 1800,
        'Jericho Turnpike': 1802, 'Bergen Turnpike': 1804, 'Bloomfield Avenue': 1806, 'Springfield Avenue': 1806,
        'Paterson Plank Road': 1816, 'Newark-Jersey City Turnpike': 1795, 'Merrick Road': 1853, 'Broadway': 1703,
        'Rockaway Turnpike': 1808, 'John F Kennedy Boulevard': 1895, 'Jersey Avenue': 1850,
    },
}

# ---------------------------------------------------------------- outside the five boroughs
CITY_REGION = (-74.45, 40.42, -73.62, 40.97)     # where the entries of STREET_YEARS[''] hold (west, south, east, north)
# Highways there that opened in stages: words in the name -> (from this longitude eastward, or from
# this latitude northward for 'north' ones, year).
OUTER_HIGHWAY_STAGES = {
    'Long Island Expressway': ('east', ((-75, 1955), (-73.73, 1958), (-73.50, 1962), (-73.20, 1968), (-72.90, 1972))),
    'Northern State Parkway': ('east', ((-75, 1934), (-73.50, 1949), (-73.35, 1965))),
    'Southern State Parkway': ('east', ((-75, 1927), (-73.44, 1949))),
    'Sunrise Highway': ('east', ((-75, 1929), (-73.30, 1935), (-72.80, 1960))),
    'Hutchinson River Parkway': ('north', ((40, 1928),)),
    'Palisades Interstate Parkway': ('north', ((40, 1950), (40.99, 1958))),
    'Saw Mill River Parkway': ('north', ((40, 1929), (41.05, 1940), (41.16, 1953))),
    'Sprain Brook Parkway': ('north', ((40, 1961), (41.03, 1970), (41.08, 1980))),
    'Taconic State Parkway': ('north', ((40, 1931), (41.30, 1935))),
    'Garden State Parkway': ('north', ((40, 1954),)),
    'Merritt Parkway': ('east', ((-75, 1938), (-73.35, 1940))),
}
OUTER_HIGHWAY_NAMES = (
    ('Meadowbrook State Parkway', 1934), ('Meadowbrook Parkway', 1934), ('Wantagh State Parkway', 1929),
    ('Bethpage State Parkway', 1936), ('Sagtikos', 1952), ('Sunken Meadow State Parkway', 1957),
    ('Robert Moses Causeway', 1954), ('Loop Parkway', 1934), ('Ocean Parkway', 1930), ('Heckscher State Parkway', 1962),
    ('Seaford-Oyster Bay', 1962), ('Seaford–Oyster Bay', 1962), ('William Floyd Parkway', 1935), ('Nesconset Highway', 1957),
    ('Veterans Memorial Highway', 1950), ('Wilbur Cross Parkway', 1941), ('Wilbur Cross Highway', 1948),
    ('Milford Parkway', 1942), ('Connecticut Turnpike', 1958), ('John Davis Lodge', 1958), ('Yankee Expressway', 1963),
    ('Bear Mountain State Parkway', 1932), ('Cross Westchester Expressway', 1960), ('Mario M. Cuomo Bridge', 1955),
    ('Tappan Zee Bridge', 1955), ('Bear Mountain Bridge', 1924), ('Pearl Harbor Memorial Bridge', 1958),
    ('Baldwin Bridge', 1948), ('Arrigoni Bridge', 1938), ('Gold Star Memorial Bridge', 1943), ('Founders Bridge', 1957),
    ('Bulkeley Bridge', 1908), ('Charter Oak Bridge', 1942), ('Whitehead Highway', 1945), ('Chester Bowles Highway', 1975),
    ('Henry Mucci Highway', 1980), ('Oak Street Connector', 1959), ('Silas Deane Highway', 1930), ('Phillip', 1965),
)
OUTER_HIGHWAY_REFS = {
    'I 84': 1963, 'I 87': 1955, 'I 91': 1965, 'I 95': 1958, 'I 287': 1966, 'I 291': 1994, 'I 384': 1971, 'I 684': 1970,
    'I 691': 1985, 'I 78': 1974, 'I 80': 1966, 'CT 2': 1965, 'CT 8': 1962, 'CT 9': 1969, 'CT 11': 1972, 'CT 15': 1941,
    'CT 17': 1965, 'CT 25': 1977, 'CT 34': 1959, 'CT 40': 1976, 'CT 72': 1979, 'US 7': 1971, 'NY 17': 1955, 'NY 27': 1958,
    'NY 100': 1972, 'NY 110': 1960, 'NY 120': 1970, 'NY 135': 1962, 'NY 908': 1950, 'NJ 18': 1955, 'NJ 24': 1973,
    'NJ 23': 1986, 'US 202': 1935, 'US 6': 1932, 'US 5': 1942, 'NJ 10': 1930,
}
# Colonial roads, post roads and turnpikes there: (pattern of the whole name, year). First match wins.
OUTER_ROADS = (
    (r'.*Albany Post Road', 1703), (r'.*Post Road( .*)?', 1673), (r".*King'?s Highway( .*)?", 1700),
    (r'North Country Road', 1704), (r'(East |West )?Montauk Highway', 1720), (r'Middle Country Road', 1720),
    (r'(East |West )?Jericho Turnpike', 1730), (r'Fort Salonga Road', 1730), (r'Hempstead Turnpike', 1800),
    (r'Middle Road|Sound Avenue|Main Road', 1720), (r'Western Highway( .*)?', 1720), (r'.*Saw ?mill River Road', 1730),
    (r'Schraalenburgh Road|Saddle River Road|Kinderkamack Road', 1720), (r'(Old )?Bedford Road|White Plains Road', 1720),
    (r'King Street|Purchase Street', 1720), (r'Whitney Avenue|Berlin Turnpike', 1798), (r'Dixwell Avenue', 1802),
    (r'Morris Avenue|Morris Turnpike', 1801), (r'Mount Pleasant Avenue|Franklin Turnpike|Hamburg Turnpike', 1806),
    (r'Union Turnpike', 1925), (r'.*Turnpike( .*)?', 1805), (r'Old .*(Road|Highway|Hwy)', 1790),
    (r'(North |South |East |West )?Main Street', 1790), (r'(East |West |North |South )?Broad Street', 1800),
)
# Towns there were joined by country roads long before their streets were laid out: today's main
# through roads (numbered, or longer than THROUGH_ROAD_KM) were open by these years at the latest,
# unless their name is a modern road's.
THROUGH_ROAD_YEARS = {3: 1800, 2: 1810, 1: 1830}   # by line weight: primary and secondary roads, tertiary
THROUGH_ROAD_KM = 4
MODERN_ROAD = r'.*\b(Highway|Parkway|Expressway|Freeway|Connector|Bypass|Extension|Boulevard|Drive|Access Road)\b.*'
MODERN_ROAD_FIRST = 1922     # and none of those opened before this

# ---------------------------------------------------------------- the rest, by area
# (latitude, longitude, year its side streets were mostly laid out). A street takes the average of
# the nearest three, nearer ones counting more; main roads open MAIN_ROAD_LEAD_YEARS earlier.
MAIN_ROAD_LEAD_YEARS = 15
AREA_YEARS = (
    # Brooklyn
    (40.7025, -73.990, 1800), (40.703, -73.983, 1810), (40.696, -73.994, 1822), (40.691, -73.986, 1832),
    (40.687, -73.996, 1838), (40.685, -73.984, 1845), (40.679, -73.998, 1850), (40.675, -74.010, 1852),
    (40.673, -73.990, 1860), (40.690, -73.972, 1850), (40.690, -73.965, 1855), (40.671, -73.979, 1872),
    (40.678, -73.968, 1870), (40.713, -73.960, 1838), (40.711, -73.940, 1852), (40.729, -73.953, 1852),
    (40.697, -73.922, 1872), (40.685, -73.942, 1870), (40.670, -73.945, 1895), (40.663, -73.909, 1890),
    (40.666, -73.884, 1875), (40.680, -73.880, 1885), (40.645, -73.958, 1895), (40.642, -73.930, 1915),
    (40.640, -73.900, 1920), (40.622, -73.932, 1920), (40.612, -73.908, 1950), (40.606, -73.935, 1930),
    (40.590, -73.945, 1915), (40.597, -73.973, 1912), (40.576, -73.980, 1880), (40.577, -73.960, 1900),
    (40.608, -73.995, 1905), (40.602, -74.005, 1890), (40.630, -74.025, 1908), (40.615, -74.012, 1920),
    (40.646, -74.008, 1890), (40.633, -73.990, 1905), (40.620, -73.960, 1912), (40.648, -73.880, 1972),
    (40.655, -73.865, 1955), (40.620, -73.905, 1955), (40.590, -73.925, 1925),
    # Queens
    (40.745, -73.952, 1860), (40.760, -73.942, 1850), (40.772, -73.930, 1842), (40.765, -73.918, 1890),
    (40.775, -73.905, 1880), (40.743, -73.920, 1912), (40.745, -73.903, 1895), (40.755, -73.885, 1918),
    (40.763, -73.870, 1920), (40.748, -73.862, 1895), (40.737, -73.878, 1900), (40.725, -73.905, 1895),
    (40.717, -73.880, 1910), (40.705, -73.900, 1900), (40.701, -73.880, 1905), (40.726, -73.861, 1925),
    (40.718, -73.844, 1915), (40.708, -73.830, 1915), (40.728, -73.822, 1945), (40.764, -73.828, 1850),
    (40.763, -73.810, 1895), (40.786, -73.845, 1865), (40.794, -73.815, 1890), (40.765, -73.770, 1915),
    (40.768, -73.745, 1910), (40.735, -73.785, 1945), (40.740, -73.755, 1950), (40.748, -73.715, 1947),
    (40.732, -73.718, 1925), (40.720, -73.740, 1915), (40.712, -73.765, 1905), (40.703, -73.800, 1845),
    (40.685, -73.790, 1905), (40.692, -73.763, 1920), (40.694, -73.736, 1930), (40.672, -73.747, 1925),
    (40.665, -73.765, 1925), (40.660, -73.735, 1935), (40.697, -73.830, 1885), (40.690, -73.855, 1880),
    (40.678, -73.845, 1895), (40.672, -73.815, 1915), (40.655, -73.840, 1935), (40.645, -73.785, 1948),
    (40.603, -73.755, 1870), (40.591, -73.795, 1890), (40.580, -73.838, 1890), (40.576, -73.850, 1910),
    (40.558, -73.920, 1920), (40.607, -73.820, 1915), (40.773, -73.875, 1939), (40.745, -73.845, 1939),
    # The islands
    (40.761, -73.950, 1975), (40.791, -73.925, 1936), (40.690, -74.016, 1900), (40.793, -73.886, 1935),
    # The Bronx
    (40.809, -73.923, 1852), (40.822, -73.915, 1855), (40.830, -73.905, 1858), (40.813, -73.885, 1908),
    (40.838, -73.927, 1875), (40.830, -73.922, 1905), (40.848, -73.900, 1870), (40.861, -73.895, 1885),
    (40.857, -73.910, 1895), (40.855, -73.886, 1890), (40.880, -73.905, 1885), (40.895, -73.910, 1900),
    (40.878, -73.878, 1895), (40.898, -73.867, 1885), (40.895, -73.853, 1870), (40.880, -73.860, 1890),
    (40.870, -73.838, 1925), (40.874, -73.829, 1970), (40.888, -73.828, 1920), (40.852, -73.857, 1915),
    (40.843, -73.865, 1893), (40.840, -73.845, 1870), (40.838, -73.860, 1940), (40.822, -73.872, 1925),
    (40.820, -73.850, 1935), (40.820, -73.820, 1925), (40.840, -73.820, 1930), (40.847, -73.787, 1880),
    (40.830, -73.855, 1890), (40.840, -73.880, 1865),
    # Staten Island
    (40.643, -74.077, 1850), (40.636, -74.076, 1836), (40.627, -74.076, 1838), (40.614, -74.066, 1870),
    (40.642, -74.092, 1840), (40.632, -74.112, 1865), (40.634, -74.135, 1840), (40.635, -74.158, 1880),
    (40.620, -74.135, 1895), (40.605, -74.162, 1965), (40.585, -74.162, 1970), (40.612, -74.122, 1925),
    (40.598, -74.105, 1940), (40.603, -74.085, 1915), (40.590, -74.075, 1920), (40.585, -74.095, 1925),
    (40.573, -74.115, 1905), (40.560, -74.125, 1930), (40.552, -74.150, 1925), (40.543, -74.165, 1950),
    (40.538, -74.178, 1965), (40.535, -74.193, 1965), (40.548, -74.210, 1980), (40.533, -74.237, 1960),
    (40.508, -74.245, 1875), (40.572, -74.145, 1900), (40.555, -74.185, 1975), (40.593, -74.190, 1915),
    # New Jersey
    (40.717, -74.040, 1840), (40.748, -74.050, 1865), (40.744, -74.032, 1845), (40.770, -74.028, 1880),
    (40.795, -74.020, 1905), (40.667, -74.115, 1880), (40.735, -74.172, 1800), (40.745, -74.210, 1890),
    (40.705, -74.200, 1900), (40.664, -74.213, 1800), (40.630, -74.250, 1915), (40.800, -74.190, 1860),
    (40.770, -74.235, 1850), (40.917, -74.170, 1830), (40.857, -74.128, 1865), (40.875, -74.155, 1905),
    (40.886, -74.043, 1850), (40.851, -73.970, 1890), (40.893, -73.973, 1870), (40.890, -74.010, 1915),
    (40.790, -74.060, 1910), (40.765, -74.145, 1875), (40.828, -74.107, 1875), (40.697, -74.265, 1920),
    (40.510, -74.270, 1800), (40.557, -74.280, 1850),
    # Westchester and Nassau
    (40.932, -73.898, 1860), (40.912, -73.835, 1860), (40.915, -73.785, 1860), (40.800, -73.728, 1905),
    (40.828, -73.690, 1900), (40.797, -73.700, 1910), (40.723, -73.704, 1895), (40.665, -73.705, 1910),
    (40.615, -73.730, 1890),
    # Long Island beyond the city: Nassau
    (40.706, -73.620, 1870), (40.725, -73.560, 1949), (40.740, -73.590, 1951), (40.747, -73.640, 1905), (40.720, -73.640, 1890),
    (40.657, -73.583, 1875), (40.655, -73.645, 1890), (40.665, -73.550, 1920), (40.675, -73.510, 1948), (40.680, -73.450, 1925),
    (40.588, -73.660, 1910), (40.590, -73.580, 1925), (40.700, -73.590, 1945), (40.768, -73.525, 1925), (40.745, -73.485, 1952),
    (40.790, -73.540, 1955), (40.870, -73.530, 1860), (40.862, -73.630, 1870), (40.830, -73.700, 1900), (40.810, -73.640, 1925),
    (40.780, -73.650, 1935), (40.800, -73.480, 1957), (40.760, -73.440, 1955),
    # Suffolk
    (40.871, -73.426, 1850), (40.850, -73.370, 1952), (40.900, -73.340, 1870), (40.810, -73.370, 1958), (40.815, -73.250, 1957),
    (40.670, -73.415, 1890), (40.695, -73.325, 1890), (40.725, -73.300, 1953), (40.725, -73.245, 1885), (40.780, -73.250, 1950),
    (40.785, -73.195, 1955), (40.855, -73.200, 1950), (40.900, -73.180, 1955), (40.730, -73.185, 1920), (40.740, -73.090, 1920),
    (40.750, -73.015, 1885), (40.815, -73.110, 1955), (40.860, -73.090, 1962), (40.915, -73.140, 1960), (40.945, -73.065, 1840),
    (40.930, -73.020, 1960), (40.865, -73.000, 1965), (40.840, -73.050, 1965), (40.780, -72.940, 1965), (40.800, -72.870, 1955),
    (40.880, -72.870, 1970), (40.940, -72.930, 1950), (40.825, -72.665, 1950), (40.917, -72.662, 1850), (40.860, -72.540, 1950),
    (40.885, -72.390, 1800), (40.880, -72.450, 1955), (40.998, -72.293, 1790), (40.963, -72.185, 1800), (40.945, -72.300, 1900),
    (41.036, -71.950, 1927), (40.990, -72.110, 1955), (41.030, -72.200, 1955), (41.102, -72.360, 1845), (41.065, -72.427, 1850),
    (41.010, -72.485, 1900), (41.145, -72.260, 1880), (41.070, -72.330, 1875),
    # Westchester, Putnam, Rockland and the Hudson
    (40.935, -73.785, 1870), (40.948, -73.735, 1890), (40.980, -73.690, 1875), (41.002, -73.660, 1865), (41.033, -73.763, 1870),
    (40.990, -73.775, 1910), (40.965, -73.845, 1915), (41.000, -73.840, 1925), (40.993, -73.880, 1880), (41.020, -73.870, 1875),
    (41.077, -73.858, 1800), (41.085, -73.780, 1945), (41.161, -73.861, 1830), (41.205, -73.890, 1880), (41.290, -73.920, 1830),
    (41.130, -73.790, 1920), (41.204, -73.727, 1880), (41.205, -73.645, 1780), (41.270, -73.780, 1950), (41.320, -73.840, 1945),
    (41.330, -73.740, 1935), (41.375, -73.650, 1950), (41.420, -73.680, 1960), (41.420, -73.955, 1840), (41.045, -73.700, 1940),
    (41.090, -73.918, 1850), (41.060, -73.940, 1940), (41.050, -74.010, 1955), (41.090, -74.010, 1950), (41.113, -74.045, 1955),
    (41.147, -73.990, 1955), (41.197, -73.965, 1840), (41.113, -74.150, 1870), (41.115, -74.090, 1960), (41.200, -74.040, 1955),
    # New Jersey beyond the city
    (40.797, -74.480, 1800), (40.740, -74.360, 1870), (40.715, -74.360, 1885), (40.750, -74.420, 1900), (40.790, -74.400, 1950),
    (40.820, -74.420, 1955), (40.868, -74.410, 1935), (40.890, -74.480, 1870), (40.900, -74.390, 1945), (40.960, -74.300, 1935),
    (40.930, -74.250, 1950), (40.840, -74.280, 1935), (40.815, -74.220, 1885), (40.785, -74.290, 1920), (40.735, -74.290, 1915),
    (40.700, -74.310, 1925), (40.650, -74.350, 1885), (40.635, -74.420, 1870), (40.617, -74.420, 1865), (40.590, -74.470, 1910),
    (40.580, -74.360, 1950), (40.560, -74.310, 1950), (40.490, -74.450, 1780), (40.500, -74.400, 1900), (40.530, -74.390, 1950),
    (40.450, -74.390, 1890), (40.440, -74.300, 1955), (40.450, -74.200, 1920), (40.440, -74.130, 1925), (40.980, -74.115, 1880),
    (40.945, -74.070, 1935), (40.950, -74.150, 1945), (40.980, -74.030, 1930), (40.990, -73.980, 1945), (40.945, -73.960, 1925),
    (41.010, -74.200, 1935), (41.050, -74.150, 1960), (41.050, -74.260, 1935), (41.060, -74.050, 1955), (41.130, -74.350, 1945),
    (40.925, -74.020, 1920), (40.910, -74.110, 1935),
    # Connecticut: Fairfield County
    (41.025, -73.625, 1860), (41.060, -73.640, 1950), (41.053, -73.539, 1860), (41.090, -73.550, 1950), (41.075, -73.470, 1915),
    (41.105, -73.415, 1840), (41.140, -73.420, 1935), (41.145, -73.495, 1920), (41.141, -73.360, 1850), (41.141, -73.265, 1800),
    (41.180, -73.280, 1950), (41.179, -73.190, 1850), (41.200, -73.200, 1905), (41.195, -73.160, 1885), (41.200, -73.130, 1920),
    (41.250, -73.200, 1955), (41.290, -73.230, 1965), (41.310, -73.130, 1950), (41.395, -73.455, 1850), (41.370, -73.420, 1905),
    (41.370, -73.350, 1955), (41.280, -73.500, 1955), (41.415, -73.310, 1960), (41.200, -73.440, 1960), (41.260, -73.370, 1965),
    # Connecticut: New Haven and Litchfield Counties
    (41.308, -72.928, 1650), (41.312, -72.945, 1840), (41.320, -72.900, 1870), (41.295, -72.940, 1860), (41.325, -72.965, 1915),
    (41.270, -72.950, 1890), (41.275, -72.870, 1910), (41.223, -73.060, 1880), (41.240, -73.030, 1935), (41.265, -73.000, 1945),
    (41.345, -73.080, 1850), (41.320, -73.075, 1870), (41.385, -72.920, 1940), (41.340, -72.910, 1930), (41.380, -72.860, 1910),
    (41.457, -72.822, 1865), (41.538, -72.807, 1860), (41.555, -73.045, 1850), (41.550, -73.020, 1900), (41.590, -73.050, 1940),
    (41.490, -73.050, 1880), (41.500, -72.900, 1955), (41.280, -72.815, 1880), (41.282, -72.682, 1720), (41.280, -72.600, 1920),
    (41.340, -72.780, 1960), (41.600, -72.980, 1955), (41.480, -73.210, 1965), (41.540, -73.200, 1965), (41.690, -73.050, 1960),
    (41.748, -73.190, 1800), (41.800, -73.120, 1880),
    # Connecticut: Hartford County, the Connecticut River and New London
    (41.765, -72.673, 1750), (41.755, -72.690, 1870), (41.785, -72.690, 1895), (41.740, -72.700, 1905), (41.765, -72.740, 1920),
    (41.760, -72.640, 1880), (41.780, -72.600, 1930), (41.785, -72.525, 1875), (41.710, -72.600, 1950), (41.710, -72.655, 1780),
    (41.695, -72.720, 1935), (41.665, -72.780, 1880), (41.680, -72.940, 1875), (41.605, -72.880, 1880), (41.640, -72.750, 1955),
    (41.710, -72.830, 1960), (41.780, -72.850, 1965), (41.800, -72.750, 1950), (41.560, -72.650, 1790), (41.555, -72.690, 1910),
    (41.600, -72.640, 1950), (41.450, -72.500, 1955), (41.380, -72.440, 1850), (41.290, -72.375, 1780), (41.280, -72.450, 1920),
    (41.355, -72.100, 1800), (41.345, -72.110, 1890), (41.350, -72.070, 1870), (41.330, -72.170, 1945), (41.325, -72.200, 1920),
    (41.350, -71.970, 1840), (41.525, -72.080, 1820), (41.400, -72.100, 1955), (41.570, -72.330, 1960), (41.700, -72.450, 1965),
)

# ---------------------------------------------------------------- parks and cemeteries
PARK_YEARS = {
    'Bowling Green': 1733, 'City Hall Park': 1812, 'The Battery': 1823, 'Washington Square Park': 1827,
    'Hudson Square': 1807, 'Gramercy Park': 1831, 'Tompkins Square Park': 1834, 'Stuyvesant Square': 1836,
    'Stuyvesant Square Park': 1836, 'Union Square Park': 1839, 'Union Square': 1839, 'Marcus Garvey Park': 1840,
    'Madison Square Park': 1847, 'Bryant Park': 1847, 'Fort Greene Park': 1847, 'Central Park': 1858,
    'Prospect Park': 1867, 'Carroll Park': 1853, 'Riverside Park': 1875, 'Riverside Park South': 2001,
    'Morningside Park': 1887, 'Saint Nicholas Park': 1895, 'St. Nicholas Park': 1895, 'Jackie Robinson Park': 1894,
    'Highbridge Park': 1895, 'Carl Schurz Park': 1891, 'Tompkins Park': 1871, 'Van Cortlandt Park': 1888,
    'Bronx Park': 1888, 'Pelham Bay Park': 1888, 'Crotona Park': 1888, 'Claremont Park': 1888, "Saint Mary's Park": 1888,
    "St. Mary's Park": 1888, 'Forest Park': 1895, 'Highland Park': 1891, 'Sunset Park': 1891, 'Seward Park': 1903,
    'Columbus Park': 1897, 'Hamilton Fish Park': 1900, 'Silver Lake Park': 1901, 'McCarren Park': 1906,
    'Thomas Jefferson Park': 1905, 'Leif Ericson Park': 1895, 'Dyker Beach Park': 1895, 'Astoria Park': 1913,
    'Jacob Riis Park': 1914, 'Kissena Park': 1914, 'Canarsie Park': 1895, 'Red Hook Park': 1934, 'Inwood Hill Park': 1926,
    'Clove Lakes Park': 1923, 'LaTourette Park': 1928, 'Cunningham Park': 1928, 'Alley Pond Park': 1929,
    'Fort Tryon Park': 1935, 'Marine Park': 1937, 'Flushing Meadows Corona Park': 1939, 'East River Park': 1939,
    'Randalls Island Park': 1936, "Randall's Island Park": 1936, 'Wolfes Pond Park': 1929, 'Great Kills Park': 1951,
    'Hudson River Park': 1998, 'The High Line': 2009, 'High Line': 2009, 'Brooklyn Bridge Park': 2010,
    'Freshkills Park': 2012, 'Domino Park': 2018, 'Little Island': 2021, 'Bushwick Inlet Park': 2010,
    'Hunters Point South Park': 2013, 'Hunter’s Point South Park': 2013, 'Gantry Plaza State Park': 1998,
    'Governors Island': 2005, 'Governors Island National Monument': 2001, 'Franklin D. Roosevelt Four Freedoms Park': 2012,
    'Shirley Chisholm State Park': 2019, 'Marsha P. Johnson State Park': 2007, 'Floyd Bennett Field': 1972,
    'Jamaica Bay Wildlife Refuge': 1951, 'Gateway National Recreation Area': 1972, 'Liberty State Park': 1976,
    'Branch Brook Park': 1895, 'Weequahic Park': 1896, 'Lincoln Park': 1905, 'Palisades Interstate Park': 1900,
    'Eagle Rock Reservation': 1895, 'South Mountain Reservation': 1895, 'Garret Mountain Reservation': 1889,
    'Overpeck County Park': 1951, 'Richard W. DeKorte Park': 1982, 'Tibbetts Brook Park': 1927,
    'Flushing Meadows-Corona Park': 1939, 'La Tourette Park': 1928, 'Fort Tilden': 1974, 'Fort Wadsworth': 1995,
    'Miller Field': 1974, 'Breezy Point Tip': 1972, 'Fort Washington Park': 1896, 'Conference House Park': 1926,
    'Willowbrook Park': 1909, 'Warinanco Park': 1923, 'Rahway River Park': 1925, 'Overpeck Park': 1951,
    'Idlewild Park': 1955, 'Spring Creek Park': 1972, 'North Hudson Park': 1910, 'Dyker Beach Golf Course': 1897,
    "Bally's Golf Links at Ferry Point": 2015, 'Liberty National Golf Club': 2006, 'Bayonne Golf Club': 2006,
    'Marine Park Golf Course': 1963, 'Holy Cross Cemetery': 1849, 'Saint John Cemetery': 1880,
    'First Calvary Cemetery': 1848, 'Beth David Cemetery': 1917, 'Mount Hebron Cemetery': 1903,
    'Green-Wood Cemetery': 1838, 'The Green-Wood Cemetery': 1838, 'Woodlawn Cemetery': 1863, 'Calvary Cemetery': 1848,
    'Cypress Hills Cemetery': 1848, 'Cemetery of the Evergreens': 1849, 'The Evergreens Cemetery': 1849,
    'Trinity Church Cemetery': 1842, 'Moravian Cemetery': 1740,
    # the metropolitan map
    'New Haven Green': 1638, 'Grove Street Cemetery': 1796, 'East Rock Park': 1884, 'Edgewood Park': 1889,
    'West Rock Ridge State Park': 1975, 'Sleeping Giant State Park': 1924, 'Hammonasset Beach State Park': 1920,
    'Rocky Neck State Park': 1931, 'Seaside Park': 1865, 'Beardsley Park': 1878, 'Sherwood Island State Park': 1914,
    'Bushnell Park': 1861, 'Elizabeth Park': 1897, 'Keney Park': 1896, 'Pope Park': 1895, 'Goodwin Park': 1901,
    'Cedar Hill Cemetery': 1864, 'Cedar Hill Cemetary': 1864, 'Mountain Grove Cemetery': 1849, 'Hubbard Park': 1900,
    'Walnut Hill Park': 1870, 'Talcott Mountain State Park': 1965, 'Harkness Memorial State Park': 1952,
    'Harriman State Park': 1910, 'Bear Mountain State Park': 1910, 'Sterling Forest State Park': 1998,
    'Ringwood State Park': 1936, 'Norvin Green State Forest': 1946, 'Ramapo Mountain State Forest': 1976,
    'Hudson Highlands State Park': 1970, 'Clarence Fahnestock State Park': 1929, 'Rockefeller State Park Preserve': 1983,
    'Ward Pound Ridge Reservation': 1925, 'Croton Point Park': 1923, 'Saxon Woods Park': 1925, 'Playland Park': 1928,
    'Mohansic': 1922, 'Franklin D. Roosevelt State Park': 1957, 'Sleepy Hollow Cemetery': 1849, 'Kensico Cemetery': 1889,
    'Ferncliff Cemetery': 1902, 'Jones Beach State Park': 1929, 'Robert Moses State Park': 1908,
    'Fire Island National Seashore': 1964, 'Heckscher State Park': 1929, 'Sunken Meadow State Park': 1928,
    'Governor Alfred E. Smith/Sunken Meadow State Park': 1928, 'Belmont Lake State Park': 1926, 'Bethpage State Park': 1932,
    'Bethpage State Park Golf Course': 1935, 'Eisenhower Park': 1926, 'Hempstead Lake State Park': 1927,
    'Valley Stream State Park': 1928, 'Caumsett State Historic Park Preserve': 1961, 'Connetquot River State Park Preserve': 1973,
    'Montauk Point State Park': 1924, 'Hither Hills State Park': 1924, 'Wildwood State Park': 1925, 'Orient Beach State Park': 1929,
    'Napeague State Park': 1978, 'Wertheim National Wildlife Refuge': 1947, 'Long Island National Cemetery': 1937,
    'Pinelawn Memorial Park': 1902, 'Saint Charles Cemetery': 1914, 'Calverton National Cemetery': 1978,
    'Shinnecock Hills Golf Club': 1891, 'Great Swamp National Wildlife Refuge': 1960, 'Morristown National Historical Park': 1933,
    'Watchung Reservation': 1926, 'Cheesequake State Park': 1940, 'High Mountain Park Preserve': 1993,
    'Pelham Bay Golf Course': 1901,
}
PARK_DEFAULTS = {'cemetery': 1855, 'golf_course': 1920, 'nature_reserve': 1970, 'park': 1935}

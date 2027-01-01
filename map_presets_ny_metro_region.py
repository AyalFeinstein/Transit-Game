"""New York Metropolitan Zone map (the one new games get), with the streets of each game year.

map_presets_ny_metro_wide with more cells on every side (EXTRA_CELLS), nearly twice its area: from Easton and
Trenton on the Delaware to Providence and Newport, and from the Jersey shore at Point Pleasant to Kingston and
Springfield, Massachusetts. Like it, this is map_presets_ny_metro_large loaded again with farther edges; the
smaller maps stay as they are for games saved on them, whose places are counted in their cells.
Both street files are made by "generate_nyc_historic_streets.py ny_metro_region".
"""
import importlib.util
import os

from map_presets_ny_metro_wide import (_EDGE_CENTERS as _WIDE_CENTERS, _EDGE_PLACE_NAMES as _WIDE_PLACE_NAMES,
                                       _AREA_BOXES as _WIDE_AREA_BOXES)

MAP_NAME = "New York Metropolitan Zone"
MAP_ID = "ny_metro_region"
NEW_GAME_DEFAULT = True
REPLACED_BY = None

HISTORIC_STREETS_FILE = 'ny_metro_region_streets.js'    # drawn, in static/
ROAD_DATA_FILE = 'ny_metro_region_roads.npz'            # the same dated streets, for the rules and the AI
POPULATION_AREAS_FILE = 'ny_metro_region_town_populations.json'
EXTRA_CELLS = (58, 42, 49, 37)                           # west, south, east, north (of map_presets_ny_metro)

# The people of all its towns (POPULATION_AREAS_FILE): US Census counts; from 2030 NYMTC's 2055 forecast.
POPULATION_BY_YEAR = {
    1830: 1_357_000, 1840: 1_622_600, 1850: 2_190_000, 1860: 3_045_000, 1870: 3_754_000, 1880: 4_570_000,
    1890: 5_714_000, 1900: 7_411_000, 1910: 9_893_000, 1920: 11_781_000, 1930: 14_689_000, 1940: 15_735_000,
    1950: 17_688_000, 1960: 20_884_000, 1970: 23_565_000, 1980: 22_987_000, 1990: 23_864_000, 2000: 25_722_000,
    2010: 26_625_000, 2020: 28_048_000, 2030: 28_498_000, 2040: 30_002_000, 2050: 30_900_000,
}

# Towns and villages on the added edges (OpenStreetMap): (name, lat, lon, max_km).
_EDGE_PLACE_NAMES = tuple((name, lat, lon, 5.0) for name, lat, lon in (
    ("Providence", 41.8240, -71.4128), ("Springfield MA", 42.1019, -72.5887), ("Lakewood", 40.0941, -74.2150),
    ("Trenton", 40.2203, -74.7659), ("Warwick RI", 41.6993, -71.4586), ("Cranston", 41.7796, -71.4367),
    ("Pawtucket", 41.8790, -71.3821), ("Chicopee", 42.1488, -72.6071), ("East Providence", 41.8194, -71.3763),
    ("Woonsocket", 42.0029, -71.5148), ("Westfield MA", 42.1205, -72.7489), ("West Springfield", 42.1052, -72.6214),
    ("Easton PA", 40.6916, -75.2100), ("Newport", 41.4900, -71.3138), ("Kingston", 41.9288, -74.0024),
    ("Central Falls", 41.8874, -71.3876), ("Southbridge", 42.0750, -72.0337), ("Hamilton NJ", 40.2113, -74.6858),
    ("Brick", 40.0707, -74.1281), ("Bensalem", 40.1046, -74.9513), ("Howell", 40.1413, -74.2237),
    ("Jackson", 40.1152, -74.3648), ("Abington PA", 40.1144, -75.1217), ("Levittown PA", 40.1548, -74.8380),
    ("Middletown PA", 40.1701, -74.8852), ("Enfield", 41.9768, -72.5917), ("Ewing", 40.2600, -74.7909),
    ("Cheltenham", 40.0613, -75.0944), ("Freehold", 40.2161, -74.2839), ("Coventry RI", 41.7001, -71.6828),
    ("Cumberland", 41.9668, -71.4328), ("Falls", 40.1741, -74.7921), ("Warminster", 40.2068, -75.0996),
    ("Franklin MA", 42.0826, -71.3971), ("Lawrence", 40.2877, -74.7123), ("North Providence", 41.8501, -71.4662),
    ("Lower Makefield", 40.2244, -74.8609), ("West Warwick", 41.7061, -71.5221), ("North Attleborough", 41.9841, -71.3323),
    ("South Kingstown", 41.4549, -71.5395), ("Milford MA", 42.1429, -71.5165), ("East Windsor", 40.2682, -74.5410),
    ("Mount Olive", 40.8463, -74.7433), ("Johnston", 41.8310, -71.5412), ("Agawam", 42.0689, -72.6152),
    ("Neptune", 40.2240, -74.0478), ("Ocean", 40.2520, -74.0461), ("North Kingstown", 41.5514, -71.4694),
    ("Wall", 40.1743, -74.0902), ("Horsham", 40.1784, -75.1285), ("Raritan NJ", 40.5042, -74.8949),
    ("Warrington", 40.2493, -75.1341), ("Smithfield RI", 41.9220, -71.5495), ("Lincoln", 41.9529, -71.4664),
    ("Lower Southampton", 40.1508, -75.0026), ("Point Pleasant", 40.0832, -74.0682), ("Webster", 42.0501, -71.8803),
    ("Hopewell NJ", 40.3435, -74.8166), ("Whitemarsh", 40.1221, -75.2166), ("Narragansett", 41.4326, -71.4580),
    ("Barrington", 41.7408, -71.3085), ("Asbury Park", 40.2204, -74.0121), ("Middletown RI", 41.5457, -71.2914),
    ("East Longmeadow", 42.0649, -72.5129), ("Northbridge", 42.1145, -71.6544), ("Readington", 40.5687, -74.7377),
    ("Burrillville", 41.9700, -71.6978), ("Bellingham", 42.0869, -71.4746), ("Longmeadow", 42.0504, -72.5825),
    ("Robbinsville", 40.2163, -74.6198), ("Upper Southampton", 40.1716, -75.0387), ("Suffield", 41.9817, -72.6507),
    ("Wilbraham", 42.1223, -72.4313), ("Phillipsburg", 40.6916, -75.1953), ("Seekonk", 41.8084, -71.3370),
    ("East Greenwich", 41.6604, -71.4559), ("Oxford MA", 42.1170, -71.8644), ("Charlton", 42.1341, -71.9698),
    ("Medway", 42.1418, -71.3967), ("Ulster", 41.9627, -73.9899), ("Uxbridge", 42.0768, -71.6298),
    ("Windsor Locks", 41.9312, -72.6314), ("Dudley", 42.0451, -71.8983), ("Bordentown", 40.1481, -74.6946),
    ("Stafford", 41.9852, -72.2896), ("Florence", 40.1028, -74.7915), ("Granby", 41.9538, -72.7893),
    ("North Smithfield", 41.9668, -71.5495), ("Wrentham", 42.0668, -71.3281), ("Somers CT", 41.9856, -72.4474),
    ("Norfolk", 42.1195, -71.3251), ("Millstone NJ", 40.2024, -74.4080), ("Scituate", 41.7851, -71.6110),
    ("Hackettstown", 40.8539, -74.8293), ("Glocester", 41.9104, -71.7176), ("Plainville MA", 42.0040, -71.3358),
    ("Sturbridge", 42.1084, -72.0808), ("Bristol PA", 40.0954, -74.8577), ("Morrisville", 40.2082, -74.7755),
    ("Burlington NJ", 40.0712, -74.8649), ("Southwick", 42.0548, -72.7704), ("Blackstone", 42.0178, -71.5411),
    ("Thompson", 41.9587, -71.8626), ("Newton", 41.0583, -74.7531), ("Woodstock CT", 41.9484, -71.9741),
    ("Doylestown", 40.3100, -75.1305), ("Upper Makefield", 40.2940, -74.9172), ("Monson", 42.1031, -72.3189),
    ("Lopatcong", 40.7133, -75.1602), ("Glenside", 40.1002, -75.1539), ("Richmond", 41.4998, -71.6603),
    ("Hatboro", 40.1773, -75.1062), ("Winsted", 41.9212, -73.0601), ("Putnam", 41.9153, -71.9093),
    ("Upper Freehold", 40.1376, -74.4940), ("Washington NJ", 40.7585, -74.9795), ("Ambler", 40.1545, -75.2222),
    ("Exeter", 41.5775, -71.5377), ("West Greenwich", 41.6226, -71.6658), ("Hopedale", 42.1301, -71.5406),
    ("Andover NJ", 41.0156, -74.7298), ("Stroudsburg", 40.9864, -75.1947), ("Jamestown", 41.4970, -71.3673),
    ("Bangor", 40.8658, -75.2064), ("East Granby", 41.9418, -72.7275), ("Hampton NJ", 41.0921, -74.7801),
    ("Honesdale", 41.5771, -75.2580), ("Point Pleasant Beach", 40.0919, -74.0482), ("Jenkintown", 40.0960, -75.1257),
    ("Flemington", 40.5131, -74.8591), ("East Amwell", 40.4432, -74.8143), ("West Amwell", 40.3990, -74.9076),
    ("Lambertville", 40.3656, -74.9454), ("North Canaan", 42.0270, -73.3295), ("Rhinebeck", 41.9268, -73.9128),
    ("Matamoras", 41.3687, -74.7002), ("Newtown PA", 40.2294, -74.9365), ("Charlestown", 41.3832, -71.6417),
    ("New Shoreham", 41.1722, -71.5573), ("Bryn Athyn", 40.1333, -75.0619), ("Milford PA", 41.3221, -74.8033),
    ("Millerton", 41.9538, -73.5105), ("Weldon PA", 40.1066, -75.1479), ("Red Hook NY", 41.9951, -73.8755),
    ("Liberty", 41.8012, -74.7466), ("Saugerties", 42.0776, -73.9529), ("East Windsor CT", 41.9156, -72.6130),
    ("Buckingham", 40.3235, -75.0604), ("Montgomeryville", 40.2473, -75.2438), ("Staffordville", 41.9934, -72.2595),
    ("Croydon", 40.0873, -74.9035), ("East Stroudsburg", 40.9995, -75.1813), ("Budd Lake", 40.8711, -74.7342),
    ("Sutton", 42.1499, -71.7630), ("Douglas", 42.0532, -71.7398), ("Solebury", 40.3807, -75.0082),
    ("Delaware", 41.1609, -74.9093), ("Mansfield NJ", 40.0912, -74.7138), ("Edgewater Park NJ", 40.0682, -74.9007),
    ("North Hanover", 40.0826, -74.5853), ("Wilson", 40.6840, -75.2418), ("Twin Rivers", 40.2640, -74.4913),
    ("Chesterfield NJ", 40.1154, -74.6413), ("Union NJ", 40.6695, -74.9241), ("Mendon", 42.1076, -71.5535),
    ("Kingston RI", 41.4801, -71.5227), ("Blairstown", 40.9832, -74.9603), ("Belmar", 40.1784, -74.0218),
    ("Manasquan", 40.1262, -74.0493), ("Bedminster PA", 40.4261, -75.1789), ("Allamuchy", 40.9218, -74.8102),
    ("Holland NJ", 40.5720, -75.1655), ("Hightstown", 40.2696, -74.5232), ("Lackawaxen", 41.4821, -74.9865),
    ("Neptune City", 40.2001, -74.0279), ("Hampden", 42.0641, -72.4137), ("Spring Lake Heights", 40.1532, -74.0439),
    ("Brielle", 40.1079, -74.0565), ("Bradley Beach", 40.2023, -74.0121), ("Bethel NY", 41.6833, -74.8711),
    ("Blooming Grove", 41.3705, -75.1544), ("Stillwater", 41.0359, -74.8782), ("Tinicum", 40.4484, -75.1077),
    ("Washington Crossing", 40.2934, -74.8704), ("Chalfont", 40.2870, -75.2088), ("Spring House", 40.1854, -75.2277),
    ("Montague", 41.3031, -74.7935), ("High Bridge", 40.6670, -74.8957), ("Stanhope", 40.9029, -74.7091),
    ("Pen Argyl", 40.8687, -75.2549), ("Barkhamsted", 41.9293, -72.9140), ("Livingston NY", 42.1420, -73.7785),
    ("Brimfield", 42.1224, -72.2003), ("Spring Lake", 40.1535, -74.0294), ("Fredon", 41.0393, -74.8088),
    ("Hurley", 41.9245, -74.0624), ("Rockland", 41.9454, -74.9129), ("Sheffield", 42.1105, -73.3533),
    ("Knowlton", 40.9304, -75.0280), ("Millville", 42.0279, -71.5807), ("Shandaken", 42.1201, -74.3951),
    ("Harmony", 40.7468, -75.1374), ("Wrightstown", 40.2668, -74.9832), ("East Douglas", 42.0724, -71.7133),
    ("Belvidere", 40.8299, -75.0783), ("Pennington", 40.3281, -74.7910), ("Beverly", 40.0654, -74.9191),
    ("Oxford NJ", 40.8032, -74.9896), ("Clinton NJ", 40.6363, -74.9117), ("Lincoln Park NY", 41.9508, -73.9941),
    ("Yardley", 40.2425, -74.8390), ("Lake Katrine", 41.9856, -73.9882), ("Holland MA", 42.0658, -72.1608),
    ("Penndel", 40.1521, -74.9166), ("Alpha", 40.6670, -75.1574), ("Shohola", 41.4732, -74.9162),
    ("New Egypt", 40.0676, -74.5307), ("Tullytown", 40.1393, -74.8146), ("Milan", 41.9534, -73.7921),
    ("Dublin", 40.3716, -75.2016), ("Avon-by-the-Sea", 40.1923, -74.0160), ("Clermont", 42.0853, -73.8262),
    ("Glasco", 42.0439, -73.9477), ("Glen Gardner", 40.6968, -74.9407), ("Hope", 40.9112, -74.9674),
    ("Langhorne", 40.1762, -74.9202), ("Germantown NY", 42.1345, -73.8918), ("West Hurley", 41.9982, -74.1009),
    ("Hartland", 41.9962, -72.9795), ("Allentown NJ", 40.1779, -74.5835), ("Wales", 42.0727, -72.2206),
    ("Lebanon NJ", 40.6418, -74.8360), ("Long Valley", 40.7859, -74.7802), ("Sea Girt", 40.1321, -74.0346),
    ("Roseto", 40.8807, -75.2146), ("Hardwick", 41.0545, -74.9321), ("Hope Valley", 41.5076, -71.7162),
    ("Norfolk CT", 41.9900, -73.1991), ("Farmingdale NJ", 40.1965, -74.1685), ("Granville", 42.0671, -72.8612),
    ("New Marlborough", 42.1224, -73.2309), ("Ancram", 42.0505, -73.6363), ("Tusten", 41.5554, -75.0191),
    ("Dyberry", 41.6365, -75.2591), ("Frenchtown", 40.5264, -75.0616), ("Cochecton", 41.7059, -75.0604),
    ("Colebrook", 41.9895, -73.0959), ("Durham PA", 40.5756, -75.2233), ("Hawley", 41.4759, -75.1821),
    ("Taghkanic", 42.1423, -73.6766), ("Milford NJ", 40.5687, -75.0946), ("Tatamy", 40.7418, -75.2560),
    ("Shokan", 41.9734, -74.2121), ("Slocum", 41.5307, -71.5162), ("Livingston Manor", 41.9004, -74.8282),
    ("Califon", 40.7195, -74.8357), ("Bay Head", 40.0718, -74.0543), ("Deal", 40.2432, -74.0007),
    ("Zena", 42.0168, -74.0763), ("East Bangor", 40.8795, -75.1838), ("Tivoli", 42.0585, -73.9089),
    ("Sparrow Bush", 41.4001, -74.7232), ("Ruby", 42.0183, -74.0150), ("Roosevelt NJ", 40.2201, -74.4732),
    ("Bloomsbury", 40.6540, -75.0866), ("Interlaken", 40.2334, -74.0157), ("Hulmeville", 40.1432, -74.9110),
    ("Riegelsville", 40.5943, -75.1952), ("Branchville NJ", 41.1464, -74.7524), ("Smallwood", 41.6606, -74.8136),
    ("Delaware Water Gap", 40.9845, -75.1440), ("Ivyland", 40.2079, -75.0727), ("Union CT", 41.9911, -72.1578),
    ("Fieldsboro", 40.1365, -74.7288), ("Portland PA", 40.9222, -75.0980), ("Stockton", 40.4059, -74.9774),
    ("Falls Village", 41.9549, -73.3644), ("Margaretville", 42.1478, -74.6492), ("Roscoe", 41.9332, -74.9134),
    ("Downsville", 42.0809, -74.9953), ("Rhinecliff", 41.9195, -73.9512), ("Narrowsburg", 41.6085, -75.0607),
    ("Swan Lake", 41.7507, -74.7792), ("Jeffersonville", 41.7809, -74.9335), ("Glendon", 40.6662, -75.2360),
    ("Kauneonga Lake", 41.6907, -74.8361), ("Great Meadows", 40.8709, -74.9121), ("Lake Huntington", 41.6823, -74.9943),
    ("East Kingston", 41.9540, -73.9681), ("Phoenicia", 42.0834, -74.3143), ("Eldred", 41.5271, -74.8842),
    ("White Lake", 41.6733, -74.8311), ("Callicoon", 41.7674, -75.0563), ("Copake Falls", 42.1203, -73.5240),
    ("Hortonville", 41.7644, -75.0306), ("Hankins", 41.8143, -75.0866), ("Stockertown", 40.7545, -75.2616),
    ("Sergeantsville", 40.4461, -74.9441), ("Lahaska", 40.3465, -75.0312), ("Wyndmoor", 40.0813, -75.1894),
    ("Roslyn Heights", 40.0996, -75.1798), ("Plumsteadville", 40.3873, -75.1466), ("Long Eddy", 41.8509, -75.1335),
    ("Oreland", 40.1172, -75.1837), ("Arlington Heights", 40.9901, -75.2163), ("Saw Creek", 41.1126, -75.0507),
    ("Barren Hill", 40.0873, -75.2628), ("Fort Washington", 40.1378, -75.2118), ("Jamison", 40.2548, -75.0893),
    ("Maple Glen", 40.1796, -75.1822), ("Willow Grove", 40.1440, -75.1157), ("Marshalls Creek", 41.0430, -75.1274),
    ("Hemlock Farms", 41.3267, -75.0373), ("Flourtown", 40.1029, -75.2128), ("Martins Creek", 40.7834, -75.1863),
    ("Palmer Heights", 40.6899, -75.2647), ("Fountainville", 40.3412, -75.1512), ("Richboro", 40.2151, -75.0107),
    ("Beach Lake", 41.6017, -75.1501), ("Equinunk", 41.8556, -75.2264), ("Mechanicsville", 41.9401, -71.8937),
    ("West Shokan", 41.9673, -74.2871), ("Mapleville", 41.9482, -71.6487), ("Manville RI", 41.9698, -71.4737),
    ("Greenville RI", 41.8712, -71.5520), ("Hazardville", 41.9868, -72.5415), ("Yulan", 41.5228, -74.9332),
    ("Lake Como", 40.1709, -74.0274), ("Point Judith", 41.3654, -71.4867), ("Carolina", 41.4639, -71.6616),
    ("Annandale", 40.6409, -74.8813), ("Quakertown", 40.5657, -74.9416), ("Sunrise Lake", 41.3096, -74.9671),
    ("Linwood", 42.0973, -71.6448), ("West Stafford", 41.9700, -72.3550), ("Ashley Falls", 42.0562, -73.3350),
    ("Feeding Hills", 42.0672, -72.6786), ("Chopmist", 41.8254, -71.6703), ("Wood River Junction", 41.4362, -71.6945),
    ("North Scituate", 41.8318, -71.5873), ("Boiceville", 42.0055, -74.2665), ("Ringoes", 40.4289, -74.8675),
    ("Wakefield RI", 41.4373, -71.5014), ("Rondout", 41.9206, -73.9858), ("Shaker Pines", 42.0286, -72.5375),
    ("Olivebridge", 41.9281, -74.2154), ("Lonsdale", 41.9073, -71.4038), ("Green Hill", 41.3678, -71.5950),
    ("Quarryville NY", 42.1198, -73.9869), ("Wickford", 41.5712, -71.4524), ("Hainesville", 41.2519, -74.8030),
    ("Chepachet", 41.9151, -71.6715), ("East Canaan", 42.0135, -73.2840), ("Warehouse Point", 41.9293, -72.6181),
    ("Gold Key Lake", 41.3060, -74.9386), ("North Thompsonville", 42.0132, -72.5927), ("South Woodstock", 41.9390, -71.9595),
    ("Malden", 42.0954, -73.9345), ("Elizaville", 42.0510, -73.7935), ("Forestdale", 41.9945, -71.5634),
    ("Clayville", 41.7779, -71.6756), ("Diamond Hill", 41.9882, -71.4121), ("Edgely", 40.1288, -74.8342),
    ("Birchwood Lakes", 41.2546, -74.9187), ("Riverton", 41.9631, -73.0172), ("Crystal Lake", 41.9318, -72.3785),
    ("Salisbury", 41.9834, -73.4212), ("Albion", 41.9515, -71.4537), ("Hope RI", 41.7334, -71.5626),
    ("Youngsville", 41.8054, -74.8895), ("Jerusalem", 41.3771, -71.5162), ("Wyoming", 41.5153, -71.7018),
    ("Fiskeville", 41.7343, -71.5481), ("Lakeville", 41.9645, -73.4401), ("Quinebaug", 42.0237, -71.9498),
    ("Cowesett", 41.6825, -71.4516), ("West Granby", 41.9564, -72.8426), ("Fallsington", 40.1874, -74.8187),
    ("Three Bridges", 40.5197, -74.7999), ("North Woodstock", 41.9904, -71.9970), ("Saylesville", 41.8987, -71.4131),
    ("Beattystown", 40.8132, -74.8429), ("Cornwells Heights", 40.0768, -74.9488), ("McKnight", 42.1123, -72.5709),
    ("Greeley", 41.4196, -74.9951), ("Callicoon Center", 41.8382, -74.9467), ("Pascoag", 41.9557, -71.7023),
    ("Pine Ridge", 41.1312, -74.9896), ("Mount Tremper", 42.0449, -74.2754), ("Ashton", 41.9390, -71.4306),
    ("West Copake", 42.0946, -73.5818), ("Mount Marion", 42.0387, -73.9865), ("Kenyon", 41.4470, -71.6256),
    ("Alton", 41.4376, -71.7173), ("Oldwick", 40.6725, -74.7495), ("North Grosvenordale", 41.9857, -71.8987),
    ("Anthony", 41.6951, -71.5492), ("Snug Harbor", 41.3890, -71.5201), ("Wickford Junction", 41.5793, -71.4917),
    ("West Kingston", 41.4831, -71.5518), ("Rumford", 41.8454, -71.3520), ("East Woodstock", 41.9836, -71.9776),
    ("Ashokan", 41.9756, -74.1968), ("Slatersville", 42.0004, -71.5798), ("Saunderstown", 41.5079, -71.4245),
    ("Roebling", 40.1159, -74.7864), ("East Hartland", 41.9988, -72.9051), ("Layton", 41.2163, -74.8231),
    ("North Branch", 41.8068, -74.9918), ("Trevose", 40.1393, -74.9810), ("Newportville", 40.1237, -74.8999),
    ("Pawtuxet", 41.7652, -71.3906), ("Charlton City", 42.1456, -71.9882), ("Copake", 42.1036, -73.5497),
    ("Lanesville", 42.1281, -74.2645), ("Peacedale", 41.4512, -71.4987), ("Hebronville", 41.9034, -71.3199),
    ("Shannock", 41.4484, -71.6367), ("Connelly", 41.9101, -73.9912), ("Attleboro Falls", 41.9708, -71.3132),
    ("Arkville", 42.1479, -74.6193), ("Quonochontaug", 41.3357, -71.7084), ("North Seekonk", 41.8891, -71.3323),
    ("West Suffield", 41.9915, -72.7014), ("Union Village", 41.9912, -71.5392), ("Broad Brook", 41.9148, -72.5459),
    ("Crompton", 41.6848, -71.5137), ("Congamond", 42.0197, -72.7700), ("Harrisville", 41.9657, -71.6745),
    ("Pine Plains", 41.9797, -73.6563), ("Walker Lake", 41.4190, -74.9189), ("Matunuck", 41.3784, -71.5459),
    ("Neshanic Station", 40.5081, -74.7300), ("Davisville", 41.6134, -71.4751), ("South Foster", 41.8229, -71.7037),
    ("Woodstock NY", 42.0411, -74.1182), ("Penn Estates", 41.0376, -75.2395), ("Stockade District", 41.9340, -74.0205),
    ("Lake Chaffee", 41.9389, -72.1960), ("Lake Bungee", 41.9542, -72.0652), ("Foxmoor", 40.2335, -74.6309),
    ("Millrift", 41.4089, -74.7431), ("Potowomut", 41.6450, -71.4509), ("Tiogue", 41.6834, -71.5597),
    ("Far Northeast Philadelphia", 40.1026, -75.0288), ("Hilltown PA", 40.3422, -75.2554), ("Ramtown", 40.1209, -74.1438),
    ("Sandisfield", 42.1116, -73.1400), ("Copake Lake", 42.1393, -73.5823), ("Denning", 41.9509, -74.4890),
    ("Tolland MA", 42.0815, -73.0123), ("Pine Hill", 42.1334, -74.4793), ("Port Murray", 40.7857, -74.9160),
    ("Hardenburgh", 42.0009, -74.6652), ("Upper Red Hook", 42.0298, -73.8446), ("Mount Washington", 42.0996, -73.4540),
    ("Barrytown", 41.9999, -73.9248), ("South Milford", 42.1029, -71.5042), ("Boyds Mills", 41.6406, -75.1402),
    ("Laurella", 41.5937, -75.2091), ("Stier", 40.8982, -75.1530), ("Harrow", 40.4912, -75.1743),
    ("Readburn", 42.0112, -75.1741), ("Centerville NY", 42.0151, -75.1318), ("Hemlock Glen", 40.9807, -75.0405),
    ("New Village", 40.7173, -75.0824), ("Pineville", 40.2962, -75.0057), ("Fishs Eddy", 41.9637, -75.1749),
    ("Walnut Hill", 40.0971, -75.0780), ("Roemersville", 41.2848, -75.2493), ("Indian Orchard", 41.5473, -75.2135),
    ("Smithtown PA", 40.4626, -75.0715), ("Fallsdale", 41.6784, -75.1543), ("Pattenburg", 40.6362, -75.0163),
    ("Raven Rock", 40.4109, -75.0332), ("Mount Pleasant", 40.9668, -75.0760), ("Pine Flats", 41.2406, -75.1018),
    ("Carpentersville", 40.6359, -75.1885), ("Delaware NJ", 40.8929, -75.0646), ("Pleasant Valley NY", 41.8262, -75.0254),
    ("Five Points", 40.1315, -75.2663), ("Summerfield", 40.7876, -75.0430), ("Barbertown", 40.4854, -75.0271),
    ("Richmond PA", 40.8457, -75.1424), ("Conklin Hill", 41.7373, -75.0829), ("Peas Eddy", 41.9459, -75.2310),
    ("Wangaum", 41.4943, -75.2366), ("Elk Brook", 41.9743, -75.0549), ("Pine Mill", 41.7859, -75.2427),
    ("Tradesville", 40.2709, -75.1630), ("Calno", 41.0562, -75.0052), ("Apex", 42.0673, -75.2491),
    ("Rileyville", 41.7157, -75.2291), ("Valley", 40.6673, -75.0321), ("Rowland", 41.4712, -75.0421),
    ("Uswick", 41.4506, -75.2474), ("Rushland", 40.2577, -75.0305), ("Wismer Post Office", 40.4083, -75.1023),
    ("Galilee", 41.7351, -75.1396), ("Shinhopple", 42.0387, -75.0677), ("East Berlin PA", 41.5915, -75.0960),
    ("Paupack", 41.3962, -75.1963), ("Gwynedd Heights", 40.2051, -75.2621), ("Foul Rift", 40.8023, -75.0977),
    ("Hughesville", 40.6220, -75.1557), ("Asbury", 40.6959, -75.0102), ("Spring Mills", 40.5943, -75.1166),
    ("Priceville", 41.8106, -75.1932), ("Beerston", 42.1254, -75.1627), ("Weisel", 40.4273, -75.2563),
    ("Skytop", 41.2280, -75.2385), ("Buck Hill Falls", 41.1879, -75.2657), ("Shawnee on Delaware", 41.0123, -75.1107),
    ("Promised Land", 41.3095, -75.2102), ("Bridgeville NJ", 40.8368, -75.0260), ("Mount Pleasant NJ", 40.5801, -75.0499),
    ("Kesslersville", 40.7870, -75.2430), ("Trewigtown", 40.2773, -75.2602), ("Montana", 40.7651, -75.0674),
    ("Germantown PA", 41.4193, -75.0721), ("Bohemia PA", 41.4970, -75.0674), ("Corbett", 42.0435, -75.0219),
    ("Palmyra", 40.5615, -75.0152), ("Little York", 40.6112, -75.0760), ("Ferndale", 40.5336, -75.1788),
    ("Bennetts Corner", 40.2898, -75.1004), ("Abrahamsville", 41.7643, -75.1235), ("Stouts", 40.6062, -75.2443),
    ("Westcolang", 41.5114, -75.0061), ("Sandyville", 41.1431, -75.0355), ("Girdland", 41.6820, -75.2027),
    ("Mount Pleasant PA", 40.8065, -75.1552), ("East Cochecton", 41.7154, -75.0157), ("Peakville", 41.9806, -75.0968),
    ("Tanglewood Estate", 41.3676, -75.2413), ("Brownings", 40.9526, -75.1132), ("Landisville", 40.3493, -75.1132),
    ("Dillontown", 41.8687, -75.2663), ("Lava", 41.6168, -75.0191), ("Methol", 41.9195, -75.0118),
    ("Torrey", 41.6329, -75.1921), ("Kerryville", 42.0279, -75.2385), ("Forest Lake Park", 41.5365, -75.0949),
    ("Baptistown", 40.5218, -75.0060), ("French Woods", 41.9212, -75.1860), ("Kennedys", 40.6482, -75.1274),
    ("Pecks Pond", 41.2831, -75.0921), ("Rasleytown", 40.8148, -75.2660), ("Cottageville", 40.3768, -75.0788),
    ("Rock Valley", 41.8895, -75.0843), ("Stewartsville", 40.6937, -75.1110), ("Gallows Hill", 40.5307, -75.2218),
    ("Rock Rift", 42.0923, -75.1918), ("Broadway", 40.7320, -75.0516), ("Clay Ridge", 40.5026, -75.1155),
    ("Cadosia", 41.9759, -75.2668), ("Rutledgedale", 41.7104, -75.1788), ("Manunka Chunk", 40.8615, -75.0482),
    ("Eureka", 40.2446, -75.1921), ("Tyler Hill", 41.6951, -75.1079), ("Kimble", 41.4684, -75.1216),
    ("Henryville", 41.0937, -75.2413), ("Pea Brook", 41.8945, -75.1479), ("Lords Valley", 41.3676, -75.0624),
    ("Huntsville", 41.9448, -73.3126), ("Butler Park", 40.7518, -74.9310), ("Anthony NJ", 40.7484, -74.8813),
    ("Edgewood NY", 42.1404, -74.2124), ("Anderson", 41.9031, -74.7068), ("Ranch Lands", 41.1645, -74.9521),
    ("Golf View Manor", 40.2807, -74.5913), ("West Sutton", 42.1140, -71.7995), ("Spaulding Furnace", 42.0279, -73.6948),
    ("Ancramdale", 42.0181, -73.5912), ("Pondville", 42.0904, -71.2906), ("Hutchinson Mills", 40.2457, -74.7085),
    ("Hosmer Corner", 42.0645, -72.7245), ("Maryland", 40.1529, -74.3776), ("Sixteen Acres", 42.1163, -72.4995),
    ("Daisy", 42.0559, -74.0876), ("Snydertown", 40.3987, -74.8338), ("Centerville NJ", 40.5384, -74.7541),
    ("Hensfoot", 40.6295, -74.9691), ("Huntsville NJ", 40.9804, -74.7754), ("Zion", 40.4407, -74.7385),
    ("Stanton", 40.5751, -74.8377), ("Boston Corner", 42.0529, -73.5212), ("Cranberry Lake", 40.9543, -74.7466),
    ("Carsons Mills", 40.2171, -74.5599), ("Imlaystown", 40.1676, -74.5152), ("Sheldonville", 42.0348, -71.3870),
    ("Kalarama", 40.9655, -74.9936), ("Ellisdale", 40.1318, -74.5840), ("Rainbow", 41.9180, -72.6926),
    ("Shepardville", 42.0232, -71.3084), ("Cardinal Heights", 42.0612, -71.9315), ("Belle Ayr", 42.0720, -74.6093),
    ("Pine Brook NJ", 40.2807, -74.0954), ("Pond Eddy", 41.4312, -74.8229), ("Mount Riga", 41.9948, -73.5146),
    ("Bennetts Mills", 40.1290, -74.2751), ("Newieden", 41.5879, -74.9893), ("Normanook", 41.1868, -74.8024),
    ("Oakland Mills", 40.2332, -74.3443), ("Camp Spruce Hill", 42.0437, -73.0246), ("Bartley", 40.8226, -74.7182),
    ("Tasseltop", 42.0223, -71.7190), ("Baird Four Corners", 42.1209, -72.9315), ("Branch", 41.9943, -74.4702),
    ("Parker", 40.7584, -74.7582), ("Jerseyville", 40.2393, -74.2293), ("Ross Corner", 41.1202, -74.7124),
    ("McCartys Corner", 41.2918, -74.8629), ("Kenoza Lake", 41.7333, -74.9494), ("Adamsdale", 41.9279, -71.3703),
    ("Pleasant Run", 40.5615, -74.7929), ("Maxim", 40.1529, -74.1815), ("Fairfield NJ", 40.2051, -74.2135),
    ("Rakeville", 42.0257, -71.4648), ("Mount Bethel", 40.8262, -74.9013), ("Five Points NJ", 41.0862, -74.8577),
    ("Amostown", 42.1261, -72.6597), ("Allaire Village", 40.1572, -74.1259), ("Mountainville", 40.6907, -74.8116),
    ("Johnsonburg", 40.9645, -74.8785), ("Tilghmans Corner", 40.0607, -74.6321), ("Saint Leonard", 40.2015, -74.9588),
    ("Squirrels Corners", 41.5995, -74.7496), ("Lower Fairmount", 40.7059, -74.7749), ("Lapla", 41.9190, -74.1357),
    ("West Saugerties", 42.1126, -74.0482), ("Cooks Falls", 41.9479, -74.9804), ("Flatbrookville", 41.1004, -74.9635),
    ("Handsome Eddy", 41.4429, -74.8907), ("Grantville", 41.9512, -73.1565), ("Jacksons Mills", 40.1479, -74.3240),
    ("West Walpole", 42.1370, -71.2870), ("Twin Lakes", 42.0184, -73.3868), ("Matthews", 40.1571, -74.2574),
    ("Lafayetteville", 41.9581, -73.7462), ("Asbury NY", 42.1412, -73.9579), ("Collingwood Park", 40.2223, -74.1338),
    ("Cooleys Corner", 40.2148, -74.5163), ("Odell", 41.6795, -74.9174), ("Dunraven", 42.1343, -74.6971),
    ("Brodhead", 41.9437, -74.2574), ("Shandelee", 41.8790, -74.8713), ("Oliverea", 42.0654, -74.4602),
    ("Dingley Dell", 42.1190, -72.2579), ("Locktown", 40.4848, -74.9699), ("Mill Brook CT", 41.9634, -73.1196),
    ("Edgemere PA", 41.2565, -74.9835), ("Naughright", 40.7968, -74.7457), ("West Granville", 42.0773, -72.9434),
    ("Pottersville", 40.7137, -74.7218), ("Hubbard Corner", 42.0437, -72.6356), ("Baptist Village", 42.0473, -72.4704),
    ("North Colebrook", 42.0176, -73.1148), ("Mill River", 42.1140, -73.2676), ("Loveland", 42.0326, -71.8395),
    ("Frost Valley", 41.9870, -74.5104), ("Vining Hill", 42.0312, -72.8051), ("Hurd Settlement", 41.7276, -74.8824),
    ("East Forest Park", 42.0973, -72.5370), ("Yardville", 40.1812, -74.6643), ("Snyderville", 42.0845, -73.7660),
    ("Willowemoc", 41.9190, -74.6724), ("Joscelyn", 41.9537, -74.8604), ("Barkhamsted Center", 41.9290, -72.9665),
    ("Halfway House", 42.0620, -71.6703), ("Fish Creek", 42.0620, -74.0129), ("Turkey Cobble", 41.9290, -73.1926),
    ("Morgan Hill", 41.9556, -74.1104), ("New Boston", 42.0937, -73.0759), ("Grooville", 41.9426, -74.7674),
    ("Glenco Mills", 42.1495, -73.7407), ("Twin Lakes PA", 41.3895, -74.8971), ("Scrappy Corner", 40.7620, -74.8482),
    ("Peekamoose", 41.9279, -74.3793), ("Tylertown", 41.6268, -74.9488), ("Klinesville", 40.5417, -74.8813),
    ("Woodland", 42.0531, -74.3318), ("South Sandisfield", 42.0684, -73.1596), ("Wild Acres", 41.2098, -74.9371),
    ("Five Points CT", 41.9957, -72.7954), ("Reeder", 40.3534, -74.9807), ("Rock City", 41.9704, -73.8210),
    ("West Dudley", 42.0487, -71.9829), ("Grant Mills", 42.0843, -74.6804), ("Brushwood", 42.1029, -71.4292),
    ("Beaverkill", 41.9815, -74.8354), ("Shady", 42.0665, -74.1593), ("Reevytown", 40.2407, -74.1049),
    ("Lower Beechwood", 41.7581, -74.9832), ("Siloam", 40.1862, -74.3479), ("Northeast Center", 41.9318, -73.5340),
    ("Bushville NY", 41.7151, -74.7460), ("Eldridge Park", 40.2654, -74.7449), ("Saxton Falls", 40.8898, -74.7960),
    ("Stony Hollow", 41.9720, -74.0799), ("Burkesville", 40.1607, -74.4210), ("Mapledale", 42.1109, -74.5629),
    ("Blanchardville", 42.1459, -72.3037), ("Tennent", 40.2796, -74.3343), ("Woodmere", 40.0882, -74.3207),
    ("White Sulphur Springs", 41.7988, -74.8305), ("Canaan Valley", 42.0406, -73.2568), ("Woodair Estates", 40.0884, -74.3996),
    ("Lewbeach", 42.0048, -74.7849), ("Joyceville", 42.0487, -73.4257), ("Hartwood Club", 41.5043, -74.7243),
    ("Manchaug", 42.0945, -71.7476), ("Red Valley", 40.1618, -74.4704), ("Petersburg", 40.8795, -74.8577),
    ("East Brimfield", 42.1112, -72.1484), ("State Line", 42.0320, -72.3220), ("Franklin Grove", 41.0312, -74.9568),
    ("Pumpkin Hollow", 42.1281, -73.6193), ("Cushetunk", 40.6223, -74.7907), ("Polhemustown", 40.1507, -74.5477),
    ("Clarksburg", 40.1887, -74.4407), ("Riviera Beach", 40.0979, -74.1001), ("The Cedars", 41.9323, -73.4551),
    ("Mashapaug", 42.0273, -72.1381), ("Marksboro", 40.9884, -74.9074), ("Saint Josephs", 41.5901, -74.7102),
    ("Mount Rose", 40.3693, -74.7390), ("Lime Rock", 41.9337, -73.3893), ("Maplewood NY", 41.6695, -74.7396),
    ("Pocono Mountain Woodland Lakes", 41.3223, -74.8879), ("Pulvers Corners", 41.9768, -73.5846), ("Jackson Corners", 42.0171, -73.7440),
    ("Parksville", 41.8555, -74.7595), ("Forestburg", 41.5501, -74.7513), ("Glenmoore", 40.3682, -74.7841),
    ("Platte Clove Bruderhof", 42.1368, -74.0887), ("Post Corner", 40.2829, -74.6371), ("Fosterdale", 41.7077, -74.9720),
    ("Mohican Lake", 41.5181, -74.8179), ("Jockey Hill", 41.9881, -74.0499), ("West Taghkanic", 42.1240, -73.7207),
    ("Hornerstown", 40.1062, -74.5140), ("Waterloo", 40.9152, -74.7560), ("Huntsburg", 40.9973, -74.8377),
    ("Woodruff", 40.0604, -74.4621), ("Hacklebarney", 40.7670, -74.7204), ("Ebenezer", 40.9548, -74.9296),
    ("Blawenburg", 40.4076, -74.7027), ("Shohola Falls", 41.3909, -74.9660), ("Willow", 42.0765, -74.2279),
    ("Quaddick", 41.9384, -71.8206), ("Claryville", 41.9184, -74.5724), ("Four Corners", 41.2882, -74.7627),
    ("Attlebury", 41.9171, -73.6679), ("Cahoonzie", 41.4501, -74.7121), ("Viewmonte", 42.0987, -73.8740),
    ("Carroll Corners", 41.9265, -72.7651), ("Tennanah Lake", 41.8951, -74.9766), ("Stephensburg", 40.7932, -74.8729),
    ("Rosedale NJ", 40.3382, -74.7218), ("Crandon Lakes", 41.1243, -74.8399), ("Pine Grove", 41.9998, -73.3546),
    ("Bunnvale", 40.7018, -74.8832), ("Frenchtown PA", 41.3509, -74.9216), ("Sand Brook", 40.4693, -74.9168),
    ("Grand View Estates", 42.0901, -71.8979), ("Whitesville", 40.0682, -74.2718), ("Big Indian", 42.1026, -74.4438),
    ("Turnwood", 42.0243, -74.7090), ("Mundale", 42.1183, -72.8118), ("Wadsworth", 42.0584, -71.4370),
    ("Dingmans Ferry", 41.2201, -74.8713), ("Seager", 42.0618, -74.5446), ("East Springfield", 42.1419, -72.5500),
    ("North Hollow", 42.0340, -72.9301), ("East Thompson", 42.0090, -71.8087), ("Gary Corner", 40.5307, -74.9207),
    ("Wittenberg", 42.0251, -74.1957), ("Eighmyville", 41.9439, -73.8570), ("Newport NJ", 40.7251, -74.9091),
    ("Bairdsville", 40.2420, -74.3840), ("Shea Corner", 42.0418, -72.7002), ("Black Lake ny", 41.6454, -74.8618),
    ("Upper Mongaup", 41.4576, -74.7649), ("South Quarter", 42.1418, -72.8620), ("Cloverhill", 40.4882, -74.7821),
    ("Windsor NJ", 40.2423, -74.5813), ("Hell's Half Acre", 41.6047, -71.6074), ("Blue Mountain Pines", 40.9023, -75.2424),
    ("Camelot Forest", 41.3867, -75.0182), ("County Square", 41.9336, -71.3004),
))

# Counties there, used when no named place is near: (name, south, north, west, east).
_AREA_BOXES = (
    ("Bucks County", 40.05, 40.61, -75.28, -74.72), ("Northampton County", 40.61, 40.97, -75.28, -75.05),
    ("Monroe County", 40.97, 41.25, -75.28, -75.00), ("Pike County", 41.25, 41.60, -75.28, -74.75),
    ("Wayne County", 41.60, 42.00, -75.28, -75.05), ("Delaware County", 42.00, 42.16, -75.28, -74.55),
    ("Burlington County", 40.05, 40.15, -74.80, -74.45), ("Ocean County", 40.05, 40.17, -74.45, -74.03),
    ("Hunterdon County", 40.35, 40.72, -75.20, -74.72), ("Warren County", 40.60, 41.09, -75.20, -74.77),
    ("Sullivan County", 41.42, 42.00, -75.15, -74.45), ("Ulster County", 41.60, 42.16, -74.78, -73.95),
    ("Greene County", 42.10, 42.16, -74.55, -73.85), ("Columbia County", 41.97, 42.16, -73.93, -73.49),
    ("Berkshire County", 42.04, 42.16, -73.51, -73.06), ("Hampden County", 42.03, 42.16, -73.06, -72.14),
    ("Worcester County", 42.01, 42.16, -72.14, -71.48), ("Norfolk County", 42.01, 42.16, -71.48, -71.28),
)

# Their larger villages of 1830 (each town's people are then brought to its census count).
_EDGE_CENTERS = [{'name': name, 'lat': lat, 'lon': lon, 'pop_1830': people, 'spread_km': 2.5}
                 for name, lat, lon, people in (
    ('Providence', 41.824, -71.413, 16800), ('Pawtucket', 41.879, -71.382, 4000), ('Newport', 41.490, -71.314, 8000),
    ('Bristol RI', 41.677, -71.266, 3000), ('Warren RI', 41.730, -71.282, 1800), ('Woonsocket', 42.003, -71.515, 1500),
    ('Wickford', 41.570, -71.455, 800), ('East Greenwich', 41.660, -71.456, 1000), ('Springfield', 42.102, -72.589, 5000),
    ('Westfield MA', 42.121, -72.749, 1800), ('Southbridge', 42.075, -72.034, 900), ('Uxbridge', 42.077, -71.630, 1000),
    ('Kingston', 41.929, -74.002, 3000), ('Saugerties', 42.077, -73.953, 1200), ('Trenton', 40.220, -74.766, 3900),
    ('Easton', 40.692, -75.210, 3500), ('Phillipsburg', 40.694, -75.190, 500), ('Belvidere', 40.830, -75.077, 600),
    ('Lambertville', 40.366, -74.943, 700), ('New Hope', 40.364, -74.951, 600), ('Doylestown', 40.310, -75.130, 800),
    ('Bristol PA', 40.101, -74.852, 1300), ('Newtown PA', 40.229, -74.937, 700), ('Bordentown', 40.146, -74.712, 1000),
    ('Freehold', 40.260, -74.274, 600), ('Flemington', 40.512, -74.859, 500), ('Stroudsburg', 40.987, -75.195, 500),
    ('Milford PA', 41.322, -74.802, 400), ('Honesdale', 41.577, -75.259, 500), ('Stafford Springs', 41.954, -72.302, 700),
)]

# More places a town may grow around with counterfactual population.
_POPULATION_CENTERS = (
    ("Princeton", 40.3497, -74.6597), ("Trenton", 40.2200, -74.7660), ("Easton", 40.6920, -75.2100),
    ("Doylestown", 40.3100, -75.1300), ("Flemington", 40.5123, -74.8590), ("Somerville", 40.5743, -74.6099),
    ("Freehold", 40.2600, -74.2740), ("Long Branch", 40.3043, -73.9924), ("Asbury Park", 40.2200, -74.0120),
    ("Lakewood", 40.0940, -74.2150), ("Newton", 41.0580, -74.7530), ("Stroudsburg", 40.9870, -75.1950),
    ("Hackettstown", 40.8540, -74.8290), ("Port Jervis", 41.3750, -74.6920), ("Middletown NY", 41.4459, -74.4229),
    ("Newburgh", 41.5030, -74.0100), ("Poughkeepsie", 41.7000, -73.9210), ("Kingston", 41.9290, -74.0020),
    ("Liberty", 41.8012, -74.7466), ("Honesdale", 41.5770, -75.2590), ("Great Barrington", 42.0800, -73.3600),
    ("Torrington", 41.8006, -73.1212), ("Hartford", 41.7640, -72.6850), ("New Britain", 41.6610, -72.7800),
    ("Middletown CT", 41.5620, -72.6510), ("Springfield", 42.1020, -72.5890), ("Westfield MA", 42.1210, -72.7490),
    ("Willimantic", 41.7107, -72.2081), ("Norwich", 41.5240, -72.0760), ("New London", 41.3557, -72.0995),
    ("Westerly", 41.3776, -71.8273), ("Putnam", 41.9151, -71.9090), ("Southbridge", 42.0750, -72.0340),
    ("Woonsocket", 42.0030, -71.5150), ("Providence", 41.8240, -71.4130), ("Newport", 41.4900, -71.3140),
    ("Wakefield RI", 41.4370, -71.5010), ("Southampton", 40.8840, -72.3900),
)


def _load_rules():
    """map_presets_ny_metro_large again, as a module of its own with this map's edges."""
    spec = importlib.util.spec_from_file_location(
        '_ny_metro_region_rules', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'map_presets_ny_metro_large.py'))
    module = importlib.util.module_from_spec(spec)
    module.MAP_ID, module.EXTRA_CELLS, module.POPULATION_BY_YEAR = MAP_ID, EXTRA_CELLS, POPULATION_BY_YEAR
    spec.loader.exec_module(module)
    geography = module._geography
    for part in (module, geography):       # (saved games name some of their functions: found again here)
        for value in vars(part).values():
            if getattr(value, '__module__', None) == spec.name:
                value.__module__ = __name__
    geography.PLACE_NAMES += _WIDE_PLACE_NAMES + _EDGE_PLACE_NAMES
    geography.METRO_SUBURB_POPULATION_CENTERS += _WIDE_CENTERS + _EDGE_CENTERS
    geography.AREA_BOXES += _WIDE_AREA_BOXES + _AREA_BOXES
    geography.POPULATION_CENTERS += _POPULATION_CENTERS
    return module


_rules = _load_rules()
_ADDED = (EXTRA_CELLS[0] - 3, EXTRA_CELLS[1] - 4)       # cells added west and south of map_presets_ny_metro_large's


def is_ny_metro_region_map(*_args, **_kwargs) -> bool:
    """Never guessed from a map's location: only used when chosen by name."""
    return False


def get_ny_metro_region_map_display_name() -> str:
    return MAP_NAME


def initialize_ny_metro_region_population(width: int, height: int, map_center_lat: float = None, map_center_lon: float = None) -> dict:
    """The 1830 population grid: the smaller map's, moved by the cells added (its gaps are filled at
    map load, see population_fill_regions)."""
    moved = {(x + _ADDED[0], y + _ADDED[1]): people for (x, y), people in _rules.NY_METRO_LARGE_INITIAL_POPULATION.items()}
    return {(x, y): people for (x, y), people in moved.items() if x <= width and y <= height and people > 0}


def __getattr__(name: str):
    """Everything else is the smaller map's (get_ny_metro_region_bounds -> get_ny_metro_bounds, ...)."""
    if name.startswith('__') or name == '_rules':
        raise AttributeError(name)
    value = getattr(_rules, name.replace('ny_metro_region', 'ny_metro_large'))
    if callable(value):
        globals()[name] = value   # (asked for very often: found directly from now on)
    return value


def __dir__() -> list:
    """The game finds some hooks (population start and growth) by listing a preset's names."""
    return sorted(set(globals()) | {name for name in dir(_rules) if 'ny_metro_large' not in name})

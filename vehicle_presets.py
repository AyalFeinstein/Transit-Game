from vehicle import Locomotive, Railcar, Ferry, Bus
from game_resource import Coal, Wood, Oil, Electricity, Food, Gasoline, Hydrogen

# Local Passenger Rail Locomotives - Historically Accurate

""" Steam Locomotives """

# Early steam tank locomotives (1820s-1840s) - small local passenger service
rocket_coal = Locomotive(name="Rocket Coal", object_id=0, fuel=Coal(), miles_per_unit=0.08, top_speed=25, average_speed=12, maitnance_costs=30, year_introduced=1829, quality=1, max_cars=3, base_price=250, obselete_by="2-2-2 Coal")

c_2_2_2 = Locomotive(name="2-2-2 Coal", object_id=1, fuel=Coal(), miles_per_unit=0.05, top_speed=45, average_speed=25, maitnance_costs=45, year_introduced=1835, quality=1.5, max_cars=4, base_price=275)
w_2_2_2 = Locomotive(name="2-2-2 Wood", object_id=2, fuel=Wood(), miles_per_unit=0.05, top_speed=45, average_speed=25, maitnance_costs=45, year_introduced=1835, quality=1.5, max_cars=4, base_price=265)
w_2_2_2.marketplace_start_stock = 8   # copies on sale when it first appears

n_0_6_0 = Locomotive(name="0-6-0", object_id=3, fuel=Coal(), miles_per_unit=0.04, top_speed=35, average_speed=20, maitnance_costs=40, year_introduced=1850, quality=1.5, max_cars=4, base_price=287)

asc = Locomotive(name="4-4-0 American Coal", object_id=4, fuel=Coal(), miles_per_unit=0.03, top_speed=60, average_speed=30, maitnance_costs=55, year_introduced=1870, quality=2.0, max_cars=6, base_price=309)
asw = Locomotive(name="4-4-0 American Wood", object_id=4, fuel=Wood(), miles_per_unit=0.03, top_speed=60, average_speed=30, maitnance_costs=55, year_introduced=1870, quality=2.0, max_cars=6, base_price=299)

mast = Locomotive(name="4-8-0 Mastodon", object_id=4, fuel=Coal(), miles_per_unit=0.05, top_speed=80, average_speed=40, maitnance_costs=65, year_introduced=1885, quality=2.2, max_cars=7, base_price=315)

g5 = Locomotive(name="PRR G5", object_id=4, fuel=Coal(), miles_per_unit=0.08, top_speed=85, average_speed=50, maitnance_costs=75, year_introduced=1900, quality=2.4, max_cars=10, base_price=339)

hudson = Locomotive(name="4-6-4 Hudson", object_id=4, fuel=Coal(), miles_per_unit=0.08, top_speed=105, average_speed=55, maitnance_costs=85, year_introduced=1927, quality=2.5, max_cars=11, base_price=380)

atlantic = Locomotive(name="4-4-2 Atlantic", object_id=4, fuel=Coal(), miles_per_unit=0.1, top_speed=110, average_speed=57, maitnance_costs=90, year_introduced=1910, quality=2.7, max_cars=11, base_price=390)

pacific = Locomotive(name="4-6-2 Pacific", object_id=4, fuel=Oil(), miles_per_unit=0.11, top_speed=115, average_speed=60, maitnance_costs=100, year_introduced=1951, quality=2.8, max_cars=12, base_price=419)

# More models
forney = Locomotive(name="2-4-4T Forney", object_id=7, fuel=Coal(), miles_per_unit=0.05, top_speed=50, average_speed=28, maitnance_costs=45, year_introduced=1878, can_have_railcars=True, quality=2.0, max_cars=5, base_price=295)

ten_wheeler = Locomotive(name="4-6-0 Ten-Wheeler", object_id=7, fuel=Coal(), miles_per_unit=0.06, top_speed=82, average_speed=44, maitnance_costs=70, year_introduced=1893, can_have_railcars=True, quality=2.3, max_cars=8, base_price=328)

""" Diesel Locomotives """

boxcab = Locomotive(name="ALCO-GE-IR Boxcab", object_id=7, fuel=Oil(), miles_per_unit=0.3, top_speed=50, average_speed=30, maitnance_costs=30, year_introduced=1925, can_have_railcars=True, quality=2.5, max_cars=3, base_price=270)

ft = Locomotive(name="EMD FT", object_id=7, fuel=Oil(), miles_per_unit=0.8, top_speed=100, average_speed=50, maitnance_costs=60, year_introduced=1939, can_have_railcars=True, quality=5.5, max_cars=7, base_price=305)

gp9 = Locomotive(name="EMD GP9", object_id=7, fuel=Oil(), miles_per_unit=1.0, top_speed=90, average_speed=55, maitnance_costs=95, year_introduced=1954, can_have_railcars=True, quality=6.5, max_cars=8, base_price=342)

ge_u25 = Locomotive(name="GE U25", object_id=7, fuel=Oil(), miles_per_unit=1.2, top_speed=100, average_speed=50, maitnance_costs=90, year_introduced=1960, can_have_railcars=True, quality=7, max_cars=12, base_price=338)

f40ph = Locomotive(name="EMD F40PH", object_id=7, fuel=Oil(), miles_per_unit=1.4, top_speed=140, average_speed=60, maitnance_costs=90, year_introduced=1973, can_have_railcars=True, quality=7.5, max_cars=10, base_price=390)

f59ph = Locomotive(name="EMD F59PH", object_id=7, fuel=Oil(), miles_per_unit=1.5, top_speed=150, average_speed=65, maitnance_costs=100, year_introduced=1988, can_have_railcars=True, quality=8, max_cars=10, base_price=400)

p42 = Locomotive(name="P42 Genesis", object_id=7, fuel=Oil(), miles_per_unit=1.7, top_speed=170, average_speed=75, maitnance_costs=130, year_introduced=1994, can_have_railcars=True, quality=8.5, max_cars=10, base_price=440)

mp36phi = Locomotive(name="MP36PHI", object_id=7, fuel=Oil(), miles_per_unit=1.8, top_speed=175, average_speed=78, maitnance_costs=115, year_introduced=2003, can_have_railcars=True, quality=9, max_cars=11, base_price=460)

seimans_charger = Locomotive(name="Siemens Charger SC-44", object_id=7, fuel=Oil(), miles_per_unit=2.0, top_speed=180, average_speed=80, maitnance_costs=120, year_introduced=2017, can_have_railcars=True, quality=9.5, max_cars=12, base_price=500)

# More models
e8 = Locomotive(name="EMD E8", object_id=7, fuel=Oil(), miles_per_unit=0.9, top_speed=110, average_speed=54, maitnance_costs=85, year_introduced=1949, can_have_railcars=True, quality=6.2, max_cars=9, base_price=335)

rs3 = Locomotive(name="ALCO RS-3", object_id=7, fuel=Oil(), miles_per_unit=0.95, top_speed=80, average_speed=48, maitnance_costs=75, year_introduced=1950, can_have_railcars=True, quality=6.0, max_cars=7, base_price=250)

""" Diesel Railcars """

early_diesel_railcar = Locomotive(name="EMC Doodlebug", object_id=7, fuel=Oil(), miles_per_unit=0.6, top_speed=60, average_speed=35, capacity=60, maitnance_costs=55, year_introduced=1925, can_have_railcars=False, quality=3.0, base_price=270)

pioneer_zephyr_additional_car = Railcar("Budd Zephyr Coach", 20, 77, maitnance_costs=65, base_price=66)
pioneer_zephyr_additional_car.year_introduced = 1934
pioneer_zephyr = Locomotive(name="Budd Pioneer Zephyr", object_id=10, fuel=Oil(), miles_per_unit=0.8, top_speed=70, average_speed=60, capacity=77, maitnance_costs=65, year_introduced=1934, can_have_railcars=True, max_cars=2, associated_railcar_name="Budd Zephyr Coach", base_price=269)

dmu_additional_car = Railcar("Budd RDC-9", 20, 100, maitnance_costs=65, base_price=66)
dmu_additional_car.year_introduced = 1950
f_unit = Locomotive(name="Budd RDC-1", object_id=10, fuel=Oil(), miles_per_unit=0.8, top_speed=70, average_speed=40, capacity=100, maitnance_costs=65, year_introduced=1950, can_have_railcars=True, max_cars=3, associated_railcar_name="Budd RDC-9", base_price=299)

""" Trolleys/LRVs Cars """
# Every car in this section, "More models" too, and the horsecar is charged only a third of the maitnance_costs
# given here (game_presets.STREET_CAR_MAINTENANCE_FACTOR).

pcc = Locomotive(name="PCC Streetcar", fuel=Electricity(), miles_per_unit=2.2, top_speed=40, average_speed=20, capacity=80, needs_overhead_wire=True, maitnance_costs=30, year_introduced=1936, can_have_railcars=False, base_price=238)

birney_safety = Locomotive(name="Brill Basic Trolley", object_id=5, fuel=Electricity(), miles_per_unit=2.0, top_speed=25, average_speed=15, capacity=50, needs_overhead_wire=True, maitnance_costs=25, year_introduced=1890, can_have_railcars=False, quality=2.5, base_price=200)

sd_lrv = Locomotive(name="Siemens-Duewag U2", object_id=5, fuel=Electricity(), miles_per_unit=2.0, top_speed=60, average_speed=35, capacity=160, needs_overhead_wire=True, maitnance_costs=60, year_introduced=1970, can_have_railcars=False, quality=5, base_price=326)

seimans_s70 = Locomotive(name="Siemens S70", object_id=5, fuel=Electricity(), miles_per_unit=2.4, top_speed=68, average_speed=37, capacity=180, needs_overhead_wire=True, maitnance_costs=65, year_introduced=1980, can_have_railcars=False, quality=5, base_price=352)

caf_urbos = Locomotive(name="CAF Urbos", object_id=5, fuel=Electricity(), miles_per_unit=2.5, top_speed=70, average_speed=40, capacity=300, needs_overhead_wire=True, maitnance_costs=80, year_introduced=2025, can_have_railcars=False, quality=5, base_price=420)


# More models
sprague_trolley = Locomotive(name="Sprague Electric Streetcar", object_id=7, fuel=Electricity(), miles_per_unit=1.8, top_speed=18, average_speed=12, capacity=40, needs_overhead_wire=True, maitnance_costs=24, year_introduced=1888, can_have_railcars=False, quality=2.0, base_price=190)

peter_witt = Locomotive(name="Peter Witt Streetcar", object_id=7, fuel=Electricity(), miles_per_unit=2.0, top_speed=30, average_speed=17, capacity=75, needs_overhead_wire=True, maitnance_costs=28, year_introduced=1915, can_have_railcars=False, quality=2.8, base_price=215)

brill_master_unit = Locomotive(name="Brill Master Unit", object_id=7, fuel=Electricity(), miles_per_unit=2.1, top_speed=35, average_speed=18, capacity=70, needs_overhead_wire=True, maitnance_costs=29, year_introduced=1928, can_have_railcars=False, quality=3.0, base_price=226)

tatra_t3 = Locomotive(name="Tatra T3", object_id=7, fuel=Electricity(), miles_per_unit=2.2, top_speed=40, average_speed=22, capacity=110, needs_overhead_wire=True, maitnance_costs=38, year_introduced=1960, can_have_railcars=False, quality=3.8, base_price=268)

boeing_lrv = Locomotive(name="Boeing Vertol US Standard LRV", object_id=7, fuel=Electricity(), miles_per_unit=1.9, top_speed=50, average_speed=30, capacity=170, needs_overhead_wire=True, maitnance_costs=75, year_introduced=1976, can_have_railcars=False, quality=4.0, base_price=312)

kinki_type7 = Locomotive(name="Kinki Sharyo Type 7 LRV", object_id=7, fuel=Electricity(), miles_per_unit=2.2, top_speed=55, average_speed=34, capacity=175, needs_overhead_wire=True, maitnance_costs=60, year_introduced=1986, can_have_railcars=False, quality=5.0, base_price=338)

siemens_sd160 = Locomotive(name="Siemens SD160", object_id=7, fuel=Electricity(), miles_per_unit=2.4, top_speed=60, average_speed=36, capacity=185, needs_overhead_wire=True, maitnance_costs=62, year_introduced=1995, can_have_railcars=False, quality=5.5, base_price=362)

citadis = Locomotive(name="Alstom Citadis 302", object_id=7, fuel=Electricity(), miles_per_unit=2.5, top_speed=50, average_speed=36, capacity=210, needs_overhead_wire=True, maitnance_costs=65, year_introduced=2000, can_have_railcars=False, quality=6.0, base_price=378)

flexity = Locomotive(name="Bombardier Flexity Outlook", object_id=7, fuel=Electricity(), miles_per_unit=2.6, top_speed=50, average_speed=37, capacity=250, needs_overhead_wire=True, maitnance_costs=70, year_introduced=2014, can_have_railcars=False, quality=6.5, base_price=405)

s700 = Locomotive(name="Siemens S700", object_id=7, fuel=Electricity(), miles_per_unit=2.7, top_speed=65, average_speed=39, capacity=230, needs_overhead_wire=True, maitnance_costs=72, year_introduced=2018, can_have_railcars=False, quality=7.0, base_price=418)

""" Subway Cars """

gate_stock = Locomotive(name="Jackson & Sharp Gate Car", category="Subway Cars", object_id=11, fuel=Electricity(), miles_per_unit=1.5, top_speed=40, average_speed=30, capacity=60, needs_third_rail=True, maitnance_costs=25, year_introduced=1890, can_have_railcars=True, max_cars=9, base_price=200, quality=3.0, associated_railcar_name="Jackson & Sharp Gate Trailer")
gate_stock_additional_car = Railcar("Jackson & Sharp Gate Trailer", 21, 60, maitnance_costs=25, base_price=104, year_introduced=1890)

gibbs = Locomotive(name="ACF Gibbs Hi-V", category="Subway Cars", object_id=11, fuel=Electricity(), miles_per_unit=1.5, top_speed=55, average_speed=45, capacity=40, needs_third_rail=True, maitnance_costs=50, year_introduced=1904, can_have_railcars=True, max_cars=9, base_price=230, quality=3.0, associated_railcar_name="ACF Hi-V Trailer")
gibbs_additional_car = Railcar("ACF Hi-V Trailer", 21, 250, maitnance_costs=40, base_price=104, year_introduced=1904)

# The 1930s IND cars (R1 to R9) ran in trains of up to 10 cars: bought as one unit.
modern_subway = Locomotive(name="ACF R1 Subway Car", category="Subway Cars", object_id=12, fuel=Electricity(), miles_per_unit=2.5, top_speed=55, average_speed=30, capacity=180, needs_third_rail=True, maitnance_costs=50, year_introduced=1930, can_have_railcars=True, max_cars=10, base_price=226, associated_railcar_name="ACF R4 Subway Car")
modern_subway_car = Railcar("ACF R4 Subway Car", 23, 180, maitnance_costs=45, base_price=100, year_introduced=1930)

# Cars of the R62 family (1980s) run in trains of up to 11 cars: bought as one unit.
contemporary_subway = Locomotive(name="R62 Subway Car", category="Subway Cars", object_id=13, fuel=Electricity(), miles_per_unit=3.5, top_speed=65, average_speed=35, capacity=220, needs_third_rail=True, maitnance_costs=90, year_introduced=1980, can_have_railcars=True, max_cars=11, base_price=326, associated_railcar_name="R62A Subway Car")
contemporary_subway_car = Railcar("R62A Subway Car", 24, 220, maitnance_costs=80, base_price=140, year_introduced=1980)

# More models
irt_low_v = Locomotive(name="ACF Lo-V Subway Car", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=1.8, top_speed=50, average_speed=29, capacity=140, needs_third_rail=True, maitnance_costs=45, year_introduced=1916, can_have_railcars=True, quality=3.0, max_cars=9, associated_railcar_name="ACF Lo-V Trailer", base_price=218)
irt_low_v_car = Railcar("ACF Lo-V Trailer", 23, 140, maitnance_costs=40, base_price=96, year_introduced=1916)

bmt_standard = Locomotive(name="BMT Standard Subway Car", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=1.7, top_speed=48, average_speed=28, capacity=170, needs_third_rail=True, maitnance_costs=48, year_introduced=1914, can_have_railcars=True, quality=3.0, max_cars=7, associated_railcar_name="BMT Standard Trailer", base_price=224)
bmt_standard_car = Railcar("BMT Standard Trailer", 23, 170, maitnance_costs=43, base_price=100, year_introduced=1914)

bmt_triplex = Locomotive(name="BMT D-Type Triplex", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=2.0, top_speed=50, average_speed=30, capacity=280, needs_third_rail=True, maitnance_costs=70, year_introduced=1925, can_have_railcars=True, quality=3.2, max_cars=3, associated_railcar_name="BMT D-Type Triplex Unit", base_price=268)
bmt_triplex_car = Railcar("BMT D-Type Triplex Unit", 23, 280, maitnance_costs=65, base_price=150, year_introduced=1925)

r10 = Locomotive(name="ACF R10 Subway Car", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=2.6, top_speed=55, average_speed=31, capacity=185, needs_third_rail=True, maitnance_costs=55, year_introduced=1948, can_have_railcars=True, quality=3.5, max_cars=9, associated_railcar_name="ACF R10 Trailing Car", base_price=246)
r10_car = Railcar("ACF R10 Trailing Car", 23, 185, maitnance_costs=50, base_price=108, year_introduced=1948)

r32 = Locomotive(name="Budd R32 Brightliner", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=2.9, top_speed=55, average_speed=33, capacity=190, needs_third_rail=True, maitnance_costs=65, year_introduced=1964, can_have_railcars=True, quality=4.0, max_cars=9, associated_railcar_name="Budd R32 Trailing Car", base_price=275)
r32_car = Railcar("Budd R32 Trailing Car", 23, 190, maitnance_costs=60, base_price=118, year_introduced=1964)

r46 = Locomotive(name="Pullman-Standard R46", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=3.1, top_speed=60, average_speed=34, capacity=230, needs_third_rail=True, maitnance_costs=85, year_introduced=1975, can_have_railcars=True, quality=4.2, max_cars=7, associated_railcar_name="Pullman-Standard R46 Trailing Car", base_price=310)
r46_car = Railcar("Pullman-Standard R46 Trailing Car", 23, 230, maitnance_costs=80, base_price=134, year_introduced=1975)

r142 = Locomotive(name="Bombardier R142", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=3.9, top_speed=65, average_speed=37, capacity=180, needs_third_rail=True, maitnance_costs=85, year_introduced=2000, can_have_railcars=True, quality=6.0, max_cars=10, associated_railcar_name="Bombardier R142 Trailing Car", base_price=355)
r142_car = Railcar("Bombardier R142 Trailing Car", 23, 180, maitnance_costs=80, base_price=146, year_introduced=2000)

r160 = Locomotive(name="Alstom R160", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=4.2, top_speed=65, average_speed=38, capacity=215, needs_third_rail=True, maitnance_costs=88, year_introduced=2006, can_have_railcars=True, quality=6.5, max_cars=9, associated_railcar_name="Alstom R160 Trailing Car", base_price=372)
r160_car = Railcar("Alstom R160 Trailing Car", 23, 215, maitnance_costs=83, base_price=152, year_introduced=2006)

r211 = Locomotive(name="Kawasaki R211", category="Subway Cars", object_id=7, fuel=Electricity(), miles_per_unit=4.8, top_speed=66, average_speed=40, capacity=230, needs_third_rail=True, maitnance_costs=92, year_introduced=2023, can_have_railcars=True, quality=8.0, max_cars=9, associated_railcar_name="Kawasaki R211 Trailing Car", base_price=410)
r211_car = Railcar("Kawasaki R211 Trailing Car", 23, 230, maitnance_costs=87, base_price=165, year_introduced=2023)

""" Electric Locomotives """

gg1 = Locomotive(name="PRR GG1", object_id=7, fuel=Electricity(), miles_per_unit=1.4, top_speed=100, average_speed=65, needs_overhead_wire=True, maitnance_costs=75, year_introduced=1934, can_have_railcars=True, quality=7.5, max_cars=12, base_price=292)

aem_7 = Locomotive(name="EMD AEM-7", object_id=7, fuel=Electricity(), miles_per_unit=2.1, top_speed=125, average_speed=105, needs_overhead_wire=True, maitnance_costs=50, year_introduced=1980, can_have_railcars=True, quality=8.5, max_cars=11, base_price=380)

acs_64 = Locomotive(name="Siemens ACS-64", object_id=7, fuel=Electricity(), miles_per_unit=2.4, top_speed=145, average_speed=115, needs_overhead_wire=True, maitnance_costs=55, year_introduced=2013, can_have_railcars=True, quality=9.5, max_cars=13, base_price=490)

# More models
bo_el1 = Locomotive(name="B&O EL-1", object_id=7, fuel=Electricity(), miles_per_unit=1.0, top_speed=60, average_speed=30, needs_overhead_wire=True, maitnance_costs=45, year_introduced=1895, can_have_railcars=True, quality=3.0, max_cars=6, base_price=262)

nyc_s_motor = Locomotive(name="NYC S-Motor", category="Electric Locomotives", object_id=7, fuel=Electricity(), miles_per_unit=1.2, top_speed=80, average_speed=45, needs_third_rail=True, maitnance_costs=55, year_introduced=1906, can_have_railcars=True, quality=4.0, max_cars=9, base_price=285)

nh_ep1 = Locomotive(name="New Haven EP-1", object_id=7, fuel=Electricity(), miles_per_unit=1.2, top_speed=85, average_speed=47, needs_overhead_wire=True, maitnance_costs=58, year_introduced=1907, can_have_railcars=True, quality=4.2, max_cars=9, base_price=290)

prr_dd1 = Locomotive(name="PRR DD1", category="Electric Locomotives", object_id=7, fuel=Electricity(), miles_per_unit=1.3, top_speed=85, average_speed=50, needs_third_rail=True, maitnance_costs=58, year_introduced=1910, can_have_railcars=True, quality=4.5, max_cars=11, base_price=296)

nh_ep5 = Locomotive(name="New Haven EP-5 Jet", object_id=7, fuel=Electricity(), miles_per_unit=1.6, top_speed=90, average_speed=70, needs_overhead_wire=True, maitnance_costs=72, year_introduced=1955, can_have_railcars=True, quality=7.6, max_cars=12, base_price=322)

ge_e60 = Locomotive(name="GE E60", object_id=7, fuel=Electricity(), miles_per_unit=1.8, top_speed=100, average_speed=85, needs_overhead_wire=True, maitnance_costs=70, year_introduced=1974, can_have_railcars=True, quality=7.8, max_cars=12, base_price=350)

alp44 = Locomotive(name="ABB ALP-44", object_id=7, fuel=Electricity(), miles_per_unit=2.2, top_speed=125, average_speed=106, needs_overhead_wire=True, maitnance_costs=52, year_introduced=1990, can_have_railcars=True, quality=8.7, max_cars=11, base_price=405)

hhp8 = Locomotive(name="Bombardier-Alstom HHP-8", object_id=7, fuel=Electricity(), miles_per_unit=2.2, top_speed=135, average_speed=110, needs_overhead_wire=True, maitnance_costs=62, year_introduced=1999, can_have_railcars=True, quality=9.0, max_cars=12, base_price=440)

alp46 = Locomotive(name="Bombardier ALP-46", object_id=7, fuel=Electricity(), miles_per_unit=2.3, top_speed=125, average_speed=111, needs_overhead_wire=True, maitnance_costs=53, year_introduced=2002, can_have_railcars=True, quality=9.2, max_cars=12, base_price=455)

""" EMUs """

interurban = Locomotive(name="Niles Interurban Car", object_id=6, fuel=Electricity(), miles_per_unit=1.8, top_speed=50, average_speed=30, capacity=70, needs_overhead_wire=True, maitnance_costs=30, year_introduced=1900, can_have_railcars=True, quality=3.5, base_price=250, associated_railcar_name="Niles Interurban Trailer")
interurban_car = Railcar("Niles Interurban Trailer", 21, 150, maitnance_costs=75, base_price=76)
interurban_car.year_introduced = 1900

emu_additional_car = Railcar("GE Silverliner IV Married-Pair Car", 21, 150, maitnance_costs=75, base_price=76)
emu_additional_car.year_introduced = 1970
streamlined = Locomotive(name="GE Silverliner IV", object_id=8, fuel=Electricity(), miles_per_unit=3.0, top_speed=50, average_speed=45, capacity=150, needs_overhead_wire=True, maitnance_costs=75, year_introduced=1970, can_have_railcars=True, max_cars=4, associated_railcar_name="GE Silverliner IV Married-Pair Car", base_price=344)

m1_additional_car = Railcar("Metropolitan M1", 21, 120, maitnance_costs=75, base_price=76)
m1_additional_car.year_introduced = 1968
m1 = Locomotive(name="Metropolitan M1", object_id=8, fuel=Electricity(), miles_per_unit=4.0, top_speed=56, average_speed=50, capacity=120, needs_third_rail=True, maitnance_costs=75, year_introduced=1968, can_have_railcars=True, max_cars=9, associated_railcar_name="Metropolitan M1", base_price=341, quality=7.5)

m7_additional_car = Railcar("Metropolitan M7", 21, 116, maitnance_costs=88, base_price=90)
m7_additional_car.year_introduced = 1999
m7 = Locomotive(name="Metropolitan M7", object_id=8, fuel=Electricity(), miles_per_unit=5.0, top_speed=90, average_speed=60, capacity=116, needs_third_rail=True, maitnance_costs=90, year_introduced=1999, can_have_railcars=True, max_cars=11, associated_railcar_name="Metropolitan M7", base_price=341, quality=8.0)

m9_additional_car = Railcar("Metropolitan M9", 21, 116, maitnance_costs=100, base_price=104)
m9_additional_car.year_introduced = 2019
m9 = Locomotive(name="Metropolitan M9", object_id=8, fuel=Electricity(), miles_per_unit=6.0, top_speed=100, average_speed=70, capacity=116, needs_third_rail=True, maitnance_costs=100, year_introduced=2019, can_have_railcars=True, max_cars=13, associated_railcar_name="Metropolitan M9", base_price=395, quality=8.5)

stadler_kiss_additional_car = Railcar("Stadler KISS Intermediate Car", 22, 120, maitnance_costs=120, quality=9.5, base_price=95)
stadler_kiss_additional_car.year_introduced = 2008
stadler_kiss = Locomotive(name="Stadler KISS", object_id=9, fuel=Electricity(), miles_per_unit=4.5, top_speed=140, average_speed=60, capacity=120, needs_overhead_wire=True, maitnance_costs=120, year_introduced=2008, can_have_railcars=True, max_cars=11, associated_railcar_name="Stadler KISS Intermediate Car", base_price=477, quality=10.0)

avelia_horizon_additional_car = Railcar("Alstom Avelia Horizon Trailer", 22, 105, maitnance_costs=150, quality=13.5, base_price=592)
avelia_horizon_additional_car.year_introduced = 2027
avelia_horizon = Locomotive(name="Alstom Avelia Horizon", object_id=9, fuel=Electricity(), miles_per_unit=6.5, top_speed=250, average_speed=200, capacity=105, needs_overhead_wire=True, maitnance_costs=150, year_introduced=2027, can_have_railcars=True, max_cars=11, associated_railcar_name="Alstom Avelia Horizon Trailer", base_price=477, quality=10.0)

""" Passenger Railcars """

standard = Railcar("Imlay Coach Car", 0, 60, maitnance_costs=5, quality=2, base_price=50)
standard.year_introduced = 1830

# Improved passenger cars (1850s) - more comfortable coaches
improved_passenger = Railcar("Wason Wooden Coach", 1, 80, maitnance_costs=9, quality=4, base_price=50)
improved_passenger.year_introduced = 1850

# BU passenger cars (1900s) - steel coaches with better amenities
bu_passenger = Railcar("Barney & Smith Coach", 2, 80, maitnance_costs=15, quality=6, base_price=50)
bu_passenger.year_introduced = 1900

harriman_passenger = Railcar("Harriman Passenger Car", 2, 68, maitnance_costs=15, quality=6, base_price=60)
harriman_passenger.year_introduced = 1906

harriman_first_class = Railcar("Harriman Parlor Car", 2, 45, maitnance_costs=10, quality=11.0, base_price=50)
harriman_first_class.year_introduced = 1906

suburban_passenger = Railcar("Pullman Heavyweight Coach", 2, 100, maitnance_costs=15, quality=6.5, base_price=51)
suburban_passenger.year_introduced = 1920

pullman_gallery = Railcar("Pullman-Standard Gallery Car", 3, 150, maitnance_costs=150, quality=8.0, base_price=69, year_introduced=1955)

nippon_sharyo_gallery = Railcar("Nippon Sharyo Gallery Car", 3, 200, maitnance_costs=155, base_price=75, year_introduced=1984, quality=8.0)

kawasaki_c3 = Railcar("Kawasaki C3", 3, 143, maitnance_costs=165, quality=9, base_price=74, year_introduced=1973)

superliner_first_class = Railcar("Superliner Sleeping Car", 3, 74, maitnance_costs=135, base_price=69, quality=13.0)
superliner_first_class.year_introduced = 1979

bombardier_multi_level_coach = Railcar("Bombardier MultiLevel Coach", 3, 160, maitnance_costs=170, quality=9.0, base_price=82)
bombardier_multi_level_coach.year_introduced = 2006

horizon_passenger = Railcar("Bombardier Horizon Coach", 2, 75, maitnance_costs=100, quality=9.5, base_price=85)
horizon_passenger.year_introduced = 1988

horizon_first_class = Railcar("Bombardier Horizon Club Car", 2, 50, maitnance_costs=70, quality=13, base_price=128)
horizon_first_class.year_introduced = 1988

horizon_passenger = Railcar("Siemens Venture Car", 2, 74, maitnance_costs=110, base_price=109, year_introduced=2016, quality=10)

""" Horse-Drawn Vehicles """

# A horse-drawn omnibus and a hackney cab run on streets: they are buses (they run on bus lines).
horse_omnibus = Bus(name="Abbot-Downing Omnibus", object_id=14, fuel=Food(), miles_per_unit=0.02, top_speed=8, average_speed=5, capacity=20, maitnance_costs=15, year_introduced=1827, quality=1.0, base_price=150)
horse_omnibus.year_introduced = 1827

horse_streetcar = Locomotive(name="John Stephenson Horsecar", object_id=15, fuel=Food(), miles_per_unit=0.03, top_speed=10, average_speed=6, capacity=30, maitnance_costs=20, year_introduced=1830, can_have_railcars=False, quality=1.2, base_price=180)
horse_streetcar.marketplace_start_stock = 16   # copies on sale when it first appears
horse_streetcar.marketplace_restock_per_year = 6   # more copies on sale each year, up to that many
horse_streetcar.year_introduced = 1830  # available from the start of the game

# Horse-drawn carriage (pre-rail era) - early passenger transport on streets, runs on Food resource
horse_carriage = Bus(name="Hackney Carriage", object_id=16, fuel=Food(), miles_per_unit=0.015, top_speed=12, average_speed=7, capacity=8, maitnance_costs=10, year_introduced=1800, quality=0.8, base_price=100)
horse_carriage.year_introduced = 1800

""" Ferry Vehicles """

# Early ferry (pre-1830) - basic passenger ferry
early_ferry = Ferry(name="Fulton Steam Ferry", object_id=17, fuel=Wood(), miles_per_unit=0.1, top_speed=8, average_speed=5, capacity=100, maitnance_costs=75, year_introduced=1800, quality=1.0, base_price=200)

# Steam ferry (1830s-1900s) - steam-powered ferry
steam_ferry = Ferry(name="Walking-Beam Sidewheel Ferry", object_id=18, fuel=Coal(), miles_per_unit=0.15, top_speed=12, average_speed=8, capacity=200, maitnance_costs=120, year_introduced=1840, quality=1.5, base_price=300)

# Modern ferry (1900s+) - diesel/electric powered ferry
deisel_ferry = Ferry(name="Steel Electric-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.4, top_speed=20, average_speed=15, capacity=400, maitnance_costs=180, year_introduced=1900, quality=2.5, base_price=400)

gas_ferry = Ferry(name="Evergreen State-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.5, top_speed=30, average_speed=20, capacity=450, maitnance_costs=210, year_introduced=1960, quality=3.5, base_price=600)

catamaran_ferry = Ferry(name="Westamaran 95", object_id=19, fuel=Oil(), miles_per_unit=0.6, top_speed=40, average_speed=22, capacity=600, maitnance_costs=210, year_introduced=1980, quality=3.5, base_price=600)

# High-speed ferry (1980s+) - fast passenger ferry
high_speed_ferry = Ferry(name="Incat Wave-Piercing Catamaran", object_id=20, fuel=Oil(), miles_per_unit=0.6, top_speed=45, average_speed=25, capacity=300, maitnance_costs=240, year_introduced=1990, quality=5.0, base_price=500)

# More ferries, by year
horse_team_boat = Ferry(name="Horse Team Boat", object_id=19, fuel=Food(), miles_per_unit=0.1, top_speed=5, average_speed=4, capacity=50, maitnance_costs=40, year_introduced=1814, quality=0.8, base_price=110)

westfield_ferry = Ferry(name="Westfield-class Sidewheel Ferry", object_id=19, fuel=Coal(), miles_per_unit=0.15, top_speed=13, average_speed=9, capacity=280, maitnance_costs=140, year_introduced=1862, quality=1.7, base_price=400)

bergen_ferry = Ferry(name="Bergen Double-Ended Screw Ferry", object_id=19, fuel=Coal(), miles_per_unit=0.2, top_speed=15, average_speed=11, capacity=300, maitnance_costs=145, year_introduced=1888, quality=2.0, base_price=400)

borough_ferry = Ferry(name="Borough-class Ferry", object_id=19, fuel=Coal(), miles_per_unit=0.2, top_speed=18, average_speed=13, capacity=550, maitnance_costs=215, year_introduced=1905, quality=2.4, base_price=580)

kalakala_ferry = Ferry(name="Kalakala Streamlined Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.4, top_speed=21, average_speed=16, capacity=500, maitnance_costs=200, year_introduced=1935, quality=3.2, base_price=560)

mary_murray_ferry = Ferry(name="Mary Murray-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.35, top_speed=18, average_speed=14, capacity=650, maitnance_costs=225, year_introduced=1937, quality=2.9, base_price=680)

merrell_ferry = Ferry(name="Merrell-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.35, top_speed=19, average_speed=15, capacity=700, maitnance_costs=230, year_introduced=1951, quality=3.1, base_price=730)

pt50_hydrofoil = Ferry(name="Supramar PT.50 Hydrofoil", object_id=19, fuel=Oil(), miles_per_unit=0.5, top_speed=40, average_speed=28, capacity=130, maitnance_costs=190, year_introduced=1958, quality=4.0, base_price=420)

kennedy_ferry = Ferry(name="Kennedy-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.4, top_speed=20, average_speed=16, capacity=900, maitnance_costs=260, year_introduced=1965, quality=3.6, base_price=920)

srn4_hovercraft = Ferry(name="SR.N4 Hovercraft", object_id=19, fuel=Oil(), miles_per_unit=0.25, top_speed=75, average_speed=38, capacity=254, maitnance_costs=420, year_introduced=1968, quality=3.8, base_price=1100)

jetfoil = Ferry(name="Boeing 929 Jetfoil", object_id=19, fuel=Oil(), miles_per_unit=0.4, top_speed=52, average_speed=34, capacity=250, maitnance_costs=330, year_introduced=1974, quality=4.8, base_price=850)

barberi_ferry = Ferry(name="Barberi-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.4, top_speed=20, average_speed=16, capacity=1200, maitnance_costs=310, year_introduced=1981, quality=4.0, base_price=1250)

seastreak_catamaran = Ferry(name="Seastreak Commuter Catamaran", object_id=19, fuel=Oil(), miles_per_unit=0.6, top_speed=44, average_speed=29, capacity=400, maitnance_costs=270, year_introduced=2001, quality=5.5, base_price=720)

molinari_ferry = Ferry(name="Molinari-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.45, top_speed=20, average_speed=17, capacity=1100, maitnance_costs=300, year_introduced=2005, quality=5.0, base_price=1180)

ampere_ferry = Ferry(name="MF Ampere Electric Ferry", object_id=19, fuel=Electricity(), miles_per_unit=1.5, top_speed=12, average_speed=10, capacity=360, maitnance_costs=150, year_introduced=2015, quality=5.5, base_price=520)

river_class_ferry = Ferry(name="NYC Ferry River-class", object_id=19, fuel=Oil(), miles_per_unit=0.8, top_speed=29, average_speed=20, capacity=150, maitnance_costs=120, year_introduced=2017, quality=5.5, base_price=280)

ollis_ferry = Ferry(name="Ollis-class Ferry", object_id=19, fuel=Oil(), miles_per_unit=0.5, top_speed=21, average_speed=17, capacity=1150, maitnance_costs=290, year_introduced=2022, quality=5.8, base_price=1250)

medstraum_ferry = Ferry(name="MS Medstraum Electric Catamaran", object_id=19, fuel=Electricity(), miles_per_unit=1.2, top_speed=26, average_speed=21, capacity=147, maitnance_costs=130, year_introduced=2022, quality=6.0, base_price=380)

sea_change_ferry = Ferry(name="Sea Change Hydrogen Ferry", object_id=19, fuel=Hydrogen(), miles_per_unit=1.0, top_speed=17, average_speed=14, capacity=75, maitnance_costs=70, year_introduced=2024, quality=6.5, base_price=220)

""" Bus Vehicles """
early_motor_bus = Bus(name="Benz Motor Omnibus", object_id=21, fuel=Gasoline(), miles_per_unit=0.1, top_speed=15, average_speed=10, capacity=25, maitnance_costs=20, year_introduced=1895, quality=1.5, base_price=180)

double_decker_bus = Bus(name="AEC K-type Double-Decker", object_id=22, fuel=Gasoline(), miles_per_unit=0.2, top_speed=25, average_speed=15, capacity=70, maitnance_costs=35, year_introduced=1920, quality=2.0, base_price=220)

standard_city_bus = Bus(name="Twin Coach Model 40", object_id=23, fuel=Gasoline(), miles_per_unit=0.25, top_speed=30, average_speed=18, capacity=50, maitnance_costs=40, year_introduced=1930, quality=2.5, base_price=250)

articulated_bus = Bus(name="Twin Coach Super Twin", object_id=24, fuel=Gasoline(), miles_per_unit=0.3, top_speed=35, average_speed=20, capacity=120, maitnance_costs=50, year_introduced=1960, quality=3.0, base_price=280)

modern_low_floor_bus = Bus(name="New Flyer D40LF", object_id=25, fuel=Gasoline(), miles_per_unit=0.35, top_speed=40, average_speed=22, capacity=80, maitnance_costs=55, year_introduced=1980, quality=3.5, base_price=320)

hybrid_bus = Bus(name="Orion VII Hybrid", object_id=26, fuel=Gasoline(), miles_per_unit=0.5, top_speed=45, average_speed=25, capacity=85, maitnance_costs=60, year_introduced=2000, quality=4.0, base_price=380)

electric_bus = Bus(name="Proterra EcoRide BE35", object_id=27, fuel=Electricity(), miles_per_unit=1.5, top_speed=50, average_speed=28, capacity=90, maitnance_costs=65, year_introduced=2010, quality=4.5, base_price=420)

brt_bus = Bus(name="Van Hool Exqui.City", object_id=28, fuel=Gasoline(), miles_per_unit=0.4, top_speed=55, average_speed=30, capacity=150, maitnance_costs=70, year_introduced=2010, quality=5.0, base_price=450)


# More models
de_dion_bus = Bus(name="De Dion-Bouton Omnibus", object_id=23, fuel=Gasoline(), miles_per_unit=0.12, top_speed=18, average_speed=11, capacity=34, maitnance_costs=25, year_introduced=1906, quality=1.6, base_price=190)

fifth_ave_l = Bus(name="Fifth Avenue Coach Type L", object_id=23, fuel=Gasoline(), miles_per_unit=0.17, top_speed=22, average_speed=13, capacity=55, maitnance_costs=32, year_introduced=1916, quality=1.8, base_price=208)

yellow_z = Bus(name="Yellow Coach Z-29", object_id=23, fuel=Gasoline(), miles_per_unit=0.22, top_speed=30, average_speed=16, capacity=32, maitnance_costs=34, year_introduced=1924, quality=2.2, base_price=226)

yellow_743 = Bus(name="Yellow Coach 743", object_id=23, fuel=Gasoline(), miles_per_unit=0.27, top_speed=45, average_speed=21, capacity=37, maitnance_costs=42, year_introduced=1936, quality=2.8, base_price=262)

gm_old_look = Bus(name="GM Old Look TDH-4509", object_id=23, fuel=Gasoline(), miles_per_unit=0.28, top_speed=38, average_speed=19, capacity=65, maitnance_costs=42, year_introduced=1945, quality=2.8, base_price=264)

gm_new_look = Bus(name="GM New Look TDH-5303", object_id=23, fuel=Gasoline(), miles_per_unit=0.31, top_speed=42, average_speed=21, capacity=75, maitnance_costs=45, year_introduced=1959, quality=3.2, base_price=284)

mci_mc9 = Bus(name="MCI MC-9 Crusader II", object_id=23, fuel=Gasoline(), miles_per_unit=0.36, top_speed=60, average_speed=30, capacity=49, maitnance_costs=58, year_introduced=1979, quality=4.2, base_price=338)

flxible_metro = Bus(name="Flxible Metro", object_id=23, fuel=Gasoline(), miles_per_unit=0.34, top_speed=42, average_speed=22, capacity=78, maitnance_costs=52, year_introduced=1983, quality=3.4, base_price=316)

gmc_rts = Bus(name="GMC RTS-II", object_id=23, fuel=Gasoline(), miles_per_unit=0.33, top_speed=42, average_speed=22, capacity=77, maitnance_costs=52, year_introduced=1977, quality=3.4, base_price=312)

new_flyer_d60 = Bus(name="New Flyer D60HF", object_id=23, fuel=Gasoline(), miles_per_unit=0.32, top_speed=40, average_speed=22, capacity=118, maitnance_costs=64, year_introduced=1992, quality=3.8, base_price=365)

nova_lfs = Bus(name="Nova Bus LFS", object_id=23, fuel=Gasoline(), miles_per_unit=0.42, top_speed=45, average_speed=24, capacity=80, maitnance_costs=56, year_introduced=1996, quality=4.0, base_price=358)

mci_d4500 = Bus(name="MCI D4500", object_id=23, fuel=Gasoline(), miles_per_unit=0.45, top_speed=65, average_speed=33, capacity=57, maitnance_costs=64, year_introduced=2001, quality=5.0, base_price=405)

enviro500 = Bus(name="Alexander Dennis Enviro500", object_id=23, fuel=Gasoline(), miles_per_unit=0.42, top_speed=50, average_speed=26, capacity=120, maitnance_costs=72, year_introduced=2005, quality=4.6, base_price=428)

xcelsior_xd60 = Bus(name="New Flyer Xcelsior XD60", object_id=23, fuel=Gasoline(), miles_per_unit=0.42, top_speed=45, average_speed=26, capacity=125, maitnance_costs=68, year_introduced=2011, quality=4.8, base_price=430)

byd_k9 = Bus(name="BYD K9", object_id=23, fuel=Electricity(), miles_per_unit=1.6, top_speed=45, average_speed=27, capacity=82, maitnance_costs=62, year_introduced=2013, quality=4.8, base_price=428)

xe40 = Bus(name="New Flyer Xcelsior XE40", object_id=23, fuel=Electricity(), miles_per_unit=1.8, top_speed=50, average_speed=28, capacity=82, maitnance_costs=58, year_introduced=2017, quality=5.2, base_price=445)

xe60 = Bus(name="New Flyer Xcelsior XE60", object_id=23, fuel=Electricity(), miles_per_unit=1.5, top_speed=50, average_speed=28, capacity=123, maitnance_costs=68, year_introduced=2019, quality=5.4, base_price=490)

def _apply_vehicle_price_multiplier() -> None:
    """Catalog prices above are times VEHICLE_PRICE_MULTIPLIER (purchase price, resale value
    and fleet value all follow base_price)."""
    from game_presets import VEHICLE_PRICE_MULTIPLIER
    seen = set()
    for value in list(globals().values()):
        if isinstance(value, (Locomotive, Railcar, Ferry, Bus)) and id(value) not in seen:
            seen.add(id(value))
            if value.base_price is not None:
                value.base_price = int(round(value.base_price * VEHICLE_PRICE_MULTIPLIER))


_apply_vehicle_price_multiplier()

class VehicleRegistry:
    """Dynamic registry that automatically discovers all vehicles from a module"""
    
    def __init__(self, source_module=None):
        self._locomotives = []
        self._railcars = []
        self._ferries = []
        self._buses = []
        if source_module is None:
            import sys
            source_module = sys.modules[__name__]
        self._discover_vehicles(source_module)

    @classmethod
    def from_module(cls, module) -> "VehicleRegistry":
        return cls(source_module=module)
    
    def _discover_vehicles(self, current_module):
        """Discover all vehicles defined in the given module."""
        for attr_name in dir(current_module):
            if attr_name.startswith('_'):
                continue
            
            attr_value = getattr(current_module, attr_name)
            
            if isinstance(attr_value, Locomotive):
                self._locomotives.append(attr_value)
            elif isinstance(attr_value, Railcar):
                self._railcars.append(attr_value)
            elif isinstance(attr_value, Ferry):
                self._ferries.append(attr_value)
            elif isinstance(attr_value, Bus):
                self._buses.append(attr_value)
    
    def get_all_locomotives(self) -> list[Locomotive]:
        """Get all locomotives discovered in this module"""
        return self._locomotives.copy()
    
    def get_all_railcars(self) -> list[Railcar]:
        """Get all railcars discovered in this module"""
        return self._railcars.copy()
    
    def get_all_ferries(self) -> list[Ferry]:
        """Get all ferries discovered in this module"""
        return self._ferries.copy()
    
    def get_all_buses(self) -> list[Bus]:
        """Get all buses discovered in this module"""
        return self._buses.copy()
    
    def get_locomotives_by_year(self, max_year: int = None) -> list[tuple[Locomotive, int]]:
        """Get locomotives with their introduction years, optionally filtered by max_year"""
        result = []
        for loco in self._locomotives:
            year = getattr(loco, 'year_introduced', None)
            if year is not None:
                if max_year is None or year <= max_year:
                    result.append((loco, year))
        return sorted(result, key=lambda x: x[1])
    
    def get_railcars_by_year(self, max_year: int = None) -> list[tuple[Railcar, int]]:
        """Get railcars with their introduction years, optionally filtered by max_year"""
        result = []
        for car in self._railcars:
            year = getattr(car, 'year_introduced', None)
            if year is not None:
                if max_year is None or year <= max_year:
                    result.append((car, year))
        return sorted(result, key=lambda x: x[1])
    
    def get_ferries_by_year(self, max_year: int = None) -> list[tuple[Ferry, int]]:
        """Get ferries with their introduction years, optionally filtered by max_year"""
        result = []
        for ferry in self._ferries:
            year = getattr(ferry, 'year_introduced', None)
            if year is not None:
                if max_year is None or year <= max_year:
                    result.append((ferry, year))
        return sorted(result, key=lambda x: x[1])
    
    def get_buses_by_year(self, max_year: int = None) -> list[tuple[Bus, int]]:
        """Get buses with their introduction years, optionally filtered by max_year"""
        result = []
        for bus in self._buses:
            year = getattr(bus, 'year_introduced', None)
            if year is not None:
                if max_year is None or year <= max_year:
                    result.append((bus, year))
        return sorted(result, key=lambda x: x[1])
    
    def get_earliest_locomotive(self) -> Locomotive:
        """Get the earliest locomotive by introduction year"""
        locomotives = self.get_locomotives_by_year()
        if locomotives:
            return locomotives[0][0]
        return None
    
    def get_earliest_railcar(self) -> Railcar:
        """Get the earliest railcar by introduction year"""
        railcars = self.get_railcars_by_year()
        if railcars:
            return railcars[0][0]
        return None

_registry = None


def reset_vehicle_registry() -> None:
    """Clear cached registry (e.g. when switching rulesets)."""
    global _registry
    _registry = None


def set_vehicle_registry_from_module(module) -> VehicleRegistry:
    """Build registry from a Python module that defines Locomotive/Railcar/Ferry/Bus objects."""
    global _registry
    _registry = VehicleRegistry.from_module(module)
    return _registry


def set_vehicle_registry(registry: VehicleRegistry) -> VehicleRegistry:
    """Use a pre-built registry (e.g. from ruleset vehicles.json)."""
    global _registry
    _registry = registry
    return _registry


def get_vehicle_registry() -> VehicleRegistry:
    """Get the global vehicle registry instance"""
    global _registry
    if _registry is None:
        import vehicle_presets as vp
        _registry = VehicleRegistry.from_module(vp)
    return _registry


def multiple_unit_car_names() -> set:
    """Names of the cars that only come as part of a multiple unit (sold with it, not alone)."""
    from vehicle import is_multiple_unit
    return {loco.associated_railcar_name for loco in get_vehicle_registry().get_all_locomotives()
            if is_multiple_unit(loco)}


def multiple_unit_car(locomotive):
    """The matching car a multiple unit's power car is bought with (None if not found)."""
    from vehicle_names import canonical_car_name
    name = canonical_car_name(getattr(locomotive, 'associated_railcar_name', None))
    if not name:
        return None
    for car in get_vehicle_registry().get_all_railcars():
        if canonical_car_name(car.name) == name:
            return car
    return None


def write_vehicles_md(filepath: str = "VEHICLES.md") -> None:
    """Write VEHICLES.md using each vehicle's __repr__()."""
    registry = get_vehicle_registry()
    lines = [
        "# Vehicle Details",
        "",
        "This file is generated from the vehicle registry using each vehicle's `__repr__()`.",
        "",
    ]
    for section_name, getter, key in [
        ("## Locomotives", registry.get_locomotives_by_year, lambda x: (x[1], x[0].name)),
        ("## Railcars", registry.get_railcars_by_year, lambda x: (x[1], x[0].name)),
        ("## Ferries", registry.get_ferries_by_year, lambda x: (x[1], x[0].name)),
        ("## Buses", registry.get_buses_by_year, lambda x: (x[1], x[0].name)),
    ]:
        lines.append(section_name)
        lines.append("")
        items = sorted(getter(), key=key)
        for vehicle, intro_year in items:
            lines.append(f"- {repr(vehicle)}")
            lines.append(f"  - Year introduced: {intro_year}")
            lines.append("")
        if not items:
            lines.append("*(none)*")
            lines.append("")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))